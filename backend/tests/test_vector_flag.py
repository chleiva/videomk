"""Flags of the cartoon scenes (R274): the pole never moves, the cloth waves from the hoist, the flag is drawn at the depth of its pole, a flag that cannot be split is frozen.
Owner, 30 Nov 2026: 'it looks like they are breaking the flags... it's the pole of the flag moving'. Synthetic art only (no catalog package is needed)."""
import json
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

from engine import vector_flag as vf  # noqa: E402
from engine import vector_scene as vs  # noqa: E402

pytest.importorskip("resvg_py")

SKY = "#7ab8e3"


def _svg(body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1500" width="1000" height="1500">{body}</svg>'


def _cloth(flip=False):
    pts = "214,170 520,190 480,260 520,330 214,320"
    cloth = f'<polygon points="{pts}" fill="#c0392b" stroke="#2a1a1a" stroke-width="6"/>'
    ball = '<circle cx="207" cy="140" r="22" fill="#e0b040" stroke="#2a1a1a" stroke-width="4"/>'
    pole_copy = '<rect x="190" y="162" width="12" height="240" fill="#3b2a1c"/>'
    hoist = '<rect x="214" y="168" width="5" height="154" fill="#2a1a1a"/>'
    body = ball + pole_copy + cloth + hoist
    return f'<g transform="translate(1000,0) scale(-1,1)">{body}</g>' if flip else body


def _package(tmp_path, flip=False, with_pole=True, flag=True, name="flagscene"):
    d = tmp_path / name
    d.mkdir()
    (d / "0_sky.svg").write_text(_svg(f'<rect width="1000" height="1500" fill="{SKY}"/>'))
    host = '<rect x="198" y="160" width="12" height="520" fill="#5a3a22"/>' if with_pole else ""
    if flip:
        host = '<g transform="translate(1000,0) scale(-1,1)">' + host + "</g>"
    (d / "1_layer1.svg").write_text(_svg(host + '<rect x="0" y="680" width="1000" height="820" fill="#889988"/>'))
    layers = [{"file": "0_sky.svg", "name": "sky", "z": 0.0}, {"file": "1_layer1.svg", "name": "layer1", "z": 0.2}]
    if flag:
        (d / "2_sprite_flag0.svg").write_text(_svg(_cloth(flip)))
        layers.insert(1, {"file": "2_sprite_flag0.svg", "name": "sprite_flag0", "z": 0.0, "sprite": True, "kind": "flag",
                          "tags": [{"type": "wiggle", "pivot": [0.2, 0.1], "deg": 7.0, "period": 1.7, "phase": 0.0}]})
    (d / "manifest.json").write_text(json.dumps({"name": name, "aspect": [2, 3], "layers": layers, "motion": {"push": 0.0, "pan": 0.0}}))
    return str(d)


def _sprite_and_under(tmp_path, flip=False, with_pole=True):
    sc = vs.VectorScene(_package(tmp_path, flip, with_pole), 400, 600)
    return sc


def test_displacement_is_zero_at_the_hoist_bounded_and_closes_on_itself():
    assert vf.displacement(0.0, 1.3, 6.0, 100.0) == 0.0
    for t in (0.0, 0.7, 1.9, 3.1, 4.4, 5.9):
        for u in (0.05, 0.3, 0.6, 1.0):
            assert abs(vf.displacement(u, t, 6.0, 100.0)) <= vf.AMP * 100.0 * 1.3
    for u in (0.2, 0.7, 1.0):
        assert vf.displacement(u, 0.0, 6.0, 100.0) == pytest.approx(vf.displacement(u, 6.0, 6.0, 100.0), abs=1e-9)   # the last frame meets the first
    assert vf.cycles(6.0) >= 1 and vf.cycles(0.5) == 1
    # the cloth really moves over time at the fly end
    vals = [vf.displacement(1.0, t, 6.0, 100.0) for t in np.linspace(0, 6, 25)]
    assert max(vals) - min(vals) > 2.0


def test_slow_and_small():
    assert vf.PERIOD >= 2.0 and vf.AMP <= 0.06


@pytest.mark.parametrize("flip", [False, True])
def test_pole_and_hoist_are_identical_in_every_frame(tmp_path, flip):
    sc = _sprite_and_under(tmp_path, flip=flip)
    assert len(sc.rigs) == 1
    rig = next(iter(sc.rigs.values()))
    assert rig.flip is flip
    assert rig.pole_dropped, "the scene has its own pole: the sprite's copy must go"
    frames = [np.asarray(rig.frame(t, 6.0)) for t in (0.0, 0.9, 1.7, 2.6, 3.5, 4.4, 5.3)]
    # the still part: everything except the cloth's columns is the same pixels in all frames
    if flip:
        W = frames[0].shape[1]
        cloth_cols = slice(W - rig.x0 - rig.cloth.size[0], W - rig.x0)
    else:
        cloth_cols = slice(rig.x0, rig.x0 + rig.cloth.size[0])
    for f in frames[1:]:
        a, b = frames[0].copy(), f.copy()
        a[:, cloth_cols] = 0
        b[:, cloth_cols] = 0
        assert np.array_equal(a, b)
    assert any(not np.array_equal(frames[0], f) for f in frames[1:]), "the cloth must move"
    # the first and the last frame of the scene are the same drawing
    assert np.array_equal(np.asarray(rig.frame(0.0, 6.0)), np.asarray(rig.frame(6.0, 6.0)))


def test_the_sprites_pole_copy_is_dropped_but_kept_when_the_scene_has_none(tmp_path):
    with_pole = vs.VectorScene(_package(tmp_path, with_pole=True, name="a"), 400, 600)
    no_pole = vs.VectorScene(_package(tmp_path, with_pole=False, name="b"), 400, 600)
    r1, r2 = next(iter(with_pole.rigs.values())), next(iter(no_pole.rigs.values()))
    assert r1.pole_dropped and not r2.pole_dropped
    assert np.asarray(r2.static)[..., 3].sum() > np.asarray(r1.static)[..., 3].sum()


def test_flag_is_drawn_at_the_depth_of_its_pole_and_loses_the_whole_sprite_wiggle(tmp_path):
    sc = vs.VectorScene(_package(tmp_path), 400, 600)
    lay = [x for x in sc.layers if x.get("kind") == "flag"][0]
    assert lay["z"] == pytest.approx(0.2)           # the sprite said 0.0 (the sky): it drifted away from the pole under parallax
    assert not lay.get("tags")                      # no rotation of the sprite any more


def test_whole_scene_pole_pixels_never_change_and_the_cloth_does(tmp_path):
    sc = vs.VectorScene(_package(tmp_path), 400, 600)
    fr = [np.asarray(sc.frame(t, 6.0).convert("RGB")).astype(int) for t in (0.0, 1.0, 2.0, 3.0, 4.0, 5.0)]
    W, H = 400, 600
    # the scene's pole (picture x 198..210, y 330..680 of 1500) sits below the cloth rows (170..330): a band of the frame that must stay identical
    y0, y1 = int(345 / 1500 * H), int(670 / 1500 * H)
    x0, x1 = int(190 / 1000 * W), int(215 / 1000 * W)
    for f in fr[1:]:
        assert np.array_equal(f[y0:y1, x0:x1], fr[0][y0:y1, x0:x1])
    cy0, cy1 = int(150 / 1500 * H), int(345 / 1500 * H)
    cx0, cx1 = int(300 / 1000 * W), int(540 / 1000 * W)
    assert any(np.abs(f[cy0:cy1, cx0:cx1] - fr[0][cy0:cy1, cx0:cx1]).sum() > 0 for f in fr[1:])


def test_a_flag_that_cannot_be_split_is_frozen_not_wiggled(tmp_path):
    d = _package(tmp_path, name="frozen")
    # a sprite with no dark stroke at all: no hoist can be found
    with open(os.path.join(d, "2_sprite_flag0.svg"), "w") as f:
        f.write(_svg('<polygon points="214,170 520,190 480,260 520,330 214,320" fill="#e8c0c0"/>'))
    sc = vs.VectorScene(d, 400, 600)
    assert sc.rigs == {}
    lay = [x for x in sc.layers if x.get("kind") == "flag"][0]
    assert not lay.get("tags")
    a, b = np.asarray(sc.frame(0.5, 6.0)), np.asarray(sc.frame(3.5, 6.0))
    assert np.array_equal(a, b)                      # motion 0: still means still


def test_other_sprites_keep_their_tags(tmp_path):
    d = tmp_path / "boat"
    d.mkdir()
    (d / "0_sky.svg").write_text(_svg(f'<rect width="1000" height="1500" fill="{SKY}"/>'))
    (d / "1_sprite_boat0.svg").write_text(_svg('<rect x="300" y="700" width="300" height="80" fill="#aa3333"/>'))
    tag = {"type": "wiggle", "pivot": [0.45, 0.52], "deg": 1.4, "period": 4.2, "phase": 0.0}
    (d / "manifest.json").write_text(json.dumps({"name": "boat", "aspect": [2, 3], "motion": {}, "layers": [
        {"file": "0_sky.svg", "name": "sky", "z": 0.0},
        {"file": "1_sprite_boat0.svg", "name": "sprite_boat0", "z": 0.2, "sprite": True, "kind": "boat", "tags": [tag]}]}))
    sc = vs.VectorScene(str(d), 200, 300)
    assert sc.rigs == {} and sc.layers[1]["tags"][0]["type"] == "wiggle" and sc.layers[1]["z"] == 0.2


def test_real_castle_package_when_present():
    root = os.environ.get("VECTOR_CATALOG_DIR")
    folder = os.path.join(root, "tall_castle_tower") if root else ""
    if not folder or not os.path.isfile(os.path.join(folder, "manifest.json")):
        pytest.skip("catalog package not on this machine (set VECTOR_CATALOG_DIR)")
    sc = vs.VectorScene(folder, 540, 960)
    assert len(sc.rigs) == 3
    for rig in sc.rigs.values():
        a, b = np.array(rig.frame(0.0, 6.0)), np.array(rig.frame(2.1, 6.0))
        cols = slice(rig.x0, rig.x0 + rig.cloth.size[0])
        a[:, cols] = 0
        b[:, cols] = 0
        assert np.array_equal(a, b)
        assert rig.pole_dropped
