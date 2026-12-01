"""R246, slice M0 of docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md section 7 (docs/MEDIA_ANY_LOOK_M0_2026-11-30.md): the person's own photos and videos work in ANY look.

Deterministic: no model, no network, USD 0.00. Covers (1) the look gate (a chosen look is kept with media attached, auto keeps the photo story, a deck still decides, the capabilities flag),
(2) the media-slot registry and the one generic fill (the six types that always honoured `media` unchanged), (3) the cartoon board showing a photo or a video moment (geometry guards in the
four shapes for every stage backdrop and cast size, size guard, counting guards, fit, no text in the slot, drawn before every figure), (4) the sound rule and the plan-level rules, (5) the planner
end to end on recorded answers, also on the saved Mattia plan (the R184 failure must not come back).
"""
import copy
import json
import os
from types import SimpleNamespace

import numpy as np
import pytest

import capabilities_api   # noqa: F401  (imported so a broken import of the capabilities Lambda fails here)
import sf_launcher
from common import look_choice as lc, looks
from engine import art_direction as ad, awsio, media_plan, own_media, plan as plan_mod, research, researcher, stage_plan as sp, stand_zone as sz
from engine.frame import Frame
from engine.scenes import ELEMENTS, media_slot as MS
from engine.scenes.elements import presenter as pe
from engine.timeline import build_timeline
from engine.v3 import director as v3, prompts as P
from engine.v3.prompts import menu as menu_mod
from tests import test_v3_director as TD
from tests.element_utils import render
from tests.test_clip_led_planning import FIXTURE as MATTIA, SEEN as MATTIA_CLIPS

ALL_ON = {"cartoon": True, "whiteboard": True, "bg_animated": True, "bg_loops": True, "presenters": True}
PHOTOS = [{"id": f"P{i}", "key": f"generation/v2/vid/assets/p{i}.jpg", "w": 800, "h": 1000, "orientation": "portrait", "caption": "winter fair"} for i in range(1, 7)]
SHAPES = ("16:9", "9:16", "1:1", "4:5")
CAST4 = ["fox", "bear", "owl", "cat"]
PLANS = sp._data()["plans"]


@pytest.fixture(autouse=True)
def stage(monkeypatch):
    for k in ("WHITEBOARD", "PRESENTERS"):
        monkeypatch.setenv(k, "1")
    for k in ("VECTOR_SCENES", "POLYGLOT", "BG_ANIMATED", "BG_LOOPS"):
        monkeypatch.setenv(k, "0")
    from engine.whiteboard import library as wb_library
    monkeypatch.setattr(wb_library, "search", lambda name, k=1: [])
    real = research.gather_notes
    yield
    research.gather_notes = real


# ============================================================================= 1. the look gate
@pytest.mark.parametrize("look", ["real", "whiteboard", "cartoon"])
@pytest.mark.parametrize("media", ["photos", "clips", "both"])
def test_a_chosen_look_is_kept_with_photos_with_clips_and_with_both(look, media):
    n = {"photos": 6, "clips": 3, "both": 9}[media]
    r = lc.resolve({"look": look}, "en", media_count=n, f=ALL_ON)
    assert (r["applied"], r["reason"], r["enforced"], r["note"]) == (look, None, True, None) and r["recipe"] == lc.recipe(look, [], [])
    photos = PHOTOS if media in ("photos", "both") else None
    clips = [{"id": "V1"}] if media in ("clips", "both") else None
    d = ad.decide("My trip", options={"look": look}, skill_ids=["photo-memories"], photos=(photos or []) + (clips or []) or None)   # the director hands the engine photos or clips as one list
    assert d.look == {"real": "real", "whiteboard": "whiteboard", "cartoon": "cartoon"}[look] and d.chosen == look and d.reason is None


def test_the_look_the_person_wrote_in_words_is_kept_with_media_and_a_deck_still_decides():
    """R323: the look asked for in WORDS is the whiteboard (or real) only; the cartoon look is kept with media when it was selected in the form (`style`, `look`, a character)."""
    prompt = "Cartoon friends watch my trip videos on a big screen and comment"
    d = ad.decide(prompt, photos=[{"id": "V1"}, {"id": "V2"}], skill_ids=["photo-memories"])
    assert (d.recipe, d.look, d.by, d.reason) == ("footage", "real", "auto", None)                       # in words: the normal video of the person's media
    d = ad.decide(prompt, options={"style": "cartoon"}, photos=[{"id": "V1"}, {"id": "V2"}], skill_ids=["photo-memories"])
    assert d.look == "cartoon" and d.by == "you" and d.reason is None
    assert looks.resolve("My trip as a cartoon", media_count=5, f=ALL_ON)["style"] == "auto"
    assert looks.resolve("My trip", "cartoon", media_count=5, f=ALL_ON)["style"] == "cartoon"
    assert looks.resolve("My trip", "cartoon", media_count=5, f=ALL_ON)["note"] is None
    assert looks.resolve("My trip as a whiteboard video", media_count=5, f=ALL_ON)["style"] == "whiteboard"
    assert looks.resolve("My trip explained by a fox", media_count=5, f=ALL_ON)["presenter"] is False
    assert looks.resolve("My trip", media_count=5, f=ALL_ON, presenter="fox")["presenter"] is True
    deck = looks.resolve("My slides", "cartoon", media_count=0, deck=True, f=ALL_ON)
    assert deck["style"] == "auto" and deck["adapted"] == ["cartoon"] and deck["note"]
    assert lc.resolve({"look": "cartoon"}, "en", deck=True, f=ALL_ON)["reason"] == "deck"
    assert ad.decide("Q3", options={"look": "cartoon", "deck": "d1"}, photos=PHOTOS).reason == "deck"


