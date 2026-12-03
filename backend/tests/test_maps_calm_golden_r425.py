"""R425 (S3 maps v2) calm pin: with the knob `maps_v2_on` OFF (no `v2` prop on a map scene, no `locator` on a picture scene) the map output must stay what it was before the maps work.

Frames of the CURRENT map scene (every mode, two themes, 16:9 and 9:16, mid-camera and settled) are hashed through the real `Renderer`, with the hashes recorded BEFORE the v2 code
existed (tests/fixtures/maps_calm_golden_r425.json). Two checks per frame: the exact SHA-256 of Pillow's raw bytes (only when this machine has the Pillow + numpy major.minor that recorded
it) and a TOLERANT perceptual hash (a 16x16 difference hash of the frame, compared by Hamming distance) that holds across Pillow versions that antialias differently.

To re-record on purpose (only when the old map look may change, with the lead's say): `python tests/test_maps_calm_golden_r425.py --write`.
"""
import copy
import hashlib
import json
import os
import sys

import numpy as np
import pytest
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
FIXTURE = os.path.join(HERE, "fixtures", "maps_calm_golden_r425.json")
MAX_BITS = 14          # of 256 difference-hash bits may differ between two renderers of the same frame

from tests.element_utils import render  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402

EL = ELEMENTS["map"]
INDIA = {"mode": "focus", "title": "Satellite view of India and South Asia", "focus": ["India"], "caption": "India and its neighbours"}
SOUTH_ASIA = {"mode": "regions", "regions": ["India", "Pakistan", "Nepal", "Bhutan", "Bangladesh"], "title": "India and the neighbours it shares land borders with"}


def env_tag() -> str:
    import PIL
    return "pillow%s-numpy%s" % (".".join(PIL.__version__.split(".")[:2]), ".".join(np.__version__.split(".")[:2]))


def dhash(im: Image.Image, n: int = 16) -> str:
    g = np.asarray(im.convert("L").resize((n + 1, n), Image.BILINEAR), np.float32)
    bits = (g[:, 1:] > g[:, :-1]).ravel()
    return "".join("1" if b else "0" for b in bits)


def bits_apart(a: str, b: str) -> int:
    return sum(x != y for x, y in zip(a, b))


def cases():
    s = lambda i: copy.deepcopy(EL.samples[i])   # noqa: E731
    return [
        ("focus_portugal_169_midnight", s(0), "16:9", "midnight", [0.5, 6.0]),
        ("regions_four_169_paper", s(1), "16:9", "paper", [0.8, 6.0]),
        ("points_nile_916_midnight", s(3), "9:16", "midnight", [0.6, 6.0]),
        ("route_france_916_paper", s(5), "9:16", "paper", [1.0, 6.5]),
        ("arcs_goods_169_midnight", s(7), "16:9", "midnight", [1.2, 6.5]),
        ("focus_india_169_paper", copy.deepcopy(INDIA), "16:9", "paper", [0.3, 6.0]),
        ("focus_india_916_midnight", copy.deepcopy(INDIA), "9:16", "midnight", [0.3, 6.0]),
        ("regions_south_asia_916_paper", copy.deepcopy(SOUTH_ASIA), "9:16", "paper", [6.0]),
        ("regions_south_asia_11_midnight", copy.deepcopy(SOUTH_ASIA), "1:1", "midnight", [6.0]),
        ("focus_portugal_45_paper", s(0), "4:5", "paper", [6.0]),
    ]


def frames():
    from engine.renderer import release_caches
    out = {}
    for cid, props, aspect, theme, ts in cases():
        release_caches()
        props = EL.sanitize(props)
        for t in ts:
            im = render("map", props, t, 8.0, theme, captions=True, draft=True, aspect=aspect)
            out["%s@%.2f" % (cid, t)] = {"sha": hashlib.sha256(im.convert("RGB").tobytes()).hexdigest(), "dhash": dhash(im), "size": list(im.size)}
    return out


def test_old_map_frames_match_the_golden_recorded_before_maps_v2():
    gold = json.load(open(FIXTURE))
    got = frames()
    assert set(got) == set(gold["frames"]), "the pinned case list changed"
    same_stack = gold["env"] == env_tag()
    bad = []
    for k, g in got.items():
        want = gold["frames"][k]
        assert g["size"] == want["size"], k
        if same_stack and g["sha"] != want["sha"]:
            bad.append(k + " (bytes)")
        elif bits_apart(g["dhash"], want["dhash"]) > MAX_BITS:
            bad.append(k + " (perceptual %d bits)" % bits_apart(g["dhash"], want["dhash"]))
    assert not bad, "the old map output changed for: %s" % ", ".join(bad)


def test_a_map_without_the_v2_prop_ignores_the_v2_code(monkeypatch):
    """No `v2` key: sanitize does not add one, and the v2 module is never imported by drawing it."""
    props = EL.sanitize(copy.deepcopy(INDIA))
    assert "v2" not in props
    sys.modules.pop("engine.scenes.elements._mapdraw2", None)
    render("map", props, 6.0, 8.0, "paper", draft=True)
    assert "engine.scenes.elements._mapdraw2" not in sys.modules


if __name__ == "__main__":
    if "--write" in sys.argv:
        data = {"env": env_tag(), "frames": frames()}
        os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
        json.dump(data, open(FIXTURE, "w"), indent=1, sort_keys=True)
        print("wrote", FIXTURE, len(data["frames"]), "frames", data["env"])
