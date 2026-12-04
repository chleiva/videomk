"""R193 (a clip sits next to the beat that talks about it) and R194 (own media only): deterministic, no model, no network, no stock fetch. docs/OWN_MEDIA_ONLY.md.

The fixture is the saved plan of a QA video made from 6 of the person's own clips at a fun fair (planner v3, web research, so `clip` was not on the scene menu): the model wrote the narration
over stock images that describe the clips, and the rules added the 6 clips as silent beats at the end, then spread them over the first two thirds."""
import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from engine import own_media, plan as plan_mod, timeline as timeline_mod
from engine.v3 import prompts as P
from tests.test_engine_e2e import env as plan_env, start_video   # noqa: F401  (the Plan step against moto, the model stubbed)
from tests.test_hardening import _event, launcher   # noqa: F401  (the launcher against moto, the workflow stubbed)

FIX = json.loads((Path(__file__).parent / "fixtures" / "own_media" / "fun_fair_plan.json").read_text())
ASSETS = FIX["assets"]


def narrated():
    """The plan as the model wrote it: no clip beat at all (it could not choose one), every picture a stock image or a stat."""
    beats = [copy.deepcopy(b) for b in FIX["saved_beats"] if not b.get("silent")]
    for b in beats:
        b.pop("silent", None)
        b.pop("hold", None)
    return {"legit": True, "title": "T", "beats": beats}


def idx(plan, user_clip):
    return next(i for i, b in enumerate(plan["beats"]) if b["scene"]["props"].get("user_clip") == user_clip)


def idx_text(plan, text):
    return next(i for i, b in enumerate(plan["beats"]) if text in b["narration"])


# ------------------------------------------------------------------------------------------------ R193
def test_the_saved_plan_shows_why_the_clip_and_its_narration_were_far_apart():
    saved = FIX["saved_beats"]
    clips = [i for i, b in enumerate(saved) if b["scene"]["type"] == "clip"]
    assert len(clips) == 6 and all(saved[i].get("silent") and saved[i]["narration"] == "" for i in clips)   # every own clip is a silent beat: the rules added them, the model placed none
    v3 = next(i for i in clips if saved[i]["scene"]["props"]["user_clip"] == "V3")
    car = next(i for i, b in enumerate(saved) if "Car number 86" in b["narration"])
    assert car - v3 == 6 and saved[car]["scene"]["type"] == "image"   # the narration of the car came six beats after its clip, over a stock image query


def test_old_spread_put_the_clip_far_from_its_narration_and_the_match_puts_them_together(monkeypatch):
    plan = narrated()
    with monkeypatch.context() as m:
        m.setattr(own_media, "place_with_match", lambda *a, **k: [])   # what the code did before R193
        plan_mod.ensure_video_clips(plan, ASSETS, "9:16", "1080p")
    assert [b["scene"]["props"].get("user_clip") for b in plan["beats"]].index("V3") == 3 and idx_text(plan, "Car number 86") == 9   # R246: the clips keep the order they were attached in (V1, V2, V3...) spread over the first two thirds: V3 at beat 4, its words at beat 10 (the match puts them together below)
    plan = narrated()
    warns = plan_mod.ensure_video_clips(plan, ASSETS, "9:16", "1080p")
    assert any("next to the beat that talks about them" in w for w in warns)
    for clip, text in (("V1", "Gold poles"), ("V2", "wet wander"), ("V3", "Car number 86"), ("V4", "glass cabin"), ("V5", "hood up")):
        assert idx(plan, clip) == idx_text(plan, text) + 1, clip   # the words come first, the footage right after them
    assert idx(plan, "V6") == idx_text(plan, "turquoise train") - 1 and plan["beats"][-1]["id"] == "86772a8c"   # the closing beat stays last: its clip comes just before it
    assert plan["beats"][0]["scene"]["type"] == "stat" and plan_mod.clips_missing(plan, ASSETS) == []


