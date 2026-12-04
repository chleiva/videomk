#!/usr/bin/env python3
"""Slice 9 (docs/FACT_CHECK_COVERAGE_R461.md): the REAL cost of the every-scene fact check, measured once on recorded plans (tests/fixtures/v3/live_*.plan.json) with
their real encyclopedia notes (the plans' own sources, fetched free from Wikipedia), through the same code as the Lambda (engine/v3/small.grounding_check_and_rewrite,
slice 9 on, the roles' real models). Spend rules (AGENTS.md R182): at most --max-calls model calls in total (default 6), sequential, NO retry, stops at --cap USD.
The answers and the measured usage are written to tests/fixtures/fact_check_s9/live_calls.json and replayed by tests/test_fact_check_s9.py.

  AWS_PROFILE=qa python backend/scripts/fact_check_cost_capture.py --cap 0.30 --max-calls 6
"""
import argparse
import copy
import json
import os
import sys

os.environ.setdefault("AWS_REGION", "eu-west-1")
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")
os.environ.setdefault("BEDROCK_REGION", "eu-west-1")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
from engine import research  # noqa: E402
from engine.v3 import small, stages  # noqa: E402

FX = os.path.join(HERE, "..", "tests", "fixtures")
OUT = os.path.join(FX, "fact_check_s9", "live_calls.json")
PLANS = [("live_en_3min_plan.json", "How vaccines teach your body to fight a disease", "en", 3.0), ("live_wp7_es_vacunas_916_whiteboard.plan.json", "Cómo funcionan las vacunas", "es", 1.0),
         ("live_wp7_en_lighthouse_3min.plan.json", "How a lighthouse works", "en", 3.0),
         ("dense_mix", "How vaccines teach your body to fight a disease", "en", 4.5),
         ("worst_14", "How vaccines teach your body to fight a disease", "en", 2.3)]   # the worst case: one full batch of 14 beats, each with an invented study (a name, a year, a count): one FLAG call and one REWRITE of 14 beats   # a dense case: 9 vaccine beats and the 18 lighthouse beats against the vaccine notes only (27 beats, 2 batches)


class Budget(Exception):
    pass


def notes_of(plan, language):
    api = research.api_for(language)
    parts = []
    for s in plan.get("sources") or []:
        try:
            ex = research.fetch_extract(s["title"], api=api)
            parts.append(str(ex.get("text") or ex.get("extract") or "") if isinstance(ex, dict) else str(ex))
        except Exception as e:   # noqa: BLE001
            print("notes fetch failed", s["title"], type(e).__name__)
    return "\n".join(p for p in parts if p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=float, default=0.30)
    ap.add_argument("--max-calls", type=int, default=6)
    a = ap.parse_args()
    out = {"note": "Real calls of the slice 9 fact check (scripts/fact_check_cost_capture.py), made once; never edit by hand.", "runs": [], "spend": {"calls": 0, "usd": 0.0}}
    if os.path.exists(OUT):   # a plan already captured is never asked again (no retry); the spend adds up
        out = json.load(open(OUT, encoding="utf-8"))
    done = {r["plan"] for r in out["runs"]}
    calls = stages.Calls(None, stages.Ledger())
    for name, request, lang, minutes in PLANS:
        if name in done:
            continue
        if a.max_calls - out["spend"]["calls"] < 2 or out["spend"]["usd"] >= a.cap:
            break
        if name == "worst_14":
            vac = json.load(open(os.path.join(FX, "v3", "live_en_3min_plan.json"), encoding="utf-8"))
            plan = {**vac, "beats": [{**b, "narration": b["narration"] + f" A {1931 + 3 * k} study by Dr. Harold Finch{'ley' * (k % 2)} followed {2113 + 97 * k} patients."} for k, b in enumerate(vac["beats"][:14])]}
            notes = next(r["notes"] for r in out["runs"] if r["plan"] == "live_en_3min_plan.json")
        elif name == "dense_mix":
            vac = json.load(open(os.path.join(FX, "v3", "live_en_3min_plan.json"), encoding="utf-8"))
            light = json.load(open(os.path.join(FX, "v3", "live_wp7_en_lighthouse_3min.plan.json"), encoding="utf-8"))
            plan = {**vac, "beats": vac["beats"][:9] + light["beats"]}
            notes = next(r["notes"] for r in out["runs"] if r["plan"] == "live_en_3min_plan.json")
        else:
            plan = json.load(open(os.path.join(FX, "v3", name), encoding="utf-8"))
            notes = notes_of(plan, lang)
        run = {"plan": name, "language": lang, "minutes": minutes, "beats": len(plan["beats"]), "notes_chars": len(notes), "notes": notes, "calls": []}

        def wrap(stage, role, cap_tokens):
            ask = calls.role_structured(stage, role, cap_tokens)

            def go(system, user, schema, max_tokens):
                if out["spend"]["calls"] >= a.max_calls or out["spend"]["usd"] >= a.cap:
                    raise Budget("cap reached")
                before = dict(calls.ledger.stages.get(stage) or {})
                out["spend"]["calls"] += 1
                text = ask(system, user, schema, max_tokens)
                after = calls.ledger.stages.get(stage) or {}
                use = {k: (after.get(k) or 0) - (before.get(k) or 0) for k in ("cost_usd", "tokens_in", "tokens_out", "cache_read_tokens", "cache_write_tokens")}
                out["spend"]["usd"] = round(out["spend"]["usd"] + use["cost_usd"], 8)
                run["calls"].append({"stage": stage, "beats_asked": user.count("\nNarration: "), "user_chars": len(user), "system_chars": len(system), **use, "answer": text})
                print(name, stage, use, flush=True)
                return text
            return go
        stats = small.grounding_check_and_rewrite(copy.deepcopy(plan), [notes], wrap("grounding_flag", "ground_flag", 1200), wrap("grounding_rewrite", "ground_rewrite", 2000),
                                                  request=request, brief="", review_claims=False, s9=True, language=lang)
        run["stats"] = {k: v for k, v in stats.items()}
        out["runs"].append(run)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps(out["spend"]))


if __name__ == "__main__":
    main()
