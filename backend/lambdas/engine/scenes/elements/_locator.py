"""The locator inset (R425, S3 maps v2): a small globe in a corner of a PICTURE scene (image, clip, gallery) that says where the place of the narration is.

It is a prop of the host scene, not a scene of its own: `props["locator"] = {"n": "Lisbon", "e": <resolved entity>}`, written by the planner's place-noun pass (engine/place_nouns.py) and carried through the
timeline; the renderer calls `draw_inset` after the host scene has drawn and before the captions. A scene without the prop draws exactly as before. Pure and offline: the entity is resolved when the
pass writes the prop. The globe is centred on the place with its country filled in the theme's accent and a pin; it sits in a corner of the content box away from the watermark rectangle (pinned in
tests/test_watermark_r408.py), the credit line, the platform button column and the caption band, and never over a scene that shows a big word.
"""
import math
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

NAME_MAX = 60
HOSTS = ("image", "clip", "gallery")      # scenes that may carry an inset
SIZE_FRAC = 0.22                          # of the short side (1080 design px): 238
GAP = 20.0
Rect = Tuple[float, float, float, float]


def make(name: str, entity: Dict[str, Any]) -> Dict[str, Any]:
    """The `locator` prop for a place named `name` that resolved to `entity` (what `_resolve.resolve_offline` returns)."""
    return {"n": str(name or "")[:NAME_MAX], "e": dict(entity)}


def sanitize(raw: Any) -> Optional[Dict[str, Any]]:
    """A clean `locator` prop or None (a missing or malformed one is simply not drawn)."""
    if not isinstance(raw, dict) or not isinstance(raw.get("e"), dict):
        return None
    from .maps import _resolved, _s
    got = _resolved({"k": raw["e"]}).get("k")
    if not got:
        return None
    name = _s(raw.get("n"), NAME_MAX) or got.get("n") or ""
    return {"n": name, "e": got}


# ----------------------------------------------------------------------------- where it sits
_WM_FALLBACK = {"16:9": (1618, 993, 1898, 1058), "9:16": (38, 200, 319, 266), "1:1": (38, 38, 319, 104), "4:5": (38, 38, 319, 104)}


def watermark_rect(fr) -> Rect:
    """The rectangle of the forced VideoMK lockup (the widest case of the mark) for this frame: where it always sat (watermark_spec.layout, pinned by tests/test_watermark_r408.py)."""
    try:
        from ... import watermark_spec as ws
        spec = {"mode": "videomk", "style": "lockup", "presence": "always", "end_card": True, "position": "auto", "size": "small", "opacity": ws.DEFAULT_OPACITY}
        r = ws.layout(ws.parse(spec, strict=False), fr, None, True)["rect"]
        return (float(r[0]), float(r[1]), float(r[2]), float(r[3]))
    except Exception:   # noqa: BLE001 - the pinned numbers are the fallback
        return tuple(float(v) for v in _WM_FALLBACK[fr.aspect])   # type: ignore[return-value]


def avoid_rects(fr) -> List[Rect]:
    """What an inset keeps out of (design px): the watermark rectangle, the credit line (top right), the platform button column of a vertical frame."""
    out: List[Rect] = [watermark_rect(fr), (fr.W - 40.0 - 720.0, fr.credit_y - 10.0, fr.W - 40.0, fr.credit_y + 44.0)]
    if fr.aspect == "9:16":
        out.append((fr.W - 130.0, 900.0, float(fr.W), float(fr.H)))
    return out


def size_of(fr) -> float:
    return round(SIZE_FRAC * min(fr.W, fr.H))


def inset_rect(fr, box: Rect) -> Optional[Rect]:
    """The first corner of the content box (bottom right, bottom left, top right, top left) where a square of the inset's size touches no avoided rectangle."""
    d = size_of(fr)
    x0, y0, x1, y1 = box
    if fr.aspect == "9:16":
        x1 = min(x1, fr.W - 130.0 - 12.0)
    avoid = avoid_rects(fr)
    for ax, ay in ((x1 - d, y1 - d), (x0, y1 - d), (x1 - d, y0), (x0, y0)):
        r = (ax, ay, ax + d, ay + d)
        if not any(r[0] < a[2] + GAP and r[2] > a[0] - GAP and r[1] < a[3] + GAP and r[3] > a[1] - GAP for a in avoid):
            return r
    return None


