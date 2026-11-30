"""R235: a generic probe that finds text which does not fit the shape it was drawn in, for ANY scene type (docs/DIAGRAM_TEXT_FIT_2026-11-29.md).

`probe(stype, props, aspect)` renders the scene once, near its end, through the real renderer while every `Canvas.text` and every filled/outlined shape
(`rrect`, `card`, `polygon`) is recorded in design units. Then, for each text:
  - it is the text of the SMALLEST shape (not the whole frame) that contains its centre, and its ink box must lie inside that shape (a 3-unit tolerance), and
  - it must lie inside the frame's content margins.
It reports (stype, text, why). It does not know what a "node" is, so it works for flow, cycle, comparison, timeline, list, ranking and matrix scenes alike; the diagram scene
also has its own exact check (engine/scenes/diagram_fit.check_plan).
"""
import contextlib
import os
import sys
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

from engine.canvas import Canvas  # noqa: E402

TOL = 3.0


@contextlib.contextmanager
def recording():
    rec: Dict[str, List[Any]] = {"text": [], "shape": []}
    o_text, o_rrect, o_card, o_poly = Canvas.text, Canvas.rrect, Canvas.card, Canvas.polygon

    def text(self, x, y, s, weight="regular", size=40, fill=(255, 255, 255, 255), anchor="la", dy=0.0):
        a = int(fill[3]) if len(fill) == 4 else 255
        if s and a >= 128:
            try:
                l, t, r, b = self.d.textbbox((self._s(x), self._s(y)), s, font=self.font(weight, size), anchor=anchor)
                rec["text"].append((s, l / self.ss, t / self.ss, r / self.ss, b / self.ss, size))
            except Exception:
                pass
        return o_text(self, x, y, s, weight, size, fill, anchor, dy)

    def rrect(self, x, y, w, h, r, fill=None, outline=None, width=0):
        if (fill is not None and (len(fill) < 4 or fill[3] > 40)) or outline is not None:
            rec["shape"].append((x, y, x + w, y + h, "rrect"))
        return o_rrect(self, x, y, w, h, r, fill, outline, width)

    def card(self, x, y, w, h, theme, r=28, alpha=1.0, shadow=True):
        if alpha > 0.5:
            rec["shape"].append((x, y, x + w, y + h, "card"))
        return o_card(self, x, y, w, h, theme, r, alpha, shadow)

    def polygon(self, pts, fill):
        if len(fill) < 4 or fill[3] > 40:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            rec["shape"].append((min(xs), min(ys), max(xs), max(ys), "polygon"))
        return o_poly(self, pts, fill)

    Canvas.text, Canvas.rrect, Canvas.card, Canvas.polygon = text, rrect, card, polygon
    try:
        yield rec
    finally:
        Canvas.text, Canvas.rrect, Canvas.card, Canvas.polygon = o_text, o_rrect, o_card, o_poly


def problems(rec: Dict[str, List[Any]], W: float, H: float, margin_x: float = 0.0) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    big = 0.55 * W * H
    for s, l, t, r, b, size in rec["text"]:
        if l < margin_x - TOL or r > W - margin_x + TOL or t < -TOL or b > H + TOL:
            out.append((s, f"outside the frame/margins ({l:.0f},{t:.0f},{r:.0f},{b:.0f})"))
            continue
        cx, cy = (l + r) / 2, (t + b) / 2
        best = None
        for x0, y0, x1, y1, kind in rec["shape"]:
            if x0 <= cx <= x1 and y0 <= cy <= y1 and (x1 - x0) * (y1 - y0) < big and (x1 - x0) >= (r - l) * 0.5 and (y1 - y0) >= (b - t) * 0.5:
                area = (x1 - x0) * (y1 - y0)
                if best is None or area < best[0]:
                    best = (area, x0, y0, x1, y1)
        if best is None:
            continue
        _, x0, y0, x1, y1 = best
        if l < x0 - TOL or r > x1 + TOL or t < y0 - TOL or b > y1 + TOL:
            out.append((s, f"spills out of its shape: text ({l:.0f},{t:.0f},{r:.0f},{b:.0f}) shape ({x0:.0f},{y0:.0f},{x1:.0f},{y1:.0f})"))
    return out


def probe(stype: str, props: Dict[str, Any], aspect: str = "16:9", lt: float = 7.5, dur: float = 8.0, theme: str = "midnight") -> List[Tuple[str, str]]:
    from tests.element_utils import render
    from engine.frame import Frame

    fr = Frame.parse(aspect, "1080p")
    with recording() as rec:
        render(stype, props, lt, dur, theme, captions=False, aspect=aspect)
    return problems(rec, fr.W, fr.H, 0.0)


# ----------------------------------------------------------------------------- no word lost
SKIP_KEYS = {"id", "from", "to", "kind", "style", "accent", "icon", "icons", "type", "unit", "color", "prefix", "lang", "language", "emphasis", "cues", "side", "reply", "x", "y",
             "alt", "photos", "image_queries", "user_clip", "fit", "photo", "word", "words", "code", "value", "values", "delta", "n", "year"}


def texts_of(o: Any, key: str = "") -> List[str]:
    """The strings of sanitized props that a viewer is meant to read: not ids, looks or edge endpoints (an edge is [from, to, label]: only its label)."""
    out: List[str] = []
    if isinstance(o, str):
        if key not in SKIP_KEYS and len(o.strip()) >= 3:
            out.append(o)
    elif isinstance(o, list):
        if o and all(isinstance(x, list) for x in o):
            for x in o:
                out += [y for y in x[2:] if isinstance(y, str)]
        else:
            for x in o:
                out += texts_of(x, key)
    elif isinstance(o, dict):
        for k, v in o.items():
            out += texts_of(v, k)
    return out


def _norm(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum())


def lost_words(props: Dict[str, Any], rec: Dict[str, List[Any]]) -> List[str]:
    """Words of the props' texts that were drawn nowhere (a split with a hyphen across lines is fine; a line cut or an ellipsis is not)."""
    blob = _norm("".join(t[0] for t in rec["text"]))
    lost: List[str] = []
    for t in texts_of(props):
        for w in t.replace("\u2026", " ").split():
            n = _norm(w)
            if n and n not in blob:
                lost.append(w)
    return lost


def probe_words(stype: str, props: Dict[str, Any], aspect: str = "16:9", lt: float = 7.5, dur: float = 8.0) -> List[str]:
    from tests.element_utils import render

    with recording() as rec:
        render(stype, props, lt, dur, "midnight", captions=False, aspect=aspect)
    return lost_words(props, rec)
