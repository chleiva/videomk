"""Korean (ko) and Japanese (ja) server texts OUTSIDE the main catalog (4 Dec 2026, docs/I18N_KO_JA_GLOSSARY.md).

Every table extended here has ko and ja for every English key, with the same {placeholders}, written in Hangul (ko) or kana/kanji (ja); the pickers return ko/ja text for
'ko', 'ko-KR', 'ja', 'ja-JP' and English for 'fr'. English and Spanish are unchanged (their own tests). No network, no model, no AWS.

Tests marked NEEDS_I18N rely on common/i18n.py listing ko and ja in LOCALES (normalize / pick_locale / explicit_locale answering 'ko' and 'ja'): the picker of those modules takes the
already-normalized locale from i18n.pick_locale, as the handlers do.
"""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

from common import ai_consent, consents, eta, experimental_refund, feedback, first_video, i18n, looks, ops_switches, pay_consent, presenter_humans, pricing_labels  # noqa: E402
from common import safety, safety_judge, template_suggest, templates  # noqa: E402
from lv import eta as lv_eta  # noqa: E402
from share import share_page, share_report, share_watch  # noqa: E402

HANGUL = re.compile(r"[가-힣]")
JAPANESE = re.compile(r"[぀-ヿ一-鿿]")
PARAM = re.compile(r"\{(\w+)\}")
KOJA_TAGS = (("ko", "ko"), ("ko-KR", "ko"), ("ja", "ja"), ("ja-JP", "ja"))
LAMBDAS = os.path.join(os.path.dirname(__file__), "..", "lambdas")


def _script_ok(lang: str, text: str) -> bool:
    return bool(HANGUL.search(text)) if lang == "ko" else bool(JAPANESE.search(text)) and not HANGUL.search(text)


def _check_table(name: str, table: dict) -> None:
    """table: {lang: text} or {lang: {key: text}}; ko and ja must cover every English key with the same placeholders."""
    en = table["en"]
    for lang in ("ko", "ja"):
        assert lang in table, (name, lang)
        other = table[lang]
        if isinstance(en, dict):
            assert set(other) >= set(en), (name, lang, sorted(set(en) - set(other)))
            pairs = [(k, en[k], other[k]) for k in en]
        else:
            pairs = [("", en, other)]
        for k, e, o in pairs:
            assert isinstance(o, str) and o.strip(), (name, lang, k)
            assert sorted(PARAM.findall(o)) == sorted(PARAM.findall(e)), (name, lang, k)
            assert _script_ok(lang, o), (name, lang, k, o)


def _load(rel: str) -> dict:
    with open(os.path.join(LAMBDAS, rel), encoding="utf-8") as fh:
        return json.load(fh)


# ----------------------------------------------------------------------------- every extended table
def test_pricing_labels():
    _check_table("pricing_labels", {"en": pricing_labels.EN, "ko": pricing_labels.KO, "ja": pricing_labels.JA})
    labels = pricing_labels.labels()
    assert set(labels) == {"en", "es", "ko", "ja"} and labels["en"] == pricing_labels.EN and labels["es"] == pricing_labels.ES


def test_pay_consent_texts():
    for i, box in enumerate(pay_consent.BOXES):
        _check_table(f"pay_consent.BOXES[{i}]", box)
    _check_table("pay_consent.REFUND_POLICY", pay_consent.REFUND_POLICY)
    _check_table("pay_consent.CHECKOUT_NOTE", pay_consent.CHECKOUT_NOTE)
    for lang in ("ko", "ja"):   # the facts the English text promises are in the translation
        assert "14" in pay_consent.REFUND_POLICY[lang] and "hello@videomk.com" in pay_consent.REFUND_POLICY[lang] and "hello@videomk.com" in pay_consent.CHECKOUT_NOTE[lang]
        assert len(pay_consent.CHECKOUT_NOTE[lang]) <= 1200   # Stripe custom_text.submit.message
    assert pay_consent.VERSION == "2026-12-03.1"   # adding languages does not change the recorded version


