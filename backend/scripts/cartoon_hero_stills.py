#!/usr/bin/env python3
"""REAL-engine stills of the cartoon hero stage (R274 Option A, docs/CARTOON_MEDIA_STAGING_2026-11-30.md): the scene is drawn by the renderer itself (engine/renderer.py `_draw_spec`:
presenter element, stage-plan layout or hero table, receded world, captions), not composed by a mock. Local, deterministic, free: no model, no network, USD 0.00.

  VECTOR_CATALOG_DIR=/path/with/tall_castle_tower_and_rainbow_meadow VECTOR_SCENES_DIR=/tmp/somewhere python backend/scripts/cartoon_hero_stills.py OUTDIR [hero|classic] [--all-shapes]
  ... same, with --pass2 (R274 pass 2): the set of the second pass (one and two guides x wide, square, vertical clip, photo, a mixed photo scene; a media scene that INHERITS its backdrop; the plain stage; a
      no-media scene) named `p2_<aspect>_<case>.jpg`, plus `contact_sheet.jpg`; the catalog folder must also hold tall_rainbow_vertical.

The media is the SYNTHETIC drawn kitchen of scripts/cartoon_media_stills.py (a vertical clip, a wide clip, a landscape photo): no person's photo, title or name is used anywhere. Writes
`<mode>_<aspect>_<case>.jpg` (case: vertical_clip, wide_clip, photo, no_media; --all-shapes adds 1:1 and 4:5). One still at a time (the stage is rasterised once per aspect).
"""
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, HERE)
os.environ.setdefault("PRESENTERS", "1")

from PIL import Image  # noqa: E402

from engine import align, cartoon_hero, presenter_policy as pp  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from cartoon_media_stills import kitchen  # noqa: E402  (the neutral, clearly synthetic picture)

E = ELEMENTS["presenter"]
TEXT = "Look how we made the soup together. It only takes a few minutes and everyone helps."
STAGE = {"9:16": "tall_castle_tower", "4:5": "tall_castle_tower", "16:9": "rainbow_meadow", "1:1": "rainbow_meadow"}
if "--pass2" in sys.argv:   # the second pass looks at the world of the live QA video
    STAGE["9:16"] = "tall_rainbow_vertical"


class FakeClip:
    """a played-once clip of one synthetic picture (what ClipFrames gives the renderer)"""
    fps = 10

    def __init__(self, im: Image.Image):
        self.im = im

    def __len__(self) -> int:
        return 30

    def frame(self, i: int) -> Image.Image:
        return self.im


CASES = {
    "vertical_clip": dict(clip=(1080, 1920)),
    "wide_clip": dict(clip=(1920, 1080)),
    "photo": dict(photo=(1600, 1200)),
    "square": dict(photo=(1200, 1200)),
    "mixed_photos": dict(photos=[(1920, 1080), (1080, 1440), (1600, 1200)]),
    "no_media": dict(),
}
BASIC = ("vertical_clip", "wide_clip", "photo", "no_media")   # what the first pass drew


def scene_props(aspect: str, case: str, character: str = "ines", cast: Optional[List[str]] = None) -> Dict[str, Any]:
    spec = CASES[case]
    p: Dict[str, Any] = {"heading": "Cooking together", "character": character, "backdrop": STAGE[aspect], **({"cast": cast} if cast else {})}
    if not spec:   # a narrator scene without the person's media: a card with invented points (the world stays in full colour)
        p["points"] = ["Chop the onions", "Stir the soup", "Share a bowl"]
    if "clip" in spec:
        w, h = spec["clip"]
        p.update({"user_clip": "V1", "clip_asset": "clip.mp4", "ratio": round(w / h, 4)})
    elif "photo" in spec:
        w, h = spec["photo"]
        p.update({"photo": "P1", "asset": "photo.jpg", "ratio": round(w / h, 4)})
    elif "photos" in spec:
        p.update({"photos": [f"P{i + 1}" for i in range(len(spec["photos"]))], "assets": [f"photo{i}.jpg" for i in range(len(spec["photos"]))], "asset": "photo0.jpg",
                  "ratios": [round(w / h, 4) for w, h in spec["photos"]]})
    return E.sanitize(p)


def render(aspect: str, case: str, lt: float = 3.0, dur: float = 7.0, character: str = "ines", cast: Optional[List[str]] = None, mode: Optional[str] = None, backdrop: str = "own") -> Image.Image:
    """`backdrop`: "own" (the scene names the stage itself, the first pass), "inherit" (the scene names none; a board scene after it does: the timeline hands it the world, pass 2), "none" (no backdrop
    anywhere in the video: the plain stage)."""
    fr = Frame.parse(aspect, "1080p")
    spec = CASES[case]
    media = {"clip": None, "photo": None, "photos": {}}
    if "clip" in spec:
        media["clip"] = FakeClip(kitchen(*spec["clip"]))
    if "photo" in spec:
        media["photo"] = kitchen(*spec["photo"])
    for i, wh in enumerate(spec.get("photos") or []):
        media["photos"][f"photo{i}.jpg"] = kitchen(*wh)
    words = [list(w) for w in align.estimate_words(TEXT, 6.0, lead=0.4)]
    props = scene_props(aspect, case, character, cast)
    stage = props.get("backdrop")
    if backdrop in ("inherit", "none"):
        props.pop("backdrop", None)
    sc = {"id": "s1", "type": "presenter", "start": 0.0, "duration": dur, "props": props, "words": words}
    scenes = [sc]
    if backdrop == "inherit" and stage:   # the next scene is a narrator card on the world; link() hands that world to the media scene before it
        nxt = {"heading": "And then", "character": character, "backdrop": stage, "points": ["One", "Two"], **({"cast": cast} if cast else {})}
        scenes.append({"id": "s2", "type": "presenter", "start": dur, "duration": 4.0, "props": E.sanitize(nxt), "words": []})
    pp.link(scenes, mode)
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": fr.aspect, "resolution": fr.resolution}, "theme": "sunrise", "captions": True, "outro": False,
          "duration": dur, "scenes": scenes, **({"cartoon_media_layout": mode} if mode else {})}
    from engine.scenes.elements import presenter as el
    el.release()
    r = Renderer(tl, image_loader=lambda k: media["photos"].get(k) or media["photo"], clip_loader=lambda k: media["clip"])
    return r._draw_spec(sc, lt)


