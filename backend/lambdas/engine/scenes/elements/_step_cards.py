"""R407: the `steps` scene (numbered cards) with a TEXT FIT GUARANTEE.

The old scene sized the cards first and the words after, so a two-line title in a 3-column card ran out of the card (owner QA, 3 Dec 2026). Here the order is reversed:

  1. every candidate layout (rows of cards: a list, 2/3/4 columns, the last row centred) is PLANNED with real font metrics (Inter at 4x, the ink box of every line, descenders and accents);
  2. one label size for all cards is searched from large to small: balanced wrapping first (even lines, no orphan word), then a smaller size, never below the floor;
  3. only at the floor, and only as the last resort, a word wider than the card is broken with a hyphen and lines past the maximum are cut with a clean ellipsis;
  4. `verify` checks the finished plan: every glyph box inside its card with at least PAD_MIN, cards inside the content box above the caption band, no overlapping cards,
     drawn sizes at least MIN_READABLE_PX. A plan that fails is replaced by a simpler one (a plain list, then one line per card without detail). The last one passes by construction.

The planner is pure geometry (no canvas, no pixels), so the tests assert the same boxes the renderer draws. Plans are cached per (content, frame): the per-frame cost is drawing only.
"""
import math
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ... import script_text
from ...canvas import Canvas, load_font, partial_polyline, with_alpha
from ...easing import ease_out_back, ease_out_cubic, progress, reveal_times
from ...frame import MIN_READABLE_PX
from ...theme import Theme
from ..base import SceneCtx, heading

SS = 4                 # measuring scale: fonts are loaded at 4x the design size and divided back
PAD_MIN = 12.0         # least distance (design px) between any glyph box and the edge of its card
LABEL_LH = 1.18
DETAIL_LH = 1.3
SAFETY = 0.985         # measured widths may use at most this much of the line (hinting differs a little between canvas scales)

Box = Tuple[float, float, float, float]


@lru_cache(maxsize=64)
def _font(weight: str, px: int):
    return load_font(weight, px)


def _f(weight: str, size: float):
    return _font(weight, max(1, int(round(size * SS))))


@lru_cache(maxsize=40000)
def text_w(text: str, weight: str, size: float) -> float:
    return _f(weight, size).getlength(text) / SS


def metrics(weight: str, size: float) -> Tuple[float, float]:
    a, d = _f(weight, size).getmetrics()
    return a / SS, d / SS


def ink_box(text: str, weight: str, size: float, x: float, baseline: float) -> Box:
    """The box the glyphs of `text` really cover when drawn with its left edge at x on `baseline` (descenders, accents and all)."""
    l, t, r, b = _f(weight, size).getbbox(text, anchor="ls")
    return (x + l / SS, baseline + t / SS, x + r / SS, baseline + b / SS)


# ----------------------------------------------------------------------------- wrapping
def _greedy(words: Sequence[str], weight: str, size: float, w: float) -> List[str]:
    lines: List[str] = []
    cur = ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if not cur or text_w(trial, weight, size) <= w:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def wrap_balanced(text: str, weight: str, size: float, w: float) -> List[str]:
    return list(_wrap_balanced(text, weight, size, round(w, 1)))


@lru_cache(maxsize=8000)
def _wrap_balanced(text: str, weight: str, size: float, w: float) -> Tuple[str, ...]:
    """Greedy wrap, then the narrowest width that keeps the same number of lines: even lines instead of one long line and an orphan word."""
    words = text.split()
    if not words:
        return ()
    w = w * SAFETY
    lines = _greedy(words, weight, size, w)
    if len(lines) < 2:
        return tuple(lines)
    lo, hi = max(text_w(x, weight, size) for x in words), w
    if lo >= hi:
        return tuple(lines)
    for _ in range(10):
        mid = (lo + hi) / 2
        if len(_greedy(words, weight, size, mid)) <= len(lines):
            hi = mid
        else:
            lo = mid
    return tuple(_greedy(words, weight, size, hi))


