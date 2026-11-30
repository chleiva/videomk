"""Recovery steps of the generate workflow (docs/VIDEO_RECOVERY_2026-11-29.md). No model is ever called here.

decide  Catch of Beats / Timeline / Render / Finalize -> {again}: re-enter the tail (everything made is cached) or give up (MarkFailed). Bounded: MAX_AUTO_RECOVERIES per attempt and never
        twice on the same error.
prep    The tail's input for a video whose plan is stored: used by ReEnter (after `decide`) and by Resume? (a resume started by the person).
"""
import json
import logging
import os
from typing import Any, Dict

import boto3
from botocore.exceptions import ClientError

from common import failure_kinds, recovery
from generate_video.db import FROZEN_STATUSES, get_video_item
from .. import awsio

MAX_AUTO = int(os.environ.get("MAX_AUTO_RECOVERIES", "2"))


def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


signature = failure_kinds.signature   # the identity of a failure (one definition, shared with MarkFailed: common/failure_kinds.py)


def decide(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    video_id = str(event.get("video_id") or "")
    out = {"again": False, "n": 0}
    if not (video_id and recovery.enabled()):
        return out
    item = get_video_item(video_id)
    if not item or str(item.get("status") or "") in FROZEN_STATUSES or not item.get("plan_key"):
        return out
    if failure_kinds.is_terminal_code((event.get("error") or {}).get("Error") if isinstance(event.get("error"), dict) else ""):   # a failure that no new attempt can change (the hard cost cap): not even one automatic try
        logging.warning("RECOVERY_TERMINAL video=%s stage=%s", video_id, event.get("failed_state"))
        return out
    sig = signature(event.get("error"))
    if item.get("last_error_sig") == sig:   # the same failure twice in a row: it will not heal by itself; the person can resume once it is fixed
        logging.warning("RECOVERY_SAME_ERROR video=%s stage=%s", video_id, event.get("failed_state"))
        return out
    values = {":one": 1, ":zero": 0, ":max": MAX_AUTO, ":sig": sig, ":st": str(event.get("failed_state") or "")[:40], ":cost": item.get("cost_usd") or 0, ":render": item.get("c_render") or 0,
              **{f":t{i}": s for i, s in enumerate(FROZEN_STATUSES)}}
    try:
        res = _table().update_item(
            Key={"video_id": video_id},
            UpdateExpression="SET auto_recoveries = if_not_exists(auto_recoveries, :zero) + :one, last_error_sig = :sig, last_error_state = :st, "
                             "recovery_base_usd = if_not_exists(recovery_base_usd, :cost), recovery_base_render = if_not_exists(recovery_base_render, :render)",
            ConditionExpression="(attribute_not_exists(auto_recoveries) OR auto_recoveries < :max) AND NOT (#s IN ({}))".format(", ".join(f":t{i}" for i in range(len(FROZEN_STATUSES)))),
            ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues=values, ReturnValues="UPDATED_NEW")
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return out
        raise
    n = int(res["Attributes"]["auto_recoveries"])
    logging.warning("RECOVERY_AGAIN video=%s attempt=%s state=%s", video_id, n, event.get("failed_state"))
    return {"again": True, "n": n}


def replan_input(event: Dict[str, Any]) -> Dict[str, Any]:
    """R196: the PLAN step's own input again, rebuilt from the stored request (what the launcher started the workflow with), for the first-video gate's one regeneration (engine/first_gate.py).
    `fv_attempt` tells the Plan step this is the second plan, so it never regenerates a third time. No model is called here."""
    video_id = str(event["video_id"])
    item = get_video_item(video_id)
    req = json.loads(item.get("request_json") or "{}")
    options = req.get("options") if isinstance(req.get("options"), dict) else None
    if not options:
        raise RuntimeError("no stored request to plan again from")
    again = {"video_assets_key": str(item["video_assets_key"])} if item.get("video_assets_key") and str(item["video_assets_key"]).startswith(awsio.prefix(video_id)) and not options.get("video_assets") else {}   # R251: the clips and moments the workflow made ready (they are not in the stored request)
    return {"user_id": str(item.get("user_id") or ""), "video_id": video_id, "prompt": str(item.get("prompt") or ""), "usage_day": item.get("usage_day"), **options, **again,
            "fv_attempt": int(item.get("fv_attempts") or 1) + 1}


def prep(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The same answer the Plan step gives, rebuilt from what it stored: the item (plan key, revision, owner) and the plan (the beats).
    With `replan` (the first-video gate, R196) it is the Plan step's INPUT instead."""
    if event.get("replan"):
        return replan_input(event)
    video_id = str(event["video_id"])
    item = get_video_item(video_id)
    plan_key = str(item.get("plan_key") or "")
    if not plan_key or not plan_key.startswith(awsio.prefix(video_id)):
        raise RuntimeError("no stored plan to continue from")
    plan = awsio.get_json(plan_key)
    return {"video_id": video_id, "user_id": str(item.get("user_id") or event.get("user_id") or ""), "usage_day": item.get("usage_day") or event.get("usage_day"),
            "plot": {"legit": True}, "plan_key": plan_key, "rev": int(item.get("rev") or 1), "mode": "final", "cost_field": "cost_usd", "beat_ids": [b["id"] for b in plan["beats"]]}
