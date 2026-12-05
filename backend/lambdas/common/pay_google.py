"""Google Play Billing on the server (R280, docs/PAYMENTS_DESIGN_2026-11-30.md 3.5, docs/PAYMENTS_SLICE2_2026-11-30.md): a thin Play Developer API client, the check of Google's Pub/Sub push, and the
adapter from Play's facts to the entitlement engine (common/pay_engine.py: the same `SubUpdate`, nothing forked).

No SDK and no layer. Everything is the standard library, so the Lambda runtime already has what it needs:
  * the service-account sign-in is a JWT signed RS256 with a small pure-Python RSA (PKCS#8 parse, PKCS#1 v1.5 padding, `pow`), checked in the tests against OpenSSL and `cryptography`;
  * the Play Developer API and Google's token endpoint are plain HTTPS through urllib (the same way pay_stripe talks to Stripe);
  * the OIDC token Google's Pub/Sub puts on a push (RS256) is verified against Google's published keys (JWKS), audience and service account email taken from the secret.
Nothing here runs without a key: tests use FakeGoogle (tests/pay_fakes.py) and payloads written by hand in the shapes Google documents (M: the field names are from Google's reference as I know
it; no real call was ever made, so check one real answer against `subscriptionsv2.get` at the first licence-tester purchase).

Rules (design 3.2): the server decides, notifications are HINTS, Google is the TRUTH. Every handler re-reads the subscription with `purchases.subscriptionsv2.get` and applies it idempotently, so a
duplicate, late or out-of-order notification cannot corrupt state. The purchase must carry this account's obfuscated id (HMAC of the account id with a per-stage key) or it is refused. A purchase
token is a bearer secret: it is stored only on its own subscription row (needed to re-read it) and never logged. Secrets are read at run time from Secrets Manager by NAME.
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from common import entitlements, pay_catalog, pay_engine as eng, pay_metrics, plans
from common.pay_stripe import PayError

logger = logging.getLogger()

CHANNEL = "google"
API_BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
SCOPE = "https://www.googleapis.com/auth/androidpublisher"
DEFAULT_PACKAGE = "com.videomk.app"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
VERIFY_PER_HOUR = 20           # design knob `verify_per_hour` (not in the knob table yet: a constant until real traffic)
MAX_RESTORE = 10               # purchases one restore call may check
LEEWAY_S = 60

# Real-time developer notification types (subscriptionNotification.notificationType). Every type except REVOKED is only a hint to look again.
NOTIFICATION_NAMES = {1: "RECOVERED", 2: "RENEWED", 3: "CANCELED", 4: "PURCHASED", 5: "ON_HOLD", 6: "IN_GRACE_PERIOD", 7: "RESTARTED", 8: "PRICE_CHANGE_CONFIRMED", 9: "DEFERRED", 10: "PAUSED",
                      11: "PAUSE_SCHEDULE_CHANGED", 12: "REVOKED", 13: "EXPIRED", 20: "PENDING_PURCHASE_CANCELED", 22: "PRICE_STEP_UP_CONSENT_UPDATED"}
REVOKED = 12

_secret_cache: Dict[str, Dict[str, Any]] = {}


class PushAuthError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ----------------------------------------------------------------------------- secrets and the obfuscated account id
def load_secrets(name: Optional[str] = None) -> Dict[str, Any]:
    """The Secrets Manager secret `videomk/<stage>/pay/google` (name in GOOGLE_SECRET_NAME): {service_account (the key file's JSON, as text or an object), package_name?, push_audience, push_email, link_key}.
    Cached per container for a few minutes."""
    name = name or os.environ.get("GOOGLE_SECRET_NAME", "")
    hit = _secret_cache.get(name)
    if hit and time.time() - hit["at"] < 300:
        return hit["v"]
    import boto3
    value = json.loads(boto3.client("secretsmanager").get_secret_value(SecretId=name)["SecretString"])
    if not isinstance(value, dict):
        raise ValueError("the Google secret must be a JSON object")
    _secret_cache[name] = {"at": time.time(), "v": value}
    return value


def package_name(secrets: Dict[str, Any]) -> str:
    return str(secrets.get("package_name") or DEFAULT_PACKAGE)


def obfuscated_id(link_key: str, user: str) -> str:
    """The value the app passes to `setObfuscatedAccountId`: HMAC-SHA256(per-stage key, account id), 32 hex characters. Opaque, stable, not personal data (design 3.5)."""
    if not link_key:
        raise ValueError("link_key missing")
    return hmac.new(str(link_key).encode(), str(user).encode(), hashlib.sha256).hexdigest()[:32]


def link_obfuscated(obf: str, user: str) -> None:
    """The way back from Google's notification to the account (a notification carries the obfuscated id, not the account)."""
    eng.table().put_item(Item={"pk": f"LINK#GOOGLE#{obf}", "sk": "META", "user_id": user})


def user_of_obfuscated(obf: str) -> Optional[str]:
    return (eng._get(f"LINK#GOOGLE#{obf}") or {}).get("user_id")


def sub_id(token: str) -> str:
    """The store subscription id of a purchase token: a hash, so the token does not sit in a key or a log. The row keeps the token itself (needed to re-read the subscription)."""
    return "g_" + hashlib.sha256(str(token).encode()).hexdigest()[:40]


def token_tag(token: str) -> str:
    return hashlib.sha256(str(token).encode()).hexdigest()[:10]


# ----------------------------------------------------------------------------- RSA (RS256) with the standard library only
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def _der(data: bytes, pos: int = 0) -> Tuple[int, bytes, int]:
    tag = data[pos]
    length = data[pos + 1]
    pos += 2
    if length & 0x80:
        count = length & 0x7F
        length = int.from_bytes(data[pos:pos + count], "big")
        pos += count
    return tag, data[pos:pos + length], pos + length


def _items(data: bytes) -> List[Tuple[int, bytes]]:
    out, pos = [], 0
    while pos < len(data):
        tag, content, pos = _der(data, pos)
        out.append((tag, content))
    return out


def parse_private_key(pem: str) -> Tuple[int, int]:
    """(n, d) from a PEM RSA private key: PKCS#8 (`BEGIN PRIVATE KEY`, what a service-account file holds) or PKCS#1 (`BEGIN RSA PRIVATE KEY`)."""
    lines = [ln.strip() for ln in str(pem).strip().splitlines() if ln.strip() and not ln.startswith("-----")]
    der = base64.b64decode("".join(lines))
    tag, body, _ = _der(der)
    if tag != 0x30:
        raise ValueError("not a private key")
    parts = _items(body)
    if len(parts) >= 3 and parts[0][0] == 0x02 and parts[1][0] == 0x30 and parts[2][0] == 0x04:   # PKCS#8: version, algorithm, OCTET STRING holding the PKCS#1 key
        _, body, _ = _der(parts[2][1])
        parts = _items(body)
    ints = [int.from_bytes(c, "big") for t, c in parts if t == 0x02]
    if len(ints) < 4:
        raise ValueError("not an RSA private key")
    return ints[1], ints[3]


def _emsa(data: bytes, k: int) -> bytes:
    t = _SHA256_PREFIX + hashlib.sha256(data).digest()
    return b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t


def rs256_sign(n: int, d: int, data: bytes) -> bytes:
    k = (n.bit_length() + 7) // 8
    return pow(int.from_bytes(_emsa(data, k), "big"), d, n).to_bytes(k, "big")


def rs256_verify(n: int, e: int, data: bytes, sig: bytes) -> bool:
    k = (n.bit_length() + 7) // 8
    if len(sig) != k:
        return False
    return hmac.compare_digest(pow(int.from_bytes(sig, "big"), e, n).to_bytes(k, "big"), _emsa(data, k))


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign_jwt(claims: Dict[str, Any], pem: str, *, kid: Optional[str] = None) -> str:
    header = {"alg": "RS256", "typ": "JWT", **({"kid": kid} if kid else {})}
    signing = _b64u(json.dumps(header, separators=(",", ":")).encode()) + "." + _b64u(json.dumps(claims, separators=(",", ":")).encode())
    n, d = parse_private_key(pem)
    return signing + "." + _b64u(rs256_sign(n, d, signing.encode()))


def service_account_assertion(sa: Dict[str, Any], *, now: float, scope: str = SCOPE) -> str:
    return sign_jwt({"iss": sa["client_email"], "scope": scope, "aud": sa.get("token_uri") or TOKEN_URL, "iat": int(now), "exp": int(now) + 3300}, sa["private_key"], kid=sa.get("private_key_id"))


# ----------------------------------------------------------------------------- the check of Google's Pub/Sub push (OIDC token)
_jwks_cache: Dict[str, Any] = {"at": 0.0, "keys": None}


def fetch_jwks() -> Dict[str, Any]:
    req = urllib.request.Request(JWKS_URL, headers={"User-Agent": os.environ.get("HTTP_USER_AGENT", "videomk/1.0")})
    with urllib.request.urlopen(req, timeout=5) as res:   # noqa: S310 - fixed https URL
        return json.loads(res.read().decode())


def _key_for(kid: str, loader: Callable[[], Dict[str, Any]], now: float) -> Optional[Tuple[int, int]]:
    for attempt in (0, 1):   # a key Google rotated in after our cache: refetch once, never more
        if _jwks_cache["keys"] is None or now - _jwks_cache["at"] > 3600 or attempt == 1:
            _jwks_cache.update({"keys": loader(), "at": now})
        for k in (_jwks_cache["keys"] or {}).get("keys", []):
            if k.get("kid") == kid and k.get("kty") == "RSA":
                return int.from_bytes(_unb64u(k["n"]), "big"), int.from_bytes(_unb64u(k["e"]), "big")
    return None


def verify_push_token(authorization: str, *, audience: str, email: str, now: Optional[float] = None, jwks: Optional[Callable[[], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The `Authorization: Bearer <JWT>` of a Pub/Sub push with authentication on. RS256 only, signed by one of Google's keys, issuer Google, audience the one we configured, `email` the push
    subscription's service account and verified, not expired. Returns the claims; raises PushAuthError (the caller answers 401). FAILS CLOSED: nothing configured, nothing accepted."""
    now = time.time() if now is None else now
    if not audience or not email:
        raise PushAuthError("not_configured")
    scheme, _, token = str(authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise PushAuthError("missing_token")
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise PushAuthError("malformed")
    try:
        header = json.loads(_unb64u(parts[0]))
        claims = json.loads(_unb64u(parts[1]))
        sig = _unb64u(parts[2])
    except Exception:   # noqa: BLE001
        raise PushAuthError("malformed") from None
    if not isinstance(header, dict) or not isinstance(claims, dict) or header.get("alg") != "RS256" or not header.get("kid"):
        raise PushAuthError("bad_algorithm")   # never `none`, never HS256
    try:
        key = _key_for(str(header["kid"]), jwks or fetch_jwks, now)
    except Exception:   # noqa: BLE001 - cannot reach Google's keys: nothing is accepted (Pub/Sub retries)
        raise PushAuthError("keys_unavailable") from None
    if key is None or not rs256_verify(key[0], key[1], (parts[0] + "." + parts[1]).encode(), sig):
        raise PushAuthError("bad_signature")
    if claims.get("iss") not in ISSUERS:
        raise PushAuthError("bad_issuer")
    aud = claims.get("aud")
    if aud != audience and not (isinstance(aud, list) and audience in aud):
        raise PushAuthError("bad_audience")
    if str(claims.get("email") or "").lower() != email.lower() or claims.get("email_verified") is not True:
        raise PushAuthError("bad_email")
    try:
        exp = float(claims.get("exp"))
    except (TypeError, ValueError):
        raise PushAuthError("no_expiry") from None
    if now > exp + LEEWAY_S:
        raise PushAuthError("expired")
    return claims


# ----------------------------------------------------------------------------- the client
class Transport:
    """urllib with timeouts. request() -> (status, parsed JSON or None). A network failure raises PayError 502; an HTTP error is returned as its status."""

    def request(self, method: str, url: str, *, headers: Optional[Dict[str, str]] = None, data: Optional[bytes] = None) -> Tuple[int, Any]:
        h = {"User-Agent": os.environ.get("HTTP_USER_AGENT", "videomk/1.0"), **(headers or {})}
        req = urllib.request.Request(url, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=15) as res:   # noqa: S310 - fixed https hosts
                status, raw = res.status, res.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        except Exception:   # noqa: BLE001
            pay_metrics.emit("GoogleError", dims={"call": "network"})
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable") from None
        try:
            return status, (json.loads(raw.decode()) if raw else None)
        except ValueError:
            return status, None


class GoogleClient:
    """The Play Developer API calls the server needs. The interface (get_subscription, acknowledge, revoke) is what the adapter and the tests (FakeGoogle) use."""

    def __init__(self, secrets: Dict[str, Any], transport: Optional[Any] = None, clock: Callable[[], float] = time.time):
        sa = secrets.get("service_account")
        self._sa = json.loads(sa) if isinstance(sa, str) else sa
        if not isinstance(self._sa, dict) or not self._sa.get("client_email") or not self._sa.get("private_key"):
            raise ValueError("the Google secret needs the service account key")
        self.package = package_name(secrets)
        self._t = transport or Transport()
        self._clock = clock
        self._access: Optional[Tuple[str, float]] = None

    def _bearer(self) -> str:
        now = self._clock()
        if self._access and now < self._access[1] - 60:
            return self._access[0]
        body = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": service_account_assertion(self._sa, now=now)}).encode()
        status, res = self._t.request("POST", self._sa.get("token_uri") or TOKEN_URL, headers={"Content-Type": "application/x-www-form-urlencoded"}, data=body)
        if status != 200 or not isinstance(res, dict) or not res.get("access_token"):
            pay_metrics.emit("GoogleError", dims={"call": "auth"})
            logger.error("PAY_GOOGLE_AUTH_FAILED status=%s", status)   # no body: it may echo the assertion
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")
        self._access = (str(res["access_token"]), now + int(res.get("expires_in") or 3600))
        return self._access[0]

    def _call(self, method: str, path: str, body: Optional[Dict[str, Any]] = None, *, call: str) -> Tuple[int, Any]:
        headers = {"Authorization": f"Bearer {self._bearer()}", "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        status, res = self._t.request(method, f"{API_BASE}/applications/{urllib.parse.quote(self.package, safe='')}/{path}", headers=headers, data=data)
        if status in (401, 403):
            self._access = None
            pay_metrics.emit("GoogleError", dims={"call": call, "status": "auth"})
            logger.error("PAY_GOOGLE_API_DENIED call=%s status=%s", call, status)   # the service account is not invited in Play Console, or the API is off
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")
        if status == 429 or status >= 500:
            pay_metrics.emit("GoogleError", dims={"call": call, "status": "server"})
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")
        return status, res

    def get_subscription(self, token: str) -> Dict[str, Any]:
        """purchases.subscriptionsv2.get. A token Google does not know (or that is not for this app) is a refusal: verification_failed."""
        status, res = self._call("GET", f"purchases/subscriptionsv2/tokens/{urllib.parse.quote(token, safe='')}", call="get")
        if status != 200 or not isinstance(res, dict):
            pay_metrics.emit("VerifyFailed", dims={"channel": CHANNEL})
            raise PayError(400, "verification_failed", "plan.pay.verification_failed")
        return res

    def acknowledge(self, product_id: str, token: str) -> None:
        """purchases.subscriptions.acknowledge (inside three days or Google refunds the purchase). Already acknowledged is fine."""
        status, res = self._call("POST", f"purchases/subscriptions/{urllib.parse.quote(product_id, safe='')}/tokens/{urllib.parse.quote(token, safe='')}:acknowledge", {}, call="acknowledge")
        if status in (200, 204):
            return
        if status == 400 and "acknowledg" in json.dumps(res or {}).lower():
            return
        pay_metrics.emit("GoogleError", dims={"call": "acknowledge", "status": str(status)})
        raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")

    def revoke(self, token: str) -> None:
        """purchases.subscriptionsv2.revoke with a full refund (a duplicate or a rejected purchase)."""
        status, _ = self._call("POST", f"purchases/subscriptionsv2/tokens/{urllib.parse.quote(token, safe='')}:revoke", {"revocationContext": {"fullRefund": {}}}, call="revoke")
        if status not in (200, 204):
            pay_metrics.emit("GoogleError", dims={"call": "revoke", "status": str(status)})
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")


# ----------------------------------------------------------------------------- Play's subscription -> the engine
def parse_time(value: Any) -> Optional[int]:
    if not value:
        return None
    s = re.sub(r"(\.\d{6})\d+", r"\1", str(value)).replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())


def line_item(sub: Dict[str, Any]) -> Dict[str, Any]:
    items = [i for i in (sub.get("lineItems") or []) if isinstance(i, dict)]
    for i in items:   # the plan we sell (add-ons do not exist, but be exact)
        if pay_catalog.by_google(str(i.get("productId") or ""), (i.get("offerDetails") or {}).get("basePlanId")):
            return i
    return items[0] if items else {}


LIVE_PLAY_STATES = ("SUBSCRIPTION_STATE_ACTIVE", "SUBSCRIPTION_STATE_CANCELED", "SUBSCRIPTION_STATE_IN_GRACE_PERIOD")


def state_of(sub: Dict[str, Any], *, now: float) -> Tuple[str, Optional[int], Optional[int], bool]:
    """(our state, period_end, grace_until, renews) from a Play subscription (design 3.3). A cancelled subscription keeps its rights until it expires. Grace: Play extends `expiryTime` through it.
    On hold and paused: no rights. A subscription that Play replaced with another (upgrade, downgrade) has ended."""
    st = str(sub.get("subscriptionState") or "")
    item = line_item(sub)
    expiry = parse_time(item.get("expiryTime"))
    cancel = sub.get("canceledStateContext") or {}
    if "replacementCancellation" in cancel:
        return "expired", min(expiry, int(now)) if expiry else int(now), None, False
    if expiry is None and st in ("SUBSCRIPTION_STATE_ACTIVE", "SUBSCRIPTION_STATE_CANCELED", "SUBSCRIPTION_STATE_IN_GRACE_PERIOD") and plans.config().get("plan_abuse_guard_on"):
        pay_metrics.emit("NoExpiry", dims={"channel": CHANNEL})   # R548: a live state without an end date would be a plan with no end (and a bundle every month): nothing is granted until Play answers with one
        logger.warning("PAY_GOOGLE_NO_EXPIRY state=%s", st[:60])
        return "pending", None, None, False
    auto = (item.get("autoRenewingPlan") or {}).get("autoRenewEnabled") is True
    if st == "SUBSCRIPTION_STATE_ACTIVE":
        return "active", expiry, None, auto
    if st == "SUBSCRIPTION_STATE_CANCELED":
        return ("active", expiry, None, False) if expiry and now < expiry else ("expired", expiry or int(now), None, False)
    if st == "SUBSCRIPTION_STATE_IN_GRACE_PERIOD":
        return "grace", expiry, expiry, False
    if st in ("SUBSCRIPTION_STATE_ON_HOLD", "SUBSCRIPTION_STATE_PAUSED"):
        return "hold", expiry, None, False
    if st == "SUBSCRIPTION_STATE_EXPIRED":
        return "expired", expiry or int(now), None, False
    if st == "SUBSCRIPTION_STATE_PENDING":
        return "pending", expiry, None, False
    if st == "SUBSCRIPTION_STATE_PENDING_PURCHASE_CANCELED":
        return "expired", int(now), None, False
    pay_metrics.emit("UnknownState", dims={"channel": CHANNEL})   # a state we do not know grants nothing
    logger.warning("PAY_GOOGLE_UNKNOWN_STATE state=%s", st[:60])
    return "pending", expiry, None, False


def snapshot(client: Any, token: str, *, now: float, user_hint: Optional[str] = None, raw: Optional[Dict[str, Any]] = None) -> Tuple[Optional[eng.SubUpdate], Dict[str, Any], Optional[str]]:
    """Re-read the subscription (the truth) and say what it is now in the engine's normal form: (SubUpdate or None, Google's answer, why None). None: a product we do not sell, or a token that is not
    one of this stage's accounts (counted, not an error: the one Play topic feeds both stages, each keeps its own)."""
    sub = raw if raw is not None else client.get_subscription(token)
    item = line_item(sub)
    product, base = str(item.get("productId") or ""), (item.get("offerDetails") or {}).get("basePlanId")
    row = pay_catalog.by_google(product, base)
    if not row:
        pay_metrics.emit("UnknownPrice", dims={"channel": CHANNEL})
        logger.warning("PAY_GOOGLE_UNKNOWN_PRODUCT product=%s base=%s", product[:40], str(base)[:20])
        return None, sub, "unknown_product"
    sid = sub_id(token)
    known = eng.get_sub(CHANNEL, sid)
    obf = (sub.get("externalAccountIdentifiers") or {}).get("obfuscatedExternalAccountId")
    user = user_hint or (known or {}).get("user_id") or (user_of_obfuscated(str(obf)) if obf else None)
    if not user:
        pay_metrics.emit("GoogleForeignToken")
        logger.info("PAY_GOOGLE_FOREIGN_TOKEN tag=%s", token_tag(token))
        return None, sub, "foreign_or_unknown_account"
    state, end, grace_until, renews = state_of(sub, now=now)
    if known and known.get("state") in ("refunded", "revoked") and state == "expired":
        state = known["state"]   # Play says expired after a revoke or a refund: the label stays what it was
    start = parse_time(sub.get("startTime")) or int(now)
    months = 12 if row["interval"] == "year" else 1
    period_start = entitlements.add_months(end, -months) if end else start
    linked = sub.get("linkedPurchaseToken")
    order = item.get("latestSuccessfulOrderId") or sub.get("latestOrderId")
    upd = eng.SubUpdate(
        channel=CHANNEL, store_sub=sid, user=user, sku=row["id"], state=state, period_start=int(period_start), period_end=end, snapshot_at=int(now), renews=renews, grace_until=grace_until,
        orig_start=start, change_at=int(start if linked else now), env="test" if sub.get("testPurchase") is not None else "prod", last_order=str(order) if order else None,
        paid_at=None, replaces=sub_id(str(linked)) if linked else None,
        extra={"purchase_token": token, "product": product, "base_plan": base, "ack": str(sub.get("acknowledgementState") or ""), **({"linked_from": sub_id(str(linked))} if linked else {}),
               **({"pending_reason": "no_expiry"} if state == "pending" and str(sub.get("subscriptionState") or "") in LIVE_PLAY_STATES else {})})   # R550: Play calls it paid but gave no end date yet (not a purchase awaiting payment)
    return upd, sub, None


def ensure_acknowledged(client: Any, token: str, sub: Dict[str, Any], upd: eng.SubUpdate) -> bool:
    """Acknowledge a purchase that carries rights and is not acknowledged yet (inside three days, or Google refunds it). Pending purchases are not acknowledged (Google forbids it until paid)."""
    if upd.state not in ("active", "grace") or sub.get("acknowledgementState") != "ACKNOWLEDGEMENT_STATE_PENDING":
        return False
    client.acknowledge(line_item(sub).get("productId") or "", token)
    pay_metrics.emit("Acknowledged", dims={"channel": CHANNEL})
    return True


def apply(client: Any, token: str, *, now: float, user_hint: Optional[str] = None, raw: Optional[Dict[str, Any]] = None, ack: bool = True) -> Dict[str, Any]:
    upd, sub, reason = snapshot(client, token, now=now, user_hint=user_hint, raw=raw)
    if upd is None:
        return {"applied": False, "reason": reason}
    before = eng.get_sub(CHANNEL, upd.store_sub)
    res = eng.apply_update(upd, now=now)
    acked = ensure_acknowledged(client, token, sub, upd) if ack and not res.stale else False
    if acked:
        eng.table().update_item(Key={"pk": eng.sub_key(CHANNEL, upd.store_sub), "sk": "META"}, UpdateExpression="SET ack = :a", ExpressionAttributeValues={":a": "ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED"})
    return {"applied": not res.stale, "stale": res.stale, "state": upd.state, "primary": res.primary, "duplicates": res.duplicates, "user": upd.user, "acknowledged": acked,
            "unchanged": bool(before and before.get("state") == upd.state and before.get("period_end") == upd.period_end and before.get("sku") == upd.sku)}


# ----------------------------------------------------------------------------- the client's routes
def prepare(user: str, secrets: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """What the app needs before it opens the Play sheet: this account's obfuscated id (also written as the way back for notifications), whether a plan may be bought, who manages the current plan."""
    obf = obfuscated_id(str(secrets.get("link_key") or ""), user)
    link_obfuscated(obf, user)
    cur = entitlements.effective(user, now=now, unlimited=False)
    live = cur["plan"] != "free" and cur["state"] in ("active", "grace")
    managed_by = cur["source"] if live else None
    if live and cur["source"] != CHANNEL:
        raise PayError(409, "plan_managed_elsewhere", "plan.pay.plan_managed_elsewhere", managed_by=managed_by)
    current = {"plan": cur["plan"], "interval": cur.get("interval")} if live else None   # the plan Play runs now: the app picks upgrade (at once) or downgrade (at the renewal) from it
    return {"obfuscated_account_id": obf, "can_buy": {"plan": True}, "managed_by": managed_by, "current": current, "package_name": package_name(secrets)}


def verify_purchase(client: Any, user: str, token: str, secrets: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """The app's purchase token after the Play sheet. Google is asked; the product, state and expiry come from its answer, never from the app. The purchase must carry THIS account's obfuscated id:
    another account's is refused (409 belongs_to_another_account), one without any is refused too (verification_failed: nothing ties it to an account; the purchase is not acknowledged, so Google
    refunds it by itself in three days)."""
    if not isinstance(token, str) or not (10 <= len(token) <= 2048):
        raise PayError(400, "verification_failed", "plan.pay.verification_failed")
    sub = client.get_subscription(token)
    obf = (sub.get("externalAccountIdentifiers") or {}).get("obfuscatedExternalAccountId")
    expected = obfuscated_id(str(secrets.get("link_key") or ""), user)
    if not obf:
        pay_metrics.emit("VerifyFailed", dims={"channel": CHANNEL})
        raise PayError(400, "verification_failed", "plan.pay.verification_failed")
    if not hmac.compare_digest(str(obf), expected):
        pay_metrics.emit("VerifyFailed", dims={"channel": CHANNEL})
        raise PayError(409, "belongs_to_another_account", "plan.pay.belongs_to_another_account")
    link_obfuscated(expected, user)
    res = apply(client, token, now=now, user_hint=user, raw=sub)
    if not res.get("applied") and res.get("reason") == "unknown_product":
        raise PayError(400, "verification_failed", "plan.pay.verification_failed")
    ent = entitlements.effective(user, now=now, unlimited=False)
    state = res.get("state")
    return {"result": "pending" if state == "pending" else ("already_granted" if res.get("unchanged") else ("verified" if state in ("active", "grace") else "ended")),
            "state": state, "plan": ent["plan"], "plan_state": ent["state"], "managed_by": ent["source"] if ent["plan"] != "free" else None}


# ----------------------------------------------------------------------------- the notifications
def _already_ended(sub: Optional[Dict[str, Any]]) -> bool:
    return bool(sub) and sub.get("state") in ("refunded", "revoked")


def end_by_refund(client: Any, token: str, order_id: Optional[str], kind: str, *, now: float) -> Dict[str, Any]:
    """A voided purchase (refund, chargeback) or a REVOKED notification: the plan ends at once and the unused plan credits are removed (engine.refund_plan, claw-back floors at zero). Once per order: the
    refund id IS the order id, so the two notifications Google sends for one refund strike once. A refund of an older renewal order than the one that pays the current period changes nothing."""
    sid = sub_id(token)
    sub = eng.get_sub(CHANNEL, sid)
    if sub is None:   # never saw this token: read it (this resolves the account from its obfuscated id, or finds it is not ours)
        res = apply(client, token, now=now, ack=False)
        if not res.get("applied"):
            return {"applied": False, "reason": res.get("reason")}
        sub = eng.get_sub(CHANNEL, sid)
    if _already_ended(sub):
        return {"applied": False, "reason": "already_ended"}
    last = sub.get("last_order")
    if order_id and last and order_id != last:
        pay_metrics.emit("VoidedOlderOrder", dims={"channel": CHANNEL})
        return {"applied": False, "reason": "older_order"}
    ref = order_id or last or sid
    out = eng.refund_plan(CHANNEL, sid, ref, ref, 1, 1, now=now, state="revoked" if kind == "revoked" else "refunded")
    return {"applied": True, "state": out.get("state"), "used_credits": out.get("used_credits")}


def handle_message(msg: Dict[str, Any], client: Any, secrets: Dict[str, Any], *, now: Optional[float] = None) -> Dict[str, Any]:
    """One real-time developer notification (already authenticated and decoded by the receiver): {message_id, data: the notification}. The content is never trusted: a subscription notification
    only says WHICH token to read again."""
    now = time.time() if now is None else now
    data = msg.get("data") or {}
    if data.get("packageName") and data["packageName"] != package_name(secrets):
        pay_metrics.emit("GoogleOtherPackage")
        return {"applied": False, "reason": "other_package"}
    if "testNotification" in data:
        pay_metrics.emit("GoogleTestMessage")
        return {"applied": False, "reason": "test"}
    n = data.get("subscriptionNotification")
    if isinstance(n, dict) and n.get("purchaseToken"):
        try:
            kind = int(n.get("notificationType"))
        except (TypeError, ValueError):
            return {"applied": False, "reason": "bad_type"}
        token = str(n["purchaseToken"])
        if kind == REVOKED:
            return end_by_refund(client, token, None, "revoked", now=now)
        return {**apply(client, token, now=now), "type": NOTIFICATION_NAMES.get(kind, str(kind))}
    v = data.get("voidedPurchaseNotification")
    if isinstance(v, dict) and v.get("purchaseToken"):
        if int(v.get("productType") or 0) == 1:   # a subscription (2 is a one-time product: packs are a later slice)
            return end_by_refund(client, str(v["purchaseToken"]), str(v.get("orderId") or "") or None, "refunded", now=now)
        pay_metrics.emit("GoogleOneTimeIgnored")
        return {"applied": False, "reason": "one_time_not_built"}
    if isinstance(data.get("oneTimeProductNotification"), dict):
        pay_metrics.emit("GoogleOneTimeIgnored")
        return {"applied": False, "reason": "one_time_not_built"}
    if isinstance(data.get("subscriptionNotification"), dict) or isinstance(data.get("voidedPurchaseNotification"), dict):
        return {"applied": False, "reason": "no_token"}
    pay_metrics.emit("GoogleUnknownMessage")   # for example a pendingRefundReviewNotification: nothing to do yet (design slice 5: orders.reviewrefund)
    return {"applied": False, "reason": "unhandled"}


def group_of(data: Dict[str, Any], message_id: str) -> str:
    """The FIFO group: one purchase token's notifications are handled one at a time."""
    n = data.get("subscriptionNotification") or data.get("voidedPurchaseNotification") or {}
    return sub_id(str(n["purchaseToken"])) if n.get("purchaseToken") else str(message_id)[:128]
