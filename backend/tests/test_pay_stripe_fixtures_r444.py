"""Stripe web go-live review (R444): recorded-shape Stripe event fixtures replayed through the REAL signature check and the worker, and the gaps the review closed (duplicate plan seen only in Stripe,
the Checkout page's refund line, the idempotency key, a customer that cannot be relinked, the owner's cancel and refund path). No network, no key, no secret.

The fixtures (tests/fixtures/stripe/) are written from Stripe's documented shapes (API 2025-03-31.basil); swap them for captures from the Dashboard once QA test keys exist."""
import json
import os

import pytest

import pay_worker
from common import entitlements, pay_catalog, pay_consent, pay_engine as eng, pay_stripe as ps, wallet
from tests.pay_fakes import FakeStripe, charge_obj, event, sub_obj
from tests.pay_fixtures import DAY, OTHER, T0, USER, pay  # noqa: F401  (the fixture)

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "stripe")
SECRET = "whsec_" + "fixture_secret_made_up_for_the_test"


def steps(folder=""):
    d = os.path.join(HERE, folder)
    return [json.load(open(os.path.join(d, f))) for f in sorted(os.listdir(d)) if f.endswith(".json")]


def stage(fake, step):
    """What Stripe would answer from now on (the re-read after the event)."""
    now = step["stripe_now"]
    for k, target in (("subscriptions", fake.subs), ("invoices", fake.invoices), ("charges", fake.charges)):
        target.update(now[k])


def receive(step):
    """The way the webhook receiver does it: the raw bytes, the Stripe-Signature header, the verified event."""
    raw = json.dumps(step["event"], separators=(",", ":")).encode()
    return ps.verify_signature(raw, ps.sign(raw, SECRET, t=step["at"]), [SECRET], now=step["at"])


def plan_of(now):
    return entitlements.effective(USER, now=now, unlimited=False)


def run(folder, fake, *, twice=False):
    out = []
    for st in steps(folder):
        stage(fake, st)
        ev = receive(st)
        res = pay_worker.process_event(ev, fake, now=st["at"])
        if twice:   # Stripe delivers at least once: the second copy changes nothing
            assert pay_worker.process_event(ev, fake, now=st["at"] + 1)["status"] == "duplicate"
        ent = plan_of(st["at"] + 2)
        for k, want in st["expect"].items():
            assert ent.get(k) == want, f"{os.path.join(folder, st['event']['type'])} at +{(st['at'] - T0) // DAY}d: {k} is {ent.get(k)!r}, expected {want!r}"
        out.append(res)
    return out


@pytest.fixture
def fake(pay):
    return FakeStripe()


def test_the_whole_life_of_a_plan_replayed_from_the_fixtures_each_event_delivered_twice(fake):
    run("", fake, twice=True)
    assert eng.customer_of(USER) == "cus_QfxTest0001"                    # linked from client_reference_id, set by our server, never by the browser


def test_the_recorded_events_end_in_the_same_place_in_any_order_as_one_reread(fake):
    """Events are hints, Stripe is the truth: the last re-read decides, whatever order the events arrive in."""
    evs = steps("")
    for st in evs:
        stage(fake, st)
    last = evs[-1]
    for st in reversed(evs):   # the newest state is what Stripe answers to every re-read
        pay_worker.process_event(receive(st), fake, now=last["at"] + 5)
    assert plan_of(last["at"] + 10)["plan"] == "free"


def test_a_partial_refund_changes_nothing_and_the_full_refund_ends_the_plan(fake):
    run("refund", fake, twice=True)


def test_a_dispute_ends_the_plan_and_a_won_one_is_applied_once(fake):
    run("dispute", fake, twice=True)


