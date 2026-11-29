#!/usr/bin/env python3
"""Verify EVERY stage plan with the engine's own layout function: no model, no render of video (docs/CARTOON_STAGE_PLANS_2026-11-29.md).

  python backend/scripts/stage_verify.py [--json OUT.json] [--quiet]

For every backdrop that has a plan (the catalog and the drawn grounds) x every shape it is served in x every cast size 1..4 x with a board and without (a talk-only scene) x, for one
character, both sides, the layout is computed with `presenter.layout` (the very function the renderer calls) and these are asserted:
  * every foot point is on the ground mask (no hazard, no water, not the frame edge) and on the ground line band;
  * the feet are above the caption lines, the heads below the top margin, every body inside the frame (the figures' MEASURED silhouettes, not boxes: engine/stage_plan.silhouettes);
  * the board is inside the safe box, clear of the caption band and of the corner mark's rows;
  * no figure overlaps the board (pixel boxes), so the board can never be behind a character (the renderer draws the board first, then the figures: backend/tests/test_stage_plan.py);
  * the planner's own `side` / `board` / positions change nothing for a conversation (the plan decides);
  * determinism: the layout, and the stored plan against a fresh computation, are identical.
  * R212, the TWO-PLACE layouts of a conversation (it changes place once, at a chapter boundary, from 10 scenes on: art_direction.two_places): for every backdrop that holds a cast of N (N = 2, 3, 4,
    every shape) taken as the first place, the second place the rule picks (art_direction.second_place over [first, next two of the ranked set]) is laid out with the same cast, and BOTH places must
    pass every check above (feet on the ground and on the one line, bodies in the frame, the board clear of every figure), have the same characters left to right, and differ. The count of pairs that
    also keep every character on the same side of the frame is printed (a choice where the geometry allows, not a failure).
Exit code 1 and the list of failures when anything is broken. Prints the rule table (how many backdrops hold each cast size in each shape).
"""
import argparse
import json
import os
import sys
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ.setdefault("PRESENTERS", "1")

from engine import stage_plan as sp  # noqa: E402
from engine import stand_zone as sz  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.scenes.elements import presenter as pe  # noqa: E402

CAST4 = ["fox", "bear", "owl", "cat"]


def lay_of(props, aspect):
    fr = Frame.parse(aspect, "1080p")
    ctx = SimpleNamespace(frame=fr, captions=True, top=fr.margin_top, bottom=fr.content_bottom(True), box=fr.box(True))
    return pe.layout(props, ctx)


def props_for(bd, n, side="left", board=True, planner_side=None):
    cast = CAST4[:n]
    p = {"character": cast[0], "side": planner_side or side, "backdrop": bd}
    if n >= 2:
        p["cast"] = cast
    if board:
        p["heading"] = "Heading"
        p["points"] = ["one", "two"]
    else:
        p["talk"] = True
    return p


def layout_failures(bd, aspect, n, side, board, planner_side_check=True):
    """Every rule applied to the engine's layout of one scene (what the renderer will draw): -> (props, lay, [broken rules])."""
    fr = Frame.parse(aspect, "1080p")
    props = props_for(bd, n, side, board)
    lay = lay_of(props, aspect)
    if lay.get("unplaced"):
        return props, lay, ["unplaced although the plan holds this cast"]
    bad = []
    if lay_of(props, aspect) != lay:
        bad.append("layout is not deterministic")
    bad += sp.layout_problems(bd, aspect, lay)
    cast = props.get("cast") or [props["character"]]
    for b in sp.real_boxes(lay, aspect, cast):
        if b[0] < 0 or b[2] > 1 or b[1] < 0 or b[3] > 1.0005:
            bad.append(f"silhouette outside the frame {tuple(round(v, 3) for v in b)}")
        x0, y0, x1, y1 = (v / d for v, d in zip(lay["content"], (fr.W, fr.H, fr.W, fr.H)))
        if not (b[2] <= x0 or b[0] >= x1 or b[3] <= y0 or b[1] >= y1):
            bad.append("a silhouette overlaps the board")
    if planner_side_check and n >= 2 and lay_of(props_for(bd, n, side, board, planner_side="right" if side == "left" else "left"), aspect) != lay:
        bad.append("the planner's side changed the layout of a conversation")
    if sz.holds(bd, aspect, n) is not True and n <= 3:
        bad.append("stand_zone.holds says no")
    return props, lay, bad


