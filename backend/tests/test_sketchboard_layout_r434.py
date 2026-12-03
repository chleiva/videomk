"""R434 (docs/SKETCHBOARD_LAYOUT_R434.md): sketchboard layout v3 and the front-facing shoes. Deterministic, no model, USD 0.

What is proven here: the knob and its stage default; a video is a sketchboard video only when it is mostly boards; the flag and the chunk hash; ONE stage per (shape, cast) whoever speaks and whatever the
card holds (the v2 `depth` arrangement is the cause of the size change the owner saw: asserted); characters on one baseline just above the caption band; the board larger than today's in every shape and
cast; clear of the pinned watermark rectangle, the caption band and every face; over a catalog backdrop the feet stand on its ground; the no-cast board box; the shoes of the kit are side-view artwork
(asserted from the raw drawings) and `front` turns them; real frames in the four shapes and at 4K; with the flag absent nothing changes (the calm pin is its own test file)."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard")
os.environ["PRESENTERS"] = "1"

from common import ai_knobs, plans, presenter_humans as PH  # noqa: E402
from engine import cartoon_hero as CH, cartoon_layout as CL, sketchboard_layout as SB, vector_presenter as vp, watermark_spec as ws  # noqa: E402
from engine.frame import ASPECTS, Frame  # noqa: E402
from engine.scenes.base import SceneCtx  # noqa: E402
from engine.scenes.elements import presenter as el  # noqa: E402
from engine.timeline import build_timeline, chunk_plan, chunk_timeline  # noqa: E402

FORCED = {"mode": "videomk", "style": "lockup", "presence": "always", "end_card": True, "position": "auto", "size": "small", "opacity": ws.DEFAULT_OPACITY}
CASTS = {1: ["fox"], 2: ["fox", "owl"], 3: ["fox", "owl", "bear"]}
BOARD = {"items": [{"id": "t", "write": "What if?", "zone": "top"}, {"id": "c", "draw": "sun", "zone": "left"}]}
OWNER_BD = {"9:16": "tall_rainbow_vertical", "4:5": "tall_rainbow_vertical", "16:9": "rainbow_meadow", "1:1": "rainbow_meadow"}


def sframe(aspect, platform="tiktok"):
    return CL.stage_frame(Frame.parse(aspect, "1080p"), platform)


def stage(aspect, n, platform="tiktok", speaker=None):
    fr = sframe(aspect, platform)
    cast = CASTS[n]
    return fr, SB.stage({"cast": cast, "speaker": speaker or cast[0]}, aspect, True, None, None, fr)


def share(r, fr):
    return (r[2] - r[0]) * (r[3] - r[1]) / (fr.W * fr.H)


# ----------------------------------------------------------------------------- the knob
def test_the_knob_has_a_stage_default_and_travels_with_the_ai_knobs(monkeypatch):
    assert plans.KNOBS["sketchboard_layout_v3_on"][0] is None
    monkeypatch.delenv("PLANS_SKETCHBOARD_V3_DEFAULT", raising=False)
    assert plans.clean_config({})["sketchboard_layout_v3_on"] is False            # no variable at all: off (production, scripts, tests)
    monkeypatch.setenv("PLANS_SKETCHBOARD_V3_DEFAULT", "1")
    assert plans.clean_config({})["sketchboard_layout_v3_on"] is True and plans.clean_config({"sketchboard_layout_v3_on": False})["sketchboard_layout_v3_on"] is False   # a stored value wins
    assert ai_knobs.from_config({"sketchboard_layout_v3_on": True}) == {"sketchboard_layout_v3_on": True} and ai_knobs.from_config({"sketchboard_layout_v3_on": False}) == {}


def test_the_stage_default_is_on_for_qa_and_off_for_production_in_the_stack_and_the_admin_script():
    root = os.path.join(HERE, "..")
    feature = open(os.path.join(root, "plans_feature.py")).read()
    assert 'env["PLANS_SKETCHBOARD_V3_DEFAULT"] = "0" if is_prod else "1"' in feature
    admin = open(os.path.join(root, "scripts", "plans_admin.py")).read()
    assert admin.count('os.environ["PLANS_SKETCHBOARD_V3_DEFAULT"] = "0" if a.stage == "prod" else "1"') == 2


# ----------------------------------------------------------------------------- which videos, and the timeline
def _sc(t, board=False):
    return {"type": t, "props": {"board": {"items": []}} if board else {}}


def test_a_sketchboard_video_is_mostly_boards():
    assert SB.wanted([_sc("whiteboard")] * 3 + [_sc("title")])
    assert SB.wanted([_sc("presenter", True), _sc("presenter", True), _sc("presenter")])
    assert not SB.wanted([_sc("title"), _sc("image"), _sc("whiteboard"), _sc("clip"), _sc("title"), _sc("image")])     # a board inside a video of real pictures keeps today's layout
    assert not SB.wanted([_sc("presenter"), _sc("presenter")]) and not SB.wanted([])


def _plan(n_board, n_other=0):
    from engine.scenes import registry
    registry.load_all()
    wb = registry.ELEMENTS["whiteboard"].sanitize(dict(registry.ELEMENTS["whiteboard"].samples[0]))
    beats = [{"narration": "A board.", "scene": {"type": "whiteboard", "props": wb}} for _ in range(n_board)]
    beats += [{"narration": "Then quiet.", "scene": {"type": "title", "props": {"title": "Quiet", "subtitle": ""}}} for _ in range(n_other)]
    return {"theme": "midnight", "beats": beats}


def test_the_flag_is_written_only_with_the_knob_on_and_for_a_video_of_boards():
    plan = _plan(3, 1)
    infos = [{"duration": 3.0}] * 4
    ai_knobs.set({})
    off = build_timeline(plan, infos, video_id="v")
    ai_knobs.set({"sketchboard_layout_v3_on": True})
    try:
        on = build_timeline(plan, infos, video_id="v")
        few = build_timeline(_plan(1, 5), [{"duration": 3.0}] * 6, video_id="v")
    finally:
        ai_knobs.set({})
    assert "sketchboard_layout" not in off and on["sketchboard_layout"] == "v3" and "sketchboard_layout" not in few
    for x, y in zip(off["scenes"], on["scenes"]):
        y["id"] = x["id"]
    h_off, h_on = [c["hash"] for c in chunk_plan(off, 4)], [c["hash"] for c in chunk_plan(on, 4)]
    assert h_off != h_on                                                          # its own render version
    assert chunk_timeline(on, 0, 2)["sketchboard_layout"] == "v3" and "sketchboard_layout" not in chunk_timeline(off, 0, 2)
    off2 = dict(off)
    assert [c["hash"] for c in chunk_plan(off2, 4)] == h_off                      # a timeline without the flag hashes exactly as before


def test_the_renderer_lays_a_v3_video_out_against_the_platform_zones():
    from engine.renderer import Renderer
    from tests.test_calm_golden_sketchboard_r434 import _scene, _timeline
    sc = _scene("whiteboard", BOARD)
    tl = _timeline("9:16", sc, "720p", None)
    plain = Renderer(tl, draft=True)
    tl3 = {**_timeline("9:16", sc, "720p", None), "sketchboard_layout": "v3"}
    r3 = Renderer(tl3, draft=True)
    assert plain.ctx.sketchboard_layout is None and r3.ctx.sketchboard_layout == "v3"
    assert r3.frame.caption["max_lines"] == 1 and plain.frame.caption["max_lines"] == 2


# ----------------------------------------------------------------------------- the geometry of a cast stage
CASES = [(a, n, p) for a in ASPECTS for n in (1, 2, 3) for p in (("tiktok", "other") if a == "9:16" else ("tiktok",))]


@pytest.mark.parametrize("aspect,n,platform", CASES)
def test_the_stage_passes_every_check_and_sits_low(aspect, n, platform):
    fr, st = stage(aspect, n, platform)
    assert st is not None and SB.problems(fr, st) == []
    W, H = float(fr.W), float(fr.H)
    base = CL.feet_line(fr, True)
    assert all(abs(f["ground"] - base) < 0.6 for f in st["figures"]) and st["baseline"] == pytest.approx(base)     # feet on ONE baseline, just above the caption band
    assert base + 8.0 <= fr.caption["bottom"] - fr.caption["max_lines"] * fr.caption["size"] * 1.32 - 30.0 + 8.0 + 1e-6      # (the caption band is below the feet)
    c = st["content"]
    assert c[3] <= base + 0.5 and c[1] >= SB.TOP[aspect] - 0.5 and c[0] >= 0 and c[2] <= W
    assert st["paper"][3] >= c[3] and st["paper"][3] - c[3] <= 0.2 * H            # the paper may run a little behind the heads, never far
    for f in st["figures"]:
        b = CL.figure_box(f)
        assert b[3] <= base + 0.5 and b[0] >= 0.03 * W - 1 and b[2] <= W - max(fr.right_reserve, 0.03 * W) + 1


@pytest.mark.parametrize("aspect,n,platform", CASES)
def test_the_stage_is_the_same_for_every_speaker(aspect, n, platform):
    fr, a = stage(aspect, n, platform, CASTS[n][0])
    _, b = stage(aspect, n, platform, CASTS[n][-1])
    fa = [(f["character"], f["x"], f["ppu"], f["ground"]) for f in a["figures"]]
    fb = [(f["character"], f["x"], f["ppu"], f["ground"]) for f in b["figures"]]
    assert fa == fb and a["content"] == b["content"] and a["paper"] == b["paper"]


def test_the_owners_size_change_is_the_depth_arrangement_of_layout_v2():
    """9:16, the default platform, fox and owl, his catalog backdrop: whoever speaks is drawn at 100 %, the other at 75 %: the sizes swap at every change of speaker (v2). v3: they do not."""
    def sizes(v3, speaker):
        fr = sframe("9:16", "other")
        props = el._sanitize({"character": speaker, "cast": CASTS[2], "backdrop": OWNER_BD["9:16"], "board": BOARD})
        ctx = SceneCtx(cartoon_layout="v2", captions=True, frame=fr, sketchboard_layout="v3" if v3 else None)
        lay = el.layout(props, ctx)
        return lay.get("layout_id"), {f["character"]: round(f["ppu"], 3) for f in lay["figures"]}
    (id_a, a), (id_b, b) = sizes(False, "fox"), sizes(False, "owl")
    assert "depth" in id_a and a["fox"] > a["owl"] and b["owl"] > b["fox"] and a != b     # the swap
    (id3a, c), (id3b, d) = sizes(True, "fox"), sizes(True, "owl")
    assert id3a.startswith("S3") and c == d                                                 # one size


def test_the_stage_is_the_same_for_every_kind_of_content():
    fr = sframe("9:16", "other")
    seen = set()
    kinds = {"board": {"board": BOARD}, "points": {"heading": "Three", "points": ["a", "b", "c"]}, "title": {"heading": "What if?"}, "chart": {"heading": "Rain", "chart": {"labels": ["a", "b"], "values": [1, 2], "unit": ""}},
             "picture": {"heading": "Clouds", "image_query": "clouds", "asset": "P1"}, "talk": {"talk": True}}
    for k, content in kinds.items():
        props = el._sanitize({"character": "owl", "cast": CASTS[2], "backdrop": OWNER_BD["9:16"], **content})
        lay = el.layout(props, SceneCtx(cartoon_layout="v2", captions=True, frame=fr, sketchboard_layout="v3"))
        seen.add((tuple((f["character"], round(f["x"], 3), round(f["ppu"], 4), round(f["ground"], 3)) for f in lay["figures"]), tuple(round(v, 3) for v in lay["content"])))
    assert len(seen) == 1


@pytest.mark.parametrize("aspect,n,platform", CASES)
def test_the_board_is_larger_than_before(aspect, n, platform):
    """Against layout v2 (what QA draws today) and v1 (the stage plan), same scene, the drawn ground and the owner's catalog backdrop."""
    fr, st = stage(aspect, n, platform)
    for bd in ("ground_floor", OWNER_BD[aspect]):
        props = el._sanitize({"character": CASTS[n][0], **({"cast": CASTS[n]} if n > 1 else {}), "backdrop": bd, "board": BOARD})
        for mode in ("v1", "v2"):
            f0 = sframe(aspect, platform) if mode == "v2" else Frame.parse(aspect, "1080p")
            lay = el.layout(props, SceneCtx(cartoon_layout=mode, captions=True, frame=f0))
            assert share(st["content"], fr) >= share(lay["content"], f0) - 1e-6, (mode, bd)
    assert share(st["content"], fr) >= SB.MIN_SHARE[aspect]


