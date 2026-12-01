#!/usr/bin/env python3
"""Offline music analysis (numpy + scipy + ffmpeg only; never runs in a Lambda): tempo, beat grid, downbeats, drops, loudness, brightness, onset density.

  python scripts/music_analyze.py FILE.mp3 [FILE2.mp3 ...]        # JSON per file on stdout
The same functions feed `scripts/music_library.py analyze` (which writes `beats`, `drops`, `lufs` into the catalogue).
"""
import json
import os
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import signal

SR = 22050
N_FFT = 2048
HOP = 512


def decode_mono(path: str, sr: int = SR) -> np.ndarray:
    ff = os.environ.get("FFMPEG_BIN", "ffmpeg")
    p = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", path, "-vn", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"], capture_output=True, timeout=180)
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError("could not decode " + path)
    return np.frombuffer(p.stdout, dtype="<f4").copy()


def stft_mag(y: np.ndarray) -> np.ndarray:
    _, _, z = signal.stft(y, fs=SR, window="hann", nperseg=N_FFT, noverlap=N_FFT - HOP, boundary=None, padded=False)
    return np.abs(z)  # (bins, frames)


def onset_envelope(mag: np.ndarray, band: Optional[Tuple[float, float]] = None) -> np.ndarray:
    """Positive spectral flux of the log-compressed spectrum (optionally one band in Hz), normalised to unit std."""
    freqs = np.linspace(0, SR / 2, mag.shape[0])
    m = mag
    if band:
        m = mag[(freqs >= band[0]) & (freqs < band[1])]
    lm = np.log1p(100.0 * m)
    flux = np.maximum(0.0, np.diff(lm, axis=1)).mean(axis=0)
    flux = np.concatenate([[0.0], flux])
    s = flux.std()
    return flux / s if s > 0 else flux


def estimate_tempo(env: np.ndarray, lo: float = 60.0, hi: float = 190.0, prior: float = 118.0, sigma: float = 0.9) -> float:
    fps = SR / HOP
    e = env - env.mean()
    ac = np.correlate(e, e, mode="full")[len(e) - 1:]
    lags = np.arange(len(ac))
    bpms = 60.0 * fps / np.maximum(lags, 1)
    ok = (bpms >= lo) & (bpms <= hi)
    weight = np.exp(-0.5 * (np.log2(np.maximum(bpms, 1e-6) / prior) / sigma) ** 2)   # a gentle preference for the usual dance/pop range, not a hard rule
    score = np.where(ok, ac * weight, -np.inf)
    best = int(np.argmax(score))
    # refine with a parabola on the autocorrelation
    if 1 <= best < len(ac) - 1:
        a, b, c = ac[best - 1], ac[best], ac[best + 1]
        d = a - 2 * b + c
        off = 0.5 * (a - c) / d if d != 0 else 0.0
        lag = best + max(-1.0, min(1.0, off))
    else:
        lag = float(best)
    return float(60.0 * fps / lag)


def track_beats(env: np.ndarray, bpm: float, tightness: float = 100.0) -> np.ndarray:
    """Ellis (2007) dynamic-programming beat tracker; returns beat times in seconds."""
    fps = SR / HOP
    period = 60.0 * fps / bpm
    n = len(env)
    smooth = np.convolve(env, signal.windows.gaussian(max(3, int(period / 8) * 2 + 1), max(1.0, period / 32)), mode="same")
    score = smooth.copy()
    back = np.full(n, -1, dtype=int)
    for i in range(n):
        lo, hi = int(i - 2 * period), int(i - period / 2)
        if hi <= 0:
            continue
        lo = max(lo, 0)
        idx = np.arange(lo, hi)
        if idx.size == 0:
            continue
        pen = -tightness * (np.log((i - idx) / period)) ** 2
        cand = score[idx] + pen
        j = int(np.argmax(cand))
        score[i] = smooth[i] + cand[j]
        back[i] = idx[j]
    tail = np.where(score[-int(period):] == score[-int(period):].max())[0]
    i = int(len(score) - int(period) + tail[0]) if len(score) > period else int(np.argmax(score))
    beats = [i]
    while back[i] >= 0:
        i = back[i]
        beats.append(i)
    return np.array(beats[::-1]) / fps


