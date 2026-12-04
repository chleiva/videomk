"""R541 (docs/DIAGRAM_V3_R541.md): diagram v3, the renderer. Drawn ONLY for a scene whose props carry the mark `diagram_v3`, which engine/diagram_v3_plan.py writes only where the knob `diagram_v3_on` was on
when the timeline was made. Without the mark nothing here is imported: every frame of every video is what it was, byte for byte.

One visual system for every structure (the owner-approved prototype of R522 section 11):
  hero      the result, the hub or the decision: biggest, first on screen, filled in the accent
  cards     white cards on paper, frosted glass over a picture or the dark background; never boxes of equal weight
  tracks    thick (8 to 16 px) tracks that FILL from one item to the next as the narrator reaches it; the connective word (an edge label) is written on the track in the accent
  active    the item being said is lit (accent fill, glow); the ones before stay solid; the ones after are empty slots (landscape and tall alike)
  numbers   only where an order exists (a chain, a ring); a hub, a tree, a list and an icon row have none
Layouts: statement hub (`hub`), step ribbon (`ribbon`), ring (`ring`), tree (`tree`), versus, list, icon row. Frames 16:9, 4:5, 1:1 and 9:16: sizes come from the free box of the frame (ctx.box), the type from the
frame's scale, and no word is ever cut (a label that cannot fit whole at the smallest size returns False and the scene is drawn as before).

`draw_diagram(...)`, `draw_versus(...)`, `draw_list(...)`, `draw_icons(...)` -> True when drawn, False when the content does not fit this system (the caller then draws the scene the way it always did).
"""
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter

from .. import flow_pick
from ..canvas import Canvas, with_alpha
from ..easing import ease_out_cubic, progress, reveal_times
from ..theme import Theme
from .base import SceneCtx
from .style_kit import icon, mix, soft_shadow

ACC = {"indigo": ((99, 102, 241), (79, 70, 229)), "amber": ((245, 158, 11), (200, 78, 8)), "teal": ((20, 184, 166), (13, 130, 120)), "sky": ((56, 189, 248), (2, 118, 180)),
       "rose": ((251, 113, 133), (205, 24, 64))}
MAX_SPOKES, MAX_RING, MAX_RIBBON = 7, 6, 6
ROW_LABEL = 34.0           # design px: the small caps row label of a versus (R544; was 26)
MIN_TEXT = 26.0            # design px: the smallest a label of this system is ever drawn (the legacy floor is 22)


# ----------------------------------------------------------------------------- the frame of one scene
def _lum(rgb) -> float:
    def f(c: float) -> float:
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2])


def _accent(props: Dict[str, Any], th: Theme) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    name = str(props.get("accent") or "").lower()
    if name in ACC:
        return ACC[name]
    ref = th.accent
    best = min(ACC, key=lambda k: sum((a - b) ** 2 for a, b in zip(ACC[k][0], ref)))
    return ACC[best]


class _F:
    """What every layout needs: the canvas, the free box, the colours of the family (paper or dark glass), the type scale."""

    def __init__(self, cv: Canvas, props: Dict[str, Any], th: Theme, ctx: SceneCtx, lt: float):
        fr = ctx.frame
        self.cv, self.ctx, self.th, self.lt = cv, ctx, th, lt
        self.W, self.H = fr.W, cv.H
        self.land = bool(fr.landscape)
        self.tall = fr.aspect == "9:16"
        self.x0, self.x1 = (140.0, fr.W - 140.0) if self.land else (float(fr.margin_x), float(fr.W - fr.margin_x))
        self.top, self.bot = float(ctx.top), float(ctx.bottom)
        self.dark = _lum(th.bg_top) < 0.25
        self.a1, self.a2 = _accent(props, th)
        self.ink = tuple(th.text)
        self.muted = (214, 220, 232) if self.dark else tuple(th.muted)
        self.acc_text = mix(self.a1, (255, 255, 255), 0.4) if self.dark else self.a2
        self.ts = float(getattr(fr, "type_scale", 1.0) or 1.0)
        cv._v3k = 1.0 if self.land else (1.28 if self.tall else 1.15)

    @property
    def ss(self) -> int:
        return self.cv.ss


def _fit(cv: Canvas, text: str, weight: str, size: float, maxw: float, lines: int = 2, mn: float = MIN_TEXT, maxh: float = 0.0) -> Optional[Tuple[float, List[str]]]:
    """The largest size (down to `mn`) at which `text` wraps into at most `lines` lines with every word whole and every line inside `maxw`; None when it cannot (never a cut word)."""
    s = size * float(getattr(cv, "_v3k", 1.0))   # the frame's type scale (tall and square frames read smaller on a phone)
    while s >= mn - 0.01:
        ls = cv.wrap(text, weight, s, maxw, break_words=False)
        if ls and len(ls) <= lines and all(cv.measure(l, weight, s) <= maxw + 0.5 for l in ls) and (not maxh or len(ls) * s * 1.15 <= maxh):
            return s, ls
        s -= 2
    return None


class _NoFit(Exception):
    """A label does not fit this layout whole: the scene is drawn the way it was before."""


def fit(cv: Canvas, text: str, weight: str, size: float, maxw: float, lines: int = 2, mn: float = MIN_TEXT, maxh: float = 0.0) -> Tuple[float, List[str]]:
    got = _fit(cv, text, weight, size, maxw, lines, mn, maxh)
    if got is None:
        raise _NoFit(text)
    return got


def text_lines(f: _F, x: float, y: float, lines: Sequence[str], weight: str, size: float, col, anchor: str = "mm", lh: float = 1.15) -> None:
    n = len(lines)
    for i, l in enumerate(lines):
        f.cv.text(x, y + (i - (n - 1) / 2) * size * lh, l, weight, size, col, anchor=anchor)


