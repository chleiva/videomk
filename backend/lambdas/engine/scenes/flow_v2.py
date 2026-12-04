"""R431 (docs/FLOW_V2_R431.md): the flow (`diagram`) scene, designed for its content. Six variants, chosen by engine/flow_pick.py from the content, the frame and the video's visual style:

    journey   a winding route with numbered (or iconed) waypoints, a pen-head dot that draws the road on and the current stop lit           landscape: a wave with labels above and below; tall and square: a trail with a text column
    ribbon    a ribbon timeline: era chips (the year as a kicker) alternate above and below a ribbon, tall and square: a vertical timeline
    stairs    ascending blocks, tall and square: bars that grow longer; a flag climbs to the stop being narrated
    radial    a hub with spokes, or a loop of chips round an ellipse with curved arrows
    cards     vertical story cards on a thread (tall and square frames)
    glass     a minimal chain of frosted chips (the R426 glass vocabulary) over the video's own backdrop, the editorial style

Rules (owner, R408 "text fit must be deterministically perfect", 3 Dec 2026):
  * every label is laid out by engine/text_fit.py (`fit_block`, `fit_line`) with the real font, at layout time (never while drawing): a variant whose text cannot be shown whole (no word lost, no ellipsis) at the
    smallest size is not used and the next candidate is tried; when none fits `draw` returns False and the caller draws today's diagram. The layout is a pure function of the props, the frame and the font, cached per scene;
  * safe area: the content box above the caption band, less the platform-button strip (overlays.safe_box); the watermark is a final layer and is not part of the scene;
  * colour: palettes come from style_kit (ink checked 4.6:1 on both ends of the fill gradient, accent text 4.8:1 on the theme's background); text on a surface card is the theme's text colour, a previous node is dimmed by a
    contrast-preserving shade (a filled node moves towards the extreme its ink reads best on) and its text never goes below 0.7 alpha (4.5:1 in both themes);
  * motion: nodes ease in on the narration cue (`props.cues`), the connector draws on towards the new node, the current node is lit, the previous ones dim. `props.flow_v2.calm` (reduced motion): everything only fades;
    nothing slides, pops, pulses or travels;
  * only the reveal times, the order of the nodes and their labels come from the props; the director's `style` / `accent` are not used (a node look chosen by a model for every flow was the orange pill row of the QA video).
"""
import json
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .. import flow_pick, overlays, text_fit
from ..canvas import Canvas, with_alpha
from ..easing import ease_in_out_cubic, ease_out_back, ease_out_cubic, progress, reveal_times
from ..theme import Theme
from .base import SceneCtx
from .style_kit import (
    HEAD_SIZE, NEUTRAL_ICON, Pal, area, clamp_first, clean_icon, contrast, draw_lines, fit_lines, focus, glow_blob, icon, lr, match_icon, mix, number_icon, palette, paste_sprite, soft_shadow, sprite,
    title_block,
)

Rect = Tuple[float, float, float, float]
Pt = Tuple[float, float]

PALETTES = {   # style -> variant -> accent key of style_kit (never the director's orange)
    "documentary": {"journey": "teal", "ribbon": "violet", "stairs": "emerald", "radial": "sky", "cards": "indigo", "glass": "sky"},
    "editorial": {"journey": "sky", "ribbon": "indigo", "stairs": "teal", "radial": "indigo", "cards": "sky", "glass": "indigo"},
    "social": {"journey": "violet", "ribbon": "rose", "stairs": "emerald", "radial": "rose", "cards": "violet", "glass": "violet"},
}
SIZE_BOOST = {"documentary": 1.0, "editorial": 0.97, "social": 1.08}   # the type of a bolder style is a little larger
MIN_SIZE = 28.0
DIM_FLOOR = 0.78        # a previous node's text never gets fainter than this (4.5:1 on both themes)
GLASS_FILL = 0.66


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


# ----------------------------------------------------------------------------- the model
@dataclass
class Item:
    i: int
    nid: str
    label: str
    pt: Pt                                   # the anchor: marker centre, or the centre of the body
    r: float = 0.0                           # marker radius (0: none)
    body: Optional[Rect] = None              # card, chip, block or bar
    text: Optional[text_fit.FitResult] = None
    tx: float = 0.0                          # where the text block is centred (align 'c') or starts (align 'l') / ends (align 'r')
    ty: float = 0.0                          # vertical centre of the text block
    align: str = "c"
    kicker: Optional[Tuple[str, float, float, float]] = None   # (date text, size, x, y centre)
    icon: str = ""
    badge: Optional[Tuple[float, float, float]] = None         # (cx, cy, r) of an icon / number badge that is not the marker itself
    extra: Dict[str, Any] = field(default_factory=dict)


def text_rect(it: "Item") -> Optional[Rect]:
    """The rectangle the label block of a node is drawn in (design units)."""
    if it.text is None or not it.text.lines:
        return None
    w, h = it.text.width, it.text.height
    x0 = it.tx - w / 2 if it.align == "c" else it.tx if it.align == "l" else it.tx - w
    return (x0, it.ty - h / 2, x0 + w, it.ty + h / 2)


@dataclass
class EdgeLabel:
    rect: Rect
    lines: List[str]
    size: float
    cx: float
    cy: float


@dataclass
class Layout:
    variant: str
    items: List[Item]
    routes: List[List[Pt]]                   # routes[k] joins item src[k] to item dst[k]
    pairs: List[Tuple[int, int]]
    labels: List[Optional[EdgeLabel]]
    box: Rect
    degraded: List[str] = field(default_factory=list)
    deco: Dict[str, Any] = field(default_factory=dict)

    def text_rects(self) -> List[Rect]:
        """Every rectangle text is drawn in (labels, kickers, edge labels): the guard of the tests checks them against the safe box and against each other."""
        out: List[Rect] = []
        for it in self.items:
            tr = text_rect(it)
            if tr is not None:
                out.append(tr)
            if it.kicker:
                _, s, x, y = it.kicker
                kw = it.extra.get("kw", 0.0)
                out.append((x, y - s * 0.6, x + kw, y + s * 0.6) if it.extra.get("kleft") else (x - kw / 2, y - s * 0.6, x + kw / 2, y + s * 0.6))
        out += [lab.rect for lab in self.labels if lab is not None]
        return out

    def bodies(self) -> List[Rect]:
        return [it.body for it in self.items if it.body is not None]


# ----------------------------------------------------------------------------- icons
NO_BADGE = "\u00b7"   # R525: a node of a diagram without order whose words no icon fits: a plain dot in its marker, never a number (`icon` draws nothing for this name)


def _icons(props: Dict[str, Any], labels: Sequence[str], order_nodes: Sequence[Dict[str, Any]], numbered_ok: bool = True, ordered: bool = True) -> List[str]:
    """One icon name per node (in reveal order): the one the writer gave (only a sure match, R525), else the words' own, else the number. Fewer than half have a picture: all are numbered (as in
    a list) when the content has an order (`ordered`), else none is (NO_BADGE); a mixed list gets a plain marker."""
    from .flow_scenes import sure_icon

    found = []
    for n, lab in zip(order_nodes, labels):
        g = sure_icon(n.get("icon"), lab) if n.get("icon") else ""
        found.append(g or flow_pick.hint_icon(lab) or match_icon(lab))
    if sum(1 for f in found if f) * 2 < len(found):
        if not ordered:
            return [NO_BADGE] * len(found)
        return [number_icon(i) if numbered_ok else "" for i in range(len(found))]
    return [f or NEUTRAL_ICON for f in found]


# ----------------------------------------------------------------------------- geometry helpers
def _hermite(p0: Pt, p1: Pt, m0: Pt, m1: Pt, n: int = 32) -> List[Pt]:
    out = []
    for k in range(n + 1):
        t = k / n
        h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
        out.append((h00 * p0[0] + h10 * m0[0] + h01 * p1[0] + h11 * m1[0], h00 * p0[1] + h10 * m0[1] + h01 * p1[1] + h11 * m1[1]))
    return out


def _spline(pts: Sequence[Pt]) -> List[List[Pt]]:
    """A smooth curve through the points, one polyline per gap (Catmull-Rom tangents; the ends lean towards their neighbour)."""
    n = len(pts)
    tang = []
    for i in range(n):
        a, b = pts[max(0, i - 1)], pts[min(n - 1, i + 1)]
        k = 0.5 if 0 < i < n - 1 else 1.0
        tang.append(((b[0] - a[0]) * k, (b[1] - a[1]) * k))
    return [_hermite(pts[i], pts[i + 1], tang[i], tang[i + 1]) for i in range(n - 1)]


