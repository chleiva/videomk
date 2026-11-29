"""Long-video slice 2: deterministic splitting of long timeline entries, the compact transcript per scene, and the selection prompt that carries it. No model, no network; the REAL slice-1 live outputs are the fixtures."""
import json
import os

import pytest

from lv import entries as E, passes
from lv.ledger import Ledger


def live(name):
    with open(os.path.join(os.path.dirname(__file__), "fixtures", "lv", "live_2026-11-29", name)) as f:
        return json.load(f)


def seg(a, b, text, spk="S1"):
    return {"start": a, "end": b, "speaker": spk, "text": text}


# ---- split
def test_nothing_changes_when_every_entry_is_short_enough():
    es = [{"id": "e1", "start_s": 0, "end_s": 45.0, "title": "t", "summary": "s", "speakers": [], "topics": [], "importance": 3}]
    out = E.split_long_entries(es, [], [], 45.0)
    assert [(e["start_s"], e["end_s"]) for e in out] == [(0, 45.0)] and "part" not in out[0]
    assert E.split_long_entries(es, [], [], 0) == es or E.split_long_entries(es, [], [], 0)[0]["end_s"] == 45.0     # 0 = no limit


def test_a_long_entry_is_cut_at_sentence_ends_near_equal_parts():
    segs = [seg(0, 20, "One."), seg(21, 38, "Two is a longer sentence."), seg(39, 61, "Three goes on and on"), seg(62, 80, "and ends here."), seg(81, 100, "Four!")]
    out = E.split_long_entries([{"id": "e1", "start_s": 0, "end_s": 100, "title": "Talk", "summary": "s", "speakers": ["S1"], "topics": ["x"], "importance": 4}], segs, [], 45.0)
    # 100 s -> 3 parts, ideal borders at 33.3 and 66.7; sentence ends within 30 % of a part (10 s): 38 and 80? 38 is 4.7 s from 33.3; 61 is not a sentence end; 80 is 13 s from 66.7 (outside), so the next best are used
    bounds = [(e["start_s"], e["end_s"]) for e in out]
    assert len(out) == 3 and bounds[0][0] == 0 and bounds[-1][1] == 100 and all(a[1] == b[0] for a, b in zip(bounds, bounds[1:]))
    assert bounds[0][1] == 38.0                                  # a sentence end
    assert all(b - a <= 45.0 for a, b in bounds)
    assert [e["title"] for e in out] == ["Talk (1/3)", "Talk (2/3)", "Talk (3/3)"] and [e["id"] for e in out] == ["e1", "e2", "e3"] and out[0]["part"] == [1, 3] and out[0]["split_from"] == "e1"
    assert all(e["importance"] == 4 and e["topics"] == ["x"] and e["summary"] == "s" for e in out)


def test_scene_cut_is_the_second_choice_then_a_pause_then_the_ideal_point():
    ent = [{"id": "e1", "start_s": 0, "end_s": 80, "title": "T", "summary": "", "speakers": [], "topics": [], "importance": 3}]
    # two parts, ideal border 40, tolerance 12 s
    assert E.split_points(0, 80, [], [43.0], 45.0) == [43.0]                                   # a scene cut
    assert E.split_points(0, 80, [seg(0, 36, "no end")], [43.0], 45.0) == [43.0]                 # a scene cut beats a pause
    assert E.split_points(0, 80, [seg(0, 36, "stops mid")], [], 45.0) == [36.0]                  # a pause between segments
    assert E.split_points(0, 80, [], [], 45.0) == [40.0]                                       # nothing near: the ideal point
    assert E.split_points(0, 80, [seg(0, 39, "Sentence end.")], [41.0], 45.0) == [39.0]        # sentence end beats a nearer scene cut
    assert E.split_points(0, 80, [seg(0, 70, "Far away.")], [], 45.0) == [40.0]               # a sentence end outside the tolerance is not used
    out = E.split_long_entries(ent, [], [], 45.0)
    assert [(e["start_s"], e["end_s"]) for e in out] == [(0, 40.0), (40.0, 80)]


def test_no_part_is_ever_longer_than_the_limit_even_when_the_best_boundary_is_far_off():
    for end in (46, 90, 91, 100, 121.2, 137, 200, 600):
        for segs in ([], [seg(0, 5, "Early.")], [seg(0, end - 5, "Late.")], [seg(0, 44, "At 44."), seg(44.5, 89, "At 89.")]):
            pts = E.split_points(0, end, segs, [], 45.0)
            b = [0] + pts + [end]
            assert all(0 < y - x <= 45.0 + 1e-9 for x, y in zip(b, b[1:])), (end, segs, pts)


def test_parts_never_get_shorter_than_the_minimum():
    pts = E.split_points(0, 46, [seg(0, 44, "Close to the end.")], [], 45.0)
    assert pts and 46 - pts[-1] >= E.MIN_PART_S - 1e-9 and pts[0] >= E.MIN_PART_S


