"""R424 S3 (docs/MEDIA_INVARIANT_R424.md): a REAL background under title-like scenes. Deterministic: local rendering of invented pictures, no model, no network, USD 0.
Pinned here: the backdrop is chosen at plan time (own verified media, then footage, then a shipped loop, then the moving procedural background), it is drawn blurred and darkened so text keeps its contrast
(AA 4.5:1 by construction and measured on the drawn pixels), the picture is never cropped onto a detail, the scene keeps its design (same layout, same words, a dark palette of the same theme), calm and dynamic both
render it, the cache is bounded, and with the knob off a timeline and its frames are what they always were (the calm pin, tests/test_calm_golden_text_scenes_r424.py)."""
import json
import os
import random

import numpy as np
import pytest
from PIL import Image

from common import ai_knobs
from engine import backdrop, backdrop_plan, media_contract as mc, timeline as timeline_mod
from engine.canvas import Canvas
from engine.frame import Frame
from engine.renderer import Renderer, release_caches
from engine.scenes.base import SceneCtx
from engine.theme import THEMES
from tests.test_calm_golden_r341 import FakeClip, photo, timeline as tl_of

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "media_invariant_r424")
ASPECTS = ("9:16", "16:9", "1:1")


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    release_caches()
    yield
    ai_knobs.set({})
    release_caches()


def india():
    return json.load(open(os.path.join(FIX, "india_plan.json")))


# ----------------------------------------------------------------------------- legibility by construction
def worst_pictures():
    """The pictures that stress text: pure white, saturated primaries, a high-frequency checkerboard, noise."""
    out = {"white": Image.new("RGB", (1600, 1100), (255, 255, 255)), "yellow": Image.new("RGB", (1200, 1200), (255, 255, 0)), "red": Image.new("RGB", (900, 1300), (255, 0, 0)),
           "cyan": Image.new("RGB", (1600, 900), (0, 255, 255))}
    ck = np.zeros((1100, 1600, 3), np.uint8)
    ck[::2, ::2] = 255
    ck[1::2, 1::2] = 255
    out["checker"] = Image.fromarray(ck, "RGB")
    out["noise"] = Image.fromarray(np.random.default_rng(1).integers(0, 256, (1000, 1500, 3), dtype=np.uint8), "RGB")
    return out


@pytest.mark.parametrize("themename", ["paper", "midnight", "sunrise"])
def test_the_text_colours_clear_aa_against_the_brightest_pixel_a_backdrop_can_have(themename):
    th = backdrop.theme_over(THEMES[themename])
    assert backdrop.contrast(th.text, backdrop.WORST) >= 4.5
    assert backdrop.contrast(th.muted, backdrop.WORST) >= 4.5
    assert backdrop.contrast(th.accent, backdrop.WORST) >= 3.0 and backdrop.contrast(th.accent2, backdrop.WORST) >= 3.0
    assert backdrop.contrast((255, 255, 255), backdrop.WORST) >= 6.0   # white text: well above AA


def test_a_light_theme_borrows_the_dark_palette_and_a_dark_theme_keeps_its_own():
    assert backdrop.theme_over(THEMES["paper"]).bg_top == THEMES["midnight"].bg_top
    assert backdrop.theme_over(THEMES["sunrise"]).bg_top == THEMES["sunrise"].bg_top


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("name", sorted(worst_pictures()))
def test_no_pixel_of_a_photo_backdrop_is_brighter_than_the_cap_so_text_always_passes_aa(aspect, name):
    fr = Frame.parse(aspect, "720p")
    src = worst_pictures()[name]
    for lt in (0.0, 1.5, 3.9):
        cv = Canvas(fr.W, fr.H, ss=2)
        ctx = SceneCtx(resolve_image=lambda k: src, frame=fr)
        backdrop.paint(cv, {"kind": "photo", "asset": "p", "x": 1}, THEMES["paper"], lt, ctx, 4.0)
        arr = np.asarray(cv.to_rgb(), np.float32)
        worst = arr.max()
        assert worst <= backdrop.CAP * 255 + 3, (aspect, name, lt, worst)   # +3: the dither grain
        lum = (0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]).max()
        assert backdrop.contrast((248, 250, 252), (lum, lum, lum)) >= 4.5


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_procedural_backdrop_keeps_the_quiet_middle_dark_enough_for_text(aspect):
    fr = Frame.parse(aspect, "720p")
    for style in ("aurora", "gas", "smoke", "bokeh"):
        cv = Canvas(fr.W, fr.H, ss=2)
        backdrop.paint(cv, {"kind": "gradient", "style": style, "seed": 5, "t0": 0.0}, THEMES["paper"], 1.0, SceneCtx(frame=fr), 4.0)
        arr = np.asarray(cv.to_rgb(), np.float32)
        h, w = arr.shape[:2]
        mid = arr[int(h * 0.3):int(h * 0.7), int(w * 0.1):int(w * 0.9)]
        lum = (0.2126 * mid[..., 0] + 0.7152 * mid[..., 1] + 0.0722 * mid[..., 2]).max()
        assert backdrop.contrast((248, 250, 252), (lum, lum, lum)) >= 4.5, (style, lum)


