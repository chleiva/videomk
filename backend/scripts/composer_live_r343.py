"""R343 optional live proof: ONE planning-agent run with the composer's tools as the model's only guide (no flow, no prompt rules).

    AWS_PROFILE=qa BEDROCK_REGION=eu-west-1 python scripts/composer_live_r343.py --words <recording.json> --out <dir> [--cap 0.30]

Spends model money (Bedrock, Sonnet 5.5): hard cap `--cap` USD (default 0.30), checked after every turn. No video, no render, no other AWS call. Prints the tool calls, turns, tokens, cost and the
validator's verdict on the timeline. Invented content only.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lambdas"))

from engine import llm  # noqa: E402
from engine.composer import chunks, tools, validate  # noqa: E402

SYSTEM = ("You are the planning agent of a video editor. You build ONE video by calling the tools; you never describe a plan in prose. "
          "Read what you need (probe_media, read_speech, find_moments), then compose with the other tools, check with preview_check, and end with finish. "
          "Use few calls. If finish returns problems, fix them and call finish again.")
WISH = ("I recorded myself explaining something (source R1, my own video with my own voice). Make a HORIZONTAL video with my video on one side, with some rotation, zoom in and zoom out animation, "
        "and on the other side a sketchboard drawing everything I explain. Keep my own voice.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--words", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cap", type=float, default=0.30)
    ap.add_argument("--max-turns", type=int, default=14)
    a = ap.parse_args()
    d = json.load(open(a.words, encoding="utf-8"))
    s = d["source"]
    facts = {"sources": {"R1": {"kind": "video", "duration": s["duration"], "w": s["w"], "h": s["h"], "rotation": s.get("rotation", 0), "has_audio": True, "ref": "R1", "own": True}}, "words": d["words"], "language": s.get("language", "")}
    comp = tools.Composer(facts, max_calls=30)
    messages = [{"role": "user", "content": WISH}]
    spent, tin, tout, turns, trace = 0.0, 0, 0, 0, []
    stopped = ""
    while turns < a.max_turns and not comp.finished and not comp.asked:
        blocks, stop, meta = llm.complete_tools(SYSTEM, messages, tools.for_model(), max_tokens=3000, model=llm.PRIMARY_MODEL, effort="low", thinking="off", cache_history=True)
        turns += 1
        spent += meta["cost_usd"]
        tin += meta["tokens_in"] + meta.get("cache_read_tokens", 0) + meta.get("cache_write_tokens", 0)
        tout += meta["tokens_out"]
        messages.append({"role": "assistant", "content": blocks})
        uses = [b for b in blocks if b.get("type") == "tool_use"]
        if not uses:
            stopped = "the model answered in text without finishing"
            trace.append({"turn": turns, "text": " ".join(b.get("text", "") for b in blocks if b.get("type") == "text")[:300]})
            break
        results = []
        for u in uses:
            r = comp.call(u["name"], u.get("input"))
            trace.append({"turn": turns, "tool": u["name"], "args": u.get("input"), "ok": r.ok, "error": r.error, "notes": r.notes})
            results.append({"type": "tool_result", "tool_use_id": u["id"], "content": r.text()[:6000], **({} if r.ok else {"is_error": True})})
        messages.append({"role": "user", "content": results})
        if spent >= a.cap:
            stopped = f"cost cap {a.cap} reached"
            break
    out = {"turns": turns, "tool_calls": comp.calls, "tokens_in_total": tin, "tokens_out": tout, "cost_usd": round(spent, 4), "finished": comp.finished, "asked": comp.asked, "over_budget": comp.over_budget, "stopped": stopped}
    tl = comp.timeline
    if tl.duration:
        ps = validate.validate(tl)
        out["validator"] = [p.as_dict() for p in ps]
        if comp.finished:
            out["credits"] = comp.plan_out["credits"]
            out["chunks"] = len(chunks.plan(tl)["chunks"])
    os.makedirs(a.out, exist_ok=True)
    json.dump({"summary": out, "trace": trace, "timeline": tl.to_dict()}, open(os.path.join(a.out, "live_proof.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    for t in trace:
        print(t["turn"], t.get("tool"), json.dumps(t.get("args"), ensure_ascii=False)[:260], "OK" if t.get("ok") else ("ERR " + str(t.get("error"))[:160]))


if __name__ == "__main__":
    main()
