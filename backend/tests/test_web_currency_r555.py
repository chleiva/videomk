"""R555: the web price in the visitor's currency (GBP, EUR, USD fallback). The amounts are the runtime knob `price_options` (never invented in code); the catalogue endpoint lists them, Checkout is created in the
chosen currency only when that price has an amount, and the setup script ADDS currency options to existing Stripe prices (idempotent, dry run by default). Offline: a fake opener and a fake Stripe; no key, no network."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import pay_stripe_setup as setup  # noqa: E402
import pay_api  # noqa: E402
from common import pay_catalog, pay_consent, pay_stripe as ps, plans  # noqa: E402
from tests.pay_fakes import FakeStripe  # noqa: E402
from tests.pay_fixtures import T0, USER, pay  # noqa: E402,F401
from tests.test_pay_setup_r279 import FakeApi  # noqa: E402

OPTIONS = {"pro": {"monthly": {"gbp": 1849}, "yearly": {"gbp": 18499, "eur": 21999}}, "max": {"monthly": {"gbp": 9199}}}


def cfg(**kw):
    return {**plans.config(), "price_options": OPTIONS, **kw}


def checkout(fake, sku="pro_monthly", **kw):
    return ps.create_checkout(fake, USER, "p@example.org", sku, consent={"version": pay_consent.VERSION, "boxes": [True, True]}, locale="en", country=kw.pop("country", "GB"), origin="https://app.videomk.com",
                              now=kw.pop("now", T0), **kw)


# ----------------------------------------------------------------------------- the knob
def test_the_knob_defaults_to_usd_only_and_is_checked():
    assert plans._coerce("price_options", "{}") == {} and plans.KNOBS["price_options"][0] == {}
    assert plans._coerce("price_options", json.dumps(OPTIONS)) == OPTIONS
    for bad in ('{"free": {"monthly": {"gbp": 500}}}', '{"pro": {"weekly": {"gbp": 500}}}', '{"pro": {"monthly": {"jpy": 5000}}}', '{"pro": {"monthly": {"gbp": 18.49}}}', '{"pro": {"monthly": {"gbp": 5}}}', "[1]", "nope"):
        with pytest.raises(ValueError):
            plans._coerce("price_options", bad)


def test_the_catalogue_lists_usd_always_and_other_currencies_only_with_an_amount():
    plain = {p["id"]: p for p in plans.catalog(plans.clean_config({}))}
    assert plain["pro"]["prices"] == {"monthly": {"usd": 2000}, "yearly": {"usd": 20000}} and plain["max"]["price_usd"] == {"monthly": 100.0, "yearly": 1000.0}
    assert "prices" not in plain["free"]
    got = {p["id"]: p for p in plans.catalog(plans.clean_config({"price_options": OPTIONS}))}
    assert got["pro"]["prices"]["monthly"] == {"usd": 2000, "gbp": 1849} and got["pro"]["prices"]["yearly"] == {"usd": 20000, "gbp": 18499, "eur": 21999}
    assert got["max"]["prices"]["monthly"] == {"usd": 10000, "gbp": 9199} and got["max"]["prices"]["yearly"] == {"usd": 100000}      # nothing invented for what is not configured


def test_the_currency_follows_the_country_and_never_a_currency_without_an_amount(pay):
    assert [pay_catalog.currency_for_country(c) for c in ("GB", "gb", "DE", "FR", "US", "", None, "KR")] == ["gbp", "gbp", "eur", "eur", "usd", "usd", "usd", "usd"]
    row = pay_catalog.sku("pro_monthly")
    c = cfg()
    assert pay_catalog.checkout_currency(row, "gbp", "US", c) == "gbp"             # the person's own choice wins
    assert pay_catalog.checkout_currency(row, None, "GB", c) == "gbp"             # else the country
    assert pay_catalog.checkout_currency(row, None, "DE", c) == "usd"             # EUR has no monthly Pro amount: the base
    assert pay_catalog.checkout_currency(row, "eur", "DE", c) == "usd"
    assert pay_catalog.checkout_currency(row, "jpy", "GB", plans.config()) == "usd"   # nothing configured: USD for everyone


# ----------------------------------------------------------------------------- checkout
def test_checkout_in_gbp_sends_the_currency_and_records_it(pay):
    fake = FakeStripe()
    checkout(fake, currency="gbp", cfg=cfg())
    p = fake.session_params[0]
    assert p["currency"] == "gbp" and p["metadata"]["currency"] == "gbp" and p["subscription_data"]["metadata"]["currency"] == "gbp" and p["line_items"] == [{"price": "price_pro_monthly", "quantity": 1}]


def test_checkout_falls_back_to_the_country_then_to_usd_with_no_currency_parameter(pay):
    fake = FakeStripe()
    checkout(fake, cfg=cfg(), country="GB")                                           # no choice: the UK gets pounds
    checkout(fake, sku="max_yearly", cfg=cfg(), country="GB", now=T0 + 500, currency="gbp")   # no GBP amount for Max yearly: USD
    checkout(fake, cfg={**plans.config()}, country="GB", currency="gbp", now=T0 + 1000)   # nothing configured at all
    assert fake.session_params[0]["currency"] == "gbp" and "currency" not in fake.session_params[1] and "currency" not in fake.session_params[2]


def test_the_options_route_lists_the_prices_per_sku(pay, monkeypatch):
    plans.set_config({"credit_scale": pay.scale, "welcome_credits": 0, "weekly_allowance": False, "purchases_web_on": True, "price_options": OPTIONS})
    out = pay_api.options(USER, "en", T0, plans.config())
    prices = {s["id"]: s["prices"] for s in out["skus"] if s["kind"] == "plan"}
    assert prices["pro_monthly"] == {"usd": 2000, "gbp": 1849} and prices["pro_yearly"] == {"usd": 20000, "gbp": 18499, "eur": 21999} and prices["max_yearly"] == {"usd": 100000}


# ----------------------------------------------------------------------------- the setup script
class OptApi(FakeApi):
    """FakeApi whose existing prices carry whatever currency options a test gives them, and which accepts the price update."""

    def __init__(self, options=None, **kw):
        super().__init__(**kw)
        self.options = options or {}
        for k, p in self.prices.items():
            p["unit_amount"] = {"pro_monthly": 2000, "pro_yearly": 20000, "max_monthly": 10000, "max_yearly": 100000}[k]
            p["currency_options"] = self.options.get(k, {})


def _api(options=None):
    api = OptApi(options, existing_prices=("pro_monthly", "pro_yearly", "max_monthly", "max_yearly"))
    orig = FakeApi.__call__

    def call(req, timeout):
        import urllib.parse
        path = urllib.parse.urlsplit(req.full_url).path
        if req.get_method() == "POST" and path.startswith("/v1/prices/"):
            api.sent.append((req.get_method(), path, dict(urllib.parse.parse_qsl((req.data or b"").decode())), req.get_header("Idempotency-key")))
            return type("R", (), {"__enter__": lambda s: s, "__exit__": lambda s, *a: False, "read": lambda s: b'{"id":"price_x"}'})()
        return orig(api, req, timeout)
    return api, call


def run(api_call, api, apply, **kw):
    lines = []
    setup.run(setup.Setup("rk_test_FAKE", opener=api_call), webhook_url="https://x.example/purchases/webhooks/stripe", apply=apply, log=lines.append, price_options=kw.pop("price_options", OPTIONS), **kw)
    return lines


def test_dry_run_reports_the_options_and_sends_no_write(pay):
    api, call = _api()
    lines = run(call, api, False)
    assert [w for w in api.writes() if w[1].startswith("/v1/prices")] == []
    text = "\n".join(lines)
    assert "price pro_monthly: add GBP 1849" in text and "price max_monthly: add GBP 9199" in text and "price pro_yearly: add EUR 21999, GBP 18499" in text and "price max_yearly: add" not in text


def test_apply_adds_currency_options_inclusive_with_idempotency_keys_and_a_rerun_changes_nothing(pay):
    api, call = _api()
    run(call, api, True)
    ups = {w[1]: w for w in api.writes() if w[1].startswith("/v1/prices/")}
    assert set(ups) == {"/v1/prices/price_pro_monthly", "/v1/prices/price_pro_yearly", "/v1/prices/price_max_monthly"}
    b = ups["/v1/prices/price_pro_yearly"][2]
    assert b["currency_options[gbp][unit_amount]"] == "18499" and b["currency_options[gbp][tax_behavior]"] == "inclusive" and b["currency_options[eur][unit_amount]"] == "21999"
    assert all(w[3] for w in ups.values())
    # a second run against Stripe as it now is (the options present) writes nothing to prices
    done = {"pro_monthly": {"gbp": {"unit_amount": 1849, "tax_behavior": "inclusive"}}, "pro_yearly": {"gbp": {"unit_amount": 18499, "tax_behavior": "inclusive"}, "eur": {"unit_amount": 21999, "tax_behavior": "inclusive"}},
            "max_monthly": {"gbp": {"unit_amount": 9199, "tax_behavior": "inclusive"}}}
    api2, call2 = _api(done)
    lines = run(call2, api2, True)
    assert [w for w in api2.writes() if w[1].startswith("/v1/prices")] == [] and "already there" in "\n".join(lines)


def test_an_existing_option_with_another_amount_is_reported_never_changed_and_others_are_kept(pay):
    api, call = _api({"pro_yearly": {"gbp": {"unit_amount": 19999, "tax_behavior": "inclusive"}}})
    lines = run(call, api, True)
    assert "DRIFT" in "\n".join(lines) and "GBP" in "\n".join(lines)
    up = next(w for w in api.writes() if w[1] == "/v1/prices/price_pro_yearly")
    assert "currency_options[gbp][unit_amount]" in up[2] and up[2]["currency_options[gbp][unit_amount]"] == "19999" and up[2]["currency_options[eur][unit_amount]"] == "21999"   # GBP kept as Stripe has it, EUR added


def test_nothing_configured_means_no_price_write_at_all(pay):
    api, call = _api()
    run(call, api, True, price_options={})
    assert [w for w in api.writes() if w[1].startswith("/v1/prices")] == []


def test_new_prices_are_created_with_their_options_in_one_call(pay):
    api = FakeApi()
    lines = []
    setup.run(setup.Setup("rk_test_FAKE", opener=api), webhook_url="https://x.example/purchases/webhooks/stripe", apply=True, log=lines.append, price_options=OPTIONS)
    p = {w[2]["lookup_key"]: w[2] for w in api.writes() if w[1] == "/v1/prices"}
    assert p["pro_monthly"]["currency_options[gbp][unit_amount]"] == "1849" and p["pro_monthly"]["currency_options[gbp][tax_behavior]"] == "inclusive" and "currency_options[gbp][unit_amount]" not in p["max_yearly"]


def test_load_price_options_checks_the_file_and_prints_no_secret(tmp_path):
    f = tmp_path / "p.json"
    f.write_text(json.dumps(OPTIONS))
    assert setup.load_price_options(str(f)) == OPTIONS and setup.load_price_options() == {}
    f.write_text('{"pro": {"monthly": {"gbp": 18.49}}}')
    with pytest.raises(ValueError):
        setup.load_price_options(str(f))


def test_the_live_key_still_needs_the_flag(tmp_path):
    key = tmp_path / "k"
    key.write_text("rk_live_FAKEFAKE")
    with pytest.raises(SystemExit):
        setup.main(["--key-file", str(key), "--webhook-url", "https://x.example/h"])


def test_the_update_never_names_the_price_own_usd_currency_again(pay):
    # real Stripe lists the top-level currency (usd) inside currency_options; an update that repeats it is refused with 400 (seen on the first live run)
    api, call = _api({"pro_monthly": {"usd": {"unit_amount": 2000, "tax_behavior": "inclusive"}}})
    run(call, api, True)
    up = next(w for w in api.writes() if w[1] == "/v1/prices/price_pro_monthly")
    assert not any(k.startswith("currency_options[usd]") for k in up[2]) and up[2]["currency_options[gbp][unit_amount]"] == "1849"
