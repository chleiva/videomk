"""The link record of a share (R349, docs/SHARE_LINK_R349.md): one row per link in the share stack's own table, keyed by the token.

    token (S, key) · video_id · user_id · created_at · expires_at (optional) · revoked (bool) · revoked_at · notice (the version of the warning the owner saw) · ttl (set on revoke only)

The record is the single place that says "this link works". The watch function and the report function read it with a CONSISTENT read, so a revoked link stops at the next request.
Pure helpers plus three small table calls; the callers pass their own `ddb` (tests use moto). Nothing here logs a full token.
"""
import os
import re
import time
from typing import Any, Dict, Optional

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")
NOTICE_VERSION = "v1"        # the owner saw "Anyone with this link can watch this video. They can't download it. You can turn the link off at any time."
KEEP_REVOKED_DAYS = 30       # a revoked record stays this long (audit, "this link was turned off"), then DynamoDB's TTL removes it


def short(token: Any) -> str:
    """For logs: the first 6 characters only."""
    return str(token or "")[:6] + "..."


def table(ddb: Any = None) -> Any:
    import boto3
    return (ddb or boto3.resource("dynamodb")).Table(os.environ["LINKS_TABLE"])


def get(token: str, ddb: Any = None) -> Optional[Dict[str, Any]]:
    """The record, read consistently (a revoke must be seen at once). None for a malformed token without touching the table."""
    if not isinstance(token, str) or not TOKEN_RE.match(token):
        return None
    return table(ddb).get_item(Key={"token": token}, ConsistentRead=True).get("Item") or None


def is_active(rec: Optional[Dict[str, Any]], now: Optional[float] = None) -> bool:
    if not rec or rec.get("revoked"):
        return False
    exp = rec.get("expires_at")
    return not (exp is not None and int(exp) <= int(time.time() if now is None else now))


def create(token: str, video_id: str, user_id: str, expires_at: Optional[int] = None, ddb: Any = None, now: Optional[float] = None) -> Dict[str, Any]:
    rec: Dict[str, Any] = {"token": token, "video_id": video_id, "user_id": user_id, "created_at": int(time.time() if now is None else now), "revoked": False, "notice": NOTICE_VERSION}
    if expires_at:
        rec["expires_at"] = int(expires_at)
    table(ddb).put_item(Item=rec, ConditionExpression="attribute_not_exists(#t)", ExpressionAttributeNames={"#t": "token"})
    return rec


def revoke(token: str, user_id: str, ddb: Any = None, now: Optional[float] = None) -> bool:
    """Mark it revoked (only by its owner). True when a record was changed; a missing record is not an error."""
    from botocore.exceptions import ClientError
    t = int(time.time() if now is None else now)
    try:
        table(ddb).update_item(Key={"token": token}, UpdateExpression="SET revoked = :r, revoked_at = :n, #ttl = :ttl", ConditionExpression="attribute_exists(#t) AND user_id = :u",
                               ExpressionAttributeNames={"#t": "token", "#ttl": "ttl"}, ExpressionAttributeValues={":r": True, ":n": t, ":ttl": t + KEEP_REVOKED_DAYS * 86400, ":u": user_id})
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise
