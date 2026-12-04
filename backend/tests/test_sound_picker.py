"""R476 / R477 (delivery plan W2.1, W2.2; docs/VOICE_MUSIC_PICKER.md): the Voice picker and the Music picker of Create.
The picker data per language, the moods derived from the library's tags, the typed fields, the capabilities answer, a forced voice and a forced track honoured by the plan
step, a wrong-language voice corrected, form > words in the Creative Brief, the delivery record lines, and a bundled preview for everything that is offered.
Deterministic: no model, no AWS spend (moto), no network, no Polly."""
import hashlib
import json
import os

import pytest

from common import creative_brief, delivery, i18n, music_choice, plans, sound_choice
from engine import awsio, voices
from engine.handlers import plan_handler
from tests.test_engine_e2e import env, start_video   # noqa: F401  (the Plan step against moto, the model stubbed)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PREVIEWS = os.path.join(ROOT, "frontend", "public", "previews")
CATALOG = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "v3_prompts", "music_catalog.json"), encoding="utf8"))["tracks"]
NINE = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi")


# ---------------------------------------------------------------------------------------------- picker data per language
def test_the_nine_narration_languages_are_all_decided_and_the_gaps_are_the_known_ones():
    assert tuple(voices.READY) == NINE and set(sound_choice.VOICES) == set(NINE) | {"ko", "ja"}   # Korean and Japanese (4 Dec 2026) are offered only with the knob narration_cjk_on
    with_picker = [lang for lang in NINE if sound_choice.offered(lang)]
    assert with_picker == ["en", "es", "fr", "de", "it", "pt", "nl", "pl"]
    assert sound_choice.offered("fi") == () and len(voices.names("fi")) == 1                     # Finnish: one generative voice, so the row stays "Chosen for you"
    for lang in with_picker:
        assert 2 <= len(sound_choice.offered(lang)) <= (4 if lang == "es" else 3)   # Spanish: + Lucia since 4 Dec 2026 (owner: more Spain voices)


@pytest.mark.parametrize("lang", NINE)
def test_every_offered_voice_is_a_catalogue_voice_of_that_language_with_the_same_gender_and_accent(lang):
    ids = [v[0] for v in sound_choice.VOICES[lang]]
    assert len(set(ids)) == len(ids)
    for vid, gender, locale in sound_choice.VOICES[lang]:
        assert voices.canonical(vid, lang) == vid, f"{vid} is not a {lang} voice of the catalogue"
        assert voices.INFO[vid]["gender"] == gender and voices.INFO[vid]["locale"] == locale
        assert "generative" in voices.INFO[vid]["engines"]                                      # the engine the product speaks with


@pytest.mark.parametrize("lang", [x for x in NINE if x != "fi"])
def test_the_offered_set_is_balanced_and_starts_with_the_default_voice(lang):
    offered = sound_choice.offered(lang)
    assert offered[0][0] == voices.default_voice(lang)                                           # "Chosen for you" for most viewers is the first voice in the list
    genders_there_are = {voices.INFO[n]["gender"] for n in voices.names(lang)}
    assert {g for _, g, _ in offered} == genders_there_are                                       # a man and a woman wherever Polly has both (Dutch and Polish have women only)
    lively = [n for n, _, _ in offered if voices.lively(n)]
    assert lively or not any(voices.lively(n) for n in voices.names(lang))                       # a lively voice is offered wherever the language has one


def test_dutch_and_polish_are_offered_with_women_only_because_that_is_all_there_is():
    for lang in ("nl", "pl"):
        assert {voices.INFO[n]["gender"] for n in voices.names(lang)} == {"female"} and len(sound_choice.offered(lang)) == 2


def test_each_offered_language_has_a_short_sample_that_says_the_voice_name():
    for lang in NINE:
        if not sound_choice.offered(lang):
            assert lang not in sound_choice.SAMPLE_TEXT                                          # nothing is made (or paid) for a language without a picker
            continue
        text = sound_choice.SAMPLE_TEXT[lang]
        assert "{name}" in text and 50 <= len(text.format(name="Gabrielle")) <= 110


# ---------------------------------------------------------------------------------------------- moods from the library's own tags
def test_every_tag_of_the_library_belongs_to_exactly_one_mood():
    seen = [tag for tags in sound_choice.MOOD_TAGS.values() for tag in tags]
    assert len(seen) == len(set(seen))
    used = {str(m).lower() for t in CATALOG for m in t.get("mood") or []}
    assert used <= set(seen), f"library tags with no mood: {sorted(used - set(seen))}"
    assert set(seen) <= used, f"mood tags the library does not use: {sorted(set(seen) - used)}"   # the table is derived from the library, not invented


