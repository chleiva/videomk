#!/usr/bin/env python3
"""R525 (docs/CUTOUT_SPEED_R525.md): time the person cut-out per render chunk, v1 and v2, on local clips. USD 0: no AWS, no model call (the models run locally through LiteRT).

For each clip: the chunk's mask through the REAL `matting.alpha_video` (as the render chunk calls it: a span, the clip's crop), with a per-stage profile (model runs, guided edge, notch fill, safety
net, decode, encode). Prints one JSON line per clip x variant, then a table. Use it before and after a change to the v2 path, and before a live check, to compare with the last numbers.

    python scripts/cutout_speed_bench.py CLIP.mp4[:start[:seconds[:crop_x,crop_y,crop_w,crop_h]]] ... [--variants v1,v2] [--threads 1] [--key-every 2] [--lambda-mb 4096]

  --threads N      the model threads (CUTOUT_V2_THREADS for v2, the small model's own for v1). 1 is the closest local stand-in for a 4,096 MB Lambda (see the doc: 2.3 vCPU, slower cores).
  --lambda-mb MB   instead of --threads: what `matting.v2_threads` gives a Lambda of that size.
  --key-every K    matting.V2_KEY_EVERY for this run (1 = the R517 path, the big model on every frame).
  --lambda-factor  the Lambda / this-machine time factor to print an estimate with (default 1.86, measured on R524's chunk A against an Apple M3 at one thread; re-measure after a live check).

The clips are the owner's and contain faces: they stay in a scratch folder, never in the repo. Needs ai-edge-litert (PYTHONPATH) and ffmpeg on PATH.
"""
import argparse
import collections
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lambdas"))

from engine import matting, padding  # noqa: E402

STAGES = ("fill_notches", "clean_regions", "to_alpha_v2", "guided_alpha", "to_alpha", "refine_edge", "safety_frame")


def parse_clip(arg):
    parts = arg.split(":")
    path = parts[0]
    start = float(parts[1]) if len(parts) > 1 and parts[1] else 0.0
    secs = float(parts[2]) if len(parts) > 2 and parts[2] else 10.0
    crop = None
    if len(parts) > 3 and parts[3]:
        x, y, w, h = (float(v) for v in parts[3].split(","))
        crop = {"x": x, "y": y, "w": w, "h": h}
    return path, start, secs, crop


class Profile:
    """Wraps the stages of matting for one run (restored after)."""

    def __init__(self):
        self.t = collections.defaultdict(float)
        self.n = collections.Counter()
        self.saved = []

    def wrap(self, obj, name, key=None):
        f = getattr(obj, name)
        self.saved.append((obj, name, f))
        k = key or name

        def g(*a, **kw):
            t0 = time.perf_counter()
            try:
                return f(*a, **kw)
            finally:
                self.t[k] += time.perf_counter() - t0
                self.n[k] += 1
        setattr(obj, name, g)

    def __enter__(self):
        for s in STAGES:
            self.wrap(matting, s)
        self.wrap(padding, "padding_zone")
        oc = matting.Segmenter.confidence
        prof = self

        def conf(seg, x):
            t0 = time.perf_counter()
            try:
                return oc(seg, x)
            finally:
                prof.t["model_" + seg.kind] += time.perf_counter() - t0
                prof.n["model_" + seg.kind] += 1
        self.saved.append((matting.Segmenter, "confidence", oc))
        matting.Segmenter.confidence = conf
        return self

    def __exit__(self, *exc):
        for obj, name, f in reversed(self.saved):
            setattr(obj, name, f)


def run(path, start, secs, crop, variant, threads, key_every):
    keep = matting.V2_KEY_EVERY
    env_keep = os.environ.get("CUTOUT_V2_THREADS")
    try:
        matting.V2_KEY_EVERY = key_every
        if threads:
            os.environ["CUTOUT_V2_THREADS"] = str(threads)
        matting._SESSIONS.clear()
        with tempfile.TemporaryDirectory() as tmp, Profile() as prof:
            t0 = time.perf_counter()
            st = matting.alpha_video(path, os.path.join(tmp, "a.mp4"), start=start, duration=secs + 0.1, v2=(variant == "v2"), threads=threads or 2, **({"crop": crop} if crop else {}))
            total = time.perf_counter() - t0
    finally:
        matting.V2_KEY_EVERY = keep
        if env_keep is None:
            os.environ.pop("CUTOUT_V2_THREADS", None)
        else:
            os.environ["CUTOUT_V2_THREADS"] = env_keep
    fr = max(1, st["frames"])
    return {"clip": os.path.basename(path), "start": start, "seconds": secs, "variant": variant, "key_every": st.get("key_every", 1), "threads": st.get("threads") or threads,
            "frames": st["frames"], "fps": st["fps"], "size": st["size"], "matte": st.get("matte", "v1"), "why": (st.get("safety") or {}).get("why", ""),
            "flicker": (st.get("safety") or {}).get("flicker"), "total_s": round(total, 2), "ms_per_frame": round(total / fr * 1000.0, 1),
            "model_runs_per_frame": {k: round(v / fr, 2) for k, v in prof.n.items() if k.startswith("model_")},
            "stages_ms_per_frame": {k: round(v / fr * 1000.0, 1) for k, v in sorted(prof.t.items(), key=lambda kv: -kv[1])}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clips", nargs="+")
    ap.add_argument("--variants", default="v1,v2")
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--lambda-mb", type=int, default=0)
    ap.add_argument("--key-every", type=int, default=matting.V2_KEY_EVERY)
    ap.add_argument("--lambda-factor", type=float, default=1.86)
    a = ap.parse_args(argv)
    threads = matting.v2_threads({"AWS_LAMBDA_FUNCTION_MEMORY_SIZE": str(a.lambda_mb)}) if a.lambda_mb else a.threads
    rows = []
    for c in a.clips:
        path, start, secs, crop = parse_clip(c)
        for v in a.variants.split(","):
            r = run(path, start, secs, crop, v.strip(), threads, a.key_every)
            r["lambda_estimate_s"] = round(r["total_s"] * a.lambda_factor, 1)
            rows.append(r)
            print(json.dumps(r), flush=True)
    print()
    print("| clip | start | variant | K | threads | frames | fps | s per chunk here | Lambda estimate s (x%.2f) | ms/frame | model runs/frame | net |" % a.lambda_factor)
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        runs = sum(v for k, v in r["model_runs_per_frame"].items() if k == "model_multi") or sum(r["model_runs_per_frame"].values())
        print(f"| {r['clip']} | {r['start']:g} | {r['variant']} | {r['key_every']} | {r['threads']} | {r['frames']} | {r['fps']:g} | {r['total_s']} | {r['lambda_estimate_s']} | {r['ms_per_frame']} | {runs} | {r['matte']} {r['why']} |")
    return rows


if __name__ == "__main__":
    main()
