"""WP0 of Engine v3: the planner switch (docs/ENGINE_V3_SWITCH.md, docs/ENGINE_V3_REVIEW_2026-11-29.md section 6), shipped INERT.

Everything here is deterministic: no model, no network (moto for the tables and the bucket). `planner` is `v2` or `v3`; v3 is today's v2 until WP3."""
import ast
import hashlib
import json
import os
from decimal import Decimal

import pytest

from common import planner_version as pv
from engine import edits, llm, plan as plan_mod
from engine.handlers import plan_handler, recover_handler
from tests.test_engine_e2e import env as plan_env, start_video   # noqa: F401  (the fixture, under another name: the Plan step against moto, the model stubbed)
from tests.test_hardening import _event, launcher   # noqa: F401  (the fixture)
from tests.test_video_recovery import _call as resume_call, _failed as resume_failed, env as resume_env   # noqa: F401
from tests.test_video_retry import _event as retry_event, _failed_video, _item, _put_uploads, _sent, env as retry_env   # noqa: F401

PROMPT = "A short explainer about how black holes form"
LAMBDAS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "lambdas"))
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _flags(aws, user, **attrs):
    aws.Table("Flags").put_item(Item={"user_id": user, **attrs})


def _post(launcher, **extra):
    return launcher.handler(_event(body={"prompt": PROMPT, "target_minutes": 1, **extra}), None)


def _launched(launcher):
    return json.loads(launcher.fake.calls[-1]["input"])


def _stored_options(launcher):
    video_id = _launched(launcher)["video_id"]
    item = launcher._dynamodb.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    return json.loads(item["request_json"])["options"]


# ---------------------------------------------------------------------------------------------- the resolver
def test_default_is_v2_and_values_are_exactly_v2_or_v3(monkeypatch):
    monkeypatch.delenv("PLANNER_DEFAULT", raising=False)
    assert pv.VERSIONS == ("v2", "v3") and pv.DEFAULT == "v2"
    assert pv.resolve("u", None, flags={}) == "v2"
    assert pv.of_event({}) == "v2" and pv.of_event(None) == "v2" and pv.of_event({"planner": None}) == "v2"
    for bad in ("v4", "V", "", 3, True, ["v3"], {"v3": 1}, None):
        assert pv.clean(bad) is None
    assert pv.clean("V3") == "v3" and pv.clean(" v2 ") == "v2"
    for bad in ("v4", "", 3, ["v3"], "latest"):
        assert pv.of_event({"planner": bad}) == "v2"   # anything unknown is v2


@pytest.mark.parametrize("default,flag,beta,unlimited,requested,expected", [
    # the stack default alone
    ("v2", None, False, False, None, "v2"),
    ("v3", None, False, False, None, "v3"),
    (None, None, False, False, None, "v2"),
    ("v9", None, False, False, None, "v2"),            # a bad stack value is v2
    # the person's flag beats the stack default (either way)
    ("v2", "v3", False, False, None, "v3"),
    ("v3", "v2", False, False, None, "v2"),
    ("v3", "nonsense", False, False, None, "v3"),      # an unreadable flag is ignored
    # a request means nothing to an ordinary account
    ("v2", None, False, False, "v3", "v2"),
    ("v3", None, False, False, "v2", "v3"),
    ("v2", "v2", False, False, "v3", "v2"),
    # the tester's request beats the flag and the stack default
    ("v2", None, True, False, "v3", "v3"),
    ("v3", None, True, False, "v2", "v2"),
    ("v2", "v2", True, False, "v3", "v3"),
    ("v3", "v3", True, False, "v2", "v2"),
    ("v2", "v3", True, False, None, "v3"),             # a tester who asks nothing gets the flag
    ("v2", None, True, False, "v4", "v2"),             # a tester's invalid request is not honoured
    # unlimited (test/staff) accounts are testers where the stack allows them
    ("v2", None, False, True, "v3", "v3"),
])
def test_precedence_matrix(monkeypatch, default, flag, beta, unlimited, requested, expected):
    if default is None:
        monkeypatch.delenv("PLANNER_DEFAULT", raising=False)
    else:
        monkeypatch.setenv("PLANNER_DEFAULT", default)
    monkeypatch.setenv("ALLOW_UNLIMITED_ACCOUNTS", "1")
    flags = {**({"planner": flag} if flag else {}), **({"planner_beta": True} if beta else {}), **({"unlimited": True} if unlimited else {})}
    assert pv.resolve("u1", requested, flags=flags) == expected


