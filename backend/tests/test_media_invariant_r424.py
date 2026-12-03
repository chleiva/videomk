"""R424 (docs/MEDIA_INVARIANT_R424.md). Slice S1: the media contract and the hard pre-render check. A scene the plan says needs a picture must never reach the renderer as a bare text card: the
timeline step lists every picture scene without verified media BEFORE any render money is spent. Deterministic: no model, no network, invented or sanitised content."""
import copy
import json
import os

import boto3
import pytest

from common import ai_knobs, plans
from engine import media_contract as mc, timeline as timeline_mod

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "media_invariant_r424")


@pytest.fixture(autouse=True)
def knobs_reset():
    ai_knobs.set({})
    yield
    ai_knobs.set({})


def on(**kw):
    ai_knobs.set({"media_invariant_on": True, **kw})


def beat(bid, typ, props, narration="Something is said over this scene, in a few words.", **kw):
    return {"id": bid, "narration": narration, "scene": {"type": typ, "props": props}, **kw}


def info(asset=None, **kw):
    return {"duration": 4.0, "asset": asset, "silent": False, "audio_key": "a", **kw}


def plan_of(beats, **kw):
    return {"title": "T", "language": "en", "frame": {"aspect": "9:16"}, "beats": beats, **kw}


def build(beats, infos, missing=None, **kw):
    return timeline_mod.build_timeline(plan_of(beats, **kw), infos, video_id="v", width=1080, height=1920, media_missing=missing)


IMG = beat("b1", "image", {"image_query": "subcontinent from space", "alt": "Satellite view of a large country", "ken_burns": "in"})
CLIP = beat("b1", "clip", {"clip_query": "waves on a beach", "alt": "ocean surf on a beach"})
GAL = beat("b1", "gallery", {"image_queries": ["tea garden", "mountain pass"], "alt": "hills"})
ANN = beat("b1", "annotated_image", {"image_query": "engine", "alt": "an engine", "labels": ["piston"]})

# The degrade points of docs/MEDIA_SOURCING_FALLBACK_R422.md part 2 that apply at plan/timeline time, as (name, beat, info, missing, the violation code or None when the contract holds)
DEGRADE_POINTS = [
    ("1 image: the search found nothing", IMG, info(no_photo=True), (), "no_asset"),
    ("1 image: the reviewer rejected every candidate (6, 8)", IMG, info(no_photo=True, search={"att": 3, "src": {"review": {"calls": 1, "out": "rejected_all"}}}), (), "no_asset"),
    ("1 image: the reviewer failed, fail closed (F19)", IMG, info(no_photo=True, search={"att": 2, "src": {"review": {"calls": 1, "out": "review_failed"}}}), (), "no_asset"),
    ("1 image: the download failed", IMG, info(no_photo=True, search={"att": 2, "src": {"review": {"calls": 1, "out": "download_failed"}}}), (), "no_asset"),
    ("5 image: own media only", IMG, info(no_photo=True), (), "no_asset"),
    ("7, 9 image: the filters left nothing (licence, size, proper noun)", IMG, info(no_photo=True, search={"att": 2, "src": {"openverse": {"calls": 1, "cands": 0}}}), (), "no_asset"),
    ("2 clip: no clip passed and no still either", CLIP, info(no_photo=True), (), "no_asset"),
    ("22 clip: the strict frame check rejected every clip", CLIP, info(no_photo=True, search={"att": 1, "src": {"clip": {"calls": 1, "out": "none"}}}), (), "no_asset"),
    ("3 clip: a still photo of the same subject keeps the beat visual", CLIP, info(asset="assets/still.jpg"), (), None),
    ("clip: found", CLIP, info(clip_asset="assets/c.mp4"), (), None),
    ("4 gallery: no photo found", GAL, info(gallery=[]), (), "no_asset"),
    ("4 gallery: one photo found (an image scene)", GAL, info(gallery=[{"asset": "assets/a.jpg", "query": "tea garden"}]), (), None),
    ("4 gallery: both found", GAL, info(gallery=[{"asset": "assets/a.jpg"}, {"asset": "assets/b.jpg"}]), (), None),
    ("16 annotated image: the picture or the pins failed", ANN, info(element_failed=True), (), "no_asset"),
    ("16 annotated image: found", ANN, info(element={"asset": "assets/e.jpg", "pins": []}), (), None),
    ("18 image: the file is gone from storage (a placeholder at render time)", IMG, info(asset="assets/gone.jpg"), ("assets/gone.jpg",), "asset_missing"),
    ("18 gallery: one shot is gone from storage", GAL, info(gallery=[{"asset": "assets/a.jpg"}, {"asset": "assets/gone.jpg"}]), ("assets/gone.jpg",), "asset_missing"),
    ("image: found", IMG, info(asset="assets/i.jpg"), (), None),
]

