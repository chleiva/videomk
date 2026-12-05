"""The watermark, drawn on every output frame after everything else (docs/WATERMARK.md).

It is part of the render, never an overlay the app adds, so it cannot be dropped by a client. The artwork is rasterised for the real output size (a 1024 px tall source that is only
ever scaled DOWN: the largest mark at 4K is about 150 px), tinted white with a soft shadow so it reads on any footage, and placed by engine/watermark_spec.py.
A custom logo is the person's own PNG, stored privately and copied into the video's own folder when the video starts (`spec['asset']`); an unreadable one draws nothing.
"""
import hashlib
import logging
import os
from functools import lru_cache
from typing import Any, Callable, Dict, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import watermark_spec as ws
from .frame import Frame

log = logging.getLogger(__name__)
ASSETS = os.path.join(os.path.dirname(__file__), "assets", "watermark")
SHADOW_ALPHA = 0.62        # of the mark's own alpha
SHADOW_BLUR = 0.10         # blur radius as a share of the mark height
SHADOW_DROP = 0.035        # downward offset as a share of the mark height
INK = (17, 20, 43)         # the brand ink (#11142b): the mark on a light picture (a white mark would vanish there; docs/brand/README.md: never light-on-light)
LIGHT_FROM, LIGHT_TO = 0.55, 0.66   # mean brightness (0..1) under the mark where it starts and finishes turning from white to ink: a smooth blend, so nothing flips between frames


