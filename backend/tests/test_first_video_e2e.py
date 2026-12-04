"""R196: the first-video gate through the REAL Plan and Finalize handlers (moto for S3 and DynamoDB, the model stubbed, real ffmpeg on a short toy video): a plan that fails twice is refused,
a finished video that fails the post-render checks is held back (never COMPLETE), is planned once more through the replan input, and on the second failure is refused with its credit back.
USD 0.00: nothing here calls a model, a voice or a render service."""
import json

import pytest

from common import wallet
from engine import first_gate as g
from engine import llm
from engine.v3 import director
from engine.handlers import audio_handler, beat_handler, finalize_handler, plan_handler, recover_handler, render_chunk_handler, timeline_handler
from generate_video.handlers import mark_failed_handler
from tests.test_engine_e2e import USER, env, start_video   # noqa: F401  (the fixture and the helper: the pipeline against moto, the model stubbed)

pytestmark = pytest.mark.slow

FV = {"first_video": True, "target_minutes": 0.5, "no_web_research": True}


def item_of(aws, vid):
    return aws.Table("Videos").get_item(Key={"video_id": vid})["Item"]


def started(aws, vid="fv1", **extra):
    ev = {**start_video(aws, vid), **FV, **extra}
    aws.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET first_video = :t, request_json = :r, prompt = :p",
                                    ExpressionAttributeValues={":t": True, ":p": ev["prompt"], ":r": json.dumps({"options": {k: v for k, v in ev.items() if k not in ("user_id", "video_id", "prompt", "usage_day")}, "library_media": []})})
    return ev


def spy_direct(monkeypatch):
    calls = []
    real = director.direct
    monkeypatch.setattr(director, "direct", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    return calls


def tail(state):
    beats = [beat_handler.handler({"video_id": state["video_id"], "plan_key": state["plan_key"], "cost_field": state["cost_field"], "beat_id": b}, None) for b in state["beat_ids"]]
    tl = timeline_handler.handler({**state, "beats": beats}, None)
    segs = [render_chunk_handler.handler({**c, "draft": True}, None) for c in tl["chunks"]]
    aud = audio_handler.handler(tl, None)
    return {**tl, "render": {"segments": segs, "audio": aud}}


def test_the_plan_step_refuses_a_plan_that_fails_twice_and_books_both_attempts(env, monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "1")
    calls = spy_direct(monkeypatch)
    with pytest.raises(g.GateFailed) as e:
        plan_handler.handler(started(env), None)   # the toy script opens on a title card (the hook rule fails), both times
    assert len(calls) == 2 and e.value.record["action"] == "refund" and "hook" in e.value.record["fail"]
    it = item_of(env, "fv1")
    rec = g.loads(it["first_video_gate"])
    assert rec["action"] == "refund" and rec["attempt"] == 2 and rec["prev"]["action"] == "regen" and it["fv_attempts"] == 2
    assert float(it["c_script"]) > 0 and "plan_key" not in it   # what both attempts cost is on the row; no plan was stored, so nothing was spent on speech or render


def test_a_plan_that_is_not_first_video_is_never_checked(env, monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "1")
    calls = spy_direct(monkeypatch)
    out = plan_handler.handler(start_video(env, "plain"), None)
    assert out["plot"]["legit"] and len(calls) == 1 and "first_video_gate" not in item_of(env, "plain")


def test_the_gate_is_off_where_the_policy_is_off(env, monkeypatch):
    monkeypatch.delenv("FIRST_VIDEO_POLICY", raising=False)
    calls = spy_direct(monkeypatch)
    assert plan_handler.handler(started(env, "off"), None)["plot"]["legit"] and len(calls) == 1 and "first_video_gate" not in item_of(env, "off")


def test_observe_mode_plans_once_and_records_what_it_saw(env, monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "1")
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "observe")
    calls = spy_direct(monkeypatch)
    out = plan_handler.handler(started(env, "obs"), None)
    assert out["plot"]["legit"] and len(calls) == 1
    rec = g.loads(item_of(env, "obs")["first_video_gate"])
    assert rec["action"] == "observed" and "hook" in rec["fail"] and rec["mode"] == "observe"


def test_a_video_that_fails_after_render_is_held_back_planned_again_and_then_refused_with_the_credit_back(env, monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "1")
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "observe")   # the toy plan is not a good first video: let it through the plan gate to test the post-render one
    before = wallet.balance(USER)["balance"]
    state = plan_handler.handler(started(env), None)
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "enforce")
    ev = tail(state)

    held = finalize_handler.handler(ev, None)   # attempt 1: the toy video is about 12 s for the 30 s asked
    it = item_of(env, "fv1")
    assert held == {"video_id": "fv1", "status": "GATE_RETRY", "gate_retry": True}
    assert it["status"] != "COMPLETE" and "video_uri" not in it   # nobody could see it
    rec = g.loads(it["first_video_gate"])
    assert rec["stage"] == "video" and rec["action"] == "regen" and "duration" in rec["fail"] and rec["attempt"] == 1

    again = recover_handler.prep({"video_id": "fv1", "replan": True}, None)   # what the workflow's Replan state hands the Plan step
    assert again["fv_attempt"] == 2 and again["first_video"] is True and again["target_minutes"] == 0.5
    assert "prompt" not in again and item_of(env, "fv1")["prompt"] == "How do rainbows form?"   # R353: the workflow input carries no request text (AWS keeps it 90 days); it stays on the video's row
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "observe")
    asked = []
    real_direct = director.direct
    monkeypatch.setattr(director, "direct", lambda prompt, *a, **k: (asked.append(prompt), real_direct(prompt, *a, **k))[1])
    plan_handler.handler(again, None)
    assert asked and asked[0].startswith("How do rainbows form?")   # ... and the Plan step reads it back from the row: the second plan is made for the same request
    assert item_of(env, "fv1")["fv_attempts"] == 2   # the second plan is recorded as attempt 2
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "enforce")

    refused = finalize_handler.handler(ev, None)   # attempt 2 fails the same way: no third attempt
    assert refused["gate_failed"] is True and refused["error"]["Error"] == "FirstVideoGateFailed" and "duration" in refused["error"]["Cause"]
    assert item_of(env, "fv1")["status"] != "COMPLETE"
    mark_failed_handler.handler(refused, None)   # the workflow's MarkFailed: the credit goes back
    it = item_of(env, "fv1")
    assert it["status"] == "FAILED" and it["failure_code"] == "FirstVideoGateFailed" and g.loads(it["first_video_gate"])["action"] == "refund"
    assert wallet.balance(USER)["balance"] == before   # the person is whole again


def test_observe_mode_lets_the_video_through_and_records_why_it_would_have_failed(env, monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "1")
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "observe")
    state = plan_handler.handler(started(env, "fv2"), None)
    fin = finalize_handler.handler(tail(state), None)
    it = item_of(env, "fv2")
    assert fin["status"] == "COMPLETE" and it["status"] == "COMPLETE" and it["video_uri"]
    rec = g.loads(it["first_video_gate"])
    assert rec["action"] == "observed" and "duration" in rec["fail"]


def test_a_gate_that_cannot_run_never_loses_the_video(env, monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "1")
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "observe")
    state = plan_handler.handler(started(env, "fv3"), None)
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "enforce")
    monkeypatch.setattr(g, "post_checks", lambda *a, **k: (_ for _ in ()).throw(OSError("ffmpeg is gone")))
    assert finalize_handler.handler(tail(state), None)["status"] == "COMPLETE"
    assert g.loads(item_of(env, "fv3")["first_video_gate"])["action"] == "unchecked"
