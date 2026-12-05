"""Stripe on the web (R279, docs/PAYMENTS_DESIGN_2026-11-30.md section 3.6): a thin client, the real webhook signature check, and the adapter from Stripe's facts to the entitlement engine.

No SDK: the repo calls other HTTP APIs with urllib and a handful of Stripe calls need nothing more (no new dependency, no layer). Nothing here runs without a key: tests use FakeStripe
(tests/pay_fakes.py) and payloads written by hand from Stripe's documented shapes. Stripe's API version is PINNED (API_VERSION) and the readers below accept both shapes of the fields that moved
between versions (a subscription's period lives on the item in newer versions, on the subscription in older ones; an invoice reaches its subscription directly or through `parent`).

Rules this file keeps (design 3.2): events are HINTS, Stripe is the TRUTH: every handler re-reads the subscription and applies it idempotently, so a duplicate, late or out-of-order event cannot
corrupt state. Money is integer minor units. A secret is read at run time from Secrets Manager by NAME and never logged.
"""
import hashlib
import hmac
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from common import entitlements, pay_catalog, pay_consent, pay_engine as eng, pay_metrics, plans

logger = logging.getLogger()

API_BASE = "https://api.stripe.com"
API_VERSION = "2025-03-31.basil"   # pinned on purpose (M: confirm the current version in the Stripe Dashboard before the first live call; the readers accept the older shapes too)
TOLERANCE_S = 300                  # the replay window of a webhook (never 0: that switches the check off)
CHECKOUT_PER_HOUR = 20
LIVE_STRIPE_STATUSES = ("active", "trialing", "past_due", "unpaid", "incomplete", "paused")   # a subscription in any of these blocks a second checkout


class PayError(Exception):
    """A refusal with a stable code and an HTTP status; `key` is the i18n message (common/i18n)."""

    def __init__(self, status: int, code: str, key: str, **extra: Any):
        super().__init__(code)
        self.status, self.code, self.key, self.extra = status, code, key, extra


class SignatureError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ----------------------------------------------------------------------------- webhook signature (the real algorithm)
def verify_signature(payload: bytes, header: str, secrets: List[str], *, tolerance: int = TOLERANCE_S, now: Optional[float] = None) -> Dict[str, Any]:
    """Stripe-Signature: `t=<unix>,v1=<hex>[,v1=<hex>][,v0=...]`. HMAC-SHA256 over `<t>.<raw body>` with the endpoint secret; ANY v1 may match (a secret that is being rotated has two);
    the timestamp must be within `tolerance` seconds. The check is on the RAW body: a parsed and re-serialised body does not verify. Returns the parsed event; raises SignatureError."""
    now = time.time() if now is None else now
    if tolerance <= 0:
        raise ValueError("tolerance must be positive")
    secrets = [s for s in secrets if s]
    if not secrets:
        raise SignatureError("no_secret")
    ts, sigs = None, []
    for part in str(header or "").split(","):
        k, _, v = part.strip().partition("=")
        if k == "t":
            ts = v
        elif k == "v1" and v:
            sigs.append(v)
    try:
        t = int(ts)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise SignatureError("bad_header") from None
    if not sigs:
        raise SignatureError("bad_header")
    signed = str(t).encode() + b"." + payload
    ok = any(hmac.compare_digest(hmac.new(sec.encode(), signed, hashlib.sha256).hexdigest(), sig) for sec in secrets for sig in sigs)
    if not ok:
        raise SignatureError("bad_signature")
    if abs(now - t) > tolerance:
        raise SignatureError("stale")
    try:
        event = json.loads(payload.decode("utf-8"))
    except ValueError:
        raise SignatureError("bad_body") from None
    if not isinstance(event, dict) or not event.get("id") or not event.get("type"):
        raise SignatureError("bad_body")
    return event


def sign(payload: bytes, secret: str, *, t: Optional[int] = None) -> str:
    """The header Stripe would send (used by tests and the sandbox script, never by a handler)."""
    t = int(time.time()) if t is None else t
    return f"t={t},v1=" + hmac.new(secret.encode(), str(t).encode() + b"." + payload, hashlib.sha256).hexdigest()


# ----------------------------------------------------------------------------- secrets (read at run time by NAME; never logged)
_secret_cache: Dict[str, Dict[str, Any]] = {}


def load_secrets(name: Optional[str] = None) -> Dict[str, Any]:
    """{secret_key, webhook_secret, webhook_secret_previous?} from the Secrets Manager secret named by STRIPE_SECRET_NAME. Cached per container for a few minutes."""
    name = name or os.environ.get("STRIPE_SECRET_NAME", "")
    hit = _secret_cache.get(name)
    if hit and time.time() - hit["at"] < 300:
        return hit["v"]
    import boto3
    raw = boto3.client("secretsmanager").get_secret_value(SecretId=name)["SecretString"]
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("the Stripe secret must be a JSON object")
    _secret_cache[name] = {"at": time.time(), "v": value}
    return value


