"""Recorded scenarios of the grounding check (slice 9, docs/FACT_CHECK_COVERAGE_R461.md): the same plans, notes and stub answers run through the check, every model request
(system, user, schema, max tokens) and the result recorded. `knob_off_golden.json` was written ONCE by the code of origin/main before slice 9 (`python -m tests.fact_check_s9_scenarios`);
tests/test_fact_check_s9.py replays the scenarios with the knob off and requires the same bytes. Deterministic: no model, USD 0.00."""
import copy
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, "fixtures")
GOLDEN = os.path.join(FX, "fact_check_s9", "knob_off_golden.json")
NOTES = ("Vaccines train the immune system. Edward Jenner tested the first vaccine in 1796. Smallpox killed about 300 million people in the 20th century. "
         "The World Health Organization declared smallpox eradicated in 1980. Antibodies are made by B cells; memory cells remember a germ for years.")


def _plan(name):
    return json.load(open(os.path.join(FX, "v3", name), encoding="utf-8"))


def _long(n=40):
    return {"beats": [{"narration": f"In this city {1000 + 7 * i} people queued for the new vaccine that morning. The line went round the block and nobody left."} for i in range(n)]}


def _flag(system, user, schema, max_tokens):
    """Deterministic verdicts: a candidate is unsupported when (beat + its index) is a multiple of 3, the others alternate common / notes."""
    out = []
    for block in re.split(r"\n\n(?=Beat \d+\n)", user):
        m = re.match(r"Beat (\d+)\n", block)
        if not m:
            continue
        cands = re.findall(r"(?:^|; )(\d+)\) \[", block.split("Candidates: ", 1)[-1]) if "Candidates: " in block else []
        out.append({"beat": int(m.group(1)), "verdicts": [("unsupported" if (int(m.group(1)) + k) % 3 == 0 else ("notes" if k % 2 else "common")) for k in range(len(cands))]})
    return json.dumps({"beats": out})


def _rewrite(system, user, schema, max_tokens):
    """Drops the first sentence of every other beat (usable or not, by the check's own rule), returns nothing for the rest."""
    out = []
    for block in user.split("\n\n"):
        m = re.match(r"Beat (\d+)\nNarration: (.*?)\nRemove", block, re.S)
        if m and int(m.group(1)) % 2 == 0:
            parts = re.split(r"(?<=[.!?])\s+", m.group(2).strip())
            out.append({"beat": int(m.group(1)), "text": " ".join(parts[1:]) or parts[0]})
    return json.dumps({"beats": out})


def scenarios():
    """name -> (function name, plan, kwargs)."""
    return {
        "live_en_3min": ("v3", _plan("live_en_3min_plan.json"), {"request": "How vaccines teach your body to fight a disease", "brief": "", "review_claims": False}),
        "live_lighthouse": ("v3", _plan("live_wp7_en_lighthouse_3min.plan.json"), {"request": "How a lighthouse works", "brief": "beginners", "review_claims": False}),
        "es_vacunas": ("v3", _plan("live_wp7_es_vacunas_916_whiteboard.plan.json"), {"request": "Cómo funcionan las vacunas", "brief": "", "review_claims": False}),
        "long_40": ("v3", _long(), {"request": "How vaccines work", "brief": "", "review_claims": False}),
        "product_claims": ("v3", _plan("live_en_3min_plan.json"), {"request": "Our vaccine clinic, book now", "brief": "", "review_claims": True}),
        "script_flag_only": ("v3", _plan("live_wp7_en_lighthouse_3min.plan.json"), {"request": "How a lighthouse works", "brief": "", "review_claims": False, "flag_only": True}),
        "v2_long_40": ("v2", _long(), {"request": "How vaccines work", "brief": ""}),
        "v2_en_3min": ("v2", _plan("live_en_3min_plan.json"), {"request": "How vaccines teach your body to fight a disease", "brief": ""}),
    }


def run_one(name):
    from engine import quality
    from engine.v3 import small
    kind, plan, kw = scenarios()[name]
    plan = copy.deepcopy(plan)
    calls = []

    def rec(fn):
        def ask(system, user, schema=None, max_tokens=None):
            calls.append({"system": system, "user": user, "schema": json.dumps(schema, sort_keys=True) if schema is not None else None, "max_tokens": max_tokens})
            return fn(system, user, schema, max_tokens)
        return ask
    if kind == "v3":
        stats = small.grounding_check_and_rewrite(plan, [NOTES], rec(_flag), rec(_rewrite), **kw)
    else:
        def v2(system, user, max_tokens):
            calls.append({"system": system, "user": user, "schema": None, "max_tokens": max_tokens})
            d = json.loads(_flag(system, user, None, max_tokens))
            for b in d["beats"]:
                if "unsupported" in b["verdicts"] and b["beat"] % 2 == 0:
                    b["text"] = "A shorter line."
            return json.dumps(d)
        stats = quality.ground_check(plan, [NOTES], v2, **kw)
    return {"calls": calls, "stats": stats, "narration": [b.get("narration") for b in plan.get("beats") or []]}


def main():
    sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
    from common import ai_knobs
    ai_knobs.set({})
    out = {"note": "Written once by tests/fact_check_s9_scenarios.py on the code of origin/main BEFORE slice 9 (knob grounding_all_beats_on off). Never edit by hand.",
           "scenarios": {n: run_one(n) for n in scenarios()}}
    json.dump(out, open(GOLDEN, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    print({n: (len(v["calls"]), v["stats"].get("flagged")) for n, v in out["scenarios"].items()})


if __name__ == "__main__":
    main()
