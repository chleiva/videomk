"""The "hero stage" (R274, Option A, docs/CARTOON_MEDIA_STAGING_2026-11-30.md): how a cartoon scene stages the person's OWN photo or video.

The picture is the hero: the biggest and brightest thing in the frame. The cartoon world is kept but RECEDES behind it (colour x 0.45, soft focus, a light haze of its own sky tint), and the
narrator is a guide that stands next to the screen (beside a vertical or square picture, bottom-aligned with it; under a wide one), smaller than the picture.

Everything here is DATA and pure functions (no model, no network, no clock):
  * `LAYOUT`   the layout table: per frame shape and picture shape (tall / square / wide), where the media region is, where the narrator stands and how tall it is (shares of the frame);
  * `place`    turns the table row into the rectangles of one scene (screen(s), region, figures), from the measured silhouettes of the characters (`SIL`) so that nothing overlaps;
  * `calm`     the one deterministic filter of the receded world (`WORLD`), eased in over `WORLD["ease_s"]` seconds by the scene that needs it.
The presenter (scenes/elements/presenter.py `_media_layout`, `_draw`) calls these; scenes WITHOUT the person's media never come here.

The knob `cartoon_media_layout` ("hero" | "classic", default "hero") is read like the engine's other switches: the PLAN's `cartoon_media_layout` first (timeline.build_timeline copies the
resolved value into the timeline, so a render is a pure function of its timeline), else the environment variable CARTOON_MEDIA_LAYOUT, else "hero". "classic" restores the layout that
existed before (presenter._media_layout's K_MIN / REGION_FRAC rules) without a code change.
"""
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

KNOB = "cartoon_media_layout"
ENV = "CARTOON_MEDIA_LAYOUT"
MODES = ("hero", "classic")
DEFAULT = "hero"


def norm(v: Any) -> Optional[str]:
    s = str(v or "").strip().lower()
    return s if s in MODES else None


def resolve(plan_value: Any = None) -> str:
    """plan value, else the environment, else the default."""
    return norm(plan_value) or norm(os.environ.get(ENV)) or DEFAULT


def mode(ctx: Any = None) -> str:
    """The layout mode of a render: the scene context's (the timeline's) value, else the environment, else the default."""
    return resolve(getattr(ctx, KNOB, None))


# ----------------------------------------------------------------------------- the world that recedes
WORLD = {"sat": 0.45, "blur": 5.0, "haze": 0.22, "ease_s": 0.45}   # colour x 0.45; Gaussian blur 5 design px; 22 % of the sky tint; eased in over 0.45 s (the renderer's own cross-fade is 0.4 s)


def ease(lt: float, hold: bool = False) -> float:
    """0 (the world in full colour) .. 1 (receded). `hold`: the scene before was already a media scene (or this one starts the video, or repeats what the one before showed): receded from the first frame, so
    two media scenes in a row never flicker."""
    if hold:
        return 1.0
    p = min(1.0, max(0.0, lt / WORLD["ease_s"]))
    return p * p * (3 - 2 * p)


GROW_FROM = 0.92         # the screen grows from this share of its size while it fades in (the scene's own 0.05 to 0.4 s fade of the picture)
_LAST: Dict[str, Any] = {}


def tint(rgb: Any) -> Tuple[int, int, int]:
    """The sky tint of a picture: the per-channel median of its top 5 % rows (stable under drifting clouds)."""
    import numpy as np
    from PIL import Image

    w, h = rgb.size
    strip = rgb.crop((0, 0, w, max(1, int(h * 0.05)))).resize((32, 4), Image.BILINEAR)
    m = np.median(np.asarray(strip).reshape(-1, 3), axis=0)
    return int(m[0]), int(m[1]), int(m[2])