def test_a_clip_that_fits_no_beat_keeps_the_old_place_and_the_closing_beat_stays_last():
    plan = {"legit": True, "title": "T", "beats": [{"id": f"b{i}", "narration": f"A spoken line about topic number {i} here.", "scene": {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}} for i in range(4)]}
    plan_mod.ensure_video_clips(plan, ASSETS[2:3], "9:16", "1080p")
    assert idx(plan, "V3") < len(plan["beats"]) - 1   # no word in common: the rules' own place, before the last third
    close = narrated()
    close["beats"][-1]["narration"] = "The green kiddie car with number 86 ends the day."
    plan_mod.ensure_video_clips(close, ASSETS[2:3], "9:16", "1080p")
    assert close["beats"][-1]["scene"]["type"] == "image" and idx(close, "V3") == len(close["beats"]) - 2


def test_the_menu_keeps_clip_for_the_persons_own_clips_when_there_is_no_stock_footage():
    web = P.Case(clips=False, video_clips=True, photos=False)      # web research (current events): stock footage is off, but their own clips can only be placed as `clip` beats
    assert "clip" in P.allowed_scene_types(web)
    assert "clip" not in P.allowed_scene_types(P.Case(clips=False, video_clips=False))
    assert "clip" in P.allowed_scene_types(P.Case(clips=True))


# ------------------------------------------------------------------------------------------------ R194: the case and the menu
def test_case_own_only_turns_off_stock_pictures_and_keeps_the_persons_own():
    base = dict(minutes=2.0, allow_clips=True, max_images_per_minute=10.0, video_assets=ASSETS)
    normal = P.case_from_v2(options={"aspect": "9:16"}, **base)
    own = P.case_from_v2(options={"aspect": "9:16", "own_media_only": True}, **base)
    assert normal.images and normal.clips and not normal.own_only
    assert own.own_only and not own.images and not own.clips and own.video_clips
    types = P.allowed_scene_types(own)
    assert "clip" in types and "image" not in types and "gallery" not in types and "annotated_image" not in types
    with_photos = P.case_from_v2(options={"own_media_only": True}, photos=[{"id": "P1"}], **base)
    assert "image" in P.allowed_scene_types(with_photos) and "photo_frame" in P.allowed_scene_types(with_photos) and "annotated_image" not in P.allowed_scene_types(with_photos)
    assert not P.case_from_v2(options={"own_media_only": "yes"}, **base).own_only   # only the boolean True counts


# ------------------------------------------------------------------------------------------------ R194: the conversion
def stock_beats():
    return {"legit": True, "title": "T", "beats": [
        {"id": "a", "narration": "Gold poles, spinning lights, and one very serious grip.", "scene": {"type": "image", "props": {"image_query": "child riding fairground carousel", "alt": "Child gripping a gold pole on a carousel", "ken_burns": "in"}}},
        {"id": "b", "narration": "Car number 86 goes full speed ahead!", "scene": {"type": "image", "props": {"image_query": "child green kiddie car ride", "alt": "Child in green car number 86", "ken_burns": "in", "word": "86"}}},
        {"id": "c", "narration": "Footage of something with no match at all here.", "scene": {"type": "clip", "props": {"clip_query": "city traffic night", "alt": "traffic"}}},
        {"id": "d", "narration": "Two famous places side by side tonight.", "scene": {"type": "gallery", "props": {"image_queries": ["big ben", "tower bridge"], "alt": "landmarks"}}},
        {"id": "e", "narration": "Pins on the parts of the ride.", "scene": {"type": "annotated_image", "props": {"image_query": "ferris wheel", "alt": "wheel", "labels": ["cabin", "wheel"]}}},
        {"id": "f", "narration": "A number stays a number.", "scene": {"type": "stat", "props": {"value": "£1", "label": "entry"}}},
    ]}