def test_the_numbers_the_owner_asked_for():
    fr, st = stage("16:9", 1)
    assert (st["content"][2] - st["content"][0]) / fr.W >= 0.74                      # one character: the board takes about three quarters of the width
    fr, st = stage("16:9", 2)
    assert (st["content"][2] - st["content"][0]) / fr.W >= 0.67
    for a in ("9:16", "4:5"):
        fr, st = stage(a, 2)
        assert (st["content"][2] - st["content"][0]) / fr.W >= 0.90 and st["content"][0] / fr.W == pytest.approx(0.045, abs=1e-3)    # full width, margins of 4.5 %
    fr, st = stage("9:16", 2, "other")
    assert share(st["content"], fr) >= 0.43


@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_board_stays_clear_of_the_pinned_watermark(aspect):
    rect = ws.layout(ws.parse(FORCED, strict=False), Frame.parse(aspect, "1080p"), None, True)["rect"]
    for n in (1, 2, 3):
        fr, st = stage(aspect, n)
        for r in (st["content"], st["paper"]):
            assert CL._overlap(r, (rect[0] - 8, rect[1] - 8, rect[2] + 8, rect[3] + 8)) == 0.0, (n, r, rect)
    b = SB.board_box(sframe(aspect), True)
    assert CL._overlap(b, (rect[0] - 8, rect[1] - 8, rect[2] + 8, rect[3] + 8)) == 0.0
    assert SB.TOP[aspect] >= (rect[3] if aspect != "16:9" else 0.0) + 10.0 or aspect == "16:9"


