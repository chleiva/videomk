"""Korean and Japanese on screen (knob `narration_cjk_on`, docs/LANGUAGES.md): the bundled Noto faces, the face of a render, line breaking with kinsoku, the scene
labels, the board looks that cannot write these scripts, and that nothing changes for the nine Latin languages. Deterministic, no model, no network."""
import os

import pytest
from PIL import ImageFont

from engine import art_direction, assets, brand, canvas as canvas_mod, cjk_wrap, language as lang_mod, scene_i18n, text_fit, voice_data
from engine.renderer import Renderer
from engine.scenes import captions

FONTS = canvas_mod.FONT_DIR
FILES = [f for w in canvas_mod.CJK_WEIGHTS.values() for f in w.values()]
JA_SAMPLE = "毎朝、約300本の列車が中央駅を出発します。国全体を横断する列車もあれば、隣の町までしか行かない列車もあり、どの列車も数か月前に計画された時刻表に従っています。"
KANA = [chr(c) for c in range(0x3041, 0x3097)] + [chr(c) for c in range(0x30A1, 0x30FB)] + ["ー", "々", "、", "。", "「", "」"]
# benign Japanese sentences (trains, weather, cooking, school): the kinsoku corpus
JA_CORPUS = [
    JA_SAMPLE,
    "今日は朝から晴れていて、午後には少し風が強くなるでしょう。洗濯物は早めに取り込みましょう！",
    "「おいしいカレーの作り方」を紹介します。まず、玉ねぎをゆっくり炒めます。ちょっと待ってね。",
    "東京スカイツリーの高さは634メートルで、2012年に完成しました（電波塔として世界一の高さです）。",
    "学校の図書館には、約1万2000冊の本があります。毎週、ちょっとした実験をして、みんなでノートにまとめます。",
]
KO_CORPUS = [
    voice_data.SAMPLE["ko"],
    "오늘은 맑고 따뜻한 날씨가 이어지겠습니다. 오후에는 바람이 조금 강해질 수 있습니다.",
    "맛있는 김치찌개를 만드는 방법을 소개합니다. 먼저 돼지고기를 볶아 주세요!",
    "국립중앙박물관은서울에있는가장큰박물관입니다 그리고 많은 학생들이 방문합니다.",
]


def _has(path, ch):
    f = ImageFont.truetype(path, 48)
    return bytes(f.getmask(ch)) != bytes(f.getmask("\U0010FFFD")) or ch.isspace()


# ----------------------------------------------------------------------------- the files
def test_the_noto_faces_are_bundled_with_their_licence_and_fit_the_package():
    sizes = {f: os.path.getsize(os.path.join(FONTS, f)) for f in FILES}
    assert len(sizes) == 6 and all(0 < s < 3_500_000 for s in sizes.values())
    assert sum(sizes.values()) < 18_000_000   # 16.4 MB measured on 4 Dec 2026: the render functions ship engine/ whole (Lambda: 250 MB unzipped with the layers)
    for lic in ("NotoSansKR-OFL.txt", "NotoSansJP-OFL.txt"):
        assert "SIL OPEN FONT LICENSE" in open(os.path.join(FONTS, lic), encoding="utf8").read().upper()


@pytest.mark.parametrize("name", FILES)
def test_every_sample_character_has_a_real_glyph(name):
    path = os.path.join(FONTS, name)
    text = voice_data.SAMPLE["ko"] if "KR" in name else JA_SAMPLE + "".join(KANA)
    text += "ABCxyz0123456789.,!?%()-"
    missing = sorted({c for c in text if not _has(path, c)})
    assert not missing, missing


def test_the_japanese_face_has_every_kanji_of_jis_level_1_and_korean_every_hangul_syllable():
    jp = os.path.join(FONTS, "NotoSansJP-Regular.ttf")
    level1 = [chr(c) for c in range(0x4E00, 0xA000) if _euc_level1(chr(c))]
    assert len(level1) == 2965
    assert not [c for c in level1 if not _has(jp, c)]
    kr = os.path.join(FONTS, "NotoSansKR-Regular.ttf")
    assert not [chr(c) for c in range(0xAC00, 0xD7A4, 37) if not _has(kr, chr(c))]   # every 37th of the 11,172 syllables (all are in the subset; the sampling keeps the test fast)


def _euc_level1(ch):
    try:
        b = ch.encode("euc_jp")
    except UnicodeEncodeError:
        return False
    return len(b) == 2 and 0xB0 <= b[0] <= 0xCF


