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
from botocore.exceptions import ClientError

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
                if eng.overdue(sub, now):   # R551: a paying subscription is past its period and the store could not be asked: it KEEPS its plan and credits; this is the alarm
                    pay_metrics.emit("ExpiryCheckUnreachable")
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


SWEEP_AFTER_S = 300   # R551: a live row is looked at once its period has been over this long (a renewal message normally arrives in seconds)


def sweep(stripe_client: Any, google: Any = None, *, now: float = None, apple: Any = None) -> Dict[str, Any]:
    """R551 (docs/NEVER_ZERO_CREDITS_R551.md): the safety net for a late or lost renewal. Every subscription that our rows call live but whose period is over (plus Play purchases that are paid but have no end date yet)
    is re-read from the STORE, at most once per `expiry_recheck_minutes` each, and what the store says is applied: renewed -> the plan is extended (the credits are granted once per month by their own keys), ended
    (expired, revoked, refunded) -> it ends and the unused plan credits go. A store that cannot be asked changes NOTHING (the plan and credits stay) and raises ExpiryCheckUnreachable (alarm). Runs every 30 minutes;
    never loops: one read per candidate per run, behind the hourly limit."""
    now = time.time() if now is None else now
    out = {"candidates": 0, "checked": 0, "renewed": 0, "ended": 0, "unreachable": 0, "limited": 0, "skipped": 0}
    cfg = plans.config()
    if not cfg.get("never_zero_on"):
        return {**out, "off": True}
    cut = int(now) - int(cfg.get("expiry_recheck_minutes") or 60) * 60
    gclient, aclient = google, apple
    for channel in ("web", "google", "apple"):
        rows = _subs(channel)
        if channel == "google" and rows and not cfg["purchases_google_on"]:
            continue
        if channel == "apple" and rows and not cfg["purchases_apple_on"]:
            continue
        for sub in rows:
            late = eng.overdue(sub, now) and now - int(sub["period_end"]) >= SWEEP_AFTER_S
            waiting = sub.get("state") == "pending" and bool(sub.get("pending_reason"))
            if not (late or waiting):
                continue
            out["candidates"] += 1
            try:   # the hourly limit: the attempt is recorded first (an outage is retried in an hour, not in a loop)
                eng.table().update_item(Key={"pk": sub["pk"], "sk": "META"}, UpdateExpression="SET last_recheck_at = :n", ConditionExpression="attribute_exists(pk) AND (attribute_not_exists(last_recheck_at) OR last_recheck_at <= :cut)",
                                        ExpressionAttributeValues={":n": int(now), ":cut": cut})
            except ClientError as e:
                if not eng._cancelled(e):
                    raise
                out["limited"] += 1
                continue
            try:
                if channel == "web":
                    upd = pay_stripe.snapshot(stripe_client, sub["store_sub"], now=now, user_hint=sub["user_id"])
                elif channel == "apple":
                    if callable(aclient) and not hasattr(aclient, "status_of"):
                        aclient = aclient()
                    if aclient is None or not sub.get("original_transaction_id"):
                        out["skipped"] += 1
                        continue
                    upd, _why = pay_apple.snapshot(aclient, sub["original_transaction_id"], sub.get("apple_env") or pay_apple.SANDBOX, now=now, user_hint=sub["user_id"])
                else:
                    if callable(gclient) and not hasattr(gclient, "get_subscription"):
                        gclient = gclient()
                    if gclient is None:
                        out["skipped"] += 1
                        continue
                    upd, _raw, _ = pay_google.snapshot(gclient, sub["purchase_token"], now=now, user_hint=sub["user_id"])
            except Exception:   # noqa: BLE001 - the store could not be asked: KEEP the plan, say so loudly
                logger.exception("PAY_EXPIRY_CHECK_UNREACHABLE channel=%s sub=%s", channel, str(sub["store_sub"])[:12])
                out["unreachable"] += 1
                pay_metrics.emit("ExpiryCheckUnreachable")
                continue
            out["checked"] += 1
            pay_metrics.emit("ExpiryRechecked")
            if upd is None:
                out["skipped"] += 1
                continue
            eng.apply_update(upd, now=now)
            if upd.state in eng.LIVE and upd.period_end is not None and int(upd.period_end) > now and late:
                out["renewed"] += 1
                pay_metrics.emit("LateRenewalApplied")
                pay_metrics.emit("ReconcileMismatch")   # a renewal message did not arrive in time: events may be getting lost
            elif upd.state in ("expired", "refunded", "revoked"):
                out["ended"] += 1
                pay_metrics.emit("ExpiryConfirmed")
    return out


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


class _LazyStripe:
    """R551: the Stripe key is read only when a web subscription is actually read. In production the Stripe secret does not exist yet (web payments are off), and the handler used to fail on `client()` before it looked at any
    subscription: the daily reconcile never ran there. Found while deploying R551 (docs/NEVER_ZERO_CREDITS_R551.md)."""

    def __getattr__(self, name: str) -> Any:
        return getattr(client(), name)


def handler(event: Any = None, context: Any = None) -> Dict[str, Any]:
    if isinstance(event, dict) and event.get("mode") == "expiry_sweep":   # R551: the half-hourly rule
        res = sweep(_LazyStripe(), google_client, apple=apple_client)
        logger.info("PAY_EXPIRY_SWEEP %s", res)
        return res
    out = run(_LazyStripe(), google_client, apple=apple_client)
    logger.info("PAY_RECONCILE %s", out)
    return out