def fits_width(lines: Sequence[str], weight: str, size: float, w: float) -> bool:
    return all(text_w(x, weight, size) <= w * SAFETY for x in lines)


def break_words(lines: Sequence[str], weight: str, size: float, w: float) -> List[str]:
    """Last resort: a word wider than the card is cut with a hyphen (never a glyph outside the card)."""
    out: List[str] = []
    for line in lines:
        for word in line.split(" "):
            while text_w(word, weight, size) > w * SAFETY and len(word) > 3:
                k = len(word) - 1
                while k > 2 and text_w(word[:k] + "-", weight, size) > w * SAFETY:
                    k -= 1
                out.append(word[:k] + "-")
                word = word[k:]
            out.append(word)
    return _greedy(out, weight, size, w * SAFETY) if out else []


def ellipsize(text: str, weight: str, size: float, w: float) -> str:
    """`text` cut at a word (or a letter, for one long word) so that it plus a single ellipsis fits in w."""
    text = text.strip()
    if text_w(text, weight, size) <= w * SAFETY:
        return text
    words = text.split()
    while words:
        cand = " ".join(words).rstrip(" ,;:.-–—") + "…"
        if text_w(cand, weight, size) <= w * SAFETY:
            return cand
        if len(words) == 1:
            words[0] = words[0][:-1]
            if not words[0]:
                break
        else:
            words.pop()
    return "…"


def block_h(weight: str, size: float, n: int, lh: float) -> float:
    if n <= 0:
        return 0.0
    a, d = metrics(weight, size)
    return a + d + (n - 1) * size * lh


# ----------------------------------------------------------------------------- one card's words
@dataclass
class Words:
    label: List[str]
    S: float
    detail: List[str]
    D: float
    h_label: float
    h_detail: float
    trimmed: bool = False

    @property
    def block(self) -> float:
        return self.h_label + (12.0 + self.h_detail if self.detail else 0.0)


def _need(step: Dict[str, Any], tw: float, S: float, force: bool, simple: bool = False) -> Optional[Words]:
    """The words of one card at label size S in a line width tw, or None when they do not fit without trimming (force: always a result, trimmed if it must be)."""
    label = script_text.to_plain(str(step.get("label") or "")).strip()
    detail = "" if simple else script_text.to_plain(str(step.get("detail") or "")).strip()
    max_l = 1 if simple else (3 if force else (3 if S >= 30 else 4))
    trimmed = False
    lines = wrap_balanced(label, "bold", S, tw)
    if not fits_width(lines, "bold", S, tw) or len(lines) > max_l:
        if not force:
            return None
        lines = break_words(lines, "bold", S, tw)
        if len(lines) > max_l:
            lines = lines[:max_l - 1] + [ellipsize(" ".join(lines[max_l - 1:]), "bold", S, tw)]
            trimmed = True
    d_lines: List[str] = []
    D = 0.0
    if detail:
        d0 = max(24.0 if S >= 30 else float(MIN_READABLE_PX), min(34.0, round(S * 0.56)))
        D = d0
        chosen: Optional[List[str]] = None
        for max_d in ((2, 3) if S >= 30 else (2, 3, 4)):                      # fewer lines first (a smaller detail is better than a taller card), three at most
            D = d0
            while D >= (24.0 if S >= 30 else float(MIN_READABLE_PX)):
                dl = wrap_balanced(detail, "regular", D, tw)
                if fits_width(dl, "regular", D, tw) and len(dl) <= max_d:
                    chosen = dl
                    break
                D -= 2
            if chosen is not None:
                break
        if chosen is None:
            if not force:
                return None
            D = 24.0 if S >= 26 else float(MIN_READABLE_PX)
            dl = break_words(wrap_balanced(detail, "regular", D, tw), "regular", D, tw)
            if len(dl) > 2:
                dl = dl[:1] + [ellipsize(" ".join(dl[1:]), "regular", D, tw)]
            chosen, trimmed = dl, True
        d_lines = chosen
    return Words(lines, S, d_lines, D, block_h("bold", S, len(lines), LABEL_LH), block_h("regular", D, len(d_lines), DETAIL_LH) if d_lines else 0.0, trimmed)


