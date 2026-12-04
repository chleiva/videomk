"""Korean and Japanese, the text side (knob `narration_cjk_on`, docs/LANGUAGES.md): request language, budgets in characters, timing pieces, numbers, speech marks.
Deterministic: no model, no network. Every string is benign (trains, weather, cooking, schools). With the knob OFF nothing changes for the nine languages."""
import json

import pytest

from common import lang_names
from engine import align, cjk_text, format_options, language, length, narration_language, plan as plan_mod, pronounce, quality, speech_marks, voices
from engine.v3.prompts import snippets

NINE = ["en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi"]

KO = [
    "서울 지하철의 역사에 대한 짧은 영상을 만들어 주세요.",
    "김치를 만드는 방법을 쉽게 설명해 주세요.",
    "제주도의 날씨와 계절에 대해 알려 주세요.",
    "초등학생을 위한 태양계 이야기를 만들어 주세요.",
    "KTX 고속열차가 어떻게 달리는지 보여 주세요.",
    "비빔밥의 재료와 만드는 순서를 소개해 주세요.",
    "우리 학교 도서관을 소개하는 영상이 필요해요.",
    "봄에 피는 꽃들에 대해 이야기해 주세요.",
    "Samsung 공장에서 반도체가 만들어지는 과정을 설명해 주세요.",
    "부산 바다와 항구의 하루를 담은 영상을 만들어 주세요.",
    "한글이 만들어진 이야기를 알려 주세요.",
]
JA = [
    "東京の電車の歴史について短い動画を作ってください。",
    "おいしいカレーの作り方を説明してください。",
    "北海道の冬の天気について教えてください。",
    "小学生向けに太陽系の話をしてください。",
    "新幹線がどうやって速く走るのか見せてください。",
    "お寿司の材料と作り方を紹介してください。",
    "私たちの学校の図書館を紹介する動画がほしいです。",
    "春に咲く花についてお話ししてください。",
    "Toyotaの工場で車が作られる流れを説明してください。",
    "京都のお寺と庭園の一日を動画にしてください。",
    "ひらがなとカタカナの違いを教えてください。",
]
LATIN = {"en": "Explain how the trains of the city work and why they are on time", "es": "Explica cómo funcionan los trenes de la ciudad y por qué son puntuales",
         "fr": "Explique comment les trains de la ville sont toujours à l'heure pour les écoles", "de": "Erkläre wie die Züge der Stadt funktionieren und warum sie pünktlich sind",
         "it": "Spiega come funzionano i treni della città e perché sono puntuali", "pt": "Explique como funcionam os trens da cidade e por que são pontuais",
         "nl": "Leg uit hoe de treinen van de stad werken en waarom ze op tijd zijn", "pl": "Wyjaśnij jak działają pociągi w mieście i dlaczego są punktualne",
         "fi": "Selitä miten kaupungin junat toimivat ja miksi ne ovat ajallaan"}


@pytest.fixture
def cjk_off(monkeypatch):
    monkeypatch.delenv("NARRATION_CJK", raising=False)
    monkeypatch.setenv("VIDEO_LANGUAGES", ",".join(NINE))
    if hasattr(voices, "set_cjk"):
        voices.set_cjk(None)


@pytest.fixture
def cjk_on(monkeypatch):
    monkeypatch.setenv("NARRATION_CJK", "1")
    monkeypatch.setenv("VIDEO_LANGUAGES", ",".join(NINE))
    if "ja" not in voices.LANGUAGES:   # (until engine/voices.py names Japanese)
        monkeypatch.setitem(voices.LANGUAGES, "ja", "Japanese")
    if "ja" not in voices.enabled():   # (until engine/voices.enabled reads the knob)
        monkeypatch.setattr(voices, "enabled", lambda: NINE + ["ko", "ja"])
    yield
    if hasattr(voices, "set_cjk"):
        voices.set_cjk(None)


# ----------------------------------------------------------------------------- the request's language
@pytest.mark.parametrize("text", KO)
def test_korean_requests_are_korean_with_the_knob_on(cjk_on, text):
    assert language.heuristic(text) == "ko" and not language.confidently_unsupported(text)


@pytest.mark.parametrize("text", JA)
def test_japanese_requests_are_japanese_with_the_knob_on(cjk_on, text):
    assert language.heuristic(text) == "ja" and not language.confidently_unsupported(text)


