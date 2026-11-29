"""R220: the texts of a hand-drawn chart (the labels under the bars and the numbers over them) fitted to the room each bar has (docs/CHART_LABELS_DUP_BEATS_2026-11-29.md).

Before: every label was written at about 68 units and wrapped at the slot width, with a size floor of 61. In a narrow slot (3 bars in a third of the board, slot 111 units) a word such as
"nectar" is 139 units wide: the labels touched ("runnywaterthick"), the second line fell below the chart's box and a mark drawn round the chart struck through it.

Rules, all deterministic and model-free (the planner's text is never rewritten by a model):
  1. ONE label per bar, centred under its bar. Labels beyond the data are dropped by the sanitizer (engine/scenes/elements/whiteboard.py), missing ones stay empty.
  2. A label that is clearly shorter than its slot is not touched (the size the board always used).
  3. Otherwise ALL labels share one size (one hand, one size): first the largest size, down to a soft floor, at which every label fits on ONE line; then two lines (a label with one word
     stays on one line), down to a hard floor; last, when a label cannot fit even in two lines at the floor, every label is written at the floor and that one is cut with an ellipsis (as many letters as fit).
  4. "Fits" = its width plus half an em of clear space on each bar's side is not more than the slot, so two neighbours are never closer than one em; its height is not more than a third of the chart.
  5. The numbers over the bars follow the same rule on one line: full number, then a compact one (1.2k, 3.4M), then smaller, then (nothing fits) none: a number is never drawn over its neighbour.
`fit` returns the texts' layouts and positions; `boxes` is the geometry the tests check (every word's box in board units).
"""
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import hand as wr

SPACE_EM = 0.30           # hand.layout's space between two words
NUMBER_GAP_EM = 0.3       # a number over its bar needs less clear space (its neighbour's number is rarely at the same height)
GAP_EM = 0.5              # clear space kept on the side of a label that has a neighbour (two neighbours are at least one em apart)
SOFT_FLOOR = 0.75         # of the starting size: down to here a label stays on one line
HARD_FLOOR = 0.45         # of CHART_TEXT: the smallest a label or a number is ever written
MAX_LABEL_SHARE = 0.34    # a label's height is at most this share of the chart's height
SAFETY = 1.04             # the hand's per-word size jitter (3 %) is covered before the real layout verifies the fit
STEP = 0.94
ELLIPSIS = "…"
LINE_EM = 1.22            # the neat hand's line height

_ADV: Dict[Tuple[str, str], float] = {}


def adv_em(word: str, hand: str) -> float:
    """The width of one written word in ems (measured once at size 100)."""
    key = (hand, word)
    if key not in _ADV:
        blk = wr.layout(word, hand, 100.0, seed=1)
        _ADV[key] = blk["w"] / blk["size"] if blk["size"] else 0.0
    return _ADV[key]


def line_em(words: Sequence[str], hand: str) -> float:
    return sum(adv_em(w, hand) for w in words) + SPACE_EM * max(0, len(words) - 1)


def _lines(words: List[str], hand: str, allow_two: bool) -> Tuple[float, List[List[str]]]:
    one = (line_em(words, hand), [words])
    if not allow_two or len(words) < 2:
        return one
    two = (None, None)
    for k in range(1, len(words)):
        a, b = words[:k], words[k:]
        w = max(line_em(a, hand), line_em(b, hand))
        if two[0] is None or w < two[0]:
            two = (w, [a, b])
    return two


def block_height(size: float, lines: int) -> float:
    """The ink of `lines` lines of the neat hand (the first line's ink ends at 1.02 em, each next line a line height lower)."""
    return 1.02 * size + LINE_EM * size * (lines - 1)


def avail(slot: float, size: float, gap_em: float = GAP_EM) -> float:
    return slot - gap_em * size


def _tokens(label: str) -> List[str]:
    return [w for w in re.sub(r"\s+", " ", str(label or "")).strip().split(" ") if w]


def _shorten(words: List[str], hand: str, size: float, slot: float, max_h: float) -> List[List[str]]:
    """The longest start of the label (cut at a letter, then ELLIPSIS) that fits in two lines (one when two do not fit the height) at `size`; [] when not even one letter does."""
    text = " ".join(words)
    two_ok = block_height(size, 2) <= max_h
    for n in range(len(text) - 1, 0, -1):
        cand = _tokens(text[:n].rstrip(" ,.;:-") + ELLIPSIS)
        w, lines = _lines(cand, hand, two_ok)
        if w * size * SAFETY <= avail(slot, size) and (len(lines) == 1 or two_ok):
            return lines
    return []