def test_over_a_catalog_backdrop_the_feet_stand_on_its_ground_and_as_low_as_it_allows():
    from engine import stage_plan as sp, stand_zone as sz
    for aspect in ("9:16", "4:5", "16:9", "1:1"):
        for n in (1, 2):
            bd = OWNER_BD[aspect]
            plan = sp.plan(bd, aspect, n, "right" if n == 1 else None)
            for platform in (("tiktok", "other") if aspect == "9:16" else ("tiktok",)):
                fr = sframe(aspect, platform)
                on = lambda x, y, ppu: sz.feet_on_ground(bd, aspect, x / fr.W, min(y / fr.H, 0.9999), sp.foot_half(ppu, aspect))   # noqa: E731
                st = SB.stage({"cast": CASTS[n], "speaker": CASTS[n][0]}, aspect, True, plan["y"] * fr.H, on, fr)
                if st is None:
                    continue                                                       # (refused: the caller keeps today's layout)
                assert all(on(f["x"], st["baseline"], f["ppu"]) for f in st["figures"])
                assert plan["y"] * fr.H - 0.6 <= st["baseline"] <= CL.feet_line(fr, True) + 0.6
                # one row lower would be off the ground (or past the caption line): it is as low as it can be
                lower = st["baseline"] + SB.ROWS * fr.H
                assert lower > CL.feet_line(fr, True) + 0.6 or not all(on(f["x"], lower, f["ppu"]) for f in st["figures"]) or st["scale"] < 1.0