def test_unlimited_is_not_a_tester_where_the_stack_does_not_allow_it(monkeypatch):
    monkeypatch.setenv("ALLOW_UNLIMITED_ACCOUNTS", "0")   # production
    monkeypatch.setenv("PLANNER_DEFAULT", "v2")
    assert pv.resolve("u1", "v3", flags={"unlimited": True}) == "v2"
    assert pv.resolve("u1", "v3", flags={"planner_beta": True}) == "v3"   # the planner flag is its own, written by an admin
    assert pv.resolve("u1", "v3", flags={"planner_beta": "yes"}) == "v2"   # only a real true


def test_an_unreadable_flags_table_is_no_flags(monkeypatch):
    import boto3
    monkeypatch.setenv("PLANNER_DEFAULT", "v3")

    def boom(*a, **k):
        raise RuntimeError("no table")
    monkeypatch.setattr(boto3, "resource", boom)
    assert pv.flags_item("u1") == {} and pv.resolve("u1", "v2") == "v3"
    monkeypatch.delenv("FLAGS_TABLE")
    assert pv.flags_item("u1") == {}


# ---------------------------------------------------------------------------------------------- the launcher
def test_nothing_changes_for_a_v2_video(launcher, aws, monkeypatch):
    monkeypatch.delenv("PLANNER_DEFAULT", raising=False)
    assert _post(launcher)["statusCode"] == 202
    assert "planner" not in _launched(launcher) and "planner" not in _stored_options(launcher)   # a video with no value is a v2 video


def test_a_request_for_v3_is_forgotten_for_an_ordinary_account(launcher, monkeypatch):
    monkeypatch.setenv("PLANNER_DEFAULT", "v2")
    assert _post(launcher, planner="v3")["statusCode"] == 202
    assert "planner" not in _launched(launcher) and "planner" not in _stored_options(launcher)


def test_a_tester_can_ask_for_v3_and_it_is_in_the_input_and_the_stored_request(launcher, aws, monkeypatch):
    monkeypatch.setenv("PLANNER_DEFAULT", "v2")
    _flags(aws, "u1", planner_beta=True)
    assert _post(launcher, planner="v3")["statusCode"] == 202
    assert _launched(launcher)["planner"] == "v3" and _stored_options(launcher)["planner"] == "v3"
    # and the same tester can ask for v2 where the stack default is v3 (nothing is written: v2 is what no value means)
    monkeypatch.setenv("PLANNER_DEFAULT", "v3")
    assert _post(launcher, planner="v2", target_minutes=2)["statusCode"] == 202
    assert "planner" not in _launched(launcher) and "planner" not in _stored_options(launcher)


def test_an_unlimited_account_is_a_tester_on_a_stack_that_allows_it(launcher, aws, monkeypatch):
    monkeypatch.setenv("PLANNER_DEFAULT", "v2")
    _flags(aws, "u1", unlimited=True)
    assert _post(launcher, planner="v3")["statusCode"] == 202
    assert _launched(launcher)["planner"] == "v3"


def test_the_persons_flag_and_the_stack_default(launcher, aws, monkeypatch):
    monkeypatch.setenv("PLANNER_DEFAULT", "v2")
    _flags(aws, "u1", planner="v3")
    assert _post(launcher)["statusCode"] == 202 and _launched(launcher)["planner"] == "v3" and _stored_options(launcher)["planner"] == "v3"
    aws.Table("Flags").delete_item(Key={"user_id": "u1"})
    monkeypatch.setenv("PLANNER_DEFAULT", "v3")
    assert _post(launcher, target_minutes=2)["statusCode"] == 202 and _launched(launcher)["planner"] == "v3"
    _flags(aws, "u1", planner="v2")   # the person's flag beats the stack default: the one-flag way to keep an account on v2
    assert _post(launcher, target_minutes=1.5)["statusCode"] == 202 and "planner" not in _launched(launcher)


@pytest.mark.parametrize("bad", ["v4", "V3", "", "latest", 3, True, ["v3"], {"planner": "v3"}])
def test_an_invalid_planner_is_a_400_and_charges_nothing(launcher, bad):
    from common import wallet
    r = _post(launcher, planner=bad)
    assert r["statusCode"] == 400 and "planner" in json.loads(r["body"])["message"]
    assert launcher.fake.calls == [] and wallet.balance("u1")["balance"] == 5


def test_a_null_planner_means_none(launcher):
    assert _post(launcher, planner=None)["statusCode"] == 202 and "planner" not in _launched(launcher)


