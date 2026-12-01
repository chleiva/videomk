"""The INTERNAL API of the video digest (R247, docs/VIDEO_DIGEST_CONTRACT_2026-11-30.md): one Lambda function, invoked DIRECTLY by the main stack's planner/launcher functions (never by an app, no HTTP route, no token). It is the mirror of
how the lv stack talks to the main stack (lv/credits.py invokes the launcher): the digest function's resource policy lets ONLY the named main-stack roles call it (backend/lv_digest_stack.py), and the event carries the verified
account in `user_id`, exactly as the launcher's `lv_*` operations do. No customer credits are touched here: the real cost of each digest is returned as `cost` (c_digest) for the caller to attribute to the video row.

Event: {"op": "start" | "status" | "get" | "estimate" | "purge", "user_id": <the account>, ...}

  start     {sources: [{ref, library_item_id | upload_id, duration_s?, words?}], }   up to 500 sources. (R314, `words: true` on a source: the spoken words are kept as `words.json` beside the digest and the speech gate is
            skipped; it is ANOTHER digest of the source, with its own id and cache entry; `get` with `inline` and `words: true`, at most 4 ids, then answers `words` for it.) Per source: ownership (a source that is not the caller's own is `not_found`, the SAME answer as a missing or deleted one: R237), the
            identity -> digest id, then ONE of: `ready` (cache hit, charge 0), `queued`/`running` (joined an identical run, charge 0), `queued` (new). One bad source never fails the others. -> {ok, results: [...], summary}
  status    {digest_ids: [...]}                      up to 500: the state of each (another person's id is `not_found`)
  get       {digest_ids, inline?, max_moments?, max_tokens?, posters?, words?}   each ready digest BY REFERENCE (`digest_key`, a signed `url` valid one hour) or, with `inline: true` (up to 100), the digest itself cut to the caller's budget
            (`posters: true` adds signed links to the posters of the moments shown)
  estimate  {sources: [{duration_s, has_audio?} | {library_item_id | upload_id, duration_s?}]}    what a start would cost, no side effect; each source says `cached` (R254)
  purge     {digest_ids | ref | all: true}           deletes the person's digests (the files and the rows): for "delete this video from My media" and for support

Refusals are `{ok: false, code}`: bad_request, too_many_sources, stopped (the ops switch stop_video_digest), not_ready (the main stack cannot be reached for library items). Per-source codes are listed in the contract.
"""
import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

from common import ops_switches
from lv import credits as lvcredits, digest as D, digest_store as DS, jobs, library_source as lvlib, media, s3store

