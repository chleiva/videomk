"""Stripe on the web (R279): the real webhook signature algorithm, the client's wire format, every event the design lists, replay, duplicates, out of order, refunds and disputes, checkout, portal and
the 14-day withdrawal. Payloads are written by hand from Stripe's documented shapes; the fake stands in for Stripe; no network, no key, no secret."""
import io
import json
import urllib.error

import pytest

import pay_worker
from common import entitlements, pay_catalog, pay_consent, pay_engine as eng, pay_stripe as ps, plans, wallet
from tests.pay_fakes import FakeStripe, charge_obj, checkout_session, dispute_obj, event, invoice_obj, sub_obj
from tests.pay_fixtures import DAY, OTHER, T0, USER, pay  # noqa: F401  (the fixture)

END = T0 + 30 * DAY
SECRET = "whsec_" + "test_secret_generated_in_the_test"


@pytest.fixture
def fake(pay):
    f = FakeStripe()
    eng.link_customer(USER, "cus_1")
    return f


def paid_sub(fake, *, sub_id="sub_1", lookup="pro_monthly", start=T0, end=END, inv="in_1", pi="pi_1", amount=1499, status="active", **kw):
    fake.invoices[inv] = invoice_obj(inv, sub=sub_id, amount=amount, pi=pi, paid_at=start + 100, shape=kw.pop("inv_shape", "old"))
    fake.subs[sub_id] = sub_obj(sub_id, lookup=lookup, status=status, start=start, end=end, user=USER, latest_invoice=inv, **kw)
    return fake.subs[sub_id]


def deliver(fake, ev, now):
    return pay_worker.process_event(ev, fake, now=now)


def plan_of(now):
    return entitlements.effective(USER, now=now, unlimited=False)


def plan_credits(now):
    return sum(b["remaining"] for b in wallet.balance(USER, now=now)["buckets"] if b["kind"] == "plan")


def paid_credits(now):
    return sum(b["remaining"] for b in wallet.balance(USER, now=now)["buckets"] if b["kind"] == "paid")


# ----------------------------------------------------------------------------- webhook signature
def signed(payload: bytes, *, t=None, secret=SECRET):
    return ps.sign(payload, secret, t=t)


def test_a_correctly_signed_body_inside_the_window_verifies():
    body = json.dumps(event("invoice.paid", {"id": "in_1"}, eid="evt_1")).encode()
    ev = ps.verify_signature(body, signed(body, t=T0), [SECRET], now=T0 + 10)
    assert ev["id"] == "evt_1"


def test_the_signature_is_the_documented_hmac_sha256_over_t_dot_body():
    import hashlib, hmac
    body = b'{"id":"evt_1","type":"x"}'
    want = hmac.new(SECRET.encode(), b"1800000000." + body, hashlib.sha256).hexdigest()
    assert ps.sign(body, SECRET, t=1_800_000_000) == f"t=1800000000,v1={want}"


@pytest.mark.parametrize("why,mutate", [
    ("tampered body", lambda body, hdr: (body.replace(b"evt_1", b"evt_2"), hdr)),
    ("wrong secret", lambda body, hdr: (body, ps.sign(body, "whsec_other", t=T0))),
    ("no header", lambda body, hdr: (body, "")),
    ("garbage header", lambda body, hdr: (body, "hello")),
    ("no v1", lambda body, hdr: (body, f"t={T0},v0=abc")),
    ("no timestamp", lambda body, hdr: (body, "v1=" + hdr.split("v1=")[1])),
    ("parsed and re-serialised body", lambda body, hdr: (json.dumps(json.loads(body), indent=2).encode(), hdr)),
])
def test_a_bad_signature_is_refused(why, mutate):
    body = b'{"id":"evt_1","type":"invoice.paid","data":{"object":{}}}'
    b, h = mutate(body, ps.sign(body, SECRET, t=T0))
    with pytest.raises(ps.SignatureError):
        ps.verify_signature(b, h, [SECRET], now=T0 + 5)


def test_a_stale_or_future_signature_is_refused_even_when_it_is_genuine():
    body = b'{"id":"evt_1","type":"invoice.paid"}'
    h = ps.sign(body, SECRET, t=T0)
    for now in (T0 + 301, T0 - 301, T0 + 86400):
        with pytest.raises(ps.SignatureError) as e:
            ps.verify_signature(body, h, [SECRET], now=now)
        assert e.value.code == "stale"
    assert ps.verify_signature(body, h, [SECRET], now=T0 + 299)["id"] == "evt_1"


