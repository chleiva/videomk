"""Long-video summarization, consumer API (R189 slice 3). One function behind the HTTP API of the `lv` stack (backend/lv_stack.py), every route behind the customer pool's token. The person is the token's `sub`: there is
no user id in the path.

  POST /long-videos/upload-slot  {size_bytes, content_type}                          -> 201 {upload_id, upload: {url, fields}, max_bytes}
  POST /long-videos/quote        {videos: [{upload_id, trim?} | {library_item_id, trim?} | {minutes, width?, height?, codec?, bit_depth?, has_audio?, size_bytes?, trim?}], render?}   -> {credits, videos, ok, issues, plan, max_video_minutes, max_video_minutes_allowed, balance, enough_credits, eta_*}
  POST /long-videos              {videos: [{upload_id | library_item_id, name?, trim?: {start_s, end_s}}], prompt?, target_seconds?, language?, mixed_languages?, render?, client_request_id}  (or header Idempotency-Key)  -> 202 {id, status, credits, eta_*}
  GET  /long-videos/{id}         -> {id, status, stage, progress, credits, eta_*, can_retry/retry_kind/user_message when failed, result when done}
  GET  /long-videos?limit=&cursor=  (R222)  the caller's own jobs, newest first (default 20, max 50), each in the compact shape of GET /long-videos/{id} + `source`; user index of the jobs table, partition = the token's sub  -> {items, next_cursor, limit}
  POST /long-videos/{id}/cancel  {delete_originals?}  (slice 4)  stops the execution, returns the credits of everything not finished (once), deletes the originals when asked        -> the job
  POST /long-videos/{id}/resume  (slice 4)  continues the failed videos of a job whose failure is temporary (failure_kinds "continue"); their credits are charged again; chunk results are reused  -> 202 the job
  POST /long-videos/upload-slot/parts     {upload_id, part_numbers}   (slice 4)  signed URLs for parts of a multipart upload (files over 5 GB, or `multipart: true` on the slot)
  POST /long-videos/upload-slot/complete  {upload_id, parts: [{part_number, etag}]}   closes the multipart upload
Refusals carry `code`: too_many_videos 400 (R230: more videos than the plan's total of photos and videos, max 300 for everybody), job_too_long 400 (R230: more than 10 hours of video in one job), library_item_not_found 404 / library_item_not_video 400 / library_item_not_ready 409 (R237: a My media video as the footage, `videos[i].library_item_id`; read in place, never copied), bad_trim 400 (R227: the trim of a video is empty, inverted, outside the video or under 5 seconds), plan_no_long_video 403 (R222: the plan has long videos switched off; quote, start and resume), bad_request 400, unreadable 400, too_big 413, plan_limit 403, insufficient_credits 402, free_not_available 402, daily_limit 429, paused 503, account_paused 403 (slice 4b: terminal, can_retry false, retry_kind none), not_ready 503, not_found 404, not_running 409, not_resumable 409, not_retryable 409.

What the answers never contain: any cost figure, margin, charge breakdown, bucket key or model name. The quote shows credits (an exact function of the lengths: 1 per started 5 minutes per video), the plan's limit, the balance and
how long it will take (never a made-up number: eta.py).
Order of a start (docs/LONG_VIDEO_STACK_PLAN.md section 5): checks -> job row (conditional) -> credits reserved (ONE invoke of the main launcher) -> Step Functions execution named by the job id. If the execution cannot start,
the credits go back at once and the row says `failed_to_start`. Nothing paid runs before this point.
"""
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from botocore.client import Config

from common import i18n, intake, lv_plan, ops_switches
from common.identity import extract_cognito_sub
from common import failure_kinds
from lv import credits as lvcredits, eta as lveta, jobs, library_source as lvlib, media, pricing, s3store, settle as lvsettle, trim as lvtrim

logger = logging.getLogger()
HEADERS = {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Locale,Idempotency-Key", "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
           "Cache-Control": "no-store"}
MAX_VIDEOS = lv_plan.MAX_VIDEOS   # R230: the technical backstop (it was 4); the account's own number comes from the plan (lv_plan.max_videos, knob photos_per_video_<plan>)
MAX_UPLOAD_BYTES = 5 * 1024 ** 3          # one presigned POST; larger files (or `multipart: true`) use the multipart flow below. The plan limit is 20 GB (pricing.MAX_FILE_BYTES).
MULTIPART_PART_BYTES = 64 * 1024 ** 2     # S3 allows 10,000 parts of 5 MiB to 5 GiB; 64 MiB parts make 20 GB = 313 parts, and a part that fails is a small retry
MULTIPART_MAX_URLS = 50                   # signed part URLs per call (each lives one hour: a slow link asks again for the next batch)
MULTIPART_STATE_S = 86400                 # the bucket aborts an unfinished multipart upload after 1 day (lifecycle)
MIME_EXT = {"video/mp4": "mp4", "video/quicktime": "mov", "video/x-matroska": "mkv", "video/webm": "webm", "video/x-m4v": "m4v"}
UPLOAD_ID = re.compile(r"^[0-9a-f]{32}\.(mp4|mov|mkv|webm|m4v)$")
PROMPT_MAX = 600
SIGNED_SECONDS = 3600
RESULT_KEPT_DAYS = 30
SWITCH = "stop_long_video"
_clients: Dict[str, Any] = {}


