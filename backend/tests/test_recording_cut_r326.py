"""R326(a), recording-led videos, slice 4: CUT the person's recording (engine/recording_cut.py, engine/recording_plan.build_many, common/edit_intent; docs/RECORDING_LED_SLICE4_CUT.md).

Deterministic and pure: no AWS, no model, no ffmpeg here (the render proof is test_recording_cut_render_r326.py). Every word list is invented and neutral (tests/recording_cut_fixtures.py).
"""
import json

import pytest

from common import edit_intent as EI
from common import i18n, wallet
from engine import recording_cut as rc
from engine import recording_plan as rp
from engine import recording_render as rr
from tests.recording_cut_fixtures import DURATION, bread_words, talk


FRAME = 1.0 / 30.0


def _inside_a_word(t, words, slack=FRAME):
    """Is `t` inside a word, by more than one frame (the grid the cut is put on)?"""
    return any(float(w[0]) + slack < t < float(w[1]) - slack for w in words)


def _rec(words, duration, lang="en", item="x", key="k", size=(1920, 1080)):
    return {"screened": True, "words": words, "source": {"s3": {"bucket": "b", "key": f"v/user-1/{key}/original.mp4"}, "duration": duration, "w": size[0], "h": size[1], "rotation": 0, "has_audio": True,
                                                         "language": lang, "item": item}}


# ============================================================================= 1. remove pauses, fillers
def test_dead_air_is_cut_inside_the_silence_between_two_words_and_a_pause_stays_a_pause():
    words, dur = talk([2.0, 1.5, 0.4, 3.0])                                                     # four sentences; pauses of 2.0, 1.5, 0.4 and 3.0 s
    r = rc.clean_keeps(words, dur)
    assert r["cuts"] >= 4 and r["removed_s"] > 5.0
    for g0, g1 in _gaps(r["keep"], dur):                                                         # every removed span
        assert not _inside_a_word(g0, words) and not _inside_a_word(g1, words)
        assert not any(float(w[0]) < g1 and float(w[1]) > g0 for w in words), "a cut touched a word"
    # a pause of 2.0 s keeps 0.2 s on each side: 0.4 s (+ the slack the word's end leaves); the 0.4 s pause was short enough to stay as it was: all four pauses now last about the same
    spine = rc.spine_of([("R1", r["keep"], dur)])
    out_words = rp.words_in_output(rp.clean_words(words, dur), spine)
    gaps = [round(b["t0"] - a["t1"], 2) for a, b in zip(out_words, out_words[1:]) if b["t0"] - a["t1"] > 0.3]
    assert all(0.35 <= g <= 0.5 for g in gaps) and len(gaps) == 4
    assert r["removed_s"] == pytest.approx(dur - rc.total(r["keep"]), abs=1e-3)


def _gaps(keep, dur):
    out, at = [], 0.0
    for a, b in keep:
        if a > at + 1e-9:
            out.append((at, a))
        at = b
    if dur > at + 1e-9:
        out.append((at, dur))
    return out


def test_leading_and_trailing_silence_are_cut_to_a_short_margin():
    words, dur = talk([], lead=4.0, tail=5.0, text="one two three four five six seven eight nine ten")
    r = rc.clean_keeps(words, dur)
    (a, b), = r["keep"]
    assert words[0][0] - a == pytest.approx(rc.LEAD_KEEP_S, abs=0.1) and b - words[-1][1] == pytest.approx(rc.TAIL_KEEP_S, abs=0.1) and r["cuts"] == 2


def test_nothing_is_cut_without_words_or_without_dead_air_or_when_it_would_leave_less_than_a_video():
    assert rc.clean_keeps([], 60.0)["cuts"] == 0 and rc.clean_keeps([], 60.0)["keep"] == [(0.0, 60.0)]
    words, dur = talk([0.5, 0.5], lead=0.3, tail=0.5)
    assert rc.clean_keeps(words, dur)["cuts"] == 0
    words, dur = talk([2.0], lead=0.2, tail=0.2, per_word=0.1)                                  # 1.2 s of speech: the result would be under 3 s
    assert rc.clean_keeps(words, dur)["keep"] == [(0.0, dur)]


