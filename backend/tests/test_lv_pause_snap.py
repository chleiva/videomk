"""R213: cut points at pauses (word-level timing from Transcribe). The pause list (lv.stt.pauses_from_words), its trip through the chunk result and the assembled transcript, and lv.cutlist.snap_to_pauses:
property-style checks on random speech (a snapped cut is never inside a word when a pause is in reach, minimum length, order, no overlap, idempotent), the rules on small hand-made cases, and a replay of the recorded
2-hour run (fixture: the words of the 14 cut windows, re-transcribed once; tests/fixtures/lv/r213_crew2_words.json). No model, no AWS."""
import json
import os
import random

import pytest

from lv import cutlist as C, stt, stt_chunks

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "lv", "r213_crew2_words.json")
PAD = C.PAD_S


# ---------------------------------------------------------------------------- helpers
def make_speech(rng, seconds, plain_p=0.25, sentence_p=0.12):
    """Random words: durations 0.15 to 0.6 s; gaps are a tiny gap (no pause), a plain pause (0.25 to 0.9 s) or a sentence-ending pause (0.4 to 3 s)."""
    t, words = rng.uniform(0.0, 2.0), []
    while t < seconds:
        d = rng.uniform(0.15, 0.6)
        r = rng.random()
        text = "word."if r < sentence_p else "word"
        gap = rng.uniform(0.4, 3.0) if r < sentence_p else (rng.uniform(0.25, 0.9) if r < sentence_p + plain_p else rng.uniform(0.0, 0.2))
        words.append({"start": round(t, 2), "end": round(t + d, 2), "text": text})
        t += d + gap
    return words


def segments_of(words, gap=1.0):
    segs, cur = [], None
    for w in words:
        if cur is not None and w["start"] - cur["end"] < gap:
            cur["end"] = w["end"]
        else:
            cur = {"start": w["start"], "end": w["end"]}
            segs.append(cur)
    return segs


def in_word(t, words, tol=C.PAUSE_TOL_S):
    return any(w["start"] + tol < t < w["end"] - tol for w in words)


def played(seg_list):
    return [(s["start_s"] - PAD, s["end_s"] + PAD) for s in seg_list]


def far_apart_segments(rng, n, seconds):
    """n segments of 30 to 60 s, at least 25 s apart: no neighbour or minimum-length bound can block a move of up to 4 s."""
    out, t = [], rng.uniform(20, 60)
    for _ in range(n):
        d = rng.uniform(30, 60)
        out.append({"start_s": round(t, 2), "end_s": round(t + d, 2), "importance": 3, "reason": "r"})
        t += d + rng.uniform(25, 80)
    return out


def pause_targets(pm, is_start):
    return [pm.target(p, is_start) + (PAD if is_start else -PAD) for p in pm.p]


# ---------------------------------------------------------------------------- the pause list
def test_pauses_from_words_keeps_gaps_of_a_quarter_second_and_flags_sentence_ends():
    words = [{"start": 0.0, "end": 0.5, "text": "Hello"}, {"start": 0.6, "end": 1.0, "text": "there."}, {"start": 1.5, "end": 2.0, "text": "Next,"}, {"start": 2.25, "end": 2.5, "text": "one"}, {"start": 2.4, "end": 2.6, "text": "overlap"}]
    assert stt.pauses_from_words(words) == [[1.0, 1.5, 1], [2.0, 2.25, 0]]       # 0.1 s gap: none; 0.5 s after "there.": sentence end; exactly 0.25 s after "Next,": a plain pause; the overlap makes none
    assert stt.pauses_from_words(words, min_gap=0.6) == []
    assert stt.pauses_from_words([{"start": 0, "end": 1, "text": "一。"}, {"start": 2, "end": 3, "text": "二"}]) == [[1.0, 2.0, 1]]      # full-width stop


