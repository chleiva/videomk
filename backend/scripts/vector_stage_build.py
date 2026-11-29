#!/usr/bin/env python3
"""Build the stage plans of every cartoon backdrop from its stand zone: NO model call (docs/CARTOON_STAGE_PLANS_2026-11-29.md).

  python backend/scripts/vector_stage_build.py [--zones common/vector_stand_zones.json] [--plans common/vector_stage_plans.json] [--check]

For every usable backdrop and every shape it is served in (engine/stand_zone.SERVED) the plan is computed by engine/stage_plan.py from the ground mask: the ground line (one feet row),
the x of every figure for 1 to 4 characters and the board's rectangle. Two files are written:
  * `vector_stage_plans.json`   what the renderer reads (presenter._stand);
  * `vector_stand_zones.json`   the same file as before: each usable backdrop's `ground_line` per shape (y, band, figure_h, max_cast, casts 1..3) is refreshed from the plans, and `shapes` too.
A backdrop with no plan in any shape is marked not usable (it stays available for scenes without characters). Run it after ANY change to a zone's polygons (a new backdrop, a correction),
and commit both files; `backend/tests/test_stage_plan.py` fails when the stored plans differ from what this script computes.
--check: compute and compare only (exit 1 when the stored files are stale), write nothing.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
DEFAULT_ZONES = os.path.join(HERE, "..", "lambdas", "common", "vector_stand_zones.json")
DEFAULT_PLANS = os.path.join(HERE, "..", "lambdas", "common", "vector_stage_plans.json")
DEFAULT_OVERRIDES = os.path.join(HERE, "vector_stand_overrides.json")
SUFFIX = " | no shape has a ground line the engine can place on"


def dump(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, separators=(",", ":"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zones", default=DEFAULT_ZONES)
    ap.add_argument("--plans", default=DEFAULT_PLANS)
    ap.add_argument("--overrides", default=DEFAULT_OVERRIDES, help="corrections by eye: {id: {ground, hazards, add_ground, add_hazards, reason, add_reason, usable, disabled}} applied to the zones before the plans are computed")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    return build(a.zones, a.plans, a.overrides, a.check)


def build(zones_path: str = DEFAULT_ZONES, plans_path: str = DEFAULT_PLANS, overrides_path: str = DEFAULT_OVERRIDES, check: bool = False) -> int:
    """Corrections by eye, then the stage plans and the ground lines (see the module doc). Importable: vector_stand_build.py and vector_stand_rederive.py call it."""
    os.environ["STAND_ZONES_PATH"] = os.path.abspath(zones_path)
    os.environ["STAGE_PLANS_PATH"] = os.path.abspath(plans_path)
    from engine import stage_plan as sp
    from engine import stand_zone as sz

    zones = json.load(open(zones_path, encoding="utf-8"))["zones"]
    overrides = json.load(open(overrides_path, encoding="utf-8")) if overrides_path and os.path.exists(overrides_path) else {}
    for sid, o in overrides.items():   # a verdict by a person beats the model's polygons (docs/CARTOON_STAGE_PLANS_2026-11-29.md)
        if sid in zones:
            zones[sid].update({k: v for k, v in o.items() if k in ("usable", "ground", "hazards", "reason", "disabled")})
            for key in ("hazards", "ground"):   # "add_hazards" / "add_ground": polygons added to the ones the model drew (applied once: a polygon already stored is not added again)
                for poly in o.get("add_" + key, []):
                    if poly not in zones[sid].setdefault(key, []):
                        zones[sid][key].append(poly)
            zones[sid]["by_eye"] = True
            if o.get("add_reason") and o["add_reason"] not in str(zones[sid].get("reason", "")):
                zones[sid]["reason"] = (str(zones[sid].get("reason", "")) + " | " + o["add_reason"]).strip(" |")
    stored = json.load(open(zones_path, encoding="utf-8"))["zones"]
    for z in zones.values():
        z.pop("ground_line", None)
    import tempfile
    tmp = os.path.join(tempfile.mkdtemp(prefix="stage_"), "zones.json")
    dump({"version": 1, "zones": zones}, tmp)   # the masks are computed from the zones without their old lines
    sz.ZONES_PATH = tmp
    sz.reload()
    stored_plans = sp.build_all()
    plans = stored_plans["plans"]
    for sid, z in zones.items():
        if sid in plans:
            z["usable"] = True
            z["ground_line"] = {asp: sp.ground_line(rec) for asp, rec in plans[sid].items()}
        elif z.get("usable"):
            z["usable"], z["reason"] = False, (str(z.get("reason", "")) + SUFFIX).strip(" |")
    if check:
        try:
            ok = json.dumps(json.load(open(plans_path, encoding="utf-8")), sort_keys=True) == json.dumps(stored_plans, sort_keys=True) and all((stored.get(s) or {}).get("ground_line") == zones[s].get("ground_line") for s in zones)
        except (OSError, ValueError):
            ok = False
        print("stage plans are", "up to date" if ok else "STALE: run backend/scripts/vector_stage_build.py")
        return 0 if ok else 1
    dump({"version": 1, "zones": zones}, zones_path)
    dump(stored_plans, plans_path)
    sz.ZONES_PATH = os.path.abspath(zones_path)
    sp.PLANS_PATH = os.path.abspath(plans_path)
    sz.reload()
    for sid, z in zones.items():
        z["shapes"] = {asp: {"max_cast": (sz.max_cast(sid, asp) if z.get("usable") else 0), "casts": [n for n in (1, 2, 3) if z.get("usable") and sz.holds(sid, asp, n)]} for asp in sz.ASPECT_RATIO}
    dump({"version": 1, "zones": zones}, zones_path)
    n_ok = sum(1 for z in zones.values() if z.get("usable"))
    print(f"{len(zones)} backdrops, {n_ok} usable for characters, {len(plans)} with a stage plan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
