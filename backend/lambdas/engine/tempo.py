"""R530 (dynamic motion v2, item 2): the music's REAL tempo and beat phase for the dynamic motion style when a track has no beat list.

Until now a track without an R342 beat list (every published track today) gave the dynamic style a fixed 120 BPM grid, which drifts against the music (the owner's India videos used
`travel-folk`, 112 BPM: a cut that should land on a beat was 7 percent off after one bar, a whole beat off after 14 beats). This module:

  * estimates the tempo and the beat phase of a track from its audio, offline and deterministically (numpy only, no librosa, no scipy, no model): a spectral-flux onset envelope,
    its autocorrelation over 60 to 200 BPM (guided by the catalogue's own `bpm` against octave errors), then a joint fine search of the period and the first beat that puts the most
    onset energy on the grid, and the bar phase from the low band (the kick);
  * keeps the result per track in a small JSON shipped with the code (`engine/assets/music_tempo.json`, built by `scripts/music_tempo.py` from the track files; the Lambda never decodes
    audio for this), and
  * answers `grid_for(plan_music)`: the arithmetic grid (period, first beat, bar phase) of the plan's track, from the cache, else from the catalogue `bpm` the plan carries
    (`plan["music"]["bpm"]`, first beat at 0: tempo right, phase unknown), else None (then the caller uses the fixed 120 BPM grid: only when there is no music).

The music starts at the video's 0 s (engine/music.resolve) and plays straight for the length of the track; past it, the crossfaded loop of `library.fit` shifts the phase, so the grid is
exact for the first pass of the track (117 s on average) and only its tempo is right after that.
"""
import json
import math
import os
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

SR = 22050
N_FFT = 1024
HOP = 256
FPS = SR / HOP                      # onset envelope frames per second (86.13)
BPM_LO, BPM_HI = 60.0, 200.0
FRAME_LAG_S = (N_FFT / 2) / SR       # an STFT frame is stamped at its start: its centre (where a click weighs most) is half a window later
CACHE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "music_tempo.json")
VERSION = 4
CONF_MIN = 1.8
_CACHE: Dict[str, Any] = {}


