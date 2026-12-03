#!/usr/bin/env python3
"""R426: review stills of the four visual styles on the SAME scene set, at 16:9, 9:16 and 1:1.

  python backend/scripts/style_stills_r426.py --out <dir>

Columns: BEFORE (today's QA look: the R424 backdrops, no style) | editorial | documentary | social. Rows: a title, a stat, a list, a picture with its label, a clip, the first picture of a chapter.
The scenes come from the saved India plan (backend/tests/fixtures/media_invariant_r424/india_plan.json) run through the REAL timeline builder (`build_timeline`, with the knobs on) and the real renderer.
Local rendering only (no model, no network, no video made, USD 0). The pictures are INVENTED stand-ins made here (never a person's media). Also writes `contact_<aspect>.png` and a few full-size stills.
"""
import argparse
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, ".."))

from common import ai_knobs  # noqa: E402
from engine import timeline as timeline_mod  # noqa: E402
from engine.renderer import Renderer, release_caches  # noqa: E402
from engine.scenes import registry  # noqa: E402
from scripts.backdrop_stills_r424 import FakeClip, picture  # noqa: E402

FIX = os.path.join(HERE, "..", "tests", "fixtures", "media_invariant_r424", "india_plan.json")
VARIANTS = ("before", "editorial", "documentary", "social")
ROWS = (("title", 17, 1.7), ("stat", 0, 1.7), ("list", 10, 1.7), ("picture", 5, 1.9), ("clip", 2, 1.9), ("chapter", 14, 1.4))
SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}


def timeline_for(aspect: str, variant: str, reduced: bool = False):
    plan = json.load(open(FIX))
    plan["frame"] = {"aspect": aspect, "resolution": "1080p"}
    plan.pop("motion_style", None)
    if variant != "before":
        plan["visual_style"] = variant
        if reduced:
            plan["reduced_motion"] = True
    w, h = SIZES[aspect]
    ai_knobs.set({"media_invariant_on": True, "text_backdrops_on": True})
    return timeline_mod.build_timeline(plan, timeline_mod.beat_info_from_plan(plan), video_id="v", width=w, height=h)


def renderer_for(tl):
    imgs = {}

    def load(key):
        if key not in imgs:
            imgs[key] = picture(sum(map(ord, key)) % 3)
        return imgs[key]
    return Renderer(tl, image_loader=load, clip_loader=lambda k: FakeClip())


def tile(aspect: str, variant: str, idx: int, lt: float) -> Image.Image:
    release_caches()
    tl = timeline_for(aspect, variant)
    r = renderer_for(tl)
    sc = tl["scenes"][idx]
    return r._draw_spec(sc, min(lt, float(sc["duration"]) - 0.05))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".")
    ap.add_argument("--aspects", default="16:9,9:16,1:1")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    registry.load_all()
    font = ImageFont.load_default()
    for aspect in a.aspects.split(","):
        tag = aspect.replace(":", "x")
        w, h = SIZES[aspect]
        s = {"16:9": 0.25, "9:16": 0.17, "1:1": 0.26}[aspect]
        tw, th = int(w * s), int(h * s)
        head = 18
        sheet = Image.new("RGB", (tw * len(VARIANTS) + 5 * (len(VARIANTS) - 1), head + (th + 5) * len(ROWS)), (245, 245, 245))
        d = ImageDraw.Draw(sheet)
        for c, v in enumerate(VARIANTS):
            d.text((c * (tw + 5) + 4, 3), v.upper(), fill=(20, 20, 20), font=font)
        for r, (name, idx, lt) in enumerate(ROWS):
            for c, v in enumerate(VARIANTS):
                im = tile(aspect, v, idx, lt)
                sheet.paste(im.resize((tw, th), Image.LANCZOS), (c * (tw + 5), head + r * (th + 5)))
                if name in ("picture", "title") and v in ("documentary", "social") and aspect in ("16:9", "9:16"):
                    im.save(os.path.join(a.out, f"full_{name}_{v}_{tag}.png"))
        path = os.path.join(a.out, f"contact_{tag}.png")
        sheet.save(path)
        print("wrote", path, sheet.size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
