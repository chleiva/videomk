"""R392, "Soften skin" (Experimental, off by default, docs/SOFTEN_R392.md): a gentle, natural softening of the skin texture and evening of the skin tone on the person's OWN recording.
NOT "look younger", no AI face model, no landmarks, no face detection (memory never-crop-faces): only colour, gradient and the cut-out matte.

Deterministic numpy + Pillow + ffmpeg; no model, no AWS, no network: USD 0 of spend. The recipe, per frame, at a working size (long side <= WORK_SIDE; the change is a small delta upsampled and added to the
FULL-RESOLUTION frame, so every pixel the weight does not touch is bit-identical to the source):

  1. skin score    a conservative YCbCr box (Cb 90..122, Cr 138..168, soft edges) with R > G > B, not too dark: lips (Cr too high), teeth and eye whites (no chroma), pupils, brows, lashes, hair, stubble
                   shadows (dark) and saturated clothes are NOT skin and keep weight 0.
  2. region        with the person's matte (cut-out on): score x matte. Without it: the score restricted to the largest connected skin blob(s) (a 1/4-size grid, labelled every BLOB_EVERY frames, the
                   same absolute frame numbers whatever the chunk), so a beige wall or a wooden shelf away from the person is left alone.
  3. protection    strong luma gradients (eye, lip, brow, tooth, hair edges) and a margin around them (min filter) take the weight to 0; the weight map is eroded and softly blurred: no hard mask edge, no blotches.
  4. smoothing     a self-guided (luma) edge-preserving filter (He et al.'s guided filter, box sums), then the texture is put back partly (TEXTURE): never a plastic, detail-free skin.
  5. even tone     the skin's chroma is pulled towards its local skin-only mean (clamped to +-TONE_CLAMP levels); a tiny lift of the darker skin tones (SHADOW_LIFT levels at most).
  6. strength      out = frame + strength x weight x change; strength: soft 0.35, natural 0.5 (default), cap 0.6.
  7. over time     the weight map is averaged with the last frame's where nothing moves (motion adaptive, like matting.Smoother): no flicker; chunk friendly (WARMUP frames before a span).

Fail-soft is the caller's: any exception means the plain, unsoftened video (SOFTEN_UNAVAILABLE with the reason, like CUTOUT_UNAVAILABLE)."""
import collections
import os
import subprocess
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple

import numpy as np
from PIL import Image

STRENGTHS = {"off": 0.0, "soft": 0.35, "natural": 0.5}
DEFAULT_STRENGTH = 0.5
MAX_STRENGTH = 0.6            # the cap: above it skin starts to look plastic (measured on the owner's frames, docs/SOFTEN_R392.md)
WORK_SIDE = 720               # long side of the working size
MAX_OUT_SIDE = 1920           # the softened copy's long side: a bigger source (4K) is scaled down (R400; the panel is never bigger than the output frame)
WARMUP = 8
BLOB_EVERY = 10               # frames between two labellings of the skin blobs (no matte)
BLOB_KEEP = 0.25              # a blob is kept when its area is at least this share of the largest one ...
BLOB_MIN = 0.002              # ... and at least this share of the frame
SMOOTH = 0.6                  # the most weight the previous frame's weight map can have where nothing moves
MOTION_THR = 14.0
GRAD_LO, GRAD_HI = 9.0, 26.0  # luma levels per px (working size): below it skin texture, above it a real edge (eye, lip, hair): weight falls to 0
GUIDE_R = 4                   # px (working size) of the smoothing window
GUIDE_EPS = 0.004             # edge-preservation of the guided filter, (0..1 range)^2: ~ 16 levels
TEXTURE = 0.12                # share of the fine detail put back after smoothing
BEARD_LO, BEARD_HI = 0.25, 0.6   # R400: density of small dark specks (stubble, pores in shadow) at which the texture is put back more (a zone, not a pixel: the map is blurred)
BEARD_TEXTURE = 0.92          # share of the fine detail kept where specks are dense: stubble loses only a few percent of its high-frequency energy
PIXEL_AMOUNT = 0.6            # R400: share of the pixel-scale detail (a 3x3 box) removed at the FULL size where the weight is high: the delta of the working size cannot reach noise finer than its own pixels
TONE_R = 0.045                # radius of the "local skin mean" as a share of the working height
TONE_AMOUNT = 0.5
TONE_CLAMP = 7.0
SHADOW_LIFT = 8.0             # levels at Y = 40 (and less above, 0 from Y = 130)


