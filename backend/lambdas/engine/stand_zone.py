"""Where characters STAND on a cartoon backdrop (docs/CARTOON_GROUND_2026-11-28.md).

A backdrop of the catalog is a picture; a character is only credible when its feet are on the ground of that picture. Each backdrop therefore carries a STAND ZONE (stored in
`common/vector_stand_zones.json`, and with the catalog item in the bucket's `meta.json`): the walkable ground and the hazards (water, sky, void behind an edge, stairs) as polygons in the
picture's own normalised coordinates (0..1, y down), found offline by backend/scripts/vector_stand_audit.py and checked by eye.

The engine turns a zone into a mask for the shape of the video (the scene is shown as a centre crop in the shapes it was not drawn for, exactly as engine/vector_scene.frame_for does),
shrinks it a little (the scene's slow push-in and parallax move the ground), and engine/stage_plan.py turns the mask into the STAGE PLAN of every cast size (docs/CARTOON_STAGE_PLANS_2026-11-29.md):
one straight ground line (the feet row), the x of every figure and the board's rectangle, all with FEET ON THE MASK. The layout (presenter._stand) only reads the stored plan.
  * nobody fits (or no board fits beside them) -> the backdrop is REFUSED for that cast and shape (`holds` is False): another backdrop is picked, and when none holds the cast the drawn ground stays.
A backdrop without a usable zone is not offered to characters (it stays for scenes without characters). `violations` is the hard check run on a plan and in the tests: no foot point
outside the ground, none on a hazard.
Pure functions of (zone data, shape, cast size); nothing is fetched at render time.
"""
import json
import math
import os
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ZONES_PATH = os.environ.get("STAND_ZONES_PATH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common", "vector_stand_zones.json")
ASPECT_RATIO = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0, "4:5": 0.8}
NATIVE_RATIO = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0, "4:5": 0.8}   # R437: the presenter backdrops are drawn for each of the four shapes (a raster picture per shape, no centre crop); the vector catalog has the first two only
PROC_ID = "ground_floor"     # the DRAWN ground (engine/procedural_ground.py): a backdrop type of its own whose zone is stored like any other (native "any": drawn for every shape)
BEACH_ID = "ground_beach"   # the drawn ground of a SEA topic: sea and sky above the horizon, a sand floor below it (the same zone geometry; docs/SEA_BACKDROP_2_2026-11-28.md)
DRAWN = (PROC_ID, BEACH_ID)  # every drawn ground: no package, nothing to fetch, never a pick of the catalog search
SERVED = {"16:9": ("16:9", "1:1"), "9:16": ("9:16", "4:5"), "1:1": ("1:1",), "4:5": ("4:5",), "any": ("16:9", "9:16", "1:1", "4:5")}   # the video shapes a backdrop is offered for (engine/vector_policy.SCENE_SHAPE): a scene is never stretched to another shape. A zone record may carry `served` (R437): the shapes it is served in, when that is fewer than the native shape's pair
MASK_W = 192                  # the mask is drawn this wide (the other side follows the shape): 0.5 percent of the width per cell
SNAP_BOTTOM = 0.07           # the same at the bottom: outlines of a model end a little short of the picture edge
SNAP = 0.04                  # ground within this share of the picture edge is taken to reach the edge
ERODE = 0.018                 # the ground shrinks by this share of the frame height (the motion of the scene is handled by MOTION below; this is the margin of a hand-drawn outline)
MARGIN = 1.12                 # = scenes/elements/vector_scene.MARGIN: every layer of a catalog scene is drawn 12 percent larger than the frame, and the frame shows its MIDDLE: picture (u, v) is at frame 0.5 + (u - 0.5) * 1.12
PUSH, PAN = 0.07, 0.025       # the default slow push-in and pan of every catalog scene (vector_scene.frame; no manifest overrides them): the nearest layer grows by PUSH and travels PAN of the width
Z_GROUND, Z_OBJECT = 0.4, 1.0   # the depth (manifest z, 0 far .. 1 near) of the lawn / floor layers and of the nearest layers (solid objects stand there): the push and the pan of a layer grow with it (vector_scene.frame)


def _motion(z: float) -> List[Tuple[float, float]]:
    """(scale about the centre, shift in shares of the width) of a layer of depth z over the whole scene (start, middle, end of the push; both ends of the pan)."""
    g = 0.25 + 0.75 * z
    return [(MARGIN * (1.0 + PUSH * g * f), tx * (0.2 + 0.8 * z)) for f in (0.0, 0.5, 1.0) for tx in (-PAN, 0.0, PAN)]


MOTION_GROUND, MOTION_OBJECT = _motion(Z_GROUND), _motion(Z_OBJECT)   # the ground must hold at every one of the first; a hazard blocks at every one of the second
HALF_FOOT = 30.0              # design units, at the figure's scale: half the span of the two feet (stance 13 + a shoe)


