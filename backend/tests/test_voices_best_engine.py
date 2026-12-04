"""Owner order of 4 Dec 2026: Korean and Japanese voices, more Spain voices, every voice at the best engine Polly offers (docs/VOICE_MUSIC_PICKER.md, docs/LANGUAGES.md).

Deterministic: no AWS call. The knobs `voice_longform_on` and `narration_cjk_on` are OFF by default and, off, every cast, engine, hash and picker answer is what it was."""
import json
import os
import re
import wave

import numpy as np
import pytest

from common import sound_choice
from engine import align, audio, plan as plan_mod, register, tts, voice_data, voice_data_extra, voices

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "speech")
PREVIEWS = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "public", "previews")


@pytest.fixture(autouse=True)
def _knobs_off(monkeypatch):
    monkeypatch.delenv("NARRATION_CJK", raising=False)
    monkeypatch.delenv("VOICE_LONGFORM", raising=False)
    voices.set_cjk(None)
    voices.set_longform(None)
    yield
    voices.set_cjk(None)
    voices.set_longform(None)


@pytest.fixture
def longform():
    voices.set_longform(True)
    yield
    voices.set_longform(None)


@pytest.fixture
def cjk():
    voices.set_cjk(True)
    yield
    voices.set_cjk(None)


# ----------------------------------------------------------------------------- the catalogue: what Polly offers (describe-voices, us-east-1, 4 Dec 2026)
def test_the_extra_voices_are_the_long_form_voices_and_the_japanese_neural_voices():
    got = {v["id"]: (v["locale"], v["gender"], v["engines"]) for v in voice_data_extra.VOICES}
    assert got == {"Danielle": ("en-US", "female", ["generative", "long-form", "neural"]), "Gregory": ("en-US", "male", ["long-form", "neural"]),
                   "Patrick": ("en-US", "male", ["long-form"]), "Ruth": ("en-US", "female", ["generative", "long-form", "neural"]),
                   "Alba": ("es-ES", "female", ["long-form"]), "Raul": ("es-ES", "male", ["long-form"]),
                   "Kazuha": ("ja-JP", "female", ["neural"]), "Takumi": ("ja-JP", "male", ["neural", "standard"]), "Tomoko": ("ja-JP", "female", ["neural"])}
    assert all(v.get("sample_s") and v.get("cpm") for v in voice_data_extra.VOICES)   # every extra voice measured once
    assert voices.INFO["Ruth"] is next(v for v in voice_data.VOICES if v["id"] == "Ruth")   # a voice in both keeps its generative record


def test_with_both_knobs_off_the_castable_catalogue_and_every_engine_are_as_before():
    assert {l: len(voices.names(l)) for l in voices.LANGUAGES} == {"en": 21, "es": 7, "fr": 8, "de": 6, "it": 3, "pt": 3, "nl": 2, "pl": 2, "fi": 1, "ko": 2, "ja": 0}
    assert all(voices.engine_of(v["id"]) == "generative" for v in voice_data.VOICES)
    assert voices.enabled() == ["en", "es"] and "ja" not in voices.READY and "ko" not in voices.READY
    for name in ("Gregory", "Patrick", "Alba", "Raul", "Kazuha", "raul"):
        assert voices.canonical(name) is None                      # not castable, not nameable while their knob is off
    assert voices.default_voice("es", "ES") == "Sergio" and voices.default_voice("en", "US") == "Ruth"
    plan = {"language": "es", "voices": {"narrator": "Sergio", "ana": "Lucia"}, "tts": {"provider": "polly", "voice": "Sergio", "engine": "generative"}}
    assert voices.engines_for(plan) == {} and not voices.uses_longform(plan)


def test_a_video_made_with_a_long_form_voice_keeps_it_when_the_knob_is_off_again():
    plan = {"language": "es", "region": "ES", "voices": {"narrator": "Alba"}, "tts": {"provider": "polly", "voice": "Alba", "engine": "generative", "engines": {"Alba": "long-form"}},
            "beats": [{"narration": "Hola."}]}
    before = json.dumps(plan, sort_keys=True)
    assert voices.settle(plan, variants=False)["repaired"] == 0 and json.dumps(plan, sort_keys=True) == before
    assert voices.beat_voice(plan, plan["beats"][0]) == "Alba" and voices.line_problems(plan) == []
    assert voices.safe_voice("Alba", "es") == "Alba" and voices.engine_of("Alba") == "long-form"   # a long-form-only voice can only be said with long-form