def test_ai_consent_texts():
    for p in ai_consent.PROVIDERS:
        _check_table(f"ai_consent.{p['id']}", p["what"])
    assert ai_consent.PRIVACY_URL["ko"] == "https://videomk.com/ko/privacy" and ai_consent.PRIVACY_URL["ja"] == "https://videomk.com/ja/privacy"


def test_small_tables():
    _check_table("ops_switches.MESSAGES", ops_switches.MESSAGES)
    _check_table("eta.NOTE", eta.NOTE)
    _check_table("lv.eta.NOTE", lv_eta.NOTE)
    _check_table("lv.eta.SHORT_NOTE", lv_eta.SHORT_NOTE)
    _check_table("share_page.STRINGS", share_page.STRINGS)
    _check_table("share_page.OFF", share_page.OFF)
    _check_table("share_page.REPORT_LINK", share_page.REPORT_LINK)
    _check_table("share_report.STRINGS", share_report.STRINGS)
    assert share_page.OG_LOCALE["ko"] == "ko_KR" and share_page.OG_LOCALE["ja"] == "ja_JP"
    for rule, line in template_suggest.LINES.items():
        _check_table(f"template_suggest.LINES[{rule}]", line)


def test_templates_catalog_has_ko_and_ja():
    cat = _load("common/data/templates_catalog.json")
    assert not templates.validate_catalog(cat)
    for t in cat["templates"]:
        for k in ("name", "promise", "scaffold"):
            _check_table(f"{t['id']}.{k}", t[k])
        for sl in t["slots"]:
            _check_table(f"{t['id']}.slot.{sl['id']}", sl["label"])
        for lang in ("ko", "ja"):
            kws = t["keywords"][lang]
            assert kws and all(_script_ok(lang, k) for k in kws), (t["id"], lang)
            assert 10 <= len(t["scaffold"][lang]) <= 160 and "[" not in t["scaffold"][lang]


def test_validator_still_requires_only_en_and_es():
    cat = _load("common/data/templates_catalog.json")
    for t in cat["templates"]:
        for k in ("name", "promise", "scaffold", "keywords"):
            t[k].pop("ko"), t[k].pop("ja")
        for sl in t["slots"]:
            sl["label"].pop("ko"), sl["label"].pop("ja")
    assert not templates.validate_catalog(cat)
    templates.set_override(cat)
    try:   # a catalog without ko and ja (an older S3 copy) still serves a Korean app, in English
        items = templates.capabilities("ko", {"templates_enabled": True})["items"]
        en = {t["id"]: t for t in cat["templates"]}
        assert items and all(it["name"] == en[it["id"]]["name"]["en"] and it["scaffold"] == en[it["id"]]["scaffold"]["en"] and it["keywords"] == en[it["id"]]["keywords"]["en"] for it in items)
    finally:
        templates.set_override(None)


def test_first_video_starters_have_ko_and_ja():
    for s in _load("common/first_video_starters.json")["starters"]:
        _check_table(f"starter.{s['id']}.title", s["title"])
        _check_table(f"starter.{s['id']}.prompt", s["prompt"])
        assert first_video.starter_for_prompt(s["prompt"]["ko"]) == s["id"] and first_video.starter_for_prompt(s["prompt"]["ja"]) == s["id"]


def test_presenter_roles_have_ko_and_ja():
    import capabilities_api
    from engine import presenter_policy as pp
    for cid in pp.ORDER:
        _check_table(f"role.{cid}", {"en": pp.CAST[cid]["role"]["en"], **capabilities_api.CAST_ROLES_KOJA[cid]})
    for cid in presenter_humans.IDS:
        _check_table(f"role.{cid}", {"en": presenter_humans.HUMANS[cid]["role"]["en"], **presenter_humans.ROLE_KOJA[cid]})
        assert set(presenter_humans.HUMANS[cid]["role"]) == {"en", "es"}   # the role shared with the engine is untouched


def test_feedback_accepts_ko_and_ja():
    assert set(feedback.LOCALES) == {"en", "es", "ko", "ja"}


