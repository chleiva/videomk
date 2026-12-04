"""R426 (docs/STYLE_ROW_R426.md, plan docs/VISUAL_QUALITY_R423.md sections 3.2 and 3.4): the OVERLAY VOCABULARY of the visual styles, drawn at render time from the scene's `overlay` prop.

    props["overlay"] = {"style": "editorial" | "documentary" | "social", "calm": bool,
                        "title": "left" | "pop",                                   a title scene over its backdrop: kicker, title, rule, subtitle (replaces the centred layout)
                        "kicker": "KEY NUMBER",                                    a small label above a stat, quote, counter or definition
                        "panel": true,                                             a glass panel under a list of at most 5 items
                        "lt": {"v": "strap" | "plain" | "chip", "a": line, "b": line2},   a lower third on a picture or a clip (name, place, date)
                        "ch": {"v": "plate" | "full" | "sticker", "n": 2, "k": "CHAPTER 2", "t": title, "s": seconds}}   a chapter header
It is chosen at PLAN time by engine/style_plan.py (deterministic, no model); nothing here runs for a scene without the prop, and a scene without it is drawn exactly as before.

Rules (owner, R408: "text fit must be deterministically perfect"):
  * every piece of text is laid out by engine/text_fit.py (`fit_block`, `fit_line`, `verify`): the layout functions are pure (a `measure(text, size)` and the frame in, rectangles out), so a test proves every
    rectangle lies inside the frame's safe box (`safe_box`: the content box above the caption band, minus the platform-button strip) for every style, aspect and language, in every frame of the entrance;
  * contrast is by construction: text sits on a dark glass of at least `STRAP_ALPHA` (lower third, chapter plate, kicker) or `GLASS_ALPHA` (panel) over the WORST backdrop (pure white shows through at
    1 - alpha), and the ink is chosen so the contrast stays at least 4.5:1 there (`worst_contrast`); a chip or sticker takes the ink (white or near-black) that reads best on its own colour;
  * motion is the engine's one headline motion (engine/headline_motion.py: opacity and a small settle, a pure function of the scene time); `calm` (the app asked for reduced motion) draws everything at
    rest, only fading;
  * the watermark and the captions are not touched: they are drawn by the final stage and by the caption layer, outside the safe box used here.
"""
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter

from . import headline_motion as hm, text_fit
from .backdrop import contrast
from .canvas import Canvas, with_alpha
from .easing import ease_out_cubic, progress, smoothstep
from .frame import Frame
from .theme import Theme

STYLES = ("editorial", "documentary", "social")
PANEL_RGB = (10, 14, 32)
STRAP_ALPHA = 0.78        # the dark glass behind a lower third, a chapter plate and a kicker
GLASS_ALPHA = 0.72        # the glass panel under a list
INK = (248, 250, 252)
INK_SOFT = (214, 222, 233)
INK_DARK = (14, 16, 24)
MIN_CONTRAST = 4.5
EDGE = (255, 255, 255)
LT_BOTTOM_GAP = 14.0      # design units between a lower third and the bottom of the safe box (the caption band starts below it)
LT_AVOID_GAP = 20.0       # clear space between a lower third and the locator inset of the same scene
LT_MIN_W = 320.0          # the narrowest lower third worth drawing
ENTER_S = 0.45
EXIT_S = 0.35
Rect = Tuple[float, float, float, float]


def valid(ov: Any) -> bool:
    return isinstance(ov, dict) and ov.get("style") in STYLES


# ----------------------------------------------------------------------------- contrast
def worst_bg(alpha: float, rgb: Tuple[int, int, int] = PANEL_RGB) -> Tuple[int, int, int]:
    """The brightest a glass of `alpha` over ANY picture can look: the glass over pure white."""
    return tuple(int(round(rgb[i] * alpha + 255.0 * (1.0 - alpha))) for i in range(3))   # type: ignore[return-value]


def worst_contrast(ink: Tuple[int, int, int], alpha: float, rgb: Tuple[int, int, int] = PANEL_RGB) -> float:
    return contrast(ink, worst_bg(alpha, rgb))


def ink_for(bg: Tuple[int, int, int]) -> Tuple[int, int, int]:
    """White or near-black, whichever reads better on `bg`."""
    return INK if contrast(INK, bg) >= contrast(INK_DARK, bg) else INK_DARK


