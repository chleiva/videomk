"""Decode the QR matrices that frontend/src/lib/qr.ts makes with a real decoder (OpenCV) and compare the text (R443, docs/WEB_FREE_LOCK_R443.md).

  node --experimental-strip-types <dump.mts> > qr.json     # [{u: text, m: [rows of 0/1]}]  (the dump script imports lib/qr.ts and calls qrMatrix)
  python3 frontend/scripts/check-qr.py qr.json

Exit 0 only when every matrix decodes to exactly its text. No network."""
import json
import sys

import cv2
import numpy as np

if sys.argv[1].endswith(".png"):   # python3 check-qr.py shot.png [expected text]: a screenshot of the QR as the browser draws it
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(cv2.imread(sys.argv[1]))
    ok = text == (sys.argv[2] if len(sys.argv) > 2 else text) and text != ""
    print(("PASS" if ok else "FAIL"), "screenshot decodes to", repr(text))
    sys.exit(0 if ok else 1)

items = json.load(open(sys.argv[1]))
bad = 0
for it in items:
    m = np.array([[int(c) for c in row] for row in it["m"]], dtype=np.uint8)
    q, scale = 4, 8
    img = np.full(((m.shape[0] + 2 * q) * scale,) * 2, 255, dtype=np.uint8)
    for y in range(m.shape[0]):
        for x in range(m.shape[1]):
            if m[y, x]:
                img[(y + q) * scale:(y + q + 1) * scale, (x + q) * scale:(x + q + 1) * scale] = 0
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    ok = text == it["u"]
    bad += 0 if ok else 1
    print(("PASS" if ok else "FAIL"), f"v{(m.shape[0] - 17) // 4}", repr(it["u"][:60]), "" if ok else f"decoded={text!r}")
print(f"{len(items) - bad}/{len(items)} decoded correctly")
sys.exit(1 if bad else 0)
