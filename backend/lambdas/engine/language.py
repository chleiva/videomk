"""Which language a brief is written in, decided before anything else so research, script and voices all use it.

Cheap and deterministic first (common-word counts, free); a small model only when that is unsure (a few thousandths of a cent).
A video can be made in the languages enabled on this stage (`voices.enabled()`: server setting VIDEO_LANGUAGES, English and Spanish by default; French,
German, Italian, Portuguese, Dutch, Polish and Finnish where switched on: docs/LANGUAGES.md). Anything else is declined with a message that names what is
supported, instead of getting a video in the wrong language.
"""
import re
from typing import Any, Callable, Dict, Optional, Tuple

from . import voices
from .voices import LANGUAGES

# The commonest words of each language that are NOT also common in another one here ("de", "en", "la", "a", "o", "is", "me" belong to several and never decide).
_WORDS: Dict[str, set] = {
    "en": set("the and of to is are was were be what why how who which that this it for with on as by from at about explain tell make "
              "story history between your you can does do not into over than their have has".split()),
    "es": set("el los las unos unas y qué cómo por para con sobre historia explica explícame cuéntame hazme entre usted puede hace al se su sus "
              "más pero muy también cuál quién".split()),
    "fr": set("le les des du une est et pas pour avec dans sur quelle quel comment pourquoi histoire explique nous vous ce cette aux leur très où être".split()),
    "de": set("der die das und ist nicht ein eine einen mit für auf wie warum was wer über erkläre erklären geschichte zwischen wird sind auch dem den von zu im".split()),
    "it": set("il gli che non sono perché storia della delle degli nel nella spiega spiegami come cosa più anche questo questa tra".split()),
    "pt": set("os uma não são você como para com porque história explique entre mais também isso essa pelo pela nos nas seu sua em um".split()),
    "nl": set("het een en van niet zijn hoe waarom wat wie voor met op over leg uit geschiedenis tussen ook deze dit naar wordt".split()),
    "pl": set("jest nie się jak dlaczego co kto dla na oraz przez wyjaśnij historia między także ten ta czy są jego".split()),
    "fi": set("ja on ei miten miksi mikä kuka että tämä se kanssa selitä historia välillä myös ovat oli mitä".split()),
}
_EN, _ES = _WORDS["en"], _WORDS["es"]
# Only characters no other supported or common language uses count: plain accents are shared between French, Portuguese, Italian and Spanish.
_CHARS = {"es": re.compile(r"[¿¡ñ]", re.I), "de": re.compile(r"ß"), "pt": re.compile(r"[ãõ]", re.I), "pl": re.compile(r"[ąęłńśźż]", re.I)}
_ES_CHARS = _CHARS["es"]
_WORD = re.compile(r"[a-zà-öø-ÿāăąćęłńśźżœß]+")
Detector = Callable[[str, str], str]  # (system, user) -> text


# ----------------------------------------------------------------------------- Korean and Japanese: by SCRIPT, not by words (knob `narration_cjk_on`, docs/LANGUAGES.md)
_HANGUL = re.compile(r"[\uac00-\ud7a3\u1100-\u11ff\u3130-\u318f]")          # syllables and jamo
_KANA = re.compile(r"[\u3040-\u309f\u30a0-\u30ff\u31f0-\u31ff\uff66-\uff9f]")  # hiragana, katakana (and half-width)
_HAN = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]")             # kanji / hanja / hanzi: shared by three languages, never decides alone
CJK_SHARE = 0.3   # at least this share of the letters in the script (a Korean request may carry English brand names)


def script_language(text: str) -> Optional[str]:
    """'ko' for text written mostly in Hangul, 'ja' for text with kana (Japanese always mixes kana into kanji), None otherwise: kanji alone may be Chinese and goes to the small
    model. Counted only where the language is enabled (`voices.enabled()`), so with the knob off this answers None and nothing changes."""
    t = str(text or "")
    letters = sum(1 for c in t if c.isalpha())
    if not letters:
        return None
    hangul, kana, han = len(_HANGUL.findall(t)), len(_KANA.findall(t)), len(_HAN.findall(t))
    enabled = voices.enabled()
    if hangul >= 2 and not kana and hangul >= CJK_SHARE * letters and "ko" in enabled:
        return "ko"
    if kana >= 1 and not hangul and (kana + han) >= CJK_SHARE * letters and kana + han >= 2 and "ja" in enabled:
        return "ja"
    return None


