"""R376: the cards of the `icons` scene in three looks (engine/card_style.py decides which, and WHEN a card may show a picture at all).

  photo         a verified stock photo fills the card (rounded, a slow Ken Burns), a caption plate carries the number and the words
  illustration  a hand-drawn drawing of the sketch library, duotone, on a tinted panel above the words (it is drawn on, left to right, as the card arrives)
  type          editorial: tracked number, an accent bar that grows, the words large and left aligned; a drawing or photo only as a soft background

A card with no confident picture is a clean type card in the same grid: its panel carries the big number. A UI glyph is never drawn here.
Colours come from the theme only (`th`), so the neon and night sketch themes (R366) and the light ones all apply.
"""
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw

from ... import card_style
from ...canvas import Canvas, with_alpha
from ...easing import ease_in_out_cubic, ease_out_back, ease_out_cubic, progress, reveal_times
from ...theme import Theme
from ..base import SceneCtx, heading
from . import _photo_kit as K

SEMANTIC: Optional[card_style.SemanticSearch] = None   # the semantic hook (Cohere Embed v4): None = lexical matching only; stills and tests pass a recorded fixture here
_PAPER = ("paper",)


def _inks(th: Theme) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    """(line colour, wash colour) of a drawing: the accent line over a wash of the second accent; on the pale paper theme the line is the dark text colour so it keeps its contrast."""
    return (tuple(th.text), tuple(th.accent)) if th.name in _PAPER else (tuple(th.accent), tuple(th.accent2))


def drawing_sprite(oid: str, w: int, h: int, ink: Tuple[int, int, int], wash: Tuple[int, int, int]) -> Optional[Image.Image]:
    """The library drawing `oid` as an RGBA sprite fitting w x h physical px (aspect kept): its fills as a soft wash, its line in the ink. None when the package cannot be had."""
    def build() -> Optional[Image.Image]:
        try:
            from ...whiteboard import core, library

            pkg = library.load(oid)
            s = min(w / pkg["w"], h / pkg["h"])
            line = core.svg_alpha(pkg["ink"], pkg["w"], pkg["h"], s)
            fills = [core.svg_alpha(f, pkg["w"], pkg["h"], s) for f in pkg.get("fills", [])]
            fa = np.clip(np.max(fills, axis=0), 0, 1) if fills else np.zeros_like(line)
            out = np.zeros(line.shape + (4,), np.float32)
            out[..., :3] = np.asarray(wash, np.float32)
            out[..., 3] = fa * 0.34
            la = line[..., None]
            rgb = out[..., :3] * (1 - la) + np.asarray(ink, np.float32) * la
            a = np.clip(out[..., 3] + line * (1 - out[..., 3]), 0, 1)
            return Image.fromarray(np.dstack([rgb, a[..., None] * 255]).astype(np.uint8), "RGBA")
        except Exception:  # noqa: BLE001 - a drawing that cannot be had is a type-only card, never an error
            return None

    return K.cached(("card-draw", oid, w, h, ink, wash), build)


def _paste(cv: Canvas, rgba: Image.Image, cx: float, cy: float, alpha: float = 1.0, wipe: float = 1.0) -> None:
    """Paste an RGBA sprite centred on logical (cx, cy); `wipe` (0..1) reveals it left to right with a soft edge."""
    if alpha <= 0.004 or wipe <= 0.003:
        return
    a = rgba.getchannel("A")
    if wipe < 0.999:
        W = a.width
        ramp = np.clip((np.arange(W, dtype=np.float32) - (wipe * (W * 1.12) - W * 0.12)) / (-W * 0.12), 0, 1)
        a = Image.fromarray((np.asarray(a, np.float32) * ramp[None, :]).astype(np.uint8), "L")
    if alpha < 0.996:
        k = int(alpha * 256)
        a = a.point(lambda v: v * k >> 8)
    cv.im.paste(rgba.convert("RGB"), (int(round(cx * cv.ss - rgba.width / 2)), int(round(cy * cv.ss - rgba.height / 2))), a)