def test_a_secret_being_rotated_may_match_either_and_any_v1_counts():
    body = b'{"id":"evt_1","type":"invoice.paid"}'
    old = "whsec_old"
    h = ps.sign(body, old, t=T0)
    assert ps.verify_signature(body, h, [SECRET, old], now=T0)["id"] == "evt_1"
    two = ps.sign(body, "whsec_junk", t=T0) + "," + ps.sign(body, SECRET, t=T0).split(",", 1)[1]
    assert ps.verify_signature(body, two.replace(f"t={T0},", f"t={T0},", 1), [SECRET], now=T0)["id"] == "evt_1"


def test_the_check_cannot_be_switched_off_and_needs_a_secret():
    body = b'{"id":"e","type":"x"}'
    with pytest.raises(ValueError):
        ps.verify_signature(body, ps.sign(body, SECRET, t=T0), [SECRET], tolerance=0, now=T0)
    with pytest.raises(ps.SignatureError):
        ps.verify_signature(body, ps.sign(body, "", t=T0), [""], now=T0)


# ----------------------------------------------------------------------------- the client's wire format
def test_form_encoding_follows_stripes_rules():
    pairs = ps.encode_form({"mode": "subscription", "line_items": [{"price": "price_1", "quantity": 1}], "automatic_tax": {"enabled": True}, "metadata": {"a": "b"}, "skip": None, "expand": ["x", "y"]})
    assert pairs == [("mode", "subscription"), ("line_items[0][price]", "price_1"), ("line_items[0][quantity]", "1"), ("automatic_tax[enabled]", "true"), ("metadata[a]", "b"), ("expand[0]", "x"), ("expand[1]", "y")]


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_the_client_sends_the_key_the_pinned_version_and_the_idempotency_key():
    seen = {}

    def opener(req, timeout):
        seen.update(url=req.full_url, headers={k.lower(): v for k, v in req.header_items()}, body=req.data, method=req.get_method(), timeout=timeout)
        return _Resp(b'{"id":"re_1"}')

    c = ps.StripeClient("rk_test_FAKE", opener=opener)
    assert c.create_refund(payment_intent="pi_1", amount=500, metadata={"videomk_withdraw": "1"}, idempotency_key="k1")["id"] == "re_1"
    assert seen["url"] == "https://api.stripe.com/v1/refunds" and seen["method"] == "POST"
    assert seen["headers"]["authorization"] == "Bearer rk_test_FAKE" and seen["headers"]["stripe-version"] == ps.API_VERSION and seen["headers"]["idempotency-key"] == "k1"
    assert b"amount=500" in seen["body"] and b"metadata%5Bvideomk_withdraw%5D=1" in seen["body"] and seen["timeout"] == 10.0


def test_the_client_turns_http_and_network_errors_into_stripe_errors_without_the_key():
    def http_error(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 402, "x", {}, io.BytesIO(b'{"error":{"code":"card_declined","message":"declined"}}'))

    def net_error(req, timeout):
        raise urllib.error.URLError("boom")
    with pytest.raises(ps.StripeError) as e:
        ps.StripeClient("rk_test_FAKE", opener=http_error).retrieve_charge("ch_1")
    assert (e.value.status, e.value.code) == (402, "card_declined") and "rk_test" not in str(e.value) + e.value.message
    with pytest.raises(ps.StripeError) as e:
        ps.StripeClient("rk_test_FAKE", opener=net_error).retrieve_charge("ch_1")
    assert e.value.status == 0 and e.value.code == "network"


# ----------------------------------------------------------------------------- a subscription starts, renews, ends
def test_checkout_completed_links_the_customer_and_starts_the_plan_from_stripes_own_answer(fake):
    paid_sub(fake)
    eng.set_resource  # the fixture's tables are in place
    r = deliver(fake, event("checkout.session.completed", checkout_session(user=USER, sub="sub_1", customer="cus_9")), T0 + 120)
    assert r["status"] == "processed" and r["state"] == "active" and eng.customer_of(USER) == "cus_9"
    e = plan_of(T0 + 130)
    assert (e["plan"], e["source"], e["interval"], e["anchor"], e["renews"], e["period_end"]) == ("pro", "web", "month", T0, True, END)
    assert plan_credits(T0 + 130) > 0 and eng.recall_payment("pi_1")["store_sub"] == "sub_1"


