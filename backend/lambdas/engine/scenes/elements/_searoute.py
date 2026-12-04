"""R492 (docs/QA_DEFECTS6_R492.md, defect 4): a path between two places that stays at sea, for the route mode of the v2 map. Pure and offline (the bundled Natural Earth land, no network, no model).

The R490 Silk Road video drew its "Maritime Silk Road" as two straight lines, the first across Vietnam, Cambodia and the Malay peninsula. A route map joins its stops with great circles, which is right for a
caravan and wrong for a ship. Here:

  land()                  the land of the world as a grid of a quarter of a degree (True = land), with the narrow straits and the two canals a ship really passes kept open (GATES)
  crosses_land(a, b)      the share of the straight line (great circle) between two places that lies over land
  sea_path(a, b)          a path of water cells from the water nearest to `a` to the water nearest to `b` (A*, away from the coast where it can), pulled straight where the straight piece is all water and
                          rounded; None when one end is not near the sea, when there is no way, or when the way is absurdly long (around a continent): the caller keeps its own line

Only engine/qa_defects_r492.map_fix calls it, at timeline time, behind the knob `maps_v2_on`, and only for a map whose own words say it is a sea route.
"""
import heapq
import math
from functools import lru_cache
from typing import List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

from . import _geo
from . import _project as P

CELL = 0.25                 # degrees a cell
W, H = int(360 / CELL), int(180 / CELL)
SNAP_DEG = 2.0              # a stop this far from any water is not a port: its leg is not a sea leg
MAX_DETOUR = 3.2            # a sea path longer than this many times the straight line is around a continent, not a route
MAX_POINTS = 48
LL = Tuple[float, float]

# Narrow waters a ship passes that a quarter-degree grid closes (polylines of lon, lat; every cell within GATE_R cells of them is water).
GATES: Tuple[Tuple[LL, ...], ...] = (
    ((99.3, 4.2), (100.6, 3.0), (101.0, 2.7), (102.4, 1.75), (103.3, 1.2)),                 # Strait of Malacca
    ((103.3, 1.2), (103.75, 1.15), (104.5, 1.3)),                                            # Singapore Strait
    ((43.9, 12.0), (43.35, 12.6), (42.9, 13.4)),                                             # Bab el Mandeb
    ((56.9, 25.7), (56.6, 26.5), (56.0, 26.4)),                                              # Strait of Hormuz
    ((-6.3, 35.9), (-5.2, 36.0)),                                                            # Strait of Gibraltar
    ((25.9, 40.0), (26.7, 40.4), (27.6, 40.75), (28.9, 40.95), (29.1, 41.3)),                # Dardanelles, Sea of Marmara, Bosphorus
    ((12.55, 55.4), (12.7, 56.2)), ((10.9, 54.5), (11.0, 55.7)),                             # the Danish straits
    ((15.55, 37.95), (15.7, 38.35)),                                                         # Strait of Messina
    ((36.4, 45.1), (36.65, 45.45)),                                                          # Kerch Strait
)
CANALS: Tuple[Tuple[LL, ...], ...] = (                                                       # open only for a map of the time after them (Suez 1869, Panama 1914): Vasco da Gama never sailed through Egypt
    ((34.0, 27.5), (33.25, 28.5), (32.65, 29.6), (32.57, 29.95), (32.35, 30.6), (32.3, 31.4)),   # Gulf of Suez, Suez Canal
    ((-79.95, 9.45), (-79.55, 8.85)),                                                        # Panama Canal
)
GATE_R = 0.3                # degrees


def _cell(lon: float, lat: float) -> Tuple[int, int]:
    return int(min(H - 1, max(0, math.floor((90.0 - lat) / CELL)))), int(math.floor((lon + 180.0) / CELL)) % W


def _centre(r: int, c: int) -> LL:
    return (-180.0 + (c + 0.5) * CELL, 90.0 - (r + 0.5) * CELL)


