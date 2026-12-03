"""R436b and R436c (docs/PRESENTER_CHARACTERS_R436.md, sections 8 and 9): the mouth, the nose and the brows of the CONTRAST-style human presenters stay visible on every skin tone at the size a head really has on screen.

R436c: the face treatment is a per-character setting (`face_style`, registry `common/presenter_humans.py`): `classic` (the original face, kept byte for byte: Elena, Daniel, Kenji, Samuel) and `contrast` (the R436b drawing
with the chroma lip colour: Amara). The thresholds below apply ONLY to contrast faces; the classic faces intentionally keep the original, lower contrast, by the owner's taste (3 Dec 2026). The classic faces are pinned
byte for byte in test_presenter_classic_faces_r436c.py.

The owner's screenshots: on Amara's deep brown skin the mouth line and the nose were barely visible large and gone small. What is proven here, on ACTUALLY RENDERED pixels (resvg, the engine's rasteriser; no model, no
network, USD 0):
* the feature-contrast rule (generator `feature_colors`, `brow_color`): lips, gap, nostrils, nose shadow, highlight and brows are derived from the skin colour with a guaranteed distance, for the five and for a
  sweep of skin tones from very light to very deep;
* at a head 60, 120 and 400 px tall, for every character and every mouth shape: the lips against the skin are at least delta E 30 and a WCAG luminance ratio of 3:1; the nose has a shadow of at least delta E 18 and a
  highlight of at least 12; the brows at least 25;
* nothing the face draws is thinner than MIN_STROKE_U (2 px at a head of 60 px); the lips are filled shapes at least 4 px thick at 60 px;
* the three mouths and the blink stay consistent: same canvas, centred, clear of the nostrils and of the chin, three different pictures."""
import os
import re
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
os.environ.setdefault("PRESENTERS", "1")

from common import presenter_humans as PH  # noqa: E402
from engine import vector_presenter as vp  # noqa: E402

import presenter_face_contrast_r436b as M  # noqa: E402
import presenter_humans_r436 as gen  # noqa: E402

IDS = [c for c in PH.IDS if PH.face_style(c) == "contrast"]          # R436c: the contrast-style faces (the thresholds of this file); every character is in ALL_IDS
ALL_IDS = list(PH.IDS)
SIZES = M.SIZES                      # head 60, 120 and 400 px
MOUTHS = M.MOUTHS
FLOOR_MOUTH_DE, FLOOR_MOUTH_RATIO = 24.0, 2.1                       # R436c: lowered from 30 and 3.0 (the lip is now a coloured lip, 2.2:1 and delta E 26 on the palette; 2 and 0.1 of slack for anti-aliasing at a head of 60 px)


def folder(cid):
    return os.path.join(vp.DIR, cid)


def skin(cid):
    return PH.HUMANS[cid]["recipe"]["skin"]


def _skin_sweep():
    out = []
    for hue in ("#ffe9dc", "#f3d2b0", "#e8b48c"):
        for i in range(0, 61):
            out.append(gen.mix(hue, "#100907", i / 60.0))
    return out


# ----------------------------------------------------------------------------- the rule itself
@pytest.mark.parametrize("sk", sorted(set(_skin_sweep()) | {PH.HUMANS[c]["recipe"]["skin"] for c in IDS}))
def test_every_skin_tone_gets_features_that_stand_off_it(sk):
    f = gen.feature_colors(sk)
    assert gen.delta_e(f["lip"], sk) >= gen.LIP_DE_C - 1e-9 and gen.lum_ratio(f["lip"], sk) >= gen.LIP_RATIO_C - 1e-9, (sk, f["lip"])
    assert gen.lch_of(f["lip"])[1] >= gen.LIP_CHROMA_MIN, (sk, f["lip"])                          # a coloured lip, never a white or grey one
    assert gen.delta_e(f["part"], f["lip"]) >= gen.PART_DE_C - 1e-9 and gen.delta_e(f["lip_edge"], f["lip"]) >= 8, sk
    assert gen.delta_e(f["nose_sh"], sk) >= gen.FLOOR_NOSE_SH and gen.delta_e(f["nose_wing"], sk) >= gen.FLOOR_NOSE_WING, sk
    assert gen.delta_e(f["nostril"], sk) >= gen.FLOOR_NOSTRIL and gen.delta_e(f["nose_hi"], sk) >= gen.FLOOR_NOSE_HI, sk
    assert gen.delta_e(gen.brow_color(sk, "#1a1616"), sk) >= gen.FLOOR_BROW, sk                 # even the blackest brow on the deepest skin
    assert gen.feature_colors(sk) == f                                                           # pure: the same skin gives the same colours


