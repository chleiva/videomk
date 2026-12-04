"""Korean and Japanese server-composed lines (common/lines_koja.py, 4 Dec 2026): the "We understood" lines (common/understood.py), the delivery record (common/delivery.py)
and the language names. Every en/es table entry has a ko and a ja text with the same placeholders; the lines compose in ko/ja; es and en (and any other locale) are unchanged."""
import json
import re

import pytest

from common import ai_knobs, creative_brief as cb, delivery, lang_names, lines_koja as kj, understood as un
from tests.test_delivery_defects_r493 import _every_entry

FLAGS = {"whiteboard": True, "cartoon": True, "presenters": True}
HANGUL = re.compile(r"[가-힣]")
JAPANESE = re.compile(r"[぀-ヿ一-鿿]")
KANA = re.compile(r"[぀-ヿ]")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,fr,de,it,pt,nl,pl,fi")
    cb.use(True)
    yield
    cb.use(None)
    ai_knobs.set({})


# ================================================================================================ the data: complete, same placeholders, the right script
NESTED = [   # (name, the module's en/es table, the ko/ja data)
    ("understood.TEXT", un.TEXT, kj.UNDERSTOOD_TEXT), ("understood.ACCENT_NAMES", un.ACCENT_NAMES, kj.ACCENT_NAMES), ("understood.COLOURS", un.COLOURS, kj.COLOURS),
    ("delivery.REASON_TEXT", delivery.REASON_TEXT, kj.REASON_TEXT), ("delivery.ELEMENT_NAMES", delivery.ELEMENT_NAMES, kj.ELEMENT_NAMES),
    ("delivery.SCENE_NAMES", delivery.SCENE_NAMES, kj.SCENE_NAMES), ("delivery.STRUCTURE_NAMES", delivery.STRUCTURE_NAMES, kj.STRUCTURE_NAMES),
    ("delivery.FIELD_NAMES", delivery.FIELD_NAMES, kj.FIELD_NAMES), ("delivery.LOOK_NAMES", delivery.LOOK_NAMES, kj.LOOK_NAMES),
    ("delivery.REUSE_TEXT", delivery.REUSE_TEXT, kj.REUSE_TEXT), ("delivery.REUSE_TITLE", delivery.REUSE_TITLE, kj.REUSE_TITLE),
    ("delivery.SHAPE_NAMES", delivery.SHAPE_NAMES, kj.SHAPE_NAMES),
]
FLAT = [
    ("delivery.APPLIED_TEXT", delivery.APPLIED_TEXT, kj.APPLIED_TEXT), ("delivery.AS_ASKED_TEXT", delivery.AS_ASKED_TEXT, kj.AS_ASKED_TEXT),
    ("delivery.LANGUAGE_TEXT", delivery.LANGUAGE_TEXT, kj.LANGUAGE_TEXT), ("delivery.LANGUAGE_VOICELESS_TEXT", delivery.LANGUAGE_VOICELESS_TEXT, kj.LANGUAGE_VOICELESS_TEXT),
    ("delivery.MUSIC_ON_TEXT", delivery.MUSIC_ON_TEXT, kj.MUSIC_ON_TEXT), ("delivery.MUSIC_MOOD_TEXT", delivery.MUSIC_MOOD_TEXT, kj.MUSIC_MOOD_TEXT),
    ("delivery.NARRATION_PART_NOT_CHECKED", delivery.NARRATION_PART_NOT_CHECKED, kj.NARRATION_PART_NOT_CHECKED),
]


def _placeholders(text):
    """The placeholder names of a text; an ICU plural block counts as its variable ("{n, plural, one {...} other {...}}" -> n)."""
    flat = re.sub(r"\{(\w+), plural,(?:[^{}]|\{[^{}]*\})*\}", r"{\1}", text)
    return set(re.findall(r"\{(\w+)\}", flat))


