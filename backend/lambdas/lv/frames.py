"""Per-scene frame sampling and mosaics (contact sheets).

Sampling rule (design section 5): a scene of L seconds gets n = clamp(ceil(L / 5), MIN_PER_SCENE, MAX_PER_SCENE) frames: the first and the last 0.3 s of the scene always, the others stratified-jittered
(L cut into equal strata, one frame per stratum, the jitter seeded by the scene id and a seed, so the same file always gives the same frames). A scene longer than SUB_SPAN_S is sampled as
consecutive sub-spans (a lecture still yields frames; it stays ONE scene). Black, blurred and near-duplicate (dHash distance <= DUP_BITS) frames are dropped, never the last one of a scene.
A global budget per source minute (FRAMES_PER_MIN_MIN..MAX, by cuts per minute: static content 2, fast cuts 8) takes frames from the scenes that have most, longest scenes first.
Frames are grabbed in ONE streamed decode per 10-minute chunk at GRID_FPS (slice 2: for files with a long edge above SEEK_MIN_EDGE, one `-ss` seek per frame instead: decoding 4K at 4 fps all through the chunk costs
as much as the plain scene pass, while a seek decodes only the frames between a keyframe and the wanted one) (times snap to that grid: the first frame of a scene rounds up, the last rounds down, so a sample never lands in the neighbour scene).
Mosaic: cols x rows cells (default 6 x 6 = 36), canvas 1568 px wide (the long edge a model reads without downscaling), cells 16:9 letter/pillar-boxed, 2 px gutters, the cell number burned in a corner.
The TIME of every cell is never read off the picture: it is given as text next to the image (passes.mosaic_legend).
"""
import hashlib
import io
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lv import media

GRID_FPS = 4
EDGE_S = 0.3
MIN_PER_SCENE = 3
MAX_PER_SCENE = 8
SECONDS_PER_FRAME = 5.0
SUB_SPAN_S = 60.0
FRAMES_PER_MIN_MIN = 2
FRAMES_PER_MIN_MAX = 8
DUP_BITS = 5
BLACK_LUMA = 10.0
BLUR_VAR = 8.0
CANVAS_W = 1568
GUTTER = 2
COLS, ROWS = 6, 6
JPEG_QUALITY = 72


def _jit(seed: str, scene_id: int, k: int) -> float:
    h = hashlib.sha256(f"{seed}:{scene_id}:{k}".encode()).digest()
    return int.from_bytes(h[:4], "big") / 2 ** 32


def _snap(t: float, how: str) -> float:
    g = float(GRID_FPS)
    return (math.ceil(t * g - 1e-9) if how == "up" else math.floor(t * g + 1e-9) if how == "down" else round(t * g)) / g


def span_times(t0: float, t1: float, scene_id: int, seed: str, n: Optional[int] = None) -> List[float]:
    """Times of the frames of one span [t0, t1) on the grid, sorted and distinct."""
    L = t1 - t0
    if L <= 0:
        return []
    n = n if n is not None else max(MIN_PER_SCENE, min(MAX_PER_SCENE, int(math.ceil(L / SECONDS_PER_FRAME))))
    first = _snap(t0 + EDGE_S, "up")
    last = _snap(t1 - EDGE_S, "down")
    if last <= first:   # a very short scene: one frame in the middle
        return [min(max(t0, _snap(t0 + L / 2, "near")), max(t0, t1 - 1.0 / GRID_FPS))]
    times = {first, last}
    m = n - 2
    for k in range(max(0, m)):
        lo = first + (last - first) * k / m
        hi = first + (last - first) * (k + 1) / m
        t = lo + (hi - lo) * (0.2 + 0.6 * _jit(seed, scene_id, k))
        times.add(min(last, max(first, _snap(t, "near"))))
    return sorted(times)


def scene_times(scene: Dict[str, Any], seed: str) -> List[float]:
    t0, t1, sid = float(scene["t0"]), float(scene["t1"]), int(scene["id"])
    if t1 - t0 <= SUB_SPAN_S * 1.5:
        return span_times(t0, t1, sid, seed)
    n_sub = int(math.ceil((t1 - t0) / SUB_SPAN_S))
    size = (t1 - t0) / n_sub
    out: List[float] = []
    for j in range(n_sub):
        out += span_times(t0 + j * size, t0 + (j + 1) * size, sid * 1000 + j, seed)
    return sorted(set(out))


def frames_per_minute(cuts_per_minute: float) -> int:
    return int(max(FRAMES_PER_MIN_MIN, min(FRAMES_PER_MIN_MAX, round(2 + 2 * cuts_per_minute))))