def s3c() -> Any:
    if "s3" not in _clients:
        import boto3
        _clients["s3"] = boto3.client("s3", region_name=os.environ.get("AWS_REGION") or "us-east-1", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _clients["s3"]


def sfn() -> Any:
    if "sfn" not in _clients:
        import boto3
        _clients["sfn"] = boto3.client("stepfunctions")
    return _clients["sfn"]


def table() -> Any:
    if "table" not in _clients:
        _clients["table"] = jobs.table()
    return _clients["table"]


def bucket() -> str:
    return os.environ["LV_BUCKET"]


def _resp(status: int, body: Optional[Dict[str, Any]] = None, extra: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    from common.http import _default
    return {"statusCode": status, "headers": {**HEADERS, **(extra or {})}, "isBase64Encoded": False, "body": "" if body is None else json.dumps(body, default=_default)}


def _err(status: int, code: str, key: str, loc: str, **p: Any) -> Dict[str, Any]:
    return _resp(status, {"code": code, "message": i18n.t(key, loc, **p)}, {"Content-Language": loc, **({"Retry-After": "300"} if status == 503 else {})})


def _body(event: Dict[str, Any]) -> Dict[str, Any]:
    try:
        raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            import base64
            raw = base64.b64decode(raw).decode("utf-8")
        b = json.loads(raw)
        return b if isinstance(b, dict) else {}
    except (ValueError, TypeError):
        return {}


def _stopped() -> bool:
    try:
        return ops_switches.state().get(SWITCH) is True
    except Exception:   # noqa: BLE001 - fails open, like every switch
        return False


def _account_paused(user: str, loc: str) -> Optional[Dict[str, Any]]:
    """The account-level safety pause, by the SAME rule and function the normal create flow uses (common/intake.paused -> common/safety.account_state: 3 standard stops in 24 h, a zero-tolerance stop or a staff hold).
    The stops of the long-video safety stage are recorded in the same table (safety.record_block), so they count towards it. Checked BEFORE any charge or paid step. A terminal, plain refusal: nothing to retry.
    Fails open (account_state never raises: an unreadable table never stops a paying person) and does nothing where SAFETY_TABLE is not set."""
    stopped = intake.paused(user, loc)
    if not stopped:
        return None
    body = {"code": "account_paused", "message": stopped["message"], "can_retry": False, "retry_kind": failure_kinds.NONE}
    return _resp(403, body, {"Content-Language": loc})


def _plan_refusal(held: Dict[str, Any], loc: str) -> Dict[str, Any]:
    """403 `plan_no_long_video` (R222): the person's plan has long videos switched off (knob lv_enabled_<plan> of the plans config). The shape of every plan refusal (plans.PlanError.body): `requires_plan` names the cheapest plan that has it."""
    return _resp(403, lv_plan.refusal(held, loc), {"Content-Language": loc})


def _clean_name(raw: Any) -> str:
    """The file name the app shows in the list (optional, sent as `name` of a video): printable text, one line, at most 120 characters."""
    if not isinstance(raw, str):
        return ""
    return re.sub(r"\s+", " ", "".join(ch for ch in raw if ch.isprintable() or ch.isspace())).strip()[:120]


def _num(v: Any, lo: float, hi: float) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= float(v) <= hi:
        return None
    return float(v)


def source_url(key: str) -> str:
    return s3store.presign_get(s3c(), bucket(), key, 900)


def probe_upload(user: str, upload_id: str) -> Dict[str, Any]:
    """Facts of an uploaded original (read where it lies, ranged reads). Raises LookupError (not there), ValueError (not a readable video)."""
    key = f"orig/{user}/{upload_id}"
    try:
        head = s3c().head_object(Bucket=bucket(), Key=key)
    except Exception as e:   # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            raise LookupError(key) from e
        raise
    size = int(head["ContentLength"])
    f = media.probe(source_url(key), size_bytes=size)
    if not f.get("has_video") or float(f.get("duration_s") or 0) < lv_plan.MIN_SOURCE_SECONDS:   # R227: under one second there is nothing to summarise
        raise ValueError("no picture or shorter than one second")
    return {"key": key, "size_bytes": size, "minutes": float(f["duration_s"]) / 60.0, "has_audio": bool(f["has_audio"]), "width": f.get("width"), "height": f.get("height"),
            "codec": f.get("codec"), "bit_depth": f.get("bit_depth"), "cls": pricing.video_class(f.get("width") or 0, f.get("height") or 0, f.get("codec") or "h264", f.get("bit_depth") or 8)}


def _library_error(e: "lvlib.LibraryItemError", loc: str) -> Dict[str, Any]:
    """R237: the honest answers for a My media video that cannot be the footage. 404 `library_item_not_found` (also another person's id, deleted, failed: one answer, nothing leaks), 400 `library_item_not_video` (a photo),
    409 `library_item_not_ready` (still being added or analysed: `retry_after_s`, `Retry-After`), 400 `unreadable` (no usable length)."""
    if e.code == lvlib.NOT_READY:
        return _resp(409, {"code": e.code, "message": i18n.t("lv.err.library_item_not_ready", loc), "retry_after_s": e.retry_after_s or lvlib.RETRY_AFTER_S}, {"Content-Language": loc, "Retry-After": str(e.retry_after_s or lvlib.RETRY_AFTER_S)})
    if e.code == lvlib.NOT_VIDEO:
        return _err(400, e.code, "lv.err.library_item_not_video", loc)
    if e.code == lvlib.NOT_FOUND:
        return _err(404, e.code, "lv.err.library_item_not_found", loc)
    if e.code == "unreadable":
        return _err(400, "unreadable", "lv.err.unreadable", loc)
    return _err(400, "bad_request", "lv.err.bad_request", loc)


def _cap_videos(held: Optional[Dict[str, Any]]) -> int:
    """Videos allowed in this job: the plan's number (as the launcher says it), never above the technical backstop; where the plan could not be read, the backstop (the launcher's reserve still enforces the plan's number)."""
    try:
        n = int((held or {}).get("max_videos") or 0)
    except (TypeError, ValueError):
        n = 0
    return min(MAX_VIDEOS, n) if n >= 1 else MAX_VIDEOS


def _facts_from_request(user: str, raw: Any, loc: str, max_videos: Optional[int] = None) -> Any:
    """[{facts}] for the videos of a quote or a start, or an error response. R227: `videos[i].trim = {start_s, end_s}` (any length) makes `minutes` the TRIMMED length (that is what is priced, limited and processed); `source_minutes` is
    the whole file and `trim` the validated range (400 `bad_trim` when it is empty, inverted, outside the video or under 5 seconds)."""
    if not isinstance(raw, list) or not raw:
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    cap = min(MAX_VIDEOS, max_videos or MAX_VIDEOS)
    if len(raw) > cap:   # R230: the real number and how many were picked, in the person's language
        return _err(400, "too_many_videos", "lv.err.too_many_videos", loc, max=cap, picked=len(raw))
    out: List[Dict[str, Any]] = []
    for v in raw:
        if not isinstance(v, dict):
            return _err(400, "bad_request", "lv.err.bad_request", loc)
        uid, lid = v.get("upload_id"), v.get("library_item_id")
        if lid is not None:   # R237: a video of My media. Exactly one source per video; the person is the token's sub (the main stack looks the item up in THEIR partition only)
            if uid is not None:
                return _err(400, "bad_request", "lv.err.bad_request", loc)
            try:
                item = lvlib.resolve(user, lid)
            except lvlib.LibraryItemError as e:
                return _library_error(e, loc)
            except lvcredits.CreditsUnavailable:
                logger.exception("LV_LIBRARY_UNAVAILABLE")
                return _err(503, "not_ready", "lv.err.not_ready", loc)
        elif uid is not None:
            if not isinstance(uid, str) or not UPLOAD_ID.match(uid):
                return _err(400, "bad_request", "lv.err.bad_request", loc)
            try:
                f = probe_upload(user, uid)
            except LookupError:
                return _err(404, "not_found", "lv.err.unreadable", loc)
            except ValueError:
                return _err(400, "unreadable", "lv.err.unreadable", loc)
            item = {**f, "upload_id": uid}
        else:
            m = _num(v.get("minutes"), lv_plan.MIN_SOURCE_SECONDS / 60.0, 24 * 60)   # a quote before the upload: the person says how long it is
            if m is None:
                return _err(400, "bad_request", "lv.err.bad_request", loc)
            item = {"minutes": m, "has_audio": v.get("has_audio") is not False, "size_bytes": int(_num(v.get("size_bytes"), 0, 1 << 50) or 0), "width": int(_num(v.get("width"), 0, 20000) or 0),
                    "height": int(_num(v.get("height"), 0, 20000) or 0), "codec": str(v.get("codec") or "h264")[:16], "bit_depth": int(_num(v.get("bit_depth"), 8, 16) or 8),
                    "cls": pricing.video_class(int(_num(v.get("width"), 0, 20000) or 0), int(_num(v.get("height"), 0, 20000) or 0), str(v.get("codec") or "h264"), int(_num(v.get("bit_depth"), 8, 16) or 8))}
        try:
            trim = lvtrim.parse(v.get("trim"), item["minutes"] * 60.0)
        except lvtrim.BadTrim:
            return _err(400, "bad_trim", "lv.err.bad_trim", loc)
        if trim:
            item = {**item, "source_minutes": item["minutes"], "minutes": (trim["end_s"] - trim["start_s"]) / 60.0, "trim": trim}
        out.append(item)
    total = sum(float(i["minutes"]) for i in out)
    if total > lv_plan.MAX_JOB_MINUTES + 1e-6:   # R230: the backstop that replaces "4 videos": by the minutes of video in the job, not by their number
        return _err(400, "job_too_long", "lv.err.job_too_long", loc, max=int(lv_plan.MAX_JOB_MINUTES // 60), hours=round(total / 60.0, 1))
    return out


def _eta(videos: List[Dict[str, Any]], render_out_min: float, loc: str) -> Dict[str, Any]:
    """The job's time: the videos run VIDEO_CONCURRENCY side by side, so many videos take waves (R230: it was the longest one, right for 4 videos and too short for 40). `lveta.job` sums the slowest of each wave."""
    ests = [lveta.estimate(v["minutes"], v.get("cls") or "1080p_h264", bool(v.get("has_audio", True)), render_out_min) for v in videos]
    best = lveta.job(ests)
    if not best:
        return {}
    out: Dict[str, Any] = {"eta_seconds_p50": best[0], "eta_seconds_p90": best[1], "eta_minutes": lveta.minutes_pair(best[0], best[1]), "eta_note": lveta.note(best[0], best[1], loc)}
    if best[0] >= lveta.LONG_FROM_S:
        out["eta_long"] = True
    return out


def _render_minutes(videos: List[Dict[str, Any]], target_s: Optional[float], render: bool) -> float:
    if not render:
        return 0.0
    from lv import passes
    return max(((min(target_s or passes.default_target(v["minutes"] * 60.0), v["minutes"] * 60.0) / 60.0) for v in videos), default=0.0)   # a summary is never longer than the (trimmed) video


# ------------------------------------------------------------------------------------------------ routes
def upload_slot(user: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    b = _body(event)
    size, ctype = b.get("size_bytes"), str(b.get("content_type") or "").split(";")[0].strip().lower()
    if isinstance(size, bool) or not isinstance(size, int) or size < 1000 or ctype not in MIME_EXT:
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    if size > pricing.MAX_FILE_BYTES:
        return _err(413, "too_big", "lv.err.too_big", loc)
    upload_id = f"{uuid.uuid4().hex}.{MIME_EXT[ctype]}"
    key = f"orig/{user}/{upload_id}"
    if b.get("multipart") is True or size > MAX_UPLOAD_BYTES:
        return _multipart_slot(user, upload_id, key, ctype, size, loc)
    post = s3c().generate_presigned_post(Bucket=bucket(), Key=key, Fields={"Content-Type": ctype}, Conditions=[{"Content-Type": ctype}, ["content-length-range", 1000, size]], ExpiresIn=3600)
    return _resp(201, {"upload_id": upload_id, "upload": post, "max_bytes": size, "expires_in": 3600, "kept_days": 7}, {"Content-Language": loc})


def _upload_row(user: str, upload_id: str) -> Optional[Dict[str, Any]]:
    if not isinstance(upload_id, str) or not UPLOAD_ID.match(upload_id):
        return None
    return jobs.get(table(), f"UP#{user}#{upload_id}")


def _multipart_slot(user: str, upload_id: str, key: str, ctype: str, size: int, loc: str) -> Dict[str, Any]:
    """The multipart flow for a big file: the slot creates the S3 multipart upload and remembers it (a row `UP#<user>#<upload id>` with a 1-day TTL: the person never handles the S3 upload id); then `upload-slot/parts` hands out
    signed part URLs and `upload-slot/complete` closes it. The file is then an ordinary `upload_id` for quote and start."""
    parts = -(-size // MULTIPART_PART_BYTES)
    mp = s3c().create_multipart_upload(Bucket=bucket(), Key=key, ContentType=ctype)
    now = int(time.time())
    table().put_item(Item={"job_id": f"UP#{user}#{upload_id}", "s3_upload_id": mp["UploadId"], "key": key, "size_bytes": size, "parts": parts, "part_size": MULTIPART_PART_BYTES, "content_type": ctype, "ttl": now + MULTIPART_STATE_S})
    return _resp(201, {"upload_id": upload_id, "multipart": {"part_size_bytes": MULTIPART_PART_BYTES, "parts": parts, "max_urls_per_call": MULTIPART_MAX_URLS, "url_expires_in": 3600}, "max_bytes": size,
                       "expires_in": MULTIPART_STATE_S, "kept_days": 7}, {"Content-Language": loc})


def upload_parts(user: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    b = _body(event)
    row = _upload_row(user, b.get("upload_id"))
    nums = b.get("part_numbers")
    if not row or not isinstance(nums, list) or not nums or len(nums) > MULTIPART_MAX_URLS or len(set(map(str, nums))) != len(nums) or any(isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= int(row["parts"]) for n in nums):
        return _err(400, "bad_request", "lv.err.bad_upload", loc)
    urls = [{"part_number": n, "url": s3c().generate_presigned_url("upload_part", Params={"Bucket": bucket(), "Key": row["key"], "UploadId": row["s3_upload_id"], "PartNumber": n}, ExpiresIn=3600)} for n in sorted(nums)]
    return _resp(200, {"upload_id": b["upload_id"], "urls": urls, "expires_in": 3600, "part_size_bytes": int(row["part_size"]), "parts": int(row["parts"])}, {"Content-Language": loc})


def upload_complete(user: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    b = _body(event)
    row = _upload_row(user, b.get("upload_id"))
    raw = b.get("parts")
    if not row or not isinstance(raw, list) or len(raw) != int(row["parts"]):
        return _err(400, "bad_request", "lv.err.bad_upload", loc)
    try:
        parts = sorted(({"PartNumber": int(p["part_number"]), "ETag": str(p["etag"])} for p in raw), key=lambda p: p["PartNumber"])
    except (KeyError, TypeError, ValueError):
        return _err(400, "bad_request", "lv.err.bad_upload", loc)
    if [p["PartNumber"] for p in parts] != list(range(1, int(row["parts"]) + 1)):
        return _err(400, "bad_request", "lv.err.bad_upload", loc)
    try:
        s3c().complete_multipart_upload(Bucket=bucket(), Key=row["key"], UploadId=row["s3_upload_id"], MultipartUpload={"Parts": parts})
    except Exception as e:   # noqa: BLE001 - a wrong ETag, a missing or too small part: the person starts the upload again
        if getattr(e, "response", {}).get("Error", {}).get("Code") in ("InvalidPart", "InvalidPartOrder", "EntityTooSmall", "NoSuchUpload"):
            return _err(400, "bad_request", "lv.err.bad_upload", loc)
        raise
    head = s3c().head_object(Bucket=bucket(), Key=row["key"])
    size = int(head["ContentLength"])
    if size > pricing.MAX_FILE_BYTES:
        s3c().delete_object(Bucket=bucket(), Key=row["key"])
        return _err(413, "too_big", "lv.err.too_big", loc)
    table().delete_item(Key={"job_id": f"UP#{user}#{b['upload_id']}"})
    return _resp(200, {"upload_id": b["upload_id"], "size_bytes": size, "kept_days": 7}, {"Content-Language": loc})


def quote(user: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    b = _body(event)
    held0 = lvcredits.plan_info(user)   # R230: how many videos this account's plan allows in one job
    facts = _facts_from_request(user, b.get("videos"), loc, _cap_videos(held0))
    if isinstance(facts, dict):
        return facts
    render = b.get("render") is not False
    try:
        chk = lvcredits.quote_check(user, [{k: v for k, v in f.items() if k in ("minutes", "has_audio", "size_bytes", "width", "height", "codec", "bit_depth")} for f in facts])
    except lvcredits.CreditsUnavailable:
        logger.exception("LV_QUOTE_UNAVAILABLE")
        return _err(503, "not_ready", "lv.err.not_ready", loc)
    if chk.get("code") == "plan_no_long_video":   # R222: a plan without long videos sees no price
        return _plan_refusal(chk, loc)
    q = chk["quote"]
    plan = chk.get("plan") or "free"
    rows = [{"minutes": round(r["minutes"], 2), "credits": r["credits"], **({"issues": r["issues"]} if r["issues"] else {}), **({"upload_id": f["upload_id"]} if f.get("upload_id") else {}), **({"library_item_id": f["library_item_id"]} if f.get("library_item_id") else {}),
             **({"trim": lvtrim.public(f["trim"]), "source_minutes": round(f["source_minutes"], 2)} if f.get("trim") else {})} for f, r in zip(facts, q["videos"])]
    limit_issues = [i for r in q["videos"] for i in r["issues"]]
    out = {"credits": q["credits"], "videos": rows, "ok": not limit_issues, "issues": limit_issues, "plan": plan, "max_video_minutes": pricing.PLAN_MAX_VIDEO_MIN.get(plan, pricing.PLAN_MAX_VIDEO_MIN["free"]),
           "max_video_minutes_allowed": pricing.limit_allowed_minutes(pricing.PLAN_MAX_VIDEO_MIN.get(plan, pricing.PLAN_MAX_VIDEO_MIN["free"])), "balance": chk.get("balance"), "unlimited": bool(chk.get("unlimited")), "enough_credits": chk.get("enough_credits"), "credit_rule": "1 credit per started 5 minutes of each video",
           **_eta(facts, _render_minutes(facts, _num(b.get("target_seconds"), 1, 3600), render), loc)}
    return _resp(200, out, {"Content-Language": loc})


def _idempotency(event: Dict[str, Any], body: Dict[str, Any]) -> str:
    h = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
    raw = h.get("idempotency-key") or body.get("client_request_id") or ""
    raw = str(raw).strip()
    return raw[:120] if re.match(r"^[A-Za-z0-9._:-]{8,120}$", raw) else ""


def start(user: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    if _stopped():
        return _err(503, "paused", "lv.err.paused", loc)
    b = _body(event)
    rid = _idempotency(event, b)
    if not rid:
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    job_id = jobs.job_id_for(user, rid)
    t = table()
    first = jobs.get(t, job_id)
    if first:   # a repeated start (a retry of the app, a double tap): the first job, nothing new is charged
        return _resp(200, {**jobs.view(first, loc), "duplicate": True}, {"Content-Language": loc})
    refused = _account_paused(user, loc)   # slice 4b: a paused account starts nothing (before the original is read, the job row and any charge)
    if refused:
        return refused
    held = lvcredits.plan_info(user)   # R222: the plan's switch and daily limit (plans config, runtime); None = could not be read: the old behaviour (the launcher's reserve still enforces the switch)
    if held and not held.get("enabled", True):
        return _plan_refusal(held, loc)
    facts = _facts_from_request(user, b.get("videos"), loc, _cap_videos(held))
    if isinstance(facts, dict):
        return facts
    prompt = str(b.get("prompt") or "").strip()[:PROMPT_MAX]
    target_s = _num(b.get("target_seconds"), 1, 3600) if b.get("target_seconds") is not None else None
    if b.get("target_seconds") is not None and target_s is None:
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    language = str(b.get("language") or "").strip()[:12]
    app_language = i18n.normalize(loc) or ""
    render = b.get("render") is not False
    names = [_clean_name(v.get("name")) if isinstance(v, dict) else "" for v in b.get("videos") or []]
    videos = [{"video_id": f"v{i + 1}", "key": f["key"], "minutes": f["minutes"], "cls": f["cls"], "has_audio": f["has_audio"], "size_bytes": f["size_bytes"], "credits": pricing.credits_for(f["minutes"]),
               **({"name": names[i]} if i < len(names) and names[i] else {}), **({"trim": f["trim"], "source_minutes": f["source_minutes"]} if f.get("trim") else {}),
               **({"source": "library", "library_item_id": f["library_item_id"]} if f.get("library_item_id") else {})} for i, f in enumerate(facts)]
    row = jobs.new_row(job_id, user, videos, prompt=prompt, target_s=target_s, language=language, app_language=app_language, mixed_languages=bool(b.get("mixed_languages")), render=render, locale=loc,
                       credits=sum(v["credits"] for v in videos), credit_mode=lvcredits.mode(), cap_usd=jobs.cap_for_videos(videos),
                       render_output_min=_render_minutes(facts, target_s, render))
    if not jobs.put_new(t, row):
        return _resp(200, {**jobs.view(jobs.get(t, job_id) or row, loc), "duplicate": True}, {"Content-Language": loc})
    limit = jobs.daily_limit(held.get("daily_jobs") if held else None)   # R222: by plan (Free 2, Pro 10, Max 30; the stack's LV_JOBS_PER_DAY, when set, is an upper bound)
    if not jobs.take_daily(t, user, limit):   # the per-person daily limit (slice 4): counted with one conditional write, so parallel requests cannot pass it together
        t.delete_item(Key={"job_id": job_id})
        wait = max(60, int((int(time.time() // 86400) + 1) * 86400 - time.time()))
        return _resp(429, {"code": "daily_limit", "message": i18n.t("lv.err.daily_limit", loc, limit=limit), "limit": limit, "resets_at": jobs.next_day_iso(), "resets_in_seconds": wait, **({"plan": held.get("plan")} if held and held.get("plan") else {})},
                     {"Content-Language": loc, "Retry-After": str(wait)})
    try:
        res = lvcredits.reserve(user, job_id, [{"video_id": v["video_id"], "minutes": v["minutes"], "size_bytes": v["size_bytes"], "has_audio": v["has_audio"], **{k: f.get(k) for k in ("width", "height", "codec", "bit_depth")}}
                                               for v, f in zip(videos, facts)], ctx=b.get("ctx") if isinstance(b.get("ctx"), dict) else None)
    except lvcredits.CreditsUnavailable:
        logger.exception("LV_RESERVE_UNAVAILABLE")
        t.delete_item(Key={"job_id": job_id})
        jobs.return_daily(t, user)
        return _err(503, "not_ready", "lv.err.not_ready", loc)
    if not res.get("ok"):
        t.delete_item(Key={"job_id": job_id})
        jobs.return_daily(t, user)
        code = res.get("code")
        if code == "plan_no_long_video":   # the switch was turned off between the plan check and the charge (or the plan check could not be read): nothing was charged
            return _plan_refusal(res, loc)
        if code == "too_many_videos":   # the plan's number, read again at the charge (R230)
            return _err(400, "too_many_videos", "lv.err.too_many_videos", loc, max=int(res.get("max_videos") or 0), picked=len(videos))
        if code == "plan_limit":
            worst = max(v["minutes"] for v in videos)
            return _resp(403, {"code": "plan_limit", "message": i18n.t("lv.err.plan_limit", loc, minutes=int(round(worst)), max=int(res.get("max_minutes") or 0)), "plan": res.get("plan"), "max_video_minutes": res.get("max_minutes"), "max_video_minutes_allowed": res.get("max_minutes_allowed") or pricing.limit_allowed_minutes(res.get("max_minutes") or 0),
                               "issues": res.get("issues") or []}, {"Content-Language": loc})
        if code == "free_not_available":   # the free credits exist but cannot be spent here (no device context, web, denied): a plain sentence, not the arithmetic of the credits
            return _resp(402, {"code": code, "message": i18n.t("lv.err.free_app_only" if res.get("reason") == "web" else "lv.err.free_not_available", loc), "balance": res.get("balance"), "needed": res.get("needed")}, {"Content-Language": loc})
        if code == "insufficient_credits":
            return _resp(402, {"code": code, "message": i18n.t("lv.err.credits", loc, needed=res.get("needed"), balance=res.get("balance")), "balance": res.get("balance"), "needed": res.get("needed")}, {"Content-Language": loc})
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    exec_input = {"job_id": job_id, "user_id": user, "locale": loc, "prompt": prompt, "target_s": target_s or 0, "language": language, "app_language": app_language, "mixed_languages": bool(b.get("mixed_languages")),
                  "render": render, "cap_usd": float(row["cap_usd"]), "credit_mode": lvcredits.mode(), "videos": [{"video_id": v["video_id"], "key": v["key"], "credits": v["credits"]} for v in videos]}
    try:
        r = sfn().start_execution(stateMachineArn=os.environ["STATE_MACHINE_ARN"], name=job_id, input=json.dumps(exec_input))
        jobs.set_job(t, job_id, execution_arn=r["executionArn"], last_start_at=jobs.now_iso())
    except Exception as e:   # noqa: BLE001 - the credits go back at once (once, by the launcher's own marker)
        if getattr(e, "response", {}).get("Error", {}).get("Code") != "ExecutionAlreadyExists":
            logger.exception("LV_START_FAILED")
            for v in videos:
                try:
                    lvcredits.settle(user, job_id, v["video_id"], v["credits"], "failed_to_start")
                except Exception:   # noqa: BLE001
                    logger.exception("LV_START_REFUND_FAILED job=%s video=%s", job_id, v["video_id"])
            jobs.set_job(t, job_id, state="failed", stage="failed", error_code="START_FAILED", credits_refunded=row["credits"], settled=True)
            jobs.return_daily(t, user)
            return _resp(500, {"code": "start_failed", "message": i18n.t("create.start_failed", loc), "id": job_id}, {"Content-Language": loc})
    cur = jobs.get(t, job_id) or row
    return _resp(202, {**jobs.view(cur, loc), **_eta(facts, _render_minutes(facts, target_s, render), loc)}, {"Content-Language": loc})


def _result_block(row: Dict[str, Any]) -> Dict[str, Any]:
    vids = []
    for v in row.get("videos") or []:
        st = (row.get("vids") or {}).get(v["video_id"]) or {}
        if st.get("result_key"):
            item: Dict[str, Any] = {"video_id": v["video_id"], "status": st.get("status"), "result_url": s3store.presign_get(s3c(), bucket(), st["result_key"], SIGNED_SECONDS)}
            if st.get("output_key"):
                item["summary_video_url"] = s3store.presign_get(s3c(), bucket(), st["output_key"], SIGNED_SECONDS)
            vids.append(item)
    return {"videos": vids, "kept_days": RESULT_KEPT_DAYS, "expires_in": SIGNED_SECONDS}


def get_job(user: str, job_id: str, loc: str) -> Dict[str, Any]:
    row = jobs.get(table(), job_id) if re.match(r"^[0-9a-f-]{36}$", job_id or "") else None
    if not row or row.get("user_id") != user:
        return _err(404, "not_found", "lv.err.not_found", loc)
    out = jobs.view(row, loc)
    if row.get("state") in ("done", "degraded"):
        out["result"] = _result_block(row)
    return _resp(200, out, {"Content-Language": loc})


def _list_item(row: Dict[str, Any], loc: str, now: float) -> Dict[str, Any]:
    """One job of the list: the answer of GET /long-videos/{id} (jobs.view, no cost, no keys) plus `source` ({videos, minutes, name?}) and the start of the request text; for a finished job `result` with signed links, or
    `{expired: true}` once the results are gone (kept 30 days). Nothing large: no progress detail beyond the view, no transcript, no cut list."""
    out = jobs.view(row, loc)
    vids = row.get("videos") or []
    out["source"] = {"videos": len(vids), "minutes": round(sum(float(v.get("minutes") or 0) for v in vids), 2), **({"name": vids[0]["name"]} if vids and vids[0].get("name") else {}),
                     **({"trimmed": True} if any(v.get("trim") for v in vids) else {}), **({"library": True} if any(v.get("source") == "library" for v in vids) else {})}   # R227: `minutes` is the length that was priced (the trimmed length when a video was trimmed)
    if row.get("prompt"):
        out["prompt"] = str(row["prompt"])[:140]
    if row.get("state") in ("done", "degraded"):
        try:
            age_days = (now - datetime.strptime(str(row.get("created_at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()) / 86400.0
        except ValueError:
            age_days = 0.0
        out["result"] = {"expired": True, "kept_days": RESULT_KEPT_DAYS} if age_days >= RESULT_KEPT_DAYS else _result_block(row)
    return out


def list_jobs(user: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    """GET /long-videos?limit=&cursor= (R222): the caller's own jobs, newest first. The person is the token's sub (the partition of the user index); the cursor only says where to continue inside the caller's own rows, is bound to the
    caller by an HMAC and is refused (400) when it is malformed, altered or another person's. limit 1 to 50 (default 20; a bigger number is 50)."""
    q = (event or {}).get("queryStringParameters") or {}
    limit = jobs.LIST_DEFAULT
    if q.get("limit") not in (None, ""):
        try:
            limit = int(str(q["limit"]).strip())
        except ValueError:
            return _err(400, "bad_request", "lv.err.bad_request", loc)
        if limit < 1:
            return _err(400, "bad_request", "lv.err.bad_request", loc)
        limit = min(limit, jobs.LIST_MAX)
    pos = None
    if q.get("cursor") not in (None, ""):
        pos = jobs.decode_cursor(user, q["cursor"])
        if pos is None:
            return _err(400, "bad_cursor", "lv.err.bad_cursor", loc)
    rows, nxt = jobs.list_for_user(table(), user, limit, pos)
    now = time.time()
    return _resp(200, {"items": [_list_item(r, loc, now) for r in rows], "next_cursor": jobs.encode_cursor(user, nxt["created_at"], nxt["job_id"]) if nxt else None, "limit": limit}, {"Content-Language": loc})


def _own_job(user: str, job_id: str) -> Optional[Dict[str, Any]]:
    row = jobs.get(table(), job_id) if re.match(r"^[0-9a-f-]{36}$", job_id or "") else None
    return row if row and row.get("user_id") == user else None


def _delete_originals(row: Dict[str, Any]) -> int:
    """Deletes the job's OWN uploaded originals (`orig/<user>/...` of the work bucket). A My media video (R237: `source: library`, a key under `v/`) is the person's library: it is never deleted here, whatever the request says
    (checked twice: by the row and by the shape of the key, which must be one of this person's own work-bucket originals)."""
    n = 0
    for v in row.get("videos") or []:
        if v.get("source") == "library" or not lvlib.own_original(str(row.get("user_id") or ""), v.get("key")):
            continue
        try:
            s3c().delete_object(Bucket=bucket(), Key=v["key"])
            n += 1
        except Exception:   # noqa: BLE001
            logger.exception("LV_DELETE_ORIGINAL_FAILED job=%s video=%s", row.get("job_id"), v.get("video_id"))
    return n


def cancel(user: str, job_id: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    """Stops the execution, gives back the credits of every video that did not finish (once: the same settle as every other end), and deletes the originals when asked. A finished job has nothing to cancel (409), but
    `delete_originals` still deletes its originals."""
    row = _own_job(user, job_id)
    if not row:
        return _err(404, "not_found", "lv.err.not_found", loc)
    delete = _body(event).get("delete_originals") is True
    t = table()
    if row.get("state") not in ("queued", "running") or row.get("settled"):
        if delete:
            return _resp(200, {**jobs.view(row, loc), "originals_deleted": _delete_originals(row)}, {"Content-Language": loc})
        return _err(409, "not_running", "lv.err.not_running", loc)
    try:   # the mark comes first: from here no stage may reopen the job (jobs.NOT_CLOSED) and the settle reads it
        t.update_item(Key={"job_id": job_id}, UpdateExpression="SET cancel_requested = :t, cancelled_at = :n", ConditionExpression="attribute_not_exists(settled)", ExpressionAttributeValues={":t": True, ":n": jobs.now_iso()})
    except Exception as e:   # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return _err(409, "not_running", "lv.err.not_running", loc)
        raise
    if row.get("execution_arn"):
        try:
            sfn().stop_execution(executionArn=row["execution_arn"], error="Cancelled", cause="cancelled by the person")
        except Exception as e:   # noqa: BLE001 - an execution that already ended is fine
            if getattr(e, "response", {}).get("Error", {}).get("Code") not in ("ExecutionDoesNotExist", "ExecutionAlreadyStopped", "InvalidArn"):
                logger.exception("LV_STOP_FAILED job=%s", job_id)
    lvsettle.run(t, job_id, cancelled=True)
    out = jobs.view(jobs.get(t, job_id) or row, loc)
    if delete:
        out["originals_deleted"] = _delete_originals(row)
    return _resp(200, out, {"Content-Language": loc})


def resume(user: str, job_id: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    """Continues the failed videos of a settled job whose failure failure_kinds calls temporary ("continue"). Their credits were returned when the job failed, so they are charged AGAIN (same price, under their own charge id
    `<job>~r<n>`); the chunk results of the file are still stored, so only what did not finish is paid for again. Order: lock -> original still there -> credits -> row reopened -> execution `<job>-r<n>`."""
    if _stopped():
        return _err(503, "paused", "lv.err.paused", loc)
    refused = _account_paused(user, loc)   # slice 4b: a resume charges again and runs paid steps, so a paused account cannot resume either
    if refused:
        return refused
    held = lvcredits.plan_info(user)   # R222: a resume charges again, so a plan with long videos switched off cannot resume either
    if held and not held.get("enabled", True):
        return _plan_refusal(held, loc)
    row = _own_job(user, job_id)
    if not row:
        return _err(404, "not_found", "lv.err.not_found", loc)
    t = table()
    if row.get("state") in ("queued", "running"):
        return _err(409, "not_resumable", "lv.err.not_resumable", loc)
    if row.get("state") not in ("failed", "degraded"):
        return _err(409, "not_resumable", "lv.err.not_resumable", loc)
    if not row.get("settled"):
        return _err(409, "still_settling", "lv.err.still_settling", loc)
    ids = jobs.resumable_videos(row)
    if not ids:
        ff = jobs.failure_fields(row, loc)
        return _resp(409, {"code": "not_retryable", "message": ff.get("user_message") or i18n.t("lv.err.not_resumable", loc), "can_retry": ff.get("can_retry", False), "retry_kind": ff.get("retry_kind", failure_kinds.NONE)}, {"Content-Language": loc})
    n = int(float(row.get("resumes") or 0)) + 1
    try:
        t.update_item(Key={"job_id": job_id}, UpdateExpression="SET resume_lock = :t", ConditionExpression="settled = :t AND attribute_not_exists(resume_lock)", ExpressionAttributeValues={":t": True})
    except Exception as e:   # noqa: BLE001 - a second tap at the same moment
        if getattr(e, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return _err(409, "still_settling", "lv.err.still_settling", loc)
        raise

    def unlock() -> None:
        try:
            t.update_item(Key={"job_id": job_id}, UpdateExpression="REMOVE resume_lock")
        except Exception:   # noqa: BLE001
            logger.exception("LV_RESUME_UNLOCK_FAILED job=%s", job_id)

    again = [v for v in row["videos"] if v["video_id"] in ids]
    for v in again:   # the original must still be there (7 days): else say so before anything is charged
        if v.get("source") == "library":   # R237: a My media video is looked up again by the main stack (the item may have been deleted since); this function has no access to the media bucket
            try:
                lvlib.resolve(user, v.get("library_item_id"))
            except lvlib.LibraryItemError as e:
                unlock()
                if e.code == lvlib.NOT_READY:
                    return _library_error(e, loc)
                return _resp(409, {"code": "source_missing", "message": i18n.t("fail.lv_library_gone", loc), "can_retry": False, "retry_kind": failure_kinds.EDIT}, {"Content-Language": loc})
            except lvcredits.CreditsUnavailable:
                unlock()
                return _err(503, "not_ready", "lv.err.not_ready", loc)
            continue
        try:
            s3c().head_object(Bucket=bucket(), Key=v["key"])
        except Exception as e:   # noqa: BLE001
            unlock()
            if getattr(e, "response", {}).get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return _resp(409, {"code": "source_missing", "message": i18n.t("fail.lv_expired", loc), "can_retry": False, "retry_kind": failure_kinds.EDIT}, {"Content-Language": loc})
            raise
    ref = f"{job_id}~r{n}"
    body = _body(event)
    try:
        res = lvcredits.reserve(user, ref, [{"video_id": v["video_id"], "minutes": float(v["minutes"]), "size_bytes": int(v.get("size_bytes") or 0), "has_audio": bool(v.get("has_audio", True))} for v in again],
                                ctx=body.get("ctx") if isinstance(body.get("ctx"), dict) else None)
    except lvcredits.CreditsUnavailable:
        logger.exception("LV_RESUME_RESERVE_UNAVAILABLE")
        unlock()
        return _err(503, "not_ready", "lv.err.not_ready", loc)
    if not res.get("ok"):
        unlock()
        code = res.get("code")
        if code == "free_not_available":
            return _resp(402, {"code": code, "message": i18n.t("lv.err.free_app_only" if res.get("reason") == "web" else "lv.err.free_not_available", loc), "balance": res.get("balance"), "needed": res.get("needed")}, {"Content-Language": loc})
        if code == "insufficient_credits":
            return _resp(402, {"code": code, "message": i18n.t("lv.err.credits", loc, needed=res.get("needed"), balance=res.get("balance")), "balance": res.get("balance"), "needed": res.get("needed")}, {"Content-Language": loc})
        if code == "plan_no_long_video":
            return _plan_refusal(res, loc)
        if code == "plan_limit":
            return _err(403, "plan_limit", "lv.err.plan_limit", loc, minutes=int(round(max(float(v["minutes"]) for v in again))), max=int(res.get("max_minutes") or 0))
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    cap = jobs.resume_cap_usd(row, ids)
    jobs.reset_for_resume(t, job_id, ids, n, cap)
    exec_input = {"job_id": job_id, "user_id": user, "locale": row.get("locale") or loc, "prompt": row.get("prompt") or "", "target_s": float(row.get("target_s") or 0), "language": row.get("language") or "", "app_language": row.get("app_language") or "",
                  "mixed_languages": bool(row.get("mixed_languages")), "render": bool(row.get("render")), "cap_usd": cap, "credit_mode": row.get("credit_mode") or lvcredits.mode(),
                  "videos": [{"video_id": v["video_id"], "key": v["key"], "credits": int(float(v["credits"]))} for v in again]}
    try:
        r = sfn().start_execution(stateMachineArn=os.environ["STATE_MACHINE_ARN"], name=f"{job_id}-r{n}", input=json.dumps(exec_input))
        jobs.set_job(t, job_id, execution_arn=r["executionArn"])
    except Exception as e:   # noqa: BLE001 - the new charge goes back at once, the job returns to failed
        if getattr(e, "response", {}).get("Error", {}).get("Code") != "ExecutionAlreadyExists":
            logger.exception("LV_RESUME_START_FAILED")
            for v in again:
                try:
                    jobs.set_video(t, job_id, v["video_id"], status="failed", stage="failed", failure_code="START_FAILED")
                except Exception:   # noqa: BLE001
                    pass
            lvsettle.run(t, job_id)
            return _resp(500, {"code": "start_failed", "message": i18n.t("create.start_failed", loc), "id": job_id}, {"Content-Language": loc})
    return _resp(202, {**jobs.view(jobs.get(t, job_id) or row, loc), "resumed": True}, {"Content-Language": loc})


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    loc = i18n.pick_locale(event)
    user = extract_cognito_sub(event)
    if not user:
        return _resp(401, {"message": i18n.t("err.unauthorized", loc)})
    route = str((event or {}).get("routeKey") or "")
    try:
        if route == "POST /long-videos/upload-slot":
            return upload_slot(user, event, loc)
        if route == "POST /long-videos/upload-slot/parts":
            return upload_parts(user, event, loc)
        if route == "POST /long-videos/upload-slot/complete":
            return upload_complete(user, event, loc)
        if route == "POST /long-videos/{id}/cancel":
            return cancel(user, str(((event or {}).get("pathParameters") or {}).get("id") or ""), event, loc)
        if route == "POST /long-videos/{id}/resume":
            return resume(user, str(((event or {}).get("pathParameters") or {}).get("id") or ""), event, loc)
        if route == "POST /long-videos/quote":
            return quote(user, event, loc)
        if route == "POST /long-videos":
            return start(user, event, loc)
        if route == "GET /long-videos":
            return list_jobs(user, event, loc)
        if route == "GET /long-videos/{id}":
            return get_job(user, str(((event or {}).get("pathParameters") or {}).get("id") or ""), loc)
    except Exception:   # noqa: BLE001
        logger.exception("LV_API_ERROR route=%s", route)
        return _resp(500, {"message": i18n.t("err.internal", loc) if "err.internal" in i18n.EN else "error"})
    return _resp(404, {"code": "not_found", "message": i18n.t("lv.err.not_found", loc)})
