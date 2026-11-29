#!/usr/bin/env python3
"""Re-derive the ground lines, the stage plans and the per-shape numbers of the stored stand zones, model-free (the polygons stay as they are; same as vector_stage_build.py).

  python backend/scripts/vector_stand_rederive.py [--zones common/vector_stand_zones.json]

Run after the engine's placement rules change (docs/SEA_DEFECTS_2026-11-28.md): the lines are a function of the polygons and the layout, so no vision model is involved.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ.setdefault("STAND_ZONES_PATH", os.path.join(HERE, "..", "lambdas", "common", "vector_stand_zones.json"))



def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zones", default=os.environ["STAND_ZONES_PATH"])
    a = ap.parse_args()
    import vector_stage_build as vsb
    vsb.build(a.zones, os.path.join(os.path.dirname(os.path.abspath(a.zones)), "vector_stage_plans.json"), vsb.DEFAULT_OVERRIDES)


if __name__ == "__main__":
    main()