def _check(name, key, en, ko, ja):
    assert isinstance(ko, str) and isinstance(ja, str), (name, key)
    if not en:   # ("other": nothing to say in any language)
        assert ko == "" and ja == "", (name, key)
        return
    assert ko and ja, (name, key)
    assert _placeholders(ko) == _placeholders(en) == _placeholders(ja), (name, key, en, ko, ja)
    if re.search(r"[A-Za-z]", re.sub(r"\{[^{}]*\}", "", en)):   # a text with words (not only "{mood}: “{track}”.")
        assert HANGUL.search(ko) and not KANA.search(ko), (name, key, ko)
        assert JAPANESE.search(ja) and not HANGUL.search(ja), (name, key, ja)


@pytest.mark.parametrize("name,table,data", NESTED, ids=[n for n, _, _ in NESTED])
def test_every_entry_of_every_nested_table_has_korean_and_japanese(name, table, data):
    keys = [k for k, v in table.items() if "en" in v or "es" in v]
    assert keys
    for k in keys:
        assert k in data, (name, k)
        en = table[k].get("en") or table[k].get("es") or ""   # (SCENE_NAMES: many have only the Spanish word; the type is English as it is)
        _check(name, k, en if "en" in table[k] else k.replace("_", " "), data[k].get("ko"), data[k].get("ja"))
        assert table[k]["ko"] == data[k]["ko"] and table[k]["ja"] == data[k]["ja"]   # merged at import
    assert set(data) <= set(table), (name, set(data) - set(table))   # no stale translation


@pytest.mark.parametrize("name,table,data", FLAT, ids=[n for n, _, _ in FLAT])
def test_every_one_text_table_has_korean_and_japanese(name, table, data):
    _check(name, "", table["en"], data.get("ko"), data.get("ja"))
    assert table["ko"] == data["ko"] and table["ja"] == data["ja"]


def test_the_other_tables_the_lines_compose_from():
    assert set(kj.CLAIMS_PLAIN) | {"claims_not_checked"} == set(delivery.CLAIMS_PLAIN)
    for k, v in delivery.CLAIMS_PLAIN.items():
        _check("CLAIMS_PLAIN", k, v["en"], v["ko"], v["ja"])
    for loc in kj.LOCALES:
        assert set(kj.VALUE_TEXT[loc]) == set(delivery.VALUE_ES), loc   # every switch value worded
        assert all(v and (HANGUL.search(v) if loc == "ko" else JAPANESE.search(v)) or v == "3D" for v in kj.VALUE_TEXT[loc].values()), loc
        assert set(kj.UNITS[loc]) == {"s", "min", "min_s"} and set(kj.CLAIM_WORDS[loc]) == {"facts", "more", "quote", "sep"}


def test_language_names_in_korean_and_japanese():
    for code in lang_names.ENGLISH_NAME:
        ko, ja = kj.KOREAN_NAME[code], kj.JAPANESE_NAME[code]
        assert HANGUL.search(ko) and ko.endswith("어"), code   # every Korean name ends in 어 (a vowel): "{language}로" is always right
        assert JAPANESE.search(ja) and ja.endswith("語"), code
        assert kj.language_name(code, "ko") == ko and kj.language_name(code.upper() + "-XX", "ja") == ja
    assert kj.language_name("xx", "ko") == "" and kj.language_name("sv", "ja") == ""
    assert lang_names.name_of("es") == "Spanish" and lang_names.name_of("es", loc="es") == "español"   # unchanged


def test_no_korean_particle_whose_form_depends_on_the_placeholder():
    """은/는, 이/가, 을/를, 과/와, (으)로 change with the last sound of the word before them: never right after a placeholder (the counter 건 of {facts} is fixed; a language
    name always ends in 어, so "{language}로" is allowed)."""
    texts = [v["ko"] for _, _, d in NESTED for v in d.values()] + [d["ko"] for _, _, d in FLAT] + [v["ko"] for v in kj.REASON_TEXT.values()]
    for t in texts:
        bad = re.search(r"\{(?!facts\})(?!language\})\w+\}(?:은|는|이|가|을|를|과|와|로|으로)(?![가-힣])", t)
        assert not bad, t


