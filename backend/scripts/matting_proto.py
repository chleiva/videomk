#!/usr/bin/env python3
"""R344 prototype: person video matting (background removal), NOT wired into the product.

Takes a video and a GREEN-licensed model, writes (a) the person composited over a solid
colour (default black) and (b) an alpha matte video, plus a small speed/cost report.

Models (all licence-audited in docs/VIDEO_MATTING_R344.md):
  longpipe-small | longpipe-medium | longpipe-large | longpipe-xl   (MIT code + MIT weights, ONNX)
  mediapipe-selfie                                                   (Apache-2.0, TFLite, 256x144)

Chunk friendly: process an independent window with --start/--duration. Both models are
per-frame (no recurrent state), so chunks only differ at the join through the temporal
smoother. To make joins invisible, each chunk decodes --warmup extra frames BEFORE its
window (default 8), runs them through the smoother, and discards them. Neighbouring chunks
then start the smoother from (almost) the same state. Render stitches chunks: render the
window [t0, t0+10s) with warmup, keep only the window.

Dependencies (benchmark venv only, not the repo venv): numpy, opencv-python-headless,
onnxruntime, huggingface_hub, mediapipe (only for mediapipe-selfie). ffmpeg on PATH.
"""
from __future__ import annotations

import argparse
import json
import os
import resource
import subprocess
import sys
import time

import cv2
import numpy as np

LONGPIPE_CANVAS = {  # (W, H) landscape canvas from the model card
    "small": (384, 224), "medium": (512, 320), "large": (640, 400), "xl": (1280, 768),
}


def probe(path):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width,height,r_frame_rate", "-of", "json", path])
    s = json.loads(out)["streams"][0]
    n, d = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(n) / float(d)


