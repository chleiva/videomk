"""R436c (docs/PRESENTER_CHARACTERS_R436.md, section 9): the CLASSIC faces are the original faces, byte for byte.

The owner (3 Dec 2026) looked at the before and after faces of the five human presenters and prefers the ORIGINAL faces (thin warm lips, a soft nose line) for every character except Amara, the deep brown one, whose
mouth and nose were invisible: she keeps the R436b contrast drawing with a warmer, more saturated lip. `face_style` is a registry setting per character (`classic` | `contrast`).

Proved here without a model, a network or a render service (USD 0):
* every file of Elena, Daniel, Kenji and Samuel (SVG pieces, manifest, presenter and meta files) is byte for byte what it was before R436b: sha256 pins taken from the pre-R436b assets (commit 3b4eecff), kept in
  fixtures/presenter_classic_faces_r436c_sha256.json;
* the generator reproduces those bytes from the registry (the committed assets are the generator's output), so a change of the generator cannot silently alter a classic face;
* the classic faces intentionally keep their original, lower contrast (the R436b thresholds in test_presenter_faces_r436b.py apply to contrast faces only): recorded here as the measured lowest values, so the
  trade-off is visible and an unintended change of a classic face shows;
* Amara's files do change (that is the contrast face), and her manifest carries the contrast geometry.
"""
import hashlib
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
os.environ.setdefault("PRESENTERS", "1")

from common import presenter_humans as PH  # noqa: E402
from engine import vector_presenter as vp  # noqa: E402

import presenter_face_contrast_r436b as M  # noqa: E402
import presenter_humans_r436 as gen  # noqa: E402

PINS = json.load(open(os.path.join(HERE, "fixtures", "presenter_classic_faces_r436c_sha256.json")))
CLASSIC = ["elena", "daniel", "kenji", "samuel"]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_the_classic_set_is_exactly_the_four_the_owner_kept():
    assert sorted(PINS) == sorted(CLASSIC)
    assert [c for c in PH.IDS if PH.face_style(c) == "classic"] == CLASSIC
    assert [c for c in PH.IDS if PH.face_style(c) == "contrast"] == ["amara"]


@pytest.mark.parametrize("cid", CLASSIC)
def test_every_file_of_a_classic_character_is_byte_identical_to_before_r436b(cid):
    folder = os.path.join(vp.DIR, cid)
    assert sorted(os.listdir(folder)) == sorted(PINS[cid]), cid
    for name, digest in PINS[cid].items():
        assert sha(os.path.join(folder, name)) == digest, (cid, name)


@pytest.mark.parametrize("cid", CLASSIC)
def test_the_generator_reproduces_the_classic_bytes(cid, tmp_path):
    gen.build(cid, str(tmp_path))
    for name, digest in PINS[cid].items():
        assert sha(os.path.join(str(tmp_path), cid, name)) == digest, (cid, name)


def test_the_classic_mouth_is_the_original_drawing_not_the_filled_lips():
    for cid in CLASSIC:
        text = open(os.path.join(vp.DIR, cid, "mouth_closed.svg"), encoding="utf-8").read()
        assert 'stroke="' in text and "stroke-width" in text and "lip_edge" not in text and "translate(0 -0.8)" not in text, cid        # thin strokes, as before
        man = json.load(open(os.path.join(vp.DIR, cid, "manifest.json")))
        assert man["face"]["mouth_y"] == round(68.0 / 84.0, 4) and man["parts"]["mouth_closed"]["h"] == round(14.0 * gen.PX), cid
        assert "face_style" not in json.load(open(os.path.join(vp.DIR, cid, "meta.json"))), cid


def test_amaras_files_are_the_contrast_face_and_her_meta_says_so():
    folder = os.path.join(vp.DIR, "amara")
    man = json.load(open(os.path.join(folder, "manifest.json")))
    assert man["face"]["mouth_y"] == round(gen.MOUTH_Y / gen.HEAD_U, 4) and man["parts"]["mouth_closed"]["h"] == round(gen.MOUTH_H * gen.PX)
    assert json.load(open(os.path.join(folder, "meta.json")))["face_style"] == "contrast"
    assert "stroke=" not in open(os.path.join(folder, "mouth_closed.svg"), encoding="utf-8").read()                                       # filled lips


def test_classic_faces_keep_their_original_lower_contrast_by_the_owners_taste():
    """The measured values of the classic closed mouth (documented, not a target): at a head of 120 px the outer ring of the lips stands 45 (Elena), 42 (Daniel), 47 (Kenji) and 19 (Samuel) delta E off the skin.
    Samuel, the only classic face with deep skin, is under the contrast floor of 24 and keeps that, by the owner's taste: the R436b thresholds apply to contrast faces only. The pin is a band, so an accidental change of a
    classic face shows; the bytes are pinned above."""
    low = {}
    for cid in CLASSIC:
        skin = PH.HUMANS[cid]["recipe"]["skin"]
        low[cid] = M.mouth_metrics(os.path.join(vp.DIR, cid), "closed", skin, 120)["lip_de"]
    assert low["samuel"] < 24.0, low
    assert 40 < low["elena"] < 50 and 38 < low["daniel"] < 46 and 43 < low["kenji"] < 52 and 17 < low["samuel"] < 22, low
    amara = M.lip_pixels(os.path.join(vp.DIR, "amara"), "closed", PH.HUMANS["amara"]["recipe"]["skin"], gen.palette(PH.HUMANS["amara"]["recipe"])["lip"], 120)
    assert amara["de"] >= 24.0