@lru_cache(maxsize=2)
def land(canals: bool = False) -> np.ndarray:
    """[H, W] bool, True = land (row 0 is the north). `canals`: the Suez and the Panama canal are water too."""
    lay = _geo.layer("land_50")
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    for want_hole in (False, True):
        for r in range(lay.n_rings):
            if bool(lay.hole[r]) != want_hole:
                continue
            ring = lay.ring(r)
            if len(ring) < 3:
                continue
            pts = [((float(x) + 180.0) / CELL - 0.5, (90.0 - float(y)) / CELL - 0.5) for x, y in ring]
            d.polygon(pts, fill=0 if want_hole else 255)
    m = np.asarray(im) > 0
    m = m.copy()
    k = int(math.ceil(GATE_R / CELL))
    for line in GATES + (CANALS if canals else ()):
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            n = max(2, int(max(abs(x1 - x0), abs(y1 - y0)) / (CELL / 2)) + 1)
            for t in np.linspace(0.0, 1.0, n):
                r, c = _cell(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
                for dr in range(-k, k + 1):
                    for dc in range(-k, k + 1):
                        cx, cy = _centre(r + dr, c + dc) if 0 <= r + dr < H else (0.0, 0.0)
                        if 0 <= r + dr < H and math.hypot(cx - (x0 + (x1 - x0) * t), cy - (y0 + (y1 - y0) * t)) <= GATE_R + CELL * 0.5:
                            m[r + dr, (c + dc) % W] = False
    return m


@lru_cache(maxsize=2)
def _coast(canals: bool = False) -> Tuple[np.ndarray, np.ndarray]:
    """(water cells that touch land, water cells within two cells of land): a path pays more there, so it runs off the coast where the sea is wide."""
    m = land(canals)

    def grow(a: np.ndarray) -> np.ndarray:
        out = a.copy()
        out[1:, :] |= a[:-1, :]
        out[:-1, :] |= a[1:, :]
        out |= np.roll(a, 1, axis=1) | np.roll(a, -1, axis=1)
        return out

    g1 = grow(grow(m) | m)   # 8-neighbourhood, roughly
    g2 = grow(grow(g1))
    return g1 & ~m, g2 & ~m


def is_land(lon: float, lat: float, canals: bool = False) -> bool:
    r, c = _cell(lon, lat)
    return bool(land(canals)[r, c])


def crosses_land(a: LL, b: LL, skip_deg: float = 1.5) -> float:
    """The share (0 to 1) of the great circle from `a` to `b` that lies over land, without the first and last `skip_deg` degrees (a port is on the coast)."""
    gc = P.great_circle(a[0], a[1], b[0], b[1], 0.25)
    if len(gc) < 3:
        return 0.0
    pts = [p for p in gc if math.hypot((p[0] - a[0]) * math.cos(math.radians(a[1])), p[1] - a[1]) > skip_deg and math.hypot((p[0] - b[0]) * math.cos(math.radians(b[1])), p[1] - b[1]) > skip_deg]
    if not pts:
        return 0.0
    return sum(1 for p in pts if is_land(float(p[0]), float(p[1]))) / float(len(pts))


def _snap(p: LL, canals: bool = False) -> Optional[Tuple[int, int]]:
    """The water cell nearest to a place, within SNAP_DEG; None when the place is inland."""
    m = land(canals)
    r0, c0 = _cell(p[0], p[1])
    if not m[r0, c0]:
        return r0, c0
    k = int(SNAP_DEG / CELL)
    best, best_d = None, 1e9
    cosl = max(0.2, math.cos(math.radians(p[1])))
    for dr in range(-k, k + 1):
        r = r0 + dr
        if not 0 <= r < H:
            continue
        for dc in range(-k, k + 1):
            c = (c0 + dc) % W
            if m[r, c]:
                continue
            cx, cy = _centre(r, c)
            d = math.hypot((cx - p[0]) * cosl, cy - p[1])
            if d < best_d and d <= SNAP_DEG:
                best, best_d = (r, c), d
    return best


def _clear(a: LL, b: LL, canals: bool = False) -> bool:
    """The straight piece between two points of a path is all water."""
    n = max(2, int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) / (CELL * 0.4)) + 1)
    for t in np.linspace(0.0, 1.0, n):
        if is_land(a[0] + (b[0] - a[0]) * float(t), a[1] + (b[1] - a[1]) * float(t), canals):
            return False
    return True


def _km(pts: Sequence[LL]) -> float:
    tot = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        tot += 111.2 * math.hypot((x1 - x0) * math.cos(math.radians((y0 + y1) / 2.0)), y1 - y0)
    return tot


def _astar(s: Tuple[int, int], g: Tuple[int, int], margin_deg: float, canals: bool = False) -> Optional[List[Tuple[int, int]]]:
    m = land(canals)
    near1, near2 = _coast(canals)
    k = int(margin_deg / CELL)
    r_lo, r_hi = max(0, min(s[0], g[0]) - k), min(H - 1, max(s[0], g[0]) + k)
    c_lo, c_hi = min(s[1], g[1]) - k, max(s[1], g[1]) + k
    if c_lo < 0 or c_hi >= W:   # a route over the antimeridian is not looked for: the caller keeps its line
        c_lo, c_hi = max(0, c_lo), min(W - 1, c_hi)
    cos_min = min(math.cos(math.radians(90.0 - (r + 0.5) * CELL)) for r in (r_lo, r_hi))
    cos_min = max(0.05, cos_min)
    cos_row = [max(0.05, math.cos(math.radians(90.0 - (r + 0.5) * CELL))) for r in range(H)]

    def h(r: int, c: int) -> float:
        return math.hypot((c - g[1]) * cos_min, r - g[0])

    dist = {s: 0.0}
    prev: dict = {}
    heap = [(h(*s), 0.0, s)]
    steps = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))
    while heap:
        _f, d, cur = heapq.heappop(heap)
        if cur == g:
            out = [cur]
            while out[-1] in prev:
                out.append(prev[out[-1]])
            return out[::-1]
        if d > dist.get(cur, 1e18):
            continue
        r, c = cur
        for dr, dc in steps:
            nr, nc = r + dr, c + dc
            if not (r_lo <= nr <= r_hi and c_lo <= nc <= c_hi) or m[nr, nc]:
                continue
            if dr and dc and (m[r, nc] or m[nr, c]):   # never diagonally between two land cells
                continue
            w = math.hypot(dc * cos_row[nr], dr) * (1.7 if near1[nr, nc] else 1.25 if near2[nr, nc] else 1.0)
            nd = d + w
            if nd < dist.get((nr, nc), 1e18):
                dist[(nr, nc)] = nd
                prev[(nr, nc)] = cur
                heapq.heappush(heap, (nd + h(nr, nc), nd, (nr, nc)))
    return None


