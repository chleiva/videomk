"""Sketchboard layout v3 (R434, docs/SKETCHBOARD_LAYOUT_R434.md): ONE stable, larger stage for every sketchboard video, with a cartoon cast and without.

Owner (3 Dec 2026, on a QA video with the fox and the owl): the size of the characters changes ("it's strange, this change of the size"), their shoes face the sides, and the board is small: the characters
must stand as low as they can along the bottom line and the board must take the rest, more space at the top (right under the watermark's zone) and much more across.

Everything here is DATA and pure functions (no model, no network, no clock, no drawing), like engine/cartoon_layout.py, whose geometry helpers it reuses. The knob `sketchboard_layout_v3_on`
(common/plans.py, QA on / production off) writes `sketchboard_layout: "v3"` into the timeline of a sketchboard video (`wanted`); with the flag absent nothing here is read and every frame is what it was.

What is fixed, for a video:
  * Characters: one size per aspect and cast size (`FIG`), the same for every speaker and every kind of content (the `depth` arrangement of layout v2, which draws the speaker at 100 % and the listeners at
    75 % and swaps them at every change of speaker, is NOT used: that swap was the change of size). Always at the same side (stack: centred; beside: left). Feet on one baseline just above the caption band
    (cartoon_layout.feet_line); over a catalog backdrop the baseline goes up only as far as the backdrop's ground needs for every foot to stand on it, never above the stage plan's own line.
  * The board (and any card, picture or chart of a cast scene): ONE rectangle per (aspect, cast size), whatever it holds. `stack` (9:16, 4:5, 1:1 with two or three characters): the board takes the full
    width (4.5 % margins) from just under the watermark zone down to the heads, the characters in a row under it, their heads a little IN FRONT of the board's lower edge (`overlap`: paper only, nothing is
    drawn there). `beside` (16:9; 1:1 with one character): the characters low at the left, the board to their right up to 3 % from the right edge, from the top to the baseline.
  * No cast: the board is the content box of the whiteboard element, taller and wider (`board_box`): from the watermark zone to the caption band, 3 to 4 % from the sides.
The watermark is never moved: the board's top is the lowest corner of the pinned lockup rectangle (tests/test_watermark_r408.py GOLDEN_RECTS) plus a clear gap.
"""
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import cartoon_hero as CH
from . import cartoon_layout as CL
from .frame import Frame

KNOB = "sketchboard_layout_v3_on"
FLAG = "sketchboard_layout"          # the timeline key
MODE = "v3"
VERSION = "1"                        # part of a chunk hash ONLY in a v3 timeline; bump when v3 pixels change
MIN_BOARD_SHARE = 0.5                # a video is a "sketchboard video" when at least this share of its scenes are boards (whiteboard, or a presenter scene with a board); a board or two inside a video of
                                     # real pictures (R317) keeps today's layout

Rect = Tuple[float, float, float, float]


def norm(v: Any) -> Optional[str]:
    return MODE if str(v or "").strip().lower() == MODE else None


def active(ctx: Any) -> bool:
    return norm(getattr(ctx, FLAG, None)) == MODE


def wanted(scenes: Sequence[Dict[str, Any]]) -> bool:
    """Is this a sketchboard video: at least half of its scenes are boards? (whiteboard scenes, or presenter scenes whose props carry a board)."""
    if not scenes:
        return False
    n = sum(1 for sc in scenes if sc.get("type") == "whiteboard" or (sc.get("type") == "presenter" and isinstance(sc.get("props"), dict) and sc["props"].get("board")))
    return n >= MIN_BOARD_SHARE * len(scenes) and n > 0


