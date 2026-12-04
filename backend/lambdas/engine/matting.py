"""R344, the CUT-OUT of the person in the person's own video (docs/VIDEO_MATTING_R344.md): a per-frame alpha (a grey "mask video") so the recording can stand on a black ground beside a sketchboard.

Two cheap, licence-clean, deterministic paths, chosen by the typed `edit.cutout` (common/edit_split.CUTOUTS):

  person  `alpha_video`: Google's MediaPipe Selfie Segmentation model (Apache-2.0 code and weights, 249 KB, `engine/assets/selfie/`), run by Google's LiteRT interpreter (`ai-edge-litert`, Apache-2.0).
          Pure numpy + Pillow around it (OpenCV and scipy do not fit the Lambda layer): motion-adaptive temporal smoothing (no flicker where nothing moves), a sharpened edge curve, a soft feather.
          Chunk friendly: a span [start, start + duration) of the source is decoded with a few WARM-UP frames before it (run through the smoother, then dropped), so two chunks agree at their join.
  key     `key_alpha`: a flat backdrop (green screen) keyed by ffmpeg's chromakey; the key colour is sampled from the four corners of the FIRST frame of the source (so every chunk of one video uses the same
          colour); `despill_chain` removes the backdrop's tint from the person's edge. No model at all.

Nothing here crops, finds faces or frames on heads: the mask has the picture's own shape. No AWS, no model call, no network: USD 0 of spend. A mask is a grey H.264 video of the SAME frame count as its span, at
the working size (long side <= MAX_SIDE), aligned to the span's first frame; the renderer scales it to the panel.
"""
import math
import os
import subprocess
import tempfile
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

from . import media, padding

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "selfie")
MODELS = {"square": ("selfie_segmenter.tflite", (256, 256)), "landscape": ("selfie_segmenter_landscape.tflite", (256, 144)),   # name, (w, h) of the model input
          "multi": ("selfie_multiclass_256x256.tflite", (256, 256))}   # R491 (matte v2): Google's multiclass selfie model (Apache-2.0, 16 MB, a small vision transformer): 6 scores per pixel, class 0 = background
MAX_SIDE = 720            # the mask's working size: the long side (the model sees 256 px whatever this is; a bigger mask only smooths the edge more finely)
WARMUP = 8                # frames before a chunk's span, run through the smoother and dropped (the join error falls to ~0.0002 of the alpha range)
SMOOTH = 0.6              # the most weight the previous frame can have where nothing moves
MOTION_THR = 18.0         # grey levels of (blurred) frame difference at which a pixel counts as moving: no temporal smoothing there
EDGE_LO, EDGE_HI = 0.35, 0.65   # the model's confidence band that becomes the edge ramp (smoothstep): a blocky 256 px mask turns into a clean silhouette
FEATHER = 1.6             # px of Gaussian softening of the final alpha at the working size
EDGE_CHOKE_PX = 1.0       # R377: px (working size) the mask is pulled in from the model's edge (the model is a 256 px one: its edge sits 1 to 3 px outside the person); knob cutout_edge_choke_px
EDGE_DECONTAM = 1.0       # R377: 0..1, how far the edge pixels are pulled to "person or wall by their own colour" (the pale fringe of the old wall goes); knob cutout_edge_decontam
EDGE_GAMMA = 2.0          # R377: exponent of the colour coverage: an edge pixel that is half wall counts a quarter, so the wall's brightness does not light the fringe on black
KEY_SIMILARITY, KEY_BLEND = 0.16, 0.08   # ffmpeg chromakey
MIN_PERSON_AREA = 0.015   # R383: share of the frame that must stay person after the flat padding is dropped (only judged when padding was dropped at all)
ZONE_EVERY = 10           # R383: frames between two looks for flat padding (a band does not move)
CORNER_AGREE = 40.0       # RGB distance within which two corner patches count as the same backdrop
MODES = ("person", "key")


class MattingError(Exception):
    """The cut-out could not be made: the caller keeps the plain recording panel."""


def working_size(w: int, h: int, max_side: int = MAX_SIDE) -> Tuple[int, int]:
    k = min(1.0, max_side / float(max(w, h)))
    return max(2, int(round(w * k / 2.0)) * 2), max(2, int(round(h * k / 2.0)) * 2)


def probe(path: str, display_matrix: bool = False) -> Dict[str, Any]:
    """{w, h, fps, duration, rotation} of the first video stream (ffmpeg's own banner: no ffprobe on the Lambda layer). w, h are the size AFTER ffmpeg's autorotation (what `decode` yields).
    R515: ffmpeg 7 prints a phone's rotation as "displaymatrix: rotation of 90.00 degrees", not as the old "rotate : 90" tag. With `display_matrix` (the v2 matte) both forms are read; without it only the old
    tag is (the mask of before, byte for byte: a rotated phone clip is then decoded upright but SQUEEZED into the landscape working size, docs/CUTOUT_REGRESSION_R515.md)."""
    r = subprocess.run([media.ffmpeg_bin(), "-hide_banner", "-i", path], capture_output=True, text=True)
    return probe_text(r.stderr, display_matrix)


def probe_text(txt: str, display_matrix: bool = False) -> Dict[str, Any]:
    """`probe` on ffmpeg's banner text (tested without ffmpeg)."""
    import re

    m = re.search(r"Video:.*?,\s(\d{2,5})x(\d{2,5})", txt)
    f = re.search(r"(\d+(?:\.\d+)?)\s*fps", txt)
    d = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
    if not m:
        raise MattingError("no video stream")
    rot = re.search(r"rotate\s*:\s*(-?\d+)", txt)
    deg = int(rot.group(1)) if rot else 0
    if display_matrix and not rot:
        dm = re.search(r"rotation of (-?\d+(?:\.\d+)?) degrees", txt)
        deg = int(round(float(dm.group(1)))) if dm else 0
    w, h = int(m.group(1)), int(m.group(2))
    if abs(deg) % 180 == 90:
        w, h = h, w   # ffmpeg autorotates on decode
    return {"w": w, "h": h, "fps": float(f.group(1)) if f else 30.0, "duration": (int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3))) if d else 0.0, "rotation": deg % 360}


# ----------------------------------------------------------------------------------------------- the model (person)
_SESSIONS: Dict[str, Any] = {}


def _interpreter(kind: str, threads: int) -> Any:
    key = f"{kind}:{threads}"
    if key not in _SESSIONS:
        try:
            from ai_edge_litert.interpreter import Interpreter
        except ImportError:   # the older name of the same Apache-2.0 runtime
            try:
                from tflite_runtime.interpreter import Interpreter  # type: ignore
            except ImportError as e:
                raise MattingError("no LiteRT runtime (ai-edge-litert) in this environment") from e
        it = Interpreter(model_path=os.path.join(ASSETS, MODELS[kind][0]), num_threads=threads)
        it.allocate_tensors()
        _SESSIONS[key] = (it, it.get_input_details()[0]["index"], it.get_output_details()[0]["index"])
    return _SESSIONS[key]


def model_kind(w: int, h: int) -> str:
    return "landscape" if w >= 1.3 * h else "square"


class Segmenter:
    """frame (RGB uint8 HxWx3) -> person confidence (float32, the size of the frame fitted inside the model's input, 0..1). The frame keeps its OWN aspect: it is scaled to fit the model's input and the
    rest is padded with its own edge colour (never cropped, never stretched: a 9:16 selfie stretched to a square is not a person to the model, measured R344), the padding is cut off the answer."""

    def __init__(self, kind: str, threads: int = 2):
        self.kind = kind
        self.threads = threads
        self.size = MODELS[kind][1]
        self.it, self.i_in, self.i_out = _interpreter(kind, threads)

    def fit(self, w: int, h: int) -> Tuple[int, int]:
        mw, mh = self.size
        k = min(mw / float(w), mh / float(h))
        return max(2, int(round(w * k))), max(2, int(round(h * k)))

    def small(self, rgb: np.ndarray) -> np.ndarray:
        """The frame at its content size inside the model's input (what the smoother and the model both see)."""
        h, w = rgb.shape[:2]
        return np.asarray(Image.fromarray(rgb).resize(self.fit(w, h), Image.BILINEAR), dtype=np.uint8)

    def confidence(self, small_rgb: np.ndarray) -> np.ndarray:
        mw, mh = self.size
        ch, cw = small_rgb.shape[:2]
        x0, y0 = (mw - cw) // 2, (mh - ch) // 2
        canvas = np.pad(small_rgb, ((y0, mh - ch - y0), (x0, mw - cw - x0), (0, 0)), mode="edge") if (cw, ch) != (mw, mh) else small_rgb
        self.it.set_tensor(self.i_in, (canvas.astype(np.float32) / 255.0)[None])
        self.it.invoke()
        res = self.it.get_tensor(self.i_out)[0]
        if res.shape[-1] > 1:   # R491, the multiclass model: one score per class (background, hair, body skin, face skin, clothes, accessories): the person is everything that is not background
            e = np.exp(res - res.max(-1, keepdims=True))
            out = 1.0 - e[..., 0] / e.sum(-1)
        else:
            out = np.clip(res[:, :, 0], 0.0, 1.0)
        return out[y0:y0 + ch, x0:x0 + cw].astype(np.float32)