def sea_path(a: LL, b: LL, canals: bool = False) -> Optional[List[List[float]]]:
    """[[lon, lat], ...] from `a` to `b` by sea (the two places themselves are its ends), or None (see the module text). `canals`: the route may pass Suez and Panama. Deterministic."""
    return _sea_path((round(float(a[0]), 4), round(float(a[1]), 4)), (round(float(b[0]), 4), round(float(b[1]), 4)), bool(canals))


@lru_cache(maxsize=64)
def _sea_path(a: LL, b: LL, canals: bool) -> Optional[List[List[float]]]:
    if abs(b[0] - a[0]) > 170.0:
        return None
    s, g = _snap(a, canals), _snap(b, canals)
    if s is None or g is None or s == g:
        return None
    cells = _astar(s, g, 12.0, canals) or _astar(s, g, 40.0, canals) or _astar(s, g, 75.0, canals)
    if not cells:
        return None
    pts: List[LL] = [_centre(r, c) for r, c in cells]
    # pull the string: from each kept point the farthest later point that can be reached over water in a straight line
    out: List[LL] = [pts[0]]
    i = 0
    while i < len(pts) - 1:
        j = len(pts) - 1
        while j > i + 1 and not _clear(pts[i], pts[j], canals):
            j -= 1
        out.append(pts[j])
        i = j
    for _ in range(2):   # round the corners (a cut corner that would touch land keeps its corner)
        if len(out) < 3:
            break
        nxt: List[LL] = [out[0]]
        for k in range(1, len(out) - 1):
            p0, p1, p2 = out[k - 1], out[k], out[k + 1]
            q = (p1[0] + (p0[0] - p1[0]) * 0.25, p1[1] + (p0[1] - p1[1]) * 0.25)
            r = (p1[0] + (p2[0] - p1[0]) * 0.25, p1[1] + (p2[1] - p1[1]) * 0.25)
            if _clear(nxt[-1], q, canals) and _clear(q, r, canals) and _clear(r, p2, canals):
                nxt += [q, r]
            else:
                nxt.append(p1)
        nxt.append(out[-1])
        out = nxt
    full = [a] + out + [b]
    direct = _km([a, b])
    if _km(full) > MAX_DETOUR * max(direct, 300.0):
        return None
    if len(full) > MAX_POINTS:
        step = (len(full) - 1) / float(MAX_POINTS - 1)
        full = [full[int(round(k * step))] for k in range(MAX_POINTS)]
        full[0], full[-1] = a, b
    return [[round(float(x), 2), round(float(y), 2)] for x, y in full]


def densify(path: Sequence[Sequence[float]], step_deg: float = 1.0) -> List[List[float]]:
    """The path with a point every `step_deg` at most (straight in longitude and latitude, as it was checked against the land): what the map projects and draws."""
    out: List[List[float]] = []
    for (x0, y0), (x1, y1) in zip(path, path[1:]):
        k = max(1, int(math.ceil(max(abs(x1 - x0), abs(y1 - y0)) / step_deg)))
        out += [[x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k] for i in range(k)]
    out.append([float(path[-1][0]), float(path[-1][1])])
    return out


def land_share(path: Sequence[Sequence[float]], skip_deg: float = SNAP_DEG, canals: bool = False) -> float:
    """The share of a drawn path (sampled every tenth of a degree) that lies over land, without the pieces within `skip_deg` of its two ends (a port is on the coast, a city up a river). What the tests and the replay read."""
    if len(path) < 2:
        return 0.0
    a, b = path[0], path[-1]
    n = hit = 0
    for (x0, y0), (x1, y1) in zip(path, path[1:]):
        k = max(2, int(max(abs(x1 - x0), abs(y1 - y0)) / 0.1) + 1)
        for t in np.linspace(0.0, 1.0, k):
            x, y = x0 + (x1 - x0) * float(t), y0 + (y1 - y0) * float(t)
            if math.hypot(x - a[0], y - a[1]) <= skip_deg or math.hypot(x - b[0], y - b[1]) <= skip_deg:
                continue
            n += 1
            hit += 1 if is_land(x, y, canals) else 0
    return hit / float(n) if n else 0.0
