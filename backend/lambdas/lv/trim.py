"""The optional trim of a long video (R227, owner requirement R226, G1 of docs/LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md): `videos[i].trim = {start_s, end_s}`, any length, replacing the old 5-second picker.

Rules (pure functions, no AWS):
  * 0 <= start_s < end_s <= the source duration; an end past the duration by at most END_TOLERANCE_S is clamped to it (the app's own idea of the length differs by a fraction of a second from ffprobe's); anything else, a
    start at or past the end, an inverted or zero range, a negative start, a non-number, is `BadTrim` (the API answers 400 `bad_trim`);
  * the trimmed length is at least min(MIN_TRIM_S, source duration): five seconds, except that a source shorter than that may be taken whole;
  * a trim that covers the whole source (start within WHOLE_EPS_S of 0 and end within it of the duration) is the same as no trim and is stored as none (so it shares everything with an untrimmed job);
  * price and plan limit follow the TRIMMED length (the callers pass `trimmed_minutes`), only the range is processed, and EVERY time stays in SOURCE seconds: chunk windows start at start_s, the cut list and the
    result's moments lie inside [start_s, end_s], render segments read the source at source time.
"""
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import lv_plan

MIN_TRIM_S = lv_plan.MIN_TRIM_SECONDS
END_TOLERANCE_S = 2.0
WHOLE_EPS_S = 0.05


class BadTrim(ValueError):
    pass


def _num(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        raise BadTrim("not a number")
    return float(v)


def parse(raw: Any, duration_s: float) -> Optional[Dict[str, float]]:
    """The validated trim `{start_s, end_s}` (milliseconds) of a request value, or None for 'no trim' (absent, null, or the whole source). Raises BadTrim."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or "start_s" not in raw or "end_s" not in raw:
        raise BadTrim("trim must be {start_s, end_s}")
    dur = float(duration_s)
    a, b = _num(raw["start_s"]), _num(raw["end_s"])
    if a < 0 or b <= a:
        raise BadTrim("empty, inverted or negative range")
    if a >= dur - 1e-6:
        raise BadTrim("starts at or after the end of the video")
    if b > dur:
        if b > dur + END_TOLERANCE_S:
            raise BadTrim("ends after the end of the video")
        b = dur
    a, b = round(a, 3), round(min(b, dur), 3)
    if b - a < min(MIN_TRIM_S, dur) - 1e-6:
        raise BadTrim("shorter than the minimum")
    if a <= WHOLE_EPS_S and b >= dur - WHOLE_EPS_S:
        return None
    return {"start_s": a, "end_s": b}


def span(duration_s: float, trim: Optional[Dict[str, Any]] = None) -> Tuple[float, float]:
    """(start, end) in source seconds of what is processed."""
    if trim:
        return float(trim["start_s"]), min(float(trim["end_s"]), float(duration_s))
    return 0.0, float(duration_s)


def span_of_facts(facts: Dict[str, Any]) -> Tuple[float, float]:
    """The range of a job's stored facts (an older job, from before trims, has none: the whole source)."""
    return span(float(facts["duration_s"]), facts.get("trim"))


def trimmed_minutes(duration_s: float, trim: Optional[Dict[str, Any]] = None) -> float:
    a, b = span(duration_s, trim)
    return (b - a) / 60.0


def public(trim: Optional[Dict[str, Any]], duration_s: Optional[float] = None) -> Optional[Dict[str, float]]:
    """What the API shows of a trim: start_s, end_s and the trimmed length."""
    if not trim:
        return None
    a, b = float(trim["start_s"]), float(trim["end_s"])
    return {"start_s": round(a, 3), "end_s": round(b, 3), "duration_s": round(b - a, 3)}


def clamp_segments(segs: Sequence[Dict[str, Any]], a: float, b: float, keys: Tuple[str, str] = ("start_s", "end_s")) -> List[Dict[str, Any]]:
    """Defence in depth: any segment moved inside [a, b]; one that ends up empty is dropped. validate_selection and build_cut_list already keep to the range; this is the last guard before the render."""
    lo, hi = keys
    out: List[Dict[str, Any]] = []
    for s in segs:
        x, y = max(a, float(s[lo])), min(b, float(s[hi]))
        if y - x > 1e-6:
            out.append({**s, lo: max(a, round(x, 3)), hi: min(b, round(y, 3))})   # rounding to a millisecond never takes a value out of the range
    return out
