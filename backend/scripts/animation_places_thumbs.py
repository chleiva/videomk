#!/usr/bin/env python3
"""R538 (docs/ANIMATION_SETS_BUILD_R538.md): the small pictures of the drawn places the Background choice offers for Cartoon, one per place and shape, as data URIs in
lambdas/common/animation_places_thumbs.json (`capabilities.looks.backdrop.by_set.cartoon.options[].thumbnails`). Local pixels only: no model, no network.

Where a place's picture comes from, first found wins:
  1. the tall drawn places shipped in the code (engine/assets/tall_backdrops/<scene>/thumb.jpg, R458);
  2. a folder of catalog packages given with --dir (each <scene>/thumb.jpg, as the catalog bucket stores them under v/<scene>/), and VECTOR_CATALOG_DIR;
  3. the catalog stills kept in the docs (docs/design_bar/img/<scene>.jpg);
  4. else a card painted from the scene's own palette in the shipped index (common/vector_catalog_index.json), recorded under "_kind" as "palette", so it is visible what to
     replace: run this script again with --dir pointing at the packages (`aws s3 cp --recursive s3://<catalog bucket>/v/<scene>/ ...`, a free read the lead can do).

    python backend/scripts/animation_places_thumbs.py [--dir FOLDER ...]            # write the file
    python backend/scripts/animation_places_thumbs.py --check [--dir FOLDER ...]    # exit 1 when the file is not what the sources give
"""
import base64
import io
import json
import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
LAMBDAS = os.path.join(HERE, "..", "lambdas")
DOCS_IMG = os.path.join(HERE, "..", "..", "docs", "design_bar", "img")
sys.path.insert(0, LAMBDAS)
from common import animation_sets as A  # noqa: E402

SIDE = 160      # the long side in pixels, as the room thumbnails (scripts/stage_background_thumbs.py)
QUALITY = 72
OUT = os.path.join(LAMBDAS, "common", "animation_places_thumbs.json")
RATIO = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0, "4:5": 4 / 5}


def source(scene: str, dirs) -> tuple:
    cands = [os.path.join(LAMBDAS, "engine", "assets", "tall_backdrops", scene, "thumb.jpg")]
    cands += [os.path.join(d, scene, "thumb.jpg") for d in dirs]
    cands += [os.path.join(DOCS_IMG, scene + ".jpg")]
    for p in cands:
        if os.path.isfile(p):
            return "picture", Image.open(p).convert("RGB")
    return "palette", palette_card(scene)


def palette_card(scene: str) -> Image.Image:
    """A calm card of the scene's own colours (sky to ground), never a guess at its drawing."""
    idx = json.load(open(os.path.join(LAMBDAS, "common", "vector_catalog_index.json"), encoding="utf-8"))
    it = next(i for i in idx["items"] if i["id"] == scene)
    cols = [c for c in it.get("palette") or ["#cfd8dc", "#90a4ae"]]
    tall = "9:16" in (it.get("aspects") or [])
    w, h = (216, 384) if tall else (384, 216)
    im = Image.new("RGB", (w, h), cols[0])
    d = ImageDraw.Draw(im)
    n = len(cols)
    for k, c in enumerate(cols):
        d.rectangle([0, int(h * k / n), w, int(h * (k + 1) / n)], fill=c)
    return im


def crop(im: Image.Image, aspect: str) -> Image.Image:
    w, h = im.size
    r = RATIO[aspect]
    if w / h > r:
        nw = int(round(h * r))
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = int(round(w / r))
        im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    im = im.copy()
    im.thumbnail((SIDE, SIDE), Image.LANCZOS)
    return im


def build(dirs) -> dict:
    out, kind = {}, {}
    for place in A.PLACE_ORDER:
        out[place] = {}
        for aspect in A.place_aspects(place):
            k, im = source(A.place_scene(place, aspect), dirs)
            kind.setdefault(place, {})[aspect] = k
            buf = io.BytesIO()
            crop(im, aspect).save(buf, "JPEG", quality=QUALITY, optimize=True)
            out[place][aspect] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    out["_kind"] = kind
    return out


if __name__ == "__main__":
    args = sys.argv[1:]
    dirs = [args[i + 1] for i, a in enumerate(args) if a == "--dir"] + ([os.environ["VECTOR_CATALOG_DIR"]] if os.environ.get("VECTOR_CATALOG_DIR") else [])
    text = json.dumps(build(dirs), separators=(",", ":"), sort_keys=True)
    if "--check" in args:
        sys.exit(0 if os.path.isfile(OUT) and open(OUT, encoding="utf-8").read() == text else 1)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"{OUT}: {len(text) / 1024:.1f} KB", json.loads(text)["_kind"])
