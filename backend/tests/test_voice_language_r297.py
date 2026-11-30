"""R297 (owner, 30 Nov 2026): a Spanish video of several speakers had lines that "sounded like an English speaker trying to speak Spanish".

The rule, in code (engine/voices.py, docs/VOICE_LANGUAGE_2026-11-30.md): a video has ONE spoken language, and for Spanish ONE variant (es-ES, es-MX or es-US),
decided once from the whole cast. Every line of every speaker is spoken by a Polly voice of that language; a line can never get a voice of another language, and a
guard that runs before any speech is made repairs a cast that breaks the rule (and counts it). Nothing here calls a model or Polly: the lines are invented, the
shape (a cast of three, English names and words inside Spanish sentences, an edit of one line, every look) is the shape of the failing videos.
"""
import copy

import pytest

from engine import edits, plan as plan_mod, plan_langs, presenter_policy as pp, tts, voices

@pytest.fixture(autouse=True)
def lock_on():
    """Most of this file is the knob-ON case (`speech_variant_lock`, off by default: owner decision of 30 Nov 2026). The default is tested in `test_by_default_nothing_changes_who_gets_which_voice`."""
    voices.set_variant_lock(True)
    yield
    voices.set_variant_lock(None)


# invented neutral lines in the SHAPE of the failing ones: Spanish sentences with an English event name, an English first name, an English word
LINES = [
    "Por si alguien lo duda, el Winter Garden es una feria con mercado y música.",
    "Hoy toca paseo con Sam por el parque de siempre.",
    "El tren sale a las nueve y llega a tiempo, como siempre.",
    "Después, un café con vistas y una foto para el álbum.",
    "Bajando las escaleras, Sam manda y los demás siguen.",
    "Al final, un respiro frente al lago y a casa.",
]


def _plan(cast, speakers, language="es", region=None, **extra):
    beats = [{"id": f"{i:08x}", "narration": LINES[i % len(LINES)], "speaker": speakers[i % len(speakers)], "scene": {"type": "title", "props": {"title": "T", "subtitle": ""}}} for i in range(6)]
    p = {"language": language, "voices": dict(cast), "tts": {"provider": "polly", "voice": "", "style": "s", "engine": "generative", "region": "us-east-1", "rate": 24000}, "beats": beats, **extra}
    if region:
        p["region"] = region
    return p


def _spoken_by(plan):
    return {b["speaker"]: voices.beat_voice(plan, b) for b in plan["beats"]}


# ----------------------------------------------------------------------------- the default: nothing changes
def test_by_default_nothing_changes_who_gets_which_voice():
    """The knob is off: a cast of three for a viewer in Spain is what it was (two es-ES voices and one borrowed es-US voice); only a voice of another LANGUAGE is ever repaired."""
    voices.set_variant_lock(False)
    cast, notes = voices.cast_voices({"ana": {"gender": "female"}, "luis": {"gender": "male"}, "marcos": {"gender": "male"}}, "es", "ES")
    assert cast == {"ana": "Lucia", "luis": "Sergio", "marcos": "Carlos"} and not notes and voices.reuse_rates(cast) == {}
    assert pp.cast_locale(["ines", "david", "owl"], "es", "GB") is None
    taken, got = [], {}
    for c in ("ines", "david", "owl"):
        got[c] = pp.voice_for(c, "es", taken, "GB", pp.cast_locale(["ines", "david", "owl"], "es", "GB"))
        taken.append(got[c])
    assert got == {"ines": "Lucia", "david": "Sergio", "owl": "Carlos"}                       # what the owner's two cartoon videos had
    p = _plan(got, list(got), region="GB")
    assert voices.settle(p)["repaired"] == 0 and p["voices"] == got and "voice_rate" not in p
    wrong = _plan({"ines": "Lucia", "david": "Matthew", "owl": "Carlos"}, ["ines", "david", "owl"], region="GB")
    assert voices.settle(wrong)["repaired"] == 1 and wrong["voices"]["ines"] == "Lucia" and wrong["voices"]["owl"] == "Carlos" and voices.language_of(wrong["voices"]["david"]) == "es"   # the language is always guarded
    edits.apply_ops(_plan({"ines": "Lucia", "david": "Carlos"}, ["ines", "david"], region="GB"), [{"op": "set_voice", "speaker": "david", "voice": "Sergio"}])   # no variant rule in an edit


