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
SLICE 2: a keyframe-first pass for 4K and long inputs (`detect_chunk_fast`): decode ONLY the keyframes (-skip_frame nokey) at 48x27, score consecutive keyframes, and run the detector above at full 10 fps only around the pairs that look like
a change (and around every stretch without keyframes longer than MAX_KF_GAP_S, and the first/last stretch of a chunk). Every cut is still confirmed by the detector above, so precision is the same; recall is lost only for a cut that leaves
two keyframes looking alike (a flash or an A-B-A within one keyframe interval). `detect` picks the pass by the facts of the file (`choose_method`); a chunk's result is cached by key (chunks.py) so a retry resumes.
The alternative with zero new code, ffmpeg `select='gt(scene,0.3)'`, is the same family of metric but needs one process per threshold, cannot adapt the threshold, and has no flash rejection; kept as a cross-check in the tests.
"""
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lv import chunks as lvchunks, media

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
# keyframe-first pass
COARSE_MIN = 0.07       # keyframe pairs below this never become candidates (lower than ABS_MIN: two keyframes are 1 s or more apart, a hard cut keeps almost all of its score across them)
COARSE_K_MAD = 5.0
COARSE_CAP = 0.20       # whatever the surroundings, two keyframes this different are always examined (in a file full of cuts the median itself is high)
MAX_KF_GAP_S = 6.0      # a stretch without keyframes longer than this is always examined at full rate
EDGE_GAP_S = 0.3        # the first/last stretch of a chunk (before the first keyframe, after the last) is examined when longer than this
REFINE_PAD_S = 0.3
GIVE_UP_FRACTION = 0.6  # when the windows to refine cover more than this share of the chunk, the plain pass is cheaper: do that
FAST_MIN_EDGE = 1920    # `auto` uses the keyframe pass when the long edge is above this ...
FAST_MIN_DURATION_S = 1800.0   # ... or the file is longer than this


def _thread_args(threads: Optional[int]) -> List[str]:
    return ["-threads", str(int(threads))] if threads else []


def decode_small(path: str, start: float, length: float, fps: int = ANALYSIS_FPS, threads: Optional[int] = None) -> np.ndarray:
    """Frames of [start, start+length) as an array (n, H, W, 3) uint8. Empty array when ffmpeg fails or the file has no video."""
    cmd = [media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += _thread_args(threads) + ["-t", f"{length:.3f}", "-i", path, "-an", "-vf", f"fps={fps},scale={W}:{H}:flags=area,format=rgb24", "-f", "rawvideo", "-"]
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


def scenes_from_cuts(cuts: Sequence[Tuple[float, float, str]], duration: float, start: float = 0.0) -> List[Dict[str, Any]]:
    """Scenes between the cuts; `duration` is the END of the range (the file's length, or the end of a trim) and `start` its beginning (R227), source seconds."""
    bounds = [start] + [c[0] for c in cuts] + [duration]
    scores = [None] + [c[1] for c in cuts]
    return [{"id": i, "t0": round(bounds[i], 3), "t1": round(bounds[i + 1], 3), "cut_score": None if scores[i] is None else round(scores[i], 4)} for i in range(len(bounds) - 1) if bounds[i + 1] - bounds[i] > 1e-3]


def fixed_scenes(t0: float, t1: float, size: float = FALLBACK_SCENE_S) -> List[Tuple[float, float, str]]:
    n = int(t0 // size) + 1
    out = []
    while n * size < t1 - 1e-6:
        out.append((n * size, 0.0, "fixed"))
        n += 1
    return out


_PTS = re.compile(rb"pts_time:\s*(-?[0-9.]+)")


def decode_keyframes(path: str, start: float, length: float, threads: Optional[int] = None) -> Tuple[np.ndarray, np.ndarray]:
    """The keyframes of [start, start+length) only (the decoder skips every other frame: -skip_frame nokey) as (times in the file, frames (n, H, W, 3) uint8). Empty when ffmpeg fails or the counts do not agree."""
    cmd = [media.ffmpeg(), "-hide_banner", "-loglevel", "info", "-nostdin", "-skip_frame", "nokey"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += _thread_args(threads) + ["-t", f"{length:.3f}", "-i", path, "-an", "-fps_mode", "passthrough", "-vf", f"scale={W}:{H}:flags=area,format=rgb24,showinfo", "-f", "rawvideo", "-"]
    proc = media.run(cmd, timeout=1800)
    size = W * H * 3
    n = len(proc.stdout) // size if proc.returncode == 0 else 0
    times = [float(m.group(1)) for m in _PTS.finditer(proc.stderr)]
    if n == 0 or len(times) != n:
        return np.zeros(0), np.zeros((0, H, W, 3), dtype=np.uint8)
    return start + np.array(times, dtype=np.float64), np.frombuffer(proc.stdout[:n * size], dtype=np.uint8).reshape(n, H, W, 3)


def coarse_windows(kt: Sequence[float], kscores: Sequence[float], a: float, b: float) -> List[Tuple[float, float]]:
    """The stretches of [a, b] to examine at full rate, from the keyframe times `kt` and kscores[i] = difference between keyframe i and i-1. Pure function.
    A stretch is (previous keyframe or `a`, this keyframe or `b`) when its score passes min(COARSE_CAP, max(COARSE_MIN, median + COARSE_K_MAD x MAD of the scores within 30 s on each side)), when it is longer than MAX_KF_GAP_S,
    or when it is the head (a .. first keyframe) or the tail (last keyframe .. b) longer than EDGE_GAP_S. Windows are padded by REFINE_PAD_S, clipped to [a, b] and merged where they touch."""
    wins: List[Tuple[float, float]] = []
    n = len(kt)
    if n == 0:
        return [(a, b)]
    if kt[0] - a > EDGE_GAP_S:
        wins.append((a, kt[0]))
    sc = np.asarray(kscores, dtype=np.float64)
    for i in range(1, n):
        gap = kt[i] - kt[i - 1]
        lo, hi = np.searchsorted(kt, kt[i] - 30.0), np.searchsorted(kt, kt[i] + 30.0)
        seg = sc[max(1, lo):max(2, hi)]
        bar = COARSE_MIN
        if len(seg) >= 5:
            med = float(np.median(seg))
            bar = min(COARSE_CAP, max(COARSE_MIN, med + COARSE_K_MAD * float(np.median(np.abs(seg - med)))))
        if sc[i] > bar + 1e-9 or gap > MAX_KF_GAP_S:
            wins.append((kt[i - 1], kt[i]))
    if b - kt[-1] > EDGE_GAP_S:
        wins.append((kt[-1], b))
    padded = sorted((max(a, w0 - REFINE_PAD_S), min(b, w1 + REFINE_PAD_S)) for (w0, w1) in wins)
    merged: List[Tuple[float, float]] = []
    for w in padded:
        if merged and w[0] <= merged[-1][1] + 1e-6:
            merged[-1] = (merged[-1][0], max(merged[-1][1], w[1]))
        else:
            merged.append(w)
    return merged


def detect_chunk_fast(path: str, a: float, b: float, fps: int = ANALYSIS_FPS, threads: Optional[int] = None) -> Dict[str, Any]:
    """Cuts of the chunk [a, b] by the keyframe-first pass. Returns {cuts: [(t, score, kind)] at global times, method, keyframes, refined_s, frames, fallback}. When no keyframe can be read, or the windows to examine cover more than
    GIVE_UP_FRACTION of the chunk, the plain pass is used for the chunk (method says which)."""
    kt, kf = decode_keyframes(path, a, b - a, threads)
    if len(kf) >= 2:
        ks = scores_of(kf)
        wins = coarse_windows(kt.tolist(), ks.tolist(), a, b)
    else:
        wins = [(a, b)]
    refined = sum(w1 - w0 for (w0, w1) in wins)
    if len(kf) < 2 or refined > GIVE_UP_FRACTION * (b - a):
        full = detect_chunk_full(path, a, b, fps, threads)
        return {**full, "method": "full" if len(kf) < 2 else "fast->full", "keyframes": int(len(kf))}
    cuts: List[Tuple[float, float, str]] = []
    frames_n = 0
    for (w0, w1) in wins:
        fr = decode_small(path, w0, w1 - w0, fps, threads)
        frames_n += len(fr)
        cuts += [(w0 + t, sc_, kind) for (t, sc_, kind) in detect_in_frames(fr, fps)]
    return {"cuts": cuts, "fallback": False, "frames": frames_n, "method": "fast", "keyframes": int(len(kf)), "refined_s": round(refined, 2), "windows": len(wins)}


def detect_chunk_full(path: str, a: float, b: float, fps: int = ANALYSIS_FPS, threads: Optional[int] = None) -> Dict[str, Any]:
    frames = decode_small(path, a, b - a, fps, threads)
    if len(frames) < 3:
        return {"cuts": fixed_scenes(a, b), "fallback": True, "frames": len(frames), "method": "fixed"}
    return {"cuts": [(a + t, s, kind) for (t, s, kind) in detect_in_frames(frames, fps)], "fallback": False, "frames": len(frames), "method": "full"}


def choose_method(info: Optional[Dict[str, Any]], duration: float) -> str:
    """`fast` (keyframe-first) for a file with a long edge above FAST_MIN_EDGE px or longer than FAST_MIN_DURATION_S, else `full` (slice 1: one decode pass at 10 fps, 85x real time at 720p)."""
    edge = max((info or {}).get("width") or 0, (info or {}).get("height") or 0)
    return "fast" if edge > FAST_MIN_EDGE or duration > FAST_MIN_DURATION_S else "full"


def _jsonable(r: Dict[str, Any]) -> Dict[str, Any]:
    return {**r, "cuts": [[round(float(t), 3), round(float(s), 4), k] for (t, s, k) in r["cuts"]]}


def merge_chunk_cuts(chunk_list: Sequence[Dict[str, Any]], results: Sequence[Dict[str, Any]], duration: float, start: float = 0.0) -> List[Tuple[float, float, str]]:
    """The cuts of all chunks as one list: a cut counts only from the chunk that OWNS its time (the middle of each overlap is the border), then cuts closer than JOIN_MERGE_S are one (a cut on the border seen by both
    neighbours one frame apart) and scenes shorter than MIN_SCENE_S are merged. Pure and deterministic (the same inputs always give the same list, whatever order the chunks were computed in)."""
    owned: List[Tuple[float, float, str]] = []
    for c, r in zip(chunk_list, results):
        for (t, s, k) in r["cuts"]:
            if c["own_start"] - 1e-9 <= t < c["own_end"] - 1e-9 or (c["index"] == chunk_list[-1]["index"] and t >= c["own_start"] - 1e-9):
                owned.append((float(t), float(s), str(k)))
    return merge_cuts([x for x in owned if start < x[0] < duration], start=start, end=duration)   # `duration` = end of the range, `start` its beginning (R227: a trim; 0 = the whole file)


def detect(path: str, duration: float, fps: int = ANALYSIS_FPS, chunks: Optional[Sequence[Tuple[float, float]]] = None, method: str = "auto", info: Optional[Dict[str, Any]] = None,
           store: Any = None, fingerprint: Optional[str] = None, threads: Optional[int] = None) -> Dict[str, Any]:
    """Scenes of a whole file, chunk by chunk (memory is bounded by the chunk). `method`: auto | full | fast. With a `store` (chunks.LocalStore, ...) every chunk result is kept under its key and a re-run skips
    finished chunks. Returns {scenes, cuts, fallback_chunks, frames_analysed, method, chunks: {n, computed, skipped}, refined_s}."""
    if chunks is not None:   # explicit spans (tests): own stretches by the same rule as plan_chunks
        plan = [{"index": i, "start": a, "end": b, "own_start": 0.0, "own_end": duration} for i, (a, b) in enumerate(chunks)]
        for i in range(len(plan) - 1):
            mid = (plan[i + 1]["start"] + plan[i]["end"]) / 2.0
            plan[i]["own_end"], plan[i + 1]["own_start"] = mid, mid
    else:
        plan = lvchunks.plan_chunks(duration)
    m = choose_method(info, duration) if method == "auto" else method
    fp = fingerprint or (lvchunks.fingerprint_file(path) if store is not None else "")

    def work(c: Dict[str, Any]) -> Dict[str, Any]:
        r = detect_chunk_fast(path, c["start"], c["end"], fps, threads) if m == "fast" else detect_chunk_full(path, c["start"], c["end"], fps, threads)
        return _jsonable(r)

    ran = lvchunks.run_chunks(plan, work, store, fp, "scenes", {"method": m, "fps": fps, "min_scene": MIN_SCENE_S})
    res = ran["results"]
    merged = merge_chunk_cuts(plan, res, duration)
    fallback = [[c["start"], c["end"]] for c, r in zip(plan, res) if r.get("fallback")]
    return {"scenes": scenes_from_cuts(merged, duration), "cuts": [{"t": round(c[0], 3), "score": round(c[1], 4), "kind": c[2]} for c in merged], "fallback_chunks": fallback,
            "frames_analysed": sum(int(r.get("frames", 0)) for r in res), "method": m, "refined_s": round(sum(float(r.get("refined_s", 0.0)) for r in res), 2),
            "chunks": {"n": len(plan), "computed": ran["computed"], "skipped": ran["skipped"]}}