def regularise(beats: np.ndarray, bpm: float, dur: float) -> np.ndarray:
    """Fit a straight grid (phase + period) through the tracked beats: a produced track has a constant tempo, so a grid is more usable for cutting than raw peaks."""
    if len(beats) < 4:
        period = 60.0 / bpm
        return np.arange(0.0, dur, period)
    k = np.arange(len(beats))
    slope, icpt = np.polyfit(k, beats, 1)
    # robust: drop outliers once
    res = beats - (slope * k + icpt)
    keep = np.abs(res) < max(0.05, 3 * np.std(res))
    if keep.sum() >= 4:
        slope, icpt = np.polyfit(k[keep], beats[keep], 1)
    t0 = icpt - slope * np.floor(icpt / slope)
    return np.arange(t0, dur, slope)


def downbeat_phase(grid: np.ndarray, low_env: np.ndarray, per_bar: int = 4) -> int:
    """Which of the `per_bar` beat positions is the bar start: the one whose beats carry the most low-band (kick) onset energy."""
    fps = SR / HOP
    vals = np.zeros(per_bar)
    cnt = np.zeros(per_bar)
    for i, t in enumerate(grid):
        f = int(round(t * fps))
        if 0 <= f < len(low_env):
            vals[i % per_bar] += low_env[max(0, f - 1): f + 2].max()
            cnt[i % per_bar] += 1
    return int(np.argmax(vals / np.maximum(cnt, 1)))


def bar_energy(y: np.ndarray, downbeats: np.ndarray, dur: float) -> np.ndarray:
    edges = np.append(downbeats, dur)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        seg = y[int(a * SR): int(b * SR)]
        out.append(float(np.sqrt(np.mean(seg ** 2))) if seg.size else 0.0)
    return np.array(out)


def find_drops(downbeats: np.ndarray, energy: np.ndarray, min_jump_db: float = 3.0) -> List[Dict[str, float]]:
    """A drop is a bar clearly louder than the 2 bars before it (a build or a break ended). Returns [{t, jump_db}] best first by time, at least 4 bars apart."""
    out: List[Dict[str, float]] = []
    db = 20 * np.log10(np.maximum(energy, 1e-6))
    last = -99
    for i in range(2, len(db)):
        prev = float(np.mean(db[max(0, i - 3): i - 0][-2:]))
        jump = float(db[i] - prev)
        if jump >= min_jump_db and i - last >= 4:
            out.append({"t": round(float(downbeats[i]), 2), "jump_db": round(jump, 1)})
            last = i
    return out


