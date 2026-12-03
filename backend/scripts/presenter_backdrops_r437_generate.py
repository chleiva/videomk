#!/usr/bin/env python3
"""R437: generate the source pictures of the five business-casual presenter backdrops (docs/PRESENTER_BACKDROPS_R437.md) with the repo's image model, hard-capped.

  AWS_PROFILE=qa python backend/scripts/presenter_backdrops_r437_generate.py --out DIR --cap 3.50 [--only office_bright] [--aspect 16:9] [--n 2] [--quality medium] [--dry]

One call = one picture (no retry loop, no parallel calls). Before EVERY call the reserve is added to what the ledger already holds and the call is refused when it could pass --cap; after the
call the REAL cost from the response's token usage is charged. Every paid call is appended to docs/presenter_backdrops_r437_spend.jsonl BEFORE the next one starts, kept or not.
Model, prompt, size, quality and the date are written next to each picture (`<out>/<id>/<aspect>_<k>.json`): the API has no seed (the manifest says so).
"""
import argparse
import base64
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ.setdefault("AWS_PROFILE", "qa")
os.environ.setdefault("AWS_REGION", "eu-west-1")

import catalog_generate as cg  # noqa: E402
from common.catalog_make import OPENAI_MODEL, real_cost  # noqa: E402

LEDGER = os.path.join(ROOT, "docs", "presenter_backdrops_r437_spend.jsonl")
RUN = "presenter-backdrops-r437"
RESERVE = {"high": 0.07, "medium": 0.07, "low": 0.03}   # a 1536 x 1536 picture measured USD 0.064; the reserve is above the dearest shape
PROMPT_VERSION = "v2"   # v1 (first batch): "the floor fills about the lower third"; v2: the wall-floor line is named in percent and the floor is one matte uniform surface (v1 left seams in glossy floors and floors that began too low)

# the size the model is asked for, per video shape (multiples of 16; the long side 2048 for the tall and the wide pictures)
SIZES = {"16:9": "2048x1152", "9:16": "1152x2048", "1:1": "1536x1536", "4:5": "1280x1600"}

BASE = ("Photorealistic but softly stylised interior photograph used as an empty BACKGROUND PLATE for a video in which a presenter stands in front of a whiteboard. Shot at eye level on a full-frame "
        "camera with a 50mm lens at f/2: the room is softly out of focus (a gentle, creamy depth-of-field blur, like a cinematic shallow-focus background), bright, airy and high-key, soft diffused "
        "daylight, calm low-contrast tones, a clean modern colour grade that is light and neutral. NOBODY is in the picture: no people, no faces, no hands, no silhouettes. NO text, letters, numbers, "
        "logos, brand marks, labels or signs anywhere; screens are off or blank; book spines and posters carry no readable writing; no trademarked products. "
        "COMPOSITION RULES: the lower part of the frame is a perfectly EMPTY, clean, even floor surface running from the left edge to the right edge with no furniture, rugs, cables, bags or objects on it "
        "(this is where a presenter's feet will stand). The floor is ONE single uniform MATTE surface from the wall line down to the bottom edge: no mirror-like reflections, no seams, no tiles, "
        "no stripes, no change of material or brightness; the area in the middle of the frame behind where a whiteboard will hang is calm, low in contrast, evenly lit and free of strong edges or bright spots; "
        "the visual interest (furniture, plants, windows, lamps) is pushed softly out of focus towards the far left and far right and the upper edge of the frame. No bright white hot spots, "
        "no deep black shadows. ")

BACKDROPS = {
    "office_bright": {
        "title": "Bright open office",
        "scene": ("SCENE: a modern, bright open-plan office. Large windows on one side bring in soft white daylight; far behind, blurred white desks, a glass partition and a few leafy green plants; "
                  "pale light-oak and white surfaces. Palette: warm white, light oak, soft sage green, pale sky blue. The floor is a smooth pale warm-grey polished floor."),
    },
    "meeting_glass": {
        "title": "Glass meeting room with city skyline",
        "scene": ("SCENE: a modern glass meeting room. Floor-to-ceiling windows across the far wall show a hazy, softly blurred, bright daytime city skyline (generic towers, no recognisable landmark); "
                  "far behind, a long pale table and a few empty chairs, very blurred. Palette: cool soft blue-grey, white, light-wood accents. The floor is a smooth light-grey polished surface."),
    },
    "home_office_cosy": {
        "title": "Cosy home office",
        "scene": ("SCENE: a cosy, tidy home office in warm daylight. A built-in bookshelf with softly blurred, muted book spines (no readable titles) stands far to one side, a big leafy green "
                  "plant on the other side, a small wooden desk and a lamp very far behind, a window with sheer curtains; the middle wall is plain warm cream. Palette: warm cream, honey wood, sage green, a "
                  "hint of terracotta. The floor is a smooth light oak wood floor."),
    },
    "coworking_loft": {
        "title": "Creative co-working studio",
        "scene": ("SCENE: a creative co-working studio in a converted loft. Warm whitewashed and softly blurred exposed brick, a few warm glowing pendant lamps, wooden shelves and green plants far at the "
                  "sides; the middle of the back wall is calm and plain. Palette: muted terracotta brick, warm amber light, light oak, white. The floor is smooth light polished wood or pale concrete."),
    },
    "studio_neutral": {
        "title": "Minimal neutral studio",
        "scene": ("SCENE: a minimal neutral podcast-style studio. A seamless wall with a very soft gradient from light warm grey to a slightly deeper greige, a slender desk lamp with a warm glow "
                  "on a small low side table at the far edge, otherwise nothing; a hint of soft light falling on the wall. Palette: light warm grey, greige, a touch of warm amber. The floor is a "
                  "smooth, pale, matte floor with a very soft reflection."),
    },
}

