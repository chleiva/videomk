"""Videos in My media (docs/MEDIA_VIDEOS_2026-11-28.md): a library video is a Create clip (docs/VIDEO_UPLOAD_2026-11-28.md) that the person kept.

The clip pipeline is not repeated here. A clip is added with the existing video-upload API (slot, upload, analyse: safety, description, one normalised 5 s copy). `keep_clip` then
moves the READY clip into the library:

  * the normalised copy (and its sound, only when the person kept it) goes to `v/<user>/<id>.mp4|.m4a` of the media bucket, the poster to `t/<user>/<id>.jpg` (the tile thumbnail),
  * one library row `m#<id>` with `kind = "video"` (so the Timeline index, the collections, the quota and the delete paths are the photos' own), one index row `kv#<sort>` (the videos
    newest first, and the words of the description for search), the counters (`nv`, `vb`) and the same-file pointer `h#<sha256>`,
  * one vector (the description, embedded as a document) in the photos' index, `kind: video` in its metadata,
  * the clip record (`vidrec:`) stays, without its 15-day expiry, as the carrier of the cost (`c_vidup`, charged once to the first video that uses the clip) and of the transcript; its
    keys now point at the library copy (`src: media`), so a Create request that names the clip (or the library item) reads the copy and nothing is uploaded or analysed again.

Everything is looked up under the caller's own partition; ids from the client are never keys.
"""
import logging
import os
import re
import time
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from common import i18n
from common import library as lib
from common import library_search as search
from common import plans, vidup as V

logger = logging.getLogger()

TEXT_MAX = 1000          # characters of description (and transcript when the sound is kept) that are embedded and searched
MAX_TEXT_PAGES = 3       # the word search reads at most this many pages of video index rows (about 1,000 videos is the largest cap)
KEEP_CACHE = "private, max-age=31536000, immutable"
MAX_FILE_BYTES = 20 * lib.GB   # one raw video (common/library_video_raw.py). R216 (was 2 GB): a phone 4K 60 fps video is 400 to 700 MB a minute, so 20 GB is 30 to 50 minutes of it (S3 multipart takes 5 TB, the analysis reads by range)
MAX_SECONDS = V.LIBRARY_MAX_SOURCE_SECONDS   # was 600 (R216)


def enabled() -> bool:
    return bool(os.environ.get("VIDUP_BUCKET"))


def rights_for(user: str) -> Tuple[str, Dict[str, Any]]:
    """(plan, rights): the plan the library already uses for the storage limit; its `library_videos` and `library_video_bytes` are the caps."""
    lim = lib.limits(user)
    plan, r = lim["plan"], plans.rights(lim["plan"])
    if V.is_unlimited(user):   # staff, test and owner accounts: no plan item or video-byte cap; the library's own bytes and the per-file limits still hold
        r = {**r, "library_videos": int(os.environ.get("UNLIMITED_LIBRARY_VIDEOS", "5000")), "library_video_bytes": int(lim["limit_bytes"])}
    return plan, r


