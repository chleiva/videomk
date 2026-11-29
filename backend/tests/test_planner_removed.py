"""R210: planner v2 is gone; planner v3 is the only planner (docs/ENGINE_V1_DECOMMISSION_2026-11-29.md section 5).

Deterministic: no model, no network (moto for the tables and the bucket; the model is the recorded replay of tests/v3_replay.py). What is kept from the planner switch of WP0: the stamp on the
plan and the video, the edit that keeps it, the status that names it (old rows may still say v2 or v2-fallback) and the admin flags a whole-row write must not wipe."""
import json
import os
from decimal import Decimal

import pytest

from engine import edits
from engine.handlers import plan_handler
from tests.test_engine_e2e import env as plan_env, start_video   # noqa: F401  (the fixture, under another name: the Plan step against moto, the model stubbed)
from tests.test_hardening import _event, launcher   # noqa: F401  (the fixture)

PROMPT = "A short explainer about how black holes form"
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LAMBDAS = os.path.join(BACKEND, "lambdas")


def _flags(aws, user, **attrs):
    aws.Table("Flags").put_item(Item={"user_id": user, **attrs})


def _launched(launcher):
    return json.loads(launcher.fake.calls[-1]["input"])


def _stored_options(launcher):
    video_id = _launched(launcher)["video_id"]
    item = launcher._dynamodb.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    return json.loads(item["request_json"])["options"]


def _post(launcher, **extra):
    return launcher.handler(_event(body={"prompt": PROMPT, "target_minutes": 1, **extra}), None)


# ---------------------------------------------------------------------------------------------- the launcher
@pytest.mark.parametrize("value", ["v2", "v3", "v4", "", None, 3, ["v3"]])
def test_a_planner_in_the_request_is_ignored_and_never_written(launcher, value):
    assert _post(launcher, planner=value)["statusCode"] == 202
    assert "planner" not in _launched(launcher) and "planner" not in _stored_options(launcher)


def test_the_treatment_switch_still_reads_the_flags_row_of_a_tester(launcher, aws, monkeypatch):
    _flags(aws, "u1", planner_beta=True)
    assert _post(launcher, treatment="on")["statusCode"] == 202
    assert json.loads(launcher.fake.calls[-1]["input"])["treatment"] == "on"


# ---------------------------------------------------------------------------------------------- the Plan step
def _plan_of(env, video_id):
    item = env.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    import boto3
    body = boto3.client("s3", region_name="us-west-2").get_object(Bucket="videomk.com", Key=item["plan_key"])["Body"].read()
    return item, json.loads(body)


def test_every_plan_and_video_is_stamped_v3(plan_env):
    state = plan_handler.handler(start_video(plan_env, "p-1"), None)
    assert state["plot"]["legit"]
    item, plan = _plan_of(plan_env, "p-1")
    assert plan["planner"] == "v3" and item["planner"] == "v3"
    assert "v3_fallback_reason" not in item and "v3_fallback_cost" not in item   # nothing writes the fallback record any more
    assert "v3_stages" in item


def test_a_planner_in_the_workflow_input_changes_nothing(plan_env):
    for n, value in enumerate(("v2", "v3", "v2-fallback", None, 3)):
        plan_handler.handler({**start_video(plan_env, f"p-x{n}"), "planner": value}, None)
        item, plan = _plan_of(plan_env, f"p-x{n}")
        assert plan["planner"] == item["planner"] == "v3"


def test_the_stored_plan_survives_an_edit_with_its_planner(plan_env):
    plan_handler.handler(start_video(plan_env, "p-e"), None)
    _, plan = _plan_of(plan_env, "p-e")
    new, touched = edits.apply_ops(plan, [{"op": "set_narration", "id": plan["beats"][0]["id"], "text": "A different first line that has enough words in it."}])
    assert touched and new["planner"] == plan["planner"] == "v3"