def test_the_planner_is_not_part_of_what_the_other_options_look_like(launcher, aws, monkeypatch):
    monkeypatch.setenv("PLANNER_DEFAULT", "v2")
    _flags(aws, "u1", planner_beta=True)
    assert _post(launcher, planner="v3", theme="paper")["statusCode"] == 202
    assert set(_launched(launcher)) == {"user_id", "video_id", "prompt", "usage_day", "target_minutes", "theme", "planner"}


# ---------------------------------------------------------------------------------------------- retry, resume, edits keep the planner
def test_try_again_keeps_the_planner_the_video_was_made_with(retry_env, monkeypatch):
    monkeypatch.setenv("PLANNER_DEFAULT", "v2")
    vid, options = _failed_video(retry_env, extra_options={"planner": "v3"})
    _put_uploads(retry_env, options["media"])
    assert retry_env.sl.handler(retry_event(vid), None)["statusCode"] == 202
    assert _sent(retry_env)["planner"] == "v3"
    assert json.loads(_item(retry_env, vid)["request_json"])["options"]["planner"] == "v3"   # and so does the next retry


def test_try_again_of_an_old_video_stays_v2_even_when_the_stack_default_is_now_v3(retry_env, monkeypatch):
    monkeypatch.setenv("PLANNER_DEFAULT", "v3")
    vid, options = _failed_video(retry_env)   # made before the switch: no value
    _put_uploads(retry_env, options["media"])
    assert retry_env.sl.handler(retry_event(vid), None)["statusCode"] == 202
    sent = _sent(retry_env)
    assert "planner" not in sent and pv.of_event(sent) == "v2"


def test_resume_starts_at_the_stored_plan_and_carries_no_planner(resume_env, monkeypatch):
    monkeypatch.setenv("PLANNER_DEFAULT", "v3")
    vid = resume_failed(resume_env)
    code, _ = resume_call(resume_env, vid)
    assert code == 202
    sent = json.loads(resume_env.sfn.calls[0]["input"])
    assert sent.get("resume") is True and "planner" not in sent   # no Plan step runs: nothing can re-plan the video with another planner


def test_re_enter_rebuilds_the_plan_answer_from_the_stored_plan_only(monkeypatch):
    plan = {"planner": "v3", "beats": [{"id": "b1"}, {"id": "b2"}]}
    monkeypatch.setattr(recover_handler, "get_video_item", lambda vid: {"video_id": vid, "user_id": "u1", "plan_key": f"generation/v2/{vid}/plan_r1.json", "rev": 1, "usage_day": "2026-11-29"})
    monkeypatch.setattr(recover_handler.awsio, "get_json", lambda key: plan)
    out = recover_handler.prep({"video_id": "vid1"}, None)
    assert out["beat_ids"] == ["b1", "b2"] and out["plan_key"].endswith("plan_r1.json")


def test_an_edit_copies_the_plan_so_the_planner_stays():
    base = {"planner": "v3", "title": "T", "beats": [{"id": "aaaaaaaa", "narration": "One two three four five six seven eight.", "scene": {"type": "title", "props": {"text": "Hi"}}}]}
    new, touched = edits.apply_ops(base, [{"op": "set_narration", "id": "aaaaaaaa", "text": "A new line of narration that is long enough to be a beat."}])
    assert touched == ["aaaaaaaa"] and new["planner"] == "v3" and base["beats"][0]["narration"].startswith("One two")


# ---------------------------------------------------------------------------------------------- the dispatch in the Plan step
def _plan_of(env, video_id):
    item = env.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    import boto3
    body = boto3.client("s3", region_name="us-west-2").get_object(Bucket="videomk.com", Key=item["plan_key"])["Body"].read()
    return item, json.loads(body)


def _spy(monkeypatch):
    from engine import director
    from engine.v3 import director as v3
    calls = []
    real = director.direct
    monkeypatch.setattr(director, "direct", lambda *a, **k: (calls.append("v2"), real(*a, **k))[1])
    real_v3 = v3.direct
    monkeypatch.setattr(v3, "direct", lambda *a, **k: (calls.append("v3"), real_v3(*a, **k))[1])
    return calls


def _narrations(plan):
    return [(b["narration"], b["scene"]["type"]) for b in plan["beats"]]