V2_TILES = "portrait"     # R517: the multiclass model on square TILES of an upright (portrait) frame: "portrait" (only frames taller than wide), "all" (landscape too), "" (off, R515: one padded pass)
TILE_ASPECT = 1.2         # R517: long side / short side above which the frame is tiled (a nearly square frame fits the model's square as it is)
TILE_OVERLAP = 0.2        # R517: the least share of a tile its neighbour also sees (the seam is a linear blend across that overlap: no step)
TILE_MERGE = "avg_full"   # R517: "avg_full": the tiles (blended across each overlap) averaged with one padded pass of the whole frame (the context a tile without the head lacks: measured, the tiles alone open holes in a dark jacket); "blend", "max", "max_full" were measured too


class TiledSegmenter:
    """R517 (docs/CUTOUT_V2_GATE_R517.md): the multiclass model seen at almost twice the detail on an upright phone frame. One padded pass puts a 9:16 frame into 144 x 256 px of the model's 256 x 256
    input (the rest is padding). Here the frame is scaled so its SHORT side is the model's 256, the long side is covered by 2 (or more) square 256 x 256 tiles that overlap by at least TILE_OVERLAP, the
    answers are blended across each overlap and (TILE_MERGE "avg_full") averaged with one padded pass of the whole frame. Measured on the regression set: calmer edges (the chair clip's pops 2.7 -> 1.3 per
    mille); the head notch itself is the model's belief at any detail and is handled by `fill_notches`. Same interface as Segmenter (small, confidence):
    the smoother, the clean-up and the guided edge run on the larger confidence map. Nothing is cropped from the picture or the mask: the tiles cover the whole frame, every pixel is seen by at least one."""

    def __init__(self, seg: "Segmenter", mode: Optional[str] = None, merge: Optional[str] = None, overlap: Optional[float] = None, aspect: Optional[float] = None):
        self.seg, self.kind, self.size = seg, seg.kind, seg.size
        self.threads = getattr(seg, "threads", None)
        self.mode = V2_TILES if mode is None else mode
        self.merge = TILE_MERGE if merge is None else merge
        self.overlap = float(TILE_OVERLAP if overlap is None else overlap)
        self.aspect = float(TILE_ASPECT if aspect is None else aspect)
        self.tiles_used = 0

    def tiled(self, w: int, h: int) -> bool:
        if not self.mode or max(w, h) < self.aspect * min(w, h):
            return False
        return h > w or self.mode == "all"

    def small(self, rgb: np.ndarray) -> np.ndarray:
        h, w = rgb.shape[:2]
        if not self.tiled(w, h):
            return self.seg.small(rgb)
        t = self.size[0]
        k = t / float(min(w, h))
        sz = (t, max(t, int(round(h * k)))) if h > w else (max(t, int(round(w * k))), t)
        return np.asarray(Image.fromarray(rgb).resize(sz, Image.BILINEAR), dtype=np.uint8)

    def starts(self, n_long: int) -> List[int]:
        """The tiles' offsets along the long side: the fewest tiles of the model's size that overlap by at least `overlap`, spread evenly from one end to the other."""
        t = self.size[0]
        if n_long <= t:
            return [0]
        step = max(1.0, t * (1.0 - self.overlap))
        n = 1 + int(math.ceil((n_long - t) / step - 1e-9))
        return [int(round(i * (n_long - t) / float(n - 1))) for i in range(n)]

    def confidence(self, small_rgb: np.ndarray) -> np.ndarray:
        h, w = small_rgb.shape[:2]
        t = self.size[0]
        if min(h, w) != t or max(h, w) <= t or (self.size[0] != self.size[1]):
            self.tiles_used = 1
            return self.seg.confidence(small_rgb)
        tall = h > w
        n_long = h if tall else w
        st = self.starts(n_long)
        self.tiles_used = len(st)
        acc = np.zeros(n_long, np.float32)
        out = np.zeros((h, w), np.float32)
        best = np.zeros((h, w), np.float32)
        for j, s in enumerate(st):
            tile = small_rgb[s:s + t] if tall else small_rgb[:, s:s + t]
            c = self.seg.confidence(np.ascontiguousarray(tile))
            pos = np.arange(t, dtype=np.float32)
            wt = np.ones(t, np.float32)   # a linear ramp over the overlap with the previous and the next tile; 1 where only this tile sees the frame
            if j > 0:
                ov = st[j - 1] + t - s
                wt = np.minimum(wt, (pos + 0.5) / max(ov, 1))
            if j < len(st) - 1:
                ov = s + t - st[j + 1]
                wt = np.minimum(wt, (t - pos - 0.5) / max(ov, 1))
            wt = np.clip(wt, 1e-3, 1.0)
            if tall:
                out[s:s + t] += c * wt[:, None]
                best[s:s + t] = np.maximum(best[s:s + t], c)
            else:
                out[:, s:s + t] += c * wt[None, :]
                best[:, s:s + t] = np.maximum(best[:, s:s + t], c)
            acc[s:s + t] += wt
        out = out / (acc[:, None] if tall else acc[None, :])
        if self.merge in ("avg_full", "max_full"):   # the whole frame in one padded pass too (the context a tile without the head lacks), upscaled to the tiled map
            fw, fh = self.seg.fit(w, h)
            whole = self.seg.confidence(np.asarray(Image.fromarray(small_rgb).resize((fw, fh), Image.BILINEAR), dtype=np.uint8))
            whole = np.asarray(Image.fromarray(whole, mode="F").resize((w, h), Image.BILINEAR), dtype=np.float32)
            self.tiles_used += 1
            return (np.maximum(out, whole) if self.merge == "max_full" else 0.5 * (out + whole)).astype(np.float32)
        return (best if self.merge == "max" else out).astype(np.float32)


class Smoother:
    """Motion-adaptive average over time, at the model's size: where the picture holds still the alpha is averaged with the last (kills the shimmer of a per-frame model); where it moves it follows the new frame."""

    def __init__(self, strength: float = SMOOTH, thr: float = MOTION_THR):
        self.k, self.thr, self.a, self.g = float(strength), float(thr), None, None

    def __call__(self, alpha: np.ndarray, small_rgb: np.ndarray) -> np.ndarray:
        g = np.asarray(Image.fromarray(small_rgb).convert("L"), dtype=np.float32)
        if self.a is None or self.k <= 0:
            self.a, self.g = alpha, g
            return alpha
        diff = np.asarray(Image.fromarray(np.abs(g - self.g).clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.0)), dtype=np.float32)
        w = self.k * np.clip(1.0 - diff / self.thr, 0.0, 1.0)
        out = w * self.a + (1.0 - w) * alpha
        self.a, self.g = out, g
        return out


