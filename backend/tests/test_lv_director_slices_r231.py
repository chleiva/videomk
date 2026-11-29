"""R231: what the long-video director reads, and where a cut lands in continuous speech. No model, no AWS.

Part 1 (lv.entries.transcript_by_scene, lv.passes.selection_user): a scene longer than 90 s is written as time slices of about 60 s, each its own line with its own start-end, under a budget shared by water-filling.
Part 2 (lv.stt.gaps_from_words, lv.cutlist.PauseMap / snap_to_pauses): when no pause of 0.25 s is within reach, a cut inside a word goes to a word gap (0.12 s or more) or to a sentence end.
Data: tests/fixtures/lv/r231_startalk_600_1200.json (10 minutes of one continuous scene, real Transcribe words, CC0) and tests/fixtures/lv/r213_crew2_words.json (the 14 cut windows of the 2-hour run).
"""
import json
import os
import random
import re

import pytest

from lv import cutlist as C, entries as E, passes, stt, stt_chunks

HERE = os.path.dirname(__file__)
ST = os.path.join(HERE, "fixtures", "lv", "r231_startalk_600_1200.json")
R213 = os.path.join(HERE, "fixtures", "lv", "r213_crew2_words.json")
PAD = C.PAD_S
MARK = re.compile(r"S\d+ \[[0-9.]+-[0-9.]+\]: | \| | … ")


def startalk():
    d = json.load(open(ST))
    words = [{"start": w[0], "end": w[1], "text": w[2]} for w in d["words"]]
    return words, d["segments"], tuple(d["range"])


def seg(a, b, text, spk="S1"):
    return {"start": a, "end": b, "speaker": spk, "text": text}


def speech_segments(rng, seconds, per_s=2.6):
    """Random continuous speech as segments: 4 to 19 s each, a second or less between them, sentence ends on about a third."""
    out, t = [], rng.uniform(0, 2)
    while t < seconds:
        d = rng.uniform(4, 19)
        n = max(1, int(d * per_s))
        text = " ".join(f"w{rng.randint(0, 999)}" for _ in range(n)) + ("." if rng.random() < 0.4 else "")
        out.append(seg(round(t, 2), round(t + d, 2), text, rng.choice(["S1", "S2"])))
        t += d + rng.uniform(0.05, 1.2)
    return out


def lines_of(t):
    """[(start, end, body)] of a transcript_by_scene text."""
    out = []
    for ln in t.splitlines():
        head, body = ln.split(" ", 1)
        a, b = head.split("-")
        out.append((float(a), float(b), body))
    return out


def share(t, segs):
    body = "\n".join(b for _, _, b in lines_of(t))
    return len(MARK.sub("", body)) / max(1, sum(len(s["text"]) for s in segs))


# ============================================================================== part 1: the director's transcript
def test_a_long_scene_is_cut_into_slices_that_cover_it_without_a_gap_and_end_at_sentence_ends():
    words, segs, (r0, r1) = startalk()
    b = E.scene_slices(r0, r1, segs)
    assert b[0] == r0 and b[-1] == r1 and len(b) - 1 == 10                       # 600 s = 10 slices of about 60 s
    assert all(y > x for x, y in zip(b, b[1:]))                                  # consecutive: no gap, no overlap, in order
    assert all(30.0 <= y - x <= 90.0 for x, y in zip(b, b[1:]))
    ends = {round(float(s["end"]), 2) for s in segs}
    assert all(round(x, 2) in ends for x in b[1:-1])                             # every inner boundary is the end of a speech segment (a pause or a speaker change)
    sentence = {round(float(s["end"]), 2) for s in segs if s["text"].rstrip().endswith((".", "?", "!"))}
    assert sum(round(x, 2) in sentence for x in b[1:-1]) >= len(b[1:-1]) - 1     # and nearly all end a sentence


def test_a_scene_of_90_seconds_or_less_stays_one_line_and_a_short_one_is_unchanged_from_before():
    segs = [seg(1, 4, "Hello there."), seg(5, 9, "How are you?", "S2"), seg(22, 25, "Third scene.")]
    scenes = [{"t0": 0, "t1": 10}, {"t0": 10, "t1": 20}, {"t0": 20, "t1": 30}]
    assert E.transcript_by_scene(segs, scenes).splitlines() == ["0-10 S1 [1.0-4.0]: Hello there. | S2 [5.0-9.0]: How are you?", "20-30 S1 [22.0-25.0]: Third scene."]
    assert E.scene_slices(0, 90, segs) == [0, 90] and len(E.scene_slices(0, 91, segs)) == 3


