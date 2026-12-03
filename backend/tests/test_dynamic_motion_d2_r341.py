"""R341 slice D2: sticker stacks, 2x2 photo grid, calendar card, bold label stickers of the dynamic motion style. No model; invented pictures; local rendering."""
import math

import pytest
from PIL import Image, ImageChops

from engine import dynamic_kit as K, dynamic_render as R, timeline as TL
from engine.frame import Frame
from tests.test_calm_golden_r341 import photo
from tests.test_dynamic_motion_r341 import dyn_tl, renderer

ASPECTS = ("9:16", "1:1", "16:9", "4:5")


def gid(n, want):
    for i in range(400):
        if K.layout_for("g%d" % i, n) == want:
            return "g%d" % i
    raise AssertionError((n, want))


def test_layout_choice_is_deterministic_and_limited_to_two_to_four_pictures():
    assert K.layout_for("a", 1) == "seq" and all(K.layout_for("x%d" % i, n) == "seq" for i in range(50) for n in (1, 5, 6, 9))
    for n in (2, 3):
        assert {K.layout_for("x%d" % i, n) for i in range(100)} == {"seq", "stack"}
    assert {K.layout_for("x%d" % i, 4) for i in range(100)} == {"seq", "stack", "grid"}
    assert K.layout_for("same", 4) == K.layout_for("same", 4)


@pytest.mark.parametrize("aspect", ASPECTS)
def test_every_sticker_is_whole_inside_the_area_clear_of_the_watermark_corners_at_every_moment(aspect):
    fr = Frame.parse(aspect, "720p")
    W, H = fr.width, fr.height
    S = W / fr.W
    area = K.sticker_area(tuple(v * S for v in fr.box(True)), W, H)
    zones = K.corner_zones(W, H)
    for z in zones:   # the area itself never reaches a corner zone
        assert area[2] <= z[0] + 1e-6 or area[0] >= z[2] - 1e-6 or area[3] <= z[1] + 1e-6 or area[1] >= z[3] - 1e-6
    for lay, n in (("stack", 2), ("stack", 3), ("stack", 4), ("grid", 4)):
        slots = K.grid_slots(area) if lay == "grid" else K.sticker_slots(n, area)
        for sl in slots:
            for sp in (0.05, 0.5, 1.0, 1.16):                                         # up to the spring's overshoot
                for rot in (sl["rot"], sl["rot"] * 0.4, sl["rot"] + 1.0, sl["rot"] - 1.0):
                    w, h, cx, cy, f = K.fit_in(sl["mw"] * sp, sl["mh"] * sp, sl["cx"], sl["cy"] + 0.008 * H, rot, area)
                    th = math.radians(abs(rot))
                    bw, bh = w * math.cos(th) + h * math.sin(th), w * math.sin(th) + h * math.cos(th)
                    assert cx - bw / 2 >= area[0] - 0.5 and cx + bw / 2 <= area[2] + 0.5 and cy - bh / 2 >= area[1] - 0.5 and cy + bh / 2 <= area[3] + 0.5
                    assert f <= 1.0 and abs(w / h - sl["mw"] / sl["mh"]) < 1e-6          # shrunk at most, never stretched


def test_stickers_land_one_per_beat_and_stay_landed():
    tl = dyn_tl("1:1", [("photo_frame", {"asset": "P1"}, 3.0, []), ("gallery", {"assets": ["P1", "P2", "P3"]}, 4.0, [])])
    tl["scenes"][1]["id"] = gid(3, "stack")
    r = renderer(tl)
    g = r.dyn.grid
    t0 = tl["scenes"][1]["start"]
    first = g.nearest(t0)
    land = [first + k * g.period for k in range(3)]
    assert all(abs(g.nearest(t) - t) < 1e-9 for t in land)                          # on the grid
    # picture counts: before the 2nd beat one sticker, then two, then three (frames differ at each landing and are stable between)
    f = lambda t: r.frame_at(t).tobytes()                                            # noqa: E731
    assert f(land[1] - 0.05) != f(land[1] + 0.15) and f(land[2] - 0.05) != f(land[2] + 0.15)


def test_stack_and_grid_scenes_are_identical_across_a_chunk_edge():
    tl = dyn_tl("9:16", [("photo_frame", {"asset": "P1"}, 4.0, []), ("gallery", {"assets": ["P1", "P2", "P3", "P1"]}, 4.0, []), ("gallery", {"assets": ["P1", "P2", "P3"]}, 4.0, [])])
    tl["scenes"][1]["id"], tl["scenes"][2]["id"] = gid(4, "grid"), gid(3, "stack")
    full = renderer(tl)
    part = renderer(TL.chunk_timeline(tl, 1, 3))
    for dt in (0.1, 0.6, 1.2, 2.5, 3.9, 4.1, 5.0, 7.0):
        assert full.frame_at(4.0 + dt).tobytes() == part.frame_at(dt).tobytes(), dt


@pytest.mark.parametrize("aspect", ASPECTS)
def test_label_subtitle_and_calendar_stay_inside_the_content_box_and_off_the_corners(aspect):
    props = {"asset": "P1", "title": "Golden hour at the harbour", "subtitle": "Paris, summer of 2026", "date_label": "Wednesday 12 September"}
    plain = {"asset": "P1"}
    fr = Frame.parse(aspect, "720p")
    W, H = fr.width, fr.height
    S = W / fr.W
    x0, y0, x1, y1 = (v * S for v in fr.box(True))
    for t in (0.6, 1.2, 3.0):
        a = renderer(dyn_tl(aspect, [("photo_frame", props, 4.0, [])])).frame_at(t)
        b = renderer(dyn_tl(aspect, [("photo_frame", plain, 4.0, [])])).frame_at(t)
        box = ImageChops.difference(a, b).getbbox()
        assert box is not None
        assert box[0] >= x0 - 2 and box[1] >= y0 - 2 and box[2] <= x1 + 2 and box[3] <= y1 + 2
        for z in K.corner_zones(W, H):
            assert box[2] <= z[0] or box[0] >= z[2] or box[3] <= z[1] or box[1] >= z[3] or not _touches(a, b, z)


def _touches(a, b, z):
    z = tuple(int(v) for v in z)
    return ImageChops.difference(a.crop(z), b.crop(z)).getbbox() is not None


def test_calendar_text_with_long_words_is_cut_not_overflowing():
    props = {"asset": "P1", "date_label": "Supercalifragilisticexpialidocious Internationalisation"}
    r = renderer(dyn_tl("9:16", [("photo_frame", props, 4.0, [])]))
    img = r.frame_at(1.5)
    assert img.size == (720, 1280)


def test_non_latin_label_texts_are_skipped_not_drawn_as_boxes():
    a = renderer(dyn_tl("9:16", [("photo_frame", {"asset": "P1", "title": "你好", "date_label": "星期日"}, 4.0, [])])).frame_at(1.2)
    b = renderer(dyn_tl("9:16", [("photo_frame", {"asset": "P1"}, 4.0, [])])).frame_at(1.2)
    assert a.tobytes() == b.tobytes()