def test_cut_points_are_on_the_30_fps_grid_and_pieces_are_whole_frames_and_continuous():
    words, dur = talk([2.1, 1.7, 2.3], lead=1.37, tail=2.2)
    r = rc.clean_keeps(words, dur)
    for g0, g1 in _gaps(r["keep"], dur):
        assert abs(g0 * 30 - round(g0 * 30)) < 0.05 or g0 == 0.0   # (the keep list is rounded to a millisecond)
    spine = rc.spine_of([("R1", r["keep"], dur)])
    at = 0.0
    for e in spine:
        assert abs(e["out_start"] - at) < 1e-6 and abs((e["out_end"] - e["out_start"]) * 30 - round((e["out_end"] - e["out_start"]) * 30)) < 1e-4
        assert abs(e["src_start"] * 30 - round(e["src_start"] * 30)) < 1e-4 and e["src_end"] <= dur + 1e-6
        at = e["out_end"]
    assert rp.validate({**_plan_of(words, dur, {"mode": "clean"})}) == []


def _plan_of(words, dur, trim, **kw):
    return rp.build_many([_rec(words, dur)], captions="source", trim=trim, **kw)[0]


def test_a_kept_piece_is_never_shorter_than_a_second_and_the_cuts_are_capped():
    words, dur = talk([1.3] * 10, per_word=0.12, text="one two three")                          # 0.36 s sentences with 1.3 s pauses: the pauses beside such a sliver stay
    r = rc.clean_keeps(words, dur)
    assert all(b - a >= rc.MIN_KEEP_S - 1e-6 for a, b in r["keep"])
    words, dur = talk([1.2] * 200, per_word=0.4, text="one two three four five")
    assert rc.clean_keeps(words, dur)["cuts"] <= rc.MAX_CUTS


def test_fillers_come_out_only_when_asked_only_whole_tokens_and_only_from_the_word_list():
    words, dur = talk([0.8, 0.8, 0.8], filler_at=[1, 2], text="one two three four")
    off = rc.clean_keeps(words, dur, lang="en")
    on = rc.clean_keeps(words, dur, lang="en", fillers=True)
    assert on["fillers"] == 2 and off["fillers"] == 0 and on["removed_s"] > off["removed_s"] + 0.5
    spine = rc.spine_of([("R1", on["keep"], dur)])
    kept_words = [w["text"] for w in rp.words_in_output(rp.clean_words(words, dur), spine)]
    assert "um" not in kept_words and kept_words.count("one") == 4
    assert not any(float(w[0]) < b and float(w[1]) > a for w in words if w[2] != "um" for a, b in _gaps(on["keep"], dur)), "a filler cut took a real word"
    words2, dur2 = talk([0.8, 0.8], text="um is not here but umbrella is")                      # real words are never fillers
    assert not any(rc.is_filler(w, "en") for w in words2 if w[2] in ("umbrella", "is", "here"))
    assert not rc.is_filler([0, 0.3, "este", "s"], "es") and rc.is_filler([0, 0.3, "Eh,", "s"], "es") and not rc.is_filler([0, 3.0, "eh", "s"], "es")   # a long "eh" is a mis-heard word
    assert not rc.is_filler([0, 0.3, "um", "s"], "fr")                                          # no list for the language: nothing is a filler


def test_the_sound_confirms_the_silence_and_moves_the_cut_to_the_quietest_frame():
    import numpy as np
    words, dur = talk([2.0, 2.0])
    sr = 8000
    t = np.arange(int(dur * sr)) / sr
    x = 0.3 * np.sin(2 * np.pi * 200 * t)
    for g0, g1 in _gaps(rc.clean_keeps(words, dur)["keep"], dur)[:2]:                            # silence where the words say silence (the two pauses; the tail stays loud)
        x[int(g0 * sr):int(g1 * sr)] = 0.0
    a = rc.clean_keeps(words, dur, db=rc.energy_db(x, sr))
    assert a["cuts"] == 2                                                                        # the two pauses are cut, the loud tail is left alone
    for g0, g1 in _gaps(a["keep"], dur):
        assert not any(float(w[0]) < g1 and float(w[1]) > g0 for w in words)
    # a sound where the words say silence (laughter, music, a word the transcript missed) is left alone
    y = 0.3 * np.sin(2 * np.pi * 200 * t)
    b = rc.clean_keeps(words, dur, db=rc.energy_db(y, sr))
    assert b["cuts"] == 0 and b["keep"] == [(0.0, dur)]
    # the cut moves to the quietest instant beside it
    z = 0.3 * np.sin(2 * np.pi * 200 * t)
    z[int(10.0 * sr):int(10.2 * sr)] = 0.0
    assert abs(rc.snap_quiet(10.05, 9.9, 10.4, rc.energy_db(z, sr), radius=0.2) - 10.1) <= 0.1
    assert rc.snap_quiet(5.0, 4.0, 6.0, []) == 5.0                                              # no sound: the words alone decide


