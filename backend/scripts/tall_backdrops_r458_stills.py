#!/usr/bin/env python3
"""R458: REAL-engine stills of the six tall backdrops drawn in code, and their contact sheet (docs/TALL_BACKDROPS_R458.md). Local, deterministic, free: no model, no network, USD 0.00.

  python backend/scripts/tall_backdrops_r458_stills.py OUTDIR

Per backdrop four stills drawn by the renderer itself (engine/renderer.py `_draw_spec`: the presenter element on the stored stage plan, captions on): the empty backdrop in 9:16, three characters with
a board in 9:16 with the platform zones marked (red: the platform's header, button column and bottom bar, engine/frame.py; nothing of ours may need them), one character in 9:16, and two characters
in 4:5 (the centre crop). Writes `<id>_<case>.jpg` and `contact_sheet.jpg`.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, HERE)
os.environ.setdefault("PRESENTERS", "1")

from PIL import Image, ImageDraw  # noqa: E402

import tall_backdrops_r458_build as tb  # noqa: E402
from engine import align, presenter_policy as pp  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402

E = ELEMENTS["presenter"]
TEXT = "Here is the idea in three short steps, and why each one of them matters to you."
CASES = (("empty", "9:16", None), ("cast3_zones", "9:16", ["fox", "bear", "owl"]), ("cast1", "9:16", ["fox"]), ("cast2_4x5", "4:5", ["fox", "bear"]))


def still(sid: str, aspect: str, cast, lt: float = 3.0, dur: float = 7.0) -> Image.Image:
    fr = Frame.parse(aspect, "1080p")
    if cast is None:
        sc = {"id": "s1", "type": "vector_scene", "start": 0.0, "duration": dur, "props": {"catalog_id": sid, "motion": "default"}, "words": []}
    else:
        p = {"heading": "Three short steps", "character": cast[0], "backdrop": sid, "points": ["Look closely", "Ask why", "Try it out"], **({"cast": cast} if len(cast) > 1 else {})}
        sc = {"id": "s1", "type": "presenter", "start": 0.0, "duration": dur, "props": E.sanitize(p), "words": [list(w) for w in align.estimate_words(TEXT, 6.0, lead=0.4)]}
        pp.link([sc], None)
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": fr.aspect, "resolution": fr.resolution}, "theme": "sunrise", "captions": True, "outro": False, "duration": dur, "scenes": [sc]}
    from engine.scenes.elements import presenter as el
    el.release()
    return Renderer(tl, image_loader=lambda k: None, clip_loader=lambda k: None)._draw_spec(sc, lt).convert("RGB")


def zones(im: Image.Image) -> Image.Image:
    """The platform's own zones of a 9:16 video (the figures engine/frame.py is built on): header 0 to 200 of 1920, bottom bar the last 320, button column the right 130 of 1080 in the lower half."""
    w, h = im.size
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for box in ((0, 0, w, h * 200 / 1920), (0, h * 1600 / 1920, w, h), (w * 950 / 1080, h * 0.5, w, h * 1600 / 1920)):
        d.rectangle(box, fill=(230, 40, 40, 70), outline=(230, 40, 40, 220), width=3)
    return Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")


def main() -> int:
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    tile_h, pad, label = 560, 8, 22
    rows = []
    for sid in tb.ORDER:
        row = []
        for case, aspect, cast in CASES:
            im = still(sid, aspect, cast)
            if case.endswith("zones"):
                im = zones(im)
            im.save(os.path.join(out, f"{sid}_{case}.jpg"), quality=88)
            row.append((f"{sid} | {case}", im.resize((round(im.width * tile_h / im.height), tile_h), Image.LANCZOS)))
            print(sid, case, flush=True)
        rows.append(row)
    width = max(sum(t.width + pad for _, t in row) for row in rows) + pad
    sheet = Image.new("RGB", (width, len(rows) * (tile_h + label + pad) + pad), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    y = pad
    for row in rows:
        x = pad
        for name, t in row:
            d.text((x + 2, y + 4), name, fill=(235, 235, 235))
            sheet.paste(t, (x, y + label))
            x += t.width + pad
        y += tile_h + label + pad
    sheet.save(os.path.join(out, "contact_sheet.jpg"), quality=84, optimize=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
