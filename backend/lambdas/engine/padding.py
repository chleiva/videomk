"""R383, flat padding around a recording (docs/VIDEO_MATTING_R344.md section 9): a clip that is a branded card (a saturated frame, a header, an inner picture rectangle, a flat band below).

Two small, deterministic, numpy-only helpers, both conservative: when unsure they do NOTHING.

  content_rect   finds the inner picture of such a clip from a few frames of it: a side is padding only if (a) the strip from the frame's edge to the line is the SAME in every sampled frame (static) and (b) the line
                 itself is a hard, straight, colour step over most of its length. The live picture (the person, the room, burned-in captions, anything that moves) is therefore always inside the rectangle.
                 Nothing here looks for faces and nothing is ever cut from a picture that moves: only static, flat, hard-edged padding is dropped. A normal selfie or screen recording has no such line: None.
  padding_zone   the pixels of ONE frame that are large, uniform-colour, flat areas spanning most of the frame (a flat band, letterbox, solid background card): the person model must never call those person.

No AWS, no model, no network: USD 0.
"""
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

SAMPLE_SIDE = 480          # px: the long side the sampled frames are decoded at
SAMPLES = 5                # frames, spread over the clip
STATIC_DIFF = 4.0          # grey levels (mean of |dR|,|dG|,|dB|): a pixel is static when no sampled frame differs from the median by more than this. Rendered graphics are noise-free; a camera's wall, desk or table never is
STATIC_SHARE = 0.95        # share of a strip's pixels that must be static
FLAT_STD = 3.0             # a strip is graphic padding when most of it is spatially flat (local 3 x 5 colour spread below this): text and waves are small, a wall, desk or room is textured by the camera's noise
FLAT_SHARE = 0.70
STEP_MIN = 60.0            # |dR|+|dG|+|dB| across the line for a hard step
STEP_SHARE = 0.45          # share of the line's length that must be a hard step (a notch or a logo may interrupt it)
LIVE_TOL = 0.05           # share of an outside strip that may be live (anti-aliasing at the picture edge, a logo)
MAX_INSET = 0.40           # a side is never cropped more than this share of its dimension
MIN_KEEP = 0.40            # at most 60 % of the frame area is dropped
MIN_GAIN = 0.04            # the dropped share must be worth the change (4 % of the frame)
PAD_FLAT_STD = 2.0         # padding_zone: local (5 x 5) colour spread below this
PAD_SPREAD = 16.0          # padding_zone: |R|+|G|+|B| distance from the zone's median colour
PAD_MIN_AREA = 0.04        # padding_zone: share of the frame a zone must have
PAD_SPAN = 0.75            # padding_zone: and span this share of the frame's width or height
PAD_EDGE = 30              # padding_zone: |R|+|G|+|B| step at the zone's boundary that counts as hard
PAD_EDGE_SHARE = 0.6       # padding_zone: share of the zone's boundary (inside the frame) that must be hard
PAD_SATURATION = 40        # padding_zone: max(rgb) - min(rgb): grey, black and white clothing and walls are never padding


def sample_times(duration: float, n: int = SAMPLES) -> List[float]:
    d = max(0.0, float(duration or 0.0))
    if d < 1.0:
        return [0.0]
    return [round(d * (k + 0.5) / n, 3) for k in range(n)]


def sample_frames(ffmpeg: str, src: str, duration: float, input_args: Sequence[str] = (), side: int = SAMPLE_SIDE, timeout: int = 40) -> List[np.ndarray]:
    """A few small RGB frames of `src` (any readable path or signed link): one ffmpeg call. [] on any failure (the caller then does nothing). The size comes from the first frame via a probe line."""
    from io import BytesIO

    from PIL import Image

    vf = f"scale='if(gte(iw,ih),{side},-2)':'if(gte(iw,ih),-2,{side})':flags=area"
    outs: List[np.ndarray] = []
    try:
        for t in sample_times(duration):
            r = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", *input_args, "-ss", f"{t:.3f}", "-i", src, "-vf", vf, "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
                               capture_output=True, timeout=timeout)
            if r.returncode != 0 or not r.stdout:
                return []
            outs.append(np.asarray(Image.open(BytesIO(r.stdout)).convert("RGB")))
    except Exception:   # noqa: BLE001 - never stops a video
        return []
    return outs


def _strip_static(static: np.ndarray, side: str, d: int) -> float:
    h, w = static.shape
    s = {"top": static[:d], "bottom": static[h - d:], "left": static[:, :d], "right": static[:, w - d:]}[side]
    return float(s.mean()) if s.size else 0.0


