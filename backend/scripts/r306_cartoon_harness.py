#!/usr/bin/env python3
"""R306 local harness: REAL-engine stills and measurements of every cartoon layout (no model, no network, USD 0).
Invented content only. usage: harness.py stills|measure  v1|v2  OUTDIR"""
import csv
import os
import sys
from typing import Any, Dict, List, Optional

REPO = os.environ.get("R306_REPO") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(REPO, "backend", "lambdas"))
sys.path.insert(0, os.path.join(REPO, "backend", "scripts"))
os.environ.setdefault("PRESENTERS", "1")

from PIL import Image, ImageDraw  # noqa: E402

from engine import align, cartoon_hero as CH, presenter_policy as pp  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine.scenes.base import SceneCtx  # noqa: E402
from engine.scenes.elements import presenter as el  # noqa: E402
from cartoon_media_stills import kitchen  # noqa: E402

E = ELEMENTS["presenter"]
ASPECTS = tuple(os.environ.get("R306_ASPECTS", "16:9,9:16,1:1,4:5").split(","))
PLATFORM = os.environ.get("R306_PLATFORM", "other")
TEXT = "Hello! Today we look at how rain is made. First the sun warms the sea, then clouds form, and finally the drops fall. Isn't that great?"
CASTS = {1: None, 2: ["fox", "owl"], 3: ["fox", "owl", "bear"]}
BOARD = {"items": [{"id": "a", "kind": "text", "write": "Sun", "say": "sun"}, {"id": "b", "kind": "text", "write": "Cloud", "say": "clouds"},
                   {"id": "c", "kind": "arrow", "from": "a", "to": "b", "say": "then"}]}


class FakeClip:
    fps = 10

    def __init__(self, im: Image.Image):
        self.im = im

    def __len__(self) -> int:
        return 30

    def frame(self, i: int) -> Image.Image:
        return self.im


# kind -> props (before sanitize)
KINDS: Dict[str, Dict[str, Any]] = {
    "talk": {"talk": True},
    "heading": {"heading": "How rain is made"},
    "points": {"heading": "How rain is made", "points": ["The sun warms the sea", "Water rises as vapour", "Clouds form and cool", "Drops fall as rain"]},
    "points_long": {"heading": "How the water cycle makes rain fall", "points": ["The sun warms the sea and the lakes every single day", "Warm water rises into the sky as invisible vapour",
                                                                             "High up the vapour cools and gathers into clouds", "When the drops are heavy they fall down as rain"]},
    "chart": {"heading": "Rain per month", "chart": {"labels": ["Spring", "Summer", "Autumn", "Winter"], "values": [62, 18, 80, 95], "unit": "mm"}},
    "picture": {"heading": "Clouds", "image_query": "clouds", "asset": "stock.jpg"},
    "media_tall": {"heading": "Our day", "user_clip": "V1", "clip_asset": "clip.mp4", "ratio": 0.5625},
    "media_wide": {"heading": "Our day", "photo": "P1", "asset": "photo.jpg", "ratio": 1.7778},
    "media_square": {"heading": "Our day", "photo": "P1", "asset": "photo.jpg", "ratio": 1.0},
}


def props_for(kind: str, n: int, backdrop: Optional[str]) -> Dict[str, Any]:
    p = dict(KINDS[kind])
    cast = CASTS[n]
    p["character"] = cast[0] if cast else "ines"
    if cast:
        p["cast"] = cast
    if backdrop:
        p["backdrop"] = backdrop
    return E.sanitize(p)


def timeline(aspect: str, kind: str, n: int, backdrop: Optional[str], mode: str, dur: float = 9.0):
    fr = Frame.parse(aspect, "1080p")
    words = [list(w) for w in align.estimate_words(TEXT, dur - 1.0, lead=0.4)]
    sc = {"id": "s1", "type": "presenter", "start": 0.0, "duration": dur, "props": props_for(kind, n, backdrop), "words": words}
    scenes = [sc]
    pp.link(scenes, None)
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": fr.aspect, "resolution": fr.resolution, "platform": PLATFORM}, "theme": "sunrise", "captions": True, "outro": False,
          "duration": dur, "scenes": scenes, "cartoon_layout": mode}
    return fr, tl, sc


