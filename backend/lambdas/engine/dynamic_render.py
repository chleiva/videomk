"""R341 slice D0: the renderer side of the DYNAMIC motion style. `Renderer` builds a `DynRender` ONLY when the timeline says `motion_style: dynamic` (and not `reduced_motion`); a calm
timeline never imports this module (tests/test_calm_golden_r341.py pins that, byte for byte).

What it draws (all at the OUTPUT size, as a pure function of global time, see dynamic_kit.py):
  * `photo_frame` and `image` scenes with the person's (or any) picture: the picture WHOLE, at its own aspect, over a blurred dark copy of itself (owner rule: never crop a face), a
    camera that is never still, a punch-in landing on every cut and a pulse on every downbeat, a white-outlined rounded edge with a soft shadow; the scene's title, as a sticker label
  * `gallery` and `photo_collage` scenes: the pictures one after the other, cut on the beat
  * `clip` scenes of stock footage: the footage with the same camera. The person's OWN clips are drawn exactly as in calm (never warped, graded or flashed)
  * a white flash on a cut (capped), vignette + grade + film grain as a last layer, and pop captions (one to three words, a spring pop, one accent colour on the key word)
R530 (dynamic motion v2): every other scene gets a dynamic treatment too (engine/dynamic_scope.py names the families): kinetic type for titles, quotes and stats
(engine/dynamic_type.py), springing reveals and a camera for lists and text, a camera and accent flashes for charts, diagrams and maps, the transitions, the finish layer and pop
captions for cartoon and board scenes (their drawing untouched) (engine/dynamic_scenes.py). Only the person's own clip keeps the calm picture (pop captions over it) and a cut into
or out of it keeps the calm crossfade.
"""
import math
import re
import zlib
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter

from . import dynamic_kit as K
from .canvas import load_font

TRANSITION_S = 0.4          # the calm crossfade, kept for a cut into a calm scene (same value as renderer.TRANSITION_S)
OUTRO_FADE_S = 0.7
REST = 0.93                 # a picture rests at 93 percent of the content box: room for the punch to land without leaving the frame
EDGE = 0.02                 # a picture never comes closer than this share of the frame width to an edge
WIDE_ROOM = 1.05            # R530: a full-width landscape picture in a tall frame keeps this much room for the camera (punch, push, roll)
FLASH_SOFT = 0.3            # R530: the cut flash into a text, chart or board scene (pictures keep K.FLASH_ALPHA)
CAPTION_SCALE = 1.5
ACCENT = (255, 214, 10)
INK = (14, 14, 22)
_CACHE: Dict[Any, Any] = {}


def _put(key, val):
    if len(_CACHE) > 24:
        _CACHE.clear()
    _CACHE[key] = val
    return val


# ------------------------------------------------------------------------------------------------ pop captions (words)
def latin(text: str) -> bool:
    """The pop style draws with Inter Bold (Latin only); any other script keeps the calm caption style."""
    return all(ord(c) < 0x250 or 0x2000 <= ord(c) <= 0x206F or c in "€£¥…" for c in text)


def chunk_words(words: List[Any], max_words: int = 3, max_chars: int = 22) -> List[Dict[str, Any]]:
    """Words [text, start, end] (scene seconds) -> chunks of one to three words: {tokens, t0, t1}. A chunk ends after sentence or clause punctuation, at three words, or at 22 characters.
    It stays on screen until the next chunk starts (when the gap is under 0.35 s) or 0.2 s after its last word."""
    chunks: List[Dict[str, Any]] = []
    cur: List[Any] = []
    for w in words:
        try:
            tok, s, e = str(w[0]).strip(), float(w[1]), float(w[2])
        except (TypeError, ValueError, IndexError):
            continue
        if not tok:
            continue
        if cur and (len(cur) >= max_words or len(" ".join(x[0] for x in cur)) + 1 + len(tok) > max_chars):
            chunks.append({"tokens": [x[0] for x in cur], "t0": cur[0][1], "end": cur[-1][2]})
            cur = []
        cur.append((tok, s, e))
        if tok.endswith((".", "!", "?", ",", ";", ":", "—")):
            chunks.append({"tokens": [x[0] for x in cur], "t0": cur[0][1], "end": cur[-1][2]})
            cur = []
    if cur:
        chunks.append({"tokens": [x[0] for x in cur], "t0": cur[0][1], "end": cur[-1][2]})
    for i, c in enumerate(chunks):
        nxt = chunks[i + 1]["t0"] if i + 1 < len(chunks) else None
        c["t1"] = nxt if nxt is not None and nxt - c["end"] <= 0.35 else c["end"] + 0.2
    return chunks


def key_index(tokens: List[str]) -> int:
    """The key word of a chunk, by plain rules (no model): a token with a digit, else a capitalised token that is not the first, else the longest word of five letters or more, else the last."""
    for i, t in enumerate(tokens):
        if any(ch.isdigit() for ch in t):
            return i
    for i, t in enumerate(tokens):
        core = re.sub(r"\W", "", t)
        if i > 0 and len(core) >= 2 and core[0].isupper():
            return i
    letters = [(len(re.sub(r"\W", "", t)), i) for i, t in enumerate(tokens)]
    best = max(letters, key=lambda x: (x[0], -x[1]))
    return best[1] if best[0] >= 5 else len(tokens) - 1


def fit_size(measure, text: str, max_w: float, size: float, floor: float) -> Tuple[float, str]:
    """The largest size in [floor, size] at which `text` is at most `max_w` wide; at the floor a longer text is cut with an ellipsis, so it can never run out of the box."""
    s = size
    while measure(text, s) > max_w and s > floor:
        s = max(floor, s * 0.93)
    if measure(text, s) <= max_w:
        return s, text
    t = text
    while len(t) > 1 and measure(t + "…", s) > max_w:
        t = t[:-1]
    return s, t.rstrip() + "…"


def _measure_bold(text: str, size: float) -> float:
    px = max(8, int(round(size)))
    return load_font("bold", px).getlength(text) + 2 * 0.1 * px