def test_auto_with_media_keeps_the_photo_story_and_a_plain_request_stays_real():
    """The auto rule (docs/MEDIA_ANY_LOOK_M0): with no look asked, own photos or clips give the real look (the photo story); only words or a choice change it."""
    for text in ("Tell the story of my trip", "Explain how volcanoes work", "Mi viaje a Lisboa"):
        d = ad.decide(text, photos=PHOTOS, skill_ids=["photo-memories", "kids-family"], minutes=1.0)
        assert (d.recipe, d.look, d.by, d.reason) == ("footage", "real", "auto", None) and d.why == "Made from your own photos."
    assert lc.resolve({}, "en", media_count=5, f=ALL_ON) is None                                          # nothing chosen: nothing said
    assert ad.decide("x", options={"look": "real"}, photos=PHOTOS).recipe == "footage"


def test_a_cartoon_wish_by_words_stays_real_and_a_selected_cartoon_is_kept_with_the_photo_guide():
    news = ad.decide("Today's headlines as cartoons", skill_ids=["news-explainer"], research_mode="web", photos=PHOTOS)
    assert news.recipe == "footage" and news.reason is None and news.by == "auto"                        # R323: nothing was selected, so nothing was adapted
    own = ad.decide("My trip as cartoons", skill_ids=["photo-memories"], research_mode="encyclopedia", photos=PHOTOS)
    assert own.look == "real" and own.reason is None                                                     # R323: words alone
    own = ad.decide("My trip", options={"style": "cartoon"}, skill_ids=["photo-memories"], research_mode="encyclopedia", photos=PHOTOS)
    assert own.look == "cartoon" and own.reason is None                                                  # selected: kept (the photo guide is not a serious kind of video)


def test_capabilities_say_the_looks_stay_selectable_with_media_in_one_named_flag():
    assert lc.CAP_FLAG_LOOKS_WITH_MEDIA == "looks_with_media"
    caps = lc.capabilities("en", [], f=ALL_ON)
    assert caps["looks_with_media"] is True and caps[lc.CAP_FLAG_LOOKS_WITH_MEDIA] is True
    tiles = {t["id"]: t for t in caps["look"]["options"]}
    assert all(t["with_photos"] for t in tiles.values())                                                   # released apps that read the per-tile flag stop hiding tiles
    assert tiles["real"]["with_deck"] and tiles["auto"]["with_deck"] and not tiles["cartoon"]["with_deck"] and not tiles["whiteboard"]["with_deck"]
    assert json.loads(json.dumps(caps))["looks_with_media"] is True
    src = open(os.path.join(os.path.dirname(capabilities_api.__file__), "capabilities_api.py"), encoding="utf-8").read()
    assert 'body["looks"].update(look_choice.capabilities(' in src                                          # where the flag reaches `capabilities.looks`


def test_the_launcher_and_the_brief_answer_keep_the_chosen_look_with_media(monkeypatch):
    for k in ("WHITEBOARD", "PRESENTERS", "VECTOR_SCENES"):
        monkeypatch.setenv(k, "1")
    n = sf_launcher.look_note("My trip", {"look": "cartoon", "cast": ["fox", "bear"], "media": ["a", "b"], "library_media": [{"id": "x"}]}, "en")
    assert n["look"]["applied"] == "cartoon" and n["look"]["reason"] is None and "note" not in n
    n = sf_launcher.look_note("My trip", {"look": "whiteboard", "media": ["a"], "deck": "d1"}, "en")
    assert n["look"]["applied"] == "real" and n["look"]["reason"] == "deck"
    import video_brief
    b = video_brief._look("My trip", {"look": "cartoon"}, 4, "en")
    assert b["look"]["applied"] == "cartoon" and b["look"]["enforced"] is True and "note" not in b


def test_the_request_check_prompt_no_longer_says_characters_are_not_for_own_photos():
    text = looks.prompt_block(ALL_ON)
    assert "not for serious news" in text and "own photos and videos on their board" in text and "or the person's own photos)" not in text


# ============================================================================= 2. the slot registry and the one generic fill
def _legacy_overlay(photo_ids, asset_ids, beat, stype, props):
    """The code `engine.v3.stages.overlay_media` had before R246, kept here verbatim as the reference for the six types that always honoured `media`."""
    ids = [str(x).strip().upper() for x in (beat.get("media") or [])]
    if not ids:
        return props
    props = dict(props)
    photos = [x for x in ids if x in photo_ids]
    clips = [x for x in ids if x in asset_ids]
    if stype == "image" and photos:
        props["photo"] = photos[0]
    elif stype == "gallery" and photos:
        props["photos"] = photos[:6]
    elif stype == "clip" and clips:
        props["user_clip"] = clips[0]
        props.setdefault("fit", "")
    elif stype in ("photo_frame", "chapter_card") and photos:
        props["photo"] = photos[0]
    elif stype == "photo_collage" and photos:
        props["photos"] = photos
    return props


LEGACY = ("image", "gallery", "clip", "photo_frame", "chapter_card", "photo_collage")
ID_SETS = [[], ["P1"], ["p1", " P2 "], [f"P{i}" for i in range(1, 9)], ["V1"], ["V1", "V2"], ["P1", "V1"], ["V1", "P2", "P3"], ["P9", "V9"], ["P1", "P1", "P2"], ["V2", "V2"], ["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P1"]]
PIDS = [f"P{i}" for i in range(1, 9)]
VIDS = ["V1", "V2", "V3"]


@pytest.mark.parametrize("stype", LEGACY)
@pytest.mark.parametrize("ids", ID_SETS)
@pytest.mark.parametrize("base", [{}, {"alt": "x", "fit": "fill"}, {"photo": "P3", "photos": ["P2"]}])
def test_the_generic_fill_gives_the_six_legacy_types_exactly_what_they_got_before(stype, ids, base):
    beat = {"media": ids}
    expect = _legacy_overlay(PIDS, VIDS, beat, stype, dict(base))
    got = MS.fill(stype, dict(base), [str(x).strip().upper() for x in ids], PIDS, VIDS)
    assert got == expect