# ----------------------------------------------------------------------------- the client
def encode_form(params: Dict[str, Any], prefix: str = "") -> List[Tuple[str, str]]:
    """Stripe's form encoding: nested dicts as a[b], lists as a[0], booleans as true/false, None skipped."""
    out: List[Tuple[str, str]] = []
    for k, v in params.items():
        key = f"{prefix}[{k}]" if prefix else str(k)
        if v is None:
            continue
        if isinstance(v, dict):
            out += encode_form(v, key)
        elif isinstance(v, (list, tuple)):
            for i, x in enumerate(v):
                out += encode_form(x, f"{key}[{i}]") if isinstance(x, dict) else [(f"{key}[{i}]", str(x))]
        elif isinstance(v, bool):
            out.append((key, "true" if v else "false"))
        else:
            out.append((key, str(v)))
    return out


class EventRetry(Exception):
    """R450: raised from the worker's handlers so the queue delivers the event again later (the event is fine, what it points to is not there yet)."""


class StripeError(Exception):
    def __init__(self, status: int, code: str = "", message: str = ""):
        super().__init__(f"stripe {status} {code}")
        self.status, self.code, self.message = status, code, message


class StripeClient:
    """The calls the pay stack makes. One method per call, so the fake in tests has the same surface. Restricted key (docs 6, A16): Checkout Sessions, Customers, Billing Portal sessions, Subscriptions,
    Refunds, Prices and Products read, Invoices, Charges and Events read."""

    def __init__(self, secret_key: str, *, timeout: float = 10.0, opener: Any = None):
        self._key, self._timeout, self._open = secret_key, timeout, opener or urllib.request.urlopen

    def _call(self, method: str, path: str, params: Optional[Dict[str, Any]] = None, *, idempotency_key: Optional[str] = None) -> Dict[str, Any]:
        data = urllib.parse.urlencode(encode_form(params or {})).encode() if method != "GET" else None
        url = API_BASE + path + (("?" + urllib.parse.urlencode(encode_form(params or {}))) if method == "GET" and params else "")
        headers = {"Authorization": f"Bearer {self._key}", "Stripe-Version": API_VERSION, "User-Agent": os.environ.get("HTTP_USER_AGENT", "videomk/1.0")}
        if method != "GET":
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with self._open(req, timeout=self._timeout) as r:
                return json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode("utf-8")).get("error", {})
            except Exception:   # noqa: BLE001
                err = {}
            raise StripeError(e.code, str(err.get("code") or err.get("type") or ""), str(err.get("message") or "")[:200]) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise StripeError(0, "network", type(e).__name__) from None

    def price_for_lookup_key(self, key: str) -> Optional[str]:
        res = self._call("GET", "/v1/prices", {"lookup_keys": [key], "active": True, "limit": 1})
        data = res.get("data") or []
        return data[0]["id"] if data else None

    def create_customer(self, *, email: Optional[str], user: str, idempotency_key: str) -> Dict[str, Any]:
        return self._call("POST", "/v1/customers", {"email": email, "metadata": {"user_id": user}}, idempotency_key=idempotency_key)

    def create_checkout_session(self, params: Dict[str, Any], *, idempotency_key: str) -> Dict[str, Any]:
        return self._call("POST", "/v1/checkout/sessions", params, idempotency_key=idempotency_key)

    def create_portal_session(self, customer: str, return_url: str) -> Dict[str, Any]:
        return self._call("POST", "/v1/billing_portal/sessions", {"customer": customer, "return_url": return_url})

    def retrieve_subscription(self, sub_id: str) -> Dict[str, Any]:
        return self._call("GET", f"/v1/subscriptions/{urllib.parse.quote(sub_id, safe='')}", {"expand": ["latest_invoice", "items.data.price"]})

    def retrieve_invoice(self, invoice_id: str) -> Dict[str, Any]:
        return self._call("GET", f"/v1/invoices/{urllib.parse.quote(invoice_id, safe='')}", {"expand": ["payments"]})

    def retrieve_charge(self, charge_id: str) -> Dict[str, Any]:
        return self._call("GET", f"/v1/charges/{urllib.parse.quote(charge_id, safe='')}")

    def create_refund(self, *, payment_intent: str, amount: int, metadata: Dict[str, str], idempotency_key: str) -> Dict[str, Any]:
        return self._call("POST", "/v1/refunds", {"payment_intent": payment_intent, "amount": int(amount), "metadata": metadata}, idempotency_key=idempotency_key)

    def cancel_subscription(self, sub_id: str, *, idempotency_key: str) -> Dict[str, Any]:
        return self._call("DELETE", f"/v1/subscriptions/{urllib.parse.quote(sub_id, safe='')}", {"prorate": False, "invoice_now": False}, idempotency_key=idempotency_key)

    def list_subscriptions(self, customer: str) -> List[Dict[str, Any]]:
        """Every subscription of one customer, any status (the duplicate check reads Stripe's own word, never only our table)."""
        res = self._call("GET", "/v1/subscriptions", {"customer": customer, "status": "all", "limit": 20})
        return list(res.get("data") or [])

    def set_cancel_at_period_end(self, sub_id: str, *, idempotency_key: str) -> Dict[str, Any]:
        return self._call("POST", f"/v1/subscriptions/{urllib.parse.quote(sub_id, safe='')}", {"cancel_at_period_end": True}, idempotency_key=idempotency_key)


