"""The pay stack's worker (R276): the only function that turns a verified Stripe event into entitlement and credit changes (docs/PAYMENTS_DESIGN_2026-11-30.md 3.1).

Triggered by the FIFO queue the webhook receiver fills (one message = one verified event; the group is the Stripe customer, so one account's events are handled one at a time and in order of arrival).
Each event id is processed once (pay_engine.begin_event); a failure raises, so SQS retries it and, after five tries, the dead-letter queue keeps it and an alarm fires. The Stripe secret key is read at
run time from Secrets Manager by name.
"""
import json
import logging
import time
from typing import Any, Dict

from common import pay_engine, pay_metrics, pay_stripe

logger = logging.getLogger()
_client = None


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


def handler(sqs_event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    done = 0
    for rec in (sqs_event or {}).get("Records", []):
        event = json.loads(rec["body"])
        process_event(event, client())
        done += 1
    return {"processed": done}