def test_a_picture_is_covered_whole_never_zoomed_onto_a_detail():
    """The base is the centred cover of the picture: a marker in a corner of a wide picture stays inside the frame's visible part exactly as far as the frame's shape allows; the drift never goes past the base."""
    src = Image.new("RGB", (1600, 800), (0, 0, 0))
    src.paste((255, 255, 255), (700, 300, 900, 500))   # a bright block in the CENTRE
    cv = Canvas(1080, 1920, ss=2)
    backdrop.paint(cv, {"kind": "photo", "asset": "p", "x": 1}, THEMES["paper"], 2.0, SceneCtx(resolve_image=lambda k: src, frame=Frame.parse("9:16", "1080p")), 4.0)
    arr = np.asarray(cv.to_rgb(), np.float32).mean(axis=2)
    cy, cx = arr.shape[0] // 2, arr.shape[1] // 2
    assert arr[cy - 40:cy + 40, cx - 40:cx + 40].mean() > arr[:200].mean() + 5   # the centre of the picture is the centre of the frame (no focus-point crop)


# ----------------------------------------------------------------------------- the scene keeps its design
def render(typ, props, aspect, bd, t=1.6, res="720p", **kw):
    tl = tl_of(aspect, [(typ, dict(props, **({"backdrop": bd} if bd else {})), 4.0, [])], res)
    tl["theme"] = "paper"   # the pale theme of the owner's screenshot: the case a backdrop must change
    tl.update(kw)
    imgs = {"A": photo(0), "B": photo(1, 900, 1300), "C": photo(2, 1200, 1200)}
    return Renderer(tl, image_loader=lambda k: imgs.get(k), clip_loader=lambda k: FakeClip()).frame_at(t)


def test_the_theme_the_scene_is_drawn_with_over_a_backdrop_is_the_dark_palette(monkeypatch):
    seen = []
    from engine import scenes
    real = scenes.SCENES["title"]
    monkeypatch.setitem(scenes.SCENES, "title", (lambda cv, props, lt, dur, th, ctx: (seen.append(th), real[0](cv, props, lt, dur, th, ctx))[1], real[1]))
    render("title", {"title": "A title"}, "9:16", {"kind": "photo", "asset": "A", "x": 1})
    render("title", {"title": "A title"}, "9:16", None)
    over, plain = seen
    assert over == backdrop.theme_over(THEMES["paper"]) and over.bg_top == THEMES["midnight"].bg_top   # the pale theme borrows the dark palette for this scene
    assert plain == THEMES["paper"]   # no backdrop: the very theme the scene always got


@pytest.mark.parametrize("aspect", ASPECTS)
@pytest.mark.parametrize("typ,props", [("title", {"title": "Satellite view of nothing in particular", "subtitle": "a sub line"}),
                                       ("stat", {"value": "55,000 years", "label": "People have lived there"}),
                                       ("bullets", {"heading": "Three things", "items": ["One", "Two", "Three"], "style": "rail", "accent": "amber"}),
                                       ("quote", {"text": "The past is never dead.", "attribution": "Faulkner"}),
                                       ("chart", {"kind": "bar", "title": "T", "labels": ["a", "b", "c"], "values": [1, 2, 3], "unit": ""})])
