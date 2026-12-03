"""R432: measure the contrast of text over a picture ON RENDERED PIXELS (no model of the drawing code, no assumptions about the treatment).

`probe(render)` calls `render()` (any function that returns the finished frame as a PIL image) twice:
  1. with `Canvas.text` switched off: the picture with everything the scene draws EXCEPT glyphs (scrims, glass, frosted blur, pills, shadows are Canvas.text calls too, so they vanish as well);
     every text call is recorded (position, size, weight, fill);
  2. normally: the frame as it is.
The glyph mask is the recorded light-ink calls drawn white on black by the real Canvas at the same scale. Result:
  ink       relative luminance of the glyphs as drawn (97th percentile of the covered pixels of frame 2: the ink at its peak, with the alpha of a faded ink)
  worst     the brightest 1 percent (p99) of what sits under the glyphs in frame 1 (relative luminance, WCAG): the pixels that fight a light ink
  worst_max the single brightest pixel under the glyphs
  contrast  (ink + 0.05) / (worst + 0.05), the WCAG ratio of the ink against the worst of the picture under it; `contrast_max` the same against the single worst pixel
  bbox      the glyph bounding box in design units (x0, y0, x1, y1)
Only LIGHT inks are measured (the brand ink is white; the dark shadow and dark glass are not text).
"""
import contextlib
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from engine.canvas import Canvas


def rel_lum(arr: np.ndarray) -> np.ndarray:
    """WCAG relative luminance of an (h, w, 3) uint8 array."""
    c = arr.astype(np.float32) / 255.0
    lin = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]


def ratio(a: float, b: float) -> float:
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


@contextlib.contextmanager
def recording(calls: List[Dict[str, Any]]):
    """Canvas.text records its call and draws nothing."""
    orig = Canvas.text

    def rec(self, x, y, s, weight="regular", size=40, fill=(255, 255, 255, 255), anchor="la", dy=0.0):
        calls.append({"x": x, "y": y, "s": s, "weight": weight, "size": size, "fill": tuple(fill), "anchor": anchor, "dy": dy, "dims": (self.W, self.H, self.ss)})

    Canvas.text = rec
    try:
        yield
    finally:
        Canvas.text = orig


def is_light_ink(c: Dict[str, Any], min_alpha: int = 120) -> bool:
    f = c["fill"]
    a = int(f[3]) if len(f) == 4 else 255
    return a >= min_alpha and sum(f[:3]) >= 600 and bool(str(c["s"]).strip())


def probe(render: Callable[[], Image.Image], select: Optional[Callable[[Dict[str, Any]], bool]] = None) -> Dict[str, Any]:
    calls: List[Dict[str, Any]] = []
    with recording(calls):
        bg = render()
    full = render()
    if not calls:
        return {"ok": False, "why": "no text drawn"}
    dims = max((c["dims"] for c in calls), key=lambda d: d[0] * d[1])
    sel = [c for c in calls if c["dims"] == dims and (select(c) if select else is_light_ink(c))]
    if not sel:
        return {"ok": False, "why": "no light ink drawn"}
    W, H, ss = dims
    cv = Canvas(W, H, ss=ss)
    for c in sel:
        cv.text(c["x"], c["y"], c["s"], c["weight"], c["size"], (255, 255, 255, 255), anchor=c["anchor"], dy=c["dy"])
    mask_im = cv.to_rgb().convert("L")
    if mask_im.size != full.size:
        mask_im = mask_im.resize(full.size, Image.LANCZOS)
    mask = np.asarray(mask_im)
    fl, bl = rel_lum(np.asarray(full.convert("RGB"))), rel_lum(np.asarray(bg.convert("RGB")))
    region = mask >= 100
    if region.sum() == 0:
        return {"ok": False, "why": "empty glyph mask"}
    ink = float(np.percentile(fl[region], 97))     # thin small text has few full-coverage pixels (a stroke narrower than an output pixel never reaches full coverage): the 97th percentile of the covered pixels is the ink at its peak
    worst = float(np.percentile(bl[region], 99))
    worst_max = float(bl[region].max())
    ys, xs = np.nonzero(region)
    k = W / float(full.size[0])
    return {"ok": True, "ink": ink, "worst": worst, "worst_max": worst_max, "contrast": ratio(ink, worst), "contrast_max": ratio(ink, worst_max),
            "bbox": (float(xs.min() * k), float(ys.min() * k), float(xs.max() * k + k), float(ys.max() * k + k)), "calls": len(sel),
            "size": min(c["size"] for c in sel), "bold": all(c["weight"] in ("bold", "semibold") for c in sel)}


@contextlib.contextmanager
def glyphs_hidden():
    """PIL text draws nothing (dynamic mode draws its pop texts with ImageDraw): the layers it pastes are empty, the scrims and blurs stay."""
    from PIL import ImageDraw
    orig = ImageDraw.ImageDraw.text

    def none(self, *a, **k):
        return None

    ImageDraw.ImageDraw.text = none
    try:
        yield
    finally:
        ImageDraw.ImageDraw.text = orig


def probe_dynamic(render: Callable[[], Image.Image], min_pixels: int = 40) -> Dict[str, Any]:
    """Dynamic mode: frame 1 has no glyphs (see glyphs_hidden), frame 2 is as drawn. The glyphs are the pixels that became much brighter than the picture under them
    (white ink: at least half of the way to white), so a text that sits on a picture too bright to show it has NO glyph pixels and the probe fails loudly. Same result keys as `probe`."""
    with glyphs_hidden():
        bg = render()
    full = render()
    fl, bl = rel_lum(np.asarray(full.convert("RGB"))), rel_lum(np.asarray(bg.convert("RGB")))
    gap = fl - bl
    mask = gap > (0.5 * (1.0 - bl) + 0.02)
    if int(mask.sum()) < min_pixels:
        return {"ok": False, "why": "no glyph pixels: nothing reads against the picture", "pixels": int(mask.sum())}
    ink = float(np.median(fl[mask]))
    worst = float(np.percentile(bl[mask], 99))
    ys, xs = np.nonzero(mask)
    return {"ok": True, "ink": ink, "worst": worst, "worst_max": float(bl[mask].max()), "contrast": ratio(ink, worst), "contrast_max": ratio(ink, float(bl[mask].max())), "pixels": int(mask.sum()),
            "bbox_px": (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)}