def test_a_dispute_that_arrives_before_the_payment_record_is_retried_not_dropped_under_managed_payments(fake):
    """R450 (sandbox card 0259, Managed Payments): the charge has NO invoice and the dispute event came seconds before invoice.paid wrote the payment record. A known customer's event is retried;
    once the payment is recorded the same event ends the plan. A customer we do not know is acknowledged as before."""
    from tests.pay_fakes import dispute_obj, event as mk_event
    st0 = steps("")[0]
    eng.link_customer(USER, "cus_QfxTest0001")
    fake.charges["ch_mp"] = {**charge_obj("ch_mp", pi="pi_mp", amount=2400), "customer": "cus_QfxTest0001"}
    ev = mk_event("charge.dispute.created", dispute_obj("dp_mp", charge="ch_mp", amount=2400), eid="evt_mp_dispute", created=st0["at"] + 30)
    with pytest.raises(ps.EventRetry):
        pay_worker.process_event(ev, fake, now=st0["at"] + 30)
    a_paying_account(fake)                                              # the payment arrives and is recorded
    eng.remember_payment("pi_mp", "web", "sub_1QfxTestSub0001", "in_mp", 2400, USER)   # what invoice.paid writes
    assert pay_worker.process_event(ev, fake, now=st0["at"] + 35)["status"] == "processed" and plan_of(st0["at"] + 36)["plan"] == "free"   # the same event, retried, ends the plan
    fake.charges["ch_other"] = {**charge_obj("ch_other", pi="pi_other", amount=500), "customer": "cus_not_ours"}
    other = mk_event("charge.dispute.created", dispute_obj("dp_o", charge="ch_other", amount=500), eid="evt_other_dispute", created=st0["at"] + 40)
    assert pay_worker.process_event(other, fake, now=st0["at"] + 40)["reason"] == "unknown_charge"


def test_a_genuine_event_delivered_late_is_refused_by_the_signature_window_not_by_luck(fake):
    st = steps("")[0]
    raw = json.dumps(st["event"], separators=(",", ":")).encode()
    header = ps.sign(raw, SECRET, t=st["at"])
    with pytest.raises(ps.SignatureError) as e:
        ps.verify_signature(raw, header, [SECRET], now=st["at"] + ps.TOLERANCE_S + 1)
    assert e.value.code == "stale"
    with pytest.raises(ps.SignatureError):
        ps.verify_signature(raw + b" ", header, [SECRET], now=st["at"])   # one byte changed


def test_every_event_in_the_fixtures_is_one_the_endpoint_is_subscribed_to():
    kinds = {st["event"]["type"] for folder in ("", "refund", "dispute") for st in steps(folder)}
    assert kinds <= set(ps.HANDLED_EVENTS)


# ----------------------------------------------------------------------------- the gaps the review closed
def checkout(fake, sku="pro_monthly", user=USER, now=T0, locale="en", country="GB", cfg=None):
    return ps.create_checkout(fake, user, "p@example.org", sku, consent={"version": pay_consent.VERSION, "boxes": [True, True]}, locale=locale, country=country, origin="https://app.videomk.com", now=now, cfg=cfg)


def test_a_subscription_stripe_has_but_we_have_not_heard_of_yet_still_blocks_a_second_checkout(fake):
    eng.link_customer(USER, "cus_1")
    fake.subs["sub_live"] = sub_obj("sub_live", status="active", customer="cus_1", user=USER)       # the webhook is still on its way: our table says Free
    assert plan_of(T0)["plan"] == "free"
    with pytest.raises(ps.PayError) as e:
        checkout(fake)
    assert (e.value.status, e.value.code, e.value.key, e.value.extra["managed_by"]) == (409, "plan_managed_elsewhere", "plan.pay.plan_managed_here", "web")
    assert fake.sessions == []


@pytest.mark.parametrize("status", ["past_due", "unpaid", "trialing", "incomplete", "paused"])
def test_a_subscription_in_any_live_state_blocks_a_second_checkout(fake, status):
    eng.link_customer(USER, "cus_1")
    fake.subs["sub_x"] = sub_obj("sub_x", status=status, customer="cus_1", user=USER)
    with pytest.raises(ps.PayError) as e:
        checkout(fake)
    assert e.value.status == 409


def test_an_ended_subscription_does_not_block_buying_again_and_a_pack_is_always_allowed(fake):
    eng.link_customer(USER, "cus_1")
    fake.subs["sub_old"] = sub_obj("sub_old", status="canceled", customer="cus_1", user=USER)
    assert checkout(fake)["url"]
    fake.subs["sub_live"] = sub_obj("sub_live", status="active", customer="cus_1", user=USER)
    pay_catalog.set_catalog({"skus": {"credits_200": {"active": True}}})
    assert checkout(fake, "credits_200", now=T0 + 5)["url"]