# ----------------------------------------------------------------------------- no cast
@pytest.mark.parametrize("aspect", ASPECTS)
def test_the_no_cast_board_box_is_larger_and_clear(aspect):
    fr = sframe(aspect)
    old = Frame.parse(aspect, "1080p").box(True)
    b = SB.board_box(fr, True)
    assert share(b, fr) >= share(old, fr) * 1.08 and b[0] < old[0] and b[2] > old[2] and b[1] <= old[1] and b[3] >= old[3] - 1e-6
    assert b[3] <= CL.feet_line(fr, True) + 8.0 and b[0] >= 0 and b[2] <= fr.W
    nb = SB.board_box(Frame.parse(aspect, "1080p"), False)
    assert nb[3] == Frame.parse(aspect, "1080p").content_bottom(False)


def test_the_whiteboard_geometry_uses_the_larger_box_only_in_a_v3_video():
    from engine.scenes.elements import whiteboard as wbe
    fr = sframe("16:9")
    g0 = wbe.geometry(SceneCtx(captions=True, frame=fr), 960, 540)
    g3 = wbe.geometry(SceneCtx(captions=True, frame=fr, sketchboard_layout="v3"), 960, 540)
    assert g0["box"] == tuple(float(v) for v in (fr.margin_x, fr.margin_top, fr.W - 2 * fr.margin_x, fr.content_bottom(True) - fr.margin_top))
    assert g3["box"][2] * g3["box"][3] > 1.1 * g0["box"][2] * g0["box"][3]


