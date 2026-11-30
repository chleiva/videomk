"""The Stripe webhook receiver (R279, docs/PAYMENTS_DESIGN_2026-11-30.md 3.6): public, the signature IS the credential.

POST /purchases/webhooks/stripe. Checks the Stripe-Signature on the RAW body (HMAC-SHA256 over `t.payload`, 5 minute window, a secret that is being rotated may have two), then puts the verified event on the
FIFO queue and answers 200 at once. It writes nothing else: its role can only read the Stripe secret and send to the queue. A bad or stale signature is a 400 and a metric; nothing is queued.
Test and live events never mix: each stage has its own endpoint secret, and an event of the wrong mode is acknowledged and dropped (EXPECT_LIVEMODE).
"""
import base64
import json
import logging
import os
from typing import Any, Dict

from common import pay_metrics, pay_stripe

logger = logging.getLogger()
_sqs = None


def sqs():
    global _sqs
    if _sqs is None:
        import boto3
        _sqs = boto3.client("sqs")
    return _sqs


def _resp(status: int, body: Dict[str, Any]) -> Dict[str, Any]:
    return {"statusCode": status, "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"}, "isBase64Encoded": False, "body": json.dumps(body)}


def _raw(event: Dict[str, Any]) -> bytes:
    body = event.get("body") or ""
    return base64.b64decode(body) if event.get("isBase64Encoded") else body.encode("utf-8")


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    headers = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
    try:
        secrets = pay_stripe.load_secrets()
        keys = [secrets.get("webhook_secret"), secrets.get("webhook_secret_previous")]
    except Exception:   # noqa: BLE001 - nothing is acknowledged that was not checked: Stripe will retry
        logger.exception("PAY_WEBHOOK_SECRET_UNREADABLE")
        pay_metrics.emit("WebhookError")
        return _resp(500, {"code": "unavailable"})
    try:
        ev = pay_stripe.verify_signature(_raw(event), headers.get("stripe-signature", ""), [str(k) for k in keys if k])
    except pay_stripe.SignatureError as e:
        pay_metrics.emit("WebhookRejected", dims={"channel": "web"})
        logger.warning("PAY_WEBHOOK_REJECTED reason=%s", e.code)
        return _resp(400, {"code": e.code})
    expect = os.environ.get("EXPECT_LIVEMODE")
    if expect in ("0", "1") and bool(ev.get("livemode")) != (expect == "1"):
        pay_metrics.emit("WebhookWrongMode", dims={"channel": "web"})
        return _resp(200, {"received": True, "ignored": "wrong_mode"})
    obj = (ev.get("data") or {}).get("object") or {}
    cust = obj.get("customer")
    group = str(cust.get("id") if isinstance(cust, dict) else cust or obj.get("id") or ev["id"])[:128]   # one account's events are handled one at a time
    try:
        sqs().send_message(QueueUrl=os.environ["EVENT_QUEUE_URL"], MessageBody=json.dumps(ev, separators=(",", ":")), MessageGroupId=group, MessageDeduplicationId=str(ev["id"])[:128])
    except Exception:   # noqa: BLE001
        logger.exception("PAY_WEBHOOK_ENQUEUE_FAILED")
        pay_metrics.emit("WebhookError")
        return _resp(500, {"code": "unavailable"})
    pay_metrics.emit("WebhookReceived", dims={"channel": "web"})
    return _resp(200, {"received": True})