def test_both_generations_of_stripes_shapes_are_understood(fake):
    for i, (shape, inv_shape) in enumerate((("new", "new"), ("old", "old"))):
        u = f"{USER[:-1]}{i}"
        fake.invoices["in_x"] = invoice_obj("in_x", sub=f"sub_{i}", pi=f"pi_{i}", shape=inv_shape, paid_at=T0 + 100)
        fake.subs[f"sub_{i}"] = sub_obj(f"sub_{i}", status="active", start=T0, end=END, user=u, latest_invoice="in_x", shape=shape, customer=f"cus_{i}")
        deliver(fake, event("customer.subscription.created", fake.subs[f"sub_{i}"]), T0 + 120 + i)
        row = eng.get_sub("web", f"sub_{i}")
        assert row["period_end"] == END and row["last_payment_ref"] == f"pi_{i}" and row["last_amount_minor"] == 1499
        assert ps.invoice_subscription_id(fake.invoices["in_x"]) == f"sub_{i}"


def test_invoice_paid_for_a_renewal_extends_the_period_and_keeps_the_anchor(fake):
    paid_sub(fake)
    deliver(fake, event("invoice.paid", fake.invoices["in_1"]), T0 + 120)
    t1 = END
    paid_sub(fake, start=t1, end=t1 + 30 * DAY, inv="in_2", pi="pi_2")
    deliver(fake, event("invoice.paid", fake.invoices["in_2"]), t1 + 60)
    e = plan_of(t1 + 70)
    assert e["anchor"] == T0 and e["period_end"] == t1 + 30 * DAY and eng.get_sub("web", "sub_1")["last_order"] == "in_2"


def test_a_duplicate_delivery_is_processed_once_and_grants_nothing_twice(fake):
    paid_sub(fake)
    ev = event("invoice.paid", fake.invoices["in_1"], eid="evt_dup")
    assert deliver(fake, ev, T0 + 120)["status"] == "processed"
    credits, before = plan_credits(T0 + 130), dict(entitlements.get(USER))
    assert deliver(fake, ev, T0 + 140)["status"] == "duplicate"
    assert plan_credits(T0 + 150) == credits and entitlements.get(USER) == before
    # the same facts under ANOTHER event id (Stripe sent a second event): the engine changes nothing either
    assert deliver(fake, event("invoice.paid", fake.invoices["in_1"], eid="evt_dup2"), T0 + 160)["status"] == "processed"
    assert plan_credits(T0 + 170) == credits and entitlements.get(USER)["anchor"] == before["anchor"]


def test_events_arriving_out_of_order_end_in_what_stripe_says_now(fake):
    paid_sub(fake)
    e_created = event("customer.subscription.created", dict(fake.subs["sub_1"]), created=T0 + 10)
    deliver(fake, e_created, T0 + 100)
    fake.subs["sub_1"]["status"] = "canceled"                      # Stripe's truth now: cancelled
    e_updated = event("customer.subscription.updated", dict(fake.subs["sub_1"]), created=T0 + 20)
    e_deleted = event("customer.subscription.deleted", dict(fake.subs["sub_1"]), created=T0 + 30)
    deliver(fake, e_deleted, T0 + 200)
    deliver(fake, e_updated, T0 + 210)                              # the older event arrives last: it re-reads the truth, not its own payload
    deliver(fake, event("invoice.paid", fake.invoices["in_1"], created=T0 + 5), T0 + 220)   # and so does a stale invoice event
    assert eng.get_sub("web", "sub_1")["state"] == "expired" and plan_of(T0 + 230)["plan"] == "free"


def test_cancel_at_period_end_keeps_the_plan_until_the_end_without_renewing(fake):
    paid_sub(fake, cancel_at_period_end=True)
    deliver(fake, event("customer.subscription.updated", fake.subs["sub_1"]), T0 + 100)
    e = plan_of(T0 + 110)
    assert e["plan"] == "pro" and e["renews"] is False
    assert plan_of(END + 10)["plan"] == "free"          # no job flips it: the dates decide


