"""R424 S3 (docs/MEDIA_SOURCING_FALLBACK_R422.md 3.7): a REAL background under title-like scenes, drawn at render time from the scene's `backdrop` prop.

    props["backdrop"] = {"kind": "photo" | "clip" | "loop" | "gradient", ...}      (chosen at plan time by engine/backdrop_plan.py; absent = today's look, byte for byte)
      photo    {"asset": key, "x": +1|-1}      a verified photograph of the VIDEO ITSELF, blurred, darkened, drifting slowly (the video's own licensed media: the credit already runs on its own scene and
                                              in the description)
      clip     {"asset": key, "x": +1|-1}      a frame of one of the video's own stock clips, the same treatment (memory: the clip is loaded like it is for its own scene)
      loop     {"id": loop id, "t0": s}       one of the shipped 3D loops (backgrounds/loops, docs/HERO_LOOPS_3D.md), dark mode
      gradient {"style", "seed", "t0": s}     the procedural dark background with slow motion (engine/bg_animated.py), never a plain colour

Text stays legible by construction, not by hope: a photo or clip backdrop is capped at CAP (a third of white), so the brightest pixel that can sit under text has a relative luminance of about 0.09 and white text
has at least 6.5:1 against it (WCAG AA is 4.5:1); the lighter text colours of the theme are lifted until they clear 4.5:1 (small text) and 3:1 (accents) against that worst case. The loops and the procedural
background limit their own brightness in the quiet middle where text sits (docs/BACKGROUNDS_ANIMATED.md: 5.37:1 measured worst case). The theme handed to the scene is `theme_over(theme)`: a light theme such as `paper`
borrows the dark palette for the scene, so a pale title never lands on a dark picture.

Never face crops (owner rule): a picture is never zoomed onto a detail; it is used whole, covering the frame at its own proportions, so heavily blurred that no face or text in it is readable. Only the part that
does not fit the frame's shape is cut off, as the blurred fill behind a contained picture already is (scenes/viz_scenes.py `_contained_image`).

Cost: the blurred, darkened, dithered base is made ONCE per picture and frame shape (cached, three at most, emptied by `renderer.release_caches`); every frame is one crop-and-resize of it. A 4K canvas uses the half-size
path of `_fill`. Nothing here runs for a scene without a `backdrop` prop.
"""
import dataclasses
import functools
import math
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

from . import bg_animated
from .easing import ease_in_out_cubic, lerp, progress
from .theme import Theme, THEMES

KINDS = ("photo", "clip", "loop", "gradient")
CAP = 0.32            # the brightest a photo or clip backdrop gets, as a share of white (after the 0.85 curve)
CURVE = 0.85          # < 1 lifts the darks a little so a dim picture keeps its colour
OVERSIZE = 1.16       # the cached base is this much larger than the frame so the slow drift never shows an edge
BLUR = 2.4            # radius at 1/10 of the frame (about 24 design units)
BLUR2 = 0.75          # R541 (treatment "photo2", diagram v3): about 7.5 design units, so the picture is still recognisable behind the frosted cards
CAP2 = 0.55           # R541: the brightest "photo2" pixel before the dimming (x 0.8) and the scrim below; text sits on frosted cards (a 16 % white tint) or straight on the scrim: worst case about 7:1 for white
DIM2 = 0.8
SCRIM2 = 0.47         # R541: the darkest share of black of the scrim, behind the content and the header; the picture breathes at the edges
SHRINK = 10
DRIFT = 0.8           # share of the spare margin the drift uses
ZOOM_END = 1.05
_CACHE: Dict[Tuple[Any, ...], Image.Image] = {}
_MAX_CACHE = 3
_FALLBACK = {"style": "aurora", "palette": "midnight", "mode": "dark", "speed": 0.6}


def valid(bd: Any) -> bool:
    return isinstance(bd, dict) and bd.get("kind") in KINDS


# ----------------------------------------------------------------------------- legibility
def luminance(rgb) -> float:
    def f(c: float) -> float:
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb[:3]
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


