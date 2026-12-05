"""Recovery steps of the generate workflow (docs/VIDEO_RECOVERY_2026-11-29.md, docs/NO_HARD_STOPS_2026-11-30.md). No model is ever called here.

decide  Catch of Plan / Beats / Timeline / Render / Finalize -> {again, wait_s}: wait, then re-enter (everything made is cached) or give up (MarkFailed). R257: automatic recovery with incremental backoff
        (BACKOFF_S: 30 s, 2 min, 8 min), at most 3 attempts for a TRANSIENT failure (a timeout, a throttled or unavailable provider, a crashed function: `failure_kinds.is_transient`), one for anything
        else that is not terminal (as before: never twice on the same error), none for a refusal, a budget stop or a failure whose signature repeats. Every attempt is bounded by a cost guard
        (`cost_guard`: the soft cost alarm of the video, and AUTO_RECOVERY_MAX_USD of recovery spend per video).
prep    The tail's input for a video whose plan is stored: used by ReEnter (after `decide`) and by Resume? (a resume started by the person).
"""
import json
import logging
import os
import time
from typing import Any, Dict, List

import boto3
from botocore.exceptions import ClientError

from common import exec_input, failure_kinds, recovery
from generate_video.db import FROZEN_STATUSES, get_video_item
from .. import awsio


def _schedule() -> List[int]:
    try:
        out = [max(0, int(x)) for x in os.environ.get("AUTO_RECOVERY_BACKOFF_S", "30,120,480").split(",") if x.strip()]
    except ValueError:
        out = []
    return out or [30, 120, 480]


BACKOFF_S = _schedule()   # the wait before automatic attempt 1, 2, 3
MAX_AUTO = min(int(os.environ.get("MAX_AUTO_RECOVERIES", str(len(BACKOFF_S)))), len(BACKOFF_S))   # R257: was 2 attempts with no wait; now up to 3, each after its wait
MAX_AUTO_OTHER = 1   # a failure that is not a known temporary one (a data or permission error): once, never on the same signature twice (as before)
AUTO_RECOVERY_MAX_USD = float(os.environ.get("AUTO_RECOVERY_MAX_USD", "0.60"))   # what the automatic attempts of one video may add to its cost (cost_usd + c_render since the first recovery began)


CHUNK_CAP_FLOOR = 120   # frames (4 s): the smallest piece a recovery asks for
CHUNK_CAP_START = int(os.environ.get("CHUNK_MAX_FRAMES_HD", "800") or 800) or 800


