#!/usr/bin/env python3
"""REAL-engine stills of the cartoon hero stage (R274 Option A, docs/CARTOON_MEDIA_STAGING_2026-11-30.md): the scene is drawn by the renderer itself (engine/renderer.py `_draw_spec`:
presenter element, stage-plan layout or hero table, receded world, captions), not composed by a mock. Local, deterministic, free: no model, no network, USD 0.00.

  VECTOR_CATALOG_DIR=/path/with/tall_castle_tower_and_rainbow_meadow VECTOR_SCENES_DIR=/tmp/somewhere python backend/scripts/cartoon_hero_stills.py OUTDIR [hero|classic] [--all-shapes]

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
    "no_media": dict(),
}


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
    return E.sanitize(p)


def render(aspect: str, case: str, lt: float = 3.0, dur: float = 7.0, character: str = "ines", cast: Optional[List[str]] = None, mode: Optional[str] = None) -> Image.Image:
    fr = Frame.parse(aspect, "1080p")
    spec = CASES[case]
    media = {"clip": None, "photo": None}
    if "clip" in spec:
        media["clip"] = FakeClip(kitchen(*spec["clip"]))
    if "photo" in spec:
        media["photo"] = kitchen(*spec["photo"])
    words = [list(w) for w in align.estimate_words(TEXT, 6.0, lead=0.4)]
    props = scene_props(aspect, case, character, cast)
    sc = {"id": "s1", "type": "presenter", "start": 0.0, "duration": dur, "props": props, "words": words}
    pp.link([sc])
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": fr.aspect, "resolution": fr.resolution}, "theme": "sunrise", "captions": True, "outro": False,
          "duration": dur, "scenes": [sc], **({"cartoon_media_layout": mode} if mode else {})}
    from engine.scenes.elements import presenter as el
    el.release()
    r = Renderer(tl, image_loader=lambda k: media["photo"], clip_loader=lambda k: media["clip"])
    return r._draw_spec(sc, lt)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = args[0] if args else "/tmp/vmk-r274b-stills"
    mode = args[1] if len(args) > 1 else cartoon_hero.DEFAULT
    aspects = ["9:16", "16:9"] + (["1:1", "4:5"] if "--all-shapes" in sys.argv else [])
    os.makedirs(out, exist_ok=True)
    for aspect in aspects:
        for case in CASES:
            im = render(aspect, case, mode=mode)
            path = os.path.join(out, f"{mode}_{aspect.replace(':', 'x')}_{case}.jpg")
            im.convert("RGB").save(path, quality=88, optimize=True)
            print("wrote", path, im.size)


if __name__ == "__main__":
    main()