# ----------------------------------------------------------------------------- the globe
@lru_cache(maxsize=6)
def _globe(ent_key: str, d: int, ss: int, theme_name: str) -> Image.Image:
    """The inset's picture (RGBA, d*ss square, a disc): the place centred on a globe with its country filled and a pin."""
    import json
    import numpy as np
    from . import _geo, _mapdraw as MD, _mapdraw2 as M2, _project as P
    from ...theme import get_theme
    th = get_theme(theme_name)
    pal = M2.palette2(th)
    e = json.loads(ent_key)
    ids = MD._id_index()
    rings: List[np.ndarray] = []
    lon = lat = None
    pin = None
    if e["t"] in ("country", "admin1"):
        rings = [r for r in MD._main_rings(e, MD._entity_rings(e))]
        lp = MD._label_point(e)
        if rings:
            allp = np.vstack(rings)
            c_lon, span_lon = MD._circ_extent(allp[:, 0])
            lat, span_lat = float((allp[:, 1].min() + allp[:, 1].max()) / 2), float(allp[:, 1].max() - allp[:, 1].min())
            lon, span = c_lon, max(span_lat, span_lon * math.cos(math.radians(lat)), 1.0)
        elif lp:
            lon, lat, span = lp[0], lp[1], 10.0
    elif e["t"] == "point":
        lon, lat, span, pin = e["lon"], e["lat"], 6.0, (e["lon"], e["lat"])
    else:   # a named stretch of the world
        b = e["box"]
        lon, lat = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        span = max(b[3] - b[1], (b[2] - b[0]) * math.cos(math.radians(lat)), 4.0)
    zoom = max(1.0, min(7.0, 57.3 / (0.95 * max(span, 8.0) * 1.6)))     # the place takes about a third of the globe's width
    if e["t"] == "point":     # a city: the view shows its country and some neighbours (about 34 degrees across)
        zoom = 57.3 / 17.0
    proj = P.Proj("ortho", lon0=float(lon), lat0=max(-70.0, min(70.0, float(lat))))
    S = d * ss
    cv_im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    base = Image.new("RGB", (S, S), pal.ocean_b)
    dr = ImageDraw.Draw(base, "RGBA")
    r0 = S / 2.0
    k = r0 * zoom

    def flat(a):
        out = np.empty_like(a, dtype=np.float64)
        out[:, 0] = r0 + a[:, 0] * k
        out[:, 1] = r0 - a[:, 1] * k
        return out.ravel().tolist()
    outline = proj.sphere_outline()
    if zoom <= 1.001:
        dr.polygon(flat(outline), fill=pal.ocean_b)
    land = MD._project_layer(_geo.layer("land_110"), proj, float(lat), 180.0, 90.0)
    for poly, bb, hole in land:
        dr.polygon(flat(poly), fill=pal.ocean_b if hole else pal.land)
    for poly, bb, hole in MD._project_layer(_geo.layer("adm0_110"), proj, float(lat), 180.0, 90.0, holes=False):
        f = flat(poly)
        dr.line(f + f[:2], fill=pal.border + (200,), width=max(1, ss))
    subj = []
    for ring in rings:
        for piece in proj.ring_pieces(ring):
            if len(piece) >= 3:
                subj.append(flat(piece))
    for f in subj:
        dr.polygon(f, fill=th.accent + (215,))
    for f in subj:
        dr.line(f + f[:2], fill=M2._mix(th.accent, (255, 255, 255), 0.4) + (255,), width=max(1, int(1.8 * ss)))
    if pin is not None:
        x, y, z = proj.forward(pin[0], pin[1])
        px, py = r0 + float(x) * k, r0 - float(y) * k
        rr = 7.5 * ss
        dr.ellipse([px - rr - 3 * ss, py - rr - 3 * ss, px + rr + 3 * ss, py + rr + 3 * ss], fill=(255, 255, 255, 230))
        dr.ellipse([px - rr, py - rr, px + rr, py + rr], fill=th.accent + (255,))
        dr.ellipse([px - rr * 0.35, py - rr * 0.35, px + rr * 0.35, py + rr * 0.35], fill=(255, 255, 255, 255))
    elif e["t"] == "frame":
        pass
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, S - 1, S - 1], fill=255)
    cv_im.paste(base, (0, 0), mask)
    ring = ImageDraw.Draw(cv_im)
    ring.ellipse([1, 1, S - 2, S - 2], outline=(255, 255, 255, 235), width=max(2, int(3.5 * ss)))
    return cv_im


def draw_inset(cv, loc: Dict[str, Any], lt: float, dur: float, theme, ctx) -> None:
    """Draw the inset of a picture scene: it pops in at 0.6 s with a soft overshoot, holds, and leaves 0.35 s before the scene ends."""
    import json
    from ...easing import ease_out_back, ease_out_cubic, progress
    clean = sanitize(loc)
    if clean is None:
        return
    fr = ctx.frame
    r = inset_rect(fr, tuple(float(v) for v in ctx.box))
    if r is None:
        return
    a_in = progress(lt, 0.6, 0.45)
    a_out = 1.0 - progress(lt, max(0.8, dur - 0.35), 0.3)
    a = min(a_in, a_out)
    if a <= 0:
        return
    d = int(size_of(fr))
    g = _globe(json.dumps(clean["e"], sort_keys=True), d, cv.ss, theme.name)
    sc = 0.82 + 0.18 * ease_out_back(a_in, 1.5) if a_in < 1 else 1.0
    side = max(2, int(round(d * sc * cv.ss)))
    cx, cy = (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0
    cv.shadow(cx - d * sc / 2, cy - d * sc / 2, d * sc, d * sc, d * sc / 2, blur=14, dy=6, alpha=0.38 * min(1.0, a))
    img = g if side == g.width else g.resize((side, side), Image.LANCZOS)
    if a < 1.0:
        alpha = img.getchannel("A").point(lambda v: int(v * ease_out_cubic(a)))
        img = img.copy()
        img.putalpha(alpha)
    cv.im.paste(img, (int(round((cx - d * sc / 2) * cv.ss)), int(round((cy - d * sc / 2) * cv.ss))), img)
    name = clean.get("n") or ""
    if name:
        from ... import text_fit
        size, txt, _ = text_fit.fit_line(lambda t, z: cv.measure(t, "semibold", z), name, max_w=d + 20, size=26, min_size=18, where="locator_label")
        w = cv.measure(txt, "semibold", size)
        by = r[1] - size * 1.45 - 8      # above the globe: below it would be the caption band
        from ...canvas import with_alpha
        cv.rrect(cx - w / 2 - 12, by, w + 24, size * 1.45, size * 0.72, fill=with_alpha(theme.bg_top, 0.78 * a), outline=with_alpha(theme.card_outline, a), width=1.2)
        cv.text(cx, by + size * 0.12, txt, "semibold", size, with_alpha(theme.text, a), anchor="ma")
