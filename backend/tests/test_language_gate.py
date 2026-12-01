"""R225: the language gate never refuses on the model's word alone (owner, 29 Nov 2026, QA: "Matria prep juice in blender" was refused with "VideoMK can make videos in English,
Spanish, French ... for now"). The S0 call (Haiku) answered {"language": "other"} for a six-word English request with a name and slang in it; the answer has no confidence and
the director refused on it. A request is refused only when `language.confidently_unsupported`: a clear foreign script, or a long Latin-script text with no sign of an enabled
language. Table-driven, no model calls: the model's answer is recorded."""
import json

import pytest

from common import intake
from engine import language, voices
from engine.v3 import director as v3_director, small
from engine.v3.stages import Reply

NINE = "en,es,fr,de,it,pt,nl,pl,fi"
OWNER = "Matria prep juice in blender"          # the owner's real request: S0 answered "other" (QA video row, checkpoint reply, 22:36Z)
SHORT_OK = [OWNER, "Nuestro viaje a Suiza", "prep meal ideas", "iPhone 17 review", "Hallo Welt", "Juice recipe", "Roma", "Matria", "kale smoothie prep",
            "Zurich travel vlog", "My trip to Reykjavik", "Pho recipe at home", "Mochi and matcha dessert ideas", "Tbilisi food tour"]
CONFIDENT = [
    "Расскажи про историю Москвы и её главные достопримечательности",   # Russian
    "Расскажи про Москву",                                              # a short Russian one: the script is the evidence
    "東京の歴史を教えてください",                                          # Japanese
    "东京的历史",                                                        # Chinese, short
    "اشرح لي كيف تعمل المد والجزر في البحر",                              # Arabic
    "한국의 역사에 대해 설명해 주세요",                                    # Korean (not enabled here)
    "Explique-moi pourquoi le ciel est bleu",                           # French, short but the words point to one language that is not enabled here
    "Förklara hur tidvattnet fungerar och varför havet stiger och sjunker för barn",   # Swedish, long, Latin script, no sign of an enabled language
]


def ask_says(code):
    def ask(system, user, schema, max_tokens=200):
        return json.dumps({"language": code, "variant": "", "skills": [], "visual": False})
    return ask


