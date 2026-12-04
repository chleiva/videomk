"""The brand kit in the renderer (docs/BRAND_KIT.md). Three things a video takes from its creator's brand, all optional, all written into the timeline ONLY when the video has
a brand (a video without one renders byte for byte as before: no key, no hash term, this module is not imported):

  colours   `themed(theme, brand)`: the theme's accent, second accent and title colour come from the brand colour, each put through the contrast rule of
            engine/brand_spec.py and then CHECKED with the text-contrast guard's own numbers (engine/text_contrast.py); a colour that fails the check is not used.
  font      the bold weight (titles, big numbers) is drawn in the brand's face (`use_font`); a video whose words need a glyph the face lacks stays in Inter (`settle_font`).
  end card  `card_of(tl)` / `draw_card(...)`: a 2.4 s closing card with the logo and one line, appended by the final stage after the content. It is the SAME appended card
            as the 'Made with VideoMK' one (docs/WATERMARK_DECOUPLED_2026-11-28.md): when the account's watermark has that card too, the two are ONE card (the logo and
            the line, and 'Made with VideoMK' small underneath), so a video is never more than 2.4 s longer than its content. The card is not part of the timeline, the
            length fit, the audio, the segment cache keys or the price.

`timeline["brand"]` = {"colour": "#rrggbb", "font": id, "closing_card": bool, "line": str, "logo": {"asset": key, "hash": h}?, "notes": [...]}.
"""
import dataclasses
import os
from functools import lru_cache
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from PIL import Image, ImageFont

from . import brand_spec as bs
from . import canvas as canvas_mod
from . import text_contrast as tc
from .theme import Theme

ASSETS = os.path.join(os.path.dirname(__file__), "assets")
CARD_S = 2.4                      # the length of THE closing card (the final stage's own constant; a test pins them equal): one card, whoever asked for it
LOGO_MAX_W, LOGO_MAX_H = 0.46, 0.26   # of the content box: the logo on the closing card is never larger than this
_MISSING = "\U0010FFFD"           # a private-use code point no face has: its glyph IS the face's 'missing' box


# ----------------------------------------------------------------------------- the timeline entry
def of_plan(plan: Dict[str, Any], strings: Optional[Iterable[str]] = None) -> Optional[Dict[str, Any]]:
    """The timeline's `brand` entry from the plan's (None: no brand, nothing is written). The font is settled here, once, against the words the video draws."""
    raw = plan.get("brand") if isinstance(plan, dict) else None
    prof = bs.parse(raw, strict=False)
    if not prof:
        return None
    out: Dict[str, Any] = {"colour": prof["colour"], "font": prof["font"], "closing_card": bool(prof["closing_card"]), "line": prof["line"]}
    notes: List[Dict[str, Any]] = []
    font, note = settle_font(prof["font"], list(strings or []) + [prof["line"]], language=plan.get("language"))
    out["font"] = font
    if note:
        notes.append(note)
    logo = raw.get("logo") if isinstance(raw.get("logo"), dict) else None
    if logo and isinstance(logo.get("asset"), str):
        out["logo"] = {"asset": logo["asset"], **({"hash": str(logo["hash"])} if logo.get("hash") else {})}
    if notes:
        out["notes"] = notes
    return out


def clean(raw: Any) -> Optional[Dict[str, Any]]:
    """A timeline's `brand` entry as the renderer may trust it (lenient: a bad field falls back; None = no brand)."""
    prof = bs.parse({k: v for k, v in raw.items() if k in bs.KEYS}, strict=False) if isinstance(raw, dict) else None
    if not prof:
        return None
    logo = raw.get("logo") if isinstance(raw.get("logo"), dict) and isinstance(raw["logo"].get("asset"), str) else None
    return {**prof, **({"logo": logo} if logo else {})}


def scene_strings(scenes: Sequence[Dict[str, Any]], title: str = "") -> List[str]:
    """Every string a video can draw: the title, each scene's props (any depth) and the narration's words (the dynamic style draws them in bold)."""
    out: List[str] = [str(title or "")]

    def walk(v: Any, depth: int = 0) -> None:
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict) and depth < 6:
            for x in v.values():
                walk(x, depth + 1)
        elif isinstance(v, (list, tuple)) and depth < 6:
            for x in v:
                walk(x, depth + 1)
    for sc in scenes:
        walk(sc.get("props"))
        for w in sc.get("words") or []:
            if isinstance(w, (list, tuple)) and w and isinstance(w[0], str):
                out.append(w[0])
    return out