def test_the_knob_is_off_by_default_and_reaches_the_plan_step():
    from common import plans

    assert plans.KNOBS["speech_variant_lock"][0] is False and plans.config()["speech_variant_lock"] is False
    plans.set_config({"speech_variant_lock": True})
    try:
        assert plans.config()["speech_variant_lock"] is True
    finally:
        plans.set_config(None)
    src = open(__import__("sf_launcher").__file__).read()
    assert 'options["variant_lock"] = True' in src and 'speech_variant_lock' in src


# ----------------------------------------------------------------------------- the real failing shape: a cast of three in Spain
def test_a_cast_of_three_in_spain_is_one_variant_with_a_voice_each():
    """What the owner's videos had: region GB (Spain Spanish), a woman and two men. Spain has one woman and one man in the generative engine, so the third speaker took
    Carlos from es-US: two variants in one video. Now the variant is chosen from the whole cast: the one with a voice for each of them."""
    loc = pp.cast_locale(["ines", "david", "owl"], "es", "GB")
    assert loc == "es-US"
    got = {c: pp.voice_for(c, "es", [], "GB", loc) for c in ("ines",)}
    taken, cast = [], {}
    for c in ("ines", "david", "owl"):
        cast[c] = pp.voice_for(c, "es", taken, "GB", loc)
        taken.append(cast[c])
    assert {voices.locale_of(v) for v in cast.values()} == {"es-US"} and len(set(cast.values())) == 3 and voices.CATALOG[cast["ines"]][2] == "female"
    assert got["ines"] == cast["ines"]
    assert [voices.language_of(v) for v in cast.values()] == ["es"] * 3


def test_a_cast_of_two_keeps_the_viewers_own_variant():
    assert pp.cast_locale(["ines", "david"], "es", "GB") == "es-ES" and pp.cast_locale(["ines", "david"], "es", "MX") == "es-US" and pp.cast_locale(["ines"], "es", None) == "es-US"
    assert voices.cast_voices({"narrator": {}}, "es", "GB")[0] == {"narrator": "Sergio"}
    cast, _ = voices.cast_voices({"ana": {"gender": "female"}, "luis": {"gender": "male"}}, "es", "GB")
    assert cast == {"ana": "Lucia", "luis": "Sergio"}


def test_a_brief_cast_of_three_in_spain_is_one_variant_too():
    cast, notes = voices.cast_voices({"ana": {"gender": "female"}, "luis": {"gender": "male"}, "marcos": {"gender": "male"}}, "es", "ES")
    assert {voices.locale_of(v) for v in cast.values()} == {"es-US"} and len(set(cast.values())) == 3 and not notes


def test_the_variant_the_brief_asks_for_wins_and_a_short_variant_reuses_a_voice_with_its_own_rate():
    cast, notes = voices.cast_voices({"a": {"gender": "female", "accent": "Castilian"}, "b": {"gender": "male"}, "c": {"gender": "male"}}, "es", "MX")
    assert {voices.locale_of(v) for v in cast.values()} == {"es-ES"}                       # asked for Spain: kept, with two voices for three speakers
    assert cast == {"a": "Lucia", "b": "Sergio", "c": "Sergio"} and any("speaks for more than one character" in n for n in notes)
    assert voices.reuse_rates(cast) == {"c": voices.REUSE_RATES[0]} and voices.reuse_rates({"a": "Lupe", "b": "Carlos"}) == {}
    four, _ = voices.cast_voices({k: {"gender": g} for k, g in zip("abcd", ("female", "male", "male", "female"))}, "es", "ES")
    assert {voices.locale_of(v) for v in four.values()} == {"es-US"} and len(set(four.values())) == 3 and list(voices.reuse_rates(four).values()) == [voices.REUSE_RATES[0]]


