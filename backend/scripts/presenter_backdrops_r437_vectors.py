#!/usr/bin/env python3
"""R437: the two search vectors of each presenter backdrop (Cohere Embed v4 through Bedrock, never Titan), so the backdrops are found by topic like every catalog scene (hidden unless the knob is on).

  AWS_PROFILE=qa python backend/scripts/presenter_backdrops_r437_vectors.py [--dry]

For each of the 20 items of `common/vector_catalog_index.json` that carry `knob` = presenter_backdrops_on and no vectors yet: the shipped picture reduced to 384 px (long side) as a `search_document` image (`vi`)
and a description text (title, tags, mood, topics) as a `search_document` text (`vt`), 1024 d, float16 base64: the same recipe as scripts/vector_catalog_index.py. 40 embeddings, indicative cost
USD 0.0006 per image and 0.00002 per text (about USD 0.013 in all, appended to docs/presenter_backdrops_r437_spend.jsonl). Re-running does nothing for an item that has its vectors.
"""
import argparse
import base64
import datetime
import io
import json
import os
import struct
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ.setdefault("AWS_PROFILE", "qa")
os.environ.setdefault("AWS_REGION", "eu-west-1")
os.environ.setdefault("BEDROCK_REGION", "eu-west-1")

from common import library_search  # noqa: E402

INDEX = os.path.join(HERE, "..", "lambdas", "common", "vector_catalog_index.json")
ASSETS = os.path.join(HERE, "..", "lambdas", "engine", "assets", "presenter_backdrops")
LEDGER = os.path.join(ROOT, "docs", "presenter_backdrops_r437_spend.jsonl")
USD_IMAGE, USD_TEXT = 0.0006, 0.00002
DESCRIPTION = {
    "office_bright": "A bright open-plan office with large windows, soft daylight, green plants, light wooden furniture and a glass partition; a clean white wall and an empty floor in front, made for a business presenter or a talking figure",
    "meeting_glass": "A modern glass meeting room with floor-to-ceiling windows over a city skyline, a long table with chairs, light wood and an empty polished floor in front; corporate, finance, strategy and news",
    "home_office_cosy": "A cosy home office with a bookshelf, a warm desk lamp, a monstera plant, a framed print and a wooden floor; warm and personal, for lifestyle, wellness, learning and advice",
    "coworking_loft": "A creative co-working loft with a brick wall, warm hanging lamps, plants and a wooden floor; startups, design, creativity and culture, relaxed but professional",
    "studio_neutral": "A minimal neutral studio with a soft gradient wall, a small desk lamp and an empty floor; calm and formal, for interviews, talks, news and any serious or light topic",
}


def enc(v):
    return base64.b64encode(struct.pack(f"<{len(v)}e", *v)).decode("ascii")


def thumb(pid: str) -> bytes:
    with Image.open(os.path.join(ASSETS, pid, "bg.jpg")) as im:
        im = im.convert("RGB")
        k = library_search.EMBED_IMAGE_PX / max(im.size)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="list what would be embedded, call nothing")
    a = ap.parse_args()
    idx = json.load(open(INDEX))
    todo = [it for it in idx["items"] if it.get("knob") == "presenter_backdrops_on" and "vi" not in it]
    print(f"{len(todo)} items without vectors; {2 * len(todo)} embeddings, about USD {len(todo) * (USD_IMAGE + USD_TEXT):.4f}")
    if a.dry or not todo:
        return 0
    spent = 0.0
    for it in todo:
        bid = it["id"].rsplit("_", 1)[0]
        text = f"{it['title']}. {DESCRIPTION[bid]}. Mood: {it['mood']}. Tags: {', '.join(it['tags'])}. Good for: {it['topics']}."[:1800]
        vi = library_search._embed({"input_type": "search_document", "images": ["data:image/jpeg;base64," + base64.b64encode(thumb(it["id"])).decode("ascii")]})
        vt = library_search._embed({"input_type": "search_document", "texts": [text]})
        it["vi"], it["vt"] = enc(vi), enc(vt)
        it.pop("vectors", None)
        spent += USD_IMAGE + USD_TEXT
        print("embedded", it["id"], flush=True)
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(idx, f, separators=(",", ":"))
    with open(LEDGER, "a") as f:
        f.write(json.dumps({"ts": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat() + "Z", "run": "presenter-backdrops-r437", "item": "search vectors",
                            "what": f"Cohere Embed v4 (Bedrock) x{2 * len(todo)}: {len(todo)} images and {len(todo)} texts (estimate)", "model": library_search.EMBED_MODEL, "usd": round(spent, 5)}) + "\n")
    print(f"done: {len(todo)} items, about USD {spent:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