def test_speakers_of_a_part_are_the_ones_who_speak_in_it():
    segs = [seg(0, 44, "A says this.", "S1"), seg(45, 90, "B answers.", "S2")]
    out = E.split_long_entries([{"id": "e1", "start_s": 0, "end_s": 90, "title": "T", "summary": "", "speakers": ["S1", "S2"], "topics": [], "importance": 3}], segs, [], 45.0)
    assert [(e["start_s"], e["end_s"]) for e in out] == [(0, 45.0), (45.0, 90)] and [e["speakers"] for e in out] == [["S1"], ["S2"]]       # the sentence end at 44 would leave 46 s: not allowed


def test_the_real_slice1_timeline_is_split_to_at_most_the_limit_on_sentence_boundaries():
    tl, tr, sc = live("timeline.json"), live("transcript.json"), live("scenes.json")
    assert max(e["end_s"] - e["start_s"] for e in tl["entries"]) > 70            # the model's own entries: up to 76 s although the prompt said about 30
    cuts = [c["t"] for c in sc["cuts"]]
    out = E.split_long_entries(tl["entries"], tr["segments"], cuts, 45.0)
    assert len(out) > len(tl["entries"]) and max(e["end_s"] - e["start_s"] for e in out) <= 45.0 + 1e-6
    assert all(a["end_s"] == b["start_s"] for a, b in zip(out, out[1:])) and out[0]["start_s"] == 0 and out[-1]["end_s"] == 298.0
    speech_ends = [s["end"] for s in tr["segments"]]
    inner = [e["start_s"] for e in out if e.get("part") and e["part"][0] > 1]
    assert inner and sum(any(abs(t - x) < 0.02 for x in speech_ends + cuts) for t in inner) >= len(inner) - 1       # inner borders sit on a speech end or a cut
    assert [e["id"] for e in out] == [f"e{i}" for i in range(1, len(out) + 1)]
    # a request for parts of about 30 s can now be met: the median entry is 25 to 40 s
    lens = sorted(e["end_s"] - e["start_s"] for e in out if e["end_s"] - e["start_s"] > 5)
    assert 20 <= lens[len(lens) // 2] <= 45


# ---- transcript by scene
def test_transcript_by_scene_one_line_per_scene_with_speech():
    scenes = [{"t0": 0, "t1": 10}, {"t0": 10, "t1": 20}, {"t0": 20, "t1": 30}]
    segs = [seg(1, 4, "Hello there."), seg(5, 9, "How are you?", "S2"), seg(22, 25, "Third scene.")]
    t = E.transcript_by_scene(segs, scenes)
    assert t.splitlines() == ["0-10 S1 [1.0-4.0]: Hello there. | S2 [5.0-9.0]: How are you?", "20-30 S1 [22.0-25.0]: Third scene."]
    assert E.transcript_by_scene([], scenes) == ""
    assert E.transcript_by_scene(segs, []).startswith("0-")       # no scene list: one scene


def test_a_segment_belongs_to_the_scene_it_starts_in():
    t = E.transcript_by_scene([seg(8, 14, "Crosses the cut.")], [{"t0": 0, "t1": 10}, {"t0": 10, "t1": 20}])
    assert t.startswith("0-10 ") and "10-20" not in t


def test_long_scene_text_keeps_its_beginning_and_its_end_under_the_budget():
    words = " ".join(f"w{i}" for i in range(400))
    t = E.transcript_by_scene([seg(0, 50, words)], [{"t0": 0, "t1": 60}], max_chars=300)
    body = t.split(": ", 1)[1]
    assert " … " in body and body.startswith("w0 ") and body.endswith("w399") and len(t) < 400
    many = [{"t0": i * 10, "t1": i * 10 + 10} for i in range(100)]
    segs = [seg(i * 10 + 1, i * 10 + 9, "x" * 300 + ".") for i in range(100)]
    full = E.transcript_by_scene(segs, many, max_chars=8000)
    assert len(full) < 8000 + 100 * 40          # the floor per scene is 40 characters of text plus its prefix
    assert len(full.splitlines()) == 100


def test_the_real_transcript_fits_the_budget_and_is_compact():
    tr, sc = live("transcript.json"), live("scenes.json")
    t = E.transcript_by_scene(tr["segments"], sc["scenes"])
    raw = sum(len(s["text"]) for s in tr["segments"])
    assert 0 < len(t) <= E.TRANSCRIPT_CHARS and len(t) < raw * 1.6
    assert len(t.splitlines()) <= len(sc["scenes"])


# ---- the selection prompt
def _entries():
    return passes.merge_windows([{"window": [0, 60], "entries": [{"start_s": 0, "end_s": 30, "title": "A", "summary": "sa", "speakers": ["S1"], "topics": [], "importance": 3},
                                                                 {"start_s": 30, "end_s": 60, "title": "B", "summary": "sb", "speakers": [], "topics": [], "importance": 2}]}])


def test_selection_prompt_carries_the_transcript_only_when_there_is_one():
    es = _entries()
    base = passes.selection_user(es, 60.0, "summary", 20.0)
    assert "Transcript by scene" not in base and base.startswith("Wanted: summary\nTarget length: about 20 seconds") and "[e1] 0-30" in base
    with_t = passes.selection_user(es, 60.0, "summary", 20.0, [seg(1, 3, "Hi.")], [{"t0": 0, "t1": 30}, {"t0": 30, "t1": 60}])
    assert with_t.startswith(base) and with_t.endswith("Transcript by scene (seconds):\n0-30 S1 [1.0-3.0]: Hi.")


def test_selection_pass_sends_the_transcript_and_still_works_without_it():
    es = _entries()
    seen = []

    def llm(system, user, **kw):
        seen.append((system, user))
        return json.dumps({"mode": "summary", "segments": [{"start_s": 1, "end_s": 20, "importance": 3, "reason": "r"}], "notes": ""}), {"model": "m", "tokens_in": 10, "tokens_out": 5, "cost_usd": 0.0001, "stop_reason": "end_turn"}
    r = passes.selection_pass(es, 60.0, Ledger(cap_usd=1), prompt="x", target_s=20, llm_call=llm, segments=[seg(1, 3, "Hi.")], scenes=[{"t0": 0, "t1": 60}])
    assert "Transcript by scene" in seen[0][1] and "transcript of each scene" in seen[0][0] and r["segments"][0]["end_s"] == 20
    passes.selection_pass(es, 60.0, Ledger(cap_usd=1), prompt="x", target_s=20, llm_call=llm)
    assert "Transcript by scene" not in seen[1][1]


# ---- slice 5a: identical consecutive entries are one line in the selection prompt
def _ent(i, a, b, title, summary, imp=3, spk=(), topics=()):
    return {"id": f"e{i}", "start_s": a, "end_s": b, "title": title, "summary": summary, "speakers": list(spk), "topics": list(topics), "importance": imp}


def test_merge_identical_joins_consecutive_equal_texts_and_keeps_the_cut_points():
    es = [_ent(1, 0, 40, "Title card (1/3)", "A slide.", 1), _ent(2, 40, 80, "Title card (2/3)", "A slide.", 2, ["S1"]), _ent(3, 80, 100, "Title card (3/3)", "a  slide", 1, ["S2"]),
          _ent(4, 100, 130, "Talk", "Words.", 4)]
    m = E.merge_identical(es)
    assert len(m) == 2 and (m[0]["start_s"], m[0]["end_s"]) == (0, 100) and m[0]["title"] == "Title card" and m[0]["id"] == "e1" and m[0]["merged_ids"] == ["e1", "e2", "e3"]
    assert m[0]["cut_points"] == [40, 80] and m[0]["importance"] == 2 and m[0]["speakers"] == ["S1", "S2"] and "part" not in m[0]
    assert m[1] == es[3] and es[1]["end_s"] == 80                               # a single entry is unchanged, the input is not touched
    assert E.merge_identical([]) == []


def test_merge_identical_only_merges_neighbours_not_a_text_that_comes_back_later():
    es = [_ent(1, 0, 10, "A", "same"), _ent(2, 10, 20, "B", "other"), _ent(3, 20, 30, "A", "same")]
    assert [e["id"] for e in E.merge_identical(es)] == ["e1", "e2", "e3"]


def test_merge_identical_on_the_recorded_30_minute_timeline():
    rec = live("lv_live_a_timeline.json")["timeline"]["entries"]
    m = E.merge_identical(rec)
    assert len(rec) == 45 and len(m) == 13                                       # one entry per model entry again
    assert m[0]["merged_ids"][0] == "e1" and (m[0]["start_s"], m[0]["end_s"]) == (0.0, 267.2) and len(m[0]["cut_points"]) == 5     # the six title cards
    assert m[-1]["end_s"] == rec[-1]["end_s"] and all(a["end_s"] == b["start_s"] for a, b in zip(m, m[1:]))      # no gap, no overlap, same span
    before, after = passes.timeline_text(rec), passes.timeline_text(m)
    assert len(after) < 0.4 * len(before)                                        # about 3x fewer prompt characters
    user = passes.selection_user(rec, 1816.17, "a 3-minute summary", 180.0)
    assert "[e1-e6] 0-267.2" in user and "(1/6)" not in user and user.count("Footage of Earth") == 1


def test_the_split_still_works_and_the_selection_prompt_sees_the_merged_text(monkeypatch):
    es = [{"id": "e1", "start_s": 0, "end_s": 100, "title": "Talk", "summary": "s", "speakers": [], "topics": [], "importance": 3}]
    parts = E.split_long_entries(es, [], [], 45.0)
    assert len(parts) == 3 and all(p["title"].startswith("Talk (") for p in parts)
    m = E.merge_identical(parts)
    assert len(m) == 1 and (m[0]["start_s"], m[0]["end_s"]) == (0, 100) and m[0]["cut_points"] == [p["start_s"] for p in parts[1:]]