def chip_colors(th: Theme) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    """(fill, ink) of a chip or sticker: the theme's accent when one of the two inks reads at 4.5:1 on it, else the dark glass with the soft ink (an accent that is mid-tone never carries text)."""
    for c in (th.accent, th.accent2):
        ink = ink_for(c)
        if contrast(ink, c) >= MIN_CONTRAST:
            return tuple(c), ink   # type: ignore[return-value]
    return PANEL_RGB, INK


# ----------------------------------------------------------------------------- geometry
def safe_box(fr: Frame, captions: bool = True) -> Rect:
    """The box overlays may use: the content box above the caption band, less the platform-button strip on the right (9:16)."""
    x0, y0, x1, y1 = fr.box(captions)
    return (float(x0), float(y0), float(x1 - fr.right_reserve), float(y1))


def _w(fr: Frame, landscape: float, other: float) -> float:
    return landscape if fr.landscape else other


def _upper(s: str) -> str:
    return s.upper() if s else s


def _latin(s: str) -> bool:
    return all(ord(c) < 0x250 or c in "’‘“”–—…" for c in s)


def _fits(measure, lines: List[str], size: float, max_w: float) -> bool:
    return all(measure(l, size) <= max_w + 0.5 for l in lines)


def layout_lower_third(measure_b, measure_r, fr: Frame, captions: bool, a: str, b: str = "", variant: str = "strap", avoid: Optional[Rect] = None, small: bool = False) -> Optional[Dict[str, Any]]:
    """The lower third: {rect, bar, pad, l1, l2}. `a` is the name line, `b` the place or date under it. Bottom left of the safe box, just above the caption band; at most 62 percent of the width in
    landscape, the whole safe width otherwise. None when there is nothing to say, or when `avoid` (the R425 locator inset and its label, in the same corner) leaves it less than LT_MIN_W of room."""
    if small:   # R451 (N2): the notice alone, in the size and weight of a lower third's second line (a scene whose big word is its content)
        return _lower_third(measure_b, measure_r, fr, captions, a, "", variant, None, small=True)
    lay = _lower_third(measure_b, measure_r, fr, captions, a, b, variant, None)
    if lay is None or avoid is None or not text_fit.overlaps(lay["rect"], avoid, gap=LT_AVOID_GAP):
        return lay
    room = avoid[0] - LT_AVOID_GAP - safe_box(fr, captions)[0]
    if room < LT_MIN_W:
        return None
    lay = _lower_third(measure_b, measure_r, fr, captions, a, b, variant, room)
    return None if lay is None or text_fit.overlaps(lay["rect"], avoid, gap=LT_AVOID_GAP - 1.0) else lay


def _lower_third(measure_b, measure_r, fr: Frame, captions: bool, a: str, b: str, variant: str, max_w: Optional[float], small: bool = False) -> Optional[Dict[str, Any]]:
    a = " ".join(str(a or "").split())
    b = " ".join(str(b or "").split())
    if not a:
        return None
    x0, y0, x1, y1 = safe_box(fr, captions)
    avail = (x1 - x0) * _w(fr, 0.62, 1.0)
    if max_w is not None:
        avail = min(avail, max_w)
    chip = variant == "chip"
    pad = 22.0 if not chip else 24.0
    bar = 8.0 if variant == "strap" else 0.0
    gap = 16.0 if bar else 0.0
    if small:   # R451: one regular line of the second line's size on a slimmer strap
        pad, bar, gap = (14.0 if not chip else 18.0), (5.0 if bar else 0.0), (12.0 if bar else 0.0)
    lead = pad * 0.6 if bar else pad   # the space before the accent bar (or before the text, without one)
    inner = avail - lead - bar - gap - pad
    if chip:
        a = _upper(a)
        b = ""
    m1 = measure_r if small and not chip else measure_b
    s1, t1, _ = text_fit.fit_line(m1, a, max_w=inner, size=((52.0 if chip else 44.0) * (0.62 if small else 1.0)) * min(fr.type_scale, 1.2), min_size=20.0 if small else 24.0, where="overlay.lt1")
    out: Dict[str, Any] = {"variant": variant, "pad": pad, "bar": bar, "gap": gap, "lead": lead, **({"small": True} if small else {})}
    w1 = m1(t1, s1)
    h = pad + s1 * 1.2
    wmax = w1
    l2 = None
    if b:
        s2, t2, _ = text_fit.fit_line(measure_r, b, max_w=inner, size=max(20.0, s1 * 0.62), min_size=20.0, where="overlay.lt2")
        l2 = (t2, s2)
        wmax = max(wmax, measure_r(t2, s2))
        h += 6 + s2 * 1.25
    h += pad if not chip else pad * 0.7
    if chip:
        h = s1 * 1.2 + pad * 1.2
    w = min(avail, lead + bar + gap + wmax + pad)
    w = max(w, min(avail, 240.0)) if not small else w
    x, y = x0, y1 - LT_BOTTOM_GAP - h
    out.update({"rect": (x, y, x + w, y + h), "l1": (t1, s1), "l2": l2, "tx": x + lead + bar + gap, "ty": y + (pad if not chip else pad * 0.6)})
    return out