def calm(im: Any, k: float, scale: float = 1.0) -> Any:
    """The receded world: `im` (RGB or RGBA PIL image) with colour x (1 - 0.55 k), a Gaussian blur of WORLD['blur'] x k design px (`scale` = pixels per design px of `im`) and a haze of its own sky tint
    of WORLD['haze'] x k. k = 0 returns `im` itself. Deterministic and pure; the blur runs on a half-size copy (the result is soft by design); the last result is kept (the animated world is drawn on twos)."""
    from PIL import Image, ImageEnhance, ImageFilter

    if k <= 0.003:
        return im
    key = (id(im), im.size, round(k, 3), round(scale, 3))
    if _LAST.get("key") == key and _LAST.get("src") is im:
        return _LAST["out"]
    rgb = im.convert("RGB")
    sky = tint(rgb)
    out = ImageEnhance.Color(rgb).enhance(1.0 + (WORLD["sat"] - 1.0) * k)
    r = WORLD["blur"] * k * scale
    if r > 0.4:
        w, h = out.size
        small = out.resize((max(2, w // 2), max(2, h // 2)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(r / 2.0))
        out = small.resize((w, h), Image.BICUBIC)
    out = Image.blend(out, Image.new("RGB", out.size, sky), WORLD["haze"] * k)
    _LAST.update(key=key, src=im, out=out)
    return out


# ----------------------------------------------------------------------------- the layout table
# Per frame shape and picture shape: (mode, region (x0, x1, y0, y1) as shares of W / H, narrator x share, narrator height share of H (its highest point above the feet), feet y share).
#   "beside": the narrator stands at the right, the picture left of it, bottom-aligned with the narrator's feet; y1 is the bottom of the region (just above the caption band).
#   "below" : the picture takes the width at the top, the narrator stands under it; y1 is None: the region ends a gap above the narrator's head.
# y0 is the frame's own top margin (+ 10..20: 9:16 y 330 under the platform header and the corner mark), the bottoms are held above the caption band (stand_zone.caption_top).
# The narrator's size: MIN_FIG of the frame is its floor; K_CAST of it per figure in a conversation (2 or 3 guides stand together).
LAYOUT: Dict[str, Dict[str, Tuple[str, Tuple[float, float, float, Optional[float]], float, float, float]]] = {
    "9:16": {"tall": ("beside", (0.045, 0.675, 0.1719, 0.7271), 0.80, 0.31, 0.7240),     # x 0.045-0.675, y 330-1396 of 1080 x 1920
             "square": ("beside", (0.045, 0.675, 0.1719, 0.7271), 0.80, 0.31, 0.7240),
             "wide": ("below", (0.04, 0.96, 0.1719, None), 0.27, 0.235, 0.7240)},
    "16:9": {"tall": ("beside", (0.10, 0.50, 0.0833, 0.7315), 0.76, 0.50, 0.7639),       # x 0.10-0.50, y 90-790 of 1920 x 1080; the narrator's feet at y 825
             "square": ("beside", (0.06, 0.56, 0.0833, 0.7315), 0.80, 0.50, 0.7639),
             "wide": ("beside", (0.04, 0.675, 0.0833, 0.7315), 0.835, 0.50, 0.7639)},
    "1:1": {"tall": ("beside", (0.04, 0.50, 0.14, 0.78), 0.76, 0.30, 0.775),             # 1080 x 1080: margin top 150, captions from y 858
            "square": ("beside", (0.04, 0.56, 0.14, 0.78), 0.78, 0.30, 0.775),
            "wide": ("below", (0.075, 0.925, 0.14, None), 0.30, 0.18, 0.775)},
    "4:5": {"tall": ("beside", (0.045, 0.675, 0.1185, 0.8148), 0.80, 0.31, 0.8111),      # 1080 x 1350: the 9:16 numbers with this frame's margins
            "square": ("beside", (0.045, 0.675, 0.1185, 0.8148), 0.80, 0.31, 0.8111),
            "wide": ("below", (0.04, 0.96, 0.1185, None), 0.27, 0.235, 0.8111)},
}
K_CAST = 0.71            # 0.22 H beside in 9:16 for each of two or three guides (0.31 x 0.71)
MIN_FIG = 0.18           # a figure is never smaller than this share of the frame height (engine/stage_plan.MIN_FIG): the hero stage's own floor, K_MIN does not apply
HEAD_GAP = 0.018         # clear space between a wide screen and the heads, a share of the frame height (presenter.HEAD_GAP); used by the table's own row (no picture shape known yet)
SIDE_GAP = 0.013         # clear space between the screen and the narrator beside it, a share of the frame width
GAP_Y = 0.014            # pass 2: THE spacing between a screen and the guides standing under it (share of H, from the screen's bottom edge to the highest point of the heads): the same in every shape
NUDGE = 0.012            # pass 2: how far (share of H) the group may leave the centre of the band to follow the backdrop's ground line; the group stays centred within 2 x NUDGE
PICK = 1.05              # pass 2: the other arrangement (guides under the screen instead of beside it, or the reverse) is taken when its screen is at least this much larger than the table's own
RESERVE_MIN = 0.025      # at least this share of the width stays free at the right edge (9:16: the platform's own 130 px column)
MIN_REGION_W = 0.25      # a beside region narrower than this share of the width is not made (the classic layout is used)
FEET_UP, FEET_DOWN = 0.04, 0.008   # how far (share of H) the feet may leave the table's row to stand on the backdrop's ground line: up to 4 % higher, 0.8 % lower (the caption band is just below)
TALLEST = 300.0          # engine/stage_plan.TALLEST: the highest point of any character above its feet, drawing units per ppu

# The MEASURED silhouette of each character at rest and in its gestures (engine/stage_plan.silhouettes(), drawing units per ppu x size, rounded up): (left, right). A test keeps it honest.
SIL: Dict[str, Tuple[float, float]] = {
    "bear": (55.0, 55.0), "cat": (55.0, 80.0), "david": (46.0, 45.0), "fox": (54.0, 83.0), "ines": (56.0, 57.0),
    "mateo": (51.0, 53.0), "owl": (55.0, 56.0), "parrot": (49.0, 55.0), "priya": (51.0, 49.0), "turtle": (51.0, 52.0),
}
# The MEASURED height of each character above its feet at rest and in its gestures (drawing units per ppu x size, rounded up; stage_plan.silhouettes()["above"]): pass 2 spaces the screen from the real heads, not from TALLEST. A test keeps it honest.
ABOVE: Dict[str, float] = {"bear": 282.0, "cat": 286.0, "david": 285.0, "fox": 286.0, "ines": 286.0, "mateo": 285.0, "owl": 285.0, "parrot": 285.0, "priya": 273.0, "turtle": 285.0}
SIZE = {"ines": 1.0, "david": 1.02, "priya": 1.04, "mateo": 1.03, "fox": 0.95, "owl": 0.95, "bear": 1.04, "cat": 0.96, "parrot": 0.94, "turtle": 0.97}   # = presenter.CAST sizes (a test keeps it honest)

from common import presenter_humans as _PH   # noqa: E402  R436: the human presenters (hidden behind the knob `presenter_humans_on`; the engine can always draw them): their measured numbers come from the registry
for _cid, _h in _PH.HUMANS.items():
    SIL[_cid], ABOVE[_cid], SIZE[_cid] = tuple(_h["sil"]), float(_h["above"]), float(_h["size"])


def orient(r: Optional[float], aspect: str) -> str:
    """tall / square / wide for a picture shape (width / height); an unknown shape takes the natural one of the frame."""
    if r is None:
        return "tall" if aspect in ("9:16", "4:5") else "wide"
    return "tall" if r < 0.89 else "square" if r < 1.12 else "wide"


def _hug(rect: Tuple[float, float, float, float], ratio: float, v: str) -> Tuple[float, float, float, float]:
    """The largest rectangle of width / height `ratio` inside `rect`, centred across, aligned `v` ("bottom" or "top") along."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0 or ratio <= 0:
        return rect
    sw = min(w, h * ratio)
    sh = sw / ratio
    cx = (x0 + x1) / 2.0
    top = y1 - sh if v == "bottom" else y0
    return cx - sw / 2.0, top, cx + sw / 2.0, top + sh


def _place_table(fr: Any, shapes: Sequence[float], cast: Sequence[str], speaker: str, captions: bool = True, ground_hint: Optional[float] = None,
                 table: Optional[Dict[str, Any]] = None, k_cast: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The table's own row, used while NO picture shape is known yet (a scene before the beat stage; `place` fits the real shapes). The hero stage of one scene: `shapes` = the shape of each picture (screen_shapes; [] when not known yet), `cast` = the characters in screen order (1 to 3), `speaker` the one who talks.
    -> {region (x0, y0, x1, y1), screens, screen, mode, x, ppu, ground, fig_h, figures (a list of {character, x, ppu, ground, lift, content_side, slot, toward}; None for a single narrator)}, in design units;
    None when this frame shape has no row or the room is too small (the caller then keeps the classic layout).
    `ground_hint`: the y (design units) of the backdrop's stage-plan ground line; the narrator's feet follow it within FEET_UP above / FEET_DOWN below the table's row (the world is receded, but a
    figure still stands on its ground where that costs little), and the bottom of a beside region moves with the feet (bottom-aligned)."""
    rs = sorted(shapes)[len(shapes) // 2] if shapes else None
    row = (table or LAYOUT).get(fr.aspect, {}).get(orient(rs, fr.aspect))
    if row is None or not cast:
        return None
    kind, (rx0, rx1, ry0, ry1), nx, nh, feet_s = row
    W, H = float(fr.W), float(fr.H)
    n = len(cast)
    fig_h = max(nh * ((K_CAST if k_cast is None else k_cast) if n > 1 else 1.0), MIN_FIG)
    feet = feet_s * H
    shift = 0.0
    if ground_hint is not None:
        shift = min(FEET_DOWN * H, max(-FEET_UP * H, float(ground_hint) - feet))
        feet += shift
    if kind == "below" and shapes:   # the picture first: a wide screen takes the full width of its region and the narrator gets the height that is left (never below MIN_FIG, never above its row)
        full_h = (rx1 - rx0) * W / min(shapes)
        fig_h = min(fig_h, max(MIN_FIG, (feet - ry0 * H - full_h - HEAD_GAP * H) / H))
    ppu = fig_h * H / TALLEST
    s = [ppu * SIZE.get(c, 1.0) for c in cast]
    left = [SIL.get(c, (58.0, 88.0))[0] * k for c, k in zip(cast, s)]
    right = [SIL.get(c, (58.0, 88.0))[1] * k for c, k in zip(cast, s)]
    col_right = W - max(float(fr.right_reserve), RESERVE_MIN * W)
    top = ry0 * H
    if kind == "beside":
        xs = [0.0] * n
        xs[-1] = min((nx + 0.05 * (n - 1)) * W, col_right - right[-1])
        for i in range(n - 2, -1, -1):
            xs[i] = xs[i + 1] - left[i + 1] - right[i] - 0.01 * W
        region = (rx0 * W, top, min(rx1 * W, xs[0] - left[0] - SIDE_GAP * W), float(ry1) * H + shift)
        if region[2] - region[0] < MIN_REGION_W * W:
            return None
        align = "bottom"
        sides = [-1] * n
    else:
        if n == 1:
            xs = [min(max(nx * W, left[0] + fr.margin_x * 0.4), col_right - right[0])]
        else:
            gap = 0.01 * W
            total = sum(left[i] + right[i] for i in range(n)) + gap * (n - 1)
            x = 0.5 * W - total / 2.0
            xs = []
            for i in range(n):
                xs.append(x + left[i])
                x += left[i] + right[i] + gap
        head = feet - fig_h * H
        region = (rx0 * W, top, rx1 * W, head - HEAD_GAP * H)
        if region[3] - region[1] < 0.15 * H:
            return None
        align = "top"
        sides = [1 if x < W / 2.0 else -1 for x in xs]
    scr = [_hug(region, r, align) for r in (shapes or [])]
    if not scr:
        scr = [region]
    sx = xs[cast.index(speaker)] if speaker in cast else xs[0]
    figures = None
    if n > 1:
        figures = [{"character": c, "x": x, "ppu": ppu, "ground": feet, "lift": 0.0, "content_side": sides[i], "slot": i,
                    "toward": 0.0 if c == speaker else (1.0 if sx > x else -1.0)} for i, (c, x) in enumerate(zip(cast, xs))]
    me = xs[cast.index(speaker)] if speaker in cast else xs[0]
    return {"region": region, "screens": scr, "screen": scr[0], "mode": kind, "x": me, "ppu": ppu, "ground": feet, "fig_h": fig_h, "figures": figures,
            "side": "left" if sides[cast.index(speaker) if speaker in cast else 0] > 0 else "right", "xs": xs}


# ----------------------------------------------------------------------------- pass 2: the screen and the guides fitted to the picture, as ONE group centred in the safe band
def _anchor(rect: Tuple[float, float, float, float], ratio: float, h: str, v: str) -> Tuple[float, float, float, float]:
    """The largest rectangle of width / height `ratio` inside `rect`, aligned `h` ("left", "right" or "centre") across and `v` ("top", "bottom" or "centre") along."""
    x0, y0, x1, y1 = rect
    w, ht = x1 - x0, y1 - y0
    if w <= 0 or ht <= 0 or ratio <= 0:
        return rect
    sw = min(w, ht * ratio)
    sh = sw / ratio
    left = x0 if h == "left" else x1 - sw if h == "right" else (x0 + x1) / 2.0 - sw / 2.0
    top = y0 if v == "top" else y1 - sh if v == "bottom" else (y0 + y1) / 2.0 - sh / 2.0
    return left, top, left + sw, top + sh


def _row_for(aspect: str, kind: str, row: Tuple[Any, ...], table: Optional[Dict[str, Any]] = None) -> Optional[Tuple[Any, ...]]:
    """The table row to use for an arrangement `kind` ("beside" | "below") of this frame shape: the picture's own row when it has that kind, else the frame's tall row (beside) or wide row (below);
    16:9 has no row that stands the guides under the screen (the frame is too short for it), so it keeps its beside rows."""
    if row[0] == kind:
        return row
    rows = (table or LAYOUT).get(aspect, {})
    cand = rows.get("tall" if kind == "beside" else "wide")
    return cand if cand is not None and cand[0] == kind else None


def _guides_x(fr: Any, kind: str, nx: float, n: int, left: Sequence[float], right: Sequence[float], col_right: float) -> List[float]:
    W = float(fr.W)
    if kind == "beside":
        xs = [0.0] * n
        xs[-1] = min((nx + 0.05 * (n - 1)) * W, col_right - right[-1])
        for i in range(n - 2, -1, -1):
            xs[i] = xs[i + 1] - left[i + 1] - right[i] - 0.01 * W
        return xs
    if n == 1:
        return [min(max(nx * W, left[0] + fr.margin_x * 0.4), col_right - right[0])]
    gap = 0.01 * W
    total = sum(left[i] + right[i] for i in range(n)) + gap * (n - 1)
    x = 0.5 * W - total / 2.0
    xs = []
    for i in range(n):
        xs.append(x + left[i])
        x += left[i] + right[i] + gap
    return xs


def _fit(fr: Any, kind: str, row: Tuple[Any, ...], shapes: Sequence[float], cast: Sequence[str], speaker: str, ground_hint: Optional[float], k_cast: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """One arrangement of the hero stage for KNOWN picture shapes. The SCREEN comes first: the largest the safe band allows for the middle picture; the guides take the height that is left (down to
    MIN_FIG, up to the row's own size); then screen + guides are ONE group, centred between the band's top and the caption side (within NUDGE x H: the feet may lean towards the backdrop's ground
    line); the spacing between screen and guides is GAP_Y (under) or SIDE_GAP (beside) whatever the shape. Every other picture of the scene hugs its OWN shape inside the middle picture's slot,
    on the side of the guides (the guides never move between pictures: no re-layout flicker). None: no room (the caller tries the other arrangement, then the classic layout)."""
    _, (rx0, rx1, ry0, _ry1), nx, nh, feet_s = row
    W, H = float(fr.W), float(fr.H)
    n = len(cast)
    top_band, bot_band = ry0 * H, feet_s * H
    band = bot_band - top_band
    rm = sorted(shapes)[len(shapes) // 2]
    col_right = W - max(float(fr.right_reserve), RESERVE_MIN * W)
    hk = max(ABOVE.get(c, TALLEST) * SIZE.get(c, 1.0) for c in cast)   # the highest point of the group above the feet, per ppu

    def sizes(fig_px: float) -> Tuple[float, List[float], List[float]]:
        ppu = fig_px / TALLEST
        s = [ppu * SIZE.get(c, 1.0) for c in cast]
        return ppu, [SIL.get(c, (58.0, 88.0))[0] * k for c, k in zip(cast, s)], [SIL.get(c, (58.0, 88.0))[1] * k for c, k in zip(cast, s)]

    if kind == "beside":
        fig_px = max(nh * ((K_CAST if k_cast is None else k_cast) if n > 1 else 1.0), MIN_FIG) * H
        ppu, left, right = sizes(fig_px)
        rel = _guides_x(fr, kind, 0.0, n, left, right, 0.0)    # the guides side by side, the last one at x 0
        shift = left[0] - rel[0]
        rel = [x + shift for x in rel]                          # ... the leftmost guide's left edge at x 0
        gw = rel[-1] + right[-1]
        avail_lo = rx0 * W if fr.right_reserve > 0 else W - col_right   # a frame with a platform column keeps the table's left margin; the others are centred on the frame
        sgap = SIDE_GAP * W
        sw_cap = min((rx1 - rx0) * W, col_right - avail_lo - sgap - gw)
        if sw_cap < MIN_REGION_W * W:
            return None
        bx0, by0, bx1, by1 = _anchor((0.0, 0.0, sw_cap, band), rm, "centre", "centre")
        sw, sh = bx1 - bx0, by1 - by0
        gh = max(sh, hk * fig_px / TALLEST)
        x_left = avail_lo + (col_right - avail_lo - (sw + sgap + gw)) / 2.0   # screen + guides: one cluster, centred across
        xs = [x_left + sw + sgap + x for x in rel]
    else:
        gap = GAP_Y * H
        fig_cap = nh * H
        sw0 = (rx1 - rx0) * W
        sh = sw0 / rm
        room = band - gap - MIN_FIG * H
        if sh > room:
            sh = room
        sw = sh * rm
        if sh < 0.15 * H:
            return None
        fig_px = min(fig_cap, (band - gap - sh) * TALLEST / hk)   # the highest head (hk x ppu) is GAP_Y below the screen
        for _ in range(8):   # the guides in a row fit inside the region's width (three guides at the full size are about half of it)
            ppu, left, right = sizes(fig_px)
            xs = _guides_x(fr, kind, nx, n, left, right, col_right)
            if n == 1 or xs[-1] + right[-1] - (xs[0] - left[0]) <= 0.94 * sw0:
                break
            fig_px *= 0.92
        gh = sh + gap + hk * fig_px / TALLEST
    top = top_band + (band - gh) / 2.0                       # the group, centred in the band between the safe top and the caption side
    if ground_hint is not None:                              # the feet may lean towards the backdrop's ground line, never more than NUDGE x H, never above the band, never into the caption side
        feet0 = top + gh
        d = min(NUDGE * H, max(-NUDGE * H, float(ground_hint) - feet0))
        d = max(top_band - top, min(d, bot_band + FEET_DOWN * H - feet0))
        top += d
    feet = top + gh
    if kind == "beside":
        slot = (x_left, feet - sh, x_left + sw, feet)        # against the guides, standing on their line
        region = (x_left - (sw_cap - sw), max(top_band, feet - band), x_left + sw, feet)   # (the room the picture may take; a screen is measured on it, never on the hugged screen)
        screens = [_anchor(slot, r, "right", "bottom") for r in shapes]
        sides = [-1] * n
    else:
        cx = (rx0 + rx1) / 2.0 * W
        slot = (cx - sw / 2.0, top, cx + sw / 2.0, top + sh)
        region = (rx0 * W, top, rx1 * W, top + sh)
        screens = [_anchor(slot, r, "centre", "bottom") for r in shapes]   # a flatter picture sits on the guides' side of the slot: the spacing stays the same
        sides = [1 if x < W / 2.0 else -1 for x in xs]
    me = xs[cast.index(speaker)] if speaker in cast else xs[0]
    figures = None
    if n > 1:
        figures = [{"character": c, "x": x, "ppu": ppu, "ground": feet, "lift": 0.0, "content_side": sides[i], "slot": i,
                    "toward": 0.0 if c == speaker else (1.0 if me > x else -1.0)} for i, (c, x) in enumerate(zip(cast, xs))]
    area = (slot[2] - slot[0]) * (slot[3] - slot[1]) / (W * H)
    return {"region": region, "screens": screens, "screen": screens[0], "mode": kind, "x": me, "ppu": ppu, "ground": feet, "fig_h": fig_px / H, "figures": figures,
            "side": "left" if sides[cast.index(speaker) if speaker in cast else 0] > 0 else "right", "xs": xs, "slot": slot, "area": area, "group": (top, feet)}


def place(fr: Any, shapes: Sequence[float], cast: Sequence[str], speaker: str, captions: bool = True, ground_hint: Optional[float] = None,
          table: Optional[Dict[str, Any]] = None, k_cast: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The hero stage of one scene (pass 2): `shapes` = the shape of EACH picture of the scene (media_ratios; [] when not known yet), `cast` = the characters in screen order (1 to 3), `speaker` the one
    who talks. -> {region, screens (one per picture, each its own shape), screen, slot (the middle picture's screen), mode ("beside" | "below"), x, ppu, ground, fig_h, figures (None for a single narrator),
    group (top, feet), area, ...} in design units; None when this frame shape has no row or the room is too small (the caller then keeps the classic layout).
    The middle picture decides the arrangement: the table's own (guides beside a tall or square picture, under a wide one), or the OTHER one when its screen is at least PICK x larger (a square picture
    in 9:16 takes the width with the guides below it, like a wide one). `ground_hint`: the y of the backdrop's stage-plan ground line (see `_fit`)."""
    if not shapes:   # (`table`, `k_cast`: the larger guides of layout v2, engine/cartoon_layout.hero_place; None = the numbers above, exactly as before)
        return _place_table(fr, shapes, cast, speaker, captions, ground_hint, table, k_cast)
    rs = sorted(shapes)[len(shapes) // 2]
    row = (table or LAYOUT).get(fr.aspect, {}).get(orient(rs, fr.aspect))
    if row is None or not cast:
        return None
    first = _fit(fr, row[0], row, shapes, cast, speaker, ground_hint, k_cast)
    other_kind = "below" if row[0] == "beside" else "beside"
    orow = _row_for(fr.aspect, other_kind, row, table)
    other = _fit(fr, other_kind, orow, shapes, cast, speaker, ground_hint, k_cast) if orow is not None else None
    if other is not None and (first is None or other["area"] >= PICK * first["area"]):
        return other
    return first