def renderer(tl):
    el.release()
    spec = {"clip.mp4": FakeClip(kitchen(1080, 1920)), "photo.jpg": None, "stock.jpg": kitchen(1600, 1200)}
    sc = tl["scenes"][0]["props"]
    r = float(sc.get("ratio") or 1.33)
    photo = kitchen(int(1200 * r), 1200) if r >= 1 else kitchen(1080, int(1080 / r))
    return Renderer(tl, image_loader=lambda k: photo if k == "photo.jpg" else spec["stock.jpg"], clip_loader=lambda k: spec["clip.mp4"])


def still(aspect: str, kind: str, n: int, backdrop: Optional[str], mode: str, lt: float = 4.0) -> Image.Image:
    fr, tl, sc = timeline(aspect, kind, n, backdrop, mode)
    return renderer(tl)._draw_spec(sc, lt).convert("RGB")


def ctx_for(fr, mode):
    if mode == "v2":
        from engine import cartoon_layout as CL
        fr = CL.stage_frame(fr, PLATFORM)
    kw = {"captions": True, "frame": fr}
    try:
        return SceneCtx(cartoon_layout=mode, **kw)
    except TypeError:
        return SceneCtx(**kw)


def measure(aspect: str, kind: str, n: int, backdrop: Optional[str], mode: str) -> Dict[str, Any]:
    """Geometry of one layout from the layout function itself (design units -> shares of the frame)."""
    fr = Frame.parse(aspect, "1080p")
    props = props_for(kind, n, backdrop)
    fr = ctx_for(fr, mode).frame
    lay = el.layout(props, ctx_for(fr, mode))
    W, H = float(fr.W), float(fr.H)
    figs = [f for f in (lay.get("figures") or [{"character": props["character"], "x": lay["x"], "ppu": lay["ppu"], "ground": lay["ground"]}]) if not f.get("off")]
    cap = (fr.caption["bottom"] - 2 * fr.caption["size"] * 1.32 - 30.0)
    boxes = []
    for f in figs:
        c = f["character"]
        s = f["ppu"] * CH.SIZE[c]
        top = f["ground"] - CH.ABOVE[c] * s
        l, r = CH.SIL[c]
        boxes.append((f["x"] - l * s, top, f["x"] + r * s, min(f["ground"], H)))
    vis_h = [max(0.0, min(b[3], H) - max(b[1], 0.0)) for b in boxes]
    full_h = [f["ppu"] * CH.SIZE[f["character"]] * CH.ABOVE[f["character"]] for f in figs]
    fig_area = sum(max(0.0, min(b[2], W) - max(b[0], 0)) * v for b, v in zip(boxes, vis_h)) * 0.55 / (W * H)   # a figure fills about 55 % of its box
    c = lay.get("screen") or lay["content"]
    if kind == "talk":
        c = (0, 0, 0, 0)
    cx0, cy0, cx1, cy1 = c[0], c[1], c[2], min(c[3], cap if lay.get("screen") else c[3])
    content_area = max(0.0, cx1 - cx0) * max(0.0, cy1 - cy0) / (W * H)
    # head box (top 100 units of the figure) against the content
    head_ov = 0.0
    for f, b in zip(figs, boxes):
        s = f["ppu"] * CH.SIZE[f["character"]]
        hb = (f["x"] - 46 * s, b[1], f["x"] + 46 * s, b[1] + 100 * s)
        ox = max(0.0, min(hb[2], cx1) - max(hb[0], cx0))
        oy = max(0.0, min(hb[3], cy1) - max(hb[1], cy0))
        head_ov = max(head_ov, ox * oy / ((hb[2] - hb[0]) * (hb[3] - hb[1])))
    body_ov = 0.0
    for b in boxes:
        ox = max(0.0, min(b[2], cx1) - max(b[0], cx0))
        oy = max(0.0, min(b[3], cy1) - max(b[1], cy0))
        body_ov = max(body_ov, ox * oy / max(1.0, (b[2] - b[0]) * (b[3] - b[1])))
    used_top = min([b[1] for b in boxes] + ([cy0] if content_area else []))
    used_bot = max([min(b[3], H) for b in boxes] + ([cy1] if content_area else []))
    left = min([b[0] for b in boxes] + ([cx0] if content_area else []))
    right = max([b[2] for b in boxes] + ([cx1] if content_area else []))
    return {"aspect": aspect, "kind": kind, "cast": n, "backdrop": backdrop or "plain", "mode": mode, "layout_id": lay.get("layout_id", lay.get("stage_mode") or lay.get("media_mode") or lay.get("preset")),
            "fig_h_full_pct": round(100 * max(full_h) / H, 1), "fig_h_visible_pct": round(100 * max(vis_h) / H, 1), "fig_w_pct": round(100 * max(b[2] - b[0] for b in boxes) / W, 1),
            "fig_area_pct": round(100 * fig_area, 1), "content_area_pct": round(100 * content_area, 1), "content_w_pct": round(100 * (cx1 - cx0) / W, 1), "content_h_pct": round(100 * (cy1 - cy0) / H, 1),
            "used_pct": round(100 * (fig_area + content_area), 1), "head_over_content_pct": round(100 * head_ov, 1), "body_over_content_pct": round(100 * body_ov, 1),
            "margin_left_pct": round(100 * left / W, 1), "margin_right_pct": round(100 * (W - right) / W, 1), "top_pct": round(100 * used_top / H, 1), "bottom_pct": round(100 * used_bot / H, 1),
            "group_centre_x_pct": round(100 * (left + right) / 2 / W, 1)}