# ============================================================================= 2. highlights
def test_highlights_fit_the_target_keep_the_order_and_start_and_end_beside_words():
    words = bread_words()
    h = rc.highlight_keeps(words, DURATION, 30.0)
    assert rc.total(h["keep"]) <= 30.0 + 1e-2 and h["reached"] >= 0.8 and len(h["keep"]) >= 2
    assert [a for a, _ in h["keep"]] == sorted(a for a, _ in h["keep"])                         # the order they were said
    for a, b in h["keep"]:
        assert not _inside_a_word(a, words) and not _inside_a_word(b, words)
    assert rc.highlight_keeps(words, DURATION, 30.0) == h                                       # deterministic: the same input, the same cut
    assert rc.highlight_keeps(words, DURATION, 12.0)["keep"] != h["keep"] and rc.total(rc.highlight_keeps(words, DURATION, 12.0)["keep"]) <= 12.01


def test_the_scorer_prefers_dense_complete_sentences_and_the_louder_part():
    dense, _ = talk([], per_word=0.25, text="we mix the flour and the water and the salt now.")
    sparse = [[w[0] * 3, w[1] * 3 - 0.3, w[2].rstrip("."), w[3]] for w in dense]                # the same words spoken slowly, no sentence mark
    both = dense + [[w[0] + 40.0, w[1] + 40.0, w[2], w[3]] for w in sparse]
    rows = rc.score_units(rc.units(both))
    assert len(rows) == 2 and rows[0]["score"] > rows[1]["score"]
    import numpy as np
    sr = 8000
    x = np.zeros(int(70 * sr))
    t = np.arange(len(x)) / sr
    x[:] = 0.02 * np.sin(2 * np.pi * 200 * t)
    x[:int(30 * sr)] = 0.4 * np.sin(2 * np.pi * 200 * t[:int(30 * sr)])                          # the first unit is loud, the other quiet
    flat = [[0.5 + i * 0.3, 0.5 + i * 0.3 + 0.27, f"w{i}" + ("." if i == 11 else ""), "s"] for i in range(12)]
    flat += [[40.5 + i * 0.3, 40.5 + i * 0.3 + 0.27, f"v{i}" + ("." if i == 11 else ""), "s"] for i in range(12)]
    rows = rc.score_units(rc.units(flat), db=rc.energy_db(x, sr))
    assert rows[0]["parts"]["energy"] > rows[1]["parts"]["energy"] and rows[0]["score"] > rows[1]["score"]
    assert sum(rc.WEIGHTS.values()) == pytest.approx(1.0)


def test_highlights_do_nothing_without_words_for_a_short_recording_or_a_target_that_is_all_of_it():
    words = bread_words()
    for h in (rc.highlight_keeps([], 90.0, 20.0), rc.highlight_keeps(words[:8], 20.0, 8.0), rc.highlight_keeps(words, DURATION, 63.5)):
        assert h["cuts"] == 0 and len(h["keep"]) == 1 and h["keep"][0][0] == 0.0
    d = rc.highlight_keeps(words, DURATION)                                                      # no target: 40 % of the recording, 20 to 60 s
    assert d["target_s"] == pytest.approx(25.6, abs=0.1) and rc.total(d["keep"]) <= d["target_s"] + 1e-2