def test_names_from_several_variants_decide_nothing_the_cast_decides():
    cast, _ = voices.cast_voices({"a": "Mia", "b": "Lucia", "c": "Lupe"}, "es", "GB")
    assert len({voices.locale_of(v) for v in cast.values()}) == 1 and all(voices.language_of(v) == "es" for v in cast.values())


# ----------------------------------------------------------------------------- a speaker whose first choice has no voice in the language
@pytest.mark.parametrize("wish", ["Ruth", "Matthew", {"name": "Amy"}, {"name": "Brian"}, {"accent": "British", "gender": "female"}, {"accent": "American", "gender": "male"}])
def test_a_speaker_whose_first_choice_is_english_only_gets_a_spanish_voice_of_the_same_gender(wish):
    cast, _ = voices.cast_voices({"ana": {"gender": "female"}, "luis": wish}, "es", "GB")
    assert all(voices.language_of(v) == "es" for v in cast.values()) and len({voices.locale_of(v) for v in cast.values()}) == 1
    if wish in ("Matthew", {"name": "Brian"}, {"accent": "American", "gender": "male"}):
        assert voices.CATALOG[cast["luis"]][2] == "male"
    if wish in ("Ruth", {"name": "Amy"}):
        assert voices.CATALOG[cast["luis"]][2] == "female" or cast["luis"] != cast["ana"]


# ----------------------------------------------------------------------------- the guard: any plan whose cast breaks the rule is repaired before any speech
def test_the_guard_repairs_a_voice_of_another_language_and_counts_it():
    p = _plan({"ines": "Lucia", "david": "Matthew", "owl": "Sergio"}, ["ines", "david", "owl"], region="GB")
    assert any("Matthew" in x for x in voices.line_problems(p))                              # the stored plan is wrong: the check says which lines
    events = []
    res = voices.settle(p, emit=lambda name, **f: events.append((name, f)))
    assert res["repaired"] == 1 and res["lines"] == 2 and p["voice_guard"] == {"repaired": 1, "lines": 2}
    assert events == [("VoiceLanguageRepaired", {"speakers": 1, "lines": 2})]
    assert voices.line_problems(p) == [] and {voices.language_of(v) for v in p["voices"].values()} == {"es"}
    assert len({voices.locale_of(v) for v in p["voices"].values()}) == 1 and p["voices"]["david"] != "Matthew"
    again = copy.deepcopy(p)
    assert voices.settle(again, emit=lambda *a, **k: events.append("again"))["repaired"] == 0 and again == p and events[-1][0] == "VoiceLanguageRepaired"   # a clean plan is left as it was


def test_the_guard_leaves_every_other_plan_byte_for_byte_alone():
    for lang, cast in (("en", {"narrator": "Ruth"}), ("es", {"narrator": "Lupe"}), ("es", {"ines": "Lucia", "david": "Sergio"})):
        p = _plan(cast, list(cast), language=lang, region="GB")
        before = copy.deepcopy(p)
        assert voices.settle(p)["repaired"] == 0 and p == before


def test_a_wrong_cast_is_repaired_the_same_way_whatever_the_order_of_the_calls():
    p = _plan({"ines": "Joanna", "david": "Matthew", "owl": "Brian"}, ["ines", "david", "owl"], region="GB")
    unsettled = _spoken_by(p)                      # `beat_voice` repairs on its own: the speech can never use an English voice, even if nobody ran the guard
    assert {voices.language_of(v) for v in unsettled.values()} == {"es"} and voices.CATALOG[unsettled["ines"]][2] == "female"
    voices.settle(p, variants=False)
    assert _spoken_by(p) == unsettled              # and it is the same voice the guard writes: a speaker keeps ONE voice in every line, in the hash and in the speech
    assert all(plan_mod.tts_hash(p, b) == plan_mod.tts_hash(copy.deepcopy(p), b) for b in p["beats"])


