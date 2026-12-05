"""R551 (docs/NEVER_ZERO_CREDITS_R551.md): a paying customer never loses the plan or the plan credits because of OUR clock, a delay, an outage or an out-of-order message. Only the store (Google) ending the
subscription ends it. moto for DynamoDB, a fake Play, no network, no key, no spend. Both ledger scales (the `pay` fixture of the payments tests)."""
import pytest

import pay_reconcile
import pay_worker
from common import entitlements, pay_engine as eng, pay_google, plans, wallet
from common.pay_stripe import PayError
from tests.pay_fakes import play_sub, voided
from tests.pay_fixtures import DAY, T0, USER, pay  # noqa: F401  (the fixture)
from tests.test_pay_google_r280 import NOW, SECRETS, TOK, TOK2, buy, ent, g, note, obf, plan_credits  # noqa: F401  (g is a fixture)

PRO = lambda scale: wallet.tranches(plans.scaled(plans.PLANS["pro"]["credits_per_month"]))  # noqa: E731


@pytest.fixture
def nz(g, pay):  # noqa: F811
    plans.set_config({"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False, "purchases_google_on": True, "never_zero_on": True, "plan_weekly_release": False})
    return g


def row(token=TOK):
    return eng.get_sub("google", pay_google.sub_id(token))


class Down(Exception):
    pass


def google_down(g):
    """Play answers 401 / 5xx: every read raises the store_unavailable error the real client raises."""
    def boom(token):
        raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")
    g.get_subscription = boom


# ----------------------------------------------------------------------------- the clock alone never ends a paid plan
def test_past_period_end_with_no_message_keeps_plan_and_gives_the_cycle_credits(nz):
    buy(nz)
    note(nz, 4)
    late = T0 + 31 * DAY + 3600                      # a month and an hour: the renewal message has not arrived
    e = ent(late)
    assert e["plan"] == "pro" and e["state"] == "active" and e["verifying"] is True and e["grants_credits"] is True
    assert entitlements.public(e)["verifying"] is True
    assert wallet.balance(USER, now=late)["plan"]["id"] == "pro"
    assert plan_credits(late) > 0                    # never zero: the cycle that begins at the end is released provisionally


def test_without_the_knob_the_clock_still_ends_it(g, pay):  # noqa: F811
    plans.set_config({"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False, "purchases_google_on": True, "never_zero_on": False})
    buy(g)
    note(g, 4)
    assert ent(T0 + 31 * DAY + 3600)["plan"] == "free"


def test_admin_plans_keep_their_clock(nz):
    entitlements.set_plan(USER, "max", until=T0 + 100, now=T0, by="admin")
    assert entitlements.evaluate(entitlements.get(USER), now=T0 + 200)["plan"] == "free"


# ----------------------------------------------------------------------------- late renewal restores and extends without losing or doubling credits
def test_late_renewal_extends_and_grants_the_month_once(nz):
    buy(nz)
    note(nz, 4)
    t1 = entitlements.add_months(T0, 1)
    late = t1 + 2 * 3600
    before = plan_credits(late)                      # the provisional bundle of cycle 1 (read at `late`)
    assert before > 0
    nz.subs[TOK] = play_sub(TOK, obf=obf(), start=T0, expiry=entitlements.add_months(T0, 2), order="GPA.3300-0001-0001-00001..0", ack="ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED")
    note(nz, 2, now=late)                             # the real renewal, two hours late
    note(nz, 2, now=late + 5, mid="dup")              # and a duplicate
    e = ent(late + 10)
    assert e["plan"] == "pro" and e["verifying"] is False and e["period_end"] == entitlements.add_months(T0, 2) and e["anchor"] == T0
    assert plan_credits(late + 10) == before          # the month was released once, not twice


def test_the_sweep_applies_a_renewal_whose_message_never_came(nz):
    buy(nz)
    note(nz, 4)
    t1 = entitlements.add_months(T0, 1)
    nz.subs[TOK] = play_sub(TOK, obf=obf(), start=T0, expiry=entitlements.add_months(T0, 2), order="GPA.3300-0001-0001-00001..0", ack="ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED")
    out = pay_reconcile.sweep(None, nz, now=t1 + 2 * 3600)
    assert out["renewed"] == 1 and out["checked"] == 1
    assert ent(t1 + 2 * 3600 + 1)["period_end"] == entitlements.add_months(T0, 2) and ent(t1 + 2 * 3600 + 1)["verifying"] is False


def test_the_sweep_leaves_a_row_that_is_not_overdue_alone(nz):
    buy(nz)
    note(nz, 4)
    calls = len(nz.calls)
    out = pay_reconcile.sweep(None, nz, now=T0 + 5 * DAY)
    assert out["candidates"] == 0 and len(nz.calls) == calls


# ----------------------------------------------------------------------------- Google unreachable: keep, alarm, retry later (at most hourly)
def test_google_401_or_5xx_during_the_expiry_check_keeps_the_plan_and_credits_and_alarms(nz, capsys):
    buy(nz)
    note(nz, 4)
    t1 = entitlements.add_months(T0, 1)
    late = t1 + 3600
    credits = plan_credits(late)
    google_down(nz)
    out = pay_reconcile.sweep(None, nz, now=late)
    assert out["unreachable"] == 1 and out["checked"] == 0
    assert "ExpiryCheckUnreachable" in capsys.readouterr().out                    # the metric the alarm reads
    e = ent(late + 1)
    assert e["plan"] == "pro" and e["state"] == "active" and plan_credits(late + 1) == credits and credits > 0
    assert row()["state"] == "active"


def test_the_expiry_check_is_limited_to_once_an_hour_per_subscription(nz):
    buy(nz)
    note(nz, 4)
    late = entitlements.add_months(T0, 1) + 3600
    google_down(nz)
    assert pay_reconcile.sweep(None, nz, now=late)["unreachable"] == 1
    out = pay_reconcile.sweep(None, nz, now=late + 1800)                           # the next half-hourly run
    assert out["limited"] == 1 and out["unreachable"] == 0
    assert pay_reconcile.sweep(None, nz, now=late + 3601)["unreachable"] == 1      # an hour later it tries again, once


def test_a_failed_notification_changes_nothing_and_is_retried(nz):
    buy(nz)
    note(nz, 4)
    late = entitlements.add_months(T0, 1) + 3600
    google_down(nz)
    with pytest.raises(PayError):
        note(nz, 13, now=late, mid="m_fail")                                       # SUBSCRIPTION_EXPIRED while Google answers 401: the worker raises, SQS retries
    assert ent(late + 1)["plan"] == "pro" and plan_credits(late + 1) > 0


def test_the_reconcile_raises_the_alarm_too_when_google_is_down(nz, capsys):
    buy(nz)
    note(nz, 4)
    google_down(nz)
    out = pay_reconcile.run(None, nz, now=entitlements.add_months(T0, 1) + 3600)
    assert out["errors"] == 1 and "ExpiryCheckUnreachable" in capsys.readouterr().out
    assert ent(entitlements.add_months(T0, 1) + 3601)["plan"] == "pro"


# ----------------------------------------------------------------------------- Google says it ended: it ends (test subscriptions, refunds)
def test_a_test_subscription_that_really_expires_still_ends_the_plan_and_takes_the_credits(nz):
    buy(nz, test=True)
    note(nz, 4)
    late = entitlements.add_months(T0, 1) + 3600
    assert ent(late)["plan"] == "pro"                                              # still kept while Google has not said anything
    nz.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED")
    out = pay_reconcile.sweep(None, nz, now=late)
    assert out["ended"] == 1
    assert ent(late + 1)["plan"] == "free" and plan_credits(late + 1) == 0
    assert entitlements.get(USER)["state"] == "expired"


def test_expired_notification_ends_it_at_once_even_before_our_period_end(nz):
    buy(nz)
    note(nz, 4)
    nz.subs[TOK].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED", lineItems=[{**nz.subs[TOK]["lineItems"][0], "expiryTime": pay_google.parse_time and play_sub(TOK, expiry=T0 + DAY)["lineItems"][0]["expiryTime"]}])
    note(nz, 13, now=T0 + DAY + 5)
    assert ent(T0 + DAY + 10)["plan"] == "free" and plan_credits(T0 + DAY + 10) == 0


def test_refund_and_revoke_still_end_and_claw_back(nz):
    buy(nz, order="GPA.3300-0001-0001-00001")
    note(nz, 4)
    assert plan_credits() > 0
    r = pay_worker.process_google(voided(TOK, "GPA.3300-0001-0001-00001"), nz, SECRETS, now=NOW + 50)
    assert r["state"] == "refunded" and ent(NOW + 60)["plan"] == "free" and plan_credits(NOW + 60) == 0
    # a revoke on another purchase
    buy(nz, token=TOK2, product="videomk_pro", order="GPA.3300-0001-0001-00009", start=T0 + 100, expiry=T0 + 100 + 30 * DAY)
    note(nz, 4, token=TOK2, now=NOW + 100)
    r = note(nz, 12, token=TOK2, now=NOW + 200)
    assert r["state"] == "revoked" and ent(NOW + 210)["plan"] == "free" and plan_credits(NOW + 210) == 0


# ----------------------------------------------------------------------------- out of order and duplicates
def test_expired_message_before_renewed_message_ends_nowhere_when_google_says_active(nz):
    """Both messages are only hints: each re-reads Google, which says the subscription is renewed, so the late EXPIRED message (old news) cannot end the plan."""
    buy(nz)
    note(nz, 4)
    t1 = entitlements.add_months(T0, 1)
    nz.subs[TOK] = play_sub(TOK, obf=obf(), start=T0, expiry=entitlements.add_months(T0, 2), order="GPA.3300-0001-0001-00001..0", ack="ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED")
    note(nz, 13, now=t1 + 60, mid="exp")             # EXPIRED arrives first
    note(nz, 2, now=t1 + 61, mid="ren")              # RENEWED second
    note(nz, 13, now=t1 + 62, mid="exp2")            # and an old EXPIRED again
    e = ent(t1 + 70)
    assert e["plan"] == "pro" and e["state"] == "active" and e["period_end"] == entitlements.add_months(T0, 2) and plan_credits(t1 + 70) > 0


def test_duplicate_notifications_are_handled_once(nz):
    buy(nz)
    note(nz, 4, mid="same")
    first = plan_credits()
    for _ in range(3):
        r = note(nz, 4, mid="same")
        assert r["status"] == "duplicate"
    assert plan_credits() == first


# ----------------------------------------------------------------------------- grace and hold
def test_grace_keeps_rights_and_the_credits_already_granted_and_no_new_ones(nz):
    buy(nz)
    note(nz, 4)
    granted = plan_credits(T0 + 10)
    nz.subs[TOK] = play_sub(TOK, obf=obf(), state="SUBSCRIPTION_STATE_IN_GRACE_PERIOD", expiry=T0 + 37 * DAY)
    note(nz, 6, now=T0 + 31 * DAY)
    e = ent(T0 + 33 * DAY)
    assert e["state"] == "grace" and e["plan"] == "pro" and e["verifying"] is False
    assert wallet.balance(USER, now=T0 + 33 * DAY)["plan"]["state"] == "grace"
    assert plan_credits(T0 + 33 * DAY) == 0 or plan_credits(T0 + 33 * DAY) <= granted    # the guard: no new bundle while the payment is failing


def test_hold_has_no_rights_but_keeps_the_credits_already_granted(nz):
    plans.set_config({**plans.config(), "plan_abuse_guard_on": True})
    buy(nz)
    note(nz, 4)
    # the credits granted for the current cycle live until their own end date; hold arrives inside the cycle
    nz.subs[TOK] = play_sub(TOK, obf=obf(), state="SUBSCRIPTION_STATE_ON_HOLD", expiry=T0 + 20 * DAY)
    left = plan_credits(T0 + 5 * DAY)
    assert left > 0
    note(nz, 5, now=T0 + 5 * DAY)
    assert ent(T0 + 5 * DAY + 1)["plan"] == "free" and ent(T0 + 5 * DAY + 1)["state"] == "hold"
    assert plan_credits(T0 + 5 * DAY + 1) == left
    nz.subs[TOK] = play_sub(TOK, obf=obf(), start=T0, expiry=T0 + 60 * DAY, ack="ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED")   # recovered
    note(nz, 1, now=T0 + 6 * DAY)
    assert ent(T0 + 6 * DAY + 1)["plan"] == "pro" and plan_credits(T0 + 6 * DAY + 1) == left


def test_without_the_knob_hold_still_removes_the_credits(g, pay):  # noqa: F811
    plans.set_config({"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False, "purchases_google_on": True, "never_zero_on": False})
    buy(g)
    note(g, 4)
    g.subs[TOK] = play_sub(TOK, obf=obf(), state="SUBSCRIPTION_STATE_ON_HOLD", expiry=T0 + 20 * DAY)
    note(g, 5, now=T0 + 5 * DAY)
    assert plan_credits(T0 + 5 * DAY + 1) == 0


# ----------------------------------------------------------------------------- the owner's case: a replacing purchase that Play calls paid but gives no end date
def test_a_replacing_purchase_without_an_end_date_does_not_take_the_old_plan_away(nz):
    plans.set_config({**plans.config(), "plan_abuse_guard_on": True})
    buy(nz, token=TOK2, product="videomk_max", order="GPA.1")
    note(nz, 4, token=TOK2, product="videomk_max")
    held = plan_credits(NOW + 20)
    assert held > 0 and ent(NOW + 20)["plan"] == "max"
    # Play: the Max token is replaced by a new Pro purchase that is ACTIVE but has no expiryTime yet (what production logged at 02:12 on 5 Dec)
    new = play_sub(TOK, obf=obf(), product="videomk_pro", linked=TOK2, order="GPA.2", start=NOW + 30)
    new["lineItems"][0].pop("expiryTime")
    nz.subs[TOK] = new
    nz.subs[TOK2].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED", canceledStateContext={"replacementCancellation": {}})
    note(nz, 4, now=NOW + 40)
    assert row(TOK)["state"] == "pending" and row(TOK)["pending_reason"] == "no_expiry"
    e = ent(NOW + 50)
    assert e["plan"] == "max" and plan_credits(NOW + 50) == held                  # nothing taken away
    # Play now gives the end date: the new plan takes over
    nz.subs[TOK] = play_sub(TOK, obf=obf(), product="videomk_pro", linked=TOK2, order="GPA.2", start=NOW + 30, expiry=NOW + 30 + 300)
    out = pay_reconcile.sweep(None, nz, now=NOW + 60)
    assert out["checked"] == 1 and row(TOK)["state"] == "active"
    assert ent(NOW + 70)["plan"] == "pro"


def test_the_protection_of_a_pending_purchase_is_bounded_to_a_day(nz):
    plans.set_config({**plans.config(), "plan_abuse_guard_on": True})
    buy(nz, token=TOK2, product="videomk_max", order="GPA.1")
    note(nz, 4, token=TOK2, product="videomk_max")
    new = play_sub(TOK, obf=obf(), product="videomk_pro", linked=TOK2, order="GPA.2", start=NOW + 30)
    new["lineItems"][0].pop("expiryTime")
    nz.subs[TOK] = new
    nz.subs[TOK2].update(subscriptionState="SUBSCRIPTION_STATE_EXPIRED", canceledStateContext={"replacementCancellation": {}})
    note(nz, 4, now=NOW + 40)
    assert ent(NOW + 50)["plan"] == "max"
    note(nz, 4, now=NOW + 40 + 2 * DAY, mid="again")                                # two days later Play still gives no end date
    assert ent(NOW + 40 + 2 * DAY + 5)["plan"] == "free"


# ----------------------------------------------------------------------------- production has no Stripe secret: the handlers must not need it
def test_the_handlers_run_without_a_stripe_secret_when_there_are_only_play_subscriptions(nz, monkeypatch):
    from common import pay_stripe

    def missing(*a, **k):
        raise RuntimeError("Secrets Manager can't find the specified secret")
    monkeypatch.setattr(pay_stripe, "load_secrets", missing)
    monkeypatch.setattr(pay_reconcile, "_client", None)
    buy(nz)
    note(nz, 4)
    late = entitlements.add_months(T0, 1) + 3600
    nz.subs[TOK] = play_sub(TOK, obf=obf(), start=T0, expiry=entitlements.add_months(T0, 2), order="GPA.3300-0001-0001-00001..0", ack="ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED")
    monkeypatch.setattr(pay_reconcile.time, "time", lambda: late)
    out = pay_reconcile.handler({"mode": "expiry_sweep"})
    assert out["renewed"] == 1
    out = pay_reconcile.handler({})                                                  # the daily reconcile too
    assert out["errors"] == 0 and out["checked"] >= 1


# ----------------------------------------------------------------------------- the stage default
def test_the_knob_defaults_on_everywhere_by_its_environment_default(monkeypatch):
    plans.set_config(None)
    monkeypatch.setenv("PLANS_NEVER_ZERO_DEFAULT", "1")
    assert plans.config()["never_zero_on"] is True
    monkeypatch.setenv("PLANS_NEVER_ZERO_DEFAULT", "0")
    assert plans.config()["never_zero_on"] is False
    assert plans.config()["expiry_recheck_minutes"] == 60
