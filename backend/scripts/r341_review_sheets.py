#!/usr/bin/env python3
"""R341 review sheets and cost: renders the SAME invented timeline through the real engine in the calm and the dynamic style, at 9:16, 1:1 and 16:9, and writes contact sheets
(before/after) plus per-frame time and peak memory. Invented content only (drawn pictures, no people). Local, USD 0.

  python backend/scripts/r341_review_sheets.py OUT_DIR [--res 720p] [--aspects 9:16,1:1,16:9] [--slice d0] [--measure]
"""
import argparse
import math
import os
import resource
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "lambdas")))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from engine import dynamic_kit as K  # noqa: E402
from tests.test_calm_golden_r341 import FakeClip, photo  # noqa: E402

WORDS = [["Summer", 0.2, 0.6], ["was", 0.6, 0.8], ["the", 0.8, 0.95], ["best", 0.95, 1.3], ["part", 1.3, 1.6], ["of", 1.6, 1.75], ["2026,", 1.75, 2.3], ["no", 2.3, 2.5], ["doubt.", 2.5, 3.0]]


def pictures():
    from tests.test_calm_golden_r341 import photo as p
    return {"P1": p(0), "P2": p(1, 900, 1300), "P3": p(2, 1200, 1200), "P4": p(0, 1300, 900)}


def timeline(aspect, res, style, extra_scenes=(), bpm=120.0):
    fr = Frame.parse(aspect, res)
    sc = [
        ("photo_frame", {"asset": "P1", "style": "polaroid", "title": "Golden hour"}, 4.0, WORDS),
        ("image", {"asset": "P2", "ken_burns": "in", "photo": "P2"}, 4.0, []),
        ("gallery", {"assets": ["P1", "P2", "P3"], "credits": ["", "", ""], "alt": "x"}, 5.0, []),
        ("clip", {"asset": "k", "alt": "waves", "credit": "Footage: Invented / Test"}, 4.0, []),
        ("title", {"title": "A calm scene inside", "subtitle": "drawn by the calm engine"}, 3.0, [list(w) for w in WORDS]),
    ] + list(extra_scenes)
    out, t = [], 0.0
    for i, (typ, props, dur, words) in enumerate(sc):
        out.append({"id": f"s{i}", "type": typ, "start": t, "duration": dur, "props": props, "words": [list(w) for w in words], "cues": [], "transition": "fade", "silent": not words})
        t += dur
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": res}, "theme": "midnight", "duration": t, "captions": True, "scenes": out, "mood": "calm", "outro": True}
    if style == "dynamic":
        tl["motion_style"] = "dynamic"
        tl["dyn"] = K.BeatGrid(60.0 / bpm).to_dict()
    return tl


def renderer(tl):
    imgs = pictures()
    return Renderer(tl, image_loader=lambda k: imgs.get(k), clip_loader=lambda k: FakeClip())


def sheet(frames, labels, cols, cell_h=300):
    ims = []
    for im, lab in zip(frames, labels):
        s = cell_h / im.height
        c = im.resize((int(im.width * s), cell_h), Image.LANCZOS)
        d = ImageDraw.Draw(c)
        d.rectangle([0, 0, 90, 16], fill=(0, 0, 0))
        d.text((3, 2), lab, fill=(255, 255, 0))
        ims.append(c)
    cw = max(i.width for i in ims)
    rows = math.ceil(len(ims) / cols)
    out = Image.new("RGB", (cols * cw, rows * cell_h), (20, 20, 20))
    for n, im in enumerate(ims):
        out.paste(im, ((n % cols) * cw, (n // cols) * cell_h))
    return out


def measure(tl, n=45, t_from=0.5):
    """(mean ms, p95 ms, peak RSS MB after) over n consecutive frames."""
    r = renderer(tl)
    r.frame_at(t_from)
    ts = []
    for i in range(n):
        t0 = time.time()
        r.frame_at(t_from + i / 30.0)
        ts.append((time.time() - t0) * 1000)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    return float(np.mean(ts)), float(np.percentile(ts, 95)), rss


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--res", default="720p")
    ap.add_argument("--aspects", default="9:16,1:1,16:9")
    ap.add_argument("--slice", default="d0")
    ap.add_argument("--measure", action="store_true")
    ap.add_argument("--which", default="both")
    ap.add_argument("--only-measure", default="", help="calm|dynamic: measure just this style in this process (peak memory is per process) and write no sheets")
    o = ap.parse_args()
    os.makedirs(o.out, exist_ok=True)
    if o.only_measure:
        for asp in o.aspects.split(","):
            m = measure(timeline(asp, o.res, o.only_measure))
            print("%s %s %s mean %.0f ms p95 %.0f ms peakRSS %.0f MB" % (asp, o.res, o.only_measure, *m))
        return
    times = [0.0, 0.1, 0.25, 0.5, 1.0, 1.6, 2.2, 3.0, 4.2, 5.0, 6.0, 8.2, 8.7, 9.6, 10.6, 11.6, 13.2, 14.6, 16.0, 17.0, 18.5]
    for asp in o.aspects.split(","):
        tag = asp.replace(":", "x")
        if o.which == "both" or o.which == "calm":
            rc = renderer(timeline(asp, o.res, "calm"))
            cf = [rc.frame_at(t) for t in times]
        else:
            cf = None
        rd = renderer(timeline(asp, o.res, "dynamic"))
        df = [rd.frame_at(t) for t in times]
        if cf:
            sheet(cf, ["%.2f" % t for t in times], 7).save(os.path.join(o.out, "%s_%s_calm.jpg" % (o.slice, tag)), quality=86)
        sheet(df, ["%.2f" % t for t in times], 7).save(os.path.join(o.out, "%s_%s_dynamic.jpg" % (o.slice, tag)), quality=86)
        if o.measure:
            mc = measure(timeline(asp, o.res, "calm"))
            md = measure(timeline(asp, o.res, "dynamic"))
            print("%s %s calm   mean %.0f ms p95 %.0f ms peakRSS %.0f MB" % (asp, o.res, *mc))
            print("%s %s dynamic mean %.0f ms p95 %.0f ms peakRSS %.0f MB" % (asp, o.res, *md))
    print("done", o.out)


if __name__ == "__main__":
    main()