def test_the_constants_the_quote_uses_are_the_ones_the_cutter_uses():
    assert (EI.HIGHLIGHT_MIN_SOURCE_S, EI.HIGHLIGHT_SHARE, EI.HIGHLIGHT_MIN_S, EI.HIGHLIGHT_MAX_S) == (rc.MIN_HIGHLIGHT_SOURCE_S, rc.DEFAULT_SHARE, rc.DEFAULT_MIN_S, rc.DEFAULT_MAX_S)
    for total in (30.0, 64.12, 100.0, 300.0, 720.0):
        assert EI.highlight_length(total, None, [total]) == pytest.approx(rc.default_target(total), abs=0.05)


# ============================================================================= 3. the plan: spine, captions re-timed, several recordings
def test_a_clean_plan_is_valid_and_every_caption_word_is_where_the_word_is_in_the_output():
    words, dur = talk([2.0, 1.6, 2.4], text="the quick brown fox jumps over a lazy dog")
    plan, info = rp.build_many([_rec(words, dur)], captions="source", trim={"mode": "clean"})
    assert rp.validate(plan) == [] and plan["duration"] < dur - 4.0 and info["cut"]["cuts"] >= 3 and plan["cut"]["mode"] == "clean" and "note_key" not in plan
    spine = plan["spine"]
    expect = {(w["text"], w["t0"]): w for w in rp.words_in_output(rp.clean_words(words, dur), spine)}
    got = [(w[0], w[1], w[2]) for c in plan["layers"]["captions"]["cues"] for w in c["words"]]
    assert len(got) == len(words) and all((t, a) in expect and abs(expect[(t, a)]["t1"] - b) < 1e-3 for t, a, b in got)
    for c in plan["layers"]["captions"]["cues"]:                                                 # a cue is inside one piece: never across a cut
        assert sum(1 for e in spine if e["out_start"] - 1e-3 <= c["t0"] and c["t1"] <= e["out_end"] + 1e-3) == 1
    # the render's own timeline follows the cuts: the page words sit at the same output seconds
    tl = rr.build_timeline({**plan, "frame": {"aspect": "16:9", "resolution": "1080p"}, "theme": "midnight"}, video_id="v", width=1920, height=1080, frame={"aspect": "16:9", "resolution": "1080p"})
    pages = tl["recording"]["captions"]["pages"]
    page_words = [(w[0], w[1]) for p in pages for w in p["words"]]
    assert len(page_words) == len(words) and all(abs(a - expect[(t, [k for k in expect if k[0] == t and abs(k[1] - a) < 0.05][0][1])]["t0"]) < 0.05 for t, a in page_words)
    assert tl["duration"] == pytest.approx(plan["duration"], abs=len(spine) / 30)


def test_without_a_cut_the_plan_is_slice_ones_plan_and_a_cut_that_finds_nothing_says_so():
    words, dur = talk([0.4, 0.4], lead=0.3, tail=0.5)
    whole, _ = rp.build_many([_rec(words, dur)], captions="source")
    assert whole["spine"] == [{"src": "R1", "src_start": 0.0, "src_end": dur, "out_start": 0.0, "out_end": dur, "reason": "whole"}] and "cut" not in whole
    same, _ = rp.build(_rec(words, dur), captions="source")
    assert same == whole
    plan, info = rp.build_many([_rec(words, dur)], captions="source", trim={"mode": "clean"})
    assert plan["note_key"] == "nothing_cut" and plan["duration"] == pytest.approx(dur, abs=0.04) and info["cut"]["cuts"] == 0
    plan, _ = rp.build_many([_rec([], 60.0)], captions="source", trim={"mode": "clean"})
    assert plan["note_key"] == "no_speech" and plan["spine"][0]["src_end"] == pytest.approx(60.0, abs=0.04)


def test_highlights_plan_is_never_longer_than_the_length_the_quote_counted_on_and_credits_follow():
    words = bread_words()
    for target in (None, 12.0, 20.0, 30.0, 45.0):
        plan, info = rp.build_many([_rec(words, DURATION, lang="es")], captions="source", trim={"mode": "highlights", **({"target_s": target} if target else {})})
        bound = EI.highlight_length(DURATION, target, [DURATION])
        assert rp.validate(plan) == [] and plan["duration"] <= bound + 1e-6, (target, plan["duration"], bound)
        assert wallet.credits_for_minutes(plan["duration"] / 60.0) <= wallet.credits_for_minutes(bound / 60.0) <= wallet.credits_for_minutes(DURATION / 60.0)
    plan, _ = rp.build_many([_rec([], 100.0)], captions=None, trim={"mode": "highlights", "target_s": 30.0})      # no speech to score: the video opens with the length asked
    assert plan["duration"] == pytest.approx(30.0, abs=0.04)


