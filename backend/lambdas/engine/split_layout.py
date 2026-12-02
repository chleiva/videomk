"""R354, the LAYOUT of a split board for the card it will really be drawn in (docs/RECORDING_LED_SPLIT_R337.md, R354).

The whiteboard engine lays a board out in a 3x3 grid of zones for a given size in board units and reports what it made (`report`: boxes, overlaps, collisions, close texts, arrows that found no way, text
sizes, coverage). Until R354 a split board was laid out for ONE assumed card (half a frame) and the pattern of zones did not depend on the card's shape: in a narrow card two labels met ("Tipo de" over
"Editor de trabajo"), the headline of the board sat off the middle because the camera centred on the ink.

`fit_board(props, card_w, card_h)` takes the items of a board (as `split_boards.build_items` makes them: heading `h`, things `k1..`, a drawing's words `k1t`, arrows `a..`, underline `u`) and the real card in
design units, and tries layouts best-looking first: for each writing scale `k` (board units per design unit, the smaller the bigger the writing), each pattern of zones for the card's shape (wide cards:
2 to 3 columns; process boards: a flow that wraps, left to right then back along the next row) and each size set, the engine lays the board out WITHOUT drawing it and `check` scores the report. The first
layout with no complaint wins; when none is clean the one with the least penalty is used (never raises). The camera shows the WHOLE card (`fit="board"`), so the heading, centred in the grid, is centred in the card.

Pure, no model, deterministic. Used by recording_split.BoardTrack (render) and by the tests (the geometry checks on many card shapes).
"""
import copy
import json
import re
from typing import Any, Dict, List, Optional, Tuple

MIN_FONT_PX = 48.0          # smallest handwriting, in design pixels of the 1080-high frame (4.4 %): readable on a phone held sideways. The engine's own floor is 76 board units, 50.7 px at k = 1.5.
K_LADDER = (0.95, 1.1, 1.3, 1.5)   # board units per design unit, biggest writing first (the engine's default was 1.5)
PAD = 40                    # paper around the content box, design units
GAP_OTHER = 28.0            # clear space (board units) between the boxes of two different things
GAP_OWN = 6.0               # a drawing and its own label may be close, never touching
WIDE = 1.25                 # a card at least this much wider than tall takes the wide patterns
CENTRE_TOL = 0.03           # the headline's middle may be this share of the card's width off the card's middle
MIN_COVERAGE = 0.2
EDGE = 14.0

_BODY = re.compile(r"^k\d+$")


def _patterns(n: int, wide: bool, process: bool) -> List[List[str]]:
    """Zones for n things, best first. A process (arrows) follows a flow that wraps (left to right, then back along the next row); a list fills the grid in reading order. The heading owns the top row's middle."""
    n = max(1, min(6, n))
    if wide:
        lst = {1: [["centre"]], 2: [["left", "right"]], 3: [["left", "centre", "right"], ["left", "right", "bottom"]],
               4: [["left", "right", "bottom-left", "bottom-right"], ["left", "centre", "right", "bottom"]],
               5: [["left", "centre", "right", "bottom-left", "bottom-right"]], 6: [["left", "centre", "right", "bottom-left", "bottom", "bottom-right"]]}
        flow = {1: [["centre"]], 2: [["left", "right"]], 3: [["left", "centre", "right"], ["left", "bottom", "right"], ["left", "right", "bottom"]],
                4: [["left", "right", "bottom-right", "bottom-left"], ["left", "centre", "right", "bottom"]],
                5: [["left", "centre", "right", "bottom-right", "bottom-left"], ["left", "right", "bottom-right", "bottom", "bottom-left"]],
                6: [["left", "centre", "right", "bottom-right", "bottom", "bottom-left"]]}
    else:
        lst = {1: [["centre"]], 2: [["left", "right"], ["centre", "bottom"]], 3: [["left", "right", "bottom"]], 4: [["left", "right", "bottom-left", "bottom-right"]],
               5: [["left", "centre", "right", "bottom-left", "bottom-right"]], 6: [["left", "centre", "right", "bottom-left", "bottom", "bottom-right"]]}
        flow = {1: [["centre"]], 2: [["centre", "bottom"], ["left", "right"]], 3: [["left", "right", "bottom"], ["left", "bottom", "right"], ["left", "centre", "right"]],
                4: [["left", "right", "bottom-right", "bottom-left"]], 5: [["left", "centre", "right", "bottom-right", "bottom-left"]],
                6: [["left", "centre", "right", "bottom-right", "bottom", "bottom-left"]]}
    return (flow if process else lst)[n]