# pass 2: (file stem, aspect, case, cast, backdrop mode, time in the scene)
CAST1, CAST2 = None, ["david", "mateo"]
PASS2 = [
    ("9x16_1g_wide_clip", "9:16", "wide_clip", CAST1, "inherit", 3.0), ("9x16_1g_square", "9:16", "square", CAST1, "inherit", 3.0),
    ("9x16_1g_vertical_clip", "9:16", "vertical_clip", CAST1, "inherit", 3.0), ("9x16_1g_photo", "9:16", "photo", CAST1, "inherit", 3.0),
    ("9x16_2g_wide_clip", "9:16", "wide_clip", CAST2, "inherit", 3.0), ("9x16_2g_square", "9:16", "square", CAST2, "inherit", 3.0),
    ("9x16_2g_vertical_clip", "9:16", "vertical_clip", CAST2, "inherit", 3.0), ("9x16_2g_photo", "9:16", "photo", CAST2, "inherit", 3.0),
    ("9x16_2g_mixed_photos_1", "9:16", "mixed_photos", CAST2, "inherit", 1.5), ("9x16_2g_mixed_photos_2", "9:16", "mixed_photos", CAST2, "inherit", 3.8),
    ("9x16_2g_mixed_photos_3", "9:16", "mixed_photos", CAST2, "inherit", 6.2),
    ("9x16_2g_wide_clip_plain_stage", "9:16", "wide_clip", CAST2, "none", 3.0),
    ("9x16_2g_no_media", "9:16", "no_media", CAST2, "own", 3.0),
    ("16x9_1g_wide_clip", "16:9", "wide_clip", CAST1, "inherit", 3.0), ("16x9_1g_vertical_clip", "16:9", "vertical_clip", CAST1, "inherit", 3.0),
    ("16x9_2g_wide_clip", "16:9", "wide_clip", CAST2, "inherit", 3.0),
]


def contact_sheet(files: List[str], out: str, height: int = 520) -> None:
    """Every still at one height, side by side in rows, with its name (a small review sheet)."""
    from PIL import ImageDraw

    ims = []
    for f in files:
        im = Image.open(f).convert("RGB")
        ims.append((os.path.basename(f)[:-4], im.resize((max(1, int(im.width * height / im.height)), height), Image.LANCZOS)))
    rows, cur, w = [], [], 0
    for name, im in ims:
        if w + im.width > 2400 and cur:
            rows.append(cur)
            cur, w = [], 0
        cur.append((name, im))
        w += im.width + 6
    rows.append(cur)
    sheet = Image.new("RGB", (2400, len(rows) * (height + 18)), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    y = 0
    for row in rows:
        x = 0
        for name, im in row:
            sheet.paste(im, (x, y + 16))
            d.text((x + 2, y + 2), name, fill=(235, 235, 235))
            x += im.width + 6
        y += height + 18
    sheet.save(out, quality=82, optimize=True)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--pass2" in sys.argv:
        out = args[0] if args else "/tmp/vmk-r274c-stills"
        os.makedirs(out, exist_ok=True)
        done = []
        only = args[1:] if len(args) > 1 else None
        for stem, aspect, case, cast, bd, lt in PASS2:   # one still at a time
            if only and stem not in only:
                continue
            im = render(aspect, case, lt=lt, character=(cast or ["ines"])[-1] if cast else "ines", cast=cast, backdrop=bd)
            path = os.path.join(out, f"p2_{stem}.jpg")
            im.convert("RGB").save(path, quality=88, optimize=True)
            done.append(path)
            print("wrote", path, im.size)
        if not only:
            contact_sheet(done, os.path.join(out, "contact_sheet.jpg"))
            print("wrote", os.path.join(out, "contact_sheet.jpg"))
        return
    out = args[0] if args else "/tmp/vmk-r274b-stills"
    mode = args[1] if len(args) > 1 else cartoon_hero.DEFAULT
    aspects = ["9:16", "16:9"] + (["1:1", "4:5"] if "--all-shapes" in sys.argv else [])
    os.makedirs(out, exist_ok=True)
    for aspect in aspects:
        for case in BASIC:
            im = render(aspect, case, mode=mode)
            path = os.path.join(out, f"{mode}_{aspect.replace(':', 'x')}_{case}.jpg")
            im.convert("RGB").save(path, quality=88, optimize=True)
            print("wrote", path, im.size)


if __name__ == "__main__":
    main()
