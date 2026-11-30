#!/usr/bin/env python3
"""Mock stills of the layouts proposed in docs/CARTOON_MEDIA_STAGING_2026-11-30.md (R274). Local, deterministic, free: no model, no network.

  VECTOR_CATALOG_DIR=/path/with/tall_castle_tower_and_rainbow_meadow python backend/scripts/cartoon_media_stills.py OUTDIR

What is real: the cartoon stage (the catalog scene, drawn by engine/vector_scene.py), the narrator (engine/scenes/elements/presenter.py `_draw_character`), the screen of the person's media
(engine/scenes/media_slot.py `draw_screen`, `hug`, `fitted`), the captions (engine/scenes/captions.py) and the frame's own safe numbers (engine/frame.py). What is mocked: the GEOMETRY of
each option (a new layout function per option, overriding what `presenter.layout` computes today) and the treatment of the stage behind the media. The media is SYNTHETIC (a drawn kitchen-like
picture, one vertical and one horizontal): no person's photo or video is used anywhere.
Writes `current_*`, `optionA_*` .. `optionD_*` for 9:16 (1080x1920) and 16:9 (1920x1080), each with the clip that is natural for the shape and with the other orientation.
"""
import os
import sys
from typing import Any, Dict, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ.setdefault("PRESENTERS", "1")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter  # noqa: E402

from engine import align, format_options, presenter_policy as pp  # noqa: E402
from engine.canvas import Canvas  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine.scenes import media_slot as MS  # noqa: E402
from engine.scenes.base import SceneCtx  # noqa: E402
from engine.scenes.captions import draw_captions  # noqa: E402
from engine.scenes.elements import presenter as el  # noqa: E402
from engine.scenes.elements import vector_scene as vse  # noqa: E402
from engine.theme import get_theme  # noqa: E402

E = ELEMENTS["presenter"]
TEXT = "Look how we made the soup together. It only takes a few minutes and everyone helps."
STAGES = {"9:16": "tall_castle_tower", "16:9": "rainbow_meadow"}
PALETTE = {"tall_castle_tower": ["#74b2de", "#899960", "#3e5c4c", "#b7a99b", "#f4eddf"], "rainbow_meadow": ["#65a7de", "#8fb555", "#3d7351", "#b4d9e9", "#ee8934"]}


# ----------------------------------------------------------------------------- neutral, clearly synthetic media
def kitchen(w: int, h: int) -> Image.Image:
    im = Image.new("RGB", (w, h), (228, 224, 214))
    d = ImageDraw.Draw(im)
    u = min(w, h) / 100.0
    for gy in range(0, int(h * 0.62), max(2, int(8 * u))):
        for gx in range(0, w, max(2, int(8 * u))):
            d.rectangle((gx + 1, gy + 1, gx + int(8 * u) - 1, gy + int(8 * u) - 1), fill=(236, 232, 222))
    d.rectangle((w * 0.08, h * 0.08, w * 0.34, h * 0.40), fill=(150, 200, 235), outline=(250, 250, 250), width=max(1, int(1.2 * u)))
    d.line((w * 0.21, h * 0.08, w * 0.21, h * 0.40), fill=(250, 250, 250), width=max(1, int(u)))
    d.line((w * 0.08, h * 0.24, w * 0.34, h * 0.24), fill=(250, 250, 250), width=max(1, int(u)))
    d.rectangle((w * 0.62, h * 0.06, w * 0.95, h * 0.30), fill=(176, 130, 86), outline=(120, 86, 54), width=max(1, int(u)))
    d.rectangle((0, h * 0.62, w, h), fill=(120, 96, 74))
    d.rectangle((0, h * 0.60, w, h * 0.64), fill=(205, 196, 180))
    cx = w * 0.30
    d.rectangle((cx - 9 * u, h * 0.50, cx + 9 * u, h * 0.60), fill=(70, 76, 92))
    d.ellipse((cx - 9 * u, h * 0.485, cx + 9 * u, h * 0.515), fill=(210, 120, 60))
    cx = w * 0.70
    d.pieslice((cx - 10 * u, h * 0.50, cx + 10 * u, h * 0.66), 0, 180, fill=(240, 240, 245), outline=(180, 180, 190))
    px = w * 0.50   # a simple figure: a face sits here, so the stills show what a crop would cut
    d.rectangle((px - 11 * u, h * 0.24 + 14 * u, px + 11 * u, h * 0.60), fill=(196, 70, 70))
    d.ellipse((px - 7 * u, h * 0.24, px + 7 * u, h * 0.24 + 14 * u), fill=(232, 190, 150))
    d.ellipse((px - 7.5 * u, h * 0.24 - 2 * u, px + 7.5 * u, h * 0.24 + 6 * u), fill=(70, 50, 40))
    im = im.filter(ImageFilter.GaussianBlur(0.6))
    ImageDraw.Draw(im).text((w * 0.03, h * 0.965), "synthetic sample", fill=(60, 60, 60))
    return im


