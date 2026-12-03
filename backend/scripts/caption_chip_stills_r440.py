"""R440 (D12): before and after stills of the karaoke caption chip over invented pictures (a pale globe map, snow, a busy photograph, a dark photograph). No model, no network, USD 0.

Run: python backend/scripts/caption_chip_stills_r440.py [out.png]   (from the repository root, the repo's venv). Writes one sheet: for every picture a "before" row (the theme's own chip and colours) and an "after" row
(`draw_captions(..., contrast=True)`), the three word states visible in each (spoken, being spoken, still to come), and prints the measured contrast of every state against the brightest pixel under the chip.
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from engine import text_contrast as tcn  # noqa: E402
from engine.canvas import Canvas  # noqa: E402
from engine.frame import DEFAULT_FRAME  # noqa: E402
from engine.scenes.captions import draw_captions  # noqa: E402
from engine.theme import THEMES  # noqa: E402

W, H = 1920, 1080
WORDS = [("Austronesian,", 0.0, 0.5), ("Arab,", 0.5, 0.9), ("Persian", 0.9, 1.3), ("and", 1.3, 1.5), ("Tamil", 1.5, 1.9), ("sailors", 1.9, 2.4), ("linked", 2.4, 2.8), ("Asia", 2.8, 3.2), ("to", 3.2, 3.4), ("Europe", 3.4, 4.0)]
LT = 1.7   # Persian... spoken; "Tamil" being spoken; the rest still to come


def picture(kind: str, w: int = W, h: int = H) -> Image.Image:
    """Invented pictures, deterministic."""
    rng = np.random.RandomState(7)
    if kind == "map":   # a pale globe on a pale blue sea, thin coast lines
        im = Image.new("RGB", (w, h), (228, 236, 252))
        d = ImageDraw.Draw(im)
        d.ellipse([w * 0.18, -h * 0.1, w * 0.82, h * 1.25], fill=(246, 247, 250), outline=(205, 214, 235), width=3)
        for i in range(40):
            x, y = rng.randint(w * 0.2, w * 0.8), rng.randint(0, h)
            d.line([x, y, x + rng.randint(-120, 120), y + rng.randint(-60, 60)], fill=(214, 220, 232), width=2)
        return im
    if kind == "snow":
        a = np.clip(238 + rng.normal(0, 5, (h, w, 3)), 0, 255).astype(np.uint8)
        return Image.fromarray(a, "RGB")
    if kind == "busy":   # a bright, busy photograph: foliage-like noise with bright highlights
        a = rng.randint(40, 255, (h // 8, w // 8, 3)).astype(np.uint8)
        return Image.fromarray(a, "RGB").resize((w, h), Image.NEAREST)
    return Image.fromarray(np.clip(25 + rng.normal(0, 6, (h, w, 3)), 0, 255).astype(np.uint8), "RGB")   # dark


def render(kind: str, theme: str, contrast: bool) -> Image.Image:
    cv = Canvas(W, H, ss=1)
    cv.im.paste(picture(kind))
    draw_captions(cv, THEMES[theme], WORDS, LT, DEFAULT_FRAME, 0.0, contrast=contrast)
    return cv.to_rgb()


def measured(kind: str, theme: str, contrast: bool) -> dict:
    """The contrast of each word state against the brightest 1 percent of the pixels that were under the chip, and the chip's opacity (read back from a padding pixel)."""
    th = THEMES[theme]
    base = picture(kind)
    img = render(kind, theme, contrast)
    cap = DEFAULT_FRAME.caption
    y = int(cap["bottom"] - 8)
    x = int((cap["x0"] + cap["x1"]) / 2)
    under = np.asarray(base.crop((x - 600, y - 90, x + 600, y)), dtype=np.float32).reshape(-1, 3)
    lum = np.array([tcn.lum_rgb(p) for p in under[::37]])
    worst = under[::37][int(np.argsort(lum)[int(len(lum) * 0.99)])]
    px = np.asarray(img.crop((x - 4, y - 4, x + 4, y))).reshape(-1, 3).mean(axis=0)   # a padding pixel of the chip (no glyph there)
    a = float(np.clip(np.mean((worst - px) / np.maximum(worst - np.array(th.caption_bg[:3], dtype=np.float32), 1.0)), 0.0, 1.0))
    plan = tcn.chip_plan_for(base, (x - 600, y - 90, x + 600, y), 1.0, th.caption_bg, th.caption_text, th.accent2) if contrast else None
    a_used = plan.chip_a if plan else th.caption_bg[3] / 255.0
    bg = tcn._mix(worst, th.caption_bg, a_used)
    cur = plan.current if plan else th.accent2
    up = plan.up_alpha if plan else 0.5
    s, c, u = tcn.chip_states(bg, th.caption_text, cur, up)
    return {"chip_alpha": round(a_used, 3), "spoken": round(s, 1), "current": round(c, 1), "upcoming": round(u, 1), "padding_px": tuple(int(v) for v in px), "alpha_read_back": round(a, 2)}


def main(out: str = "caption_chip_r440.png") -> None:
    kinds, theme = ("map", "snow", "busy", "dark"), "paper"
    sheet = Image.new("RGB", (len(kinds) * 480, 2 * 135 + 20), (20, 20, 20))
    for i, k in enumerate(kinds):
        for j, c in enumerate((False, True)):
            tile = render(k, theme, c).crop((260, 840, 1660, 1010)).resize((480, 135), Image.LANCZOS)
            sheet.paste(tile, (i * 480, j * 145))
            print(k, "after " if c else "before", measured(k, theme, c))
    sheet.save(out)
    print("wrote", out)


if __name__ == "__main__":
    main(*sys.argv[1:2])
