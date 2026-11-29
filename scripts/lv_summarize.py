#!/usr/bin/env python3
"""Long-video summarization, slice 1 (docs/LONG_VIDEO_SUMMARIZATION_SLICE1_2026-11-29.md). A thin CLI over backend/lambdas/lv.

  scripts/lv_summarize.py video.mp4 --out RUN_DIR --prompt "a 60 second summary" --target 60       live: Amazon Transcribe + Bedrock (PAID; needs LV_BUCKET, hard cap LV_MAX_USD default 0.40)
  scripts/lv_summarize.py video.mp4 --out RUN_DIR --estimate                                         the expected cost, nothing is called
  scripts/lv_summarize.py video.mp4 --out RUN_DIR --offline                                          deterministic stages only (probe, scenes, mosaics): no speech to text, no model, free
  scripts/lv_summarize.py video.mp4 --out RUN_DIR --replay OLD_RUN_DIR                               replays the saved transcript and model outputs of an earlier run (free)
A stage whose result is already in RUN_DIR is skipped, so a re-run never pays twice. The ledger is printed and saved as RUN_DIR/ledger.json.
"""
import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "lambdas"))

from lv import pipeline, stt as lvstt  # noqa: E402
from lv.ledger import Ledger  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--out", required=True)
    ap.add_argument("--prompt", default="")
    ap.add_argument("--target", type=float, default=None, help="target length of the cut in seconds (default: 10 %% of the source, 30 s to 5 min; 0 = no target, as long as the request needs)")
    ap.add_argument("--language", default=None, help="Transcribe language code, e.g. en-US (default: identify)")
    ap.add_argument("--language-options", default=None, help="comma separated Transcribe language codes to choose from when identifying the language, e.g. en-US,es-US")
    ap.add_argument("--cap", type=float, default=None, help="hard cost cap in USD (default env LV_MAX_USD or 0.40)")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--offline", action="store_true", help="deterministic stages only")
    ap.add_argument("--replay", default=None, help="a run directory whose transcript.json and llm/ outputs are reused")
    a = ap.parse_args(argv)

    from lv import media
    info = media.probe(a.video)
    if a.estimate:
        print(json.dumps({"facts": info, "estimate": pipeline.estimate(info)}, indent=2))
        return 0
    os.makedirs(a.out, exist_ok=True)
    ledger = Ledger(cap_usd=a.cap, run_id=os.path.basename(os.path.abspath(a.out)))
    if a.offline:
        from lv import frames, scenes
        sc = scenes.detect(a.video, info["duration_s"])
        pk = frames.sample_and_pack(a.video, sc["scenes"], info["duration_s"])
        os.makedirs(os.path.join(a.out, "mosaics"), exist_ok=True)
        for m in pk["mosaics"]:
            with open(os.path.join(a.out, "mosaics", f"m{m['index']}.jpg"), "wb") as f:
                f.write(m["jpeg"])
        with open(os.path.join(a.out, "scenes.json"), "w") as f:
            json.dump(sc, f, indent=1)
        print(f"{len(sc['scenes'])} scenes, {len(pk['samples'])} frames, {len(pk['mosaics'])} mosaics -> {a.out}")
        return 0
    if a.replay:
        for name in ("transcript.json",):
            if os.path.exists(os.path.join(a.replay, name)):
                shutil.copy(os.path.join(a.replay, name), os.path.join(a.out, name))
        ledger.run_id += " (REPLAY: the costs shown are those of the recorded run; nothing was spent now)"
        stt_obj, llm_call = None, pipeline.replay_llm(a.replay)
    else:
        stt_obj = lvstt.TranscribeBatch(language_options=[x for x in (a.language_options or "").split(",") if x])
        from lv import passes
        llm_call = pipeline.recording_llm(passes.default_llm, a.out)
    res = pipeline.run(a.video, a.out, a.prompt, a.target, stt=stt_obj, llm_call=llm_call, ledger=ledger, language=a.language, do_render=not a.no_render)
    print(ledger.table())
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