WORST = (CAP * 255.0,) * 3   # the brightest pixel a photo or clip backdrop can have (white, capped)


def _lift(rgb, need: float):
    """The colour blended towards white just far enough to reach `need`:1 against the brightest pixel of a backdrop."""
    c = tuple(float(v) for v in rgb[:3])
    for k in range(0, 21):
        mix = tuple(v + (255.0 - v) * (k / 20.0) for v in c)
        if contrast(mix, WORST) >= need:
            return tuple(int(round(v)) for v in mix)
    return (255, 255, 255)


@functools.lru_cache(maxsize=8)
def theme_over(th: Theme) -> Theme:
    """The theme a title-like scene is drawn with over a backdrop: dark palette (a light theme borrows midnight's), text and muted lifted to 4.5:1 and accents to 3:1 against the brightest backdrop pixel."""
    base = th if th.name in ("midnight", "sunrise") else THEMES["midnight"]
    return dataclasses.replace(base, text=_lift(base.text, 4.5), muted=_lift(base.muted, 4.5), accent=_lift(base.accent, 3.0), accent2=_lift(base.accent2, 3.0))


# ----------------------------------------------------------------------------- the photo and clip base
def _base(src: Image.Image, key: Tuple[Any, ...], W: int, H: int, blur: float = BLUR, cap: float = CAP) -> Image.Image:
    """The picture covering a frame OVERSIZE times the design size, shrunk to a tenth, blurred, darkened to CAP, enlarged in float and dithered (no banding in dark gradients): cached."""
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    Wo, Ho = max(2, round(W * OVERSIZE)), max(2, round(H * OVERSIZE))
    sw, sh = src.size
    scale = max(Wo / sw, Ho / sh)
    vw, vh = Wo / scale, Ho / scale
    box = (max(0.0, (sw - vw) / 2), max(0.0, (sh - vh) / 2), min(float(sw), (sw + vw) / 2), min(float(sh), (sh + vh) / 2))   # centred cover: nothing is cropped onto a detail (no focus point, no face logic)
    small = (max(4, round(Wo / SHRINK)), max(4, round(Ho / SHRINK)))
    tiny = src.convert("RGB").resize(small, Image.BILINEAR, box=box).filter(ImageFilter.GaussianBlur(blur))
    a = (np.asarray(tiny, np.float32) / 255.0) ** CURVE * cap * 255.0
    shade = np.linspace(1.0, 0.82, small[1], dtype=np.float32)[:, None, None]   # a little deeper towards the captions
    a = a * shade
    out = np.empty((Ho, Wo, 3), np.float32)
    for c in range(3):
        out[..., c] = np.asarray(Image.fromarray(np.ascontiguousarray(a[..., c]), "F").resize((Wo, Ho), Image.BICUBIC))
    out += bg_animated._noise(Wo, Ho, 7)[..., None] * 0.9 + 0.5
    np.clip(out, 0, cap * 255.0 + 1.0, out=out)
    img = Image.fromarray(out.astype(np.uint8), "RGB")
    if len(_CACHE) >= _MAX_CACHE:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = img
    return img


def _paste_picture(cv, src: Image.Image, key: Tuple[Any, ...], bd: Dict[str, Any], lt: float, dur: float) -> None:
    from .scenes import viz_scenes as vs

    W, H = cv.W, cv.H
    two = bd.get("tr") == "photo2"   # R541: the lighter, recognisable picture of diagram v3 (a scrim darkest behind the content); absent: the treatment of before, byte for byte
    base = _base(src, key + (("photo2",) if two else ()), W, H, BLUR2 if two else BLUR, CAP2 if two else CAP)
    Wo, Ho = base.size
    p = ease_in_out_cubic(progress(lt, 0.0, max(dur, 0.5)))
    z = lerp(1.0, ZOOM_END, p)
    vw, vh = Wo / OVERSIZE / z, Ho / OVERSIZE / z
    x = 1.0 if bd.get("x", 1) >= 0 else -1.0
    cx = Wo / 2 + x * (Wo - vw) / 2 * DRIFT * (2 * p - 1)
    cy = Ho / 2
    cx = min(max(cx, vw / 2), Wo - vw / 2)
    box = (cx - vw / 2, cy - vh / 2, cx + vw / 2, cy + vh / 2)
    cv.im.paste(vs._fill(base, W * cv.ss, H * cv.ss, box, cv.ss))
    if two:
        _scrim2(cv)