def test_the_r229_case_the_director_reads_the_whole_range_where_it_read_600_characters():
    words, segs, (r0, r1) = startalk()
    scenes = [{"t0": r0, "t1": r1}]
    t = E.transcript_by_scene(segs, scenes, span=(r0, r1))
    ls = lines_of(t)
    assert len(ls) == 10 and ls[0][0] == r0 and ls[-1][1] == r1 and all(a[1] == b[0] for a, b in zip(ls, ls[1:]))     # ten slices, each with its own start-end, together the whole range
    assert share(t, segs) > 0.99                                                                                       # every word reaches the director (it was 600 characters, 5 % of the speech)
    assert 8000 < len(t) < E.TRANSCRIPT_CHARS and len(t) / 3.5 < 4000                                                  # about 3,300 tokens at the guard's count


def test_text_is_never_duplicated_and_every_segment_is_in_exactly_one_line_property():
    for seed in range(40):
        rng = random.Random(seed)
        dur = rng.choice([100, 200, 600, 1500, 3000])
        segs = speech_segments(rng, dur)
        scenes = [{"t0": 0.0, "t1": float(dur) + 30}] if rng.random() < 0.6 else [{"t0": 0.0, "t1": dur / 3}, {"t0": dur / 3, "t1": dur * 2 / 3}, {"t0": dur * 2 / 3, "t1": dur + 30.0}]
        t = E.transcript_by_scene(segs, scenes, max_chars=10 ** 9)                  # no budget: every segment must appear whole, once
        body = "\n".join(b for _, _, b in lines_of(t))
        for s in segs:
            marker = f"{s['speaker']} [{float(s['start']):.1f}-{float(s['end']):.1f}]: {s['text']}"
            assert body.count(marker) == 1
        ls = lines_of(t)
        assert all(a[1] <= b[0] + 1e-9 for a, b in zip(ls, ls[1:]))                  # lines in time order, no overlap
        assert all(y > x for x, y, _ in ls)


def test_the_text_of_a_slice_belongs_to_the_slice_its_segment_starts_in():
    segs = [seg(0, 50, "A " * 20 + "end."), seg(50.5, 62, "B " * 10 + "end."), seg(62.5, 80, "C " * 10 + "end."), seg(80.5, 99, "D " * 10 + "end.")]
    t = E.transcript_by_scene(segs, [{"t0": 0, "t1": 100}])
    ls = lines_of(t)
    assert len(ls) == 2 and "[0.0-50.0]" in ls[0][2] and "[62.5-80.0]" in ls[1][2]
    for (a, b, body) in ls:
        for m in re.finditer(r"\[([0-9.]+)-([0-9.]+)\]", body):
            assert a - 1e-9 <= float(m.group(1)) < b                                    # each segment starts inside the slice that carries it


