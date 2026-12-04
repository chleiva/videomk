"""Korean and Japanese text: how much there is to say, and the pieces it is said in (knob `narration_cjk_on`, docs/LANGUAGES.md). Pure, no I/O, no model.

The engine counts a script in WORDS (budgets, beat limits, cuts). Japanese has no spaces, and a Korean "word" (eojeol, a word with its particles) is about three
syllables, so a word count says little about speaking time in either. Here a script in these languages is counted in CHARACTERS, the unit Polly's speech follows:

    a character (`units`)  every Hangul syllable, kana and kanji counts 1; a run of Latin letters or digits counts half its length, rounded up ("NASA" 2, "2026" 2:
                           the speech of a Latin word in these voices is about two characters' worth); spaces and punctuation count 0.

The rest of the engine keeps its arithmetic in words: a CJK script is handed to it as WORD-EQUIVALENTS, the characters spoken in the time of one English word at the
measured rate (`chars_per_word`: CHARS_PER_S of the language / the English 2.63 words a second), so every share, floor and limit (MIN_BEAT_WORDS, the 0.93 and 1.12
shares, the cut floors) means the same SPEAKING TIME as in English. What the writer reads is in characters (`say_count`).

Which text is CJK is read from the text itself (`text_cjk`: any kana is Japanese; mostly Hangul is Korean), so a script in one of the nine languages never reaches
the branches below and is counted, split and joined exactly as before.
"""
import math
import re
from typing import List, Optional, Tuple

CJK = ("ko", "ja")
# MEASURED characters (`units`) a second of Polly speech, per language: Polly speech marks and audio of benign sample sentences (see docs/LANGUAGES.md).
# MEASURED 4 Dec 2026 (backend/scripts/cjk_speech_marks.py, three benign sentences, the voice as the product speaks it, silence at both ends trimmed as a beat is, in `units`):
# Korean Seoyeon 5.24 and Hyunduk 5.43 (generative); Japanese Kazuha 5.43, Takumi 5.14, Tomoko 5.30 (neural). ONE number per language: its default voice.
CHARS_PER_S = {"ko": 5.24, "ja": 5.43}
EN_WORDS_PER_S = 2.63   # engine/length.WORDS_PER_S["en"] (kept here so this module imports nothing)

_HANGUL = re.compile(r"[가-힣]")
_HANGUL_ANY = re.compile(r"[가-힣ᄀ-ᇿ㄰-㆏]")
_KANA = re.compile(r"[぀-ゟ゠-ヿㇰ-ㇿｦ-ﾟ]")
_HAN = re.compile(r"[一-鿿㐀-䶿豈-﫿々]")    # kanji (and the repeat mark 々)
_CJK_CHAR = re.compile(r"[가-힣぀-ゟ゠-ヿㇰ-ㇿｦ-ﾟ一-鿿㐀-䶿豈-﫿々]")
_LATIN_RUN = re.compile(r"[A-Za-z0-9À-ɏ０-９Ａ-Ｚａ-ｚ]+")
CJK_SHARE = 0.3


def text_cjk(text: str) -> Optional[str]:
    """'ja' when the text has kana and no Hangul, 'ko' when at least CJK_SHARE of its letters are Hangul and it has no kana, else None (every text of the nine languages)."""
    t = str(text or "")
    if not t or not _CJK_CHAR.search(t) and not _HANGUL_ANY.search(t):
        return None
    letters = sum(1 for c in t if c.isalpha())
    kana, hangul = len(_KANA.findall(t)), len(_HANGUL_ANY.findall(t))
    if kana and not hangul:
        return "ja"
    if hangul and not kana and hangul >= CJK_SHARE * max(1, letters):
        return "ko"
    return None


def units(text: str) -> int:
    """The characters a CJK text is counted in (see the module text)."""
    t = str(text or "")
    n = len(_CJK_CHAR.findall(t))
    n += sum(math.ceil(len(m.group(0)) / 2) for m in _LATIN_RUN.finditer(t))
    return n


def chars_per_word(language: str) -> float:
    """Characters of `language` spoken in the time of one English word (Korean 1.99, Japanese 2.06 with the measured rates)."""
    return CHARS_PER_S.get(language, CHARS_PER_S["ja"]) / EN_WORDS_PER_S


def count_words(text: str, language: Optional[str] = None) -> int:
    """Words of a text for the engine's arithmetic: `len(text.split())` for every language but Korean and Japanese (exactly as before), WORD-EQUIVALENTS for those."""
    t = str(text or "")
    lang = language if language in CJK else (None if language else text_cjk(t))
    if lang not in CJK or (language is None and not lang):
        return len(t.split())
    return int(round(units(t) / chars_per_word(lang)))


def to_chars(words: float, language: str) -> int:
    """A count of word-equivalents as the characters the writer is told."""
    return int(round(float(words) * chars_per_word(language)))