logger = logging.getLogger()
logger.setLevel(logging.INFO)
USER_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
UPLOAD_ID = re.compile(r"^[0-9a-f]{32}\.(mp4|mov|mkv|webm|m4v)$")
REF_RE = re.compile(r"^[\w.:@-]{1,64}$")
MAX_SOURCES, MAX_INLINE, MAX_IDS = 500, 100, 500
MAX_WORDS_IDS = 4   # R314: `get` with `words` answers the word lists inline (about 60 KB for 12 minutes of speech, 1.5 MB for 4 hours): a few digests a call, well under the 6 MB of a function answer
SWITCH = "stop_video_digest"
SIGNED_SECONDS = 3600
RESOLVE_WORKERS = 8
_clients: Dict[str, Any] = {}


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def s3c() -> Any:
    if "s3" not in _clients:
        import boto3
        from botocore.client import Config
        _clients["s3"] = boto3.client("s3", region_name=_env("AWS_REGION") or "us-east-1", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _clients["s3"]


def table() -> Any:
    if "table" not in _clients:
        _clients["table"] = jobs.table()
    return _clients["table"]


def _lambda() -> Any:
    if "lambda" not in _clients:
        import boto3
        _clients["lambda"] = boto3.client("lambda")
    return _clients["lambda"]


def bucket() -> str:
    return _env("LV_BUCKET")


def originals_bucket() -> str:
    return _env("LV_ORIGINALS_BUCKET") or bucket()


def _stopped() -> bool:
    try:
        return ops_switches.state().get(SWITCH) is True
    except Exception:   # noqa: BLE001 - fails open, like every switch
        return False


def _send(ids: List[str]) -> None:
    sender = _clients.get("send")
    if sender:
        sender(ids)
        return
    import boto3
    q = boto3.client("sqs")
    for i in range(0, len(ids), 10):
        entries = [{"Id": str(k), "MessageBody": json.dumps({"digest_id": d})} for k, d in enumerate(ids[i:i + 10])]
        q.send_message_batch(QueueUrl=_env("DIGEST_QUEUE_URL"), Entries=entries)


# ------------------------------------------------------------------------------------------------ one source: who owns it, what is it
class SourceError(Exception):
    def __init__(self, status: str, **extra: Any):
        super().__init__(status)
        self.status, self.extra = status, extra


def resolve_source(user: str, spec: Any) -> Dict[str, Any]:
    """The facts of ONE source for the caller's own account: {ident, key, duration_s, has_audio, width, height, codec}. Raises SourceError: not_found (also another person's, a deleted one, one that failed), not_video, not_ready, unreadable,
    too_long, too_big, invalid. A library item is looked up by the main stack in the caller's own partition (lv/library_source.resolve: R237); an upload must be `orig/<user>/<id>` of the lv upload bucket."""
    if not isinstance(spec, dict):
        raise SourceError("invalid")
    lid, uid = spec.get("library_item_id"), spec.get("upload_id")
    if (lid is None) == (uid is None):
        raise SourceError("invalid")
    if lid is not None:
        try:
            item = lvlib.resolve(user, lid, _clients.get("launcher") or _lambda())
        except lvlib.LibraryItemError as e:
            raise SourceError({"library_item_not_found": "not_found", "library_item_not_video": "not_video", "library_item_not_ready": "not_ready", "unreadable": "unreadable"}.get(e.code, "invalid"), **({"retry_after_s": e.retry_after_s} if e.retry_after_s else {})) from e
        except lvcredits.CreditsUnavailable as e:
            logger.exception("DIGEST_LIBRARY_UNAVAILABLE")
            raise SourceError("not_ready", retry_after_s=60) from e
        dur = float(item["minutes"]) * 60.0
        facts = {"key": item["key"], "ident": D.source_ident("library", str(lid), item["size_bytes"], dur), "duration_s": dur, "has_audio": bool(item["has_audio"]), "width": item["width"], "height": item["height"], "codec": item["codec"]}
    else:
        if not isinstance(uid, str) or not UPLOAD_ID.match(uid):
            raise SourceError("invalid")
        key = f"orig/{user}/{uid}"
        if not lvlib.own_original(user, key):
            raise SourceError("not_found")
        try:
            head = s3c().head_object(Bucket=originals_bucket(), Key=key)
        except Exception as e:   # noqa: BLE001
            if getattr(e, "response", {}).get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound", "403"):   # a missing object answers 403 without the list right
                raise SourceError("not_found") from e
            raise
        size = int(head["ContentLength"])
        dur = spec.get("duration_s")
        has_audio, w, h, codec = True, 0, 0, ""
        if not isinstance(dur, (int, float)) or isinstance(dur, bool) or dur <= 0:   # no hint from the caller: read the facts of the original in place (ranged reads, nothing downloaded)
            try:
                f = (_clients.get("probe") or (lambda k, s: media.probe(s3store.presign_get(s3c(), originals_bucket(), k, 900), size_bytes=s)))(key, size)
            except Exception as e:   # noqa: BLE001
                raise SourceError("unreadable") from e
            if not f.get("has_video"):
                raise SourceError("unreadable")
            dur, has_audio, w, h, codec = float(f["duration_s"]), bool(f.get("has_audio")), int(f.get("width") or 0), int(f.get("height") or 0), str(f.get("codec") or "")
        facts = {"key": key, "ident": D.source_ident("upload", uid, size, float(dur), str(head.get("ETag") or "")), "duration_s": float(dur), "has_audio": has_audio, "width": w, "height": h, "codec": codec}
    if facts["duration_s"] < 1.0:
        raise SourceError("unreadable")
    if facts["duration_s"] > D.MAX_SOURCE_S + 60:
        raise SourceError("too_long", max_s=int(D.MAX_SOURCE_S))
    if facts["ident"]["size_bytes"] > D.MAX_SOURCE_BYTES:
        raise SourceError("too_big")
    return facts


def _clean_ref(spec: Any, i: int) -> str:
    r = spec.get("ref") if isinstance(spec, dict) else None
    return str(r) if isinstance(r, (str, int)) and REF_RE.match(str(r)) else f"#{i}"


# ------------------------------------------------------------------------------------------------ start
def start(user: str, event: Dict[str, Any]) -> Dict[str, Any]:
    srcs = event.get("sources")
    if not isinstance(srcs, list) or not srcs:
        return {"ok": False, "code": "bad_request"}
    if len(srcs) > MAX_SOURCES:
        return {"ok": False, "code": "too_many_sources", "max": MAX_SOURCES}
    if _stopped():
        return {"ok": False, "code": "stopped", "retry_after_s": 300}
    t = table()

    def resolve(item: Tuple[int, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[SourceError]]:
        try:
            return resolve_source(user, item[1]), None
        except SourceError as e:
            return None, e
        except Exception as e:   # noqa: BLE001 - one bad source never fails the others
            logger.exception("DIGEST_RESOLVE_FAILED")
            return None, SourceError("error", detail=type(e).__name__)
    with ThreadPoolExecutor(max_workers=min(RESOLVE_WORKERS, len(srcs))) as ex:
        resolved = list(ex.map(resolve, list(enumerate(srcs))))
    results: List[Dict[str, Any]] = []
    to_queue: List[str] = []
    seen: Dict[str, Dict[str, Any]] = {}
    total_est = 0.0
    for i, (spec, (facts, err)) in enumerate(zip(srcs, resolved)):
        ref = _clean_ref(spec, i)
        if err is not None or facts is None:
            results.append({"ref": ref, "status": err.status if err else "error", **(err.extra if err else {})})
            continue
        try:
            words = isinstance(spec, dict) and spec.get("words") is True   # R314: keep the spoken words (its own digest id: see lv/digest.WORDS_VERSION)
            did = D.digest_id(user, facts["ident"], D.WORDS_VERSION) if words else D.digest_id(user, facts["ident"])
            if did in seen:   # the same source twice in one call: one digest
                results.append({**seen[did], "ref": ref})
                continue
            est = D.estimate_cost(facts["duration_s"], facts["has_audio"])
            light = D.is_light(facts["duration_s"])
            row = DS.new_row(did, user, facts["ident"], facts["key"], duration_s=facts["duration_s"], has_audio=facts["has_audio"], width=facts["width"], height=facts["height"], codec=facts["codec"], light=light, est_usd=est["max_usd"],
                             **({"words": True} if words else {}))
            if words:   # no speech gate: all the sound is transcribed, so the worst case is the expected case
                est = {**est, "typical_usd": est["max_usd"]}
            peek = DS.get(t, did)
            blocked = None if DS.is_free(peek, time.time()) else DS.reserve_budget(t, user, est["max_usd"])
            reserved = (not DS.is_free(peek, time.time())) and not blocked
            if blocked:
                r = {"ref": ref, "digest_id": did, "status": "paused", "reason": "daily_ceiling_" + blocked, "retry_after_s": _seconds_to_midnight()}
                results.append(r)
                seen[did] = {k: v for k, v in r.items() if k != "ref"}
                continue
            day = DS.day_of()
            action, cur = DS.claim(t, row)
            if action in ("started", "restarted"):
                if reserved:
                    t.update_item(Key={"job_id": did}, UpdateExpression="SET reserved_micros = :m, rday = :d REMOVE budget_settled", ExpressionAttributeValues={":m": int(round(est["max_usd"] * 1e6)), ":d": day})
                to_queue.append(did)
                total_est += est["typical_usd"]
                r = {"ref": ref, **DS.status_view({**cur, "state": "queued"}), "light": light, "est_usd": est["typical_usd"], "charge_usd": est["typical_usd"], "action": action}
            else:   # joined, cached, refused, failed: nothing new is paid for, so nothing stays reserved
                if reserved:
                    DS.settle_budget(t, user, day, est["max_usd"], 0.0)
                r = {"ref": ref, **DS.status_view(cur, cached=(action == "cached")), "charge_usd": 0.0, "action": action}
            results.append(r)
            seen[did] = {k: v for k, v in r.items() if k != "ref"}
        except Exception as e:   # noqa: BLE001 - one bad source never fails the others
            logger.exception("DIGEST_START_ONE_FAILED")
            results.append({"ref": ref, "status": "error", "detail": type(e).__name__})
    if to_queue:
        try:
            _send(to_queue)
        except Exception:   # noqa: BLE001 - the rows are there: the hourly sweeper queues them again
            logger.exception("DIGEST_QUEUE_FAILED")
    summ: Dict[str, Any] = {"sources": len(srcs), "new": len(to_queue), "cached": sum(1 for r in results if r.get("action") == "cached"), "joined": sum(1 for r in results if r.get("action") == "joined"),
                            "errors": sum(1 for r in results if r["status"] in ("not_found", "not_video", "not_ready", "unreadable", "too_long", "too_big", "invalid", "error")), "paused": sum(1 for r in results if r["status"] == "paused"),
                            "est_usd": round(total_est, 4)}
    return {"ok": True, "results": results, "summary": summ}


def _seconds_to_midnight() -> int:
    n = time.time()
    return int((int(n // 86400) + 1) * 86400 - n)


# ------------------------------------------------------------------------------------------------ status, get
def _ids(event: Dict[str, Any], cap: int) -> Optional[List[str]]:
    ids = event.get("digest_ids")
    if not isinstance(ids, list) or not ids or len(ids) > cap or not all(isinstance(i, str) for i in ids):
        return None
    return list(dict.fromkeys(ids))


def _rows(ids: List[str]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    valid = [i for i in ids if D.ID_RE.match(i)]
    if not valid:
        return out
    import boto3
    res = boto3.resource("dynamodb")
    name = _env("LV_JOBS_TABLE")
    for i in range(0, len(valid), 100):
        req = {name: {"Keys": [{"job_id": d} for d in valid[i:i + 100]], "ConsistentRead": True}}
        for _ in range(3):
            r = res.batch_get_item(RequestItems=req)
            for it in r.get("Responses", {}).get(name, []):
                out[it["job_id"]] = it
            req = r.get("UnprocessedKeys") or {}
            if not req:
                break
    return out


def _mine(row: Optional[Dict[str, Any]], user: str) -> bool:
    return bool(row and row.get("kind") == "digest" and row.get("owner") == user)


def status(user: str, event: Dict[str, Any]) -> Dict[str, Any]:
    ids = _ids(event, MAX_IDS)
    if ids is None:
        return {"ok": False, "code": "bad_request"}
    rows = _rows(ids)
    return {"ok": True, "results": [DS.status_view(rows[i]) if _mine(rows.get(i), user) else {"digest_id": i, "status": "not_found"} for i in ids]}


def get(user: str, event: Dict[str, Any]) -> Dict[str, Any]:
    inline = event.get("inline") is True
    ids = _ids(event, MAX_INLINE if inline else MAX_IDS)
    if ids is None:
        return {"ok": False, "code": "bad_request" if not inline or not isinstance(event.get("digest_ids"), list) or len(event.get("digest_ids") or []) <= MAX_INLINE else "too_many_inline", "max": MAX_INLINE}
    mm = event.get("max_moments")
    mt = event.get("max_tokens")
    want_words = event.get("words") is True   # R314: the spoken words of a digest that kept them, inline (only with `inline`, at most MAX_WORDS_IDS ids)
    if want_words and (not inline or len(ids) > MAX_WORDS_IDS):
        return {"ok": False, "code": "too_many_words", "max": MAX_WORDS_IDS}
    mm = int(mm) if isinstance(mm, int) and not isinstance(mm, bool) and mm > 0 else None
    mt = int(mt) if isinstance(mt, int) and not isinstance(mt, bool) and mt > 0 else None
    rows = _rows(ids)
    out: List[Dict[str, Any]] = []
    for i in ids:
        row = rows.get(i)
        if not _mine(row, user):
            out.append({"digest_id": i, "status": "not_found"})
            continue
        view = DS.status_view(row)
        if row.get("state") == "ready" and not DS._expired(row, time.time()):
            key = str(row.get("digest_key") or "")
            if not key.startswith(f"dg/{user}/"):   # defence in depth: whatever the row says, only this person's own prefix is ever signed or read
                out.append({"digest_id": i, "status": "not_found"})
                continue
            if inline:
                try:
                    doc = json.loads(s3c().get_object(Bucket=bucket(), Key=key)["Body"].read().decode("utf-8"))
                except Exception:   # noqa: BLE001 - the 30-day rule removed it before the row's TTL did
                    out.append({"digest_id": i, "status": "expired"})
                    continue
                view["digest"] = D.view(doc, mm, mt)
                wkey = str(row.get("words_key") or "")
                if want_words and wkey.startswith(f"dg/{user}/"):   # only this person's own prefix, like the digest itself
                    try:
                        view["words"] = json.loads(s3c().get_object(Bucket=bucket(), Key=wkey)["Body"].read().decode("utf-8"))
                    except Exception:   # noqa: BLE001 - the words are gone: the caller goes on without them
                        logger.exception("DIGEST_WORDS_UNREADABLE")
                if event.get("posters") is True:   # signed links to the posters of the moments shown (only keys under this person's own digest prefix)
                    pre = D.prefix(user, i) + "poster/"
                    view["poster_urls"] = {m["id"]: s3store.presign_get(s3c(), bucket(), m["poster_key"], SIGNED_SECONDS) for m in view["digest"]["moments"] if str(m.get("poster_key") or "").startswith(pre)}
            else:
                view.update(digest_key=key, url=s3store.presign_get(s3c(), bucket(), key, SIGNED_SECONDS), url_expires_s=SIGNED_SECONDS)
        elif row.get("state") == "ready":
            view["status"] = "expired"
        out.append(view)
    return {"ok": True, "results": out}


def estimate(user: str, event: Dict[str, Any]) -> Dict[str, Any]:
    """What a start would cost, no side effect (nothing is queued, reserved or written). R254: every source answers `cached` (True: a start is answered from the cache, charge 0) so the quote's price and ETA can be honest.
    A source that names `library_item_id` or `upload_id` is resolved like `start` does (only the caller's own; its real length and sound replace the hints, and a refusal is that source's `status`; with a `duration_s`
    hint a source that cannot be resolved still gets an estimate, `cached` False); a source with only `duration_s` is not known to the cache: `cached` False."""
    srcs = event.get("sources")
    if not isinstance(srcs, list) or not srcs or len(srcs) > MAX_SOURCES:
        return {"ok": False, "code": "bad_request"}
    rows, tot = [], {"typical_usd": 0.0, "max_usd": 0.0, "charge_usd": 0.0}
    now = time.time()
    for i, s in enumerate(srcs):
        ref, d, audio, cached = _clean_ref(s, i), (s.get("duration_s") if isinstance(s, dict) else None), (s.get("has_audio") if isinstance(s, dict) else None), False
        if isinstance(s, dict) and (s.get("library_item_id") is not None or s.get("upload_id") is not None):
            try:
                facts = resolve_source(user, s)
                d, audio = facts["duration_s"], facts["has_audio"]
                cached = DS.is_cached(DS.get(table(), D.digest_id(user, facts["ident"], D.WORDS_VERSION) if s.get("words") is True else D.digest_id(user, facts["ident"])), now)
            except SourceError as e:
                if not isinstance(d, (int, float)) or isinstance(d, bool) or d <= 0:
                    rows.append({"ref": ref, "status": e.status, "cached": False, **e.extra})
                    continue
            except Exception:   # noqa: BLE001 - an estimate never fails for one source: it falls back on the hint
                logger.exception("DIGEST_ESTIMATE_RESOLVE_FAILED")
        if not isinstance(d, (int, float)) or isinstance(d, bool) or d <= 0:
            rows.append({"ref": ref, "status": "invalid", "cached": False})
            continue
        e = D.estimate_cost(float(d), (audio is not False))
        if isinstance(s, dict) and s.get("words") is True:   # R314: no speech gate for a digest that keeps the words
            e = {**e, "typical_usd": e["max_usd"]}
        charge = 0.0 if cached else e["typical_usd"]
        rows.append({"ref": ref, "light": D.is_light(float(d)), "moments_cap": D.moments_cap(float(d)), "cached": cached, "charge_usd": charge, **e})
        tot["typical_usd"] += e["typical_usd"]
        tot["max_usd"] += e["max_usd"]
        tot["charge_usd"] += charge
    return {"ok": True, "results": rows, "total": {k: round(v, 4) for k, v in tot.items()}}


# ------------------------------------------------------------------------------------------------ purge
def purge(user: str, event: Dict[str, Any]) -> Dict[str, Any]:
    """Deletes the person's digests: their files (`dg/<user>/<id>/`) and rows. `all: true`, or `ref` (a library item id or an upload id: every digest of that source), or `digest_ids`. Running digests are not touched (they end by
    themselves; purge again after)."""
    from boto3.dynamodb.conditions import Attr
    t = table()
    if event.get("all") is True:
        flt = Attr("kind").eq("digest") & Attr("owner").eq(user)
    elif isinstance(event.get("ref"), str) and REF_RE.match(event["ref"]):
        flt = Attr("kind").eq("digest") & Attr("owner").eq(user) & Attr("source.ref").eq(event["ref"])
    elif _ids(event, MAX_IDS):
        flt = None
    else:
        return {"ok": False, "code": "bad_request"}
    rows: List[Dict[str, Any]] = []
    if flt is None:
        got = _rows(_ids(event, MAX_IDS) or [])
        rows = [r for r in got.values() if _mine(r, user)]
    else:
        kw: Dict[str, Any] = {"FilterExpression": flt}
        while True:
            r = t.scan(**kw)
            rows += r.get("Items", [])
            if "LastEvaluatedKey" not in r:
                break
            kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]
    n_files = n_rows = skipped = 0
    for row in rows:
        if row.get("state") in DS.OPEN_STATES:
            skipped += 1
            continue
        n_files += s3store.delete_prefix(s3c(), bucket(), D.prefix(user, row["job_id"]))
        t.delete_item(Key={"job_id": row["job_id"]}, ConditionExpression="#o = :u", ExpressionAttributeNames={"#o": "owner"}, ExpressionAttributeValues={":u": user})
        n_rows += 1
    return {"ok": True, "digests": n_rows, "files": n_files, "skipped_running": skipped}


OPS = {"start": start, "status": status, "get": get, "estimate": estimate, "purge": purge}


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Direct invoke. Never answers with an exception for a bad request; unexpected errors are logged and answered `{ok: false, code: "error"}`."""
    ev = event if isinstance(event, dict) else {}
    user, op = str(ev.get("user_id") or ""), str(ev.get("op") or "")
    if "requestContext" in ev or "httpMethod" in ev or not USER_RE.match(user) or op not in OPS:   # an HTTP-shaped event can never reach an operation (like the launcher's lv_* operations)
        return {"ok": False, "code": "bad_request"}
    try:
        return OPS[op](user, ev)
    except Exception:   # noqa: BLE001
        logger.exception("DIGEST_API_FAILED op=%s", op)
        return {"ok": False, "code": "error"}