def test_another_accounts_subscription_never_blocks_this_one(fake):
    eng.link_customer(OTHER, "cus_9")
    fake.subs["sub_o"] = sub_obj("sub_o", status="active", customer="cus_9", user=OTHER)
    assert checkout(fake)["url"]


@pytest.mark.parametrize("loc,word", [("en", "14-day refund"), ("es", "Reembolso de 14 días")])
def test_the_checkout_page_shows_the_refund_and_cancel_line_in_the_persons_language(fake, loc, word):
    from common import plans
    checkout(fake, locale=loc, cfg={**plans.config(), "pay_tax_mode": "stripe_tax"})   # R450: custom_text only in the plain mode, Stripe refuses it under Managed Payments
    msg = fake.session_params[0]["custom_text"]["submit"]["message"]
    assert word in msg and "hello@videomk.com" in msg and len(msg) <= 1200 and fake.session_params[0]["locale"] == loc


def test_the_idempotency_key_changes_with_the_parameters_so_a_new_language_in_the_same_minute_is_not_a_stripe_error(fake):
    keys = []
    orig = fake.create_checkout_session
    fake.create_checkout_session = lambda params, *, idempotency_key: (keys.append(idempotency_key), orig(params, idempotency_key=idempotency_key))[1]
    checkout(fake, locale="en", now=T0)
    checkout(fake, locale="en", now=T0 + 1)
    checkout(fake, locale="es", now=T0 + 2)
    assert keys[0] == keys[1] and keys[2] != keys[0] and all(len(k) < 255 for k in keys)


def test_a_customer_stays_with_the_first_account_a_conflicting_claim_is_counted_and_ignored(fake):
    eng.link_customer(USER, "cus_QfxTest0001")
    st = steps("")[0]
    stage(fake, st)
    ev = json.loads(json.dumps(st["event"]))
    ev["data"]["object"]["client_reference_id"] = OTHER
    res = ps.handle_event(ev, fake, now=T0 + 30)
    assert res == {"applied": False, "reason": "customer_link_conflict"}
    assert eng.user_of_customer("cus_QfxTest0001") == USER and eng.customer_of(OTHER) is None


# ----------------------------------------------------------------------------- Stripe Managed Payments (owner decision, 3 Dec 2026)
def test_managed_payments_is_the_default_and_the_fallback_is_only_by_the_knob(fake):
    from common import plans
    assert plans.config()["pay_tax_mode"] == "managed"
    checkout(fake)
    assert fake.session_params[0]["managed_payments"] == {"enabled": True} and "automatic_tax" not in fake.session_params[0]
    assert "custom_text" not in fake.session_params[0]   # R450: Stripe answers 400 "custom_text cannot be used with Managed Payments"
    r = ps.create_checkout(fake, USER, "p@example.org", "pro_monthly", consent={"version": pay_consent.VERSION, "boxes": [True, True]}, locale="en", country="GB", origin="https://app.videomk.com", now=T0 + 600,
                           cfg={**plans.config(), "pay_tax_mode": "stripe_tax"})
    p = fake.session_params[1]
    assert r["url"] and p["managed_payments"] == {"enabled": False} and "custom_text" in p and p["automatic_tax"] == {"enabled": True} and p["tax_id_collection"] == {"enabled": True}


def test_a_refused_managed_session_is_a_plain_502_and_never_retried_in_the_other_mode(fake):
    attempts = []

    def refuse(params, *, idempotency_key):
        attempts.append(params)
        raise ps.StripeError(400, "invalid_request_error", "managed payments is not enabled for this account")
    fake.create_checkout_session = refuse
    with pytest.raises(ps.PayError) as e:
        checkout(fake)
    assert (e.value.status, e.value.code) == (502, "store_unavailable")
    assert len(attempts) == 1 and "managed_payments" in attempts[0] and "automatic_tax" not in attempts[0]


def test_a_subscription_stripe_deleted_for_a_data_request_ends_the_plan_from_the_event_and_never_loops(fake):
    sub_id = a_paying_account(fake)
    gone = json.loads(json.dumps(fake.subs[sub_id]))
    gone.update({"status": "canceled", "ended_at": T0 + 5 * DAY, "canceled_at": T0 + 5 * DAY})
    del fake.subs[sub_id]                                                                          # Stripe no longer has it (a 404 on every re-read)
    res = pay_worker.process_event(event("customer.subscription.deleted", gone, created=T0 + 5 * DAY), fake, now=T0 + 5 * DAY)
    assert res["status"] == "processed" and plan_of(T0 + 5 * DAY + 10)["plan"] == "free"
    other = pay_worker.process_event(event("customer.subscription.updated", gone, created=T0 + 6 * DAY), fake, now=T0 + 6 * DAY)
    assert other["applied"] is False and other["reason"] == "subscription_gone"                    # an update for a subscription that is gone: acknowledged, not retried


