"""Render the CURRENT engine's look of each scene type for a no-upload video (QA settings: theme paper + animated background), local renderer only.
Props come from saved QA plans (text only); the photo is a procedural stand-in. Usage: python render_before.py <aspect> <outdir>"""
import copy
import glob
import json
import os
import sys

os.environ["BG_ANIMATED"] = "1"
REPO = "/Users/chleiva/code/videomk/.claude/worktrees/agent-a77c5b773c5994d7f/backend"
sys.path.insert(0, REPO + "/lambdas")
sys.path.insert(0, REPO)

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402

PLANS = "/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/visual_quality_r423/plans/"


def fake_photo(seed=3, w=1800, h=1200):
    rng = np.random.default_rng(seed)
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]
    sky = np.stack([90 + 120 * y + 0 * x, 140 + 90 * y + 0 * x, 220 - 40 * y + 0 * x], -1)
    img = sky.copy()
    for k, (base, col) in enumerate([(0.55, (70, 90, 80)), (0.68, (45, 70, 55)), (0.82, (28, 48, 38))]):
        ridge = base + 0.07 * np.sin(x * (5 + 3 * k) + k) + 0.03 * np.sin(x * 23 + k * 2)
        m = (y > ridge)[..., None]
        img = np.where(m, np.array(col)[None, None, :] + 12 * rng.standard_normal((h, w, 1)), img)
    sun = np.exp(-(((x - 0.7) * 1.6) ** 2 + ((y - 0.38)) ** 2) / 0.006)[..., None]
    img = img + sun * np.array([120, 90, 40])
    return Image.fromarray(np.clip(img, 0, 255).astype("uint8"))


PHOTO = fake_photo()
BG = {"style": "bokeh", "palette": "violet", "mode": "light", "speed": 1.0, "intensity": 0.8, "seed": 2705, "loop_seconds": 10.0}


def plan_props(prefix, stype, nth=0):
    p = json.load(open(glob.glob(PLANS + prefix + "*_plan_r1.json")[0]))
    hits = [b["scene"]["props"] for b in p["beats"] if b["scene"]["type"] == stype]
    return copy.deepcopy(hits[nth])


def cases():
    e = "eaa239b2"
    c = []
    c.append(("title", {"title": "So there is the answer", "subtitle": "Why geography shaped India"}))
    c.append(("stat", plan_props(e, "stat")))
    c.append(("image", dict(plan_props(e, "image", 2), asset="demo")))
    c.append(("map", plan_props(e, "map", 0)))
    c.append(("map", plan_props(e, "map", 1)))
    c.append(("timeline", plan_props(e, "timeline")))
    c.append(("definition", plan_props(e, "definition")))
    c.append(("bullets", plan_props(e, "bullets")))
    c.append(("versus", plan_props(e, "versus")))
    c.append(("kinetic_text", plan_props(e, "kinetic_text")))
    for t in ("counter", "diagram", "chart", "icons", "steps", "checklist", "quote", "ranking", "gallery"):
        if t in ELEMENTS:
            c.append((t, copy.deepcopy(ELEMENTS[t].samples[0])))
    return c


def main():
    aspect, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    fr = Frame.parse(aspect, "720p")
    th = 420 if fr.landscape else 640
    tw = round(th * fr.width / fr.height)
    cs = cases()
    only = sys.argv[3].split(",") if len(sys.argv) > 3 else None
    tiles = []
    for i, (stype, props) in enumerate(cs):
        if only and stype not in only:
            continue
        if stype == "gallery":
            props = {"images": ["demo", "demo"], "alt": "x"} if "images" in props or True else props
        if stype in ELEMENTS:
            try:
                props = ELEMENTS[stype].sanitize(copy.deepcopy(props))
            except Exception as ex:  # noqa: BLE001
                print("sanitize failed", stype, ex)
                continue
        dur = 9.0
        sc = {"id": f"s{i}", "type": stype, "start": 0.0, "duration": dur, "props": props, "words": [], "transition": "none", "bg_t0": 3.0}
        tl = {"scenes": [sc], "theme": "paper", "captions": True, "duration": dur, "width": fr.width, "height": fr.height, "fps": 30, "outro": False,
              "frame": {"aspect": fr.aspect, "resolution": fr.resolution}, "background": BG}
        try:
            r = Renderer(tl, image_loader=lambda k: PHOTO if k == "demo" else None, draft=False)
            img = r._draw_spec(sc, dur * 0.85)
        except Exception as ex:  # noqa: BLE001
            print("render failed", stype, type(ex).__name__, ex)
            continue
        img = img.resize((tw, th))
        name = f"{i:02d}_{stype}.png"
        img.save(os.path.join(out, name))
        tiles.append((f"{i:02d} {stype}", img))
        print("ok", name)
    cols = 4 if fr.landscape else 5
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 12) + 12, rows * (th + 34) + 12), (28, 28, 32))
    d = ImageDraw.Draw(sheet)
    for k, (lab, im) in enumerate(tiles):
        x, y = 12 + (k % cols) * (tw + 12), 12 + (k // cols) * (th + 34)
        d.text((x, y + 4), lab, fill=(235, 235, 235))
        sheet.paste(im, (x, y + 22))
    sheet.save(os.path.join(out, f"before_sheet_{aspect.replace(':', 'x')}.png"))


main()
