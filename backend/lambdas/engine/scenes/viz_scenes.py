import math
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from .. import headline_motion as hm, numfmt, scene_i18n
from ..canvas import Canvas, partial_polyline, with_alpha
from ..easing import ease_in_out_cubic, ease_out_back, ease_out_cubic, lerp, progress, reveal_times
from ..theme import Theme
from .base import SceneCtx, format_number, heading
from . import diagram_fit as fit

MAX_NODES = 10


# ------------------------------------------------------------------ diagram
def layout_diagram(nodes: List[Dict[str, Any]], edges: List[List[Any]]) -> Dict[str, int]:
    """Longest-path layering (cycle-safe). Returns node id -> layer index."""
    ids = [str(n["id"]) for n in nodes]
    layer = {i: 0 for i in ids}
    clean = [(str(e[0]), str(e[1])) for e in edges if len(e) >= 2 and str(e[0]) in layer and str(e[1]) in layer and str(e[0]) != str(e[1])]
    for _ in range(len(ids)):
        changed = False
        for a, b in clean:
            if layer[b] < layer[a] + 1 and layer[a] + 1 < len(ids):
                layer[b] = layer[a] + 1
                changed = True
        if not changed:
            break
    return layer


def _diagram_geometry(cv: Canvas, props: Dict[str, Any], top: float, bottom: float):
    nodes = [n for n in (props.get("nodes") or []) if isinstance(n, dict) and "id" in n][:MAX_NODES]
    edges = [e for e in (props.get("edges") or []) if isinstance(e, (list, tuple)) and len(e) >= 2]
    layer = layout_diagram(nodes, edges)
    n_layers = (max(layer.values()) + 1) if layer else 1
    area_x0, area_x1 = 140, 1780
    gap = 130 if n_layers <= 4 else 90
    # Edge labels wrap to <=2 lines of <=190px, so a modest gap is enough and nodes stay big.
    label_w = max((max((cv.measure(l, "regular", 24) for l in cv.wrap(str(e[2]), "regular", 24, 190)), default=0.0)
                   for e in edges if len(e) >= 3 and e[2]), default=0.0)
    if label_w:
        gap = max(gap, min(label_w + 70, 250))
    big = 1.25 if n_layers <= 3 else 1.0
    node_w = min(340.0 * big, (area_x1 - area_x0 - gap * (n_layers - 1)) / n_layers)
    node_h = (104.0 if node_w > 230 else 92.0) * (big if node_w > 280 else 1.0)
    cols: Dict[int, List[Dict[str, Any]]] = {}
    for n in nodes:
        cols.setdefault(layer[str(n["id"])], []).append(n)
    max_col = max((len(v) for v in cols.values()), default=1)
    vgap = 36
    total_h_max = max_col * node_h + (max_col - 1) * vgap
    if total_h_max > bottom - top:  # compress
        node_h = max(70.0, ((bottom - top) - (max_col - 1) * vgap) / max_col)
    used_w = n_layers * node_w + (n_layers - 1) * gap
    x_start = (area_x0 + area_x1) / 2 - used_w / 2
    cy_mid = (top + bottom) / 2
    pos: Dict[str, Tuple[float, float]] = {}
    order: List[str] = []
    for li in range(n_layers):
        col = cols.get(li, [])
        col_h = len(col) * node_h + (len(col) - 1) * vgap
        for k, n in enumerate(col):
            x = x_start + li * (node_w + gap)
            y = cy_mid - col_h / 2 + k * (node_h + vgap)
            pos[str(n["id"])] = (x, y)
            order.append(str(n["id"]))
    return nodes, edges, pos, order, node_w, node_h, layer


def diagram_cues(props: Dict[str, Any], dur: float) -> List[float]:
    n = min(len(props.get("nodes") or []), MAX_NODES)
    return reveal_times(n, dur, props.get("cues"), first=0.12, last=0.78)


def _arrowhead(cv: Canvas, pts, color) -> None:
    ex, ey = pts[-1]
    px, py = pts[-2]
    ang = math.atan2(ey - py, ex - px)
    s = 18
    tip = (ex + math.cos(ang) * 12, ey + math.sin(ang) * 12)
    cv.polygon(
        [tip, (tip[0] - s * math.cos(ang - 0.45), tip[1] - s * math.sin(ang - 0.45)),
         (tip[0] - s * math.cos(ang + 0.45), tip[1] - s * math.sin(ang + 0.45))],
        fill=color,
    )


def _edge_label(cv: Canvas, th: Theme, text: str, run_a: float, run_b: float, y_line: float, alpha: float) -> None:
    lines = cv.wrap(text, "regular", 24, 190)[:2]
    tw = max(cv.measure(l, "regular", 24) for l in lines)
    lh = 28
    h = len(lines) * lh + 10
    lx = (run_a + run_b) / 2
    bottom = y_line - 14  # sits just above the arrow's final run
    cv.rrect(lx - tw / 2 - 10, bottom - h, tw + 20, h, 12, fill=with_alpha(th.bg_top, 0.8 * alpha))
    for i, l in enumerate(lines):
        cv.text(lx, bottom - h + 5 + i * lh + lh / 2, l, "regular", 24, with_alpha(th.text, alpha), anchor="mm")


