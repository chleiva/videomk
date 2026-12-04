"""The `diagram` scene, styled. Four looks (`style`): cards (default), pills, ladder, stack; the colour comes from `accent`.

One layout engine (the same layering as before: `viz_scenes.layout_diagram`, so `sync.diagram_order` still names the reveal order) and four node looks.
Connectors are smooth curves that DRAW ON toward each new node, land with an arrowhead that bounces in, and then carry a slow travelling pulse; the node being
narrated (reveal time = `props["cues"]`) is lit while earlier ones settle back. Before the voice reaches a node its slot is already there as a faint ghost,
so the frame is never empty and the structure reads at a glance. More than 4 layers wraps into a two-row snake (the second row runs right to left).
"""
import math
from typing import Any, Dict, List, Optional, Tuple

from ..canvas import Canvas, with_alpha
from ..easing import ease_in_out_cubic, ease_out_back, ease_out_cubic, progress, reveal_times
from ..theme import Theme
from .base import SceneCtx
from .style_kit import (
    LEFT, RIGHT, Pal, area, backdrop, lr, clamp_first, draw_lines, emphasis_of, fit_lines, flow_style, focus, glow_blob, icon, icon_for, mix, pal_for, paste_sprite, pop,
    soft_shadow, sprite, title_block,
)
from .viz_scenes import MAX_NODES, layout_diagram
from . import diagram_fit as fit

Rect = Tuple[float, float, float, float]
W_AREA = RIGHT - LEFT


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


# ----------------------------------------------------------------------------- layout
def _model(props: Dict[str, Any]):
    nodes = [n for n in (props.get("nodes") or []) if isinstance(n, dict) and "id" in n][:MAX_NODES]
    ids = [str(n["id"]) for n in nodes]
    edges = [e for e in (props.get("edges") or []) if isinstance(e, (list, tuple)) and len(e) >= 2]
    layer = layout_diagram(nodes, edges)
    n_layers = (max(layer.values()) + 1) if layer else 1
    order = [str(n["id"]) for li in range(n_layers) for n in nodes if layer[str(n["id"])] == li]
    by_id = {str(n["id"]): n for n in nodes}
    good = [(str(e[0]), str(e[1]), str(e[2]) if len(e) >= 3 and e[2] else "") for e in edges if str(e[0]) in by_id and str(e[1]) in by_id and str(e[0]) != str(e[1])]
    return nodes, by_id, layer, n_layers, order, good


def effective_style(style: str, n_layers: int) -> str:
    return "cards" if style in ("ladder", "stack") and n_layers > 5 else style