def test_a_missing_korean_or_japanese_text_is_the_english_one_never_a_key_error():
    table = {"a": {"en": "One", "es": "Uno"}, "b": {"en": "Two", "es": "Dos"}}
    kj.merge(table, {"a": {"ko": "하나", "ja": "一つ"}, "stale": {"ko": "x", "ja": "y"}})
    assert table == {"a": {"en": "One", "es": "Uno", "ko": "하나", "ja": "一つ"}, "b": {"en": "Two", "es": "Dos", "ko": "Two", "ja": "Two"}}
    flat = {"en": "Hi", "es": "Hola"}
    kj.merge_flat(flat, {"ko": "안녕"})
    assert flat == {"en": "Hi", "es": "Hola", "ko": "안녕", "ja": "Hi"}


# ================================================================================================ the locale
@pytest.mark.parametrize("locale,want", [("ko", "ko"), ("ko-KR", "ko"), ("KO_kr", "ko"), ("ja", "ja"), ("ja_JP", "ja"), ("ja-JP", "ja"), ("es-MX", "es"), ("es", "es"),
                                         ("en", "en"), ("fr", "en"), ("", "en"), (None, "en"), ("kor", "ko")])
def test_the_locale_picks_korean_japanese_spanish_or_english(locale, want):
    assert un._loc(locale) == want and delivery._loc(locale) == want   # noqa: SLF001


# ================================================================================================ "We understood" in Korean and Japanese
def L(prompt, loc, options=None, **kw):
    return [(e["code"], e["line"]) for e in un.lines(prompt, options or {}, loc, flags=FLAGS, **kw)]


@pytest.mark.parametrize("prompt,code,ko,ja", [
    ("How tides work. No music please.", "music.off", "음악 없음", "音楽なし"),
    ("Explain inflation on a plain white background", "background.still.light", "밝은 단색 배경", "明るい無地の背景"),
    ("Explain black holes on a dark background", "background.dark", "어두운 배경", "暗い背景"),
    ("explain taxes, plain background", "background.still", "단색 배경", "無地の背景"),
    ("How a bill becomes law, as a whiteboard video", "look.whiteboard", "화이트보드 스타일", "ホワイトボードスタイル"),
    ("5 tips for better sleep", "structure.list", "5개 항목 리스트로 구성", "5項目のリスト形式"),
    ("The life of Marie Curie as a cartoon", "look.cartoon_in_style", "카툰은 스타일에서 선택해요", "カートゥーンはスタイルで選択します"),
    ("How bees make honey, with a British accent", "voice.accent", "영국식 억양", "イギリス英語のアクセント"),
    ("How bees make honey, with a female voice", "voice.gender.female", "여성 목소리", "女性の声"),
    ("How bees make honey, with upbeat music", "music_mood.upbeat", "경쾌한 음악", "軽快な音楽"),
    ("How tides work, for TikTok", "offer.platform.tiktok", "TikTok용 (9:16) 동영상으로 만들까요?", "TikTok向け (9:16) にしますか？"),
    ("A square video about how tides work", "offer.aspect.1:1", "정사각형 (1:1) 동영상으로 만들까요?", "正方形 (1:1) にしますか？"),
])
def test_one_line_per_field_in_korean_and_japanese(prompt, code, ko, ja):
    assert L(prompt, "ko-KR", app_locale="ko") == [(code, ko)]
    assert L(prompt, "ja_JP", app_locale="ja") == [(code, ja)]


def test_the_offer_action_the_setting_and_the_language_in_korean_and_japanese():
    (e,) = un.lines("How tides work, for TikTok", {}, "ko", flags=FLAGS)
    assert e["action"] == "적용" and un.lines("How tides work, for TikTok", {}, "ja", flags=FLAGS)[0]["action"] == "適用"
    assert L("Explain how tides work, narrated in Spanish", "ko", app_locale="ko") == [("language.asked", "언어: 스페인어")]
    assert L("Explain how tides work, narrated in Spanish", "ja", app_locale="ja") == [("language.asked", "言語：スペイン語")]
    assert L("Explain how tides work, narrated in Spanish", "ja", {"language": "fr"}, app_locale="ja") == [("language.setting", "言語：フランス語 (設定どおり)")]
    assert L("Explain taxes, with subtitles please", "ko", {"captions": False}) == [("captions.off.setting", "자막 없음 (내 설정)")]