MEDIA = {"vertical": (kitchen(1080, 1920), 1080 / 1920), "horizontal": (kitchen(1920, 1080), 1920 / 1080)}


# ----------------------------------------------------------------------------- the stage behind the media
def _hex(c: str) -> Tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def treat_keep(cv: Canvas, stage: str) -> None:
    pass


def treat_calm(cv: Canvas, stage: str, sat: float = 0.45, blur: float = 5.0, haze: float = 0.22) -> None:
    """the world recedes: less colour, soft focus, a light haze of the stage's own sky colour (the shapes stay readable as a place)"""
    im = cv.im.convert("RGB")
    im = ImageEnhance.Color(im).enhance(sat)
    im = im.filter(ImageFilter.GaussianBlur(blur * cv.ss))
    haze_c = Image.new("RGB", im.size, _hex(PALETTE[stage][4]))
    cv.im.paste(Image.blend(im, haze_c, haze))


def treat_field(cv: Canvas, stage: str) -> None:
    """no cartoon scene: a soft colour field from the stage's palette (sky tint above, a calm ground band below, a soft horizon)"""
    p = PALETTE[stage]
    W, H = cv.im.size
    top, mid, ground = np.array(_hex(p[0]), float), np.array(_hex(p[3]), float), np.array(_hex(p[1]), float)
    y = np.linspace(0, 1, H)[:, None, None]
    sky = top * (1 - y / 0.7) + mid * (y / 0.7)
    g = np.clip((y - 0.62) / 0.12, 0, 1)
    gr = ground * 0.85 + np.array(_hex(p[4]), float) * 0.15
    arr = np.where(y < 0.7, sky, mid)
    arr = arr * (1 - g) + gr * g
    cv.im.paste(Image.fromarray(np.broadcast_to(arr, (H, W, 3)).astype(np.uint8), "RGB"))


# ----------------------------------------------------------------------------- composing one still
def _props(stage: str, ratio: float, character: str) -> Dict[str, Any]:
    return E.sanitize({"heading": "x", "photo": "P1", "asset": "k1", "ratio": ratio, "character": character, "backdrop": stage})


def _base(aspect: str, stage: str, ratio: float, character: str = "ines"):
    fr = Frame.parse(aspect, "1080p")
    ctx = SceneCtx(frame=fr, captions=True)
    props = _props(stage, ratio, character)
    lay = el.layout(props, ctx)
    return fr, ctx, props, lay


def current(aspect: str, kind: str) -> Image.Image:
    img, ratio = MEDIA[kind]
    fr = format_options.frame_dict(aspect, "1080p", None)
    stage = STAGES[aspect]
    words = [list(w) for w in align.estimate_words(TEXT, 6.0, lead=0.4)]
    scenes = [{"id": "s1", "type": "presenter", "start": 0.0, "duration": 7.0, "props": _props(stage, ratio, "ines"), "words": words}]
    pp.link(scenes)
    tl = {"fps": 30, "width": fr["width"], "height": fr["height"], "frame": fr, "theme": "sunrise", "captions": True, "outro": False, "scenes": scenes}
    el.release()
    return Renderer(tl, image_loader=lambda k: img).frame_at(3.0)


