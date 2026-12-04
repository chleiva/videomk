"""Video recovery (docs/VIDEO_RECOVERY_2026-11-29.md): the causes found on QA are fixed, and a failed video continues from where it stopped without a model call or a second charge.

Fixtures: tests/fixtures/recovery/history_*.json are the real Step Functions histories of two QA failures (prompts removed)."""
import datetime
import json
import os
import re
import shutil
import subprocess
import uuid
from decimal import Decimal

import boto3
import pytest

from common import recovery
from engine import final_stage as fs, watermark_spec as ws
from engine.handlers import plan_handler, recover_handler
from generate_video.handlers import mark_failed_handler

HERE = os.path.dirname(__file__)
BUCKET = "assets-test"
USER = "u1"


def _history(name):
    return json.load(open(os.path.join(HERE, "fixtures", "recovery", f"history_{name}.json")))["events"]


def _failure(name):
    """The error a Catch hands to the next state, built from the saved history: {Error, Cause}."""
    ev = next(e for e in _history(name) if e["type"] == "LambdaFunctionFailed")
    return {"Error": ev["error"], "Cause": json.dumps(ev["cause"])}


# ======================================================================== cause A: ffmpeg max() takes two arguments
def _max_args(expr):
    """Every max( ... ) of the expression has exactly two top-level arguments."""
    for m in re.finditer(r"max\(", expr):
        depth, i, commas = 1, m.end(), 0
        while depth:
            c = expr[i]
            depth += (c == "(") - (c == ")")
            commas += c == "," and depth == 1
            i += 1
        assert commas == 1, expr[m.start():i][:120]


@pytest.mark.parametrize("n", [1, 2, 3, 4, 7, 20, 64])
def test_the_envelope_of_any_number_of_appearances_uses_only_two_argument_max(n):
    spec = {"mode": "videomk", "presence": "moments", "windows": [[1.2 + 30 * k, 6.4 + 30 * k] for k in range(n)]}
    expr = fs.envelope_expr(spec, 30.0 * n + 10)
    _max_args(expr)
    assert expr.count("T-") >= n


def test_the_envelope_tree_is_shallow_and_equals_the_python_envelope():
    windows = [[1.2 + 30 * k, 6.4 + 30 * k] for k in range(20)]
    spec = {"mode": "videomk", "presence": "moments", "windows": windows}
    expr = fs.envelope_expr(spec, 620.0)
    depth = peak = 0
    for c in expr:
        depth += (c == "(") - (c == ")")
        peak = max(peak, depth)
    assert peak < 40   # the filter parser's own nesting limit is far above
    assert max(fs.envelope(spec, 620.0, 1.2 + 30 * k + 3) for k in range(20)) == 1.0


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
@pytest.mark.parametrize("n", [3, 6])
def test_ffmpeg_accepts_the_expression_of_a_long_video(n, tmp_path):
    """The failure of QA 29 Nov: with 3 or more appearances ffmpeg refused the filter graph. Real ffmpeg, the same geq expression the final stage writes."""
    spec = {"mode": "videomk", "presence": "moments", "windows": [[1.0 + 3 * k, 3.5 + 3 * k] for k in range(n)]}
    expr = fs.envelope_expr(spec, 3.0 * n + 3)
    g = tmp_path / "g.txt"
    g.write_text(f"[0:v]format=gbrap,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*({expr})'[v]")
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=white:s=32x32:d=0.1", "-filter_complex_script", str(g), "-map", "[v]", "-f", "null", "-"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[:300]


def test_the_old_three_argument_form_is_what_ffmpeg_rejected():
    ev = _history("finalize_watermark_max")
    failed = next(e for e in ev if e["type"] == "LambdaFunctionFailed")
    assert failed["cause"]["errorType"] == "RuntimeError" and "ffmpeg watermark overlay failed" in failed["cause"]["errorMessage"]
    assert any(e.get("state") == "V2Finalize" for e in ev) and not any(e.get("state") == "V2Recover" for e in ev)   # before the fix: Finalize -> MarkFailed, no way back


