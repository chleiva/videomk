"""The brand kit's rules (docs/BRAND_KIT.md): what a brand profile may hold, and how one brand colour becomes colours a video can be READ in. No dependencies (pure Python), so the
API, the launcher and the capabilities function can import it without Pillow.

A profile is small on purpose (the light version):

  colour        "#RRGGBB" (or "#RGB")            the one brand colour: accents and the colour of titles
  font          one of FONTS                     the face of titles and big numbers (the bold weight); body text and captions stay Inter
  closing_card  true | false (default true)      a closing card with the logo and one line, appended after the content (never counted in the length asked or in credits)
  line          0..LINE_MAX characters           the line on the closing card ("Visit acme.example")
  corner_logo   true | false (default false)     the logo as a small corner mark; only an account whose plan allows its own logo as the watermark gets it (docs/WATERMARK.md)

THE CONTRAST RULE. A brand colour is never used as given: every colour a video draws from it goes through `fit`, which keeps the hue and the saturation and moves only the
lightness, by the smallest step that reaches the WCAG contrast the use needs against EVERY background it can sit on. The numbers are the ones of the text-contrast guard
(engine/text_contrast.py: 4.5:1 small text, 3:1 large text and graphics; a test pins them equal). When no lightness works the theme's own colour is used and a note says so.
"""
import colorsys
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

RGB = Tuple[int, int, int]

VERSION = "1"                 # part of the chunk hash of a branded video (and only of those): bump when a branded frame changes
LINE_MAX = 60
TARGET_TEXT = 4.5             # = text_contrast.TARGET_SMALL
TARGET_LARGE = 3.0            # = text_contrast.TARGET_LARGE (large text, and graphics that carry meaning)
WHITE: RGB = (255, 255, 255)
INK: RGB = (17, 20, 43)       # the dark ink of the VideoMK brand (docs/brand/README.md): the numeral on a light accent disc
KEYS = {"colour", "font", "closing_card", "line", "corner_logo"}
DEFAULT_FONT = "inter"

# The faces a brand may choose. Every file already ships with the renderer (engine/assets/fonts, engine/assets/whiteboard) under a licence that allows it; nothing is downloaded.
# `bold`: (assets sub-directory, file) of the face that replaces the BOLD weight of the canvas: titles, big numbers, dates, the closing card. The regular and semibold weights
# (body text, headings, and above all the captions, which carry any word the narration says) stay Inter: a brand face over a clean sans body is the usual pairing, and the
# captions keep the one face whose reading we have tested. All five cover the letters of the nine narration languages (en es fr de it pt nl pl fi): tests/test_brand_kit.py
# checks every glyph against the files; a video whose own words need a glyph the face lacks is drawn in Inter and says so (engine/brand.py `settle_font`).
FONTS: Dict[str, Dict[str, Any]] = {
    "inter": {"label": "Inter", "kind": "sans", "licence": "OFL-1.1", "bold": None},
    "playfair": {"label": "Playfair Display", "kind": "serif", "licence": "OFL-1.1", "bold": ("fonts", "PlayfairDisplay_700Bold.ttf")},
    "stix": {"label": "STIX", "kind": "serif", "licence": "STIX Font License (the copy that ships with matplotlib)", "bold": ("fonts", "STIXGeneralBol.ttf")},
    "mono": {"label": "DejaVu Sans Mono", "kind": "mono", "licence": "Bitstream Vera / DejaVu licence", "bold": ("fonts", "DejaVuSansMono-Bold.ttf")},
    "hand": {"label": "Patrick Hand", "kind": "hand", "licence": "OFL-1.1", "bold": ("whiteboard", "PatrickHand-Regular.ttf")},
}
FONT_IDS = tuple(FONTS)

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