def test_parse_transcribe_returns_the_pauses_of_the_words_and_the_chunk_result_makes_them_global():
    doc = {"results": {"language_code": "en-US", "items": [
        {"type": "pronunciation", "start_time": "0.0", "end_time": "0.4", "alternatives": [{"content": "Good"}]},
        {"type": "pronunciation", "start_time": "0.5", "end_time": "0.9", "alternatives": [{"content": "morning"}]},
        {"type": "punctuation", "alternatives": [{"content": "."}]},
        {"type": "pronunciation", "start_time": "1.5", "end_time": "1.9", "alternatives": [{"content": "Welcome"}]}]}}
    parsed = stt.parse_transcribe(doc)
    assert parsed["pauses"] == [[0.9, 1.5, 1]] and parsed["words"] == 3
    c = {"index": 1, "start": 600.0, "end": 1202.0, "own_start": 601.0, "own_end": 1201.0}
    r = stt_chunks.chunk_result(c, {**parsed, "billed_seconds": 602.0, "cost_usd": 0.06})
    assert r["pauses"] == [[600.9, 601.5, 1]] and r["segments"][0]["start"] == 600.0
    assert stt_chunks.chunk_result(c, {"segments": [], "billed_seconds": 0, "cost_usd": 0})["pauses"] == []      # a result without words (or stored before R213) has none


def test_assemble_keeps_a_pause_in_the_chunk_that_owns_its_middle_and_a_cache_without_pauses_still_works():
    chunks = [{"index": 0, "start": 0.0, "end": 602.0, "own_start": 0.0, "own_end": 601.0}, {"index": 1, "start": 600.0, "end": 1200.0, "own_start": 601.0, "own_end": 1200.0}]
    seg = lambda a, b, ch: {"start": a, "end": b, "speaker": "S1", "text": "x", "chunk": ch}
    r0 = {"segments": [seg(10, 12, 0)], "pauses": [[100.0, 100.5, 0], [600.2, 600.9, 1], [601.2, 601.7, 0]], "language": "en-US", "billed_seconds": 602.0, "cost_usd": 0.06, "words": 5}
    r1 = {"segments": [seg(700, 702, 1)], "pauses": [[600.2, 600.9, 1], [601.2, 601.7, 0], [800.0, 800.4, 1]], "language": "en-US", "billed_seconds": 600.0, "cost_usd": 0.06, "words": 5}
    out = stt_chunks.assemble(chunks, [r0, r1])
    assert out["pauses"] == [[100.0, 100.5, 0], [600.2, 600.9, 1], [601.2, 601.7, 0], [800.0, 800.4, 1]]      # the pair in the overlap is kept once (the middle 600.55 belongs to chunk 0, 601.45 to chunk 1)
    old = {k: v for k, v in r0.items() if k != "pauses"}
    assert stt_chunks.assemble(chunks[:1], [old])["pauses"] == []


# ---------------------------------------------------------------------------- the rules, hand-made
def one_segment(a, b):
    return [{"start_s": a, "end_s": b, "importance": 3, "reason": "r"}]


def test_a_cut_inside_a_word_moves_to_the_pause_centre_and_the_played_cut_lands_on_it():
    # a word [20.0, 20.8] between two plain pauses (19.4 to 20.0, centre 19.7, and 20.8 to 21.4, centre 21.1); the start is at 20.4 (inside the word)
    words = [{"start": 10.0, "end": 19.4, "text": "a"}, {"start": 20.0, "end": 20.8, "text": "b"}, {"start": 21.4, "end": 60.0, "text": "c"}]
    out = C.snap_to_pauses(one_segment(20.4, 50.0), stt.pauses_from_words(words), 100.0, segments_of(words))
    assert out[0]["start_s"] - PAD == pytest.approx(19.7, abs=0.011)           # the nearer centre (0.55 s away, the other is 0.85 s away); the played moment (start - PAD) is that centre
    assert out[0]["end_s"] == 50.0                                               # the end (inside the long word, no pause within 4 s) keeps the model time


def test_the_nearest_sentence_end_wins_over_a_nearer_plain_pause_inside_the_window_and_loses_outside_it():
    # start played at 30.5, inside the word [30.0, 31.0]: a plain pause (29.5 to 29.9, centre 29.7) is 0.8 s away, a sentence-ending one (27.5 to 28.5, centre 28.0) 2.5 s away; the window is 3 s
    words = [{"start": 20.0, "end": 27.5, "text": "x."}, {"start": 28.5, "end": 29.5, "text": "y"}, {"start": 29.9, "end": 30.0, "text": "z"}, {"start": 30.0, "end": 31.0, "text": "w"}, {"start": 31.5, "end": 80.0, "text": "v"}]
    out = C.snap_to_pauses(one_segment(30.5 + PAD, 70.0), stt.pauses_from_words(words), 200.0, segments_of(words, 100.0))
    assert out[0]["start_s"] - PAD == pytest.approx(28.0, abs=0.01)             # the sentence end, not the plain gap
    far = [{"start": 20.0, "end": 24.0, "text": "x."}, {"start": 25.0, "end": 29.5, "text": "y"}, {"start": 29.9, "end": 80.0, "text": "w"}]
    out = C.snap_to_pauses(one_segment(30.5 + PAD, 70.0), stt.pauses_from_words(far), 200.0, segments_of(far, 100.0))
    assert out[0]["start_s"] - PAD == pytest.approx(29.7, abs=0.01)             # the sentence end (24 to 25) is 6 s away, out of the window: the plain pause wins