# ======================================================================== cause B: a plan cut off at the limit gets room, and a failed plan's spend is recorded
def test_a_cut_off_plan_gets_more_room_and_less_thinking(monkeypatch):
    assert plan_handler.retry_max_tokens(2.0) == 11200 and plan_handler.retry_max_tokens(2.0, 1) == 16800 and plan_handler.retry_max_tokens(2.0, 2) == 25200
    assert plan_handler.retry_max_tokens(12.0, 3) == 32000   # never above the model limit we use
    calls, spent = [], []

    def complete(system, user, **kw):
        calls.append(kw)
        return "", {"cost_usd": 0.11, "tokens_out": kw["max_tokens"], "stop_reason": "max_tokens" if len(calls) < 3 else "end_turn"}

    def direct(prompt, **kw):
        for _ in range(3):
            kw["ask_big"]("s", "u")
        raise ValueError("could not obtain a valid plan: no JSON object in model output")

    monkeypatch.setattr(plan_handler.llm, "complete", complete)
    monkeypatch.setattr(plan_handler.v3_director, "direct", direct)
    monkeypatch.setattr(plan_handler, "update_status", lambda *a, **k: None)
    monkeypatch.setattr(plan_handler, "set_attributes", lambda *a, **k: None)
    monkeypatch.setattr(plan_handler.making_progress, "begin", lambda *a, **k: None)
    monkeypatch.setattr(plan_handler.library, "load_catalog", lambda *a, **k: [])
    monkeypatch.setattr(plan_handler, "_web_tools", lambda spent: (None, None))
    monkeypatch.setattr(plan_handler.costs, "add_cost", lambda vid, usd, **kw: spent.append((vid, round(usd, 3), kw.get("part"))))
    with pytest.raises(ValueError):
        plan_handler.handler({"video_id": "v1", "user_id": "u", "prompt": "p", "target_minutes": 2.0}, None)
    assert [c["max_tokens"] for c in calls] == [11200, 16800, 25200]
    assert [c.get("effort") for c in calls] == [None, "low", "low"]
    assert spent == [("v1", 0.33, "script")]   # the money of the failed plan is on the video


def test_the_real_plan_failure_was_three_cut_offs_and_stored_nothing():
    ev = _history("plan_cut_off")
    assert [e["state"] for e in ev if "state" in e] == ["V2Plan", "V2MarkFailed", "V2Failed"]
    assert "no JSON object" in next(e for e in ev if e["type"] == "LambdaFunctionFailed")["cause"]["errorMessage"]


# ======================================================================== the status the apps read
def test_status_fields(monkeypatch):
    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    base = {"video_id": "a" * 36, "status": "FAILED", "plan_key": "generation/v2/x/plan_r1.json"}
    assert recovery.status_fields(base) == {"resumable": True, "failed_stage": "producing", "resumes_left": 3}
    assert recovery.status_fields({**base, "failed_stage": "finishing", "resumes": 2})["resumes_left"] == 1
    assert recovery.status_fields({**base, "resumes": 3})["resumable"] is False
    nop = recovery.status_fields({"status": "FAILED", "video_id": "v"})
    assert nop == {"resumable": False, "failed_stage": "planning", "resumes_left": 0}   # no plan stored: only "Start over"
    assert recovery.status_fields({**base, "status": "COMPLETE"}) == {}
    monkeypatch.setenv("VIDEO_RECOVERY", "")
    assert recovery.status_fields(base) == {} and recovery.capabilities() == {"available": False}
    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    assert recovery.capabilities() == {"available": True, "max_resumes": 3}


def test_execution_names_never_collide_and_cancel_finds_the_running_one():
    v = "b" * 36
    assert [recovery.execution_name({"video_id": v, **kw}) for kw in ({}, {"retries": 1}, {"resumes": 1}, {"retries": 2, "resumes": 3})] == [v, f"{v}-r1", f"{v}-x1", f"{v}-r2-x3"]


# ======================================================================== resume (moto)
class _Sfn:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def start_execution(self, **kw):
        if self.fail:
            raise self.fail
        self.calls.append(kw)
        return {"executionArn": "arn:x", "startDate": datetime.datetime(2026, 1, 1)}


@pytest.fixture
def env(aws, monkeypatch):
    import sf_launcher
    import video_retry

    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    monkeypatch.setenv("ASSETS_BUCKET", BUCKET)
    s3 = boto3.client("s3", region_name="us-west-2")
    s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    sfn = _Sfn()
    for mod in (sf_launcher, video_retry):
        monkeypatch.setattr(mod, "_s3", s3)
        monkeypatch.setattr(mod, "_dynamodb", aws)
        monkeypatch.setattr(mod, "_sfn", sfn)

    class E:
        pass

    e = E()
    e.s3, e.sfn, e.ddb, e.sl, e.vr = s3, sfn, aws, sf_launcher, video_retry
    return e


def _event(video_id, user=USER, path_user=None):
    return {"resource": "/users/{user_id}/videos/{video_id}/resume", "httpMethod": "POST", "pathParameters": {"user_id": path_user or user, "video_id": video_id},
            "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": user}}}}


def _failed(env, *, plan=True, stage="finishing", resumes=0, retries=0, status="FAILED", user=USER, put_plan_file=True, cost="0.2", render="0.1", code="ReadTimeoutError", **more):
    vid = str(uuid.uuid4())
    item = {"video_id": vid, "user_id": user, "prompt": "p", "status": status, "created_at": "2026-11-29T00:52:38Z", "usage_day": "2026-11-29", "failure_code": code, "failed_stage": stage, **more,
            "credits_charged": 3, "refunded": True, "charge": "[]", "title": "T", "cost_usd": Decimal(cost), "c_render": Decimal(render), "rev": 1}
    if resumes:
        item["resumes"] = resumes
    if retries:
        item["retries"] = retries
    if plan:
        item["plan_key"] = f"generation/v2/{vid}/plan_r1.json"
        if put_plan_file:
            env.s3.put_object(Bucket=BUCKET, Key=item["plan_key"], Body=json.dumps({"beats": [{"id": "b1"}, {"id": "b2"}, {"id": "b3"}]}))
    env.ddb.Table("Videos").put_item(Item=item)
    return vid


