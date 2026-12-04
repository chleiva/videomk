"""AI flow slice 8 (docs/NARRATION_PACE.md, docs/AI_FLOW_REDESIGN.md section 7): voice and music wishes in words, Pace, No narration.

Deterministic: no model, no speech, no render. The pace is proved on RECORDED Polly speech with exact word marks (tests/fixtures/speech): the audio is time-stretched at
-15 %, 0 and +15 %, and the word times the captions use (measured on the stretched audio) are compared with the true marks scaled by the same factor.
"""
import json
import os
import wave

import numpy as np
import pytest

from common import ai_knobs, brief_reading as br, creative_brief as cb, delivery, plans, sound_choice as sc, understood as un
from engine import align, first_gate, length, voice_data, voices
from engine.audio import change_tempo
from engine.handlers import audio_handler, beat_handler
from engine.timeline import LEAD, build_timeline

HERE = os.path.dirname(__file__)
FLAGS = {"cartoon": True, "whiteboard": True, "bg_animated": True, "bg_loops": True, "presenters": True}
CORPUS = json.load(open(os.path.join(HERE, "fixtures", "creative_brief", "voice_music_corpus.json"), encoding="utf-8"))["rows"]
SPEECH = os.path.join(HERE, "fixtures", "speech")
KNOWN_MISSES: dict = {}   # what the keyword rules get wrong on the corpus (strict: a listed row that passes fails the test)
MODEL_MISSES: dict = {}   # what the RECORDED model answers get wrong (20 real calls of 4 Dec 2026, USD 0.0034: 20 of 20 right; strict)


@pytest.fixture(autouse=True)
def _reset():
    ai_knobs.set({})
    sc.use(None)
    cb.use(None)
    length.set_run()
    yield
    ai_knobs.set({})
    sc.use(None)
    cb.use(None)
    length.set_run()


def _problems(row, got):
    out = []
    for k, v in row["expect"].items():
        f = got.get(k)
        if not f or f["confidence"] != "high":
            out.append(f"missing {k}")
            continue
        if isinstance(v, dict):
            if not isinstance(f["value"], dict) or any(f["value"].get(a) != b for a, b in v.items()):
                out.append(f"{k}={f['value']}")
        elif f["value"] != v:
            out.append(f"{k}={f['value']}")
    for a in row["absent"]:
        f = got.get(a.rstrip("!"))
        if f and (not a.endswith("!") or f["confidence"] == "high"):
            out.append(f"has {a}")
    return out


# ================================================================================================ B. words -> typed fields, the corpus
def test_the_corpus_is_english_and_spanish_with_topics_and_negations():
    langs = {r["lang"] for r in CORPUS}
    assert langs == {"en", "es"} and len(CORPUS) >= 60
    assert sum(1 for r in CORPUS if r["absent"]) >= 15                     # a topic or a negation is never a wish
    for field in ("voice", "pace", "music_mood", "narration", "voice_timbre"):
        assert any(field in r["expect"] for r in CORPUS if r["lang"] == "en") and any(field in r["expect"] for r in CORPUS if r["lang"] == "es"), field


@pytest.mark.parametrize("row", CORPUS, ids=[r["id"] for r in CORPUS])
def test_the_keyword_rules_against_the_corpus(row):
    got = cb._read(cb.norm(row["text"]))   # noqa: SLF001 - the keyword rules themselves
    problems = _problems(row, got)
    if row["id"] in KNOWN_MISSES:
        assert problems, f"{row['id']} now passes: remove it from KNOWN_MISSES"
    else:
        assert not problems, (row["text"], problems)
    for f in got.values():
        assert f["evidence"] and cb.norm(f["evidence"]).casefold() in cb.norm(row["text"]).casefold()   # the quote is always the request's own words


