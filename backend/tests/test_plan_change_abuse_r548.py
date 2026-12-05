"""R548 (docs/PLAN_CHANGE_ABUSE_R548.md): every way a person could get more plan credits than they paid for, shown on the real engine with the fake Play (FakeGoogle). Each scenario runs with the guard OFF
(what production does today: the hole, in numbers) and ON (the fix). Credits are counted in the app's units (ledger scale 1 and 10: the amounts below are multiples of `pay.scale`). No network, no key."""
import pytest

from common import entitlements, pay_engine as eng, pay_google, plans, wallet
from tests.pay_fakes import play_sub, voided
from tests.pay_fixtures import DAY, OTHER, T0, USER, pay  # noqa: F401  (the fixture)
from tests.test_pay_google_r280 import SECRETS, TOK, TOK2, TOK3, buy, g, note, obf  # noqa: F401  (g is a fixture)
import pay_worker

TOK4 = "tok_max_DDDDDDDDDDDDDDDDDDDD"
GUARD = {"plan_abuse_guard_on": True}
OFF = {"plan_abuse_guard_on": False, "plan_first_cycle_weekly": False}
WEEKLY_FIRST = {"plan_first_cycle_weekly": True}
ORD = ["GPA.3300-%04d-0000-00000" % i for i in range(30)]