_SCRIM: Dict[Tuple[int, int], Image.Image] = {}


def _scrim2(cv) -> None:
    """Dim the picture by DIM2 and lay a scrim over it: darkest (SCRIM2) behind the header and the middle where the cards sit, nothing at the bottom edge. One mask, one paste."""
    size = (cv.W * cv.ss, cv.H * cv.ss)
    m = _SCRIM.get(size)
    if m is None:
        h = size[1]
        yy = np.arange(h, dtype=np.float32) / h
        t = np.maximum(0.55 + 0.45 * np.maximum(0.0, 1.0 - np.abs(yy - 0.5) / 0.6), np.where(yy < 0.3, 0.95, 0.0))
        s1 = np.clip(t * SCRIM2, 0.0, 1.0)
        col = (1.0 - (1.0 - s1) * DIM2) * 255.0
        m = Image.fromarray(np.repeat(col[:, None], size[0], axis=1).astype(np.uint8), "L")
        if len(_SCRIM) >= 2:
            _SCRIM.pop(next(iter(_SCRIM)))
        _SCRIM[size] = m
    cv.im.paste((6, 8, 20), (0, 0) + size, m)


# ----------------------------------------------------------------------------- moving backgrounds
def _loop_spec(bd: Dict[str, Any]):
    try:
        from . import bg_loops

        return bg_loops.sanitize({"loop": bd.get("id")}, bg_loops.load_index())
    except Exception:   # noqa: BLE001 - a missing loop index is the procedural background, never a failed frame
        return None


def gradient_spec(bd: Dict[str, Any]):
    raw = {**_FALLBACK, **({"style": bd["style"]} if isinstance(bd.get("style"), str) else {}), **({"palette": bd["palette"]} if isinstance(bd.get("palette"), str) and bd["palette"] in bg_animated.PALETTES else {}), "seed": int(bd.get("seed") or 1)}   # R430: a palette fitted to the topic (absent: midnight, as before)
    return bg_animated.sanitize(raw, "midnight")


def paint(cv, bd: Dict[str, Any], th: Theme, lt: float, ctx: Any, dur: float) -> Theme:
    """Draw the backdrop on `cv` (replacing the scene's ambient background) and return the theme the scene is drawn with. Falls back, in order, to the procedural dark background:
    an unreadable picture, a missing clip or loop never leaves a plain pale card."""
    kind = bd["kind"]
    over = theme_over(th)
    midnight = THEMES["midnight"]
    t = float(bd.get("t0") or 0.0) + max(0.0, lt)
    if kind in ("photo", "clip") and bd.get("asset"):
        asset = str(bd["asset"])
        src, key = None, None
        if kind == "photo":
            src = ctx.resolve_image(asset)
            key = ("p", asset, id(src), src.size if src is not None else None, W_H(cv))
        else:
            frames = ctx.resolve_clip(asset)
            if frames is not None and len(frames) > 0:
                idx = int(len(frames) * 0.35)
                src, key = frames.frame(idx), ("c", asset, idx, W_H(cv))
        if src is not None:
            _paste_picture(cv, src, key, bd, lt, dur)
            return over
    spec = _loop_spec(bd) if kind == "loop" else None
    cv.background(midnight, t, ambience=True, anim=spec if spec is not None else gradient_spec(bd))
    return over


def W_H(cv) -> Tuple[int, int]:
    return (cv.W, cv.H)


def release() -> None:
    _CACHE.clear()
    _SCRIM.clear()
