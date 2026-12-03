#!/usr/bin/env python3
"""The numbers the public website may state about credits and plans, written ONCE from the code that enforces them (R309, docs/WEBSITE_SPRINT1_2026-12-01.md).

  python3 backend/scripts/gen_plan_facts.py            write frontend/src/data/plan-facts.json
  python3 backend/scripts/gen_plan_facts.py --check    exit 1 when the committed file differs (scripts/site.sh build runs this before every marketing build)

Sources: backend/lambdas/common/plans.py (PLANS, the DEFAULT of each knob in KNOBS), engine/format_options.py (the 4K multiplier), common/pricing.py (the longest video).
The knobs are runtime values (one SSM parameter per stage): when the owner changes `welcome_credits`, `free_weekly_credits`, `weekly_allowance` or `free_daily_credits` on production,
change the default in plans.py in the same commit and run this script, or the home page will say the old number. No AWS call, no dependency beyond the standard library."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
# What PRODUCTION runs (SSM /videomk/prod/plans/config, read 3 Dec 2026: credit_scale 10, welcome_credits 30, free_weekly_credits 30). The public site is the prod site, and every
# credit number on it is in ledger credits, so these override the code defaults below. Change a prod knob -> change it here, run this script, rebuild the site.
PROD_KNOBS = {"credit_scale": 10, "welcome_credits": 30, "free_weekly_credits": 30}
# R358 (3 Dec 2026, owner: per-minute credits rounded UP to whole numbers): the per-look price list (plans.KNOBS price_floor_table: whiteboard 3, cartoon 2, real 2 per started minute at scale 1; recording-led
# and decks 1) is what the site states once production runs `price_floor` on. The lead sets that knob on prod with the owner's yes, in the same step as the site build (docs/COST_LEVERS_2026-11-28.md section 8).
PROD_PRICE_FLOOR = "on"
OUT = os.path.join(HERE, "..", "..", "frontend", "src", "data", "plan-facts.json")


def facts() -> dict:
    from common import plans, pricing
    from engine import format_options

    knob = {k: v[0] for k, v in plans.KNOBS.items()}
    knob.update(PROD_KNOBS)
    scale = int(knob["credit_scale"])
    table = knob["price_floor_table"] if PROD_PRICE_FLOOR == "on" else {}
    per_look = {look: int(round(float(table.get(look, {}).get("per_min") or 1) * scale)) for look in ("whiteboard", "cartoon", "real")}   # ledger credits for a started minute of 1080p (per_min x the ledger scale)
    weekly = bool(knob["weekly_allowance"])
    def plan(pid: str) -> dict:
        p = plans.PLANS[pid]
        return {"name": p["name"], "credits_per_month": p["credits_per_month"] * scale, "max_seconds": p["max_seconds"], "max_resolution": p["resolutions"][-1],
                "attachments_per_video": int(knob[f"photos_per_video_{pid}"]), "watermark_forced": bool(p["watermark_forced"]), "commercial_use": bool(p["commercial_use"])}
    return {
        "_generated": "by backend/scripts/gen_plan_facts.py from backend/lambdas/common/plans.py: do not edit by hand",
        "credit_unit_seconds": 60,
        "credit_scale": scale,
        "credits_per_minute": scale,
        "credits_per_minute_by_look": {**per_look, "recording_and_decks": scale},
        "max_plan_credits": int(plans.PLANS["max"]["credits_cap"]) * scale,
        "max_minutes": int(pricing.MAX_MINUTES),
        "multiplier_4k": int(format_options.MULTIPLIER_4K),
        "free": {"welcome_credits": int(knob["welcome_credits"]), "welcome_valid_days": int(knob["welcome_valid_days"]),
                 "cadence": "weekly" if weekly else "daily",
                 "recurring_credits": int(knob["free_weekly_credits"] if weekly else knob["free_daily_credits"])},
        "plans": {pid: plan(pid) for pid in plans.ORDER},
    }


def text() -> str:
    return json.dumps(facts(), indent=1, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    new = text()
    if "--check" in sys.argv:
        old = open(OUT, encoding="utf-8").read() if os.path.isfile(OUT) else ""
        if old != new:
            print("frontend/src/data/plan-facts.json is stale: run python3 backend/scripts/gen_plan_facts.py", file=sys.stderr)
            sys.exit(1)
        print("plan-facts.json is up to date")
    else:
        open(OUT, "w", encoding="utf-8").write(new)
        print("wrote", os.path.relpath(OUT))
