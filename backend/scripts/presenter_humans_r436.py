#!/usr/bin/env python3
"""R436: the modular flat-vector "corporate illustration" human system (docs/PRESENTER_CHARACTERS_R436.md).

ONE shared body rig (the registry contract of engine/vector_presenter.py: head, torso, upper/lower arm, upper/lower leg, two eye sets, three mouths, five gesture hands) and
swappable components: HEADS (face shape, ears, nose, brows), HAIR styles, FACIAL HAIR, GLASSES, OUTFITS (torso, sleeves, trousers, shoes) and PALETTES (skin, hair, eyes, clothes).
A character is a recipe in `CAST`; `build(cid, folder)` writes the same folder layout the other ten characters use (`manifest.json`, `presenter.json`, `meta.json`, SVG pieces), so
`vector_presenter.Presenter` loads it unchanged. Drawn here, as code: no model, no image, no download (USD 0). Deterministic: the same recipe gives the same bytes.

All geometry is in UNITS (the rig's own: the head is `HEAD_U` = 84 units, the torso 92, ...). SVG y is down. Pieces are written with a viewBox in units and a pixel size of 10 px per unit.
usage: presenter_humans_r436.py build [--only id] [--out DIR]     (default: engine/assets/vector_characters)
"""
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "lambdas", "engine", "assets", "vector_characters")
PX = 10.0                      # pixels per unit in the written manifest (the rig only uses the ratios)
HEAD_U, TORSO_U, UARM_U, LARM_U, ULEG_U, LLEG_U = 84.0, 92.0, 46.0, 54.0, 56.0, 60.0   # a head of 84 units (the old cast: 100): a less childish, 3.2-heads figure; the rest is the rig's
HEAD_W = 88.0
CX = HEAD_W / 2


# ----------------------------------------------------------------------------- small svg helpers
def f(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def pts(points: Sequence[Tuple[float, float]]) -> str:
    return " ".join(f"{f(x)},{f(y)}" for x, y in points)


def smooth(points: Sequence[Tuple[float, float]], closed: bool = True, k: float = 0.5) -> str:
    """A smooth path through the points (Catmull-Rom as cubic Beziers)."""
    n = len(points)
    P = list(points)
    d = f"M{f(P[0][0])},{f(P[0][1])}"
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0, p1, p2, p3 = P[(i - 1) % n] if (closed or i > 0) else P[i], P[i], P[(i + 1) % n], P[(i + 2) % n] if (closed or i + 2 < n) else P[(i + 1) % n]
        c1 = (p1[0] + (p2[0] - p0[0]) * k / 3 * 1.0, p1[1] + (p2[1] - p0[1]) * k / 3 * 1.0)
        c2 = (p2[0] - (p3[0] - p1[0]) * k / 3 * 1.0, p2[1] - (p3[1] - p1[1]) * k / 3 * 1.0)
        d += f"C{f(c1[0])},{f(c1[1])} {f(c2[0])},{f(c2[1])} {f(p2[0])},{f(p2[1])}"
    return d + ("Z" if closed else "")


def mirror(half: Sequence[Tuple[float, float]], cx: float) -> List[Tuple[float, float]]:
    """A closed outline from its right half (dx from the centre line, y), listed top to bottom, the first and last ON the centre line."""
    right = [(cx + dx, y) for dx, y in half]
    left = [(cx - dx, y) for dx, y in reversed(half[1:-1])]
    return right + left


def svg(w: float, h: float, body: str, defs: str = "") -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(w * PX)}" height="{f(h * PX)}" viewBox="0 0 {f(w)} {f(h)}">'
            f"{('<defs>' + defs + '</defs>') if defs else ''}{body}</svg>")


def mix(a: str, b: str, t: float) -> str:
    A = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    B = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(A[i] * (1 - t) + B[i] * t):02x}" for i in range(3))


def circle(x: float, y: float, r: float, fill: str, extra: str = "") -> str:
    return f'<circle cx="{f(x)}" cy="{f(y)}" r="{f(r)}" fill="{fill}" {extra}/>'


def ellipse(x: float, y: float, rx: float, ry: float, fill: str, extra: str = "") -> str:
    return f'<ellipse cx="{f(x)}" cy="{f(y)}" rx="{f(rx)}" ry="{f(ry)}" fill="{fill}" {extra}/>'


def path(d: str, fill: str = "none", stroke: str = "", sw: float = 0.0, extra: str = "") -> str:
    st = f' stroke="{stroke}" stroke-width="{f(sw)}" stroke-linecap="round" stroke-linejoin="round"' if stroke else ""
    return f'<path d="{d}" fill="{fill}"{st} {extra}/>'


def poly(points: Sequence[Tuple[float, float]], fill: str, extra: str = "") -> str:
    return f'<polygon points="{pts(points)}" fill="{fill}" {extra}/>'


def rrect(x: float, y: float, w: float, h: float, r: float, fill: str, extra: str = "") -> str:
    return f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" rx="{f(r)}" fill="{fill}" {extra}/>'


# ----------------------------------------------------------------------------- palettes
# R436b: THE FEATURE-CONTRAST RULE. The mouth, the nose and the brows are drawn from colours DERIVED from the skin colour, with a guaranteed minimum distance from it, so no skin tone (the five
# today and any future one) can lose its mouth or nose. Distances: CIELAB (CIE76) delta E and the WCAG luminance ratio (L1 + 0.05) / (L2 + 0.05). The derived colour is the first step on a straight
# mix from the skin towards a target tone that meets both; a margin over the tested floors keeps them true after anti-aliasing at a head of 60 px.
MIN_STROKE_U = 2.8                 # the thinnest drawn feature (a line or the gap between the lips), in units: 2 px when the head is 60 px tall (60 / 84 px per unit), more on a bigger head
LIP_DE, LIP_RATIO = 32.0, 3.1      # the lips against the skin: delta E and luminance ratio (the tests assert 30 and 3.0 on the rendered pixels)
PART_DE = 25.0                     # the gap between the closed lips against the lips: a crease, not a black hole (a dark gap this thick would read as an open mouth)
NOSE_SH_DE, NOSE_WING_DE, NOSTRIL_DE, NOSE_HI_DE = 21.0, 28.0, 48.0, 16.0   # the nose side shadow, the nose wings, the nostrils (darkest) and the tip highlight against the skin; deep skin cannot go further than the darkest tone (the tests assert 18, 24, 28 and 14)
BROW_DE = 30.0                     # the brows against the skin (the test asserts 25)
LIP_DARK, LIP_LIGHT = "#46121a", "#ffc2b6"      # where the lips go from the skin: a deep warm red for skin that is light enough to be outlined by it, else a lighter rose (a darker lip can never reach 3:1 on deep skin)
DARK_WARM, NEAR_BLACK, LIGHT_NOSE = "#3a1812", "#2a0d10", "#d9a38c"
FLOOR_NOSE_SH, FLOOR_NOSE_WING, FLOOR_NOSTRIL, FLOOR_NOSE_HI, FLOOR_BROW = 18.0, 24.0, 28.0, 14.0, 25.0     # what the tests assert on the rendered pixels (the targets above leave a margin)


