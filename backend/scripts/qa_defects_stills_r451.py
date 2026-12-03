"""R451 (docs/QA_DEFECTS3_R451.md): before / after stills of scenes 1, 3 and 5 of the R449 live Apollo 11 QA video, rendered locally by the engine's own renderer from the offline replay (scripts/qa_replay_r451.py).
No network, no model, no render service: USD 0.

The pictures: the run's photographs live in the QA bucket and were not fetched (offline work), so each one is a FRAME OF THE SAVED VIDEO in which it is on screen (the credit line of that frame painted out), e.g.

    ffmpeg -ss 0.30 -i original.mp4 -frames:v 1 f_0.30.jpg      (crew portrait; 9.0 Saturn V, 22.5 lunar module, 36.5 Aldrin, 48.0 recovery)

Two files this code picks for the gallery were never downloaded by anyone (the live run chose the crew portrait instead): they are drawn as grey cards that say so, with the file's own title.

Run: python backend/scripts/qa_defects_stills_r451.py <frames dir> <saved video> <out dir>
"""
import copy
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from PIL import Image, ImageDraw  # noqa: E402

import qa_replay_r451 as R  # noqa: E402
from engine.renderer import Renderer  # noqa: E402

FRAMES = {"wikimedia:Apollo 11 Crew.jpg": "f_0.30.jpg", "wikimedia:Saturn V 9.jpg": "f_9.0.jpg", "wikimedia:Final checkout of Apollo 11 Lunar Module (48275159806).jpg": "f_22.5.jpg",
          "unsplash:UeSpvB0Qo88": "f_36.5.jpg", "nasa:6900604": "f_48.0.jpg"}
S1, S3, S5 = "b7ef514a", "f94fe563", "00617937"


def clean(im: Image.Image) -> Image.Image:
    """The credit line of the video frame (top right) painted out with the strip under it, so the still does not show two credits."""
    im = im.convert("RGB").copy()
    w, h = im.size
    box = (int(w * 0.55), 0, w, int(h * 0.045))
    strip = im.crop((box[0], box[3], box[2], box[3] + (box[3] - box[1]))).transpose(Image.FLIP_TOP_BOTTOM)
    im.paste(strip, box[:2])
    return im


def card(title: str) -> Image.Image:
    im = Image.new("RGB", (1920, 1080), (70, 76, 88))
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 1880, 1040], outline=(150, 156, 168), width=6)
    for k, line in enumerate(("PLACEHOLDER (offline replay)", "this file was never downloaded:", title)):
        d.text((120, 380 + 90 * k), line, fill=(235, 238, 243), font_size=64 if k != 1 else 48)
    return im


def loader(plan, frames_dir):
    by_asset = {}
    for b in plan["beats"]:
        m = b.get("media") or {}
        for e in [m] + list(m.get("gallery") or []):
            if e.get("asset"):
                by_asset[e["asset"]] = str(e.get("chosen") or "")
    cache = {}

    def load(key):
        chosen = by_asset.get(key, "")
        if key not in cache:
            f = FRAMES.get(chosen)
            cache[key] = clean(Image.open(os.path.join(frames_dir, f))) if f else card(chosen.split(":", 1)[-1])
        return cache[key]
    return load


def grab(video: str, t: float) -> Image.Image:
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "f.jpg")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", "-q:v", "2", out], check=True)
        return Image.open(out).convert("RGB")


def strip(frames):
    w, h = 640, 360
    im = Image.new("RGB", (w * len(frames), h), (0, 0, 0))
    for i, f in enumerate(frames):
        im.paste(f.resize((w, h)), (i * w, 0))
    return im


def save(im: Image.Image, out: str, name: str) -> None:
    im = im if im.width <= 1920 and im.height <= 360 else im.resize((1280, 720)) if im.height > 360 else im
    im.save(os.path.join(out, name), "JPEG", quality=82)
    print(name, im.size)


def main(frames_dir: str, video: str, out: str) -> None:
    os.makedirs(out, exist_ok=True)
    fx = R.load()
    live = fx["timeline"]
    at = {s["id"]: s for s in live["scenes"]}
    # before: the live video itself
    save(grab(video, at[S1]["start"] + 3.0), out, "scene1_before_live.jpg")
    save(strip([grab(video, at[S3]["start"] + c + 0.9) for c in at[S3]["props"]["cuts"]]), out, "scene3_before_live.jpg")
    save(grab(video, at[S5]["start"] + 3.0), out, "scene5_before_live.jpg")

    # after A: the SAVED plan (the pictures the live run chose) through this code's timeline
    plan_a = copy.deepcopy(fx["plan"])
    tl_a = R.timeline(plan_a, fx)
    # after B: this code's beat step on the saved pools (stand-in reviewer), then its timeline
    plan_b = R.Beats(fx).run()
    tl_b = R.timeline(plan_b, fx)
    # N2 demo: the live verdict on the opening picture kept (only an illustration), the gallery from this code's beat step: the notice and the number
    plan_c = copy.deepcopy(plan_b)
    plan_c["beats"][0]["media"]["pic_kind"] = "illustrative"
    tl_c = R.timeline(plan_c, fx)

    for tag, plan, tl in (("after_saved_plan", plan_a, tl_a), ("after_new_beat_step", plan_b, tl_b), ("after_illustrative_kept", plan_c, tl_c)):
        r = Renderer(tl, image_loader=loader(plan, frames_dir), clip_loader=lambda k: None)
        sc = {s["id"]: s for s in tl["scenes"]}
        save(r.frame_at(sc[S1]["start"] + 3.0), out, f"scene1_{tag}.jpg")
        if tag != "after_illustrative_kept":
            cuts = sc[S3]["props"].get("cuts") or [0.0]
            frames = [r.frame_at(sc[S3]["start"] + c + 0.9) for c in cuts]
            save(strip(frames) if len(frames) > 1 else frames[0], out, f"scene3_{tag}.jpg")
            save(r.frame_at(sc[S5]["start"] + 3.0), out, f"scene5_{tag}.jpg")
        print(tag, R.stats(tl))


if __name__ == "__main__":
    main(*sys.argv[1:4])