def header(f: _F, title: str, lt: float) -> float:
    """The title (bold, up to two lines, left); -> the y under it."""
    if not title:
        return f.top + 20
    size0 = 64.0 if f.land else 60.0 * min(1.0, f.ts)
    got = _fit(f.cv, title, "bold", size0, f.x1 - f.x0, 2, 40)
    if got is None:
        got = (40.0, f.cv.wrap(title, "bold", 40, f.x1 - f.x0, break_words=False)[:2])
    s, ls = got
    a = ease_out_cubic(progress(lt, 0.0, 0.5))
    y = f.top + 20
    for l in ls:
        y += s * 1.12
        f.cv.text(f.x0, y - s * 0.4, l, "bold", s, with_alpha(f.ink, a), anchor="lm")
    return y + (52 if f.land else 44)


# ----------------------------------------------------------------------------- the vocabulary: surfaces, tracks, discs
def frosted(f: _F, x: float, y: float, w: float, h: float, r: float, alpha: float = 0.16, edge: float = 0.38, shadow: float = 0.35) -> None:
    cv, ss = f.cv, f.ss
    if shadow:
        soft_shadow(cv, x, y, w, h, r, shadow, blur=30, dy=14)
    box = (max(0, int(x * ss)), max(0, int(y * ss)), min(cv.im.width, int((x + w) * ss)), min(cv.im.height, int((y + h) * ss)))
    if box[2] - box[0] < 4 or box[3] - box[1] < 4:
        return
    reg = cv.im.crop(box).filter(ImageFilter.GaussianBlur(16 * ss))
    reg = Image.blend(reg, Image.new(reg.mode, reg.size, (255,) * len(reg.getbands())), alpha)
    mk = Image.new("L", reg.size, 0)
    ImageDraw.Draw(mk).rounded_rectangle([0, 0, reg.width - 1, reg.height - 1], radius=int(r * ss), fill=255)
    cv.im.paste(reg, box[:2], mk)
    cv.rrect(x, y, w, h, r, outline=(255, 255, 255, int(255 * edge)), width=2)


def surface(f: _F, x: float, y: float, w: float, h: float, r: float, state: str) -> None:
    """state: done | active | future | hero."""
    cv = f.cv
    if state == "future":
        if f.dark:
            cv.rrect(x, y, w, h, r, fill=(255, 255, 255, 14), outline=(255, 255, 255, 60), width=2)
        else:
            cv.rrect(x, y, w, h, r, fill=(255, 255, 255, 110), outline=(214, 210, 222, 255), width=2)
        return
    if state in ("active", "hero"):
        soft_shadow(cv, x, y, w, h, r, 0.5, f.a2, blur=42, dy=0)
        soft_shadow(cv, x, y, w, h, r, 0.28, blur=30, dy=18)
        cv.rrect(x, y, w, h, r, fill=f.a2 + (255,))
        cv.rrect(x, y, w, h * 0.5, r, fill=(255, 255, 255, 22))
        return
    if f.dark:
        frosted(f, x, y, w, h, r)
    else:
        soft_shadow(cv, x, y, w, h, r, 0.16, blur=30, dy=14)
        cv.rrect(x, y, w, h, r, fill=(255, 255, 255, 255), outline=(232, 228, 238, 255), width=2)


def ink_of(f: _F, state: str):
    if state in ("active", "hero"):
        return (255, 255, 255, 255)
    if state == "future":
        return with_alpha(f.ink, 0.35)
    return tuple(f.ink) + (255,)


def disc(f: _F, x: float, y: float, r: float, name: str, state: str) -> None:
    cv = f.cv
    if state in ("active", "hero"):
        cv.ellipse(x, y, r + 24, r + 24, fill=f.a1 + (46,))
        soft_shadow(cv, x - r, y - r, 2 * r, 2 * r, r, 0.5, f.a2, blur=40, dy=0)
        cv.ellipse(x, y, r, r, fill=f.a2 + (255,))
        if name:
            icon(cv, x, y, name, r * 0.95, (255, 255, 255, 255))
    elif state == "future":
        cv.ellipse(x, y, r, r, fill=(255, 255, 255, 18 if f.dark else 120), outline=(255, 255, 255, 70) if f.dark else (214, 210, 222, 255), width=3)
    else:
        if f.dark:
            frosted(f, x - r, y - r, 2 * r, 2 * r, r, alpha=0.2)
            if name:
                icon(cv, x, y, name, r * 0.85, (255, 255, 255, 255))
        else:
            soft_shadow(cv, x - r, y - r, 2 * r, 2 * r, r, 0.2, blur=28, dy=14)
            cv.ellipse(x, y, r, r, fill=(255, 255, 255, 255), outline=mix(f.a1, (255, 255, 255), 0.6) + (255,), width=4)
            if name:
                icon(cv, x, y, name, r * 0.85, f.a2 + (255,))


def soft_line(f: _F):
    return (mix(f.a1, (255, 255, 255), 0.45) if not f.dark else (196, 200, 255)) + (255,)


def track(f: _F, pts: Sequence[Tuple[float, float]], width: float, frac: float, head: bool = True) -> None:
    """A thick track along `pts`; filled in the accent up to `frac` of its length; the pulse at the fill's head while it is still travelling."""
    cv = f.cv
    base = (255, 255, 255, 60) if f.dark else (224, 220, 230, 255)
    cv.line(list(pts), base, width)
    acc = [0.0]
    for i in range(1, len(pts)):
        acc.append(acc[-1] + math.dist(pts[i - 1], pts[i]))
    L = acc[-1] * max(0.0, min(1.0, frac))
    if L <= 0:
        return
    out = [pts[0]]
    for i in range(1, len(pts)):
        if acc[i] <= L:
            out.append(pts[i])
        else:
            t = (L - acc[i - 1]) / max(1e-6, acc[i] - acc[i - 1])
            out.append((pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * t, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * t))
            break
    for i in range(len(out) - 1):
        cv.line([out[i], out[i + 1]], mix(f.a1, f.a2, i / max(1, len(out) - 1)) + (255,), width)
    if head and frac < 0.999:
        hx, hy = out[-1]
        cv.ellipse(hx, hy, width * 1.5, width * 1.5, fill=f.a1 + (70,))
        cv.ellipse(hx, hy, width * 0.8, width * 0.8, fill=(255, 255, 255, 255))