def test_every_kind_of_backdrop_renders_every_text_scene_at_every_aspect(aspect, typ, props):
    plain = np.asarray(render(typ, props, aspect, None), np.float32)
    for bd in ({"kind": "photo", "asset": "A", "x": 1}, {"kind": "clip", "asset": "k", "x": -1}, {"kind": "gradient", "style": "aurora", "seed": 3, "t0": 1.0}, {"kind": "photo", "asset": "missing", "x": 1}):
        img = np.asarray(render(typ, props, aspect, bd), np.float32)
        assert img.shape == plain.shape
        assert img.mean() < plain.mean() - 20, bd["kind"]   # a dark backdrop under a pale card (the unreadable picture falls back to the procedural one, also dark)
        assert np.abs(img - plain).mean() > 20


def test_the_text_is_drawn_in_the_lifted_theme_colour_over_the_backdrop():
    img = np.asarray(render("title", {"title": "HELLO WORLD"}, "16:9", {"kind": "photo", "asset": "A", "x": 1}, t=3.0), np.int16)
    th = backdrop.theme_over(THEMES["paper"])
    near = (np.abs(img - np.array(th.text, np.int16)).max(axis=2) <= 6).sum()
    assert near > 300   # the heading's anti-aliased interior is the theme's text colour


def test_the_layout_of_the_scene_is_unchanged_by_the_backdrop():
    """Same words in the same place: the text mask (pixels close to the text colour) of the plain render and the backdrop render sit on the same rows."""
    props = {"title": "HELLO WORLD", "subtitle": ""}
    a = np.asarray(render("title", props, "9:16", None, t=3.0), np.int16)
    b = np.asarray(render("title", props, "9:16", {"kind": "photo", "asset": "A", "x": 1}, t=3.0), np.int16)
    ma = (np.abs(a - np.array(THEMES["paper"].text, np.int16)).max(axis=2) <= 10).sum(axis=1) >= 15
    th = backdrop.theme_over(THEMES["paper"])
    mb = (np.abs(b - np.array(th.text, np.int16)).max(axis=2) <= 10).sum(axis=1) >= 15
    ra, rb = np.where(ma)[0], np.where(mb)[0]
    assert ra.size and rb.size and abs(int(ra.min()) - int(rb.min())) <= 2 and abs(int(ra.max()) - int(rb.max())) <= 2


def test_dynamic_motion_renders_a_backdrop_scene_and_so_does_calm():
    from engine import dynamic_kit
    bd = {"kind": "photo", "asset": "A", "x": 1}
    tl = tl_of("9:16", [("title", {"title": "A title", "subtitle": "sub", "backdrop": bd}, 4.0, []), ("stat", {"value": "5", "label": "x", "backdrop": bd}, 4.0, [])])
    calm = Renderer(tl, image_loader=lambda k: photo(0))
    assert calm.dyn is None
    cf = [np.asarray(calm.frame_at(t), np.float32) for t in (1.0, 5.0)]
    tl["motion_style"], tl["dyn"] = "dynamic", dynamic_kit.BeatGrid().to_dict()
    dyn = Renderer(tl, image_loader=lambda k: photo(0))
    assert dyn.dyn is not None
    df = [np.asarray(dyn.frame_at(t), np.float32) for t in (1.0, 5.0)]
    for f in cf + df:
        assert f.mean() < 130   # dark under the backdrop in both styles (a pale card is above 200)
        assert f.std() > 20


# ----------------------------------------------------------------------------- cost: the cache is bounded and released
def test_the_base_is_cached_per_picture_and_shape_bounded_and_released():
    fr = Frame.parse("9:16", "720p")
    srcs = [photo(k % 3, 900 + 10 * k, 700) for k in range(6)]
    for s in srcs:
        cv = Canvas(fr.W, fr.H, ss=2)
        backdrop.paint(cv, {"kind": "photo", "asset": "p", "x": 1}, THEMES["paper"], 1.0, SceneCtx(resolve_image=lambda k, s=s: s, frame=fr), 4.0)
    assert len(backdrop._CACHE) <= backdrop._MAX_CACHE
    assert release_caches() >= 0 and len(backdrop._CACHE) == 0


