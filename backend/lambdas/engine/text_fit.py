"""The one text-fit guarantee (R408, owner 3 Dec 2026: "text fit must be deterministically perfect").

Every piece of text the engine draws must lie inside its safe box in EVERY frame of its animation. This module is pure (no Pillow, no canvas, no clock): the caller hands it a
`measure(text, size) -> width` in design units (a real font at the final render scale: `Canvas.measure`) and gets back lines and a size that fit, plus a record of what it had to give up.

Order of preference (the first that fits wins, so nothing is shrunk or cut more than it must be):
  1. the largest size (from `start` down to `min_size`) whose block, wrapped at WORD boundaries into balanced lines, fits the box. A word wider than the box is never broken while a smaller
     size would keep it whole;
  2. at `min_size`: very long words are broken (`break_word`: language rules, a hyphen only for alphabetic scripts; a string without spaces, emoji, digits and CJK break between characters
     with no hyphen; combining marks, joiners, variation selectors and flags are never split);
  3. more lines than `max_lines`, or a block taller than the box: the text is cut with a clean ellipsis ("...") as the last step.
The box is first reduced by what the drawing adds around the glyphs: stroke / shadow / glow padding, the peak scale of an entrance (overshoot) and its slide offsets, so the final
bounding box over the whole animation stays inside the safe area (`excursion`, `verify`). A degraded result (anything but step 1) is recorded: `FitResult.degraded` and the
`text_fit_degraded` counter / log line (`stats()`), which the lead reads to see how often it happens; the caller can then drop the animation and draw at rest.

Right-to-left text is measured on its logical string (the width is the same either way); the caller aligns it. No shaping is done here.
"""
import logging
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

log = logging.getLogger(__name__)
Measure = Callable[[str, float], float]   # (text, size in design units) -> width in design units
ELLIPSIS = "..."                          # three plain dots: every font has them (no glyph substitution)
HYPHEN = "-"
_NO_HYPHEN_LANGS = ("zh", "ja", "ko", "th", "ar", "he", "fa", "ur")
_STATS: Dict[str, int] = {"fit": 0, "text_fit_degraded": 0, "broken_word": 0, "min_size": 0, "ellipsis": 0}


def stats() -> Dict[str, int]:
    """Counters since the process started: `fit` (every call), `text_fit_degraded` and the reason counters."""
    return dict(_STATS)


def reset_stats() -> None:
    for k in _STATS:
        _STATS[k] = 0


def note_overflow(kind: str, detail: str) -> None:
    """R514 (docs/SCENE_OVERFLOW_R514.md): the runtime guard's record of a scene whose text could not be kept inside its boxes even after the fallback layout: one counter (`scene_overflow`)
    and one log line `SCENE_OVERFLOW kind=... ...` that a metric filter on the render logs counts. Never raises, never draws."""
    _STATS["scene_overflow"] = _STATS.get("scene_overflow", 0) + 1
    log.warning("SCENE_OVERFLOW kind=%s %s", kind, detail)


# ----------------------------------------------------------------------------- graphemes and breaking
def graphemes(s: str) -> List[str]:
    """Characters as a reader sees them: a base character with its combining marks, joiner sequences (emoji families), variation selectors, skin tones and regional-indicator pairs (flags)."""
    out: List[str] = []
    join = False
    ri = 0
    for ch in s:
        cp = ord(ch)
        is_ri = 0x1F1E6 <= cp <= 0x1F1FF
        glue = (unicodedata.combining(ch) or unicodedata.category(ch) in ("Mn", "Me", "Cf") or 0xFE00 <= cp <= 0xFE0F or 0x1F3FB <= cp <= 0x1F3FF or cp == 0x200D)
        if out and (glue or join or (is_ri and ri % 2 == 1)):
            out[-1] += ch
        else:
            out.append(ch)
        ri = ri + 1 if is_ri else 0
        join = cp == 0x200D
    return out


def _is_alpha(g: str) -> bool:
    return g[:1].isalpha() and not (0x3040 <= ord(g[0]) <= 0x9FFF or 0xAC00 <= ord(g[0]) <= 0xD7AF)


def _hyphenates(word: str, lang: Optional[str]) -> bool:
    if (lang or "")[:2].lower() in _NO_HYPHEN_LANGS:
        return False
    gs = graphemes(word)
    return bool(gs) and sum(1 for g in gs if _is_alpha(g)) >= max(3, len(gs) * 0.8)   # words of letters; a number, an emoji string or CJK breaks bare


