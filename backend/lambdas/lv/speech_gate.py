"""The cheap "is there speech at all?" gate of the digest (R247): deterministic, numpy only, no model, no paid call.

Why: Amazon Transcribe is 72 % of the cost of a long-video run (docs/LONG_VIDEO_2H_RUN_2026-11-29.md) and a trip video, a dashcam, a concert clip or a drone flight has no speech to transcribe. The digest asks this gate for the audio of
each chunk (the audio is already extracted for Transcribe, so the gate costs a decode and a few FFTs: about 0.3 s for 10 minutes) and starts a Transcribe job only when the answer is yes.

What it measures, on 64 ms frames of 16 kHz mono audio:
  active     frame energy above max(noise floor + ACTIVE_DB_OVER_FLOOR dB, ABS_FLOOR_DB). The floor is the 10th percentile of the frame energies, so a loud steady engine is "floor", not "activity".
  voiced     an active frame with a periodic part in the pitch range of a human voice (autocorrelation peak at a lag of 70 to 400 Hz, at least PITCH_MIN) and not mostly rumble (energy below 94 Hz under LOW_MAX of the total).
  cv         coefficient of variation of the linear frame envelope (speech goes loud and quiet every few syllables; a steady tone, wind, an engine, white noise do not).
  runs       R247 live check: scattered "voiced" frames are not enough, running water, a waterfall and leaves pass that test (voiced 10 to 34 % of the audio, on real QA footage). Speech HOLDS a pitch: a run is at least RUN_FRAMES (12 frames every 16 ms
             = about 0.25 s) consecutive voiced frames (autocorrelation peak >= RUN_PEAK 0.6) whose pitch lag moves less than RUN_TOL (10 %) from one frame to the next. Measured on real footage (QA, 30 Nov): a broadcast talk 12 s of runs a minute, a
             10-second spoken clip 2.1 s, running water 0.6, a waterfall 0.6, ferns in wind 1.1.
Answer: speech = voiced for at least MIN_VOICED_FRAC of the audio AND cv >= MIN_CV AND, inside the best RUN_WINDOW_S (20 s) window, at least MIN_RUN_S (1.0 s, knob DIGEST_SPEECH_MIN_RUN_S) of runs (scaled down for audio shorter than that). A lone comment in a long
quiet stretch is still found (its runs are close together); noise has its runs spread out.

It is deliberately LENIENT: music and singing pass (the cost of a wrong yes is one Transcribe job, about USD 0.006 a minute, that returns nothing); only silence, steady noise (wind, engine, rain, hiss), steady tones and
rumble answer no. Quiet or distant speech is the failure to watch (a wrong no loses the words): the thresholds are env knobs (DIGEST_SPEECH_MIN_VOICED, DIGEST_SPEECH_MIN_CV), the numbers are returned with the answer so the
ledger and the digest header record why, and the live check of R247 calibrates them on real footage.
"""
import os
from typing import Any, Dict

import numpy as np

