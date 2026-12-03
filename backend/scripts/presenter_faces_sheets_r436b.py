#!/usr/bin/env python3
"""R436b review sheets of the human presenters' faces, BEFORE and AFTER the feature-contrast fix, through the real renderer (local only: no model, no network, no render service, USD 0).

  presenter_faces_sheets_r436b.py OUTDIR BEFORE_ASSETS AFTER_ASSETS [--no-scenes]

BEFORE_ASSETS and AFTER_ASSETS are folders holding one folder per character (the committed assets of the old and of the new generator). Writes into OUTDIR:
  heads_<id>.png         the head at 60, 120 and 400 px (the height of the head drawing; 60 to 80 px is the real size in a scene), mouths closed / half / wide, on a light and a dark backdrop, before above after
  scene_<name>_<aspect>_<light|dark>_<before|after>.png   v3 sketchboard scenes through the real renderer (1 presenter: each character; 3 presenters: two mixed casts)
  measure_<before|after>.json   the pixel measurements of presenter_face_contrast_r436b.py
  index.html             a mobile-friendly page (light and dark tokens) with all of it and the measured table
"""
import html
import json
import os
import sys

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

BACK = {"light": (244, 241, 234), "dark": (28, 31, 40)}
SIZES = (60, 120, 400)


def use_assets(root):
    vp.DIR = root
    vp.load.cache_clear()
    try:
        from engine.renderer import release_caches
        release_caches()
    except Exception:
        pass