def test_the_script_mode_lines_say_the_length_in_korean_and_japanese():
    view = {"mode": "creator_text", "seconds": 100, "source": "form"}
    assert un.script_line(view, "ko")["line"] == "내 글 그대로 (1분 40초)" and un.script_line(view, "ja")["line"] == "テキストをそのまま (1分40秒)"
    assert un.script_line({**view, "seconds": 45}, "ja")["line"] == "テキストをそのまま (45秒)"
    long = un.script_line({"mode": "creator_text", "seconds": 790, "too_long": True, "max_minutes": 12}, "ko")
    assert long["line"] == "글이 약 14분 분량이에요. 동영상은 최대 12분까지예요" and long["answers"][0]["label"] == "이 내용으로 동영상 만들기"
    ask = un.script_line({"mode": "ask"}, "ja")
    assert ask["line"] == "テキストをそのまま使いますか？" and [a["label"] for a in ask["answers"]] == ["そのまま", "この内容で動画を作成"]
    assert un.script_line(view, "en")["line"] == "Your text, as written (1 min 40 s)" and un.script_line(view, "es")["line"] == "Tu texto, tal como está (1 min 40 s)"


@pytest.mark.parametrize("entry,ko,ja", [
    ({"field": "music", "status": "applied", "asked": "none", "delivered": "none", "source": "form"}, "음악 없음", "音楽なし"),
    ({"field": "language", "status": "applied", "asked": "es", "delivered": "es", "source": "form"}, "언어: 스페인어", "言語：スペイン語"),
    ({"field": "pictures", "status": "applied", "asked": "own media only", "delivered": "own media only", "source": "form"}, "내 사진과 동영상만", "自分の写真と動画のみ"),
    ({"field": "aspect", "status": "not_available", "asked": "9:16", "source": "words", "reason": "platform_in_form"}, "세로형 (9:16)", "縦型 (9:16)"),
    ({"field": "voice", "status": "adapted", "asked": "Lucia", "delivered": "Lupe", "source": "form", "reason": "voice_other_language"}, "목소리", "声"),
    ({"field": "unmapped", "status": "not_available", "asked": "drum roll", "source": "words", "reason": "not_possible_yet"}, "다른 요청", "その他のご要望"),
    ({"field": "elements.chart", "status": "adapted", "asked": "chart", "reason": "scene_invalid"}, "장면", "シーン"),
    ({"field": "facts.unverified", "status": "not_checked", "reason": "claims_unverified", "n": 2}, "사실 확인", "事実確認"),
])
def test_the_title_of_an_entry_in_korean_and_japanese(entry, ko, ja):
    assert un.title(entry, "ko-KR") == ko and un.title(entry, "ja_JP") == ja


# ================================================================================================ the delivery record in Korean and Japanese
def _view(rec, loc):
    return delivery.view({"status": "COMPLETE", "delivery": json.dumps(rec)}, loc)


@pytest.mark.parametrize("loc", ["ko", "ja"])
def test_every_entry_of_every_kind_has_a_korean_or_japanese_line_and_title(loc):
    entries = _every_entry()
    out = []
    for i in range(0, len(entries), 20):
        out += _view(entries[i:i + 20], loc)["delivery"]
    assert len(out) == len(entries)
    script = HANGUL if loc == "ko" else JAPANESE
    for e in out:
        assert e.get("line") and e.get("title") and "{" not in e["line"] and "#" not in e["line"], e
        assert script.search(e["line"]) and script.search(e["title"]), e
        assert e["line"].endswith("." if loc == "ko" else "。"), e["line"]