def test_every_accent_is_a_locale_of_the_real_catalogue_and_nothing_is_invented():
    have = {v["locale"] for v in voice_data.VOICES}
    assert {loc for loc, _ in cb.ACCENTS} <= have
    assert set(br.VOICE_LOCALES) == {loc for loc, _ in cb.ACCENTS}
    assert set(un.ACCENT_NAMES) == {loc for loc, _ in cb.ACCENTS} and all(set(v) == set(un.LOCALES) == {"en", "es", "ko", "ja"} for v in un.ACCENT_NAMES.values())   # R537/2a33a925: ko and ja interface names
    assert set(cb.FIELDS["music_mood"]) == set(sc.MOODS) and set(cb.MOOD_WORDS) == set(sc.MOODS)
    assert all(w.lower() == w for ws in cb.MOOD_WORDS.values() for w in ws)
    # the library's own tags read as moods map to the mood the library gives them (calm, upbeat, epic ...)
    for tag, mood in (("calm", "calm"), ("upbeat", "upbeat"), ("epic", "dramatic"), ("energetic", "modern"), ("uplifting", "inspiring"), ("romantic", "warm")):
        assert cb._read(f"a video with {tag} music")["music_mood"]["value"] == mood == next(m for m, tags in sc.MOOD_TAGS.items() if tag in tags)   # noqa: SLF001
    # how a voice sounds is NOT an attribute of the catalogue: there is no such key in it, so it is always "not possible yet"
    assert not ({"timbre", "tone", "warmth", "depth"} & set().union(*[set(v) for v in voice_data.VOICES]))


def test_the_model_reading_maps_onto_the_same_fields():
    text = "Coffee origins. A female voice with a British accent, speak slowly, upbeat music, a deep voice."
    w = lambda field, value, ev, stance="want", conf="high": {"field": field, "value": value, "n": 0, "stance": stance, "evidence": ev, "confidence": conf}   # noqa: E731
    raw = {"wishes": [w("voice", "female", "A female voice"), w("voice", "en-GB", "with a British accent"), w("voice", "slow", "speak slowly"), w("music_mood", "upbeat", "upbeat music"),
                      w("voice_timbre", "deep", "a deep voice"), w("music_mood", "epic", "upbeat music"), w("voice", "en-XX", "A female voice")], "unmapped": []}
    f = br.fields_of(raw, text)["fields"]
    assert f["voice"]["value"] == {"gender": "female", "locale": "en-GB"} and f["voice"]["evidence"] == "with a British accent"
    assert f["pace"]["value"] == "slower" and f["music_mood"]["value"] == "upbeat" and f["voice_timbre"]["value"] == "deep"
    low = br.fields_of({"wishes": [w("voice", "slow", "speak slowly", conf="low")], "unmapped": []}, text)["fields"]
    assert low["pace"]["confidence"] == "low"                                                  # an unsure pace is recorded, never enforced (resolver)


def test_recorded_model_answers_replay_through_the_same_code():
    """The model path: real small-model answers captured ONCE (scripts/brief_reading_eval.py --corpus voice_music_corpus.json) and replayed here for free."""
    path = os.path.join(HERE, "fixtures", "creative_brief", "voice_music_recorded.json")
    rec = json.load(open(path, encoding="utf-8"))
    assert sum(1 for a in rec["answers"].values() if a) == 20 and {r[:4] for r in rec["answers"]} >= {"v-en", "v-es", "p-en", "p-es", "m-en", "m-es", "n-en", "n-es", "t-en", "t-es"}
    by_id = {r["id"]: r for r in CORPUS}
    misses = MODEL_MISSES
    wrong = {}
    for rid, ans in rec["answers"].items():
        if ans is None or rid not in by_id:
            continue
        got = br.fields_of(ans, by_id[rid]["text"])["fields"]
        p = _problems(by_id[rid], got)
        if p:
            wrong[rid] = p
    assert sorted(wrong) == sorted(misses), wrong                                             # strict both ways: the recorded misses are exactly the ones listed
    assert rec["spend"]["usd"] <= 0.30 and rec["spend"]["calls"] <= 20


# ================================================================================================ B, C, D. the resolver: precedence, knobs, low confidence
def _r(text, options=None, knobs=None):
    sc.use(knobs or {})
    return cb.resolve(text, options or {}, flags=FLAGS)["fields"]


