#!/usr/bin/env python3
"""R436c review sheets of the human presenters' faces, through the real renderer (local only: no model, no network, no render service, USD 0).

  presenter_faces_sheets_r436c.py OUTDIR [--no-scenes] [--no-ship-scenes] [--before-r436b FOLDER]

Writes into OUTDIR:
  ship_<id>.png                  the five characters AS THEY SHIP (the committed assets): the head at 60, 120 and 400 px, mouths closed / half / wide, on a light and a dark backdrop
  lips_<name>.png                the contrast character (Amara) with each candidate lip colour (and the R436b lip, "too white"), same grid
  scene_ship_<id>_<aspect>_<light|dark>.png, scene_lip_<name>_<aspect>_<light|dark>.png   v3 sketchboard scenes through the real renderer (1080p; 9:16 and 16:9)
  lips_measure.json              the lip colours in CIELAB and the rendered-pixel measurements of every candidate
  index.html                     a mobile-friendly page (light and dark tokens)
The candidate folders are built into a temporary directory from the generator (one rule, four hues); the shipping assets are the committed ones.
"""
import html
import json
import os
import shutil
import sys
import tempfile

REPO = os.environ.get("R436_REPO") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(REPO, "backend", "lambdas"))
sys.path.insert(0, os.path.join(REPO, "backend"))
sys.path.insert(0, os.path.join(REPO, "backend", "scripts"))
os.environ.setdefault("PRESENTERS", "1")
os.environ.setdefault("WHITEBOARD_DIR", os.path.join(REPO, "backend", "tests", "fixtures", "whiteboard"))

from PIL import Image, ImageDraw  # noqa: E402

from common import presenter_humans as PH  # noqa: E402
from engine import vector_presenter as vp  # noqa: E402
import presenter_face_contrast_r436b as M  # noqa: E402
import presenter_faces_sheets_r436b as S  # noqa: E402
import presenter_humans_r436 as gen  # noqa: E402

BACK = S.BACK
COLS = [(60, "closed"), (60, "half"), (120, "closed"), (120, "wide"), (400, "closed")]
LABEL = {"rose": "A rose", "coral": "B coral", "terracotta": "C terracotta", "raspberry": "D raspberry"}
CAND = list(gen.LIP_HUES)


def grid(rows, cid):
    """rows: [(label, assets root, backdrop name)]; one image."""
    cells = {(r, c): S.head_cell(rows[r][1], cid, COLS[c][0], COLS[c][1], BACK[rows[r][2]]) for r in range(len(rows)) for c in range(len(COLS))}
    widths = [max(cells[(r, c)].width for r in range(len(rows))) for c in range(len(COLS))]
    heights = [max(cells[(r, c)].height for c in range(len(COLS))) for r in range(len(rows))]
    pad, top, left = 6, 22, 110
    sheet = Image.new("RGB", (left + sum(widths) + pad * (len(COLS) + 1), top + sum(heights) + pad * (len(rows) + 1)), (128, 128, 128))
    d = ImageDraw.Draw(sheet)
    x = left + pad
    for c, (s, m) in enumerate(COLS):
        d.text((x, 5), f"{s}px {m}", fill=(255, 255, 255))
        y = top + pad
        for r in range(len(rows)):
            if c == 0:
                d.text((4, y + 4), f"{rows[r][0]}\n{rows[r][2]}", fill=(255, 255, 255))
            sheet.paste(cells[(r, c)].convert("RGB"), (x, y))
            y += heights[r] + pad
        x += widths[c] + pad
    return sheet


def build_candidates(tmp):
    """One root per candidate, each holding an `amara` folder drawn with that lip. Amara's recipe is restored afterwards."""
    recipe = PH.HUMANS["amara"]["recipe"]
    old = recipe.get("lip_kind")
    roots = {}
    try:
        for k in CAND:
            recipe["lip_kind"] = k
            roots[k] = os.path.join(tmp, k)
            gen.build("amara", roots[k])
    finally:
        if old is None:
            recipe.pop("lip_kind", None)
        else:
            recipe["lip_kind"] = old
    return roots


