"""The one-time Stripe setup script and the webhook event list (R279). A fake opener stands in for Stripe: nothing is sent anywhere, no key is read from the environment."""
import io
import json
import os
import stat
import sys
import urllib.parse

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import pay_admin  # noqa: E402,F401  (imports cleanly without AWS)
import pay_stripe_setup as setup  # noqa: E402
from common import pay_catalog, pay_stripe as ps  # noqa: E402
from tests.pay_fakes import FakeStripe, event  # noqa: E402
from tests.pay_fixtures import pay, T0, USER  # noqa: E402,F401


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeApi:
    """A tiny Stripe: remembers what was created, answers lookups."""

    def __init__(self, existing_prices=()):
        self.sent = []
        self.prices = {k: {"id": f"price_{k}", "product": "prod_x", "lookup_key": k} for k in existing_prices}
        self.endpoints = []
        self.portals = []

    def __call__(self, req, timeout):
        url = urllib.parse.urlsplit(req.full_url)
        q = urllib.parse.parse_qs(url.query)
        body = dict(urllib.parse.parse_qsl((req.data or b"").decode()))
        self.sent.append((req.get_method(), url.path, body, req.get_header("Idempotency-key")))
        if req.get_method() == "GET":
            if url.path == "/v1/prices":
                key = q.get("lookup_keys[0]", [""])[0]
                return _Resp(json.dumps({"data": [self.prices[key]] if key in self.prices else []}).encode())
            if url.path == "/v1/webhook_endpoints":
                return _Resp(json.dumps({"data": self.endpoints}).encode())
            if url.path == "/v1/billing_portal/configurations":
                return _Resp(json.dumps({"data": self.portals}).encode())
            return _Resp(b'{"data":[]}')
        if url.path == "/v1/products":
            return _Resp(json.dumps({"id": "prod_" + body["metadata[videomk_plan]"]}).encode())
        if url.path == "/v1/prices":
            return _Resp(json.dumps({"id": "price_" + body["lookup_key"], "product": body["product"]}).encode())
        if url.path == "/v1/billing_portal/configurations":
            self.portals.append({"id": "bpc_1", "metadata": {"videomk": "pay-v1"}})
            return _Resp(b'{"id":"bpc_1"}')
        if url.path == "/v1/webhook_endpoints":
            self.endpoints.append({"id": "we_1", "url": body["url"]})
            return _Resp(json.dumps({"id": "we_1", "secret": "whsec_generated_by_stripe_once"}).encode())
        if url.path.startswith(("/v1/webhook_endpoints/", "/v1/products/")):   # an update of what exists (R444)
            return _Resp(json.dumps({"id": url.path.rsplit("/", 1)[1]}).encode())
        raise AssertionError(url.path)

    def writes(self):
        return [s for s in self.sent if s[0] != "GET"]


def test_the_plan_prices_are_the_catalogue_in_minor_units(pay):
    assert {k: (p, i, a) for k, p, i, a in setup.plan_prices()} == {"pro_monthly": ("pro", "month", 2000), "pro_yearly": ("pro", "year", 20000), "max_monthly": ("max", "month", 10000), "max_yearly": ("max", "year", 100000)}
    pay_catalog.set_catalog({"skus": {"max_yearly": {"active": False}}})
    assert "max_yearly" not in {k for k, *_ in setup.plan_prices()}


def test_a_dry_run_sends_nothing_that_changes_anything(pay):
    api, lines = FakeApi(), []
    setup.run(setup.Setup("rk_test_FAKE", opener=api), webhook_url="https://x.example/purchases/webhooks/stripe", apply=False, log=lines.append)
    assert api.writes() == [] and any("dry run" in l for l in lines)


