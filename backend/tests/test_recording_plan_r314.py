"""R314, recording-led videos, the PLAN half: the spoken words out of an (invented) Amazon Transcribe document, the cues and their rules, source time to output time through the spine, the ONE translation
call and its checks against a fake model, the plan and its validators, and the Plan step's own branch on moto. Deterministic: no model, no AWS, no network, USD 0. Fixtures are invented neutral text (a talk
about baking bread, tests/rec_helpers.py)."""
import copy
import json

import boto3
import pytest

from common import edit_intent as EI
from engine import frame as frame_mod, recording_plan as RP
from lv import stt as lvstt, stt_chunks
from tests import rec_helpers as RH

DOC = RH.transcribe_doc()
PARSED = lvstt.parse_transcribe(DOC, word_list=True)
WORDS = PARSED["word_list"]
END = RH.end_of()
DUR = round(END + 1.5, 2)


def cues_for(aspect="9:16", words=None, spine=None, dur=DUR):
    spine = spine or RP.whole_spine(dur)
    return RP.build_cues(RP.words_in_output(RP.clean_words(WORDS if words is None else words, dur), spine), spine, aspect), spine


# ------------------------------------------------------------------------------------------------ the words of a Transcribe document
def test_the_parser_gives_every_spoken_word_with_its_times_only_when_asked():
    said = [w for s, _ in RH.BREAD_ES for w in s.split()]
    assert len(WORDS) == len(said) == PARSED["words"] == 79
    assert WORDS[0] == [0.5, 0.84, "Hola", "S1"] and WORDS[2][2] == "todos." and WORDS[-1][2] == "dentro."
    assert [w[2] for w in WORDS] == [w.lstrip("¿") for w in said]                                               # the punctuation is glued to its word; Transcribe writes no opening mark
    assert all(isinstance(w[0], float) and w[1] >= w[0] and round(w[0], 2) == w[0] for w in WORDS) and all(a[0] <= b[0] for a, b in zip(WORDS, WORDS[1:]))
    assert [(w[0], w[1]) for w in WORDS] == [(a, b) for _, a, b in RH.word_times()]
    plain = lvstt.parse_transcribe(DOC)
    assert "word_list" not in plain and plain == {k: v for k, v in PARSED.items() if k != "word_list"}          # a caller of before gets exactly what it got
    assert PARSED["language"] == "es-US" and len(json.dumps(WORDS, ensure_ascii=False)) < 40 * len(WORDS)       # about 30 bytes a word


def test_a_word_with_no_text_is_left_out_and_a_missing_speaker_is_empty():
    doc = RH.transcribe_doc((("Pan y agua.", 0.3),), speaker=None)
    doc["results"]["items"].insert(1, {"type": "pronunciation", "start_time": "0.90", "end_time": "0.95", "alternatives": [{"content": ""}]})
    rows = lvstt.parse_transcribe(doc, word_list=True)["word_list"]
    assert [r[2] for r in rows] == ["Pan", "y", "agua."] and all(r[3] == "" for r in rows)


def test_chunk_results_keep_the_words_at_global_times_and_the_overlap_is_not_said_twice():
    chunks = [{"index": 0, "start": 0.0, "end": 12.0, "own_start": 0.0, "own_end": 10.0}, {"index": 1, "start": 8.0, "end": 20.0, "own_start": 10.0, "own_end": 20.0}]
    a = stt_chunks.chunk_result(chunks[0], {"segments": [], "word_list": [[1.0, 1.4, "uno", "S1"], [9.0, 9.4, "dos", "S1"], [10.5, 10.9, "tres", "S1"]]})
    b = stt_chunks.chunk_result(chunks[1], {"segments": [], "word_list": [[1.0, 1.4, "dos", "S1"], [2.5, 2.9, "tres", "S1"], [6.0, 6.5, "cuatro.", "S1"]]})   # local times of the second chunk (it starts at 8 s)
    assert b["word_list"][0] == [9.0, 9.4, "dos", "S1"] and b["word_list"][2] == [14.0, 14.5, "cuatro.", "S1"]
    assert [w[2] for w in stt_chunks.assemble_words(chunks, [a, b])] == ["uno", "dos", "tres", "cuatro."]
    plain = stt_chunks.chunk_result(chunks[0], {"segments": [{"start": 1.0, "end": 2.0, "speaker": "S1", "text": "uno"}]})
    assert "word_list" not in plain and stt_chunks.assemble_words(chunks, [plain, plain]) == []                 # a chunk stored without the words (every run of before) gives none


# ------------------------------------------------------------------------------------------------ the spine: source time -> output time
def test_slice_1_is_one_entry_and_time_maps_to_itself():
    sp = RP.whole_spine(85.064)
    assert sp == [{"src": "R1", "src_start": 0.0, "src_end": 85.064, "out_start": 0.0, "out_end": 85.064, "reason": "whole"}] and RP.spine_end(sp) == 85.064
    assert RP.to_output(sp, "R1", 0.0) == 0.0 and RP.to_output(sp, "R1", 41.5) == 41.5 and RP.to_output(sp, "R1", 85.064) == 85.064
    assert RP.to_output(sp, "R1", 90.0) is None and RP.to_output(sp, "R2", 5.0) is None
    assert RP.spans_to_output(sp, "R1", 3.0, 4.5) == [(0, 3.0, 4.5)]