@lru_cache(maxsize=1)
def _data() -> Dict[str, Any]:
    try:
        with open(ZONES_PATH, encoding="utf-8") as f:
            raw = json.load(f)
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def reload() -> None:
    _data.cache_clear()
    _mask.cache_clear()
    holds.cache_clear()
    from . import stage_plan

    stage_plan.reload()


def entry(scene_id: str) -> Optional[Dict[str, Any]]:
    """The stored zone record of a backdrop, or None when it has none."""
    zs = _data().get("zones")
    if isinstance(scene_id, str) and scene_id.startswith("cbg_"):   # R485: a creator's own background stands on the neutral studio's geometry of its shape
        from common import stage_background
        scene_id = stage_background.alias(scene_id)
    e = zs.get(scene_id) if isinstance(zs, dict) else None
    return e if isinstance(e, dict) else None


def disabled(scene_id: str) -> bool:
    e = entry(scene_id)
    return bool(e and e.get("disabled"))


def usable(scene_id: str) -> bool:
    e = entry(scene_id)
    return bool(e and e.get("usable") and not e.get("disabled") and e.get("ground"))


def horizon(aspect: str, scene_id: str = PROC_ID) -> Optional[float]:
    """Where a drawn ground (PROC_ID, BEACH_ID) begins in a frame of this shape, as a share of the height; None for a catalog backdrop."""
    e = entry(scene_id)
    h = (e or {}).get("horizon")
    return float(h[aspect]) if isinstance(h, dict) and aspect in h else None


def has_line(scene_id: str) -> bool:
    return any(line(scene_id, a) for a in ASPECT_RATIO)



def line(scene_id: str, aspect: str) -> Optional[Dict[str, Any]]:
    """The stored IDEAL GROUND LINE of a backdrop for a video shape: {"y": share of the height where the feet sit (1.0: the figure is cut at the waist and the ground must reach the
    bottom edge), "band": [lo, hi] the rows allowed for depth, "figure_h": the figure's height as a share of the frame height at the line, "max_cast": 1..3}. REQUIRED: a backdrop
    without a line for a shape is not eligible for characters in that shape."""
    e = entry(scene_id)
    gl = (e or {}).get("ground_line")
    ln = gl.get(aspect) if isinstance(gl, dict) else None
    if not isinstance(ln, dict) or not isinstance(ln.get("band"), (list, tuple)) or len(ln["band"]) != 2:
        return None
    try:
        return {"y": float(ln["y"]), "band": [float(ln["band"][0]), float(ln["band"][1])], "figure_h": float(ln.get("figure_h", 0.0)), "max_cast": int(ln.get("max_cast", 0)), "casts": [int(c) for c in ln.get("casts", [])]}
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------------- from the picture's coordinates to the frame's
def _crop(native: str, aspect: str) -> Tuple[float, float, float, float]:
    """The share of the picture a frame shows: (x0, y0, x1, y1), the centre crop that covers the frame."""
    if native == "any":
        return (0.0, 0.0, 1.0, 1.0)
    an, af = NATIVE_RATIO.get(native, 16 / 9), ASPECT_RATIO[aspect]
    if af < an:
        vw = af / an
        return ((1 - vw) / 2, 0.0, (1 + vw) / 2, 1.0)
    vh = an / af
    return (0.0, (1 - vh) / 2, 1.0, (1 + vh) / 2)


