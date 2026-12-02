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
MODELS = {"square": ("selfie_segmenter.tflite", (256, 256)), "landscape": ("selfie_segmenter_landscape.tflite", (256, 144))}   # name, (w, h) of the model input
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


def probe(path: str) -> Dict[str, Any]:
    """{w, h, fps, duration} of the first video stream (ffmpeg's own banner: no ffprobe on the Lambda layer)."""
    import re

    r = subprocess.run([media.ffmpeg_bin(), "-hide_banner", "-i", path], capture_output=True, text=True)
    txt = r.stderr
    m = re.search(r"Video:.*?,\s(\d{2,5})x(\d{2,5})", txt)
    f = re.search(r"(\d+(?:\.\d+)?)\s*fps", txt)
    d = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
    if not m:
        raise MattingError("no video stream")
    rot = re.search(r"rotate\s*:\s*(-?\d+)", txt)
    w, h = int(m.group(1)), int(m.group(2))
    if rot and abs(int(rot.group(1))) % 180 == 90:
        w, h = h, w   # ffmpeg autorotates on decode
    return {"w": w, "h": h, "fps": float(f.group(1)) if f else 30.0, "duration": (int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3))) if d else 0.0}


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
        out = np.clip(self.it.get_tensor(self.i_out)[0, :, :, 0], 0.0, 1.0)
        return out[y0:y0 + ch, x0:x0 + cw]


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


# ----------------------------------------------------------------------------------------------- person: the alpha video
def alpha_video(src_path: str, out_path: str, *, start: float = 0.0, duration: Optional[float] = None, warmup: int = WARMUP, smooth: float = SMOOTH, feather: float = FEATHER,
                max_side: int = MAX_SIDE, threads: int = 2, fps: Optional[float] = None, edge_choke_px: Optional[float] = None, edge_decontam: Optional[float] = None,
                crop: Optional[Dict[str, Any]] = None, padding_guard: bool = True) -> Dict[str, Any]:
    """The person's alpha for the span [start, start + duration) of `src_path` -> `out_path` (a grey H.264 video, one frame per source frame of the span, the working size). -> stats {frames, fps, size, model, model_ms,
    total_s}. `warmup` frames before `start` are decoded, run through the smoother and dropped, so a chunk that starts mid-video joins its neighbour. Raises MattingError (no runtime, no video)."""
    info = probe(src_path)
    fps = float(fps or info["fps"] or 30.0)
    cw, ch = info["w"], info["h"]
    crop_vf = padding.crop_filter(cw, ch, crop)   # R383: the panel shows only the content rectangle of a clip with flat padding: the mask has that shape
    if crop_vf:
        cw, ch = padding.crop_box(cw, ch, crop)[2:]
    size = working_size(cw, ch, max_side)
    kind = model_kind(cw, ch)
    seg = Segmenter(kind, threads)
    pre = min(float(warmup) / fps, max(0.0, start))
    n_warm = int(round(pre * fps))
    want = int(round(duration * fps)) if duration is not None else None
    dec = decode(src_path, start - pre, None if duration is None else duration + pre, size, fps, crop_vf)
    enc = encoder(out_path, size, fps)
    sm = Smoother(smooth)
    choke, decontam = edge_params(edge_choke_px, edge_decontam)   # R377
    t0, t_model, kept, i = time.perf_counter(), 0.0, 0, 0
    zone, zone_n, zone_cut, area_sum = None, 0, 0.0, 0.0
    try:
        for rgb in _read(dec, size):
            if want is not None and kept >= want:
                break
            small = seg.small(rgb)
            t1 = time.perf_counter()
            conf = seg.confidence(small)
            t_model += time.perf_counter() - t1
            conf = sm(conf, small)
            if i >= n_warm:
                al = to_alpha(conf, size, feather)
                if padding_guard:   # R383: flat uniform-colour padding (a saturated band, a letterbox) is never the person, whatever the model says
                    if zone is None or i % ZONE_EVERY == 0:
                        zone = padding.padding_zone(rgb)
                    if zone.any():
                        zone_cut += float(((al > 12) & zone).mean())
                        zone_n += 1
                        al = np.where(zone, 0, al).astype(np.uint8)
                if choke > 0 or decontam > 0:
                    al = refine_edge(al, rgb, choke, decontam)   # R377: no pale fringe of the old wall
                area_sum += float((al > 128).mean())
                enc.stdin.write(al.tobytes())
                kept += 1
            i += 1
    finally:
        try:
            dec.stdout.close()
        except Exception:   # noqa: BLE001
            pass
        dec.wait()
        enc.stdin.close()
        enc.wait()
    if kept == 0:
        raise MattingError("no frames")
    if zone_n and area_sum / kept < MIN_PERSON_AREA:   # R383 gate: the model's answer was (almost) only flat padding: no person is left once it is dropped: the plain panel, typed reason in CUTOUT_UNAVAILABLE
        raise MattingError(f"CUTOUT_MASK_PADDING_ONLY person area {area_sum / kept:.3f} after dropping flat padding")
    return {"mode": "person", "frames": kept, "fps": fps, "size": list(size), "model": MODELS[kind][0], "warmup": n_warm, "edge": [choke, decontam], "padding_cut": round(zone_cut / max(kept, 1), 4), "cropped": bool(crop_vf), "model_ms": round(t_model / max(i, 1) * 1000.0, 2),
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