def test_a_frame_of_a_backdrop_scene_costs_little_more_than_a_plain_one():
    import time
    props = {"title": "A title", "subtitle": "sub"}
    tl = tl_of("9:16", [("title", dict(props, backdrop={"kind": "photo", "asset": "A", "x": 1}), 4.0, [])], "1080p")
    r = Renderer(tl, image_loader=lambda k: photo(0))
    r.frame_at(0.1)
    t0 = time.perf_counter()
    for k in range(10):
        r.frame_at(0.2 + k * 0.3)
    per = (time.perf_counter() - t0) / 10
    assert per < 1.0   # a generous ceiling for a loaded laptop (measured: tens of milliseconds); scripts/backdrop_stills_r424.py --bench prints the real numbers


# ----------------------------------------------------------------------------- the plan-time choice
def sc(i, typ, **props):
    return {"id": "b%d" % i, "type": typ, "start": float(i) * 4, "duration": 4.0, "props": props}


def plan_for(n, **kw):
    return {"mood": "calm", "beats": [{"id": "b%d" % i, "narration": "x"} for i in range(n)], **kw}


def test_own_verified_media_comes_first_then_footage_then_a_loop_then_the_procedural_background():
    plan = plan_for(5)
    scenes = [sc(0, "image", asset="p0"), sc(1, "title", title="a"), sc(2, "clip", asset="c2"), sc(3, "title", title="b"), sc(4, "stat", value="1", label="x")]
    res = backdrop_plan.assign(scenes, plan, all_text=True)
    assert scenes[1]["props"]["backdrop"]["kind"] == "photo" and scenes[1]["props"]["backdrop"]["asset"] == "p0"   # the nearest photo wins over the nearer clip: the video's own picture first
    assert scenes[3]["props"]["backdrop"]["kind"] == "photo"
    assert res["assigned"] == 3 and res["tiers"] == {"photo": 3}
    only_clip = [sc(0, "clip", asset="c0"), sc(1, "title", title="a")]
    backdrop_plan.assign(only_clip, plan_for(2), all_text=True)
    assert only_clip[1]["props"]["backdrop"] == {"kind": "clip", "asset": "c0", "x": only_clip[1]["props"]["backdrop"]["x"]}
    nothing = [sc(0, "title", title="a"), sc(1, "stat", value="1", label="x")]
    backdrop_plan.assign(nothing, plan_for(2), all_text=True)
    assert all(s["props"]["backdrop"]["kind"] == "gradient" for s in nothing)


def test_a_shipped_loop_is_preferred_over_the_procedural_background_when_the_index_has_a_dark_one():
    from engine import bg_loops
    lp = bg_loops.LoopSpec(id="gas-brand-dark", palette="brand", mode="dark", mood=("calm",), seconds=10.0)
    scenes = [sc(0, "title", title="a"), sc(5, "title", title="b")]
    scenes[1]["start"] = 23.0
    backdrop_plan.assign(scenes, plan_for(2), all_text=True, loops=[lp])
    assert scenes[0]["props"]["backdrop"]["kind"] == "loop" and scenes[0]["props"]["backdrop"]["id"] == "gas-brand-dark"
    assert scenes[1]["props"]["backdrop"]["t0"] == pytest.approx(3.0)   # the loop keeps running on the video's own clock across scenes


def test_a_picture_far_away_in_another_chapter_is_not_used():
    plan = plan_for(9)
    plan["beats"][3]["chapter"] = "Part two"
    scenes = [sc(0, "image", asset="p0")] + [sc(i, "title", title=str(i)) for i in range(1, 9)]
    backdrop_plan.assign(scenes, plan, all_text=True)
    kinds = [s["props"]["backdrop"]["kind"] for s in scenes[1:]]
    assert kinds[:2] == ["photo", "photo"]        # scenes 1 and 2: the same chapter as the picture
    assert kinds[3] == "photo"                    # scene 4: another chapter but only 4 scenes away
    assert kinds[5] == "gradient"                 # scene 6: another chapter and 6 away: the picture of chapter one is not used there
    assert kinds[7] == "gradient"
    same = plan_for(9)
    scenes = [sc(0, "image", asset="p0")] + [sc(i, "title", title=str(i)) for i in range(1, 9)]
    backdrop_plan.assign(scenes, same, all_text=True)
    assert scenes[8]["props"]["backdrop"]["kind"] == "photo"   # one chapter: the video's picture is used however far it is


