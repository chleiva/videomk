"""Cartoon layout v2 (R306, docs/CARTOON_LAYOUT_AND_MOTION_2026-12-01.md): where the characters stand and where the content goes, per frame shape, cast size and kind of content.

Everything here is DATA and pure functions: no model, no network, no clock, no drawing. `layout_for(scene, aspect)` returns rectangles (design units of engine/frame.py) that a test can check
without rendering a single frame. The presenter element (scenes/elements/presenter.py `layout`) calls it when the knob says "v2"; "v1" (the default) never comes here.

The knob `cartoon_layout` ("v1" | "v2", default "v1") is read like `cartoon_media_layout` (engine/cartoon_hero.py): the PLAN's value first (timeline.build_timeline copies the resolved value into
the timeline, so a render is a pure function of its timeline), else the environment variable CARTOON_LAYOUT, else "v1". The same knob switches the character motion (engine/character_gestures.py
style "v2"): layout and motion are reviewed and released together.

The system
  * The SAFE BAND of a shape: from the top margin (under the corner mark and the platform header) down to the FEET LINE (just above the caption lines; over a backdrop: its stage plan's ground
    line). Whole figures stand on the feet line; nothing is cut by a frame edge or hidden behind the captions.
  * Four ARRANGEMENTS: `solo` (no content: the cast centred, as tall as the band allows), `beside` (the cast at one side, the content takes the rest of the band), `flank` (the cast at both
    sides, the content between) and `stack` (the content across the top, the cast in a row under it).
  * The TABLE gives, per shape, cast size and kind of content, the arrangements to try with the figure height (share of the frame height). Each is tried at the scales of LADDER
    (the characters get smaller BEFORE the text does) and, under a card, at the taller scales of BOOST (a short card gives its height to the characters). Among the candidates that pass every
    QUALITY CHECK (`problems`) the best score wins (taller characters, larger words or content; the table's order breaks ties). Nothing passes: None, and the caller keeps the v1 layout.
  * The content rectangle hugs the shape its kind reads best in (RATIO): a chart is never a tall sliver, a list never a flat strip.
The person's own photo or video keeps the hero stage (engine/cartoon_hero.py, R274) with larger guides (`HERO_V2`); the screen is never smaller than the v1 screen (`hero_place`).
"""
import dataclasses
import os
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import cartoon_hero as CH
from .frame import Frame

KNOB = "cartoon_layout"
ENV = "CARTOON_LAYOUT"
MODES = ("v1", "v2")
DEFAULT = "v1"

Rect = Tuple[float, float, float, float]


def norm(v: Any) -> Optional[str]:
    s = str(v or "").strip().lower()
    return s if s in MODES else None


def resolve(plan_value: Any = None) -> str:
    """plan value, else the environment, else the default."""
    return norm(plan_value) or norm(os.environ.get(ENV)) or DEFAULT


def mode(ctx: Any = None) -> str:
    return resolve(getattr(ctx, KNOB, None))


# ----------------------------------------------------------------------------- the numbers
KINDS = ("none", "title", "text", "chart", "picture", "board")      # (the person's media: `hero_place`)
ARRANGEMENTS = ("solo", "beside", "flank", "stack", "depth", "duo")
LADDER = (1.0, 0.96, 0.92, 0.88, 0.84, 0.80, 0.76)       # a candidate is tried at these shares of its figure height: the characters shrink before the text does
EDGE = 0.03                             # a figure's silhouette keeps this share of the width from the frame edge
FIG_GAP = 0.012                         # clear space between two silhouettes of a group (share of the width)
TALK_GAP = 0.05                         # ... and in a `solo` conversation (they face each other with air between them)
SIDE_GAP = 0.02                         # clear space between a silhouette and the content beside it (share of the width)
LISTEN_K = 0.75                         # `depth`: a listener is drawn at this share of the speaker's size (it stands behind: smaller, a little higher, partly behind the speaker's shoulder)
LISTEN_MIN = 0.85                       # ... and never under this share of the smallest figure v1 drew for the cast (MIN_FIG): the one who speaks is larger than v1, the ones behind may be a little smaller
MOVE_T0, MOVE_S = 0.20, 0.38            # a scene whose cast stood differently in the scene before: the characters keep their old places for MOVE_T0 seconds (the renderer's own cross-fade of
                                        # 0.4 s is then past its middle: no double figures), then move and change size over MOVE_S seconds, eased (minimum jerk). Never a snap
