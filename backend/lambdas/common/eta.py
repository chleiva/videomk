"""How long a video takes: a deterministic estimate by length and resolution, from measured wall times (docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md section 4).

The apps used to work the "minutes left" out on the phone from one fixed formula that knew neither the resolution nor the look and never went past its own end: a 12-minute 4K video showed
"About 8 min left" for 42 minutes. The server now says how long it expects, honestly:

  eta_seconds_p50 / eta_seconds_p90   the whole run, from the moment it started: half of such videos are ready by the first, nine in ten by the second
  eta_seconds                         what is left at the median (never under 60 s while it runs); null once the run is past its p90 (then `eta_overrun` is true: say "taking longer than usual", never a made-up number)
  eta_long                            true when the median is 10 minutes or more: the app says so at creation and lets the person leave
  eta_note                            that sentence, in the app's language (en, es)

Measured on QA, 29 Nov 2026, Step Functions wall time of 315 completed videos (plan to file), by minutes asked and resolution:
  <= 1 min   720p/1080p p50 203 s p90 305 s   4K p50 254 s p90 392 s      2 to 3 min  720p/1080p p50 237 s p90 340 s   4K p50 230 s p90 513 s (one 3-minute 4K whiteboard: 791 s)
  4 to 6 min 720p/1080p p50 243 s p90 343 s                          7 to 13 min 1080p p50 350 s p90 419 s (before the decoupled watermark)
  A 12-minute 4K cartoon: 170 render chunks (21,630 frames, 230 s each at p50, 32 at a time) = 24 minutes of rendering alone.
The model: a fixed part by length (planning, voices, pictures, the stitch) + for 4K the render waves (4K chunks are 6 s of picture at most, 32 run at a time) + the watermark pass of a long video.
Pure functions, no I/O, no model call.
"""
import math
import time
from typing import Any, Dict, Optional, Tuple

BASE_S = 190.0               # planning, voices, pictures, the stitch of a short video (fit of the 1080p medians: 203 s at 1 min, 230 at 3, 257 at 5, 352 at 12)
PER_MIN_S = 13.5             # ... and what each minute of video adds to them
CHUNKS_PER_MIN_4K = 14.2     # 4K render chunks per minute of picture (170 chunks for 12 minutes: chunk_plan with 6 s and 180 frames)
CONCURRENCY = 32             # render chunks that run at once (renderConcurrency)
CHUNK_S_4K = {"cartoon": 230.0, "real": 150.0, "whiteboard": 100.0}   # median seconds of one 4K chunk by look (QA 29 Nov: cartoon 133-330 s, median 230)
CHUNK_S_4K_DEFAULT = 150.0
FINAL_FIXED_S, FINAL_PER_MIN_S = 30.0, 3.0   # a long video's watermark pass and concatenation, per-segment and in parallel (engine/segment_mark.py)
WORK_LONG = 100.0            # seconds of picture x (pixels / 1080p) from which the watermark pass is cut per segment (segment_mark.FANOUT_WORK)
P90_SHORT, P90_LONG = 1.4, 1.3
LONG_FROM_S = 600            # the median from which a video is "long"
MIN_LEFT_S = 60


def is_4k(resolution: Any) -> bool:
    return str(resolution or "").lower() in ("2160p", "4k", "uhd")


def estimate(minutes: Any, resolution: Any = "1080p", look: Any = None, watermark: bool = True) -> Tuple[int, int]:
    """(p50, p90) seconds of the whole run for a video of `minutes` at `resolution` (look: 'cartoon' | 'real' | 'whiteboard' | None)."""
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        m = 1.0
    m = min(15.0, max(0.25, m))
    p50 = BASE_S + PER_MIN_S * m
    px = 4.0 if is_4k(resolution) else 1.0
    if px > 1:
        chunks = CHUNKS_PER_MIN_4K * m
        p50 += math.ceil(chunks / CONCURRENCY) * CHUNK_S_4K.get(str(look or ""), CHUNK_S_4K_DEFAULT)
    if watermark and m * 60.0 * px >= WORK_LONG:
        p50 += FINAL_FIXED_S + FINAL_PER_MIN_S * m
    p90 = p50 * (P90_LONG if p50 >= LONG_FROM_S else P90_SHORT)
    return int(round(p50)), int(round(p90))


NOTE = {
    "en": "This is a long video: about {lo} to {hi} minutes. You can leave: we will tell you when it is ready.",
    "es": "Este es un video largo: tardará entre {lo} y {hi} minutos. Puedes salir: te avisaremos cuando esté listo.",
}


def minutes_range(p50: int, p90: int) -> Tuple[int, int]:
    """The range shown to a person, in whole minutes rounded to 5: the median to the nearest 5, the p90 up to the next 5 (never promise less than the p90)."""
    lo = max(5, int(p50 / 300.0 + 0.5) * 5)
    hi = max(lo + 5, int(-(-p90 // 60) + 4) // 5 * 5)
    return lo, hi


def note(p50: int, p90: int, locale: Optional[str] = None) -> str:
    lo, hi = minutes_range(p50, p90)
    return (NOTE.get(str(locale or "en")[:2]) or NOTE["en"]).format(lo=lo, hi=hi)


def _opts(item: Dict[str, Any]) -> Dict[str, Any]:
    import json
    try:
        o = json.loads(item.get("request_json") or "{}").get("options") or {}
        return o if isinstance(o, dict) else {}
    except (ValueError, AttributeError):
        return {}


def _started(item: Dict[str, Any]) -> Optional[float]:
    from datetime import datetime
    raw = item.get("created_at")
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp() if raw else None
    except ValueError:
        return None


def fields(item: Dict[str, Any], locale: Optional[str] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """What a video that is being made adds to its card: the numbers above. {} for a finished, failed or cancelled one, and for one whose request does not say how long it is."""
    if str(item.get("status") or "") not in ("STARTED_PROCESSING", "PLOT_CREATION", "ASSETS_CREATION", "RENDERING"):
        return {}
    o = _opts(item)
    if not isinstance(o.get("target_minutes"), (int, float)) or isinstance(o.get("target_minutes"), bool):
        return {}
    wm = o.get("watermark")
    p50, p90 = estimate(o["target_minutes"], o.get("resolution") or "1080p", o.get("look"), watermark=not (isinstance(wm, dict) and wm.get("mode") == "none"))
    out: Dict[str, Any] = {"eta_seconds_p50": p50, "eta_seconds_p90": p90}
    t0 = _started(item)
    if t0 is not None:
        elapsed = max(0.0, (time.time() if now is None else now) - t0)
        if elapsed >= p90:
            out.update({"eta_seconds": None, "eta_overrun": True})
        else:
            out["eta_seconds"] = int(max(MIN_LEFT_S, (p50 if elapsed < p50 else p90) - elapsed))
    if p50 >= LONG_FROM_S:
        out.update({"eta_long": True, "eta_note": note(p50, p90, locale)})
    return out
