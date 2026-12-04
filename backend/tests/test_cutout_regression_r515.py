"""R515: the cut-out regression set and the v2 matte's safety net (docs/CUTOUT_REGRESSION_R515.md).

The owner's video 8e341125 (QA, 4 Dec 2026, matte v2) showed a white block above his head, room fragments at the left and a cut hair edge. Cause: his phone clip is stored 3840 x 2160 with a display
rotation of 90 degrees; ffmpeg 7 prints that as "displaymatrix: rotation of 90.00 degrees", which `matting.probe` did not read, so the portrait picture was decoded upright and SQUEEZED into a landscape
720 x 406 working frame. The small v1 model coped; the multiclass v2 model took the pale door above the head for the person. Fixed for v2 (v1 stays byte for byte); a per-chunk safety net falls back to v1's
mask when v2 keeps a region v1 does not.

The fixture `fixtures/cutout_regression_r515.npz` holds, for the five clips of the set, 3 frames at half the working size as packed booleans only (mask > 128, mask >= 64 for v1, the deployed v2 and the
fixed v2, and the pale pixels OUTSIDE v1's person): no face, no skin, no picture. USD 0, no AWS, no model unless `ai_edge_litert` is installed.
"""
import importlib.util
import os
import subprocess
import sys

import numpy as np
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "lambdas"))

from engine import matting  # noqa: E402
from engine import recording_split as rs  # noqa: E402
from engine.handlers import finalize_handler as fh  # noqa: E402

HAVE_LITERT = importlib.util.find_spec("ai_edge_litert") is not None or importlib.util.find_spec("tflite_runtime") is not None
needs_litert = pytest.mark.skipif(not HAVE_LITERT, reason="ai-edge-litert is not installed on this machine")
FIX = os.path.join(os.path.dirname(__file__), "fixtures", "cutout_regression_r515.npz")
CLIPS = ("new_rot", "call", "chair", "davos", "drawn")
ROTATED = ("new_rot", "chair")   # the two phone clips stored landscape with a display rotation (90 and -90)

BANNER_7 = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'original.mp4':
  Duration: 00:01:25.06, start: 0.000000, bitrate: 61341 kb/s
  Stream #0:0[0x1](eng): Video: hevc (Main) (hvc1 / 0x31637668), yuv420p(tv, bt709), 3840x2160, 61060 kb/s, 29.97 fps, 30 tbr, 90k tbn (default)
      Side data:
        displaymatrix: rotation of {deg} degrees
"""
BANNER_OLD = """  Duration: 00:00:10.00, start: 0.000000, bitrate: 1000 kb/s
  Stream #0:0: Video: h264 (High), yuv420p, 1920x1080, 30 fps
    Metadata:
      rotate          : 90
