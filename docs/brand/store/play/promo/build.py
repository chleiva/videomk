#!/usr/bin/env python3
"""Builds the 30-second Google Play promo video (1920x1080, landscape) from the real app captures in `../src/` and the sample video made with VideoMK.

    python3 docs/brand/store/play/promo/build.py

Needs Google Chrome (to draw the six scenes), ffmpeg, and `sample_en.mp4` beside this file (the 32-second vertical video "A Calm Week on the Coast",
made on QA on 30 Nov 2026 from six invented photos). The sound is the sample video's own narration and music. Output: `videomk-play-promo-30s.mp4`.
"""
import subprocess, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
W, H, FPS, FADE = 1920, 1080, 30, 0.4
GRADIENT = "linear-gradient(120deg,#3B36C8 0%,#5A41D8 55%,#7A4BE6 100%)"
FONT = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@500;600;700;800&display=swap">'
LOCKUP = (SRC / "lockup-horizontal-white.svg").as_uri()
# the video window in scene 4: a 9:16 card
VX, VY, VW, VH, VR = 1236, 72, 526, 936, 48


def phone(screen: str) -> str:
    return (f'<div style="position:absolute;left:1262px;top:34px;width:474px;box-sizing:border-box;padding:12px;border-radius:62px;background:#0B0C14;box-shadow:0 40px 110px rgba(6,7,13,.45)">'
            f'<img src="{(SRC / screen).as_uri()}" style="display:block;width:450px;height:1002px;border-radius:50px"></div>')


def text(big: str, small: str = "") -> str:
    p = f'<p style="margin:0;font-size:54px;line-height:1.15;font-weight:600;letter-spacing:-0.02em;color:#E9E8FF">{small}</p>' if small else ""
    return (f'<div style="position:absolute;left:140px;top:0;width:1020px;height:1080px;display:flex;flex-direction:column;justify-content:center;gap:34px">'
            f'<h1 style="margin:0;font-size:124px;line-height:1.0;font-weight:800;letter-spacing:-0.04em;color:#fff">{big}</h1>{p}</div>')


def card(tagline: str) -> str:
    return (f'<div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:56px">'
            f'<img src="{LOCKUP}" style="height:150px"><h1 style="margin:0;font-size:84px;font-weight:800;letter-spacing:-0.035em;color:#fff">{tagline}</h1></div>')


def hole() -> str:   # everything but a rounded window, so the playing video shows through
    x, y, w, h, r = VX, VY, VW, VH, VR
    win = f"M{x + r} {y}H{x + w - r}A{r} {r} 0 0 1 {x + w} {y + r}V{y + h - r}A{r} {r} 0 0 1 {x + w - r} {y + h}H{x + r}A{r} {r} 0 0 1 {x} {y + h - r}V{y + r}A{r} {r} 0 0 1 {x + r} {y}Z"
    return f"clip-path:path(evenodd,'M0 0H{W}V{H}H0Z {win}');"


SCENES = [  # name, seconds on screen (before the cross-fade into the next), body, extra style
    ("title", 2.5, card("Describe it. Get the video."), ""),
    ("create", 4.0, text("Say it or<br>type it.", "Describe the video you want.") + phone("screen_create_en.jpg"), ""),
    ("photos", 3.5, text("Add your<br>photos<br>and clips.") + phone("screen_pick_en.jpg"), ""),
    # a larger phone that rises from the bottom edge: only the Videos title and the Making card are in view
    ("making", 3.5, text("Close<br>the app.", "We tell you when it is ready.")
     + f'<div style="position:absolute;left:1030px;top:483px;width:820px;box-sizing:border-box;padding:14px;border-radius:100px;background:#0B0C14;box-shadow:0 -20px 110px rgba(6,7,13,.4)">'
       f'<img src="{(SRC / "screen_making_en.jpg").as_uri()}" style="display:block;width:792px;height:1763px;border-radius:86px"></div>', ""),
    ("video", 13.0, text("Ready in<br>minutes.", "Watch it, edit it, share it.")
     + f'<div style="position:absolute;left:{VX - 12}px;top:{VY - 12}px;width:{VW + 24}px;height:{VH + 24}px;border-radius:{VR + 12}px;border:12px solid #0B0C14;box-sizing:border-box"></div>', hole()),
    ("end", 3.5, card("Describe it. Get the video."), ""),
]


def draw(d: Path, name: str, body: str, style: str) -> Path:
    html = (f'<!doctype html><html><head><meta charset="utf-8">{FONT}<style>html,body{{margin:0;background:transparent}}</style></head><body>'
            f'<div style="width:{W}px;height:{H}px;position:relative;overflow:hidden;background:{GRADIENT};font-family:Inter,sans-serif;{style}">{body}</div></body></html>')
    src = d / f"{name}.html"; src.write_text(html); out = d / f"{name}.png"
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2", "--default-background-color=00000000",
                    f"--window-size={W},{H + 200}", "--virtual-time-budget=8000", f"--screenshot={out}", src.as_uri()], check=True, capture_output=True)
    return out


def main():
    sample = HERE / "sample_en.mp4"
    with tempfile.TemporaryDirectory() as t:
        d = Path(t); ins, flt, start = [], [], 0.0
        for i, (name, secs, body, style) in enumerate(SCENES):
            png = draw(d, name, body, style)
            last = i == len(SCENES) - 1
            length = secs + (0 if last else FADE)
            ins += ["-loop", "1", "-framerate", str(FPS), "-t", f"{length}", "-i", str(png)]
            crop = f"crop={W * 2}:{H * 2}:0:0"   # the capture is 200 px taller than the scene (at 2x)
            if name == "video":   # the sample plays in step with its own sound, under the scene's window
                flt.append(f"[{len(SCENES)}:v]trim=start={start}:duration={length},setpts=PTS-STARTPTS,fps={FPS},scale={VW}:{VH}[vid]")
                flt.append(f"color=c=black:s={W}x{H}:r={FPS}:d={length}[bk];[bk][vid]overlay={VX}:{VY}[under];[{i}:v]{crop},scale={W}:{H},format=rgba[top];[under][top]overlay=0:0,format=yuv420p,setsar=1[s{i}]")
            else:   # a slow push-in keeps the still scenes alive
                n = int(length * FPS)
                flt.append(f"[{i}:v]{crop},zoompan=z='1+0.035*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},format=yuv420p,setsar=1[s{i}]")
            start += secs
        total = start
        prev, at = "s0", 0.0
        for i in range(1, len(SCENES)):
            at += SCENES[i - 1][1]
            flt.append(f"[{prev}][s{i}]xfade=transition=fade:duration={FADE}:offset={at}[x{i}]"); prev = f"x{i}"
        flt.append(f"[{len(SCENES)}:a]atrim=0:{total},afade=t=in:d=0.3,afade=t=out:st={total - 1.6}:d=1.6[a]")
        out = HERE / "videomk-play-promo-30s.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(sample), "-filter_complex", ";".join(flt), "-map", f"[{prev}]", "-map", "[a]", "-t", f"{total}",
                        "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)], check=True)
        print(out, total)


if __name__ == "__main__":
    main()
