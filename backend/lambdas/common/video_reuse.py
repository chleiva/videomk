"""W3.2 (docs/MAKE_ANOTHER.md): what "the same video in another shape or language" may be offered for a finished video, and its price. Pure, no I/O.

Price (owner rule R358: real cost, P90 with repair rounds, at the typical margin: one reference credit of the x10 ledger covers USD 0.015 of real cost):
    credits = ceil( (fixed + started minutes x (render rate + language rate when the language changes)) x credit_scale / 10 )
    started minutes = of the first video's measured length; for a new language of 1.25 x that length (a translation is up to 1.2 x longer when spoken: measured)
Measured on QA (docs/MAKE_ANOTHER.md section 3; 28 Nov to 4 Dec 2026, completed videos that can be reused: not cartoon, not recording-led):
    render, 1080p   P90 USD 0.0290 per started minute (n 91)    + pictures found again (expired stock clips) P90 0.0056   = 0.0346 -> 2.4 reference credits a minute
    render, 4K      P90 USD 0.3442 per started minute (n 14)    + 0.0056                                                   = 0.3498 -> 23.4
    language        speech P90 USD 0.0212 per started minute (n 291) + translation 0.0150 a minute measured (3 real calls), x2 for the one repair call = 0.0300 -> 0.0512 -> 3.5
    fixed           USD 0.02 per video (what the row does not track: the plan, beat, timeline and finalize steps, the copies; margin_report.ALLOWANCE) + the safety check of the
                    translated words P90 USD 0.00043 -> 1.4
Every number is a runtime knob of the plans config (`plans.KNOBS`, `reuse_*`): the margin report's `reuse` line says when the measured P90 needs a new number.
"""
import math
from typing import Any, Dict, List, Optional, Sequence

KNOB = "video_reuse_on"
USD_PER_REFERENCE_CREDIT = 0.015   # R358: USD 0.15 of real cost per credit at the typical margin (Max monthly), on the x10 ledger
REFERENCE_SCALE = 10
LANGUAGE_STRETCH = 1.25            # the spoken length of a translation, at most (measured 0.96 to 1.19 x the source's characters)
MAX_SECONDS = 720.0                # the longest video the product makes
DEFAULTS = {"reuse_render_units_per_minute": 2.4, "reuse_render_4k_units_per_minute": 23.4, "reuse_language_units_per_minute": 3.5, "reuse_fixed_units": 1.4}
MEASURED = {"render_hd_p90": 0.0290, "render_4k_p90": 0.3442, "pictures_p90": 0.0056, "speech_p90": 0.0212, "translation_per_min": 0.0150, "translation_repair_factor": 2.0,
            "fixed_usd": 0.02, "safety_p90": 0.00043, "n_render_hd": 91, "n_render_4k": 14, "n_speech": 291, "n_translation_calls": 3}
DONE = ("COMPLETE", "COMPLETED")
# Why a video cannot be reused (stable keys; the apps show the plain shortcut instead, never a reason code)
REASONS = ("off", "not_finished", "recording", "plan_too_old", "expired", "characters", "several_languages", "chosen_background", "same_shape", "shape_not_ready",
           "same_language", "language_not_ready", "own_script", "slides", "too_long", "board_layout", "made_from_another")


def enabled(cfg: Optional[Dict[str, Any]]) -> bool:
    return bool((cfg or {}).get(KNOB) is True)


def _f(cfg: Optional[Dict[str, Any]], name: str) -> float:
    try:
        v = float((cfg or {}).get(name, DEFAULTS[name]))
        return v if v > 0 else DEFAULTS[name]
    except (TypeError, ValueError):
        return DEFAULTS[name]


def started_minutes(seconds: float) -> int:
    return max(1, int(math.ceil(max(0.0, float(seconds)) / 60.0 - 1e-9)))


def is_4k(resolution: Any) -> bool:
    return str(resolution or "").lower() in ("2160p", "4k")