def test_a_failed_renewal_keeps_the_plan_in_grace_then_hold_then_recovery_restores_it(fake):
    paid_sub(fake)
    deliver(fake, event("invoice.paid", fake.invoices["in_1"]), T0 + 100)
    t1 = END
    fake.invoices["in_2"] = invoice_obj("in_2", sub="sub_1", status="open", pi="pi_2")
    fake.subs["sub_1"] = sub_obj("sub_1", status="past_due", start=t1, end=t1 + 30 * DAY, user=USER, latest_invoice="in_2")
    deliver(fake, event("invoice.payment_failed", fake.invoices["in_2"]), t1 + 3600)
    e = plan_of(t1 + 3 * DAY)
    assert (e["plan"], e["state"]) == ("pro", "grace") and entitlements.get(USER)["grace_until"] == t1 + 7 * DAY
    assert plan_credits(t1 + 3 * DAY) == 0                                              # no new credits while unpaid
    deliver(fake, event("customer.subscription.updated", fake.subs["sub_1"]), t1 + 8 * DAY)   # past the 7 days and still unpaid: hold
    assert plan_of(t1 + 8 * DAY)["plan"] == "free" and eng.get_sub("web", "sub_1")["state"] == "hold"
    paid_sub(fake, start=t1 + 9 * DAY, end=t1 + 39 * DAY, inv="in_3", pi="pi_3")           # the card works again
    deliver(fake, event("invoice.paid", fake.invoices["in_3"]), t1 + 9 * DAY)
    assert plan_of(t1 + 9 * DAY + 5)["plan"] == "pro" and plan_credits(t1 + 9 * DAY + 5) > 0


def test_an_upgrade_in_the_customer_portal_starts_a_new_anchor_and_a_downgrade_waits(fake):
    paid_sub(fake)
    deliver(fake, event("invoice.paid", fake.invoices["in_1"]), T0 + 100)
    mid = T0 + 10 * DAY
    fake.subs["sub_1"]["items"]["data"][0]["price"] = {"id": "price_max_monthly", "lookup_key": "max_monthly"}
    deliver(fake, event("customer.subscription.updated", fake.subs["sub_1"], created=mid), mid)
    e = plan_of(mid + 10)
    assert (e["plan"], e["anchor"]) == ("max", mid)
    fake.subs["sub_1"]["items"]["data"][0]["price"] = {"id": "price_pro_monthly", "lookup_key": "pro_monthly"}   # the downgrade is applied at the renewal
    t1 = END
    fake.subs["sub_1"]["items"]["data"][0].update({"current_period_start": t1, "current_period_end": t1 + 30 * DAY})
    deliver(fake, event("customer.subscription.updated", fake.subs["sub_1"], created=t1), t1 + 5)
    assert plan_of(t1 + 10)["plan"] == "pro" and entitlements.get(USER)["anchor"] == t1


def test_an_unknown_price_or_an_unknown_account_is_ignored_and_counted_never_applied(fake):
    paid_sub(fake, lookup="enterprise_special")
    assert deliver(fake, event("customer.subscription.created", fake.subs["sub_1"]), T0 + 10)["applied"] is False
    assert entitlements.get(USER) is None
    fake.subs["sub_2"] = sub_obj("sub_2", customer="cus_unknown", user=None)
    assert deliver(fake, event("customer.subscription.created", fake.subs["sub_2"]), T0 + 20)["applied"] is False


def test_an_event_that_is_not_ours_is_ignored(fake):
    assert deliver(fake, event("customer.created", {"id": "cus_1"}), T0)["reason"] == "ignored"
    assert deliver(fake, event("radar.early_fraud_warning.created", {"id": "issfr_1"}), T0)["reason"] == "logged"