def layout_chapter(measure_b, measure_r, fr: Frame, captions: bool, kicker: str, title: str, variant: str = "plate", side: str = "") -> Optional[Dict[str, Any]]:
    """The chapter header: {rect, kicker, title lines}. Plate (editorial): top left, at most half the width (landscape); full (documentary): wide, large type; sticker (social): a centred chip near the top."""
    title = " ".join(str(title or "").split())
    kicker = " ".join(str(kicker or "").split())
    if not title and not kicker:
        return None
    x0, y0, x1, y1 = safe_box(fr, captions)
    bw = x1 - x0
    ts = fr.type_scale
    out: Dict[str, Any] = {"variant": variant}
    if variant == "sticker":
        txt = _upper(title or kicker)
        pad = 26.0
        res = text_fit.fit_block(measure_b, txt, max_w=bw * 0.9 - 2 * pad, max_h=210.0, start=56.0 * ts, min_size=28.0, line_height=1.1, max_lines=2, where="overlay.ch_sticker")
        w = min(bw * 0.9, res.width + 2 * pad)
        h = res.height + 1.1 * pad
        x = (x0 + x1) / 2 - w / 2
        y = y0 + _w(fr, 24.0, 36.0)
        out.update({"rect": (x, y, x + w, y + h), "title": res, "pad": pad, "tx": (x0 + x1) / 2, "ty": y + 0.55 * pad, "kicker": None, "bar": 0.0})
        return out
    full = variant == "full"
    pad = 28.0 if full else 22.0
    bar = 10.0 if full else 6.0
    gap = 18.0
    lead = pad * 0.6
    max_w = bw * (_w(fr, 0.8, 1.0) if full else _w(fr, 0.5, 0.92))
    inner = max_w - lead - bar - gap - pad
    ks = 28.0 if full else 24.0
    kk = None
    if kicker:
        ksz, ktxt, _ = text_fit.fit_line(measure_b, _upper(kicker), max_w=inner, size=ks * min(ts, 1.15), min_size=18.0, where="overlay.ch_k")
        kk = (ktxt, ksz)
    th_start = (76.0 if full else 46.0) * (ts if not fr.landscape else 1.0)
    res = text_fit.fit_block(measure_r, title, max_w=inner, max_h=(210.0 if full else 130.0), start=th_start, min_size=(36.0 if full else 26.0), line_height=1.14, max_lines=2, where="overlay.ch_title") if title else None
    h = 2 * pad
    wmax = 0.0
    if kk:
        h += kk[1] * 1.25
        wmax = max(wmax, measure_b(kk[0], kk[1]))
    if res is not None:
        h += (8.0 if kk else 0.0) + res.height
        wmax = max(wmax, res.width)
    w = min(max_w, lead + bar + gap + wmax + pad)
    x = x1 - w if side == "r" else x0   # R440 (D9): a map scene draws its own title chip at the top left: its chapter header sits at the top right
    y = y0 + (_w(fr, 18.0, 28.0) if not full else _w(fr, 36.0, 48.0))
    out.update({"rect": (x, y, x + w, y + h), "kicker": kk, "title": res, "pad": pad, "bar": bar, "gap": gap, "lead": lead, "tx": x + lead + bar + gap, "ty": y + pad})
    return out


def layout_kicker(measure_b, fr: Frame, captions: bool, text: str) -> Optional[Dict[str, Any]]:
    """The small label: a pill at the top left of the safe box."""
    text = " ".join(str(text or "").split())
    if not text:
        return None
    x0, y0, x1, y1 = safe_box(fr, captions)
    pad_x, pad_y = 20.0, 11.0
    size, t, _ = text_fit.fit_line(measure_b, _upper(text), max_w=(x1 - x0) * 0.6 - 2 * pad_x - 22.0, size=26.0 * min(fr.type_scale, 1.15), min_size=18.0, where="overlay.kicker")
    w = 22.0 + measure_b(t, size) + 2 * pad_x
    h = size * 1.2 + 2 * pad_y
    x, y = x0, y0 + _w(fr, 12.0, 16.0)
    return {"rect": (x, y, x + w, y + h), "text": (t, size), "pad_x": pad_x, "tx": x + pad_x + 22.0, "ty": y + h / 2}


