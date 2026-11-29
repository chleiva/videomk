#!/usr/bin/env python3
"""Free before/after on the RECORDED outputs of the slice-1 live check (backend/tests/fixtures/lv/live_2026-11-29): no AWS call, no model, no cost.

  scripts/lv_replay_compare.py [--out report.json]

BEFORE = slice 1: the model's timeline as it came back (entries of 33 to 76 s), the selection prompt = wish + timeline, the recorded selection reply through the slice-1 validators.
AFTER  = slice 2: the same timeline with long entries split deterministically (45 s limit) at sentence ends / scene cuts, the selection prompt = wish + split timeline + the transcript per scene, the SAME recorded
reply through the same validators. A recorded reply cannot change with the new prompt, so what this shows is the deterministic part: entry sizes, boundaries, prompt size and estimated cost, and that the validators still
honour the target. Whether the model uses the new prompt better needs ONE live selection call (done separately, see the slice-2 doc).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "backend", "lambdas"))
FIX = os.path.join(HERE, "..", "backend", "tests", "fixtures", "lv", "live_2026-11-29")

from lv import cutlist, entries as E, passes  # noqa: E402


def load(n):
    with open(os.path.join(FIX, n)) as f:
        return json.load(f)


def stats(es):
    ls = sorted(e["end_s"] - e["start_s"] for e in es)
    return {"entries": len(es), "min_s": round(ls[0], 1), "median_s": round(ls[len(ls) // 2], 1), "max_s": round(ls[-1], 1), "over_45_s": sum(1 for x in ls if x > 45.0)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    tl, tr, sc, raw = load("timeline.json"), load("transcript.json"), load("scenes.json"), load("selection_raw.json")
    dur = tl["duration_s"]
    cuts = [c["t"] for c in sc["cuts"]]
    from engine import llm
    from common import model_roles
    model, _ = model_roles.lv_model_and_effort("lv_select")

    def usd(user):
        return round(passes.estimate_call_usd(model, user, passes.SELECT_SYSTEM, 0, 600), 5)

    before_entries = tl["entries"]
    after_entries = E.split_long_entries(before_entries, tr["segments"], cuts, 45.0)
    u0 = passes.selection_user(before_entries, dur, raw["prompt"], raw["target_s"])
    u1 = passes.selection_user(after_entries, dur, raw["prompt"], raw["target_s"], tr["segments"], sc["scenes"])
    val = cutlist.validate_selection(raw["segments"], dur, raw["target_s"], cuts=cuts, speech=tr["segments"], mode=raw["mode"])
    ends = [s["end"] for s in tr["segments"]]
    out = {"prompt": raw["prompt"], "target_s": raw["target_s"],
           "before": {"timeline": stats(before_entries), "selection_prompt_chars": len(u0), "selection_prompt_tokens_est": int(len(u0) / 3.5), "selection_input_cost_est_usd": round(len(u0) / 3.5 * 2e-6, 5)},
           "after": {"timeline": stats(after_entries), "selection_prompt_chars": len(u1), "selection_prompt_tokens_est": int(len(u1) / 3.5), "selection_input_cost_est_usd": round(len(u1) / 3.5 * 2e-6, 5),
                     "transcript_lines": len(E.transcript_by_scene(tr["segments"], sc["scenes"]).splitlines()),
                     "inner_borders_on_speech_end_or_cut": sum(1 for e in after_entries if e.get("part") and e["part"][0] > 1 and any(abs(e["start_s"] - x) < 0.02 for x in ends + cuts)),
                     "inner_borders": sum(1 for e in after_entries if e.get("part") and e["part"][0] > 1)},
           "recorded_reply_through_validators": {"raw_total_s": round(sum(s["end_s"] - s["start_s"] for s in raw["segments"]), 1), "validated_total_s": val["total_s"], "segments": len(val["segments"]),
                                                 "within_15_percent": abs(val["total_s"] - raw["target_s"]) <= raw["target_s"] * 0.15, "each_cut_ends_on_a_spoken_sentence_end": all(any(abs(s["end_s"] - x) < 0.02 for x in ends) for s in val["segments"]),
                                                 "notes": val["notes"]},
           "split_entries": [{"id": e["id"], "start_s": e["start_s"], "end_s": e["end_s"], "title": e["title"]} for e in after_entries]}
    # the LIVE after: the two real selection replies recorded in the slice-2 live check (one paid call each, USD 0.0105 and 0.0085), validated now
    live = {}
    d2 = os.path.join(HERE, "..", "backend", "tests", "fixtures", "lv", "live_2026-11-29-slice2")
    for name in ("selection_raw_summary_60.json", "selection_raw_parts_30.json"):
        with open(os.path.join(d2, name)) as f:
            r = json.load(f)
        v = cutlist.validate_selection(r["segments"], dur, r["target_s"], cuts=cuts, speech=tr["segments"], mode=r["mode"])
        live[r["prompt"]] = {"model_segments": len(r["segments"]), "model_total_s": round(sum(x["end_s"] - x["start_s"] for x in r["segments"]), 1), "target_s": r["target_s"], "model_ends_on_speech_end": sum(1 for x in r["segments"] if any(abs(x["end_s"] - e) < 0.3 for e in ends)),
                             "validated_total_s": v["total_s"], "validated_segments": len(v["segments"]), "dropped": [n for n in v["notes"] if "dropped" in n], "tokens_in": r["meta"]["tokens_in"], "tokens_out": r["meta"]["tokens_out"], "cost_usd": r["meta"]["cost_usd"],
                             "videos_present": sum(1 for lo, hi in ((0, 123.4), (123.4, 201.7), (201.7, 265.2), (265.2, 298.0)) if any(lo <= x["start_s"] < hi for x in v["segments"]))}
    out["live_after_slice2_prompt"] = live
    text = json.dumps(out, indent=1)
    if a.out:
        with open(a.out, "w") as f:
            f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