def signature(brand: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What a rendered SCENE depends on (the chunk hash term): the colour and the font. The closing card, its line and the logo are not in a scene."""
    b = clean(brand)
    return {"c": b["colour"], "f": b["font"], "v": bs.VERSION} if b else None


# ----------------------------------------------------------------------------- colours
def themed(theme: Theme, brand: Optional[Dict[str, Any]]) -> Tuple[Theme, List[Dict[str, Any]]]:
    """(the theme a branded video is drawn with, the notes of every colour that was adjusted). Backgrounds, body text and the captions' chip and ink are the theme's own."""
    b = clean(brand)
    if not b:
        return theme, []
    col = bs.parse_colour(b["colour"])
    got = bs.theme_colours(col, bg_top=theme.bg_top, bg_bottom=theme.bg_bottom, card=theme.card, text=theme.text, accent=theme.accent, accent2=theme.accent2, caption_bg=theme.caption_bg)
    notes = list(got["notes"])
    grounds = [theme.bg_top, theme.bg_bottom]
    out = {"accent": got["accent"], "accent2": got["accent2"], "title": got["title"], "on_accent": got["on_accent"]}
    # the guard's own check (engine/text_contrast.py), on the colours that will be drawn: a colour that does not reach its target against the theme's grounds is not used
    for key, need, fallback in (("accent", tc.TARGET_LARGE, theme.accent), ("title", tc.TARGET_SMALL, theme.text), ("accent2", tc.TARGET_LARGE, theme.accent2)):
        worst = min(tc.ratio(tc.lum_rgb(out[key]), tc.lum_rgb(g)) for g in grounds)
        if worst < need - 0.01 and tuple(out[key]) != tuple(fallback):
            notes.append({"what": key, "from": bs.hex_of(out[key]), "to": bs.hex_of(fallback), "reason": "guard"})
            out[key] = tuple(fallback)
    out["on_accent"] = bs.on_colour(out["accent"])
    return dataclasses.replace(theme, **out), notes


# ----------------------------------------------------------------------------- font
def font_path(font_id: Any) -> Optional[str]:
    spec = bs.FONTS.get(font_id) if isinstance(font_id, str) else None
    if not spec or not spec.get("bold"):
        return None
    sub, name = spec["bold"]
    path = os.path.join(ASSETS, sub, name)
    return path if os.path.isfile(path) else None


@lru_cache(maxsize=None)
def _probe(path: str) -> Tuple[ImageFont.FreeTypeFont, bytes, Tuple[int, int]]:
    f = ImageFont.truetype(path, 48)
    m = f.getmask(_MISSING)
    return f, bytes(m), m.size


@lru_cache(maxsize=4096)
def _has(path: str, ch: str) -> bool:
    if ch.isspace():
        return True
    f, missing, size = _probe(path)
    m = f.getmask(ch)
    return not (m.size == size and bytes(m) == missing)


def covers(font_id: str, text: str) -> bool:
    """Has the brand face a glyph for every character of `text`? (Inter, the default, is never asked: it is what everything falls back to.)"""
    path = font_path(font_id)
    if path is None:
        return True
    from . import script_text
    return all(_has(path, ch) for ch in set(script_text.to_plain(str(text or ""))))


def settle_font(font_id: str, strings: Iterable[str], language: Any = None) -> Tuple[str, Optional[Dict[str, Any]]]:
    """(the font this video uses, a note or None). A face that lacks a glyph one of the video's own strings needs is not used at all: the whole video stays in Inter
    (one face per video, never a title with one letter from another face) and the note says which characters were missing. A Korean or Japanese video (`language`) falls back
    to its Noto face instead of Inter (engine/canvas.CJK_WEIGHTS: the renderer draws the default font of such a video in it), and the note says so (`to`: noto_ko / noto_ja)."""
    if font_path(font_id) is None:
        return bs.DEFAULT_FONT, None
    path = font_path(font_id)
    from . import script_text
    strings = list(strings)
    missing = sorted({ch for s in strings for ch in set(script_text.to_plain(str(s or ""))) if not _has(path, ch)})
    if not missing:
        return font_id, None
    to = f"noto_{canvas_mod.script_language(language)}" if canvas_mod.script_language(language) else bs.DEFAULT_FONT
    return bs.DEFAULT_FONT, {"what": "font", "from": font_id, "to": to, "reason": "glyphs_missing", "missing": "".join(missing[:12])}


def script_face_note(language: Any, strings: Iterable[str]) -> Optional[Dict[str, Any]]:
    """Korean and Japanese videos: the characters of the video's own words that its Noto face (a subset: every Hangul syllable; kana and the JIS X 0208 kanji) has no glyph for,
    as a note ({"what": "font", "reason": "glyphs_missing", "face": "noto_ja", "missing": ...}); they are drawn as the face's empty box, the render never fails. None for every
    other language and when nothing is missing."""
    lang = canvas_mod.script_language(language)
    if not lang:
        return None
    path = canvas_mod.script_face_path("semibold", lang)
    from . import script_text
    missing = sorted({ch for s in strings for ch in set(script_text.to_plain(str(s or ""))) if not ch.isspace() and not _has(path, ch)})
    if not missing:
        return None
    return {"what": "font", "face": f"noto_{lang}", "reason": "glyphs_missing", "missing": "".join(missing[:24]), "count": len(missing)}


def use_font(brand: Optional[Dict[str, Any]]) -> bool:
    """Sets the bold face for the render that starts now (None / no brand: Inter). Returns whether the face changed (the caller then empties the engine's sprite caches)."""
    b = clean(brand)
    return canvas_mod.set_bold_face(font_path(b["font"]) if b else None)


# ----------------------------------------------------------------------------- the closing card
def card_of(tl: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The branded closing card of a timeline, or None: {line, logo?}. A card needs something to show: a logo or a line."""
    b = clean(tl.get("brand"))
    if not b or not b.get("closing_card"):
        return None
    if not b.get("logo") and not b.get("line"):
        return None
    return {"line": b.get("line") or "", **({"logo": b["logo"]} if b.get("logo") else {})}


def load_logo(card: Dict[str, Any], loader: Optional[Callable[[str], Any]]) -> Optional[Image.Image]:
    logo = card.get("logo")
    if not loader or not logo:
        return None
    try:
        img = loader(logo["asset"])
        return img.convert("RGBA") if img is not None and img.width > 0 and img.height > 0 else None
    except Exception:   # noqa: BLE001 - a logo that cannot be read never fails a render: the card shows the line alone
        return None


def card_layout(frame: Any, logo_size: Optional[Tuple[int, int]], line_lines: int, line_size: float, footer: bool) -> Dict[str, Any]:
    """Where the card's parts sit, in design units: {logo: (x, y, w, h)?, line_y, footer_y?, box}. A pure function of the frame: the block is centred in the content box
    of the shape WITHOUT captions (the card has none), which is inside every platform's safe zone (engine/frame.py)."""
    x0, y0, x1, y1 = frame.box(False)
    bw, bh = x1 - x0, y1 - y0
    gap = 44.0
    lh = line_size * 1.2
    logo = None
    lw = lh_logo = 0.0
    if logo_size:
        k = min(bw * LOGO_MAX_W / logo_size[0], bh * LOGO_MAX_H / logo_size[1])
        lw, lh_logo = logo_size[0] * k, logo_size[1] * k
    text_h = line_lines * lh
    foot_h = 34.0 * frame.type_scale * 1.3 if footer else 0.0
    total = lh_logo + (gap if lh_logo and text_h else 0.0) + text_h + ((gap * 0.8) if foot_h and (lh_logo or text_h) else 0.0) + foot_h
    y = y0 + (bh - total) / 2
    out: Dict[str, Any] = {"box": (x0, y0, x1, y1)}
    if lh_logo:
        out["logo"] = ((x0 + x1) / 2 - lw / 2, y, lw, lh_logo)
        y += lh_logo + (gap if text_h else 0.0)
    out["line_y"] = y
    y += text_h
    if footer:
        out["footer_y"] = y + (gap * 0.8 if (lh_logo or text_h) else 0.0)
    out["bottom"] = y0 + (bh - total) / 2 + total
    return out


def draw_card(cv: Any, frame: Any, theme: Theme, card: Dict[str, Any], logo: Optional[Image.Image], lt: float, footer: str = "") -> Dict[str, Any]:
    """The closing card on `cv` at `lt` seconds: the logo (in its own colours, on a soft plate when it would not show on this background), the line in the title colour,
    and `footer` small under them ('Made with VideoMK' when the account's watermark has that card). Returns the layout that was drawn (design units)."""
    from .canvas import with_alpha
    from .easing import ease_out_cubic, progress

    x0, _y0, x1, _y1 = frame.box(False)
    bw = x1 - x0
    line = card.get("line") or ""
    size, lines = (cv.fit_text(line, "bold", bw * 0.92, 300.0, 72.0 * frame.type_scale, 30.0) if line else (0.0, []))
    lay = card_layout(frame, logo.size if logo is not None else None, len(lines), size, bool(footer))
    p = ease_out_cubic(progress(lt, 0.15, 0.6))
    cx = (x0 + x1) / 2
    if logo is not None and "logo" in lay:
        lx, ly, lw, lh = lay["logo"]
        w, h = max(1, int(round(lw * cv.ss))), max(1, int(round(lh * cv.ss)))
        art = logo.convert("RGBa").resize((w, h), Image.LANCZOS).convert("RGBA")
        ground = bs.mix(theme.bg_top, theme.bg_bottom, 0.5)
        if _logo_needs_plate(art, ground):   # a dark logo on a dark theme (or a light one on paper): a soft plate in the opposite tone carries it, the logo itself is never recoloured
            plate = (255, 255, 255) if bs.lum(ground) < 0.4 else (17, 20, 43)
            pad = lh * 0.22
            cv.rrect(lx - pad, ly - pad, lw + 2 * pad, lh + 2 * pad, min(36.0, pad), fill=with_alpha(plate, 0.94 * p))
            lay["plate"] = (lx - pad, ly - pad, lw + 2 * pad, lh + 2 * pad)
        if p > 0.01:
            if p < 0.999:
                art.putalpha(art.getchannel("A").point(lambda v: int(v * p)))
            cv.im.paste(art, (int(round(lx * cv.ss)), int(round(ly * cv.ss))), art)
    ink = theme.title or theme.text
    lh_text = size * 1.2
    for i, ln in enumerate(lines):
        cv.text(cx, lay["line_y"] + i * lh_text, ln, "bold", size, with_alpha(ink, p), anchor="ma")
    if footer and "footer_y" in lay:
        q = ease_out_cubic(progress(lt, 0.35, 0.6))
        cv.text(cx, lay["footer_y"], footer, "regular", 34.0 * frame.type_scale, with_alpha(theme.muted, q), anchor="ma")
    lay.update({"line_size": size, "lines": lines})
    return lay


def _logo_needs_plate(art: Image.Image, ground: Sequence[float]) -> bool:
    """Does the logo fail to stand out from `ground`? Judged on its visible pixels: their mean colour against the ground, under 2:1."""
    small = art.resize((max(1, min(64, art.width)), max(1, min(64, art.height))), Image.BILINEAR)
    px = [(r, g, b) for r, g, b, a in small.getdata() if a >= 128]
    if not px:
        return False
    mean = tuple(sum(c[i] for c in px) / len(px) for i in range(3))
    return bs.contrast(mean, ground) < 2.0


def card_frame(renderer: Any, card: Dict[str, Any], logo: Optional[Image.Image], lt: float, footer: str = "") -> Image.Image:
    """One frame of the closing card at the renderer's output size (its frame, supersampling, theme and background are the video's own)."""
    from .canvas import Canvas
    fr = renderer.frame
    cv = Canvas(fr.W, fr.H, ss=renderer.ss)
    cv.background(renderer.theme, max(0.0, lt), ambience=True, anim=None)
    draw_card(cv, fr, renderer.theme, card, logo, lt, footer)
    img = cv.to_rgb((renderer.out_w, renderer.out_h)) if renderer.big and not renderer.draft else cv.to_rgb()
    if img.size != (renderer.out_w, renderer.out_h):
        img = img.resize((renderer.out_w, renderer.out_h), Image.BILINEAR if renderer.draft else Image.LANCZOS)
    return img