@pytest.mark.parametrize("text", KO + JA)
def test_with_the_knob_off_korean_and_japanese_are_what_they_were(cjk_off, text):
    assert language.heuristic(text) is None and language.confidently_unsupported(text)   # a script no enabled language uses: refused, as before


def test_kanji_alone_is_left_to_the_model(cjk_on):
    assert language.script_language("天気予報") is None and language.heuristic("天気予報") is None   # Chinese and Japanese share it


@pytest.mark.parametrize("code", NINE)
def test_the_nine_languages_are_detected_the_same_with_the_knob_on_or_off(monkeypatch, code):
    monkeypatch.setenv("VIDEO_LANGUAGES", ",".join(NINE))
    monkeypatch.delenv("NARRATION_CJK", raising=False)
    off = (language.heuristic(LATIN[code]), language.confidently_unsupported(LATIN[code]))
    monkeypatch.setenv("NARRATION_CJK", "1")
    monkeypatch.setattr(voices, "enabled", lambda: NINE + ["ko", "ja"])
    assert (language.heuristic(LATIN[code]), language.confidently_unsupported(LATIN[code])) == off


def test_an_ask_for_korean_or_japanese_counts_only_where_they_are_narrated(cjk_off, monkeypatch):
    for prompt in ("한국어로 설명해 주세요", "日本語でお願いします", "narrate it in Japanese please", "en coreano por favor"):
        assert narration_language.asked_language(prompt) is None
    monkeypatch.setattr(voices, "enabled", lambda: NINE + ["ko", "ja"])
    assert narration_language.asked_language("한국어로 설명해 주세요") == "ko"
    assert narration_language.asked_language("日本語でお願いします") == "ja"
    assert narration_language.asked_language("narrate it in Japanese please") == "ja"
    assert narration_language.asked_language("cuéntalo en coreano") == "ko"
    assert narration_language.asked_language("in English please") == "en"


def test_the_form_and_create_list_korean_and_japanese_only_with_the_knob(cjk_off, monkeypatch):
    monkeypatch.setenv("READY_LANGUAGES", ",".join(NINE))
    assert list(format_options.language_labels()) == NINE and format_options.ready_languages() == NINE
    assert not lang_names.has_voice("ko") and not lang_names.has_voice("ja") and lang_names.has_voice("fi")
    monkeypatch.setenv("NARRATION_CJK", "1")
    monkeypatch.setattr(voices, "cjk_on", lambda: True, raising=False)
    assert format_options.ready_languages() == NINE + ["ko", "ja"] and format_options.language_labels()["ja"] == "日本語"
    assert lang_names.has_voice("ko") and lang_names.has_voice("ja")
    assert [x["id"] for x in format_options.capabilities()["languages"]][-2:] == ["ko", "ja"]


def test_the_closing_card_line_is_in_japanese():
    assert language.made_with("ja") == "VideoMKで制作" and language.made_with("en") == "Made with VideoMK"


# ----------------------------------------------------------------------------- counting: characters, handed to the engine as word-equivalents
def test_characters_are_counted_without_spaces_and_punctuation():
    assert cjk_text.units("電車が出発します。") == 8
    assert cjk_text.units("기차가 떠납니다.") == 7
    assert cjk_text.units("JRの2026年") == 1 + 1 + 2 + 1   # JR 1, の 1, 2026 2, 年 1


def test_the_nine_languages_are_counted_in_words_exactly_as_before():
    for t in LATIN.values():
        assert cjk_text.count_words(t) == len(t.split()) and length.count_words(t) == len(t.split())
        assert cjk_text.text_cjk(t) is None
    beats = [{"narration": LATIN["fr"]}, {"narration": LATIN["de"], "silent": True}, {"narration": "Ça va très bien."}]
    assert plan_mod.spoken_words(beats) == len(LATIN["fr"].split()) + 4


def test_a_japanese_script_is_counted_in_word_equivalents():
    text = "東京駅からは毎朝たくさんの電車が出発します。" * 3
    eq = cjk_text.count_words(text)
    assert eq == round(cjk_text.units(text) / cjk_text.chars_per_word("ja"))
    assert cjk_text.to_chars(eq, "ja") == pytest.approx(cjk_text.units(text), abs=2)
    assert plan_mod.spoken_words([{"narration": text}]) == eq