def _step_profile(med: np.ndarray, side: str) -> np.ndarray:
    """For each inset d = 1 .. n-1 from `side`, the share of the line at d that is a hard colour step against the line just outside it (the padding side)."""
    m = med.astype(np.float32)
    if side in ("bottom", "right"):
        m = m[::-1] if side == "bottom" else m[:, ::-1]
    if side in ("left", "right"):
        m = np.transpose(m, (1, 0, 2))
    diff = np.abs(m[1:] - m[:-1]).sum(axis=2)          # diff[d - 1] = step between line d - 1 and line d
    return (diff >= STEP_MIN).mean(axis=1)


def _side_inset(frames: np.ndarray, med: np.ndarray, static: np.ndarray, side: str, flat: Optional[np.ndarray] = None) -> Optional[int]:
    h, w = static.shape
    dim = h if side in ("top", "bottom") else w
    prof = _step_profile(med, side)
    best: Optional[Tuple[float, int]] = None
    for d in range(2, int(dim * MAX_INSET) + 1):
        share = float(prof[d - 1])
        if _strip_static(static, side, d) < STATIC_SHARE:
            break                                       # the strip is no longer static: nothing further in can be padding
        if share < STEP_SHARE or (flat is not None and _strip_static(flat, side, d) < FLAT_SHARE):
            continue
        # the line must be a clean edge: the step is a local peak (the rows either side are not steps of the same strength)
        near = max(float(prof[d - 2]) if d >= 2 else 0.0, float(prof[d]) if d < len(prof) else 0.0)
        if share < near:
            continue
        if best is None or share > best[0] + 1e-9:
            best = (share, d)
    return best[1] if best else None


def content_rect(frames: Sequence[np.ndarray]) -> Optional[Dict[str, Any]]:
    """The live picture of a clip with flat padding, from >= 3 frames of one size (h x w x 3 uint8): {"x", "y", "w", "h"} as fractions of the frame (the rectangle is rounded OUT by one sampled pixel and then
    kept: nothing that moves is outside it), or None (no padding found: do nothing)."""
    if len(frames) < 3 or any(f.shape != frames[0].shape for f in frames):
        return None
    stack = np.stack([f.astype(np.float32) for f in frames])
    med = np.median(stack, axis=0)
    dev = np.abs(stack - med).sum(axis=3) / 3.0
    static = dev.max(axis=0) <= STATIC_DIFF
    h, w = static.shape
    if static.mean() > 0.97:                            # nothing moves at all (a still image, a slide): no way to tell padding from content
        return None
    m = med.astype(np.float32)
    mean = _box(m, 1)
    flat = np.sqrt(np.maximum(_box(m * m, 1) - mean * mean, 0).max(axis=2)) <= FLAT_STD
    ins = {s: _side_inset(stack, med, static, s, flat) for s in ("top", "bottom", "left", "right")}
    px = {s: (v + 1 if v else 0) for s, v in ins.items()}   # one more sampled pixel in: the edge line itself is not kept
    x0, x1, y0, y1 = px["left"], w - px["right"], px["top"], h - px["bottom"]
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    keep = (x1 - x0) * (y1 - y0) / float(w * h)
    if keep < MIN_KEEP or 1.0 - keep < MIN_GAIN:
        return None
    # the live picture must not touch the rectangle's outside: re-check the strips as a whole
    live = ~static
    if y0 > 0 and live[:y0].mean() > LIVE_TOL or h - y1 > 0 and live[y1:].mean() > LIVE_TOL or x0 > 0 and live[:, :x0].mean() > LIVE_TOL or w - x1 > 0 and live[:, x1:].mean() > LIVE_TOL:
        return None
    return {"x": round(x0 / w, 5), "y": round(y0 / h, 5), "w": round((x1 - x0) / w, 5), "h": round((y1 - y0) / h, 5), "found": [s for s, v in ins.items() if v]}


def crop_box(src_w: int, src_h: int, c: Dict[str, Any]) -> Tuple[int, int, int, int]:
    """(x, y, w, h) in source pixels of a content rectangle, even sizes, inside the frame. The ONE rounding the panel graph and the mask decoder share."""
    if isinstance(c.get("box"), (list, tuple)) and len(c["box"]) == 4:   # the timeline fixed the pixels once: every consumer uses exactly them
        x, y, w, h = (int(v) for v in c["box"])
        return x, y, w, h
    w = max(2, int(src_w * float(c["w"]) / 2) * 2)
    h = max(2, int(src_h * float(c["h"]) / 2) * 2)
    x = min(max(0, int(round(src_w * float(c["x"])))), src_w - w)
    y = min(max(0, int(round(src_h * float(c["y"])))), src_h - h)
    return x, y, w, h


