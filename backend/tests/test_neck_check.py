"""R234: the neck of every character (docs/CHARACTER_NECK_AND_BOARD_GAP_2026-11-29.md).

Owner, 29 Nov 2026, QA cartoon video 956ac3c3 (9:16, David, Priya, Mateo): "Priya does not have neck". Cause: Priya's head drawing has a ponytail that hangs lower than her chin and the
rig hung the head by the bottom edge of the drawing, so the chin floated 13 units above the neck point; her torso drawing also has an empty notch where the neck belongs, so the
backdrop showed through between the chin and the collar. Nora (12.7 units) and Mia (8 units) had the same low-hair problem and the bear a hairline gap. The head now hangs from the chin,
Priya's notch is filled with her own skin colour, the bear's head sits 2.5 units lower, and the animation (breath, nod, shrug, lean) can no longer lift the chin off the body.
No model, no network, no new artwork."""
import json
import os

import numpy as np
import pytest
from PIL import Image

from engine import neck_check as nc
from engine import vector_presenter as vp
from engine.scenes.elements import presenter as pe

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "r234", "names_scene_timeline.json")
ALL = nc.characters()


@pytest.fixture(autouse=True)
def _fresh_cache():
    vp.load.cache_clear()
    yield
    vp.load.cache_clear()


# ----------------------------------------------------------------------------- the geometry check: every character, every pose
def test_the_library_has_fourteen_characters_and_the_ten_presenters_are_among_them():
    assert len(ALL) == 14 + 5   # R436: plus the five human presenters (every one of them passes the neck check below)
    assert set(pe.CAST) <= set(ALL)


@pytest.mark.parametrize("cid", ALL)
def test_no_character_has_a_hole_a_buried_collar_or_a_long_neck_in_any_pose(cid):
    for name, pose in nc._poses().items():
        m = nc.measure(cid, pose)
        assert nc.verdict(m) == "ok", (cid, name, m)
        assert m["see_through"] <= nc.MAX_GAP_U and m["overlap"] <= nc.MAX_OVERLAP_U and m["neck"] <= nc.MAX_NECK_U, (cid, name, m)


def test_check_all_is_a_table_of_every_character_and_pose_with_a_verdict():
    t = nc.check_all(["rest", "worst_up"])
    assert sorted(t) == ALL
    assert all(set(v) == {"rest", "worst_up"} and all(m["verdict"] == "ok" for m in v.values()) for v in t.values())


@pytest.mark.parametrize("cid", ALL)
def test_the_check_also_holds_at_the_scale_of_a_real_video(cid):
    # a 9:16 frame draws a figure at about 2.2 pixels per unit, a 16:9 one at 1.7: the verdict must not depend on the resolution of the check
    m = nc.measure(cid, {}, ppu=2.0)
    assert nc.verdict(m) == "ok", (cid, m)


def test_every_character_hangs_from_its_chin_at_the_same_height():
    # the chin is the lowest drawn pixel in the middle of the head: all the figures have it at the same height over the feet (to 3 units: the bear's head is deliberately 2.5 units lower, Mia's curls reach a unit lower than her chin)
    ys = {cid: nc.measure(cid)["chin_y"] for cid in ALL}
    assert max(ys.values()) - min(ys.values()) <= 3.0, ys


# ----------------------------------------------------------------------------- the animation cannot open the neck
@pytest.mark.parametrize("cid", ALL)
def test_a_wild_head_lift_or_drop_cannot_open_the_neck_or_bury_the_collar(cid):
    up = nc.measure(cid, {"head_dy": 25.0, "shrug": 12.0})
    down = nc.measure(cid, {"head_dy": -25.0})
    assert up["see_through"] <= nc.MAX_GAP_U, (cid, up)
    assert down["overlap"] <= nc.MAX_OVERLAP_U, (cid, down)
    assert down["see_through"] <= nc.MAX_GAP_U, (cid, down)


@pytest.mark.parametrize("cid", ALL)
def test_the_rise_limits_leave_the_ordinary_animation_alone_where_the_art_has_room(cid):
    lo, hi = vp.load(cid, 3.0).rise_limits
    assert lo <= 0.0 <= hi and lo >= -vp.NECK_SINK - 1e-9
    # ordinary motion (breath 0 to 1, a nod of 1.7, half a shrug of 3.6 = 1.8) is within the limits for the characters with a collar to spare
    if cid not in ("bear", "parrot"):
        assert hi >= 1.0, (cid, hi)


