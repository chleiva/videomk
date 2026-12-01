"""R343 local proof: the scripted agent composes the split frame from the invented clip's words; the plan renders locally (ffmpeg + Pillow, no AWS, no model); stills for the four aspects.

    python scripts/composer_proof_r343.py --words <recording.json> --video <clip.mp4> --out <dir> [--full]

Prints a JSON summary. Invented content only.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lambdas"))

from engine.composer import chunks, render_local, scripted_agent, validate  # noqa: E402


def facts_of(words_json: str, video: str) -> dict:
    d = json.load(open(words_json, encoding="utf-8"))
    s = d["source"]
    return {"sources": {"R1": {"kind": "video", "duration": s["duration"], "w": s["w"], "h": s["h"], "rotation": s.get("rotation", 0), "has_audio": True, "ref": video}}, "words": d["words"], "language": s.get("language", "")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--words", required=True)
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--full", action="store_true", help="render the whole video (default: stills only)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    resolve = lambda ref: a.video  # noqa: E731
    facts = facts_of(a.words, a.video)
    summary = {"aspects": {}}
    for aspect in ("16:9", "9:16", "1:1", "4:5"):
        c = scripted_agent.compose(facts, {"aspect": aspect, "title": "Why bread rises"})
        tl = c.timeline
        pl = chunks.plan(tl)
        t0 = time.time()
        for t in (6.0, 24.0, 52.0):
            render_local.render_still(pl, t, aspect, tl.background, resolve, os.path.join(a.out, f"still_{aspect.replace(':', 'x')}_{int(t)}s.png"), a.out)
        summary["aspects"][aspect] = {"layout": tl.layout, "share": round(tl.share, 3), "chunks": len(pl["chunks"]), "routes": sorted({k["route"] for k in pl["chunks"]}), "credits": c.plan_out["credits"], "still_s": round(time.time() - t0, 1),
                                      "problems": [p.as_dict() for p in validate.validate(tl)]}
    if a.full:
        c = scripted_agent.compose(facts, {"aspect": "16:9", "title": "Why bread rises"})
        pl = chunks.plan(c.timeline)
        t0 = time.time()
        r = render_local.render(pl, "16:9", c.timeline.background, resolve, os.path.join(a.out, "work"), os.path.join(a.out, "split_16x9.mp4"))
        summary["full"] = {"out": r["out"], "render_s": round(time.time() - t0, 1), "chunks": len(pl["chunks"])}
    json.dump(c.plan_out["timeline"], open(os.path.join(a.out, "timeline_16x9.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
