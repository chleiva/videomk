"""The cheap "is there speech at all?" gate of the digest (R247): deterministic, numpy only, no model, no paid call.

Why: Amazon Transcribe is 72 % of the cost of a long-video run (docs/LONG_VIDEO_2H_RUN_2026-11-29.md) and a trip video, a dashcam, a concert clip or a drone flight has no speech to transcribe. The digest asks this gate for the audio of
each chunk (the audio is already extracted for Transcribe, so the gate costs a decode and a few FFTs: about 0.3 s for 10 minutes) and starts a Transcribe job only when the answer is yes.

What it measures, on 64 ms frames of 16 kHz mono audio:
  active     frame energy above max(noise floor + ACTIVE_DB_OVER_FLOOR dB, ABS_FLOOR_DB). The floor is the 10th percentile of the frame energies, so a loud steady engine is "floor", not "activity".
  voiced     an active frame with a periodic part in the pitch range of a human voice (autocorrelation peak at a lag of 70 to 400 Hz, at least PITCH_MIN) and not mostly rumble (energy below 94 Hz under LOW_MAX of the total).
  cv         coefficient of variation of the linear frame envelope (speech goes loud and quiet every few syllables; a steady tone, wind, an engine, white noise do not).
Answer: speech = voiced for at least MIN_VOICED_FRAC of the audio AND at least MIN_VOICED_S seconds in all AND cv >= MIN_CV.

It is deliberately LENIENT: music and singing pass (the cost of a wrong yes is one Transcribe job, about USD 0.006 a minute, that returns nothing); only silence, steady noise (wind, engine, rain, hiss), steady tones and
rumble answer no. Quiet or distant speech is the failure to watch (a wrong no loses the words): the thresholds are env knobs (DIGEST_SPEECH_MIN_VOICED, DIGEST_SPEECH_MIN_CV), the numbers are returned with the answer so the
ledger and the digest header record why, and the live check of R247 calibrates them on real footage.
"""
import os
from typing import Any, Dict

import numpy as np

SR = 16000
FRAME = 1024                    # 64 ms
ACTIVE_DB_OVER_FLOOR = 10.0
ABS_FLOOR_DB = -62.0            # under this a frame is silence whatever the floor (a phone's own noise is about -70 dBFS)
PITCH_MIN = 0.35
PITCH_LAGS = (SR // 400, SR // 70)    # 40 .. 228 samples
LOW_MAX = 0.6
LOW_BINS = 6                    # 6 x 15.6 Hz = 94 Hz
MIN_VOICED_S = 2.5              # a spoken sentence has at least this much voiced sound; fewer seconds are a cough, a shout, a bird
MIN_VOICED_FRAC = 0.003         # 0.3 % of the audio (2 s in 10 minutes): small on purpose, so one comment in a long silent stretch is still found


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def analyse(pcm: np.ndarray, sr: int = SR) -> Dict[str, Any]:
    """The measurements and the answer for one stretch of mono audio (int16 or float in [-1, 1])."""
    x = np.asarray(pcm)
    if x.dtype.kind in "iu":
        x = x.astype(np.float32) / 32768.0
    x = x.astype(np.float32, copy=False)
    n = len(x) // FRAME
    out: Dict[str, Any] = {"seconds": round(len(x) / float(sr), 2), "speech": False, "reason": "no_audio", "active_frac": 0.0, "voiced_frac": 0.0, "voiced_s": 0.0, "cv": 0.0, "floor_db": None}
    if n < 4:
        return out
    fr = x[: n * FRAME].reshape(n, FRAME) * np.hanning(FRAME).astype(np.float32)
    energy = (fr ** 2).mean(axis=1)
    db = 10.0 * np.log10(energy + 1e-12)
    floor = float(np.percentile(db, 10))
    active = db > max(floor + ACTIVE_DB_OVER_FLOOR, ABS_FLOOR_DB)
    out.update(floor_db=round(floor, 1), active_frac=round(float(active.mean()), 4))
    if not active.any():
        out["reason"] = "silence" if floor <= ABS_FLOOR_DB + 6 else "steady_noise"
        return out
    env = np.sqrt(energy)
    cv = float(env.std() / (env.mean() + 1e-12))
    spec = np.abs(np.fft.rfft(fr[active], axis=1)) ** 2
    total = spec.sum(axis=1) + 1e-12
    low = spec[:, :LOW_BINS].sum(axis=1) / total
    ac = np.fft.irfft(spec, n=FRAME, axis=1)
    peak = ac[:, PITCH_LAGS[0]:PITCH_LAGS[1] + 1].max(axis=1) / (ac[:, 0] + 1e-12)
    v = (peak >= PITCH_MIN) & (low < LOW_MAX)
    voiced = np.zeros(n, dtype=bool)
    voiced[np.flatnonzero(active)] = v
    frame_s = FRAME / float(sr)
    voiced_frac, voiced_s = float(voiced.mean()), float(voiced.sum()) * frame_s
    out.update(voiced_frac=round(voiced_frac, 4), voiced_s=round(voiced_s, 1), cv=round(cv, 3))
    min_frac, min_cv = _f("DIGEST_SPEECH_MIN_VOICED", MIN_VOICED_FRAC), _f("DIGEST_SPEECH_MIN_CV", 0.3)
    min_s = min(MIN_VOICED_S, max(0.8, 0.15 * len(x) / float(sr)))     # a clip of a few seconds cannot hold 2.5 s of voiced frames
    if voiced_frac < min_frac or voiced_s < min_s:
        out["reason"] = "no_voice"
    elif cv < min_cv:
        out["reason"] = "steady_sound"
    else:
        out.update(speech=True, reason="speech")
    return out


def decode(path: str, start: float = 0.0, duration: float = 0.0) -> np.ndarray:
    """16 kHz mono int16 of a local audio or video file (empty array when ffmpeg cannot read it)."""
    from lv import media
    cmd = [media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin"] + (["-ss", f"{start:.3f}"] if start else []) + ["-i", path] + (["-t", f"{duration:.3f}"] if duration else []) + ["-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    p = media.run(cmd, timeout=600)
    if p.returncode != 0 or not p.stdout:
        return np.zeros(0, dtype=np.int16)
    return np.frombuffer(p.stdout[: len(p.stdout) // 2 * 2], dtype=np.int16)


def detect(path: str) -> Dict[str, Any]:
    """The gate for an audio file (the chunk's extracted FLAC): `analyse(decode(path))`."""
    return analyse(decode(path))
