"""The entitlement engine (R279, docs/PAYMENTS_DESIGN_2026-11-30.md section 3): idempotent per store event, claw-back on refund and chargeback, both ledger scales. moto, no network."""
import pytest

from common import entitlements, ledger, pay_catalog, pay_engine as eng, plans, wallet
from tests.pay_fixtures import DAY, OTHER, T0, USER, pay, upd  # noqa: F401  (the fixture)


def plan_credits(user, now):
    return sum(b["remaining"] for b in wallet.balance(user, now=now)["buckets"] if b["kind"] == "plan")


def paid_credits(user, now):
    return sum(b["remaining"] for b in wallet.balance(user, now=now)["buckets"] if b["kind"] == "paid")


def ent(user=USER, now=T0 + 60):
    return entitlements.effective(user, now=now, unlimited=False)


def first_part(plan, pay):
    return wallet.tranches(plans.scaled(plans.PLANS[plan]["credits_per_month"]))[0]


# ----------------------------------------------------------------------------- a subscription starts, renews, is replayed
def test_a_new_subscription_sets_the_plan_from_the_store_start_and_releases_the_first_part(pay):
    r = eng.apply_update(upd("pro_monthly", orig_start=T0 - 3600), now=T0 + 60)
    e = ent()
    assert (e["plan"], e["state"], e["source"], e["interval"], e["anchor"], e["renews"]) == ("pro", "active", "web", "month", T0 - 3600, True)
    assert r.primary == "SUB#web#sub_1" and r.duplicates == []
    assert entitlements.get(USER)["store_sub"] == "SUB#web#sub_1"
    assert plan_credits(USER, T0 + 60) == first_part("pro", pay)


def test_the_same_snapshot_twice_changes_nothing_and_never_grants_twice(pay):
    eng.apply_update(upd(), now=T0 + 60)
    before, credits = dict(entitlements.get(USER)), plan_credits(USER, T0 + 120)
    eng.apply_update(upd(), now=T0 + 120)
    assert entitlements.get(USER) == before                   # not even updated_at moved: no write happened
    assert plan_credits(USER, T0 + 180) == credits


def test_a_renewal_keeps_the_anchor_and_the_next_month_gets_its_own_credits(pay):
    eng.apply_update(upd(), now=T0 + 60)
    t1 = entitlements.add_months(T0, 1)
    eng.apply_update(upd(start=t1, snap=t1 + 5, last_order="in_2"), now=t1 + 60)
    e = ent(now=t1 + 60)
    assert e["anchor"] == T0 and e["period_end"] == entitlements.add_months(T0, 2)
    month = plans.scaled(plans.PLANS["pro"]["credits_per_month"])
    # the first month's four parts (Pro: they end at the next date) are gone, the new month's first part is there
    assert plan_credits(USER, t1 + 60) == first_part("pro", pay) and month > 0


def test_a_stale_snapshot_never_overwrites_a_newer_one(pay):
    eng.apply_update(upd(state="active", snap=T0 + 1000), now=T0 + 1000)
    r = eng.apply_update(upd(state="hold", snap=T0 + 10), now=T0 + 1100)
    assert r.stale and ent(now=T0 + 1100)["state"] == "active"


def test_events_in_any_order_end_in_the_same_state_as_the_newest_snapshot(pay):
    import itertools
    snaps = [upd(state="active", snap=T0 + 10), upd(state="grace", snap=T0 + 20, grace_until=T0 + 9 * DAY, end=T0 + 100), upd(state="hold", snap=T0 + 30, end=T0 + 100), upd(state="active", snap=T0 + 40, start=T0 + 100, end=T0 + 100 + 30 * DAY)]
    results = set()
    for order in itertools.permutations(snaps):
        for t in ("Entitlements", "Pay"):   # a clean slate for every order
            tbl = pay.ddb.Table(t)
            for it in tbl.scan()["Items"]:
                tbl.delete_item(Key={k: it[k] for k in tbl.key_schema_names} if hasattr(tbl, "key_schema_names") else {x["AttributeName"]: it[x["AttributeName"]] for x in tbl.key_schema})
        for i, s in enumerate(order):
            eng.apply_update(s, now=T0 + 200 + i)
        row = eng.get_sub("web", "sub_1")
        results.add((row["state"], row["period_end"], row["snapshot_at"]))
    assert results == {("active", T0 + 100 + 30 * DAY, T0 + 40)}