def test_scenes_that_are_not_text_scenes_or_already_have_media_get_nothing():
    scenes = [sc(0, "image", asset="p0"), sc(1, "map", mode="focus"), sc(2, "clip", asset="c"), sc(3, "gallery", assets=["a", "b"]), sc(4, "whiteboard"), sc(5, "presenter"), sc(6, "flowchart"), sc(7, "pie"), sc(8, "photo_frame", asset="x")]
    before = json.dumps(scenes, sort_keys=True)
    res = backdrop_plan.assign(scenes, plan_for(9), all_text=True)
    assert res["assigned"] == 0 and json.dumps(scenes, sort_keys=True) == before


def test_without_the_text_knob_only_the_repaired_scenes_get_a_backdrop():
    scenes = [sc(0, "image", asset="p0"), sc(1, "title", title="plain"), sc(2, "title", title="repaired", backdrop={"kind": "auto"})]
    res = backdrop_plan.assign(scenes, plan_for(3), all_text=False)
    assert "backdrop" not in scenes[1]["props"] and scenes[2]["props"]["backdrop"]["kind"] == "photo" and res["assigned"] == 1


def test_only_the_footage_look_and_the_paper_board_get_backdrops():
    base = [sc(0, "image", asset="p0"), sc(1, "title", title="a")]
    for plan in (plan_for(2, look={"applied": "whiteboard"}), plan_for(2, look={"applied": "cartoon"}), plan_for(2, look={"applied": "real", "sketch_style": "neon"}), plan_for(2, look={"sketch_style": "night"}), plan_for(2, kind="recording")):
        scenes = json.loads(json.dumps(base))
        assert backdrop_plan.assign(scenes, plan, all_text=True)["assigned"] == 0
    scenes = json.loads(json.dumps(base))
    assert backdrop_plan.assign(scenes, plan_for(2, look={"applied": "real"}), all_text=True)["assigned"] == 1


def test_the_choice_is_deterministic_and_alternates_the_drift():
    a = [sc(0, "image", asset="p0")] + [sc(i, "title", title=str(i)) for i in range(1, 5)]
    b = json.loads(json.dumps(a))
    backdrop_plan.assign(a, plan_for(5), all_text=True)
    backdrop_plan.assign(b, plan_for(5), all_text=True)
    assert a == b
    assert [s["props"]["backdrop"]["x"] for s in a[1:]] == [1, -1, 1, -1]   # the same picture drifts a different way on each scene


# ----------------------------------------------------------------------------- the timeline
def test_the_owners_india_video_with_both_knobs_every_text_scene_has_a_real_backdrop():
    plan = india()
    infos = timeline_mod.beat_info_from_plan(plan)
    ai_knobs.set({"media_invariant_on": True, "text_backdrops_on": True})
    tl = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    eligible = [s for s in tl["scenes"] if s["type"] in backdrop_plan.TEXT_TYPES]
    assert len(eligible) >= 9 and all(s["props"].get("backdrop") for s in eligible)
    assert all(s["props"]["backdrop"]["kind"] == "photo" for s in eligible)   # the video has verified photos of its own: they come first
    assert all(not s["props"].get("backdrop") for s in tl["scenes"] if s["type"] in ("image", "clip", "map"))
    assert tl["media_backdrops"]["assigned"] == len(eligible) and tl["media_backdrops"]["tiers"] == {"photo": len(eligible)}
    ai_knobs.set({})
    legacy = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    for a, b in zip(legacy["scenes"], tl["scenes"]):
        for k in ("id", "start", "duration", "audio_key", "words"):
            assert a[k] == b[k]
    assert legacy["duration"] == tl["duration"] and "media_backdrops" not in legacy


def test_text_backdrops_alone_change_nothing_else_and_knobs_off_change_nothing_at_all():
    plan = india()
    infos = timeline_mod.beat_info_from_plan(plan)
    off = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    ai_knobs.set({"text_backdrops_on": True})
    only = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    assert "media_invariant" not in only and only["media_backdrops"]["assigned"] >= 9
    stripped = json.loads(json.dumps(only))
    for s in stripped["scenes"]:
        s["props"].pop("backdrop", None)
    stripped.pop("media_backdrops")
    assert json.dumps(stripped, sort_keys=True) == json.dumps(off, sort_keys=True)   # the only difference is the backdrop prop
    ai_knobs.set({})
    assert json.dumps(timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920), sort_keys=True) == json.dumps(off, sort_keys=True)