# ----------------------------------------------------------------------------- the plan
@dataclass
class CardGeo:
    i: int
    rect: Box                       # x0, y0, x1, y1
    badge: Tuple[float, float, float, float]   # cx, cy, radius, font size
    label: List[Tuple[str, float, float]]      # text, x, baseline
    S: float
    detail: List[Tuple[str, float, float]]
    D: float
    glyphs: List[Box] = field(default_factory=list)


@dataclass
class StepsGeo:
    layout: str                     # "list" | "grid"
    rows: List[int]
    cards: List[CardGeo]
    S: float
    level: int                      # 0 normal, 1 simplified list, 2 one line each
    connectors: Dict[int, Tuple[str, List[Tuple[float, float]]]]   # i -> ("chevron"|"elbow", points) leading from card i to card i+1
    trimmed: bool = False
    lost: int = 0                   # words cut by an ellipsis (0 unless trimmed)
    gx: float = 0.0
    rgap: float = 0.0


def _rows_for(n: int, cols: int) -> List[int]:
    rows = math.ceil(n / cols)
    return [cols] * (rows - 1) + [n - cols * (rows - 1)]


def _candidates(n: int, landscape: bool, wide: bool = False) -> List[Tuple[str, List[int]]]:
    """The layouts to try: a list (not in landscape: a tall column of wide rows is for narrow frames), grids of 2 to 4 columns with the last row centred. `wide`: the fallback tiers also try
    everything else (a list in landscape, three rows, four columns in portrait)."""
    out: List[Tuple[str, List[int]]] = []
    if wide or not landscape:
        out.append(("list", [1] * n))
    for cols in range(2, min(n, 4) + 1):
        r = _rows_for(n, cols)
        if len(r) > 1 and r[-1] == 1 and cols >= 3:      # never a lone card dangling on the last row of a 3+ column grid
            continue
        if landscape and len(r) > 2 and not wide:
            continue
        if (not landscape) and cols > 3 and not wide:
            continue
        out.append(("grid", r))
    if landscape and n <= 4 and not any(k == "grid" and r == [n] for k, r in out):
        out.append(("grid", [n]))
    return out


def _needs(ws: List[Words], rows: List[int], layout: str, pad: float, header: float, rb: float) -> List[float]:
    """Height of each row (a grid: its tallest card) or of each card (a list: each its own, so one long card does not make the others tall)."""
    if layout == "list":
        return [2 * pad + max(2 * rb, w.block) for w in ws]
    out, k = [], 0
    for r in rows:
        out.append(pad + header + max(w.block for w in ws[k:k + r]) + pad)
        k += r
    return out