def layout_title(measure_b, measure_r, fr: Frame, captions: bool, title: str, subtitle: str, kicker: str, variant: str) -> Optional[Dict[str, Any]]:
    """A title scene over its backdrop. `left`: kicker pill, the title, an accent rule and the subtitle, as one block at the bottom left; `pop`: the title in capitals, centred, its last line on a chip."""
    title = " ".join(str(title or "").split())
    if not title:
        return None
    subtitle = " ".join(str(subtitle or "").split())
    x0, y0, x1, y1 = safe_box(fr, captions)
    bw, bh = x1 - x0, y1 - y0
    ts = fr.type_scale
    _s, _dx, rise = hm.max_excursion(120.0)
    exc = text_fit.Excursion(slide_y=rise)
    if variant == "pop":
        txt = _upper(title)
        pad = 22.0
        res = text_fit.fit_block(measure_b, txt, max_w=bw * 0.92 - 2 * pad, max_h=bh * 0.6, start=(132.0 if fr.landscape else 120.0 * ts), min_size=44.0, line_height=1.08, max_lines=3, excursion=exc, where="overlay.title_pop")
        h = res.height
        top = y0 + (bh - h) / 2 - (30.0 if subtitle else 0.0)
        sub = None
        if subtitle:
            sub = text_fit.fit_block(measure_r, subtitle, max_w=bw * 0.8, max_h=100.0, start=40.0 * min(ts, 1.15), min_size=24.0, max_lines=2, excursion=exc, where="overlay.title_pop_sub")
        return {"variant": "pop", "title": res, "top": top, "cx": (x0 + x1) / 2, "pad": pad, "sub": sub, "sub_top": top + h + 26.0, "excursion": exc, "safe": (x0, y0, x1, y1), "weight": "bold"}
    mb = measure_b
    max_w = bw * _w(fr, 0.74, 1.0)
    kk = layout_kicker(mb, fr, captions, kicker) if kicker else None
    sub = None
    sub_h = 0.0
    if subtitle:
        sub = text_fit.fit_block(measure_r, subtitle, max_w=max_w, max_h=110.0, start=_w(fr, 44.0, 46.0 * ts), min_size=26.0, max_lines=2, excursion=exc, where="overlay.title_sub")
        sub_h = 26.0 + sub.height
    k_h = (kk["rect"][3] - kk["rect"][1] + 22.0) if kk else 0.0
    rule_h = 8.0 + 24.0
    max_h = bh - 40.0 - sub_h - k_h - rule_h
    res = text_fit.fit_block(mb, title, max_w=max_w, max_h=max(120.0, max_h), start=_w(fr, 112.0, 104.0 * ts), min_size=40.0, line_height=1.1, max_lines=3, excursion=exc, where="overlay.title_left")
    total = k_h + res.height + rule_h + sub_h
    top = y1 - 28.0 - total
    if kk:   # the pill sits right above the title block, not at the top of the box
        dy = top - kk["rect"][1]
        r = kk["rect"]
        kk = {**kk, "rect": (r[0], r[1] + dy, r[2], r[3] + dy), "ty": kk["ty"] + dy}
    return {"variant": "left", "title": res, "kicker": kk, "top": top, "x": x0, "k_h": k_h, "rule_y": top + k_h + res.height + 24.0, "sub": sub, "sub_top": top + k_h + res.height + rule_h + 26.0,
            "excursion": exc, "safe": (x0, y0, x1, y1), "weight": "bold", "max_w": max_w}


def layout_panel(fr: Frame, captions: bool) -> Rect:
    """The glass panel under a list: the content box, a little wider than the text on each side, inside the frame."""
    x0, y0, x1, y1 = fr.box(captions)
    pad = 28.0
    return (max(16.0, x0 - pad), max(16.0, y0 - 6.0), min(fr.W - 16.0, x1 + pad), min(fr.H - 16.0, y1 + 10.0))


# ----------------------------------------------------------------------------- drawing
def _enter(lt: float, delay: float, calm: bool, dur: float = ENTER_S) -> Tuple[float, float]:
    p = progress(lt, delay, dur)
    return smoothstep(p), (0.0 if calm else (1.0 - ease_out_cubic(p)) * hm.HEADLINE_RISE)


