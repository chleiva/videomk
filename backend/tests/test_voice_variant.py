"""Which accent a video gets (docs/LANGUAGES.md "Which accent a video gets", owner report of 29 Nov: a video about Cordoba, Spain, made on a UK phone, had
a Latin American voice).

Order: the brief's own request > the variant the language check read from the subject or audience of the text (ONE small-model reply, es-ES) > the device region >
the default. No model is called here: the language check's replies are recorded strings, the director's plan is a recorded fixture."""

import pytest

from engine import language, research, voices
from engine.v3 import director as v3
from tests.v3_fake import Fake, TRACKS, fixture


# ----------------------------------------------------------------------------- the rule in code: variant tag -> region -> voice
def test_a_variant_tag_gives_the_region_the_default_voice_already_takes():
    assert [voices.variant_region("es", t) for t in ("es-ES", "es_mx", "es-US", "es-419", "es", "en-GB", "junk", "", None)] == ["ES", "MX", "US", None, None, None, None, None, None]
    assert voices.variant_region("en", "en-AU") == "AU" and voices.variant_region("fr", "fr-CA") == "CA"


def test_the_spanish_default_is_spain_in_europe_and_latin_american_elsewhere():
    d = voices.default_voice
    assert d("es", "ES") == "Sergio" and d("es", "GB") == "Sergio" and d("es", "DE") == "Sergio"
    assert d("es", "MX") == "Lupe" and d("es", "AR") == "Lupe" and d("es", "US") == "Lupe" and d("es", "JP") == "Lupe" and d("es", None) == "Lupe"
    assert d("en", "GB") == "Amy" and d("en", "AU") == "Olivia" and d("en", "DE") == "Ruth" and d("fr", "CA") == "Gabrielle" and d("de", "CH") == "Sabrina"   # other languages unchanged


# ----------------------------------------------------------------------------- the language check: language and variant from the same reply
REPLIES = [   # (recorded model reply, language, variant)
    ("es-ES", "es", "es-ES"), ("es", "es", None), ("ES-mx", "es", "es-MX"), ("en-AU", "en", "en-AU"), ("fr-CA", "fr", "fr-CA"),
    ("es-419", "es", None), ("xx", "en", None), ("ja", "other", None), ("french", "fr", None), ("  de-AT\n", "de", "de-AT"),
]


@pytest.mark.parametrize("reply,lang,variant", REPLIES)
def test_the_language_check_reads_a_variant_from_the_same_reply(reply, lang, variant):
    seen = []

    def ask(system, user):
        seen.append(user)
        return reply
    assert language.detect_variant("zzz qqq", ask, "GB") == (lang, variant) and seen == ["Device region: GB\nzzz qqq"]   # one call; the device region is plain context
    assert language.detect("zzz qqq", ask) == lang                                                                        # `detect` (decks) still gives the language only


def test_a_sure_heuristic_keeps_its_language_and_a_failed_or_missing_model_gives_no_variant():
    brief = "Explícame la historia de la Alhambra y cómo se construyó"
    assert language.detect_variant(brief, lambda s, u: "en-GB") == ("es", None)   # a tag of another language is dropped; the model cannot change a sure language

    def boom(s, u):
        raise RuntimeError("down")
    assert language.detect_variant("Todo acerca de cordoba", boom) == ("en", None) and language.detect_variant("Todo acerca de cordoba", None) == ("en", None)


