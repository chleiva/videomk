"""R437 (docs/PRESENTER_BACKDROPS_R437.md): five business-casual presenter backdrops, four shapes each, shipped as JPEG packages in engine/assets/presenter_backdrops/.

Deterministic and offline: pixels, JSON, geometry. No model call. What is pinned:
  * the registry contract: every backdrop in every shape, sizes, manifest, one raster layer, a valid ground mask and a stage plan, a hidden catalog item;
  * readability: the board paper (251, 248, 243), a white chip and the caption chip (white text on the theme's caption box) over the real pixels of every backdrop and shape, measured with WCAG luminance;
  * the calm zones: the pinned watermark rectangle (gradient under 0.5 grey levels per pixel, luma standard deviation under 19) and the caption band (no hard texture);
  * every backdrop that existed before R437 is byte-identical: 159 zone entries, 61 stage-plan entries and 157 catalog items (sha256 of each, tests/fixtures/presenter_backdrops_r437_existing.json);
  * the knob `presenter_backdrops_on` hides the new items when off and lists them when on.
"""
import hashlib
import json
import os

import numpy as np
import pytest
from PIL import Image

from common import ai_knobs, vector_catalog as vc
from engine import stand_zone as sz
from engine import vector_scene as vs
from engine.frame import _DESIGN
from engine.scenes.elements import _locator
from engine.theme import THEMES

HERE = os.path.dirname(os.path.abspath(__file__))
COMMON = os.path.join(HERE, "..", "lambdas", "common")
ASSETS = vs.PRESENTER_DIR
FIXTURE = os.path.join(HERE, "fixtures", "presenter_backdrops_r437_existing.json")

BACKDROPS = ["office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral"]
SHAPES = {"16:9": (2048, 1152, "16x9"), "9:16": (1152, 2048, "9x16"), "1:1": (1536, 1536, "1x1"), "4:5": (1280, 1600, "4x5")}
CASES = [(b, s) for b in BACKDROPS for s in SHAPES]
MAX_KB = 200            # one shipped picture
MAX_TOTAL_MB = 3.0      # all twenty
PAPER = (251, 248, 243)
WHITE = (255, 255, 255)
# the caption band in design px (docs/SKETCHBOARD_LAYOUT_R434.md, section 1.3): two lines up to the bottom of the band; 9:16 from the platform's raised band to the lowest one
CAPTION_BAND = {"16:9": (858, 1010), "9:16": (1450, 1840), "1:1": (858, 1020), "4:5": (1122, 1290)}


def pid(b, s):
    return f"{b}_{SHAPES[s][2]}"


def load_rgb(b, s):
    return np.asarray(Image.open(os.path.join(ASSETS, pid(b, s), "bg.jpg")).convert("RGB"))


def lin(a):
    a = np.asarray(a, dtype=np.float64) / 255.0
    return np.where(a > 0.04045, ((a + 0.055) / 1.055) ** 2.4, a / 12.92)


def luma(rgb):
    l = lin(rgb)
    return 0.2126 * l[..., 0] + 0.7152 * l[..., 1] + 0.0722 * l[..., 2]


def contrast(l1, l2):
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def zones():
    return json.load(open(os.path.join(COMMON, "vector_stand_zones.json")))["zones"]


def plans():
    return json.load(open(os.path.join(COMMON, "vector_stage_plans.json")))["plans"]


def index_items():
    return json.load(open(os.path.join(COMMON, "vector_catalog_index.json")))


def boards_of(o, out):
    if isinstance(o, dict):
        if isinstance(o.get("board"), list):
            out.append(o["board"])
        for v in o.values():
            boards_of(v, out)
    return out


# ----------------------------------------------------------------------------- the registry contract
@pytest.mark.parametrize("b,s", CASES)
def test_every_backdrop_is_shipped_in_every_shape(b, s):
    w, h, suf = SHAPES[s]
    d = os.path.join(ASSETS, pid(b, s))
    man = json.load(open(os.path.join(d, "manifest.json")))
    a, c = (int(x) for x in s.split(":"))
    assert man["name"] == pid(b, s) and man["aspect"] == [a, c] and man["source_size"] == [w, h]
    assert len(man["layers"]) == 1 and man["layers"][0]["raster"] is True and man["layers"][0]["file"] == "bg.jpg"
    jp = os.path.join(d, "bg.jpg")
    assert os.path.getsize(jp) <= MAX_KB * 1024
    with Image.open(jp) as im:
        assert im.format == "JPEG" and im.size == (w, h) and im.mode == "RGB"


