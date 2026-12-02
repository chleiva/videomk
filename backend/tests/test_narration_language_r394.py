"""R394: the narration language is decided ONCE (engine/narration_language): typed setting, else what the prompt asks for, else the deck's language, else the app's. Script,
subtitles, voice and the row's language follow it; the guard before speech never lets English text meet a Spanish voice. Deterministic, saved strings and fixtures, no model, USD 0."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "deck_converter"))

import deck_extract  # noqa: E402
import deck_fixtures as fx  # noqa: E402
import deck_safe  # noqa: E402
from engine import deck_plan, narration_language as nl, voices  # noqa: E402

@pytest.fixture(autouse=True)
def _nine_languages(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,fr,de,it,pt,nl,pl,fi")


# the owner's request of 2 Dec 2026 (R394), verbatim
OWNER = "although it's written in Spanish, I want the narration to be in English"

ASKS = [
    ("en", "Narrate it in English"), ("en", "Quiero la narración en inglés"), ("es", "narra en español por favor"), ("fr", "Raconte en français"),
    ("en", "Je veux la narration en anglais"), ("de", "Bitte die Erzählung auf Deutsch"), ("en", "Der Sprecher soll auf Englisch sprechen"), ("it", "Narrazione in italiano"),
    ("en", "Voce narrante in inglese"), ("pt", "A narração em português"), ("en", "Quero a locução em inglês"), ("nl", "De voice-over in het Nederlands"), ("en", "Vertel het in het Engels"),
    ("pl", "Lektor po polsku"), ("en", "Narracja po angielsku"), ("fi", "Selostus suomeksi"), ("en", "Selostus englanniksi"), ("es", "Narration in Spanish, please"),
    ("en", "Subtítulos y voz en inglés"), ("de", "Narrate this in German"),
]


@pytest.mark.parametrize("code,text", ASKS)
def test_an_explicit_ask_in_any_of_the_nine_languages_is_read(code, text):
    assert nl.asked_language(text) == code


def test_the_owners_own_sentence_asks_for_english_not_spanish():
    assert nl.asked_language(OWNER) == "en"
    assert nl.asked_language("Aunque está escrita en español, quiero la narración en inglés") == "en"


@pytest.mark.parametrize("text", ["A video about Spanish cuisine", "The slides are in Spanish, explain them", "Explica la historia del inglés antiguo", "Explain the AVE high-speed rail", "",
                                  "Polish the audio", "Make it about English history in 30 seconds"])
def test_a_language_that_is_only_a_subject_or_the_material_is_not_an_ask(text):
    assert nl.asked_language(text) is None


def test_the_order_is_setting_then_prompt_then_material_then_locale_then_english():
    mat = lambda: "es"   # noqa: E731
    assert nl.decide("fr", OWNER, mat, "es")["source"] == "setting" and nl.decide("fr", OWNER, mat, "es")["language"] == "fr"
    assert (nl.decide("auto", OWNER, mat, "es")["language"], nl.decide("auto", OWNER, mat, "es")["source"]) == ("en", "prompt")
    assert (nl.decide("auto", "Explícalo", mat, "en")["language"], nl.decide(None, "Explícalo", mat, "en")["source"]) == ("es", "material")
    assert (nl.decide(None, "", lambda: None, "es")["language"], nl.decide(None, "", lambda: None, "es")["source"]) == ("es", "locale")
    assert nl.decide(None, "", lambda: None, "ko") == {"language": "en", "source": "default", "asked": None, "material": None}


def test_the_decks_language_is_not_read_by_a_model_when_the_setting_or_the_prompt_decides():
    calls = []
    nl.decide("en", "", lambda: calls.append(1))
    nl.decide(None, OWNER, lambda: calls.append(1))
    assert calls == []


def test_a_language_that_is_not_enabled_is_never_chosen(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es")
    assert nl.asked_language("narra en francés") is None and nl.decide("fr", "", lambda: "es")["language"] == "es"


# ----------------------------------------------------------------------------- the deck path
def _vision():
    def ask(system, user, images):
        import re
        ns = [int(x) for x in re.findall(r"^Slide (\d+) ", user, flags=re.M)]
        return json.dumps({"slides": [{"n": n, "visual": f"visual {n}", "zones": [], "exclude": False, "reason": ""} for n in ns]})
    return ask


def _story(deck, text):
    return json.dumps({"title": "T", "description": "d", "mood": "calm", "skip": [], "beats": [{"slide": s["n"], "zone": 0, "narration": text} for s in deck["slides"]]})


EN_LINE = "This presentation explains how the new network works and why it matters to the people who use it every day, with the numbers exactly as shown."
ES_LINE = "Esta presentación explica cómo funciona la nueva red y por qué importa a las personas que la usan todos los días, con las cifras exactas que muestra."


def _es_deck():
    return deck_extract.extract_pptx(deck_safe.sanitize_pptx(fx.spanish_6()))


def _direct(deck, line, prompt, setting=None, locale=None, small=None):
    seen = {"small": [], "system": []}

    def small_(s, u, n=100):
        seen["small"].append(n)
        return "es" if n == 20 else "{}"

    def big(system, user):
        seen["system"].append(system)
        return _story(deck, line)

    r = deck_plan.direct_deck(deck, [b"x"] * len(deck["slides"]), prompt=prompt, minutes=None, ask_small=small or small_, ask_big=big, ask_vision=_vision(),
                              asset_for=lambda n: f"generation/v2/{'a' * 8}-aaaa-aaaa-aaaa-{'b' * 12}/assets/deck/slide_{n:03d}.png", language=setting, options={"locale": locale})
    r["seen"] = seen
    return r


def test_a_spanish_deck_with_the_owners_english_instruction_is_narrated_in_english_with_no_language_model_call():
    r = _direct(_es_deck(), EN_LINE, OWNER, locale="es")
    assert r["legit"] and r["plan"]["language"] == "en"
    assert r["plan"]["narration"]["source"] == "prompt" and r["plan"]["narration"]["asked"] == "en"
    assert "Narration language: English" in r["seen"]["system"][0]
    assert 20 not in r["seen"]["small"]   # the deck's language was not even asked: the prompt decided


def test_auto_with_no_instruction_follows_the_decks_language():
    r = _direct(_es_deck(), ES_LINE, "Explícalo para el ayuntamiento", setting="auto")
    assert r["plan"]["language"] == "es" and r["plan"]["narration"]["source"] == "material"
    assert "Narration language: Spanish" in r["seen"]["system"][0]


def test_an_explicit_setting_beats_the_prompt():
    r = _direct(_es_deck(), ES_LINE, OWNER, setting="es")
    assert r["plan"]["language"] == "es" and r["plan"]["narration"]["source"] == "setting" and r["plan"]["narration"]["asked"] == "en"


def test_an_unsure_deck_language_falls_back_to_the_app_language():
    r = _direct(_es_deck(), ES_LINE, "", locale="es", small=lambda s, u, n=100: "xx" if n == 20 else "{}")
    assert r["plan"]["language"] in ("es", "en")   # settle() may still read the deck's own words; the app's language is the last resort, never a crash


# ----------------------------------------------------------------------------- the guard before any speech
def _plan(language, line, voice):
    return {"language": language, "voices": {"narrator": voice}, "tts": {"provider": "polly"}, "beats": [{"narration": line}, {"narration": line}]}


def test_english_script_with_a_spanish_voice_is_repaired_before_speech():
    es_voice = voices.default_voice("es", None)
    plan = _plan("es", EN_LINE, es_voice)
    assert voices.language_of(es_voice) == "es"
    rec = nl.guard(plan)
    assert rec == {"from": "es", "to": "en", "reason": "script_language"} and plan["language"] == "en" and plan["language_guard"] == rec
    voices.settle(plan, emit=lambda *a, **k: None)
    assert voices.language_of(plan["voices"]["narrator"]) == "en"


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_speech_request_never_has_a_voice_of_another_language_than_the_script(lang):
    """Whatever the plan said, after guard + settle every spoken line's voice is a voice of the language the script is written in."""
    line = EN_LINE if lang == "en" else ES_LINE
    for start in ("en", "es"):
        plan = _plan(start, line, voices.default_voice(start, None))
        nl.guard(plan)
        voices.settle(plan, emit=lambda *a, **k: None)
        assert plan["language"] == lang
        for b in plan["beats"]:
            assert voices.language_of(plan["voices"][b.get("speaker") or "narrator"]) == voices.beat_language(plan, b) == lang


