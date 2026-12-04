"""R517: the person cut-out v2 against v1 on every clip of the regression set (docs/CUTOUT_V2_GATE_R517.md).

R515 left two clips failing "v2 no worse than v1": the chair clip (the multiclass model bites the dark hair at the back of the head out of the person in about 40 % of one span's frames, plus more pops)
and the TV video-call clip (more straight outline). R517: (1) an upright frame is seen by the model on square TILES averaged with one whole-frame pass (`TiledSegmenter`, avg_full); (2) where v1 is sure,
v2 is not, the region bites into v2's outline in the upper part of the person and the picture's colour says person, it comes back (`fill_notches`); (3) the per-chunk safety net also falls back to v1 when
v2 drops part of v1's sure person core (`core_loss`) or shimmers far more than v1 on still parts (`flicker`); (4) the gate's straight-outline metric skips the frame's own straight edges (the TV's border).

The fixture `fixtures/cutout_v2_gate_r517.npz` holds quarter-size masks at four levels (the thresholds the net reads) and a colour-position map (16 levels; 1 inside both persons, 0 in both backgrounds,
only the disagreement and edge cells carry a value): no picture, no face. USD 0, no AWS, no model.
"""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "lambdas"))

from engine import matting  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "cutout_v2_gate_r517.npz")
LV = np.array([0, 50, 150, 255], np.float32)
FG, BG = np.array([30.0, 30.0, 30.0], np.float32), np.array([230.0, 230.0, 230.0], np.float32)


@pytest.fixture(scope="module")
def gate():
    z = np.load(FIX)
    return {k: z[k] for k in z.files}


def _frames(z, name, v):
    m = LV[z[f"{name}__{v}"]]
    t = z[f"{name}__t"].astype(np.float32) / 15.0
    rgb = BG + t[..., None] * (FG - BG)   # the colour reduced to its place between the background's and the person's
    return m, rgb


def _loss(z, name, v):
    m2, rgb = _frames(z, name, v)
    m1, _ = _frames(z, name, "v1")
    return [matting.core_loss(m2[i], m1[i], rgb[i]) for i in range(len(m2))]


def _suspect(cl):
    return cl[0] > 1.0 - matting.SAFE_CORE and cl[1] >= matting.SAFE_CORE_MIN


# ---------------------------------------------------------------------------------------------- the chair notch (real clip)
def test_r515_v2_bites_the_back_of_the_head_out_of_the_chair_clip_and_the_net_now_sees_it(gate):
    cl = _loss(gate, "chair25", "v2_r515n")
    bad = [c for c in cl if _suspect(c)]
    assert len(bad) / len(cl) >= matting.SAFE_FRAMES and len(bad) >= matting.SAFE_MIN_FRAMES, cl   # measured on the whole span: 39 % of frames
    assert max(c[0] for c in cl) > 0.04


def test_r517_v2_keeps_at_least_97_percent_of_v1s_upper_person_core_on_every_chair_frame(gate):
    cl = _loss(gate, "chair25", "v2_new")
    assert all(c[0] <= 1.0 - matting.SAFE_CORE for c in cl), cl
    assert not any(_suspect(c) for c in cl)


def test_the_core_check_is_quiet_where_v2_rightly_drops_background(gate):
    for name in ("davos40", "call15"):   # Davos: the dark blue wall beside the shoulder v1 kept; call: the toy and the white door left and right of the body (lower down)
        cl = _loss(gate, name, "v2_new")
        assert not any(_suspect(c) for c in cl), (name, cl)


# ---------------------------------------------------------------------------------------------- the core check on invented frames
H, W = 180, 101


def _head():
    yy, xx = np.mgrid[0:H, 0:W]
    head = ((xx - 50) / 24.0) ** 2 + ((yy - 60) / 32.0) ** 2 <= 1.0
    body = (yy >= 100) & (np.abs(xx - 50) <= 20 + (yy - 100) * 0.5)
    return head | body


def test_a_dark_bite_out_of_the_head_is_a_loss_and_a_pale_wall_v1_kept_is_not():
    p = _head()
    m1 = np.where(p, 255.0, 0.0).astype(np.float32)
    rgb = np.where(p[..., None], FG, BG).astype(np.float32)
    bite = np.zeros_like(p)
    bite[40:75, 55:80] = True
    m2 = np.where(p & ~bite, 255.0, 0.0).astype(np.float32)
    assert _suspect(matting.core_loss(m2, m1, rgb))              # v2 drops hair-coloured person: suspect
    wall = np.zeros_like(p)
    wall[30:70, 74:101] = True                                     # v1 also keeps a pale wall right of the head; v2 drops it: not a loss
    m1w = np.where(p | wall, 255.0, 0.0).astype(np.float32)
    rgbw = np.where(p[..., None], FG, BG).astype(np.float32)
    assert not _suspect(matting.core_loss(np.where(p, 255.0, 0.0).astype(np.float32), m1w, rgbw))
    low = np.zeros_like(p)
    low[150:180, 0:101] = True                                     # a dark desk at the bottom v1 kept and v2 dropped: below the checked band
    m1l = np.where(p | low, 255.0, 0.0).astype(np.float32)
    rgbl = np.where((p | low)[..., None], FG, BG).astype(np.float32)
    assert matting.core_loss(np.where(p, 255.0, 0.0).astype(np.float32), m1l, rgbl) == (0.0, 0.0)


