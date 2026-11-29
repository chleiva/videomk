#!/usr/bin/env python3
"""Stills for docs/CHARACTER_NECK_AND_BOARD_GAP_2026-11-29.md (R234). No model, no network.

  render  one code tree  ->  PNGs of the Names scene (the owner's frame) and of every character at rest
      python backend/scripts/neck_stills.py render --lambdas <dir that holds engine/> --tag before|after --out <dir>
  compose the two renders  ->  JPEGs (each under 300 KB) and the contact sheet
      python backend/scripts/neck_stills.py compose --dir <dir> --out docs/media/r234

`before` is the code of the commit before the fix (git archive of backend/lambdas into a folder); `after` is the branch. Two processes, because both trees are called `engine`.
The Names scene is the saved scene `ec0b5dd5` of QA video 956ac3c3 (backend/tests/fixtures/r234/names_scene_timeline.json); the backdrop is the catalog scene
`tall_rainbow_vertical` read from VECTOR_SCENES_DIR (a local copy of the catalog package: the characters do not depend on it).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "..", "tests", "fixtures", "r234", "names_scene_timeline.json")
CAST = ("priya", "nora", "mia", "bear")          # the characters whose head or neck changes by more than a pixel or two
SCENE_T = (2.0, 6.0)                            # 2.0 s: the title and Priya only; 6.0 s: the whole board


def render(lam: str, tag: str, out: str) -> None:
    sys.path.insert(0, lam)
    os.environ.setdefault("PRESENTERS", "1")
    from PIL import Image
    from engine import vector_presenter as vp

    os.makedirs(out, exist_ok=True)
    ppu = 3.0
    W, H = int(190 * ppu), int(150 * ppu)
    ids = sorted(d for d in os.listdir(vp.DIR) if os.path.isfile(os.path.join(vp.DIR, d, "manifest.json")))
    for cid in ids:
        pr = vp.load(cid, ppu)
        ground = 340 * ppu
        fr = Image.new("RGBA", (int(260 * ppu), int(345 * ppu)), (0, 0, 0, 0))
        sk = pr.draw(fr, fr.width / 2, ground)
        cy = ground - sk["neck"][1] * ppu                     # the neck point
        bg = Image.new("RGBA", fr.size, (143, 201, 235, 255))
        bg.alpha_composite(fr)
        x0, y0 = int(fr.width / 2 - W / 2), int(cy - 105 * ppu)
        bg.crop((x0, y0, x0 + W, y0 + H)).convert("RGB").save(os.path.join(out, f"{tag}_char_{cid}.png"))
    if os.path.exists(FIX):
        os.environ.setdefault("VECTOR_SCENES_DIR", "/tmp/r206/pkgs")
        sys.path.insert(0, os.path.join(lam, "..", "scripts"))
        from engine.renderer import Renderer
        from engine.scenes.elements import presenter as el

        tl = json.load(open(FIX))
        s = tl["scenes"][0]
        for t in SCENE_T:
            el.release()
            Renderer(tl).frame_at(float(s["start"]) + t).convert("RGB").save(os.path.join(out, f"{tag}_scene_{t:.1f}.png"))


def jpg(im, path, q=86):
    while True:
        im.convert("RGB").save(path, quality=q, optimize=True)
        if os.path.getsize(path) <= 300 * 1024 or q <= 40:
            return
        q -= 6


def compose(d: str, out: str) -> None:
    from PIL import Image, ImageDraw

    os.makedirs(out, exist_ok=True)
    ids = sorted(f[len("before_char_"):-4] for f in os.listdir(d) if f.startswith("before_char_"))

    def lab(im, text):
        im = im.copy()
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, 8 + 7 * len(text), 16), fill=(20, 20, 30))
        dr.text((4, 2), text, fill=(255, 255, 255))
        return im

    for cid in CAST:
        a, b = Image.open(os.path.join(d, f"before_char_{cid}.png")), Image.open(os.path.join(d, f"after_char_{cid}.png"))
        pair = Image.new("RGB", (a.width * 2 + 6, a.height), (20, 20, 30))
        pair.paste(lab(a, f"{cid} before"), (0, 0))
        pair.paste(lab(b, f"{cid} after"), (a.width + 6, 0))
        jpg(pair, os.path.join(out, f"r234_{cid}_before_after.jpg"))
    # the owner's frame: whole scene before and after, and Priya's head and shoulders zoomed
    for t in SCENE_T:
        pa, pb = os.path.join(d, f"before_scene_{t:.1f}.png"), os.path.join(d, f"after_scene_{t:.1f}.png")
        if not (os.path.exists(pa) and os.path.exists(pb)):
            continue
        a, b = Image.open(pa), Image.open(pb)
        crop = (400, 880, 700, 1180)
        ca, cb = a.crop(crop).resize((600, 600), Image.LANCZOS), b.crop(crop).resize((600, 600), Image.LANCZOS)
        half = (a.width // 2, a.height // 2)
        row = Image.new("RGB", (half[0] * 2 + 6, half[1]), (20, 20, 30))
        row.paste(lab(a.resize(half, Image.LANCZOS), "before"), (0, 0))
        row.paste(lab(b.resize(half, Image.LANCZOS), "after"), (half[0] + 6, 0))
        jpg(row, os.path.join(out, f"r234_names_scene_{t:.1f}s_before_after.jpg"))
        zoom = Image.new("RGB", (1206, 600), (20, 20, 30))
        zoom.paste(lab(ca, "Priya before"), (0, 0))
        zoom.paste(lab(cb, "Priya after"), (606, 0))
        jpg(zoom, os.path.join(out, f"r234_priya_in_scene_{t:.1f}s_zoom.jpg"))
    # contact sheet: every character, before above after
    cols = 7
    a0 = Image.open(os.path.join(d, f"before_char_{ids[0]}.png"))
    cw, ch = a0.width // 2 + 2, a0.height // 2 + 2
    rows = (len(ids) + cols - 1) // cols
    sheet = Image.new("RGB", (cw * cols, (ch * 2 + 4) * rows), (20, 20, 30))
    for i, cid in enumerate(ids):
        for j, tag in enumerate(("before", "after")):
            im = Image.open(os.path.join(d, f"{tag}_char_{cid}.png")).resize((cw - 2, ch - 2), Image.LANCZOS)
            sheet.paste(lab(im, f"{cid} {tag}"), ((i % cols) * cw, (i // cols) * (ch * 2 + 4) + j * ch))
    jpg(sheet, os.path.join(out, "r234_contact_sheet_all_characters.jpg"))
    print("wrote", sorted(os.listdir(out)))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("--lambdas", required=True)
    r.add_argument("--tag", required=True)
    r.add_argument("--out", required=True)
    c = sub.add_parser("compose")
    c.add_argument("--dir", required=True)
    c.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.cmd == "render":
        render(os.path.abspath(a.lambdas), a.tag, a.out)
    else:
        compose(a.dir, a.out)


if __name__ == "__main__":
    main()
