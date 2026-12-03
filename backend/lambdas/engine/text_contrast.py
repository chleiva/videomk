"""R432 (docs/TEXT_CONTRAST_R432.md): the TEXT-OVER-PICTURE CONTRAST GUARANTEE.

The owner's QA video "Apollo 11" put a huge white date over a light technical drawing: the only help the text had was a drop shadow, so on any light or busy picture it collided with the
drawing and had no contrast. This module is the one place that fixes that, for every text the engine draws directly over a photograph or a clip (the big word, the credit line, dynamic mode's pop
word, credit and captions). Brand ink stays WHITE; what changes is what sits under it, and only as much as needed, in this order:

  (a) a soft local SCRIM: a feathered, rounded darkening under the text only (never a hard box, never the whole picture), strong enough that the brightest 1 percent of the picture under the text
      reaches the target contrast against white ink: 4.5:1, or 3:1 for large text (24 px, or 18.66 px bold, and up at 1080p scale), planned with a 10 percent margin;
  (b) a local FROSTED BLUR of the picture under the text, only where the picture there is busy (line art, labels, foliage: edge density above BUSY_LO), so details do not fight the glyphs; the scrim
      is then planned on the blurred pixels, so it stays soft;
  (c) the big word may be MOVED within the safe area to the calmest third of the picture (lowest edge density and brightness), decided on the picture at a fixed mid-phase (so it never jumps), never over an
      own-media picture's upper part (no face detection: a person's own photo only ever uses the rule centre or lower-third), never into a pinned rectangle (watermark, credit line, lower third, kicker, chapter).

The measure is DETERMINISTIC and cheap: the picture under the text is reduced 4 design units per pixel (`Image.reduce`, box average), luminance and edge density are read from that small image, and the plan
(scrim alpha, blur amount) is a pure function of those numbers, cached per picture region (the key is the region's own reduced bytes, so a still picture is analysed once however many frames show it). Nothing
here runs unless the timeline carries `text_contrast` (the knob `text_contrast_on`); without it every frame is what it was.

Animation: the scrim and the blur fade in and out with the text (their strength is the text's own alpha), at rest position (the small rise of the entrance does not move them).
Text fit: the rectangles come from the text that `engine/text_fit.py` laid out (the callers pass the fitted lines); this module draws no text of its own.
"""
import math
import zlib
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

Rect = Tuple[float, float, float, float]
INK = (255, 255, 255)
SCRIM_RGB = (8, 10, 20)         # the cool near-black of the glass in engine/overlays.py (PANEL_RGB, a touch deeper)
TARGET_SMALL = 4.5
TARGET_LARGE = 3.0
LARGE_PX = 24.0                 # design px at 1080p scale: large text from here (WCAG: 18 pt = 24 px), or from 18.66 px when bold (14 pt)
LARGE_BOLD_PX = 18.66
MARGIN = 1.10                   # the plan aims at target x 1.10: the analysis is a reduced image, the check is on full-resolution pixels
A_MAX = 0.74                    # never darker than this (pure white needs 0.55 for 4.5:1)
A_SOFT = 0.42                   # a scrim above this on a busy picture is replaced by (blur + a softer scrim)
BUSY_LO = 0.10                  # edge density (share of analysis pixels with a visible step) above which the picture under the text is busy
K_DESIGN = 4.0                  # design units per analysis pixel
BLUR_DESIGN = 9.0               # radius of the frosted blur, design units
GROW = 0.32                     # the scrim extends this many type sizes past the glyphs (a plateau under every glyph, then the feather)
FEATHER = 0.15                  # feather sigma, in type sizes (GROW is more than 2 sigma: 98 percent of the scrim under the edge of a glyph)
EDGE_STEP = 0.08                # a step in (gamma) grey between neighbouring analysis pixels that counts as an edge
BLUR_LADDER = (0.35, 0.6, 0.85, 1.0)
_STATS = {"plans": 0, "plan_hits": 0, "scrims": 0, "blurs": 0, "moves": 0}
_PLANS: Dict[Tuple[Any, ...], "Plan"] = {}