def crop_filter(src_w: int, src_h: int, c: Optional[Dict[str, Any]]) -> str:
    """The ffmpeg crop for a content rectangle ('' for none), with literal numbers (identical in the panel graph and the mask decode)."""
    if not c:
        return ""
    x, y, w, h = crop_box(src_w, src_h, c)
    return f"crop={w}:{h}:{x}:{y}"


# ----------------------------------------------------------------------------------------------- one frame: padding zones
def _box(a: np.ndarray, r: int) -> np.ndarray:
    k = 2 * r + 1
    out = a
    for ax in (0, 1):
        pad = [(0, 0)] * out.ndim
        pad[ax] = (r + 1, r)
        c = np.cumsum(np.pad(out, pad, mode="edge"), axis=ax, dtype=np.float32)
        hi = [slice(None)] * c.ndim
        lo = [slice(None)] * c.ndim
        hi[ax], lo[ax] = slice(k, None), slice(0, -k)
        out = (c[tuple(hi)] - c[tuple(lo)]) * np.float32(1.0 / k)
    return out


def _label(mask: np.ndarray) -> Tuple[np.ndarray, int]:
    """4-connected components of a small boolean mask (iterative flood fill). -> (labels, count)."""
    h, w = mask.shape
    lab = np.zeros((h, w), np.int32)
    n = 0
    for sy, sx in zip(*np.nonzero(mask)):
        if lab[sy, sx]:
            continue
        n += 1
        stack = [(sy, sx)]
        lab[sy, sx] = n
        while stack:
            y, x = stack.pop()
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and not lab[yy, xx]:
                    lab[yy, xx] = n
                    stack.append((yy, xx))
    return lab, n


def padding_zone(rgb: np.ndarray, step: int = 4) -> np.ndarray:
    """Boolean h x w mask of the large flat uniform-colour areas of a frame (see the module doc), grown to the pixels that still have the zone's colour within ~24 px of it (so the model's soft spill right at
    the edge of the zone is covered, a pixel of another colour never is). Works on a `step`-times smaller copy for the search. All False when there is none."""
    h, w = rgb.shape[:2]
    sm = rgb[::step, ::step].astype(np.float32)
    mean = _box(sm, 2)
    var = np.maximum(_box(sm * sm, 2) - mean * mean, 0).max(axis=2)
    flat = (np.sqrt(var) <= PAD_FLAT_STD) & ((sm.max(axis=2) - sm.min(axis=2)) >= PAD_SATURATION)
    out = np.zeros((h, w), bool)
    if flat.mean() < PAD_MIN_AREA:
        return out
    q = (sm // 24).astype(np.int32)   # group the flat pixels by colour first, so two touching bands of different blues are two zones
    key = q[..., 0] * 100 + q[..., 1] * 10 + q[..., 2]
    for k in np.unique(key[flat]):
        m = flat & (key == k)
        if m.mean() < PAD_MIN_AREA * 0.5:
            continue
        lab, n = _label(m)
        for i in range(1, n + 1):
            z = lab == i
            if z.mean() < PAD_MIN_AREA:
                continue
            ys, xs = np.nonzero(z)
            span = max((xs.max() - xs.min() + 1) / float(z.shape[1]), (ys.max() - ys.min() + 1) / float(z.shape[0]))
            med = np.median(sm[z], axis=0)
            if span < PAD_SPAN or float((np.abs(sm[z] - med).sum(axis=1) <= PAD_SPREAD).mean()) < 0.9:
                continue
            zf = z.astype(np.float32)
            ring = (_box(zf, 4) > 0) & ~(_box(zf, 2) > 0)   # 3 to 4 px beyond the zone (the flat test eats 2 px of its edge); inside the frame only: the frame's own edge is not a boundary
            if ring.any() and float((np.abs(sm[ring] - med).sum(axis=1) >= PAD_EDGE).mean()) < PAD_EDGE_SHARE:
                continue   # a slow shading (a shirt, a wall's light fall-off) has no hard edge: padding does
            near = np.kron(_box(z.astype(np.float32), 3) > 0, np.ones((step, step), bool))
            near = np.pad(near, ((0, max(0, h - near.shape[0])), (0, max(0, w - near.shape[1]))), mode="edge")[:h, :w]
            out |= near & (np.abs(rgb.astype(np.float32) - med).sum(axis=2) <= PAD_SPREAD)
    return out
