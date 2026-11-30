"""The pay stack's worker (R279): the only function that turns a verified Stripe event into entitlement and credit changes (docs/PAYMENTS_DESIGN_2026-11-30.md 3.1).

Triggered by the FIFO queue the webhook receiver fills (one message = one verified event; the group is the Stripe customer, so one account's events are handled one at a time and in order of arrival).
Each event id is processed once (pay_engine.begin_event); a failure raises, so SQS retries it and, after five tries, the dead-letter queue keeps it and an alarm fires. The Stripe secret key is read at
run time from Secrets Manager by name.
"""
import json
import logging
import time
from typing import Any, Dict

from common import pay_apple, pay_engine, pay_google, pay_metrics, pay_stripe, plans

logger = logging.getLogger()
_client = None
_google = None
_apple = None


def apple_client():
    global _apple
    if _apple is None:
        _apple = pay_apple.AppleClient(pay_apple.load_secrets(), pay_apple.make_decoder(pay_apple.load_secrets()))
    return _apple


def google_client():
    global _google
    if _google is None:
        _google = pay_google.GoogleClient(pay_google.load_secrets())
    return _google


def client():
    global _client
    if _client is None:
        _client = pay_stripe.StripeClient(str(pay_stripe.load_secrets()["secret_key"]))
    return _client


def process_event(event: Dict[str, Any], stripe_client: Any, *, now: float = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    eid = str(event["id"])
    state = pay_engine.begin_event("web", eid, now=now)
    if state == "done":
        pay_metrics.emit("EventDuplicate", dims={"channel": "web"})
        return {"status": "duplicate"}
    try:
        res = pay_stripe.handle_event(event, stripe_client, now=now)
    except Exception:
        pay_engine.finish_event("web", eid, ok=False, now=now, note="failed")
        pay_metrics.emit("EventFailed", dims={"channel": "web"})
        logger.exception("PAY_EVENT_FAILED type=%s id=%s", event.get("type"), eid)
        raise
    pay_engine.finish_event("web", eid, ok=True, now=now, note=str(res.get("reason") or "")[:100])
    pay_metrics.emit("EventProcessed", dims={"channel": "web"})
    return {"status": "processed", **res}


def process_google(msg: Dict[str, Any], google: Any, secrets: Dict[str, Any], *, now: float = None) -> Dict[str, Any]:
    """One Play notification (the receiver authenticated it): once per Pub/Sub message id, then the subscription is read again from Google and applied. With the switch off nothing is applied and the
    message is dropped (Google is the truth and the reconcile and the client re-read it later)."""
    now = time.time() if now is None else now
    if not plans.config()["purchases_google_on"]:
        pay_metrics.emit("GoogleOffDropped")
        return {"status": "dropped_switch_off"}
    mid = str(msg["message_id"])
    if pay_engine.begin_event("google", mid, now=now) == "done":
        pay_metrics.emit("EventDuplicate", dims={"channel": "google"})
        return {"status": "duplicate"}
    try:
        res = pay_google.handle_message(msg, google, secrets, now=now)
    except Exception:
        pay_engine.finish_event("google", mid, ok=False, now=now, note="failed")
        pay_metrics.emit("EventFailed", dims={"channel": "google"})
        logger.exception("PAY_GOOGLE_EVENT_FAILED id=%s", mid)   # never the message: it holds a purchase token
        raise
    pay_engine.finish_event("google", mid, ok=True, now=now, note=str(res.get("reason") or res.get("type") or "")[:100])
    pay_metrics.emit("EventProcessed", dims={"channel": "google"})
    return {"status": "processed", **res}


def process_apple(msg: Dict[str, Any], apple: Any, secrets: Dict[str, Any], *, now: float = None) -> Dict[str, Any]:
    """One App Store notification (the receiver verified its signature, bundle and environment): once per notificationUUID, then the subscription is read again from Apple and applied. With the switch off
    nothing is applied and the message is dropped (Apple is the truth; the app's verify and the reconcile read it later)."""
    now = time.time() if now is None else now
    if not plans.config()["purchases_apple_on"]:
        pay_metrics.emit("AppleOffDropped")
        return {"status": "dropped_switch_off"}
    mid = str(msg["message_id"])
    if pay_engine.begin_event("apple", mid, now=now) == "done":
        pay_metrics.emit("EventDuplicate", dims={"channel": "apple"})
        return {"status": "duplicate"}
    try:
        res = pay_apple.handle_message(msg, apple, secrets, now=now)
    except Exception:
        pay_engine.finish_event("apple", mid, ok=False, now=now, note="failed")
        pay_metrics.emit("EventFailed", dims={"channel": "apple"})
        logger.exception("PAY_APPLE_EVENT_FAILED id=%s", mid)   # never the message: it names the account and the purchase
        raise
    pay_engine.finish_event("apple", mid, ok=True, now=now, note=str(res.get("reason") or res.get("type") or "")[:100])
    pay_metrics.emit("EventProcessed", dims={"channel": "apple"})
    return {"status": "processed", **res}


def handler(sqs_event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    done = 0
    for rec in (sqs_event or {}).get("Records", []):
        event = json.loads(rec["body"])
        if event.get("channel") == "apple":
            process_apple(event, apple_client(), pay_apple.load_secrets())
        elif event.get("channel") == "google":
            process_google(event, google_client(), pay_google.load_secrets())
        else:
            process_event(event, client())
        done += 1
    return {"processed": done}
