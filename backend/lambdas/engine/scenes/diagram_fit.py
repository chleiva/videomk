"""R235: every text of a `diagram` scene fitted to the room it has, deterministically (docs/DIAGRAM_TEXT_FIT_2026-11-29.md).

Before: the sanitizer cut every node label at 26 characters and every edge label at 22, in the middle of a word ("Colony's interests come se", engine/plan.py), and the renderer
then shrank the type to a floor of 22 and cut what still did not fit. The words were gone before the renderer drew anything.

Now the sanitizer keeps the words (`clamp_words`: a generous maximum, cut at a word, "..." only beyond it) and this module makes the boxes fit the words, never the words the boxes:
  1. One type size for the whole diagram, the size a label of the old length (26 characters) gets today (`reference_size`). It is never made smaller unless step 5 is reached.
  2. The layout of today is kept when every full text fits it (`legacy`): a diagram that was fine does not move.
  3. Otherwise the boxes grow, all of them to the same size (width first, then height), the row is re-flowed with equal gaps and centred (`row`, `column`).
  4. Otherwise the chain is rearranged, never shrunk: a second row (`snake`, the second row runs back) or two columns (`u`).
  5. Last resort, only for extreme text: the size goes down by 4 % steps to 80 % of the reference ("soft"), then, if even that does not fit, to 62 % but never below 24 ("deep"), every
     arrangement tried at every step; and a word wider than any box is split with a hyphen. All of it is logged as DIAGRAM_FIT_LAST_RESORT (depth=soft|deep).
  6. An edge label lives in a pill that grows with its words (up to 3 lines) and sits ABOVE a horizontal arrow, BESIDE a vertical one, in the free gap between two boxes: never over a
     box, a word or another label. The travelling dot is not drawn while it is inside a label's box.
`check_plan` is the guard: it measures every text of a planned diagram against its container (tests run it over fixtures and stress strings).
"""
import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..canvas import Canvas
from .style_kit import LEFT, RIGHT, lr

Rect = Tuple[float, float, float, float]

LEGACY_LABEL_CHARS = 26      # the old sanitizer's limit: a label of this length defines the type size of today
NODE_LABEL_MAX = 60          # the sanitizer's safety bound (characters) for a node label; words are never cut below it
EDGE_LABEL_MAX = 40
LH = 1.16                    # line height used for the fit (draw_lines draws at 1.14 or 1.16)
SHRINK_STEP = 0.96
SHRINK_FLOOR = 0.80          # of the reference size: the smallest the type gets for an extreme text (last resort 1)
DEEP_FLOOR = 0.62            # ... and for a text that does not fit even then (last resort 2, logged as deep); never below DEEP_MIN_PX
DEEP_MIN_PX = 24.0
EDGE_LAB_W = 230.0           # widest line of an edge label in landscape (design units, before the pill's padding)
EDGE_LAB_W_TALL = 400.0      # ... in tall and square frames
HYPHEN = "-"
ELLIPSIS = "…"


def clamp_words(text: Any, n: int) -> str:
    """Whitespace collapsed; at most n characters; cut at a word (and ended with an ellipsis) only when the text is longer than n. One word longer than n is cut at n - 1."""
    s = re.sub(r"\s+", " ", str(text if text is not None else "")).strip()
    if len(s) <= n:
        return s
    cut = s[: n - 1]
    if s[n - 1] != " " and " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,.;:-") + ELLIPSIS


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


# ----------------------------------------------------------------------------- measuring
def split_word(cv: Canvas, word: str, size: float, max_w: float, weight: str = "semibold") -> List[str]:
    """A word wider than `max_w` cut into pieces that fit, each (but the last) ended with a hyphen. No letter is lost."""
    out: List[str] = []
    rest = word
    while rest and cv.measure(rest, weight, size) > max_w:
        k = len(rest) - 1
        while k > 1 and cv.measure(rest[:k] + HYPHEN, weight, size) > max_w:
            k -= 1
        if k < 2:
            break
        out.append(rest[:k] + HYPHEN)
        rest = rest[k:]
    out.append(rest)
    return out


def wrap_text(cv: Canvas, text: str, size: float, max_w: float, hyphenate: bool = False, weight: str = "semibold", min_word: int = 0) -> List[str]:
    """The words wrapped to `max_w`. Never drops a word. A word wider than max_w stays whole on its line (the caller sees the width) unless `hyphenate`, which splits it.
    `min_word` (R514): a word shorter than this is never split, whatever `hyphenate` says (it stays whole and too wide, so the caller rejects the box and tries another layout)."""
    if min_word:
        lines: List[str] = []
        cur = ""
        for word in text.split():
            if cv.measure(word, weight, size) > max_w and hyphenate and len(word) >= min_word:
                if cur:
                    lines.append(cur)
                pieces = split_word(cv, word, size, max_w, weight)
                lines += pieces[:-1]
                cur = pieces[-1]
                continue
            trial = f"{cur} {word}".strip()
            if cv.measure(trial, weight, size) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines
    if not hyphenate:
        return cv.wrap(text, weight, size, max_w)
    lines: List[str] = []
    cur = ""
    for word in text.split():
        if cv.measure(word, weight, size) > max_w:
            if cur:
                lines.append(cur)
            pieces = split_word(cv, word, size, max_w, weight)
            lines += pieces[:-1]
            cur = pieces[-1]
            continue
        trial = f"{cur} {word}".strip()
        if cv.measure(trial, weight, size) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def widest(cv: Canvas, lines: Sequence[str], size: float, weight: str = "semibold") -> float:
    return max((cv.measure(l, weight, size) for l in lines), default=0.0)


