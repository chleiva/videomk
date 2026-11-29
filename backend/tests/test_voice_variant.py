"""Which accent a video gets (docs/LANGUAGES.md "Which accent a video gets", owner report of 29 Nov: a video about Cordoba, Spain, made on a UK phone, had
a Latin American voice).

Order: the brief's own request > the variant the language check read from the subject or audience of the text (ONE small-model reply, es-ES) > the device region >
the default. No model is called here: the language check's replies are recorded strings, the director's plan is a fixture."""
import json

import pytest

from engine import director, language, plan as plan_mod, research, voices

NO_MODEL = "NO MODEL CALL EXPECTED"


# ----------------------------------------------------------------------------- the rule in code: variant tag -> region -> voice
def test_a_variant_tag_gives_the_region_the_default_voice_already_takes():
    assert [voices.variant_region("es", t) for t in ("es-ES", "es_mx", "es-US", "es-AR", "es-419", "es", "en-GB", "", None)] == ["ES", "MX", "US", "AR", None, None, None, None, None]
    assert voices.variant_region("en", "en-AU") == "AU" and voices.variant_region("fr", "fr-CA") == "CA" and voices.variant_region("de", "de-CH") == "CH"
    assert voices.effective_region("es", "GB", "es-ES") == "ES"          # the text's variant beats the device
    assert voices.effective_region("es", "GB", "en-GB") == "GB"          # a tag of another language is ignored
    assert voices.effective_region("es", "GB", None) == "GB" and voices.effective_region("es", None, None) is None


def test_the_spanish_default_is_spain_outside_the_americas_and_latin_american_in_them():
    d = voices.default_voice
    assert d("es", "ES") == "Sergio" and d("es", "GB") == "Sergio" and d("es", "DE") == "Sergio"      # a known region that is not American: Spain Spanish (the owner's UK phone)
    assert d("es", "MX") == "Lupe" and d("es", "AR") == "Lupe" and d("es", "US") == "Lupe"          # the Americas: Latin American
    assert d("es", None) == "Lupe"                                                                   # no region known (API, no header): unchanged
    # other languages are unchanged
    assert d("en", "GB") == "Amy" and d("en", "AU") == "Olivia" and d("en", "DE") == "Ruth" and d("fr", "CA") == "Gabrielle" and d("fr", None) == "Ambre" and d("de", "CH") == "Sabrina"


def test_the_variant_is_only_asked_where_it_can_change_the_voice():
    assert voices.has_accents("es") and voices.has_accents("en") and voices.has_accents("fr") and voices.has_accents("de")
    assert not voices.has_accents("pt") and not voices.has_accents("nl") and not voices.has_accents("it")   # Portuguese has only Brazilian voices; Dutch is one voice
    assert not voices.region_picks_accent("es", "GB") and not voices.region_picks_accent("es", None) and voices.region_picks_accent("es", "MX") and voices.region_picks_accent("es", "ES")
    assert voices.region_picks_accent("en", "GB") and voices.region_picks_accent("en", "US") and not voices.region_picks_accent("en", "DE") and voices.region_picks_accent("fr", "CA")


# ----------------------------------------------------------------------------- the language check: language and variant from the same reply
REPLIES = [   # (model reply, language, variant)
    ("es-ES", "es", "es-ES"), ("es", "es", None), ("ES-mx", "es", "es-MX"), ("en-AU", "en", "en-AU"), ("fr-CA", "fr", "fr-CA"),
    ("es-en", "es", None), ("xx", "en", None), ("ja", "other", None), ("french", "fr", None), ("  de-AT\n", "de", "de-AT"),
]


@pytest.mark.parametrize("reply,lang,variant", REPLIES)
def test_the_language_check_reads_a_variant_from_the_same_reply(reply, lang, variant):
    seen = []

    def ask(system, user):
        seen.append(system)
        return reply
    code, tag = language.detect_variant("zzz qqq", ask)   # no word the heuristic knows: the model decides
    assert (code, tag) == (lang, variant) and len(seen) == 1
    assert language.detect("zzz qqq", ask) == lang        # `detect` (the deck path) is unchanged: the language only


def test_a_sure_heuristic_keeps_its_language_and_a_failed_or_missing_model_gives_no_variant():
    assert language.detect_variant("Explícame la historia de la Alhambra y cómo se construyó", lambda s, u: "en-GB") == ("es", None)   # the model cannot change a sure language
    assert language.detect_variant("Explícame la historia de la Alhambra y cómo se construyó", lambda s, u: "es-ES") == ("es", "es-ES")

    def boom(s, u):
        raise RuntimeError("down")
    assert language.detect_variant("Todo acerca de cordoba", boom) == ("en", None) and language.detect_variant("Todo acerca de cordoba", None) == ("en", None)


# ----------------------------------------------------------------------------- the director: the voice of the plan
def _beats():
    line = "Una frase hablada de ejemplo para esta escena del video con palabras suficientes para que el guion tenga la duracion pedida"
    return [{"id": f"{i:08x}", "narration": line, "scene": {"type": "kinetic_text", "props": {"text": "Hola", "emphasis": "Hola"}}} for i in range(1, 5)]


