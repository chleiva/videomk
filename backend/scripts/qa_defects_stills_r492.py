"""R492 (docs/QA_DEFECTS6_R492.md): before / after stills of the R490 live Silk Road QA video, rendered locally by the engine's own renderer from the offline replay (scripts/qa_replay_r492.py).
No network, no model, no render service: USD 0.

"Before" is a frame of the saved live video. "After" is this code's timeline of the SAVED plan drawn with the pictures the live run stored. The last still is the LIVE timeline (the Colosseum spare under
the number, which this code no longer shows) drawn by this code, only to show the band behind a number in the lower band.

Run: python backend/scripts/qa_defects_stills_r492.py <folder of the run's stored pictures> <saved video> <out dir>
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from PIL import Image  # noqa: E402

import qa_defects_stills_r464 as S4  # noqa: E402
import qa_replay_r492 as R9  # noqa: E402
from engine.renderer import Renderer  # noqa: E402


def save(im, out: str, name: str) -> None:
    im = im.resize((768, 432))
    im.save(os.path.join(out, name), "JPEG", quality=72)
    print(name, im.size, os.path.getsize(os.path.join(out, name)))


def loader(pics_dir: str):
    cache = {}

    def load(key):
        if key not in cache:
            f = os.path.join(pics_dir, os.path.basename(str(key)))
            cache[key] = Image.open(f).convert("RGB") if os.path.exists(f) else S4.card(os.path.basename(str(key)))
        return cache[key]
    return load


def main(pics_dir: str, video: str, out: str) -> None:
    os.makedirs(out, exist_ok=True)
    fx = R9.load()
    opening, xian, route, empires, camels, venice, dhow, sea, close = [b["id"] for b in fx["plan"]["beats"]]
    shots = (("opening", opening, 4.0), ("route_map_first_second", route, 1.25), ("gallery_first", empires, 1.2), ("gallery_second", empires, 5.2), ("clip_strap", camels, 3.0), ("sea_map", sea, 6.0))
    at = {s["id"]: s for s in fx["timeline"]["scenes"]}
    for name, sid, dt in shots:
        save(S4.grab(video, at[sid]["start"] + dt), out, f"{name}_before_live.jpg")
    plan = copy.deepcopy(fx["plan"])
    tl = R9.timeline(plan, fx)
    r = Renderer(tl, image_loader=loader(pics_dir), clip_loader=lambda k: None)
    sa = {s["id"]: s for s in tl["scenes"]}
    for name, sid, dt in shots:
        if name != "clip_strap":   # the clip itself is not drawn offline; its strap is in the replay numbers
            save(r.frame_at(sa[sid]["start"] + dt), out, f"{name}_after_saved_plan.jpg")
    live = Renderer(copy.deepcopy(fx["timeline"]), image_loader=loader(pics_dir), clip_loader=lambda k: None)
    save(live.frame_at(at[opening]["start"] + 4.0), out, "number_band_after_live_timeline.jpg")
    print(R9.stats(tl))


if __name__ == "__main__":
    main(*sys.argv[1:4])