def fit_block(cv: Canvas, text: str, weight: str, size: float, min_size: float, max_w: float, max_h: float = 0.0, lh: float = 1.18, max_lines: int = 0) -> Tuple[float, List[str]]:
    """For a text that sits in a card of a list or a timeline: the largest size from `size` down to `min_size` at which the WHOLE text wraps into lines that all fit `max_w` (and a block
    no taller than `max_h`, no more than `max_lines` lines, when given). When none does, at `min_size` a word wider than `max_w` is split with a hyphen and every line is kept: the block
    may then be taller than `max_h` (the caller grows its card), but no word is ever dropped and nothing is ended with an ellipsis."""
    s = size
    while s >= min_size - 1e-9:
        lines = cv.wrap(text, weight, s, max_w)
        if widest(cv, lines, s, weight) <= max_w + 0.01 and (not max_h or len(lines) * s * lh <= max_h) and (not max_lines or len(lines) <= max_lines):
            return s, lines
        s -= 1.0
    return min_size, wrap_text(cv, text, min_size, max_w, True, weight)


def row_tile(variant: str, w: float, h: float) -> float:
    return _clamp(h - 36, 54, 96) if variant == "pill" else _clamp(min(h * 0.5, w * 0.2), 48, 84)


def node_text_box(variant: str, w: float, h: float) -> Tuple[float, float]:
    """(width, height) a node's text may use: the same numbers the node is drawn with (flow_scenes._node)."""
    if variant == "col":
        tile = _clamp(h * 0.27, 62, 84)
        return w - 40, h - 34 - tile - 18 - 22
    if variant == "pill":
        tile = row_tile("pill", w, h)
        return w - (h - tile) / 2 - tile - 16 - 18, h - 22
    tile = row_tile("row", w, h)
    return w - 18 - tile - 16 - 18, h - 20


def variant_for(style: str, h: float, tall: bool) -> str:
    if style == "pills":
        return "pill"
    return "col" if (style == "cards" and not tall and h >= 190) else "row"


def fit_lines_for(cv: Canvas, label: str, variant: str, w: float, h: float, size: float, hyphenate: bool = False, min_word: int = 0) -> Optional[List[str]]:
    """The full label's lines at `size` in a node of w x h, or None when it does not fit (a word too wide, or too many lines for the height)."""
    mw, mh = node_text_box(variant, w, h)
    if mw < 20 or mh < size:
        return None
    lines = wrap_text(cv, label, size, mw, hyphenate, min_word=min_word)
    if widest(cv, lines, size) > mw + 0.01 or len(lines) * size * LH > mh + 0.01:
        return None
    return lines


# ----------------------------------------------------------------------------- the reference size (today's)
REFERENCE_MIN = 30.0         # the reference size is never below this (x the frame's type scale): today's fit shrank to 22 for a long word, which nobody can read
FRAME_MIN = 38.0             # R528: the size the diagram AIMS for (x the frame's type scale), from the frame and not from its longest label: a label that needs more room gets a taller or
                             # re-arranged box first; the type goes down from here to the label's reference size before any arrangement counts as shrunk (last resort)


def reference_size(cv: Canvas, labels: Dict[str, str], pos: Dict[str, Rect], variant: str, landscape: bool, type_scale: float = 1.0, floor: float = REFERENCE_MIN) -> float:
    """The type size today's renderer picks for these nodes when each label is cut at the old 26 characters: the smallest of the per-node fits (one size for the row)."""
    from .style_kit import fit_lines

    sizes = []
    for nid, lab in labels.items():
        x, y, w, h = pos[nid]
        lab = lab[:LEGACY_LABEL_CHARS].rstrip()
        if variant == "col":
            tile = _clamp(h * 0.27, 62, 84)
            mw, ml, start, mh = w - 40, 3, _clamp(w * 0.14, 30, 60), h - 34 - tile - 18 - 22
        elif variant == "pill":
            t = row_tile("pill", w, h)
            mw, ml, start, mh = w - (h - t) / 2 - t - 16 - 18, 2, 46.0, h - 22
        else:
            mw, ml, start, mh = w - 18 - row_tile("row", w, h) - 16 - 18, 2, _clamp(h * 0.4, 30, 54 if landscape else 66), h - 20
        sizes.append(fit_lines(cv, lab, "semibold", mw, ml, start, 22, mh, 1.16)[0])
    return max(min(sizes), floor * type_scale) if sizes else 30.0


# ----------------------------------------------------------------------------- edge labels
@dataclass
class LabelBox:
    lines: List[str]
    size: float
    w: float                   # the pill
    h: float
    cx: float = 0.0
    cy: float = 0.0
    side: str = "above"        # above | beside | on_line (nothing free: the dot is gated instead)

    def rect(self, pad: float = 0.0) -> Rect:
        return (self.cx - self.w / 2 - pad, self.cy - self.h / 2 - pad, self.w + 2 * pad, self.h + 2 * pad)


def label_box(cv: Canvas, text: str, size: float, max_w: float = EDGE_LAB_W) -> LabelBox:
    """The pill of an edge label: lines of at most `max_w` (230 in landscape, where it sits above a horizontal arrow in the gap; 400 in tall frames, where it sits beside a vertical one);
    a word wider than that is split with a hyphen (the pill never clips)."""
    lines = wrap_text(cv, text, size, max_w, hyphenate=True)
    tw = widest(cv, lines, size)
    return LabelBox(lines, size, tw + 34, len(lines) * size * 1.15 + 18)


