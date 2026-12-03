#!/usr/bin/env python3
"""R434 review stills of the sketchboard layout: today (QA before the change: cartoon layout v2, no flag) against v3 (flag `sketchboard_layout: "v3"`), through the REAL renderer, local only
(no model, no network, no speech, no render service, USD 0). Invented content only. The characters stand on the drawn ground (the catalog backdrops are not on this machine; their stage plans and ground
masks are, and `layout_rows` below reads those for the owner's backdrop).

usage: sketchboard_stills_r434.py OUTDIR [--platform other|tiktok] [--only substring] [--res 1080p]
Writes OUTDIR/<case>_<aspect>_<before|after>.png, a strip of a scene change (strip_*), measure.json (board share, figures, per-frame cost, memory)."""
import json
import os
import resource
import sys
import time

REPO = os.environ.get("R434_REPO") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(REPO, "backend", "lambdas"))
sys.path.insert(0, os.path.join(REPO, "backend"))
os.environ.setdefault("PRESENTERS", "1")
os.environ.setdefault("WHITEBOARD_DIR", os.path.join(REPO, "backend", "tests", "fixtures", "whiteboard"))

from PIL import Image, ImageDraw  # noqa: E402

from tests.test_calm_golden_sketchboard_r434 import BOARD, ITEMS, POINTS, PICTURE, TITLE, _pres, _scene, _renderer  # noqa: E402
from engine.frame import Frame  # noqa: E402

ASPECTS = ("9:16", "16:9", "1:1", "4:5")
LIST_ITEMS = [{"id": "t", "write": "How a plant grows", "zone": "top", "say": "how"}, {"id": "l", "write": "1. Seed\n2. Water\n3. Light\n4. Grow", "zone": "left-wide", "say": "water"},
              {"id": "p", "draw": "plant_sprout", "zone": "right", "size": "l", "say": "grow"}]
DRAW_ITEMS = [{"id": "t", "write": "Sun + water", "zone": "top", "say": "sun"}, {"id": "a", "draw": "sun", "zone": "left", "size": "xl", "say": "sun"}, {"id": "b", "draw": "plant_sprout", "zone": "centre", "size": "xl", "say": "plant"},
              {"id": "c", "draw": "piggy_bank", "zone": "right", "size": "xl", "say": "patience"}, {"id": "ray", "connect": "arrow", "from": "a", "to": "b", "color": "orange"}]
CASTS = {"cast2": ["fox", "owl"], "cast1": ["fox"]}
CASES = [  # id, scene type, props (before sanitize), time to look at
    ("cast2_board", "presenter", _pres(CASTS["cast2"], BOARD), 4.2), ("cast1_board", "presenter", _pres(CASTS["cast1"], BOARD), 4.2),
    ("nocast_board", "whiteboard", {"items": ITEMS}, 5.0), ("board_with_picture", "presenter", _pres(CASTS["cast2"], PICTURE), 3.0),
    ("board_with_list", "presenter", _pres(CASTS["cast2"], {"board": {"items": LIST_ITEMS}}), 4.4), ("nocast_list", "whiteboard", {"items": LIST_ITEMS}, 5.0),
    ("drawing_scene", "whiteboard", {"items": DRAW_ITEMS}, 5.0), ("cast2_drawing", "presenter", _pres(CASTS["cast2"], {"board": {"items": DRAW_ITEMS}}), 4.4),
    ("cast2_points", "presenter", _pres(CASTS["cast2"], POINTS), 3.0), ("cast2_title", "presenter", _pres(CASTS["cast2"], TITLE), 3.0),
]


def timeline(aspect, scenes, res, platform, mode):
    fr = Frame.parse(aspect, res)
    t, out = 0.0, []
    for sc in scenes:
        sc = {**sc, "start": t}
        out.append(sc)
        t += sc["duration"]
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": res, "platform": platform}, "theme": "sunrise", "captions": True, "outro": False,
          "duration": t, "scenes": out, "mood": "calm"}
    if mode == "before":
        tl["cartoon_layout"] = "v2"          # what QA does today (knob cartoon_layout v2)
    else:
        tl["cartoon_layout"] = "v2"
        tl["sketchboard_layout"] = "v3"
    return tl


OWNER_BD = {"9:16": "tall_rainbow_vertical", "4:5": "tall_rainbow_vertical", "16:9": "rainbow_meadow", "1:1": "rainbow_meadow"}


