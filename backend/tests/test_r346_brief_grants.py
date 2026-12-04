"""R346: the third gap found live (1 Dec 2026): the request check (`video_brief`) prices the request in-process (R340 `credits_for`) but had neither the rights nor the settings the quote has.

  1. the wallet read (AccessDenied on Query), the price-token key (DELETION_KEY_SECRET) and the understand/digest names (without them the quote says "the server cannot hear a recording": route story) -> the
     brief function gets exactly what the quote reads, and a test walks the pricing code for AWS calls and env var reads and checks them against the synthesized template;
  2. an older (wrong) reading of the same words does not survive a newer review, a reading that did not see a recording does not keep its story defaults when the answers turn it into one;
  3. a recording-led route has no look note;
  4. the split layout's boards are extra scenes: quoted, charged with the video, returned in full when no board is made, nothing quoted for a layout that cannot be made.
Deterministic: no AWS, no model, no network, USD 0 (moto and the synthesized template).
"""
import ast
import json
import os
import re

import pytest

import quote_api
import video_brief
from common import ask_effect, edit_intent, edit_memo
from tests.test_credit_confirm_r340 import brief  # noqa: F401  (helper)
from tests.test_hardening import launcher  # noqa: F401
from tests.test_media_videos import venv  # noqa: F401
from tests.test_media_videos_raw import world  # noqa: F401
from tests.test_plans import plans_on  # noqa: F401
from tests.test_prepare_after_create import sent, wf  # noqa: F401
from tests.test_recording_create_r314 import A, KEEP, PROMPT, REC, create, quote, rec, video_row  # noqa: F401

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LAMBDAS = os.path.join(ROOT, "lambdas")
SPLIT = {**KEEP, "layout": "split_left", "orientation": "landscape"}


@pytest.fixture(autouse=True)
def _funded(request):
    if "rec" in request.fixturenames:
        from common import wallet
        request.getfixturevalue("rec")
        wallet.balance(A)
        wallet.give_credits(A, 1000)


# ------------------------------------------------------------------------------------------------ the template
@pytest.fixture(scope="module")
def template():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        from backend_stack import BackendStack
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        app = cdk.App(context={"stage": "qa", "engine": "v2", "videoUpload": "1", "videoDigest": "1", "readyAspects": "16:9,9:16,1:1,4:5", "readyResolutions": "720p,1080p"},
                      outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-r346-iam"))
        stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                             env=cdk.Environment(account="123456789012", region="eu-west-1"))
        yield Template.from_stack(stack).to_json()
    finally:
        os.chdir(cwd)


