"""Three more consents, next to the AI data consent (R351, docs/R351_CODE_NOTES.md). Same mechanism as common/ai_consent.py: ONE item per account and kind in the usage table
`{user_id: "<prefix><sub>", day: "v", version, at, platform, app_version, state, ...}`, no ttl, removed by the account deletion (`common/deletion.USAGE_PREFIXES`).

  photo_meta  the time and the place of the person's photos and videos (EXIF, gallery date, video creation time). OFF until the person says yes. Withdraw: any time.
  terms       the light clickwrap line next to Sign in / Create account: "By continuing you confirm you are 18 or older and accept the Terms and Privacy Policy" (MIN_AGE below, frontend/src/data/legal.ts).
              Continuing IS the acceptance: the app sends this record right after sign-in, with the Terms version it showed. No gate, no extra box, no popup. Proof only; not withdrawable.
  marketing   "Send me news and offers" by e-mail. OFF until the person ticks it. The record is the PROOF: when, which wording version, which channel (ios/android/web), the app version and the
              IP address the request came from. Withdrawal keeps the proof of the grant and adds `withdrawn_at`. No marketing mailer exists in this code (see the notes): the record and the switch only.

The wording version is a constant HERE (WORDING): change the text in the apps and the web, raise the number, and everybody is asked again. A PUT with another version is 409 `consent_version`.
The server never trusts the client for the place or the time: `photo_meta_allowed(user)` is what the launcher, the library and the video routes ask before they keep a capture time or coordinates.
"""
import hashlib
import logging
import os
import time
from typing import Any, Dict, Optional

import boto3
from common import plans

logger = logging.getLogger()

KINDS = ("photo_meta", "terms", "marketing")
PREFIX = {"photo_meta": "consent_photo:", "terms": "consent_terms:", "marketing": "consent_mkt:"}
WORDING = {"photo_meta": 2, "terms": 1, "marketing": 1}   # raise one to ask everybody again (the text is in the apps and on the web). photo_meta 2 (R462, 4 Dec 2026): the question says what the person gets (day by day, place names); docs/CONSENT_WORDING_R462.md
MIN_AGE = 18
PLATFORMS = ("ios", "android", "web")
APP_VERSION_MAX = 32
AGE_CODE = "age_confirmation_required"
DAY_KEY = "v"

_ddb = None


def set_resource(r: Any) -> None:   # tests
    global _ddb
    _ddb = r


def _table():
    global _ddb
    if _ddb is None:
        _ddb = boto3.resource("dynamodb")
    return _ddb.Table(os.environ["USAGE_TABLE"])


def _key(kind: str, user: str) -> Dict[str, str]:
    return {"user_id": f"{PREFIX[kind]}{user}", "day": DAY_KEY}


def user_tag(user: str) -> str:
    return hashlib.sha256(f"videomk-consent\0{user}".encode()).hexdigest()[:8]


class ConsentError(Exception):
    def __init__(self, status_code: int, code: str, key: str, **extra: Any):
        super().__init__(code)
        self.status, self.code, self.key, self.extra = status_code, code, key, extra


def get(kind: str, user: str) -> Optional[Dict[str, Any]]:
    item = _table().get_item(Key=_key(kind, user), ConsistentRead=True).get("Item")
    if not item:
        return None
    rec = {"version": int(item.get("version") or 0), "at": str(item.get("at") or ""), "platform": str(item.get("platform") or ""), "app_version": str(item.get("app_version") or ""),
           "state": str(item.get("state") or "granted"), "withdrawn_at": str(item.get("withdrawn_at") or "") or None}
    if item.get("ip"):
        rec["ip"] = str(item["ip"])
    return rec


def is_granted(kind: str, rec: Optional[Dict[str, Any]]) -> bool:
    return bool(rec) and rec["state"] == "granted" and int(rec["version"]) >= WORDING[kind]


def photo_meta_allowed(user: str) -> bool:
    """True only with a stored, current, not withdrawn consent. A read problem is NOT consent: the metadata is dropped (the safe side)."""
    try:
        return is_granted("photo_meta", get("photo_meta", user))
    except Exception:   # noqa: BLE001
        logger.exception("PHOTO_META_CONSENT_READ_FAILED")
        return False