def strip_scenes(backdrop="ground_floor"):
    """Three scenes of 4 s, the fox speaks, the owl speaks, the fox speaks; a board, a list card, a board: a scene change that used to swap the sizes of the two characters."""
    from engine import align, presenter_policy as pp
    from engine.scenes import registry
    from tests.test_calm_golden_sketchboard_r434 import TEXT

    registry.load_all()
    el = registry.ELEMENTS["presenter"]
    out = []
    for i, (who, content) in enumerate((("fox", BOARD), ("owl", POINTS), ("fox", {"board": {"items": LIST_ITEMS}}))):
        props = el.sanitize({"character": who, "cast": CASTS["cast2"], "backdrop": backdrop, **content})
        words = [list(w) for w in align.estimate_words(TEXT, 3.2, lead=0.3)]
        out.append({"id": f"s{i}", "type": "presenter", "start": 0.0, "duration": 4.0, "props": props, "words": words, "cues": [], "transition": "fade"})
    pp.link(out, None)
    return out


def strip(out: str, aspect: str, platform: str, res: str, tag: str = "drawn") -> None:
    from engine.renderer import release_caches

    k = aspect.replace(":", "x")
    ts = (3.0, 3.8, 4.0, 4.1, 4.2, 4.3, 4.5, 5.2)
    rows = []
    for mode in ("before", "after"):
        release_caches()
        r = _renderer(timeline(aspect, strip_scenes(OWNER_BD[aspect] if tag == "owner" else "ground_floor"), res, platform, mode))
        frames = [r.frame_at(t) for t in ts]
        h = 360
        rows.append([label(f.resize((int(f.width * h / f.height), h), Image.LANCZOS), f"{mode} t={t}") for f, t in zip(frames, ts)])
    w = sum(i.width for i in rows[0]) + 4 * len(rows[0])
    sheet = Image.new("RGB", (w, 2 * rows[0][0].height + 6), (30, 30, 30))
    for j, row in enumerate(rows):
        x = 0
        for im in row:
            sheet.paste(im, (x, j * (rows[0][0].height + 6)))
            x += im.width + 4
    sheet.save(os.path.join(out, f"strip_scene_change_{k}_{tag}.png"))


def label(im: Image.Image, text: str) -> Image.Image:
    im = im.copy()
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 8 * len(text) + 12, 22), fill=(0, 0, 0))
    d.text((6, 4), text, fill=(255, 255, 255))
    return im


def owner_cases():
    """The owner's QA case: two characters and a board over his catalog backdrop's stage plan (the picture itself is not on this machine: the plain background shows, the figures and the board stand where the plan puts them)."""
    return [("owner_backdrop_board", "presenter", lambda a: _pres(CASTS["cast2"], BOARD, OWNER_BD[a]), 4.2)]


def main() -> None:
    out = sys.argv[1]
    platform = sys.argv[sys.argv.index("--platform") + 1] if "--platform" in sys.argv else "other"
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else ""
    res = sys.argv[sys.argv.index("--res") + 1] if "--res" in sys.argv else "1080p"
    os.makedirs(out, exist_ok=True)
    from engine.renderer import release_caches
    meas = {}
    for cid, typ, props, t in CASES + owner_cases():
        if only and only not in cid:
            continue
        for a in ASPECTS:
            k = a.replace(":", "x")
            for mode in ("before", "after"):
                release_caches()
                sc = _scene(typ, props(a) if callable(props) else props, 6.0)
                r = _renderer(timeline(a, [sc], res, platform, mode))
                t0 = time.time()
                im = r.frame_at(t)
                cold = time.time() - t0
                t0 = time.time()
                r.frame_at(t + 0.1)
                warm = time.time() - t0
                im.save(os.path.join(out, f"{cid}_{k}_{mode}.png"))
                meas[f"{cid}_{k}_{mode}"] = {"cold_s": round(cold, 3), "warm_s": round(warm, 3), "rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1048576.0, 1)}
                print(cid, a, mode, meas[f"{cid}_{k}_{mode}"], flush=True)
    if not only or "strip" in only:
        for a in ("9:16", "16:9"):
            for tag in ("drawn", "owner"):
                strip(out, a, platform, res, tag)
    json.dump(meas, open(os.path.join(out, f"measure_{platform}.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
