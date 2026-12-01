#!/usr/bin/env python3
"""R324 slice 0: before/after stills, side-by-side clips, a GIF and a contact sheet of the sketchboard look variants (engine/whiteboard/look.py).
No model, no AWS: the drawing packages are read from WHITEBOARD_DIR (default /tmp/whiteboard, the local cache). Invented neutral content only.

  python backend/scripts/sketchboard_look_stills.py OUT_DIR [--no-clips]
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))
os.environ.setdefault("WHITEBOARD_DIR", "/tmp/whiteboard")

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from tests.element_utils import render  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine.whiteboard import look  # noqa: E402

EL = ELEMENTS["whiteboard"]
ASPECTS = ("16:9", "9:16", "1:1", "4:5")
VARIANTS = ("classic", "studio", "night")
DUR = 9.0
BOARDS = {
    "tides": [{"id": "t", "write": "How tides work", "zone": "top", "size": "l", "say": "tides"}, {"id": "moon", "draw": "moon", "zone": "left", "say": "moon"},
              {"id": "earth", "draw": "earth_globe", "zone": "centre", "say": "earth"}, {"id": "sea", "draw": "sea_waves", "zone": "right", "say": "sea"},
              {"id": "a", "connect": "arrow", "from": "moon", "to": "earth", "color": "blue"}, {"id": "l", "write": "gravity pulls", "near": "earth", "side": "below", "ink": "blue", "say": "pulls"},
              {"id": "h", "write": "high tide", "near": "sea", "side": "below", "ink": "orange", "say": "high"}, {"id": "u", "mark": "underline", "on": "t", "color": "red"},
              {"id": "c", "mark": "circle", "on": "h", "color": "red"}],
    "interest": [{"id": "t", "write": "Compound interest", "zone": "top", "size": "l", "say": "interest"}, {"id": "pig", "draw": "piggy_bank", "zone": "left", "say": "save"},
                 {"id": "ch", "chart": "bars", "values": [100, 110, 121, 133, 146], "labels": ["1", "2", "3", "4", "5"], "zone": "centre", "color": "green", "say": "grows"},
                 {"id": "coins", "draw": "coin_stack", "zone": "right", "say": "more"}, {"id": "a", "connect": "arrow", "from": "pig", "to": "ch", "color": "blue"},
                 {"id": "l", "write": "interest on interest", "zone": "bottom", "ink": "red", "say": "again"}, {"id": "hl", "mark": "highlight", "on": "l", "color": "yellow"}],
}


def props(name):
    p = EL.sanitize({"items": BOARDS[name]})
    n = len(EL.anchors(p))
    p["cues"] = [0.9 + (DUR - 3.0) * k / max(1, n - 1) for k in range(n)]
    return p


def frame(p, aspect, lt, variant):
    return look.apply(render("whiteboard", p, lt, DUR, theme="paper", aspect=aspect), variant)


def label(im, text, dark=False):
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", max(16, im.height // 34))
    except Exception:  # noqa: BLE001
        f = ImageFont.load_default()
    d.text((14, 10), text, fill=(235, 235, 235) if dark else (90, 90, 90), font=f)
    return im


def fit(im, h):
    return im.resize((max(2, int(round(im.width * h / im.height)) // 2 * 2), h), Image.LANCZOS)


def side(ims, h, names):
    parts = [label(fit(im, h), n, dark=(n == "night")) for im, n in zip(ims, names)]
    out = Image.new("RGB", (sum(p.width for p in parts) + 8 * (len(parts) - 1), h), (40, 40, 40))
    x = 0
    for p in parts:
        out.paste(p, (x, 0))
        x += p.width + 8
    return out


def clip(path, p, aspect, right, h, gif=None, seconds=7.0, fps=30):
    first = side([frame(p, aspect, 0.0, v) for v in ("classic", right)], h, ("classic", right))
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{first.width}x{first.height}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", path]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    gifs = []
    t0 = time.perf_counter()
    for k in range(int(seconds * fps)):
        im = side([frame(p, aspect, k / fps, v) for v in ("classic", right)], h, ("classic", right))
        ff.stdin.write(im.tobytes())
        if gif and k % 3 == 0:
            gifs.append(fit(im, 300).quantize(96, method=Image.MEDIANCUT, dither=Image.NONE))
    ff.stdin.close()
    ff.wait()
    if gif:
        gifs[0].save(gif, save_all=True, append_images=gifs[1:], duration=100, loop=0, optimize=True)
    print(f"{os.path.basename(path)} {time.perf_counter() - t0:.0f}s")


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    sheet = []
    for name in BOARDS:
        p = props(name)
        for aspect in ASPECTS:
            a = aspect.replace(":", "x")
            base = render("whiteboard", p, DUR - 0.5, DUR, theme="paper", aspect=aspect)
            ims = [look.apply(base, v) for v in VARIANTS]
            for v, im in zip(VARIANTS, ims):
                im.save(os.path.join(out, f"still_{name}_{a}_{v}.jpg"), quality=88, optimize=True)
            row = side(ims, 720 if aspect == "16:9" else 900, VARIANTS)
            row.save(os.path.join(out, f"compare_{name}_{a}.jpg"), quality=86, optimize=True)
            mid = side([look.apply(render("whiteboard", p, DUR * 0.45, DUR, theme="paper", aspect=aspect), v) for v in VARIANTS], 720 if aspect == "16:9" else 900, VARIANTS)
            mid.save(os.path.join(out, f"compare_{name}_{a}_drawing.jpg"), quality=86, optimize=True)
            sheet.append(fit(row, 360))
    W = max(s.width for s in sheet)
    cs = Image.new("RGB", (W * 2 + 12, (360 + 12) * ((len(sheet) + 1) // 2)), (40, 40, 40))
    for i, s in enumerate(sheet):
        cs.paste(s, ((i % 2) * (W + 12), (i // 2) * 372))
    cs.save(os.path.join(out, "contact_sheet.jpg"), quality=85, optimize=True)
    x = base.crop((0, 0, 600, 400))
    side([look.apply(base, v).crop((base.width // 2 - 300, base.height // 2 - 200, base.width // 2 + 300, base.height // 2 + 200)) for v in VARIANTS], 400, VARIANTS).save(os.path.join(out, "crop100_centre.jpg"), quality=92)
    del x
    if "--no-clips" not in sys.argv:
        clip(os.path.join(out, "clip_tides_16x9_classic_vs_studio.mp4"), props("tides"), "16:9", "studio", 540, gif=os.path.join(out, "clip_tides_16x9_classic_vs_studio.gif"))
        clip(os.path.join(out, "clip_interest_9x16_classic_vs_night.mp4"), props("interest"), "9:16", "night", 960)
        clip(os.path.join(out, "clip_tides_9x16_classic_vs_studio.mp4"), props("tides"), "9:16", "studio", 960)


if __name__ == "__main__":
    main()