# ----------------------------------------------------------------------------- packs, refunds, disputes
def test_a_pack_checkout_grants_once_and_waits_for_a_delayed_payment(fake):
    pay_catalog.set_catalog({"skus": {"credits_200": {"active": True}}})
    s = checkout_session(mode="payment", user=USER, pi="pi_p1", sku="credits_200", amount_total=999, paid=False)
    assert deliver(fake, event("checkout.session.completed", s), T0 + 10)["reason"] == "not_paid_yet" and paid_credits(T0 + 11) == 0
    s_paid = {**s, "payment_status": "paid"}
    assert deliver(fake, event("checkout.session.async_payment_succeeded", s_paid), T0 + 20)["applied"] is True
    assert deliver(fake, event("checkout.session.completed", s_paid), T0 + 30)["applied"] is False      # a second event for the same order
    assert paid_credits(T0 + 40) == 20 * plans.credit_scale()
    assert deliver(fake, event("checkout.session.async_payment_failed", s), T0 + 50)["reason"] == "async_payment_failed"


def test_a_partial_then_full_pack_refund_claws_back_in_proportion_and_replays_move_nothing(fake):
    pay_catalog.set_catalog({"skus": {"credits_200": {"active": True}}})
    deliver(fake, event("checkout.session.completed", checkout_session(mode="payment", user=USER, pi="pi_p1", sku="credits_200", amount_total=1000)), T0 + 10)
    full = paid_credits(T0 + 11)
    fake.charges["ch_p"] = charge_obj("ch_p", pi="pi_p1", amount=1000, refunded=250)
    deliver(fake, event("charge.refunded", fake.charges["ch_p"], eid="e_r1"), T0 + 20)
    assert paid_credits(T0 + 21) == full - full * 250 // 1000
    deliver(fake, event("charge.refunded", fake.charges["ch_p"], eid="e_r1_again"), T0 + 22)      # Stripe sends it twice
    assert paid_credits(T0 + 23) == full - full * 250 // 1000
    fake.charges["ch_p"] = charge_obj("ch_p", pi="pi_p1", amount=1000, refunded=1000)
    deliver(fake, event("charge.refunded", fake.charges["ch_p"]), T0 + 30)
    assert paid_credits(T0 + 31) == 0
    stale = charge_obj("ch_p", pi="pi_p1", amount=1000, refunded=250)                              # an old event arriving last cannot give anything back
    deliver(fake, event("charge.refunded", stale), T0 + 40)
    assert paid_credits(T0 + 41) == 0


def test_a_plan_refund_in_full_ends_the_plan_and_a_partial_one_does_not(fake):
    paid_sub(fake)
    deliver(fake, event("invoice.paid", fake.invoices["in_1"]), T0 + 100)
    fake.charges["ch_1"] = charge_obj("ch_1", pi="pi_1", amount=1499, refunded=500, invoice="in_1")
    r = deliver(fake, event("charge.refunded", fake.charges["ch_1"]), T0 + 200)
    assert r["partial"] is True and plan_of(T0 + 210)["plan"] == "pro"
    fake.charges["ch_1"] = charge_obj("ch_1", pi="pi_1", amount=1499, refunded=1499, invoice="in_1")
    deliver(fake, event("charge.refunded", fake.charges["ch_1"]), T0 + 220)
    assert plan_of(T0 + 230)["plan"] == "free" and plan_credits(T0 + 230) == 0
    deliver(fake, event("customer.subscription.updated", fake.subs["sub_1"]), T0 + 240)             # Stripe still calls the subscription active: the refund holds
    assert plan_of(T0 + 250)["plan"] == "free"


def test_a_plan_found_only_through_the_charges_invoice_still_refunds(fake):
    paid_sub(fake)                                                                                   # the engine never saw this payment (no snapshot): no PAYREF record
    fake.charges["ch_1"] = charge_obj("ch_1", pi="pi_unseen", amount=1499, refunded=1499, invoice="in_1")
    eng.apply_update(ps.snapshot(fake, "sub_1", now=T0 + 100), now=T0 + 100)
    r = deliver(fake, event("charge.refunded", fake.charges["ch_1"]), T0 + 200)
    assert r["partial"] is False and plan_of(T0 + 210)["plan"] == "free"


def test_a_dispute_ends_the_plan_and_a_won_dispute_gives_it_back(fake):
    paid_sub(fake)
    deliver(fake, event("invoice.paid", fake.invoices["in_1"]), T0 + 100)
    fake.charges["ch_1"] = charge_obj("ch_1", pi="pi_1", amount=1499, invoice="in_1")
    start_credits = plan_credits(T0 + 110)
    deliver(fake, event("charge.dispute.created", dispute_obj("dp_1", charge="ch_1")), T0 + 200)
    assert plan_of(T0 + 210)["plan"] == "free" and plan_credits(T0 + 210) == 0
    deliver(fake, event("charge.dispute.closed", dispute_obj("dp_1", charge="ch_1", status="lost")), T0 + 300)
    assert plan_of(T0 + 310)["plan"] == "free"
    deliver(fake, event("charge.dispute.closed", dispute_obj("dp_1", charge="ch_1", status="won")), T0 + 400)
    assert plan_of(T0 + 410)["plan"] == "pro" and plan_credits(T0 + 410) == start_credits