# The degrade points that turn a scene into a title BEFORE the timeline (the plan step already says `title`) or by design: not picture scenes, so the check has nothing to list. They are designed text
# scenes: the backdrop slice (S3) puts a real background under them.
NOT_PICTURE_SCENES = {
    "10 enforce_image_budget": beat("b1", "title", {"title": "A short clause of the narration", "subtitle": ""}),
    "11 enforce_elements": beat("b1", "title", {"title": "A short clause", "subtitle": ""}),
    "12 sanitize/validate": beat("b1", "title", {"title": "Another clause", "subtitle": ""}),
    "19 planner prefers text": beat("b1", "stat", {"value": "55000 years", "label": "People have lived there"}),
    "20 card looks by design": beat("b1", "icons", {"title": "Four things", "items": []}),
}


@pytest.mark.parametrize("name,b,i,missing,code", DEGRADE_POINTS, ids=[d[0] for d in DEGRADE_POINTS])
def test_check_lists_every_picture_scene_that_would_degrade(name, b, i, missing, code):
    got = mc.check(plan_of([b]), [i], missing)
    assert [v["code"] for v in got] == ([code] if code else [])
    if code:
        assert got[0]["id"] == "b1" and got[0]["type"] == b["scene"]["type"]


@pytest.mark.parametrize("name", sorted(NOT_PICTURE_SCENES))
def test_scenes_that_are_not_picture_scenes_have_nothing_to_list(name):
    assert mc.has_media(NOT_PICTURE_SCENES[name], info()) is None
    assert mc.check(plan_of([NOT_PICTURE_SCENES[name]]), [info()]) == []


def test_the_knob_off_timeline_is_the_legacy_one_a_bare_title_with_the_alt():
    s = build([IMG], [info(no_photo=True)])
    assert "media_invariant" not in s and "media_contract" not in s
    assert s["scenes"][0]["type"] == "title" and s["scenes"][0]["props"] == {"title": "Satellite view of a large country", "subtitle": ""}   # today's behaviour, pinned with the knob off


def test_the_knob_on_repairs_the_lost_scene_and_what_cannot_be_repaired_stops_before_render(monkeypatch):
    on()
    tl = build([IMG], [info(no_photo=True)])   # S2: a lost picture is repaired (retyped, merged or backdropped), never a bare card
    assert mc.check_scenes(tl["scenes"], plan_of([IMG])) == [] and tl["media_contract"]["violations"] == 1
    from engine import media_repair
    monkeypatch.setattr(media_repair, "repair", lambda plan, infos, bad: (plan, list(infos), []))   # a repair that does nothing: the check that follows it still stops the video
    with pytest.raises(mc.MediaContractViolation) as e:
        build([IMG], [info(no_photo=True)])
    assert [(v["id"], v["code"]) for v in e.value.violations] == [("b1", "no_asset")]
    assert "b1" in str(e.value) and "subcontinent from space" in str(e.value)


