"""R297: foreign names inside a spoken line (docs/VOICE_LANGUAGE_2026-11-30.md). Invented lines, recorded model answers, no network.

What was measured on QA (Transcribe language identification of Polly generative audio): a Spanish line with a well-known English place name was read in English as a whole by
Sergio; `<lang>`, `LanguageCode` and a plain `<speak>` gave the same audio as plain text; the name written the way a Spanish speaker says it gave Spanish. So the fix is to hand the
voice the respelled name, from ONE small call per video, and to leave every line without such a name (and every old video) exactly as it was."""
import copy
import json

from engine import edits, plan as plan_mod, pronounce, voices

LINES = [
    "Por si alguien lo duda: Notting Hill es una feria navideña con mercado y atracciones.",
    "Notting Hill es un barrio con mercado, música y muchas tiendas para todos.",
    "Esa noche volvimos, como casi siempre, a Notting Hill.",
    "Hoy toca paseo con Sam por el parque de siempre.",
    "El tren sale de Milán a las nueve y llega a tiempo.",
]


def _plan(language="es"):
    beats = [{"id": f"{i:08x}", "narration": t, "speaker": "a" if i % 2 else "b", "scene": {"type": "title", "props": {"title": "T", "subtitle": ""}}} for i, t in enumerate(LINES)]
    return {"language": language, "voices": {"a": "Lupe", "b": "Carlos"}, "tts": {"provider": "polly", "voice": "", "style": "s", "engine": "generative", "region": "us-east-1", "rate": 24000}, "beats": beats}


def _ask(answer):
    seen = []

    def ask(system, user):
        seen.append((system, user))
        return answer if isinstance(answer, str) else json.dumps(answer)
    ask.seen = seen
    return ask


def test_candidates_are_the_capitalised_phrases_that_are_not_just_a_sentence_start():
    assert pronounce.candidates(LINES[0]) == ["Notting Hill"] and pronounce.candidates(LINES[1]) == ["Notting Hill"] and pronounce.candidates(LINES[2]) == ["Notting Hill"]
    assert pronounce.candidates(LINES[3]) == ["Sam"] and pronounce.candidates(LINES[4]) == ["Milán"]
    assert pronounce.candidates("Hoy hace sol. Después vamos a casa.") == [] and pronounce.candidates("") == []


def test_one_call_for_the_whole_video_and_only_a_clean_respelling_is_kept():
    p = _plan()
    ask = _ask({"1": "Nóting Jil", "2": "", "3": "", "4": "Nóting Jil Nóting Jil"})   # the order is by how often a phrase occurs, then alphabetical: Notting Hill, Milán, Sam
    res = pronounce.settle(p, ask, emit=lambda *a, **k: None)
    assert len(ask.seen) == 1 and "Notting Hill" in ask.seen[0][1] and "Spanish" in ask.seen[0][0]
    assert p["say"] == {"Notting Hill": "Nóting Jil"} and res == {"asked": 3, "respelled": 1, "lines": 3}
    assert [b["narration"] for b in p["beats"]] == LINES                                        # the narration, the captions and the words are never touched
    assert pronounce.spoken(p, p["beats"][0]) == "Por si alguien lo duda: Nóting Jil es una feria navideña con mercado y atracciones."
    assert pronounce.spoken(p, p["beats"][1]).startswith("Nóting Jil es un barrio") and pronounce.spoken(p, p["beats"][3]) == LINES[3]


def test_a_bad_answer_a_failed_call_or_no_model_changes_nothing():
    for answer in ("not json", {"1": "<b>x</b>"}, {"1": "Notting Hill"}, {"1": "a" * 80}, {"1": 7}, {"1": "Dos Palabras Más"}):
        p = _plan()
        before = copy.deepcopy(p)
        pronounce.settle(p, _ask(answer), emit=lambda *a, **k: None)
        assert p == before, answer

    def boom(system, user):
        raise RuntimeError("down")
    p = _plan()
    before = copy.deepcopy(p)
    assert pronounce.settle(p, boom)["respelled"] == 0 and pronounce.settle(p, None) == {"asked": 0, "respelled": 0, "lines": 0} and p == before