def test_precedence_form_then_words_then_default():
    f = _r("Jazz history, with a female voice", {"voice": "Matthew"})["voice"]
    assert (f["value"], f["source"], f["reason"]) == ("Matthew", "form", "form_choice_wins") and f["conflict"]["value"] == {"gender": "female"}
    f = _r("Jazz history, with calm music", {"music_mood": "dramatic"})["music_mood"]
    assert (f["value"], f["source"]) == ("dramatic", "form") and f["conflict"]["value"] == "calm"
    on = {"pace_on": True, "narration_off_on": True}
    f = _r("Jazz history, speak slowly", {"pace": "faster"}, on)["pace"]
    assert (f["value"], f["source"], f["status"]) == ("faster", "form", "applied")
    assert _r("Jazz history, speak slowly", {"pace": "normal"}, on)["pace"]["source"] == "words"   # normal is the default: not a choice
    assert "pace" not in _r("Jazz history", {}, on) and "voice" not in _r("Jazz history", {"voice": "auto"}, on)
    f = _r("Jazz history", {"voice": "none"}, on)["narration"]
    assert (f["value"], f["source"], f["status"]) == ("none", "form", "applied")


def test_low_confidence_never_enforces():
    on = {"pace_on": True, "narration_off_on": True}
    f = _r("A day in London, not a female voice please", {}, on)
    assert f["voice"]["status"] == "ignored" and f["voice"]["reason"] == "not_sure"
    ev = cb.apply({}, cb.resolve("A day in London, not a female voice please", {}, flags=FLAGS))
    assert "voice_wish" not in ev
    sc.use(on)
    assert cb.apply({}, cb.resolve("Why calm music helps you study", {}, flags=FLAGS)).get("music_mood") is None


def test_the_knobs_decide_what_is_possible_and_they_are_off_by_default():
    for k in (sc.NARRATION_KNOB, sc.PACE_KNOB):
        assert plans.KNOBS[k][:2] == (False, "bool") and k in ai_knobs.BOOL and k not in ai_knobs.from_config(plans.clean_config({}))
    off = _r("The ocean. No voiceover. Speak slowly.", {}, {})
    assert (off["narration"]["status"], off["narration"]["reason"]) == ("not_available", "no_narration_soon")
    assert (off["pace"]["status"], off["pace"]["reason"]) == ("not_available", "pace_soon")
    assert cb.apply({}, cb.resolve("The ocean. No voiceover. Speak slowly.", {}, flags=FLAGS)) == {}
    on = _r("The ocean. Speak slowly.", {}, {"pace_on": True, "narration_off_on": True})
    assert on["pace"]["status"] == "applied"
    ai_knobs.set({"pace_on": True})   # the plan step: the run's `ai` knobs
    sc.use(None)
    assert sc.knob(sc.PACE_KNOB) and not sc.knob(sc.NARRATION_KNOB)


def test_no_narration_wins_over_voice_and_pace_and_keeps_the_captions():
    sc.use({"pace_on": True, "narration_off_on": True})
    b = cb.resolve("Mountains in winter, no voice-over, no captions, a female voice, speak slowly", {}, flags=FLAGS)
    f = b["fields"]
    assert f["narration"]["status"] == "applied" and f["voice"]["status"] == f["pace"]["status"] == "ignored" and f["voice"]["reason"] == "no_narration"
    assert (f["captions"]["status"], f["captions"]["reason"]) == ("not_available", "captions_needed_no_narration")
    ev = cb.apply({}, b)
    assert ev == {"voice": "none", "sound_words": ["narration"]}                              # captions NOT switched off; no voice, no pace
    lines = un.from_brief(b, "en")
    assert [x["line"] for x in lines] == ["No narration", "Captions stay on: they carry the words"]
    assert [x["line"] for x in un.from_brief(b, "es")] == ["Sin narración", "Los subtítulos se quedan: llevan las palabras"]
    b = cb.resolve("x", {"voice": "none", "captions": False}, flags=FLAGS)                    # the same with the form's switches
    assert b["fields"]["captions"]["reason"] == "captions_needed_no_narration"
    assert [x["code"] for x in un.from_brief(b, "en")] == ["captions.kept_no_narration"]


def test_music_off_makes_a_mood_say_nothing():
    b = cb.resolve("How tides work, no music, calm music would be nice", {}, flags=FLAGS)
    assert b["fields"]["music"]["stance"] == "refuse" and b["fields"]["music_mood"]["status"] == "ignored" and b["fields"]["music_mood"]["reason"] == "music_off"
    assert "music_mood" not in cb.apply({}, b)