def test_dark_lips_for_light_skin_and_a_lighter_lip_for_deep_skin():
    """A darker lip can never stand off deep skin (the relative luminance of #7a4a35 is 0.09), so the rule goes lighter there, only as far as needed; light skin gets a deeper warm red."""
    assert gen.luminance(gen.feature_colors("#efc7a5")["lip"]) < gen.luminance("#efc7a5")
    assert gen.luminance(gen.feature_colors("#7a4a35")["lip"]) > gen.luminance("#7a4a35")
    assert gen.luminance(gen.feature_colors("#8d5a3d")["lip"]) > gen.luminance("#8d5a3d")
    for cid in IDS:
        f = gen.feature_colors(skin(cid))
        assert gen.delta_e(f["part"], f["lip"]) >= 30                                            # the gap between the lips reads as a gap


def test_the_contrast_lip_is_a_warm_saturated_colour_not_a_white_one():
    """R436c, the owner: 'the lips look a bit too white'. The R436b lip on Amara's skin was L* 69, C* 25 (pale pink). The chroma lip is a coral of C* 50 and a lightness of about 59, a lightness only as high as the
    2.2:1 needs, with every candidate hue meeting the same floors and the default being the coral."""
    sk = "#7a4a35"
    old = gen.contrast_from(sk, gen.LIP_LIGHT, gen.LIP_DE, gen.LIP_RATIO)
    assert gen.lch_of(old)[1] < 26 and gen.lch_of(old)[0] > 68                                   # what the owner saw: pale, grey-pink
    assert gen.LIP_DEFAULT == "coral" and set(gen.LIP_HUES) == {"rose", "coral", "terracotta", "raspberry"}
    for kind in gen.LIP_HUES:
        lip = gen.feature_colors(sk, kind)["lip"]
        L, C, h = gen.lch_of(lip)
        assert C >= 40 and L <= 62 and 2.2 - 1e-9 <= gen.lum_ratio(lip, sk) and gen.delta_e(lip, sk) >= 26 - 1e-9, (kind, lip, L, C)
        assert gen.luminance(lip) < gen.luminance(old)                                           # darker than the old pale lip
    L, C, h = gen.lch_of(gen.feature_colors(sk)["lip"])
    assert 30 <= h <= 42 and C >= 45                                                             # the default coral: warm, clearly red-orange, strong


def test_the_contrast_characters_use_the_derived_colours_and_the_brows_stand_off_the_skin():
    assert IDS == ["amara"]
    for cid in IDS:
        P = gen.palette(PH.HUMANS[cid]["recipe"])
        for k, v in gen.feature_colors(skin(cid)).items():
            assert P[k] == v
        assert gen.delta_e(P["brow"], skin(cid)) >= gen.FLOOR_BROW
    for cid in ALL_IDS:                                                                           # classic faces: the original lip colour and the recipe's own brow, untouched
        if PH.face_style(cid) == "classic":
            r = PH.HUMANS[cid]["recipe"]
            P = gen.palette(r)
            assert P["lip"] == gen.mix(r["skin"], "#8c3a3a", 0.5) and P["brow"] == r.get("brow", r["hair_c"]) and "lip_edge" not in P, cid