def test_a_plan_without_say_hashes_and_speaks_exactly_as_before_and_only_the_lines_with_a_name_change():
    old = _plan()
    new = copy.deepcopy(old)
    new["say"] = {"Notting Hill": "Nóting Jil"}
    for i, b in enumerate(old["beats"]):
        assert pronounce.spoken(old, b) == b["narration"]
        same = plan_mod.tts_hash(old, b) == plan_mod.tts_hash(new, new["beats"][i])
        assert same == (i >= 3)                                                                 # the three lines with the name get another audio key; the others keep theirs
    legacy = {"tts": {"provider": "polly", "voice": "Ruth", "style": "s"}, "beats": []}
    import hashlib
    assert plan_mod.tts_hash(legacy, {"narration": "Same words."}) == hashlib.sha1(json.dumps(["polly", "Ruth", "s", "Same words."], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def test_an_edit_keeps_the_audio_of_every_line_it_does_not_change_and_respells_a_known_name_in_the_line_it_changes():
    p = _plan()
    p["say"] = {"Notting Hill": "Nóting Jil"}
    ids = [b["id"] for b in p["beats"]]
    new, touched = edits.apply_ops(p, [{"op": "set_narration", "id": ids[3], "text": "Hoy volvemos a Notting Hill con Sam, y otra vez a casa."}])
    assert touched == [ids[3]]
    for i in (0, 1, 2, 4):
        assert plan_mod.tts_hash(new, new["beats"][i]) == plan_mod.tts_hash(p, p["beats"][i])
    assert "Nóting Jil" in pronounce.spoken(new, new["beats"][3]) and new["say"] == p["say"]
    old = _plan()   # an old video (no `say`): the same edit changes only its own line
    new2, _ = edits.apply_ops(old, [{"op": "set_narration", "id": ids[3], "text": "Hoy volvemos a Notting Hill con Sam, y otra vez a casa."}])
    assert all(plan_mod.tts_hash(new2, new2["beats"][i]) == plan_mod.tts_hash(old, old["beats"][i]) for i in (0, 1, 2, 4)) and "say" not in new2


def test_the_speech_step_gives_the_voice_the_respelled_line_and_keeps_the_words_of_the_narration(monkeypatch):
    import numpy as np
    from engine import awsio, costs
    from engine.handlers import beat_handler as bh

    got, stored = [], {}

    class Fake:
        name = "fake"

        def synth(self, text, voice="", style="", rate=""):
            got.append((text, voice))
            return 0.1 * np.sin(np.linspace(0, 400, 24000)).astype(np.float32)

    monkeypatch.setattr(bh, "_provider", lambda cfg: Fake())
    monkeypatch.setattr(awsio, "head", lambda k: None)
    monkeypatch.setattr(awsio, "put_bytes_meta", lambda k, d, ct, md: stored.__setitem__(k, d))
    monkeypatch.setattr(awsio, "put_json", lambda k, o: stored.__setitem__(k, o))
    monkeypatch.setattr(costs, "add_cost", lambda *a, **k: None)
    aligned = []
    monkeypatch.setattr(bh, "_store_words", lambda key, samples, text: aligned.append(text) or True)
    p = _plan()
    p["tts"]["engine"] = "neural"
    p["say"] = {"Notting Hill": "Nóting Jil"}
    out = bh.make_audio(p, p["beats"][2], "vid1", "cost_usd")
    assert got == [("Esa noche volvimos, como casi siempre, a Nóting Jil.", voices.beat_voice(p, p["beats"][2]))]
    assert out["tts_hash"] == plan_mod.tts_hash(p, p["beats"][2])
    assert aligned == [LINES[2]]                                                            # the words (captions, timing) are those of the narration


def test_the_plan_step_runs_it_once_after_the_cast_and_counts_the_cost():
    from engine.handlers import plan_handler

    src = open(plan_handler.__file__).read()
    assert src.index("pronounce.settle(plan,") < src.index("voices.settle(plan)") and "costs.add_cost(video_id, spent[\"script\"] - before_script" in src


def test_it_can_be_switched_off_and_works_for_every_language(monkeypatch):
    monkeypatch.setenv("PRONUNCIATION_SAY", "0")
    p = _plan()
    assert pronounce.settle(p, _ask({"1": "x"}))["asked"] == 0 and "say" not in p
    monkeypatch.delenv("PRONUNCIATION_SAY")
    for lang in ("en", "fr", "de", "it", "pt", "nl", "pl", "fi"):
        q = _plan(lang)
        ask = _ask({"1": "Nóting Jil"})
        pronounce.settle(q, ask, emit=lambda *a, **k: None)
        assert voices.LANGUAGES[lang] in ask.seen[0][0]