# ----------------------------------------------------------------------------- pickers that read the raw tag themselves (no dependency on common/i18n.py)
@pytest.mark.parametrize("tag,lang", KOJA_TAGS)
def test_self_normalizing_pickers(tag, lang):
    assert pay_consent.lang(tag) == lang
    t = pay_consent.texts(tag)
    assert t["version"] == pay_consent.VERSION and t["boxes"] == [b[lang] for b in pay_consent.BOXES] and t["refund_policy"] == pay_consent.REFUND_POLICY[lang]
    assert pay_consent.checkout_note(tag) == pay_consent.CHECKOUT_NOTE[lang]
    assert templates._lang(tag) == lang   # noqa: SLF001
    assert eta.note(1200, 1500, tag) == eta.NOTE[lang].format(lo=20, hi=25)
    assert lv_eta.note(1200, 1500, tag) == lv_eta.NOTE[lang].format(lo=20, hi=25) and _script_ok(lang, lv_eta.note(60, 90, tag))
    ev = {"headers": {"accept-language": f"{tag},en;q=0.8"}}
    assert share_watch._lang(ev) == lang and share_report._lang(None, ev) == lang and share_report._lang(lang) == lang   # noqa: SLF001
    assert templates.stats_row({"id": "slides", "version": 1, "touched": []}, "created", "v1", locale=tag)["loc"] == lang


def test_self_normalizing_pickers_fall_back_to_english():
    assert pay_consent.lang("fr") == "en" and pay_consent.texts("fr")["boxes"] == [b["en"] for b in pay_consent.BOXES]
    assert templates._lang("fr-FR") == "en" and eta.note(1200, 1500, "fr") == eta.NOTE["en"].format(lo=20, hi=25)   # noqa: SLF001
    ev = {"headers": {"accept-language": "fr-FR,fr;q=0.9"}}
    assert share_watch._lang(ev) == "en" and share_report._lang(None, ev) == "en"   # noqa: SLF001
    for tag in ("en", "es", "es-MX"):   # unchanged
        assert pay_consent.lang(tag) == ("es" if tag.startswith("es") else "en")


def test_share_pages_in_ko_and_ja():
    tok = "A" * 22
    for lang, html_lang in (("ko", "ko"), ("ja", "ja"), ("fr", "fr"), ("zh", "en")):
        page = share_page.render(host="share.videomk.com", token=tok, title="T", language=lang, report_link=True)
        assert f'<html lang="{html_lang}">' in page
        if lang in ("ko", "ja"):
            assert share_page.STRINGS[lang]["cta"] in page and share_page.REPORT_LINK[lang] in page and f"l={lang}" in page and share_page.OG_LOCALE[lang] in page
        off = share_page.render_off(lang)
        assert share_page.OFF.get(lang, share_page.OFF["en"])["title"] in off
    for lang in ("ko", "ja"):
        body = share_report.form(tok, lang)["body"]
        assert share_report.STRINGS[lang]["send"] in body and f'<html lang="{lang}">' in body


def test_template_suggestion_reads_korean_and_japanese_requests():
    cat = _load("common/data/templates_catalog.json")
    ko = template_suggest.suggest_template(None, "가족 여행 추억 결혼식 사진으로 영상을 만들어 주세요", catalog=cat)
    ja = template_suggest.suggest_template(None, "家族旅行の思い出と誕生日の動画を作りたい", catalog=cat)
    assert ko and ko["template"] == "family_trip" and ja and ja["template"] == "family_trip"
    assert ko["line"]["ko"] == template_suggest.LINES["T1"]["ko"].format(name="가족 여행") and ja["line"]["ja"].startswith("「家族旅行」")
    assert template_suggest.suggest_template(None, "가족 여행", catalog=cat) is None   # too short
    en = template_suggest.suggest_template(None, "make a video of our family trip memories from the wedding", catalog=cat)
    assert en and en["line"]["en"] == template_suggest.LINES["T1"]["en"].format(name="Family trip") and set(en["line"]) == {"en", "es", "ko", "ja"}