def _photo(cv: Canvas, src: Image.Image, x: float, y: float, w: float, h: float, r: float, kb: float, alpha: float, plate: bool = False, tint: float = 0.0, wash=(0, 0, 0)) -> None:
    """The photo in a rounded rectangle at logical (x, y, w, h), Ken Burns: it grows 6% and drifts a little as `kb` goes 0..1."""
    ss = cv.ss
    W, H = int(round(w * ss)), int(round(h * ss))
    if W < 4 or H < 4 or alpha <= 0.004:
        return
    zoom = 1.0 + 0.06 * kb
    sw, sh = src.size
    s = max(W / sw, H / sh)
    cw, ch = W / (s * zoom), H / (s * zoom)
    x0 = (sw - cw) * (0.5 + 0.18 * (kb - 0.5))
    y0 = (sh - ch) * 0.42
    img = src.convert("RGB").resize((W, H), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch), reducing_gap=2.0)
    if plate:   # a darkening gradient where the caption plate sits
        g = Image.linear_gradient("L").resize((W, H)).point(lambda v: int(v * 0.62))
        img = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, g)
    if tint:
        img = Image.blend(img, Image.new("RGB", (W, H), tuple(wash)), tint)
    rgba = K.rounded(img, int(r * ss))
    a = rgba.getchannel("A")
    if alpha < 0.996:
        k = int(alpha * 256)
        a = a.point(lambda v: v * k >> 8)
    cv.im.paste(rgba.convert("RGB"), (int(round(x * ss)), int(round(y * ss))), a)


def resolve_art(items: List[Dict[str, Any]], style: str, ctx: SceneCtx) -> Tuple[str, List[Optional[card_style.Art]], List[Optional[Image.Image]]]:
    """(layout style, art of each card, loaded photo of each card). The rule: photo cards only when EVERY card has a loaded photo (else the scene falls back to drawings, never a mix of
    photos and drawings); a card with no confident match has art None and is a type-only card; with no art at all the scene is a type scene."""
    photos: List[Optional[Image.Image]] = []
    for it in items:
        key = str(it.get("photo") or "")
        photos.append(ctx.resolve_image(key) if key else None)
    if style == "photo" and not all(p is not None for p in photos):
        style = "illustration"
    arts: List[Optional[card_style.Art]] = []
    for it, ph in zip(items, photos):
        if ph is not None and style in ("photo", "type"):
            arts.append(card_style.Art("photo", str(it.get("photo")), 1.0, "given"))
        else:
            arts.append(card_style.match_illustration(it["label"], str(it.get("icon") or ""), SEMANTIC))
    return style, arts, photos


def _fit_label(cv: Canvas, items: List[Dict[str, Any]], max_w: float, max_h: float, start: float, floor: float = 30) -> float:
    return min(cv.fit_text(it["label"], "bold", max_w, max_h, start, floor)[0] for it in items)