def price(kind: str, seconds: float, resolution: Any = None, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{credits, units, minutes, lines: [{key, quantity, unit, rate, credits}], usd_cover} for a reuse of `kind` ("shape" | "language") of a video of `seconds`."""
    if kind not in ("shape", "language"):
        raise ValueError("kind")
    scale = max(1, int((cfg or {}).get("credit_scale", 1) or 1))
    factor = scale / float(REFERENCE_SCALE)
    secs = float(seconds) * (LANGUAGE_STRETCH if kind == "language" else 1.0)
    minutes = started_minutes(secs)
    render = _f(cfg, "reuse_render_4k_units_per_minute" if is_4k(resolution) else "reuse_render_units_per_minute")
    lang = _f(cfg, "reuse_language_units_per_minute") if kind == "language" else 0.0
    fixed = _f(cfg, "reuse_fixed_units")
    lines = [{"key": "reuse_render", "label_key": "credits.line.reuse_render", "quantity": minutes, "unit": "minute", "rate": round(render * factor, 4), "credits": round(minutes * render * factor, 4)}]
    if lang:
        lines.append({"key": "reuse_language", "label_key": "credits.line.reuse_language", "quantity": minutes, "unit": "minute", "rate": round(lang * factor, 4), "credits": round(minutes * lang * factor, 4)})
    lines.append({"key": "reuse_fixed", "label_key": "credits.line.reuse_fixed", "quantity": 1, "unit": "video", "rate": round(fixed * factor, 4), "credits": round(fixed * factor, 4)})
    units = fixed + minutes * (render + lang)
    credits = max(1, int(math.ceil(units * factor - 1e-9)))
    return {"credits": credits, "units": round(units, 4), "minutes": minutes, "lines": lines, "scale": scale, "usd_cover": round(units * USD_PER_REFERENCE_CREDIT, 4)}


def row_blockers(item: Dict[str, Any]) -> List[str]:
    """What the video row alone says against a reuse ([] = look at the plan)."""
    out: List[str] = []
    if str(item.get("status") or "").upper() not in DONE or not item.get("video_uri"):
        out.append("not_finished")
    if not item.get("plan_key"):
        out.append("plan_too_old")
    route = item.get("edit_route")
    if route and "recording" in str(route):
        out.append("recording")
    look = item.get("look") if isinstance(item.get("look"), dict) else {}
    if (look or {}).get("applied") == "cartoon":
        out.append("characters")
    return out


def seconds_of(item: Dict[str, Any], plan: Optional[Dict[str, Any]] = None) -> float:
    """The first video's measured length: the row's `duration_s`, else the sum of its scenes' narration."""
    try:
        d = float(item.get("duration_s") or 0)
    except (TypeError, ValueError):
        d = 0.0
    if d > 0:
        return d
    return round(sum(float(((b or {}).get("media") or {}).get("duration") or 0) for b in (plan or {}).get("beats") or []), 1)


def offer(item: Dict[str, Any], plan: Optional[Dict[str, Any]], *, cfg: Optional[Dict[str, Any]], aspects: Sequence[str], languages: Sequence[str],
          labels: Dict[str, str], aspect_labels: Dict[str, str]) -> Dict[str, Any]:
    """{"shape": {...}, "language": {...}, "seconds", "resolution"}; each part is {"available": true, credits, from, options [{id, label}], minutes} or {"available": false, "reason"}."""
    from engine import reuse

    out: Dict[str, Any] = {}
    base = row_blockers(item)
    if plan is None and not base:
        base = ["expired"]
    seconds = seconds_of(item, plan)
    fr = (plan or {}).get("frame") or {}
    resolution = fr.get("resolution") or item.get("resolution") or "1080p"
    out.update({"seconds": seconds, "resolution": resolution})
    # shape
    if base:
        out["shape"] = {"available": False, "reason": base[0]}
        out["language"] = {"available": False, "reason": base[0]}
        return out
    cur = fr.get("aspect") or "16:9"
    ok = [a for a in aspects if a != cur and not reuse.shape_blockers(plan, a)]
    if ok:
        p = price("shape", seconds, resolution, cfg)
        out["shape"] = {"available": True, "credits": p["credits"], "from": cur, "options": [{"id": a, "label": aspect_labels.get(a, a)} for a in ok], "minutes": p["minutes"]}
    else:
        why = reuse.shape_blockers(plan, "9:16" if cur != "9:16" else "16:9")
        out["shape"] = {"available": False, "reason": (why or ["same_shape"])[0]}
    src_lang = str(plan.get("language") or "en")[:2]
    if seconds * LANGUAGE_STRETCH > MAX_SECONDS:
        out["language"] = {"available": False, "reason": "too_long"}
        return out
    langs = [code for code in languages if code != src_lang and not reuse.language_blockers(plan, code)]
    if langs:
        p = price("language", seconds, resolution, cfg)
        out["language"] = {"available": True, "credits": p["credits"], "from": src_lang, "options": [{"id": c, "label": labels.get(c, c)} for c in langs], "minutes": p["minutes"]}
    else:
        why = reuse.language_blockers(plan, "es" if src_lang != "es" else "en")
        out["language"] = {"available": False, "reason": (why or ["same_language"])[0]}
    return out


DRAFT_KEEP = ("target_minutes", "aspect", "platform", "resolution", "language", "captions", "theme", "music", "voice", "music_mood", "music_track", "own_media_only", "transitions", "thumbnail",
              "look", "style", "cast", "extras", "presenter")


def new_request(src_req: Optional[Dict[str, Any]], kind: str, to: str, *, src_id: str, plan_key: str, src_date: str, seconds: float, resolution: Any) -> Dict[str, Any]:
    """The stored request of the new video (what "Try again" repeats and what Create's draft shows): the first video's choices, the one that changed, and `reuse`."""
    opts = {k: v for k, v in ((src_req or {}).get("options") or {}).items() if k in DRAFT_KEEP and v is not None}
    if kind == "shape":
        opts["aspect"] = to
    else:
        opts["language"] = to
        opts.pop("voice", None)   # a voice of the first language: the plan step takes the nearest voice of the new one
    opts["target_minutes"] = round(max(0.25, float(seconds) / 60.0), 2)
    if resolution:
        opts["resolution"] = resolution
    opts["reuse"] = {"from": src_id, "kind": kind, ("aspect" if kind == "shape" else "language"): to, "plan_key": plan_key, "src_date": src_date[:10],
                     "seconds": round(max(0.0, float(seconds or 0)), 1)}   # the first video's measured length (the plan step keeps it with the asked one: docs/MAKE_ANOTHER.md)
    return {"options": opts, "library_media": []}