def test_a_cut_already_in_a_pause_stays_and_no_pause_in_reach_keeps_the_model_time():
    words = [{"start": 10.0, "end": 19.0, "text": "a."}, {"start": 22.0, "end": 60.0, "text": "b"}]
    pauses = stt.pauses_from_words(words)
    seg = one_segment(21.0 + PAD, 50.0)                      # played at 21.0: inside the 3 s pause
    assert C.snap_to_pauses(seg, pauses, 100.0, segments_of(words))[0]["start_s"] == seg[0]["start_s"]
    deep = one_segment(40.0, 50.0)                           # inside the long word, the nearest pause is 18 s away
    assert C.snap_to_pauses(deep, pauses, 100.0, segments_of(words)) == deep
    assert C.snap_to_pauses(deep, [], 100.0, segments_of(words)) == deep         # no pauses at all (a transcript stored before R213): untouched


def test_a_wide_pause_puts_the_start_before_the_speech_and_the_end_after_the_speech_not_in_the_middle_of_the_silence():
    words = [{"start": 0.0, "end": 20.0, "text": "a."}, {"start": 30.0, "end": 31.0, "text": "b"}, {"start": 31.3, "end": 70.0, "text": "c"}]
    pauses = stt.pauses_from_words(words)
    sp = segments_of(words)
    start = C.snap_to_pauses(one_segment(30.5 + PAD, 65.0), pauses, 100.0, sp)           # a start inside "b": the 10 s pause before it, the cut goes 0.5 s before the speech comes back
    assert start[0]["start_s"] - PAD == pytest.approx(29.5, abs=0.01)
    end = C.snap_to_pauses(one_segment(0.5, 19.0 - PAD), pauses, 100.0, sp)              # an end inside "a" (played at 19.0): the 10 s pause follows, the cut goes 0.5 s after the speech stopped
    assert end[0]["end_s"] + PAD == pytest.approx(20.5, abs=0.01)


def test_the_minimum_length_the_neighbours_and_the_source_are_respected():
    # a 10.1 s segment [17.0, 27.1]: the pause centre 19.2 is 2.35 s away, but moving the start there would leave 7.9 s (the floor is 10 s): the start stays
    words = [{"start": 0.0, "end": 19.0, "text": "a"}, {"start": 19.4, "end": 100.0, "text": "b"}]
    pauses, sp = stt.pauses_from_words(words), segments_of(words)
    seg = one_segment(17.0, 27.1)
    assert C.snap_to_pauses(seg, pauses, 100.0, sp) == seg
    # a start at 6.0 inside a word with the previous segment ending at 5.2: the pause centre (5.2 - 0.15 + 0.15) would put it 0.0 s from the neighbour (0.3 s are needed): kept
    w2 = [{"start": 0.0, "end": 5.0, "text": "a"}, {"start": 5.4, "end": 100.0, "text": "b"}]
    two = [{"start_s": 0.5, "end_s": 5.2, "importance": 3, "reason": "a"}, {"start_s": 6.0, "end_s": 40.0, "importance": 3, "reason": "b"}]
    out = C.snap_to_pauses(two, stt.pauses_from_words(w2), 100.0, segments_of(w2))
    assert out[1]["start_s"] == 6.0 and out[1]["start_s"] >= out[0]["end_s"] + C.MERGE_GAP_S
    # an end near the end of the file: a pause target past the duration is refused
    w3 = [{"start": 0.0, "end": 99.0, "text": "a"}, {"start": 99.6, "end": 99.9, "text": "b"}]
    last = C.snap_to_pauses(one_segment(50.0, 98.95), stt.pauses_from_words(w3), 99.95, segments_of(w3))
    assert last[0]["end_s"] <= 99.95


