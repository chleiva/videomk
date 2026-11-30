import json
import logging
import os
import re
import time
from typing import Any, Dict

from common import failure_kinds, recovery, wallet
from common.photo_ids import MAX_PHOTOS
from ..db import get_video_item, update_status


def _error_summary(event: Dict[str, Any]) -> str:
    err = event.get("error")
    if isinstance(err, dict):
        return str(err.get("Error") or "")[:200]
    return ""


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    video_id = str(event.get("video_id", ""))
    if not video_id:
        return {"status": "FAILED", "video_id": ""}

    extra: Dict[str, Any] = {"failure_code": _error_summary(event) or "UNKNOWN", "failure_sig": failure_kinds.signature(event.get("error")), "failed_at": int(time.time())}   # R257: when it failed (the cool-down of a continue after the same error reads it); the signature lets a resume that fails the same way be told apart (common/failure_kinds.py)
    if event.get("failed_stage") in ("planning", "producing", "finishing"):   # where it stopped, for "Try again from where it stopped" (common/recovery.py)
        extra["failed_stage"] = event["failed_stage"]
    if event.get("failed_state"):
        extra["failed_state"] = str(event["failed_state"])[:40]
    updated = update_status(video_id, "FAILED", extra_attributes=extra)
    if updated:  # only refund when we actually moved the video to FAILED
        item = get_video_item(video_id)
        keep_uploads(item)
        try:
            wallet.refund_video(item)
        except Exception:
            logging.exception("credit refund failed")
    return {"status": "FAILED", "video_id": video_id}


def keep_uploads(item: Dict[str, Any]) -> int:
    """A failed video can be retried ("Try again" reuses it, lambdas/video_retry.py), but the person's uploads expire after 2 days. Keep the originals that are still there with the video
    (generation/v2/<video>/retry_uploads/), like its cleaned copies, until the video is deleted. Best effort, never stops the failure handling. Returns how many were kept."""
    bucket, user, video_id = os.environ.get("ASSETS_BUCKET", ""), str(item.get("user_id") or ""), str(item.get("video_id") or "")
    if not (bucket and user and video_id and item.get("request_json")):
        return 0
    try:
        media = json.loads(item["request_json"]).get("options", {}).get("media") or []
    except (ValueError, AttributeError):
        return 0
    import boto3
    from concurrent.futures import ThreadPoolExecutor
    s3 = boto3.client("s3")

    def one(mid: str) -> int:
        try:
            s3.copy_object(CopySource={"Bucket": bucket, "Key": f"uploads/{user}/{mid}.jpg"}, Bucket=bucket, Key=f"generation/v2/{video_id}/retry_uploads/{mid}.jpg",
                           ContentType="image/jpeg", MetadataDirective="REPLACE")
            return 1
        except Exception:   # noqa: BLE001 - already consumed by the engine (the cleaned copy is kept) or never there
            return 0

    with ThreadPoolExecutor(max_workers=16) as ex:
        return sum(ex.map(one, [str(m) for m in media[:MAX_PHOTOS]]))   # R230: was 200 (every photo of the request, at most the technical maximum)


_EXECUTION_NAME = re.compile(r"^([0-9a-fA-F-]{36})(?:-r(\d+))?(?:-x(\d+))?$")


def guard(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """EventBridge `Step Functions Execution Status Change` (FAILED, TIMED_OUT, ABORTED) of the generate workflow: an execution that ended WITHOUT going through MarkFailed (the
    45 or 60 minute limit, an operator's abort, a state that failed outside every Catch) leaves its video "being made" for ever with the credits taken. If the video is still being
    made and the ended execution is its CURRENT one, it is marked FAILED and refunded here, exactly as MarkFailed does (docs/VIDEO_RECOVERY_2026-11-29.md)."""
    detail = (event or {}).get("detail") or {}
    m = _EXECUTION_NAME.match(str(detail.get("name") or ""))
    if not m:
        return {"action": "ignored"}
    video_id = m.group(1)
    item = get_video_item(video_id)
    if not item or str(item.get("status") or "") not in recovery.MAKING or recovery.execution_name(item) != str(detail.get("name")):
        return {"action": "none"}   # another execution is the current one, or the video already has its end state (MarkFailed ran, or it was cancelled)
    logging.warning("EXECUTION_GUARD video=%s execution=%s status=%s", video_id, detail.get("name"), detail.get("status"))
    handler({"video_id": video_id, "failed_stage": recovery.failed_stage(item), "error": {"Error": str(detail.get("status") or "ENDED")}}, None)
    return {"action": "failed", "video_id": video_id}