def _row(env, vid):
    return env.ddb.Table("Videos").get_item(Key={"video_id": vid})["Item"]


def _call(env, vid, **kw):
    r = env.sl.handler(_event(vid, **kw), None)
    return r["statusCode"], json.loads(r["body"])


def test_resume_continues_the_same_video_without_a_charge_or_a_model(env):
    vid = _failed(env)
    code, body = _call(env, vid)
    assert code == 202 and body["message"] == "resumed" and body["status"] == "ASSETS_CREATION" and body["resumes"] == 1 and body["resumes_left"] == 2 and body["failed_stage"] == "finishing"
    start = env.sfn.calls[0]
    assert start["name"] == f"{vid}-x1" and json.loads(start["input"]) == {"user_id": USER, "video_id": vid, "usage_day": "2026-11-29", "resume": True}
    row = _row(env, vid)
    assert row["status"] == "ASSETS_CREATION" and row["resumes"] == 1 and row["refunded"] is True and "failure_code" not in row and "failed_stage" not in row
    assert row["credits_charged"] == 3 and row["recovery_base_usd"] == Decimal("0.2") and row["recovery_base_render"] == Decimal("0.1")   # no new charge; the cost so far is the base
    assert row["plan_key"].endswith("plan_r1.json")   # the stored plan is what the new run continues from


def test_resuming_a_4k_video_charged_before_r202_never_recomputes_its_credits(env, monkeypatch):
    """R202 made 4K cost 3x (it was 2x). The owner's 12-minute 4K video was charged 24 (multiplier 2) and is resumed for free: a resume reads no price, charges nothing and leaves
    credits_charged / credits_multiplier exactly as they were, and the cost thresholds still use the multiplier stored on the row (2), not the options table (3)."""
    from common import wallet
    from engine import costs, format_options

    assert format_options.credits_multiplier("2160p") == 3

    def no(*a, **k):
        raise AssertionError("a resume must not price or charge")

    vid = _failed(env, resolution="2160p", credits_multiplier=2, free_credits=0,
                  request_json=json.dumps({"options": {"target_minutes": 12, "resolution": "2160p", "aspect": "16:9", "look": "cartoon"}, "library_media": []}))
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET credits_charged = :c", ExpressionAttributeValues={":c": 24})   # what the owner's video was charged
    with monkeypatch.context() as m:
        for name in ("charge", "credits_for_minutes", "refund_video"):
            m.setattr(wallet, name, no)
        m.setattr(env.vr.format_options, "credits_multiplier", no)
        m.setattr(env.sl.format_options, "credits_multiplier", no)
        code, body = _call(env, vid)
    assert code == 202 and body["message"] == "resumed"
    row = _row(env, vid)
    assert row["credits_charged"] == 24 and row["credits_multiplier"] == 2 and row["resolution"] == "2160p" and row["refunded"] is True
    for book in (costs._LENGTHS, costs._BASIS):
        book.clear()
    lim = costs.limits(vid, "Videos")   # the thresholds of the resumed row still come from the multiplier stored on it
    assert lim["multiplier"] == 2.0 and lim["soft"] == pytest.approx(4.8) and lim["hard"] == pytest.approx(9.6)


def test_a_second_tap_starts_nothing(env):
    vid = _failed(env)
    assert _call(env, vid)[0] == 202
    code, body = _call(env, vid)
    assert code == 200 and body["message"] == "already running" and len(env.sfn.calls) == 1


def _planning_failed(env, *, put_request=True, resumes=0, **more):
    """A video whose PLAN step failed (R210): no stored plan, the planner's checkpoint marked on the row, the request stored."""
    vid = _failed(env, plan=False, stage="planning", code="V3Failure", plan_checkpoint="x", resumes=resumes, cost="0.05", render="0", **more)
    key = f"generation/v2/{vid}/v3_checkpoint.json"
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET plan_checkpoint = :k" + (", request_json = :r" if put_request else ""),
                                        ExpressionAttributeValues={":k": key, **({":r": json.dumps({"options": {"target_minutes": 3, "style": "whiteboard"}, "library_media": []})} if put_request else {})})
    return vid


