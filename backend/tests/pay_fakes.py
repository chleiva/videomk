"""A fake Stripe (R279): the same surface as common/pay_stripe.StripeClient, objects written by hand in the shapes Stripe documents. No network, no key."""
import itertools
from typing import Any, Dict, List, Optional

from common import pay_stripe

_ids = itertools.count(1)


def new_id(prefix: str) -> str:
    return f"{prefix}_{next(_ids):04d}"


def sub_obj(sub_id="sub_1", *, lookup="pro_monthly", status="active", start=1_800_000_000, end=1_802_592_000, customer="cus_1", user=None, cancel_at_period_end=False, latest_invoice=None, livemode=False,
            shape="new", extra_meta=None) -> Dict[str, Any]:
    """A subscription. shape 'new': the period on the item (API 2025-03-31 and later); 'old': on the subscription."""
    item: Dict[str, Any] = {"id": "si_1", "price": {"id": f"price_{lookup}", "lookup_key": lookup, "currency": "usd"}, "quantity": 1}
    top: Dict[str, Any] = {}
    (item if shape == "new" else top).update({"current_period_start": start, "current_period_end": end})
    return {"id": sub_id, "object": "subscription", "status": status, "customer": customer, "start_date": start, "created": start, "livemode": livemode, "cancel_at_period_end": cancel_at_period_end,
            "cancel_at": None, "items": {"data": [item]}, "metadata": {**({"user_id": user} if user else {}), **(extra_meta or {})}, "latest_invoice": latest_invoice, **top}


def invoice_obj(inv_id="in_1", *, sub="sub_1", amount=1499, pi="pi_1", status="paid", paid_at=1_800_000_100, shape="old") -> Dict[str, Any]:
    inv = {"id": inv_id, "object": "invoice", "status": status, "amount_paid": amount if status == "paid" else 0, "amount_due": amount, "currency": "usd", "created": paid_at - 5,
           "status_transitions": {"paid_at": paid_at if status == "paid" else None}}
    if shape == "old":
        inv.update({"subscription": sub, "payment_intent": pi})
    else:   # newer generation: the subscription under `parent`, the payment under `payments`
        inv.update({"parent": {"type": "subscription_details", "subscription_details": {"subscription": sub}}, "payments": {"data": [{"payment": {"type": "payment_intent", "payment_intent": pi}}]}})
    return inv


def event(kind: str, obj: Dict[str, Any], *, eid: Optional[str] = None, created=1_800_000_050, livemode=False) -> Dict[str, Any]:
    return {"id": eid or new_id("evt"), "object": "event", "type": kind, "created": created, "livemode": livemode, "api_version": pay_stripe.API_VERSION, "data": {"object": obj}}


def checkout_session(*, mode="subscription", user="u", sub="sub_1", customer="cus_1", pi=None, paid=True, sku=None, amount_total=None, livemode=False) -> Dict[str, Any]:
    return {"id": new_id("cs"), "object": "checkout.session", "mode": mode, "customer": customer, "client_reference_id": user, "subscription": sub if mode == "subscription" else None,
            "payment_intent": pi if mode == "payment" else None, "payment_status": "paid" if paid else "unpaid", "amount_total": amount_total, "currency": "usd", "livemode": livemode,
            "metadata": {"user_id": user, **({"sku": sku} if sku else {})}}


def charge_obj(charge_id="ch_1", *, pi="pi_1", amount=1499, refunded=0, invoice=None) -> Dict[str, Any]:
    return {"id": charge_id, "object": "charge", "payment_intent": pi, "amount": amount, "amount_refunded": refunded, "refunded": refunded >= amount, "currency": "usd", "invoice": invoice, "metadata": {}}


def dispute_obj(dispute_id="dp_1", *, charge="ch_1", status="needs_response", amount=1499) -> Dict[str, Any]:
    return {"id": dispute_id, "object": "dispute", "charge": charge, "status": status, "amount": amount, "reason": "fraudulent"}


