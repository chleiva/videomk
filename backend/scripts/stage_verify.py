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
                        props = props_for(bd, n, side, board)
                        lay = lay_of(props, aspect)
                        checked += 1
                        tag = (bd, aspect, n, "board" if board else "no board", side)
                        if lay.get("unplaced"):
                            fails.append((tag, "unplaced although the plan holds this cast"))
                            continue
                        if lay_of(props, aspect) != lay:
                            fails.append((tag, "layout is not deterministic"))
                        bad = sp.layout_problems(bd, aspect, lay)
                        cast = props.get("cast") or [props["character"]]
                        for b in sp.real_boxes(lay, aspect, cast):
                            if b[0] < 0 or b[2] > 1 or b[1] < 0 or b[3] > 1.0005:
                                bad.append(f"silhouette outside the frame {tuple(round(v, 3) for v in b)}")
                            x0, y0, x1, y1 = (v / d for v, d in zip(lay["content"], (fr.W, fr.H, fr.W, fr.H)))
                            if not (b[2] <= x0 or b[0] >= x1 or b[3] <= y0 or b[1] >= y1):
                                bad.append("a silhouette overlaps the board")
                        for other, kw in (("planner side", {"planner_side": "right" if side == "left" else "left"}),):
                            if n >= 2 and lay_of(props_for(bd, n, side, board, **kw), aspect) != lay:
                                bad.append("the planner's side changed the layout of a conversation")
                        if sz.holds(bd, aspect, n) is not True and n <= 3:
                            bad.append("stand_zone.holds says no")
                        for why in bad:
                            fails.append((tag, why))
    fresh = sp.build_all()
    if json.dumps(fresh, sort_keys=True) != json.dumps({"version": sp._data().get("version", 1), "plans": plans}, sort_keys=True):
        fails.append((("stored plans",), "differ from a fresh computation: run backend/scripts/vector_stage_build.py"))
    print(f"checked {checked} layouts: {len(plans)} backdrops, shapes {sorted(table)}")
    print("backdrops holding a cast of N (with a board):")
    for aspect in ("16:9", "9:16", "1:1", "4:5"):
        t = table.get(aspect, {})
        print(f"  {aspect:5s} " + "  ".join(f"N={n}: {t.get(n, 0):3d}" for n in (1, 2, 3, 4)))
    if fails and not a.quiet:
        for tag, why in fails[:40]:
            print("FAIL", tag, why)
    print(f"{len(fails)} failures")
    if a.json:
        json.dump({"checked": checked, "backdrops": len(plans), "table": {k: {str(n): c for n, c in v.items()} for k, v in table.items()}, "failures": [[list(t), w] for t, w in fails]}, open(a.json, "w"), indent=1)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
