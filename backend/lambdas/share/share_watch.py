"""The public side of a shared video (R349, docs/SHARE_LINK_R349.md): the only code a stranger with a link ever reaches. No sign-in. Behind the share host's CloudFront (never cached) and an HTTP API.

  GET /{token}          the watch page (HTML, 200) while the link is live; for a link that is off, expired, unknown or malformed: the "This link was turned off" page with HTTP 404
  GET /{token}/stream   302 to a signed address of the video that lives for STREAM_TTL seconds (inline, no-store); 404 (empty body) when the link is not live
  GET /{token}/url      the same as JSON {stream_url, expires_in, title, aspect} (for clients that cannot follow a redirect); 404 {"code":"not_found"} when not live

"Live" means ALL of: a link record with that token exists and is not revoked or expired (CONSISTENT read), the video row still exists, still belongs to the record's owner, still names this token,
and is COMPLETE, and the video file is inside that owner's own folder of the assets bucket. A revoked link, a deleted video and a deleted account therefore all answer the same 404, and a 404 never says
which of "never existed", "turned off" or "malformed" it was. Every answer carries `Cache-Control: no-store`, `X-Robots-Tag: noindex`, `Referrer-Policy: no-referrer`.

The video is never copied and has no permanent address: the signed address is made per request, lives one minute, is sent as `Content-Disposition: inline`, and the player asks for a new one on every
range request (each request to /stream is a new check), so a link turned off stops handing out addresses at once; an address already handed out works for at most STREAM_TTL more seconds.
As a courtesy a request that says it is a page load (`Sec-Fetch-Dest: document|iframe|embed|object|frame`) is refused, so pasting /stream into the address bar does not start a download.
Nothing here logs a full token (first 6 characters only) or the viewer's address.
"""
import json
import logging
import os
import re
from typing import Any, Dict, Optional, Tuple

import boto3
from botocore.config import Config

try:
    from share import share_links, share_page
except ImportError:   # bundled flat in the share stack's function
    import share_links, share_page  # type: ignore

logger = logging.getLogger()

STREAM_TTL = 60
NO_PAGE = ("document", "iframe", "frame", "embed", "object")
BASE_HEADERS = {"Cache-Control": "no-store, max-age=0", "X-Robots-Tag": "noindex, nofollow, noarchive", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}
_S3 = None