# ----------------------------------------------------------------------------- reading Stripe's shapes (both generations)
def _g(d: Any, *path: str) -> Any:
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def first_item(sub: Dict[str, Any]) -> Dict[str, Any]:
    items = _g(sub, "items", "data") or []
    return items[0] if items else {}


def period(sub: Dict[str, Any]) -> Tuple[Optional[int], Optional[int]]:
    """(start, end) of the current period: on the item in newer API versions, on the subscription in older ones."""
    it = first_item(sub)
    start = it.get("current_period_start") if it.get("current_period_start") is not None else sub.get("current_period_start")
    end = it.get("current_period_end") if it.get("current_period_end") is not None else sub.get("current_period_end")
    return (int(start) if start is not None else None, int(end) if end is not None else None)


def invoice_subscription_id(inv: Dict[str, Any]) -> Optional[str]:
    sub = inv.get("subscription") or _g(inv, "parent", "subscription_details", "subscription")
    return sub.get("id") if isinstance(sub, dict) else sub


def payment_ref_of_invoice(inv: Optional[Dict[str, Any]]) -> Optional[str]:
    """What a refund is made against: the invoice's payment intent (older versions: `payment_intent`; newer: invoice.payments[].payment.payment_intent)."""
    if not isinstance(inv, dict):
        return None
    pi = inv.get("payment_intent")
    if isinstance(pi, dict):
        pi = pi.get("id")
    if pi:
        return str(pi)
    for p in _g(inv, "payments", "data") or []:
        pi = _g(p, "payment", "payment_intent")
        if pi:
            return str(pi.get("id") if isinstance(pi, dict) else pi)
    return None


def paid_at_of_invoice(inv: Dict[str, Any]) -> Optional[int]:
    v = _g(inv, "status_transitions", "paid_at") or inv.get("created")
    return int(v) if v else None


