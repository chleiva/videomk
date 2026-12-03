"""R432: INVENTED worst-case pictures for the text-over-picture contrast tests, the audit and the review stills (never a person's media, never the owner's screenshot).

`BACKGROUNDS` maps a name to `make(w, h) -> Image` (deterministic: fixed seeds, no clock):
  white      pure white (the worst case of every light-ink rule)
  drawing    a light blue-grey technical sheet with white-filled black-outlined rockets, thin black lines, dashed circles and small black labels (a stand-in for the NASA Saturn V drawing)
  snow       a near-white snow scene: soft blue shadows and fine noise
  busy       high-frequency multicolour texture (foliage, crowds): every pixel differs from its neighbours
  grey       flat mid-grey (128)
  dark       a dark photograph-like gradient with a few blobs
"""
import os
from typing import Callable, Dict

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lambdas", "engine", "assets", "fonts", "Inter-Bold.ttf")


def white(w: int, h: int) -> Image.Image:
    return Image.new("RGB", (w, h), (255, 255, 255))


def grey(w: int, h: int) -> Image.Image:
    return Image.new("RGB", (w, h), (128, 128, 128))


def drawing(w: int, h: int) -> Image.Image:
    """Light blue-grey sheet (176, 184, 220) with six white rockets (outlined, ringed, labelled), a thin grid and a white stripe, like a scanned technical drawing."""
    im = Image.new("RGB", (w, h), (176, 184, 220))
    d = ImageDraw.Draw(im)
    s = h / 1080.0
    font = ImageFont.truetype(FONT, max(9, int(17 * s)))
    for gx in range(0, w, max(24, int(120 * s))):
        d.line([(gx, 0), (gx, h)], fill=(120, 128, 170), width=max(1, int(1 * s)))
    for gy in range(0, h, max(24, int(120 * s))):
        d.line([(0, gy), (w, gy)], fill=(120, 128, 170), width=max(1, int(1 * s)))
    n = 6 if w >= h else 4
    for i in range(n):
        cx = (i + 0.5) * w / n
        bw = w / n * 0.16
        top, bot = h * 0.04, h * 0.98
        d.rectangle([cx - bw / 2, top + h * 0.12, cx + bw / 2, bot], fill=(250, 250, 252), outline=(0, 0, 0), width=max(1, int(2 * s)))
        d.polygon([(cx - bw / 2, top + h * 0.12), (cx + bw / 2, top + h * 0.12), (cx + bw * 0.12, top), (cx - bw * 0.12, top)], fill=(250, 250, 252), outline=(0, 0, 0))
        for k in range(1, 9):
            y = top + h * 0.12 + k * (bot - top - h * 0.12) / 9
            d.line([(cx - bw / 2, y), (cx + bw / 2, y)], fill=(0, 0, 0), width=max(1, int(1.5 * s)))
            d.ellipse([cx - bw * 0.3, y - bw * 0.3, cx + bw * 0.3, y + bw * 0.3], outline=(0, 0, 0), width=max(1, int(1 * s)))
            d.text((cx + bw * 0.75, y + 4 * s), f"S-IC-{chr(65 + (i * 3 + k) % 26)}", fill=(0, 0, 0), font=font)
    d.rectangle([w * 0.9, 0, w * 0.9 + max(4, 12 * s), h], fill=(255, 255, 255))
    return im


def snow(w: int, h: int) -> Image.Image:
    rng = np.random.default_rng(11)
    yy = np.linspace(0, 1, h)[:, None]
    xx = np.linspace(0, 1, w)[None, :]
    base = 246 - 22 * np.clip(np.sin(xx * 5.0) * 0.5 + 0.5, 0, 1) * (0.4 + yy)
    arr = np.stack([base - 6, base - 2, base + 6], axis=-1) + rng.normal(0, 2.0, (h, w, 3))
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def busy(w: int, h: int) -> Image.Image:
    rng = np.random.default_rng(7)
    small = rng.integers(20, 255, (max(8, h // 6), max(8, w // 6), 3), dtype=np.uint8)
    im = Image.fromarray(small, "RGB").resize((w, h), Image.NEAREST)
    noise = rng.normal(0, 28, (h, w, 3))
    arr = np.clip(np.asarray(im, np.float32) + noise, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def dark(w: int, h: int) -> Image.Image:
    rng = np.random.default_rng(3)
    yy = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array([42, 52, 70]) * (1 - yy) + np.array([14, 18, 26]) * yy) * np.ones((1, w, 1))
    im = Image.fromarray(arr.astype(np.uint8), "RGB")
    d = ImageDraw.Draw(im)
    for _ in range(10):
        x, y, r = int(rng.integers(0, w)), int(rng.integers(0, h)), int(rng.integers(40, 160))
        d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(v) for v in rng.integers(20, 90, 3)))
    return im.filter(ImageFilter.GaussianBlur(3))


BACKGROUNDS: Dict[str, Callable[[int, int], Image.Image]] = {"white": white, "drawing": drawing, "snow": snow, "busy": busy, "grey": grey, "dark": dark}
SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}


def picture(name: str, aspect: str = "16:9") -> Image.Image:
    return BACKGROUNDS[name](*SIZES[aspect])