def test_the_general_case_several_entries_cuts_and_two_sources():
    sp = [{"src": "R1", "src_start": 10.0, "src_end": 20.0, "out_start": 0.0, "out_end": 10.0}, {"src": "R2", "src_start": 0.0, "src_end": 5.0, "out_start": 10.0, "out_end": 15.0},
          {"src": "R1", "src_start": 40.0, "src_end": 50.0, "out_start": 15.0, "out_end": 25.0}]
    assert RP.to_output(sp, "R1", 15.0) == 5.0 and RP.to_output(sp, "R1", 45.0) == 20.0 and RP.to_output(sp, "R2", 2.5) == 12.5 and RP.spine_end(sp) == 25.0
    assert RP.to_output(sp, "R1", 30.0) is None and RP.to_output(sp, "R1", 5.0) is None                          # cut out
    assert RP.spans_to_output(sp, "R1", 18.0, 42.0) == [(0, 8.0, 10.0), (2, 15.0, 17.0)]                         # a span over a cut: one piece per entry, each clipped
    assert RP.spans_to_output(sp, "R1", 22.0, 38.0) == [] and RP.spans_to_output(sp, "R2", 1.0, 2.0) == [(1, 11.0, 12.0)]


# ------------------------------------------------------------------------------------------------ cues
@pytest.mark.parametrize("aspect", ["9:16", "16:9", "1:1", "4:5"])
def test_the_cues_of_the_talk_obey_every_rule(aspect):
    cues, spine = cues_for(aspect)
    assert RP.validate_cues(cues, spine, aspect, "speech") == []
    lim = RP.limits_for(aspect)
    assert " ".join(c["text"] for c in cues) == " ".join(w[2] for w in WORDS)                                   # every word once, in order, nothing dropped
    for c in cues:
        assert len(c["words"]) <= lim["max_words"] and len(c["text"]) <= lim["max_chars"] and c["text"] == " ".join(w[0] for w in c["words"])
        assert c["t0"] == c["words"][0][1] and c["words"][-1][2] <= c["t1"] <= c["words"][-1][2] + RP.LINGER_S + 1e-6 and c["t1"] - c["t0"] <= RP.MAX_CUE_S
    for a, b in zip(cues, cues[1:]):
        assert a["t1"] <= b["t0"]                                                                                # no overlap
    st = RP.cue_stats(cues)
    assert st["cues"] == len(cues) and st["short"] == 0 and st["fast"] == 0 and st["max_chars"] <= lim["max_chars"]   # a normal talk: every cue stays at least 0.8 s


def test_cues_break_on_the_long_pause_on_sentence_ends_and_fill_two_lines_at_most():
    cues, _ = cues_for("9:16")
    texts = [c["text"] for c in cues]
    assert texts[:4] == ["Hola a todos.", "Hoy vamos a hacer pan en casa,", "paso a paso.", "Primero mezclamos la harina con el agua"]
    i = texts.index("paso a paso.")
    assert cues[i + 1]["t0"] - cues[i]["words"][-1][2] >= 1.0 and cues[i]["t1"] == cues[i]["words"][-1][2]       # the long pause starts a new cue; a cue that was on screen long enough to read ends with its last word
    ends = [c["text"] for c in cues if c["text"].endswith((".", "?"))]
    assert {"Hola a todos.", "paso a paso.", "Y el resultado?", "Un pan crujiente por fuera y tierno por dentro."[-11:]} - {t[-11:] if t.endswith("dentro.") else t for t in ends} == set()
    wide, _ = cues_for("16:9")
    assert len(wide) < len(cues) and max(len(c["text"]) for c in wide) > 44                                     # a landscape band holds longer cues


def test_the_caption_band_of_each_shape_is_the_renderers_own():
    assert set(RP.MAX_WORDS) == set(RP.MAX_CHARS) == set(RP.ASPECTS) == set(frame_mod._CAPTION)
    assert {a: int(frame_mod._CAPTION[a]["words"]) for a in RP.ASPECTS} == RP.MAX_WORDS                          # a cue is exactly one page of the karaoke row
    assert RP.MAX_CHARS["9:16"] < RP.MAX_CHARS["4:5"] <= RP.MAX_CHARS["1:1"] < RP.MAX_CHARS["16:9"]


