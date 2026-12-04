"""R542 (docs/SKETCH_OVERLAP_ROOT_CAUSE.md): ONE occupancy model for everything a board holds, checked before anything else (marks, arrows, drawing) is added.

Why: the board compiler placed each solid thing (a drawing, a written block, a chart, a label beside one) on its own, from its own zone, and only REPORTED an overlap afterwards
(`report["overlaps"]`, a warning that nothing read). So two blocks whose zones were fine one by one could stand on each other ("4 millones $" wrapped to three lines, taller than its zone,
over "Oprah 2000"), and a tick could leave the board. This module is the shared model:

  * `rects(g)`    the REAL ink of a placed thing: written words (the pen path of their letters, `spec.word_inks`), a chart (its strokes and every number and label it writes), a
                  drawing (its box less the empty corners: the same cross `spec._own_inks` uses). Pure data, board units.
  * `conflicts()` every pair of things whose ink rectangles cross by more than TOL in both axes, and every thing whose ink leaves the safe margin of the board. The hard invariant.
  * `first_free()` the nearest place (a translation) where a group of rectangles fits among the others, scanned on a fixed grid in a fixed order: deterministic.
  * `LADDER`      what happens to the loser of a conflict, in this order and never another: move, then shrink (drawing, chart, text size down to TEXT_MIN, a block wraps narrower),
                  move again, ... and last of all a thing of low priority is dropped (a thing nothing else depends on is never kept ON TOP of another).
The compiler (`spec.compile_board`) runs `settle()` after the solids are placed and again after the marks and arrows, so the invariant also holds for the finished board; a test
(`tests/test_sketch_overlap_r542.py`) sweeps random contents, every aspect and several scripts and asserts `report["occupancy"]["violations"] == []`.
"""
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

Rect = Tuple[float, float, float, float]

TOL = 6.0            # an intersection thinner than this in either axis is not an overlap (the soft edge of a marker stroke)
SAFE = 8.0           # no ink nearer than this to the edge of the board (the writing area keeps this inside what the frame shows)
GRID = 24.0          # the free-place scan step, board units
GAP = 14.0           # a moved block keeps this clear space from the others
SHRINKS = (0.88, 0.76, 0.64, 0.52)      # the factors of the shrink steps (a drawing's size, a chart's size, a text's size down to its floor; a text block also wraps narrower)
WRAPS = (0.9, 0.8, 0.7, 0.6)           # ... and how much narrower a text block's lines may run at each of those steps
MAX_ROUNDS = 40


def _inter(a: Rect, b: Rect) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > TOL and min(a[3], b[3]) - max(a[1], b[1]) > TOL


def _union(boxes: Sequence[Rect]) -> Rect:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def rects(g: Dict[str, Any], word_ink: Callable[..., List[Rect]]) -> List[Rect]:
    """The ink rectangles of a placed solid (kinds draw, write, chart)."""
    k = g["kind"]
    if k == "write":
        return list(g.get("inks") or [g["box"]])
    if k == "draw":
        x0, y0, x1, y1 = g["box"]
        dx, dy = 0.2 * (x1 - x0), 0.2 * (y1 - y0)
        return [(x0, y0 + dy, x1, y1 - dy), (x0 + dx, y0, x1 - dx, y1)]
    if k == "chart":
        out: List[Rect] = []
        pts = [p for s in g["strokes"] for p in (s if len(s) else [])]
        if pts:
            xs = [float(p[0]) for p in pts]
            ys = [float(p[1]) for p in pts]
            out.append((min(xs) - 10.0, min(ys) - 10.0, max(xs) + 10.0, max(ys) + 10.0))
        for blk, org in g["texts"]:
            out += word_ink(blk, org, "pen", g.get("hand", "neat"))
        return out
    return []


def conflicts(items: Dict[str, List[Rect]], W: float, H: float) -> List[Tuple[str, str]]:
    """-> [(a, b)] pairs of things whose ink crosses, and [(a, "board")] things that leave the safe margin. Order: by the order of `items` (insertion order)."""
    ids = list(items)
    out: List[Tuple[str, str]] = []
    for i, a in enumerate(ids):
        for c in ids[i + 1:]:
            if any(_inter(p, q) for p in items[a] for q in items[c]):
                out.append((a, c))
    for a in ids:
        if any(p[0] < SAFE or p[1] < SAFE or p[2] > W - SAFE or p[3] > H - SAFE for p in items[a]):
            out.append((a, "board"))
    return out


def first_free(mine: Sequence[Rect], others: Sequence[Rect], W: float, H: float, home: Tuple[float, float] = (0.0, 0.0)) -> Optional[Tuple[float, float]]:
    """The translation (dx, dy) of smallest length, on a GRID-unit lattice, that puts every rectangle of `mine` inside the safe margin and clear (GAP) of every rectangle of `others`;
    ties: smaller |dy|, then smaller dx. None when there is no such place on the board."""
    if not mine:
        return None
    box = _union(mine)
    lo_x, hi_x = SAFE - box[0], W - SAFE - box[2]
    lo_y, hi_y = SAFE - box[1], H - SAFE - box[3]
    if lo_x > hi_x or lo_y > hi_y:
        return None
    grown = [(o[0] - GAP, o[1] - GAP, o[2] + GAP, o[3] + GAP) for o in others]
    cands: List[Tuple[float, float, float, float]] = []
    nx, ny = int((hi_x - lo_x) // GRID) + 1, int((hi_y - lo_y) // GRID) + 1
    for i in range(nx + 1):
        dx = min(lo_x + i * GRID, hi_x)
        for j in range(ny + 1):
            dy = min(lo_y + j * GRID, hi_y)
            cands.append(((dx - home[0]) ** 2 + (dy - home[1]) ** 2, abs(dy - home[1]), dx, dy))
    cands.sort()
    for _, _, dx, dy in cands:
        moved = [(p[0] + dx, p[1] + dy, p[2] + dx, p[3] + dy) for p in mine]
        if not any(_inter(m, o) for m in moved for o in grown):
            return dx, dy
    return None