class SoftenError(Exception):
    """The softening could not be made: the caller keeps the unsoftened video."""


def strength_of(value: Any) -> float:
    """A strength name ("soft", "natural") or number -> a float in [0, MAX_STRENGTH]; anything else the default."""
    if isinstance(value, str) and value in STRENGTHS:
        return STRENGTHS[value]
    try:
        v = float(value)
    except (TypeError, ValueError):
        return DEFAULT_STRENGTH
    return min(MAX_STRENGTH, max(0.0, v)) if v == v else DEFAULT_STRENGTH


# ----------------------------------------------------------------------------------------------- small filters
def _box(a: np.ndarray, r: int) -> np.ndarray:
    """Box mean of radius r, edge-replicated, float32, over the first two axes (running sums)."""
    k = 2 * r + 1
    out = a.astype(np.float32, copy=False)
    if r == 1:   # the common small case: three shifted slices per axis (faster than running sums)
        for ax in (0, 1):
            pad = [(0, 0)] * out.ndim
            pad[ax] = (1, 1)
            p = np.pad(out, pad, mode="edge")
            ln = out.shape[ax]
            sl = lambda i: tuple(slice(i, i + ln) if d == ax else slice(None) for d in range(p.ndim))   # noqa: E731
            out = (p[sl(0)] + p[sl(1)] + p[sl(2)]) * np.float32(1.0 / 3.0)
        return out
    for ax in (0, 1):
        pad = [(0, 0)] * out.ndim
        pad[ax] = (r + 1, r)
        c = np.cumsum(np.pad(out, pad, mode="edge"), axis=ax, dtype=np.float32)
        hi = [slice(None)] * c.ndim
        lo = [slice(None)] * c.ndim
        hi[ax], lo[ax] = slice(k, None), slice(0, -k)
        out = (c[tuple(hi)] - c[tuple(lo)]) * np.float32(1.0 / k)
    return out


def _erode(a: np.ndarray, n: int) -> np.ndarray:
    if n <= 0:
        return a
    out = a
    for ax in (0, 1):
        pad = [(0, 0)] * 2
        pad[ax] = (n, n)
        p = np.pad(out, pad, mode="edge")
        ln = out.shape[ax]
        m = None
        for k in range(2 * n + 1):
            sl = [slice(None)] * 2
            sl[ax] = slice(k, k + ln)
            v = p[tuple(sl)]
            m = v.copy() if m is None else np.minimum(m, v, out=m)
        out = m
    return out