def caption_box(frame, S: float) -> Tuple[float, float, float, float]:
    """The pixel box (x0, y0, x1, y1) pop captions live in: the width and bottom of the calm caption box of this frame, at most two lines high, and clear of the right-hand platform strip."""
    cap = frame.caption
    x1 = min(float(cap["x1"]), frame.W - float(frame.right_reserve)) if frame.right_reserve and not frame.landscape else float(cap["x1"])
    x0 = float(cap["x0"])
    w = min(float(cap["max_w"]), x1 - x0) * 0.94
    cx = (x0 + x1) / 2
    size = float(cap["size"]) * CAPTION_SCALE
    h = size * 2.3
    bottom = float(cap["bottom"])
    return ((cx - w / 2) * S, (bottom - h) * S, (cx + w / 2) * S, bottom * S)


def pop_caption_layer(chunk: Dict[str, Any], since: float, frame, S: float, emphatic: bool) -> Optional[Tuple[Image.Image, Tuple[int, int]]]:
    """(RGBA layer, (x, y) of its top-left) of the chunk `since` seconds after it appeared: upper-case, heavy outline, one accent colour on the key word (and 12 percent larger),
    a spring pop (zeta 0.45), a few degrees of tilt that settle on an emphatic chunk. The layer is inside caption_box by construction."""
    if since < 0:
        return None
    x0, y0, x1, y1 = caption_box(frame, S)
    bw, bh = x1 - x0, y1 - y0
    toks = [t.upper() for t in chunk["tokens"]]
    ki = key_index(chunk["tokens"])
    base = float(frame.caption["size"]) * CAPTION_SCALE * S
    floor = max(14.0, base * 0.5)
    text = " ".join(toks)
    # one line when it fits, else two (split at the middle word boundary); the size shrinks until the widest line fits the box
    lines = [toks]
    size, _ = fit_size(_measure_bold, text, bw * 0.96, base, floor)
    if _measure_bold(text, size) > bw * 0.96 and len(toks) > 1:
        cut = max(1, len(toks) // 2)
        lines = [toks[:cut], toks[cut:]]
        size = base
        for ln in lines:
            s2, _ = fit_size(_measure_bold, " ".join(ln), bw * 0.96, base, floor)
            size = min(size, s2)
    while len(lines) * size * 1.12 > bh and size > floor:
        size = max(floor, size * 0.93)
    limit = bw * 0.97 - 8

    def build(sz: float):
        px_ = max(8, int(round(sz)))
        f_, fk_ = load_font("bold", px_), load_font("bold", max(8, int(round(px_ * 1.12))))
        st_ = max(2, int(round(px_ * 0.1)))
        rend, wds, seen = [], [], 0
        for ln in lines:
            parts = []
            for w in ln:
                is_key = seen == ki
                seen += 1
                parts.append([w, fk_ if is_key else f_, ACCENT if is_key else (255, 255, 255)])
            rend.append(parts)
        sp_ = f_.getlength(" ")
        for parts in rend:
            wds.append(sum(p_[1].getlength(p_[0]) for p_ in parts) + sp_ * (len(parts) - 1) + 2 * st_)
        return px_, f_, st_, rend, wds, sp_

    px, f, stroke, rendered, widths, space = build(size)
    while max(widths) > limit and size > floor:             # the key word is bigger than the rest: shrink until the widest line fits
        size = max(floor, size * 0.94)
        px, f, stroke, rendered, widths, space = build(size)
    if max(widths) > limit:                                   # still too wide at the floor size: the over-long word is cut with an ellipsis
        for li, parts in enumerate(rendered):
            while widths[li] > limit and any(len(p_[0]) > 2 for p_ in parts):
                longest = max(parts, key=lambda p_: p_[1].getlength(p_[0]))
                longest[0] = longest[0].rstrip("\u2026")[:-1] + "\u2026"
                widths[li] = sum(p_[1].getlength(p_[0]) for p_ in parts) + space * (len(parts) - 1) + 2 * stroke
    lh = int(px * 1.12 * 1.12)
    LW, LH = int(max(widths)) + 4, lh * len(rendered) + 2 * stroke + 4
    layer = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for li, parts in enumerate(rendered):
        x = (LW - widths[li]) / 2 + stroke
        for w, fnt, col in parts:
            d.text((x, li * lh + stroke + 2), w, font=fnt, fill=col + (255,), stroke_width=stroke, stroke_fill=INK + (255,))
            x += fnt.getlength(w) + space
    sc = max(0.05, min(K.spring(since, 0.45, 3.0), (bw - 2) / (LW * 1.06), (bh - 2) / (LH * 1.06)))   # the overshoot of the pop is held inside the box (the 1.06 leaves room for the tilt)
    rot = (-3.0 * (1.0 - K.clamp01(since / 0.28))) if emphatic else 0.0
    if abs(sc - 1.0) > 1e-3:
        layer = layer.resize((max(1, int(layer.width * sc)), max(1, int(layer.height * sc))), Image.BILINEAR)
    if rot:
        layer = layer.rotate(rot, Image.BILINEAR, expand=True)
    # centred in the box, then clamped inside it: the pop and the tilt never carry any part out of the caption box
    cx, cy = (x0 + x1) / 2, y1 - min(bh, LH) / 2
    px0, py0 = int(round(cx - layer.width / 2)), int(round(cy - layer.height / 2))
    px0 = int(min(max(px0, math.floor(x0)), math.ceil(x1) - layer.width)) if layer.width <= x1 - x0 else int(round(x0))
    py0 = int(min(max(py0, math.floor(y0)), math.ceil(y1) - layer.height)) if layer.height <= y1 - y0 else int(round(y0))
    return layer, (px0, py0)


# ------------------------------------------------------------------------------------------------ stills of a photo
def _bd_small(src: Image.Image, W: int, H: int) -> Image.Image:
    """The blurred, darkened cover of a picture at a quarter of the frame size and 1.25x its area (the camera moves over it)."""
    key = ("bd", id(src), src.size, W, H)
    got = _CACHE.get(key)
    if got is None:
        bw, bh = max(8, int(W * 1.25 / 4)), max(8, int(H * 1.25 / 4))
        t = src.copy()
        t.thumbnail((360, 360))
        sw, sh = t.size
        k = max(bw / sw, bh / sh)
        vw, vh = bw / k, bh / k
        box = (max(0.0, (sw - vw) / 2), max(0.0, (sh - vh) / 2), min(float(sw), (sw + vw) / 2), min(float(sh), (sh + vh) / 2))
        im = t.resize((bw, bh), Image.BILINEAR, box=box).filter(ImageFilter.GaussianBlur(max(2.0, bw * 0.03)))
        got = _put(key, (im.point(lambda v: int(v * 0.5)), src))   # the source is kept in the entry: its id can never be reused while the entry lives
    return got[0]


def _sprite(src: Image.Image, rw: int, rh: int) -> Tuple[Image.Image, Image.Image, int]:
    """(RGBA card, blurred shadow mask, shadow padding) of the picture at 1.2x its resting size: rounded corners and a thin white outline."""
    key = ("card", id(src), src.size, rw, rh)
    got = _CACHE.get(key)
    if got is None:
        cw, ch = max(8, int(rw * 1.2)), max(8, int(rh * 1.2))
        b = max(3, int(round(0.012 * max(cw, ch))))
        photo = src.resize((max(1, cw - 2 * b), max(1, ch - 2 * b)), Image.LANCZOS if max(src.size) > 2 * max(cw, ch) else Image.BICUBIC)
        card = Image.new("RGBA", (cw, ch), (255, 255, 255, 255))
        card.paste(photo, (b, b))
        r = max(4, int(0.025 * max(cw, ch)))
        mask = Image.new("L", (cw, ch), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, cw - 1, ch - 1], r, fill=255)
        card.putalpha(mask)
        pad = max(6, int(0.05 * max(cw, ch)))
        sh = Image.new("L", (cw + 2 * pad, ch + 2 * pad), 0)
        sh.paste(mask, (pad, pad))
        sh = sh.filter(ImageFilter.GaussianBlur(pad * 0.45))
        got = _put(key, (card, sh, pad, src))
    return got[:3]


