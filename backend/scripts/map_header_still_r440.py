"""R440 (D9, D12): a still of the Silk Road map scene of the saved R438 video, rebuilt by the code of this branch: the chapter header at the top right (clear of the map's own title chip) and the caption chip planned from
the map under it. Offline: the map is drawn from the bundled geodata, no picture, no network, USD 0. Run: python backend/scripts/map_header_still_r440.py [out.png] [knobs_off]"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from PIL import Image  # noqa: E402

from common import ai_knobs  # noqa: E402
from engine import timeline as T  # noqa: E402
from engine.renderer import Renderer  # noqa: E402


def main(out: str = "map_header_r440.png", off: bool = False) -> None:
    d = json.load(open(os.path.join(HERE, "..", "tests", "fixtures", "qa_r438", "silkroad_r438.json")))
    plan = copy.deepcopy(d["plan"])
    if off:
        plan["ai"] = {k: v for k, v in plan["ai"].items() if k not in ("sourcing_v2_on", "text_contrast_on")}
    ai_knobs.set(plan["ai"])
    tl = T.build_timeline(plan, T.beat_info_from_plan(plan), video_id="replay", width=1920, height=1080)
    pic = Image.new("RGB", (1920, 1080), (90, 120, 150))
    r = Renderer(tl, image_loader=lambda k: pic, clip_loader=lambda k: None)
    sc = next(s for s in tl["scenes"] if s["id"] == "0050dd4a")
    t = sc["start"] + 1.4
    r.frame_at(t).save(out)
    print("wrote", out, "at", round(t, 1), "s of the map scene", sc["id"])


if __name__ == "__main__":
    main(*(sys.argv[1:2] or ["map_header_r440.png"]), off="knobs_off" in sys.argv)
