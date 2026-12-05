"""POST /users/{user_id}/videos/{video_id}/retry   and   DELETE /users/{user_id}/videos/{video_id}  (served by the launcher Lambda, see sf_launcher.handler).

"Try again" on a video that did not finish reuses THAT video: same id, same row, status back to making. It never creates a second item.

Retry (docs/CREATE_API.md "Retry a video"):
  * only the owner (404 for anything else, so ids cannot be probed), only a FAILED or CANCELLED video (REJECTED is a safety decision: never retried; COMPLETE has nothing to retry);
  * idempotent: a second tap while the video is making answers 200 with the current state, and starts nothing and charges nothing;
  * the stored request (prompt + the options the launcher sent to the workflow) is run again after the same checks as a new request (safety stop/pause, photos still there);
  * credits: the failed attempt was refunded when it failed (wallet.refund_video, once); the retry is charged again like a new video, and refunded again if it fails again;
  * at most MAX_RETRIES retries per video (each failed attempt still costs us model calls), then 409 `retry_limit`;
  * the old attempt's leftovers are cleared (S3 generation/v2/<video>/, the plan/title/failure attributes, the per-video cost counter restarts so the cost cap is per attempt);
  * a new Step Functions execution named `<video id>-r<n>` (a name can be used once, and the history of the first run stays readable).
Cancel (POST .../videos/{video_id}/cancel): a video that is being made: stop the workflow, mark it CANCELLED, credits back exactly once, working files cleared, photos kept.
Delete: a COMPLETE, FAILED, CANCELLED or REJECTED video of the caller: removes the row, its working files and its finished files (a video being made is cancelled first).
"""
import json
import logging
import os
import time
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import boto3
from botocore.exceptions import ClientError

from common.http import json_response
from common.identity import extract_cognito_sub
import plan_gate
import quote_api   # R248: what a retry charges
from common import deletion, exec_input, failure_kinds, fanout, first_video as first_video_mod, grace as grace_mod, i18n, library, plans, recovery, share_revoke, stage_cancel, usage, vidup, wallet
from common.photo_ids import upload_key, video_media_id
from engine import format_options

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MAX_RETRIES = int(os.environ.get("MAX_VIDEO_RETRIES", "3"))
RETRIABLE = ("FAILED", "CANCELLED")
FINAL = ("COMPLETE", "REJECTED")
DELETABLE = ("COMPLETE", "FAILED", "CANCELLED", "REJECTED")
MAX_REQUEST_BYTES = exec_input.REQUEST_BYTES   # what is kept as plain JSON on the item (the item limit is 400 KB); R353: a larger request is kept compressed (`request_z`, up to exec_input.REQUEST_Z_BYTES), no longer read back from the workflow history
CLEAR_MAX_KEYS = 2000

# what the failed attempt left on the item (the retry builds all of it again); `title` stays so the row does not change its name
STALE_ATTRS = ("failure_code", "plan_key", "plan_checkpoint", "plan_failed_stage", "plan_failed_code", "rev", "n_beats", "photos_skipped", "assets", "plot", "stage", "reject_reason", "video_uri", "preview_gif_uri", "cover_uri", "cover_og_uri", "duration_s",
               "edit_state", "edit_error", "preview_uri", "preview_rev", "cancel_reason", "cancelled_at",
               "failed_stage", "failed_state", "resumes", "resumed_at", "auto_recoveries", "last_error_sig", "last_error_state", "recovery_base_usd", "recovery_base_render",
               "cut_costed", "understand_phase", "cut_phase", "understand_fallback", "moments_dropped", "video_assets_key", "media_used",   # R251: a new attempt understands and cuts again (the digests and the cuts are cached: no second charge by the services)
               "failure_sig", "failed_at", "auto_retry_at", "auto_retry_wait", "resumed_from_sig", "cost_alert", "cost_hard_stop", "unprofitable",   # R199: a new attempt starts its failure signature, its cost alert and its stop again
               "first_video_gate", "fv_attempts",
               "grace", "cancel_detail", "kept_credits", "parts_returned_n", "parts_returned_takes",
               "illus_made", "illus_generated", "illus_refund_at", "illus_refund_credits", "illus_refund_made", "illus_refund_line")   # R264: a new attempt has no window of its own ("Try again" is a new charge the person just accepted), and a stop's receipt detail is of the attempt that was stopped   # recovery (docs/VIDEO_RECOVERY_2026-11-29.md): a new attempt starts them again
COST_ATTRS = ("cost_usd", "c_speech", "c_script", "c_research", "c_photos", "c_stock", "c_deck", "c_stt", "c_intake", "c_brief", "c_ladder", "c_ground", "c_reuse", "c_digest", "c_render", "render_gbs", "render_billed", "cache_read_tokens", "cache_write_tokens")

_s3 = boto3.client("s3")
_sfn = boto3.client("stepfunctions")
_dynamodb = boto3.resource("dynamodb")


def _table():
    return _dynamodb.Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def can_retry(item: Dict[str, Any]) -> bool:
    """For the list: is a 'Try again' worth offering? (A presentation video cannot: its deck was used up.)"""
    if str(item.get("status") or "") not in RETRIABLE:
        return False
    if int(item.get("retries") or 0) >= MAX_RETRIES:
        return False
    return not (item.get("deck") or str(item.get("stage") or "").startswith("deck"))


def _state(item: Dict[str, Any]) -> Dict[str, Any]:
    return {"video_id": item.get("video_id"), "status": item.get("status"), "retries": int(item.get("retries") or 0)}


def _auth(event: Dict[str, Any], loc: str) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """(user, video id, None) or (None, None, the 401/403/400 response)."""
    path = (event or {}).get("pathParameters") or {}
    sub = extract_cognito_sub(event)
    if not sub:
        return None, None, json_response(401, {"message": i18n.t("err.unauthorized", loc)})
    if not path.get("user_id") or path["user_id"] != sub:
        return None, None, json_response(403, {"message": i18n.t("err.forbidden", loc)})
    vid = str(path.get("video_id") or "")
    if not vid or "/" in vid or ".." in vid or len(vid) > 80:
        return None, None, json_response(400, {"message": "Invalid video id"})
    return sub, vid, None


def _own_item(user: str, video_id: str) -> Optional[Dict[str, Any]]:
    item = _table().get_item(Key={"video_id": video_id}).get("Item")
    return item if item and str(item.get("user_id") or "") == user else None   # another person's video is simply not found


