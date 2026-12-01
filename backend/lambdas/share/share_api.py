"""The owner's side of sharing one video by link (R349, docs/SHARE_LINK_R349.md; the first design is docs/SHARE_PREVIEWS_2026-11-28.md). Only the owner may call it.

  POST   /users/{user_id}/videos/{video_id}/share   body {"notice": "v1"} (the app showed the warning) and optionally {"replace": true} -> {shared, token, url, created_at, notice}
  GET    ...                                        is there a live link? {shared: false} or {shared: true, token, url, created_at, expires_at?}
  DELETE ...                                        turn the link off at once: {shared: false, was_shared}

One link per video: a live link comes back as it is; `replace` turns the old one off first. The link record lives in the share stack's links table (share_links.py); the video row keeps the
current token (`share_token`) so a deleted video or account takes its link with it (the watch function checks the row too). The video file is NEVER copied or given a public address:
only the two stills (preview card, poster) sit in the share bucket; the watch function (share_watch.py) signs minute-long stream URLs.
Nothing personal goes on the page: no user id, no email, no video id.
"""
import json
import logging
import os
import time
from typing import Any, Dict, Optional, Tuple

import boto3

try:
    from share import share_links, share_page
except ImportError:   # bundled flat in the share stack's function
    import share_links, share_page  # type: ignore

logger = logging.getLogger()

IMG = "image/jpeg"


def _resp(status: int, body: Dict[str, Any]) -> Dict[str, Any]:
    return {"statusCode": status, "headers": {"Content-Type": "application/json", "Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"},
            "isBase64Encoded": False, "body": json.dumps(body)}