def _gate(lt: float, start: float, end: float) -> float:
    """1 between start and end, easing in and out (a header that is on screen for a while)."""
    return smoothstep(progress(lt, start, ENTER_S)) * (1.0 - smoothstep(progress(lt, max(start, end - EXIT_S), EXIT_S)))


@lru_cache(maxsize=16)
def _mask(w: int, h: int, r: int) -> Image.Image:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
    return m


def glass(cv: Canvas, rect: Rect, alpha: float, fill: float = GLASS_ALPHA, r: float = 26.0, outline: bool = True) -> None:
    """Frosted dark glass: what is under the rectangle is blurred (an eighth of the size, so cheap), tinted with the dark glass colour at `fill` and faded in by `alpha`."""
    if alpha <= 0.01:
        return
    X0, Y0, X1, Y1 = cv._s(rect[0]), cv._s(rect[1]), cv._s(rect[2]), cv._s(rect[3])
    X0, Y0, X1, Y1 = max(0, X0), max(0, Y0), min(cv.im.width, X1), min(cv.im.height, Y1)
    if X1 - X0 < 8 or Y1 - Y0 < 8:
        return
    reg = cv.im.crop((X0, Y0, X1, Y1))
    k = 8 if min(reg.size) >= 64 else 2
    soft = reg.reduce(k).filter(ImageFilter.GaussianBlur(2)).resize(reg.size, Image.BILINEAR)
    out = Image.blend(soft, Image.new("RGB", reg.size, PANEL_RGB), fill)
    if alpha < 0.999:
        out = Image.blend(reg, out, alpha)
    cv.im.paste(out, (X0, Y0), _mask(reg.width, reg.height, max(2, cv._s(r))))
    if outline:
        cv.rrect(rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1], r, outline=with_alpha(EDGE, 0.16 * alpha), width=1.5)


def _dark(cv: Canvas, rect: Rect, alpha: float, r: float = 14.0) -> None:
    """A plain dark glass (no blur) for the small strips: the cheapest thing that holds the contrast guarantee."""
    if alpha > 0.01:
        cv.rrect(rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1], r, fill=with_alpha(PANEL_RGB, STRAP_ALPHA * alpha))


def paint_under(cv: Canvas, ov: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: Any) -> None:
    """What sits BEHIND the scene's own drawing: the glass panel of a list."""
    if ov.get("panel"):
        a, _ = _enter(lt, 0.05, True, 0.4)
        glass(cv, layout_panel(ctx.frame, ctx.captions), a)


def _measurers(cv: Canvas):
    mb = lambda t, z: cv.measure(t, "bold", z)        # noqa: E731
    mr = lambda t, z: cv.measure(t, "regular", z)     # noqa: E731
    return mb, mr


def locator_rect(fr: Frame, box: Rect, props: Optional[Dict[str, Any]]) -> Optional[Rect]:
    """Where the R425 locator inset (a small globe with its place label above it) sits on this scene, or None: a lower third keeps clear of it."""
    if not props or not props.get("locator") or props.get("word"):
        return None
    try:
        from .scenes.elements import _locator

        r = _locator.inset_rect(fr, tuple(float(v) for v in box))
    except Exception:   # noqa: BLE001 - no inset module, no inset
        return None
    return None if r is None else (r[0] - 12.0, r[1] - 52.0, r[2] + 12.0, r[3])


def paint_over(cv: Canvas, ov: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: Any, props: Optional[Dict[str, Any]] = None) -> None:
    """What is drawn ON the scene: the kicker, the lower third and the chapter header (each only when the overlay has it). `props` are the scene's own (the locator inset of R425 is kept clear of)."""
    fr, cap, calm = ctx.frame, ctx.captions, bool(ov.get("calm"))
    mb, mr = _measurers(cv)
    if ov.get("kicker"):
        lay = layout_kicker(mb, fr, cap, str(ov["kicker"]))
        if lay:
            _draw_kicker(cv, lay, th, lt, calm)
    lt_ov = ov.get("lt")
    if isinstance(lt_ov, dict) and lt_ov.get("a"):
        lay = layout_lower_third(mb, mr, fr, cap, str(lt_ov.get("a") or ""), str(lt_ov.get("b") or ""), str(lt_ov.get("v") or "strap"), avoid=locator_rect(fr, tuple(ctx.box), props), **({"small": True} if lt_ov.get("sm") else {}))
        if lay:
            _draw_lower_third(cv, lay, th, lt, dur, calm, float(lt_ov.get("t0") or 0.6))
    ch = ov.get("ch")
    if isinstance(ch, dict):
        lay = layout_chapter(mb, mr, fr, cap, str(ch.get("k") or ""), str(ch.get("t") or ""), str(ch.get("v") or "plate"), str(ch.get("side") or ""))
        if lay:
            _draw_chapter(cv, lay, th, lt, dur, calm, float(ch.get("s") or 2.6))


