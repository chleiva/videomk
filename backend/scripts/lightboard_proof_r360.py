#!/usr/bin/env python3
"""R360: local proof of the neon lightboard split with the person cut out, INVENTED content only (the drawn figure of scripts/matting_invented_clip.py; no real person), USD 0, no AWS, no model.

  lightboard_proof_r360.py OUT_DIR [--seconds 10] [--w 540 --h 960]

For `person` (the figure on a cluttered backdrop, MediaPipe selfie model through LiteRT) and `key` (the same figure on a flat green screen) it renders the whole split video (every chunk the timeline has) through
the real render path (recording_render.render_chunk -> recording_split.render_chunk) at 1280x720, joins the chunks into an mp4, writes stills at three moments and a contact sheet, and prints the wall time of each.
Needs numpy, Pillow, ffmpeg and (for `person`) ai-edge-litert: run it with the matting venv. Writes timing.json next to the pictures."""
import argparse
import copy
import importlib.util
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from engine import media, recording_plan as rp, recording_render as rr  # noqa: E402

FF = media.ffmpeg_bin()
FIX = os.path.join(ROOT, "tests", "fixtures", "edit_director", "recording_bread_es.json")


def _clip_module():
    spec = importlib.util.spec_from_file_location("matting_invented_clip", os.path.join(HERE, "matting_invented_clip.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _rec(seconds, w, h):
    r = json.load(open(FIX, encoding="utf-8"))
    r["screened"] = True
    r["source"] = {**r["source"], "item": "x", "s3": {"bucket": "b", "key": "k"}, "rotation": 0, "w": w, "h": h, "duration": seconds}
    r["words"] = [x for x in r["words"] if x[1] <= seconds - 0.2]
    return r


def render(mode, clip, seconds, w, h, out_dir):
    os.environ["WHITEBOARD_DIR"] = os.path.join(ROOT, "tests", "fixtures", "whiteboard")
    plan, _ = rp.build_many([_rec(seconds, w, h)], captions=None, layout="split_left", cutout=mode)
    sp = plan["layers"]["split"]
    plan = copy.deepcopy(plan)
    plan["frame"] = {"aspect": "16:9", "resolution": "720p"}
    tl = rr.build_timeline(plan, video_id="v", width=1280, height=720, frame=plan["frame"])
    segs, infos, t0 = [], [], time.perf_counter()
    for i, sc in enumerate(tl["scenes"]):
        ct = rr.chunk_timeline(tl, i, i + 1)
        frames = int(round(float(ct["duration"]) * tl["fps"]))
        seg = os.path.join(out_dir, f"{mode}_seg{i}.ts")
        infos.append(rr.render_chunk(ct, 0, frames, seg, source=clip))
        segs.append(seg)
    wall = time.perf_counter() - t0
    lst = os.path.join(out_dir, f"{mode}_list.txt")
    open(lst, "w").write("".join(f"file '{s}'\n" for s in segs))
    mp4 = os.path.join(out_dir, f"lightboard_{mode}.mp4")
    subprocess.run([FF, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p", mp4], check=True)
    for s in segs:
        os.remove(s)
    os.remove(lst)
    return {"mode": mode, "plan_look": sp["look"], "plan_cutout": sp.get("cutout"), "chunks": len(segs), "render_wall_s": round(wall, 2), "chunk_infos": infos, "mp4": mp4, "boards": len(sp.get("boards") or [])}


def still(mp4, t, path):
    subprocess.run([FF, "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", mp4, "-frames:v", "1", path], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--w", type=int, default=540)
    ap.add_argument("--h", type=int, default=960)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    M = _clip_module()
    res = {}
    for kind, mode in (("busy", "person"), ("green", "key")):
        clip = os.path.join(a.out, f"invented_{kind}_source.mp4")
        t0 = time.perf_counter()
        M.write(clip, a.w, a.h, 30, (f[0] for f in M.frames(a.w, a.h, a.seconds, 30, kind, 7)))
        res[mode] = render(mode, clip, a.seconds, a.w, a.h, a.out)
        res[mode]["source_make_s"] = round(time.perf_counter() - t0 - res[mode]["render_wall_s"], 2)
        for t in (1.5, 4.5, 8.0):
            still(res[mode]["mp4"], t, os.path.join(a.out, f"still_{mode}_{int(t * 10):03d}.png"))
        res[mode]["stills"] = sorted(os.path.join(a.out, n) for n in os.listdir(a.out) if n.startswith(f"still_{mode}_"))
    ims = [Image.open(p) for m in ("person", "key") for p in res[m]["stills"]]
    w, h = ims[0].size
    sheet = Image.new("RGB", (3 * w // 2, h), (0, 0, 0))   # 3 stills across, person on top, key below, each at half size
    for i, im in enumerate(ims):
        sheet.paste(im.resize((w // 2, h // 2)), ((i % 3) * (w // 2), (i // 3) * (h // 2)))
    sheet.save(os.path.join(a.out, "contact_lightboard.png"))
    res["contact_sheet"] = os.path.join(a.out, "contact_lightboard.png")
    json.dump(res, open(os.path.join(a.out, "timing.json"), "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
