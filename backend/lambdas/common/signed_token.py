"""Small signed tokens (R264): a payload the server made, signed with the server's HMAC key, that an app sends back to say "this is what I was shown".

Used by the cancel sheet (`cancel_preview` -> cancel with the token: what stopping returns) and the edit Publish (`edit_quote` -> publish with the token: what it costs). The payload is public to
anyone who holds the token (base64 JSON, never secrets or text of the person); the signature is `mac(domain, payload)` so a token of one purpose never works for another, and the payload binds the
account. Pure: the caller passes the `mac` function (common/deletion.mac), tests pass their own.
"""
import base64
import hmac
import json
import time
from typing import Any, Callable, Dict, Optional, Tuple

VERSION = "t1"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make(domain: str, user: str, body: Dict[str, Any], mac: Callable[[str, str], str], *, ttl_s: int, now: Optional[float] = None) -> str:
    """`t1.<payload>.<signature>`; the payload carries `body` plus the account (`u`) and the expiry (`x`)."""
    now = time.time() if now is None else now
    payload = _b64(json.dumps({**body, "u": user, "x": int(now) + int(ttl_s)}, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    return f"{VERSION}.{payload}.{mac(domain, payload)[:40]}"


def read(domain: str, token: Any, user: str, mac: Callable[[str, str], str], *, now: Optional[float] = None) -> Tuple[Optional[Dict[str, Any]], str]:
    """(the payload, "ok"), (the payload, "expired"), or (None, "malformed" | "tampered" | "other_account"). Never raises."""
    now = time.time() if now is None else now
    try:
        if not isinstance(token, str) or len(token) > 900:
            return None, "malformed"
        ver, payload, sig = token.split(".")
        if ver != VERSION:
            return None, "malformed"
        if not hmac.compare_digest(sig, mac(domain, payload)[:40]):
            return None, "tampered"
        body = json.loads(_unb64(payload))
        if not isinstance(body, dict) or "u" not in body or "x" not in body:
            return None, "malformed"
    except Exception:   # noqa: BLE001 - any shape problem is a bad token, never a crash
        return None, "malformed"
    if body["u"] != user:
        return None, "other_account"
    if int(body["x"]) < now:
        return body, "expired"
    return body, "ok"
