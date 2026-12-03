#!/usr/bin/env python3
"""R428: a 30 second demo, local, ffmpeg + PIL only, invented content, no real people, USD 0.

  demo_video.py ASSET_DIR OUT_DIR [--showcase]

The sound goes through the REAL engine path (`pipeline.make_audio` with a timeline that carries the `sfx_library` block), so what the owner hears is what a video would get with the knob on: the sparse policy, the level, the ducking.
The narration is the macOS `say` voice (local, free) reading invented sentences, so the ducking can be heard. `--showcase` lifts the restraint (one effect every 3 s, every kind) FOR LISTENING ONLY: it is not how a video plays.
"""
import os
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lambdas"))
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from engine import audio, pipeline  # noqa: E402
from engine import sfx_library as S  # noqa: E402

W, H = 1280, 720
SCENES = [   # (type, seconds, headline, lines, narration)
    ("title", 6, "A day by the harbour", ["a short invented story"], "This is a short story about a day by the harbour."),
    ("bullets", 6, "Three things to notice", ["boats come in at dawn", "the market opens at seven", "the light changes by noon"], "There are three things to notice. Boats come in at dawn, the market opens at seven, and the light changes by noon."),
    ("counter", 6, "412 boats", ["registered in the harbour"], "Altogether four hundred and twelve boats are registered here."),
    ("map", 6, "Where it is", ["a small bay, north coast"], "The harbour sits in a small bay on the north coast."),
    ("image", 6, "Evening", ["the last boat returns"], "By evening the last boat has returned."),
]


def font(sz):
    for p in ("/System/Library/Fonts/Helvetica.ttc", "/Library/Fonts/Arial.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, sz)
    return ImageFont.load_default()


def frame(kind, head, lines, path):
    bg = {"title": (36, 52, 71), "bullets": (245, 242, 235), "counter": (30, 60, 60), "map": (214, 226, 214), "image": (196, 150, 110)}[kind]
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    ink = (255, 255, 255) if kind in ("title", "counter") else (30, 30, 30)
    if kind == "map":
        d.ellipse((380, 160, 900, 560), fill=(170, 200, 170), outline=(90, 120, 90), width=4)
        d.ellipse((620, 330, 650, 360), fill=(200, 60, 50))
    if kind == "image":
        for i in range(0, H, 6):
            c = (196 - i // 12, 150 - i // 14, 110 + i // 10)
            d.rectangle((0, i, W, i + 6), fill=tuple(max(0, min(255, v)) for v in c))
        ink = (255, 255, 255)
    d.text((80, 220 if kind != "bullets" else 120), head, font=font(84), fill=ink)
    for i, line in enumerate(lines):
        d.text((84, 360 + i * 70 if kind != "bullets" else 270 + i * 80), ("- " if kind == "bullets" else "") + line, font=font(48), fill=ink)
    im.save(path)


def say(text, out_wav):
    aiff = out_wav + ".aiff"
    subprocess.run(["say", "-v", "Samantha", "-r", "165", "-o", aiff, text], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", aiff, "-ac", "1", "-ar", str(audio.SR), out_wav], check=True)
    os.remove(aiff)
    return audio.read_wav(out_wav)[0]


def main() -> None:
    asset, out = sys.argv[1], sys.argv[2]
    showcase = "--showcase" in sys.argv
    S.ASSET_DIR = asset
    S.reset()
    os.makedirs(out, exist_ok=True)
    tl_scenes, beats, t = [], [], 0.0
    with tempfile.TemporaryDirectory() as tmp:
        lst = []
        for i, (kind, secs, head, lines, text) in enumerate(SCENES):
            png = os.path.join(tmp, f"s{i}.png")
            frame(kind, head, lines, png)
            lst.append((png, secs))
            s = say(text, os.path.join(tmp, f"n{i}.wav"))
            beats.append(s[: int(secs * audio.SR) - 1])
            tl_scenes.append({"type": kind, "start": t, "duration": float(secs), "narration_offset": 0.4})
            t += secs
        dur = t
        if showcase:   # lift the restraint for listening only
            orig = S.sfx_policy

            def loose(*a, **k):
                p = orig("social")
                return {**p, "spacing_s": 3.0, "min_gap_s": 2.0}
            S.sfx_policy = loose
        tl = {"duration": dur, "scenes": tl_scenes, "mode": "calm", "sfx_library": {"style": "social", "plan_id": "demo-showcase" if showcase else "demo", "reduced_motion": False, "effects_off": False}}
        m4a = os.path.join(tmp, "a.m4a")
        pipeline.make_audio(tl, beats, m4a)
        cat = os.path.join(tmp, "list.txt")
        with open(cat, "w") as f:
            for png, secs in lst:
                f.write(f"file '{png}'\nduration {secs}\n")
            f.write(f"file '{lst[-1][0]}'\n")
        mp4 = os.path.join(out, "demo_showcase.mp4" if showcase else "demo.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", cat, "-i", m4a, "-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", "-c:a", "aac", "-b:a", "96k", "-t", str(dur), "-movflags", "+faststart", mp4], check=True)
        print("demo", mp4, os.path.getsize(mp4))


if __name__ == "__main__":
    main()
