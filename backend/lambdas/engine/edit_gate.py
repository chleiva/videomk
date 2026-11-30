"""The editor's side of edit pricing and the total-length rule (R264, docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md section 3).

`facts()` compares the plan being published with the plan the video was LAST PUBLISHED AND PAID FOR as (pure, no I/O) and says what must be made again:
    scenes_remade  existing scenes whose words, picture, hold or pick changed (they are rendered again)
    scenes_voice   existing scenes whose voice or speaker alone changed (speech again, no new render)
    scenes_added   new scenes (they pay through the seconds they add, `added_s`)
    look_all       the look of the WHOLE video changed (theme, mood, subtitles): every picture is rendered again (the chunk hash of engine/timeline.py includes them)
    added_s        seconds this edit ADDS beyond the video as last paid (the engine's speech estimate: engine/length.estimate_total, the same estimator on both sides), never negative
Free changes make nothing again and leave every number 0: title, description, chapter names, reorder (only the seams re-render), delete, sound effects and music.
`call()` asks the launcher function (`EDIT_PRICING_FN`, a direct invoke of an `edit_op` event: common/edit_pricing.py) and returns its answer, or None when the stack has no such function or the call failed:
the editor then does what it did before R264 (a free edit with no length rule): fail open, logged, never a blocked edit because a helper was down.
"""
import json
import logging
import os
from typing import Any, Dict, List, Optional

from . import format_options, length, plan as plan_mod

logger = logging.getLogger()

LOOK_KEYS = ("theme", "mood", "captions")


def _content_sig(beat: Dict[str, Any]) -> str:
    return json.dumps([beat.get("narration"), bool(beat.get("silent")), beat.get("hold"), beat.get("scene"), beat.get("pick")], sort_keys=True, default=str)


def _look_sig(plan: Dict[str, Any]) -> str:
    return json.dumps([plan.get("theme"), plan.get("mood"), bool(plan.get("captions", True))], default=str)


def facts(base_plan: Dict[str, Any], new_plan: Dict[str, Any], original_plan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What this edit makes again, against the plan last published (and paid for)."""
    base = {b["id"]: b for b in base_plan.get("beats") or [] if isinstance(b, dict) and "id" in b}
    new_beats: List[Dict[str, Any]] = [b for b in new_plan.get("beats") or [] if isinstance(b, dict) and "id" in b]
    remade = voice = added = 0
    for b in new_beats:
        old = base.get(b["id"])
        if old is None:
            added += 1
        elif _content_sig(old) != _content_sig(b):
            remade += 1
        elif plan_mod.tts_hash(base_plan, old) != plan_mod.tts_hash(new_plan, b):
            voice += 1
    base_s = length.estimate_total(base_plan)
    now_s = length.estimate_total(new_plan)
    orig_s = length.estimate_total(original_plan) if original_plan else base_s
    frame = format_options.frame_of(new_plan)
    return {"scenes_remade": remade, "scenes_voice": voice, "scenes_added": added, "scenes_total": len(new_beats), "look_all": _look_sig(base_plan) != _look_sig(new_plan),
            "added_s": round(max(0.0, now_s - base_s), 2), "now_s": round(now_s, 2), "published_s": round(base_s, 2), "original_s": round(orig_s, 2), "resolution": str(frame.get("resolution") or "1080p")}


def beat_words(beat: Dict[str, Any]) -> int:
    return len(str(beat.get("narration") or "").split())


def call(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Invoke the launcher with an `edit_op` event; the parsed answer, or None (no function configured, a failed call, an answer that is not an object)."""
    name = os.environ.get("EDIT_PRICING_FN", "")
    if not name:
        return None
    try:
        import boto3
        out = boto3.client("lambda").invoke(FunctionName=name, InvocationType="RequestResponse", Payload=json.dumps(payload, default=str).encode("utf-8"))
        if out.get("FunctionError"):
            logger.warning("EDIT_OP_FUNCTION_ERROR op=%s", payload.get("edit_op"))
            return None
        data = json.loads(out["Payload"].read() or b"null")
        return data if isinstance(data, dict) and data.get("error") != "unavailable" else None
    except Exception:   # noqa: BLE001
        logger.exception("EDIT_OP_CALL_FAILED op=%s", payload.get("edit_op"))
        return None


def context_event(event: Dict[str, Any]) -> Dict[str, Any]:
    """The little of the request the wallet needs to judge a Free account's spend (who is asking, from which kind of app): the authorizer claims and the platform header; nothing else of the request is forwarded."""
    headers = {str(k).lower(): v for k, v in ((event or {}).get("headers") or {}).items()}
    rc = (event or {}).get("requestContext") or {}
    return {"headers": {k: headers[k] for k in ("x-platform",) if k in headers}, "requestContext": {"authorizer": rc.get("authorizer") or {}, "identity": {"sourceIp": (rc.get("identity") or {}).get("sourceIp", "")}}}
