#!/usr/bin/env python3
"""R424 S3: before / after stills of title-like scenes with and without a real backdrop, at 9:16, 16:9 and 1:1, and the render cost of each (ms per frame, peak memory).

  python backend/scripts/backdrop_stills_r424.py --out <dir> [--bench]

Local rendering only (no model, no network, USD 0). The pictures are INVENTED stand-ins made here (never a person's media): three deterministic landscapes, a vivid one, a bright one and a busy one,
because those are the cases that stress legibility. "before" is exactly what a scene looks like today (no `backdrop` prop); "after" carries the backdrop the planner would give it (the video's own picture,
then footage, then the procedural moving background).
"""
import argparse
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, ".."))

from engine import backdrop  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer, release_caches  # noqa: E402
from engine.scenes import registry  # noqa: E402


def picture(kind: int, w: int = 1800, h: int = 1200) -> Image.Image:
    """An invented landscape: 0 a vivid sunset over hills, 1 a bright snowfield (the worst case for white text), 2 a busy high-contrast market of coloured squares."""
    rng = np.random.default_rng(40 + kind)
    yy = np.linspace(0, 1, h)[:, None, None]
    if kind == 0:
        top, bot = np.array((255, 140, 60)), np.array((60, 30, 110))
    elif kind == 1:
        top, bot = np.array((245, 248, 255)), np.array((200, 215, 235))
    else:
        top, bot = np.array((240, 240, 240)), np.array((30, 30, 30))
    arr = ((top * (1 - yy) + bot * yy) * np.ones((1, w, 1))).astype(np.uint8)
    im = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(im)
    if kind == 0:
        for k in range(5):
            pts = [(0, h)] + [(x, int(h * (0.55 + 0.08 * k) + 60 * np.sin(x / 140.0 + k))) for x in range(0, w + 40, 40)] + [(w, h)]
            d.polygon(pts, fill=(20 + 18 * k, 60 + 20 * k, 40 + 10 * k))
    elif kind == 1:
        for _ in range(40):
            x, y, r = int(rng.integers(0, w)), int(rng.integers(h // 3, h)), int(rng.integers(30, 120))
            d.ellipse([x - r, y - r // 3, x + r, y + r // 3], fill=(255, 255, 255))
    else:
        for _ in range(260):
            x, y, s = int(rng.integers(0, w)), int(rng.integers(0, h)), int(rng.integers(20, 90))
            d.rectangle([x, y, x + s, y + s], fill=tuple(int(v) for v in rng.integers(0, 255, 3)))
    return im


class FakeClip:
    fps = 30

    def __init__(self):
        self.n, self._f = 90, {}

    def __len__(self):
        return self.n

    def frame(self, i):
        i = max(0, min(self.n - 1, i))
        if i not in self._f:
            self._f[i] = picture(2 if i % 2 else 0, 960, 540)
        return self._f[i]


def scenes():
    registry.load_all()
    el = registry.ELEMENTS
    return [("title", {"title": "India: fifty-five thousand years on one map", "subtitle": "A country older than its borders"}),
            ("stat", {"value": "55,000 years", "label": "People have lived in India for about 55,000 years"}),
            ("bullets", {"heading": "1500 to 500 BCE", "items": ["Four Vedas: chants and hymns", "Caste system hardens", "Buddhism appears"], "style": "rail", "accent": "amber"}),
            ("quote", {"text": "The past is never dead. It is not even past.", "attribution": "William Faulkner"}),
            ("definition", el["definition"].sanitize(dict(el["definition"].samples[0]))),
            ("chart", {"kind": "bar", "title": "Typical mass at death", "labels": ["White dwarf", "Neutron star", "Stellar BH"], "values": [1.4, 2.1, 10], "unit": "", "highlight": 2})]


def renderer(aspect, typ, props, bd, res="1080p", motion=None):
    fr = Frame.parse(aspect, res)
    p = dict(props, **({"backdrop": bd} if bd else {}))
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": res}, "theme": "paper", "duration": 4.0, "captions": False, "mood": "bright",
          "scenes": [{"id": "s0", "type": typ, "start": 0.0, "duration": 4.0, "props": p, "words": [], "cues": [], "transition": "fade"}], **({"motion_style": motion} if motion else {})}
    imgs = {"A": picture(0), "B": picture(1), "C": picture(2)}
    return Renderer(tl, image_loader=lambda k: imgs.get(k), clip_loader=lambda k: FakeClip())


def one(aspect: str, typ: str, kind: str, res: str = "1080p") -> None:
    """Render 90 frames of one scene in THIS fresh process and print the peak resident memory (ru_maxrss is monotonic, so every variant needs its own process) and the mean time per frame."""
    import resource

    props = dict(scenes())[typ]
    bd = {"none": None, "photo": {"kind": "photo", "asset": "A", "x": 1}, "clip": {"kind": "clip", "asset": "k", "x": 1}, "gradient": {"kind": "gradient", "style": "aurora", "seed": 7}}[kind]
    r = renderer(aspect, typ, props, bd, res)
    r.frame_at(0.0)
    t0 = time.perf_counter()
    for k in range(90):
        r.frame_at(0.05 + k * (3.9 / 90))
    per = (time.perf_counter() - t0) / 90 * 1000
    print("ONE %s %s %s %s ms_per_frame=%.1f peak_rss_mb=%.0f" % (res, aspect, typ, kind, per, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".")
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--one", nargs=3, metavar=("ASPECT", "SCENE", "BACKDROP"), help="render 90 frames in this process and print time per frame and peak memory")
    ap.add_argument("--res", default="1080p")
    a = ap.parse_args()
    if a.one:
        one(a.one[0], a.one[1], a.one[2], a.res)
        return 0
    os.makedirs(a.out, exist_ok=True)
    backdrops = [("photo_vivid", {"kind": "photo", "asset": "A", "x": 1}), ("photo_bright", {"kind": "photo", "asset": "B", "x": -1}), ("photo_busy", {"kind": "photo", "asset": "C", "x": 1}),
                 ("clip", {"kind": "clip", "asset": "k", "x": 1}), ("gradient", {"kind": "gradient", "style": "aurora", "seed": 7, "t0": 0.0})]
    for aspect in ("9:16", "16:9", "1:1"):
        tag = aspect.replace(":", "x")
        for typ, props in scenes():
            release_caches()
            before = renderer(aspect, typ, props, None).frame_at(1.6)
            tiles = [("before", before)]
            for name, bd in backdrops:
                release_caches()
                tiles.append((name, renderer(aspect, typ, props, bd).frame_at(1.6)))
            w, h = tiles[0][1].size
            s = 0.5 if aspect != "16:9" else 0.4
            tw, th = int(w * s), int(h * s)
            sheet = Image.new("RGB", (tw * len(tiles), th), (255, 255, 255))
            for k, (name, im) in enumerate(tiles):
                sheet.paste(im.resize((tw, th), Image.LANCZOS), (k * tw, 0))
            path = os.path.join(a.out, f"{typ}_{tag}.png")
            sheet.save(path)
            print("wrote", path)
    if a.bench:
        bench(a.out)
    return 0


def bench(out: str) -> None:
    import resource

    lines = ["scene backdrop aspect ms/frame (mean of 30 frames over 4 s, cold cache first frame excluded)"]
    for aspect in ("9:16", "16:9"):
        for typ, props in scenes()[:2] + scenes()[5:]:
            for name, bd in [("none", None)] + [("photo", {"kind": "photo", "asset": "A", "x": 1}), ("clip", {"kind": "clip", "asset": "k", "x": 1}), ("gradient", {"kind": "gradient", "style": "aurora", "seed": 7})]:
                release_caches()
                r = renderer(aspect, typ, props, bd)
                r.frame_at(0.0)
                t0 = time.perf_counter()
                for k in range(30):
                    r.frame_at(0.05 + k * (3.9 / 30))
                lines.append(f"{typ:8s} {name:9s} {aspect:5s} {(time.perf_counter() - t0) / 30 * 1000:7.1f} ms")
    lines.append("peak RSS of this process: %.0f MB" % (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)))
    open(os.path.join(out, "bench.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