def test_no_value_dispatches_to_v2_and_is_stamped_v2(plan_env, monkeypatch):
    calls = _spy(monkeypatch)
    state = plan_handler.handler(start_video(plan_env, "p-v2"), None)
    assert state["plot"]["legit"] and calls == ["v2"]
    item, plan = _plan_of(plan_env, "p-v2")
    assert plan["planner"] == "v2" and item["planner"] == "v2"


def test_v3_dispatches_to_v3_and_a_request_it_cannot_write_is_stamped_v2_fallback(plan_env, monkeypatch):
    """WP3: v3 is a real planner now. This fixture's model stub answers every call with a v2 plan, which is not a beat sheet, so v3 hands the request to v2's director (stamped `v2-fallback`)
    and the plan is exactly the one v2 makes. (v3's own happy path through the handler is in tests/test_v3_director.py.)"""
    calls = _spy(monkeypatch)
    plan_handler.handler(start_video(plan_env, "p-a"), None)
    plan_handler.handler({**start_video(plan_env, "p-b"), "planner": "v3"}, None)
    assert calls == ["v2", "v3", "v2"]   # v3 was asked, found no beat sheet in the answer, and v2's director wrote the video
    (ia, pa), (ib, pb) = _plan_of(plan_env, "p-a"), _plan_of(plan_env, "p-b")
    assert (pa["planner"], ia["planner"], pb["planner"], ib["planner"]) == ("v2", "v2", "v2-fallback", "v2-fallback")
    assert _narrations(pa) == _narrations(pb) and pa["title"] == pb["title"]   # the same plan
    assert {k: v for k, v in pa.items() if k not in ("planner", "beats")} == {k: v for k, v in pb.items() if k not in ("planner", "beats")}


@pytest.mark.parametrize("value", ["v4", "", None, 3, "V9", ["v3"]])
def test_an_unknown_value_is_v2(plan_env, monkeypatch, value):
    calls = _spy(monkeypatch)
    plan_handler.handler({**start_video(plan_env, "p-x"), "planner": value}, None)
    assert calls == ["v2"]
    item, plan = _plan_of(plan_env, "p-x")
    assert plan["planner"] == "v2" and item["planner"] == "v2"


def test_the_stored_plan_survives_an_edit_with_its_planner(plan_env):
    plan_handler.handler({**start_video(plan_env, "p-e"), "planner": "v3"}, None)
    _, plan = _plan_of(plan_env, "p-e")
    new, touched = edits.apply_ops(plan, [{"op": "set_narration", "id": plan["beats"][0]["id"], "text": "A different first line that has enough words in it."}])
    assert touched and new["planner"] == plan["planner"] == "v2-fallback"   # (this fixture's stub is not a v3 answer: tests/test_v3_director.py edits a plan v3 wrote)


def test_the_video_status_names_the_planner_and_never_the_v3_record(monkeypatch, aws):
    import get_video
    monkeypatch.setattr(get_video, "_bucket_region", lambda b: "us-west-2")
    secret = {"v3_stages": '{"s1":[1,0.5,1,1,0,0]}', "v3_fallback_reason": "[s1] ValueError: private detail", "v3_fallback_cost": Decimal("0.5")}
    for vid, extra in (("g-v2", {"planner": "v2"}), ("g-none", {}), ("g-v3", {"planner": "v3", **secret}), ("g-fb", {"planner": "v2-fallback", **secret}), ("g-odd", {"planner": "v9"})):
        aws.Table("Videos").put_item(Item={"video_id": vid, "user_id": "u1", "status": "COMPLETE", "title": "T", "video_uri": f"s3://videomk.com/videos/u1/{vid}/r1.mp4", **extra})

    def get(vid):
        r = get_video.handler({"pathParameters": {"user_id": "u1", "video_id": vid}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}, None)
        assert r["statusCode"] == 200
        return json.loads(r["body"])
    assert get("g-v2")["planner"] == "v2" and get("g-v3")["planner"] == "v3" and get("g-fb")["planner"] == "v2-fallback"
    assert "planner" not in get("g-none") and "planner" not in get("g-odd")   # a video from before the stamp, or an unknown value: no field
    for vid in ("g-v3", "g-fb"):
        body = get(vid)
        assert not {"v3_stages", "v3_fallback_reason", "v3_fallback_cost"} & set(body) and "private detail" not in json.dumps(body)


