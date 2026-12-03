#!/usr/bin/env python3
"""R431: review stills of the flow v2 variants (docs/FLOW_V2_R431.md), BEFORE (today's diagram) next to AFTER, at 16:9, 9:16 and 1:1, in the three visual styles, in a light and a dark theme.

  python backend/scripts/flow_stills_r431.py --out <dir> [--aspects 16:9,9:16,1:1] [--themes paper,midnight] [--only silk,hub] [--strip]

Contents (all invented): the Silk Road empires of the owner's QA video, dated events, growth stages, one hub, a loop, long process steps, a two-node cause. Columns: BEFORE | documentary | editorial | social.
The marks are written by the real `flow_plan.assign` (the editorial style gets its backdrop from the real R424 picker: the video's own picture, an invented one here), the pictures by the real renderer.
`--strip` also writes the reveal animation (frames over the scene's time) of the Silk Road in each aspect. Local rendering only: no model, no network, no video, USD 0. Prints the per-frame cost and peak memory.
"""
import argparse
import os
import resource
import sys
import time

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, ".."))

from engine import flow_plan  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer, release_caches  # noqa: E402
from scripts.backdrop_stills_r424 import FakeClip, picture  # noqa: E402

SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}
STYLES = ("before", "documentary", "editorial", "social")
DUR = 7.0


def chain(title, labels, style="pills", accent="amber", edge_labels=None, icons=None, **kw):
    ids = ["n%d" % i for i in range(len(labels))]
    nodes = [dict({"id": i, "label": l}, **({"icon": icons[k]} if icons and icons[k] else {})) for k, (i, l) in enumerate(zip(ids, labels))]
    edges = [[ids[k], ids[k + 1]] + ([edge_labels[k]] if edge_labels and edge_labels[k] else []) for k in range(len(ids) - 1)]
    return dict({"title": title, "nodes": nodes, "edges": edges, "style": style, "accent": accent}, **kw)


def contents():
    hub = {"title": "One reservoir, many users", "nodes": [{"id": "res", "label": "Mountain reservoir"}] + [{"id": "u%d" % i, "label": l} for i, l in enumerate(["Farms downstream", "The old town", "A hydro plant", "Fishing villages", "Summer camps"])],
           "edges": [["res", "u%d" % i] for i in range(5)], "style": "cards", "accent": "amber"}
    loop = {"title": "The water cycle", "nodes": [{"id": "a", "label": "Sun heats the ocean"}, {"id": "b", "label": "Vapour rises"}, {"id": "c", "label": "Clouds form"}, {"id": "d", "label": "Rain falls"}],
            "edges": [["a", "b"], ["b", "c"], ["c", "d"], ["d", "a", "and again"]], "style": "cards", "accent": "teal"}
    return [
        ("silk", chain("Empires along the Silk Road", ["Han", "Kushan", "Parthia", "Rome's eastern provinces", "Venice"])),
        ("dated", chain("How the printing press spread", ["1440: Gutenberg's first press in Mainz", "1465: Presses reach Italy", "1476: Caxton prints in England", "1501: Over a thousand print shops", "1517: Pamphlets carry the Reformation"], "cards", "amber")),
        ("growth", chain("From idea to scale", ["Prototype in a garage", "First ten customers", "Product market fit", "Scale to new cities"], "ladder", "emerald")),
        ("hub", hub),
        ("loop", loop),
        ("steps", chain("How a bill becomes law", ["A member of parliament proposes the bill", "A committee studies and amends the text", "Both chambers debate and vote on it", "The head of state signs it into law"], "cards", "amber")),
        ("two", chain("Cause and effect", ["Pressure", "Heat"], "cards", "coral", ["makes"])),
    ]


