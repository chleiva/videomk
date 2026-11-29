"""Long-video slice 1: frame sampling, mosaics, quality filters (synthetic videos and arrays, no model)."""
import io

import numpy as np
import pytest
from PIL import Image

from lv import frames, scenes
from tests import lv_helpers as H


@pytest.fixture(scope="module")
def vid(tmp_path_factory):
    d = tmp_path_factory.mktemp("lv_frames")
    p = H.concat_video(str(d / "v.mp4"))
    # portrait 180x320 (pillar-boxed in a 16:9 cell)
    H.ff("-f", "lavfi", "-i", "testsrc=d=3:s=180x320:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "portrait.mp4"))
    return {"v": p, "portrait": str(d / "portrait.mp4")}


def test_sampling_counts_follow_the_scene_length():
    mk = lambda L: {"id": 0, "t0": 100.0, "t1": 100.0 + L}
    assert len(frames.scene_times(mk(4.0), "s")) == 3                       # short: the floor of 3
    assert len(frames.scene_times(mk(20.0), "s")) == 4                      # ceil(20 / 5)
    assert len(frames.scene_times(mk(37.0), "s")) == frames.MAX_PER_SCENE   # capped at 8
    assert len(frames.scene_times(mk(0.6), "s")) == 1                       # a very short scene: one frame
    assert len(frames.scene_times(mk(200.0), "s")) > frames.MAX_PER_SCENE   # a long scene is sampled in sub-spans of 60 s


def test_first_and_last_frames_stay_inside_the_scene_and_the_choice_is_seeded():
    s = {"id": 3, "t0": 10.0, "t1": 30.0}
    a, b, c = frames.scene_times(s, "x"), frames.scene_times(s, "x"), frames.scene_times(s, "y")
    assert a == b and a != c
    assert a[0] >= 10.0 + frames.EDGE_S - 1e-9 and a[-1] <= 30.0 - frames.EDGE_S + 1e-9 and a == sorted(a)
    assert all(10.0 <= t < 30.0 for t in a)


def test_global_budget_keeps_one_frame_per_scene_and_trims_the_longest_first():
    sc = [{"id": i, "t0": i * 10.0, "t1": (i + 1) * 10.0} for i in range(30)]   # 30 scenes in 5 minutes
    plan = frames.plan_samples(sc, 300.0, fpm=4)                                 # 4 a minute = 20 frames, but one per scene is the floor
    assert len(plan) == 30 and {p["scene"] for p in plan} == set(range(30))
    sc2 = [{"id": 0, "t0": 0.0, "t1": 250.0}, {"id": 1, "t0": 250.0, "t1": 300.0}]
    plan2 = frames.plan_samples(sc2, 300.0, fpm=2)                               # budget 10
    per = {i: sum(1 for p in plan2 if p["scene"] == i) for i in (0, 1)}
    assert sum(per.values()) == 10 and per[0] >= 1 and per[1] >= 1
    assert frames.frames_per_minute(0.0) == 2 and frames.frames_per_minute(3.0) == 8 and frames.frames_per_minute(50.0) == 8


def test_frames_come_from_the_right_scene(vid):
    res = scenes.detect(vid["v"], 28.0)
    cw, ch = frames.cell_size()
    plan = frames.plan_samples(res["scenes"], 28.0, fpm=8)
    imgs = frames.grab(vid["v"], [p["t"] for p in plan], cw, ch)
    assert len(imgs) == len(plan)
    # the reference of each scene: the frame in its middle; every sample is nearer to its own scene's reference than to any other's
    mids = {s["id"]: frames.grab(vid["v"], [round((s["t0"] + s["t1"]) / 2 * 4) / 4], cw, ch) for s in res["scenes"]}
    ref = {k: list(v.values())[0].astype(np.int16) for k, v in mids.items()}
    for p in plan:
        d = {k: float(np.abs(imgs[p["t"]].astype(np.int16) - r).mean()) for k, r in ref.items()}
        assert min(d, key=d.get) == p["scene"], (p, d)


def test_mosaic_layout_size_and_cells():
    cw, ch = frames.cell_size()
    assert (cw, ch) == (259, 146)
    rng = np.random.default_rng(1)
    samples = [{"scene": i // 5, "t": float(i)} for i in range(80)]
    imgs = {float(i): rng.integers(0, 255, (ch, cw, 3), dtype=np.uint8) for i in range(80)}
    moz = frames.build_mosaics(samples, imgs)
    assert [len(m["cells"]) for m in moz] == [36, 36, 8]
    assert all(m["w"] == 1568 for m in moz) and moz[0]["h"] == 6 * 146 + 7 * 2 and moz[2]["h"] == 2 * 146 + 3 * 2
    assert [c["t"] for c in moz[1]["cells"]][:2] == [36.0, 37.0] and moz[1]["cells"][0]["n"] == 1
    im = Image.open(io.BytesIO(moz[0]["jpeg"]))
    assert im.size == (1568, moz[0]["h"]) and im.format == "JPEG"


def test_mosaic_of_real_frames_is_small_and_ordered(vid):
    res = scenes.detect(vid["v"], 28.0)
    out = frames.sample_and_pack(vid["v"], res["scenes"], 28.0, fpm=8)
    assert len(out["mosaics"]) == 1 and len(out["samples"]) == 5 and out["planned"] == 5
    assert [c["t"] for c in out["mosaics"][0]["cells"]] == sorted(c["t"] for c in out["mosaics"][0]["cells"])
    assert len(out["mosaics"][0]["jpeg"]) < 120_000


def test_span_limits_the_samples_to_a_window(vid):
    res = scenes.detect(vid["v"], 28.0)
    out = frames.sample_and_pack(vid["v"], res["scenes"], 28.0, fpm=8, span=(10.0, 20.0))
    assert all(10.0 <= s["t"] < 20.0 for s in out["samples"]) and len(out["samples"]) == 2


def test_portrait_video_is_pillar_boxed(vid):
    cw, ch = frames.cell_size()
    img = list(frames.grab(vid["portrait"], [1.0], cw, ch).values())[0]
    assert img.shape == (ch, cw, 3)
    assert img[:, :20].max() == 0 and img[:, -20:].max() == 0   # black bars left and right
    assert img[:, cw // 2 - 20:cw // 2 + 20].max() > 100


def test_quality_filter_drops_black_blurred_and_duplicates():
    rng = np.random.default_rng(2)
    sharp = lambda seed: np.random.default_rng(seed).integers(0, 255, (146, 259, 3), dtype=np.uint8)
    black = np.zeros((146, 259, 3), dtype=np.uint8)
    flat = np.full((146, 259, 3), 120, dtype=np.uint8)
    a = sharp(5)
    kept = frames.filter_frames([(1.0, black), (2.0, a), (3.0, a.copy()), (4.0, flat), (5.0, sharp(6))])
    assert [t for t, _ in kept] == [2.0, 5.0]
    # all frames bad: the best one stays
    assert len(frames.filter_frames([(1.0, black), (2.0, black.copy())])) == 1


def test_all_black_video_still_gives_a_frame(tmp_path):
    p = str(tmp_path / "black.mp4")
    H.ff("-f", "lavfi", "-i", "color=c=black:s=320x180:d=10:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", p)
    out = frames.sample_and_pack(p, [{"id": 0, "t0": 0.0, "t1": 10.0}], 10.0)
    assert len(out["samples"]) == 1 and len(out["mosaics"]) == 1