def test_the_picker_tracks_are_the_library_and_every_track_has_one_mood():
    assert [t["id"] for t in sound_choice.TRACKS] == [t["id"] for t in CATALOG] and len(sound_choice.TRACKS) == 40
    for t, lib in zip(sound_choice.TRACKS, CATALOG):
        assert t["title"] == lib["title"] and t["mood"] == sound_choice.mood_of(lib) and t["mood"] in sound_choice.MOODS
    counts = {m: sum(t["mood"] == m for t in sound_choice.TRACKS) for m in sound_choice.MOODS}
    assert counts == {"calm": 7, "warm": 7, "upbeat": 9, "inspiring": 5, "dramatic": 7, "modern": 5}
    assert sound_choice.mood_of({"mood": ["unheard-of"]}) is None and sound_choice.mood_of({}) is None


# ---------------------------------------------------------------------------------------------- previews: one bundled file for everything offered
def test_every_offered_voice_and_every_track_has_a_bundled_preview_and_the_manifest_says_the_same():
    man = json.load(open(os.path.join(PREVIEWS, "manifest.json"), encoding="utf8"))
    files = {f["path"]: f for f in man["files"]}
    need = [sound_choice.VOICE_PREVIEW.format(language=lang, id=v[0]) for lang in sound_choice.VOICES for v in sound_choice.every_offered(lang)] + [sound_choice.MUSIC_PREVIEW.format(id=t["id"]) for t in sound_choice.TRACKS]
    assert len(need) == 30 + 40 and sorted(need) == sorted(files)                                # nothing missing, nothing left over (4 Dec 2026: + Lucia, Gregory, Alba, Raul, 2 Korean, 3 Japanese)
    for path in need:
        raw = open(os.path.join(PREVIEWS, path), "rb").read()
        assert raw[:3] == b"ID3" or raw[0] == 0xFF, path                                         # an MP3
        assert 8_000 < len(raw) < 120_000, (path, len(raw))                                      # short: a few seconds of speech, ten of music
        assert hashlib.sha256(raw).hexdigest()[:16] == files[path]["sha256"] and files[path]["bytes"] == len(raw)
    assert man["total_bytes"] < 5_000_000                                                        # small enough to ship inside the apps
    assert {lang: [v["id"] for v in vs] for lang, vs in man["voices"].items()} == {lang: [v[0] for v in sound_choice.every_offered(lang)] for lang in sound_choice.VOICES if sound_choice.every_offered(lang)}
    assert [t["id"] for t in man["tracks"]] == [t["id"] for t in sound_choice.TRACKS] and man["moods"] == list(sound_choice.MOODS)


# ---------------------------------------------------------------------------------------------- the typed fields
def test_parse_auto_and_absent_store_nothing_and_a_choice_is_stored():
    assert sound_choice.parse({}) == {} and sound_choice.parse({"voice": "auto", "music_mood": "auto", "music_track": "auto"}) == {}
    assert sound_choice.parse({"voice": None, "music_mood": None, "music_track": None}) == {}
    assert sound_choice.parse({"voice": "Matthew", "music_mood": "calm", "music_track": "jazz-cafe"}) == {"voice": "Matthew", "music_mood": "calm", "music_track": "jazz-cafe"}


def test_music_off_wins_over_a_mood_or_a_track():
    assert sound_choice.parse({"music": "off", "music_mood": "calm", "music_track": "jazz-cafe", "voice": "Amy"}) == {"voice": "Amy"}
    assert sound_choice.chosen({"music": "off", "music_track": "jazz-cafe"}) == {}


@pytest.mark.parametrize("field,bad,says", [("voice", "Suvi", "'voice' must be 'auto' or one of: Ruth"), ("voice", "ruth", "'voice'"), ("voice", "Joanna", "'voice'"), ("voice", 3, "'voice'"),
                                             ("music_mood", "sad", "'music_mood' must be 'auto' or one of: calm, warm"), ("music_mood", ["calm"], "'music_mood'"),
                                             ("music_track", "no-such-track", "'music_track'"), ("music_track", "../x", "'music_track'"), ("music_track", True, "'music_track'")])
