"""Credits of long-video summarization (R189, docs/LONG_VIDEO_STACK_PLAN.md section 5): THREE internal operations of the main stack's launcher function, invoked directly by the `lv` stack's API function.

  {"op": "lv_quote_check", "user_id", "videos": [{minutes, size_bytes, width, height, codec, bit_depth, has_audio}]}   -> {ok, plan, quote, balance, unlimited, enough_credits}
  {"op": "lv_reserve",     "user_id", "job_id", "videos": [{video_id, minutes, ...}], "ctx"?}                            -> {ok, credits, per_video: {video_id: credits}, plan, unlimited}  |  {ok: false, code, ...}
  {"op": "lv_plan",        "user_id"}                                                                                   -> {ok, plan, unlimited, enabled, daily_jobs, requires_plan, max_minutes}   (R222: the plan's long-video switch and daily limit, from the plans config)
  {"op": "lv_library_item", "user_id", "item_id"}                                                                              -> {ok, key, bytes, duration_s, has_audio, width, height, codec}  |  {ok: false, code: library_item_not_found | library_item_not_video | library_item_not_ready}   (R237: a My media video as the footage of a job)
  {"op": "lv_settle",      "user_id", "job_id", "video_id", "credits", "reason"}                                         -> {ok, refunded}

Why this shape: the `lv` stack never touches the wallet table (it gets `lambda:InvokeFunction` on this ONE function and nothing else of the main stack), and the main stack gets 0 new resources. The event has NO `requestContext`,
so API Gateway traffic can never reach these operations; sf_launcher.handler routes on `op` only for such events.
The price is computed HERE from the lengths (`lv.pricing.credits_for`, 1 credit per started 5 minutes per video, at least 1) and the plan limits are checked HERE (Free 5 / Pro 30 / Max 120 minutes per video, 20 GB per file; slice 5a: a video is within the limit up to limit + max(90 s, 3 %), `pricing.within_plan_limit`, the same function the quote uses; the credits still follow the real length):
the caller's own arithmetic is never trusted. One `wallet.charge` per video, so each video has its own breakdown; if a later video cannot be charged the earlier ones are put back.
The breakdown of every charge is stored in the wallet table under `LVCHG#<job>#<video>` (TTL 120 days) and a refund is guarded by a conditional write of `LVREF#<job>#<video>`: a refund happens AT MOST ONCE per (job, video),
however often the settle step runs, and never exceeds what was charged. An unlimited (test/staff) account is never charged, so there is nothing to refund.
"""
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

from botocore.exceptions import ClientError

from common import entitlements, ledger, lv_plan, plans, wallet

logger = logging.getLogger()
RECORD_TTL_S = 120 * 86400


def _plan(user_id: str) -> Dict[str, Any]:
    """{plan, unlimited} for pricing limits: the account's plan (unlimited test accounts have Max's rights); with plans switched off every account is treated as Pro."""
    if not plans.enabled():
        return {"plan": "pro", "unlimited": wallet.is_unlimited(user_id)}
    ent = entitlements.effective(user_id)
    return {"plan": ent["plan"], "unlimited": bool(ent["unlimited"])}


def _facts(v: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v[k] for k in ("minutes", "duration_s", "has_audio", "size_bytes", "width", "height", "codec", "bit_depth") if k in v}


def plan_info(event: Dict[str, Any]) -> Dict[str, Any]:
    """R222: what the account's plan says about long videos (the knobs `lv_enabled_<plan>` and `lv_jobs_per_day_<plan>` of the plans config, runtime): the `lv` stack asks before it counts a job against the day and before a resume.
    Plans switched off: enabled, no plan limit (`daily_jobs` null: the stack's setting decides). Unlimited (staff/test) accounts are never held by the plan table."""
    user_id = str(event.get("user_id") or "")
    if not user_id:
        return {"ok": False, "code": "bad_request"}
    p = _plan(user_id)
    return {"ok": True, **lv_plan.info(p["plan"], p["unlimited"])}


def quote_check(event: Dict[str, Any]) -> Dict[str, Any]:
    from lv import pricing
    user_id = str(event.get("user_id") or "")
    videos = [_facts(v) for v in (event.get("videos") or []) if isinstance(v, dict)]
    if not user_id or not videos:
        return {"ok": False, "code": "bad_request"}
    p = _plan(user_id)
    held = lv_plan.info(p["plan"], p["unlimited"])
    if not held["enabled"]:   # R222: a plan without long videos sees no price
        return {"ok": False, "code": "plan_no_long_video", "plan": p["plan"], "requires_plan": held["requires_plan"]}
    q = pricing.quote(videos, plan=p["plan"])
    bal: Optional[int] = None
    try:
        b = wallet.balance(user_id, tz=event.get("tz"))
        bal = int(b.get("balance") or 0)
        unlimited = bool(b.get("unlimited"))
    except Exception:   # noqa: BLE001 - the quote is still useful without the balance
        logger.exception("LV_QUOTE_BALANCE_FAILED")
        unlimited = p["unlimited"]
    return {"ok": True, "plan": p["plan"], "quote": q, "balance": bal, "unlimited": unlimited, "enough_credits": True if unlimited else (None if bal is None else bal >= q["credits"])}


