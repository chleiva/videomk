#!/usr/bin/env python3
"""R432: review stills of the text-over-picture contrast guarantee, BEFORE (knob off, today) and AFTER (knob on), on INVENTED worst-case pictures (a synthetic stand-in for the light technical drawing, snow,
a busy texture, white, mid-grey, dark; never the owner's screenshot, never a person's media).

  python backend/scripts/text_contrast_stills_r432.py --out <dir>

Writes `contact_<aspect>_<mode>.png` (rows = pictures, columns = BEFORE | AFTER, big word + credit line), `full_<aspect>_<bg>_{before,after}.png` for the light drawing, the moved-word case
`moved_before.png` / `moved_after.png`, a lower-third / kicker / captions sheet, and `cost.txt` (per-frame cost and memory). Local rendering only: no model, no network, no video (USD 0).
"""
import argparse
import os
import resource
import sys
import time

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, ".."))

from engine import text_contrast as tcn  # noqa: E402
from engine.renderer import release_caches  # noqa: E402
from scripts.text_contrast_audit_r432 import make_renderer, scene_timeline  # noqa: E402
from tests import contrast_backdrops_r432 as B  # noqa: E402
from tests.test_calm_golden_r341 import WORDS  # noqa: E402

WORD = {"asset": "P", "word": "July 16, 1969", "credit": "Photo: NASA/MSFC (public domain)"}
BGS = ("drawing", "white", "snow", "busy", "grey", "dark")


def frame(aspect, props, bg, knob, t=2.0, dynamic=False, words=None, res="720p", pic=None):
    release_caches()
    tl = scene_timeline(aspect, "image", props, 4.0, words, knob, res=res)
    tl["outro"] = False
    if dynamic:
        from engine import dynamic_kit as K
        tl["motion_style"], tl["dyn"] = "dynamic", K.BeatGrid(0.5).to_dict()
    r = make_renderer(tl, bg, aspect)
    if pic is not None:
        r._image_loader = lambda k: pic
    return r.frame_at(t)


def label(im: Image.Image, text: str) -> Image.Image:
    out = Image.new("RGB", (im.width, im.height + 26), (20, 22, 30))
    out.paste(im, (0, 26))
    ImageDraw.Draw(out).text((8, 6), text, fill=(235, 235, 240))
    return out


def contact(aspect, mode, out):
    tiles = []
    for bg in BGS:
        row = []
        for knob in (False, True):
            im = frame(aspect, WORD, bg, knob, dynamic=(mode == "dynamic"), words=[list(w) for w in WORDS] if mode == "dynamic" else None)
            row.append(label(im.resize((im.width // 2, im.height // 2), Image.LANCZOS), "%s %s  %s" % (bg, "AFTER (knob on)" if knob else "BEFORE (today)", aspect)))
        tiles.append(row)
    tw, th = tiles[0][0].size
    cols = 2 if aspect == "16:9" else 4
    items = [t for row in tiles for t in row]
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (tw * cols, th * rows), (10, 10, 14))
    for i, t in enumerate(items):
        sheet.paste(t, ((i % cols) * tw, (i // cols) * th))
    sheet.save(os.path.join(out, "contact_%s_%s.png" % (aspect.replace(":", "x"), mode)))


def moved(out):
    w, h = B.SIZES["16:9"]
    pic = Image.new("RGB", (w, h), (92, 98, 114))
    pic.paste(B.busy(w, int(h * 0.34)), (0, int(h * 0.33)))
    props = {"asset": "P", "word": "Liftoff", "credit": "Photo: invented"}
    for knob in (False, True):
        frame("16:9", props, "dark", knob, pic=pic, res="1080p").save(os.path.join(out, "moved_%s.png" % ("after" if knob else "before")))


def overlays_sheet(out):
    ov = {"style": "documentary", "calm": True, "kicker": "KEY FACT", "lt": {"v": "strap", "a": "Saturn V on the pad", "b": "Cape Canaveral, 1969", "t0": 0.2}}
    props = {"asset": "P", "overlay": ov, "credit": "Photo: NASA/MSFC (public domain)"}
    tiles = []
    for bg in ("drawing", "white", "busy"):
        im = frame("16:9", props, bg, True, t=2.0, words=[list(w) for w in WORDS])
        tiles.append(label(im.resize((im.width // 2, im.height // 2), Image.LANCZOS), "%s: kicker, lower third, credit, captions (knob on)" % bg))
    tw, th = tiles[0].size
    sheet = Image.new("RGB", (tw * 2, th * 2), (10, 10, 14))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % 2) * tw, (i // 2) * th))
    sheet.save(os.path.join(out, "overlays_and_captions.png"))


def cost(out):
    lines = []
    for res, name in (("720p", "720p"), ("1080p", "1080p")):
        for bg in ("drawing", "white", "busy"):
            pic = B.picture(bg, "16:9")
            times = {}
            for knob in (False, True):
                release_caches()
                tcn.reset_stats()
                tl = scene_timeline("16:9", "image", WORD, 4.0, None, knob, res=res)
                tl["outro"] = False
                r = make_renderer(tl, bg, "16:9")
                r.frame_at(1.0)
                n = 8
                t0 = time.process_time()
                for k in range(n):
                    r.frame_at(1.2 + k * 0.04)
                times[knob] = (time.process_time() - t0) / n * 1000.0
                if knob:
                    st = tcn.stats()
            lines.append("%-6s %-8s knob off %6.1f ms CPU/frame   knob on %6.1f ms CPU/frame   (+%5.1f ms)   plans %d, cache hits %d, scrims %d, blurs %d" % (name, bg, times[False], times[True], times[True] - times[False], st["plans"], st["plan_hits"], st["scrims"], st["blurs"]))
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0)   # bytes on macOS
    lines.append("peak RSS of this process (renders of both modes, 1080p): %.0f MB" % rss)
    open(os.path.join(out, "cost.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--skip-cost", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    contact("16:9", "calm", a.out)
    contact("9:16", "calm", a.out)
    contact("16:9", "dynamic", a.out)
    for knob in (False, True):
        frame("16:9", WORD, "drawing", knob, res="1080p").save(os.path.join(a.out, "full_16x9_drawing_%s.png" % ("after" if knob else "before")))
        frame("9:16", WORD, "drawing", knob, res="1080p").save(os.path.join(a.out, "full_9x16_drawing_%s.png" % ("after" if knob else "before")))
    moved(a.out)
    overlays_sheet(a.out)
    if not a.skip_cost:
        cost(a.out)


if __name__ == "__main__":
    main()