def _rects_hit(a: Rect, b: Rect) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _pts_hit(pts: Sequence[Tuple[float, float]], r: Rect, pad: float = 0.0) -> bool:
    return any(r[0] - pad <= x <= r[0] + r[2] + pad and r[1] - pad <= y <= r[1] + r[3] + pad for x, y in pts)


def dense(pts: Sequence[Tuple[float, float]], step: float = 6.0) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        out += [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(n)]
    out.append(tuple(pts[-1]))
    return out


_U_ORDER = sorted((0.1 + 0.02 * i for i in range(41)), key=lambda u: (abs(u - 0.5), u))   # 0.5 first, then outward in steps of 0.02


def place_label(lab: LabelBox, pts: Sequence[Tuple[float, float]], point_at, nodes: Sequence[Rect], taken: Sequence[Rect], bounds: Rect) -> bool:
    """Puts the pill beside the connector where nothing is: above (then below) a horizontal stretch, to the right (then to the left) of a vertical one, at the middle of the connector and then
    at other points along it, each time a little farther from the line until the pill is clear of the line, of every node and of every other label. True when a free place was found;
    otherwise the pill is centred on the line (`on_line`) and the dot is gated (it is not drawn inside the pill)."""
    line = dense(pts, 5.0)
    for u in _U_ORDER:
        x, y, ang = point_at(pts, u)
        horiz = abs(math.cos(ang)) >= abs(math.sin(ang))
        for d in (16.0, 34.0, 56.0, 80.0):
            cands = ([(x, y - lab.h / 2 - d, "above"), (x, y + lab.h / 2 + d, "above")] if horiz
                     else [(x + lab.w / 2 + d + 4, y, "beside"), (x - lab.w / 2 - d - 4, y, "beside")])
            for cx, cy, side in cands:
                lab.cx, lab.cy, lab.side = cx, cy, side
                r = lab.rect(6)
                if (r[0] < bounds[0] or r[1] < bounds[1] or r[0] + r[2] > bounds[0] + bounds[2] or r[1] + r[3] > bounds[1] + bounds[3]
                        or any(_rects_hit(r, n) for n in nodes) or any(_rects_hit(r, t) for t in taken) or _pts_hit(line, lab.rect(4))):
                    continue
                return True
    x, y, _ = point_at(pts, 0.5)
    lab.cx, lab.cy, lab.side = x, y, "on_line"
    return False


# ----------------------------------------------------------------------------- the plan
@dataclass
class Plan:
    pos: Dict[str, Rect]
    variant: str
    style: str
    size: float
    lines: Dict[str, List[str]]
    labels: Dict[Tuple[str, str], LabelBox]
    routes: Dict[Tuple[str, str], List[Tuple[float, float]]]
    report: Dict[str, Any] = field(default_factory=dict)


def _wall(fr, top: float, bot: float) -> Rect:
    left, right = lr(fr)
    return (left - 20, top - 10, right - left + 40, bot - top + 40)


def _evaluate(cv, fr, nodes, by_id, layer, edges, order, labels, style, variant, pos, size, route, point_at, lab_size, lab_w, top, bot, hyphen, vertical, strict=True, min_word=0) -> Optional[Plan]:
    """The plan of this geometry at `size`, or None when a text does not fit its box / an edge label finds no free place."""
    left, right = lr(fr)
    if any(px < left - 1 or px + pw > right + 1 or py < top - 1 or py + ph > bot + 1 for px, py, pw, ph in pos.values()):      # a layout that puts a box outside the content area is no layout
        return None
    lines: Dict[str, List[str]] = {}
    for nid in order:
        x, y, w, h = pos[nid]
        ls = fit_lines_for(cv, labels[nid], variant, w, h, size, hyphen, min_word)
        if ls is None:
            return None
        lines[nid] = ls
    rects = list(pos.values())
    bounds = _wall(fr, top, bot)
    labs: Dict[Tuple[str, str], LabelBox] = {}
    routes: Dict[Tuple[str, str], List[Tuple[float, float]]] = {}
    taken: List[Rect] = []
    for a, b, text in edges:
        back = layer[b] <= layer[a]
        pts = route(pos[a], pos[b], back, vertical)
        routes[(a, b)] = pts
        if not text:
            continue
        lab = label_box(cv, text, lab_size, lab_w)               # the pill must not touch ANY node
        if not place_label(lab, pts, point_at, rects, taken, bounds):
            r = lab.rect(2)
            if strict or any(_rects_hit(r, n) for n in rects) or any(_rects_hit(r, t) for t in taken):      # on the arrow only where that is clear of every node and label
                return None
        labs[(a, b)] = lab
        taken.append(lab.rect(6))
    return Plan(dict(pos), variant, style, size, lines, labs, routes)


def _same_layer_need(cv, edges, layer, lab_size: float, lab_w: float) -> Tuple[float, float]:
    """(tallest, widest) pill among the labelled edges that join two boxes of the same layer: the boxes stacked (landscape) or side by side (tall) need that much room between them."""
    h = w = 0.0
    for a, b, text in edges:
        if text and layer[a] == layer[b]:
            lb = label_box(cv, text, lab_size, lab_w)
            h, w = max(h, lb.h), max(w, lb.w)
    return h, w


def _gap_for(cv, edges, lab_size: float, tall: bool, base: float, lab_w: Optional[float] = None) -> float:
    """The gap between two boxes that holds the widest edge label (landscape: its width; tall: its height) beside its arrow."""
    need = 0.0
    for _, _, text in edges:
        if text:
            lb = label_box(cv, text, lab_size, lab_w or (EDGE_LAB_W_TALL if tall else EDGE_LAB_W))
            need = max(need, (lb.h + 36) if tall else (lb.w + 48))
    return max(base, need)