def heuristic(text: str) -> Optional[str]:
    """A language code only when the evidence is strong and nothing points to another language; else None (ask the small model).
    English and Spanish are judged exactly as before the other languages existed; the others need more evidence, and only count where they are enabled."""
    cjk = script_language(text)
    if cjk:
        return cjk
    words = _WORD.findall(text.lower())
    score = {lang: sum(w in ws for w in words) + 3 * len(_CHARS[lang].findall(text)) if lang in _CHARS else sum(w in ws for w in words) for lang, ws in _WORDS.items()}
    en, es = score["en"], score["es"]
    other = sum(w in _WORDS["fr"] or w in _WORDS["it"] or w in _WORDS["pt"] for w in words)
    if es >= 3 and es >= 3 * (en + other):
        return "es"
    if en >= 3 and en >= 3 * (es + other):
        return "en"
    best = max(score, key=lambda k: score[k])
    rest = max(v for k, v in score.items() if k != best)
    if best not in ("en", "es") and best in voices.enabled() and score[best] >= 4 and score[best] >= 3 * rest:
        return best
    return None


_ASK = ("Reply with ONLY the ISO 639-1 code (two lowercase letters) of the main language the text is written in. Reply xx if you cannot tell. "
        "If the text clearly points to one country's variant of that language (Spain or Mexico, UK or Australia, Canada or Belgium ...), add a hyphen and that country's "
        "ISO 3166 code, e.g. es-ES or en-AU. The viewer's device region may be given as context.")


def detect_variant(text: str, ask: Optional[Detector] = None, region: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """(language code, variant tag like 'es-ES' or None), from ONE small-model reply given the text and the device region. A sure word-count heuristic keeps its
    language; a tag of another language is dropped. Without `ask`, or when it fails: (the heuristic's language or 'en', None)."""
    h = heuristic(text)
    if ask is None:
        return h or "en", None
    try:
        out = ask(_ASK, (f"Device region: {region}\n" if region else "") + _small_text(text, 400)).strip().lower()
    except Exception:
        return h or "en", None
    m = re.match(r"([a-z]{2})(?:[-_]([a-z]{2})\b)?", out)
    code = m.group(1) if m else "xx"
    code = code if code in LANGUAGES and (code != "ja" or voices.cjk_on()) else ("en" if code == "xx" else "other")   # (Japanese has voices since 4 Dec 2026: a language of ours only with its knob)
    code = h or code
    return code, (f"{code}-{m.group(2).upper()}" if m and m.group(2) and m.group(1) == code else None)


def detect(text: str, ask: Optional[Detector] = None) -> str:
    """A language code that has voices ('en', 'es', 'fr', ...; the caller checks it is enabled), or 'other'. `ask` is the model call; without it an unsure
    heuristic falls back to English."""
    h = heuristic(text)
    if h:
        return h
    return detect_variant(text, ask)[0]


def _join(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


# ----------------------------------------------------------------------------- when a "not a language we have" answer may refuse a request (R225)
# The model's language answer has no confidence: a short request full of names and loanwords ("Matria prep juice in blender") came back as "other" and was refused as
# if it were Russian. The model alone never decides a refusal. A request is refused as unsupported only on evidence the code can check: the text is mostly written in a
# script none of the languages use, or it is a long Latin-script text that shows nothing of an enabled language.
MIN_WORDS_TO_REFUSE = 8      # a shorter Latin-script text is never refused: the detector cannot be sure, and a wrong refusal costs more than a video in the wrong language
_NON_LATIN_SHARE = 0.5       # at least this share of the letters in Cyrillic, Arabic, Hebrew, Greek, Thai, Hangul, kana, Han, Devanagari ... means a language we do not have
_ENGLISH_EXTRA = set("my our in best easy quick new some".split())   # common in short English requests, and in none of the languages that are not enabled
_LETTER_WORDS = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?", re.UNICODE)


def _non_latin_letters(text: str) -> Tuple[int, int]:
    """(letters that are not Latin, all letters)."""
    import unicodedata
    letters = [c for c in text if c.isalpha()]
    return sum(1 for c in letters if not unicodedata.name(c, "LATIN").startswith("LATIN")), len(letters)


def _strong_other(text: str) -> bool:
    """True when the common-word counts clearly point to ONE language that is not enabled here (the rule `heuristic` applies to the enabled ones: at least 4 hits, three times any other's)."""
    words = _WORD.findall(text.lower())
    score = {lang: sum(w in ws for w in words) + (3 * len(_CHARS[lang].findall(text)) if lang in _CHARS else 0) for lang, ws in _WORDS.items()}
    best = max(score, key=lambda k: score[k])
    rest = max(v for k, v in score.items() if k != best)
    return best not in voices.enabled() and score[best] >= 4 and score[best] >= 3 * rest


def confidently_unsupported(text: str) -> bool:
    """True only when a request is clearly written in a language no video can be made in here: mostly a script that no enabled language uses, or at least
    MIN_WORDS_TO_REFUSE Latin-script words with no sign of an enabled language and not mostly names. Short, ambiguous, name-heavy or loanword-heavy text is never confidently unsupported."""
    text = str(text or "")
    if script_language(text):   # Korean or Japanese where they are enabled (knob `narration_cjk_on`): a language we have
        return False
    other, letters = _non_latin_letters(text)
    if other >= 2 and other >= _NON_LATIN_SHARE * letters:
        return True
    words = _LETTER_WORDS.findall(text)
    if _strong_other(text):
        return True
    if len(words) < MIN_WORDS_TO_REFUSE:
        return False
    low = [w.lower() for w in words]
    shown = max((sum(w in _WORDS[l] for w in low) for l in voices.enabled() if l in _WORDS), default=0) + sum(w in _ENGLISH_EXTRA for w in low)
    if shown >= 2:
        return False
    names = sum(1 for w in words[1:] if w[:1].isupper())
    return names * 2 < len(words) - 1


def weak_language(text: str) -> Optional[str]:
    """The enabled language with strictly the most common-word hits in the text (at least one), else None: a hint for choosing the video's language when nothing is sure."""
    low = [w.lower() for w in _LETTER_WORDS.findall(str(text or ""))]
    hits = {l: sum(w in _WORDS[l] for w in low) for l in voices.enabled() if l in _WORDS}
    ranked = sorted(hits.items(), key=lambda kv: -kv[1])
    if ranked and ranked[0][1] >= 1 and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]):
        return ranked[0][0]
    return None


