#!/usr/bin/env python3
"""The ONE paid reading eval of docs/AI_FLOW_REDESIGN.md section 5.2 (slice 3): each request of the negation corpus (and the long-request cases) goes through the REAL small model
once, with the same code as the Lambda (common/brief_reading.py). The raw answers are saved and become the recorded fixtures every test run replays for free
(tests/test_brief_reading.py).

  AWS_PROFILE=qa python backend/scripts/brief_reading_eval.py --cap 0.60 [--ids en-001,es-299] [--limit 3]

Spend rules (AGENTS.md R182): ONE call per request, sequential, NO retry (a failed call is recorded as failed and never asked again by this script: rows already in the
output file are skipped), and the run stops when the cost so far reaches --cap. Expected: about USD 0.0003 per request, about USD 0.10 for the 305 rows. The exact spend
(tokens and USD from the API responses) is written into the output file's `spend`. Nothing is written to any table.
"""
import argparse
import json
import os
import sys
import time

os.environ.setdefault("AWS_REGION", "eu-west-1")
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")
os.environ.setdefault("BEDROCK_REGION", "eu-west-1")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
from common import brief_reading  # noqa: E402

FIX = os.path.join(HERE, "..", "tests", "fixtures", "creative_brief")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=float, default=0.60, help="stop when the spend of THIS file reaches this many USD")
    ap.add_argument("--ids", default="", help="only these row ids (comma separated)")
    ap.add_argument("--limit", type=int, default=0, help="at most this many NEW calls")
    ap.add_argument("--out", default=os.path.join(FIX, "reading_recorded.json"))
    ap.add_argument("--corpus", default="negation_corpus.json,long_requests.json,held_out_model.json", help="the corpus files (in tests/fixtures/creative_brief) the rows come from; "
                    "slice 8: --corpus voice_music_corpus.json --out .../voice_music_recorded.json")
    ap.add_argument("--enumeration", action="store_true", help="A14: the prompt and schema with the `enumeration` field (knob enumeration_check_on): "
                    "--enumeration --corpus enumeration_corpus.json --out .../enumeration_recorded.json")
    a = ap.parse_args()
    rows = []
    for name in a.corpus.split(","):
        rows += json.load(open(os.path.join(FIX, name), encoding="utf-8"))["rows"]
    if a.ids:
        want = set(a.ids.split(","))
        rows = [r for r in rows if r["id"] in want]
    out = json.load(open(a.out, encoding="utf-8")) if os.path.exists(a.out) else {"note": "", "spend": {"calls": 0, "failed": 0, "tokens_in": 0, "tokens_out": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0}, "answers": {}}
    out["note"] = ("Recorded answers of the request reading call (common/brief_reading.py), one REAL call per request, made once by scripts/brief_reading_eval.py; replayed by "
                   "tests/test_brief_reading.py. `answers`: row id -> the model's JSON answer (null: the call failed; never retried); `usage`: row id -> [input tokens, cache read, cache write, output tokens]; `earlier_runs`: paid runs whose answers this file replaced (their spend counts). Never edit by hand: re-record a row by deleting it and running the script for that id.")
    sp, new = out["spend"], 0
    system, schema = brief_reading.system(a.enumeration), brief_reading.schema(a.enumeration)
    max_tokens = brief_reading.MAX_TOKENS + (brief_reading.ENUMERATION_MAX_TOKENS if a.enumeration else 0)
    for r in rows:
        if r["id"] in out["answers"]:
            continue
        if sp["usd"] >= a.cap or (a.limit and new >= a.limit):
            print(f"stopped: usd={sp['usd']:.4f} cap={a.cap} new={new}")
            break
        new += 1
        sp["calls"] += 1
        t0 = time.time()
        try:
            ans = brief_reading.bedrock_ask(system, brief_reading.build_user(r["text"]), schema, max_tokens=max_tokens, timeout=20)
            for k in ("tokens_in", "tokens_out", "cache_read", "cache_write"):
                sp[k] += int(getattr(ans, k))
            sp["usd"] = round(sp["usd"] + ans.cost_usd, 8)
            sp["model"] = ans.model
            out.setdefault("usage", {})[r["id"]] = [ans.tokens_in, ans.cache_read, ans.cache_write, ans.tokens_out]   # per call, from the API response: the measured c_brief
            raw = brief_reading.parse(ans)
            out["answers"][r["id"]] = raw
            sp["failed"] += raw is None
            print(r["id"], f"{time.time() - t0:.1f}s", f"in={ans.tokens_in}+{ans.cache_read}r+{ans.cache_write}w out={ans.tokens_out}", f"usd={sp['usd']:.5f}", flush=True)
        except Exception as e:   # noqa: BLE001 - recorded, not retried
            out["answers"][r["id"]] = None
            sp["failed"] += 1
            print(r["id"], "FAILED", type(e).__name__, str(e)[:300], flush=True)
        if new % 20 == 0:
            json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    print(json.dumps(sp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