def test_no_voice_at_all_is_never_pollys_english_fallback():
    p = _plan({}, ["ines"], region="GB")
    p["voices"] = {}
    assert {voices.language_of(voices.beat_voice(p, b)) for b in p["beats"]} == {"es"}      # an empty voice used to reach Polly, which answers with Ruth (en-US)
    p_en = _plan({}, ["ines"], language="en")
    p_en["voices"] = {}
    assert voices.beat_voice(p_en, p_en["beats"][0]) == ""                               # English: unchanged (Polly's own default is the English one, and old plans keep their hashes)


def test_english_words_in_a_spanish_line_never_change_the_voice():
    p = _plan({"ines": "Lupe", "david": "Carlos"}, ["ines", "david"])
    for b in p["beats"]:
        assert voices.beat_language(p, b) == "es" and voices.language_of(voices.beat_voice(p, b)) == "es"
    assert "Winter Garden" in p["beats"][0]["narration"] and voices.beat_voice(p, p["beats"][0]) == "Lupe"


def test_the_line_is_sent_as_plain_text_with_no_lang_tag_and_a_shared_voice_only_adds_a_rate():
    """Polly: `<lang>` on the generative engine works around FULL SENTENCES only (a name inside a sentence cannot be marked), and without it every word is read by the voice's
    own language. So no `<lang>` is ever written; a shared voice gets one sentence-level `<prosody rate>`."""
    sent = []

    class Client:
        def synthesize_speech(self, **kw):
            sent.append(kw)

            class R:
                def __getitem__(s, k):
                    class S:
                        def read(s):
                            return b""
                    return S()
            return R()
    t = tts.PollyTTS(client=Client(), engine="generative", rate=24000)
    with pytest.raises(tts.TTSError):   # the fake gives no audio: only the request is looked at
        t.synth('Hola, el Winter Garden & "Sam".', voice="Sergio")
    with pytest.raises(tts.TTSError):
        t.synth("Hola, el Winter Garden.", voice="Sergio", rate="85%")
    assert sent[0]["TextType"] == "text" and sent[0]["Text"] == 'Hola, el Winter Garden & "Sam".' and sent[0]["VoiceId"] == "Sergio"
    assert sent[1]["TextType"] == "ssml" and sent[1]["Text"] == '<speak><prosody rate="85%">Hola, el Winter Garden.</prosody></speak>'
    assert all("<lang" not in str(k) for k in sent)
    assert tts.PollyTTS.ssml("a < b & c", "115%") == '<speak><prosody rate="115%">a &lt; b &amp; c</prosody></speak>'


def test_a_shared_voice_changes_the_audio_key_and_nothing_else_does():
    p = _plan({"a": "Lucia", "b": "Sergio", "c": "Sergio"}, ["a", "b", "c"], region="ES")
    b = p["beats"][2]
    h0 = plan_mod.tts_hash(p, b)
    p["voice_rate"] = voices.reuse_rates(p["voices"])
    assert voices.beat_rate(p, b) == "85%" and voices.beat_rate(p, p["beats"][1]) == "" and plan_mod.tts_hash(p, b) != h0 and plan_mod.tts_hash(p, p["beats"][1]) == plan_mod.tts_hash(_plan(p["voices"], ["a", "b", "c"]), p["beats"][1])


# ----------------------------------------------------------------------------- the polyglot road keeps one variant per language
def test_a_polyglot_cast_is_one_variant_per_language():
    p = _plan({"ines": "Ruth", "david": "Ruth", "owl": "Ruth"}, ["ines", "david", "owl"], region="GB", polyglot={"speakers": {"ines": "es", "david": "es", "owl": "es"}, "translate": False})
    plan_langs.recast(p)
    assert {voices.locale_of(v) for v in p["voices"].values()} == {"es-US"} and len(set(p["voices"].values())) == 3 and plan_langs.audit(p)["ok"]


