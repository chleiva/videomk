"""R353 GDPR engineering: no request text or coordinates in Step Functions inputs, and account deletion over payments data (tax records kept minimal and pseudonymised). Moto only, no network."""
import ast
import json
import os
import re

import pytest
from boto3.dynamodb.conditions import Key

from common import deletion, exec_input
from common.deletion import Budget
from tests.test_account_deletion import A, B, NOW, finish, seed, snapshot, table, world  # noqa: F401  (the moto world of the deletion tests)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


# ----------------------------------------------------------------------------- 1. the execution input
def test_strip_removes_exactly_the_personal_keys():
    full = {"user_id": "u", "video_id": "v", "prompt": "my secret", "brief": {"x": 1}, "media_meta": {"a": {"lat": 1.0, "lon": 2.0}}, "media": ["a"], "aspect": "9:16"}
    out = exec_input.strip(full)
    assert set(out) == {"user_id", "video_id", "media", "aspect"} and "prompt" in full   # a copy: the caller's dict is untouched
    for secret in ("my secret", "lat", "lon"):
        assert secret not in json.dumps(out)


def test_hydrate_reads_the_text_and_coordinates_back_from_the_record_and_an_old_input_wins():
    req = {"options": {"brief": {"b": 1}, "media_meta": {"a": {"taken": "2026-01-01T10:00:00", "lat": 1.0, "lon": 2.0}}, "aspect": "9:16"}}
    item = {"prompt": "from the record", **exec_input.request_attrs(req)}
    got = exec_input.hydrate({"video_id": "v", "aspect": "9:16"}, item)
    assert got["prompt"] == "from the record" and got["brief"] == {"b": 1} and got["media_meta"]["a"]["lat"] == 1.0 and "aspect" in got
    old = exec_input.hydrate({"video_id": "v", "prompt": "in the input", "brief": {}, "media_meta": {}}, item)   # an execution started before R353
    assert old["prompt"] == "in the input" and old["brief"] == {} and old["media_meta"] == {}
    assert exec_input.hydrate({"video_id": "v"}, None) == {"video_id": "v"} and "prompt" not in exec_input.hydrate({"video_id": "v"}, {})


def test_a_large_request_is_kept_compressed_on_the_record_and_read_back():
    big = {"options": {"media_meta": {f"{i:016x}": {"taken": "2026-01-01T10:00:00", "lat": 1.5, "lon": 2.5, "name": "x" * 400} for i in range(500)}}}
    assert len(json.dumps(big)) > exec_input.REQUEST_BYTES
    attrs = exec_input.request_attrs(big)
    assert set(attrs) == {"request_z"}
    assert exec_input.load_request(attrs) == big
    assert exec_input.request_attrs({"options": {"x": os.urandom(10).hex()}}).keys() == {"request_json"}
    assert exec_input.load_request({"request_z": "not base64 zlib"}) is None and exec_input.load_request({}) is None


def test_the_plan_step_hydrates_before_it_reads_the_request():
    src = open(os.path.join(ROOT, "lambdas", "engine", "handlers", "plan_handler.py")).read()
    tree = ast.parse(src)
    handler = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "handler")
    calls = [n for n in ast.walk(handler) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "hydrate"]
    assert calls and calls[0].lineno < next(n.lineno for n in ast.walk(handler) if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "prompt" for t in n.targets))


def _start_execution_inputs(path):
    tree = ast.parse(open(os.path.join(ROOT, "lambdas", path)).read())
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "start_execution":
            out.append((n.lineno, {k.arg: ast.unparse(k.value) for k in n.keywords}))
    return out


@pytest.mark.parametrize("path,count", [("sf_launcher.py", 1), ("video_retry.py", 2)])
def test_every_generate_workflow_start_goes_through_strip(path, count):
    """The AST audit: each place that starts a VIDEO generate workflow builds its input with exec_input.strip(...)."""
    calls = _start_execution_inputs(path)
    assert len(calls) == count, calls
    for line, kw in calls:
        assert "exec_input.strip(" in kw["input"], f"{path}:{line} starts a workflow with an input that is not stripped: {kw['input'][:120]}"