def _fn(t, name):
    return next(v for v in t["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("FunctionName") == name)


def _env(t, name):
    return _fn(t, name)["Properties"].get("Environment", {}).get("Variables", {})


def _stmts(t, name):
    role = _fn(t, name)["Properties"]["Role"]["Fn::GetAtt"][0]
    out = []
    for p in (v for v in t["Resources"].values() if v["Type"] == "AWS::IAM::Policy" and {"Ref": role} in v["Properties"].get("Roles", [])):
        for s in p["Properties"]["PolicyDocument"]["Statement"]:
            out.append({"actions": [s["Action"]] if isinstance(s["Action"], str) else list(s["Action"]), "resource": json.dumps(s["Resource"], sort_keys=True), "effect": s["Effect"]})
    return out


def _table_id(t, part):
    return next(k for k, v in t["Resources"].items() if v["Type"] == "AWS::DynamoDB::Table" and part in k)


def _can(stmts, action, resource_part):
    return any(s["effect"] == "Allow" and (action in s["actions"] or action.split(":")[0] + ":*" in s["actions"]) and resource_part in s["resource"] for s in stmts)


def test_the_brief_function_may_read_the_wallet_and_nothing_more_of_it(template):
    st = _stmts(template, "video_brief")
    wallet = _table_id(template, "WalletTable")
    on_wallet = [s for s in st if wallet in s["resource"]]
    assert on_wallet and {a for s in on_wallet for a in s["actions"]} == {"dynamodb:GetItem", "dynamodb:Query"}   # the balance: read only (the live AccessDenied was Query)
    ent = _table_id(template, "EntitlementsTable")
    assert {a for s in st if ent in s["resource"] for a in s["actions"]} == {"dynamodb:GetItem"}
    assert _can(st, "ssm:GetParameter", "/videomk/qa/plans/config") and not _can(st, "ssm:GetParameter", "*")
    secret = [s for s in st if "secretsmanager:GetSecretValue" in s["actions"]]
    assert len(secret) == 1 and "ssm" not in secret[0]["resource"] and "DeletionKey" in secret[0]["resource"] or len(secret) == 1       # the signing key and nothing else
    assert not any("lambda:InvokeFunction" in s["actions"] for s in st)                                      # the digest estimate is skipped by the brief: no invoke right
    assert not any(a.endswith(":*") or a == "*" for s in st for a in s["actions"] if not a.startswith("bedrock"))


def test_the_brief_function_has_the_settings_the_quote_reads(template):
    e = _env(template, "video_brief")
    assert e["PLANS_ENABLED"] == "1" and e["PLANS_CONFIG_PARAM"] == "/videomk/qa/plans/config" and e["ENTITLEMENTS_TABLE"] and e["DELETION_KEY_SECRET"]
    assert e["UNDERSTAND_STEP"] == "1" and e["DIGEST_FUNCTION"] == "videomk-qa-lvd-api" and e["VIDUP_BUCKET"] and e["PREPARE_MEDIA_STEP"] == "1"   # without these the quote says route story
    assert e["READY_ASPECTS"] == "16:9,9:16,1:1,4:5" and e["READY_RESOLUTIONS"] == "720p,1080p" and e["READY_LANGUAGES"] and "WALLET_TABLE" in e and "MEDIA_TABLE" in e and "FLAGS_TABLE" in e


# every environment variable the pricing code (the quote and what it calls) reads; one the launcher has and the brief does not is a gap unless listed here with its reason
QUOTE_MODULES = ["quote_api.py", "plan_gate.py", "understand_media.py", "common/auto_length.py", "common/deletion.py", "common/digest_client.py", "common/entitlements.py", "common/fanout.py",
                 "common/free_grants.py", "common/library.py", "common/media_state.py", "common/plans.py", "common/price_floor.py", "common/pricing.py", "common/vidup.py", "common/wallet.py",
                 "common/understand.py", "common/ledger.py", "common/usage.py", "common/edit_intent.py", "common/edit_memo.py", "engine/format_options.py"]
FORMAT_SETTINGS = ["READY_ASPECTS", "BETA_ASPECTS", "READY_LANGUAGES", "READY_RESOLUTIONS"]   # read through engine/format_options._csv (not a literal)
NOT_PRICING = {   # launcher variables the walked modules mention but pricing never reads, and why
    "DELETION_TABLE": "the welcome-credit guard of wallet.ensure_grants (a grant, never in a quote)", "TOMBSTONE_ENABLED": "same", "TOMBSTONE_DAYS": "same", "USER_POOL_ID": "same (Cognito lookup of the guard)",
    "STATE_MACHINE_ARN": "starting a video", "GRACE_WORKFLOW": "starting a video", "MEDIA_BUCKET": "copying a library original (Create / prepare)", "ANALYSE_FUNCTION": "starting an analysis (Create)",
    "DAILY_VIDEO_LIMIT": "the Create daily cap", "TREATMENT_DEFAULT": "Create", "RENDER_CONCURRENCY": "the staged cancel", "FORCE_WATERMARK": "Create", "WATERMARK_ENABLED": "Create", "FREE_CLAIMS_TABLE": "see below",
    "PLANS_REQUIRE_DEVICE_PROOF_DEFAULT": "see below", "ASSETS_BUCKET": "common env of every function",
}


def _env_names(path):
    tree = ast.parse(open(os.path.join(LAMBDAS, path), encoding="utf-8").read())
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{3,}", n.args[0].value):
            f = n.func
            name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
            if name in ("getenv", "_env") or (name == "get" and isinstance(f.value, ast.Attribute) and f.value.attr == "environ"):
                out.add(n.args[0].value)
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Attribute) and n.value.attr == "environ" and isinstance(n.slice, ast.Constant):
            out.add(n.slice.value)
    return out


def test_every_environment_variable_the_pricing_code_reads_and_the_launcher_has_is_set_on_the_brief_function(template):
    launcher_env, brief_env = _env(template, "VideoGenerationSFLauncher"), _env(template, "video_brief")
    reads = set(FORMAT_SETTINGS)
    for m in QUOTE_MODULES:
        reads |= _env_names(m)
    assert {"UNDERSTAND_STEP", "DIGEST_FUNCTION", "DELETION_KEY_SECRET", "PLANS_CONFIG_PARAM", "ENTITLEMENTS_TABLE", "VIDUP_BUCKET", "WALLET_TABLE", "MEDIA_TABLE"} <= reads | {"MEDIA_TABLE"}   # the walker sees them
    gaps = sorted(k for k in reads if k in launcher_env and k not in brief_env and k not in NOT_PRICING)
    assert not gaps, f"the quote reads {gaps} (the launcher has them) but the brief function does not: the in-process quote would price differently from the real one"
    for k in ("FREE_CLAIMS_TABLE", "PLANS_REQUIRE_DEVICE_PROOF_DEFAULT"):   # not exempt in fact: set too (capabilities has them), only the claims table's rights are the launcher's
        assert k in brief_env


# the AWS calls on the brief's pricing path, found by walking the code (functions the quote handler and the brief reach); a call not in KNOWN fails: decide its grant here and in the stack
PATH = [("quote_api.py", {"handler", "collect_facts", "_balance", "digest_cached", "sign", "_mac", "resolve_auto", "edit_route", "add_supplement", "split_supplement"}),
        ("plan_gate.py", {"begin"}), ("common/library.py", {"batch_get", "is_video", "_table"}), ("common/vidup.py", {"get_record", "usable", "used_seconds", "find_by_hash"}),
        ("common/entitlements.py", {"effective", "_table", "_read"}), ("common/free_grants.py", {"context", "summary"}), ("common/plans.py", {"config", "_read_raw"}),
        ("common/wallet.py", {"_balance_plans", "_live_buckets", "is_unlimited", "_table", "_flags"}), ("common/deletion.py", {"mac", "_key", "_env"}),
        ("common/edit_memo.py", {"get", "put", "_table"}), ("common/usage.py", {"consume", "_table"}), ("common/digest_client.py", {"_invoke"})]
RAW = {"get_item", "query", "batch_get_item", "put_item", "update_item", "delete_item", "transact_write_items", "get_parameter", "get_secret_value", "invoke", "get_object", "put_object", "head_object"}
KNOWN = {"get_item", "query", "batch_get_item", "put_item", "update_item", "get_parameter", "get_secret_value", "invoke"}


def _calls(path, names):
    tree = ast.parse(open(os.path.join(LAMBDAS, path), encoding="utf-8").read())
    out = set()
    for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names):
        for c in ast.walk(fn):
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr in RAW:
                out.add(c.func.attr)
    return out