def test_a_pack_dispute_claws_back_and_a_won_dispute_returns_it(fake):
    pay_catalog.set_catalog({"skus": {"credits_450": {"active": True}}})
    deliver(fake, event("checkout.session.completed", checkout_session(mode="payment", user=USER, pi="pi_p2", sku="credits_450", amount_total=1999)), T0 + 10)
    full = paid_credits(T0 + 11)
    fake.charges["ch_p"] = charge_obj("ch_p", pi="pi_p2", amount=1999)
    deliver(fake, event("charge.dispute.created", dispute_obj("dp_2", charge="ch_p", amount=1999)), T0 + 20)
    assert paid_credits(T0 + 21) == 0
    deliver(fake, event("charge.dispute.closed", dispute_obj("dp_2", charge="ch_p", status="won", amount=1999)), T0 + 30)
    assert paid_credits(T0 + 31) == full


def test_a_failing_event_is_retried_not_lost_and_then_done(fake):
    paid_sub(fake)
    ev = event("invoice.paid", fake.invoices["in_1"], eid="evt_flaky")
    fake.fail = ps.StripeError(500, "api_error")
    with pytest.raises(ps.StripeError):
        deliver(fake, ev, T0 + 100)
    assert eng._get("EVT#web#evt_flaky")["status"] == "failed"
    fake.fail = None
    assert deliver(fake, ev, T0 + 200)["status"] == "processed"
    assert deliver(fake, ev, T0 + 300)["status"] == "duplicate"


# ----------------------------------------------------------------------------- checkout and portal
def consent(ok=True):
    return {"version": pay_consent.VERSION, "boxes": [True, ok]}


def checkout(fake, sku="pro_monthly", **kw):
    return ps.create_checkout(fake, USER, "p@example.org", sku, consent=kw.pop("consent", consent()), locale=kw.pop("locale", "en"), country=kw.pop("country", "GB"), origin="https://app.videomk.com",
                              now=kw.pop("now", T0), **kw)


def test_checkout_builds_the_hosted_session_from_the_design(pay):
    fake = FakeStripe()
    r = checkout(fake, cfg={**plans.config(), "pay_tax_mode": "stripe_tax"})   # the plain-Checkout (Stripe Tax) fallback; the default is Managed Payments since R444
    p = fake.session_params[0]
    assert r["url"].startswith("https://checkout.stripe.example/") and p["mode"] == "subscription" and p["line_items"] == [{"price": "price_pro_monthly", "quantity": 1}]
    assert p["client_reference_id"] == USER and p["customer"] == eng.customer_of(USER) and p["billing_address_collection"] == "required"
    assert p["automatic_tax"] == {"enabled": True} and p["tax_id_collection"] == {"enabled": True} and p["managed_payments"] == {"enabled": False}   # R450: explicit off, the sandbox account has Managed Payments on by default
    assert p["metadata"]["consent_v"] == pay_consent.VERSION and p["metadata"]["consent_boxes"] == "11" and p["subscription_data"]["metadata"]["user_id"] == USER
    assert p["success_url"].startswith("https://app.videomk.com/wallet/return?result=success") and "{CHECKOUT_SESSION_ID}" in p["success_url"] and p["cancel_url"] == "https://app.videomk.com/wallet/return?result=cancel"
    proof = eng._get(f"CHK#{r['session_id']}")
    assert proof["user_id"] == USER and proof["consent_version"] == pay_consent.VERSION and proof["boxes"] == [True, True] and proof["country"] == "GB"
    checkout(fake, now=T0 + 100)
    assert len(fake.customers) == 1                                   # the customer is made once and linked