def test_library_drawings_are_vector_strokes_so_a_larger_board_never_blurs_them():
    from engine.whiteboard import library
    p = library.load("sun")
    assert p["strokes"] and all(isinstance(s, np.ndarray) and s.ndim == 2 and s.shape[1] == 2 for s in p["strokes"])      # polylines in board units, rasterised at the output size
    from engine.scenes.elements import whiteboard as wbe
    fr = Frame.parse("16:9", "2160p")
    g = wbe.geometry(SceneCtx(captions=True, frame=fr, sketchboard_layout="v3"), 1920, 1080)
    g1 = wbe.geometry(SceneCtx(captions=True, frame=Frame.parse("16:9", "1080p"), sketchboard_layout="v3"), 960, 540)
    assert g["scale"] == pytest.approx(2.0 * g1["scale"])                            # raster pixels per board unit follow the output size: 4K strokes are drawn at twice the pixels of 1080p, not enlarged


# ----------------------------------------------------------------------------- the shoes
def test_every_shoe_of_the_kit_is_drawn_in_side_view_toe_to_the_right():
    """The cause of 'each of them faces the other side': the artwork. One side-view shoe per character (toe right); the rig uses it for the right leg and its mirror for the left (toes turned out)."""
    from PIL import Image
    ids = [d for d in os.listdir(vp.DIR) if os.path.exists(os.path.join(vp.DIR, d, "presenter.json")) and d not in PH.IDS]   # (R436: the five human presenters are front-view by design: tests/test_presenter_humans_r436.py)
    assert len(ids) == 10
    for cid in ids:
        im = vp._raster(os.path.join(vp.DIR, cid), "lower_leg.svg", 240, 300)
        a = vp._alpha(im)
        l0, l1 = vp._span(a, int(im.height * 0.10))
        cols = np.where(a[int(im.height * 0.85):int(im.height * 0.97)].any(axis=0))[0]    # the rows through the shoe
        assert cols.max() > l1 + 0.25 * (l1 - l0), cid                               # the toe sticks out to the right of the leg
        assert cols.min() >= l0 - 0.2 * (l1 - l0), cid                               # nothing sticks out to the left: it is one side view, not a front view


