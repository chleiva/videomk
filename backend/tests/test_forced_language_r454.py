"""R454: the creator can FORCE the narration language to any of the nine languages the stage narrates, not only English and Spanish.

Before: READY_LANGUAGES (what the form and `language` in the request accept) was left at en,es on every stage while VIDEO_LANGUAGES had all nine, so French, German,
Italian, Portuguese, Dutch, Polish and Finnish worked only when the request itself was written in that language. Now a stage's READY_LANGUAGES defaults to the languages
it narrates (request_options.resolve_ready_languages), Create validates the choice against both lists, and the brief keeps only a valid value. No model, no network.
"""
import json
import os
import sys

import pytest

from common import intake
from engine import format_options as fo, narration_language, voices
from tests.test_hardening import _event, launcher  # noqa: F401  (the fixture)

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
NINE = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi")
PROMPT = "A short explainer about how black holes form"   # written in English on purpose: the choice, not the words, must decide


def post(launcher, **extra):
    return launcher.handler(_event(body={"prompt": PROMPT, "target_minutes": 1, **extra}), None)


@pytest.fixture
def nine(monkeypatch):
    monkeypatch.setenv("READY_LANGUAGES", ",".join(NINE))
    monkeypatch.setenv("VIDEO_LANGUAGES", ",".join(NINE))


def test_the_nine_are_the_languages_the_engine_is_ready_for():
    assert tuple(voices.READY) == NINE and tuple(fo.LANGUAGE_LABELS) == NINE


@pytest.mark.parametrize("code", NINE)
def test_create_accepts_each_of_the_nine_as_a_forced_language(launcher, nine, code):
    assert post(launcher, language=code)["statusCode"] == 202
    assert json.loads(launcher.fake.calls[-1]["input"])["language"] == code


@pytest.mark.parametrize("code", NINE)
def test_the_forced_language_decides_the_narration_whatever_the_request_is_written_in(nine, code):
    d = narration_language.decide(code, PROMPT, lambda: "en", "en")
    assert d["language"] == code and d["source"] == "setting"
    assert narration_language.requested(code, "cuéntalo en inglés") == code   # the typed choice wins over words in the request


@pytest.mark.parametrize("bad", ["ja", "ko", "xx", "FR", "french", "", 7, ["fr"], {"id": "fr"}])
def test_create_refuses_anything_else_with_a_400(launcher, nine, bad):
    r = post(launcher, language=bad)
    assert r["statusCode"] == 400 and json.loads(r["body"])["message"] and launcher.fake.calls == []


def test_a_language_the_stage_does_not_narrate_is_refused_even_when_the_form_lists_it(launcher, monkeypatch):
    monkeypatch.setenv("READY_LANGUAGES", ",".join(NINE))
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es")
    r = post(launcher, language="fr")
    assert r["statusCode"] == 400 and json.loads(r["body"])["message"] == "This language is not available yet"
    assert post(launcher, language="es")["statusCode"] == 202


def test_a_language_the_form_does_not_list_is_refused_even_when_the_stage_narrates_it(launcher, monkeypatch):
    monkeypatch.setenv("READY_LANGUAGES", "en,es")
    monkeypatch.setenv("VIDEO_LANGUAGES", ",".join(NINE))
    assert post(launcher, language="de")["statusCode"] == 400


def test_capabilities_list_the_nine_for_the_pickers(nine):
    assert [x["id"] for x in fo.capabilities()["languages"]] == list(NINE)
    assert all(x["label"] for x in fo.capabilities("es")["languages"])


def test_the_brief_keeps_a_valid_forced_language_and_drops_anything_else():
    for code in NINE + ("auto",):
        assert intake.clean_options({"language": code}) == {"language": code}
    for bad in ("ja", "xx", "FR", "french", "", 5, None, ["fr"]):
        assert "language" not in intake.clean_options({"language": bad})


# ---------- the stage setting (CDK) ----------
def test_a_stage_offers_every_language_it_narrates_by_default():
    from request_options import resolve_ready_languages as r
    assert r(None, ",".join(NINE)) == ",".join(NINE)
    assert r("", "") == "en,es" and r(None, "") == "en,es"          # a stage with no videoLanguages: English and Spanish, as before
    assert r("en,es", ",".join(NINE)) == "en,es"                      # -c readyLanguages still narrows the list
    assert r(" EN , fr ", ",".join(NINE)) == "en,fr"


def test_a_stage_cannot_offer_a_language_it_does_not_narrate():
    from request_options import resolve_ready_languages as r
    with pytest.raises(ValueError, match="fr"):
        r("en,fr", "en,es")
    with pytest.raises(ValueError, match="ko"):
        r("en,ko", ",".join(NINE))


def test_both_stages_narrate_and_offer_all_nine():
    stages = json.load(open(os.path.join(os.path.dirname(__file__), "..", "stages.json")))
    from request_options import resolve_ready_languages as r
    for stage in ("qa", "prod"):
        assert r((stages[stage].get("context") or {}).get("readyLanguages"), stages[stage].get("videoLanguages") or "") == ",".join(NINE), stage