def test_convert_turns_every_stock_beat_into_the_persons_own_media_and_keeps_the_rest():
    plan = stock_beats()
    warns = own_media.convert(plan, ASSETS, None, aspect="9:16", resolution="1080p")
    sc = [b["scene"] for b in plan["beats"]]
    assert not any(own_media.is_stock(b) for b in plan["beats"])
    assert sc[0]["type"] == "clip" and sc[0]["props"]["user_clip"] == "V1" and "freeze" not in sc[0]["props"]       # the carousel line gets the carousel clip
    assert sc[1]["type"] == "clip" and sc[1]["props"]["user_clip"] == "V3" and sc[1]["props"]["word"] == "86"      # the car line gets the green car clip, the big word is kept
    assert sc[5]["type"] == "stat" and plan["beats"][1]["narration"] == "Car number 86 goes full speed ahead!"    # narration and order are untouched
    assert all(s["props"]["fit"] in ("fill", "fit", "card") for s in sc[:5])
    assert any("own media only: 5 stock picture(s)" in w for w in warns)
    # 5 stock beats, 6 clips: no clip is used twice, so none is shown differently
    ids = [s["props"]["user_clip"] for s in sc[:5]]
    assert len(set(ids)) == 5 and not any(k in s["props"] for s in sc[:5] for k in own_media.CLIP_FX)


def test_a_clip_shown_again_is_a_still_frame_then_a_different_still_then_backwards():
    plan = {"legit": True, "title": "T", "beats": [{"id": f"s{i}", "narration": f"A line number {i} about something else entirely.", "scene": {"type": "image", "props": {"image_query": f"q{i}", "alt": f"a{i}"}}} for i in range(6)]}
    own_media.convert(plan, ASSETS[2:3], None, aspect="9:16", resolution="1080p")   # one clip, six beats
    props = [b["scene"]["props"] for b in plan["beats"]]
    assert all(p["user_clip"] == "V3" for p in props)
    assert "freeze" not in props[0] and props[1]["freeze"] == 1.15 and props[2]["freeze"] == 0.46 and props[3]["freeze"] == 1.84 and props[4]["reverse"] is True and props[5]["reverse"] is True


def test_own_photos_are_used_by_caption_and_with_no_media_the_stock_beats_become_text_cards():
    photos = [{"id": "P1", "caption": "a big ferris wheel lit up at night"}, {"id": "P2", "caption": "hot chocolate with marshmallows"}]
    plan = {"legit": True, "title": "T", "beats": [{"id": "x", "narration": "Hot chocolate with marshmallows warms everyone up.", "scene": {"type": "image", "props": {"image_query": "cocoa", "alt": "cocoa"}}},
                                                   {"id": "y", "narration": "The ferris wheel above the park at night.", "scene": {"type": "gallery", "props": {"image_queries": ["wheel", "park"], "alt": "wheel"}}}]}
    own_media.convert(plan, [], photos)
    assert [b["scene"]["props"]["photo"] for b in plan["beats"]] == ["P2", "P1"] and all(b["scene"]["type"] == "image" for b in plan["beats"])
    bare = stock_beats()
    warns = own_media.convert(bare, [], None)
    assert [b["scene"]["type"] for b in bare["beats"]] == ["title"] * 5 + ["stat"] and "text cards" in warns[0]
    assert own_media.convert({"beats": [{"id": "z", "narration": "x y z w v", "scene": {"type": "bullets", "props": {}}}]}, ASSETS, None) == []