def test_a_bad_value_is_refused_with_what_is_allowed(field, bad, says):
    with pytest.raises(sound_choice.Invalid, match=says):
        sound_choice.parse({field: bad})


def test_the_launcher_validates_the_fields_and_a_draft_keeps_them():
    import sf_launcher
    import video_retry
    base = {"prompt": "How do rainbows form in the sky?"}
    got = sf_launcher.validate_options({**base, "voice": "Matthew", "music_track": "jazz-cafe"})
    assert got["voice"] == "Matthew" and got["music_track"] == "jazz-cafe"
    plain = sf_launcher.validate_options({**base, "voice": "auto", "music_mood": "auto"})
    assert not {"voice", "music_mood", "music_track"} & set(plain)                               # a request that chooses nothing is stored as before
    off = sf_launcher.validate_options({**base, "music": "off", "music_mood": "calm"})
    assert off["music"] == "off" and "music_mood" not in off
    with pytest.raises(sf_launcher.BadRequest, match="'voice' must be 'auto' or one of"):
        sf_launcher.validate_options({**base, "voice": "Darth"})
    assert {"voice", "music_mood", "music_track"} <= set(video_retry.DRAFT_OPTIONS)


# ---------------------------------------------------------------------------------------------- capabilities
def test_capabilities_list_the_voices_by_language_the_moods_and_the_tracks_with_their_previews():
    body = music_choice.capabilities("en", {})
    v, m = body["voice"], body["music"]
    assert v["chosen_for_you"] is True and v["options"] == []                                    # older apps keep reading "chosen for you"
    assert v["param"] == "voice" and v["default"] == "auto" and v["auto_label"] == "Chosen for you"
    assert list(v["by_language"]) == ["en", "es", "fr", "de", "it", "pt", "nl", "pl"] and "fi" not in v["by_language"]
    assert v["by_language"]["en"] == [
        {"id": "Ruth", "name": "Ruth", "gender": "female", "locale": "en-US", "label": "Woman · United States", "preview": "voice/en/Ruth.mp3"},
        {"id": "Matthew", "name": "Matthew", "gender": "male", "locale": "en-US", "label": "Man · United States", "preview": "voice/en/Matthew.mp3"},
        {"id": "Amy", "name": "Amy", "gender": "female", "locale": "en-GB", "label": "Woman · United Kingdom", "preview": "voice/en/Amy.mp3"}]
    assert [o["id"] for o in m["options"]] == ["auto", "off"]                                    # Auto / Off stays
    assert [o["id"] for o in m["moods"]["options"]] == ["auto", "calm", "warm", "upbeat", "inspiring", "dramatic", "modern"] and m["moods"]["param"] == "music_mood"
    assert len(m["tracks"]["options"]) == 40 and m["tracks"]["param"] == "music_track"
    assert {"id": "jazz-cafe", "title": "Jazz cafe", "mood": "warm", "preview": "music/jazz-cafe.mp3"} in m["tracks"]["options"]


def test_capabilities_are_in_spanish_too_and_no_key_is_missing():
    es = music_choice.capabilities("es", {})
    assert es["voice"]["by_language"]["es"][2]["label"] == "Hombre · España" and es["voice"]["auto_label"] == "Elegida por nosotros"
    assert [o["label"] for o in es["music"]["moods"]["options"]] == ["Cualquiera", "Tranquila", "Cálida", "Alegre", "Inspiradora", "Dramática", "Moderna"]
    for loc in i18n.LOCALES:
        text = json.dumps(music_choice.capabilities(loc, {}), ensure_ascii=False)
        assert "cap." not in text                                                                # an untranslated key would show as its own name


def test_the_knob_off_hides_the_pickers_and_keeps_the_rows():
    assert plans.clean_config({})[sound_choice.KNOB] is True and plans.clean_config({"sound_picker_on": False})[sound_choice.KNOB] is False   # on by default, one switch to hide
    assert sound_choice.enabled({}) and sound_choice.enabled(plans.clean_config({})) and not sound_choice.enabled({"sound_picker_on": False})
    off = music_choice.capabilities("en", {"sound_picker_on": False})
    assert "by_language" not in off["voice"] and off["voice"]["chosen_for_you"] is True and off["voice"]["options"] == []
    assert "moods" not in off["music"] and "tracks" not in off["music"] and [o["id"] for o in off["music"]["options"]] == ["auto", "off"]