# ----------------------------------------------------------------------------- the pure rules
@pytest.mark.parametrize("text", SHORT_OK)
def test_short_names_and_loanwords_are_never_confidently_unsupported(text, monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    assert language.confidently_unsupported(text) is False


@pytest.mark.parametrize("text", CONFIDENT)
def test_clear_foreign_script_or_long_foreign_text_is_confidently_unsupported(text, monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    assert language.confidently_unsupported(text) is True


@pytest.mark.parametrize("text", [
    "Matria prep juice in blender with kale and ginger for my morning smoothie routine",     # long, mostly English
    "Zürich Genève Lugano Basel Bern Luzern St. Moritz Davos Zermatt Interlaken",              # eleven names: a list of places
    "Nuestro viaje a Suiza fue increíble y quiero contarlo con fotos y música",
    "Tokyo 東京 trip",                                                                          # a Japanese word inside a Latin sentence
])
def test_long_or_mixed_text_that_shows_an_enabled_language_or_names_is_not_refused(text, monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    assert language.confidently_unsupported(text) is False


def test_settle_keeps_an_enabled_language_and_falls_back_in_order(monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    assert language.settle("anything", "es") == "es"                              # enabled: untouched
    assert language.settle(OWNER, "other") == "en"                                # nothing else known: English
    assert language.settle(OWNER, "other", "es") == "es"                          # the app's language is enabled: it wins
    assert language.settle(OWNER, "other", "ko") == "en"                          # an interface language that is not enabled does not
    assert language.settle("Hallo Welt", "de", "es") == "es"                      # German is not enabled here and the text is short: the app's language, not a refusal
    assert language.settle("Los viajes y la historia", "other", "en") == "es"     # the text's own words beat the app's language
    assert language.settle("Расскажи про Москву", "other", "en") == "other"       # confident: the caller refuses
    monkeypatch.setenv("VIDEO_LANGUAGES", NINE)
    assert language.settle("Hallo Welt", "de") == "de" and language.settle(OWNER, "ru", "fr") == "fr"


# ----------------------------------------------------------------------------- S0: the model said "other" or a language that is not enabled
@pytest.mark.parametrize("said", ["other", "ko", "fr", "xx"])
@pytest.mark.parametrize("text", SHORT_OK)
def test_s0_never_returns_an_unsupported_language_for_a_short_request(text, said, monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    d = small.small_decisions(text, "GB", 1.0, ask_says(said))
    assert d.language in voices.enabled(), (text, said, d.language)
    assert d.settled_from in (None, said)


def test_the_owners_request_goes_on_in_english_and_says_so(monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    d = small.small_decisions(OWNER, "GB", 1.0, ask_says("other"))
    assert d.language == "en" and d.settled_from == "other" and d.ok
    assert small.small_decisions(OWNER, "GB", 1.0, ask_says("other"), fallback="es").language == "es"


@pytest.mark.parametrize("text", CONFIDENT)
def test_s0_keeps_the_refusal_for_confident_unsupported_text(text, monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    d = small.small_decisions(text, None, 1.0, ask_says("other"))
    assert d.language == "other" and d.settled_from is None


def test_s0_failed_call_is_still_english_for_short_text(monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)

    def boom(*a, **k):
        raise RuntimeError("down")
    assert small.small_decisions(OWNER, None, 1.0, boom).language == "en"


# ----------------------------------------------------------------------------- the director: the refusal is the last resort
class PastTheGate(Exception):
    pass


def s0_chat(language_said):
    def chat(system, messages, *, schema=None, model=None, effort="medium", thinking=None, max_tokens=4000):
        assert "Three small decisions" in system, "only the S0 call may run before the gate"
        return Reply(json.dumps({"language": language_said, "variant": "", "skills": [], "visual": False}), {"model": model, "cost_usd": 0.0, "tokens_in": 1, "tokens_out": 1, "stop_reason": "end_turn"})
    return chat


def direct(text, said, monkeypatch, **kw):
    """The result of the gate: a refusal dict, or 'passed' when the director went on to the research step (stopped there, no network)."""
    def stop(*a, **k):
        raise PastTheGate()
    monkeypatch.setattr(v3_director.research, "gather_notes", stop)
    try:
        r = v3_director.direct(text, minutes=1, ask_small=None, ask_big=None, chat=s0_chat(said), **kw)
    except PastTheGate:
        return "passed"
    return r


@pytest.mark.parametrize("text", SHORT_OK)
def test_the_director_does_not_refuse_a_short_request_when_the_model_says_other(text, monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    assert direct(text, "other", monkeypatch) == "passed"


def test_the_director_refuses_a_confident_unsupported_request_with_the_same_message(monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    for text in CONFIDENT:
        r = direct(text, "other", monkeypatch)
        assert r != "passed" and r["legit"] is False and r["reason"] == "VideoMK can make videos in English and Spanish for now. Try describing your video in one of those."


def test_an_explicit_supported_language_or_the_app_language_decides_when_the_text_is_unsure(monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    assert direct("Hallo Welt", "other", monkeypatch, language="es") == "passed"                   # the person chose the narration language
    assert direct("Hallo Welt", "de", monkeypatch, options={"locale": "es"}) == "passed"          # the app's language is supported
    assert direct("Расскажи про Москву", "other", monkeypatch, options={"locale": "es"})["legit"] is False   # a clear script is still refused


# ----------------------------------------------------------------------------- the request check (intake) says "language" too
LANGUAGE_REFUSAL = {"kind": "language", "message": "VideoMK can only make videos in English or Spanish.", "suggestion": "Try describing your video in English or Spanish."}


@pytest.mark.parametrize("text", SHORT_OK)
def test_intake_drops_a_language_refusal_for_short_text(text, monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    assert intake.settle_unsupported(dict(LANGUAGE_REFUSAL), text) is None


@pytest.mark.parametrize("text", CONFIDENT)
def test_intake_keeps_a_language_refusal_for_confident_text(text, monkeypatch):
    monkeypatch.delenv("VIDEO_LANGUAGES", raising=False)
    assert intake.settle_unsupported(dict(LANGUAGE_REFUSAL), text)["kind"] == "language"


def test_intake_does_not_touch_other_kinds(monkeypatch):
    out = intake.settle_unsupported({"kind": "format", "message": "VideoMK can't stream a live event.", "suggestion": "Describe a new one."}, OWNER)
    assert out and out["kind"] == "format"   # (R314: the example was "can't edit an existing video", which is no longer a refusal that stands: tests/test_request_gate_flex_r314.py)
