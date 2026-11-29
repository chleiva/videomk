#!/usr/bin/env python3
"""Local stills (no Lambda, no model) of the stage plans, for docs/CARTOON_STAGE_PLANS_2026-11-29.md.

  VECTOR_SCENES_DIR=/tmp/r206/pkgs python backend/scripts/stage_stills.py OUTDIR [--owner-timeline timeline_r1.json]

Draws the presenter element the way the renderer does (engine.renderer.Renderer.frame_at): the playground in 16:9 and 1:1 with 3 characters and the board, a tall backdrop in 9:16 and 4:5
(the playground is a landscape picture: it is served in 16:9 and 1:1 only), the two-character cases (board between / beside) and, with --owner-timeline, the first scene of the owner's QA video
(the frame of the report) with the plan applied. Writes small JPGs (<= 300 KB: they go on the review board) and `contact_sheet.jpg`. Spanish text, the owner's cast (parrot, turtle, fox).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ.setdefault("PRESENTERS", "1")

from PIL import Image, ImageDraw  # noqa: E402

from engine import align, format_options, presenter_policy as pp  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine.scenes.elements import presenter as el  # noqa: E402

E = ELEMENTS["presenter"]
CAST = ["parrot", "turtle", "fox"]
CONTENT = {"heading": "? = 3", "points": ["¿Cuántas maneras hay de decir hola?", "Tres"]}
TEXT = "¿Cuántas maneras hay de decir hola? ¡Yo conozco tres, y ustedes también las van a aprender!"
CASES = [   # (file, backdrop, shape, cast size, label)
    ("playground_16x9_3", "playground_empty", "16:9", 3, "playground 16:9, 3 characters"),
    ("playground_1x1_3", "playground_empty", "1:1", 3, "playground 1:1, 3 characters"),
    ("tall_rainbow_9x16_3", "tall_rainbow_vertical", "9:16", 3, "tall rainbow 9:16, 3 chars"),
    ("tall_rainbow_4x5_3", "tall_rainbow_vertical", "4:5", 3, "tall rainbow 4:5, 3 chars"),
    ("playground_16x9_2", "playground_empty", "16:9", 2, "playground 16:9, 2 characters"),
    ("museum_16x9_2", "science_museum_exterior", "16:9", 2, "museum 16:9, 2 chars: board between"),
]


def still(backdrop, aspect, n, content=None, cast=None, speaker=None, t=3.2):
    cast = (cast or CAST)[:n]
    fr = format_options.frame_dict(aspect, "1080p", None)
    props = E.sanitize({**(content or CONTENT), "character": speaker or cast[0], **({"cast": cast} if n > 1 else {}), "backdrop": backdrop})
    words = [list(w) for w in align.estimate_words(TEXT, 6.0, lead=0.4)]
    scenes = [{"id": "s1", "type": "presenter", "start": 0.0, "duration": 7.0, "props": props, "words": words}]
    pp.link(scenes)
    tl = {"fps": 30, "width": fr["width"], "height": fr["height"], "frame": fr, "theme": "sunrise", "captions": True, "outro": False, "scenes": scenes}
    el.release()
    return Renderer(tl).frame_at(t)


def owner_still(timeline_path, t=3.0):
    tl = json.load(open(timeline_path))
    s = tl["scenes"][0]
    tl["scenes"], tl["outro_s"] = [s], 0
    el.release()
    return Renderer(tl).frame_at(t)


def scene_still(timeline_path, index, backdrop=None, t=3.0):
    """Scene `index` of a saved timeline, alone, drawn by the engine's own renderer; `backdrop` replaces the scene's backdrop (the plan of that backdrop then decides the places)."""
    tl = json.load(open(timeline_path))
    s = tl["scenes"][index]
    if backdrop:
        s["props"]["backdrop"] = backdrop
    tl["scenes"], tl["outro_s"] = [s], 0
    el.release()
    return Renderer(tl).frame_at(float(s["start"]) + t)   # `t` seconds into the scene


def small(im, height=720):
    return im.convert("RGB").resize((round(im.width * height / im.height), height), Image.LANCZOS)


def save(im, path, height=720):   # a JPG of at most 300 KB (the quality goes down until it fits)
    q = 82
    while True:
        small(im, height).save(path, quality=q, optimize=True)
        if os.path.getsize(path) <= 300 * 1024 or q <= 40:
            return
        q -= 8


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    if "--scenes" in sys.argv:   # R208: scenes of a saved timeline (1080p), with another backdrop or with the plans the environment points to (STAGE_PLANS_PATH / STAND_ZONES_PATH): before and after
        tl = sys.argv[sys.argv.index("--timeline") + 1]
        tag = sys.argv[sys.argv.index("--tag") + 1]
        bd = sys.argv[sys.argv.index("--backdrop") + 1] if "--backdrop" in sys.argv else None
        for i in [int(v) for v in sys.argv[sys.argv.index("--scenes") + 1].split(",")]:
            save(scene_still(tl, i, bd), os.path.join(out, f"r208_scene{i:02d}_{tag}.jpg"), height=1080)
        print("wrote", sorted(f for f in os.listdir(out) if f.startswith("r208_")))
        return
    tiles = []
    if "--owner-timeline" in sys.argv:
        im = owner_still(sys.argv[sys.argv.index("--owner-timeline") + 1])
        save(im, os.path.join(out, "owner_frame_after.jpg"))
        tiles.append((small(im, 440), "the owner's frame (QA video, first scene) with the plan"))
    for name, bd, asp, n, label in CASES:
        im = still(bd, asp, n)
        save(im, os.path.join(out, name + ".jpg"))
        tiles.append((small(im, 440), label))
    # the contact sheet
    pad, cap = 14, 26
    w = sum(t.width for t, _ in tiles[:3]) + 4 * pad
    rows = [tiles[i:i + 3] for i in range(0, len(tiles), 3)]
    h = sum(440 + cap + pad for _ in rows) + pad
    sheet = Image.new("RGB", (max(sum(t.width for t, _ in r) + (len(r) + 1) * pad for r in rows), h), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    y = pad
    for r in rows:
        x = pad
        for t, label in r:
            sheet.paste(t, (x, y))
            d.text((x, y + 440 + 6), label, fill=(230, 230, 235))
            x += t.width + pad
        y += 440 + cap + pad
    q = 80
    while True:
        sheet.save(os.path.join(out, "contact_sheet.jpg"), quality=q, optimize=True)
        if os.path.getsize(os.path.join(out, "contact_sheet.jpg")) <= 300 * 1024 or q <= 40:
            break
        q -= 6
    print("wrote", sorted(os.listdir(out)))


if __name__ == "__main__":
    main()