def caps(user: str, st: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """What the apps need to show 'Add video' and the video meter: the plan's caps and the use. `enabled` is false where video upload is not deployed; `paused` is the kill switch."""
    st = st or lib.stats(user)
    try:
        cfg = plans.config()
        _, r = rights_for(user)
        paused = V.paused(cfg)
        items, nbytes = int(r["library_videos"]), int(r["library_video_bytes"])
    except Exception:   # noqa: BLE001 - a settings problem never breaks the summary
        logger.exception("LIBRARY_VIDEO_CAPS_FAILED")
        paused, items, nbytes = False, 0, 0
    on = enabled()
    return {"enabled": on, "paused": bool(paused), "limit_items": items, "used_items": st["nv"], "limit_bytes": nbytes, "used_bytes": st["vb"],
            "can_add": bool(on and not paused and items and st["nv"] < items and st["vb"] < nbytes),
            "max_file_bytes": MAX_FILE_BYTES, "max_seconds": int(MAX_SECONDS), "used_seconds": int(V.used_seconds()), "types": ["video/mp4", "video/quicktime", "video/webm"]}


def description_text(summary: Any, lines: Any, transcript: Any = "", sound_kept: bool = False) -> str:
    """The words that describe a video: the summary, one line per second and, only when its sound is kept, what is said. Cleaned like the planner's input; empty when nothing was understood."""
    parts = [V.clean_line(summary, 200)] if summary and summary != V.NO_DESCRIPTION else []
    parts += [V.clean_line(x, 110) for x in (lines or [])][:5]
    if sound_kept and transcript:
        parts.append(V.clean_line(transcript, 400))
    return " ".join(p for p in parts if p)[:TEXT_MAX]


def _plan_error(e: V.Refused) -> lib.LibraryError:
    p = e.error
    names = {"plan_name": plans.PLANS[p.requires_plan]["name"] if p.requires_plan else ""}
    return lib.LibraryError(p.status, i18n.Localized(p.key, **{**names, **p.params}), code=p.code, feature=p.feature, plan=p.plan, requires_plan=p.requires_plan, can_upgrade=plans.PURCHASES_LIVE)


def _full(plan: str, r: Dict[str, Any], st: Dict[str, int], size: int) -> Optional[lib.LibraryError]:
    """The plan's caps for videos: how many and how many bytes. None when this one fits."""
    nxt = plans.lowest_plan(lambda x: x["library_videos"] > r["library_videos"] and x["library_video_bytes"] > r["library_video_bytes"])
    names = {"plan_name": plans.PLANS[nxt]["name"] if nxt else ""}
    extra = dict(code="library_videos_full", plan=plan, requires_plan=nxt, can_upgrade=plans.PURCHASES_LIVE, limit_items=int(r["library_videos"]), used_items=st["nv"],
                 limit_bytes=int(r["library_video_bytes"]), used_bytes=st["vb"])
    if st["nv"] >= int(r["library_videos"]):
        return lib.LibraryError(402, i18n.Localized("library.videos_full" if nxt else "library.videos_full.top", limit=int(r["library_videos"]), **names), **extra)
    if size > int(r["library_video_bytes"]):   # this one file alone is bigger than the plan's whole video space: say so (an empty library would still refuse it)
        return lib.LibraryError(402, i18n.Localized("library.video.exceeds_plan" if nxt else "library.video.exceeds_plan.top", size_gb=f"{size / lib.GB:.1f}", limit_gb=f"{int(r['library_video_bytes']) / lib.GB:g}", **names), **extra)
    if st["vb"] + size > int(r["library_video_bytes"]):
        return lib.LibraryError(402, i18n.Localized("library.videos_bytes_full" if nxt else "library.videos_bytes_full.top", limit_mb=int(r["library_video_bytes"]) // 1_000_000, **names), **extra)
    return None


def _size(s3c: Any, bucket: str, key: str) -> int:
    return int(s3c.head_object(Bucket=bucket, Key=key)["ContentLength"])


def _taken(raw: Any) -> Optional[str]:
    """The capture time the phone knows ('YYYY-MM-DDTHH:MM:SS', wall clock), checked like a photo's. Videos never carry a place."""
    if raw in (None, ""):
        return None
    from common.photo_ids import PhotoError, valid_media_meta

    try:
        return valid_media_meta({"0" * 16: {"taken": raw}}, ["0" * 16]).get("0" * 16, {}).get("taken")
    except PhotoError as e:
        raise lib.LibraryError(400, str(e)) from e


def keep_clip(user: str, clip_id: Any, *, taken: Any = None) -> Dict[str, Any]:
    """Keep a READY clip in My media. -> {"status": "added" | "duplicate", "item": video}. Refusals: 503 (kill switch), 403 (plan has no video upload), 400 `clip_not_ready`,
    402 `library_videos_full` (the plan's number or bytes of videos) or `storage_full` (the library's own bytes). No model is called for the clip (it was described when it was added)."""
    lib.check_user(user)
    if not enabled():
        raise lib.LibraryError(404, i18n.Localized("err.not_found"))
    if not isinstance(clip_id, str) or not V.ID_RE.match(clip_id):
        raise lib.LibraryError(400, "invalid clip id", code="clip_not_ready")
    when = _taken(taken)
    cfg = plans.config()
    try:
        V.check(user, cfg)   # the kill switch and the plan's right to add clips: before any work
    except V.Paused:
        raise lib.LibraryError(503, i18n.Localized("vidup.paused"), code="video_upload_paused") from None
    except V.Refused as e:
        raise _plan_error(e) from None
    rec = V.get_record(user, clip_id)
    if not V.usable(rec):
        raise lib.LibraryError(400, i18n.Localized("vidup.not_ready"), code="clip_not_ready")
    digest = str(rec.get("hash") or "")
    mine = rec.get("kept")
    if mine:   # this very clip is already in the library
        it = lib.get_item(user, mine)
        if it and lib.is_video(it):
            return {"status": "duplicate", "item": lib.video_json(user, it)}
    if V.HASH_RE.match(digest):   # the same file, however it came (another clip record of the same content)
        found = lib.table().get_item(Key={"user_id": user, "sk": f"h#{digest}"}).get("Item")
        it = lib.get_item(user, found["mid"]) if found else None
        if it and lib.is_video(it):
            return {"status": "duplicate", "item": lib.video_json(user, it)}
    src_bucket, s3c = os.environ["VIDUP_BUCKET"], lib.s3()
    base = f"clips/{user}/"
    keys = {"mezz": rec.get("mezz_key"), "audio": rec.get("audio_key") if rec.get("audio_used") else None, "thumb": rec.get("thumb_key")}
    if not (keys["mezz"] and keys["thumb"] and str(keys["mezz"]).startswith(base) and str(keys["thumb"]).startswith(base) and (not keys["audio"] or str(keys["audio"]).startswith(base))):
        raise lib.LibraryError(400, i18n.Localized("vidup.not_ready"), code="clip_not_ready")   # a record whose files are not this account's (cannot happen: refuse rather than copy)
    try:
        size = _size(s3c, src_bucket, keys["mezz"]) + (_size(s3c, src_bucket, keys["audio"]) if keys["audio"] else 0)
    except ClientError:
        raise lib.LibraryError(400, i18n.Localized("vidup.not_ready"), code="clip_not_ready") from None   # the clip's files expired or were removed
    plan, r = rights_for(user)
    st = lib.stats(user)
    full = _full(plan, r, st, size)
    if full:
        raise full
    lim = lib.limits(user)
    if not lib.reserve(user, [size], lim["limit_bytes"])[0]:   # the library's own bytes (photos and videos share them); atomic, no overspend
        raise lib.LibraryError(402, "Your storage is full.", code="storage_full", used_bytes=lib.stats(user)["used"], limit_bytes=lim["limit_bytes"])
    mid = uuid.uuid4().hex[:16]
    added = lib.now_iso()
    srt = f"{(when or added)[:19]}#{mid}"
    dest = {"mezz": lib.video_key(user, mid), "audio": lib.video_audio_key(user, mid) if keys["audio"] else None, "thumb": lib.thumb_key(user, mid)}
    try:
        for kind, ctype, extra in (("mezz", "video/mp4", {"StorageClass": "INTELLIGENT_TIERING"}), ("audio", "audio/mp4", {"StorageClass": "INTELLIGENT_TIERING"}), ("thumb", "image/jpeg", {})):
            if keys[kind]:
                s3c.copy_object(Bucket=lib.bucket(), Key=dest[kind], CopySource={"Bucket": src_bucket, "Key": keys[kind]}, ContentType=ctype, CacheControl=KEEP_CACHE, MetadataDirective="REPLACE", **extra)
    except ClientError:
        _undo(user, mid, size, dest)
        logger.exception("LIBRARY_VIDEO_COPY_FAILED")
        raise lib.LibraryError(502, i18n.Localized("vidup.failed"), code="keep_failed") from None
    text = description_text(rec.get("summary"), rec.get("lines"), rec.get("transcript"), bool(rec.get("audio_used")))
    item: Dict[str, Any] = {"user_id": user, "sk": f"m#{mid}", "st": "ready", "kind": "video", "size_b": size, "added": added, "created": added, "srt": srt, "w": int(rec["w"]), "h": int(rec["h"]),
                            "dur": Decimal(str(round(float(rec["duration"]), 2))), "aud": bool(rec.get("has_audio")), "snd": bool(rec.get("audio_used")), "clip": clip_id,
                            "desc": V.clean_line(rec.get("summary"), 200) if rec.get("summary") != V.NO_DESCRIPTION else "", "lines": [V.clean_line(x, 110) for x in (rec.get("lines") or [])][:5]}
    if V.HASH_RE.match(digest):
        item["hash"] = digest
    if when:
        item["taken"] = when
    names = lib._facet_names(item)
    tx: List[Dict[str, Any]] = [
        {"Put": {"TableName": lib.table().name, "Item": item, "ConditionExpression": "attribute_not_exists(sk)"}},
        {"Put": {"TableName": lib.table().name, "Item": {"user_id": user, "sk": f"kv#{srt}", "mid": mid, "txt": text}, "ConditionExpression": "attribute_not_exists(sk)"}},
        {"Update": {"TableName": lib.table().name, "Key": {"user_id": user, "sk": "stats"}, "UpdateExpression": "ADD nv :one, vb :b", "ExpressionAttributeValues": {":one": 1, ":b": size}}},
    ]
    if V.HASH_RE.match(digest):
        tx.append({"Put": {"TableName": lib.table().name, "Item": {"user_id": user, "sk": f"h#{digest}", "mid": mid}, "ConditionExpression": "attribute_not_exists(sk)"}})
    if names:
        f = lib._facet_update(names, 1)
        tx.append({"Update": {"TableName": lib.table().name, "Key": {"user_id": user, "sk": "facets"}, "UpdateExpression": f["UpdateExpression"],
                              "ExpressionAttributeNames": f["ExpressionAttributeNames"], "ExpressionAttributeValues": f["ExpressionAttributeValues"]}})
    try:
        done = lib.transact(tx)
    except lib.Busy:
        _undo(user, mid, size, dest)
        raise lib.LibraryError(503, i18n.Localized("err.busy")) from None
    if not done:   # lost a race for the same file: it is in the library now
        _undo(user, mid, size, dest)
        found = lib.table().get_item(Key={"user_id": user, "sk": f"h#{digest}"}).get("Item") if V.HASH_RE.match(digest) else None
        it = lib.get_item(user, found["mid"]) if found else None
        if it:
            return {"status": "duplicate", "item": lib.video_json(user, it)}
        raise lib.LibraryError(409, i18n.Localized("err.busy"))
    embedded = True
    if text:
        try:
            vec = search.embed_document(text)
            lib.vectors().put_vectors(**lib.vector_target(), vectors=[{"key": lib.vec_key(user, mid), "data": {"float32": vec}, "metadata": search.vector_metadata(user, item)}])
        except Exception:   # noqa: BLE001 - the video is kept; its words still match literally (text_hits) and it shows in the timeline
            logger.exception("LIBRARY_VIDEO_EMBED_FAILED")
            embedded = False
    else:
        embedded = False
    if not embedded:
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET nov = :t", ExpressionAttributeValues={":t": True})
    _adopt_record(user, clip_id, rec, mid, dest)
    try:   # the working copies are no longer needed: the library holds the clip
        s3c.delete_objects(Bucket=src_bucket, Delete={"Objects": [{"Key": k} for k in keys.values() if k], "Quiet": True})
    except ClientError:
        logger.warning("LIBRARY_VIDEO_SOURCE_NOT_DELETED")   # the 14-day expiry of clips/ removes them
    item["sk"] = f"m#{mid}"
    return {"status": "added", "item": lib.video_json(user, item)}


def _undo(user: str, mid: str, size: int, dest: Dict[str, Optional[str]]) -> None:
    """A keep that did not complete: give the reserved bytes back and remove what was copied."""
    lib.release(user, size)
    try:
        lib.s3().delete_objects(Bucket=lib.bucket(), Delete={"Objects": [{"Key": k} for k in dest.values() if k], "Quiet": True})
    except ClientError:
        logger.warning("LIBRARY_VIDEO_UNDO_FAILED")


def _adopt_record(user: str, clip_id: str, rec: Dict[str, Any], mid: str, dest: Dict[str, Optional[str]]) -> None:
    """The clip record outlives its 15 days while the library holds the video, and its keys now name the library copy (`src: media`). The same-file pointer stays too."""
    try:
        sets = "SET kept = :m, src = :s, mezz_key = :mk, thumb_key = :tk" + (", audio_key = :ak" if dest["audio"] else "")
        vals = {":m": mid, ":s": "media", ":mk": dest["mezz"], ":tk": dest["thumb"], **({":ak": dest["audio"]} if dest["audio"] else {})}
        V._table().update_item(Key={"user_id": f"vidrec:{user}", "day": clip_id}, UpdateExpression=sets + " REMOVE #t", ExpressionAttributeNames={"#t": "ttl", "#st": "status"},
                               ConditionExpression="attribute_exists(#st) AND attribute_not_exists(kept)", ExpressionAttributeValues=vals)
        digest = rec.get("hash")
        if digest:
            tag = f"{digest}:{'a' if rec.get('use_audio') else 'n'}"
            V._table().update_item(Key={"user_id": f"vidhash:{user}", "day": tag}, UpdateExpression="REMOVE #t", ExpressionAttributeNames={"#t": "ttl", "#d": "day"}, ConditionExpression="attribute_exists(#d)")
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            logger.exception("LIBRARY_VIDEO_ADOPT_FAILED")   # the library item stands; a Create request for the clip would read the copy by the library id


def forget(user: str, mid: str, it: Dict[str, Any]) -> None:
    """After a video's file, vector and library row are deleted (library.delete_items): its index row, counters, facets and the clip record. Counter and record trouble never undoes the delete."""
    if it.get("raw"):   # a video stored as it is: its own bookkeeping (docs/MEDIA_VIDEOS_RAW_2026-11-29.md)
        from common import library_video_raw

        library_video_raw.forget(user, mid, it)
        return
    size = int(it.get("size_b") or 0)
    lib.table().delete_item(Key={"user_id": user, "sk": f"kv#{it.get('srt') or lib.sort_key(it, mid)}"})
    lib.table().update_item(Key={"user_id": user, "sk": "stats"}, UpdateExpression="ADD used :d, nv :n, vb :d", ExpressionAttributeValues={":d": -size, ":n": -1})
    names = lib._facet_names(it)
    if names:
        lib.table().update_item(Key={"user_id": user, "sk": "facets"}, **lib._facet_update(names, -1))
    clip = it.get("clip")
    if clip and V.ID_RE.match(str(clip)):
        try:
            rec = V.get_record(user, clip)
            if rec and rec.get("kept") == mid:
                _drop_record(user, clip, rec)
        except Exception:   # noqa: BLE001
            logger.exception("LIBRARY_VIDEO_RECORD_NOT_DROPPED")


def _drop_record(user: str, clip: str, rec: Dict[str, Any]) -> None:
    for tag in ("a", "n"):
        if rec.get("hash") and V.find_by_hash(user, f"{rec['hash']}:{tag}") == clip:
            V.forget_hash(user, f"{rec['hash']}:{tag}")
    V.delete_record(user, clip)


def forget_all_records(user: str) -> int:
    """'Delete everything' and account deletion: every clip record that a library video kept alive, with its same-file pointer. (Records of clips that were never kept expire by themselves.)"""
    if not os.environ.get("USAGE_TABLE"):
        return 0
    n, last = 0, None
    while True:
        res = V._table().query(KeyConditionExpression=Key("user_id").eq(f"vidrec:{user}"), **({"ExclusiveStartKey": last} if last else {}))
        for rec in res.get("Items", []):
            if rec.get("kept"):
                _drop_record(user, rec["day"], rec)
                n += 1
            elif rec.get("src_lib"):   # a clip prepared from a raw library video: derived data goes with the library
                from common import library_video_raw as raw

                raw.drop_clip(user, rec["day"], rec)
                if rec.get("tag"):
                    V.forget_hash(user, rec["tag"])
                n += 1
        last = res.get("LastEvaluatedKey")
        if not last:
            return n


def text_hits(user: str, words: List[str], date_from: Optional[str] = None, date_to: Optional[str] = None) -> Tuple[List[str], List[str]]:
    """The user's videos whose description (and kept speech) contains the query's words: (ids that contain ALL the words, ids that contain some), each best first. Reads only this user's
    video index rows, at most MAX_TEXT_PAGES pages."""
    if not words:
        return [], []
    lo, hi = lib.day_bounds(date_from, date_to)
    full, part, last = [], [], None
    for _ in range(MAX_TEXT_PAGES):
        res = lib.table().query(KeyConditionExpression=Key("user_id").eq(lib.check_user(user)) & Key("sk").between(f"kv#{lo}", f"kv#{hi}"), ScanIndexForward=False, **({"ExclusiveStartKey": last} if last else {}))
        for r in res.get("Items", []):
            low = str(r.get("txt") or "").lower()
            hit = sum(1 for w in words if re.search(r"\b" + re.escape(w), low))
            if hit == len(words):
                full.append(r["mid"])
            elif hit:
                part.append((hit, r["mid"]))
        last = res.get("LastEvaluatedKey")
        if not last:
            break
    return full[:50], [m for _, m in sorted(part, key=lambda x: -x[0])][:50]
