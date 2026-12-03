#!/usr/bin/env python3
"""R432: audit of every treatment that draws text directly over a picture, measured on RENDERED pixels against invented worst-case pictures.

  python backend/scripts/text_contrast_audit_r432.py [--knob on|off] [--aspects 16:9,9:16] [--csv out.csv]

For each treatment x aspect x background it prints the WCAG contrast of the ink against the brightest 1 percent of the picture under the glyphs (tests/contrast_probe_r432.py), and the target
(4.5 for small text, 3.0 for large text: 24 px, or 18.66 px bold, and up at 1080p scale). Local rendering only: no model, no network, no video (USD 0).
"""
import argparse
import csv
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, ".."))

from common import ai_knobs  # noqa: E402
from engine.renderer import Renderer, release_caches  # noqa: E402
from engine.frame import Frame  # noqa: E402
from tests import contrast_backdrops_r432 as B  # noqa: E402
from tests.contrast_probe_r432 import probe  # noqa: E402
from tests.test_calm_golden_r341 import WORDS  # noqa: E402

LARGE_PX, LARGE_BOLD_PX = 24.0, 18.66


def target(size: float, bold: bool) -> float:
    return 3.0 if (size >= LARGE_PX or (bold and size >= LARGE_BOLD_PX)) else 4.5


def scene_timeline(aspect: str, typ: str, props: dict, dur: float = 4.0, words=None, knob: bool = False, res: str = "720p", extra=None) -> dict:
    fr = Frame.parse(aspect, res)
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": res}, "theme": "midnight", "duration": dur, "captions": True, "mood": "calm",
          "scenes": [{"id": "s0", "type": typ, "start": 0.0, "duration": dur, "props": props, "words": words or [], "cues": [], "transition": "none"}]}
    if knob:
        tl["text_contrast"] = True
    if extra:
        tl.update(extra)
    return tl


def make_renderer(tl: dict, bgname: str, aspect: str) -> Renderer:
    pic = B.picture(bgname, aspect)
    return Renderer(tl, image_loader=lambda k: pic, clip_loader=lambda k: _Clip(pic))


class _Clip:
    fps = 30

    def __init__(self, pic):
        self.pic = pic

    def __len__(self):
        return 150

    def frame(self, i):
        return self.pic


def treatments(aspect: str):
    """name -> (type, props, duration, words, time, extra timeline fields)"""
    ov_lt = {"style": "documentary", "calm": True, "lt": {"v": "strap", "a": "Saturn V on the pad", "b": "Cape Canaveral, 1969", "t0": 0.2}}
    ov_kick = {"style": "editorial", "calm": True, "kicker": "KEY FACT"}
    ov_ch = {"style": "documentary", "calm": True, "ch": {"v": "full", "n": 2, "k": "CHAPTER 2", "t": "The launch", "s": 3.0}}
    ov_chip = {"style": "social", "calm": True, "lt": {"v": "chip", "a": "Apollo 11", "t0": 0.2}}
    words = [list(w) for w in WORDS]
    return {
        "big word": ("image", {"asset": "P", "word": "July 16, 1969"}, 4.0, [], 2.0, None),
        "big word long": ("image", {"asset": "P", "word": "Amad a vuestros enemigos y orad por los que os persiguen"}, 4.0, [], 2.0, None),
        "credit line": ("image", {"asset": "P", "credit": "Photo: NASA/MSFC (public domain)"}, 4.0, [], 2.0, None),
        "captions chip": ("image", {"asset": "P"}, 4.0, words, 1.7, None),
        "kicker": ("image", {"asset": "P", "overlay": ov_kick}, 4.0, [], 2.0, None),
        "lower third": ("image", {"asset": "P", "overlay": ov_lt}, 4.0, [], 2.0, None),
        "lower third chip": ("image", {"asset": "P", "overlay": ov_chip}, 4.0, [], 2.0, None),
        "chapter header": ("image", {"asset": "P", "overlay": ov_ch}, 4.0, [], 1.5, None),
        "card clip caption": ("clip", {"asset": "P", "user_clip": True, "fit": "card", "alt": "The harbour at dusk", "credit": "Video: me"}, 4.0, [], 2.0, None),
        "chapter card hero": ("chapter_card", {"title": "A day in the city", "kicker": "DAY 2", "subtitle": "Markets, museums", "asset": "P"}, 4.0, [], 2.5, None),
        "title over backdrop": ("title", {"title": "A calm title", "subtitle": "with a sub line", "backdrop": {"kind": "photo", "asset": "P", "x": 1}}, 4.0, [], 2.5, None),
    }


def audit(aspects, bgs, knob: bool, names=None, quiet: bool = False):
    rows = []
    ai_knobs.set({})
    for aspect in aspects:
        for name, (typ, props, dur, words, t, extra) in treatments(aspect).items():
            if names and name not in names:
                continue
            for bg in bgs:
                release_caches()
                tl = scene_timeline(aspect, typ, props, dur, words, knob, extra=extra)
                r = make_renderer(tl, bg, aspect)
                t0 = time.time()
                res = probe(lambda: r.frame_at(t))
                if not res.get("ok"):
                    rows.append({"treatment": name, "aspect": aspect, "bg": bg, "contrast": None, "why": res.get("why")})
                    continue
                tg = target(res["size"], res["bold"])
                rows.append({"treatment": name, "aspect": aspect, "bg": bg, "contrast": round(res["contrast"], 2), "contrast_max": round(res["contrast_max"], 2), "target": tg, "size": round(res["size"], 1),
                             "pass": res["contrast"] >= tg})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--knob", default="off")
    ap.add_argument("--aspects", default="16:9,9:16")
    ap.add_argument("--bgs", default=",".join(B.BACKGROUNDS))
    ap.add_argument("--only", default="")
    ap.add_argument("--csv", default="")
    a = ap.parse_args()
    rows = audit(a.aspects.split(","), a.bgs.split(","), a.knob == "on", [s for s in a.only.split(",") if s] or None)
    bgs = a.bgs.split(",")
    print("%-22s %-5s " % ("treatment", "asp") + " ".join("%-12s" % b for b in bgs) + "   (contrast p99 / target; FAIL marked *)")
    by = {}
    for r in rows:
        by.setdefault((r["treatment"], r["aspect"]), {})[r["bg"]] = r
    for (name, asp), d in by.items():
        cells = []
        for b in bgs:
            r = d.get(b)
            if not r or r.get("contrast") is None:
                cells.append("%-12s" % "-")
            else:
                cells.append("%-12s" % ("%.1f/%.1f%s" % (r["contrast"], r["target"], "" if r["pass"] else "*")))
        print("%-22s %-5s " % (name, asp) + " ".join(cells))
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r}))
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
