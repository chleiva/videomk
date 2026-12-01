#!/usr/bin/env python3
"""R344: an INVENTED person-like test clip for the cut-out (matting) proofs. No real person, no real photo: a drawn figure (head, hair, neck, shirt, arms that wave, a mouth that opens) on a
moving, cluttered backdrop, optionally on a flat green screen. Deterministic (seeded). Also writes the exact ground-truth silhouette as a grey video, so a mask can be scored.

  matting_invented_clip.py OUT.mp4 [--w 540 --h 960] [--seconds 4] [--fps 30] [--backdrop busy|green|plain] [--truth TRUTH.mp4] [--seed 7]
"""
import argparse
import math
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SKIN, HAIR, SHIRT = (224, 172, 140), (52, 36, 28), (60, 96, 168)


def backdrop(w, h, kind, t, rng_seed):
    if kind == "green":
        return Image.new("RGB", (w, h), (18, 190, 52))
    if kind == "plain":
        return Image.new("RGB", (w, h), (205, 205, 200))
    rng = np.random.default_rng(rng_seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    base = np.stack([150 + 60 * np.sin(xx / w * 5 + t * 0.7), 140 + 50 * np.sin(yy / h * 6 - t * 0.5), 120 + 60 * np.cos((xx + yy) / (w + h) * 8)], -1)
    im = Image.fromarray(base.clip(0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    for i in range(14):   # shelves, frames, plants: moving clutter, some of it dark and some skin-coloured on purpose
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        s = rng.uniform(0.06, 0.2) * w
        col = tuple(int(v) for v in rng.integers(30, 240, 3)) if i % 3 else (214, 160, 128)
        x += 20 * math.sin(t * 0.9 + i)
        if i % 2:
            d.rectangle([x, y, x + s, y + s * 1.4], fill=col)
        else:
            d.ellipse([x, y, x + s, y + s], fill=col)
    return im


def _shade(im, cx, cy, r, strength=0.35):
    """Soft studio lighting: a radial highlight and a darker rim on the figure, so it is not a flat colour."""
    w, h = im.size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / r
    k = (1.0 + strength * (0.6 - np.clip(d, 0, 1.6))).clip(0.55, 1.35)
    return Image.fromarray((np.asarray(im, np.float32) * k[..., None]).clip(0, 255).astype(np.uint8))


def figure(w, h, t, scale=3):
    """-> (RGB image, L silhouette) of the person at time t, drawn at `scale` x supersampling and reduced. Natural proportions (a head about 1/7 of the height, shoulders about 2.6 heads wide), lit and textured
    (cloth grain, hair strands, ears, nose, brows), so a model trained on photographs has something to find. Still an invented drawing: no real person."""
    W, H = w * scale, h * scale
    rng = np.random.default_rng(3)
    im, sil = Image.new("RGB", (W, H), (0, 0, 0)), Image.new("L", (W, H), 0)
    unit = min(W * 0.95, H * 0.55)
    cx = W * (0.5 + 0.04 * math.sin(t * 1.1))
    head_r = unit * 0.17
    hy = H * 0.30 + math.sin(t * 2.0) * unit * 0.008
    sh_y = hy + head_r * 1.45
    sw = head_r * 2.7
    for target, fillmode in ((im, True), (sil, False)):
        d = ImageDraw.Draw(target)
        c = (lambda col: col) if fillmode else (lambda col: 255)
        d.polygon([(cx - sw, sh_y + head_r * 0.5), (cx - sw * 0.7, sh_y - head_r * 0.05), (cx - head_r * 0.45, sh_y - head_r * 0.2), (cx + head_r * 0.45, sh_y - head_r * 0.2), (cx + sw * 0.7, sh_y - head_r * 0.05),
                   (cx + sw, sh_y + head_r * 0.5), (cx + sw * 1.02, H * 1.05), (cx - sw * 1.02, H * 1.05)], fill=c(SHIRT))                         # shoulders and torso
        d.polygon([(cx - head_r * 0.42, hy + head_r * 0.7), (cx + head_r * 0.42, hy + head_r * 0.7), (cx + head_r * 0.5, sh_y + head_r * 0.05), (cx - head_r * 0.5, sh_y + head_r * 0.05)], fill=c(SKIN))   # neck
        wave = math.sin(t * 3.2)
        for sgn in (-1, 1):                                                                                                                     # arms: the right one waves, the left hangs
            ax, ay = cx + sgn * sw * 0.92, sh_y + head_r * 0.35
            if sgn == 1:
                ex, ey = ax + unit * 0.13, ay + unit * 0.2
                hx, hy2 = ex + unit * (0.05 + 0.08 * wave), ey - unit * 0.24
            else:
                ex, ey = ax - unit * 0.04, ay + unit * 0.3
                hx, hy2 = ex + unit * 0.02, ey + unit * 0.22
            d.line([ax, ay, ex, ey], fill=c(SHIRT), width=int(unit * 0.15))
            d.line([ex, ey, hx, hy2], fill=c(SHIRT), width=int(unit * 0.12))
            d.ellipse([hx - unit * 0.065, hy2 - unit * 0.07, hx + unit * 0.065, hy2 + unit * 0.07], fill=c(SKIN))
        for sgn in (-1, 1):
            d.ellipse([cx + sgn * head_r * 0.96 - head_r * 0.14, hy - head_r * 0.15, cx + sgn * head_r * 0.96 + head_r * 0.14, hy + head_r * 0.35], fill=c(SKIN))   # ears
        d.ellipse([cx - head_r * 0.92, hy - head_r * 1.1, cx + head_r * 0.92, hy + head_r * 1.1], fill=c(SKIN))                                  # head
        d.pieslice([cx - head_r * 1.0, hy - head_r * 1.28, cx + head_r * 1.0, hy + head_r * 0.7], 175, 365, fill=c(HAIR))                        # hair
        if fillmode:
            for sgn in (-1, 1):
                ex = cx + sgn * head_r * 0.36
                d.ellipse([ex - head_r * 0.16, hy - head_r * 0.12, ex + head_r * 0.16, hy + head_r * 0.08], fill=(238, 236, 232))
                d.ellipse([ex - head_r * 0.07, hy - head_r * 0.1, ex + head_r * 0.07, hy + head_r * 0.06], fill=(58, 38, 28))
                d.line([ex - head_r * 0.2, hy - head_r * 0.27, ex + head_r * 0.2, hy - head_r * 0.3], fill=(60, 42, 32), width=max(2, int(head_r * 0.06)))
            d.polygon([(cx, hy - head_r * 0.05), (cx - head_r * 0.12, hy + head_r * 0.38), (cx + head_r * 0.12, hy + head_r * 0.38)], fill=(204, 150, 120))
            m = head_r * (0.05 + 0.09 * abs(math.sin(t * 5.0)))
            d.ellipse([cx - head_r * 0.26, hy + head_r * 0.56 - m, cx + head_r * 0.26, hy + head_r * 0.56 + m], fill=(140, 58, 62))
    img = im
    for _ in range(40):   # hair strands and cloth grain
        x0, y0 = rng.uniform(cx - head_r, cx + head_r), rng.uniform(hy - head_r * 1.25, hy - head_r * 0.5)
        ImageDraw.Draw(img).line([x0, y0, x0 + rng.uniform(-6, 6) * scale, y0 + rng.uniform(4, 14) * scale], fill=(30, 20, 16), width=max(1, scale // 2))
    img = _shade(img, cx - head_r * 0.3, hy - head_r * 0.2, unit * 0.9)
    arr = np.asarray(img, np.float32) + rng.normal(0, 4.0, (H, W, 1))
    img = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
    return img.resize((w, h), Image.LANCZOS), sil.resize((w, h), Image.LANCZOS)


def frames(w, h, seconds, fps, kind, seed):
    for n in range(int(seconds * fps)):
        t = n / fps
        bg = backdrop(w, h, kind, t, seed)
        im, sil = figure(w, h, t)
        bg.paste(im, (0, 0), sil)
        if kind == "busy":
            bg = bg.filter(ImageFilter.GaussianBlur(0.6))
        yield np.asarray(bg, np.uint8), np.asarray(sil, np.uint8)


def write(path, w, h, fps, gen, gray=False):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray" if gray else "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "14",
                          "-preset", "fast", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for a in gen:
        p.stdin.write(a.tobytes())
    p.stdin.close()
    p.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--w", type=int, default=540)
    ap.add_argument("--h", type=int, default=960)
    ap.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--backdrop", default="busy", choices=["busy", "green", "plain"])
    ap.add_argument("--truth", default=None)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    all_fr = list(frames(a.w, a.h, a.seconds, a.fps, a.backdrop, a.seed))
    write(a.out, a.w, a.h, a.fps, (f[0] for f in all_fr))
    if a.truth:
        write(a.truth, a.w, a.h, a.fps, (f[1] for f in all_fr), gray=True)


if __name__ == "__main__":
    sys.exit(main())