# ----------------------------------------------------------------------------- the director: the voice of the plan
def _run(monkeypatch, prompt, *, region, reply, language_arg=None, wish=None):
    """Engine v3's director over the recorded answers of the Spanish fixture (no model, no network): `reply` is the language and variant the one structured small call (s0) gives (a tag like
    es-ES, or just es), `wish` is the beat sheet's own voices field (the accent the request asked for)."""
    fx = fixture("es_3min")
    monkeypatch.setattr(research, "gather_notes", lambda *a, **k: (fx["notes"], [{"title": "Vacuna", "url": "https://es.wikipedia.org/wiki/Vacuna", "publisher": "Wikipedia"}]))
    for k in ("VECTOR_SCENES", "POLYGLOT", "BG_ANIMATED", "BG_LOOPS"):
        monkeypatch.setenv(k, "0")
    sheet = fx["s1"][0]
    if wish:
        sheet = dict(sheet, voices=[{"id": "narrator", **wish}])
    code = reply[:2].lower()
    fake = Fake(fx, s1=lambda kind: sheet, s0=lambda kind: {"language": code, "variant": reply if "-" in reply or "_" in reply else "", "skills": ["explainer-education"], "visual": False})
    out = v3.direct(prompt, minutes=3.0, language=language_arg, region=region, today="2026-11-29", resolution="1080p", music_tracks=TRACKS, chat=fake,
                    ask_small=lambda s, u, n=120: "", ask_big=lambda s, u, **k: "{}")
    assert out["legit"], out
    return out["plan"], out.get("research", {}), fake.of("s0")


def test_the_owners_cordoba_video_on_a_uk_phone_gets_spain_spanish_when_the_text_says_spain(monkeypatch):
    plan, info, asked = _run(monkeypatch, "Todo acerca de cordoba", region="GB", reply="es-ES")   # recorded reply of the language check
    assert plan["language"] == "es" and plan["voices"] == {"narrator": "Sergio"} and plan["region"] == "ES" and info.get("variant") == "es-ES"
    assert len(asked) == 1 and "Device region: GB\n" in asked[0]["messages"][0]["content"] and "Todo acerca de cordoba" in asked[0]["messages"][0]["content"]


def test_an_ambiguous_brief_on_a_uk_phone_gets_the_europe_default(monkeypatch):
    plan, _, _ = _run(monkeypatch, "Todo acerca de cordoba", region="GB", reply="es")   # no variant: the device region, as before
    assert plan["voices"] == {"narrator": "Sergio"} and plan["region"] == "GB"


def test_a_text_about_mexico_gets_a_latin_american_voice_even_on_a_uk_phone(monkeypatch):
    plan, _, _ = _run(monkeypatch, "Cuéntame todo sobre los mayas y la historia de México para niños que no la conocen", region="GB", reply="es-MX")
    assert plan["voices"] == {"narrator": "Lupe"} and plan["region"] == "MX"


def test_a_text_about_spain_on_a_mexican_phone_gets_spain_spanish_the_text_wins(monkeypatch):
    plan, _, _ = _run(monkeypatch, "Explícame la historia de la Mezquita de Córdoba y cómo se construyó en el califato", region="MX", reply="es-ES")
    assert plan["voices"] == {"narrator": "Sergio"}


def test_a_junk_tag_is_ignored_and_the_device_decides(monkeypatch):
    for reply in ("es-419", "en-GB", "es_"):   # a tag that is not a country of the video's language
        plan, _, _ = _run(monkeypatch, "Todo acerca de cordoba", region="GB", reply=reply, language_arg="es")
        assert plan["voices"] == {"narrator": "Sergio"} and plan["region"] == "GB"
    plan, _, _ = _run(monkeypatch, "Todo acerca de cordoba", region="MX", reply="es-419", language_arg="es")
    assert plan["voices"] == {"narrator": "Lupe"} and plan["region"] == "MX"


def test_an_explicit_request_for_a_mexican_voice_beats_the_text_about_spain(monkeypatch):
    # the director put the user's request in its own voices field; the text's variant only changes the default
    plan, _, _ = _run(monkeypatch, "Cuéntame la historia de Córdoba, con una voz mexicana por favor, y cómo se construyó la mezquita", region="GB", reply="es-ES", wish={"accent": "Mexican"})
    assert voices.INFO[plan["voices"]["narrator"]]["locale"] in ("es-US", "es-MX")


def test_portuguese_is_unchanged(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,pt")
    plan, _, _ = _run(monkeypatch, "Explique como funcionam as marés e por que o mar sobe e desce, de forma simples, para crianças que não conhecem o assunto.", region="GB", reply="pt-PT")
    assert plan["language"] == "pt" and plan["voices"] == {"narrator": "Camila"}   # only Brazilian voices exist
