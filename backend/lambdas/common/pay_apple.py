"""Apple in-app purchase on the server (R282, docs/PAYMENTS_DESIGN_2026-11-30.md 3.4, docs/PAYMENTS_SLICE3_2026-11-30.md): the check of StoreKit 2 transactions and App Store Server Notifications V2, a
thin App Store Server API client, and the adapter from Apple's facts to the entitlement engine (common/pay_engine.py: the same `SubUpdate`, nothing forked).

The signatures are checked by common/pay_apple_jws.py (needs `cryptography`, layer apple_deps). Everything else is the standard library.

Principles (design 3.2): the server decides; a notification or a client transaction only says WHICH subscription to read again; the state comes from the App Store Server API (Get All Subscription Statuses),
whose signed answers are verified too; every handler is idempotent (per notificationUUID, and per originalTransactionId state), so duplicates and out-of-order events change nothing.

Accounts. `appAccountToken` IS the account id (the Cognito sub is a UUID; design 3.4). A purchase whose token is not the caller's account is a 409; one with no token is refused (nothing ties it to an account;
the design's "first caller may claim it" rule is not built). A notification may only CREATE a subscription row for an account that already opened the plans screen (`prepare` wrote LINK#APPLE#USER#<id>): a
purchase made with someone else's account id as its token (the token is chosen by the buyer's app) then cannot attach itself to a stranger by notification alone.

Environments never mix. A stage has ONE environment (APPLE_ENVIRONMENT: Sandbox on QA, Production on prod). Anything signed for the other one is dropped (counted). The single exception is the design's App
Review rule: a Production stage also accepts SANDBOX transactions sent by the signed-in owner through `verify` (App Review pays in the sandbox against the Release build), only when APPLE_ACCEPT_SANDBOX=1,
marked `env: sandbox` and never counted as revenue. Subscription ids carry the environment (`a_s_...` and `a_p_...`), so the two never share a row.
"""
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable, Dict, Optional, Tuple

from common import entitlements, pay_apple_jws, pay_apple_roots, pay_catalog, pay_engine as eng, pay_metrics
from common.pay_stripe import PayError

logger = logging.getLogger()

CHANNEL = "apple"
SANDBOX, PRODUCTION = "Sandbox", "Production"
API_HOSTS = {PRODUCTION: "https://api.storekit.itunes.apple.com", SANDBOX: "https://api.storekit-sandbox.itunes.apple.com"}
SUBSCRIPTION_TYPE = "Auto-Renewable Subscription"
VERIFY_PER_HOUR = 20
MAX_RESTORE = 10

# Get All Subscription Statuses: the status of one subscription.
ACTIVE, EXPIRED, BILLING_RETRY, BILLING_GRACE, REVOKED = 1, 2, 3, 4, 5

# notificationType -> what we do. `apply`: read the subscription again from Apple and apply what it says (the type is only a hint, so the order of events does not matter).
ACTIONS: Dict[str, str] = {
    "SUBSCRIBED": "apply", "DID_RENEW": "apply", "DID_FAIL_TO_RENEW": "apply", "GRACE_PERIOD_EXPIRED": "apply", "EXPIRED": "apply", "DID_CHANGE_RENEWAL_STATUS": "apply",
    "DID_CHANGE_RENEWAL_PREF": "apply", "OFFER_REDEEMED": "apply", "PRICE_INCREASE": "apply", "RENEWAL_EXTENDED": "apply",
    "REFUND": "refund", "REVOKE": "revoke", "REFUND_REVERSED": "reverse",
    "REFUND_DECLINED": "note", "TEST": "test", "CONSUMPTION_REQUEST": "consumption", "ONE_TIME_CHARGE": "one_time",
    "RENEWAL_EXTENSION": "ignore", "UNCLAIM_SEATS": "ignore", "EXTERNAL_PURCHASE_TOKEN": "ignore",
}
# What the type and subtype say the state is, to count the day Apple's answer disagrees (diagnostic only: the re-read always wins).
EXPECTED_STATE: Dict[Tuple[str, Optional[str]], str] = {
    ("SUBSCRIBED", "INITIAL_BUY"): "active", ("SUBSCRIBED", "RESUBSCRIBE"): "active", ("DID_RENEW", None): "active", ("DID_RENEW", "BILLING_RECOVERY"): "active",
    ("DID_FAIL_TO_RENEW", "GRACE_PERIOD"): "grace", ("DID_FAIL_TO_RENEW", None): "hold", ("GRACE_PERIOD_EXPIRED", None): "hold",
    ("EXPIRED", "VOLUNTARY"): "expired", ("EXPIRED", "BILLING_RETRY"): "expired", ("EXPIRED", "PRICE_INCREASE"): "expired", ("EXPIRED", "PRODUCT_NOT_FOR_SALE"): "expired",
}