def _load_request(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The request the workflow was started with: stored on the item, else (older videos, within the workflow's 90-day history) read back from the first execution."""
    req = exec_input.load_request(item)   # `request_json`, or `request_z` for a large request (R353)
    if req:
        return req
    arn = os.environ.get("STATE_MACHINE_ARN", "")
    if not arn:
        return None
    try:
        ex = _sfn.describe_execution(executionArn=arn.replace(":stateMachine:", ":execution:") + ":" + str(item["video_id"]))
        data = json.loads(ex.get("input") or "{}")
    except Exception:   # noqa: BLE001 - history expired, no permission or not JSON: the client falls back to a new request
        return None
    options = {k: v for k, v in data.items() if k not in ("user_id", "video_id", "prompt", "usage_day")}
    return {"options": options, "library_media": []}


def _have(key: str) -> bool:
    try:
        _s3.head_object(Bucket=os.environ["ASSETS_BUCKET"], Key=key)
        return True
    except ClientError:
        return False


def _copy_up(src_key: str, user: str, mid: str) -> None:
    _s3.copy_object(CopySource={"Bucket": os.environ["ASSETS_BUCKET"], "Key": src_key}, Bucket=os.environ["ASSETS_BUCKET"], Key=upload_key(user, mid), ContentType="image/jpeg", MetadataDirective="REPLACE")


def _order_like_prepare(media: List[str], meta: Dict[str, Any]) -> List[str]:
    """The order engine/usermedia.prepare numbers the photos in (P1, P2, ...) since R296: by the best capture time each has (common/timeline), a photo with no time beside its neighbours in the order given."""
    from common import timeline as T
    return T.order([{"id": m, "at": T.stamp({k: (meta.get(m) or {}).get(k) for k in ("taken", "src", "tz", "gallery", "name_taken", "name_prec") if (meta.get(m) or {}).get(k) is not None})["at"], "idx": i} for i, m in enumerate(media)])


def _clean_copies(video_id: str) -> List[str]:
    """The keys of the video's cleaned photos user_P1.jpg .. user_Pn.jpg, in order, only while they are contiguous (n >= 1)."""
    found: Dict[int, str] = {}
    try:
        token = None
        while True:
            res = _s3.list_objects_v2(Bucket=os.environ["ASSETS_BUCKET"], Prefix=f"generation/v2/{video_id}/assets/user_P", **({"ContinuationToken": token} if token else {}))
            for o in res.get("Contents", []):
                name = o["Key"].rsplit("/", 1)[-1]
                if name.startswith("user_P") and name.endswith(".jpg") and name[6:-4].isdigit():
                    found[int(name[6:-4])] = o["Key"]
            token = res.get("NextContinuationToken")
            if not token:
                break
    except ClientError:
        return []
    n = len(found)
    return [found[i] for i in range(1, n + 1)] if n and set(found) == set(range(1, n + 1)) else []


def _from_clean_copies(user: str, video_id: str, item: Dict[str, Any], opts: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Gives a video its photos back from its cleaned copies (the engine deletes the originals once it has made them). Used only when NO original is left, which means every upload
    was processed: the cleaned copies ARE the photos, and the originals that are not among them were unusable the first time too. New photo ids, the capture time and place name each photo
    had come back with it (from `photo_restore`, saved when the photos were prepared; older videos: rebuilt from the request, the one place a name or time can be a photo off)."""
    keys = _clean_copies(video_id)
    if not keys:
        return None
    media = list(opts.get("media") or [])
    meta_in = dict(opts.get("media_meta") or {})
    rows: List[Dict[str, Any]] = []
    try:
        saved = json.loads(item.get("photo_restore") or "null")
        if isinstance(saved, list) and len(saved) == len(keys):
            rows = [{"t": r.get("t"), "w": r.get("w")} for r in saved if isinstance(r, dict)]
    except ValueError:
        rows = []
    if len(rows) != len(keys):   # an older video: the order the engine numbered them in, minus the unusable ones (assumed to be the last by that order)
        ordered = _order_like_prepare(media, meta_in)[: len(keys)]
        rows = [{"t": (meta_in.get(m) or {}).get("taken"), "w": (meta_in.get(m) or {}).get("where")} for m in ordered]
        rows += [{"t": None, "w": None}] * (len(keys) - len(rows))
    new_ids, meta = [uuid.uuid4().hex[:16] for _ in keys], {}
    fanout.run(lambda kv: _copy_up(kv[0], user, kv[1]), list(zip(keys, new_ids)))   # in parallel (R230); the ids keep the order of the keys
    for mid, row in zip(new_ids, rows):
        if row.get("t") or row.get("w"):
            meta[mid] = {k: v for k, v in (("taken", row.get("t")), ("where", row.get("w"))) if v}
    out = dict(opts)
    out["media"] = new_ids
    out.pop("media_meta", None)
    if meta:
        out["media_meta"] = meta
    return out


def restore_media(user: str, video_id: str, item: Dict[str, Any], req: Dict[str, Any], loc: str) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """Every photo the video was made with, or a 409. Never a video with fewer photos without saying so. Returns (error response or None, the options to start with).
    Sources, in order: the upload still in place; the original kept when the video failed; a library photo (copied again); the cleaned copies (see _from_clean_copies)."""
    opts = dict(req["options"])
    media: List[str] = list(opts.get("media") or [])
    if not media:
        return None, opts
    lib_of = {video_media_id(video_id, m): m for m in (req.get("library_media") or [])}   # R255: a library photo has its own id inside each video; the same video derives it again
    lib_of.update({m: m for m in (req.get("library_media") or [])})   # videos made before R255 used the library id itself
    there = fanout.run(lambda m: _have(upload_key(user, m)), media)   # R230: a video of 300 photos is checked in parallel (the launcher's 10 s)
    missing = [m for m, ok in zip(media, there) if not ok]
    if not missing:
        return None, opts

    def restore_kept(mid: str) -> bool:
        kept = f"generation/v2/{video_id}/retry_uploads/{mid}.jpg"
        if _have(kept):
            _copy_up(kept, user, mid)
            return True
        return False
    unrecovered = [m for m, ok in zip(missing, fanout.run(restore_kept, missing)) if not ok]
    from_library = [m for m in unrecovered if m in lib_of]
    unrecovered = [m for m in unrecovered if m not in lib_of]
    if from_library:
        found = library.batch_get(user, [lib_of[m] for m in from_library])
        fanout.run(lambda m: _copy_up_from_library(user, lib_of[m], m), [m for m in from_library if lib_of[m] in found])
        unrecovered += [m for m in from_library if lib_of[m] not in found]
    if not unrecovered:
        return None, opts
    if len(unrecovered) == len(media):   # nothing is left of the uploads: they were all made into cleaned copies
        rebuilt = _from_clean_copies(user, video_id, item, opts)
        if rebuilt:
            return None, rebuilt
    return json_response(409, {"code": "attachments_unavailable", "message": i18n.t("retry.media_expired", loc), "photos": len(media), "missing": len(unrecovered)}), opts


def _copy_up_from_library(user: str, lib_id: str, mid: str) -> None:
    """The library photo `lib_id` copied to the video's own id `mid`."""
    _s3.copy_object(CopySource={"Bucket": os.environ["MEDIA_BUCKET"], "Key": library.orig_key(user, lib_id)}, Bucket=os.environ["ASSETS_BUCKET"], Key=upload_key(user, mid),
                    ContentType="image/jpeg", MetadataDirective="REPLACE")


def _claim(video_id: str, item: Dict[str, Any], retries: int) -> bool:
    """Atomic: FAILED/CANCELLED -> making, once. Two taps at the same time: one wins, the other sees 'making'. Moves the row to the top of the list (a new attempt is made today)."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        _table().update_item(
            Key={"video_id": video_id},
            UpdateExpression="SET #s = :making, retries = :n, created_at = :now, first_created_at = if_not_exists(first_created_at, :was)",
            ConditionExpression="#s IN (:f, :c) AND (attribute_not_exists(retries) OR retries = :prev)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":making": "STARTED_PROCESSING", ":n": retries + 1, ":now": now, ":was": item.get("created_at") or now, ":f": "FAILED", ":c": "CANCELLED", ":prev": retries},
        )
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def _revert(video_id: str, item: Dict[str, Any], retries: int, failure: Optional[str] = None) -> None:
    """Undo a claim (nothing was charged or started): the video is as it was, and the attempt does not count."""
    try:
        sets = "SET #s = :s, retries = :n, created_at = :t" + (", failure_code = :fc" if failure else "")
        vals = {":s": item.get("status") or "FAILED", ":n": retries, ":t": item.get("created_at"), ":m": "STARTED_PROCESSING", ":next": retries + 1}
        if failure:
            vals[":fc"] = failure
        _table().update_item(Key={"video_id": video_id}, UpdateExpression=sets, ConditionExpression="#s = :m AND retries = :next", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues=vals)
    except ClientError:
        logger.exception("VIDEO_RETRY_REVERT_FAILED video=%s", video_id)


def _clear_attempt(video_id: str, item: Dict[str, Any], charged: Any, credits: int, usage_day: str, resolution: Optional[str], request: Dict[str, Any]) -> None:
    """The new attempt's bookkeeping on the item, and the old attempt's leftovers removed. The per-video cost counter starts again (the cap is per attempt; the old total is kept)."""
    sets = ["charge = :ch", "credits_charged = :cr", "usage_day = :ud", "cost_usd_before = :cb"]
    vals: Dict[str, Any] = {":ch": json.dumps(charged or []), ":cr": credits, ":ud": usage_day, ":cb": Decimal(str(item.get("cost_usd_before", 0))) + Decimal(str(item.get("cost_usd", 0)))}
    names: Dict[str, str] = {}
    kept = exec_input.request_attrs(request)   # the options as this attempt starts (photos restored under new ids are recorded, so the next retry finds them); R353: plain or compressed
    for i, (k, v) in enumerate(kept.items()):
        sets.append(f"{k} = :rq{i}")
        vals[f":rq{i}"] = v
    if format_options.credits_multiplier(resolution) != 1:
        sets += ["resolution = :res", "credits_multiplier = :cm"]
        vals.update({":res": resolution, ":cm": format_options.credits_multiplier(resolution)})
    removes = ["refunded"] + [a for a in ("exp_refund_at", "exp_refund_credits", "exp_refund_features") if a in item] + [a for a in STALE_ATTRS + COST_ATTRS if a in item]   # R412: a retry is a NEW charge; the goodwill mark belonged to the old one (the account record still blocks a second goodwill refund)
    for a in removes:
        names[f"#r_{a}"] = a
    expr = "SET " + ", ".join(sets) + (" REMOVE " + ", ".join(f"#r_{a}" for a in removes) if removes else "")
    kwargs: Dict[str, Any] = {"Key": {"video_id": video_id}, "UpdateExpression": expr, "ExpressionAttributeValues": vals}
    if names:
        kwargs["ExpressionAttributeNames"] = names
    _table().update_item(**kwargs)


def _is_photo_source(key: str) -> bool:
    """What a later retry may still need: the originals kept at failure and the cleaned photos (the next run writes the cleaned photos again, over these)."""
    return "/retry_uploads/" in key or (key.rsplit("/", 1)[-1].startswith("user_P") and "/assets/" in key)


def clear_prefix(video_id: str, keep_photos: bool = True) -> int:
    """Best effort: the working files of a video (its own prefix only). The cleanup never stops a retry or a delete."""
    bucket, prefix, n = os.environ.get("ASSETS_BUCKET", ""), f"generation/v2/{video_id}/", 0
    if not bucket or "/" in video_id or ".." in video_id:
        return 0
    try:
        token = None
        while n < CLEAR_MAX_KEYS:
            res = _s3.list_objects_v2(Bucket=bucket, Prefix=prefix, **({"ContinuationToken": token} if token else {}))
            keys = [{"Key": o["Key"]} for o in res.get("Contents", []) if not (keep_photos and _is_photo_source(o["Key"]))]
            if keys:
                _s3.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
                n += len(keys)
            token = res.get("NextContinuationToken")
            if not token:
                break
    except Exception:   # noqa: BLE001
        logger.warning("VIDEO_RETRY_CLEAR_FAILED video=%s", video_id)
    return n


def retry_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    import sf_launcher as sl   # the launcher's own checks and helpers (lazy: it imports this module too)
    loc = i18n.pick_locale(event)
    user, video_id, bad = _auth(event, loc)
    if bad:
        return bad
    item = _own_item(user, video_id)
    if not item:
        return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
    status, retries = str(item.get("status") or ""), int(item.get("retries") or 0)
    if status == "COMPLETE":
        return json_response(409, {"code": "not_failed", "message": i18n.t("retry.not_failed", loc), **_state(item)})
    if status == "REJECTED":
        return json_response(409, {"code": "rejected", "message": i18n.t("retry.rejected", loc), **_state(item)})
    if status not in RETRIABLE:   # already making (a second tap, or another phone): the same answer, nothing is started or charged
        return json_response(200, {"message": "already running", **_state(item)})
    if retries >= MAX_RETRIES:
        return json_response(409, {"code": "retry_limit", "message": i18n.t("retry.limit", loc, max=MAX_RETRIES), **_state(item)})
    stop = failure_kinds.refusal(item, loc)   # R199: a failure no new attempt can change (the hard cost cap, the same error again after a resume, ...): the friendly reason, nothing started, nothing charged
    if stop:
        logger.warning("VIDEO_RETRY_REFUSED video=%s reason=%s", video_id, stop["reason"])
        return json_response(409, {**stop, **_state(item)})
    sm_arn = os.environ.get("STATE_MACHINE_ARN")
    if not sm_arn:
        return json_response(500, {"message": i18n.t("err.server_config", loc)})

    req = _load_request(item)
    if not req or item.get("deck") or req["options"].get("deck") or str(item.get("stage") or "").startswith("deck"):
        return json_response(409, {"code": "no_request" if not req else "deck_used", "message": i18n.t("retry.no_request" if not req else "retry.deck_used", loc), **_state(item)})
    options: Dict[str, Any] = dict(req["options"])
    prompt = str(item.get("prompt") or "")

    gated = sl.safety_gate(user, prompt, options.get("brief") or {}, options, i18n.explicit_locale(event))   # the same stop and pause as a new request
    if gated:
        return gated
    not_ready, options = restore_media(user, video_id, item, req, loc)   # all of the video's photos, or a clear 409: never a silent retry without them
    if not_ready:
        return not_ready
    n_photos, n_asked = len(options.get("media") or []), len(req["options"].get("media") or [])

    if not _claim(video_id, item, retries):
        return json_response(200, {"message": "already running", **_state(_own_item(user, video_id) or item)})
    try:
        wallet.refund_video(item)   # a failure that never reached the refund (the flag makes this once-only)
    except Exception:   # noqa: BLE001
        logger.exception("VIDEO_RETRY_REFUND_FAILED video=%s", video_id)

    minutes = options.get("target_minutes") or float(os.environ.get("DEFAULT_TARGET_MINUTES", "3"))
    resolution = options.get("resolution")
    credits = quote_api.retry_credits(item, minutes, resolution)   # v1: the price of the length, as always; a row made under v2: what it paid
    gate = plan_gate.begin(user, event)   # the same plan limits and free-credit rules as a new video (docs/PLANS.md); None where plans are off
    movement = quote_api.ledger_movement_retry(video_id, retries + 1, minutes, credits)   # R262: the ledger row of this new attempt (None while the ledger is off)
    refused = plan_gate.check(gate, dict(options), loc, explicit_length=True, default_minutes=minutes)
    if refused:
        _revert(video_id, item, retries)
        return refused
    try:
        if gate is not None:
            charged, refused = plan_gate.charge(gate, user, credits, loc, tz=sl.request_timezone(event), first_video=first_video_mod.uses_first_budget(options=options), web_first=options.get("first_video") is True, movement=movement)
            if refused:
                _revert(video_id, item, retries)
                return refused
        else:
            charged = wallet.charge(user, credits, tz=sl.request_timezone(event), **({"movement": movement} if movement is not None else {}))
        if credits and not charged:   # an unlimited (test/staff) account: the same ceiling as a new video
            usage.consume(f"unlimited:{user}", limit=int(os.environ.get("UNLIMITED_DAILY_VIDEOS", "50")))
    except usage.QuotaExceeded:
        _revert(video_id, item, retries)
        return json_response(429, {"message": i18n.t("create.test_limit", loc)}, {"Retry-After": "3600"})
    except wallet.InsufficientCredits as e:
        _revert(video_id, item, retries)
        return json_response(402, {"message": i18n.t("create.credits_needed", loc, needed=e.needed, balance=e.balance), "code": "insufficient_credits", "balance": e.balance, "needed": e.needed})

    usage_day = time.strftime("%Y-%m-%d", time.gmtime())
    started = None
    try:
        _clear_attempt(video_id, item, charged, credits, usage_day, resolution, {"options": options, "library_media": req.get("library_media") or [], **({"library_videos": req["library_videos"]} if req.get("library_videos") else {})})
        clear_prefix(video_id)
        started = _sfn.start_execution(stateMachineArn=sm_arn, name=f"{video_id}-r{retries + 1}",
                                       input=json.dumps(exec_input.strip({"user_id": user, "video_id": video_id, "prompt": prompt, "usage_day": usage_day, **options})))   # R353: no text or coordinates in the input
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ExecutionAlreadyExists":   # the same attempt started twice: the first one is running
            wallet.refund(user, charged)
            return json_response(200, {"message": "already running", **_state(_own_item(user, video_id) or item)})
        logger.exception("VIDEO_RETRY_START_FAILED video=%s", video_id)
    except Exception:   # noqa: BLE001
        logger.exception("VIDEO_RETRY_START_FAILED video=%s", video_id)
    if started is None:
        wallet.refund(user, charged)
        plan_gate.give_back(gate)
        _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET #s = :f, failure_code = :fc, retries = :n, refunded = :t", ExpressionAttributeNames={"#s": "status"},
                             ExpressionAttributeValues={":f": "FAILED", ":fc": "START_FAILED", ":n": retries, ":t": True})
        return json_response(500, {"message": i18n.t("create.start_failed", loc)})
    start_date = started.get("startDate")
    return json_response(202, {"message": "workflow restarted", "video_id": video_id, "status": "STARTED_PROCESSING", "retries": retries + 1,
                               "photos": n_photos, **({"photos_unusable": n_asked - n_photos} if n_asked > n_photos else {}),
                               "startDate": start_date.isoformat() if hasattr(start_date, "isoformat") else ""})


def grace_action(user: str, item: Dict[str, Any], action: Any, loc: str) -> Dict[str, Any]:
    """`hold` or `start` for a video with a grace window (R264). 200 with the window as it is now: idempotent (hold on a held video, start on one that has started: the card then says "Already started"; a hold after the
    window ended is a start, because the window is over). 400 for any other action, 409 `no_window` for a video made without one, 409 `not_making` once it is cancelled, failed or finished. Never charges: the credits were
    set aside when the video was created."""
    if action not in ("hold", "start"):
        return json_response(400, {"code": "bad_grace_action", "message": "'grace' must be 'hold' or 'start'"})
    if not grace_mod.of(item):
        return json_response(409, {"code": "no_window", "message": i18n.t("grace.no_window", loc), **_state(item)})
    status = str(item.get("status") or "")
    if status not in recovery.MAKING:
        return json_response(409, {"code": "not_making", "message": i18n.t("retry.cancel_not_making", loc), **_state(item)})
    res = grace_mod.act(user, item, str(action))
    row = res["row"] or item
    v = grace_mod.view(row)
    return json_response(200, {"message": "grace " + res["state"], **_state(row), "grace": v, **({"phase": "grace"} if v and v["state"] in grace_mod.WAITING else {})})


def reconcile_auto_length(item: Dict[str, Any], options: Dict[str, Any]) -> Dict[str, Any]:
    """R557: a video whose length was Auto and fell to the default only because the reader of the request found no length ("no_media") is planned again with the length the request asks for
    TODAY (`auto_length.asked_seconds`, which now also reads "Aim for 40-45 seconds"): the stored 3 minutes asked a script of 372 words of a request that names 45 seconds, which failed the
    planner's length check. A length the person fixed, or one Auto took from media, a deck or the words, is never touched. Pure: returns the options (a copy when it changes)."""
    try:
        if item.get("auto_length") is not True or str(item.get("auto_reason") or "") != "no_media":
            return options
        from common import auto_length
        ask = auto_length.asked_seconds(str(item.get("prompt") or ""))
        if not ask:
            return options
        minutes = max(auto_length.MIN_ASKED_S, float(ask)) / 60.0
        if abs(float(options.get("target_minutes") or 0) - minutes) < 1e-6:
            return options
        logger.warning("VIDEO_AUTO_LENGTH_RECONCILED video=%s was=%s now=%s", item.get("video_id"), options.get("target_minutes"), minutes)
        return {**options, "target_minutes": minutes}
    except Exception:   # noqa: BLE001 - never blocks a continue
        logger.exception("VIDEO_AUTO_LENGTH_RECONCILE_FAILED")
        return options


def resume_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """POST /users/{user_id}/videos/{video_id}/resume (docs/VIDEO_RECOVERY_2026-11-29.md): "Try again from where it stopped". The SAME video continues from its stored plan: the plan, the
    speech, the render segments and the timeline that exist are used as they are, nothing is made twice and no model is called. Never charged: the failed attempt was refunded when it failed
    (the `refunded` flag stays, so a second failure refunds nothing twice). At most MAX_RESUMES per video; one conditional write moves FAILED -> making (two taps: one wins)."""
    loc = i18n.pick_locale(event)
    user, video_id, bad = _auth(event, loc)
    if bad:
        return bad
    item = _own_item(user, video_id)
    if not item:
        return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
    body = _body(event)
    if "grace" in body:   # R264: the grace window's two taps ride on this route (docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md): {"grace": "hold"} pauses before the first paid step, {"grace": "start"} starts now
        return grace_action(user, item, body.get("grace"), loc)
    status = str(item.get("status") or "")
    if status in recovery.MAKING:   # a second tap, or another phone: nothing is started
        return json_response(200, {"message": "already running", **_state(item), "resumes": recovery.resumes_used(item)})
    if status != "FAILED":
        return json_response(409, {"code": "not_failed", "message": i18n.t("retry.not_failed", loc), **_state(item)})
    stop = failure_kinds.refusal(item, loc)   # R199: a continue that cannot succeed is refused with the friendly reason (no workflow, no charge), also for an app that still shows the button
    if stop:
        logger.warning("VIDEO_RESUME_REFUSED video=%s reason=%s", video_id, stop["reason"])
        return json_response(409, {**stop, **_state(item), "resumes": recovery.resumes_used(item)})
    if not recovery.enabled() or not recovery.continuable(item):
        return json_response(409, {"code": "not_resumable", "message": i18n.t("retry.resume_not_resumable", loc), **_state(item)})
    if recovery.resumes_used(item) >= recovery.MAX_RESUMES:
        return json_response(409, {"code": "resume_limit", "message": i18n.t("retry.resume_limit", loc), **_state(item), "resumes": recovery.resumes_used(item)})
    sm_arn = os.environ.get("STATE_MACHINE_ARN")
    if not sm_arn:
        return json_response(500, {"message": i18n.t("err.server_config", loc)})
    if item.get("plan_key") and not _have(str(item["plan_key"])):   # the working files were cleared (cancel, delete, an old video): nothing to continue from
        return json_response(409, {"code": "not_resumable", "message": i18n.t("retry.resume_not_resumable", loc), **_state(item)})
    start_input: Dict[str, Any] = {"user_id": user, "video_id": video_id, "usage_day": item.get("usage_day") or time.strftime("%Y-%m-%d", time.gmtime()), "resume": True}
    if not item.get("plan_key"):   # R210: the PLAN step failed. No plan is stored, so the Plan step runs again with its own input (what the launcher started it with) and reads the planner's checkpoint
        req = _load_request(item)   # (engine/v3/checkpoint.py): every answer and research already paid for is reused, the stage that failed is asked again
        if not req or item.get("deck") or req["options"].get("deck") or str(item.get("stage") or "").startswith("deck"):
            return json_response(409, {"code": "not_resumable", "message": i18n.t("retry.resume_not_resumable", loc), **_state(item)})
        not_ready, options = restore_media(user, video_id, item, req, loc)   # the photos are given back as in "Try again": all of them, or a clear 409
        if not_ready:
            return not_ready
        start_input = exec_input.strip({"user_id": user, "video_id": video_id, "prompt": str(item.get("prompt") or ""), "usage_day": start_input["usage_day"], **reconcile_auto_length(item, options)})
    n = recovery.resumes_used(item)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    stage = recovery.failed_stage(item)
    try:
        _table().update_item(
            Key={"video_id": video_id},
            UpdateExpression="SET #s = :making, resumes = :n, resumed_at = :now, created_at = :now, auto_recoveries = :zero, first_created_at = if_not_exists(first_created_at, :was), "
                             "recovery_base_usd = if_not_exists(recovery_base_usd, :cost), recovery_base_render = if_not_exists(recovery_base_render, :render)"
                             + (", resumed_from_sig = :sig " if item.get("failure_sig") else " ")   # R199: the signature of the failure being resumed from: the same one again after this resume means the resume did not help
                             + "REMOVE failure_code, failed_stage, failed_state, last_error_sig, last_error_state, failure_sig, failed_at, auto_retry_at, auto_retry_wait" + ("" if item.get("failure_sig") else ", resumed_from_sig"),
            ConditionExpression="#s = :f AND (attribute_not_exists(resumes) OR resumes = :prev) AND user_id = :u",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":making": "ASSETS_CREATION", ":n": n + 1, ":prev": n, ":now": now, ":zero": 0, ":was": item.get("created_at") or now, ":f": "FAILED", ":u": user,
                                       ":cost": item.get("cost_usd") or 0, ":render": item.get("c_render") or 0, **({":sig": item["failure_sig"]} if item.get("failure_sig") else {})})
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return json_response(200, {"message": "already running", **_state(_own_item(user, video_id) or item)})
        raise
    claimed = {**item, "resumes": n + 1}
    try:
        started = _sfn.start_execution(stateMachineArn=sm_arn, name=recovery.execution_name(claimed),
                                       input=json.dumps(exec_input.strip(start_input)))
    except ClientError as e:
        started = None
        if e.response.get("Error", {}).get("Code") == "ExecutionAlreadyExists":   # the same resume started twice: the first one is running
            return json_response(200, {"message": "already running", **_state(_own_item(user, video_id) or claimed)})
        logger.exception("VIDEO_RESUME_START_FAILED video=%s", video_id)
    except Exception:   # noqa: BLE001
        started = None
        logger.exception("VIDEO_RESUME_START_FAILED video=%s", video_id)
    if started is None:   # nothing started: the video is as it was, and the attempt does not count
        try:
            _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET #s = :f, resumes = :n, failed_stage = :st, failure_code = :fc",
                                 ConditionExpression="#s = :m AND resumes = :next", ExpressionAttributeNames={"#s": "status"},
                                 ExpressionAttributeValues={":f": "FAILED", ":n": n, ":st": stage, ":fc": "START_FAILED", ":m": "ASSETS_CREATION", ":next": n + 1})
        except ClientError:
            logger.exception("VIDEO_RESUME_REVERT_FAILED video=%s", video_id)
        return json_response(500, {"message": i18n.t("create.start_failed", loc)})
    logger.info("VIDEO_RESUMED video=%s stage=%s resumes=%s", video_id, stage, n + 1)
    return json_response(202, {"message": "resumed", "video_id": video_id, "status": "ASSETS_CREATION", "resumes": n + 1, "resumes_left": max(0, recovery.MAX_RESUMES - n - 1), "failed_stage": stage})


DRAFT_OPTIONS = ("target_minutes", "aspect", "platform", "resolution", "language", "captions", "max_images_per_minute", "style", "theme", "presenter", "look", "cast", "extras", "ingredients", "sketch_style", "music", "voice", "music_mood", "music_track", "own_media_only", "transitions", "thumbnail",
                 "pace", "motion_style", "visual_style", "backdrop", "pictures")   # the choices Create shows; nothing else of the stored request leaves the server (no region, no keys, no engine fields)
DRAFT_DONE = ("FAILED", "CANCELLED", "REJECTED", "COMPLETE")


def _clip_ids(item: Dict[str, Any], req: Dict[str, Any]) -> List[str]:
    """The ids of the clips the request carried (taken in Create, or made from library videos): ids in `video_assets`, or the clip of each planner asset, and what the launcher recorded as `vidup_ids`."""
    ids: List[str] = []
    for a in (req.get("options") or {}).get("video_assets") or []:
        c = a.get("clip") if isinstance(a, dict) else a
        if isinstance(c, str):
            ids.append(c)
    ids += [c for c in (item.get("vidup_ids") or []) if isinstance(c, str)]
    return [c for c in dict.fromkeys(ids) if vidup.ID_RE.match(c)]


def draft_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """GET /users/{user_id}/videos/{video_id}/draft (R257, docs/NO_HARD_STOPS_2026-11-30.md): everything "Edit and send again" needs to open Create with a finished, failed, cancelled or refused request as it
    was: the person's words, the options Create shows, the My media items (photos and videos, as the library answers: `library_items`, each with its thumbnail link) that still exist, the video clips that are
    still ready, and how many things are gone. Only the owner (another person's video is simply not found); only ids that are the caller's own library items or clips are ever answered, so nothing of anyone
    else can leak. Phone photos are not stored for this: `phone_photos` says how many there were (the app asks the person to add them again). Read only: nothing is charged or started."""
    loc = i18n.pick_locale(event)
    user, video_id, bad = _auth(event, loc)
    if bad:
        return bad
    item = _own_item(user, video_id)
    if not item:
        return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
    status = str(item.get("status") or "")
    if status not in DRAFT_DONE:
        return json_response(409, {"code": "still_making", "message": i18n.t("retry.not_failed", loc), **_state(item)})
    req = _load_request(item)
    prompt = " ".join(str(item.get("prompt") or "").split())
    if prompt in (i18n.t("intake.default_media_prompt", "en"), i18n.t("intake.default_media_prompt", "es")):
        prompt = ""   # media only: the words were ours, not the person's
    if not req:
        return json_response(200, {"video_id": video_id, "prompt": prompt, "options": {}, "library_items": [], "library_picks": {}, "clips": [], "phone_photos": 0, "gone": 0, "total": 0, "complete": False})
    opts = req.get("options") or {}
    picks: Dict[str, Dict[str, Any]] = {}
    vids = [v for v in (req.get("library_videos") or []) if isinstance(v, dict) and isinstance(v.get("id"), str)]
    for v in vids:
        picks[v["id"]] = {k: v[k] for k in ("start", "sound") if k in v}
    lib_ids = [m for m in (req.get("library_media") or []) if isinstance(m, str)]
    pend = [m.get("id") for m in (opts.get("prepare_media") or []) + (opts.get("understand_media") or []) if isinstance(m, dict) and isinstance(m.get("id"), str)]   # videos the workflow prepared after Create
    for m in (opts.get("prepare_media") or []) + (opts.get("understand_media") or []):
        if isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"] not in picks:
            picks[m["id"]] = {k: m[k] for k in ("start", "sound") if k in m}
    asked = [m for m in dict.fromkeys(lib_ids + [v["id"] for v in vids] + pend) if isinstance(m, str) and library.ID_RE.match(m)]
    found = library.batch_get(user, asked) if asked else {}
    items = [library.item_json(user, found[m]) for m in asked if m in found]
    clips_all = _clip_ids(item, req)
    try:
        recs = fanout.run(lambda c: vidup.get_record(user, c), clips_all) if clips_all else []
    except Exception:   # noqa: BLE001 - the clip store cannot be read just now: they are left out and counted, the rest of the draft still opens
        logger.exception("VIDEO_DRAFT_CLIPS_UNREADABLE video=%s", video_id)
        recs = [None] * len(clips_all)
    # a clip that came from a My media video is restored as that library video (never twice): only clips that are not a library copy stay clips
    clips = [c for c, r in zip(clips_all, recs) if vidup.usable(r) and not (vids and (r or {}).get("src") == "media")]
    clips_gone = sum(1 for c, r in zip(clips_all, recs) if not vidup.usable(r))
    media = [m for m in (opts.get("media") or []) if isinstance(m, str)]
    from_library = {video_media_id(video_id, m) for m in lib_ids} | set(lib_ids)
    phone = sum(1 for m in media if m not in from_library)   # uploads from the phone: the server keeps them only for the video's own making
    gone = (len(asked) - len(items)) + clips_gone
    options = {k: opts[k] for k in DRAFT_OPTIONS if opts.get(k) is not None}
    return json_response(200, {"video_id": video_id, "status": status, "prompt": prompt, "options": options, "library_items": items, "library_picks": {m: p for m, p in picks.items() if m in found and p},
                               "clips": clips, "phone_photos": phone, "gone": gone, "total": len(asked) + len(clips_all) + phone, "complete": gone == 0 and phone == 0,
                               **({"deck_used": True} if item.get("deck") or opts.get("deck") else {})})


def plan_retry_input(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """R257 (docs/NO_HARD_STOPS_2026-11-30.md), a workflow step: after the backoff of a TEMPORARY failure of the Plan step, the input the workflow was started with, rebuilt from the stored request, with
    every photo given back (the Plan step may have consumed the uploads before it failed: `restore_media`: the upload, the kept copy, the library, the cleaned copies). The workflow then goes round from
    its entry, exactly as a resume of a planning failure does (the planner's checkpoint reads back what was already answered). Raises (the workflow marks the video failed, with the original error) when
    the request or its photos cannot be had. Only Step Functions invokes this."""
    video_id = str((event or {}).get("video_id") or "")
    item = _table().get_item(Key={"video_id": video_id}).get("Item") if video_id else None
    if not item or str(item.get("status") or "") not in recovery.MAKING:
        raise RuntimeError("the video is not being made")
    req = _load_request(item)
    if not req or item.get("deck") or req["options"].get("deck") or str(item.get("stage") or "").startswith("deck"):
        raise RuntimeError("no stored request to plan again from")
    user = str(item.get("user_id") or "")
    not_ready, options = restore_media(user, video_id, item, req, "en")
    if not_ready:
        raise RuntimeError("photos are not available")
    return exec_input.strip({"user_id": user, "video_id": video_id, "prompt": str(item.get("prompt") or ""), "usage_day": item.get("usage_day") or time.strftime("%Y-%m-%d", time.gmtime()), **reconcile_auto_length(item, options)})   # R353


def _execution_arn(item: Dict[str, Any]) -> Optional[str]:
    """The workflow run that is making this video now: `<video id>` for the first attempt, `<video id>-r<n>` after n retries."""
    arn = os.environ.get("STATE_MACHINE_ARN", "")
    if not arn or ":stateMachine:" not in arn:
        return None
    return arn.replace(":stateMachine:", ":execution:") + ":" + recovery.execution_name(item)   # <id>, <id>-r<n> after retries, -x<m> after resumes


def clear_published(user: str, video_id: str) -> int:
    """Best effort: the finished files of one video of one person (videos/<user>/<video>/: the MP4s of every revision, previews, the GIF, the cover and scenes/, the scene posters of R260). Nothing else is under that folder."""
    bucket, n = os.environ.get("ASSETS_BUCKET", ""), 0
    if not bucket or not user or any(bad in part for part in (user, video_id) for bad in ("/", "..")) or not video_id:
        return 0
    prefix = f"videos/{user}/{video_id}/"
    try:
        token = None
        while n < CLEAR_MAX_KEYS:
            res = _s3.list_objects_v2(Bucket=bucket, Prefix=prefix, **({"ContinuationToken": token} if token else {}))
            keys = [{"Key": o["Key"]} for o in res.get("Contents", [])]
            if keys:
                _s3.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
                n += len(keys)
            token = res.get("NextContinuationToken")
            if not token:
                break
    except Exception:   # noqa: BLE001
        logger.warning("VIDEO_DELETE_PUBLISHED_FAILED video=%s", video_id)
    return n


def render_started(item: Dict[str, Any]) -> bool:
    """True once money has gone into the render of this attempt (its chunks add `render_gbs` / `c_render` to the row): after that most of the cost of the video is spent and cannot be taken back."""
    def f(k: str) -> float:
        try:
            return float(item.get(k) or 0)
        except (TypeError, ValueError):
            return 0.0
    return f("c_render") > 0 or f("render_gbs") > 0


def _body(event: Dict[str, Any]) -> Dict[str, Any]:
    """The JSON body of a POST, {} when there is none or it is not an object (the cancel and resume routes took no body before R264)."""
    raw = (event or {}).get("body")
    try:
        data = json.loads(raw) if isinstance(raw, str) and raw.strip() else raw
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _mac(domain: str, value: str) -> str:
    return deletion.mac(domain, value)


def _finish_cancel(user: str, video_id: str, item: Dict[str, Any], *, keep: int, ledger_reason: str, detail: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """After the row is CANCELLED (the one conditional write is done by the caller): stop the workflow, give the credits back (`keep` stays with us), clear the working files, end the Making status.
    -> {refunded, kept}. Every step is best effort and logged: the row is cancelled either way."""
    arn = _execution_arn(item)
    if arn:
        try:
            _sfn.stop_execution(executionArn=arn, error="CANCELLED", cause="cancelled by the owner")
        except Exception as e:   # noqa: BLE001 - already ended or never started: the row is cancelled either way, and status writes of late steps are refused (generate_video/db.FROZEN_STATUSES)
            logger.warning("VIDEO_CANCEL_STOP %s video=%s", type(e).__name__, video_id)
    refunded = 0
    try:
        if detail:   # R264: what the receipt says about this stop (kind, kept, returned, per stage)
            _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET cancel_detail = :d", ExpressionAttributeValues={":d": json.dumps(detail, separators=(",", ":"))})
        refunded = wallet.refund_video(item, keep=keep, reason=ledger_reason)   # exactly once per attempt
    except Exception:   # noqa: BLE001
        logger.exception("VIDEO_CANCEL_REFUND_FAILED video=%s", video_id)
    clear_prefix(video_id)   # the working files; the photos stay for "Try again"
    try:   # the Making status is over
        from common import making
        attrs = [a for a in making.ATTRS if a in item]
        if attrs:
            _table().update_item(Key={"video_id": video_id}, UpdateExpression="REMOVE " + ", ".join(f"#a{i}" for i in range(len(attrs))),
                                 ConditionExpression="#s = :c", ExpressionAttributeNames={"#s": "status", **{f"#a{i}": a for i, a in enumerate(attrs)}}, ExpressionAttributeValues={":c": "CANCELLED"})
    except Exception:   # noqa: BLE001
        pass
    logger.info("VIDEO_CANCELLED video=%s refunded=%s kept=%s reason=%s", video_id, refunded, keep, ledger_reason)
    return {"refunded": refunded, "kept": keep}


def window_cancel(user: str, item: Dict[str, Any], *, why: str = "user") -> Optional[Dict[str, Any]]:
    """A FREE cancel of a row that is still in its grace window or held (R264): nothing paid has started, so the whole charge comes back (ledger reason `window_cancel`). One conditional write on the status
    decides (a second tap, or the check of the workflow racing the person: exactly one wins). -> {refunded, kept} or None when the row was no longer waiting."""
    video_id, status = str(item["video_id"]), str(item.get("status") or "")
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        _table().update_item(
            Key={"video_id": video_id}, UpdateExpression="SET #s = :c, cancelled_at = :now, cancel_reason = :why, #g.#st = :ex",
            ConditionExpression="user_id = :u AND #s = :was AND #g.#st IN (:a, :b) AND (attribute_not_exists(retries) OR retries = :n)",
            ExpressionAttributeNames={"#s": "status", "#g": "grace", "#st": "state"},
            ExpressionAttributeValues={":c": "CANCELLED", ":now": now, ":why": "window" if why == "user" else why, ":u": user, ":was": status, ":a": grace_mod.COUNTING, ":b": grace_mod.HELD, ":ex": grace_mod.EXPIRED if why != "user" else "cancelled",
                                       ":n": int(item.get("retries") or 0)})
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        return None
    return _finish_cancel(user, video_id, item, keep=0, ledger_reason="window_cancel", detail=stage_cancel.detail(item, 0, {}, True))


def _cancel_changed(item: Dict[str, Any], loc: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
    pv = stage_cancel.preview(item, loc, cfg, _mac)
    return json_response(409, {"code": "cancel_changed", "message": i18n.t("cancel.changed", loc), **_state(item), "preview": pv})


def cancel_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """POST /users/{user_id}/videos/{video_id}/cancel (docs/CREATE_API.md "Cancel a video"). Only the owner, only a video that is being made.
    Order: the row is moved to CANCELLED by ONE conditional write (two taps, or a tap racing the workflow's own end: exactly one wins); only the winner stops the
    workflow, refunds (wallet.refund_video is itself once-only, by the `refunded` flag on the row) and clears the working files. The photos are kept so "Try again" works.
    R264 (docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md): body `{"preview": true}` answers what stopping returns now (nothing changes); inside the grace window or a hold a cancel is FREE; on a row made with `grace`
    (pay_rules v3) while the knob `cancel_policy` is `staged`, a cancel keeps the credits of the work that has started (common/stage_cancel.py) and must carry the preview's `token`: if a stage started since, 409
    `cancel_changed` with the new preview. Every other row (released apps) gets the whole charge back, as ever."""
    loc = i18n.pick_locale(event)
    user, video_id, bad = _auth(event, loc)
    if bad:
        return bad
    pre = _body(event)
    if pre.get("action") == "experimental_refund":   # R277: the one-time goodwill refund of an experimental video rides on this route (the stack has no room for a new resource): common/experimental_refund.py
        from common import experimental_refund, free_grants
        headers = {str(k).lower(): v for k, v in ((event or {}).get("headers") or {}).items()}
        code, out = experimental_refund.route(user, video_id, pre, loc, tz=str(headers.get("x-timezone") or "").strip() or None, ctx=free_grants.context(event))
        return json_response(code, out, {"Cache-Control": "no-store"})
    item = _own_item(user, video_id)
    if not item:
        return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
    status = str(item.get("status") or "")
    if status == "CANCELLED":   # a second tap: the same answer, nothing is refunded again
        return json_response(200, {"message": "already cancelled", **_state(item), "refunded": 0})
    if status in ("COMPLETE", "FAILED", "REJECTED"):
        return json_response(409, {"code": "not_cancellable", "message": i18n.t("retry.cancel_not_making", loc), **_state(item)})
    cfg = plans.config()
    body = _body(event)
    item = grace_mod.settle(item, time.time()) if grace_mod.of(item) else item   # a window that has just ended is `started`: the cancel below is then a cancel of a running video
    if body.get("preview") is True:
        return json_response(200, {"video_id": video_id, **stage_cancel.preview(item, loc, cfg, _mac)})
    window = grace_mod.waiting(item)
    keep = 0
    if window:   # nothing paid has started: free, no token needed
        done = window_cancel(user, item)
        if done is not None:
            return json_response(200, {"message": "cancelled", "video_id": video_id, "status": "CANCELLED", "retries": int(item.get("retries") or 0), "refunded": done["refunded"], "window": True})
        cur = _own_item(user, video_id)   # the window ended (or the video moved) between the read and the write: look again, once
        if not cur:
            return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
        if str(cur.get("status") or "") == "CANCELLED":
            return json_response(200, {"message": "already cancelled", **_state(cur), "refunded": 0})
        return _cancel_changed(cur, loc, cfg) if stage_cancel.staged(cur, cfg) else json_response(409, {"code": "try_again", "message": i18n.t("retry.cancel_try_again", loc), **_state(cur)})
    if stage_cancel.staged(item, cfg):
        shown, why = stage_cancel.token_keep(item, body.get("token"), _mac)
        if shown is None or shown != stage_cancel.keep_for(item, cfg):
            return _cancel_changed(item, loc, cfg)   # no token, a token of another attempt, or a stage started since the sheet was drawn: the person sees the new number first
        keep = shown
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        _table().update_item(
            Key={"video_id": video_id}, UpdateExpression="SET #s = :c, cancelled_at = :now, cancel_reason = :why",
            ConditionExpression="user_id = :u AND #s = :was AND (attribute_not_exists(retries) OR retries = :n)", ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":c": "CANCELLED", ":now": now, ":why": "user", ":u": user, ":was": status, ":n": int(item.get("retries") or 0)})
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        cur = _own_item(user, video_id)   # it moved on while we looked: finished, failed, cancelled by another tap, or a later step of the making
        if not cur:
            return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
        if str(cur.get("status") or "") == "CANCELLED":
            return json_response(200, {"message": "already cancelled", **_state(cur), "refunded": 0})
        if str(cur.get("status") or "") in ("COMPLETE", "FAILED", "REJECTED"):
            return json_response(409, {"code": "not_cancellable", "message": i18n.t("retry.cancel_not_making", loc), **_state(cur)})
        return json_response(409, {"code": "try_again", "message": i18n.t("retry.cancel_try_again", loc), **_state(cur)})   # between two steps: the app sends it once more
    done = _finish_cancel(user, video_id, item, keep=keep, ledger_reason="cancelled", detail=stage_cancel.detail(item, keep, cfg, False) if item.get("pay_rules") == grace_mod.PAY_RULES else None)
    return json_response(200, {"message": "cancelled", "video_id": video_id, "status": "CANCELLED", "retries": int(item.get("retries") or 0), "refunded": done["refunded"], **({"kept": done["kept"]} if done["kept"] else {})})


EDIT_BUSY_S = 20 * 60   # an edit that started rendering less than this ago is still writing the video's files


def delete_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """DELETE /users/{user_id}/videos/{video_id} (docs/CREATE_API.md "Delete a video"). Only the owner. A finished video (COMPLETE) or one that did not finish (FAILED,
    CANCELLED, REJECTED): the row, its working files and its finished files go. A video that is being made is cancelled first (POST .../cancel). Never touches the
    person's uploads or their My media library (another bucket; nothing here can write to it)."""
    loc = i18n.pick_locale(event)
    user, video_id, bad = _auth(event, loc)
    if bad:
        return bad
    item = _own_item(user, video_id)
    if not item:   # also the answer to a second DELETE: the video is gone (ids cannot be probed, so "never existed" and "already deleted" look the same)
        return json_response(404, {"code": "not_found", "message": i18n.t("retry.not_found", loc)})
    status = str(item.get("status") or "")
    if status not in DELETABLE:   # being made: cancel it first, then it can be removed
        return json_response(409, {"code": "not_deletable", "message": i18n.t("retry.not_deletable", loc), **_state(item)})
    if status == "COMPLETE" and str(item.get("edit_state") or "") == "RENDERING" and int(item.get("edit_started_at") or 0) > time.time() - EDIT_BUSY_S:
        return json_response(409, {"code": "busy", "message": i18n.t("retry.delete_busy", loc), **_state(item)})   # an edit is rendering: its files are being written right now
    if status != "COMPLETE":
        try:
            wallet.refund_video(item)   # exactly once; a failed, cancelled or rejected video costs nothing. A finished video was delivered: deleting it refunds nothing
        except Exception:   # noqa: BLE001
            logger.exception("VIDEO_DELETE_REFUND_FAILED video=%s", video_id)
    try:
        share_revoke.revoke_item(item, strict=True)   # the shared link dies with the video (no-op when sharing is not set up). A failure keeps the video and its token: the same DELETE can be repeated
    except Exception:   # noqa: BLE001 - logged by revoke_item (SHARE_REVOKE_FAILED)
        return json_response(503, {"code": "share_revoke_failed", "message": i18n.t("retry.delete_unavailable", loc)})
    try:
        _table().delete_item(Key={"video_id": video_id}, ConditionExpression="user_id = :u AND #s = :was", ExpressionAttributeNames={"#s": "status"},
                             ExpressionAttributeValues={":u": user, ":was": status})
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":   # it was retried or edited in the meantime
            return json_response(409, {"code": "not_deletable", "message": i18n.t("retry.not_deletable", loc)})
        raise
    clear_prefix(video_id, keep_photos=False)   # a removed video keeps nothing, not even its copies of the photos
    clear_published(user, video_id)             # the MP4s, previews and GIF (also what a late step of a cancelled video may have left)
    return json_response(200, {"message": "deleted", "video_id": video_id})