def test_the_twenty_pictures_stay_small():
    total = sum(os.path.getsize(os.path.join(ASSETS, pid(b, s), "bg.jpg")) for b, s in CASES)
    assert total <= MAX_TOTAL_MB * 1024 * 1024
    assert sorted(os.listdir(ASSETS)) == sorted(pid(b, s) for b, s in CASES)   # nothing else ships there


@pytest.mark.parametrize("b,s", CASES)
def test_the_package_loads_and_draws_a_frame_of_its_shape(b, s):
    w, h, _ = SHAPES[s]
    sc = vs.VectorScene(os.path.join(ASSETS, pid(b, s)), 540, int(round(540 * h / w)))
    fr = sc.frame(0.5, 1.0)
    assert fr.size == (540, int(round(540 * h / w)))
    assert np.asarray(fr.convert("L")).std() > 10   # a picture, not a blank


@pytest.mark.parametrize("b,s", CASES)
def test_the_ground_is_valid_and_a_figure_can_stand_on_it(b, s):
    z = zones()[pid(b, s)]
    assert z["usable"] is True and z["native"] == s and z["served"] == [s]
    poly = z["ground"][0]
    assert all(0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 for x, y in poly)
    top = poly[0][1]
    assert 0.55 <= top <= 0.80
    for hz in z["hazards"]:
        assert all(0.0 <= x <= 1.0 and top - 1e-6 <= y <= 1.0 for x, y in hz)
    m = sz._mask(pid(b, s), s)
    assert m is not None and m.dtype == bool
    assert 0.15 <= m.mean() <= 0.45                      # the clean floor: a fifth to two fifths of the frame
    assert m[-1].mean() >= 0.7                           # the bottom edge is almost all ground (hazards are small)
    assert not m[: int(0.5 * m.shape[0])].any()          # no ground in the top half
    # one mannequin in the middle of the clean floor (below the hazards): feet inside the mask
    feet_y = min(0.97, top + 0.20)
    assert any(sz.feet_on_ground(pid(b, s), s, x, feet_y, 0.04) for x in np.linspace(0.3, 0.7, 9))


@pytest.mark.parametrize("b,s", CASES)
def test_a_stage_plan_exists_for_one_to_four_characters(b, s):
    pl = plans()[pid(b, s)][s]
    assert pl["casts"][:1] == [1] and len(pl["casts"]) >= 2
    rects = boards_of(pl, [])
    assert rects
    for x0, y0, x1, y1 in rects:
        assert 0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0
    assert 0.5 <= pl["y"] <= 0.97   # the feet row


def test_the_catalog_items_exist_hidden_with_one_shape_each():
    items = {it["id"]: it for it in index_items()["items"]}
    for b, s in CASES:
        it = items[pid(b, s)]
        assert it["knob"] == "presenter_backdrops_on" and it["aspects"] == [s] and it["kind"] == "raster" and it["layers"] == 1
        assert it["category"] == "business" and "presenter" in it["tags"] and it["title"] and it["topics"]
        assert it["palette"] and all(c.startswith("#") for c in it["palette"])


# ----------------------------------------------------------------------------- the knob hides them
def test_the_knob_hides_the_items_when_off_and_lists_them_when_on():
    ids = {pid(b, s) for b, s in CASES}
    try:
        vc.load_index.cache_clear()
        ai_knobs.set({})
        off = {it["id"] for it in vc.load_index()["items"]}
        assert not (off & ids) and len(off) == 163   # 157 before R437, plus the six tall backdrops drawn in code (R458)
        ai_knobs.set({"presenter_backdrops_on": True})
        on = {it["id"] for it in vc.load_index()["items"]}
        assert ids <= on and len(on) == 163 + 20
        assert {it["id"] for it in vc.load_index(hidden=True)["items"]} == on          # the build scripts and tests see all
        ai_knobs.set({"presenter_backdrops_on": False})
        assert not ({it["id"] for it in vc.load_index()["items"]} & ids)
    finally:
        ai_knobs.set({})
        vc.load_index.cache_clear()


def test_every_backdrop_has_its_two_search_vectors():
    """Made with Cohere Embed v4 (Bedrock) by scripts/presenter_backdrops_r437_vectors.py: 1024 d each, so a topic finds a backdrop on QA (and never in production, where the knob hides the items)."""
    its = [it for it in vc.load_index(hidden=True)["items"] if it["id"] in {pid(b, s) for b, s in CASES}]
    assert len(its) == 20
    for it in its:
        assert len(it["vi"]) == 1024 and len(it["vt"]) == 1024 and "vectors" not in it
        assert 0.5 < sum(x * x for x in it["vt"]) ** 0.5 < 2.0   # a real embedding, not zeros