def say_count(words: float, language: Optional[str], unit: str = "words") -> str:
    """'130 words' for the nine languages (the text the writer always read); '386 characters' for Korean and Japanese."""
    if language in CJK:
        return f"{to_chars(words, language)} characters"
    return f"{int(words)} {unit}"


# ----------------------------------------------------------------------------- sentences
_SENT_JA = re.compile(r"(?<=[。！？!?])[」』）)]*\s*")
_SENT_KO = re.compile(r"(?<=[.!?。！？])[\"'”’)]*\s+")


def sentences(text: str, language: str) -> List[str]:
    """The sentences of a Korean or Japanese text (Japanese ends a sentence at 。！？ with no space after it; Korean at . ! ? and a space)."""
    t = " ".join(str(text or "").split())
    if language == "ja":
        out, last = [], 0
        for m in _SENT_JA.finditer(t):
            if m.end() > last:
                piece = t[last:m.end()].strip()
                if piece:
                    out.append(piece)
                last = m.end()
        if t[last:].strip():
            out.append(t[last:].strip())
        return out
    return [s for s in _SENT_KO.split(t) if s.strip()]


def joiner(language: Optional[str]) -> str:
    """How sentences are put back together: no space in Japanese, a space everywhere else."""
    return "" if language == "ja" else " "


# ----------------------------------------------------------------------------- the pieces words are timed in (captions, karaoke)
_PUNCT_JA = "、。，．！？・「」『』（）〔〕【】…‥：；"
_SMALL = set("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶー")
MAX_UNIT = 6          # a Japanese timing piece holds at most this many characters
_OPEN = "「『（〔【("


def _kind(c: str) -> str:
    if c in _PUNCT_JA or c in ",.!?;:":
        return "p"
    if "゠" <= c <= "ヿ" or "ｦ" <= c <= "ﾟ":
        return "kata"
    if "぀" <= c <= "ゟ":
        return "hira"
    if _HAN.match(c):
        return "han"
    if c.isspace():
        return "s"
    return "lat"


def ja_tokens(text: str) -> List[str]:
    """Japanese text -> the pieces it is timed and highlighted in: a run of kanji with the hiragana that follows it (its okurigana or particle), a run of hiragana, a katakana
    word, a Latin word or number, each at most MAX_UNIT characters (longer runs are cut there); punctuation stays on the piece before it (so 。 and 、 end a piece, as a full
    stop ends a word in English) and an opening bracket on the piece after it. Joined with '' they give the text back without its spaces."""
    pieces: List[str] = []
    cur, ck = "", ""

    def flush() -> None:
        nonlocal cur, ck
        if cur:
            pieces.append(cur)
        cur, ck = "", ""

    for c in str(text or ""):
        k = _kind(c)
        if k == "s":
            flush()
            continue
        if k == "p":
            if c in _OPEN:
                flush()
                cur, ck = c, "open"
            elif cur:
                cur += c
                flush()
            elif pieces:
                pieces[-1] += c
            else:
                cur = c
                flush()
            continue
        if ck == "open":
            cur, ck = cur + c, k
            continue
        join = (ck == k) or (ck == "han" and k == "hira") or (ck == "hanhira" and k == "hira")
        if not cur or not join or (len(cur) >= MAX_UNIT and c not in _SMALL):   # a run is cut at MAX_UNIT, never before a small kana or ー ("でし|ょう")
            flush()
            cur, ck = c, k
            continue
        cur += c
        if ck == "han" and k == "hira":
            ck = "hanhira"
    flush()
    return pieces


def tokens(text: str, language: Optional[str] = None) -> List[str]:
    """The pieces a text is timed in: `ja_tokens` for Japanese, the space-separated words for everything else (Korean is written with spaces between words)."""
    lang = language if language in CJK else text_cjk(text)
    if lang == "ja":
        return ja_tokens(text)
    return str(text or "").split()


def morae(token: str) -> float:
    """How long a Japanese piece takes to say, in rough morae: kana 1 (small kana and the long mark 0.5: they extend the sound before), a kanji about 1.7, a Latin letter or
    digit about 0.6."""
    w = 0.0
    for c in token:
        k = _kind(c)
        if c in _SMALL:
            w += 0.5
        elif k in ("hira", "kata"):
            w += 1.0
        elif k == "han":
            w += 1.7
        elif k == "lat":
            w += 0.6
    return w


def pause_after(token: str) -> str:
    """The punctuation a timing piece ends with, as the aligner's boundary key ('.' for 。！？, ',' for 、), or ''."""
    last = token[-1:] if token else ""
    return {"。": ".", "！": "!", "？": "?", "、": ",", "，": ",", "．": ".", "…": "…"}.get(last, "")


def split_units(text: str) -> Tuple[str, List[str]]:
    """(language or '', the timing pieces) of a narration line."""
    lang = text_cjk(text) or ""
    return lang, tokens(text, lang or None)
