#!/usr/bin/env python3
"""R437: turn the chosen generated pictures into the five presenter backdrops (docs/PRESENTER_BACKDROPS_R437.md). NO model call, no network: local pixels only.

  python backend/scripts/presenter_backdrops_r437_build.py --src DIR [--only office_bright] [--review DIR] [--no-register]

For every (backdrop, shape) of `docs/presenter_backdrops_r437/selection.json`:
  1. the exact shape (the sizes the model was asked for are kept; anything else is centre-cropped and resized to the shape);
  2. a hard horizontal SEAM in the floor (a patch of foreground floor the model painted against the far floor) is softened into a ramp (`soften_seams`);
  3. one grade per backdrop: hue pulled to the 16:9 master of the same backdrop, a light blur everywhere and a stronger one in the middle where the board hangs (calm), the exposure
     brought down just enough that the board paper keeps an edge against the wall, a soft vignette;
  4. the calm patch: the rectangle the pinned VideoMK lockup is drawn in (engine/scenes/elements/_locator._WM_RECTS, tests/test_watermark_r408.py), grown by a margin for the push-in and the pan,
     is replaced by the smoothest picture that meets the colours around it (a harmonic fill, feathered edge, a little blur if needed) until its mean gradient is under 0.5 grey levels per pixel and its luma standard deviation under 19, so the mark never sits on an edge;
  5. saved as an optimised JPEG next to a manifest, in `backend/lambdas/engine/assets/presenter_backdrops/<id>/` (id = `<backdrop>_<w>x<h>`), the format `engine/vector_scene.py` draws
     (one raster layer, the same push-in and pan as every catalog scene);
  6. the ground (the clean floor, found from the picture's pixels) is written to `common/vector_stand_zones.json`, the (hidden, vector-less) catalog items to `common/vector_catalog_index.json`,
     and `vector_stage_build.py` recomputes the stage plans (feet row, figure sizes, board rectangle for 1 to 4 characters) exactly as for every other backdrop.
The provenance (prompt, model, size, cost, date, sha256 of the source and of the shipped picture, every grading number) goes to `docs/presenter_backdrops_r437/manifest.json`.
Re-running is idempotent: the same sources give the same bytes.
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import shutil
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, HERE)

ASSETS = os.path.join(ROOT, "backend", "lambdas", "engine", "assets", "presenter_backdrops")
DOCS = os.path.join(ROOT, "docs", "presenter_backdrops_r437")
SELECTION = os.path.join(DOCS, "selection.json")
MANIFEST = os.path.join(DOCS, "manifest.json")
ZONES = os.path.join(ROOT, "backend", "lambdas", "common", "vector_stand_zones.json")
PLANS = os.path.join(ROOT, "backend", "lambdas", "common", "vector_stage_plans.json")
INDEX = os.path.join(ROOT, "backend", "lambdas", "common", "vector_catalog_index.json")

KNOB = "presenter_backdrops_on"
SHAPES = {"16:9": (2048, 1152), "9:16": (1152, 2048), "1:1": (1536, 1536), "4:5": (1280, 1600)}
SUFFIX = {"16:9": "16x9", "9:16": "9x16", "1:1": "1x1", "4:5": "4x5"}
JPEG_QUALITY = 90

# Per backdrop: title and catalog words, and the blur of the calm middle (pixels at a 2048 wide picture; the picture's own sharpness differs: the brick wall needs the most)
META: Dict[str, Dict[str, Any]] = {
    "office_bright": {"title": "Bright open office", "tags": ["office", "open plan", "bright", "business", "modern", "plants", "presenter"], "mood": "bright", "calm": 2.5,
                      "topics": "business, work, productivity, tech, marketing, education, explainer", "palette": ["#e9e4dd", "#cfc7bd", "#9db98a", "#b5cfd8", "#d8b98b"]},
    "meeting_glass": {"title": "Glass meeting room with city skyline", "tags": ["meeting room", "glass", "city skyline", "business", "corporate", "modern", "presenter"], "mood": "professional", "calm": 3.0, "knee": (0.60, 0.45),
                      "topics": "business, finance, strategy, leadership, news, corporate, explainer", "palette": ["#d5dce6", "#b9c4d2", "#8fa3b8", "#e8e6e1", "#c9b79c"]},
    "home_office_cosy": {"title": "Cosy home office", "tags": ["home office", "bookshelf", "plant", "cosy", "warm", "lifestyle", "presenter"], "mood": "warm", "calm": 3.0,
                         "topics": "lifestyle, wellness, remote work, learning, books, personal finance, advice, explainer", "palette": ["#f1e3d0", "#d9a867", "#9fb28b", "#c9714f", "#e9d2b1"]},
    "coworking_loft": {"title": "Creative co-working studio", "tags": ["co-working", "loft", "brick wall", "warm lamps", "creative", "startup", "presenter"], "mood": "creative", "calm": 5.0,
                       "topics": "startups, design, creativity, marketing, tech, culture, business-light, explainer", "palette": ["#e6b8a0", "#d99b78", "#e8d3b4", "#8fa77a", "#f1e1c4"]},
    "studio_neutral": {"title": "Minimal neutral studio", "tags": ["studio", "podcast", "minimal", "neutral", "gradient wall", "desk lamp", "formal", "presenter"], "mood": "calm", "calm": 1.5,
                       "topics": "interview, talk, formal, news, legal, finance, education, any serious or light topic", "palette": ["#d9d0c6", "#c4b8ab", "#e3d8cb", "#e2b36f", "#8d9c78"]},
}
ORDER = ["office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral"]
USE_FOR = "business-light, business, explainer, education, tech, lifestyle, wellness, finance, news, presenter, sketchboard"
AVOID_FOR = "kids, children, fantasy, space, sea, nature"

# the grade (every backdrop, every shape)
GLOBAL_BLUR = 0.7          # pixels at 2048 wide: takes the grain of the generation off
CALM_BOX = (0.10, 0.08, 0.90, 0.62)   # the middle where a board hangs (share of the picture)
CALM_FEATHER = 0.14
Y_MAX_BOARD = 0.72         # relative luminance (0..1) the middle of the picture may have at most: the board paper (251, 248, 243: 0.94) then has at least 1.29 : 1 against the wall behind it
VIGNETTE = 0.06
HUE_PULL = 0.6             # how far the a/b means of a shape are pulled to the 16:9 master of the same backdrop


# ----------------------------------------------------------------------------- colour helpers
def srgb_to_lin(a: np.ndarray) -> np.ndarray:
    return np.where(a > 0.04045, ((a + 0.055) / 1.055) ** 2.4, a / 12.92)


def lin_to_srgb(a: np.ndarray) -> np.ndarray:
    a = np.clip(a, 0.0, 1.0)
    return np.where(a > 0.0031308, 1.055 * a ** (1 / 2.4) - 0.055, 12.92 * a)


def luminance(rgb01: np.ndarray) -> np.ndarray:
    lin = srgb_to_lin(rgb01)
    return 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]


_M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
_WP = np.array([0.95047, 1.0, 1.08883])


def to_lab(rgb01: np.ndarray) -> np.ndarray:
    xyz = srgb_to_lin(rgb01) @ _M.T / _WP
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def from_lab(lab: np.ndarray) -> np.ndarray:
    fy = (lab[..., 0] + 16) / 116
    fx, fz = fy + lab[..., 1] / 500, fy - lab[..., 2] / 200
    f = np.stack([fx, fy, fz], axis=-1)
    xyz = np.where(f ** 3 > 0.008856, f ** 3, (f - 16 / 116) / 7.787) * _WP
    lin = xyz @ np.linalg.inv(_M).T
    return lin_to_srgb(lin)


def fit(im: Image.Image, shape: str) -> Image.Image:
    """The exact shape: a centre crop to the ratio, then a resize to the shipped size (identity when the model gave exactly that)."""
    w, h = SHAPES[shape]
    if im.size == (w, h):
        return im
    r = w / h
    iw, ih = im.size
    if iw / ih > r:
        nw = int(round(ih * r))
        im = im.crop(((iw - nw) // 2, 0, (iw - nw) // 2 + nw, ih))
    else:
        nh = int(round(iw / r))
        im = im.crop((0, (ih - nh) // 2, iw, (ih - nh) // 2 + nh))
    return im.resize((w, h), Image.LANCZOS)


# ----------------------------------------------------------------------------- seams
def refine_seams(rgb: np.ndarray, approx: List[float], window: float = 0.03) -> List[Tuple[int, float]]:
    """The seams named in selection.json (a seam is a row where the whole floor steps in brightness at once: a patch of foreground floor the model painted against the far floor; named by eye
    because a wall-floor line and a skirting board look the same to a program), each moved to the row within `window` of the height that has the strongest coherent step: [(row, step in 0..255)]."""
    h, w = rgb.shape[:2]
    small = np.asarray(Image.fromarray(rgb).convert("L").resize((w // 4, h // 4), Image.BILINEAR), dtype=float)
    H = small.shape[0]
    k = max(2, H // 90)
    out: List[Tuple[int, float]] = []
    for a in approx:
        best: Optional[Tuple[int, float]] = None
        for y in range(max(k + 1, int((a - window) * H)), min(H - k - 2, int((a + window) * H))):
            step = small[y + 1:y + 1 + k].mean(axis=0) - small[y - k + 1:y + 1].mean(axis=0)
            if max((step > 1.0).mean(), (step < -1.0).mean()) >= 0.85 and (best is None or abs(float(np.median(step))) > abs(best[1])):
                best = (y * 4, float(np.median(step)))
        if best is not None:
            out.append(best)
    return out


def soften_seams(rgb: np.ndarray, seams: List[Tuple[int, float]]) -> np.ndarray:
    """A vertical blur whose weight is a bell around each seam row: the step becomes a ramp 8 percent of the height long (a floor that falls off from lit to matte, which it is)."""
    if not seams:
        return rgb
    h, w = rgb.shape[:2]
    a = rgb.astype(np.float32)
    sig = max(6.0, 0.02 * h)
    # a vertical gaussian blur by separable convolution on the rows
    rad = int(sig * 3)
    ker = np.exp(-0.5 * (np.arange(-rad, rad + 1) / sig) ** 2)
    ker /= ker.sum()
    pad = np.pad(a, ((rad, rad), (0, 0), (0, 0)), mode="edge")
    blur = np.zeros_like(a)
    for i, kv in enumerate(ker):
        blur += kv * pad[i:i + h]
    ys = np.arange(h, dtype=np.float32)
    wgt = np.zeros(h, dtype=np.float32)
    for y, _ in seams:
        wgt = np.maximum(wgt, np.exp(-0.5 * ((ys - y) / (0.03 * h)) ** 2))
    wgt = wgt[:, None, None]
    return np.clip(a * (1 - wgt) + blur * wgt, 0, 255).astype(np.uint8)


# ----------------------------------------------------------------------------- the grade
def smooth_mask(w: int, h: int) -> np.ndarray:
    x0, y0, x1, y1 = CALM_BOX
    xs = (np.arange(w) + 0.5) / w
    ys = (np.arange(h) + 0.5) / h

    def ramp(v: np.ndarray, lo: float, hi: float) -> np.ndarray:
        t = np.clip(np.minimum(v - lo, hi - v) / CALM_FEATHER + 0.5, 0.0, 1.0)
        return t * t * (3 - 2 * t)

    return (ramp(xs, x0, x1)[None, :] * ramp(ys, y0, y1)[:, None]).astype(np.float32)


def grade(rgb: np.ndarray, calm_sigma: float, hue_ref: Optional[Tuple[float, float]], knee: Optional[Tuple[float, float]] = None) -> Tuple[np.ndarray, Dict[str, Any]]:
    h, w = rgb.shape[:2]
    scale = w / 2048.0
    info: Dict[str, Any] = {}
    im = Image.fromarray(rgb)
    base = np.asarray(im.filter(ImageFilter.GaussianBlur(GLOBAL_BLUR * scale)), dtype=np.float32)
    calm = np.asarray(im.filter(ImageFilter.GaussianBlur(max(GLOBAL_BLUR, calm_sigma) * scale)), dtype=np.float32)
    m = smooth_mask(w, h)[..., None]
    a = (base * (1 - m) + calm * m) / 255.0
    # hue: pull the a/b means to the master's
    lab = to_lab(a)
    mean_ab = (float(lab[..., 1].mean()), float(lab[..., 2].mean()))
    if hue_ref is not None:
        da, db = (hue_ref[0] - mean_ab[0]) * HUE_PULL, (hue_ref[1] - mean_ab[1]) * HUE_PULL
        lab[..., 1] += da
        lab[..., 2] += db
        info["hue_shift_ab"] = [round(da, 2), round(db, 2)]
        a = from_lab(lab)
    else:
        info["hue_shift_ab"] = [0.0, 0.0]
    # exposure: the middle (where the board hangs) at most Y_MAX_BOARD
    x0, y0, x1, y1 = CALM_BOX
    mid = a[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
    y_mid = float(np.median(luminance(mid)))
    k = min(1.0, Y_MAX_BOARD / max(y_mid, 1e-6))
    info["median_luminance_before"] = round(y_mid, 4)
    info["exposure_gain_linear"] = round(k, 4)
    lin = srgb_to_lin(a) * k
    if knee:   # highlight roll-off (the glass room: a bright sky behind the board would leave the paper almost no edge): luminance above `knee` keeps `slope` of its excess, hue kept
        yl = 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]
        y2 = np.where(yl > knee[0], knee[0] + (yl - knee[0]) * knee[1], yl)
        lin = lin * (y2 / np.maximum(yl, 1e-6))[..., None]
        info["highlight_knee"] = list(knee)
    a = lin_to_srgb(lin)
    # vignette
    ys, xs = (np.arange(h) + 0.5) / h - 0.5, (np.arange(w) + 0.5) / w - 0.5
    r2 = (xs[None, :] ** 2 + ys[:, None] ** 2) / 0.5
    a = a * (1 - VIGNETTE * np.clip(r2, 0, 1))[..., None]
    out = np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8)
    mid2 = out[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)].astype(np.float32) / 255.0
    info["median_luminance_after"] = round(float(np.median(luminance(mid2))), 4)
    info["mean_ab_before"] = [round(mean_ab[0], 2), round(mean_ab[1], 2)]
    return out, info


def mean_ab(rgb: np.ndarray) -> Tuple[float, float]:
    lab = to_lab(rgb.astype(np.float32) / 255.0)
    return float(lab[..., 1].mean()), float(lab[..., 2].mean())


# ----------------------------------------------------------------------------- the calm patch under the watermark
WM_MARGIN = 0.025          # share of the picture's width and height added around the pinned lockup rectangle (push-in 1.03 at the end and the pan move the picture under the mark)
WM_FEATHER = 0.04         # share of the width: the soft edge of the patch
WM_GRAD_MAX, WM_STD_MAX = 0.5, 19.0
WM_GRAD_TARGET, WM_STD_TARGET = 0.42, 16.0   # the build aims under these so the pinned limits keep a margin after the JPEG


def watermark_box(shape: str, w: int, h: int, margin: float = WM_MARGIN) -> Tuple[int, int, int, int]:
    """The pinned lockup rectangle of this frame (design px) as pixels of a w x h picture, grown by `margin`."""
    from engine.frame import _DESIGN
    from engine.scenes.elements._locator import _WM_RECTS
    dw, dh = _DESIGN[shape]
    x0, y0, x1, y1 = _WM_RECTS[shape]
    return (max(0, int((x0 / dw - margin) * w)), max(0, int((y0 / dh - margin) * h)), min(w, int(np.ceil((x1 / dw + margin) * w))), min(h, int(np.ceil((y1 / dh + margin) * h))))


def patch_stats(rgb: np.ndarray, box: Tuple[int, int, int, int]) -> Tuple[float, float]:
    """(mean gradient magnitude in grey levels per pixel, luma standard deviation) of the box."""
    x0, y0, x1, y1 = box
    y = np.asarray(Image.fromarray(rgb[y0:y1, x0:x1]).convert("L"), dtype=np.float64)
    gy, gx = np.gradient(y)
    return float(np.hypot(gx, gy).mean()), float(y.std())


def _harmonic_fill(rgb: np.ndarray, dom: Tuple[int, int, int, int], cell: int = 4, iters: int = 4000) -> np.ndarray:
    """The smoothest picture that has the same colours as `rgb` on the ring just outside `dom` (x0, y0, x1, y1): the solution of Laplace's equation (a membrane, no texture and no new edge), solved on a grid
    of `cell` pixel cells by Jacobi sweeps and enlarged smoothly. A blur of the box would mix a shelf and a wall into a grey mud; this keeps the colours of the edge it meets."""
    h, w = rgb.shape[:2]
    x0, y0, x1, y1 = dom
    low = np.asarray(Image.fromarray(rgb).resize((max(1, w // cell), max(1, h // cell)), Image.BOX), dtype=np.float64)
    lh, lw = low.shape[:2]
    cx0, cy0, cx1, cy1 = x0 // cell, y0 // cell, int(np.ceil(x1 / cell)), int(np.ceil(y1 / cell))
    cx1, cy1 = min(cx1, lw), min(cy1, lh)
    ry0, ry1, rx0, rx1 = max(0, cy0 - 1), min(lh, cy1 + 1), max(0, cx0 - 1), min(lw, cx1 + 1)   # the domain with a ring of known cells (the sweeps only touch this crop)
    sub = low[ry0:ry1, rx0:rx1].copy()
    ys, xs = slice(cy0 - ry0, cy1 - ry0), slice(cx0 - rx0, cx1 - rx0)
    sub[ys, xs] = sub[max(0, cy0 - ry0 - 1):cy0 - ry0 + 1, :].mean(axis=(0, 1))   # a start: the colour of the top edge
    for _ in range(iters):
        pad = np.pad(sub, ((1, 1), (1, 1), (0, 0)), mode="edge")                      # the picture's own edges: no gradient across them
        avg = 0.25 * (pad[:-2, 1:-1] + pad[2:, 1:-1] + pad[1:-1, :-2] + pad[1:-1, 2:])
        sub[ys, xs] = avg[ys, xs]
    u = low.copy()
    u[ry0:ry1, rx0:rx1] = sub
    big = Image.fromarray(np.clip(u + 0.5, 0, 255).astype(np.uint8)).resize((lw * cell, lh * cell), Image.BICUBIC)
    out = np.asarray(big, dtype=np.float32)
    full = np.zeros((h, w, 3), dtype=np.float32)
    full[:min(h, out.shape[0]), :min(w, out.shape[1])] = out[:h, :w]
    return full


def calm_patch(rgb: np.ndarray, shape: str) -> Tuple[np.ndarray, Dict[str, Any]]:
    h, w = rgb.shape[:2]
    box = watermark_box(shape, w, h)
    x0, y0, x1, y1 = box
    before = patch_stats(rgb, box)
    fw = max(2.0, WM_FEATHER * w)
    dom = (max(0, int(x0 - fw)), max(0, int(y0 - fw)), min(w, int(np.ceil(x1 + fw))), min(h, int(np.ceil(y1 + fw))))
    fill = _harmonic_fill(rgb, dom)
    yy, xx = np.mgrid[0:h, 0:w]
    dxo = np.maximum(np.maximum(x0 - xx, xx - (x1 - 1)), 0).astype(np.float32)   # distance outside the pinned box (0 inside it)
    dyo = np.maximum(np.maximum(y0 - yy, yy - (y1 - 1)), 0).astype(np.float32)
    t = np.clip(1.0 - np.hypot(dxo, dyo) / fw, 0.0, 1.0)                           # 1 on the whole box, falling to 0 over `fw` pixels around it
    mask = (t * t * (3 - 2 * t))[..., None]
    sigma = 0.0
    out = rgb
    for _ in range(10):
        f = fill if sigma == 0 else np.asarray(Image.fromarray(np.clip(fill + 0.5, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(sigma)), dtype=np.float32)
        out = np.clip(rgb.astype(np.float32) * (1 - mask) + f * mask + 0.5, 0, 255).astype(np.uint8)
        g, sd = patch_stats(out, box)
        if g <= WM_GRAD_TARGET and sd <= WM_STD_TARGET:
            break
        sigma = 8.0 if sigma == 0 else sigma * 1.6
    g_all, s_all = patch_stats(out, box)
    return out, {"box": [x0, y0, x1, y1], "before": [round(before[0], 3), round(before[1], 2)], "after": [round(g_all, 3), round(s_all, 2)], "extra_blur_px": round(sigma, 1)}


# ----------------------------------------------------------------------------- the ground (the clean floor, from the pixels)
def floor_profile(rgb: np.ndarray, thr: float = 7.0, lo: float = 0.40) -> np.ndarray:
    """For 192 columns: the highest row (share of the height) from which the floor runs unbroken down to the bottom edge: going up from the bottom, the first place where the colour at row y differs from the colour a
    few rows below by more than `thr` (CIE Lab distance). A pot, a chair leg or a table foot standing on the floor stops the walk at its base; the wall-floor line stops it at the wall."""
    h, w = rgb.shape[:2]
    n = 192
    sm = Image.fromarray(rgb).resize((n, int(round(n * h / w))), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.0))
    A = to_lab(np.asarray(sm, dtype=np.float32) / 255.0)
    H = A.shape[0]
    k = max(3, int(H * 0.035))
    tops = []
    for x in range(n):
        y = H - 1 - k
        while y > int(H * lo):
            if np.linalg.norm(A[y, x] - A[y + k, x]) > thr:
                break
            y -= 1
        tops.append((y + k) / H)
    t = np.array(tops)
    pad = np.pad(t, 4, mode="edge")
    return np.array([np.median(pad[i:i + 9]) for i in range(n)])


def ground_record(top: float, hazards: List[List[float]], shape: str, title: str) -> Dict[str, Any]:
    """Ground and hazards in the picture's own 0..1 coordinates (y down). `top` is the row, set by eye on the picture (selection.json), below which the floor is clean and empty at EVERY x outside the
    boxes: the wall-floor line, the bases of the furniture standing on the floor and the seams are all above it. `hazards` are boxes [x0, x1, bottom] for the few things whose base is lower than
    `top` (a pot at the frame's edge): they are cut out of the ground from `top` down to `bottom` (+ a margin). `floor_profile` below is only the diagnostic that the pictures of the review use."""
    ground = [[[0.0, round(top, 4)], [1.0, round(top, 4)], [1.0, 1.0], [0.0, 1.0]]]
    hz = [[[x0, round(top, 4)], [x1, round(top, 4)], [x1, round(min(1.0, bottom + 0.012), 4)], [x0, round(min(1.0, bottom + 0.012), 4)]] for x0, x1, bottom in hazards]
    return {"usable": True, "native": shape, "served": [shape], "ground": ground, "hazards": hz,
            "reason": f"{title}: one clean, empty, matte floor from the wall line to the bottom edge (floor row set by eye, checked by pixel tests, R437)", "model": "none: floor row set by eye, checked by pixels (R437)",
            "model_capacity": 0, "shapes": {}, "floor_line": round(top, 4)}


# ----------------------------------------------------------------------------- the build
def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def pkg_id(bid: str, shape: str) -> str:
    return f"{bid}_{SUFFIX[shape]}"


def build(src: str, only: Optional[List[str]] = None, review: Optional[str] = None) -> Dict[str, Any]:
    sel = json.load(open(SELECTION))
    prov: Dict[str, Any] = json.load(open(MANIFEST)) if os.path.exists(MANIFEST) else {"items": {}}
    prov.setdefault("items", {})
    refs: Dict[str, Tuple[float, float]] = {}
    for bid in ORDER:
        if only and bid not in only:
            continue
        shapes = ["16:9"] + [s for s in SHAPES if s != "16:9"]   # the master first: its hue is the reference of the others
        for shape in shapes:
            cand = sel[bid][shape]["file"]
            sp = os.path.join(src, bid, cand + ".jpg")
            meta = json.load(open(os.path.join(src, bid, cand + ".json")))
            raw = open(sp, "rb").read()
            im = fit(Image.open(io.BytesIO(raw)).convert("RGB"), shape)
            rgb = np.asarray(im)
            seams = refine_seams(rgb, sel[bid][shape].get("seams", []))
            rgb = soften_seams(rgb, seams)
            ref = refs.get(bid)
            out, info = grade(rgb, META[bid]["calm"], ref, META[bid].get("knee"))
            if shape == "16:9":
                refs[bid] = mean_ab(out)
            out, wm = calm_patch(out, shape)
            buf = io.BytesIO()
            Image.fromarray(out).save(buf, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True, subsampling=2)
            jpg = buf.getvalue()
            pid = pkg_id(bid, shape)
            d = os.path.join(ASSETS, pid)
            os.makedirs(d, exist_ok=True)
            open(os.path.join(d, "bg.jpg"), "wb").write(jpg)
            a, b = (int(x) for x in shape.split(":"))
            man = {"name": pid, "aspect": [a, b], "source_size": list(SHAPES[shape]),
                   "layers": [{"file": "bg.jpg", "name": "backdrop", "z": 0.4, "raster": True}], "motion": {"push": 0.05, "pan": 0.02}}
            json.dump(man, open(os.path.join(d, "manifest.json"), "w"), indent=1)
            g = sel[bid][shape]["ground"]
            zone = ground_record(float(g["top"]), g.get("hazards", []), shape, META[bid]["title"])
            prov["items"][pid] = {
                "backdrop": bid, "shape": shape, "title": META[bid]["title"], "source": {"file": f"{bid}/{cand}.jpg", "sha256": sha(raw), "bytes": len(raw)},
                "generation": {k: meta.get(k) for k in ("provider", "model", "size", "quality", "seed", "seed_note", "prompt_version", "date", "usd", "prompt")},
                "chosen_because": sel[bid][shape].get("why", ""),
                "post": {"seams_softened_at_rows": [[int(y), round(float(s), 2)] for y, s in seams], "calm_blur_px_at_2048": META[bid]["calm"], "global_blur_px_at_2048": GLOBAL_BLUR, "vignette": VIGNETTE,
                         "hue_pull": HUE_PULL if ref else 0.0, "y_max_board": Y_MAX_BOARD, **info, "watermark_patch": wm, "jpeg_quality": JPEG_QUALITY},
                "shipped": {"file": f"backend/lambdas/engine/assets/presenter_backdrops/{pid}/bg.jpg", "bytes": len(jpg), "sha256": sha(jpg), "size": list(SHAPES[shape])},
                "floor_line": zone["floor_line"], "hazards": len(zone["hazards"]),
            }
            prov["items"][pid]["_zone"] = zone
            print(f"{pid}: {len(jpg) // 1024} KB, seams {len(seams)}, floor line {zone['floor_line']}, hazards {len(zone['hazards'])}, mid luminance {info['median_luminance_before']} -> {info['median_luminance_after']}")
    return prov


def register(prov: Dict[str, Any]) -> None:
    zones = json.load(open(ZONES))
    index = json.load(open(INDEX))
    mine = {p for p, r in prov["items"].items() if "_zone" in r}   # only what this run built (a run with --only leaves the other backdrops as they are)
    had = {it["id"]: it for it in index["items"] if it["id"] in mine}   # an item that already has its search vectors (presenter_backdrops_r437_vectors.py) keeps them
    index["items"] = [it for it in index["items"] if it["id"] not in mine]
    for pid, rec in sorted(prov["items"].items()):
        if pid not in mine:
            continue
        z = dict(rec["_zone"])
        z.pop("floor_line", None)
        zones["zones"][pid] = z
        bid, shape = rec["backdrop"], rec["shape"]
        m = META[bid]
        a, b = (int(x) for x in shape.split(":"))
        item = {
            "id": pid, "title": f"{m['title']} ({shape})", "category": "business", "mood": m["mood"], "tags": m["tags"], "topics": m["topics"], "aspects": [shape], "palette": m["palette"], "layers": 1,
            "svg_kb": int(round(rec["shipped"]["bytes"] / 1024.0)), "use_for": USE_FOR, "avoid_for": AVOID_FOR, "motion": [],
            "knob": KNOB, "kind": "raster"}   # hidden unless `presenter_backdrops_on`; the two search vectors come from presenter_backdrops_r437_vectors.py (docs/PRESENTER_BACKDROPS_R437.md)
        old = had.get(pid, {})
        if "vi" in old and "vt" in old:
            item["vi"], item["vt"] = old["vi"], old["vt"]
        else:
            item["vectors"] = "pending"
        index["items"].append(item)
    zones["zones"] = dict(sorted(zones["zones"].items()))
    index["items"].sort(key=lambda it: it["id"])
    with open(ZONES, "w", encoding="utf-8") as f:
        json.dump(zones, f, separators=(",", ":"))
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(index, f, separators=(",", ":"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--no-register", action="store_true")
    a = ap.parse_args()
    prov = build(a.src, [x for x in a.only.split(",") if x] or None)
    items = prov["items"]
    if not a.no_register:
        register(prov)
        import vector_stage_build as vsb

        print("stage plans:", vsb.build(ZONES, PLANS, vsb.DEFAULT_OVERRIDES, False))
    for rec in items.values():
        rec.pop("_zone", None)
    prov["built"] = datetime.date.today().isoformat()
    os.makedirs(DOCS, exist_ok=True)
    json.dump(prov, open(MANIFEST, "w"), indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