def test_head_rise_is_the_pose_value_inside_the_limits_and_the_shrug_is_counted():
    pr = vp.load("david", 3.0)
    lo, hi = pr.rise_limits
    sk = vp.solve(pr.g, {})
    assert pr.head_rise({"head_dy": 0.5}, sk) == pytest.approx(0.5)
    assert pr.head_rise({"head_dy": 99.0}, sk) == pytest.approx(hi)
    assert pr.head_rise({"head_dy": -99.0}, sk) == pytest.approx(lo)
    # a shrug already lifts the neck point by half of it: the head gets only what is left of the allowance
    assert pr.head_rise({"head_dy": 99.0, "shrug": 3.0}, sk) == pytest.approx(hi - 1.5)


# ----------------------------------------------------------------------------- Priya (the owner's frame)
def test_priya_regression_the_head_hangs_from_the_chin_and_the_neck_is_filled():
    pr = vp.load("priya", 3.0)
    assert pr.chin_pad > 10.0                              # the ponytail: the drawing's bottom edge is 13 units under the chin
    assert vp.load("david", 3.0).chin_pad < 2.0            # an ordinary head: the chin is the bottom edge
    m = nc.measure("priya")
    assert m["see_through"] == 0.0                         # was 23.0 units: the backdrop showed between chin and collar
    assert 5.0 <= m["neck"] <= 15.0                        # a skin neck of 5 to 15 percent of the head's height shows under the chin
    assert nc.style(m) == "neck"
    # the colour of the neck is her own skin, read from her head
    assert np.abs(np.array(m["skin"]) - np.array(pr.skin_head)).sum() < 30


def test_priya_in_the_scene_of_the_report_nothing_of_the_backdrop_shows_under_her_chin():
    # draw her at the scale of the owner's 9:16 frame over two different backdrops: the band under the chin must be the same pixels (it is her, not the backdrop)
    pr = vp.load("priya", 2.2)
    outs = []
    for bg in ((255, 0, 255, 255), (0, 255, 0, 255)):
        fr = Image.new("RGBA", (600, 700), bg)
        sk = pr.draw(fr, 300, 650)
        ny = 650 - sk["neck"][1] * 2.2
        outs.append(np.array(fr.convert("RGB"))[int(ny + 5):int(ny + 16), 292:309].astype(int))
    assert np.abs(outs[0] - outs[1]).max() == 0


def test_priya_was_a_hole_before(monkeypatch):
    # the instrument sees the old defect: with the old anchoring (the bottom edge of the drawing) and no filled notch she measures 23 units of backdrop under the chin
    monkeypatch.setattr(vp, "_chin_pad", lambda *a, **k: 0.0)
    monkeypatch.setattr(vp, "fill_neck", lambda t, *a, **k: t)
    vp.load.cache_clear()
    m = nc.measure("priya")
    assert nc.verdict(m) == "GAP" and m["see_through"] > 20.0, m
    for cid in ("nora", "mia"):
        assert nc.verdict(nc.measure(cid)) == "GAP", cid


def test_priya_is_drawn_as_tall_as_in_the_qa_video():
    # her size factor makes up the 13 units her head no longer floats: silhouette 273 x 1.04 = 284 against 286.4 x 0.99 = 283.5 in the QA video
    from engine import stage_plan as sp

    above = sp.silhouettes()["priya"]["above"]
    assert 270.0 <= above <= 276.0
    assert 282.0 <= above * pe.CAST["priya"]["size"] <= 286.0
    assert pe.CAST["priya"]["size"] == 1.04


@pytest.mark.skipif(not os.path.isdir(os.environ.get("VECTOR_SCENES_DIR", "/tmp/r206/pkgs") + "/tall_rainbow_vertical"), reason="the catalog package of the backdrop is not on this machine")
def test_the_saved_names_scene_renders_and_priya_has_a_neck_in_the_frame(monkeypatch):
    monkeypatch.setenv("VECTOR_SCENES_DIR", os.environ.get("VECTOR_SCENES_DIR", "/tmp/r206/pkgs"))
    from engine.renderer import Renderer

    tl = json.load(open(FIX))
    s = tl["scenes"][0]
    pe.release()
    im = Renderer(tl).frame_at(float(s["start"]) + 2.0).convert("RGB")
    assert im.size == (1080, 1920)
    a = np.array(im).astype(int)
    # Priya's chin (the face's lowest edge) is at about x 540, y 1040 in this frame; under it, down to the V of her scrubs (y 1062 to 1080), the centre column is skin or cloth, never
    # the blue of the sky or the cream of the house behind her
    col = a[1048:1066, 536:545].reshape(-1, 3)
    skin = np.array(vp.load("priya", 3.0).skin_head)
    near_skin = (np.abs(col - skin).sum(axis=1) < 60)
    sky = (col[:, 2] > col[:, 0] + 40)                      # blue dominates: backdrop
    assert near_skin.mean() > 0.6 and not sky.any(), (near_skin.mean(), col[:3])