def scene_set(name_prefix, states, out, aspects=("9:16", "16:9")):
    """states: [(key, cast id, assets root)] -> {(key, aspect, tone): filename}"""
    from presenter_humans_stills_r436 import scene_frame
    done = {}
    for key, cid, root in states:
        S.use_assets(root)
        for aspect in aspects:
            for theme, tn in (("paper", "light"), ("midnight", "dark")):
                fn = f"scene_{name_prefix}_{key}_{aspect.replace(':', 'x')}_{tn}.png"
                scene_frame([cid], cid, aspect, theme, "1080p", 4.0).convert("RGB").save(os.path.join(out, fn), optimize=True)
                done[(key, aspect, tn)] = fn
    return done


def lip_row(root, label, skin):
    folder = os.path.join(root, "amara")
    if label == "r436b":                                 # the R436b rule (derived pale lip), for the comparison row
        lip = gen.contrast_from(skin, gen.LIP_LIGHT, gen.LIP_DE, gen.LIP_RATIO)
        part = gen.contrast_from(lip, gen.NEAR_BLACK, gen.PART_DE)
    else:
        lc = gen.lip_colors(skin, label)
        lip, part = lc["lip"], lc["part"]
    return {"label": label, "lip": lip, "part": part, "m": {str(s): {m: M.mouth_metrics(folder, m, skin, s) for m in ("closed", "half", "wide")} for s in (60, 120, 400)}}


CSS = S.CSS + """.sw{display:inline-block;width:1.1em;height:1.1em;border-radius:3px;vertical-align:-.2em;border:1px solid var(--line)}.pick{outline:2px solid var(--ok);outline-offset:2px}h2 small{font-weight:400;color:var(--mut)}"""


