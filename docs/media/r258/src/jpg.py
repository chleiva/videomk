import sys, glob, os
from PIL import Image
tmp, out = sys.argv[1], sys.argv[2]
for f in sorted(glob.glob(tmp + "/*.png")):
    im = Image.open(f).convert("RGB"); name = os.path.basename(f)[:-4] + ".jpg"; p = os.path.join(out, name)
    for q in (88, 82, 76, 70, 64, 58, 52):
        im.save(p, quality=q, optimize=True, progressive=True)
        if os.path.getsize(p) < 300_000: break
    print(name, im.size, os.path.getsize(p) // 1024, "KB q", q)
