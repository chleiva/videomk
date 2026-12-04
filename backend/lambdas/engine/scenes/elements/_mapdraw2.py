"""Maps v2 (R425, S3): the full-bleed map scene. Only reached when a map scene carries `v2: true` (the knob `maps_v2_on` writes it); every other map draws exactly as before (`_mapdraw`).

What is different from the v1 card (docs/MAPS_V2_R425.md):
  * the map fills the whole frame (no beige card); its palette comes from the active theme, dark or light; the content box above the caption band holds every label, chip and pin;
  * the SUBJECT (the countries or areas the narration is about, including the `focus` ones that are not in the list) is filled and outlined with a glow, the neighbours are muted;
  * coast (the land outline with a shore halo), lakes and rivers (Natural Earth 1:50m / 1:110m, public domain, rivers_*.npz and lakes_*.npz) and a faint graticule;
  * the camera is a van Wijk and Nuij (2003) smooth zoom-and-pan from the REGION to the subject (never from the whole world, unless the narration is global);
  * labels: greedy placement by priority (subject, named places, neighbours, cities), at most N, never overlapping each other, the title, the caption, the platform button column or
    the frame edge; all text is sized through `text_fit` (the shared text-fit guarantee);
  * pins drop with a soft bounce, routes draw with a moving head;
  * a map that has nothing it can draw (every place unresolved) NEVER draws an empty world: it logs `MAPS_V2_UNRESOLVED`, counts it, and draws the card the old fallback would, so the repair
    path (`maps.retype_signal`) can retype the beat before render.
Pure functions of (props, scene time, frame, theme): chunk-parallel renders agree. Offline: nothing here touches the network.
"""
import json
import logging
import math
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from ... import text_fit
from ...canvas import Canvas, with_alpha, partial_polyline
from ...easing import ease_in_out_cubic, ease_out_back, ease_out_cubic, progress, smoothstep
from ...theme import Theme
from . import _geo, _mapdraw as MD, _project as P, _resolve as R

log = logging.getLogger(__name__)
RHO = 1.42                  # van Wijk and Nuij: the average of their user study (Mapbox flyTo uses 1.42 too)
CAM_MAX_S = 2.3             # the fly-in lasts at most this long (shorter in a short scene)
LABEL_MAX = {"16:9": 10, "1:1": 8, "4:5": 8, "9:16": 7}
PAD = 6.0                   # design px kept clear around every label
STATS = {"unresolved": 0, "dropped_labels": 0, "drawn": 0}
Color = Tuple[int, ...]
Rect = Tuple[float, float, float, float]


def stats() -> Dict[str, int]:
    return dict(STATS)


# ----------------------------------------------------------------------------- palette (from the active theme)
def _mix(a, b, t: float) -> Tuple[int, int, int]:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))   # type: ignore[return-value]


def _lum(c) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


@dataclass(frozen=True)
class Pal:
    light: bool
    ocean_a: Color      # top of the sea gradient
    ocean_b: Color
    land: Color         # the muted land every country gets
    land_far: Color     # land far from the subject is not separate: kept for the shore halo
    border: Color
    coast: Color
    halo: Color         # the light shore glow on the water
    river: Color
    lake: Color
    grat: Color
    void: Color         # outside a globe
    text: Color
    text_halo: Color
    fill_a: float       # subject fill opacity
    soft_a: float       # a focus subject that is only context (the country of a pinned city)


def palette2(th: Theme) -> Pal:
    light = _lum(th.bg_top) > 140
    if light:
        sea_a, sea_b = _mix((255, 255, 255), th.accent2, 0.15), _mix((255, 255, 255), th.accent2, 0.24)
        land = _mix(th.bg_top, (255, 255, 255), 0.55)
        return Pal(True, sea_a, sea_b, land, land, _mix(land, th.text, 0.30), _mix(sea_b, th.text, 0.38), _mix(sea_a, (255, 255, 255), 0.55), _mix(sea_b, th.accent2, 0.55),
                   _mix(sea_a, th.accent2, 0.18), th.text, _mix(sea_b, th.text, 0.12), th.text, (255, 255, 255), 0.40, 0.16)
    sea_a, sea_b = _mix(th.bg_top, th.accent, 0.10), _mix(th.bg_bottom, th.accent, 0.06)
    land = _mix(_mix(sea_a, sea_b, 0.5), (255, 255, 255), 0.17)
    return Pal(False, sea_a, sea_b, land, land, _mix(land, (255, 255, 255), 0.26), _mix(sea_b, (255, 255, 255), 0.42), _mix(sea_b, th.accent2, 0.22), _mix(sea_b, th.accent2, 0.62),
               _mix(sea_b, th.accent2, 0.30), (255, 255, 255), _mix(sea_a, (0, 0, 0), 0.35), th.text, _mix(sea_a, (0, 0, 0), 0.25), 0.46, 0.18)


@lru_cache(maxsize=4)
def _sea(w: int, h: int, a: Color, b: Color) -> Image.Image:
    t = np.linspace(0.0, 1.0, h)[:, None, None]
    arr = (np.array(a, np.float32) * (1 - t) + np.array(b, np.float32) * t) * np.ones((1, w, 1), np.float32)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


# ----------------------------------------------------------------------------- the camera (van Wijk and Nuij 2003)
def van_wijk(u1: float, w0: float, w1: float, rho: float = RHO):
    """Smooth zoom and pan from a view of width `w0` to one of width `w1` whose centres are `u1` apart. Returns (S, at) with at(s) -> (u, w) for s in [0, S]: how far along the straight
    line between the centres the view is, and how wide it is. The path keeps the perceived speed constant: it zooms out while it pans, so a long move never blurs."""
    if u1 <= 1e-9 * max(w0, w1):
        k = math.log(w1 / w0)
        S = abs(k) / rho
        return S, (lambda s: (0.0, w0 * math.exp(k * (min(1.0, s / S) if S > 1e-9 else 1.0))))
    r2, r4 = rho * rho, rho ** 4
    b0 = (w1 * w1 - w0 * w0 + r4 * u1 * u1) / (2 * w0 * r2 * u1)
    b1 = (w1 * w1 - w0 * w0 - r4 * u1 * u1) / (2 * w1 * r2 * u1)
    r0 = math.log(math.sqrt(b0 * b0 + 1) - b0)
    r1 = math.log(math.sqrt(b1 * b1 + 1) - b1)
    S = (r1 - r0) / rho

    def at(s: float):
        u = w0 / r2 * math.cosh(r0) * math.tanh(rho * s + r0) - w0 / r2 * math.sinh(r0)
        w = w0 * math.cosh(r0) / math.cosh(rho * s + r0)
        return u, w
    return S, at


# ----------------------------------------------------------------------------- model
@dataclass
class Lab:
    text: str
    kind: str                     # subject | region | pin | nb | city | path
    prio: int
    ax: float                     # anchor, screen px at the final camera
    ay: float
    plane: Tuple[float, float]
    size: float
    weight: str = "semibold"
    sub: str = ""
    idx: int = -1                 # reveal index (cue) of the thing it names; -1: after the camera settles
    pin_r: float = 0.0
    rect: Optional[Rect] = None   # placed rectangle (final camera, design px)
    off: Tuple[float, float] = (0.0, 0.0)   # top-left of the rect relative to the anchor
    w: float = 0.0
    h: float = 0.0
    align: str = "c"
    must: bool = False
    leader: bool = False          # the label sits away from its marker: a thin line joins them
    ref: int = -1                 # index into model.regions (subject, region) or model.pins (pin)
    dy: float = 0.0               # the anchor of a pin label is its head, this far above the tip
    zone: Optional[Rect] = None   # what the marker itself covers (labels of other items keep out of it)


