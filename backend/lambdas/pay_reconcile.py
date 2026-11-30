"""The daily reconcile (R276, docs/PAYMENTS_DESIGN_2026-11-30.md 3.8): for every web subscription that is not ended, plus those that ended in the last 48 hours, re-read Stripe, compare with what we hold,
repair idempotently and count the mismatches (metric ReconcileMismatch: any mismatch raises the alarm). Events are hints; this is the net under them: a webhook that never arrived, a grace period that
ran out without any event, a plan whose entitlement record drifted.

A second live subscription on one account is counted (the engine's DuplicateSubscription metric). With PAY_DUPLICATE_ACTION=refund the later one is cancelled and its last payment refunded in full
(design 3.8); the default is `alert` (a person decides), because money must not move on a first release without a live test.
"""
import logging
import os
import time
from typing import Any, Dict, List

from boto3.dynamodb.conditions import Attr

from common import entitlements, pay_engine as eng, pay_metrics, pay_stripe, plans

logger = logging.getLogger()
RECENT_S = 48 * 3600
_client = None


def client():
    global _client
    if _client is None:
        _client = pay_stripe.StripeClient(str(pay_stripe.load_secrets()["secret_key"]))
    return _client


def _subs() -> List[Dict[str, Any]]:
    out, kw = [], {"FilterExpression": Attr("pk").begins_with("SUB#web#")}
    while True:
        res = eng.table().scan(**kw)
        out += [eng._clean(i) for i in res.get("Items", [])]
        if not res.get("LastEvaluatedKey"):
            return out
        kw["ExclusiveStartKey"] = res["LastEvaluatedKey"]


def _comparable(ent: Any) -> Any:
    return None if not ent else {k: v for k, v in ent.items() if k not in ("updated_at", "log")}


def run(stripe_client: Any, *, now: float = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    checked = mismatches = errors = 0
    users = set()
    for sub in _subs():
        ended_long_ago = sub["state"] in ("expired", "refunded", "revoked") and now - int(sub.get("updated_at") or 0) > RECENT_S
        if ended_long_ago:
            continue
        checked += 1
        try:
            upd = pay_stripe.snapshot(stripe_client, sub["store_sub"], now=now, user_hint=sub["user_id"])
        except Exception:   # noqa: BLE001 - one subscription's failure never stops the rest
            logger.exception("PAY_RECONCILE_READ_FAILED sub=%s", sub["store_sub"])
            errors += 1
            continue
        if upd is None:
            continue
        users.add(sub["user_id"])
        if sub.get("state") in ("refunded", "revoked") and upd.state in ("active", "grace"):
            continue   # a refund sticks to its paid period: apply_update keeps it too
        if (sub["state"], int(sub.get("period_end") or 0), sub["sku"]) != (upd.state, int(upd.period_end or 0), upd.sku):
            mismatches += 1
            pay_metrics.emit("ReconcileMismatch")
            logger.warning("PAY_RECONCILE_MISMATCH sub=%s stored=%s store=%s", sub["store_sub"], sub["state"], upd.state)
            eng.apply_update(upd, now=now)
    for user in users:   # the entitlement record itself: rewritten from the subscriptions, compared before and after
        before = _comparable(entitlements.get(user))
        res = eng.project(user, now=now)
        if _comparable(entitlements.get(user)) != before:
            mismatches += 1
            pay_metrics.emit("ReconcileMismatch")
            logger.warning("PAY_RECONCILE_MISMATCH entitlement user_tag=%s", plans.user_tag(user))
        if res.duplicates and os.environ.get("PAY_DUPLICATE_ACTION") == "refund":
            for pk in res.duplicates:
                _refund_duplicate(stripe_client, pk, now)
    pay_metrics.emit("ReconcileChecked", checked)
    return {"checked": checked, "mismatches": mismatches, "errors": errors}


def _refund_duplicate(stripe_client: Any, pk: str, now: float) -> None:
    sub = eng._get(pk)
    if not sub or sub.get("channel") != "web" or sub.get("state") not in eng.LIVE:
        return
    try:
        if sub.get("last_payment_ref") and sub.get("last_amount_minor"):
            stripe_client.create_refund(payment_intent=sub["last_payment_ref"], amount=int(sub["last_amount_minor"]), metadata={"videomk_duplicate": "1", "user_id": sub["user_id"]}, idempotency_key=f"dup-{sub['store_sub']}")
        stripe_client.cancel_subscription(sub["store_sub"], idempotency_key=f"dup-cancel-{sub['store_sub']}")
        eng.withdraw_done("web", sub["store_sub"], now=now)
        pay_metrics.emit("DuplicateRefunded")
    except Exception:   # noqa: BLE001
        logger.exception("PAY_DUPLICATE_REFUND_FAILED sub=%s", sub["store_sub"])


def handler(event: Any = None, context: Any = None) -> Dict[str, Any]:
    out = run(client())
    logger.info("PAY_RECONCILE %s", out)
    return out
