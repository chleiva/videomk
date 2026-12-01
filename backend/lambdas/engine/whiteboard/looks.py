"""R325/R331: the LOOKS of the sketchboard: `paper` (today's studio paper, untouched), `night` (dark slate) and `neon` (a black lightboard with glowing strokes).

A look is data plus two small passes, nothing else: the board's sheet colour, how each ink of the plan is shown on it, how a pastel fill is shown (neon: not at all, drawings are
outlines), and for neon a cheap bloom on the finished frame. Layout, timing, pen path and drawing library are the same in every look, and `paper` returns the exact objects the engine
used before (the same colours, no pass), so a video that never names a look is byte-identical to before.

Neon is made for ONE scene with the person's own video: the sheet is pure black (0, 0, 0), no mottling, so a cut-out person (an RGBA panel, R344) can sit on the same black.
Colours: bright cyan, magenta, yellow and green on black, every one at least NEON_MIN_CONTRAST (7:1, WCAG) against the sheet (a test pins it). Nothing blinks: the glow is static
around what is drawn, the pen tip is a steady dot, so no flash can happen (a test counts them).
"""
import hashlib
from typing import Any, Dict, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import board as bd

RGB = Tuple[int, int, int]
LOOK_NAMES = ("paper", "night", "neon")
DEFAULT = "paper"
NEON_MIN_CONTRAST = 7.0
NIGHT_MIN_CONTRAST = 4.5

NEON_PAPER: RGB = (0, 0, 0)
NIGHT_PAPER: RGB = (22, 27, 37)
NEON_COLOURS: Dict[str, RGB] = {"cyan": (0, 238, 255), "magenta": (255, 72, 222), "yellow": (255, 236, 64), "green": (70, 255, 90)}
NEON_CYCLE = ("cyan", "magenta", "yellow", "green")           # drawings take these in turn, board by board: colour variety without a model
# the plan's inks, as they are shown on each look (paper: the plan's own colours, from spec.INKS)
NEON_INKS: Dict[str, RGB] = {"black": (236, 248, 255), "blue": NEON_COLOURS["cyan"], "red": NEON_COLOURS["magenta"], "orange": (255, 176, 40), "green": NEON_COLOURS["green"],
                             "purple": (186, 128, 255), "grey": (150, 172, 190), "yellow": NEON_COLOURS["yellow"]}
NIGHT_INKS: Dict[str, RGB] = {"black": (236, 240, 246), "blue": (112, 176, 255), "red": (255, 126, 104), "orange": (255, 186, 82), "green": (116, 218, 144), "purple": (192, 156, 255),
                              "grey": (150, 160, 176), "yellow": (255, 226, 110)}

LOOKS: Dict[str, Dict[str, Any]] = {
    "paper": {"paper": bd.PAPER, "inks": None, "fills": True, "fill_k": 1.0, "glow": None, "tip": "marker"},
    "night": {"paper": NIGHT_PAPER, "inks": NIGHT_INKS, "fills": True, "fill_k": 0.8, "glow": None, "tip": "marker"},
    # glow: (radius of the tight halo, radius of the wide halo) as shares of the frame's shorter side, and the strength of each
    "neon": {"paper": NEON_PAPER, "inks": NEON_INKS, "fills": False, "fill_k": 0.0, "glow": (0.0042, 0.0165, 0.55, 0.40), "tip": "dot"},
}


def clean(v: Any) -> str:
    s = v.strip().lower() if isinstance(v, str) else ""
    return s if s in LOOK_NAMES else DEFAULT


def paper_of(look: Any) -> RGB:
    return LOOKS[clean(look)]["paper"]


def ink_of(look: Any, name: str, paper_inks: Dict[str, RGB]) -> RGB:
    """The colour of the plan's ink `name` (black, blue, red ...) on this look."""
    table = LOOKS[clean(look)]["inks"]
    return (table or paper_inks).get(name) or (table or paper_inks)["black"]


def neon_for(key: Any, n: int = 0) -> RGB:
    """A neon colour for the `n`-th drawing of a board (round robin, so neighbours differ), the first one offset by the board's key so two boards do not both start on cyan."""
    off = int(hashlib.sha1(str(key).encode()).hexdigest()[:4], 16) % len(NEON_CYCLE)
    return NEON_COLOURS[NEON_CYCLE[(off + n) % len(NEON_CYCLE)]]


def fill_for(look: Any, col: RGB) -> Optional[RGB]:
    """A pastel fill on this look: None = no fill (neon draws outlines only), else the colour dimmed to sit under light ink."""
    lk = LOOKS[clean(look)]
    if not lk["fills"]:
        return None
    k = lk["fill_k"]
    return col if k >= 1.0 else tuple(int(v * k) for v in col)


def contrast(a: RGB, b: RGB) -> float:
    """WCAG contrast ratio of two sRGB colours (1..21)."""
    def lin(c: float) -> float:
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    la, lb = (0.2126 * lin(x[0]) + 0.7152 * lin(x[1]) + 0.0722 * lin(x[2]) for x in (a, b))
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


# ------------------------------------------------------------------------------------------------ the bloom
def glow(im: Image.Image, look: Any = "neon") -> Image.Image:
    """The neon bloom: a tight and a wide halo of what is bright, added back on the frame (a pure function of the frame). Made at a quarter of the size, so it costs a few ms a 1080p frame.
    Any look without a glow returns the frame itself."""
    g = LOOKS[clean(look)]["glow"]
    if not g:
        return im
    w, h = im.size
    m = float(min(w, h))
    q = 4 if m >= 700 else 2
    small = im.resize((max(1, w // q), max(1, h // q)), Image.BOX)
    r1, r2, k1, k2 = g
    h1 = small.filter(ImageFilter.GaussianBlur(max(0.6, r1 * m / q)))
    h2 = small.filter(ImageFilter.GaussianBlur(max(1.2, r2 * m / q)))
    halo = ImageChops.add(h1.point(lambda v: int(v * k1)), h2.point(lambda v: int(v * k2)))
    return ImageChops.add(im, halo.resize((w, h), Image.BILINEAR))


def tip_dot(im: Image.Image, xy: Tuple[float, float], colour: RGB, alpha: float, k: float) -> None:
    """The neon pen: a steady bright dot with a halo where the line is being drawn (not a drawing of a marker: on black that would be a dark object)."""
    r = max(2.0, 7.0 * k)
    pad = int(r * 5)
    x, y = int(round(xy[0])), int(round(xy[1]))
    box = (x - pad, y - pad, x + pad + 1, y + pad + 1)
    s = Image.new("RGB", (2 * pad + 1, 2 * pad + 1), (0, 0, 0))
    d = ImageDraw.Draw(s)
    d.ellipse([pad - r * 1.6, pad - r * 1.6, pad + r * 1.6, pad + r * 1.6], fill=tuple(int(c * 0.9) for c in colour))
    s = s.filter(ImageFilter.GaussianBlur(r * 1.2))
    d = ImageDraw.Draw(s)
    d.ellipse([pad - r * 0.8, pad - r * 0.8, pad + r * 0.8, pad + r * 0.8], fill=(255, 255, 255))
    s = s.point(lambda v: int(v * max(0.0, min(1.0, alpha))))
    x0, y0 = max(0, box[0]), max(0, box[1])
    x1, y1 = min(im.width, box[2]), min(im.height, box[3])
    if x1 <= x0 or y1 <= y0:
        return
    part = s.crop((x0 - box[0], y0 - box[1], x1 - box[0], y1 - box[1]))
    im.paste(ImageChops.add(im.crop((x0, y0, x1, y1)), part), (x0, y0))