def test_several_recordings_are_joined_in_the_order_attached_each_with_its_own_captions():
    w1, d1 = talk([2.5], text="first clip about a small garden gate")
    w2, d2 = talk([2.5, 2.5], text="second clip about a blue kettle")
    w3, d3 = talk([], text="third and last clip")
    recs = [_rec(w1, d1, key="a1"), _rec(w2, d2, key="b2"), _rec(w3, d3, key="c3")]
    whole, info = rp.build_many(recs, captions="source")
    assert [s["id"] for s in whole["sources"]] == ["R1", "R2", "R3"] and [e["src"] for e in whole["spine"]] == ["R1", "R2", "R3"]
    assert whole["duration"] == pytest.approx(d1 + d2 + d3, abs=1e-2) and rp.validate(whole) == [] and info["sources"] == 3
    at = 0.0
    for e, d in zip(whole["spine"], (d1, d2, d3)):
        assert e["out_start"] == pytest.approx(at, abs=1e-6) and e["src_end"] == pytest.approx(d, abs=1e-2)
        at = e["out_end"]
    texts = " ".join(c["text"] for c in whole["layers"]["captions"]["cues"])
    assert texts.index("first") < texts.index("second") < texts.index("third")
    cut, info = rp.build_many(recs, captions="source", trim={"mode": "clean"})
    assert rp.validate(cut) == [] and cut["duration"] < whole["duration"] - 4.0 and {e["src"] for e in cut["spine"]} == {"R1", "R2", "R3"}
    assert [e["src"] for e in cut["spine"]] == sorted(e["src"] for e in cut["spine"])               # the order attached, never interleaved
    for c in cut["layers"]["captions"]["cues"]:
        inside = [e for e in cut["spine"] if e["out_start"] - 1e-3 <= c["t0"] and c["t1"] <= e["out_end"] + 1e-3]
        assert len(inside) == 1
        src = next(s for s in cut["sources"] if s["id"] == inside[0]["src"])
        assert src["id"] in ("R1", "R2", "R3")
    # the render makes one scene per piece of every source
    tl = rr.build_timeline({**cut, "frame": {"aspect": "16:9", "resolution": "1080p"}}, video_id="v", width=1920, height=1080, frame={"aspect": "16:9", "resolution": "1080p"})
    assert {sc["props"]["src"] for sc in tl["scenes"]} == {"R1", "R2", "R3"} and tl["duration"] == pytest.approx(cut["duration"], abs=len(cut["spine"]) / 30)
    hi, _ = rp.build_many([_rec(bread_words(), DURATION, lang="es", key="p"), _rec(bread_words(), DURATION, lang="es", key="q")], captions="source", trim={"mode": "highlights", "target_s": 40.0})
    assert hi["duration"] <= EI.highlight_length(2 * DURATION, 40.0, [DURATION, DURATION]) + 1e-6 and {e["src"] for e in hi["spine"]} == {"R1", "R2"}
    mixed, info = rp.build_many([_rec(w1, d1, lang="en", key="a"), _rec(w1, d1, lang="es", key="b")], captions="fr", ask=lambda *a: "{}")
    assert info["translation_error"] == "mixed_languages" and mixed["note_key"] == "not_translated" and mixed["layers"]["captions"]["from"] == "speech"


def test_the_portrait_or_landscape_of_the_first_recording_picks_the_frame_unless_asked():
    land = _rec(*talk([]), size=(1920, 1080))
    port = _rec(*talk([]), size=(1080, 1920), key="p")
    assert rp.build_many([land, port])[0]["aspect"] == "16:9" and rp.build_many([port, land])[0]["aspect"] == "9:16"
    plan, _ = rp.build_many([land], aspect="9:16", framing="fill")
    assert plan["aspect"] == "9:16" and plan["framing"] == "fill" and rp.validate(plan) == []
    assert "framing" not in rp.build_many([land], aspect="9:16", framing="bogus")[0] and rp.validate({**plan, "framing": "bogus"}) == ["framing"]