def _record(user_id: str, job_id: str, video_id: str, takes: List[Dict[str, Any]], credits: int, now: float) -> None:
    wallet._table().put_item(Item={"user_id": user_id, "sk": f"LVCHG#{job_id}#{video_id}", "takes": json.dumps(takes), "credits": credits, "at": int(now), "ttl": int(now) + RECORD_TTL_S})


def reserve(event: Dict[str, Any]) -> Dict[str, Any]:
    from lv import pricing
    user_id, job_id = str(event.get("user_id") or ""), str(event.get("job_id") or "")
    videos = [v for v in (event.get("videos") or []) if isinstance(v, dict) and v.get("video_id")]
    if not user_id or not job_id or not videos:
        return {"ok": False, "code": "bad_request"}
    p = _plan(user_id)
    held = lv_plan.info(p["plan"], p["unlimited"])
    if not held["enabled"]:   # R222: also here, whatever the caller asked before (the switch can be turned off between the plan check and the charge): nothing is charged
        return {"ok": False, "code": "plan_no_long_video", "plan": p["plan"], "requires_plan": held["requires_plan"]}
    if len(videos) > int(held.get("max_videos") or lv_plan.MAX_VIDEOS):   # R230: the plan's total of photos and videos per video (the account's runtime knob); nothing is charged
        return {"ok": False, "code": "too_many_videos", "plan": p["plan"], "max_videos": int(held["max_videos"])}
    q = pricing.quote([_facts(v) for v in videos], plan=p["plan"])
    limits = [i for r in q["videos"] for i in r["issues"]]
    if limits:   # plan limits first, before anything is charged
        return {"ok": False, "code": "plan_limit", "plan": p["plan"], "max_minutes": pricing.PLAN_MAX_VIDEO_MIN.get(p["plan"], pricing.PLAN_MAX_VIDEO_MIN["free"]), "max_minutes_allowed": q["max_video_minutes_allowed"], "issues": limits}
    now = time.time()
    done: List[Dict[str, Any]] = []
    per_video: Dict[str, int] = {}
    try:
        for v, row in zip(videos, q["videos"]):
            credits = int(row["credits"])
            movement = ledger.Movement("summary", video_id=str(v["video_id"]), job_id=job_id, quoted=credits, minutes=int(row.get("minutes") or 0) or None, scale=plans.credit_scale()) if ledger.enabled() else None   # R262: the ledger row of this charge
            takes = wallet.charge(user_id, credits, tz=event.get("tz"), ctx=event.get("ctx"), **({"movement": movement} if movement is not None else {}))   # [] for an unlimited account: nothing taken
            done.append({"video_id": v["video_id"], "takes": takes, "credits": credits})
            per_video[str(v["video_id"])] = credits
            if takes:
                _record(user_id, job_id, str(v["video_id"]), takes, credits, now)
    except wallet.FreeNotAvailable as e:
        _put_back(user_id, job_id, done)
        return {"ok": False, "code": "free_not_available", "reason": e.reason, "balance": e.balance, "needed": q["credits"]}
    except wallet.InsufficientCredits as e:
        _put_back(user_id, job_id, done)
        return {"ok": False, "code": "insufficient_credits", "balance": e.balance, "needed": q["credits"]}
    except Exception:
        _put_back(user_id, job_id, done)
        raise
    return {"ok": True, "credits": sum(per_video.values()), "per_video": per_video, "plan": p["plan"], "unlimited": p["unlimited"] or not any(d["takes"] for d in done)}


def _put_back(user_id: str, job_id: str, done: List[Dict[str, Any]]) -> None:
    """A later video could not be charged: the earlier ones go back (no marker needed: the job never started)."""
    for d in done:
        if d["takes"]:
            wallet.refund(user_id, d["takes"])
            try:
                wallet._table().delete_item(Key={"user_id": user_id, "sk": f"LVCHG#{job_id}#{d['video_id']}"})
            except Exception:   # noqa: BLE001
                logger.exception("LV_PUT_BACK_RECORD_FAILED")