@pytest.mark.parametrize("minutes", [10, 30, 120])
def test_the_budget_holds_for_a_single_scene_of_any_length_and_the_thinning_is_even(minutes):
    words, segs, _ = startalk()
    base = [{**s, "start": s["start"] - 600, "end": s["end"] - 600} for s in segs]
    tiled = [{**s, "start": round(s["start"] + 600 * k, 2), "end": round(s["end"] + 600 * k, 2)} for k in range(minutes // 10) for s in base]
    t = E.transcript_by_scene(tiled, [{"t0": 0.0, "t1": minutes * 60.0}])
    ls = lines_of(t)
    n_slices = len(E.scene_slices(0.0, minutes * 60.0, tiled)) - 1
    assert len(ls) == n_slices                                                       # no slice is dropped, the middle included
    assert len(t) <= E.TRANSCRIPT_CHARS + 14 * len(ls)                               # the budget plus the prefix of each line (the time range): bounded whatever the length
    assert len(t) / 3.5 <= 7300                                                      # about 7,100 tokens at most, for 2 hours too (the guard's count)
    assert ls[0][0] == 0.0 and ls[-1][1] == minutes * 60.0                           # the lines still span the whole range
    lens = [len(b) for _, _, b in ls]
    if sum(len(MARK.sub("", b)) for _, _, b in ls) < 0.95 * sum(len(s["text"]) for s in tiled):          # thinned: every line is cut to the same limit, none is empty or left whole beside cut ones
        assert max(lens) - min(lens) <= 0.45 * max(lens) + 5 and min(lens) >= E.MIN_SCENE_CHARS
    if minutes == 10:
        assert share(t, tiled) > 0.99
    else:
        assert 0.1 < share(t, tiled) < 0.8                                           # 30 min: about two thirds; 2 hours: about a sixth, spread evenly over the 120 slices


def test_a_2_hour_selection_prompt_is_bounded_and_its_cost_is_stated():
    words, segs, _ = startalk()
    base = [{**s, "start": s["start"] - 600, "end": s["end"] - 600} for s in segs]
    tiled = [{**s, "start": round(s["start"] + 600 * k, 2), "end": round(s["end"] + 600 * k, 2)} for k in range(12) for s in base]
    entries = [{"id": f"e{i}", "start_s": i * 45.0, "end_s": (i + 1) * 45.0, "title": f"Topic {i}", "summary": f"What is said in part {i} of the interview, in a sentence or two of plain words.", "speakers": ["S1"], "topics": ["a", "b"], "importance": 3}
               for i in range(160)]
    user = passes.selection_user(entries, 7200.0, "the main points", 300.0, tiled, [{"t0": 0.0, "t1": 7200.0}])
    tokens = (len(user) + len(passes.SELECT_SYSTEM)) / 3.5
    assert tokens < 32000                                                            # 2 hours of one continuous scene: about 25,000 tokens in, USD 0.05 at 2 USD per million
    assert tokens * 2.0 / 1e6 < 0.07


def test_a_trim_keeps_every_line_inside_its_range_and_ignores_speech_outside():
    words, segs, (r0, r1) = startalk()
    scenes = [{"t0": 0.0, "t1": 3600.0}]                                            # a scene much longer than the range
    t = E.transcript_by_scene(segs, scenes, span=(700.0, 1000.0))
    ls = lines_of(t)
    assert ls and ls[0][0] >= 700.0 and ls[-1][1] <= 1000.0 and len(ls) == 5       # 300 s: five slices
    assert all(float(m.group(2)) > 700.0 and float(m.group(1)) < 1000.0 for _, _, b in ls for m in re.finditer(r"\[([0-9.]+)-([0-9.]+)\]", b))
    assert E.transcript_by_scene(segs, [{"t0": 0, "t1": 100}], span=(700.0, 1000.0)) == ""      # scenes outside the range: nothing
    assert E.transcript_by_scene(segs, [], span=(1300.0, 1400.0)) == ""
    whole = E.transcript_by_scene(segs, [{"t0": r0, "t1": r1}])
    assert E.transcript_by_scene(segs, [{"t0": r0, "t1": r1}], span=(r0, r1)) == whole           # a range equal to the scene changes nothing


def test_the_function_is_deterministic_and_does_not_change_its_input():
    words, segs, (r0, r1) = startalk()
    snapshot = json.dumps(segs, sort_keys=True)
    a = E.transcript_by_scene(segs, [{"t0": r0, "t1": r1}], span=(r0, r1))
    b = E.transcript_by_scene(segs, [{"t0": r0, "t1": r1}], span=(r0, r1))
    assert a == b and json.dumps(segs, sort_keys=True) == snapshot
    assert E.scene_slices(r0, r1, segs) == E.scene_slices(r0, r1, segs)


def test_thousands_of_tiny_scenes_are_joined_so_the_bound_still_holds():
    segs = [seg(i * 3.0, i * 3.0 + 2.5, "x" * 120 + ".") for i in range(3000)]
    scenes = [{"t0": i * 3.0, "t1": i * 3.0 + 3.0} for i in range(3000)]
    t = E.transcript_by_scene(segs, scenes)
    ls = lines_of(t)
    assert len(t) < E.TRANSCRIPT_CHARS + 16 * len(ls) and len(ls) < 3000
    assert ls[0][0] == 0.0 and ls[-1][1] == 9000.0 and all(a[1] == b[0] for a, b in zip(ls, ls[1:]))


def test_merge_identical_still_collapses_the_parts_and_the_slices_sit_beside_it_in_the_prompt():
    words, segs, (r0, r1) = startalk()
    parts = [{"id": f"e{i + 1}", "start_s": r0 + i * 45.0, "end_s": min(r1, r0 + (i + 1) * 45.0), "title": f"Panel talk ({i + 1}/14)", "summary": "Three people talk on a radio set.", "speakers": ["S1"], "topics": ["space"], "importance": 4,
              "split_from": "e1", "part": [i + 1, 14]} for i in range(14)]
    user = passes.selection_user(parts, r1 - r0, "the main points", 120.0, segs, [{"t0": r0, "t1": r1}], span=(r0, r1))
    tl, tr = user.split("Timeline:\n", 1)[1].split("\n\nTranscript by scene (seconds):\n")
    assert len(tl.splitlines()) == 1 and "[e1-e14]" in tl and "cut points" in tl                    # R189 slice 5a: one line for the 14 identical parts
    assert len(lines_of(tr)) == 10                                                                 # and ten time slices of the transcript
    assert "The video part to use runs from second 600 to second 1200" in user                    # range awareness (R227)


# ---------------------------------------------------------------------------- the shipped pipeline end to end, no model
def test_selection_pass_gives_the_model_the_slices_and_the_recorded_reply_still_parses():
    from lv.ledger import Ledger
    words, segs, (r0, r1) = startalk()
    seen = {}

    def fake(system, user, **kw):
        seen["user"] = user
        return json.dumps({"mode": "summary", "segments": [{"start_s": 640, "end_s": 668.65, "importance": 4, "reason": "food"}], "notes": "ok"}), {"model": "m", "tokens_in": 1, "tokens_out": 1, "cost_usd": 0.0, "stop_reason": "end_turn"}
    entries = [{"id": "e1", "start_s": 600.0, "end_s": 1200.0, "title": "Talk", "summary": "People talk.", "speakers": ["S1"], "topics": [], "importance": 3}]
    out = passes.selection_pass(entries, 600.0, Ledger(), prompt="main points", target_s=120.0, llm_call=fake, segments=segs, scenes=[{"t0": r0, "t1": r1}], span=(r0, r1))
    assert out["segments"][0]["end_s"] == 668.65
    assert len(lines_of(seen["user"].split("Transcript by scene (seconds):\n")[1])) == 10


# ============================================================================== part 2: cuts in continuous speech
def test_gaps_from_words_keeps_word_gaps_and_every_sentence_end():
    words = [{"start": 0.0, "end": 0.5, "text": "Hello"}, {"start": 0.6, "end": 1.0, "text": "there."}, {"start": 1.02, "end": 1.4, "text": "Next"}, {"start": 1.55, "end": 2.0, "text": "one,"},
             {"start": 2.25, "end": 2.5, "text": "two"}, {"start": 2.4, "end": 2.6, "text": "overlap!"}, {"start": 2.55, "end": 2.9, "text": "last"}]
    g = stt.gaps_from_words(words)
    # 0.1 s after Hello: none; 0.02 s after "there.": a sentence end with no real gap, kept as a point; 0.15 s after Next: a word gap; 0.25 s after "one,": a pause; the overlap after "overlap!": a point
    assert g == [[1.0, 1.0, 1], [1.4, 1.55, 0], [2.0, 2.25, 0], [2.6, 2.6, 1]]
    assert [p for p in g if p[1] - p[0] >= 0.25 - 1e-9] == stt.pauses_from_words(words)               # the pauses of R213 are the same entries of the same list
    assert stt.gaps_from_words(words, min_gap=0.3) == [[1.0, 1.0, 1], [2.6, 2.6, 1]]


def test_the_stored_list_is_small_and_travels_in_the_same_s3_objects_as_before():
    words, segs, _ = startalk()
    g = stt.gaps_from_words(words)
    assert len(g) < 0.2 * len(words) and len(json.dumps(g)) < 8000                                      # 10 minutes: about 200 entries, 4 KB (2 hours: about 50 KB, S3 only)
    assert len(g) > len(stt.pauses_from_words(words))
    doc = {"results": {"language_code": "en-US", "items": [
        {"type": "pronunciation", "start_time": "0.0", "end_time": "0.4", "alternatives": [{"content": "Good"}]},
        {"type": "pronunciation", "start_time": "0.55", "end_time": "0.9", "alternatives": [{"content": "morning"}]},
        {"type": "punctuation", "alternatives": [{"content": "."}]},
        {"type": "pronunciation", "start_time": "0.92", "end_time": "1.3", "alternatives": [{"content": "Welcome"}]},
        {"type": "pronunciation", "start_time": "1.5", "end_time": "1.9", "alternatives": [{"content": "all"}]}]}}
    parsed = stt.parse_transcribe(doc)
    assert parsed["pauses"] == [[0.4, 0.55, 0], [0.9, 0.9, 1], [1.3, 1.5, 0]]
    c = {"index": 1, "start": 600.0, "end": 1202.0, "own_start": 601.0, "own_end": 1201.0}
    r = stt_chunks.chunk_result(c, {**parsed, "billed_seconds": 602.0, "cost_usd": 0.06})
    assert r["pauses"] == [[600.4, 600.55, 0], [600.9, 600.9, 1], [601.3, 601.5, 0]]
    chunks = [{"index": 0, "start": 0.0, "end": 602.0, "own_start": 0.0, "own_end": 601.0}, {"index": 1, "start": 600.0, "end": 1200.0, "own_start": 601.0, "own_end": 1200.0}]
    r0 = {"segments": [], "pauses": [[100.0, 100.5, 0], [600.9, 600.9, 1], [601.2, 601.4, 0]], "language": "en-US", "billed_seconds": 602.0, "cost_usd": 0.06, "words": 5}
    r1 = {"segments": [], "pauses": [[600.9, 600.9, 1], [601.2, 601.4, 0], [900.0, 900.0, 1]], "language": "en-US", "billed_seconds": 600.0, "cost_usd": 0.06, "words": 5}
    assert stt_chunks.assemble(chunks, [r0, r1])["pauses"] == [[100.0, 100.5, 0], [600.9, 600.9, 1], [601.2, 601.4, 0], [900.0, 900.0, 1]]      # a point and a gap in the overlap are kept once


def test_pausemap_keeps_pauses_gaps_and_points_apart_and_an_old_list_has_no_fallback():
    pm = C.PauseMap([[10.0, 10.5, 0], [20.0, 20.24, 0], [30.0, 30.15, 0], [40.0, 40.12, 1], [50.0, 50.0, 1], [60.0, 60.05, 1], [70.0, 70.05, 0]])
    assert [p[0] for p in pm.p] == [10.0, 20.0]                         # 0.24 reads as the 0.25 pause it was before rounding (times are stored to 10 ms)
    assert [p[0] for p in pm.weak] == [30.0, 40.0] and [p[0] for p in pm.points] == [50.0, 60.0]       # the narrow plain gap at 70 s is not stored as a point
    assert pm.fallback and pm
    old = C.PauseMap([[10.0, 10.5, 0], [20.0, 20.3, 1]])
    assert not old.fallback and [p[0] for p in old.p] == [10.0, 20.0] and old.weak == [] and old.points == []
    assert not C.PauseMap([[1.0, 1.0, 1]]).p and C.PauseMap([[1.0, 1.0, 1]]).fallback


def dense(words_per_gap, seconds=60.0, rng=None):
    """Continuous speech: words of 0.2 to 0.4 s with gaps of 0 to 0.2 s, a sentence end every 8 to 14 words (gap of the sentence end: 0 to 0.2 s too). No gap reaches 0.25 s."""
    rng = rng or random.Random(1)
    t, ws, n = 0.0, [], 0
    nxt = rng.randint(8, 14)
    while t < seconds:
        d = rng.uniform(0.2, 0.4)
        n += 1
        end = n == nxt
        if end:
            nxt = n + rng.randint(8, 14)
        ws.append({"start": round(t, 2), "end": round(t + d, 2), "text": "word." if end else "word"})
        t += d + rng.uniform(0.0, 0.2)
    return ws


def seg_list(a, b):
    return [{"start_s": a, "end_s": b, "importance": 3, "reason": "r"}]


def test_tier_2_moves_a_cut_inside_a_word_to_the_best_word_gap_when_no_pause_is_in_reach():
    # words 0.4 s long, gaps 0.15 s, the widest gap (0.2 s) at 41.0 and a sentence-final one (0.13 s) at 44.0 inside the 4 s window of an end at 42.2
    ws, t = [], 30.0
    for i in range(40):
        gap = 0.15
        text = "w"
        ws.append({"start": round(t, 2), "end": round(t + 0.4, 2), "text": text})
        t += 0.4 + gap
    # rewrite two gaps by hand
    ws = [w for w in ws]
    gaps = stt.gaps_from_words(ws)
    pm = C.PauseMap(gaps, [{"start": 30.0, "end": t}])
    assert pm.weak and not pm.p
    tiers: list = []
    inside = 42.2                                                       # a time inside a word: the played moment 42.35
    assert not any(a <= inside + PAD <= b for a, b, _ in pm.weak)
    out = C._pause_move(inside, False, pm, 0.0, 1e9, 4.0, 0, tiers)
    assert out != inside and tiers == [2]
    played = out + PAD
    assert any(a - 1e-6 <= played <= b + 1e-6 for a, b, _ in pm.weak)                             # the played cut sits in a word gap
    # a sentence-final word gap in reach wins over a nearer, wider plain one
    ws2 = [dict(w) for w in ws]
    k = next(i for i, w in enumerate(ws2) if w["end"] > 44.0)
    ws2[k]["text"] = "end."
    pm2 = C.PauseMap(stt.gaps_from_words(ws2), [{"start": 30.0, "end": t}])
    tiers2: list = []
    out2 = C._pause_move(inside, False, pm2, 0.0, 1e9, 4.0, 0, tiers2)
    assert tiers2 == [2] and abs(out2 + PAD - (ws2[k]["end"] + 0.075)) < 0.02                      # the centre of the sentence-final gap


def test_tier_3_goes_to_the_nearest_sentence_end_when_even_the_word_gaps_are_missing_and_no_end_means_no_move():
    ws = []
    t = 10.0
    for i in range(60):
        ws.append({"start": round(t, 2), "end": round(t + 0.4, 2), "text": "end." if i in (20, 50) else "w"})
        t += 0.4                                                        # words touching: no gap at all
    pm = C.PauseMap(stt.gaps_from_words(ws), [{"start": 10.0, "end": t}])
    assert not pm.p and not pm.weak and len(pm.points) == 2
    tiers: list = []
    e20 = ws[20]["end"]
    out = C._pause_move(e20 + 1.7, False, pm, 0.0, 1e9, 4.0, 0, tiers)
    assert tiers == [3] and abs(out + PAD - e20) < 0.011                                           # the end of the sentence 1.7 s before
    far = C._pause_move(e20 + 6.0, False, pm, 0.0, 1e9, 4.0, 0, [])
    assert far == e20 + 6.0                                                                         # nothing in the window: the model's time stays
    nopunct = [{**w, "text": "w"} for w in ws]
    assert C._pause_move(25.0, False, C.PauseMap(stt.gaps_from_words(nopunct), [{"start": 10.0, "end": t}]), 0.0, 1e9, 4.0, 0, []) == 25.0


def test_a_cut_already_in_a_word_gap_stays_and_a_pause_in_reach_still_wins_over_the_fallback():
    ws = dense(0, 80.0)
    gaps = stt.gaps_from_words(ws)
    pm = C.PauseMap(gaps, [{"start": 0.0, "end": ws[-1]["end"]}])
    g = next(x for x in pm.weak if 30 < x[0] < 60 and x[1] - x[0] > 0.14)
    mid = (g[0] + g[1]) / 2
    assert C._pause_move(mid - PAD, False, pm, 0.0, 1e9, 4.0, 0, []) == mid - PAD                    # the end's played moment is in the gap: no move
    pm_pause = C.PauseMap(gaps + [[mid + 2.0, mid + 2.5, 0]], [{"start": 0.0, "end": ws[-1]["end"]}])
    inside = mid + 0.9
    t3: list = []
    out = C._pause_move(inside, False, pm_pause, 0.0, 1e9, 4.0, 0, t3)
    assert t3 == [] and abs(out + PAD - (mid + 2.25)) < 0.02                                         # tier 1: the 0.5 s pause centre, no fallback


def test_a_transcript_stored_before_r231_behaves_exactly_as_under_r213():
    words, segs, (r0, r1) = startalk()
    old = stt.pauses_from_words(words)
    new = stt.gaps_from_words(words)
    raw = [{"start_s": 640.0, "end_s": 668.0, "importance": 4, "reason": "a"}, {"start_s": 976.0, "end_s": 1008.1, "importance": 4, "reason": "b"}]
    a = C.validate_selection(raw, r1, 60.0, speech=segs, mode="summary", pauses=old, start_s=r0)
    b = C.validate_selection(raw, r1, 60.0, speech=segs, mode="summary", pauses=[p for p in new if p[1] - p[0] >= 0.25 - 1e-9], start_s=r0)
    assert a["segments"] == b["segments"]                                                           # the pauses of the new list alone give the R213 answer
    none = C.validate_selection(raw, r1, 60.0, speech=segs, mode="summary", pauses=[], start_s=r0)
    assert none["segments"] and not any("word gap" in n for n in a["notes"] + none["notes"])                 # no fallback note without the new data


def test_r229_the_cut_that_stayed_in_a_word_now_lands_in_a_word_gap():
    words, segs, (r0, r1) = startalk()
    new = stt.gaps_from_words(words)
    old = stt.pauses_from_words(words)

    def in_word(t):
        return any(w["start"] + 0.05 < t < w["end"] - 0.05 for w in words)
    raw = [{"start_s": 640.0, "end_s": 668.0, "importance": 4, "reason": "a"}, {"start_s": 976.0, "end_s": 1008.1, "importance": 4, "reason": "b"}, {"start_s": 1100.0, "end_s": 1130.0, "importance": 4, "reason": "c"}]
    res = {}
    for name, pa in (("old", old), ("new", new)):
        v = C.validate_selection(raw, r1, 90.0, speech=segs, mode="summary", pauses=pa, start_s=r0)
        cl = C.build_cut_list(v["segments"], r1, start_s=r0)
        res[name] = (v, [t for c in cl for t in (c["src_start"], c["src_end"])])
    assert sum(map(in_word, res["old"][1])) >= 1 and sum(map(in_word, res["new"][1])) == 0
    assert any("word gap" in n for n in res["new"][0]["notes"])
    assert all(r0 <= t <= r1 for t in res["new"][1])


def played(sel, dur, start_s=0.0):
    cl = C.build_cut_list(sel["segments"], dur, start_s=start_s)
    return [c["src_start"] for c in cl] + [c["src_end"] for c in cl]


def test_property_on_continuous_speech_the_fallback_never_breaks_a_rule_and_never_does_worse():
    worse_total = better_total = 0
    for seed in range(60):
        rng = random.Random(1000 + seed)
        ws = dense(0, 700.0, rng)
        gaps, strong = stt.gaps_from_words(ws), stt.pauses_from_words(ws)
        speech = [{"start": ws[0]["start"], "end": ws[-1]["end"]}]
        r0 = rng.choice([0.0, 100.0])
        r1 = r0 + 500.0
        raw, last = [], r0
        for _ in range(rng.randint(3, 6)):
            a = max(last + rng.uniform(12, 40), r0 + rng.uniform(0, 5))
            b = a + rng.uniform(14, 40)
            if b > r1 - 1:
                break
            raw.append({"start_s": round(a, 2), "end_s": round(b, 2), "importance": 3, "reason": "r"})
            last = b
        if not raw:
            continue
        target = sum(s["end_s"] - s["start_s"] for s in raw)
        before = C.validate_selection(raw, r1, target, speech=speech, mode="summary", pauses=strong, start_s=r0)
        after = C.validate_selection(raw, r1, target, speech=speech, mode="summary", pauses=gaps, start_s=r0)
        again = C.validate_selection(after["segments"], r1, target, speech=speech, mode="summary", pauses=gaps, start_s=r0)
        sg = after["segments"]
        assert all(r0 - 1e-9 <= s["start_s"] and s["end_s"] <= r1 + 1e-9 for s in sg)                                           # the trim range
        assert all(q["start_s"] >= p["end_s"] + C.MERGE_GAP_S - 1e-9 for p, q in zip(sg, sg[1:]))                              # neighbours: in order, never touching
        assert all(s["end_s"] - s["start_s"] >= min(10.0, b["end_s"] - b["start_s"]) - 1e-6 for s, b in zip(sg, before["segments"]))   # minimum length
        assert abs(after["total_s"] - target) <= target * C.TARGET_TOLERANCE + 1e-6                                              # the target band
        assert [(s["start_s"], s["end_s"]) for s in again["segments"]] == [(s["start_s"], s["end_s"]) for s in sg]               # idempotent
        nb = sum(1 for t in played(before, r1, r0) if any(w["start"] + 0.05 < t < w["end"] - 0.05 for w in ws))
        na = sum(1 for t in played(after, r1, r0) if any(w["start"] + 0.05 < t < w["end"] - 0.05 for w in ws))
        worse_total += max(0, na - nb)
        better_total += max(0, nb - na)
    assert worse_total == 0 and better_total > 20                                                                                # never worse, clearly better on dense speech


def test_pauses_beyond_the_trim_range_are_never_used_and_the_edges_hold():
    words, segs, (r0, r1) = startalk()
    new = stt.gaps_from_words(words)
    raw = [{"start_s": 600.2, "end_s": 640.0, "importance": 3, "reason": "a"}, {"start_s": 1160.0, "end_s": 1199.9, "importance": 3, "reason": "b"}]
    v = C.validate_selection(raw, r1, 80.0, speech=segs, mode="summary", pauses=new, start_s=r0)
    cl = C.build_cut_list(v["segments"], r1, start_s=r0)
    assert cl[0]["src_start"] >= r0 and cl[-1]["src_end"] <= r1
    assert all(r0 <= s["start_s"] and s["end_s"] <= r1 for s in v["segments"])


@pytest.mark.skipif(not os.path.exists(R213), reason="fixture not recorded")
def test_replay_of_the_recorded_two_hour_cuts_no_cut_is_left_inside_a_word():
    fx = json.load(open(R213))
    words = [{"start": w[0], "end": w[1], "text": w[2]} for w in fx["words"]]
    gaps = stt.gaps_from_words(words)
    kw = dict(cuts=fx["scene_cuts"], speech=fx["segments"], mode=fx["mode"])
    runs = {name: C.validate_selection(fx["raw_segments"], fx["duration_s"], fx["target_s"], pauses=pa, **kw) for name, pa in (("none", []), ("r213", fx["pauses"]), ("r231", gaps))}

    def in_word(t):
        return any(w["start"] + 0.05 < t < w["end"] - 0.05 for w in words)

    def sentence(t, tol=0.05):
        return any(a["text"][-1:] in ".?!" and a["end"] - tol <= t <= b["start"] + tol for a, b in zip(words, words[1:]))
    counts = {k: (sum(map(in_word, played(v, fx["duration_s"]))), sum(map(sentence, played(v, fx["duration_s"])))) for k, v in runs.items()}
    assert counts["none"][0] == 10 and counts["r213"][0] <= 2 and counts["r231"][0] == 0                                           # inside a word: 10 of 28, then 2, now 0
    assert counts["r231"][1] >= counts["r213"][1] >= counts["none"][1] and counts["r231"][1] >= 23                                  # at the end of a sentence: 17, 23, 23
    s = runs["r231"]["segments"]
    assert all(q["start_s"] >= p["end_s"] + C.MERGE_GAP_S - 1e-9 for p, q in zip(s, s[1:]))
    assert abs(runs["r231"]["total_s"] - fx["target_s"]) <= fx["target_s"] * C.TARGET_TOLERANCE


def test_startalk_random_selections_cuts_in_a_word_fall_from_a_tenth_to_a_hundredth():
    words, segs, (r0, r1) = startalk()
    old, new = stt.pauses_from_words(words), stt.gaps_from_words(words)

    def in_word(t):
        return any(w["start"] + 0.05 < t < w["end"] - 0.05 for w in words)

    def sentence(t, tol=0.05):
        return any(a["text"][-1:] in ".?!" and a["end"] - tol <= t <= b["start"] + tol for a, b in zip(words, words[1:]))
    tot = {"none": [0, 0, 0], "r213": [0, 0, 0], "r231": [0, 0, 0]}
    for seed in range(120):
        rng = random.Random(seed)
        starts = sorted(rng.uniform(r0, r1 - 40) for _ in range(rng.randint(4, 7)))
        raw, last = [], r0
        for st in starts:
            a = max(st, last + 15)
            b = a + rng.uniform(12, 30)
            if b > r1 - 1:
                break
            raw.append({"start_s": round(a, 1), "end_s": round(b, 1), "importance": 3, "reason": "r"})
            last = b
        if not raw:
            continue
        for name, pa in (("none", []), ("r213", old), ("r231", new)):
            v = C.validate_selection(raw, r1, sum(x["end_s"] - x["start_s"] for x in raw), speech=segs, mode="summary", pauses=pa, start_s=r0)
            p = played(v, r1, r0)
            tot[name][0] += len(p)
            tot[name][1] += sum(map(in_word, p))
            tot[name][2] += sum(map(sentence, p))
    n = tot["none"][0]
    assert tot["r231"][0] == tot["r213"][0] == n
    assert tot["none"][1] / n > 0.4 and tot["r213"][1] / n < 0.16 and tot["r231"][1] / n < 0.03                                    # in a word: 47 %, 12 %, 1 %
    assert tot["r231"][2] > tot["r213"][2] > tot["none"][2]                                                                         # at the end of a sentence: 24 %, 50 %, 57 %
