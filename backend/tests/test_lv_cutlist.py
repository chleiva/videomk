"""Long-video slice 1: selection validators, the cut list and the local ffmpeg render (synthetic videos; checked with ffprobe and by comparing frames)."""
import numpy as np
import pytest

from lv import cutlist, frames, media
from tests import lv_helpers as H


def seg(a, b, imp=3, reason="r"):
    return {"start_s": a, "end_s": b, "importance": imp, "reason": reason}


def test_validate_clamps_drops_short_merges_and_snaps_to_boundaries():
    speech = [{"start": 5.8, "end": 10.9, "speaker": "S1", "text": "x"}]
    out = cutlist.validate_selection([seg(6.4, 10.8), seg(-5, 1.0), seg(10.9, 14.0), seg(20, 400)], 100.0, cuts=[6.0, 11.0, 18.0], speech=speech)
    s = out["segments"]
    # 6.4 snaps to the speech start 5.8 (0.6 away; the cut at 6.0 is nearer: 0.4) and 10.8 to the cut/speech end 11.0; 10.9..14 merges into it; the 1 s one is dropped; 20..400 is clipped to 100
    assert s[0]["start_s"] == 6.0 and s[0]["end_s"] == 14.0 and s[-1]["end_s"] == 100.0
    assert len(s) == 2 and any("shorter" in n for n in out["notes"])


def test_validate_fits_the_target_dropping_the_least_important_first():
    segs = [seg(0, 20, 5), seg(30, 50, 1), seg(60, 80, 3)]
    out = cutlist.validate_selection(segs, 100.0, target_s=45)
    assert [(s["start_s"], s["end_s"]) for s in out["segments"]] == [(0, 20), (60, 80)] and out["total_s"] == 40
    one = cutlist.validate_selection([seg(0, 90, 5)], 100.0, target_s=30)
    assert one["total_s"] == pytest.approx(34.5) and "trimmed" in " ".join(one["notes"])
    short = cutlist.validate_selection([seg(0, 10)], 100.0, target_s=60)
    assert any("under the target" in n for n in short["notes"])


def test_a_summary_over_the_target_is_trimmed_everywhere_not_cut_down_to_two_parts():
    speech = [{"start": 100.0, "end": 118.0, "speaker": "S1", "text": "x"}, {"start": 118.5, "end": 130.0, "speaker": "S1", "text": "y"}]
    segs = [seg(0, 30, 3), seg(100, 140, 4), seg(200, 230, 3), seg(300, 340, 5)]       # 140 s asked for 70
    out = cutlist.validate_selection(segs, 400.0, target_s=70, speech=speech, mode="summary")
    assert len(out["segments"]) == 4 and [s["start_s"] for s in out["segments"]] == [0, 100, 200, 300] and out["total_s"] <= 70 * 1.15
    assert out["segments"][1]["end_s"] == 118.0            # moved back (the cut at 120 s would be inside a sentence) to the end of a sentence
    assert any("trimmed every segment" in n for n in out["notes"])
    # an extraction keeps what matters whole and drops the rest
    ex = cutlist.validate_selection(segs, 400.0, target_s=70, mode="extract")
    assert len(ex["segments"]) < 4 and all(s["end_s"] - s["start_s"] in (30, 40) for s in ex["segments"])


def test_validate_flags_a_jump_cut_machine(monkeypatch):
    monkeypatch.setattr(cutlist, "MIN_SEGMENT_S", 0.5)
    monkeypatch.setattr(cutlist, "MIN_OUT_SEGMENT_S", 0.5)   # with the 2 s minimum the rule cannot trigger (30 a minute at most): it is the safety net for a lower minimum
    segs = [seg(i * 5.0, i * 5.0 + 1.0) for i in range(40)]
    assert any("jump-cut" in n for n in cutlist.validate_selection(segs, 300.0)["notes"])


def test_cut_list_pads_never_overlap_and_keep_the_output_timeline():
    cl = cutlist.build_cut_list([seg(10.0, 20.0), seg(20.2, 30.0), seg(99.0, 100.0)], 100.0)
    assert cl[0]["src_start"] == 9.85 and cl[0]["src_end"] == 20.15
    assert cl[1]["src_start"] >= cl[0]["src_end"] - 1e-9            # the pad never reaches into the segment before
    assert cl[2]["src_end"] == 100.0                                 # nor past the end of the source
    assert cl[0]["out_start"] == 0 and cl[1]["out_start"] == cl[0]["out_end"] and cl[2]["out_start"] == cl[1]["out_end"]


@pytest.fixture(scope="module")
def vids(tmp_path_factory):
    d = tmp_path_factory.mktemp("lv_cut")
    return {"audio": H.concat_video(str(d / "a.mp4"), audio=True), "silent": H.concat_video(str(d / "s.mp4")), "dir": d}


