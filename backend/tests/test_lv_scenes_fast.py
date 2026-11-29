"""Long-video slice 2: the keyframe-first scene pass on synthetic videos with known cuts: H.264, HEVC, 10-bit, variable frame rate, rotated (display matrix), long GOPs, no keyframes (no model, no network)."""
import numpy as np
import pytest

from lv import media, scenes
from tests import lv_helpers as H

TOL = 0.25
KNOWN = H.KNOWN_CUTS


@pytest.fixture(scope="module")
def vids(tmp_path_factory):
    d = tmp_path_factory.mktemp("lv_fast")
    v = {"h264": H.concat_video(str(d / "h264.mp4")),
         "long_gop": H.concat_video(str(d / "long_gop.mp4"), enc=H.X264_LONG_GOP),
         "one_kf": H.concat_video(str(d / "one_kf.mp4"), enc=H.X264_ONE_KEYFRAME),
         "h264_10bit": H.concat_video(str(d / "h264_10.mp4"), enc=["-c:v", "libx264", "-g", "25", "-profile:v", "high10"], pix_fmt="yuv420p10le")}
    if H.has_encoder("libx265"):
        v["hevc"] = H.concat_video(str(d / "hevc.mp4"), enc=H.X265)
        v["hevc_10bit"] = H.concat_video(str(d / "hevc10.mp4"), enc=H.X265, pix_fmt="yuv420p10le")
    # variable frame rate: about half of the frames dropped at random (seeded), timestamps kept; cuts at 6 and 12
    H.ff("-f", "lavfi", "-i", "testsrc=d=6:s=320x180:r=30", "-f", "lavfi", "-i", "smptebars=d=6:s=320x180:r=30", "-f", "lavfi", "-i", "testsrc2=d=6:s=320x180:r=30",
         "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0,select='gt(random(0),0.45)'[v]", "-map", "[v]", "-fps_mode", "vfr", "-c:v", "libx264", "-g", "30", "-pix_fmt", "yuv420p", str(d / "vfr.mp4"))
    v["vfr"] = str(d / "vfr.mp4")
    # a phone video: stored landscape with a display matrix that turns it 90 degrees (displayed 180x320)
    H.ff("-display_rotation", "90", "-i", v["h264"], "-c", "copy", str(d / "rot90.mp4"))
    v["rot90"] = str(d / "rot90.mp4")
    H.ff("-display_rotation", "180", "-i", v["h264"], "-c", "copy", str(d / "rot180.mp4"))
    v["rot180"] = str(d / "rot180.mp4")
    return v


def found(res, known=KNOWN):
    ts = [c["t"] for c in res["cuts"]]
    return all(any(abs(t - k) <= TOL for t in ts) for k in known) and len(ts) == len(known)


def test_fast_pass_finds_the_known_cuts_and_decodes_fewer_frames_than_the_plain_pass(vids):
    d = media.probe(vids["h264"])["duration_s"]
    fast = scenes.detect(vids["h264"], d, method="fast")
    full = scenes.detect(vids["h264"], d, method="full")
    assert found(fast) and found(full) and fast["method"] == "fast"
    assert fast["frames_analysed"] < full["frames_analysed"] * 0.6      # the full-rate decode happens only around candidate cuts


def test_cuts_that_are_not_on_a_keyframe_are_found_when_the_keyframes_are_4_seconds_apart(vids):
    res = scenes.detect(vids["long_gop"], 28.0, method="fast")
    assert found(res)


def test_a_file_with_one_keyframe_is_still_analysed(vids):
    res = scenes.detect(vids["one_kf"], 28.0, method="fast")
    assert found(res)        # stretches without keyframes longer than MAX_KF_GAP_S are examined at full rate (or the chunk falls back to the plain pass)


@pytest.mark.parametrize("name", ["hevc", "hevc_10bit", "h264_10bit"])
def test_hevc_and_ten_bit_sources(vids, name):
    if name not in vids:
        pytest.skip("no libx265 in this ffmpeg")
    info = media.probe(vids[name])
    assert info["bit_depth"] == (10 if "10" in name else 8) and info["codec"] == ("hevc" if "hevc" in name else "h264")
    assert found(scenes.detect(vids[name], info["duration_s"], method="fast"))


def test_variable_frame_rate(vids):
    info = media.probe(vids["vfr"])
    res = scenes.detect(vids["vfr"], info["duration_s"], method="fast")
    ts = [c["t"] for c in res["cuts"]]
    assert any(abs(t - 6.0) <= 0.4 for t in ts) and any(abs(t - 12.0) <= 0.4 for t in ts) and len(ts) == 2


