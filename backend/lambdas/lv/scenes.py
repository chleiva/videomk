"""Deterministic scene-cut detection (no model).

Method (docs/LONG_VIDEO_SUMMARIZATION_DESIGN.md section 5, simplified for slice 1): ONE decode pass per 10-minute chunk at ANALYSIS_FPS, every frame reduced to 48x27 RGB (area average,
so noise and compression grain vanish). The ffmpeg fps filter makes the rate constant, so variable-frame-rate files behave like constant ones. Per consecutive pair:
    score = max(mean |difference| / 255, 0.6 x half the L1 distance of the 16-bin luma histograms)       0 = identical, about 0.3 or more = a hard cut
The mean difference sees a change of place or colour, the histogram sees a change of exposure/content that keeps the layout; the max of both is robust to either.
A frame i is a CUT when
  1. score[i] is a local maximum and >= max(ABS_MIN, median + K_MAD x MAD) of the scores in the surrounding 60 s (adaptive: a shaky handheld clip raises its own bar, a static lecture lowers it)
  2. frame i+0.3 s is still unlike frame i-1-0.3 s (rejects flashes and a hand passing the lens: they come back to what they were)
A DISSOLVE is accepted where frame i differs from frame i-0.8 s by DISSOLVE_MIN although no single step passes the bar (cumulative difference).
Cuts closer than MIN_SCENE_S are merged (the stronger one stays). If a chunk cannot be decoded: fixed scenes of FALLBACK_SCENE_S for that chunk. The cut time is the time of the FIRST frame of the new scene
(resolution 1 / ANALYSIS_FPS). Output: [{id, t0, t1, cut_score}].
The alternative with zero new code, ffmpeg `select='gt(scene,0.3)'`, is the same family of metric but needs one process per threshold, cannot adapt the threshold, and has no flash rejection; kept as a cross-check in the tests.
"""
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lv import media

ANALYSIS_FPS = 10
W, H = 48, 27
ABS_MIN = 0.10          # no cut below this score whatever the surroundings
K_MAD = 6.0
ADAPT_WINDOW_S = 60.0
CONFIRM_S = 0.3
DISSOLVE_S = 0.8
DISSOLVE_MIN = 0.22
MIN_SCENE_S = 1.5
FALLBACK_SCENE_S = 20.0
JOIN_MERGE_S = 0.5      # the same cut seen by two chunks (they overlap by 2 s)