def test_ensure_video_clips_keeps_a_repeated_clip_the_persons_own_only_in_own_media_mode():
    plan = {"legit": True, "title": "T", "beats": [{"id": "u", "narration": "The first time the green car appears now.", "scene": {"type": "clip", "props": {"user_clip": "V3", "alt": "car"}}},
                                                  {"id": "v", "narration": "The green car again, as a still frame.", "scene": {"type": "clip", "props": {"user_clip": "V3", "alt": "car", "freeze": 1.1}}},
                                                  {"id": "w", "narration": "Another line to close the video with.", "scene": {"type": "bullets", "props": {"heading": "H", "items": ["a", "b"]}}}]}
    normal = copy.deepcopy(plan)
    plan_mod.ensure_video_clips(normal, ASSETS[2:3], "9:16", "1080p")
    assert "clip_query" in normal["beats"][1]["scene"]["props"]   # unchanged behaviour: a repeated clip became stock footage
    plan_mod.ensure_video_clips(plan, ASSETS[2:3], "9:16", "1080p", own_media_only=True)
    pr = plan["beats"][1]["scene"]["props"]
    assert pr["user_clip"] == "V3" and pr["freeze"] == 1.1 and "clip_query" not in pr


# ------------------------------------------------------------------------------------------------ the effects, in the plan and in the render
def test_clip_effects_are_sanitised_and_travel_to_the_timeline_without_the_clip_sound():
    p = plan_mod.sanitize_props("clip", {"user_clip": "v3", "alt": "x", "freeze": 99, "start": -2, "reverse": True, "loop": "yes", "junk": 1})
    assert p == {"user_clip": "V3", "fit": "", "alt": "x", "freeze": 20.0, "start": 0.0, "reverse": True}
    assert plan_mod.sanitize_props("clip", {"user_clip": "V3", "alt": "x"}) == {"user_clip": "V3", "fit": "", "alt": "x"}
    plan = {"title": "T", "language": "en", "frame": {}, "beats": [{"id": "b1", "narration": "A line of words about my dog playing.", "scene": {"type": "clip", "props": {"user_clip": "V1", "fit": "fill", "alt": "dog", "freeze": 1.5}}}]}
    info = [{"duration": 4.0, "clip_asset": "generation/v2/v/assets/uclip_V1.mp4", "user_clip": {"fit": "fill", "audio_key": "generation/v2/v/assets/uclip_V1.m4a"}, "words": None, "silent": False, "audio_key": "a"}]
    pr = timeline_mod.build_timeline(plan, info, video_id="v")["scenes"][0]["props"]
    assert pr["freeze"] == 1.5 and pr["user_clip"] is True and "clip_audio" not in pr
    plan["beats"][0]["scene"]["props"].pop("freeze")
    pr2 = timeline_mod.build_timeline(plan, info, video_id="v")["scenes"][0]["props"]
    assert "freeze" not in pr2 and pr2["clip_audio"].endswith("V1.m4a")   # no effect: exactly what it was


def test_clip_frame_index_cut_hold_start_freeze_reverse_and_loop():
    n, fps = 60, 30   # a 2 s clip
    f = lambda props, t: own_media.clip_frame_index(props, t, n, fps)   # noqa: E731
    assert [f({}, t) for t in (0, 0.5, 1.0, 1.99, 2.5, 9)] == [0, 15, 30, 59, 59, 59]               # played once from the start, the last frame held (never looped): as before
    assert f({"freeze": 1.0}, 0) == f({"freeze": 1.0}, 5) == 30 and f({"freeze": 9}, 0) == 59      # a still frame, whatever the scene time
    assert [f({"start": 1.0}, t) for t in (0, 0.5, 3)] == [30, 45, 59]                              # starts at 1 s
    assert [f({"reverse": True}, t) for t in (0, 0.5, 1.99, 4)] == [59, 44, 0, 0]                    # backwards, holds the first frame
    assert [f({"reverse": True, "start": 1.0}, t) for t in (0, 0.5, 4)] == [59, 44, 30]
    assert [f({"loop": True}, t) for t in (0, 1.0, 2.0, 2.5)] == [0, 30, 0, 15]                      # repeats
    assert f({"loop": True, "start": 1.5}, 1.0) == 45 and f({}, -1) == 0 and own_media.clip_frame_index({}, 1.0, 1, 30) == 0