# size sets: (heading, drawing, label under a drawing, a written thing); the largest that is clean wins
SIZE_SETS = (("xl", "l", "m", "l"), ("l", "m", "s", "l"), ("l", "m", "s", "m"), ("l", "s", "xs", "m"))


def _relayout(items: List[Dict[str, Any]], zones: List[str], sizes: Tuple[str, str, str, str]) -> List[Dict[str, Any]]:
    out, z = [], 0
    hs, ds, ls, ws = sizes
    for it in items:
        it = dict(it)
        if it.get("id") == "h":
            it.update(zone="top-row", size=hs, align="center")   # the whole top row: the heading is centred in the CARD (in the middle zone alone a wide heading spills to the right)
        elif _BODY.match(str(it.get("id"))) and ("draw" in it or "write" in it):
            it["zone"] = zones[min(z, len(zones) - 1)]
            z += 1
            it["size"] = ds if "draw" in it else ws
        elif "near" in it and "write" in it:
            it["size"] = ls
        out.append(it)
    return out


def card_units(card_w: int, card_h: int, k: float) -> Tuple[float, float]:
    """The size of the content box of a card in board units."""
    return k * (card_w - 2 * PAD), k * (card_h - 2 * PAD)


def check(report: Dict[str, Any], units: Tuple[float, float], k: float) -> List[str]:
    """What is wrong with a laid-out board, in words (empty = clean). Measured on the engine's report for the card's content box `units`."""
    W, H = units
    bad: List[str] = []
    for key in ("overlaps", "collisions", "close_texts"):
        if report.get(key):
            bad.append(f"{key}: {report[key][:3]}")
    arrows = report.get("arrows") or {}
    for key in ("stub", "dropped"):
        if arrows.get(key):
            bad.append(f"arrow {key}: {arrows[key][:2]}")
    if report.get("crossed"):
        bad.append(f"crossed: {report['crossed'][:2]}")
    if report.get("arrow_cross"):
        bad.append("arrows cross")
    boxes, kinds = report.get("boxes") or {}, report.get("kinds") or {}
    solid = {i: b for i, b in boxes.items() if kinds.get(i) in ("draw", "write", "chart")}
    for i, (x0, y0, x1, y1) in solid.items():
        if x0 < EDGE or y0 < EDGE or x1 > W - EDGE or y1 > H - EDGE:
            bad.append(f"{i} runs off the card")
    ids = list(solid)
    for a in range(len(ids)):
        for b in range(a + 1, len(ids)):
            ia, ib = ids[a], ids[b]
            pa, pb = solid[ia], solid[ib]
            gx = max(pa[0] - pb[2], pb[0] - pa[2], 0.0)
            gy = max(pa[1] - pb[3], pb[1] - pa[3], 0.0)
            gap = (gx * gx + gy * gy) ** 0.5
            own = ia + "t" == ib or ib + "t" == ia
            if gap < (GAP_OWN if own else GAP_OTHER):
                bad.append(f"{ia} and {ib} are {gap:.0f} apart")
    for i, lines in (report.get("text_lines") or {}).items():
        n = lines if isinstance(lines, int) else len(lines or [])
        if i != "h" and n > 2:
            bad.append(f"{i} wraps to {n} lines")
    for i, size in (report.get("text_sizes") or {}).items():
        if size / k < MIN_FONT_PX - 1e-6:
            bad.append(f"{i} is {size / k:.0f} px, under {MIN_FONT_PX:.0f}")
    h = boxes.get("h")
    if h and abs((h[0] + h[2]) / 2.0 - W / 2.0) > CENTRE_TOL * W:
        bad.append("the heading is off the middle of the card")
    if solid:
        x0 = min(b[0] for b in solid.values())
        x1 = max(b[2] for b in solid.values())
        y1 = max(b[3] for b in solid.values())
        if abs((x0 + x1) / 2.0 - W / 2.0) > 0.08 * W:
            bad.append("the things are not centred")
        if y1 < 0.55 * H:
            bad.append("the bottom of the card is empty")
    if (report.get("coverage") or 0.0) < MIN_COVERAGE:
        bad.append("too empty")
    return bad