def test_checkout_in_managed_payments_mode_leaves_tax_to_stripe(pay):
    fake = FakeStripe()
    checkout(fake, cfg={**plans.config(), "pay_tax_mode": "managed"})
    p = fake.session_params[0]
    assert p["managed_payments"] == {"enabled": True} and "automatic_tax" not in p
    # everything Stripe controls under Managed Payments is absent (docs update-checkout, "Remove unsupported parameters")
    forbidden = {"automatic_tax", "tax_id_collection", "customer_update", "payment_method_types", "payment_method_configuration", "adaptive_pricing", "shipping_address_collection", "shipping_options",
                 "invoice_creation", "billing_address_collection", "excluded_payment_method_types"}
    assert not forbidden & set(p) and not {"invoice_settings", "default_tax_rates", "application_fee_percent", "on_behalf_of", "transfer_data"} & set(p["subscription_data"])


def test_a_pack_checkout_is_payment_mode_with_an_invoice_and_needs_the_sku_to_be_on(pay):
    fake = FakeStripe()
    with pytest.raises(ps.PayError) as e:
        checkout(fake, "credits_200")
    assert e.value.code == "sku_unavailable"
    pay_catalog.set_catalog({"skus": {"credits_200": {"active": True}}})
    checkout(fake, "credits_200", cfg={**plans.config(), "pay_tax_mode": "stripe_tax"})
    p = fake.session_params[0]
    assert p["mode"] == "payment" and p["invoice_creation"]["enabled"] is True and p["payment_intent_data"]["metadata"]["sku"] == "credits_200" and "subscription_data" not in p
    checkout(fake, "credits_200", now=T0 + 500)                                                   # Managed Payments (the default): Stripe sends the invoice, so none is requested
    q = fake.session_params[1]
    assert q["mode"] == "payment" and "invoice_creation" not in q and q["managed_payments"] == {"enabled": True} and q["payment_intent_data"]["metadata"]["sku"] == "credits_200"


def test_checkout_needs_both_boxes_on_the_current_text(pay):
    fake = FakeStripe()
    for bad in (consent(False), {"version": "old", "boxes": [True, True]}, None, {"version": pay_consent.VERSION, "boxes": [True]}, {"version": pay_consent.VERSION, "boxes": "yes"}):
        with pytest.raises(ps.PayError) as e:
            checkout(fake, consent=bad)
        assert (e.value.status, e.value.code) == (400, "consent_required")
    assert fake.sessions == [] and fake.customers == {}


def test_a_second_plan_is_refused_with_who_manages_the_first(pay):
    fake = FakeStripe()
    entitlements.set_plan(USER, "pro", source="google", now=T0, until=T0 + 10 * DAY)
    with pytest.raises(ps.PayError) as e:
        checkout(fake, now=T0 + 5)
    assert (e.value.status, e.value.code, e.value.extra["managed_by"], e.value.key) == (409, "plan_managed_elsewhere", "google", "plan.pay.plan_managed_elsewhere")
    entitlements.set_plan(USER, "pro", source="web", now=T0, until=T0 + 10 * DAY)
    with pytest.raises(ps.PayError) as e:
        checkout(fake, now=T0 + 5)
    assert e.value.key == "plan.pay.plan_managed_here"
    pay_catalog.set_catalog({"skus": {"credits_200": {"active": True}}})
    checkout(fake, "credits_200", now=T0 + 6)                          # a pack is always allowed


def test_a_stripe_failure_is_a_plain_502_and_the_rate_limit_stops_a_flood(pay):
    fake = FakeStripe()
    fake.fail = ps.StripeError(500, "api_error", "secret details")
    with pytest.raises(ps.PayError) as e:
        checkout(fake)
    assert (e.value.status, e.value.code) == (502, "store_unavailable") and "secret" not in e.value.key
    fake.fail = None
    for i in range(ps.CHECKOUT_PER_HOUR - 1):
        checkout(fake, now=T0 + 10 + i)
    with pytest.raises(ps.PayError) as e:
        checkout(fake, now=T0 + 500)
    assert e.value.status == 429
    checkout(fake, now=T0 + 3700)                                      # the next hour is open again