def arrow_tip(f: _F, tip: Tuple[float, float], ang: float, size: float = 26.0, col=None) -> None:
    col = col or (f.a2 + (255,))
    f.cv.polygon([tip, (tip[0] - math.cos(ang) * size - math.sin(ang) * size * 0.55, tip[1] - math.sin(ang) * size + math.cos(ang) * size * 0.55),
                  (tip[0] - math.cos(ang) * size + math.sin(ang) * size * 0.55, tip[1] - math.sin(ang) * size - math.cos(ang) * size * 0.55)], col)


# ----------------------------------------------------------------------------- reveal: the narration's moments, hero first
class Reveal:
    """When each item appears (scene-local seconds, from the narration's cues like every scene), and the state of each at `lt`: future | active (the latest said) | done.
    `hero` (an index) is on screen from the earliest moment: the point first, its parts as they are said."""

    def __init__(self, n: int, dur: float, cues: Any, lt: float, hero: Optional[int] = None, first: float = 0.12, last: float = 0.78):
        self.lt = lt
        self.times = [float(t) for t in reveal_times(n, dur, cues, first=first, last=last)]
        self.hero = hero
        if hero is not None and self.times:
            self.times[hero] = min(self.times)   # the hero is the first thing said or shown
            if len([t for t in self.times if t <= self.times[hero]]) > 1:   # another item shares that moment: it follows the hero
                pass
        self.n = n

    def shown(self, i: int) -> bool:
        return self.lt >= self.times[i]

    def count(self, skip_hero: bool = True) -> int:
        return sum(1 for i in range(self.n) if self.shown(i) and not (skip_hero and i == self.hero))

    def latest(self) -> int:
        best, bt = -1, -1.0
        for i in range(self.n):
            if i != self.hero and self.shown(i) and self.times[i] >= bt:
                best, bt = i, self.times[i]
        return best

    def state(self, i: int) -> str:
        if i == self.hero:
            return "hero" if self.shown(i) else "future"
        if not self.shown(i):
            return "future"
        return "active" if i == self.latest() else "done"

    def grow(self, i: int, run: float = 0.45) -> float:
        """0..1: how far item i has come in since it was said (a track fills over this)."""
        return ease_out_cubic(progress(self.lt, self.times[i], run))


def _cues_in_node_order(props: Dict[str, Any], n: int) -> Any:
    c = props.get("cues")
    return c if isinstance(c, list) and len(c) >= n else None


# ----------------------------------------------------------------------------- content
def _label(n: Dict[str, Any]) -> str:
    return " ".join(str(n.get("label") or n.get("id") or "").split())


def node_icon(props: Dict[str, Any], i: int, ordered: bool) -> str:
    """The node's picture: its sure icon (the writer's word, or the icon the label's own words name); else its number WHEN an order exists; else ''."""
    from .flow_scenes import sure_icon
    from .style_kit import match_icon

    nodes = props.get("nodes") or []
    n = nodes[i] if 0 <= i < len(nodes) and isinstance(nodes[i], dict) else {}
    lab = _label(n)
    g = sure_icon(n.get("icon"), lab) if n.get("icon") else ""
    return g or match_icon(lab) or ("#%d" % (i + 1) if ordered else "")


