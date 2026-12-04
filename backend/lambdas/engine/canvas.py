"""A small 2D canvas on Pillow with 2x supersampling (anti-aliased shapes), logical 1920x1080 coords.

Pillow's ImageDraw has no anti-aliasing, so everything is drawn at `ss`x and box-reduced at the end.
Heavy things (gradients, blurred shadows) are cached sprites, never recomputed per frame.
"""
import math
import os
from functools import lru_cache
from typing import List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import script_text
from .theme import Theme

FONT_DIR = os.path.join(os.path.dirname(__file__), "assets", "fonts")
_WEIGHTS = {"regular": "Inter-Regular.ttf", "semibold": "Inter-SemiBold.ttf", "bold": "Inter-Bold.ttf"}

Color = Tuple[int, ...]


_BOLD_FACE = None   # brand kit (docs/BRAND_KIT.md): the file that draws the BOLD weight of the render in progress; None = Inter, as always


def set_bold_face(path) -> bool:
    """The face of the bold weight for the render that starts now (engine/brand.py sets it from the timeline's brand, every Renderer sets or clears it). Returns whether it changed."""
    global _BOLD_FACE
    path = path or None
    if path == _BOLD_FACE:
        return False
    _BOLD_FACE = path
    return True


@lru_cache(maxsize=96)
def _load_face(path: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px)


# Korean and Japanese videos (knob `narration_cjk_on`, docs/LANGUAGES.md): Inter has no Hangul, kana or kanji. A video in one of these languages is drawn ENTIRELY in the Noto Sans face
# of its language (one face per video: the Noto faces carry Latin, digits and punctuation too), set per render from the timeline's language like the brand's bold face. OFL 1.1,
# static instances of the variable fonts, subset (Korean: every Hangul syllable; Japanese: kana and the 6,355 kanji of JIS X 0208): engine/assets/fonts/NotoSans{KR,JP}-*.ttf.
CJK_WEIGHTS = {"ko": {"regular": "NotoSansKR-Regular.ttf", "semibold": "NotoSansKR-SemiBold.ttf", "bold": "NotoSansKR-Bold.ttf"},
               "ja": {"regular": "NotoSansJP-Regular.ttf", "semibold": "NotoSansJP-SemiBold.ttf", "bold": "NotoSansJP-Bold.ttf"}}
_SCRIPT: "str | None" = None   # "ko" / "ja" while a video in that language renders; None = Inter, as always


def script_language(language) -> "str | None":
    """'ko' / 'ja' for a video language that needs a CJK face, else None (every other language keeps Inter)."""
    code = str(language or "").strip().lower()[:2]
    return code if code in CJK_WEIGHTS else None


def set_script_face(language) -> bool:
    """The face of the render that starts now: the Noto face of a Korean or Japanese video, Inter for everything else. Returns whether it changed (the caller then empties the
    engine's sprite caches). A warm function never keeps the last video's face: every Renderer sets it."""
    global _SCRIPT
    new = script_language(language)
    if new == _SCRIPT:
        return False
    _SCRIPT = new
    return True


def script_face_path(weight: str = "regular", language=None) -> "str | None":
    lang = script_language(language) if language is not None else _SCRIPT
    if not lang:
        return None
    table = CJK_WEIGHTS[lang]
    return os.path.join(FONT_DIR, table.get(weight, table["regular"]))


def load_font(weight: str, px: int) -> ImageFont.FreeTypeFont:
    if weight == "bold" and _BOLD_FACE:
        return _load_face(_BOLD_FACE, px)
    if _SCRIPT:
        return _load_face(script_face_path(weight), px)
    return _load_face(os.path.join(FONT_DIR, _WEIGHTS.get(weight, _WEIGHTS["regular"])), px)


def with_alpha(c: Color, a: float) -> Tuple[int, int, int, int]:
    base = c[3] / 255.0 if len(c) == 4 else 1.0
    return (int(c[0]), int(c[1]), int(c[2]), int(max(0.0, min(1.0, a * base)) * 255))


@lru_cache(maxsize=8)
def _gradient(w: int, h: int, top: Color, bottom: Color) -> Image.Image:
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    arr = np.array(top, np.float32) * (1 - t) + np.array(bottom, np.float32) * t
    arr = np.broadcast_to(arr, (h, w, 3)).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