def loudness(path: str) -> Dict[str, float]:
    """Integrated loudness (LUFS), loudness range (LU) and true peak (dBTP) by ffmpeg's EBU R128 meter."""
    ff = os.environ.get("FFMPEG_BIN", "ffmpeg")
    p = subprocess.run([ff, "-hide_banner", "-nostdin", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True, timeout=180)
    txt = p.stderr[p.stderr.rfind("Summary:"):]
    g = lambda pat: float(re.search(pat, txt).group(1))  # noqa: E731
    try:
        return {"lufs": g(r"I:\s+(-?[\d.]+) LUFS"), "lra": g(r"LRA:\s+(-?[\d.]+) LU"), "true_peak": g(r"Peak:\s+(-?[\d.]+) dBFS")}
    except Exception:
        return {"lufs": float("nan"), "lra": float("nan"), "true_peak": float("nan")}


def features(y: np.ndarray, hint_bpm: Optional[float] = None) -> Dict[str, Any]:
    dur = len(y) / SR
    mag = stft_mag(y)
    freqs = np.linspace(0, SR / 2, mag.shape[0])
    cent = (mag * freqs[:, None]).sum(0) / np.maximum(mag.sum(0), 1e-9)
    env = onset_envelope(mag)
    low = onset_envelope(mag, (30, 150))
    free = estimate_tempo(env)
    # tempo is ambiguous by octave and by 3:2 / 4:3 (swung or half-time music): with the brief's tempo as a hint, the estimate is made near it (0.3 octave), and the free estimate is kept to flag a disagreement
    bpm = estimate_tempo(env, lo=45.0, hi=200.0, prior=hint_bpm, sigma=0.3) if hint_bpm else free
    grid = regularise(track_beats(env, bpm), bpm, dur)
    bpm_grid = 60.0 / float(np.median(np.diff(grid))) if len(grid) > 2 else bpm
    ph = downbeat_phase(grid, low)
    downs = grid[ph::4]
    peaks, _ = signal.find_peaks(env, height=1.0, distance=int(0.08 * SR / HOP))
    rms = np.sqrt(signal.fftconvolve(y ** 2, np.ones(SR) / SR, mode="same").clip(0)[::SR // 2])
    rms_db = 20 * np.log10(np.maximum(rms, 1e-5))
    fl = mag.T
    flat = float(np.mean(np.exp(np.mean(np.log(fl + 1e-9), 1)) / (fl.mean(1) + 1e-9)))
    # pulse clarity: how strongly the autocorrelation peaks at the beat period (steady beat vs ambient)
    e0 = env - env.mean()
    ac = np.correlate(e0, e0, mode="full")[len(e0) - 1:]
    lag = int(round(60.0 * (SR / HOP) / bpm_grid))
    clarity = float(ac[max(1, lag - 1): lag + 2].max() / max(ac[0], 1e-9))
    return {
        "seconds": round(dur, 1), "bpm": round(float(bpm_grid), 1), "bpm_free": round(float(free), 1), "centroid_hz": int(np.mean(cent)), "onsets_per_s": round(len(peaks) / dur, 2),
        "rms_dbfs": round(float(20 * np.log10(max(float(np.sqrt(np.mean(y ** 2))), 1e-6))), 1), "dyn_range_db": round(float(np.percentile(rms_db, 95) - np.percentile(rms_db, 10)), 1),
        "low_share": round(float(mag[freqs < 150].sum() / max(mag.sum(), 1e-9)), 3), "flatness": round(flat, 3), "pulse_clarity": round(clarity, 3),
        "beats": [round(float(t), 3) for t in grid], "downbeats": [round(float(t), 3) for t in downs],
        "drops": find_drops(downs, bar_energy(y, downs, dur)),
    }


def vector(f: Dict[str, Any]) -> List[float]:
    """The numbers that make two tracks sound alike: tempo (log), brightness (log), onset density, loudness, dynamic range, pulse clarity, low-end share."""
    return [np.log2(max(f["bpm"], 40)), np.log2(max(f["centroid_hz"], 100)), f["onsets_per_s"], f["rms_dbfs"] / 6.0, f["dyn_range_db"] / 6.0, f["pulse_clarity"] * 4, f["low_share"] * 6]


def distance_matrix(vecs: Sequence[Sequence[float]]) -> np.ndarray:
    v = np.asarray(vecs, dtype=float)
    z = (v - v.mean(0)) / np.maximum(v.std(0), 1e-9)
    return np.sqrt(((z[:, None, :] - z[None, :, :]) ** 2).sum(-1) / z.shape[1])


def analyze(path: str, hint_bpm: Optional[float] = None) -> Dict[str, Any]:
    f = features(decode_mono(path), hint_bpm)
    f.update(loudness(path))
    return f


if __name__ == "__main__":
    for pth in sys.argv[1:]:
        r = analyze(pth)
        r["beats"] = r["beats"][:8] + ["..."]
        r["downbeats"] = r["downbeats"][:4] + ["..."]
        print(json.dumps({"file": os.path.basename(pth), **r}))