def test_the_writer_is_given_characters_for_korean_and_japanese_and_words_for_the_rest():
    en = snippets.length_snippet(1.0, 0, "en")
    ja = snippets.length_snippet(1.0, 0, "ja")
    ko = snippets.length_snippet(1.0, 0, "ko")
    assert "words" in en and "characters" not in en
    assert "characters" in ja and " words" not in ja and "characters" in ko
    words = snippets.given_words(1.0, 0, "ja")
    assert f"about {cjk_text.to_chars(words, 'ja')})" in ja
    # the same speaking time as English: a 60 s Japanese script is about CHARS_PER_S x the seconds the English words take
    assert cjk_text.to_chars(plan_mod.expected_words(1.0, 0, "ja"), "ja") / cjk_text.CHARS_PER_S["ja"] == pytest.approx(plan_mod.expected_words(1.0, 0, "en") / cjk_text.EN_WORDS_PER_S, rel=0.02)


def test_repair_messages_are_said_in_characters():
    msg = "narration has 20 words; a narrated beat has 6 to 70 words"
    out = plan_mod.cjk_wording(msg, "ja")
    assert "words" not in out and "characters" in out and plan_mod.cjk_wording(msg, "en") == msg
    plan = {"beats": [{"narration": "電車が出発します。"}] * 3}
    m = plan_mod.length_problem(plan, 3.0, language="ja")
    assert m and "characters" in m and "words" not in m


# ----------------------------------------------------------------------------- sentences and the length fit
def test_japanese_and_korean_sentences():
    ja = "東京の駅では、毎朝たくさんの電車が出発します。新幹線は「のぞみ」と呼ばれています。夜は静かになります。"
    assert cjk_text.sentences(ja, "ja") == ["東京の駅では、毎朝たくさんの電車が出発します。", "新幹線は「のぞみ」と呼ばれています。", "夜は静かになります。"]
    assert "".join(length.sentences(ja)) == ja   # joined back without spaces
    ko = "매일 아침 기차가 떠납니다. 어떤 기차는 전국을 가로지릅니다. 모든 기차는 시간표를 따릅니다."
    assert len(length.sentences(ko)) == 3 and " ".join(length.sentences(ko)) == ko
    assert length.sentences("One two three four. Five six seven eight.") == ["One two three four.", "Five six seven eight."]


def test_the_length_fit_cuts_a_japanese_sentence_without_adding_spaces():
    s = "東京の駅では毎朝たくさんの電車が出発して多くの人が学校や会社へ向かいます。"
    plan = {"language": "ja", "beats": [{"narration": s * 2}, {"narration": s * 4}, {"narration": s * 2}]}
    rep = length.fit_script(plan, length.estimate_total(plan) * 0.7, min_beat_words=6)
    assert rep["cut_sentences"] >= 1 and " " not in plan["beats"][1]["narration"]


# ----------------------------------------------------------------------------- timing pieces
def test_japanese_is_timed_in_short_pieces_that_give_the_text_back():
    t = "東京の駅では、毎朝たくさんの電車が出発します。新幹線は「のぞみ」と呼ばれ、JR東日本の2026年の時刻表に従います。"
    pieces = cjk_text.ja_tokens(t)
    assert "".join(pieces) == t and all(len(p.rstrip("、。」")) <= cjk_text.MAX_UNIT for p in pieces)
    assert pieces[1] == "駅では、" and "「のぞみ」" in pieces and "2026" in pieces
    assert align._tokens(t) == pieces and align._tokens(" ".join(pieces)) == pieces
    assert align._tokens("Hello there, my friend.") == ["Hello", "there,", "my", "friend."]   # unchanged
    assert align._tokens("매일 아침 기차가 떠납니다.") == ["매일", "아침", "기차가", "떠납니다."]   # Korean: at spaces


def test_japanese_punctuation_is_a_pause_and_pieces_are_weighed_in_morae():
    words = align.estimate_words("電車が出発します。新幹線は速いです。", 4.0)
    assert [w[0] for w in words] == cjk_text.ja_tokens("電車が出発します。新幹線は速いです。")
    gap = [words[i + 1][1] - words[i][2] for i in range(len(words) - 1)]
    assert gap.index(max(gap)) == [w[0] for w in words].index("出発します。")   # the silence is after 。
    assert align.syllable_weight("出発します。") > align.syllable_weight("電車が") > align.syllable_weight("は")
    assert cjk_text.morae("ちょっと") == pytest.approx(3.0)   # ち, small ょ, small っ, と