# ============================================================================= 4. the typed intent, the route and the price
def test_the_typed_cleaner_keeps_only_known_trim_and_crop_values():
    got = EI.clean({"spine": "recording", "trim": {"mode": "highlights", "target_s": 45, "fillers": True, "x": "y"}, "crop": "fill"})
    assert got["trim"] == {"mode": "highlights", "target_s": 45.0, "fillers": True} and got["crop"] == "fill"
    assert EI.clean({"spine": "recording", "crop": "stretch", "trim": {"mode": "clean", "fillers": "yes"}}) == {"spine": "recording", "voice": None, "captions": None, "dub": None, "illustrate": None, "trim": {"mode": "clean"}, "music": None}
    assert EI.clean(EI.clean(got)) == EI.clean(got)                                              # idempotent
    assert "crop" not in EI.clean({"spine": "recording"})


V = lambda i, d: {"id": f"{i:02x}" * 8, "duration": d, "has_audio": True, "raw": True}   # noqa: E731


def test_the_route_of_a_cut_request_knows_the_length_and_a_cut_is_never_priced_above_the_source():
    cut = {"spine": "recording", "voice": "own", "trim": {"mode": "clean"}}
    r = EI.resolve(cut, {}, {"videos": [V(1, 185.0)]})
    assert r["route"] == "recording" and r["length_s"] == 185.0 and r["trim"] == {"mode": "clean"} and r["note"] is None and "source_ids" not in r
    h = EI.resolve({**cut, "trim": {"mode": "highlights", "target_s": 45}}, {}, {"videos": [V(1, 185.0)]})
    assert h["length_s"] == 45.0 and h["note"] is None
    assert EI.resolve({**cut, "trim": {"mode": "highlights"}}, {}, {"videos": [V(1, 185.0)]})["length_s"] == 60.0                       # 40 % of 185 s, capped at 60 s
    assert EI.resolve({**cut, "trim": {"mode": "highlights", "target_s": 999}}, {}, {"videos": [V(1, 185.0)]})["length_s"] == 185.0     # never more than the source
    f = EI.resolve({**cut, "trim": {"mode": "highlights"}}, {"length_s": 30.0}, {"videos": [V(1, 185.0)]})                              # the form's fixed length is the target
    assert f["route"] == "recording" and f["length_s"] == 30.0
    for trim in (None, {"mode": "clean"}):                                                                                                 # a fixed length shorter than the source, with no highlights: today's story video
        g = EI.resolve({"spine": "recording", **({"trim": trim} if trim else {})}, {"length_s": 30.0}, {"videos": [V(1, 185.0)]})
        assert g["route"] == "story" and g["note"] == "fixed_length"
    several = EI.resolve(cut, {}, {"videos": [V(1, 100.0), V(2, 50.0), V(3, 30.0)]})
    assert several["route"] == "recording" and several["source_ids"] == [V(i, 0)["id"] for i in (1, 2, 3)] and several["source_id"] == V(1, 0)["id"] and several["length_s"] == 180.0
    assert EI.resolve(cut, {}, {"videos": [V(1, 400.0), V(2, 400.0)]})["why"] == "too_long"                                              # together over 12 minutes
    assert EI.resolve(cut, {}, {"videos": [V(i, 20.0) for i in range(6)]})["note"] == "one_only"
    assert EI.resolve(cut, {}, {"videos": [V(1, 20.0), {**V(2, 20.0), "raw": False}]})["note"] == "from_library"
    short = EI.resolve({**cut, "trim": {"mode": "highlights", "target_s": 10}}, {}, {"videos": [V(1, 20.0)]})                          # under 25 s: no best parts, kept whole
    assert short["length_s"] == 20.0                                                                                                       # (a recording is kept whole; the target cannot make it shorter)
    for dur, tgt in ((185.0, 45.0), (185.0, None), (90.0, 20.0)):                                                                          # credits: one per started minute, never more than the source's
        L = EI.resolve({**cut, "trim": {"mode": "highlights", **({"target_s": tgt} if tgt else {})}}, {}, {"videos": [V(1, dur)]})["length_s"]
        assert wallet.credits_for_minutes(L / 60.0) <= wallet.credits_for_minutes(dur / 60.0)
    assert wallet.credits_for_minutes(45.0 / 60.0) == 1 and wallet.credits_for_minutes(185.0 / 60.0) == 4