def test_safety_frame_reports_core_loss_and_the_whole_chunk_falls_back():
    p = _head()
    a1 = np.repeat(np.repeat(np.where(p, 255, 0).astype(np.uint8), 4, 0), 4, 1)
    bite = np.zeros_like(p)
    bite[40:75, 55:80] = True
    a2 = np.repeat(np.repeat(np.where(p & ~bite, 255, 0).astype(np.uint8), 4, 0), 4, 1)
    rgb = np.repeat(np.repeat(np.where(p[..., None], FG, BG).astype(np.uint8), 4, 0), 4, 1)
    f = matting.safety_frame(a2, a1, rgb)
    assert f["bad"] and f["why"] == "core_loss" and f["core_loss"] > 0.03
    ok = matting.safety_frame(a1, a1, rgb)
    assert not ok["bad"] and ok["core_loss"] == 0.0
    v = matting.safety_verdict([ok] * 60 + [f] * 30)
    assert v["fallback"] and v["why"] == "core_loss" and v["core_loss_max"] > 0.03


# ---------------------------------------------------------------------------------------------- flicker
def test_a_chunk_where_v2_shimmers_far_more_than_v1_falls_back_and_a_calmer_v2_does_not():
    ok = {"bad": False, "why": "", "extra": 0.0, "ratio": 1.0}
    shimmer = [{**ok, "fl2": 0.45, "fl1": 0.16} for _ in range(89)]   # the cropped Davos clip: 2.8x v1
    v = matting.safety_verdict(shimmer)
    assert v["fallback"] and v["why"] == "flicker"
    calm = [{**ok, "fl2": 0.18, "fl1": 0.09} for _ in range(89)]      # R515's chair at 45 s: twice v1 but tiny: kept
    assert not matting.safety_verdict(calm)["fallback"]
    assert not matting.safety_verdict([{**ok, "fl2": 0.3, "fl1": 0.9} for _ in range(89)])["fallback"]   # the call clip: v2 calmer than v1


def test_safety_frame_measures_flicker_only_on_still_pixels():
    p = _head()
    a = np.repeat(np.repeat(np.where(p, 255, 0).astype(np.uint8), 4, 0), 4, 1)
    rgb = np.full(a.shape + (3,), 120, np.uint8)
    st = {}
    matting.safety_frame(a, a, rgb, st)
    b = a.copy()
    b[::7] = 255 - b[::7]                                          # v2 jumps on still pixels
    f = matting.safety_frame(b, a, rgb, st)
    assert f["fl2"] > 10 * max(f["fl1"], 0.01)
    moving = rgb.copy()
    moving[:] = 200                                                # the picture itself changes everywhere: nothing is still, no measure
    g = matting.safety_frame(a, b, moving, st)
    assert "fl2" not in g


# ---------------------------------------------------------------------------------------------- the tiles
class FakeModel:
    """A 256 x 256 model that answers the mean brightness of each input row (so the merge can be checked) and records its inputs."""
    kind, size = "multi", (256, 256)

    def __init__(self):
        self.seen = []

    def fit(self, w, h):
        k = min(256 / float(w), 256 / float(h))
        return max(2, int(round(w * k))), max(2, int(round(h * k)))

    def small(self, rgb):
        from PIL import Image
        return np.asarray(Image.fromarray(rgb).resize(self.fit(rgb.shape[1], rgb.shape[0])), dtype=np.uint8)

    def confidence(self, s):
        self.seen.append(s.shape[:2])
        return np.repeat(s[..., 0].mean(1, keepdims=True) / 255.0, s.shape[1], 1).astype(np.float32)


def test_an_upright_frame_is_seen_on_square_tiles_that_cover_it_with_overlap_and_a_whole_pass():
    f = FakeModel()
    t = matting.TiledSegmenter(f, mode="portrait", merge="avg_full")
    rgb = np.repeat(np.linspace(0, 255, 720).astype(np.uint8)[:, None, None], 406, 1).repeat(3, 2)   # a vertical ramp
    s = t.small(rgb)
    assert s.shape[:2] == (454, 256)                      # the short side is the model's 256: almost twice the detail of one padded pass (144 x 256)
    st = t.starts(454)
    assert st[0] == 0 and st[-1] + 256 == 454 and len(st) == 2 and (st[0] + 256 - st[1]) >= 0.2 * 256
    c = t.confidence(s)
    assert c.shape == (454, 256) and t.tiles_used == 3
    assert f.seen[:2] == [(256, 256), (256, 256)]          # each tile is exactly the model's input: no padding
    col = c[:, 0]
    assert np.all(np.diff(col) > -0.01)                    # the ramp stays a ramp: no step at the seam
    assert abs(col[0] - s[0, 0, 0] / 255.0) < 0.08 and abs(col[-1] - s[-1, 0, 0] / 255.0) < 0.08


