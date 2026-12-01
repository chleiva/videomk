"""Frame geometry: aspects, safe areas, layouts and regions. Pure.

A REGION is a rectangle in normalised frame units (x, y, w, h in 0..1). A LAYOUT is a named set of regions for an aspect. Clips refer to regions by name (or give a rectangle of their own);
the renderer turns a region into pixels with `Rect.px` (even numbers, so every codec and scaler is happy).
"""
import math
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

ASPECTS = ("16:9", "9:16", "1:1", "4:5")
BASE = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}   # 1080p; the short side is 1080
RESOLUTIONS = {"720p": 720, "1080p": 1080, "2160p": 2160}
FPS = 30
EPS = 1e-6

# Safe areas as insets (left, top, right, bottom) in frame fractions: where text and faces must stay. 16:9 and 1:1: the EBU graphics safe area (5 %). 9:16: the platform bars (bottom about
# 300 px of 1920 = 15.6 %, right about 150 px of 1080 = 14 %; sources disagree, docs/EDIT_DIRECTOR_R328.md section 2, the conservative end). 4:5: a feed card with a caption under it.
SAFE = {"16:9": (0.05, 0.05, 0.05, 0.05), "9:16": (0.05, 0.08, 0.14, 0.16), "1:1": (0.05, 0.05, 0.05, 0.05), "4:5": (0.05, 0.06, 0.05, 0.10)}

MIN_PANEL_PX = 480       # a panel narrower or shorter than this (at 1080p) cannot show a person or a board: use another layout (the validator says so)
GUTTER = 0.0             # panels touch by default; a layout may leave a gutter


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    def right(self) -> float:
        return self.x + self.w

    def bottom(self) -> float:
        return self.y + self.h

    def inside(self, o: "Rect", tol: float = 1e-4) -> bool:
        return self.x >= o.x - tol and self.y >= o.y - tol and self.right() <= o.right() + tol and self.bottom() <= o.bottom() + tol

    def overlaps(self, o: "Rect", tol: float = 1e-4) -> bool:
        return self.x < o.right() - tol and o.x < self.right() - tol and self.y < o.bottom() - tol and o.y < self.bottom() - tol

    def px(self, fw: int, fh: int) -> Tuple[int, int, int, int]:
        """(x, y, w, h) in pixels, all even; the edges are rounded so two touching regions still touch."""
        x0, y0 = _even(self.x * fw), _even(self.y * fh)
        x1, y1 = _even(self.right() * fw), _even(self.bottom() * fh)
        return x0, y0, max(2, x1 - x0), max(2, y1 - y0)

    def as_list(self) -> list:
        return [round(self.x, 5), round(self.y, 5), round(self.w, 5), round(self.h, 5)]


def _even(v: float) -> int:
    return int(round(v)) // 2 * 2


FULL = Rect(0.0, 0.0, 1.0, 1.0)


def frame_size(aspect: str, resolution: str = "1080p") -> Tuple[int, int]:
    """(width, height) of the output: the 1080p base scaled by the resolution (short side 720 / 1080 / 2160), even numbers."""
    if aspect not in BASE:
        raise ValueError(f"unknown aspect {aspect!r}")
    k = RESOLUTIONS.get(resolution, 1080) / 1080.0
    w, h = BASE[aspect]
    return _even(w * k), _even(h * k)


def safe_rect(aspect: str) -> Rect:
    l, t, r, b = SAFE[aspect]
    return Rect(l, t, 1.0 - l - r, 1.0 - t - b)


def is_wide(aspect: str) -> bool:
    return BASE[aspect][0] > BASE[aspect][1]


# ----------------------------------------------------------------------------------- layouts
# name -> (region names, what it is). Panel layouts take a `share` (the first panel's share of the split axis) and a `gutter`.
LAYOUTS: Dict[str, str] = {
    "full": "one region: the whole frame",
    "split_lr": "two panels side by side: `a` on the left, `b` on the right",
    "split_rl": "two panels side by side: `a` on the right, `b` on the left",
    "split_tb": "two panels stacked: `a` on top, `b` below",
    "split_bt": "two panels stacked: `a` below, `b` on top",
    "pip_br": "`main` is the whole frame, `pip` a small window in the bottom-right corner (inside the safe area)",
    "pip_bl": "`main` is the whole frame, `pip` a small window in the bottom-left corner",
    "pip_tr": "`main` is the whole frame, `pip` a small window in the top-right corner",
    "pip_tl": "`main` is the whole frame, `pip` a small window in the top-left corner",
}
PIP_SHARE = 0.28   # the width of a picture-in-picture window as a share of the frame's short side... of the width (height follows the frame's aspect)


