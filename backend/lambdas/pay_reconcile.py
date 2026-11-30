"""The daily reconcile (R279, docs/PAYMENTS_DESIGN_2026-11-30.md 3.8; Google Play added in R280): for every web subscription that is not ended, plus those that ended in the last 48 hours, re-read Stripe, compare with what we hold,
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

from common import entitlements, pay_apple, pay_engine as eng, pay_google, pay_metrics, pay_stripe, plans

logger = logging.getLogger()
RECENT_S = 48 * 3600
_client = None
_google = None
_apple = None


def apple_client():
    global _apple
    if _apple is None:
        _apple = pay_apple.AppleClient(pay_apple.load_secrets(), pay_apple.make_decoder(pay_apple.load_secrets()))
    return _apple


def client():
    global _client
    if _client is None:
        _client = pay_stripe.StripeClient(str(pay_stripe.load_secrets()["secret_key"]))
    return _client


def google_client():
    global _google
    if _google is None:
        _google = pay_google.GoogleClient(pay_google.load_secrets())
    return _google


def _subs(channel: str = "web") -> List[Dict[str, Any]]:
    out, kw = [], {"FilterExpression": Attr("pk").begins_with(f"SUB#{channel}#")}
    while True:
        res = eng.table().scan(**kw)
        out += [eng._clean(i) for i in res.get("Items", [])]
        if not res.get("LastEvaluatedKey"):
            return out
        kw["ExclusiveStartKey"] = res["LastEvaluatedKey"]


def _comparable(ent: Any) -> Any:
    return None if not ent else {k: v for k, v in ent.items() if k not in ("updated_at", "log")}


def run(stripe_client: Any, google: Any = None, *, now: float = None, apple: Any = None) -> Dict[str, Any]:
    """`google` may be a client, a factory (called only when there is a Play subscription to check, so a stage without Google never reads its secret) or None."""
    now = time.time() if now is None else now
    checked = mismatches = errors = 0
    users = set()
    gclient = google
    aclient = apple
    for channel in ("web", "google", "apple"):
        rows = _subs(channel)
        if channel == "google" and rows and not plans.config()["purchases_google_on"]:
            continue   # the switch is off: Play is not read, nothing is changed
        if channel == "apple" and rows and not plans.config()["purchases_apple_on"]:
            continue   # the switch is off: the App Store is not read, nothing is changed
        for sub in rows:
            ended_long_ago = sub["state"] in ("expired", "refunded", "revoked") and now - int(sub.get("updated_at") or 0) > RECENT_S
            if ended_long_ago:
                continue
            checked += 1
            try:
                if channel == "web":
                    upd = pay_stripe.snapshot(stripe_client, sub["store_sub"], now=now, user_hint=sub["user_id"])
                elif channel == "apple":
                    if callable(aclient) and not hasattr(aclient, "status_of"):
                        aclient = aclient()
                    if aclient is None or not sub.get("original_transaction_id"):
                        continue
                    upd, _why = pay_apple.snapshot(aclient, sub["original_transaction_id"], sub.get("apple_env") or pay_apple.SANDBOX, now=now, user_hint=sub["user_id"])
                else:
                    if callable(gclient) and not hasattr(gclient, "get_subscription"):
                        gclient = gclient()
                    if gclient is None:
                        continue
                    upd, raw, _ = pay_google.snapshot(gclient, sub["purchase_token"], now=now, user_hint=sub["user_id"])
            except Exception:   # noqa: BLE001 - one subscription's failure never stops the rest
                logger.exception("PAY_RECONCILE_READ_FAILED channel=%s sub=%s", channel, str(sub["store_sub"])[:12])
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
                logger.warning("PAY_RECONCILE_MISMATCH channel=%s stored=%s store=%s", channel, sub["state"], upd.state)
                eng.apply_update(upd, now=now)
            if channel == "google":   # the sweep for purchases that were never acknowledged (Google refunds those after three days)
                try:
                    if pay_google.ensure_acknowledged(gclient, sub["purchase_token"], raw, upd):
                        eng.table().update_item(Key={"pk": sub["pk"], "sk": "META"}, UpdateExpression="SET ack = :a", ExpressionAttributeValues={":a": "ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED"})
                except Exception:   # noqa: BLE001
                    logger.exception("PAY_RECONCILE_ACK_FAILED sub=%s", str(sub["store_sub"])[:12])
                    errors += 1
    for user in users:   # the entitlement record itself: rewritten from the subscriptions, compared before and after
        before = _comparable(entitlements.get(user))
        res = eng.project(user, now=now)
        if _comparable(entitlements.get(user)) != before:
            mismatches += 1
            pay_metrics.emit("ReconcileMismatch")
            logger.warning("PAY_RECONCILE_MISMATCH entitlement user_tag=%s", plans.user_tag(user))
        if res.duplicates and os.environ.get("PAY_DUPLICATE_ACTION") == "refund":
            for pk in res.duplicates:
                _refund_duplicate(stripe_client, pk, now, gclient)
    pay_metrics.emit("ReconcileChecked", checked)
    return {"checked": checked, "mismatches": mismatches, "errors": errors}


def _refund_duplicate(stripe_client: Any, pk: str, now: float, google: Any = None) -> None:
    sub = eng._get(pk)
    if not sub or sub.get("channel") not in ("web", "google") or sub.get("state") not in eng.LIVE:
        return
    if sub["channel"] == "google":   # Play: revoke with a full refund, then the plan ends without a strike (design 3.8)
        try:
            g = google() if callable(google) and not hasattr(google, "revoke") else google
            if g is None:
                return
            g.revoke(sub["purchase_token"])
            eng.withdraw_done("google", sub["store_sub"], now=now)
            pay_metrics.emit("DuplicateRefunded")
        except Exception:   # noqa: BLE001
            logger.exception("PAY_DUPLICATE_REFUND_FAILED channel=google sub=%s", str(sub["store_sub"])[:12])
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
    out = run(client(), google_client, apple=apple_client)
    logger.info("PAY_RECONCILE %s", out)
    return out
