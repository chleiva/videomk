#!/usr/bin/env python3
"""R485 (docs/BACKGROUND_PICKER_R485.md): the small pictures of the Background choice, one per backdrop and shape, as data URIs in lambdas/common/stage_background_thumbs.json
(`capabilities.looks.backdrop.options[].thumbnails`). Local pixels only: no model, no network. Idempotent: the same shipped pictures give the same bytes.

    python backend/scripts/stage_background_thumbs.py            # write the file
    python backend/scripts/stage_background_thumbs.py --check    # exit 1 when the file is not what the shipped pictures give
"""
import base64
import io
import json
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
LAMBDAS = os.path.join(HERE, "..", "lambdas")
sys.path.insert(0, LAMBDAS)
from common import stage_background as sb  # noqa: E402

SIDE = 160      # the long side in pixels (drawn at about 80 px: sharp on a phone)
QUALITY = 72
OUT = os.path.join(LAMBDAS, "common", "stage_background_thumbs.json")


def build() -> dict:
    out = {}
    for b in sb.BACKDROPS:
        out[b] = {}
        for aspect in sb.SHAPES:
            with Image.open(os.path.join(LAMBDAS, "engine", "assets", "presenter_backdrops", sb.catalog_id(b, aspect), "bg.jpg")) as im:
                im = im.convert("RGB")
                im.thumbnail((SIDE, SIDE), Image.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=QUALITY, optimize=True)
            out[b][aspect] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    return out


if __name__ == "__main__":
    text = json.dumps(build(), separators=(",", ":"), sort_keys=True)
    if "--check" in sys.argv:
        sys.exit(0 if os.path.isfile(OUT) and open(OUT, encoding="utf-8").read() == text else 1)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"{OUT}: {len(text) / 1024:.1f} KB")