def layout_tall(cv: Canvas, style: str, nodes, layer, n_layers: int, edges, top: float, bot: float, fr) -> Tuple[Dict[str, Rect], str, str]:
    """Tall and square frames: the flow runs top to bottom, one layer per row (branches sit side by side in their row), nodes large. When the rows would get too
    small (many layers in the square frame) the flow wraps into two columns, the second running back up (a U), so the story still reads in one sweep."""
    left, right = lr(fr)
    w_area = right - left
    cols: Dict[int, List[str]] = {}
    for n in nodes:
        cols.setdefault(layer[str(n["id"])], []).append(str(n["id"]))
    max_col = max(len(v) for v in cols.values())
    has_label = any(lab for _, _, lab in edges)
    avail = bot - top
    pos: Dict[str, Rect] = {}
    pill = style == "pills"
    ladder = style == "ladder"
    gap = (78.0 if has_label and n_layers <= 4 else 64.0 if n_layers <= 3 else 50.0 if n_layers == 4 else 40.0 if n_layers <= 6 else 30.0)
    hmax = (150.0 if n_layers <= 4 else 132.0) if pill else (210.0 if n_layers <= 3 else 190.0 if n_layers <= 4 else 160.0 if n_layers == 5 else 140.0 if n_layers == 6 else 124.0)
    h_fit = (avail - gap * (n_layers - 1)) / n_layers
    snake = max_col == 1 and n_layers > 4 and h_fit < 92 and fr.W - 2 * fr.margin_x < 1000 and (fr.square or fr.aspect == "4:5")
    wgap = 36.0
    if snake:
        per = math.ceil(n_layers / 2)
        cw = (w_area - 44) / 2
        vg = 34.0
        h = _clamp((avail - vg * (per - 1)) / per, 74, 140)
        total = h * per + vg * (per - 1)
        y0 = top + (avail - total) / 2
        order = [str(n["id"]) for li in range(n_layers) for n in nodes if layer[str(n["id"])] == li]
        for k, nid in enumerate(order):
            col, row = (0, k) if k < per else (1, per - 1 - (k - per))
            pos[nid] = (left + col * (cw + 44), y0 + row * (h + vg), cw, h)
        return pos, ("pill" if pill else "row"), style
    h = _clamp(h_fit, 78 if not pill else 84, hmax)
    total = h * n_layers + gap * (n_layers - 1)
    y0 = top + (avail - total) / 2
    step = 0.0
    wmain = w_area - 100
    if ladder and n_layers > 1:
        wmain = w_area * 0.66
        step = min(110.0, (w_area - wmain) / (n_layers - 1))
    for li in range(n_layers):
        ids = cols.get(li, [])
        k_ = max(1, len(ids))
        w = wmain if k_ == 1 else (w_area - wgap * (k_ - 1)) / k_
        row_w = w * k_ + wgap * (k_ - 1)
        x_row0 = (left + (w_area - row_w) / 2) if not ladder else left + step * li * (1 if n_layers > 1 else 0)
        for k, nid in enumerate(ids):
            pos[nid] = (x_row0 + k * (w + wgap), y0 + li * (h + gap), w, h)
    return pos, ("pill" if pill else "row"), style