def test_a_healthy_plan_builds_with_the_knob_on_and_says_so():
    on()
    tl = build([IMG, beat("b2", "title", {"title": "x"})], [info(asset="assets/i.jpg"), info()])
    assert tl["media_invariant"] is True and tl["media_contract"]["violations"] == 0
    assert tl["scenes"][0]["type"] == "image" and tl["scenes"][0]["props"]["asset"] == "assets/i.jpg"


def test_an_asset_gone_from_storage_is_repaired_instead_of_a_placeholder():
    on()
    assert mc.check(plan_of([IMG]), [info(asset="assets/gone.jpg")], ["assets/gone.jpg"])[0]["code"] == "asset_missing"
    tl = build([IMG], [info(asset="assets/gone.jpg")], missing=["assets/gone.jpg"])
    assert tl["scenes"][0]["type"] != "image" and tl["media_contract"]["asset_missing"] == 1 and mc.check_scenes(tl["scenes"], plan_of([IMG])) == []


def test_the_invariant_flag_changes_the_chunk_hash_only_when_on():
    healthy = ([IMG], [info(asset="assets/i.jpg")])
    off = build(*healthy)
    on()
    with_on = build(*healthy)
    ch_off, ch_on = timeline_mod.chunk_plan(off, 30), timeline_mod.chunk_plan(with_on, 30)
    assert ch_off[0]["hash"] != ch_on[0]["hash"]
    assert timeline_mod.chunk_timeline(with_on, 0, 1)["media_invariant"] is True and "media_invariant" not in timeline_mod.chunk_timeline(off, 0, 1)
    ai_knobs.set({})
    assert timeline_mod.chunk_plan(build(*healthy), 30)[0]["hash"] == ch_off[0]["hash"]   # off again: the same hash as before this build existed


# ----------------------------------------------------------------------------- check_scenes (the assertion on built scenes)
def test_check_scenes_catches_a_bare_card_a_placeholder_and_the_alt_text():
    plan = plan_of([IMG, beat("b2", "image", {"image_query": "q", "alt": "alt two"}), beat("b3", "map", {"mode": "focus", "focus": ["Peru"]})])
    scenes = [{"id": "b1", "type": "title", "props": {"title": "Satellite view of a large country"}},
              {"id": "b2", "type": "image", "props": {"alt": "alt two"}},
              {"id": "b3", "type": "title", "props": {"title": "Peru"}}]
    codes = {v["id"]: v["code"] for v in mc.check_scenes(scenes, plan)}
    assert codes == {"b1": "bare_card", "b2": "placeholder", "b3": "bare_card"}


def test_a_title_with_a_backdrop_that_says_something_passes():
    plan = plan_of([IMG])
    ok = [{"id": "b1", "type": "title", "props": {"title": "It stretches roughly three thousand kilometres", "backdrop": {"kind": "auto"}}}]
    assert mc.check_scenes(ok, plan) == []
    alt = [{"id": "b1", "type": "title", "props": {"title": "Satellite view of a large country", "backdrop": {"kind": "auto"}}}]
    assert [v["code"] for v in mc.check_scenes(alt, plan)] == ["alt_text"]


def test_a_fallback_title_of_a_map_or_a_collage_is_marked_for_a_backdrop_in_a_real_look_video_only():
    plan = plan_of([beat("b1", "map", {"mode": "focus", "focus": ["Peru"]}), beat("b2", "title", {"title": "Planned as a title"})])
    scenes = [{"id": "b1", "type": "title", "props": {"title": "Peru"}}, {"id": "b2", "type": "title", "props": {"title": "Planned as a title"}}]
    assert mc.mark_fallback_titles(scenes, plan) == 1
    assert scenes[0]["props"]["backdrop"] == {"kind": "auto"} and "backdrop" not in scenes[1]["props"]
    board = plan_of(plan["beats"], look={"applied": "whiteboard"})
    scenes2 = [{"id": "b1", "type": "title", "props": {"title": "Peru"}}]
    assert mc.mark_fallback_titles(scenes2, board) == 0