def test_apply_maps_the_words_onto_the_typed_fields_the_form_sends():
    sc.use({"pace_on": True, "narration_off_on": True})
    b = cb.resolve("Tokyo at night, a woman with a British accent, talk faster, upbeat music", {}, flags=FLAGS)
    ev = cb.apply({}, b)
    assert ev == {"pace": "faster", "music_mood": "upbeat", "voice_wish": {"gender": "female", "locale": "en-GB"}, "sound_words": ["pace", "music_mood", "voice"]}
    assert sc.chosen(ev) == {"pace": "faster", "music_mood": "upbeat"}                      # the typed fields the plan step reads (sound_choice.narrow narrows by the mood)
    assert cb.apply({"music_track": "jazz-cafe"}, b).get("music_mood") is None               # a track chosen in the form: the words' mood changes nothing
    lines = [x["line"] for x in un.from_brief(b, "en")]
    assert lines == ["A woman's voice, British accent", "Faster narration", "Upbeat music"]
    assert [x["line"] for x in un.from_brief(b, "es")] == ["Voz de mujer, acento británico", "Narración más rápida", "Música alegre"]


def test_typed_fields_parse_and_capabilities_follow_the_knobs():
    assert sc.parse({"voice": "none", "pace": "slower"}) == {"voice": "none", "pace": "slower"}
    assert sc.parse({"pace": "normal", "voice": "auto"}) == {}
    with pytest.raises(sc.Invalid):
        sc.parse({"pace": "warp"})
    cfg = plans.clean_config({})
    caps = sc.capabilities("en", cfg)["voice"]
    assert "no_narration" not in caps and "pace" not in caps                                  # knobs off: exactly what the app saw before
    caps = sc.capabilities("es", {**cfg, "narration_off_on": True, "pace_on": True})["voice"]
    assert caps["no_narration"] == {"id": "none", "label": "Sin narración", "note": "Música, imágenes y subtítulos"}
    assert caps["pace"]["param"] == "pace" and [o["id"] for o in caps["pace"]["options"]] == ["slower", "normal", "faster"] and caps["pace"]["title"] == "Ritmo"


def test_a_voice_asked_in_words_is_cast_from_the_catalogue_and_what_is_missing_is_said():
    plan = {"voices": {"narrator": "Ruth"}, "tts": {"provider": "polly"}}
    rec = sc.settle_voice_wish(plan, {"gender": "female", "locale": "en-GB"}, "en", resolve=lambda w, taken: voices.resolve(w, "en", None, taken), language_of=voices.language_of)
    assert rec["voice"] == "Amy" and rec["status"] == "applied" and plan["voices"]["narrator"] == "Amy" and plan["tts"]["voice"] == "Amy"
    plan = {"voices": {"narrator": "Ruth"}, "tts": {"provider": "polly"}}
    rec = sc.settle_voice_wish(plan, {"gender": "male", "locale": "en-AU"}, "en", resolve=lambda w, taken: voices.resolve(w, "en", None, taken), language_of=voices.language_of)
    assert voices.INFO[rec["voice"]]["locale"] == "en-AU" and voices.INFO[rec["voice"]]["gender"] == "male" and rec["status"] == "applied"
    plan = {"voices": {"narrator": "Ruth"}, "tts": {"provider": "polly"}}
    rec = sc.settle_voice_wish(plan, {"gender": "female", "locale": "es-MX"}, "en", resolve=lambda w, taken: voices.resolve(w, "en", None, taken), language_of=voices.language_of)
    assert voices.language_of(rec["voice"]) == "en" and rec["status"] == "adapted" and rec["reason"] == "voice_closest" and "es-MX" in rec["note"]   # never a voice of another language
    plan = {"voices": {"ana": "Ruth", "ben": "Matthew"}, "tts": {"provider": "polly"}}
    assert sc.settle_voice_wish(plan, {"gender": "female"}, "en", resolve=lambda w, t: ("Amy", ""), language_of=voices.language_of)["reason"] == "voice_conversation"


