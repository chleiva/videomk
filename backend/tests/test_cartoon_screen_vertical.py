"""R246: the screen of the person's media is made FOR the media (docs/MEDIA_ANY_LOOK_M0_2026-11-30.md section 12): it hugs the picture (no black bars), takes the upper part of a tall, 4:5 or square frame
(the characters stand smaller on the stage plan's ground line), stays inside the board's rectangle in the wide frame. Geometry guards over every stored stage plan x shape x cast size x media shape, plus
the cross-fade and the minimum time of a photo. Deterministic, no model."""
import copy
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from engine import art_direction, media_plan, stage_plan as sp, stand_zone as sz
from engine.frame import Frame
from engine.scenes import media_slot as MS
from engine.scenes.elements import presenter as pe
from tests.element_utils import render
from tests.test_media_any_look_m0 import stage   # noqa: F401  (autouse)

PLANS = sp._data()["plans"]


@pytest.fixture(autouse=True)
def classic_layout(monkeypatch):
    """R274: these are the geometry rules of the CLASSIC cartoon layout (K_MIN, REGION_FRAC, the stage plan's x). Option A, the hero stage, is the default now (tests/test_cartoon_hero_stage.py); the knob
    `cartoon_media_layout` = classic must reproduce exactly what these tests describe."""
    monkeypatch.setenv("CARTOON_MEDIA_LAYOUT", "classic")
CAST4 = ["fox", "bear", "owl", "cat"]
RATIOS = (0.5625, 0.75, 1.0, 1.333, 1.778)        # a portrait video, a portrait photo, a square one, a landscape photo, a 16:9 video


def _lay(props, aspect, captions=True):
    fr = Frame.parse(aspect, "1080p")
    return pe.layout(props, SimpleNamespace(frame=fr, captions=captions, top=fr.margin_top, bottom=fr.content_bottom(captions), box=fr.box(captions))), fr


def _props(bd, n, ratio):
    return {"character": CAST4[0], "side": "left", "backdrop": bd, "photo": "P1", "ratio": ratio, **({"cast": CAST4[:n]} if n >= 2 else {})}


def _pairs(aspect):
    return [(bd, n) for bd in sorted(PLANS) if aspect in PLANS[bd] for n in PLANS[bd][aspect]["casts"] if n <= 3]


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1", "4:5"])
def test_the_screen_hugs_the_picture_is_inside_the_frame_above_the_captions_and_clear_of_every_character(aspect):
    seen = 0
    for bd, n in _pairs(aspect):
        base, _ = _lay({k: v for k, v in _props(bd, n, 1.0).items() if k not in ("photo", "ratio")} | {"heading": "H", "points": ["a"]}, aspect)
        for r in RATIOS:
            props = _props(bd, n, r)
            lay, fr = _lay(props, aspect)
            x0, y0, x1, y1 = lay["screen"]
            assert 0 <= x0 < x1 <= fr.W and 0 <= y0 < y1 <= fr.H, (bd, aspect, n, r)
            assert y1 <= sz.caption_top(fr) * fr.H + 1e-6, (bd, aspect, n, r)                              # above the caption band
            assert abs((x1 - x0) / (y1 - y0) - r) / r < 0.01, (bd, aspect, n, r)                           # it hugs the picture: its shape is the media's (no bars)
            cx0, cy0, cx1, cy1 = lay["content"]
            assert cx0 - 1e-6 <= x0 and x1 <= cx1 + 1e-6 and cy0 - 1e-6 <= y0 and y1 <= cy1 + 1e-6          # inside the region it lives in
            boxes = sp.real_boxes(lay, aspect, props.get("cast") or [props["character"]])
            for b in boxes:
                assert 0 <= b[0] and b[2] <= 1 and 0 <= b[1] and b[3] <= 1.0005, (bd, aspect, n, r, b)       # nobody is cut off
                assert b[2] <= x0 / fr.W + 1e-6 or b[0] >= x1 / fr.W - 1e-6 or b[3] <= y0 / fr.H + 1e-6 or b[1] >= y1 / fr.H - 1e-6, (bd, aspect, n, r, b)   # never behind the screen
            figs = lay.get("figures") or [lay]
            assert {round(f["ground"], 4) for f in figs} == {round(f["ground"], 4) for f in (base.get("figures") or [base])}   # the feet stay on the stage plan's ground line
            assert [round(f["x"], 3) for f in figs] == [round(f["x"], 3) for f in (base.get("figures") or [base])]       # and where the plan put them
            if aspect != "16:9" and "media_scale" in lay:
                assert lay["media_scale"] <= 1.0 and 290.0 * lay["ppu"] / fr.H >= sp.MIN_FIG - 0.01 or lay["media_scale"] == 1.0   # drawn smaller, never tiny
            short = min(x1 - x0, y1 - y0) / fr.W
            floor = {"9:16": 0.35 if r >= 0.75 else 0.30, "4:5": 0.25, "1:1": 0.13, "16:9": 0.15}[aspect]
            assert short >= floor, (bd, aspect, n, r, round(short, 3))                                       # big enough to see (9:16: the media's shorter side is at least 35 % of the width, 30 % for a portrait video)
            seen += 1
    assert seen >= 15


