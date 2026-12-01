#!/usr/bin/env python3
"""R325 proof: the three sketchboard looks (paper, night, neon) as stills and short local clips, invented content only. No model, no AWS (drawings from WHITEBOARD_DIR, default /tmp/whiteboard).

  python backend/scripts/neon_look_stills.py OUT_DIR [--no-clips]

Writes OUT_DIR/contact_sheet.png (plain whiteboard 16:9 and 9:16, split layout 16:9 with a vertical-pattern panel, three looks), one still per look and case, and OUT_DIR/<look>_split.mp4 (7 s)
with the render time per second of video of the board frames (and of the same frames without the glow).
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))
os.environ.setdefault("WHITEBOARD_DIR", "/tmp/whiteboard")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from tests.element_utils import render  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine import recording_split as rs  # noqa: E402

EL = ELEMENTS["whiteboard"]
LOOKS = ("paper", "night", "neon")
DUR = 7.0
BOARD = [{"id": "t", "write": "How a balloon rises", "zone": "top", "size": "l", "say": "balloon"}, {"id": "k", "draw": "balloon", "zone": "left", "say": "balloon"},
         {"id": "w", "draw": "wind", "zone": "centre", "say": "wind"}, {"id": "s", "draw": "sun", "zone": "right", "say": "sun"},
         {"id": "a", "connect": "arrow", "from": "w", "to": "k", "color": "blue"}, {"id": "l", "write": "air lifts it", "near": "k", "side": "below", "ink": "blue", "say": "lifts"},
         {"id": "h", "write": "warm air rises", "near": "s", "side": "below", "ink": "orange", "say": "warm"}, {"id": "u", "mark": "underline", "on": "t", "color": "red"},
         {"id": "c", "mark": "circle", "on": "h", "color": "red"}]
BOARD2 = [{"id": "t", "write": "Saving a little", "zone": "top", "size": "l", "say": "saving"}, {"id": "pig", "draw": "piggy_bank", "zone": "left", "say": "save"},
          {"id": "ch", "chart": "bars", "values": [100, 110, 121, 133, 146], "labels": ["1", "2", "3", "4", "5"], "zone": "centre", "color": "green", "say": "grows"},
          {"id": "coins", "draw": "coin_stack", "zone": "right", "say": "more"}, {"id": "a", "connect": "arrow", "from": "pig", "to": "ch", "color": "blue"},
          {"id": "l", "write": "it grows on itself", "zone": "bottom", "ink": "red", "say": "again"}, {"id": "hl", "mark": "highlight", "on": "l", "color": "yellow"}]


def props(items, look):
    p = EL.sanitize({"items": items, **({"look": look} if look != "paper" else {})})
    n = len(EL.anchors(p))
    p["cues"] = [0.9 + (DUR - 3.0) * k / max(1, n - 1) for k in range(n)]
    return p


def plain(look, aspect, t=DUR - 0.5):
    return render("whiteboard", props(BOARD, look), t, DUR, theme="paper", aspect=aspect)


def pattern_panel(w, h, phase=0.0):
    """A vertical-pattern stand-in for the person's video: vertical stripes with a slow moving bar (a rounded rectangle, as the panel is until the cut-out lands)."""
    x = np.arange(w)[None, :, None]
    base = np.where(((x // 18) % 2) == 0, 60, 120).astype(np.float32) * np.ones((h, 1, 3), np.float32)
    base[..., 0] *= 1.0
    base[..., 2] += 70
    bar = int((phase * w * 0.5) % w)
    base[:, max(0, bar - 14):bar + 14, :] = (240, 200, 90)
    return np.clip(base, 0, 255).astype(np.uint8)


def split_ct(look, aspect=9.0 / 16.0, items_list=(BOARD, BOARD2)):
    geo = rs.geometry("left", False, look, aspect)
    bds = []
    for i, items in enumerate(items_list):
        bds.append({"t0": i * DUR / len(items_list), "t1": (i + 1) * DUR / len(items_list), "props": props(items, "paper")})
    return {"split": {"geo": geo, "headline": "How things work", "boards": bds, "panels": {}}, "fps": 30, "t0": 0.0}, geo


def with_panel(buf, geo, size, phase):
    W, H = size
    s = W / float(rs.W_D)
    px, py, pw, ph = rs.Region.of(geo["panel"]).scaled(s)
    pic = Image.fromarray(pattern_panel(pw, ph, phase))
    m = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, pw - 1, ph - 1], radius=max(2, int(rs.CORNER * s)), fill=255)
    im = Image.fromarray(buf)
    im.paste(pic, (px, py), m)
    return im


def split_frames(look, size, f0, f1):
    ct, geo = split_ct(look)
    t0 = time.perf_counter()
    frames = list(rs.layer_frames(ct, size, f0, f1, draft=False))
    return [np.frombuffer(b, np.uint8).reshape(size[1], size[0], 3) for b in frames], geo, time.perf_counter() - t0


def label(im, text, dark):
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", max(14, im.height // 30))
    except Exception:  # noqa: BLE001
        f = ImageFont.load_default()
    d.text((12, 8), text, fill=(235, 235, 235) if dark else (70, 70, 70), font=f)
    return im


def fit(im, h):
    return im.resize((int(round(im.width * h / im.height)), h), Image.LANCZOS)


def main():
    out = sys.argv[1]
    clips = "--no-clips" not in sys.argv
    os.makedirs(out, exist_ok=True)
    rows = []
    for lk in LOOKS:
        a = plain(lk, "16:9")
        b = plain(lk, "9:16")
        size = (1280, 720)
        fr, geo, _ = split_frames(lk, size, 150, 151)
        c = with_panel(fr[0].copy(), geo, size, 0.4)
        for name, im in (("plain_16x9", a), ("plain_9x16", b), ("split_16x9", c)):
            im.save(os.path.join(out, f"{lk}_{name}.png"))
        rows.append((lk, a, b, c))
    H = 540
    sheet_w = 0
    rendered = []
    for lk, a, b, c in rows:
        parts = [label(fit(im, H), f"{lk}: {n}", lk != "paper") for im, n in ((a, "whiteboard 16:9"), (b, "whiteboard 9:16"), (c, "split, vertical-pattern panel"))]
        w = sum(p.width for p in parts) + 12 * 2
        sheet_w = max(sheet_w, w)
        rendered.append((parts, w))
    sheet = Image.new("RGB", (sheet_w, (H + 12) * len(rows)), (70, 70, 70))
    for i, (parts, w) in enumerate(rendered):
        x = 0
        for p in parts:
            sheet.paste(p, (x, i * (H + 12)))
            x += p.width + 12
    sheet.save(os.path.join(out, "contact_sheet.png"))
    print("contact_sheet", sheet.size)
    if not clips:
        return
    size, fps = (1280, 720), 30
    n = int(DUR * fps)
    report = {}
    for lk in LOOKS:
        t0 = time.perf_counter()
        frames, geo, board_s = split_frames(lk, size, 0, n)
        path = os.path.join(out, f"{lk}_split.mp4")
        ff = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium",
                               "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", path], stdin=subprocess.PIPE)
        for i, fb in enumerate(frames):
            ff.stdin.write(np.asarray(with_panel(fb.copy(), geo, size, i / fps / 7.0)).tobytes())
        ff.stdin.close()
        ff.wait()
        report[lk] = {"board_frames_s_per_video_s": round(board_s / DUR, 3), "total_s_per_video_s": round((time.perf_counter() - t0) / DUR, 3), "mp4_kb": os.path.getsize(path) // 1024}
        print(lk, report[lk])
    json.dump(report, open(os.path.join(out, "render_cost.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
