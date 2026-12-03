"""RAW videos in My media (docs/MEDIA_VIDEOS_RAW_2026-11-29.md): the library stores the file as the person has it, exactly like a photo.

This module is the shared core of the add flow. Three callers use it:
  * the library API (main stack):   `init_upload`, `complete`, `status`            -> slot (presigned POST, or multipart), the real size, start the work, answer the poll
  * the vidup analysis worker:      `mark_ready`, `mark_rejected`, `mark_failed`    -> the outcome of the work done at add (poster, facts, the silent verdict)
  * the library delete paths and the sweeper: `forget`, `sweep`, `drop_prepared`   -> every file, row and prepared clip of a video, and the uploads nobody finished

Rows (see the doc): `m#<id>` with `kind: "video"`, `raw: true` and `st` pending -> processing -> ready | failed | rejected. The caps are reserved when the slot is given (`reserve_video`),
so parallel adds cannot pass them; the reservation comes back on rejection, abandon and delete. Everything is looked up under the caller's own partition; no client value is ever a key.
"""
import datetime
import hashlib
import logging
import math
import os
import time
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from common import i18n, plans, upload_optimise
from common import library as lib
from common import library_video as LV
from common import vidup as V

logger = logging.getLogger()

MAX_FILE_BYTES = LV.MAX_FILE_BYTES   # one file (20 GB since R216, was 2 GB)
MIN_BYTES = 1000
MAX_SECONDS = LV.MAX_SECONDS         # measured by the worker on the container (4 hours since R216, was 10 minutes)
POST_MAX = 100_000_000               # up to this a single presigned POST; larger is multipart
PART_SIZE = 32 * 1024 * 1024
BIG_PART_SIZE = 64 * 1024 * 1024     # R216: files over BIG_FROM use bigger parts, so a 20 GB file is 299 links, not 597 (one answer stays small, an app makes fewer calls)
BIG_FROM = 2 * 1024 ** 3
MAX_LINKS_PER_ANSWER = 2000          # a bulk answer carries every part link (about 1.5 KB each); Lambda's response limit is 6 MB. Items beyond this get `batch_full` and are asked again
UPLOAD_SECONDS = 2 * 3600            # links are signed with the function's temporary credentials: a long upload resumes with a fresh link (same hash, `parts_done`)
LINK_SECONDS = 3600                  # the original for playback (a player makes new ranged requests while it plays)
DAILY_ADDS = int(os.environ.get("LIBRARY_VIDEO_ADDS_PER_DAY", "1000"))   # R241: was 300 (owner: no restrictions on uploading videos)   # the abuse ceiling per account and day (not a Create clip cap): a bulk of 100 is normal, a loop of thousands is not
MAX_BATCH = 50                       # items in one slot request / one status poll
UPLOAD_RESERVE_USD = 0.01            # reserved against the day's global ceiling when the work starts; settled to the real cost
PENDING_MAX_S = 12 * 3600            # an upload nobody finished (the app was closed): space and counters come back
PROCESSING_MAX_S = 2 * 3600          # the worker died (a bulk may wait in the function's queue for a while: throttled events are retried by Lambda): the video becomes `failed` (retry = complete again)
DONE_MAX_S = 24 * 3600               # `failed` and `rejected` rows are removed after a day
USED_SECONDS = int(V.USED_SECONDS)   # the code default; the live value is V.used_seconds() (the knob `video_clip_seconds`)
MIME_EXT = {"video/mp4": "mp4", "video/x-m4v": "mp4", "video/quicktime": "mov", "video/webm": "webm"}
EXT_TYPE = {"mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
EXT_FORMAT = {"mp4": "mov", "mov": "mov", "webm": "matroska"}   # the forced input format for ffmpeg (never guessed from the bytes)
IT = "INTELLIGENT_TIERING"
KEEP_CACHE = "private, max-age=31536000, immutable"
FP_BLOCK = 4 * 1024 * 1024
PROCESSING, PENDING, READY, FAILED, REJECTED = "processing", "pending", "ready", "failed", "rejected"


def is_raw(it: Optional[Dict[str, Any]]) -> bool:
    return bool(it and it.get("kind") == "video" and it.get("raw") is True)


# ----------------------------------------------------------------------------- keys
def original_key(user: str, mid: str, ext: str) -> str:
    if ext not in EXT_TYPE:
        raise lib.LibraryError(400, "invalid extension")
    return f"v/{lib.check_user(user)}/{lib.check_id(mid)}/original.{ext}"


def poster_key(user: str, mid: str) -> str:
    return f"v/{lib.check_user(user)}/{lib.check_id(mid)}/poster.jpg"       # 720 px; the 360 px tile is lib.thumb_key (the photos' own)


def object_keys(user: str, mid: str, it: Dict[str, Any]) -> List[str]:
    return [lib.thumb_key(user, mid), poster_key(user, mid), original_key(user, mid, str(it.get("ext") or "mp4"))]


def _lam():
    return lib._get("lam", lambda: __import__("boto3").client("lambda"))


def _iso_epoch(iso: Any) -> float:
    try:
        return lib._epoch(str(iso))
    except ValueError:
        return 0.0


# ----------------------------------------------------------------------------- the caps, reserved atomically
def reserve_video(user: str, size: int, limit_bytes: int, cap_items: int, cap_bytes: int) -> bool:
    """Reserve one video of `size` bytes against the library's bytes AND the plan's video number and video bytes, in one conditional update (parallel adds cannot pass the caps)."""
    if size > limit_bytes or size > cap_bytes or cap_items < 1:
        return False
    try:
        lib.table().update_item(
            Key={"user_id": user, "sk": "stats"}, UpdateExpression="ADD used :s, nv :one, vb :s",
            ConditionExpression="(attribute_not_exists(used) OR used <= :mu) AND (attribute_not_exists(nv) OR nv < :cn) AND (attribute_not_exists(vb) OR vb <= :mv)",
            ExpressionAttributeValues={":s": size, ":one": 1, ":mu": limit_bytes - size, ":cn": cap_items, ":mv": cap_bytes - size})
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False


def release_video(user: str, size: int, transient: bool = False) -> None:
    if transient:   # R251: a transient video was reserved against its own counter (`tb`), never the library's
        lib.table().update_item(Key={"user_id": user, "sk": "stats"}, UpdateExpression="ADD tb :d", ExpressionAttributeValues={":d": -int(size)})
        return
    lib.table().update_item(Key={"user_id": user, "sk": "stats"}, UpdateExpression="ADD used :d, nv :n, vb :d", ExpressionAttributeValues={":d": -int(size), ":n": -1})


# ----------------------------------------------------------------------------- R251: the transient video (a phone video of ANY length attached to ONE Create)
TRANSIENT_DAYS = 7          # default of the knob `transient_video_days`: removed this many days after it was last used (or added, when it was never used)
TRANSIENT_GB = 20           # default of the knob `transient_video_gb`: the bytes of an account's transient videos at once (their own counter, NOT the library's storage and NOT the plan's video caps)
TRANSIENT_PEND = "t"        # the sparse `pend` value of a ready transient video: the hourly sweeper finds them through the same index as unfinished uploads


def transient_days(cfg: Optional[Dict[str, Any]] = None) -> int:
    try:
        return int((plans.config() if cfg is None else cfg).get("transient_video_days") or TRANSIENT_DAYS)
    except Exception:   # noqa: BLE001
        return TRANSIENT_DAYS


def transient_cap_bytes(cfg: Optional[Dict[str, Any]] = None) -> int:
    try:
        return int((plans.config() if cfg is None else cfg).get("transient_video_gb") or TRANSIENT_GB) * lib.GB
    except Exception:   # noqa: BLE001
        return TRANSIENT_GB * lib.GB


def reserve_transient(user: str, size: int, cap_bytes: int) -> bool:
    """Reserve `size` bytes against the account's TRANSIENT counter in one conditional update (parallel adds cannot pass the cap)."""
    if size > cap_bytes:
        return False
    try:
        lib.table().update_item(Key={"user_id": user, "sk": "stats"}, UpdateExpression="ADD tb :s", ConditionExpression="attribute_not_exists(tb) OR tb <= :room", ExpressionAttributeValues={":s": size, ":room": cap_bytes - size})
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False


def touch_use(user: str, mid: str, it: Optional[Dict[str, Any]] = None) -> None:
    """A transient video was used by a Create: its clock starts again (`created` is the sort key of the sweeper's index, here the time of last use). Best effort; nothing for a library video."""
    if it is not None and not it.get("transient"):
        return
    try:
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET created = :n", ConditionExpression="transient = :t AND st = :r", ExpressionAttributeValues={":n": lib.now_iso(), ":t": True, ":r": READY})
    except ClientError as e:
        # R292: best effort means it never stops a Create. The launcher may only READ the media table, so this write was refused there (AccessDenied) and the error
        # went up: every Create with a phone video attached straight from the phone answered 500 and the app waited and tried again (owner, 30 Nov).
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            logger.warning("RAW_TOUCH_USE_SKIPPED %s", e.response["Error"]["Code"])
    except Exception:   # noqa: BLE001
        logger.exception("RAW_TOUCH_USE_FAILED")


# ----------------------------------------------------------------------------- the slot
def part_size(size: int) -> int:
    """The part length of a multipart upload of `size` bytes (a pure function of the size: a resumed slot always has the same parts)."""
    return BIG_PART_SIZE if size > BIG_FROM else PART_SIZE


def link_count(size: int) -> int:
    """How many part links a file of `size` bytes needs (0 for a single presigned POST)."""
    return 0 if size <= POST_MAX else max(1, math.ceil(size / part_size(size)))


def _instructions(user: str, mid: str, ext: str, ctype: str, size: int, mpu: Optional[str]) -> Dict[str, Any]:
    key = original_key(user, mid, ext)
    if not mpu:
        post = lib.s3().generate_presigned_post(Bucket=lib.bucket(), Key=key, Fields={"Content-Type": ctype, "x-amz-storage-class": IT},
                                                Conditions=[{"Content-Type": ctype}, {"x-amz-storage-class": IT}, ["content-length-range", size, size]], ExpiresIn=UPLOAD_SECONDS)
        return {"type": "post", "url": post["url"], "fields": post["fields"]}
    ps = part_size(size)
    n = max(1, math.ceil(size / ps))
    parts = []
    for i in range(1, n + 1):
        length = ps if i < n else size - ps * (n - 1)
        # the part's exact length is part of the signature: no part can be larger than the slot says, so the object can never be larger than the size that was reserved
        url = lib.s3().generate_presigned_url("upload_part", Params={"Bucket": lib.bucket(), "Key": key, "UploadId": mpu, "PartNumber": i, "ContentLength": length}, ExpiresIn=UPLOAD_SECONDS)
        parts.append({"n": i, "url": url, "bytes": length})
    return {"type": "multipart", "part_size": ps, "parts": parts}


def _upload_answer(user: str, row: Dict[str, Any]) -> Dict[str, Any]:
    mid, size = row["sk"][2:], int(row["size_b"])
    out = {"status": "upload", "id": mid, "upload": _instructions(user, mid, str(row["ext"]), str(row["ct"]), size, row.get("mpu")), "expires_in": UPLOAD_SECONDS}
    if row.get("mpu"):   # a resumed upload: what already arrived
        try:
            done, marker = [], None
            while True:
                res = lib.s3().list_parts(Bucket=lib.bucket(), Key=original_key(user, mid, str(row["ext"])), UploadId=row["mpu"], **({"PartNumberMarker": marker} if marker else {}))
                done += [{"n": int(p["PartNumber"]), "bytes": int(p["Size"]), "etag": p["ETag"]} for p in res.get("Parts", [])]
                marker = res.get("NextPartNumberMarker")
                if not res.get("IsTruncated"):
                    break
            out["parts_done"] = done
        except ClientError:
            out["parts_done"] = []
    return out


def _known(user: str, sha: str) -> Optional[Tuple[Dict[str, Any], Optional[Dict[str, Any]]]]:
    """(pointer, owner row) of a hash already in this person's library; a pointer whose video is gone is removed."""
    found = lib.table().get_item(Key={"user_id": user, "sk": f"h#{sha}"}).get("Item")
    if not found:
        return None
    owner = lib.table().get_item(Key={"user_id": user, "sk": f"m#{found['mid']}"}).get("Item")
    if not owner:
        lib.table().delete_item(Key={"user_id": user, "sk": f"h#{sha}"})
        return None
    return found, owner


def _touch(user: str, mid: str) -> None:
    try:
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET upd = :u", ConditionExpression="st = :p", ExpressionAttributeValues={":u": lib.now_iso(), ":p": PENDING})
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def _already(user: str, owner: Dict[str, Any], loc: Any = None) -> Optional[Dict[str, Any]]:
    """The answer for a file that is already in the library (or on its way): None when the owner is not a raw video that can still be used."""
    if not is_raw(owner):
        return None
    st = owner.get("st")
    if st == READY:
        return {"status": "duplicate", "item": lib.video_json(user, owner)}
    if st == PENDING:
        _touch(user, owner["sk"][2:])   # asked again = the person is still on it: a long upload is not abandoned by the sweeper while it carries on
        return _upload_answer(user, owner)
    if st in (PROCESSING, FAILED):
        return {"status": st, "id": owner["sk"][2:]}
    return None


def init_upload(user: str, body: Dict[str, Any], *, consume) -> Tuple[int, Dict[str, Any]]:
    """POST /library/videos. -> (http status, answer). `consume(user)` applies the daily cap (raises usage.QuotaExceeded)."""
    lib.check_user(user)
    if not LV.enabled():
        raise lib.LibraryError(404, i18n.Localized("err.not_found"))
    size = body.get("size_bytes")
    ctype = str(body.get("content_type") or "").split(";")[0].strip().lower()
    sha = body.get("sha256")
    if isinstance(size, bool) or not isinstance(size, int) or size < MIN_BYTES:
        raise lib.LibraryError(400, i18n.Localized("library.video.unsupported"), code="bad_request")
    if size > MAX_FILE_BYTES:
        raise lib.LibraryError(413, i18n.Localized("library.video.too_big", max_gb=MAX_FILE_BYTES // lib.GB), code="too_big", max_bytes=MAX_FILE_BYTES)
    if ctype not in MIME_EXT:
        raise lib.LibraryError(400, i18n.Localized("library.video.bad_type"), code="unsupported_type")
    if sha is not None and not (isinstance(sha, str) and lib.HASH_RE.match(sha)):
        raise lib.LibraryError(400, "'sha256' must be 64 lowercase hex characters", code="bad_request")
    when = LV._taken(body.get("taken"))
    transient = body.get("transient", False)   # R251: a phone video of any length attached to ONE Create, not kept in My media (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md section 7)
    if not isinstance(transient, bool):
        raise lib.LibraryError(400, "'transient' must be true or false", code="bad_request")
    cfg = plans.config()
    try:
        V.check(user, cfg)   # the kill switch and the plan's right: before anything is reserved
    except V.Paused:
        raise lib.LibraryError(503, i18n.Localized("vidup.paused"), code="video_upload_paused") from None
    except V.Refused as e:
        raise LV._plan_error(e) from None
    pointer = False
    if sha:
        known = _known(user, sha)
        if known and (known[1] or {}).get("transient") and not transient:   # the person now wants it KEPT: a hidden transient copy is not the library's: a new, ordinary upload
            pointer = True
        elif known:
            ans = _already(user, known[1])
            if ans:
                return 200, ans
            pointer = True    # taken by something that cannot be used (a photo): no same-file pointer for this one
    plan, r = LV.rights_for(user)
    st = lib.stats(user)
    full = None if transient else LV._full(plan, r, st, size)   # a transient video is not a library video: the plan's video number and bytes do not apply (its own counter below)
    if full:
        raise full
    try:
        consume(user)
    except Exception as e:   # noqa: BLE001 - usage.QuotaExceeded, kept generic so this module does not import the usage table
        if type(e).__name__ == "QuotaExceeded":
            raise lib.LibraryError(429, i18n.Localized("library.video.adds"), code="library_video_adds") from None
        raise
    lim = lib.limits(user)
    if transient:
        cap = transient_cap_bytes(cfg)
        if not reserve_transient(user, size, cap):
            raise lib.LibraryError(402, i18n.Localized("library.transient_full"), code="transient_full", limit_bytes=cap)
    elif not reserve_video(user, size, lim["limit_bytes"], int(r["library_videos"]), int(r["library_video_bytes"])):
        again = lib.stats(user)   # lost a race, or the library's own bytes: say which
        full = LV._full(plan, r, again, size)
        if full:
            raise full
        raise lib.LibraryError(402, "Your storage is full.", code="storage_full", used_bytes=again["used"], limit_bytes=lim["limit_bytes"])
    mid, ext, mpu = uuid.uuid4().hex[:16], MIME_EXT[ctype], None
    added = lib.now_iso()
    try:
        if size > POST_MAX:
            mpu = lib.s3().create_multipart_upload(Bucket=lib.bucket(), Key=original_key(user, mid, ext), ContentType=ctype, StorageClass=IT, CacheControl=KEEP_CACHE)["UploadId"]
        row: Dict[str, Any] = {"user_id": user, "sk": f"m#{mid}", "kind": "video", "raw": True, "st": PENDING, "size_b": size, "ct": ctype, "ext": ext, "added": added, "created": added, "upd": added, "pend": "1", **({"transient": True} if transient else {})}
        if sha:
            row["hash"] = sha
        row.update(slot_place(user, body))   # R352
        note = upload_optimise.clean_note(body) if transient else None   # R435: the phone says it sent a smaller COPY of a video attached to one Create (support field only; a kept library upload is never optimised, so the field is ignored there)
        if note:
            row["opt"] = note
        if when:
            row["taken"] = when
            tsrc, tz = _time_source(body)   # R296: where the phone's time came from and its zone, so a time the phone sent is never taken for a container's UTC one
            if tsrc:
                row["tsrc"] = tsrc
            if tz:
                row["tz"] = tz
        if mpu:
            row["mpu"] = mpu
        tx = [{"Put": {"TableName": lib.table().name, "Item": row, "ConditionExpression": "attribute_not_exists(sk)"}}]
        if sha and not pointer:
            tx.append({"Put": {"TableName": lib.table().name, "Item": {"user_id": user, "sk": f"h#{sha}", "mid": mid}, "ConditionExpression": "attribute_not_exists(sk)"}})
        created = lib.transact(tx)
    except lib.Busy:
        _undo_slot(user, mid, ext, size, mpu, transient)
        raise lib.LibraryError(503, i18n.Localized("err.busy")) from None
    except Exception:
        _undo_slot(user, mid, ext, size, mpu, transient)
        raise
    if not created:   # lost a race for the same file: it is the other add's now
        _undo_slot(user, mid, ext, size, mpu, transient)
        known = _known(user, sha) if sha else None
        ans = _already(user, known[1]) if known else None
        if ans:
            return 200, ans
        raise lib.LibraryError(409, i18n.Localized("err.busy"))
    return 201, _upload_answer(user, row)


def _item_error(index: int, e: lib.LibraryError, loc: Any) -> Dict[str, Any]:
    extra = {k: v for k, v in e.extra.items() if k != "code"}
    return {"index": index, "status": "error", "code": e.extra.get("code") or ("not_found" if e.status == 404 else "bad_request"), "message": e.text(loc), **extra}


def init_batch(user: str, items: Any, *, consume, loc: Any = None) -> Tuple[int, Dict[str, Any]]:
    """POST /library/videos {items: [...]}: a BULK add. Every item is its own slot request with its own answer (`upload`, `duplicate`, `processing`, `failed` or `error` with a code and a
    message), never all-or-nothing: the app shows exactly which ones failed and sends only those again. Items are independent; many multipart uploads can be in flight at once."""
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_BATCH:
        raise lib.LibraryError(400, f"'items' must be a list of 1 to {MAX_BATCH}", code="bad_request")
    out, links = [], 0
    for i, it in enumerate(items):
        n = link_count(it["size_bytes"]) if isinstance(it, dict) and isinstance(it.get("size_bytes"), int) and not isinstance(it.get("size_bytes"), bool) and it["size_bytes"] <= MAX_FILE_BYTES else 0
        if n and links and links + n > MAX_LINKS_PER_ANSWER:   # the answer would be too big for one response: nothing is reserved, the app asks for this one in its next bulk
            out.append({"index": i, "status": "error", "code": "batch_full", "message": i18n.t("library.video.batch_full", loc)})
            continue
        links += n
        try:
            _code, ans = init_upload(user, it if isinstance(it, dict) else {}, consume=consume)
            out.append({"index": i, **ans})
        except lib.LibraryError as e:
            out.append(_item_error(i, e, loc))
    return 200, {"items": out}


def status_many(user: str, ids: Any, loc: Any = None) -> Dict[str, Any]:
    """GET /library/videos?ids=a,b,c: the status of up to MAX_BATCH videos in one call (the bulk queue polls once, not once per tile). An id that is not this person's is `not_found`."""
    ids = [i for i in dict.fromkeys(str(ids or "").split(",")) if i]
    if not 1 <= len(ids) <= MAX_BATCH:
        raise lib.LibraryError(400, f"'ids' must list 1 to {MAX_BATCH} video ids", code="bad_request")
    out = []
    for mid in ids:
        try:
            out.append(status(user, lib.check_id(mid), loc))
        except lib.LibraryError as e:
            out.append({"id": mid[:16], "status": "not_found" if e.status == 404 else "error", "code": "not_found" if e.status == 404 else "bad_request"})
    return {"items": out}


def _undo_slot(user: str, mid: str, ext: str, size: int, mpu: Optional[str], transient: bool = False) -> None:
    release_video(user, size, transient)
    if mpu:
        try:
            lib.s3().abort_multipart_upload(Bucket=lib.bucket(), Key=original_key(user, mid, ext), UploadId=mpu)
        except ClientError:
            logger.warning("LIBRARY_VIDEO_ABORT_FAILED")


# ----------------------------------------------------------------------------- the file is there: start the work
def _parts(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 10_000:
        raise lib.LibraryError(400, "'parts' must be a list of {n, etag}", code="bad_request")
    out, seen = [], set()
    for p in raw:
        if not isinstance(p, dict) or isinstance(p.get("n"), bool) or not isinstance(p.get("n"), int) or not 1 <= p["n"] <= 10_000 or not isinstance(p.get("etag"), str) or not 1 <= len(p["etag"]) <= 200 or p["n"] in seen:
            raise lib.LibraryError(400, "'parts' must be a list of {n, etag}", code="bad_request")
        seen.add(p["n"])
        out.append({"PartNumber": p["n"], "ETag": p["etag"]})
    return sorted(out, key=lambda x: x["PartNumber"])


def complete(user: str, mid: str, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """POST /library/videos/{id}/complete. Idempotent; also the retry of a `failed` video. With `{links: true}` it is instead "give me fresh upload links for this unfinished slot" (answer = the slot's
    answer: `status: "upload"`, `upload`, `parts_done`, `expires_in`). -> (http status, answer)."""
    lib.check_user(user)
    row = lib.get_item(user, mid, ready_only=False)
    if not is_raw(row):
        raise lib.LibraryError(404, i18n.Localized("err.not_found"))
    st = row.get("st")
    if st != PENDING and st != FAILED:
        return (200, status(user, mid)) if st in (READY, REJECTED) else (202, {"status": "processing", "id": mid})
    cfg = plans.config()
    try:
        plan, r = V.check(user, cfg)
    except V.Paused:
        raise lib.LibraryError(503, i18n.Localized("vidup.paused"), code="video_upload_paused") from None
    except V.Refused as e:
        raise LV._plan_error(e) from None
    if (body or {}).get("links") is True:   # R216: fresh upload links for the SAME slot (same id, `parts_done` says what arrived): a long upload outlives its 2 hour links, and a big file need not be hashed again to resume
        if st == PENDING:
            _touch(user, mid)
            return 200, _upload_answer(user, row)
        return 202, {"status": "failed", "id": mid}
    key = original_key(user, mid, str(row["ext"]))
    if st == PENDING:
        if row.get("mpu"):
            try:
                lib.s3().complete_multipart_upload(Bucket=lib.bucket(), Key=key, UploadId=row["mpu"], MultipartUpload={"Parts": _parts((body or {}).get("parts"))})
            except ClientError as e:
                if e.response["Error"]["Code"] != "NoSuchUpload":   # NoSuchUpload: already completed by an earlier call that did not get its answer
                    logger.warning("LIBRARY_VIDEO_COMPLETE_FAILED %s", e.response["Error"]["Code"])
                    raise lib.LibraryError(400, i18n.Localized("vidup.unfinished"), code="unfinished") from None
    try:
        head = lib.s3().head_object(Bucket=lib.bucket(), Key=key)
    except ClientError:
        raise lib.LibraryError(400, i18n.Localized("vidup.unfinished"), code="unfinished") from None
    if int(head["ContentLength"]) != int(row["size_b"]):   # the slot's size is exact (signed part lengths / POST policy), so a different size is not the file that was reserved
        mark_rejected(user, mid, "unsupported")
        raise lib.LibraryError(400, i18n.Localized("library.video.unsupported"), code="unsupported")
    from common import media_state as MS
    lazy = MS.lazy(cfg)   # R285: adding stores the file, its facts, a poster and one embedding: no model reads it, so the day's analysis budget has nothing to reserve and `video_upload_paused` cannot come from it
    day, deferred = None, None
    if not lazy:
        try:
            day = V.reserve_budget(plan, r, cfg, UPLOAD_RESERVE_USD, user=user)
        except V.Refused as e:
            if e.error.code != V.DAILY_LIMIT_CODE:
                raise lib.LibraryError(503, i18n.Localized("vidup.paused"), code="video_upload_paused") from None
            lazy, deferred = True, e.error   # R397: the account's own daily allowance is spent: this add is stored like a lazy one (file, facts, poster, embedding; no model reads it), the first use reads it (after 00:00 UTC). Nothing fails
    now = lib.now_iso()
    try:
        if lazy:
            lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET st = :p, upd = :u, ma = :ma REMOVE mpu, bday, bres", ConditionExpression="st IN (:a, :f)",
                                    ExpressionAttributeValues={":p": PROCESSING, ":u": now, ":ma": MS.LAZY, ":a": PENDING, ":f": FAILED})
        else:
            lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET st = :p, upd = :u, bday = :d, bres = :r REMOVE mpu, ma", ConditionExpression="st IN (:a, :f)",
                                    ExpressionAttributeValues={":p": PROCESSING, ":u": now, ":d": day, ":r": Decimal(str(UPLOAD_RESERVE_USD)), ":a": PENDING, ":f": FAILED})
    except ClientError as e:
        if day:
            V.release_budget(day, UPLOAD_RESERVE_USD, user=user)
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":   # another call got there first
            return 202, {"status": "processing", "id": mid}
        raise
    try:
        _lam().invoke(FunctionName=os.environ["VIDUP_ANALYSE_FUNCTION"], InvocationType="Event", Payload=__import__("json").dumps({"mode": "library_ingest", "user": user, "id": mid}).encode())
    except Exception:   # noqa: BLE001
        logger.exception("LIBRARY_VIDEO_INVOKE_FAILED")
        if day:
            V.release_budget(day, UPLOAD_RESERVE_USD, user=user)
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET st = :f, upd = :u REMOVE bday, bres, ma", ExpressionAttributeValues={":f": FAILED, ":u": lib.now_iso()})
        raise lib.LibraryError(502, i18n.Localized("library.video.failed"), code="check_failed") from None
    answer: Dict[str, Any] = {"status": "processing", "id": mid}
    if deferred is not None:   # typed, additive: the apps may say "Daily upload limit reached, it resets at 00:00 UTC"; the add itself went on
        answer.update(deferred=deferred.code, message=i18n.t(deferred.key, None), limit=deferred.limit)
    return 202, answer


def status(user: str, mid: str, loc: Any = None) -> Dict[str, Any]:
    """GET /library/videos/{id}: what the app polls. `rejected` carries a neutral line, never a reason."""
    row = lib.get_item(user, mid, ready_only=False)
    if not is_raw(row):
        raise lib.LibraryError(404, i18n.Localized("err.not_found"))
    st = row.get("st")
    if st == READY:
        return {"id": mid, "status": "ready", "item": lib.video_json(user, row)}
    if st == PENDING:
        return {"id": mid, "status": "uploading"}
    if st == PROCESSING:
        return {"id": mid, "status": "processing"}
    if st == FAILED:
        return {"id": mid, "status": "failed", "code": "check_failed", "message": i18n.t("library.video.failed", loc)}
    code = str(row.get("code") or "unsupported")
    if code == "duplicate" and row.get("dup"):
        other = lib.get_item(user, str(row["dup"]))
        if is_raw(other):
            return {"id": mid, "status": "duplicate", "item": lib.video_json(user, other)}
    keys = {"too_long": ("library.video.too_long", {"hours": int(MAX_SECONDS // 3600)}), "too_big": ("library.video.too_big", {"max_gb": MAX_FILE_BYTES // lib.GB})}
    key, params = keys.get(code, ("library.video.unsupported", {}))
    return {"id": mid, "status": "rejected", "code": "too_long" if code == "too_long" else "too_big" if code == "too_big" else "rejected" if code == "rejected" else "unsupported", "message": i18n.t(key, loc, **params)}


# ----------------------------------------------------------------------------- the worker's outcomes
def fingerprint(user: str, mid: str, row: Dict[str, Any]) -> str:
    """The same-file key when the client sent no sha256: sha256 over a fixed prefix, the size and the first, middle and last 4 MiB (ranged reads, never the whole file). It cannot equal a real sha256 of a file."""
    s3c, key, size = lib.s3(), original_key(user, mid, str(row["ext"])), int(row["size_b"])
    h = hashlib.sha256(f"vmkfp1|{size}|".encode())
    offsets = [0] if size <= 3 * FP_BLOCK else [0, size // 2 - FP_BLOCK // 2, size - FP_BLOCK]
    for off in offsets:
        end = min(size, off + (size if size <= 3 * FP_BLOCK else FP_BLOCK)) - 1
        h.update(s3c.get_object(Bucket=lib.bucket(), Key=key, Range=f"bytes={off}-{end}")["Body"].read())
    return h.hexdigest()


def claim_fingerprint(user: str, mid: str, row: Dict[str, Any]) -> Optional[str]:
    """For a file added without a client hash: compute the fingerprint and claim it. -> the id of the video that already has this file, or None (claimed for this one)."""
    fp = fingerprint(user, mid, row)
    try:
        lib.table().put_item(Item={"user_id": user, "sk": f"h#{fp}", "mid": mid}, ConditionExpression="attribute_not_exists(sk)")
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        other = lib.table().get_item(Key={"user_id": user, "sk": f"h#{fp}"}).get("Item")
        owner = lib.get_item(user, other["mid"], ready_only=False) if other else None
        if is_raw(owner) and owner["sk"][2:] != mid:
            return owner["sk"][2:]
        lib.table().put_item(Item={"user_id": user, "sk": f"h#{fp}", "mid": mid})   # a stale pointer: this video takes it over
    lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET #h = :h", ExpressionAttributeNames={"#h": "hash"}, ExpressionAttributeValues={":h": fp})
    return None


def _time_source(body: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """R296: (source, zone) the phone said its `taken` came from: `src` (exif | gallery | container | name) and `tz` ('+02:00'); both optional, never an error."""
    from common import timeline
    src = body.get("src") if body.get("src") in timeline.SOURCES else None
    tz = timeline.offset_minutes(body.get("tz")) if body.get("tz") is not None else None
    return src, timeline.tz_text(tz)


def container_stamp(facts: Dict[str, Any]) -> Dict[str, Any]:
    """R352: the container's own time as stamp facts: the iPhone's local time with its offset (`com.apple.quicktime.creationdate`) when the file has it, else the UTC creation time."""
    from common import video_meta
    return video_meta.capture(facts.get("tags") or {}) or ({"container": facts["created"]} if facts.get("created") else {})


def slot_place(user: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """R352: the place the PHONE sent with a video slot (`lat`, `lon`, read from the original's location tag before any cut), as {"pl", "plk", "cc"} (named, coordinates forgotten, rounded to ~1 km first,
    exactly like a photo's). Nothing without both numbers, with a bad value (never an error: the video is still added) or for an account that has not allowed time and place (r351 hook)."""
    from common import photo_ids, video_meta
    if body.get("lat") is None or body.get("lon") is None or not video_meta.allowed(user):
        return {}
    try:
        m = photo_ids.valid_media_meta({"0" * 16: {"lat": body.get("lat"), "lon": body.get("lon")}}, ["0" * 16]).get("0" * 16, {})
    except photo_ids.PhotoError:
        return {}
    place, key, country = lib.place_for(m.get("lat"), m.get("lon"))
    return {k: v for k, v in (("pl", place), ("plk", key), ("cc", country)) if v}


def capture_place(user: str, row: Dict[str, Any], facts: Dict[str, Any]) -> Dict[str, Any]:
    """R352: {"pl", "plk", "cc"} (the named place, its key, the country) from the container's location tag, like a photo's; the coordinates are never stored. Nothing when the phone already sent a place,
    when the account has not allowed time and place (common/video_meta.allowed: the r351 consent hook) or when the file has no usable location."""
    from common import video_meta
    t = facts.get("tags") or {}
    if row.get("pl") or "lat" not in t or not video_meta.allowed(user):
        return {}
    place, key, country = lib.place_for(t["lat"], t["lon"])
    return {k: v for k, v in (("pl", place), ("plk", key), ("cc", country)) if v}


def capture_time(row: Dict[str, Any], facts: Dict[str, Any], user: Optional[str] = None) -> Optional[str]:
    """When the video was taken: what the phone sent, else the container's own time (the local time with its offset, else the UTC creation time; only a sane one). None when neither is usable (the add time is used)."""
    taken = row.get("taken")
    from common import video_meta
    if not taken and not video_meta.allowed(user or ""):   # R351: the container's own creation time is time metadata: used only with the photo time/place consent (the phone's `taken` was already dropped at the slot without it)
        return None
    if not taken and container_stamp(facts).get("container"):
        facts = {**facts, "created": container_stamp(facts)["container"]}   # R352: the UTC form of the iPhone's local time (its zone is stored beside it in mark_ready)
    if not taken and facts.get("created"):
        try:
            taken = LV._taken(str(facts["created"])[:19])
        except lib.LibraryError:
            taken = None
    return taken


def mark_ready(user: str, mid: str, facts: Dict[str, Any], cost_usd: float, *, nov: bool = False, lazy: bool = False) -> bool:
    """processing -> ready in ONE transaction with the video's index row and the year facet. False when it was not processing any more (a repeated invocation)."""
    row = lib.get_item(user, mid, ready_only=False)
    if not is_raw(row) or row.get("st") != PROCESSING:
        return False
    taken = capture_time(row, facts, user)
    base = (taken or row["added"])[:19]
    srt = f"{base}#{mid}"
    transient = bool(row.get("transient"))   # R251: no index row, no timeline entry, no facet: it is not in My media; its `pend` becomes the sweeper's mark and `created` its time of last use
    sets: Dict[str, Any] = {"st": READY, **({} if transient else {"srt": srt}), "w": int(facts["w"]), "h": int(facts["h"]), "dur": Decimal(str(round(float(facts["source_duration"]), 2))), "aud": bool(facts.get("has_audio")),
            "vc": str(facts.get("codec") or "")[:20], "rot": int(facts.get("rotation") or 0), "c_up": Decimal(str(round(float(cost_usd), 6))), "upd": lib.now_iso()}
    if facts.get("fps"):
        sets["fps"] = Decimal(str(round(float(facts["fps"]), 2)))
    if facts.get("audio_codec"):
        sets["ac"] = str(facts["audio_codec"])[:20]
    sets.update(capture_place(user, row, facts))   # R352
    if taken and not row.get("taken"):
        sets["taken"] = taken
        if container_stamp(facts).get("tz"):
            sets["tz"] = container_stamp(facts)["tz"]   # R352: a local time with its zone: not UTC
        sets["tsrc"] = "container"   # R296: the container's creation time is UTC: the planner's timeline needs to know it is not a local wall-clock time like a photo's
    if nov:
        sets["nov"] = True
    if lazy:   # R285: added under lazy: `analysis.v = 0` = "not read yet" (no safety verdict, no description); a row without it was checked at add
        sets["analysis"] = {"v": 0}
    if transient:
        sets["pend"], sets["created"] = TRANSIENT_PEND, lib.now_iso()
    names = {f"#a{i}": k for i, k in enumerate(sets)}
    vals = {f":a{i}": v for i, v in enumerate(sets.values())}
    vals[":p"] = PROCESSING
    after = {**row, **sets}
    tx: List[Dict[str, Any]] = [
        {"Update": {"TableName": lib.table().name, "Key": {"user_id": user, "sk": f"m#{mid}"}, "ConditionExpression": "st = :p",
                    "UpdateExpression": "SET " + ", ".join(f"#a{i} = :a{i}" for i in range(len(sets))) + (" REMOVE bday, bres" if transient else " REMOVE pend, bday, bres"), "ExpressionAttributeNames": names, "ExpressionAttributeValues": vals}},
    ]
    if not transient:
        tx.append({"Put": {"TableName": lib.table().name, "Item": {"user_id": user, "sk": f"kv#{srt}", "mid": mid, "txt": ""}, "ConditionExpression": "attribute_not_exists(sk)"}})
    done = lib.transact(tx)   # (the row and its index row only: distinct keys per video, so a bulk finishing at once does not conflict)
    if done and not transient:   # the year facet is ONE row shared by every video: a plain atomic ADD after the transition (a conflict there would strand a finished video)
        fn = lib._facet_names(after)
        if fn:
            lib.table().update_item(Key={"user_id": user, "sk": "facets"}, **lib._facet_update(fn, 1))
    return done


def _drop_files(user: str, mid: str, row: Dict[str, Any]) -> None:
    try:
        lib.s3().delete_objects(Bucket=lib.bucket(), Delete={"Objects": [{"Key": k} for k in object_keys(user, mid, row)], "Quiet": True})
    except ClientError:
        logger.warning("LIBRARY_VIDEO_FILES_NOT_DELETED")
    if row.get("mpu"):
        try:
            lib.s3().abort_multipart_upload(Bucket=lib.bucket(), Key=original_key(user, mid, str(row["ext"])), UploadId=row["mpu"])
        except ClientError:
            pass


def _drop_pointer(user: str, mid: str, row: Dict[str, Any]) -> None:
    if row.get("hash"):
        try:
            lib.table().delete_item(Key={"user_id": user, "sk": f"h#{row['hash']}"}, ConditionExpression="mid = :m", ExpressionAttributeValues={":m": mid})
        except ClientError:
            pass


def mark_rejected(user: str, mid: str, code: str, *, dup_of: Optional[str] = None) -> bool:
    """The file cannot be a library video (not usable, too long, the verdict said no, a copy of one already there): the file goes, the reservation comes back, the row says why until
    the sweeper removes it. The row update comes first and is conditional, so the reservation is returned exactly once."""
    row = lib.get_item(user, mid, ready_only=False)
    if not is_raw(row) or row.get("st") not in (PENDING, PROCESSING):
        return False
    size = int(row.get("size_b") or 0)
    sets, vals = "SET st = :r, code = :c, upd = :u, size_b = :z", {":r": REJECTED, ":c": code, ":u": lib.now_iso(), ":z": 0, ":a": PENDING, ":p": PROCESSING}
    if dup_of:
        sets += ", dup = :d"
        vals[":d"] = dup_of
    try:
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression=sets + " REMOVE mpu, bday, bres", ConditionExpression="st IN (:a, :p)", ExpressionAttributeValues=vals)
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    _drop_files(user, mid, row)
    if code != "duplicate":
        _drop_pointer(user, mid, row)
    release_video(user, size, bool(row.get("transient")))
    return True


def mark_failed(user: str, mid: str, code: str = "check_failed") -> bool:
    """The work could not run (a provider or storage failed): fail closed. The original stays and `complete` again retries."""
    try:
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET st = :f, code = :c, upd = :u REMOVE bday, bres", ConditionExpression="st = :p",
                                ExpressionAttributeValues={":f": FAILED, ":c": code, ":u": lib.now_iso(), ":p": PROCESSING})
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


# ----------------------------------------------------------------------------- delete, account, sweeper
def drop_prepared(user: str, digest: Optional[str]) -> int:
    """Every clip that was prepared from this video (record, files in the vidup bucket, cache pointer): deleting the video deletes what was made from it."""
    if not digest or not os.environ.get("USAGE_TABLE"):
        return 0
    n, last = 0, None
    while True:
        res = V._table().query(KeyConditionExpression=Key("user_id").eq(f"vidhash:{user}") & Key("day").begins_with(f"{digest}:l"), **({"ExclusiveStartKey": last} if last else {}))
        for p in res.get("Items", []):
            rec = V.get_record(user, p.get("clip"))
            if rec:
                drop_clip(user, p["clip"], rec)
            V.forget_hash(user, p["day"])
            n += 1
        last = res.get("LastEvaluatedKey")
        if not last:
            return n


def drop_clip(user: str, cid: str, rec: Dict[str, Any]) -> None:
    base = f"clips/{user}/"
    keys = [k for k in (rec.get("mezz_key"), rec.get("audio_key"), rec.get("thumb_key")) if k and str(k).startswith(base)]
    if keys and os.environ.get("VIDUP_BUCKET"):
        try:
            lib.s3().delete_objects(Bucket=os.environ["VIDUP_BUCKET"], Delete={"Objects": [{"Key": k} for k in keys], "Quiet": True})
        except ClientError:
            logger.warning("LIBRARY_VIDEO_PREPARED_NOT_DELETED")
    V.delete_record(user, cid)


def forget(user: str, mid: str, it: Dict[str, Any]) -> None:
    """After a raw video's files, vector and library row are deleted (library.delete_items): its index row, counters, facets and the clips made from it."""
    st = it.get("st")
    if st != REJECTED:   # a rejected row has already returned its reservation
        release_video(user, int(it.get("size_b") or 0), bool(it.get("transient")))
    if it.get("srt"):
        lib.table().delete_item(Key={"user_id": user, "sk": f"kv#{it['srt']}"})
    if st == READY and not it.get("transient"):
        names = lib._facet_names(it)
        if names:
            lib.table().update_item(Key={"user_id": user, "sk": "facets"}, **lib._facet_update(names, -1))
    if it.get("mpu"):
        try:
            lib.s3().abort_multipart_upload(Bucket=lib.bucket(), Key=original_key(user, mid, str(it.get("ext") or "mp4")), UploadId=it["mpu"])
        except ClientError:
            pass
    try:
        drop_prepared(user, it.get("hash"))
    except Exception:   # noqa: BLE001 - the video is deleted; what was made from it expires with the clip files
        logger.exception("LIBRARY_VIDEO_PREPARED_NOT_DROPPED")


def sweep(user: str, mid: str, it: Dict[str, Any], now: Optional[float] = None) -> str:
    """One row of the hourly sweeper. -> what was done: 'abandoned', 'failed', 'removed' or ''."""
    now = time.time() if now is None else now
    age = now - _iso_epoch(it.get("upd") or it.get("created"))
    st = it.get("st")
    if st == PENDING and age > PENDING_MAX_S:
        _drop_files(user, mid, it)
        _drop_pointer(user, mid, it)
        lib.table().delete_item(Key={"user_id": user, "sk": f"m#{mid}"}, ConditionExpression="st = :p", ExpressionAttributeValues={":p": PENDING})
        release_video(user, int(it.get("size_b") or 0), bool(it.get("transient")))
        return "abandoned"
    if st == PROCESSING and age > PROCESSING_MAX_S:
        return "failed" if mark_failed(user, mid, "check_failed") else ""
    if st == READY and it.get("transient") and now - _iso_epoch(it.get("created")) > transient_days() * 86400:   # R251: a transient video nobody used for N days (`created` = the last use): its files, its counters and the clips made from it go
        lib.delete_items(user, [mid])
        return "transient_removed"
    if st in (FAILED, REJECTED) and age > DONE_MAX_S:
        _drop_files(user, mid, it)
        _drop_pointer(user, mid, it)
        lib.table().delete_item(Key={"user_id": user, "sk": f"m#{mid}"}, ConditionExpression="st = :s", ExpressionAttributeValues={":s": st})
        if st == FAILED:
            release_video(user, int(it.get("size_b") or 0), bool(it.get("transient")))
        return "removed"
    return ""


# ----------------------------------------------------------------------------- what the apps see
def video_json(user: str, it: Dict[str, Any], *, full: bool = False) -> Dict[str, Any]:
    """A raw video: the fields of a photo plus `kind`, `original: true`, the REAL `duration`, `fps`, `has_audio`, `description` (empty until the video was first used in a video), `used_seconds`
    (how much of it a video uses) and, for the single-item answer, `url` (the original, 1 hour), `poster_url` (720 px) and `lines`. Never the hash, a key or a transcript."""
    mid = it["sk"][2:]
    out: Dict[str, Any] = {"id": mid, "kind": "video", "original": True, "added": (it.get("added") or "") + "Z" if it.get("added") else None, "w": int(it.get("w") or 0), "h": int(it.get("h") or 0),
                           "bytes": int(it.get("size_b") or 0), "duration": float(it.get("dur") or 0), "has_audio": bool(it.get("aud")), "sound": False, "description": it.get("desc") or "",
                           "used_seconds": int(V.used_seconds()), "thumb_url": lib.link(lib.thumb_key(user, mid), lib.THUMB_LINK_SECONDS), "collections": sorted(it.get("cols") or [])}
    if it.get("fps"):
        out["fps"] = float(it["fps"])
    if it.get("taken"):
        out["taken"] = it["taken"]
    if it.get("pl"):
        out["place"] = it["pl"]
    if it.get("transient"):
        out["transient"] = True
    if full:
        ext = str(it.get("ext") or "mp4")
        out["url"] = lib.s3().generate_presigned_url("get_object", Params={"Bucket": lib.bucket(), "Key": original_key(user, mid, ext), "ResponseContentType": EXT_TYPE.get(ext, "video/mp4")}, ExpiresIn=LINK_SECONDS)
        out["poster_url"] = lib.link(poster_key(user, mid), LINK_SECONDS)
        out["lines"] = list(it.get("lines") or [])
    return out
