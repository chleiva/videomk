"""Long-video slice 2: the selection checked on the REAL model outputs of the slice-2 live check (29 Nov 2026, QA, same 298 s video as slice 1), replayed through the deterministic validators with no model, and the trim rule."""
import json
import os

import pytest

from lv import cutlist, entries as E

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "lv")


def fx(sub, name):
    with open(os.path.join(FIX, sub, name)) as f:
        return json.load(f)


@pytest.fixture(scope="module")
def src():
    tr, sc = fx("live_2026-11-29", "transcript.json"), fx("live_2026-11-29", "scenes.json")
    return tr["segments"], sc["scenes"], [c["t"] for c in sc["cuts"]]


def validated(name, src, sub="live_2026-11-29-slice2"):
    segs, scenes, cuts = src
    raw = fx(sub, name)
    return raw, cutlist.validate_selection(raw["segments"], 298.0, raw["target_s"], cuts=cuts, speech=segs, mode=raw["mode"])


def test_summary_with_the_transcript_in_the_prompt_lands_on_the_target_and_keeps_all_four_videos(src):
    raw, out = validated("selection_raw_summary_60.json", src)
    asked = sum(s["end_s"] - s["start_s"] for s in raw["segments"])
    assert 60 < asked < 90                                           # the model still overshoots, now by 35 % (slice 1: 90 to 100 %): the validator makes the rest
    assert abs(out["total_s"] - 60.0) <= 60 * 0.05 and len(out["segments"]) == 8
    starts = [s["start_s"] for s in out["segments"]]
    assert any(a < 123 for a in starts) and any(123.4 <= a < 199 for a in starts) and any(201 <= a < 262 for a in starts) and any(a >= 265 for a in starts)
    assert not any("dropped" in n for n in out["notes"])             # nothing is dropped: every part is trimmed instead
    assert all(b["start_s"] >= a["end_s"] for a, b in zip(out["segments"], out["segments"][1:]))


def test_the_model_now_ends_its_segments_on_spoken_sentence_ends(src):
    segs, _, _ = src
    raw = fx("live_2026-11-29-slice2", "selection_raw_summary_60.json")
    ends = [s["end"] for s in segs]
    assert sum(1 for s in raw["segments"] if any(abs(s["end_s"] - x) < 0.3 for x in ends)) >= 6        # 8 of 8 on the live run with `[start-end]` in the transcript; 0 of 5 in slice 1


def test_a_request_for_parts_of_about_30_seconds_is_met(src):
    raw, out = validated("selection_raw_parts_30.json", src)
    assert [round(s["end_s"] - s["start_s"]) for s in raw["segments"]] == [30, 30, 30]
    assert abs(out["total_s"] - 90.0) <= 90 * 0.05 and out["notes"] == [] and len(out["segments"]) == 3
    # each part lies inside the video it comes from (sky 123.4 to 199.6, vaccines 201.7 to 262.9): no part straddles a join
    assert all((123.4 <= s["start_s"] and s["end_s"] <= 199.7) or (201.6 <= s["start_s"] and s["end_s"] <= 263.0) for s in out["segments"])


def test_the_prompt_with_the_transcript_cost_what_the_design_said():
    for n in ("selection_raw_summary_60.json", "selection_raw_parts_30.json"):
        meta = fx("live_2026-11-29-slice2", n)["meta"]
        assert 2000 < meta["tokens_in"] < 3500 and meta["tokens_out"] < 800 and meta["cost_usd"] < 0.012      # slice 1: 1,213 in / 341 out, 0.0058


def test_slice1_outputs_are_unchanged_by_the_new_trim(src):
    raw, out = validated("selection_raw.json", src, sub="live_2026-11-29")
    assert out["total_s"] == pytest.approx(58.45, abs=0.01) and len(out["segments"]) == 5
    segs, _, _ = src
    ends = [s["end"] for s in segs]
    assert all(any(abs(s["end_s"] - e) < 0.02 for e in ends) for s in out["segments"])


def test_trim_picks_the_share_whose_snapped_total_is_closest_to_the_target():
    speech = [{"start": 0, "end": 7.0}, {"start": 8, "end": 16.0}, {"start": 20, "end": 29.0}, {"start": 30, "end": 41.0}]
    segs = [{"start_s": 0.0, "end_s": 41.0, "importance": 3, "reason": "a"}, {"start_s": 60.0, "end_s": 100.0, "importance": 3, "reason": "b"}]
    out, total = cutlist._trim_all(segs, 81.0, 40.0, speech)
    assert abs(total - 40.0) <= 8 and all(o["start_s"] == s["start_s"] and 2.0 <= o["end_s"] - o["start_s"] <= s["end_s"] - s["start_s"] for o, s in zip(out, segs))
    # a selection already inside the band is left alone
    v = cutlist.validate_selection([{"start_s": 0, "end_s": 30, "importance": 3, "reason": "x"}, {"start_s": 40, "end_s": 70, "importance": 3, "reason": "y"}], 100.0, 60.0, mode="summary")
    assert v["total_s"] == 60.0 and v["notes"] == []