def rest_geometry(src: Image.Image, frame, S: float, captions: bool) -> Tuple[int, int, float, float]:
    """(resting width, height in output pixels, centre x, centre y): the picture whole at its own aspect, at REST of the largest size that fits the frame's content box."""
    x0, y0, x1, y1 = (v * S for v in frame.box(captions))
    sw, sh = src.size
    k = min((x1 - x0) / sw, (y1 - y0) / sh)
    k = min(k, 3.0 * S)                                   # never enlarged past three design-pixels per picture pixel
    rest = REST
    if frame.H > frame.W * 1.05 and sw > sh:              # R530: a landscape picture in a tall frame uses the frame's full width (whole, outlined) instead of the narrower content box
        W = frame.W * S
        k = min(W * (1.0 - 2 * EDGE) / WIDE_ROOM / sw, (y1 - y0) / sh, 3.0 * S)
        rest = 1.0
    return max(8, int(round(sw * k * rest))), max(8, int(round(sh * k * rest))), (x0 + x1) / 2, (y0 + y1) / 2


def place(rw: int, rh: int, cx: float, cy: float, s: float, dx: float, dy: float, rot: float, W: int, H: int) -> Tuple[float, float, float, float, float]:
    """(w, h, centre x, centre y, scale used) of the picture at scale s, shifted by (dx, dy) frame widths and rolled by `rot` degrees, with the scale reduced just enough that the whole
    rotated picture stays inside the frame (EDGE of the width from every edge). This is the 'never cropped' rule: a photo is always entirely visible."""
    mg = EDGE * W
    th = math.radians(abs(rot))
    c, sn = math.cos(th), math.sin(th)
    bw1, bh1 = rw * c + rh * sn, rw * sn + rh * c            # bounding box at scale 1
    px, py = cx + dx * W, cy + dy * W
    px = min(max(px, mg), W - mg)
    half_w, half_h = min(px - mg, W - mg - px), min(py - mg, H - mg - py)
    s_max = min(2 * half_w / bw1, 2 * half_h / bh1)
    s2 = max(0.2, min(s, s_max))
    return rw * s2, rh * s2, px, py, s2


def backdrop_image(src: Image.Image, W: int, H: int, zoom: float, dx: float, dy: float) -> Image.Image:
    """The blurred dark backdrop of a picture at the output size, zoomed by `zoom` and moved by (-dx, -dy) frame widths."""
    bd = _bd_small(src, W, H)
    kx, ky = bd.width / (1.25 * W), bd.height / (1.25 * H)
    cxb, cyb = bd.width / 2 - dx * W * kx, bd.height / 2 - dy * W * ky
    return bd.transform((W, H), Image.AFFINE, (kx / zoom, 0, cxb - kx / zoom * W / 2, 0, ky / zoom, cyb - ky / zoom * H / 2), Image.BILINEAR)


def _sticker(src: Image.Image, w: int, h: int) -> Tuple[Image.Image, Image.Image, int]:
    """(RGBA card, shadow mask, shadow padding) of a picture as a SOLID white-outlined rounded sticker (a 3 percent border, 4 percent corners), the whole picture at its own aspect."""
    key = ("sticker", id(src), src.size, w, h)
    got = _CACHE.get(key)
    if got is None:
        b = max(4, int(round(0.03 * max(w, h))))
        photo = src.resize((max(1, w - 2 * b), max(1, h - 2 * b)), Image.LANCZOS if max(src.size) > 2 * max(w, h) else Image.BICUBIC)
        card = Image.new("RGBA", (w, h), (255, 255, 255, 255))
        card.paste(photo, (b, b))
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], max(5, int(0.04 * max(w, h))), fill=255)
        card.putalpha(mask)
        pad = max(6, int(0.06 * max(w, h)))
        sh = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
        sh.paste(mask, (pad, pad))
        got = _put(key, (card, sh.filter(ImageFilter.GaussianBlur(pad * 0.45)), pad, src))
    return got[:3]