def adapt(layout: str, aspect: str) -> str:
    """A side-by-side layout in a tall frame is two slivers: it becomes stacked (and back). `full` and `pip_*` are the same in every aspect."""
    if layout in ("split_lr", "split_rl") and not is_wide(aspect) and aspect != "1:1":
        return "split_tb" if layout == "split_lr" else "split_bt"
    return layout


def regions(layout: str, aspect: str, share: float = 0.5, gutter: float = GUTTER) -> Dict[str, Rect]:
    """The named regions of a layout in a frame. `share` is the first region's share of the split axis (clamped 0.2 to 0.8)."""
    if layout not in LAYOUTS:
        raise ValueError(f"unknown layout {layout!r}")
    if aspect not in BASE:
        raise ValueError(f"unknown aspect {aspect!r}")
    s = min(0.8, max(0.2, float(share)))
    g = min(0.1, max(0.0, float(gutter)))
    if layout == "full":
        return {"full": FULL}
    if layout in ("split_lr", "split_rl"):
        first, second = Rect(0.0, 0.0, s - g / 2, 1.0), Rect(s + g / 2, 0.0, 1.0 - s - g / 2, 1.0)
        return {"a": first, "b": second} if layout == "split_lr" else {"a": Rect(1.0 - first.w, 0.0, first.w, 1.0), "b": Rect(0.0, 0.0, 1.0 - first.w - g, 1.0)}
    if layout in ("split_tb", "split_bt"):
        first, second = Rect(0.0, 0.0, 1.0, s - g / 2), Rect(0.0, s + g / 2, 1.0, 1.0 - s - g / 2)
        return {"a": first, "b": second} if layout == "split_tb" else {"a": Rect(0.0, 1.0 - first.h, 1.0, first.h), "b": Rect(0.0, 0.0, 1.0, 1.0 - first.h - g)}
    # picture in picture: inside the safe area, 4 % off its edge
    sf = safe_rect(aspect)
    fw, fh = BASE[aspect]
    w = PIP_SHARE
    h = w * fw / fh * (9.0 / 16.0) if is_wide(aspect) else w * fw / fh * (16.0 / 9.0)
    h = min(h, 0.4)
    m = 0.02
    x = sf.x + m if layout.endswith("l") else sf.right() - m - w
    y = sf.y + m if layout.startswith("pip_t") else sf.bottom() - m - h
    return {"main": FULL, "pip": Rect(x, y, w, h)}


def region_by_name(layout: str, aspect: str, name: str, share: float = 0.5, gutter: float = GUTTER) -> Optional[Rect]:
    return regions(layout, aspect, share, gutter).get(name)


def panel_too_small(rect: Rect, aspect: str) -> bool:
    """A panel under MIN_PANEL_PX on a side at 1080p."""
    fw, fh = BASE[aspect]
    return rect.w * fw < MIN_PANEL_PX - 1 or rect.h * fh < MIN_PANEL_PX - 1


def cover_zoom(pw: float, ph: float, angle_deg: float) -> float:
    """The least zoom at which a pw x ph window, rotated by up to `angle_deg` about its centre, stays filled by an image that covers the window at zoom 1 (no empty corners)."""
    a = math.radians(abs(angle_deg))
    return math.cos(a) + max(pw / ph, ph / pw) * math.sin(a)


def share_for_source(src_w: int, src_h: int, aspect: str, lo: float = 0.3, hi: float = 0.55) -> float:
    """The share of a SIDE-BY-SIDE split a person's panel needs so the recording is cropped by at most about 10 % (its own shape at the full frame height), clamped to lo..hi."""
    fw, fh = BASE[aspect]
    want = (src_w / float(src_h)) * fh / fw
    return min(hi, max(lo, want * 1.08))