DEPTH_RISE = 0.010                      # ... and its feet stand this share of the frame height above the feet line (further away on the ground)
BODY_HALF, FACE_HALF = 44.0, 46.0       # drawing units per ppu: half a body at rest, half a head. `depth` spaces the slots so that a speaker's body never covers a listener's face
HAND_EDGE = 0.02                        # a hand (held or on its way) keeps this share of the width from the frame's left and right edge (presenter.rooms, v2)
HAND_GAP = 4.0                          # ... and this many drawing units off a neighbour's silhouette
HEAD_ROOM = 9.0                         # drawing units per ppu above a figure's measured height that its head may reach while it moves (breath 1.4, body 2.6, the settle after a stroke
                                        # 1.3, the chest 2.2 % of 150): the clearance under a card counts from there (ear tufts, hair)
GAP_Y = 0.014                           # clear space between the content and the heads under it (share of the height)
CONTENT_X = {"16:9": 0.04, "9:16": 0.045, "1:1": 0.045, "4:5": 0.045}   # the content's own side margin (share of the width)
BASE = 0.012                            # the content ends this share of the height above the feet line (it does not stand ON the ground)
TOP_PAD = {"16:9": 20.0, "9:16": 10.0, "1:1": 10.0, "4:5": 10.0}        # design units under the frame's top margin (= presenter.CARD_TOP in the tall and square shapes)
# The shape (width / height) the content of each kind may take; the region is cut down to it (never stretched).
RATIO: Dict[str, Tuple[float, float]] = {"title": (0.9, 3.2), "text": (0.50, 2.4), "chart": (0.85, 2.6), "picture": (0.55, 2.6), "board": (0.75, 2.6)}
MIN_TEXT = 38.0                         # design units (px at 1080 on the short side): the size of the points of a card never falls under this while a smaller character would avoid it (v1's floor: 26)
GOOD_TEXT = {"text": 44.0, "title": 64.0}   # a card under its characters (`stack`) is only as tall as its words need at this size: the height it does not need goes to the characters (BOOST)
BOOST = (1.6, 1.45, 1.3, 1.15)          # ... they are tried this much taller than the table's height (never taller than the same cast with no content)
KIND_MIN_W = {"chart": 620.0, "title": 560.0}   # design units: a bar chart narrower than this crowds its labels, a title breaks into three lines (the next arrangement is taken)
MIN_W, MIN_H = 0.30, 0.15               # the content is never narrower / lower than this share of the frame (a screen under 30 % of the width shows a still)
# The least a v2 layout may give (shares of the frame): figure height (the tallest figure, head to feet) and content area. Both are AT OR ABOVE what v1 gave over a backdrop for the same
# scene (docs table "before"), so v2 never makes a character or the content smaller than today. cast size -> (min figure height, min content area with content)
MIN_FIG: Dict[str, Dict[int, float]] = {"16:9": {1: 0.47, 2: 0.42, 3: 0.40}, "9:16": {1: 0.30, 2: 0.26, 3: 0.25}, "1:1": {1: 0.40, 2: 0.36, 3: 0.285}, "4:5": {1: 0.42, 2: 0.33, 3: 0.31}}
MIN_AREA: Dict[str, Dict[int, float]] = {"16:9": {1: 0.38, 2: 0.36, 3: 0.31}, "9:16": {1: 0.20, 2: 0.21, 3: 0.242}, "1:1": {1: 0.28, 2: 0.24, 3: 0.265}, "4:5": {1: 0.30, 2: 0.26, 3: 0.30}}
MIN_AREA_SHAPED = 0.80                  # a kind whose shape cuts the region down (a chart in a tall region) may take this share of MIN_AREA

# THE TABLE. shape -> cast size -> "none" | "content" -> [(arrangement, figure height as a share of the frame height)], best first.
TABLE: Dict[str, Dict[int, Dict[str, List[Tuple[str, float]]]]] = {
    "16:9": {1: {"none": [("solo", 0.66)], "content": [("beside", 0.64)]},
             2: {"none": [("solo", 0.64)], "content": [("flank", 0.56), ("beside", 0.52)]},
             3: {"none": [("solo", 0.60)], "content": [("beside", 0.54), ("flank", 0.52)]}},
    "9:16": {1: {"none": [("solo", 0.52)], "content": [("beside", 0.40), ("stack", 0.34)]},
             2: {"none": [("solo", 0.50)], "content": [("stack", 0.29), ("depth", 0.40)]},
             3: {"none": [("solo", 0.38)], "content": [("stack", 0.26), ("depth", 0.36)]}},   # (`duo`, two on stage and the third waiting off stage, was built and looked at on 1 Dec: not used, see the doc; TRY_DUO)
    "1:1": {1: {"none": [("solo", 0.60)], "content": [("beside", 0.58)]},
            2: {"none": [("solo", 0.58)], "content": [("flank", 0.48), ("stack", 0.36)]},
            3: {"none": [("solo", 0.56)], "content": [("beside", 0.36), ("stack", 0.32), ("depth", 0.46)]}},
    "4:5": {1: {"none": [("solo", 0.62)], "content": [("beside", 0.58), ("stack", 0.40)]},
            2: {"none": [("solo", 0.58)], "content": [("flank", 0.44), ("stack", 0.38), ("depth", 0.46)]},
            3: {"none": [("solo", 0.52)], "content": [("stack", 0.34), ("beside", 0.34), ("depth", 0.36)]}},
}
LAYOUT_NO = {(a, n, k, arr): i + 1 for i, (a, n, k, arr) in enumerate(
    (a, n, k, arr) for a in ("16:9", "9:16", "1:1", "4:5") for n in (1, 2, 3) for k in ("none", "content") for arr, _ in TABLE[a][n][k])}