def smaller_pieces(item: Dict[str, Any], event: Dict[str, Any]) -> int:
    """R546: the chunk size (frames) the next attempt must use after a RENDER step ran out of its Lambda time, else 0. A time limit is not a passing fault: the same chunk takes the same time
    again, so asking again with the same pieces only burns the video's hour (QA, 4 Dec 2026: three 10-minute tries, then the 60-minute limit). Each such failure halves the pieces
    (never below CHUNK_CAP_FLOOR). Any other failure, or any other step, leaves them as they are (0)."""
    err = event.get("error") if isinstance(event.get("error"), dict) else {}
    if str(event.get("failed_state") or "") != "Render" or failure_kinds.clean_code(err.get("Error")) not in ("Sandbox.Timedout", "States.Timeout"):
        return 0
    have = int(_f(item.get("chunk_cap"))) or CHUNK_CAP_START
    return max(CHUNK_CAP_FLOOR, have // 2)


def backoff_s(n: int) -> int:
    """The wait before the n-th automatic attempt (1-based)."""
    return BACKOFF_S[max(0, min(n, len(BACKOFF_S)) - 1)]


def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


signature = failure_kinds.signature   # the identity of a failure (one definition, shared with MarkFailed: common/failure_kinds.py)


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def cost_guard(item: Dict[str, Any]) -> str:
    """"" when another automatic attempt may spend, else why not: `alarm` (the video already crossed its soft cost threshold, R199: it is being watched, the person decides) or `recovery_cap`
    (the automatic attempts of this video already added AUTO_RECOVERY_MAX_USD to its cost)."""
    if item.get("cost_alert") or item.get("cost_hard_stop"):
        return "alarm"
    if "recovery_base_usd" in item or "recovery_base_render" in item:
        spent = _f(item.get("cost_usd")) + _f(item.get("c_render")) - _f(item.get("recovery_base_usd")) - _f(item.get("recovery_base_render"))
        if spent >= AUTO_RECOVERY_MAX_USD:
            return "recovery_cap"
    return ""


def decide(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    video_id = str(event.get("video_id") or "")
    out = {"again": False, "n": 0, "wait_s": 0}
    if not (video_id and recovery.enabled()):
        return out
    item = get_video_item(video_id)
    if not item or str(item.get("status") or "") in FROZEN_STATUSES:
        return out
    planning = str(event.get("failed_state") or "") == "Plan"
    err = event.get("error") if isinstance(event.get("error"), dict) else {}
    code = failure_kinds.clean_code(err.get("Error")) if err.get("Error") else ""
    if not item.get("plan_key") and not planning:
        return out
    if planning and (item.get("plan_key") or not (item.get("request_json") or item.get("request_z") or item.get("prompt"))):   # a plan that already exists (the first-video gate's second plan) or nothing to plan from
        return out
    if failure_kinds.is_terminal_code(code):   # a failure that no new attempt can change (the hard cost cap): not even one automatic try
        logging.warning("RECOVERY_TERMINAL video=%s stage=%s", video_id, event.get("failed_state"))
        return out
    transient = failure_kinds.is_transient(code)
    if planning and not transient:   # a planning failure of any other kind is the person's to continue or edit (a repeat of the plan's own paid calls is not automatic)
        return out
    sig = signature(event.get("error"))
    if not transient and item.get("last_error_sig") == sig:   # the same failure twice in a row: it will not heal by itself; the person can resume once it is fixed
        logging.warning("RECOVERY_SAME_ERROR video=%s stage=%s", video_id, event.get("failed_state"))
        return out
    stop = cost_guard(item)
    if stop:
        logging.warning("RECOVERY_COST_GUARD video=%s why=%s", video_id, stop)
        return out
    limit = MAX_AUTO if transient else MAX_AUTO_OTHER
    n_next = int(item.get("auto_recoveries") or 0) + 1
    wait = backoff_s(n_next)
    now = int(time.time())
    values = {":one": 1, ":zero": 0, ":max": limit, ":sig": sig, ":st": str(event.get("failed_state") or "")[:40], ":cost": item.get("cost_usd") or 0, ":render": item.get("c_render") or 0,
              ":at": now + wait, ":wait": wait, **{f":t{i}": s for i, s in enumerate(FROZEN_STATUSES)}}
    try:
        res = _table().update_item(
            Key={"video_id": video_id},
            UpdateExpression="SET auto_recoveries = if_not_exists(auto_recoveries, :zero) + :one, last_error_sig = :sig, last_error_state = :st, auto_retry_at = :at, auto_retry_wait = :wait, "
                             "recovery_base_usd = if_not_exists(recovery_base_usd, :cost), recovery_base_render = if_not_exists(recovery_base_render, :render)",
            ConditionExpression="(attribute_not_exists(auto_recoveries) OR auto_recoveries < :max) AND NOT (#s IN ({}))".format(", ".join(f":t{i}" for i in range(len(FROZEN_STATUSES)))),
            ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues=values, ReturnValues="UPDATED_NEW")
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return out
        raise
    n = int(res["Attributes"]["auto_recoveries"])
    cap = smaller_pieces(item, event)
    if cap:
        try:
            _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET chunk_cap = :c", ExpressionAttributeValues={":c": cap})
        except ClientError:   # the attempt still runs; it just uses the same pieces
            logging.exception("could not store the smaller render pieces video=%s", video_id)
    wait = backoff_s(n)
    logging.warning("RECOVERY_AGAIN video=%s attempt=%s state=%s wait_s=%s transient=%s", video_id, n, event.get("failed_state"), wait, transient)
    return {"again": True, "n": n, "wait_s": wait}


def replan_input(event: Dict[str, Any]) -> Dict[str, Any]:
    """R196: the PLAN step's own input again, rebuilt from the stored request (what the launcher started the workflow with), for the first-video gate's one regeneration (engine/first_gate.py).
    `fv_attempt` tells the Plan step this is the second plan, so it never regenerates a third time. No model is called here."""
    video_id = str(event["video_id"])
    item = get_video_item(video_id)
    req = exec_input.load_request(item) or {}
    options = req.get("options") if isinstance(req.get("options"), dict) else None
    if not options:
        raise RuntimeError("no stored request to plan again from")
    again = {"video_assets_key": str(item["video_assets_key"])} if item.get("video_assets_key") and str(item["video_assets_key"]).startswith(awsio.prefix(video_id)) and not options.get("video_assets") else {}   # R251: the clips and moments the workflow made ready (they are not in the stored request)
    return exec_input.strip({"user_id": str(item.get("user_id") or ""), "video_id": video_id, "prompt": str(item.get("prompt") or ""), "usage_day": item.get("usage_day"), **options, **again,
                             "fv_attempt": int(item.get("fv_attempts") or 1) + 1})   # R353: the Plan step reads the text back from the record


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
            **({"chunk_cap": int(_f(item.get("chunk_cap")))} if int(_f(item.get("chunk_cap"))) > 0 else {}),   # R546: the smaller pieces a render timeout asked for
            "plot": {"legit": True}, "plan_key": plan_key, "rev": int(item.get("rev") or 1), "mode": "final", "cost_field": "cost_usd", "beat_ids": [b["id"] for b in plan.get("beats") or []]}   # (R314: a recording-led plan has no beats: nothing to voice, the tail goes on to its timeline)