def test_a_cue_never_crosses_a_spine_cut_and_cut_words_are_gone():
    t_cut = next(w for w in WORDS if w[2] == "harina")[0] + 0.05                                                 # in the middle of a sentence, inside a word
    t_back = next(w for w in WORDS if w[2] == "Luego")[0] - 0.1
    spine = [{"src": "R1", "src_start": 0.0, "src_end": round(t_cut, 3), "out_start": 0.0, "out_end": round(t_cut, 3)},
             {"src": "R1", "src_start": round(t_back, 3), "src_end": DUR, "out_start": round(t_cut, 3), "out_end": round(t_cut + DUR - t_back, 3)}]
    cues, _ = cues_for("9:16", spine=spine)
    assert RP.validate_cues(cues, spine, "9:16", "speech") == []
    text = " ".join(c["text"] for c in cues)
    assert "levadura" not in text and "descansar" not in text and "Luego le damos forma" in text and text.count("harina") <= 1
    for c in cues:
        assert sum(1 for e in spine if e["out_start"] - 1e-3 <= c["t0"] and c["t1"] <= e["out_end"] + 1e-3) >= 1
    first_after = next(c for c in cues if c["text"].startswith("Luego"))
    assert first_after["t0"] == pytest.approx(t_cut + 0.1, abs=0.01)                                             # output time: the second part starts where the first ends
    before = [c for c in cues if c["t1"] <= t_cut + 1e-3]
    assert before and before[-1]["t1"] <= t_cut + 1e-3


def test_a_short_cue_stays_into_the_silence_long_enough_to_read_and_never_into_the_next_cue():
    seven = [[round(1.6 + 0.25 * i, 2), round(1.8 + 0.25 * i, 2), w, "S2"] for i, w in enumerate("la masa sube muy bien esta tarde.".split())]   # another person answers at once
    words = [[1.0, 1.2, "Sí.", "S1"]] + seven + [[6.0, 6.2, "Bien.", "S2"], [9.7, 9.9, "Fin.", "S2"]]
    cues, spine = cues_for("9:16", words=words, dur=10.0)
    assert [c["text"] for c in cues] == ["Sí.", "la masa sube muy bien esta tarde.", "Bien.", "Fin."] and RP.validate_cues(cues, spine, "9:16", "speech") == []
    assert cues[0]["t1"] == pytest.approx(1.6 - RP.GAP_S) and cues[0]["t1"] < cues[1]["t0"]                        # the next cue is close: it stays until just before it, never into it
    assert cues[2]["t1"] == pytest.approx(6.0 + RP.MIN_CUE_S) and cues[2]["t1"] <= 6.2 + RP.LINGER_S              # 0.2 s of speech: kept on screen for 0.8 s, in the silence
    assert cues[3]["t1"] == pytest.approx(10.0)                                                                   # never past the end of the video
    assert RP.cue_stats(cues)["short"] == 2                                                                       # counted, not refused: the speech left no room


def test_another_speaker_starts_a_new_cue():
    words = [[0.5, 0.8, "Hola", "S1"], [0.86, 1.2, "Marta", "S1"], [1.26, 1.6, "hola", "S2"], [1.66, 2.0, "Pedro", "S2"], [2.06, 2.4, "vamos", "S2"]]
    cues, _ = cues_for("16:9", words=words, dur=10.0)
    assert [c["text"] for c in cues] == ["Hola Marta", "hola Pedro vamos"]


def test_word_rows_are_made_safe_before_they_are_used():
    rows = [[2.0, 2.4, "dos", "S1"], [1.0, 1.0, "uno", "S1"], [2.0, 2.4, "dos", "S1"], [2.0, 2.3, "tres", "S1"], ["x", 1, "bad", ""], [3.0, 2.0, "  cua‮tro\n", ""], [4.0, 30.0, "largo", ""], [99.0, 99.5, "fuera", ""],
            [5.0, 5.5, "", ""], [-1.0, 0.5, "antes", ""], [6.0, 6.5, "seis"]]
    got = RP.clean_words(rows, 10.0)
    assert [w[2] for w in got] == ["uno", "tres", "dos", "cua tro", "largo", "seis"]                              # sorted; the same word twice at the same instant once; no control or direction characters
    assert all(w[1] > w[0] for w in got) and all(a[1] <= b[0] and a[0] < b[0] for a, b in zip(got, got[1:]))
    assert got[0][1] - got[0][0] >= RP.MIN_WORD_S and got[4][1] - got[4][0] <= RP.MAX_WORD_S and got[5][3] == ""
    assert RP.clean_words(None, 10.0) == [] and RP.clean_words("no", 10.0) == []
    cues, spine = cues_for("9:16", words=rows, dur=10.0)
    assert RP.validate_cues(cues, spine, "9:16", "speech") == []


def test_one_very_long_word_is_a_cue_of_its_own_and_fast_speech_is_counted_not_refused():
    long_word = "a" * 70
    cues, spine = cues_for("9:16", words=[[0.5, 0.9, "mira", ""], [1.0, 2.0, long_word, ""], [2.1, 2.4, "eso.", ""]], dur=10.0)
    assert [c["text"] for c in cues][1] == long_word and RP.validate_cues(cues, spine, "9:16", "speech") == []
    fast = [[round(0.5 + 0.1 * i, 2), round(0.58 + 0.1 * i, 2), "palabrota", ""] for i in range(40)]              # 10 words a second with no pause
    cues, spine = cues_for("9:16", words=fast, dur=10.0)
    assert RP.validate_cues(cues, spine, "9:16", "speech") == [] and RP.cue_stats(cues)["short"] > 0 and RP.cue_stats(cues)["fast"] > 0