def _plan(steps: List[Dict[str, Any]], layout: str, rows: List[int], area: Box, landscape: bool, ts: float, force: bool, simple: bool, tight: bool = False, s_floor: Optional[float] = None) -> Optional[StepsGeo]:
    n = len(steps)
    ax0, ay0, ax1, ay1 = area
    aw, ah = ax1 - ax0, ay1 - ay0
    cols = max(rows)
    gx = 64.0 if landscape else (40.0 if layout == "list" else 52.0)
    rgap = 30.0 if layout == "list" else (48.0 if landscape else 48.0)
    cw = (aw - gx * (cols - 1)) / cols
    pad = 28.0 if landscape else (26.0 if layout == "grid" else 24.0)
    rb = (26.0 if landscape else 28.0) if layout == "grid" else (30.0 if landscape else 30.0 * min(ts, 1.1))
    if tight:                                            # a short area (square frame, many cards): smaller badge and padding, a thinner gap
        pad, rb, rgap = 18.0, 22.0, 18.0
    header = 2 * rb + 14.0
    tx_off = pad + 2 * rb + 26.0
    tw = (cw - 2 * pad) if layout == "grid" else (cw - tx_off - pad)
    if tw < 80:
        return None
    s_max = (60.0 if n <= 3 else 54.0) if landscape else 52.0 * min(ts, 1.15)
    s_min = (30.0 if landscape else 34.0) if not force else 26.0
    if tight:
        s_min = 28.0 if not force else 22.0
    if s_floor is not None:
        s_min = s_floor
    s_max = float(round(max(s_max, s_min)))
    S = s_max
    chosen: Optional[Tuple[float, List[Words]]] = None
    while S >= s_min - 1e-6:
        words = [_need(st, tw, S, force and S - 2 < s_min, simple) for st in steps]
        if all(w is not None for w in words):
            ws: List[Words] = words  # type: ignore[assignment]
            needs = _needs(ws, rows, layout, pad, header, rb)
            total = sum(needs) + rgap * (len(rows) - 1)
            if total <= ah + 1e-6:
                chosen = (S, ws)
                break
        S -= 2.0
    if chosen is None:
        return None
    S, ws = chosen
    needs = _needs(ws, rows, layout, pad, header, rb)
    slack = ah - (sum(needs) + rgap * (len(rows) - 1))
    grow = min(slack / len(needs), 0.3 * min(needs), 60.0) if slack > 0 else 0.0
    heights = [h + grow for h in needs]
    total = sum(heights) + rgap * (len(rows) - 1)
    y = ay0 + (ah - total) / 2
    cards: List[CardGeo] = []
    row_y: List[Tuple[float, float]] = []
    k = 0
    for ri, r in enumerate(rows):
        h = heights[ri]
        row_need = needs[ri]
        row_w = r * cw + gx * (r - 1)
        x_start = ax0 + (aw - row_w) / 2          # a short last row is centred
        row_y.append((y, h))
        for c in range(r):
            i = k + c
            w = ws[i]
            x = x_start + c * (cw + gx)
            rect = (x, y, x + cw, y + h)
            if layout == "grid":
                top = y + (h - row_need) / 2 + pad
                badge = (x + pad + rb, top + rb, rb, rb * 1.04)
                tx, ty = x + pad, top + header
            else:
                badge = (x + pad + rb, y + h / 2, rb, rb * 1.04)
                tx, ty = x + tx_off, y + (h - w.block) / 2
            a_l, _d = metrics("bold", w.S)
            lab = [(t, tx, ty + a_l + j * w.S * LABEL_LH) for j, t in enumerate(w.label)]
            det: List[Tuple[str, float, float]] = []
            if w.detail:
                a_d, _dd = metrics("regular", w.D)
                dy0 = ty + w.h_label + 12.0
                det = [(t, tx, dy0 + a_d + j * w.D * DETAIL_LH) for j, t in enumerate(w.detail)]
            g = [ink_box(t, "bold", w.S, bx, by) for t, bx, by in lab] + [ink_box(t, "regular", w.D, bx, by) for t, bx, by in det]
            cards.append(CardGeo(i, rect, badge, lab, w.S, det, w.D, g))
        k += r
        y += h + rgap
    conn: Dict[int, Tuple[str, List[Tuple[float, float]]]] = {}
    k = 0
    for ri, r in enumerate(rows):
        for c in range(r):
            i = k + c
            if i + 1 >= n:
                break
            x0, y0, x1, y1 = cards[i].rect
            if layout == "list":
                bx = cards[i].badge[0]
                conn[i] = ("chevron", [(bx - 12, y1 + rgap / 2 - 5), (bx, y1 + rgap / 2 + 6), (bx + 12, y1 + rgap / 2 - 5)])
            elif c < r - 1:
                cy = (y0 + y1) / 2
                ax = x1 + gx / 2
                conn[i] = ("chevron", [(ax - 7, cy - 16), (ax + 7, cy), (ax - 7, cy + 16)])
            elif rgap >= 40:                            # the end of a row: an elbow down the gap to the first card of the next row
                nx0, ny0, nx1, _ny1 = cards[k + r].rect if k + r < n else cards[i + 1].rect
                ym = y1 + rgap / 2
                xt = (nx0 + nx1) / 2
                conn[i] = ("elbow", [((x0 + x1) / 2, y1 + 2), ((x0 + x1) / 2, ym), (xt, ym), (xt, ny0 - 12)])
        k += r
    lost = 0
    for st, w in zip(steps, ws):
        orig = len(script_text.to_plain(str(st.get("label") or "")).split()) + (0 if simple else len(script_text.to_plain(str(st.get("detail") or "")).split()))
        lost += max(0, orig - sum(len(t.rstrip("…").split()) for t in w.label + w.detail))
    return StepsGeo(layout, rows, cards, S, 0, conn, any(w.trimmed for w in ws), lost, gx, rgap)


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def verify(geo: StepsGeo, area: Box, pad_min: float = PAD_MIN) -> List[str]:
    """Every rule the finished plan must meet; an empty list is a pass."""
    bad: List[str] = []
    ax0, ay0, ax1, ay1 = area
    for c in geo.cards:
        x0, y0, x1, y1 = c.rect
        if x0 < ax0 - 0.5 or x1 > ax1 + 0.5 or y0 < ay0 - 0.5 or y1 > ay1 + 0.5:
            bad.append(f"card {c.i} leaves the content area")
        for g in c.glyphs:
            if g[0] < x0 + pad_min or g[2] > x1 - pad_min or g[1] < y0 + pad_min or g[3] > y1 - pad_min:
                bad.append(f"card {c.i} text box {tuple(round(v, 1) for v in g)} leaves the card (padding {pad_min})")
        if c.S < MIN_READABLE_PX or (c.detail and c.D < MIN_READABLE_PX):
            bad.append(f"card {c.i} text under {MIN_READABLE_PX}px")
        bcx, bcy, br, _fs = c.badge
        if bcx - br < x0 + pad_min or bcy - br < y0 + pad_min or bcy + br > y1 - pad_min:
            bad.append(f"card {c.i} badge leaves the card")
    for a in range(len(geo.cards)):
        for b in range(a + 1, len(geo.cards)):
            if _overlap(geo.cards[a].rect, geo.cards[b].rect):
                bad.append(f"cards {a} and {b} overlap")
    return bad


