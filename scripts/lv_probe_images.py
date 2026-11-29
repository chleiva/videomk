#!/usr/bin/env python3
"""Slice 1 measurement (PAID, a few cents at most): the token cost of ONE mosaic image and the most images one Bedrock call accepts. Uses lv.ledger so the cap applies.
  scripts/lv_probe_images.py MOSAIC.jpg --out DIR [--counts 20,21,40]
Calls: baseline (no image), the real mosaic, then N tiny 64x64 images for each N in --counts, stopping at the first rejection. Each call is max_tokens 8, effort low."""
import argparse
import io
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "lambdas"))

from engine import llm  # noqa: E402
from lv.ledger import Ledger  # noqa: E402


def tiny(n):
    from PIL import Image
    out = []
    for i in range(n):
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), ((i * 37) % 256, (i * 91) % 256, (i * 53) % 256)).save(buf, "JPEG")
        out.append(buf.getvalue())
    return out


def call(led, name, images):
    try:
        text, meta = llm.complete("Reply with the single word ok.", "ok?", images=images, max_tokens=8, model="global.anthropic.claude-sonnet-5-5", effort="low", thinking="off")
    except Exception as e:   # noqa: BLE001 - the error text is the measurement (a limit)
        return {"name": name, "images": len(images), "error": f"{type(e).__name__}: {str(e)[:300]}"}
    led.add_bedrock(name, meta, images=len(images))
    return {"name": name, "images": len(images), "tokens_in": meta["tokens_in"], "tokens_out": meta["tokens_out"], "cost_usd": meta["cost_usd"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mosaic")
    ap.add_argument("--out", required=True)
    ap.add_argument("--counts", default="20,21,40")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    led = Ledger(cap_usd=0.05, run_id="probe_images")
    res = []
    for name, imgs in (("baseline", []), ("one_mosaic", [open(a.mosaic, "rb").read()])):
        led.guard(name, 0.003)
        res.append(call(led, name, imgs))
    for n in [int(x) for x in a.counts.split(",") if x]:
        led.guard(f"tiny_{n}", 0.002)
        r = call(led, f"tiny_{n}", tiny(n))
        res.append(r)
        if "error" in r:
            break
    json.dump({"results": res, "ledger": led.summary()}, open(os.path.join(a.out, "probe_images.json"), "w"), indent=1)
    for r in res:
        print(r)
    print(led.table())


if __name__ == "__main__":
    main()