def layout(cv: Canvas, style: str, nodes, layer, n_layers: int, edges, top: float, bot: float, fr=None) -> Tuple[Dict[str, Rect], str, str]:
    """-> (rect per node id, variant 'col'|'row'|'pill', effective style)."""
    if fr is not None and not fr.landscape:
        return layout_tall(cv, style, nodes, layer, n_layers, edges, top, bot, fr)
    style = effective_style(style, n_layers)
    cols: Dict[int, List[str]] = {}
    for n in nodes:
        cols.setdefault(layer[str(n["id"])], []).append(str(n["id"]))
    max_col = max(len(v) for v in cols.values())
    lw = max((cv.measure(l, "semibold", 26) for _, _, lab in edges if lab for l in cv.wrap(lab, "semibold", 26, 190)[:2]), default=0.0)
    avail = bot - top
    pos: Dict[str, Rect] = {}
    if style == "stack":
        gap = 64.0 if n_layers <= 3 else 50.0 if n_layers == 4 else 38.0
        h = _clamp((avail - gap * (n_layers - 1)) / n_layers, 78, 124)
        total = h * n_layers + gap * (n_layers - 1)
        y0 = top + (avail - total) / 2
        wgap = 40
        for li in range(n_layers):
            ids = cols.get(li, [])
            w = min(1000.0, (W_AREA - wgap * (len(ids) - 1)) / max(1, len(ids))) if len(ids) == 1 else min(760.0, (W_AREA - wgap * (len(ids) - 1)) / len(ids))
            row_w = w * len(ids) + wgap * (len(ids) - 1)
            for k, nid in enumerate(ids):
                pos[nid] = (LEFT + (W_AREA - row_w) / 2 + k * (w + wgap), y0 + li * (h + gap), w, h)
        return pos, "row", style
    snake = n_layers > 4
    per_row = math.ceil(n_layers / 2) if snake else n_layers
    nrows = 2 if snake else 1
    g = _clamp(max(120.0, lw + 80), 120, 250) if not snake else _clamp(max(100.0, lw + 70), 100, 200)
    if style == "pills":
        w = _clamp((W_AREA - g * (per_row - 1)) / per_row, 240, 520)
        h = 132.0
        vgap = 36.0
    elif style == "ladder":
        g = _clamp(lw + 70 if lw else 110, 110, 190)
        w = _clamp((W_AREA - g * (n_layers - 1)) / n_layers, 220, 440)
        h = 150.0
        vgap = 30.0
    else:
        w = _clamp((W_AREA - g * (per_row - 1)) / per_row, 220, 470)
        vgap = 40.0
        if snake:
            h = _clamp((avail - 70 - 2 * vgap * (max_col - 1)) / (2 * max_col), 80, 210)
        else:
            h = _clamp((avail - vgap * (max_col - 1)) / max_col, 80, max(190.0, min(360.0, w * 1.08)))
    if style == "pills" and max_col * h + vgap * (max_col - 1) > avail:
        h = _clamp((avail - vgap * (max_col - 1)) / max_col, 84, 132)
    if style == "ladder":
        h = _clamp(min(h, (avail - vgap * (max_col - 1)) / max_col), 80, 160)
    row_gap = 70.0
    total_h = nrows * (max_col * h + vgap * (max_col - 1)) + (nrows - 1) * row_gap
    step = 0.0
    if style == "ladder" and n_layers > 1:
        step = _clamp((avail - (max_col * h + vgap * (max_col - 1))) / (n_layers - 1), 0, 140)
        total_h = max_col * h + vgap * (max_col - 1) + step * (n_layers - 1)
    y_start = top + max(0.0, (avail - total_h)) / 2
    for li in range(n_layers):
        row = li // per_row if snake else 0
        idx = li % per_row if snake else li
        if snake and row == 1:
            idx = per_row - 1 - idx
        row_w = w * (per_row if snake else n_layers) + g * ((per_row if snake else n_layers) - 1)
        x_row0 = LEFT + (W_AREA - row_w) / 2
        ids = cols.get(li, [])
        col_h = len(ids) * h + vgap * (len(ids) - 1)
        full_h = max_col * h + vgap * (max_col - 1)
        for k, nid in enumerate(ids):
            x = x_row0 + idx * (w + g)
            if style == "ladder":
                base_y = y_start + (n_layers - 1 - li) * step
                y = base_y + (full_h - col_h) / 2 + k * (h + vgap)
            else:
                y = y_start + row * (full_h + row_gap) + (full_h - col_h) / 2 + k * (h + vgap)
            pos[nid] = (x, y, w, h)
    if not snake and style != "ladder" and n_layers == 2:   # R525: a star's hub is the hero: up to 1.6x a spoke's height (never past its spokes' column), centred where it was
        sizes = sorted(len(cols.get(li, [])) for li in range(2))
        if sizes[0] == 1 and sizes[1] >= 3:
            hub = next(cols[li][0] for li in range(2) if len(cols.get(li, [])) == 1)
            x, y, w_, h_ = pos[hub]
            full_h = max_col * h + vgap * (max_col - 1)
            hh = min(full_h, h_ * 1.6)
            pos[hub] = (x, y + h_ / 2 - hh / 2, w_, hh)
    variant = "pill" if style == "pills" else ("col" if (style == "cards" and h >= 190) else "row")
    return pos, variant, style