@pytest.mark.parametrize("breaker,needle", [
    (lambda c: c[1].update(t0=c[0]["t1"] - 0.5), "overlaps"),
    (lambda c: c[0].update(text=""), "empty"),
    (lambda c: c[0].update(text="dos  espacios"), "unclean"),
    (lambda c: c[2].update(t1=c[2]["t0"]), "ends before"),
    (lambda c: c[0].update(t1=c[0]["t0"] + 9.0), "longer than"),
    (lambda c: c[-1].update(t1=DUR + 5.0), "outside the spine"),
    (lambda c: c[0].update(text=c[0]["text"] + " " + "x" * 60), "characters"),
    (lambda c: c[0]["words"][0].__setitem__(0, "Adiós"), "not the text"),
    (lambda c: c[0]["words"][1].__setitem__(1, 0.0), "bad word times"),
    (lambda c: c[0].pop("words"), "no words"),
    (lambda c: c[0].pop("t1"), "no times"),
])
def test_the_cue_validator_names_each_broken_rule(breaker, needle):
    cues, spine = cues_for("9:16")
    cues = copy.deepcopy(cues)
    breaker(cues)
    errs = RP.validate_cues(cues, spine, "9:16", "speech")
    assert errs and any(needle in e for e in errs), errs


def test_a_cue_across_a_cut_and_a_translated_cue_with_words_are_refused():
    spine = [{"src": "R1", "src_start": 0.0, "src_end": 5.0, "out_start": 0.0, "out_end": 5.0}, {"src": "R1", "src_start": 9.0, "src_end": 14.0, "out_start": 5.0, "out_end": 10.0}]
    assert any("across a cut" in e for e in RP.validate_cues([{"t0": 4.0, "t1": 6.0, "text": "hola", "words": [["hola", 4.0, 6.0]]}], spine, "9:16", "speech"))
    assert RP.validate_cues([{"t0": 4.0, "t1": 4.9, "text": "hello"}], spine, "9:16", "translation") == []
    assert any("carries no words" in e for e in RP.validate_cues([{"t0": 4.0, "t1": 4.9, "text": "hello", "words": [["hello", 4.0, 4.9]]}], spine, "9:16", "translation"))
    assert RP.validate_cues("no", spine, "9:16") == ["cues: not a list"]


# ------------------------------------------------------------------------------------------------ the translation call and its checks
def test_a_good_translation_is_one_typed_call_and_cue_level():
    fake = RH.FakeTranslator()
    plan, info = RP.build(RH.recording(WORDS, DUR), captions="en", ask=fake)
    cap = plan["layers"]["captions"]
    src_cues, _ = cues_for("9:16")
    assert len(fake.calls) == 1 and info["translated"] is True and info["translation_error"] == "" and "note_key" not in plan
    assert cap["language"] == "en" and cap["from"] == "translation" and len(cap["cues"]) == len(src_cues) == info["cues"]
    assert all(set(c) == {"t0", "t1", "text"} and c["text"].startswith("EN ") for c in cap["cues"])             # no word times: words do not map one to one across languages
    assert [(c["t0"], c["t1"]) for c in cap["cues"]] == [(c["t0"], c["t1"]) for c in src_cues]                  # shown for the time the words are spoken
    call = fake.calls[0]
    req = json.loads(call["user"])
    assert call["system"] == RP.TRANSLATE_SYSTEM and "children" not in call["system"] and set(req) == {"from", "to", "max_chars", "lines"}
    assert req["from"] == "Spanish" and req["to"] == "English" and req["max_chars"] == 44 and [r["n"] for r in req["lines"]] == list(range(1, len(src_cues) + 1))
    assert [r["text"] for r in req["lines"]] == [c["text"] for c in src_cues] and call["max_tokens"] == RP.translate_max_tokens([c["text"] for c in src_cues])
    assert RP.validate(plan) == []


@pytest.mark.parametrize("mode,code", [("wrong_count", "count"), ("wrong_order", "order"), ("too_long", "too_long"), ("empty", "empty"), ("unchanged", "unchanged"), ("not_json", "not_json"),
                                       ("exception", "call_failed")])
def test_a_rejected_translation_keeps_the_spoken_language_cues_and_says_so(mode, code):
    fake = RH.FakeTranslator(mode)
    plan, info = RP.build(RH.recording(WORDS, DUR), captions="en", ask=fake)
    cap = plan["layers"]["captions"]
    assert len(fake.calls) == 1                                                                                  # never a second call
    assert info["translated"] is False and info["translation_error"] == code and plan["note_key"] == "not_translated"
    assert cap["language"] == "es" and cap["from"] == "speech" and all("words" in c for c in cap["cues"]) and RP.validate(plan) == []
    assert plan["language"] == "es" and plan["captions"] is True


def test_a_translation_that_trips_the_word_screen_is_rejected():
    seen = []

    def screen(text):
        seen.append(text)
        return "other_harm" if "FORBIDDEN" in text else None
    plan, info = RP.build(RH.recording(WORDS, DUR), captions="en", ask=RH.FakeTranslator("unsafe"), screen=screen)
    assert info["translation_error"] == "unsafe" and plan["layers"]["captions"]["from"] == "speech" and len(seen) == 1
    plan, info = RP.build(RH.recording(WORDS, DUR), captions="en", ask=RH.FakeTranslator(), screen=screen)
    assert info["translated"] is True and len(seen) == 2