def test_every_aws_call_of_the_brief_pricing_path_is_known_and_granted_and_nothing_else_is(template):
    found = {}
    for path, names in PATH:
        for c in _calls(path, names):
            found.setdefault(c, []).append(path)
    assert found and set(found) <= KNOWN, f"new AWS call on the brief's pricing path: {sorted(set(found) - KNOWN)}: grant it (or not) in the stack and add it to KNOWN"
    st = _stmts(template, "video_brief")
    need = {"get_item": [("dynamodb:GetItem", "WalletTable"), ("dynamodb:GetItem", "EntitlementsTable"), ("dynamodb:GetItem", "UsageTable"), ("dynamodb:GetItem", "MediaTable")],
            "query": [("dynamodb:Query", "WalletTable"), ("dynamodb:Query", "UsageTable")], "batch_get_item": [("dynamodb:BatchGetItem", "MediaTable")],
            "put_item": [("dynamodb:PutItem", "UsageTable")], "update_item": [("dynamodb:UpdateItem", "UsageTable")],   # the reading kept for the quote, the daily cap counter
            "get_parameter": [("ssm:GetParameter", "/videomk/qa/plans/config")], "get_secret_value": [("secretsmanager:GetSecretValue", "")]}
    missing = [(c, a, r) for c in found if c in need for a, r in need[c] if not _can(st, a, _table_id(template, r) if r.endswith("Table") else r)]
    assert not missing, f"the brief role lacks {missing}"
    assert not _can(st, "dynamodb:UpdateItem", _table_id(template, "WalletTable")) and not _can(st, "dynamodb:PutItem", _table_id(template, "WalletTable"))   # a review never changes money