def _smooth01(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    t = np.clip((x - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _band(x: np.ndarray, lo: float, hi: float, soft: float) -> np.ndarray:
    """1 inside [lo, hi], falling to 0 over `soft` outside."""
    return np.minimum(_smooth01(x, lo - soft, lo), 1.0 - _smooth01(x, hi, hi + soft))


def _resize(a: np.ndarray, size: Tuple[int, int], resample: int = Image.BILINEAR) -> np.ndarray:
    """float32 h x w (x c) -> `size` (w, h), per channel."""
    if a.ndim == 2:
        return np.asarray(Image.fromarray(a.astype(np.float32), mode="F").resize(size, resample), dtype=np.float32)
    return np.stack([_resize(a[:, :, c], size, resample) for c in range(a.shape[2])], axis=2)


def _gauss(a: np.ndarray, radius: float) -> np.ndarray:
    """A soft blur from two box passes (a Gaussian's look, float32, deterministic; PIL has no float Gaussian)."""
    r = max(1, int(round(radius)))
    return _box(_box(a, r), r)


# ----------------------------------------------------------------------------------------------- colour
def ycc(rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128.0 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return y, cb, cr


def skin_score(rgb: np.ndarray) -> np.ndarray:
    """rgb float32 0..255 (h, w, 3) -> 0..1 how much each pixel looks like skin (conservative: lips, teeth, pupils, hair and saturated or dark things score ~0)."""
    y, cb, cr = ycc(rgb)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    s = _band(cb, 90.0, 122.0, 6.0)
    s = np.minimum(s, _band(cr, 138.0, 166.0, 5.0))
    s = np.minimum(s, _smooth01(y, 55.0, 85.0))            # dark = brow, lash, pupil, hair, deep shadow
    s = np.minimum(s, 1.0 - _smooth01(y, 245.0, 253.0))    # blown highlight
    s = np.minimum(s, _smooth01(r - g, 4.0, 12.0))         # R > G > B, as skin is
    s = np.minimum(s, _smooth01(g - b, -6.0, 3.0))
    return s.astype(np.float32)


def label_blobs(mask: np.ndarray) -> Tuple[np.ndarray, List[int]]:
    """4-connected labelling of a small boolean grid (Python BFS over the true cells only) -> (labels int32, areas indexed from 1)."""
    h, w = mask.shape
    lab = np.zeros((h, w), np.int32)
    areas: List[int] = []
    ys, xs = np.nonzero(mask)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if lab[y0, x0]:
            continue
        n = len(areas) + 1
        lab[y0, x0] = n
        q = collections.deque([(y0, x0)])
        cnt = 0
        while q:
            y, x = q.popleft()
            cnt += 1
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and not lab[yy, xx]:
                    lab[yy, xx] = n
                    q.append((yy, xx))
        areas.append(cnt)
    return lab, areas


def blob_region(score: np.ndarray) -> np.ndarray:
    """The largest connected skin blob(s) of a score map (any size) -> a 0..1 map of the same size (blob cells grown a little, soft). Nothing found: zeros."""
    h, w = score.shape
    sw, sh = max(8, w // 4), max(8, h // 4)
    small = _resize(score, (sw, sh), Image.BILINEAR) > 0.5
    small = _erode(small.astype(np.float32), 1) > 0.5   # a single noisy cell is no blob
    lab, areas = label_blobs(small)
    if not areas:
        return np.zeros_like(score)
    big = max(areas)
    keep = [i + 1 for i, a in enumerate(areas) if a >= max(BLOB_KEEP * big, BLOB_MIN * sw * sh)]
    m = np.isin(lab, keep).astype(np.float32)
    m = _box(m, 2)   # grown by ~2 cells (8 working px) and softened: the per-frame skin score does the exact edge
    m = np.clip(m * 3.0, 0.0, 1.0)
    return _resize(m, (w, h), Image.BILINEAR)


# ----------------------------------------------------------------------------------------------- the filter
def guided(rgb01: np.ndarray, guide: np.ndarray, r: int = GUIDE_R, eps: float = GUIDE_EPS) -> np.ndarray:
    """Self-guided edge-preserving smoothing of rgb01 (h, w, 3 in 0..1) by a grey guide (h, w in 0..1): He, Sun, Tang's guided filter."""
    mean_i = _box(guide, r)
    var_i = _box(guide * guide, r) - mean_i * mean_i
    mean_p = _box(rgb01, r)
    cov = _box(rgb01 * guide[..., None], r) - mean_p * mean_i[..., None]
    a = cov / (var_i[..., None] + eps)
    b = mean_p - a * mean_i[..., None]
    return _box(a, r) * guide[..., None] + _box(b, r)


def work_size(w: int, h: int, side: int = WORK_SIDE) -> Tuple[int, int]:
    k = min(1.0, side / float(max(w, h)))
    return max(8, int(round(w * k))), max(8, int(round(h * k)))


class Softener:
    """frame (RGB uint8 h x w x 3), optional matte (uint8 h x w, any size) -> softened frame. Stateful (the weight map is averaged over time); build one per span and feed the frames in order."""

    def __init__(self, strength: Any = DEFAULT_STRENGTH, *, smooth: float = SMOOTH, motion_thr: float = MOTION_THR, side: int = WORK_SIDE):
        self.strength = strength_of(strength)
        self.k, self.thr, self.side = float(smooth), float(motion_thr), int(side)
        self.prev_w: Optional[np.ndarray] = None
        self.prev_b: Optional[np.ndarray] = None
        self.prev_g: Optional[np.ndarray] = None
        self.blob: Optional[np.ndarray] = None
        self.last: Dict[str, float] = {}

    def weights(self, rgb_w: np.ndarray, matte: Optional[np.ndarray], index: int) -> np.ndarray:
        """The raw per-pixel weight 0..1 (before strength and time smoothing) at the working size."""
        h, w = rgb_w.shape[:2]
        score = skin_score(rgb_w)
        if matte is not None:
            m = matte if matte.shape == (h, w) else np.asarray(Image.fromarray(matte, mode="L").resize((w, h), Image.BILINEAR))
            region = _erode((m.astype(np.float32) / 255.0), 1)    # a pixel inside the matte's own edge ramp is not trusted
        else:
            if self.blob is None or index % BLOB_EVERY == 0:
                self.blob = blob_region(score)
            region = self.blob
        y = ycc(rgb_w)[0]
        yb = _box(y, 1)
        gy = np.zeros_like(y)
        gy[1:-1, 1:-1] = np.hypot(yb[1:-1, 2:] - yb[1:-1, :-2], yb[2:, 1:-1] - yb[:-2, 1:-1]) * 0.5
        protect = 1.0 - _smooth01(gy, GRAD_LO, GRAD_HI)
        protect = _box(_erode(protect, 2), 2)                   # the margin around an edge
        wt = score * region * protect
        wt = _box(_erode(wt, 1), 1)                             # no hard mask edge
        return np.clip(wt, 0.0, 1.0).astype(np.float32)

    def __call__(self, frame: np.ndarray, matte: Optional[np.ndarray] = None, index: int = 0) -> np.ndarray:
        if self.strength <= 0:
            return frame
        t0 = time.perf_counter()
        h, w = frame.shape[:2]
        ww, wh = work_size(w, h, self.side)
        small = np.asarray(Image.fromarray(frame).resize((ww, wh), Image.BILINEAR), dtype=np.float32) if (ww, wh) != (w, h) else frame.astype(np.float32)
        wt = self.weights(small, matte, index)
        y, cb, cr = ycc(small)
        g = y
        # R400: stubble zones (dense small dark specks): their texture is put back more. The blur of 1 px first, so sensor noise does not read as specks
        band = _box(y, 1) - _box(y, 5)
        beard = _box(_smooth01(_box(np.clip(-band - 3.0, 0.0, None), 6), BEARD_LO, BEARD_HI), 4)
        if self.prev_w is None or self.k <= 0 or self.prev_w.shape != wt.shape:
            self.prev_w, self.prev_g, self.prev_b = wt, g, beard
        else:   # motion-adaptive: where the picture holds still the weight keeps (up to k of) the last frame's: no flicker
            diff = _gauss(np.abs(g - self.prev_g), 2.0)
            kk = self.k * np.clip(1.0 - diff / self.thr, 0.0, 1.0)
            wt = kk * self.prev_w + (1.0 - kk) * wt
            beard = kk * self.prev_b + (1.0 - kk) * beard
            self.prev_w, self.prev_g, self.prev_b = wt, g, beard
        # smoothing, texture partly kept
        s01 = small / 255.0
        low = guided(s01, (y / 255.0).astype(np.float32))
        tex = (TEXTURE + (BEARD_TEXTURE - TEXTURE) * beard)[..., None]
        sm = low + tex * (s01 - low)
        delta = (sm - s01) * 255.0
        # even tone: chroma towards the local skin-only mean
        rad = max(3, int(round(TONE_R * wh)))
        m = wt + 1e-3
        mean_cb = _box((cb - 128.0) * m, rad) / _box(m, rad)
        mean_cr = _box((cr - 128.0) * m, rad) / _box(m, rad)
        dcb = np.clip((mean_cb - (cb - 128.0)) * TONE_AMOUNT, -TONE_CLAMP, TONE_CLAMP)
        dcr = np.clip((mean_cr - (cr - 128.0)) * TONE_AMOUNT, -TONE_CLAMP, TONE_CLAMP)
        delta[..., 0] += 1.402 * dcr
        delta[..., 1] += -0.344136 * dcb - 0.714136 * dcr
        delta[..., 2] += 1.772 * dcb
        # tiny shadow lift
        lift = SHADOW_LIFT * np.clip(1.0 - y / 130.0, 0.0, 1.0) ** 2 * (40.0 / 40.0)
        delta += lift[..., None]
        delta *= (self.strength * wt)[..., None]
        full = frame.astype(np.float32)
        if (ww, wh) != (w, h):
            delta = _resize(delta, (w, h), Image.BILINEAR)
            wf = _resize(self.strength * wt * (1.0 - beard), (w, h), Image.BILINEAR)[..., None]   # (the working size's own noise filtering is already in `delta`; this is the part it cannot reach)
            delta += PIXEL_AMOUNT * wf * (1.0 - TEXTURE) * (_box(full, 1) - full)
        out = np.clip(full + delta + 0.5, 0, 255).astype(np.uint8)
        self.last = {"ms": (time.perf_counter() - t0) * 1000.0, "coverage": float((wt > 0.05).mean())}
        return out


# ----------------------------------------------------------------------------------------------- video
def _ffmpeg() -> str:
    from . import media
    return media.ffmpeg_bin()


def _decode(src: str, start: float, duration: Optional[float], size: Tuple[int, int], fps: float, full: bool = False, matrix: Optional[str] = None, hdr: Optional[str] = None) -> subprocess.Popen:
    cmd = [_ffmpeg(), "-v", "error", "-ss", f"{max(0.0, start):.4f}", "-i", src]
    if duration is not None:
        cmd += ["-t", f"{duration:.4f}"]
    if hdr:   # R400: the same HDR -> SDR BT.709 chain the render graph uses (recording_render._sdr_chain), applied here at the copy's size; the softened copy is then plain SDR and the graph skips its own tone-map
        from . import recording_render as rr
        vf = f"fps={fps:g},scale={size[0]}:{size[1]}:flags=bilinear" + rr._sdr_chain(hdr) + ",scale=in_range=tv:in_color_matrix=bt709:out_range=pc"
    else:
        vf = f"fps={fps:g},scale={size[0]}:{size[1]}:flags=bilinear" + (":in_range=pc" if full else "") + (f":in_color_matrix={matrix}" if matrix in ("bt601", "bt2020") else "") + ":out_range=pc"
    return subprocess.Popen(cmd + ["-vf", vf, "-an", "-sn", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def _frames(proc: subprocess.Popen, size: Tuple[int, int], channels: int = 3) -> Iterator[np.ndarray]:
    n = size[0] * size[1] * channels
    while True:
        buf = proc.stdout.read(n)
        if len(buf) < n:
            return
        yield np.frombuffer(buf, np.uint8).reshape((size[1], size[0], channels) if channels > 1 else (size[1], size[0]))


def soften_video(src_path: str, out_path: str, *, start: float = 0.0, duration: Optional[float] = None, strength: Any = DEFAULT_STRENGTH, alpha_path: Optional[str] = None,
                 fps: Optional[float] = None, warmup: int = WARMUP, crf: int = 14, probe: Optional[Dict[str, Any]] = None, hdr: Optional[str] = None, full: bool = False,
                 matrix: Optional[str] = None) -> Dict[str, Any]:
    """The span [start, start + duration) of `src_path` softened -> `out_path` (H.264, no audio, same frame count, the source's size capped to MAX_OUT_SIDE). With `alpha_path` (the grey mask video of matting.alpha_video
    for the SAME span, frame aligned) the person's matte is the region; without it the skin blobs are. -> stats. Raises SoftenError."""
    from . import matting

    info = probe or matting.probe(src_path)
    fps = float(fps or info["fps"] or 30.0)
    size = work_size(info["w"], info["h"], MAX_OUT_SIDE)   # R400: a bigger source (4K) is scaled down for the copy; the caller remaps the panel's crop box (`remap_crop`)
    size = (max(2, size[0] // 2 * 2), max(2, size[1] // 2 * 2))
    pre = min(float(warmup) / fps, max(0.0, start))
    n_warm = int(round(pre * fps))
    want = int(round(duration * fps)) if duration is not None else None
    index0 = int(round(start * fps)) - n_warm
    dec = _decode(src_path, start - pre, None if duration is None else duration + pre, size, fps, full, matrix, hdr)
    adec = None
    a_iter = None
    cur = None
    if alpha_path:
        ai = matting.probe(alpha_path)
        asize = (ai["w"], ai["h"])
        cmd = [_ffmpeg(), "-v", "error", "-i", alpha_path, "-vf", f"fps={fps:g}", "-an", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
        adec = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        a_iter = _frames(adec, asize, 1)
    enc = subprocess.Popen([_ffmpeg(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", f"{fps:g}", "-i", "-",
                            "-vf", "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p", "-c:v", "libx264", "-crf", str(crf), "-preset", "veryfast",
                            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv", "-movflags", "+faststart", out_path], stdin=subprocess.PIPE)
    sf = Softener(strength)
    t0, kept, i, ms, cov = time.perf_counter(), 0, 0, 0.0, 0.0
    try:
        for rgb in _frames(dec, size):
            if want is not None and kept >= want:
                break
            if a_iter is not None:   # the mask video starts at the span's first frame: the warm-up frames use its first frame
                if i == 0:
                    cur = next(a_iter, None)
                elif i > n_warm:
                    cur = next(a_iter, cur)
            out = sf(rgb, cur, index0 + i)
            if i >= n_warm:
                enc.stdin.write(out.tobytes())
                kept += 1
                ms += sf.last.get("ms", 0.0)
                cov += sf.last.get("coverage", 0.0)
            i += 1
    finally:
        try:
            dec.stdout.close()
        except Exception:   # noqa: BLE001
            pass
        dec.wait()
        if adec is not None:
            try:
                adec.stdout.close()
            except Exception:   # noqa: BLE001
                pass
            adec.wait()
        enc.stdin.close()
        enc.wait()
    if kept == 0:
        raise SoftenError("no frames")
    return {"frames": kept, "fps": fps, "size": list(size), "source_size": [info["w"], info["h"]], "hdr": bool(hdr), "strength": sf.strength, "region": "matte" if alpha_path else "blob", "warmup": n_warm, "soften_ms": round(ms / kept, 2),
            "coverage": round(cov / kept, 4), "total_ms_per_frame": round((time.perf_counter() - t0) / max(i, 1) * 1000.0, 2), "total_s": round(time.perf_counter() - t0, 3)}


def reason_of(e: BaseException) -> str:
    return (str(e).split("\n")[0] or type(e).__name__)[:60] if isinstance(e, SoftenError) else f"{type(e).__name__}: {str(e).split(chr(10))[0]}"[:60]


def remap_crop(crop: Optional[Dict[str, Any]], src_size: Tuple[int, int], new_size: Tuple[int, int]) -> Optional[Dict[str, Any]]:
    """R400: the panel's crop for the scaled copy. The crop is computed in SOURCE pixels (`box` = [x, y, w, h], engine/padding.crop_box); the copy is `new_size`, so the literal box is scaled (even numbers, inside the copy) and the
    fractions (x, y, w, h of 0..1) are untouched. No box: the crop is returned as it is."""
    if not crop or not isinstance(crop.get("box"), (list, tuple)) or len(crop["box"]) != 4 or tuple(src_size) == tuple(new_size):
        return crop
    kx, ky = new_size[0] / float(src_size[0]), new_size[1] / float(src_size[1])
    x, y, w, h = crop["box"]
    ev = lambda v: int(round(v / 2.0)) * 2   # noqa: E731
    nx, ny = min(ev(x * kx), new_size[0] - 2), min(ev(y * ky), new_size[1] - 2)
    nw, nh = max(2, min(ev(w * kx), new_size[0] - nx)), max(2, min(ev(h * ky), new_size[1] - ny))
    return {**crop, "box": [nx, ny, nw, nh]}


def wanted(ct: Dict[str, Any], draft: bool = False) -> Optional[float]:
    """The strength to apply for this chunk (`recording.soften` of the chunk timeline), or None: off, a preview (draft) render, or no choice."""
    s = (ct.get("recording") or {}).get("soften")
    if draft or not isinstance(s, dict) or s.get("on") is not True:
        return None
    return strength_of(s.get("strength", DEFAULT_STRENGTH))


def prepare(ct: Dict[str, Any], props: Dict[str, Any], source: str, n_frames: int, fps: int, tmp: str, alpha_path: Optional[str] = None, draft: bool = False, crop: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The softened copy of this chunk's span -> {"source": path, "props": the props to render it with (starts at 0, SDR BT.709 limited), "info": {...}} or None (not asked). FAIL-SOFT: any failure returns
    {"source": None, "info": {"soften": "unavailable", "soften_reason": ...}} and the caller renders the plain video (logged SOFTEN_UNAVAILABLE)."""
    strength = wanted(ct, draft)
    if strength is None:
        return None
    import logging
    out = os.path.join(tmp, "softened.mp4")
    try:
        st = soften_video(source, out, start=float(props["src_start"]), duration=n_frames / float(fps) + 0.1, strength=strength, alpha_path=alpha_path, fps=float(fps),
                          hdr=props.get("hdr"), full=bool(props.get("full")), matrix=props.get("matrix"))
    except Exception as e:   # noqa: BLE001 - R392: ANY failure keeps the plain video; the chunk is never lost to the softening
        logging.warning("SOFTEN_UNAVAILABLE reason=%s", reason_of(e))
        return {"source": None, "info": {"soften": "unavailable", "soften_reason": reason_of(e)}}
    new = {**props, "src_start": 0.0, "full": False, "matrix": None}
    new.pop("hdr", None)
    return {"source": out, "props": new, "crop": remap_crop(crop, tuple(st["source_size"]), tuple(st["size"])),
            "info": {"soften": "applied", "soften_region": st["region"], "soften_ms": st["soften_ms"], **({"soften_hdr": "tonemapped"} if st["hdr"] else {})}}
