#!/usr/bin/env python3
"""Builds r242_17_before_after_75p_22v.jpg: the owner's screenshot (strip thumbnails blurred for privacy) next to the new mock. Needs Pillow (repo .venv)."""
import sys, os
from PIL import Image, ImageDraw, ImageFont, ImageFilter
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "..")
src = sys.argv[1] if len(sys.argv) > 1 else "/Users/chleiva/.claude/uploads/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/7727c7d0-image.jpg"
b = Image.open(src).convert("RGB")
region = (60, 330, 780, 440)  # the photo strip (children's faces): blurred before it is committed
b.paste(b.crop(region).filter(ImageFilter.GaussianBlur(26)), region[:2])
b.save(os.path.join(HERE, "before_owner_75p_22v_blurred.jpg"), quality=85)
a = Image.open(os.path.join(OUT, "r242_02_create_75p_22v_dark.jpg")).convert("RGB")
W = 824; b = b.resize((W, int(b.height * W / b.width)), Image.LANCZOS)
H = max(a.height, b.height); pad = 56; top = 120
canvas = Image.new("RGB", (W * 2 + pad * 3, H + top + pad), (21, 22, 29))
d = ImageDraw.Draw(canvas)
f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 40); f2 = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 28)
d.text((pad, 34), "BEFORE: Android build 479403", font=f, fill=(255, 255, 255)); d.text((pad * 2 + W, 34), "AFTER: one flow (design)", font=f, fill=(170, 168, 255))
d.text((pad, 82), "Warning, 22 summaries, 22 lines, forced 30 s", font=f2, fill=(162, 168, 188)); d.text((pad * 2 + W, 82), "One price, one time, normal chips, 97 items in one strip", font=f2, fill=(162, 168, 188))
canvas.paste(b, (pad, top)); canvas.paste(a, (pad * 2 + W, top))
canvas = canvas.resize((canvas.width * 3 // 4, canvas.height * 3 // 4), Image.LANCZOS)
p = os.path.join(OUT, "r242_17_before_after_75p_22v.jpg")
for q in (86, 80, 74, 68, 62):
    canvas.save(p, quality=q, optimize=True, progressive=True)
    if os.path.getsize(p) < 300_000: break
print(p, canvas.size, os.path.getsize(p) // 1024, "KB q", q)