# ----------------------------------------------------------------------------- the numbers (design units: the short side of a frame is 1080)
# Where a board may start: just under the lowest corner of the PINNED lockup (tests/test_watermark_r408.py GOLDEN_RECTS: 9:16 y 266, 1:1 and 4:5 y 104; 16:9: bottom right, no mark at the top) plus a clear gap.
TOP = {"16:9": 44.0, "9:16": 284.0, "1:1": 118.0, "4:5": 118.0}
SIDE = {"16:9": 0.030, "9:16": 0.045, "1:1": 0.045, "4:5": 0.045}      # the board's margin at the left and right (share of the width)
NOBOARD_SIDE = {"16:9": 0.035, "9:16": 0.040, "1:1": 0.040, "4:5": 0.040}   # the whiteboard element's content box (the paper runs to the frame's edge around it)
GAP_ABOVE_CAPTIONS = 12.0            # the board ends this far above the caption band
BASE = 0.012                         # beside: the board ends this share of the height above the baseline
GAP_Y = 0.010                        # stack: clear space between the board and the highest head (share of the height)
SIDE_GAP = 0.016                     # beside: clear space between the characters' silhouettes and the board (share of the width)
FIG_GAP = 0.012                      # clear space between two silhouettes (share of the width)
EDGE = 0.03                          # a silhouette keeps this share of the width from the frame's edge
OVERLAP = 0.12                       # stack: the heads stand this share of the figure's height IN FRONT of the board's lower edge (the paper runs down behind them; nothing is drawn on it)
ROWS = 0.01                          # over a catalog backdrop the baseline is tried every 1 % of the height going up
# Figure height (head to feet, share of the frame height) by arrangement and cast size: ONE size per video, whoever speaks, whatever the board holds.
FIG: Dict[str, Dict[str, Dict[int, float]]] = {
    "16:9": {"beside": {1: 0.62, 2: 0.48, 3: 0.42}},                     # (the board keeps 70 % of the width or more with one or two characters)
    "9:16": {"stack": {1: 0.28, 2: 0.24, 3: 0.21}},
    "4:5": {"stack": {1: 0.32, 2: 0.27, 3: 0.24}},
    "1:1": {"beside": {1: 0.56, 2: 0.44, 3: 0.38}, "stack": {1: 0.32, 2: 0.28, 3: 0.25}},
}
LADDER = (1.0, 0.95, 0.90, 0.85, 0.80)
MIN_FIG = {"16:9": 0.34, "9:16": 0.16, "4:5": 0.18, "1:1": 0.22}    # a character is never smaller than this share of the height (the ladder stops here)
MIN_SHARE = {"16:9": 0.42, "9:16": 0.26, "4:5": 0.30, "1:1": 0.28}   # the board is never smaller than this share of the frame (a candidate under it is refused)
MAX_RATIO = 2.4                      # width / height of a board; a flatter board is penalised in the score (drawings need height)


def caption_top(fr: Frame, captions: bool = True) -> float:
    """The y where the caption band begins (feet_line is 8 units above it); without captions: the content box's own bottom."""
    return CL.feet_line(fr, True) + 8.0 if captions else float(fr.content_bottom(False))


def board_box(fr: Frame, captions: bool = True) -> Tuple[float, float, float, float]:
    """The content box of a no-cast board (whiteboard element): from just under the watermark zone to just above the caption band, close to the sides. Always larger than `Frame.box`."""
    x = NOBOARD_SIDE[fr.aspect] * fr.W
    bottom = caption_top(fr, captions) - GAP_ABOVE_CAPTIONS if captions else float(fr.content_bottom(False))
    return (x, TOP[fr.aspect], fr.W - x, bottom)


# ----------------------------------------------------------------------------- one candidate
def _tallest(cast: Sequence[str]) -> float:
    return max(CH.ABOVE.get(c, CH.TALLEST) * CH.SIZE.get(c, 1.0) for c in cast)


def _candidate(fr: Frame, arr: str, fig_h: float, cast: Sequence[str], speaker: str, top: float, feet: float, captions: bool) -> Optional[Dict[str, Any]]:
    W, H = float(fr.W), float(fr.H)
    n = len(cast)
    ppu = fig_h * H / _tallest(cast)
    lo, hi = EDGE * W, W - max(float(fr.right_reserve), EDGE * W)
    cm = SIDE[fr.aspect] * W
    gap = FIG_GAP * W
    ov = 0.0
    if arr == "beside":
        rw = CL._row_w(cast, ppu, gap)
        xs, right = CL._row(cast, ppu, lo, gap)
        if right > 0.5 * W:                                       # the cast would take half the frame: no board worth the name
            return None
        paper = (right + SIDE_GAP * W, top, W - cm, feet - BASE * H)
        sides = [1] * n
        del rw
    else:   # stack: the cast in a row, centred, under the board
        rw = CL._row_w(cast, ppu, gap if n > 1 else 0.0)
        if rw > hi - lo:
            return None
        xs, _ = CL._row(cast, ppu, (lo + hi) / 2.0 - rw / 2.0, gap if n > 1 else 0.0)
        sides = [1 if x < W / 2.0 else -1 for x in xs]
        head = feet - (_tallest(cast) + CL.HEAD_ROOM) * ppu
        ov = OVERLAP * _tallest(cast) * ppu
        paper = (cm, top, W - cm, head - GAP_Y * H + ov)
    x0, y0, x1, y1 = paper
    if x1 - x0 <= 0 or y1 - ov - y0 <= 0:
        return None
    sx = xs[cast.index(speaker)] if speaker in cast else xs[0]
    figures = [{"character": c, "x": x, "ppu": ppu, "ground": feet, "lift": 0.0, "content_side": sides[i], "slot": i, "toward": 0.0 if c == speaker else (1.0 if sx > x else -1.0)}
               for i, (c, x) in enumerate(zip(cast, xs))]
    content = (x0, y0, x1, y1 - ov)
    return {"arrangement": arr, "figures": figures, "paper": paper, "content": content, "ppu": ppu, "fig_h": _tallest(cast) * ppu / H, "band": (top, feet), "overlap": ov}