def edge_curve(a: np.ndarray, lo: float = EDGE_LO, hi: float = EDGE_HI) -> np.ndarray:
    """Confidence -> alpha: a smoothstep between `lo` and `hi` (the model's blurry 0.2..0.8 band becomes a short clean ramp)."""
    t = np.clip((a - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def to_alpha(conf: np.ndarray, size: Tuple[int, int], feather: float = FEATHER) -> np.ndarray:
    """Smoothed confidence at the model's size -> uint8 alpha at `size` (w, h): bicubic upscale of the float map, the edge curve, a feather."""
    up = np.asarray(Image.fromarray(conf.astype(np.float32), mode="F").resize(size, Image.BICUBIC), dtype=np.float32)
    im = Image.fromarray((edge_curve(up) * 255.0 + 0.5).astype(np.uint8), mode="L")
    if feather > 0:
        im = im.filter(ImageFilter.GaussianBlur(feather))
    return np.asarray(im, dtype=np.uint8)


# ----------------------------------------------------------------------------------------------- R377: the edge, against the person's own colours
def _erode(a: np.ndarray, n: int) -> np.ndarray:
    """Grey erosion by a (2n+1) square: running minimum of shifted slices (a: float32 h x w)."""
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


def _box(a: np.ndarray, r: int) -> np.ndarray:
    """Box blur of radius r, edge-replicated, float32, over the first two axes (running sums)."""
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


def _half(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[:2]
    b = a[:h // 2 * 2, :w // 2 * 2]
    return (b[0::2, 0::2] + b[1::2, 0::2] + b[0::2, 1::2] + b[1::2, 1::2]) * np.float32(0.25)


def edge_params(choke_px: Optional[float] = None, decontam: Optional[float] = None) -> Tuple[float, float]:
    """The (choke px, decontam) of this run: the argument, else the plans knob when it is set (ai_knobs; 0 = unset, use 0.01 for "off"), else the env var (CUTOUT_EDGE_CHOKE_PX / CUTOUT_EDGE_DECONTAM), else the default."""
    out = []
    for val, knob, env, dflt, hi in ((choke_px, "cutout_edge_choke_px", "CUTOUT_EDGE_CHOKE_PX", EDGE_CHOKE_PX, 4.0), (decontam, "cutout_edge_decontam", "CUTOUT_EDGE_DECONTAM", EDGE_DECONTAM, 1.0)):
        v = val
        if v is None:
            try:
                from common import ai_knobs
                v = ai_knobs.number(knob) or None
            except Exception:   # noqa: BLE001
                v = None
        if v is None and os.environ.get(env, "").strip():
            try:
                v = float(os.environ[env])
            except ValueError:
                v = None
        out.append(min(hi, max(0.0, float(dflt if v is None else v))))
    return out[0], out[1]


def refine_edge(alpha: np.ndarray, rgb: np.ndarray, choke_px: float = EDGE_CHOKE_PX, decontam: float = EDGE_DECONTAM, gamma: float = EDGE_GAMMA, *, radius: int = 3, min_contrast: float = 40.0,
                zone: int = 4, core: int = 3, soften: float = 0.9) -> np.ndarray:
    """R377: take the pale fringe of the old background off the cut-out's edge. `alpha` uint8 h x w (the model's mask after the edge curve and feather), `rgb` uint8 h x w x 3 (the same frame, same size).
    1. choke: the mask is eroded `choke_px` (fractions allowed): the 256 px model's edge sits outside the person.
    2. colour coverage, only in a few-px zone around the edge: the wall colour B (mean of the pixels the mask calls background, nearby) and the person colour F (the pixels it calls person) are measured
       locally; an edge pixel's coverage t is where it sits on the line B->F (0 = wall, 1 = person); the alpha there becomes max(t**gamma, the mask eroded 3 px, which protects the inside): a pixel that is
       half wall is dark on black instead of half as bright as the wall. Where person and wall have nearly the same colour (contrast under `min_contrast`) nothing changes.
    3. a tiny blur keeps hair from speckling. numpy + Pillow only; about 10 ms for a 405x720 frame."""
    h, w = alpha.shape
    a = alpha.astype(np.float32) * np.float32(1 / 255.0)
    if choke_px > 0:
        n = int(choke_px)
        f = choke_px - n
        e0 = _erode(a, n)
        a = e0 if f <= 0 else e0 * (1 - f) + _erode(a, n + 1) * f
    if decontam > 0:
        ah = _half(a)
        m = _box(ah, max(1, zone // 2))
        uy, ux = np.nonzero((m > 0.01) & (m < 0.99))   # half-size cells next to the edge
        if len(uy):
            wb = np.clip(1.0 - ah * 4.0, 0, 1)
            wf = np.clip((ah - 0.9) * 10.0, 0, 1)
            ph = _half(rgb.astype(np.float32))
            sb = _box(np.concatenate([ph * wb[..., None], wb[..., None]], 2), radius)
            sf = _box(np.concatenate([ph * wf[..., None], wf[..., None]], 2), radius)
            core_a = np.minimum(_erode(a, core), a)
            ys = np.concatenate([uy * 2, uy * 2, uy * 2 + 1, uy * 2 + 1])
            xs = np.concatenate([ux * 2, ux * 2 + 1, ux * 2, ux * 2 + 1])
            keep = (ys < h) & (xs < w)
            ys, xs = ys[keep], xs[keep]
            cy, cx = np.minimum(ys // 2, sb.shape[0] - 1), np.minimum(xs // 2, sb.shape[1] - 1)
            eb, ef = sb[cy, cx, 3], sf[cy, cx, 3]
            bg = sb[cy, cx, :3] / np.maximum(eb, 1e-3)[:, None]
            fg = sf[cy, cx, :3] / np.maximum(ef, 1e-3)[:, None]
            d = fg - bg
            dd = (d * d).sum(1)
            t = np.clip(((rgb[ys, xs].astype(np.float32) - bg) * d).sum(1) / np.maximum(dd, 1.0), 0, 1)
            tt = t * t if gamma == 2.0 else t ** gamma
            ok = (eb > 0.02) & (ef > 0.02) & (dd > min_contrast * min_contrast)
            a0 = a[ys, xs]
            a[ys, xs] = a0 * (1 - decontam) + np.where(ok, np.maximum(tt, core_a[ys, xs]), a0) * decontam
    out = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    if soften > 0 and decontam > 0:
        out = np.asarray(Image.fromarray(out, mode="L").filter(ImageFilter.GaussianBlur(soften)), dtype=np.uint8)
    return out


# ----------------------------------------------------------------------------------------------- R491: matte v2 (docs/CUTOUT_QUALITY_R491.md)
def v2_on(flag: Optional[bool] = None) -> bool:
    """Is the v2 matte on for this run: the argument (the render chunk passes what the plan step wrote into the split view), else the plans knob `cutout_v2_on` (ai_knobs), else the env var CUTOUT_V2 = 1."""
    if flag is not None:
        return bool(flag)
    try:
        from common import ai_knobs
        if ai_knobs.on("cutout_v2_on"):
            return True
    except Exception:   # noqa: BLE001
        pass
    return os.environ.get("CUTOUT_V2", "").strip() == "1"


def _labels(mask: np.ndarray) -> np.ndarray:
    """4-connected regions of a small boolean mask -> int32 labels (0 = outside; the label is 1 + the largest flat index of its region). numpy only: the largest index is spread along rows and columns
    (a running maximum that restarts at every gap) until nothing changes; a region is done in a few sweeps unless it is a spiral."""
    h, w = mask.shape
    lab = np.where(mask, np.arange(1, h * w + 1, dtype=np.int32).reshape(h, w), 0)

    def runs(m: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:   # the starts and lengths of the stretches of equal mask value along the rows of m (a stretch never crosses a row end)
        f = m.ravel()
        brk = np.empty(f.size, dtype=bool)
        brk[0] = True
        brk[1:] = f[1:] != f[:-1]
        brk[::m.shape[1]] = True
        st = np.flatnonzero(brk)
        return st, np.diff(np.append(st, f.size))

    mt = np.ascontiguousarray(mask.T)
    (s_r, n_r), (s_c, n_c) = runs(mask), runs(mt)
    for _ in range(256):   # every stretch takes its largest label, along rows then along columns, until nothing changes (outside the mask the label is 0 and stays 0)
        new = np.repeat(np.maximum.reduceat(lab.ravel(), s_r), n_r).reshape(h, w)
        new = np.repeat(np.maximum.reduceat(np.ascontiguousarray(new.T).ravel(), s_c), n_c).reshape(w, h).T
        if np.array_equal(new, lab):
            break
        lab = new
    return np.ascontiguousarray(lab)


ISLAND_SHARE = 0.02       # R491: a separate blob smaller than this share of the largest one is not the person (a lamp, a patch of wall): dropped. A hand that enters the frame alone is bigger and stays
ISLAND_CONF = 0.80        # R491: ... and a separate blob the model is not sure about (mean confidence below this) is dropped up to 4x that size
HOLE_SHARE = 0.004        # R491: a hole inside the person smaller than this share of the person is filled (a logo, a shirt button, a highlight); the gap between an arm and the body is bigger and stays open


def clean_regions(conf: np.ndarray) -> Tuple[np.ndarray, Dict[str, float]]:
    """R491, at the model's size: keep the person's main region (and any other big, sure one: a second person, a raised hand), drop the small background islands, fill the pin holes inside the person.
    -> (confidence, {"island": share of the frame dropped, "hole": share filled}). Never grows the person outward and never touches the outline of a kept region."""
    m = conf > 0.5
    info = {"island": 0.0, "hole": 0.0}
    if not m.any():
        return conf, info
    out = conf
    lab = _labels(m)
    ids, cnt = np.unique(lab[lab > 0], return_counts=True)
    if len(ids) > 1:
        big = float(cnt.max())
        sums = np.zeros(int(ids.max()) + 1, dtype=np.float64)
        np.add.at(sums, lab[m], conf[m])
        drop = [int(i) for i, c in zip(ids, cnt) if c < ISLAND_SHARE * big or (c < 4 * ISLAND_SHARE * big and sums[i] / c < ISLAND_CONF)]
        if drop:
            dm = np.isin(lab, drop)
            dm2 = _grow(dm, 2) & ~(m & ~dm)   # the island's soft rim goes with it, a kept region's pixels never
            info["island"] = float(dm.mean())
            out = np.where(dm2, np.minimum(out, 0.0), out)
            m = m & ~dm
    bg = ~m
    lab = _labels(bg)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    ids, cnt = np.unique(lab[lab > 0], return_counts=True)
    area = float(m.sum())
    fill = [int(i) for i, c in zip(ids, cnt) if i not in edge and c < HOLE_SHARE * area]
    if fill:
        fm = np.isin(lab, fill)
        info["hole"] = float(fm.mean())
        out = np.where(fm, np.maximum(out, 1.0), out)
    return out.astype(np.float32), info


def _grow(m: np.ndarray, n: int) -> np.ndarray:
    return _erode((~m).astype(np.float32), n) < 0.5


GUIDE_SIDE = 480          # R491: the long side of the picture the edge is read from (the model sees 256; the frame itself knows where the sleeve ends)
GUIDE_RADIUS = 8          # R491: box radius of the guided filter at that size (about 1.7 % of the frame; swept on the invented scene of the test: 3 and 5 leave the staircase, 8 halves the flicker)
GUIDE_EPS = 5e-4          # R491: how flat a patch must be before the mask stops following its colours (colour in 0..1)


def guided_alpha(conf: np.ndarray, rgb: np.ndarray, *, side: int = GUIDE_SIDE, radius: int = GUIDE_RADIUS, eps: float = GUIDE_EPS) -> np.ndarray:
    """R491: the model's confidence (its own small size) -> float alpha 0..1 at the size of `rgb`, with the edge where the PICTURE has it (a colour guided filter, He et al., the fast form: the local
    line "alpha = a . colour + b" is fitted at `side` px and applied to the full frame). A 256 px mask upscaled alone is a staircase a few px wide of the true outline; the frame knows the outline.
    Where person and background have the same colour the fit is flat and the model's (smooth) answer stays. numpy + Pillow, box filters only."""
    h, w = rgb.shape[:2]
    k = min(1.0, side / float(max(w, h)))
    sw, sh = max(8, int(round(w * k))), max(8, int(round(h * k)))
    I = np.asarray(Image.fromarray(rgb).resize((sw, sh), Image.BILINEAR), dtype=np.float32) * np.float32(1 / 255.0)
    p = np.asarray(Image.fromarray(conf.astype(np.float32), mode="F").resize((sw, sh), Image.BILINEAR), dtype=np.float32)
    r = radius
    mI = _box(I, r)
    mp = _box(p, r)
    cov = _box(I * p[..., None], r) - mI * mp[..., None]                         # cov(I, p), 3 numbers
    ii = np.stack([I[..., 0] * I[..., 0], I[..., 0] * I[..., 1], I[..., 0] * I[..., 2], I[..., 1] * I[..., 1], I[..., 1] * I[..., 2], I[..., 2] * I[..., 2]], -1)
    v = _box(ii, r)
    rr_ = v[..., 0] - mI[..., 0] * mI[..., 0] + eps
    rg = v[..., 1] - mI[..., 0] * mI[..., 1]
    rb = v[..., 2] - mI[..., 0] * mI[..., 2]
    gg = v[..., 3] - mI[..., 1] * mI[..., 1] + eps
    gb = v[..., 4] - mI[..., 1] * mI[..., 2]
    bb = v[..., 5] - mI[..., 2] * mI[..., 2] + eps
    c00, c01, c02 = gg * bb - gb * gb, rb * gb - rg * bb, rg * gb - rb * gg     # the inverse of the symmetric 3 x 3, by cofactors
    c11, c12, c22 = rr_ * bb - rb * rb, rg * rb - rr_ * gb, rr_ * gg - rg * rg
    det = np.maximum(rr_ * c00 + rg * c01 + rb * c02, 1e-12)
    a = np.stack([c00 * cov[..., 0] + c01 * cov[..., 1] + c02 * cov[..., 2], c01 * cov[..., 0] + c11 * cov[..., 1] + c12 * cov[..., 2], c02 * cov[..., 0] + c12 * cov[..., 1] + c22 * cov[..., 2]], -1) / det[..., None]
    b = mp - (a * mI).sum(-1)
    a, b = _box(a, r), _box(b, r)
    out = np.asarray(Image.fromarray(b, mode="F").resize((w, h), Image.BILINEAR), dtype=np.float32).copy()
    for c in range(3):
        out += np.asarray(Image.fromarray(np.ascontiguousarray(a[..., c]), mode="F").resize((w, h), Image.BILINEAR), dtype=np.float32) * (rgb[..., c].astype(np.float32) * np.float32(1 / 255.0))
    return np.clip(out, 0.0, 1.0)


V2_EDGE = (0.40, 0.60)    # R491: the guided alpha's band that becomes the edge ramp
RESCUE_LO, RESCUE_HI = 0.15, 0.35   # R491: the big model's person area as a share of the small model's: below LO the small model's answer is used, above HI the big one's alone (it is normally 0.9 to 1.0: the small model keeps more wall)
RESCUE_MIN_AREA = 0.01    # R491: the small model must see a person at all (share of the frame) before it can overrule the big one
RESCUE_HOLD = 0.8         # R491: weight of the previous frame's trust (the switch between the two models takes about 10 frames, never one)
V2_THREADS = 4           # R491: the multiclass model is about 100 ms a frame on 2 threads; the render function has 6 vCPU. R525: the most threads; on Lambda `v2_threads` lowers it to the function's real CPU share
LAMBDA_MB_PER_VCPU = 1769.0   # R525: Lambda gives one vCPU of CPU time per 1,769 MB (4,096 MB = 2.3 vCPU, 10,240 MB = 5.8): more model threads than that only spin and wait (docs/CUTOUT_SPEED_R525.md)
V2_KEY_EVERY = 2          # R525: the multiclass model (3 runs on an upright frame) runs on every Nth frame only (1 = every frame, R517); the frames between take the two key frames' answers blended in time, moved where the picture moves by the small model's own change (it runs on every frame)
V2_MAX_FPS = 30.0         # R525: the v2 mask is made at most at this rate (the render is 30 fps and re-times the mask; a 60 fps phone clip no longer pays the model twice per output frame)
V2_MOTION_THR = 12.0      # R525: grey levels of (blurred) difference between a between-frame and its key frames' blend above which the small model's change is trusted fully there
V2_FEATHER = 0.8         # R491: px; the guided edge is already on the outline, a wide feather would only bring the wall back
V2_TSMOOTH = 0.85        # R515: the most weight the previous frame's FINAL v2 alpha keeps where the picture holds still (0 = off, the R491 edge)


NOTCH_FILL = True         # R517: give back the person v2 bites out of its own outline where v1 is sure and the picture's colour says person (the chair clip's back-of-head notch)
NOTCH_V1 = 0.8            # R517: v1 (the small model) at least this sure ...
NOTCH_V2 = 0.5            # ... where v2 says background
NOTCH_BAND = 0.45         # R517: only in the upper share of v2's person (rows from its top to its bottom): head, hair and shoulders; a chair or a desk lower down is never brought back (0 = everywhere)
NOTCH_RADIUS = 0.047      # R517: box radius of the local person and background colours, as a share of the confidence map's long side (12 px of a 256 px map, 21 of the 454 px tiled map)
NOTCH_CONTRAST = 40.0     # R517: RGB distance (0..255) person vs background below which the colour cannot tell: nothing is given back there


def fill_notches(conf: np.ndarray, c1: np.ndarray, rgb: np.ndarray, *, band: float = NOTCH_BAND, radius: float = NOTCH_RADIUS) -> Tuple[np.ndarray, float]:
    """R517 (docs/CUTOUT_V2_GATE_R517.md): v2's confidence, v1's confidence and the frame, all at the model's size -> (confidence, share of the frame given back).
    The multiclass model sometimes calls the dark hair at the back of a head background where the small model is sure it is the person (R515's chair notch: about 1 % of the frame bitten out of the
    head in 40 to 50 % of a span's frames; tiles at twice the detail do not change the model's mind). A candidate pixel is one v1 is sure of (>= NOTCH_V1) and v2 is not (< NOTCH_V2), in a region that
    touches v2's person (a bite into the outline, not a separate thing) inside the upper NOTCH_BAND of the person. There, the R377 colour test decides: the local colours of v2's sure person (F) and of
    the background BOTH models call background (B) are measured; a pixel's share t on the line B->F (0 = background colour, 1 = person colour) caps what it gets back: min(v1, t). Hair (dark like the
    hair beside it) comes back; a wall, a window or a chair that v1 kept and v2 rightly dropped has the background's colour and stays out (the R491 wins). Where F and B have nearly the same colour,
    nothing comes back. Nothing finds a face or a head: two masks and the frame's colours only."""
    cand = (c1 >= NOTCH_V1) & (conf < NOTCH_V2)
    person = conf >= 0.5
    if not cand.any() or not person.any():
        return conf, 0.0
    if band > 0:
        rows = np.flatnonzero(person.any(1))
        cand[int(rows[0] + band * (rows[-1] - rows[0])) + 1:] = False
        if not cand.any():
            return conf, 0.0
    lab = _labels(cand)
    touch = np.unique(lab[cand & _grow(person, 1)])
    touch = touch[touch > 0]
    if not len(touch):
        return conf, 0.0
    sel = np.isin(lab, touch)
    r = max(3, int(round(radius * max(conf.shape))))
    I = rgb.astype(np.float32) * np.float32(1 / 255.0)
    wf = (conf >= 0.8).astype(np.float32)
    wb = ((conf < 0.2) & (c1 < 0.2)).astype(np.float32)
    sf = _box(np.concatenate([I * wf[..., None], wf[..., None]], 2), r)
    sb = _box(np.concatenate([I * wb[..., None], wb[..., None]], 2), r)
    fg = sf[..., :3] / np.maximum(sf[..., 3:], 1e-3)
    bg = sb[..., :3] / np.maximum(sb[..., 3:], 1e-3)
    d = fg - bg
    dd = (d * d).sum(-1)
    t = np.clip(((I - bg) * d).sum(-1) / np.maximum(dd, 1e-6), 0.0, 1.0)
    ok = sel & (sf[..., 3] > 0.02) & (sb[..., 3] > 0.02) & (dd > (NOTCH_CONTRAST / 255.0) ** 2)
    if not ok.any():
        return conf, 0.0
    give = np.where(ok, np.minimum(c1, t), 0.0)
    out = np.maximum(conf, give).astype(np.float32)
    return out, float(((out >= 0.5) & ~person).mean())


def v2_threads(environ: Optional[Dict[str, str]] = None) -> int:
    """R525: the multiclass model's thread count. CUTOUT_V2_THREADS when set; on Lambda (AWS_LAMBDA_FUNCTION_MEMORY_SIZE) the function's CPU share, memory / 1,769 MB rounded down, at least 1 and at most
    V2_THREADS (4,096 MB -> 2, 10,240 MB -> 4); elsewhere V2_THREADS. The R524 render ran 4 threads on a 2.3 vCPU function next to ffmpeg's decoder and two encoders: threads beyond the CPU share only wait."""
    env = os.environ if environ is None else environ
    try:
        n = int(str(env.get("CUTOUT_V2_THREADS", "")).strip() or 0)
    except ValueError:
        n = 0
    if n > 0:
        return min(n, 16)
    try:
        mb = float(str(env.get("AWS_LAMBDA_FUNCTION_MEMORY_SIZE", "")).strip() or 0)
    except ValueError:
        mb = 0.0
    if mb > 0:
        return max(1, min(V2_THREADS, int(mb / LAMBDA_MB_PER_VCPU)))
    return V2_THREADS


def v2_fps(src_fps: float, fps: Optional[float] = None, max_fps: Optional[float] = None) -> float:
    """R525: the rate the v2 mask is made at: the caller's `fps` when given, else the source's, capped at V2_MAX_FPS (60 fps -> 30; 25, 29.97 and 30 unchanged)."""
    if fps:
        return float(fps)
    cap = float(V2_MAX_FPS if max_fps is None else max_fps)
    f = float(src_fps or 30.0)
    return cap if cap > 0 and f > cap + 0.5 else f


def is_key(i: int, n_total: Optional[int], every: int) -> bool:
    """R525: does frame i (0 = the first decoded frame, warm-up included) run the multiclass model: every `every`th frame and the span's last one (so the frames before it are blended, never held)."""
    return every <= 1 or i % every == 0 or (n_total is not None and i == n_total - 1)


def between(conf_a: np.ndarray, conf_b: np.ndarray, u: float, c1: np.ndarray, c1_a: np.ndarray, c1_b: np.ndarray, g: np.ndarray, g_a: np.ndarray, g_b: np.ndarray, thr: float = V2_MOTION_THR) -> np.ndarray:
    """R525: the big model's answer for a frame between two key frames (u = its place, 0 = key a, 1 = key b), all maps at the big model's size: the two answers blended in time; where the picture moved
    away from the two key frames' blend (g, the frame's grey; g_a, g_b the keys'), the small model's change on THIS frame against its own blend is added (a fast hand: the small model sees it where it is now).
    Where nothing moves the blend stays as it is (no shimmer of the small model comes in). -> float32 0..1."""
    base = (1.0 - u) * conf_a + u * conf_b
    d = c1 - ((1.0 - u) * c1_a + u * c1_b)
    diff = np.abs(g - ((1.0 - u) * g_a + u * g_b))
    mv = np.asarray(Image.fromarray(np.clip(diff, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.0)), dtype=np.float32) / max(thr, 1e-3)
    return np.clip(base + np.clip(mv, 0.0, 1.0) * d, 0.0, 1.0).astype(np.float32)


def to_alpha_v2(conf: np.ndarray, rgb: np.ndarray, feather: float = V2_FEATHER) -> np.ndarray:
    """R491: smoothed, cleaned confidence at the model's size + the frame at the working size -> uint8 alpha at the frame's size."""
    g = guided_alpha(conf, rgb)
    up = np.asarray(Image.fromarray(conf.astype(np.float32), mode="F").resize((rgb.shape[1], rgb.shape[0]), Image.BICUBIC), dtype=np.float32)
    g = np.where(up > 0.97, np.maximum(g, up), np.where(up < 0.03, np.minimum(g, up), g))   # the picture may move the edge, it may not open the inside of the person or bring back the far background
    im = Image.fromarray((edge_curve(g, *V2_EDGE) * 255.0 + 0.5).astype(np.uint8), mode="L")
    if feather > 0:
        im = im.filter(ImageFilter.GaussianBlur(feather))
    return np.asarray(im, dtype=np.uint8)


# ----------------------------------------------------------------------------------------------- R515: the per-chunk safety net of the v2 matte (docs/CUTOUT_REGRESSION_R515.md)
SAFE_EXTRA = 0.04          # R515: a connected region v2 keeps and v1 drops, larger than this share of the frame, is suspect whatever it looks like
SAFE_BRIGHT_EXTRA = 0.008  # R515: ... and one larger than this share is suspect when it is a pale flat block (a wall, a door, a lamp shade): ...
SAFE_BRIGHT_LUMA = 165.0   # ... at least half its pixels this bright (grey levels) ...
SAFE_BRIGHT_SHARE = 0.5
SAFE_AREA_RATIO = 1.35     # R515: v2's person area more than this times v1's (plus 1 % of the frame) is suspect
SAFE_FRAMES = 0.08         # R515: the share of a chunk's frames that must be suspect before the whole chunk takes v1's mask (one odd frame does not switch; a whole chunk switches, never a frame, so nothing jumps)
SAFE_MIN_FRAMES = 3


def safety_frame(a2: np.ndarray, a1: np.ndarray, rgb: np.ndarray, state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """R515: one frame of the v2 matte against v1's (the small model's mask of the SAME frame, smoothed the same way, both uint8 at the working size, after the padding guard) -> {"bad": bool, "why": str,
    "extra": share of the frame of the largest region v2 keeps and v1 drops, "bright": share of that region that is pale, "ratio": v2 area / v1 area}. Cheap: at a quarter of the size, numpy only.
    Nothing here finds a face or a head: it compares two masks and the brightness of what one adds.
    R517: + "core_loss"/"core_lost" (v2 drops part of the person v1 kept, `core_loss`) and, with a `state` dict carried from frame to frame, "fl2"/"fl1": the mean change of each mask since the previous
    frame on the pixels where the picture holds still (the chunk's flicker of v2 against v1's, judged in `safety_verdict`)."""
    k = 4
    h, w = a2.shape
    hh, ww = h // k * k, w // k * k
    def q(x: np.ndarray) -> np.ndarray:
        return x[:hh, :ww].reshape(hh // k, k, ww // k, k).mean(axis=(1, 3))
    m2, m1 = q(a2.astype(np.float32)), q(a1.astype(np.float32))
    p2, p1 = float((m2 > 128).mean()), float((m1 > 128).mean())
    extra = (m2 > 128) & (m1 < 64)
    out: Dict[str, Any] = {"bad": False, "why": "", "extra": 0.0, "bright": 0.0, "ratio": round(p2 / max(p1, 1e-3), 3)}
    luma = None
    if extra.any():
        lab = _labels(extra)
        ids, cnt = np.unique(lab[lab > 0], return_counts=True)
        big = int(ids[int(np.argmax(cnt))])
        reg = lab == big
        luma = q(rgb[..., 0].astype(np.float32) * 0.299 + rgb[..., 1].astype(np.float32) * 0.587 + rgb[..., 2].astype(np.float32) * 0.114)
        out["extra"] = round(float(reg.mean()), 4)
        out["bright"] = round(float((luma[reg] >= SAFE_BRIGHT_LUMA).mean()), 3)
    if state is not None:   # R517: flicker of each mask where the picture is still (luma change under 3 grey levels at this size)
        lq = luma if luma is not None else q(rgb[..., 0].astype(np.float32) * 0.299 + rgb[..., 1].astype(np.float32) * 0.587 + rgb[..., 2].astype(np.float32) * 0.114)
        if state.get("l") is not None and state["l"].shape == lq.shape:
            still = np.abs(lq - state["l"]) < 3.0
            if still.any():
                out["fl2"] = round(float(np.abs(m2 - state["m2"])[still].mean()), 4)
                out["fl1"] = round(float(np.abs(m1 - state["m1"])[still].mean()), 4)
        state.update(l=lq, m2=m2, m1=m1)
    qrgb = np.stack([q(rgb[..., c].astype(np.float32)) for c in range(3)], -1)
    out["core_loss"], out["core_lost"] = core_loss(m2, m1, qrgb)
    cf = core_loss(m2, m1, qrgb, 1.0)   # R525: the same over the person's whole height (judged per chunk only, with the flicker: `safety_verdict`)
    out["core_full"] = bool(cf[0] > 1.0 - SAFE_CORE and cf[1] >= SAFE_CORE_MIN)
    if out["extra"] >= SAFE_EXTRA:
        out.update(bad=True, why="extra_region")
    elif out["extra"] >= SAFE_BRIGHT_EXTRA and out["bright"] >= SAFE_BRIGHT_SHARE:
        out.update(bad=True, why="bright_block")
    elif p2 > SAFE_AREA_RATIO * p1 + 0.01:
        out.update(bad=True, why="area_jump")
    elif out["core_loss"] > 1.0 - SAFE_CORE and out["core_lost"] >= SAFE_CORE_MIN:
        out.update(bad=True, why="core_loss")
    return out


SAFE_FLICKER_RATIO = 1.25  # R517: a chunk whose v2 mask changes, where the picture holds still, more than this times v1's ... (R525: was 1.75, set on 3 s spans of a 1280 px proxy; re-measured on
                           # the ORIGINAL Davos file in render chunks, v2 is 1.3 to 2.9 x v1 there, every clip where v2 is right is at most 0.65 x: docs/CUTOUT_SPEED_R525.md)
SAFE_FLICKER_ABS = 0.1     # ... plus this many grey levels (quarter size) takes v1's mask (the cropped Davos clip: burned-in captions across the body make the big model shimmer)
SAFE_CORE_FULL_FRAMES = 0.5   # R525: a chunk where v2 drops part of v1's sure core somewhere over the person's WHOLE height on at least this share of the frames ...
SAFE_CORE_FULL_FLICKER = 1.0  # ... while it is not calmer than v1 (v2 flicker >= this x v1's) takes v1's mask (the Davos jacket below the burned-in captions: 62 to 100 % of frames; the
                              # call clip's toy and door, where v2 is right and calmer: at most 30 %, flicker 0.2 to 0.4 x v1)
SAFE_CORE = 0.97           # R517: v2 must keep at least this share of v1's sure person core in the upper part of the person (head, hair, shoulders) ...
SAFE_CORE_MIN = 0.003      # ... a loss counts only when the lost region is also at least this share of the frame (a few pixels of edge never do)
SAFE_CORE_BAND = 0.45      # R517: the upper share of v1's core (rows from its top to its bottom) that is checked: a chair, a desk or a caption box lower down is not
SAFE_CORE_BG_T = 0.5       # R517: a lost pixel whose colour sits below this (nearer the background than the person) on the line background -> person is clearly background (a wall, a window v1 kept and v2 rightly dropped): not a loss


def core_loss(m2: np.ndarray, m1: np.ndarray, rgb: np.ndarray, band_share: Optional[float] = None) -> Tuple[float, float]:
    """R517 (docs/CUTOUT_V2_GATE_R517.md): v2 drops part of the person that v1 kept. `m2`, `m1` the two masks (0..255 float, quarter size), `rgb` the frame at the same size (float).
    -> (largest lost region as a share of v1's core in the band, the same region as a share of the frame). v1's core = its mask > 200, eroded one cell; the band = the upper SAFE_CORE_BAND of that core's
    rows. A lost pixel (v1 core, v2 < 64) is NOT counted when its colour is clearly the local background's (t < SAFE_CORE_BG_T on the line from what both masks call background to what both call
    person): the R491 wins (a wall, a window, a door v1 kept) stay v2's. Where the colours cannot tell (person and background alike) the loss counts: v1 is the safe side. Nothing finds a face or a head."""
    core = _erode((m1 > 200).astype(np.float32), 1) > 0.5
    if not core.any():
        return 0.0, 0.0
    rows = np.flatnonzero(core.any(1))
    band = np.zeros_like(core)
    band[rows[0]:int(rows[0] + (SAFE_CORE_BAND if band_share is None else band_share) * (rows[-1] - rows[0])) + 1] = True   # R525: `band_share` 1.0 = the whole height (core_full)
    bc = core & band
    lost = bc & (m2 < 64)
    if not lost.any() or not bc.any():
        return 0.0, 0.0
    wf = ((m1 > 200) & (m2 > 200)).astype(np.float32)
    wb = ((m1 < 30) & (m2 < 30)).astype(np.float32)
    sf = _box(np.concatenate([rgb * wf[..., None], wf[..., None]], 2), 16)   # local colours within 16 cells (64 px at the working size); the frame's own where none is near
    sb = _box(np.concatenate([rgb * wb[..., None], wb[..., None]], 2), 16)
    gf = (rgb * wf[..., None]).reshape(-1, 3).sum(0) / max(float(wf.sum()), 1.0)
    gb = (rgb * wb[..., None]).reshape(-1, 3).sum(0) / max(float(wb.sum()), 1.0)
    fg = np.where(sf[..., 3:] > 0.01, sf[..., :3] / np.maximum(sf[..., 3:], 1e-3), gf[None, None, :])
    bg = np.where(sb[..., 3:] > 0.01, sb[..., :3] / np.maximum(sb[..., 3:], 1e-3), gb[None, None, :])
    d = fg - bg
    dd = (d * d).sum(-1)
    t = ((rgb - bg) * d).sum(-1) / np.maximum(dd, 1e-6)
    clear_bg = (dd > NOTCH_CONTRAST * NOTCH_CONTRAST) & (t < SAFE_CORE_BG_T) & (wf.any() & wb.any())
    keep = lost & ~clear_bg
    if not keep.any():
        return 0.0, 0.0
    lab = _labels(keep)
    _, cnt = np.unique(lab[lab > 0], return_counts=True)
    big = float(cnt.max())
    return round(big / float(bc.sum()), 4), round(big / float(keep.size), 4)


def safety_verdict(flags: List[Dict[str, Any]]) -> Dict[str, Any]:
    """R515: the chunk's frames -> {"fallback": bool, "frames": n, "suspect": share, "why": the commonest reason, "extra_max", "bright_max"}: v1's mask for the WHOLE chunk when enough frames are suspect."""
    n = len(flags)
    bad = [f for f in flags if f["bad"]]
    share = len(bad) / float(max(n, 1))
    whys = [f["why"] for f in bad]
    fl = [(f["fl2"], f["fl1"]) for f in flags if "fl2" in f]
    fl2 = float(np.mean([x[0] for x in fl])) if fl else 0.0
    fl1 = float(np.mean([x[1] for x in fl])) if fl else 0.0
    fallback = bool(n and len(bad) >= SAFE_MIN_FRAMES and share >= SAFE_FRAMES)
    why = max(set(whys), key=whys.count) if whys else ""
    if not fallback and len(fl) >= SAFE_MIN_FRAMES and fl2 > SAFE_FLICKER_RATIO * fl1 + SAFE_FLICKER_ABS:   # R517: v2 shimmers far more than v1 on the still parts of this chunk
        fallback, why = True, "flicker"
    cf = [bool(f["core_full"]) for f in flags if "core_full" in f]
    core_full = sum(cf) / float(len(cf)) if cf else 0.0
    if not fallback and len(cf) >= SAFE_MIN_FRAMES and core_full >= SAFE_CORE_FULL_FRAMES and fl and fl2 >= SAFE_CORE_FULL_FLICKER * fl1:   # R525: v2 keeps dropping part of v1's person and is no calmer
        fallback, why = True, "core_full"
    return {"fallback": fallback, "frames": n, "suspect": round(share, 3), "why": why, "flicker": [round(fl2, 3), round(fl1, 3)], "core_full": round(core_full, 3),
            "extra_max": max((f["extra"] for f in flags), default=0.0), "ratio_max": max((f["ratio"] for f in flags), default=0.0),
            "core_loss_max": max((f.get("core_loss", 0.0) for f in flags), default=0.0)}


# ----------------------------------------------------------------------------------------------- decode / encode
def decode(src: str, start: float, duration: Optional[float], size: Tuple[int, int], fps: Optional[float], crop_vf: str = "") -> subprocess.Popen:
    cmd = [media.ffmpeg_bin(), "-v", "error", "-ss", f"{max(0.0, start):.4f}", "-i", src]
    if duration is not None:
        cmd += ["-t", f"{duration:.4f}"]
    vf = (f"fps={fps:g}," if fps else "") + (crop_vf + "," if crop_vf else "") + f"scale={size[0]}:{size[1]}:flags=bilinear"   # R383: the content rectangle (flat padding dropped) is cut like the panel's; fps FIRST: after scale the bundled ffmpeg 7.1 drops the last frame
    return subprocess.Popen(cmd + ["-vf", vf, "-an", "-sn", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)


def encoder(out_path: str, size: Tuple[int, int], fps: float) -> subprocess.Popen:
    """A grey video: the luma of a yuv420p H.264 at a high quality, full range (the alpha is the grey level, 0..255)."""
    return subprocess.Popen([media.ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{size[0]}x{size[1]}", "-r", f"{fps:g}", "-i", "-",
                             "-vf", "scale=in_range=full:out_range=full,format=yuv420p", "-c:v", "libx264", "-crf", "12", "-preset", "veryfast", "-color_range", "pc", "-movflags", "+faststart", out_path],
                            stdin=subprocess.PIPE)


def _read(proc: subprocess.Popen, size: Tuple[int, int]) -> Iterator[np.ndarray]:
    n = size[0] * size[1] * 3
    while True:
        buf = proc.stdout.read(n)
        if len(buf) < n:
            return
        yield np.frombuffer(buf, np.uint8).reshape(size[1], size[0], 3)


def _write_refs(refs: List[np.ndarray], path: str, src_path: str, start: float, duration: Optional[float], size: Tuple[int, int], fps: float, crop_vf: str, n_warm: int,
                choke: float, decontam: float) -> float:
    """R525: the safety net's v1 mask file, only for a chunk that falls back: v1's masks of the span (kept in memory before the R377 edge step) get that step against the frames of a second decode of
    the same span (ffmpeg decodes the same frames again) -> `path`, the same bytes the R515 net wrote beside v2 on every chunk. -> the mean person area of what was written."""
    dec = decode(src_path, start, duration, size, fps, crop_vf)
    enc = encoder(path, size, fps)
    area, k, j = 0.0, 0, 0
    try:
        for rgb in _read(dec, size):
            if k >= len(refs):
                break
            if j >= n_warm:
                al1 = refs[k]
                if choke > 0 or decontam > 0:
                    al1 = refine_edge(al1, rgb, choke, decontam)
                area += float((al1 > 128).mean())
                enc.stdin.write(al1.tobytes())
                k += 1
            j += 1
        for al1 in refs[k:]:   # never expected (the same decode gives the same frames): the rest without the edge step rather than a short file
            area += float((al1 > 128).mean())
            enc.stdin.write(al1.tobytes())
    finally:
        try:
            dec.stdout.close()
        except Exception:   # noqa: BLE001
            pass
        dec.wait()
        enc.stdin.close()
        enc.wait()
    return area


# ----------------------------------------------------------------------------------------------- person: the alpha video
def alpha_video(src_path: str, out_path: str, *, start: float = 0.0, duration: Optional[float] = None, warmup: int = WARMUP, smooth: float = SMOOTH, feather: float = FEATHER,
                max_side: int = MAX_SIDE, threads: int = 2, fps: Optional[float] = None, edge_choke_px: Optional[float] = None, edge_decontam: Optional[float] = None,
                crop: Optional[Dict[str, Any]] = None, padding_guard: bool = True, v2: Optional[bool] = None) -> Dict[str, Any]:
    """The person's alpha for the span [start, start + duration) of `src_path` -> `out_path` (a grey H.264 video, one frame per source frame of the span, the working size). -> stats {frames, fps, size, model, model_ms,
    total_s}. `warmup` frames before `start` are decoded, run through the smoother and dropped, so a chunk that starts mid-video joins its neighbour. Raises MattingError (no runtime, no video)."""
    v2 = v2_on(v2)   # R491: the better model, the region clean-up and the picture-guided edge; off = exactly the mask of before
    info = probe(src_path, display_matrix=v2)   # R515: v2 reads ffmpeg 7's "rotation of 90 degrees": a phone's portrait clip is masked upright at its own shape, not squeezed into a landscape frame
    fps = v2_fps(info["fps"], fps) if v2 else float(fps or info["fps"] or 30.0)   # R525: v2 at most V2_MAX_FPS (the render re-times the mask to its 30 fps)
    cw, ch = info["w"], info["h"]
    crop_vf = padding.crop_filter(cw, ch, crop)   # R383: the panel shows only the content rectangle of a clip with flat padding: the mask has that shape
    if crop_vf:
        cw, ch = padding.crop_box(cw, ch, crop)[2:]
    size = working_size(cw, ch, max_side)
    kind = model_kind(cw, ch)
    seg = None
    if v2:
        try:
            seg = Segmenter("multi", max(threads, v2_threads()))   # R525: the function's real CPU share, not more
            if V2_TILES:
                seg = TiledSegmenter(seg)   # R517: upright frames on square tiles (the chair clip's head notch)
        except MattingError:
            raise
        except Exception:   # noqa: BLE001 - the big model is missing or does not load here: v2's clean-up and edge run on the small model's answer
            seg = None
    aid = Segmenter(kind, threads) if seg is not None else None   # the small model stays beside the big one (1 to 2 ms): the big one does not know a drawn or unusual figure at all (measured: nothing found on the invented clip)
    seg = seg or Segmenter(kind, threads)
    if aid is not None:
        kind = "multi"
    isl_sum = hole_sum = resc_sum = notch_sum = 0.0
    trust: Optional[float] = None
    pre = min(float(warmup) / fps, max(0.0, start))
    n_warm = int(round(pre * fps))
    want = int(round(duration * fps)) if duration is not None else None
    n_total = (n_warm + want) if want is not None else None
    every = max(1, int(V2_KEY_EVERY)) if aid is not None else 1   # R525: the multiclass model on every Nth frame (v2 only)
    hold = RESCUE_HOLD ** every   # R525: the rescue's trust moves once per key frame: the same switch time in seconds
    dec = decode(src_path, start - pre, None if duration is None else duration + pre, size, fps, crop_vf)
    enc = encoder(out_path, size, fps)
    ref_path = out_path + ".v1.mp4"
    refs: Optional[List[np.ndarray]] = [] if aid is not None else None   # R515: v1's mask of the same span, beside v2's; R525: kept before its edge step, which runs (on a second decode) only when the chunk takes it
    ref_sm = Smoother(smooth) if aid is not None else None
    flags: List[Dict[str, Any]] = []
    safe_state: Dict[str, Any] = {}
    sm = Smoother(smooth)
    v2_sm = Smoother(V2_TSMOOTH)
    choke, decontam = edge_params(edge_choke_px, edge_decontam)   # R377
    t0, t_model, kept, i, n_keys = time.perf_counter(), 0.0, 0, 0, 0
    zone, zone_n, zone_cut, area_sum = None, 0, 0.0, 0.0
    inf: Dict[str, float] = {"island": 0.0, "hole": 0.0}
    pend: List[Tuple[int, np.ndarray, np.ndarray, np.ndarray, Optional[np.ndarray], np.ndarray]] = []   # R525: frames waiting for the next key frame: (i, rgb, small, c1, ref, grey)
    last: Optional[Tuple[int, np.ndarray, np.ndarray, np.ndarray]] = None   # R525: the last key frame: (i, its big-model answer after rescue and notch fill, c1, grey)

    def grey(x: np.ndarray) -> np.ndarray:
        return np.asarray(Image.fromarray(x).convert("L"), dtype=np.float32)

    def emit(j: int, rgb: np.ndarray, small: np.ndarray, conf: np.ndarray, ref: Optional[np.ndarray]) -> None:
        """Everything after the model, for frame j, in order (the smoothers carry state from frame to frame)."""
        nonlocal isl_sum, hole_sum, zone, zone_n, zone_cut, area_sum, kept, inf
        conf = sm(conf, small)
        al_v2 = None
        if v2 and V2_TSMOOTH > 0 and j >= n_warm - 2:   # R515: the guided edge reads every frame's own sensor noise: the same motion-adaptive average over time as the model's answer, now on the final edge
            conf2, inf = clean_regions(conf)                     # (still picture = still edge); started 2 warm-up frames early so two chunks agree at their join
            al_v2 = (v2_sm(to_alpha_v2(conf2, rgb).astype(np.float32), rgb) + 0.5).astype(np.uint8)
        if j < n_warm:
            return
        if v2:
            if al_v2 is None:
                conf2, inf = clean_regions(conf)
                al_v2 = to_alpha_v2(conf2, rgb)
            isl_sum, hole_sum = isl_sum + inf["island"], hole_sum + inf["hole"]
            al = al_v2
        else:
            al = to_alpha(conf, size, feather)
        al1 = to_alpha(ref, size, feather) if ref is not None else None   # R515: v1's mask of this frame (the small model at the right orientation)
        if padding_guard:   # R383: flat uniform-colour padding (a saturated band, a letterbox) is never the person, whatever the model says
            if zone is None or j % ZONE_EVERY == 0:
                zone = padding.padding_zone(rgb)
            if zone.any():
                zone_cut += float(((al > 12) & zone).mean())
                zone_n += 1
                al = np.where(zone, 0, al).astype(np.uint8)
                if al1 is not None:
                    al1 = np.where(zone, 0, al1).astype(np.uint8)
        if al1 is not None:
            flags.append(safety_frame(al, al1, rgb, safe_state))
            refs.append(al1)
        if choke > 0 or decontam > 0:
            al = refine_edge(al, rgb, choke, decontam)   # R377: no pale fringe of the old wall
        area_sum += float((al > 128).mean())
        enc.stdin.write(al.tobytes())
        kept += 1

    def flush(key: Optional[Tuple[int, np.ndarray, np.ndarray, np.ndarray]]) -> None:
        """R525: the waiting frames between the last key frame and `key` (None: the span ended first; they hold the last key's answer, moved by the small model where the picture moves)."""
        a = last
        b = key or last
        for (j, rgb_j, small_j, c1_j, ref_j, g_j) in pend:
            u = (j - a[0]) / float(max(b[0] - a[0], 1)) if key is not None else 0.0
            emit(j, rgb_j, small_j, between(a[1], b[1], u, c1_j, a[2], b[2], g_j, a[3], b[3]), ref_j)
        pend.clear()

    try:
        for rgb in _read(dec, size):
            if n_total is not None and i >= n_total:
                break
            small = seg.small(rgb)
            t1 = time.perf_counter()
            if aid is None:
                conf = seg.confidence(small)
                t_model += time.perf_counter() - t1
                emit(i, rgb, small, conf, None)
                i += 1
                continue
            small1 = aid.small(rgb)
            c1 = c1_own = aid.confidence(small1)
            ref = ref_sm(c1_own, small1)   # R515: exactly v1's smoothing of the small model, for the safety net
            mh, mw = small.shape[:2]
            if c1.shape != (mh, mw):
                c1 = np.asarray(Image.fromarray(c1, mode="F").resize((mw, mh), Image.BILINEAR), dtype=np.float32)
            if last is not None and not is_key(i, n_total, every):   # R525: no big model on this frame: it waits for the next key frame
                pend.append((i, rgb, small, c1, ref, grey(small)))
                t_model += time.perf_counter() - t1
                i += 1
                continue
            conf = seg.confidence(small)
            # R491 rescue: where the big model finds (almost) no person and the small one does, the small one's answer is used, blended over time so the mask never jumps
            a_big, a_small = float((conf > 0.5).mean()), float((c1 > 0.5).mean())
            now = 1.0 if a_small < RESCUE_MIN_AREA else min(1.0, max(0.0, (a_big / a_small - RESCUE_LO) / (RESCUE_HI - RESCUE_LO)))
            trust = now if trust is None else hold * trust + (1.0 - hold) * now
            if trust < 0.999:
                conf = (trust * conf + (1.0 - trust) * c1).astype(np.float32)
            nf = 0.0
            if NOTCH_FILL:   # R517: the person v2 bites out of its own outline (hair at the back of a head) comes back where v1 is sure and the colour says person
                conf, nf = fill_notches(conf, c1, small)
            if i >= n_warm:
                notch_sum += nf
                resc_sum += 1.0 - trust
                n_keys += 1
            key = (i, conf, c1, grey(small) if every > 1 else c1)
            t_model += time.perf_counter() - t1
            if pend:
                flush(key)
            emit(i, rgb, small, conf, ref)
            last = key
            i += 1
        if pend:
            flush(None)
    finally:
        try:
            dec.stdout.close()
        except Exception:   # noqa: BLE001
            pass
        dec.wait()
        enc.stdin.close()
        enc.wait()
    safety = safety_verdict(flags) if refs is not None else None
    if safety is not None and safety["fallback"]:   # R515: v2 kept something v1 did not, on enough frames: this chunk is v1's mask (the trace goes to the chunk's render info and the video row)
        area_sum = _write_refs(refs, ref_path, src_path, start - pre, None if duration is None else duration + pre, size, fps, crop_vf, n_warm, choke, decontam)
        os.replace(ref_path, out_path)
    if kept == 0:
        raise MattingError("no frames")
    if zone_n and area_sum / kept < MIN_PERSON_AREA:   # R383 gate: the model's answer was (almost) only flat padding: no person is left once it is dropped: the plain panel, typed reason in CUTOUT_UNAVAILABLE
        raise MattingError(f"CUTOUT_MASK_PADDING_ONLY person area {area_sum / kept:.3f} after dropping flat padding")
    v2_info = {"matte": "v1_safety" if safety and safety["fallback"] else "v2", "island": round(isl_sum / max(kept, 1), 5), "hole": round(hole_sum / max(kept, 1), 5), "rescue": round(resc_sum / max(n_keys, 1), 4),
               "notch_fill": round(notch_sum / max(n_keys, 1), 5), "tiles": getattr(seg, "tiles_used", 1), "key_every": every, "key_frames": n_keys, "threads": getattr(seg, "threads", None),   # R525
               "rotation": info.get("rotation", 0), **({"safety": safety} if safety is not None else {})} if v2 else {}
    return {"mode": "person", "frames": kept, "fps": fps, "size": list(size), "model": MODELS[kind][0], "warmup": n_warm, "edge": [choke, decontam], "padding_cut": round(zone_cut / max(kept, 1), 4), "cropped": bool(crop_vf), **v2_info, "model_ms": round(t_model / max(i, 1) * 1000.0, 2),
            "total_ms_per_frame": round((time.perf_counter() - t0) / max(i, 1) * 1000.0, 2), "total_s": round(time.perf_counter() - t0, 3)}


# ----------------------------------------------------------------------------------------------- key: the green screen
def corner_color(src_path: str, at: float = 0.0, patch: float = 0.08) -> Tuple[Tuple[int, int, int], float]:
    """The backdrop's colour: the median RGB of the four corner patches of the frame at `at` (each `patch` of the width and height). -> ((r, g, b), spread) where spread is the largest distance between the
    four patches (0 = identical): a flat backdrop has a small one; the caller refuses a large one."""
    info = probe(src_path)
    size = working_size(info["w"], info["h"], 320)
    p = decode(src_path, at, 0.2, size, None)
    try:
        fr = next(_read(p, size), None)
        if fr is not None:
            fr = fr.copy()
    finally:
        p.kill()
        p.stdout.close()
        p.wait()
    if fr is None:
        raise MattingError("no frame")
    h, w = fr.shape[:2]
    ph, pw = max(2, int(h * patch)), max(2, int(w * patch))
    cs = [np.median(fr[ys, xs].reshape(-1, 3), axis=0) for ys, xs in ((slice(0, ph), slice(0, pw)), (slice(0, ph), slice(w - pw, w)), (slice(h - ph, h), slice(0, pw)), (slice(h - ph, h), slice(w - pw, w)))]
    # the person may stand in a lower corner (wide shoulders): the backdrop is the largest group of corners that agree, the top two first
    best: List[int] = []
    for i in range(4):
        grp = [j for j in range(4) if np.linalg.norm(cs[i] - cs[j]) <= CORNER_AGREE]
        if len(grp) > len(best):
            best = grp
    if len(best) < 2:
        return (int(cs[0][0]), int(cs[0][1]), int(cs[0][2])), 999.0
    med = np.median(np.stack([cs[j] for j in best]), axis=0)
    spread = max(float(np.linalg.norm(cs[j] - med)) for j in best)
    return (int(med[0]), int(med[1]), int(med[2])), spread


def key_hex(rgb: Tuple[int, int, int]) -> str:
    return "0x%02X%02X%02X" % tuple(int(v) for v in rgb)


def despill_chain(rgb: Tuple[int, int, int]) -> str:
    """The ffmpeg filter that removes the backdrop's tint from the person's colour (spill on skin, hair and shirt edges): green or blue; "" for any other colour (no spill rule for it)."""
    r, g, b = (int(v) for v in rgb)
    if g > r + 25 and g > b + 25:
        return "despill=type=green:mix=0.5:expand=0.1"
    if b > r + 25 and b > g + 25:
        return "despill=type=blue:mix=0.5:expand=0.1"
    return ""


def key_graph(rgb: Tuple[int, int, int], size: Tuple[int, int], *, similarity: float = KEY_SIMILARITY, blend: float = KEY_BLEND, feather: float = 1.0, in_label: str = "0:v", out_label: str = "m", crop_vf: str = "") -> str:
    """The graph from a source frame to its grey mask `[out_label]`: chromakey (alpha 0 on the backdrop), the alpha taken out as grey, a little erosion of the fringe, a soft edge."""
    return (f"[{in_label}]{crop_vf + ',' if crop_vf else ''}scale={size[0]}:{size[1]}:flags=bilinear,chromakey=color={key_hex(rgb)}:similarity={similarity:g}:blend={blend:g},format=yuva444p,alphaextract,"
            f"erosion=coordinates=16,gblur=sigma={max(0.1, feather):g},format=gray[{out_label}]")


def key_alpha(src_path: str, out_path: str, *, start: float = 0.0, duration: Optional[float] = None, color: Optional[Tuple[int, int, int]] = None, max_side: int = MAX_SIDE, max_spread: float = 60.0,
              similarity: float = KEY_SIMILARITY, blend: float = KEY_BLEND, crop: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The key mask of a flat-backdrop video for the span -> `out_path`, one ffmpeg command, no model. The colour is sampled at the FIRST frame of the source (`corner_color(src, 0)`), so every chunk keys the same
    colour. Raises MattingError when fewer than two corners agree (the backdrop is not flat): a cut-out that would eat the person is refused, and the caller keeps the plain panel."""
    info = probe(src_path)
    crop_vf = padding.crop_filter(info["w"], info["h"], crop)   # R383: the panel's content rectangle
    cw, ch = padding.crop_box(info["w"], info["h"], crop)[2:] if crop_vf else (info["w"], info["h"])
    size = working_size(cw, ch, max_side)
    spread = 0.0
    if color is None:
        color, spread = corner_color(src_path, 0.0)
        if spread > max_spread:
            raise MattingError(f"the backdrop is not flat (corner spread {spread:.0f})")
    t0 = time.perf_counter()
    cmd = [media.ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{max(0.0, start):.4f}", *(["-t", f"{duration:.4f}"] if duration is not None else []), "-i", src_path,
           "-filter_complex", key_graph(color, size, similarity=similarity, blend=blend, crop_vf=crop_vf), "-map", "[m]", "-an", "-c:v", "libx264", "-crf", "12", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-color_range", "pc", out_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise MattingError("ffmpeg key failed: " + r.stderr[-300:])
    return {"mode": "key", "color": list(color), "spread": round(spread, 1), "size": list(size), "total_s": round(time.perf_counter() - t0, 3)}


# ----------------------------------------------------------------------------------------------- one entry
_PREFLIGHT: Dict[str, Optional[str]] = {}   # per process: mode -> None (works) or the reason it cannot


def reason_of(e: BaseException) -> str:
    """`ClassName first 120 chars of the message` (the one-line reason of CUTOUT_UNAVAILABLE)."""
    if isinstance(e, MattingError) and e.args and str(e.args[0]).strip():   # already a reason line (pre-flight / make_mask)
        return str(e.args[0])
    return f"{type(e).__name__} {' '.join(str(e).split())[:120]}".strip()


def unavailable_reason(mode: str) -> Optional[str]:
    """R374 pre-flight, once per process: None when the `person` model really runs here (interpreter created, tensors allocated, ONE invoke on a grey frame), else the reason. Any exception (no layer, an unresolved custom
    op, a numpy error) is caught: the model never decides anything by raising in the middle of a chunk. Every chunk of a video runs on the same layer and model, so they all decide the same way. `key` needs no model."""
    if mode != "person":
        return None
    if mode not in _PREFLIGHT:
        try:
            seg = Segmenter("square", 1)
            seg.confidence(np.full((256, 256, 3), 128, np.uint8))
            _PREFLIGHT[mode] = None
        except BaseException as e:   # noqa: BLE001 - including a native failure surfaced as RuntimeError
            if isinstance(e, (KeyboardInterrupt, SystemExit)):
                raise
            _PREFLIGHT[mode] = reason_of(e)
    return _PREFLIGHT[mode]


def available(mode: str) -> bool:
    return unavailable_reason(mode) is None


def make_mask(src_path: str, out_path: str, mode: str, *, start: float = 0.0, duration: Optional[float] = None, **kw: Any) -> Dict[str, Any]:
    """The mask for the span. ANY failure of the cut-out (the model's runtime included) surfaces as MattingError only: the caller keeps the plain panel."""
    if mode not in MODES:
        raise MattingError(f"unknown cut-out mode {mode!r}")
    why = unavailable_reason(mode)
    if why:
        raise MattingError(why)
    try:
        if mode == "person":
            return alpha_video(src_path, out_path, start=start, duration=duration, **kw)
        return key_alpha(src_path, out_path, start=start, duration=duration, **kw)
    except MattingError:
        raise
    except Exception as e:   # noqa: BLE001
        raise MattingError(reason_of(e)) from e