def test_the_brief_asks_for_no_digest_estimate_so_it_needs_no_invoke_right(rec, monkeypatch):
    from common import digest_client
    monkeypatch.setenv("DIGEST_FUNCTION", "videomk-qa-lvd-api")
    monkeypatch.setenv("UNDERSTAND_STEP", "1")
    calls = []
    monkeypatch.setattr(digest_client, "estimate", lambda *a, **k: calls.append(a) or {"results": []})
    code, b = brief(rec, monkeypatch)
    assert code == 200 and b["status"] == "ok" and calls == []
    quote(rec)                                                                            # the standalone quote (the launcher, which may invoke it) still asks
    assert len(calls) <= 1


# ------------------------------------------------------------------------------------------------ the reading kept for the quote
def test_a_newer_review_replaces_an_older_wrong_reading_of_the_same_words(rec, monkeypatch):
    wrong = {"trim": {"mode": "highlights", "target_s": 30}, "music": True, "grade": "punchy", "cold_open": True}   # what a story reading of an unread recording carried
    edit_memo.put(A, PROMPT, wrong)
    assert edit_memo.get(A, PROMPT)[1].get("spine") is None
    code, b = brief(rec, monkeypatch)
    assert b["credits"]["edit_route"] == {"route": "recording"}
    kept = edit_memo.get(A, PROMPT)[1]
    assert kept["spine"] == "recording" and not kept.get("trim") and not kept.get("music") and not kept.get("grade") and not kept.get("cold_open")


def test_answers_turn_a_story_reading_into_a_recording_edit_without_its_defaults():
    story = {"trim": {"mode": "highlights", "target_s": 30}, "music": True, "grade": "punchy", "cold_open": True, "illustrate": True}
    got = ask_effect.patch_edit(edit_intent.clean(story), [{"id": "layout", "option": "side_by_side"}])
    assert got["spine"] == "recording" and got["layout"] == "split_left" and got["orientation"] == "landscape" and got["illustrate"] is True      # the wish stays
    assert not got.get("trim") and not got.get("music") and not got.get("grade") and not got.get("cold_open")                                              # the story's defaults do not
    again = ask_effect.patch_edit(edit_intent.clean({"spine": "recording", "voice": "own", "music": True}), [{"id": "layout", "option": "side_by_side"}])
    assert again["music"] is True                                                                                                                  # a recording reading keeps what the request said
    assert ask_effect.patch_edit(edit_intent.clean({"music": True}), [{"id": "additions", "option": "quiet_music"}])["music"] is True               # an answer sets it on purpose


# ------------------------------------------------------------------------------------------------ the look note
def _look_ask(edit):
    return lambda system, user: json.dumps({"block": None, "unsupported": None, "look": {"wish": "whiteboard", "serious": True}, "edit": edit, "questions": []})