def test_the_length_bounds_of_a_translated_line():
    lines = ["Primero mezclamos la harina con el agua", "tibia y una pizca de sal."]
    ok = lambda *t: {"lines": [{"n": i, "text": x} for i, x in enumerate(t, start=1)]}   # noqa: E731
    assert RP.check_translation(lines, ok("First we mix the flour with the water", "warm and a pinch of salt."), 44) == ["First we mix the flour with the water", "warm and a pinch of salt."]
    assert RP.check_translation(lines, json.dumps(ok("First we mix   the flour\nwith water", "warm, a pinch of salt.")), 44)[0] == "First we mix the flour with water"   # text or object; whitespace collapsed
    for bad, code in ((ok("x" * 60, "warm and a pinch of salt."), "too_long"), (ok("Mix", "warm and a pinch of salt."), "too_short"), (ok("First we mix the flour", 7), "shape"),
                      ({"lines": "no"}, "shape"), ({"rows": []}, "shape"), (ok("First we mix the flour with the water"), "count"), ("[1, 2]", "not_json"),
                      ({"lines": [{"n": True, "text": "a b c d e f g h i j"}, {"n": 2, "text": "warm and a pinch of salt."}]}, "order")):
        with pytest.raises(RP.TranslationRejected) as e:
            RP.check_translation(lines, bad, 44)
        assert e.value.code == code, (bad, code)
    with pytest.raises(RP.TranslationRejected) as e:   # every line within its own bounds, the whole far too short
        RP.check_translation(["uno dos tres cuatro", "cinco seis siete ocho", "nueve diez once doce"], ok("a b c d", "e f g h", "i j k l"), 44)
    assert e.value.code == "total"


def test_no_call_at_all_when_the_language_asked_is_the_one_spoken_or_no_model_is_given():
    fake = RH.FakeTranslator()
    for cap in ("source", "es"):
        plan, info = RP.build(RH.recording(WORDS, DUR), captions=cap, ask=fake)
        assert plan["layers"]["captions"]["from"] == "speech" and plan["layers"]["captions"]["language"] == "es" and "note_key" not in plan and info["translated"] is False
    assert fake.calls == []
    plan, info = RP.build(RH.recording(WORDS, DUR), captions="en", ask=None)
    assert info["translation_error"] == "no_model" and plan["note_key"] == "not_translated" and plan["layers"]["captions"]["from"] == "speech"


def test_the_translation_call_is_small():
    lines = [c["text"] for c in cues_for("9:16")[0]]
    user = RP.translate_user(lines, "es", "en", 44)
    assert len(RP.TRANSLATE_SYSTEM) < 1200 and len(user) < sum(len(x) for x in lines) + 24 * len(lines) + 80    # the lines and a small frame: nothing of the request, no rules list
    assert 800 < RP.translate_max_tokens(lines) < 2000 and RP.translate_max_tokens(["x" * 40] * 5000) == 32000


# ------------------------------------------------------------------------------------------------ the plan
def test_the_plan_is_the_contract_with_the_render_half():
    plan, info = RP.build(RH.recording(WORDS, DUR), captions="source", prompt="Keep my recording with my voice and add subtitles", locale="es")
    assert RP.validate(plan) == []
    assert plan["kind"] == "recording" and plan["planner"] == "recording" and plan["beats"] == [] and plan["duration"] == DUR and plan["aspect"] == "9:16" and plan["captions"] is True
    assert plan["sources"] == [{"id": "R1", "s3": {"bucket": "media-test", "key": "v/11111111-aaaa-4bbb-8ccc-222222222222/" + "ab" * 8 + "/original.mp4"}, "duration": DUR, "w": 2160, "h": 3840, "rotation": 90,
                                "has_audio": True, "language": "es", "item": "ab" * 8}]
    assert plan["spine"] == [{"src": "R1", "src_start": 0.0, "src_end": DUR, "out_start": 0.0, "out_end": DUR, "reason": "whole"}]
    cap = plan["layers"]["captions"]
    assert set(plan["layers"]) == {"captions"} and cap["language"] == "es" and cap["from"] == "speech"
    c0 = cap["cues"][0]
    assert set(c0) == {"t0", "t1", "text", "words"} and c0["text"] == "Hola a todos." and c0["words"][0] == ["Hola", 0.5, 0.84] and c0["t0"] == 0.5
    assert plan["title"] == "Hola a todos" and plan["language"] == "es" and plan["spoken_language"] == "es" and "note_key" not in plan and "note" not in plan
    assert info["words"] == 79 and info["cues"] == len(cap["cues"]) and info["stats"]["short"] == 0 and info["note"] is None
    json.dumps(plan)                                                                                             # plain JSON, storable as it is