def plan_samples(scenes: Sequence[Dict[str, Any]], duration: float, seed: str = "lv", fpm: Optional[int] = None) -> List[Dict[str, Any]]:
    """[{scene, t}] for the whole file, within the global budget (never fewer than one frame per scene)."""
    per_scene = {s["id"]: scene_times(s, seed) for s in scenes}
    if fpm is None:
        fpm = frames_per_minute(max(0, len(scenes) - 1) / max(duration / 60.0, 1e-9))
    budget = max(int(fpm * duration / 60.0), len(scenes), 1)   # never fewer than one frame per scene
    length = {s["id"]: s["t1"] - s["t0"] for s in scenes}
    total = sum(len(v) for v in per_scene.values())
    while total > budget:
        sid = max((i for i in per_scene if len(per_scene[i]) > 1), key=lambda i: (len(per_scene[i]), length[i], -i), default=None)
        if sid is None:
            break
        ts = per_scene[sid]
        ts.pop(len(ts) // 2)   # the middle frames go first: the first and last of a scene stay
        total -= 1
    return [{"scene": s["id"], "t": t} for s in scenes for t in per_scene[s["id"]]]


# --------------------------------------------------------------------------------------------- grabbing

def cell_size(cols: int = COLS, canvas_w: int = CANVAS_W) -> Tuple[int, int]:
    cw = (canvas_w - GUTTER * (cols + 1)) // cols
    return cw, int(round(cw * 9 / 16))


SEEK_MIN_EDGE = 1920   # a file with a long edge above this is grabbed frame by frame with a seek


def _vf(cw: int, ch: int) -> str:
    return f"scale={cw}:{ch}:force_original_aspect_ratio=decrease:flags=area,pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2:color=black,format=rgb24"


def grab_seek(path: str, times: Sequence[float], cw: int, ch: int, threads: Optional[int] = None) -> Dict[float, np.ndarray]:
    """Same result as `grab`, one ffmpeg per frame with an accurate seek (-ss before -i: the decoder starts at the keyframe before t and drops frames until t). Cost per frame: the frames between the keyframe and t,
    not the whole chunk. Times that could not be decoded are missing."""
    out: Dict[float, np.ndarray] = {}
    size = cw * ch * 3
    for t in sorted(set(times)):
        cmd = [media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}"] + (["-threads", str(int(threads))] if threads else []) + ["-i", path, "-an", "-frames:v", "1",
               "-vf", _vf(cw, ch), "-f", "rawvideo", "-"]
        proc = media.run(cmd, timeout=300)
        if proc.returncode == 0 and len(proc.stdout) >= size:
            out[t] = np.frombuffer(proc.stdout[:size], dtype=np.uint8).reshape(ch, cw, 3).copy()
    return out