def test_latin_alignment_weights_are_unchanged():
    assert align.syllable_weight("trains") == pytest.approx(1 + 0.03 * 6) and align.syllable_weight("기차가") > align.syllable_weight("기차")


# ----------------------------------------------------------------------------- numbers, fact-check candidates, pronunciation
def test_numbers_with_japanese_and_korean_units_are_fact_check_candidates():
    assert quality.number_candidates_lang("新幹線は1964年に開業し、毎日約300人の駅員が働きます。運賃は5000円です。", "ja") == ["1964 年", "300 人", "5000 円"]
    assert quality.number_candidates_lang("1950년에 문을 열었고 5만 명이 이용합니다.", "ko") == ["1950 년", "5 만"]
    assert quality.entity_candidates_lang("東京の駅", "ja") == []


def test_numbers_on_screen_use_the_decimal_point():
    from engine import numfmt
    assert numfmt.norm_lang("ja") == numfmt.norm_lang("ko") == "en"


def test_the_pronunciation_helper_makes_no_call_for_korean_or_japanese():
    called = []
    plan = {"language": "ja", "beats": [{"narration": "New York の駅について話します。"}]}
    assert pronounce.settle(plan, lambda s, u: called.append(1) or "{}") == {"asked": 0, "respelled": 0, "lines": 0} and not called and "say" not in plan


# ----------------------------------------------------------------------------- speech marks
def _marks(text, words, t0=0.05, step=0.3):
    out, pos = [], 0
    b = text.encode("utf-8")
    for k, w in enumerate(words):
        at = text.index(w, pos)
        pos = at + len(w)
        s, e = len(text[:at].encode("utf-8")), len(text[:at + len(w)].encode("utf-8"))
        out.append(json.dumps({"time": int((t0 + k * step) * 1000), "type": "word", "start": s, "end": e, "value": b[s:e].decode("utf-8")}, ensure_ascii=False))
    return "\n".join([json.dumps({"time": 0, "type": "sentence", "start": 0, "end": len(b), "value": text}, ensure_ascii=False)] + out)


def test_speech_marks_are_read_by_character_offsets_not_bytes():
    text = "東京の電車は速いです。"
    jl = _marks(text, ["東京", "の", "電車", "は", "速い", "です"])
    words = speech_marks.parse(jl, "word", text=text, total_s=2.0)
    assert [w[0] for w in words] == ["東京", "の", "電車", "は", "速い", "です"]
    assert words[0][1] == 0.05 and words[-1][2] == 2.0 and all(w[2] >= w[1] for w in words)
    assert speech_marks.parse(jl, "sentence", text=text)[0][0] == text
    times = speech_marks.piece_times(jl, text, cjk_text.ja_tokens(text), total_s=2.0)
    assert times[0] == 0.05 and all(t is not None for t in times) and times == sorted(times)
    assert speech_marks.chars_per_second(cjk_text.units(text), jl, total_s=2.0) == pytest.approx(10 / 1.95, rel=1e-3)
    assert speech_marks.read("not json\n\n") == []


# ----------------------------------------------------------------------------- recorded Japanese speech (tests/fixtures/speech/ja_*.json + .wav, captured with Polly word marks)
import glob  # noqa: E402
import os  # noqa: E402
import wave  # noqa: E402

import numpy as np  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "speech")
JA_FIXTURES = sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(FIX, "ja_*.json")) if os.path.exists(p[:-5] + ".wav"))


@pytest.mark.skipif(not JA_FIXTURES, reason="no recorded Japanese speech yet")
@pytest.mark.parametrize("name", JA_FIXTURES or ["none"])
def test_japanese_pieces_are_placed_from_the_audio_against_polly_word_marks(name):
    meta = json.load(open(os.path.join(FIX, name + ".json"), encoding="utf-8"))
    with wave.open(os.path.join(FIX, name + ".wav"), "rb") as w:
        sr = w.getframerate()
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    text = meta["text"]
    words, conf = align.align_words(samples, sr, text)
    pieces = cjk_text.ja_tokens(text)
    assert [w[0] for w in words] == pieces
    truth = speech_marks.piece_times([(m["word"], m["start"]) for m in meta["marks"]], text, pieces, total_s=samples.size / sr)
    err = np.array([abs(w[1] - t) for w, t in zip(words, truth) if t is not None])
    assert err.size and err.mean() < 0.15, (name, round(float(err.mean()), 3), round(float(err.max()), 3), conf)