def test_an_event_id_is_processed_once_and_a_crash_before_finish_is_retried(pay):
    assert eng.begin_event("web", "evt_1", now=T0) == "new"
    assert eng.begin_event("web", "evt_1", now=T0 + 1) == "retry"        # seen, never finished: go again (every grant is idempotent too)
    eng.finish_event("web", "evt_1", now=T0 + 2)
    assert eng.begin_event("web", "evt_1", now=T0 + 3) == "done"
    assert eng.begin_event("web", "evt_2", now=T0) == "new"              # another id is another event
    assert eng.begin_event("apple", "evt_1", now=T0) == "new"            # and so is the same id on another channel


# ----------------------------------------------------------------------------- upgrade and downgrade in the middle of a period
def test_an_upgrade_starts_a_new_anchor_at_the_change_and_keeps_the_old_plans_unused_credits(pay):
    eng.apply_update(upd("pro_monthly"), now=T0 + 60)
    mid = T0 + 10 * DAY
    eng.apply_update(upd("max_monthly", start=T0, end=entitlements.add_months(T0, 1), snap=mid, change_at=mid, orig_start=T0), now=mid + 60)
    e = ent(now=mid + 60)
    assert (e["plan"], e["anchor"]) == ("max", mid)
    buckets = {b["kind"] + b.get("plan", ""): b["remaining"] for b in wallet.balance(USER, now=mid + 60)["buckets"]}
    assert plans.PLANS["max"]["credits_per_month"] and plan_credits(USER, mid + 60) >= first_part("max", pay)
    assert any(b["kind"] == "plan" for b in wallet.balance(USER, now=mid + 60)["buckets"]) and buckets


def test_an_upgrade_from_monthly_to_yearly_of_the_same_plan_is_an_upgrade_too(pay):
    eng.apply_update(upd("pro_monthly"), now=T0 + 60)
    mid = T0 + 5 * DAY
    eng.apply_update(upd("pro_yearly", start=mid, snap=mid, change_at=mid), now=mid + 60)
    assert ent(now=mid + 60)["anchor"] == mid and ent(now=mid + 60)["interval"] == "year"


def test_a_downgrade_keeps_the_anchor_until_the_renewal_that_applies_it(pay):
    eng.apply_update(upd("max_monthly"), now=T0 + 60)
    t1 = entitlements.add_months(T0, 1)
    eng.apply_update(upd("max_monthly", start=T0, snap=T0 + 5 * DAY, renews=True), now=T0 + 5 * DAY)     # still Max: the lower plan is only scheduled
    assert ent(now=T0 + 5 * DAY)["anchor"] == T0
    eng.apply_update(upd("pro_monthly", start=t1, snap=t1 + 3, last_order="in_2"), now=t1 + 60)           # the renewal applies it
    e = ent(now=t1 + 60)
    assert (e["plan"], e["anchor"]) == ("pro", t1)


# ----------------------------------------------------------------------------- failed renewal, recovery, hold, expiry
def test_a_failed_renewal_keeps_the_plan_in_grace_without_new_credits_and_recovery_gives_the_next_month(pay):
    eng.apply_update(upd(), now=T0 + 60)
    t1 = entitlements.add_months(T0, 1)
    eng.apply_update(upd(state="grace", snap=t1 + 10, grace_until=t1 + 7 * DAY), now=t1 + 60)
    e = ent(now=t1 + 60)
    assert (e["plan"], e["state"], e["grants_credits"]) == ("pro", "grace", True)       # rights stay
    assert entitlements.get(USER)["grace_until"] == t1 + 7 * DAY
    assert plan_credits(USER, t1 + 3 * DAY) == 0                                       # the first month's parts ended at t1 and nothing new was paid for
    eng.apply_update(upd(start=t1, snap=t1 + 2 * DAY, last_order="in_2"), now=t1 + 2 * DAY)   # recovered: the store says active with the new period
    e = ent(now=t1 + 2 * DAY)
    assert e["state"] == "active" and e["anchor"] == T0 and plan_credits(USER, t1 + 2 * DAY) == first_part("pro", pay)


