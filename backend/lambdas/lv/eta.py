"""How long a long-video job takes, said honestly (the pattern of common/eta.py: a deterministic estimate by length and resolution, p50 and p90, a note when it is long, "taking longer than usual" past the p90, never a made-up number).

The job is a pipeline of waves: probe, then ALL chunks at once (scene pass and speech to text in parallel, up to CHUNK_CONCURRENCY at a time), merge, the timeline model call per window (a few windows at once), the selection call, then
(if a cut is asked) the cut segments in parallel and the join. The time is therefore not proportional to the length: a 12-minute video and a 2-hour video differ by waves, not by 10x.
Constants are ESTIMATES (label E): first from the slice-1 and slice-2 measurements, then FITTED to the one live job of slice 3 (151 s wall for 12.15 minutes against 374 s predicted by the first guess; docs/LONG_VIDEO_SUMMARIZATION_SLICE3_2026-11-29.md):
  Transcribe batch wall time   about STT_BASE_S + STT_PER_MIN_S per audio minute of the chunk (M: 53 s for 4.97 minutes single language and 153 s for 68 s multi-language in slices 1 and 2, but only about 75 s for a 10-minute chunk in the live job of slice 3: the latency is a queue, not the length)
  scene pass                   60 / scene_x seconds per source minute of the chunk (M, lv.pricing.VIDEO_CLASSES), runs while Transcribe runs
  timeline                     TIMELINE_S per window (M: 40 to 90 s), windows run WINDOW_CONCURRENCY at a time
  selection                    SELECT_S
  render                       RENDER_S_PER_OUT_MIN per output minute spread over the segments + JOIN_S
Pure functions, no I/O.
"""
import math
import time
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from lv import media, pricing

CHUNK_CONCURRENCY = 13      # R213: a Max-plan video (123.6 min) is 13 chunks, all run at once (it was 10: the last 2 waited for a second wave, about 75 s). Same number as the Map in lv_stack.py (test_lv_stack_cdk.py pins both)
WINDOW_CONCURRENCY = 4
VIDEO_CONCURRENCY = 4       # R230: videos of one job that run side by side (lv_stack.py has the same number); a job with more videos runs them in waves
FIXED_S = 20.0              # probe, merge, reduce, result, state machine overhead
STT_BASE_S = 30.0           # fitted on the first live job (12.15 minutes, 2 chunks, mixed languages: Transcribe 600 s of audio about 75 s, 131 s of audio about 25 s); one data point: re-fit with more
STT_PER_MIN_S = 4.5
TIMELINE_S = 35.0           # live: about 30 s for a 12-minute window (a 30-minute window writes 2.5x the tokens: keep the margin)
SELECT_S = 15.0
RENDER_S_PER_OUT_MIN = 20.0
JOIN_S = 15.0
P90_FACTOR = 1.5
LONG_FROM_S = 600           # a median of 10 minutes or more is "long": the app says so at creation and lets the person leave
MIN_LEFT_S = 60
ACTIVE = ("queued", "running")


def estimate(minutes: float, cls: str = "1080p_h264", has_audio: bool = True, render_output_min: float = 0.0) -> Tuple[int, int]:
    """(p50, p90) seconds of the whole job for ONE video of `minutes` (a job with several videos runs them side by side: use the longest)."""
    secs = max(1.0, float(minutes) * 60.0)
    chunks = media.chunk_plan(secs)
    waves = math.ceil(len(chunks) / CHUNK_CONCURRENCY)
    slowest = max((b - a) for a, b in chunks)
    scene_s = slowest / 60.0 * 60.0 / pricing.VIDEO_CLASSES[cls]["scene_x"] + 10.0
    stt_s = (STT_BASE_S + STT_PER_MIN_S * slowest / 60.0) if has_audio else 0.0
    per_chunk = max(scene_s, stt_s)
    windows = len(media.window_plan(secs))
    p50 = FIXED_S + waves * per_chunk + math.ceil(windows / WINDOW_CONCURRENCY) * TIMELINE_S + SELECT_S
    if render_output_min > 0:
        p50 += RENDER_S_PER_OUT_MIN * render_output_min + JOIN_S
    return int(round(p50)), int(round(p50 * P90_FACTOR))


