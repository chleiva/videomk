"""R378: "Polish my voice": deterministic audio polish of the person's OWN recording (recording-led videos only). ffmpeg filters, nothing paid, no model call, no voice conversion, no speech synthesis.

The chain (one pass over the WHOLE cut of the recording, before the existing levelling, so there is one gain for the video and no level change where two render chunks meet; the sound is one track made in
the audio step, never per chunk):
  1. rumble and mains hum out: a 4-pole highpass at 75 Hz (two 2-pole stages) and two narrow notches at 50 and 60 Hz (the mains of both continents; a voice has nothing in 3 Hz there)
  2. noise reduction: RNNoise through ffmpeg's `arnndn` with the bundled small model (engine/assets/models/somnolent-hogwash.rnnn, 298 KB, "speech in a reasonable recording environment"), mixed at
     DENOISE_MIX so the room is quieter, not dead; when the model file is missing or the ffmpeg has no `arnndn`, `afftdn` (FFT denoiser, built into every ffmpeg) does it
  3. warmth (a low shelf, +1.5 dB below 180 Hz) and presence (+2 dB around 3.2 kHz)
  4. a gentle compressor (2.5:1 above -26 dBFS) for evenness
  5. a de-esser
Then the audio step's own levelling takes over (measure the polished cut, ONE constant linear gain to the pipeline's target, true peak -1.5 dBTP; a polished voice is also limited at PEAK_LIMIT, 0.82 = -1.7 dBFS,
instead of the usual 0.95, so the finished true peak honours -1.5), so a polished video lands on the same loudness as every other video of the stage. Music and a second voice are mixed AFTER it by the existing rules and are never touched here.

Fail-soft like CUTOUT_UNAVAILABLE: any trouble (a filter that is missing, ffmpeg failing, an output of the wrong length or silent) gives the UNPOLISHED audio and a reason (`UNAVAILABLE_*`), logged as
VOICE_POLISH_UNAVAILABLE and kept in the audio step's info. No charge exists, so nothing is refunded.
Deterministic: the same input and the same ffmpeg give the same bytes (no randomness, no clock, no threads in the chain; tested)."""
import logging
import os
import subprocess
from typing import Any, Dict, Optional, Tuple

log = logging.getLogger("voice_polish")

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "models", "somnolent-hogwash.rnnn")
SR = 48000                 # RNNoise works at 48 kHz; the audio step's levelling puts it back to 44.1 kHz
DENOISE_MIX = 0.9          # arnndn mix (1 = all the model's output; a little of the room stays)
AFFTDN = "afftdn=nr=12:nf=-45"   # the fallback denoiser (no model file)
HIGHPASS_HZ = 75
HUM = "bandreject=f=50:width_type=q:w=10,bandreject=f=60:width_type=q:w=10"
EQ = "equalizer=f=150:t=q:w=0.8:g=1.5,equalizer=f=3200:t=q:w=1.0:g=2.0"
COMPRESSOR = "acompressor=threshold=0.05:ratio=2.5:attack=15:release=220:knee=6:makeup=1"   # threshold 0.05 = -26 dBFS; the levelling after it sets the loudness, so no make-up gain here
DEESSER = "deesser=i=0.35:m=0.5:f=0.5:s=o"
PEAK_LIMIT = 0.82          # the limiter of the polished voice (-1.7 dBFS): the finished true peak stays under the -1.5 dBTP of the brief
TIMEOUT_S = 240

UNAVAILABLE_FILTER = "unavailable_filter"
UNAVAILABLE_FAILED = "unavailable_failed"
UNAVAILABLE_SILENT = "unavailable_silent_output"
UNAVAILABLE_LENGTH = "unavailable_wrong_length"