# ----------------------------------------------------------------------------- every look and road
def test_the_cartoon_conversation_of_the_failing_videos_is_one_variant_in_the_plan(monkeypatch):
    from engine import art_direction as ad
    from tests.test_art_direction import _any_ground, beat

    _any_ground(monkeypatch)
    plan = {"title": "Un paseo", "language": "es", "region": "GB", "voices": {"narrator": "Lucia", "ines": "Lucia", "david": "Sergio"}, "beats": [
        beat("presenter", {"heading": "Hola"}, speaker="ines"), beat("presenter", {"talk": True}, speaker="david"), beat("presenter", {"talk": True}, speaker="ines"),
        beat("presenter", {"talk": True}, speaker="david"), beat("presenter", {"talk": True}, speaker="ines"), beat("presenter", {"heading": "Adiós"}, speaker="david")]}
    ad.enforce(plan, ad.Direction("conversation", by="you", chosen="cartoon", cast=["ines", "david", "owl"]), backdrops=["lake_dawn"])
    assert list(plan["voices"]) == ["ines", "david", "owl"] and {voices.locale_of(v) for v in plan["voices"].values()} == {"es-US"} and len(set(plan["voices"].values())) == 3
    assert voices.settle(plan)["repaired"] == 0 and voices.line_problems(plan) == [] and "voice_rate" not in plan


def test_the_presenter_road_picks_the_variant_from_its_characters():
    pol = pp.Policy(True, "asked", character="owl", asked=True, language="es")
    p = {"language": "es", "region": "GB", "voices": {"ines": "Lucia", "david": "Sergio"}, "beats": [{"id": "b0", "narration": LINES[0], "speaker": "ines", "scene": {"type": "title", "props": {}}},
                                                                                              {"id": "b1", "narration": LINES[1], "speaker": "david", "scene": {"type": "title", "props": {}}}]}
    pp.enforce(p, pol, sanitize=lambda props: props)
    assert {voices.language_of(v) for v in p["voices"].values()} == {"es"} and len({voices.locale_of(v) for v in p["voices"].values()}) == 1


def test_a_narrator_only_video_in_any_language_has_a_voice_of_its_language():
    for lang in voices.READY:
        for region in (None, "GB", "MX", "ES", "FR", "DE"):
            c = voices.cast_voices({"narrator": {}}, lang, region)[0]
            assert voices.language_of(c["narrator"]) == lang


# ----------------------------------------------------------------------------- an edit of one line keeps the speaker's voice and the video's language
def test_an_edit_of_one_line_keeps_the_speakers_voice_and_the_language():
    p = _plan({"ines": "Lupe", "david": "Carlos", "owl": "Pedro"}, ["ines", "david", "owl"], region="GB")
    before = _spoken_by(p)
    ids = [b["id"] for b in p["beats"]]
    new, touched = edits.apply_ops(p, [{"op": "set_narration", "id": ids[1], "text": "Cambio esta frase, con un nombre inglés como Sam y Winter Garden dentro."}])
    assert touched == [ids[1]] and _spoken_by(new) == before and new["voices"] == p["voices"] and voices.line_problems(new) == []
    h = plan_mod.tts_hash(p, p["beats"][0])
    assert plan_mod.tts_hash(new, new["beats"][0]) == h                                      # the untouched lines keep their audio


def test_an_edit_that_asks_for_a_voice_of_another_variant_or_language_is_refused():
    p = _plan({"ines": "Lupe", "david": "Carlos"}, ["ines", "david"], region="GB")
    for bad in ({"op": "set_voice", "speaker": "david", "voice": "Matthew"}, {"op": "set_voice", "speaker": "david", "voice": "Sergio"}, {"op": "set_voice", "speaker": "david", "voice": "Andres"}):
        with pytest.raises(edits.EditError):
            edits.apply_ops(p, [bad])
    new, _ = edits.apply_ops(p, [{"op": "set_voice", "speaker": "david", "voice": "Pedro"}])
    assert new["voices"]["david"] == "Pedro"
    solo = _plan({"narrator": "Sergio"}, ["narrator"], region="GB")
    assert edits.apply_ops(solo, [{"op": "set_voice", "voice": "Mia"}])[0]["voices"] == {"narrator": "Mia"}      # one speaker: the whole video changes variant, which is allowed


