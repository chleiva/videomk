"""The App Store Server Notifications V2 receiver (R281, docs/PAYMENTS_DESIGN_2026-11-30.md 3.4): POST /purchases/webhooks/apple, body {"signedPayload": "<JWS>"}. Public route, Apple's signature IS the credential.

Checks, in this order, and FAILS CLOSED (nothing is queued unless every check passed):
  1. the secret (`videomk/<stage>/pay/apple`: bundle_id, app_apple_id) is readable, else 500 (Apple retries);
  2. the body is JSON with a `signedPayload`, else 400;
  3. the JWS chain and ES256 signature verify against Apple Root CA G3 (common/pay_apple_jws.py), else 401; so do the signed transaction and renewal info inside it;
  4. our bundle id, this stage's environment (Sandbox on QA, Production on prod, never the other) and, for Production, our app Apple id: a notification that is signed by Apple but is not ours is acknowledged
     and dropped (200, counted) so Apple does not retry it.
Then it goes on the FIFO queue (group = the subscription, dedup = notificationUUID) and the answer is 200 at once. The content is never trusted for state: the worker reads the subscription again from Apple.
This function can only read its secret and send to the queue. Sandbox notifications are sent once and never retried: a 5xx here loses them, so the queue send is the only thing that may fail.
"""
import base64
import json
import logging
import os
from typing import Any, Dict

from common import pay_apple, pay_metrics

logger = logging.getLogger()
_sqs = None
_decoder = None
A = {"channel": "apple"}


def sqs():
    global _sqs
    if _sqs is None:
        import boto3
        _sqs = boto3.client("sqs")
    return _sqs


def decoder(secrets: Dict[str, Any]):
    global _decoder
    if _decoder is None:
        _decoder = pay_apple.make_decoder(secrets)
    return _decoder


def _resp(status: int, body: Dict[str, Any]) -> Dict[str, Any]:
    return {"statusCode": status, "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"}, "isBase64Encoded": False, "body": json.dumps(body)}


def _raw(event: Dict[str, Any]) -> bytes:
    body = event.get("body") or ""
    return base64.b64decode(body) if event.get("isBase64Encoded") else body.encode("utf-8")


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    try:
        secrets = pay_apple.load_secrets()
        dec = decoder(secrets)
    except Exception:   # noqa: BLE001 - nothing is acknowledged that was not checked: Apple will retry (production)
        logger.exception("PAY_APPLE_SECRET_UNREADABLE")
        pay_metrics.emit("WebhookError", dims=A)
        return _resp(500, {"code": "unavailable"})
    try:
        body = json.loads(_raw(event).decode("utf-8"))
        signed = body["signedPayload"]
        if not isinstance(signed, str):
            raise ValueError("shape")
    except Exception:   # noqa: BLE001
        pay_metrics.emit("WebhookMalformed", dims=A)
        return _resp(400, {"code": "bad_request"})
    try:
        n = dec.notification(signed)
    except pay_apple.Rejected as e:
        if e.ignorable:
            return _resp(200, {"received": True, "ignored": e.code})
        pay_metrics.emit("WebhookRejected", dims=A)
        logger.warning("PAY_APPLE_NOTIFICATION_REJECTED reason=%s", e.code)
        return _resp(401, {"code": "unauthorized"})
    message_id = str(n["notificationUUID"])[:128]
    try:
        sqs().send_message(QueueUrl=os.environ["EVENT_QUEUE_URL"], MessageBody=json.dumps({"channel": "apple", "message_id": message_id, "notification": n}, separators=(",", ":")),
                           MessageGroupId=pay_apple.group_of(n, message_id), MessageDeduplicationId="a-" + message_id)
    except Exception:   # noqa: BLE001
        logger.exception("PAY_APPLE_ENQUEUE_FAILED")
        pay_metrics.emit("WebhookError", dims=A)
        return _resp(500, {"code": "unavailable"})
    pay_metrics.emit("WebhookReceived", dims=A)
    return _resp(200, {"received": True})