def _graph(props: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    feat = flow_pick.features(props)
    return feat


# ----------------------------------------------------------------------------- hub (a statement and what feeds it)
def _name_card(f: _F, x: float, y: float, w: float, h: float, name: str, st: str, size: float, mono: bool) -> None:
    cv = f.cv
    surface(f, x, y, w, h, min(26.0, h * 0.28), st)
    if st == "future":
        return
    col = ink_of(f, st)
    r = h * 0.3
    left = 24.0
    if mono:
        on_dark = f.dark or st == "active"
        cv.ellipse(x + left + r, y + h / 2, r, r, fill=(255, 255, 255, 50) if on_dark else mix(f.a1, (255, 255, 255), 0.82) + (255,))
        cv.text(x + left + r, y + h / 2, name[:1].upper(), "bold", r * 1.05, col if on_dark else f.a2 + (255,), anchor="mm")
        left += 2 * r + 22
    s, ls = fit(cv, name, "bold", size, w - left - 24, 2 if h >= 110 else 1, MIN_TEXT, h - 18)
    text_lines(f, x + left, y + h / 2, ls, "bold", s, col, anchor="lm", lh=1.1)


def _claim_card(f: _F, x: float, y: float, w: float, h: float, st: str, text: str, ic: str, size: float) -> None:
    cv = f.cv
    surface(f, x, y, w, h, 38 if h > 150 else 28, st)
    if st == "future":
        return
    left = 40.0
    if ic:
        ir = min(70.0, h * 0.28)
        cv.ellipse(x + left + ir, y + h / 2, ir, ir, fill=(255, 255, 255, 45))
        icon(cv, x + left + ir, y + h / 2, ic, ir * 1.05, (255, 255, 255, 255))
        left += 2 * ir + 26
    s, ls = fit(cv, text, "bold", size, w - left - 36, 3 if h >= 200 else 2, 34, h - 30)
    text_lines(f, x + left, y + h / 2, ls, "bold", s, (255, 255, 255, 255), anchor="lm", lh=1.12)


def _hub(f: _F, props: Dict[str, Any], feat: Dict[str, Any], dur: float) -> None:
    cv, lt = f.cv, f.lt
    ids, labels, edges = feat["ids"], feat["labels"], feat["edges"]
    n = len(ids)
    order = feat["order"]
    hub_id = order[0] if feat["topology"] == "star_out" else order[-1]
    hub = ids.index(hub_id)
    spokes = [ids.index(i) for i in order if i != hub_id]
    if len(spokes) > MAX_SPOKES:
        raise _NoFit("spokes")
    rv = Reveal(n, dur, _cues_in_node_order(props, n), lt, hero=hub)
    outward = feat["topology"] == "star_out"
    top = header(f, str(props.get("title") or ""), lt)
    avail = f.bot - top - 6
    k = len(spokes)
    hero_ic = node_icon(props, hub, False)
    mono = [len(labels[i].split()) <= 2 for i in spokes]
    mono = all(mono)
    n_rev = rv.count()
    last_i = rv.latest()
    if f.land:
        gap = 16.0
        ch = max(64.0, min(120.0, (avail - gap * (k - 1)) / k))
        cw = min(580.0, (f.x1 - f.x0) * 0.34)
        tot = k * ch + (k - 1) * gap
        y0 = top + max(0.0, (avail - tot) / 2)
        bus = f.x0 + cw + 110
        hx = bus + 130
        hw, hh = f.x1 - hx, min(290.0, max(200.0, tot * 0.55))
        hy = y0 + tot / 2 - hh / 2
        size = min(46.0, ch * 0.5) * max(1.0, min(1.0, f.ts))
        ys = [y0 + j * (ch + gap) + ch / 2 for j in range(k)]
        for j, si in enumerate(spokes):
            st = rv.state(si)
            if st != "future":
                cv.line([(f.x0 + cw, ys[j]), (bus, ys[j])], (f.a2 + (255,)) if st == "active" else soft_line(f), 8)
            _name_card(f, f.x0, ys[j] - ch / 2, cw, ch, labels[si], st, size, mono)
        shown_y = [ys[j] for j, si in enumerate(spokes) if rv.shown(si)]
        if shown_y:
            cv.line([(bus, min(shown_y + [hy + hh / 2])), (bus, max(shown_y + [hy + hh / 2]))], soft_line(f), 8)
            track(f, [(bus, shown_y[-1]), (bus, hy + hh / 2), (hx - 4, hy + hh / 2)], 10, (0.35 + 0.65 * n_rev / k) if n_rev < k else 1.0)
            if outward:
                arrow_tip(f, (f.x0 + cw + 2, ys[0]), math.pi, 22)
            else:
                arrow_tip(f, (hx - 2, hy + hh / 2), 0.0, 30)
        _claim_card(f, hx, hy, hw, hh, rv.state(hub), labels[hub], hero_ic, 62)
    else:
        hw = f.x1 - f.x0
        hh = min(260.0 if f.tall else 220.0, max(150.0, avail * 0.2))
        gx = 70.0
        cw = (hw - gx) / 2
        rows = (k + 1) // 2
        gy = 30.0 if not f.tall else 40.0
        g1 = min(120.0, max(70.0, avail * 0.07))
        ch = max(84.0, min(140.0, (avail - hh - g1 - (rows - 1) * gy) / rows))
        tot = hh + g1 + rows * ch + (rows - 1) * gy
        hy = top + max(0.0, (avail - tot) / 2)
        _claim_card(f, f.x0, hy, hw, hh, rv.state(hub), labels[hub], hero_ic, 58)
        y0 = hy + hh + g1
        spine = f.W / 2 if f.land else (f.x0 + f.x1) / 2
        shown_rows = [j for j, si in enumerate(spokes) if rv.shown(si)]
        if shown_rows:
            last = max(y0 + (j // 2) * (ch + gy) + ch / 2 for j in shown_rows)
            cv.line([(spine, hy + hh), (spine, last)], soft_line(f), 8)
        size = min(44.0, ch * 0.42)
        for j, si in enumerate(spokes):
            col_, row = j % 2, j // 2
            if j == k - 1 and k % 2 == 1:   # an odd last card sits in the middle
                x = f.x0 + (hw - cw) / 2
                col_ = 0
            else:
                x = f.x0 + col_ * (cw + gx)
            y = y0 + row * (ch + gy)
            st = rv.state(si)
            if st != "future":
                ex = x + cw if (col_ == 0 and not (j == k - 1 and k % 2 == 1)) else (x if col_ == 1 else spine)
                c = (f.a2 + (255,)) if st == "active" else soft_line(f)
                if abs(ex - spine) > 1:
                    cv.line([(ex, y + ch / 2), (spine, y + ch / 2)], c, 8)
                cv.ellipse(spine, y + ch / 2, 11, 11, fill=c)
            _name_card(f, x, y, cw, ch, labels[si], st, size, mono)
        if shown_rows:
            ya = y0 + (shown_rows[-1] // 2) * (ch + gy) + ch / 2
            track(f, [(spine, ya), (spine, hy + hh + 4)], 10, (0.4 + 0.6 * n_rev / k) if n_rev < k else 1.0)
            if outward:
                arrow_tip(f, (spine, y0 - 2), math.pi / 2, 24)
            else:
                arrow_tip(f, (spine, hy + hh + 2), -math.pi / 2, 24)


# ----------------------------------------------------------------------------- step ribbon (a causal chain)
def _edge_text(feat: Dict[str, Any], a: str, b: str) -> str:
    for x, y, lab in feat["edges"]:
        if x == a and y == b:
            return lab
    return ""


def _chain_fill(rv: Reveal, k: int, n: int) -> float:
    """How much of a chain's track is filled: up to the station before the latest, then the last stretch fills as the latest is said."""
    if k < 2 or rv.latest() < 0:
        return 0.0
    return min(1.0, max(0.0, (k - 2 + rv.grow(rv.latest())) / (n - 1)))


def _ribbon(f: _F, props: Dict[str, Any], feat: Dict[str, Any], dur: float) -> None:
    cv, lt = f.cv, f.lt
    order = [feat["ids"].index(i) for i in feat["order"]]
    n = len(order)
    if n > MAX_RIBBON or n < 2:
        raise _NoFit("ribbon")
    labels = [feat["labels"][i] for i in order]
    rv = Reveal(n, dur, None, lt)
    cues = _cues_in_node_order(props, len(feat["ids"]))
    if cues:
        rv.times = [float(cues[i]) for i in order]
    top = header(f, str(props.get("title") or ""), lt)
    avail = f.bot - top - 6
    icons = [node_icon(props, i, True) for i in order]
    verbs = [_edge_text(feat, feat["ids"][order[i]], feat["ids"][order[i + 1]]) for i in range(n - 1)]
    k = rv.count(skip_hero=False)
    if f.land:
        r0 = 98.0 if n <= 5 else 84.0
        span = f.x1 - f.x0 - 2 * 160
        xs = [f.x0 + 160 + i * (span / (n - 1)) for i in range(n)]
        lw = min(380.0, span / (n - 1) - 24 if n > 1 else 380.0)
        lsize = 50.0 if n <= 4 else 42.0
        # the tallest label decides the block height
        blocks = [fit(cv, labels[i], "bold", lsize, lw, 3 if n > 4 else 2, 28) for i in range(n)]
        lh = max(len(b[1]) * b[0] * 1.15 for b in blocks)
        total = 2 * r0 + 44 + lh
        cy = top + max(0.0, (avail - total) / 2) + r0 + 20
        track(f, [(xs[0], cy), (xs[-1], cy)], 16, _chain_fill(rv, k, n), head=False)
        for i, v in enumerate(verbs):
            if not v:
                continue
            done = rv.shown(i + 1)
            vs, vl = fit(cv, v, "semibold", 40, min(300.0, span / (n - 1) - 40), 1, 26)
            cv.text((xs[i] + xs[i + 1]) / 2, cy - 54, vl[0], "semibold", vs, with_alpha(f.acc_text if done else f.muted, 1.0 if done else 0.4), anchor="mm")
        for i in range(n):
            s_ = rv.state(i)
            r = r0 * (1.22 if s_ == "active" else 1.0)
            disc(f, xs[i], cy, r, icons[i], s_)
            if s_ == "future":
                continue
            fs, ls = blocks[i]
            text_lines(f, xs[i], cy + r0 + 50 + fs * 0.55 * (len(ls) - 1) * 0.0 + (len(ls) - 1) * fs * 0.575, ls, "bold", fs * (1.08 if s_ == "active" else 1.0), ink_of(f, s_) if s_ != "active" else tuple(f.ink) + (255,))
    else:
        r0 = 92.0 if f.tall else 72.0
        x0 = f.x0 + 120
        gap = min(340.0 if f.tall else 220.0, (avail - 2 * r0 - 60) / max(1, n - 1))
        tot = gap * (n - 1)
        y0 = top + 20 + r0 + max(0.0, (avail - 2 * r0 - 40 - tot) / 2)
        track(f, [(x0, y0), (x0, y0 + tot)], 16, _chain_fill(rv, k, n), head=False)
        lw = f.x1 - x0 - r0 * 1.22 - 56
        for i in range(n):
            s_ = rv.state(i)
            r = r0 * (1.22 if s_ == "active" else 1.0)
            y = y0 + i * gap
            disc(f, x0, y, r, icons[i], s_)
            if s_ == "future":
                continue
            fs, ls = fit(cv, labels[i], "bold", (58 if s_ == "active" else 50) * min(1.0, f.ts + 0.1), lw, 2, 30)
            text_lines(f, x0 + r + 34, y, ls, "bold", fs, ink_of(f, s_) if s_ != "active" else tuple(f.ink) + (255,), anchor="lm")
            if i < n - 1 and verbs[i]:
                done = rv.shown(i + 1)
                cv.text(x0 + r0 + 34, y + gap / 2, verbs[i], "semibold", 36, with_alpha(f.acc_text if done else f.muted, 1.0 if done else 0.4), anchor="lm")


# ----------------------------------------------------------------------------- ring (a loop)
def _ring(f: _F, props: Dict[str, Any], feat: Dict[str, Any], dur: float) -> None:
    cv, lt = f.cv, f.lt
    order = [feat["ids"].index(i) for i in feat["order"]]
    n = len(order)
    if n > MAX_RING or n < 3:
        raise _NoFit("ring")
    labels = [feat["labels"][i] for i in order]
    cues = _cues_in_node_order(props, len(feat["ids"]))
    rv = Reveal(n, dur, None, lt)
    if cues:
        rv.times = [float(cues[i]) for i in order]
    top = header(f, str(props.get("title") or ""), lt)
    avail = f.bot - top - 6
    icons = [node_icon(props, i, True) for i in order]
    k = rv.count(skip_hero=False)
    cx = f.W / 2 if not f.land else f.W / 2 - 40
    if f.land:
        Ry = max(130.0, min(250.0, avail / 2 - 96))
        Rx = 380.0
    else:
        Rx = 290.0 if f.tall else 270.0
        Ry = max(220.0, min(520.0 if f.tall else 330.0, avail / 2 - 96))
    cy = top + avail / 2 + 8
    ang = [-90 + 360 * i / n for i in range(n)]
    pts = [(cx + Rx * math.cos(math.radians(a)), cy + Ry * math.sin(math.radians(a))) for a in [-90 + d for d in range(0, 361, 3)]]
    frac = min(1.0, max(0.0, (k - 1 + (rv.grow(rv.latest()) if rv.latest() >= 0 else 0)) / n)) if k else 0.0
    if k == n:
        frac = (n - 0.35) / n
    track(f, pts, 12, frac)
    for i in range(n):
        a = math.radians(ang[i] + 180 / n)
        x, y = cx + Rx * math.cos(a), cy + Ry * math.sin(a)
        tx, ty = -Rx * math.sin(a), Ry * math.cos(a)
        L = math.hypot(tx, ty)
        tx, ty = tx / L, ty / L
        col = (255, 255, 255, 235) if i < k - 1 or k == n else ((255, 255, 255, 90) if f.dark else (200, 196, 210, 255))
        cv.polygon([(x + tx * 16, y + ty * 16), (x - tx * 12 - ty * 13, y - ty * 12 + tx * 13), (x - tx * 12 + ty * 13, y - ty * 12 - tx * 13)], col)
    icy = cy if f.land else cy - Ry * 0.45
    icon(cv, cx, icy - 22, "refresh-cw", 84, with_alpha(f.acc_text, 0.9))
    cv.text(cx, icy + 52, str(props.get("loop_note") or "and again"), "semibold", 34, with_alpha(f.muted, 0.95), anchor="mm")
    for i in range(n):
        a = math.radians(ang[i])
        x, y = cx + Rx * math.cos(a), cy + Ry * math.sin(a)
        s_ = rv.state(i)
        r = 84.0 if s_ == "active" else 70.0
        disc(f, x, y, r, icons[i], s_)
        if s_ == "future":
            continue
        col = ink_of(f, s_) if s_ != "active" else tuple(f.ink) + (255,)
        side = abs(math.cos(a)) > 0.5
        sgn = 1 if math.cos(a) > 0 else -1
        if side and f.land:
            s, ls = fit(cv, labels[i], "bold", 48 if s_ == "active" else 44, min(300.0, (f.x1 - x - r - 26) if sgn > 0 else (x - r - 26 - f.x0)), 2, 30)
            text_lines(f, x + sgn * (r + 26), y, ls, "bold", s, col, anchor="lm" if sgn > 0 else "rm")
        elif side:
            s, ls = fit(cv, labels[i], "bold", 44 if s_ == "active" else 40, Rx - r - 40, 2, 30)
            text_lines(f, x - sgn * (r + 20), y, ls, "bold", s, col, anchor="rm" if sgn > 0 else "lm")
        else:
            s, ls = fit(cv, labels[i], "bold", 48 if s_ == "active" else 44, f.x1 - x - r - 30, 2, 30)
            text_lines(f, x + r + 26, y, ls, "bold", s, col, anchor="lm")


# ----------------------------------------------------------------------------- tree (branches, a decision, a hub that feeds many)
def _layers(feat: Dict[str, Any]) -> Optional[Tuple[Dict[str, int], List[List[str]]]]:
    ids, edges = feat["ids"], feat["edges"]
    depth = {i: 0 for i in ids}
    for _ in range(len(ids) + 1):
        changed = False
        for a, b, _ in edges:
            if depth[b] < depth[a] + 1:
                depth[b] = depth[a] + 1
                changed = True
        if not changed:
            break
    else:
        return None   # a cycle
    L = max(depth.values()) + 1
    cols: List[List[str]] = [[i for i in ids if depth[i] == d] for d in range(L)]
    return depth, cols


def _tree(f: _F, props: Dict[str, Any], feat: Dict[str, Any], dur: float) -> None:
    cv, lt = f.cv, f.lt
    got = _layers(feat)
    if got is None:
        raise _NoFit("cycle")
    depth, cols = got
    ids, labels, edges = feat["ids"], feat["labels"], feat["edges"]
    n = len(ids)
    L = len(cols)
    biggest = max(len(c) for c in cols)
    if L < 2 or L > 3 or biggest > (6 if f.land and L == 2 else (3 if f.land else 3)):
        raise _NoFit("tree shape")
    if not f.land and biggest > 3:
        raise _NoFit("tree shape")
    # order inside a layer: by the mean place of the parents (fewer crossings)
    place: Dict[str, float] = {}
    for d, col in enumerate(cols):
        if d > 0:
            par = {c: [place[a] for a, b, _ in edges if b == c and a in place] for c in col}
            col.sort(key=lambda c: (sum(par[c]) / len(par[c]) if par[c] else 0.0, ids.index(c)))
        for j, c in enumerate(col):
            place[c] = j
    deg = {i: sum(1 for a, b, _ in edges if a == i or b == i) for i in ids}
    roots = cols[0]
    hero_id = roots[0] if len(roots) == 1 else max(ids, key=lambda i: (deg[i], -ids.index(i)))
    hero = ids.index(hero_id)
    rv = Reveal(n, dur, _cues_in_node_order(props, n), lt, hero=hero)
    top = header(f, str(props.get("title") or ""), lt)
    avail = f.bot - top - 6
    rect: Dict[str, Tuple[float, float, float, float]] = {}
    if f.land:
        gx = 180.0 if any(e[2] for e in edges) else 120.0
        cw = (f.x1 - f.x0 - (L - 1) * gx) / L
        for d, col in enumerate(cols):
            kk = len(col)
            h = max(84.0, min(170.0, (avail - (kk - 1) * 26) / kk))
            tot = kk * h + (kk - 1) * 26
            y0 = top + max(0.0, (avail - tot) / 2)
            for j, c in enumerate(col):
                hh = h * (1.35 if c == hero_id else 1.0)
                rect[c] = (f.x0 + d * (cw + gx), y0 + j * (h + 26) - (hh - h) / 2, cw, hh)

        def out_(r):
            return (r[0] + r[2], r[1] + r[3] / 2)

        def in_(r):
            return (r[0] - 4, r[1] + r[3] / 2)
    else:
        gap = max(80.0, min(170.0, (avail - L * 150) / max(1, L - 1)))
        rows_h = [min(230.0 if f.tall else 190.0, 150.0) if d else 190.0 for d in range(L)]
        tot = sum(rows_h) + gap * (L - 1)
        y0 = top + max(0.0, (avail - tot) / 2)
        yy = y0
        w_all = f.x1 - f.x0
        for d, col in enumerate(cols):
            kk = len(col)
            cw = (w_all - (kk - 1) * 50) / kk if kk > 1 else w_all * (0.84 if d == 0 else 0.7)
            x_start = f.x0 + (w_all - (kk * cw + (kk - 1) * 50)) / 2
            for j, c in enumerate(col):
                rect[c] = (x_start + j * (cw + 50), yy, cw, rows_h[d] * (1.2 if c == hero_id else 1.0))
            yy += rows_h[d] + gap

        def out_(r):
            return (r[0] + r[2] / 2, r[1] + r[3])

        def in_(r):
            return (r[0] + r[2] / 2, r[1] - 4)
    for a, b, lbl in edges:
        sb = rv.state(ids.index(b))
        st = "future" if sb == "future" else ("active" if sb == "active" else "done")
        _elbow(f, out_(rect[a]), in_(rect[b]), st, lbl)
    for c in ids:
        i = ids.index(c)
        x, y, w, h = rect[c]
        _node(f, x, y, w, h, labels[i], node_icon(props, i, False), rv.state(i), 54 if c == hero_id else (46 if f.land else 42))


def _node(f: _F, x: float, y: float, w: float, h: float, label: str, ic: str, st: str, size: float) -> None:
    cv = f.cv
    surface(f, x, y, w, h, min(26.0, h * 0.28), st)
    if st == "future":
        return
    col = ink_of(f, st)
    left = 26.0
    if ic:
        r = min(40.0, h * 0.3)
        if f.dark or st in ("active", "hero"):
            cv.ellipse(x + left + r, y + h / 2, r, r, fill=(255, 255, 255, 46))
            icon(cv, x + left + r, y + h / 2, ic, r * 1.15, col)
        else:
            cv.ellipse(x + left + r, y + h / 2, r, r, fill=mix(f.a1, (255, 255, 255), 0.82) + (255,))
            icon(cv, x + left + r, y + h / 2, ic, r * 1.15, f.a2 + (255,))
        left += 2 * r + 20
    s, ls = fit(cv, label, "bold", size, w - left - 28, 3 if h >= 150 else 2, 26, h - 22)
    text_lines(f, x + left, y + h / 2, ls, "bold", s, col, anchor="lm", lh=1.12)


def _elbow(f: _F, a, b, st: str, label: str = "") -> None:
    cv = f.cv
    if f.land:
        mx = (a[0] + b[0]) / 2
        pts = [a, (mx, a[1]), (mx, b[1]), b]
    else:
        my = (a[1] + b[1]) / 2
        pts = [a, (a[0], my), (b[0], my), b]
    if st == "future":
        cv.line(pts, (255, 255, 255, 50) if f.dark else (222, 218, 228, 255), 8)
        return
    c = (f.a2 if st == "active" else (mix(f.a1, (255, 255, 255), 0.3) if f.dark else f.a1)) + (255,)
    cv.line(pts, c, 9)
    arrow_tip(f, b, math.atan2(b[1] - pts[2][1], b[0] - pts[2][0]), 26, c)
    if label:
        if f.land:
            lx, ly, anc = pts[1][0] - 12, (b[1] - 28 if b[1] <= a[1] else b[1] + 28), "rm"
        else:
            lx, ly, anc = pts[1][0] * 0.3 + pts[2][0] * 0.7, pts[1][1] - 28, "mm"
        s, ls = fit(cv, label, "semibold", 32, 150.0 if f.land else 300.0, 1, 22)
        cv.text(lx, ly, ls[0], "semibold", s, f.acc_text + (255,), anchor=anc)


# ----------------------------------------------------------------------------- the entry point of the `diagram` scene
def draw_diagram(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> bool:
    feat = flow_pick.features(props)
    if feat is None:
        return False
    topo = feat["topology"]
    f = _F(cv, props, th, ctx, lt)
    try:
        if topo in ("star_in", "star_out") and (topo == "star_in" or not f.land):
            _hub(f, props, feat, dur)
        elif topo == "chain":
            if feat.get("stack"):
                return False
            _ribbon(f, props, feat, dur)
        elif topo == "loop":
            _ring(f, props, feat, dur)
        else:   # a free graph, or a hub that feeds many in landscape
            _tree(f, props, feat, dur)
    except _NoFit:
        return False
    return True


# ----------------------------------------------------------------------------- versus
def draw_versus(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> bool:
    a, b, rows = props.get("a"), props.get("b"), props.get("rows") or []
    if not (isinstance(a, dict) and isinstance(b, dict)) or len(rows) < 2:
        return False
    f = _F(cv, props, th, ctx, lt)
    try:
        n = len(rows)
        times = [float(t) for t in reveal_times(n, dur, props.get("cues"), first=0.2, last=0.7)]
        top = header(f, str(props.get("title") or ""), lt)
        avail = f.bot - top - 6
        gut = 40.0
        cw = (f.x1 - f.x0 - gut) / 2
        hh = 150.0 if f.land else (150.0 if f.tall else 130.0)
        has_v = bool(props.get("verdict"))
        vh = (96.0 if f.land else 132.0) if has_v else 0.0
        rg = 20.0 if f.land else 26.0
        rh = max(104.0, min(170.0 if f.land else 200.0, (avail - hh - 30 - vh - (24 if has_v else 0) - (n - 1) * rg) / n))
        total = hh + 30 + n * rh + (n - 1) * rg + (vh + 24 if has_v else 0)
        y0 = top + max(0.0, (avail - total) / 2)
        win = {"a": 0, "b": 1}.get(str(props.get("winner") or ""), None)
        for side, sd in enumerate((a, b)):
            x = f.x0 + side * (cw + gut)
            st = "hero" if (win is None or win == side) else "done"
            surface(f, x, y0, cw, hh, 30, st)
            col = (255, 255, 255, 255) if st == "hero" else tuple(f.ink) + (255,)
            name = str(sd.get("name") or "")
            tag = str(sd.get("tagline") or "")
            s, ls = fit(cv, name, "bold", 58, cw - 60, 1, 32)
            if tag and hh >= 140:
                cv.text(x + 30, y0 + hh / 2 - s * 0.35, ls[0], "bold", s, col, anchor="lm")
                ts, tl = fit(cv, tag, "semibold", 30, cw - 60, 1, 24)
                cv.text(x + 30, y0 + hh / 2 + s * 0.6, tl[0], "semibold", ts, with_alpha(col, 0.85), anchor="lm")
            else:
                cv.text(x + 30, y0 + hh / 2, ls[0], "bold", s, col, anchor="lm")
        vy = y0 + hh / 2
        cv.ellipse(f.W / 2, vy, 44, 44, fill=(255, 255, 255, 255) if not f.dark else (20, 22, 40, 255), outline=f.a1 + (255,), width=4)
        cv.text(f.W / 2, vy, "vs", "bold", 34, f.a2 + (255,) if not f.dark else (255, 255, 255, 255), anchor="mm")
        latest = max((i for i in range(n) if lt >= times[i]), default=-1)
        for i, r in enumerate(rows):
            y = y0 + hh + 30 + i * (rh + rg)
            s_ = "future" if lt < times[i] else ("active" if i == latest else "done")
            for side, key in enumerate(("a", "b")):
                x = f.x0 + side * (cw + gut)
                if s_ == "future":   # R544: a row not said yet is not drawn (an empty bordered slot from the first frame read as a broken scene); the layout of the rows is already fixed
                    continue
                surface(f, x, y, cw, rh, 24, "done" if s_ == "active" else s_)
                if s_ == "active":
                    cv.rrect(x, y, cw, rh, 24, outline=f.a2 + (255,), width=4)
                lab = str(r.get("label") or "").upper()   # R544: the row label at 34 design px (it was 26: 12 px on a 960-wide phone preview); it shrinks only to 24, never cut: no fit = the old drawing
                ls_, lab_l = fit(cv, lab, "bold", ROW_LABEL, cw - 60, 1, 24)
                cv.text(x + 30, y + 14 + ls_ * 0.6, lab_l[0], "bold", ls_, f.acc_text + (255,), anchor="lm")
                top_v = y + 14 + ls_ * 1.2
                size, ls = fit(cv, str(r.get(key) or ""), "bold", 48, cw - 60, 1 if rh < 128 else 2, 26, y + rh - 12 - top_v)
                text_lines(f, x + 30, top_v + (y + rh - 12 - top_v) / 2, ls, "bold", size, tuple(f.ink) + (255,), anchor="lm", lh=1.08)
        if has_v:
            cu = props.get("cues")
            vt = float(cu[n]) if isinstance(cu, list) and len(cu) > n else max(float(times[-1]) + 0.9, dur * 0.8)
            if lt >= vt:
                y = y0 + hh + 30 + n * (rh + rg) - rg + 24
                surface(f, f.x0, y, f.x1 - f.x0, vh, 26, "hero")
                s, ls = fit(cv, str(props["verdict"]), "bold", 42, f.x1 - f.x0 - 60, 2 if vh >= 90 else 1, 26, vh - 16)
                text_lines(f, f.x0 + 30, y + vh / 2, ls, "bold", s, (255, 255, 255, 255), anchor="lm", lh=1.1)
    except _NoFit:
        return False
    return True


# ----------------------------------------------------------------------------- list (bullets) and icon row
def _items(props: Dict[str, Any]) -> List[str]:
    return [" ".join(str(i).split()) for i in (props.get("items") or []) if str(i).strip()][:6]


def draw_list(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> bool:
    items = _items(props)
    if len(items) < 2:
        return False
    f = _F(cv, props, th, ctx, lt)
    try:
        from .style_kit import icon_for

        n = len(items)
        rv = Reveal(n, dur, props.get("cues"), lt)
        top = header(f, str(props.get("heading") or props.get("title") or ""), lt)
        avail = f.bot - top - 6
        w = (f.x1 - f.x0) * (0.7 if f.land else 1.0)
        g = 24.0 if f.land else 30.0
        h = max(88.0, min(130.0 if f.land else 170.0, (avail - (n - 1) * g) / n))
        tot = n * h + (n - 1) * g
        y0 = top + max(0.0, (avail - tot) / 2) * (0.5 if f.land else 1.0)
        size = min(52.0, h * 0.42)
        for i, t in enumerate(items):
            ic = icon_for(props, i, t)
            ic = "" if ic.startswith("#") else ic   # a bullet list has no order: no numbers
            _node(f, f.x0, y0 + i * (h + g), w, h, t, ic, rv.state(i), size)
    except _NoFit:
        return False
    return True


def draw_icons(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> bool:
    items = [i for i in (props.get("items") or []) if isinstance(i, dict) and i.get("label")][:6]
    n = len(items)
    if n < 2:
        return False
    f = _F(cv, props, th, ctx, lt)
    try:
        from .flow_scenes import sure_icon
        from .style_kit import match_icon

        rv = Reveal(n, dur, props.get("cues"), lt, first=0.12, last=0.75)
        top = header(f, str(props.get("title") or ""), lt)
        avail = f.bot - top - 6
        cols = n if (f.land and n <= 4) else (3 if f.land else (1 if n == 2 and False else 2))
        rows = math.ceil(n / cols)
        gap = 36.0
        cw = (f.x1 - f.x0 - gap * (cols - 1)) / cols
        ch = max(180.0, min(cw * (1.1 if f.land else 1.0), (avail - gap * (rows - 1)) / rows, 520.0))
        y0 = top + max(0.0, (avail - rows * ch - (rows - 1) * gap) / 2)
        for i, it in enumerate(items):
            row, col = divmod(i, cols)
            cnt = cols if (row < rows - 1) else (n - row * cols)
            x = f.x0 + (f.x1 - f.x0 - cnt * cw - (cnt - 1) * gap) / 2 + col * (cw + gap)
            y = y0 + row * (ch + gap)
            s_ = rv.state(i)
            surface(f, x, y, cw, ch, 34, s_)
            if s_ == "future":
                continue
            lab = str(it.get("label") or "")
            sub = str(it.get("sub") or "")
            ic = sure_icon(it.get("icon"), lab) if it.get("icon") else ""
            ic = ic or match_icon(lab)
            on_dark = f.dark or s_ == "active"
            ir = min(cw * 0.22, ch * 0.2)
            cyi = y + ch * (0.36 if sub else 0.4)
            if ic:
                cv.ellipse(x + cw / 2, cyi, ir, ir, fill=(255, 255, 255, 45) if on_dark else mix(f.a1, (255, 255, 255), 0.82) + (255,))
                icon(cv, x + cw / 2, cyi, ic, ir * 1.1, (255, 255, 255, 255) if on_dark else f.a2 + (255,))
            col = ink_of(f, s_) if s_ != "active" else (255, 255, 255, 255)
            size, ls = fit(cv, lab, "bold", min(52.0, ch * 0.2), cw - 40, 2, 28)
            ly = y + ch * (0.68 if sub else 0.76)
            text_lines(f, x + cw / 2, ly, ls, "bold", size, col)
            if sub:
                ss_, sl = fit(cv, sub, "semibold", 30, cw - 40, 2, 24)
                text_lines(f, x + cw / 2, ly + size * 0.575 * len(ls) + ss_ * 0.9, sl, "semibold", ss_, with_alpha(col, 0.8))
    except _NoFit:
        return False
    return True
