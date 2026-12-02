"""R377, the pale fringe of the old wall around the cut-out person (engine/matting.refine_edge, docs/VIDEO_MATTING_R344.md section 8).

Deterministic, no model, no AWS, USD 0. A synthetic frame: a bright wall, a dark person disc whose true edge is camera-soft, and a model-like alpha that is a little too wide and blurry (what a 256 px
model gives). After the fix the 4 px band outside the person is dark on black and the inside is untouched.
"""
import os

import numpy as np
import pytest
from PIL import Image, ImageFilter

from common import ai_knobs, plans
from engine import matting
from engine import recording_split as rs

N = 320
R = 100


def _blur(a, s):
    return np.asarray(Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), mode="L").filter(ImageFilter.GaussianBlur(s)), np.float32) / 255.0


def scene(wall=(238, 234, 226), person=(52, 58, 80), model_extra=2.5, model_blur=3.0):
    yy, xx = np.mgrid[0:N, 0:N]
    dist = np.hypot(xx - N / 2, yy - N / 2)
    truth = (dist <= R).astype(np.float32)
    cov = _blur(truth, 1.2)[..., None]                                   # camera-soft true coverage
    rgb = (np.array(wall, np.float32) * (1 - cov) + np.array(person, np.float32) * cov).astype(np.uint8)
    model = _blur((dist <= R + model_extra).astype(np.float32), model_blur)   # too wide, blurry
    alpha = (matting.edge_curve(model) * 255 + 0.5).astype(np.uint8)
    alpha = np.asarray(Image.fromarray(alpha, mode="L").filter(ImageFilter.GaussianBlur(matting.FEATHER)), np.uint8)
    return rgb, alpha, truth > 0.5, dist


def on_black(rgb, alpha):
    return rs.matte_over(np.zeros_like(rgb), rgb, alpha, (0, 0), choke=rs.MATTE_CHOKE).astype(np.float32).mean(2)


def bands(dist):
    return {"near": (dist > R + 1) & (dist <= R + 5), "far": (dist > R + 5) & (dist <= R + 12), "inside": dist < R - 8}


def test_fringe_outside_the_person_is_gone():
    rgb, alpha, truth, dist = scene()
    b = bands(dist)
    before = on_black(rgb, alpha)
    fixed = matting.refine_edge(alpha, rgb)
    after = on_black(rgb, fixed)
    assert before[b["near"]].mean() > 25          # the halo is real without the fix (wall is 235)
    assert after[b["near"]].mean() < 8            # about 3 % of the wall's brightness
    assert after[b["near"]].mean() < before[b["near"]].mean() / 4
    assert after[b["far"]].mean() < 1.0


def test_the_inside_is_untouched():
    rgb, alpha, truth, dist = scene()
    fixed = matting.refine_edge(alpha, rgb)
    inside = dist < R - 8
    assert (fixed[inside] == 255).all()
    assert np.abs(on_black(rgb, fixed)[inside] - rgb.astype(np.float32).mean(2)[inside]).max() < 1.0


def test_the_person_is_not_eaten():
    rgb, alpha, truth, dist = scene()
    fixed = matting.refine_edge(alpha, rgb)
    area_true = truth.sum()
    area_fixed = (fixed > 127).sum()
    assert 0.95 < area_fixed / area_true < 1.03   # within 5 % of the true area (the unfixed mask is about 6 % too big)
    assert (alpha > 127).sum() / area_true > 1.04


def test_dark_wall_also_improves_and_never_gets_worse():
    rgb, alpha, truth, dist = scene(wall=(34, 36, 40), person=(150, 110, 95))
    b = bands(dist)
    before, after = on_black(rgb, alpha), on_black(rgb, matting.refine_edge(alpha, rgb))
    assert after[b["near"]].mean() <= before[b["near"]].mean() + 1e-3
    assert after[b["inside"]].mean() == pytest.approx(before[b["inside"]].mean(), abs=0.5)


def test_same_colour_as_the_wall_changes_nothing_but_the_choke():
    rgb, alpha, truth, dist = scene(wall=(120, 120, 120), person=(124, 118, 121))   # no contrast: colour cannot tell them apart
    only_choke = matting.refine_edge(alpha, rgb, 1.0, 0.0)
    both = matting.refine_edge(alpha, rgb, 1.0, 1.0)
    assert (np.abs(both.astype(int) - only_choke.astype(int)) > 40).sum() == 0   # no holes: the colour rule stays out of it


def test_off_is_identity_and_defaults():
    rgb, alpha, truth, dist = scene()
    assert np.array_equal(matting.refine_edge(alpha, rgb, 0.0, 0.0), alpha)
    assert (matting.EDGE_CHOKE_PX, matting.EDGE_DECONTAM, matting.EDGE_GAMMA) == (1.0, 1.0, 2.0)


def test_the_ring_just_inside_the_edge_keeps_its_core():
    rgb, alpha, truth, dist = scene()
    # the mask eroded 3 px is protected: the colour rule can only trim the last few px, never punch the person
    fixed = matting.refine_edge(alpha, rgb)
    ring = (dist > R - 6) & (dist < R - 3)
    assert (fixed[ring] > 200).mean() > 0.95


def test_edge_params_knob_env_and_override(monkeypatch):
    monkeypatch.delenv("CUTOUT_EDGE_CHOKE_PX", raising=False)
    monkeypatch.delenv("CUTOUT_EDGE_DECONTAM", raising=False)
    ai_knobs.set({})
    assert matting.edge_params() == (1.0, 1.0)
    ai_knobs.set({"cutout_edge_choke_px": 2.0, "cutout_edge_decontam": 0.5})
    try:
        assert matting.edge_params() == (2.0, 0.5)
        assert matting.edge_params(0.0, 0.0) == (0.0, 0.0)        # an argument wins
    finally:
        ai_knobs.set({})
    monkeypatch.setenv("CUTOUT_EDGE_CHOKE_PX", "1.5")
    assert matting.edge_params() == (1.5, 1.0)
    monkeypatch.setenv("CUTOUT_EDGE_DECONTAM", "9")
    assert matting.edge_params() == (1.5, 1.0)                     # clamped to 1


def test_knobs_are_registered_with_safe_defaults():
    for k, hi in (("cutout_edge_choke_px", 4.0), ("cutout_edge_decontam", 1.0)):
        assert k in ai_knobs.NUMBER and ai_knobs.NUMBER[k][1] == hi
        assert plans.KNOBS[k][0] == 0.0 and plans.KNOBS[k][3] == hi   # 0 = the code default
    assert ai_knobs.clean({"cutout_edge_choke_px": 1.5, "cutout_edge_decontam": 0.0}) == {"cutout_edge_choke_px": 1.5}


def test_speed_budget():
    import time
    rgb, alpha, _, _ = scene()
    big = np.asarray(Image.fromarray(rgb).resize((405, 720)))
    a = np.asarray(Image.fromarray(alpha).resize((405, 720)))
    matting.refine_edge(a, big)
    t = time.perf_counter()
    for _ in range(10):
        matting.refine_edge(a, big)
    assert (time.perf_counter() - t) / 10 < 0.15   # generous: about 12 ms on the dev Mac; a hung CI box still passes