@dataclass
class Layers:
    land: List[Tuple[np.ndarray, Tuple[float, float, float, float]]]
    lakes: List[Tuple[np.ndarray, Tuple[float, float, float, float]]]
    rivers: List[Tuple[np.ndarray, Tuple[float, float, float, float], int]]
    borders: List[Tuple[np.ndarray, Tuple[float, float, float, float]]]
    adm1: List[Tuple[np.ndarray, Tuple[float, float, float, float]]]
    grat: List[np.ndarray]
    outline: np.ndarray


@dataclass
class Model2:
    key: str
    mode: str
    W: int
    H: int
    box: Rect
    k: float
    aspect_landscape: bool
    proj: P.Proj
    level: str
    layers: Layers
    regions: List[MD.Item]
    pins: List[MD.Item]
    paths: List[MD.Path]
    c0: Tuple[float, float]
    c1: Tuple[float, float]
    w0: float
    w1: float
    centre_px: Tuple[float, float]
    flight: Any
    labels: List[Lab]
    title_lines: List[str]
    title_size: float
    chip: Rect
    foot_lines: List[str]
    foot_size: float
    foot: Rect
    note: Rect
    avoid: List[Rect]
    vis_deg: float
    empty: bool = False
    unresolved: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    global_view: bool = False
    title: str = ""
    caption: str = ""

    @property
    def s1(self) -> float:
        return self.W / self.w1


def _ents(spec: Dict[str, Any], role: str, name: str) -> Optional[R.Entity]:
    """`_mapdraw._ents` plus the offline gazetteer of straits, canals and seas (v2 only)."""
    got = MD._ents(spec, role, name)
    if got is not None:
        return got
    try:
        return R.resolve_marine(name, role)
    except R.ResolveError:
        return None


def _m(text: str, weight: str, size: float) -> float:
    return MD._measure(text, weight, size)


def display_name(meta) -> str:
    """The name a map writes for a country: Natural Earth's NAME when it is short; else the longest English alias of the resolver that is short ("people's republic of china" -> "China", "united states of america" -> "United States")."""
    name = str(meta[_geo.A0_NAME])
    if len(name) <= 16:
        return name
    al = [a for a in R.COUNTRY_ALIASES.get(str(meta[_geo.A0_ID]), []) if 4 <= len(a) <= 16 and len(a) < len(name)]
    if al:
        return max(al, key=len).title().replace("'S", "'s")
    return name


def _country_at(lon: float, lat: float) -> Optional[int]:
    """Index (in adm0_50) of the country that holds the point (a coastal city sits a hair outside the simplified coast: a few nearby points are tried too); None at sea."""
    for dx, dy in ((0.0, 0.0), (0.12, 0.0), (-0.12, 0.0), (0.0, 0.12), (0.0, -0.12), (0.3, 0.1), (-0.3, 0.1), (0.1, 0.3), (0.1, -0.3), (0.3, 0.0), (-0.3, 0.0), (0.0, 0.3), (0.0, -0.3)):
        got = _country_at_exact(lon + dx, lat + dy)
        if got is not None:
            return got
    return None


def _country_at_exact(lon: float, lat: float) -> Optional[int]:
    lay = _geo.layer("adm0_50")
    for r in np.nonzero((lay.bbox[:, 0] <= lon) & (lay.bbox[:, 2] >= lon) & (lay.bbox[:, 1] <= lat) & (lay.bbox[:, 3] >= lat) & (~lay.hole))[0]:
        ring = lay.ring(int(r))
        x, y = ring[:, 0], ring[:, 1]
        x2, y2 = np.roll(x, -1), np.roll(y, -1)
        cond = ((y > lat) != (y2 > lat)) & (lon < (x2 - x) * (lat - y) / np.where(y2 == y, 1e-12, y2 - y) + x)
        if int(cond.sum()) % 2 == 1:
            return int(lay.feat[int(r)])
    return None


def _project_lines(layer: _geo.Layer, proj: P.Proj, c_lat: float, half_lon: float, half_lat: float, max_rank: int):
    out = []
    for r in range(layer.n_rings):
        rank = int(layer.meta[int(layer.feat[r])][1])
        if rank > max_rank or not MD._ring_in_window(layer.bbox[r], proj, c_lat, half_lon, half_lat):
            continue
        for piece in proj.line_pieces(layer.ring(r)):
            if len(piece) >= 2:
                out.append((piece.astype(np.float32), MD._bbox(piece), rank))
    return out


def _avoid_zones(W: int, H: int, fr_aspect: str, box: Rect) -> List[Rect]:
    """Rectangles (design px) labels must stay out of, besides the title and caption chips: the platform button column of a vertical frame."""
    zones: List[Rect] = []
    if fr_aspect == "9:16":
        zones.append((950.0, box[1], float(W), box[3]))
    return zones


def _fit_title(text: str, max_w: float, start: float, max_lines: int, min_size: float) -> Tuple[float, List[str]]:
    res = text_fit.fit_block(lambda t, z: _m(t, "semibold", z), text, max_w=max_w, max_h=start * 1.25 * max_lines + 4, start=start, min_size=min_size, line_height=1.2, max_lines=max_lines, where="map_title")
    return res.size, res.lines


def build(key: str, W: int, H: int, box: Rect, k: float, aspect: str) -> Model2:
    return _build(key, int(W), int(H), tuple(float(x) for x in box), float(k), aspect)