def settle(text: str, code: str, fallback: Optional[str] = None) -> str:
    """The language a video is made in, given the detector's answer `code` ('other', or a language this stage has not enabled). An enabled language stays. Any other answer stands
    (the caller refuses) only when `confidently_unsupported`; in every unsure case the video goes on in the best enabled language: the heuristic's, the one the text's own words
    point to, the app's interface language (`fallback`) when enabled, else English. Deterministic, no model call."""
    enabled = voices.enabled()
    if code in enabled:
        return code
    if confidently_unsupported(text):
        return code
    for guess in (heuristic(text), weak_language(text)):
        if guess in enabled:
            return guess
    fb = str(fallback or "").lower()[:2]
    return fb if fb in enabled else "en"


def unsupported_message(language: Optional[str] = None) -> str:
    """What a person reads when the request is in a language no video can be made in here: it names every language that can."""
    return f"VideoMK can make videos in {_join(voices.language_names())} for now. Try describing your video in one of those."


_MADE_WITH = {"en": "Made with VideoMK", "es": "Hecho con VideoMK", "fr": "Fait avec VideoMK", "de": "Erstellt mit VideoMK", "it": "Creato con VideoMK",
              "pt": "Feito com VideoMK", "nl": "Gemaakt met VideoMK", "pl": "Stworzono w VideoMK", "fi": "Tehty VideoMK:lla", "ko": "VideoMK로 제작",
              "ja": "VideoMKで制作"}


def made_with(language: Optional[str]) -> str:
    """The line of the closing card, in the video's language."""
    return _MADE_WITH.get(str(language or "en").lower()[:2], _MADE_WITH["en"])


# R556: the small line over the word in the watermark lockup ('Made with' / VideoMK). Short on purpose; the brand stays in Latin letters. ko / ja are machine-chosen: docs/I18N_KO_JA_REVIEW.md.
# A language with no natural short phrase here (fi, whose 'tehty VideoMK:lla' is a suffix) uses the English line.
_MADE_WITH_LINE = {"en": "Made with", "es": "Hecho con", "fr": "Fait avec", "de": "Erstellt mit", "it": "Creato con", "pt": "Feito com", "nl": "Gemaakt met", "pl": "Stworzono w",
                   "ko": "제작", "ja": "制作"}


def made_with_line(language: Optional[str]) -> str:
    """The small line above 'VideoMK' in the watermark lockup, in the video's language (English for a language without one)."""
    return _MADE_WITH_LINE.get(str(language or "en").lower()[:2], _MADE_WITH_LINE["en"])


def _small_text(text: Any, limit: int) -> str:
    """Slice 4 of docs/AI_FLOW_REDESIGN.md: the request as a small step may see it (common/creative_brief.small_text): knob off = the first `limit` characters, as before."""
    from common import creative_brief
    return creative_brief.small_text(text, limit)
