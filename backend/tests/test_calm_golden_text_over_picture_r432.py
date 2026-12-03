"""R432 calm pin for the text-over-picture contrast guarantee (owner order 3 Dec 2026): every scene that draws text directly over a photograph or a clip (the big word, the credit line, the
captions, the R426 kicker / lower third / chapter header, the chapter card over its hero photo, dynamic mode's pop word and credit) must stay byte-identical with the knob `text_contrast_on`
OFF, i.e. for any timeline that carries no `text_contrast` flag (every timeline made before this build, and every one made with the knob off).

Same pattern as tests/test_calm_golden_text_scenes_r424.py: invented deterministic content, the real `Renderer`, the SHA-256 of every frame recorded BEFORE the build
(tests/fixtures/calm_golden_text_over_picture_r432.json). Where this machine's Pillow/numpy differ from the recording stack the exact hash is not compared; the TOLERANT perceptual hash
(a 16x16 difference hash plus a coarse mean-colour grid) is, so the pin is never skipped. To re-record on purpose (only when calm may change, with the owner's say):
`python tests/test_calm_golden_text_over_picture_r432.py --write`.
"""
import hashlib
import json
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "calm_golden_text_over_picture_r432.json")
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, ".."))

from tests.test_calm_golden_r341 import WORDS, photo, renderer, timeline, env_tag   # noqa: E402,F401
from tests.test_calm_golden_text_scenes_r424 import _ahash, _dist   # noqa: E402


def _ov(style: str, **kw):
    return {"style": style, "calm": True, **kw}


def cases():
    word = lambda w, **kw: {"word": w, **kw}   # noqa: E731
    lt_ov = _ov("documentary", kicker="KEY FACT", lt={"v": "strap", "a": "Saturn V on the pad", "b": "Cape Canaveral, 1969", "t0": 0.3}, ch={"v": "plate", "n": 2, "k": "CHAPTER 2", "t": "The launch", "s": 2.6})
    return [
        ("image_word_169", "16:9", [("image", {"asset": "P1", "ken_burns": "in", **word("Hello world")}, 4.0, [])], [0.3, 1.4, 3.2]),
        ("image_word_date_916", "9:16", [("image", {"asset": "P2", "ken_burns": "left", **word("July 16, 1969")}, 4.0, [])], [1.4, 3.2]),
        ("image_word_credit_11", "1:1", [("image", {"asset": "P3", "ken_burns": "out", "credit": "Photo: NASA/MSFC (public domain)", **word("Liftoff")}, 4.0, [])], [0.9, 2.5]),
        ("image_word_long_169", "16:9", [("image", {"asset": "P1", **word("Amad a vuestros enemigos y orad por los que os persiguen")}, 4.0, [])], [1.6]),
        ("image_word_cjk_916", "9:16", [("image", {"asset": "P2", **word("一九六九年七月十六日")}, 4.0, [])], [1.6]),
        ("image_photo_word_916", "9:16", [("image", {"asset": "P1", "photo": True, "credit": "Photo: Sam", **word("Together")}, 4.0, [])], [1.6]),
        ("image_overlay_169", "16:9", [("image", {"asset": "P1", "overlay": lt_ov, "credit": "Photo: NASA"}, 5.0, [list(w) for w in WORDS])], [0.5, 1.5, 3.0]),
        ("image_overlay_916", "9:16", [("image", {"asset": "P2", "overlay": _ov("social", lt={"v": "chip", "a": "Apollo 11", "t0": 0.3}), "credit": "Photo: NASA"}, 5.0, [list(w) for w in WORDS])], [0.5, 1.5, 3.0]),
        ("gallery_word_credits_169", "16:9", [("gallery", {"assets": ["P1", "P2", "P3"], "credits": ["Photo: A", "Photo: B", "Photo: C"], "alt": "x", **word("Three views")}, 6.0, [])], [1.5, 3.0, 4.5]),
        ("clip_word_credit_916", "9:16", [("clip", {"asset": "k", "alt": "waves", "credit": "Video: Pexels", **word("Waves")}, 4.0, [])], [1.0, 3.0]),
        ("clip_user_fit_word_169", "16:9", [("clip", {"asset": "k", "user_clip": True, "fit": "fit", **word("My clip")}, 4.0, [])], [1.2, 3.0]),
        ("clip_user_card_word_169", "16:9", [("clip", {"asset": "k", "user_clip": True, "fit": "card", "alt": "The harbour at dusk", "credit": "Video: me", **word("Harbour")}, 4.0, [])], [1.2, 3.0]),
        ("clip_user_card_word_916", "9:16", [("clip", {"asset": "k", "user_clip": True, "fit": "card", "alt": "The harbour at dusk and the long walk home along the water", "credit": "Video: me", **word("Harbour")}, 4.0, [])], [1.2]),
        ("chapter_card_hero_169", "16:9", [("chapter_card", {"title": "A day in the city", "kicker": "DAY 2", "subtitle": "Markets, museums and a long walk home", "asset": "P1"}, 4.0, [])], [0.3, 2.0]),
        ("chapter_card_hero_916", "9:16", [("chapter_card", {"title": "A day in the city", "kicker": "DAY 2", "subtitle": "Markets, museums", "asset": "P2"}, 4.0, [])], [2.0]),
        ("captions_over_image_916", "9:16", [("image", {"asset": "P2", "ken_burns": "in"}, 4.0, [list(w) for w in WORDS])], [0.6, 1.6, 2.2]),
    ]