# ---------------------------------------------------------------------------- properties on random speech
@pytest.mark.parametrize("seed", range(40))
def test_property_snapped_cuts_are_never_inside_a_word_when_a_pause_is_in_reach_and_the_rest_holds(seed):
    rng = random.Random(seed)
    seconds = 900.0
    words = make_speech(rng, seconds)
    pauses = stt.pauses_from_words(words)
    pm = C.PauseMap(pauses, segments_of(words))
    segs = far_apart_segments(rng, rng.randint(2, 6), seconds)
    segs = [s for s in segs if s["end_s"] < seconds - 10]
    if not segs:
        return
    # model times land anywhere: shift every start and end by up to 1 s so some fall inside words
    segs = [{**s, "start_s": round(s["start_s"] + rng.uniform(-1, 1), 2), "end_s": round(s["end_s"] + rng.uniform(-1, 1), 2)} for s in segs]
    out = C.snap_to_pauses(segs, pauses, seconds, segments_of(words))
    assert len(out) == len(segs)
    for a, b, o in zip(segs, [dict(x) for x in segs], out):
        floor = min(a["end_s"] - a["start_s"], C.PAUSE_MIN_SEGMENT_S)
        assert o["end_s"] - o["start_s"] >= floor - 1e-6                                   # minimum length
        assert abs(o["start_s"] - a["start_s"]) <= C.PAUSE_START_WINDOW_S + 1e-6 and abs(o["end_s"] - a["end_s"]) <= C.PAUSE_END_WINDOW_S + 1e-6
        assert 0.0 <= o["start_s"] < o["end_s"] <= seconds                                  # inside the source, ordered
    for prev, nxt in zip(out, out[1:]):
        assert nxt["start_s"] >= prev["end_s"] + C.MERGE_GAP_S - 1e-6                      # no overlap, in order
    for (a0, b0), o in zip([(x["start_s"], x["end_s"]) for x in segs], out):
        for t_old, t_new, is_start in ((a0, o["start_s"], True), (b0, o["end_s"], False)):
            e_new = t_new + (-PAD if is_start else PAD)
            win = C.PAUSE_START_WINDOW_S if is_start else C.PAUSE_END_WINDOW_S
            if in_word(e_new, words):
                # still inside a word: then no pause target was within the window (the bounds cannot bind: the segments are far apart and long)
                reach = [pm.target(p, is_start) - (-PAD if is_start else PAD) for p in pm.p]
                assert not [x for x in reach if abs(x - t_old) <= win - 1e-6], (seed, t_old, is_start)
    again = C.snap_to_pauses(out, pauses, seconds, segments_of(words))
    assert again == out                                                                      # idempotent


@pytest.mark.parametrize("seed", range(20))
def test_property_a_cut_that_moved_ends_up_in_a_pause_and_a_cut_that_was_clean_never_moves(seed):
    rng = random.Random(1000 + seed)
    words = make_speech(rng, 900.0)
    pauses = stt.pauses_from_words(words)
    pm = C.PauseMap(pauses, segments_of(words))
    segs = far_apart_segments(rng, 5, 900.0)
    segs = [s for s in segs if s["end_s"] < 890]
    out = C.snap_to_pauses(segs, pauses, 900.0, segments_of(words))
    for s, o in zip(segs, out):
        for k, shift in (("start_s", -PAD), ("end_s", PAD)):
            if not pm.in_speech(s[k] + shift):
                assert o[k] == s[k]                                                        # a clean cut (in a pause, or in silence) never moves
            elif o[k] != s[k]:
                assert pm.containing(o[k] + shift) is not None                             # a cut that moved: its played moment is now in a pause