def paste_sticker(base: Image.Image, card: Image.Image, shadow: Image.Image, cx: float, cy: float, w: float, h: float, rot: float) -> None:
    """Resize a sticker to w x h, roll it, and paste it (with its soft shadow) centred on (cx, cy)."""
    iw, ih = max(1, int(round(w))), max(1, int(round(h)))
    f, g = iw / float(card.width), ih / float(card.height)
    c2 = card.resize((iw, ih), Image.BILINEAR)
    s2 = shadow.resize((max(1, int(round(shadow.width * f))), max(1, int(round(shadow.height * g)))), Image.BILINEAR)
    if rot:
        c2 = c2.rotate(rot, Image.BICUBIC, expand=True)
        s2 = s2.rotate(rot, Image.BILINEAR, expand=True)
    off = int(0.01 * base.height)
    base.paste((0, 0, 0), (int(round(cx - s2.width / 2)), int(round(cy - s2.height / 2 + off))), s2.point(lambda v: int(v * 0.6)))
    base.paste(c2, (int(round(cx - c2.width / 2)), int(round(cy - c2.height / 2))), c2)


def photo_frame_image(src: Image.Image, frame, W: int, H: int, T: float, shot: Tuple[float, float], first: bool, move: str, grid: K.BeatGrid, captions: bool, ramped: bool = False) -> Image.Image:
    """One frame of a still picture shot: blurred backdrop moving under the picture, the picture whole with its outline and shadow. Output size W x H."""
    S = W / float(frame.W)
    a, b = shot
    s_mult, dx, dy, rot = K.shot_scale(move, T, a, b, first, grid, ramped)
    # backdrop: the same move at half amplitude, the other way (depth)
    base = backdrop_image(src, W, H, 1.0 + 0.5 * (s_mult - 1.0), dx * 0.5, dy * 0.5)
    rw, rh, cx, cy = rest_geometry(src, frame, S, captions)
    w, h, px, py, _ = place(rw, rh, cx, cy, s_mult, dx, dy, rot, W, H)
    card, shadow, pad = _sprite(src, rw, rh)
    iw, ih = max(1, int(round(w))), max(1, int(round(h)))
    f = iw / float(card.width)
    c2 = card.resize((iw, ih), Image.BILINEAR)
    s2 = shadow.resize((max(1, int(round(shadow.width * f))), max(1, int(round(shadow.height * (ih / float(card.height)))))), Image.BILINEAR)
    if rot:
        c2 = c2.rotate(rot, Image.BICUBIC, expand=True)
        s2 = s2.rotate(rot, Image.BILINEAR, expand=True)
    off = int(0.012 * H)
    base.paste((0, 0, 0), (int(round(px - s2.width / 2)), int(round(py - s2.height / 2 + off))), s2.point(lambda v: int(v * 0.6)))
    base.paste(c2, (int(round(px - c2.width / 2)), int(round(py - c2.height / 2))), c2)
    return base


def cover_clip_image(src: Image.Image, W: int, H: int, s: float, dx: float, dy: float, rot: float) -> Image.Image:
    """Stock footage: the frame covering the output (as in calm), with the camera applied (scale s, shift dx and dy frame widths, roll)."""
    sw, sh = src.size
    base = max(W / sw, H / sh)                                  # source pixels -> output pixels at scale 1
    vw, vh = W / (base * s), H / (base * s)
    cx, cy = sw / 2 - dx * W / (base * s), sh * 0.5 - dy * W / (base * s)
    th = math.radians(rot)
    ca, sa = math.cos(th), math.sin(th)
    ux, uy = vw / W, vh / H                                     # source units per output pixel
    coeffs = (ca * ux, sa * uy, cx - ca * ux * W / 2 - sa * uy * H / 2, -sa * ux, ca * uy, cy + sa * ux * W / 2 - ca * uy * H / 2)
    return src.transform((W, H), Image.AFFINE, coeffs, Image.BILINEAR)