def test_no_speech_keeps_the_recording_without_subtitles_and_says_so():
    plan, info = RP.build(RH.recording([], 30.0, language=""), captions="en", ask=RH.FakeTranslator(), prompt="Keep my video as it is, with English subtitles")
    assert plan["layers"] == {} and plan["captions"] is False and plan["note_key"] == "no_speech" and plan["duration"] == 30.0 and RP.validate(plan) == []
    assert plan["title"] == "Keep my video as it is, with English subtitles" and plan["language"] == "en"
    plan, _ = RP.build(RH.recording([], 30.0, language=""), captions=None, default_title="My recording")
    assert "note_key" not in plan and plan["layers"] == {} and plan["title"] == "My recording"                   # no subtitles asked: nothing to say


def test_subtitles_off_makes_no_cues_even_when_people_speak():
    plan, info = RP.build(RH.recording(WORDS, DUR), captions=None, note="photos_unused", prompt="keep it")
    assert plan["layers"] == {} and plan["captions"] is False and plan["note_key"] == "photos_unused" and info["cues"] == 0 and RP.validate(plan) == []


def test_a_note_chosen_at_create_stays_unless_the_plan_has_more_to_say():
    assert RP.build(RH.recording(WORDS, DUR), captions="source", note="dub_later")[0]["note_key"] == "dub_later"
    assert RP.build(RH.recording([], DUR), captions="source", note="dub_later")[0]["note_key"] == "no_speech"
    assert RP.build(RH.recording(WORDS, DUR), captions="en", ask=RH.FakeTranslator("empty"), note="photos_unused")[0]["note_key"] == "not_translated"
    for key in ("no_speech", "not_translated", "no_captions", "dub_later"):
        assert key in EI.NOTES


def test_a_language_the_renderer_cannot_write_is_translated_or_left_without_subtitles():
    rec = RH.recording(WORDS, DUR, language="ja")
    plan, _ = RP.build(rec, captions="source")
    assert plan["layers"] == {} and plan["note_key"] == "no_captions" and plan["language"] == "en"
    plan, info = RP.build(rec, captions="en", ask=RH.FakeTranslator())
    assert plan["layers"]["captions"]["from"] == "translation" and plan["layers"]["captions"]["language"] == "en" and "note_key" not in plan
    plan, info = RP.build(rec, captions="en", ask=RH.FakeTranslator("wrong_count"))
    assert plan["layers"] == {} and plan["note_key"] == "no_captions" and info["translation_error"] == "count" and RP.validate(plan) == []


@pytest.mark.parametrize("asked,w,h,want", [(None, 2160, 3840, "9:16"), (None, 3840, 2160, "16:9"), (None, 1080, 1080, "1:1"), (None, 1080, 1350, "4:5"), (None, 1440, 1080, "1:1"), ("1:1", 2160, 3840, "1:1"),
                                            ("16:9", 2160, 3840, "16:9"), ("3:2", 2160, 3840, "9:16"), (None, 0, 0, "16:9")])
def test_the_frame_is_the_shape_asked_else_the_recordings_own(asked, w, h, want):
    assert RP.pick_aspect(asked, w, h) == want


def test_the_frame_only_uses_shapes_on_offer():
    assert RP.pick_aspect(None, 1080, 1350, ready=("16:9", "9:16")) == "9:16" and RP.pick_aspect("4:5", 1080, 1350, ready=("16:9", "9:16")) == "9:16"
    assert RP.build(RH.recording(WORDS, DUR, w=1920, h=1080), captions="source")[0]["aspect"] == "16:9"


def test_the_title_comes_from_what_is_said_without_a_model():
    assert RP.title_of([{"text": "hoy vamos a hacer pan en casa,"}, {"text": "paso a paso."}]) == "Hoy vamos a hacer pan en casa, paso a paso"
    long = RP.title_of([{"text": "Primero mezclamos la harina con el agua tibia y una pizca"}, {"text": "de sal y luego seguimos con todo lo demás."}])
    assert long.endswith("…") and len(long) <= RP.TITLE_CHARS + 1 and not long[:-1].endswith(" ")
    assert RP.title_of([], "  keep   my recording ") == "Keep my recording" and RP.title_of([], "", "Mi grabación") == "Mi grabación" and RP.title_of([], "") == ""


@pytest.mark.parametrize("change", [lambda r: r.update(screened=False), lambda r: r.pop("source"), lambda r: r["source"].pop("s3"), lambda r: r["source"].update(duration=0), lambda r: r["source"].update(duration=900.0),
                                    lambda r: r["source"].update(w=0), lambda r: r["source"]["s3"].update(key="")])
def test_a_recording_that_was_not_screened_or_has_no_facts_is_never_planned(change):
    rec = RH.recording(WORDS, DUR)
    change(rec)
    with pytest.raises(RP.RecordingUnavailable):
        RP.build(rec, captions="source")
    with pytest.raises(RP.RecordingUnavailable):
        RP.build(None, captions="source")