# ----------------------------------------------------------------------------- voice_longform_on: Studio voices, OPT-IN ONLY (lead decision of 4 Dec 2026)
LANG_REGIONS = [(l, r) for l in ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi", "ko") for r in (None, "US", "GB", "ES", "MX", "FR", "DE", "BR", "IN", "AU", "CA", "AT", "BE", "KR")]
WISHES = [{"gender": "male"}, {"gender": "female"}, {"accent": "Castilian"}, {"accent": "de España", "gender": "female"}, {"accent": "British"}, {"accent": "American", "gender": "male"},
          {"accent": "Mexican"}, {"gender": "male", "accent": "Spanish (Spain)"}]


def _casting():
    out = {}
    for lang, region in LANG_REGIONS:
        out[(lang, region, "default")] = voices.default_voice(lang, region)
        out[(lang, region, "second")] = voices.second_voice(lang, region)
        out[(lang, region, "names")] = tuple(voices.names(lang))
        for k, w in enumerate(WISHES):
            out[(lang, region, k)] = voices.resolve(dict(w), lang, region)
        out[(lang, region, "cast")] = voices.cast_voices({"narrator": {}, "ana": {"gender": "female"}, "luis": {"gender": "male"}}, lang, region)
    return out


def test_the_default_casting_is_identical_with_the_knob_on():
    off = _casting()
    voices.set_longform(True)
    try:
        on = _casting()
    finally:
        voices.set_longform(None)
    assert on == off                                                          # every default, second voice, wish and cast, for every language and region


def test_no_voice_changes_engine_and_a_plan_without_a_pick_never_speaks_long_form(longform):
    assert {v: voices.engine_of(v) for v in ("Ruth", "Danielle", "Matthew", "Lucia", "Sergio", "Lupe", "Amy")} == dict.fromkeys(("Ruth", "Danielle", "Matthew", "Lucia", "Sergio", "Lupe", "Amy"), "generative")
    assert {v: voices.engine_of(v) for v in ("Gregory", "Patrick", "Alba", "Raul")} == dict.fromkeys(("Gregory", "Patrick", "Alba", "Raul"), "long-form")
    for lang, region in LANG_REGIONS:
        cast, _ = voices.cast_voices({"narrator": {}, "ana": {"gender": "female"}, "luis": {"gender": "male"}}, lang, region)
        plan = {"language": lang, "voices": cast, "tts": {"provider": "polly", "voice": cast.get("narrator"), "engine": "generative"}}
        assert voices.engines_for(plan, "generative") == {} and not voices.uses_longform(plan), (lang, region, cast)
    assert all(not voices.is_studio(n) for lang in voices.LANGUAGES for n in voices.names(lang))


def test_a_studio_voice_speaks_only_when_it_is_named(longform):
    assert voices.canonical("Gregory") == "Gregory" and voices.canonical("alba") == "Alba"
    assert voices.resolve({"name": "Raul"}, "es", "MX") == ("Raul", "") and voices.resolve({"name": "Gregory"}, "en", "US") == ("Gregory", "")
    cast, notes = voices.cast_voices({"narrator": {"name": "Alba"}, "luis": {"gender": "male"}}, "es", "ES")
    assert cast["narrator"] == "Alba" and voices.is_studio(cast["narrator"]) and not voices.is_studio(cast["luis"]) and not notes
    plan = {"language": "es", "voices": cast, "tts": {"provider": "polly", "voice": "Alba", "engine": "generative"}}
    assert voices.engines_for(plan, "generative") == {"Alba": "long-form"}
    plan["tts"]["engines"] = voices.engines_for(plan, "generative")      # what the plan step records
    assert voices.uses_longform(plan)
    # a Castilian wish without a name gets the generative Spain voices, as before
    assert voices.resolve({"accent": "Castilian", "gender": "female"}, "es", "MX")[0] == "Lucia" and voices.resolve({"accent": "Castilian", "gender": "male"}, "es", "MX")[0] == "Sergio"
    assert voices.default_voice("es", "ES") == "Sergio" and voices.default_voice("en", "US") == "Ruth"


# ----------------------------------------------------------------------------- narration_cjk_on
def test_korean_and_japanese_are_narration_languages_only_with_their_knob(cjk, monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,fr")
    assert voices.enabled() == ["en", "es", "fr", "ko", "ja"]
    assert voices.names("ja") == ["Kazuha", "Takumi", "Tomoko"] and voices.names("ko") == ["Seoyeon", "Hyunduk"]
    assert voices.default_voice("ja", "JP") == "Kazuha" and voices.second_voice("ja", "JP") == "Takumi" and voices.second_voice("ko", "KR") == "Hyunduk"
    assert voices.engine_of("Kazuha") == "neural" and voices.engine_of("Seoyeon") == "generative"
    plan = {"language": "ja", "voices": {"narrator": "Kazuha"}, "tts": {"provider": "polly", "voice": "Kazuha"}}
    assert voices.engines_for(plan) == {"Kazuha": "neural"}
    wrong = {"language": "ja", "voices": {"narrator": "Ruth"}, "tts": {"provider": "polly"}, "beats": [{"narration": "こんにちは。"}]}
    assert voices.settle(wrong, emit=lambda *a, **k: None)["repaired"] == 1 and wrong["voices"]["narrator"] in ("Kazuha", "Tomoko")   # the wrong-language guard


def test_the_env_switch_turns_korean_and_japanese_on_for_scripts(monkeypatch):
    monkeypatch.setenv("NARRATION_CJK", "1")
    assert voices.cjk_on() and "ja" in voices.enabled()


# ----------------------------------------------------------------------------- synthesis: the engine of each voice, one request or several
class _Polly:
    def __init__(self):
        self.calls = []

    def synthesize_speech(self, **kw):
        self.calls.append(kw)
        n = int(24000 * 0.4)
        pcm = (np.sin(np.arange(n) / 9.0) * 8000).astype("<i2").tobytes()

        class _S:
            def read(self_inner):
                return pcm
        return {"AudioStream": _S()}


def _provider(engines=None):
    c = _Polly()
    return tts.PollyTTS(client=c, engine="generative", rate=16000, engines=engines), c


def test_each_voice_is_said_with_its_engine_and_the_cost_follows_it():
    p, c = _provider({"Gregory": "long-form"})
    p.synth("Hello there.", voice="Gregory")
    p.synth("Hola.", voice="Alba")        # not recorded (an edit picked it): Polly has it only in long-form
    p.synth("こんにちは。", voice="Kazuha")
    p.synth("Hi.", voice="Matthew")
    assert [x["Engine"] for x in c.calls] == ["long-form", "long-form", "neural", "generative"]
    assert p.cost_for("Gregory") == 0.0001 and p.cost_for("Kazuha") == 0.000016 and p.cost_for("Matthew") == 0.00003 == p.cost_per_char


def test_a_plan_without_engines_is_one_plain_request_as_before():
    p, c = _provider()
    p.synth("Every morning, about 300 trains leave the central station.", voice="Ruth")
    assert c.calls == [{"OutputFormat": "pcm", "SampleRate": "16000", "VoiceId": "Ruth", "Engine": "generative",
                        "Text": "Every morning, about 300 trains leave the central station.", "TextType": "text"}]
    assert tts.get_provider("polly", cfg={"engine": "generative", "rate": 24000}).engines == {}


def test_a_line_longer_than_one_request_is_said_whole_in_pieces():
    p, c = _provider({"Raul": "long-form"})
    text = " ".join(["El tren sale de la estación central cada mañana a las siete."] * 60)   # about 3,700 characters
    out = p.synth(text, voice="Raul")
    assert len(c.calls) == 2 and all(len(x["Text"]) <= audio.REQUEST_CHARS for x in c.calls) and "".join(x["Text"] for x in c.calls).replace(" ", "") == text.replace(" ", "")
    assert out.size > 2 * int(audio.SR * 0.3)


def test_the_request_splitter_cuts_at_sentence_ends_in_every_script():
    assert audio.split_for_request("Short.") == ["Short."]
    ja = "毎朝、列車が駅を出発します。" * 300
    parts = audio.split_for_request(ja)
    assert len(parts) >= 2 and all(len(x) <= audio.REQUEST_CHARS and x.endswith("。") for x in parts) and "".join(parts) == ja
    one = "a" * 7000                                                       # no break anywhere: cut hard, nothing lost
    assert "".join(audio.split_for_request(one)) == one and max(map(len, audio.split_for_request(one))) <= audio.REQUEST_CHARS


def test_the_audio_hash_and_the_retakes_change_only_for_a_voice_with_its_own_engine():
    beat = {"narration": "Hello there."}
    plan = {"language": "en", "voices": {"narrator": "Ruth"}, "tts": {"provider": "polly", "voice": "Ruth", "engine": "generative", "region": "us-east-1", "rate": 24000}}
    before = plan_mod.tts_hash(plan, beat)
    lf = json.loads(json.dumps(plan))
    lf["tts"]["engines"] = {"Ruth": "long-form"}
    assert plan_mod.tts_hash(lf, beat) != before
    other = json.loads(json.dumps(plan))
    other["tts"]["engines"] = {"Gregory": "long-form"}
    assert plan_mod.tts_hash(other, beat) == before                      # another voice's record changes nothing for Ruth
    assert register.applies(lf, beat) is False                           # long-form gives the same take each time: no retakes


# ----------------------------------------------------------------------------- the picker
def test_the_picker_offers_the_spain_voices_and_the_cjk_voices_only_with_their_knobs():
    off = {"voice_longform_on": False, "narration_cjk_on": False}
    assert [v[0] for v in sound_choice.offered("es", off)] == ["Lupe", "Carlos", "Sergio", "Lucia"]
    assert [v[0] for v in sound_choice.offered("en", off)] == ["Ruth", "Matthew", "Amy"]
    assert sound_choice.offered("ko", off) == () and sound_choice.offered("ja", off) == ()
    on = {"voice_longform_on": True, "narration_cjk_on": True}
    assert [v[0] for v in sound_choice.offered("es", on)] == ["Lupe", "Carlos", "Sergio", "Lucia", "Alba", "Raul"]   # the set of before, the Studio voices LAST
    assert [v[0] for v in sound_choice.offered("en", on)] == ["Ruth", "Matthew", "Amy", "Gregory"]
    for lang in ("en", "es"):
        assert sound_choice.offered(lang, on)[0] == sound_choice.offered(lang, off)[0] and not voices.is_studio(sound_choice.offered(lang, on)[0][0])   # the first (default) is never Studio
    assert [v[0] for v in sound_choice.offered("ja", on)] == ["Kazuha", "Takumi", "Tomoko"] and [v[0] for v in sound_choice.offered("ko", on)] == ["Seoyeon", "Hyunduk"]
    for lang in ("en", "es", "ko", "ja"):
        for vid, gender, locale in sound_choice.every_offered(lang):
            assert voices.INFO[vid]["gender"] == gender and voices.INFO[vid]["locale"] == locale and voices.INFO[vid]["language"] == lang


def test_capabilities_mark_the_studio_voices_with_their_price_and_label_korea_and_japan():
    cfg = {"sound_picker_on": True, "voice_longform_on": True, "narration_cjk_on": True}
    cap = sound_choice.capabilities("en", cfg)["voice"]["by_language"]
    assert [(v["id"], v.get("engine"), v.get("badge"), v.get("price_note")) for v in cap["en"]] == [
        ("Ruth", None, None, None), ("Matthew", None, None, None), ("Amy", None, None, None), ("Gregory", "long-form", "Studio quality", "Uses more credits")]
    assert [v["id"] for v in cap["es"] if v.get("engine")] == ["Alba", "Raul"]
    x10 = sound_choice.capabilities("es", {**cfg, "credit_scale": 10})["voice"]["by_language"]["es"][-1]   # the app's credit scale: the quote's own number
    assert x10["badge"] == "Calidad de estudio" and x10["price_note"] == "Usa más créditos" and x10["extra_credits_per_minute"] == 10
    from common import plans
    q = __import__("quote_api")
    c10 = plans.clean_config({**cfg, "credit_scale": 10})
    assert q.dub_ledger(q.longform_ref(1, "Raul", c10), 10) == x10["extra_credits_per_minute"]
    assert sound_choice.capabilities("ko", cfg)["voice"]["by_language"]["en"][-1]["badge"] == "스튜디오 품질"
    assert sound_choice.capabilities("ja", cfg)["voice"]["by_language"]["en"][-1]["price_note"] == "クレジットが多めにかかります"   # owner decision 4 Dec 2026: no credits-per-minute wording
    assert cap["ja"][0]["label"] == "Woman · Japan" and cap["ko"][1]["label"] == "Man · South Korea"
    off = sound_choice.capabilities("en", {"sound_picker_on": True})["voice"]["by_language"]
    assert "ko" not in off and "ja" not in off and all("engine" not in v and "badge" not in v for vs in off.values() for v in vs)


def test_a_request_may_name_a_voice_offered_now_or_before_but_not_one_behind_a_knob(longform):
    assert sound_choice.parse({"voice": "Matthew"}) == {"voice": "Matthew"}   # offered before the knob: an open app keeps working
    assert sound_choice.parse({"voice": "Gregory"}) == {"voice": "Gregory"}
    voices.set_longform(None)
    with pytest.raises(sound_choice.Invalid):
        sound_choice.parse({"voice": "Alba"})
    with pytest.raises(sound_choice.Invalid):
        sound_choice.parse({"voice": "Kazuha"})


def test_every_voice_any_knob_can_offer_has_its_bundled_preview_in_the_manifest():
    with open(os.path.join(PREVIEWS, "manifest.json"), encoding="utf-8") as f:
        man = json.load(f)
    files = {x["path"] for x in man["files"]}
    for lang in sound_choice.VOICES:
        for vid, _g, _l in sound_choice.every_offered(lang):
            path = sound_choice.VOICE_PREVIEW.format(language=lang, id=vid)
            assert path in files and os.path.getsize(os.path.join(PREVIEWS, path)) > 10_000, path
    assert {v["id"] for v in man["voices"]["ja"]} == {"Kazuha", "Takumi", "Tomoko"} and "カズハ" in man["voices"]["ja"][0]["text"]


# ----------------------------------------------------------------------------- word timing against Polly's speech marks (captured 4 Dec 2026, benign sentences)
def _fixture(name):
    meta = json.load(open(os.path.join(FIX, name + ".json"), encoding="utf-8"))
    with wave.open(os.path.join(FIX, name + ".wav"), "rb") as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    return meta, x, sr


def test_korean_words_are_placed_from_the_audio_within_a_tenth_of_a_second_on_average():
    meta, x, sr = _fixture("ko_seoyeon3")
    text, raw = meta["text"], meta["raw"]
    b = text.encode("utf-8")
    truth = {len(b[:m["start"]].decode("utf-8")): m["time"] / 1000.0 for m in raw if m["type"] == "word"}   # Polly's offsets are bytes
    toks = [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]
    words, conf = align.align_words(x, sr, text)
    err = np.array([abs(w[1] - truth[s]) for (s, _t), w in zip(toks, words) if s in truth])
    assert conf >= 0.9 and err.size >= 25 and err.mean() < 0.12 and err.max() < 0.4, (round(float(err.mean()), 3), round(float(err.max()), 3))


def test_the_measured_cjk_speaking_rates_are_the_ones_the_budget_uses():
    from engine import cjk_text
    assert cjk_text.CHARS_PER_S == {"ko": 5.24, "ja": 5.43}
    for name in ("ko_seoyeon3", "ja_kazuha3"):
        meta, x, sr = _fixture(name)
        secs = audio.trim_silence(x, sr).size / sr
        assert 4.5 < cjk_text.units(meta["text"]) / secs < 6.5        # the 8 kHz neural capture agrees with the 24 kHz measure (5.2 to 5.4)
