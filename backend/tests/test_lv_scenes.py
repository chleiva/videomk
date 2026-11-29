"""Long-video slice 1: deterministic scene-cut detection on synthetic videos with known cuts (no model, no network)."""
import os
import subprocess

import numpy as np
import pytest

from lv import media, scenes
from tests import lv_helpers as H

TOL = 0.25   # seconds: the analysis rate is 10 fps, so a cut is found to within one frame (0.1 s)


@pytest.fixture(scope="module")
def vids(tmp_path_factory):
    d = tmp_path_factory.mktemp("lv_scenes")
    out = {"cuts": H.concat_video(str(d / "cuts.mp4"))}
    # a 0.1 s white flash in the middle of a scene: not a cut
    H.ff("-f", "lavfi", "-i", "testsrc=d=8:s=320x180:r=25", "-vf", "drawbox=x=0:y=0:w=320:h=180:color=white:t=fill:enable='between(t,3,3.1)'", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "flash.mp4"))
    out["flash"] = str(d / "flash.mp4")
    # a dissolve of 0.8 s starting at 5 s
    H.ff("-f", "lavfi", "-i", "testsrc=d=6:s=320x180:r=25", "-f", "lavfi", "-i", "smptebars=d=6:s=320x180:r=25", "-filter_complex", "[0:v][1:v]xfade=transition=fade:duration=0.8:offset=5[v]", "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "dissolve.mp4"))
    out["dissolve"] = str(d / "dissolve.mp4")
    # variable frame rate: about half of the frames dropped at random (seeded), timestamps kept
    H.ff("-f", "lavfi", "-i", "testsrc=d=6:s=320x180:r=30", "-f", "lavfi", "-i", "smptebars=d=6:s=320x180:r=30", "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0,select='gt(random(0),0.45)'[v]", "-map", "[v]", "-fps_mode", "vfr", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "vfr.mp4"))
    out["vfr"] = str(d / "vfr.mp4")
    # tiny files
    H.ff("-f", "lavfi", "-i", "testsrc=d=1:s=160x90:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "tiny.mp4"))
    out["tiny"] = str(d / "tiny.mp4")
    H.ff("-f", "lavfi", "-i", "testsrc=d=0.4:s=160x90:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "tiny2.mp4"))
    out["tiny2"] = str(d / "tiny2.mp4")
    # audio only (no video track): the fixed-scene fallback
    H.ff("-f", "lavfi", "-t", "45", "-i", "sine=f=300", str(d / "audio.wav"))
    out["audio"] = str(d / "audio.wav")
    # a static picture with slow drift: no cuts at all
    H.ff("-f", "lavfi", "-i", "testsrc2=d=20:s=320x180:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "single.mp4"))
    out["single"] = str(d / "single.mp4")
    return out


def times(res):
    return [c["t"] for c in res["cuts"]]


def test_hard_cuts_found_at_known_times_precision_and_recall_one(vids):
    res = scenes.detect(vids["cuts"], 28.0)
    got = times(res)
    assert len(got) == len(H.KNOWN_CUTS), got
    for want, t in zip(H.KNOWN_CUTS, got):
        assert abs(want - t) <= TOL, (want, t)
    assert [round(s["t1"] - s["t0"], 1) for s in res["scenes"]] == [6.0, 5.0, 7.0, 4.0, 6.0]
    assert res["fallback_chunks"] == []


def test_chunked_detection_gives_the_same_cuts_as_one_pass(vids):
    one = times(scenes.detect(vids["cuts"], 28.0))
    # three chunks that overlap by 2 s, the third cut (18 s) inside an overlap: seen twice, reported once
    chunked = times(scenes.detect(vids["cuts"], 28.0, chunks=[(0, 10), (8, 19), (17, 28)]))
    assert len(chunked) == len(one)
    assert all(abs(a - b) <= 0.15 for a, b in zip(one, chunked))


def test_a_flash_is_not_a_cut(vids):
    assert times(scenes.detect(vids["flash"], 8.0)) == []


def test_a_dissolve_is_found_once(vids):
    got = times(scenes.detect(vids["dissolve"], 11.0))
    assert len(got) == 1 and 4.9 <= got[0] <= 5.9


def test_variable_frame_rate_is_normalised(vids):
    info = media.probe(vids["vfr"])
    assert info["vfr"] is True
    got = times(scenes.detect(vids["vfr"], info["duration_s"]))
    assert len(got) == 1 and abs(got[0] - 6.0) <= TOL


def test_no_cuts_in_a_single_scene(vids):
    res = scenes.detect(vids["single"], 20.0)
    assert res["cuts"] == [] and len(res["scenes"]) == 1 and res["scenes"][0]["t1"] == 20.0


def test_tiny_files_do_not_crash(vids):
    for k, d in (("tiny", 1.0), ("tiny2", 0.4)):
        res = scenes.detect(vids[k], d)
        assert res["cuts"] == [] and len(res["scenes"]) == 1


def test_undecodable_chunk_falls_back_to_fixed_scenes(vids):
    res = scenes.detect(vids["audio"], 45.0)
    assert res["fallback_chunks"] == [[0.0, 45.0]]
    assert [round(s["t0"], 1) for s in res["scenes"]] == [0.0, 20.0, 40.0]


def test_merge_cuts_unit():
    # the same cut seen twice, and a cut that leaves a 1 s scene (the weaker one goes)
    cuts = [(5.0, 0.4, "cut"), (5.2, 0.6, "cut"), (9.0, 0.5, "cut"), (10.0, 0.3, "cut"), (20.0, 0.9, "cut")]
    out = scenes.merge_cuts(cuts, start=0.0, end=30.0)
    assert [c[0] for c in out] == [5.2, 9.0, 20.0]
    # a short first scene: the first cut goes
    assert [c[0] for c in scenes.merge_cuts([(0.8, 0.5, "cut"), (9.0, 0.7, "cut")], start=0.0, end=30.0)] == [9.0]


def test_scenes_from_cuts_cover_the_file():
    sc = scenes.scenes_from_cuts([(5.0, 0.5, "cut"), (9.0, 0.5, "cut")], 12.0)
    assert [(s["t0"], s["t1"]) for s in sc] == [(0.0, 5.0), (5.0, 9.0), (9.0, 12.0)]


def test_scores_are_zero_for_identical_frames_and_high_for_a_cut():
    a = np.full((10, scenes.H, scenes.W, 3), 100, dtype=np.uint8)
    b = np.full((10, scenes.H, scenes.W, 3), 200, dtype=np.uint8)
    sc = scenes.scores_of(np.concatenate([a, b]))
    assert sc[1:10].max() == 0.0 and sc[10] > 0.3
    assert [round(t, 1) for t, _, _ in scenes.detect_in_frames(np.concatenate([a, a, b, b]), 10)] == [2.0]