def problems(fr: Frame, cand: Dict[str, Any], on_ground: Optional[Callable[[float, float, float], bool]] = None) -> List[str]:
    """THE QUALITY CHECKS of a v3 stage (the geometry rules as assertions); [] = it may be drawn."""
    W, H = float(fr.W), float(fr.H)
    out: List[str] = []
    figs = cand["figures"]
    top, feet = cand["band"]
    lo, hi = EDGE * W - 0.5, W - max(float(fr.right_reserve), EDGE * W) + 0.5
    boxes = [CL.figure_box(f) for f in figs]
    for f, b in zip(figs, boxes):
        if b[0] < lo or b[2] > hi:
            out.append(f"figure_outside_frame:{f['character']}")
        if b[1] < top - 0.5:
            out.append(f"head_above_safe_top:{f['character']}")
        if on_ground is not None and not on_ground(f["x"], feet, f["ppu"]):
            out.append(f"feet_off_ground:{f['character']}")
    for i in range(len(figs)):
        for j in range(i + 1, len(figs)):
            if CL._overlap(boxes[i], boxes[j]) > 0.0:
                out.append("figures_overlap")
    c = cand["content"]
    if c[0] < 0 or c[2] > W or c[1] < top - 0.5 or c[3] > feet + 0.5:
        out.append("board_outside_band")
    for f, b in zip(figs, boxes):
        if CL._overlap(c, CL.head_box(f)) > 0.0:
            out.append(f"board_over_face:{f['character']}")
        if CL._overlap(c, b) > 0.0:
            out.append(f"board_over_body:{f['character']}")
    share = (c[2] - c[0]) * (c[3] - c[1]) / (W * H)
    if share < MIN_SHARE[fr.aspect]:
        out.append("board_too_small")
    if cand["fig_h"] < MIN_FIG[fr.aspect] - 1e-6:
        out.append("figure_too_small")
    return out


def _score(fr: Frame, c: Dict[str, Any]) -> float:
    x0, y0, x1, y1 = c["content"]
    w, h = x1 - x0, y1 - y0
    ratio = w / max(1.0, h)
    shape = min(1.0, MAX_RATIO / ratio, ratio / 0.55)
    return (w * h) / (fr.W * fr.H) * shape + 0.10 * c["fig_h"]


def stage(scene: Dict[str, Any], aspect: str, captions: bool = True, ground: Optional[float] = None, on_ground: Optional[Callable[[float, float, float], bool]] = None,
          frame: Optional[Frame] = None) -> Optional[Dict[str, Any]]:
    """THE v3 stage of a cast scene, a pure function of (aspect, cast, backdrop): the same for every speaker and every kind of content.
    scene: {"cast": [ids, 1 to 3], "speaker": id}. ground: the y of the backdrop's stage plan line (design units; the baseline is never above it); on_ground(x, y, ppu): does the backdrop hold a foot there?
    -> {"id", "arrangement", "figures", "paper" (the board's rectangle as drawn), "content" (what the board holds: paper without its overlap strip), "ppu", "fig_h", "band", "baseline", "overlap",
        "share" (content area as a share of the frame), "repairs"}, or None when no candidate passes (the caller keeps the layout it had)."""
    fr = frame if frame is not None else CL.stage_frame(Frame.parse(aspect, "1080p"), "tiktok")
    cast = [c for c in (scene.get("cast") or []) if c in CH.SIZE][:3]
    if not cast or aspect not in FIG:
        return None
    speaker = scene.get("speaker") if scene.get("speaker") in cast else cast[0]
    n = len(cast)
    top = TOP[aspect]
    base = CL.feet_line(fr, captions)
    H = float(fr.H)
    rows = [base]
    if on_ground is not None:                                          # a catalog backdrop: as low as its ground allows, never above the stage plan's own line
        floor = min(base, float(ground)) if ground is not None else base
        y = base
        while y - ROWS * H >= floor - 0.5:
            y -= ROWS * H
            rows.append(y)
        if rows[-1] > floor + 0.5:
            rows.append(floor)
    repairs: List[str] = []
    best: Optional[Tuple[float, Dict[str, Any]]] = None
    for arr, table in FIG[aspect].items():
        done = False
        for feet in rows:
            for k in LADDER:
                cand = _candidate(fr, arr, table[n] * k, cast, speaker, top, feet, captions)
                if cand is None:
                    repairs.append(f"{arr}@{k}:does_not_fit")
                    continue
                bad = problems(fr, cand, on_ground)
                if bad:
                    repairs.append(f"{arr}@{feet:.0f}/{k}:{bad[0]}")
                    if any(b.startswith("feet_off_ground") for b in bad):
                        break                                          # a smaller figure stands on the same spot: the next row up
                    continue
                s = _score(fr, cand)
                if best is None or s > best[0]:
                    best = (s, {**cand, "baseline": feet, "scale": k})
                done = True
                break
            if done:
                break
    if best is None:
        return None
    c = best[1]
    W = float(fr.W)
    share = (c["content"][2] - c["content"][0]) * (c["content"][3] - c["content"][1]) / (W * H)
    return {**c, "id": f"S3 {aspect} x{n} {c['arrangement']}", "share": share, "repairs": repairs[:12]}