# ----------------------------------------------------------------------------- the pieces
def test_chin_pad_is_the_empty_rows_under_the_lowest_pixel_in_the_middle():
    im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    for y in range(60):
        for x in range(30, 70):
            im.putpixel((x, y), (200, 150, 100, 255))
    for y in range(60, 85):                                  # a ponytail far from the middle goes lower than the chin
        for x in range(5, 12):
            im.putpixel((x, y), (10, 10, 10, 255))
    assert vp._chin_pad(im, 50, 1.0) == pytest.approx(40.0)   # 100 - 1 - 59 = 40: rows 60 to 99 are empty in the middle
    assert vp._chin_pad(Image.new("RGBA", (10, 10)), 5, 1.0) == 0.0


def test_fill_neck_fills_the_enclosed_notch_up_to_the_chin_and_leaves_the_open_sky_alone():
    w, h = 60, 80
    t = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for y in range(0, h):                                   # shoulders: solid from row 30; collar tips: columns 8-18 and 42-52 from row 10; a V notch 20-40 wide above row 50
        for x in range(w):
            if y >= 50 or (y >= 30 and not (20 <= x < 40)) or (y >= 10 and (8 <= x < 18 or 42 <= x < 52)):
                t.putpixel((x, y), (250, 250, 250, 255))
    out = vp.fill_neck(t, (200, 140, 100), 1.0, top_u=h - 5)
    a = np.array(out)
    assert tuple(a[40, 30, :3]) == (200, 140, 100) and a[40, 30, 3] == 255          # inside the notch: skin
    assert a[7, 30, 3] == 255 and tuple(a[7, 30, :3]) == (200, 140, 100)             # straight up to the chin line (top_u = 75 units over the waist = row 5)
    assert a[2, 30, 3] == 0                                                           # above the chin line: untouched
    assert a[20, 3, 3] == 0 and a[20, 57, 3] == 0                                    # beside the collar tips: untouched
    assert tuple(a[60, 30, :3]) == (250, 250, 250)                                    # the body is not repainted
    assert vp.fill_neck(Image.new("RGBA", (10, 10), (1, 1, 1, 255)), (0, 0, 0), 1.0).tobytes() == Image.new("RGBA", (10, 10), (1, 1, 1, 255)).tobytes()   # no notch: nothing to do


def test_only_head_and_only_body_together_are_the_whole_figure():
    pr = vp.load("priya", 2.0)
    full = Image.new("RGBA", (500, 700), (0, 0, 0, 0))
    pr.draw(full, 250, 650)
    h = Image.new("RGBA", (500, 700), (0, 0, 0, 0))
    pr.draw(h, 250, 650, only="head")
    b = Image.new("RGBA", (500, 700), (0, 0, 0, 0))
    pr.draw(b, 250, 650, only="body")
    comp = b.copy()
    comp.alpha_composite(h)
    # the hands are drawn after the head in the full figure, so the two differ only where a hand overlaps the head: compare the alpha silhouette
    assert np.array_equal(np.array(full)[..., 3] > 0, np.array(comp)[..., 3] > 0)
    assert h.getbbox()[3] < b.getbbox()[3]                 # the head layer ends above the feet


def test_presenter_json_neck_keys_are_known_and_sane():
    for cid in ALL:
        p = os.path.join(vp.DIR, cid, "presenter.json")
        if not os.path.exists(p):
            continue
        cfg = json.load(open(p))
        for k in cfg:
            if k.startswith("neck") or k == "chin_anchor":
                assert k in ("neck_drop", "neck_fill", "chin_anchor"), (cid, k)
        assert 0.0 <= float(cfg.get("neck_drop", 0.0)) <= 8.0
    assert json.load(open(os.path.join(vp.DIR, "priya", "presenter.json"))).get("neck_fill") is True
    assert json.load(open(os.path.join(vp.DIR, "bear", "presenter.json"))).get("neck_drop") == 2.5