def test_the_knob_is_a_known_plan_knob_with_a_stage_default():
    from common import plans

    assert "presenter_backdrops_on" in plans.KNOBS and "presenter_backdrops_on" in ai_knobs.BOOL


def test_the_existing_backdrops_are_byte_identical():
    fx = json.load(open(FIXTURE))

    def h(o):
        return hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    z, p, idx = zones(), plans(), {it["id"]: it for it in index_items()["items"]}
    assert len(fx["zones"]) == 159 and len(fx["plans"]) == 61 and len(fx["index"]) == 157
    assert {k: h(z[k]) for k in fx["zones"]} == fx["zones"]
    assert {k: h(p[k]) for k in fx["plans"]} == fx["plans"]
    assert {k: h(idx[k]) for k in fx["index"]} == fx["index"]
    new_ids = {pid(b, s) for b, s in CASES}
    new_ids |= {"tall_city_street", "tall_classroom", "tall_forest_clearing", "tall_harbour_quay", "tall_moon_surface", "tall_mountain_village"}   # R458: six tall backdrops drawn in code, added after R437
    assert set(z) - set(fx["zones"]) == new_ids and set(p) - set(fx["plans"]) == new_ids and set(idx) - set(fx["index"]) == new_ids


# ----------------------------------------------------------------------------- readability over the real pixels
@pytest.mark.parametrize("b,s", CASES)
def test_the_board_paper_and_a_white_chip_keep_an_edge_against_the_backdrop(b, s):
    """Over the rectangles the stage plan hangs a board in (every cast size): the paper (251, 248, 243) against the median luminance of the picture behind it at least 1.30 : 1, and against the brightest
    tenth still at least 1.15 : 1; a white chip (255) the same with a little less (1.28 / 1.13). A board has an outline and a shadow on top of this; the numbers keep the paper from dissolving into the wall."""
    im = load_rgb(b, s)
    y = luma(im)
    h, w = y.shape
    lp, lw_ = float(luma(np.array(PAPER))), float(luma(np.array(WHITE)))
    rects = boards_of(plans()[pid(b, s)][s], [])
    assert rects
    for x0, y0, x1, y1 in rects:
        r = y[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        med, p90 = float(np.median(r)), float(np.percentile(r, 90))
        assert contrast(lp, med) >= 1.30, (b, s, "median", contrast(lp, med))
        assert contrast(lp, p90) >= 1.15, (b, s, "p90", contrast(lp, p90))
        assert contrast(lw_, med) >= 1.28 and contrast(lw_, p90) >= 1.13


def _composite(bg, fill):
    a = fill[3] / 255.0
    return tuple(a * f + (1 - a) * c for f, c in zip(fill[:3], bg))


@pytest.mark.parametrize("b,s", CASES)
def test_the_caption_chip_reads_over_the_brightest_pixel_of_the_band(b, s):
    """White caption text on the theme's caption box (alpha 205 to 225 of 255) over the BRIGHTEST pixel of the caption band of this shape: at least 7 : 1 for every theme a video can have."""
    im = load_rgb(b, s)
    h, w = im.shape[:2]
    dh = _DESIGN[s][1]
    c0, c1 = CAPTION_BAND[s]
    band = im[int(c0 / dh * h):int(c1 / dh * h)]
    yb = luma(band)
    bright = band.reshape(-1, 3)[int(np.argmax(yb))]
    for th in THEMES.values():
        chip = _composite(tuple(float(v) for v in bright), th.caption_bg)
        assert contrast(float(luma(np.array(th.caption_text))), float(luma(np.array(chip)))) >= 7.0, (b, s, th.name)


# ----------------------------------------------------------------------------- the calm zones
def grad_and_std(rgb):
    y = np.asarray(Image.fromarray(rgb).convert("L"), dtype=np.float64)
    gy, gx = np.gradient(y)
    return float(np.hypot(gx, gy).mean()), float(y.std())


@pytest.mark.parametrize("b,s", CASES)
def test_the_pinned_watermark_rectangle_is_calm(b, s):
    """The VideoMK lockup (engine/scenes/elements/_locator._WM_RECTS, pinned by tests/test_watermark_r408.py) lies on a calm patch: mean gradient under 0.5 grey levels per pixel, luma std under 19,
    measured on the SHIPPED JPEG over the pinned rectangle itself (the patch is made a margin larger for the push-in and the pan)."""
    im = load_rgb(b, s)
    h, w = im.shape[:2]
    dw, dh = _DESIGN[s]
    x0, y0, x1, y1 = _locator._WM_RECTS[s]
    g, sd = grad_and_std(im[int(y0 / dh * h):int(np.ceil(y1 / dh * h)), int(x0 / dw * w):int(np.ceil(x1 / dw * w))])
    assert g < 0.5, (b, s, g)
    assert sd < 19.0, (b, s, sd)


@pytest.mark.parametrize("b,s", CASES)
def test_the_watermark_stays_calm_through_the_push_in_and_the_pan(b, s):
    """The same over the rectangle grown by 2 percent of the width and height (the picture moves under the mark by up to that much during a scene)."""
    im = load_rgb(b, s)
    h, w = im.shape[:2]
    dw, dh = _DESIGN[s]
    x0, y0, x1, y1 = _locator._WM_RECTS[s]
    m = 0.02
    g, sd = grad_and_std(im[max(0, int((y0 / dh - m) * h)):int(np.ceil((y1 / dh + m) * h)), max(0, int((x0 / dw - m) * w)):int(np.ceil((x1 / dw + m) * w))])
    assert g < 0.5 and sd < 19.0, (b, s, g, sd)


@pytest.mark.parametrize("b,s", CASES)
def test_the_caption_band_has_no_hard_texture(b, s):
    """The band the captions sit in is floor: a mean gradient under 2.2 grey levels per pixel (the wooden floor of the home office is the busiest, about 2; the others are under 1.2)."""
    im = load_rgb(b, s)
    h = im.shape[0]
    dh = _DESIGN[s][1]
    c0, c1 = CAPTION_BAND[s]
    g, _ = grad_and_std(im[int(c0 / dh * h):int(c1 / dh * h)])
    assert g < 2.2, (b, s, g)


def test_the_build_script_is_reproducible_from_its_selection():
    """selection.json names a candidate for every (backdrop, shape); the manifest records the sha256 of every shipped picture and they match the files."""
    sel = json.load(open(os.path.join(HERE, "..", "..", "docs", "presenter_backdrops_r437", "selection.json")))
    man = json.load(open(os.path.join(HERE, "..", "..", "docs", "presenter_backdrops_r437", "manifest.json")))["items"]
    for b, s in CASES:
        assert sel[b][s]["file"] and sel[b][s]["ground"]["top"] > 0
        rec = man[pid(b, s)]
        jp = os.path.join(ASSETS, pid(b, s), "bg.jpg")
        assert hashlib.sha256(open(jp, "rb").read()).hexdigest() == rec["shipped"]["sha256"]
        assert rec["post"]["jpeg_quality"] == 90 and rec["post"]["watermark_patch"]["after"][0] < 0.5 and rec["post"]["watermark_patch"]["after"][1] < 19
        assert rec["generation"]["model"] and rec["generation"]["prompt"]


# ----------------------------------------------------------------------------- the sketchboard v3 stage fits every backdrop
@pytest.mark.parametrize("b,s", CASES)
@pytest.mark.parametrize("cast", [["ines"], ["ines", "david"], ["ines", "david", "priya"]])
def test_the_v3_sketchboard_stage_is_found_for_one_to_three_characters(b, s, cast):
    """The real layout (engine/sketchboard_layout.stage, the call engine/scenes/elements/presenter.py makes) finds a stage over every backdrop and shape with the feet on the ground mask
    (a ground hazard at the frame's edge once refused the 16:9 office and glass room with one character)."""
    from engine import cartoon_layout as CL
    from engine import sketchboard_layout as SB
    from engine import stage_plan as sp
    from engine.frame import Frame

    p = pid(b, s)
    fr = CL.stage_frame(Frame.parse(s, "1080p"), "tiktok")
    plan = sp.plan(p, s, len(cast), None)
    assert plan is not None
    on_ground = lambda x, y, ppu: sz.feet_on_ground(p, s, x / fr.W, min(y / fr.H, 0.9999), sp.foot_half(ppu, s))   # noqa: E731
    st = SB.stage({"cast": cast, "speaker": cast[0]}, s, True, plan["y"] * fr.H, on_ground, fr)
    assert st is not None and st["share"] >= SB.MIN_SHARE[s]