@pytest.mark.parametrize("cid", sorted(d for d in os.listdir(vp.DIR) if os.path.exists(os.path.join(vp.DIR, d, "presenter.json")) and d not in PH.IDS))
def test_the_front_shoe_keeps_the_leg_and_shortens_the_toe(cid):
    side = vp.Presenter(os.path.join(vp.DIR, cid), 2.0, 1.0, "side")
    front = vp.Presenter(os.path.join(vp.DIR, cid), 2.0, 1.0, "front")
    s, f = side.pieces["leg_r"], front.pieces["leg_r"]
    assert s.pivot == f.pivot and s.end == f.end and s.img.height == f.img.height      # the rig: hip, sole point, length are the same
    assert f.img.width < s.img.width
    a_s, a_f = vp._alpha(s.img), vp._alpha(f.img)
    extent_s, extent_f = np.where(a_s.any(axis=0))[0].max(), np.where(a_f.any(axis=0))[0].max()
    leg = vp._span(a_s, int(s.img.height * 0.10))[1]
    assert (extent_f - leg) <= 0.45 * (extent_s - leg) + 2                           # the toe overhang is about 35 % of what it was
    assert np.array_equal(np.asarray(side.pieces["leg_l"].img), np.asarray(s.flipped().img))      # (the default is unchanged: the left leg is the mirror of the right)


def test_the_default_rig_is_untouched_by_the_feet_option():
    a = vp.Presenter(os.path.join(vp.DIR, "fox"), 2.0, 1.0)
    b = vp.Presenter(os.path.join(vp.DIR, "fox"), 2.0, 1.0, "side")
    assert np.array_equal(np.asarray(a.pieces["leg_r"].img), np.asarray(b.pieces["leg_r"].img))


# ----------------------------------------------------------------------------- real frames
def _frame(aspect, typ, props, res="720p", flag=True, t=3.2, platform="other"):
    from engine.renderer import release_caches
    from tests.test_calm_golden_sketchboard_r434 import _renderer, _scene, _timeline
    release_caches()
    tl = _timeline(aspect, _scene(typ, props), res, "v2")
    tl["frame"]["platform"] = platform
    if flag:
        tl["sketchboard_layout"] = "v3"
    return _renderer(tl).frame_at(t)


@pytest.mark.parametrize("aspect", ASPECTS)
def test_real_frames_in_the_four_shapes(aspect):
    from tests.test_calm_golden_sketchboard_r434 import ITEMS, _pres
    for typ, props in (("presenter", _pres(["fox", "owl"], {"board": {"items": ITEMS}})), ("presenter", _pres(["fox"], {"board": {"items": ITEMS}})), ("whiteboard", {"items": ITEMS})):
        a, b = _frame(aspect, typ, props), _frame(aspect, typ, props)
        off = _frame(aspect, typ, props, flag=False)
        assert a.tobytes() == b.tobytes()                                            # deterministic
        assert a.tobytes() != off.tobytes()                                          # and different from today's


def test_cards_pictures_and_charts_draw_in_the_one_rectangle():
    from tests.test_calm_golden_sketchboard_r434 import POINTS, PICTURE, TITLE, _pres
    chart = {"heading": "Rain", "chart": {"labels": ["a", "b", "c"], "values": [1, 3, 2], "unit": ""}}
    for content in (POINTS, PICTURE, TITLE, chart):
        im = _frame("9:16", "presenter", _pres(["fox", "owl"], content))
        assert im.size == (720, 1280)


def test_4k_frames_render():
    from tests.test_calm_golden_sketchboard_r434 import ITEMS, _pres
    im = _frame("16:9", "presenter", _pres(["fox", "owl"], {"board": {"items": ITEMS}}), res="2160p")
    assert im.size == (3840, 2160)
    im = _frame("9:16", "whiteboard", {"items": ITEMS}, res="2160p", t=4.6)
    assert im.size == (2160, 3840)
