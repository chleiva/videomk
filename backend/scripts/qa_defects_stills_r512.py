"""R512 (docs/QA_DEFECTS7_R512.md): "after" stills of the R510 Silk Road QA video (video B), rendered locally by the engine's own renderer from the offline replay (scripts/qa_replay_r512.py), and a
schematic before / after of the watermark on a split recording with the panel on the right (video A's geometry; the person is a plain grey shape, no picture of anyone). No network, no model, no render
service: USD 0. The "before" stills of B are the live frames in docs/qa_verify_r510/.

Run: python backend/scripts/qa_defects_stills_r512.py <folder of the run's stored pictures> <out dir>
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from PIL import Image, ImageDraw  # noqa: E402

import qa_defects_stills_r492 as S2  # noqa: E402
import qa_replay_r512 as R12  # noqa: E402
from engine import recording_split as rs, watermark as wm_mod, watermark_spec as ws  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer  # noqa: E402

A_WATERMARK = {"mode": "videomk", "position": "auto", "opacity": 0.9, "size": "small", "style": "lockup", "end_card": True, "presence": "always"}


def split_still(zones: bool) -> Image.Image:
    """A 1080p schematic of video A's layout (board left, the person's panel right, the caption chip on the panel, the headline) with the watermark where the final stage puts it."""
    fr = Frame.parse("16:9", "1080p")
    geo = rs.geometry("right", True, "neon", 16 / 9)
    im = Image.new("RGBA", (fr.W, fr.H), (0, 0, 0, 255))
    d = ImageDraw.Draw(im)
    b, p, h = geo["board"], geo["panel"], geo["headline"]
    d.rectangle([b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]], outline=(60, 200, 255), width=3)
    d.text((b["x"] + 30, b["y"] + 30), "board", fill=(60, 200, 255))
    d.rectangle([h["x"], h["y"], h["x"] + h["w"], h["y"] + h["h"]], outline=(255, 120, 200), width=3)
    d.text((h["x"] + 20, h["y"] + 20), "headline", fill=(255, 120, 200))
    d.rectangle([p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"]], outline=(90, 90, 90), width=2)
    cx = p["x"] + p["w"] // 2
    d.ellipse([cx - 90, p["y"] + 60, cx + 90, p["y"] + 270], fill=(150, 150, 150))                       # the cut-out person, as a plain shape
    d.rounded_rectangle([cx - 360, p["y"] + 230, cx + 420, p["y"] + p["h"]], radius=60, fill=(150, 150, 150))
    d.rounded_rectangle([cx - 300, p["y"] + 420, cx + 330, p["y"] + 500], radius=16, fill=(40, 40, 40))  # the caption chip
    d.text((cx - 270, p["y"] + 445), "caption chip", fill=(255, 255, 255))
    spec = dict(A_WATERMARK, **({"zones": ws.split_zones(geo)} if zones else {}))
    art = wm_mod.build(spec, fr, (fr.W, fr.H), True, None)
    im.alpha_composite(art.layer, (art.pos[0], art.pos[1]))
    return im.convert("RGB")


def main(pics_dir: str, out: str) -> None:
    os.makedirs(out, exist_ok=True)
    fx = R12.load()
    ids = [b["id"] for b in fx["plan"]["beats"]]
    opening, empires = ids[0], ids[3]
    tl = R12.timeline(copy.deepcopy(fx["plan"]), fx)
    r = Renderer(tl, image_loader=S2.loader(pics_dir), clip_loader=lambda k: None)
    sa = {s["id"]: s for s in tl["scenes"]}
    S2.save(r.frame_at(sa[opening]["start"] + 2.0), out, "opening_strap_after_saved_plan.jpg")
    S2.save(r.frame_at(sa[empires]["start"] + 1.5), out, "empires_one_labelled_picture_after_saved_plan.jpg")
    S2.save(split_still(False), out, "watermark_split_right_before.jpg")
    S2.save(split_still(True), out, "watermark_split_right_after.jpg")
    print(R12.stats(tl)["straps"])


if __name__ == "__main__":
    main(*sys.argv[1:3])
