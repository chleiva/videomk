"""R428: objective measurements of one candidate clip (numpy + scipy only; no model). Used by select.py and by the engine's own test of the shipped library.

Everything here exists to keep the library CLEAN (owner rule, 3 Dec 2026: "I really want to avoid noise. Nothing weird."): a clip that is harsh, shrill, distorted, glitchy, tonal, cut off or noisy at the end is measured here and dropped by the gates in select.py.
`lufs_short` is the ITU-R BS.1770 K-weighted mean-square loudness of the whole (trimmed) clip WITHOUT the 400 ms gating blocks (a clip is shorter than a block): consistent between clips, which is all the level matching needs.
"""
from typing import Any, Dict

import numpy as np
from scipy import signal

_BARK_EDGES = np.array([0, 100, 200, 300, 400, 510, 630, 770, 920, 1080, 1270, 1480, 1720, 2000, 2320, 2700, 3150, 3700, 4400, 5300, 6400, 7700, 9500, 12000, 15500], dtype=float)


def _k_weight(x: np.ndarray, sr: int) -> np.ndarray:
    """BS.1770 K-weighting: a high-shelf (+4 dB at 1.7 kHz) then a 38 Hz high-pass (the coefficients for 48 kHz re-derived for `sr` by the bilinear transform)."""
    f0, g, q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = np.tan(np.pi * f0 / sr)
    vh = 10 ** (g / 20)
    vb = vh ** 0.4996667741545416
    a0 = 1 + k / q + k * k
    b = [(vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0]
    a = [1, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]
    y = signal.lfilter(b, a, x)
    f0, q = 38.13547087602444, 0.5003270373238773
    k = np.tan(np.pi * f0 / sr)
    a0 = 1 + k / q + k * k
    return signal.lfilter([1 / a0, -2 / a0, 1 / a0], [1, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0], y)


def lufs_short(x: np.ndarray, sr: int) -> float:
    if x.size == 0:
        return -120.0
    y = _k_weight(x.astype(np.float64), sr)
    return float(-0.691 + 10 * np.log10(float(np.mean(y * y)) + 1e-12))


def trim(x: np.ndarray, sr: int, floor_db: float = -48.0, keep_ms: float = 12.0) -> np.ndarray:
    """Cut leading and trailing digital quiet (below `floor_db` relative to the clip's peak), keeping a few ms."""
    if x.size == 0:
        return x
    peak = float(np.max(np.abs(x))) or 1.0
    idx = np.where(np.abs(x) > peak * 10 ** (floor_db / 20))[0]
    if idx.size == 0:
        return x[:0]
    k = int(sr * keep_ms / 1000)
    return x[max(0, idx[0] - k): min(x.size, idx[-1] + k)]


def sharpness_acum(x: np.ndarray, sr: int) -> float:
    """Zwicker-style sharpness (acum) from the Bark-band energy of the whole clip: high when the energy sits in the top bands (hiss, shrill, harsh). A coarse proxy, used only to rank and gate."""
    n = 2048
    if x.size < n:
        x = np.pad(x, (0, n - x.size))
    f, t, S = signal.stft(x, sr, nperseg=n, noverlap=n // 2, boundary=None)
    P = np.mean(np.abs(S) ** 2, axis=1)
    N, z = [], []
    for i in range(len(_BARK_EDGES) - 1):
        m = (f >= _BARK_EDGES[i]) & (f < _BARK_EDGES[i + 1])
        e = float(P[m].sum()) + 1e-18
        N.append(e ** 0.23)   # specific loudness ~ energy^0.23
        z.append(i + 1.0)
    N, z = np.array(N), np.array(z)
    g = np.where(z < 15.8, 1.0, 0.15 * np.exp(0.42 * (z - 15.8)) + 0.85)
    return float(0.11 * np.sum(N * g * z) / (np.sum(N) + 1e-12))


def measure(x: np.ndarray, sr: int) -> Dict[str, Any]:
    """x: mono float in [-1, 1]. Returns the numbers the gates use."""
    full = x.astype(np.float64)
    t = trim(full, sr)
    out: Dict[str, Any] = {"raw_s": round(full.size / sr, 3), "dur_s": round(t.size / sr, 3)}
    if t.size < int(0.02 * sr):
        out["empty"] = True
        return out
    peak = float(np.max(np.abs(full)))
    out["peak_db"] = round(20 * np.log10(peak + 1e-12), 2)
    out["clip_frac"] = round(float(np.mean(np.abs(full) > 0.985)), 5)
    out["lufs"] = round(lufs_short(t, sr), 2)
    out["lead_ms"] = round(1000 * (np.argmax(np.abs(full) > peak * 10 ** (-48 / 20))) / sr, 1)
    # a clean end: the last 40 ms must be far below the loudest 40 ms (no cut-off, no noise tail, no hiss)
    win = min(int(0.04 * sr), max(8, t.size // 4))
    env = np.sqrt(np.convolve(t * t, np.ones(win) / win, mode="same"))
    out["tail_db"] = round(20 * np.log10(float(np.mean(t[-win:] ** 2) ** 0.5) / (float(env.max()) + 1e-12) + 1e-12), 1)
    out["head_db"] = round(20 * np.log10(float(np.mean(t[:win] ** 2) ** 0.5) / (float(env.max()) + 1e-12) + 1e-12), 1)
    f, tt, S = signal.stft(t, sr, nperseg=1024, noverlap=768, boundary=None) if t.size >= 1024 else signal.stft(np.pad(t, (0, 1024 - t.size)), sr, nperseg=1024, noverlap=768, boundary=None)
    M = np.abs(S) ** 2 + 1e-14
    tot = M.sum(0)
    active = tot > tot.max() * 1e-3
    Ma = M[:, active] if active.any() else M
    en = Ma.sum()
    out["hf5k"] = round(float(Ma[f >= 5000].sum() / en), 4)       # energy share above 5 kHz (hiss, shrill)
    out["hf10k"] = round(float(Ma[f >= 10000].sum() / en), 4)
    out["lf200"] = round(float(Ma[f < 200].sum() / en), 4)
    out["centroid"] = round(float((f[:, None] * Ma).sum() / en), 0)
    flat = np.exp(np.mean(np.log(Ma), axis=0)) / np.mean(Ma, axis=0)
    out["flatness"] = round(float(np.median(flat)), 5)           # 1 = noise-like, near 0 = tonal
    # tonality: how much of the energy is in a few persistent narrow peaks (a pitched sound: bell, beep, whistle)
    pk = Ma.max(axis=0) / Ma.sum(axis=0)
    out["peakiness"] = round(float(np.median(pk)), 4)
    mean_spec = Ma.mean(axis=1)
    out["tonal_peak"] = round(float(mean_spec.max() / (mean_spec.sum() + 1e-18)), 4)
    out["peak_hz"] = int(f[int(np.argmax(mean_spec))])   # where that peak sits: a low one is the body of a thud, a higher one is a pitch
    flux = np.sqrt(np.sum(np.maximum(0, np.diff(np.sqrt(M), axis=1)) ** 2, axis=0))
    out["flux"] = round(float(np.mean(flux) / (np.sqrt(np.mean(M)) + 1e-12)), 3)
    out["sharp"] = round(sharpness_acum(t, sr), 3)
    # roughness proxy: share of the amplitude envelope's modulation energy between 40 and 150 Hz (buzz, rattle, distortion)
    e2 = np.abs(signal.hilbert(t))
    e2 = e2 - e2.mean()
    if e2.size >= int(0.12 * sr):
        sp = np.abs(np.fft.rfft(e2 * np.hanning(e2.size))) ** 2
        fr = np.fft.rfftfreq(e2.size, 1 / sr)
        out["rough"] = round(float(sp[(fr >= 40) & (fr <= 150)].sum() / (sp[(fr >= 1) & (fr <= 400)].sum() + 1e-18)), 4)
    else:
        out["rough"] = 0.0
    # dropout: for sustained sounds, a hole in the middle (a glitch): the lowest 20 ms RMS in the middle half against the median
    h = int(0.02 * sr)
    n = t.size // h
    if n >= 12:
        r = np.sqrt(np.mean(t[: n * h].reshape(n, h) ** 2, axis=1))
        mid = r[n // 4: 3 * n // 4]
        out["dropout_db"] = round(20 * np.log10((float(mid.min()) + 1e-9) / (float(np.median(r)) + 1e-9)), 1)
    else:
        out["dropout_db"] = 0.0
    out["crest_db"] = round(20 * np.log10(peak / (float(np.sqrt(np.mean(t * t))) + 1e-12)), 1)
    return out