ASPECT_NOTE = {
    "16:9": "Wide 16:9 landscape frame. The back wall meets the floor at about 56 percent of the frame height, measured from the top, so the empty floor fills the lower 44 percent of the frame.",
    "9:16": ("Tall 9:16 vertical portrait frame. The back wall meets the floor at about 52 percent of the frame height, measured from the top, so the empty floor fills the lower 48 percent of the frame; "
             "the upper half is the softly blurred room, with the main interest high up and at the very sides."),
    "1:1": "Square 1:1 frame. The back wall meets the floor at about 57 percent of the frame height, measured from the top, so the empty floor fills the lower 43 percent of the frame.",
    "4:5": "4:5 portrait frame. The back wall meets the floor at about 60 percent of the frame height, measured from the top, so the empty floor fills the lower 40 percent of the frame.",
}


def prompt_for(bid: str, aspect: str) -> str:
    return BASE + BACKDROPS[bid]["scene"] + " " + ASPECT_NOTE[aspect]


def spent() -> float:
    tot = 0.0
    if os.path.exists(LEDGER):
        for line in open(LEDGER):
            try:
                tot += float(json.loads(line).get("usd", 0))
            except ValueError:
                pass
    return tot


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cap", type=float, default=3.50)
    ap.add_argument("--only", default="")
    ap.add_argument("--aspect", default="")
    ap.add_argument("--pairs", default="", help="only these backdrop:aspect pairs, e.g. studio_neutral:1:1,home_office_cosy:16:9")
    ap.add_argument("--n", type=int, default=1, help="candidates to make per backdrop and aspect (the next free numbers)")
    ap.add_argument("--quality", default="medium", choices=sorted(RESERVE))
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    ids = [i for i in BACKDROPS if not a.only or i in a.only.split(",")]
    aspects = [x for x in SIZES if not a.aspect or x in a.aspect.split(",")]
    total = spent()
    api = None if a.dry else cg.openai_api(os.environ["AWS_PROFILE"])
    pairs = set()
    for tok in [t for t in a.pairs.split(",") if t]:
        b, _, asp_ = tok.partition(":")
        pairs.add((b, asp_))
    for bid in ids:
        for asp in aspects:
            if pairs and (bid, asp) not in pairs:
                continue
            d = os.path.join(a.out, bid)
            os.makedirs(d, exist_ok=True)
            for _ in range(a.n):
                k = 1
                while os.path.exists(os.path.join(d, f"{asp.replace(':', 'x')}_{k}.jpg")):
                    k += 1
                if total + RESERVE[a.quality] > a.cap + 1e-9:
                    print(f"STOP: the next call could pass the cap of ${a.cap:.2f} (spent ${total:.4f})")
                    return 3
                prompt = prompt_for(bid, asp)
                print(f"{bid} {asp} #{k} size {SIZES[asp]} quality {a.quality} (spent so far ${total:.4f})", flush=True)
                if a.dry:
                    continue
                try:
                    res = api({"model": OPENAI_MODEL, "prompt": prompt, "size": SIZES[asp], "quality": a.quality, "output_format": "jpeg", "n": 1})
                except Exception as e:  # noqa: BLE001 - a failed or timed-out call is NOT retried; it is charged at the typical price in case the provider billed it (the ledger says so)
                    total += 0.045
                    with open(LEDGER, "a") as f:
                        f.write(json.dumps({"ts": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat() + "Z", "run": RUN, "item": f"{bid}/{asp}/{k}", "what": "image-failed",
                                            "error": type(e).__name__, "usd": 0.045, "note": "no picture came back; charged at the typical price in case it was billed; not retried",
                                            "run_total": round(total, 6)}) + "\n")
                    print(f"  FAILED {type(e).__name__} (not retried, 0.045 assumed)", flush=True)
                    continue
                cost = real_cost(res.get("usage") or {})
                total += cost
                with open(LEDGER, "a") as f:   # the money first, then the picture
                    f.write(json.dumps({"ts": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat() + "Z", "run": RUN, "item": f"{bid}/{asp}/{k}", "what": "image", "model": OPENAI_MODEL,
                                        "size": SIZES[asp], "quality": a.quality, "usage": res.get("usage"), "usd": round(cost, 6), "run_total": round(total, 6)}) + "\n")
                data = (res.get("data") or [{}])[0].get("b64_json")
                if not data:
                    print("no image returned")
                    continue
                stem = os.path.join(d, f"{asp.replace(':', 'x')}_{k}")
                with open(stem + ".jpg", "wb") as f:
                    f.write(base64.b64decode(data))
                with open(stem + ".json", "w") as f:
                    json.dump({"backdrop": bid, "aspect": asp, "candidate": k, "model": OPENAI_MODEL, "provider": "OpenAI Images API", "size": SIZES[asp], "quality": a.quality, "seed": None,
                               "seed_note": "the API has no seed", "prompt_version": PROMPT_VERSION, "date": datetime.date.today().isoformat(), "usd": round(cost, 6), "prompt": prompt}, f, indent=1)
                print(f"  ok ${cost:.4f}", flush=True)
    print(f"total spent on this task: ${total:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
