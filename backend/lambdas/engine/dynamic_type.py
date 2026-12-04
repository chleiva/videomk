"""R530 (dynamic motion v2): KINETIC TYPE for the dynamic motion style: title, quote and stat scenes redrawn the way short-form video sets words (the calm engine, by the owner's
calm rule, brings a headline in as one line-by-line motion and never word by word; that rule is for calm and stays there).

  title   each word springs in (scale 0 -> about 1.2 -> 1, a few hundredths of a second apart, the step follows the music's beat), the key word sits on an accent marker
          that sweeps in behind it, the accent bar under the title grows once the last word has landed, the subtitle slides up after it
  quote   the quote mark pops, then the words spring in fast, the key word on the marker, the attribution after
  stat    the figure counts up from zero and lands with a size punch (the VALUE never passes the real figure: only the size overshoots), the ring sweeps with it, the label
          words spring in after; a year or a value that is not a single number pops in as written (as calm does)

Layout is the calm layout of the same scene (same fit, same sizes, same place), so the words always fit the frame exactly where calm puts them. Colours are the theme's text
colours; the key word on the marker is drawn in whichever of the theme's text, near-black or white has the highest contrast against the accent (WCAG contrast ratio).
Eligible only for a native layout with Latin text and no backdrop picture or visual-style overlay; everything else keeps the calm drawing inside the dynamic camera.
Pure function of (scene, local time, beat period): chunks match.
"""
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from . import dynamic_kit as K
from .canvas import Canvas, with_alpha

INK = (14, 14, 22)
WHITE = (255, 255, 255)
WORD_START_S = 0.08            # the first word starts after the punch of the cut has begun
POP_ZETA, POP_FREQ = 0.6, 3.0   # about 10 percent overshoot (neighbouring words never collide), settled in 0.21 s


def _latin(s: str) -> bool:
    return all(ord(c) < 0x250 or 0x2000 <= ord(c) <= 0x206F or c in "€£¥…“”‘’" for c in s)


def eligible(sc: Dict[str, Any], frame, bg_anim: Any = None) -> bool:
    """True when this scene is drawn as kinetic type: a title, quote or stat with Latin words, laid out natively for this frame, without a backdrop picture (R424) or a visual-style
    overlay (R426) (those keep their calm design inside the dynamic camera)."""
    from .scenes.formats import is_native

    t = sc.get("type")
    p = sc.get("props") if isinstance(sc.get("props"), dict) else {}
    if t not in ("title", "quote", "stat") or p.get("backdrop") or p.get("overlay"):
        return False
    if not is_native(t, frame):
        return False
    text = " ".join(str(p.get(k) or "") for k in ("title", "subtitle", "text", "attribution", "value", "label"))
    return bool(text.strip()) and _latin(text)


# ------------------------------------------------------------------------------------------------ colour
def _lum(c) -> float:
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])


def contrast(a, b) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def marker_ink(accent, text) -> Tuple[int, int, int]:
    """The colour of the key word on the accent marker: the theme's text colour, near-black or white, whichever reads best on the accent."""
    return max((tuple(text[:3]), INK, WHITE), key=lambda c: contrast(c, accent[:3]))


def key_word(tokens: List[str]) -> int:
    """The key word: a token with a digit, else a capitalised token that is not the first, else the longest word of five letters or more, else -1 (no marker)."""
    for i, t in enumerate(tokens):
        if any(ch.isdigit() for ch in t):
            return i
    for i, t in enumerate(tokens):
        core = re.sub(r"\W", "", t)
        if i > 0 and len(core) >= 2 and core[0].isupper():
            return i
    best = max(((len(re.sub(r"\W", "", t)), -i) for i, t in enumerate(tokens)), default=(0, 0))
    return -best[1] if best[0] >= 5 else -1