# ------------------------------------------------------------------------------------------------ the dynamic renderer
class DynRender:
    def __init__(self, r, tl: Dict[str, Any]):
        self.r = r
        self.t0 = float(tl.get("t0") or 0.0)
        self.grid = K.BeatGrid.from_dict(tl.get("dyn"))
        self.fps = int(tl.get("fps", 30))
        self._flash_cuts: Dict[str, Any] = {}
        from .dynamic_scenes import SceneFx

        self.fx = SceneFx(self)

    # ----- which scenes are dynamic
    def items(self, sc: Dict[str, Any]) -> Tuple[Optional[str], List[Image.Image]]:
        """(kind, pictures): kind is 'photo' (photo_frame, image), 'gallery' (gallery, photo_collage), 'clip' (stock footage) or None (calm draws it)."""
        t, p = sc.get("type"), sc.get("props") or {}
        r = self.r
        if t in ("photo_frame", "image") and p.get("asset"):
            im = r.ctx.resolve_image(str(p["asset"]))
            return ("photo", [im]) if im is not None else (None, [])
        if t in ("gallery", "photo_collage") and p.get("assets"):
            ims = [r.ctx.resolve_image(str(a)) if a else None for a in p["assets"]]
            ims = [i for i in ims if i is not None]
            return ("gallery", ims) if ims else (None, [])
        if t == "clip" and p.get("asset") and not p.get("user_clip"):
            return ("clip", [])
        return None, []

    def kind(self, sc: Dict[str, Any]) -> Optional[str]:
        """R530: the treatment of a scene: 'photo', 'gallery', 'clip' (pictures, as before), 'type', 'list', 'data', 'board' (engine/dynamic_scope.py), or None for the person's own
        clip (the calm picture). A picture scene whose picture cannot be loaded is drawn by the calm engine inside the 'data' camera."""
        from . import dynamic_scope as F

        fam = F.family(sc)
        if fam == F.OWN:
            return None
        if fam in (F.PHOTO, F.GALLERY, F.CLIP):
            got = self.items(sc)[0]
            return got if got is not None else F.DATA
        return fam

    # ----- one scene at local time lt (past its end it holds its last state)
    def scene_image(self, sc: Dict[str, Any], lt: float, T0: float, with_flash: bool, flash_override: Optional[float] = None) -> Tuple[Image.Image, Optional[str]]:
        """The finished scene frame (picture, grade, flash, its own text). `flash_override`: a transition's own flash value instead of the cut flash."""
        img, kind, info = self.raw_scene(sc, lt, T0)
        if kind is None:
            return img, None
        fl = 0.0
        if flash_override is not None:
            fl = flash_override
        elif with_flash and not (T0 - self.t0 <= 1e-6 and self.r.lead is None):   # the very first scene of the video does not flash (there is nothing to cut from)
            fl = self.flash(sc, kind, T0 + lt, T0, info["shot_start"], info["shot"])
        return self.post(img, sc, kind, lt, T0, fl), kind

    def post(self, img: Image.Image, sc: Dict[str, Any], kind: str, lt: float, T0: float, flash: float) -> Image.Image:
        img = K.finish(img, T0 + lt, self.fps, flash)
        if kind in ("photo", "gallery", "clip"):                 # the calm engine already drew the other scenes' own words
            self.extras(img, sc, kind, lt, float(sc["duration"]))
        return img

    def raw_scene(self, sc: Dict[str, Any], lt: float, T0: float) -> Tuple[Image.Image, Optional[str], Dict[str, Any]]:
        """The picture of a scene at local time lt before the grade, the flash and the text: (image, kind or None for a calm scene, {"shot", "shot_start"})."""
        r = self.r
        W, H = r.out_w, r.out_h
        fam = self.kind(sc)
        if fam is None:                                          # the person's own clip: the calm picture, nothing else (pop captions are drawn over it by compose)
            return self.fx.calm_image(sc, lt), None, {}
        if fam not in ("photo", "gallery", "clip"):              # R530: text, lists, charts, boards (engine/dynamic_scenes.py)
            return self.fx.draw(sc, fam, lt, T0), fam, {"shot": 0, "shot_start": T0}
        kind, ims = self.items(sc)
        dur = float(sc["duration"])
        p = sc.get("props") or {}
        sno = zlib.crc32(str(sc.get("id", "")).encode()) % 4
        T = T0 + lt
        n = len(ims) if kind == "gallery" else 1
        lay = K.layout_for(sc.get("id", ""), n) if kind == "gallery" else "seq"
        if lay != "seq":                                         # D2: the stickers land one per beat (or the 2x2 tiles pop one per beat) and stay
            return self.multi_image(ims[:4], lay, lt, T0, dur), kind, {"shot": 0, "shot_start": T0}
        shots = K.plan_shots(T0, dur, n, self.grid)
        j, item, a, b = K.shot_at(shots, T)
        first = j == 0 or kind == "gallery"
        move = K.move_for(sno, j)
        if kind == "clip":
            frames = r.ctx.resolve_clip(str(p["asset"]))
            if frames is None:                                   # unreadable footage: the calm placeholder inside the data camera (R530)
                return self.fx.draw(sc, "data", lt, T0), "data", {"shot": 0, "shot_start": T0}
            ramped = kind == "clip" and sno % 2 == 0 and dur >= 1.2
            s, dx, dy, rot = K.shot_scale(move, T, a, b, first, self.grid, K.ramp_shot(sno, j, b - a) if not ramped else False)
            L = min(dur, len(frames) / float(frames.fps))
            src_t = L * K.ramp(max(0.0, lt) / L) if ramped and lt < L else max(0.0, min(lt, dur))   # a speed ramp of the footage: slow, fast, arriving at the clip's end exactly when the scene would have used all of it
            img = cover_clip_image(frames.frame(int(src_t * frames.fps)), W, H, s, dx, dy, rot)
        else:
            img = photo_frame_image(ims[item], r.frame, W, H, T, (a, b), first, move, self.grid, r.ctx.captions, K.ramp_shot(sno, j, b - a))
        return img, kind, {"shot": j, "shot_start": a}

    def multi_image(self, ims: List[Image.Image], lay: str, lt: float, T0: float, dur: float) -> Image.Image:
        """A sticker stack or a 2x2 pop grid at local time lt: every picture whole inside the content box (away from the watermark corners), landing on its own beat with a spring,
        bobbing a little after (stack only), over the first picture's blurred backdrop drifting slowly."""
        r = self.r
        W, H = r.out_w, r.out_h
        S = W / float(r.frame.W)
        area = K.sticker_area(tuple(v * S for v in r.frame.box(r.ctx.captions)), W, H)
        slots = K.grid_slots(area) if lay == "grid" else K.sticker_slots(len(ims), area)
        T = T0 + lt
        base = backdrop_image(ims[0], W, H, 1.0 + 0.05 * K.clamp01(lt / max(dur, 0.5)), 0.0, 0.0)
        t_first, period = self.grid.nearest(T0), self.grid.period
        for k, im in enumerate(ims):
            since = T - (t_first + k * period)
            if since <= 0:
                continue
            sl = slots[k]
            kk = min(sl["mw"] / im.width, sl["mh"] / im.height)
            w0, h0 = max(8, int(round(im.width * kk))), max(8, int(round(im.height * kk)))
            sp = max(0.05, K.spring(since, 0.5, 2.6))
            bob = 0.0 if lay == "grid" else math.sin(2 * math.pi * (T / 2.4 + k * 0.3)) * 0.008 * H
            ang = 0.0 if lay == "grid" else sl["rot"] * (0.4 + 0.6 * min(1.0, sp)) + math.sin(2 * math.pi * (T / 3.0 + k * 0.2))
            w, h, cx, cy, _ = K.fit_in(w0 * sp, h0 * sp, sl["cx"], sl["cy"] + bob, ang, area)
            card, shadow, _pad = _sticker(im, w0, h0)
            paste_sticker(base, card, shadow, cx, cy, w, h, ang)
        return base

    def flash(self, sc: Dict[str, Any], kind: str, T: float, T0: float, shot_start: float, j: int) -> float:
        """The white flash of this instant: on the cut into the scene, and on each picture change of a gallery. Never under reduced motion; at most three a second by construction
        (cuts are at least half a second apart; a scene shorter than the flash gap does not flash)."""
        if float(sc["duration"]) < K.FLASH_MIN_GAP_S:
            return 0.0
        a = K.flash_alpha(T - T0, K.FLASH_ALPHA if kind in ("photo", "gallery", "clip") else FLASH_SOFT)   # R530: a softer flash into text, charts and boards
        if kind == "gallery" and j > 0:
            a = max(a, K.flash_alpha(T - shot_start, 0.35))
        return a

    def extras(self, img: Image.Image, sc: Dict[str, Any], kind: str, lt: float, dur: float) -> None:
        """The scene's own text drawn over the picture: credit line, the big punchline word, the sticker label (title) of a photo. In place."""
        r = self.r
        W, H = img.size
        S = W / float(r.frame.W)
        p = sc.get("props") or {}
        d = ImageDraw.Draw(img, "RGBA")
        credit = str(p.get("credit", "")).strip()
        if credit:
            k_in = K.ease_out_cubic((lt - 0.4) / 0.6)
            a = int(255 * 0.7 * k_in)
            size = max(10, int(round((22 if r.frame.landscape else 26) * S)))
            f = load_font("regular", size)
            txt = credit[:90]
            x1 = W - 40 * S
            if getattr(r.ctx, "text_contrast", False):   # R432 (engine/text_contrast.py): the credit line is readable over any picture (a soft scrim, a frosted blur where the picture is busy)
                from . import text_contrast as tcn
                tcn.treat(img, [d.textbbox((x1, r.frame.credit_y * S), txt, font=f, anchor="ra", stroke_width=max(1, size // 14))], S, size / S, False, k_in, ink_alpha=0.7)
            d.text((x1, r.frame.credit_y * S), txt, font=f, fill=(255, 255, 255, a), anchor="ra", stroke_width=max(1, size // 14), stroke_fill=(0, 0, 0, int(a * 0.6)))
        word = str(p.get("word") or "").strip()
        if word and latin(word):
            self.pop_word(img, word.upper(), lt - 0.3, dur - 0.3 - lt)
        title = str(p.get("title") or "").strip()
        sub = str(p.get("subtitle") or "").strip()
        if sub and kind == "photo" and latin(sub):
            self.label(img, sub, lt - 0.3, sub=True)
        if title and kind == "photo" and latin(title):
            self.label(img, title, lt - 0.18)
        date = str(p.get("date_label") or "").strip()
        if date and kind == "photo" and latin(date):
            self.calendar(img, date, lt - 0.4)

    def pop_word(self, img: Image.Image, word: str, since: float, until: float) -> None:
        """One big word in the middle of the content box (a silent beat's punchline): a spring pop in, a short fade out before the scene ends."""
        if since < 0:
            return
        r = self.r
        W, H = img.size
        S = W / float(r.frame.W)
        x0, y0, x1, y1 = (v * S for v in r.frame.box(r.ctx.captions))
        size, text = fit_size(_measure_bold, word, (x1 - x0) * 0.92, 150 * S * r.frame.type_scale, 28 * S)
        px = max(8, int(round(size)))
        f = load_font("bold", px)
        stroke = max(2, int(round(px * 0.1)))
        bb = f.getbbox(text, stroke_width=stroke)
        layer = Image.new("RGBA", (bb[2] - bb[0] + 8, bb[3] - bb[1] + 8), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((4 - bb[0], 4 - bb[1]), text, font=f, fill=(255, 255, 255, 255), stroke_width=stroke, stroke_fill=INK + (255,))
        sc = max(0.05, K.spring(since, 0.45, 3.0))
        fade = K.clamp01(until / 0.35)
        lw0, lh0 = layer.size
        layer = layer.resize((max(1, int(layer.width * sc)), max(1, int(layer.height * sc))), Image.BILINEAR)
        if fade < 1.0:
            layer.putalpha(layer.getchannel("A").point(lambda v: int(v * fade)))
        cx, cy = (x0 + x1) / 2, y0 + (y1 - y0) * 0.5
        if getattr(r.ctx, "text_contrast", False):   # R432: the pop word is readable over any picture; the scrim is the settled size of the word and grows in with the pop
            from . import text_contrast as tcn
            tcn.treat(img, [(cx - lw0 / 2 + 4, cy - lh0 / 2 + 4, cx + lw0 / 2 - 4, cy + lh0 / 2 - 4)], S, size / S, True, min(1.0, sc) * fade)
        img.paste(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)), layer)

    def calendar(self, img: Image.Image, date: str, since: float) -> None:
        """A tilted calendar card (a red header with the weekday or month, the day big) landing with a spring at the left edge of the picture area, inside the content box and clear of the corners."""
        if since < 0:
            return
        r = self.r
        W, H = img.size
        S = W / float(r.frame.W)
        area = K.sticker_area(tuple(v * S for v in r.frame.box(r.ctx.captions)), W, H)
        toks = date.upper().split()
        head, body = (toks[0], " ".join(toks[1:])) if len(toks) >= 2 else ("", " ".join(toks))
        cw = max(60.0, 0.2 * (area[2] - area[0]))
        ch = cw * 1.12
        bsize, btxt = fit_size(_measure_bold, body[:18], cw * 0.86, cw * 0.34, 10)
        hsize, htxt = fit_size(_measure_bold, head[:12], cw * 0.8, cw * 0.17, 8)
        layer = Image.new("RGBA", (int(cw) + 12, int(ch) + 12), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        rad = max(4, int(cw * 0.08))
        d.rounded_rectangle([8, 8, int(cw) + 7, int(ch) + 7], rad, fill=(0, 0, 0, 190))
        d.rounded_rectangle([0, 0, int(cw) - 1, int(ch) - 1], rad, fill=(255, 255, 255, 255))
        d.rounded_rectangle([0, 0, int(cw) - 1, int(ch * 0.3)], rad, fill=(226, 62, 62, 255))
        d.rectangle([0, int(ch * 0.3) - rad, int(cw) - 1, int(ch * 0.3)], fill=(226, 62, 62, 255))
        if htxt:
            d.text((cw / 2, ch * 0.15), htxt, font=load_font("bold", max(8, int(round(hsize)))), fill=(255, 255, 255, 255), anchor="mm")
        d.text((cw / 2, ch * (0.66 if head else 0.5)), btxt, font=load_font("bold", max(8, int(round(bsize)))), fill=INK + (255,), anchor="mm")
        sc = max(0.05, K.spring(since, 0.5, 3.0))
        layer = layer.resize((max(1, int(layer.width * sc)), max(1, int(layer.height * sc))), Image.BILINEAR).rotate(-6.0 + 5.0 * (1 - K.clamp01(since / 0.3)), Image.BILINEAR, expand=True)
        cx, cy = area[0] + (area[2] - area[0]) * 0.12, area[1] + (area[3] - area[1]) * 0.42
        w, h, cx, cy, _ = K.fit_in(layer.width, layer.height, cx, cy, 0.0, area)
        img.paste(layer, (int(round(cx - layer.width / 2)), int(round(cy - layer.height / 2))), layer)

    def label(self, img: Image.Image, title: str, since: float, sub: bool = False) -> None:
        """The photo's title as a white sticker label with a hard shadow, tilted, landing with a spring near the bottom of the content box (inside it, away from the corners)."""
        if since < 0:
            return
        r = self.r
        W, H = img.size
        S = W / float(r.frame.W)
        x0, y0, x1, y1 = (v * S for v in r.frame.box(r.ctx.captions))
        size, text = fit_size(_measure_bold, title.upper(), (x1 - x0) * 0.66, (32 if sub else 46) * S * r.frame.type_scale, 18 * S)
        px = max(8, int(round(size)))
        f = load_font("bold", px)
        padx, pady = int(px * 0.7), int(px * 0.42)
        tw = int(f.getlength(text))
        lw, lh = tw + 2 * padx, int(px * 1.05) + 2 * pady
        layer = Image.new("RGBA", (lw + 14, lh + 14), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.rounded_rectangle([10, 10, lw + 9, lh + 9], int(lh * 0.3), fill=(0, 0, 0, 200))              # hard shadow
        d.rounded_rectangle([0, 0, lw - 1, lh - 1], int(lh * 0.3), fill=ACCENT + (255,) if sub else (255, 255, 255, 255), outline=INK + (255,), width=max(2, px // 14))
        d.text((padx, pady), text, font=f, fill=INK + (255,))
        sc = max(0.05, K.spring(since, 0.5, 3.0))
        rot = 2.5 + 4.0 * (1.0 - K.clamp01(since / 0.3))
        layer = layer.resize((max(1, int(layer.width * sc)), max(1, int(layer.height * sc))), Image.BILINEAR).rotate(rot, Image.BILINEAR, expand=True)
        cx, cy = (x0 + x1) / 2, y1 - lh * (2.3 if sub else 0.9)
        px0 = int(min(max(cx - layer.width / 2, x0), x1 - layer.width))
        py0 = int(min(max(cy - layer.height / 2, y0), y1 - layer.height))
        img.paste(layer, (px0, py0), layer)

    # ----- captions
    def captions(self, img: Image.Image, sc: Dict[str, Any], lt: float) -> Image.Image:
        r = self.r
        words = sc.get("words") if r.ctx.captions else None
        tr = sc.get("translation")
        if not words and not tr:
            return img
        text = " ".join(str(w[0]) for w in (words or []))
        if tr or not latin(text):                               # another script, or a translation row: the calm caption style, drawn over the caption band only
            return self.calm_captions(img, sc, lt)
        if not words:
            return img
        S = img.width / float(r.frame.W)
        key = ("chunks", id(words))
        chunks = _CACHE.get(key)
        if chunks is None:
            chunks = _put(key, chunk_words(words))
        cur = None
        for i, c in enumerate(chunks):
            if c["t0"] - 0.04 <= lt < c["t1"]:
                cur = (i, c)
        if cur is None:
            return img
        i, c = cur
        out = pop_caption_layer(c, lt - (c["t0"] - 0.04), r.frame, S, emphatic=key_index(c["tokens"]) != len(c["tokens"]) - 1 or len(c["tokens"]) == 1)
        if out is not None:
            layer, pos = out
            if getattr(r.ctx, "text_contrast", False):   # R432: the pop caption is readable over any picture (fades in with the pop)
                from . import text_contrast as tcn
                tcn.treat(img, [(pos[0] + layer.width * 0.04, pos[1] + layer.height * 0.04, pos[0] + layer.width * 0.96, pos[1] + layer.height * 0.96)], S,
                          float(r.frame.caption["size"]) * CAPTION_SCALE, True, min(1.0, max(0.0, (lt - (c["t0"] - 0.04)) / 0.12)))
            img.paste(layer, pos, layer)
        return img

    def calm_captions(self, img: Image.Image, sc: Dict[str, Any], lt: float) -> Image.Image:
        from .canvas import Canvas
        from .scenes.captions import draw_captions, draw_translation, translation_height

        r = self.r
        fr = r.frame
        W, H = img.size
        cv = Canvas(fr.W, fr.H, ss=1)
        cv.im = img.resize((fr.W, fr.H), Image.BILINEAR)
        cv.d = ImageDraw.Draw(cv.im, "RGBA")
        tr = sc.get("translation")
        if sc.get("words"):
            draw_captions(cv, r.theme, sc["words"], lt, fr, translation_height(cv, fr, tr) if tr else 0.0, **({"contrast": True} if getattr(r.ctx, "text_contrast", False) else {}), **({"clear": True} if sc.get("cap_clear") else {}))   # R440 (knob text_contrast_on)
        if tr:
            draw_translation(cv, r.theme, tr, lt, fr, **({"contrast": True} if getattr(r.ctx, "text_contrast", False) else {}))
        y0 = int(max(0, (fr.caption["bottom"] - 330)))
        band = cv.im.crop((0, y0, fr.W, fr.H)).resize((W, H - int(round(y0 * H / fr.H))), Image.LANCZOS)
        img.paste(band, (0, int(round(y0 * H / fr.H))))
        return img

    # ----- the frame
    # ----- transitions (D1): the first TRANSITION_S after a cut, drawn from the outgoing scene held at its last state (the chunk's lead scene) and the incoming scene
    def held_scene(self, prev: Dict[str, Any], T0: float) -> Image.Image:
        """The outgoing scene at its last state, before the grade (cached for the few frames a transition lasts)."""
        key = ("held", id(prev), prev.get("id"), self.r.out_w, round(T0, 4))
        got = _CACHE.get(key)
        if got is None:
            pd = float(prev["duration"])
            img, _, _ = self.raw_scene(prev, pd, T0 - pd)
            got = _put(key, (img, prev))
        return got[0]

    def transition_image(self, kind_t: str, held: Image.Image, inc: Image.Image, lt: float) -> Image.Image:
        """The frame of a whip, a zoom-through or a glitch between `held` (outgoing) and `inc` (incoming at the same instant), both at the output size."""
        W, H = inc.size
        p = K.clamp01(lt / K.TRANSITION_S)
        if kind_t == "whip":
            n, acc = 12, None
            for i in range(n):
                q = K.clamp01(p + (i - (n - 1) / 2.0) * 0.022)
                o = K.ease_in_out_cubic(q)
                dx = int(round(o * W))
                comp = Image.new("RGB", (W, H))
                comp.paste(held, (-dx, 0))
                comp.paste(inc, (W - dx, 0))
                acc = comp if acc is None else Image.blend(acc, comp, 1.0 / (i + 1))
            return acc
        if kind_t == "zoom":
            n, acc = 3, None
            for i in range(n):
                q = K.clamp01(p + (i - 1) * 0.06)
                if q < 0.5:
                    base, sc = held, 1.0 + 1.1 * K.ease_in_out_cubic(q / 0.5) ** 2
                else:
                    base, sc = inc, 1.0 + 0.9 * (1.0 - K.ease_out_expo((q - 0.5) / 0.5))
                vw, vh = W / sc, H / sc
                z = base.resize((W, H), Image.BILINEAR, box=((W - vw) / 2, (H - vh) / 2, (W + vw) / 2, (H + vh) / 2))
                acc = z if acc is None else Image.blend(acc, z, 1.0 / (i + 1))
            return acc
        if kind_t == "glitch" and lt < 0.1:                      # three frames at 30 fps: the red and blue channels slide apart, a couple of scanlines jump
            import numpy as np

            a = np.asarray(inc).copy()
            sh = max(2, int(W * 0.018 * (1.0 - lt / 0.1)))
            a[:, :, 0] = np.roll(a[:, :, 0], sh, axis=1)
            a[:, :, 2] = np.roll(a[:, :, 2], -sh, axis=1)
            for k in range(3):
                y0 = int(H * (0.18 + 0.27 * k + 0.05 * (lt * 30 % 3)))
                a[y0:y0 + max(2, H // 90)] = np.roll(a[y0:y0 + max(2, H // 90)], sh * 2, axis=1)
            return Image.fromarray(a)
        return inc

    def compose(self, t: float) -> Image.Image:
        r = self.r
        idx = r.scene_index(t)
        sc = r.scenes[idx]
        lt = t - r.starts[idx]
        T0 = self.t0 + r.starts[idx]
        prev = r.scenes[idx - 1] if idx > 0 else r.lead
        kind = self.kind(sc)
        # R530: every cut between two dynamic scenes (any family) gets a transition; a cut into or out of the person's own clip keeps the calm crossfade (never a whip of their picture)
        dyn_cut = kind is not None and prev is not None and self.kind(prev) is not None
        kt, fl = "cut", None
        if dyn_cut:
            pd = float(prev["duration"])
            kt = K.transition_for(sc.get("id", ""), T0, pd, float(sc["duration"]))
            if kt != "cut" or lt < K.TRANSITION_S:
                fl = K.transition_flash(kt, lt, float(sc["duration"]), pd) if kt != "cut" else None
        if dyn_cut and kt in ("whip", "zoom") and lt < K.TRANSITION_S:
            inc, _, info = self.raw_scene(sc, lt, T0)
            img = self.transition_image(kt, self.held_scene(prev, T0), inc, lt)
            img = self.post(img, sc, kind, lt, T0, fl or 0.0)
        elif dyn_cut and kt == "glitch" and lt < 0.1:
            inc, _, info = self.raw_scene(sc, lt, T0)
            img = self.post(self.transition_image("glitch", None, inc, lt), sc, kind, lt, T0, self.flash(sc, kind, T0 + lt, T0, info["shot_start"], info["shot"]))
        else:
            img, kind = self.scene_image(sc, lt, T0, dyn_cut)
        img = self.captions(img, sc, lt)                         # R530: pop captions over every scene (the calm caption style for another script or a translation row)
        tr = min(TRANSITION_S, float(sc["duration"]) * 0.4)
        if not dyn_cut and prev is not None and lt < tr and sc.get("transition", "fade") != "none":
            pd = float(prev["duration"])                         # the calm crossfade (the outgoing scene holds its last state)
            held, _pk = self.scene_image(prev, pd + lt, T0 - pd, False)
            held = self.captions(held, prev, pd)
            a = lt / tr
            img = Image.blend(held, img, a * a * (3 - 2 * a))
        if r.outro and t > r.total - OUTRO_FADE_S:
            k = max(0.0, min(1.0, (t - (r.total - OUTRO_FADE_S)) / OUTRO_FADE_S))
            img = Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), k * k * (3 - 2 * k))
        return img