def consent_of(meta: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    meta = meta or {}
    if not meta.get("consent_v"):
        return None
    return {"version": meta.get("consent_v"), "at": int(meta["consent_at"]) if str(meta.get("consent_at") or "").isdigit() else None, "boxes": meta.get("consent_boxes"), "country": meta.get("consent_country")}


def state_of(sub: Dict[str, Any], *, now: float, grace_days: int) -> Tuple[str, Optional[int], Optional[int], bool]:
    """(our state, period_end to record, grace_until, renews) from a Stripe subscription (docs 3.3). A failed renewal (past_due) keeps the plan for `grace_days` after the PAID-THROUGH point
    (the previous period's end, which is the new period's start), then it is on hold."""
    status = sub.get("status")
    start, end = period(sub)
    renews = not (sub.get("cancel_at_period_end") or sub.get("cancel_at"))
    if status in ("active", "trialing"):
        return "active", end, None, bool(renews)
    if status == "past_due":
        paid_through = start if start is not None else end
        until = int(paid_through or now) + grace_days * 86400
        return ("grace" if now < until else "hold"), paid_through, until, False
    if status in ("unpaid", "paused"):
        return "hold", start if start is not None else end, None, False
    if status in ("canceled", "incomplete_expired"):
        ended = sub.get("ended_at") or sub.get("canceled_at")
        return "expired", int(ended) if ended and (end is None or int(ended) < end) else end, None, False
    return "pending", end, None, False


# ----------------------------------------------------------------------------- Stripe subscription -> engine
def snapshot(client: Any, sub_id: str, *, now: float, event_at: Optional[int] = None, user_hint: Optional[str] = None, cfg: Optional[Dict[str, Any]] = None,
             gone: Optional[Dict[str, Any]] = None) -> Optional[eng.SubUpdate]:
    """Re-read the subscription (the truth) and say what it is now in the engine's normal form. None: a price we do not sell, or an account we cannot find (counted).
    `gone`: the subscription object of a `customer.subscription.deleted` event, used only when Stripe no longer has the subscription (Managed Payments deletes the data of a customer who asks)."""
    cfg = plans.config() if cfg is None else cfg
    try:
        sub = client.retrieve_subscription(sub_id)
    except StripeError as e:
        if e.status != 404 or not gone:
            raise
        sub = gone
    price = first_item(sub).get("price") or {}
    row = pay_catalog.by_stripe_key(str(price.get("lookup_key") or ""))
    if not row or row.get("kind") != "plan":
        pay_metrics.emit("UnknownPrice")
        logger.warning("PAY_UNKNOWN_PRICE sub=%s", sub_id)
        return None
    customer = sub.get("customer") if isinstance(sub.get("customer"), str) else _g(sub, "customer", "id")
    user = (sub.get("metadata") or {}).get("user_id") or user_hint or (eng.user_of_customer(customer) if customer else None)
    if not user:
        pay_metrics.emit("OrphanRenewal")
        logger.warning("PAY_ORPHAN_SUBSCRIPTION sub=%s", sub_id)
        return None
    if eng.account_deleted(user):
        pay_metrics.emit("DeletedAccountEvent")
        logger.warning("PAY_DELETED_ACCOUNT_EVENT sub=%s", sub_id)
        return None
    state, end, grace_until, renews = state_of(sub, now=now, grace_days=int(cfg["past_due_grace_days"]))
    start, _ = period(sub)
    inv = sub.get("latest_invoice") if isinstance(sub.get("latest_invoice"), dict) else None
    ref = payment_ref_of_invoice(inv)
    if inv and not ref and inv.get("id") and inv.get("amount_paid"):
        try:
            ref = payment_ref_of_invoice(client.retrieve_invoice(inv["id"]))
        except StripeError:
            ref = None
    paid = bool(inv and inv.get("status") == "paid")
    return eng.SubUpdate(
        channel="web", store_sub=sub_id, user=user, sku=row["id"], state=state, period_start=int(start if start is not None else (sub.get("start_date") or now)), period_end=end, snapshot_at=int(now), renews=renews,
        grace_until=grace_until, orig_start=int(sub.get("start_date") or sub.get("created") or now), change_at=int(event_at or now), env="prod" if sub.get("livemode") else "test", customer=customer,
        last_order=(inv or {}).get("id") if paid else None, last_payment_ref=ref if paid else None, last_amount_minor=int(inv.get("amount_paid") or 0) if paid else None, currency=(inv or {}).get("currency") if paid else None,
        paid_at=paid_at_of_invoice(inv) if paid else None, consent=consent_of(sub.get("metadata")))


def _apply_sub(client: Any, sub_id: str, *, now: float, event_at: Optional[int] = None, user_hint: Optional[str] = None, gone: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    try:
        upd = snapshot(client, sub_id, now=now, event_at=event_at, user_hint=user_hint, gone=gone)
    except StripeError as e:
        if e.status != 404:
            raise
        pay_metrics.emit("SubscriptionGone")   # Stripe deleted it (a customer's data-deletion request under Managed Payments): nothing to read, nothing to retry
        logger.warning("PAY_SUBSCRIPTION_GONE sub=%s", sub_id)
        return {"applied": False, "reason": "subscription_gone"}
    if upd is None:
        return {"applied": False, "reason": "unknown_price_or_account"}
    res = eng.apply_update(upd, now=now)
    if upd.last_payment_ref:   # the way back from a charge (a refund or a dispute names the payment, not the subscription)
        eng.remember_payment(upd.last_payment_ref, "web", sub_id, upd.last_order, upd.last_amount_minor, upd.user)
    return {"applied": not res.stale, "stale": res.stale, "state": upd.state, "primary": res.primary, "duplicates": res.duplicates, "user": upd.user}


# ----------------------------------------------------------------------------- the events
def _pack_session(client: Any, session: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    meta = session.get("metadata") or {}
    user = session.get("client_reference_id") or meta.get("user_id")
    pi = session.get("payment_intent") if isinstance(session.get("payment_intent"), str) else _g(session, "payment_intent", "id")
    if session.get("payment_status") != "paid":
        return {"applied": False, "reason": "not_paid_yet"}
    if not user or not pi or not meta.get("sku"):
        pay_metrics.emit("OrphanPack")
        return {"applied": False, "reason": "missing_user_or_order"}
    r = eng.apply_pack(user, meta["sku"], pi, channel="web", amount_minor=int(session.get("amount_total") or 0), currency=session.get("currency"), env="prod" if session.get("livemode") else "test",
                       consent=consent_of(meta), now=now)
    return {"applied": r["granted"], "credits": r["credits"], "user": user}


def _sub_of_charge(client: Any, charge: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """(store_sub, invoice id) of a plan charge, or None. First our own PAYREF record, then the charge's invoice."""
    pi = charge.get("payment_intent") if isinstance(charge.get("payment_intent"), str) else _g(charge, "payment_intent", "id")
    ref = eng.recall_payment(pi) if pi else None
    if ref:
        return ref["store_sub"], ref.get("order") or ""
    inv_id = charge.get("invoice") if isinstance(charge.get("invoice"), str) else _g(charge, "invoice", "id")
    if inv_id:
        sub_id = invoice_subscription_id(client.retrieve_invoice(inv_id))
        if sub_id:
            return sub_id, inv_id
    return None


def _unknown_charge(charge: Dict[str, Any]) -> Dict[str, Any]:
    """A refund or dispute on a charge that no payment record or invoice explains. R450: under Managed Payments a charge has NO invoice, and a dispute can arrive seconds after the charge, BEFORE
    the invoice.paid event has written the payment record (sandbox card 0259): for a customer we know the event is retried later instead of being dropped (five tries, then the dead-letter alarm).
    A customer we do not know (another product on the same Stripe account) is acknowledged and counted as before."""
    pay_metrics.emit("RefundUnknownCharge")
    cus = charge.get("customer") if isinstance(charge.get("customer"), str) else _g(charge, "customer", "id")
    if cus and eng.user_of_customer(cus):
        raise EventRetry("charge of a known customer without a payment record yet")
    return {"applied": False, "reason": "unknown_charge"}


def _charge_pi(charge: Dict[str, Any]) -> Optional[str]:
    return charge.get("payment_intent") if isinstance(charge.get("payment_intent"), str) else _g(charge, "payment_intent", "id")


def _refunded(client: Any, charge: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    total_refunded, amount = int(charge.get("amount_refunded") or 0), int(charge.get("amount") or 0)
    pi = _charge_pi(charge)
    order = eng.get_order("web", pi) if pi else None
    if order:   # a pack: the credits follow the money returned (cumulative, so a replay or a late event moves nothing)
        delta = total_refunded - int(order.get("refunded_minor") or 0)
        if delta <= 0:
            return {"applied": False, "reason": "nothing_new"}
        r = eng.refund_pack("web", pi, f"c{total_refunded}", delta, now=now, strike=not order.get("withdraw_ref"))
        return {"applied": r.get("applied", False), "removed": r.get("removed"), "shortfall": r.get("shortfall")}
    found = _sub_of_charge(client, charge)
    if not found:
        return _unknown_charge(charge)
    sub_id, order_id = found
    r = eng.refund_plan("web", sub_id, order_id, f"c{total_refunded}", total_refunded, amount, now=now)
    return {"applied": True, **{k: v for k, v in r.items() if k in ("state", "partial", "used_credits")}}


def _dispute(client: Any, dispute: Dict[str, Any], *, now: float, closed: bool) -> Dict[str, Any]:
    charge = client.retrieve_charge(dispute["charge"] if isinstance(dispute.get("charge"), str) else _g(dispute, "charge", "id"))
    pi = _charge_pi(charge)
    order = eng.get_order("web", pi) if pi else None
    if closed and dispute.get("status") != "won":
        return {"applied": False, "reason": f"closed_{dispute.get('status')}"}
    if order:
        if closed:
            return {"applied": True, "restored": eng.reverse_dispute_pack("web", pi, dispute["id"], now=now)}
        r = eng.dispute_pack("web", pi, dispute["id"], now=now)
        return {"applied": r.get("applied", False), "removed": r.get("removed")}
    found = _sub_of_charge(client, charge)
    if not found:
        return _unknown_charge(charge)
    sub_id, order_id = found
    if closed:
        r = eng.reverse_plan_refund("web", sub_id, now=now)
        _apply_sub(client, sub_id, now=now)   # then the store's own word decides what the plan is
        return {"applied": True, **r}
    return {"applied": True, **eng.dispute_plan("web", sub_id, order_id, dispute["id"], now=now)}


# The events the webhook endpoint must be subscribed to (the setup script uses this list; a test proves handle_event knows each one).
HANDLED_EVENTS = ("checkout.session.completed", "checkout.session.async_payment_succeeded", "checkout.session.async_payment_failed", "invoice.paid", "invoice.payment_failed",
                  "invoice.payment_action_required", "customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted", "customer.subscription.paused",
                  "customer.subscription.resumed", "charge.refunded", "charge.dispute.created", "charge.dispute.closed", "radar.early_fraud_warning.created")


def handle_event(event: Dict[str, Any], client: Any, *, now: Optional[float] = None) -> Dict[str, Any]:
    """One verified Stripe event -> the engine. Safe to run twice (the worker also dedupes by event id). Unknown types are ignored and counted."""
    now = time.time() if now is None else now
    kind, obj, at = str(event.get("type")), (event.get("data") or {}).get("object") or {}, event.get("created")
    if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        customer = obj.get("customer") if isinstance(obj.get("customer"), str) else _g(obj, "customer", "id")
        user = obj.get("client_reference_id") or (obj.get("metadata") or {}).get("user_id")
        if customer and user:
            if eng.account_deleted(user):
                pay_metrics.emit("DeletedAccountEvent")
                return {"applied": False, "reason": "account_deleted"}
            owner = eng.user_of_customer(customer)
            if owner and owner != user:   # a customer belongs to ONE account for good: a conflicting claim is counted and never relinks it
                pay_metrics.emit("CustomerLinkConflict")
                logger.warning("PAY_CUSTOMER_LINK_CONFLICT customer=%s", customer)
                return {"applied": False, "reason": "customer_link_conflict"}
            eng.link_customer(user, customer)
        if obj.get("mode") == "payment":
            return _pack_session(client, obj, now=now)
        sub_id = obj.get("subscription") if isinstance(obj.get("subscription"), str) else _g(obj, "subscription", "id")
        return _apply_sub(client, sub_id, now=now, event_at=at, user_hint=user) if sub_id else {"applied": False, "reason": "no_subscription"}
    if kind == "checkout.session.async_payment_failed":
        pay_metrics.emit("PaymentFailed", dims={"channel": "web"})
        return {"applied": False, "reason": "async_payment_failed"}
    if kind in ("invoice.paid", "invoice.payment_failed", "invoice.payment_action_required"):
        sub_id = invoice_subscription_id(obj)
        if kind == "invoice.payment_failed":
            pay_metrics.emit("PaymentFailed", dims={"channel": "web"})
        return _apply_sub(client, sub_id, now=now, event_at=at) if sub_id else {"applied": False, "reason": "invoice_without_subscription"}
    if kind in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted", "customer.subscription.paused", "customer.subscription.resumed"):
        return _apply_sub(client, obj["id"], now=now, event_at=at, gone=obj if kind == "customer.subscription.deleted" else None)
    if kind == "charge.refunded":
        return _refunded(client, obj, now=now)
    if kind == "charge.dispute.created":
        return _dispute(client, obj, now=now, closed=False)
    if kind == "charge.dispute.closed":
        return _dispute(client, obj, now=now, closed=True)
    if kind == "radar.early_fraud_warning.created":
        pay_metrics.emit("EarlyFraudWarning")
        return {"applied": False, "reason": "logged"}
    pay_metrics.emit("EventIgnored")
    return {"applied": False, "reason": "ignored"}


# ----------------------------------------------------------------------------- the routes' logic (the handler only does HTTP)
def create_checkout(client: Any, user: str, email: Optional[str], sku_id: str, *, consent: Any, locale: str, country: Optional[str], origin: str, now: Optional[float] = None,
                    cfg: Optional[Dict[str, Any]] = None, currency: Optional[str] = None) -> Dict[str, Any]:
    """Stripe Checkout (hosted page). Refuses (409) a second plan while any plan is active or in grace. Records the consent as proof (CHK# item and the Checkout metadata)."""
    now = int(time.time() if now is None else now)
    cfg = plans.config() if cfg is None else cfg
    row = pay_catalog.sku(sku_id)
    if not row or not row["active"]:
        raise PayError(400, "sku_unavailable", "plan.pay.sku_unavailable")
    ok = pay_consent.check(consent)
    if not ok:
        raise PayError(400, "consent_required", "plan.pay.consent_required")
    if not eng.rate_ok(user, "checkout", CHECKOUT_PER_HOUR, now=now):
        raise PayError(429, "rate_limited", "plan.pay.rate_limited")
    if row["kind"] == "plan":
        cur = entitlements.effective(user, now=now, unlimited=False)
        if cur["state"] in ("active", "grace") and cur["plan"] != "free":
            raise PayError(409, "plan_managed_elsewhere", "plan.pay.plan_managed_here" if cur["source"] == "web" else "plan.pay.plan_managed_elsewhere", managed_by=cur["source"])
    customer = eng.customer_of(user)
    try:
        if not customer:
            customer = client.create_customer(email=email, user=user, idempotency_key=f"cust-{user}")["id"]
            eng.link_customer(user, customer)
        if row["kind"] == "plan":   # Stripe's own word: a subscription we have not heard about yet (webhook still on its way) or one on hold still counts. One plan per account, managed in the portal.
            if any(sb.get("status") in LIVE_STRIPE_STATUSES for sb in client.list_subscriptions(customer)):
                pay_metrics.emit("CheckoutRefusedDuplicate", dims={"channel": "web"})
                raise PayError(409, "plan_managed_elsewhere", "plan.pay.plan_managed_here", managed_by="web")
        price = client.price_for_lookup_key(row["stripe"])
        if not price:
            pay_metrics.emit("PriceMissing")
            raise PayError(503, "sku_unavailable", "plan.pay.sku_unavailable")
        meta = {"user_id": user, "sku": sku_id, "consent_v": ok["version"], "consent_at": str(now // 60 * 60), "consent_boxes": "11", "consent_country": (country or "")[:2], "locale": pay_consent.lang(locale)}
        params: Dict[str, Any] = {
            "mode": "subscription" if row["kind"] == "plan" else "payment", "customer": customer, "client_reference_id": user, "line_items": [{"price": price, "quantity": 1}],
            "success_url": f"{origin}/wallet/return?result=success&session_id={{CHECKOUT_SESSION_ID}}", "cancel_url": f"{origin}/wallet/return?result=cancel", "locale": pay_consent.lang(locale),
            "metadata": meta}
        managed = cfg["pay_tax_mode"] == "managed"
        if not managed:   # R450: Stripe refuses custom_text under Managed Payments (sandbox answer: "custom_text cannot be used with Managed Payments"), so the 14-day refund line is on the Checkout page only in the plain mode; the plans page always shows it
            params["custom_text"] = {"submit": {"message": pay_consent.checkout_note(locale)}}
        cur = pay_catalog.checkout_currency(row, currency, country, cfg) if row["kind"] == "plan" else "usd"
        if cur != "usd":   # R555: the price carries this currency (setup added it as a currency option); Checkout charges in it. USD is the base and needs no parameter.
            params["currency"] = cur
            meta["currency"] = cur
        if row["kind"] == "plan":
            params["subscription_data"] = {"metadata": meta}
        else:
            params["payment_intent_data"] = {"metadata": meta}
            if not managed:
                params["invoice_creation"] = {"enabled": True, "invoice_data": {"metadata": meta}}   # under Managed Payments Stripe sends the invoice and receipt itself
        if managed:
            # Stripe Managed Payments (docs.stripe.com/payments/managed-payments/set-up and update-checkout, read 3 Dec 2026): Stripe is the merchant of record. API version 2025-03-31.basil or later (ours),
            # no preview header. The parameters Stripe controls MUST NOT be sent, or the session is refused: automatic_tax, tax_id_collection, customer_update, payment_method_types and
            # payment_method_configuration, adaptive_pricing, shipping, Connect fields, invoice_creation, subscription_data.invoice_settings/default_tax_rates. Stripe collects the name and billing
            # address itself (so billing_address_collection is not sent either). Never an automatic fallback to the other mode: who is the seller is a legal fact, switched only by the knob pay_tax_mode.
            params["managed_payments"] = {"enabled": True}
        else:
            # R450: an account can have Managed Payments ON BY DEFAULT (the sandbox did: "enabled by default on your account"), and then plain Checkout needs it switched off for the request
            params.update({"managed_payments": {"enabled": False}, "billing_address_collection": "required", "automatic_tax": {"enabled": True}, "tax_id_collection": {"enabled": True}, "customer_update": {"address": "auto", "name": "auto"}})
        # one minute of idempotency per account, product AND parameters (the same key with other parameters is a Stripe error, so a changed locale or country is a new key)
        fingerprint = hashlib.sha256(json.dumps(params, sort_keys=True, default=str).encode()).hexdigest()[:12]
        session = client.create_checkout_session(params, idempotency_key=f"chk-{user}-{sku_id}-{now // 60}-{fingerprint}")
    except StripeError as e:
        pay_metrics.emit("StripeError", dims={"call": "checkout"})
        logger.warning("PAY_STRIPE_ERROR call=checkout status=%s code=%s message=%s", e.status, e.code, (e.message or "")[:200])
        raise PayError(502, "store_unavailable", "plan.pay.store_unavailable") from None
    eng.record_checkout(session["id"], user, sku_id, ok, locale=pay_consent.lang(locale), country=country, now=now)
    return {"url": session["url"], "session_id": session["id"]}


def create_portal(client: Any, user: str, *, origin: str) -> Dict[str, Any]:
    customer = eng.customer_of(user)
    if not customer:
        raise PayError(404, "no_customer", "plan.pay.no_customer")
    try:
        return {"url": client.create_portal_session(customer, f"{origin}/wallet")["url"]}
    except StripeError as e:
        pay_metrics.emit("StripeError", dims={"call": "portal"})
        logger.warning("PAY_STRIPE_ERROR call=portal status=%s code=%s message=%s", e.status, e.code, (e.message or "")[:200])
        raise PayError(502, "store_unavailable", "plan.pay.store_unavailable") from None


_WITHDRAW_KEY = {"window_over": "plan.pay.withdraw_window_over", "all_used": "plan.pay.withdraw_all_used"}


def withdraw(client: Any, user: str, *, order_id: Optional[str] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """The 14-day refund of unused credits (design 5.3 and the EU withdrawal button): refund the unused share, end the plan (or claw the pack back), no strike. Safe to repeat: Stripe's idempotency
    key makes the refund one refund; the engine steps are idempotent."""
    now = time.time() if now is None else now
    if order_id:
        q = eng.quote_pack_withdrawal("web", order_id, now=now)
        order = eng.get_order("web", order_id)
        if not order or order["user_id"] != user:
            raise PayError(404, "withdraw_unavailable", "plan.pay.withdraw_none")
        pay_ref, key_part = order_id, f"pack-{order_id}"
    else:
        q = eng.withdraw_quote(user, now=now)
        pay_ref, key_part = q.get("payment_ref"), f"plan-{q.get('sub')}-{q.get('payment_ref')}"
    if not q.get("eligible"):
        raise PayError(409, "withdraw_unavailable", _WITHDRAW_KEY.get(str(q.get("reason")), "plan.pay.withdraw_none"), reason=q.get("reason"))
    try:
        if order_id:
            eng.mark_withdraw(order["channel"], order_id)   # before the money moves: the refund event that follows must not count as a strike
        refund = client.create_refund(payment_intent=pay_ref, amount=int(q["refund_minor"]), metadata={"videomk_withdraw": "1", "user_id": user}, idempotency_key=f"withdraw-{key_part}")
        if not order_id:
            sub_id = q["sub"].split("#", 2)[2]
            try:
                client.cancel_subscription(sub_id, idempotency_key=f"withdraw-cancel-{sub_id}")
            except StripeError as e:
                if e.status != 404:   # already gone is fine
                    raise
            eng.withdraw_done("web", sub_id, now=now)
    except StripeError as e:
        pay_metrics.emit("StripeError", dims={"call": "withdraw"})
        logger.warning("PAY_STRIPE_ERROR call=withdraw status=%s code=%s message=%s", e.status, e.code, (e.message or "")[:200])
        raise PayError(502, "store_unavailable", "plan.pay.store_unavailable") from None
    return {"refunded_minor": int(q["refund_minor"]), "currency": q.get("currency"), "refund_id": refund.get("id")}


def admin_cancel(client: Any, user: str, *, refund: bool = False, at_period_end: bool = False, strike: bool = False, apply: bool = False, now: Optional[float] = None) -> Dict[str, Any]:
    """The owner's path (backend/scripts/pay_admin.py cancel): end an account's WEB plan, optionally giving the last payment back in full. It only acts through Stripe: the cancel and the refund come back
    as the normal webhook events and the engine follows (plan ends, unused plan credits go). A refund made this way is no strike unless `strike` is set (a goodwill refund is not the person's doing).
    Without `apply` nothing is sent: it says what it would do. Refuses (404) when the account has no web plan that is active, in grace or on hold."""
    now = time.time() if now is None else now
    live = [s for s in eng.subs_of(user) if s.get("channel") == "web" and s.get("state") in ("active", "grace", "hold")]
    if not live:
        raise PayError(404, "no_web_plan", "plan.pay.withdraw_none")
    if at_period_end and refund:
        raise PayError(400, "bad_request", "err.generic")   # a refund ends the plan now: it cannot wait for the period end
    sub = sorted(live, key=eng._score, reverse=True)[0]
    sub_id = sub["pk"].split("#", 2)[2]
    ref, amount = sub.get("last_payment_ref"), int(sub.get("last_amount_minor") or 0)
    plan = {"user": user, "subscription": sub_id, "plan": sub.get("plan"), "state": sub.get("state"), "action": "cancel at period end" if at_period_end else "cancel now",
            "refund_minor": amount if refund and ref else 0, "currency": sub.get("currency"), "payment": ref, "strike": bool(refund and strike), "applied": False}
    if refund and not ref:
        plan["note"] = "no recorded payment to refund: the cancel would go ahead without a refund"
    if not apply:
        return plan
    try:
        if refund and ref and amount > 0:
            if not strike:
                eng.table().update_item(Key={"pk": sub["pk"], "sk": "META"}, UpdateExpression="SET withdrawn_at = :n", ExpressionAttributeValues={":n": int(now)})   # the refund event that follows is no strike
            client.create_refund(payment_intent=ref, amount=amount, metadata={"videomk_admin": "1", "user_id": user}, idempotency_key=f"admin-refund-{sub_id}-{ref}")
        if at_period_end:
            client.set_cancel_at_period_end(sub_id, idempotency_key=f"admin-cap-{sub_id}")
        else:
            try:
                client.cancel_subscription(sub_id, idempotency_key=f"admin-cancel-{sub_id}")
            except StripeError as e:
                if e.status != 404:   # already gone is fine
                    raise
    except StripeError as e:
        pay_metrics.emit("StripeError", dims={"call": "admin_cancel"})
        raise PayError(502, "store_unavailable", "plan.pay.store_unavailable", stripe_status=e.status, stripe_code=e.code) from None
    pay_metrics.emit("AdminCancel", dims={"channel": "web"})
    return {**plan, "applied": True}