# ---------------------------------------------------------------------------------------------- the library the music choice sees
def test_a_mood_narrows_the_library_and_a_track_plays_without_a_music_call():
    assert sound_choice.narrow(CATALOG, {}) == {"catalog": CATALOG, "track": None, "missed": None}             # nothing chosen: the library as it is
    calm = sound_choice.narrow(CATALOG, {"music_mood": "calm"})
    assert calm["track"] is None and len(calm["catalog"]) == 7 and all(sound_choice.mood_of(t) == "calm" for t in calm["catalog"])
    forced = sound_choice.narrow(CATALOG, {"music_track": "jazz-cafe", "music_mood": "calm"})                   # the track wins over a mood sent with it
    assert forced == {"catalog": [], "track": "jazz-cafe", "missed": None}                                      # an empty catalogue: the director makes no music call
    assert sound_choice.narrow(CATALOG, {"music": "off", "music_track": "jazz-cafe"})["track"] is None


def test_a_track_or_a_mood_that_is_gone_from_the_library_falls_back_and_says_so():
    without = [t for t in CATALOG if t["id"] != "jazz-cafe"]
    gone = sound_choice.narrow(without, {"music_track": "jazz-cafe"})
    assert gone["missed"] == "track" and gone["track"] is None and all(sound_choice.mood_of(t) == "warm" for t in gone["catalog"])   # the same mood stands in
    only_calm = [t for t in CATALOG if sound_choice.mood_of(t) == "calm"]
    none = sound_choice.narrow(only_calm, {"music_mood": "dramatic"})
    assert none["missed"] == "mood" and none["catalog"] == only_calm
    assert sound_choice.narrow([], {"music_track": "jazz-cafe"}) == {"catalog": [], "track": None, "missed": None}                  # no library: no music, as before


def test_settle_music_writes_the_forced_track_and_records_what_was_asked():
    plan = {"music": {"track": "tense-pulse", "changes": [{"beat": 3, "track": "calm-pad-dawn"}]}}
    picked = sound_choice.narrow(CATALOG, {"music_track": "jazz-cafe"})
    sound_choice.settle_music(plan, {"music_track": "jazz-cafe"}, picked, CATALOG)
    assert plan["music"] == {"track": "jazz-cafe"} and plan["music_choice"] == {"music_track": "jazz-cafe", "track": "jazz-cafe", "status": "applied"}
    with_grid = [{**t, **({"beats": [0.5, 1.0, 1.5], "downbeats": [0.5]} if t["id"] == "funk-groove" else {})} for t in CATALOG]
    plan = {}
    sound_choice.settle_music(plan, {"music_track": "funk-groove"}, sound_choice.narrow(with_grid, {"music_track": "funk-groove"}), with_grid)
    assert plan["music"] == {"track": "funk-groove", "grid": {"beats": [0.5, 1.0, 1.5], "downbeats": [0.5]}}   # the dynamic mode can loop on the beat
    plan = {"music": {"track": "calm-pad-dawn"}}
    sound_choice.settle_music(plan, {"music_mood": "calm"}, sound_choice.narrow(CATALOG, {"music_mood": "calm"}), CATALOG)
    assert plan["music_choice"] == {"music_mood": "calm", "track": "calm-pad-dawn", "status": "applied"}
    plan = {}
    sound_choice.settle_music(plan, {"music_track": "jazz-cafe"}, {"catalog": [], "track": None, "missed": "track"}, [])
    assert plan["music_choice"]["status"] == "adapted" and plan["music_choice"]["reason"] == "music_track_unavailable" and "music" not in plan
    untouched = {"music": {"track": "tense-pulse"}}
    sound_choice.settle_music(untouched, {}, sound_choice.narrow(CATALOG, {}), CATALOG)
    assert untouched == {"music": {"track": "tense-pulse"}}                                      # nothing chosen: nothing is written


# ---------------------------------------------------------------------------------------------- the voice
def _settle(plan, options, language="en", region=None):
    rec = sound_choice.settle_voice(plan, options, language, safe_voice=lambda v, lang, taken: voices.safe_voice(v, lang, region, taken), language_of=voices.language_of)
    voices.settle(plan, emit=lambda *a, **k: None)   # the guard the plan step runs after it
    return rec