def fit_labels(labels: Sequence[str], hand: str, size0: float, slot: float, chart_h: float) -> Tuple[float, List[List[List[str]]]]:
    """-> (the shared size, per label its lines as lists of words; [] for an empty label or one that cannot be shown)."""
    max_h = MAX_LABEL_SHARE * chart_h
    hard = HARD_FLOOR * 76.0
    toks = [_tokens(x) for x in labels]
    live = [t for t in toks if t]
    if not live:
        return size0, [[] for _ in toks]

    def fits(t: List[str], s: float, two: bool) -> Optional[List[List[str]]]:
        w, lines = _lines(t, hand, two and block_height(s, 2) <= max_h)
        return lines if w * s * SAFETY <= avail(slot, s) and block_height(s, len(lines)) <= max_h else None

    soft = max(hard, size0 * SOFT_FLOOR)
    s = size0
    while s >= soft - 1e-9:                               # 1. one line each
        if all(fits(t, s, False) for t in live):
            return s, [fits(t, s, False) if t else [] for t in toks]
        s *= STEP
    s = size0
    while s >= hard - 1e-9:                               # 2. two lines where one does not fit
        if all(fits(t, s, True) for t in live):
            return s, [fits(t, s, True) if t else [] for t in toks]
        s *= STEP
    s = hard                                              # 3. some label cannot fit even in two lines at the hard floor: every label is written at the floor, those that do not fit are cut
    return s, [([] if not t else (fits(t, s, True) or _shorten(t, hand, s, slot, max_h))) for t in toks]


def number_text(v: float, compact: int) -> str:
    """The number as written: 0 in full ("1,234,567"), 3 or 2 significant digits compact ("1.23M", "1.2M")."""
    if not compact:
        return f"{v:,.10g}"
    a = abs(v)
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "k")):
        if a >= div:
            return f"{v / div:.{compact}g}{suf}"
    return f"{v:.{compact}g}"


def fit_numbers(vals: Sequence[float], hand: str, size0: float, slot: float) -> Tuple[float, List[str]]:
    """-> (the shared size, the text of every number). Full numbers first, then compact ones, each as large as fits (down to the hard floor); at the floor a number that still does not fit takes
    the shortest form that does, and one that fits in none is not written (a number is never drawn over its neighbour)."""
    hard = HARD_FLOOR * 76.0
    fits = lambda t, s: adv_em(t, hand) * s * SAFETY <= avail(slot, s, NUMBER_GAP_EM)      # noqa: E731
    for compact in (0, 3, 2):
        texts = [number_text(v, compact) for v in vals]
        s = size0
        while s >= hard - 1e-9:
            if all(fits(t, s) for t in texts):
                return s, texts
            s *= STEP
    out = []
    for v in vals:
        out.append(next((t for t in (number_text(v, c) for c in (0, 3, 2)) if fits(t, hard)), ""))
    return hard, out


def layout_label(lines: List[List[str]], hand: str, size: float, slot: float, seed: int, gap_em: float = GAP_EM) -> Optional[Dict[str, Any]]:
    """The real written block of a label (centre aligned). The width is checked on the real strokes (the hand varies the size of a word a little): a block that is a little too wide is
    written smaller, down to the hard floor."""
    if not lines:
        return None
    text = "\n".join(" ".join(ln) for ln in lines)
    s = size
    for _ in range(12):
        blk = wr.layout(text, hand, s, align="center", seed=seed, min_size=s)
        if blk["w"] <= avail(slot, blk["size"], gap_em) + 1e-6 or s <= HARD_FLOOR * 76.0:
            return blk
        s = max(HARD_FLOOR * 76.0, s * 0.95)
    return blk


def boxes(texts: Sequence[Tuple[Dict[str, Any], Tuple[float, float]]]) -> List[Tuple[int, Tuple[float, float, float, float]]]:
    """(index of the text, box) of every written word, in board units: what the tests compare."""
    out = []
    for i, (blk, (ox, oy)) in enumerate(texts):
        for w in blk["words"]:
            x0, y0, x1, y1 = w["box"]
            out.append((i, (ox + x0, oy + y0, ox + x1, oy + y1)))
    return out