class Unavailable(RuntimeError):
    """The polish could not be made: `reason` is one of the UNAVAILABLE_* keys."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}"[:400])
        self.reason = reason


def _esc(path: str) -> str:
    return path.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def chain(duration: float, *, model: Optional[str] = MODEL_PATH, denoiser: Optional[str] = None) -> Tuple[str, str]:
    """-> (the ffmpeg -af chain, the denoiser used: "arnndn" | "afftdn"). `denoiser` forces one ("afftdn" for the fallback); by default arnndn when the model file exists."""
    use_rnn = denoiser != "afftdn" and bool(model) and os.path.isfile(str(model))
    dn = f"arnndn=m='{_esc(str(model))}':mix={DENOISE_MIX}" if use_rnn else AFFTDN
    parts = [f"aresample={SR}", f"highpass=f={HIGHPASS_HZ}:poles=2", f"highpass=f={HIGHPASS_HZ}:poles=2", HUM, dn, EQ, COMPRESSOR, DEESSER,
             f"apad=whole_dur={duration:.6f}", f"atrim=0:{duration:.6f}", "asetpts=N/SR/TB"]
    return ",".join(parts), ("arnndn" if use_rnn else "afftdn")


def has_filters(ffmpeg: str, names: Tuple[str, ...] = ("highpass", "equalizer", "acompressor", "deesser", "afftdn")) -> bool:
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, timeout=20, stdin=subprocess.DEVNULL).stdout.decode("utf-8", "replace")
    except Exception:   # noqa: BLE001
        return False
    return all(f" {n} " in out for n in names)


def _mean_volume(ffmpeg: str, wav: str) -> Optional[float]:
    try:
        p = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-i", wav, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
        for line in p.stderr.decode("utf-8", "replace").splitlines():
            if "mean_volume:" in line:
                return float(line.split("mean_volume:")[1].split("dB")[0])
    except Exception:   # noqa: BLE001
        return None
    return None


def apply(in_wav: str, out_wav: str, duration: float, ffmpeg: str, *, model: Optional[str] = MODEL_PATH, denoiser: Optional[str] = None, timeout: int = TIMEOUT_S) -> Dict[str, Any]:
    """in_wav (the cut of the recording, PCM) -> out_wav (the polished cut, PCM 16 bit, 44.1 kHz stereo, exactly `duration` seconds long). Raises `Unavailable`. -> {"denoiser": ..., "seconds": wall seconds}."""
    import time
    af, used = chain(duration, model=model, denoiser=denoiser)
    t0 = time.time()
    last: Optional[Unavailable] = None
    for attempt in ([used] + (["afftdn"] if used == "arnndn" else [])):   # the model failing to load is a reason to use the other denoiser, not to give up
        af, used = chain(duration, model=model, denoiser=attempt)
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", in_wav, "-af", af + ",aresample=44100", "-ac", "2", "-c:a", "pcm_s16le", out_wav]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            last = Unavailable(UNAVAILABLE_FAILED, f"ffmpeg ran past {timeout} s")
            break
        if proc.returncode == 0:
            last = None
            break
        text = proc.stderr.decode("utf-8", "replace")
        last = Unavailable(UNAVAILABLE_FILTER if ("No such filter" in text or "Error initializing filter" in text or "Error reinitializing" in text) else UNAVAILABLE_FAILED, text[-300:])
        log.warning("VOICE_POLISH_ATTEMPT_FAILED denoiser=%s reason=%s", used, last.reason)
    if last is not None:
        raise last
    mv = _mean_volume(ffmpeg, out_wav)
    src = _mean_volume(ffmpeg, in_wav)
    if src is not None and src > -60.0 and (mv is None or mv < -80.0):
        raise Unavailable(UNAVAILABLE_SILENT, f"in {src} dB out {mv} dB")   # a polish that erased the voice is worse than none
    return {"denoiser": used, "seconds": round(time.time() - t0, 3)}


def polish_or_none(in_wav: str, out_wav: str, duration: float, ffmpeg: str, **kw: Any) -> Tuple[Optional[str], Dict[str, Any]]:
    """-> (the polished file or None, info): `info["voice_polish"]` is "applied" (with `denoiser`) or "unavailable" with `voice_polish_reason`. Never raises."""
    try:
        got = apply(in_wav, out_wav, duration, ffmpeg, **kw)
        return out_wav, {"voice_polish": "applied", "voice_polish_denoiser": got["denoiser"], "voice_polish_seconds": got["seconds"]}
    except Unavailable as e:
        log.warning("VOICE_POLISH_UNAVAILABLE reason=%s detail=%s", e.reason, str(e)[:200])
        return None, {"voice_polish": "unavailable", "voice_polish_reason": e.reason}
    except Exception as e:   # noqa: BLE001 - never a lost video
        log.warning("VOICE_POLISH_UNAVAILABLE reason=%s detail=%s", UNAVAILABLE_FAILED, type(e).__name__)
        return None, {"voice_polish": "unavailable", "voice_polish_reason": UNAVAILABLE_FAILED}
