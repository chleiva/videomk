"""Line breaking for Korean and Japanese text (knob `narration_cjk_on`, docs/LANGUAGES.md). Pure: a `measure(text) -> width` is handed in, no font is loaded here.

Every wrapper of the engine (engine/canvas.Canvas.wrap, engine/text_fit.wrap_greedy, engine/cover._wrap) breaks at spaces. Japanese has no spaces, so a Japanese string was one
"word": wider than any box, it was shrunk to the floor and then cut. A string is handed here only when it holds kana or kanji (`mode_of` -> "ja") or Hangul ("ko"); a string of the
nine Latin languages never is, so their lines are exactly what they were.

    ja  a line may break between ANY two characters, except
        * inside a run of Latin letters or digits ("NASA", "2026", "3.5"): it moves whole;
        * KINSOKU (JIS X 4051, the common set): no line STARTS with a closing bracket, a comma or full stop, a middle dot, a prolonged sound mark, a small kana, or 々
          (`NO_START`); no line ENDS with an opening bracket (`NO_END`).
    ko  a line breaks at spaces (an eojeol, a word with its particles, is never cut) unless one eojeol is wider than the line: then it is cut between syllables, never with a
        hyphen, and still never before a closing mark.
When no allowed break fits (a single unbreakable run wider than the line) the line is cut where it must; a forbidden first character is then hung at the end of the line before it
(burasagari: at most one character past the width) rather than starting a line.
"""
import re
from typing import Callable, List, Optional, Tuple

Measure = Callable[[str], float]

NO_START = frozenset("、。，．・：；？！ー）」』】〕｝〉》ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々〻ゝゞヽヾ" ",.!?:;)]}…‥%％")
NO_END = frozenset("（「『【〔｛〈《([{")
_JA = re.compile("[\u3040-\u309f\u30a0-\u30ff\u31f0-\u31ff\uff66-\uff9f\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff\u3005]")   # kana, kanji (and compatibility kanji), 々
_KO = re.compile("[\uac00-\ud7a3\u1100-\u11ff\u3130-\u318f]")   # Hangul syllables and jamo
_WORDISH = re.compile(r"[A-Za-z0-9À-ɏ０-９Ａ-Ｚａ-ｚ.,'’%\-]")


def mode_of(text: str) -> Optional[str]:
    """'ja' for a string with kana or kanji, 'ko' for a string with Hangul (and neither), None for every other string (the callers then wrap at spaces, as always)."""
    s = str(text or "")
    if _JA.search(s):
        return "ja"
    if _KO.search(s):
        return "ko"
    return None


def _latin_glue(prev: str, cur: str) -> bool:
    """True inside a Latin word or a number: "NASA", "3.5", "2,026" are not cut."""
    return bool(_WORDISH.match(prev) and _WORDISH.match(cur)) and (prev.isalnum() or cur.isalnum())


def can_break(s: str, i: int, mode: str) -> bool:
    """May a line end before s[i]?"""
    if i <= 0 or i >= len(s):
        return False
    prev, cur = s[i - 1], s[i]
    if cur == " ":
        return False                     # the break goes after the space, the space is dropped
    if cur in NO_START or prev in NO_END:
        return False
    if mode == "ko":
        return prev == " "
    if prev == " ":
        return True
    return not _latin_glue(prev, cur)


def _hira(c: str) -> bool:
    return "\u3040" <= c <= "\u309f" or c == "ー"


def _strong(s: str, i: int) -> bool:
    """A good place for a Japanese line break: allowed, and not between two hiragana (inside a word's ending or a particle run)."""
    return can_break(s, i, "ja") and not (_hira(s[i - 1]) and _hira(s[i]))


def _char_break(s: str, i: int) -> bool:
    """The fallback inside an unbreakable Korean word (or Latin run): any boundary but kinsoku."""
    return 0 < i < len(s) and s[i] != " " and s[i] not in NO_START and s[i - 1] not in NO_END


def wrap_spans(s: str, measure: Measure, max_w: float, mode: str, break_words: bool = True) -> List[Tuple[int, int]]:
    """[(start, end)] of each line in `s` (the line is s[start:end].strip()). Greedy: each line takes as much as fits, then backs off to the last allowed break.
    `break_words` False (Korean only): an eojeol wider than the line stays whole on its own line (the caller shrinks the type first, as for the Latin languages)."""
    n = len(s)
    out: List[Tuple[int, int]] = []
    a = 0
    while a < n:
        while a < n and s[a] == " ":
            a += 1
        if a >= n:
            break
        b = a + 1
        while b < n and measure(s[a:b + 1].rstrip()) <= max_w:
            b += 1
        if b >= n:
            out.append((a, n))
            break
        half = a + max(1, (b - a + 1) // 2)
        cut = next((i for i in range(b, half - 1, -1) if mode == "ja" and _strong(s, i)), None)   # Japanese: before a kanji, katakana or Latin run, or after punctuation, in the
        if cut is None:                                                                          # second half of the line, before any other break (not inside a hiragana run: "ましょ|う")
            cut = next((i for i in range(b, a, -1) if can_break(s, i, mode)), None)
        if cut is None and mode == "ko" and not break_words:   # one word wider than the line: whole, on its own line (the next space ends it)
            nxt = s.find(" ", b)
            cut = n if nxt < 0 else nxt
        if cut is None:
            cut = next((i for i in range(b, a, -1) if _char_break(s, i)), None)
        if cut is None:
            cut = b
            while cut < n and s[cut] in NO_START:   # hang the closing mark rather than start a line with it
                cut += 1
        out.append((a, cut))
        a = cut
    return out


def wrap(s: str, measure: Measure, max_w: float, mode: Optional[str] = None, break_words: bool = True) -> List[str]:
    mode = mode or mode_of(s) or "ja"
    return [s[a:b].strip() for a, b in wrap_spans(s, measure, max_w, mode, break_words) if s[a:b].strip()]


def kinsoku_ok(lines: List[str]) -> bool:
    """No line starts with a NO_START mark nor ends with a NO_END mark (the test's check)."""
    return all(not (ln and (ln[0] in NO_START or ln[-1] in NO_END)) for ln in lines)