def test_apply_creates_products_prices_with_lookup_keys_the_portal_and_the_webhook_and_hides_the_secret(pay, tmp_path):
    api, lines, out = FakeApi(), [], tmp_path / "whsec.txt"
    steps = setup.run(setup.Setup("rk_test_FAKE", opener=api), webhook_url="https://x.example/purchases/webhooks/stripe", apply=True, secret_out=str(out), log=lines.append)
    paths = [w[1] for w in api.writes()]
    assert paths.count("/v1/products") == 2 and paths.count("/v1/prices") == 4 and paths.count("/v1/billing_portal/configurations") == 1 and paths.count("/v1/webhook_endpoints") == 1
    prices = {w[2]["lookup_key"]: w[2] for w in api.writes() if w[1] == "/v1/prices"}
    assert prices["pro_monthly"]["unit_amount"] == "2000" and prices["pro_monthly"]["recurring[interval]"] == "month" and prices["max_yearly"]["unit_amount"] == "100000" and prices["max_yearly"]["recurring[interval]"] == "year"
    assert all(p["currency"] == "usd" and p["tax_behavior"] == "exclusive" for p in prices.values())
    portal = next(w[2] for w in api.writes() if w[1] == "/v1/billing_portal/configurations")
    assert portal["features[subscription_cancel][mode]"] == "at_period_end" and portal["features[subscription_update][default_allowed_updates][0]"] == "price" and portal["features[invoice_history][enabled]"] == "true"
    hook = next(w[2] for w in api.writes() if w[1] == "/v1/webhook_endpoints")
    sent_events = {v for k, v in hook.items() if k.startswith("enabled_events[")}
    assert sent_events == set(ps.HANDLED_EVENTS) and hook["api_version"] == ps.API_VERSION
    assert out.read_text() == "whsec_generated_by_stripe_once" and stat.S_IMODE(out.stat().st_mode) == 0o600
    assert "whsec_" not in "\n".join(lines) and steps["webhook"] == "we_1"
    assert all(w[3] for w in api.writes())                                                      # every write carries an idempotency key


def test_a_second_run_leaves_what_exists_alone(pay):
    api = FakeApi(existing_prices=("pro_monthly", "pro_yearly", "max_monthly", "max_yearly"))
    api.endpoints.append({"id": "we_old", "url": "https://x.example/purchases/webhooks/stripe"})
    setup.run(setup.Setup("rk_test_FAKE", opener=api), webhook_url="https://x.example/purchases/webhooks/stripe", apply=True, log=lambda *_: None)
    assert [w[1] for w in api.writes()] == ["/v1/billing_portal/configurations"]               # first run of THIS fake: no portal yet
    again = len(api.writes())
    setup.run(setup.Setup("rk_test_FAKE", opener=api), webhook_url="https://x.example/purchases/webhooks/stripe", apply=True, log=lambda *_: None)
    assert len(api.writes()) == again                                                           # and then nothing at all: a second --apply changes nothing


def test_the_script_reads_the_key_from_a_file_and_refuses_a_live_key_without_the_flag(tmp_path, capsys):
    key = tmp_path / "k"
    key.write_text("sk_live_FAKEFAKE")
    with pytest.raises(SystemExit) as e:
        setup.main(["--key-file", str(key), "--webhook-url", "https://x.example/h"])
    assert "LIVE" in str(e.value)
    key.write_text("not a key")
    with pytest.raises(SystemExit):
        setup.main(["--key-file", str(key), "--webhook-url", "https://x.example/h"])
    with pytest.raises(SystemExit):
        setup.main(["--key-file", str(key), "--webhook-url", "http://x.example/h"])
    assert "sk_live" not in capsys.readouterr().out


def test_every_event_the_endpoint_listens_to_is_understood_and_nothing_else_is_ignored_silently(pay):
    fake = FakeStripe()
    for kind in ps.HANDLED_EVENTS:
        obj = {"id": "x", "customer": "cus_1", "mode": "payment", "payment_status": "unpaid", "metadata": {}} if kind.startswith("checkout") else {"id": "x", "subscription": None}
        if kind.startswith("charge.dispute"):
            fake.charges["ch_1"] = {"id": "ch_1", "payment_intent": "pi_none", "amount": 1, "amount_refunded": 0}
            obj = {"id": "dp", "charge": "ch_1", "status": "lost"}
        if kind == "charge.refunded":
            obj = {"id": "ch_1", "payment_intent": "pi_none", "amount": 1, "amount_refunded": 1}
        if kind.startswith("customer.subscription"):
            fake.subs["x"] = {"id": "x", "status": "canceled", "customer": "cus_1", "items": {"data": [{"price": {"lookup_key": "pro_monthly"}}]}, "metadata": {"user_id": USER}}
        res = ps.handle_event(event(kind, obj), fake, now=T0)
        assert res.get("reason") != "ignored", kind
    assert ps.handle_event(event("customer.created", {"id": "cus"}), fake, now=T0)["reason"] == "ignored"