# ------------------------------------------------------------------------------------------------ words
def stagger(period: float, n_words: int, lo: float, hi: float, total_max: float) -> float:
    """Seconds between two words: a fraction of the beat (so a fast track sets the words faster), at most `total_max` for the whole block."""
    s = max(lo, min(hi, period / 3.0))
    if n_words > 1:
        s = min(s, total_max / (n_words - 1))
    return s


def _pop(since: float) -> Tuple[float, float]:
    """(scale, opacity) of a word `since` seconds after its start."""
    if since <= 0:
        return 0.0, 0.0
    return max(0.0, K.spring(since, POP_ZETA, POP_FREQ)), K.clamp01(since / 0.07)


def draw_words(cv: Canvas, lines: List[str], x_of_line, y_top: float, line_h: float, weight: str, size: float, color, accent, lt: float, t0: float, step: float,
               key: int, marker_ink_col) -> float:
    """Draws the lines word by word: word i starts at t0 + i * step and springs from its centre. `x_of_line(width)` gives a line's left edge (centred or left-aligned). The key
    word (index over all words, -1 for none) sits on an accent marker that sweeps in from its left 0.12 s after the word starts. Returns the time the last word starts."""
    i = 0
    asc = size * 0.78
    for li, line in enumerate(lines):
        words = line.split(" ")
        lw = cv.measure(line, weight, size)
        x = x_of_line(lw)
        y = y_top + li * line_h
        space = cv.measure(" ", weight, size)
        for w in words:
            ww = cv.measure(w, weight, size)
            since = lt - (t0 + i * step)
            s, a = _pop(since)
            if s > 0.01 and a > 0:
                cx, cy = x + ww / 2, y + asc * 0.55
                col = color
                if i == key:
                    p = K.ease_out_cubic((since - 0.12) / 0.22)
                    if p > 0:
                        pad = size * 0.12
                        cv.rrect(x - pad, y - size * 0.06, (ww + 2 * pad) * p, size * 1.0, size * 0.16, fill=tuple(accent[:3]) + (int(255 * min(1.0, a)),))
                        col = marker_ink_col if p > 0.5 else color
                cv.text(cx, cy, w, weight, size * s, with_alpha(col, a), anchor="mm")
            x += ww + space
            i += 1
    return t0 + max(0, i - 1) * step


# ------------------------------------------------------------------------------------------------ the three scenes
def draw_title(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th, ctx, period: float) -> None:
    title = str(props.get("title", "")).strip()
    sub = str(props.get("subtitle", "")).strip()
    fr = ctx.frame
    cx = fr.cx
    land = fr.landscape
    cw = 1480 if land else fr.W - 2 * fr.margin_x
    ch = ctx.bottom - ctx.top
    size, lines = cv.fit_text(title, "bold", cw, 480 if land else ch * 0.6, 124 if land else 124 * fr.type_scale, 28 if land else 40)   # the calm title's fit: same size, same lines
    line_h = size * 1.14
    block_h = len(lines) * line_h
    y0 = (ctx.bottom + ctx.top) / 2 - block_h / 2 - (36 if sub else 0)
    toks = " ".join(lines).split(" ")
    step = stagger(period, len(toks), 0.07, 0.14, 0.9)
    last = draw_words(cv, lines, lambda w: cx - w / 2, y0, line_h, "bold", size, th.title or th.text, th.accent, lt, WORD_START_S, step,
                      key_word(toks), marker_ink(th.accent, th.title or th.text))
    t_after = last + 0.22
    bw = (280 if land else 320) * K.ease_out_expo((lt - t_after) / 0.45)
    by = y0 + block_h + 22
    if bw > 1:
        cv.rrect(cx - bw / 2, by, bw, 10, 5, fill=th.accent)
    if sub:
        p = K.ease_out_cubic((lt - t_after - 0.08) / 0.4)
        if p > 0:
            sub_size, sub_lines = cv.fit_text(sub, "regular", 1300 if land else cw, 160 if land else ch * 0.22, 48 if land else 54, 30)
            for i, line in enumerate(sub_lines):
                cv.text(cx, by + 44 + i * sub_size * 1.3 + (1 - p) * 28, line, "regular", sub_size, with_alpha(th.muted, p), anchor="ma")