def test_a_video_whose_plan_step_failed_can_be_resumed_from_the_planners_checkpoint(env):
    from common import recovery
    vid = _planning_failed(env)
    item = _row(env, vid)
    assert recovery.resumable(item) and recovery.failed_stage(item) == "planning"
    assert recovery.status_fields(item) == {"resumable": True, "failed_stage": "planning", "resumes_left": 3}
    code, body = _call(env, vid)
    assert code == 202 and body["message"] == "resumed" and body["failed_stage"] == "planning" and body["resumes"] == 1
    sent = json.loads(env.sfn.calls[0]["input"])
    assert env.sfn.calls[0]["name"] == f"{vid}-x1" and "resume" not in sent                      # the Plan step again, NOT the tail of a stored plan
    assert sent["video_id"] == vid and sent["user_id"] == USER and "prompt" not in sent and _row(env, vid)["prompt"] == "p" and sent["target_minutes"] == 3 and sent["style"] == "whiteboard"   # what the launcher started it with
    row = _row(env, vid)
    assert row["status"] == "ASSETS_CREATION" and row["resumes"] == 1 and row["refunded"] is True and row["credits_charged"] == 3 and "failure_code" not in row   # never charged again


def test_a_planning_resume_that_fails_the_same_way_again_is_terminal_and_a_row_without_a_request_cannot_resume(env):
    from common import failure_kinds
    vid = _planning_failed(env, resumes=1, resumed_from_sig="abc", failure_sig="abc")
    v = failure_kinds.verdict(_row(env, vid))
    assert v.terminal and v.reason == "same_error_after_resume" and v.retry_kind == "edit"   # R257: edit, not a dead card
    code, body = _call(env, vid)
    assert code == 409 and not env.sfn.calls
    vid2 = _planning_failed(env, put_request=False)
    code, body = _call(env, vid2)
    assert code == 409 and body["code"] == "not_resumable" and not env.sfn.calls
    vid3 = _failed(env, plan=False, stage="planning", code="V3Failure")   # no checkpoint mark, no plan: nothing to continue from
    assert _call(env, vid3)[0] == 409


def test_resume_is_bounded_and_the_video_never_resumes_forever(env):
    vid = _failed(env, resumes=3)
    code, body = _call(env, vid)
    assert code == 409 and body["code"] == "not_retryable" and body["reason"] == "resumes_exhausted" and body["can_retry"] is False and not env.sfn.calls   # R199: used up = terminal, with the friendly words
    v2 = _failed(env, resumes=2)
    assert _call(env, v2)[0] == 202 and _row(env, v2)["resumes"] == 3
    assert env.sfn.calls[0]["name"] == f"{v2}-x3"


@pytest.mark.parametrize("kw,code", [({"plan": False}, "not_resumable"), ({"put_plan_file": False}, "not_resumable"), ({"status": "COMPLETE"}, "not_failed"), ({"status": "CANCELLED"}, "not_failed")])
def test_what_cannot_resume_is_said_plainly(env, kw, code):
    vid = _failed(env, **kw)
    status, body = _call(env, vid)
    assert status == 409 and body["code"] == code and not env.sfn.calls


def test_only_the_owner_can_resume(env):
    vid = _failed(env)
    assert _call(env, vid, user="intruder", path_user="intruder")[0] == 404
    r = env.sl.handler(_event(vid, user="intruder", path_user=USER), None)
    assert r["statusCode"] == 403 and not env.sfn.calls


def test_a_resume_that_could_not_start_leaves_the_video_as_it_was(env):
    import botocore.exceptions
    env.sfn.fail = botocore.exceptions.ClientError({"Error": {"Code": "ServiceUnavailable", "Message": "x"}}, "StartExecution")
    vid = _failed(env)
    code, _ = _call(env, vid)
    row = _row(env, vid)
    assert code == 500 and row["status"] == "FAILED" and row["resumes"] == 0 and row["failed_stage"] == "finishing"


def test_a_resumed_video_that_fails_again_is_not_refunded_twice(env):
    vid = _failed(env)
    _call(env, vid)
    row = _row(env, vid)
    from common import wallet
    assert wallet.refund_video(row) == 0   # `refunded` is still set: the single refund of the first failure is the only one
    out = mark_failed_handler.handler({"video_id": vid, "error": {"Error": "RuntimeError"}, "failed_stage": "finishing", "failed_state": "Finalize"}, None)
    assert out["status"] == "FAILED"
    after = _row(env, vid)
    assert after["status"] == "FAILED" and after["failed_stage"] == "finishing" and after["failed_state"] == "Finalize" and after["resumes"] == 1


def test_the_listing_and_the_single_video_tell_the_app_what_it_may_offer(env, monkeypatch):
    vid = _failed(env, stage="producing")
    from get_video import handler as get_handler
    import get_video
    monkeypatch.setattr(get_video, "_dynamodb", env.ddb, raising=False)
    item = _row(env, vid)
    assert recovery.status_fields(item) == {"resumable": True, "failed_stage": "producing", "resumes_left": 3}