def _sub(event: Dict[str, Any]) -> Optional[str]:
    try:
        claims = (((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt") or {}).get("claims") or {}
        return str(claims.get("sub")) if claims.get("sub") else None
    except Exception:   # noqa: BLE001
        return None


def _env() -> Tuple[str, str, str, str]:
    os.environ["LINKS_TABLE"]   # a share function without its links table must fail loudly, not create links nobody can check
    return os.environ["VIDEOS_TABLE"], os.environ["ASSETS_BUCKET"], os.environ["SHARE_BUCKET"], os.environ["SHARE_HOST"]


def _split(uri: str) -> Tuple[str, str]:
    assert uri.startswith("s3://")
    b, _, k = uri[5:].partition("/")
    return b, k


def _own_uri(uri: Any, user: str, video: str, assets: str) -> Optional[Tuple[str, str]]:
    """Only objects inside THIS video's own folder may be copied: a tampered record cannot make the share a window onto anything else."""
    if not isinstance(uri, str) or not uri.startswith("s3://"):
        return None
    b, k = _split(uri)
    return (b, k) if b == assets and k.startswith(f"videos/{user}/{video}/") and ".." not in k else None


def url_for(host: str, token: str) -> str:
    return f"https://{host}/{token}"


def _invalidate(token: str, strict: bool = False) -> None:
    """Drop the cached copy at the CDN. `strict` (the deletion paths): a failure is raised so the caller retries; otherwise it is logged and the short cache expires by itself."""
    dist = os.environ.get("DISTRIBUTION_ID")
    if not dist:
        return
    try:
        boto3.client("cloudfront").create_invalidation(DistributionId=dist, InvalidationBatch={"Paths": {"Quantity": 2, "Items": [f"/{token}", f"/{token}/*"]}, "CallerReference": f"{token}-{time.time_ns()}"})
    except Exception:   # noqa: BLE001 - the objects are already gone; the cache expires on its own (short TTL)
        logger.exception("SHARE_INVALIDATE_FAILED")
        if strict:
            raise


def _body(event: Dict[str, Any]) -> Dict[str, Any]:
    try:
        b = json.loads(event.get("body") or "{}")
        return b if isinstance(b, dict) else {}
    except Exception:   # noqa: BLE001
        return {}


def _active_link(item: Dict[str, Any], ddb: Any) -> Optional[Dict[str, Any]]:
    """The live link record of this video row, or None (no token, a token from the old static-copy design that has no record, revoked, expired)."""
    t = item.get("share_token")
    if not share_page.valid_token(t):
        return None
    rec = share_links.get(t, ddb)
    return rec if share_links.is_active(rec) and rec.get("video_id") == item.get("video_id") and rec.get("user_id") == item.get("user_id") else None


def _answer(rec: Dict[str, Any], host: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"shared": True, "token": rec["token"], "url": url_for(host, rec["token"]), "created_at": int(rec["created_at"]), "notice": share_links.NOTICE_VERSION}
    if rec.get("expires_at") is not None:
        out["expires_at"] = int(rec["expires_at"])
    return out


def create(user: str, video: str, s3: Any = None, ddb: Any = None, body: Optional[Dict[str, Any]] = None) -> Tuple[int, Dict[str, Any]]:
    """Make the link for a video the caller owns.

    * a live link already there and no `replace`: the same link comes back (a double tap changes nothing, and needs no new warning);
    * otherwise a NEW link is made, and ONLY with `notice` == the current notice version in the body: the app must have shown "Anyone with this link can watch this video..." first
      (400 `notice_required` otherwise: a client that skips the warning cannot create a public link);
    * `replace: true` turns the old link off first, so the old address stops working before the new one exists.
    """
    body = body or {}
    table_name, assets, share_bucket, host = _env()
    s3 = s3 or boto3.client("s3")
    ddb = ddb or boto3.resource("dynamodb")
    table = ddb.Table(table_name)
    item = table.get_item(Key={"video_id": video}).get("Item") or {}
    if not item or item.get("user_id") != user:
        return 404, {"code": "not_found"}
    if str(item.get("status") or "").upper() != "COMPLETE":
        return 409, {"code": "not_ready"}
    live = _active_link(item, ddb)
    if live and body.get("replace") is not True:
        return 200, _answer(live, host)
    if body.get("notice") != share_links.NOTICE_VERSION:
        return 400, {"code": "notice_required", "notice": share_links.NOTICE_VERSION}
    mp4 = _own_uri(item.get("video_uri"), user, video, assets)
    if not mp4:
        return 409, {"code": "not_ready"}
    if share_page.valid_token(item.get("share_token")):   # replace, or a leftover of the old static-copy design: take it down first
        revoke_for_video(user, video, s3=s3, ddb=ddb)
    og = _own_uri(item.get("cover_og_uri"), user, video, assets)
    own = _own_uri(item.get("cover_uri"), user, video, assets)
    token = share_page.new_token()
    rec = share_links.create(token, video, user, ddb=ddb)
    try:
        # only the STILLS are copied (the preview card and the poster); the video itself is never copied and never has a public address: the watch function signs short-lived stream URLs
        for src, name in ((og, "og.jpg"), (own, "poster.jpg")):
            if src:
                s3.copy_object(Bucket=share_bucket, Key=f"{token}/{name}", CopySource={"Bucket": src[0], "Key": src[1]}, ContentType=IMG, MetadataDirective="REPLACE", CacheControl="public, max-age=60")
        table.update_item(Key={"video_id": video}, UpdateExpression="SET share_token = :t, shared_at = :n, share_has_cover = :c, share_has_poster = :p", ConditionExpression="user_id = :u",
                          ExpressionAttributeValues={":t": token, ":n": int(rec["created_at"]), ":u": user, ":c": bool(og), ":p": bool(own)})
    except Exception:
        share_links.revoke(token, user, ddb)   # never leave a live record with no row behind it
        raise
    return 200, _answer(rec, host)


def _revoke(token: str, share_bucket: str, s3: Any, strict: bool = False) -> None:
    """Delete the four files of a share (deleting a key that is not there is not an error, so this is safe to repeat) and invalidate the CDN. `strict` also raises on a failed key or invalidation."""
    res = s3.delete_objects(Bucket=share_bucket, Delete={"Objects": [{"Key": f"{token}/{n}"} for n in share_page.FILES], "Quiet": True})
    if strict and res.get("Errors"):
        raise RuntimeError(f"S3 could not delete {len(res['Errors'])} shared files ({res['Errors'][0].get('Code')})")
    _invalidate(token, strict)


def revoke_for_video(user: str, video: str, s3: Any = None, ddb: Any = None) -> bool:
    """Turn the link off. True when there was a link to turn off.

    Order matters: the record is marked revoked FIRST (that alone makes every watch and stream request answer 404 from then on), then the row forgets the token, then the stills are deleted and
    the CDN is told. If a later step fails the link is already dead; the error is raised so the app can say so and the owner can repeat (repeating is safe)."""
    table_name, _a, share_bucket, _h = _env()
    ddb = ddb or boto3.resource("dynamodb")
    table = ddb.Table(table_name)
    item = table.get_item(Key={"video_id": video}).get("Item") or {}
    token = item.get("share_token")
    if not item or item.get("user_id") != user or not share_page.valid_token(token):
        return False
    share_links.revoke(token, user, ddb)
    table.update_item(Key={"video_id": video}, UpdateExpression="REMOVE share_token, shared_at, share_has_cover, share_has_poster", ConditionExpression="user_id = :u", ExpressionAttributeValues={":u": user})
    _revoke(token, share_bucket, s3 or boto3.client("s3"))
    return True


def state(user: str, video: str, ddb: Any = None) -> Tuple[int, Dict[str, Any]]:
    table_name, _a, _s, host = _env()
    ddb = ddb or boto3.resource("dynamodb")
    item = ddb.Table(table_name).get_item(Key={"video_id": video}).get("Item") or {}
    if not item or item.get("user_id") != user:
        return 404, {"code": "not_found"}
    rec = _active_link(item, ddb)
    return 200, (_answer(rec, host) if rec else {"shared": False})


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    pp = event.get("pathParameters") or {}
    user = _sub(event)
    if not user:
        return _resp(401, {"code": "unauthorized"})
    if pp.get("user_id") != user:
        return _resp(403, {"code": "forbidden"})
    video = pp.get("video_id") or ""
    if not video or len(video) > 80 or "/" in video:
        return _resp(400, {"code": "bad_video"})
    method = ((event.get("requestContext") or {}).get("http") or {}).get("method") or event.get("httpMethod") or ""
    try:
        if method == "POST":
            return _resp(*create(user, video, body=_body(event)))
        if method == "DELETE":
            return _resp(200, {"shared": False, "was_shared": revoke_for_video(user, video)})
        if method == "GET":
            return _resp(*state(user, video))
    except Exception:   # noqa: BLE001
        logger.exception("SHARE_FAILED")
        return _resp(500, {"code": "share_failed"})
    return _resp(405, {"code": "method"})