@pytest.mark.parametrize("breaker,needle", [
    (lambda p: p.update(kind="beats"), "kind"),
    (lambda p: p.update(sources=[]), "sources: none"),
    (lambda p: p["sources"][0].pop("s3"), "misses a field"),
    (lambda p: p["sources"][0].update(rotation="90"), "misses a field"),
    (lambda p: p["spine"][0].update(src="R9"), "unknown source"),
    (lambda p: p["spine"][0].update(src_end=DUR + 30, out_end=DUR + 30), "outside its source"),
    (lambda p: p["spine"][0].update(out_start=1.0, out_end=DUR + 1.0), "does not continue"),
    (lambda p: p["spine"][0].update(out_end=DUR / 2), "not as long"),
    (lambda p: p.update(duration=DUR + 3), "duration"),
    (lambda p: p.update(aspect="3:2"), "aspect"),
    (lambda p: p.update(title=" "), "title"),
    (lambda p: p.update(beats=[{"id": "b1"}]), "beats"),
    (lambda p: p["layers"].update(unknown_layer={}), "layers"),   # (R365: `dub` is a layer now)
    (lambda p: p["layers"]["captions"].update({"from": "guess"}), "captions: shape"),
    (lambda p: p["layers"]["captions"]["cues"][1].update(t0=0.0), "overlaps"),
    (lambda p: p.update(captions=False), "switch"),
])
def test_the_plan_validator_names_each_broken_rule(breaker, needle):
    plan, _ = RP.build(RH.recording(WORDS, DUR), captions="source")
    breaker(plan)
    errs = RP.validate(plan)
    assert errs and any(needle in e for e in errs), errs


def test_a_twelve_minute_recording_is_planned_and_a_longer_spine_is_refused():
    words = []
    t = 0.5
    while t < 715.0:                                                                                             # twelve minutes of steady invented speech: about 1,800 words
        for w in ("la", "marea", "sube", "despacio", "cada", "tarde."):
            words.append([round(t, 2), round(t + 0.3, 2), w, "S1"])
            t += 0.36
        t += 0.4
    plan, info = RP.build(RH.recording(words, 720.0), captions="en", ask=RH.FakeTranslator())
    assert RP.validate(plan) == [] and info["translated"] is True and info["words"] == len(words) > 1600 and plan["duration"] == 720.0
    assert RP.translate_max_tokens([c["text"] for c in plan["layers"]["captions"]["cues"]]) < 12000
    plan["spine"][0].update(src_end=800.0, out_end=800.0)
    plan["sources"][0]["duration"] = 800.0
    plan["duration"] = 800.0
    assert any("longer than the product allows" in e for e in RP.validate(plan))


# ------------------------------------------------------------------------------------------------ the Plan step
USER = "11111111-aaaa-4bbb-8ccc-222222222222"


