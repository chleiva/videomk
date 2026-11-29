#!/usr/bin/env python3
"""Planner v3, PLAN ONLY, live (R182): calls engine.v3.director.direct with the real model on the QA account. No render, no speech, no video, no web search.

    AWS_PROFILE=qa python3 scripts/v3_plan_only.py --prompt "How vaccines work" --minutes 3 --out plan.json --max-cost 0.25
    AWS_PROFILE=qa python3 scripts/v3_plan_only.py --prompt "Cómo funcionan las vacunas" --minutes 3 --language es --out plan_es.json
    AWS_PROFILE=qa python3 scripts/v3_plan_only.py --prompt "How vaccines work" --minutes 3 --treatment on --out plan_t.json    # with the producer's treatment (docs/ENGINE_V3_TREATMENT.md)

Costs: the v3 stages (result["spend"], per stage in research.v3), plus any v2 call the director still makes through the Plan step's callables (the length extension, the whiteboard check, a fallback).
`--max-cost` stops the run (SystemExit) before a call that would start past the cap. One run is about USD 0.10. Writes the plan JSON and prints sizes and costs. Never prints credentials."""
import argparse
import json
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend", "lambdas"))
sys.path.insert(0, os.path.join(ROOT, "backend"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--minutes", type=float, default=3.0)
    ap.add_argument("--language", default=None)
    ap.add_argument("--aspect", default="16:9")
    ap.add_argument("--out", required=True, help="where to write the plan (and its sibling .report.json)")
    ap.add_argument("--treatment", choices=("on", "off"), default="off", help="write the producer's treatment before the beat sheet (planner v3 only)")
    ap.add_argument("--max-cost", type=float, default=0.25, help="USD cap for this run")
    ap.add_argument("--region", default=os.environ.get("AWS_REGION") or "us-west-2")
    a = ap.parse_args()
    os.environ.setdefault("BEDROCK_REGION", a.region)
    os.environ.setdefault("AWS_DEFAULT_REGION", a.region)
    from engine import library, llm
    from engine.v3 import director, stages

    spent = {"v2_callables": 0.0, "v3": 0.0}
    timing = []   # one row per model call of the v3 stages: what it was, how long it took (wall clock), what it cost

    def guard() -> None:
        if spent["v2_callables"] + spent["v3"] >= a.max_cost:
            raise SystemExit(f"cost cap {a.max_cost} reached ({spent}); stopped")

    def chat(*args, **kw):
        guard()
        t0 = time.monotonic()
        reply = stages.llm_chat(*args, **kw)
        spent["v3"] += float(reply.meta.get("cost_usd") or 0.0)
        system = args[0] if args else kw.get("system", "")
        label = "treatment" if system.startswith("You are the PRODUCER") else "s1" if system.startswith("You are the writer") else "s2" if system.startswith("You fill in the PROPS") else "other"
        timing.append({"call": label, "seconds": round(time.monotonic() - t0, 1), "cost_usd": round(float(reply.meta.get("cost_usd") or 0.0), 6), "tokens_in": reply.meta.get("tokens_in"), "tokens_out": reply.meta.get("tokens_out")})
        return reply

    def ask_small(system, user, max_tokens=120):
        guard()
        text, meta = llm.complete(system, user, max_tokens=max_tokens, model=llm.REVIEW_MODEL, effort="low")
        spent["v2_callables"] += meta["cost_usd"]
        return text

    def ask_big(system, user, effort=None):
        guard()
        text, meta = llm.complete(system, user, max_tokens=12000, effort=effort or "low")
        spent["v2_callables"] += meta["cost_usd"]
        return text

    tracks = library.clean_catalog(json.load(open(os.path.join(ROOT, "backend", "tests", "fixtures", "v3_prompts", "music_catalog.json"), encoding="utf-8")))
    from engine import research
    captured = {}
    real_gather = research.gather_notes

    def gather(*args, **kw):   # the notes the writer is given, kept in the report (a fixture for the tests)
        out = real_gather(*args, **kw)
        captured["notes"] = out[0]
        return out
    research.gather_notes = gather
    t_all = time.monotonic()
    res = director.direct(a.prompt, minutes=a.minutes, ask_small=ask_small, ask_big=ask_big, language=a.language, options={"aspect": a.aspect}, music_tracks=tracks, chat=chat,
                          **({"treatment": True} if a.treatment == "on" else {}))
    wall = round(time.monotonic() - t_all, 1)
    if not res.get("legit"):
        print("not legit:", res.get("reason"))
        return 1
    plan, info = res["plan"], res["research"]
    v3 = info.get("v3", {})
    report = {"planner": plan.get("planner"), "fallback": info.get("v3_fallback"), "beats": len(plan["beats"]), "words": sum(len(b.get("narration", "").split()) for b in plan["beats"]),
              "scene_types": [b["scene"]["type"] for b in plan["beats"]], "title": plan["title"], "v3": v3, "v3_events": v3.get("events"), "spend": res["spend"], "v2_callables_usd": round(spent["v2_callables"], 6),
              "total_usd": round(res["spend"]["parts"].get("script", 0.0) + spent["v2_callables"], 6), "warnings": res["warnings"][:12], "music": plan.get("music"), "v3_stages": info.get("v3_stages"), "treatment": info.get("treatment"), "wall_seconds": wall, "calls": timing, "notes": captured.get("notes", "")}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    with open(os.path.splitext(a.out)[0] + ".report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: report[k] for k in ("planner", "fallback", "beats", "words", "total_usd", "v2_callables_usd", "v3_events", "music")}, ensure_ascii=False))
    for name, s in (v3.get("stages") or {}).items():
        print(f"  {name:14s} calls={s['calls']} in={s['tokens_in']} out={s['tokens_out']} cache_read={s['cache_read_tokens']} cache_write={s['cache_write_tokens']} usd={s['cost_usd']:.4f}")
    print("types:", " ".join(report["scene_types"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
