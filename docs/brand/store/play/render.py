#!/usr/bin/env python3
"""Renders the Google Play listing art to upload-ready PNG files.

The designs live on the Claude Design canvas "VideoMK Google Play listing"; `design/` holds a copy of each artboard
(`*.dc.html`). This script takes the markup of each artboard, points its pictures at the files in `src/`, and photographs it
with headless Chrome at the exact size the store wants.

    python3 docs/brand/store/play/render.py [name-filter]

Output: `out/<name>.png`, 24-bit, no alpha. Needs Google Chrome, Pillow and a network connection (the Inter font comes from Google Fonts).
"""
import json, re, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BLOBS = json.loads((HERE / "blobs.json").read_text())   # canvas upload id -> file in src/


def page(dc: str) -> tuple[str, int, int]:
    body = dc.split("</helmet>", 1)[1].split("</x-dc>", 1)[0]
    w, h = map(int, re.search(r'"\$preview":\{"width":(\d+),"height":(\d+)\}', dc).groups())
    fonts = "".join(re.findall(r'<link rel="stylesheet"[^>]+>', dc))

    def local(m):
        name = BLOBS[m.group(1)]
        png = HERE / "src" / (Path(name).stem + ".png")   # screens: the lossless capture when there is one
        return (png if png.exists() else HERE / "src" / name).as_uri()

    body = re.sub(r"/_blob/([0-9a-f]{32})", local, body)
    return f'<!doctype html><html><head><meta charset="utf-8">{fonts}<style>html,body{{margin:0;background:#fff}}</style></head><body>{body}</body></html>', w, h


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    out = HERE / "out"; out.mkdir(exist_ok=True)
    for f in sorted((HERE / "design").glob("*.dc.html")):
        name = f.name[: -len(".dc.html")]
        name = "Feature-EN" if name == "Main" else name   # the canvas calls its first artboard Main
        if only not in name:
            continue
        html, w, h = page(f.read_text())
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "p.html"; src.write_text(html); shot = Path(d) / "p.png"
            # the window is taller than the art: headless Chrome keeps some of the height for itself
            subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1", f"--window-size={w},{h + 200}",
                            "--virtual-time-budget=8000", f"--screenshot={shot}", src.as_uri()], check=True, capture_output=True)
            Image.open(shot).convert("RGB").crop((0, 0, w, h)).save(out / f"{name}.png", optimize=True)
        print(name, w, h)


if __name__ == "__main__":
    main()