def test_a_chosen_voice_is_the_narrator_of_the_plan():
    plan = {"language": "en", "tts": {"provider": "polly", "voice": ""}, "voices": {"narrator": "Ruth"}, "beats": [{"narration": "Hello."}]}
    rec = _settle(plan, {"voice": "Matthew"})
    assert plan["voices"] == {"narrator": "Matthew"} and plan["tts"]["voice"] == "Matthew" and voices.beat_voice(plan, plan["beats"][0]) == "Matthew"
    assert rec == {"asked": "Matthew", "voice": "Matthew", "speaker": "narrator", "status": "applied"} and "voice_guard" not in plan
    empty = {"language": "en", "tts": {"provider": "polly", "voice": ""}, "beats": [{"narration": "Hello."}]}   # a plan the director gave no cast
    _settle(empty, {"voice": "Amy"})
    assert empty["voices"] == {"narrator": "Amy"} and voices.beat_voice(empty, empty["beats"][0]) == "Amy"


@pytest.mark.parametrize("asked,language,expect_gender", [("Matthew", "es", "male"), ("Ruth", "fr", "female"), ("Lupe", "en", "female"), ("Matthew", "nl", "female"), ("Carlos", "fi", "female")])
def test_a_voice_of_another_language_is_corrected_to_the_closest_voice_of_the_videos_language(asked, language, expect_gender):
    plan = {"language": language, "tts": {"provider": "polly", "voice": ""}, "voices": {"narrator": voices.default_voice(language)}, "beats": [{"narration": "Hola."}]}
    rec = _settle(plan, {"voice": asked}, language)
    got = plan["voices"]["narrator"]
    assert voices.language_of(got) == language and voices.INFO[got]["gender"] == expect_gender   # the same gender where the language has one (Dutch and Finnish have women only)
    assert rec["status"] == "adapted" and rec["reason"] == "voice_other_language" and rec["voice"] == got and rec["asked"] == asked
    assert "voice_guard" not in plan and voices.line_problems(plan) == []                        # corrected before the guard: nothing was left for it to repair


def test_the_narrator_takes_the_voice_and_a_character_who_had_it_takes_the_narrators():
    plan = {"language": "en", "tts": {"provider": "polly", "voice": ""}, "voices": {"narrator": "Ruth", "fox": "Matthew"}, "beats": [{"narration": "Hi."}, {"narration": "Yo.", "speaker": "fox"}]}
    _settle(plan, {"voice": "Matthew"})
    assert plan["voices"] == {"narrator": "Matthew", "fox": "Ruth"} and "voice_rate" not in plan   # swapped: no two speakers share a voice because of the choice


def test_a_conversation_without_a_narrator_keeps_its_cast_and_says_so():
    plan = {"language": "en", "tts": {"provider": "polly", "voice": ""}, "voices": {"fox": "Matthew", "bear": "Ruth"}, "beats": [{"narration": "Hi.", "speaker": "fox"}]}
    rec = _settle(plan, {"voice": "Amy"})
    assert plan["voices"] == {"fox": "Matthew", "bear": "Ruth"} and rec == {"asked": "Amy", "voice": None, "status": "adapted", "reason": "voice_conversation"}
    one = {"language": "en", "tts": {"provider": "polly", "voice": ""}, "voices": {"fox": "Matthew"}, "beats": [{"narration": "Hi.", "speaker": "fox"}]}
    _settle(one, {"voice": "Amy"})
    assert one["voices"] == {"fox": "Amy"}                                                       # one speaker: the choice is that speaker's voice


def test_nothing_chosen_changes_nothing():
    plan = {"language": "en", "tts": {"provider": "polly", "voice": ""}, "voices": {"narrator": "Ruth"}, "beats": []}
    assert sound_choice.settle_voice(plan, {}, "en", safe_voice=None, language_of=None) is None and "voice_choice" not in plan and plan["voices"] == {"narrator": "Ruth"}
    assert sound_choice.settle_voice(plan, {"voice": "auto"}, "en", safe_voice=None, language_of=None) is None


# ---------------------------------------------------------------------------------------------- the plan step, end to end (moto, the model stubbed)
def _plan_of(state):
    return awsio.get_json(state["plan_key"])