LAYOUT_NO[("9:16", 3, "content", "duo")] = 99

# The hero stage (the person's photo or video) with larger guides: the rows of cartoon_hero.LAYOUT with a higher narrator (the screen still comes first: `hero_place`).
HERO_FIG = {"9:16": {"beside": 0.38, "below": 0.27}, "16:9": {"beside": 0.60}, "1:1": {"beside": 0.40, "below": 0.24}, "4:5": {"beside": 0.40, "below": 0.28}}
HERO_K_CAST = 0.85                      # each of two or three guides, against a single one (v1: 0.71)
HERO_V2 = {a: {o: (row[0], row[1], row[2], HERO_FIG[a].get(row[0], row[3]), row[4]) for o, row in rows.items()} for a, rows in CH.LAYOUT.items()}
HERO_LADDER = (1.0, 0.92, 0.84, 0.76)


# ----------------------------------------------------------------------------- the platform's own zones (9:16) and the one-line captions
# 9:16 only: design units (1080 x 1920) kept free at the BOTTOM for the platform's caption and buttons, and at the RIGHT for its button column. Captions end at 1920 - bottom.
# tiktok / reels / shorts: what the product reserved for every vertical video until now (320 and 130). The platforms' own published figures are for ADS and are larger (read 1 Dec 2026:
# YouTube "Universal video ad safe zones" 288 top / 672 bottom / 192 right; Meta Ads Guide for Reels 14 % top / 35 % bottom / 6 % sides; TikTok publishes template files only): the doc lists
# them; they are NOT applied (captions at 35 % from the bottom would sit in the middle of the picture). Every other target (other, youtube, linkedin, x, instagram_feed) plays the file with
# no overlay: only a thin edge margin. The TOP is not in this table: the corner mark of the product sits at y 200 to 308 of every 9:16 video, whatever the platform (frame.py _MARGIN).
PLATFORM_ZONE: Dict[str, Tuple[int, int]] = {"tiktok": (320, 130), "reels": (320, 130), "shorts": (320, 130)}
PLAIN_ZONE = (80, 0)
REF_BAND = {"9:16": 1045.0}             # design units: the height of the safe band the TABLE's 9:16 figure heights were set for (captions in two lines above a 320 unit zone, a backdrop's
                                        # ground line at 0.711). A taller band (one-line captions, a platform with no overlay) makes every figure height of the table taller by the same share
TRY_DUO = ("duo", 0.40)                 # the candidate `duo` would add to 9:16 with three characters and content (kept for a later look; not in the TABLE)
ONE_LINE_WORDS = 4                      # 9:16: a caption page of at most four words fits ONE line at the caption size (58): one line instead of two gives 77 units of height back to the stage


def stage_frame(fr: Frame, platform: Any = None) -> Frame:
    """The frame of a v2 render: the same frame, with the captions of a 9:16 video in one line and ending where the platform's own zone begins (PLATFORM_ZONE; unknown or none: `other`).
    Every other shape: `fr` itself (their captions already sit a thin margin above the bottom edge)."""
    if fr.aspect != "9:16":
        return fr
    bottom, right = PLATFORM_ZONE.get(str(platform or "").strip().lower(), PLAIN_ZONE)
    return dataclasses.replace(fr, caption_bottom=int(fr.design_h - bottom), caption_lines=1, caption_words=ONE_LINE_WORDS, reserve_right=right)


# ----------------------------------------------------------------------------- geometry
def _frame(aspect: str, platform: Any = "tiktok", frame: Optional[Frame] = None) -> Frame:
    """`frame` when the caller has one (the renderer's); else the 1080p frame of the shape as v2 renders it for `platform` (default: the largest zones)."""
    return frame if frame is not None else stage_frame(Frame.parse(aspect, "1080p"), platform)


def feet_line(fr: Frame, captions: bool = True) -> float:
    """The y (design units) whole figures stand on when no backdrop says otherwise: just above the caption lines (stand_zone.caption_top - 8), or above the bottom margin without captions."""
    if captions:
        c = fr.caption
        return float(c["bottom"]) - c.get("max_lines", 2) * float(c["size"]) * 1.32 - 30.0 - 8.0
    return float(fr.content_bottom(False)) - 40.0