def draw_shot_label(cv: Canvas, lab: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: Any, props: Optional[Dict[str, Any]] = None) -> None:
    """R492 (3): the label of ONE shot of a gallery (`props["labels"][k]` = {"a": name, "b": notice?}), drawn as the lower third of a picture for the time that shot is on screen (`lt` and `dur` are the shot's own)."""
    a = str(lab.get("a") or "")
    if not a:
        return
    mb, mr = _measurers(cv)
    lay = layout_lower_third(mb, mr, ctx.frame, ctx.captions, a, str(lab.get("b") or ""), "strap", avoid=locator_rect(ctx.frame, tuple(ctx.box), props))
    if lay:
        _draw_lower_third(cv, lay, th, lt, dur, False, 0.35)


def _draw_kicker(cv: Canvas, lay: Dict[str, Any], th: Theme, lt: float, calm: bool) -> None:
    a, rise = _enter(lt, 0.15, calm)
    if a <= 0.0:
        return
    x0, y0, x1, y1 = lay["rect"]
    dy = hm.dy(rise, 26.0)
    r = (x0, y0 + dy, x1, y1 + dy)
    _dark(cv, r, a, r=(y1 - y0) / 2)
    cv.ellipse(x0 + lay["pad_x"] + 5, (y0 + y1) / 2 + dy, 5, 5, fill=with_alpha(th.accent, a))
    t, size = lay["text"]
    cv.text(lay["tx"], lay["ty"], t, "bold", size, with_alpha(INK, a), anchor="lm", dy=dy)


def _draw_lower_third(cv: Canvas, lay: Dict[str, Any], th: Theme, lt: float, dur: float, calm: bool, t0: float) -> None:
    end = max(t0 + 1.0, dur - 0.25)
    g = _gate(lt, t0, end)
    if g <= 0.0:
        return
    x0, y0, x1, y1 = lay["rect"]
    v = lay["variant"]
    slide = 0.0 if calm else (1.0 - g) * 18.0
    r = (x0, y0 + slide, x1, y1 + slide)
    if v == "chip":
        fill, ink = chip_colors(th)
        cv.rrect(r[0], r[1], r[2] - r[0], r[3] - r[1], (r[3] - r[1]) / 2.4, fill=with_alpha(fill, g))
        t, s = lay["l1"]
        cv.text((x0 + x1) / 2, (r[1] + r[3]) / 2, t, "bold", s, with_alpha(ink, g), anchor="mm")
        return
    _dark(cv, r, g)
    if lay["bar"]:
        cv.rrect(x0 + lay["lead"], r[1] + lay["pad"] * 0.7, lay["bar"], r[3] - r[1] - lay["pad"] * 1.4, 4, fill=with_alpha(th.accent, g))
    else:
        cv.rrect(x0 + lay["pad"], r[3] - 8, max(60.0, (x1 - x0 - 2 * lay["pad"]) * 0.18), 3, 1.5, fill=with_alpha(th.accent, g))
    t1, s1 = lay["l1"]
    tx, ty = lay["tx"], r[1] + lay["pad"]
    if lay.get("small"):   # R451: the notice alone, as the second line of a lower third is drawn
        cv.text(tx, ty, t1, "regular", s1, with_alpha(INK_SOFT, g), anchor="la")
        return
    cv.text(tx, ty, t1, "bold", s1, with_alpha(INK, g), anchor="la")
    if lay["l2"]:
        t2, s2 = lay["l2"]
        cv.text(tx, ty + s1 * 1.2 + 6, t2, "regular", s2, with_alpha(INK_SOFT, g), anchor="la")