_VOWELS = set("aeiouyáéíóúàèìòùâêîôûäöüãõAEIOUYÁÉÍÓÚÀÈÌÒÙÂÊÎÔÛÄÖÜÃÕ")
_DIGRAPHS = {"ch", "ll", "rr", "ss", "sh", "th", "ph", "gh", "qu", "gu", "nh", "lh", "sch", "tz"}


def _good_break(gs: Sequence[str], k: int) -> bool:
    """Is a break after the first k graphemes of `gs` typographically acceptable (>= 3 letters stay, >= 2 follow, no digraph is split, prefer after a vowel)?"""
    if k < 3 or len(gs) - k < 2:
        return False
    pair = (gs[k - 1] + gs[k]).lower()
    if pair in _DIGRAPHS or (k >= 2 and (gs[k - 2] + gs[k - 1] + gs[k]).lower() in _DIGRAPHS):
        return False
    return gs[k - 1] in _VOWELS or gs[k] not in _VOWELS


def break_word(measure: Measure, word: str, size: float, max_w: float, lang: Optional[str] = None) -> List[str]:
    """`word` cut into pieces each no wider than `max_w` at `size` (a hyphen is added at a cut inside a word of letters, and counted in the width). Never loops forever: a piece is at
    least one grapheme, even when a single character is wider than the box (the caller's size floor makes that impossible in practice, and `verify` reports it)."""
    gs = graphemes(word)
    hy = _hyphenates(word, lang)
    pieces: List[str] = []
    i = 0
    while i < len(gs):
        rest = "".join(gs[i:])
        if measure(rest, size) <= max_w or i == len(gs) - 1:
            pieces.append(rest)
            break
        fit = 1
        for k in range(1, len(gs) - i):   # the most graphemes that fit (with the hyphen)
            cand = "".join(gs[i:i + k]) + (HYPHEN if hy else "")
            if measure(cand, size) <= max_w:
                fit = k
            else:
                break
        cut = fit
        if hy:
            for k in range(fit, 2, -1):   # a nicer place a little earlier
                if _good_break(gs[i:], k):
                    cut = k
                    break
        left = "".join(gs[i:i + cut])
        pieces.append(left + (HYPHEN if hy and not left.endswith(HYPHEN) and cut < len(gs) - i else ""))
        i += cut
    return pieces


# ----------------------------------------------------------------------------- wrapping
def wrap_greedy(measure: Measure, text: str, size: float, max_w: float, *, break_words: bool = False, lang: Optional[str] = None) -> List[str]:
    """Lines at word boundaries (whitespace). With `break_words` a word wider than `max_w` is cut by `break_word`; without it such a word stays whole on its own line (the caller then sees it
    is too wide and tries a smaller size)."""
    from . import cjk_wrap
    mode = cjk_wrap.mode_of(text)
    if mode:   # Korean or Japanese (engine/cjk_wrap.py: kinsoku, no spaces in Japanese); never a string of the nine Latin languages
        return cjk_wrap.wrap(text, lambda t: measure(t, size), max_w, mode, break_words)
    lines: List[str] = []
    cur = ""
    for word in text.split():
        if break_words and measure(word, size) > max_w:
            pieces = break_word(measure, word, size, max_w, lang)
            if cur:
                trial = f"{cur} {pieces[0]}"
                if measure(trial, size) <= max_w:
                    cur = trial
                    pieces = pieces[1:]
                if pieces:
                    lines.append(cur)
                    cur = ""
            for p in pieces[:-1]:
                lines.append(p)
            if pieces:
                cur = pieces[-1]
            continue
        trial = f"{cur} {word}".strip()
        if not cur or measure(trial, size) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def wrap_balanced(measure: Measure, text: str, size: float, max_w: float, *, break_words: bool = False, lang: Optional[str] = None) -> List[str]:
    """The greedy lines, then the narrowest width that still gives the same number of lines (a headline of three even lines, not two long and a stub)."""
    lines = wrap_greedy(measure, text, size, max_w, break_words=break_words, lang=lang)
    if len(lines) < 2:
        return lines
    n = len(lines)
    lo = max(max(measure(l, size) for l in lines) * 0.5, 1.0)
    hi = max_w
    best = lines
    for _ in range(14):
        mid = (lo + hi) / 2.0
        trial = wrap_greedy(measure, text, size, mid, break_words=break_words, lang=lang)
        if len(trial) <= n and (not break_words or max(measure(l, size) for l in trial) <= max_w):
            best, hi = trial, mid
        else:
            lo = mid
    return best if len(best) == n else lines