def _char_lay(lay: Dict[str, Any], x: float, height: float, ground: float, side: str, content: Tuple[float, float, float, float]) -> Dict[str, Any]:
    """the narrator's place: `height` is the figure's height in design units (feet on `ground`)"""
    ppu = height / sp_tallest()
    return {**lay, "x": x, "ppu": ppu, "ground": ground, "floor": ground, "side": side, "content": content, "figures": None, "lift": 0.0}


def sp_tallest() -> float:
    from engine import stage_plan as sp
    return sp.TALLEST


def compose(aspect: str, kind: str, option: str) -> Image.Image:
    img, ratio = MEDIA[kind]
    stage = STAGES[aspect]
    fr, ctx, props, lay0 = _base(aspect, stage, ratio)
    th = get_theme("sunrise")
    W, H = float(fr.W), float(fr.H)
    cv = Canvas(fr.W, fr.H, ss=2)
    cv.background(th, 3.0, ambience=True)
    tall = aspect == "9:16"
    cap_top = H * 0.0 + 1417.0 if tall else 859.0       # the top of the caption band (frame.caption: 2 lines of the caption size above its bottom edge)
    ground = 1390.0 if tall else 825.0                  # the narrator's feet stay above the caption band
    top = 330.0 if tall else 90.0                        # below the platform header and the corner mark (9:16 margin_top 310)
    lt, dur = 3.0, 7.0

    def backdrop(treat) -> None:
        vse._draw(cv, {"catalog_id": stage}, lt, dur, th, ctx)
        treat(cv, stage)

    def screen(rect, shadow_ok: bool = True) -> Tuple[float, float, float, float]:
        r = MS.hug(rect, ratio)
        MS.draw_screen(cv, r, img, 1.0, th.accent)
        return r

    narrator_x = [0.0]

    def narrator(x: float, height: float, side: str, content) -> None:
        narrator_x[0] = x
        lay = _char_lay(lay0, x, height, ground, side, content)
        el._draw_character(cv, props, lt, dur, lay, None)

    if option == "A":      # hero stage: the world recedes (calm), the media is the hero, the narrator is a guide beside it (below it for a wide picture)
        backdrop(lambda c, s: treat_calm(c, s))
        if tall:
            if kind == "vertical":
                r = screen((0.045 * W, top, 0.675 * W, 1396.0))
                narrator(0.80 * W, 0.31 * H, "right", r)
            else:
                r = screen((0.04 * W, top, 0.96 * W, 940.0))
                narrator(0.27 * W, 0.235 * H, "left", r)
        else:
            if kind == "horizontal":
                r = screen((0.04 * W, top, 0.675 * W, 790.0))
                narrator(0.835 * W, 0.50 * H, "right", r)
            else:
                r = screen((0.10 * W, top, 0.50 * W, 800.0))
                narrator(0.76 * W, 0.50 * H, "right", r)
    elif option == "B":    # split stage (the owner's idea): half and half, no cartoon scene, a colour field
        treat_field(cv, stage)
        if tall:
            if kind == "vertical":
                r = screen((0.04 * W, top, 0.52 * W, ground))
                narrator(0.765 * W, 0.36 * H, "right", r)
            else:
                r = screen((0.04 * W, top, 0.96 * W, 930.0))
                narrator(0.30 * W, 0.235 * H, "left", r)
        else:
            if kind == "horizontal":
                r = screen((0.03 * W, top, 0.50 * W, 800.0))
                narrator(0.75 * W, 0.62 * H, "right", r)
            else:
                r = screen((0.08 * W, top, 0.40 * W, 800.0))
                narrator(0.74 * W, 0.62 * H, "right", r)
        _floor_shadow(cv, narrator_x[0], ground)
    elif option == "C":    # full-bleed media, the narrator a small guide in a corner bubble
        full = MS.fitted(img, int(W * cv.ss), int(H * cv.ss))
        cv.im.paste(full, (0, 0))
        _bubble(cv, th, aspect, props, lay0, stage, W, H)
    elif option == "D":    # the screen in the world, large: the stage keeps its colour (lightly calmed), the screen takes the tower, the narrator is small beside
        backdrop(lambda c, s: treat_calm(c, s, sat=0.75, blur=0.0, haze=0.08))
        if tall:
            if kind == "vertical":
                r = screen((0.20 * W, top, 0.80 * W, 1330.0))
                narrator(0.115 * W, 0.215 * H, "left", r)
            else:
                r = screen((0.04 * W, top, 0.96 * W, 900.0))
                narrator(0.50 * W, 0.255 * H, "left", r)
        else:
            if kind == "horizontal":
                r = screen((0.22 * W, top, 0.82 * W, 790.0))
                narrator(0.12 * W, 0.40 * H, "left", r)
            else:
                r = screen((0.30 * W, top, 0.60 * W, 800.0))
                narrator(0.13 * W, 0.40 * H, "left", r)
    else:
        raise ValueError(option)
    words = [list(w) for w in align.estimate_words(TEXT, 6.0, lead=0.4)]
    pp.link([{"id": "s1", "type": "presenter", "start": 0.0, "duration": 7.0, "props": props, "words": words}])
    draw_captions(cv, th, words, lt, fr)
    return cv.to_rgb()