def draw_diagram(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    """The styled flow (scenes/flow_scenes.py): `style` and `accent` props, the default look when they are missing or unknown."""
    if props.get("diagram_v3"):   # R541 (docs/DIAGRAM_V3_R541.md): set by engine/diagram_v3_plan.py only where the knob `diagram_v3_on` was on; False = the content does not fit that system, the drawing below
        from . import diagram_v3

        if diagram_v3.draw_diagram(cv, props, lt, dur, th, ctx):
            return
    if props.get("flow_v2"):   # R431 (docs/FLOW_V2_R431.md): set by engine/flow_plan.py only where the knob `flow_v2_on` was on; False = no variant fits its text, today's diagram below
        from . import flow_v2

        if flow_v2.draw(cv, props, lt, dur, th, ctx):
            return
    from .flow_scenes import draw

    draw(cv, props, lt, dur, th, ctx)


# ------------------------------------------------------------------ chart
def _fmt(v: float, unit: str) -> str:
    dec = 0 if abs(v) >= 100 or float(v).is_integer() else 1 if abs(v) >= 10 else 2
    s = format_number(v, dec, abs(v) >= 1000)
    mark = "," if numfmt.current_language() == "es" else "."   # the video's decimal mark (the number is already written the way its language does)
    if mark in s:
        s = s.rstrip("0").rstrip(mark)
    if unit in ("$", "€", "£"):
        return unit + s
    return s + (unit if unit in ("%", "x") else (" " + unit if unit else ""))


CHART_FIRST_CUE_S = 1.2   # a chart never sits on empty axes waiting for the voice to name its first value (QA review: 6 s of empty axes): the first bar or point is up by now


def chart_times(n: int, dur: float, cues: Any) -> List[float]:
    """When each value of a chart appears: with the voice, except that the first one never waits longer than CHART_FIRST_CUE_S (the later ones keep their own moments)."""
    times = list(reveal_times(n, dur, cues, first=0.15, last=0.7))
    if times and times[0] > CHART_FIRST_CUE_S:
        times[0] = CHART_FIRST_CUE_S
    return times


def chart_cues(props: Dict[str, Any], dur: float) -> List[float]:
    return chart_times(len(props.get("values") or []), dur, props.get("cues"))


def draw_chart(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    labels = [str(x) for x in (props.get("labels") or [])][:12]
    try:
        values = [float(v) for v in (props.get("values") or [])][: len(labels)]
    except (TypeError, ValueError):
        values = []
    n = min(len(labels), len(values))
    fr = ctx.frame
    land = fr.landscape
    ts = 1.15      # type scale of the small chart text (axis, categories, values): 24 px at 1080p was the smallest text of the landscape charts in the QA review
    top = heading(cv, th, str(props.get("title", "")), lt, y=ctx.top + 20, ctx=ctx) if props.get("title") else ctx.top + 50
    if n == 0:
        return
    unit = str(props.get("unit", ""))
    kind = str(props.get("kind", "bar"))
    if not land and kind != "line" and n > 5:     # many categories: one row each; up to five stay classic columns
        return _hbars(cv, props, ctx, lt, dur, th, labels, values, n, unit, top)
    x0, x1 = (200, 1760) if land else (fr.margin_x + 100, fr.W - fr.margin_x)
    y_top, y_base = top + 60, ctx.bottom - 70
    vmax = max(max(values[:n]), 0.0) or 1.0
    vmin = min(min(values[:n]), 0.0) if kind == "bar" else min(values[:n])
    if kind == "line":
        pad = (vmax - vmin) * 0.12 or 1
        vmin, vmax = vmin - pad, vmax + pad
    rng = (vmax - vmin) or 1.0

    def ypos(v: float) -> float:
        return y_base - (v - vmin) / rng * (y_base - y_top)

    # grid
    gp = ease_out_cubic(progress(lt, 0.0, 0.6))
    for k in range(5):
        gy = y_base - (y_base - y_top) * k / 4
        cv.line([(x0, gy), (x1, gy)], with_alpha(th.card_outline if th.name != "paper" else (31, 41, 55, 30), gp * (1.0 if k else 1.6)), 2, round_caps=False)
        if k:
            cv.text(x0 - 16, gy, _fmt(vmin + rng * k / 4, unit if unit != "%" else "%"), "regular", 24 * ts, with_alpha(th.muted, gp), anchor="rm")
    times = chart_times(n, dur, props.get("cues"))
    slot = (x1 - x0) / n
    highlight = props.get("highlight")
    if kind == "line":
        pts = [(x0 + slot * (i + 0.5), ypos(values[i])) for i in range(n)]
        total_p = ease_in_out_cubic(progress(lt, times[0], max(0.8, times[-1] - times[0] + 0.5)))
        part = partial_polyline(pts, total_p)
        lab_w = max(cv.measure(l, "regular", 28 * ts) for l in labels[:n])
        stride = max(1, math.ceil((lab_w + 14) / slot))                      # thin the x labels (and values) when the slots are narrower than the words
        val_w = max(cv.measure(_fmt(v, unit), "semibold", 30 * ts) for v in values[:n])
        vstride = max(1, math.ceil((val_w + 12) / slot))
        if len(part) >= 2:
            cv.polygon(part + [(part[-1][0], y_base), (part[0][0], y_base)], with_alpha(th.accent, 0.16))
            cv.line(part, th.accent + (255,), 8)
        for i, (px, py) in enumerate(pts):
            dp = ease_out_back(progress(lt, times[i] + 0.1, 0.4), 2)
            if dp > 0:
                cv.ellipse(px, py, 13 * dp, 13 * dp, fill=th.accent2 + (255,), outline=(255, 255, 255, 255), width=3)
                if i % vstride == 0 or i == n - 1:
                    cv.text(px, py - 34, _fmt(values[i], unit), "semibold", 30 * ts, with_alpha(th.text, min(1, dp)), anchor="mb")
            if i % stride == 0:
                cv.text(px, y_base + 18, labels[i], "regular", 28 * ts, with_alpha(th.muted, gp), anchor="ma")
        return
    bw = min(150.0 if land else 190.0, slot * 0.56)
    for i in range(n):
        p = ease_out_cubic(progress(lt, times[i], 0.9))
        cx = x0 + slot * (i + 0.5)
        zero_y = ypos(0.0 if vmin < 0 else vmin)
        top_y = zero_y + (ypos(values[i]) - zero_y) * p
        col = th.accent2 if (highlight is not None and int(highlight) == i) else th.accent
        a, b = sorted((zero_y, top_y))
        if b - a > 1:
            cv.shadow(cx - bw / 2, a, bw, b - a, 14, blur=14, dy=8, alpha=th.shadow_alpha * 0.8 * p)
            cv.rrect(cx - bw / 2, a, bw, b - a, 14, fill=col + (255,))
        shown = _fmt(values[i] * p, unit)
        cv.text(cx, a - 14, shown, "bold", 34 * ts, with_alpha(th.text, min(1.0, p * 1.6)), anchor="mb")
        cv.text(cx, y_base + 18, labels[i], "regular", 28 * ts, with_alpha(th.muted, gp), anchor="ma")


def _hbars(cv: Canvas, props: Dict[str, Any], ctx: SceneCtx, lt: float, dur: float, th: Theme, labels, values, n: int, unit: str, top: float) -> None:
    """Bar chart for tall and square frames: one row per category (name above its bar, value at the bar's end), so any number of categories reads."""
    fr = ctx.frame
    x0, x1 = fr.margin_x, fr.W - fr.margin_x
    y_top, y_bot = top + 8, ctx.bottom - 6
    pitch = (y_bot - y_top) / n
    lab_size = max(24.0, min(40.0, pitch * 0.34))
    val_size = max(28.0, min(44.0, pitch * 0.42))
    bar_h = max(18.0, min(70.0, pitch * 0.42))
    val_w = max(cv.measure(_fmt(v, unit), "bold", val_size) for v in values[:n]) + 22
    bar_w = (x1 - x0) - val_w
    vmax = max(max(values[:n]), 0.0) or 1.0
    vmin = min(min(values[:n]), 0.0)
    rng = (vmax - vmin) or 1.0
    zero_x = x0 + (-vmin) / rng * bar_w
    times = chart_times(n, dur, props.get("cues"))
    highlight = props.get("highlight")
    gp = ease_out_cubic(progress(lt, 0.0, 0.6))
    cv.line([(zero_x, y_top), (zero_x, y_bot)], with_alpha(th.card_outline if th.name != "paper" else (31, 41, 55, 40), gp), 2, round_caps=False)
    block = lab_size * 1.15 + 8 + bar_h
    for i in range(n):
        p = ease_out_cubic(progress(lt, times[i], 0.9))
        cy0 = y_top + pitch * i + (pitch - block) / 2
        cv.text(x0, cy0, labels[i], "semibold", lab_size, with_alpha(th.muted if p < 0.3 else th.text, max(gp * 0.85, p)))
        by = cy0 + lab_size * 1.15 + 8
        end = zero_x + values[i] / rng * bar_w * p
        a, b = sorted((zero_x, end))
        col = th.accent2 if (highlight is not None and int(highlight) == i) else th.accent
        if b - a > 1:
            cv.shadow(a, by, b - a, bar_h, bar_h * 0.3, blur=12, dy=6, alpha=th.shadow_alpha * 0.7 * p)
            cv.rrect(a, by, b - a, bar_h, min(bar_h * 0.3, 16), fill=col + (255,))
        shown = _fmt(values[i] * p, unit)
        vx = b + 14 if values[i] >= 0 else a - 14
        cv.text(vx, by + bar_h / 2, shown, "bold", val_size, with_alpha(th.text, min(1.0, p * 1.6)), anchor="lm" if values[i] >= 0 else "rm")


# ------------------------------------------------------------------ timeline
def timeline_cues(props: Dict[str, Any], dur: float) -> List[float]:
    return reveal_times(len(props.get("events") or []), dur, props.get("cues"), first=0.15, last=0.75)


def draw_timeline(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    events = [e for e in (props.get("events") or []) if isinstance(e, dict)][:7]
    top = heading(cv, th, str(props.get("title", "")), lt, y=ctx.top + 20, ctx=ctx) if props.get("title") else ctx.top + 40
    if not events:
        return
    if not ctx.frame.landscape:
        return _timeline_vertical(cv, props, events, ctx, lt, dur, th, top)
    n = len(events)
    ly = (top + ctx.bottom) / 2 + 20
    x0, x1 = 180, 1740
    times = reveal_times(n, dur, props.get("cues"), first=0.15, last=0.75)
    drawn = ease_in_out_cubic(progress(lt, 0.05, max(0.8, times[-1] + 0.3)))
    cv.line([(x0, ly), (x1, ly)], with_alpha(th.card_outline if th.name != "paper" else (31, 41, 55, 50), 1.0), 8)
    cv.line(partial_polyline([(x0, ly), (x1, ly)], drawn), th.accent + (255,), 8)
    slot = (x1 - x0) / max(1, n - 1) if n > 1 else 0
    box_w, lsz, hyph = _timeline_land_fit(cv, events, min(340.0, (x1 - x0) / n * 1.25), slot, ly - 28 - 70 - (top + 4), ctx.bottom - 8 - (ly + 28 + 70))
    for i, ev in enumerate(events):
        cx = x0 + slot * i if n > 1 else (x0 + x1) / 2
        p = progress(lt, times[i], 0.5)
        if p <= 0:
            continue
        a = ease_out_cubic(p * 1.5)
        s = ease_out_back(p, 2)
        above = i % 2 == 0
        cv.ellipse(cx, ly, 20 * s, 20 * s, fill=th.accent2 + (255,), outline=(255, 255, 255, 255), width=4)
        stem = 70 + (1 - ease_out_cubic(p)) * 20
        y_edge = ly - 28 - stem if above else ly + 28 + stem
        cv.line([(cx, ly - 24) if above else (cx, ly + 24), (cx, y_edge)], with_alpha(th.muted, a * 0.7), 3)
        date = str(ev.get("date", ""))
        label = str(ev.get("label", ""))
        lines = fit.wrap_text(cv, label, lsz, box_w - 28, hyph, "regular")   # R235: the whole label (it was cut to 3 lines, and a long word ran out of its card)
        lp = lsz * 40 / 31
        h = (78 + len(lines) * lp) if date else (34 + len(lines) * lp)
        by = y_edge - h if above else y_edge
        bx = min(max(cx - box_w / 2, ctx.frame.margin_x), 1920 - ctx.frame.margin_x - box_w)   # R541: the side margin of the frame (140), as every other 16:9 scene keeps it (it was 60: the first card's date and label started at 60-80, R528 open item)
        cv.card(bx, by, box_w, h, th, r=20, alpha=a)
        ty = by + 16
        if date:
            cv.text(bx + 20, ty, date, "bold", 34, with_alpha(th.accent, a))
            ty += 48
        for k, line in enumerate(lines):
            cv.text(bx + 20, ty + k * lp, line, "regular", lsz, with_alpha(th.text, a))


def _timeline_land_fit(cv: Canvas, events, box_w0: float, slot: float, room_a: float, room_b: float) -> Tuple[float, float, bool]:
    """(card width, label size, split long words) for the landscape timeline: every label in full. At the largest type (31) the cards grow wider (never wider than two slots, the next card on the same side);
    only then the type goes from 31 to 25, and last a word wider than a card is split with a hyphen. Cards hang away from the line, so their height is only limited by the room above or below."""
    wmax = max(box_w0, min(460.0, slot * 1.9)) if slot else box_w0
    widths: List[float] = []
    for w in (box_w0, box_w0 * 1.15, box_w0 * 1.3, wmax):
        w = min(wmax, w)
        if all(abs(w - u) > 0.05 for u in widths):
            widths.append(w)
    widths.sort()
    for size in (31.0, 29.0, 27.0, 25.0):                       # the largest type first: the cards grow wider before the type goes down
        for bw in widths:
            ok = True
            for i, ev in enumerate(events):
                lines = cv.wrap(str(ev.get("label", "")), "regular", size, bw - 28)
                lp = size * 40 / 31
                h = (78 + len(lines) * lp) if str(ev.get("date", "")) else (34 + len(lines) * lp)
                if fit.widest(cv, lines, size, "regular") > bw - 28 + 0.01 or h > (room_a if i % 2 == 0 else room_b):
                    ok = False
                    break
            if ok:
                return bw, size, False
    return widths[-1], 25.0, True


def _timeline_vertical(cv: Canvas, props: Dict[str, Any], events, ctx: SceneCtx, lt: float, dur: float, th: Theme, top: float) -> None:
    """Tall and square frames: the spine runs down the left, events hang off it in order. Roomy rows get a card each; tight rows (many events in the
    square frame) become two columns, the date left of the spine and the words right of it."""
    fr = ctx.frame
    n = len(events)
    y0, y1 = top + 10, ctx.bottom - 8
    pitch = (y1 - y0) / n
    times = reveal_times(n, dur, props.get("cues"), first=0.15, last=0.75)
    drawn = ease_in_out_cubic(progress(lt, 0.05, max(0.8, times[-1] + 0.3)))
    cards = pitch >= 128
    mx = fr.margin_x
    track = with_alpha(th.card_outline if th.name != "paper" else (31, 41, 55, 50), 1.0)
    dates = [str(e.get("date", "")) for e in events]
    if cards:
        sx = mx + 30
        cx0, cx1 = sx + 62, fr.W - mx
    else:
        dsz = 34.0 if pitch >= 90 else 30.0
        date_w = min(300.0, max((cv.measure(d, "bold", dsz) for d in dates), default=0.0))
        sx = mx + date_w + 36
        cx0, cx1 = sx + 40, fr.W - mx
    cys = [y0 + pitch * (i + 0.5) for i in range(n)]
    if n > 1:
        pts = [(sx, cys[0]), (sx, cys[-1])]
        cv.line(pts, track, 8)
        cv.line(partial_polyline(pts, drawn), th.accent + (255,), 8)
    for i, ev in enumerate(events):
        p = progress(lt, times[i], 0.5)
        if p <= 0:
            continue
        a = ease_out_cubic(p * 1.5)
        s = ease_out_back(p, 2)
        cy = cys[i]
        cv.ellipse(sx, cy, 20 * s, 20 * s, fill=th.accent2 + (255,), outline=(255, 255, 255, 255), width=4)
        date, label = dates[i], str(ev.get("label", ""))
        dx = (1 - ease_out_cubic(p)) * 26
        if cards:
            lsz = 42.0 if pitch >= 200 else 36.0
            dsz = lsz + 4
            date_h = 50 if date else 0
            room = pitch - 18 - 34 - date_h
            lsz, lines = fit.fit_block(cv, label, "regular", lsz, 26.0, cx1 - cx0 - 44, room, 1.18)   # R235: the whole label, the type down to 26 before it is hyphenated; never cut to the lines that fit
            h = 34 + date_h + len(lines) * lsz * 1.18
            by = cy - h / 2
            cv.line([(sx + 22, cy), (cx0, cy)], with_alpha(th.muted, a * 0.7), 3)
            cv.card(cx0 + dx, by, cx1 - cx0, h, th, r=22, alpha=a)
            ty = by + 18
            if date:
                cv.text(cx0 + dx + 24, ty, date, "bold", dsz, with_alpha(th.accent, a))
                ty += date_h
            for k, line in enumerate(lines):
                cv.text(cx0 + dx + 24, ty + k * lsz * 1.18, line, "regular", lsz, with_alpha(th.text, a))
        else:
            lsz = 32.0 if pitch >= 90 else 28.0
            cv.text(sx - 36 - dx, cy, date, "bold", dsz, with_alpha(th.accent, a), anchor="rm")
            lsz, lines = fit.fit_block(cv, label, "regular", lsz, 24.0, cx1 - cx0, max(pitch - 8, lsz * 1.16 * 2), 1.16)   # R235: whole label
            lh = lsz * 1.16
            for k, line in enumerate(lines):
                cv.text(cx0 + dx, cy - (len(lines) - 1) * lh / 2 + k * lh, line, "regular", lsz, with_alpha(th.text, a), anchor="lm")


# ------------------------------------------------------------------ image (Ken Burns)
def image_cues(props: Dict[str, Any], dur: float) -> List[float]:
    return [0.0]


def _unavailable(ctx: SceneCtx, key: str, english: str) -> str:
    """R447: the line of a placeholder card in the video's language (ctx.scene_lang is "" with the knob off: the English line as always)."""
    return scene_i18n.text(key, ctx.scene_lang) if getattr(ctx, "scene_lang", "") else english


def _placeholder(cv: Canvas, th: Theme, ctx: SceneCtx, text: str) -> None:
    """The card shown when a picture or clip is missing or unreadable. With the media invariant (R424) there is no such card: the timeline step checked every asset, and a file that still cannot be read
    leaves the scene's own background (never the picture's alt text on a card)."""
    if getattr(ctx, "media_invariant", False):
        return
    fr = ctx.frame
    if fr.landscape:
        cv.card(260, 180, 1400, 560, th, r=36)
        cv.text(fr.cx, 460, text, "semibold", 54, with_alpha(th.muted, 1), anchor="mm")
        return
    x0, y0, x1, y1 = ctx.box
    h = min(560.0, (y1 - y0) * 0.5)
    y = (y0 + y1) / 2 - h / 2
    cv.card(x0, y, x1 - x0, h, th, r=36)
    size, lines = cv.fit_text(text, "semibold", x1 - x0 - 80, h - 60, 54 * fr.type_scale, 30)
    for i, line in enumerate(lines):
        cv.text(fr.cx, y + h / 2 + (i - (len(lines) - 1) / 2) * size * 1.25, line, "semibold", size, with_alpha(th.muted, 1), anchor="mm")


_FOCUS: Dict[Tuple[int, Tuple[int, int]], Tuple[float, float]] = {}


def focus_point(src: Image.Image) -> Tuple[float, float]:
    """Where a tall or square crop of a landscape picture should be centred: (x, y) as fractions of the picture. A cheap saliency guess (edge and colour
    contrast on a small copy, weighted toward the centre and the upper third where faces and horizons are), cached per picture. Only used for non-landscape frames."""
    key = (id(src), src.size)
    hit = _FOCUS.get(key)
    if hit is not None:
        return hit
    import numpy as np
    from PIL import ImageFilter

    small = src.copy()
    small.thumbnail((96, 96))
    a = np.asarray(small.convert("RGB"), np.float32)
    g = a.mean(axis=2)
    gx = np.abs(np.diff(g, axis=1, prepend=g[:, :1]))
    gy = np.abs(np.diff(g, axis=0, prepend=g[:1, :]))
    colour = np.abs(a - a.reshape(-1, 3).mean(axis=0)).sum(axis=2) * 0.25
    sal = Image.fromarray(np.clip(gx + gy + colour, 0, 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(3))
    m = np.asarray(sal, np.float32)
    h, w = m.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    prior = np.exp(-((xx / w - 0.5) / 0.38) ** 2 / 2) * np.exp(-((yy / h - 0.42) / 0.45) ** 2 / 2)
    m = m * prior
    thr = np.percentile(m, 80)
    wgt = np.where(m >= thr, m, 0.0)
    tot = float(wgt.sum())
    fx, fy = (float((wgt * xx).sum() / tot / w), float((wgt * yy).sum() / tot / h)) if tot > 0 else (0.5, 0.45)
    out = (min(0.8, max(0.2, fx)), min(0.65, max(0.3, fy)))
    if len(_FOCUS) > 64:
        _FOCUS.clear()
    _FOCUS[key] = out
    return out


USER_WHOLE_TOL = 0.03   # R459 (owner rule "never crop"): a person's own photo fills the frame only when its shape is the frame's within this share; any other photo is shown whole
USER_ZOOM = 1.03        # ... and a photo that fills the frame is pushed in by at most this much (a stock picture keeps its 1.14 / 1.12 camera move)


def _user_photo_fits(src: Image.Image, frame, tw: int, tht: int) -> bool:
    """R459: may a person's own photo FILL the frame? Only when its shape is the frame's (the crop loses at most USER_WHOLE_TOL along one side). Every other photo of theirs is shown whole,
    at its own shape, over a blurred copy of itself (`_contained_image`): never cropped, in any frame shape. It was "a crop that loses up to 28 %" in the tall shapes and "anything wider than
    1.3" in landscape, so a 4:3 photo lost a quarter of its height (and the heads at its top edge) in a 16:9 video."""
    sa, fa = src.width / src.height, tw / tht
    return min(sa / fa, fa / sa) >= 1.0 - USER_WHOLE_TOL


def user_photo_view(sw: int, sh: int, tw: int, tht: int, z: float = 1.0) -> Dict[str, Any]:
    """Pure geometry of a person's own photo of sw x sh pixels in a frame of tw x tht (R459; the tests read it): {"mode": "fill" | "whole", "lost": the largest share of the photo's width
    or height that is not on screen at zoom `z`, "rect": where the photo is drawn (x, y, w, h in frame pixels; the whole frame for "fill")}. "whole" never loses anything: the picture is
    scaled to at most the frame (see `_contained_image`), so `lost` is 0 at every zoom. "fill" loses at most the shape tolerance plus the slight push-in (under 6 % of one side)."""
    sa, fa = sw / sh, tw / tht
    if min(sa / fa, fa / sa) >= 1.0 - USER_WHOLE_TOL:
        zz = min(max(z, 1.0), USER_ZOOM)
        base = max(tw / sw, tht / sh) * zz
        return {"mode": "fill", "lost": round(max(1.0 - tw / base / sw, 1.0 - tht / base / sh), 4), "rect": (0, 0, tw, tht)}
    s = _contained_scale(sw, sh, tw, tht, z)
    w, h = max(1, round(sw * s)), max(1, round(sh * s))
    return {"mode": "whole", "lost": 0.0, "rect": ((tw - w) // 2, (tht - h) // 2, w, h)}


def _contained_scale(sw: int, sh: int, tw: int, tht: int, z: float) -> float:
    """The scale of a picture shown whole: 90 % of the frame's width or 94 % of its height at rest, growing with the gentle zoom `z`, and NEVER past the frame itself (R459: the zoom of an
    `image` scene reaches 1.14, which used to push the edges of a "whole" photo a few percent out of the frame)."""
    return min(min(tw * 0.9 / sw, tht * 0.94 / sh) * z, tw / sw, tht / sh)


HALF_FILL_SS = 4   # 4K canvases (supersampled 4x, see docs/FOUR_K.md)


def _fill(src: Image.Image, tw: int, tht: int, box, ss: int = 2) -> Image.Image:
    """The part `box` of a photograph or clip frame as a tw x tht image (the whole canvas). On a 4K canvas (`ss` 4: supersampled 4x, reduced 2x at the end) the picture is
    resampled once to the output size and doubled: the final reduce gives back exactly that resample, at about a third of the cost of resampling to the whole canvas.
    Every other canvas (ss 1 or 2: drafts, 720p, 1080p): one resample, exactly as always."""
    if ss >= HALF_FILL_SS and tw % 2 == 0 and tht % 2 == 0:
        return src.resize((tw // 2, tht // 2), Image.BILINEAR, box=box).resize((tw, tht), Image.NEAREST)
    return src.resize((tw, tht), Image.BILINEAR, box=box)


def draw_image(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    src: Optional[Image.Image] = ctx.resolve_image(str(props.get("asset", ""))) if props.get("asset") else None
    tw, tht = cv.W * cv.ss, cv.H * cv.ss
    fr = ctx.frame
    if src is None:  # asset missing: elegant placeholder instead of a crash
        _placeholder(cv, th, ctx, str(props.get("alt") or props.get("title") or _unavailable(ctx, "image_unavailable", "Image unavailable")))
        return
    motion = str(props.get("ken_burns", "in"))
    p = ease_in_out_cubic(progress(lt, 0.0, max(dur, 0.5)))
    own = bool(props.get("photo"))   # the person's own photo (R459): whole at its own shape unless it has the frame's shape; never a saliency crop, never more than a slight push-in
    zmax = USER_ZOOM if own else 1.14
    z = lerp(1.0, zmax, p) if motion != "out" else lerp(zmax, 1.0, p)
    sw, sh = src.size
    if own and not _user_photo_fits(src, fr, tw, tht):  # a photo of the user's that a crop would cut: show all of it, never crop a face off
        _draw_contained(cv, src, tw, tht, z)
        cv.im.paste(Image.new("RGB", _scrim(tw, tht, fr).size, (0, 0, 0)), (0, tht - _scrim(tw, tht, fr).height), _scrim(tw, tht, fr))
        _draw_word(cv, props, lt, dur, ctx)
        return
    base = max(tw / sw, tht / sh)
    vw, vh = tw / (base * z), tht / (base * z)
    centred = fr.landscape or own   # (R459: the person's own photo is never re-framed on a "focus point")
    cx, cy = (sw / 2, sh / 2) if centred else (focus_point(src)[0] * sw, focus_point(src)[1] * sh)
    pan = (sw - vw) / 2 * 0.8
    if motion == "left":
        cx += lerp(pan, -pan, p)
    elif motion == "right":
        cx += lerp(-pan, pan, p)
    cx = min(max(cx, vw / 2), sw - vw / 2)
    cy = min(max(cy, vh / 2), sh - vh / 2)
    img = _fill(src, tw, tht, _box(cx, cy, vw, vh, sw, sh), cv.ss)
    cv.im.paste(img)
    view = None
    if getattr(ctx, "text_contrast", False) and props.get("word"):   # R432: the picture at the middle of its camera move, small: where the big word is calmest is decided on it (the same whole scene long)
        from .. import text_contrast as tcn
        mz = lerp(1.0, zmax, 0.5)
        mvw, mvh = tw / (base * mz), tht / (base * mz)
        mcx, mcy = min(max((sw / 2 if centred else focus_point(src)[0] * sw), mvw / 2), sw - mvw / 2), min(max((sh / 2 if centred else focus_point(src)[1] * sh), mvh / 2), sh - mvh / 2)
        view = tcn.mid_view(src, _box(mcx, mcy, mvw, mvh, sw, sh))
    # bottom scrim so captions stay legible over any photo
    scrim = _scrim(tw, tht, fr)
    cv.im.paste(Image.new("RGB", scrim.size, (0, 0, 0)), (0, tht - scrim.height), scrim)
    credit = str(props.get("credit", "")).strip()
    if credit:
        a = ease_out_cubic(progress(lt, 0.4, 0.6))
        _credit_line(cv, cv.W - 40, _credit_y(fr), credit, 22 if fr.landscape else 26, with_alpha((255, 255, 255), 0.7 * a), "ra", min(720.0, cv.W - 80.0), ctx)
    _draw_word(cv, props, lt, dur, ctx, view=view)


CREDIT_MIN_PX = 28.0   # R440: design px at 1080p (the credit of a picture was 22: tiny on a phone)
CREDIT_PEAK = 0.9


def _credit_y(fr) -> float:
    return fr.credit_y


def _credit_line(cv: Canvas, x: float, y: float, text: str, size: float, fill, anchor: str, max_w: float, ctx: Optional[SceneCtx] = None, peak: float = 0.7) -> None:
    """A credit line (clip, photo): shrunk, then cut with an ellipsis, to fit `max_w` (engine/text_fit.py): never wider than its box, never past the frame.
    R432: with `ctx.text_contrast` the picture under it is first made to carry it (engine/text_contrast.py: a soft scrim, a frosted blur where the picture is busy); `peak` is the alpha of its ink at rest."""
    from .. import text_fit
    if ctx is not None and getattr(ctx, "text_contrast", False):   # R440 (D12): the credit is no smaller than CREDIT_MIN_PX and its ink at least 90 percent (the scrim below is planned for it)
        size = max(size, CREDIT_MIN_PX)
        if len(fill) == 4 and peak < CREDIT_PEAK:
            fill = (fill[0], fill[1], fill[2], int(min(255, round(fill[3] * CREDIT_PEAK / peak))))
            peak = CREDIT_PEAK
    s, shown, _ = text_fit.fit_line(lambda t, z: cv.measure(t, "regular", z), text, max_w=max_w, size=size, min_size=16.0, where="credit")
    if ctx is not None and getattr(ctx, "text_contrast", False) and shown.strip():
        from .. import text_contrast as tcn
        strength = min(1.0, (int(fill[3]) / 255.0) / peak) if len(fill) == 4 else 1.0
        if strength > 0.01:
            l, t, r, b = cv.font("regular", s).getbbox(shown, anchor=anchor)
            tcn.treat_canvas(cv, [(x + l / cv.ss, y + t / cv.ss, x + r / cv.ss, y + b / cv.ss)], s, False, strength, ink_alpha=peak)
    cv.text(x, y, shown, "regular", s, fill, anchor=anchor)


def _draw_word(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, ctx: Optional[SceneCtx] = None, over: Optional[Tuple[float, float, float]] = None, view: Optional[Image.Image] = None) -> None:
    """One big word over a picture (a silent beat's punchline): fades in, holds, fades out, with a soft shadow so it reads on any photograph."""
    word = str(props.get("word") or "").strip()
    if not word:
        return
    a_in, rise = hm.enter(lt - 0.4)   # the word comes in with the fixed headline motion, a little after the picture (never on the narration)
    a = min(a_in, 1.0 - ease_out_cubic(progress(lt, max(0.8, dur - 0.55), 0.45)))
    if a <= 0.01:
        return
    fr = ctx.frame if ctx is not None else None
    if over is not None:   # a picture smaller than the frame (the 4K clip window): the word sits inside it, (centre x, centre y, widest)
        cx, base_y, mw, start = over[0], over[1], over[2], 190
    elif fr is None or fr.landscape:
        cx, base_y, mw, start = 960, 500, 1500, 210
    else:
        cx, base_y, mw, start = fr.cx, ctx.top + (ctx.bottom - ctx.top) * 0.55, fr.W - 2 * fr.margin_x, 210 * fr.type_scale
    # R408 (the owner's 'Amad a vuestros enemigos' cut off on both edges): the phrase is drawn as the LINES the fit made. Before, the size came from a wrapped block but the whole phrase
    # was drawn on ONE line at that size. The box leaves room for the drop shadow (4, 7) and the rise of the entrance (engine/text_fit.py reserves both for every frame).
    from .. import text_fit
    fw = fr.W if fr is not None else cv.W
    res = text_fit.fit_block(lambda t, z: cv.measure(t, "bold", z), word, max_w=min(mw, fw - 2 * 24.0), max_h=300.0, start=start, min_size=70.0 if len(word.split()) < 3 else 56.0, line_height=1.12,
                             excursion=text_fit.Excursion(pad_x=6.0, pad_y=4.0, slide_y=hm.max_excursion(start)[2] / 2.0), lang=getattr(ctx, "language", None) if ctx is not None else None, where="word")
    size = res.size
    d = hm.dy(rise, size)
    low = props.get("word_at") == "low" and ctx is not None and fr is not None and over is None   # R451 (N3): a picture of people: the number sits in the lower band, never across the faces (set by the timeline; absent: as before)
    if low:
        from .. import text_contrast as tcn
        cx, base_y = tcn.low_place(fr, tuple(float(v) for v in ctx.box), cx, res.width, res.height, tcn.avoid_rects(cv, fr, ctx.captions, props), base_y + res.height * 0.25)
    top = base_y - res.height / 2.0
    if ctx is not None and getattr(ctx, "text_contrast", False):   # R432 (engine/text_contrast.py): the word is readable over ANY picture: first the calmest place (a still picture only), then a soft scrim and a frosted blur under it
        from .. import text_contrast as tcn
        if view is not None and fr is not None and over is None and not low:
            own = bool(props.get("photo") or props.get("user") or props.get("user_clip"))
            base_y = tcn.choose_y(view, fr, tuple(float(v) for v in ctx.box), cx, base_y, res.width, res.height, tcn.avoid_rects(cv, fr, ctx.captions, props), own)
            top = base_y - res.height / 2.0
        rects = tcn.line_rects(cv, res.lines, "bold", size, cx, [top + (k + 0.5) * res.line_h for k in range(len(res.lines))])
        if low and fr is not None:   # R492 (6): a number in the lower band gets a band across the whole picture, not a patch around its glyphs (the soft dark blob behind "km" against a bright sky read as a fault)
            rects = [(-size, r[1], fr.W + size, r[3]) for r in rects]
        tcn.treat_canvas(cv, rects, size, True, a)
    for k, line in enumerate(res.lines):
        y = top + (k + 0.5) * res.line_h
        cv.text(cx + 4, y + 7, line, "bold", size, (0, 0, 0, int(140 * a)), anchor="mm", dy=d)
        cv.text(cx, y, line, "bold", size, (255, 255, 255, int(255 * a)), anchor="mm", dy=d)


# ------------------------------------------------------------------ gallery (several photographs during one beat)
GALLERY_FADE_S = 0.6


def gallery_cues(props: Dict[str, Any], dur: float) -> List[float]:
    return []


def _box(cx: float, cy: float, vw: float, vh: float, sw: int, sh: int) -> Tuple[float, float, float, float]:
    """The crop box centred on (cx, cy), kept inside the source: when the photo has exactly the frame's shape the box equals the image and float rounding
    used to put its edge at -1e-13, which PIL rejects ("box offset can't be negative") and which failed the whole render."""
    return (max(0.0, cx - vw / 2), max(0.0, cy - vh / 2), min(float(sw), cx + vw / 2), min(float(sh), cy + vh / 2))


def _cover(src: Image.Image, tw: int, tht: int, z: float, motion: str, p: float, focus: Optional[Tuple[float, float]] = None, ss: int = 2) -> Image.Image:
    sw, sh = src.size
    base = max(tw / sw, tht / sh)
    vw, vh = tw / (base * z), tht / (base * z)
    cx, cy = (sw / 2, sh / 2) if focus is None else (focus[0] * sw, focus[1] * sh)
    pan = (sw - vw) / 2 * 0.8
    if motion == "left":
        cx += lerp(pan, -pan, p)
    elif motion == "right":
        cx += lerp(-pan, pan, p)
    cx = min(max(cx, vw / 2), sw - vw / 2)
    cy = min(max(cy, vh / 2), sh - vh / 2)
    return _fill(src, tw, tht, _box(cx, cy, vw, vh, sw, sh), ss)


def draw_gallery(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    assets = [str(a) for a in props.get("assets") or []]
    srcs = [ctx.resolve_image(a) for a in assets]
    tw, tht = cv.W * cv.ss, cv.H * cv.ss
    fr = ctx.frame
    if not assets or all(s is None for s in srcs):
        _placeholder(cv, th, ctx, str(props.get("alt") or _unavailable(ctx, "images_unavailable", "Images unavailable")))
        return
    n = len(assets)
    total = max(dur, 0.5)
    # each photograph starts at its cut: when the narration names it (props.cuts, see engine/sync.py), else the beat is shared evenly
    cuts = [float(c) for c in props.get("cuts") or []]
    if len(cuts) != n or cuts[0] != 0.0 or any(b <= a for a, b in zip(cuts, cuts[1:])) or cuts[-1] >= total:
        cuts = [total * k / n for k in range(n)]
    bounds = cuts + [total]
    t = max(0.0, min(lt, dur - 1e-3))
    i = max(k for k in range(n) if cuts[k] <= t)
    motions = ("in", "left", "in", "right")

    def frame(k: int) -> Optional[Image.Image]:
        if srcs[k] is None:
            return None
        local = (t - bounds[k]) / max(0.2, bounds[k + 1] - bounds[k])
        p = ease_in_out_cubic(min(1.0, max(0.0, local)))
        if props.get("user"):   # R459: the person's own photos: whole at their own shape; one that has the frame's shape fills it, centred, with a slight push-in only
            if not _user_photo_fits(srcs[k], fr, tw, tht):
                return _contained_image(srcs[k], tw, tht, lerp(1.0, 1.06, p))
            return _cover(srcs[k], tw, tht, lerp(1.0, USER_ZOOM, p), motions[k % 4], p, None, cv.ss)
        return _cover(srcs[k], tw, tht, lerp(1.0, 1.12, p), motions[k % 4], p, None if fr.landscape else focus_point(srcs[k]), cv.ss)

    cur = frame(i) or next((f for f in (frame(k) for k in range(n)) if f is not None), None)
    if cur is None:
        return
    # the next photograph fades in so that it is fully there at its cut
    into_next = t - bounds[i + 1] + GALLERY_FADE_S
    if i < n - 1 and into_next > 0:
        nxt = frame(i + 1)
        if nxt is not None:
            cur = Image.blend(cur, nxt, min(1.0, into_next / GALLERY_FADE_S))
    cv.im.paste(cur)
    scrim = _scrim(tw, tht, fr)
    cv.im.paste(Image.new("RGB", scrim.size, (0, 0, 0)), (0, tht - scrim.height), scrim)
    credits = [str(c) for c in props.get("credits") or []]
    cur_k = i + 1 if (i < n - 1 and into_next > GALLERY_FADE_S * 0.5) else i                 # the credit switches with the picture
    shown = credits[cur_k] if credits and cur_k < len(credits) else ""
    if shown.strip():
        a = ease_out_cubic(progress(t - bounds[cur_k], 0.15, 0.5))
        _credit_line(cv, cv.W - 40, _credit_y(fr), shown, 22 if fr.landscape else 26, with_alpha((255, 255, 255), 0.7 * a), "ra", min(720.0, cv.W - 80.0), ctx)
    labels = props.get("labels")   # R492 (3): a gallery that lost shots names each shot it still has (written by the timeline only then; absent: nothing is drawn)
    if isinstance(labels, list) and cur_k < len(labels) and isinstance(labels[cur_k], dict):
        from .. import overlays
        overlays.draw_shot_label(cv, labels[cur_k], t - bounds[cur_k], bounds[cur_k + 1] - bounds[cur_k], th, ctx, props)
    _draw_word(cv, props, lt, dur, ctx)


# ------------------------------------------------------------------ clip (stock video behind the narration)
def clip_cues(props: Dict[str, Any], dur: float) -> List[float]:
    return [0.0]


# 4K and footage below ~1080p wide (our own 720p library, small stock files): drawn in a window at FRAMED_SCALE output pixels per source pixel instead of a 3x full-frame enlargement.
FRAMED_SCALE = 1.5          # output pixels per source pixel in the window (1.0 = pixel for pixel; 1.5 verified clean on the forest clips)
FRAMED_MIN_FULL_W = 1900    # footage at least this wide (1080p) keeps the full-bleed look: it is enlarged 2x at most, the same as 720p footage in a 1080p video


FRAMED_MIN_FULL_W_TALL = 1000   # vertical, square and 4:5 4K frames are 2160 wide: a 1080-wide working copy fills them at 2x, a 720-wide one would need 3x and gets the window


def clip_is_framed(fr, size: Tuple[int, int]) -> bool:
    """True for a 4K frame and footage too small to fill it at 2x: narrower than FRAMED_MIN_FULL_W in landscape, than FRAMED_MIN_FULL_W_TALL in 9:16, 1:1 and 4:5.
    Every 720p and 1080p frame keeps the full-frame look unchanged."""
    if fr is None or getattr(fr, "resolution", "") != "2160p":
        return False
    return size[0] < (FRAMED_MIN_FULL_W if fr.landscape else FRAMED_MIN_FULL_W_TALL)


_ROUND_MASK: Dict[Tuple[int, int, int], Image.Image] = {}


def _round_mask(w: int, h: int, r: int) -> Image.Image:
    key = (w, h, r)
    if key not in _ROUND_MASK:
        from PIL import ImageDraw

        if len(_ROUND_MASK) > 6:
            _ROUND_MASK.clear()
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
        _ROUND_MASK[key] = m
    return _ROUND_MASK[key]


def _draw_clip_framed(cv: Canvas, props: Dict[str, Any], src: Image.Image, lt: float, dur: float, p: float, th: Theme, ctx: SceneCtx) -> None:
    """The clip in a rounded window at its own resolution over a soft glow of itself, with a small caption line and the credit under it. Everything but the footage is
    drawn at the canvas density, so text and edges are native 4K; the footage is enlarged at most FRAMED_SCALE x."""
    tw, tht = cv.W * cv.ss, cv.H * cv.ss
    ss = cv.ss
    px = max(1.0, ss / 2.0)                       # output pixels per design unit (2 on a 4K canvas)
    sw, sh = src.size
    glow = Image.eval(src.resize((48, 27), Image.BOX).resize((max(2, tw // 2), max(2, tht // 2)), Image.BICUBIC), lambda v: int(v * 0.42))
    cv.im.paste(glow.resize((tw, tht), Image.NEAREST) if ss >= HALF_FILL_SS else glow.resize((tw, tht), Image.BILINEAR))
    wd = min(sw * FRAMED_SCALE / px, cv.W * 0.74)    # window size in design units
    hd = wd * sh / sw
    caption = str(props.get("alt") or "").strip()
    credit = str(props.get("credit") or "").strip()
    fr = ctx.frame
    if fr is not None and not fr.landscape:   # 9:16, 1:1, 4:5: the same window inside this shape's content box, the caption line and the credit stacked under it
        _draw_clip_framed_tall(cv, props, src, lt, dur, p, ctx, wd, hd, caption, credit)
        return
    block = hd + (74 if (caption or credit) else 0)
    top_limit, bottom_limit = 70.0, (800.0 if ctx.captions else 1000.0)
    x = (cv.W - wd) / 2
    y = top_limit + max(0.0, (bottom_limit - top_limit - block) / 2)
    a = ease_out_cubic(progress(lt, 0.0, 0.45))
    y += (1 - a) * 14
    wc, hc = max(2, round(wd * ss)), max(2, round(hd * ss))
    z = lerp(1.0, 1.04, p)
    vw, vh = sw / z, sh / z
    box = ((sw - vw) / 2, (sh - vh) / 2, (sw + vw) / 2, (sh + vh) / 2)
    win = _fill(src, wc, hc, box, ss)
    radius = 26
    cv.shadow(x, y, wd, hd, radius, blur=34, dy=18, alpha=0.5 * a)
    cv.im.paste(win, (round(x * ss), round(y * ss)), _round_mask(wc, hc, round(radius * ss)))
    cv.rrect(x, y, wd, hd, radius, outline=with_alpha((255, 255, 255), 0.16), width=1.5)
    ty = y + hd + 38
    if caption:
        cv.text(x + 6, ty, caption[:90], "regular", 30, with_alpha((255, 255, 255), 0.9 * a), anchor="lm")
    if credit:
        _credit_line(cv, x + wd - 6, ty, credit, 22, with_alpha((255, 255, 255), 0.6 * a), "rm", max(80.0, wd * 0.45))
    _draw_word(cv, props, lt, dur, ctx, over=(x + wd / 2, y + hd * 0.52, wd * 0.84))


def _draw_clip_framed_tall(cv: Canvas, props: Dict[str, Any], src: Image.Image, lt: float, dur: float, p: float, ctx: SceneCtx, wd: float, hd: float, caption: str, credit: str) -> None:
    """The window of _draw_clip_framed for a vertical, square or 4:5 4K frame (the glow is already drawn). The footage has the video's own shape (it was normalised to it),
    so the window is a smaller copy of the frame; it is centred in the content box and made a little smaller when the box is short (4:5), never larger than FRAMED_SCALE."""
    from .style_kit import fit_lines

    ss = cv.ss
    sw, sh = src.size
    x0, y0, x1, y1 = ctx.frame.box(ctx.captions)
    lines: List[str] = []
    size = 30.0
    if caption:
        size, lines = fit_lines(cv, caption[:90], "regular", min(wd, x1 - x0) - 12, 2, 32, 26)
    under = (26 + len(lines) * size * 1.22 if lines else 0) + (36 if credit else 0)
    k = min(1.0, (x1 - x0) / wd, max(0.3, (y1 - y0 - under) / hd))
    wd, hd = wd * k, hd * k
    x = (cv.W - wd) / 2
    y = y0 + max(0.0, (y1 - y0 - hd - under) / 2)
    a = ease_out_cubic(progress(lt, 0.0, 0.45))
    y += (1 - a) * 14
    wc, hc = max(2, round(wd * ss)), max(2, round(hd * ss))
    z = lerp(1.0, 1.04, p)
    vw, vh = sw / z, sh / z
    win = _fill(src, wc, hc, ((sw - vw) / 2, (sh - vh) / 2, (sw + vw) / 2, (sh + vh) / 2), ss)
    radius = 26
    cv.shadow(x, y, wd, hd, radius, blur=34, dy=18, alpha=0.5 * a)
    cv.im.paste(win, (round(x * ss), round(y * ss)), _round_mask(wc, hc, round(radius * ss)))
    cv.rrect(x, y, wd, hd, radius, outline=with_alpha((255, 255, 255), 0.16), width=1.5)
    ty = y + hd + 26 + size * 0.6
    for line in lines:
        cv.text(cv.W / 2, ty, line, "regular", size, with_alpha((255, 255, 255), 0.9 * a), anchor="mm")
        ty += size * 1.22
    if credit:
        _credit_line(cv, cv.W / 2, ty + (4 if lines else 0), credit, 22, with_alpha((255, 255, 255), 0.6 * a), "mm", min(wd, cv.W - 80.0))
    _draw_word(cv, props, lt, dur, ctx, over=(x + wd / 2, y + hd * 0.52, wd * 0.84))


def draw_clip(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    frames = ctx.resolve_clip(str(props.get("asset", ""))) if props.get("asset") else None
    tw, tht = cv.W * cv.ss, cv.H * cv.ss
    fr = ctx.frame
    if frames is None:  # the file is missing or undecodable: the same elegant placeholder as a missing photo
        _placeholder(cv, th, ctx, str(props.get("alt") or props.get("title") or _unavailable(ctx, "video_unavailable", "Video unavailable")))
        return
    t = max(0.0, min(lt, dur))  # an outgoing scene holds its final frame during the crossfade; footage shorter than the scene holds its last frame (never loops)
    if props.get("user_clip"):   # the person's own clip may be a still frame, start later, play backwards or repeat (props freeze / start / reverse / loop: engine/own_media.py); without them this is frame t
        from ..own_media import clip_frame_index
        src = frames.frame(clip_frame_index(props, t, len(frames), frames.fps))
    else:
        src = frames.frame(int(t * frames.fps))
    p = ease_in_out_cubic(progress(t, 0.0, max(dur, 0.5)))
    if props.get("user_clip") and props.get("fit") == "card":   # the person's own small clip: at its own size in a card, never enlarged (common/vidup.placement_rule)
        _draw_clip_framed(cv, props, src, lt, dur, p, th, ctx)
        return
    if props.get("user_clip") and props.get("fit") == "fit":    # shaped unlike the frame: shown whole over a blurred copy of itself
        _draw_contained(cv, src, tw, tht, lerp(1.0, 1.03, p))
        _draw_word(cv, props, lt, dur, ctx)
        return
    if clip_is_framed(fr, src.size) and not props.get("user_clip"):   # 4K video, footage too small to fill the frame without a visible enlargement: a native-size window (docs/FOUR_K.md)
        _draw_clip_framed(cv, props, src, lt, dur, p, th, ctx)
        return
    z = lerp(1.0, 1.06, p)  # a slow push-in hides the modest source resolution and keeps the frame alive
    sw, sh = src.size
    base = max(tw / sw, tht / sh)
    vw, vh = tw / (base * z), tht / (base * z)
    if fr.landscape:
        box = ((sw - vw) / 2, (sh - vh) / 2, (sw + vw) / 2, (sh + vh) / 2)
    else:   # stock footage is mostly landscape: crop its middle (a little above centre), or all of it when it is already tall
        cx, cy = min(max(sw / 2, vw / 2), sw - vw / 2), min(max(sh * 0.46, vh / 2), sh - vh / 2)
        box = _box(cx, cy, vw, vh, sw, sh)
    cv.im.paste(_fill(src, tw, tht, box, cv.ss))
    scrim = _scrim(tw, tht, fr)
    cv.im.paste(Image.new("RGB", scrim.size, (0, 0, 0)), (0, tht - scrim.height), scrim)
    credit = str(props.get("credit", "")).strip()
    if credit:
        a = ease_out_cubic(progress(lt, 0.4, 0.6))
        _credit_line(cv, cv.W - 40, _credit_y(fr), credit, 22 if fr.landscape else 26, with_alpha((255, 255, 255), 0.7 * a), "ra", min(720.0, cv.W - 80.0), ctx)
    _draw_word(cv, props, lt, dur, ctx)


_BACKDROP: Dict[Tuple[int, int, int], Image.Image] = {}


def _contained_image(src: Image.Image, tw: int, tht: int, z: float) -> Image.Image:
    """The photo whole, centred and gently zooming, over a blurred, darkened copy of itself that fills the frame (an image of the full frame size)."""
    from PIL import ImageFilter

    key = (id(src), tw, tht)
    if key not in _BACKDROP:
        if len(_BACKDROP) > 8:
            _BACKDROP.clear()
        small = src.copy()
        small.thumbnail((480, 480))
        bg = small.resize((tw, tht), Image.BILINEAR, box=_cover_box(small.size, tw, tht)).filter(ImageFilter.GaussianBlur(28 * tw / 1920))
        _BACKDROP[key] = Image.eval(bg, lambda v: int(v * 0.45))
    frame = _BACKDROP[key].copy()
    s = _contained_scale(src.width, src.height, tw, tht, z)
    fg = src.resize((max(1, round(src.width * s)), max(1, round(src.height * s))), Image.BILINEAR)
    frame.paste(fg, ((tw - fg.width) // 2, (tht - fg.height) // 2))
    return frame


def _draw_contained(cv: Canvas, src: Image.Image, tw: int, tht: int, z: float) -> None:
    cv.im.paste(_contained_image(src, tw, tht, z))



def _cover_box(size: Tuple[int, int], tw: int, tht: int) -> Tuple[float, float, float, float]:
    sw, sh = size
    scale = max(tw / sw, tht / sh)
    vw, vh = tw / scale, tht / scale
    return ((sw - vw) / 2, (sh - vh) / 2, (sw + vw) / 2, (sh + vh) / 2)


_SCRIM: Dict[Tuple[int, int], Image.Image] = {}


def _scrim(w: int, h: int, frame=None) -> Image.Image:
    key = (w, h)
    if key not in _SCRIM:
        import numpy as np

        sh = int(h * (0.42 if frame is None or frame.landscape else 0.34))
        ramp = (np.linspace(0, 1, sh, dtype=np.float32) ** 1.6 * 215).astype("uint8")
        _SCRIM[key] = Image.fromarray(np.repeat(ramp[:, None], w, axis=1), "L")
    return _SCRIM[key]
