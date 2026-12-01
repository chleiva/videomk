#!/usr/bin/env python3
"""R337b: ONE live board-content call on the invented bread clip's words (the real call of the split layout: engine/split_boards.ask_boards through llm.complete, Sonnet, low effort, typed answer).
Paid: one call, estimated before it is made and refused over --cap (default USD 0.15). The raw answer is saved as the recorded fixture the tests use.

  AWS_PROFILE=qa python backend/scripts/split_boards_live_r337b.py --out backend/tests/fixtures/edit_director/split_boards_live_answer_bread_es.json
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cap", type=float, default=0.15)
    a = ap.parse_args()
    for k in ("AWS_REGION", "AWS_DEFAULT_REGION", "BEDROCK_REGION"):
        os.environ.setdefault(k, "eu-west-1")
    from common import model_roles
    from engine import llm, recording_split as rs, split_boards as sb
    rec = json.load(open(os.path.join(HERE, "..", "tests", "fixtures", "edit_director", "recording_bread_es.json"), encoding="utf-8"))
    rows = [{"t0": w[0], "t1": w[1], "text": w[2]} for w in rec["words"]]
    segs = rs.segment_boards(rows, float(rec["source"]["duration"]))
    rows_by = [[r for r in rows if s["t0"] - 1e-6 <= r["t0"] < s["t1"] - 1e-6] for s in segs]
    parts = [{"n": i + 1, "t0": s["t0"], "t1": s["t1"], "text": " ".join(r["text"] for r in rows_by[i])} for i, s in enumerate(segs)]
    user = sb.build_user(parts, "es")
    mt = sb.max_tokens_for(len(parts))
    est = sb.estimate_usd(sb.BOARD_SYSTEM, user, mt)
    print(f"parts {len(parts)}  input chars {len(user)}  max_tokens {mt}  estimated ceiling USD {est:.4f}  cap {a.cap}")
    if est > a.cap:
        sys.exit("over the cap: no call")
    model = model_roles.sonnet()
    text, meta = llm.complete(sb.BOARD_SYSTEM, user, max_tokens=mt, model=model, effort="low", thinking="off", output_format=sb.BOARD_SCHEMA)
    out = {"note": "The RAW answer of ONE LIVE board-content call (R337b, 1 Dec 2026) on the invented bread clip's words, as engine/split_boards.ask_boards sends them. Used as the recorded answer in tests (no live call in tests).",
           "model": meta.get("model"), "tokens_in": meta.get("tokens_in"), "tokens_out": meta.get("tokens_out"), "cost_usd": float(meta.get("cost_usd") or 0.0), "raw": text}
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("model", meta.get("model"), "tokens in/out", meta.get("tokens_in"), meta.get("tokens_out"), "cost USD", meta.get("cost_usd"))
    print(text[:3000])


if __name__ == "__main__":
    main()