# ----------------------------------------------------------------------------- the face of a render
def test_the_face_follows_the_video_language_and_never_outlives_it():
    try:
        assert canvas_mod.set_script_face("ja") is True
        assert os.path.basename(canvas_mod.load_font("semibold", 40).path) == "NotoSansJP-SemiBold.ttf"
        assert canvas_mod.set_script_face("ko-KR") is True and os.path.basename(canvas_mod.load_font("bold", 40).path) == "NotoSansKR-Bold.ttf"
        for lang in ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi", None, ""):
            canvas_mod.set_script_face(lang)
            assert os.path.basename(canvas_mod.load_font("regular", 40).path) == "Inter-Regular.ttf"
    finally:
        canvas_mod.set_script_face(None)


def _titled(language="en", title="HELLO WORLD"):
    return {"fps": 30, "width": 1920, "height": 1080, "theme": "midnight", "captions": False, "language": language, "lead": None, "outro": False, "duration": 3.0,
            "scenes": [{"id": "s1", "type": "title", "start": 0.0, "duration": 3.0, "props": {"title": title, "subtitle": "a subtitle"}, "words": [], "transition": "none"}]}


def test_an_english_frame_is_byte_identical_before_and_after_a_japanese_render():
    before = Renderer(_titled(), draft=True).frame_at(2.0).tobytes()
    Renderer(_titled("ja", "列車の時刻表"), draft=True).frame_at(2.0)
    after = Renderer(_titled(), draft=True).frame_at(2.0).tobytes()
    assert before == after
    assert canvas_mod._SCRIPT is None


def test_a_brand_face_without_cjk_falls_back_to_the_noto_face_with_a_note():
    font, note = brand.settle_font("playfair", ["列車の時刻表"], language="ja")
    assert note and note["to"] == "noto_ja" and note["reason"] == "glyphs_missing"
    font, note = brand.settle_font("playfair", ["Ünïcödé café"], language="en")
    assert note is None   # the nine languages: as before


def test_a_character_outside_the_subset_is_noted_not_fatal():
    note = brand.script_face_note("ja", ["列車の時刻表", "𠮷野家"])   # 𠮷 (U+20BB7) is outside JIS X 0208
    assert note and "𠮷" in note["missing"] and note["face"] == "noto_ja"
    assert brand.script_face_note("ja", [JA_SAMPLE]) is None
    assert brand.script_face_note("en", ["anything"]) is None


# ----------------------------------------------------------------------------- line breaking
def _measure(lang, size):
    f = ImageFont.truetype(canvas_mod.script_face_path("semibold", lang), size)
    return f.getlength


@pytest.mark.parametrize("aspect,size,width", [("16:9", 46, 1480), ("9:16", 58, 836), ("1:1", 50, 856), ("4:5", 52, 856)])
@pytest.mark.parametrize("text", JA_CORPUS)
def test_japanese_lines_obey_kinsoku_and_keep_every_character(aspect, size, width, text):
    m = _measure("ja", size)
    for w in (width, width * 0.55, width * 0.33):
        lines = cjk_wrap.wrap(text, m, w)
        assert cjk_wrap.kinsoku_ok(lines), lines
        assert "".join(lines) == text.replace(" ", "")
        assert all(m(ln) <= w + size * 1.05 for ln in lines)   # at most one hung closing mark past the width
        for a, b in zip(lines, lines[1:]):
            assert not (a[-1].isascii() and a[-1].isalnum() and b[0].isascii() and b[0].isalnum()), (a, b)   # "634", "2012" are never cut