@lru_cache(maxsize=6)
def _build(key: str, W: int, H: int, box: Rect, k: float, aspect: str) -> Model2:
    spec = json.loads(key)
    mode = spec["mode"]
    landscape = aspect == "16:9"
    notes: List[str] = []
    unresolved: List[str] = []
    fit: List[np.ndarray] = []
    regions_e: List[Tuple[int, str, R.Entity, str]] = []     # (idx, name, entity, role) role: region | subject | context
    pins_e: List[Tuple[int, str, str, R.Entity, bool]] = []
    route_e: List[int] = []
    arcs_e: List[Tuple[int, int, int, str]] = []

    def pin_entity(name: str, sub: str = "", idx: int = 0, small: bool = False) -> Optional[int]:
        e = _ents(spec, "point", name)
        if e is None or e["t"] != "point":
            unresolved.append(name)
            return None
        pins_e.append((idx, name, sub, e, small))
        fit.append(np.array([[e["lon"], e["lat"]]]))
        return len(pins_e) - 1

    if mode == "regions":
        for i, name in enumerate(spec.get("regions", [])):
            e = MD._ents(spec, "shape", name)
            if e is None or e["t"] not in ("country", "admin1"):
                unresolved.append(name)
                continue
            regions_e.append((i, name, e, "region"))
    elif mode == "focus":
        only = len(spec.get("focus", [])) == 1
        for i, name in enumerate(spec.get("focus", [])):
            e = _ents(spec, "any", name)
            if e is None:
                unresolved.append(name)
                continue
            if e["t"] in ("country", "admin1"):
                regions_e.append((0 if only else i, name, e, "subject"))
            elif e["t"] == "point":
                pins_e.append((0 if only else i, name, "", e, False))
                fit.append(np.array([[e["lon"], e["lat"]]]))
            elif e["t"] == "frame":
                b = e["box"]
                fit.append(np.array([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]], [(b[0] + b[2]) / 2, b[1]], [(b[0] + b[2]) / 2, b[3]], [b[0], (b[1] + b[3]) / 2], [b[2], (b[1] + b[3]) / 2]]))
                if e.get("pin"):       # a strait or a sea of the gazetteer: the frame and a pin on the place itself
                    pins_e.append((0 if only else i, str(e.get("n") or name), "", {"t": "point", "lon": e["pin"][0], "lat": e["pin"][1], "n": e.get("n") or name}, False))
    elif mode == "points":
        for i, (name, sub) in enumerate(spec.get("points", [])):
            pin_entity(name, sub, i)
    elif mode == "route":
        for i, name in enumerate(spec.get("stops", [])):
            kk = pin_entity(name, "", i)
            if kk is not None:
                route_e.append(kk)
    elif mode == "arcs":
        seen: Dict[str, int] = {}
        for i, arc in enumerate(spec.get("arcs", [])):
            a, b, lab = arc[0], arc[1], (arc[2] if len(arc) > 2 else "")
            ids = []
            for nm in (a, b):
                if nm not in seen:
                    kk = pin_entity(nm, "", i, small=True)
                    if kk is None:
                        break
                    seen[nm] = kk
                ids.append(seen[nm])
            if len(ids) == 2:
                arcs_e.append((i, ids[0], ids[1], lab))
    if mode != "focus":
        for name in spec.get("focus", []):       # the subject of a map of its neighbours: outlined and tinted even though it is not in the list
            e = MD._ents(spec, "any", name)
            if e is None:
                continue
            if e["t"] in ("country", "admin1"):
                regions_e.append((-1, name, e, "subject"))
            elif e["t"] == "point":
                fit.append(np.array([[e["lon"], e["lat"]]]))
            elif e["t"] == "frame":
                b = e["box"]
                fit.append(np.array([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]], [(b[0] + b[2]) / 2, b[1]], [(b[0] + b[2]) / 2, b[3]]]))
    for _, _, e, _ in regions_e:
        for r in MD._main_rings(e, MD._entity_rings(e)):
            fit.append(MD._thin(r))
    pin_ll = [np.array([e["lon"], e["lat"]]) for _, _, _, e, _ in pins_e]
    route_ll: List[np.ndarray] = []
    sea = spec.get("sea") if isinstance(spec.get("sea"), list) and len(spec.get("sea")) == max(0, len(route_e) - 1) and len(route_e) == len(spec.get("stops", [])) else []   # R492 (4): per leg a way by sea, "arc", or None
    bowed: set = set()
    for kk, (a, b) in enumerate(zip(route_e, route_e[1:])):
        leg = sea[kk] if sea else None
        if isinstance(leg, list) and len(leg) >= 2:
            from . import _searoute
            gc = np.array(_searoute.densify(leg), np.float64)
        else:
            gc = P.great_circle(pin_ll[a][0], pin_ll[a][1], pin_ll[b][0], pin_ll[b][1], 4.0)
            if leg == "arc":
                bowed.add(kk)
        route_ll.append(gc)
        fit.append(gc[:: max(1, len(gc) // 6)])
    arc_ll: List[np.ndarray] = []
    for _, a, b, _ in arcs_e:
        gc = P.great_circle(pin_ll[a][0], pin_ll[a][1], pin_ll[b][0], pin_ll[b][1], 4.0)
        arc_ll.append(gc)
        fit.append(gc[:: max(1, len(gc) // 6)])

    # a pinned city (or several in one country) shows its country, softly, as context
    if not any(r for r in regions_e if r[3] in ("region", "subject")) and pins_e:
        cs = {_country_at(float(p[0]), float(p[1])) for p in pin_ll}
        if len(cs) == 1 and None not in cs:
            ci = int(next(iter(cs)))
            m0 = _geo.layer("adm0_50").meta[ci]
            ent = {"t": "country", "id": m0[_geo.A0_ID], "n": m0[_geo.A0_NAME]}
            regions_e.append((-1, str(m0[_geo.A0_NAME]), ent, "context"))
    empty = not fit and not regions_e
    if not fit:
        fit.append(np.array([[-170, -55], [170, -55], [170, 75], [-170, 75]]))
    allp = np.vstack(fit)
    pure_points = not any(r[3] != "context" for r in regions_e) and not spec.get("focus") and bool(pins_e)
    min_span_deg = 12.0 if pure_points else 2.0

    proj, level, s_deg = MD.choose_projection(allp)
    c_lon, span_lon = MD._circ_extent(allp[:, 0])
    c_lat = float((allp[:, 1].min() + allp[:, 1].max()) / 2.0)
    global_view = proj.kind == "equalearth" or s_deg >= 100

    # ---- layout of the frame: the box holds everything; the title and the caption take a band each
    bl, bt, br, bb = box
    pad_in = 12.0
    ux1 = br - (max(0.0, 130.0 - (W - br)) if aspect == "9:16" else 0.0)
    ux0, uy0, uy1 = bl, bt, bb
    t_size, t_lines, chip = 0.0, [], (0.0, 0.0, 0.0, 0.0)
    title, caption = spec.get("title", ""), spec.get("caption", "")
    max_chip_w = (ux1 - ux0) * (0.62 if landscape else 0.96)
    if title:
        t_size, t_lines = _fit_title(title, max_chip_w - 76, 50 * k, 2, 30.0)
        tw = max(_m(l, "semibold", t_size) for l in t_lines)
        chip = (ux0, uy0, ux0 + tw + 76, uy0 + len(t_lines) * t_size * 1.2 + 30)
    f_size, f_lines, foot = 0.0, [], (0.0, 0.0, 0.0, 0.0)
    if caption:
        f_size, f_lines = _fit_title(caption, max_chip_w - 52, 30 * k, 2, 22.0)
        fw = max(_m(l, "regular", f_size) for l in f_lines)
        fh = len(f_lines) * f_size * 1.2 + 22
        foot = (ux0, uy1 - fh, ux0 + fw + 52, uy1)
    note_size = max(22.0, 22 * k)
    note = (0.0, 0.0, 0.0, 0.0)
    if regions_e and any(r[3] != "context" for r in regions_e):
        nw = _m(MD.note_text(key), "regular", note_size)
        note = (ux1 - nw - 8, uy1 - note_size * 1.2 - 4, ux1, uy1)
    fit_top = uy0 + ((chip[3] - uy0) + 16 if chip[2] > chip[0] else 0.0)
    fit_bot = uy1 - ((uy1 - foot[1]) + 16 if foot[2] > foot[0] else (note_size * 1.2 + 14 if note[2] > note[0] else 0.0))
    fit_l, fit_r = ux0 + pad_in, ux1 - pad_in
    if not landscape:
        fit_top, fit_bot = min(fit_top, fit_bot - 200), max(fit_bot, fit_top + 200)
    rw, rh = fit_r - fit_l, fit_bot - fit_top
    centre_px = (fit_l + rw / 2, fit_top + rh / 2)

    # ---- camera: end fit
    px, py, pz = proj.forward(allp[:, 0], allp[:, 1])
    ok = pz >= 0
    pts = np.stack([px[ok], py[ok]], axis=1) if ok.any() else np.array([[0.0, 0.0], [0.1, 0.1]])
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    ls = proj.local_scale()
    bw, bh = max(hi[0] - lo[0], min_span_deg * ls), max(hi[1] - lo[1], min_span_deg * ls * rh / rw)
    scale1 = min(rw / (bw * 1.16), rh / (bh * 1.16))
    cx1, cy1 = float((lo[0] + hi[0]) / 2), float((lo[1] + hi[1]) / 2)
    w1 = W / scale1
    vis_deg = max(float(s_deg), min_span_deg)        # how big the content is, in degrees (rivers, cities and the length of the flight follow it)
    # start: the region around the subject (never the world, unless the narration is global)
    if global_view:
        zf = 1.12
    elif proj.kind == "ortho":
        zf = 1.35
    else:
        start_deg = min(75.0, max(28.0, vis_deg * 2.6))
        zf = min(4.0, max(1.3, start_deg / max(vis_deg, 1e-6)))
    w0 = w1 * zf
    c0 = (cx1, cy1)
    if not global_view and proj.kind != "ortho":     # a quarter of the way toward the middle of the continent: a real pan, not only a zoom
        cont = _continent_centre(regions_e, pins_e, allp)
        if cont is not None:
            x, y, z = proj.forward(cont[0], cont[1])
            if float(z) >= 0 and np.isfinite(x) and np.isfinite(y):
                dx, dy = float(x) - cx1, float(y) - cy1
                dist = math.hypot(dx, dy)
                lim = 0.22 * w0
                f = min(1.0, lim / dist) * 0.30 if dist > 1e-9 else 0.0
                c0 = (cx1 + dx * f, cy1 + dy * f)
    u1 = math.hypot(c0[0] - cx1, c0[1] - cy1)
    flight = van_wijk(u1, w0, w1)

    # ---- geometry in the plane, windowed to the START view
    half_lat = max(12.0, (allp[:, 1].max() - allp[:, 1].min()) * 1.2) * zf
    half_lon = max(14.0, span_lon * 1.2) / max(0.35, math.cos(math.radians(min(70.0, abs(c_lat))))) * zf
    if not landscape:
        asp = H / max(1.0, float(W))
        half_lat *= max(1.0, asp / 0.55)
        half_lon *= max(1.0, 0.55 / asp)
    half_lat, half_lon = min(half_lat, 58.0), min(half_lon, 110.0)     # (a window that reaches a pole lets Antarctica project into a wedge that covers the sea)
    land = MD._project_layer(_geo.layer(f"land_{level}"), proj, c_lat, half_lon, half_lat)
    a0 = _geo.layer(f"adm0_{level}")
    borders = [(p, bb) for p, bb, h in MD._project_layer(a0, proj, c_lat, half_lon, half_lat, holes=False)]
    lakes = [(p, bb) for p, bb, h in MD._project_layer(_geo.layer(f"lakes_{level}"), proj, c_lat, half_lon, half_lat, holes=False)]
    rivers = _project_lines(_geo.layer(f"rivers_{level}"), proj, c_lat, half_lon, half_lat, 9 if level == "50" else 99) if vis_deg <= 70 and proj.kind != "ortho" else []
    grat_step = 30 if s_deg > 100 else 15 if s_deg > 55 else 10 if s_deg > 28 else 5 if s_deg > 12 else 2 if s_deg > 5 else 1
    grat = [g.astype(np.float32) for g in proj.graticule(grat_step, span=0 if proj.kind in ("equalearth", "ortho") else max(10.0, s_deg * 1.4 * zf))]
    outline = proj.sphere_outline().astype(np.float32)
    adm1_rows: List[Tuple[np.ndarray, Tuple[float, float, float, float]]] = []
    if s_deg <= 60:
        cids = {e["id"] if e["t"] == "country" else e.get("c") for _, _, e, _ in regions_e}
        l1 = _geo.layer("adm1")
        for fi, mm in enumerate(l1.meta):
            if mm[_geo.A1_ADM0] in cids:
                for rr, h in l1.rings_of(fi):
                    if not h:
                        for piece in proj.ring_pieces(rr):
                            if len(piece) >= 3:
                                adm1_rows.append((piece.astype(np.float32), MD._bbox(piece)))
    layers = Layers(land, lakes, rivers, borders, adm1_rows, grat, outline)

    # ---- items
    regions: List[MD.Item] = []
    for idx, name, e, role in regions_e:
        it = MD.Item("region", name, idx=idx, soft=(role == "context"))
        it.sub = role      # (reuses the `sub` slot for the role: region | subject | context)
        it.eid = e["id"] if e["t"] == "country" else str(e.get("c") or "")
        for ring, hole in MD._entity_rings(e):
            for piece in proj.ring_pieces(ring):
                if len(piece) >= 3:
                    it.polys.append((piece.astype(np.float32), hole))
        lp = MD._label_point(e)
        if lp is not None:
            x, y, z = proj.forward(lp[0], lp[1])
            if float(z) >= 0:
                it.anchor = (float(x), float(y))
        if it.anchor is None and it.polys:
            big = max((p for p, h in it.polys if not h), key=len)
            it.anchor = (float(big[:, 0].mean()), float(big[:, 1].mean()))
        if it.polys:
            regions.append(it)
    pins: List[MD.Item] = []
    for idx, name, sub, e, small in pins_e:
        x, y, z = proj.forward(e["lon"], e["lat"])
        it = MD.Item("pin", name, sub=sub, idx=idx, small=small)
        it.anchor = (float(x), float(y)) if float(z) >= 0 else None
        pins.append(it)
    paths: List[MD.Path] = []
    for kk, ll in enumerate(route_ll):
        if kk in bowed:   # R492 (4): two ports with no way by sea on the grid: a bowed line, which reads as a link and not as the way taken (as the arcs mode draws it)
            bow = MD._arc_plane(proj, tuple(pin_ll[route_e[kk]]), tuple(pin_ll[route_e[kk + 1]]))
            if len(bow) >= 2:
                paths.append(MD.Path(bow, route_e[kk], route_e[kk + 1], kk + 1))
                continue
        pcs = proj.line_pieces(ll)
        if pcs:
            paths.append(MD.Path(max(pcs, key=len), route_e[kk], route_e[kk + 1], kk + 1))
    for i, a, b, lab in arcs_e:
        ptsx = MD._arc_plane(proj, tuple(pin_ll[a]), tuple(pin_ll[b]))
        if len(ptsx) >= 2:
            p = MD.Path(ptsx, a, b, i, label=lab)
            if lab:
                p.label_anchor = (float(ptsx[len(ptsx) // 2][0]), float(ptsx[len(ptsx) // 2][1]))
            paths.append(p)

    m = Model2(key, mode, W, H, box, k, landscape, proj, level, layers, regions, pins, paths, c0, (cx1, cy1), w0, w1, centre_px, flight, [], t_lines, t_size, chip, f_lines, f_size, foot, note,
               _avoid_zones(W, H, aspect, box), vis_deg, empty, unresolved, notes, global_view, title, caption)
    _place_labels(m, aspect, ls)
    return m


_CONT = {"Asia": "asia", "Europe": "europe", "Africa": "africa", "North America": "north america", "South America": "south america", "Oceania": "oceania"}


def _continent_centre(regions_e, pins_e, allp) -> Optional[Tuple[float, float]]:
    cont = None
    for _, _, e, _ in regions_e:
        if e["t"] == "country":
            i = _id_row(e["id"])
            if i is not None:
                cont = _geo.layer("adm0_50").meta[i][_geo.A0_CONT]
                break
    if cont is None:
        ci = _country_at(float(allp[:, 0].mean()), float(allp[:, 1].mean()))
        if ci is not None:
            cont = _geo.layer("adm0_50").meta[ci][_geo.A0_CONT]
    box = R.FRAMES.get(_CONT.get(cont or "", ""))
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0) if box else None


def _id_row(cid: str) -> Optional[int]:
    return MD._id_index()["adm0_50"].get(cid)


# ----------------------------------------------------------------------------- labels (greedy, by priority)
def _inter(a: Rect, b: Rect, gap: float = 0.0) -> bool:
    return a[0] < b[2] + gap and a[2] > b[0] - gap and a[1] < b[3] + gap and a[3] > b[1] - gap


def _place_labels(m: Model2, aspect: str, ls: float) -> None:
    k = m.k
    cx, cy = m.c1
    s1 = m.s1
    X0, Y0 = m.centre_px

    def tf(p):
        return X0 + (p[0] - cx) * s1, Y0 - (p[1] - cy) * s1
    bl, bt, br, bb = m.box
    ux1 = br - (max(0.0, 130.0 - (m.W - br)) if aspect == "9:16" else 0.0)
    safe: Rect = (bl + 4, bt + 4, ux1 - 4, bb - 4)
    obstacles: List[Rect] = [r for r in (m.chip, m.foot, m.note) if r[2] > r[0]] + list(m.avoid)
    pin_r = MD._PIN_R * k
    labs: List[Lab] = []
    # priority 0: the subject and the named regions; 1: named pins and route labels; 2: neighbours; 3: cities
    for i, it in enumerate(m.regions):
        if it.anchor is None or it.sub == "context":
            continue
        ax, ay = tf(it.anchor)
        labs.append(Lab(it.name, "subject" if it.sub == "subject" else "region", 0, ax, ay, it.anchor, 56 * k if it.sub == "subject" else 46 * k, idx=it.idx, must=True, ref=i))
    for i, it in enumerate(m.pins):
        if it.anchor is None:
            continue
        ax, ay = tf(it.anchor)
        r = pin_r * (0.72 if it.small else 1.0)
        labs.append(Lab(it.name, "pin", 1, ax, ay - 1.7 * r, it.anchor, 42 * k, sub=it.sub, idx=it.idx, pin_r=r, must=True, ref=i, dy=-1.7 * r,
                        zone=(ax - r - 6, ay - 2.7 * r - 6, ax + r + 6, ay + 6)))
    named = {l.text.lower() for l in labs}
    crowded = len(labs) >= 4
    if not m.global_view and m.proj.kind != "ortho":
        a0 = _geo.layer("adm0_50")
        vx0, vy0 = cx - X0 / s1, cy - (m.H - Y0) / s1
        vx1, vy1 = cx + (m.W - X0) / s1, cy + Y0 / s1
        widest: Dict[int, float] = {}
        for r in range(a0.n_rings):                      # the widest ring of every country (degrees)
            if not a0.hole[r]:
                bb_ = a0.bbox[r]
                widest[int(a0.feat[r])] = max(widest.get(int(a0.feat[r]), 0.0), float(bb_[2] - bb_[0]))
        cands = []
        diag = math.hypot(safe[2] - safe[0], safe[3] - safe[1])
        for ci, meta in enumerate(a0.meta):
            nm = display_name(meta)
            if nm.lower() in named or str(meta[_geo.A0_NAME]).lower() in named:
                continue
            x, y, z = m.proj.forward(float(meta[_geo.A0_LX]), float(meta[_geo.A0_LY]))
            if not (float(z) >= 0 and vx0 <= float(x) <= vx1 and vy0 <= float(y) <= vy1):
                continue
            sx, sy = tf((float(x), float(y)))
            if not (safe[0] + 30 < sx < safe[2] - 30 and safe[1] + 30 < sy < safe[3] - 30):
                continue
            wpx = widest.get(ci, 0.0) * ls * s1
            dist = math.hypot(sx - X0, sy - Y0)
            if dist > 0.36 * diag:                         # a neighbour is near the subject: a country across the page is not a neighbour
                continue
            cands.append((dist, nm, (float(x), float(y)), sx, sy, wpx))
        cands.sort(key=lambda c: c[0])
        for _, nm, plane, sx, sy, wpx in cands[: (1 if crowded else 6)]:
            size = 32 * k
            if wpx >= 0.55 * _m(nm, "semibold", size):   # only a country wide enough on screen to hold its own name
                labs.append(Lab(nm, "nb", 2, sx, sy, plane, size, weight="regular"))
        if m.vis_deg <= 40 and m.regions and not crowded:                  # the capital and the biggest cities of the subject, in a close view only
            iso = set()
            for it in m.regions:
                i = _id_row(getattr(it, "eid", ""))
                if i is not None:
                    iso.add(str(a0.meta[i][_geo.A0_ISO2]))
            rows = [p for p in _geo.places() if p[_geo.P_ISO2] in iso]
            rows.sort(key=lambda p: (-p[_geo.P_CAP], -p[_geo.P_POP]))
            taken = 0
            for p in rows:
                nm_l = p[_geo.P_NAME].lower()
                if nm_l in named or any(nm_l in l.text.lower() or l.text.lower() in nm_l for l in labs if l.kind == "city"):
                    continue
                x, y, z = m.proj.forward(p[_geo.P_LON], p[_geo.P_LAT])
                sx, sy = tf((float(x), float(y)))
                if float(z) >= 0 and safe[0] + 40 < sx < safe[2] - 40 and safe[1] + 40 < sy < safe[3] - 40:
                    labs.append(Lab(str(p[_geo.P_NAME]), "city", 3, sx, sy, (float(x), float(y)), 28 * k, weight="regular", pin_r=5.0, zone=(sx - 11, sy - 11, sx + 11, sy + 11)))
                    taken += 1
                    if taken >= 3:
                        break
    for pth in m.paths:
        if pth.label and pth.label_anchor is not None:
            ax, ay = tf(pth.label_anchor)
            labs.append(Lab(pth.label, "path", 1, ax, ay, pth.label_anchor, 34 * k, idx=pth.idx))

    labs.sort(key=lambda l: (l.prio, 0 if l.kind == "subject" else 1, l.idx if l.idx >= 0 else 99))
    zones = [(l.prio, l.zone) for l in labs if l.zone is not None]
    placed: List[Rect] = []
    n_max = LABEL_MAX.get(aspect, 8)
    shown = 0
    for l in labs:
        l.rect = None
        if shown >= n_max:
            STATS["dropped_labels"] += 1
            m.notes.append(f"dropped {l.text}: label cap")
            continue
        done = False
        for shrink in (1.0, 0.85, 0.72):          # a label shrinks twice (to 72 %) before it is given up
            size = max(22.0 if l.prio <= 1 else 20.0, l.size * shrink)
            max_w = (safe[2] - safe[0]) * (0.7 if l.kind != "nb" else 0.45)
            sz, txt, _deg = text_fit.fit_line(lambda t, z: _m(t, l.weight, z), l.text, max_w=max_w, size=size, min_size=min(size, 20.0), where="map_label")
            w = _m(txt, l.weight, sz)
            h = sz * 1.2
            if l.sub:
                ssz = max(20.0, min(30 * k, sz * 0.72))
                w = max(w, _m(l.sub, "regular", ssz))
                h += ssz * 1.2
            best, best_cost = None, 1e18
            for ci, (dx, dy, al) in enumerate(_candidates(l, w, h)):
                r: Rect = (l.ax + dx, l.ay + dy, l.ax + dx + w, l.ay + dy + h)
                cost = ci * 0.8
                if r[0] < safe[0] or r[1] < safe[1] or r[2] > safe[2] or r[3] > safe[3]:
                    if not l.must:
                        continue
                    sx = min(max(r[0], safe[0]), safe[2] - w)       # a label that must show slides back inside the box
                    sy = min(max(r[1], safe[1]), safe[3] - h)
                    r = (sx, sy, sx + w, sy + h)
                    cost += 40
                if any(_inter(r, o, PAD) for o in placed + obstacles):
                    continue
                if l.kind in ("subject", "region", "nb") and math.hypot((r[0] + r[2]) / 2 - l.ax, (r[1] + r[3]) / 2 - l.ay) > 0.8 * h + 0.12 * w and any(_seg_hits(l.ax, l.ay, r, o) for o in placed):
                    continue
                if any(_inter(r, z) for zp, z in zones if zp <= l.prio):          # no label covers a marker of its own rank or higher (its own included)
                    continue
                if cost < best_cost:
                    best, best_cost = (r, al, sz, txt, w, h), cost
            if best is not None:
                r, al, sz2, txt2, w2, h2 = best
                l.rect, l.off, l.align, l.size, l.text, l.w, l.h = r, (r[0] - l.ax, r[1] - l.ay), al, sz2, txt2, w2, h2
                if l.kind in ("subject", "region", "nb"):
                    l.leader = math.hypot((r[0] + r[2]) / 2 - l.ax, (r[1] + r[3]) / 2 - l.ay) > 0.8 * h2 + 0.12 * w2
                placed.append(r)
                shown += 1
                done = True
                break
        if not done:
            STATS["dropped_labels"] += 1
            m.notes.append(f"dropped {l.text}: no free place")
    m.labels = [l for l in labs if l.rect is not None]


def _seg_hits(ax: float, ay: float, to: Rect, rect: Rect) -> bool:
    """Does the leader from the anchor to the nearest point of `to` cross `rect`? (sampled)"""
    nx, ny = min(max(ax, to[0]), to[2]), min(max(ay, to[1]), to[3])
    for i in range(1, 12):
        x, y = ax + (nx - ax) * i / 12.0, ay + (ny - ay) * i / 12.0
        if rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]:
            return True
    return False


def _candidates(l: Lab, w: float, h: float) -> List[Tuple[float, float, str]]:
    if l.kind in ("pin", "city"):
        g = l.pin_r + 10
        return [(g, -h / 2, "l"), (-g - w, -h / 2, "r"), (-w / 2, -g - h, "c"), (-w / 2, g, "c"), (g * 0.6, -g * 0.6 - h, "l"), (-g * 0.6 - w, -g * 0.6 - h, "r"), (g * 0.6, g * 0.6, "l"),
                (-g * 0.6 - w, g * 0.6, "r")]
    if l.kind == "path":
        return [(-w / 2, -h - 8, "c"), (-w / 2, 8, "c"), (-w / 2 - w * 0.6, -h / 2, "c"), (-w / 2 + w * 0.6, -h / 2, "c")]
    out = [(-w / 2, -h / 2, "c")]
    for d in (0.9, 1.7, 2.6, 3.6):
        for ux, uy in ((0, -1), (0, 1), (1, 0), (-1, 0), (1, -1), (-1, -1), (1, 1), (-1, 1)):
            cx_, cy_ = ux * ((w / 2 + 14) + h * (d - 0.9) * 0.6), uy * (h * d)
            out.append((cx_ - w / 2, cy_ - h / 2, "c"))
    return out


# ----------------------------------------------------------------------------- painting
def cam_seconds(dur: float) -> float:
    """How long the fly-in lasts: 2.3 s at most, half of a short scene at least 0.9 s (a 2-second insert flies in for 0.9 s)."""
    return min(CAM_MAX_S, max(0.9, 0.5 * float(dur)))


def _camera(m: Model2, lt: float, cam_t: float) -> Tuple[float, float, float]:
    """(plane x, plane y, px per plane unit) at scene time `lt`: the van Wijk flight, then the fit."""
    if lt >= cam_t:
        return m.c1[0], m.c1[1], m.s1
    p = progress(lt, 0.0, cam_t)
    s_total, at = m.flight
    e = 0.5 * p + 0.5 * smoothstep(p)               # a little ease at both ends on top of the constant perceived speed
    u, w = at(s_total * e)
    u1 = math.hypot(m.c0[0] - m.c1[0], m.c0[1] - m.c1[1])
    f = min(1.0, max(0.0, (u / u1) if u1 > 1e-12 else 0.0))
    return m.c0[0] + (m.c1[0] - m.c0[0]) * f, m.c0[1] + (m.c1[1] - m.c0[1]) * f, m.W / max(w, 1e-12)


def _flat(arr: np.ndarray, cam, m: Model2, ss: int) -> List[float]:
    cx, cy, s = cam
    X0, Y0 = m.centre_px
    out = np.empty_like(arr, dtype=np.float64)
    out[:, 0] = (X0 + (arr[:, 0] - cx) * s) * ss
    out[:, 1] = (Y0 - (arr[:, 1] - cy) * s) * ss
    return out.ravel().tolist()


def _view(m: Model2, cam) -> Tuple[float, float, float, float]:
    cx, cy, s = cam
    X0, Y0 = m.centre_px
    return cx - X0 / s, cy - (m.H - Y0) / s, cx + (m.W - X0) / s, cy + Y0 / s


def _paint_base(img: Image.Image, d, m: Model2, th: Theme, cam, ss: int) -> None:
    pal = palette2(th)
    L = m.layers
    img.paste(_sea(m.W * ss, m.H * ss, pal.ocean_a, pal.ocean_b))
    s = cam[2]
    vx0, vy0, vx1, vy1 = _view(m, cam)
    mpx = 0.6 / s
    w_now = m.W / s
    far = min(1.0, max(0.0, (w_now / m.w1 - 1.0) / max(m.w0 / m.w1 - 1.0, 1e-6)))     # 0 at the final view, 1 at the start of the flight

    def seen(bb) -> bool:
        return bb[2] >= vx0 and bb[0] <= vx1 and bb[3] >= vy0 and bb[1] <= vy1 and (bb[2] - bb[0] > mpx or bb[3] - bb[1] > mpx)
    if len(L.outline):
        d.polygon(_flat(L.outline, cam, m, ss), fill=pal.ocean_b)
    g_a = (0.05 if pal.light else 0.06) * (0.5 + 0.5 * far)
    for g in L.grat:
        if len(g) >= 2:
            d.line(_flat(g, cam, m, ss), fill=with_alpha(pal.grat, g_a), width=max(1, ss))
    land = [(poly, bb, hole) for poly, bb, hole in L.land if seen(bb)]
    flats_land = [_flat(poly, cam, m, ss * 0.25) for poly, bb, hole in land if not hole]      # the shore halo: the blurred land, on the water, under the land
    if flats_land:
        glow = _glow_mask(img.size, flats_land, 7.0 * ss * 0.25).point(lambda v: min(255, int(v * 1.6)))
        img.paste(Image.new("RGB", img.size, tuple(pal.halo)), (0, 0), glow)
    for poly, bb, hole in land:
        d.polygon(_flat(poly, cam, m, ss), fill=pal.ocean_b if hole else pal.land)
    for poly, bb in L.lakes:
        if seen(bb):
            f = _flat(poly, cam, m, ss)
            d.polygon(f, fill=pal.lake)
            d.line(f + f[:2], fill=with_alpha(pal.coast, 0.6), width=max(1, ss))
    bw = max(1, int(round(1.1 * ss)))
    for poly, bb in L.borders:
        if seen(bb):
            f = _flat(poly, cam, m, ss)
            d.line(f + f[:2], fill=with_alpha(pal.border, 0.85), width=bw)
    for poly, bb in L.adm1:
        if seen(bb):
            f = _flat(poly, cam, m, ss)
            d.line(f + f[:2], fill=with_alpha(pal.border, 0.4), width=max(1, ss))
    close = min(1.0, max(0.0, (90.0 - m.vis_deg * w_now / m.w1) / 40.0))        # rivers fade in as the view narrows (full at 50 degrees and under)
    if close > 0 and L.rivers:
        for pts, bb, rank in L.rivers:
            if seen(bb):
                wd = (1.0 + (0.7 if rank <= 3 else 0.0)) * (1.2 if m.vis_deg < 20 else 1.0)
                d.line(_flat(pts, cam, m, ss), fill=with_alpha(pal.river, 0.85 * close), width=max(1, int(round(wd * ss))))
    for poly, bb, hole in land:                                 # the coastline last, over the borders
        if not hole:
            f = _flat(poly, cam, m, ss)
            d.line(f + f[:2], fill=with_alpha(pal.coast, 0.9), width=max(1, int(round(1.5 * ss))))
    if len(L.outline):
        d.line(_flat(L.outline, cam, m, ss) + _flat(L.outline[:1], cam, m, ss), fill=with_alpha(pal.border, 0.7), width=max(1, ss * 2))


@lru_cache(maxsize=2)
def _settled_base(key: str, W: int, H: int, box: Rect, k: float, aspect: str, theme_name: str, ss: int) -> Image.Image:
    from ...theme import get_theme
    m = _build(key, W, H, box, k, aspect)
    cv = Canvas(W, H, ss=ss)
    _paint_base(cv.im, cv.d, m, get_theme(theme_name), (m.c1[0], m.c1[1], m.s1), ss)
    return cv.im


def _glow_mask(size: Tuple[int, int], flats_q: List[List[float]], radius_q: float) -> Image.Image:
    """A soft mask: the polygons (coordinates already at quarter resolution) filled, blurred by `radius_q`, enlarged to `size`. The shore halo and the glow of the subject are made from it."""
    from PIL import ImageDraw, ImageFilter
    qs = (max(1, size[0] // 4), max(1, size[1] // 4))
    m = Image.new("L", qs, 0)
    md = ImageDraw.Draw(m)
    for f in flats_q:
        if len(f) >= 6:
            md.polygon(f, fill=255)
    from PIL import ImageChops
    m = m.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))        # closes the one-pixel slivers a ring that touches itself leaves (India's border around Bangladesh)
    out = ImageChops.subtract(m.filter(ImageFilter.GaussianBlur(radius_q)), m)     # only outside the shape: the inside keeps its own fill
    return out.resize(size, Image.BILINEAR)


@lru_cache(maxsize=128)
def _sprite(text: str, weight: str, size: float, color: tuple, halo: tuple, ss: int, anchor: str):
    """A label with its halo, drawn once: (rgb image, alpha mask, dx, dy) with (dx, dy) the sprite's top-left relative to the anchor, in canvas pixels."""
    from PIL import ImageDraw
    from ...canvas import load_font
    font = load_font(weight, int(round(size * ss)))
    sw = max(1, int(round(max(2.0, size * 0.09) * ss)))
    l, t, r, b = font.getbbox(text, anchor=anchor, stroke_width=sw)
    pad = 3
    w, h = int(math.ceil(r - l)) + 2 * pad, int(math.ceil(b - t)) + 2 * pad
    org = (pad - l, pad - t)
    halo_m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(halo_m).text(org, text, font=font, fill=255, anchor=anchor, stroke_width=sw, stroke_fill=255)
    text_m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(text_m).text(org, text, font=font, fill=255, anchor=anchor)
    rgb = Image.new("RGB", (w, h), tuple(halo))
    rgb.paste(Image.new("RGB", (w, h), tuple(color)), (0, 0), text_m)
    alpha = halo_m.point(lambda v: int(v * 0.92))
    alpha.paste(255, (0, 0), text_m)
    return rgb, alpha, int(l - pad), int(t - pad)


def _halo_text(cv: Canvas, x: float, y: float, s: str, weight: str, size: float, color, halo, alpha: float, anchor: str = "la") -> None:
    """Text with a soft outline: the sprite of (text, size, colours) is made once and pasted with the fade as its mask."""
    if alpha <= 0 or not s:
        return
    rgb, am, dx, dy = _sprite(s, weight, round(size, 1), tuple(int(c) for c in color[:3]), tuple(int(c) for c in halo[:3]), cv.ss, anchor)
    if cv.min_font > size:
        cv.min_font = size
    if alpha < 0.999:
        am = am.point(lambda v: int(v * alpha))
    cv.im.paste(rgb, (cv._s(x) + dx, cv._s(y) + dy), am)


def _pin(cv: Canvas, x: float, y: float, r: float, p: float, th: Theme, pal: Pal, small: bool) -> None:
    """A pin that drops from above with a soft bounce (one overshoot of about 12 %), its contact shadow growing under it; the head is a disc on a short tail."""
    drop = (1.0 - min(1.2, ease_out_back(p, 1.6))) * 70.0 * (r / MD._PIN_R)
    a = min(1.0, p * 3.0)
    sh = 0.35 + 0.65 * min(1.0, p)
    cv.ellipse(x, y + 1.5, r * 1.15 * sh, r * 0.42 * sh, fill=with_alpha((0, 0, 0), 0.30 * a))
    head_y = y - r * 1.7 - drop
    cv.polygon([(x - r * 0.62, head_y + r * 0.55), (x + r * 0.62, head_y + r * 0.55), (x, y - drop)], fill=with_alpha(th.accent, a))
    cv.ellipse(x, head_y, r + 4, r + 4, fill=with_alpha(pal.text_halo, 0.55 * a))
    cv.ellipse(x, head_y, r, r, fill=with_alpha(th.accent, a), outline=with_alpha(th.text, a), width=3.0 if not small else 2.4)
    cv.ellipse(x, head_y, r * 0.34, r * 0.34, fill=with_alpha(th.text, a))


class _As:
    """The part of a v1 Model that `MD.reveal_schedule` reads."""
    def __init__(self, m: Model2):
        self.regions, self.pins, self.paths, self.mode = m.regions, m.pins, m.paths, m.mode


def draw(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, theme: Theme, ctx, times: List[float], spec_key: str) -> bool:
    """Paints the map over the whole frame. Returns False (nothing painted) when the map has nothing to draw: the caller then draws the old fallback card and the event is counted."""
    fr = ctx.frame
    box = tuple(float(x) for x in ctx.box)
    k = 1.0 if fr.landscape else fr.type_scale
    m = _build(spec_key, fr.W, fr.H, box, k, fr.aspect)
    if m.empty:
        STATS["unresolved"] += 1
        log.warning("MAPS_V2_UNRESOLVED places=%d names=%s", len(m.unresolved), ";".join(m.unresolved)[:120])
        return False
    STATS["drawn"] += 1
    ss = cv.ss
    pal = palette2(theme)
    cam_t = cam_seconds(dur)
    cam = _camera(m, lt, cam_t)
    if lt >= cam_t:
        cv.im.paste(_settled_base(spec_key, fr.W, fr.H, box, k, fr.aspect, theme.name, ss))
    else:
        _paint_base(cv.im, cv.d, m, theme, cam, ss)
    cx, cy, s = cam
    X0, Y0 = m.centre_px

    def tf(p):
        return X0 + (p[0] - cx) * s, Y0 - (p[1] - cy) * s

    reg_t, pin_t, path_t = MD.reveal_schedule(_As(m), times, dur)
    accent_hi = _mix(theme.accent, (255, 255, 255), 0.40)
    # the subject and the named regions: fill, glow, outline
    for it, t0 in zip(m.regions, reg_t):
        role = it.sub
        start = min(t0, 0.35) if role == "subject" else (0.2 if role == "context" else t0)
        p = ease_out_cubic(progress(lt, start, 0.7))
        if p <= 0:
            continue
        a_fill = (pal.soft_a if role == "context" else pal.fill_a) * p
        polys = [(_flat(poly, cam, m, ss), hole) for poly, hole in it.polys]
        for f, hole in polys:
            if len(f) >= 6:
                cv.d.polygon(f, fill=pal.land if hole else with_alpha(theme.accent, a_fill))
        if role != "context":
            flats_q = [_flat(poly, cam, m, ss * 0.25) for poly, hole in it.polys if not hole]
            if flats_q:
                cv.im.paste(Image.new("RGB", cv.im.size, tuple(theme.accent)), (0, 0), _glow_mask(cv.im.size, flats_q, 6.0 * ss * 0.25).point(lambda v: min(255, int(v * 2.2 * p))))
        for f, hole in polys:
            if not hole and len(f) >= 6:
                cv.d.line(f + f[:2], fill=with_alpha(accent_hi, (0.45 if role == "context" else 0.98) * p), width=max(1, int(round((1.6 if role == "context" else 3.0) * ss))))

    # routes and arcs
    line_col = theme.accent2
    for pth, (t0, t1) in zip(m.paths, path_t):
        pr = ease_in_out_cubic(progress(lt, t0, t1 - t0))
        if pr <= 0:
            continue
        scr = [tf(q) for q in pth.pts]
        part = partial_polyline(scr, pr)
        cv.line(part, with_alpha(line_col, 0.22), 20, round_caps=True)
        cv.line(part, with_alpha(pal.text_halo, 0.55), 10.5)
        cv.line(part, with_alpha(line_col, 1.0), 6.5)
        if pr < 0.999 and part:
            hx, hy = part[-1]
            cv.ellipse(hx, hy, 18, 18, fill=with_alpha(line_col, 0.30))
            cv.ellipse(hx, hy, 9.5, 9.5, fill=with_alpha(theme.text, 1.0), outline=with_alpha(line_col, 1.0), width=3.5)
        elif m.mode == "arcs":
            MD._arrow(cv, scr, with_alpha(line_col, 1.0), 20)

    # pins
    pr_k = MD._PIN_R * m.k
    for it, t0 in zip(m.pins, pin_t):
        if it.anchor is None:
            continue
        p = progress(lt, t0, 0.55)
        if p <= 0:
            continue
        x, y = tf(it.anchor)
        r = pr_k * (0.72 if it.small else 1.0)
        age = lt - t0 - 0.45
        if age > 0:
            ph = (age % 2.0) / 2.0
            rr = r + 34 * ease_out_cubic(ph)
            cv.ellipse(x, y - r * 1.7, rr, rr, outline=with_alpha(theme.accent, 0.5 * (1 - ph)), width=3)
        _pin(cv, x, y, r, p, theme, pal, it.small)

    # labels: what the narration names appears with it (never before the camera is near), the rest once the camera has settled
    for l in m.labels:
        if l.kind in ("subject", "region") and l.ref >= 0:
            t_in = max(cam_t * 0.85, reg_t[l.ref] + 0.12) if m.regions[l.ref].idx >= 0 and l.kind == "region" else cam_t * 0.85
        elif l.kind == "pin" and l.ref >= 0:
            t_in = pin_t[l.ref] + 0.2
        elif l.kind == "path":
            t_in = max(cam_t * 0.85, path_t[0][1] - 0.1) if path_t else cam_t
        else:
            t_in = cam_t + (0.15 if l.kind == "nb" else 0.45)
        a = ease_out_cubic(progress(lt, t_in, 0.4))
        if a <= 0:
            continue
        ax, ay = tf(l.plane)
        ay += l.dy
        x0, y0 = ax + l.off[0], ay + l.off[1] + (1 - a) * 8
        if l.leader:
            nx, ny = min(max(ax, x0), x0 + l.w), min(max(ay, y0), y0 + l.h)
            cv.line([(ax, ay), (nx, ny)], with_alpha(pal.text_halo, 0.75 * a), 4.5 * m.k, round_caps=True)
            cv.line([(ax, ay), (nx, ny)], with_alpha(theme.text, 0.80 * a), 2.0 * m.k, round_caps=True)
            cv.ellipse(ax, ay, 5.5 * m.k, 5.5 * m.k, fill=with_alpha(theme.text, a), outline=with_alpha(pal.text_halo, a), width=1.5)
        if l.kind in ("subject", "region", "path"):
            _halo_text(cv, x0 + l.w / 2, y0 + l.h / 2, l.text, l.weight, l.size, theme.text, pal.text_halo, a, anchor="mm")
        elif l.kind in ("nb", "city"):
            if l.kind == "city":
                cv.ellipse(ax, ay, 4.5, 4.5, fill=with_alpha(theme.text, a), outline=with_alpha(pal.text_halo, a), width=1.5)
            col = _mix(theme.text, pal.land, 0.42) if l.kind == "nb" else theme.text
            _halo_text(cv, x0 + l.w / 2, y0 + l.h / 2, l.text, l.weight, l.size, col, pal.text_halo, a * (0.85 if l.kind == "nb" else 1.0), anchor="mm")
        else:   # a pin label: aligned toward its pin
            right = l.align == "r"
            axx = x0 + (l.w if right else (l.w / 2 if l.align == "c" else 0))
            anc = "ra" if right else ("ma" if l.align == "c" else "la")
            _halo_text(cv, axx, y0, l.text, l.weight, l.size, theme.text, pal.text_halo, a, anchor=anc)
            if l.sub:
                _halo_text(cv, axx, y0 + l.size * 1.2, l.sub, "regular", max(20.0, min(30 * m.k, l.size * 0.72)), _mix(theme.text, theme.muted, 0.35), pal.text_halo, a, anchor=anc)

    # the title and caption plates, the footnote
    if m.title_lines:
        p = ease_out_cubic(progress(lt, 0.05, 0.5))
        x0, y0, x1, y1 = m.chip
        cv.rrect(x0, y0, x1 - x0, y1 - y0, 18, fill=with_alpha(theme.bg_top, 0.78 * p), outline=with_alpha(theme.card_outline, p), width=1.5)
        cv.rrect(x0 + 16, y0 + 14, 7, y1 - y0 - 28, 3.5, fill=with_alpha(theme.accent, p))
        for li, line in enumerate(m.title_lines):
            cv.text(x0 + 38, y0 + 13 + (1 - p) * 10 + li * m.title_size * 1.2, line, "semibold", m.title_size, with_alpha(theme.text, p))
    if m.foot_lines:
        p = ease_out_cubic(progress(lt, 0.4, 0.5))
        x0, y0, x1, y1 = m.foot
        cv.rrect(x0, y0, x1 - x0, y1 - y0, 16, fill=with_alpha(theme.bg_top, 0.78 * p), outline=with_alpha(theme.card_outline, p), width=1.5)
        for li, line in enumerate(m.foot_lines):
            cv.text(x0 + 26, y0 + 10 + li * m.foot_size * 1.2, line, "regular", m.foot_size, with_alpha(theme.text, p))
    if m.note[2] > m.note[0]:
        p = ease_out_cubic(progress(lt, 0.6, 0.5))
        _halo_text(cv, m.note[2], m.note[3] - 2, MD.note_text(m.key), "regular", max(22.0, 22 * m.k), theme.muted if not pal.light else (80, 88, 104), pal.text_halo, 0.9 * p, anchor="rd")
    return True


def geometry_report(m: Model2) -> Dict[str, Any]:
    """What tests and the review sheet read: the placed label rectangles and the chips."""
    return {"labels": [(l.text, l.kind, l.rect) for l in m.labels], "chips": [r for r in (m.chip, m.foot, m.note) if r[2] > r[0]], "notes": list(m.notes)}
