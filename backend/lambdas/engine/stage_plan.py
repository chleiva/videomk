"""Deterministic STAGE PLANS: where 1 to 4 characters stand and where the board goes, per backdrop and served shape (docs/CARTOON_STAGE_PLANS_2026-11-29.md).

Owner rule (29 Nov 2026): "for every single background we must know the horizontal line where characters can be placed without looking out of place: a straight horizontal line on the
ground. The board must never be behind a character. With 3 characters group them on one side and put the board on the other; with 2 it might be in the middle, but be very careful.
This must be fitted deterministically, NOT decided by the LLM."

A plan is a pure function of the backdrop's STAND ZONE (`common/vector_stand_zones.json`: walkable ground polygons minus hazards) and the frame's geometry. It is computed offline by
`backend/scripts/vector_stage_build.py` (no model call) and stored in `common/vector_stage_plans.json`, which is all the renderer reads:

  plans[backdrop][shape] = {
    "y":      the GROUND LINE: the feet row of every figure, a share of the frame height (ONE straight line for the backdrop in this shape, whatever the cast),
    "runs":   the walkable x ranges on that row (shares of the width),
    "casts":  the cast sizes (1..4) that have a valid plan,
    "plans":  {"1": {"left": P, "right": P}, "2": P, "3": P, "4": P}   P = {"mode", "side", "xs", "fig_h", "scale", "board": [x0, y0, x1, y1]}   (shares of the frame)
  }
  mode "side"    wide frame: the group stands on ONE side (the one that leaves the board the most room), the board takes the other side;
  mode "between" wide frame, two characters only: one at each edge, the board between them, and only when the clear gap is wide (BETWEEN_MIN_W);
  mode "above"   square and tall frames: the figures in a row on the line, the board above their heads, full width.
  A cast size with no valid placement has no entry: the backdrop is not used for that cast (stand_zone.holds is False; a plan that asks for it is repaired by art_direction).

Every plan satisfies (and `check` asserts, in the tests and in backend/scripts/stage_verify.py): every foot point on the ground mask (no hazard, never water or the frame edge), on the ground
line; whole body inside the frame (heads below the top margin); the board inside the safe box (frame margins, above the caption band, clear of the corner mark's rows); board and figures never overlap.
The renderer ignores whatever `side` or position the planner wrote for a conversation over a backdrop: the plan decides (presenter._stand).
"""
import json
import math
import os
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from . import stand_zone as sz
from .frame import Frame

PLANS_PATH = os.environ.get("STAGE_PLANS_PATH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common", "vector_stage_plans.json")
MAX_N = 4
SHAPES = ("16:9", "9:16", "1:1", "4:5")
FIG_UNITS = 290.0          # a figure's nominal height in drawing units: ppu = height / FIG_UNITS (the presenter's own convention)
TALLEST = 300.0            # the highest point of any character above its feet, in drawing units at ppu (the bear is 1.04 x 288)
BODY_L, BODY_R = 58.0, 88.0   # the body box left and right of the feet in drawing units at ppu x size (measured on every character at rest; the fox and cat tails reach 85): backend/scripts/stage_verify.py
SIZE_MAX = 1.04            # the largest character size factor (presenter.CAST)
PITCH = 140.0              # the distance between two neighbouring characters' feet in drawing units at ppu: their body boxes do not touch
SCALES = (1.0, 0.9, 0.8, 0.72)   # a figure may be made smaller to fit the ground (never below 0.72 of the nominal height)
FIG_WIDE = {1: 0.60, 2: 0.54, 3: 0.50, 4: 0.46}      # 16:9: figure height as a share of the frame height at the nominal row
FIG_SPAN = {1: 0.55, 2: 0.50, 3: 0.44, 4: 0.38}      # square and tall: figure height as a share of the span from the top margin to the feet row
MIN_FIG = 0.18             # a figure is never smaller than this share of the frame height
EDGE = 0.03                # the body box keeps this share of the width from the frame edge
GAP = 0.025                # clear space between a body box and the board, a share of the width
BOARD_MAXW = 0.52          # 16:9: the widest board, a share of the width
BOARD_MIN_W = 0.33         # 16:9: the narrowest board beside a group
BETWEEN_MIN_W = 0.42       # 16:9: the clear gap between two characters in which a board may stand BETWEEN them
BOARD_MIN_H = {"16:9": 0.45, "9:16": 0.15, "1:1": 0.20, "4:5": 0.18}   # the least height of the board, a share of the frame height
ANCHOR_1 = 0.20            # 16:9 single figure: its preferred x (left; the right side mirrors it)
ROW_LO = 0.30              # no ground line above this share of the height
FEET_GAP = 0.025          # the feet stay this share of the height above the caption lines (the caption pill is taller than its text and the contact shadow lies under the feet)
BAND = 0.004               # the stored ground line band: y +- this (a share of the height)
MIN_REL = 0.85             # R208: the least figure scale, relative to nominal (the plain height of the cast size at no distance loss), a plan for 2 or more characters may have; a ground that only holds
                           # the group smaller than this has NO plan for that cast (the backdrop is refused for it and another is picked). One character is never shrunk, so it is exempt.