def ellipsize(measure: Measure, line: str, size: float, max_w: float) -> str:
    """`line` shortened at a word (else a character) boundary with the ellipsis so that the result is no wider than `max_w`."""
    line = line.strip()
    if measure(line, size) <= max_w:
        return line
    words = line.split()
    while len(words) > 1:
        words.pop()
        cand = " ".join(words).rstrip(" ,.;:-") + ELLIPSIS
        if measure(cand, size) <= max_w:
            return cand
    gs = graphemes(words[0] if words else line)
    while len(gs) > 1:
        gs.pop()
        cand = "".join(gs).rstrip(" ,.;:-") + ELLIPSIS
        if measure(cand, size) <= max_w:
            return cand
    return ELLIPSIS if measure(ELLIPSIS, size) <= max_w else gs[0] if gs else ""


# ----------------------------------------------------------------------------- the fit
@dataclass(frozen=True)
class Excursion:
    """What a drawing adds around the text box, in design units: `pad_x` / `pad_y` of stroke, shadow and glow on each side, `scale` the peak scale of an entrance (1.0 = none, 1.08 =
    overshoot), `slide_x` / `slide_y` the largest offset an entrance starts from."""
    pad_x: float = 0.0
    pad_y: float = 0.0
    scale: float = 1.0
    slide_x: float = 0.0
    slide_y: float = 0.0

    def inner(self, w: float, h: float) -> Tuple[float, float]:
        """The width and height the text itself may take so that its box, over the whole animation, still lies inside a (w, h) safe box."""
        return max(1.0, (w - 2 * self.pad_x - 2 * self.slide_x) / max(1.0, self.scale)), max(1.0, (h - 2 * self.pad_y - 2 * self.slide_y) / max(1.0, self.scale))


NONE = Excursion()


@dataclass
class FitResult:
    lines: List[str]
    size: float
    line_h: float                     # design units between baselines (size * line_height)
    width: float                      # the widest line at `size`
    height: float                     # the block: len(lines) * line_h
    degraded: str = ""                # '' (the plain fit) | 'broken_word' | 'min_size' | 'ellipsis' (a comma list when several)
    notes: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.degraded


def _record(res: FitResult, where: str) -> None:
    _STATS["fit"] += 1
    if res.degraded:
        _STATS["text_fit_degraded"] += 1
        for k in res.degraded.split(","):
            _STATS[k] = _STATS.get(k, 0) + 1
        log.warning("text_fit_degraded where=%s kind=%s size=%.1f lines=%d", where, res.degraded, res.size, len(res.lines))


def _result(measure: Measure, lines: List[str], size: float, line_h: float, degraded: str, notes: List[str]) -> FitResult:
    w = max((measure(l, size) for l in lines), default=0.0)
    return FitResult(lines, size, size * line_h, w, len(lines) * size * line_h, degraded, notes)


