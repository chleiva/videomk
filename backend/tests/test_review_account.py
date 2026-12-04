"""R299: backend/scripts/review_account.py. The parts that need no AWS account and no model: password and its file, the wanted state, the flags check, the balance rule
(SET, never add), the plan record, the worst-case figures, the stage-not-deployed sentence, and the hosted-page sign-in against a local imitation of the hosted page."""
import json
import os
import re
import stat
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts")))
import review_account as ra  # noqa: E402

from common import entitlements, plans  # noqa: E402


# ----------------------------------------------------------------------------- password
def test_generated_password_rules():
    seen = set()
    for _ in range(200):
        p = ra.generate_password()
        seen.add(p)
        assert len(p) >= 20
        assert not set(p) & set("lIO01o"), "no ambiguous characters"
        assert set(p) <= set(ra.LOWER + ra.UPPER + ra.DIGITS + ra.SYMBOLS)
        assert sum(c in ra.SYMBOLS for c in p) >= 2 and p[0] not in ra.SYMBOLS and p[-1] not in ra.SYMBOLS
        assert any(c in ra.LOWER for c in p) and any(c in ra.UPPER for c in p) and any(c in ra.DIGITS for c in p)   # the pool needs a lowercase letter and a digit
    assert len(seen) == 200
    with pytest.raises(ValueError):
        ra.generate_password(12)


def test_password_file_is_stable_mode_600_and_never_printed(tmp_path, capsys):
    path = str(tmp_path / "accounts")
    p1, fresh1 = ra.password_for(path, "qa", "google", "review-google@videomk.com")
    assert fresh1 and stat.S_IMODE(os.stat(path).st_mode) == 0o600
    p2, fresh2 = ra.password_for(path, "qa", "google", "review-google@videomk.com")
    assert p2 == p1 and not fresh2, "stable across runs"
    other, _ = ra.password_for(path, "qa", "apple", "review-apple@videomk.com")
    prod, _ = ra.password_for(path, "prod", "google", "review-google@videomk.com")
    assert len({p1, other, prod}) == 3
    data = json.load(open(path))
    assert data["qa"]["google"]["password"] == p1 and data["qa"]["apple"]["password"] == other and data["prod"]["google"]["password"] == prod, "existing entries are kept"
    os.chmod(path, 0o644)   # somebody loosened it: the next read puts it back
    ra.password_for(path, "qa", "google", "review-google@videomk.com")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert capsys.readouterr().out == "" and capsys.readouterr().err == ""
    new, fresh = ra.password_for(path, "qa", "google", "review-google@videomk.com", new=True)
    assert fresh and new != p1 and json.load(open(path))["qa"]["apple"]["password"] == other
    assert ra.has_entry(path, "qa", "google") and not ra.has_entry(path, "qa", "nobody")
    assert ra.forget_password(path, "qa", "google") and not ra.has_entry(path, "qa", "google") and ra.has_entry(path, "qa", "apple")
    assert [f for f in os.listdir(tmp_path) if f.startswith(".review-accounts-")] == [], "no temporary file is left"


def test_the_script_never_prints_the_password():
    src = open(ra.__file__).read()
    for n, line in enumerate(src.splitlines(), 1):
        if "print(" in line or "Stop(" in line:
            assert not re.search(r"\bpw\b|\{password\}|\[.password.\]|id_token|access_token", line), (n, line)


# ----------------------------------------------------------------------------- wanted state and flags
def test_wanted_state_is_a_normal_paid_customer():
    w = ra.wanted_state("qa", "google")
    # 4a2f6698 (1 Dec 2026, owner: "a Google test user may do whatever it wants"): the reviewer account holds 100 credits (it was 20). Still a normal paid customer: no unlimited flag.
    assert w["email"] == "review-google@videomk.com" and w["plan"] == "max" and w["balance"] == 100 == ra.BALANCE and w["unlimited"] is False and w["mfa"] == "none"
    assert ra.wanted_state("prod", "apple")["email"] == "review-apple@videomk.com"
    with pytest.raises(SystemExit):
        ra.wanted_state("qa", "huawei")


def _ent(**kw):
    base = {"plan": "pro", "record_plan": "pro", "state": "active", "source": "admin", "renews": False, "unlimited": False}
    return {**base, **kw}