def draw_quote(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th, ctx, period: float) -> None:
    text = str(props.get("text", "")).strip()
    who = str(props.get("attribution", "")).strip()
    fr = ctx.frame
    land = fr.landscape
    tx = 240 if land else fr.margin_x + 4
    cw = 1380 if land else fr.W - 2 * fr.margin_x - 8
    ch = ctx.bottom - ctx.top
    size, lines = cv.fit_text(text, "semibold", cw, 470 if land else ch - 330, 70 if land else 70 * fr.type_scale, 34, line_h=1.28)   # the calm quote's fit
    line_h = size * 1.28
    block_h = len(lines) * line_h + (80 if who else 0)
    y0 = (ctx.bottom + ctx.top) / 2 - block_h / 2 + (50 if land else 100)
    s, a = _pop(lt - 0.02)
    if s > 0.01:
        mark = 260 if land else 300
        mx, my = (150, y0 - 20) if land else (tx - 6, y0 + 20)
        cv.text(mx + mark * 0.22, my - mark * 0.3, "“", "bold", mark * s, with_alpha(th.accent, 0.9 * a), anchor="mm")
    toks = " ".join(lines).split(" ")
    step = stagger(period, len(toks), 0.035, 0.08, 1.2)
    last = draw_words(cv, lines, lambda w: tx, y0, line_h, "semibold", size, th.text, th.accent, lt, 0.16, step, key_word(toks), marker_ink(th.accent, th.text))
    if who:
        p = K.ease_out_cubic((lt - last - 0.25) / 0.4)
        if p > 0:
            cv.rrect(tx, y0 + len(lines) * line_h + 30, 60 * p, 6, 3, fill=with_alpha(th.accent, p))
            cv.text(tx + 80 - (1 - p) * 30, y0 + len(lines) * line_h + 10, who if land else cv.wrap(who, "regular", 40 * fr.type_scale, cw - 80)[0], "regular",
                    40 if land else 40 * fr.type_scale, with_alpha(th.muted, p))


COUNT_S = 1.1        # the count-up lasts this long (at most 40 percent of the scene)
LAND_PUNCH = 0.14    # the figure lands this much too big and settles


def count_progress(lt: float, dur: float) -> float:
    """0 -> 1 over the count (ease out cubic): the shown value is value * this, never above the value."""
    d = max(0.3, min(COUNT_S, dur * 0.4))
    return K.ease_out_cubic((lt - 0.1) / d)


def land_scale(lt: float, dur: float) -> float:
    """The figure's size: springs in at the start, then a punch when the count lands, settling in 0.35 s."""
    d = max(0.3, min(COUNT_S, dur * 0.4))
    s_in = max(0.0, K.spring(lt - 0.02, 0.5, 2.8))
    since_land = lt - 0.1 - d
    punch = 1.0 + LAND_PUNCH * (1.0 - K.ease_out_cubic(since_land / 0.35)) if since_land >= 0 else 1.0
    return s_in * punch