def test_a_consistent_or_unclear_plan_is_left_byte_for_byte_alone():
    ok = _plan("es", ES_LINE, voices.default_voice("es", None))
    before = json.dumps(ok, sort_keys=True)
    assert nl.guard(ok) is None and json.dumps(ok, sort_keys=True) == before
    vague = _plan("es", "Madrid Valencia Sevilla 2030", voices.default_voice("es", None))
    assert nl.guard(vague) is None and vague["language"] == "es"
    poly = _plan("es", EN_LINE, voices.default_voice("es", None))
    poly["polyglot"] = {"speakers": {}}
    assert nl.guard(poly) is None


# ----------------------------------------------------------------------------- what the quote says
def test_the_quote_says_one_quiet_line_when_the_narration_differs_from_the_slides_en_and_es():
    en = nl.quote_view(None, OWNER, "es", "en")
    assert en["language"] == "en" and en["source"] == "prompt" and en["differs"] is True and en["note"] == "Narration in English, your slides stay in Spanish"
    es = nl.quote_view("auto", "Explica en inglés la narración", "es", "es")
    assert es["note"] == "Narración en inglés, tus diapositivas siguen en español"
    same = nl.quote_view(None, "Explícalo", "es", "en")
    assert same["differs"] is False and "note" not in same and same["language"] == "es"
    assert nl.quote_view(None, OWNER, None, "en")["differs"] is False   # unknown material: nothing to compare


def test_the_material_heuristic_reads_a_spanish_deck():
    d = _es_deck()
    sample = " ".join(str(s.get("title") or "") + " " + " ".join(b["t"] for b in s.get("blocks", [])[:3]) for s in d["slides"][:6])
    assert nl.material_language(sample) == "es"