def test_landscape_and_nearly_square_frames_keep_one_pass():
    f = FakeModel()
    t = matting.TiledSegmenter(f, mode="portrait", merge="avg_full")
    land = np.zeros((406, 720, 3), np.uint8)
    assert t.small(land).shape[:2] == f.small(land).shape[:2]
    t.confidence(t.small(land))
    assert t.tiles_used == 1 and len(f.seen) == 1
    sq = np.zeros((500, 450, 3), np.uint8)                 # 1.11: below TILE_ASPECT
    assert t.small(sq).shape[:2] == f.small(sq).shape[:2]
    assert matting.TiledSegmenter(f, mode="").small(np.zeros((720, 406, 3), np.uint8)).shape[:2] == f.small(np.zeros((720, 406, 3), np.uint8)).shape[:2]


def test_the_tiled_merge_modes_read_the_module_defaults_at_call_time(monkeypatch):
    monkeypatch.setattr(matting, "TILE_MERGE", "max")
    assert matting.TiledSegmenter(FakeModel()).merge == "max"
    monkeypatch.setattr(matting, "V2_TILES", "")
    assert matting.TiledSegmenter(FakeModel()).mode == ""
    assert matting.V2_TILES == "" and matting.TILE_MERGE == "max"


# ---------------------------------------------------------------------------------------------- the notch fill
def _scene():
    p = _head()
    rgb = np.where(p[..., None], FG, BG).astype(np.uint8)
    c1 = np.where(p, 0.95, 0.02).astype(np.float32)
    return p, rgb, c1


def test_hair_bitten_out_of_the_head_comes_back_and_nothing_else_does():
    p = np.kron(_head(), np.ones((2, 2), bool))                   # 360 x 202, about the tiled map's size (local colours within 17 px)
    rgb = np.where(p[..., None], FG, BG).astype(np.uint8)
    c1 = np.where(p, 0.95, 0.02).astype(np.float32)
    bite = np.zeros_like(p)
    bite[85:115, 128:150] = True                                  # the back of the head at its outline, 30 x 22 px (a bite deeper than the colour radius from the wall is not judged)
    conf = np.where(p & ~bite, 0.95, 0.1).astype(np.float32)
    out, share = matting.fill_notches(conf, c1, rgb)
    assert (out[bite & p] >= 0.5).mean() > 0.9 and share > 0.005   # the dark bite is the person's colour: back
    assert (out[~p] < 0.5).all()                                  # the background stays out


def test_a_pale_wall_v1_kept_beside_the_head_and_a_bite_low_on_the_body_do_not_come_back():
    p, rgb, c1 = _scene()
    wall = np.zeros_like(p)
    wall[30:70, 74:101] = True
    c1w = np.where(p | wall, 0.95, 0.02).astype(np.float32)
    conf = np.where(p, 0.95, 0.05).astype(np.float32)
    out, share = matting.fill_notches(conf, c1w, rgb)
    assert (out[wall & ~p] < 0.5).all() and share == 0.0
    low = np.zeros_like(p)
    low[150:175, 30:70] = True
    conf_low = np.where(p & ~low, 0.95, 0.05).astype(np.float32)
    out, share = matting.fill_notches(conf_low, c1, rgb)
    assert (out[low & p] < 0.5).all() and share == 0.0          # below NOTCH_BAND of the person: a chair or desk may sit there
    flat = np.full_like(rgb, 120)                                 # person and wall of one colour: the colour cannot tell, nothing comes back
    bite = np.zeros_like(p)
    bite[40:75, 55:80] = True
    out, share = matting.fill_notches(np.where(p & ~bite, 0.95, 0.1).astype(np.float32), c1, flat)
    assert share == 0.0


def test_v1_is_untouched_by_r517():
    import inspect
    src = inspect.getsource(matting.alpha_video)
    assert "if V2_TILES:" in src and "TiledSegmenter(seg)" in src
    # R525: the loop was split (key frames); the fill still runs only on the path where the small model stands beside the big one (v2), after the big model's run and the R491 rescue
    v2_part = src.split("if aid is None:")[1].split("emit(i, rgb, small, conf, ref)")[0]
    assert "if NOTCH_FILL:" in v2_part and "aid.confidence(small1)" in v2_part and "# R491 rescue" in v2_part
    assert "if NOTCH_FILL:" not in src.split("if aid is None:")[1].split("continue")[0]   # the v1 branch never fills
    assert matting.V2_TILES == "portrait" and matting.TILE_MERGE == "avg_full" and matting.NOTCH_FILL is True