def test_flags_check_clean_account_passes():
    assert ra.flags_problems(None, _ent(), False, [], {"email": "x", "sub": "s"}, 20) == []
    assert ra.flags_problems({"user_id": "u"}, _ent(), False, [], {}, 20) == []
    assert ra.plan_problems(_ent(), "pro") == []


@pytest.mark.parametrize("row,ent,wu,groups,attrs,bal,needle", [
    ({"user_id": "u", "unlimited": True}, _ent(), False, [], {}, 20, "unlimited is set"),
    ({"user_id": "u", "watermark_custom": True}, _ent(), False, [], {}, 20, "watermark_custom"),
    ({"user_id": "u", "something": 1}, _ent(), False, [], {}, 20, "unexpected key"),
    (None, _ent(unlimited=True), False, [], {}, 20, "entitlement"),
    (None, _ent(), True, [], {}, 20, "is_unlimited"),
    (None, _ent(), False, [], {}, 999, "unlimited display"),
    (None, _ent(), False, ["staff"], {}, 20, "groups"),
    (None, _ent(), False, [], {"custom:role": "owner"}, 20, "custom attributes"),
])
def test_flags_check_catches_each_flag(row, ent, wu, groups, attrs, bal, needle):
    out = ra.flags_problems(row, ent, wu, groups, attrs, bal)
    assert out and any(needle in x for x in out), out


def test_plan_check_catches_wrong_plan_state_and_store_renewal():
    assert ra.plan_problems(_ent(plan="free", record_plan=None), "pro")
    assert ra.plan_problems(_ent(state="expired"), "pro")
    assert ra.plan_problems(_ent(source="google"), "pro")
    assert ra.plan_problems(_ent(renews=True), "pro")


def test_worst_case_figures_and_text():
    w = ra.worst_case(plans.PLANS, "pro", 20, held=False)
    assert w["usd_now"] == 6.0 and w["usd_at_cap"] == 9.0 and w["cap"] == 30 and w["credits_per_month"] == 30 and w["no_4k"] and w["resolutions"] == ["720p", "1080p"] and w["max_seconds"] == 300
    text = "\n".join(ra.worst_case_text(w))
    assert "no 4K" in text and "USD 9.00" in text and "5 min" in text and "NOT held" in text
    m = ra.worst_case(plans.PLANS, "max", 20, held=False)
    # Plan prices of 1 Dec 2026 (78b3ef9d, R358): Max is 200 credits a month with a cap of 400 (it was 120 and 240), so 50 a week; Pro above is unchanged (30, cap 30).
    assert m["credits_per_week"] == 50 and m["usd_per_week"] == 15.0 and m["credits_per_month"] == 200 and m["usd_per_month"] == 60.0 and m["cap"] == 400 and m["usd_at_cap"] == 120.0 and not m["no_4k"]
    now = ra.worst_case(plans.PLANS, "max", ra.BALANCE, held=True)   # what the account really holds (100 credits, 4a2f6698), releases held: the most it can cost
    assert now["usd_now"] == 30.0 and "USD 30.00 in all" in "\n".join(ra.worst_case_text(now))
    held = "\n".join(ra.worst_case_text(ra.worst_case(plans.PLANS, "max", 20, held=True)))
    assert "USD 6.00 in all" in held and "cannot grow" in held and "4K allowed" in held and "12 min" in held


def test_max_rights_check():
    limits = plans.rights("max")
    assert ra.rights_problems(limits, "max") == []
    tops = [{"id": "720p", "available": True, "requires_plan": None}, {"id": "2160p", "available": True, "requires_plan": None}]
    assert ra.rights_problems(limits, "max", tops) == []
    pro = plans.rights("pro")
    bad = ra.rights_problems(pro, "max")
    assert any("4K" in x for x in bad) and any("12 minutes" in x or "up to 12" in x for x in bad) and any("custom watermark" in x for x in bad) and any("premium_looks" in x for x in bad) and any("priority_queue" in x for x in bad)
    assert any("4K" in x for x in ra.rights_problems(limits, "max", [{"id": "2160p", "available": False, "requires_plan": "max"}]))
    assert ra.rights_problems({**limits, "watermark_forced": True}, "max")