_secret_cache: Dict[str, Dict[str, Any]] = {}


class Rejected(Exception):
    """Apple-signed but not for us (`ignorable`: acknowledge and drop) or not trustworthy at all (not ignorable: refuse)."""

    def __init__(self, code: str, *, ignorable: bool = False):
        super().__init__(code)
        self.code = code
        self.ignorable = ignorable


# ----------------------------------------------------------------------------- secrets, stage policy, ids
def load_secrets(name: Optional[str] = None) -> Dict[str, Any]:
    """The Secrets Manager secret `videomk/<stage>/pay/apple` (name in APPLE_SECRET_NAME): {issuer_id, key_id, private_key, bundle_id, app_apple_id}. Cached per container for a few minutes."""
    name = name or os.environ.get("APPLE_SECRET_NAME", "")
    hit = _secret_cache.get(name)
    if hit and time.time() - hit["at"] < 300:
        return hit["v"]
    import boto3
    value = json.loads(boto3.client("secretsmanager").get_secret_value(SecretId=name)["SecretString"])
    if not isinstance(value, dict) or not value.get("bundle_id"):
        raise ValueError("the Apple secret must be a JSON object with at least bundle_id")
    _secret_cache[name] = {"at": time.time(), "v": value}
    return value


def stage_environment() -> str:
    return PRODUCTION if os.environ.get("APPLE_ENVIRONMENT") == PRODUCTION else SANDBOX


def accept_sandbox() -> bool:
    return os.environ.get("APPLE_ACCEPT_SANDBOX") == "1"


def env_allowed(tx_env: Any, *, route: str) -> bool:
    """route: `notification` (public receiver), `verify` (the signed-in owner) or `api` (Apple's own answer to a call we made)."""
    stage = stage_environment()
    if tx_env == stage:
        return True
    return stage == PRODUCTION and tx_env == SANDBOX and route in ("verify", "api") and accept_sandbox()


def sub_id(env: str, original_transaction_id: str) -> str:
    return f"a_{'p' if env == PRODUCTION else 's'}_{original_transaction_id}"


def account_of_token(token: Any) -> Optional[str]:
    """The account id a StoreKit `appAccountToken` stands for (lower case UUID), or None when there is none or it is not a UUID."""
    if not token:
        return None
    try:
        return str(uuid.UUID(str(token)))
    except ValueError:
        return None


def link_user(user: str) -> None:
    """The account opened the plans screen (or verified a purchase): notifications may now create its subscription row."""
    eng.table().put_item(Item={"pk": f"LINK#APPLE#USER#{str(user).lower()}", "sk": "META", "user_id": user})


def is_linked(user: str) -> bool:
    return bool(eng._get(f"LINK#APPLE#USER#{str(user).lower()}"))