def test_the_target_band_is_kept_by_moving_inward_only_or_the_unsnapped_list_comes_back():
    # segment [50.5, 80.0] with its start and end inside words. The nearest pauses lie OUTSIDE (start 49.2, end 82.2: the segment would grow), farther ones INSIDE (start 52.2, end 77.9)
    words, t = [], 40.0
    for lo, hi in ((49.0, 49.4), (52.0, 52.4), (77.7, 78.1), (82.0, 82.4)):
        words.append({"start": t, "end": lo, "text": "w"})
        t = hi
    words.append({"start": t, "end": 120.0, "text": "w"})
    pauses, sp = stt.pauses_from_words(words), segments_of(words, 100.0)
    seg = one_segment(50.5, 80.0)
    free = C.snap_to_pauses(seg, pauses, 200.0, sp)
    assert free[0]["start_s"] < 50.5 and free[0]["end_s"] > 80.0                       # without a target the segment grows to the nearer pauses
    target = 29.5 / 1.15                                                               # the band's top is exactly the model's length: growing is refused
    notes = []
    kept = C.snap_to_pauses(seg, pauses, 200.0, sp, target_s=target, notes=notes)
    assert kept[0]["start_s"] > 50.5 and kept[0]["end_s"] < 80.0 and any("inward" in n for n in notes)
    assert target * 0.85 <= kept[0]["end_s"] - kept[0]["start_s"] <= target * 1.15
    # no inward pause either: the unsnapped list comes back
    only_out = [p for p in pauses if p[0] in (49.0, 82.0)]
    notes = []
    back = C.snap_to_pauses(seg, only_out, 200.0, sp, target_s=target, notes=notes)
    assert back == seg


def test_validate_selection_uses_the_pauses_and_says_so_in_its_notes():
    words = [{"start": 0.0, "end": 48.0, "text": "a"}, {"start": 48.0, "end": 49.0, "text": "b."}, {"start": 50.6, "end": 200.0, "text": "c"}]
    pauses, sp = stt.pauses_from_words(words), segments_of(words)
    segs = [{"start_s": 20.0, "end_s": 46.0, "importance": 3, "reason": "r"}]
    out = C.validate_selection(segs, 200.0, speech=sp, pauses=pauses)
    assert out["segments"][0]["end_s"] == pytest.approx(49.5 - PAD, abs=0.02) and out["segments"][0]["start_s"] == 20.0      # the end goes 0.5 s into the 1.6 s pause after "b."
    assert any("moved 1 cut points" in n for n in out["notes"])
    old = C.validate_selection(segs, 200.0, speech=sp)
    assert old["segments"][0]["end_s"] == 46.0 and not any("pause" in n for n in old["notes"])
    assert C.validate_selection(segs, 200.0, speech=sp, pauses=[])["segments"] == old["segments"]


# ---------------------------------------------------------------------------- the recorded 2-hour run
@pytest.mark.skipif(not os.path.exists(FIX), reason="fixture not recorded")
def test_replay_of_the_recorded_two_hour_cuts_has_no_cut_inside_a_word_that_had_a_pause_in_reach():
    fx = json.load(open(FIX))
    words = [{"start": w[0], "end": w[1], "text": w[2]} for w in fx["words"]]
    kw = dict(cuts=fx["scene_cuts"], speech=fx["segments"], mode=fx["mode"])
    before = C.validate_selection(fx["raw_segments"], fx["duration_s"], fx["target_s"], **kw)
    after = C.validate_selection(fx["raw_segments"], fx["duration_s"], fx["target_s"], pauses=fx["pauses"], **kw)
    assert [(s["start_s"], s["end_s"]) for s in before["segments"]] == [tuple(x) for x in fx["recorded_selection"]]       # the old path still reproduces the recorded run

    def inside(sel):
        pts = [(c["src_start"]) for c in C.build_cut_list(sel["segments"], fx["duration_s"])] + [c["src_end"] for c in C.build_cut_list(sel["segments"], fx["duration_s"])]
        return sum(1 for t in pts if in_word(t, words, 0.05)), len(pts)
    nb, n = inside(before)
    na, n2 = inside(after)
    assert n == n2 == 28 and nb == 10 and na <= 2                                                                  # inside a word (word timing, 50 ms slack): 10 of 28 before, 2 after (dense speech: no 0.25 s pause within the window)
    for p, q in zip(after["segments"], after["segments"][1:]):
        assert q["start_s"] >= p["end_s"] + C.MERGE_GAP_S - 1e-9
    assert all(s["end_s"] - s["start_s"] >= min(10.0, b["end_s"] - b["start_s"]) - 1e-6 for s, b in zip(after["segments"], before["segments"]))
    assert abs(after["total_s"] - fx["target_s"]) <= fx["target_s"] * C.TARGET_TOLERANCE