# ======================================================================== recover.decide / prep (the workflow's own steps)
def _decide(vid, failed_state="Finalize", err=None):
    return recover_handler.decide({"video_id": vid, "failed_state": failed_state, "error": err or _failure("finalize_watermark_max")}, None)


def _making(env, **kw):
    vid = _failed(env, status="ASSETS_CREATION", **kw)
    return vid


def test_recovery_goes_once_and_never_twice_on_the_same_error(env):
    vid = _making(env)
    first = _decide(vid)
    assert first == {"again": True, "n": 1, "wait_s": 30}
    row = _row(env, vid)
    assert row["auto_recoveries"] == 1 and row["recovery_base_usd"] == Decimal("0.2")
    assert _decide(vid) == {"again": False, "n": 0, "wait_s": 0}   # the same error again: a deterministic failure does not heal by repeating it


def test_recovery_is_capped_per_attempt(env):
    vid = _making(env)
    got = [_decide(vid, err={"Error": "States.TaskFailed", "Cause": "cause-" + "abcd"[i]})["again"] for i in range(4)]
    assert got == [True, True, True, False]   # R257: MAX_AUTO_RECOVERIES = 3 (temporary errors, each after its backoff)
    assert _row(env, vid)["auto_recoveries"] == 3


@pytest.mark.parametrize("kw", [{"plan": False}, {"status": "CANCELLED"}, {"status": "COMPLETE"}])
def test_recovery_refuses_without_a_plan_or_after_the_end(env, kw):
    vid = _failed(env, **{"status": "ASSETS_CREATION", **kw})
    assert _decide(vid)["again"] is False


def test_recovery_is_off_where_the_flag_is_off(env, monkeypatch):
    vid = _making(env)
    monkeypatch.setenv("VIDEO_RECOVERY", "")
    assert _decide(vid)["again"] is False and "auto_recoveries" not in _row(env, vid)


def test_a_plan_failure_has_nothing_to_recover_from(env):
    vid = _failed(env, status="PLOT_CREATION", plan=False)
    assert recover_handler.decide({"video_id": vid, "failed_state": "Plan", "error": _failure("plan_cut_off")}, None)["again"] is False


def test_the_tail_is_rebuilt_from_the_stored_plan_without_a_model(env):
    vid = _making(env)
    out = recover_handler.prep({"video_id": vid}, None)
    assert out == {"video_id": vid, "user_id": USER, "usage_day": "2026-11-29", "plot": {"legit": True}, "plan_key": f"generation/v2/{vid}/plan_r1.json", "rev": 1, "mode": "final",
                   "cost_field": "cost_usd", "beat_ids": ["b1", "b2", "b3"]}


def test_nothing_to_rebuild_from_is_an_error_not_a_guess(env):
    vid = _failed(env, status="ASSETS_CREATION", plan=False)
    with pytest.raises(RuntimeError):
        recover_handler.prep({"video_id": vid}, None)


# ======================================================================== the safety net: a workflow that ends without MarkFailed
def _ended(vid, name=None, status="TIMED_OUT"):
    return {"detail": {"name": name or vid, "status": status}}


def test_a_workflow_that_timed_out_marks_its_video_failed_and_refunds(env):
    from common import wallet
    vid = str(uuid.uuid4())
    env.ddb.Table("Videos").put_item(Item={"video_id": vid, "user_id": USER, "status": "ASSETS_CREATION", "charge": json.dumps([]), "plan_key": f"generation/v2/{vid}/plan_r1.json"})
    assert mark_failed_handler.guard(_ended(vid), None) == {"action": "failed", "video_id": vid}
    row = _row(env, vid)
    assert row["status"] == "FAILED" and row["refunded"] is True and row["failure_code"] == "TIMED_OUT" and row["failed_stage"] == "producing"
    assert mark_failed_handler.guard(_ended(vid), None) == {"action": "none"}   # twice: nothing more happens


def test_the_guard_ignores_executions_that_are_not_the_current_one_or_already_ended(env):
    vid = str(uuid.uuid4())
    env.ddb.Table("Videos").put_item(Item={"video_id": vid, "user_id": USER, "status": "ASSETS_CREATION", "retries": 1})
    assert mark_failed_handler.guard(_ended(vid), None)["action"] == "none"   # the first execution ended; the current one is -r1
    assert mark_failed_handler.guard(_ended(vid, f"{vid}-r1-x1"), None)["action"] == "none"
    assert mark_failed_handler.guard(_ended(vid, "not-a-video"), None)["action"] == "ignored"
    cancelled = str(uuid.uuid4())
    env.ddb.Table("Videos").put_item(Item={"video_id": cancelled, "user_id": USER, "status": "CANCELLED"})
    assert mark_failed_handler.guard(_ended(cancelled, status="ABORTED"), None)["action"] == "none"
    assert _row(env, vid)["status"] == "ASSETS_CREATION"
    assert mark_failed_handler.guard(_ended(vid, f"{vid}-r1"), None)["action"] == "failed"


