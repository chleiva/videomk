"""Long-video slice 2: the segmented render (one ffmpeg run per segment, audio in one pass, stream-copy join) gives the same cut as the single-graph render, with exact length and no A/V drift."""
import os

import numpy as np
import pytest

from lv import cutlist, frames, media
from tests import lv_helpers as H


def seg(a, b, imp=3, reason="r"):
    return {"start_s": a, "end_s": b, "importance": imp, "reason": reason}


@pytest.fixture(scope="module")
def vids(tmp_path_factory):
    d = tmp_path_factory.mktemp("lv_segr")
    return {"audio": H.concat_video(str(d / "a.mp4"), audio=True), "silent": H.concat_video(str(d / "s.mp4")), "dir": d}


def test_quantize_makes_whole_frames_and_keeps_the_sum_exact():
    cl = cutlist.build_cut_list([seg(1.01, 3.37), seg(5.0, 9.99), seg(12.0, 12.5)], 30.0, pad_s=0.0)
    q = cutlist.quantize_cut_list(cl, 25.0)
    assert all(abs(c["dur"] * 25 - round(c["dur"] * 25)) < 1e-9 and c["frames"] >= 1 for c in q)
    assert q[0]["out_start"] == 0 and all(a["out_end"] == pytest.approx(b["out_start"]) for a, b in zip(q, q[1:]))
    assert q[-1]["out_end"] == pytest.approx(sum(c["frames"] for c in q) / 25.0)
    assert all(abs(c["dur"] - (o["src_end"] - o["src_start"])) <= 0.5 / 25 + 1e-9 for c, o in zip(q, cl))


def test_segmented_render_has_the_exact_length_synced_audio_and_the_same_pictures_as_the_single_graph(vids, tmp_path):
    cl = cutlist.build_cut_list([seg(6.2, 10.8), seg(11.2, 17.5), seg(22.1, 27.9)], 28.0)
    out = str(vids["dir"] / "seg_cut.mp4")
    chk = cutlist.render_segmented(vids["audio"], cl, out, str(tmp_path / "work"), threads=2)
    assert chk["ok"] and chk["has_audio"] and chk["segments"] == 3 and chk["duration_error_s"] < 0.06 and chk["av_sync_delta_s"] < 0.06
    assert os.listdir(tmp_path / "work") == []                    # the work files are removed
    info = media.probe(out)
    assert (info["width"], info["height"]) == (320, 180) and round(info["fps"]) == 25 and info["has_audio"]
    ref = str(vids["dir"] / "single_cut.mp4")
    cutlist.render(vids["audio"], cl, ref)
    cw, ch = frames.cell_size()
    ts = [1.0, 6.0, 9.0, 12.0]
    a, b = frames.grab(out, ts, cw, ch), frames.grab(ref, ts, cw, ch)
    assert all(np.abs(a[t].astype(np.int16) - b[t].astype(np.int16)).mean() < 12 for t in ts)         # the same picture at the same place (the two encodes differ by a frame at most)
    assert abs(chk["duration_s"] - media.probe(ref)["duration_s"]) < 0.2


def test_no_drift_with_many_short_cuts(vids, tmp_path):
    segs = [seg(0.5 + i * 0.97, 0.5 + i * 0.97 + 0.61) for i in range(24)]                  # 24 segments of 0.61 s: not whole frames
    cl = cutlist.build_cut_list(segs, 28.0, pad_s=0.0)
    chk = cutlist.render_segmented(vids["audio"], cl, str(vids["dir"] / "many.mp4"), str(tmp_path / "w"), threads=2)
    assert chk["ok"] and chk["av_sync_delta_s"] < 0.06 and chk["segments"] == 24


def test_segmented_render_of_a_silent_source_and_a_failing_segment(vids, tmp_path):
    cl = cutlist.build_cut_list([seg(6.0, 11.0), seg(18.0, 22.0)], 28.0, pad_s=0.0)
    chk = cutlist.render_segmented(vids["silent"], cl, str(vids["dir"] / "silent_cut.mp4"), str(tmp_path / "w"), threads=2)
    assert chk["ok"] and not chk["has_audio"] and chk["segments"] == 2

    class Bad:
        returncode, stderr = 1, b"boom"
    with pytest.raises(RuntimeError, match="segment 0 failed"):
        cutlist.render_segmented(vids["silent"], cl, str(vids["dir"] / "x.mp4"), str(tmp_path / "w2"), run=lambda cmd: Bad())
    with pytest.raises(ValueError):
        cutlist.render_segmented(vids["silent"], [], str(vids["dir"] / "y.mp4"), str(tmp_path / "w3"))