def draw_cards(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx, style: str) -> None:
    from .people_media import _icon_grid

    items = [i for i in props.get("items") or [] if isinstance(i, dict)][:6]
    if not items:
        return
    fr = ctx.frame
    land = fr.landscape
    ts = fr.type_scale
    n = len(items)
    top = heading(cv, th, str(props.get("title", "")), lt, y=ctx.top + 20, ctx=ctx) + 10 if props.get("title") else ctx.top + 50
    bottom = ctx.bottom - 10
    cols, rows = _icon_grid(n, fr)
    gap = 32.0 if land else 26.0
    area_w = float(ctx.box[2] - ctx.box[0])
    if land:
        card_w = min(520.0 if n <= 3 else 440.0, (area_w - gap * (cols - 1)) / cols)
        card_h = min(620.0, (bottom - top - gap * (rows - 1)) / rows)
    else:
        card_w = (area_w - gap * (cols - 1)) / cols
        card_h = min(420.0 if cols == 1 else 440.0, (bottom - top - gap * (rows - 1)) / rows)
    wide = (not land) and cols == 1 and card_w > 1.45 * card_h
    style, arts, photos = resolve_art(items, style, ctx)
    layout = "type" if sum(1 for x in arts if x) * 2 < n else style   # fewer than half of the cards have a confident picture: the whole scene is type (never one picture among bare numbers)
    times = reveal_times(n, dur, props.get("cues"), first=0.12, last=0.75)
    gx0 = fr.cx - (card_w * cols + gap * (cols - 1)) / 2
    gy0 = top + ((bottom - top) - (card_h * rows + gap * (rows - 1))) / 2
    ink, wash = _inks(th)
    pad = 26.0
    for i, it in enumerate(items):
        p = progress(lt, times[i], 0.55)
        if p <= 0:
            continue
        r, c = divmod(i, cols)
        c_off = (cols - (n - cols * (rows - 1))) * (card_w + gap) / 2 if (rows >= 2 and r == rows - 1 and n - cols * (rows - 1) < cols) else 0.0
        x = gx0 + c * (card_w + gap) + c_off
        y = gy0 + r * (card_h + gap)
        a, s = ease_out_cubic(p * 1.8), max(0.05, ease_out_back(p, 1.5))
        cw, ch = card_w * (0.9 + 0.1 * s), card_h * (0.9 + 0.1 * s)
        cx, cy = x + card_w / 2, y + card_h / 2 + (1 - ease_out_cubic(p)) * 24
        x0, y0 = cx - cw / 2, cy - ch / 2
        art, ph = arts[i], photos[i]
        draw_p = ease_in_out_cubic(progress(lt, times[i] + 0.1, 0.9))     # the drawing is drawn on / the bar grows
        kb = min(1.0, max(0.0, (lt - times[i]) / max(dur - times[i], 1.0)))
        num = f"{i + 1:02d}"
        label = it["label"]
        sub = it.get("sub", "")
        if layout == "photo" and art and art.kind == "photo" and ph is not None:
            cv.shadow(x0, y0, cw, ch, 30, alpha=th.shadow_alpha * a)
            _photo(cv, ph, x0, y0, cw, ch, 30, kb, a, plate=True)
            pw, phh = cw - 28, min(ch * 0.34, 150.0 * (1 if land else ts) + (28 if sub else 0))
            px, py = x0 + 14, y0 + ch - phh - 14
            cv.rrect(px, py, pw, phh, 20, fill=with_alpha(th.caption_bg, 0.9 * a), outline=with_alpha(th.card_outline, a), width=1.5)
            size, lines = cv.fit_text(label, "bold", pw - 120, phh - (46 if sub else 28), 44 * ts, 28)
            lines = lines[:2]
            cv.text(px + 26, py + phh / 2 - (14 if sub else 0), num, "bold", 28, with_alpha(th.accent, a), anchor="lm")
            for k, line in enumerate(lines):
                cv.text(px + 92, py + phh / 2 - (14 if sub else 0) + (k - (len(lines) - 1) / 2) * size * 1.15, line, "bold", size, with_alpha(th.caption_text, a), anchor="lm")
            if sub:
                cv.text(px + 92, py + phh - 26, sub, "regular", 26, with_alpha(th.caption_text, 0.72 * a), anchor="lm")
            continue
        cv.card(x0, y0, cw, ch, th, r=30, alpha=a)
        if layout == "type":
            _type_card(cv, th, it, num, art, ph, x0, y0, cw, ch, a, draw_p, kb, ink, wash, ts, land)
            continue
        # illustration layout: a tinted panel (the drawing, or the big number when this card has no confident drawing) and the words
        if wide:
            pan = min(ch - 2 * pad, 230.0)
            px, py, pw, ph_ = x0 + pad, cy - pan / 2, pan, pan
            tx, tw = px + pan + 30, x0 + cw - pad - (px + pan + 30)
            tsz, tl = cv.fit_text(label, "bold", tw, ch * 0.5, 52 * ts, 30)
            ty = cy - (len(tl[:2]) * tsz * 1.15 + (36 if sub else 0)) / 2
            anchor_x = tx
        else:
            ssz = 28.0 * (1.0 if land else min(ts, 1.12))
            sl = cv.wrap(sub, "regular", ssz, cw - 2 * pad)[:2] if sub else []
            tsz, tl = cv.fit_text(label, "bold", cw - 2 * pad, 112 * (1 if land else ts), 54 * ts, 28)
            text_h = len(tl[:2]) * tsz * 1.18 + (len(sl) * ssz * 1.22 + 6 if sl else 0)
            px, py, pw = x0 + pad, y0 + pad, cw - 2 * pad
            ph_ = max(80.0, ch - 2 * pad - text_h - 18)
            tx, tw, ty, anchor_x = x0 + pad, cw - 2 * pad, py + ph_ + 18, x0 + pad
        cv.rrect(px, py, pw, ph_, 22, fill=with_alpha(th.accent, 0.11 * a), outline=with_alpha(th.accent, 0.28 * a), width=1.5)
        pcx, pcy = px + pw / 2, py + ph_ / 2
        if art and art.kind == "drawing":
            sp = drawing_sprite(art.ref, int(pw * 0.78 * cv.ss), int(ph_ * 0.8 * cv.ss), ink, wash)
            if sp is not None:
                _paste(cv, sp, pcx, pcy, a, wipe=draw_p)
        else:
            cv.text(pcx, pcy, num, "bold", min(ph_ * 0.62, 150.0), with_alpha(th.accent, 0.5 * a), anchor="mm")
        cv.text(px + 16, py + 12, num, "bold", 22, with_alpha(th.accent, 0.9 * a), anchor="la") if art else None
        tl = tl[:2]
        if wide:
            by = ty
            for k, line in enumerate(tl):
                cv.text(anchor_x, by + k * tsz * 1.15, line, "bold", tsz, with_alpha(th.text, a), anchor="la")
            if sub:
                cv.text(anchor_x, by + len(tl) * tsz * 1.15 + 6, sub, "regular", 30, with_alpha(th.muted, a), anchor="la")
        else:
            for k, line in enumerate(tl):
                cv.text(tx, ty + k * tsz * 1.18, line, "bold", tsz, with_alpha(th.text, a), anchor="la")
            yy = ty + len(tl) * tsz * 1.18 + 6
            for k, line in enumerate(sl):
                cv.text(tx, yy + k * ssz * 1.22, line, "regular", ssz, with_alpha(th.muted, a), anchor="la")