# ======================================================================== the state machine (cdk synth)
ROOT = os.path.abspath(os.path.join(HERE, ".."))


@pytest.fixture(scope="module")
def stacks():
    import sys
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    sys.path.insert(0, ROOT)
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        from backend_stack import BackendStack
        out = {}
        with open(os.path.join(ROOT, "stages.json"), encoding="utf-8") as f:
            prod_flags = {k: v for k, v in json.load(f)["prod"].items() if k in ("videoRecovery", "firstVideoPolicy")}   # "prod_cfg": the prod stage with what stages.json says about these two flags
        for name, ctx, cfg in (("on", {}, {}), ("off", {"videoRecovery": "0", "firstVideoPolicy": "0"}, {}), ("prod", {"stage": "prod"}, {}), ("prod_cfg", {"stage": "prod"}, prod_flags)):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-rec-{name}"))
            stage = ctx.get("stage", "qa")
            stack = BackendStack(app, f"videomk-{stage}", stage=stage, stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"], **cfg},
                                 env=cdk.Environment(account="123456789012", region="eu-west-1"))
            out[name] = Template.from_stack(stack).to_json()
        yield out
    finally:
        os.chdir(cwd)


def _machine(t, name="generate_video_workflow_v2"):
    sm = next(v for v in t["Resources"].values() if v["Type"] == "AWS::StepFunctions::StateMachine" and v["Properties"].get("StateMachineName") == name)
    parts = sm["Properties"]["DefinitionString"]["Fn::Join"][1]
    return json.loads("".join(p if isinstance(p, str) else "arn:x" for p in parts)), sm