def test_render_makes_the_exact_length_with_synced_audio(vids):
    cl = cutlist.build_cut_list([seg(6.2, 10.8), seg(11.2, 17.5), seg(22.1, 27.9)], 28.0)
    chk = cutlist.render(vids["audio"], cl, str(vids["dir"] / "cut.mp4"))
    assert chk["ok"] and chk["has_audio"] and chk["duration_error_s"] < 0.15 and chk["av_sync_delta_s"] < 0.1
    info = media.probe(str(vids["dir"] / "cut.mp4"))
    assert (info["width"], info["height"]) == (320, 180) and round(info["fps"]) == 25


def test_render_picks_the_right_pictures_at_the_cut_points(vids):
    cl = cutlist.build_cut_list([seg(7.0, 10.0), seg(19.0, 21.0)], 28.0, pad_s=0.0)   # smptebars then rgbtestsrc
    out = str(vids["dir"] / "cut2.mp4")
    cutlist.render(vids["audio"], cl, out)
    cw, ch = frames.cell_size()
    got = frames.grab(out, [1.0, 3.5], cw, ch)
    ref = frames.grab(vids["audio"], [8.0, 19.5], cw, ch)
    a, b = [got[t].astype(np.int16) for t in (1.0, 3.5)]
    ra, rb = [ref[t].astype(np.int16) for t in (8.0, 19.5)]
    assert np.abs(a - ra).mean() < np.abs(a - rb).mean() and np.abs(b - rb).mean() < np.abs(b - ra).mean()


def test_render_a_source_without_audio_gives_a_video_only_cut(vids):
    cl = cutlist.build_cut_list([seg(6.0, 11.0), seg(18.0, 22.0)], 28.0, pad_s=0.0)
    chk = cutlist.render(vids["silent"], cl, str(vids["dir"] / "cut3.mp4"))
    assert chk["ok"] and chk["has_audio"] is False and abs(chk["duration_s"] - 9.0) < 0.15


def test_filter_graph_has_one_trim_pair_per_segment_and_a_concat():
    g = cutlist.filter_graph([{"src_start": 1.0, "src_end": 3.0}, {"src_start": 5.0, "src_end": 6.0}], True)
    assert g.count("trim=start") == 4 and "concat=n=2:v=1:a=1[v][a]" in g and "afade=t=in" in g and "apad=whole_dur=2.000" in g
    assert "[a" not in cutlist.filter_graph([{"src_start": 1.0, "src_end": 3.0}], False)


def test_empty_cut_list_is_refused(vids):
    with pytest.raises(ValueError):
        cutlist.render(vids["audio"], [], str(vids["dir"] / "x.mp4"))


# ---- the real model outputs of the slice-1 live check (29 Nov 2026, QA, a 298 s video made of four QA videos: concat points at 123.4, 201.8 and 265.2 s), replayed through the validators with no model
def _live(name):
    import json
    import os
    with open(os.path.join(os.path.dirname(__file__), "fixtures", "lv", "live_2026-11-29", name)) as f:
        return json.load(f)


def test_real_summary_selection_is_trimmed_to_the_target_and_keeps_all_four_videos():
    raw, tr, sc = _live("selection_raw.json"), _live("transcript.json"), _live("scenes.json")
    assert sum(s["end_s"] - s["start_s"] for s in raw["segments"]) > 100      # the model overshot: it asked for about 114 s when the target was 60
    out = cutlist.validate_selection(raw["segments"], 298.0, raw["target_s"], cuts=[c["t"] for c in sc["cuts"]], speech=tr["segments"], mode=raw["mode"])
    starts = [s["start_s"] for s in out["segments"]]
    assert out["total_s"] <= 60 * 1.15 and len(starts) == 5
    assert any(a < 123 for a in starts) and any(123.4 <= a < 199 for a in starts) and any(201 <= a < 262 for a in starts) and any(a >= 265 for a in starts)
    speech_ends = [x["end"] for x in tr["segments"]]
    assert all(any(abs(s["end_s"] - e) < 0.02 for e in speech_ends) for s in out["segments"])   # every cut ends on the end of a spoken sentence
    cl = cutlist.build_cut_list(out["segments"], 298.0)
    assert all(b["src_start"] >= a["src_end"] - 1e-9 for a, b in zip(cl, cl[1:]))


def test_real_extraction_selection_keeps_the_two_spanish_parts_whole():
    raw, tr, sc = _live("selection_raw_extract.json"), _live("transcript.json"), _live("scenes.json")
    assert raw["mode"] == "extract" and raw["target_s"] is None
    out = cutlist.validate_selection(raw["segments"], 298.0, raw["target_s"], cuts=[c["t"] for c in sc["cuts"]], speech=tr["segments"], mode=raw["mode"])
    assert [(round(s["start_s"]), round(s["end_s"])) for s in out["segments"]] == [(0, 121), (202, 263)]
    # all of the real scene cuts the detector found are real picture changes, and the three concat points are among them
    ts = [c["t"] for c in sc["cuts"]]
    assert all(any(abs(t - k) <= 0.25 for t in ts) for k in (123.4, 201.8, 265.2))