SR = 16000
FRAME = 1024                    # 64 ms
HOP = 256                       # 16 ms
BLOCK = 4096                    # frames per block of the FFT work (a 10-minute chunk is 37,500 frames)
ACTIVE_DB_OVER_FLOOR = 10.0
ABS_FLOOR_DB = -62.0            # under this a frame is silence whatever the floor (a phone's own noise is about -70 dBFS)
PITCH_MIN = 0.35
PITCH_LAGS = (SR // 400, SR // 70)    # 40 .. 228 samples
LOW_MAX = 0.6
LOW_BINS = 6                    # 6 x 15.6 Hz = 94 Hz
DIGITAL_SILENCE_DB = -90.0
RUN_FRAMES, RUN_PEAK, RUN_TOL = 12, 0.6, 0.10      # 12 frames every 16 ms = 0.19 s + the frame: a pitch held for about a quarter of a second
LONG_AUDIO_S, LONG_RUN_FACTOR = 120.0, 1.5
RUN_WINDOW_S, MIN_RUN_S = 20.0, 1.0
MIN_VOICED_S = 1.5              # a spoken sentence has at least this much voiced sound; fewer seconds are a cough, a shout, a bird
MIN_VOICED_FRAC = 0.003         # 0.3 % of the audio (2 s in 10 minutes): small on purpose, so one comment in a long silent stretch is still found


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def analyse(pcm: np.ndarray, sr: int = SR) -> Dict[str, Any]:
    """The measurements and the answer for one stretch of mono audio (int16 or float in [-1, 1]). Frames of 64 ms every 16 ms (overlapping: a pitch run is then stable against where the frame grid happens to start; a 10-minute chunk
    is processed in blocks, never as one matrix)."""
    x = np.asarray(pcm)
    if x.dtype.kind in "iu":
        x = x.astype(np.float32) / 32768.0
    x = x.astype(np.float32, copy=False)
    n = (len(x) - FRAME) // HOP + 1 if len(x) >= FRAME else 0
    out: Dict[str, Any] = {"seconds": round(len(x) / float(sr), 2), "speech": False, "reason": "no_audio", "active_frac": 0.0, "voiced_frac": 0.0, "voiced_s": 0.0, "cv": 0.0, "floor_db": None, "run_s": 0.0, "best_run_s": 0.0}
    if n < 16:
        return out
    win = np.hanning(FRAME).astype(np.float32)
    view = np.lib.stride_tricks.sliding_window_view(x, FRAME)[::HOP]
    hop_s = HOP / float(sr)
    energy = np.empty(n, dtype=np.float32)
    for a in range(0, n, BLOCK):
        energy[a:a + BLOCK] = ((view[a:a + BLOCK] * win) ** 2).mean(axis=1)
    db = 10.0 * np.log10(energy + 1e-12)
    live = db > DIGITAL_SILENCE_DB      # frames of true digital silence (a muted stretch, an edit) do not make the noise floor: it is the floor of the SOUND that is there
    floor = float(np.percentile(db[live], 10)) if live.sum() >= 4 else float(np.percentile(db, 10))
    active = db > max(floor + ACTIVE_DB_OVER_FLOOR, ABS_FLOOR_DB)
    out.update(floor_db=round(floor, 1), active_frac=round(float(active.mean()), 4))
    if not active.any():
        out["reason"] = "silence" if floor <= ABS_FLOOR_DB + 6 else "steady_noise"
        return out
    env = np.sqrt(energy)
    cv = float(env.std() / (env.mean() + 1e-12))
    peak, lag, low = np.zeros(n, dtype=np.float32), np.zeros(n, dtype=np.int32), np.zeros(n, dtype=np.float32)
    idx = np.flatnonzero(active)
    for a in range(0, len(idx), BLOCK):
        sel = idx[a:a + BLOCK]
        spec = np.abs(np.fft.rfft(view[sel] * win, axis=1)) ** 2
        ac = np.fft.irfft(spec, n=FRAME, axis=1)
        seg = ac[:, PITCH_LAGS[0]:PITCH_LAGS[1] + 1]
        peak[sel] = seg.max(axis=1) / (ac[:, 0] + 1e-12)
        lag[sel] = seg.argmax(axis=1) + PITCH_LAGS[0]
        low[sel] = spec[:, :LOW_BINS].sum(axis=1) / (spec.sum(axis=1) + 1e-12)
    not_rumble = low < LOW_MAX
    voiced = active & (peak >= PITCH_MIN) & not_rumble
    voiced_frac, voiced_s = float(voiced.mean()), float(voiced.sum()) * hop_s
    # pitched runs: RUN_FRAMES consecutive strongly voiced frames whose pitch lag moves less than RUN_TOL from one frame to the next
    strong = active & (peak >= RUN_PEAK) & not_rumble
    in_run = np.zeros(n, dtype=bool)
    i = 0
    while i < n:
        if not strong[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and strong[j + 1] and abs(int(lag[j + 1]) - int(lag[j])) <= RUN_TOL * lag[j]:
            j += 1
        if j - i + 1 >= RUN_FRAMES:
            in_run[i:j + 1] = True
        i = j + 1
    w = min(n, max(1, int(round(RUN_WINDOW_S / hop_s))))
    csum = np.concatenate([[0], np.cumsum(in_run)])
    best_run_s = float((csum[w:] - csum[:n - w + 1]).max()) * hop_s
    seconds = len(x) / float(sr)
    out.update(voiced_frac=round(voiced_frac, 4), voiced_s=round(voiced_s, 1), cv=round(cv, 3), run_s=round(float(in_run.sum()) * hop_s, 1), best_run_s=round(best_run_s, 2))
    min_frac, min_cv = _f("DIGEST_SPEECH_MIN_VOICED", MIN_VOICED_FRAC), _f("DIGEST_SPEECH_MIN_CV", 0.3)
    min_s = min(MIN_VOICED_S, max(0.8, 0.15 * seconds))     # a clip of a few seconds cannot hold 1.5 s of voiced frames
    need = min(_f("DIGEST_SPEECH_MIN_RUN_S", MIN_RUN_S) * (1.0 if seconds <= LONG_AUDIO_S else LONG_RUN_FACTOR), max(0.3, 0.05 * seconds))   # noise has more chances to make a run in a longer stretch
    if voiced_frac < min_frac or voiced_s < min_s:
        out["reason"] = "no_voice"
    elif cv < min_cv:
        out["reason"] = "steady_sound"
    elif best_run_s < need:
        out["reason"] = "no_pitched_runs"       # voiced frames, but scattered: water, wind in leaves, hiss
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