def test_overlay_media_of_the_planner_is_the_generic_fill_and_changes_nothing_for_other_types():
    from engine.v3 import stages
    run = SimpleNamespace(photo_ids=PIDS, asset_ids=VIDS)
    for stype in ("title", "bullets", "chart", "timeline", "map", "whiteboard", "vector_scene"):
        assert stages.overlay_media(run, {"media": ["P1", "V1"]}, stype, {"a": 1}) == {"a": 1}                # no slot: the ids are ignored, as before
    assert stages.overlay_media(run, {"media": ["P1"]}, "image", {"image_query": "x"}) == {"image_query": "x", "photo": "P1"}
    assert stages.overlay_media(run, {}, "image", {"image_query": "x"}) == {"image_query": "x"}
    assert stages.overlay_media(run, {"media": ["V2", "P1"]}, "presenter", {"heading": "H"}) == {"heading": "H", "user_clip": "V2", "photos": ["P1"]}   # a moment and photos both placed in the slots; the scene's own sanitizer lets the video win


def test_every_element_that_shows_the_persons_media_declares_its_slots_and_the_types_without_one_do_not():
    declared = {n for n in list(ELEMENTS) + ["image", "gallery", "clip"] if MS.slots_for(n) is not None}
    assert declared == {"image", "gallery", "clip", "photo_frame", "chapter_card", "photo_collage", "presenter"}
    assert MS.slots_for("presenter").kinds == ("photo", "video") and MS.slots_for("clip").kinds == ("video",) and MS.slots_for("image").kinds == ("photo",)
    assert all(ELEMENTS[n].media is MS.slots_for(n) for n in ("photo_frame", "chapter_card", "photo_collage", "presenter"))
    assert MS.slots_for("title") is None and MS.slots_for("no_such_type") is None


def test_the_generic_fill_places_each_id_in_the_first_slot_that_takes_its_kind_and_has_room():
    two = MS.MediaSlots((MS.SlotSpec({"photo": "a", "video": "v1"}), MS.SlotSpec({"photo": "b"})))
    MS.PLAIN["_two"] = two
    try:
        assert MS.fill("_two", {}, ["P1", "P2", "P3"], PIDS, VIDS) == {"a": "P1", "b": "P2"}
        assert MS.fill("_two", {}, ["V1", "P1", "V2"], PIDS, VIDS) == {"v1": "V1", "b": "P1"}               # the first slot took the video, the photo went to the next
        assert MS.fill("_two", {}, ["V1", "V2", "V3"], PIDS, VIDS) == {"v1": "V1"}                           # nothing else takes a video
        assert MS.fill("_two", {"keep": 1}, ["X1"], PIDS, VIDS) == {"keep": 1}
    finally:
        del MS.PLAIN["_two"]


def test_the_menu_line_of_a_type_with_a_slot_is_generated_from_its_declaration():
    assert MS.menu_note("presenter") == "with `media` (the person's own ids) it shows their photo or video moment on its board"
    assert MS.menu_note("clip").endswith("their video moment on its board") and MS.menu_note("image").endswith("their photo on its board") and MS.menu_note("title") == ""
    plain = menu_mod.scene_menu(P.Case(look="cartoon", cast=("fox",)))
    with_media = menu_mod.scene_menu(P.Case(look="cartoon", cast=("fox",), photos=True, video_clips=True))
    assert "their photo" not in plain and "- presenter: " + menu_mod.CARTOON["presenter"] + "; with `media`" in with_media
    assert with_media.replace("; " + MS.menu_note("presenter"), "") == plain                                 # only the one line changes, and only when media is attached
    assert menu_mod.scene_menu(P.Case(look="real", photos=True)) == menu_mod.scene_menu(P.Case(look="real", photos=True))
    note = MS.look_note(["presenter", "vector_scene"], True, False)
    assert "`presenter`" in note and "vector_scene" not in note and MS.look_note(["presenter"], False, False) == "" and MS.look_note(["vector_scene"], True, True) == ""


def test_the_beat_sheet_prompt_of_a_cartoon_video_with_media_tells_where_the_media_goes():
    case = P.Case(look="cartoon", cast=("fox",), photos=True, video_clips=True)
    built = P.beat_sheet_prompt("My trip", "", 1.0, case, photos=PHOTOS[:2], video_assets=[{"id": "V1", "summary": "a carousel", "lines": [], "w": 1280, "h": 720, "duration": 4.0, "audio": False}])
    assert "a `presenter` beat whose `media` lists their ids" in built.user and "- presenter:" in built.system and built.scene_types == ["presenter"]
    plain = P.beat_sheet_prompt("My trip", "", 1.0, P.Case(look="real", photos=True), photos=PHOTOS[:2])
    assert "is a `presenter` beat" not in plain.user


# ============================================================================= 3. the board shows the person's photo or video
def _lay(props, aspect, captions=True):
    fr = Frame.parse(aspect, "1080p")
    return pe.layout(props, SimpleNamespace(frame=fr, captions=captions, top=fr.margin_top, bottom=fr.content_bottom(captions), box=fr.box(captions))), fr


def _props(bd, n, side="left"):
    return {"character": CAST4[0], "side": side, "backdrop": bd, "heading": "H", "points": ["a"], **({"cast": CAST4[:n]} if n >= 2 else {})}


def _pairs():
    return [(bd, asp, n) for bd in sorted(PLANS) for asp in sorted(PLANS[bd]) for n in PLANS[bd][asp]["casts"]]


