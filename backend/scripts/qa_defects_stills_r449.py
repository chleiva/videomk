"""R449: stills of the R448 Apollo 11 timeline rebuilt by the code of this branch (offline: invented pictures, no network, USD 0): the chapter header on the flow scene (drawn at the chapter's first scene, top right), a repaired
scene (a title scene made a picture scene, its words and the notice as lower third), the gallery's notice, and the two lower thirds that were cut mid-phrase. Run: python backend/scripts/qa_defects_stills_r449.py [outdir]"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from PIL import Image, ImageDraw  # noqa: E402

from common import ai_knobs  # noqa: E402
from engine import timeline as T  # noqa: E402
from engine.renderer import Renderer  # noqa: E402

FIX = os.path.join(HERE, "..", "tests", "fixtures", "qa_r448", "apollo_r448.json")


def picture(seed: int) -> Image.Image:
    im = Image.new("RGB", (1920, 1080), (60 + 30 * seed, 90, 130 - 20 * seed))
    d = ImageDraw.Draw(im)
    for i in range(0, 1920, 120):
        d.line([(i, 0), (1920 - i, 1080)], fill=(120, 140 + 10 * seed, 160), width=6)
    d.ellipse([760, 340, 1160, 740], fill=(200, 200, 190))
    return im


def build(knobs_off: bool = False, plan_edit=None):
    plan = copy.deepcopy(json.load(open(FIX))["plan"])
    if knobs_off:
        plan["ai"] = {k: False for k in plan["ai"]}
    if plan_edit:
        plan_edit(plan)
    ai_knobs.set(plan["ai"])
    return T.build_timeline(plan, T.beat_info_from_plan(plan), video_id="replay", width=1920, height=1080, min_seconds=60.0, fit_seconds=60.0)


def main(out: str = ".") -> None:
    os.makedirs(out, exist_ok=True)
    for tag, off in (("after", False), ("before", True)):
        tl = build(off)
        r = Renderer(tl, image_loader=lambda k: picture(len(k) % 3), clip_loader=lambda k: None)
        for sid, name in (("a43e9a04", "flow_chapter"), ("0bf1380a", "repaired_scene"), ("044e688c", "gallery"), ("6b7eb792", "lower_third_aldrin"), ("f8b1bca0", "lower_third_columbia")):
            sc = next(s for s in tl["scenes"] if s["id"] == sid)
            r.frame_at(sc["start"] + 1.8).save(os.path.join(out, f"{name}_{tag}.png"))
            print(tag, name, sc["type"], round(sc["start"] + 1.8, 1))


if __name__ == "__main__":
    main(*(sys.argv[1:2] or ["."]))