def _cum(pts: Sequence[Pt]) -> List[float]:
    acc = [0.0]
    for i in range(1, len(pts)):
        acc.append(acc[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    return acc


def _at(pts: Sequence[Pt], acc: Sequence[float], u: float) -> Tuple[float, float, float]:
    tgt = acc[-1] * _clamp(u, 0.0, 1.0)
    for i in range(1, len(pts)):
        if acc[i] >= tgt:
            seg = (acc[i] - acc[i - 1]) or 1.0
            f = (tgt - acc[i - 1]) / seg
            x, y = pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * f, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * f
            return x, y, math.atan2(pts[i][1] - pts[i - 1][1], pts[i][0] - pts[i - 1][0])
    return pts[-1][0], pts[-1][1], math.atan2(pts[-1][1] - pts[-2][1], pts[-1][0] - pts[-2][0])


def _sub(pts: Sequence[Pt], acc: Sequence[float], u0: float, u1: float, step: float = 14.0) -> List[Pt]:
    total = acc[-1]
    n = max(2, int(total * max(0.0, u1 - u0) / step))
    return [_at(pts, acc, u0 + (u1 - u0) * k / n)[:2] for k in range(n + 1)]


def _vspan(top: float, bot: float, r: float, n: int, cap: float, block_cap: float, extra: float = 0.0) -> Tuple[float, float, float]:
    """(y of the first stop, spacing, tallest label block) for a vertical list: the label block of the first and last stop (centred on the stop) stays inside [top, bot]."""
    sy, hmax = cap, min(cap - 18.0, block_cap)
    for _ in range(14):
        half = max(r, hmax / 2 + extra / 2)
        sy = min((bot - top - 2 * half) / max(1, n - 1), cap)
        hmax = min(sy - 18.0, block_cap)
    half = max(r, hmax / 2 + extra / 2)
    sy = min((bot - top - 2 * half) / max(1, n - 1), cap)
    y0 = (top + bot) / 2 - (n - 1) * sy / 2
    return max(y0, top + half), sy, hmax


def _inflate(r: Rect, d: float) -> Rect:
    return (r[0] - d, r[1] - d, r[2] + d, r[3] + d)


def _hits(pts: Sequence[Pt], rect: Rect) -> bool:
    return any(rect[0] < x < rect[2] and rect[1] < y < rect[3] for x, y in pts)


def _edge_point(rect: Rect, toward: Pt) -> Pt:
    """Where the line from the centre of `rect` towards `toward` leaves the rectangle."""
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    hw, hh = (rect[2] - rect[0]) / 2, (rect[3] - rect[1]) / 2
    k = min(hw / abs(dx) if dx else 1e9, hh / abs(dy) if dy else 1e9)
    return cx + dx * k, cy + dy * k


class _F:
    """Text fitting with the real font: every number the layout uses comes from here."""

    def __init__(self, cv: Canvas):
        self.cv = cv
        self.mb = lambda t, z: cv.measure(t, "semibold", z)       # noqa: E731
        self.mr = lambda t, z: cv.measure(t, "bold", z)           # noqa: E731
        self.degraded: List[str] = []

    def block(self, text: str, w: float, h: float, start: float, where: str, mn: float = MIN_SIZE) -> Optional[text_fit.FitResult]:
        res = text_fit.fit_block(self.mb, text, max_w=max(8.0, w), max_h=max(8.0, h), start=start, min_size=mn, line_height=1.16, where="flow_v2." + where)
        if "ellipsis" in res.degraded or "below_floor" in res.notes:
            return None                                              # a word would be lost: this variant is not used
        if res.degraded:
            self.degraded.append(where)
        return res

    def line(self, text: str, w: float, size: float, mn: float, where: str) -> Tuple[float, str]:
        s, t, deg = text_fit.fit_line(self.mr, text, max_w=w, size=size, min_size=mn, where="flow_v2." + where)
        return s, ("" if deg else t)


def _label_for(F: _F, text: str, route: Sequence[Pt], obstacles: Sequence[Rect], box: Rect, size: float, keep_off: Sequence[Pt] = ()) -> Optional[EdgeLabel]:
    """A connector label as a pill beside / on the route: the first of a few places along the route where it touches no node, no other text and stays inside the box."""
    s, t = F.line(text, 300.0, size, 22.0, "edge")
    if not t:
        return None
    w, h = F.mb(t, s) + 30.0, s * 1.2 + 14.0
    acc = _cum(route)
    for u in (0.42, 0.5, 0.34, 0.58, 0.28, 0.66):
        x, y, _ = _at(route, acc, u)
        rect = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        if not text_fit.inside(rect, box) or any(text_fit.overlaps(rect, o, gap=4.0) for o in obstacles):
            continue
        if any(rect[0] < px < rect[2] and rect[1] < py < rect[3] for px, py in keep_off):
            continue
        return EdgeLabel(rect, [t], s, x, y)
    return None


def _edge_labels(F: _F, feat: Dict[str, Any], order: Sequence[str], pairs: Sequence[Tuple[int, int]], routes: Sequence[Sequence[Pt]], obstacles: List[Rect], box: Rect, size: float) -> Optional[List[Optional[EdgeLabel]]]:
    lab_of = {(a, b): lab for a, b, lab in feat["edges"]}
    out: List[Optional[EdgeLabel]] = []
    placed: List[Rect] = []
    for (a, b), route in zip(pairs, routes):
        text = lab_of.get((order[a], order[b]), "")
        if not text:
            out.append(None)
            continue
        el = _label_for(F, text, route, list(obstacles) + placed, box, size)
        if el is None:
            return None
        placed.append(el.rect)
        out.append(el)
    return out


# ----------------------------------------------------------------------------- layouts
def _journey(F: _F, fr, feat, order, labels, icons, box: Rect, boost: float) -> Optional[Layout]:
    L, top, R, bot = box
    n = len(order)
    ts = fr.type_scale
    big = 1.18 if n <= 3 else 1.0
    r = (46.0 if n <= 4 else 40.0 if n <= 6 else 34.0) * big * (1.0 if fr.landscape else 1.0)
    items: List[Item] = []
    if fr.landscape:
        xl, xr = L + r + 24, R - r - 24
        spacing = min((xr - xl) / (n - 1), 400.0 if n > 3 else 480.0)
        cx0 = (xl + xr) / 2
        mid = (top + bot) / 2
        amp = _clamp(0.2 * (bot - top), 70.0, 150.0)
        pts = [(cx0 + (i - (n - 1) / 2) * spacing, mid + (amp if i % 2 else -amp)) for i in range(n)]
        lw = min(2 * spacing - 36.0, 470.0)
        for i, (x, y) in enumerate(pts):
            up = y < mid
            room = (y - r - 20 - top - 4) if up else (bot - (y + r + 20) - 4)
            res = F.block(labels[i], lw, room, 58.0 * boost * big, "journey")
            if res is None:
                return None
            cx = _clamp(x, L + res.width / 2 + 4, R - res.width / 2 - 4)
            ty = (y - r - 20 - res.height / 2) if up else (y + r + 20 + res.height / 2)
            items.append(Item(i, order[i], labels[i], (x, y), r, None, res, cx, ty, "c", icon=icons[i]))
    else:
        amp = 150.0 if fr.vertical else 120.0
        xa = L + r + 18
        pts_x = [xa + (amp if i % 2 else 0.0) for i in range(n)]
        y0, sy, hmax = _vspan(top, bot, r, n, 250.0 if n <= 4 else 200.0, 230.0)
        pts = [(pts_x[i], y0 + i * sy) for i in range(n)]
        tx0 = xa + amp + r + 40
        for i, (x, y) in enumerate(pts):
            res = F.block(labels[i], R - tx0, hmax, 54.0 * ts * boost * big, "journey")
            if res is None:
                return None
            items.append(Item(i, order[i], labels[i], (x, y), r, None, res, tx0, y, "l", icon=icons[i]))
    routes = _spline([it.pt for it in items])
    pairs = [(i, i + 1) for i in range(n - 1)]
    rects = [it.text and (lambda w, h, it=it: (it.tx - w / 2 if it.align == "c" else it.tx, it.ty - h / 2, (it.tx + w / 2) if it.align == "c" else it.tx + w, it.ty + h / 2))(it.text.width, it.text.height) for it in items]
    for rt in routes:   # the road never runs through a label
        for rc in rects:
            if _hits(rt, _inflate(rc, 6.0)):
                return None
    obstacles = [_inflate(rc, 2.0) for rc in rects] + [(it.pt[0] - r - 4, it.pt[1] - r - 4, it.pt[0] + r + 4, it.pt[1] + r + 4) for it in items]
    labs = _edge_labels(F, feat, order, pairs, routes, obstacles, box, 26.0 * min(ts, 1.15))
    if labs is None:
        return None
    return Layout("journey", items, routes, pairs, labs, box)


def _ribbon(F: _F, fr, feat, order, labels, icons, box: Rect, boost: float) -> Optional[Layout]:
    L, top, R, bot = box
    n = len(order)
    ts = fr.type_scale
    splits = [flow_pick.split_date(l) for l in labels]
    if fr.landscape:
        r = 15.0
        xl, xr = L + 110, R - 110
        spacing = min((xr - xl) / (n - 1), 380.0 if n > 3 else 460.0)
        cx0 = (xl + xr) / 2
        mid = (top + bot) / 2
        stem = 52.0
        cw = min(2 * spacing - 30.0, 470.0)
        room = (min(mid - top, bot - mid) - stem - 6)
        pad = 24.0
        has_badge = any(ic and not ic.startswith("#") for ic in icons)
        badge = 52.0 if has_badge else 0.0
        fits: List[Tuple[text_fit.FitResult, float]] = []
        for i in range(n):
            date, rest = splits[i]
            kh = 34.0 * 1.3 if date else 0.0
            res = F.block(rest, cw - 2 * pad - (badge + 12 if badge else 0), room - 2 * pad - kh, 46.0 * boost, "ribbon")
            if res is None:
                return None
            fits.append((res, kh))
        hc = max(res.height + kh + 2 * pad for res, kh in fits)
        items: List[Item] = []
        for i in range(n):
            x = cx0 + (i - (n - 1) / 2) * spacing
            up = i % 2 == 0
            y1 = mid - stem if up else mid + stem + hc
            body = (_clamp(x - cw / 2, L, R - cw), y1 - hc, _clamp(x - cw / 2, L, R - cw) + cw, y1)
            res, kh = fits[i]
            date = splits[i][0]
            bx = (body[0] + body[2]) / 2 + ((badge + 12) / 2 if badge else 0.0)
            ty = body[1] + pad + kh + (hc - 2 * pad - kh) / 2
            it = Item(i, order[i], labels[i], (x, mid), r, body, res, bx, ty, "c", icon=icons[i] if has_badge else "")
            if date:
                it.kicker = (date, 34.0, bx, body[1] + pad + kh / 2 - 2)
                it.extra["kw"] = F.mr(date, 34.0)
            if badge:
                it.badge = (body[0] + pad + badge / 2, (body[1] + body[3]) / 2, badge / 2)
            it.extra["up"] = up
            items.append(it)
        line = [(items[0].pt[0] - 40.0, mid), (items[-1].pt[0] + 40.0, mid)]
        routes = [[(items[i].pt[0], mid), (items[i + 1].pt[0], mid)] for i in range(n - 1)]
        pairs = [(i, i + 1) for i in range(n - 1)]
        obstacles = [_inflate(it.body, 4.0) for it in items if it.body]
        labs = _edge_labels(F, feat, order, pairs, routes, obstacles, box, 26.0)
        if labs is None:
            return None
        lay = Layout("ribbon", items, routes, pairs, labs, box)
        lay.deco = {"line": line, "stem": stem}
        return lay
    r = 36.0 if fr.vertical else 32.0
    xa = L + r + 14
    tx0 = xa + r + 34
    y0, sy, hmax = _vspan(top, bot, r, n, 230.0 if n <= 4 else 190.0, 220.0)
    items = []
    for i in range(n):
        date, rest = splits[i]
        kh = 32.0 * ts * 1.4 if date else 0.0
        res = F.block(rest, R - tx0, hmax - kh, 52.0 * ts * boost, "ribbon")
        if res is None:
            return None
        y = y0 + i * sy
        top_t = y - (res.height + kh) / 2
        it = Item(i, order[i], labels[i], (xa, y), r, None, res, tx0, top_t + kh + res.height / 2, "l", icon=icons[i] or number_icon(i))
        if date:
            it.kicker = (date, 32.0 * ts, tx0, top_t + kh / 2)
            it.extra["kw"] = F.mr(date, 32.0 * ts)
            it.extra["kleft"] = True
        items.append(it)
    routes = [[(xa, items[i].pt[1]), (xa, items[i + 1].pt[1])] for i in range(n - 1)]
    pairs = [(i, i + 1) for i in range(n - 1)]
    obstacles = [(R - 1, top, R, bot)]
    labs = _edge_labels(F, feat, order, pairs, routes, [(it.tx, it.ty - it.text.height / 2, R, it.ty + it.text.height / 2) for it in items if it.text] + obstacles, box, 26.0 * min(ts, 1.15))
    if labs is None:
        return None
    lay = Layout("ribbon", items, routes, pairs, labs, box)
    lay.deco = {"line": [(xa, items[0].pt[1] - 40.0), (xa, items[-1].pt[1] + 40.0)], "stem": 0.0}
    return lay


def _stairs(F: _F, fr, feat, order, labels, icons, box: Rect, boost: float) -> Optional[Layout]:
    L, top, R, bot = box
    n = len(order)
    ts = fr.type_scale
    items: List[Item] = []
    if fr.landscape:
        gap = 16.0
        bw = min((R - L - gap * (n - 1)) / n, 400.0)
        total = bw * n + gap * (n - 1)
        x0 = (L + R) / 2 - total / 2
        hmax = bot - top - 70.0
        for ratio in (0.36, 0.46, 0.58):
            items = []
            ok = True
            for i in range(n):
                h = hmax * (ratio + (1 - ratio) * (i / (n - 1) if n > 1 else 1.0))
                x = x0 + i * (bw + gap)
                y = bot - h
                bsz = 64.0
                res = F.block(labels[i], bw - 36.0, h - bsz - 28.0 - 24.0, 46.0 * boost, "stairs", 36.0)
                if res is None:
                    ok = False
                    break
                items.append(Item(i, order[i], labels[i], (x + bw / 2, y), 0.0, (x, y, x + bw, bot), res, x + bw / 2, y + 20 + bsz + 10 + (h - bsz - 30 - 20) / 2 - 0.0, "c", icon=icons[i], badge=(x + bw / 2, y + 22 + bsz / 2, bsz / 2)))
            if ok:
                break
        else:
            return None
    else:
        gap = 18.0
        bh = min((bot - top - gap * (n - 1)) / n, 170.0)
        y0 = (top + bot) / 2 - (bh * n + gap * (n - 1)) / 2
        wfull = R - L
        for ratio in (0.55, 0.66, 0.78):
            items = []
            ok = True
            for i in range(n):
                w = wfull * (ratio + (1 - ratio) * (i / (n - 1) if n > 1 else 1.0))
                y = y0 + i * (bh + gap)
                bs = _clamp(bh * 0.6, 50.0, 80.0)
                tx = L + 24 + bs + 22
                res = F.block(labels[i], w - (tx - L) - 28.0, bh - 20.0, 52.0 * ts * boost, "stairs", 36.0)
                if res is None:
                    ok = False
                    break
                items.append(Item(i, order[i], labels[i], (L + w, y + bh / 2), 0.0, (L, y, L + w, y + bh), res, tx, y + bh / 2, "l", icon=icons[i] or number_icon(i), badge=(L + 24 + bs / 2, y + bh / 2, bs / 2)))
            if ok:
                break
        else:
            return None
    if feat["edge_labels"]:
        return None
    return Layout("stairs", items, [], [], [], box)


def _chip_grid(F: _F, fr, order, labels, icons, box: Rect, boost: float, variant: str) -> Optional[Layout]:
    """Chips in a row (landscape, up to 4), two rows running back (landscape, 5 to 8) or a column (tall and square): the glass variant and the cards share it."""
    L, top, R, bot = box
    n = len(order)
    ts = fr.type_scale
    items: List[Item] = []
    glass = variant == "glass"
    if fr.landscape:
        pad = 26.0
        bs = 58.0
        built = None
        for rows, mn in ((1, 38.0), (2, 38.0), (2, MIN_SIZE)):
            if rows == 1 and n > 5 or rows == 2 and n < 3:
                continue
            per = math.ceil(n / rows)
            gap = 70.0 if rows == 1 else 64.0
            cw = min((R - L - gap * (per - 1)) / per, 430.0)
            vgap = 80.0
            mh = (bot - top - vgap * (rows - 1)) / rows
            fits = []
            for i in range(n):
                res = F.block(labels[i], cw - 2 * pad, min(mh, 330.0) - 2 * pad - bs * 0.5, 50.0 * boost, variant, mn)
                if res is None:
                    fits = []
                    break
                fits.append(res)
            if fits and (mn == MIN_SIZE or min(r_.size for r_ in fits) >= mn):
                built = (rows, per, gap, cw, vgap, fits)
                break
        if built is None:
            return None
        rows, per, gap, cw, vgap, fits = built
        ch = max(max(r_.height for r_ in fits) + 2 * pad + bs * 0.5, 190.0 if rows == 1 else 150.0)
        total_w = cw * per + gap * (per - 1)
        x0 = (L + R) / 2 - total_w / 2
        y0 = (top + bot) / 2 - (ch * rows + vgap * (rows - 1)) / 2
        for i in range(n):
            row, k = divmod(i, per)
            col = k if row % 2 == 0 else per - 1 - k
            x, y = x0 + col * (cw + gap), y0 + row * (ch + vgap)
            body = (x, y, x + cw, y + ch)
            items.append(Item(i, order[i], labels[i], ((body[0] + body[2]) / 2, (body[1] + body[3]) / 2), 0.0, body, fits[i], (body[0] + body[2]) / 2, y + ch / 2 + bs * 0.25, "c", icon=icons[i] or number_icon(i), badge=(x + 4, y + 4, bs / 2)))
    else:
        gap = 46.0 if n <= 4 else 34.0 if n <= 6 else 26.0
        ch = min((bot - top - gap * (n - 1)) / n, 210.0)
        pad = 24.0
        cw = R - L - (0.0 if glass else 70.0)
        x = L + (0.0 if glass else 70.0)
        y0 = (top + bot) / 2 - (ch * n + gap * (n - 1)) / 2
        bs = _clamp(ch * 0.42, 48.0, 68.0)
        for i in range(n):
            tx = x + pad + (bs + 14 if glass else 0.0)
            res = F.block(labels[i], x + cw - pad - tx, ch - 2 * pad + 4, 54.0 * ts * boost, variant)
            if res is None:
                return None
            y = y0 + i * (ch + gap)
            body = (x, y, x + cw, y + ch)
            it = Item(i, order[i], labels[i], ((body[0] + body[2]) / 2, y + ch / 2), 0.0, body, res, tx, y + ch / 2, "l", icon=icons[i] or number_icon(i))
            it.badge = (x + pad + bs / 2, y + ch / 2, bs / 2) if glass else (L + 28, y + ch / 2, 28.0)
            items.append(it)
    routes, pairs = [], []
    for i in range(n - 1):
        a, b = items[i].body, items[i + 1].body
        if variant == "cards":
            routes.append([(items[i].badge[0], items[i].badge[1]), (items[i + 1].badge[0], items[i + 1].badge[1])])
        else:
            ca, cb = items[i].pt, items[i + 1].pt
            pa, pb = _edge_point(a, cb), _edge_point(b, ca)
            d = math.hypot(pb[0] - pa[0], pb[1] - pa[1]) or 1.0
            ux, uy = (pb[0] - pa[0]) / d, (pb[1] - pa[1]) / d
            routes.append([(pa[0] + ux * 10, pa[1] + uy * 10), (pb[0] - ux * 10, pb[1] - uy * 10)])
        pairs.append((i, i + 1))
    return Layout(variant, items, routes, pairs, [None] * len(pairs), box)


def _glass(F, fr, feat, order, labels, icons, box, boost):
    lay = _chip_grid(F, fr, order, labels, icons, box, boost, "glass")
    if lay is None:
        return None
    obstacles = [_inflate(it.body, 4.0) for it in lay.items if it.body]
    labs = _edge_labels(F, feat, order, lay.pairs, lay.routes, obstacles, box, 26.0 * min(fr.type_scale, 1.15)) if feat["edge_labels"] else lay.labels
    if labs is None:
        return None
    lay.labels = labs
    return lay


def _cards(F, fr, feat, order, labels, icons, box, boost):
    if fr.landscape or feat["edge_labels"]:
        return None
    return _chip_grid(F, fr, order, labels, icons, box, boost, "cards")


def _line_route(a: Rect, b: Rect, inset: float = 8.0) -> List[Pt]:
    ca, cb = ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2), ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    pa, pb = _edge_point(a, cb), _edge_point(b, ca)
    d = math.hypot(pb[0] - pa[0], pb[1] - pa[1]) or 1.0
    ux, uy = (pb[0] - pa[0]) / d, (pb[1] - pa[1]) / d
    return [(pa[0] + ux * inset, pa[1] + uy * inset), (pb[0] - ux * (inset + 6), pb[1] - uy * (inset + 6))]


def _radial_tall(F: _F, fr, feat, order, labels, icons, box: Rect, boost: float) -> Optional[Layout]:
    """Tall and square frames: a star is a hub on top with its spokes fanning to a two-column grid; a loop is a racetrack (a triangle for three)."""
    L, top, R, bot = box
    n = len(order)
    topo = feat["topology"]
    ts = fr.type_scale
    loop = topo == "loop"
    if loop:
        nxt = {a: b for a, b, _ in feat["edges"]}
        if any(nxt.get(order[k]) != order[(k + 1) % n] for k in range(n)):
            return None
        hub, sat = None, list(range(n))
    else:
        hub_id = feat["order"][0] if topo == "star_out" else feat["order"][-1]
        hub = order.index(hub_id)
        sat = [i for i in range(n) if i != hub]
    m = len(sat)
    pad, bs, gapx = 20.0, 52.0, 40.0
    cw = (R - L - gapx) / 2
    fits = []
    for i in sat:
        res = F.block(labels[i], cw - 2 * pad - bs - 10, 112.0, 44.0 * ts * boost, "radial", 34.0)
        if res is None:
            return None
        fits.append(res)
    chh = max(150.0 if loop else 124.0, max(r_.height for r_ in fits) + 2 * pad)
    rects: Dict[int, Rect] = {}
    hub_rect: Optional[Rect] = None
    hub_fit = None
    if hub is not None:
        hw = min(R - L, 640.0)
        hub_fit = F.block(labels[hub], hw - 48.0, 150.0, 54.0 * ts * boost, "radial_hub", 34.0)
        if hub_fit is None:
            return None
        hh = hub_fit.height + 56.0
        rows = math.ceil(m / 2)
        vgap = 56.0 if rows <= 2 else 34.0
        spoke = 90.0 if rows <= 2 else 64.0
        total = hh + spoke + rows * chh + (rows - 1) * vgap
        if total > bot - top:
            # R514 (docs/SCENE_OVERFLOW_R514.md): six spokes in a 4:5 frame missed by a few px and the scene fell back to the old diagram, which crammed six cards into one row
            # ('1Amazon', 'Mi-cr-os-oft'). Only here, where this variant used to give up: the cards shrink to their words (never under the badge), the gaps and the spoke get shorter.
            chh = max(bs + 2 * pad - 4.0, max(r_.height for r_ in fits) + 2 * pad - 8.0)
            vgap, spoke = 26.0, 52.0
            total = hh + spoke + rows * chh + (rows - 1) * vgap
            if total > bot - top:
                return None
        extra = min(bot - top - total, 260.0)
        spoke += extra * 0.45
        vgap += extra * 0.55 / max(1, rows - 1)
        total = hh + spoke + rows * chh + (rows - 1) * vgap
        y0 = (top + bot) / 2 - total / 2
        cx = (L + R) / 2
        hub_rect = (cx - hw / 2, y0, cx + hw / 2, y0 + hh)
        ys = y0 + hh + spoke
        for k, i in enumerate(sat):
            row, col = divmod(k, 2)
            last_single = row == rows - 1 and m % 2 == 1
            x = cx - cw / 2 if last_single else (L + col * (cw + gapx))
            rects[i] = (x, ys + row * (chh + vgap), x + cw, ys + row * (chh + vgap) + chh)
    else:
        if n == 3:
            ch3 = chh
            h_tot = 2 * ch3 + 150.0
            if h_tot > bot - top:
                return None
            y0 = (top + bot) / 2 - h_tot / 2
            cx = (L + R) / 2
            rects[0] = (cx - cw / 2, y0, cx + cw / 2, y0 + ch3)
            rects[1] = (R - cw, y0 + ch3 + 150.0, R, y0 + 2 * ch3 + 150.0)
            rects[2] = (L, y0 + ch3 + 150.0, L + cw, y0 + 2 * ch3 + 150.0)
        else:
            rows = math.ceil(n / 2)
            vgap = max(54.0, min(200.0, (bot - top - rows * chh) / max(1, rows - 1) * 0.8))
            total = rows * chh + (rows - 1) * vgap
            if total > bot - top + 1:
                return None
            y0 = (top + bot) / 2 - total / 2
            for k in range(n):   # clockwise: along the top to the right, down the right column, back along the bottom, up the left column
                if k == 0:
                    col, row = 0, 0
                elif k <= rows:
                    col, row = 1, k - 1
                else:
                    col, row = 0, 2 * rows - k
                rects[k] = (L + col * (cw + gapx), y0 + row * (chh + vgap), L + col * (cw + gapx) + cw, y0 + row * (chh + vgap) + chh)
    items: List[Optional[Item]] = [None] * n
    for k, i in enumerate(sat):
        rc = rects[i]
        c = ((rc[0] + rc[2]) / 2, (rc[1] + rc[3]) / 2)
        items[i] = Item(i, order[i], labels[i], c, 0.0, rc, fits[k], rc[0] + pad + bs + 10, c[1], "l", icon=icons[i] or number_icon(i), badge=(rc[0] + pad + bs / 2, c[1], bs / 2))
    if hub is not None:
        items[hub] = Item(hub, order[hub], labels[hub], ((hub_rect[0] + hub_rect[2]) / 2, (hub_rect[1] + hub_rect[3]) / 2), 0.0, hub_rect, hub_fit, (hub_rect[0] + hub_rect[2]) / 2, (hub_rect[1] + hub_rect[3]) / 2, "c", extra={"hub": True})
    its: List[Item] = [it for it in items if it is not None]
    routes, pairs = [], []
    if loop:
        for k in range(n):
            routes.append(_line_route(its[k].body, its[(k + 1) % n].body))
            pairs.append((k, (k + 1) % n))
    else:
        for i in sat:
            src, dst = (hub, i) if topo == "star_out" else (i, hub)
            a, b = its[src].body, its[dst].body
            cx_h = (hub_rect[0] + hub_rect[2]) / 2
            ci = (its[i].body[0] + its[i].body[2]) / 2
            hp = (cx_h + (ci - cx_h) * 0.3, hub_rect[3] + 6.0)
            cp = (ci, its[i].body[1] - 14.0)
            midy = (hp[1] + cp[1]) / 2
            pts = [_hermite(hp, cp, (0.0, (cp[1] - hp[1]) * 1.2), (0.0, (cp[1] - hp[1]) * 1.2), 24)][0]
            others = [_inflate(its[j].body, 4.0) for j in sat if j != i]
            if any(_hits(pts, r_) for r_ in others):
                # R514: a spoke to a card of the second or third row ran across the cards above it (the glass shows it through). It now leaves the card on its inner side and runs up
                # the gutter between the two columns to the hub: never over a card.
                b = its[i].body
                left_col = (b[0] + b[2]) / 2 < cx_h
                gx = cx_h + (-8.0 if left_col else 8.0)
                y_c = (b[1] + b[3]) / 2
                x_end = b[2] + 4.0 if left_col else b[0] - 4.0          # just outside the card's inner side
                y0_ = hub_rect[3] + 6.0
                rr = min(10.0, abs(gx - x_end))
                sg = -1.0 if left_col else 1.0
                pts = [(gx, y0_ + (y_c - rr - y0_) * k / 16) for k in range(17)]
                pts += [(gx + sg * rr * (1 - math.cos(math.pi / 2 * k / 4)), y_c - rr + rr * math.sin(math.pi / 2 * k / 4)) for k in range(1, 5)]
                pts += [(x_end, y_c)] if abs(x_end - pts[-1][0]) > 0.5 else []
            routes.append(pts if topo == "star_out" else pts[::-1])
            pairs.append((src, dst))
    obstacles = [_inflate(it.body, 4.0) for it in its if it.body]
    labs = _edge_labels(F, feat, order, pairs, routes, obstacles, box, 26.0 * min(ts, 1.15)) if feat["edge_labels"] else [None] * len(pairs)
    if labs is None:
        return None
    lay = Layout("radial", its, routes, pairs, labs, box)
    lay.deco = {"loop": loop, "centre": ((L + R) / 2, (top + bot) / 2), "rx": 0.0, "ry": 0.0, "hub": hub}
    return lay


def _radial(F: _F, fr, feat, order, labels, icons, box: Rect, boost: float) -> Optional[Layout]:
    if not fr.landscape:
        return _radial_tall(F, fr, feat, order, labels, icons, box, boost)
    L, top, R, bot = box
    n = len(order)
    topo = feat["topology"]
    loop = topo == "loop"
    ts = fr.type_scale
    ids = feat["ids"]
    if loop:   # the legacy reveal order must go round the loop, edge by edge
        nxt = {a: b for a, b, _ in feat["edges"]}
        if any(nxt.get(order[k]) != order[(k + 1) % n] for k in range(n)):
            return None
        sat = list(range(n))
        hub = None
    else:
        hub_id = feat["order"][0] if topo == "star_out" else feat["order"][-1]
        hub = order.index(hub_id)
        sat = [i for i in range(n) if i != hub]
    m = len(sat)
    cx, cy = (L + R) / 2, (top + bot) / 2
    pad = 18.0
    for cw in ((520.0, 450.0, 380.0, 320.0, 270.0) if fr.landscape else (460.0, 400.0, 340.0)):
        has_badge = any(ic and not ic.startswith("#") for ic in icons) or True
        bs = 48.0
        fits = []
        ok = True
        for i in sat:
            res = F.block(labels[i], cw - 2 * pad - bs - 10, 190.0, 46.0 * boost * (1.0 if fr.landscape else 1.1), "radial")
            if res is None:
                ok = False
                break
            fits.append(res)
        if not ok:
            continue
        chh = max(96.0, max(r_.height for r_ in fits) + 2 * pad)
        chh = max(chh, bs + 2 * pad - 8)
        hub_fit = None
        hub_rect: Optional[Rect] = None
        if hub is not None:
            hw = min(cw * 1.1, 400.0)
            hub_fit = F.block(labels[hub], hw - 40.0, 190.0, 58.0 * boost * (1.0 if fr.landscape else 1.1), "radial_hub")
            if hub_fit is None:
                continue
            hh = hub_fit.height + 50.0
            hub_rect = (cx - hw / 2, cy - hh / 2, cx + hw / 2, cy + hh / 2)
        rx = (R - L) / 2 - cw / 2 - 4
        ry = (bot - top) / 2 - chh / 2 - 4
        start = -90.0 if m % 2 == 1 else -90.0 + 180.0 / m
        angs = [math.radians(start + 360.0 * k / m) for k in range(m)]
        rects = [(cx + rx * math.cos(a) - cw / 2, cy + ry * math.sin(a) - chh / 2, cx + rx * math.cos(a) + cw / 2, cy + ry * math.sin(a) + chh / 2) for a in angs]
        clash = any(text_fit.overlaps(rects[a], rects[b], gap=16.0) for a in range(m) for b in range(a + 1, m))
        if hub_rect is not None:
            clash = clash or any(text_fit.overlaps(rc, _inflate(hub_rect, 40.0)) for rc in rects)
        if clash:
            continue
        items: List[Optional[Item]] = [None] * n
        for k, i in enumerate(sat):
            rc = rects[k]
            c = ((rc[0] + rc[2]) / 2, (rc[1] + rc[3]) / 2)
            items[i] = Item(i, order[i], labels[i], c, 0.0, rc, fits[k], c[0] + (bs + 10) / 2, c[1], "c", icon=icons[i] or number_icon(i), badge=(rc[0] + pad + bs / 2, c[1], bs / 2))
        if hub is not None:
            items[hub] = Item(hub, order[hub], labels[hub], (cx, cy), 0.0, hub_rect, hub_fit, cx, cy, "c", icon="", extra={"hub": True})
        its: List[Item] = [it for it in items if it is not None]
        routes, pairs = [], []
        if loop:
            acc_a = angs
            for k in range(m):
                a0, a1 = acc_a[k], acc_a[(k + 1) % m] + (2 * math.pi if k == m - 1 else 0.0)
                pts = [(cx + rx * math.cos(a0 + (a1 - a0) * s / 60), cy + ry * math.sin(a0 + (a1 - a0) * s / 60)) for s in range(61)]
                ra, rb = _inflate(rects[k], 6.0), _inflate(rects[(k + 1) % m], 10.0)
                pts = [p for p in pts if not (ra[0] < p[0] < ra[2] and ra[1] < p[1] < ra[3]) and not (rb[0] < p[0] < rb[2] and rb[1] < p[1] < rb[3])]
                if len(pts) < 2:
                    return None
                routes.append(pts)
                pairs.append((k, (k + 1) % m))
        else:
            for k, i in enumerate(sat):
                src, dst = (hub, i) if topo == "star_out" else (i, hub)
                a, b = its[src].body, its[dst].body
                pa, pb = _edge_point(a, its[dst].pt), _edge_point(b, its[src].pt)
                d = math.hypot(pb[0] - pa[0], pb[1] - pa[1]) or 1.0
                ux, uy = (pb[0] - pa[0]) / d, (pb[1] - pa[1]) / d
                p0, p1 = (pa[0] + ux * 8, pa[1] + uy * 8), (pb[0] - ux * 12, pb[1] - uy * 12)
                nx, ny = -uy, ux
                bend = 0.10 * d
                ctrl = ((p0[0] + p1[0]) / 2 + nx * bend, (p0[1] + p1[1]) / 2 + ny * bend)
                routes.append([((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * ctrl[0] + t ** 2 * p1[0], (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * ctrl[1] + t ** 2 * p1[1]) for t in [s / 30 for s in range(31)]])
                pairs.append((src, dst))
        obstacles = [_inflate(it.body, 4.0) for it in its if it.body]
        labs = _edge_labels(F, feat, order, pairs, routes, obstacles, box, 26.0 * min(ts, 1.15)) if feat["edge_labels"] else [None] * len(pairs)
        if labs is None:
            continue
        lay = Layout("radial", its, routes, pairs, labs, box)
        lay.deco = {"loop": loop, "centre": (cx, cy), "rx": rx, "ry": ry, "hub": hub}
        return lay
    return None


LAYOUTS = {"journey": _journey, "ribbon": _ribbon, "stairs": _stairs, "radial": _radial, "cards": _cards, "glass": _glass}


# ----------------------------------------------------------------------------- the plan (cached)
_PLANS: Dict[Any, Optional[Layout]] = {}


def title_bottom(cv: Canvas, props: Dict[str, Any], ctx: SceneCtx) -> float:
    """The y below the title block, as style_kit.title_block returns it, without drawing anything."""
    text = str(props.get("title", "")).strip()
    fr = ctx.frame
    left, right = lr(fr)
    if not text:
        return float(ctx.top + 20)
    if fr.landscape:
        return 104.0 + 26 + 9 + 34
    size, lines = fit_lines(cv, text, "bold", right - left, 2, HEAD_SIZE * fr.type_scale, 46, lh=1.12)
    head_y = fr.margin_top + HEAD_SIZE * fr.type_scale * 0.95
    return head_y + (len(lines) - 1) * size * 1.12 + 26 + 9 + 34


def content_box(fr, ctx: SceneCtx, y_title: float) -> Rect:
    L, R = lr(fr)
    sb = overlays.safe_box(fr, ctx.captions)
    top, bot = area(ctx, y_title + 6)
    return float(L), float(top), float(min(R, sb[2])), float(bot)


def style_of(props: Dict[str, Any]) -> str:
    st = (props.get("flow_v2") or {}).get("st") if isinstance(props.get("flow_v2"), dict) else None
    return st if st in PALETTES else "documentary"


def build(cv: Canvas, props: Dict[str, Any], fr, box: Rect, candidates: Optional[Sequence[str]] = None) -> Optional[Layout]:
    """The layout of the first candidate variant whose text fits whole (the plan of a scene: pure, no drawing). None: today's diagram."""
    from .flow_scenes import _model

    feat = flow_pick.features(props)
    if feat is None:
        return None
    nodes, by_id, layer, n_layers, order, edges = _model(props)
    if len(order) != feat["n"]:
        return None
    if feat["topology"] == "chain" and order != feat["order"]:
        return None
    style = style_of(props)
    cands = list(candidates) if candidates is not None else flow_pick.candidates(feat, fr.aspect, style)
    labels = [feat["labels"][feat["ids"].index(i)] for i in order]
    onodes = [by_id[i] for i in order]
    boost = SIZE_BOOST[style]
    first_degraded: Optional[Layout] = None
    from .flow_scenes import diagram_ordered

    ordered = diagram_ordered(props)   # R525: a hub's spokes and the parts of a stack are never numbered
    for v in cands:
        F = _F(cv)
        icons = _icons(props, labels, onodes, numbered_ok=v != "ribbon" or not fr.landscape, ordered=ordered)
        lay = LAYOUTS[v](F, fr, feat, order, labels, icons, box, boost)
        if lay is None:
            continue
        rects = lay.text_rects()
        if any(text_fit.overlaps(rects[a], rects[b]) for a in range(len(rects)) for b in range(a + 1, len(rects))):
            continue   # R514: two labels drawn over each other (long words on a 16:9 journey): this variant is not used, the next one (or the old diagram, itself guarded) is
        lay.degraded = list(F.degraded)
        if not lay.degraded:
            return lay
        first_degraded = first_degraded or lay
    return first_degraded


def plan_for(cv: Canvas, props: Dict[str, Any], fr, box: Rect, candidates: Optional[Sequence[str]] = None) -> Optional[Layout]:
    key = (json.dumps([props.get("nodes"), props.get("edges"), props.get("style"), (props.get("flow_v2") or {}).get("st")], sort_keys=True, default=str), fr.aspect, tuple(round(v) for v in box), cv.ss, tuple(candidates or ()))
    if key not in _PLANS:
        if len(_PLANS) > 48:
            _PLANS.clear()
        _PLANS[key] = build(cv, props, fr, box, candidates)
    return _PLANS[key]


# ----------------------------------------------------------------------------- drawing
@dataclass
class _S:
    cv: Canvas
    th: Theme
    pal: Pal
    lt: float
    dur: float
    times: List[float]
    calm: bool
    fr: Any
    lay: Layout

    def appear(self, i: int) -> Tuple[float, float, float]:
        """(alpha, scale, rise) of item i."""
        t0 = self.times[i]
        if self.calm:
            return ease_out_cubic(progress(self.lt, t0, 0.55)), 1.0, 0.0
        e = ease_out_back(progress(self.lt, t0, 0.6), 1.5)
        return ease_out_cubic(progress(self.lt, t0, 0.35)), 0.88 + 0.12 * e, (1.0 - min(1.0, e)) * 16.0

    def dim(self, i: int) -> float:
        if i + 1 >= len(self.times):
            return 0.0
        return ease_in_out_cubic(progress(self.lt, self.times[i + 1], 0.5))

    def foc(self, i: int) -> float:
        return focus(self.times, self.lt, i)

    def text_alpha(self, i: int, a: float) -> float:
        return a * (1.0 - (1.0 - DIM_FLOOR) * self.dim(i))

    def edge(self, k: int) -> Tuple[float, float]:
        """(draw progress 0..1, alpha) of connector k: it draws on towards the node it leads to; calm: it fades in with that node."""
        s, d = self.lay.pairs[k]
        t_src, t_dst = self.times[min(s, len(self.times) - 1)], self.times[min(d, len(self.times) - 1)]
        if d < s:   # the closing edge of a loop: after the last node
            t_src, t_dst = self.times[s], self.times[s] + 0.8
        if self.calm:
            return 1.0, ease_out_cubic(progress(self.lt, t_dst - 0.1, 0.55))
        lead = max(0.25, min(0.7, t_dst - t_src - 0.1))
        start = max(t_src + 0.1, t_dst - lead)
        return ease_in_out_cubic(progress(self.lt, start, max(0.2, t_dst + 0.05 - start))), 1.0


def _shade(c1, c2, ink, k: float):
    """The fill of a previous node: moved towards the extreme its ink reads best on (so the ink only gains contrast), in four steps (the sprites are cached)."""
    k = round(_clamp(k, 0.0, 1.0) * 4) / 4
    tgt = (12, 14, 26) if ink[0] > 128 else (252, 252, 252)
    return mix(c1, tgt, 0.34 * k), mix(c2, tgt, 0.34 * k)


def _ink_for_dim(pal: Pal, k: float):
    return pal.ink


def _draw_text(S: _S, it: Item, a: float, color=None, rise: float = 0.0) -> None:
    if it.text is None or a <= 0.01:
        return
    col = with_alpha(color if color is not None else S.th.text, a)
    ax = "mm" if it.align == "c" else "lm" if it.align == "l" else "rm"
    draw_lines(S.cv, it.tx, it.ty + rise, it.text.lines, "semibold", it.text.size, col, anchor=ax, lh=1.16)


def _marker(S: _S, it: Item, cx: float, cy: float, r: float, name: str, a: float, sc: float, f: float, dim: float) -> None:
    cv, pal = S.cv, S.pal
    if a <= 0.01:
        return
    if f > 0.01 and not S.calm:
        pulse = 1.0 + 0.16 * (0.5 + 0.5 * math.sin(S.lt * 2.6))
        cv.ellipse(cx, cy, r * 1.55 * pulse * sc, r * 1.55 * pulse * sc, fill=with_alpha(pal.c1, 0.16 * f * a))
    if f > 0.01:
        cv.ellipse(cx, cy, r * 1.3 * sc, r * 1.3 * sc, fill=with_alpha(pal.c1, 0.22 * f * a))
    ring = (255, 255, 255) if pal.dark else (255, 255, 255)
    cv.ellipse(cx, cy, (r + 5) * sc, (r + 5) * sc, fill=with_alpha(ring, 0.92 * a))
    c1, c2 = _shade(pal.c1, pal.c2, pal.ink, dim)
    if name == NO_BADGE:   # R525: no order and no icon: a small plain dot, no number
        cv.ellipse(cx, cy, r * 0.45 * sc, r * 0.45 * sc, fill=c1 + (int(255 * a),))
        return
    paste_sprite(cv, sprite(cv, 2 * r, 2 * r, r, c1, c2), cx, cy, sc, a)
    icon(cv, cx, cy, name, r * 1.0, with_alpha(pal.ink, a), sc)


def _gradient_stroke(cv: Canvas, pts: Sequence[Pt], c1, c2, w: float, a: float, t0: float = 0.0, t1: float = 1.0) -> None:
    n = len(pts) - 1
    for i in range(n):
        col = mix(c1, c2, t0 + (t1 - t0) * i / max(1, n - 1))
        cv.line([pts[i], pts[i + 1]], col + (int(255 * a),), w)


def _dashes(pts: Sequence[Pt], acc: Sequence[float], dash: float = 12.0, gap: float = 14.0) -> List[List[Pt]]:
    out, s = [], 0.0
    total = acc[-1]
    while s < total:
        e = min(total, s + dash)
        out.append(_sub(pts, acc, s / total, e / total, step=6.0))
        s += dash + gap
    return out


def _chevron(cv: Canvas, x: float, y: float, ang: float, size: float, col) -> None:
    tip = (x + math.cos(ang) * size * 0.6, y + math.sin(ang) * size * 0.6)
    base = (x - math.cos(ang) * size * 0.5, y - math.sin(ang) * size * 0.5)
    nx, ny = -math.sin(ang), math.cos(ang)
    cv.polygon([tip, (base[0] + nx * size * 0.55, base[1] + ny * size * 0.55), (base[0] - nx * size * 0.55, base[1] - ny * size * 0.55)], col)


def _edge_label(S: _S, k: int, a: float) -> None:
    lab = S.lay.labels[k]
    if lab is None or a <= 0.02:
        return
    pal, th = S.pal, S.th
    w, h = lab.rect[2] - lab.rect[0], lab.rect[3] - lab.rect[1]
    paste_sprite(S.cv, sprite(S.cv, w, h, min(h / 2, 28), pal.surface_hi if not pal.dark else (24, 22, 56, 255), border=pal.c1, border2=pal.c2, bw=2), lab.cx, lab.cy, 1.0, a)
    draw_lines(S.cv, lab.cx, lab.cy, lab.lines, "bold", lab.size, with_alpha(th.text, a), anchor="mm", lh=1.15)


def _connector(S: _S, k: int, width: float = 7.0, dashed_ghost: bool = True, chevron: bool = True, head: bool = True) -> None:
    cv, pal, lay = S.cv, S.pal, S.lay
    pts = lay.routes[k]
    acc = _cum(pts)
    if acc[-1] < 4:
        return
    n = max(1, len(lay.pairs))
    p, a = S.edge(k)
    s, d = lay.pairs[k]
    if dashed_ghost and not S.calm:
        for seg in _dashes(pts, acc):
            if len(seg) >= 2:
                cv.line(seg, with_alpha(pal.track[:3], 0.55) if len(pal.track) == 4 else pal.track, 3, round_caps=True)
    if p <= 0.003 or a <= 0.01:
        return
    u_end = p
    sub = _sub(pts, acc, 0.0, u_end)
    g0, g1 = k / n, (k + 1) / n
    _gradient_stroke(cv, sub, pal.c1, pal.c2, width, a, g0, g1)
    if head and 0.01 < p < 0.999 and not S.calm:
        x, y, _ = _at(pts, acc, p)
        cv.ellipse(x, y, 17, 17, fill=with_alpha(pal.dot, 0.2))
        cv.ellipse(x, y, 9, 9, fill=with_alpha(pal.dot, 0.95))
    if chevron and p >= 0.999:
        x, y, ang = _at(pts, acc, 0.74)
        _chevron(cv, x, y, ang, 22.0, pal.c2 + (int(255 * a),))
    if p >= 0.999 or S.calm:
        _edge_label(S, k, a if S.calm else ease_out_cubic(progress(S.lt, S.times[min(d, len(S.times) - 1)] - 0.05, 0.4)))


def _glow(S: _S) -> None:
    ws = [S.foc(i) * (S.appear(i)[0]) for i in range(len(S.lay.items))]
    tot = sum(ws)
    if tot <= 0.01:
        return
    cx = sum(w * it.pt[0] for w, it in zip(ws, S.lay.items)) / tot
    cy = sum(w * it.pt[1] for w, it in zip(ws, S.lay.items)) / tot
    glow_blob(S.cv, cx, cy, 760.0, S.pal.c1, 0.16 if S.pal.dark else 0.10)


def _card(S: _S, rect: Rect, a: float, sc: float, rise: float, f: float, accent_bar: bool, r: float = 26.0) -> None:
    cv, pal, th = S.cv, S.pal, S.th
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 + rise
    soft_shadow(cv, cx - w / 2 * sc, cy - h / 2 * sc, w * sc, h * sc, r, th.shadow_alpha * a * 0.8, blur=26, dy=14)
    if f > 0.01:
        soft_shadow(cv, cx - w / 2 * sc, cy - h / 2 * sc, w * sc, h * sc, r, 0.36 * f * a, pal.c1, blur=32, dy=4)
    paste_sprite(cv, sprite(cv, w, h, r, pal.surface, border=pal.border, bw=2), cx, cy, sc, a)
    if f > 0.01 and accent_bar:
        paste_sprite(cv, sprite(cv, w, h, r, (*pal.c1, 30), (*pal.c2, 30), pal.c1, pal.c2, 3), cx, cy, sc, a * f)


# ---- the six drawers
def _d_journey(S: _S) -> None:
    lay, cv = S.lay, S.cv
    for rt in lay.routes:   # the road: a wide soft band under the whole route, so the path reads before it is told
        cv.line(rt, with_alpha(S.pal.track, 0.8), 26)
    for k in range(len(lay.pairs)):
        _connector(S, k, width=10.0)
    for it in lay.items:
        a, sc, rise = S.appear(it.i)
        f, dim = S.foc(it.i), S.dim(it.i)
        x, y = it.pt
        if a <= 0.01:
            if not S.calm:
                cv.ellipse(x, y, 7, 7, fill=with_alpha(S.pal.track[:3], 0.7))
            continue
        _marker(S, it, x, y + rise, it.r, it.icon, a, sc, f, dim)
        ta = ease_out_cubic(progress(S.lt, S.times[it.i] + 0.06, 0.4)) if not S.calm else a
        _draw_text(S, it, S.text_alpha(it.i, ta), rise=rise * 0.6)
        if f > 0.02 and it.text is not None and it.text.lines:   # the stop being told: a short accent line under its name
            w, h = it.text.width, it.text.height
            x0 = it.tx - w / 2 if it.align == "c" else it.tx
            cv.rrect(x0, it.ty + h / 2 + 8, min(w, 160.0) * f, 5, 2.5, fill=with_alpha(S.pal.c1, ta))


def _d_ribbon(S: _S) -> None:
    lay, cv, pal, th = S.lay, S.cv, S.pal, S.th
    line = lay.deco["line"]
    horiz = line[0][1] == line[1][1]
    # the ribbon: a faint track, then the part that has been told in the gradient
    cv.line(line, pal.track, 12)
    last = max((i for i in range(len(lay.items)) if S.times[i] <= S.lt), default=-1)
    if last >= 0:
        for k in range(len(lay.pairs)):
            _connector(S, k, width=12.0, dashed_ghost=False, chevron=False, head=True)
        x0, y0 = line[0] if last == 0 else lay.items[0].pt
        a0, _, _ = S.appear(0)
        if horiz:
            _gradient_stroke(cv, [line[0], lay.items[0].pt], pal.c1, pal.c1, 12.0, a0)
        else:
            _gradient_stroke(cv, [line[0], lay.items[0].pt], pal.c1, pal.c1, 12.0, a0)
    for it in lay.items:
        a, sc, rise = S.appear(it.i)
        f, dim = S.foc(it.i), S.dim(it.i)
        if a <= 0.01:
            continue
        x, y = it.pt
        if horiz and it.body is not None:
            up = it.extra.get("up")
            by = it.body[3] if up else it.body[1]
            stem_p = ease_out_cubic(progress(S.lt, S.times[it.i], 0.4)) if not S.calm else 1.0
            cv.line([(x, y), (x, y + (by - y) * stem_p)], with_alpha(pal.c1, 0.85 * a), 4)
            _card(S, it.body, a, sc, rise * (1 if up else -1) * 0.4, f, True, r=22.0)
            cv.ellipse(x, y, 20 * sc, 20 * sc, fill=with_alpha((255, 255, 255), 0.9 * a))
            cv.ellipse(x, y, 13 * sc, 13 * sc, fill=pal.c1 + (int(255 * a),))
            if f > 0.01 and not S.calm:
                cv.ellipse(x, y, 30 * (1 + 0.1 * math.sin(S.lt * 2.6)), 30 * (1 + 0.1 * math.sin(S.lt * 2.6)), fill=with_alpha(pal.c1, 0.18 * f * a))
            if it.kicker:
                d, sz, kx, ky = it.kicker
                cv.text(kx, ky, d, "bold", sz, with_alpha(pal.accent_text, S.text_alpha(it.i, a)), anchor="mm")
            if it.badge:
                bx, by2, br = it.badge
                paste_sprite(cv, sprite(cv, 2 * br, 2 * br, br, pal.c1, pal.c2), bx, by2, sc, a)
                icon(cv, bx, by2, it.icon, br * 1.0, with_alpha(pal.ink, a), sc)
            _draw_text(S, it, S.text_alpha(it.i, a))
        else:
            _marker(S, it, x, y + rise, it.r, it.icon, a, sc, f, dim)
            if it.kicker:
                d, sz, kx, ky = it.kicker
                cv.text(kx, ky, d, "bold", sz, with_alpha(pal.accent_text, S.text_alpha(it.i, a)), anchor="lm")
            _draw_text(S, it, S.text_alpha(it.i, a), rise=rise * 0.5)


def _d_stairs(S: _S) -> None:
    lay, cv, pal, th = S.lay, S.cv, S.pal, S.th
    n = len(lay.items)
    land = S.fr.landscape
    for it in lay.items:
        a, sc, rise = S.appear(it.i)
        if a <= 0.01:
            continue
        f, dim = S.foc(it.i), S.dim(it.i)
        x0, y0, x1, y1 = it.body
        t = it.i / max(1, n - 1)
        c1, c2 = _shade(mix(pal.c1, pal.c2, 0.0 + 0.55 * t * 0.0), pal.c2, pal.ink, dim)
        g1, g2 = _shade(mix(pal.c1, pal.c2, 0.25 * t), mix(pal.c1, pal.c2, 0.25 * t + 0.75), pal.ink, dim)
        w, h = x1 - x0, y1 - y0
        grow = 1.0 if S.calm else ease_out_back(progress(S.lt, S.times[it.i], 0.7), 1.1)
        if land:
            hh = max(8.0, h * min(1.0, grow))
            rect = (x0, y1 - hh, x1, y1)
        else:
            ww = max(8.0, w * min(1.0, grow))
            rect = (x0, y0, x0 + ww, y1)
        rw, rh = rect[2] - rect[0], rect[3] - rect[1]
        if f > 0.01:
            soft_shadow(cv, rect[0], rect[1], rw, rh, 24, 0.36 * f * a, pal.c1, blur=30, dy=4)
        soft_shadow(cv, rect[0], rect[1], rw, rh, 24, th.shadow_alpha * a * 0.7, blur=24, dy=12)
        paste_sprite(cv, sprite(cv, rw, rh, 24, g1, g2), (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2, 1.0, a if S.calm else min(1.0, a * 1.4))
        if progress(S.lt, S.times[it.i], 0.7) > 0.7 or S.calm:
            ta = ease_out_cubic(progress(S.lt, S.times[it.i] + 0.25, 0.35)) if not S.calm else a
            bx, by, br = it.badge
            cv.ellipse(bx, by, br, br, fill=with_alpha(pal.ink, 0.2 * ta))
            icon(cv, bx, by, it.icon, br * 1.0, with_alpha(pal.ink, ta), 1.0)
            _draw_text(S, it, ta, color=pal.ink)
    cur = max((i for i in range(n) if S.times[i] <= S.lt), default=-1)
    if cur >= 0:   # the flag that climbs to the stop being narrated
        it = lay.items[cur]
        x, y = it.body[2] - 30.0 if not land else (it.body[0] + it.body[2]) / 2, it.body[1]
        if land:
            yy = y - 30.0
            prev = lay.items[cur - 1] if cur > 0 else None
            if prev is not None and not S.calm:
                q = ease_in_out_cubic(progress(S.lt, S.times[cur], 0.7))
                px, py = (prev.body[0] + prev.body[2]) / 2, prev.body[1] - 30.0
                x, yy = px + (x - px) * q, py + (yy - py) * q - math.sin(math.pi * q) * 40.0
            cv.polygon([(x - 13, yy - 16), (x + 13, yy - 16), (x, yy + 4)], pal.c2 + (255,))
            cv.ellipse(x, yy - 24, 8, 8, fill=pal.c1 + (255,))


def _d_cards(S: _S) -> None:
    lay, cv, pal = S.lay, S.cv, S.pal
    for k in range(len(lay.pairs)):
        pts = lay.routes[k]
        p, a = S.edge(k)
        if not S.calm:
            cv.line(pts, with_alpha(pal.track[:3], 0.5), 3)
        if p > 0.003 and a > 0.01:
            acc = _cum(pts)
            _gradient_stroke(cv, _sub(pts, acc, 0.0, p), pal.c1, pal.c2, 6.0, a, k / len(lay.pairs), (k + 1) / len(lay.pairs))
            if 0.01 < p < 0.999 and not S.calm:
                x, y, _ = _at(pts, acc, p)
                cv.ellipse(x, y, 16, 16, fill=with_alpha(pal.dot, 0.2))
                cv.ellipse(x, y, 8, 8, fill=with_alpha(pal.dot, 0.95))
    for it in lay.items:
        a, sc, rise = S.appear(it.i)
        if a <= 0.01:
            continue
        f, dim = S.foc(it.i), S.dim(it.i)
        _card(S, it.body, a, sc if not S.calm else 1.0, rise, f, True)
        bx, by, br = it.badge
        _marker(S, it, bx, by + rise, br, it.icon, a, sc, f, dim)
        _draw_text(S, it, S.text_alpha(it.i, a), rise=rise)


def _d_glass(S: _S) -> None:
    lay, cv, pal = S.lay, S.cv, S.pal
    for k in range(len(lay.pairs)):
        pts = lay.routes[k]
        p, a = S.edge(k)
        if p > 0.003 and a > 0.01:
            acc = _cum(pts)
            sub = _sub(pts, acc, 0.0, p)
            cv.line(sub, (*overlays.INK, int(255 * 0.75 * a)), 4)
            if p >= 0.999:
                x, y, ang = _at(pts, acc, 1.0)
                _chevron(cv, x, y, ang, 20.0, (*overlays.INK, int(255 * a)))
            elif not S.calm:
                x, y, _ = _at(pts, acc, p)
                cv.ellipse(x, y, 8, 8, fill=(*overlays.INK, 255))
            if p >= 0.999 or S.calm:
                _edge_label(S, k, a)
    for it in lay.items:
        a, sc, rise = S.appear(it.i)
        if a <= 0.01:
            continue
        f, dim = S.foc(it.i), S.dim(it.i)
        x0, y0, x1, y1 = it.body
        r = (y1 - y0) / 2 if (y1 - y0) < 110 else 30.0
        rect = (x0, y0 + rise, x1, y1 + rise)
        overlays.glass(cv, rect, a, GLASS_FILL, r=min(r, 30.0))
        if f > 0.01:   # the current chip: an accent hairline under the text and a soft glow
            glow_blob(cv, (x0 + x1) / 2, (y0 + y1) / 2 + rise, (x1 - x0) * 1.5, pal.c1, 0.10 * f * a)
            cv.rrect(x0 + 24, y1 - 7 + rise, (x1 - x0 - 48) * f, 4, 2, fill=with_alpha(pal.c2, a))
        bx, by, br = it.badge
        bx, by = bx, by + rise
        paste_sprite(cv, sprite(cv, 2 * br, 2 * br, br, *_shade(pal.c1, pal.c2, pal.ink, dim)[:2]), bx, by, sc, a)
        icon(cv, bx, by, it.icon, br * 1.0, with_alpha(pal.ink, a), sc)
        _draw_text(S, it, S.text_alpha(it.i, a), color=overlays.INK, rise=rise)


def _d_radial(S: _S) -> None:
    lay, cv, pal = S.lay, S.cv, S.pal
    loop = lay.deco["loop"]
    if loop:
        cx, cy = lay.deco["centre"]
        a = S.appear(0)[0]
        icon(cv, cx, cy, "refresh-cw", 190.0, with_alpha(pal.c1, 0.16 * a), 1.0)
    for k in range(len(lay.pairs)):
        pts = lay.routes[k]
        acc = _cum(pts)
        if acc[-1] < 4:
            continue
        p, a = S.edge(k)
        if not S.calm:
            for seg in _dashes(pts, acc, 10.0, 12.0):
                if len(seg) >= 2:
                    cv.line(seg, with_alpha(pal.track[:3], 0.5), 3)
        if p > 0.003 and a > 0.01:
            _gradient_stroke(cv, _sub(pts, acc, 0.0, p), pal.c1, pal.c2, 6.0, a, 0.0, 1.0)
            if 0.01 < p < 0.999 and not S.calm:
                x, y, _ = _at(pts, acc, p)
                cv.ellipse(x, y, 16, 16, fill=with_alpha(pal.dot, 0.2))
                cv.ellipse(x, y, 8, 8, fill=with_alpha(pal.dot, 0.95))
            if p >= 0.999:
                x, y, ang = _at(pts, acc, 1.0)
                _chevron(cv, x, y, ang, 26.0, pal.c2 + (int(255 * a),))
                s, d = lay.pairs[k]
                _edge_label(S, k, a if S.calm else ease_out_cubic(progress(S.lt, S.times[min(d, len(S.times) - 1)], 0.4)))
    for it in lay.items:
        a, sc, rise = S.appear(it.i)
        if a <= 0.01:
            continue
        f = S.foc(it.i)
        if it.extra.get("hub"):
            x0, y0, x1, y1 = it.body
            w, h = x1 - x0, y1 - y0
            cx, cy = it.pt
            if f > 0.01:
                soft_shadow(cv, cx - w / 2, cy - h / 2, w, h, h / 2, 0.4 * f * a, pal.c1, blur=34, dy=4)
            soft_shadow(cv, cx - w / 2, cy - h / 2, w, h, h / 2, S.th.shadow_alpha * a * 0.8, blur=26, dy=14)
            paste_sprite(cv, sprite(cv, w, h, h / 2, pal.c1, pal.c2), cx, cy + rise, sc, a)
            _draw_text(S, it, a, color=pal.ink, rise=rise)
        else:
            _card(S, it.body, a, sc if not S.calm else 1.0, rise, f, True, r=24.0)
            bx, by, br = it.badge
            _marker(S, it, bx, by + rise, br, it.icon, a, sc, f, S.dim(it.i))
            _draw_text(S, it, S.text_alpha(it.i, a), rise=rise)


DRAW = {"journey": _d_journey, "ribbon": _d_ribbon, "stairs": _d_stairs, "radial": _d_radial, "cards": _d_cards, "glass": _d_glass}


def palette_for(th: Theme, style: str, variant: str) -> Pal:
    dark = th.name != "paper"
    return palette(th.name, PALETTES[style][variant], tuple(th.bg_bottom), tuple(th.text), dark)


def draw(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> bool:
    """Draws the scene and returns True; False (nothing drawn) when no variant fits: the caller then draws today's diagram."""
    fr = ctx.frame
    yb = title_bottom(cv, props, ctx)
    box = content_box(fr, ctx, yb)
    lay = plan_for(cv, props, fr, box)
    if lay is None:
        return False
    from .flow_scenes import _model

    style = style_of(props)
    pal = palette_for(th, style, lay.variant)
    calm = bool((props.get("flow_v2") or {}).get("calm"))
    nodes, by_id, layer, n_layers, order, edges = _model(props)
    times = clamp_first(reveal_times(len(order), dur, props.get("cues"), first=0.12, last=0.78))
    S = _S(cv, th, pal, lt, dur, times, calm, fr, lay)
    _glow(S)
    if props.get("title"):
        title_block(cv, th, pal, str(props.get("title", "")).strip(), lt, ctx)
    DRAW[lay.variant](S)
    return True
