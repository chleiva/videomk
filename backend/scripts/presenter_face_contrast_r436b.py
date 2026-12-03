#!/usr/bin/env python3
"""R436b: measure the contrast of the mouth, the nose and the brows against the skin, on ACTUALLY RENDERED pixels (resvg, the renderer the engine uses). Local only, USD 0.

The measure is done at the size the head really has on screen: `head_px` is the height of the head drawing (84 units; the engine draws 1 unit as `head_px / 84` pixels). Real sizes at v3 sketchboard layouts
with 1 to 3 characters: about 60 to 80 px in 9:16 and 16:9 (1080p); 120 px for a single presenter large; 400 px is a close-up.

  python presenter_face_contrast_r436b.py [FOLDER_OF_CHARACTER_FOLDERS]      prints a table (default: the committed assets)

CIELAB distance is CIE76 (the distance the other presenter contrast tests use); luminance contrast is the WCAG ratio (L1 + 0.05) / (L2 + 0.05) of the relative luminances.
"""
import io
import json
import os
import re
import sys
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, HERE)

HEAD_U = 84.0
ASSETS = os.path.join(HERE, "..", "lambdas", "engine", "assets", "vector_characters")
SIZES = (60, 120, 400)
MOUTHS = ("closed", "half", "wide")

# the nose box and the brow box in head units (the head canvas is 88 x 84; the centre line is x 44). The nose box stops above the moustache of the bearded character (it starts at y 63.5) and under the glasses.
NOSE_BOX = (36.0, 55.5, 52.0, 63.0)
BROW_BOX = (22.0, 33.0, 66.0, 41.5)


def hex_rgb(h: str) -> Tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def lab(rgb: Any) -> np.ndarray:
    """sRGB (0..255, any leading shape, last axis 3) to CIELAB (D65)."""
    c = np.asarray(rgb, float) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = (c @ m.T) / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def rel_lum(rgb: Any) -> np.ndarray:
    c = np.asarray(rgb, float) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return c @ np.array([0.2126, 0.7152, 0.0722])


def delta_e(a: Any, b: Any) -> np.ndarray:
    return np.linalg.norm(lab(a) - lab(b), axis=-1)