def test_the_presenter_props_take_a_photo_or_a_moment_and_drop_what_the_board_would_not_show():
    s = ELEMENTS["presenter"].sanitize
    p = s({"character": "fox", "heading": "Trip", "points": ["a", "b"], "photo": "p7", "image_query": "x"})
    assert p["photo"] == "P7" and "points" not in p and "image_query" not in p and p["heading"] == "Trip"
    v = s({"character": "fox", "user_clip": " v12 ", "freeze": 1.5, "start": 1, "loop": True, "reverse": True, "clip_asset": "k.mp4", "clip_audio": "k.m4a", "chart": {"labels": ["a", "b"], "values": [1, 2]}})
    assert v["user_clip"] == "V12" and v["freeze"] == 1.5 and v["start"] == 1.0 and "loop" not in v and "reverse" not in v and v["clip_asset"] == "k.mp4" and "chart" not in v   # a moment never loops
    assert s({"user_clip": "V3"})["user_clip"] == "V3"                                                       # a moment alone is a scene (the heading is optional)
    assert "photo" not in s({"photo": "photo-1", "heading": "x"}) and "user_clip" not in s({"user_clip": "clip", "heading": "x"})
    assert pe._anchors(s({"photo": "P1", "heading": "x"})) == [] and pe._n_reveals(s({"user_clip": "V1"})) == 0
    f = ELEMENTS["presenter"].fallback(s({"character": "fox", "heading": "Trip", "photo": "P1", "asset": "a.jpg", "ratio": 1.2}))
    assert f == ("presenter", {"character": "fox", "side": "left", "framing": "auto", "heading": "Trip"})


@pytest.mark.parametrize("aspect", SHAPES)
def test_the_screen_is_inside_the_frame_above_the_caption_band_and_clear_of_every_character_for_every_stage(aspect):
    """Every stored stage plan (backdrop x shape x cast size, 1 to 4 characters): the media screen is the board rectangle, never lower than the caption band, never overlapping a figure."""
    checked = 0
    for bd, asp, n in _pairs():
        if asp != aspect:
            continue
        props = _props(bd, n)
        lay, fr = _lay(props, asp)
        x0, y0, x1, y1 = pe.media_rect(lay["content"], fr, True)
        assert 0 <= x0 < x1 <= fr.W and 0 <= y0 < y1 <= fr.H, (bd, asp, n)
        assert y1 <= sz.caption_top(fr) * fr.H + 1e-6, (bd, asp, n, y1)                                       # never under the caption band
        sx0, sy0, sx1, sy1 = (v / d for v, d in zip((x0, y0, x1, y1), (fr.W, fr.H, fr.W, fr.H)))
        for b in sp.real_boxes(lay, asp, props.get("cast") or [props["character"]]):
            assert b[2] <= sx0 + 1e-6 or b[0] >= sx1 - 1e-6 or b[3] <= sy0 + 1e-6 or b[1] >= sy1 - 1e-6, (bd, asp, n, b, (sx0, sy0, sx1, sy1))   # never behind a character
        assert MS.video_mode(x1 - x0, fr.W) == ("play" if (x1 - x0) >= 0.30 * fr.W else "still")
        checked += 1
    assert checked >= 15


@pytest.mark.parametrize("aspect", SHAPES)
@pytest.mark.parametrize("n", [1, 2, 3])
@pytest.mark.parametrize("captions", [True, False])
def test_the_plain_layouts_without_a_backdrop_keep_the_screen_above_the_caption_band_too(aspect, n, captions):
    props = {"character": "fox", "side": "left", "heading": "H", "points": ["a"], **({"cast": CAST4[:n]} if n >= 2 else {})}
    lay, fr = _lay(props, aspect, captions)
    x0, y0, x1, y1 = pe.media_rect(lay["content"], fr, captions)
    assert 0 <= x0 < x1 <= fr.W and 0 <= y0 < y1 <= fr.H
    if captions:
        assert y1 <= sz.caption_top(fr) * fr.H + 1e-6
    assert (x1 - x0) >= 0.30 * fr.W or MS.video_mode(x1 - x0, fr.W) == "still"


def test_a_screen_narrower_than_thirty_percent_of_the_frame_shows_a_still_and_plays_no_sound():
    assert MS.min_width_ok(0.30 * 1920, 1920) and not MS.min_width_ok(0.29 * 1920, 1920) and MS.video_mode(576.0, 1920) == "play" and MS.video_mode(575.0, 1920) == "still"
    ctx = SimpleNamespace(video_id="vid", frame={"aspect": "16:9", "resolution": "1080p"}, video_assets=[{"id": "V1", "key": awsio.prefix("vid") + "assets/uclip_a.mp4", "audio_key": awsio.prefix("vid") + "assets/uclip_a.m4a", "audio": True, "duration": 4.0}])
    props = pe._sanitize({"character": "fox", "user_clip": "V1", "heading": "x"})
    play = pe._prepare(props, ctx)
    assert play == {"clip_asset": awsio.prefix("vid") + "assets/uclip_a.mp4", "clip_audio": awsio.prefix("vid") + "assets/uclip_a.m4a"}
    orig = pe.board_rect
    try:
        pe.board_rect = lambda p, f: ((0.0, 100.0, 400.0, 500.0), 1920.0)                                   # a 400-unit-wide screen in a 1920 frame
        still = pe._prepare(props, ctx)
    finally:
        pe.board_rect = orig
    assert still == {"clip_asset": awsio.prefix("vid") + "assets/uclip_a.mp4", "freeze": 2.0} and "clip_audio" not in still   # a still of the middle of the moment, no sound


def test_the_beat_stage_reads_only_this_videos_own_clip_files_and_photos():
    ctx = SimpleNamespace(video_id="vid", frame={}, media_items=[{"id": "P1", "key": "generation/v2/vid/assets/p1.jpg", "w": 800, "h": 1000}],
                          video_assets=[{"id": "V1", "key": "generation/v2/other/assets/uclip_a.mp4", "audio_key": None, "audio": False, "duration": 3.0}])
    with pytest.raises(RuntimeError):
        pe._prepare({"user_clip": "V1"}, ctx)                                                                 # outside this video's folder: never read (the scene falls back to its card)
    with pytest.raises(RuntimeError):
        pe._prepare({"user_clip": "V9"}, ctx)
    assert pe._prepare({"photo": "P1"}, ctx)["asset"] == "generation/v2/vid/assets/p1.jpg"
    with pytest.raises(ValueError):
        pe._prepare({"photo": "P7"}, ctx)


