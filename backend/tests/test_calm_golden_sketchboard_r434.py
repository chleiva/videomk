"""R434 calm pin for the sketchboard layout v3 work (owner order 3 Dec 2026): a sketchboard video with a cartoon cast (a presenter scene with a board, a card or a picture) and a sketchboard with no cast (the
`whiteboard` scene) must stay byte-identical with the knob `sketchboard_layout_v3_on` OFF, i.e. for any timeline that carries no `sketchboard_layout` flag (every timeline made before this build and every one made
with the knob off).

Recorded BEFORE any layout code changed (same pattern as tests/test_calm_golden_text_scenes_r424.py): invented deterministic content, the real `Renderer`, the SHA-256 of every frame plus a tolerant perceptual hash
(a 16x16 difference hash and a coarse mean-colour grid, compared when this machine's Pillow / numpy differ from the recording stack, so the pin is never skipped). The cases: a board with a cast of two and of one
in the four shapes (cartoon layout v2 and v1), a board with a list, a title, a picture, a board with library drawings (R417 library fixtures) and the no-cast whiteboard in the four shapes, and one frame of each at 4K.
To re-record on purpose (only when calm may change, with the owner's say): `python tests/test_calm_golden_sketchboard_r434.py --write`.
"""
import hashlib
import json
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "calm_golden_sketchboard_r434.json")
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard")      # sun, plant_sprout, piggy_bank (vector strokes)
os.environ["PRESENTERS"] = "1"

from tests.test_calm_golden_r341 import env_tag, photo, FakeClip   # noqa: E402  (the invented picture and the environment tag of the R341 pin)

TEXT = "What if time ran out? Look at the clock, then at the sun. Every plant needs light, and a little patience."
ASPECTS = ("16:9", "9:16", "1:1", "4:5")
ITEMS = [{"id": "t", "write": "What if?", "zone": "top", "say": "what"}, {"id": "clock", "draw": "sun", "zone": "left", "say": "clock"},
         {"id": "plant", "draw": "plant_sprout", "zone": "right", "size": "l", "say": "plant"}, {"id": "ray", "connect": "dashed", "from": "clock", "to": "plant", "color": "orange"},
         {"id": "w", "write": "light + time", "zone": "bottom", "ink": "orange", "say": "patience"}]


def _scene(typ, props, dur=5.0):
    from engine import align, presenter_policy as pp
    from engine.scenes import registry

    registry.load_all()
    el = registry.ELEMENTS[typ]
    clean = el.sanitize(dict(props))
    words = [list(w) for w in align.estimate_words(TEXT, dur - 1.0, lead=0.4)]
    sc = {"id": "s1", "type": typ, "start": 0.0, "duration": dur, "props": clean, "words": words, "cues": [], "transition": "fade"}
    if typ == "presenter":
        pp.link([sc], None)
    return sc


def _timeline(aspect, sc, res, layout):
    from engine.frame import Frame

    fr = Frame.parse(aspect, res)
    return {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": res, "platform": "tiktok"}, "theme": "sunrise", "captions": True, "outro": False,
            "duration": sc["duration"], "scenes": [sc], "mood": "calm", **({"cartoon_layout": layout} if layout else {})}


def _renderer(tl):
    from engine.renderer import Renderer

    imgs = {"P1": photo(0)}
    return Renderer(tl, image_loader=lambda k: imgs.get(k), clip_loader=lambda k: FakeClip())


def _pres(cast, content, backdrop="ground_floor"):
    p = {"character": cast[0], **({"cast": cast} if len(cast) > 1 else {}), "backdrop": backdrop, **content}
    return p


BOARD = {"board": {"items": ITEMS}}
POINTS = {"heading": "Three things to know", "points": ["The sun gives light", "A plant needs time", "Patience pays off"]}
TITLE = {"heading": "What if?"}
PICTURE = {"heading": "Clouds", "image_query": "clouds", "asset": "P1"}
CAST2, CAST1 = ["fox", "owl"], ["fox"]