def test_draw_clip_shows_the_frame_the_effects_choose(monkeypatch):
    from PIL import Image
    from engine.scenes import viz_scenes

    class Frames:
        fps = 10

        def __init__(self):
            self.asked = []

        def __len__(self):
            return 20

        def frame(self, i):
            self.asked.append(i)
            return Image.new("RGB", (64, 36), (i * 10 % 256, 0, 0))

    class Cv:
        W, H, ss = 64, 36, 1
        im = Image.new("RGB", (64, 36))

        def text(self, *a, **k):
            pass

    fr = Frames()
    ctx = SimpleNamespace(resolve_clip=lambda key: fr, frame=SimpleNamespace(landscape=True), captions=False)
    monkeypatch.setattr(viz_scenes, "_draw_word", lambda *a, **k: None)
    monkeypatch.setattr(viz_scenes, "_fill", lambda src, w, h, box, ss: src)
    monkeypatch.setattr(viz_scenes, "_scrim", lambda *a, **k: Image.new("L", (64, 4)))
    monkeypatch.setattr(viz_scenes, "clip_is_framed", lambda *a, **k: False)
    for props, lt, want in (({"asset": "k", "user_clip": True, "fit": "fill"}, 0.5, 5), ({"asset": "k", "user_clip": True, "fit": "fill", "freeze": 1.0}, 0.5, 10),
                            ({"asset": "k", "user_clip": True, "fit": "fill", "reverse": True}, 0.5, 14), ({"asset": "k", "alt": "stock"}, 0.5, 5)):
        fr.asked.clear()
        try:
            viz_scenes.draw_clip(Cv, props, lt, 4.0, None, ctx)
        except Exception:   # the drawing after the frame is chosen is not under test
            pass
        assert fr.asked[0] == want, props


# ------------------------------------------------------------------------------------------------ R194: the beat stage searches nothing
def test_no_stock_fetch_of_any_kind_when_the_plan_is_own_media_only(monkeypatch):
    from engine.handlers import beat_handler as bh

    def boom(*a, **k):
        pytest.fail("a stock library was called")
    for mod, names in ((bh.stock, ("scout_reviewed", "fetch_full", "track_download")), (bh.clips, ("scout_with_retry", "scout_own", "scout_montage")), (bh.catalog_pick, ("try_catalog",)),
                       (bh.image_ondemand, ("begin",)), (bh.clip_ondemand, ("begin", "context"))):
        for n in names:
            monkeypatch.setattr(mod, n, boom, raising=False)
    monkeypatch.setattr(bh, "get_secret_param", boom)
    plan = {"own_media_only": True, "frame": {}, "video_assets": [], "media_items": []}
    img = {"id": "i", "narration": "x", "scene": {"type": "image", "props": {"image_query": "a train", "alt": "train"}}}
    assert bh.make_photo(plan, img, "v", "cost_usd") == {"query": "a train", "pick": None, "no_photo": True}
    gal = {"id": "g", "narration": "x", "scene": {"type": "gallery", "props": {"image_queries": ["a", "b"], "alt": "x"}}}
    assert bh.make_gallery(plan, gal, "v", "cost_usd")["no_photo"] is True
    clip = {"id": "c", "narration": "x", "scene": {"type": "clip", "props": {"clip_query": "waves", "alt": "waves"}}}
    assert bh.make_clip(plan, clip, "v", "cost_usd", 3.0)["no_photo"] is True
    lost = {"id": "c2", "narration": "x", "scene": {"type": "clip", "props": {"user_clip": "V1", "alt": "gone"}}}
    assert bh.make_clip(plan, lost, "v", "cost_usd", 3.0)["no_photo"] is True   # an own clip that cannot be read is a text card, not stock footage
    pick = {"id": "p", "pick": "unsplash:abc", "narration": "x", "scene": {"type": "image", "props": {"image_query": "a train", "alt": "train"}}}
    assert bh.make_photo(plan, pick, "v", "cost_usd")["no_photo"] is True   # nor a candidate chosen in the editor
    own = {"id": "o", "narration": "x", "scene": {"type": "image", "props": {"image_query": "mine", "alt": "mine", "photo": "P1"}}}
    mine = bh.make_photo({**plan, "media_items": [{"id": "P1", "key": "generation/v2/v/assets/photo_P1.jpg"}]}, own, "v", "cost_usd")
    assert "no_photo" not in mine and mine["photo"] == "P1"   # the person's own photo is still used (the prefix check needs the video id folder)