def test_counting_guards_at_most_two_moving_slots_and_one_with_sound_per_scene():
    s = [{"moving": True, "sound": True}, {"moving": True, "sound": True}, {"moving": True, "sound": False}, {"moving": False, "sound": False}]
    assert MS.scene_problems(s)
    out = MS.limit_scene(s)
    assert [x["moving"] for x in out] == [True, True, False, False] and [x["sound"] for x in out] == [True, False, False, False] and MS.scene_problems(out) == []
    assert MS.limit_scene([{"moving": False, "sound": True}])[0]["sound"] is False                           # a still has no sound
    assert MS.MAX_MOVING_PER_SCENE == 2 and MS.MAX_SOUND_PER_SCENE == 1 and all(len(MS.slots_for(t).slots) == 1 for t in ("image", "clip")) and len(MS.slots_for("presenter").slots) == 2   # a screen shows a moment OR photos in sequence (the video wins), so a scene is always inside the limits


def test_a_moment_plays_once_between_two_and_a_half_and_twenty_seconds_and_never_loops():
    assert MS.moment_seconds(1.0) == 2.5 and MS.moment_seconds(8) == 8.0 and MS.moment_seconds(90) == 20.0 and MS.moment_seconds("x") == 2.5
    props = pe._sanitize({"user_clip": "V1", "loop": True, "reverse": True})
    assert "loop" not in props and "reverse" not in props
    for t in (0.0, 1.0, 2.9, 3.0, 40.0):                                                                      # past its end the last frame is held (never looped)
        assert own_media.clip_frame_index(props, t, 90, 30.0) == min(89, int(t * 30))


def test_the_picture_is_always_shown_whole_never_cropped_in_a_screen():
    for (bw, bh) in ((960, 540), (400, 600), (1700, 300), (500, 500)):
        for (sw, sh) in ((1280, 720), (720, 1280), (1000, 1000), (3840, 2160), (300, 900)):
            x, y, w, h = MS.contain(bw, bh, sw, sh)
            assert x >= -1e-9 and y >= -1e-9 and x + w <= bw + 1e-9 and y + h <= bh + 1e-9                  # inside the box
            assert abs(w / h - sw / sh) < 1e-6                                                                # the picture's own shape: nothing is cropped
            assert abs((bw - w) / 2 - x) < 1e-9 and abs((bh - h) / 2 - y) < 1e-9                              # centred
            assert w == pytest.approx(bw) or h == pytest.approx(bh)                                           # as large as the screen allows
    assert MS.enlargement(960, 540, 1280, 720) == pytest.approx(0.75) and MS.contain(0, 5, 1, 1) == (0.0, 0.0, 0.0, 0.0)