SHORT_WORD = 12              # R514 (owner, 4 Dec 2026): a word shorter than this ('Microsoft', 'Anthropic') is never cut with a hyphen: the layout changes instead


def short_word_cut(lines: Sequence[str], label: str, min_word: int = SHORT_WORD) -> bool:
    """True when the lines cut a word of `label` shorter than `min_word` with a hyphen ('Mi-', 'cr-', 'os-', 'oft')."""
    for ln in lines:
        s = ln.rstrip()
        if s.endswith(HYPHEN) and len(s) > 1 and s[-2].isalpha():
            frag = s.split()[-1][:-1]
            if any(len(w) < min_word and frag in w and (frag + HYPHEN) not in w for w in label.split()):   # a word's own hyphen ('Rolls-Royce') is not a cut
                return True
    return False


def plan_is_broken(plan: Plan, labels: Dict[str, str], short_words: bool = True) -> bool:
    """The R514 guard predicate: the plan could not keep the text inside its boxes (overflow) or (`short_words`) cut a short word with a hyphen."""
    return bool(plan.report.get("overflow")) or (short_words and any(short_word_cut(plan.lines.get(nid) or [], lab) for nid, lab in labels.items()))


def plan_diagram(cv: Canvas, props: Dict[str, Any], fr, top: float, bot: float, model, layout_fn, route, point_at) -> Plan:
    """Chooses the geometry, the one type size, every node's lines and every edge label's place. See the module docstring for the order of the rules.
    R514 (docs/SCENE_OVERFLOW_R514.md): when the plan of today overflows its boxes or cuts a short word ('Mi-cr-os-oft': six cards in one row of a 4:5 frame), the diagram is planned again with
    the wrapped rows (`grid`: a wide layer in rows of 2 to 4 boxes, a star's hub between the two rows of its spokes) and no short word ever cut; the new plan is taken when it is clean. A plan that
    was fine is never re-planned (its pixels do not change). What stays broken is logged as SCENE_OVERFLOW.
    R528 (owner OK, 4 Dec 2026): the short-word rule acts on EVERY diagram (it used to need the `flow_v2` mark; the R431 calm pin was re-recorded for the frames it changes)."""
    nodes, by_id, layer, n_layers, order, edges = model
    plan = _plan_diagram(cv, props, fr, top, bot, model, layout_fn, route, point_at, False)
    labels = {nid: str(by_id[nid].get("label") or nid) for nid in order}
    if not plan_is_broken(plan, labels):
        return fit_to_frame(cv, fr, top, bot, model, route, point_at, plan, labels)
    alt = _plan_diagram(cv, props, fr, top, bot, model, layout_fn, route, point_at, True)
    if not plan_is_broken(alt, labels):
        alt.report["replanned"] = alt.report.get("arrangement")
        logging.warning("SCENE_OVERFLOW_FIXED kind=diagram aspect=%s nodes=%d was=%s now=%s size=%.1f", fr.aspect, len(order), plan.report.get("arrangement"), alt.report.get("arrangement"), alt.size)
        return fit_to_frame(cv, fr, top, bot, model, route, point_at, alt, labels)
    from .. import text_fit
    text_fit.note_overflow("diagram", "aspect=%s nodes=%d arrangement=%s" % (fr.aspect, len(order), plan.report.get("arrangement")))
    return plan


FRAME_GROW_MAX = 1.25       # R528: a diagram that leaves room in its frame grows (boxes, gaps, type, edge labels together) by at most this much
FRAME_GROW_MIN = 1.04       # ... and only when it gains at least this much (a plan that already fills its frame keeps its pixels)
FRAME_SIZE_CAP = 56.0       # the node type never grows beyond this (x the frame's type scale), or beyond the size it already had


def fit_to_frame(cv: Canvas, fr, top: float, bot: float, model, route, point_at, plan: Plan, labels: Dict[str, str]) -> Plan:
    """R528 (docs/DIAGRAMS_SMALL_FIXES_R528.md): the size of the diagram from the frame, not only from its longest label. A clean plan whose structure (boxes and edge labels) fills less than
    its content box is scaled up as a whole, up to 1.25x, and centred in the box: the boxes, the gaps, the node type and the edge labels grow together, so the text keeps its wrap. The scaled plan
    is evaluated again with the same rules (every word in its box, every edge label in free space, nothing outside the content area, no short word cut); if anything fails the plan is kept."""
    rep = plan.report
    if rep.get("overflow") or "vertical" not in rep or not plan.pos:
        return plan
    nodes, by_id, layer, n_layers, order, edges = model
    left, right = lr(fr)
    rects = list(plan.pos.values()) + [lab.rect(6) for lab in plan.labels.values()]
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    x1, y1 = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
    bw, bh = max(1.0, x1 - x0), max(1.0, y1 - y0)
    cap = max(plan.size, FRAME_SIZE_CAP * fr.type_scale) / plan.size
    k = min(FRAME_GROW_MAX, (right - left) / bw, (bot - top) / bh, cap)
    if k < FRAME_GROW_MIN:
        return plan
    k = math.floor(k * 100) / 100.0
    cx0, cy0 = (x0 + x1) / 2, (y0 + y1) / 2
    ncx, ncy = (left + right) / 2, (top + bot) / 2
    pos = {nid: (ncx + (x - cx0) * k, ncy + (y - cy0) * k, w * k, h * k) for nid, (x, y, w, h) in plan.pos.items()}
    ls = float(rep.get("lab_size") or 32.0) * k
    lab_w = (EDGE_LAB_W_TALL if not fr.landscape else EDGE_LAB_W) * k
    new = _evaluate(cv, fr, nodes, by_id, layer, edges, order, labels, plan.style, plan.variant, pos, plan.size * k, route, point_at, ls, lab_w, top, bot, bool(rep.get("hyphenated")),
                    rep["vertical"], bool(rep.get("strict", True)), int(rep.get("min_word") or 0))
    if new is None or plan_is_broken(new, labels) or any(new.lines[n] != plan.lines[n] for n in order):
        return plan
    new.report = dict(rep, grown=k, size=round(plan.size * k, 1))
    new.report["label_on_line"] = any(l.side == "on_line" for l in new.labels.values())
    return new