@lru_cache(maxsize=48)
def plan_cached(key: Tuple, area: Box, landscape: bool, ts: float) -> StepsGeo:
    steps = [{"label": s[0], "detail": s[1]} for s in key]
    return plan_steps(steps, area, landscape, ts)


def plan_steps(steps: List[Dict[str, Any]], area: Box, landscape: bool, ts: float = 1.0) -> StepsGeo:
    """The best layout for these cards in this area, verified; falls back to simpler plans when a check fails (never returns a plan with text outside its card)."""
    n = len(steps)
    # tier 0 is the normal plan (no trimming, type from 30 px); each next tier gives up a little more, in this order: padding and badge (tight), the type floor (26 px, then 22 px = MIN_READABLE_PX),
    # then trimming (hyphen, ellipsis), then the detail line. A tier tries every layout and keeps the best; the first tier with a verified plan wins.
    tiers = ((False, False, False, None), (True, False, False, 26.0), (True, False, False, 22.0), (True, True, False, 24.0), (True, True, False, 22.0), (True, True, True, 22.0))
    for level, (tight, force, simple, floor) in enumerate(tiers):
        best: Optional[StepsGeo] = None
        best_score = 0.0
        for layout, rows in _candidates(n, landscape, wide=level > 0):
            g = _plan(steps, layout, rows, area, landscape, ts, force, simple, tight, floor)
            if g is None or verify(g, area):
                continue
            # prefer the larger type; a single column in a portrait frame wins a tie (it is the reading order); a lone card on the last row costs a little
            pen = 4.0 if (len(rows) > 1 and rows[-1] == 1) else 0.0
            score = g.S - pen + (0.5 if layout == "list" else 0.0) - 4.0 * g.lost
            if best is None or score > best_score:
                best, best_score = g, score
        if best is not None:
            best.level = level
            return best
    raise ValueError("steps: no area to draw in")           # unreachable for the frames of the product; a caller never gets a plan with text outside its card


