#!/usr/bin/env python3
"""R341 helper: contact sheet from an mp4 (frames at given seconds) with ffmpeg + Pillow. Usage: r341_sheet.py in.mp4 out.jpg cols t1 t2 ..."""
import subprocess, sys, io
from PIL import Image
src, out, cols = sys.argv[1], sys.argv[2], int(sys.argv[3])
ts = [float(x) for x in sys.argv[4:]]
ims = []
for t in ts:
    b = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", src, "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    im = Image.open(io.BytesIO(b)).convert("RGB")
    im.thumbnail((360, 360))
    ims.append(im)
w, h = ims[0].size
rows = (len(ims) + cols - 1) // cols
sheet = Image.new("RGB", (cols * w, rows * h), (20, 20, 20))
for i, im in enumerate(ims):
    sheet.paste(im, ((i % cols) * w, (i // cols) * h))
sheet.save(out, quality=85)
