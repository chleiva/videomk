"""stripe_setup.py (R444): the setup run that takes its key from Secrets Manager. A fake Secrets Manager and a fake Stripe stand in: nothing leaves the test, no key is real."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import pay_admin  # noqa: E402
import pay_stripe_setup as core  # noqa: E402
import stripe_setup as ss  # noqa: E402
from common import pay_engine as eng, pay_stripe as ps  # noqa: E402
from tests.pay_fakes import FakeStripe  # noqa: E402
from tests.pay_fixtures import T0, USER, pay  # noqa: E402,F401
from tests.test_pay_setup_r279 import FakeApi  # noqa: E402

URL = "https://abc123.execute-api.eu-west-1.amazonaws.com/purchases/webhooks/stripe"


class _NotFound(Exception):
    pass


class FakeSecrets:
    class exceptions:
        ResourceNotFoundException = _NotFound

    def __init__(self, store):
        self.store, self.puts = store, []

    def get_secret_value(self, SecretId):
        if SecretId not in self.store:
            raise _NotFound(SecretId)
        return {"SecretString": self.store[SecretId]}

    def put_secret_value(self, SecretId, SecretString):
        self.store[SecretId] = SecretString
        self.puts.append(SecretId)


class FakeCfn:
    def describe_stacks(self, StackName):
        return {"Stacks": [{"Outputs": [{"OutputKey": "PayTableName", "OutputValue": "t"}, {"OutputKey": "PayApiUrl", "OutputValue": "https://abc123.execute-api.eu-west-1.amazonaws.com/"}]}]}


class FakeSession:
    def __init__(self, store):
        self.sm = FakeSecrets(store)

    def client(self, name):
        return {"secretsmanager": self.sm, "cloudformation": FakeCfn()}[name]


def store(stage="qa", key="rk_test_FAKEFAKE", runtime=True):
    s = {f"videomk/{stage}/pay-setup/stripe": json.dumps({"secret_key": key})}
    if runtime:
        s[f"videomk/{stage}/pay/stripe"] = json.dumps({"secret_key": "rk_test_RUNTIME"})
    return s


def test_the_setup_secret_is_not_one_the_pay_functions_may_read():
    """The runtime policy allows videomk/<stage>/pay/stripe-* : the setup secret must not match it."""
    import fnmatch
    assert not fnmatch.fnmatch(ss.setup_secret_name("qa") + "-AbCdEf", ss.runtime_secret_name("qa") + "-*")


def test_a_dry_run_reads_stripe_changes_nothing_and_stores_nothing(pay, capsys):
    api, sess = FakeApi(), FakeSession(store())
    ss.main(["--stage", "qa"], boto_session=sess, opener=api, log=print)
    assert api.writes() == [] and sess.sm.puts == []
    out = capsys.readouterr().out
    assert "dry run" in out and "rk_test" not in out and URL in out


def test_apply_creates_everything_and_puts_the_signing_secret_straight_into_secrets_manager(pay, capsys):
    api, sess = FakeApi(), FakeSession(store())
    ss.main(["--stage", "qa", "--apply"], boto_session=sess, opener=api, log=print)
    paths = [w[1] for w in api.writes()]
    assert paths.count("/v1/prices") == 4 and paths.count("/v1/webhook_endpoints") == 1 and paths.count("/v1/billing_portal/configurations") == 1
    run = json.loads(sess.sm.store["videomk/qa/pay/stripe"])
    assert run == {"secret_key": "rk_test_RUNTIME", "webhook_secret": "whsec_generated_by_stripe_once"}
    out = capsys.readouterr().out
    assert "whsec_" not in out and "rk_test" not in out and "delete-secret" in out


def test_a_second_apply_changes_nothing_and_a_rotated_secret_keeps_the_old_one(pay):
    api, sess = FakeApi(), FakeSession(store())
    ss.main(["--stage", "qa", "--apply"], boto_session=sess, opener=api, log=lambda *_: None)
    api.prices = {k: {"id": f"price_{k}", "product": "prod_x", "lookup_key": k} for k in ("pro_monthly", "pro_yearly", "max_monthly", "max_yearly")}
    n = len(api.writes())
    ss.main(["--stage", "qa", "--apply"], boto_session=sess, opener=api, log=lambda *_: None)
    assert len(api.writes()) == n and len(sess.sm.puts) == 1
    ss.store_webhook_secret(sess.sm, "qa", "whsec_new_one")
    run = json.loads(sess.sm.store["videomk/qa/pay/stripe"])
    assert run["webhook_secret"] == "whsec_new_one" and run["webhook_secret_previous"] == "whsec_generated_by_stripe_once" and run["secret_key"] == "rk_test_RUNTIME"


def test_the_stages_and_the_modes_never_cross(pay):
    with pytest.raises(SystemExit) as e:
        ss.main(["--stage", "qa"], boto_session=FakeSession(store(key="rk_live_FAKEFAKE")), opener=FakeApi())
    assert "only prod" in str(e.value)
    with pytest.raises(SystemExit) as e:
        ss.main(["--stage", "prod"], boto_session=FakeSession(store("prod")), opener=FakeApi())
    assert "TEST key on prod" in str(e.value)
    with pytest.raises(SystemExit) as e:
        ss.main(["--stage", "prod"], boto_session=FakeSession(store("prod", key="rk_live_FAKEFAKE")), opener=FakeApi())
    assert "--live" in str(e.value)
    with pytest.raises(SystemExit):
        ss.main(["--stage", "qa"], boto_session=FakeSession(store(key="not a key")), opener=FakeApi())


def test_a_missing_secret_says_what_to_create_and_a_missing_runtime_secret_is_never_invented(pay):
    with pytest.raises(SystemExit) as e:
        ss.main(["--stage", "qa"], boto_session=FakeSession({}), opener=FakeApi())
    assert "pay-setup/stripe" in str(e.value)
    with pytest.raises(SystemExit) as e:
        ss.main(["--stage", "qa", "--apply"], boto_session=FakeSession(store(runtime=False)), opener=FakeApi(), log=lambda *_: None)
    assert "pay/stripe" in str(e.value)


def test_a_price_whose_amount_drifted_is_reported_and_replaced_only_on_request(pay):
    def api_with_drift():
        api = FakeApi(existing_prices=("pro_monthly",))
        api.prices["pro_monthly"]["unit_amount"] = 1499
        return api
    lines = []
    api = api_with_drift()
    core.run(core.Setup("rk_test_FAKE", opener=api), webhook_url=URL, apply=True, log=lines.append)
    assert any("DRIFT" in l and "--fix-prices" in l for l in lines) and not [w for w in api.writes() if w[1] == "/v1/prices" and w[2]["lookup_key"] == "pro_monthly"]
    api = api_with_drift()
    core.run(core.Setup("rk_test_FAKE", opener=api), webhook_url=URL, apply=True, fix_prices=True, log=lambda *_: None)
    new = [w for w in api.writes() if w[1] == "/v1/prices" and w[2]["lookup_key"] == "pro_monthly"]
    assert len(new) == 1 and new[0][2]["unit_amount"] == "2000" and new[0][2]["transfer_lookup_key"] == "true"


def test_the_portal_charges_an_upgrade_at_once_and_waits_for_the_renewal_on_a_downgrade(pay):
    api = FakeApi()
    core.run(core.Setup("rk_test_FAKE", opener=api), webhook_url=URL, apply=True, log=lambda *_: None)
    portal = next(w[2] for w in api.writes() if w[1] == "/v1/billing_portal/configurations")
    assert portal["features[subscription_update][proration_behavior]"] == "always_invoice"
    assert portal["features[subscription_update][schedule_at_period_end][conditions][0][type]"] == "decreasing_item_amount"
    assert portal["features[subscription_update][schedule_at_period_end][conditions][1][type]"] == "shortening_interval"
    assert portal["features[subscription_cancel][mode]"] == "at_period_end" and portal["features[payment_method_update][enabled]"] == "true"


def test_an_endpoint_with_an_old_event_list_is_brought_in_line(pay):
    api = FakeApi(existing_prices=("pro_monthly", "pro_yearly", "max_monthly", "max_yearly"))
    api.endpoints.append({"id": "we_old", "url": URL, "enabled_events": ["invoice.paid"]})
    core.run(core.Setup("rk_test_FAKE", opener=api), webhook_url=URL, apply=True, log=lambda *_: None)
    upd = [w for w in api.writes() if w[1] == "/v1/webhook_endpoints/we_old"]
    assert len(upd) == 1 and {v for k, v in upd[0][2].items() if k.startswith("enabled_events[")} == set(ps.HANDLED_EVENTS)


# ----------------------------------------------------------------------------- the sandbox helper (test clocks)
class SandboxApi:
    def __init__(self):
        self.sent = []

    def __call__(self, req, timeout):
        import urllib.parse
        from tests.test_pay_setup_r279 import _Resp
        url = urllib.parse.urlsplit(req.full_url)
        body = dict(urllib.parse.parse_qsl((req.data or b"").decode()))
        self.sent.append((req.get_method(), url.path, body))
        if req.get_method() == "GET" and url.path == "/v1/prices":
            return _Resp(json.dumps({"data": [{"id": "price_pm"}]}).encode())
        if req.get_method() == "GET":
            return _Resp(json.dumps({"id": "clock_1", "frozen_time": 1_800_000_000}).encode())
        return _Resp(json.dumps({"id": "new_" + url.path.strip("/").split("/")[-1]}).encode())

    def writes(self):
        return [s for s in self.sent if s[0] != "GET"]


def test_the_sandbox_helper_is_test_mode_only_and_a_dry_run_changes_nothing(pay, capsys):
    import stripe_sandbox as sb
    api = SandboxApi()
    sb.main(["start", "--stage", "qa", "--user", USER], boto_session=FakeSession(store()), opener=api)
    assert api.writes() == [] and "would POST /v1/test_helpers/test_clocks" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        sb.main(["start", "--stage", "qa", "--user", USER], boto_session=FakeSession(store(key="rk_live_FAKEFAKE")), opener=SandboxApi())


def test_the_sandbox_helper_puts_the_customer_on_a_clock_with_the_user_id_and_can_break_and_fix_the_card(pay):
    import stripe_sandbox as sb
    api, sess = SandboxApi(), FakeSession(store())
    sb.main(["start", "--stage", "qa", "--user", USER, "--sku", "max_monthly", "--apply"], boto_session=sess, opener=api, log=lambda *_: None)
    paths = [w[1] for w in api.writes()]
    assert paths == ["/v1/test_helpers/test_clocks", "/v1/customers", "/v1/subscriptions"]
    cust = api.writes()[1][2]
    assert cust["metadata[user_id]"] == USER and cust["test_clock"] == "new_test_clocks" and cust["payment_method"] == "pm_card_visa"
    assert api.writes()[2][2]["metadata[user_id]"] == USER and api.writes()[2][2]["items[0][price]"] == "price_pm"
    api.sent.clear()
    sb.main(["breakcard", "--stage", "qa", "--clock", "clock_1", "--customer", "cus_1", "--apply"], boto_session=sess, opener=api, log=lambda *_: None)
    assert api.writes()[0][1] == "/v1/payment_methods/pm_card_chargeCustomerFail/attach" and api.writes()[1][2]["invoice_settings[default_payment_method]"] == "new_attach"   # R450: the id Stripe returned for the attached card, not the token name
    api.sent.clear()
    sb.main(["advance", "--stage", "qa", "--clock", "clock_1", "--days", "31", "--apply"], boto_session=sess, opener=api, log=lambda *_: None)
    assert api.writes()[0][1] == "/v1/test_helpers/test_clocks/clock_1/advance" and api.writes()[0][2]["frozen_time"] == str(1_800_000_000 + 31 * 86400)


def test_the_sandbox_helper_cleans_a_clock_with_a_delete_call(pay, capsys):
    import stripe_sandbox as sb
    api, sess = SandboxApi(), FakeSession(store())
    sb.main(["clean", "--stage", "qa", "--clock", "clock_1"], boto_session=sess, opener=api)
    assert api.writes() == [] and "would DELETE /v1/test_helpers/test_clocks/clock_1" in capsys.readouterr().out
    sb.main(["clean", "--stage", "qa", "--clock", "clock_1", "--apply"], boto_session=sess, opener=api, log=lambda *_: None)   # R450: was an AttributeError
    assert [(w[0], w[1]) for w in api.writes()] == [("DELETE", "/v1/test_helpers/test_clocks/clock_1")]


# ----------------------------------------------------------------------------- pay_admin cancel
class Args:
    def __init__(self, **kw):
        self.stage, self.user, self.apply, self.refund, self.at_period_end, self.strike = "qa", USER, False, False, False, False
        self.__dict__.update(kw)


def test_pay_admin_cancel_is_a_dry_run_unless_apply_and_goes_through_the_fake_stripe(pay, capsys):
    from tests.test_pay_stripe_fixtures_r444 import a_paying_account
    fake = FakeStripe()
    a_paying_account(fake)
    res = pay_admin.cancel_cmd(Args(refund=True), client=fake, boto_session=object())
    assert res["applied"] is False and fake.refunds == {} and "dry run" in capsys.readouterr().out
    res = pay_admin.cancel_cmd(Args(refund=True, apply=True), client=fake, boto_session=object())
    assert res["applied"] is True and fake.cancelled and len(fake.refunds) == 1
    with pytest.raises(SystemExit):
        pay_admin.cancel_cmd(Args(user="nobody", apply=True), client=fake, boto_session=object())