def test_an_edit_of_an_old_video_that_mixed_variants_keeps_every_voice():
    old = _plan({"ines": "Lucia", "david": "Sergio", "owl": "Carlos"}, ["ines", "david", "owl"], region="GB")   # the owner's videos: es-ES, es-ES and es-US
    ids = [b["id"] for b in old["beats"]]
    new, _ = edits.apply_ops(old, [{"op": "set_narration", "id": ids[2], "text": "Otra frase de prueba para el búho, con Sam dentro."}])
    assert new["voices"] == old["voices"] and "voice_guard" not in new


# ----------------------------------------------------------------------------- the video's ONE language
def test_every_line_of_a_plan_is_spoken_in_the_plans_one_language_even_when_a_line_is_mostly_english():
    p = _plan({"ines": "Lupe", "david": "Carlos"}, ["ines", "david"])
    p["beats"][0]["narration"] = "Winter Garden, Winter Garden y otra vez Winter Garden."
    assert {voices.language_of(voices.beat_voice(p, b)) for b in p["beats"]} == {"es"}
    assert voices.beat_language(p, p["beats"][0]) == "es"


@pytest.mark.parametrize("lang", ["fr", "de", "it", "pt", "nl", "pl", "fi"])
def test_the_other_languages_are_guarded_too(lang):
    p = _plan({"ines": "Ruth", "david": "Matthew"}, ["ines", "david"], language=lang, region="GB")
    voices.settle(p)
    assert {voices.language_of(v) for v in p["voices"].values()} == {lang} and voices.line_problems(p) == []


# ----------------------------------------------------------------------------- the speech step itself: what the provider is asked for
def test_the_speech_step_asks_the_provider_for_a_spanish_voice_and_the_shared_rate_even_when_the_cast_is_wrong(monkeypatch):
    import numpy as np
    from engine import awsio, costs
    from engine.handlers import beat_handler as bh

    asked = []

    class Fake:
        name = "fake"

        def synth(self, text, voice="", style="", rate=""):
            asked.append((voice, rate))
            return (0.1 * np.sin(np.linspace(0, 400, 24000)).astype(np.float32))

    store = {}
    monkeypatch.setattr(bh, "_provider", lambda cfg: Fake())
    monkeypatch.setattr(awsio, "head", lambda k: None)
    monkeypatch.setattr(awsio, "put_bytes_meta", lambda k, d, ct, md: store.__setitem__(k, d))
    monkeypatch.setattr(awsio, "put_json", lambda k, o: store.__setitem__(k, o))
    monkeypatch.setattr(costs, "add_cost", lambda *a, **k: None)
    p = _plan({"ines": "Lucia", "david": "Matthew", "owl": "Sergio"}, ["ines", "david", "owl"], region="GB")   # a cast that breaks the rule, never settled
    p["tts"]["engine"] = "neural"
    p["voice_rate"] = {"owl": voices.REUSE_RATES[0]}
    for b in p["beats"][:3]:
        out = bh.make_audio(p, b, "vid1", "cost_usd")
        assert voices.language_of(out["voice"]) == "es"
    assert [v for v, _ in asked][0] == "Lucia" and voices.language_of(asked[1][0]) == "es" and asked[1][0] != "Matthew" and asked[2] == ("Sergio", "85%") and asked[0][1] == "" and asked[1][1] == ""


def test_the_build_runs_the_guard_before_any_speech():
    from engine.handlers import plan_handler

    src = open(plan_handler.__file__).read()
    assert src.index("voices.settle(plan)") < src.index('plan["tts"].update({"engine"') and src.index('plan["tts"] = {"provider"') < src.index("voices.settle(plan)")