def ms(value: Any) -> Optional[int]:
    try:
        return int(int(value) // 1000) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------------- the decoder: signatures, bundle, environment
class Decoder:
    """Verifies Apple-signed strings and applies OUR policy to what they say: our bundle id, this stage's environment, our app Apple id."""

    def __init__(self, verifier: Any, secrets: Dict[str, Any]):
        self._v = verifier
        self.bundle_id = str(secrets.get("bundle_id") or "")
        self.app_apple_id = str(secrets.get("app_apple_id") or "")

    def _verify(self, jws: Any) -> Dict[str, Any]:
        try:
            return self._v.verify(jws)
        except pay_apple_jws.JwsError as e:
            pay_metrics.emit("VerifyFailed", dims={"channel": CHANNEL, "why": e.code[:30]})
            raise Rejected(e.code) from None

    def _check(self, p: Dict[str, Any], *, route: str) -> None:
        if p.get("bundleId") != self.bundle_id:
            pay_metrics.emit("AppleOtherBundle")
            raise Rejected("other_bundle", ignorable=True)
        if not env_allowed(p.get("environment"), route=route):
            pay_metrics.emit("AppleWrongEnvironment")
            raise Rejected("wrong_environment", ignorable=True)

    def transaction(self, jws: Any, *, route: str) -> Dict[str, Any]:
        p = self._verify(jws)
        self._check(p, route=route)
        if not p.get("originalTransactionId") or not p.get("transactionId") or not p.get("productId"):
            raise Rejected("incomplete")
        return p

    def renewal(self, jws: Any, *, route: str, bundle_from: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        p = self._verify(jws)
        if p.get("bundleId") is None and bundle_from is not None:
            p = {**p, "bundleId": bundle_from.get("bundleId")}   # renewal info has no bundle id of its own in some answers: it takes the (verified) one of its envelope
        self._check(p, route=route)
        return p

    def notification(self, signed_payload: Any) -> Dict[str, Any]:
        """The decoded V2 notification with `data.transaction` and `data.renewal` decoded too (all verified). Raises Rejected."""
        n = self._verify(signed_payload)
        if not n.get("notificationUUID") or not n.get("notificationType"):
            raise Rejected("incomplete")
        data = n.get("data")
        if isinstance(data, dict):
            self._check(data, route="notification")
            if self.app_apple_id and (data.get("environment") == PRODUCTION or data.get("appAppleId") is not None) and str(data.get("appAppleId")) != self.app_apple_id:
                pay_metrics.emit("AppleOtherBundle")
                raise Rejected("other_app", ignorable=True)   # Production data must carry OUR app Apple id (Apple's libraries demand it too)
            out = {k: v for k, v in data.items() if k not in ("signedTransactionInfo", "signedRenewalInfo")}
            if data.get("signedTransactionInfo"):
                tx = self.transaction(data["signedTransactionInfo"], route="notification")
                if tx.get("environment") != data.get("environment"):
                    raise Rejected("environment_mismatch")
                out["transaction"] = tx
            if data.get("signedRenewalInfo"):
                out["renewal"] = self.renewal(data["signedRenewalInfo"], route="notification", bundle_from=data)
            n = {**n, "data": out}
        elif n.get("summary") is not None or n.get("notificationType") == "TEST":
            summary = n.get("summary") or {}
            if summary and (summary.get("bundleId") != self.bundle_id or not env_allowed(summary.get("environment"), route="notification")):
                raise Rejected("wrong_environment", ignorable=True)
        return n


def make_decoder(secrets: Dict[str, Any], *, clock: Callable[[], float] = time.time) -> Decoder:
    return Decoder(pay_apple_jws.JwsVerifier(pay_apple_roots.load_roots(), clock=clock), secrets)


# ----------------------------------------------------------------------------- the client (App Store Server API)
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
            pay_metrics.emit("AppleError", dims={"call": "network"})
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable") from None
        try:
            return status, (json.loads(raw.decode()) if raw else None)
        except ValueError:
            return status, None


class AppleClient:
    """The App Store Server API calls the server needs. The interface (`status_of`, `request_test_notification`) is what the adapter and the tests (FakeApple) use.

    `status_of` returns an ALREADY VERIFIED, decoded answer: {"status": int, "transaction": {...}, "renewal": {...} or None} for one subscription, or None when Apple does not know it."""

    def __init__(self, secrets: Dict[str, Any], decoder: Decoder, transport: Optional[Any] = None, clock: Callable[[], float] = time.time):
        for k in ("issuer_id", "key_id", "private_key", "bundle_id"):
            if not secrets.get(k):
                raise ValueError(f"the Apple secret needs {k}")
        self._s = secrets
        self._d = decoder
        self._t = transport or Transport()
        self._clock = clock
        self._token: Optional[Tuple[str, float]] = None

    def _bearer(self) -> str:
        now = self._clock()
        if self._token and now < self._token[1] - 60:
            return self._token[0]
        tok = pay_apple_jws.api_token(str(self._s["issuer_id"]), str(self._s["key_id"]), str(self._s["private_key"]), str(self._s["bundle_id"]), now=now)
        self._token = (tok, now + 1500)
        return tok

    def _call(self, method: str, env: str, path: str, *, call: str) -> Tuple[int, Any]:
        status, res = self._t.request(method, f"{API_HOSTS[env]}{path}", headers={"Authorization": f"Bearer {self._bearer()}", "Accept": "application/json"})
        if status in (401, 403):
            self._token = None
            pay_metrics.emit("AppleError", dims={"call": call, "status": "auth"})
            logger.error("PAY_APPLE_API_DENIED call=%s status=%s", call, status)   # the key, issuer id or key id is wrong, or the key's role is too small
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")
        if status == 429 or status >= 500:
            pay_metrics.emit("AppleError", dims={"call": call, "status": "server"})
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")
        return status, res

    def status_of(self, original_transaction_id: str, env: str) -> Optional[Dict[str, Any]]:
        """GET /inApps/v1/subscriptions/{transactionId} (Get All Subscription Statuses; an original transaction id is accepted). 404: Apple does not know it (or it is in the other environment)."""
        status, res = self._call("GET", env, f"/inApps/v1/subscriptions/{urllib.parse.quote(str(original_transaction_id), safe='')}", call="status")
        if status == 404:
            return None
        if status != 200 or not isinstance(res, dict):
            pay_metrics.emit("AppleError", dims={"call": "status", "status": str(status)})
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")
        if res.get("bundleId") != self._d.bundle_id or res.get("environment") != env:   # Apple's own envelope must be ours too
            pay_metrics.emit("AppleOtherBundle")
            raise PayError(400, "verification_failed", "plan.pay.verification_failed")
        for group in res.get("data") or []:
            for last in (group or {}).get("lastTransactions") or []:
                if str(last.get("originalTransactionId")) != str(original_transaction_id):
                    continue
                try:
                    tx = self._d.transaction(last.get("signedTransactionInfo"), route="api")
                    ren = self._d.renewal(last["signedRenewalInfo"], route="api", bundle_from=res) if last.get("signedRenewalInfo") else None
                except Rejected:
                    raise PayError(400, "verification_failed", "plan.pay.verification_failed") from None
                return {"status": int(last.get("status") or 0), "transaction": tx, "renewal": ren}
        return None

    def request_test_notification(self, env: str) -> None:
        """POST /inApps/v1/notifications/test: the weekly heartbeat (design 3.4). Apple answers with a testNotificationToken; the notification itself arrives at the URL."""
        status, _ = self._call("POST", env, "/inApps/v1/notifications/test", call="test")
        if status not in (200, 202):
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")


# ----------------------------------------------------------------------------- Apple's subscription -> the engine
def state_of(status: int, tx: Dict[str, Any], renewal: Optional[Dict[str, Any]], *, now: float) -> Tuple[str, Optional[int], Optional[int], bool]:
    """(our state, period_end, grace_until, renews) from the status, the latest transaction and the renewal info (design 3.3).
    Refunded and revoked: the transaction has a revocationDate (or status 5). Active: rights to the end of the paid period; autoRenewStatus 0 means cancelled, ends then.
    Billing grace: rights until `gracePeriodExpiresDate`. Billing retry without grace: no rights. Anything we do not know grants nothing."""
    ren = renewal or {}
    end = ms(tx.get("expiresDate"))
    if tx.get("revocationDate") or status == REVOKED:
        return ("revoked" if status == REVOKED else "refunded"), end if end is not None else int(now), None, False
    if status == ACTIVE:
        return "active", end, None, int(ren.get("autoRenewStatus", 1)) == 1
    if status == BILLING_GRACE:
        until = ms(ren.get("gracePeriodExpiresDate"))
        if until is None:   # no end to the grace: be strict, no rights
            return "hold", end, None, False
        return "grace", end, until, False
    if status == BILLING_RETRY:
        return "hold", end, None, False
    if status == EXPIRED:
        return "expired", end if end is not None else int(now), None, False
    pay_metrics.emit("UnknownState", dims={"channel": CHANNEL})   # a status we do not know grants nothing
    logger.warning("PAY_APPLE_UNKNOWN_STATUS status=%s", str(status)[:10])
    return "pending", end, None, False


def snapshot(client: Any, original_transaction_id: str, env: str, *, now: float, user_hint: Optional[str] = None) -> Tuple[Optional[eng.SubUpdate], Optional[str]]:
    """Read the subscription (the truth) and say what it is now in the engine's normal form: (SubUpdate or None, why None). `user_hint` is the signed-in owner (verify) or the row's own account (reconcile);
    without it (a notification) an unknown subscription needs an account that opened the plans screen."""
    sid = sub_id(env, original_transaction_id)
    known = eng.get_sub(CHANNEL, sid)
    got = client.status_of(original_transaction_id, env)
    if not got:
        pay_metrics.emit("AppleUnknownTransaction")
        return None, "unknown_transaction"
    tx, ren = got["transaction"], got.get("renewal")
    row = pay_catalog.by_apple(str(tx.get("productId") or ""))
    if not row:
        pay_metrics.emit("UnknownPrice", dims={"channel": CHANNEL})
        logger.warning("PAY_APPLE_UNKNOWN_PRODUCT product=%s", str(tx.get("productId"))[:60])
        return None, "unknown_product"
    if tx.get("type") not in (None, SUBSCRIPTION_TYPE):
        return None, "not_a_subscription"
    token_user = account_of_token(tx.get("appAccountToken"))
    user = (known or {}).get("user_id") or user_hint or token_user
    if not user:
        pay_metrics.emit("AppleNoAccountToken")
        return None, "no_account_token"
    if token_user and token_user != str(user).lower():   # Apple says the purchase belongs to another account than the one we hold or were told
        pay_metrics.emit("AppleTokenMismatch")
        return None, "account_mismatch"
    if not known and not user_hint and not is_linked(user):
        pay_metrics.emit("AppleUnlinkedAccount")
        return None, "unlinked_account"
    state, end, grace_until, renews = state_of(int(got.get("status") or 0), tx, ren, now=now)
    purchase = ms(tx.get("purchaseDate")) or int(now)
    original = ms(tx.get("originalPurchaseDate")) or purchase
    extra: Dict[str, Any] = {"original_transaction_id": str(original_transaction_id), "apple_env": env, "product": str(tx.get("productId"))}
    nxt = (ren or {}).get("autoRenewProductId")
    if nxt and nxt != tx.get("productId"):
        extra["next_product"] = str(nxt)   # a downgrade waiting for the renewal
    if (ren or {}).get("priceIncreaseStatus") is not None:
        extra["price_increase"] = int(ren["priceIncreaseStatus"])
    upd = eng.SubUpdate(channel=CHANNEL, store_sub=sid, user=str(user), sku=row["id"], state=state, period_start=int(purchase), period_end=end, snapshot_at=int(now), renews=renews, grace_until=grace_until,
                        orig_start=original, change_at=int(purchase), env="sandbox" if env == SANDBOX else "prod", last_order=str(tx["transactionId"]), paid_at=int(purchase), extra=extra)
    return upd, None


def apply(client: Any, original_transaction_id: str, env: str, *, now: float, user_hint: Optional[str] = None, expected: Optional[str] = None) -> Dict[str, Any]:
    upd, reason = snapshot(client, original_transaction_id, env, now=now, user_hint=user_hint)
    if upd is None:
        return {"applied": False, "reason": reason}
    if expected and expected != upd.state:
        pay_metrics.emit("AppleStateSurprise", dims={"expected": expected, "got": upd.state})   # the notification and the re-read disagree: the re-read wins
    before = eng.get_sub(CHANNEL, upd.store_sub)
    res = eng.apply_update(upd, now=now)
    return {"applied": not res.stale, "stale": res.stale, "state": upd.state, "primary": res.primary, "duplicates": res.duplicates, "user": upd.user,
            "unchanged": bool(before and before.get("state") == upd.state and before.get("period_end") == upd.period_end and before.get("sku") == upd.sku)}


# ----------------------------------------------------------------------------- the client's routes
def prepare(user: str, secrets: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """What the app needs before it opens the purchase sheet: the `appAccountToken` for this account (the account id itself, a UUID), whether a plan may be bought, who manages the current plan. Also marks
    the account as one that may receive Apple notifications for a new subscription."""
    token = account_of_token(user)
    if not token:
        raise PayError(400, "verification_failed", "plan.pay.verification_failed")
    cur = entitlements.effective(user, now=now, unlimited=False)
    live = cur["plan"] != "free" and cur["state"] in ("active", "grace")
    managed_by = cur["source"] if live else None
    if live and cur["source"] != CHANNEL:
        raise PayError(409, "plan_managed_elsewhere", "plan.pay.plan_managed_elsewhere", managed_by=managed_by)
    link_user(user)
    return {"app_account_token": token, "can_buy": {"plan": True}, "managed_by": managed_by, "current": {"plan": cur["plan"], "interval": cur.get("interval")} if live else None,
            "bundle_id": str(secrets.get("bundle_id") or "")}


def verify_purchase(client: Any, decoder: Decoder, user: str, signed_transaction: Any, *, now: float) -> Dict[str, Any]:
    """The app's signed transaction after the StoreKit sheet (or from `currentEntitlements`). Checked for signature, bundle and environment; its `appAccountToken` must be THIS account; then Apple is asked
    (the state, plan and expiry come from Apple's answer, never from the app). The app finishes the transaction only after a 200."""
    try:
        tx = decoder.transaction(signed_transaction, route="verify")
    except Rejected:
        raise PayError(400, "verification_failed", "plan.pay.verification_failed") from None
    token = account_of_token(tx.get("appAccountToken"))
    if not token:   # nothing ties it to an account (an offer code redeemed in the App Store, an old purchase): refused until a claim rule exists
        pay_metrics.emit("VerifyFailed", dims={"channel": CHANNEL, "why": "no_token"})
        raise PayError(400, "verification_failed", "plan.pay.verification_failed")
    if token != str(user).lower():
        pay_metrics.emit("VerifyFailed", dims={"channel": CHANNEL, "why": "other_account"})
        raise PayError(409, "belongs_to_another_account", "plan.pay.belongs_to_another_account")
    if tx.get("type") != SUBSCRIPTION_TYPE or not pay_catalog.by_apple(str(tx["productId"])):
        pay_metrics.emit("VerifyFailed", dims={"channel": CHANNEL, "why": "product"})
        raise PayError(400, "verification_failed", "plan.pay.verification_failed")
    link_user(user)
    res = apply(client, str(tx["originalTransactionId"]), str(tx["environment"]), now=now, user_hint=user)
    if not res.get("applied") and not res.get("stale"):
        raise PayError(400, "verification_failed", "plan.pay.verification_failed")
    ent = entitlements.effective(user, now=now, unlimited=False)
    state = res.get("state")
    return {"result": "pending" if state == "pending" else ("already_granted" if res.get("unchanged") or res.get("stale") else ("verified" if state in ("active", "grace") else "ended")),
            "state": state, "plan": ent["plan"], "plan_state": ent["state"], "managed_by": ent["source"] if ent["plan"] != "free" else None}


# ----------------------------------------------------------------------------- the notifications
def action_for(ntype: Any, subtype: Any) -> str:
    """What a notification type means for us: apply, refund, revoke, reverse, or note, test, consumption, one_time, ignore (counted, nothing changes). Unknown types are `unknown`."""
    act = ACTIONS.get(str(ntype))
    if act is None:
        return "unknown"
    if ntype == "REFUND" and subtype == "SEATS":
        return "ignore"   # seats of a multiseat purchase: we do not sell those
    return act


def _already_ended(sub: Optional[Dict[str, Any]]) -> bool:
    return bool(sub) and sub.get("state") in ("refunded", "revoked")


def end_by_refund(client: Any, tx: Dict[str, Any], kind: str, *, now: float) -> Dict[str, Any]:
    """REFUND (the money went back) or REVOKE (Family Sharing ended): the plan ends at once and the unused plan credits are removed (engine.refund_plan, claw-back floors at zero). Once per transaction (the
    refund id IS the transaction id). A refund of an older renewal than the one paying the current period changes nothing. REVOKE is not the person's doing: no strike."""
    env, otid = str(tx["environment"]), str(tx["originalTransactionId"])
    sid = sub_id(env, otid)
    sub = eng.get_sub(CHANNEL, sid)
    if sub is None:   # never saw it: read it (this resolves the account from its token and checks it opened the plans screen)
        res = apply(client, otid, env, now=now)
        if not res.get("applied"):
            return {"applied": False, "reason": res.get("reason")}
        sub = eng.get_sub(CHANNEL, sid)
    if _already_ended(sub):
        return {"applied": False, "reason": "already_ended"}
    last, this = sub.get("last_order"), str(tx.get("transactionId") or "")
    if this and last and this != last:
        pay_metrics.emit("VoidedOlderOrder", dims={"channel": CHANNEL})
        return {"applied": False, "reason": "older_order"}
    ref = this or last or sid
    out = eng.refund_plan(CHANNEL, sid, ref, ref, 1, 1, now=now, state="revoked" if kind == "revoked" else "refunded", strike=kind != "revoked")
    return {"applied": True, "state": out.get("state"), "used_credits": out.get("used_credits")}


def reverse_refund(client: Any, tx: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """REFUND_REVERSED: Apple took the refund back (a dispute the customer raised): the removed plan credits come back and the subscription is what Apple says again."""
    env, otid = str(tx["environment"]), str(tx["originalTransactionId"])
    sid = sub_id(env, otid)
    if eng.get_sub(CHANNEL, sid) is None:
        return {"applied": False, "reason": "unknown_subscription"}
    restored = eng.reverse_plan_refund(CHANNEL, sid, now=now)
    res = apply(client, otid, env, now=now)
    return {**res, "restored": restored.get("restored")}


def handle_message(msg: Dict[str, Any], client: Any, secrets: Dict[str, Any], *, now: Optional[float] = None) -> Dict[str, Any]:
    """One verified notification from the queue: {message_id (the notificationUUID), notification: the decoded V2 payload}. The content only says WHICH subscription to read again (except refund and
    revoke, which change money and say so themselves, from a payload Apple signed)."""
    now = time.time() if now is None else now
    n = msg.get("notification") or {}
    ntype, subtype = n.get("notificationType"), n.get("subtype")
    act = action_for(ntype, subtype)
    data = n.get("data") or {}
    tx = data.get("transaction")
    label = f"{ntype}/{subtype}" if subtype else str(ntype)
    if act == "test":
        pay_metrics.emit("AppleTestNotification")
        return {"applied": False, "reason": "test", "type": label}
    if act in ("note", "consumption", "one_time", "ignore", "unknown"):
        pay_metrics.emit({"note": "AppleNote", "consumption": "AppleConsumptionRequest", "one_time": "AppleOneTimeIgnored", "ignore": "AppleIgnored", "unknown": "AppleUnknownType"}[act])
        return {"applied": False, "reason": {"note": "noted", "consumption": "consumption_not_built", "one_time": "one_time_not_built", "ignore": "ignored", "unknown": "unknown_type"}[act], "type": label}
    if not isinstance(tx, dict):
        return {"applied": False, "reason": "no_transaction", "type": label}
    if act == "apply":
        return {**apply(client, str(tx["originalTransactionId"]), str(tx["environment"]), now=now, expected=EXPECTED_STATE.get((str(ntype), subtype if subtype else None))), "type": label}
    if act == "refund":
        return {**end_by_refund(client, tx, "refunded", now=now), "type": label}
    if act == "revoke":
        return {**end_by_refund(client, tx, "revoked", now=now), "type": label}
    return {**reverse_refund(client, tx, now=now), "type": label}   # reverse


def group_of(n: Dict[str, Any], message_id: str) -> str:
    """The FIFO group: one subscription's notifications are handled one at a time."""
    tx = (n.get("data") or {}).get("transaction") or {}
    if tx.get("originalTransactionId") and tx.get("environment"):
        return sub_id(str(tx["environment"]), str(tx["originalTransactionId"]))[:128]
    return str(message_id)[:128]