class LongpipeModel:
    def __init__(self, tier, weights_dir, threads):
        import onnxruntime as ort
        path = os.path.join(weights_dir, "onnx", tier, "matting_landscape.onnx")
        if not os.path.exists(path):
            from huggingface_hub import hf_hub_download
            path = hf_hub_download("Longpipe/longpipe", f"onnx/{tier}/matting_landscape.onnx",
                                   local_dir=weights_dir)
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
        self.cw, self.ch = LONGPIPE_CANVAS[tier]

    def alpha(self, rgb):
        h, w = rgb.shape[:2]
        x = cv2.resize(rgb, (self.cw, self.ch), interpolation=cv2.INTER_AREA if w > self.cw else cv2.INTER_LINEAR)
        x = (x.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        a = self.sess.run(None, {"rgb": x})[0][0, 0]
        return cv2.resize(a, (w, h), interpolation=cv2.INTER_LINEAR)


class MediapipeSelfie:
    def __init__(self, weights_dir, threads):
        import mediapipe as mp
        from mediapipe.tasks import python as mpt
        from mediapipe.tasks.python import vision
        self.mp = mp
        opts = vision.ImageSegmenterOptions(
            base_options=mpt.BaseOptions(model_asset_path=os.path.join(weights_dir, "selfie_segmenter_landscape.tflite")),
            output_confidence_masks=True, output_category_mask=False,
            running_mode=vision.RunningMode.IMAGE)
        self.seg = vision.ImageSegmenter.create_from_options(opts)

    def alpha(self, rgb):
        img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        res = self.seg.segment(img)
        m = res.confidence_masks[0].numpy_view()
        return np.array(m, dtype=np.float32).reshape(rgb.shape[:2])


class Smoother:
    """Motion-adaptive EMA: static pixels get strong temporal averaging (kills flicker),
    moving pixels follow the new prediction (no ghosting on fast hands)."""

    def __init__(self, strength=0.6, motion_thr=18.0):
        self.prev_a = None
        self.prev_g = None
        self.k = strength
        self.thr = motion_thr

    def __call__(self, a, rgb):
        g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
        if self.prev_a is None:
            self.prev_a, self.prev_g = a, g
            return a
        d = cv2.GaussianBlur(np.abs(g - self.prev_g), (0, 0), 3)
        w_prev = self.k * np.clip(1.0 - d / self.thr, 0.0, 1.0)  # 0..k
        out = w_prev * self.prev_a + (1 - w_prev) * a
        self.prev_a, self.prev_g = out, g
        return out


def hexcolor(s):
    s = s.lstrip("#")
    return np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--model", default="longpipe-large")
    ap.add_argument("--weights-dir", default="weights")
    ap.add_argument("--out", default="matted_black.mp4")
    ap.add_argument("--alpha-out", default=None, help="grayscale alpha video (default: <out>_alpha.mp4)")
    ap.add_argument("--bg", default="000000", help="composite colour hex (default black)")
    ap.add_argument("--start", type=float, default=0.0, help="chunk start seconds")
    ap.add_argument("--duration", type=float, default=None, help="chunk length seconds")
    ap.add_argument("--warmup", type=int, default=8, help="frames decoded before the window and discarded")
    ap.add_argument("--smooth", type=float, default=0.6, help="0 disables temporal smoothing")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--report", default=None, help="write JSON report here")
    ap.add_argument("--usd-per-vcpu-hour", type=float, default=0.0324, help="ARM Fargate vCPU-hour (internal costing)")
    ap.add_argument("--usd-per-gb-hour", type=float, default=0.0036)
    ap.add_argument("--mem-gb", type=float, default=2.0)
    a = ap.parse_args()

    w, h, fps = probe(a.video)
    if a.model.startswith("longpipe-"):
        model = LongpipeModel(a.model.split("-", 1)[1], a.weights_dir, a.threads)
    elif a.model == "mediapipe-selfie":
        model = MediapipeSelfie(a.weights_dir, a.threads)
    else:
        sys.exit(f"unknown model {a.model}")

    pre = a.warmup / fps
    ss = max(0.0, a.start - pre)
    n_warm = int(round((a.start - ss) * fps))
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{ss:.4f}", "-i", a.video]
    if a.duration:
        cmd += ["-t", f"{a.duration + (a.start - ss):.4f}"]
    cmd += ["-an", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    dec = subprocess.Popen(cmd, stdout=subprocess.PIPE)

    alpha_out = a.alpha_out or os.path.splitext(a.out)[0] + "_alpha.mp4"
    def enc(path, pix_in):
        return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", pix_in,
                                 "-s", f"{w}x{h}", "-r", f"{fps}", "-i", "-", "-c:v", "libx264", "-crf", "16",
                                 "-preset", "fast", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    enc_c, enc_a = enc(a.out, "rgb24"), enc(alpha_out, "gray")
    bg = hexcolor(a.bg)
    sm = Smoother(a.smooth) if a.smooth > 0 else None
    fsz = w * h * 3
    i = kept = 0
    t_model = 0.0
    t0 = time.time()
    while True:
        buf = dec.stdout.read(fsz)
        if len(buf) < fsz:
            break
        rgb = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
        t1 = time.perf_counter()
        al = np.clip(model.alpha(rgb), 0, 1)
        t_model += time.perf_counter() - t1
        if sm:
            al = sm(al, rgb)
        if i >= n_warm and (not a.duration or kept < int(round(a.duration * fps))):
            comp = rgb.astype(np.float32) * al[..., None] + bg * (1 - al[..., None])
            enc_c.stdin.write(np.clip(comp, 0, 255).astype(np.uint8).tobytes())
            enc_a.stdin.write((al * 255 + 0.5).astype(np.uint8).tobytes())
            kept += 1
        i += 1
    for p in (enc_c, enc_a):
        p.stdin.close()
        p.wait()
    dec.wait()
    wall = time.time() - t0
    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)  # macOS: bytes
    vsec = kept / fps
    cpu_sec_per_vmin = wall / vsec * 60 * a.threads if vsec else 0
    usd_per_vmin = (a.threads * a.usd_per_vcpu_hour + a.mem_gb * a.usd_per_gb_hour) / 3600 * (wall / vsec * 60) if vsec else 0
    rep = {
        "model": a.model, "res": f"{w}x{h}", "fps": round(fps, 2), "frames_out": kept, "frames_warmup": n_warm,
        "model_ms_per_frame": round(t_model / max(i, 1) * 1000, 1),
        "total_ms_per_frame": round(wall / max(i, 1) * 1000, 1),
        "realtime_factor_model_only": round((1 / fps) / (t_model / max(i, 1)), 2),
        "realtime_factor_total": round((1 / fps) / (wall / max(i, 1)), 2),
        "peak_rss_mb": round(rss_mb), "threads": a.threads,
        "est_usd_per_video_minute_fargate_arm_ondemand": round(usd_per_vmin, 4),
        "note": "wall clock includes decode + encode; noisy: other agents on the machine",
    }
    print(json.dumps(rep, indent=1))
    if a.report:
        with open(a.report, "w") as f:
            json.dump(rep, f, indent=1)


if __name__ == "__main__":
    main()