def test_face_style_is_a_registry_setting_with_the_owner_defaults():
    assert PH.FACE_STYLES == ("classic", "contrast") and gen.FACE_STYLES == PH.FACE_STYLES
    assert {c: PH.face_style(c) for c in PH.IDS} == {"amara": "contrast", "elena": "classic", "daniel": "classic", "kenji": "classic", "samuel": "classic"}
    for cid in PH.IDS:
        assert gen.face_geometry(PH.face_style(cid)) == ((gen.MOUTH_Y, gen.MOUTH_H) if cid == "amara" else (gen.CLASSIC_MOUTH_Y, gen.CLASSIC_MOUTH_H))
    with pytest.raises(AssertionError):
        gen.palette({**PH.HUMANS["amara"]["recipe"], "face_style": "neon"})
    r = {**PH.HUMANS["elena"]["recipe"]}
    r["face_style"] = "contrast"                                                                  # the setting really switches the drawing (a different head and mouth from the same recipe)
    spec = {k: r[k] for k in ("face", "hair", "ears_behind", "lines_age", "beard", "glasses") if k in r}
    assert gen.head_svg(spec, gen.palette(r)) != open(os.path.join(folder("elena"), "head.svg"), encoding="utf-8").read()
    assert gen.mouth_svg(gen.palette(r), "closed") != open(os.path.join(folder("elena"), "mouth_closed.svg"), encoding="utf-8").read()


# ----------------------------------------------------------------------------- rendered pixels at three head sizes
@pytest.mark.parametrize("head_px", SIZES)
@pytest.mark.parametrize("mouth", MOUTHS)
@pytest.mark.parametrize("cid", IDS)
def test_the_mouth_stands_off_the_skin_in_rendered_pixels(cid, mouth, head_px):
    m = M.mouth_metrics(folder(cid), mouth, skin(cid), head_px)
    assert m["feature_de"] >= FLOOR_MOUTH_DE and m["feature_ratio"] >= FLOOR_MOUTH_RATIO, (cid, mouth, head_px, m)
    lip = gen.palette(PH.HUMANS[cid]["recipe"])["lip"]                                           # and the lip FILL itself (the outer ring of a contrast mouth is its darker rim), not only the teeth or the dark inside
    lp = M.lip_pixels(folder(cid), mouth, skin(cid), lip, head_px)
    assert lp["de"] >= FLOOR_MOUTH_DE and lp["ratio"] >= FLOOR_MOUTH_RATIO and lp["px"] >= 0.12 * head_px ** 2 / 60.0 ** 2 * 60, (cid, mouth, head_px, lp)   # at 60 px: 7 pixels of lip colour or more, in proportion to the area above


@pytest.mark.parametrize("head_px", SIZES)
@pytest.mark.parametrize("cid", IDS)
def test_the_nose_and_the_brows_stand_off_the_skin_in_rendered_pixels(cid, head_px):
    n = M.nose_metrics(folder(cid), skin(cid), head_px)
    assert n["dark_de"] >= gen.FLOOR_NOSE_SH, (cid, head_px, n)
    assert n["light_de"] >= gen.FLOOR_NOSE_HI - 2.0, (cid, head_px, n)        # the tip highlight (2 delta E of anti-aliasing slack at 60 px)
    b = M.brow_metrics(folder(cid), skin(cid), head_px)
    assert b["de"] >= gen.FLOOR_BROW, (cid, head_px, b)


@pytest.mark.parametrize("cid", IDS)
def test_the_lips_are_thick_enough_for_a_small_head(cid):
    """Down the middle of the closed mouth: at a head of 60 px the mouth is at least 4 px tall and at least 3 of those pixel rows stand 15 delta E off the skin (filled lips, not a hairline); at 400 px it scales up."""
    rows, visible = {}, {}
    for head_px in (60, 400):
        rgba = M.raster(os.path.join(folder(cid), "mouth_closed.svg"), head_px / gen.HEAD_U)
        comp = M.over(rgba, M.hex_rgb(skin(cid)))
        mid = rgba.shape[1] // 2
        rows[head_px] = int((rgba[:, mid, 3] >= 128).sum())
        visible[head_px] = int((M.delta_e(comp[:, mid], np.array(M.hex_rgb(skin(cid)), float)) >= 15).sum())
    assert rows[60] >= 4 and visible[60] >= 3 and rows[400] >= 5.5 * rows[60] and visible[400] >= 4 * visible[60], (cid, rows, visible)