def test_stock_elements_are_not_prepared_in_an_own_media_only_plan(monkeypatch):
    from engine.handlers import beat_handler as bh
    plan = {"own_media_only": True, "frame": {}, "beats": [{"id": "e1", "narration": "Pins on the ride.", "scene": {"type": "annotated_image", "props": {"image_query": "wheel", "alt": "wheel", "labels": ["a", "b"]}}}]}
    monkeypatch.setattr(bh.awsio, "get_json", lambda key: plan)
    monkeypatch.setattr(bh, "make_audio", lambda *a, **k: {"duration": 3.0})
    monkeypatch.setattr(bh.making_progress, "record_beat", lambda *a, **k: None)
    monkeypatch.setattr(bh, "make_photo", lambda *a, **k: pytest.fail("the element fetched a stock photograph"))
    out = bh.handler({"video_id": "v", "beat_id": "e1", "plan_key": "k"}, None)
    assert out["media"]["element_failed"] is True


# ------------------------------------------------------------------------------------------------ R194: the request
def test_request_validation_and_resolution_of_the_option():
    import sf_launcher as L
    from common import own_media_only as O
    assert "own_media_only" not in L.validate_options({"prompt": "x"})
    assert L.validate_options({"prompt": "x", "own_media_only": True})["own_media_only"] is True
    assert L.validate_options({"prompt": "x", "own_media_only": False})["own_media_only"] is False
    assert "own_media_only" not in L.validate_options({"prompt": "x", "own_media_only": None})
    for bad in ("true", 1, [], {}):
        with pytest.raises(L.BadRequest):
            L.validate_options({"prompt": "x", "own_media_only": bad})
    assert O.resolve(True, {}, False) is True and O.resolve(False, {"own_media_only_default": True}, True) is False
    assert O.resolve(None, {"own_media_only_default": True}, True) is True and O.resolve(None, {"own_media_only_default": True}, False) is False
    assert O.resolve(None, {}, True) is False and O.resolve(None, None, True) is False   # off unless the person's default (or the stack's) is on


def test_stack_default_needs_the_env_flag_and_own_media(monkeypatch):
    from common import own_media_only as O
    monkeypatch.setenv("OWN_MEDIA_ONLY_DEFAULT", "1")
    assert O.resolve(None, {}, True) is True and O.resolve(None, {}, False) is False and O.resolve(False, {}, True) is False
    monkeypatch.delenv("OWN_MEDIA_ONLY_DEFAULT")
    assert O.resolve(None, {}, True) is False


def test_get_video_shows_own_media_only_only_when_set(monkeypatch, aws):
    import get_video
    monkeypatch.setattr(get_video, "_bucket_region", lambda b: "us-west-2")
    for vid, extra in (("o-on", {"own_media_only": True}), ("o-off", {}), ("o-false", {"own_media_only": False}), ("o-odd", {"own_media_only": "yes"})):
        aws.Table("Videos").put_item(Item={"video_id": vid, "user_id": "u1", "status": "COMPLETE", "title": "T", "video_uri": f"s3://videomk.com/videos/u1/{vid}/r1.mp4", **extra})

    def get(vid):
        r = get_video.handler({"pathParameters": {"user_id": "u1", "video_id": vid}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}, None)
        assert r["statusCode"] == 200
        return json.loads(r["body"])
    assert get("o-on")["own_media_only"] is True
    assert all("own_media_only" not in get(v) for v in ("o-off", "o-false", "o-odd"))