def test_a_refund_stripe_makes_by_itself_is_applied_like_any_other_and_includes_the_tax(fake):
    """Under Managed Payments Stripe may refund within 60 days on its own: the event is the same charge.refunded, the amounts include tax on both sides."""
    a_paying_account(fake)
    fake.charges["ch_s"] = charge_obj("ch_s", pi="pi_3QfxTestPay0001", amount=2000, refunded=2000, invoice="in_1QfxTestInv0001")
    res = pay_worker.process_event(event("charge.refunded", fake.charges["ch_s"], created=T0 + 40 * DAY), fake, now=T0 + 40 * DAY)
    assert res["status"] == "processed" and plan_of(T0 + 40 * DAY + 10)["plan"] == "free"


# ----------------------------------------------------------------------------- the owner's cancel and refund path
def a_paying_account(fake):
    for st in steps("")[:1]:
        stage(fake, st)
        pay_worker.process_event(receive(st), fake, now=st["at"])
    return "sub_1QfxTestSub0001"


def test_the_admin_cancel_shows_what_it_would_do_and_sends_nothing_without_apply(fake):
    sub_id = a_paying_account(fake)
    plan = ps.admin_cancel(fake, USER, refund=True, now=T0 + 100)
    assert plan["applied"] is False and plan["subscription"] == sub_id and plan["refund_minor"] == 2000 and plan["action"] == "cancel now"
    assert fake.refunds == {} and fake.cancelled == []


def test_the_admin_refund_and_cancel_go_through_stripe_and_the_engine_follows_with_no_strike(fake):
    sub_id = a_paying_account(fake)
    plan = ps.admin_cancel(fake, USER, refund=True, apply=True, now=T0 + 100)
    assert plan["applied"] is True and fake.cancelled == [sub_id]
    (refund,) = fake.refunds.values()
    assert refund["amount"] == 2000 and refund["metadata"]["videomk_admin"] == "1" and refund["payment_intent"] == "pi_3QfxTestPay0001"
    # Stripe now tells us what happened (the events a real refund and cancel send)
    fake.charges["ch_a"] = charge_obj("ch_a", pi="pi_3QfxTestPay0001", amount=2000, refunded=2000, invoice="in_1QfxTestInv0001")
    pay_worker.process_event(event("charge.refunded", fake.charges["ch_a"], created=T0 + 101), fake, now=T0 + 101)
    assert plan_of(T0 + 110)["plan"] == "free" and plan_of(T0 + 110)["state"] == "refunded"
    assert eng.user_flags(USER).get("strikes", 0) == 0


def test_the_admin_cancel_at_period_end_keeps_the_plan_and_cannot_be_combined_with_a_refund(fake):
    sub_id = a_paying_account(fake)
    assert ps.admin_cancel(fake, USER, at_period_end=True, apply=True, now=T0 + 100)["action"] == "cancel at period end"
    assert fake.period_end_cancels == [sub_id] and fake.cancelled == [] and plan_of(T0 + 200)["plan"] == "pro"
    with pytest.raises(ps.PayError) as e:
        ps.admin_cancel(fake, USER, at_period_end=True, refund=True, apply=True, now=T0 + 100)
    assert e.value.status == 400


def test_the_admin_cancel_refuses_an_account_without_a_web_plan_and_hides_stripe_details(fake):
    with pytest.raises(ps.PayError) as e:
        ps.admin_cancel(fake, OTHER, apply=True)
    assert (e.value.status, e.value.code) == (404, "no_web_plan")
    a_paying_account(fake)
    fake.fail = ps.StripeError(500, "api_error", "secret details")
    with pytest.raises(ps.PayError) as e:
        ps.admin_cancel(fake, USER, apply=True, now=T0 + 100)
    assert e.value.status == 502 and "secret" not in str(e.value.key)