def _block(kind: str, rec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"version": WORDING[kind], "granted": is_granted(kind, rec), "at": rec["at"] if rec and is_granted(kind, rec) else None,
                           "platform": rec["platform"] if rec and is_granted(kind, rec) else None, "withdrawn_at": rec["withdrawn_at"] if rec else None}
    if kind == "terms":
        out["min_age"] = MIN_AGE
        out["accepted"] = out["granted"]
    return out


def status(user: str, loc: str, cfg: Optional[Dict[str, Any]] = None, *, read: bool = True) -> Dict[str, Any]:
    """{photo_meta: {version, granted, at, platform, withdrawn_at}, terms: {..., min_age, accepted}, marketing: {...}, privacy_url}. The same block comes in `capabilities.consents`."""
    cfg = cfg if cfg is not None else plans.config()
    out: Dict[str, Any] = {k: _block(k, get(k, user) if read else None) for k in KINDS}
    out["privacy_url"] = {"en": "https://videomk.com/privacy", "es": "https://videomk.com/es/privacy", "ko": "https://videomk.com/ko/privacy", "ja": "https://videomk.com/ja/privacy"}[loc if loc in ("es", "ko", "ja") else "en"]
    return out


def _ip(event: Optional[Dict[str, Any]]) -> str:
    ident = (((event or {}).get("requestContext") or {}).get("identity") or {})
    ip = str(ident.get("sourceIp") or "")
    return ip[:64] if all(c in "0123456789abcdefABCDEF:." for c in ip) else ""


def give(user: str, body: Any, loc: str, event: Optional[Dict[str, Any]] = None, now: Optional[float] = None, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PUT {kind, version, platform, app_version?, confirmed?}. `terms` needs confirmed=true. Same version again keeps the first date (idempotent) unless the earlier one was withdrawn."""
    if not isinstance(body, dict):
        raise ConsentError(400, "bad_request", "consent.invalid")
    kind, version, platform, app_version = body.get("kind"), body.get("version"), body.get("platform"), body.get("app_version", "")
    if kind not in KINDS or isinstance(version, bool) or not isinstance(version, int) or platform not in PLATFORMS or not isinstance(app_version, str) or len(app_version) > APP_VERSION_MAX:
        raise ConsentError(400, "bad_request", "consent.invalid")
    if kind == "terms" and body.get("confirmed") is not True:
        raise ConsentError(400, "bad_request", "consent.invalid")
    if version != WORDING[kind]:
        raise ConsentError(409, "consent_version", "consent.version", kind=kind, version=WORDING[kind])
    existing = get(kind, user)
    if is_granted(kind, existing):
        return status(user, loc, cfg)
    now = time.time() if now is None else now
    item = {**_key(kind, user), "version": WORDING[kind], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "platform": platform,
            "app_version": "".join(c for c in app_version if c.isprintable()), "state": "granted"}
    if kind == "marketing" and _ip(event):
        item["ip"] = _ip(event)   # proof that the tick came from the person's connection; kept only with this record
    _table().put_item(Item=item)
    logger.info("CONSENT_GIVEN kind=%s user=%s version=%d platform=%s", kind, user_tag(user), WORDING[kind], platform)
    return status(user, loc, cfg)


def withdraw(user: str, kind: Any, loc: str, now: Optional[float] = None, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Withdraw a permission. The proof of the grant stays (when, which wording, which channel) with `withdrawn_at` added, and state `withdrawn`; the record is gone with the account.
    Withdrawing something never given is not an error. `terms` cannot be withdrawn (it is the record that the person accepted the Terms and said they are 18 or older): 400."""
    if kind not in KINDS or kind == "terms":
        raise ConsentError(400, "bad_request", "consent.invalid")
    now = time.time() if now is None else now
    rec = get(kind, user)
    if rec and rec["state"] == "granted":
        _table().update_item(Key=_key(kind, user), UpdateExpression="SET #s = :w, withdrawn_at = :t", ExpressionAttributeNames={"#s": "state"},
                             ExpressionAttributeValues={":w": "withdrawn", ":t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))})
        logger.info("CONSENT_WITHDRAWN kind=%s user=%s", kind, user_tag(user))
    return status(user, loc, cfg)