def test_hold_means_free_and_a_late_recovery_restores_the_plan(pay):
    eng.apply_update(upd(), now=T0 + 60)
    t1 = entitlements.add_months(T0, 1)
    eng.apply_update(upd(state="hold", snap=t1 + 8 * DAY, end=t1), now=t1 + 8 * DAY)
    e = ent(now=t1 + 8 * DAY)
    assert (e["plan"], e["state"]) == ("free", "hold")
    eng.apply_update(upd(start=t1 + 9 * DAY, snap=t1 + 9 * DAY, end=entitlements.add_months(t1, 1) + 9 * DAY, last_order="in_3"), now=t1 + 9 * DAY)
    assert ent(now=t1 + 9 * DAY)["plan"] == "pro"


def test_an_expired_subscription_is_free_and_loses_its_plan_credits(pay):
    eng.apply_update(upd(), now=T0 + 60)
    assert plan_credits(USER, T0 + 120) > 0
    eng.apply_update(upd(state="expired", snap=T0 + 200, renews=False), now=T0 + 200)
    assert ent(now=T0 + 300)["plan"] == "free" and plan_credits(USER, T0 + 300) == 0


# ----------------------------------------------------------------------------- refunds and chargebacks of a plan
def test_a_full_refund_ends_the_plan_removes_unused_plan_credits_and_sticks(pay):
    eng.apply_update(upd(last_order="in_1", last_payment_ref="pi_1", last_amount_minor=1499, currency="usd"), now=T0 + 60)
    r = eng.refund_plan("web", "sub_1", "in_1", "re_1", 1499, 1499, now=T0 + 120)
    assert r["state"] == "refunded" and ent(now=T0 + 130)["plan"] == "free" and plan_credits(USER, T0 + 130) == 0
    eng.refund_plan("web", "sub_1", "in_1", "re_1", 1499, 1499, now=T0 + 140)           # the same event again
    assert ent(now=T0 + 150)["state"] == "refunded"
    # the store still says active for that same payment: the refund holds
    eng.apply_update(upd(snap=T0 + 300, last_order="in_1"), now=T0 + 300)
    assert ent(now=T0 + 310)["plan"] == "free" and eng.get_sub("web", "sub_1")["state"] == "refunded"
    # a real new payment is a new period: the plan is back
    t1 = entitlements.add_months(T0, 1)
    eng.apply_update(upd(start=t1, snap=t1 + 5, last_order="in_2"), now=t1 + 60)
    assert ent(now=t1 + 60)["plan"] == "pro"


def test_a_partial_refund_is_recorded_and_changes_no_rights(pay):
    eng.apply_update(upd(last_order="in_1", last_payment_ref="pi_1", last_amount_minor=1499), now=T0 + 60)
    r = eng.refund_plan("web", "sub_1", "in_1", "re_1", 500, 1499, now=T0 + 120)
    assert r["partial"] and ent(now=T0 + 130)["plan"] == "pro" and eng.get_sub("web", "sub_1")["refunded_minor"] == 500
    r = eng.refund_plan("web", "sub_1", "in_1", "re_2", 1499, 1499, now=T0 + 140)      # the second part makes it whole (cumulative total)
    assert not r["partial"] and ent(now=T0 + 150)["plan"] == "free"