@pytest.mark.parametrize("aspect", ["9:16", "1:1", "4:5", "16:9"])
@pytest.mark.parametrize("n", [1, 2, 3])
def test_the_layouts_without_a_backdrop_obey_the_same_guards(aspect, n):
    for r in RATIOS:
        props = {"character": "fox", "side": "left", "photo": "P1", "ratio": r, **({"cast": CAST4[:n]} if n >= 2 else {})}
        lay, fr = _lay(props, aspect)
        x0, y0, x1, y1 = lay["screen"]
        assert 0 <= x0 < x1 <= fr.W and 0 <= y0 < y1 <= fr.H and y1 <= sz.caption_top(fr) * fr.H + 1e-6
        assert abs((x1 - x0) / (y1 - y0) - r) / r < 0.01 or (x1 - x0) < 0.2 * fr.W


def test_media_without_a_known_shape_keeps_the_boards_rectangle_and_the_figures_as_they_were():
    props = {"character": "fox", "side": "left", "backdrop": sz.PROC_ID, "photo": "P1"}
    lay, fr = _lay(props, "9:16")
    base, _ = _lay({"character": "fox", "side": "left", "backdrop": sz.PROC_ID, "heading": "H", "points": ["a"]}, "9:16")
    assert lay["screen"] == tuple(base["content"]) and lay["ppu"] == base["ppu"]


def test_a_moment_of_mixed_shapes_gets_one_stable_screen_of_the_middle_shape():
    assert pe.media_ratio({"photos": ["P1", "P2", "P3"], "ratios": [0.75, 1.333, 1.5]}) == 1.333
    assert pe.media_ratio({"photos": ["P1", "P2", "P3"], "ratios": [0.3, 5.0, 1.0]}) == 1.0                # clamped to the shapes a screen may take
    assert pe.media_ratio({"user_clip": "V1", "ratio": 0.5625}) == 0.5625 and pe.media_ratio({"photo": "P1"}) is None
    land, port = Image.new("RGB", (400, 300), (200, 40, 40)), Image.new("RGB", (300, 400), (40, 200, 40))
    out = MS.fitted(port, 400, 300)                                                                          # a portrait picture on a landscape screen: whole, over a blur of itself, never black
    arr = np.asarray(out).astype(int)
    assert out.size == (400, 300) and arr[150, 200, 1] > 150 and arr[5, 5, 1] > 20 and arr[150, 5].max() > 20   # the picture in the middle, the blurred green on the sides
    assert MS.fitted(land, 400, 300).size == (400, 300) and np.asarray(MS.fitted(land, 400, 300))[150, 200, 0] > 150