# ----------------------------------------------------------------------------- connectors
def _bez(p0, p1, p2, p3, n: int = 44) -> List[Tuple[float, float]]:
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0], u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def route(ra: Rect, rb: Rect, back: bool, vertical_mode: bool) -> List[Tuple[float, float]]:
    ax, ay, aw, ah = ra
    bx, by, bw, bh = rb
    acx, acy, bcx, bcy = ax + aw / 2, ay + ah / 2, bx + bw / 2, by + bh / 2
    dx, dy = bcx - acx, bcy - acy
    if back:
        if vertical_mode:
            xr = max(ax + aw, bx + bw) + 70
            return _bez((ax + aw, acy), (xr, acy), (xr, bcy), (bx + bw + 4, bcy))
        yb = max(ay + ah, by + bh) + 64
        return _bez((acx, ay + ah), (acx, yb), (bcx, yb), (bcx, by + bh + 4))
    if abs(dy) > max(ah, bh) * 1.1 and abs(dx) < (aw + bw) * 0.45:
        s = (acx, ay + ah if dy > 0 else ay)
        e = (bcx, by - 4 if dy > 0 else by + bh + 4)
        k = abs(e[1] - s[1]) * 0.5
        sg = 1 if dy > 0 else -1
        return _bez(s, (s[0], s[1] + sg * k), (e[0], e[1] - sg * k), e)
    if dx >= 0:
        s, e = (ax + aw, acy), (bx - 4, bcy)
        k = max(40.0, (e[0] - s[0]) * 0.5)
        return _bez(s, (s[0] + k, s[1]), (e[0] - k, e[1]), e)
    s, e = (ax, acy), (bx + bw + 4, bcy)
    k = max(40.0, (s[0] - e[0]) * 0.5)
    return _bez(s, (s[0] - k, s[1]), (e[0] + k, e[1]), e)