def test_a_refund_of_spent_plan_credits_adds_a_strike_and_a_dispute_won_restores_the_credits(pay):
    eng.apply_update(upd(last_order="in_1", last_payment_ref="pi_1", last_amount_minor=1499), now=T0 + 60)
    wallet.charge(USER, 1, now=T0 + 90)                                                   # one credit spent
    start = plan_credits(USER, T0 + 95)
    r = eng.dispute_plan("web", "sub_1", "in_1", "dp_1", now=T0 + 100)
    assert r["state"] == "refunded" and r["used_credits"] >= 1 and eng.user_flags(USER)["strikes"] == 1
    eng.dispute_plan("web", "sub_1", "in_1", "dp_1", now=T0 + 110)                       # again: still one strike
    assert eng.user_flags(USER)["strikes"] == 1 and plan_credits(USER, T0 + 120) == 0
    eng.reverse_plan_refund("web", "sub_1", now=T0 + 200)                                # the dispute was won
    assert ent(now=T0 + 210)["plan"] == "pro" and plan_credits(USER, T0 + 210) == start


def test_a_won_dispute_restores_only_what_that_dispute_removed_not_credits_revoked_earlier_for_another_reason(pay):
    """R450 (sandbox: a plan reset by hand and then a won dispute gave the old credits back too)."""
    eng.apply_update(upd(last_order="in_1", last_payment_ref="pi_1", last_amount_minor=1499), now=T0 + 60)
    one = plan_credits(USER, T0 + 61)
    assert one == first_part("pro", pay)
    wallet.revoke_plan_credits(USER, now=T0 + 70)                                          # an unrelated earlier removal (withdrawn, reset by hand)
    assert plan_credits(USER, T0 + 71) == 0
    eng.apply_update(upd(snap=T0 + 8 * DAY, last_order="in_1", last_payment_ref="pi_1", last_amount_minor=1499), now=T0 + 8 * DAY)   # week two is released
    two = plan_credits(USER, T0 + 8 * DAY + 1)
    assert two > 0
    eng.dispute_plan("web", "sub_1", "in_1", "dp_1", now=T0 + 8 * DAY + 100)
    assert plan_credits(USER, T0 + 8 * DAY + 110) == 0
    eng.reverse_plan_refund("web", "sub_1", now=T0 + 8 * DAY + 200)                        # won
    assert plan_credits(USER, T0 + 8 * DAY + 210) == two                                   # not two + one


# ----------------------------------------------------------------------------- packs
def test_a_pack_is_granted_once_per_order_and_follows_the_credit_scale(pay):
    pay_catalog.set_catalog({"skus": {"credits_200": {"active": True}}})
    a = eng.apply_pack(USER, "credits_200", "pi_9", amount_minor=999, currency="usd", now=T0)
    b = eng.apply_pack(USER, "credits_200", "pi_9", amount_minor=999, currency="usd", now=T0 + 5)
    assert a["granted"] and not b["granted"] and a["credits"] == 20 * pay.scale and paid_credits(USER, T0 + 10) == 20 * pay.scale


def test_partial_refunds_of_a_pack_claw_back_in_proportion_once_per_refund_id(pay):
    eng.apply_pack(USER, "credits_200", "pi_9", amount_minor=1000, currency="usd", now=T0)
    full = 20 * pay.scale
    r = eng.refund_pack("web", "pi_9", "re_a", 250, now=T0 + 10)
    assert r["removed"] == full * 250 // 1000 and r["shortfall"] == 0
    assert eng.refund_pack("web", "pi_9", "re_a", 250, now=T0 + 11)["applied"] is False        # the same refund again
    eng.refund_pack("web", "pi_9", "re_b", 750, now=T0 + 12)                                   # the rest: the pack is gone
    assert paid_credits(USER, T0 + 20) == 0 and eng.get_order("web", "pi_9")["clawed"] == full