def stats() -> Dict[str, int]:
    return dict(_STATS)


def reset_stats() -> None:
    for k in _STATS:
        _STATS[k] = 0
    _PLANS.clear()


# ----------------------------------------------------------------------------- numbers
def target_for(size: float, bold: bool = True) -> float:
    """WCAG target for text of `size` design px (1080p scale): 3:1 for large text, else 4.5:1."""
    return TARGET_LARGE if (size >= LARGE_PX or (bold and size >= LARGE_BOLD_PX)) else TARGET_SMALL


def _lin(c: np.ndarray) -> np.ndarray:
    c = c / 255.0
    return np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lum_rgb(rgb: Sequence[float]) -> float:
    r, g, b = (float(_lin(np.float32(v))) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(l1: float, l2: float) -> float:
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def _k(unit: float) -> int:
    return max(1, int(round(K_DESIGN * unit)))


@dataclass(frozen=True)
class Plan:
    scrim: float      # alpha of the dark scrim at full strength (0 = none)
    blur: float       # share of the frosted picture mixed in at full strength (0 = none)
    hi_lum: float     # relative luminance of the brightest 1 percent under the text, before any treatment
    busy: float       # edge density before any treatment
    busy_after: float
    target: float
    reached: bool     # the target is met (False only when even A_MAX cannot)


NONE = Plan(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, True)


def region_stats(small: Image.Image) -> Tuple[Tuple[float, float, float], float, float]:
    """(brightest colour: the mean of the top 2 percent by luminance, relative luminance at the 99th percentile, edge density) of a small RGB image."""
    a = np.asarray(small, dtype=np.float32)
    lin = _lin(a)
    lum = 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]
    flat = lum.ravel()
    thr = float(np.percentile(flat, 98))
    sel = lum >= thr
    hi_rgb = tuple(float(v) for v in a[sel].mean(axis=0)) if sel.any() else (255.0, 255.0, 255.0)
    hi_lum = float(np.percentile(flat, 99))
    gray = (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]) / 255.0
    h, w = gray.shape
    if h < 2 or w < 2:
        busy = 0.0
    else:
        gx = np.abs(np.diff(gray, axis=1))[: h - 1, :]
        gy = np.abs(np.diff(gray, axis=0))[:, : w - 1]
        busy = float(((gx + gy) > EDGE_STEP).mean())
    return hi_rgb, hi_lum, busy  # type: ignore[return-value]


def _contrast_at(hi_rgb: Sequence[float], a: float, ink_alpha: float) -> float:
    bg = [(1.0 - a) * c + a * s for c, s in zip(hi_rgb, SCRIM_RGB)]
    ink = [ink_alpha * 255.0 + (1.0 - ink_alpha) * b for b in bg]
    return ratio(lum_rgb(ink), lum_rgb(bg))


def solve_scrim(hi_rgb: Sequence[float], target: float, ink_alpha: float = 1.0) -> Tuple[float, bool]:
    """The smallest scrim alpha that takes the brightest colour of the picture to `target` x MARGIN against the ink; (alpha, reached)."""
    need = target * MARGIN
    if _contrast_at(hi_rgb, 0.0, ink_alpha) >= need:
        return 0.0, True
    if _contrast_at(hi_rgb, A_MAX, ink_alpha) < need:
        return A_MAX, False
    lo, hi = 0.0, A_MAX
    for _ in range(22):
        mid = (lo + hi) / 2.0
        if _contrast_at(hi_rgb, mid, ink_alpha) >= need:
            hi = mid
        else:
            lo = mid
    return round(hi + 0.004, 4), True


