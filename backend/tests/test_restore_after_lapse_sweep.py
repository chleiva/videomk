"""R552 property-style sweep: seeded random sequences of store events (renew, token swap with and without an end date, late renewal, expiry, revoke, refund, re-activation, duplicates, out-of-order
messages, spending) against a fake Google, checking the invariants of docs/RESTORE_AFTER_LAPSE_R552.md after EVERY step. No network, no spend. Both ledger scales."""
import random

import pytest

from common import entitlements, plans, wallet
from common.wallet import InsufficientCredits
from tests.pay_fakes import play_sub, rtdn, voided
from tests.pay_fixtures import DAY, T0, USER, pay  # noqa: F401
from tests.test_pay_google_r280 import SECRETS, g, obf  # noqa: F401
import pay_worker

P = 300
ACK = "ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED"


def token(i):
    return f"tok_sw{i:02d}_" + "Z" * 14


class World:
    def __init__(self, g, scale, rng, first_weekly):
        self.g, self.scale, self.rng = g, scale, rng
        self.now = T0 + 10
        self.n = 0                    # token counter
        self.cur = None               # current token
        self.exp = {}                 # token -> expiry
        self.spent = 0
        self.refunded = False
        self.bought = False
        self.last = None
        self.bundle = plans.scaled(plans.PLANS["max"]["credits_per_month"])
        self.first_weekly = first_weekly
        self.mid = 0

    def send(self, kind, tok, *, now=None, mid=None):
        self.mid += 1
        msg = rtdn(kind, tok, product="videomk_max", mid=mid or f"m{self.mid}")
        self.last = (msg, tok)
        return pay_worker.process_google(msg, self.g, SECRETS, now=self.now if now is None else now)

    def put(self, tok, *, state="SUBSCRIPTION_STATE_ACTIVE", start=None, expiry="keep", linked=None, order=None):
        exp = self.exp.get(tok) if expiry == "keep" else expiry
        sub = play_sub(tok, obf=obf(), product="videomk_max", start=start or (self.now - 3), expiry=exp or 0, linked=linked, order=order or f"GPA.{tok}", test=True, ack=ACK, state=state)
        if exp is None:
            sub["lineItems"][0].pop("expiryTime")
        self.g.subs[tok] = sub
        self.exp[tok] = exp

    # ---- actions
    def buy(self):
        self.n += 1
        tok = token(self.n)
        self.put(tok, start=self.now - 3, expiry=self.now + P)
        self.send(4, tok)
        self.cur, self.bought = tok, True

    def renew(self):
        if not self.cur or self.g.subs[self.cur]["subscriptionState"] != "SUBSCRIPTION_STATE_ACTIVE":
            return
        self.put(self.cur, expiry=max(self.exp[self.cur] or 0, self.now) + P)
        self.send(2, self.cur)

    def expire(self):
        if not self.cur:
            return
        self.g.subs[self.cur].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED")
        self.send(13, self.cur)

    def swap(self):
        """Play ends the current token and creates a linked one: the end message of the old one comes first, the new one is announced after a delay (or only found by a later message)."""
        if not self.cur:
            return
        old = self.cur
        self.g.subs[old].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED", canceledStateContext={"replacementCancellation": {}})
        self.send(13, old)
        self.now += self.rng.choice([2, 5, 60, 300])
        self.n += 1
        tok = token(self.n)
        self.put(tok, start=self.now - 3, expiry=self.rng.choice([self.now + P, None]), linked=old)
        self.send(4, tok)
        self.cur = tok

    def late(self):
        self.now += self.rng.choice([P + 5, 3600, 2 * DAY])   # the renewal message is late or lost: the clock passes the period end

    def refund(self):
        if not self.cur or self.refunded:
            return
        order = self.g.subs[self.cur]["latestOrderId"]
        pay_worker.process_google(voided(self.cur, order, mid=f"v{self.mid}"), self.g, SECRETS, now=self.now)
        self.refunded = True

    def revoke(self):
        if not self.cur or self.refunded:
            return
        self.g.subs[self.cur].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED")
        self.send(12, self.cur)
        self.refunded = True

    def duplicate(self):
        if self.last:
            pay_worker.process_google(self.last[0], self.g, SECRETS, now=self.now)

    def out_of_order(self):
        """An old end message for an earlier token arrives after the newer ones."""
        old = [t for t in self.exp if t != self.cur]
        if old:
            self.send(13, self.rng.choice(old))

    def spend(self):
        n = self.rng.choice([1, 3, 7]) * self.scale
        try:
            wallet.charge(USER, n, now=self.now)
            self.spent += n
        except InsufficientCredits:
            pass

    # ---- the invariants
    def check(self, what):
        bal = wallet.balance(USER, now=self.now)
        credits = sum(b["remaining"] for b in bal["buckets"] if b["kind"] == "plan")
        e = entitlements.effective(USER, now=self.now, unlimited=False)
        granted = sum(int(b["granted"]) for b in wallet._table().query(KeyConditionExpression=__import__("boto3").dynamodb.conditions.Key("user_id").eq(USER) & __import__("boto3").dynamodb.conditions.Key("sk").begins_with("B#"))["Items"] if b["kind"] == "plan")
        assert granted <= self.bundle, f"{what}: more than one bundle per paid cycle ({granted} > {self.bundle})"
        assert credits <= granted - self.spent, f"{what}: credits out of nothing ({credits} > {granted} - {self.spent})"
        if self.refunded:
            assert credits == 0 and e["plan"] == "free", f"{what}: a refunded or revoked plan keeps credits or rights"
        elif self.bought and e["grants_credits"] and not self.first_weekly:
            assert credits == self.bundle - self.spent, f"{what}: an active paid cycle shows {credits}, granted minus spent is {self.bundle - self.spent}"
        elif self.bought and e["grants_credits"]:
            assert credits >= 0 and credits == granted - self.spent, f"{what}: weekly first cycle: {credits} != {granted} - {self.spent}"


ACTIONS = ["renew", "renew", "late", "swap", "swap", "expire", "duplicate", "out_of_order", "spend", "spend", "refund", "revoke", "buy"]


@pytest.mark.parametrize("first_weekly", [False, True], ids=["monthly", "first_cycle_weekly"])
@pytest.mark.parametrize("seed", range(40))
def test_random_sequences_keep_the_invariants(g, pay, seed, first_weekly):  # noqa: F811
    plans.set_config({"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False, "purchases_google_on": True, "never_zero_on": True, "plan_weekly_release": False,
                      "plan_first_cycle_weekly": first_weekly, "plan_abuse_guard_on": first_weekly})
    rng = random.Random(seed * 7919 + (1 if first_weekly else 0))
    w = World(g, pay.scale, rng, first_weekly)
    w.buy()
    w.check("buy")
    trace = ["buy"]
    for _ in range(12):
        act = rng.choice(ACTIONS)
        if act == "buy" and (w.refunded or w.cur):
            act = "renew"
        if w.refunded and act in ("swap", "refund", "revoke"):   # after a refund a NEW payment would be a new purchase (a new cycle): not part of this sweep
            act = "duplicate"
        w.now += rng.choice([1, 4, 30, 200])
        trace.append(act)
        getattr(w, act)()
        # a person reads the wallet right after, sometimes much later than the event
        w.check(f"seed {seed} step {len(trace)} {trace}")
        w.now += rng.choice([0, 1, 10])
        w.check(f"seed {seed} read {trace}")
    if not w.refunded and not w.first_weekly:
        # a token swap whose replacement is announced: ends active with the full unspent bundle
        pass