# ------------------------------------------------------------------------------------------------ analysis (offline: the build script and the tests)
def onset_envelope(y: np.ndarray, sr: int = SR, band: Optional[Tuple[float, float]] = None) -> np.ndarray:
    """Spectral flux of the log magnitude (half-wave rectified, summed over the band), mean removed, at FPS frames per second. `y` is mono float."""
    y = np.asarray(y, dtype=np.float32)
    if y.size < N_FFT * 2:
        return np.zeros(1, np.float32)
    n = 1 + (y.size - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    win = np.hanning(N_FFT).astype(np.float32)
    mag = np.empty((n, N_FFT // 2 + 1), np.float32)
    for a in range(0, n, 2048):                                   # in blocks: a 3-minute track never holds the whole framed signal at once
        mag[a:a + 2048] = np.abs(np.fft.rfft(y[idx[a:a + 2048]] * win, axis=1))
    if band is not None:
        f = np.fft.rfftfreq(N_FFT, 1.0 / sr)
        mag = mag[:, (f >= band[0]) & (f < band[1])]
    lm = np.log1p(100.0 * mag)
    flux = np.maximum(0.0, np.diff(lm, axis=0)).sum(axis=1)
    flux = np.concatenate([[0.0], flux]).astype(np.float64)
    k = 16                                                         # remove the slow trend (a 0.19 s moving mean), keep the peaks
    trend = np.convolve(flux, np.ones(k) / k, mode="same")
    env = np.maximum(0.0, flux - trend)
    s = env.std()
    return env / s if s > 0 else env


def _acf(env: np.ndarray) -> np.ndarray:
    x = env - env.mean()
    n = 1 << int(math.ceil(math.log2(2 * x.size)))
    f = np.fft.rfft(x, n)
    a = np.fft.irfft(f * np.conj(f), n)[: x.size]
    return a / a[0] if a[0] > 0 else a


def _score(env: np.ndarray, period_f: float, first_f: float) -> float:
    """Mean onset strength on the grid first + k * period (frames, linear interpolation)."""
    pos = np.arange(first_f, env.size - 1, period_f)
    if pos.size < 4:
        return 0.0
    i = np.floor(pos).astype(int)
    w = pos - i
    return float(np.mean(env[i] * (1 - w) + env[i + 1] * w))


def best_phase(env: np.ndarray, period_f: float, steps: int = 96) -> Tuple[float, float]:
    """(first beat in frames, score) of the grid with this period that puts the most onset energy on its beats."""
    best = (0.0, -1.0)
    for j in range(steps):
        ph = period_f * j / steps
        s = _score(env, period_f, ph)
        if s > best[1]:
            best = (ph, s)
    return best


def free_tempo(env: np.ndarray, prior_bpm: float = 118.0, sigma: float = 1.0) -> float:
    """The autocorrelation peak in BPM_LO..BPM_HI, weighted by a broad log-normal prior around `prior_bpm` (comb of the lag and its double, so a half-time feel still counts)."""
    a = _acf(env)
    best, best_v = prior_bpm, -1e9
    for bpm in np.arange(BPM_LO, BPM_HI, 0.25):
        lag = 60.0 * FPS / bpm
        v = _interp(a, lag) + 0.5 * _interp(a, 2 * lag)
        v *= math.exp(-0.5 * (math.log2(bpm / prior_bpm) / sigma) ** 2)
        if v > best_v:
            best, best_v = float(bpm), v
    return best


def _interp(a: np.ndarray, x: float) -> float:
    i = int(x)
    if i + 1 >= a.size:
        return 0.0
    w = x - i
    return float(a[i] * (1 - w) + a[i + 1] * w)


def estimate(y: np.ndarray, sr: int = SR, catalog_bpm: Optional[float] = None) -> Dict[str, Any]:
    """{bpm, first, phase, src, conf, free_bpm} of mono samples `y`. Deterministic.

    1. free tempo from the autocorrelation (prior: the catalogue bpm, else 118);
    2. when a catalogue bpm is known and the free estimate is an octave or a 3:2 away from it (beatless pads, half-time grooves: R342 found 9 of 40 such), the search is redone in
       a 6 percent window around the catalogue value (src `catalog_guided`); a free estimate within 6 percent is kept (src `measured`);
    3. period and first beat are then fitted together (the period in 0.05 percent steps over plus or minus 1.5 percent, the phase in 1/96 of a beat), so a 112.4 BPM track is not
       treated as 112: over two minutes that difference is a third of a beat;
    4. the bar phase: which of the four beats carries the most low-band (kick) energy.
    `conf` is the peak of the phase curve over its mean (white noise 1.3 to 1.6; a clear beat 3 and more); under CONF_MIN the catalogue tempo is kept (src `catalog`)."""
    if sr != SR:
        raise ValueError("resample to %d Hz first" % SR)
    env = onset_envelope(y, sr)
    if env.size < FPS * 4:
        return {"bpm": float(catalog_bpm or 120.0), "first": 0.0, "phase": 0, "src": "catalog" if catalog_bpm else "fixed", "conf": 0.0}
    prior = float(catalog_bpm) if catalog_bpm else 118.0
    free = free_tempo(env, prior, 1.0)
    src, bpm = "measured", free
    if catalog_bpm:
        ratio = free / float(catalog_bpm)
        if abs(ratio - 1.0) > 0.06:
            src = "catalog_guided"
            a = _acf(env)
            cands = np.arange(catalog_bpm * 0.94, catalog_bpm * 1.06, 0.05)
            bpm = float(max(cands, key=lambda b: _interp(a, 60.0 * FPS / b) + 0.5 * _interp(a, 120.0 * FPS / b)))
    # joint fine fit of period and phase, on the full band plus the low band: an off-beat strum or hi-hat is loud too, the kick says where the beat is
    low = onset_envelope(y, sr, (20.0, 160.0))
    both = env + low[: env.size] if low.size >= env.size else env
    best = (bpm, 0.0, -1.0)
    for f in np.arange(-0.015, 0.0151, 0.0005):
        b = bpm * (1.0 + f)
        ph, s = best_phase(both, 60.0 * FPS / b, 48)
        if s > best[2]:
            best = (b, ph, s)
    bpm, ph = best[0], best[1]
    period_f = 60.0 * FPS / bpm
    curve = [_score(both, period_f, period_f * j / 192.0) for j in range(192)]   # the phase again at a finer step; the curve's peak over its mean is the confidence
    j = int(np.argmax(curve))
    ph, s = period_f * j / 192.0, curve[j]
    conf = float(s / np.mean(curve)) if np.mean(curve) > 0 else 0.0
    bars = [_score(low, 4 * period_f, ph + k * period_f) for k in range(4)]
    phase = int(np.argmax(bars))
    first = ph / FPS + FRAME_LAG_S
    if catalog_bpm and conf < CONF_MIN:                            # no usable beat (white noise reaches 1.6): keep the catalogue tempo, the phase is a guess
        src, bpm = "catalog", float(catalog_bpm)
        first = first % (60.0 / bpm)
    return {"bpm": round(float(bpm), 3), "first": round(float(first), 4), "phase": phase, "src": src, "conf": round(conf, 3), "free_bpm": round(float(free), 2)}


def decode(path: str, sr: int = SR, seconds: Optional[float] = None) -> np.ndarray:
    """Mono float32 samples of an audio file at `sr` (ffmpeg; the build script and the tests only, never the Lambda)."""
    import subprocess

    cmd = ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(sr)] + (["-t", str(seconds)] if seconds else []) + ["-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


# ------------------------------------------------------------------------------------------------ runtime: the grid of a plan's track
def load_cache(path: str = CACHE_PATH) -> Dict[str, Any]:
    """{track id: {bpm, first, phase, src, ...}} from the JSON shipped with the code (empty when absent or unreadable). Read once per process."""
    if path in _CACHE:
        return _CACHE[path]
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh).get("tracks") or {}
    except (OSError, ValueError, AttributeError):
        got = {}
    _CACHE[path] = got if isinstance(got, dict) else {}
    return _CACHE[path]


def grid_for(plan_music: Any, cache: Optional[Dict[str, Any]] = None) -> Optional[Tuple[float, float, int, str]]:
    """(period s, first beat s, bar phase, src) for the plan's track when it has no beat list: the cached measurement, else the catalogue `bpm` the plan carries (first beat 0,
    src `catalog`), else None. A tempo outside 60..200 BPM is folded in by octaves (a 48 BPM drone pulses at 96)."""
    pm = plan_music if isinstance(plan_music, dict) else {}
    track = str(pm.get("track") or "")
    if not track:
        return None
    c = load_cache() if cache is None else cache
    e = c.get(track) if isinstance(c, dict) else None
    try:
        if isinstance(e, dict) and _fold(float(e.get("bpm") or 0)):
            bpm, first, phase, src = _fold(float(e["bpm"])), float(e.get("first") or 0.0), int(e.get("phase") or 0), str(e.get("src") or "measured")
            period = 60.0 / bpm
            return period, first % period, phase % 4, ("tempo_" + src)
        bpm = _fold(float(pm.get("bpm") or 0))
    except (TypeError, ValueError):
        return None
    return (60.0 / bpm, 0.0, 0, "catalog") if bpm else None


def _fold(bpm: float) -> float:
    """The tempo moved into BPM_LO..BPM_HI by octaves; 0.0 for nonsense (zero, negative, absurd)."""
    if not 15.0 <= bpm <= 800.0:
        return 0.0
    while bpm < BPM_LO:
        bpm *= 2.0
    while bpm > BPM_HI:
        bpm /= 2.0
    return bpm