def dyn_cases():
    from tests.test_dynamic_motion_r341 import dyn_tl
    return [
        ("dyn_image_word_916", dyn_tl("9:16", [("image", {"asset": "P2", "credit": "Photo: NASA", "word": "July 16, 1969"}, 4.0, [list(w) for w in WORDS])]), [0.8, 1.6, 3.0]),
        ("dyn_clip_word_169", dyn_tl("16:9", [("clip", {"asset": "k", "word": "Waves"}, 4.0, [])]), [0.8, 2.0]),
        ("dyn_gallery_word_11", dyn_tl("1:1", [("gallery", {"assets": ["P1", "P2", "P3"], "credits": ["", "", ""], "word": "Three"}, 5.0, [])]), [1.0, 3.0]),
    ]


def _records(r, cid, ts) -> dict:
    out = {}
    for t in ts:
        im = r.frame_at(t)
        out["%s@%.2f" % (cid, t)] = {"sha": hashlib.sha256(im.tobytes()).hexdigest(), "ph": _ahash(im)}
    return out


def frame_records(case) -> dict:
    cid, aspect, scenes, ts = case
    from engine.renderer import release_caches
    release_caches()
    return _records(renderer(timeline(aspect, scenes)), cid, ts)


def dyn_records(case) -> dict:
    cid, tl, ts = case
    from engine.renderer import release_caches
    from tests.test_dynamic_motion_r341 import renderer as dyn_renderer
    release_caches()
    return _records(dyn_renderer(tl), cid, ts)


def all_records() -> dict:
    out = {}
    for c in cases():
        out.update(frame_records(c))
    for c in dyn_cases():
        out.update(dyn_records(c))
    return out


def test_text_over_picture_scenes_are_byte_identical_with_the_knob_off():
    gold = json.load(open(FIXTURE))
    got = all_records()
    assert set(got) == set(gold["frames"]), "the pinned case list changed"
    exact = gold["env"] == env_tag()
    bad = []
    for k, rec in got.items():
        g = gold["frames"][k]
        if exact:
            if rec["sha"] != g["sha"]:
                bad.append(k)
        else:   # another rendering stack: a frame may differ in anti-aliasing, never in structure or colour
            bits, col = _dist(rec["ph"], g["ph"])
            if bits > 6 or col > 6:
                bad.append("%s (bits %d, colour %d)" % (k, bits, col))
    assert not bad, "the calm look of text over pictures changed for: %s" % ", ".join(bad)


if __name__ == "__main__":
    if "--write" in sys.argv:
        os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
        json.dump({"env": env_tag(), "frames": all_records()}, open(FIXTURE, "w"), indent=0, sort_keys=True)
        print("wrote", FIXTURE)