def test_the_video_status_names_the_planner_old_values_included_and_never_the_v3_record(monkeypatch, aws):
    import get_video
    monkeypatch.setattr(get_video, "_bucket_region", lambda b: "us-west-2")
    secret = {"v3_stages": '{"s1":[1,0.5,1,1,0,0]}', "v3_fallback_reason": "[s1] ValueError: private detail", "v3_fallback_cost": Decimal("0.5")}
    for vid, extra in (("g-v2", {"planner": "v2"}), ("g-none", {}), ("g-v3", {"planner": "v3", **secret}), ("g-fb", {"planner": "v2-fallback", **secret}), ("g-odd", {"planner": "v9"})):
        aws.Table("Videos").put_item(Item={"video_id": vid, "user_id": "u1", "status": "COMPLETE", "title": "T", "video_uri": f"s3://videomk.com/videos/u1/{vid}/r1.mp4", **extra})

    def get(vid):
        r = get_video.handler({"pathParameters": {"user_id": "u1", "video_id": vid}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}, None)
        assert r["statusCode"] == 200
        return json.loads(r["body"])
    assert get("g-v2")["planner"] == "v2" and get("g-v3")["planner"] == "v3" and get("g-fb")["planner"] == "v2-fallback"   # rows made before R210 stay readable
    assert "planner" not in get("g-none") and "planner" not in get("g-odd")
    for vid in ("g-v3", "g-fb"):
        body = get(vid)
        assert not {"v3_stages", "v3_fallback_reason", "v3_fallback_cost"} & set(body) and "private detail" not in json.dumps(body)


def test_f14_a_failing_look_record_is_logged_not_a_name_error(monkeypatch, caplog):
    from engine import art_direction
    assert isinstance(plan_handler.logger, __import__("logging").Logger)

    def boom(plan):
        raise RuntimeError("the record broke")
    monkeypatch.setattr(art_direction, "record", boom)
    with caplog.at_level("ERROR"):
        assert plan_handler._look_attribute({"beats": []}) == {}   # it was a NameError (no `logger`) that failed the whole plan


# ---------------------------------------------------------------------------------------------- the stack
def test_the_planner_context_is_a_no_op_for_v3_and_refused_for_anything_else(tmp_path):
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
            app = cdk.App(context={"stage": "qa", **ctx}, outdir=str(tmp_path / f"out{n}"))
            cfg = {"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"], "logoutUrls": ["https://qa.videomk.com/"], **(extra or {})}
            return Template.from_stack(BackendStack(app, "videomk-qa", stage="qa", stage_cfg=cfg, env=cdk.Environment(account="123456789012", region="eu-west-1"))).to_json()

        default, ctx_v3, cfg_v3 = build(0, {}), build(1, {"planner": "v3"}), build(2, {}, {"planner": "v3"})
        for n, bad in enumerate(("v2", "v4")):
            with pytest.raises(ValueError, match="planner must be v3"):
                build(10 + n, {"planner": bad})
    finally:
        os.chdir(cwd)
    assert {k: v["Type"] for k, v in default["Resources"].items()} == {k: v["Type"] for k, v in ctx_v3["Resources"].items()} == {k: v["Type"] for k, v in cfg_v3["Resources"].items()}
    assert "PLANNER_DEFAULT" not in json.dumps(default)   # no function reads a stack default any more


def test_stages_json_names_no_planner_but_v3():
    stages = json.load(open(os.path.join(BACKEND, "stages.json")))
    assert all(cfg.get("planner", "v3") == "v3" for cfg in stages.values())


# ---------------------------------------------------------------------------------------------- the admin helper must not wipe the admin flags
def test_set_unlimited_keeps_the_other_admin_flags_on_and_off(aws):
    from common import wallet
    _flags(aws, "u1", planner_beta=True, treatment="on")
    wallet.set_unlimited("u1")
    row = aws.Table("Flags").get_item(Key={"user_id": "u1"})["Item"]
    assert row["unlimited"] is True and row["treatment"] == "on" and row["planner_beta"] is True and wallet.is_unlimited("u1")
    wallet.set_unlimited("u1", False)
    row = aws.Table("Flags").get_item(Key={"user_id": "u1"})["Item"]
    assert row == {"user_id": "u1", "treatment": "on", "planner_beta": True} and not wallet.is_unlimited("u1")
    wallet.set_unlimited("u2")
    wallet.set_unlimited("u2", False)
    assert "Item" not in aws.Table("Flags").get_item(Key={"user_id": "u2"})
    wallet.set_unlimited("never-seen", False)
    assert "Item" not in aws.Table("Flags").get_item(Key={"user_id": "never-seen"})