# ---------------------------------------------------------------------------------------------- F14
def test_f14_a_failing_look_record_is_logged_not_a_name_error(monkeypatch, caplog):
    from engine import art_direction
    assert isinstance(plan_handler.logger, __import__("logging").Logger)

    def boom(plan):
        raise RuntimeError("the record broke")
    monkeypatch.setattr(art_direction, "record", boom)
    with caplog.at_level("ERROR"):
        assert plan_handler._look_attribute({"beats": []}) == {}   # it was a NameError (no `logger`) that failed the whole plan
    assert "LOOK_ATTRIBUTE_FAILED" in caplog.text


# ---------------------------------------------------------------------------------------------- v2 stays v2
V2_PROMPT_SHA256 = {
    "en": "eee2984cf040f3d6d27acf5e4ca8b2240d8d8ce99d5526f06ff0fa2e847e2fd5",
    "es_ES_no_images_no_clips": "74304bff0fd2f4f4b42536091446bc50b583d0ae58efcd8d0930fb8add0043de",
}
V2_ENGAGEMENT_SHA256 = "bec31dc4236a98dd631108a7a8d3a3f2a49e50207d8ef380bcb45047cb5ff174"


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_the_v2_prompt_is_byte_identical_to_the_day_the_switch_shipped():
    """If this fails you changed what v2 says to the model. v2 prompt changes are a decision (and a new hash here), never a side effect of v3 work."""
    assert _sha(plan_mod.system_prompt("en")) == V2_PROMPT_SHA256["en"]
    assert _sha(plan_mod.system_prompt("es", "ES", 4.0, False)) == V2_PROMPT_SHA256["es_ES_no_images_no_clips"]
    assert _sha(plan_mod.SYSTEM_PROMPT) == V2_PROMPT_SHA256["en"]
    from engine import engagement
    assert _sha(engagement.block("How vaccines work", 3.0, "en", False)) == V2_ENGAGEMENT_SHA256


def test_v3_falls_back_to_v2s_director_with_the_same_arguments_and_stamps_it(monkeypatch):
    from engine import director
    from engine.v3 import director as v3
    seen = {}
    monkeypatch.setattr(director, "direct", lambda prompt, **kw: seen.update(prompt=prompt, kw=kw) or {"legit": True, "plan": {"x": 1}, "research": {}})
    monkeypatch.setattr(v3.hooks, "small_decisions", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("v3 is down")))
    small = lambda s, u, n=120: ""   # noqa: E731
    big = lambda s, u, **k: ""       # noqa: E731
    out = v3.direct("hello there world", minutes=2.0, language="es", ask_small=small, ask_big=big)
    assert out["plan"] == {"x": 1, "planner": "v2-fallback"} and out["research"]["v3_fallback"].startswith("RuntimeError: v3 is down")
    assert seen["prompt"] == "hello there world" and seen["kw"]["minutes"] == 2.0 and seen["kw"]["language"] == "es" and seen["kw"]["ask_small"] is small and seen["kw"]["ask_big"] is big and "chat" not in seen["kw"]


# ---------------------------------------------------------------------------------------------- code separation
def _py_files(root):
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules", "layers")]
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(base, f)


def _imports(path):
    """(module name or relative spelling) of every import in a file, level included: `from ..v3 import x` -> '..v3'."""
    out = []
    pkg = os.path.relpath(os.path.dirname(path), LAMBDAS).replace(os.sep, ".")
    for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level:   # resolve a relative import against the file's package
                parts = pkg.split(".")
                base = parts[: len(parts) - (node.level - 1)] if node.level > 1 else parts
                mod = ".".join(base + ([mod] if mod else []))
            out.append(mod)
            out += [f"{mod}.{a.name}" for a in node.names]
    return out


def _is_v3(name):
    return name == "engine.v3" or name.startswith("engine.v3.")


def test_nothing_in_v2_imports_engine_v3_except_the_one_dispatch():
    v3_dir = os.path.join(LAMBDAS, "engine", "v3")
    offenders = []
    for path in _py_files(LAMBDAS):
        if path.startswith(v3_dir + os.sep):
            continue
        if any(_is_v3(m) for m in _imports(path)):
            offenders.append(os.path.relpath(path, LAMBDAS))
    assert offenders == [os.path.join("engine", "handlers", "plan_handler.py")], offenders
    assert {m for m in _imports(os.path.join(LAMBDAS, "engine", "handlers", "plan_handler.py")) if _is_v3(m)} == {"engine.v3", "engine.v3.director"}   # `from ..v3 import director as v3_director`, nothing else