@lru_cache(maxsize=64)
def _shadow_sprite(w: int, h: int, r: int, blur: int, alpha: int, pad: int) -> Image.Image:
    mask = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    ImageDraw.Draw(mask).rounded_rectangle([pad, pad, pad + w - 1, pad + h - 1], r, fill=alpha)
    return mask.filter(ImageFilter.GaussianBlur(blur))


@lru_cache(maxsize=16)
def _blob_sprite(d: int, alpha: int) -> Image.Image:
    """Soft glow mask. Built at low resolution (the glow is blurry by nature) and reused."""
    mask = Image.new("L", (d, d), 0)
    ImageDraw.Draw(mask).ellipse([d * 0.2, d * 0.2, d * 0.8, d * 0.8], fill=alpha)
    return mask.filter(ImageFilter.GaussianBlur(d * 0.12))


_BG_CACHE: dict = {}
AMBIENT_DOWNSCALE = 8  # ambient layer is composed at 1/8 of the supersampled canvas, then upscaled


_LOOP_FAILED: set = set()   # loop ids whose file could not be used in this container: not tried again for every frame


def _moving_background(anim, w: int, h: int, t: float):
    """(h, w, 3) uint8 for a background spec at time t, or None when a pre-rendered loop cannot be played."""
    from . import bg_loops
    if isinstance(anim, bg_loops.LoopSpec):
        if anim.id in _LOOP_FAILED:
            return None
        try:
            return bg_loops.render(anim, w, h, t)
        except Exception as e:  # noqa: BLE001 - a missing or unreadable loop must never fail a render
            _LOOP_FAILED.add(anim.id)
            print(f"BG_LOOP_FAILED {anim.id} {type(e).__name__}: {str(e)[:200]}")
            return None
    from . import bg_animated
    return bg_animated.render(anim, w, h, t)