def _plan_diagram(cv: Canvas, props: Dict[str, Any], fr, top: float, bot: float, model, layout_fn, route, point_at, guard: bool) -> Plan:
    nodes, by_id, layer, n_layers, order, edges = model
    mw_ = SHORT_WORD if guard else 0
    from .style_kit import flow_style

    style0 = flow_style(props)
    tall = not fr.landscape
    labels = {nid: str(by_id[nid].get("label") or nid) for nid in order}
    lab_size = min(36.0, 32.0 * fr.type_scale)
    lab_w = EDGE_LAB_W_TALL if tall else EDGE_LAB_W
    vertical0 = style0 == "stack" or tall
    pos0, variant0, style_e = layout_fn(cv, style0, nodes, layer, n_layers, edges, top, bot, fr)
    size0 = reference_size(cv, labels, pos0, variant0, fr.landscape, fr.type_scale)
    size_aim = max(size0, reference_size(cv, labels, pos0, variant0, fr.landscape, fr.type_scale, FRAME_MIN))   # R528: tried first, then down to size0 in the same 4 % steps
    rep: Dict[str, Any] = {"size_ref": size0, "size_aim": size_aim, "arrangement": "legacy", "depth": "none", "shrunk": False, "hyphenated": False, "label_on_line": False}
    cols: Dict[int, List[str]] = {}
    for nid in order:
        cols.setdefault(layer[nid], []).append(nid)
    max_col = max(len(v) for v in cols.values())
    left, right = lr(fr)
    w_area = right - left
    avail = bot - top

    def candidates():
        """(name, geometry fn) in the order of the rules; each fn(size) -> (pos, variant, style) or None."""
        yield "legacy", lambda s, hyph=False: (pos0, variant0, style_e)
        if tall:
            yield from _tall_candidates(cv, fr, style0, cols, layer, order, edges, n_layers, max_col, w_area, left, top, avail, lab_size, labels)
        else:
            yield from _land_candidates(cv, style0, cols, layer, order, edges, n_layers, max_col, top, avail, lab_size, labels)
        if guard:
            yield from _grid_candidates(cv, fr, style0, cols, layer, order, edges, n_layers, max_col, w_area, left, top, avail, lab_size, labels)

    cand = list(candidates())
    hard = max(size0 * DEEP_FLOOR, min(DEEP_MIN_PX, size0 * SHRINK_FLOOR))
    s = size_aim
    steps = 0
    while True:
        ls = lab_size if s >= size0 - 1e-6 else max(24.0, lab_size * s / size0)       # the edge labels shrink with the type, only when the type had to shrink
        for strict in (True, False):       # first every arrangement with every edge label in free space; then, at the SAME type size, a label may sit on its arrow (the dot is gated)
            for name, geom in cand:
                g = geom(s)
                if g is None:
                    continue
                pos, variant, style_g = g
                vertical = vertical0 if name == "legacy" else tall
                plan = _evaluate(cv, fr, nodes, by_id, layer, edges, order, labels, style_g, variant, pos, s, route, point_at, ls, lab_w, top, bot, False, vertical, strict, mw_)
                if plan is not None:
                    rep.update(arrangement=name, shrunk=s < size0 - 1e-6, size=round(s, 1), depth=_depth(s, size0), vertical=vertical, strict=strict, min_word=mw_, lab_size=ls)
                    plan.report = rep
                    return _finish(plan, rep)
        if s * SHRINK_STEP < hard - 1e-6:
            break
        s = size0 if s > size0 + 1e-6 and s * SHRINK_STEP < size0 else s * SHRINK_STEP    # R528: the label's own reference size is always tried exactly
        steps += 1
    # beyond the floor: a word wider than any box is split with a hyphen (letters never lost), at the floor size, in the roomiest arrangement that works
    s = hard
    for name, geom in reversed(cand):
        g = geom(s, True)
        if g is None:
            continue
        pos, variant, style_g = g
        vertical = vertical0 if name == "legacy" else tall
        plan = _evaluate(cv, fr, nodes, by_id, layer, edges, order, labels, style_g, variant, pos, s, route, point_at, min(lab_size, ls), lab_w, top, bot, True, vertical, False, mw_)
        if plan is not None:
            rep.update(arrangement=name, shrunk=True, hyphenated=True, size=round(s, 1), depth="deep", vertical=vertical, strict=False, min_word=mw_, lab_size=min(lab_size, ls))
            plan.report = rep
            return _finish(plan, rep)
    # nothing fits (a pathological diagram): the roomiest geometry, the largest lines that fit its width, every word still written; the guard reports it
    name, geom = cand[-1]
    pos, variant, style_g = geom(s, True) or (pos0, variant0, style_e)
    lines = {nid: wrap_text(cv, labels[nid], s, max(40.0, node_text_box(variant, pos[nid][2], pos[nid][3])[0]), True) for nid in order}
    rects = list(pos.values())
    labs, routes, taken = {}, {}, []
    for a, b, text in edges:
        pts = route(pos[a], pos[b], layer[b] <= layer[a], vertical0 if name == "legacy" else tall)
        routes[(a, b)] = pts
        if text:
            lab = label_box(cv, text, lab_size, lab_w)
            place_label(lab, pts, point_at, rects, taken, _wall(fr, top, bot))
            labs[(a, b)] = lab
            taken.append(lab.rect(6))
    rep.update(arrangement=name, shrunk=True, hyphenated=True, overflow=True, size=round(s, 1), depth="deep")
    return _finish(Plan(pos, variant, style_g, s, lines, labs, routes, rep), rep)


