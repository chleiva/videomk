#!/usr/bin/env python3
"""R386 trial: build the trial packages from docs/svg_trial_r386/*.svg and the contact sheets (needs the engine's raster stack: numpy, Pillow, resvg_py, scipy, vtracer).

  svg_trial_sheet.py OUT_DIR [LIBRARY_DIR]       # LIBRARY_DIR: a folder of library packages (<id>.json) for the side-by-side sheets; skipped when absent
Writes OUT_DIR/packages/<id>.json (NOT registered anywhere), stills per look, sheet_<look>.png, compare_paper.png, card_size.png, drawon_<id>_<look>.png.
"""
import glob
import json
import os
import sys
import time

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import svg_drawing_check as chk  # noqa: E402
import svg_trial_render as R  # noqa: E402

SVG_DIR = os.path.join(HERE, "..", "..", "docs", "svg_trial_r386")
LIB_OF = {"padlock": "lock", "lightbulb": "light_bulb", "coffee_cup": "cup", "bread_loaf": "bread"}     # library drawing of the same thing under another id
LOOKS = ("paper", "night", "neon")


def label(im, text, h=18):
    out = Image.new("RGB", (im.width, im.height + h), (255, 255, 255))
    out.paste(im, (0, h))
    ImageDraw.Draw(out).text((4, 3), text, fill=(0, 0, 0))
    return out


def grid(ims, cols, bg=(255, 255, 255)):
    w, h = ims[0].size
    rows = (len(ims) + cols - 1) // cols
    g = Image.new("RGB", (w * cols, h * rows), bg)
    for i, im in enumerate(ims):
        g.paste(im, ((i % cols) * w, (i // cols) * h))
    return g


def main(out, lib=None):
    os.makedirs(os.path.join(out, "packages"), exist_ok=True)
    pk, t_build = {}, {}
    for f in sorted(glob.glob(os.path.join(SVG_DIR, "*.svg"))):
        oid = os.path.basename(f)[:-4]
        t = time.time()
        p = chk.build_package(open(f, encoding="utf-8").read(), oid)
        t_build[oid] = round(time.time() - t, 2)
        json.dump(p, open(os.path.join(out, "packages", oid + ".json"), "w"))
        pk[oid] = R.load(os.path.join(out, "packages", oid + ".json"))
    cell = 256
    for look in LOOKS:
        ims = [label(R.still(p, look, n).resize((cell, cell), Image.LANCZOS), f"{k} [{look}]") for n, (k, p) in enumerate(pk.items())]
        grid(ims, 5).save(os.path.join(out, f"sheet_{look}.png"))
    if lib and os.path.isdir(lib):
        pairs = []
        for k, p in pk.items():
            lid = LIB_OF.get(k, k)
            lp = os.path.join(lib, lid + ".json")
            mine = label(R.still(p, "paper").resize((cell, cell), Image.LANCZOS), f"SVG {k}")
            theirs = label(R.still(R.load(lp), "paper").resize((cell, cell), Image.LANCZOS), f"library {lid}") if os.path.isfile(lp) else label(Image.new("RGB", (cell, cell), (245, 245, 245)), "no library drawing")
            pairs += [mine, theirs]
        grid(pairs, 6).save(os.path.join(out, "compare_paper.png"))
        small = 112
        row1 = [R.still(p, "paper").resize((small, small), Image.LANCZOS) for p in pk.values()]
        row2 = [R.still(R.load(os.path.join(lib, LIB_OF.get(k, k) + ".json")), "paper").resize((small, small), Image.LANCZOS) if os.path.isfile(os.path.join(lib, LIB_OF.get(k, k) + ".json")) else Image.new("RGB", (small, small), (245, 245, 245)) for k in pk]
        g = Image.new("RGB", (small * 10, small * 4), (255, 255, 255))
        for i, (a, b) in enumerate(zip(row1, row2)):
            g.paste(a, ((i % 10) * small, (i // 10) * small * 2))
            g.paste(b, ((i % 10) * small, (i // 10) * small * 2 + small))
        g.save(os.path.join(out, "card_size.png"))
    for oid in ("stopwatch", "laptop", "trophy"):
        for look in ("paper", "neon") if oid == "stopwatch" else ("paper",):
            fr = R.draw_on(pk[oid], look, fractions=(0.1, 0.3, 0.5, 0.7, 0.9, 1.0))
            grid([im.resize((300, 300), Image.LANCZOS) for im in fr], 6).save(os.path.join(out, f"drawon_{oid}_{look}.png"))
    json.dump(t_build, open(os.path.join(out, "build_seconds.json"), "w"))
    print("done", len(pk), "drawings")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
