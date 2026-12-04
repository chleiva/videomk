#!/usr/bin/env python3
"""W3.3 (docs/CLIP_SHORTS.md): the REAL selection call of "Make shorts", captured ONCE on saved transcripts and replayed by tests/test_clip_shorts.py (no model in the tests).
Same system prompt, user message, schema and settings as the launcher (lambdas/clip_shorts_api.ask_select). Spend rules (AGENTS.md R182): at most --max-calls calls (default 4,
never more than 6), sequential, NO retry (a failed answer is recorded as it is), stops at --cap USD. Writes tests/fixtures/clip_shorts/select_calls.json.

  AWS_PROFILE=qa python backend/scripts/clip_shorts_capture.py --cap 0.15 --max-calls 4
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
from common import clip_shorts as C, model_roles  # noqa: E402
from engine import llm  # noqa: E402

FX = os.path.join(HERE, "..", "tests", "fixtures")
OUT = os.path.join(FX, "clip_shorts", "select_calls.json")
CASES = [("clip_shorts/interview_600s.json", "sonnet", "en", "10-minute interview, three speakers (English), Sonnet low"),
         ("clip_shorts/interview_600s.json", "haiku", "en", "the same transcript, Haiku medium"),
         ("edit_director/recording_bread_es.json", "sonnet", "es", "64 s selfie talk (Spanish), Sonnet low"),
         ("edit_director/recording_bread_es.json", "haiku", "es", "the same, Haiku medium")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=float, default=0.15)
    ap.add_argument("--max-calls", type=int, default=4)
    a = ap.parse_args()
    runs, spent = [], 0.0
    for rel, family, ui, note in CASES[: min(6, a.max_calls)]:
        if spent >= a.cap:
            print("cap reached", spent)
            break
        rec = json.load(open(os.path.join(FX, rel), encoding="utf-8"))
        dur = float(rec["source"]["duration"])
        words = C.words_of(rec["words"], dur)
        sents = C.sentences_of(words)
        user = C.model_user(sents, rec["source"].get("language") or "", ui, C.want_for(dur))
        model = model_roles.sonnet() if family == "sonnet" else model_roles.haiku()
        effort = "low" if family == "sonnet" else "medium"
        t0 = time.monotonic()
        try:
            text, meta = llm.complete(C.SYSTEM, user, max_tokens=C.MAX_TOKENS, model=model, effort=effort, thinking="off", output_format=C.SCHEMA, cache_whole_system=True)
            err = ""
        except Exception as e:   # noqa: BLE001 - recorded as it is, never retried
            text, meta, err = "", {}, f"{type(e).__name__}: {str(e)[:200]}"
        secs = round(time.monotonic() - t0, 2)
        spent += float(meta.get("cost_usd") or 0.0)
        clips, dropped = C.validate(text, words, sents, dur, want=C.want_for(dur)) if text else ([], [{"n": 0, "reason": "no_answer"}])
        runs.append({"fixture": rel, "family": family, "effort": effort, "ui_language": ui, "note": note, "user": user, "text": text, "error": err, "seconds": secs,
                     "meta": {k: meta.get(k) for k in ("model", "tokens_in", "tokens_out", "cache_read_tokens", "cache_write_tokens", "cost_usd", "stop_reason")},
                     "kept": len(clips), "dropped": dropped})
        print(f"{rel} {family}: usd {float(meta.get('cost_usd') or 0):.5f} in {meta.get('tokens_in')} out {meta.get('tokens_out')} {secs}s kept {len(clips)} dropped {dropped} {err}")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"note": "W3.3 selection calls: real answers (engine/llm.complete, the launcher's settings), replayed by tests/test_clip_shorts.py. Transcripts are CC0 or invented fixtures already in tests/fixtures.",
               "system": C.SYSTEM, "runs": runs, "spend": {"usd": round(spent, 6), "calls": len(runs)}}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("spent", round(spent, 6))


if __name__ == "__main__":
    main()