def _depth(s: float, size0: float) -> str:
    return "none" if s >= size0 - 1e-6 else ("soft" if s >= size0 * SHRINK_FLOOR - 1e-6 else "deep")


def _finish(plan: Plan, rep: Dict[str, Any]) -> Plan:
    plan.report["label_on_line"] = any(l.side == "on_line" for l in plan.labels.values())
    if plan.report.get("shrunk") or plan.report.get("hyphenated") or plan.report.get("overflow"):
        logging.warning("DIAGRAM_FIT_LAST_RESORT depth=%s arrangement=%s size=%.1f ref=%.1f hyphenated=%s overflow=%s nodes=%d", plan.report.get("depth"), plan.report.get("arrangement"),
                        plan.size, plan.report.get("size_ref", 0.0), plan.report.get("hyphenated"), plan.report.get("overflow", False), len(plan.pos))
    return plan


# ----------------------------------------------------------------------------- geometry candidates
def _grow_box(cv, ids_labels, style, tall, size, w_cands, h_cands, hyph: bool = False) -> Optional[Tuple[float, float]]:
    """The smallest uniform box (width first, then height) in which every label fits at `size`; None when none of the candidates does."""
    for h in h_cands:
        for w in w_cands:
            v = variant_for(style, h, tall)
            if all(fit_lines_for(cv, lab, v, w, h, size, hyph) is not None for lab in ids_labels):
                return w, h
    return None


def _steps(lo: float, hi: float, step: float) -> List[float]:
    if hi < lo:
        return [hi]
    out, v = [], lo
    while v < hi - 1e-6:
        out.append(v)
        v += step
    out.append(hi)
    return out


def _land_candidates(cv, style0, cols, layer, order, edges, n_layers, max_col, top, avail, lab_size, labels):
    """Landscape: one row of boxes, grown; then two rows (the second runs back). Ladder and stack are decorative looks of the same chain: grown, they are plain cards."""
    style = "cards" if style0 in ("ladder", "stack") else style0
    W_AREA = RIGHT - LEFT
    texts = [labels[n] for n in order]
    gbase = 120.0
    for rows in (1, 2):
        if rows == 2 and n_layers < 3:
            continue
        per = n_layers if rows == 1 else math.ceil(n_layers / 2)
        G = _gap_for(cv, edges, lab_size, False, gbase)
        vgap = max(40.0 if style != "pills" else 36.0, (_same_layer_need(cv, edges, layer, lab_size, EDGE_LAB_W)[0] + 36) if any(layer[a] == layer[b] and t for a, b, t in edges) else 0.0)
        row_gap = max(70.0, _gap_for(cv, edges, lab_size, True, 70.0, EDGE_LAB_W) if any(t for _, _, t in edges) else 0.0) if rows == 2 else 70.0   # the connector between the rows holds its label beside it

        def geom(s, hyph=False, rows=rows, per=per, G=G, vgap=vgap, row_gap=row_gap):
            w_cap = min(640.0, (W_AREA - G * (per - 1)) / per)
            w0 = min(_clamp((W_AREA - G * (per - 1)) / per, 220, 520 if style == "pills" else 470), w_cap)
            h_cap = min(560.0, (avail - (rows - 1) * row_gap - rows * vgap * (max_col - 1)) / (rows * max_col))
            if w_cap < 200 or h_cap < 70:
                return None
            h0 = 132.0 if style == "pills" else _clamp(h_cap, 80, 190 if rows == 2 else 360)
            h0 = min(h0, h_cap)
            fit = _grow_box(cv, texts, style, False, s, _steps(w0, w_cap, 12), _steps(h0, h_cap, 12), hyph)
            if fit is None:
                return None
            w, h = fit
            gap = _clamp((W_AREA - per * w) / max(1, per - 1), G, 260.0) if per > 1 else 0.0
            band = max_col * h + vgap * (max_col - 1)
            total = rows * band + (rows - 1) * row_gap
            y0 = top + max(0.0, avail - total) / 2
            pos: Dict[str, Rect] = {}
            for li in range(n_layers):
                row = li // per if rows == 2 else 0
                idx = li % per if rows == 2 else li
                if rows == 2 and row == 1:
                    idx = per - 1 - idx
                row_w = per * w + gap * (per - 1)
                x0 = LEFT + (W_AREA - row_w) / 2
                ids = cols.get(li, [])
                col_h = len(ids) * h + vgap * (len(ids) - 1)
                for k, nid in enumerate(ids):
                    pos[nid] = (x0 + idx * (w + gap), y0 + row * (band + row_gap) + (band - col_h) / 2 + k * (h + vgap), w, h)
            return pos, variant_for(style, h, False), style

        yield ("row" if rows == 1 else "snake"), geom


