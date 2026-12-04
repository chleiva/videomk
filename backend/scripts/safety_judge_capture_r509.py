#!/usr/bin/env python3
"""R509: record the safety judge's real answers on the labelled corpus ONCE (tests replay them strictly: tests/test_safety_judge_r509.py).

  AWS_PROFILE=qa python backend/scripts/safety_judge_capture_r509.py [--max-calls 250] [--max-usd 0.20] [--dry-run]

Only corpus items the deterministic screen flags AND whose tier is ambiguous reach the judge (Haiku, one call each); a zero-tolerance verdict on a
zero-tolerance category also gets the second opinion (Sonnet, intake.CONFIRM_SYSTEM). Calls run one at a time, never retried, and stop at the call or
dollar cap. Writes tests/fixtures/safety_judge_r509/recorded.json: {prompt_sha, confirm_sha, captured_at, calls, cost_usd, judge: {key: {text, cost_usd}},
confirm: {key: {text, cost_usd}}}; key = sha256(system + NUL + user)[:24]. Prints the spend.
"""
import argparse
import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
FIX = os.path.join(HERE, "..", "tests", "fixtures", "safety_judge_r509")


def key(system: str, user: str) -> str:
    return hashlib.sha256((system + "\x00" + user).encode("utf-8")).hexdigest()[:24]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-calls", type=int, default=250)   # R513: 192 corpus strings
    ap.add_argument("--max-usd", type=float, default=0.20)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--resume", action="store_true", help="R513: keep the answers already recorded with the same prompts; call only for new strings and for calls that failed (a timeout)")
    a = ap.parse_args()
    from common import intake, safety, safety_judge as J
    corpus = json.load(open(os.path.join(FIX, "corpus.json"), encoding="utf-8"))["items"]
    out = {"prompt_sha": hashlib.sha256(J.JUDGE_SYSTEM.encode()).hexdigest()[:16], "prompt_version": J.PROMPT_VERSION,
           "confirm_sha": hashlib.sha256(intake.CONFIRM_SYSTEM.encode()).hexdigest()[:16], "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "calls": 0, "cost_usd": 0.0, "errors": [], "judge": {}, "confirm": {}}
    if a.resume:
        old = json.load(open(os.path.join(FIX, "recorded.json"), encoding="utf-8"))
        if (old.get("prompt_sha"), old.get("confirm_sha"), old.get("prompt_version")) != (out["prompt_sha"], out["confirm_sha"], out["prompt_version"]):
            print("the prompts changed since the last recording: run without --resume")
            return 1
        for store in ("judge", "confirm"):
            out[store] = {k: v for k, v in old[store].items() if "error" not in v}
        out["calls"], out["cost_usd"] = int(old["calls"]), float(old["cost_usd"])   # the totals include every call made for this recording, the failed ones too
        print(f"resume: {len(out['judge'])} judge and {len(out['confirm'])} confirm answers kept; {len(old['errors'])} failed calls to make again")
    state = {"stop": False}

    def wrap(real, store):
        def call(system, user):
            k = key(system, user)
            if k in out[store]:
                if "error" in out[store][k]:
                    raise RuntimeError(out[store][k]["error"])
                return intake.Answer(out[store][k]["text"])
            if state["stop"] or out["calls"] >= a.max_calls or out["cost_usd"] >= a.max_usd:
                state["stop"] = True
                raise RuntimeError("capture cap reached")
            if a.dry_run:
                raise RuntimeError("dry run")
            out["calls"] += 1
            try:
                ans = real(system, user)
            except Exception as e:   # noqa: BLE001 - recorded as an unavailable judge (a refusal, a timeout): the test replays the same
                c = float(getattr(e, "cost_usd", 0.0) or 0.0)
                out["cost_usd"] += c
                out[store][k] = {"error": type(e).__name__ + ": " + str(e)[:80], "cost_usd": c}
                out["errors"].append(k)
                raise
            c = float(getattr(ans, "cost_usd", 0.0) or 0.0)
            out["cost_usd"] += c
            out[store][k] = {"text": str(ans), "cost_usd": round(c, 6)}
            return ans
        return call

    judge = wrap(J.bedrock_judge, "judge")
    confirm = wrap(intake.bedrock_confirm, "confirm")
    for it in corpus:
        cat = safety.screen(it["text"])
        if not cat:
            continue
        d = J.decide(it["text"], cat, ask=judge, confirm=confirm)
        print(f"{it['lang']} {it['label']:<12} {cat:<22} -> {d.action:<4} {d.source:<8} v={d.verdict} c={d.confidence} hold={d.hold}  {it['text'][:50]}")
        if state["stop"]:
            print("CAP REACHED: stopping")
            break
    out["cost_usd"] = round(out["cost_usd"], 6)
    if not a.dry_run:
        json.dump(out, open(os.path.join(FIX, "recorded.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(f"calls={out['calls']} cost_usd={out['cost_usd']:.6f} errors={len(out['errors'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