def cfg(pay, **kw):
    """The knobs as production has them today (the weekly release off, 4 Dec), then the scenario's."""
    base = {"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False, "purchases_google_on": True, "plan_weekly_release": False, "plan_abuse_guard_on": False, "plan_first_cycle_weekly": False}
    plans.set_config({**base, **kw})


def pc(now):
    return sum(b["remaining"] for b in wallet.balance(USER, now=now)["buckets"] if b["kind"] == "plan")


def pc_by(now):
    """Live plan credits by the plan that granted them (read from the wallet rows: the balance answer does not say which plan)."""
    out = {}
    for b in wallet._live_buckets(USER, now):
        if b["kind"] == "plan":
            out[b.get("plan")] = out.get(b.get("plan"), 0) + int(b["remaining"])
    return out


def S(pay):
    return pay.scale


def ent_at(now):
    return entitlements.effective(USER, now=now, unlimited=False)


def spend(n, now):
    wallet.charge(USER, n, now=now)


def buy_max(g, start=T0, expiry=None, token=TOK2, **kw):
    return buy(g, token, product="videomk_max", start=start, expiry=expiry or entitlements.add_months(start, 1), **kw)


def upgrade(g, now, *, frm=TOK, to=TOK2, expiry=None, order=ORD[2]):
    """Play's answer after Pro -> Max with CHARGE_PRORATED_PRICE: the old token replaced, a new linked token that starts now and keeps the billing date."""
    g.subs[frm].update(subscriptionState="SUBSCRIPTION_STATE_CANCELED", canceledStateContext={"replacementCancellation": {}})
    buy(g, to, product="videomk_max", start=now, expiry=expiry, linked=frm, order=order)
    return note(g, 4, token=to, product="videomk_max", now=now + 5)


# ============================================================================= (a) + (h) buy, spend, refund
@pytest.mark.parametrize("first_weekly", [False, True], ids=["bundle_at_once", "first_month_weekly"])
def test_a_h_buy_max_spend_everything_then_refund_exposure(g, pay, first_weekly):
    cfg(pay, **({"plan_first_cycle_weekly": True} if first_weekly else {}))
    buy_max(g, order=ORD[1])
    note(g, 4, token=TOK2, product="videomk_max", now=T0 + 60)
    have = pc(T0 + 70)
    assert have == (50 * S(pay) if first_weekly else 200 * S(pay))           # a quarter in week one, or the whole bundle at once
    spend(have, T0 + 100)                                                      # the abuser spends all that exists, at once
    r = pay_worker.process_google(voided(TOK2, ORD[1], product_type=1), g, SECRETS, now=T0 + 200)
    assert r["applied"] and r["state"] == "refunded" and r["used_credits"] == have
    assert pc(T0 + 210) == 0 and ent_at(T0 + 210)["plan"] == "free"
    assert wallet.balance(USER, now=T0 + 210)["balance"] >= 0                  # never a negative balance: the spent credits are the loss (a strike is recorded)
    assert eng.user_flags(USER)["strikes"] == 1
    # the real cost of the loss: one credit covers about USD 0.15 of real cost (R358): exposure per refunded Max purchase
    exposure = (have // S(pay)) * 0.15
    assert exposure == (7.5 if first_weekly else 30.0)


def test_a_refund_claws_back_what_is_left_of_all_plan_credits_even_of_an_older_plan(g, pay):
    cfg(pay)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    upgrade(g, T0 + 5 * DAY, expiry=entitlements.add_months(T0, 1))
    assert pc(T0 + 5 * DAY + 10) == 230 * S(pay)                               # Pro's 30 and Max's 200
    pay_worker.process_google(voided(TOK2, ORD[2], product_type=1), g, SECRETS, now=T0 + 5 * DAY + 100)
    assert pc(T0 + 5 * DAY + 110) == 0                                         # one refund of the Max order removes every plan credit left


# ============================================================================= (b) Pro -> Max upgrade
def test_b_upgrade_at_the_end_of_the_month_unguarded_gives_the_whole_max_bundle_on_top_of_pros(g, pay):
    cfg(pay)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    pro_end = entitlements.add_months(T0, 1)
    tc = pro_end - DAY                                                         # one day before Pro's billing date: Play charges about 1/31 of the USD 80 difference
    upgrade(g, tc, expiry=pro_end)
    assert pc_by(tc + 10) == {"pro": 30 * S(pay), "max": 200 * S(pay)}         # unguarded: the full bundle for about USD 2.6 (the hole)


def test_b_upgrade_guarded_gets_the_share_of_the_month_that_is_left(g, pay):
    cfg(pay, **GUARD)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    pro_end = entitlements.add_months(T0, 1)
    length = pro_end - entitlements.add_months(pro_end, -1)
    for days_before_end, token in ((DAY, TOK2), ):
        tc = pro_end - days_before_end
        upgrade(g, tc, expiry=pro_end)
        pct = (days_before_end * 100) // length
        assert pc_by(tc + 10)["max"] == (200 * S(pay)) * pct // 100 and pct == 3
    assert ent_at(tc + 10)["plan"] == "max"


def test_b_upgrade_mid_month_guarded_is_half_a_bundle_and_the_next_month_is_whole(g, pay):
    cfg(pay, **GUARD)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    pro_end = entitlements.add_months(T0, 1)
    length = pro_end - entitlements.add_months(pro_end, -1)
    tc = pro_end - length // 2
    upgrade(g, tc, expiry=pro_end)
    half = (200 * S(pay)) * 50 // 100
    assert abs(pc_by(tc + 10)["max"] - half) <= 4 * S(pay)
    t2 = entitlements.add_months(tc, 1) + 100                                  # the next monthly date of the new anchor: Play has renewed (USD 100): the whole bundle
    g.subs[TOK2].update(lineItems=play_sub(TOK2, product="videomk_max", expiry=entitlements.add_months(pro_end, 1))["lineItems"])
    note(g, 2, token=TOK2, product="videomk_max", now=t2)
    assert pc_by(t2 + 10)["max"] >= 200 * S(pay)


def test_b_upgrade_right_after_buying_pro_is_still_a_whole_bundle_because_the_whole_price_is_paid(g, pay):
    cfg(pay, **GUARD)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    upgrade(g, T0 + 120, expiry=entitlements.add_months(T0, 1))                # two minutes in: Play charges about the whole difference
    assert pc_by(T0 + 200)["max"] >= 190 * S(pay)


# ============================================================================= (c) Max -> Pro -> Max loops, and what the owner saw
def downgrade_at_renewal(g, t1, *, order=ORD[3]):
    g.subs[TOK2].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED", canceledStateContext={"replacementCancellation": {}})
    buy(g, TOK3, product="videomk_pro", start=t1, expiry=entitlements.add_months(t1, 1), linked=TOK2, order=order)
    note(g, 4, token=TOK3, now=t1 + 20)


def test_c_after_max_to_pro_unguarded_the_whole_unspent_max_bundle_stays_under_a_pro_plan_the_owner_case(g, pay):
    cfg(pay)
    buy_max(g, order=ORD[1])
    note(g, 4, token=TOK2, product="videomk_max", now=T0 + 60)
    t1 = entitlements.add_months(T0, 1)
    downgrade_at_renewal(g, t1)
    assert ent_at(t1 + 30)["plan"] == "pro"
    assert pc_by(t1 + 30) == {"max": 200 * S(pay)}                             # Pro's own bundle was refused by the cap (Max credits count), and the Max credits stay
    # by the design (docs/PLANS.md: credits keep their own end date). It is the only way to hold 200 under a plan that gives 30.


def test_c_after_max_to_pro_guarded_the_plan_credits_above_pros_cap_are_removed(g, pay):
    cfg(pay, **GUARD)
    buy_max(g, order=ORD[1])
    note(g, 4, token=TOK2, product="videomk_max", now=T0 + 60)
    t1 = entitlements.add_months(T0, 1)
    downgrade_at_renewal(g, t1)
    assert pc(t1 + 30) == 30 * S(pay)                                          # what a Pro month holds
    assert pc(t1 + 30) == pc(t1 + 40)                                          # idempotent


def test_c_downgrade_keeps_what_pro_would_hold_when_the_max_credits_were_spent(g, pay):
    cfg(pay, **GUARD)
    buy_max(g, order=ORD[1])
    note(g, 4, token=TOK2, product="videomk_max", now=T0 + 60)
    spend(190 * S(pay), T0 + 100)                                              # 10 credits left of the Max month
    t1 = entitlements.add_months(T0, 1)
    downgrade_at_renewal(g, t1)
    assert pc(t1 + 30) == 30 * S(pay)                                          # the 10 stay and Pro's cap fills with Pro's own credits: never below the Pro month


def test_c_loop_max_pro_max_unguarded_reaches_the_cap_and_guarded_pays_for_each_bundle(g, pay):
    cfg(pay)
    buy_max(g, order=ORD[1])
    note(g, 4, token=TOK2, product="videomk_max", now=T0 + 60)
    t1 = entitlements.add_months(T0, 1)
    downgrade_at_renewal(g, t1)
    # immediately Pro -> Max again: Play charges the prorated difference (about USD 80 of 100 at the start of the month)
    g.subs[TOK3].update(subscriptionState="SUBSCRIPTION_STATE_CANCELED", canceledStateContext={"replacementCancellation": {}})
    buy(g, TOK4, product="videomk_max", start=t1 + 3600, expiry=entitlements.add_months(t1, 1), linked=TOK3, order=ORD[4])
    note(g, 4, token=TOK4, product="videomk_max", now=t1 + 3700)
    assert pc(t1 + 3800) == 400 * S(pay)                                       # unguarded: Max cap (the 200 left over plus a fresh 200)
    # a grant is keyed by plan, anchor and month: one bundle per anchor, a new anchor per upgrade (the next test shows the proration that bounds it)
    keys = [k for k in _plan_keys()]
    assert len(keys) == len(set(keys))


def _plan_keys():
    import boto3
    t = boto3.resource("dynamodb", region_name="us-west-2").Table("Wallet")
    return [i["sk"] for i in t.query(KeyConditionExpression=boto3.dynamodb.conditions.Key("user_id").eq(USER))["Items"] if i["sk"].startswith("PLAN#")]


def test_c_the_owner_sequence_buy_max_and_play_replaces_it_with_pro_36_seconds_later(g, pay):
    """Prod, 5 Dec 2026, licence tester: Max bought 00:54:07, Pro token linked to it from 00:54:43, balance still Max-sized."""
    cfg(pay)
    buy_max(g, expiry=T0 + 300, order=ORD[1])                                  # a test purchase: a 5 minute period
    note(g, 4, token=TOK2, product="videomk_max", now=T0 + 10)
    g.subs[TOK2].update(subscriptionState="SUBSCRIPTION_STATE_CANCELED", canceledStateContext={"replacementCancellation": {}})
    buy(g, TOK3, product="videomk_pro", start=T0 + 46, expiry=T0 + 346, linked=TOK2, order=ORD[2])
    note(g, 4, token=TOK3, now=T0 + 50)
    assert ent_at(T0 + 60)["plan"] == "pro" and pc_by(T0 + 60) == {"max": 200 * S(pay)}   # what the owner saw: 2000 under Pro
    cfg(pay, **GUARD)                                                          # the guard on: the next wallet read trims it to what a Pro month holds
    assert pc(T0 + 70) == 30 * S(pay)


# ============================================================================= (d) cancel and resubscribe
def test_d_cancel_and_resubscribe_with_a_linked_token_keeps_the_anchor_and_gives_no_second_bundle(g, pay):
    cfg(pay)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    t1 = T0 + 20 * DAY
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED", lineItems=[play_sub(TOK, expiry=t1)["lineItems"][0]])
    buy(g, TOK3, start=t1, expiry=t1 + 30 * DAY, linked=TOK, order=ORD[5])
    note(g, 4, token=TOK3, now=t1 + 60)
    assert pc(t1 + 100) == 30 * S(pay)                                         # Pro's bundle of the month, not two


def test_d_cancel_and_resubscribe_a_new_token_after_the_end_is_a_new_paid_month_and_the_old_credits_are_gone(g, pay):
    cfg(pay)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    t1 = entitlements.add_months(T0, 1)
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED")
    note(g, 13, now=t1 + 10)
    assert pc(t1 + 20) == 0                                                    # ended: unused plan credits removed
    buy(g, TOK3, start=t1 + 60, expiry=entitlements.add_months(t1, 1), order=ORD[6])
    note(g, 4, token=TOK3, now=t1 + 100)
    assert pc(t1 + 200) == 30 * S(pay)                                         # a fresh month that was paid for


def test_d_two_live_tokens_of_one_plan_cannot_hold_more_than_the_plans_cap(g, pay):
    cfg(pay)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    buy(g, TOK3, start=T0 + 120, order=ORD[7])
    r = note(g, 4, token=TOK3, now=T0 + 130)
    assert r["duplicates"] and pc(T0 + 200) == 30 * S(pay)                     # Pro's cap is 30: the second bundle finds the plan full


# ============================================================================= (e) accounts
def test_e_a_google_purchase_cannot_be_claimed_by_a_second_videomk_account(g, pay):
    cfg(pay)
    buy(g, order=ORD[1])                                                       # carries USER's obfuscated id
    pay_google.link_obfuscated(obf(OTHER), OTHER)
    with pytest.raises(Exception) as e:
        pay_google.verify_purchase(g, OTHER, TOK, SECRETS, now=T0 + 60)
    assert getattr(e.value, "code", "") == "belongs_to_another_account"
    assert entitlements.get(OTHER) is None and eng.get_sub("google", pay_google.sub_id(TOK)) is None


def test_e_one_purchase_gives_credits_to_exactly_one_account_even_when_another_asks_first(g, pay):
    cfg(pay)
    buy(g, order=ORD[1])
    pay_google.link_obfuscated(obf(OTHER), OTHER)
    with pytest.raises(Exception):
        pay_google.verify_purchase(g, OTHER, TOK, SECRETS, now=T0 + 50)
    pay_google.verify_purchase(g, USER, TOK, SECRETS, now=T0 + 60)
    assert pc(T0 + 70) == 30 * S(pay) and entitlements.get(OTHER) is None


# ============================================================================= (f) grace and hold
def grace_case(g, pay):
    """Pro paid for the first month and spent; the renewal payment fails: Play keeps the plan in grace and moves expiryTime through it (the engine reads the end from there)."""
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    spend(30 * S(pay), T0 + 100)
    t1 = entitlements.add_months(T0, 1)
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_IN_GRACE_PERIOD", lineItems=[play_sub(TOK, expiry=t1 + 16 * DAY, order=ORD[8])["lineItems"][0]], latestOrderId=ORD[8])
    note(g, 6, now=t1 + DAY)
    return t1


@pytest.mark.parametrize("guard", [False, True], ids=["unguarded", "guarded"])
def test_f_grace_period_a_failed_payment_and_the_next_bundle(g, pay, guard):
    cfg(pay, **(GUARD if guard else {}))
    t1 = grace_case(g, pay)
    e = ent_at(t1 + DAY + 10)
    assert e["plan"] == "pro" and e["state"] == "grace"
    got = pc(t1 + DAY + 30)
    assert got == (0 if guard else 30 * S(pay))                                # unguarded: a bundle for the month whose payment failed (Pro: USD 4.5 of cost; Max: USD 30)
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_ON_HOLD")
    note(g, 5, now=t1 + 17 * DAY)
    assert pc(t1 + 17 * DAY + 10) == 0 and ent_at(t1 + 17 * DAY + 10)["plan"] == "free"   # on hold: the plan and what is left of its credits end


def test_f_grace_then_recovered_gives_the_bundle_once(g, pay):
    cfg(pay, **GUARD)
    t1 = grace_case(g, pay)
    g.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_ACTIVE", lineItems=[play_sub(TOK, start=t1, expiry=entitlements.add_months(t1, 1), order=ORD[9])["lineItems"][0]], latestOrderId=ORD[9])
    note(g, 1, now=t1 + 2 * DAY)
    assert pc(t1 + 2 * DAY + 10) == 30 * S(pay)


# ============================================================================= (g) licence-tester renewals every few minutes
def test_g_test_renewals_every_five_minutes_give_one_bundle_not_one_per_renewal(g, pay):
    cfg(pay)
    buy(g, start=T0, expiry=T0 + 300, test=True, order=ORD[10])
    note(g, 4, now=T0 + 10)
    for i in range(1, 7):
        g.subs[TOK].update(lineItems=[play_sub(TOK, expiry=T0 + 300 * (i + 1), order=ORD[10] + f"..{i}")["lineItems"][0]])
        note(g, 2, now=T0 + 300 * i + 20)
    assert pc(T0 + 2000) == 30 * S(pay)                                        # only testers get these renewals; each one is free of charge to them, and it still grants once per monthly date


# ============================================================================= knobs
def test_the_new_knobs_default_to_the_stage_default_and_a_stored_value_wins(monkeypatch):
    plans.set_config({})
    assert plans.config()["plan_abuse_guard_on"] is False and plans.config()["plan_first_cycle_weekly"] is False
    monkeypatch.setenv("PLANS_PLAN_ABUSE_GUARD_DEFAULT", "1")
    monkeypatch.setenv("PLANS_FIRST_CYCLE_WEEKLY_DEFAULT", "1")
    assert plans.config()["plan_abuse_guard_on"] is True and plans.config()["plan_first_cycle_weekly"] is True
    plans.set_config({"plan_abuse_guard_on": False})
    assert plans.config()["plan_abuse_guard_on"] is False
    plans.set_config(None)


def test_first_cycle_weekly_only_for_a_new_purchase_and_only_the_first_month(g, pay):
    cfg(pay, **WEEKLY_FIRST)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    q = wallet.tranches(30 * S(pay))[0]                                        # Pro: 7 + 7 + 7 + 9 (x10 at the larger scale: 75, 75, 75, 75)
    assert pc(T0 + 70) == q
    assert pc(T0 + 8 * DAY) == 2 * q
    assert pc(T0 + 22 * DAY) == 30 * S(pay)
    t1 = entitlements.add_months(T0, 1)
    g.subs[TOK].update(lineItems=[play_sub(TOK, expiry=entitlements.add_months(t1, 1), order=ORD[11])["lineItems"][0]])
    note(g, 2, now=t1 + 60)
    assert pc(t1 + 100) == 30 * S(pay)                                         # the second month comes whole and at once
    rel = wallet.next_plan_release(ent_at(t1 + 100), now=t1 + 100)
    assert rel == {}                                                           # no weekly parts after the first month


@pytest.mark.parametrize("knobs", [{}, GUARD], ids=["off", "guard"])
def test_the_guard_changes_nothing_for_a_plain_first_purchase_and_renewal(g, pay, knobs):
    cfg(pay, **knobs)
    buy(g, order=ORD[1])
    note(g, 4, now=T0 + 60)
    assert pc(T0 + 70) == 30 * S(pay)
    t1 = entitlements.add_months(T0, 1)
    g.subs[TOK].update(lineItems=[play_sub(TOK, expiry=entitlements.add_months(t1, 1), order=ORD[11])["lineItems"][0]])
    note(g, 2, now=t1 + 60)
    assert pc(t1 + 100) == 30 * S(pay)                                         # Pro: 30, no rollover: the old bundle ended, the new one is whole


# ============================================================================= web and Apple: the same row moves to a higher plan
@pytest.mark.parametrize("guard", [False, True], ids=["unguarded", "guarded"])
def test_a_store_that_upgrades_the_same_subscription_row_gets_the_same_rule(pay, guard):
    from tests.pay_fixtures import upd
    cfg(pay, **(GUARD if guard else {}))
    eng.apply_update(upd("pro_monthly", sub="s1", start=T0, snap=T0), now=T0 + 5)
    tc = T0 + 25 * DAY
    end = entitlements.add_months(T0, 1)
    eng.apply_update(upd("max_monthly", sub="s1", start=entitlements.add_months(end, -1), end=end, snap=tc, change_at=tc), now=tc + 5)
    got = pc_by(tc + 10)["max"]
    left = (end - tc) * 100 // (end - entitlements.add_months(end, -1))
    assert got == ((200 * S(pay)) * left // 100 if guard else 200 * S(pay))


# ============================================================================= an answer without an end date
@pytest.mark.parametrize("guard", [False, True], ids=["unguarded", "guarded"])
def test_a_live_state_without_an_expiry_time_never_gives_a_plan_with_no_end(g, pay, guard):
    """Prod 5 Dec 2026: the Pro row written for the owner's replacement token had no period_end (a plan with no end date gets a bundle every month). With the guard such an answer grants nothing until Play sends the end."""
    cfg(pay, **(GUARD if guard else {}))
    buy(g, order=ORD[1])
    item = g.subs[TOK]["lineItems"][0]
    item.pop("expiryTime")
    note(g, 4, now=T0 + 60)
    if guard:
        assert ent_at(T0 + 70)["plan"] == "free" and pc(T0 + 70) == 0
        g.subs[TOK]["lineItems"][0]["expiryTime"] = play_sub(TOK)["lineItems"][0]["expiryTime"]
        note(g, 2, now=T0 + 100)
        assert ent_at(T0 + 110)["plan"] == "pro" and pc(T0 + 110) == 30 * S(pay)
    else:
        assert ent_at(T0 + 70)["plan"] == "pro" and ent_at(T0 + 70)["period_end"] is None   # the hole: no end