@lru_cache(maxsize=1024)
def _mask(scene_id: str, aspect: str) -> Optional[np.ndarray]:
    """Boolean ground mask of the frame (rows x cols), after the hazards are cut out and the edges pulled in. None without a usable zone."""
    e = entry(scene_id)
    if not usable(scene_id) or aspect not in ASPECT_RATIO:
        return None
    native = e.get("native") if e.get("native") in NATIVE_RATIO or e.get("native") == "any" else "16:9"
    x0, y0, x1, y1 = _crop(native, aspect)
    mw = MASK_W
    mh = max(8, int(round(mw / ASPECT_RATIO[aspect])))

    def pts(poly: Sequence[Sequence[float]], kk: float, tx: float) -> List[Tuple[float, float]]:   # picture -> frame: the margin zoom about the centre (and the pan), then the shape's centre crop
        return [(((0.5 + (float(p[0]) - 0.5) * kk + tx) - x0) / (x1 - x0) * mw, ((0.5 + (float(p[1]) - 0.5) * kk) - y0) / (y1 - y0) * mh) for p in poly]

    def snap(poly: Sequence[Sequence[float]]) -> List[Tuple[float, float]]:   # ground that ends a hair short of the picture edge goes on to it (a model outline is never exact there)
        return [(0.0 if p[0] < SNAP else 1.0 if p[0] > 1 - SNAP else float(p[0]), 1.0 if p[1] > 1 - SNAP_BOTTOM else float(p[1])) for p in poly]

    grounds = (e.get("ground_by_aspect") or {}).get(aspect) or e.get("ground") or []   # a drawn ground has its own outline per shape
    mg, mo = ([(1.0, 0.0)], [(1.0, 0.0)]) if native == "any" else (MOTION_GROUND, MOTION_OBJECT)   # a drawn ground is painted in frame coordinates, a catalog picture is zoomed and moves
    held = None
    for kk, tx in mg:   # the ground holds only where it is ground during the whole motion of its layer
        im = Image.new("L", (mw, mh), 0)
        dr = ImageDraw.Draw(im)
        for poly in grounds:
            if len(poly) >= 3:
                dr.polygon(pts(snap(poly), kk, tx), fill=255)
        a_ = np.array(im) > 127
        held = a_ if held is None else (held & a_)
    for kk, tx in mo:   # a hazard blocks wherever it is during the whole motion of the nearest layers
        im = Image.new("L", (mw, mh), 0)
        dr = ImageDraw.Draw(im)
        for poly in e.get("hazards") or []:
            if len(poly) >= 3:
                dr.polygon(pts(poly, kk, tx), fill=255)
        held = held & ~(np.array(im) > 127)
    im = Image.fromarray((held * 255).astype(np.uint8))
    k = max(1, int(round(ERODE * mh)))
    pad = k + 1
    big = Image.new("L", (mw + 2 * pad, mh + 2 * pad), 0)
    big.paste(im, (pad, pad))
    arr = np.array(big)
    arr[:pad, pad:pad + mw] = arr[pad:pad + 1, pad:pad + mw]          # the frame's edge is not a hazard: the ground carries on beyond it
    arr[pad + mh:, pad:pad + mw] = arr[pad + mh - 1:pad + mh, pad:pad + mw]
    arr[:, :pad] = arr[:, pad:pad + 1]
    arr[:, pad + mw:] = arr[:, pad + mw - 1:pad + mw]
    eroded = Image.fromarray(arr).filter(ImageFilter.MinFilter(2 * k + 1))
    out = np.array(eroded)[pad:pad + mh, pad:pad + mw] > 127
    return out


def to_picture(native: str, aspect: str, x: float, y: float, z: float = Z_GROUND) -> Tuple[float, float]:
    """The point of the backdrop's own picture (thumbnail coordinates 0..1) that lies at frame position (x, y) half way through the scene's push-in: the inverse of what `_mask` draws."""
    x0, y0, x1, y1 = _crop(native, aspect)
    k = 1.0 if native == "any" else MARGIN * (1.0 + PUSH * (0.25 + 0.75 * z) * 0.5)
    return 0.5 + ((x0 + x * (x1 - x0)) - 0.5) / k, 0.5 + ((y0 + y * (y1 - y0)) - 0.5) / k


# ----------------------------------------------------------------------------- feet and captions
def feet_on_ground(scene_id: str, aspect: str, x: float, y: float, half: float) -> bool:
    """Are the soles of a figure at (x, y) (frame shares; y >= 1: the feet are below the frame, so the ground must reach the bottom edge there) on the ground, +-half (share of the width)?"""
    m = _mask(scene_id, aspect)
    if m is None:
        return False
    mh, mw = m.shape
    row = min(mh - 1, max(0, int(y * mh))) if y < 1.0 else mh - 1
    a, b = int(math.floor((x - half) * mw)), int(math.ceil((x + half) * mw)) - 1
    if a < 0 or b >= mw:
        return False
    return bool(m[row, a:b + 1].all())


def caption_top(frame: Any) -> float:
    """Where the caption lines of a frame begin, as a share of the height (design units: the band is `max_lines` lines of the caption size above `bottom`, plus the pill's padding).
    Feet of a whole figure stay above it (docs/SEA_DEFECTS_2026-11-28.md); read only: the caption position itself is the frame's business."""
    c = frame.caption
    return (float(c["bottom"]) - c.get("max_lines", 2) * float(c["size"]) * 1.32 - 30.0) / float(frame.H)


# ----------------------------------------------------------------------------- the question the planner asks, and the hard check
def _cast_props(scene_id: str, n: int) -> Dict[str, Any]:
    ids = ("fox", "bear", "owl", "cat")[:max(1, n)]
    return {"character": ids[0], "side": "left", "backdrop": scene_id, **({"cast": list(ids)} if n >= 2 else {})}