def head_cell(root, cid, head_px, mouth, back):
    u = head_px / 84.0
    ch = vp.Presenter(os.path.join(root, cid), u, 1.0, "front")
    big = Image.new("RGBA", (int(head_px * 3), int(ch.height * u * 1.3 + head_px)), (0, 0, 0, 0))
    ch.draw(big, big.width // 2, big.height - 2, {"mouth": mouth}, only="head")
    bb = big.getbbox()
    cx = (bb[0] + bb[2]) // 2
    W, H = int(head_px * 1.25) + 4, int(head_px * 1.1) + 4
    crop = big.crop((cx - W // 2, bb[1] - 2, cx - W // 2 + W, bb[1] - 2 + H))
    im = Image.new("RGBA", (W, H), back + (255,))
    im.alpha_composite(crop)
    return im


def heads_sheet(before, after, cid):
    cols = [(s, m) for s in (60, 120) for m in ("closed", "half", "wide")] + [(400, "closed")]
    rows = [("light", "before", before), ("light", "after", after), ("dark", "before", before), ("dark", "after", after)]
    cells = {(r, c): head_cell(rows[r][2], cid, cols[c][0], cols[c][1], BACK[rows[r][0]]) for r in range(4) for c in range(len(cols))}
    widths = [max(cells[(r, c)].width for r in range(4)) for c in range(len(cols))]
    heights = [max(cells[(r, c)].height for c in range(len(cols))) for r in range(4)]
    pad, top = 6, 22
    sheet = Image.new("RGB", (sum(widths) + pad * (len(cols) + 1) + 70, sum(heights) + pad * 5 + top), (128, 128, 128))
    d = ImageDraw.Draw(sheet)
    x = 70 + pad
    for c, (s, m) in enumerate(cols):
        d.text((x, 5), f"{s}px {m}", fill=(255, 255, 255))
        y = top + pad
        for r in range(4):
            if c == 0:
                d.text((4, y + 4), f"{rows[r][0]}\n{rows[r][1]}", fill=(255, 255, 255))
            sheet.paste(cells[(r, c)].convert("RGB"), (x, y))
            y += heights[r] + pad
        x += widths[c] + pad
    return sheet


def scenes(out, roots, states=("before", "after")):
    from presenter_humans_stills_r436 import scene_frame
    done = {}
    casts = {**{c: [c] for c in PH.IDS}, "trio_a": ["amara", "elena", "samuel"], "trio_b": ["daniel", "kenji", "amara"]}
    for state in states:
        use_assets(roots[state])
        for name, cast in casts.items():
            for aspect in ("9:16", "16:9"):
                for theme, tn in (("paper", "light"), ("midnight", "dark")):
                    fn = f"scene_{name}_{aspect.replace(':', 'x')}_{tn}_{state}.png"
                    im = scene_frame(cast, cast[0], aspect, theme, "1080p", 4.0).convert("RGB")
                    im.save(os.path.join(out, fn), optimize=True)
                    done.setdefault((name, aspect, tn), {})[state] = fn
    return done


CSS = """:root{--bg:#f6f4ef;--fg:#1d1f24;--mut:#5c6068;--card:#fff;--line:#d9d5cb;--ok:#1b7a3c;--bad:#b3261e}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#15171c;--fg:#e9e7e2;--mut:#a3a7b0;--card:#1f2229;--line:#343841;--ok:#5cd08a;--bad:#ff8a80}}
:root[data-theme=dark]{--bg:#15171c;--fg:#e9e7e2;--mut:#a3a7b0;--card:#1f2229;--line:#343841;--ok:#5cd08a;--bad:#ff8a80}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.45 system-ui,sans-serif;padding:16px}
h1{font-size:1.35rem;margin:.2em 0}h2{font-size:1.1rem;margin:1.6em 0 .4em}h3{font-size:1rem;margin:1em 0 .3em}p,li{color:var(--mut)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px;margin:12px 0;overflow-x:auto}
img{max-width:100%;height:auto;image-rendering:auto;border-radius:6px}table{border-collapse:collapse;font-size:.85rem;width:100%}
td,th{border-bottom:1px solid var(--line);padding:4px 6px;text-align:right;white-space:nowrap}th:first-child,td:first-child{text-align:left}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:8px}.pair figure{margin:0}.pair figcaption{font-size:.8rem;color:var(--mut)}
@media (max-width:560px){.pair.wide{grid-template-columns:1fr}}.ok{color:var(--ok)}.bad{color:var(--bad)}"""


def fmt(v):
    return f"{v:.1f}"


def index(out, before, after, done):
    mb, ma = M.table(before), M.table(after)
    h = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Presenter faces R436b</title><style>{CSS}</style></head><body>",
         "<h1>Presenter faces: mouth and nose contrast (R436b)</h1>",
         "<p>Before and after the feature-contrast rule. Heads at 60, 120 and 400 px tall (60 to 80 px is the real size in a scene), mouths closed, half open and wide, on a light and a dark backdrop. "
         "Pixel measurements below are on rendered pixels (resvg), the skin colour as the reference.</p>"]
    h.append("<h2>Measured contrast against the skin</h2><div class='card'><table><tr><th>character @ head px</th><th>mouth dE before</th><th>after</th><th>mouth ratio before</th><th>after</th><th>nose dE before</th><th>after</th><th>brow dE before</th><th>after</th></tr>")
    for key in ma:
        b, a = mb[key], ma[key]
        h.append(f"<tr><td>{key}</td><td>{fmt(b['mouth_closed']['feature_de'])}</td><td class=ok>{fmt(a['mouth_closed']['feature_de'])}</td><td>{b['mouth_closed']['feature_ratio']:.2f}</td><td class=ok>{a['mouth_closed']['feature_ratio']:.2f}</td>"
                 f"<td>{fmt(b['nose']['dark_de'])}</td><td class=ok>{fmt(a['nose']['dark_de'])}</td><td>{fmt(b['brow']['de'])}</td><td class=ok>{fmt(a['brow']['de'])}</td></tr>")
    h.append("</table><p>Closed smile (the most common mouth). dE = CIELAB distance from the skin; ratio = WCAG luminance ratio; nose = the strongest darker-than-skin feature (shadow, wing, nostril).</p></div>")
    for cid in PH.IDS:
        h.append(f"<h2>{html.escape(PH.HUMANS[cid]['name'])}</h2><div class='card'><img src='heads_{cid}.png' alt='heads of {cid} before and after'></div>")
    if done:
        h.append("<h2>In a scene (1080p frames, v3 sketchboard layout, the real renderer)</h2>")
        for (name, aspect, tn), pair in done.items():
            wide = " wide" if aspect == "16:9" else ""
            h.append(f"<h3>{html.escape(name)} {aspect} {tn}</h3><div class='pair{wide}'><figure><img loading='lazy' src='{pair['before']}' alt=''><figcaption>before</figcaption></figure><figure><img loading='lazy' src='{pair['after']}' alt=''><figcaption>after</figcaption></figure></div>")
    h.append("</body></html>")
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write("\n".join(h))
    json.dump(mb, open(os.path.join(out, "measure_before.json"), "w"), indent=1)
    json.dump(ma, open(os.path.join(out, "measure_after.json"), "w"), indent=1)


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    out, before, after = argv[0], os.path.abspath(argv[1]), os.path.abspath(argv[2])
    os.makedirs(out, exist_ok=True)
    for cid in PH.IDS:
        use_assets(before)
        # the sheet draws both states with their own folders (Presenter takes a folder, so no cache is shared)
        heads_sheet(before, after, cid).save(os.path.join(out, f"heads_{cid}.png"), optimize=True)
    done = {} if "--no-scenes" in argv else scenes(out, {"before": before, "after": after})
    index(out, before, after, done)
    print(os.path.join(out, "index.html"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