def band(fr: Frame, captions: bool = True, ground: Optional[float] = None) -> Tuple[float, float]:
    """(top, feet) of the safe band in design units. `ground`: the backdrop's ground line (never below the caption side)."""
    top = float(fr.margin_top) + TOP_PAD.get(fr.aspect, 10.0)
    feet = feet_line(fr, captions)
    if ground is not None:
        feet = min(float(ground), feet + 0.008 * fr.H)
    return top, feet


def hug(region: Rect, lo: float, hi: float, h: str = "centre", v: str = "centre") -> Rect:
    """The largest rectangle inside `region` whose width / height lies in [lo, hi], aligned `h` (left | right | centre) and `v` (top | bottom | centre)."""
    x0, y0, x1, y1 = region
    w, ht = x1 - x0, y1 - y0
    if w <= 0 or ht <= 0:
        return region
    r = w / ht
    if r < lo:
        ht = w / lo
    elif r > hi:
        w = ht * hi
    left = x0 if h == "left" else x1 - w if h == "right" else (x0 + x1) / 2.0 - w / 2.0
    top = y0 if v == "top" else y1 - ht if v == "bottom" else (y0 + y1) / 2.0 - ht / 2.0
    return left, top, left + w, top + ht


def _sil(c: str, ppu: float) -> Tuple[float, float, float]:
    """(left, right, height) of a character's measured silhouette at this scale, design units."""
    s = ppu * CH.SIZE.get(c, 1.0)
    l, r = CH.SIL.get(c, (58.0, 88.0))
    return l * s, r * s, CH.ABOVE.get(c, CH.TALLEST) * s


def figure_box(f: Dict[str, Any]) -> Rect:
    l, r, h = _sil(f["character"], f["ppu"])
    return f["x"] - l, f["ground"] - h, f["x"] + r, f["ground"]


def head_box(f: Dict[str, Any]) -> Rect:
    """The face: the top 100 drawing units of the figure, 46 either side of its centre line."""
    s = f["ppu"] * CH.SIZE.get(f["character"], 1.0)
    top = f["ground"] - CH.ABOVE.get(f["character"], CH.TALLEST) * s
    return f["x"] - 46.0 * s, top, f["x"] + 46.0 * s, top + 100.0 * s


def _overlap(a: Rect, b: Rect) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _row(cast: Sequence[str], ppu: float, x_left: float, gap: float) -> Tuple[List[float], float]:
    """The x of each figure of a row whose first silhouette starts at x_left -> (xs, the row's right edge)."""
    xs, x = [], x_left
    for i, c in enumerate(cast):
        l, r, _ = _sil(c, ppu)
        xs.append(x + l)
        x += l + r + (gap if i < len(cast) - 1 else 0.0)
    return xs, x


def _row_w(cast: Sequence[str], ppu: float, gap: float) -> float:
    return _row(cast, ppu, 0.0, gap)[1]


# ----------------------------------------------------------------------------- text: how large can the points of a card be? (the presenter's own fit, estimated without a font)
CHAR_W = {"bold": 0.60, "semibold": 0.575}     # average advance of a letter as a share of the size (Inter; measured on mixed English and Spanish lines, a little wide on purpose)


def _lines(text: str, size: float, width: float, weight: str = "semibold") -> int:
    """Lines a greedy word wrap needs."""
    per = max(1.0, width / (CHAR_W[weight] * size))
    n, cur = 1, 0.0
    for w in str(text).split():
        need = len(w) + (1 if cur else 0)
        if cur and cur + need > per:
            n, cur = n + 1, float(len(w))
        else:
            cur += need
    return n


def text_size(rect: Rect, heading: str, points: Sequence[str], ts: float = 1.0) -> float:
    """The size (design units) the presenter's card would give the points in `rect` (scenes/elements/presenter._draw_points: one size for all, 60 down to 26, three lines a point at most);
    a card with a heading only: the heading's size. 0.0: it does not fit at all."""
    x0, y0, x1, y1 = rect
    pad = (54.0 if y1 - y0 > 520 else 38.0) * ts
    w, h = x1 - x0 - 2 * pad, y1 - y0 - 2 * pad
    if w <= 40 or h <= 40:
        return 0.0
    if not points:
        sz = 92.0 * ts
        while sz >= 44.0 * ts:
            if _lines(heading, sz, w, "bold") * sz * 1.16 <= h:
                return sz
            sz -= 4.0 * ts
        return 0.0
    top = 0.0
    if heading:
        hs = 38.0 * ts                                # the heading's floor: it gives way to the points
        top = min(2, _lines(heading, hs, w, "bold")) * hs * 1.14 + 64.0 * ts
    sz = 60.0 * ts
    n = len(points)
    while sz > 26.0 * ts:
        chip = sz * 1.14
        tw = w - chip - 26.0 * ts
        blocks = [_lines(p, sz, tw) for p in points]
        need = sum(max(chip, b * sz * 1.2) for b in blocks) + (n - 1) * 26.0 * ts
        if need <= h - top and all(b <= 3 for b in blocks):
            return sz
        sz -= 3.0 * ts
    return 0.0