def grab(path: str, times: Sequence[float], cw: int, ch: int, chunk_s: float = media.CHUNK_S, seek: Optional[bool] = None, threads: Optional[int] = None) -> Dict[float, np.ndarray]:
    """{time: RGB array (ch, cw, 3)} for the given times (on the GRID_FPS grid), one streamed decode per chunk, letter/pillar-boxed to cw x ch. Times that could not be decoded are missing."""
    import subprocess
    out: Dict[float, np.ndarray] = {}
    if not times:
        return out
    if seek:
        return grab_seek(path, times, cw, ch, threads)
    groups: Dict[int, List[float]] = {}
    for t in sorted(set(times)):
        groups.setdefault(int(t // chunk_s), []).append(t)
    size = cw * ch * 3
    for gi, ts in sorted(groups.items()):
        start = max(0.0, ts[0] - 0.5)
        want = {int(round((t - start) * GRID_FPS)): t for t in ts}
        last = max(want)
        cmd = [media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{start:.3f}", "-i", path, "-an",
               "-vf", f"fps={GRID_FPS}," + _vf(cw, ch),
               "-frames:v", str(last + 1), "-f", "rawvideo", "-"]
        p = subprocess.Popen(media.adapt_cmd(cmd), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        try:
            i = 0
            while i <= last:
                buf = p.stdout.read(size)
                if len(buf) < size:
                    break
                if i in want:
                    out[want[i]] = np.frombuffer(buf, dtype=np.uint8).reshape(ch, cw, 3).copy()
                i += 1
        finally:
            p.stdout.close()
            p.kill()
            p.wait()
    return out


# --------------------------------------------------------------------------------------------- quality filters

def _gray(a: np.ndarray) -> np.ndarray:
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def is_black(a: np.ndarray) -> bool:
    return float(_gray(a).mean()) < BLACK_LUMA


def sharpness(a: np.ndarray) -> float:
    """Variance of the Laplacian of the grey image (low = blurred or flat)."""
    g = _gray(a)
    lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(lap.var())


def dhash(a: np.ndarray) -> int:
    from PIL import Image
    im = Image.fromarray(a).convert("L").resize((9, 8))
    px = np.asarray(im, dtype=np.int16)
    bits = (px[:, 1:] > px[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def filter_frames(items: Sequence[Tuple[float, np.ndarray]]) -> List[Tuple[float, np.ndarray]]:
    """The frames of ONE scene (time-sorted) without black, blurred or near-duplicate ones; the best one stays if all would go."""
    items = sorted(items, key=lambda x: x[0])
    keep: List[Tuple[float, np.ndarray]] = []
    hashes: List[int] = []
    for t, a in items:
        if is_black(a) or sharpness(a) < BLUR_VAR:
            continue
        h = dhash(a)
        if any(bin(h ^ x).count("1") <= DUP_BITS for x in hashes):
            continue
        keep.append((t, a))
        hashes.append(h)
    if not keep and items:
        keep = [max(items, key=lambda x: (sharpness(x[1]), _gray(x[1]).mean()))]
    return keep


# --------------------------------------------------------------------------------------------- mosaics

def _font(size: int):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def build_mosaics(samples: Sequence[Dict[str, Any]], images: Dict[float, np.ndarray], cols: int = COLS, rows: int = ROWS, canvas_w: int = CANVAS_W) -> List[Dict[str, Any]]:
    """Time-ordered cells packed into mosaics of cols x rows. Returns [{index, jpeg, w, h, cells: [{n, t, scene}]}]; the last mosaic is only as tall as its rows."""
    from PIL import Image, ImageDraw
    cw, ch = cell_size(cols, canvas_w)
    cells = [(s["t"], s["scene"], images[s["t"]]) for s in sorted(samples, key=lambda s: (s["t"], s["scene"])) if s["t"] in images]
    per = cols * rows
    font = _font(max(11, ch // 9))
    out: List[Dict[str, Any]] = []
    for mi in range(0, len(cells), per):
        part = cells[mi:mi + per]
        nrows = (len(part) + cols - 1) // cols
        W = cols * cw + GUTTER * (cols + 1)
        H = nrows * ch + GUTTER * (nrows + 1)
        canvas = Image.new("RGB", (W, H), (24, 24, 24))
        d = ImageDraw.Draw(canvas)
        meta = []
        for k, (t, sid, arr) in enumerate(part):
            x, y = GUTTER + (k % cols) * (cw + GUTTER), GUTTER + (k // cols) * (ch + GUTTER)
            canvas.paste(Image.fromarray(arr), (x, y))
            label = str(k + 1)
            d.rectangle((x, y, x + font.size * 0.62 * len(label) + 6 if hasattr(font, "size") else x + 14, y + (font.size + 4 if hasattr(font, "size") else 14)), fill=(0, 0, 0))
            d.text((x + 3, y + 1), label, fill=(255, 255, 90), font=font)
            meta.append({"n": k + 1, "t": round(t, 2), "scene": sid})
        buf = io.BytesIO()
        canvas.save(buf, "JPEG", quality=JPEG_QUALITY, optimize=True)
        out.append({"index": len(out) + 1, "jpeg": buf.getvalue(), "w": W, "h": H, "cells": meta})
    return out


def sample_and_pack(path: str, scenes: Sequence[Dict[str, Any]], duration: float, seed: str = "lv", cols: int = COLS, rows: int = ROWS, fpm: Optional[int] = None,
                    span: Optional[Tuple[float, float]] = None, info: Optional[Dict[str, Any]] = None, threads: Optional[int] = None) -> Dict[str, Any]:
    """Plan (for the whole file: the budget is global), keep the samples inside `span` if given, grab, filter per scene, pack. Returns {mosaics, samples (kept), planned, dropped}."""
    cw, ch = cell_size(cols)
    planned = plan_samples(scenes, duration, seed, fpm)
    if span is not None:
        planned = [p for p in planned if span[0] <= p["t"] < span[1]]
    seek = max((info or {}).get("width") or 0, (info or {}).get("height") or 0) > SEEK_MIN_EDGE
    imgs = grab(path, [p["t"] for p in planned], cw, ch, seek=seek, threads=threads)
    by_scene: Dict[int, List[Tuple[float, np.ndarray]]] = {}
    for p in planned:
        if p["t"] in imgs:
            by_scene.setdefault(p["scene"], []).append((p["t"], imgs[p["t"]]))
    kept: List[Dict[str, Any]] = []
    kept_imgs: Dict[float, np.ndarray] = {}
    for sid, items in by_scene.items():
        for t, a in filter_frames(items):
            kept.append({"scene": sid, "t": t})
            kept_imgs[t] = a
    mosaics = build_mosaics(kept, kept_imgs, cols, rows)
    return {"mosaics": mosaics, "samples": sorted(kept, key=lambda s: s["t"]), "planned": len(planned), "dropped": len(planned) - len(kept)}
