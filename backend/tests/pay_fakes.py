"""A fake Stripe (R276): the same surface as common/pay_stripe.StripeClient, objects written by hand in the shapes Stripe documents. No network, no key."""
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
