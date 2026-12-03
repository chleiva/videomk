#!/usr/bin/env python3
"""R436 review pictures of the human presenters, through the REAL renderer (local only: no model, no network, no speech, no render service, USD 0). Invented content only.

  presenter_humans_stills_r436.py OUTDIR [--only id[,id]] [--res 1080p]

Writes into OUTDIR:
  scene_<id>_<aspect>_<day|dusk>.png      the character in a v3 sketchboard scene (a board, the stage of R434), on the drawn ground in a light theme (day) and a dark one (dusk)
  duo_<id>_<aspect>_<day|dusk>.png        the character LISTENING while another presenter speaks (hands folded, looking at the speaker), same scene
  poses_<id>.png                          the rig sheet: three poses x three mouths (closed, half, wide) + a blink, at the size a figure has in 9:16 and in 16:9
  family.png                              the five side by side (rest, and speaking)
The catalog backdrops (rainbow meadow and others) are NOT on this machine: the drawn ground (`ground_floor`, a backdrop of the catalog's own stage plans) in the `paper` and `midnight` themes stands for them."""
import os
import sys

REPO = os.environ.get("R436_REPO") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(REPO, "backend", "lambdas"))
sys.path.insert(0, os.path.join(REPO, "backend"))
os.environ.setdefault("PRESENTERS", "1")
os.environ.setdefault("WHITEBOARD_DIR", os.path.join(REPO, "backend", "tests", "fixtures", "whiteboard"))

from PIL import Image, ImageDraw  # noqa: E402

from common import presenter_humans as PH  # noqa: E402
from engine import vector_presenter as vp  # noqa: E402
from engine.frame import Frame  # noqa: E402
from tests.test_calm_golden_sketchboard_r434 import BOARD, _pres, _scene, _renderer  # noqa: E402

THEMES = {"day": "paper", "dusk": "midnight"}
PARTNER = {"amara": "daniel", "elena": "kenji", "daniel": "amara", "kenji": "elena", "samuel": "amara"}


def timeline(aspect, scene, res, theme, platform="other"):
    fr = Frame.parse(aspect, res)
    return {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": res, "platform": platform}, "theme": theme, "captions": True, "outro": False,
            "duration": scene["duration"], "scenes": [{**scene, "start": 0.0}], "mood": "calm", "cartoon_layout": "v2", "sketchboard_layout": "v3"}


def label(im, text):
    im = im.copy()
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 7 * len(text) + 10, 18), fill=(0, 0, 0))
    d.text((5, 3), text, fill=(255, 255, 255))
    return im


def scene_frame(cast, speaker, aspect, theme, res, t):
    from engine.renderer import release_caches

    release_caches()
    props = _pres(cast, BOARD)
    props["character"] = speaker
    sc = _scene("presenter", props, 6.0)
    r = _renderer(timeline(aspect, sc, res, theme))
    return r.frame_at(t)


POSES = [
    ("rest, smile", {}),
    ("open hands, speaking", {"arms": ((15.0, 116.0), (12.0, 103.0)), "hand_shape": ("open", "open"), "mouth": "wide"}),
    ("one finger up, half mouth", {"arms": ((7.0, -4.0), (24.0, 160.0)), "hand_shape": ("relaxed", "one"), "mouth": "half"}),
    ("wave, blink", {"arms": ((46.0, 176.0), (7.0, -4.0)), "hand_shape": ("open", "relaxed"), "blink": True}),
]


def poses_sheet(cid, out, ppu=3.2):
    pr = vp.load(cid, ppu, PH.HUMANS[cid]["size"], feet="front")
    cw, ch = int(125 * ppu * 1.07) + 20, int(278 * ppu * 1.07) + 24
    im = Image.new("RGBA", (cw * len(POSES), ch), (231, 239, 235, 255))
    for i, (name, pose) in enumerate(POSES):
        pr.draw(im, cw * i + cw // 2, ch - 12, pose)
    im = im.convert("RGB")
    d = ImageDraw.Draw(im)
    for i, (name, _) in enumerate(POSES):
        d.text((cw * i + 8, 6), name, fill=(40, 40, 40))
    im.save(out)


def main() -> None:
    out = sys.argv[1]
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else list(PH.IDS)
    res = sys.argv[sys.argv.index("--res") + 1] if "--res" in sys.argv else "1080p"
    os.makedirs(out, exist_ok=True)
    for cid in only:
        poses_sheet(cid, os.path.join(out, f"poses_{cid}.png"))
        for aspect in ("9:16", "16:9"):
            k = aspect.replace(":", "x")
            for tag, th in THEMES.items():
                scene_frame([cid], cid, aspect, th, res, 4.0).save(os.path.join(out, f"scene_{cid}_{k}_{tag}.png"))
                scene_frame([cid, PARTNER[cid]], PARTNER[cid], aspect, th, res, 4.0).save(os.path.join(out, f"duo_{cid}_{k}_{tag}.png"))
                print(cid, aspect, tag, flush=True)


if __name__ == "__main__":
    main()
