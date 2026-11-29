#!/usr/bin/env python3
"""Deterministic audit of the stored stand zones against the backdrops' own thumbnails: NO model call (docs/CARTOON_STAGE_PLANS_2026-11-29.md).

  python backend/scripts/stage_audit.py --thumbs DIR [--out OUTDIR] [--top 40]

The class of error it looks for: a walkable-ground polygon that contains something the characters cannot stand on (stairs, a platform, a stage, a play structure), so a figure's feet are
drawn on it. For every backdrop and shape the planned feet of the three-character plan (else the largest cast) are looked up in the thumbnail: the colour under the soles (a patch
`FOOT_W` wide and `FOOT_H` tall, centred on the line) is compared with the colours of the whole ground mask; when almost no ground pixel looks like the soles' colour, the backdrop is SUSPECT.
Output: a ranked list (stdout, `audit.json`) and contact sheets of the suspects with the plan's feet drawn on the thumbnail (green = ground, red = hazards, yellow = feet, cyan = board).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from engine import stage_plan as sp  # noqa: E402
from engine import stand_zone as sz  # noqa: E402

FOOT_W, FOOT_H = 0.012, 0.010      # the patch under the soles: shares of the frame (half width of a foot, rows from the line downward)
NEAR = 48.0                         # RGB distance under which two colours are the same material
RARE = 0.04                         # suspect when fewer than this share of the ground pixels look like the soles' patch


def picture_xy(native: str, aspect: str, x: float, y: float):
    return sz.to_picture(native, aspect, x, y)


def audit_one(sid: str, aspect: str, thumb: Image.Image):
    e = sz.entry(sid)
    rec = sp.record(sid, aspect)
    if not rec:
        return None
    n = 3 if 3 in rec["casts"] else max(rec["casts"])
    p = sp.plan(sid, aspect, n, "left")
    m = sz._mask(sid, aspect)
    if p is None or m is None:
        return None
    native = e.get("native", "16:9")
    arr = np.asarray(thumb.convert("RGB")).astype(np.float32)
    th, tw = arr.shape[:2]
    mh, mw = m.shape
    # the colours of the ground: every thumbnail pixel whose frame position is inside the mask
    ys, xs = np.mgrid[0:th, 0:tw]
    x0, y0, x1, y1 = sz._crop(native, aspect)
    k = sz.MARGIN * (1.0 + sz.PUSH * (0.25 + 0.75 * sz.Z_GROUND) * 0.5)
    fx = (((0.5 + ((xs + 0.5) / tw - 0.5) * k)) - x0) / (x1 - x0)
    fy = (((0.5 + ((ys + 0.5) / th - 0.5) * k)) - y0) / (y1 - y0)
    inside = (fx >= 0) & (fx < 1) & (fy >= 0) & (fy < 1)
    cell = np.zeros_like(inside)
    cx = np.clip((fx * mw).astype(int), 0, mw - 1)
    cy = np.clip((fy * mh).astype(int), 0, mh - 1)
    cell = inside & m[cy, cx]
    ground = arr[cell]
    if len(ground) < 50:
        return None
    worst = 1.0
    for x in p["xs"]:
        px0, py0 = picture_xy(native, aspect, x - FOOT_W, p["y"])
        px1, py1 = picture_xy(native, aspect, x + FOOT_W, p["y"] + FOOT_H)
        a, b = int(px0 * tw), max(int(px0 * tw) + 1, int(px1 * tw))
        c, d = int(py0 * th), max(int(py0 * th) + 1, int(py1 * th))
        patch = arr[max(0, c):max(1, d), max(0, a):max(1, b)].reshape(-1, 3)
        if len(patch) == 0:
            continue
        mean = np.median(patch, axis=0)
        like = float((np.linalg.norm(ground - mean, axis=1) < NEAR).mean())
        worst = min(worst, like)
    return {"id": sid, "aspect": aspect, "n": n, "y": p["y"], "like": round(worst, 4), "suspect": worst < RARE}


def sheet(items, thumbs, path, cols=4, cw=380, th=240):
    chh = th + 60
    rows = (len(items) + cols - 1) // cols
    im = Image.new("RGB", (cols * cw, rows * chh), (24, 24, 28))
    for i, it in enumerate(items):
        t = Image.open(os.path.join(thumbs, it["id"], "thumb.jpg")).convert("RGB")
        e = sz.entry(it["id"])
        native = e.get("native", "16:9")
        k = min((cw - 8) / t.width, th / t.height)
        t = t.resize((int(t.width * k), int(t.height * k)))
        ov = Image.new("RGBA", t.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for poly in e.get("ground") or []:
            d.polygon([(x * t.width, y * t.height) for x, y in poly], fill=(40, 220, 80, 70))
        for poly in e.get("hazards") or []:
            d.polygon([(x * t.width, y * t.height) for x, y in poly], fill=(255, 40, 40, 90))
        p = sp.plan(it["id"], it["aspect"], it["n"], "left")
        for x in p["xs"]:
            fx, fy = picture_xy(native, it["aspect"], x, p["y"])
            d.ellipse((fx * t.width - 5, fy * t.height - 5, fx * t.width + 5, fy * t.height + 5), fill=(255, 230, 0, 255), outline=(0, 0, 0, 255))
        bx0, by0 = picture_xy(native, it["aspect"], p["board"][0], p["board"][1])
        bx1, by1 = picture_xy(native, it["aspect"], p["board"][2], p["board"][3])
        d.rectangle((bx0 * t.width, by0 * t.height, bx1 * t.width, by1 * t.height), outline=(0, 230, 255, 255), width=2)
        t = Image.alpha_composite(t.convert("RGBA"), ov).convert("RGB")
        x0, y0 = (i % cols) * cw + 4, (i // cols) * chh + 4
        im.paste(t, (x0, y0))
        ImageDraw.Draw(im).text((x0, y0 + th + 6), f"{it['id']} {it['aspect']} N{it['n']} like={it['like']}", fill=(255, 120, 120) if it["suspect"] else (200, 200, 210))
    im.save(path, quality=85)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--thumbs", required=True)
    ap.add_argument("--out")
    ap.add_argument("--top", type=int, default=40)
    a = ap.parse_args()
    res = []
    for sid in sorted((sp._data().get("plans") or {})):
        tp = os.path.join(a.thumbs, sid, "thumb.jpg")
        if not os.path.exists(tp):
            continue
        th = Image.open(tp)
        for asp in sp._data()["plans"][sid]:
            r = audit_one(sid, asp, th)
            if r:
                res.append(r)
    res.sort(key=lambda r: r["like"])
    for r in res[:a.top]:
        print(f"{r['like']:.3f} {'SUSPECT' if r['suspect'] else '       '} {r['id']} {r['aspect']} N{r['n']} y={r['y']}")
    print(f"{sum(r['suspect'] for r in res)} suspect of {len(res)} (backdrop, shape) pairs")
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        json.dump(res, open(os.path.join(a.out, "audit.json"), "w"), indent=1)
        sus = [r for r in res if r["suspect"]]
        for i in range(0, len(sus), 20):
            sheet(sus[i:i + 20], a.thumbs, os.path.join(a.out, f"suspects_{i // 20 + 1}.jpg"))


if __name__ == "__main__":
    main()
