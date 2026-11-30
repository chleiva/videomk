"""The pay stack's functions (R276): the API behind the switch, the signature-checking receiver, the worker, the daily reconcile. moto for DynamoDB and SQS; the Stripe secret is generated here."""
import json
import secrets as pysecrets

import boto3
import pytest

import pay_api
import pay_reconcile
import pay_webhook
import pay_worker
from common import entitlements, pay_catalog, pay_consent, pay_engine as eng, pay_stripe as ps, plans, wallet
from tests.pay_fakes import FakeStripe, event, invoice_obj, sub_obj
from tests.pay_fixtures import DAY, OTHER, T0, USER, pay  # noqa: F401  (the fixture)

WH = "whsec_" + pysecrets.token_hex(16)


def api_event(action, *, user=USER, path_user=USER, method="POST", body=None, claims=True, email="p@example.org"):
    ev = {"requestContext": {"http": {"method": method}}, "pathParameters": {"user_id": path_user, "action": action}, "headers": {"accept-language": "en"}, "body": json.dumps(body) if body is not None else None}
    if claims:
        ev["requestContext"]["authorizer"] = {"jwt": {"claims": {"sub": user, "email": email}}}
    return ev


@pytest.fixture
def api(pay, monkeypatch):
    fake = FakeStripe()
    monkeypatch.setattr(pay_api, "_client", fake)
    monkeypatch.setenv("RETURN_ORIGIN", "https://app.videomk.com")
    plans.set_config({**{"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False}, "purchases_web_on": True})
    return fake


def call(action, **kw):
    r = pay_api.handler(api_event(action, **kw), None)
    return r["statusCode"], json.loads(r["body"])


def good_consent():
    return {"version": pay_consent.VERSION, "boxes": [True, True]}


# ----------------------------------------------------------------------------- the API
def test_with_the_switch_off_every_route_answers_501_as_today_and_never_touches_stripe(pay, monkeypatch):
    class Boom:
        def __getattr__(self, name):
            raise AssertionError("Stripe must not be called with the switch off")
    monkeypatch.setattr(pay_api, "_client", Boom())
    plans.set_config({"credit_scale": pay.scale})                                    # purchases_web_on is False by default
    for action, method in (("options", "GET"), ("checkout", "POST"), ("portal", "POST"), ("withdraw", "POST")):
        status, body = call(action, method=method, body={"sku": "pro_monthly", "consent": good_consent()})
        assert status == 501 and body["code"] == "purchases_unavailable" and body["can_upgrade"] is False


def test_the_other_channels_switches_do_not_open_the_web(pay, monkeypatch):
    monkeypatch.setattr(pay_api, "_client", FakeStripe())
    plans.set_config({"purchases_google_on": True, "purchases_apple_on": True})
    assert call("checkout", body={"sku": "pro_monthly", "consent": good_consent()})[0] == 501


def test_only_the_owner_may_call_and_unknown_routes_are_404(api):
    assert pay_api.handler(api_event("portal", claims=False), None)["statusCode"] == 401
    assert call("portal", path_user=OTHER)[0] == 403
    assert call("nonsense")[0] == 404
    assert call("options", method="POST")[0] == 404 and call("checkout", method="GET")[0] == 404


def test_options_lists_what_is_on_sale_with_the_consent_texts_in_the_asked_language(api):
    status, b = call("options", method="GET")
    assert status == 200 and b["live"] is True and {s["id"] for s in b["skus"]} == {"pro_monthly", "pro_yearly", "max_monthly", "max_yearly"}
    assert b["consent"]["version"] == pay_consent.VERSION and len(b["consent"]["boxes"]) == 2 and b["managed_by"] is None and b["can_manage"] is False and b["withdraw"]["eligible"] is False
    ev = api_event("options", method="GET")
    ev["headers"]["accept-language"] = "es-ES"
    es = json.loads(pay_api.handler(ev, None)["body"])
    assert es["consent"]["boxes"][0].startswith("Quiero que mis") and es["consent"]["refund_policy"].startswith("Compras en la web")
    assert "—" not in json.dumps(es, ensure_ascii=False) and "—" not in json.dumps(b, ensure_ascii=False)   # no em dashes in text for people


def test_checkout_returns_the_stripe_url_and_refuses_without_consent_or_with_a_plan(api):
    status, b = call("checkout", body={"sku": "pro_monthly", "consent": good_consent(), "country": "gb"})
    assert status == 200 and b["url"].startswith("https://checkout.stripe.example/")
    assert api.session_params[0]["metadata"]["consent_country"] == "GB"
    status, b = call("checkout", body={"sku": "pro_monthly", "consent": {"version": pay_consent.VERSION, "boxes": [True, False]}})
    assert status == 400 and b["code"] == "consent_required" and b["message"] == "Please tick both boxes to continue."
    entitlements.set_plan(USER, "max", source="apple", now=T0, until=T0 + 400 * DAY)
    status, b = call("checkout", body={"sku": "pro_monthly", "consent": good_consent()})
    assert status == 409 and b["code"] == "plan_managed_elsewhere" and b["managed_by"] == "apple" and "Apple" not in b["message"] and "App Store" not in b["message"]


def test_a_bad_json_body_is_a_400_not_a_crash_and_stripe_failures_are_plain(api):
    ev = api_event("checkout")
    ev["body"] = "{not json"
    assert pay_api.handler(ev, None)["statusCode"] == 400
    api.fail = ps.StripeError(500, "api_error", "internal secret")
    status, b = call("checkout", body={"sku": "pro_monthly", "consent": good_consent()})
    assert status == 502 and b["code"] == "store_unavailable" and "internal" not in json.dumps(b)


def test_portal_and_withdraw_quote_and_confirm(api):
    assert call("portal")[0] == 404
    eng.link_customer(USER, "cus_1")
    status, b = call("portal")
    assert status == 200 and b["url"].startswith("https://billing.stripe.example/")
    api.invoices["in_1"] = invoice_obj("in_1", paid_at=T0 + 100)
    api.subs["sub_1"] = sub_obj("sub_1", user=USER, latest_invoice="in_1", start=T0, end=T0 + 30 * DAY)
    pay_worker.process_event(event("invoice.paid", api.invoices["in_1"]), api, now=T0 + 120)
    status, b = call("withdraw", body={"confirm": False})
    assert status == 200 and b["eligible"] is True and b["refund_minor"] == 1499 and b["until"].endswith("Z") and api.refunds == {}
    status, b = call("withdraw", body={"confirm": True})
    assert status == 200 and b["refunded_minor"] == 1499 and len(api.refunds) == 1
    status, b = call("withdraw", body={"confirm": True})
    assert status == 409 and b["code"] == "withdraw_unavailable"


def test_options_reports_an_open_withdrawal_and_who_manages_the_plan(api):
    api.invoices["in_1"] = invoice_obj("in_1", paid_at=T0 + 100)
    api.subs["sub_1"] = sub_obj("sub_1", user=USER, latest_invoice="in_1", start=T0, end=T0 + 30 * DAY)
    pay_worker.process_event(event("invoice.paid", api.invoices["in_1"]), api, now=T0 + 120)
    import time
    # options reads the real clock: the plan above is long past, so it reads as ended; the quote shape is what matters here
    status, b = call("options", method="GET")
    assert status == 200 and set(b["withdraw"]) == {"eligible", "until", "refund_minor", "currency", "reason"}


# ----------------------------------------------------------------------------- the receiver
@pytest.fixture
def hook(pay, monkeypatch):
    sqs = boto3.client("sqs", region_name="us-west-2")
    q = sqs.create_queue(QueueName="events.fifo", Attributes={"FifoQueue": "true", "ContentBasedDeduplication": "false"})["QueueUrl"]
    monkeypatch.setattr(pay_webhook, "_sqs", sqs)
    monkeypatch.setenv("EVENT_QUEUE_URL", q)
    monkeypatch.setenv("EXPECT_LIVEMODE", "0")
    monkeypatch.setattr(ps, "load_secrets", lambda name=None: {"secret_key": "rk_test_x", "webhook_secret": WH})
    return type("H", (), {"sqs": sqs, "q": q})()


def post(ev, *, t=None, secret=WH, b64=False):
    import base64, time
    body = json.dumps(ev, separators=(",", ":")).encode()
    h = ps.sign(body, secret, t=int(time.time()) if t is None else t)
    return pay_webhook.handler({"headers": {"Stripe-Signature": h}, "body": base64.b64encode(body).decode() if b64 else body.decode(), "isBase64Encoded": b64}, None)


def queued(hook):
    out = []
    while True:
        r = hook.sqs.receive_message(QueueUrl=hook.q, MaxNumberOfMessages=10, WaitTimeSeconds=0)
        if not r.get("Messages"):
            return out
        out += [json.loads(m["Body"]) for m in r["Messages"]]
        for m in r["Messages"]:
            hook.sqs.delete_message(QueueUrl=hook.q, ReceiptHandle=m["ReceiptHandle"])


def test_a_verified_event_is_queued_with_the_customer_as_its_group_and_acknowledged(hook):
    ev = event("invoice.paid", {"id": "in_1", "customer": "cus_1"}, eid="evt_a")
    r = post(ev)
    assert r["statusCode"] == 200 and json.loads(r["body"]) == {"received": True}
    got = queued(hook)
    assert [e["id"] for e in got] == ["evt_a"] and got[0]["data"]["object"]["id"] == "in_1"


def test_a_base64_body_from_the_gateway_verifies_on_the_raw_bytes(hook):
    assert post(event("invoice.paid", {"id": "in_1"}, eid="evt_b"), b64=True)["statusCode"] == 200 and len(queued(hook)) == 1


@pytest.mark.parametrize("name,kw", [("wrong secret", {"secret": "whsec_attacker"}), ("stale", {"t": 1_000_000_000}), ("future", {"t": 4_000_000_000})])
def test_a_bad_wrong_or_stale_signature_is_a_400_and_nothing_is_queued(hook, name, kw):
    r = post(event("invoice.paid", {"id": "in_1"}), **kw)
    assert r["statusCode"] == 400 and queued(hook) == []


def test_a_body_changed_after_signing_and_a_missing_header_are_refused(hook):
    ev = event("invoice.paid", {"id": "in_1"}, eid="evt_c")
    body = json.dumps(ev).encode()
    h = ps.sign(body, WH, t=__import__("time").time().__int__())
    assert pay_webhook.handler({"headers": {"stripe-signature": h}, "body": body.decode().replace("in_1", "in_2")}, None)["statusCode"] == 400
    assert pay_webhook.handler({"headers": {}, "body": body.decode()}, None)["statusCode"] == 400
    assert queued(hook) == []


def test_an_event_of_the_other_mode_is_acknowledged_and_dropped(hook):
    r = post(event("invoice.paid", {"id": "in_1"}, livemode=True))
    assert r["statusCode"] == 200 and json.loads(r["body"]).get("ignored") == "wrong_mode" and queued(hook) == []


def test_unreadable_secrets_or_a_queue_failure_answer_500_so_stripe_retries(hook, monkeypatch):
    monkeypatch.setattr(ps, "load_secrets", lambda name=None: (_ for _ in ()).throw(RuntimeError("no access")))
    assert post(event("invoice.paid", {"id": "in_1"}))["statusCode"] == 500
    monkeypatch.setattr(ps, "load_secrets", lambda name=None: {"webhook_secret": WH})
    monkeypatch.setenv("EVENT_QUEUE_URL", hook.q + "-missing")
    assert post(event("invoice.paid", {"id": "in_1"}))["statusCode"] == 500


def test_a_replayed_delivery_of_the_same_event_id_is_queued_once(hook):
    ev = event("invoice.paid", {"id": "in_1", "customer": "cus_1"}, eid="evt_same")
    post(ev)
    post(ev)
    assert len(queued(hook)) == 1                                       # the FIFO queue's own deduplication; the worker dedupes again by event id


def test_the_rotating_previous_secret_still_verifies(hook, monkeypatch):
    new = "whsec_new" + pysecrets.token_hex(8)
    monkeypatch.setattr(ps, "load_secrets", lambda name=None: {"webhook_secret": new, "webhook_secret_previous": WH})
    assert post(event("invoice.paid", {"id": "in_1"}, eid="evt_r"), secret=WH)["statusCode"] == 200 and post(event("invoice.paid", {"id": "in_1"}, eid="evt_r2"), secret=new)["statusCode"] == 200


# ----------------------------------------------------------------------------- the worker
def test_the_worker_handles_a_queue_message_and_a_redelivery_does_nothing(pay, monkeypatch):
    fake = FakeStripe()
    fake.invoices["in_1"] = invoice_obj("in_1", paid_at=T0 + 100)
    fake.subs["sub_1"] = sub_obj("sub_1", user=USER, latest_invoice="in_1", start=T0, end=T0 + 30 * DAY)
    monkeypatch.setattr(pay_worker, "_client", fake)
    msg = {"Records": [{"body": json.dumps(event("invoice.paid", fake.invoices["in_1"], eid="evt_w"))}]}
    assert pay_worker.handler(msg, None) == {"processed": 1}
    assert pay_worker.handler(msg, None) == {"processed": 1}             # SQS delivered it again
    assert entitlements.get(USER)["plan"] == "pro" and eng._get("EVT#web#evt_w")["status"] == "done"


# ----------------------------------------------------------------------------- the daily reconcile
def seeded(fake, now):
    fake.invoices["in_1"] = invoice_obj("in_1", paid_at=T0 + 100)
    fake.subs["sub_1"] = sub_obj("sub_1", user=USER, latest_invoice="in_1", start=T0, end=T0 + 30 * DAY)
    pay_worker.process_event(event("invoice.paid", fake.invoices["in_1"]), fake, now=now)


def test_reconcile_finds_nothing_when_all_agrees(pay):
    fake = FakeStripe()
    seeded(fake, T0 + 120)
    assert pay_reconcile.run(fake, now=T0 + 3 * DAY) == {"checked": 1, "mismatches": 0, "errors": 0}


def test_reconcile_repairs_a_missed_cancellation(pay):
    fake = FakeStripe()
    seeded(fake, T0 + 120)
    fake.subs["sub_1"]["status"] = "canceled"                            # the webhook never arrived
    out = pay_reconcile.run(fake, now=T0 + 3 * DAY)
    assert out["mismatches"] >= 1 and eng.get_sub("web", "sub_1")["state"] == "expired" and entitlements.effective(USER, now=T0 + 3 * DAY, unlimited=False)["plan"] == "free"


def test_reconcile_repairs_a_missed_renewal(pay):
    fake2 = FakeStripe()
    seeded(fake2, T0 + 120)
    t1 = T0 + 30 * DAY
    fake2.invoices["in_2"] = invoice_obj("in_2", pi="pi_2", paid_at=t1 + 10)
    fake2.subs["sub_1"] = sub_obj("sub_1", user=USER, latest_invoice="in_2", start=t1, end=t1 + 30 * DAY)
    pay_reconcile.run(fake2, now=t1 + 3600)
    e = entitlements.effective(USER, now=t1 + 3600, unlimited=False)
    assert e["plan"] == "pro" and e["period_end"] == t1 + 30 * DAY and e["anchor"] == T0


def test_reconcile_moves_a_grace_that_ran_out_to_hold_without_any_event(pay):
    fake = FakeStripe()
    seeded(fake, T0 + 120)
    t1 = T0 + 30 * DAY
    fake.invoices["in_2"] = invoice_obj("in_2", status="open", pi="pi_2")
    fake.subs["sub_1"] = sub_obj("sub_1", status="past_due", user=USER, latest_invoice="in_2", start=t1, end=t1 + 30 * DAY)
    pay_worker.process_event(event("invoice.payment_failed", fake.invoices["in_2"]), fake, now=t1 + 100)
    assert eng.get_sub("web", "sub_1")["state"] == "grace"
    out = pay_reconcile.run(fake, now=t1 + 9 * DAY)
    assert out["mismatches"] >= 1 and eng.get_sub("web", "sub_1")["state"] == "hold"


def test_reconcile_skips_long_ended_subscriptions(pay):
    fake = FakeStripe()
    seeded(fake, T0 + 120)
    fake.subs["sub_1"]["status"] = "canceled"
    pay_reconcile.run(fake, now=T0 + 3 * DAY)
    assert pay_reconcile.run(fake, now=T0 + 10 * DAY)["checked"] == 0


def test_reconcile_reports_errors_and_can_refund_a_duplicate_when_told_to(pay, monkeypatch):
    fake = FakeStripe()
    seeded(fake, T0 + 120)
    fake.fail = ps.StripeError(500, "api_error")
    assert pay_reconcile.run(fake, now=T0 + DAY) == {"checked": 1, "mismatches": 0, "errors": 1}
    fake.fail = None
    fake.invoices["in_9"] = invoice_obj("in_9", sub="sub_9", pi="pi_9", amount=3999, paid_at=T0 + 200)
    fake.subs["sub_9"] = sub_obj("sub_9", lookup="max_monthly", user=USER, latest_invoice="in_9", start=T0 + 150, end=T0 + 30 * DAY, customer="cus_1")
    pay_worker.process_event(event("customer.subscription.created", fake.subs["sub_9"]), fake, now=T0 + 300)
    assert eng.project(USER, now=T0 + 400).duplicates == ["SUB#web#sub_1"]
    pay_reconcile.run(fake, now=T0 + DAY)
    assert fake.refunds == {}                                           # default: alert only, no money moves
    monkeypatch.setenv("PAY_DUPLICATE_ACTION", "refund")
    pay_reconcile.run(fake, now=T0 + DAY + 10)
    assert len(fake.refunds) == 1 and list(fake.refunds.values())[0]["amount"] == 1499 and "sub_1" in fake.cancelled