def _tall_candidates(cv, fr, style0, cols, layer, order, edges, n_layers, max_col, w_area, left, top, avail, lab_size, labels):
    """Tall and square frames: one box per row, grown in height (and in width up to the whole content width); then, for a plain chain, two columns (the second runs back up)."""
    style = "cards" if style0 in ("ladder", "stack") else style0
    texts = [labels[n] for n in order]
    gv = _gap_for(cv, edges, lab_size, True, 40.0 if n_layers > 4 else 56.0)
    wgap = max(36.0, (_same_layer_need(cv, edges, layer, lab_size, EDGE_LAB_W_TALL)[1] + 48) if any(layer[a] == layer[b] and t for a, b, t in edges) else 0.0)

    def column(s, hyph=False):
        h_cap = min(520.0, (avail - gv * (n_layers - 1)) / n_layers)
        if h_cap < 70:
            return None
        # a layer of k boxes side by side has boxes (w_area - wgap (k-1)) / k wide; a single box is wide at most w_area, at least w_area - 100 (the look of today)
        best = None
        for h in _steps(78.0 if style != "pills" else 84.0, h_cap, 10):
            for wmain in (w_area - 100, w_area):
                ok = True
                for li in range(n_layers):
                    ids = cols.get(li, [])
                    k = max(1, len(ids))
                    w = wmain if k == 1 else (w_area - wgap * (k - 1)) / k
                    v = variant_for(style, h, True)
                    if not all(fit_lines_for(cv, labels[n], v, w, h, s, hyph) is not None for n in ids):
                        ok = False
                        break
                if ok:
                    best = (h, wmain)
                    break
            if best:
                break
        if best is None:
            return None
        h, wmain = best
        total = h * n_layers + gv * (n_layers - 1)
        y0 = top + max(0.0, avail - total) / 2
        pos = {}
        for li in range(n_layers):
            ids = cols.get(li, [])
            k = max(1, len(ids))
            w = wmain if k == 1 else (w_area - wgap * (k - 1)) / k
            row_w = w * k + wgap * (k - 1)
            for j, nid in enumerate(ids):
                pos[nid] = (left + (w_area - row_w) / 2 + j * (w + wgap), y0 + li * (h + gv), w, h)
        return pos, variant_for(style, h, True), style

    yield "column", column

    if max_col == 1 and n_layers >= 3:
        def two_cols(s, hyph=False):
            per = math.ceil(n_layers / 2)
            cw = (w_area - 44) / 2
            vg = 34.0 if not any(t for _, _, t in edges) else gv
            h_cap = min(420.0, (avail - vg * (per - 1)) / per)
            if h_cap < 70:
                return None
            fit = _grow_box(cv, texts, style, True, s, [cw], _steps(74.0, h_cap, 10), hyph)
            if fit is None:
                return None
            _, h = fit
            total = h * per + vg * (per - 1)
            y0 = top + (avail - total) / 2
            pos = {}
            for k, nid in enumerate(order):
                col, row = (0, k) if k < per else (1, per - 1 - (k - per))
                pos[nid] = (left + col * (cw + 44), y0 + row * (h + vg), cw, h)
            return pos, variant_for(style, h, True), style

        yield "u", two_cols


GRID_ROW_H = 140.0           # R528: the row height a wrapped (grid) diagram aims for (x the frame's type scale in tall and square frames), when the room allows


def _grid_candidates(cv, fr, style0, cols, layer, order, edges, n_layers, max_col, w_area, left, top, avail, lab_size, labels):
    """R514, only when the plan of today broke (see plan_diagram): the layers run top to bottom as rows and a layer wider than `per` boxes wraps into rows of at most `per` (the last row centred).
    A star (two layers, one of them a single hub) whose spokes take exactly two rows gets its hub BETWEEN them, so every connector is short and never passes behind another card.
    Landscape tries 4 then 3 per row, tall and square frames 3 then 2."""
    style = "cards" if style0 in ("ladder", "stack") else style0
    gv = _gap_for(cv, edges, lab_size, True, 64.0)       # the connectors between the rows need room to read as arrows
    wgap = max(36.0, (_same_layer_need(cv, edges, layer, lab_size, EDGE_LAB_W_TALL)[1] + 48) if any(layer[a] == layer[b] and t for a, b, t in edges) else 0.0)
    pers = (4, 3) if fr.landscape else (3, 2)
    star = n_layers == 2 and sorted(len(cols.get(li, [])) for li in range(2))[0] == 1
    for per in pers:
        if max_col <= per:
            continue
        if star and math.ceil(max_col / per) > 2 and any(math.ceil(max_col / p) <= 2 for p in pers):
            continue   # R528: a star keeps its spokes in two rows with the hub between them (narrower boxes in more rows put the hub below them all)

        def grid(s, hyph=False, per=per):
            split: List[List[List[str]]] = []
            for li in range(n_layers):
                ids = cols.get(li, [])
                chunks = [ids[k:k + per] for k in range(0, len(ids), per)] or [[]]
                split.append(chunks)
            hub_k = -1
            if n_layers == 2 and len(split[1]) == 1 and len(split[1][0]) == 1 and len(split[0]) >= 2:
                hub_k = len(split[0]) // 2
                rows = split[0][:hub_k] + [split[1][0]] + split[0][hub_k:]          # star in: spokes, hub, spokes (R528: also with more than two rows of spokes)
            elif n_layers == 2 and len(split[0]) == 1 and len(split[0][0]) == 1 and len(split[1]) >= 2:
                hub_k = len(split[1]) // 2
                rows = split[1][:hub_k] + [split[0][0]] + split[1][hub_k:]          # star out: the same, the hub still between its spokes
            else:
                rows = [c for chunks in split for c in chunks]
            nrows = len(rows)
            gvl = gv
            if (avail - gvl * (nrows - 1)) / nrows < 70 and not any(t for _, _, t in edges):
                gvl = 34.0                                                   # R528: without edge labels the rows may sit closer when the frame is short (a square with many rows)
            h_cap = min(360.0, (avail - gvl * (nrows - 1)) / nrows)
            if h_cap < 70:
                return None
            wide = [len(r) > 1 or len(cols.get(layer[r[0]], [])) > 1 for r in rows]   # a box that shares its layer is as wide as its row-mates
            w_multi = (w_area - wgap * (per - 1)) / per                  # every box of a wrapped or shared row has the same width
            # R528: the hub is the hero: in landscape a card about twice a spoke's width (not a thin bar across the frame), and in every shape up to 1.3x a spoke's height
            w_hub = min(w_area - 100, max(2 * w_multi + wgap, 560.0)) if fr.landscape else w_area - 100

            def width(k):
                return w_multi if wide[k] else (w_hub if k == hub_k else w_area - 100)

            best = None
            for h in _steps(78.0 if style != "pills" else 84.0, h_cap, 10):
                v = variant_for(style, h, True)
                if all(fit_lines_for(cv, labels[nid], v, width(k), h, s, hyph, SHORT_WORD) is not None for k, r in enumerate(rows) for nid in r):
                    best = h
                    break
            if best is None and hub_k >= 0 and w_hub < w_area - 100:      # the hub's words need the whole width after all
                w_hub = w_area - 100
                for h in _steps(78.0 if style != "pills" else 84.0, h_cap, 10):
                    v = variant_for(style, h, True)
                    if all(fit_lines_for(cv, labels[nid], v, width(k), h, s, hyph, SHORT_WORD) is not None for k, r in enumerate(rows) for nid in r):
                        best = h
                        break
            if best is None:
                return None
            h = max(best, min(h_cap, GRID_ROW_H * (1.0 if fr.landscape else fr.type_scale)))   # R528: rows of a usable height (the smallest that fit left the diagram a thin band)
            hh = h
            if hub_k >= 0:
                hh = min(h * 1.3, avail - (h + gvl) * (nrows - 1))
                hh = max(h, hh)
            heights = [hh if k == hub_k else h for k in range(nrows)]
            total = sum(heights) + gvl * (nrows - 1)
            y0 = top + max(0.0, avail - total) / 2
            pos: Dict[str, Rect] = {}
            y = y0
            for k, r in enumerate(rows):
                w = width(k)
                row_w = w * len(r) + wgap * (len(r) - 1)
                for j, nid in enumerate(r):
                    pos[nid] = (left + (w_area - row_w) / 2 + j * (w + wgap), y, w, heights[k])
                y += heights[k] + gvl
            return pos, variant_for(style, h, True), style

        yield "grid%d" % per, grid