def _frames(tmp_path, size="320x180", seconds=3):
    import subprocess

    from engine import clips, media
    path = str(tmp_path / "m.mp4")
    subprocess.run([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30:duration={seconds}", "-pix_fmt", "yuv420p", path], check=True, timeout=60)
    return clips.ClipFrames(path)


def _draw(props, aspect="16:9", lt=1.0, frames=None, photo=None, captions=True, dur=6.0):
    from PIL import Image
    p = pe._sanitize({"character": "fox", "backdrop": sz.PROC_ID, **props})
    img = Image.new("RGB", (900, 1400), (30, 60, 200)) if photo is None else photo
    return render("presenter", p, lt, dur=dur, theme="sunrise", captions=captions, aspect=aspect, image_loader=lambda k: img, clip_loader=lambda k: frames)


def test_a_video_moment_plays_inside_the_screen_and_the_picture_is_whole_over_its_mat(tmp_path, monkeypatch):
    frames = _frames(tmp_path)
    seen = []
    real = MS.draw_screen
    monkeypatch.setattr(MS, "draw_screen", lambda cv, rect, src, a, accent, **kw: (seen.append((rect, src.size)), real(cv, rect, src, a, accent, **kw))[1])
    a = _draw({"user_clip": "V1", "clip_asset": "k.mp4", "heading": "Our trip"}, lt=0.8, frames=frames)
    b = _draw({"user_clip": "V1", "clip_asset": "k.mp4", "heading": "Our trip"}, lt=2.4, frames=frames)
    (rect, size) = seen[0]
    k = a.width / 1920.0                                                                                      # the picture is in design units x k pixels
    x0, y0, x1, y1 = (int(v * k) for v in rect)
    inner = np.asarray(a)[y0 + 8: y1 - 8, x0 + 8: x1 - 8].astype(int) - np.asarray(b)[y0 + 8: y1 - 8, x0 + 8: x1 - 8].astype(int)
    assert (np.abs(inner).max(axis=2) > 24).mean() > 0.01                                                      # the moving test pattern changed inside the screen between two seconds
    outside = np.asarray(a)[: max(1, y0 - 20)].astype(int) - np.asarray(b)[: max(1, y0 - 20)].astype(int)
    assert (np.abs(outside).max(axis=2) > 24).mean() < 0.02                                                   # and the scene around it did not
    assert size == (320, 180)


def test_nothing_is_drawn_over_the_picture_in_a_slot_no_card_no_heading_no_points(tmp_path, monkeypatch):
    frames = _frames(tmp_path)
    monkeypatch.setattr(pe, "_draw_points", lambda *a, **k: pytest.fail("text drawn in a media slot"))
    monkeypatch.setattr(pe, "_draw_chart", lambda *a, **k: pytest.fail("chart drawn in a media slot"))
    monkeypatch.setattr(pe, "_panel", lambda *a, **k: pytest.fail("card drawn in a media slot"))
    _draw({"user_clip": "V1", "clip_asset": "k.mp4", "heading": "A heading the screen never shows", "points": ["x", "y"]}, frames=frames)
    _draw({"photo": "P1", "asset": "p.jpg", "heading": "A heading the screen never shows"})


@pytest.mark.parametrize("aspect", SHAPES)
def test_a_portrait_photo_is_whole_on_the_screen_in_every_shape(aspect, monkeypatch):
    from PIL import Image
    seen = []
    real = MS.draw_screen
    monkeypatch.setattr(MS, "draw_screen", lambda cv, rect, src, a, accent, **kw: (seen.append(real(cv, rect, src, a, accent)), None)[1])
    photo = Image.new("RGB", (900, 1400), (30, 60, 200))
    im = _draw({"photo": "P1", "asset": "p.jpg", "heading": "x"}, aspect=aspect, photo=photo, lt=2.0)
    px0, py0, px1, py1 = seen[0]
    assert abs((px1 - px0) / (py1 - py0) - 900 / 1400) < 0.01                                                 # the photo's own shape on the screen: nothing cropped
    fr = Frame.parse(aspect, "1080p")
    assert py1 <= sz.caption_top(fr) * fr.H + 1e-6 and 0 <= px0 and px1 <= fr.W
    k = im.width / fr.W
    cx, cy = int((px0 + px1) / 2 * k), int((py0 + py1) / 2 * k)
    assert tuple(np.asarray(im)[cy, cx])[2] > 150 and im.size == (fr.W, fr.H)                                  # the photo's blue is on the screen


def test_the_screen_is_drawn_before_every_figure_so_it_is_never_behind_a_character(monkeypatch, tmp_path):
    order = []
    real_screen, real_char = MS.draw_screen, pe._draw_character
    monkeypatch.setattr(MS, "draw_screen", lambda *a, **k: (order.append("screen"), real_screen(*a, **k))[1])
    monkeypatch.setattr(pe, "_draw_character", lambda *a, **k: (order.append("figure"), real_char(*a, **k))[1])
    pe.release()
    _draw({"user_clip": "V1", "clip_asset": "k.mp4"}, frames=_frames(tmp_path, seconds=2))
    assert order and order[0] == "screen" and order.count("screen") == 1 and order[1:] == ["figure"] * (len(order) - 1)


def test_a_missing_picture_never_fails_the_scene_the_card_stays(monkeypatch):
    out = _draw({"user_clip": "V1", "clip_asset": "k.mp4", "heading": "Our trip"}, frames=None)
    assert out.size[0] > 0                                                                                    # no frames: the heading card is drawn instead, no exception


# ============================================================================= 4. the plan-level rules and the sound
def _beat(i, narration, props, silent=False, **kw):
    b = {"id": f"{i:08x}", "narration": narration, "scene": {"type": "presenter", "props": {"character": "fox", "side": "left", "framing": "auto", **props}}, **kw}
    if silent:
        b["silent"], b["hold"] = True, 3.0
    return b


A_SPEECH = {"id": "V1", "key": "k1", "audio_key": "a1", "w": 1280, "h": 720, "duration": 6.0, "audio": True, "speech": "Look mum I am on the carousel"}
A_AMBIENT = {"id": "V2", "key": "k2", "audio_key": "a2", "w": 1280, "h": 720, "duration": 5.0, "audio": True, "speech": ""}
A_MUTE = {"id": "V3", "key": "k3", "audio_key": None, "w": 1280, "h": 720, "duration": 90.0, "audio": False, "speech": ""}


def test_the_sound_rule_speech_in_the_moment_keeps_its_sound_and_nobody_narrates_over_it():
    assert [MS.sound_mode(a) for a in (A_SPEECH, A_AMBIENT, A_MUTE, None, {"audio": True, "audio_key": None})] == ["speech", "ambient", "none", "none", "none"]
    plan = {"beats": [_beat(1, "Hello friends, look at our trip!", {"heading": "Trip"}),
                      _beat(2, "Here the kids ride the carousel and shout with joy.", {"heading": "Carousel", "user_clip": "V1"}),
                      _beat(3, "And then the wheel turned slowly above the lights.", {"heading": "Wheel", "user_clip": "V2"}),
                      _beat(4, "A long quiet moment of the park.", {"heading": "Park", "user_clip": "V3"}, silent=True)]}
    warns = media_plan.settle(plan, [A_SPEECH, A_AMBIENT, A_MUTE])
    beats = plan["beats"]
    assert len(beats) == 5 and len({b["id"] for b in beats}) == 5
    lead, moment = beats[1], beats[2]
    assert lead["narration"] == "Here the kids ride the carousel and shout with joy." and not lead.get("silent")        # the character says it BEFORE
    assert lead["scene"]["props"]["freeze"] == 0.0 and lead["scene"]["props"]["user_clip"] == "V1"                      # while the screen holds the moment's first frame (no sound: an effect)
    assert moment["narration"] == "" and moment["silent"] is True and moment["hold"] == 6.0 and "freeze" not in moment["scene"]["props"]   # the moment itself: silent, plays once, its own sound
    assert beats[3]["narration"].startswith("And then the wheel") and not beats[3].get("silent") and "freeze" not in beats[3]["scene"]["props"]   # ambient: the narration stays (the mixer ducks the clip)
    assert beats[4]["silent"] and beats[4]["hold"] == 20.0                                                                # a 90 s clip is shown for at most 20 s
    assert any("V1 has speech" in w for w in warns)


def test_a_moment_shown_twice_is_a_still_the_second_time_an_unknown_id_is_dropped_and_clips_in_slots_are_not_lost():
    plan = {"beats": [_beat(1, "One two three four five six seven.", {"heading": "A", "user_clip": "V2"}), _beat(2, "Again the wheel, one more time please.", {"heading": "B", "user_clip": "V2"}),
                      _beat(3, "A clip this video does not have anywhere.", {"heading": "C", "user_clip": "V8"}), _beat(4, "Plain.", {"heading": "D"})]}
    assets = [A_AMBIENT]
    assert media_plan.on_slots(plan) == {"V2", "V8"} and media_plan.not_on_slots(plan, assets) == [] and media_plan.not_on_slots(plan, [A_AMBIENT, A_SPEECH]) == [A_SPEECH]
    warns = media_plan.settle(plan, assets)
    b = plan["beats"]
    assert "freeze" not in b[0]["scene"]["props"] and "freeze" in b[1]["scene"]["props"] and "clip_audio" not in b[1]["scene"]["props"]
    assert "user_clip" not in b[2]["scene"]["props"] and b[2]["scene"]["props"]["heading"] == "C" and any("V8 is unknown" in w for w in warns)
    assert plan_mod.clips_missing(plan, media_plan.not_on_slots(plan, assets)) == []
    assert plan_mod.clips_missing(plan, [A_AMBIENT]) == ["V2"]                                                # (plan.clips_missing alone only knows full-frame clip scenes: the director passes it the set outside slots)


def test_the_clip_sound_is_ducked_under_the_narration_on_a_presenter_scene_too(tmp_path):
    import subprocess

    from engine import audio, media, pipeline
    sr = audio.MIX_SR
    tone = (0.5 * np.sin(2 * np.pi * 440 * np.arange(int(2 * sr)) / sr)).astype(np.float32)
    nar = np.zeros(int(4 * 24000), np.float32)
    nar[int(2.0 * 24000): int(4 * 24000)] = 0.3 * np.sin(2 * np.pi * 200 * np.arange(int(2 * 24000)) / 24000)
    tl = {"duration": 4.0, "scenes": [{"id": "s", "type": "presenter", "start": 0.0, "duration": 2.0, "props": {"user_clip": "V1", "clip_asset": "k.mp4", "clip_audio": "ca"}, "audio_key": None, "silent": True, "narration_offset": 0.0},
                                      {"id": "t", "type": "presenter", "start": 2.0, "duration": 2.0, "props": {"heading": "x"}, "audio_key": "n", "narration_offset": 0.0}], "music": None}
    with_clip, without = str(tmp_path / "a.m4a"), str(tmp_path / "b.m4a")
    pipeline.make_audio(tl, [None, nar], with_clip, clip_audio_loader=lambda k: tone)
    pipeline.make_audio(tl, [None, nar], without, clip_audio_loader=None)
    wav = lambda p: subprocess.run([media.ffmpeg_bin(), "-v", "error", "-i", p, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    a, b = np.frombuffer(wav(with_clip), "<i2").astype(float), np.frombuffer(wav(without), "<i2").astype(float)
    assert abs(a[1600: 12000]).max() > 5 * max(1.0, abs(b[1600: 12000]).max())                               # the silent beat of a moment: its own sound is heard


def test_the_timeline_keeps_the_moment_and_its_sound_on_the_presenter_scene():
    plan = {"language": "en", "beats": [_beat(1, "Look at this one.", {"heading": "T", "user_clip": "V2"})]}
    tl = build_timeline(plan, [{"duration": 3.0, "element": {"clip_asset": "generation/v2/v/assets/uclip_b.mp4", "clip_audio": "generation/v2/v/assets/uclip_b.m4a"}}], video_id="v")
    sc = tl["scenes"][0]
    assert sc["type"] == "presenter" and sc["props"]["user_clip"] == "V2" and sc["props"]["clip_asset"].endswith("uclip_b.mp4") and sc["props"]["clip_audio"].endswith("uclip_b.m4a")
    failed = build_timeline(plan, [{"duration": 3.0, "element_failed": True}], video_id="v")["scenes"][0]
    assert failed["type"] == "presenter" and "user_clip" not in failed["props"] and failed["props"]["heading"] == "T"      # a failed prepare: the card, never a hole


def test_art_direction_turns_a_beat_with_the_persons_media_into_a_board_screen():
    for t, p, want in (("clip", {"user_clip": "V3", "fit": "fit", "freeze": 1.0}, {"user_clip": "V3", "freeze": 1.0}), ("image", {"photo": "P2", "image_query": "x"}, {"photo": "P2"}),
                       ("gallery", {"photos": ["P4", "P5"]}, {"photos": ["P4", "P5"]}), ("presenter", {"heading": "H", "photo": "P1"}, {"photo": "P1"})):
        for board in (False, True):
            out = ad.as_presenter({"type": t, "props": p}, "narration words here", board)
            assert all(out.get(k) == v for k, v in want.items()) and "board" not in out, (t, board)
    assert ad.as_presenter({"type": "image", "props": {"image_query": "sea"}}, "n", False)["image_query"] == "sea"    # no own media: as before


# ============================================================================= 5. the planner end to end on recorded answers
def _cartoon_fixture(media_by_beat, aspect="16:9", cast=("fox",)):
    fx = copy.deepcopy(TD.fixture("cartoon_2min"))
    fx["request"]["options"] = {"look": "cartoon", "cast": list(cast), "aspect": aspect}
    for i, ids in media_by_beat.items():
        fx["s1"][0]["beats"][i]["media"] = ids
    if len(cast) >= 2:   # a recorded conversation: the characters take turns, one line each
        fx["s1"][0]["voices"] = [{"id": c} for c in cast]
        for i, b in enumerate(fx["s1"][0]["beats"]):
            b["speaker"] = cast[i % len(cast)]
    return fx


def _assets():
    a = copy.deepcopy(MATTIA_CLIPS)
    a[0].update(speech="Look mum I am on the carousel", audio=True, audio_key="generation/v2/x/assets/uclip_a.m4a")
    a[1].update(audio=True, audio_key="generation/v2/x/assets/uclip_b.m4a")
    return a


def test_a_cartoon_video_with_photos_and_clips_shows_them_on_the_board_and_loses_none(monkeypatch):
    fx = _cartoon_fixture({1: ["P1"], 2: ["V1"], 4: ["V2"]})
    res, fake = TD.run(fx, photos=copy.deepcopy(PHOTOS[:3]), video_assets=_assets())
    plan = res["plan"]
    assert res["legit"] and "v3_fallback" not in res["research"] and plan["look"]["applied"] == "cartoon" and plan["look"]["chosen"] == "cartoon"
    assert {b["scene"]["type"] for b in plan["beats"]} == {"presenter"}
    on = {(b["scene"]["props"].get("photo"), b["scene"]["props"].get("user_clip")) for b in plan["beats"]}
    assert ("P1", None) in on and (None, "V1") in on and (None, "V2") in on
    assert not plan_mod.clips_missing(plan, media_plan.not_on_slots(plan, _assets()))                          # every attached clip is shown (on a board)
    assert [a["id"] for a in plan["video_assets"]] == ["V1", "V2"] and all(a["key"] for a in plan["video_assets"])
    assert plan["media_items"] and "intro_s" not in plan                                                       # no music-over-silence opening for a cartoon: the character greets
    s1 = fake.of("s1")[0]
    assert "with `media` (the person's own ids)" in s1["system"] and "a `presenter` beat whose `media` lists their ids" in s1["user"] and "media" in s1["schema"]["properties"]["beats"]["items"]["properties"]
    moment = next(b for b in plan["beats"] if b["scene"]["props"].get("user_clip") == "V1" and b.get("silent"))   # speech: a silent beat, the line moved before it
    assert moment["narration"] == "" and any(b["scene"]["props"].get("user_clip") == "V1" and "freeze" in b["scene"]["props"] and b["narration"] for b in plan["beats"])


def test_a_clip_the_planner_left_out_is_still_shown_in_a_cartoon_video_silent_on_a_screen():
    fx = _cartoon_fixture({})
    res, _ = TD.run(fx, video_assets=_assets()[:1])
    plan = res["plan"]
    shown = [b for b in plan["beats"] if b["scene"]["props"].get("user_clip") == "V1"]
    assert shown and all(b["scene"]["type"] == "presenter" for b in shown)                                    # converted to the cartoon world, not a full-frame clip
    assert any(b.get("silent") for b in shown) and not plan_mod.clips_missing(plan, media_plan.not_on_slots(plan, _assets()[:1]))
    assert any("unused video clips" in w for w in res["warnings"])


@pytest.mark.parametrize("aspect", ["9:16", "1:1", "4:5"])
def test_the_cartoon_media_video_is_planned_in_every_shape(aspect):
    res, _ = TD.run(_cartoon_fixture({1: ["P1"], 2: ["V2"]}, aspect=aspect), photos=copy.deepcopy(PHOTOS[:2]), video_assets=_assets()[1:])
    assert res["legit"] and res["plan"]["look"]["applied"] == "cartoon" and any(b["scene"]["props"].get("user_clip") == "V2" for b in res["plan"]["beats"])


def test_a_conversation_of_characters_watches_the_persons_videos_on_the_screen_and_the_lines_never_talk_over_speech():
    fx = _cartoon_fixture({}, cast=("fox", "bear"))
    res, _ = TD.run(fx, video_assets=_assets()[:1])
    plan = res["plan"]
    assert res["legit"] and plan["look"]["applied"] == "cartoon"
    moments = [b for b in plan["beats"] if b["scene"]["props"].get("user_clip") == "V1" and b.get("silent")]
    assert moments and all(b["narration"] == "" for b in moments)


def test_the_saved_mattia_plan_with_a_chosen_cartoon_look_still_does_no_research_and_keeps_the_photo_guide(monkeypatch):
    """R184: own clips are the subject; they never trigger the web escalation nor the research grounding, whatever the look. The look gate must not bring that failure back."""
    calls = []
    monkeypatch.setattr(research, "gather_notes", lambda *a, **k: ("thin", []))
    import types
    monkeypatch.setattr(researcher, "research_web", lambda *a, **k: (calls.append(1), types.SimpleNamespace(sources=[], searches=0, reads=0, iterations=0, seconds=0.0, cost_usd=0.0, error="", notes=""))[1])

    class Provider:
        pass

    fx = _cartoon_fixture({1: ["V1"], 2: ["V2"]})
    fx["request"]["prompt"] = MATTIA["prompt"]
    res = v3.direct(MATTIA["prompt"], minutes=2.0, language="en", today="2026-11-30", chat=TD.Fake(fx), ask_small=lambda s, u, n=120: '{"mode":"encyclopedia"}', ask_big=lambda s, u, **k: "{}",
                    web_provider=Provider(), ask_tools=lambda *a, **k: ([], "end", {}), video_assets=copy.deepcopy(MATTIA_CLIPS), options={"look": "cartoon", "cast": ["fox"], "aspect": "16:9"}, resolution="1080p",
                    music_tracks=TD.TRACKS)
    assert calls == [] and res["legit"] and "escalated" not in res["research"] and "photo-memories" in res["plan"]["skills"]
    assert res["plan"]["look"]["applied"] == "cartoon" and not res["plan"].get("grounding") and "grounding" not in res["research"]
    # the same request in the REAL look (the saved plan's look) is unchanged by this slice: its plan still places the clips as clip scenes
    plan = {"legit": True, "title": MATTIA["title"], "language": MATTIA["language"], "beats": copy.deepcopy(MATTIA["beats"])}
    assert media_plan.on_slots(plan) == set() and len(media_plan.not_on_slots(plan, MATTIA_CLIPS)) == len(MATTIA_CLIPS)   # the saved plan has no slot scene: nothing changes for it


def test_the_real_look_with_photos_and_clips_is_planned_exactly_as_before_clips_stay_full_frame_clip_scenes():
    fx = copy.deepcopy(TD.fixture("en_3min"))
    res, _ = TD.run(fx, photos=copy.deepcopy(PHOTOS[:2]), video_assets=copy.deepcopy(MATTIA_CLIPS[:1]))
    plan = res["plan"]
    assert plan["look"]["applied"] == "real" and not media_plan.on_slots(plan) and plan_mod.clips_missing(plan, MATTIA_CLIPS[:1]) == []
    assert plan.get("intro_s") and any(b["scene"]["type"] == "clip" and b["scene"]["props"].get("user_clip") == "V1" for b in plan["beats"])