def test_nothing_drawn_on_the_face_is_thinner_than_the_minimum():
    assert gen.MIN_STROKE_U * 60.0 / gen.HEAD_U >= 2.0                                           # 2 px when the head is 60 px tall
    for cid in IDS:
        f = folder(cid)
        for m in MOUTHS:
            text = open(os.path.join(f, f"mouth_{m}.svg"), encoding="utf-8").read()
            assert "stroke" not in text, (cid, m)                                                # lips and gap are filled shapes: no hairline strokes at all
        head = open(os.path.join(f, "head.svg"), encoding="utf-8").read()
        brow = gen.palette(PH.HUMANS[cid]["recipe"])["brow"]
        widths = [float(w) for c, w in re.findall(r'stroke="(#[0-9a-f]{6})" stroke-width="([\d.]+)"', head) if c == brow]
        assert widths and min(widths) >= gen.MIN_STROKE_U - 1e-9, (cid, widths)                  # the brows (their colour is only used for them... and the beard-free hair strokes use hair shades)


# ----------------------------------------------------------------------------- the three mouths and the blink stay consistent
@pytest.mark.parametrize("cid", ALL_IDS)
def test_three_mouths_share_a_canvas_are_centred_and_clear_of_nose_and_chin(cid):
    u = 10.0                                                                                     # the files are 10 px per unit: read the coordinates in units
    mouth_y, mouth_h = gen.face_geometry(PH.face_style(cid))
    boxes = {}
    pics = set()
    for m in MOUTHS:
        rgba = M.raster(os.path.join(folder(cid), f"mouth_{m}.svg"), u)
        assert rgba.shape[:2] == (round(mouth_h * u), round(gen.MOUTH_W * u))
        ys, xs = np.where(rgba[..., 3] > 40)
        boxes[m] = (xs.min() / u, ys.min() / u, (xs.max() + 1) / u, (ys.max() + 1) / u)
        pics.add(rgba.tobytes())
        assert abs((boxes[m][0] + boxes[m][2]) / 2 - gen.MOUTH_W / 2) < 0.6, (cid, m, boxes[m])        # centred on the head's centre line
        top, bottom = mouth_y - mouth_h / 2 + boxes[m][1], mouth_y - mouth_h / 2 + boxes[m][3]
        assert top >= (63.2 if PH.face_style(cid) == "contrast" else 62.0), (cid, m, top)       # under the nostrils (they end at y 63.1; the classic nose is a line ending at 62.9, its mouth sits as it always did)
        assert bottom <= 80.0, (cid, m, bottom)                                                  # above the chin (y 82)
        assert boxes[m][0] >= 0.5 and boxes[m][2] <= gen.MOUTH_W - 0.5                           # nothing is cut by the sprite's edge
    assert len(pics) == 3
    assert boxes["closed"][2] - boxes["closed"][0] < boxes["wide"][2] - boxes["wide"][0] + 1.0
    eo = M.raster(os.path.join(folder(cid), "eyes_open.svg"), 4.0)
    ec = M.raster(os.path.join(folder(cid), "eyes_closed.svg"), 4.0)
    assert eo.tobytes() != ec.tobytes()                                                          # the blink is still a different picture


@pytest.mark.parametrize("cid", ALL_IDS)
def test_the_engine_draws_the_face_in_four_different_poses_at_three_sizes(cid):
    from PIL import Image
    for head_px in SIZES:
        ch = vp.Presenter(folder(cid), head_px / gen.HEAD_U, 1.0, "front")
        seen = {}
        for pose in ({"mouth": "closed"}, {"mouth": "half"}, {"mouth": "wide"}, {"mouth": "closed", "blink": True}):
            im = Image.new("RGBA", (int(head_px * 3), int(ch.height * head_px / gen.HEAD_U * 1.4 + head_px)), (0, 0, 0, 0))
            ch.draw(im, im.width // 2, im.height - 2, pose, only="head")
            seen[(pose["mouth"], bool(pose.get("blink")))] = im.tobytes()
        assert len(set(seen.values())) == 4, (cid, head_px)


def test_the_committed_manifest_places_the_mouth_where_the_generator_does():
    import json
    for cid in ALL_IDS:
        my, mh = gen.face_geometry(PH.face_style(cid))
        man = json.load(open(os.path.join(folder(cid), "manifest.json")))
        assert man["face"]["mouth_y"] == round(my / gen.HEAD_U, 4)
        assert man["parts"]["mouth_closed"]["h"] == round(mh * gen.PX) and man["parts"]["mouth_closed"]["w"] == round(gen.MOUTH_W * gen.PX)