# ----------------------------------------------------------------------------- the guard
def check_plan(cv: Canvas, plan: Plan, labels: Dict[str, str], edges: Sequence[Tuple[str, str, str]], fr, top: float, bot: float) -> List[str]:
    """Problems of a planned diagram, measured on the real font: [] when every text is inside its container and nothing overlaps.
    - every node: all its words are written (hyphen splits aside), no line wider than the text box, the block no taller than the text box
    - every node and label inside the frame's content margins; nodes never overlap each other; a label never overlaps a node or another label
    - an edge label never sits on its own arrow unless it is marked on_line (then the dot is gated: see `dot_in_clear`)"""
    probs: List[str] = []
    left, right = lr(fr)
    for nid, (x, y, w, h) in plan.pos.items():
        mw, mh = node_text_box(plan.variant, w, h)
        ls = plan.lines.get(nid) or []
        if "".join("".join(ls).replace(HYPHEN, "").split()) != "".join(labels[nid].replace(HYPHEN, "").split()):
            probs.append(f"node {nid}: words lost or changed ({' / '.join(ls)!r} for {labels[nid]!r})")
        if widest(cv, ls, plan.size) > mw + 0.5:
            probs.append(f"node {nid}: a line is {widest(cv, ls, plan.size):.0f} wide, the text box {mw:.0f}")
        if len(ls) * plan.size * LH > mh + 0.5:
            probs.append(f"node {nid}: {len(ls)} lines need {len(ls) * plan.size * LH:.0f}, the text box {mh:.0f}")
        if x < left - 1 or x + w > right + 1 or y < top - 1 or y + h > bot + 1:
            probs.append(f"node {nid}: outside the content area")
    rects = list(plan.pos.items())
    for i, (a, ra) in enumerate(rects):
        for b, rb in rects[i + 1:]:
            if _rects_hit(ra, rb):
                probs.append(f"nodes {a} and {b} overlap")
    seen: List[Tuple[Tuple[str, str], Rect]] = []
    for key, lab in plan.labels.items():
        r = lab.rect()
        tw = widest(cv, lab.lines, lab.size)
        if tw + 2 > lab.w or len(lab.lines) * lab.size * 1.15 > lab.h:
            probs.append(f"edge label {key}: text {tw:.0f} x {len(lab.lines) * lab.size * 1.15:.0f} in a pill {lab.w:.0f} x {lab.h:.0f}")
        if r[0] < left - 20 or r[0] + r[2] > right + 20:
            probs.append(f"edge label {key}: outside the content area")
        for n, rn in rects:
            if _rects_hit(r, rn):
                probs.append(f"edge label {key} overlaps node {n}")
        for k2, r2 in seen:
            if _rects_hit(r, r2):
                probs.append(f"edge labels {key} and {k2} overlap")
        seen.append((key, r))
    return probs


def dot_in_clear(lab: LabelBox, x: float, y: float, pad: float = 18.0) -> bool:
    """True when the travelling dot at (x, y) is clear of an edge label's box (the renderer skips the dot where this is False)."""
    r = lab.rect(pad)
    return not (r[0] <= x <= r[0] + r[2] and r[1] <= y <= r[1] + r[3])