# ----------------------------------------------------------------------------- the owner's India video
def india():
    return json.load(open(os.path.join(FIX, "india_plan.json")))


def test_the_owners_india_video_lists_the_satellite_scene():
    plan = india()
    infos = timeline_mod.beat_info_from_plan(plan)
    got = mc.check(plan, infos)
    assert [(v["id"], v["type"], v["code"], v["query"]) for v in got] == [("3dedf265", "image", "no_asset", "Indian subcontinent from space")]


def test_missing_assets_asks_storage_once_per_key_and_never_blocks_on_its_own_failure():
    calls = []

    def head(key):
        calls.append(key)
        if key == "boom":
            raise RuntimeError("throttled")
        return None if key == "assets/gone.jpg" else {"ContentLength": 1}

    infos = [info(asset="assets/i.jpg"), info(asset="assets/gone.jpg", gallery=[{"asset": "assets/i.jpg"}]), info(clip_asset="boom"), info(element={"asset": "assets/i.jpg"})]
    assert mc.missing_assets(infos, head) == ["assets/gone.jpg"]
    assert calls.count("assets/i.jpg") == 1 and "boom" in calls   # asked once; an error counts as present


# ----------------------------------------------------------------------------- the knobs
def test_the_knobs_default_to_the_stage_default_and_a_stored_value_wins(monkeypatch):
    for k in ("PLANS_MEDIA_INVARIANT_DEFAULT", "PLANS_TEXT_BACKDROPS_DEFAULT"):
        monkeypatch.delenv(k, raising=False)
    c = plans.clean_config({})
    assert c["media_invariant_on"] is False and c["text_backdrops_on"] is False   # no variable at all: off (production, scripts, tests)
    monkeypatch.setenv("PLANS_MEDIA_INVARIANT_DEFAULT", "1")
    monkeypatch.setenv("PLANS_TEXT_BACKDROPS_DEFAULT", "1")
    c = plans.clean_config({})
    assert c["media_invariant_on"] is True and c["text_backdrops_on"] is True
    c = plans.clean_config({"media_invariant_on": False, "text_backdrops_on": "false"})
    assert c["media_invariant_on"] is False and c["text_backdrops_on"] is False


def test_the_knobs_travel_in_the_request_only_when_on():
    assert ai_knobs.from_config({"media_invariant_on": True, "text_backdrops_on": False}) == {"media_invariant_on": True}
    assert ai_knobs.from_config({"media_invariant_on": "yes"}) == {}   # only a real True switches anything on
    ai_knobs.set({"media_invariant_on": True, "text_backdrops_on": True})
    assert ai_knobs.on("media_invariant_on") and ai_knobs.on("text_backdrops_on")