def fit_block(measure: Measure, text: str, *, max_w: float, max_h: float, start: float, min_size: float = 24.0, line_height: float = 1.18, max_lines: Optional[int] = None,
              excursion: Excursion = NONE, lang: Optional[str] = None, step: float = 2.0, balance: bool = True, where: str = "") -> FitResult:
    """The block of `text` for a (max_w x max_h) safe box: see the module docstring for the order. Deterministic and pure; the same input always gives the same lines."""
    text = " ".join(str(text or "").split())
    if not text:
        return FitResult([], min_size, min_size * line_height, 0.0, 0.0)
    w, h = excursion.inner(max_w, max_h)
    raw, memo = measure, {}

    def measure(t: str, z: float) -> float:   # noqa: F811  (one real-font measurement per (text, size): the search below asks for the same strings many times)
        k = (t, z)
        if k not in memo:
            memo[k] = raw(t, z)
        return memo[k]
    size = float(start)
    floor = float(min_size)
    while size >= floor - 1e-9:
        lines = wrap_greedy(measure, text, size, w)   # the cheap greedy wrap decides the size; the balancing (14 more wraps) is done once, at the size that won
        if max(measure(l, size) for l in lines) <= w and len(lines) * size * line_height <= h and (max_lines is None or len(lines) <= max_lines):
            if balance and len(lines) > 1:
                lines = wrap_balanced(measure, text, size, w)
            res = _result(measure, lines, size, line_height, "", [])
            _record(res, where)
            return res
        size -= step
    wrap = wrap_balanced if balance else wrap_greedy
    # nothing fits whole words down to the floor: break the very long words (the size stays at the floor), then cut with an ellipsis
    size = floor
    degraded, notes = ["min_size"], []
    lines = wrap(measure, text, size, w, break_words=True, lang=lang)
    if any(measure(l, size) > w for l in lines):   # a single character wider than the box (absurd box): shrink below the floor rather than draw outside
        while size > 6 and any(measure(l, size) > w for l in lines):
            size -= 1
            lines = wrap(measure, text, size, w, break_words=True, lang=lang)
        notes.append("below_floor")
    if len(lines) != len(text.split()) or any(measure(wd, size) > w for wd in text.split()):
        degraded.append("broken_word")
    room = int(h // (size * line_height)) if size * line_height > 0 else 1
    cap = max(1, min(room, max_lines if max_lines is not None else room))
    if len(lines) > cap:
        lines = lines[:cap]
        lines[-1] = ellipsize(measure, lines[-1].rstrip(" ,.;:-") + ELLIPSIS, size, w)
        degraded.append("ellipsis")
    res = _result(measure, lines, size, line_height, ",".join(dict.fromkeys(degraded)), notes)
    _record(res, where)
    return res


def fit_line(measure: Measure, text: str, *, max_w: float, size: float, min_size: float = 16.0, excursion: Excursion = NONE, step: float = 1.0, where: str = "") -> Tuple[float, str, str]:
    """One line (a credit, a label, a name strap): (size, text, degraded). Shrinks from `size` to `min_size` first, then cuts with the ellipsis."""
    text = " ".join(str(text or "").split())
    w, _ = excursion.inner(max_w, 1e9)
    s = float(size)
    while s >= min_size - 1e-9:
        if measure(text, s) <= w:
            _STATS["fit"] += 1
            return s, text, ""
        s -= step
    cut = ellipsize(measure, text, min_size, w)
    res = FitResult([cut], min_size, min_size, measure(cut, min_size), min_size, "min_size,ellipsis")
    _record(res, where)
    return min_size, cut, res.degraded


# ----------------------------------------------------------------------------- the hard post-check
Rect = Tuple[float, float, float, float]


def block_rect(res: FitResult, cx: float, top: float, align: str = "center", x: Optional[float] = None) -> Rect:
    """The box of a drawn block (design units): centred on `cx` (or starting at `x` for align 'left', ending at `x` for 'right'), its top at `top`."""
    if align == "left" and x is not None:
        return (x, top, x + res.width, top + res.height)
    if align == "right" and x is not None:
        return (x - res.width, top, x, top + res.height)
    return (cx - res.width / 2, top, cx + res.width / 2, top + res.height)


def inside(rect: Rect, safe: Rect, tol: float = 0.5) -> bool:
    return rect[0] >= safe[0] - tol and rect[1] >= safe[1] - tol and rect[2] <= safe[2] + tol and rect[3] <= safe[3] + tol


def overlaps(a: Rect, b: Rect, gap: float = 0.0) -> bool:
    return a[0] < b[2] + gap and a[2] > b[0] - gap and a[1] < b[3] + gap and a[3] > b[1] - gap


def verify(res: FitResult, measure: Measure, safe: Rect, cx: float, top: float, excursion: Excursion = NONE, frames: Sequence[Tuple[float, float, float]] = ((1.0, 0.0, 0.0),),
           align: str = "center", x: Optional[float] = None) -> List[str]:
    """What is wrong with the final result (empty = proven inside): for every frame (scale, dx, dy) of the animation the box of the block, grown by the padding and scaled about its centre
    and moved by the offsets, must lie inside `safe`. Every line is measured again with the real measure (not the numbers the fit stored)."""
    problems: List[str] = []
    widths = [measure(l, res.size) for l in res.lines]
    wmax = max(widths, default=0.0)
    base = block_rect(FitResult(res.lines, res.size, res.line_h, wmax, len(res.lines) * res.line_h), cx, top, align, x)
    for i, (sc, dx, dy) in enumerate(frames):
        mx, my = (base[0] + base[2]) / 2, (base[1] + base[3]) / 2
        hw, hh = (base[2] - base[0]) / 2 * sc + excursion.pad_x, (base[3] - base[1]) / 2 * sc + excursion.pad_y
        r = (mx - hw + dx, my - hh + dy, mx + hw + dx, my + hh + dy)
        if not inside(r, safe):
            problems.append(f"frame {i}: box {tuple(round(v, 1) for v in r)} leaves the safe area {tuple(round(v, 1) for v in safe)}")
    return problems
