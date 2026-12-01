#!/usr/bin/env python3
"""R344 proof on the INVENTED clips only (scripts/matting_invented_clip.py): mask quality against the exact silhouette, throughput on this machine, a contact sheet, the cost estimate. USD 0: no AWS, no model API.

  python scripts/matting_proof_r344.py OUTDIR [--seconds 6]

Writes OUTDIR/contact_person.png (frame | model mask | truth | composite on black), contact_key.png, composite stills of a real split render, proof.json.
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "lambdas"), os.path.join(ROOT, "scripts")]
import matting_invented_clip as M  # noqa: E402
from engine import matting  # noqa: E402
from engine import media  # noqa: E402

FF = media.ffmpeg_bin()


def gray(path, w, h):
    raw = subprocess.run([FF, "-v", "error", "-i", path, "-vf", "format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w)


def rgb(path, w, h):
    raw = subprocess.run([FF, "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)


def iou(a, b):
    a, b = a >= 128, b >= 128
    return float((a & b).sum() / max(1, (a | b).sum()))


def sheet(src, mask, truth, idx, path):
    rows = []
    for i in idx:
        a = mask[i].astype(np.float32)[..., None] / 255.0
        comp = (src[i].astype(np.float32) * a).astype(np.uint8)
        rows.append(np.concatenate([src[i], np.repeat(mask[i][..., None], 3, -1), np.repeat(truth[i][..., None], 3, -1), comp], 1))
    Image.fromarray(np.concatenate(rows, 0)).save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--seconds", type=float, default=6.0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    res = {"note": "invented figure only; USD 0 (no AWS, no model API)", "machine": "this Mac (Apple silicon), LiteRT CPU, other agents may load it"}
    idx = None
    for kind, mode in (("busy", "person"), ("green", "key")):
        w, h = 270, 480
        fr = list(M.frames(w, h, a.seconds, 30, kind, 7))
        src, tru, mk = (os.path.join(a.out, f"{kind}.mp4"), os.path.join(a.out, f"{kind}_truth.mp4"), os.path.join(a.out, f"{kind}_{mode}_mask.mp4"))
        M.write(src, w, h, 30, (f[0] for f in fr))
        M.write(tru, w, h, 30, (f[1] for f in fr), gray=True)
        st = matting.make_mask(src, mk, mode)
        m, t, s = gray(mk, *st["size"]), gray(tru, w, h), rgb(src, w, h)
        sc = [iou(m[i], t[i]) for i in range(len(m))]
        idx = idx or [int(len(m) * x) for x in (0.05, 0.3, 0.55, 0.8)]
        sheet(s, m, t, idx, os.path.join(a.out, f"contact_{mode}.png"))
        res[mode] = {"frames": len(m), "iou_mean": round(float(np.mean(sc)), 3), "iou_median": round(float(np.median(sc)), 3), "iou_p10": round(float(np.percentile(sc, 10)), 3), "iou_min": round(float(np.min(sc)), 3), "stats": st}
    # throughput at real sizes: a 1080p and a 720p vertical source made by scaling the invented clip (the model sees 256 px whatever the source is; decode and the mask upscale scale with the size)
    base = os.path.join(a.out, "busy.mp4")
    res["throughput"] = {}
    for name, (w, h) in (("1080x1920", (1080, 1920)), ("720x1280", (720, 1280)), ("1920x1080", (1920, 1080))):
        big = os.path.join(a.out, f"big_{name}.mp4")
        vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}" if w > h else f"scale={w}:{h}"
        subprocess.run([FF, "-v", "error", "-y", "-i", base, "-vf", vf, "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p", big], check=True)
        out = os.path.join(a.out, f"big_{name}_mask.mp4")
        t0 = time.perf_counter()
        st = matting.alpha_video(big, out, threads=2)
        wall = time.perf_counter() - t0
        res["throughput"][name] = {"frames": st["frames"], "fps": round(st["frames"] / wall, 1), "ms_per_frame": round(wall / st["frames"] * 1000, 2), "model_ms": st["model_ms"], "mask_size": st["size"]}
        os.remove(big)
        os.remove(out)
    json.dump(res, open(os.path.join(a.out, "proof.json"), "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