def _run(monkeypatch, prompt, *, region, reply, language_arg=None, wish=None):
    """direct() with recorded model answers: `reply` answers the language check (None: the test fails if it is asked), `wish` is the director's own voices field."""
    monkeypatch.setattr(research, "gather_notes", lambda *a, **k: ("notes " * 100, []))
    asked = []

    def small(system, user, n=120):
        if system.startswith("Reply with ONLY the ISO 639-1"):
            asked.append(user)
            assert reply is not None, NO_MODEL
            return reply
        return '{"mode":"encyclopedia"}'

    def big(system, user, effort=None):
        return json.dumps({"legit": True, "title": "T", "description": "d", "voices": {"narrator": wish if wish is not None else {}}, "beats": _beats()})
    out = director.direct(prompt, minutes=1.0, ask_small=small, ask_big=big, language=language_arg, region=region, today="2026-11-29", resolution="1080p")
    assert out["legit"], out
    return out["plan"], out.get("research", {}), asked


def test_the_owners_cordoba_video_on_a_uk_phone_gets_spain_spanish_when_the_text_says_spain(monkeypatch):
    # recorded: the heuristic does not know "Todo acerca de cordoba" (no common word), so the existing small-model call runs and answers with the variant
    plan, info, asked = _run(monkeypatch, "Todo acerca de cordoba", region="GB", reply="es-ES")
    assert plan["language"] == "es" and plan["voices"] == {"narrator": "Sergio"} and plan["region"] == "ES" and info.get("variant") == "es-ES" and len(asked) == 1


def test_an_ambiguous_place_on_a_uk_phone_gets_the_spain_default_not_lupe(monkeypatch):
    plan, _, _ = _run(monkeypatch, "Todo acerca de cordoba", region="GB", reply="es")   # Cordoba is also in Argentina: no variant, the default for a UK viewer
    assert plan["voices"] == {"narrator": "Sergio"} and plan["region"] == "GB"


def test_a_text_about_mexico_gets_a_latin_american_voice_even_on_a_uk_phone(monkeypatch):
    plan, _, _ = _run(monkeypatch, "Cuéntame todo sobre los mayas y la historia de México para niños que no la conocen", region="GB", reply="es-MX")
    assert plan["voices"] == {"narrator": "Lupe"} and plan["region"] == "MX"


def test_a_device_in_mexico_keeps_lupe_and_asks_nothing(monkeypatch):
    plan, _, asked = _run(monkeypatch, "Explícame la historia de la Alhambra y cómo se construyó", region="MX", reply=None, language_arg="es")
    assert plan["voices"] == {"narrator": "Lupe"} and asked == []   # the device already says the accent, and a sure language needs no model


def test_a_device_in_spain_keeps_sergio_and_asks_nothing(monkeypatch):
    plan, _, asked = _run(monkeypatch, "Explícame la historia de la Alhambra y cómo se construyó", region="ES", reply=None)
    assert plan["voices"] == {"narrator": "Sergio"} and asked == []


def test_an_english_app_with_a_spanish_prompt_on_a_uk_phone_a_clear_brief_asks_once_for_the_variant(monkeypatch):
    # the owner's case with a longer prompt: the heuristic is sure (Spanish), the UK region does not say a Spanish accent, so the variant is read from the text
    plan, _, asked = _run(monkeypatch, "Explícame la historia de la Mezquita de Córdoba y cómo se construyó en el califato", region="GB", reply="es-ES")
    assert plan["voices"] == {"narrator": "Sergio"} and len(asked) == 1


def test_an_explicit_request_for_a_mexican_voice_beats_the_text_about_spain(monkeypatch):
    # the director put the user's request in its own voices field ("con una voz mexicana"); the text's variant (Spain) only changes the default
    plan, _, _ = _run(monkeypatch, "Cuéntame la historia de Córdoba, con una voz mexicana por favor, y cómo se construyó la mezquita", region="GB", reply="es-ES", wish={"accent": "Mexican"})
    assert plan["voices"]["narrator"] in ("Lupe", "Carlos", "Mia", "Andres", "Pedro")
    assert voices.INFO[plan["voices"]["narrator"]]["locale"] in ("es-US", "es-MX")


def test_english_about_australia_on_a_german_phone_gets_an_australian_voice_and_a_uk_phone_asks_nothing(monkeypatch):
    plan, _, asked = _run(monkeypatch, "Explain how the Great Barrier Reef formed and why it matters to the people of Queensland", region="DE", reply="en-AU")
    assert plan["language"] == "en" and plan["voices"]["narrator"] in ("Olivia", "Curtis", "Russell") and len(asked) == 1
    plan, _, asked = _run(monkeypatch, "Explain how the Great Barrier Reef formed and why it matters to the people of Queensland", region="GB", reply=None)
    assert plan["voices"] == {"narrator": "Amy"} and asked == []   # a British device already says the accent: nothing is asked, behaviour as before


def test_french_for_canada_and_a_text_without_a_hint_keeps_the_device_default(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,fr")
    plan, _, _ = _run(monkeypatch, "Explique-moi pourquoi les hivers sont si longs et comment les gens s'y préparent chaque année au Québec", region="DE", reply="fr-CA")
    assert plan["voices"] == {"narrator": "Gabrielle"}
    plan, _, _ = _run(monkeypatch, "Explique-moi pourquoi le ciel est bleu, en quelques phrases simples, pour les enfants.", region="DE", reply="fr")
    assert plan["voices"] == {"narrator": "Ambre"}


def test_a_variant_of_a_language_without_regional_voices_changes_nothing(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,pt")
    plan, _, asked = _run(monkeypatch, "Explique como funcionam as marés e por que o mar sobe e desce, de forma simples, para crianças que não conhecem o assunto.", region="GB", reply=None)
    assert plan["language"] == "pt" and plan["voices"] == {"narrator": "Camila"} and asked == []   # Portuguese: only Brazilian voices, so no variant is asked (pt-PT would map to Camila anyway)