def job(estimates) -> Optional[Tuple[int, int]]:
    """(p50, p90) seconds of a job from the (p50, p90) of each of its videos: the videos run VIDEO_CONCURRENCY at a time, so the longest ones go first and each wave takes as long as its slowest video
    (up to 4 videos: the slowest one, as before). None for no videos."""
    ests = sorted(((int(a), int(b)) for a, b in estimates), key=lambda e: -e[0])
    if not ests:
        return None
    waves = [ests[i:i + VIDEO_CONCURRENCY] for i in range(0, len(ests), VIDEO_CONCURRENCY)]
    return sum(max(e[0] for e in w) for w in waves), sum(max(e[1] for e in w) for w in waves)


NOTE = {
    "en": "This is a long video: about {lo} to {hi} minutes. You can leave: we will tell you when it is ready.",
    "es": "Este es un video largo: tardará entre {lo} y {hi} minutos. Puedes salir: te avisaremos cuando esté listo.",
    "ko": "긴 동영상이에요. 약 {lo}~{hi}분 걸려요. 나가셔도 괜찮아요. 준비되면 알려 드릴게요.",   # ko, ja (4 Dec 2026): machine-translated, not yet reviewed
    "ja": "長い動画です。約{lo}～{hi}分かかります。この画面を離れても大丈夫です。完成したらお知らせします。",
}
SHORT_NOTE = {
    "en": "This takes about {lo} to {hi} minutes.",
    "es": "Esto tarda entre {lo} y {hi} minutos.",
    "ko": "약 {lo}~{hi}분 걸려요.",
    "ja": "約{lo}～{hi}分かかります。",
}


def minutes_range(p50: int, p90: int) -> Tuple[int, int]:
    """Whole minutes for a person: the median rounded to the nearest minute (at least 2), the p90 rounded UP (never promise less than the p90), at least 2 more than the low end."""
    lo = max(2, int(p50 / 60.0 + 0.5))
    hi = max(lo + 2, int(-(-p90 // 60)))
    return lo, hi


def minutes_pair(p50: int, p90: int) -> Dict[str, float]:
    """R227 (G7): the same two numbers in minutes with one decimal, for a client that draws its own sentence or bar: {"p50": 6.2, "p90": 9.4}."""
    return {"p50": round(p50 / 60.0, 1), "p90": round(p90 / 60.0, 1)}


def note(p50: int, p90: int, locale: Optional[str] = None) -> str:
    lo, hi = minutes_range(p50, p90)
    table = NOTE if p50 >= LONG_FROM_S else SHORT_NOTE
    return (table.get(str(locale or "en")[:2]) or table["en"]).format(lo=lo, hi=hi)


def _started(item: Dict[str, Any]) -> Optional[float]:
    raw = item.get("created_at")
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp() if raw else None
    except ValueError:
        return None


def job_estimate(item: Dict[str, Any]) -> Optional[Tuple[int, int]]:
    """The estimate of a job row: the slowest of its videos (they run side by side)."""
    best: Optional[Tuple[int, int]] = None
    for v in (item.get("videos") or []):
        try:
            e = estimate(float(v["minutes"]), v.get("cls") or "1080p_h264", bool(v.get("has_audio", True)), float(item.get("render_output_min") or 0.0))
        except (KeyError, TypeError, ValueError):
            continue
        best = e if best is None or e[0] > best[0] else best
    return best


def fields(item: Dict[str, Any], locale: Optional[str] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """What a job that is being made adds to its answer: eta_seconds_p50 / eta_seconds_p90 (the whole run from its start), eta_seconds (what is left at the median, never under 60 s; None once past the p90, then `eta_overrun` is
    true: say "taking longer than usual"), eta_long (the median is 10 minutes or more) and eta_note (the sentence, in the app's language). {} for a job that is not running."""
    if str(item.get("state") or "") not in ACTIVE:
        return {}
    e = job_estimate(item)
    if e is None:
        return {}
    p50, p90 = e
    out: Dict[str, Any] = {"eta_seconds_p50": p50, "eta_seconds_p90": p90, "eta_minutes": minutes_pair(p50, p90), "eta_note": note(p50, p90, locale)}
    t0 = _started(item)
    if t0 is not None:
        elapsed = max(0.0, (time.time() if now is None else now) - t0)
        if elapsed >= p90:
            out.update({"eta_seconds": None, "eta_overrun": True})
        else:
            out["eta_seconds"] = int(max(MIN_LEFT_S, (p50 if elapsed < p50 else p90) - elapsed))
    if p50 >= LONG_FROM_S:
        out["eta_long"] = True
    return out
