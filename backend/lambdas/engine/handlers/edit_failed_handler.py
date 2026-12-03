"""An edit failed: the existing video stays playable; only the edit session is marked failed."""
from typing import Any, Dict

import logging
import os

import boto3

from generate_video.db import set_attributes

from .. import edit_gate, edit_progress


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    video_id = str(event.get("video_id", ""))
    err = event.get("error") if isinstance(event.get("error"), dict) else {}
    if video_id:
        set_attributes(video_id, {"edit_state": "FAILED", "edit_error": str(err.get("Error") or "UNKNOWN")[:120]}, remove=list(edit_progress.ATTRS))
        _give_back(video_id, event.get("rev"))
        give_back_fix(video_id, event.get("rev"))
    return {"status": "EDIT_FAILED", "video_id": video_id}


def give_back_fix(video_id: str, rev: Any) -> bool:
    """R406: a word fix whose render failed does not use up one of the video's free fixes: the count goes back by one, once (the row's `fix_word_rev` is the armed marker of THAT revision, removed by the same conditional write). Never raises."""
    try:
        if rev is None:
            return False
        boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos")).update_item(
            Key={"video_id": video_id}, UpdateExpression="SET fix_word_n = fix_word_n - :one REMOVE fix_word_rev",
            ConditionExpression="fix_word_rev = :rev AND fix_word_n > :zero", ExpressionAttributeValues={":one": 1, ":rev": int(rev), ":zero": 0})
        return True
    except Exception:   # noqa: BLE001 - ConditionalCheckFailed: not a fix, already given back, or another revision
        return False


def _give_back(video_id: str, rev: Any) -> None:
    """R264: a Publish that was paid and did not render returns its credits (once, and only for THIS revision: common/edit_pricing.refund). Nothing happens for a free edit, a preview or a stack without edit pricing."""
    if not os.environ.get("EDIT_PRICING_FN"):
        return
    try:
        item = boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos")).get_item(Key={"video_id": video_id}, ConsistentRead=True).get("Item") or {}
        if item.get("edit_charge") and item.get("user_id"):
            edit_gate.call({"edit_op": "refund", "user_id": str(item["user_id"]), "video_id": video_id, "reason": "failed", "rev": int(rev) if rev is not None else int(item.get("edit_paid_rev") or 0)})
    except Exception:   # noqa: BLE001 - the failure is recorded already; the credits can be returned by hand from the receipt
        logging.exception("EDIT_REFUND_FAILED video=%s", video_id)