def settle(event: Dict[str, Any]) -> Dict[str, Any]:
    """Refund `credits` of one (job, video), at most once and never more than was charged. The conditional write of the marker comes first; a crash after it and before the refund loses the refund rather than doubling it
    (the same order as wallet.refund_video; the settle step logs it)."""
    user_id, job_id, video_id = str(event.get("user_id") or ""), str(event.get("job_id") or ""), str(event.get("video_id") or "")
    want = int(event.get("credits") or 0)
    if not user_id or not job_id or not video_id or want <= 0:
        return {"ok": True, "refunded": 0}
    t = wallet._table()
    rec = t.get_item(Key={"user_id": user_id, "sk": f"LVCHG#{job_id}#{video_id}"}, ConsistentRead=True).get("Item")
    if not rec:   # nothing was taken (unlimited account), or this video is unknown
        return {"ok": True, "refunded": 0}
    n = min(want, int(rec["credits"]))
    try:
        t.put_item(Item={"user_id": user_id, "sk": f"LVREF#{job_id}#{video_id}", "credits": n, "reason": str(event.get("reason") or "")[:40], "at": int(time.time()), "ttl": int(time.time()) + RECORD_TTL_S},
                   ConditionExpression="attribute_not_exists(user_id)")
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return {"ok": True, "refunded": 0, "already": True}
        raise
    left, back = n, []
    for x in json.loads(rec["takes"]):
        k = min(left, int(x["n"]))
        if k > 0:
            back.append({"sk": x["sk"], "n": k})
            left -= k
        if left == 0:
            break
    return {"ok": True, "refunded": wallet.refund(user_id, back, ret=ledger.Return(str(event.get("reason") or "failed"), charge_id=f"c-lv-{job_id}-{video_id}"))}   # R262: closes the charge row of this (job, video) in the ledger when there is one


def library_item(event: Dict[str, Any]) -> Dict[str, Any]:
    """R237: the facts of one My media video of THIS person, for a long-video job that reads it in place. The item is looked up under the caller's own partition of the media table (`user_id` is the verified token sub the `lv` API
    passes; the item id is only a sort-key suffix), so another person's id is simply not there: `library_item_not_found`, the same answer as a deleted, failed or rejected item (nothing leaks). A photo is `library_item_not_video`;
    a video still being added or analysed (pending, processing, or no duration yet) is `library_item_not_ready` (retry later). Never returns anything but the key the job reads and the numbers the quote needs."""
    from common import library as lib   # (not the raw-video module: the lv bundle names no clip/library-video module, tests/test_lv_decouple_r227.py; the raw key and states are mirrored below and tested to match)

    user_id, mid = str(event.get("user_id") or ""), str(event.get("item_id") or "")
    try:
        lib.check_user(user_id)
        lib.check_id(mid)
    except lib.LibraryError:
        return {"ok": False, "code": "library_item_not_found"}
    it = lib.get_item(user_id, mid, ready_only=False)
    if not it:
        return {"ok": False, "code": "library_item_not_found"}
    if it.get("kind") != "video":
        return {"ok": False, "code": "library_item_not_video"}
    st = it.get("st")
    if st in ("pending", "processing"):
        return {"ok": False, "code": "library_item_not_ready", "retry_after_s": 30}
    if st != "ready":   # failed or rejected: not usable, and not listed for the person either
        return {"ok": False, "code": "library_item_not_found"}
    dur = float(it.get("dur") or 0)
    if dur <= 0:
        return {"ok": False, "code": "library_item_not_ready", "retry_after_s": 30}
    ext = str(it.get("ext") or "mp4")
    if it.get("raw") is True:   # a video stored as it is: `v/<user>/<id>/original.<ext>` (common/library_video_raw.original_key; the same shape, tested)
        if ext not in ("mp4", "mov", "webm"):
            return {"ok": False, "code": "library_item_not_found"}
        key = f"v/{user_id}/{mid}/original.{ext}"
    else:   # a legacy kept clip: `v/<user>/<id>.mp4`
        key = lib.video_key(user_id, mid)
    return {"ok": True, "key": key, "bytes": int(it.get("size_b") or 0), "duration_s": dur, "has_audio": bool(it.get("aud")), "width": int(it.get("w") or 0), "height": int(it.get("h") or 0), "codec": str(it.get("vc") or "")[:20] or "h264"}


def handle(event: Dict[str, Any]) -> Dict[str, Any]:
    op = str(event.get("op") or "")
    if op == "lv_library_item":
        return library_item(event)
    if op == "lv_quote_check":
        return quote_check(event)
    if op == "lv_plan":
        return plan_info(event)
    if op == "lv_reserve":
        return reserve(event)
    if op == "lv_settle":
        return settle(event)
    return {"ok": False, "code": "unknown_op"}


def internal(event: Any) -> bool:
    """An operation call: a dict with an `lv_*` op and no API Gateway context (an HTTP request can never carry one of these)."""
    return isinstance(event, dict) and str(event.get("op") or "").startswith("lv_") and "requestContext" not in event and "httpMethod" not in event