def timeline_for(props, aspect, theme, style, calm=False):
    fr = Frame.parse(aspect, "1080p")
    pr = dict(props)
    scenes = [{"id": "s0", "type": "image", "start": 0.0, "duration": 2.0, "props": {"asset": "P1", "alt": "x"}, "words": [], "cues": [], "transition": "fade"},
              {"id": "s1", "type": "diagram", "start": 2.0, "duration": DUR, "props": pr, "words": [], "cues": [], "transition": "fade"}]
    if style != "before":
        plan = {"visual_style": style, "look": {"applied": "real"}}
        if calm:
            plan["reduced_motion"] = True
        flow_plan.assign(scenes, plan, loops=None)
    return {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": "1080p"}, "theme": theme, "duration": 2.0 + DUR, "captions": True, "scenes": scenes, "mood": "calm"}


def renderer_for(tl):
    imgs = {"P1": picture(0), "P2": picture(1), "P3": picture(2)}
    return Renderer(tl, image_loader=lambda k: imgs.get(k), clip_loader=lambda k: FakeClip())


STATS = {"frames": 0, "secs": 0.0}


def still(props, aspect, theme, style, lt=DUR - 0.5, calm=False):
    release_caches()
    r = renderer_for(timeline_for(props, aspect, theme, style, calm))
    t0 = time.time()
    im = r._draw_spec(r.scenes[1], lt)
    STATS["frames"] += 1
    STATS["secs"] += time.time() - t0
    return im


def label(img, text, h=22):
    out = Image.new("RGB", (img.width, img.height + h), (250, 250, 250))
    out.paste(img, (0, h))
    ImageDraw.Draw(out).text((8, 5), text, fill=(20, 20, 20), font=ImageFont.load_default())
    return out


def sheet(tiles, cols):
    w, h = tiles[0].size
    rows = (len(tiles) + cols - 1) // cols
    s = Image.new("RGB", (w * cols + 6 * (cols - 1), h * rows + 6 * (rows - 1)), (200, 200, 200))
    for i, t in enumerate(tiles):
        s.paste(t, ((i % cols) * (w + 6), (i // cols) * (h + 6)))
    return s


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".")
    ap.add_argument("--aspects", default="16:9,9:16,1:1")
    ap.add_argument("--themes", default="paper,midnight")
    ap.add_argument("--only", default="")
    ap.add_argument("--strip", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    only = [x for x in a.only.split(",") if x]
    items = [(n, p) for n, p in contents() if not only or n in only]
    for theme in a.themes.split(","):
        for aspect in a.aspects.split(","):
            tag = aspect.replace(":", "x")
            w, h = SIZES[aspect]
            s = {"16:9": 0.3, "9:16": 0.2, "1:1": 0.3}[aspect]
            rows = []
            for name, props in items:
                row = []
                for st in STYLES:
                    im = still(props, aspect, theme, st).resize((int(w * s), int(h * s)), Image.LANCZOS)
                    row.append(label(im, "%s | %s | %s" % (name, "BEFORE" if st == "before" else st, theme)))
                    if name == "silk":
                        still(props, aspect, theme, st).save(os.path.join(a.out, "full_silk_%s_%s_%s.png" % (tag, st, theme)))
                rows += row
            sheet(rows, len(STYLES)).save(os.path.join(a.out, "contact_%s_%s.png" % (tag, theme)))
            print("wrote contact", aspect, theme, flush=True)
    if a.strip:
        for aspect in a.aspects.split(","):
            tag = aspect.replace(":", "x")
            w, h = SIZES[aspect]
            s = {"16:9": 0.25, "9:16": 0.17, "1:1": 0.25}[aspect]
            props = dict(contents()[0][1])
            tiles = []
            for lt in (0.3, 1.0, 2.0, 3.0, 4.2, 6.0):
                im = still(props, aspect, "paper", "documentary", lt=lt).resize((int(w * s), int(h * s)), Image.LANCZOS)
                tiles.append(label(im, "t = %.1f s (documentary, paper)" % lt))
            sheet(tiles, 6 if aspect == "16:9" else 6).save(os.path.join(a.out, "strip_silk_%s.png" % tag))
            print("wrote strip", aspect, flush=True)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)   # macOS: bytes
    print("frames %d, mean %.0f ms per frame, peak memory %.0f MB" % (STATS["frames"], 1000 * STATS["secs"] / max(1, STATS["frames"]), peak))
    return 0


if __name__ == "__main__":
    sys.exit(main())
