"""R424 S2: the whole pipeline through the real Lambda handlers (moto S3 and DynamoDB, mock speech, real draft render): the stock search finds NOTHING for the video's picture, the knob
`media_invariant_on` travels from the request into the plan, and the video still completes with no bare text card (the same scenario with the knob off ends in the legacy title card)."""
import json

import boto3
import pytest

from engine import stock
from engine.handlers import plan_handler
from tests.test_engine_e2e import env, run_tail, start_video   # noqa: F401  (env is the fixture of the pipeline tests)

pytestmark = pytest.mark.slow


def run(env, monkeypatch, ai):
    monkeypatch.setattr(stock, "scout_reviewed", lambda *a, **k: None)   # nothing found, nothing suitable: the owner's case
    state = plan_handler.handler({**start_video(env), **({"ai": ai} if ai else {})}, None)
    beats, tl, segs, fin = run_tail(state)
    from engine import awsio
    return state, awsio.get_json(tl["timeline_key"]), env.Table("Videos").get_item(Key={"video_id": "vid1"})["Item"]


def test_the_knob_off_a_lost_picture_is_the_legacy_title_card(env, monkeypatch):
    state, tl, item = run(env, monkeypatch, None)
    last = tl["scenes"][-1]
    assert last["type"] == "title" and "media_invariant" not in tl and item["status"] == "COMPLETE"
    assert json.loads(item["media_stats"])["lost"] == 1


def test_the_knob_on_the_video_completes_and_the_lost_picture_is_a_designed_scene(env, monkeypatch):
    state, tl, item = run(env, monkeypatch, {"media_invariant_on": True})
    last = tl["scenes"][-1]
    assert item["status"] == "COMPLETE" and tl["media_invariant"] is True
    assert last["type"] == "title" and last["props"]["backdrop"]["kind"] in ("photo", "clip", "loop", "gradient") and last["props"]["title"] != "A rainbow"   # says the narration, not the alt of the missing picture
    stats = json.loads(item["media_stats"])
    assert stats["lost"] == 1 and stats["mode"] == "enforce" and stats["backdropped"] + stats["merged"] + stats["retyped"] == 1
    s3 = boto3.client("s3", region_name="us-west-2")
    assert s3.head_object(Bucket="videomk.com", Key="videos/u1/vid1/r1.mp4")["ContentLength"] > 10_000