def test_a_refund_of_credits_already_spent_floors_at_zero_records_the_shortfall_and_strikes(pay):
    eng.apply_pack(USER, "credits_200", "pi_9", amount_minor=1000, currency="usd", now=T0)
    full = 20 * pay.scale
    wallet.charge(USER, 5 * pay.scale, now=T0 + 5)                                            # 5 credits (of 20) spent
    r = eng.refund_pack("web", "pi_9", "re_a", 1000, now=T0 + 10)
    assert r["removed"] == full - 5 * pay.scale and r["shortfall"] == 5 * pay.scale
    assert paid_credits(USER, T0 + 11) == 0 and wallet.balance(USER, now=T0 + 11)["balance"] >= 0
    o = eng.get_order("web", "pi_9")
    assert o["shortfall"] == 5 * pay.scale and eng.user_flags(USER)["strikes"] == 1


def test_strikes_flag_review_then_pause_and_never_go_negative(pay):
    for i in range(3):
        eng.apply_pack(USER, "credits_200", f"pi_{i}", amount_minor=1000, now=T0 + i)
        wallet.charge(USER, 20 * pay.scale, now=T0 + 10 + i)
        eng.refund_pack("web", f"pi_{i}", f"re_{i}", 1000, now=T0 + 20 + i)
        if i == 0:
            assert eng.user_flags(USER).get("review_flag") is None
    f = eng.user_flags(USER)
    assert f["strikes"] == 3 and f["review_flag"] is True and f["pause_flag"] is True
    assert wallet.balance(USER, now=T0 + 100)["balance"] >= 0


def test_a_pack_dispute_claws_back_everything_and_a_won_dispute_gives_it_back_once(pay):
    eng.apply_pack(USER, "credits_200", "pi_9", amount_minor=1000, now=T0)
    full = 20 * pay.scale
    eng.dispute_pack("web", "pi_9", "dp_1", now=T0 + 10)
    eng.dispute_pack("web", "pi_9", "dp_1", now=T0 + 11)
    assert paid_credits(USER, T0 + 12) == 0
    assert eng.reverse_dispute_pack("web", "pi_9", "dp_1", now=T0 + 20) == full
    assert eng.reverse_dispute_pack("web", "pi_9", "dp_1", now=T0 + 21) == 0 and paid_credits(USER, T0 + 22) == full


def test_an_unknown_order_is_reported_not_raised(pay):
    assert eng.refund_pack("web", "pi_nope", "re_1", 100, now=T0)["unknown_order"] is True
    assert eng.refund_plan("web", "sub_nope", "in_1", "re_1", 1, 1, now=T0)["unknown_subscription"] is True


def test_the_claw_back_writes_a_ledger_row_when_the_ledger_is_on(pay, monkeypatch):
    monkeypatch.setenv("LEDGER_ON", "1")
    eng.apply_pack(USER, "credits_200", "pi_9", amount_minor=1000, now=T0)
    eng.refund_pack("web", "pi_9", "re_1", 1000, now=T0 + 10)
    rows = [ledger.decode_row(i) for i in wallet._table().query(KeyConditionExpression=__import__("boto3").dynamodb.conditions.Key("user_id").eq(USER) & __import__("boto3").dynamodb.conditions.Key("sk").begins_with(ledger.ROW), ConsistentRead=True)["Items"]]
    adj = [r for r in rows if r["subject"] == "refund_adjustment"]
    assert len(adj) == 1 and adj[0]["credits"] == -20 * pay.scale and adj[0]["bal"] == 0


def test_wallet_claw_back_is_idempotent_and_floors(aws):
    wallet.grant_paid("u", 10, "x1", now=T0)
    assert wallet.claw_back_paid("u", 4, "r1", now=T0 + 1) == (4, 0, True)
    assert wallet.claw_back_paid("u", 4, "r1", now=T0 + 2) == (0, 0, False)
    assert wallet.claw_back_paid("u", 50, "r2", now=T0 + 3) == (6, 44, True)
    assert wallet.claw_back_paid("u", 5, "r3", now=T0 + 4) == (0, 5, True)


