#!/usr/bin/env python3
"""R231: the before/after numbers of the slice 7 doc, from the committed fixtures only (no AWS, no model, no cost).

  python3 scripts/r231_director_slices_metrics.py [--out docs/media/r231/metrics.json]

Before = the code of commit a359bc3 (transcript_by_scene with 8000 characters and 600 per scene; pauses of 0.25 s only), taken from git. After = the working tree.
Data: backend/tests/fixtures/lv/r231_startalk_600_1200.json (R229 range, real Transcribe words) and r213_crew2_words.json (the recorded 2-hour cuts).
"""
import argparse
import importlib.util
import json
import os
import random
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend", "lambdas"))
sys.path.insert(0, os.path.join(ROOT, "backend"))
from lv import cutlist as C, entries as NEW, passes, pricing, stt  # noqa: E402

BEFORE_COMMIT = "a359bc3"
MARK = re.compile(r"S\d+ \[[0-9.]+-[0-9.]+\]: | \| | … ")


def old_entries():
    src = subprocess.check_output(["git", "-C", ROOT, "show", f"{BEFORE_COMMIT}:backend/lambdas/lv/entries.py"], text=True)
    path = os.path.join(tempfile.mkdtemp(prefix="r231_old_"), "entries_old.py")
    open(path, "w").write(src)
    spec = importlib.util.spec_from_file_location("entries_old", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def share(t, segs):
    body = "\n".join(ln.split(" ", 1)[1] for ln in t.splitlines())
    return min(1.0, len(MARK.sub("", body)) / max(1, sum(len(s["text"]) for s in segs)))   # the marker strip is approximate: never above 100 %


def block_stats(mod, segs, scenes, **kw):
    t = mod.transcript_by_scene(segs, scenes, **kw)
    return {"lines": len(t.splitlines()), "chars": len(t), "share_of_speech_text_pct": round(100 * share(t, segs), 1), "est_tokens_3_5_chars": round(len(t) / 3.5)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "media", "r231", "metrics.json"))
    out = {}
    fx = os.path.join(ROOT, "backend", "tests", "fixtures", "lv")
    old = old_entries()
    st = json.load(open(os.path.join(fx, "r231_startalk_600_1200.json")))
    words = [{"start": w[0], "end": w[1], "text": w[2]} for w in st["words"]]
    segs, (r0, r1) = st["segments"], st["range"]
    scenes = [{"t0": r0, "t1": r1}]
    # ---- 1. what the director reads for the R229 range
    out["r229_range_transcript_block"] = {"before": block_stats(old, segs, scenes), "after": block_stats(NEW, segs, scenes, span=(r0, r1)),
                                          "speech_chars": sum(len(s["text"]) for s in segs), "words": len(words), "words_per_min": round(len(words) / ((r1 - r0) / 60), 1)}
    out["r229_before_text"] = old.transcript_by_scene(segs, scenes)
    out["r229_after_first_two_lines"] = NEW.transcript_by_scene(segs, scenes, span=(r0, r1)).splitlines()[:2]
    out["r229_after_line_spans"] = [ln.split(" ", 1)[0] for ln in NEW.transcript_by_scene(segs, scenes, span=(r0, r1)).splitlines()]
    # ---- 2. token budget of a single continuous scene of 10 / 30 / 120 minutes (the 10 minutes of the fixture repeated)
    base = [{**s, "start": s["start"] - r0, "end": s["end"] - r0} for s in segs]
    table = []
    for mins in (10, 30, 120):
        tiled = [{**s, "start": round(s["start"] + 600 * k, 2), "end": round(s["end"] + 600 * k, 2)} for k in range(mins // 10) for s in base]
        sc = [{"t0": 0.0, "t1": mins * 60.0}]
        b, a = block_stats(old, tiled, sc), block_stats(NEW, tiled, sc)
        timeline = 400 + 200 * mins          # the selection estimate of lv.pricing: 400 + 200 tokens per source minute for the timeline lines
        table.append({"minutes": mins, "speech_chars": sum(len(s["text"]) for s in tiled), "before": b, "after": a, "selection_input_tokens_before": round(timeline + b["est_tokens_3_5_chars"]),
                      "selection_input_tokens_after": round(timeline + a["est_tokens_3_5_chars"]), "input_usd_before": round((timeline + b["est_tokens_3_5_chars"]) * 2e-6, 4), "input_usd_after": round((timeline + a["est_tokens_3_5_chars"]) * 2e-6, 4)})
    out["single_scene_budget"] = table
    # ---- 3. cuts: the recorded 2-hour set (28 cut points) and 120 random selections inside the R229 range
    def in_word(ws, t):
        return any(w["start"] + 0.05 < t < w["end"] - 0.05 for w in ws)

    def sentence(ws, t, tol=0.05):
        return any(a["text"][-1:] in ".?!" and a["end"] - tol <= t <= b["start"] + tol for a, b in zip(ws, ws[1:]))

    def played(sel, dur, start_s=0.0):
        cl = C.build_cut_list(sel["segments"], dur, start_s=start_s)
        return [c["src_start"] for c in cl] + [c["src_end"] for c in cl]
    f213 = json.load(open(os.path.join(fx, "r213_crew2_words.json")))
    w213 = [{"start": w[0], "end": w[1], "text": w[2]} for w in f213["words"]]
    kw = dict(cuts=f213["scene_cuts"], speech=f213["segments"], mode=f213["mode"])
    rec = {}
    for name, pa in (("before_r213", []), ("r213", stt.pauses_from_words(w213)), ("r231", stt.gaps_from_words(w213))):
        v = C.validate_selection(f213["raw_segments"], f213["duration_s"], f213["target_s"], pauses=pa, **kw)
        p = played(v, f213["duration_s"])
        rec[name] = {"cuts": len(p), "inside_a_word": sum(in_word(w213, t) for t in p), "inside_speech_segment_test": sum(any(s["start"] + 0.5 < t < s["end"] - 0.5 for s in f213["segments"]) for t in p),
                     "at_sentence_end": sum(sentence(w213, t) for t in p), "total_s": v["total_s"]}
    out["recorded_2h_cuts"] = rec
    stored = {"strong_only": stt.pauses_from_words(w213), "with_gaps": stt.gaps_from_words(w213)}
    out["stored_list_size_2h_fixture"] = {"words": len(w213), **{k: {"entries": len(v), "bytes": len(json.dumps(v))} for k, v in stored.items()}}
    startalk = {"strong_only": stt.pauses_from_words(words), "with_gaps": stt.gaps_from_words(words)}
    out["stored_list_size_startalk_10min"] = {"words": len(words), **{k: {"entries": len(v), "bytes": len(json.dumps(v))} for k, v in startalk.items()}}
    tot = {"none": [0, 0, 0, 0], "r213": [0, 0, 0, 0], "r231": [0, 0, 0, 0]}
    for seed in range(120):
        rng = random.Random(seed)
        starts = sorted(rng.uniform(r0, r1 - 40) for _ in range(rng.randint(4, 7)))
        raw, last = [], r0
        for s0 in starts:
            a = max(s0, last + 15)
            b = a + rng.uniform(12, 30)
            if b > r1 - 1:
                break
            raw.append({"start_s": round(a, 1), "end_s": round(b, 1), "importance": 3, "reason": "r"})
            last = b
        if not raw:
            continue
        for name, pa in (("none", []), ("r213", startalk["strong_only"]), ("r231", startalk["with_gaps"])):
            v = C.validate_selection(raw, r1, sum(x["end_s"] - x["start_s"] for x in raw), speech=segs, mode="summary", pauses=pa, start_s=r0)
            p = played(v, r1, r0)
            t = tot[name]
            t[0] += len(p)
            t[1] += sum(in_word(words, x) for x in p)
            t[2] += sum(any(s["start"] + 0.5 < x < s["end"] - 0.5 for s in segs) for x in p)
            t[3] += sum(sentence(words, x) for x in p)
    out["startalk_random_selections_120"] = {k: {"cuts": v[0], "inside_a_word": v[1], "inside_speech_segment_test": v[2], "at_sentence_end": v[3]} for k, v in tot.items()}
    out["pricing"] = {"TRANSCRIPT_TOKENS_MAX": pricing.TRANSCRIPT_TOKENS_MAX, "TRANSCRIPT_TOKENS_PER_MIN": pricing.TRANSCRIPT_TOKENS_PER_MIN, "TRANSCRIPT_CHARS": NEW.TRANSCRIPT_CHARS, "MAX_LINE_CHARS": NEW.MAX_LINE_CHARS, "SLICE_S": NEW.SLICE_S}
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in out.items() if k not in ("r229_before_text", "r229_after_first_two_lines")}, indent=1)[:6000])
    _ = passes  # the selection prompt builder is exercised by the tests; imported to fail early if the module does not load


if __name__ == "__main__":
    main()