# ----------------------------------------------------------------------------- one candidate
def _candidate(fr: Frame, arr: str, fig_h: float, cast: Sequence[str], speaker: str, kind: str, side: str, top: float, feet: float, partner: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The rectangles of one arrangement at one figure height; None when it cannot be built at all (the cast does not fit the width)."""
    W, H = float(fr.W), float(fr.H)
    n = len(cast)
    hk = max(CH.ABOVE.get(c, CH.TALLEST) * CH.SIZE.get(c, 1.0) for c in cast)     # the tallest figure, drawing units per ppu
    ppu = min(fig_h * H, feet - top) / hk
    lo = EDGE * W
    hi = W - max(float(fr.right_reserve), EDGE * W)        # 9:16: the platform's button column stays free of figures
    cm = CONTENT_X.get(fr.aspect, 0.045) * W
    gap = FIG_GAP * W
    region: Optional[Rect] = None
    if arr == "solo":
        g = TALK_GAP * W if n > 1 else 0.0
        rw = _row_w(cast, ppu, g)
        if rw > hi - lo:
            return None
        xs, _ = _row(cast, ppu, (lo + hi) / 2.0 - rw / 2.0, g)
        sides = [0] * n
    elif arr == "beside":
        rw = _row_w(cast, ppu, gap)
        if side == "right":
            xs, _ = _row(cast, ppu, hi - rw, gap)
            region = (cm, top, hi - rw - SIDE_GAP * W, feet - BASE * H)
            sides = [-1] * n
        else:
            xs, right = _row(cast, ppu, lo, gap)
            region = (right + SIDE_GAP * W, top, W - cm, feet - BASE * H)
            sides = [1] * n
    elif arr == "flank":
        if n < 2:
            return None
        k = (n + 1) // 2 if side != "right" else n // 2       # three: two at the given side, one opposite
        left, right_cast = list(cast[:k]), list(cast[k:])
        xs_l, r_edge = _row(left, ppu, lo, gap)
        rw = _row_w(right_cast, ppu, gap)
        xs_r, _ = _row(right_cast, ppu, hi - rw, gap)
        xs = xs_l + xs_r
        region = (r_edge + SIDE_GAP * W, top, hi - rw - SIDE_GAP * W, feet - BASE * H)
        sides = [1] * len(left) + [-1] * len(right_cast)
    elif arr == "duo":
        # Three characters and content in a tall frame: only the SPEAKER and the one it talks to (`partner`: who spoke before, else who speaks next, else the next of the cast) stand on
        # stage, as a `depth` pair; the third waits off stage, just outside the frame's edge on the group's side, and comes in (the eased move between scenes) when its turn comes.
        if n != 3:
            return None
        other = partner if partner in cast and partner != speaker else next(c for c in cast if c != speaker)
        pair = [c for c in cast if c in (speaker, other)]
        sub = _candidate(fr, "depth", fig_h, pair, speaker, kind, side, top, feet)
        if sub is None:
            return None
        by = {f["character"]: f for f in sub["figures"]}
        third = next(c for c in cast if c not in pair)
        l3, r3, _ = _sil(third, ppu * LISTEN_K)
        off = {"character": third, "x": (-r3 - 0.02 * W) if side != "right" else (W + l3 + 0.02 * W), "ppu": ppu * LISTEN_K, "ground": feet - DEPTH_RISE * H, "lift": 0.0,
               "content_side": 1 if side != "right" else -1, "slot": cast.index(third), "toward": 1.0 if side != "right" else -1.0, "behind": True, "off": True}
        figs = [({**by[c], "slot": i} if c in by else off) for i, c in enumerate(cast)]
        return {**sub, "arrangement": "duo", "figures": figs}
    elif arr == "depth":
        # The active speaker in front at the table's height, the listeners behind it at LISTEN_K of that, a little higher on the ground and partly behind its shoulder. Every character keeps
        # its SLOT whoever speaks (only its size changes with the speaker), and the content's region is the same for every speaker (the widest the group gets), so nothing jumps between lines.
        if n < 2:
            return None
        sz = [CH.SIZE.get(c, 1.0) for c in cast]
        rel = [0.0]
        for i in range(n - 1):
            m = max(sz[i], sz[i + 1])
            rel.append(rel[-1] + (BODY_HALF + FACE_HALF * LISTEN_K) * ppu * m)
        xmin, xmax = 1e9, -1e9
        for j in range(n):                                   # whoever speaks
            for i, c in enumerate(cast):
                l, r, _ = _sil(c, ppu * (1.0 if i == j else LISTEN_K))
                xmin, xmax = min(xmin, rel[i] - l), max(xmax, rel[i] + r)
        if xmax - xmin > hi - lo:
            return None
        if side == "right":
            x0 = hi - xmax
            region = (cm, top, hi - (xmax - xmin) - SIDE_GAP * W, feet - BASE * H)
            sides = [-1] * n
        else:
            x0 = lo - xmin
            region = (lo + (xmax - xmin) + SIDE_GAP * W, top, W - cm, feet - BASE * H)
            sides = [1] * n
        xs = [x0 + v for v in rel]
    elif arr == "stack":
        g = gap if n > 1 else 0.0
        rw = _row_w(cast, ppu, g)
        if rw > hi - lo:
            return None
        if n == 1:   # a single figure under the content stands at its side's third, not in the middle (the content side of its gestures is the open one)
            l, r, _ = _sil(cast[0], ppu)
            xs = [min(hi - r, max(lo + l, (0.70 if side == "right" else 0.30) * W))]
        else:
            xs, _ = _row(cast, ppu, (lo + hi) / 2.0 - rw / 2.0, g)
        region = (cm, top, W - cm, feet - (hk + HEAD_ROOM) * ppu - GAP_Y * H)
        sides = [1 if x < W / 2.0 else -1 for x in xs]
    else:
        return None
    sx = xs[cast.index(speaker)] if speaker in cast else xs[0]
    figures = [{"character": c, "x": x, "ppu": ppu, "ground": feet, "lift": 0.0, "content_side": sides[i], "slot": i, "toward": 0.0 if c == speaker else (1.0 if sx > x else -1.0)}
               for i, (c, x) in enumerate(zip(cast, xs))]
    if arr == "depth":
        for f in figures:
            if f["character"] != speaker:
                f["ppu"], f["ground"], f["behind"] = ppu * LISTEN_K, feet - DEPTH_RISE * H, True
    content: Optional[Rect] = None
    if region is not None and kind != "none":
        if region[2] - region[0] <= 0 or region[3] - region[1] <= 0:
            return None
        lo_r, hi_r = RATIO.get(kind, RATIO["text"])
        h_al = "centre" if arr != "beside" else ("left" if side != "right" else "right")     # beside: against the figures
        content = hug(region, lo_r, hi_r, h_al, "centre")
    return {"arrangement": arr, "figures": figures, "region": region, "content": content, "ppu": ppu, "fig_h": hk * ppu / H, "band": (top, feet)}


def problems(fr: Frame, cand: Dict[str, Any], kind: str, text: Optional[Dict[str, Any]] = None, on_ground: Optional[Callable[[float, float, float], bool]] = None,
             strict: bool = True) -> List[str]:
    """THE QUALITY CHECKS of a layout (the geometry rules as assertions); [] = it may be drawn. `strict` off: without the size minimums (the last resort before v1)."""
    W, H = float(fr.W), float(fr.H)
    out: List[str] = []
    n = len(cand["figures"])
    figs = [f for f in cand["figures"] if not f.get("off")]            # (one waiting off stage is in nobody's way and under no rule)
    top, feet = cand["band"]
    lo, hi = EDGE * W - 0.5, W - max(float(fr.right_reserve), EDGE * W) + 0.5
    boxes = [figure_box(f) for f in figs]
    for f, b in zip(figs, boxes):
        if b[0] < lo or b[2] > hi:
            out.append(f"figure_outside_frame:{f['character']}")
        if b[1] < top - 0.5:
            out.append(f"head_above_safe_top:{f['character']}")
        if abs(f["ground"] - (feet - (DEPTH_RISE * H if f.get("behind") else 0.0))) > 0.5:
            out.append(f"feet_off_line:{f['character']}")
        if on_ground is not None and not on_ground(f["x"], feet, f["ppu"]):       # (a listener of `depth` stands 1 % higher: the ground line's own row is the one asked)
            out.append(f"feet_off_ground:{f['character']}")
    if cand["arrangement"] in ("depth", "duo"):                               # they overlap by design; a face is never behind the speaker's body, and a listener is never smaller than v1 drew it
        front = [f for f in figs if not f.get("behind")]
        for f in figs:
            if f.get("behind"):
                for o in front:
                    s_o = o["ppu"] * CH.SIZE.get(o["character"], 1.0)
                    if _overlap(head_box(f), (o["x"] - BODY_HALF * s_o, o["ground"] - CH.ABOVE.get(o["character"], CH.TALLEST) * s_o, o["x"] + BODY_HALF * s_o, o["ground"])) > 1.0:
                        out.append(f"face_behind_speaker:{f['character']}")
        if cand["fig_h"] * LISTEN_K < LISTEN_MIN * MIN_FIG[fr.aspect][min(3, n)] - 1e-6:
            out.append("listener_too_small")
    else:
        for i in range(n):
            for j in range(i + 1, n):
                if _overlap(boxes[i], boxes[j]) > 0.0:
                    out.append("figures_overlap")
    if cand["fig_h"] < MIN_FIG[fr.aspect][min(3, n)] - 1e-6:           # (always: a character is never smaller than v1 drew it)
        out.append("figure_too_small")
    c = cand.get("content")
    if kind != "none":
        if c is None:
            return out + ["no_content"]
        if c[0] < 0 or c[2] > W or c[1] < top - 0.5 or c[3] > feet + 0.5:
            out.append("content_outside_band")
        for f, b in zip(figs, boxes):
            if _overlap(c, head_box(f)) > 0.0:
                out.append(f"content_over_face:{f['character']}")
            if _overlap(c, b) > 0.0:
                out.append(f"content_over_body:{f['character']}")
        if (c[2] - c[0]) < MIN_W * W or (c[3] - c[1]) < MIN_H * H:
            out.append("content_too_small")
        if strict and (c[2] - c[0]) < KIND_MIN_W.get(kind, 0.0):
            out.append("content_too_narrow")
        area = (c[2] - c[0]) * (c[3] - c[1]) / (W * H)
        r = cand["region"]
        shaped = kind == "chart" and (c[2] - c[0]) * (c[3] - c[1]) < 0.98 * (r[2] - r[0]) * (r[3] - r[1])
        sz = None
        if kind in ("text", "title") and text is not None:
            ts = 1.0 if fr.landscape else min(1.12, fr.type_scale)
            sz = text_size(c, str(text.get("heading") or ""), list(text.get("points") or []), ts)
            cand["text_size"] = sz
        if cand.get("boost"):                                    # taller characters over a shorter card: only while the words keep a good size
            if sz is None or sz < GOOD_TEXT.get(kind, 44.0):
                out.append("text_not_good")
        elif strict and area < MIN_AREA[fr.aspect][min(3, n)] * (MIN_AREA_SHAPED if shaped else 1.0) - 1e-6:
            out.append("content_area_small")
        if strict and kind == "text" and sz is not None and sz < MIN_TEXT:
            out.append("text_too_small")
    return out


def layout_for(scene: Dict[str, Any], aspect: str, captions: bool = True, ground: Optional[float] = None,
               on_ground: Optional[Callable[[float, float, float], bool]] = None, platform: Any = "tiktok", frame: Optional[Frame] = None) -> Optional[Dict[str, Any]]:
    """THE layout of one cartoon scene, a pure function of what the plan says about it.
    scene: {"cast": [character ids in screen order, 1 to 3], "speaker": id, "kind": one of KINDS, "side": "left" | "right" (where a single character or a group stands),
            "heading": str, "points": [str]}  (heading / points only matter for "text" and "title": the characters shrink before the text does)
    ground: the y (design units) of the backdrop's ground line; on_ground(x, y, ppu) -> bool: does the backdrop hold a figure's feet there? (None: any x is ground)
    -> {"id": "L<no> <shape> <cast> <arrangement>", "no", "arrangement", "scale" (the rung of LADDER used), "figures": [{character, x, ppu, ground, lift, content_side, slot, toward}],
        "content": (x0, y0, x1, y1) | None, "region", "fig_h" (share of H), "band": (top, feet), "repairs": [what was refused on the way], "text_size"}; None when no candidate passes
    (the caller keeps the v1 layout). Every arrangement of the table row is tried; among those that pass every check the best SCORE wins (`score`), so the choice is a pure function of the scene."""
    fr = _frame(aspect, platform, frame)
    cast = [c for c in (scene.get("cast") or []) if c in CH.SIZE][:3]
    if not cast or aspect not in TABLE:
        return None
    kind = scene.get("kind") if scene.get("kind") in KINDS else "none"
    speaker = scene.get("speaker") if scene.get("speaker") in cast else cast[0]
    side = "right" if scene.get("side") == "right" else "left"
    top, feet = band(fr, captions, ground)
    grow = max(1.0, (feet - top) / REF_BAND[aspect]) if aspect in REF_BAND else 1.0
    rows = [(arr, h * grow) for arr, h in TABLE[aspect][len(cast)]["none" if kind == "none" else "content"]]
    if scene.get("try_duo") and aspect == "9:16" and len(cast) == 3 and kind != "none":
        rows.append((TRY_DUO[0], TRY_DUO[1] * grow))
    text = {"heading": scene.get("heading"), "points": scene.get("points")} if kind in ("text", "title") else None
    repairs: List[str] = []
    sides = (side,) if kind == "none" else (side, "left" if side == "right" else "right")       # a backdrop whose ground does not hold the cast at this side: the other side
    cap = TABLE[aspect][len(cast)]["none"][0][1] * grow
    W, H = float(fr.W), float(fr.H)

    def score(c: Dict[str, Any], order: int) -> float:
        """How good a candidate that passed its checks is: the characters' height (against the same cast with no content) plus how well the content reads (the size of its words, or its
        area), less a little for every step down the table (the table's order breaks near ties)."""
        fig = c["fig_h"] / cap
        if c.get("content") is None:
            return fig
        if c.get("text_size") is not None:
            read = min(1.0, c["text_size"] / 60.0)
        else:
            read = min(1.0, _area(c["content"]) / (W * H) / 0.45)
        return fig + read * (1.0 if c.get("strict") else 3.0) - 0.03 * order      # (nothing passed the minimums: the words come first)

    for strict in (True, False):
        passed: List[Tuple[float, int, Dict[str, Any]]] = []
        order = 0
        for arr, fig_h in rows:
            boosts = tuple(b for b in BOOST if fig_h * b <= cap + 1e-9) if (strict and arr == "stack" and text is not None) else ()
            for sd in (sides if arr in ("beside", "flank", "depth", "duo") or (arr == "stack" and len(cast) == 1) else sides[:1]):
                for k in boosts + LADDER:
                    cand = _candidate(fr, arr, fig_h * k, cast, speaker, kind, sd, top, feet, scene.get("partner"))
                    if cand is None:
                        repairs.append(f"{arr}@{k}:does_not_fit")
                        continue
                    if k > 1.0:
                        cand["boost"] = k
                    bad = problems(fr, cand, kind, text, on_ground, strict)
                    if bad:
                        repairs.append(f"{arr}@{k}:{bad[0]}")
                        if any(b.startswith("feet_off_ground") for b in bad):
                            break                                # a smaller figure stands on the same spot: the other side, or the next arrangement
                        continue
                    no = LAYOUT_NO[(aspect, len(cast), "none" if kind == "none" else "content", arr)]
                    cand = {**cand, "id": f"L{no:02d} {aspect} x{len(cast)} {arr}", "no": no, "scale": k, "side": sd, "strict": strict}
                    passed.append((score(cand, order), -len(passed), cand))
                    if strict:
                        break                                    # the first rung of this arrangement that passes (the tallest characters it allows)
                order += 1
        if passed:
            best = max(passed, key=lambda x: (round(x[0], 6), x[1]))[2]
            return {**best, "repairs": repairs[:12]}
    return None


# ----------------------------------------------------------------------------- the person's media: the hero stage with larger guides
def hero_place(fr: Any, shapes: Sequence[float], cast: Sequence[str], speaker: str, captions: bool = True, ground_hint: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """cartoon_hero.place with the v2 guide sizes (HERO_V2, HERO_K_CAST). The picture stays the hero: the guides are made smaller (HERO_LADDER) until the screen is at least as large as the
    v1 screen of the same scene; if no rung manages that, the v1 placement itself is returned."""
    v1 = CH.place(fr, shapes, cast, speaker, captions, ground_hint)
    if v1 is None:
        return None
    a1 = _area(v1["screen"])
    for k in HERO_LADDER:
        table = {a: {o: (row[0], row[1], row[2], max(CH.LAYOUT[a][o][3], row[3] * k), row[4]) for o, row in rows.items()} for a, rows in HERO_V2.items()}
        h = CH.place(fr, shapes, cast, speaker, captions, ground_hint, table=table, k_cast=max(CH.K_CAST, HERO_K_CAST * k))
        if h is not None and _area(h["screen"]) >= a1 * 0.999 and h["fig_h"] >= v1["fig_h"] - 1e-9:
            return {**h, "hero_scale": k}
    return v1


def _area(r: Rect) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def move_weight(lt: float) -> float:
    """0 (the characters stand as in the scene before) .. 1 (as in this scene) at scene time lt: held for MOVE_T0, then a minimum-jerk ease over MOVE_S."""
    u = min(1.0, max(0.0, (lt - MOVE_T0) / MOVE_S))
    return u * u * u * (u * (6.0 * u - 15.0) + 10.0)


def blend_figures(prev: Sequence[Dict[str, Any]], cur: Sequence[Dict[str, Any]], w: float) -> List[Dict[str, Any]]:
    """The figures of `cur` on their way from where the same characters stood in `prev`: x and ground between the two, and `zoom` = the size to draw at as a share of the figure's own ppu
    (the character is rasterised ONCE at its final size and the drawn layer is scaled: no re-rasterising during a move). A character `prev` did not have is returned as it is."""
    old = {f["character"]: f for f in prev}
    out = []
    for f in cur:
        o = old.get(f["character"])
        if o is None or w >= 1.0:
            out.append(dict(f))
            continue
        ppu = o["ppu"] + (f["ppu"] - o["ppu"]) * w
        out.append({**f, "x": o["x"] + (f["x"] - o["x"]) * w, "ground": o["ground"] + (f["ground"] - o["ground"]) * w, "zoom": ppu / f["ppu"]})
    return out