def _layout(items: List[Dict[str, Any]], props: Dict[str, Any], card_w: int, card_h: int, k: float) -> Dict[str, Any]:
    from .scenes.elements import whiteboard as wbe
    from .scenes.base import SceneCtx

    from . import recording_split as rs

    ctx = SceneCtx(frame=rs.BoardFrame("16:9", "1080p", None, None, None, None, int(card_w), int(card_h), PAD, k), captions=False)
    p = dict(props, items=items)
    _b, _c, _g, rep = wbe.build(p, 14.0, ctx, max(2, int(card_w) // 2 * 2), max(2, int(card_h) // 2 * 2), layout_only=True, fit="board")
    return rep


def _drop_last(props: Dict[str, Any], keep: int) -> Dict[str, Any]:
    """The same board with only its first `keep` things (a thing = `k<n>`, its label `k<n>t` and the arrows that touch a dropped one); the pen cues of the items that go are removed with them (cues are in the order
    of the items that have a `say`)."""
    items = props.get("items") or []
    gone = {str(it["id"]) for it in items if _BODY.match(str(it.get("id"))) and int(str(it["id"])[1:]) > keep}
    gone |= {i + "t" for i in gone}
    gone |= {str(it["id"]) for it in items if "connect" in it and (it.get("from") in gone or it.get("to") in gone)}
    gone |= {str(it["id"]) for it in items if "mark" in it and it.get("on") in gone}     # R366: the box round a written thing goes with it
    cues = list(props.get("cues") or [])
    out_items, out_cues, c = [], [], 0
    for it in items:
        has = bool(it.get("say"))
        if str(it.get("id")) not in gone:
            out_items.append(it)
            if has and c < len(cues):
                out_cues.append(cues[c])
        if has:
            c += 1
    return dict(props, items=out_items, cues=out_cues)


_CACHE: Dict[str, Tuple[Dict[str, Any], float, Dict[str, Any]]] = {}


def fit_board(props: Dict[str, Any], card_w: int, card_h: int, *, max_tries: int = 40) -> Tuple[Dict[str, Any], float, Dict[str, Any]]:
    """The layout of one board for a card, remembered for the life of the process (a pure function of the board and the card: a chunk that needs the same board again does not search again).
    -> (props with zones and sizes for this card, k, info {"tries", "clean", "problems", "k", "dropped"}). A card that is too small for all the things gets the first ones only ("dropped" counts the rest): a crowded
    board shows fewer things, never things on top of each other. Never raises: a board the engine cannot lay out is returned as it was at k = 1.5."""
    key = json.dumps([props, card_w, card_h, max_tries], sort_keys=True, default=str)
    if key in _CACHE:
        return copy.deepcopy(_CACHE[key])
    got = _fit_all(props, card_w, card_h, max_tries)
    if len(_CACHE) > 64:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = copy.deepcopy(got)
    return got


def _fit_all(props: Dict[str, Any], card_w: int, card_h: int, max_tries: int) -> Tuple[Dict[str, Any], float, Dict[str, Any]]:
    n_all = len([it for it in props.get("items") or [] if _BODY.match(str(it.get("id"))) and ("draw" in it or "write" in it)])
    best = None
    tries = 0
    for keep in range(n_all, 0, -1):
        cur = props if keep == n_all else _drop_last(props, keep)
        got = _fit(cur, card_w, card_h, max_tries)
        tries += got[2]["tries"]
        if got[2]["clean"]:
            got[2].update(tries=tries, dropped=n_all - keep)
            return got
        if best is None or len(got[2]["problems"]) < len(best[2]["problems"]):
            best = (got[0], got[1], dict(got[2], dropped=n_all - keep))
    if best is None:
        return dict(props), 1.5, {"tries": tries, "clean": False, "problems": ["no layout"], "k": 1.5, "dropped": 0}
    best[2]["tries"] = tries
    return best


def _fit(props: Dict[str, Any], card_w: int, card_h: int, max_tries: int) -> Tuple[Dict[str, Any], float, Dict[str, Any]]:
    items0 = props.get("items") or []
    body = [it for it in items0 if _BODY.match(str(it.get("id"))) and ("draw" in it or "write" in it)]
    process = any("connect" in it for it in items0)
    wide = card_w / float(max(1, card_h)) >= WIDE
    best: Optional[Tuple[int, List[Dict[str, Any]], float, List[str]]] = None
    tries = 0
    if body:
        for k in K_LADDER:
            for zones in _patterns(len(body), wide, process):
                for sizes in SIZE_SETS:
                    if tries >= max_tries:
                        break
                    tries += 1
                    items = _relayout(items0, zones, sizes)
                    try:
                        rep = _layout(items, props, card_w, card_h, k)
                    except Exception:   # noqa: BLE001 - a layout the engine refuses is skipped
                        continue
                    bad = check(rep, card_units(card_w, card_h, k), k)
                    if not bad:
                        return dict(props, items=items), k, {"tries": tries, "clean": True, "problems": [], "k": k, "report": rep}
                    if best is None or len(bad) < best[0]:
                        best = (len(bad), items, k, bad)
    if best is None:
        return dict(props), 1.5, {"tries": tries, "clean": False, "problems": ["no layout"], "k": 1.5}
    return dict(props, items=best[1]), best[2], {"tries": tries, "clean": False, "problems": best[3], "k": best[2]}