@pytest.mark.parametrize("name,size", [("rot90", (180, 320)), ("rot180", (320, 180))])
def test_rotated_phone_video_display_size_and_cuts(vids, name, size):
    info = media.probe(vids[name])
    assert (info["width"], info["height"]) == size and info["rotation"] in ((90, 270) if name == "rot90" else (180,))
    assert found(scenes.detect(vids[name], info["duration_s"], method="fast"))


def test_keyframe_times_are_in_file_time(vids):
    kt, kf = scenes.decode_keyframes(vids["long_gop"], 0, 28)
    assert len(kt) == len(kf) and np.allclose(kt[:4], [0.0, 4.0, 8.0, 12.0], atol=0.05)
    kt2, _ = scenes.decode_keyframes(vids["long_gop"], 9.0, 10)     # a chunk that starts in the middle: times are still the time in the file
    assert abs(kt2[0] - 12.0) < 0.05


def test_tiny_files_fall_back_to_the_plain_pass(tmp_path):
    H.ff("-f", "lavfi", "-i", "testsrc=d=1:s=160x90:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp_path / "t.mp4"))
    r = scenes.detect_chunk_fast(str(tmp_path / "t.mp4"), 0.0, 1.0)
    assert r["method"] in ("full", "fast->full") and r["cuts"] == [] or r["method"] == "fixed"


def test_choose_method():
    assert scenes.choose_method({"width": 1280, "height": 720}, 300) == "full"
    assert scenes.choose_method({"width": 1920, "height": 1080}, 300) == "full"
    assert scenes.choose_method({"width": 3840, "height": 2160}, 300) == "fast"
    assert scenes.choose_method({"width": 1080, "height": 1920}, 300) == "full"         # a portrait phone video is 1080 on its short side
    assert scenes.choose_method({"width": 1280, "height": 720}, 3600) == "fast"
    assert scenes.choose_method(None, 100) == "full"


def test_coarse_windows_pure():
    kt = [float(i) for i in range(0, 60)]                      # a keyframe every second
    sc = [0.0] + [0.01] * 59
    assert scenes.coarse_windows(kt, sc, 0.0, 59.0) == []          # nothing changes: nothing to examine
    sc[30] = 0.5
    w = scenes.coarse_windows(kt, sc, 0.0, 59.0)
    assert len(w) == 1 and w[0][0] <= 29.0 and w[0][1] >= 30.0 and w[0][1] - w[0][0] < 3
    assert scenes.coarse_windows([], [], 0.0, 10.0) == [(0.0, 10.0)]
    # a stretch without keyframes longer than MAX_KF_GAP_S is examined whatever its score
    assert scenes.coarse_windows([0.0, 20.0], [0.0, 0.0], 0.0, 20.0)[0][0] == 0.0
    # head and tail stretches of a chunk are examined (the first keyframe is 0.8 s after the start, the last 0.9 s before the end)
    w = scenes.coarse_windows([0.8, 1.8, 2.8], [0.0, 0.0, 0.0], 0.0, 3.7)
    assert w[0][0] == 0.0 and w[-1][1] == 3.7
    # continuous motion: every pair scores about the same, so none stands out
    assert scenes.coarse_windows([float(i) for i in range(40)], [0.0] + [0.12] * 39, 0.0, 39.0) == []


def test_probe_without_ffprobe_gives_the_same_facts(vids, monkeypatch):
    """The Lambda layer has only the static ffmpeg: the facts come from the text of `ffmpeg -i`."""
    from common import ffmpeg_tools as VM
    names = ["h264", "h264_10bit", "rot90", "vfr"] + [n for n in ("hevc_10bit",) if n in vids]
    with_probe = {n: media.probe(vids[n]) for n in names}
    monkeypatch.setattr(VM, "ffprobe_bin", lambda: None)
    for n in names:
        t = media.probe(vids[n])
        p = with_probe[n]
        assert (t["width"], t["height"]) == (p["width"], p["height"]) and t["codec"] == p["codec"] and t["bit_depth"] == p["bit_depth"] and t["has_audio"] == p["has_audio"] and t["vfr"] == p["vfr"], n
        assert abs(t["duration_s"] - p["duration_s"]) < 0.05 and abs(t["fps"] - p["fps"]) < 0.6 and t["rotation"] == p["rotation"], n