def _lengths(pts) -> List[float]:
    acc = [0.0]
    for i in range(1, len(pts)):
        acc.append(acc[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    return acc


def point_at(pts, u: float) -> Tuple[float, float, float]:
    acc = _lengths(pts)
    tgt = acc[-1] * u
    for i in range(1, len(pts)):
        if acc[i] >= tgt:
            seg = acc[i] - acc[i - 1] or 1.0
            f = (tgt - acc[i - 1]) / seg
            x = pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * f
            y = pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * f
            return x, y, math.atan2(pts[i][1] - pts[i - 1][1], pts[i][0] - pts[i - 1][0])
    x, y = pts[-1]
    return x, y, math.atan2(pts[-1][1] - pts[-2][1], pts[-1][0] - pts[-2][0])


def _draw_edge(cv: Canvas, th: Theme, pal: Pal, pts, lt: float, t_src: float, t_dst: float, lab: Optional["fit.LabelBox"]) -> None:
    """One connector: draws on toward its node, the label pill (placed beside the arrow, never on it: engine/scenes/diagram_fit.place_label), the arrowhead, then the travelling dot.
    The dot is not drawn while it is inside the label's box, so it never covers a letter (R235)."""
    acc = _lengths(pts)
    total = acc[-1]
    if total < 4:
        return
    lead = max(0.2, min(0.65, t_dst - t_src - 0.1))
    start = max(t_src + 0.1, t_dst - lead)
    dur = max(0.2, t_dst + 0.05 - start)
    p = ease_in_out_cubic(progress(lt, start, dur))
    trim = 16.0 / total                                   # the line stops short of the node: the arrowhead sits in the gap
    if p > 0:
        u_end = max(0.0, p - trim * p)
        n = max(2, int(len(pts) * u_end))
        sub = [point_at(pts, u_end * i / n)[:2] for i in range(n + 1)] if u_end > 0.004 else []
        for i in range(len(sub) - 1):
            col = mix(pal.c1, pal.c2, i / max(1, len(sub) - 1))
            cv.line([sub[i], sub[i + 1]], col + (255,), 6)
    if lab is not None and p > 0.55:
        la = ease_out_cubic(progress(lt, start + dur * 0.55, 0.35))
        paste_sprite(cv, sprite(cv, lab.w, lab.h, min(lab.h / 2, 30), pal.surface_hi if not pal.dark else (24, 22, 56, 255), border=pal.c1, border2=pal.c2, bw=2), lab.cx, lab.cy, 0.9 + 0.1 * la, la)
        draw_lines(cv, lab.cx, lab.cy, lab.lines, "semibold", lab.size, with_alpha(th.text, la), anchor="mm", lh=1.15)
    land = start + dur
    if p >= 0.999:
        ap = progress(lt, land - 0.05, 0.32)
        s = 0.2 + 0.8 * ease_out_back(ap, 2.6)
        ex, ey, ang = point_at(pts, 1.0)
        size = 24 * s
        tip = (ex - math.cos(ang) * 2, ey - math.sin(ang) * 2)
        base = (tip[0] - math.cos(ang) * size, tip[1] - math.sin(ang) * size)
        nx, ny = -math.sin(ang), math.cos(ang)
        cv.polygon([tip, (base[0] + nx * size * 0.62, base[1] + ny * size * 0.62), (base[0] - nx * size * 0.62, base[1] - ny * size * 0.62)], pal.c2 + (int(255 * min(1.0, ap * 3)),))
        if ap >= 1.0:                                      # the pulse: one soft dot travelling the connector, slowly
            u = ((lt - land) / 2.6) % 1.0
            dx_, dy_, _ = point_at(pts, u)
            if lab is None or fit.dot_in_clear(lab, dx_, dy_):
                al = math.sin(math.pi * u) ** 0.7
                cv.ellipse(dx_, dy_, 17, 17, fill=with_alpha(pal.dot, 0.18 * al))
                cv.ellipse(dx_, dy_, 8.5, 8.5, fill=with_alpha(pal.dot, 0.95 * al))


# ----------------------------------------------------------------------------- nodes
def _node(cv: Canvas, th: Theme, pal: Pal, rect: Rect, variant: str, label: str, name: str, lines: List[str], size: float, a: float, e: float, f: float, strong: bool, ghost: float) -> None:
    x, y, w, h = rect
    cx, cy = x + w / 2, y + h / 2
    r = h / 2 if variant == "pill" else _clamp(h * 0.16, 22, 34)
    base = sprite(cv, w, h, r, pal.surface, border=pal.border, bw=2)
    if ghost > 0.01:
        paste_sprite(cv, base, cx, cy, 1.0, ghost * 0.3)
    if a <= 0.01:
        return
    fe = max(f, 1.0 if strong else 0.0)
    sc = 0.84 + 0.16 * e + 0.03 * fe
    cy2 = cy + (1 - min(1.0, e)) * 24
    soft_shadow(cv, cx - w / 2, cy2 - h / 2, w, h, r, th.shadow_alpha * a * 0.85, blur=28, dy=16)
    soft_shadow(cv, cx - w / 2, cy2 - h / 2, w, h, r, 0.42 * fe * a, pal.c1, blur=34, dy=4)
    paste_sprite(cv, base, cx, cy2, sc, a)
    paste_sprite(cv, sprite(cv, w, h, r, (*pal.c1, 34), (*pal.c2, 34), pal.c1, pal.c2, 3), cx, cy2, sc, a * f)
    if strong:
        paste_sprite(cv, sprite(cv, w, h, r, pal.c1, pal.c2), cx, cy2, sc, a)
    ink = pal.ink if strong else th.text
    tcol = with_alpha(ink, a * (0.86 + 0.14 * fe))
    if not name:   # R525: no badge (an unordered diagram whose nodes no icon fits): the words centred in the whole card (they were fitted to the narrower box beside a tile, so they fit)
        draw_lines(cv, cx, cy2, lines, "semibold", size, tcol, anchor="mm", lh=1.16 if variant == "col" else 1.14)
        return
    if variant == "col":
        tile = _clamp(h * 0.27, 62, 84)
        ty = cy2 - h / 2 * sc + 34 + tile / 2
        _tile(cv, pal, cx, ty, tile, name, a, fe, strong, sc)
        top_text = ty + tile / 2 + 18
        mid = (top_text + (cy2 + h / 2 * sc - 22)) / 2
        draw_lines(cv, cx, mid, lines, "semibold", size, tcol, anchor="mm", lh=1.16)
    else:
        tile = _row_tile(variant, w, h)
        tx = x + (w - w * sc) / 2 + (h - tile) / 2 if variant == "pill" else x + (w - w * sc) / 2 + 18
        _tile(cv, pal, tx + tile / 2, cy2, tile, name, a, fe, strong, sc, circle=variant == "pill")
        text_x0 = tx + tile + 16
        text_w = x + w - 18 - text_x0
        if lines and max(cv.measure(l, "semibold", size) for l in lines) > text_w + 0.5:   # R514: a plan that still overflows (logged SCENE_OVERFLOW) never prints its words over the badge
            draw_lines(cv, text_x0, cy2, lines, "semibold", size, tcol, anchor="lm", lh=1.14)
            return
        draw_lines(cv, text_x0 + text_w / 2 - 0, cy2, lines, "semibold", size, tcol, anchor="mm", lh=1.14)


def _row_tile(variant: str, w: float, h: float) -> float:
    return _clamp(h - 36, 54, 96) if variant == "pill" else _clamp(min(h * 0.5, w * 0.2), 48, 84)


def _tile(cv: Canvas, pal: Pal, cx: float, cy: float, tile: float, name: str, a: float, fe: float, strong: bool, sc: float, circle: bool = False) -> None:
    r = tile / 2 if circle else tile * 0.3
    soft = sprite(cv, tile, tile, r, (*pal.c1, 70), (*pal.c2, 70))
    full = sprite(cv, tile, tile, r, pal.c1, pal.c2)
    paste_sprite(cv, soft, cx, cy, sc, a * (0.0 if strong else 1.0))
    paste_sprite(cv, full, cx, cy, sc, a * (1.0 if strong else 0.55 + 0.45 * fe))
    ink = pal.ink
    icon(cv, cx, cy, name, tile * 0.5, with_alpha(ink, a), sc)


# ----------------------------------------------------------------------------- scene
_PLANS: Dict[Any, "fit.Plan"] = {}


def plan_for(cv: Canvas, props: Dict[str, Any], fr, top: float, bot: float) -> "fit.Plan":
    """The fitted geometry of a diagram (cached: it is the same for every frame of the scene)."""
    import json

    nodes, by_id, layer, n_layers, order, edges = _model(props)
    key = (json.dumps([props.get("nodes"), props.get("edges"), props.get("style")], sort_keys=True, default=str), fr.aspect, round(top), round(bot), cv.ss)
    if key not in _PLANS:
        if len(_PLANS) > 48:
            _PLANS.clear()
        _PLANS[key] = fit.plan_diagram(cv, props, fr, top, bot, (nodes, by_id, layer, n_layers, order, edges), layout, route, point_at)
    return _PLANS[key]


def draw(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    nodes, by_id, layer, n_layers, order, edges = _model(props)
    pal = pal_for(th, props.get("accent"))
    backdrop(cv, th, pal, lt)
    y = title_block(cv, th, pal, str(props.get("title", "")).strip(), lt, ctx) if props.get("title") else float(ctx.top + 20)
    if not nodes:
        return
    top, bot = area(ctx, y + 6)
    plan = plan_for(cv, props, ctx.frame, top, bot)           # boxes sized to the full texts, one type size, every edge label placed (engine/scenes/diagram_fit.py)
    pos, variant, size = plan.pos, plan.variant, plan.size
    times = clamp_first(reveal_times(len(order), dur, props.get("cues"), first=0.12, last=0.78))
    t_of = {nid: times[i] for i, nid in enumerate(order)}
    rank = {nid: i for i, nid in enumerate(order)}
    emph_i = emphasis_of(props, len(nodes))
    strong_id = str(nodes[emph_i]["id"]) if emph_i is not None else hub_of(props)   # R525: without an emphasis, a star's hub is the hero (filled in the accent)
    lab = {nid: str(by_id[nid].get("label") or nid) for nid in order}
    # connectors under the nodes
    for a_id, b_id, label in edges:
        pts = plan.routes[(a_id, b_id)]
        faint = ease_out_cubic(progress(lt, 0.2, 0.7)) * 0.55 if ctx.frame.landscape else 0.0   # the faint structure (tracks and empty slots) is for landscape: in 9:16, 1:1 and 4:5 it filled most of the frame before anything was said
        if faint > 0.01:
            cv.line(pts, with_alpha(pal.track, faint), 4)
        _draw_edge(cv, th, pal, pts, lt, t_of[a_id], t_of[b_id], plan.labels.get((a_id, b_id)))
    for nid in order:
        a, e = pop(lt, t_of[nid], 0.62, 1.8)
        f = focus(times, lt, rank[nid])
        ghost = (1.0 - a) if ctx.frame.landscape else 0.0
        _node(cv, th, pal, pos[nid], variant, lab[nid], icon_for_node(props, by_id[nid], rank[nid], lab[nid]), plan.lines[nid], size, a, e, f, nid == strong_id, ghost)


def hub_of(props: Dict[str, Any]) -> Optional[str]:
    """R525: the id of a star's hub (a node joined to every other one, 3 or more), else None."""
    from .. import flow_pick

    ids, labels, edges = flow_pick._nodes_edges(props)
    topo, order = flow_pick.topology(ids, edges)
    if topo == "star_out":
        return order[0]
    if topo == "star_in":
        return order[-1]
    return None


def diagram_ordered(props: Dict[str, Any]) -> bool:
    """R525 (docs/DIAGRAMS_SMALL_FIXES_R525.md): True when the diagram's content has an ORDER (a chain of steps, a cycle), so its nodes may carry numbers 1, 2, 3.
    A star (a hub with its members: the UN and its five countries), a free graph, the parts of one thing (a stack) or nodes without arrows have no order: never numbered.
    A boolean `ordered` prop (a planner hint) wins when present."""
    o = props.get("ordered")
    if isinstance(o, bool):
        return o
    from .. import flow_pick

    ids, labels, edges = flow_pick._nodes_edges(props)
    if len(ids) < 2 or not edges:
        return False
    topo, _ = flow_pick.topology(ids, edges)
    if topo not in ("chain", "loop"):
        return False
    feat = flow_pick.features(props)
    return not (feat is not None and feat.get("stack"))


def sure_icon(v: Any, label: str = "") -> str:
    """R525: the writer's icon only when it is an icon's own name or a curated synonym ('alert' no longer becomes the rss glyph, 'arrow' the log-in glyph); '' otherwise."""
    if not isinstance(v, str) or not v.strip():
        return ""
    from ..card_style import confident_glyph

    return confident_glyph(v.strip(), label or v)


def icon_for_node(props: Dict[str, Any], node: Dict[str, Any], i: int, label: str) -> str:
    """The node's badge: its sure icon; in a diagram where most nodes have none, the number of its place ONLY when the content has an order (`diagram_ordered`), else '' (no badge).
    A node no icon fits in a diagram where most do gets the plain marker."""
    from .style_kit import auto_icon, match_icon

    def given(n: Dict[str, Any]) -> str:
        return sure_icon(n.get("icon"), str(n.get("label") or "")) if isinstance(n, dict) and n.get("icon") else ""

    nodes = props.get("nodes")
    if isinstance(nodes, list) and nodes and 0 <= i < len(nodes):   # as in a list: a step no icon fits gets a plain marker, and a diagram where most steps have none is numbered (if ordered)
        found = [given(n) or match_icon(str(n.get("label") or "") if isinstance(n, dict) else str(n)) for n in nodes]
        mine = given(node) or match_icon(label)
        k = next((j for j, n in enumerate(nodes) if n is node), None)
        if k is not None:
            found[k] = mine
        if sum(1 for f in found if f) * 2 < len(found):
            if not diagram_ordered(props):
                return ""   # R525: no order, no numbers (and no stray glyph): the node has no badge
            from .style_kit import number_icon

            return number_icon(i)   # i is the step's place in the order shown
        from .style_kit import NEUTRAL_ICON

        return mine or NEUTRAL_ICON
    return given(node) or auto_icon(label, i)