# ----------------------------------------------------------------------------- drawing
def _mix(a, b, t: float) -> Tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))  # type: ignore[return-value]


def _ink(c) -> Tuple[int, int, int]:
    lum = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
    return (255, 255, 255) if lum < 150 else (20, 24, 39)


UNLIT = 0.72      # how much of the text colour an earlier (already named) step keeps: AA contrast on the glass in every theme


def draw(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    steps = props["steps"]
    n = len(steps)
    fr = ctx.frame
    land = fr.landscape
    y = heading(cv, th, str(props.get("title", "")), lt, y=ctx.top + 20, ctx=ctx)
    x0, _y0, x1, _y1 = ctx.box
    area = (float(x0), float(y + (10 if land else 0)), float(x1), float(ctx.bottom - 10))
    key = tuple((str(s.get("label", "")), str(s.get("detail", ""))) for s in steps)
    try:
        geo = plan_cached(key, area, land, fr.type_scale)
    except ValueError:      # no layout puts the words inside the cards in this area (never happens for the product's frames): draw the heading only, never text outside a card
        return
    times = reveal_times(n, dur, props.get("cues"))
    for i, c in enumerate(geo.cards):
        p = progress(lt, times[i], 0.55)
        if p <= 0:
            continue
        a = ease_out_cubic(progress(lt, times[i], 0.3))
        dy = (1 - ease_out_back(p, 1.1)) * 30
        nxt = times[i + 1] if i + 1 < n else None
        lit = ease_out_cubic(progress(lt, times[i], 0.4)) * (1 - (ease_out_cubic(progress(lt, nxt, 0.4)) if nxt is not None else 0.0))
        rx0, ry0, rx1, ry1 = c.rect
        w, h = rx1 - rx0, ry1 - ry0
        cv.card(rx0, ry0 + dy, w, h, th, r=28, alpha=a)
        cv.line([(rx0 + 30, ry0 + dy + 1.5), (rx1 - 30, ry0 + dy + 1.5)], with_alpha((255, 255, 255), 0.10 * a), width=1.5, round_caps=False)   # the glass edge light
        if lit > 0.02:
            cv.rrect(rx0, ry0 + dy, w, h, 28, outline=with_alpha(th.accent, a * lit), width=4)
        bcx, bcy, br, bfs = c.badge
        fill = _mix(th.muted, th.accent, lit)
        cv.ellipse(bcx, bcy + dy, br, br, fill=with_alpha(fill, a))
        cv.text(bcx, bcy + dy + 1, str(i + 1), "bold", bfs, with_alpha(_ink(fill), a), anchor="mm")
        tcol = _mix(th.muted, th.text, UNLIT + (1 - UNLIT) * lit)
        for text, tx, base in c.label:
            cv.text(tx, base + dy, text, "bold", c.S, with_alpha(tcol, a), anchor="ls")
        for text, tx, base in c.detail:
            cv.text(tx, base + dy, text, "regular", c.D, with_alpha(th.muted, a), anchor="ls")
        link = geo.connectors.get(i - 1)            # the connector from the previous card arrives with this one
        if link is not None:
            kind, pts = link
            col = with_alpha(th.accent, a * 0.9)
            if kind == "chevron":
                cv.line(pts, col, width=6 if land else 5)
            else:
                path = partial_polyline(pts, ease_out_cubic(progress(lt, times[i], 0.5)))
                cv.line(path, with_alpha(th.accent, a * 0.55), width=4)
                if len(path) == len(pts):
                    tx, ty = pts[-1]
                    cv.polygon([(tx - 9, ty - 4), (tx + 9, ty - 4), (tx, ty + 10)], with_alpha(th.accent, a * 0.8))