class BrandError(ValueError):
    """An invalid brand profile; `field` names what was wrong (the API turns it into a 400 with a stable code)."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


# ----------------------------------------------------------------------------- the profile
def parse_colour(raw: Any) -> RGB:
    if not isinstance(raw, str) or not _HEX.match(raw.strip()):
        raise BrandError("colour", "'colour' must be a hex colour like #1A73E8")
    h = raw.strip()[1:]
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def hex_of(rgb: Sequence[float]) -> str:
    return "#" + "".join(f"{max(0, min(255, int(round(v)))):02x}" for v in rgb[:3])


def clean_line(raw: Any) -> str:
    """The closing card's line as it may be stored and drawn: plain text on ONE line. Control and format characters (also the invisible bidi overrides) are removed,
    whitespace collapsed; the text is data for the renderer, never markup."""
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise BrandError("line", "'line' must be text")
    s = unicodedata.normalize("NFC", raw)
    s = "".join(" " if ch.isspace() else ch for ch in s if ch.isspace() or unicodedata.category(ch)[0] != "C")
    s = " ".join(s.split())
    if len(s) > LINE_MAX:
        raise BrandError("line", f"'line' must be at most {LINE_MAX} characters")
    return s


def parse(raw: Any, *, strict: bool = True) -> Optional[Dict[str, Any]]:
    """A brand profile as stored and as it travels with a video: {colour "#rrggbb", font, closing_card, line, corner_logo}. Strict (the API): anything wrong raises BrandError
    and unknown keys are refused. Lenient (a stored profile, a plan, a timeline): a bad field falls back to its default; None when there is no usable colour."""
    if not isinstance(raw, dict):
        if strict:
            raise BrandError("brand", "the brand must be an object")
        return None
    if strict:
        extra = sorted(set(raw) - KEYS)
        if extra:
            raise BrandError("brand", "unknown field: " + ", ".join(map(str, extra[:5])))
    try:
        colour = hex_of(parse_colour(raw.get("colour")))
    except BrandError:
        if strict:
            raise
        return None
    font = raw.get("font", DEFAULT_FONT)
    if not isinstance(font, str) or font not in FONTS:
        if strict:
            raise BrandError("font", "'font' must be one of: " + ", ".join(FONT_IDS))
        font = DEFAULT_FONT
    out: Dict[str, Any] = {"colour": colour, "font": font}
    for key, default in (("closing_card", True), ("corner_logo", False)):
        v = raw.get(key, default)
        if not isinstance(v, bool):
            if strict:
                raise BrandError(key, f"'{key}' must be true or false")
            v = default
        out[key] = v
    try:
        out["line"] = clean_line(raw.get("line"))
    except BrandError:
        if strict:
            raise
        out["line"] = ""
    return out


# ----------------------------------------------------------------------------- contrast (WCAG 2.x, the same numbers as engine/text_contrast.py)
def _lin(v: float) -> float:
    c = float(v) / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def lum(rgb: Sequence[float]) -> float:
    return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])


def contrast(a: Sequence[float], b: Sequence[float]) -> float:
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def over(fg: Sequence[float], bg: Sequence[float]) -> RGB:
    """An RGBA colour laid over an opaque one."""
    a = (float(fg[3]) / 255.0) if len(fg) > 3 else 1.0
    return tuple(int(round(float(f) * a + float(b) * (1.0 - a))) for f, b in zip(fg[:3], bg[:3]))   # type: ignore[return-value]


def mix(a: Sequence[float], b: Sequence[float], t: float) -> RGB:
    return tuple(int(round((1.0 - t) * x + t * y)) for x, y in zip(a[:3], b[:3]))   # type: ignore[return-value]


def passes(colour: Sequence[float], constraints: Sequence[Tuple[Sequence[float], float]]) -> bool:
    return all(contrast(colour, bg) >= need for bg, need in constraints)


_STEPS = 200


def fit(colour: Sequence[float], constraints: Sequence[Tuple[Sequence[float], float]]) -> Tuple[Optional[RGB], bool]:
    """(the colour nearest to `colour` that reaches every (background, ratio) of `constraints`, whether it had to change). Same hue and saturation; only the lightness moves,
    by the smallest step that works (lighter and darker are both tried, the nearer wins). (None, True) when no lightness of this hue reaches them all."""
    base: RGB = tuple(int(round(float(v))) for v in colour[:3])   # type: ignore[assignment]
    if passes(base, constraints):
        return base, False
    h, l, s = colorsys.rgb_to_hls(*(v / 255.0 for v in base))
    for k in range(1, _STEPS + 1):
        for sign in (1, -1):
            l2 = l + sign * k / _STEPS
            if not 0.0 <= l2 <= 1.0:
                continue
            cand: RGB = tuple(int(round(v * 255.0)) for v in colorsys.hls_to_rgb(h, l2, s))   # type: ignore[assignment]
            if passes(cand, constraints):
                return cand, True
    return None, True


def on_colour(fill: Sequence[float]) -> RGB:
    """The ink of a numeral drawn on `fill`: white when it reads at 3:1 (as every theme's own accent is drawn), else whichever of white and the dark ink reads better."""
    if contrast(WHITE, fill) >= TARGET_LARGE:
        return WHITE
    return WHITE if contrast(WHITE, fill) >= contrast(INK, fill) else INK


def theme_colours(colour: Sequence[float], *, bg_top: Sequence[float], bg_bottom: Sequence[float], card: Sequence[float], text: Sequence[float], accent: Sequence[float],
                  accent2: Sequence[float], caption_bg: Sequence[float]) -> Dict[str, Any]:
    """What one theme draws from the brand colour: {accent, accent2, title, on_accent, notes}. `notes` lists every colour that could not be used as given
    ({"what", "from", "to", "reason"}): the delivery note "we adjusted your brand colour so it can be read".

      accent   lines, discs, dates: 3:1 against the background (top and bottom of its gradient) and against a card lying on it
      title    titles and headings: 4.5:1 against the same grounds (they are large, 3:1 would pass; a title is the one thing that must be read at a glance)
      accent2  the word being spoken in the captions, second colour of charts: a tint of the brand colour towards the theme's text colour, 3:1 against the backgrounds
               AND against the caption chip; when no tint can do both (a light theme with a dark chip leaves a narrow band) the theme's own colour stays
    """
    grounds = [tuple(bg_top[:3]), tuple(bg_bottom[:3]), over(card, bg_top), over(card, bg_bottom)]
    notes: List[Dict[str, Any]] = []
    base = tuple(int(v) for v in colour[:3])

    def settle(what: str, wanted: Sequence[float], constraints, fallback: Sequence[float]) -> RGB:
        got, changed = fit(wanted, constraints)
        if got is None:
            notes.append({"what": what, "from": hex_of(wanted), "to": hex_of(fallback), "reason": "no_readable_variant"})
            return tuple(int(v) for v in fallback[:3])   # type: ignore[return-value]
        if changed:
            notes.append({"what": what, "from": hex_of(wanted), "to": hex_of(got), "reason": "contrast"})
        return got

    acc = settle("accent", base, [(g, TARGET_LARGE) for g in grounds], accent)
    title = settle("title", base, [(g, TARGET_TEXT) for g in grounds], text)
    chip = over(caption_bg, bg_bottom)
    acc2 = settle("accent2", mix(base, text, 0.35), [(g, TARGET_LARGE) for g in grounds] + [(chip, TARGET_LARGE)], accent2)
    return {"accent": acc, "accent2": acc2, "title": title, "on_accent": on_colour(acc), "notes": notes}
