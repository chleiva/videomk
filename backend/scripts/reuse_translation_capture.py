#!/usr/bin/env python3
"""W3.2 (docs/MAKE_ANOTHER.md): the REAL translation call of "the same video in another language", measured once on three recorded plans of real QA videos, through the
same code as the Plan step (engine/reuse_run.translate, the planner's model, effort low, the output schema). Spend rules (AGENTS.md R182): at most --max-calls calls in
total (default 3), sequential, NO retry (a failed answer is recorded as it is), stops at --cap USD. The answers and the measured usage are written to
tests/fixtures/reuse/translation_calls.json and replayed strictly by tests/test_video_reuse.py.

  AWS_PROFILE=qa python backend/scripts/reuse_translation_capture.py --cap 0.20 --max-calls 3
"""
import argparse
import json
import os
import sys

os.environ.setdefault("AWS_REGION", "eu-west-1")
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")
os.environ.setdefault("BEDROCK_REGION", "eu-west-1")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
from common import lang_names  # noqa: E402
from engine import llm, reuse  # noqa: E402

FX = os.path.join(HERE, "..", "tests", "fixtures")
OUT = os.path.join(FX, "reuse", "translation_calls.json")
CASES = [("qa_r464/apollo_r464.json", "es", "Apollo 11, 1 minute, real pictures, English to Spanish"),
         ("v3/live_wp7_en_lighthouse_3min.plan.json", "de", "How a lighthouse works, 3 minutes, 18 scenes (diagrams, a sequence, steps, a map), English to German"),
         ("v3/live_wp7_es_vacunas_916_whiteboard.plan.json", "en", "Vacunas, 1 minute, 9:16 whiteboard boards, Spanish to English")]


def load(rel):
    d = json.load(open(os.path.join(FX, rel), encoding="utf-8"))
    return d.get("plan", d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=float, default=0.20)
    ap.add_argument("--max-calls", type=int, default=3)
    a = ap.parse_args()
    runs, spent = [], 0.0
    for rel, lang, note in CASES[: a.max_calls]:
        if spent >= a.cap:
            print("cap reached", spent)
            break
        plan = load(rel)
        req = reuse.translation_request(plan, lang)
        user = reuse.user_message(req, lambda c: lang_names.ENGLISH_NAME.get(c, c))
        text, meta = llm.complete(reuse.SYSTEM, user, max_tokens=reuse.max_tokens_for(req), output_format=reuse.SCHEMA, effort="low")
        spent += float(meta.get("cost_usd") or 0.0)
        try:
            ans, problems = reuse.check_answer(req, json.loads(text))
        except ValueError:
            ans, problems = None, ["not_json"]
        seconds = round(sum(float((b.get("media") or {}).get("duration") or 0) for b in plan.get("beats") or []), 1)
        runs.append({"plan": rel, "to": lang, "note": note, "seconds": seconds, "system_sha": reuse_sha(reuse.SYSTEM), "user": user, "max_tokens": reuse.max_tokens_for(req),
                     "text": text, "meta": {k: meta.get(k) for k in ("model", "tokens_in", "tokens_out", "cache_read_tokens", "cache_write_tokens", "cost_usd", "stop_reason")},
                     "usable": ans is not None, "problems": problems})
        print(f"{rel} -> {lang}: usd {meta.get('cost_usd'):.5f} in {meta.get('tokens_in')} out {meta.get('tokens_out')} usable {ans is not None} problems {problems}")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"note": "W3.2 translation calls, real answers of the planner model (engine/llm.complete), replayed strictly by tests/test_video_reuse.py. No account data: the plans are recorded QA plans already in tests/fixtures.",
               "runs": runs, "spend": {"usd": round(spent, 6), "calls": len(runs)}}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("total USD", round(spent, 6))


def reuse_sha(text):
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


if __name__ == "__main__":
    main()