def draw_stat(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th, ctx, period: float) -> None:
    from .scenes.base import format_number, parse_number
    from .scenes.text_scenes import RING_STROKE, is_calendar_year, ring_radius, ring_text_size

    value = str(props.get("value", "")).strip()
    label = str(props.get("label", "")).strip()
    fr = ctx.frame
    cx = fr.cx
    land = fr.landscape
    cw = 1200 if land else (fr.W - 2 * fr.margin_x) * 0.94
    ring_r = ring_radius(ctx)
    cy = (ctx.bottom + ctx.top) / 2 - 40
    lab_size, lab_lines = cv.fit_text(label, "semibold", 1300 if land else cw, 150 if land else 190, 54 if land else 54 * fr.type_scale, 32) if label else (0, [])
    lab_h = len(lab_lines) * lab_size * 1.25
    parsed = parse_number(value)
    if parsed and any(ch.isdigit() for ch in parsed[0] + parsed[3]):
        parsed = None
    if parsed and is_calendar_year(parsed, value):
        parsed = None
    count_p = count_progress(lt, dur) if parsed else 1.0
    if parsed:
        pre, val, dec, suf, comma = parsed
        shown = f"{pre}{format_number(val * count_p, dec, comma)}{suf}"
        final_txt = f"{pre}{format_number(val, dec, comma)}{suf}"
        is_pct = suf.strip().startswith("%") and 0 <= val <= 100
    else:
        shown = final_txt = value
        is_pct, val = False, 0.0
    if not land:
        if is_pct:
            cy = (ctx.top + ctx.bottom) / 2 - (2 * ring_r + RING_STROKE + 34 + lab_h) / 2 + ring_r + RING_STROKE / 2
        else:
            size_f = 250 * fr.type_scale * 1.1
            while size_f > 80 and cv.measure(final_txt, "bold", size_f) > cw:
                size_f -= 4
            cy = (ctx.top + ctx.bottom) / 2 - (size_f * 0.8 + 46 + lab_h) / 2 + size_f * 0.4
    if is_pct:
        cv.arc(cx, cy, ring_r, 0, 360, with_alpha(th.card_outline, 1.0) if th.name != "paper" else (31, 41, 55, 40), RING_STROKE)
        sweep = 360 * (val / 100.0) * count_p
        if sweep > 1:
            cv.arc(cx, cy, ring_r, -90, -90 + sweep, th.accent + (255,), RING_STROKE)
        size = ring_text_size(cv, final_txt, ring_r)
    else:
        size = cv.fit_text(final_txt, "bold", cw, 300, 250, 80)[0] if land else size_f
    sc = land_scale(lt, dur)
    room = (cw if not is_pct else 2 * (ring_r - RING_STROKE)) / max(1.0, cv.measure(final_txt, "bold", size))   # the punch never makes the figure wider than its box
    sc = min(sc, max(1.0, room)) if sc > 1.0 else sc
    if sc > 0.01:
        cv.text(cx, cy, shown, "bold", size * sc, with_alpha(th.text, K.clamp01(lt / 0.08)), anchor="mm")
    if label:
        base = cy + ((330 if land else ring_r + RING_STROKE / 2 + 34) if is_pct else (190 if land else size * 0.4 + 46))
        toks = " ".join(lab_lines).split(" ")
        draw_words(cv, lab_lines, lambda w: cx - w / 2, base, lab_size * 1.25, "semibold", lab_size, th.muted, th.accent, lt, 0.45,
                   stagger(period, len(toks), 0.05, 0.1, 0.6), -1, th.muted)


DRAW = {"title": draw_title, "quote": draw_quote, "stat": draw_stat}


def render(r, sc: Dict[str, Any], lt: float, period: float) -> Image.Image:
    """The kinetic frame of a title, quote or stat scene at local time lt, at the output size: the calm background of the scene (same ambient drift or moving background), then the
    kinetic words. No captions (the dynamic renderer draws pop captions over every scene)."""
    from . import numfmt

    fr = r.frame
    cv = Canvas(fr.W, fr.H, ss=r.ss)
    bg_t = max(0.0, lt) + (float(sc["bg_t0"]) if r.bg_anim is not None and "bg_t0" in sc else r._ambient_phase(sc))
    cv.background(r.theme, bg_t, ambience=True, anim=r.bg_anim)
    with numfmt.language_scope(r.ctx.language):
        DRAW[sc["type"]](cv, sc.get("props") or {}, max(0.0, lt), float(sc["duration"]), r.theme, r.ctx, period)
    if r.big and not r.draft:
        return cv.to_rgb((r.out_w, r.out_h))
    img = cv.to_rgb()
    if img.size != (r.out_w, r.out_h):
        img = img.resize((r.out_w, r.out_h), Image.BILINEAR if r.draft else Image.LANCZOS)
    return img