def cases():
    out = []
    for a in ASPECTS:
        k = a.replace(":", "x")
        out.append((f"cast2_board_{k}_v2", a, "presenter", _pres(CAST2, BOARD), "720p", "v2", [0.6, 3.2]))
        out.append((f"cast1_board_{k}_v2", a, "presenter", _pres(CAST1, BOARD), "720p", "v2", [3.2]))
        out.append((f"wb_{k}", a, "whiteboard", {"items": ITEMS}, "720p", None, [1.5, 4.6]))
    for a in ("16:9", "9:16"):
        out.append((f"cast2_board_{a.replace(':', 'x')}_v1", a, "presenter", _pres(CAST2, BOARD), "720p", None, [3.2]))
    out += [("cast2_points_9x16_v2", "9:16", "presenter", _pres(CAST2, POINTS), "720p", "v2", [3.2]),
            ("cast2_title_1x1_v2", "1:1", "presenter", _pres(CAST2, TITLE), "720p", "v2", [3.2]),
            ("cast2_picture_16x9_v2", "16:9", "presenter", _pres(CAST2, PICTURE), "720p", "v2", [3.2]),
            ("cast1_board_nobackdrop_16x9", "16:9", "presenter", {"character": "fox", **BOARD}, "720p", None, [3.2]),
            ("cast2_board_16x9_4k", "16:9", "presenter", _pres(CAST2, BOARD), "2160p", "v2", [3.2]),
            ("wb_9x16_4k", "9:16", "whiteboard", {"items": ITEMS}, "2160p", None, [4.6])]
    return out


def _ahash(img: Image.Image) -> str:
    """The tolerant fingerprint: a 16x16 difference hash (structure) and a 6x6 grid of mean colours (colour)."""
    g = np.asarray(img.convert("L").resize((17, 16), Image.BILINEAR), np.float32)
    dh = (g[:, 1:] > g[:, :-1]).astype(np.uint8).flatten()
    small = np.asarray(img.convert("RGB").resize((6, 6), Image.BOX), np.float32)
    return "".join(map(str, dh.tolist())) + "|" + ",".join(str(int(v)) for v in small.flatten())


def _dist(a: str, b: str) -> tuple:
    ha, ca = a.split("|")
    hb, cb = b.split("|")
    return sum(1 for x, y in zip(ha, hb) if x != y), max(abs(int(x) - int(y)) for x, y in zip(ca.split(","), cb.split(",")))


def frame_records(case) -> dict:
    cid, aspect, typ, props, res, layout, ts = case
    from engine.renderer import release_caches
    release_caches()
    sc = _scene(typ, props)
    r = _renderer(_timeline(aspect, sc, res, layout))
    out = {}
    for t in ts:
        im = r.frame_at(t)
        out["%s@%.2f" % (cid, t)] = {"sha": hashlib.sha256(im.tobytes()).hexdigest(), "ph": _ahash(im)}
    return out


def all_records(only=None) -> dict:
    out = {}
    for c in cases():
        if only is None or only(c):
            out.update(frame_records(c))
    return out


def _check(only=None):
    gold = json.load(open(FIXTURE))
    got = all_records(only)
    if only is None:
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
    assert not bad, "the calm look of the sketchboard changed for: %s" % ", ".join(bad)


def test_sketchboard_with_and_without_a_cast_is_byte_identical_with_the_knob_off():
    _check(lambda c: "4k" not in c[0])


def test_sketchboard_at_4k_is_byte_identical_with_the_knob_off():
    _check(lambda c: "4k" in c[0])


if __name__ == "__main__":
    if "--write" in sys.argv:
        os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
        json.dump({"env": env_tag(), "frames": all_records()}, open(FIXTURE, "w"), indent=0, sort_keys=True)
        print("wrote", FIXTURE)