def wcag(a: Any, b: Any) -> np.ndarray:
    la, lb = rel_lum(a), rel_lum(b)
    hi, lo = np.maximum(la, lb), np.minimum(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def raster(path: str, scale: float) -> np.ndarray:
    """RGBA array of an SVG piece drawn at `scale` pixels per unit (the piece's own width and height attributes are 10 px per unit)."""
    import resvg_py

    text = open(path, encoding="utf-8").read()
    w, h = (float(v) for v in re.search(r'width="([\d.]+)" height="([\d.]+)"', text).groups())
    pw, ph = max(1, round(w / 10.0 * scale)), max(1, round(h / 10.0 * scale))
    png = resvg_py.svg_to_bytes(svg_path=path, width=pw, height=ph)
    im = Image.open(io.BytesIO(bytes(png))).convert("RGBA")
    return np.array(im if im.size == (pw, ph) else im.resize((pw, ph), Image.BILINEAR))


def over(rgba: np.ndarray, bg: Tuple[int, int, int]) -> np.ndarray:
    a = rgba[..., 3:4].astype(float) / 255.0
    return rgba[..., :3].astype(float) * a + np.array(bg, float) * (1 - a)


def kth_largest(values: np.ndarray, k: int) -> float:
    v = np.sort(values.ravel())[::-1]
    return float(v[min(k, len(v)) - 1]) if len(v) else 0.0


def _k(width_px: float, frac: float = 0.35, floor: int = 4) -> int:
    return max(floor, int(round(frac * width_px)))


def mouth_metrics(folder: str, kind: str, skin: str, head_px: float) -> Dict[str, float]:
    """The mouth sprite alone, composited on the flat skin colour at `head_px`. `feature`: the strongest contrast reached by at least a third of a mouth width of pixels over the whole mouth;
    `lip`: the same on the OUTER ring of the mouth (the lips: pixels within ~1 unit of the silhouette), which is what outlines the mouth against the skin (the teeth and the dark inside do not count)."""
    u = head_px / HEAD_U
    rgba = raster(os.path.join(folder, f"mouth_{kind}.svg"), u)
    sk = hex_rgb(skin)
    comp = over(rgba, sk)
    sil = rgba[..., 3] >= 128
    width = float(np.ptp(np.where(sil.any(axis=0))[0]) + 1) if sil.any() else 1.0
    k = _k(width)
    de, ra = delta_e(comp, np.array(sk, float)), wcag(comp, np.array(sk, float))
    ring_w = max(1, int(round(1.0 * u)))
    inner = np.array(Image.fromarray((sil * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(2 * ring_w + 1))) >= 128
    ring = sil & ~inner
    return {"feature_de": kth_largest(de[sil], k), "feature_ratio": kth_largest(ra[sil], k), "lip_de": kth_largest(de[ring], k), "lip_ratio": kth_largest(ra[ring], k),
            "lip_median_de": float(np.median(de[ring])) if ring.any() else 0.0, "width_px": width, "k": k}


def lip_pixels(folder: str, kind: str, skin: str, lip: str, head_px: float, tol: float = 8.0) -> Dict[str, float]:
    """R436c: how many rendered pixels of the mouth sprite are the lip colour (within `tol` delta E of `lip` once composited on the skin), and the delta E and WCAG ratio of the lip colour against the skin.
    The lips of a contrast face carry a darker rim, so the outer ring is the rim; this counts the lip FILL itself."""
    u = head_px / HEAD_U
    rgba = raster(os.path.join(folder, f"mouth_{kind}.svg"), u)
    comp = over(rgba, hex_rgb(skin))
    near = delta_e(comp, np.array(hex_rgb(lip), float)) < tol
    sk, lp = np.array(hex_rgb(skin), float), np.array(hex_rgb(lip), float)
    return {"px": int(near.sum()), "de": float(delta_e(lp, sk)), "ratio": float(wcag(lp, sk))}


def head_pixels(folder: str, skin: str, head_px: float) -> Tuple[np.ndarray, float]:
    u = head_px / HEAD_U
    return over(raster(os.path.join(folder, "head.svg"), u), hex_rgb(skin)), u


def _box(img: np.ndarray, u: float, box: Tuple[float, float, float, float]) -> np.ndarray:
    x0, y0, x1, y1 = box
    return img[int(round(y0 * u)):int(round(y1 * u)), int(round(x0 * u)):int(round(x1 * u))]


def nose_metrics(folder: str, skin: str, head_px: float) -> Dict[str, float]:
    """The nose area of the head drawing: `dark` is the strongest darker-than-skin contrast and `light` the strongest lighter-than-skin contrast reached by at least a third of a nose width of pixels."""
    img, u = head_pixels(folder, skin, head_px)
    px = _box(img, u, NOSE_BOX).reshape(-1, 3)
    sk = np.array(hex_rgb(skin), float)
    de = delta_e(px, sk)
    darker = lab(px)[:, 0] < float(lab(sk)[0])
    k = _k((NOSE_BOX[2] - NOSE_BOX[0]) * u * 0.7)
    return {"dark_de": kth_largest(de[darker], k), "light_de": kth_largest(de[~darker], k), "k": k}


def brow_metrics(folder: str, skin: str, head_px: float) -> Dict[str, float]:
    img, u = head_pixels(folder, skin, head_px)
    px = _box(img, u, BROW_BOX).reshape(-1, 3)
    sk = np.array(hex_rgb(skin), float)
    k = _k((BROW_BOX[2] - BROW_BOX[0]) * u * 0.5)
    return {"de": kth_largest(delta_e(px, sk), k), "k": k}


def table(root: str = ASSETS, sizes: Tuple[int, ...] = SIZES) -> Dict[str, Any]:
    from common import presenter_humans as PH

    out: Dict[str, Any] = {}
    for cid in PH.IDS:
        folder, skin = os.path.join(root, cid), PH.HUMANS[cid]["recipe"]["skin"]
        for s in sizes:
            row = {f"mouth_{m}": mouth_metrics(folder, m, skin, s) for m in MOUTHS}
            row["nose"], row["brow"] = nose_metrics(folder, skin, s), brow_metrics(folder, skin, s)
            out[f"{cid}@{s}"] = row
    return out


def main(argv) -> int:
    root = argv[0] if argv else ASSETS
    t = table(root)
    print(f"{'who@head px':14} " + " ".join(f"{m[:5]:>5}.de {m[:5]:>5}.rt lip.de lip.rt" for m in MOUTHS) + "   nose.dark nose.light  brow")
    for key, row in t.items():
        cells = []
        for m in MOUTHS:
            r = row[f"mouth_{m}"]
            cells.append(f"{r['feature_de']:8.1f} {r['feature_ratio']:8.2f} {r['lip_de']:6.1f} {r['lip_ratio']:6.2f}")
        print(f"{key:14} " + " ".join(cells) + f"   {row['nose']['dark_de']:8.1f} {row['nose']['light_de']:9.1f} {row['brow']['de']:6.1f}")
    if "--json" in argv:
        print(json.dumps(t))
    return 0


if __name__ == "__main__":
    sys.exit(main([a for a in sys.argv[1:]]))