# ----------------------------------------------------------------------------- wallet and plan (moto)
@pytest.fixture
def tables(monkeypatch):
    monkeypatch.setenv("LEDGER_ON", "0")
    monkeypatch.setenv("ENTITLEMENTS_TABLE", "Ent")
    plans.set_config({})
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="us-west-2")
        wallet = ddb.create_table(TableName="Wallet", KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
                                  AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        ddb.create_table(TableName="Ent", KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        entitlements.set_resource(ddb)
        yield wallet
    entitlements.set_resource(None)
    plans.set_config(None)


NOW = 1_800_000_000


VALID = NOW + 86400 * 60


def _bucket(wallet, kind, remaining, expires, name, plan="pro"):
    wallet.put_item(Item={"user_id": "u1", "sk": f"B#{expires:010d}#{kind}#{name}", "kind": kind, "remaining": remaining, "granted": remaining, "expires_at": expires, "created_at": NOW, **({"plan": plan} if kind == "plan" else {})})


def _total(wallet):
    return sum(int(b["remaining"]) for b in ra.live_buckets(wallet, "u1", NOW))


def test_set_balance_sets_never_adds(tables):
    w = tables
    _bucket(w, "plan", 7, VALID, "a")
    d = ra.set_balance(w, "u1", 20, plan_id="pro", valid_until=VALID, now=NOW)
    assert d["added"] == 13 and _total(w) == 20
    again = ra.set_balance(w, "u1", 20, plan_id="pro", valid_until=VALID, now=NOW)   # a second run changes nothing
    assert again["added"] == 0 and again["reduced"] == 0 and again["emptied"] == 0 and _total(w) == 20
    topped = [b for b in ra.live_buckets(w, "u1", NOW) if b["sk"].endswith(f"review-{NOW}")]
    assert len(topped) == 1 and topped[0]["kind"] == "plan" and topped[0]["plan"] == "pro", "the shortfall is a plan bucket, so the plan's cap counts it"


def test_set_balance_reduces_and_empties_other_kinds(tables):
    w = tables
    _bucket(w, "plan", 25, VALID, "a")
    _bucket(w, "plan", 9, VALID + 86400 * 30, "b")
    _bucket(w, "paid", 100, 9_999_999_999, "main")
    _bucket(w, "signup", 2, NOW + 86400 * 10, "s")
    d = ra.set_balance(w, "u1", 20, plan_id="pro", valid_until=VALID, now=NOW)
    assert _total(w) == 20 and d["emptied"] == 102 and d["reduced"] == 14
    assert {b["kind"] for b in ra.live_buckets(w, "u1", NOW)} == {"plan"}
    ra.set_balance(w, "u1", 20, plan_id="pro", valid_until=VALID, now=NOW)
    assert _total(w) == 20


def test_set_balance_replaces_another_plans_and_short_lived_credit(tables):
    w = tables
    _bucket(w, "plan", 5, NOW + 86400 * 30, "short", plan="max")    # ends before the plan record does: would drop the balance by itself
    _bucket(w, "plan", 13, VALID, "old-pro", plan="pro")           # the account was Pro before
    d = ra.set_balance(w, "u1", 20, plan_id="max", valid_until=VALID, now=NOW)
    assert d["emptied"] == 18 and d["added"] == 20 and _total(w) == 20
    assert all(b["plan"] == "max" and int(b["expires_at"]) >= VALID for b in ra.live_buckets(w, "u1", NOW))


def test_set_balance_from_nothing_and_topup_after_use(tables):
    w = tables
    assert ra.set_balance(w, "u1", 20, plan_id="max", valid_until=VALID, now=NOW)["added"] == 20
    only = ra.live_buckets(w, "u1", NOW)[0]
    w.update_item(Key={"user_id": "u1", "sk": only["sk"]}, UpdateExpression="SET remaining = :r", ExpressionAttributeValues={":r": 19})   # a sample video took 1 credit
    assert ra.set_balance(w, "u1", 20, plan_id="max", valid_until=VALID, now=NOW + 5)["added"] == 1
    assert sum(int(b["remaining"]) for b in ra.live_buckets(w, "u1", NOW + 5)) == 20


def test_mark_welcome_done_only_changes_a_pending_wallet(tables):
    w = tables
    ra.mark_welcome_done(w, "u1")   # no row: nothing happens, nothing is created
    assert "Item" not in w.get_item(Key={"user_id": "u1", "sk": "META"})
    w.put_item(Item={"user_id": "u1", "sk": "META", "welcome_state": "pending"})
    ra.mark_welcome_done(w, "u1")
    ra.mark_welcome_done(w, "u1")
    assert w.get_item(Key={"user_id": "u1", "sk": "META"})["Item"]["welcome_state"] == "granted"


def test_ensure_plan_sets_max_without_store_renewal_and_keeps_it(tables):
    assert ra.PLAN == "max"
    assert ra.ensure_plan("u1", now=NOW) == "set"
    rec = entitlements.get("u1")
    assert rec["plan"] == "max" and rec["state"] == "active" and rec["source"] == "admin" and not rec["renews"] and int(rec["period_end"]) == NOW + ra.PLAN_DAYS * 86400
    assert ra.ensure_plan("u1", now=NOW + 86400) == "kept", "a second run does not start a new subscription (a new anchor)"
    assert int(entitlements.get("u1")["anchor"]) == NOW
    assert ra.ensure_plan("u1", now=NOW + (ra.PLAN_DAYS - 3) * 86400) == "set", "renewed when fewer than the margin days are left"
    entitlements.set_plan("u1", "pro", until=NOW + 90 * 86400 + 10, source="admin", now=NOW)
    assert ra.ensure_plan("u1", now=NOW + 10) == "set" and entitlements.get("u1")["plan"] == "max", "a wrong plan is put back"


# ----------------------------------------------------------------------------- no release is due for the life of the record
def _wallet_rows(w):
    from boto3.dynamodb.conditions import Key
    return w.query(KeyConditionExpression=Key("user_id").eq("u1"), ConsistentRead=True)["Items"]


@pytest.mark.parametrize("weekly", [True, False])
def test_held_releases_stay_stopped_for_the_whole_record_and_a_control_grants(tables, monkeypatch, weekly):
    from common import wallet

    monkeypatch.setenv("WALLET_TABLE", "Wallet")
    monkeypatch.setenv("PLANS_ENABLED", "1")
    plans.set_config({"plan_weekly_release": weekly})
    w = tables
    ra.ensure_plan("u1", now=NOW)
    ent = entitlements.effective("u1", now=NOW, unlimited=False)
    # CONTROL: without the markers the grant function does release credits (so the test below proves something)
    assert wallet.ensure_plan_grants("u1", ent, now=NOW + 8 * 86400) > 0
    for r in _wallet_rows(w):
        w.delete_item(Key={"user_id": "u1", "sk": r["sk"]})
    assert len(ra.pending_releases(w, "u1", ent, "max")) == len(ra.release_refs(ent, "max")) == 3   # 90 days: cycles 0, 1, 2
    assert ra.hold_releases(w, "u1", ent, "max", now=NOW) == 3
    assert ra.hold_releases(w, "u1", ent, "max", now=NOW) == 0, "idempotent"
    assert ra.pending_releases(w, "u1", ent, "max") == []
    for day in (0, 1, 7, 8, 15, 22, 29, 31, 45, 61, 75, 89):
        now = NOW + day * 86400 + 60
        e = entitlements.effective("u1", now=now, unlimited=False)
        assert e["plan"] == "max" and e["grants_credits"], "the plan is active: the grant function does run"
        assert wallet.ensure_plan_grants("u1", e, now=now) == 0, day
    assert [r["sk"] for r in _wallet_rows(w) if r["sk"].startswith("B#")] == [], "no credit bucket was created by any release"
    ra.set_balance(w, "u1", 20, plan_id="max", valid_until=int(ent["period_end"]), now=NOW)
    for day in (3, 10, 40, 80):
        e = entitlements.effective("u1", now=NOW + day * 86400, unlimited=False)
        wallet.ensure_plan_grants("u1", e, now=NOW + day * 86400)
        assert sum(int(b["remaining"]) for b in ra.live_buckets(w, "u1", NOW + day * 86400)) == 20, "the balance never climbs"


def test_release_refs_need_an_end_date(tables):
    with pytest.raises(SystemExit):
        ra.release_refs({"anchor": NOW, "period_end": None}, "max")


# ----------------------------------------------------------------------------- stage not deployed
def test_stage_not_deployed_stops_with_a_sentence(monkeypatch, capsys):
    from botocore.exceptions import ClientError

    class Cf:
        def describe_stacks(self, StackName):
            raise ClientError({"Error": {"Code": "ValidationError", "Message": f"Stack with id {StackName} does not exist"}}, "DescribeStacks")

    class Sess:
        def __init__(self, **k):
            pass

        def client(self, name):
            return Cf()

    monkeypatch.setattr(boto3, "Session", Sess)
    monkeypatch.setattr(boto3, "setup_default_session", lambda **k: None)
    with pytest.raises(SystemExit) as e:
        ra.Stage("prod")
    assert "The stage prod is not deployed" in str(e.value) and "videomk-prod" in str(e.value) and "Nothing was created" in str(e.value)
    with pytest.raises(SystemExit) as e:
        ra.Stage("nowhere")
    assert "unknown stage" in str(e.value)


# ----------------------------------------------------------------------------- the hosted-page sign-in, against a local imitation
class FakeHosted(BaseHTTPRequestHandler):
    PASSWORD = "Right-Pass-123"
    EMAIL = "review-google@videomk.com"
    codes: dict = {}
    seen_challenge: dict = {}

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == "/oauth2/authorize":
            self._send(302, headers={"Location": "/login?" + u.query, "Set-Cookie": "XSRF-TOKEN=abc; Path=/"})
        elif u.path == "/login":
            page = (f'<html><form method="post" action="/login?{u.query.replace("&", "&amp;")}" id="primary-form"><input type="hidden" name="csrf" value="tok123"/>'
                    '<input name="username"/><input name="password" type="password"/><input type="hidden" name="cognitoAsfData" value=""/></form></html>')
            self._send(200, page.encode())
        else:
            self._send(404)

    def do_POST(self):
        u = urlsplit(self.path)
        n = int(self.headers.get("Content-Length", "0"))
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/login":
            if form.get("csrf") != "tok123" or form.get("username") != self.EMAIL or form.get("password") != self.PASSWORD:
                self._send(200, b"<html>Incorrect username or password.</html>")
                return
            code = "code-" + q["state"]
            FakeHosted.codes[code] = q["code_challenge"]
            self._send(302, headers={"Location": f"{q['redirect_uri']}?code={code}&state={q['state']}"})
        elif u.path == "/oauth2/token":
            import base64
            import hashlib

            ok = form.get("grant_type") == "authorization_code" and form.get("code") in FakeHosted.codes and base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode() == FakeHosted.codes[form["code"]]
            if not ok:
                self._send(400, b"{}")
                return
            seg = base64.urlsafe_b64encode(json.dumps({"sub": "sub-123", "email": self.EMAIL}).encode()).rstrip(b"=").decode()
            self._send(200, json.dumps({"id_token": f"h.{seg}.s", "access_token": "a", "expires_in": 3600}).encode(), {"Content-Type": "application/json"})
        else:
            self._send(404)


@pytest.fixture
def hosted():
    srv = HTTPServer(("127.0.0.1", 0), FakeHosted)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_hosted_sign_in_follows_the_apps_flow(hosted):
    t = ra.hosted_sign_in(hosted, "client123", FakeHosted.EMAIL, FakeHosted.PASSWORD)
    assert t["sub"] == "sub-123" and t["email"] == FakeHosted.EMAIL and t["id_token"] and t["access_token"]


def test_hosted_sign_in_refuses_a_wrong_password(hosted):
    with pytest.raises(ra.SignInFailed):
        ra.hosted_sign_in(hosted, "client123", FakeHosted.EMAIL, "wrong")


def test_parse_login_form():
    action, hidden = ra.parse_login_form('<form method="post" action="/login?a=1&amp;b=2"><input type="hidden" name="csrf" value="x"/><input name="username"/></form>')
    assert action == "/login?a=1&b=2" and hidden == {"csrf": "x"}
    with pytest.raises(SystemExit):
        ra.parse_login_form("<html>no form</html>")