def annotate(im: Image.Image, m: Dict[str, Any]) -> Image.Image:
    d = ImageDraw.Draw(im)
    txt = f"{m['mode']} {m['aspect']} {m['kind']} x{m['cast']}  fig {m['fig_h_visible_pct']}%H  content {m['content_area_pct']}%"
    d.rectangle((0, 0, im.width, 34), fill=(0, 0, 0))
    d.text((8, 8), txt, fill=(255, 255, 255))
    return im


def sheet(files: List[str], out: str, height: int = 430, width: int = 2600) -> None:
    ims = [Image.open(f).convert("RGB") for f in files]
    ims = [im.resize((max(1, int(im.width * height / im.height)), height), Image.LANCZOS) for im in ims]
    rows, cur, w = [], [], 0
    for im in ims:
        if w + im.width > width and cur:
            rows.append(cur)
            cur, w = [], 0
        cur.append(im)
        w += im.width + 6
    rows.append(cur)
    sh = Image.new("RGB", (width, len(rows) * (height + 6)), (24, 24, 28))
    y = 0
    for row in rows:
        x = 0
        for im in row:
            sh.paste(im, (x, y))
            x += im.width + 6
        y += height + 6
    sh.save(out, quality=80, optimize=True)


GRID = [(k, n) for k in ("talk", "heading", "points", "points_long", "chart", "picture", "media_tall", "media_wide", "media_square") for n in (1, 2, 3)]

if __name__ == "__main__":
    what, mode, out = sys.argv[1], sys.argv[2], sys.argv[3]
    backdrops = (sys.argv[4].split(",") if len(sys.argv) > 4 else ["plain", "ground_floor"])
    os.makedirs(out, exist_ok=True)
    rows = []
    for bd in backdrops:
        b = None if bd == "plain" else bd
        for aspect in ASPECTS:
            files = []
            for kind, n in GRID:
                m = measure(aspect, kind, n, b, mode)
                rows.append(m)
                if what == "stills":
                    im = annotate(still(aspect, kind, n, b, mode), m)
                    im.thumbnail((960, 960))
                    f = os.path.join(out, f"{mode}_{bd}_{aspect.replace(':', 'x')}_{kind}_{n}.jpg")
                    im.save(f, quality=84)
                    files.append(f)
            if files:
                sheet(files, os.path.join(out, f"sheet_{mode}_{bd}_{aspect.replace(':', 'x')}.jpg"))
                print("sheet", aspect, bd, flush=True)
    with open(os.path.join(out, f"measure_{mode}.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print("rows", len(rows))
