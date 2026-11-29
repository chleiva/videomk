#!/usr/bin/env python3
"""Contact sheet of how headline-class text comes in (R190, docs/HEADLINE_MOTION.md): quote, title, bullets heading, big statement, chapter card; frames across
the first 1.5 s, rendered locally and deterministically (no model, no audio: the narration timing does not enter into it). Optionally on an animated gradient.

  python scripts/headline_motion_sheet.py --out sheet.jpg [--scenes quote,title,bullets] [--times 0.1,0.25,...] [--bg mesh]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image, ImageDraw  # noqa: E402

SCENES = {
    "quote": ("quote", {"text": "Stay a moment longer.", "attribution": ""}),
    "quote_long": ("quote", {"text": "Never doubt that a small group of thoughtful, committed citizens can change the world.", "attribution": "Margaret Mead"}),
    "title": ("title", {"title": "The Last Times We Never Notice", "subtitle": "A short film about ordinary days"}),
    "bullets": ("bullets", {"heading": "Three small habits", "items": ["Look up from the screen", "Say the thing out loud", "Stay a moment longer"]}),
    "statement": ("kinetic_text", {"text": "Compound interest rewards patience more than talent.", "emphasis": "patience"}),
    "chapter": ("chapter_card", {"title": "The Long Way Home", "kicker": "Chapter two", "subtitle": "Autumn"}),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="headline-sheet.jpg")
    ap.add_argument("--scenes", default="quote,title,bullets")
    ap.add_argument("--times", default="0.0,0.1,0.2,0.3,0.45,0.6,0.9,1.5")
    ap.add_argument("--bg", default="", help="animated background style (gas, smoke, lava, aurora, mesh, bokeh); empty = the plain theme")
    ap.add_argument("--dur", type=float, default=6.0)
    ap.add_argument("--aspect", default="16:9")
    a = ap.parse_args()
    if a.bg:
        os.environ["BG_ANIMATED"] = "1"
    from engine.frame import Frame
    from engine.renderer import Renderer
    from engine.scenes import ELEMENTS  # noqa: F401  (registers the elements)

    fr = Frame.parse(a.aspect, "720p")
    th = 216 if fr.landscape else 360
    tw = round(th * fr.width / fr.height)
    times = [float(x) for x in a.times.split(",")]
    rows = []
    for name in a.scenes.split(","):
        stype, props = SCENES[name]
        if stype in ELEMENTS:
            props = ELEMENTS[stype].sanitize(dict(props))
        sc = {"id": "t", "type": stype, "start": 0.0, "duration": a.dur, "props": props, "words": [], "transition": "none"}
        tl = {"scenes": [sc], "theme": "midnight", "captions": False, "duration": a.dur, "width": fr.width, "height": fr.height, "fps": 30, "outro": False,
              "frame": {"aspect": fr.aspect, "resolution": fr.resolution}}
        if a.bg:
            tl["background"] = {"style": a.bg}
        r = Renderer(tl, draft=False)
        rows.append((name, [r._draw_spec(sc, t).resize((tw, th), Image.LANCZOS) for t in times]))
    sheet = Image.new("RGB", (len(times) * tw + 6 * (len(times) + 1), len(rows) * (th + 22) + 6), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    for ri, (name, frames) in enumerate(rows):
        y = 6 + ri * (th + 22)
        d.text((8, y + 3), name, fill=(235, 235, 235))
        for ci, f in enumerate(frames):
            x = 6 + ci * (tw + 6)
            sheet.paste(f, (x, y + 18))
            d.text((x + 4, y + 20), f"{times[ci]:.2f}s", fill=(255, 220, 90))
    sheet.save(a.out, quality=70, optimize=True)
    print(a.out, sheet.size, os.path.getsize(a.out) // 1024, "KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