class FakeStripe:
    def __init__(self) -> None:
        self.subs: Dict[str, Dict[str, Any]] = {}
        self.invoices: Dict[str, Dict[str, Any]] = {}
        self.charges: Dict[str, Dict[str, Any]] = {}
        self.prices = {k: f"price_{k}" for k in ("pro_monthly", "pro_yearly", "max_monthly", "max_yearly", "credits_200", "credits_450")}
        self.customers: Dict[str, Dict[str, Any]] = {}
        self.sessions: List[Dict[str, Any]] = []
        self.session_params: List[Dict[str, Any]] = []
        self.portals: List[Dict[str, Any]] = []
        self.refunds: Dict[str, Dict[str, Any]] = {}
        self.cancelled: List[str] = []
        self.fail: Optional[pay_stripe.StripeError] = None
        self.calls: List[str] = []

    def _maybe_fail(self, name: str) -> None:
        self.calls.append(name)
        if self.fail:
            raise self.fail

    def price_for_lookup_key(self, key):
        self._maybe_fail("price")
        return self.prices.get(key)

    def create_customer(self, *, email, user, idempotency_key):
        self._maybe_fail("customer")
        c = {"id": new_id("cus"), "email": email, "metadata": {"user_id": user}}
        self.customers[c["id"]] = c
        return c

    def create_checkout_session(self, params, *, idempotency_key):
        self._maybe_fail("checkout")
        s = {"id": new_id("cs"), "url": "https://checkout.stripe.example/c/pay/" + new_id("x"), **{"mode": params["mode"]}}
        self.sessions.append(s)
        self.session_params.append(params)
        return s

    def create_portal_session(self, customer, return_url):
        self._maybe_fail("portal")
        p = {"id": new_id("bps"), "url": "https://billing.stripe.example/p/session/" + new_id("x"), "customer": customer, "return_url": return_url}
        self.portals.append(p)
        return p

    def retrieve_subscription(self, sub_id):
        self._maybe_fail("subscription")
        if sub_id not in self.subs:
            raise pay_stripe.StripeError(404, "resource_missing", "No such subscription")
        s = dict(self.subs[sub_id])
        li = s.get("latest_invoice")
        s["latest_invoice"] = self.invoices.get(li) if isinstance(li, str) else li
        return s

    def retrieve_invoice(self, invoice_id):
        self._maybe_fail("invoice")
        return self.invoices[invoice_id]

    def retrieve_charge(self, charge_id):
        self._maybe_fail("charge")
        return self.charges[charge_id]

    def create_refund(self, *, payment_intent, amount, metadata, idempotency_key):
        self._maybe_fail("refund")
        for r in self.refunds.values():
            if r["key"] == idempotency_key:
                return r
        r = {"id": new_id("re"), "payment_intent": payment_intent, "amount": amount, "metadata": metadata, "key": idempotency_key}
        self.refunds[r["id"]] = r
        return r

    def cancel_subscription(self, sub_id, *, idempotency_key):
        self._maybe_fail("cancel")
        self.cancelled.append(sub_id)
        if sub_id in self.subs:
            self.subs[sub_id]["status"] = "canceled"
        return {"id": sub_id, "status": "canceled"}

    def list_subscriptions(self, customer):
        self._maybe_fail("list_subscriptions")
        return [dict(s) for s in self.subs.values() if s.get("customer") == customer]

    def set_cancel_at_period_end(self, sub_id, *, idempotency_key):
        self._maybe_fail("cancel_at_period_end")
        self.period_end_cancels = getattr(self, "period_end_cancels", []) + [sub_id]
        if sub_id in self.subs:
            self.subs[sub_id]["cancel_at_period_end"] = True
        return {"id": sub_id, "cancel_at_period_end": True}


# ----------------------------------------------------------------------------- Google Play (R280)
def iso(epoch: int) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.123456789Z")   # Google sends nanoseconds


def play_sub(token="tok_AAAAAAAAAAAA", *, product="videomk_pro", base="monthly", state="SUBSCRIPTION_STATE_ACTIVE", start=1_800_000_000, expiry=1_802_592_000, auto=True, obf=None, order="GPA.3300-0001-0001-00001",
             linked=None, test=False, ack="ACKNOWLEDGEMENT_STATE_PENDING", cancel_ctx=None) -> Dict[str, Any]:
    """A `purchases.subscriptionsv2.get` answer, in the shape Google documents."""
    item: Dict[str, Any] = {"productId": product, "expiryTime": iso(expiry), "offerDetails": {"basePlanId": base}, "latestSuccessfulOrderId": order}
    if auto is not None:
        item["autoRenewingPlan"] = {"autoRenewEnabled": bool(auto)}
    out: Dict[str, Any] = {"kind": "androidpublisher#subscriptionPurchaseV2", "regionCode": "US", "lineItems": [item], "startTime": iso(start), "subscriptionState": state, "latestOrderId": order,
                           "acknowledgementState": ack}
    if obf:
        out["externalAccountIdentifiers"] = {"obfuscatedExternalAccountId": obf}
    if linked:
        out["linkedPurchaseToken"] = linked
    if test:
        out["testPurchase"] = {}
    if cancel_ctx:
        out["canceledStateContext"] = cancel_ctx
    return out


def rtdn(kind: int, token: str, *, product="videomk_pro", mid=None, package="com.videomk.app") -> Dict[str, Any]:
    """The queue message the receiver makes from a Pub/Sub push: {channel, message_id, data}."""
    return {"channel": "google", "message_id": mid or new_id("m"), "data": {"version": "1.0", "packageName": package, "eventTimeMillis": "1800000000000",
                                                                         "subscriptionNotification": {"version": "1.0", "notificationType": kind, "purchaseToken": token, "subscriptionId": product}}}


def voided(token: str, order: str, *, mid=None, product_type=1, package="com.videomk.app") -> Dict[str, Any]:
    return {"channel": "google", "message_id": mid or new_id("m"), "data": {"version": "1.0", "packageName": package, "eventTimeMillis": "1800000000000",
                                                                         "voidedPurchaseNotification": {"purchaseToken": token, "orderId": order, "productType": product_type, "refundType": 1}}}