def make_plan(small: Image.Image, unit: float, target: float, ink_alpha: float = 1.0) -> Plan:
    """The treatment for the picture region `small` (reduced by _k(unit)): scrim only when the region is calm; blur first (the least that calms it) and then a scrim planned on the blurred pixels when it is busy."""
    hi_rgb, hi_lum, busy = region_stats(small)
    a_raw, ok = solve_scrim(hi_rgb, target, ink_alpha)
    if busy <= BUSY_LO:
        return Plan(a_raw, 0.0, hi_lum, busy, busy, target, ok)
    sig = max(1.0, BLUR_DESIGN * unit / _k(unit))
    soft = small.filter(ImageFilter.GaussianBlur(sig))
    best = None
    for b in BLUR_LADDER:
        mixed = Image.blend(small, soft, b)
        h2, l2, busy2 = region_stats(mixed)
        a2, ok2 = solve_scrim(h2, target, ink_alpha)
        best = Plan(a2, b, hi_lum, busy, busy2, target, ok2)
        if busy2 <= BUSY_LO:
            break
    return best  # type: ignore[return-value]


def plan_for(im: Image.Image, box: Tuple[int, int, int, int], unit: float, target: float, ink_alpha: float = 1.0) -> Plan:
    x0, y0, x1, y1 = (max(0, box[0]), max(0, box[1]), min(im.width, box[2]), min(im.height, box[3]))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return NONE
    small = im.crop((x0, y0, x1, y1)).reduce(_k(unit))
    key = (small.size, zlib.crc32(small.tobytes()), round(target, 2), round(ink_alpha, 2), round(unit, 2))
    got = _PLANS.get(key)
    if got is not None:
        _STATS["plan_hits"] += 1
        return got
    _STATS["plans"] += 1
    p = make_plan(small, unit, target, ink_alpha)
    if len(_PLANS) > 512:
        _PLANS.clear()
    _PLANS[key] = p
    return p