def test_a_cut_is_no_longer_a_reason_for_the_whole_only_note_and_the_texts_exist_in_both_languages():
    r = EI.resolve({"spine": "recording", "trim": {"mode": "clean"}, "music": True}, {}, {"videos": [V(1, 90.0)]})
    assert r["note"] == "whole_only" and "trimming" not in i18n.t("rec.note.whole_only", "en")
    assert "nothing to cut" in i18n.t("rec.note.nothing_cut", "en") and "nada que cortar" in i18n.t("rec.note.nothing_cut", "es")
    assert "5 recordings" in EI.note_text("one_only", "en") and "5 grabaciones" in EI.note_text("one_only", "es")


def test_the_route_travels_with_its_cut_crop_and_recordings_and_is_made_safe_to_read():
    r = EI.resolve({"spine": "recording", "trim": {"mode": "highlights", "target_s": 40, "fillers": True}, "crop": "fill"}, {}, {"videos": [V(1, 100.0), V(2, 80.0)]})
    st = EI.state_of(r)
    assert st == {"route": "recording", "source_id": V(1, 0)["id"], "source_ids": [V(1, 0)["id"], V(2, 0)["id"]], "trim": {"mode": "highlights", "target_s": 40.0, "fillers": True}, "crop": "fill", "captions": "source"}
    assert EI.route_of({"edit_route": json.loads(json.dumps(st))}) == st and EI.source_ids({"edit_route": st}) == st["source_ids"]
    bad = EI.route_of({"edit_route": {**st, "trim": {"mode": "rm -rf"}, "crop": "x", "source_ids": [V(9, 0)["id"], V(2, 0)["id"]]}})
    assert "trim" not in bad and "crop" not in bad and "source_ids" not in bad                   # a list that does not start with the first recording is not trusted
    assert EI.source_ids({"edit_route": {"route": "recording", "source_id": "ab" * 8}}) == ["ab" * 8] and EI.source_ids({}) == []
    assert "trim" not in EI.route_of({"edit_route": {"route": "story", "trim": {"mode": "clean"}}})


def test_the_framing_rule_crops_only_when_asked_and_never_blows_a_picture_up_past_twice():
    assert rr.framing_for(None, 1920, 1080, 1080, 1920) == "fit" == rr.placement(1920, 1080, 1080, 1920)   # today: whole over a blurred copy
    assert rr.framing_for("fill", 1920, 1080, 1080, 1920) == "fill"                                        # asked: a centred crop (1.78x)
    assert rr.framing_for("fill", 1280, 720, 1080, 1920) == "fit"                                          # 2.67x: too soft; the whole picture instead
    assert rr.framing_for("fit", 1080, 1920, 1080, 1920) == "fit" and rr.framing_for("fill", 1080, 1920, 1080, 1920) == "fill"
    plan = {"kind": "recording", "title": "t", "language": "en", "frame": {"aspect": "9:16", "resolution": "1080p"}, "framing": "fill",
            "sources": [{"id": "R1", "s3": {"bucket": "b", "key": "k"}, "duration": 20.0, "w": 1920, "h": 1080, "rotation": 0, "has_audio": True, "language": "en"}],
            "spine": [{"src": "R1", "src_start": 0.0, "src_end": 20.0, "out_start": 0.0, "out_end": 20.0}], "layers": {}}
    tl = rr.build_timeline(plan, video_id="v", width=1080, height=1920, frame=plan["frame"])
    assert {sc["props"]["fit"] for sc in tl["scenes"]} == {"fill"}
    assert {sc["props"]["fit"] for sc in rr.build_timeline({**plan, "framing": None}, video_id="v", width=1080, height=1920, frame=plan["frame"])["scenes"]} == {"fit"}