def two_place_failures(plans):
    """R212: the two-place layouts: -> (pairs checked, pairs that keep every character on the same side, layouts checked, [(tag, why)])."""
    from engine import art_direction as ad

    fails, pairs, same, layouts = [], 0, 0, 0
    for aspect in ("16:9", "9:16", "1:1", "4:5"):
        for n in (2, 3, 4):
            ranked = sorted((bd for bd in plans if aspect in plans[bd] and n in plans[bd][aspect]["casts"]), key=lambda b: (ad._figure_tier(b, aspect, n), b))
            if len(ranked) < 2:
                continue
            for i, first in enumerate(ranked):
                stand = [first] + [ranked[(i + 1) % len(ranked)], ranked[(i + 2) % len(ranked)]]
                second = ad.second_place(stand, aspect, n)
                tag = (first, "->", second, aspect, n)
                if second is None or second == first:
                    fails.append((tag, "no different second place"))
                    continue
                pairs += 1
                got = []
                for bd in (first, second):
                    for board in (True, False):
                        props, lay, bad = layout_failures(bd, aspect, n, "left", board, planner_side_check=False)
                        layouts += 1
                        fails += [((bd, aspect, n, "board" if board else "no board", "two-place"), why) for why in bad]
                        if board and not lay.get("unplaced"):
                            got.append(lay)
                if len(got) == 2:
                    a, b = got
                    ca, cb = [f["character"] for f in a["figures"]], [f["character"] for f in b["figures"]]
                    if ca != cb or ca != CAST4[:n]:
                        fails.append((tag, f"the characters change across the cut {ca} -> {cb}"))
                    for lay in (a, b):
                        xs = [f["x"] for f in lay["figures"]]
                        if xs != sorted(xs):
                            fails.append((tag, "the characters are not left to right in cast order"))
                        if len({round(f["ground"], 6) for f in lay["figures"]}) != 1:
                            fails.append((tag, "more than one ground line"))
                    if sp.slot_sides(first, aspect, n) == sp.slot_sides(second, aspect, n):
                        same += 1
    return pairs, same, layouts, fails


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    fails, checked = [], 0
    table = {}
    plans = sp._data().get("plans") or {}
    for bd in sorted(plans):
        for aspect in sorted(plans[bd]):
            rec = plans[bd][aspect]
            fr = Frame.parse(aspect, "1080p")
            for n in rec["casts"]:
                row = table.setdefault(aspect, {}).setdefault(n, 0)
                table[aspect][n] = row + 1
                for board in (True, False):
                    for side in (("left", "right") if n == 1 else ("left",)):
                        checked += 1
                        tag = (bd, aspect, n, "board" if board else "no board", side)
                        for why in layout_failures(bd, aspect, n, side, board)[2]:
                            fails.append((tag, why))
    fresh = sp.build_all()
    if json.dumps(fresh, sort_keys=True) != json.dumps({"version": sp._data().get("version", 1), "plans": plans}, sort_keys=True):
        fails.append((("stored plans",), "differ from a fresh computation: run backend/scripts/vector_stage_build.py"))
    pairs, same, tp_layouts, tp_fails = two_place_failures(plans)
    fails += tp_fails
    print(f"checked {checked} layouts: {len(plans)} backdrops, shapes {sorted(table)}")
    print(f"two-place layouts (R212): {pairs} first/second pairs (N = 2, 3, 4, every shape), {tp_layouts} layouts, {same} pairs keep every character on the same side of the frame, {len(tp_fails)} failures")
    print("backdrops holding a cast of N (with a board):")
    for aspect in ("16:9", "9:16", "1:1", "4:5"):
        t = table.get(aspect, {})
        print(f"  {aspect:5s} " + "  ".join(f"N={n}: {t.get(n, 0):3d}" for n in (1, 2, 3, 4)))
    if fails and not a.quiet:
        for tag, why in fails[:40]:
            print("FAIL", tag, why)
    print(f"{len(fails)} failures")
    if a.json:
        json.dump({"checked": checked, "two_place": {"pairs": pairs, "same_side": same, "layouts": tp_layouts}, "backdrops": len(plans), "table": {k: {str(n): c for n, c in v.items()} for k, v in table.items()}, "failures": [[list(t), w] for t, w in fails]}, open(a.json, "w"), indent=1)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