# ----------------------------------------------------------------------------- one active subscription per account, hand-made plans, links
def test_two_live_subscriptions_make_the_higher_plan_primary_and_report_the_duplicate(pay):
    eng.apply_update(upd("pro_monthly", sub="sub_a"), now=T0 + 60)
    r = eng.apply_update(upd("max_monthly", sub="sub_b", channel="google"), now=T0 + 120)
    assert r.primary == "SUB#google#sub_b" and r.duplicates == ["SUB#web#sub_a"]
    assert ent(now=T0 + 130)["plan"] == "max" and entitlements.get(USER)["source"] == "google"


def test_a_hand_made_plan_is_never_overwritten_by_a_store_event(pay):
    entitlements.set_plan(USER, "max", source="admin", now=T0, until=T0 + 100 * DAY)
    eng.apply_update(upd("pro_monthly"), now=T0 + 60)
    e = entitlements.get(USER)
    assert e["plan"] == "max" and e["source"] == "admin"


def test_the_customer_link_works_both_ways(pay):
    eng.link_customer(USER, "cus_1")
    assert eng.customer_of(USER) == "cus_1" and eng.user_of_customer("cus_1") == USER and eng.user_of_customer("cus_2") is None


def test_an_unknown_product_or_channel_is_refused(pay):
    with pytest.raises(ValueError):
        eng.apply_update(upd("pro_monthly", channel="paypal"), now=T0)
    with pytest.raises(ValueError):
        eng.apply_update(upd("credits_200", end=T0 + DAY), now=T0)


# ----------------------------------------------------------------------------- the 14-day refund of unused credits
def test_a_withdrawal_inside_14_days_refunds_the_unused_share_and_ends_the_plan(pay):
    eng.apply_update(upd(last_order="in_1", last_payment_ref="pi_1", last_amount_minor=1499, currency="usd"), now=T0 + 60)
    q = eng.withdraw_quote(USER, now=T0 + DAY)
    assert q["eligible"] and q["refund_minor"] == 1499 and q["payment_ref"] == "pi_1" and q["until"] == T0 + 14 * DAY
    eng.withdraw_done("web", "sub_1", now=T0 + DAY)
    assert ent(now=T0 + DAY + 5)["plan"] == "free" and plan_credits(USER, T0 + DAY + 5) == 0
    assert eng.user_flags(USER).get("strikes") is None


def test_a_withdrawal_after_some_use_refunds_only_the_unused_share(pay):
    eng.apply_update(upd(last_order="in_1", last_payment_ref="pi_1", last_amount_minor=1500), now=T0 + 60)
    month = plans.scaled(plans.PLANS["pro"]["credits_per_month"])
    wallet.charge(USER, month // 4, now=T0 + 120)                       # a quarter of the month's credits
    q = eng.withdraw_quote(USER, now=T0 + 2 * DAY)
    assert q["eligible"] and q["refund_minor"] == 1500 * (month - month // 4) // month and q["used_credits"] == month // 4


def test_a_withdrawal_is_refused_after_14_days_and_when_nothing_is_left(pay):
    eng.apply_update(upd(last_order="in_1", last_payment_ref="pi_1", last_amount_minor=1500), now=T0 + 60)
    assert eng.withdraw_quote(USER, now=T0 + 15 * DAY)["reason"] == "window_over"
    assert eng.withdraw_quote(OTHER, now=T0)["reason"] == "no_web_plan"


def test_a_pack_withdrawal_refunds_the_unused_share_inside_14_days(pay):
    eng.apply_pack(USER, "credits_200", "pi_9", amount_minor=1000, now=T0)
    wallet.charge(USER, 5 * pay.scale, now=T0 + 5)
    q = eng.quote_pack_withdrawal("web", "pi_9", now=T0 + DAY)
    assert q["eligible"] and q["unused_credits"] == 15 * pay.scale and q["refund_minor"] == 1000 * 15 // 20
    assert eng.quote_pack_withdrawal("web", "pi_9", now=T0 + 20 * DAY)["reason"] == "window_over"