def test_the_plan_step_honours_a_forced_track_a_mood_and_a_voice(env, monkeypatch):
    offered = []
    real = plan_handler.v3_director.direct

    def direct(*a, **k):
        offered.append([t["id"] for t in k.get("music_tracks") or []])
        return real(*a, **k)
    monkeypatch.setattr(plan_handler.v3_director, "direct", direct)
    monkeypatch.setenv("TTS_PROVIDER", "polly")   # the product's provider (the e2e fixture plans with a mock one, which has no cast of Polly voices)
    monkeypatch.setattr(plan_handler.library, "load_catalog", lambda *a, **k: [dict(t) for t in CATALOG])

    forced = _plan_of(plan_handler.handler({**start_video(env, "s-track"), "music_track": "jazz-cafe", "voice": "Matthew"}, None))
    assert offered[-1] == []                                                                     # no catalogue reaches the director: no music call is made (or paid)
    assert forced["music"] == {"track": "jazz-cafe"} and forced["music_choice"]["status"] == "applied"
    assert forced["voices"]["narrator"] == "Matthew" and forced["tts"]["voice"] == "Matthew" and forced["voice_choice"]["status"] == "applied"
    assert all(voices.beat_voice(forced, b) == "Matthew" for b in forced["beats"] if not b.get("speaker"))

    mood = _plan_of(plan_handler.handler({**start_video(env, "s-mood"), "music_mood": "dramatic"}, None))
    assert offered[-1] and all(sound_choice.mood_of(next(t for t in CATALOG if t["id"] == i)) == "dramatic" for i in offered[-1]) and len(offered[-1]) == 7
    assert mood["music_choice"]["music_mood"] == "dramatic" and (not mood.get("music") or mood["music"]["track"] in offered[-1])

    plain = _plan_of(plan_handler.handler(start_video(env, "s-plain"), None))
    assert len(offered[-1]) == 40 and "music_choice" not in plain and "voice_choice" not in plain  # nothing chosen: exactly the earlier path

    off = _plan_of(plan_handler.handler({**start_video(env, "s-off"), "music": "off", "music_track": "jazz-cafe"}, None))
    assert off.get("music_mode") == "off" and "music" not in off and "music_choice" not in off      # Off wins


def test_the_plan_step_corrects_a_voice_of_another_language(env, monkeypatch):
    monkeypatch.setattr(plan_handler.library, "load_catalog", lambda *a, **k: [])
    monkeypatch.setenv("TTS_PROVIDER", "polly")
    plan = _plan_of(plan_handler.handler({**start_video(env, "s-lang"), "voice": "Sergio"}, None))   # the request is in English; Sergio speaks Spanish
    got = plan["voices"]["narrator"]
    assert voices.language_of(got) == plan["language"] == "en" and voices.INFO[got]["gender"] == "male" and got != "Sergio"
    assert plan["voice_choice"] == {"asked": "Sergio", "voice": got, "speaker": "narrator", "status": "adapted", "reason": "voice_other_language"}


# ---------------------------------------------------------------------------------------------- the Creative Brief: form > words, only a non-default form value overrides
def _brief(prompt, options):
    creative_brief.use(True)
    try:
        return creative_brief.resolve(prompt, options, flags={"whiteboard": True})
    finally:
        creative_brief.use(None)


def test_a_track_chosen_in_the_form_beats_no_music_in_the_words():
    options = {"music_track": "jazz-cafe"}
    b = _brief("Explain tides to children. No music please.", options)
    m = b["fields"]["music"]
    assert (m["source"], m["stance"], m["status"], m["track"]) == ("form", "want", "applied", "jazz-cafe")
    assert m["conflict"]["stance"] == "refuse" and m["conflict"]["source"] == "words" and m["reason"] == "form_choice_wins"
    assert "music" not in creative_brief.apply(dict(options), b)                                  # the words do not switch the music off


def test_the_forms_default_is_not_a_choice_so_the_words_still_count():
    for options in ({}, {"music": "auto"}, {"music": "auto", "music_mood": "auto", "music_track": "auto", "voice": "auto"}):
        b = _brief("Explain tides to children. No music please.", options)
        assert b["fields"]["music"]["source"] == "words" and creative_brief.apply(dict(options), b)["music"] == "off"
        assert "voice" not in b["fields"]


def test_a_voice_chosen_in_the_form_beats_a_voice_asked_in_words():
    b = _brief("The history of jazz, with a female voice.", {"voice": "Matthew"})
    v = b["fields"]["voice"]
    assert (v["value"], v["source"], v["status"]) == ("Matthew", "form", "applied") and v["conflict"]["source"] == "words" and v["reason"] == "form_choice_wins"
    words_only = _brief("The history of jazz, with a female voice.", {})["fields"]["voice"]
    assert words_only["source"] == "words" and words_only["status"] == "applied" and words_only["value"] == {"gender": "female"}   # slice 8: a voice in words is cast by the plan step


