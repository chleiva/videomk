"""The `lv` stack's side of the credits contract (common/lv_credits.py is the main stack's side): ONE direct invoke of the main stack's launcher function per operation.

Mode `launcher` (default, and the only one allowed in prod): the three operations below go to the function named by LAUNCHER_FUNCTION. Mode `off` (QA only, `-c lvCreditsOff=1` on the stack, refused for prod at synth):
nothing is reserved or refunded and the quote uses the Pro plan's limits; it exists so the endpoints and the pipeline can be exercised on QA before the main stack's launcher carries the operations.
A launcher that does not know the operations (an older deploy) answers like an API request would (a dict with `statusCode`): that is reported as `CreditsUnavailable`, nothing is charged and no job starts.
"""
import json
import logging
import os
from typing import Any, Dict, List, Optional

from lv import pricing

logger = logging.getLogger()


class CreditsUnavailable(Exception):
    pass


def mode() -> str:
    return "off" if os.environ.get("LV_CREDITS", "launcher") == "off" else "launcher"


def _invoke(payload: Dict[str, Any], client: Any = None) -> Dict[str, Any]:
    name = os.environ.get("LAUNCHER_FUNCTION", "")
    if not name:
        raise CreditsUnavailable("LAUNCHER_FUNCTION is not set")
    if client is None:
        import boto3
        client = boto3.client("lambda")
    r = client.invoke(FunctionName=name, InvocationType="RequestResponse", Payload=json.dumps(payload).encode("utf-8"))
    body = r["Payload"].read().decode("utf-8") if hasattr(r.get("Payload"), "read") else str(r.get("Payload"))
    if r.get("FunctionError"):
        raise CreditsUnavailable("launcher error: " + body[:200])
    try:
        out = json.loads(body)
    except ValueError:
        raise CreditsUnavailable("launcher answered with something that is not JSON")
    if not isinstance(out, dict) or "ok" not in out:   # an old launcher: it read the event as an API request
        raise CreditsUnavailable("the launcher does not know the long-video operations yet")
    return out


def quote_check(user_id: str, videos: List[Dict[str, Any]], tz: Any = None, client: Any = None) -> Dict[str, Any]:
    if mode() == "off":
        q = pricing.quote(videos, plan="pro")
        return {"ok": True, "plan": "pro", "quote": q, "balance": None, "unlimited": True, "enough_credits": True, "credit_mode": "off"}
    return _invoke({"op": "lv_quote_check", "user_id": user_id, "videos": videos, **({"tz": tz} if tz else {})}, client)


def reserve(user_id: str, job_id: str, videos: List[Dict[str, Any]], ctx: Any = None, tz: Any = None, client: Any = None) -> Dict[str, Any]:
    if mode() == "off":
        q = pricing.quote(videos, plan="pro")
        issues = [i for r in q["videos"] for i in r["issues"]]
        if issues:
            return {"ok": False, "code": "plan_limit", "plan": "pro", "max_minutes": pricing.PLAN_MAX_VIDEO_MIN["pro"], "max_minutes_allowed": q["max_video_minutes_allowed"], "issues": issues}
        return {"ok": True, "credits": q["credits"], "per_video": {v["video_id"]: r["credits"] for v, r in zip(videos, q["videos"])}, "plan": "pro", "unlimited": True, "credit_mode": "off"}
    return _invoke({"op": "lv_reserve", "user_id": user_id, "job_id": job_id, "videos": videos, **({"ctx": ctx} if ctx else {}), **({"tz": tz} if tz else {})}, client)


def plan_info(user_id: str, client: Any = None) -> Optional[Dict[str, Any]]:
    """R222: {plan, unlimited, enabled, daily_jobs, requires_plan, max_minutes} of the person's plan for long videos (the launcher's `lv_plan` operation reads the runtime plans config), or None when it cannot be known (an older
    launcher that does not know the operation, or the launcher is unreachable). A caller that gets None keeps the old behaviour (enabled, the stack's own daily limit): the launcher's reserve enforces the switch anyway, so
    the switch can never be bypassed. Mode `off` (QA without credits): every plan allows it and the stack's own limit applies."""
    if mode() == "off":
        return {"plan": "pro", "unlimited": True, "enabled": True, "daily_jobs": None, "requires_plan": None, "max_minutes": pricing.PLAN_MAX_VIDEO_MIN["pro"], "credit_mode": "off"}
    try:
        out = _invoke({"op": "lv_plan", "user_id": user_id}, client)
    except CreditsUnavailable:
        logger.warning("LV_PLAN_INFO_UNAVAILABLE (the stack's own daily limit applies; the reserve still enforces the plan switch)")
        return None
    return out if out.get("ok") else None


def settle(user_id: str, job_id: str, video_id: str, credits: int, reason: str, client: Any = None) -> Dict[str, Any]:
    if mode() == "off":
        return {"ok": True, "refunded": int(credits), "credit_mode": "off"}
    return _invoke({"op": "lv_settle", "user_id": user_id, "job_id": job_id, "video_id": video_id, "credits": int(credits), "reason": reason}, client)


def library_item(user_id: str, item_id: str, client: Any = None) -> Dict[str, Any]:
    """R237: the facts of ONE of the person's own My media videos, from the main stack (the media table lives there): {ok, key, bytes, duration_s, has_audio, width, height, codec} or {ok: false, code:
    library_item_not_found | library_item_not_video | library_item_not_ready [, retry_after_s]}. Needs the launcher (mode `off` has none: CreditsUnavailable). An older launcher is CreditsUnavailable too."""
    if mode() == "off":
        raise CreditsUnavailable("library videos need the launcher (credits mode off has none)")
    return _invoke({"op": "lv_library_item", "user_id": user_id, "item_id": item_id}, client)