REL_FULL = 0.95            # R208: ranking tier: at or above this the figures are (nearly) full size; between MIN_REL and this they are a little smaller: full-size backdrops rank first


@lru_cache(maxsize=1)
def _data() -> Dict[str, Any]:
    try:
        with open(PLANS_PATH, encoding="utf-8") as f:
            raw = json.load(f)
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def reload() -> None:
    _data.cache_clear()


def _frame(aspect: str) -> Frame:
    return Frame.parse(aspect, "1080p")


def landscape(aspect: str) -> bool:
    return aspect == "16:9"


def record(scene_id: str, aspect: str) -> Optional[Dict[str, Any]]:
    """The stored stage record of a backdrop in a shape, or None."""
    if isinstance(scene_id, str) and scene_id.startswith("cbg_"):   # R485: a creator's own background uses the neutral studio's stage plan of its shape
        from common import stage_background
        scene_id = stage_background.alias(scene_id)
    p = (_data().get("plans") or {}).get(scene_id)
    r = p.get(aspect) if isinstance(p, dict) else None
    return r if isinstance(r, dict) else None


def casts(scene_id: str, aspect: str) -> List[int]:
    r = record(scene_id, aspect)
    return [int(c) for c in (r or {}).get("casts", [])]


def plan(scene_id: str, aspect: str, n: int, side: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The stored plan for `n` characters (1..4) in this shape, with `y` (the ground line) added; None when the backdrop has none for this cast.
    n == 1: `side` is the side the single figure stands on (left or right); when only the other side has a plan, that one is used."""
    r = record(scene_id, aspect)
    if r is None or n not in casts(scene_id, aspect):
        return None
    p = (r.get("plans") or {}).get(str(n))
    if not isinstance(p, dict):
        return None
    if n == 1:
        p = p.get(side if side in ("left", "right") else "left") or p.get("right" if side != "right" else "left")
        if p is None:
            return None
    return {**p, "y": float(r["y"])}


def quality(scene_id: str, aspect: str, n: int, side: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """How good the stored plan of a cast size is, from the plan alone (no picture, no model): None when the backdrop has no plan for it.
      rel      the figure scale relative to nominal (1.0 = full size; MIN_REL is the floor for 2 or more characters)
      fig_h    the figure height, a share of the frame height
      board_w  the board's width and height, shares of the frame
      gap      the clear space between the group's bodies and the board (wide frames: sideways; square and tall: from the heads up to the board's foot), a share of the frame side
      tier     0 = figures at REL_FULL or more, 1 = smaller (ranking: tier first)
    Clutter behind the figures is NOT measured: the stored zones hold ground and the hazards that block it, not the painted objects behind the figures (that needs the picture)."""
    p = plan(scene_id, aspect, n, side)
    if p is None:
        return None
    fr = _frame(aspect)
    ppu = p["fig_h"] * fr.H / FIG_UNITS
    k = float(p.get("scale", 1.0))
    rel = rel_scale(aspect, n, p["fig_h"], k)
    x0, y0, x1, y1 = p["board"]
    boxes = [body_box(x, p["y"], ppu, aspect) for x in p["xs"]]
    if landscape(aspect):
        gaps = [x0 - max(b[2] for b in boxes)] if p["mode"] == "side" and p["xs"][0] < x0 else [min(b[0] for b in boxes) - x1] if p["mode"] == "side" else \
            [x0 - boxes[0][2], boxes[-1][0] - x1]
    else:
        gaps = [min(b[1] for b in boxes) - y1]
    return {"rel": round(rel, 3), "fig_h": p["fig_h"], "board_w": round(x1 - x0, 3), "board_h": round(y1 - y0, 3), "gap": round(min(gaps), 3), "mode": p["mode"],
            "tier": 0 if rel >= REL_FULL - 1e-9 else 1}


def slot_sides(scene_id: str, aspect: str, n: int) -> Optional[Tuple[str, ...]]:
    """R212: on which side of the frame every figure of a cast of `n` stands, in cast order ('L' left of the middle, 'R' right), from the stored plan; None without a plan.
    Used to pick the second place of a conversation so that every character stays on the same side across the cut where the slot geometry allows."""
    p = plan(scene_id, aspect, n)
    return None if p is None else tuple("L" if x < 0.5 else "R" for x in p["xs"])


# ----------------------------------------------------------------------------- geometry shared by the build, the layout and the checks
def metrics(aspect: str, n: int, y: float, k: float) -> Optional[Tuple[float, float]]:
    """-> (figure height as a share of the frame height, ppu in drawing units) of `n` figures standing on the row y at the size factor k; None when the figure would be too small or its head
    would leave the frame (below the top margin)."""
    fr = _frame(aspect)
    H = float(fr.H)
    cap = sz.caption_top(fr)
    if landscape(aspect):
        depth = max(0.72, min(1.0, 1.0 + 0.9 * (y - cap)))      # smaller with distance, as the older placement did (FAR_SCALE_K)
        fig_h = FIG_WIDE[n] * k * depth * H
        top_clear = 0.03 * H
    else:
        fig_h = (y * H - fr.margin_top) * FIG_SPAN[n] * k
        top_clear = float(fr.margin_top)
    ppu = fig_h / FIG_UNITS
    if fig_h < MIN_FIG * H or y * H - TALLEST * ppu < top_clear:
        return None
    if n >= 2 and rel_scale(aspect, n, fig_h / H, k) < MIN_REL - 1e-9:
        return None
    return fig_h / H, ppu


def rel_scale(aspect: str, n: int, fig_h: float, k: float) -> float:
    """The figure scale relative to nominal: 16:9 the height share against the nominal share of the cast size (so the loss to distance counts, as the viewer sees it); the other shapes the size factor."""
    return fig_h / FIG_WIDE[n] if landscape(aspect) else k


def body_box(x: float, y: float, ppu: float, aspect: str) -> Tuple[float, float, float, float]:
    """The body box of a figure standing at (x, y) (shares of the frame) as (x0, y0, x1, y1) in shares."""
    fr = _frame(aspect)
    s = SIZE_MAX * ppu
    return (x - BODY_L * s / fr.W, y - TALLEST * ppu / fr.H, x + BODY_R * s / fr.W, y)


def foot_half(ppu: float, aspect: str) -> float:
    return sz.HALF_FOOT * ppu / _frame(aspect).W


def _ok_row(m: np.ndarray, r: int, half_cells: int) -> np.ndarray:
    """ok[c]: the cells c-half..c+half of row r are all ground (c a cell index)."""
    mw = m.shape[1]
    row = m[r].astype(np.int64)
    pre = np.concatenate([[0], np.cumsum(row)])
    c = np.arange(mw)
    lo, hi = c - half_cells, c + half_cells
    inside = (lo >= 0) & (hi < mw)
    cnt = pre[np.clip(hi + 1, 0, mw)] - pre[np.clip(lo, 0, mw)]
    return inside & (cnt == 2 * half_cells + 1)


def _runs(row: np.ndarray) -> List[Tuple[float, float]]:
    mw = len(row)
    out, start = [], None
    for i, v in enumerate(list(row) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((round(start / mw, 4), round(i / mw, 4)))
            start = None
    return out


def _group_pos(mw: int, n: int, ppu: float, aspect: str) -> np.ndarray:
    """x of every figure, in cell units (n x mw), for each candidate group centre cell: exactly PITCH apart (the centre cell's middle plus the offsets)."""
    fr = _frame(aspect)
    pc = PITCH * ppu / fr.W * mw
    offs = np.array([(i - (n - 1) / 2.0) * pc for i in range(n)])
    return np.arange(mw)[None, :] + 0.5 + offs[:, None]


def _valid_groups(m: np.ndarray, r: int, n: int, ppu: float, aspect: str) -> np.ndarray:
    """Candidate group centres (cell indices, ascending) at which all `n` figures stand on ground on row r, whole body boxes inside the frame margins."""
    mw = m.shape[1]
    fr = _frame(aspect)
    half = int(math.ceil(foot_half(ppu, aspect) * mw)) + 1
    ok = _ok_row(m, r, half)
    pos = _group_pos(mw, n, ppu, aspect)
    idx = np.floor(pos).astype(int)
    inside = np.all((idx >= 0) & (idx < mw), axis=0)
    valid = inside & np.all(ok[np.clip(idx, 0, mw - 1)], axis=0)
    s = SIZE_MAX * ppu
    valid &= (pos[0] / mw - BODY_L * s / fr.W >= EDGE) & (pos[-1] / mw + BODY_R * s / fr.W <= 1.0 - EDGE)
    return np.where(valid)[0]


def _xs(c: int, mw: int, n: int, ppu: float, aspect: str) -> List[float]:
    pos = _group_pos(mw, n, ppu, aspect)
    return [round(float(pos[i, c] / mw), 4) for i in range(n)]


def _board_wide(fr: Frame, x0: float, x1: float) -> Optional[List[float]]:
    """The board in the clear span [x0, x1] (shares of the width), centred, the frame's own top and the content bottom (above the caption band); None when too narrow."""
    avail = x1 - x0
    top, bottom = (fr.margin_top + 30.0) / fr.H, fr.content_bottom(True) / float(fr.H)
    if bottom - top < BOARD_MIN_H["16:9"]:
        return None
    w = min(avail, BOARD_MAXW)
    if w < BOARD_MIN_W - 1e-9:
        return None
    cx = (x0 + x1) / 2
    return [round(cx - w / 2, 6), round(top, 6), round(cx + w / 2, 6), round(bottom, 6)]


def _wide_plan(m: np.ndarray, r: int, y: float, n: int, k: float, aspect: str) -> Dict[str, Any]:
    """16:9 plans for `n` figures on row r at size factor k: {"left": P, "right": P} for n == 1, else {"best": P} (or {}): P without `y`."""
    mt = metrics(aspect, n, y, k)
    if mt is None:
        return {}
    fig_h, ppu = mt
    fr = _frame(aspect)
    mw = m.shape[1]
    s = SIZE_MAX * ppu
    bl, br = BODY_L * s / fr.W, BODY_R * s / fr.W
    cands = _valid_groups(m, r, n, ppu, aspect)
    if len(cands) == 0:
        return {}
    mx = fr.margin_x / fr.W
    base = {"fig_h": round(fig_h, 4), "scale": k}

    def side_plan(side: str, c: int) -> Optional[Dict[str, Any]]:
        xs = _xs(c, mw, n, ppu, aspect)
        if side == "left":
            board = _board_wide(fr, xs[-1] + br + GAP, 1.0 - mx)
        else:
            board = _board_wide(fr, mx, xs[0] - bl - GAP)
        return None if board is None else {"mode": "side", "side": side, "xs": xs, **base, "board": board}

    if n == 1:
        out = {}
        for side in ("left", "right"):
            anchor = ANCHOR_1 if side == "left" else 1.0 - ANCHOR_1
            c = int(cands[np.argmin(np.abs((cands + 0.5) / mw - anchor))])    # the nearest ground to the preferred x
            # the single figure stands on its side of the frame: its x never crosses the middle
            if (side == "left") != ((c + 0.5) / mw < 0.5):
                inside = [int(v) for v in cands if ((v + 0.5) / mw < 0.5) == (side == "left")]
                if not inside:
                    continue
                c = min(inside, key=lambda v: abs((v + 0.5) / mw - anchor))
            p = side_plan(side, c)
            if p:
                out[side] = p
        return out
    best = None
    if n == 2:   # between: one at each edge, the board in the clear gap, only when the gap is wide
        mono = _valid_groups(m, r, 1, ppu, aspect)
        if len(mono):
            cl, cr = int(mono[0]), int(mono[-1])
            xl, xr = (cl + 0.5) / mw, (cr + 0.5) / mw
            gap_x0, gap_x1 = xl + br + GAP, xr - bl - GAP
            if xr - xl > 0.1 and gap_x1 - gap_x0 >= BETWEEN_MIN_W:
                board = _board_wide(fr, gap_x0, gap_x1)
                if board:
                    best = {"mode": "between", "side": None, "xs": [round(xl, 4), round(xr, 4)], **base, "board": board}
    if best is None:   # the group on the side that leaves the board the most room (ties: left)
        opts = []
        for side, c in (("left", int(cands[0])), ("right", int(cands[-1]))):
            p = side_plan(side, c)
            if p:
                opts.append((-(p["board"][2] - p["board"][0]), side != "left", p))
        if opts:
            best = min(opts, key=lambda t: (t[0], t[1]))[2]
    return {"best": best} if best else {}


def _above_plan(m: np.ndarray, r: int, y: float, n: int, k: float, aspect: str) -> Dict[str, Any]:
    """Square and tall frames: a row of figures on the line, the board above their heads (full width). n == 1: {"left": P, "right": P}, else {"best": P}."""
    mt = metrics(aspect, n, y, k)
    if mt is None:
        return {}
    fig_h, ppu = mt
    fr = _frame(aspect)
    mw = m.shape[1]
    cands = _valid_groups(m, r, n, ppu, aspect)
    if len(cands) == 0:
        return {}
    head = y - TALLEST * ppu * 1.05 / fr.H
    bx0, bx1 = fr.margin_x * 0.8 / fr.W, 1.0 - fr.margin_x * 0.8 / fr.W
    by0, by1 = (fr.margin_top + 10.0) / fr.H, head - 20.0 / fr.H
    if by1 - by0 < BOARD_MIN_H[aspect]:
        return {}
    board = [round(bx0, 6), round(by0, 6), round(bx1, 6), round(by1, 6)]
    base = {"fig_h": round(fig_h, 4), "scale": k, "board": board}

    def at(pref: float, side: Optional[str]) -> Optional[Dict[str, Any]]:
        pool = cands
        if n == 1 and side:
            pool = np.array([v for v in cands if ((v + 0.5) / mw < 0.5) == (side == "left")], dtype=int)
            if len(pool) == 0:
                return None
        c = int(pool[np.argmin(np.abs((pool + 0.5) / mw - pref))])
        return {"mode": "above", "side": side, "xs": _xs(c, mw, n, ppu, aspect), **base}

    if n == 1:
        out = {}
        for side, pref in (("left", 0.30), ("right", 0.70)):
            p = at(pref, side)
            if p:
                out[side] = p
        return out
    p = at(0.5, None)
    return {"best": p} if p else {}


def _plans_at_row(m: np.ndarray, r: int, aspect: str) -> Dict[int, Dict[str, Any]]:
    """For one row: the best plan of every cast size (the largest size factor that works)."""
    mh = m.shape[0]
    y = round((r + 0.5) / mh, 4)
    if int(y * mh) != r:
        y = round((r + 0.5001) / mh, 4)
    build = _wide_plan if landscape(aspect) else _above_plan
    out: Dict[int, Dict[str, Any]] = {}
    for n in range(1, MAX_N + 1):
        for k in SCALES:
            got = build(m, r, y, n, k, aspect)
            if got:
                out[n] = got
                break
    return out


def compute_shape(scene_id: str, aspect: str) -> Optional[Dict[str, Any]]:
    """The stage record of a backdrop in a shape from its ground mask, or None when no cast size has a valid plan. Pure and deterministic."""
    m = sz._mask(scene_id, aspect)
    if m is None:
        return None
    fr = _frame(aspect)
    mh = m.shape[0]
    row_hi = int(math.floor((sz.caption_top(fr) - FEET_GAP) * mh - 0.5))   # the row's middle (the feet) is above the gap
    row_lo = int(math.ceil(ROW_LO * mh))
    best: Optional[Tuple[Tuple, int, Dict[int, Dict[str, Any]]]] = None
    for r in range(row_hi, row_lo - 1, -1):
        if not m[r].any():
            continue
        got = _plans_at_row(m, r, aspect)
        if not got:
            continue
        ns = sorted(got)
        top3 = sum(1 for n in (1, 2, 3) if n in got)
        score = (top3, int(4 in got), round(sum(got[n].get("best", got[n].get("left", got[n].get("right")))["scale"] for n in ns), 3), r)
        if best is None or score > best[0]:
            best = (score, r, got)
    if best is None:
        return None
    _, r, got = best
    y = round((r + 0.5) / mh, 4)
    if int(y * mh) != r:
        y = round((r + 0.5001) / mh, 4)
    plans: Dict[str, Any] = {}
    for n, g in got.items():
        plans[str(n)] = g if n == 1 else g["best"]
    return {"y": y, "runs": _runs(m[r]), "casts": sorted(got), "plans": plans}


def compute_zone(scene_id: str) -> Dict[str, Dict[str, Any]]:
    """The stage records of every shape the backdrop is served in."""
    e = sz.entry(scene_id)
    if not sz.usable(scene_id):
        return {}
    native = (e or {}).get("native", "16:9")
    out = {}
    served = [a for a in ((e or {}).get("served") or []) if a in SHAPES] or sz.SERVED.get(native, sz.SERVED["16:9"])   # R437: a record may name the shapes it is served in (a picture drawn for ONE shape)
    for asp in served:
        rec = compute_shape(scene_id, asp)
        if rec:
            out[asp] = rec
    return out


def ground_line(rec: Dict[str, Any]) -> Dict[str, Any]:
    """The `ground_line` record stand_zone stores for a shape, from a stage record: the line y (band y +- BAND), the figure height of the largest cast and the casts 1..3 the product serves."""
    ns = [n for n in rec["casts"] if n <= 3]
    big = rec["plans"][str(max(ns))] if ns else None
    if big is not None and max(ns) == 1:
        big = big.get("left") or big.get("right")
    y = rec["y"]
    return {"y": y, "band": [round(max(0.0, y - BAND), 4), round(min(1.0, y + BAND), 4)], "figure_h": (big or {}).get("fig_h", 0.0), "max_cast": max(ns) if ns else 0, "casts": ns}


def build_all(zone_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Stage plans of every usable backdrop (or those listed); backdrops with no plan in any shape are left out."""
    ids = zone_ids if zone_ids is not None else sorted((sz._data().get("zones") or {}))
    plans: Dict[str, Any] = {}
    for sid in ids:
        rec = compute_zone(sid)
        if rec:
            plans[sid] = rec
    return {"version": 1, "plans": plans}


@lru_cache(maxsize=1)
def silhouettes() -> Dict[str, Dict[str, float]]:
    """The MEASURED silhouette of every presenter character at rest, from the real sprites: {id: {left, right, above, below}} in drawing units per (ppu x size), measured from the feet
    contact point (x of the figure, `ground`). `below` is how far the sprite's lowest pixel is under the line (feet anchor: about 0), `above` the height. Slow (draws each character once):
    used by the tests and backend/scripts/stage_verify.py, never at render time."""
    from PIL import Image

    from . import vector_presenter as vp
    from .scenes.elements import presenter as pe

    out: Dict[str, Dict[str, float]] = {}
    for cid in sorted(pe.CAST):
        ch = vp.load_cached(cid, 2.0, pe.CAST[cid]["size"])
        left = right = above = below = None
        for t in (0.5, 1.5, 2.5, 4.0):
            pe._PERF.clear()
            perf = pe.performance({"character": cid, "heading": "x", "enter": False, "speech": []}, 6.0, 0.0, "left", room=None, geom=ch.g)
            pose, ex = perf.pose(t, ch.g)
            layer = Image.new("RGBA", (800, 1000), (0, 0, 0, 0))
            gx, gy = 400, 800
            ch.draw(layer, gx + ex["x"] * ch.ppu, gy, pose)
            bb = layer.getbbox()
            if bb is None:
                continue
            vals = ((bb[0] - gx) / ch.ppu, (bb[2] - gx) / ch.ppu, (gy - bb[1]) / ch.ppu, (bb[3] - gy) / ch.ppu)
            left = vals[0] if left is None else min(left, vals[0])
            right = vals[1] if right is None else max(right, vals[1])
            above = vals[2] if above is None else max(above, vals[2])
            below = vals[3] if below is None else max(below, vals[3])
        out[cid] = {"left": round(left, 1), "right": round(right, 1), "above": round(above, 1), "below": round(below, 1)}
    pe._PERF.clear()
    vp.load_cached.cache_clear()
    return out


def real_boxes(lay: Dict[str, Any], aspect: str, cast: List[str]) -> List[Tuple[float, float, float, float]]:
    """The body box (shares of the frame) of every laid-out figure from the MEASURED silhouettes of its character."""
    from .scenes.elements import presenter as pe

    fr = _frame(aspect)
    sil = silhouettes()
    figs = lay.get("figures") or [{"x": lay["x"], "ppu": lay["ppu"], "ground": lay["ground"]}]
    out = []
    for f, cid in zip(figs, cast):
        s = f["ppu"] * pe.CAST[cid]["size"]
        m = sil[cid]
        out.append(((f["x"] + m["left"] * s) / fr.W, (f["ground"] - m["above"] * s) / fr.H, (f["x"] + m["right"] * s) / fr.W, (f["ground"] + m["below"] * s) / fr.H))
    return out


# ----------------------------------------------------------------------------- the checks (tests, script, hard check)
def layout_problems(scene_id: str, aspect: str, lay: Dict[str, Any]) -> List[str]:
    """The rules of `check` applied to a LAID OUT scene (what the renderer will draw): feet on the ground and on the line, bodies in the frame, the board clear of figures, captions and margins."""
    fr = _frame(aspect)
    figs = lay.get("figures") or [{"x": lay["x"], "ppu": lay["ppu"], "ground": lay["ground"]}]
    f0 = figs[0]
    x0, y0, x1, y1 = lay["content"]
    p = {"y": float(f0["ground"]) / fr.H, "xs": [f["x"] / fr.W for f in figs], "fig_h": FIG_UNITS * f0["ppu"] / fr.H, "board": [x0 / fr.W, y0 / fr.H, x1 / fr.W, y1 / fr.H],
         "mode": lay.get("stage_mode")}
    return check(scene_id, aspect, len(figs), p)



def check(scene_id: str, aspect: str, n: int, p: Dict[str, Any], boxes: Optional[List[Tuple[float, float, float, float]]] = None) -> List[str]:
    """Every rule a plan must keep, as a list of broken rules (empty = valid). `boxes`: the real silhouette boxes (x0, y0, x1, y1 shares) of the figures when known."""
    bad: List[str] = []
    fr = _frame(aspect)
    y, xs = float(p["y"]), p["xs"]
    ppu = float(p["fig_h"]) * fr.H / FIG_UNITS
    if len(xs) != n:
        bad.append("wrong number of figures")
    m = sz._mask(scene_id, aspect)
    if m is None:
        return bad + ["no ground mask"]
    mh = m.shape[0]
    ln = sz.line(scene_id, aspect)
    for x in xs:
        if not sz.feet_on_ground(scene_id, aspect, x, y, foot_half(ppu, aspect)):
            bad.append(f"foot ({x:.3f}, {y:.3f}) is not on the ground")
        if ln is None or not (ln["band"][0] - 1e-3 <= y <= ln["band"][1] + 1e-3):
            bad.append("foot row outside the ground line band")
        if y > sz.caption_top(fr) - FEET_GAP + 1e-3:
            bad.append("feet under the caption band")
    bxs = [body_box(x, y, ppu, aspect) for x in xs]
    use = boxes or bxs
    for b in use:
        if b[0] < 0 or b[2] > 1 or b[1] < 0 or b[3] > 1:
            bad.append("body outside the frame")
        if b[1] * fr.H < (0.03 * fr.H if landscape(aspect) else fr.margin_top) - 1e-6:
            bad.append("head above the top margin")
    for a, b in zip(xs, xs[1:]):
        if (b - a) * fr.W < PITCH * ppu * 0.995:
            bad.append("figures closer than the pitch")
    bd = p.get("board")
    if not bd:
        bad.append("no board")
        return bad
    x0, y0, x1, y1 = bd
    if x0 * fr.W < fr.margin_x * (0.8 if not landscape(aspect) else 1.0) - 1.0 or x1 * fr.W > fr.W - fr.margin_x * (0.8 if not landscape(aspect) else 1.0) + 1.0:
        bad.append("board outside the safe margins")
    if y0 * fr.H < fr.margin_top - 1.0:
        bad.append("board over the corner mark's rows")
    if y1 * fr.H > fr.content_bottom(True) + 1.0 or y1 > sz.caption_top(fr) + 1e-6:
        bad.append("board over the caption band")
    if (y1 - y0) < BOARD_MIN_H[aspect] - 1e-6 or (landscape(aspect) and (x1 - x0) < min(BOARD_MIN_W, BETWEEN_MIN_W if p.get("mode") == "between" else BOARD_MIN_W) - 1e-6):
        bad.append("board too small")
    for b in use:
        if not (b[2] <= x0 or b[0] >= x1 or b[3] <= y0 or b[1] >= y1):
            bad.append("board overlaps a figure")
    return bad