class Canvas:
    def __init__(self, width: int = 1920, height: int = 1080, ss: int = 2):
        self.W, self.H, self.ss = width, height, ss   # W, H: DESIGN units (see frame.py); the pixel size is W*ss x H*ss
        self.min_font = 1e9   # smallest type size drawn (design units): the framed fallback reads it to flag text that became too small
        self.im = Image.new("RGB", (width * ss, height * ss))
        self.d = ImageDraw.Draw(self.im, "RGBA")

    # ---------- output ----------
    def to_rgb(self, size=None, resample=None) -> Image.Image:
        """The finished image at design size, or at `size` (w, h) when that differs (720p: a box reduce by 3 from the 2x canvas)."""
        if size and tuple(size) != (self.W, self.H):
            tw, th = int(size[0]), int(size[1])
            if self.im.width % tw == 0 and self.im.height % th == 0 and self.im.width // tw == self.im.height // th:
                k = self.im.width // tw
                return self.im.reduce(k) if k > 1 else self.im
            return self.im.resize((tw, th), resample if resample is not None else (Image.BOX if self.ss > 1 else Image.BILINEAR))
        return self.im.reduce(self.ss) if self.ss > 1 else self.im

    # ---------- background ----------
    def background(self, theme: Theme, t: float = 0.0, ambience: bool = True, anim=None) -> None:
        import math

        full = (self.W * self.ss, self.H * self.ss)
        if anim is not None and ambience:   # a moving background, opt-in: a pre-rendered 3D loop (engine/bg_loops.py) or a procedural one (engine/bg_animated.py), made at design size and enlarged smoothly (no detail to lose)
            arr = _moving_background(anim, self.W, self.H, t)
            if arr is not None:   # None: the loop's file could not be fetched or decoded; the static glow below is drawn instead (a background never fails a render)
                img = Image.fromarray(arr, "RGB")
                if self.ss >= 4:   # 4K: half the canvas, then doubled (after the final 2x reduce this is the smooth image, like the glow below)
                    img = img.resize((full[0] // 2, full[1] // 2), Image.BILINEAR).resize(full, Image.NEAREST)
                elif img.size != full:
                    img = img.resize(full, Image.BILINEAR)
                self.im.paste(img)
                return
        if not ambience or theme.name in ('neon', 'night'):   # R366: the board's own plain sheet: no drifting glow
            self.im.paste(_gradient(full[0], full[1], theme.bg_top, theme.bg_bottom))
            return
        # The glow drifts ~1px per 0.1s: quantise time so consecutive frames reuse one composed image.
        qt = round(t * 10) / 10.0
        key = (theme.name, full, qt)
        cached = _BG_CACHE.get(key)
        if cached is not None:
            self.im.paste(cached)
            return
        sw, sh = full[0] // AMBIENT_DOWNSCALE, full[1] // AMBIENT_DOWNSCALE
        small = _gradient(sw, sh, theme.bg_top, theme.bg_bottom).copy()
        d = int(sw * 0.9)
        alpha = 70 if theme.name != "paper" else 38
        for color, phase, ax, ay in ((theme.accent, 0.0, 0.26, 0.2), (theme.accent2, 2.1, 0.74, 0.8)):
            blob = _blob_sprite(d, alpha)
            cx = (ax + 0.04 * math.sin(qt * 0.35 + phase)) * sw
            cy = (ay + 0.05 * math.cos(qt * 0.28 + phase)) * sh
            small.paste(Image.new("RGB", blob.size, color), (int(cx - d / 2), int(cy - d / 2)), blob)
        if self.ss >= 4:   # 4K (docs/FOUR_K.md): the glow has no detail, so it is enlarged smoothly to half the canvas and doubled; after the final 2x reduce this is exactly the smooth image
            composed = small.resize((full[0] // 2, full[1] // 2), Image.BICUBIC).resize(full, Image.NEAREST)
        else:
            composed = small.resize(full, Image.BICUBIC)
        if len(_BG_CACHE) >= 4:
            _BG_CACHE.pop(next(iter(_BG_CACHE)))
        _BG_CACHE[key] = composed
        self.im.paste(composed)

    # ---------- primitives (logical coordinates) ----------
    def _s(self, v: float) -> int:
        return int(round(v * self.ss))

    def rrect(self, x, y, w, h, r, fill=None, outline=None, width: float = 0):
        x0, y0, x1, y1 = self._s(x), self._s(y), self._s(x + w) - 1, self._s(y + h) - 1
        if x1 <= x0 or y1 <= y0:  # degenerate (e.g. an animation's first frame): nothing to draw
            return
        rad = max(0, min(self._s(r), (x1 - x0) // 2, (y1 - y0) // 2))
        self.d.rounded_rectangle([x0, y0, x1, y1], rad, fill=fill, outline=outline, width=max(1, self._s(width)) if outline else 0)

    def ellipse(self, cx, cy, rx, ry, fill=None, outline=None, width: float = 0):
        if rx <= 0 or ry <= 0:
            return
        self.d.ellipse(
            [self._s(cx - rx), self._s(cy - ry), self._s(cx + rx), self._s(cy + ry)],
            fill=fill, outline=outline, width=max(1, self._s(width)) if outline else 0,
        )

    def line(self, pts: Sequence[Tuple[float, float]], fill, width: float = 4, round_caps: bool = True):
        if len(pts) < 2:
            return
        sp = [(self._s(x), self._s(y)) for x, y in pts]
        w = max(1, self._s(width))
        self.d.line(sp, fill=fill, width=w, joint="curve")
        if round_caps:
            r = w / 2
            for x, y in (sp[0], sp[-1]):
                self.d.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    def polygon(self, pts, fill):
        self.d.polygon([(self._s(x), self._s(y)) for x, y in pts], fill=fill)

    def arc(self, cx, cy, radius, start_deg, end_deg, fill, width: float):
        r = self._s(radius)
        self.d.arc([self._s(cx) - r, self._s(cy) - r, self._s(cx) + r, self._s(cy) + r], start_deg, end_deg, fill=fill, width=max(1, self._s(width)))

    def shadow(self, x, y, w, h, r, blur: float = 22, dy: float = 12, alpha: float = 0.4):
        if w < 2 or h < 2:
            return
        pad = self._s(blur * 2.5)
        sp = _shadow_sprite(self._s(w), self._s(h), self._s(r), self._s(blur), int(255 * max(0.0, min(1.0, alpha))), pad)
        black = Image.new("RGB", sp.size, (0, 0, 0))
        self.im.paste(black, (self._s(x) - pad, self._s(y + dy) - pad), sp)

    def card(self, x, y, w, h, theme: Theme, r: float = 28, alpha: float = 1.0, shadow: bool = True):
        if alpha <= 0.01:
            return
        if shadow:
            self.shadow(x, y, w, h, r, alpha=theme.shadow_alpha * alpha)
        self.rrect(x, y, w, h, r, fill=with_alpha(theme.card, alpha), outline=with_alpha(theme.card_outline, alpha), width=1.5)

    # ---------- text ----------
    def font(self, weight: str, size: float) -> ImageFont.FreeTypeFont:
        return load_font(weight, self._s(size))

    def measure(self, s: str, weight: str, size: float) -> float:
        s = script_text.to_plain(s)
        return self.font(weight, size).getlength(s) / self.ss

    def _text_shifted(self, X: int, Y: int, fy: float, s: str, font, fill, anchor: str) -> None:
        """Text drawn at the canvas pixel (X, Y) and then moved down by the fraction `fy` (0..1) of a canvas pixel. PIL snaps the origin of a string to whole pixels
        (checked on 11.1: a 0.25 shift changes nothing, 0.5 jumps a whole pixel), so text that rises slowly moved in visible steps. The string is drawn into a mask and
        the mask is shifted (bilinear): exact to a quarter pixel, one small transform. Only used while a headline is moving (engine/headline_motion.py)."""
        a = int(fill[3]) if len(fill) == 4 else 255
        l, t, r, b = self.d.textbbox((X, Y), s, font=font, anchor=anchor)
        box = (max(0, int(l) - 4), max(0, int(t) - 4), min(self.im.width, int(r) + 5), min(self.im.height, int(b) + 6))
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        mask = Image.new("L", (box[2] - box[0], box[3] - box[1]), 0)
        ImageDraw.Draw(mask).text((X - box[0], Y - box[1]), s, font=font, fill=255, anchor=anchor)
        mask = mask.transform(mask.size, Image.AFFINE, (1, 0, 0, 0, 1, -fy), resample=Image.BILINEAR)
        if a < 255:
            mask = mask.point(lambda v: v * a // 255)
        self.im.paste(tuple(fill[:3]), box, mask)

    def text(self, x, y, s: str, weight="regular", size=40, fill=(255, 255, 255, 255), anchor="la", dy: float = 0.0):
        """Draws text honouring the fill's alpha. `dy`: an extra offset down in design units, applied at sub-pixel precision; the position (x, y) itself snaps to the
        pixel grid as ever, so text at rest (dy = 0) is drawn exactly as before and `dy` is for text that moves slowly (engine/headline_motion.py). (PIL's RGBA draw ignores the alpha of text on an RGB canvas: every fade-in used to appear at full
        strength from its first frame, and text with alpha 0 was fully visible. Shapes blend correctly; text is blended here through a mask.)"""
        a = int(fill[3]) if len(fill) == 4 else 255
        if a <= 0 or not s:
            return
        s = script_text.to_plain(s)    # R366: CO_{2} -> CO₂ (Inter has the sub- and superscripts); markup is never drawn
        if size < self.min_font:
            self.min_font = size
        font = self.font(weight, size)
        X, Y = self._s(x), self._s(y)
        if dy:
            off = dy * self.ss
            yi = math.floor(off)
            return self._text_shifted(X, Y + yi, off - yi, s, font, fill, anchor)
        if a >= 255:
            self.d.text((X, Y), s, font=font, fill=tuple(fill[:3]) + (255,), anchor=anchor)
            return
        l, t, r, b = self.d.textbbox((X, Y), s, font=font, anchor=anchor)
        box = (max(0, int(l) - 3), max(0, int(t) - 3), min(self.im.width, int(r) + 3), min(self.im.height, int(b) + 3))
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        mask = Image.new("L", (box[2] - box[0], box[3] - box[1]), 0)
        ImageDraw.Draw(mask).text((X - box[0], Y - box[1]), s, font=font, fill=255, anchor=anchor)
        self.im.paste(tuple(fill[:3]), box, mask.point(lambda v: v * a // 255))

    def wrap(self, s: str, weight: str, size: float, max_w: float, break_words: bool = True) -> List[str]:
        font = self.font(weight, size)
        s = script_text.to_plain(s)
        limit = max_w * self.ss
        from . import cjk_wrap
        mode = cjk_wrap.mode_of(s)
        if mode:   # Korean or Japanese text (no spaces in Japanese): engine/cjk_wrap.py, kinsoku; a string of the nine Latin languages never comes here
            return cjk_wrap.wrap(s, font.getlength, limit, mode, break_words)
        lines: List[str] = []
        cur = ""
        for word in s.split():
            trial = f"{cur} {word}".strip()
            if font.getlength(trial) <= limit or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        if break_words and any(font.getlength(l) > limit and " " not in l for l in lines):   # R408 (engine/text_fit.py): one word wider than the box is cut (hyphen in a word of letters), never drawn past the frame
            from . import text_fit
            m = lambda t, _size: font.getlength(t) / self.ss   # noqa: E731
            out: List[str] = []
            for l in lines:
                out += text_fit.break_word(m, l, size, max_w) if (" " not in l and font.getlength(l) > limit) else [l]
            lines = out
        return lines

    def fit_text(self, s: str, weight: str, max_w: float, max_h: float, start: float, min_size: float = 28, line_h: float = 1.18):
        """Largest font size (<= start) whose wrapped block fits max_w x max_h. Returns (size, lines)."""
        size = start
        while size >= min_size:
            lines = self.wrap(s, weight, size, max_w, break_words=False)   # R408: shrink before ever breaking a word
            if len(lines) * size * line_h <= max_h and all(self.measure(l, weight, size) <= max_w + 0.5 for l in lines):
                return size, lines
            size -= 4
        size = min_size - 1                       # R235: nothing fits down to `min_size`: the type goes on down to 80 % of it (never below 16) before the block is let to overflow
        while size >= max(16.0, min_size * 0.8):
            lines = self.wrap(s, weight, size, max_w, break_words=False)
            if len(lines) * size * line_h <= max_h and all(self.measure(l, weight, size) <= max_w + 0.5 for l in lines):
                return size, lines
            size -= 1
        plain = self.wrap(s, weight, min_size, max_w, break_words=False)
        if all(self.measure(l, weight, min_size) <= max_w + 0.5 for l in plain):   # as before R408: the floor size, the block may be taller than asked
            return min_size, plain
        # R408 (engine/text_fit.py): a word is wider than the box even at the floor: width is never let to overflow. The type goes to the smallest size R235 allows and the word is cut
        # there (fewest extra lines); the block may then be taller than asked, never wider.
        fs = max(16.0, min_size * 0.8)
        lines = self.wrap(s, weight, fs, max_w)
        if any(self.measure(l, weight, fs) > max_w + 0.5 for l in lines):   # absurdly narrow box: the generic fit shrinks further and cuts
            from . import text_fit
            res = text_fit.fit_block(lambda t, z: self.measure(t, weight, z), s, max_w=max_w, max_h=1e9, start=fs, min_size=fs, line_height=line_h, where="canvas.fit_text")
            return res.size, res.lines
        return fs, lines

    # ---------- images ----------
    def paste_image(self, img: Image.Image, x: float = 0, y: float = 0, alpha: float = 1.0):
        if alpha >= 0.999:
            self.im.paste(img, (self._s(x), self._s(y)))
        elif alpha > 0:
            region = self.im.crop((self._s(x), self._s(y), self._s(x) + img.width, self._s(y) + img.height))
            self.im.paste(Image.blend(region, img, alpha), (self._s(x), self._s(y)))


def partial_polyline(pts: Sequence[Tuple[float, float]], p: float) -> List[Tuple[float, float]]:
    """The first fraction p (0..1) of a polyline's length: used for 'draw-on' animations."""
    if p >= 1:
        return list(pts)
    if p <= 0 or len(pts) < 2:
        return [pts[0]] if pts else []
    seg = [((pts[i + 1][0] - pts[i][0]) ** 2 + (pts[i + 1][1] - pts[i][1]) ** 2) ** 0.5 for i in range(len(pts) - 1)]
    target = sum(seg) * p
    out = [pts[0]]
    run = 0.0
    for i, s in enumerate(seg):
        if run + s >= target:
            f = (target - run) / s if s else 0
            out.append((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f))
            return out
        out.append(pts[i + 1])
        run += s
    return out