def test_the_portal_needs_a_customer_and_returns_the_session_url(pay):
    fake = FakeStripe()
    with pytest.raises(ps.PayError) as e:
        ps.create_portal(fake, OTHER, origin="https://app.videomk.com")
    assert e.value.status == 404
    eng.link_customer(USER, "cus_7")
    r = ps.create_portal(fake, USER, origin="https://app.videomk.com")
    assert r["url"].startswith("https://billing.stripe.example/") and fake.portals[0]["customer"] == "cus_7" and fake.portals[0]["return_url"] == "https://app.videomk.com/wallet"


# ----------------------------------------------------------------------------- the 14-day refund of unused credits
def test_withdrawal_refunds_cancels_ends_the_plan_without_a_strike_and_is_safe_to_repeat(fake):
    paid_sub(fake)
    deliver(fake, event("invoice.paid", fake.invoices["in_1"]), T0 + 100)
    wallet.charge(USER, 1, now=T0 + 200)
    r = ps.withdraw(fake, USER, now=T0 + DAY)
    assert r["refunded_minor"] > 0 and r["refunded_minor"] < 1499 and fake.cancelled == ["sub_1"] and list(fake.refunds.values())[0]["metadata"]["videomk_withdraw"] == "1"
    assert plan_of(T0 + DAY + 5)["plan"] == "free" and plan_credits(T0 + DAY + 5) == 0
    with pytest.raises(ps.PayError):                                   # the second press: nothing left to withdraw
        ps.withdraw(fake, USER, now=T0 + DAY + 10)
    assert len(fake.refunds) == 1
    fake.charges["ch_1"] = charge_obj("ch_1", pi="pi_1", amount=1499, refunded=r["refunded_minor"], invoice="in_1")
    deliver(fake, event("charge.refunded", fake.charges["ch_1"]), T0 + DAY + 20)                       # Stripe's refund event follows
    assert eng.user_flags(USER).get("strikes") is None and plan_of(T0 + DAY + 30)["plan"] == "free"


def test_withdrawal_outside_the_window_or_without_a_plan_is_refused_in_plain_words(fake):
    paid_sub(fake)
    deliver(fake, event("invoice.paid", fake.invoices["in_1"]), T0 + 100)
    with pytest.raises(ps.PayError) as e:
        ps.withdraw(fake, USER, now=T0 + 15 * DAY)
    assert (e.value.status, e.value.key) == (409, "plan.pay.withdraw_window_over") and fake.refunds == {}
    with pytest.raises(ps.PayError) as e:
        ps.withdraw(fake, OTHER, now=T0)
    assert e.value.key == "plan.pay.withdraw_none"


def test_a_stripe_failure_during_withdrawal_changes_nothing_and_a_retry_completes_it(fake):
    paid_sub(fake)
    deliver(fake, event("invoice.paid", fake.invoices["in_1"]), T0 + 100)
    fake.fail = ps.StripeError(500, "api_error")
    with pytest.raises(ps.PayError) as e:
        ps.withdraw(fake, USER, now=T0 + DAY)
    assert e.value.status == 502 and plan_of(T0 + DAY + 1)["plan"] == "pro"
    fake.fail = None
    assert ps.withdraw(fake, USER, now=T0 + DAY + 60)["refunded_minor"] == 1499 and plan_of(T0 + DAY + 70)["plan"] == "free"


def test_a_pack_withdrawal_refunds_the_unused_share_and_its_refund_event_is_no_strike(fake):
    pay_catalog.set_catalog({"skus": {"credits_200": {"active": True}}})
    deliver(fake, event("checkout.session.completed", checkout_session(mode="payment", user=USER, pi="pi_p1", sku="credits_200", amount_total=1000)), T0 + 10)
    full = paid_credits(T0 + 11)
    wallet.charge(USER, full // 4, now=T0 + 20)
    r = ps.withdraw(fake, USER, order_id="pi_p1", now=T0 + DAY)
    assert r["refunded_minor"] == 1000 * (full - full // 4) // full
    fake.charges["ch_p"] = charge_obj("ch_p", pi="pi_p1", amount=1000, refunded=r["refunded_minor"])
    deliver(fake, event("charge.refunded", fake.charges["ch_p"]), T0 + DAY + 5)
    assert paid_credits(T0 + DAY + 6) == 0 and eng.user_flags(USER).get("strikes") is None
    with pytest.raises(ps.PayError):
        ps.withdraw(fake, OTHER, order_id="pi_p1", now=T0 + DAY + 10)                                  # another account's order is not theirs
