import math
from typing import Any, Dict, List

from ..canvas import Canvas, with_alpha
from .. import headline_motion as hm
from ..easing import count_up, ease_out_back, ease_out_cubic, ease_out_expo, progress, reveal_times
from ..theme import Theme
from .base import SceneCtx, format_number, heading, parse_number


# ------------------------------------------------------------------ title
def title_cues(props: Dict[str, Any], dur: float) -> List[float]:
    return [0.15]


def draw_title(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    title = str(props.get("title", "")).strip()
    sub = str(props.get("subtitle", "")).strip()
    fr = ctx.frame
    cx = fr.cx
    land = fr.landscape
    cw = 1480 if land else fr.W - 2 * fr.margin_x
    ch = ctx.bottom - ctx.top
    size, lines = cv.fit_text(title, "bold", cw, 480 if land else ch * 0.6, 124 if land else 124 * fr.type_scale, 28 if land else 40)
    line_h = size * 1.14
    block_h = len(lines) * line_h
    y0 = (ctx.bottom + ctx.top) / 2 - block_h / 2 - (36 if sub else 0)
    for li, line in enumerate(lines):   # the title comes in as one calm motion, line by line at most, never word by word (engine/headline_motion.py)
        hm.text(cv, cx, y0 + li * line_h, line, "bold", size, th.title or th.text, lt, li, len(lines), anchor="ma")   # (th.title: a branded video's title colour, docs/BRAND_KIT.md; None = the text colour as always)
    t_after = hm.SECONDARY_DELAY_S
    bw = (280 if land else 320) * ease_out_expo(progress(lt, t_after, 0.7))
    by = y0 + block_h + 22
    cv.rrect(cx - bw / 2, by, bw, 10, 5, fill=th.accent)
    if sub:
        p = ease_out_cubic(progress(lt, t_after + 0.15, 0.6))
        sub_size, sub_lines = cv.fit_text(sub, "regular", 1300 if land else cw, 160 if land else ch * 0.22, 48 if land else 54, 30)
        for i, line in enumerate(sub_lines):
            cv.text(cx, by + 44 + i * sub_size * 1.3 + (1 - p) * 16, line, "regular", sub_size, with_alpha(th.muted, p), anchor="ma")


# ------------------------------------------------------------------ bullets
def bullets_cues(props: Dict[str, Any], dur: float) -> List[float]:
    items = list(props.get("items") or [])[:6]
    return reveal_times(len(items), dur, props.get("cues"))


def draw_bullets(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    """The styled list (scenes/list_scenes.py): `style` and `accent` props, the default look when they are missing or unknown."""
    if props.get("diagram_v3"):   # R541: the list in the diagram v3 system (engine/diagram_v3_plan.py marks it only with the knob `diagram_v3_on`)
        from . import diagram_v3

        if diagram_v3.draw_list(cv, props, lt, dur, th, ctx):
            return
    from .list_scenes import draw

    draw(cv, props, lt, dur, th, ctx)


# ------------------------------------------------------------------ stat
RING_R, RING_STROKE, RING_CLEAR = 300, 26, 30


def ring_radius(ctx: SceneCtx) -> float:
    """The percentage ring's radius for the frame: 300 landscape; bigger in tall frames, smaller in the squat square one."""
    fr = ctx.frame
    if fr.landscape:
        return RING_R
    ch = ctx.bottom - ctx.top
    return max(200.0, min(390.0, (ch - 230) / 2, (fr.W - 2 * fr.margin_x) / 2 - 20))


def ring_text_size(cv: Canvas, text: str, ring_r: float = RING_R) -> float:
    """The largest font size at which `text` sits wholly inside the ring: its bounding-box corners stay within the ring's inner circle, with clear space.
    Sized for the FINAL text, so the number does not change size while it counts up."""
    inner = ring_r - RING_STROKE / 2 - RING_CLEAR
    size = 200.0
    while size > 40:
        if math.hypot(cv.measure(text, "bold", size) / 2, size * 0.78 / 2) <= inner:
            return size
        size -= 4
    return 40.0


def stat_cues(props: Dict[str, Any], dur: float) -> List[float]:
    return [0.2, 0.2 + 1.3]


def is_calendar_year(parsed, value: str) -> bool:
    """True when a stat's value is a year or a decade rather than an amount: a whole number from 1000 to 2100 written without separators, alone or followed by 's'
    ("1969", "1970s", "2024 "). "1,250", "1500 km", "$2000" and "2000%" are amounts and still count."""
    pre, val, dec, suf, _comma = parsed
    if pre.strip() or dec or not (1000 <= val <= 2100) or float(val) != int(val):
        return False
    digits = "".join(ch for ch in str(value) if ch.isdigit())
    return len(digits) == 4 and str(int(val)) in str(value) and suf.strip().lower() in ("", "s")


def draw_stat(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    # The count starts with the scene. It used to wait for the narration to name the number and showed a dim "0 billion" for seconds, which reads as the claim
    # "zero". Now it counts at once from 20% of the value (easing out over ~1.5 s, then holding the exact figure) and the label is there with it.
    dim = 1.0
    value = str(props.get("value", "")).strip()
    label = str(props.get("label", "")).strip()
    fr = ctx.frame
    cx = fr.cx
    land = fr.landscape
    cw = 1200 if land else (fr.W - 2 * fr.margin_x) * 0.94
    ring_r = ring_radius(ctx)
    cy = (ctx.bottom + ctx.top) / 2 - 40
    lab_size, lab_lines = cv.fit_text(label, "semibold", 1300 if land else cw, 150 if land else 190, 54 if land else 54 * fr.type_scale, 32) if label else (0, [])
    lab_h = len(lab_lines) * lab_size * 1.25
    parsed = parse_number(value)
    if parsed and any(ch.isdigit() for ch in parsed[0] + parsed[3]):
        parsed = None   # "1 in 5", "10 in 2020": more than one number, so it is shown as written, not counted
    if parsed and is_calendar_year(parsed, value):
        parsed = None   # a year or a decade ("1970s", "1912", "2024") is a name, not a quantity: counting up to it showed "1912s" on the way (seen on QA)
    count_p = count_up(lt, dur)   # 0.2 -> 1.0 at once, eased out, exact value held
    if parsed:
        pre, val, dec, suf, comma = parsed
        shown = f"{pre}{format_number(val * count_p, dec, comma)}{suf}"
        is_pct = suf.strip().startswith("%") and 0 <= val <= 100
    else:
        shown, is_pct, val = value, False, 0.0
        count_p = ease_out_cubic(progress(lt, 0.0, 0.5))
    if not land:      # sized from the FINAL text (it must fit the frame's width and stay put while it counts up), the number and its label centred as one group
        final_txt = f"{pre}{format_number(val, dec, comma)}{suf}" if parsed else value
        if is_pct:
            cy = (ctx.top + ctx.bottom) / 2 - (2 * ring_r + RING_STROKE + 34 + lab_h) / 2 + ring_r + RING_STROKE / 2
        else:
            size_f = 250 * fr.type_scale * 1.1
            while size_f > 80 and cv.measure(final_txt, "bold", size_f) > cw:
                size_f -= 4
            cy = (ctx.top + ctx.bottom) / 2 - (size_f * 0.8 + 46 + lab_h) / 2 + size_f * 0.4

    if is_pct:
        r = ring_r
        cv.arc(cx, cy, r, 0, 360, with_alpha(th.card_outline, 1.0) if th.name != "paper" else (31, 41, 55, 40), RING_STROKE)
        sweep = 360 * (val / 100.0) * count_p
        if sweep > 1:
            cv.arc(cx, cy, r, -90, -90 + sweep, th.accent + (255,), RING_STROKE)
        final = f"{pre}{format_number(val, dec, comma)}{suf}"
        size = ring_text_size(cv, final, ring_r)
    else:
        size = cv.fit_text(shown, "bold", cw, 300, 250, 80)[0] if land else size_f
    a_n, rise_n = hm.enter(lt)   # the figure and its label come in with the same fixed headline motion (no frame changes the opacity by more than 0.1)
    cv.text(cx, cy, shown, "bold", size, with_alpha(th.text, a_n * dim), anchor="mm", dy=hm.dy(rise_n, size))
    if label:
        lines = lab_lines
        base = cy + ((330 if land else ring_r + RING_STROKE / 2 + 34) if is_pct else (190 if land else size * 0.4 + 46))
        for i, line in enumerate(lines):
            hm.text(cv, cx, base + i * lab_size * 1.25, line, "semibold", lab_size, th.muted, lt, min(i + 1, 2), 3, anchor="ma")


# ------------------------------------------------------------------ quote
def quote_cues(props: Dict[str, Any], dur: float) -> List[float]:
    return [0.2]


def draw_quote(cv: Canvas, props: Dict[str, Any], lt: float, dur: float, th: Theme, ctx: SceneCtx) -> None:
    text = str(props.get("text", "")).strip()
    who = str(props.get("attribution", "")).strip()
    fr = ctx.frame
    land = fr.landscape
    tx = 240 if land else fr.margin_x + 4          # text left edge; landscape hangs the opening mark to its left, other shapes stack it above
    cw = 1380 if land else fr.W - 2 * fr.margin_x - 8
    ch = ctx.bottom - ctx.top
    size, lines = cv.fit_text(text, "semibold", cw, 470 if land else ch - 330, 70 if land else 70 * fr.type_scale, 34, line_h=1.28)
    line_h = size * 1.28
    block_h = len(lines) * line_h + (80 if who else 0)
    y0 = (ctx.bottom + ctx.top) / 2 - block_h / 2 + (50 if land else 100)
    a0, rise0 = hm.enter(lt)
    if land:
        cv.text(150, y0 - 20, "“", "bold", 260, with_alpha(th.accent, 0.9 * a0), anchor="ls", dy=hm.dy(rise0, 120))
    else:
        cv.text(tx - 6, y0 + 20, "“", "bold", 300, with_alpha(th.accent, 0.9 * a0), anchor="ls", dy=hm.dy(rise0, 120))
    for li, line in enumerate(lines):   # the whole quote comes in as one motion (line by line at most): it never waits for the narrator and never shows half a word
        hm.text(cv, tx, y0 + li * line_h, line, "semibold", size, th.text, lt, li, len(lines))
    if who:
        a = ease_out_cubic(progress(lt, hm.SECONDARY_DELAY_S, 0.5))
        cv.rrect(tx, y0 + len(lines) * line_h + 30, 60, 6, 3, fill=with_alpha(th.accent, a))
        cv.text(tx + 80, y0 + len(lines) * line_h + 10, who if land else cv.wrap(who, "regular", 40 * fr.type_scale, cw - 80)[0], "regular", 40 if land else 40 * fr.type_scale, with_alpha(th.muted, a))