def decode_small(path: str, start: float, length: float, fps: int = ANALYSIS_FPS) -> np.ndarray:
    """Frames of [start, start+length) as an array (n, H, W, 3) uint8. Empty array when ffmpeg fails or the file has no video."""
    cmd = [media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-t", f"{length:.3f}", "-i", path, "-an", "-vf", f"fps={fps},scale={W}:{H}:flags=area,format=rgb24", "-f", "rawvideo", "-"]
    proc = media.run(cmd, timeout=1800)
    size = W * H * 3
    n = len(proc.stdout) // size if proc.returncode == 0 else 0
    if n == 0:
        return np.zeros((0, H, W, 3), dtype=np.uint8)
    return np.frombuffer(proc.stdout[:n * size], dtype=np.uint8).reshape(n, H, W, 3)


def luma(frames: np.ndarray) -> np.ndarray:
    return (frames[..., 0] * 0.299 + frames[..., 1] * 0.587 + frames[..., 2] * 0.114)


def histograms(frames: np.ndarray) -> np.ndarray:
    y = luma(frames).reshape(len(frames), -1)
    idx = np.minimum((y // 16).astype(np.int64), 15)
    h = np.zeros((len(frames), 16), dtype=np.float64)
    for b in range(16):
        h[:, b] = (idx == b).mean(axis=1)
    return h


def pair_score(a: np.ndarray, b: np.ndarray, ha: np.ndarray, hb: np.ndarray) -> float:
    mad = float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean()) / 255.0
    return max(mad, 0.6 * 0.5 * float(np.abs(ha - hb).sum()))


def scores_of(frames: np.ndarray) -> np.ndarray:
    """scores[i] = difference between frame i and frame i-1 (scores[0] = 0)."""
    n = len(frames)
    out = np.zeros(n, dtype=np.float64)
    if n < 2:
        return out
    f16 = frames.astype(np.int16)
    mad = np.abs(f16[1:] - f16[:-1]).reshape(n - 1, -1).mean(axis=1) / 255.0
    h = histograms(frames)
    hist = 0.6 * 0.5 * np.abs(h[1:] - h[:-1]).sum(axis=1)
    out[1:] = np.maximum(mad, hist)
    return out


def threshold_at(scores: np.ndarray, i: int, fps: int = ANALYSIS_FPS) -> float:
    half = int(ADAPT_WINDOW_S * fps / 2)
    seg = scores[max(1, i - half):i + half + 1]
    if len(seg) < 5:
        return ABS_MIN
    med = float(np.median(seg))
    mad = float(np.median(np.abs(seg - med)))
    return max(ABS_MIN, med + K_MAD * mad)


def detect_in_frames(frames: np.ndarray, fps: int = ANALYSIS_FPS) -> List[Tuple[float, float, str]]:
    """Cuts of one decoded span as (time within the span, score, 'cut'|'dissolve'). Pure function of the frames."""
    n = len(frames)
    if n < 3:
        return []
    sc = scores_of(frames)
    k = max(1, int(round(CONFIRM_S * fps)))
    found: List[Tuple[float, float, str]] = []
    hard = set()
    # Every candidate gets the same local bar; the two outputs below need np.median over 60 s per index, so compute it on a stride of 1 s and reuse
    bars = {}
    for i in range(1, n):
        if sc[i] >= ABS_MIN:
            key = i // fps
            if key not in bars:
                bars[key] = threshold_at(sc, min(n - 1, key * fps + fps // 2), fps)
    for i in range(1, n):
        s = sc[i]
        if s < ABS_MIN or s < bars[i // fps]:
            continue
        if s < sc[i - 1] or (i + 1 < n and s <= sc[i + 1]):   # local maximum (ties: the later one loses)
            continue
        # flash / occlusion: the picture k frames (0.3 s) before the change and the one k frames after it must still be unlike each other. A flash comes back to what it was, so both its entry
        # and its exit fail this test; a real cut passes it. (Near the ends of the span the nearest frames are used.)
        a, b = frames[max(0, i - 1 - k)], frames[min(n - 1, i + k)]
        ha, hb = histograms(np.stack([a, b]))
        if pair_score(a, b, ha, hb) < 0.5 * bars[i // fps]:
            continue
        found.append((i / fps, float(s), "cut"))
        hard.add(i)
    w = max(2, int(round(DISSOLVE_S * fps)))
    if n > w:
        f16 = frames.astype(np.int16)
        cum = np.abs(f16[w:] - f16[:-w]).reshape(n - w, -1).mean(axis=1) / 255.0   # cum[m] = frame m+w against frame m
        m = 0
        while m < len(cum):
            if cum[m] >= DISSOLVE_MIN and not any(abs((m + w // 2) - c) <= w for c in hard) and _stays(frames, max(0, m - k), min(n - 1, m + w + k)):
                # the dissolve is where the cumulative difference stops growing: take the first m whose NEXT value is not higher
                e = m
                while e + 1 < len(cum) and cum[e + 1] > cum[e]:
                    e += 1
                centre = (m + e + w) / 2.0
                if not any(abs(centre - c) <= w for c in hard):
                    found.append((centre / fps, float(cum[e]), "dissolve"))
                    hard.add(int(centre))
                m = e + w
            else:
                m += 1
    return sorted(found)


def _stays(frames: np.ndarray, m: int, j: int) -> bool:
    """A dissolve ends in something new: the picture k frames after it is unlike the one k frames before it (a flash is gone by then, so it fails this)."""
    return float(np.abs(frames[j].astype(np.int16) - frames[m].astype(np.int16)).mean()) / 255.0 >= DISSOLVE_MIN * 0.8


def merge_cuts(cuts: Sequence[Tuple[float, float, str]], min_scene: float = MIN_SCENE_S, start: float = 0.0, end: Optional[float] = None) -> List[Tuple[float, float, str]]:
    """Cuts seen twice (chunk joins) are one; a cut that makes a scene shorter than `min_scene` loses against its stronger neighbour (the first/last scene count from `start`/`end`)."""
    out: List[Tuple[float, float, str]] = []
    for c in sorted(cuts):
        if out and c[0] - out[-1][0] < JOIN_MERGE_S:
            if c[1] > out[-1][1]:
                out[-1] = c
            continue
        out.append(c)
    while out:
        bounds = [start] + [c[0] for c in out] + ([end] if end is not None else [])
        short = next((k for k in range(len(bounds) - 1) if bounds[k + 1] - bounds[k] < min_scene), None)
        if short is None:
            break
        left, right = short - 1, short   # indexes in `out` of the cuts that bound the short scene (left < 0: it starts at `start`; right >= len(out): it ends at `end`)
        cand = [i for i in (left, right) if 0 <= i < len(out)]
        out.pop(min(cand, key=lambda i: out[i][1]))
    return out


def scenes_from_cuts(cuts: Sequence[Tuple[float, float, str]], duration: float) -> List[Dict[str, Any]]:
    bounds = [0.0] + [c[0] for c in cuts] + [duration]
    scores = [None] + [c[1] for c in cuts]
    return [{"id": i, "t0": round(bounds[i], 3), "t1": round(bounds[i + 1], 3), "cut_score": None if scores[i] is None else round(scores[i], 4)} for i in range(len(bounds) - 1) if bounds[i + 1] - bounds[i] > 1e-3]


def fixed_scenes(t0: float, t1: float, size: float = FALLBACK_SCENE_S) -> List[Tuple[float, float, str]]:
    n = int(t0 // size) + 1
    out = []
    while n * size < t1 - 1e-6:
        out.append((n * size, 0.0, "fixed"))
        n += 1
    return out


def detect(path: str, duration: float, fps: int = ANALYSIS_FPS, chunks: Optional[Sequence[Tuple[float, float]]] = None) -> Dict[str, Any]:
    """Scenes of a whole file, chunk by chunk (memory is bounded by the chunk). Returns {scenes, cuts, fallback_chunks, frames_analysed}."""
    plan = list(chunks) if chunks is not None else media.chunk_plan(duration)
    cuts: List[Tuple[float, float, str]] = []
    fallback = []
    total = 0
    for (a, b) in plan:
        frames = decode_small(path, a, b - a, fps)
        total += len(frames)
        if len(frames) < 3:
            fallback.append([a, b])
            cuts += [c for c in fixed_scenes(a, b)]
            continue
        cuts += [(a + t, s, kind) for (t, s, kind) in detect_in_frames(frames, fps)]
    merged = merge_cuts([c for c in cuts if 0.0 < c[0] < duration], start=0.0, end=duration)
    return {"scenes": scenes_from_cuts(merged, duration), "cuts": [{"t": round(c[0], 3), "score": round(c[1], 4), "kind": c[2]} for c in merged], "fallback_chunks": fallback, "frames_analysed": total}