# ----------------------------------------------------------------------------- the timeline step (moto)
@pytest.fixture
def handler_env(aws, monkeypatch):
    boto3.client("s3", region_name="us-west-2").create_bucket(Bucket="videomk.com", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    monkeypatch.setenv("ASSETS_BUCKET", "videomk.com")
    monkeypatch.setenv("STRETCH_TO_TARGET", "0")
    aws.Table("Videos").put_item(Item={"video_id": "vid1", "user_id": "u1", "status": "ASSETS_CREATION"})
    return aws


def stored_plan(beats, ai=None):
    from engine import awsio
    plan = {**plan_of(beats), **({"ai": ai} if ai else {})}
    for b in plan["beats"]:
        b["media"] = {"duration": 4.0, "audio_key": None, **(b.pop("_media", {}))}
    awsio.put_json("generation/v2/vid1/plan_r1.json", plan)
    return {"video_id": "vid1", "user_id": "u1", "plan_key": "generation/v2/vid1/plan_r1.json", "rev": 1, "mode": "final", "beats": []}


def test_the_timeline_step_fails_fast_when_nothing_can_repair_a_scene_and_records_why(handler_env, monkeypatch):
    from engine import media_repair
    from engine.handlers import timeline_handler
    monkeypatch.setattr(media_repair, "repair", lambda plan, infos, bad: (plan, list(infos), []))
    lost = {**IMG, "_media": {"no_photo": True}}
    state = stored_plan([lost, beat("b2", "title", {"title": "x"})], ai={"media_invariant_on": True})
    with pytest.raises(mc.MediaContractViolation) as e:
        timeline_handler.handler(state, None)
    assert e.value.violations[0]["id"] == "b1"
    row = json.loads(handler_env.Table("Videos").get_item(Key={"video_id": "vid1"})["Item"]["media_stats"])
    assert row["mode"] == "violation" and row["lost"] == 1 and row["violations"] == [{"id": "b1", "type": "image", "code": "no_asset"}]


def test_the_timeline_step_with_the_knob_off_is_unchanged_and_still_records_the_numbers(handler_env):
    from engine.handlers import timeline_handler
    lost = {**IMG, "_media": {"no_photo": True}}
    state = stored_plan([lost, beat("b2", "title", {"title": "x"})])
    out = timeline_handler.handler(state, None)
    assert out["chunks"]
    from engine import awsio
    tl = awsio.get_json(out["timeline_key"])
    assert tl["scenes"][0]["type"] == "title" and "media_invariant" not in tl   # the legacy bare card, with the knob off
    row = json.loads(handler_env.Table("Videos").get_item(Key={"video_id": "vid1"})["Item"]["media_stats"])
    assert (row["planned"], row["found"], row["lost"]) == (1, 0, 1) and "mode" not in row


def test_the_timeline_step_with_the_knob_on_checks_storage_for_every_asset(handler_env):
    from engine import awsio
    from engine.handlers import timeline_handler
    awsio.put_bytes("generation/v2/vid1/assets/i.jpg", b"x", "image/jpeg")
    ok = {**IMG, "_media": {"asset": "generation/v2/vid1/assets/i.jpg"}}
    out = timeline_handler.handler(stored_plan([ok], ai={"media_invariant_on": True}), None)
    assert awsio.get_json(out["timeline_key"])["media_invariant"] is True
    gone = {**IMG, "_media": {"asset": "generation/v2/vid1/assets/gone.jpg"}}
    out = timeline_handler.handler(stored_plan([gone], ai={"media_invariant_on": True}), None)   # S2: repaired, not a placeholder
    tl = awsio.get_json(out["timeline_key"])
    assert tl["scenes"][0]["type"] != "image" and tl["media_contract"]["asset_missing"] == 1
    row = json.loads(handler_env.Table("Videos").get_item(Key={"video_id": "vid1"})["Item"]["media_stats"])
    assert row["mode"] == "enforce" and row["backdropped"] + row["merged"] + row["retyped"] == 1


def test_the_timeline_step_repairs_a_lost_picture_and_records_the_repair(handler_env):
    from engine import awsio
    from engine.handlers import timeline_handler
    lost = {**IMG, "_media": {"no_photo": True, "search": {"att": 3, "src": {"catalog": {"calls": 1, "cands": 3, "best": 0.255, "floor": 0.35, "out": "none"}}}}}
    out = timeline_handler.handler(stored_plan([lost, beat("b2", "title", {"title": "x"})], ai={"media_invariant_on": True}), None)
    tl = awsio.get_json(out["timeline_key"])
    assert tl["media_invariant"] is True and tl["scenes"][0]["type"] in ("map", "title") and mc.check_scenes(tl["scenes"], plan_of([IMG, beat("b2", "title", {"title": "x"})])) == []
    row = json.loads(handler_env.Table("Videos").get_item(Key={"video_id": "vid1"})["Item"]["media_stats"])
    assert (row["planned"], row["found"], row["lost"]) == (1, 0, 1) and row["mode"] == "enforce" and row["retyped"] + row["merged"] + row["backdropped"] == 1
    assert row["catalog_best_of_misses"] == [0.255] and row["actions"][0]["id"] == "b1"