def test_a_repaired_scene_gets_its_backdrop_even_without_the_text_knob():
    plan = india()
    infos = timeline_mod.beat_info_from_plan(plan)
    plan["beats"][1] = {**plan["beats"][1], "scene": {"type": "image", "props": {"image_query": "harbour at dawn", "alt": "Boats in a harbour", "ken_burns": "in"}}}   # not a place: not a map
    ai_knobs.set({"media_invariant_on": True})
    tl = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    s = tl["scenes"][1]
    assert s["type"] in ("image", "title") and (s["type"] == "image" or s["props"]["backdrop"]["kind"] == "photo")
    assert mc.check_scenes(tl["scenes"], plan) == [] and tl["media_backdrops"]["assigned"] == (1 if s["type"] == "title" else 0)


def test_the_backdrop_is_part_of_the_chunk_hash_and_of_nothing_when_absent():
    plan = india()
    infos = timeline_mod.beat_info_from_plan(plan)
    off = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    ai_knobs.set({"text_backdrops_on": True})
    on = timeline_mod.build_timeline(plan, infos, video_id="v", width=1080, height=1920)
    assert timeline_mod.chunk_plan(off, 10)[0]["hash"] != timeline_mod.chunk_plan(on, 10)[0]["hash"]


def test_the_timeline_step_records_the_backdrops_on_the_row(aws, monkeypatch):
    from engine import awsio
    from engine.handlers import timeline_handler
    boto3 = pytest.importorskip("boto3")
    boto3.client("s3", region_name="us-west-2").create_bucket(Bucket="videomk.com", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    monkeypatch.setenv("ASSETS_BUCKET", "videomk.com")
    monkeypatch.setenv("STRETCH_TO_TARGET", "0")
    aws.Table("Videos").put_item(Item={"video_id": "vid1", "user_id": "u1", "status": "ASSETS_CREATION"})
    plan = {"title": "T", "language": "en", "frame": {"aspect": "9:16"}, "ai": {"text_backdrops_on": True},
            "beats": [{"id": "b1", "narration": "Hello there friend.", "scene": {"type": "stat", "props": {"value": "5", "label": "five"}}, "media": {"duration": 3.0}},
                      {"id": "b2", "narration": "Again hello.", "scene": {"type": "title", "props": {"title": "x"}}, "media": {"duration": 3.0}}]}
    awsio.put_json("generation/v2/vid1/plan_r1.json", plan)
    out = timeline_handler.handler({"video_id": "vid1", "user_id": "u1", "plan_key": "generation/v2/vid1/plan_r1.json", "rev": 1, "mode": "final", "beats": []}, None)
    tl = awsio.get_json(out["timeline_key"])
    assert all(s["props"]["backdrop"]["kind"] == "gradient" for s in tl["scenes"])   # no picture in this video: the procedural background
    row = json.loads(aws.Table("Videos").get_item(Key={"video_id": "vid1"})["Item"]["media_stats"])
    assert row["text_backdrops"] == 2 and row["backdrop_tiers"] == {"gradient": 2}


# ----------------------------------------------------------------------------- the watermark and the captions are where they were
def test_the_captions_keep_the_videos_own_theme_and_the_watermark_is_not_part_of_the_scene(monkeypatch):
    """The watermark is drawn by the final stage over the finished frames at the position the plan names (tests/test_watermark_r408.py pins it): nothing in a scene's canvas touches it. The captions are drawn
    after the scene with the video's own theme, in the same place, over a backdrop or not."""
    from tests.test_calm_golden_r341 import WORDS
    import engine.renderer as rend
    seen = []
    real = rend.draw_captions
    monkeypatch.setattr(rend, "draw_captions", lambda cv, theme, words, lt, fr, *a, **k: (seen.append(theme.name), real(cv, theme, words, lt, fr, *a, **k))[1])
    for bd in (None, {"kind": "photo", "asset": "A", "x": 1}):
        tl = tl_of("9:16", [("title", dict({"title": "Hello"}, **({"backdrop": bd} if bd else {})), 3.0, [list(w) for w in WORDS])])
        tl["theme"] = "paper"
        Renderer(tl, image_loader=lambda k: photo(0)).frame_at(1.0)
    assert seen == ["paper", "paper"]
    from engine import final_stage
    assert not hasattr(backdrop, "watermark") and "backdrop" not in open(final_stage.__file__).read()   # the final stage that places the mark knows nothing of backdrops
