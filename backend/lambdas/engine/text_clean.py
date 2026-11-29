"""Deterministic text clean-up for what the planner writes on screen (R212; owner rule: "don't bias the prompt": no prompt change, no model call, a pure function of the string).

Two small repairs, each with ONE place that calls it per drawing path (engine/scenes/elements/presenter.py `_sanitize`, engine/scenes/list_scenes.py `draw`):

1. `clean_list_items`: a LIST ITEM that starts with its own number ("1. Foo", "1) Foo", "(1) Foo", "1 - Foo") is drawn next to a number badge that already says "1", so the viewer
   reads "1" twice. The leading number is dropped, but ONLY when the whole list is numbered in order (item k starts with k) and the renderer draws a number badge for it. Anything
   else is content and stays: "3 reasons", "2026 plan", "5G", "1.5 million", "1-2 years", "3. Oktober" (a German date), a list whose numbers are not 1, 2, 3 ... in order.
2. `collapse_stretched`: a word that stretches its first letter with a case flip ("hHHallo!", the heading the planner wrote on QA 29 Nov 2026 for a narration that says "hhhallo!") is a
   typo on screen. The run collapses to the one letter: "Hallo!" at the start of the text or of a sentence, "hallo" inside it. Only lowercase + the SAME letter in capitals + lowercase
   continuation matches, so no real word is touched (iPhone, eBay, YouTube, McDonald, pH, mRNA, DNA never match).
"""
import re
from typing import Any, List, Optional, Sequence

# "1. Foo", "1) Foo", "(1) Foo", "1 - Foo", "1 – Foo", "1 — Foo": one or two digits, then the separator and at least one space (so "1.5 million", "3.14", "1-2 years", "5G" never match)
_ORDINAL = re.compile(r"^\s*(?:\((\d{1,2})\)|(\d{1,2})(?:[.)]|\s[-–—]))\s+(?=\S)")
# a number-dot in front of a month is a date ("3. Oktober", "1. Mai", "2 de mayo" has no dot): content, never an ordinal of a list
_MONTHS = {
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
    "januar", "jänner", "februar", "märz", "mai", "juni", "juli", "oktober", "dezember",
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "setiembre", "octubre", "noviembre", "diciembre",
}


def _number_of(s: str) -> Optional[int]:
    m = _ORDINAL.match(s)
    if not m:
        return None
    rest = s[m.end():]
    first = re.split(r"\W+", rest.strip(), maxsplit=1)[0].lower()
    if first in _MONTHS:
        return None
    return int(m.group(1) or m.group(2))


def strip_list_number(s: str) -> str:
    """The item without a leading ordinal ("1. Foo" -> "Foo"); unchanged when it has none, when it is a date ("3. Oktober"), or when nothing would be left."""
    n = _number_of(s)
    if n is None:
        return s
    rest = s[_ORDINAL.match(s).end():].strip()
    return rest or s


def clean_list_items(items: Sequence[Any], numbered: bool = True) -> List[Any]:
    """The items of a list that is drawn with a number badge (`numbered`), without the numbers they carry themselves. Only a list whose EVERY item starts with its own position
    (1, 2, 3 ... in order) is touched; a single item counts as a list when it starts with 1. Items that are not strings are left alone (and make the list "not numbered")."""
    out = list(items)
    if not numbered or not out or not all(isinstance(x, str) for x in out):
        return out
    nums = [_number_of(x) for x in out]
    if nums != list(range(1, len(out) + 1)):
        return out
    return [strip_list_number(x) for x in out]


# lowercase letter, the same letter in capitals (one or more), then a lowercase continuation: "hHHallo!", "hHallo", "sSSalud", "áÁÁrbol"
_STRETCH = re.compile(r"^(?P<pre>[^\w]*)(?P<a>[^\W\d_A-ZÀ-ÖØ-Þ])(?P<run>[A-ZÀ-ÖØ-Þ]+)(?P<rest>[^\W\d_A-ZÀ-ÖØ-Þ]\S*)$")
_SENTENCE_END = (".", "!", "?", ":", "…")


def _fix_word(w: str, start: bool) -> str:
    m = _STRETCH.match(w)
    if not m:
        return w
    a, run = m.group("a"), m.group("run")
    if any(c.lower() != a for c in run):
        return w
    return m.group("pre") + (a.upper() if start else a) + m.group("rest")


def collapse_stretched(text: str) -> str:
    """'hHHallo!' -> 'Hallo!'; 'Say hHHallo' -> 'Say hallo'. Words are split on single spaces (the caller has already collapsed whitespace); the rest of the text is untouched."""
    if not isinstance(text, str) or " " not in text and len(text) < 3:
        return text
    words = text.split(" ")
    out: List[str] = []
    start = True
    for w in words:
        out.append(_fix_word(w, start))
        start = w.endswith(_SENTENCE_END)
    return " ".join(out)