def test_script_language_guess():
    assert looks.script_lang("가족 여행 동영상") == "ko" and looks.script_lang("家族旅行の動画") == "ja" and looks.script_lang("A video about Seoul 서울") is None
    assert looks.script_lang("How a rainbow forms") is None and looks.script_lang("Cómo se forma un arcoíris") is None
    assert looks.guess_lang("무지개가 생기는 원리") == "ko" and looks.guess_lang("虹ができるしくみ") == "ja" and looks.guess_lang("x", "ja") == "ja"
    assert looks.guess_lang("Las noticias de hoy en dibujos animados") == "es" and looks.guess_lang("the news today") == "en"
    assert safety.guess_language("무지개가 생기는 원리") == "ko" and safety.guess_language("虹ができるしくみ") == "ja"


def test_experimental_refund_date():
    at = 1796342400   # 2026-12-04T00:00:00Z
    assert experimental_refund._date(at, "ko") == "2026년 12월 4일" and experimental_refund._date(at, "ja") == "2026年12月4日"   # noqa: SLF001
    assert experimental_refund._date(at, "en") == "4 Dec 2026" and experimental_refund._date(at, "es") == "4 dic 2026" and experimental_refund._date(at, "fr") == "4 Dec 2026"   # noqa: SLF001


# ----------------------------------------------------------------------------- NEEDS_I18N: pickers fed by i18n.pick_locale (common/i18n.LOCALES must list ko and ja)
def _loc(tag: str) -> str:
    return i18n.pick_locale({"headers": {"X-Locale": tag}})


@pytest.mark.parametrize("tag,lang", KOJA_TAGS)
def test_pickers_fed_by_pick_locale(tag, lang):   # NEEDS_I18N
    loc = _loc(tag)
    assert loc == lang
    cfg = {"ai_consent_version": 1, "ai_consent_required": False}
    st = ai_consent.status("u", loc, cfg, None, read=False)
    assert [p["what"] for p in st["providers"]] == [p["what"][lang] for p in ai_consent.PROVIDERS] and st["privacy_url"] == ai_consent.PRIVACY_URL[lang]
    assert consents.status("u", loc, {}, read=False)["privacy_url"] == f"https://videomk.com/{lang}/privacy"
    ops_switches.set_state({})
    try:
        assert ops_switches.message(loc) == ops_switches.MESSAGES[lang]
    finally:
        ops_switches.set_state(None)
    assert experimental_refund._date(1796342400, loc).startswith("2026")   # noqa: SLF001
    st0 = first_video.starters(loc)[0]
    assert _script_ok(lang, st0["tag"]) and st0["prompt"] == first_video.starters("en")[0]["prompt"]   # prompts stay English until the ko/ja ones are vetted and narration is on
    assert _script_ok(lang, safety_judge.soft_message(loc)) and _script_ok(lang, safety.blocked_message(loc))
    items = templates.capabilities(loc, {"templates_enabled": True})["items"]
    assert items and all(_script_ok(lang, it["name"]) and _script_ok(lang, it["scaffold"]) for it in items)


def test_presenter_cast_roles_by_locale():   # NEEDS_I18N for the locale; the roles themselves are local tables
    import capabilities_api
    for tag, lang in KOJA_TAGS + (("fr", "en"),):
        p = capabilities_api.presenter(_loc(tag), True, presenter_humans.IDS)
        roles = {c["id"]: c["role"] for c in p["cast"]}
        assert roles and all((_script_ok(lang, r) if lang != "en" else r.isascii()) for r in roles.values()), (tag, roles)


def test_pickers_fall_back_to_english_for_fr():
    loc = _loc("fr")
    assert loc == "en"
    cfg = {"ai_consent_version": 1, "ai_consent_required": False}
    assert ai_consent.status("u", "fr", cfg, None, read=False)["privacy_url"] == "https://videomk.com/privacy"
    assert consents.status("u", "fr", {}, read=False)["privacy_url"] == "https://videomk.com/privacy"
    ops_switches.set_state({})
    try:
        assert ops_switches.message("fr") == ops_switches.MESSAGES["en"]
    finally:
        ops_switches.set_state(None)
    assert first_video.starters("fr")[0]["title"] == first_video.starters("en")[0]["title"]
    assert safety_judge.soft_message("fr") == safety_judge.soft_message("en") and safety.blocked_message("fr") == safety.blocked_message("en")