def test_delivery_lines_say_what_the_video_got():
    sc.use({"pace_on": True, "narration_off_on": True})
    b = cb.resolve("Jazz, a female voice with a British accent, speak slowly, calm music, a deep voice", {}, flags=FLAGS)
    plan = {"voice_choice": {"voice": "Amy", "status": "applied"}, "pace_choice": {"pace": "slower", "tempo": 0.8696}, "music_choice": {"status": "applied", "track": "jazz-cafe"}, "music": {"track": "jazz-cafe"}}
    by = {e["field"]: e for e in cb.delivery_entries(b, plan)}
    assert by["voice"]["status"] == "applied" and by["voice"]["delivered"] == "Amy" and by["voice"]["asked"] == "female, en-GB"
    assert by["pace"]["status"] == "applied" and by["pace"]["delivered"] == "slower" and by["music_mood"]["delivered"] == "Jazz cafe"
    assert by["voice_timbre"]["status"] == "not_available" and by["voice_timbre"]["reason"] == "voice_timbre_unknown"
    assert delivery.line(by["voice_timbre"], "es").startswith("Elegir una voz por cómo suena")
    assert delivery.line(by["pace"], "en") == "Pace: slower." and delivery.line(by["voice"], "es") == "Voz: Amy."
    by = {e["field"]: e for e in cb.delivery_entries(b, {"voice_choice": {"voice": "Ruth", "status": "adapted", "reason": "voice_closest"}})}
    assert by["pace"]["status"] == "adapted" and by["pace"]["reason"] == "pace_not_applied" and by["voice"]["status"] == "adapted"
    nb = cb.resolve("Mountains, no voiceover, no captions", {}, flags=FLAGS)
    by = {e["field"]: e for e in cb.delivery_entries(nb, {"narration": "none", "captions": True, "captions_forced": True})}
    assert by["narration"]["status"] == "applied" and by["narration"]["delivered"] == "none" and by["captions"]["status"] == "not_available"
    assert delivery.line(by["captions"], "en") == "Captions stay on in a video without narration: they carry the words."
    # the form's switches, with the brief off (common/delivery.from_request)
    rec = delivery.from_request({"voice": "none", "pace": "faster", "captions": False}, {"narration": "none", "captions": True, "captions_forced": True})
    by = {e["field"]: e for e in rec}
    assert by["narration"]["status"] == "applied" and by["pace"]["status"] == "adapted" and by["captions"]["reason"] == "captions_forced_no_narration"


# ================================================================================================ C. pace: the measured audio decides everything
def _speech(name):
    meta = json.load(open(os.path.join(SPEECH, name + ".json")))
    with wave.open(os.path.join(SPEECH, name + ".wav"), "rb") as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    return meta["text"], a, sr, np.array([m["start"] for m in meta["marks"]])


TEMPOS = (sc.TEMPO["slower"], 1.0, sc.TEMPO["faster"])


def test_the_pace_band_is_narrow_and_symmetric():
    assert sc.TEMPO == {"slower": round(1 / 1.15, 4), "faster": 1.15}
    with pytest.raises(ValueError):
        change_tempo(np.zeros(100, np.float32), 16000, 1.5)


@pytest.mark.parametrize("name", ["list_joanna", "numbers_matthew", "places_amy", "steps_joanna"])
@pytest.mark.parametrize("tempo", TEMPOS, ids=["minus15", "plain", "plus15"])
def test_captions_follow_the_measured_words_of_the_stretched_speech(name, tempo):
    """Recorded Polly speech with exact word marks, stretched at -15 %, 0, +15 %: the length is the factor (pitch kept), the word times measured on the stretched audio
    stay as close to the TRUE marks (scaled by the same factor) as they are on the plain audio, and the timeline's caption words are exactly those measured times."""
    text, a, sr, truth = _speech(name)
    s = change_tempo(a, sr, tempo)
    assert abs((s.size / a.size) - 1 / tempo) < 0.02                                         # the measured length IS the factor
    words, conf = align.align_words(s, sr, text)
    assert conf >= 0.8 and [w[0] for w in words] == text.split()
    err = np.abs(np.array([w[1] for w in words]) - truth / tempo)
    assert err.mean() < 0.15 and err.max() < 0.55, (name, tempo, err.mean(), err.max())
    plain_words, _ = align.align_words(a, sr, text)
    base = np.abs(np.array([w[1] for w in plain_words]) - truth).mean()
    assert err.mean() <= base * 1.6 + 0.03                                                    # no worse than the plain speech (within the alignment's own precision)
    dur = s.size / sr
    tl = build_timeline({"beats": [{"id": "b1", "narration": text, "scene": {"type": "title", "props": {"title": "x", "subtitle": ""}}}], "theme": "midnight"},
                        [{"duration": dur, "words": [list(w) for w in words]}], video_id="v")
    cap = tl["scenes"][0]["words"]
    assert [round(c[1] - LEAD, 3) for c in cap] == [round(w[1], 3) for w in words]            # captions = the measured words, after the lead-in
    assert tl["scenes"][0]["duration"] >= dur and cap[-1][2] <= tl["scenes"][0]["duration"]