def _floor_shadow(cv: Canvas, x: float, ground: float) -> None:
    cv.ellipse(x, ground + 10, 150, 18, fill=(0, 0, 0, 60))


def _bubble(cv: Canvas, th, aspect: str, props, lay0, stage: str, W: float, H: float) -> None:
    """the narrator as a guide: head and shoulders of the real character inside a round window in the stage's colours, lower left above the caption band"""
    d = 270.0 if aspect == "9:16" else 250.0
    cx, cy = (0.205 * W, 1275.0) if aspect == "9:16" else (0.092 * W, 0.67 * H)
    scratch = Canvas(cv.W, cv.H, ss=cv.ss)
    sky = _hex(PALETTE[stage][0])
    scratch.im.paste(Image.new("RGB", scratch.im.size, sky))
    height = 600.0 if aspect == "9:16" else 520.0                   # large figure: only the head and shoulders land inside the window
    ground = cy - 0.20 * d + height * 0.85                           # the face (85 % up the figure) sits in the middle of the window
    lay = _char_lay(lay0, cx, height, ground, "right", (cx, cy, cx, cy))
    el._draw_character(scratch, props, 3.0, 7.0, lay, None)
    s = cv.ss
    box = (int((cx - d / 2) * s), int((cy - d / 2) * s), int((cx + d / 2) * s), int((cy + d / 2) * s))
    tile = scratch.im.crop(box)
    mask = Image.new("L", tile.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, tile.width - 1, tile.height - 1), fill=255)
    cv.shadow(cx - d / 2, cy - d / 2, d, d, d / 2, alpha=0.45)
    cv.ellipse(cx, cy, d / 2 + 7, d / 2 + 7, fill=(255, 255, 255, 255))
    cv.im.paste(tile, (box[0], box[1]), mask)


NAMES = [("current", None), ("optionA", "A"), ("optionB", "B"), ("optionC", "C"), ("optionD", "D")]


def main() -> None:
    out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/vmk-r274-stills"
    os.makedirs(out, exist_ok=True)
    for name, opt in NAMES:
        for aspect, tag in (("9:16", "9x16"), ("16:9", "16x9")):
            natural, other = ("vertical", "horizontal") if aspect == "9:16" else ("horizontal", "vertical")
            for kind, suffix in ((natural, ""), (other, "_" + ("landscapeclip" if aspect == "9:16" else "portraitclip"))):
                el.release()
                im = current(aspect, kind) if opt is None else compose(aspect, kind, opt)
                path = os.path.join(out, f"{name}_{tag}{suffix}.jpg")
                im.convert("RGB").save(path, quality=86, optimize=True)
                print("wrote", path, im.size)


if __name__ == "__main__":
    main()