def _s3() -> Any:
    global _S3
    if _S3 is None:
        _S3 = boto3.client("s3", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _S3


def _ddb() -> Any:
    return boto3.resource("dynamodb")


def _resp(status: int, body: str, ctype: str, extra: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    return {"statusCode": status, "headers": {**BASE_HEADERS, "Content-Type": ctype, **(extra or {})}, "isBase64Encoded": False, "body": body}


def _host(event: Dict[str, Any]) -> str:
    """The share host for the page's absolute addresses: the configured SHARE_HOST when there is one, else the X-Share-Host that the CDN's viewer function sets (letters, digits, dots, dashes only)."""
    configured = os.environ.get("SHARE_HOST") or ""
    if configured:
        return configured
    h = str((event.get("headers") or {}).get("x-share-host") or "").lower()
    return h if re.fullmatch(r"[a-z0-9.-]{3,253}", h) else "videomk.com"


def _lang(event: Dict[str, Any]) -> str:
    al = str((event.get("headers") or {}).get("accept-language") or "").lower()
    m = re.match(r"^\s*(es|ko|ja)\b", al)
    return m.group(1) if m else "en"


def _live(token: str, ddb: Any = None) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """(link record, video row) when the link works right now, else None. Reads are consistent: a revoke is seen by the next request."""
    ddb = ddb or _ddb()
    rec = share_links.get(token, ddb)
    if not share_links.is_active(rec):
        return None
    item = ddb.Table(os.environ["VIDEOS_TABLE"]).get_item(Key={"video_id": rec["video_id"]}, ConsistentRead=True).get("Item") or {}
    if not item or item.get("user_id") != rec.get("user_id") or item.get("share_token") != token or str(item.get("status") or "").upper() != "COMPLETE":
        return None
    return rec, item


def _file(item: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """The video's bucket and key, only when it is inside the owner's own folder of the assets bucket."""
    uri, user, video, assets = item.get("video_uri"), item.get("user_id"), item.get("video_id"), os.environ["ASSETS_BUCKET"]
    if not isinstance(uri, str) or not uri.startswith("s3://"):
        return None
    b, _, k = uri[5:].partition("/")
    return (b, k) if b == assets and k.startswith(f"videos/{user}/{video}/") and ".." not in k else None


def signed_stream_url(item: Dict[str, Any], s3: Any = None) -> Optional[str]:
    f = _file(item)
    if not f:
        return None
    return (s3 or _s3()).generate_presigned_url("get_object", ExpiresIn=STREAM_TTL, Params={
        "Bucket": f[0], "Key": f[1], "ResponseContentType": "video/mp4", "ResponseContentDisposition": "inline", "ResponseCacheControl": "no-store"})


def _off(event: Dict[str, Any], kind: str) -> Dict[str, Any]:
    if kind == "page":
        return _resp(404, share_page.render_off(_lang(event)), "text/html; charset=utf-8")
    if kind == "json":
        return _resp(404, json.dumps({"code": "not_found"}), "application/json")
    return _resp(404, "", "text/plain")


def handler(event: Dict[str, Any], context: Any = None, ddb: Any = None, s3: Any = None) -> Dict[str, Any]:
    path = str(event.get("rawPath") or "").split("?")[0]
    m = re.fullmatch(r"/([A-Za-z0-9_-]{22})(?:/(stream|url))?/?", path)
    method = ((event.get("requestContext") or {}).get("http") or {}).get("method") or "GET"
    kind = {None: "page", "stream": "stream", "url": "json"}[m.group(2)] if m else "page"
    if not m or method not in ("GET", "HEAD"):
        return _off(event, kind)
    token = m.group(1)
    if kind == "stream" and str((event.get("headers") or {}).get("sec-fetch-dest") or "").lower() in NO_PAGE:
        return _off(event, kind)
    try:
        live = _live(token, ddb)
        if not live:
            logger.info("SHARE_WATCH_MISS %s %s", share_links.short(token), kind)
            return _off(event, kind)
        rec, item = live
        if kind == "page":
            page = share_page.render(host=_host(event), token=token, title=str(item.get("title") or ""), description=share_page.blurb(item.get("youtube_description")),
                                     language=str(item.get("language") or "en")[:2].lower(), aspect=str(item.get("aspect") or "16:9"), has_cover=bool(item.get("share_has_cover")),
                                     has_poster=bool(item.get("share_has_poster")), report_link=os.environ.get("REPORT_ENABLED") == "1")
            return _resp(200, page, "text/html; charset=utf-8")
        url = signed_stream_url(item, s3)
        if not url:
            return _off(event, kind)
        if kind == "stream":
            return {"statusCode": 302, "headers": {**BASE_HEADERS, "Location": url}, "isBase64Encoded": False, "body": ""}
        return _resp(200, json.dumps({"stream_url": url, "expires_in": STREAM_TTL, "title": share_page.clean(item.get("title"), share_page.TITLE_MAX), "aspect": str(item.get("aspect") or "16:9")}), "application/json")
    except Exception:   # noqa: BLE001 - a failure never opens a link: it answers like a link that is off (503 would also be honest, but must not leak)
        logger.exception("SHARE_WATCH_FAILED %s", share_links.short(token))
        return _resp(503, "", "text/plain", {"Retry-After": "5"}) if kind != "page" else _resp(503, share_page.render_off(_lang(event)), "text/html; charset=utf-8", {"Retry-After": "5"})