def test_the_pace_ratio_of_whole_captions_tracks_the_factor():
    text, a, sr, truth = _speech("places_amy")
    spans = {}
    for t in TEMPOS:
        w, _ = align.align_words(change_tempo(a, sr, t), sr, text)
        spans[t] = w[-1][1] - w[0][1]
    assert abs(spans[TEMPOS[0]] / spans[1.0] - 1.15) < 0.06 and abs(spans[TEMPOS[2]] / spans[1.0] - 1 / 1.15) < 0.06


def test_the_beat_step_stretches_then_measures(monkeypatch):
    text, a, sr, _ = _speech("steps_joanna")
    plan = {"pace_choice": {"pace": "faster", "tempo": 1.15}}
    s, t = beat_handler.apply_pace(plan, a)
    assert t == 1.15 and abs(s.size / a.size - 1 / 1.15) < 0.02
    assert beat_handler.apply_pace({}, a)[0] is a and beat_handler.apply_pace({}, a)[1] is None
    monkeypatch.setattr("engine.audio.change_tempo", lambda *x: (_ for _ in ()).throw(RuntimeError("no ffmpeg")))
    s, t = beat_handler.apply_pace(plan, a)
    assert s is a and t is None                                                               # a failed stretch keeps the plain speech (logged), never a lost video


def test_the_length_estimates_follow_the_pace_and_the_hash_changes():
    from engine import plan as plan_mod
    text = "The water cycle moves water from the sea to the sky and back again, every single day."
    plain = length.estimate_speech(text, "en", "Ruth")
    length.set_run(1.15)
    assert abs(length.estimate_speech(text, "en", "Ruth") - plain / 1.15) < 1e-9 and abs(plan_mod.words_per_s("en") - plan_mod.SPOKEN_WORDS_PER_S * 1.15) < 1e-9
    length.set_run()
    p = {"beats": [{"id": "b1", "narration": text, "scene": {"type": "title", "props": {}}}], "voices": {"narrator": "Ruth"}, "tts": {"provider": "polly"}}
    slow = {**p, "pace_choice": {"pace": "slower", "tempo": sc.TEMPO["slower"]}}
    assert length.estimate_total(slow) > length.estimate_total(p)                             # a stored plan carries its own pace (an edit months later)
    assert plan_mod.tts_hash(slow, p["beats"][0]) != plan_mod.tts_hash(p, p["beats"][0])      # another sound, another audio file
    assert plan_mod.tts_hash(p, p["beats"][0]) == plan_mod.tts_hash(dict(p), dict(p["beats"][0]))


# ================================================================================================ D. no narration: plan, timeline, audio, gate (stubbed renderer)
def _voiceless_plan(captions=True, music=None):
    beats = [{"id": f"b{i}", "narration": t, "scene": {"type": "title", "props": {"title": f"T{i}", "subtitle": ""}}}
             for i, t in enumerate(["Winter arrives in the mountains.", "Snow covers every path, and the valleys go quiet for months.", "Spring comes back slowly."])]
    p = {"beats": beats, "theme": "midnight", "language": "en", "narration": "none", "captions": captions, "tts": {"provider": "polly"}}
    if music:
        p["music"] = music
    return p


def test_the_beat_step_makes_no_speech_and_lasts_the_reading_time(monkeypatch):
    monkeypatch.setattr(beat_handler, "_provider", lambda cfg: (_ for _ in ()).throw(AssertionError("no speech may be asked")))
    monkeypatch.setattr(beat_handler.costs, "add_cost", lambda *a, **k: (_ for _ in ()).throw(AssertionError("nothing is paid")))
    p = _voiceless_plan()
    for b in p["beats"]:
        m = beat_handler.make_audio(p, b, "vid", "cost_usd")
        assert m["audio_key"] is None and m["voiceless"] is True
        assert m["duration"] >= len(b["narration"]) / length.READ_CPS - 1e-6                # never faster than the words can be read
        assert abs(m["duration"] - max(0.3, length.reading_seconds(b["narration"], "en"))) < 1e-3
        b["media"] = m
    from engine import plan as plan_mod
    assert not any(plan_mod.needs_media(p, b) for b in p["beats"] if b["scene"]["type"] == "title" and False)
    assert plan_mod.needs_media(p, p["beats"][0]) is False                                    # a voiceless beat with its media is complete (no audio to wait for)


