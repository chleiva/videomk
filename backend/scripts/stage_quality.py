#!/usr/bin/env python3
"""The quality of every stored stage plan, per (backdrop, shape, cast size): figure scale relative to nominal, board width share, the clear gap, the ranking tier (R208, docs/CARTOON_STAGE_PLANS_2026-11-29.md).

  python backend/scripts/stage_quality.py [--csv OUT.csv] [--before OLD_PLANS.json]

No model, no picture: it reads engine/stage_plan.py's `quality`. Prints, per shape and cast size, how many backdrops hold the cast, how many at full size (tier 0) and the figure scale's quartiles;
with --before (an earlier vector_stage_plans.json) also how many held it before and which backdrops lost it. Clutter behind the figures is not measured: the stored zones do not hold the painted objects.
"""
import argparse
import csv
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lambdas"))

from engine import stage_plan as sp  # noqa: E402


def rows():
    out = []
    for bd, shapes in sorted((sp._data().get("plans") or {}).items()):
        for asp, rec in sorted(shapes.items()):
            for n in rec["casts"]:
                for side in (("left", "right") if n == 1 else (None,)):
                    q = sp.quality(bd, asp, n, side)
                    if q:
                        out.append({"backdrop": bd, "shape": asp, "n": n, "side": side or "", **q})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    ap.add_argument("--before")
    a = ap.parse_args()
    rs = rows()
    before = json.load(open(a.before))["plans"] if a.before else None
    print("shape  N  holds(before)  tier0  tier1   rel min / median / max   board_w median   gap min")
    for asp in ("16:9", "1:1", "4:5", "9:16"):
        for n in (1, 2, 3, 4):
            v = [r for r in rs if r["shape"] == asp and r["n"] == n and r["side"] in ("", "left")]
            if not v:
                continue
            b = sum(1 for bd, s in (before or {}).items() if n in (s.get(asp) or {}).get("casts", [])) if before else None
            rel = [r["rel"] for r in v]
            print(f"{asp:5s} {n}  {len(v):3d}{'' if b is None else f' ({b:3d})'}      {sum(r['tier'] == 0 for r in v):3d}   {sum(r['tier'] == 1 for r in v):3d}     {min(rel):.2f} / {statistics.median(rel):.2f} / {max(rel):.2f}      {statistics.median(r['board_w'] for r in v):.2f}           {min(r['gap'] for r in v):.3f}")
    if before:
        for asp in ("16:9", "1:1"):
            for n in (2, 3):
                lost = sorted(bd for bd, s in before.items() if n in (s.get(asp) or {}).get("casts", []) and n not in sp.casts(bd, asp))
                print(f"lost {asp} N={n}: {len(lost)} {lost}")
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rs[0]))
            w.writeheader()
            w.writerows(rs)
        print("wrote", a.csv, len(rs), "rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
