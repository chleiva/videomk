"""R424 calm pin for the media-invariant / text-backdrop work (owner order 3 Dec 2026): the text, title, headline, list, chart, data and image scenes must stay byte-identical with the knobs
OFF, i.e. for any timeline that carries no `backdrop` prop and no `media_invariant` flag (every timeline made before this build, and every one made with the knobs off).

Same pattern as tests/test_calm_golden_r341.py: invented deterministic content, the real `Renderer`, the SHA-256 of every frame recorded BEFORE the build (tests/fixtures/calm_golden_text_r424.json).
Where this machine's Pillow/numpy differ from the recording stack the exact hash is not compared; the TOLERANT perceptual hash (a 16x16 difference hash plus a coarse mean-colour grid)
is, so the pin is never skipped. To re-record on purpose (only when calm may change, with the owner's say): `python tests/test_calm_golden_text_scenes_r424.py --write`.
"""
import hashlib
import json
import os
import sys

import numpy as np
import pytest
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "calm_golden_text_r424.json")
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from tests.test_calm_golden_r341 import WORDS, photo, renderer, timeline, env_tag   # noqa: E402  (the invented picture, the renderer and the timeline builders of the R341 pin)

ASPECTS = ("16:9", "9:16", "1:1")


def _props():
    from engine.scenes import registry
    registry.load_all()
    el = registry.ELEMENTS
    s = lambda n, i=0: el[n].sanitize(dict(el[n].samples[i]))   # noqa: E731  (as the plan step cleans them)
    return [
        ("title", {"title": "A calm title", "subtitle": "with a sub line"}),
        ("title_long", {"title": "Why the long way round is sometimes the only way to get there at all", "subtitle": ""}),
        ("bullets", {"heading": "Three things to know", "items": ["Fusion balances gravity", "Iron builds up in the core", "The core collapses in a second"], "style": "rail", "accent": "amber"}),
        ("stat", {"value": "6.5 billion", "label": "solar masses in the M87 black hole"}),
        ("quote", {"text": "Black holes ain't as black as they are painted.", "attribution": "Stephen Hawking"}),
        ("chart", {"kind": "bar", "title": "Typical mass at death", "labels": ["White dwarf", "Neutron star", "Stellar BH"], "values": [1.4, 2.1, 10], "unit": "", "highlight": 2}),
        ("timeline", {"title": "How we learned about them", "events": [{"date": "1915", "label": "General relativity"}, {"date": "1971", "label": "Cygnus X-1"}, {"date": "2019", "label": "First image"}]}),
        ("headline", s("headline")),
        ("counter", s("counter")),
        ("definition", s("definition")),
        ("kinetic_text", s("kinetic_text")),
        ("versus", s("versus")),
        ("checklist", s("checklist")),
        ("ranking", s("ranking")),
        ("table", s("table")),
        ("steps", s("steps")),
        ("image", {"asset": "P1", "ken_burns": "in", "alt": "a picture"}),
    ]


def cases():
    out = []
    for aspect in ASPECTS:
        for name, props in _props():
            typ = name.split("_")[0] if name in ("title_long",) else name
            out.append((f"{name}_{aspect.replace(':', 'x')}", aspect, [(typ, props, 4.0, [list(w) for w in WORDS] if name.startswith("title") else [])], [0.3, 2.5]))
    out.append(("two_text_crossfade_916", "9:16", [("title", {"title": "One"}, 2.0, []), ("stat", {"value": "42", "label": "the answer"}, 3.0, [])], [2.1, 2.25, 4.5]))
    return out


def _ahash(img: Image.Image) -> str:
    """The tolerant fingerprint: a 16x16 difference hash (structure) and a 6x6 grid of mean colours (colour), each as short hex strings."""
    g = np.asarray(img.convert("L").resize((17, 16), Image.BILINEAR), np.float32)
    dh = (g[:, 1:] > g[:, :-1]).astype(np.uint8).flatten()
    small = np.asarray(img.convert("RGB").resize((6, 6), Image.BOX), np.float32)
    return "".join(map(str, dh.tolist())) + "|" + ",".join(str(int(v)) for v in small.flatten())


def _dist(a: str, b: str) -> tuple:
    ha, ca = a.split("|")
    hb, cb = b.split("|")
    bits = sum(1 for x, y in zip(ha, hb) if x != y)
    col = max(abs(int(x) - int(y)) for x, y in zip(ca.split(","), cb.split(",")))
    return bits, col


def frame_records(case) -> dict:
    cid, aspect, scenes, ts = case
    from engine.renderer import release_caches
    release_caches()
    r = renderer(timeline(aspect, scenes))
    out = {}
    for t in ts:
        im = r.frame_at(t)
        out["%s@%.2f" % (cid, t)] = {"sha": hashlib.sha256(im.tobytes()).hexdigest(), "ph": _ahash(im)}
    return out


def all_records() -> dict:
    out = {}
    for c in cases():
        out.update(frame_records(c))
    return out


def test_text_title_list_chart_data_and_image_scenes_are_byte_identical_with_the_knobs_off():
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
    assert not bad, "the calm look of existing scenes changed for: %s" % ", ".join(bad)


if __name__ == "__main__":
    if "--write" in sys.argv:
        os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
        json.dump({"env": env_tag(), "frames": all_records()}, open(FIXTURE, "w"), indent=0, sort_keys=True)
        print("wrote", FIXTURE)
