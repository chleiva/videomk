"""R464 (docs/QA_DEFECTS4_R464.md): before / after stills of the R457 live Apollo 11 QA video, rendered locally by the engine's own renderer from the offline replay (scripts/qa_replay_r464.py).
No network, no model, no render service: USD 0.

"Before" is a frame of the saved live video. "After" is this code's timeline drawn with the pictures the live run stored (the seven files of the run, read from a local folder); a picture nobody downloaded (a
spare the stand-in reviewer named) is a grey card that says so.

Run: python backend/scripts/qa_defects_stills_r464.py <folder of the run's stored pictures> <saved video> <out dir>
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

import qa_replay_r464 as R4  # noqa: E402
from engine import qa_defects_r464 as q64  # noqa: E402
from engine.renderer import Renderer  # noqa: E402


def card(title: str) -> Image.Image:
    im = Image.new("RGB", (1920, 1080), (70, 76, 88))
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 1880, 1040], outline=(150, 156, 168), width=6)
    for k, line in enumerate(("PLACEHOLDER (offline replay)", "this file was never downloaded:", title[:60])):
        d.text((120, 380 + 90 * k), line, fill=(235, 238, 243), font_size=64 if k != 1 else 48)
    return im


def loader(fx, plan, pics_dir):
    """asset key -> picture: the live run's stored file of the same candidate, else a card."""
    stored = {}
    for b in fx["plan"]["beats"]:
        m = b.get("media") or {}
        for e in [m] + list(m.get("gallery") or []):
            if e.get("asset"):
                stored[str(e.get("chosen") or "")] = os.path.join(pics_dir, os.path.basename(e["asset"]))
    chosen = {}
    for b in plan["beats"]:
        m = b.get("media") or {}
        for e in [m, m.get("spare") or {}] + list(m.get("gallery") or []):
            if e.get("asset"):
                chosen[e["asset"]] = str(e.get("chosen") or "")
    cache = {}

    def load(key):
        if key not in cache:
            f = stored.get(chosen.get(key, ""))
            cache[key] = Image.open(f).convert("RGB") if f and os.path.exists(f) else card(chosen.get(key, "?").split(":", 1)[-1])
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


def save(im: Image.Image, out: str, name: str, crop=None) -> None:
    if crop:
        im = im.crop(crop)
    elif im.height > 360:
        im = im.resize((960, 540))
    im.save(os.path.join(out, name), "JPEG", quality=78)
    print(name, im.size)


CREDIT_BOX = (1060, 0, 1920, 90)   # the credit line of a 1920 x 1080 frame, top right


def main(pics_dir: str, video: str, out: str) -> None:
    os.makedirs(out, exist_ok=True)
    fx = R4.load()
    s1, launch, gallery, lm, eagle, moon, dates, splash, kennedy = [b["id"] for b in fx["plan"]["beats"]]
    at = {s["id"]: s for s in fx["timeline"]["scenes"]}
    # before: the live video itself
    save(grab(video, at[moon]["start"] + 3.0), out, "moon_before_live.jpg")
    save(strip([grab(video, at[gallery]["start"] + c + 1.0) for c in at[gallery]["props"]["cuts"]]), out, "gallery_before_live.jpg")
    save(grab(video, at[lm]["start"] + 4.5), out, "lunar_module_before_live.jpg")
    save(grab(video, at[splash]["start"] + 4.0), out, "credit_before_live.jpg", CREDIT_BOX)
    save(grab(video, at[s1]["start"] + 3.0), out, "opening_before_live.jpg")

    # after A: the SAVED plan (the pictures the live run chose) through this code's timeline; the credit as the beat step now writes it
    plan_a = copy.deepcopy(fx["plan"])
    for b in plan_a["beats"]:
        m = b.get("media") or {}
        if m.get("credit") and m.get("ledger"):
            m["credit"] = q64.credit_line(m["ledger"].get("creator"), m["ledger"].get("license"))
    tl_a = R4.timeline(plan_a, fx)
    ra = Renderer(tl_a, image_loader=loader(fx, plan_a, pics_dir), clip_loader=lambda k: None)
    sa = {s["id"]: s for s in tl_a["scenes"]}
    save(ra.frame_at(sa[moon]["start"] + 3.0), out, "moon_after_saved_plan_label_only.jpg")
    save(ra.frame_at(sa[gallery]["start"] + 3.0), out, "gallery_after_saved_plan.jpg")
    save(ra.frame_at(sa[lm]["start"] + 4.5), out, "lunar_module_after_saved_plan.jpg")
    save(ra.frame_at(sa[splash]["start"] + 4.0), out, "credit_after.jpg", CREDIT_BOX)
    print("saved plan", R4.stats(tl_a))

    # after B: this code's beat step on the saved pools, the reviewer also naming a second picture: the opening number over a spare, the Moon walk on a spare (the strip is refused)
    plan_b = R4.Beats(fx, also=True).run()
    tl_b = R4.timeline(plan_b, fx)
    rb = Renderer(tl_b, image_loader=loader(fx, plan_b, pics_dir), clip_loader=lambda k: None)
    sb = {s["id"]: s for s in tl_b["scenes"]}
    save(rb.frame_at(sb[s1]["start"] + 3.0), out, "opening_after_spare_placeholder.jpg")
    save(rb.frame_at(sb[moon]["start"] + 3.0), out, "moon_after_spare_placeholder.jpg")
    print("spares", R4.stats(tl_b))


if __name__ == "__main__":
    main(*sys.argv[1:4])
