#!/usr/bin/env python3
"""Planner v3, WHITEBOARD look, PLAN ONLY, live (R182, WP4): one 1-minute whiteboard plan on the QA account. No render, no speech, no video.

    AWS_PROFILE=qa python3 scripts/v3_whiteboard_plan_only.py --out backend/tests/fixtures/v3/whiteboard_live_1min --max-cost 0.25

Costs: the v3 stages (board pass, score-loop patch rounds) plus the small calls, counted per call; `--max-cost` stops the run (SystemExit) before a call that would start past the cap
(the drawing-search embeddings of WB_SEARCH are a few cents of a cent and are not counted). Writes three files next to --out: `.plan.json` (the plan), `.report.json` (spend by stage, score
first and final, patch rounds) and `.record.json` (the request, the notes and every model reply, in order: tests/test_v3_whiteboard.py replays it offline). Never prints credentials."""
import argparse
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend", "lambdas"))
sys.path.insert(0, os.path.join(ROOT, "backend"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prompt", default="Cómo funcionan las vacunas, en un tablero blanco")
    ap.add_argument("--language", default="es")
    ap.add_argument("--aspect", default="9:16")
    ap.add_argument("--minutes", type=float, default=1.0)
    ap.add_argument("--out", required=True, help="path prefix of the three files written")
    ap.add_argument("--max-cost", type=float, default=0.25)
    ap.add_argument("--region", default=os.environ.get("AWS_REGION") or "eu-west-1")
    ap.add_argument("--no-search", action="store_true", help="show the whole drawing list instead of the retrieved drawings (WB_SEARCH off)")
    a = ap.parse_args()
    os.environ.setdefault("BEDROCK_REGION", a.region)
    os.environ.setdefault("AWS_DEFAULT_REGION", a.region)
    os.environ["WHITEBOARD"] = "1"
    os.environ["WB_SEARCH"] = "0" if a.no_search else "1"
    from engine import library, llm, research
    from engine.v3 import director, stages

    spent = {"v3": 0.0, "v2_callables": 0.0}
    rec = {"chat": [], "ask_small": [], "ask_big": []}

    def guard() -> None:
        if sum(spent.values()) >= a.max_cost:
            raise SystemExit(f"cost cap {a.max_cost} reached ({spent}); stopped")

    def chat(system, messages, **kw):
        guard()
        reply = stages.llm_chat(system, messages, **kw)
        spent["v3"] += float(reply.meta.get("cost_usd") or 0.0)
        rec["chat"].append({"model": kw.get("model"), "effort": kw.get("effort"), "turns": len(messages), "system_head": system[:40], "text": reply.text, "meta": reply.meta})
        return reply

    def ask_small(system, user, max_tokens=120):
        guard()
        text, meta = llm.complete(system, user, max_tokens=max_tokens, model=llm.REVIEW_MODEL, effort="low")
        spent["v2_callables"] += meta["cost_usd"]
        rec["ask_small"].append(text)
        return text

    def ask_big(system, user, effort=None):
        guard()
        text, meta = llm.complete(system, user, max_tokens=12000, effort=effort or "low")
        spent["v2_callables"] += meta["cost_usd"]
        rec["ask_big"].append(text)
        return text

    box = {}
    real = research.gather_notes

    def gather(*args, **kw):
        out = real(*args, **kw)
        box["notes"], box["sources"] = out[0], out[1]
        return out
    research.gather_notes = gather
    tracks = library.clean_catalog(json.load(open(os.path.join(ROOT, "backend", "tests", "fixtures", "v3_prompts", "music_catalog.json"), encoding="utf-8")))
    req = {"prompt": a.prompt, "minutes": a.minutes, "options": {"aspect": a.aspect, "look": "whiteboard"}, "language": a.language}
    res = None
    try:
        res = director.direct(req["prompt"], minutes=a.minutes, ask_small=ask_small, ask_big=ask_big, language=a.language, options=req["options"], music_tracks=tracks, chat=chat)
    finally:
        with open(a.out + ".record.json", "w", encoding="utf-8") as f:
            json.dump({"request": req, "notes": box.get("notes", ""), "sources": box.get("sources", []), **rec}, f, ensure_ascii=False, indent=1)
        print("spent", {k: round(v, 4) for k, v in spent.items()}, "total", round(sum(spent.values()), 4))
    if not res or not res.get("legit"):
        print("not legit:", (res or {}).get("reason"))
        return 1
    plan, info = res["plan"], res["research"]
    v3 = info.get("v3", {})
    with open(a.out + ".plan.json", "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    sc = (plan.get("whiteboard") or {}).get("score") or {}
    with open(a.out + ".report.json", "w", encoding="utf-8") as f:
        json.dump({"planner": plan.get("planner"), "fallback": info.get("v3_fallback"), "spend": res["spend"], "v2_callables_usd": round(spent["v2_callables"], 6), "total_usd": round(sum(spent.values()), 6),
                   "stages": v3.get("stages"), "events": v3.get("events"), "warnings": res["warnings"], "score": {k: v for k, v in sc.items() if k != "boards_detail"}}, f, ensure_ascii=False, indent=1)
    print(json.dumps({"planner": plan.get("planner"), "fallback": info.get("v3_fallback"), "beats": len(plan["beats"]), "total_usd": round(sum(spent.values()), 4)}, ensure_ascii=False))
    for name, s in (v3.get("stages") or {}).items():
        print(f"  {name:18s} calls={s['calls']} in={s['tokens_in']} out={s['tokens_out']} cache_read={s['cache_read_tokens']} cache_write={s['cache_write_tokens']} usd={s['cost_usd']:.4f}")
    print("first", {k: (sc.get("first") or {}).get(k) for k in ("boards", "failed", "items_per_board", "solid_per_board")}, "final",
          {k: sc.get(k) for k in ("boards", "failed", "items_per_board", "solid_per_board", "coverage", "pen_busy", "director_calls", "kept")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