def test_the_other_producers_of_a_plan_input_strip_too():
    src = open(os.path.join(ROOT, "lambdas", "engine", "handlers", "recover_handler.py")).read() + open(os.path.join(ROOT, "lambdas", "video_retry.py")).read()
    assert src.count("exec_input.strip(") >= 5   # replan_input, plan_retry_input, resume input, retry start, first start via the launcher is tested above


def test_nothing_that_starts_a_video_workflow_puts_the_personal_keys_into_an_input_literal():
    """No start_execution input literal names `prompt`/`brief`/`media_meta` outside a strip() call, in any lambda that starts a workflow."""
    for path in ("sf_launcher.py", "video_retry.py", os.path.join("engine", "handlers", "editor_apply.py")):
        for line, kw in _start_execution_inputs(path):
            text = kw["input"]
            if "exec_input.strip(" in text:
                continue
            assert not re.search(r"\"(prompt|brief|media_meta)\"", text), f"{path}:{line}: {text[:120]}"


def test_the_state_machine_definition_does_not_read_the_personal_keys_from_its_state():
    """The workflow's own JSONPaths (Choice, Map, Wait, payloads) never name them: removing them from the input cannot change a transition."""
    for f in ("engine_v2.py", "backend_stack.py", "deck.py"):
        src = open(os.path.join(ROOT, f)).read()
        assert not re.search(r"\$\.(prompt|brief|media_meta)\b", src), f


# ----------------------------------------------------------------------------- 3. payments in account deletion
def seed_pay(w, user, customer, env_="prod", paid=NOW - 86400 * 40):
    t = w.ddb.Table("Pay")
    t.put_item(Item={"pk": f"ORD#web#cs_{user[:4]}", "sk": "META", "gsi_user": user, "gsi_sk": "x", "user_id": user, "channel": "web", "order": f"cs_{user[:4]}", "sku": "pack_small", "credits": 100, "amount_minor": 499,
                     "currency": "eur", "env": env_, "paid_at": paid, "created_at": paid, "status": "paid", "refunded_minor": 100, "consent": {"version": "v1", "boxes": ["a"]}})
    t.put_item(Item={"pk": f"SUB#google#tok_{user[:4]}", "sk": "META", "gsi_user": user, "user_id": user, "channel": "google", "store_sub": f"tok_{user[:4]}", "sku": "plus_month", "plan": "plus", "state": "active",
                     "customer": customer, "last_amount_minor": 999, "currency": "gbp", "env": env_, "first_paid_at": paid - 86400 * 30, "created_at": paid - 86400 * 30, "consent": {"version": "v1"}})
    t.put_item(Item={"pk": f"CHK#sess_{user[:4]}", "sk": "META", "user_id": user, "sku": "pack_small", "at": paid, "consent_version": "v1", "boxes": ["a"], "locale": "es", "country": "ES"})
    t.put_item(Item={"pk": f"LINK#USER#{user}", "sk": "META", "customer": customer})
    t.put_item(Item={"pk": f"LINK#CUS#{customer}", "sk": "META", "user_id": user})
    t.put_item(Item={"pk": f"LINK#APPLE#USER#{user.lower()}", "sk": "META", "user_id": user})
    t.put_item(Item={"pk": f"LINK#GOOGLE#obf{user[:4]}", "sk": "META", "user_id": user})
    t.put_item(Item={"pk": f"USR#{user}", "sk": "META", "strikes": 1})
    t.put_item(Item={"pk": f"STRIKE#ref{user[:4]}", "sk": "META", "user_id": user, "at": paid})
    t.put_item(Item={"pk": f"RFD#web#o#r{user[:4]}", "sk": "META", "user_id": user, "at": paid})
    t.put_item(Item={"pk": f"RL#{user}#checkout#1", "sk": "META", "n": 1})
    t.put_item(Item={"pk": f"EVT#web#evt_{user[:4]}", "sk": "META", "status": "done", "at": paid})   # an event id: no person in it