def index(out, tmp_roots, measures, ship_scenes, lip_scenes, before_root):
    skin = PH.HUMANS["amara"]["recipe"]["skin"]
    chosen = gen.LIP_DEFAULT
    h = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Presenter faces R436c</title><style>{CSS}</style></head><body>",
         "<h1>Presenter faces R436c: classic faces, one contrast face</h1>",
         "<p>Owner choice (3 Dec 2026): the ORIGINAL faces (classic) for Elena, Daniel, Kenji and Samuel; the new face (visible lips and nose, contrast) for Amara, the deep brown character, with a warmer, "
         "more saturated lip because the R436b lip read as white. Heads at 60, 120 and 400 px tall (60 to 80 px is the real size in a scene) on a light and a dark backdrop, then real 1080p scenes.</p>",
         "<h2>The five as they will ship</h2>"]
    for cid in PH.IDS:
        st = PH.face_style(cid)
        h.append(f"<h3>{html.escape(PH.HUMANS[cid]['name'])} <small>({st} face)</small></h3><div class='card'><img src='ship_{cid}.png' alt='heads of {cid}'></div>")
    h.append("<h2>Lip colour candidates for the contrast face <small>(Amara)</small></h2>")
    h.append("<p>One rule, four hues. Each lip is the lightness closest to the skin that stands at least 26 CIELAB units and 2.2:1 (WCAG luminance) off the skin, at a real chroma (C* 44 to 50, floor 30). "
             "The darker lip line, the dark rims above and under the lips, the cupid's bow and a same-hue highlight carry the rest of the legibility. Row 0 is the R436b lip the owner called too white.</p>")
    h.append("<div class='card'><table><tr><th>candidate</th><th>lip</th><th>L*</th><th>C*</th><th>h</th><th>dE vs skin</th><th>ratio</th><th>lip line dE</th><th>rendered mouth dE @60/120/400</th><th>rendered mouth ratio @60</th></tr>")
    for k in ["r436b"] + CAND:
        row = measures[k]
        lip = row["lip"]
        L, C, hh = gen.lch_of(lip)
        pick = " class=pick" if k == chosen else ""
        r60, r120, r400 = (row["m"][s]["closed"] for s in ("60", "120", "400"))
        name = "0 R436b (too white)" if k == "r436b" else LABEL[k] + (" (default)" if k == chosen else "")
        h.append(f"<tr><td{pick}>{html.escape(name)}</td><td><span class='sw' style='background:{lip}'></span> {lip}</td><td>{L:.1f}</td><td>{C:.1f}</td><td>{hh:.0f}</td><td>{gen.delta_e(lip, skin):.1f}</td><td>{gen.lum_ratio(lip, skin):.2f}</td>"
                 f"<td>{gen.delta_e(row['part'], lip):.1f}</td><td>{r60['feature_de']:.1f} / {r120['feature_de']:.1f} / {r400['feature_de']:.1f}</td><td>{r60['feature_ratio']:.2f}</td></tr>")
    h.append("</table><p>Skin #7a4a35 (L* 36.5, C* 27.7). Rendered values: the strongest contrast reached by a third of a mouth width of pixels of the closed mouth (lips, lip line, rim), composited on the flat skin colour (resvg).</p></div>")
    for k in ["r436b"] + CAND:
        title = "0 R436b (too white)" if k == "r436b" else LABEL[k] + (" (default)" if k == chosen else "")
        h.append(f"<h3>{html.escape(title)}</h3><div class='card'><img src='lips_{k}.png' alt='{k}'></div>")
    if lip_scenes:
        h.append("<h2>Candidates in a scene <small>(1080p, v3 sketchboard, the real renderer)</small></h2>")
        for aspect in ("9:16", "16:9"):
            for tn in ("light", "dark"):
                wide = " wide" if aspect == "16:9" else ""
                figs = "".join(f"<figure><img loading='lazy' src='{lip_scenes[(k, aspect, tn)]}' alt=''><figcaption>{html.escape('0 R436b' if k == 'r436b' else LABEL[k])}</figcaption></figure>" for k in ["r436b"] + CAND)
                h.append(f"<h3>{aspect} {tn}</h3><div class='pair{wide}' style='grid-template-columns:repeat(auto-fit,minmax(150px,1fr))'>{figs}</div>")
    if ship_scenes:
        h.append("<h2>The five in a scene <small>(as they ship)</small></h2>")
        for aspect in ("9:16", "16:9"):
            for tn in ("light", "dark"):
                figs = "".join(f"<figure><img loading='lazy' src='{ship_scenes[(c, aspect, tn)]}' alt=''><figcaption>{html.escape(PH.HUMANS[c]['name'])} ({PH.face_style(c)})</figcaption></figure>" for c in PH.IDS)
                h.append(f"<h3>{aspect} {tn}</h3><div class='pair' style='grid-template-columns:repeat(auto-fit,minmax(150px,1fr))'>{figs}</div>")
    h.append("</body></html>")
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write("\n".join(h))


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    out = os.path.abspath(argv[0])
    os.makedirs(out, exist_ok=True)
    before = argv[argv.index("--before-r436b") + 1] if "--before-r436b" in argv else None
    ship_root = vp.DIR
    tmp = tempfile.mkdtemp(prefix="r436c_")
    try:
        roots = build_candidates(tmp)
        if before:                                       # the R436b lip, for the comparison row
            roots["r436b"] = os.path.abspath(before)
        else:
            roots["r436b"] = None
        order = ["r436b"] + CAND if roots["r436b"] else CAND
        skin = PH.HUMANS["amara"]["recipe"]["skin"]
        for cid in PH.IDS:
            grid([("ship", ship_root, "light"), ("ship", ship_root, "dark")], cid).save(os.path.join(out, f"ship_{cid}.png"), optimize=True)
        for k in order:
            grid([(k, roots[k], "light"), (k, roots[k], "dark")], "amara").save(os.path.join(out, f"lips_{k}.png"), optimize=True)
        measures = {k: lip_row(roots[k], k, skin) for k in order}
        json.dump(measures, open(os.path.join(out, "lips_measure.json"), "w"), indent=1)
        ship_scenes = lip_scenes = {}
        if "--no-scenes" not in argv:
            if "--no-ship-scenes" not in argv:
                ship_scenes = scene_set("ship", [(c, c, ship_root) for c in PH.IDS], out)
            lip_scenes = scene_set("lip", [(k, "amara", roots[k]) for k in order], out)
        S.use_assets(ship_root)
        index(out, roots, measures, ship_scenes, lip_scenes, before)
    finally:
        S.use_assets(ship_root)
        shutil.rmtree(tmp, ignore_errors=True)
    print(os.path.join(out, "index.html"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