class FakeGoogle:
    """The surface of common/pay_google.GoogleClient (get_subscription, acknowledge, revoke), no network and no key."""

    def __init__(self) -> None:
        self.subs: Dict[str, Dict[str, Any]] = {}
        self.acked: List[str] = []
        self.revoked: List[str] = []
        self.calls: List[str] = []
        self.fail_ack = False

    def get_subscription(self, token):
        from common.pay_stripe import PayError
        self.calls.append("get")
        if token not in self.subs:
            raise PayError(400, "verification_failed", "plan.pay.verification_failed")
        return dict(self.subs[token])

    def acknowledge(self, product_id, token):
        from common.pay_stripe import PayError
        self.calls.append("ack")
        if self.fail_ack:
            raise PayError(502, "store_unavailable", "plan.pay.store_unavailable")
        self.acked.append(token)
        self.subs[token]["acknowledgementState"] = "ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED"

    def revoke(self, token):
        self.calls.append("revoke")
        self.revoked.append(token)
        self.subs[token]["subscriptionState"] = "SUBSCRIPTION_STATE_EXPIRED"


# ----------------------------------------------------------------------------- Apple (R282)
APPLE_BUNDLE = "com.videomk.app"
APPLE_APP_ID = "6700000001"
APPLE_PRO_M, APPLE_PRO_Y, APPLE_MAX_M, APPLE_MAX_Y = ("com.videomk.app.pro.monthly", "com.videomk.app.pro.yearly", "com.videomk.app.max.monthly", "com.videomk.app.max.yearly")


def apple_tx(*, product=APPLE_PRO_M, otid="1000000000000001", txid=None, token="11111111-aaaa-bbbb-cccc-222222222222", env="Sandbox", purchase=1_800_000_000, original=None, expires=1_802_592_000,
             bundle=APPLE_BUNDLE, kind="Auto-Renewable Subscription", revoked=None, signed=None) -> Dict[str, Any]:
    """A decoded JWSTransactionDecodedPayload (times in milliseconds, as Apple sends them)."""
    out = {"transactionId": txid or otid, "originalTransactionId": otid, "bundleId": bundle, "productId": product, "purchaseDate": purchase * 1000, "originalPurchaseDate": (original or purchase) * 1000,
           "expiresDate": expires * 1000, "quantity": 1, "type": kind, "inAppOwnershipType": "PURCHASED", "signedDate": (signed or purchase + 5) * 1000, "environment": env, "storefront": "USA",
           "transactionReason": "PURCHASE"}
    if token:
        out["appAccountToken"] = token
    if revoked:
        out["revocationDate"] = revoked * 1000
        out["revocationReason"] = 0
    return out


def apple_renewal(*, otid="1000000000000001", product=APPLE_PRO_M, auto=1, grace=None, retry=False, intent=None, next_product=None, env="Sandbox", bundle=APPLE_BUNDLE, signed=1_800_000_010, price_increase=None) -> Dict[str, Any]:
    out: Dict[str, Any] = {"originalTransactionId": otid, "productId": product, "autoRenewProductId": next_product or product, "autoRenewStatus": auto, "environment": env, "signedDate": signed * 1000, "bundleId": bundle}
    if grace:
        out["gracePeriodExpiresDate"] = grace * 1000
    if retry:
        out["isInBillingRetryPeriod"] = True
    if intent:
        out["expirationIntent"] = intent
    if price_increase is not None:
        out["priceIncreaseStatus"] = price_increase
    return out


def apple_note(ntype: str, subtype=None, *, tx=None, renewal=None, uuid=None, env="Sandbox", signed=1_800_000_060) -> Dict[str, Any]:
    """The queue message the receiver makes from a verified V2 notification: {channel, message_id, notification: decoded}."""
    data: Dict[str, Any] = {"environment": env, "bundleId": APPLE_BUNDLE, "appAppleId": APPLE_APP_ID, "bundleVersion": "1"}
    if tx:
        data["transaction"] = tx
    if renewal:
        data["renewal"] = renewal
    mid = uuid or new_id("nu")
    n = {"notificationType": ntype, "notificationUUID": mid, "version": "2.0", "signedDate": signed * 1000, "data": data}
    if subtype:
        n["subtype"] = subtype
    return {"channel": "apple", "message_id": mid, "notification": n}


class FakeApple:
    """The surface of common/pay_apple.AppleClient (status_of, request_test_notification), no network and no key. `subs` is keyed by (environment, originalTransactionId)."""

    def __init__(self) -> None:
        self.subs: Dict[Any, Dict[str, Any]] = {}
        self.calls: List[Any] = []
        self.tests = 0

    def set(self, tx: Dict[str, Any], *, status=1, renewal=None, otid=None) -> None:
        key = (tx["environment"], otid or tx["originalTransactionId"])
        self.subs[key] = {"status": status, "transaction": tx, "renewal": renewal if renewal is not None else apple_renewal(otid=tx["originalTransactionId"], product=tx["productId"], env=tx["environment"])}

    def status_of(self, original_transaction_id, env):
        self.calls.append(("status", env, original_transaction_id))
        got = self.subs.get((env, original_transaction_id))
        return dict(got) if got else None

    def request_test_notification(self, env):
        self.tests += 1