def _type_card(cv: Canvas, th: Theme, it: Dict[str, Any], num: str, art: Optional[card_style.Art], ph: Optional[Image.Image], x0: float, y0: float, cw: float, ch: float, a: float, grow: float,
               kb: float, ink, wash, ts: float, land: bool) -> None:
    """The editorial card: a soft background (photo or drawing, only with a confident match) or the giant number, the tracked number and a growing accent bar, the words large."""
    pad = 34.0
    label, sub = it["label"], it.get("sub", "")
    inner_w = cw - 2 * pad
    if art and art.kind == "photo" and ph is not None:
        _photo(cv, ph, x0 + 10, y0 + 10, cw - 20, ch - 20, 22, kb, a * (0.5 if th.name in _PAPER else 0.26), tint=0.45 if th.name in _PAPER else 0.15, wash=(255, 255, 255) if th.name in _PAPER else (0, 0, 0))
    elif art and art.kind == "drawing":
        sp = drawing_sprite(art.ref, int(cw * 0.62 * cv.ss), int(ch * 0.62 * cv.ss), ink, wash)
        if sp is not None:
            _paste(cv, sp, x0 + cw - cw * 0.31 - 18, y0 + ch - ch * 0.31 - 14, a * 0.30, wipe=grow)
    else:
        cv.text(x0 + cw - 20, y0 + ch - 6, num, "bold", min(ch * 0.78, 280.0), with_alpha(th.accent, 0.09 * a), anchor="rd")
    cv.text(x0 + pad, y0 + pad, num, "bold", 26, with_alpha(th.accent, a), anchor="la")
    bar = 56.0 * grow
    cv.rrect(x0 + pad + 54, y0 + pad + 12, max(2.0, bar), 5, 2.5, fill=with_alpha(th.accent, a))
    size, lines = cv.fit_text(label, "bold", inner_w, ch - 2 * pad - 70 - (44 if sub else 0), (64 if land else 62) * ts, 30)
    lines = lines[:3]
    block = len(lines) * size * 1.12
    ty = y0 + pad + 62 + max(0.0, (ch - 2 * pad - 62 - block - (44 if sub else 0)) * 0.42)
    for k, line in enumerate(lines):
        cv.text(x0 + pad, ty + k * size * 1.12, line, "bold", size, with_alpha(th.text, a), anchor="la")
    if sub:
        cv.text(x0 + pad, ty + block + 10, sub, "regular", 28, with_alpha(th.muted, a), anchor="la")