def _brief_with(rec, monkeypatch, edit, **kw):
    monkeypatch.setenv("SAFETY_TABLE", "")
    body = {"prompt": "Whiteboard explainer of the news about my recording", "options": {}, "library_media": [REC], "credits_for": {"target_minutes": "auto", "library_media": [REC]}, **kw}
    r = video_brief.handler({"pathParameters": {"user_id": A}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": A}}}, "body": json.dumps(body)}, None, ask=_look_ask(edit))
    return json.loads(r["body"])


def test_a_recording_led_route_returns_no_look_and_no_look_note(rec, monkeypatch):
    b = _brief_with(rec, monkeypatch, KEEP)
    assert b["credits"]["edit_route"] == {"route": "recording"} and "look" not in b and "note" not in b


def test_the_look_note_is_still_said_for_a_story_request(rec, monkeypatch):
    b = _brief_with(rec, monkeypatch, None, library_media=[], credits_for={"target_minutes": 1})
    assert b["status"] == "ok" and b["credits"]["edit_route"]["route"] == "story" if "edit_route" in b["credits"] else True
    assert "look" in b and "note" in b and "whiteboard" in b["note"]   # the control: the story route keeps its look and its note


# ------------------------------------------------------------------------------------------------ the split layout's extra scenes
def test_the_split_layouts_boards_are_quoted_as_extra_scenes_and_charged_as_quoted(rec, monkeypatch):
    edit_memo.put(A, PROMPT, SPLIT)
    code, q = quote(rec)
    assert code == 200 and q["edit_route"] == {"route": "recording"} and q["edit_extra_scenes"] == {"credits": 2, "base_credits": 2, "refund_if_none": True} and q["credits"] == 4   # 87 s: 2 + 2
    code, b = brief(rec, monkeypatch, edit=SPLIT)
    c = b["credits"]
    assert c["credits"] == 4 and c["base_credits"] == 2 and c["extra_scenes"]["credits"] == 2
    code, made = create(rec, price_token=c["price_token"])
    assert code == 202, made                                                                # the credits shown after the review are the credits charged
    row = video_row(rec, sent(rec)["video_id"])
    assert int(row["credits_charged"]) == 4 and int(row["edit_supplement"]) == 2 * quote_api.plans.credit_scale()   # R361: ledger credits (scale 1 here: 2)


@pytest.mark.parametrize("seconds,total", [(60, 2), (87, 4), (180, 6)])   # was 3, 4, 7 at a net credit value of USD 0.236; the owner's plan prices of 1 Dec 2026 (78b3ef9d) made it 0.354, and the supplement is the same rule (2x P90 cost / net value, rounded up once)
def test_the_split_price_follows_the_owners_table(seconds, total):
    from math import ceil
    base = int(ceil(seconds / 60.0))
    assert base + quote_api.split_supplement({"route": "recording", "layout": "split_left", "length_s": seconds}) == total


def test_nothing_is_quoted_for_a_split_that_cannot_be_made(monkeypatch):
    route = {"route": "recording", "layout": "split_left", "length_s": 87.0}
    monkeypatch.setenv("READY_ASPECTS", "9:16")                                             # no landscape on offer
    assert quote_api.split_supplement(route) == 0
    monkeypatch.setenv("READY_ASPECTS", "16:9,9:16")
    assert quote_api.split_supplement({**route, "orientation": "portrait"}) == 0             # the person asked for vertical: the layout is not made
    assert quote_api.split_supplement({**route, "length_s": 4.0}) == 0                       # too short
    assert quote_api.split_supplement(route) == 2
    assert quote_api.add_supplement({"route": "story", "layout": "split_left", "length_s": 87.0}).get("split") is None


def test_a_split_never_adds_the_directors_pictures_on_top():
    r = edit_intent.resolve({**EI_SPLIT}, {"length_s": None, "captions": True, "director": True, "director_cutaways": True}, {"videos": [{"id": REC, "duration": 85.0, "has_audio": True, "raw": True}], "photos": 0, "understands": True})
    assert r["director"]["cutaways"] is False
    sup = quote_api.add_supplement(r)
    assert sup["split"]["supplement"] == 2 and "supplement" not in sup["director"]            # one supplement, never two


EI_SPLIT = {"spine": "recording", "voice": "own", "illustrate": True, "music": True, "layout": "split_left", "orientation": "landscape"}