def _fn(t, name):
    hits = [v for v in t["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("FunctionName") == name]
    return hits[0] if hits else None


def test_the_workflow_recovers_before_it_fails(stacks):
    j, sm = _machine(stacks["on"])
    s = j["States"]
    assert j["StartAt"] == "V2Resume?" and s["V2Resume?"]["Default"] == "V2Plan" and s["V2Resume?"]["Choices"][0]["Next"] == "V2ResumeStart" and s["V2ResumeStart"]["Next"] == "V2Beats"
    for state, stage, nxt in (("V2Beats", "producing", "V2FailedAtBeats"), ("V2Timeline", "producing", "V2FailedAtTimeline"), ("V2Render", "producing", "V2FailedAtRender"), ("V2Finalize", "finishing", "V2FailedAtFinalize")):
        assert [c["Next"] for c in s[state]["Catch"]] == ([nxt] if state != "V2Finalize" else ["V2FinalizeTimedOut", nxt])   # R201: a finalize timeout is deterministic: it does not go to Recover (FinalizeTimeout)
        assert s[nxt]["Parameters"]["failed_stage"] == stage and s[nxt]["Next"] == "V2Recover"
    assert s["V2Recover"]["Next"] == "V2Again?" and s["V2Again?"]["Choices"][0]["Next"] == "V2Backoff" and s["V2Backoff"]["Next"] == "V2ReEnter" and s["V2Again?"]["Default"] == "V2MarkFailed" and s["V2ReEnter"]["Next"] == "V2Beats"
    assert [c["Next"] for c in s["V2Recover"]["Catch"]] == ["V2MarkFailed"]   # a broken recovery step never hides the failure or skips the refund
    assert [c["Next"] for c in s["V2Plan"]["Catch"]] == ["V2MarkFailed"]   # (this stack has no videoUpload, so no launcher steps: the Plan step's own recovery, R257, is tested in test_r257_no_hard_stops.py)
    assert sm["Properties"].get("DefinitionString") and j["TimeoutSeconds"] == 3600
    assert any(r.get("MaxAttempts") == 1 for r in s["V2Finalize"]["Retry"] if r["ErrorEquals"] == ["States.TaskFailed"])


def test_with_the_flag_off_the_workflow_is_the_old_one(stacks):
    j, _ = _machine(stacks["off"])
    assert j["StartAt"] == "V2Plan" and "V2Recover" not in j["States"] and j["TimeoutSeconds"] == 2700
    assert [c["Next"] for c in j["States"]["V2Finalize"]["Catch"]] == ["V2FinalizeTimedOut", "V2MarkFailed"]   # R201: the timeout has its own code
    assert _fn(stacks["off"], "v2_recover") is None and _fn(stacks["off"], "execution_guard") is None
    assert _fn(stacks["off"], "v2_finalize")["Properties"]["Timeout"] == 600


def test_the_stack_default_is_off_outside_qa_and_prod_has_it_on_by_owner_decision(stacks):
    """Was `test_prod_keeps_it_off_until_the_owner_says`. The owner said: stages.json sets videoRecovery and firstVideoPolicy true for prod (R265, commit 4235881b; docs/PRODUCTION_STAGE_PLAN_2026-11-30.md
    decision D5: "On in prod ... the experience the owner decided on 29 Nov"). The stack default is unchanged: a stage that is not qa and does not set the flag gets the old workflow.
    Prod names carry the stage (R265, stage_names.scoped), so the functions and the workflow are looked up by their prod names (and the bare names must not exist there)."""
    import stage_names
    n = lambda name: stage_names.scoped("prod", name)   # noqa: E731
    assert n("v2_recover") == "videomk-prod-v2_recover"
    for t in (stacks["prod"], stacks["prod_cfg"]):
        assert _fn(t, "v2_recover") is None and _fn(t, "execution_guard") is None and _fn(t, n("v2_finalize")) is not None
    # the stack default (no flag in the stage's config, no -c): off
    assert _fn(stacks["prod"], n("v2_recover")) is None and _fn(stacks["prod"], n("execution_guard")) is None
    j, _ = _machine(stacks["prod"], n("generate_video_workflow_v2"))
    assert j["StartAt"] == "V2Plan" and "V2Recover" not in j["States"] and j["TimeoutSeconds"] == 2700
    # prod as stages.json configures it: on, with the same workflow shape as QA
    with open(os.path.join(ROOT, "stages.json"), encoding="utf-8") as f:
        prod = json.load(f)["prod"]
    assert prod["videoRecovery"] is True and prod["firstVideoPolicy"] is True
    assert _fn(stacks["prod_cfg"], n("v2_recover")) is not None and _fn(stacks["prod_cfg"], n("execution_guard")) is not None
    j, _ = _machine(stacks["prod_cfg"], n("generate_video_workflow_v2"))
    assert j["StartAt"] == "V2Resume?" and "V2Recover" in j["States"] and j["TimeoutSeconds"] == 3600
    env = _fn(stacks["prod_cfg"], n("v2_recover"))["Properties"]["Environment"]["Variables"]
    assert env.get("VIDEO_RECOVERY") == "1" and env.get("FIRST_VIDEO_POLICY") == "1"


def test_the_edit_workflow_is_untouched(stacks):
    on, off = _machine(stacks["on"], "edit_video_workflow_v2")[0], _machine(stacks["off"], "edit_video_workflow_v2")[0]
    assert on == off


def test_recovery_functions_rights_and_limits(stacks):
    t = stacks["on"]
    assert _fn(t, "v2_finalize")["Properties"]["Timeout"] == 900   # the Lambda maximum: a 4K video with the mark took 183 s for 63 s of picture
    for name, handler in (("v2_recover", "engine.handlers.recover_handler.decide"), ("v2_reenter", "engine.handlers.recover_handler.prep"),
                          ("execution_guard", "generate_video.handlers.mark_failed_handler.guard")):
        f = _fn(t, name)
        assert f and f["Properties"]["Handler"] == handler and f["Properties"]["Environment"]["Variables"]["VIDEO_RECOVERY"] == "1"
    rules = [v for v in t["Resources"].values() if v["Type"] == "AWS::Events::Rule"]
    rule = next(r for r in rules if r["Properties"]["EventPattern"].get("source") == ["aws.states"])
    assert rule["Properties"]["EventPattern"]["detail"]["status"] == ["FAILED", "TIMED_OUT", "ABORTED"]


def test_the_resume_route_exists_and_is_authenticated(stacks):
    t = stacks["on"]
    res = next(k for k, v in t["Resources"].items() if v["Type"] == "AWS::ApiGateway::Resource" and v["Properties"]["PathPart"] == "resume")
    methods = [v["Properties"] for v in t["Resources"].values() if v["Type"] == "AWS::ApiGateway::Method" and v["Properties"].get("ResourceId") == {"Ref": res}]
    post = next(m for m in methods if m["HttpMethod"] == "POST")
    assert post["AuthorizationType"] == "COGNITO_USER_POOLS"


# ======================================================================== the final stage with a long video (real ffmpeg) and its fallbacks
def _long(tmp_path, seconds, windows, presence="moments", fps=30):
    from engine import media
    from engine.renderer import output_size
    from tests.test_watermark_decoupled import _tl
    spec = {"mode": "videomk", "style": "lockup", "presence": presence, "end_card": True, "opacity": 0.65, "size": "small", "position": "auto", **({"windows": windows} if presence == "moments" else {})}
    tl = _tl("16:9", "1080p", theme="midnight", watermark=spec, dur=float(seconds), words=[])
    tl["fps"] = fps
    w, h = output_size(tl, True)
    mst = str(tmp_path / "master.mp4")
    subprocess.run([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x203040:s={w}x{h}:r={fps}:d={seconds}", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", mst], check=True)
    return tl, mst, spec


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
@pytest.mark.parametrize("presence", ["moments", "always"])
def test_a_ten_minute_video_with_forty_five_appearances_gets_its_mark(tmp_path, presence):
    from engine import media
    windows = [[1.2 + 13 * k, 6.4 + 13 * k] for k in range(45)]   # 45 appearances in 585 s
    tl, mst, spec = _long(tmp_path, 600, windows, presence, fps=5)
    out = str(tmp_path / "out.mp4")
    info = fs.export(tl, mst, None, out, draft=True, tmp=str(tmp_path))
    assert "fallback" not in info and info["end_card"] and info["watermark"]["presence"] == presence
    assert abs(media.ffprobe_duration(out) - 600 - ws.END_CARD_S) < 1.0


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_a_failing_overlay_falls_back_to_a_plain_mark_and_then_to_the_master(tmp_path, monkeypatch):
    from engine import media
    windows = [[1.2 + 13 * k, 6.4 + 13 * k] for k in range(4)]
    tl, mst, spec = _long(tmp_path, 60, windows, fps=5)
    real = fs.draw_mark
    calls = []

    def flaky(master, out_ts, tl_, spec_, art, size, draft, work):
        calls.append(spec_.get("presence"))
        if len(calls) == 1:
            raise RuntimeError("ffmpeg watermark overlay failed: the expression")
        return real(master, out_ts, tl_, spec_, art, size, draft, work)

    monkeypatch.setattr(fs, "draw_mark", flaky)
    out = str(tmp_path / "out1.mp4")
    info = fs.export(tl, mst, None, out, draft=True, tmp=str(tmp_path))
    assert calls == ["moments", "always"] and info["fallback"] == "plain_mark" and info["watermark"]["presence"] == "always" and info["end_card"]
    assert abs(media.ffprobe_duration(out) - 60 - ws.END_CARD_S) < 1.0

    monkeypatch.setattr(fs, "draw_mark", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    out2 = str(tmp_path / "out2.mp4")
    info2 = fs.export(tl, mst, None, out2, draft=True, tmp=str(tmp_path))
    assert info2["fallback"] == "no_mark" and info2["watermark"] is None and not info2["end_card"] and abs(media.ffprobe_duration(out2) - media.ffprobe_duration(mst)) < 0.1


# ======================================================================== what the card says (never "Untitled video")
def test_a_card_always_says_what_the_video_is():
    long = "Why does time go faster as we get older? Explain the relationship between memory, novelty, routine and our perception of time."
    p = recovery.preview_of(long)
    assert len(p) <= 81 and p.startswith("Why does time go faster") and p.endswith("…") and not p.endswith(" …")
    assert recovery.preview_of("  short \n request ") == "short request" and recovery.preview_of(None) == ""
    assert recovery.title_or_preview({"title": "The Sea at Night", "prompt": long}) == "The Sea at Night"
    assert recovery.title_or_preview({"prompt_preview": "stored words", "prompt": long}) == "stored words"
    assert recovery.title_or_preview({"prompt": long}).startswith("Why does time go faster")   # older rows: from the prompt itself


def test_charged_and_the_asked_for_shape(monkeypatch):
    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    failed = {"status": "FAILED", "credits_charged": 3, "refunded": True, "prompt": "p", "plan_key": "k", "request_json": json.dumps({"options": {"target_minutes": 3.0, "aspect": "16:9"}})}
    f = recovery.card_fields(failed)
    assert f["charged"] is False and f["resumable"] is True and f["requested_minutes"] == 3.0 and f["requested_aspect"] == "16:9" and f["title_or_preview"] == "p"
    making = {"status": "ASSETS_CREATION", "credits_charged": 3, "prompt": "p"}
    assert recovery.card_fields(making)["charged"] is True and "resumable" not in recovery.card_fields(making)
    done = recovery.card_fields({"status": "COMPLETE", "credits_charged": 3, "title": "T", "request_json": failed["request_json"]})
    assert done["charged"] is True and "requested_minutes" not in done


def test_the_launcher_stores_the_preview_at_creation(env):
    src = open(os.path.join(ROOT, "lambdas", "sf_launcher.py")).read()
    assert '"prompt_preview": recovery.preview_of(prompt)' in src


def test_the_same_lambda_failure_has_one_signature_whatever_its_request_id():
    a = {"Error": "Sandbox.Timedout", "Cause": json.dumps({"errorType": "Sandbox.Timedout", "errorMessage": "RequestId: 47df44cb-55c9-4df6-900e-8824f5052a79 Error: Task timed out after 3.00 seconds"})}
    b = {"Error": "Sandbox.Timedout", "Cause": json.dumps({"errorType": "Sandbox.Timedout", "errorMessage": "RequestId: 9358b94f-4582-4e49-bf08-0833d5a207e6 Error: Task timed out after 3.00 seconds"})}
    c = {"Error": "RuntimeError", "Cause": json.dumps({"errorType": "RuntimeError", "errorMessage": "ffmpeg watermark overlay failed: x", "requestId": "1"})}
    assert recover_handler.signature(a) == recover_handler.signature(b) != recover_handler.signature(c)