@pytest.mark.parametrize("loc,want", [
    ("ko", ["음악: 없음.", "자막: 꺼짐.", "내레이션: 없음.", "속도: 더 빠르게.", "출처: 웹 페이지, Wikipedia.", "동영상에 배경 음악이 있어요."]),
    ("ja", ["音楽：なし。", "字幕：オフ。", "ナレーション：なし。", "話す速さ：速め。", "出典：ウェブページ、Wikipedia。", "動画にはBGMが入っています。"]),
])
def test_the_switch_values_are_korean_and_japanese_words(loc, want):
    rec = [{"field": "music", "status": "applied", "asked": "none", "delivered": "none", "source": "form"},
           {"field": "captions", "status": "applied", "asked": "off", "delivered": "off", "source": "form"},
           {"field": "narration", "status": "applied", "asked": "none", "delivered": "none", "source": "words"},
           {"field": "pace", "status": "applied", "asked": "faster", "delivered": "faster", "source": "words"},
           {"field": "source", "status": "applied", "asked": "url", "delivered": "web page, Wikipedia", "source": "words"}]
    got = [delivery.line(e, loc) for e in rec] + [delivery.line({"field": "music", "status": "applied", "asked": "music", "delivered": "music", "source": "words"}, loc)]
    assert got == want


def test_composed_delivery_lines_in_korean_and_japanese():
    claims = {"field": "facts.unverified", "status": "not_checked", "reason": "claims_not_checked", "n": 5, "claims": ["Rosa's Bakery", "Mill Street", "1902"]}
    assert delivery.line(claims, "ko") == "사실 5건을 확인하지 못했어요: “Rosa's Bakery”, “Mill Street”, “1902” 외 2건."
    assert delivery.line(claims, "ja") == "5件の事実を確認できませんでした：「Rosa's Bakery」、「Mill Street」、「1902」ほか2件。"
    assert delivery.line({**claims, "claims": ["Mill Street"], "n": 1}, "ja") == "1件の事実を確認できませんでした：「Mill Street」。"
    assert delivery.line({"field": "facts.unverified", "status": "not_checked", "reason": "claims_not_checked", "scenes": 1}, "ko") == "내레이션 일부를 확인하지 못했어요."
    lang = {"field": "language", "status": "applied", "asked": "ja", "delivered": "ja", "source": "form"}
    assert delivery.line(lang, "ko") == "동영상은 일본어 내레이션이에요." and delivery.line(lang, "ja") == "動画のナレーションは日本語です。"
    assert delivery.line({**lang, "voiceless": True}, "ko") == "자막과 화면의 글자는 일본어로 표시돼요."
    chart = {"field": "elements.chart", "status": "adapted", "asked": "chart", "reason": "scene_invalid"}
    assert delivery.line(chart, "ko") == "차트 장면을 제대로 그리지 못해 텍스트 카드로 보여 줘요."
    assert delivery.line(chart, "ja") == "グラフのシーンを正しく描けなかったため、テキストカードで表示しています。"
    assert delivery.line({**chart, "asked": None}, "ja").startswith("シーンのシーン") and delivery.line({**chart, "asked": None}, "en").startswith("A scene scene")   # no type named: the word "scene" (as en/es did)
    assert delivery.line({**chart, "asked": "nueva", "field": "elements.nueva"}, "ko").startswith("nueva 장면")   # an unknown type is named as it is
    st = {"field": "structure", "status": "not_checked", "asked": "list of 5", "source": "words", "reason": "structure_noted"}
    assert delivery.line(st, "ko") == "요청 내용(5개 항목 리스트)은 대본 작가에게 전달했어요." and delivery.line(st, "ja") == "ご希望の内容（5項目のリスト）は台本担当に伝えました。"
    look = {"field": "look", "status": "applied", "delivered": "whiteboard", "source": "product", "reason": "look_first_video"}
    assert delivery.line(look, "ko") == "첫 동영상이라 화이트보드 스타일로 만들었어요." and delivery.line(look, "ja") == "最初の動画なのでホワイトボードスタイルにしました。"
    el = {"field": "elements.map", "status": "adapted", "asked": "no map", "reason": "element_refused_swapped"}
    assert delivery.line(el, "ko") == "이 요소(지도)는 넣지 말라고 하셔서, 그런 종류의 장면은 다른 방식으로 보여 줘요."