# ------------------------------------------------------------------------------------------------ the planners
def test_v3_assemble_keeps_stock_beats_for_the_conversion_when_own_media_only():
    from engine.v3 import stages
    beats = [{"narration": f"Line number {i} about the park and the lights.", "scene": {"type": "image", "props": {"image_query": f"park lights {i}", "alt": f"park {i}"}}} for i in range(4)]

    def assemble(own):
        run = stages.Run(calls=None, case=P.Case(own_only=own, images=not own), rate=2.0)   # a budget of 2 stock photographs for this minute
        plan, warns, _ = stages.assemble(run, {"title": "T", "voices": {"narrator": {}}}, copy.deepcopy(beats), 1.0)
        return plan, warns
    plan, _ = assemble(True)
    assert [b["scene"]["type"] for b in plan["beats"]] == ["image"] * 4   # all four kept, none turned into a card
    own_media.convert(plan, ASSETS, None, aspect="9:16")
    assert [b["scene"]["type"] for b in plan["beats"]] == ["clip"] * 4 and len({b["scene"]["props"]["user_clip"] for b in plan["beats"]}) == 4
    plan, warns = assemble(False)
    assert [b["scene"]["type"] for b in plan["beats"]] == ["image", "image", "title", "title"]   # not own media only: the budget turns the rest into cards, exactly as before


def _v3(options, assets=ASSETS):
    """engine.v3.director.direct over recorded model answers (tests/v3_replay.py): the writer delivers stock_beats()."""
    from engine import research
    from engine.v3 import director as v3
    from tests import v3_replay
    with pytest.MonkeyPatch.context() as m:
        for k in ("WHITEBOARD", "PRESENTERS"):
            m.setenv(k, "1")
        for k in ("VECTOR_SCENES", "POLYGLOT", "BG_ANIMATED", "BG_LOOPS"):
            m.setenv(k, "0")
        m.setattr(research, "gather_notes", lambda topic, **k: ("", []))
        replay = v3_replay.install(m)
        replay.plan = stock_beats()
        for b in replay.plan["beats"]:
            b["scene"]["props"].pop("ken_burns", None)   # not a field of the v3 props schema (the planner chooses it later)
        return v3.direct("my day at the fair", minutes=1.0, ask_small=lambda s, u, n=120: "", ask_big=lambda s, u, **k: "{}", video_assets=assets, resolution="1080p", language="en", options=options, chat=replay)["plan"]


def test_the_planner_converts_stock_beats_and_stamps_the_plan_only_when_asked():
    p = _v3({"aspect": "9:16", "own_media_only": True})
    assert p["own_media_only"] is True and not any(own_media.is_stock(b) for b in p["beats"]) and plan_mod.clips_missing(p, ASSETS) == []
    q = _v3({"aspect": "9:16"})
    assert "own_media_only" not in q and sum(1 for b in q["beats"] if own_media.is_stock(b)) == 5   # without the option nothing is converted, as before
    assert "own_media_only" not in _v3({"aspect": "9:16", "own_media_only": "true"})


def test_the_plan_step_stamps_the_plan_and_the_item_and_passes_the_option_to_the_director(plan_env, monkeypatch):
    from engine.handlers import plan_handler
    seen = {}
    real = plan_handler.v3_director.direct

    def spy(*a, **k):
        seen["options"] = k.get("options")
        return real(*a, **k)
    monkeypatch.setattr(plan_handler.v3_director, "direct", spy)
    plan_handler.handler({**start_video(plan_env, "own-1"), "own_media_only": True}, None)
    assert seen["options"]["own_media_only"] is True
    from engine import awsio
    item = plan_env.Table("Videos").get_item(Key={"video_id": "own-1"})["Item"]
    plan = awsio.get_json(item["plan_key"])
    assert plan["own_media_only"] is True and item["own_media_only"] is True
    plan_handler.handler(start_video(plan_env, "own-2"), None)
    item2 = plan_env.Table("Videos").get_item(Key={"video_id": "own-2"})["Item"]
    assert "own_media_only" not in item2 and "own_media_only" not in awsio.get_json(item2["plan_key"]) and "own_media_only" not in (seen["options"] or {})


