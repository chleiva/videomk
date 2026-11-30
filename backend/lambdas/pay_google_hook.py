"""The Google Play real-time developer notifications receiver (R280, docs/PAYMENTS_DESIGN_2026-11-30.md 3.5): a Pub/Sub PUSH to POST /purchases/webhooks/google. Public route, the push's OIDC token IS the credential.

Checks, in this order, and FAILS CLOSED (nothing is queued unless every check passed):
  1. the secret (`videomk/<stage>/pay/google`: push_audience, push_email, package_name) is readable, else 500 (Pub/Sub retries);
  2. `Authorization: Bearer <JWT>`: RS256 signed by Google, issuer Google, audience = push_audience, `email` = push_email and verified, not expired (common/pay_google.verify_push_token), else 401;
  3. the envelope is a Pub/Sub push with a base64 JSON `message.data` and a `messageId`; an authentic but unreadable message is acknowledged and dropped (200, counted): retrying it forever helps nobody;
  4. another app's package name is acknowledged and dropped.
Then the notification goes on the FIFO queue (group = the purchase token, dedup = messageId) and the answer is 200 at once. The content is never trusted: the worker re-reads the subscription from Google.
This function can only read its secret and send to the queue.
"""
import base64
import json
import logging
import os
from typing import Any, Dict

from common import pay_google, pay_metrics

logger = logging.getLogger()
_sqs = None
G = {"channel": "google"}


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
        secrets = pay_google.load_secrets()
    except Exception:   # noqa: BLE001 - nothing is acknowledged that was not checked: Pub/Sub will retry
        logger.exception("PAY_GOOGLE_SECRET_UNREADABLE")
        pay_metrics.emit("WebhookError", dims=G)
        return _resp(500, {"code": "unavailable"})
    try:
        pay_google.verify_push_token(headers.get("authorization", ""), audience=str(secrets.get("push_audience") or ""), email=str(secrets.get("push_email") or ""))
    except pay_google.PushAuthError as e:
        pay_metrics.emit("WebhookRejected", dims=G)
        logger.warning("PAY_GOOGLE_PUSH_REJECTED reason=%s", e.code)
        return _resp(401, {"code": "unauthorized"})
    try:
        envelope = json.loads(_raw(event).decode("utf-8"))
        message = envelope["message"]
        message_id = str(message["messageId"])[:128]
        data = json.loads(base64.b64decode(message["data"]).decode("utf-8"))
        if not isinstance(data, dict) or not message_id:
            raise ValueError("shape")
    except Exception:   # noqa: BLE001
        pay_metrics.emit("WebhookMalformed", dims=G)
        logger.warning("PAY_GOOGLE_PUSH_MALFORMED")
        return _resp(200, {"received": True, "ignored": "malformed"})
    if data.get("packageName") and data["packageName"] != pay_google.package_name(secrets):
        pay_metrics.emit("GoogleOtherPackage")
        return _resp(200, {"received": True, "ignored": "other_package"})
    try:
        sqs().send_message(QueueUrl=os.environ["EVENT_QUEUE_URL"], MessageBody=json.dumps({"channel": "google", "message_id": message_id, "data": data}, separators=(",", ":")),
                           MessageGroupId=pay_google.group_of(data, message_id), MessageDeduplicationId="g-" + message_id)
    except Exception:   # noqa: BLE001
        logger.exception("PAY_GOOGLE_ENQUEUE_FAILED")
        pay_metrics.emit("WebhookError", dims=G)
        return _resp(500, {"code": "unavailable"})
    pay_metrics.emit("WebhookReceived", dims=G)
    return _resp(200, {"received": True})