def _fit(img: Image.Image, w: int, h: int) -> Image.Image:
    """Scale RGBA to (w, h) with premultiplied alpha (no dark fringes at the edges); halves first so a big source stays crisp."""
    img = img.convert("RGBa")
    while img.width >= w * 2 and img.height >= h * 2:
        img = img.resize((max(w, img.width // 2), max(h, img.height // 2)), Image.LANCZOS)
    return img.resize((w, h), Image.LANCZOS).convert("RGBA")


@lru_cache(maxsize=8)
def _source(kind: str) -> Image.Image:
    return Image.open(os.path.join(ASSETS, f"{kind}.png")).convert("RGBA")


# R556: 'Made with' over the lockup's word. Geometry of assets/watermark/lockup.png (4369 x 1024): the word spans columns 1388..4368 and rows 394..931 (capitals 537 px tall), the stars end at column 1120,
# so the free band above the word (rows 0..394) holds a line without changing the lockup's box: every placement, pin and zone stays exactly as it was.
_WORD_RIGHT, _WORD_TOP, _WORD_CAP = 4368, 394, 537
MADE_WITH_SHARE = 0.55      # size of the small line against the word's capitals
MADE_WITH_GAP = 72          # source px between the small line's baseline (bottom) and the word's top
MADE_WITH_ALPHA = 232       # of 255: the line is a little lighter than the word (the lockup's own opacity applies on top)
FONTS = os.path.join(os.path.dirname(__file__), "assets", "fonts")


def _line_font(text: str, size: int) -> ImageFont.FreeTypeFont:
    """Inter Regular for Latin; the bundled Noto Sans KR / JP Regular for Hangul / kana and ideographs (the brand word stays Latin)."""
    name = "Inter-Regular.ttf"
    for ch in text:
        o = ord(ch)
        if 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F:
            name = "NotoSansKR-Regular.ttf"
            break
        if 0x3040 <= o <= 0x30FF or 0x4E00 <= o <= 0x9FFF:
            name = "NotoSansJP-Regular.ttf"
            break
    return ImageFont.truetype(os.path.join(FONTS, name), size)


@lru_cache(maxsize=16)
def _lockup_with_line(text: str) -> Image.Image:
    """The lockup artwork with `text` (small, right-aligned with the word, over it) drawn in white. The text's tallest glyph is MADE_WITH_SHARE of the word's capitals (CJK: a little less, its
    glyphs are square), its bottom sits MADE_WITH_GAP over the word; it is never taller than the free band."""
    src = _source("lockup").copy()
    cjk = _line_font(text, 100).path.find("Inter") < 0
    target = MADE_WITH_SHARE * _WORD_CAP * (1.0 if cjk else 1.04)   # 1.04: Inter's 'd' and 'h' rise a little over the capital height
    size = 100
    for _ in range(3):   # the glyph box scales with the font size: two refinements are plenty
        f = _line_font(text, size)
        b = f.getbbox(text)
        size = max(8, int(round(size * target / max(1, b[3] - b[1]))))
    f = _line_font(text, size)
    b = f.getbbox(text)
    top_free = 10
    h = b[3] - b[1]
    if h > _WORD_TOP - MADE_WITH_GAP - top_free:   # a very tall script: shrink to the band
        f = _line_font(text, max(8, int(size * (_WORD_TOP - MADE_WITH_GAP - top_free) / h)))
        b = f.getbbox(text)
    layer = Image.new("RGBA", src.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x = _WORD_RIGHT - (b[2] - b[0]) - b[0]
    y = (_WORD_TOP - MADE_WITH_GAP) - b[3]
    d.text((x, y), text, font=f, fill=(255, 255, 255, MADE_WITH_ALPHA))
    src.alpha_composite(layer)
    return src


def _tint(mark: Image.Image, rgb: Tuple[int, int, int]) -> Image.Image:
    out = Image.new("RGBA", mark.size, rgb + (0,))
    out.putalpha(mark.getchannel("A"))
    return out


def _with_shadow(mark: Image.Image, shadow_rgb: Tuple[int, int, int] = (0, 0, 0)) -> Tuple[Image.Image, int]:
    """(RGBA layer, pad): the mark over its own soft shadow (a glow on the ink version), padded so the blur is not cut."""
    h = mark.height
    blur = max(1.0, SHADOW_BLUR * h)
    drop = SHADOW_DROP * h
    pad = int(blur * 3 + drop) + 2
    canvas = Image.new("RGBA", (mark.width + 2 * pad, mark.height + 2 * pad), (0, 0, 0, 0))
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow.paste(Image.new("RGBA", mark.size, shadow_rgb + (255,)), (pad, pad + int(round(drop))), mark.getchannel("A"))
    a = shadow.getchannel("A").filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * SHADOW_ALPHA))
    shadow.putalpha(a)
    canvas.alpha_composite(shadow)
    canvas.alpha_composite(mark, (pad, pad))
    return canvas, pad


def _scaled_alpha(layer: Image.Image, k: float) -> Image.Image:
    if k >= 0.999:
        return layer
    out = layer.copy()
    out.putalpha(layer.getchannel("A").point(lambda v: int(v * k)))
    return out


class Watermark:
    """The artwork of one watermark at one output size: `layer` (white + shadow, or the logo), `layer_ink` (ink + glow; None for a custom logo), `pos` (where the layers' top-left goes, output px)
    and `rect_px` (the mark itself, output px: the area whose brightness decides white or ink)."""

    def __init__(self, spec: Dict[str, Any], frame: Frame, out_size: Tuple[int, int], captions: bool = True, loader: Optional[Callable[[str], Any]] = None):
        self.spec = spec
        self.layer: Optional[Image.Image] = None   # the artwork as supplied (white mark, or the person's logo)
        self.layer_ink: Optional[Image.Image] = None   # the videomk mark in ink, for light pictures (None for a custom logo: the person's colours stay)
        self.pos = (0, 0)
        self.rect_px = (0, 0, 0, 0)
        self.info: Dict[str, Any] = {}
        out_w, out_h = out_size
        scale = out_w / float(frame.W)   # design units -> output pixels (a draft is half size, 4K is twice)
        logo, ratio = None, None
        if spec["mode"] == "custom":
            logo = self._logo(spec, loader)
            if logo is None:
                log.warning("WATERMARK_LOGO_UNREADABLE asset=%s: no watermark drawn", spec.get("asset"))
                return
            ratio = logo.width / float(logo.height)
        lay = ws.layout(spec, frame, ratio, captions)
        x0, y0, x1, y1 = lay["rect"]
        w_px, h_px = max(2, int(round((x1 - x0) * scale))), max(2, int(round((y1 - y0) * scale)))
        key = ("custom:" + str(spec.get("hash") or spec.get("asset")) if logo is not None else spec.get("style", "mark"), w_px, h_px)
        line = spec.get("made_with") if logo is None and spec.get("style") == "lockup" else None   # R556 (knob watermark_made_with_on): 'Made with' over the word, inside the same box
        if line:
            key = key + (line,)
        base = _fit(logo, w_px, h_px) if logo is not None else _fit(_lockup_with_line(line) if line else _source(spec.get("style", "mark")), w_px, h_px)
        layer, pad = _with_shadow(base)
        op = float(spec.get("opacity", ws.DEFAULT_OPACITY))
        self.layer = _scaled_alpha(layer, op)
        if logo is None:
            self.layer_ink = _scaled_alpha(_with_shadow(_tint(base, INK), (255, 255, 255))[0], op)
        self.pos = (int(round(x0 * scale)) - pad, int(round(y0 * scale)) - pad)
        self.rect_px = (int(round(x0 * scale)), int(round(y0 * scale)), int(round(x0 * scale)) + w_px, int(round(y0 * scale)) + h_px)
        self.info = dict(lay, key=key)

    @staticmethod
    def _logo(spec: Dict[str, Any], loader: Optional[Callable[[str], Any]]) -> Optional[Image.Image]:
        if not loader or not isinstance(spec.get("asset"), str):
            return None
        try:
            img = loader(spec["asset"])
            return img.convert("RGBA") if img is not None and img.width > 0 and img.height > 0 else None
        except Exception:   # noqa: BLE001 - a bad logo must never fail the render
            return None

    @staticmethod
    def light(mean: float) -> float:
        """How light a picture of mean brightness `mean` (0..1) under the mark is, as a smooth 0..1 weight (a smoothstep between LIGHT_FROM and LIGHT_TO): 0 = white mark, 1 = ink mark."""
        u = max(0.0, min(1.0, (mean - LIGHT_FROM) / (LIGHT_TO - LIGHT_FROM)))
        return u * u * (3 - 2 * u)


def build(raw: Any, frame: Frame, out_size: Tuple[int, int], captions: bool = True, loader: Optional[Callable[[str], Any]] = None) -> Optional[Watermark]:
    """The Watermark for a timeline's `watermark` entry, or None (no entry, mode none, or nothing to draw)."""
    spec = ws.parse(raw, strict=False)
    if not spec or spec["mode"] == "none":
        return None
    wm = Watermark(spec, frame, out_size, captions, loader)
    return wm if wm.layer is not None else None


def logo_hash(png_bytes: bytes) -> str:
    return hashlib.sha256(png_bytes).hexdigest()[:16]