def _lab(c: str) -> Tuple[float, float, float]:
    r = [int(c[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    r = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in r]
    x, y, z = (0.4124 * r[0] + 0.3576 * r[1] + 0.1805 * r[2]) / 0.95047, 0.2126 * r[0] + 0.7152 * r[1] + 0.0722 * r[2], (0.0193 * r[0] + 0.1192 * r[1] + 0.9505 * r[2]) / 1.08883
    g = [v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116 for v in (x, y, z)]
    return 116 * g[1] - 16, 500 * (g[0] - g[1]), 200 * (g[1] - g[2])


def delta_e(a: str, b: str) -> float:
    return math.dist(_lab(a), _lab(b))


def luminance(c: str) -> float:
    r = [int(c[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    r = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in r]
    return 0.2126 * r[0] + 0.7152 * r[1] + 0.0722 * r[2]


def lum_ratio(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def contrast_from(base: str, towards: str, min_de: float, min_ratio: float = 1.0, t_max: float = 1.0) -> Optional[str]:
    """The colour on the straight mix from `base` towards `towards` that first meets both minimums (None if even `t_max` does not)."""
    for i in range(0, 101):
        t = i / 100.0 * t_max
        c = mix(base, towards, t)
        if delta_e(c, base) >= min_de and lum_ratio(c, base) >= min_ratio:
            return c
    return None


def strong(base: str, dark: str, light: str, want: float, floor: float, ratio: float = 1.0) -> str:
    """A colour `want` delta E from `base`: darker when the darkest tone `dark` can get at least `floor` away (the usual case), else a lighter one (skin so deep that nothing darker shows)."""
    c = contrast_from(base, dark, want, ratio)
    if c:
        return c
    if delta_e(dark, base) >= floor and lum_ratio(dark, base) >= ratio:
        return dark
    return contrast_from(base, light, want, ratio) or light


# R436c: THE CHROMA LIP. The owner on the contrast face (Amara): "the lips look a bit too white". The R436b lip was the lightest tone that reached 3:1 on deep skin: a pale pink (L* 69, C* 25), which reads as white.
# A lip is a COLOURED feature, so it is now found on a fixed warm hue at a fixed real chroma and only its lightness moves, as little as needed: the lip is the first lightness (from the skin's own, going lighter on
# deep skin and darker on light skin) that stands LIP_DE_C off the skin in CIELAB and LIP_RATIO_C in WCAG luminance. 2.2:1 and delta E 26 is lower than the 3:1 of R436b: the legibility that gives up is paid back by
# the darker lip line (the gap between the lips, PART_DE_C from the lips), a darker rim under the lower lip and above the upper lip (LIP_EDGE_DL lower in lightness), the cupid's bow and a same-hue highlight.
LIP_CHROMA_MIN = 30.0                          # the floor the tests assert on every lip colour (the rule aims at the chroma of its hue below and only gives up chroma to stay inside the sRGB gamut)
LIP_DE_C, LIP_RATIO_C = 26.0, 2.2
PART_DE_C = 34.0                               # the lip line against the lips (R436b: 25)
LIP_EDGE_DL = 13.0
LIP_HUES = {"rose": (22.0, 46.0), "coral": (36.0, 50.0), "terracotta": (44.0, 44.0), "raspberry": (8.0, 44.0)}      # name: (CIELAB hue angle, chroma). Skin is hue 45 to 60: every lip is a red-er hue than skin, except terracotta
LIP_DEFAULT = "coral"


def lch_hex(L: float, C: float, h: float) -> Optional[str]:
    """CIELAB (D65) lightness, chroma and hue angle to an sRGB hex, None when the colour is outside the sRGB gamut."""
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    fy = (L + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200
    inv = lambda t: t ** 3 if t ** 3 > 0.008856 else (t - 16 / 116) / 7.787
    x, y, z = inv(fx) * 0.95047, inv(fy), inv(fz) * 1.08883
    lin = (3.2406 * x - 1.5372 * y - 0.4986 * z, -0.9689 * x + 1.8758 * y + 0.0415 * z, 0.0557 * x - 0.2040 * y + 1.0570 * z)
    out = []
    for v in lin:
        if v < -0.002 or v > 1.002:
            return None
        v = min(1.0, max(0.0, v))
        out.append(round(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)))
    return "#%02x%02x%02x" % tuple(out)


def lch_of(c: str) -> Tuple[float, float, float]:
    L, a, b = _lab(c)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def chroma_lip(skin: str, hue: float, chroma: float, min_de: float = LIP_DE_C, min_ratio: float = LIP_RATIO_C) -> Optional[Tuple[str, float, float]]:
    """(hex, lightness, chroma) of the lip of this hue closest in lightness to the skin that meets both minimums, or None. Lighter than the skin first for skin under L* 55, else darker first."""
    L0 = _lab(skin)[0]
    for sg in ((1, -1) if L0 < 55 else (-1, 1)):       # natural lips are lighter than mid-deep skin and deeper than light skin: the preferred direction is searched whole before the other one is tried
        d = 6.0
        while d <= 70.0:
            L = L0 + sg * d
            if 4.0 <= L <= 96.0:
                C = chroma
                while C >= LIP_CHROMA_MIN:
                    c = lch_hex(L, C, hue)
                    if c:
                        if delta_e(c, skin) >= min_de and lum_ratio(c, skin) >= min_ratio:
                            return c, L, C
                        break
                    C -= 1.0
            d += 0.5
    return None


def lip_colors(skin: str, kind: str = LIP_DEFAULT) -> Optional[Dict[str, str]]:
    r = chroma_lip(skin, *LIP_HUES[kind])
    if not r:
        return None
    lip, L, C = r
    h = LIP_HUES[kind][0]
    part = contrast_from(lip, NEAR_BLACK, PART_DE_C) or NEAR_BLACK
    hi = lch_hex(min(96.0, L + 7.0), C * 0.92, h) or mix(lip, "#ffe3d6", 0.25)
    edge = lch_hex(max(4.0, L - LIP_EDGE_DL), C * 0.9, h) or mix(lip, NEAR_BLACK, 0.3)
    return {"lip": lip, "lip_hi": hi, "lip_edge": edge, "part": part}


def feature_colors(skin: str, lip_kind: str = LIP_DEFAULT) -> Dict[str, str]:
    """Mouth, nose and brow colours derived from the skin colour (see the rule above). Pure and deterministic; the five characters and any future skin tone (very light to very deep) meet the floors."""
    lc = lip_colors(skin, lip_kind)
    if lc is None:                                      # no chroma lip fits (never for a human skin tone; the tests sweep them): the R436b derived lip
        dark = contrast_from(skin, LIP_DARK, LIP_DE, LIP_RATIO)
        lip = dark or contrast_from(skin, LIP_LIGHT, LIP_DE, LIP_RATIO) or LIP_LIGHT
        lc = {"lip": lip, "lip_hi": mix(lip, "#ffffff", 0.30), "lip_edge": mix(lip, NEAR_BLACK, 0.3), "part": contrast_from(lip, NEAR_BLACK, PART_DE) or NEAR_BLACK}
    return {**lc,
            "nose_sh": strong(skin, DARK_WARM, LIGHT_NOSE, NOSE_SH_DE, FLOOR_NOSE_SH),
            "nose_wing": strong(skin, DARK_WARM, LIGHT_NOSE, NOSE_WING_DE, FLOOR_NOSE_WING),
            "nostril": strong(skin, NEAR_BLACK, LIGHT_NOSE, NOSTRIL_DE, FLOOR_NOSTRIL),
            "nose_hi": strong(skin, "#fff6ea", "#2a0d10", NOSE_HI_DE, FLOOR_NOSE_HI)}


def brow_color(skin: str, wanted: str) -> str:
    """The brow colour of the recipe, moved (darker, or lighter for skin so deep that nothing darker shows) only as far as needed to stand BROW_DE off the skin."""
    if delta_e(wanted, skin) >= BROW_DE:
        return wanted
    for towards in ("#141010", "#e6ddd2"):
        for i in range(1, 101):
            c = mix(wanted, towards, i / 100.0)
            if delta_e(c, skin) >= BROW_DE:
                return c
    return "#e6ddd2"


def skin_palette(base: str, warm: str = "#c46a4a", style: str = "contrast", lip_kind: str = LIP_DEFAULT) -> Dict[str, str]:
    P = {"skin": base, "skin_sh": mix(base, "#5a2f25", 0.22), "skin_deep": mix(base, "#4a2018", 0.38), "blush": mix(base, warm, 0.42), "skin_hi": mix(base, "#ffffff", 0.14)}
    if style == "classic":
        P["lip"] = mix(base, "#8c3a3a", 0.5)                      # the original lip colour (a soft warm line), unchanged since R436
    else:
        P.update(feature_colors(base, lip_kind))
    return P


def hair_palette(base: str, hi: Optional[str] = None) -> Dict[str, str]:
    return {"hair": base, "hair_hi": hi or mix(base, "#ffffff", 0.22), "hair_sh": mix(base, "#000000", 0.28)}


# ----------------------------------------------------------------------------- the face (head + eyes + mouths)
# Face shapes: half outlines (dx from the centre line, y) from the crown to the chin, in head units (the head canvas is 88 x 84, the chin at y 82).
FACES: Dict[str, List[Tuple[float, float]]] = {
    "oval":   [(0, 9.5), (13, 11.5), (21, 20), (24.8, 34), (25.3, 48), (23.4, 62), (17.5, 73), (9, 80), (0, 82)],
    "soft":   [(0, 10), (14, 12), (22, 21), (25.8, 35), (26.3, 49), (24.2, 62), (18.5, 73), (10, 80), (0, 82)],
    "square": [(0, 9), (14, 10.5), (22.5, 19), (26, 33), (26.5, 49), (25, 63), (20, 74), (11.5, 80.6), (0, 82)],
    "long":   [(0, 7), (13, 9.5), (21, 18), (24.4, 33), (25, 49), (23, 63), (17.5, 74), (9.5, 80.5), (0, 82)],
}
EYE_Y, MOUTH_Y, NOSE_Y = 46.5, 69.0, 58.0           # the `contrast` face (R436b); the `classic` face has its mouth a little higher and a sprite 14 units tall:
CLASSIC_MOUTH_Y, CLASSIC_MOUTH_H = 68.0, 14.0
FACE_STYLES = ("classic", "contrast")


def face_outline(shape: str) -> str:
    return smooth(mirror(FACES[shape], CX))


def eyes_svg(P: Dict[str, str], opened: bool, lashes: bool, tired: float = 0.0, w: float = 40.0, h: float = 14.0) -> str:
    """Both eyes in one sprite (centred): an almond eye with a dark iris under the upper lid, a catch light; closed = a lid curve. `lashes`: a slightly heavier upper lid with a flick."""
    cx, cy, sp = w / 2, h / 2, 12.6
    out = []
    for side in (-1, 1):
        ex = cx + side * sp
        if opened:
            top = cy - 3.9 + tired
            out.append(path(f"M{f(ex - 5.6)},{f(cy + 0.4)}C{f(ex - 3.5)},{f(top)} {f(ex + 3.5)},{f(top)} {f(ex + 5.6)},{f(cy + 0.4)}C{f(ex + 3.4)},{f(cy + 3.6)} {f(ex - 3.4)},{f(cy + 3.6)} {f(ex - 5.6)},{f(cy + 0.4)}Z", "#fbf8f4"))
            out.append(f'<clipPath id="e{side}"><path d="M{f(ex - 5.6)},{f(cy + 0.4)}C{f(ex - 3.5)},{f(top)} {f(ex + 3.5)},{f(top)} {f(ex + 5.6)},{f(cy + 0.4)}C{f(ex + 3.4)},{f(cy + 3.6)} {f(ex - 3.4)},{f(cy + 3.6)} {f(ex - 5.6)},{f(cy + 0.4)}Z"/></clipPath>')
            out.append(f'<g clip-path="url(#e{side})">' + circle(ex, cy + 0.2, 3.15, P["iris"]) + circle(ex, cy + 0.2, 1.55, "#1d1a1c") + circle(ex + 1.1, cy - 1.0, 0.8, "#ffffff") + "</g>")
            lw = 1.35 if lashes else 1.0
            out.append(path(f"M{f(ex - 6.0)},{f(cy + 0.9)}C{f(ex - 3.7)},{f(top - 0.3)} {f(ex + 3.7)},{f(top - 0.3)} {f(ex + 6.0)},{f(cy + 0.9)}", stroke=P["lid"], sw=lw))
            if lashes:
                out.append(path(f"M{f(ex + side * 5.7)},{f(cy + 0.8)}L{f(ex + side * 7.3)},{f(cy - 0.9)}", stroke=P["lid"], sw=0.95))
            out.append(path(f"M{f(ex - 4.6)},{f(cy + 3.5)}Q{f(ex)},{f(cy + 4.9)} {f(ex + 4.6)},{f(cy + 3.5)}", stroke=P["skin_sh"], sw=0.55, extra='opacity="0.8"'))
        else:
            out.append(path(f"M{f(ex - 5.6)},{f(cy + 0.8)}Q{f(ex)},{f(cy + 3.9)} {f(ex + 5.6)},{f(cy + 0.8)}", stroke=P["lid"], sw=1.35))
            if lashes:
                out.append(path(f"M{f(ex + side * 5.4)},{f(cy + 1.0)}L{f(ex + side * 7.0)},{f(cy + 2.1)}", stroke=P["lid"], sw=0.95))
    return svg(w, h, "".join(out))


def _bow(cx: float, ya: float, hw: float, peak: float, dip: float) -> str:
    """The top edge of an upper lip from the left corner to the right one (a cupid's bow: two peaks and a dip on the centre line); continues a path that is at (cx - hw, ya)."""
    return (f"C{f(cx - hw + 1.6)},{f(ya - 0.2)} {f(cx - 4.8)},{f(peak + 0.1)} {f(cx - 2.4)},{f(peak)}C{f(cx - 1.4)},{f(peak)} {f(cx - 0.9)},{f(dip)} {f(cx)},{f(dip)}"
            f"C{f(cx + 0.9)},{f(dip)} {f(cx + 1.4)},{f(peak)} {f(cx + 2.4)},{f(peak)}C{f(cx + 4.8)},{f(peak + 0.1)} {f(cx + hw - 1.6)},{f(ya - 0.2)} {f(cx + hw)},{f(ya)}")


def _chin(cx: float, ya: float, hw: float, low: float) -> str:
    """The bottom edge of a lower lip from the right corner round to the left one; continues a path that is at (cx + hw, ya)."""
    k = ya + (low - ya) * 0.55
    return f"C{f(cx + hw - 0.6)},{f(k)} {f(cx + 4.4)},{f(low)} {f(cx)},{f(low)}C{f(cx - 4.4)},{f(low)} {f(cx - hw + 0.6)},{f(k)} {f(cx - hw)},{f(ya)}"


def mouth_svg_contrast(P: Dict[str, str], kind: str, smile: float = 1.0, w: float = 24.0, h: float = 18.0) -> str:
    """closed = a closed smile; half = lips a little apart (teeth line); wide = open (teeth and tongue). Centred in the sprite.
    R436b: the lips are FILLED shapes (an upper lip with a cupid's bow, a fuller lower lip with a small highlight) in the derived lip colour (feature_colors: delta E and luminance ratio from the skin guaranteed);
    the gap between them is a dark lens at least MIN_STROKE_U thick, no hairline; every part of the mouth is at least MIN_STROKE_U (2.8 units = 2 px at a head of 60 px) thick."""
    cx, cy = w / 2, h / 2
    lip, hi, part, inside, tongue = P["lip"], P["lip_hi"], P["part"], "#3a1a1c", "#c25b5e"
    edge = P["lip_edge"]
    up, down = 'transform="translate(0 -0.8)"', 'transform="translate(0 0.9)"'      # R436c: a darker rim above the upper lip and under the lower one (drawn first, the lips cover all but the rim)
    k = MIN_STROKE_U
    if kind == "closed":
        hw, ya = 7.4, cy - 0.6
        d = 0.8 + 1.4 * smile                     # how far the gap sags in the middle: the smile
        ctrl = ya + 2 * d                         # a quadratic's middle is half way to its control point
        mid = ya + d
        gap = f"Q{f(cx)},{f(ctrl)} "
        upper = f"M{f(cx - hw)},{f(ya)}" + _bow(cx, ya, hw, mid - 4.0, mid - 3.0) + gap + f"{f(cx - hw)},{f(ya)}Z"
        lower = f"M{f(cx - hw)},{f(ya)}" + gap + f"{f(cx + hw)},{f(ya)}" + _chin(cx, ya, hw, mid + 3.4) + "Z"
        lens = f"M{f(cx - hw)},{f(ya)}Q{f(cx)},{f(ctrl - k)} {f(cx + hw)},{f(ya)}Q{f(cx)},{f(ctrl + k)} {f(cx - hw)},{f(ya)}Z"
        out = path(upper, edge, extra=up) + path(lower, edge, extra=down) + path(upper, lip) + path(lower, lip) + ellipse(cx - 0.4, mid + 2.5, 2.4, 0.7, hi) + path(lens, part)
        return svg(w, h, out)
    if kind == "half":
        hw, ty, by = 7.0, cy - 1.0, cy + 4.4
        ctrl_top = ty + 1.4 + 0.4 * smile
        top_mid = (ty + ctrl_top) / 2
        inner = f"M{f(cx - hw)},{f(ty)}Q{f(cx)},{f(ctrl_top)} {f(cx + hw)},{f(ty)}C{f(cx + hw - 0.4)},{f(by - 1.2)} {f(cx + 3.8)},{f(by)} {f(cx)},{f(by)}C{f(cx - 3.8)},{f(by)} {f(cx - hw + 0.4)},{f(by - 1.2)} {f(cx - hw)},{f(ty)}Z"
        ow = hw + 0.9
        outer = f"M{f(cx - ow)},{f(ty + 0.3)}" + _bow(cx, ty + 0.3, ow, top_mid - 4.0, top_mid - 3.0) + _chin(cx, ty + 0.3, ow, by + 3.4) + "Z"
        out = path(outer, edge, extra=up) + path(outer, edge, extra=down) + path(outer, lip) + path(inner, inside)
        out += f'<clipPath id="m"><path d="{inner}"/></clipPath><g clip-path="url(#m)">' + rrect(cx - 6.6, ty - 0.2, 13.2, 2.1, 0.8, "#fbf8f4") + ellipse(cx, by + 0.4, 4.2, 1.9, tongue) + "</g>"
        out += ellipse(cx - 0.4, by + 1.6, 2.6, 0.7, hi)
        return svg(w, h, out)
    hw, ty, by = 7.8, cy - 1.8, cy + 4.4
    ctrl_top = ty + 1.8 + 0.4 * smile
    top_mid = (ty + ctrl_top) / 2
    inner = f"M{f(cx - hw)},{f(ty)}Q{f(cx)},{f(ctrl_top)} {f(cx + hw)},{f(ty)}C{f(cx + hw + 0.2)},{f(by - 1.4)} {f(cx + 4.5)},{f(by + 1.2)} {f(cx)},{f(by + 1.2)}C{f(cx - 4.5)},{f(by + 1.2)} {f(cx - hw - 0.2)},{f(by - 1.4)} {f(cx - hw)},{f(ty)}Z"
    ow = hw + 0.7
    outer = f"M{f(cx - ow)},{f(ty + 0.3)}" + _bow(cx, ty + 0.3, ow, top_mid - 4.0, top_mid - 3.0) + _chin(cx, ty + 0.3, ow, by + 1.2 + 3.4) + "Z"
    out = path(outer, edge, extra=up) + path(outer, edge, extra=down) + path(outer, lip) + path(inner, inside)
    out += f'<clipPath id="m"><path d="{inner}"/></clipPath><g clip-path="url(#m)">' + rrect(cx - 7.6, ty - 0.3, 15.2, 2.7, 1.0, "#fbf8f4") + ellipse(cx, by + 1.0, 5.2, 2.7, tongue) + "</g>"
    out += ellipse(cx - 0.4, by + 2.8, 2.8, 0.7, hi)
    return svg(w, h, out)


def mouth_svg_classic(P: Dict[str, str], kind: str, smile: float = 1.0, w: float = 24.0, h: float = 14.0) -> str:
    """R436c: the ORIGINAL (pre-R436b) mouth, kept byte for byte for the `classic` face style. closed = a warm closed smile; half = lips a little apart (teeth line); wide = open (teeth and tongue). Centred in the sprite."""
    cx, cy = w / 2, h / 2
    lip, dark, tongue = P["lip"], "#3a1a1c", "#c25b5e"
    s = 1.9 * smile
    if kind == "closed":
        out = path(f"M{f(cx - 7)},{f(cy - 0.6)}Q{f(cx)},{f(cy + 1.6 + s)} {f(cx + 7)},{f(cy - 0.6)}", stroke=mix(lip, "#3a1a1c", 0.45), sw=1.15)
        out += path(f"M{f(cx - 4.2)},{f(cy + 1.4 + s * 0.5)}Q{f(cx)},{f(cy + 3.6 + s * 0.4)} {f(cx + 4.2)},{f(cy + 1.4 + s * 0.5)}", stroke=lip, sw=1.7, extra='opacity="0.7"')
        out += path(f"M{f(cx - 7)},{f(cy - 0.6)}Q{f(cx - 7.7)},{f(cy - 1.1)} {f(cx - 8.1)},{f(cy - 1.6 - 0.4 * smile)}", stroke=P["skin_sh"], sw=0.7)
        out += path(f"M{f(cx + 7)},{f(cy - 0.6)}Q{f(cx + 7.7)},{f(cy - 1.1)} {f(cx + 8.1)},{f(cy - 1.6 - 0.4 * smile)}", stroke=P["skin_sh"], sw=0.7)
        return svg(w, h, out)
    if kind == "half":
        top, bot = cy - 1.2, cy + 3.2
        mouth = f"M{f(cx - 7.2)},{f(top)}Q{f(cx)},{f(top + 1.6 + s * 0.4)} {f(cx + 7.2)},{f(top)}Q{f(cx + 6.2)},{f(bot + 0.8)} {f(cx)},{f(bot + 1.3)}Q{f(cx - 6.2)},{f(bot + 0.8)} {f(cx - 7.2)},{f(top)}Z"
        out = path(mouth, dark)
        out += f'<clipPath id="m"><path d="{mouth}"/></clipPath><g clip-path="url(#m)">' + rrect(cx - 6.6, top - 0.2, 13.2, 2.1, 0.8, "#fbf8f4") + ellipse(cx, bot + 1.2, 4.2, 1.7, tongue) + "</g>"
        out += path(f"M{f(cx - 7.2)},{f(top)}Q{f(cx)},{f(top + 1.6 + s * 0.4)} {f(cx + 7.2)},{f(top)}", stroke=mix(lip, "#3a1a1c", 0.35), sw=1.1)
        out += path(f"M{f(cx - 5.2)},{f(bot + 1.6)}Q{f(cx)},{f(bot + 3.3)} {f(cx + 5.2)},{f(bot + 1.6)}", stroke=lip, sw=1.4, extra='opacity="0.7"')
        return svg(w, h, out)
    top, bot = cy - 2.2, cy + 4.6
    mouth = f"M{f(cx - 7.8)},{f(top)}Q{f(cx)},{f(top + 1.8 + s * 0.4)} {f(cx + 7.8)},{f(top)}C{f(cx + 8.0)},{f(bot - 1.0)} {f(cx + 4.5)},{f(bot + 1.6)} {f(cx)},{f(bot + 1.6)}C{f(cx - 4.5)},{f(bot + 1.6)} {f(cx - 8.0)},{f(bot - 1.0)} {f(cx - 7.8)},{f(top)}Z"
    out = path(mouth, dark)
    out += f'<clipPath id="m"><path d="{mouth}"/></clipPath><g clip-path="url(#m)">' + rrect(cx - 7.6, top - 0.3, 15.2, 2.7, 1.0, "#fbf8f4") + ellipse(cx, bot + 1.2, 5.2, 2.7, tongue) + "</g>"
    out += path(f"M{f(cx - 7.8)},{f(top)}Q{f(cx)},{f(top + 1.8 + s * 0.4)} {f(cx + 7.8)},{f(top)}", stroke=mix(lip, "#3a1a1c", 0.35), sw=1.2)
    out += path(f"M{f(cx - 5.4)},{f(bot + 2.4)}Q{f(cx)},{f(bot + 4.1)} {f(cx + 5.4)},{f(bot + 2.4)}", stroke=lip, sw=1.5, extra='opacity="0.7"')
    return svg(w, h, out)


def mouth_svg(P: Dict[str, str], kind: str, smile: float = 1.0, w: float = 24.0, h: Optional[float] = None) -> str:
    """The mouth of the character's face style (P["face_style"]: `classic` or `contrast`, see face_geometry)."""
    if P.get("face_style", "classic") == "classic":
        return mouth_svg_classic(P, kind, smile, w, CLASSIC_MOUTH_H if h is None else h)
    return mouth_svg_contrast(P, kind, smile, w, MOUTH_H if h is None else h)


# ----------------------------------------------------------------------------- hair: a BLOB (the whole mass, behind the face and ears) and a HAIRLINE (the front layer is the blob clipped to what lies above it)
def smooth_cont(points: Sequence[Tuple[float, float]], k: float = 0.5) -> str:
    """The curve segments of an open smooth path through the points WITHOUT the leading move (to continue a path)."""
    P = list(points)
    n = len(P)
    d = ""
    for i in range(n - 1):
        p0, p1, p2, p3 = P[max(i - 1, 0)], P[i], P[i + 1], P[min(i + 2, n - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) * k / 3, p1[1] + (p2[1] - p0[1]) * k / 3)
        c2 = (p2[0] - (p3[0] - p1[0]) * k / 3, p2[1] - (p3[1] - p1[1]) * k / 3)
        d += f"C{f(c1[0])},{f(c1[1])} {f(c2[0])},{f(c2[1])} {f(p2[0])},{f(p2[1])}"
    return d


def above(line: Sequence[Tuple[float, float]]) -> str:
    """The region above a hairline given left to right in absolute x (the frame is wider than the head)."""
    L = list(line)
    rev = list(reversed(L))
    return f"M-5,-5L{f(HEAD_W + 5)},-5L{f(HEAD_W + 5)},{f(rev[0][1])}L{f(rev[0][0])},{f(rev[0][1])}" + smooth_cont(rev) + f"L-5,{f(L[0][1])}Z"


def abs_line(half: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """A symmetric hairline from its right half (dx from the centre, y), the first on the centre line."""
    r = [(CX + dx, y) for dx, y in half]
    return [(2 * CX - x, y) for x, y in reversed(r[1:])] + r


def blob_path(half: Sequence[Tuple[float, float]]) -> str:
    return smooth(mirror(half, CX))


def hair_layers(P: Dict[str, str], blob: str, line: Sequence[Tuple[float, float]], details: str = "", behind: str = "") -> Tuple[str, str]:
    back = behind + path(blob, P["hair"])
    front = f'<clipPath id="hl"><path d="{above(line)}"/></clipPath><g clip-path="url(#hl)">' + path(blob, P["hair"]) + details + "</g>"
    return back, front


def hair_puff(P: Dict[str, str], face: str) -> Tuple[str, str]:
    """Short natural curls: a rounded cloud above and around the face, a soft hairline."""
    sh, hi = P["hair_sh"], P["hair_hi"]
    blob = blob_path([(0, 2.6), (11, 3.0), (20, 6.2), (27.5, 12.5), (32.5, 21), (34.2, 29), (33, 37), (30, 43.5), (18, 46), (0, 46)])
    line = abs_line([(0, 21.5), (8, 22), (15, 24.3), (21, 28.5), (25, 34), (26.8, 41), (27.2, 48)])
    det = "".join(path(f"M{f(CX + sd * a)},{f(b)}q{f(sd * 2.6)},{f(-2.4)} {f(sd * 5.2)},{f(-0.6)}", stroke=sh, sw=0.9, extra='opacity="0.45"') for sd in (-1, 1) for a, b in ((8, 11), (18, 8.5), (24, 17), (14, 15.5), (29.5, 27)))
    det += "".join(path(f"M{f(CX + sd * a)},{f(b)}q{f(sd * 2.2)},{f(-1.8)} {f(sd * 4.4)},{f(-0.4)}", stroke=hi, sw=0.9, extra='opacity="0.5"') for sd in (-1, 1) for a, b in ((4, 8), (13, 10.5), (21, 20)))
    return hair_layers(P, blob, line, det)


def hair_bob(P: Dict[str, str], face: str) -> Tuple[str, str]:
    """A chin-length bob with a side parting, tucked behind the ears' front edge."""
    sh, hi = P["hair_sh"], P["hair_hi"]
    blob = blob_path([(0, 3.8), (13, 4.4), (23.5, 8.8), (30, 17), (33, 28), (34, 42), (34, 56), (33.2, 68), (30.5, 75), (25, 77), (0, 70)])
    part = CX - 11
    line = [(CX - 26.8, 52), (CX - 26, 38), (CX - 21, 27), (CX - 15, 19.5), (part, 15), (CX - 6, 18.5), (CX + 3, 22.5), (CX + 13, 26), (CX + 21, 32), (CX + 25.8, 40), (CX + 26.8, 52)]
    det = path(f"M{f(part)},{f(15)}C{f(part - 0.5)},{f(11)} {f(part)},{f(8)} {f(part + 1)},{f(4.5)}", stroke=sh, sw=1.0, extra='opacity="0.5"')
    det += path(f"M{f(CX + 21)},{f(8)}C{f(CX + 28)},{f(18)} {f(CX + 30)},{f(34)} {f(CX + 30)},{f(54)}", stroke=hi, sw=1.3, extra='opacity="0.55"')
    det += path(f"M{f(CX - 21)},{f(9)}C{f(CX - 27)},{f(18)} {f(CX - 30)},{f(34)} {f(CX - 30)},{f(54)}", stroke=hi, sw=1.1, extra='opacity="0.4"')
    back, front = hair_layers(P, blob, line, det)
    front += path(f"M{f(CX + 27)},{f(56)}C{f(CX + 29)},{f(64)} {f(CX + 29.5)},{f(70)} {f(CX + 27.5)},{f(74.5)}", stroke=sh, sw=1.3, extra='opacity="0.35"')
    front += path(f"M{f(CX - 27)},{f(56)}C{f(CX - 29)},{f(64)} {f(CX - 29.5)},{f(70)} {f(CX - 27.5)},{f(74.5)}", stroke=sh, sw=1.3, extra='opacity="0.35"')
    return back, front


def hair_short_part(P: Dict[str, str], face: str, temples: Optional[str] = None) -> Tuple[str, str]:
    """A neat short cut with a side part; `temples` is the colour at the sides (grey)."""
    sh, hi = P["hair_sh"], P["hair_hi"]
    blob = blob_path([(0, 5.4), (12, 5.9), (21, 9.6), (27.2, 16.8), (30.2, 26), (30, 35), (28.2, 42), (26.5, 46), (16, 46.5), (0, 45)])
    part = CX - 9
    line = [(CX - 27.4, 46), (CX - 26.6, 34), (CX - 22.5, 26.5), (CX - 15.5, 22), (part, 20), (CX - 2, 22), (CX + 8, 24), (CX + 18, 27), (CX + 24.5, 33), (CX + 27, 46)]
    det = path(f"M{f(part)},{f(20)}C{f(part + 1)},{f(15)} {f(part + 1)},{f(11)} {f(part + 3)},{f(7)}", stroke=sh, sw=0.9, extra='opacity="0.5"')
    det += path(f"M{f(part + 3)},{f(12)}C{f(part + 10)},{f(9)} {f(CX + 16)},{f(10.5)} {f(CX + 24)},{f(17)}", stroke=hi, sw=1.4, extra='opacity="0.55"')
    if temples and temples != P["hair"]:
        det += f'<clipPath id="bl"><path d="{blob}"/></clipPath><g clip-path="url(#bl)">'
        det += "".join(path(f"M{f(CX + sd * 20)},{f(33)}C{f(CX + sd * 25)},{f(29)} {f(CX + sd * 31)},{f(30)} {f(CX + sd * 33)},{f(33)}L{f(CX + sd * 33)},{f(48)}L{f(CX + sd * 26)},{f(48)}C{f(CX + sd * 26.5)},{f(41)} {f(CX + sd * 24)},{f(36)} {f(CX + sd * 20)},{f(33)}Z", temples, extra='opacity="0.92"') for sd in (-1, 1))
        det += "</g>"
    return hair_layers(P, blob, line, det)


def hair_sweep(P: Dict[str, str], face: str) -> Tuple[str, str]:
    """Longer on top and brushed up and across to the right, with separated locks (a casual cut)."""
    sh, hi = P["hair_sh"], P["hair_hi"]
    blob = blob_path([(0, 1.6), (12, 2.0), (22.5, 5.4), (29.5, 12), (33, 21.5), (33.6, 30), (31.6, 39), (28.4, 45), (16, 46.5), (0, 46)])
    line = [(CX - 27.4, 46), (CX - 26.3, 35), (CX - 21, 27.5), (CX - 11, 23.8), (CX, 24.2), (CX + 10, 21.5), (CX + 19.5, 24), (CX + 25.5, 31), (CX + 27.5, 46)]
    det = path(f"M{f(CX - 20)},{f(22)}C{f(CX - 12)},{f(9)} {f(CX + 8)},{f(5)} {f(CX + 27)},{f(14)}", stroke=hi, sw=1.7, extra='opacity="0.42"')
    det += path(f"M{f(CX - 9)},{f(23)}C{f(CX - 4)},{f(14)} {f(CX + 9)},{f(9.5)} {f(CX + 22)},{f(13.5)}", stroke=sh, sw=0.9, extra='opacity="0.55"')
    det += path(f"M{f(CX + 3)},{f(22)}C{f(CX + 9)},{f(16)} {f(CX + 18)},{f(14.5)} {f(CX + 26)},{f(19)}", stroke=sh, sw=0.9, extra='opacity="0.5"')
    return hair_layers(P, blob, line, det)


def hair_crew(P: Dict[str, str], face: str) -> Tuple[str, str]:
    """A very short cut close to the head."""
    hi = P["hair_hi"]
    blob = blob_path([(0, 5.6), (12, 6.1), (21.5, 10), (27.5, 17.5), (30, 26.5), (29.8, 35), (28.2, 42), (26.5, 46), (16, 46.5), (0, 45)])
    line = abs_line([(0, 23), (7, 22.6), (14, 22.6), (20, 24), (24, 28), (26.4, 35), (27.2, 46)])
    det = path(f"M{f(CX - 15)},{f(12)}C{f(CX - 6)},{f(9)} {f(CX + 8)},{f(9)} {f(CX + 17)},{f(12.5)}", stroke=hi, sw=1.3, extra='opacity="0.55"')
    return hair_layers(P, blob, line, det)


HAIR = {"puff": hair_puff, "bob": hair_bob, "short_part": hair_short_part, "sweep": hair_sweep, "crew": hair_crew}


# ----------------------------------------------------------------------------- facial hair, glasses, brows, lines
def beard_short(P: Dict[str, str], face: str) -> str:
    """A short, neat beard that follows the jaw, and a moustache; the mouth sits in a patch of skin."""
    b = P["beard"]
    jaw = [(dx, y) for dx, y in FACES[face] if y >= 46]
    outer_r = [(CX + dx + 0.9, y) for dx, y in jaw[:-1]]
    outer = outer_r + [(CX, 83.2)] + [(2 * CX - x, y) for x, y in reversed(outer_r)]
    inner_r = [(CX + 26.2, 52.5), (CX + 22.2, 60.5), (CX + 15.5, 63.8), (CX + 8, 64.6)]
    inner = [(2 * CX - x, y) for x, y in reversed(inner_r)] + [(CX, 64.8)] + inner_r
    # path: down the right side along the outline, round the chin, up the left side, then back along the inner edge from left to right
    d = "M" + f"{f(inner_r[0][0])},{f(inner_r[0][1])}" + "L" + "L".join(f"{f(x)},{f(y)}" for x, y in outer) + "L" + f"{f(inner[0][0])},{f(inner[0][1])}" + smooth_cont(inner) + "Z"
    clip = f'<clipPath id="bc"><path d="{face_outline(face)}"/></clipPath>'
    out = clip + '<g clip-path="url(#bc)">' + path(d, b) + "</g>"
    out += path(f"M{f(CX - 9.5)},{f(65)}C{f(CX - 5)},{f(62.0)} {f(CX + 5)},{f(62.0)} {f(CX + 9.5)},{f(65)}C{f(CX + 6)},{f(66.8)} {f(CX - 6)},{f(66.8)} {f(CX - 9.5)},{f(65)}Z", b)
    if P.get("face_style", "classic") == "classic":
        out += ellipse(CX, CLASSIC_MOUTH_Y + 1.4, 9.6, 4.6, P["skin"])                      # the patch of skin the mouth sits in (the original)
    else:
        out += ellipse(CX, MOUTH_Y + 2.0, 10.8, 6.4, P["skin"])     # the patch of skin the mouth sits in (wide enough for the lips of the open mouth)
    return out


def glasses_rect(P: Dict[str, str]) -> str:
    """Rectangular frames with softly rounded corners, a bridge and temple arms to the ears."""
    fr = P["frame"]
    out = ""
    lw, lh = 22.4, 15.6
    for sd in (-1, 1):
        x0 = CX + 2.3 if sd > 0 else CX - 2.3 - lw
        out += rrect(x0, EYE_Y - 8.0, lw, lh, 4.6, "#e8f1f7", 'fill-opacity="0.1"')
        out += rrect(x0, EYE_Y - 8.0, lw, lh, 4.6, "none", f'stroke="{fr}" stroke-width="1.5"')
        out += path(f"M{f(x0 + 3.6)},{f(EYE_Y - 4.2)}L{f(x0 + 8.2)},{f(EYE_Y - 4.2)}L{f(x0 + 5.0)},{f(EYE_Y + 3.4)}L{f(x0 + 2.6)},{f(EYE_Y + 3.4)}Z", "#ffffff", extra='fill-opacity="0.14"')
    out += path(f"M{f(CX - 2.4)},{f(EYE_Y - 3.0)}Q{f(CX)},{f(EYE_Y - 4.6)} {f(CX + 2.4)},{f(EYE_Y - 3.0)}", stroke=fr, sw=1.3)
    for sd in (-1, 1):
        out += path(f"M{f(CX + sd * 24.7)},{f(EYE_Y - 3.6)}L{f(CX + sd * 27.6)},{f(EYE_Y - 2.6)}", stroke=fr, sw=1.3)
    return out


def brows(P: Dict[str, str], style: str = "soft", thick: float = 2.3, raise_: float = 0.0, y: float = 38.8) -> str:
    c = P["brow"]
    if P.get("face_style", "classic") != "classic":
        thick = max(thick, MIN_STROKE_U)         # contrast faces: no brow thinner than the minimum; classic faces keep the original strokes
    out = ""
    for sd in (-1, 1):
        a, b, m = (CX + sd * 5.0, y + 0.6 - raise_ * 0.4), (CX + sd * 20.5, y + 0.3 - raise_), (CX + sd * 13, y - 2.4 - raise_)
        if style == "straight":
            m = (CX + sd * 13, y - 1.1 - raise_)
        out += path(f"M{f(a[0])},{f(a[1])}Q{f(m[0])},{f(m[1])} {f(b[0])},{f(b[1])}", stroke=c, sw=thick)
    return out


def nose_svg(P: Dict[str, str]) -> str:
    """R436b: a nose that survives a small head: the shaded side of the bridge (a filled sliver), a soft wing on each side of the tip, two nostrils and a small highlight on the tip, all in colours derived from the skin
    (feature_colors) and none thinner than MIN_STROKE_U where it is a line. Ends at y 63, above the moustache."""
    out = path(f"M{f(CX + 1.7)},{f(47.5)}C{f(CX + 3.4)},{f(51)} {f(CX + 4.4)},{f(55)} {f(CX + 5.2)},{f(59.6)}L{f(CX + 2.5)},{f(59.4)}C{f(CX + 2.1)},{f(55.4)} {f(CX + 1.3)},{f(51.4)} {f(CX + 0.4)},{f(47.9)}Z", P["nose_sh"])
    out += ellipse(CX - 0.5, 57.4, 1.5, 2.4, P["nose_hi"])
    for sd in (-1, 1):
        out += path(f"M{f(CX + sd * 3.6)},{f(57.2)}C{f(CX + sd * 6.3)},{f(57.8)} {f(CX + sd * 7.2)},{f(61.6)} {f(CX + sd * 4.4)},{f(62.9)}C{f(CX + sd * 5.2)},{f(61.4)} {f(CX + sd * 5.0)},{f(59.4)} {f(CX + sd * 3.2)},{f(58.5)}Z", P["nose_wing"])
        out += ellipse(CX + sd * 2.9, 61.3, 1.8, 1.25, P["nostril"], f'transform="rotate({f(-sd * 14)} {f(CX + sd * 2.9)} 61.3)"')
    return out


def head_svg(spec: Dict[str, Any], P: Dict[str, str]) -> str:
    face = spec["face"]
    back, front = HAIR[spec["hair"]](P, face) if spec["hair"] != "short_part" else hair_short_part(P, face, P.get("temples"))
    ears = ""
    for sd in (-1, 1):   # ears
        ex = CX + sd * (max(dx for dx, _ in FACES[face]) + 1.5)
        ears += ellipse(ex + sd * 1.6, 52.5, 4.1, 7.2, P["skin"]) + ellipse(ex + sd * 2.0, 52.8, 2.0, 4.2, P["skin_sh"], 'opacity="0.75"')
    out = (ears + back) if spec.get("ears_behind") else (back + ears)     # hair that falls over the ears (the bob) is drawn over them
    out += path(face_outline(face), P["skin"])
    # light modelling: a soft shade down the right side of the face and under the jaw (flat shapes, no gradient)
    clip = f'<clipPath id="fs"><path d="{face_outline(face)}"/></clipPath>'
    out += clip + '<g clip-path="url(#fs)">' + path(f"M{f(CX + 22)},{f(20)}C{f(CX + 31)},{f(40)} {f(CX + 29)},{f(66)} {f(CX + 16)},{f(84)}L{f(CX + 40)},{f(90)}L{f(CX + 40)},{f(10)}Z", P["skin_sh"], extra='opacity="0.38"')
    out += "</g>"
    out += ellipse(CX - 16.5, 57.0, 5.8, 3.8, P["blush"], 'opacity="0.36"') + ellipse(CX + 16.5, 57.0, 5.8, 3.8, P["blush"], 'opacity="0.36"')
    if P.get("face_style", "classic") == "classic":
        # nose (the original, R436): the shaded side of the bridge and the base
        out += path(f"M{f(CX + 2.2)},{f(47.5)}C{f(CX + 3.6)},{f(52)} {f(CX + 4.2)},{f(56)} {f(CX + 4.6)},{f(59.2)}", stroke=P["skin_sh"], sw=1.2, extra='opacity="0.4"')
        out += path(f"M{f(CX - 4.8)},{f(60.2)}Q{f(CX - 2.4)},{f(62.9)} {f(CX)},{f(62.0)}Q{f(CX + 2.4)},{f(62.9)} {f(CX + 4.8)},{f(60.2)}", stroke=P["skin_deep"], sw=1.15, extra='opacity="0.8"')
    else:
        out += nose_svg(P)
    out += brows(P, spec.get("brow_style", "soft"), spec.get("brow_w", 2.3), spec.get("brow_raise", 0.0))
    for ln in spec.get("lines", ()):   # age lines (flat strokes)
        out += ln(P) if callable(ln) else ""
    if spec.get("lines_age"):
        a = spec["lines_age"]
        for sd in (-1, 1):
            out += path(f"M{f(CX + sd * 11.5)},{f(61)}Q{f(CX + sd * 15.5)},{f(66)} {f(CX + sd * 13.5)},{f(71.5)}", stroke=P["skin_sh"], sw=0.75, extra=f'opacity="{0.5 * a:.2f}"')
            out += path(f"M{f(CX + sd * 7)},{f(34.4)}Q{f(CX + sd * 13)},{f(33.2)} {f(CX + sd * 20)},{f(34.6)}", stroke=P["skin_sh"], sw=0.6, extra=f'opacity="{0.35 * a:.2f}"')
    if spec.get("beard"):
        out += beard_short(P, face)
    if spec.get("glasses"):
        out += glasses_rect(P)
    out += front
    return svg(HEAD_W, HEAD_U, out)


# ----------------------------------------------------------------------------- the body: torso (neck and clothes), arms, legs, shoes, hands
TW, TH = 70.0, TORSO_U          # torso canvas
TCX = TW / 2


def torso_outline(waist: float, shoulder: float = 29.2) -> List[Tuple[float, float]]:
    """Right half of the body outline (dx from the centre, y from the top of the canvas): the shoulder line, the chest, the waist, the hem. The arms (sleeves) overlap the sides."""
    return [(0, 11.2), (11, 11.8), (20, 12.8), (shoulder - 1.2, 14.2), (shoulder, 19), (shoulder - 0.6, 36), (waist + 1.6, 58), (waist, 76), (waist + 0.8, 91), (waist + 0.8, TH)]


def neck_svg(P: Dict[str, str], nw: float) -> str:
    """The neck, as wide as `nw` down to a little under the chin line (a leaning or nodding head must still sit on a body: tests/test_neck_check measures the strip under the chin), then a touch narrower
    into the collar. Shaded in the round, darker right under the chin."""
    h = nw / 2
    v = h - 2.2
    d = (f"M{f(TCX - h)},0L{f(TCX + h)},0L{f(TCX + h)},7.6C{f(TCX + h)},9.6 {f(TCX + v)},10 {f(TCX + v)},12L{f(TCX + v)},17L{f(TCX - v)},17L{f(TCX - v)},12"
         f"C{f(TCX - v)},10 {f(TCX - h)},9.6 {f(TCX - h)},7.6Z")
    out = path(d, P["skin"])
    out += f'<clipPath id="nk"><path d="{d}"/></clipPath><g clip-path="url(#nk)">'
    out += rrect(TCX - h, 0, 3.6, 17, 0.0, P["skin_sh"], 'opacity="0.26"') + rrect(TCX + h - 3.6, 0, 3.6, 17, 0.0, P["skin_sh"], 'opacity="0.34"')
    out += ellipse(TCX, 4.4, h + 2.5, 8.0, P["skin_sh"], 'opacity="0.5"') + "</g>"
    return out


def base_color(P: Dict[str, str], top: str) -> str:
    return P["jacket"] if top in ("suit", "blazer_tee") else P["sweater"] if top.startswith("sweater") else P["shirt"]


def torso_svg(P: Dict[str, str], o: Dict[str, Any]) -> str:
    top = o["top"]
    nw = o.get("neck_w", 27.0)
    waist = o.get("waist", 25.0)
    base = base_color(P, top)
    half = torso_outline(waist, o.get("shoulder", 29.2))
    body = smooth([(TCX + dx, y) for dx, y in half] + [(TCX - dx, y) for dx, y in reversed(half[1:-1])], k=0.35)
    out = neck_svg(P, nw)
    out += path(body, base)
    out += rrect(TCX - waist - 0.8, 86, 2 * waist + 1.6, TH - 86, 1.5, base)     # a straight hem
    if top == "suit":
        out += _suit_front(P, o)
    elif top == "blazer_tee":
        out += _blazer_tee_front(P, o)
    elif top == "sweater_v":
        out += _sweater_front(P, o, "v")
    elif top == "sweater_crew":
        out += _sweater_front(P, o, "crew")
    elif top == "open_collar":
        out += _open_collar_front(P, o)
    return svg(TW, TH, out)


def _suit_front(P: Dict[str, str], o: Dict[str, Any]) -> str:
    c, sh, hi, sr, sr_sh = TCX, P["jacket_sh"], P["jacket_hi"], P["shirt"], P["shirt_sh"]
    out = poly([(c - 9.6, 10.6), (c + 9.6, 10.6), (c + 0.4, 46.5), (c - 0.4, 46.5)], sr)                       # the shirt in the V of the jacket
    if o.get("tie"):
        out += poly([(c - 2.6, 11.2), (c + 2.6, 11.2), (c + 2.2, 15.4), (c - 2.2, 15.4)], P["tie"])               # the knot
        out += poly([(c - 2.0, 15.0), (c + 2.0, 15.0), (c + 3.4, 49), (c, 51.6), (c - 3.4, 49)], P["tie"])
        out += poly([(c - 2.0, 15.0), (c + 0.2, 15.0), (c + 0.9, 49.8), (c, 51.6), (c - 3.4, 49)], P["tie_sh"], 'opacity="0.55"')
    out += poly([(c - 10.6, 9.4), (c - 3.4, 10.4), (c - 1.0, 17.2), (c - 6.4, 19.8)], sr)                         # collar points either side of the neck
    out += poly([(c + 10.6, 9.4), (c + 3.4, 10.4), (c + 1.0, 17.2), (c + 6.4, 19.8)], sr)
    out += path(f"M{f(c - 10.6)},{f(9.4)}L{f(c - 6.4)},{f(19.8)}L{f(c - 1.0)},{f(17.2)}", stroke=sr_sh, sw=0.6, extra='opacity="0.8"')
    out += path(f"M{f(c + 10.6)},{f(9.4)}L{f(c + 6.4)},{f(19.8)}L{f(c + 1.0)},{f(17.2)}", stroke=sr_sh, sw=0.6, extra='opacity="0.8"')
    for sd in (-1, 1):                                                                                           # lapels: a step lighter than the jacket, notched
        out += poly([(c + sd * 12.4, 12.6), (c + sd * 10.2, 10.6), (c + sd * 0.8, 46.5), (c + sd * 6.8, 40.0), (c + sd * 5.0, 31.0), (c + sd * 9.6, 27.0), (c + sd * 8.4, 22.8)], hi)
        out += path(f"M{f(c + sd * 10.2)},{f(10.6)}L{f(c + sd * 0.8)},{f(46.5)}", stroke=sh, sw=0.5, extra='opacity="0.7"')
    out += path(f"M{f(c)},{f(46.5)}L{f(c)},{f(TH)}", stroke=sh, sw=0.7, extra='opacity="0.8"')
    out += circle(c + 2.4, 52, 1.15, sh) + circle(c + 2.4, 63, 1.15, sh)
    out += path(f"M{f(c + 11)},{f(66)}L{f(c + 20)},{f(66.4)}", stroke=sh, sw=0.8, extra='opacity="0.9"')
    out += path(f"M{f(c - 20)},{f(66.4)}L{f(c - 11)},{f(66)}", stroke=sh, sw=0.8, extra='opacity="0.9"')
    out += path(f"M{f(c - 20)},{f(32)}L{f(c - 12.5)},{f(32.3)}", stroke=sh, sw=0.8, extra='opacity="0.9"')
    if o.get("square"):
        out += poly([(c - 19.5, 30.4), (c - 14.5, 30.6), (c - 13.8, 32.2), (c - 19.0, 32.0)], o["square"])
    return out


def _blazer_tee_front(P: Dict[str, str], o: Dict[str, Any]) -> str:
    """A blazer open over a plain top with a round neck."""
    c, sh, hi, sr = TCX, P["jacket_sh"], P["jacket_hi"], P["shirt"]
    out = poly([(c - 9.0, 10.8), (c + 9.0, 10.8), (c + 6.8, 42), (c + 0.4, 46), (c - 0.4, 46), (c - 6.8, 42)], sr)
    out += path(f"M{f(c - 9.4)},{f(10.8)}Q{f(c)},{f(24.5)} {f(c + 9.4)},{f(10.8)}Z", fill=P["skin"])     # the neckline shows skin
    out += path(f"M{f(c - 9.4)},{f(10.8)}Q{f(c)},{f(24.8)} {f(c + 9.4)},{f(10.8)}", stroke=P["shirt_sh"], sw=0.7, extra='opacity="0.8"')
    for sd in (-1, 1):
        out += poly([(c + sd * 12.2, 12.4), (c + sd * 9.8, 10.4), (c + sd * 7.6, 28), (c + sd * 8.6, 44), (c + sd * 1.8, 47)], hi)
        out += path(f"M{f(c + sd * 9.8)},{f(10.4)}L{f(c + sd * 7.6)},{f(28)}L{f(c + sd * 8.6)},{f(44)}", stroke=sh, sw=0.5, extra='opacity="0.7"')
    out += path(f"M{f(c - 6.6)},{f(43)}L{f(c - 6.6)},{f(TH)}", stroke=sh, sw=0.7, extra='opacity="0.8"')
    out += path(f"M{f(c + 6.6)},{f(43)}L{f(c + 6.6)},{f(TH)}", stroke=sh, sw=0.7, extra='opacity="0.8"')
    out += path(f"M{f(c - 20)},{f(66)}L{f(c - 12)},{f(66.4)}", stroke=sh, sw=0.8, extra='opacity="0.9"') + path(f"M{f(c + 12)},{f(66.4)}L{f(c + 20)},{f(66)}", stroke=sh, sw=0.8, extra='opacity="0.9"')
    return out


def _sweater_front(P: Dict[str, str], o: Dict[str, Any], neck: str) -> str:
    c, sh, sr = TCX, P["sweater_sh"], P["shirt"]
    out = ""
    if neck == "v":
        out += poly([(c - 11.0, 10.8), (c + 11.0, 10.8), (c, 36.0)], sr)
        out += poly([(c - 11.6, 9.8), (c - 3.0, 10.8), (c - 0.4, 18), (c - 6.0, 22.0)], sr)                      # collar points lying on the sweater
        out += poly([(c + 11.6, 9.8), (c + 3.0, 10.8), (c + 0.4, 18), (c + 6.0, 22.0)], sr)
        out += path(f"M{f(c - 11.6)},{f(9.8)}L{f(c - 6.0)},{f(22)}L{f(c - 0.4)},{f(18)}", stroke=P["shirt_sh"], sw=0.55)
        out += path(f"M{f(c + 11.6)},{f(9.8)}L{f(c + 6.0)},{f(22)}L{f(c + 0.4)},{f(18)}", stroke=P["shirt_sh"], sw=0.55)
        out += path(f"M{f(c - 11.8)},{f(10.4)}L{f(c)},{f(37)}L{f(c + 11.8)},{f(10.4)}", stroke=sh, sw=2.0)       # the ribbed edge of the V
    else:
        out += path(f"M{f(c - 12)},{f(11)}Q{f(c)},{f(22.5)} {f(c + 12)},{f(11)}Z", fill=sr)
        out += poly([(c - 12.4, 9.2), (c - 4.0, 11.2), (c - 6.8, 17.4)], sr) + poly([(c + 12.4, 9.2), (c + 4.0, 11.2), (c + 6.8, 17.4)], sr)
        out += path(f"M{f(c - 12.4)},{f(11)}Q{f(c)},{f(24)} {f(c + 12.4)},{f(11)}", stroke=sh, sw=2.3)
    for x in range(-24, 25, 4):                                                                                # knit rows: a few soft vertical lines
        out += path(f"M{f(c + x)},{f(40)}L{f(c + x)},{f(84)}", stroke=sh, sw=0.35, extra='opacity="0.25"')
    out += rrect(c - o.get("waist", 25) - 0.8, TH - 7.5, 2 * o.get("waist", 25) + 1.6, 7.5, 1.4, sh, 'opacity="0.55"')   # the ribbed hem
    return out


def _open_collar_front(P: Dict[str, str], o: Dict[str, Any]) -> str:
    c, sh, sr = TCX, P["shirt_sh"], P["shirt"]
    out = poly([(c - 9.2, 10.6), (c + 9.2, 10.6), (c, 29.5)], P["skin"])
    for sd in (-1, 1):
        out += poly([(c + sd * 12.4, 10.2), (c + sd * 8.6, 9.4), (c + sd * 0.4, 29.6), (c + sd * 3.2, 31.4), (c + sd * 10.6, 20.6)], sr)
        out += path(f"M{f(c + sd * 8.6)},{f(9.4)}L{f(c + sd * 0.4)},{f(29.6)}", stroke=sh, sw=0.6, extra='opacity="0.85"')
        out += path(f"M{f(c + sd * 12.4)},{f(10.2)}L{f(c + sd * 10.6)},{f(20.6)}L{f(c + sd * 3.2)},{f(31.4)}", stroke=sh, sw=0.5, extra='opacity="0.7"')
    out += path(f"M{f(c)},{f(30)}L{f(c)},{f(TH)}", stroke=sh, sw=0.8, extra='opacity="0.9"')
    out += circle(c, 38, 1.05, sh) + circle(c, 49, 1.05, sh) + circle(c, 60, 1.05, sh) + circle(c, 71, 1.05, sh)
    out += rrect(c + 9, 38, 9.6, 11, 1.2, "none", f'stroke="{sh}" stroke-width="0.6" opacity="0.9"')
    return out


# ---- arms
UA_W, UA_H = 17.0, UARM_U
LA_W, LA_H = 16.0, LARM_U
LA_WRIST_Y = 36.0


def capsule(cx: float, y0: float, r0: float, y1: float, r1: float, fill: str) -> str:
    """A tapered capsule: circle r0 at (cx, y0), circle r1 at (cx, y1) and the hull between."""
    dy = y1 - y0
    s = (r0 - r1) / dy if dy else 0.0
    cs = math.sqrt(max(0.0, 1 - s * s))
    p = [(cx - r0 * cs, y0 - r0 * s), (cx + r0 * cs, y0 - r0 * s), (cx + r1 * cs, y1 - r1 * s), (cx - r1 * cs, y1 - r1 * s)]
    return circle(cx, y0, r0, fill) + circle(cx, y1, r1, fill) + poly(p, fill)


def upper_arm_svg(P: Dict[str, str], o: Dict[str, Any]) -> str:
    return svg(UA_W, UA_H, capsule(UA_W / 2, 8.5, 8.5, UA_H - 7.1, 7.1, base_color(P, o["top"])))


def lower_arm_svg(P: Dict[str, str], o: Dict[str, Any]) -> str:
    """Forearm with its cuff and, below the wrist, the relaxed hand hanging (thumb on the LEFT of the drawing)."""
    col = base_color(P, o["top"])
    cx = LA_W / 2
    top = o["top"]
    out = _relaxed_hand(P, cx, LA_WRIST_Y - 2.0)                    # the hand first (the cuff goes over it)
    if top == "open_collar":                                        # sleeves rolled: a rolled band, the bare forearm below
        out += capsule(cx, 7.3, 7.3, 24.0, 6.2, col)
        out += rrect(cx - 7.2, 20.8, 14.4, 5.0, 2.2, P["shirt_sh"])
        out += capsule(cx, 25.2, 5.1, LA_WRIST_Y - 1.0, 4.45, P["skin"])
    else:
        out += capsule(cx, 7.3, 7.3, 30.5, 5.45, col)
        if top in ("suit", "blazer_tee"):
            out += rrect(cx - 5.55, 30.4, 11.1, 3.5, 1.1, P["shirt"])                       # the shirt cuff under the jacket sleeve
            out += rrect(cx - 5.55, 33.0, 11.1, 0.7, 0.3, P["shirt_sh"], 'opacity="0.7"')
        else:
            out += rrect(cx - 5.5, 29.6, 11.0, 4.6, 1.6, P["sweater_sh"])                   # a ribbed sweater cuff
    return svg(LA_W, LA_H, out)


def _relaxed_hand(P: Dict[str, str], cx: float, y0: float) -> str:
    """A hand hanging: palm and four fingers as one soft shape with finger lines, the thumb along the left side."""
    sk, sh = P["skin"], P["skin_sh"]
    out = rrect(cx - 4.6, y0, 9.2, 8.6, 2.5, sk)
    out += path(f"M{f(cx - 5.6)},{f(y0 + 5)}Q{f(cx - 5.9)},{f(y0 + 13.2)} {f(cx - 4.2)},{f(y0 + 16.8)}Q{f(cx)},{f(y0 + 18.6)} {f(cx + 4.2)},{f(y0 + 16.8)}Q{f(cx + 5.8)},{f(y0 + 12.5)} {f(cx + 5.3)},{f(y0 + 5)}Z", sk)
    for i, x in enumerate((-2.55, -0.05, 2.45)):
        out += path(f"M{f(cx + x)},{f(y0 + 10.5)}L{f(cx + x)},{f(y0 + 16.8 + (0.4 if i == 1 else 0))}", stroke=sh, sw=0.5, extra='opacity="0.8"')
    out += path(f"M{f(cx - 4.4)},{f(y0 + 3.0)}C{f(cx - 7.8)},{f(y0 + 6)} {f(cx - 7.6)},{f(y0 + 11.5)} {f(cx - 6.4)},{f(y0 + 13.4)}", stroke=sk, sw=3.1)       # the thumb
    out += path(f"M{f(cx - 4.0)},{f(y0 + 7.6)}L{f(cx - 4.0)},{f(y0 + 14.5)}", stroke=sh, sw=0.5, extra='opacity="0.7"')
    return out


# ---- legs
UL_W = 20.4
LL_W = 36.0
LEG_C = 17.5            # x of the leg's centre line in the lower-leg canvas
SHIN_W = 17.0


def upper_leg_svg(P: Dict[str, str], o: Dict[str, Any]) -> str:
    return svg(UL_W, ULEG_U, capsule(UL_W / 2, 8.0, 10.0, ULEG_U - 7.5, SHIN_W / 2, P["trouser"]))


def lower_leg_svg(P: Dict[str, str], o: Dict[str, Any]) -> str:
    """Trouser from the knee to the ankle and a shoe seen from the front, turned a little outward (toe to the right): it stays a front shoe on both legs."""
    col, c = P["trouser"], LEG_C
    shoe_top = 48.0
    out = _shoe(P, o, c, shoe_top)
    out += capsule(c, 4.0, SHIN_W / 2, shoe_top - 2.2, 7.5, col)
    out += rrect(c - SHIN_W / 2, 0, SHIN_W, 10.0, 0.0, col)
    out += path(f"M{f(c - 7.4)},{f(shoe_top - 1.6)}Q{f(c)},{f(shoe_top + 1.4)} {f(c + 7.4)},{f(shoe_top - 1.6)}", stroke=P["trouser_sh"], sw=0.9, extra='opacity="0.8"')      # the hem
    return svg(LL_W, LLEG_U, out)


def _shoe(P: Dict[str, str], o: Dict[str, Any], c: float, y0: float) -> str:
    kind = o.get("shoe", "oxford")
    sh, hi, sole = P["shoe"], P["shoe_hi"], P["sole"]
    H = LLEG_U
    if kind == "sneaker":
        body = f"M{f(c - 8.6)},{f(H - 2.4)}L{f(c - 8.6)},{f(y0 + 4.5)}Q{f(c - 8.4)},{f(y0 + 0.6)} {f(c - 4)},{f(y0 + 0.2)}L{f(c + 5)},{f(y0 + 0.2)}Q{f(c + 9)},{f(y0 + 1.6)} {f(c + 12.2)},{f(y0 + 5.8)}Q{f(c + 14.2)},{f(y0 + 8)} {f(c + 13.8)},{f(H - 2.4)}Z"
        out = path(body, sh)
        out += path(f"M{f(c + 4)},{f(y0 + 3.4)}Q{f(c + 11)},{f(y0 + 5)} {f(c + 13.2)},{f(y0 + 8.2)}L{f(c + 13.8)},{f(H - 2.4)}L{f(c + 3)},{f(H - 2.4)}Z", hi, extra='opacity="0.55"')       # the toe cap
        for i in range(3):
            out += path(f"M{f(c - 3.4)},{f(y0 + 1.6 + i * 2.1)}L{f(c + 3.4)},{f(y0 + 2.4 + i * 2.1)}", stroke=P["sneaker_lace"], sw=0.8)
        out += rrect(c - 9.0, H - 3.0, 23.4, 3.0, 1.4, sole)
        out += rrect(c - 9.0, H - 2.5, 23.4, 0.7, 0.3, P["sole_line"])
        return out
    body = (f"M{f(c - 8.8)},{f(H - 2.0)}L{f(c - 8.8)},{f(y0 + 5.6)}Q{f(c - 8.6)},{f(y0 + 1.0)} {f(c - 4)},{f(y0 + 0.4)}L{f(c + 4.5)},{f(y0 + 0.4)}Q{f(c + 9.4)},{f(y0 + 1.8)} {f(c + 13.2)},{f(y0 + 6.2)}"
            f"Q{f(c + 15.4)},{f(y0 + 8.4)} {f(c + 14.8)},{f(H - 2.0)}Z")
    out = path(body, sh)
    out += path(f"M{f(c + 3.8)},{f(y0 + 2.8)}Q{f(c + 11)},{f(y0 + 5.2)} {f(c + 13.6)},{f(y0 + 8.6)}", stroke=hi, sw=1.1, extra='opacity="0.65"')
    out += ellipse(c + 8.4, y0 + 6.4, 3.6, 1.6, hi, 'opacity="0.35"')
    if kind == "oxford":
        for i in range(3):
            out += path(f"M{f(c - 3.2)},{f(y0 + 1.6 + i * 1.9)}L{f(c + 3.2)},{f(y0 + 2.2 + i * 1.9)}", stroke=hi, sw=0.7, extra='opacity="0.8"')
    out += rrect(c - 9.2, H - 2.8, 25.0, 2.8, 1.2, sole)
    return out


# ---- the five gesture hands (fingers UP, a wrist stub at the bottom; the rig turns them half a turn)
HW, HH = 20.0, 26.0          # hand canvas
HCX = 8.6                    # x of the wrist centre in the canvas
WRIST_STUB = 10.0            # the stub's width


def _finger(x: float, y_top: float, y_bot: float, w: float, fill: str, tilt: float = 0.0) -> str:
    return f'<g transform="rotate({f(tilt)} {f(x)} {f(y_bot)})">' + rrect(x - w / 2, y_top, w, y_bot - y_top, w / 2, fill) + "</g>"


def hand_svg(P: Dict[str, str], shape: str) -> str:
    sk, sh = P["skin"], P["skin_sh"]
    c = HCX
    out = ""
    palm_top, palm_bot = 11.5, 23.0
    out += rrect(c - WRIST_STUB / 2, palm_bot - 3, WRIST_STUB, HH - palm_bot + 3, 1.0, sk)       # wrist stub
    thumb = ""
    if shape in ("open", "one", "two", "three"):
        n_up = {"open": 4, "one": 1, "two": 2, "three": 3}[shape]
        xs = {"open": (c - 4.2, c - 1.4, c + 1.4, c + 4.2), "one": (c - 1.4, c - 1.4, c + 1.4, c + 4.2), "two": (c - 3.0, c + 0.6, c + 1.4, c + 4.2),
              "three": (c - 4.2, c - 0.2, c + 3.8, c + 4.2)}[shape]
        tops = {"open": (1.8, 0.0, 1.4, 4.2), "one": (0.0, 5, 5, 5), "two": (1.0, 0.0, 5, 5), "three": (1.8, 0.0, 1.8, 5)}[shape]
        tilt = {"open": (-5, -1.5, 2, 6), "two": (-5, 5, 0, 0), "three": (-5, 0, 5, 0), "one": (0, 0, 0, 0)}[shape]
        out += rrect(c - 5.7, palm_top, 11.4, palm_bot - palm_top + 0.5, 3.2, sk)
        for i in range(4):
            if i < n_up:
                out += _finger(xs[i], tops[i], palm_top + 2.0, 2.95, sk, tilt[i])
            else:
                out += circle(c - 4.2 + i * 2.8, palm_top + 1.1, 1.62, sk)                                  # a curled finger: a rounded knuckle
        if shape == "open":
            thumb = f'<g transform="rotate(-38 {f(c - 5.0)} {f(palm_bot - 3.6)})">' + rrect(c - 7.0, palm_bot - 11.6, 3.4, 11.2, 1.7, sk) + "</g>"
            for x in (c - 2.8, c, c + 2.8):
                out += path(f"M{f(x)},{f(palm_top + 1.0)}L{f(x)},{f(palm_top + 4.2)}", stroke=sh, sw=0.4, extra='opacity="0.75"')
        else:
            thumb = f'<g transform="rotate(34 {f(c - 5.0)} {f(palm_bot - 3.6)})">' + rrect(c - 6.2, palm_bot - 10.0, 3.4, 9.2, 1.7, sk) + "</g>"
            for i in range(3):
                out += path(f"M{f(c - 2.8 + i * 2.8)},{f(palm_top + 2.4)}L{f(c - 2.8 + i * 2.8)},{f(palm_top + 5.4)}", stroke=sh, sw=0.4, extra='opacity="0.7"')
    else:                                                                                                    # thumb up: a fist, the thumb straight up on the outer side
        out += rrect(c - 5.8, 11.0, 11.6, 12.4, 3.4, sk)
        for i in range(3):
            out += path(f"M{f(c - 2.9 + i * 2.9)},{f(12.4)}L{f(c - 2.9 + i * 2.9)},{f(17.2)}", stroke=sh, sw=0.45, extra='opacity="0.85"')
        thumb = f'<g transform="rotate(-8 {f(c - 4.0)} {f(15.0)})">' + rrect(c - 6.6, 2.0, 3.6, 14.0, 1.8, sk) + "</g>"
    out += thumb
    return svg(HW, HH, out)


# ----------------------------------------------------------------------------- palettes of a recipe
def palette(c: Dict[str, Any]) -> Dict[str, str]:
    P: Dict[str, str] = {}
    style = c.get("face_style", "classic")
    assert style in FACE_STYLES, style
    P.update(skin_palette(c["skin"], style=style, lip_kind=c.get("lip_kind", LIP_DEFAULT)))
    P["face_style"] = style
    P.update(hair_palette(c["hair_c"], c.get("hair_hi")))
    brow = c.get("brow", c["hair_c"])
    P["iris"], P["brow"], P["frame"] = c["iris"], (brow if style == "classic" else brow_color(c["skin"], brow)), c.get("frame", "#3b3236")
    P["lid"] = mix(c["hair_c"], "#2a1a1a", 0.55)
    P["beard"] = c.get("beard_c", c["hair_c"])
    if c.get("temples"):
        P["temples"] = c["temples"]
    o = c["outfit"]
    P["jacket"] = o.get("jacket", "#3a4254")
    P["jacket_sh"] = mix(P["jacket"], "#000000", 0.28)
    P["jacket_hi"] = mix(P["jacket"], "#ffffff", 0.07)
    P["shirt"] = o.get("shirt", "#f4f1ea")
    P["shirt_sh"] = mix(P["shirt"], "#5a6070", 0.30)
    P["tie"] = o.get("tie_c", "#8a3b3b")
    P["tie_sh"] = mix(P["tie"], "#000000", 0.35)
    P["sweater"] = o.get("sweater", "#7a8f78")
    P["sweater_sh"] = mix(P["sweater"], "#000000", 0.24)
    P["sweater_hi"] = mix(P["sweater"], "#ffffff", 0.1)
    P["trouser"] = o.get("trouser", "#3b4150")
    P["trouser_sh"] = mix(P["trouser"], "#000000", 0.35)
    P["shoe"] = o.get("shoe_c", "#4a3a34")
    P["shoe_hi"] = mix(P["shoe"], "#ffffff", 0.28)
    P["sole"] = o.get("sole_c", "#2a2326")
    P["sneaker_lace"] = o.get("lace", "#f2efe9")
    P["sole_line"] = o.get("sole_line", "#d8d4cc")
    return P


# ----------------------------------------------------------------------------- build a character folder (the layout of every vector character: manifest.json, presenter.json, meta.json, SVG pieces)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
from common import presenter_humans as PH  # noqa: E402

EYES_W, EYES_H, MOUTH_W, MOUTH_H = 40.0, 14.0, 24.0, 18.0
MOUTHS = ("closed", "half", "wide")


def face_geometry(style: str) -> Tuple[float, float]:
    """(the mouth's centre height in head units, the mouth sprite's height in units) of a face style."""
    return (CLASSIC_MOUTH_Y, CLASSIC_MOUTH_H) if style == "classic" else (MOUTH_Y, MOUTH_H)


def pieces(cid: str) -> Dict[str, str]:
    """All the SVG pieces of one character, by file name. Pure: the same recipe gives the same text."""
    r = PH.HUMANS[cid]["recipe"]
    P = palette(r)
    spec = {k: r[k] for k in ("face", "hair", "ears_behind", "lines_age", "beard", "glasses") if k in r}
    o = dict(r["outfit"])
    out = {"head.svg": head_svg(spec, P), "torso.svg": torso_svg(P, o), "upper_arm.svg": upper_arm_svg(P, o), "lower_arm.svg": lower_arm_svg(P, o),
           "upper_leg.svg": upper_leg_svg(P, o), "lower_leg.svg": lower_leg_svg(P, o),
           "eyes_open.svg": eyes_svg(P, True, bool(r.get("lashes")), w=EYES_W, h=EYES_H), "eyes_closed.svg": eyes_svg(P, False, bool(r.get("lashes")), w=EYES_W, h=EYES_H)}
    for m in MOUTHS:
        out[f"mouth_{m}.svg"] = mouth_svg(P, m, w=MOUTH_W, h=face_geometry(P["face_style"])[1])
    for h in ("open", "one", "two", "three", "thumb"):
        out[f"hand_{h}.svg"] = hand_svg(P, h)
    return out


def manifest(cid: str, files: Dict[str, str]) -> Dict[str, Any]:
    my, mh = face_geometry(PH.HUMANS[cid]["recipe"].get("face_style", "classic"))
    def part(name: str, w: float, h: float, pivot: Optional[Tuple[float, float]] = None, end: Optional[Tuple[float, float]] = None) -> Dict[str, Any]:
        d: Dict[str, Any] = {"file": f"{name}.svg", "w": round(w * PX), "h": round(h * PX), "svg_bytes": len(files[f"{name}.svg"].encode("utf-8"))}
        d["pivot"] = [round(pivot[0] * PX, 2), round(pivot[1] * PX, 2)] if pivot else [round(w * PX / 2, 2), round(h * PX, 2)]
        if end:
            d["end"] = [round(end[0] * PX, 2), round(end[1] * PX, 2)]
        return d

    parts = {
        "head": part("head", HEAD_W, HEAD_U),
        "torso": part("torso", TW, TH),
        "upper_arm": part("upper_arm", UA_W, UA_H, (UA_W / 2, 7.8), (UA_W / 2, UA_H - 6.7)),
        "lower_arm": part("lower_arm", LA_W, LA_H, (LA_W / 2, 6.9), (LA_W / 2, LA_WRIST_Y - 0.6)),
        "upper_leg": part("upper_leg", UL_W, ULEG_U, (UL_W / 2, 2.8), (UL_W / 2, ULEG_U)),
        "lower_leg": part("lower_leg", LL_W, LLEG_U, (LEG_C, 0.0), (LEG_C, LLEG_U)),
        "eyes_open": part("eyes_open", EYES_W, EYES_H),
        "eyes_closed": part("eyes_closed", EYES_W, EYES_H),
        "mouth_closed": part("mouth_closed", MOUTH_W, mh),
        "mouth_half": part("mouth_half", MOUTH_W, mh),
        "mouth_wide": part("mouth_wide", MOUTH_W, mh),
    }
    return {"id": cid, "parts": parts, "face": {"eyes_w": round(EYES_W / HEAD_W, 4), "mouth_w": round(MOUTH_W / HEAD_W, 4), "eyes_y": round(EYE_Y / HEAD_U, 4), "mouth_y": round(my / HEAD_U, 4), "eyes_x": 0.5}}


def presenter_cfg(cid: str, files: Dict[str, str]) -> Dict[str, Any]:
    hands = {}
    for h in ("open", "one", "two", "three", "thumb"):
        hands[h] = {"file": f"hand_{h}.svg", "w": round(HW * PX), "h": round(HH * PX), "svg_bytes": len(files[f"hand_{h}.svg"].encode("utf-8")),
                    "pivot": [round(HCX * PX, 2), round((HH - 1.5) * PX, 2)], "wrist_w": round(WRIST_STUB * PX, 1), "scale": 1.0}
    return {"hands": hands, "relaxed_thumb": -1, "sheet_thumb": "left", "head_u": HEAD_U, "shoe_front": True, "hip_x": 11.0, "stance_out": 3.5, "shoulder_x": 27.0, "wrist": round(LA_WRIST_Y / LA_H, 4)}


def meta(cid: str) -> Dict[str, Any]:
    h = PH.HUMANS[cid]
    return {"name": h["name"], "role": h["role"]["en"], "species": "human", "age_group": h["age_group"], "tags": h["tags"],
            "voice_hint": {"en": h["voices"]["en"], "es": h["voices"]["es"][:2]}, "personality": h["personality"], "suitable_topics": h["topics"], "outfit": h["outfit"], "skin": h["skin"], "hair": h["hair"],
            "id": cid, "style": h["style"], "gender": h["gender"], "hidden": PH.HIDDEN,
            "rig": "biped front-facing cut-out (head, torso, upper/lower arm, upper/lower leg, 2 eye sets, 3 mouths), flat-vector corporate illustration family R436",
            **({"face_style": "contrast"} if h["recipe"].get("face_style", "classic") != "classic" else {}),
            "provenance": {"model": "none (drawn as code)", "generated": "2026-12-03", "script": "backend/scripts/presenter_humans_r436.py", "registry": "backend/lambdas/common/presenter_humans.py"}}


def build(cid: str, root: str = ASSETS) -> str:
    folder = os.path.join(root, cid)
    os.makedirs(folder, exist_ok=True)
    files = pieces(cid)
    for name, text in files.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    for name, obj in (("manifest.json", manifest(cid, files)), ("presenter.json", presenter_cfg(cid, files)), ("meta.json", meta(cid))):
        with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=1, ensure_ascii=False)
    return folder


def main(argv: List[str]) -> int:
    if not argv or argv[0] != "build":
        print(__doc__)
        return 2
    only = argv[argv.index("--only") + 1].split(",") if "--only" in argv else list(PH.IDS)
    out = argv[argv.index("--out") + 1] if "--out" in argv else ASSETS
    for cid in only:
        print(build(cid, out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
