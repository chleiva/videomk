"""A person's own data, as one JSON document (R353, GDPR Art. 15 and 20; docs/gdpr/04_DATA_SUBJECT_REQUESTS_AND_BREACH_RUNBOOK.md).

Used by the account API (`GET /users/{user_id}/account`, the web Settings button "Download my data") and by `backend/scripts/export_my_data.py` (the same document plus a zip with the files).
The caller is always the verified owner: the API checks "path user = token sub" before this is reached, and every read here is keyed by that one id (a Query on the person's own partition or index,
never a Scan). What is in it: the sign-in profile as the pool holds it, the videos (their records: request text, status, dates, cost fields), My media (the records: capture time, place name, names),
the credit wallet and ledger, and the consent records. NOT in it (a design choice, see the runbook): the picture and video FILES (the script's `--files` adds them), safety records (they are about
other people's safety too and are kept under the policy's 90 days), feedback text (the table cannot be read by the account API), payment records of the pay stack (the script adds them; Stripe and the stores
hold the invoices) and internal counters.
"""
import json
import os
import time
from typing import Any, Callable, Dict, List, Optional

import boto3
from boto3.dynamodb.conditions import Key

MAX_VIDEOS = 1000
MAX_ROWS = 5000
MAX_BODY_BYTES = 5_000_000   # API Gateway answers at most 6 MB: above this the list sections are cut and `truncated` says which
CONSENT_PREFIXES = ("aiconsent:", "consent_photo:", "consent_terms:", "consent_mkt:")
INTERNAL_MEDIA_PREFIXES = ("h#",)   # content hashes used to find duplicates: no information about the person beyond the files themselves
CLAIMS = ("email", "email_verified", "name", "given_name", "family_name", "phone_number", "preferred_username")


def _query(table: Any, limit: int, **kw: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    last = None
    while len(out) < limit:
        res = table.query(**kw, **({"ExclusiveStartKey": last} if last else {}))
        out += res.get("Items", [])
        last = res.get("LastEvaluatedKey")
        if not last:
            break
    return out[:limit]


def _table(env: str) -> Optional[Any]:
    name = os.environ.get(env)
    return boto3.resource("dynamodb").Table(name) if name else None


def _brand(user: str) -> Dict[str, Any]:
    """The saved brand, or {} (none saved, the feature is off on this stage, or it cannot be read: the export never fails for it)."""
    if not os.environ.get("ASSETS_BUCKET"):
        return {}
    try:
        from common import brand_store
        return brand_store.get_profile(user) or {}
    except Exception:   # noqa: BLE001
        return {}


def claims_profile(event: Dict[str, Any]) -> Dict[str, Any]:
    """The person's profile from the verified token's claims (the API route); the script reads the pool instead."""
    claims = (((event or {}).get("requestContext") or {}).get("authorizer") or {}).get("claims") or {}
    return {k: claims[k] for k in CLAIMS if claims.get(k) not in (None, "")}


def collect(user: str, profile: Optional[Dict[str, Any]] = None, *, now: Optional[float] = None) -> Dict[str, Any]:
    """The document for ONE account (its sub). Sections whose table is not set up on this stage are simply empty."""
    now = time.time() if now is None else now
    doc: Dict[str, Any] = {"format": "videomk-data-export-1", "user_id": user, "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "profile": profile or {}}
    videos = _table("VIDEOS_TABLE")
    doc["videos"] = _query(videos, MAX_VIDEOS, IndexName="GSI_UserVideos", KeyConditionExpression=Key("user_id").eq(user), ScanIndexForward=False) if videos else []
    media = _table("MEDIA_TABLE")
    doc["media"] = [r for r in _query(media, MAX_ROWS, KeyConditionExpression=Key("user_id").eq(user)) if not str(r.get("sk", "")).startswith(INTERNAL_MEDIA_PREFIXES)] if media else []
    wallet = _table("WALLET_TABLE")
    doc["wallet"] = _query(wallet, MAX_ROWS, KeyConditionExpression=Key("user_id").eq(user)) if wallet else []
    usage = _table("USAGE_TABLE")
    doc["brand"] = _brand(user)   # the brand kit's saved settings (docs/BRAND_KIT.md): colour, font, closing line; the logo is a file (the script's `--files` territory)
    doc["consents"] = {p.rstrip(":"): _query(usage, 50, KeyConditionExpression=Key("user_id").eq(f"{p}{user}")) for p in CONSENT_PREFIXES} if usage else {}
    return doc


def fit(doc: Dict[str, Any], limit: int = MAX_BODY_BYTES) -> Dict[str, Any]:
    """Cut the list sections (never the profile or consents) until the JSON fits an API response; `truncated` names what was cut, and the script has no such limit."""
    def size() -> int:
        return len(json.dumps(doc, default=str).encode("utf-8"))
    cut: List[str] = []
    for section in ("wallet", "media", "videos"):
        n = len(doc.get(section) or [])
        while size() > limit and doc.get(section):
            doc[section] = doc[section][: max(0, len(doc[section]) // 2)]
        if len(doc.get(section) or []) < n:
            cut.append(section)
    if cut:
        doc["truncated"] = cut
    return doc