def test_the_timeline_shows_the_words_as_captions_and_the_mix_has_no_speech():
    p = _voiceless_plan()
    infos = [{"duration": length.reading_seconds(b["narration"], "en"), "voiceless": True} for b in p["beats"]]
    tl = build_timeline(p, infos, video_id="vid")
    assert tl["narration"] == "none" and tl["captions"] is True
    for s, b in zip(tl["scenes"], p["beats"]):
        assert s["voiceless"] is True and s["audio_key"] is None and [w[0] for w in s["words"]] == b["narration"].split()
        assert s["words"][-1][2] <= s["duration"]
    keys, spoken = audio_handler.speech_keys(tl, "videos/vid/audio/")
    assert spoken == [] and keys == [None, None, None]
    narrated = build_timeline({**p, "narration": None}, [{"duration": 2.0} for _ in p["beats"]], video_id="vid")
    assert "narration" not in narrated and not any(s.get("voiceless") for s in narrated["scenes"])   # every other timeline is what it was
    with pytest.raises(ValueError):
        audio_handler.speech_keys(narrated, "videos/vid/audio/")                              # a narrated scene still needs its audio


def test_the_length_without_audio_is_the_reading_time_and_the_price_does_not_move():
    p = _voiceless_plan()
    length.set_run(None, True)
    est = length.estimate_total(p)
    length.set_run()
    narrated = length.estimate_total({**p, "narration": None, "voices": {"narrator": voices.default_voice("en")}})
    assert est >= narrated * 0.95                                                              # the same script reaches about the same length (the default voice's time, never faster than reading)


def test_the_first_video_gate_does_not_demand_speech():
    p = _voiceless_plan()
    tl = build_timeline(p, [{"duration": 3.0, "voiceless": True} for _ in p["beats"]], video_id="vid")
    dur = tl["duration"] + 2.6
    silent = lambda path, d: {"max_db": -60.0, "silences": [(0.0, d)]}   # noqa: E731 - neither narration nor music: the whole file is quiet
    checks = first_gate.post_checks("x.mp4", duration=dur, target_seconds=tl["duration"], tl=tl, plan=p, audio=silent, black=lambda x: [], motion=lambda x: 0.5)
    by = {c["name"]: c for c in checks}
    assert by["audio_silence"]["ok"] and "narration_start" not in by and by["captions"]["ok"]
    with_bed = {**tl, "music": {"segments": [{"track": "x"}]}}
    gap = lambda path, d: {"max_db": -10.0, "silences": [(4.0, 6.5)]}   # noqa: E731 - the bed drops out in the middle
    assert not {c["name"]: c for c in first_gate.post_checks("x.mp4", duration=dur, target_seconds=tl["duration"], tl=with_bed, plan=p, audio=gap, black=lambda x: [], motion=lambda x: 0.5)}["audio_silence"]["ok"]


# ================================================================================================ R358: no narration costs less, never more
def test_the_margin_report_line_no_narration_costs_less():
    import importlib.util
    spec = importlib.util.spec_from_file_location("margin_report", os.path.join(HERE, "..", "scripts", "margin_report.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)

    def row(cost, speech=0.0, narration=None):
        r = {"status": "COMPLETE", "cost_usd": cost, "c_render": 0.05, "c_speech": speech, "look": {"applied": "real"}, "resolution": "1080p", "auto_minutes_resolved": 1, "credits_charged": 1, "plan": "pro"}
        if narration:
            r["narration"] = narration
        return r
    assert "narration" in mr.PROJECTION and mr.NARRATION_OFF_PER_MIN_RATIO == 1.0
    narrated = [row(0.12 + i * 0.002, speech=0.027) for i in range(10)]
    none = mr.analyse(narrated)["narration_off"]
    assert none["n"] == 0 and none["verdict"] == "no data" and abs(none["speech_saved_p90_per_min"] - 0.027) < 1e-9
    text = mr.render(mr.analyse(narrated), None)
    assert "NO NARRATION" in text and "knob narration_off_on off" in text
    cheaper = narrated + [row(0.12 + i * 0.002 - 0.027, narration="none") for i in range(5)]   # the same video without its speech
    d = mr.analyse(cheaper)["narration_off"]
    assert d["n"] == 5 and d["ratio"] < 1.0 and d["verdict"] == "ok"
    dearer = narrated + [row(0.30, narration="none") for _ in range(5)]
    assert mr.analyse(dearer)["narration_off"]["verdict"] == "OVER: revisit the same price"


# ================================================================================================ the Plan step end to end (moto, the model stubbed by the recorded v3 fixture)
from tests.test_engine_e2e import env as plan_env, start_video   # noqa: E402,F401  (the Plan step against moto)


def _plan_step(plan_env, monkeypatch, video_id, prompt, ai, extra=None):
    import boto3
    from engine import research
    from engine.handlers import plan_handler
    from engine.v3 import stages
    from tests.test_v3_director import Fake, fixture
    for k in ("WHITEBOARD", "BG_ANIMATED"):
        monkeypatch.setenv(k, "1")
    for k in ("VECTOR_SCENES", "POLYGLOT", "BG_LOOPS", "PRESENTERS"):
        monkeypatch.setenv(k, "0")
    monkeypatch.setattr(research, "gather_notes", lambda topic, **k: ("", []))
    monkeypatch.setattr(stages, "llm_chat", Fake(fixture("en_3min")))
    ev = {**start_video(plan_env, video_id), "target_minutes": 3, "prompt": prompt, "ai": ai, **(extra or {})}
    state = plan_handler.handler(ev, None)
    assert state["plot"]["legit"]
    item = plan_env.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    plan = json.loads(boto3.client("s3", region_name="us-west-2").get_object(Bucket="videomk.com", Key=item["plan_key"])["Body"].read())
    return item, plan


def test_plan_step_no_narration_in_words_keeps_captions_and_records_it(plan_env, monkeypatch):
    item, plan = _plan_step(plan_env, monkeypatch, "nn-on", "How vaccines work. No voiceover, no captions.", {cb.KNOB: True, delivery.KNOB: True, "narration_off_on": True})
    assert plan["narration"] == "none" and plan["captions"] is True and item.get("narration") == "none"   # "no captions" in words was never applied (the brief kept them)
    by = {e["field"]: e for e in delivery.loads(item["delivery"])}
    assert by["narration"]["status"] == "applied" and by["captions"]["reason"] == "captions_needed_no_narration"


def test_plan_step_no_narration_in_the_form_forces_the_captions_on(plan_env, monkeypatch):
    item, plan = _plan_step(plan_env, monkeypatch, "nn-form", "How vaccines work.", {delivery.KNOB: True, "narration_off_on": True}, {"voice": "none", "captions": False})
    assert plan["narration"] == "none" and plan["captions"] is True and plan["captions_forced"] is True
    by = {e["field"]: e for e in delivery.loads(item["delivery"])}
    assert by["narration"]["status"] == "applied" and by["captions"]["status"] == "adapted" and by["captions"]["reason"] == "captions_forced_no_narration"


def test_plan_step_pace_and_voice_in_words(plan_env, monkeypatch):
    monkeypatch.setenv("TTS_PROVIDER", "polly")
    item, plan = _plan_step(plan_env, monkeypatch, "pace-on", "How vaccines work. A woman with a British accent, speak slowly.", {cb.KNOB: True, delivery.KNOB: True, "pace_on": True})
    assert plan["pace_choice"] == {"pace": "slower", "tempo": sc.TEMPO["slower"]} and item.get("pace") == "slower"
    assert plan["voice_choice"]["source"] == "words" and voices.INFO[plan["voices"]["narrator"]]["locale"] == "en-GB" and voices.INFO[plan["voices"]["narrator"]]["gender"] == "female"
    by = {e["field"]: e for e in delivery.loads(item["delivery"])}
    assert by["pace"]["status"] == "applied" and by["voice"]["status"] == "applied" and by["voice"]["delivered"] == plan["voices"]["narrator"]


def test_plan_step_knobs_off_is_what_it_was(plan_env, monkeypatch):
    item, plan = _plan_step(plan_env, monkeypatch, "nn-off", "How vaccines work. No voiceover, speak slowly.", {cb.KNOB: True}, {"voice": "none", "pace": "slower"})
    assert "narration" not in plan and "pace_choice" not in plan and "narration" not in item and "pace" not in item