"""


# ---------------------------------------------------------------------------------------------- the root cause: the rotation
def test_ffmpeg7_display_rotation_gives_the_upright_size_for_v2_and_v1_keeps_its_old_reading():
    for deg in ("90.00", "-90.00"):
        up = matting.probe_text(BANNER_7.format(deg=deg), display_matrix=True)
        assert (up["w"], up["h"]) == (2160, 3840) and up["rotation"] in (90, 270)
        old = matting.probe_text(BANNER_7.format(deg=deg))
        assert (old["w"], old["h"]) == (3840, 2160)          # v1's reading, unchanged: the mask of before, byte for byte
    assert matting.probe_text(BANNER_7.format(deg="180.00"), display_matrix=True)[("w")] == 3840
    for dm in (False, True):                                   # the old tag is read either way
        p = matting.probe_text(BANNER_OLD, display_matrix=dm)
        assert (p["w"], p["h"], p["rotation"]) == (1080, 1920, 90)
    assert matting.probe_text("  Stream #0:0: Video: h264, yuv420p, 1280x720, 25 fps\n")["rotation"] == 0


def test_the_v2_matte_reads_the_rotation_and_v1_does_not(monkeypatch, tmp_path):
    seen = []

    def fake_probe(path, display_matrix=False):
        seen.append(display_matrix)
        raise matting.MattingError("stop")

    monkeypatch.setattr(matting, "probe", fake_probe)
    for v2 in (False, True):
        with pytest.raises(matting.MattingError):
            matting.alpha_video("x.mp4", str(tmp_path / "a.mp4"), v2=v2)
    assert seen == [False, True]


# ---------------------------------------------------------------------------------------------- the safety net, invented frames
SW, SH = 406, 720


def _person():
    yy, xx = np.mgrid[0:SH, 0:SW]
    head = ((xx - 203) / 95.0) ** 2 + ((yy - 260) / 125.0) ** 2 <= 1.0
    body = (yy >= 430) & (np.abs(xx - 203) <= 60 + (yy - 430) * 0.6)
    return (head | body).astype(np.uint8) * 255


def _frame(pale=None):
    rgb = np.full((SH, SW, 3), 120, np.uint8)
    if pale is not None:
        rgb[pale] = 225
    return rgb


def test_a_pale_block_above_the_head_is_suspect_and_edge_differences_are_not():
    p = _person()
    door = np.zeros_like(p, bool)
    door[0:150, 150:260] = True                                # the owner's case: a pale door from the top edge down to the head, joined to it
    v2 = np.maximum(p, door.astype(np.uint8) * 255)
    f = matting.safety_frame(v2, p, _frame(door))
    assert f["bad"] and f["why"] in ("bright_block", "extra_region") and f["extra"] > 0.05 and f["bright"] > 0.9
    grown = np.asarray(matting._erode((255 - p).astype(np.float32), 2) < 128, np.uint8) * 255   # v2's edge 2 px outside v1's everywhere
    assert not matting.safety_frame(grown, p, _frame())["bad"]
    smaller = p.copy()
    smaller[400:430, :] = 0                                    # v2 drops something v1 kept (the R491 wins: wall, toy, cabinet): never suspect
    assert not matting.safety_frame(smaller, p, _frame())["bad"]


def test_a_small_skin_toned_hand_is_kept_but_a_large_extra_region_or_an_area_jump_is_suspect():
    p = _person()
    hand = np.zeros_like(p, bool)
    hand[300:360, 20:90] = True                                # 1.4 % of the frame, mid grey: a hand v1 missed
    assert not matting.safety_frame(np.maximum(p, hand.astype(np.uint8) * 255), p, _frame())["bad"]
    big = np.zeros_like(p, bool)
    big[100:300, 0:70] = True                                  # 4.8 %, not pale: a chunk of room
    f = matting.safety_frame(np.maximum(p, big.astype(np.uint8) * 255), p, _frame())
    assert f["bad"] and f["why"] == "extra_region"
    spots = np.zeros_like(p, bool)
    for k in range(7):                                         # many small separate additions beside the head: no single region is big, the area jumps
        spots[20 + 55 * k:60 + 55 * k, 0:100] = True
        spots[20 + 55 * k:60 + 55 * k, 306:406] = True
    f = matting.safety_frame(np.maximum(p, spots.astype(np.uint8) * 255), p, _frame())
    assert f["bad"] and f["why"] == "area_jump"


def test_one_odd_frame_never_switches_a_chunk_enough_frames_switch_the_whole_chunk():
    ok, bad = {"bad": False, "why": "", "extra": 0.0, "ratio": 1.0}, {"bad": True, "why": "bright_block", "extra": 0.06, "ratio": 1.2}
    assert not matting.safety_verdict([ok] * 88 + [bad] * 2)["fallback"]
    v = matting.safety_verdict([ok] * 80 + [bad] * 10)
    assert v["fallback"] and v["why"] == "bright_block" and v["suspect"] == pytest.approx(0.111, abs=0.001)
    assert matting.safety_verdict([ok] * 17 + [bad] * 3)["fallback"]
    assert not matting.safety_verdict([])["fallback"]


# ---------------------------------------------------------------------------------------------- the regression set (real clips, privacy-safe)
@pytest.fixture(scope="module")
def regset():
    z = np.load(FIX)
    out = {}
    for c in CLIPS:
        n, h, w = (int(x) for x in z[f"{c}__shape"])
        unpack = lambda a: np.unpackbits(a)[: n * h * w].reshape(n, h, w).astype(bool)  # noqa: E731
        out[c] = {"pale": unpack(z[f"{c}__pale"])}
        for v in ("v1", "v2_old", "v2_raw"):
            k, lo = unpack(z[f"{c}__{v}__k"]), unpack(z[f"{c}__{v}__l"])
            out[c][v] = np.where(k, 255, np.where(lo, 100, 0)).astype(np.uint8)   # > 128, 64..128, < 64: what the net reads
    return out


def _up(a):
    return np.repeat(np.repeat(a, 2, axis=-2), 2, axis=-1)


def _flags(r, v):
    rgb = np.where(_up(r["pale"])[..., None], 225, 90).astype(np.uint8).repeat(3, -1)
    return [matting.safety_frame(_up(r[v][i]), _up(r["v1"][i]), rgb[i]) for i in range(len(r["v1"]))]


def test_the_net_fires_on_the_deployed_v2_of_both_rotated_phone_clips(regset):
    for c in ROTATED:
        fl = _flags(regset[c], "v2_old")
        assert sum(f["bad"] for f in fl) >= 2, (c, fl)          # (measured on the whole spans: 69 to 100 % of the frames are suspect, every chunk falls back)
        assert matting.safety_verdict(fl * 30)["fallback"]


def test_the_net_stays_quiet_on_the_fixed_v2_of_every_clip(regset):
    for c in CLIPS:
        fl = _flags(regset[c], "v2_raw")
        # R517: the net's new core check (v2 drops part of v1's person) reads the frame's colours, which this fixture does not carry (person and wall are both grey 90 here, so every drop counts);
        # it is tested on the R517 fixture with its colour map (test_cutout_v2_gate_r517.py). The R515 checks stay quiet on every clip.
        assert not any(f["bad"] and f["why"] != "core_loss" for f in fl), (c, fl)


def test_the_fixed_v2_keeps_no_more_pale_background_than_v1_on_every_clip_and_the_deployed_one_did(regset):
    def pale_kept(r, v):
        return float((_up(r[v] > 128) & _up(r["pale"])).mean())
    for c in CLIPS:
        r = regset[c]
        assert pale_kept(r, "v2_raw") <= pale_kept(r, "v1") + 0.002, c
    for c in ROTATED:
        r = regset[c]
        assert pale_kept(r, "v2_old") > pale_kept(r, "v1") + 0.01, c   # the white block (new_rot) and the chair's pale wall (chair): the failure this file guards


# ---------------------------------------------------------------------------------------------- the trace in the delivery record
def test_the_chunk_and_the_video_row_say_when_a_chunk_fell_back():
    assert rs.matte_trace(None) == {} and rs.matte_trace({"stats": {"mode": "person"}}) == {}
    assert rs.matte_trace({"stats": {"matte": "v2"}}) == {"cutout_matte": "v2"}
    assert rs.matte_trace({"stats": {"matte": "v1_safety", "safety": {"why": "bright_block"}}}) == {"cutout_matte": "v1_safety", "cutout_safety": "bright_block"}
    assert fh.matte_row([{"k": 0, "cutout": "person"}]) == {}
    assert fh.matte_row([{"cutout_matte": "v2"}, {"cutout_matte": "v2"}]) == {"cutout_matte": "v2", "cutout_safety_chunks": 0}
    assert fh.matte_row([{"cutout_matte": "v2"}, {"cutout_matte": "v1_safety", "cutout_safety": "extra_region"}]) == {"cutout_matte": "v2", "cutout_safety_chunks": 1, "cutout_safety": "extra_region"}


# ---------------------------------------------------------------------------------------------- end to end on an invented rotated clip (the model runs)
def _rotated_clip(tmp_path):
    spec = importlib.util.spec_from_file_location("matting_invented_clip", os.path.join(ROOT, "scripts", "matting_invented_clip.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    upright = str(tmp_path / "upright.mp4")
    m.write(upright, 270, 480, 30, (f[0] for f in m.frames(270, 480, 2.0, 30, "busy", 7)))
    from engine import media
    ff = media.ffmpeg_bin()
    stored = str(tmp_path / "stored.mp4")   # as a phone stores it: landscape pixels and a display rotation of 90 degrees (ffmpeg 7 writes and prints a display matrix)
    subprocess.run([ff, "-v", "error", "-y", "-i", upright, "-vf", "transpose=2", "-c:v", "libx264", "-crf", "16", stored], check=True)
    out = str(tmp_path / "rotated.mp4")
    r = subprocess.run([ff, "-v", "error", "-y", "-display_rotation:v:0", "90", "-i", stored, "-c", "copy", out], capture_output=True)
    if r.returncode != 0:
        pytest.skip("this ffmpeg cannot write a display rotation")
    return upright, out


@needs_litert
def test_a_rotated_phone_clip_is_masked_upright_by_v2_and_matches_the_upright_clip(tmp_path):
    upright, rotated = _rotated_clip(tmp_path)
    assert matting.probe(rotated, display_matrix=True)["w"] == 270
    st = matting.alpha_video(rotated, str(tmp_path / "v2.mp4"), v2=True)
    ref = matting.alpha_video(upright, str(tmp_path / "v2_up.mp4"), v2=True)
    assert st["size"] == ref["size"] and st["size"][0] < st["size"][1] and st["rotation"] in (90, 270)
    assert st["matte"] in ("v2", "v1_safety") and "safety" in st
    v1 = matting.alpha_video(rotated, str(tmp_path / "v1.mp4"), v2=False)
    if matting.probe(rotated)["w"] != 270:   # ffmpeg 7: v1 keeps its old reading (landscape working size), byte for byte as before
        assert v1["size"][0] > v1["size"][1]