def test_japanese_line_capacity_by_shape():
    """The characters a caption line holds at the caption size of each shape (frame._CAPTION): the numbers docs/LANGUAGES.md gives."""
    got = {}
    for aspect, size, width in (("16:9", 46, 1480), ("9:16", 58, 836), ("1:1", 50, 856), ("4:5", 52, 856)):
        m = _measure("ja", size)
        got[aspect] = int(width // m("列"))
    assert got == {"16:9": 32, "9:16": 14, "1:1": 17, "4:5": 16}
    assert all(captions.JA_PAGE_CHARS[a] <= 2 * got[a] for a in got)


@pytest.mark.parametrize("text", KO_CORPUS)
def test_korean_breaks_at_spaces_and_inside_a_word_only_when_it_must(text):
    m = _measure("ko", 46)
    for w in (900, 500, 300):
        lines = cjk_wrap.wrap(text, m, w, "ko")
        assert "".join(lines).replace(" ", "") == text.replace(" ", "")
        words = text.split()
        for ln in lines:
            assert m(ln) <= w + 46
            for piece in ln.split():
                if piece not in words:   # a cut word: only one wider than the line
                    assert any(piece in wd and m(wd) > w for wd in words), (piece, w)
        assert cjk_wrap.kinsoku_ok(lines)


def test_korean_without_break_words_keeps_a_long_word_whole():
    m = _measure("ko", 46)
    lines = cjk_wrap.wrap(KO_CORPUS[3], m, 300, "ko", break_words=False)
    assert "국립중앙박물관은서울에있는가장큰박물관입니다" in lines


def test_latin_text_never_reaches_the_cjk_wrapper_and_wraps_as_before():
    for s in ("Every morning, about 300 trains leave the central station.", "Każdego ranka około 300 pociągów odjeżdża.", "Ünïcödé café — ça va?"):
        assert cjk_wrap.mode_of(s) is None
    m = lambda t, z: len(t) * z * 0.5   # noqa: E731
    assert text_fit.wrap_greedy(m, "one two three four five six", 10, 70) == ["one two three", "four five six"]


def test_canvas_and_fit_block_wrap_japanese_by_character():
    try:
        canvas_mod.set_script_face("ja")
        cv = canvas_mod.Canvas(1920, 1080, ss=1)
        lines = cv.wrap(JA_CORPUS[1], "bold", 60, 600)
        assert len(lines) > 1 and cjk_wrap.kinsoku_ok(lines) and "".join(lines) == JA_CORPUS[1]
        res = text_fit.fit_block(lambda t, z: cv.measure(t, "bold", z), JA_CORPUS[1], max_w=600, max_h=400, start=80, min_size=30)
        assert res.lines and cjk_wrap.kinsoku_ok(res.lines) and res.size >= 30
    finally:
        canvas_mod.set_script_face(None)


def test_japanese_caption_pages_count_characters_and_end_at_sentences():
    from engine import cjk_text
    pieces = cjk_text.ja_tokens(JA_SAMPLE)
    words = [(p, i * 0.3, i * 0.3 + 0.28) for i, p in enumerate(pieces)]
    assert captions.is_ja_page(words) and not captions.is_ja_page([("hello", 0, 1), ("world", 1, 2)])
    pages = captions.paginate_ja(words, 28)
    assert "".join(p for pg in pages for p, _, _ in pg) == JA_SAMPLE
    assert all(sum(len(p) for p, _, _ in pg) <= 28 + 4 for pg in pages)
    assert pages[0][-1][0].endswith("。")
    for text in JA_CORPUS:
        ws = [(p, 0.0, 0.1) for p in cjk_text.ja_tokens(text)]
        for limit in (14, 22, 28):
            assert all(pg[0][0][:1] not in cjk_wrap.NO_START for pg in captions.paginate_ja(ws, limit))   # no page starts with a closing mark or a small kana


def test_the_script_of_a_string_is_read_from_its_characters():
    assert cjk_wrap.mode_of(KO_CORPUS[1]) == "ko" and cjk_wrap.mode_of(JA_CORPUS[1]) == "ja" and cjk_wrap.mode_of("NASA 2026") is None
    assert all(cjk_wrap.mode_of(c) == "ko" for c in "가나다라힣")   # (no Hangul syllable is taken for a kanji)


# ----------------------------------------------------------------------------- words the engine writes itself
def test_scene_labels_description_and_closing_card_are_in_korean_and_japanese():
    for lang in ("ko", "ja"):
        assert all(lang in row for row in scene_i18n.WORDS.values())
        assert all(lang in row for row in scene_i18n.KICKERS.values()) and scene_i18n.chapter(lang)
        assert set(assets.labels(lang)) == {"credits", "sources", "intro"} and assets.labels(lang) != assets.labels("en")
        assert lang_mod.made_with(lang) != lang_mod.made_with("en")
    assert scene_i18n.text("example", "ja") == "例" and scene_i18n.text("example", "ko") == "예시"
    assert scene_i18n.text("of", "ko").format(a=3, b=10) == "10 중 3"
    assert scene_i18n.uses_term("光合成", "光合成は植物が行う働きです") and not scene_i18n.uses_term("光合成", "雨の日の散歩")
    assert scene_i18n.text("example", "fr") == "Exemple" and scene_i18n.lang_code("Spanish") == "es"   # the nine: as before


def test_no_board_look_for_korean_or_japanese():
    for lang in ("ko", "ja"):
        d = art_direction.decide("explain photosynthesis on a whiteboard", options={"look": "whiteboard"}, language=lang)
        assert d.look != "whiteboard" and not d.board
    d = art_direction.decide("explain photosynthesis", options={"look": "whiteboard"}, language="en")
    assert d.recipe == art_direction._decide("explain photosynthesis", options={"look": "whiteboard"}, language="en").recipe   # other languages: exactly as before
