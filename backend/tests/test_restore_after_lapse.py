"""Replay of the owner's account (5 Dec 2026, prod): a Play licence-tester Max token ends at its sixth renewal, Play creates a linked token a few seconds or minutes later. Fake Google, no network, no spend."""
import pytest

from common import entitlements, plans, wallet
from tests.pay_fakes import play_sub
from tests.pay_fixtures import DAY, T0, USER, pay  # noqa: F401
from tests.test_pay_google_r280 import TOK, TOK2, g, note, obf, plan_credits  # noqa: F401
from tests.test_pay_google_r280 import ent  # noqa: F401

P = 300   # a test subscription renews every 5 minutes
S = T0


@pytest.fixture
def nz(g, pay):  # noqa: F811
    plans.set_config({"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False, "purchases_google_on": True, "never_zero_on": True, "plan_weekly_release": False})
    return g


def max_token(g, renewals):
    g.subs[TOK2] = play_sub(TOK2, obf=obf(), product="videomk_max", start=S, expiry=S + P * (renewals + 1), order=f"GPA.1..{renewals}", test=True, ack="ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED")


def expire_max(g, at):
    g.subs[TOK2].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED", canceledStateContext={"replacementCancellation": {}})
    note(g, 13, token=TOK2, product="videomk_max", now=at)


def linked(g, start, with_expiry, plan="videomk_max"):
    sub = play_sub(TOK, obf=obf(), product=plan, linked=TOK2, order="GPA.2", start=start, expiry=start + P, test=True, ack="ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED")
    if not with_expiry:
        sub["lineItems"][0].pop("expiryTime")
    g.subs[TOK] = sub


def start_max(g):
    max_token(g, 0)
    note(g, 4, token=TOK2, product="videomk_max", now=S + 5)
    return plan_credits(S + 6)


@pytest.mark.parametrize("with_expiry", [True, False])
@pytest.mark.parametrize("gap", [5, 300])
def test_replay_swap_never_leaves_an_active_max_with_zero_credits(nz, with_expiry, gap):
    granted = start_max(nz)
    assert granted > 0
    for k in range(1, 6):   # five renewals, nothing is spent
        max_token(nz, k)
        note(nz, 2, token=TOK2, product="videomk_max", now=S + P * k + 3, mid=f"r{k}")
    end = S + P * 6
    max_token(nz, 5)
    expire_max(nz, end + 6)                                  # the old token ends; the new one is not known yet
    linked(nz, end + 3, with_expiry)
    note(nz, 4, token=TOK, product="videomk_max", now=end + 6 + gap, mid="new")
    now = end + 6 + gap + 2
    e = ent(now)
    assert e["plan"] == "max" and e["grants_credits"], e
    assert plan_credits(now) == granted, "active Max with fewer credits than granted minus spent"


# ----------------------------------------------------------------------------- what is spent stays spent, what is refunded stays refunded, a real end stays an end
def _swap_with_gap(nz, with_expiry=True, gap=60):
    end = S + P
    max_token(nz, 0)
    expire_max(nz, end + 6)
    linked(nz, end + 3, with_expiry)
    note(nz, 4, token=TOK, product="videomk_max", now=end + 6 + gap, mid="new")
    return end + 6 + gap + 2


def test_credits_spent_before_the_lapse_stay_spent_the_rest_comes_back(nz):
    granted = start_max(nz)
    spent = 7 * plans.credit_scale()
    wallet.charge(USER, spent, now=S + 20)
    assert plan_credits(S + 21) == granted - spent
    now = _swap_with_gap(nz)
    assert plan_credits(now) == granted - spent


def test_the_restore_is_idempotent_and_never_a_second_bundle(nz):
    granted = start_max(nz)
    now = _swap_with_gap(nz)
    for i in range(5):
        assert plan_credits(now + i) == granted
    total = sum(int(b["granted"]) for b in wallet._table().scan()["Items"] if b.get("kind") == "plan")
    assert total == granted


def test_a_real_expiry_with_nothing_coming_back_stays_ended(nz):
    start_max(nz)
    expire_max(nz, S + P + 6)
    for i in range(4):
        assert plan_credits(S + P + 100 + i * 3600) == 0
    assert ent(S + P + 100)["plan"] == "free"


def test_a_refunded_bucket_is_not_restored_by_an_active_plan(nz):
    granted = start_max(nz)
    assert wallet.revoke_plan_credits(USER, now=S + 30) == granted         # the refund paths revoke with why "refund" (the default)
    e = entitlements.effective(USER, now=S + 40, unlimited=False)
    assert e["grants_credits"] and plan_credits(S + 40) == 0               # active again, but the refunded credits do not come back by themselves


def test_buckets_revoked_before_the_fix_are_left_to_the_repair_script(nz):
    granted = start_max(nz)
    tab = wallet._table()
    b = next(x for x in tab.scan()["Items"] if x.get("kind") == "plan")
    wallet.revoke_plan_credits(USER, now=S + 30, why="lapse")
    tab.update_item(Key={"user_id": USER, "sk": b["sk"]}, UpdateExpression="REMOVE revoked_why")   # what the old code wrote
    assert plan_credits(S + 40) == 0                                        # the automatic path leaves it
    p, anchor = plans.PLANS["max"], int(entitlements.get(USER)["anchor"])
    assert wallet.restore_lapsed_plan_credits(USER, p, anchor, now=S + 50, only_untagged=True, dry=True) == granted
    assert plan_credits(S + 51) == 0                                        # a dry run writes nothing
    assert wallet.restore_lapsed_plan_credits(USER, p, anchor, now=S + 52, only_untagged=True) == granted
    assert plan_credits(S + 53) == granted
    assert wallet.restore_lapsed_plan_credits(USER, p, anchor, now=S + 54, only_untagged=True) == 0   # idempotent
    assert wallet.restore_lapsed_plan_credits(USER, p, anchor + 1, now=S + 55, only_untagged=True, dry=True) == 0


def test_a_bucket_of_another_anchor_or_past_its_own_end_is_not_restored(nz):
    start_max(nz)
    anchor = int(entitlements.get(USER)["anchor"])
    wallet.revoke_plan_credits(USER, now=S + 30, why="lapse")
    p = plans.PLANS["max"]
    assert wallet.restore_lapsed_plan_credits(USER, p, anchor + 60, now=S + 40, dry=True) == 0
    assert wallet.restore_lapsed_plan_credits(USER, p, anchor, now=entitlements.add_months(anchor, 3), dry=True) == 0


def test_without_the_knob_nothing_is_restored(nz):
    plans.set_config({**plans.config(), "never_zero_on": False})
    start_max(nz)
    _swap_with_gap(nz)
    assert plan_credits(S + P + 100) == 0