@pytest.fixture
def plan_step(aws, monkeypatch):
    from engine import llm
    from engine.handlers import plan_handler
    boto3.client("s3", region_name="us-west-2").create_bucket(Bucket="videomk.com", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    monkeypatch.setenv("ASSETS_BUCKET", "videomk.com")
    monkeypatch.setenv("READY_ASPECTS", "16:9,9:16,1:1,4:5")
    calls = []
    fake = RH.FakeTranslator()

    def complete(system, user, **kw):
        calls.append({"system": system, "user": user, **kw})
        return fake(system, user, kw.get("max_tokens")), {"model": kw.get("model"), "tokens_in": 900, "tokens_out": 700, "cost_usd": 0.0088, "stop_reason": "end_turn"}
    monkeypatch.setattr(llm, "complete", complete)

    def never(*a, **k):
        raise AssertionError("the script planner must not run for a recording-led video")
    monkeypatch.setattr(plan_handler.v3_director, "direct", never)
    monkeypatch.setattr(plan_handler, "_user_photos", never)
    monkeypatch.setattr(plan_handler.library, "load_catalog", never)

    def start(video_id, rec, route, **extra):
        from engine import awsio
        key = f"generation/v2/{video_id}/assets/recording.json"
        awsio.put_json(key, rec)
        aws.Table("Videos").put_item(Item={"video_id": video_id, "user_id": USER, "status": "STARTED_PROCESSING", "credits_charged": 2})
        return {"user_id": USER, "video_id": video_id, "prompt": "Keep my recording with my own voice and add English subtitles", "usage_day": "2026-12-01", "target_minutes": 1.5, "locale": "es",
                "edit_route": route, "recording": {"key": key, "words": len(rec.get("words") or []), "has_speech": bool(rec.get("words"))}, **extra}
    aws.start, aws.calls, aws.fake, aws.handler = start, calls, fake, plan_handler.handler
    return aws


def test_the_plan_step_builds_the_recording_plan_instead_of_calling_the_script_planner(plan_step):
    from common import model_roles
    from engine import awsio
    ev = plan_step.start("rec-1", RH.recording(WORDS, DUR), {"route": "recording", "source_id": "ab" * 8, "captions": "en"}, resolution="1080p", video_assets=[], media=["p1"])
    out = plan_step.handler(ev, None)
    assert out == {"video_id": "rec-1", "user_id": USER, "usage_day": "2026-12-01", "plot": {"legit": True}, "plan_key": "generation/v2/rec-1/plan_r1.json", "rev": 1, "mode": "final", "cost_field": "cost_usd", "beat_ids": []}
    plan = awsio.get_json(out["plan_key"])
    assert RP.validate(plan) == [] and plan["kind"] == "recording" and plan["layers"]["captions"]["from"] == "translation" and plan["layers"]["captions"]["language"] == "en"
    assert plan["frame"] == {"aspect": "9:16", "resolution": "1080p", "width": 1080, "height": 1920, "orientation": "portrait", "platform": "other"} and plan["target_seconds"] == int(-(-DUR // 1)) and "note" not in plan
    assert "tts" not in plan and "music" not in plan and "voices" not in plan and plan["beats"] == []
    assert len(plan_step.calls) == 1                                                                             # ONE model call: the translation
    c = plan_step.calls[0]
    assert c["model"] == model_roles.rec_translate_model_and_effort()[0] and c["effort"] == "low" and c["thinking"] == "off" and c["output_format"] == RP.TRANSLATE_SCHEMA and c["system"] == RP.TRANSLATE_SYSTEM
    assert "Keep my recording" not in c["user"]                                                                  # the request text is never part of the call
    item = plan_step.Table("Videos").get_item(Key={"video_id": "rec-1"})["Item"]
    assert item["status"] == "ASSETS_CREATION" and item["plan_key"] == out["plan_key"] and item["plan_kind"] == "recording" and item["planner"] == "recording" and int(item["n_beats"]) == 0 and int(item["rev"]) == 1
    assert item["title"] == plan["title"] and "rec_note" not in item and float(item["cost_usd"]) == pytest.approx(0.0088) and float(item["c_script"]) == pytest.approx(0.0088)


def test_the_plan_step_keeps_the_note_on_the_row_and_in_the_plan_in_the_apps_language(plan_step):
    from common import making
    from engine import awsio
    plan_step.fake.mode = "wrong_count"
    out = plan_step.handler(plan_step.start("rec-2", RH.recording(WORDS, DUR), {"route": "recording", "source_id": "ab" * 8, "captions": "en"}), None)
    plan = awsio.get_json(out["plan_key"])
    item = plan_step.Table("Videos").get_item(Key={"video_id": "rec-2"})["Item"]
    assert plan["note_key"] == item["rec_note"] == "not_translated" and plan["note"] == "No se pudieron traducir los subtítulos, así que están en el idioma hablado." and plan["layers"]["captions"]["from"] == "speech"
    assert making.used_view(item, "en") == {}                                                                    # nothing while it is being made
    done = {**item, "status": "COMPLETE"}
    assert making.used_view(done, "en") == {"note": "The subtitles could not be translated, so they are in the language spoken.", "left_out": {"count": 1},
                                            "left_out_line": "The subtitles could not be translated, so they are in the language spoken."}
    assert making.used_view({**done, "rec_note": "made up"}, "en") == {} and making.used_view({"status": "COMPLETE"}, "en") == {}


def test_no_speech_and_spoken_language_subtitles_make_no_model_call(plan_step):
    from engine import awsio
    out = plan_step.handler(plan_step.start("rec-3", RH.recording([], 40.0, language=""), {"route": "recording", "source_id": "ab" * 8, "captions": "en"}, aspect="16:9"), None)
    plan = awsio.get_json(out["plan_key"])
    assert plan["layers"] == {} and plan["note_key"] == "no_speech" and plan["frame"]["aspect"] == "16:9" and plan_step.calls == []
    out = plan_step.handler(plan_step.start("rec-4", RH.recording(WORDS, DUR), {"route": "recording", "source_id": "ab" * 8, "captions": "source"}), None)
    assert awsio.get_json(out["plan_key"])["layers"]["captions"]["from"] == "speech" and plan_step.calls == []
    item = plan_step.Table("Videos").get_item(Key={"video_id": "rec-4"})["Item"]
    assert "cost_usd" not in item or float(item["cost_usd"]) == 0.0                                              # nothing was spent in the Plan step


def test_the_plan_step_fails_rather_than_use_a_recording_that_is_not_there_or_not_screened(plan_step):
    ev = plan_step.start("rec-5", RH.recording(WORDS, DUR, screened=False), {"route": "recording", "source_id": "ab" * 8, "captions": "source"})
    with pytest.raises(RP.RecordingUnavailable):
        plan_step.handler(ev, None)
    with pytest.raises(RP.RecordingUnavailable):
        plan_step.handler({**ev, "recording": None}, None)
    assert "plan_key" not in plan_step.Table("Videos").get_item(Key={"video_id": "rec-5"})["Item"]


def test_a_story_route_or_no_route_never_reaches_the_recording_branch(plan_step, monkeypatch):
    from engine.handlers import plan_handler
    seen = []
    monkeypatch.setattr(plan_handler, "_recording_result", lambda *a, **k: seen.append(1))
    from common import vidup
    monkeypatch.setattr(vidup, "load_assets", lambda *a, **k: (_ for _ in ()).throw(KeyError("the beat path began")))
    for route in (None, {"route": "story", "was": "recording", "note": "fallback_story"}, {"route": "recording"}, "recording"):
        ev = plan_step.start("st-1", RH.recording(WORDS, DUR), route)
        if route is None:
            ev.pop("edit_route")
        with pytest.raises(KeyError, match="the beat path began"):
            plan_step.handler(ev, None)
    assert seen == []