def _draw_chapter(cv: Canvas, lay: Dict[str, Any], th: Theme, lt: float, dur: float, calm: bool, hold: float) -> None:
    start = 0.2
    end = min(max(start + 1.2, dur - 0.3), start + hold)
    g = _gate(lt, start, end)
    if g <= 0.0:
        return
    x0, y0, x1, y1 = lay["rect"]
    slide = 0.0 if calm else (1.0 - g) * 20.0
    v = lay["variant"]
    if v == "sticker":
        fill, ink = chip_colors(th)
        cv.rrect(x0, y0 - slide, x1 - x0, y1 - y0, 22, fill=with_alpha(fill, g))
        res = lay["title"]
        for i, line in enumerate(res.lines):
            cv.text(lay["tx"], y0 - slide + 0.55 * lay["pad"] + i * res.line_h, line, "bold", res.size, with_alpha(ink, g), anchor="ma")
        return
    r = (x0, y0 - slide, x1, y1 - slide)
    _dark(cv, r, g, r=16 if v == "plate" else 20)
    cv.rrect(x0 + lay["lead"], r[1] + lay["pad"] * 0.7, lay["bar"], r[3] - r[1] - lay["pad"] * 1.4, lay["bar"] / 2, fill=with_alpha(th.accent, g))
    y = r[1] + lay["pad"]
    tx = lay["tx"]
    if lay["kicker"]:
        kt, ks = lay["kicker"]
        cv.text(tx, y, kt, "bold", ks, with_alpha(INK_SOFT, g), anchor="la")
        y += ks * 1.25 + 8.0
    res = lay["title"]
    if res is not None:
        for i, line in enumerate(res.lines):
            cv.text(tx, y + i * res.line_h, line, "bold" if v == "full" else "semibold", res.size, with_alpha(INK, g), anchor="la")


def draw_title(cv: Canvas, props: Dict[str, Any], ov: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: Any) -> None:
    """The overlay layout of a title scene (replaces `draw_title` of scenes/text_scenes.py): only called over a backdrop, so the dark ground is guaranteed."""
    fr, cap, calm = ctx.frame, ctx.captions, bool(ov.get("calm"))
    mb, mr = _measurers(cv)
    variant = "pop" if ov.get("title") == "pop" else "left"
    lay = layout_title(mb, mr, fr, cap, str(props.get("title", "")), str(props.get("subtitle", "")), str(ov.get("kicker") or ""), variant)
    if lay is None:
        return
    res = lay["title"]
    n = len(res.lines)

    def line(x, y, s, weight, size, color, i, anchor):
        if calm:
            a, _ = _enter(lt, 0.05, True)
            cv.text(x, y, s, weight, size, with_alpha(color, a), anchor=anchor)
        else:
            hm.text(cv, x, y, s, weight, size, color, lt, i, n, anchor=anchor)

    t_after = hm.SECONDARY_DELAY_S
    if variant == "pop":
        fill, ink = chip_colors(th)
        cx = lay["cx"]
        for i, s in enumerate(res.lines):
            y = lay["top"] + i * res.line_h
            if i == n - 1:   # the highlight chip behind the last line
                a, _ = _enter(lt, 0.1, calm)
                w = cv.measure(s, "bold", res.size)
                cv.rrect(cx - w / 2 - lay["pad"], y + res.size * 0.02, w + 2 * lay["pad"], res.size * 1.06, res.size * 0.2, fill=with_alpha(fill, a))
                line(cx, y, s, "bold", res.size, ink, i, "ma")
            else:
                line(cx, y, s, "bold", res.size, INK, i, "ma")
        if lay["sub"]:
            a, _ = _enter(lt, t_after + 0.15, calm, 0.6)
            for i, s in enumerate(lay["sub"].lines):
                cv.text(cx, lay["sub_top"] + i * lay["sub"].line_h, s, "regular", lay["sub"].size, with_alpha(INK_SOFT, a), anchor="ma")
        return
    kk = lay["kicker"]
    if kk:
        _draw_kicker(cv, kk, th, lt, calm)
    x = lay["x"]
    top = lay["top"] + lay["k_h"]
    for i, s in enumerate(res.lines):
        line(x, top + i * res.line_h, s, "bold", res.size, INK, i, "la")
    a_rule = ease_out_cubic(progress(lt, t_after, 0.7)) if not calm else _enter(lt, t_after, True)[0]
    cv.rrect(x, lay["rule_y"], 140.0 * (a_rule if not calm else 1.0), 8, 4, fill=with_alpha(th.accent, a_rule if calm else 1.0))
    if lay["sub"]:
        a, rise = _enter(lt, t_after + 0.15, calm, 0.6)
        for i, s in enumerate(lay["sub"].lines):
            cv.text(x, lay["sub_top"] + i * lay["sub"].line_h + (0 if calm else (1 - a) * 12), s, "regular", lay["sub"].size, with_alpha(INK_SOFT, a), anchor="la")