def test_reuse_lines_dates_and_plurals_in_korean_and_japanese():
    shape = {"field": "made_from", "status": "applied", "reason": "reuse_shape", "delivered": "9:16", "from_date": "2026-12-04"}
    assert delivery.line(shape, "ko") == "2026년 12월 4일에 만든 동영상을 바탕으로 만들었어요: 같은 이미지와 대본, 새 화면 비율(세로형 9:16)."
    assert delivery.line(shape, "ja") == "2026年12月4日の動画をもとに作成しました：同じ画像と台本で、新しい縦横比（縦型 9:16）。"
    assert delivery.line({**shape, "reason": "reuse_language", "delivered": "es"}, "ko").endswith("새 언어(스페인어).")
    clip = {"field": "made_from", "status": "applied", "reason": "shorts_clip", "delivered": "65-95", "from_date": "2026-01-09"}
    assert delivery.line(clip, "ja") == "2026年1月9日の動画から切り出しました：録画の1:05から1:35まで、全体を表示しています。"
    for n, ko, ja in ((1, "이미지 1개가", "画像1枚の"), (3, "이미지 3개가", "画像3枚の")):
        e = {"field": "pictures", "status": "adapted", "reason": "reuse_pictures_found_again", "n": n}
        assert ko in delivery.line(e, "ko") and ja in delivery.line(e, "ja")
    assert delivery.line({"field": "pictures", "status": "adapted", "reason": "reuse_numbers_changed", "n": 2}, "ja").startswith("2シーンの数字を")
    assert delivery._date("2026-12-04", "ko") == "2026년 12월 4일" and delivery._date("2026-12-04", "ja") == "2026年12月4日"   # noqa: SLF001
    assert delivery._date("2026-13-04", "ja") == "2026-13-04" and delivery._date("soon", "ko") == "soon"   # noqa: SLF001
    assert delivery._title({"field": "made_from"}, "ko-KR") == {"title": "기존 동영상으로 만듦"}   # noqa: SLF001


def test_the_one_background_row_in_korean_and_japanese():
    rec = [{"field": "background_motion", "status": "applied", "asked": "still", "delivered": "still", "source": "words", "evidence": "plain"},
           {"field": "background_colour", "status": "applied", "asked": "light", "delivered": "light", "source": "words", "evidence": "white"}]
    (ko,) = _view(rec, "ko")["delivery"]
    (ja,) = _view(rec, "ja")["delivery"]
    assert (ko["title"], ko["line"]) == ("밝은 단색 배경", "요청대로 만들었어요: 밝은 단색 배경.")
    assert (ja["title"], ja["line"]) == ("明るい無地の背景", "ご希望どおりに作成しました：明るい無地の背景。")


# ================================================================================================ English and Spanish unchanged; any other locale is English
def test_spanish_and_english_lines_are_unchanged_and_another_locale_is_english():
    assert L("How tides work. No music please.", "es") == [("music.off", "Sin música")]
    assert L("Explain inflation on a plain white background", "fr") == L("Explain inflation on a plain white background", "en") == [("background.still.light", "Plain light background")]
    shape = {"field": "made_from", "status": "applied", "reason": "reuse_shape", "delivered": "9:16", "from_date": "2026-12-04"}
    assert delivery.line(shape, "es") == "Hecho a partir de tu video del 4 dic 2026: mismas imágenes y guion, nuevo formato (vertical 9:16)."
    assert delivery.line(shape, "de") == delivery.line(shape, "en") == "Made from your video of 4 Dec 2026: same pictures and script, new shape (vertical 9:16)."
    claims = {"field": "facts.unverified", "status": "not_checked", "reason": "claims_not_checked", "n": 4, "claims": ["a", "b", "c"]}
    assert delivery.line(claims, "es") == "No pudimos comprobar 4 datos: “a”, “b”, “c” y 1 más."
    assert delivery.line(claims, "pt") == "We could not check 4 facts: “a”, “b”, “c” and 1 more."
    for n, want in ((1, "One picture of the first video had expired and was found again."), (2, "2 pictures of the first video had expired and were found again.")):
        assert delivery.line({"field": "pictures", "status": "adapted", "reason": "reuse_pictures_found_again", "n": n}, "en") == want
    entries = _every_entry()[:20]
    assert _view(entries, "it") == _view(entries, "en") and _view(entries, None) == _view(entries, "en")
    assert _view(entries, "es-MX") == _view(entries, "es")
