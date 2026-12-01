"""Look variants of the sketchboard (R324 PROTOTYPE, docs/SKETCHBOARD_DESIGN_REVIEW_R324.md). Not wired into the renderer: nothing imports this module, so today's
look is unchanged by its existence.

Everything here is a pure function of a finished board frame (and of the scene time for the camera drift): no model, no asset, no state between frames, the same
layout, timing and data model. A variant is a handful of numbers; "classic" is the identity.

  classic  today's board, returned untouched (the same object)
  studio   the same board on LIT paper: a soft key light from the upper left that falls off towards the far corner, a fine static paper grain, ink that is a
           blue-black instead of a neutral black and whose density varies slowly along the board (a marker is never evenly wet)
  night    the same board as a dark slate: paper becomes a deep blue-grey, ink becomes chalk-light, colours keep their hue

Cost: three small fields per frame size, built once and kept (about 14 MB at 1080p as float16 and int8), and a few NumPy passes per frame.
"""
import math
from typing import Dict, Tuple

import numpy as np
from PIL import Image

from . import board as bd

VARIANTS: Dict[str, Dict[str, float]] = {
    "classic": {},
    "studio": {"light": 0.105, "grain": 3.2, "density": 0.12, "tone": 1.0, "warm": 5.0},
    "night": {"light": 0.16, "grain": 2.0, "density": 0.06, "tone": 0.0, "dark": 1.0},
}
INK_TONE = (20, 26, 44)          # studio ink: a blue-black (today's is the neutral (26, 26, 30))
SLATE = (24, 30, 41)             # night paper
CHALK_L = 238.0                  # luminance of black ink on the slate
_LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
_FIELDS: Dict[Tuple[int, int, int], Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}


def _low(r: np.random.Generator, w: int, h: int, cell: int) -> np.ndarray:
    """Smooth noise in about -1..1 with features `cell` pixels wide."""
    g = r.normal(0, 1, (h // cell + 3, w // cell + 3)).astype(np.float32)
    a = np.asarray(Image.fromarray(g).resize((w, h), Image.BICUBIC), np.float32)
    return np.clip(a / 1.6, -1.0, 1.0)


def fields(w: int, h: int, seed: int = 7) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(light 0..1: 0 under the key light, 1 in the far corner; grain -1..1, fine and static; density -1..1, slow) for a frame size. One size is kept at a time."""
    key = (w, h, seed)
    if key not in _FIELDS:
        _FIELDS.clear()
        r = np.random.default_rng(seed)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        m = float(max(w, h))
        d = np.hypot((xx - 0.30 * w) / m, (yy - 0.22 * h) / m) / math.hypot(0.70, 0.78)      # the key light stands over the upper left third
        light = np.clip(d, 0.0, 1.0) ** 1.6
        fine = r.normal(0, 1, (h, w)).astype(np.float32)
        grain = np.clip(0.6 * fine + 0.4 * _low(r, w, h, 3), -2.0, 2.0) / 2.0
        _FIELDS[key] = (light.astype(np.float16), np.round(grain * 127).astype(np.int8), _low(r, w, h, max(24, int(m / 14))).astype(np.float16))
    return _FIELDS[key]


def apply(im: Image.Image, variant: str = "classic", seed: int = 7) -> Image.Image:
    """A finished board frame (RGB) in the look `variant`. Unknown variant or "classic": the frame itself, untouched."""
    v = VARIANTS.get(variant) or {}
    if not v:
        return im
    a = np.asarray(im.convert("RGB"), np.float32)
    h, w = a.shape[:2]
    light, grain, dens = fields(w, h, seed)
    paper = np.array(bd.PAPER, np.float32)
    lum = a @ _LUMA
    ink = np.clip((float(paper @ _LUMA) - lum) / 200.0, 0.0, 1.0)                       # 0 on paper, about 1 on black ink
    if v.get("density"):                                                               # the marker is wetter here, drier there: only where there is ink or colour
        a = paper + (a - paper) * (1.0 - v["density"] * 0.5 * (1.0 + dens.astype(np.float32)))[..., None]
    if v.get("tone"):                                                                  # neutral dark ink leans to blue-black; coloured ink is left alone
        chroma = a.max(axis=2) - a.min(axis=2)
        k = ink * np.clip(1.0 - chroma / 50.0, 0.0, 1.0) * v["tone"]
        a = a + k[..., None] * (np.array(INK_TONE, np.float32) - np.array(bd.INK, np.float32))
    if v.get("dark"):                                                                  # luminance turned over, hue kept
        lum = a @ _LUMA
        c = a - lum[..., None]
        t = np.clip(lum / (0.955 * float(paper @ _LUMA)), 0.0, 1.0)                    # the paper's own faint mottling must not come back as blotches on the slate
        base = float(np.array(SLATE, np.float32) @ _LUMA)
        chroma = a.max(axis=2) - a.min(axis=2)
        new = base + (CHALK_L - base) * (1.0 - t) + 0.80 * chroma * t                  # a colour that was light on paper (a fill, a highlighter) stays a colour, not a dark stain
        a = new[..., None] + c * 1.15 + (np.array(SLATE, np.float32) - base) * t[..., None]
        a = a * (1.0 - v["light"] * light.astype(np.float32))[..., None]
    else:
        a = a * (1.0 - v["light"] * light.astype(np.float32))[..., None]               # light falls off away from the key
        a[..., 2] -= v.get("warm", 2.0) * light.astype(np.float32)                     # and warms a little as it does
    a = a + (grain.astype(np.float32) * (v.get("grain", 0.0) / 127.0))[..., None]
    return Image.fromarray(np.clip(a + 0.5, 0, 255).astype(np.uint8), "RGB")


def drift(view: Tuple[float, float, float], t: float, dur: float, size: Tuple[int, int], amount: float = 0.03) -> Tuple[float, float, float]:
    """A slow push-in on a resting board: the view (x, y, width) of a frame of `size` (w, h) narrows by `amount` over the scene, about its own centre.
    `amount` 0: the view itself."""
    if amount <= 0 or dur <= 0:
        return view
    k = 1.0 - amount * bd.ease(t / dur)
    x, y, w = view
    return (x + w * (1.0 - k) / 2.0, y + w * size[1] / float(size[0]) * (1.0 - k) / 2.0, w * k)


def contrast(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    """WCAG contrast ratio of two sRGB colours (1..21)."""
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    la, lb = (0.2126 * lin(x[0]) + 0.7152 * lin(x[1]) + 0.0722 * lin(x[2]) for x in (a, b))
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)
