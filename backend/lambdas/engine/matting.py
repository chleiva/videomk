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

from . import media

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "selfie")
MODELS = {"square": ("selfie_segmenter.tflite", (256, 256)), "landscape": ("selfie_segmenter_landscape.tflite", (256, 144))}   # name, (w, h) of the model input
MAX_SIDE = 720            # the mask's working size: the long side (the model sees 256 px whatever this is; a bigger mask only smooths the edge more finely)
WARMUP = 8                # frames before a chunk's span, run through the smoother and dropped (the join error falls to ~0.0002 of the alpha range)
SMOOTH = 0.6              # the most weight the previous frame can have where nothing moves
MOTION_THR = 18.0         # grey levels of (blurred) frame difference at which a pixel counts as moving: no temporal smoothing there
EDGE_LO, EDGE_HI = 0.35, 0.65   # the model's confidence band that becomes the edge ramp (smoothstep): a blocky 256 px mask turns into a clean silhouette
FEATHER = 1.6             # px of Gaussian softening of the final alpha at the working size
KEY_SIMILARITY, KEY_BLEND = 0.16, 0.08   # ffmpeg chromakey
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


# ----------------------------------------------------------------------------------------------- decode / encode
def decode(src: str, start: float, duration: Optional[float], size: Tuple[int, int], fps: Optional[float]) -> subprocess.Popen:
    cmd = [media.ffmpeg_bin(), "-v", "error", "-ss", f"{max(0.0, start):.4f}", "-i", src]
    if duration is not None:
        cmd += ["-t", f"{duration:.4f}"]
    vf = (f"fps={fps:g}," if fps else "") + f"scale={size[0]}:{size[1]}:flags=bilinear"   # fps FIRST: after scale the bundled ffmpeg 7.1 drops the last frame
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
                max_side: int = MAX_SIDE, threads: int = 2, fps: Optional[float] = None) -> Dict[str, Any]:
    """The person's alpha for the span [start, start + duration) of `src_path` -> `out_path` (a grey H.264 video, one frame per source frame of the span, the working size). -> stats {frames, fps, size, model, model_ms,
    total_s}. `warmup` frames before `start` are decoded, run through the smoother and dropped, so a chunk that starts mid-video joins its neighbour. Raises MattingError (no runtime, no video)."""
    info = probe(src_path)
    fps = float(fps or info["fps"] or 30.0)
    size = working_size(info["w"], info["h"], max_side)
    kind = model_kind(info["w"], info["h"])
    seg = Segmenter(kind, threads)
    pre = min(float(warmup) / fps, max(0.0, start))
    n_warm = int(round(pre * fps))
    want = int(round(duration * fps)) if duration is not None else None
    dec = decode(src_path, start - pre, None if duration is None else duration + pre, size, fps)
    enc = encoder(out_path, size, fps)
    sm = Smoother(smooth)
    t0, t_model, kept, i = time.perf_counter(), 0.0, 0, 0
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
                enc.stdin.write(to_alpha(conf, size, feather).tobytes())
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
    return {"mode": "person", "frames": kept, "fps": fps, "size": list(size), "model": MODELS[kind][0], "warmup": n_warm, "model_ms": round(t_model / max(i, 1) * 1000.0, 2),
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


def key_graph(rgb: Tuple[int, int, int], size: Tuple[int, int], *, similarity: float = KEY_SIMILARITY, blend: float = KEY_BLEND, feather: float = 1.0, in_label: str = "0:v", out_label: str = "m") -> str:
    """The graph from a source frame to its grey mask `[out_label]`: chromakey (alpha 0 on the backdrop), the alpha taken out as grey, a little erosion of the fringe, a soft edge."""
    return (f"[{in_label}]scale={size[0]}:{size[1]}:flags=bilinear,chromakey=color={key_hex(rgb)}:similarity={similarity:g}:blend={blend:g},format=yuva444p,alphaextract,"
            f"erosion=coordinates=16,gblur=sigma={max(0.1, feather):g},format=gray[{out_label}]")


def key_alpha(src_path: str, out_path: str, *, start: float = 0.0, duration: Optional[float] = None, color: Optional[Tuple[int, int, int]] = None, max_side: int = MAX_SIDE, max_spread: float = 60.0,
              similarity: float = KEY_SIMILARITY, blend: float = KEY_BLEND) -> Dict[str, Any]:
    """The key mask of a flat-backdrop video for the span -> `out_path`, one ffmpeg command, no model. The colour is sampled at the FIRST frame of the source (`corner_color(src, 0)`), so every chunk keys the same
    colour. Raises MattingError when fewer than two corners agree (the backdrop is not flat): a cut-out that would eat the person is refused, and the caller keeps the plain panel."""
    info = probe(src_path)
    size = working_size(info["w"], info["h"], max_side)
    spread = 0.0
    if color is None:
        color, spread = corner_color(src_path, 0.0)
        if spread > max_spread:
            raise MattingError(f"the backdrop is not flat (corner spread {spread:.0f})")
    t0 = time.perf_counter()
    cmd = [media.ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{max(0.0, start):.4f}", *(["-t", f"{duration:.4f}"] if duration is not None else []), "-i", src_path,
           "-filter_complex", key_graph(color, size, similarity=similarity, blend=blend), "-map", "[m]", "-an", "-c:v", "libx264", "-crf", "12", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-color_range", "pc", out_path]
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