def test_v3_never_reads_v2_prompt_text_and_stays_inside_its_package_rules():
    """v3 may use v2's deterministic helpers (validate_plan, sanitize_props, policies, length, voices), never the prompt text or the v2 director's prompt builders."""
    forbidden_attrs = ("SYSTEM_PROMPT", "system_prompt", "SCENE_DOCS", "scene_docs", "build_user_prompt", "SPOKEN_RHYTHM_RULE", "GROUNDING_RULE", "LIST_RULE", "MUSIC_CHOICE_RULE", "quality_rules", "music_rules")
    v3_dir = os.path.join(LAMBDAS, "engine", "v3")
    assert os.path.isdir(v3_dir) and os.path.exists(os.path.join(v3_dir, "__init__.py"))
    for path in _py_files(v3_dir):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in forbidden_attrs:
                pytest.fail(f"{os.path.relpath(path, LAMBDAS)} reads the v2 prompt text: {node.attr}")
            if isinstance(node, ast.ImportFrom) and any(a.name in forbidden_attrs for a in node.names):
                pytest.fail(f"{os.path.relpath(path, LAMBDAS)} imports the v2 prompt text")


# ---------------------------------------------------------------------------------------------- the stack: environment only
def test_the_stack_gets_an_environment_variable_and_no_new_resource(tmp_path):
    import sys
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    cwd = os.getcwd()
    os.chdir(BACKEND)
    sys.path.insert(0, BACKEND)
    try:
        from backend_stack import BackendStack
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")

        def build(n, ctx, extra=None):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=str(tmp_path / f"out{n}"))
            cfg = {"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"], "logoutUrls": ["https://qa.videomk.com/"], **(extra or {})}
            return Template.from_stack(BackendStack(app, "videomk-qa", stage="qa", stage_cfg=cfg, env=cdk.Environment(account="123456789012", region="eu-west-1"))).to_json()

        default, ctx_v3, cfg_v3 = build(0, {}), build(1, {"planner": "v3"}), build(2, {}, {"planner": "v3"})
        with pytest.raises(Exception):
            build(3, {"planner": "v4"})
    finally:
        os.chdir(cwd)

    def launcher_env(t):
        fns = [v for v in t["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("Handler") == "sf_launcher.handler"]
        assert len(fns) == 1
        return fns[0]["Properties"]["Environment"]["Variables"]
    assert launcher_env(default)["PLANNER_DEFAULT"] == "v2"
    assert launcher_env(ctx_v3)["PLANNER_DEFAULT"] == "v3" and launcher_env(cfg_v3)["PLANNER_DEFAULT"] == "v3"   # `-c planner=v3` and stages.json "planner"
    assert len(ctx_v3["Resources"]) == len(default["Resources"]) == len(cfg_v3["Resources"])   # the main stack is near the 500 limit: no new resource
    assert len(default["Resources"]) <= 500
    assert json.dumps(ctx_v3).count("AWS::IAM::Policy") == json.dumps(default).count("AWS::IAM::Policy")
    others = [v["Properties"].get("Handler") for v in default["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and "PLANNER_DEFAULT" in v["Properties"].get("Environment", {}).get("Variables", {})]
    assert others == ["sf_launcher.handler"]   # only the launcher decides; every other step reads the video's own value


def test_stages_json_keeps_v2_as_the_default_everywhere():
    stages = json.load(open(os.path.join(BACKEND, "stages.json")))
    assert all(cfg.get("planner", "v2") == "v2" for cfg in stages.values())


# ---------------------------------------------------------------------------------------------- the admin helper must not wipe the planner flags
def test_set_unlimited_keeps_planner_and_planner_beta_on_and_off(aws):
    from common import wallet
    _flags(aws, "u1", planner="v3", planner_beta=True)
    wallet.set_unlimited("u1")
    row = aws.Table("Flags").get_item(Key={"user_id": "u1"})["Item"]
    assert row["unlimited"] is True and row["planner"] == "v3" and row["planner_beta"] is True and wallet.is_unlimited("u1")
    wallet.set_unlimited("u1", False)
    row = aws.Table("Flags").get_item(Key={"user_id": "u1"})["Item"]
    assert row == {"user_id": "u1", "planner": "v3", "planner_beta": True} and not wallet.is_unlimited("u1")
    # a row that held nothing else is removed when switched off, as before; switching off a person with no row is a no-op
    wallet.set_unlimited("u2")
    wallet.set_unlimited("u2", False)
    assert "Item" not in aws.Table("Flags").get_item(Key={"user_id": "u2"})
    wallet.set_unlimited("never-seen", False)
    assert "Item" not in aws.Table("Flags").get_item(Key={"user_id": "never-seen"})