def test_music_off_in_the_form_still_wins_and_carries_no_mood():
    b = _brief("With upbeat music please.", {"music": "off", "music_mood": "upbeat"})
    m = b["fields"]["music"]
    assert (m["source"], m["stance"]) == ("form", "refuse") and "mood" not in m


# ---------------------------------------------------------------------------------------------- the delivery record: what the video got
def test_delivery_lines_say_what_was_chosen_and_what_the_video_got():
    plan = {"music": {"track": "jazz-cafe"}, "music_choice": {"music_track": "jazz-cafe", "track": "jazz-cafe", "status": "applied"},
            "voice_choice": {"asked": "Matthew", "voice": "Matthew", "speaker": "narrator", "status": "applied"}, "beats": []}
    rec = delivery.build(event={"voice": "Matthew", "music_track": "jazz-cafe"}, plan=plan)
    by = {e["field"]: e for e in rec}
    assert by["voice"] == {"field": "voice", "status": "applied", "asked": "Matthew", "delivered": "Matthew", "source": "form"}
    assert by["music"] == {"field": "music", "status": "applied", "asked": "Jazz cafe", "delivered": "Jazz cafe", "source": "form"}
    assert delivery.line(by["voice"], "en") == "Voice: Matthew." and delivery.line(by["voice"], "es") == "Voz: Matthew."
    assert delivery.line(by["music"], "en") == "Music: Jazz cafe." and delivery.line(by["music"], "es") == "Música: Jazz cafe."


def test_delivery_lines_say_why_when_the_choice_was_adapted():
    plan = {"music": {"track": "acoustic-warm"}, "music_choice": {"music_track": "jazz-cafe", "track": "acoustic-warm", "status": "adapted", "reason": "music_track_unavailable"},
            "voice_choice": {"asked": "Sergio", "voice": "Matthew", "speaker": "narrator", "status": "adapted", "reason": "voice_other_language"}, "beats": []}
    by = {e["field"]: e for e in delivery.build(event={"voice": "Sergio", "music_track": "jazz-cafe"}, plan=plan)}
    assert by["voice"]["status"] == "adapted" and by["voice"]["delivered"] == "Matthew" and "closest voice" in delivery.line(by["voice"], "en") and "voz más parecida" in delivery.line(by["voice"], "es")
    assert by["music"]["status"] == "adapted" and by["music"]["delivered"] == "Acoustic warm" and "not available" in delivery.line(by["music"], "en")
    talk = {"voice_choice": {"asked": "Amy", "voice": None, "status": "adapted", "reason": "voice_conversation"}, "beats": []}
    line = delivery.line(delivery.build(event={"voice": "Amy"}, plan=talk)[0], "en")
    assert "conversation" in line
    mood = {"music": {"track": "calm-pad-dawn"}, "music_choice": {"music_mood": "calm", "track": "calm-pad-dawn", "status": "applied"}, "beats": []}
    e = delivery.build(event={"music_mood": "calm"}, plan=mood)[0]
    assert (e["asked"], e["delivered"], e["status"]) == ("calm", "Calm pad, dawn", "applied")
    assert delivery.build(event={}, plan={"beats": []}) == [] or all(x["field"] not in ("voice", "music") for x in delivery.build(event={}, plan={"beats": []}))


def test_the_brief_lines_carry_the_picker_choice_once_and_name_the_conflict():
    plan = {"music": {"track": "jazz-cafe"}, "music_choice": {"music_track": "jazz-cafe", "track": "jazz-cafe", "status": "applied"}, "beats": []}
    options = {"music_track": "jazz-cafe"}
    b = _brief("Explain tides to children. No music please.", options)
    rec = delivery.build(event=options, plan=plan, brief_entries=creative_brief.delivery_entries(b, plan))
    music = [e for e in rec if e["field"] == "music"]
    assert len(music) == 1 and music[0]["status"] == "applied" and music[0]["delivered"] == "Jazz cafe" and music[0]["reason"] == "form_choice_wins" and music[0]["evidence"]
    assert delivery.line(music[0], "en") == "Your choice in the form was used, not the words of the request."
    for reason in ("voice_other_language", "voice_conversation", "music_track_unavailable", "music_mood_unavailable"):
        assert delivery.REASON_TEXT[reason]["en"] and delivery.REASON_TEXT[reason]["es"]