def layout_for(props: Dict[str, Any], aspect: str, captions: bool = True) -> Dict[str, Any]:
    """The real presenter layout (the one the renderer uses) for these props, in a frame of this shape."""
    from types import SimpleNamespace

    from .frame import Frame
    from .scenes.elements import presenter as pe

    fr = Frame.parse(aspect, "1080p")
    ctx = SimpleNamespace(frame=fr, captions=captions, top=fr.margin_top, bottom=fr.content_bottom(captions), box=fr.box(captions))
    return pe.layout(props, ctx)


@lru_cache(maxsize=4096)
def holds(scene_id: str, aspect: str, n: int, captions: bool = True) -> bool:
    """May `n` characters (1 to 4; the product serves 3) stand on this backdrop in a video of this shape, with a board? True when the stored stage plan has an entry for that cast and the layout
    the renderer uses places it, so the answer cannot drift from what is drawn."""
    if not usable(scene_id) or aspect not in ASPECT_RATIO:
        return False
    from . import stage_plan

    if line(scene_id, aspect) is None or n not in stage_plan.casts(scene_id, aspect):
        return False
    try:
        return not layout_for(_cast_props(scene_id, n), aspect, captions).get("unplaced")
    except Exception:  # noqa: BLE001 - a backdrop that cannot be tested is not offered
        return False


def derive_lines(scene_id: str) -> Dict[str, Dict[str, Any]]:
    """The ground line of every shape the backdrop is served in, from its stage plans (engine/stage_plan.py: one straight line per shape, no model call). A shape the ground cannot serve gets no entry."""
    from . import stage_plan

    return {asp: stage_plan.ground_line(rec) for asp, rec in stage_plan.compute_zone(scene_id).items()}


def max_cast(scene_id: str, aspect: str) -> int:
    return max([n for n in (1, 2, 3) if holds(scene_id, aspect, n)] or [0])


def capable(aspect: str, n: int, ids: Optional[Sequence[str]] = None) -> List[str]:
    """Every catalog backdrop (or those of `ids`) that can hold a cast of `n` in this shape, sorted by id; the drawn ground is not among them (it is the last resort, never a pick)."""
    pool = list(ids) if ids is not None else sorted((_data().get("zones") or {}))
    return [s for s in pool if s not in DRAWN and holds(s, aspect, n)]


def eligible(scene_ids: Sequence[str], aspect: str, n: int) -> List[str]:
    """The backdrops among `scene_ids` (order kept) that can hold a cast of `n` in a video of this shape."""
    return [s for s in scene_ids if holds(s, aspect, n)]


def foot_points(props: Dict[str, Any], aspect: str, captions: bool = True) -> List[Tuple[float, float]]:
    """Where the soles of the characters of a presenter scene are, in shares of the frame (y above 1: below the frame)."""
    lay = layout_for(props, aspect, captions)
    from .frame import Frame

    fr = Frame.parse(aspect, "1080p")
    figs = lay.get("figures") or [{"x": lay["x"], "ground": lay["ground"]}]
    return [(f["x"] / fr.W, f["ground"] / fr.H) for f in figs]


def violations(plan: Dict[str, Any], aspect: str) -> List[Dict[str, Any]]:
    """The hard check: for every presenter scene of the plan with a backdrop, every foot point lies on the ground of that backdrop (and on no hazard); a backdrop that has no
    usable zone for characters, or cannot hold the cast, is a violation too. -> [{beat, backdrop, why}] (empty = fine)."""
    out: List[Dict[str, Any]] = []
    for i, b in enumerate(plan.get("beats") or []):
        sc = b.get("scene") or {}
        p = sc.get("props") or {}
        bd = p.get("backdrop")
        if sc.get("type") != "presenter" or not bd:
            continue
        if disabled(bd):
            out.append({"beat": i, "backdrop": bd, "why": "retired"})
            continue
        if not usable(bd):
            out.append({"beat": i, "backdrop": bd, "why": "no usable stand zone"})
            continue
        try:
            lay = layout_for(p, aspect)
        except Exception as e:  # noqa: BLE001
            out.append({"beat": i, "backdrop": bd, "why": f"layout failed {type(e).__name__}"})
            continue
        if lay.get("unplaced"):
            out.append({"beat": i, "backdrop": bd, "why": "the cast does not fit the ground"})
            continue
        from . import stage_plan

        for why in stage_plan.layout_problems(bd, aspect, lay):
            out.append({"beat": i, "backdrop": bd, "why": why})
    return out


def strip_violations(plan: Dict[str, Any], aspect: str) -> List[Dict[str, Any]]:
    """Plan repair: a backdrop that fails the check is taken off that scene (the plain background stays); returns what was taken off."""
    bad = violations(plan, aspect)
    for v in bad:
        sc = plan["beats"][v["beat"]].get("scene") or {}
        (sc.get("props") or {}).pop("backdrop", None)
    return bad
