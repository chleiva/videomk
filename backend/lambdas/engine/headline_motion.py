"""Headline motion (R190, docs/HEADLINE_MOTION.md): how the MAIN text of a scene (title, quote, big statement, section heading, closing line) comes in.

It comes in as ONE smooth motion at the start of the scene: opacity 0 -> 1 with a small vertical settle, a fixed curve that never looks at the narration or at
the plan (a headline must not wait for the voice). Several lines may follow each other by a few hundredths of a second (per LINE, never per word), and a line
is always drawn whole, so no frame shows half a word. The motion is a pure function of the scene time `lt`: the same at every frame, in every chunk.

What stays tied to the narration (engine/sync.py): the reveals of list items, diagram nodes, chart bars, map stops, steps and the karaoke captions.
"""
from typing import Tuple

from .canvas import Canvas, with_alpha
from .easing import ease_out_cubic, progress, smoothstep

HEADLINE_DELAY_S = 0.05     # the first line starts this long after the scene does (never more than 0.25 s)
HEADLINE_DUR_S = 0.50       # one line takes this long from invisible to settled
LINE_STAGGER_S = 0.08       # each further line starts this much after the one above it ...
LINE_STAGGER_MAX_S = 0.12   # ... but the lines together are never spread over more than this (3 lines: 0.06 s each)
HEADLINE_RISE = 0.25        # the text settles up from this share of its font size below its place (a line of 70 px comes up ~17 px, never more than the cap below)
HEADLINE_RISE_MAX_PX = 36.0    # in design units: the giant figure of a stat settles from no further below than a title does
HEADLINE_DONE_S = HEADLINE_DELAY_S + LINE_STAGGER_MAX_S + HEADLINE_DUR_S   # 0.67 s: every headline is fully in by now, whatever the line count
SECONDARY_DELAY_S = 0.35    # accent bars, subtitles and attributions that belong to a headline come in at fixed times after it, never on a word


def line_start(line: int = 0, n_lines: int = 1) -> float:
    """Scene time at which line `line` (0 = top) of an `n_lines` block starts to come in."""
    if n_lines <= 1 or line <= 0:
        return HEADLINE_DELAY_S
    step = min(LINE_STAGGER_S, LINE_STAGGER_MAX_S / (n_lines - 1))
    return HEADLINE_DELAY_S + step * min(line, n_lines - 1)


def enter(lt: float, line: int = 0, n_lines: int = 1) -> Tuple[float, float]:
    """(opacity 0..1, rise 0..HEADLINE_RISE): the opacity follows a smoothstep (no frame changes it by more than 0.1 at 30 fps), the rise an ease-out cubic
    (it moves fast first and settles gently, which reads as one calm motion). `rise` is a share of the font size still to climb."""
    p = progress(lt, line_start(line, n_lines), HEADLINE_DUR_S)
    return smoothstep(p), (1.0 - ease_out_cubic(p)) * HEADLINE_RISE


def dy(rise: float, size: float) -> float:
    """Design units the text still has to climb: `rise` (a share of the font size), at most HEADLINE_RISE_MAX_PX."""
    return min(rise * size, HEADLINE_RISE_MAX_PX)


def max_excursion(size: float) -> Tuple[float, float, float]:
    """(scale, dx, dy) of the worst frame of the entrance for text of `size` design units: no scaling, no sideways slide, and at most `dy` DOWN from its place (the rise).
    engine/text_fit.py reserves this around the text so no frame of the animation leaves the safe box."""
    return 1.0, 0.0, min(HEADLINE_RISE * size, HEADLINE_RISE_MAX_PX)


def text(cv: Canvas, x: float, y: float, s: str, weight: str, size: float, color, lt: float, line: int = 0, n_lines: int = 1, anchor: str = "la") -> None:
    """One whole line of a headline at its place in the entrance: faded in and risen by `enter`, moved at sub-pixel precision (no snapping to pixels)."""
    a, rise = enter(lt, line, n_lines)
    if a <= 0.0:
        return
    cv.text(x, y, s, weight, size, with_alpha(color, a), anchor=anchor, dy=dy(rise, size))
