"""R487 (docs/QA_DEFECTS5_R487.md): before / after stills of the R464 live Apollo 11 QA video, rendered locally by the engine's own renderer from the offline replay (scripts/qa_replay_r487.py).
No network, no model, no render service: USD 0.

"Before" is a frame of the saved live video. "After" is this code's timeline of the SAVED plan drawn with the pictures the live run stored. In the last two stills the reviewer stand-in also names second
pictures: a spare nobody downloaded is a grey card that says so.

Run: python backend/scripts/qa_defects_stills_r487.py <folder of the run's stored pictures> <saved video> <out dir>
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

import qa_defects_stills_r464 as S4  # noqa: E402
import qa_replay_r487 as R7  # noqa: E402
from engine.renderer import Renderer  # noqa: E402


def save(im, out: str, name: str) -> None:
    im = im.resize((768, 432))
    im.save(os.path.join(out, name), "JPEG", quality=72)
    print(name, im.size, os.path.getsize(os.path.join(out, name)))


def main(pics_dir: str, video: str, out: str) -> None:
    os.makedirs(out, exist_ok=True)
    fx = R7.load()
    s1, launch, s3, crew, lm, quote, moon, home, kennedy = [b["id"] for b in fx["plan"]["beats"]]
    at = {s["id"]: s for s in fx["timeline"]["scenes"]}
    for name, sid, dt in (("launch", launch, 3.0), ("lunar_module", lm, 4.5), ("moon_walk", moon, 3.0), ("kennedy", kennedy, 3.0), ("opening", s1, 4.0)):
        save(S4.grab(video, at[sid]["start"] + dt), out, f"{name}_before_live.jpg")

    plan_a = copy.deepcopy(fx["plan"])
    tl_a = R7.timeline(plan_a, fx)
    ra = Renderer(tl_a, image_loader=S4.loader(fx, plan_a, pics_dir), clip_loader=lambda k: None)
    sa = {s["id"]: s for s in tl_a["scenes"]}
    for name, sid, dt in (("launch", launch, 3.0), ("lunar_module", lm, 4.5), ("moon_walk", moon, 3.0), ("kennedy", kennedy, 3.0)):
        save(ra.frame_at(sa[sid]["start"] + dt), out, f"{name}_after_saved_plan.jpg")
    print("saved plan", R7.stats(tl_a))

    plan_b = R7.Beats(fx, also=True).run()
    tl_b = R7.timeline(plan_b, fx)
    rb = Renderer(tl_b, image_loader=S4.loader(fx, plan_b, pics_dir), clip_loader=lambda k: None)
    sb = {s["id"]: s for s in tl_b["scenes"]}
    save(rb.frame_at(sb[s1]["start"] + 4.0), out, "opening_after_spare_placeholder.jpg")
    save(rb.frame_at(sb[moon]["start"] + 3.0), out, "moon_walk_after_spare_placeholder.jpg")
    print("spares", R7.stats(tl_b))


if __name__ == "__main__":
    main(*sys.argv[1:4])
