"""R436b (docs/PRESENTER_CHARACTERS_R436.md, section 8): the mouth, the nose and the brows of the five human presenters stay visible on every skin tone at the size a head really has on screen.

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

IDS = list(PH.IDS)
SIZES = M.SIZES                      # head 60, 120 and 400 px
MOUTHS = M.MOUTHS
FLOOR_MOUTH_DE, FLOOR_MOUTH_RATIO = 30.0, 3.0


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
    assert gen.delta_e(f["lip"], sk) >= 32 - 1e-9 and gen.lum_ratio(f["lip"], sk) >= 3.1 - 1e-9, (sk, f["lip"])
    assert gen.delta_e(f["nose_sh"], sk) >= gen.FLOOR_NOSE_SH and gen.delta_e(f["nose_wing"], sk) >= gen.FLOOR_NOSE_WING, sk
    assert gen.delta_e(f["nostril"], sk) >= gen.FLOOR_NOSTRIL and gen.delta_e(f["nose_hi"], sk) >= gen.FLOOR_NOSE_HI, sk
    assert gen.delta_e(gen.brow_color(sk, "#1a1616"), sk) >= gen.FLOOR_BROW, sk                 # even the blackest brow on the deepest skin
    assert gen.feature_colors(sk) == f                                                           # pure: the same skin gives the same colours


def test_dark_lips_for_light_skin_and_a_lighter_lip_for_deep_skin():
    """A darker lip can never reach 3:1 on deep skin (the relative luminance of #7a4a35 is 0.09), so the rule goes lighter there; light skin gets a deep warm red."""
    assert gen.luminance(gen.feature_colors("#efc7a5")["lip"]) < gen.luminance("#efc7a5")
    assert gen.luminance(gen.feature_colors("#7a4a35")["lip"]) > gen.luminance("#7a4a35")
    assert gen.luminance(gen.feature_colors("#8d5a3d")["lip"]) > gen.luminance("#8d5a3d")
    for cid in IDS:
        f = gen.feature_colors(skin(cid))
        assert gen.delta_e(f["part"], f["lip"]) >= 20                                            # the gap between the lips reads as a gap


def test_the_five_use_the_derived_colours_and_the_brows_stand_off_the_skin():
    for cid in IDS:
        P = gen.palette(PH.HUMANS[cid]["recipe"])
        for k, v in gen.feature_colors(skin(cid)).items():
            assert P[k] == v
        assert gen.delta_e(P["brow"], skin(cid)) >= gen.FLOOR_BROW


# ----------------------------------------------------------------------------- rendered pixels at three head sizes
@pytest.mark.parametrize("head_px", SIZES)
@pytest.mark.parametrize("mouth", MOUTHS)
@pytest.mark.parametrize("cid", IDS)
def test_the_mouth_stands_off_the_skin_in_rendered_pixels(cid, mouth, head_px):
    m = M.mouth_metrics(folder(cid), mouth, skin(cid), head_px)
    assert m["feature_de"] >= FLOOR_MOUTH_DE and m["feature_ratio"] >= FLOOR_MOUTH_RATIO, (cid, mouth, head_px, m)
    assert m["lip_de"] >= FLOOR_MOUTH_DE and m["lip_ratio"] >= FLOOR_MOUTH_RATIO, (cid, mouth, head_px, m)       # and the OUTER ring (the lips), not only the teeth or the dark inside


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
@pytest.mark.parametrize("cid", IDS)
def test_three_mouths_share_a_canvas_are_centred_and_clear_of_nose_and_chin(cid):
    u = 10.0                                                                                     # the files are 10 px per unit: read the coordinates in units
    boxes = {}
    pics = set()
    for m in MOUTHS:
        rgba = M.raster(os.path.join(folder(cid), f"mouth_{m}.svg"), u)
        assert rgba.shape[:2] == (round(gen.MOUTH_H * u), round(gen.MOUTH_W * u))
        ys, xs = np.where(rgba[..., 3] > 40)
        boxes[m] = (xs.min() / u, ys.min() / u, (xs.max() + 1) / u, (ys.max() + 1) / u)
        pics.add(rgba.tobytes())
        assert abs((boxes[m][0] + boxes[m][2]) / 2 - gen.MOUTH_W / 2) < 0.6, (cid, m, boxes[m])        # centred on the head's centre line
        top, bottom = gen.MOUTH_Y - gen.MOUTH_H / 2 + boxes[m][1], gen.MOUTH_Y - gen.MOUTH_H / 2 + boxes[m][3]
        assert top >= 63.2, (cid, m, top)                                                        # under the nostrils (they end at y 63.1)
        assert bottom <= 80.0, (cid, m, bottom)                                                  # above the chin (y 82)
        assert boxes[m][0] >= 0.5 and boxes[m][2] <= gen.MOUTH_W - 0.5                           # nothing is cut by the sprite's edge
    assert len(pics) == 3
    assert boxes["closed"][2] - boxes["closed"][0] < boxes["wide"][2] - boxes["wide"][0] + 1.0
    eo = M.raster(os.path.join(folder(cid), "eyes_open.svg"), 4.0)
    ec = M.raster(os.path.join(folder(cid), "eyes_closed.svg"), 4.0)
    assert eo.tobytes() != ec.tobytes()                                                          # the blink is still a different picture


@pytest.mark.parametrize("cid", IDS)
def test_the_engine_draws_the_new_face_in_four_different_poses_at_three_sizes(cid):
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
    for cid in IDS:
        man = json.load(open(os.path.join(folder(cid), "manifest.json")))
        assert man["face"]["mouth_y"] == round(gen.MOUTH_Y / gen.HEAD_U, 4)
        assert man["parts"]["mouth_closed"]["h"] == round(gen.MOUTH_H * gen.PX) and man["parts"]["mouth_closed"]["w"] == round(gen.MOUTH_W * gen.PX)