def test_a_photo_fades_into_the_next_one_and_each_is_on_screen_at_least_1_2_seconds():
    imgs = {"a.jpg": Image.new("RGB", (400, 300), (220, 30, 30)), "b.jpg": Image.new("RGB", (400, 300), (30, 30, 220))}
    props = pe._sanitize({"character": "fox", "backdrop": sz.PROC_ID, "photos": ["P1", "P2"], "assets": ["a.jpg", "b.jpg"], "ratios": [1.333, 1.333]})
    dur = 4.0                                                                                                # two photos of 2 s each; the fade is the last 0.35 s of the first
    lay, fr = _lay(props, "16:9")
    sx0, sy0, sx1, sy1 = (int(v) for v in lay["screen"])
    mid = ((sx0 + sx1) // 2, (sy0 + sy1) // 2)

    def px(lt, d=dur, p=props):
        im = np.asarray(render("presenter", p, lt, dur=d, theme="sunrise", captions=True, aspect="16:9", image_loader=lambda k: imgs.get(k))).astype(int)
        return int(im[mid[1], mid[0], 0]), int(im[mid[1], mid[0], 2])
    assert px(1.0)[0] > 200 and px(1.0)[1] < 120                                                             # first photo alone
    r, b = px(1.9)
    assert 60 < r < 215 and 60 < b < 215                                                                     # a mix of both mid-fade
    assert px(3.0)[1] > 200 and px(3.0)[0] < 120                                                             # the second alone
    short = pe._sanitize({"character": "fox", "backdrop": sz.PROC_ID, "photos": ["P1", "P2", "P3"], "assets": ["a.jpg", "b.jpg", "a.jpg"], "ratios": [1.333] * 3})
    assert px(1.9, 2.0, short)[1] < 120                                                                            # 2 s holds one photo (1.2 s each): the first only, never flashed through all three


def test_a_scene_too_short_for_its_photos_keeps_the_first_ones_and_the_overflow_goes_to_the_next_scenes_with_room():
    def scene(i, words, ids=None):
        pr = {"character": "fox", "heading": "h"} if ids is None else {"character": "fox", "photos": ids}
        return {"id": f"{i:08x}", "narration": " ".join(["w"] * words), "scene": {"type": "presenter", "props": pr}}
    # one scene alone: the first photos stay, the rest has no room anywhere and is reported (and so counted as left out)
    plan = {"beats": [scene(1, 5, [f"P{i}" for i in range(1, 8)])]}
    warns = media_plan.fit_photo_sequences(plan)
    kept = plan["beats"][0]["scene"]["props"]
    n = len(kept.get("photos") or [kept.get("photo")])
    assert 1 <= n < 7 and warns and f"P{n + 1}" in warns[-1] and "left out" in warns[-1]
    # with scenes that have room: nothing is lost, the overflow follows its moment into the next scenes, in order
    plan = {"beats": [scene(1, 5, [f"P{i}" for i in range(1, 9)]), scene(2, 30), scene(3, 30), scene(4, 12, ["P20"])]}
    warns = media_plan.fit_photo_sequences(plan)
    shown = [media_plan._photo_list(b["scene"]["props"]) for b in plan["beats"]]
    flat = [x for g in shown for x in g]
    assert sorted(flat, key=lambda x: int(x[1:])) == sorted([f"P{i}" for i in range(1, 9)] + ["P20"], key=lambda x: int(x[1:])) and not any("left out" in w for w in warns)
    assert shown[0] == [f"P{i}" for i in range(1, len(shown[0]) + 1)] and shown[1][:1] == [f"P{len(shown[0]) + 1}"]   # the first photos stay; the next scene continues the moment
    assert all(len(g) * 1.2 <= art_direction.beat_seconds(b) + 1e-6 or len(g) == 1 for g, b in zip(shown, plan["beats"]))
    one = {"beats": [{"id": "00000002", "narration": "", "silent": True, "hold": 2.5, "scene": {"type": "presenter", "props": {"character": "fox", "photos": ["P1", "P2", "P3"]}}}]}
    media_plan.fit_photo_sequences(one)
    assert media_plan._photo_list(one["beats"][0]["scene"]["props"]) == ["P1", "P2"]                       # a 2.5 s hold fits two photos at 1.2 s


def test_the_live_shape_two_moments_of_8_photos_in_short_scenes_show_all_37_story_photos():
    """The live check (30 Nov): two moments with 8 photos in 12 to 15 word scenes lost 8 of the story's 37 photos to the 1.2 s rule. Now they go on to the scenes that have room."""
    def scene(i, words, ids):
        return {"id": f"{i:08x}", "narration": " ".join(["w"] * words), "scene": {"type": "presenter", "props": {"character": "david", "photos": ids} if ids else {"character": "david", "heading": "h"}}}
    story = [f"P{i}" for i in range(1, 38)]
    plan = {"beats": [scene(1, 17, story[0:5]), scene(2, 15, story[5:10]), scene(3, 16, story[10:13]), scene(4, 12, story[13:21]), scene(5, 14, story[21:24]), scene(6, 12, story[24:32]), scene(7, 12, story[32:37]), scene(8, 13, None)]}
    warns = media_plan.fit_photo_sequences(plan)
    shown = [x for b in plan["beats"] for x in media_plan._photo_list(b["scene"]["props"])]
    assert sorted(shown, key=lambda x: int(x[1:])) == story and not any("left out" in w for w in warns)   # all 37 are shown; the count is true
    assert [len(media_plan._photo_list(b["scene"]["props"])) for b in plan["beats"]] == [5, 5, 5, 4, 5, 4, 4, 5]
    assert all(len(media_plan._photo_list(b["scene"]["props"])) * 1.2 <= art_direction.beat_seconds(b) + 1e-6 for b in plan["beats"])   # and none of them flashes (1.2 s each)


def test_placing_photos_gives_each_at_least_1_2_seconds():
    plan = {"beats": [{"id": f"{i:08x}", "narration": " ".join(["w"] * 18), "scene": {"type": "presenter", "props": {"character": "fox", "heading": "h", "points": ["a"]}}} for i in range(1, 4)]}
    got = media_plan.place_photos_on_screens(plan, [[f"P{i}" for i in range(1, 40)]])
    per = [len(b["scene"]["props"].get("photos") or [b["scene"]["props"].get("photo")]) for b in plan["beats"]]
    assert all(p * 1.2 <= 18 / 2.4 + 0.95 + 1e-6 for p in per) and got["left"] and len(got["placed"]) == sum(per)


# ----------------------------------------------------------------------------- polish (R246): the screen hugs each photo of a same-orientation moment, a softer fill, bigger characters
def test_a_moment_of_one_orientation_gets_a_screen_for_each_photo_and_a_mixed_one_a_single_screen():
    assert pe.screen_shapes({"photos": ["P1", "P2", "P3"], "ratios": [1.5, 1.333, 1.778]}) == [1.5, 1.333, 1.778]           # all landscape: each picture its own screen, no fill at all
    assert pe.screen_shapes({"photos": ["P1", "P2", "P3"], "ratios": [0.75, 1.5, 1.333]}) == [1.333] * 3                    # mixed: one stable screen of the middle shape
    assert pe.screen_shapes({"photo": "P1", "ratio": 0.75}) == [0.75] and pe.screen_shapes({"user_clip": "V1", "ratio": 0.5625}) == [0.5625] and pe.screen_shapes({"photo": "P1"}) == []
    for aspect in ("9:16", "1:1", "16:9"):
        props = {"character": "fox", "side": "left", "backdrop": sz.PROC_ID, "cast": CAST4[:2], "photos": ["P1", "P2", "P3"], "ratios": [1.5, 1.333, 1.778]}
        lay, fr = _lay(props, aspect)
        assert len(lay["screens"]) == 3
        cx0, cy0, cx1, cy1 = lay["content"]
        for sc, r in zip(lay["screens"], (1.5, 1.333, 1.778)):
            assert abs((sc[2] - sc[0]) / (sc[3] - sc[1]) - r) / r < 0.01 and cx0 - 1e-6 <= sc[0] and sc[2] <= cx1 + 1e-6 and cy0 - 1e-6 <= sc[1] and sc[3] <= cy1 + 1e-6
            assert sc[3] <= sz.caption_top(fr) * fr.H + 1e-6


def test_the_screen_moves_calmly_to_the_next_photos_shape_while_it_fades():
    a, b = (100.0, 100.0, 500.0, 400.0), (150.0, 100.0, 450.0, 400.0)
    mid = pe._lerp_rect(a, b, 0.5)
    assert mid[0] == pytest.approx(125.0) and mid[2] == pytest.approx(475.0) and pe._lerp_rect(a, b, 0.0) == a and pe._lerp_rect(a, b, 1.0) == b


def test_the_soft_fill_is_nearly_as_bright_as_the_picture_so_it_reads_as_part_of_it():
    port = Image.new("RGB", (300, 400), (40, 200, 40))
    out = np.asarray(MS.fitted(port, 400, 300)).astype(int)
    assert out[150, 200, 1] > 190 and out[150, 8, 1] >= 0.8 * 200 and out[5, 5, 1] >= 0.8 * 200                         # the sides are the same green, softened (0.85), not a dark band


def test_the_characters_step_down_no_further_than_72_percent_in_9_16_and_the_media_screen_stays_clear_of_them():
    assert pe.K_MIN["9:16"] == 0.72 and pe.K_MIN["4:5"] == 0.72 and pe.K_MIN["1:1"] == 0.76
    for bd, n in _pairs("9:16"):
        lay, fr = _lay(_props(bd, n, 0.75), "9:16")
        assert lay["media_scale"] >= 0.72 - 1e-9