# ----------------------------------------------------------------------------- checks (used by the tests and the review tooling)
def problems(ov: Dict[str, Any], props: Dict[str, Any], cv_measure_b, cv_measure_r, fr: Frame, captions: bool = True) -> List[str]:
    """Everything wrong with the layout of this overlay for this frame (empty = proven): every rectangle inside the safe box, the text of every block inside its rectangle, the contrast of every ink
    over the worst backdrop at least 4.5:1, no two overlays on top of each other."""
    out: List[str] = []
    safe = safe_box(fr, captions)
    rects: Dict[str, Rect] = {}

    def check(name: str, rect: Rect) -> None:
        rects[name] = rect
        if not text_fit.inside(rect, safe, tol=1.0):
            out.append(f"{name} {tuple(round(v, 1) for v in rect)} leaves the safe box {tuple(round(v, 1) for v in safe)}")

    if ov.get("kicker"):
        lay = layout_kicker(cv_measure_b, fr, captions, str(ov["kicker"]))
        if lay:
            check("kicker", lay["rect"])
    lt = ov.get("lt")
    if isinstance(lt, dict):
        lay = layout_lower_third(cv_measure_b, cv_measure_r, fr, captions, str(lt.get("a") or ""), str(lt.get("b") or ""), str(lt.get("v") or "strap"), **({"small": True} if lt.get("sm") else {}))
        if lay:
            check("lower_third", lay["rect"])
            for k in ("l1", "l2"):
                if lay.get(k):
                    t, s = lay[k]
                    if lay["tx"] + (cv_measure_b if k == "l1" else cv_measure_r)(t, s) > lay["rect"][2] + 0.5:
                        out.append(f"lower third {k} runs out of its strap")
            if lay["variant"] != "chip":
                for ink in (INK, INK_SOFT):
                    if worst_contrast(ink, STRAP_ALPHA) < MIN_CONTRAST:
                        out.append("lower third contrast")
    ch = ov.get("ch")
    if isinstance(ch, dict):
        lay = layout_chapter(cv_measure_b, cv_measure_r, fr, captions, str(ch.get("k") or ""), str(ch.get("t") or ""), str(ch.get("v") or "plate"), str(ch.get("side") or ""))
        if lay:
            check("chapter", lay["rect"])
    if ov.get("panel"):
        r = layout_panel(fr, captions)
        if not (r[0] >= 0 and r[1] >= 0 and r[2] <= fr.W and r[3] <= fr.H):
            out.append("panel outside the frame")
        if worst_contrast(INK_SOFT, GLASS_ALPHA) < MIN_CONTRAST:
            out.append("panel contrast")
    if ov.get("title") and props.get("title"):
        lay = layout_title(cv_measure_b, cv_measure_r, fr, captions, str(props.get("title", "")), str(props.get("subtitle", "")), str(ov.get("kicker") or ""), "pop" if ov.get("title") == "pop" else "left")
        if lay:
            res = lay["title"]
            if lay.get("kicker"):
                check("title_kicker", lay["kicker"]["rect"])
            if lay["variant"] == "left":
                out += [f"title {p}" for p in text_fit.verify(res, lambda t, z: cv_measure_b(t, z), safe, 0.0, lay["top"] + lay["k_h"], lay["excursion"], frames=((1.0, 0.0, 0.0), (1.0, 0.0, lay["excursion"].slide_y)), align="left", x=lay["x"])]
            else:
                out += [f"title {p}" for p in text_fit.verify(res, lambda t, z: cv_measure_b(t, z), safe, lay["cx"], lay["top"], lay["excursion"], frames=((1.0, 0.0, 0.0), (1.0, 0.0, lay["excursion"].slide_y)))]
            if lay.get("sub"):
                top = lay["sub_top"]
                out += [f"subtitle {p}" for p in text_fit.verify(lay["sub"], lambda t, z: cv_measure_r(t, z), safe, lay.get("cx", 0.0), top, lay["excursion"],
                                                                  frames=((1.0, 0.0, 0.0),), align="left" if lay["variant"] == "left" else "center", x=lay.get("x"))]
    if "kicker" in rects and "lower_third" in rects and text_fit.overlaps(rects["kicker"], rects["lower_third"]):
        out.append("kicker overlaps the lower third")
    if "chapter" in rects and "lower_third" in rects and text_fit.overlaps(rects["chapter"], rects["lower_third"]):
        out.append("chapter header overlaps the lower third")
    if "chapter" in rects and "kicker" in rects and text_fit.overlaps(rects["chapter"], rects["kicker"]):
        out.append("chapter header overlaps the kicker")
    return out