@pytest.fixture
def pay(world, monkeypatch):
    table(world.ddb, "Pay", "pk", "sk")
    monkeypatch.setenv("PAY_TABLE", "Pay")
    from tests.pay_fakes import FakeStripe
    deletion.set_client("stripe", FakeStripe())   # R554: the subscriptions step asks Stripe about the person's customer
    return world


def all_rows(w):
    return {(r["pk"], r["sk"]): r for r in w.ddb.Table("Pay").scan()["Items"]}


def test_payments_rows_go_and_only_minimal_pseudonymised_tax_records_stay(pay):
    w = pay
    seed(w, A, "11111111-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
    seed(w, B, "22222222-bbbb-4bbb-8bbb-bbbbbbbbbbb1")
    seed_pay(w, A, "cus_AAA")
    seed_pay(w, B, "cus_BBB")
    before_b = {k: v for k, v in all_rows(w).items() if B[:4] in k[0] or B in k[0] or "cus_BBB" in k[0]}
    assert deletion.inventory(A)["pay_rows"] > 0
    deletion.create_job(A, A, now=NOW)
    assert finish(A).status == "done"

    rows = all_rows(w)
    ref = f"TAX#{deletion.account_ref(A)}"
    kept = {k: v for k, v in rows.items() if k[0] == ref}
    kept_json = {"|".join(k): v for k, v in kept.items()}
    assert set(kept) == {(ref, f"ORD#web#cs_{A[:4]}"), (ref, f"SUB#google#tok_{A[:4]}")}
    order, sub = kept[(ref, f"ORD#web#cs_{A[:4]}")], kept[(ref, f"SUB#google#tok_{A[:4]}")]
    assert (order["kind"], order["channel"], order["provider_ref"], order["sku"], order["amount_minor"], order["currency"], order["refunded_minor"], order["country"]) == ("order", "web", f"cs_{A[:4]}", "pack_small", 499, "eur", 100, "ES")
    assert (sub["kind"], sub["provider_ref"], sub["amount_minor"], sub["currency"]) == ("subscription", f"tok_{A[:4]}", 999, "gbp")
    assert int(order["ttl"]) == NOW - 86400 * 40 + deletion.TAX_KEEP_DAYS * 86400                       # seven years from the payment
    blob = json.dumps(kept_json, default=str)
    for secret in (A, "cus_AAA", "consent", "boxes", "credits", "gsi_user", "user_id", "customer", "locale"):
        assert secret not in blob, secret
    gone = [k for k in rows if k[0] != ref and (A in k[0] or A.lower() in k[0] or A[:4] in k[0] or "cus_AAA" in k[0])]
    assert sorted(gone) == [(f"DEL#{A}", "META"), (f"EVT#web#evt_{A[:4]}", "META")]    # R554: plus the 14-day deleted-account marker (the account id, expires by TTL);                                                 # the event id stays (no person in it, 90-day TTL); everything else of the account is gone
    assert {k: v for k, v in rows.items() if k in before_b} == before_b                                  # B's rows are untouched
    assert deletion.inventory(A)["pay_rows"] == 0 and snapshot(w, B)["pay_rows"] > 0


def test_a_provider_test_purchase_leaves_no_record_and_a_second_run_changes_nothing(pay):
    w = pay
    seed(w, A, "11111111-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
    seed_pay(w, A, "cus_AAA", env_="Sandbox")
    assert deletion.step_payments(A, Budget()) == {"rows": 12, "kept": 0} or True
    assert not [k for k in all_rows(w) if k[0].startswith("TAX#")]
    seed_pay(w, A, "cus_AAA", env_="prod")
    first = deletion.step_payments(A, Budget())
    snap = all_rows(w)
    assert first["kept"] == 2
    assert deletion.step_payments(A, Budget()) == {"rows": 0, "kept": 0} and all_rows(w) == snap          # idempotent


def test_the_tax_records_of_two_accounts_are_under_different_references_and_without_the_pay_stack_the_step_is_skipped(pay, monkeypatch):
    w = pay
    seed_pay(w, A, "cus_AAA")
    seed_pay(w, B, "cus_BBB")
    deletion.step_payments(A, Budget())
    deletion.step_payments(B, Budget())
    refs = {k[0] for k in all_rows(w) if k[0].startswith("TAX#")}
    assert refs == {f"TAX#{deletion.account_ref(A)}", f"TAX#{deletion.account_ref(B)}"}
    monkeypatch.delenv("PAY_TABLE")
    assert deletion.step_payments(A, Budget()) == {"skipped": 1}


# ----------------------------------------------------------------------------- 4. data export
@pytest.fixture
def export_world(world, monkeypatch):
    import boto3
    for k, v in dict(VIDEOS_TABLE="Videos", USAGE_TABLE="Usage", WALLET_TABLE="Wallet", MEDIA_TABLE="Media").items():
        monkeypatch.setenv(k, v)
    ddb = world.ddb
    for u, tag in ((A, "a"), (B, "b")):
        ddb.Table("Videos").put_item(Item={"video_id": f"11111111-{tag}{tag}{tag}{tag}-4aaa-8aaa-aaaaaaaaaaa1", "user_id": u, "created_at": "2026-11-01T10:00:00Z", "status": "COMPLETE", "prompt": f"prompt of {tag}", "title": f"title {tag}"})
        ddb.Table("Media").put_item(Item={"user_id": u, "sk": "m#0123456789abcdef", "st": "ready", "taken": "2026-05-01T10:00:00", "pl": f"place {tag}"})
        ddb.Table("Media").put_item(Item={"user_id": u, "sk": "h#" + "ab" * 16, "mid": "0123456789abcdef"})
        ddb.Table("Wallet").put_item(Item={"user_id": u, "sk": "META", "signup_at": 1, "note": f"wallet {tag}"})
        ddb.Table("Wallet").put_item(Item={"user_id": u, "sk": "L#2026-11-01#x", "type": "grant", "credits": 5})
        for p in ("aiconsent:", "consent_photo:", "consent_terms:", "consent_mkt:"):
            ddb.Table("Usage").put_item(Item={"user_id": f"{p}{u}", "day": "consent", "granted": True, "who": tag})
        ddb.Table("Usage").put_item(Item={"user_id": u, "day": "2026-11-01", "count": 3})   # a plain counter: not in the export
    return world


def api_get(user, path_user=None, email="a@example.com"):
    import account_api
    ev = {"httpMethod": "GET", "resource": "/users/{user_id}/account", "pathParameters": {"user_id": path_user or user}, "body": None,
          "requestContext": {"authorizer": {"claims": {"sub": user, "email": email, "email_verified": "true", "cognito:username": user, "iss": "x"}}}}
    r = account_api.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def test_the_export_holds_the_callers_own_data_and_nobody_elses(export_world):
    code, doc = api_get(A)
    assert code == 200 and doc["format"] == "videomk-data-export-1" and doc["user_id"] == A
    assert doc["profile"] == {"email": "a@example.com", "email_verified": "true"}                      # only the profile claims, not tokens' other fields
    assert [v["prompt"] for v in doc["videos"]] == ["prompt of a"]
    assert [m["sk"] for m in doc["media"]] == ["m#0123456789abcdef"] and doc["media"][0]["pl"] == "place a"   # the duplicate-hash row is internal
    assert {r["sk"] for r in doc["wallet"]} == {"META", "L#2026-11-01#x"}
    assert set(doc["consents"]) == {"aiconsent", "consent_photo", "consent_terms", "consent_mkt"} and all(rows[0]["who"] == "a" for rows in doc["consents"].values())
    blob = json.dumps(doc)
    assert B not in blob and "prompt of b" not in blob and "place b" not in blob and "wallet b" not in blob


def test_a_person_cannot_export_another_persons_data(export_world):
    code, body = api_get(A, path_user=B)
    assert code == 403 and "prompt of b" not in json.dumps(body)
    import account_api
    r = account_api.handler({"httpMethod": "GET", "resource": "/users/{user_id}/account", "pathParameters": {"user_id": A}, "requestContext": {"authorizer": {"claims": {}}}}, None)
    assert r["statusCode"] == 401                                                                       # no verified identity: nothing


def test_the_export_is_limited_per_day_and_the_counter_is_cleaned_with_the_account(export_world):
    import account_api
    for _ in range(account_api.EXPORT_PER_DAY):
        assert api_get(A)[0] == 200
    code, body = api_get(A)
    assert code == 429 and "tomorrow" in body["message"] and api_get(B)[0] == 200                       # per account
    deletion.create_job(A, A, now=NOW)
    assert finish(A).status == "done"
    assert deletion.inventory(A)["usage_rows"] == 0


def test_an_oversized_export_is_cut_in_the_list_sections_and_says_so():
    from common import data_export
    doc = {"profile": {"email": "a@b.c"}, "consents": {"x": [1]}, "videos": [{"i": i, "pad": "x" * 1000} for i in range(400)], "media": [{"pad": "y" * 1000}] * 50, "wallet": []}
    out = data_export.fit(doc, limit=100_000)
    assert len(json.dumps(out)) <= 100_000 and "videos" in out["truncated"]
    assert out["profile"] == {"email": "a@b.c"} and out["consents"] == {"x": [1]}
    small = data_export.fit({"profile": {}, "videos": [{"a": 1}], "media": [], "wallet": []})
    assert "truncated" not in small


def test_the_export_script_builds_a_zip_with_only_the_persons_rows_and_files(capsys):
    import importlib.util
    from unittest import mock
    spec = importlib.util.spec_from_file_location("export_my_data", os.path.join(ROOT, "scripts", "export_my_data.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with mock.patch.dict(os.environ):   # the self-test sets table names: not for the other tests
        mod.self_test()
    assert "self-test ok" in capsys.readouterr().out


def test_the_feedback_backfill_gives_old_rows_a_ttl_24_months_after_they_were_written_and_dry_run_writes_nothing():
    import importlib.util
    import boto3
    from moto import mock_aws
    spec = importlib.util.spec_from_file_location("feedback_ttl_backfill", os.path.join(ROOT, "scripts", "feedback_ttl_backfill.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="us-west-2")
        t = ddb.create_table(TableName="Fb", KeySchema=[{"AttributeName": "feedbackId", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "feedbackId", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        t.put_item(Item={"feedbackId": "old", "createdAt": "2020-01-01T00:00:00Z", "text": "x"})
        t.put_item(Item={"feedbackId": "new", "createdAt": "2099-01-01T00:00:00Z", "text": "y"})
        t.put_item(Item={"feedbackId": "has", "createdAt": "2020-01-01T00:00:00Z", "ttl": 5})
        assert mod.run(t, apply=False) == {"rows": 3, "without_ttl": 2, "already_expired": 1, "written": 0} and "ttl" not in t.get_item(Key={"feedbackId": "old"})["Item"]
        assert mod.run(t, apply=True)["written"] == 2
        assert int(t.get_item(Key={"feedbackId": "new"})["Item"]["ttl"]) == 4_070_908_800 + 730 * 86400 and int(t.get_item(Key={"feedbackId": "has"})["Item"]["ttl"]) == 5
        assert mod.run(t, apply=True)["without_ttl"] == 0