# ------------------------------------------------------------------------------------------------ the launcher
PROMPT = "A short video about my day at the winter fair"


def _post(launcher, **extra):
    return launcher.handler(_event(body={"prompt": PROMPT, "target_minutes": 1, **extra}), None)


def _item_and_input(launcher):
    sent = json.loads(launcher.fake.calls[-1]["input"])
    item = launcher._dynamodb.Table("Videos").get_item(Key={"video_id": sent["video_id"]})["Item"]
    return item, sent, json.loads(item["request_json"])["options"]


def test_the_launcher_carries_the_option_to_the_workflow_the_request_and_the_item(launcher):
    assert _post(launcher, own_media_only=True)["statusCode"] == 202
    item, sent, stored = _item_and_input(launcher)
    assert sent["own_media_only"] is True and stored["own_media_only"] is True and item["own_media_only"] is True   # a retry runs the same request
    assert _post(launcher, prompt=PROMPT + " again please")["statusCode"] == 202
    item, sent, stored = _item_and_input(launcher)
    assert "own_media_only" not in sent and "own_media_only" not in stored and "own_media_only" not in item        # absent: recorded exactly as before
    assert _post(launcher, prompt=PROMPT + " once more", own_media_only=False)["statusCode"] == 202
    item, sent, stored = _item_and_input(launcher)
    assert "own_media_only" not in sent and "own_media_only" not in item
    n = len(launcher.fake.calls)
    bad = _post(launcher, prompt=PROMPT + " and a bad one", own_media_only="yes")
    assert bad["statusCode"] == 400 and "own_media_only" in bad["body"] and len(launcher.fake.calls) == n


def test_the_default_applies_only_with_attached_media_and_never_over_an_explicit_false(launcher, monkeypatch):
    monkeypatch.setenv("OWN_MEDIA_ONLY_DEFAULT", "1")
    monkeypatch.setenv("VIDUP_BUCKET", "vidup-test")

    def bring(user, vid, options, loc, prompt=""):   # the launcher passes the prompt since R380 (commit acd5ccbb, per-video speech hints from the typed prompt)
        options["video_assets"] = [{"id": "V1", "key": "k", "w": 1080, "h": 1920, "duration": 3.0}]
        return None, {}
    assert _post(launcher)["statusCode"] == 202
    assert "own_media_only" not in _item_and_input(launcher)[1]   # nothing attached: the default is not used
    monkeypatch.setattr(launcher, "bring_video_clips", bring)
    ids = ["a" * 32]
    assert _post(launcher, prompt=PROMPT + " with a clip", video_assets=ids)["statusCode"] == 202
    item, sent, stored = _item_and_input(launcher)
    assert sent["own_media_only"] is True and item["own_media_only"] is True and stored["own_media_only"] is True   # a clip is attached and the default is on
    assert _post(launcher, prompt=PROMPT + " with a clip but all stock", video_assets=ids, own_media_only=False)["statusCode"] == 202
    assert "own_media_only" not in _item_and_input(launcher)[1]   # an explicit false wins
    monkeypatch.delenv("OWN_MEDIA_ONLY_DEFAULT")
    monkeypatch.setattr(launcher.treatment_switch, "flags_item", lambda user: {"own_media_only_default": True})
    assert _post(launcher, prompt=PROMPT + " with a clip, person default", video_assets=ids)["statusCode"] == 202
    assert _item_and_input(launcher)[1]["own_media_only"] is True   # the person's own default