# ----------------------------------------------------------------------------- drawing
@lru_cache(maxsize=8)
def _feather(w: int, h: int, rects: Tuple[Tuple[float, float, float, float], ...], grow: float, sigma: float) -> Image.Image:
    """The scrim's shape: the glyph rectangles grown by `grow`, rounded, blurred by `sigma` (all in canvas pixels), made at up to an eighth of the size and enlarged (cheap, smooth)."""
    f = int(max(1, min(8, sigma / 2.5)))   # the feather is at least 2.5 low-resolution pixels wide: a small text (a credit line) is made at a finer scale than a big word
    sw, sh = max(2, w // f), max(2, h // f)
    m = Image.new("L", (sw, sh), 0)
    d = ImageDraw.Draw(m)
    for (x0, y0, x1, y1) in rects:
        r = [(x0 - grow) / f, (y0 - grow) / f, (x1 + grow) / f, (y1 + grow) / f]
        d.rounded_rectangle(r, radius=max(1.0, (r[3] - r[1]) * 0.35), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(max(0.5, sigma / f)))
    return m.resize((w, h), Image.BILINEAR)


def treat(im: Image.Image, rects_px: Sequence[Rect], unit: float, size: float, bold: bool, strength: float, ink_alpha: float = 1.0, target: Optional[float] = None) -> Plan:
    """Guarantee the contrast of white ink drawn later in `rects_px` (canvas pixels, one rectangle per line of glyphs) on `im`: plan, then darken and frost the picture under it, feathered, at `strength` (0..1:
    the text's own alpha, so the treatment fades in and out with the text). `unit` = pixels per design unit; `size` the type size in design units (decides 3:1 or 4.5:1). Returns the plan."""
    if strength <= 0.01 or not rects_px:
        return NONE
    tgt = target if target is not None else target_for(size, bold)
    ux0 = int(min(r[0] for r in rects_px))
    uy0 = int(min(r[1] for r in rects_px))
    ux1 = int(max(r[2] for r in rects_px)) + 1
    uy1 = int(max(r[3] for r in rects_px)) + 1
    plan = plan_for(im, (ux0, uy0, ux1, uy1), unit, tgt, ink_alpha)
    if plan.scrim <= 0.0 and plan.blur <= 0.0:
        return plan
    grow = GROW * size * unit
    sigma = FEATHER * size * unit
    pad = int(grow + 3 * sigma) + 2
    bx0, by0, bx1, by1 = max(0, ux0 - pad), max(0, uy0 - pad), min(im.width, ux1 + pad), min(im.height, uy1 + pad)
    if bx1 - bx0 < 4 or by1 - by0 < 4:
        return plan
    w, h = bx1 - bx0, by1 - by0
    rel = tuple((round(r[0] - bx0, 1), round(r[1] - by0, 1), round(r[2] - bx0, 1), round(r[3] - by0, 1)) for r in rects_px)
    mask = _feather(w, h, rel, round(grow, 1), round(sigma, 1))
    s = min(1.0, strength)
    if plan.blur > 0.0:   # the frosted picture first, through the feathered mask (no copy of the whole region is kept: the scrim below is painted straight on the picture)
        k = max(2, _k(unit))
        crop = im.crop((bx0, by0, bx1, by1))
        soft = crop.reduce(k).filter(ImageFilter.GaussianBlur(max(1.0, BLUR_DESIGN * unit / k))).resize(crop.size, Image.BILINEAR)
        del crop
        f = plan.blur * s
        im.paste(soft, (bx0, by0), mask.point(lambda v: int(v * f)))
        _STATS["blurs"] += 1
    if plan.scrim > 0.0:
        a = plan.scrim * s
        im.paste(SCRIM_RGB, (bx0, by0, bx1, by1), mask.point(lambda v: int(v * a)))
        _STATS["scrims"] += 1
    return plan


def treat_canvas(cv: Any, rects: Sequence[Rect], size: float, bold: bool, strength: float, ink_alpha: float = 1.0) -> Plan:
    """`treat` on a Canvas: `rects` in DESIGN units."""
    ss = float(cv.ss)
    return treat(cv.im, [(r[0] * ss, r[1] * ss, r[2] * ss, r[3] * ss) for r in rects], ss, size, bold, strength, ink_alpha)


def line_rects(cv: Any, lines: Sequence[str], weight: str, size: float, cx: float, centre_ys: Sequence[float]) -> List[Rect]:
    """Design-unit rectangles of centred ('mm' anchor) lines: the real glyph box of the font at the canvas scale."""
    font = cv.font(weight, size)
    out: List[Rect] = []
    for line, y in zip(lines, centre_ys):
        l, t, r, b = font.getbbox(line, anchor="mm")
        out.append((cx + l / cv.ss, y + t / cv.ss, cx + r / cv.ss, y + b / cv.ss))
    return out


# ----------------------------------------------------------------------------- (c) the calmest place for a big word
def _rect_cost(view: Image.Image, scale: float, rect: Rect) -> Tuple[float, float, float]:
    """(cost, edge density, brightness) of a design-unit rectangle on `view` (a small picture of the whole frame, `scale` view pixels per design unit)."""
    x0, y0, x1, y1 = (int(max(0, rect[0] * scale)), int(max(0, rect[1] * scale)), int(min(view.width, rect[2] * scale)) + 1, int(min(view.height, rect[3] * scale)) + 1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return 9.0, 1.0, 1.0
    _hi_rgb, hi_lum, busy = region_stats(view.crop((x0, y0, x1, y1)))
    return busy + 0.35 * hi_lum, busy, hi_lum


def avoid_rects(cv: Any, fr: Any, captions: bool, props: Dict[str, Any]) -> List[Rect]:
    """The rectangles other elements of a picture scene own: the watermark, the credit line, and the overlay's kicker, lower third and chapter header."""
    out: List[Rect] = []
    try:
        from .scenes.elements import _locator
        out.append(_locator.watermark_rect(fr))
    except Exception:   # noqa: BLE001
        pass
    if str(props.get("credit") or "").strip():
        out.append((fr.W - 40.0 - 720.0, fr.credit_y - 10.0, fr.W - 40.0, fr.credit_y + 44.0))
    ov = props.get("overlay")
    if isinstance(ov, dict):
        from . import overlays
        mb = lambda t, z: cv.measure(t, "bold", z)      # noqa: E731
        mr = lambda t, z: cv.measure(t, "regular", z)   # noqa: E731
        if ov.get("kicker"):
            lay = overlays.layout_kicker(mb, fr, captions, str(ov["kicker"]))
            if lay:
                out.append(lay["rect"])
        lt = ov.get("lt")
        if isinstance(lt, dict) and lt.get("a"):
            lay = overlays.layout_lower_third(mb, mr, fr, captions, str(lt.get("a") or ""), str(lt.get("b") or ""), str(lt.get("v") or "strap"), **({"small": True} if lt.get("sm") else {}))
            if lay:
                out.append(lay["rect"])
        ch = ov.get("ch")
        if isinstance(ch, dict):
            lay = overlays.layout_chapter(mb, mr, fr, captions, str(ch.get("k") or ""), str(ch.get("t") or ""), str(ch.get("v") or "plate"), str(ch.get("side") or ""))
            if lay:
                out.append(lay["rect"])
    return out


def choose_y(view: Optional[Image.Image], fr: Any, box: Rect, cx: float, default_y: float, w: float, h: float, avoid: Sequence[Rect], own: bool) -> float:
    """The vertical centre for a big word: the default (the rule's centre) unless a calmer place inside the safe `box` exists. Candidates: the centre, the lower third and (never for a person's own media:
    faces) the upper third, each a rectangle `w` x `h` that stays inside `box` and clear of every pinned rectangle in `avoid`. The word moves only when its default place is busy or bright and a
    candidate costs at most 70 percent of it. Decided on `view`, the picture at a fixed mid-phase of its camera move, so the choice never changes during a scene."""
    if view is None or w <= 0 or h <= 0:
        return default_y
    from . import text_fit
    x0, y0, x1, y1 = box
    gap = 24.0
    cands = {"centre": default_y, "lower": y1 - gap - h / 2.0}
    if not own:
        cands["upper"] = y0 + gap + h / 2.0
    scale = view.width / float(fr.W)

    def rect_at(y: float) -> Rect:
        return (cx - w / 2.0, y - h / 2.0, cx + w / 2.0, y + h / 2.0)

    def ok(y: float) -> bool:
        r = rect_at(y)
        return r[1] >= y0 - 1e-6 and r[3] <= y1 + 1e-6 and r[0] >= 0 and r[2] <= fr.W and not any(text_fit.overlaps(r, a, gap=12.0) for a in avoid)

    def nudge(y: float) -> float:
        """Slide a candidate clear of a pinned rectangle above it (the credit line) or below it, when it is only just in the way."""
        for _ in range(3):
            hit = next((a for a in avoid if text_fit.overlaps(rect_at(y), a, gap=12.0)), None)
            if hit is None:
                break
            y = max(y, hit[3] + 12.0 + h / 2.0 + 0.5) if (hit[1] + hit[3]) / 2.0 < y else min(y, hit[1] - 12.0 - h / 2.0 - 0.5)
        return y

    cands = {k: nudge(v) if k != "centre" else v for k, v in cands.items()}

    base_cost, base_busy, base_lum = _rect_cost(view, scale, (cx - w / 2.0, default_y - h / 2.0, cx + w / 2.0, default_y + h / 2.0))
    if base_busy <= BUSY_LO and base_lum <= 0.35:
        return default_y
    best_y, best_cost = default_y, base_cost
    for name in ("centre", "lower", "upper"):
        y = cands.get(name)
        if y is None or not ok(y):
            continue
        c, _b, _l = _rect_cost(view, scale, (cx - w / 2.0, y - h / 2.0, cx + w / 2.0, y + h / 2.0))
        if c < best_cost - 1e-9:
            best_y, best_cost = y, c
    if best_y != default_y and best_cost <= 0.7 * base_cost:
        _STATS["moves"] += 1
        return best_y
    return default_y


SIDE_SHIFT = 0.12   # of the frame's width: how far a low word may move sideways to clear a small pinned rectangle (the notice) before it is moved up instead


def low_place(fr: Any, box: Rect, cx: float, w: float, h: float, avoid: Sequence[Rect], floor_y: float) -> Tuple[float, float]:
    """R451 (N3): (centre x, centre y) of a big word in the LOWER band of the safe `box`: as low as it goes. A pinned rectangle in its way (`avoid`: the notice, the credit, the watermark) is cleared SIDEWAYS when a
    shift of at most SIDE_SHIFT of the frame does it (the small notice at the left), else by moving the word up; never above `floor_y`. For a picture of people: faces are in the upper and middle part of such
    pictures, and the project never looks for a face (no detector), so the number simply does not go there."""
    from . import text_fit
    gap, clear = 24.0, 12.0
    y = box[3] - gap - h / 2.0

    def rect_at(xx: float, yy: float) -> Rect:
        return (xx - w / 2.0, yy - h / 2.0, xx + w / 2.0, yy + h / 2.0)

    for _ in range(4):
        hit = next((a for a in avoid if text_fit.overlaps(rect_at(cx, y), a, gap=clear)), None)
        if hit is None:
            break
        r = rect_at(cx, y)
        right, left = hit[2] + clear + 0.5 - r[0], r[2] - (hit[0] - clear - 0.5)   # the shift that clears it to the right, to the left
        if (hit[0] + hit[2]) / 2.0 < cx and 0 < right <= SIDE_SHIFT * fr.W and r[2] + right <= fr.W - gap:
            cx += right
        elif (hit[0] + hit[2]) / 2.0 >= cx and 0 < left <= SIDE_SHIFT * fr.W and r[0] - left >= gap:
            cx -= left
        else:
            y = hit[1] - clear - h / 2.0 - 0.5
    return cx, max(y, floor_y)


def mid_view(src: Image.Image, box: Tuple[float, float, float, float], width: int = 240) -> Image.Image:
    """A small picture (`width` px wide) of the part `box` of `src` that the frame shows at mid-phase: the picture the placement is decided on. Cached on the source picture (a pure function of it)."""
    key = (width, tuple(round(v, 1) for v in box))
    cache = getattr(src, "_vmk_tc_views", None)
    if cache is None:
        cache = {}
        try:
            src._vmk_tc_views = cache   # type: ignore[attr-defined]
        except Exception:   # noqa: BLE001
            return _make_view(src, box, width)
    got = cache.get(key)
    if got is None:
        if len(cache) > 6:
            cache.clear()
        got = cache[key] = _make_view(src, box, width)
    return got


def _make_view(src: Image.Image, box: Tuple[float, float, float, float], width: int) -> Image.Image:
    bw, bh = max(1.0, box[2] - box[0]), max(1.0, box[3] - box[1])
    return src.resize((width, max(2, int(round(width * bh / bw)))), Image.BILINEAR, box=box)


# ----------------------------------------------------------------------------- R440 (D12): the caption chip
# The owner's screenshot (a light globe map under the karaoke caption): the dark chip is a fixed 80 to 88 percent glass, so over a pale picture its own colour lifts and the three word states (spoken: white; being spoken:
# the theme's accent; still to come: white at 50 percent) lose contrast, the accent blue most of all (it was meant for the dark midnight panel, 2.8:1 on the paper theme's glass). The same measure as above decides what to do,
# with the smallest darkening that works: the chip is as opaque as the BRIGHTEST pixel under it needs (never lighter than the theme's own glass), and the accent and the not-yet-spoken ink are lifted just far enough that
# every state reaches 4.5:1 against that worst pixel. A dark chip is enough on any picture (at 94 percent even pure white behind it leaves the glass darker than 0.05 relative luminance), so no light chip is needed.
CHIP_MAX = 0.94
CHIP_STEP = 0.02          # the chip's opacity is quantised: a picture that moves behind it does not make the chip flicker
UP_ALPHA_MAX = 0.8        # the not-yet-spoken ink, at 50 percent in the theme, is raised no further than this
_CHIPS: Dict[Tuple[Any, ...], "ChipPlan"] = {}


@dataclass(frozen=True)
class ChipPlan:
    chip_a: float                          # opacity of the chip fill at full strength
    current: Tuple[int, int, int]          # the colour of the word being spoken (the theme's accent, lifted towards white as far as needed)
    up_alpha: float                        # opacity of the ink of the words still to come
    reached: bool                          # every state reaches the target against the worst pixel
    worst: Tuple[float, float, float]      # the brightest colour under the chip, before the chip


def _mix(a: Sequence[float], b: Sequence[float], t: float) -> Tuple[float, float, float]:
    return tuple((1.0 - t) * x + t * y for x, y in zip(a[:3], b[:3]))   # type: ignore[return-value]


def chip_states(bg: Sequence[float], ink: Sequence[float], accent: Sequence[float], up_alpha: float) -> Tuple[float, float, float]:
    """Contrast of (spoken, being spoken, still to come) ink against the chip colour `bg`."""
    lb = lum_rgb(bg)
    return (ratio(lum_rgb(ink), lb), ratio(lum_rgb(accent), lb), ratio(lum_rgb(_mix(bg, ink, up_alpha)), lb))


def solve_chip(worst: Sequence[float], chip_rgb: Sequence[float], a0: float, ink: Sequence[float], accent: Sequence[float], up0: float = 0.5, target: float = TARGET_SMALL) -> ChipPlan:
    """The least opaque chip (from `a0` up to CHIP_MAX, in CHIP_STEP steps) whose colour over the worst pixel gives the spoken and the not-yet-spoken ink `target` x 1.05; then the accent lifted towards the ink just far enough."""
    need = target * 1.05
    steps = int(round((CHIP_MAX - a0) / CHIP_STEP)) + 1 if a0 < CHIP_MAX else 1
    a = a0
    bg = _mix(worst, chip_rgb, a)
    for k in range(max(1, steps)):
        a = min(CHIP_MAX, a0 + k * CHIP_STEP) if a0 < CHIP_MAX else a0
        bg = _mix(worst, chip_rgb, a)
        s, _c, u = chip_states(bg, ink, accent, up0)
        if s >= need and u >= need:
            break
    up = up0
    while chip_states(bg, ink, accent, up)[2] < need and up < UP_ALPHA_MAX - 1e-9:
        up = min(UP_ALPHA_MAX, up + 0.05)
    cur = tuple(accent[:3])
    for k in range(0, 21):
        cur = _mix(accent, ink, k / 20.0)
        if ratio(lum_rgb(cur), lum_rgb(bg)) >= need:
            break
    s, c, u = chip_states(bg, ink, cur, up)
    return ChipPlan(math.ceil(a * 1000.0 - 1e-9) / 1000.0, tuple(int(round(v)) for v in cur), round(up, 3), min(s, c, u) >= target, tuple(float(v) for v in worst))   # type: ignore[arg-type]


def chip_plan_for(im: Image.Image, box: Tuple[float, float, float, float], unit: float, chip_rgba: Sequence[int], ink: Sequence[int], accent: Sequence[int], up0: float = 0.5) -> ChipPlan:
    """The plan for the caption chip drawn at `box` (canvas pixels) over `im`: measured on the picture under it (the same reduced region measure as `plan_for`), cached on the region's own bytes."""
    x0, y0, x1, y1 = (max(0, int(box[0])), max(0, int(box[1])), min(im.width, int(box[2]) + 1), min(im.height, int(box[3]) + 1))
    a0 = float(chip_rgba[3]) / 255.0 if len(chip_rgba) > 3 else 1.0
    if x1 - x0 < 2 or y1 - y0 < 2:
        return solve_chip((0.0, 0.0, 0.0), chip_rgba, a0, ink, accent, up0)
    small = im.convert("RGB").crop((x0, y0, x1, y1)).reduce(_k(unit)) if im.mode != "RGB" else im.crop((x0, y0, x1, y1)).reduce(_k(unit))
    key = (small.size, zlib.crc32(small.tobytes()), tuple(chip_rgba), tuple(ink), tuple(accent), round(up0, 2))
    got = _CHIPS.get(key)
    if got is not None:
        return got
    worst, _hi_lum, _busy = region_stats(small)
    p = solve_chip(worst, chip_rgba, a0, ink, accent, up0)
    if len(_CHIPS) > 512:
        _CHIPS.clear()
    _CHIPS[key] = p
    return p
