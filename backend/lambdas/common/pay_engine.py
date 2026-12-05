"""The entitlement engine (R279, docs/PAYMENTS_DESIGN_2026-11-30.md section 3): verified store facts in, plan state and credits out. Channel-neutral: the web (Stripe) adapter is
common/pay_stripe.py; Google Play (slice 2) and Apple (slice 3) build the same `SubUpdate` and call the same functions.

What it does, in one place:
  apply_update(SubUpdate)     upsert the per-store subscription row (PaySubscription), pick the PRIMARY subscription of the account, write the single entitlement record
                              (entitlements.set_plan / set_state) and release the plan credits (wallet.ensure_plan_grants: idempotent by its own PLAN# markers)
  apply_pack(...)             a bought pack: wallet.grant_paid once per `<channel>#<order id>`
  refund_pack / dispute_pack  claw-back of bought credits (wallet.claw_back_paid, once per refund or dispute id, floored at zero), shortfall and strike recorded
  refund_plan / dispute_plan  a refunded or disputed plan goes to `refunded`, the unused plan credits are removed (wallet.revoke_plan_credits)
  reverse_*                   Apple REFUND_REVERSED and a won Stripe dispute give back what was removed
  begin_event / finish_event  every store event id is processed once (the grants have their own keys too, so a retry after a crash is safe)
  withdraw_quote / withdraw   the 14-day refund of unused credits (web)

Nothing here trusts a client: every input comes from an adapter that has read it from the store. All money is integer minor units.

Table (PAY_TABLE, single table, keys pk and sk; GSI `by_user` = gsi_user + gsi_sk):
  SUB#<channel>#<store sub id> / META   one subscription of one store
  ORD#<channel>#<order id>     / META   one bought pack
  EVT#<channel>#<event id>     / META   an event seen (status received|done|failed; ttl 90 days)
  LINK#USER#<user> / META (customer id) and LINK#CUS#<customer id> / META (user)
  USR#<user> / META                     strikes and review or pause flags
  STRIKE#<ref> / META                   once-only marker of a strike
"""
import logging
import os
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from common import entitlements, pay_catalog, pay_metrics, plans, wallet

logger = logging.getLogger()

CHANNELS = ("web", "google", "apple")
STATES = ("active", "grace", "hold", "expired", "refunded", "revoked", "pending")
LIVE = ("active", "grace")
WITHDRAW_DAYS = 14
EVENT_TTL_DAYS = 90
_ddb = None


def set_resource(resource: Any) -> None:   # tests
    global _ddb
    _ddb = resource


def table():
    global _ddb
    if _ddb is None:
        _ddb = boto3.resource("dynamodb")
    return _ddb.Table(os.environ["PAY_TABLE"])


def _n(v: Any) -> Optional[int]:
    return None if v is None else int(v)


def _clean(item: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if item is None:
        return None
    return {k: (int(v) if isinstance(v, Decimal) and v == v.to_integral_value() else (float(v) if isinstance(v, Decimal) else v)) for k, v in item.items()}


def _cancelled(e: ClientError) -> bool:
    return e.response.get("Error", {}).get("Code") in ("ConditionalCheckFailedException", "TransactionCanceledException")


def _get(pk: str, sk: str = "META") -> Optional[Dict[str, Any]]:
    return _clean(table().get_item(Key={"pk": pk, "sk": sk}, ConsistentRead=True).get("Item"))


def sub_key(channel: str, store_sub: str) -> str:
    return f"SUB#{channel}#{store_sub}"


def order_key(channel: str, order_id: str) -> str:
    return f"ORD#{channel}#{order_id}"


# ----------------------------------------------------------------------------- the normal form
@dataclass
class SubUpdate:
    """One store subscription as the store says it is NOW (the adapter has re-read it). `snapshot_at` is when the store's answer is from (seconds): an older snapshot never overwrites a newer one."""
    channel: str
    store_sub: str
    user: str
    sku: str                                  # catalogue id, e.g. pro_monthly
    state: str                                # one of STATES
    period_start: int
    period_end: Optional[int]
    snapshot_at: int
    renews: bool = False
    grace_until: Optional[int] = None
    orig_start: Optional[int] = None          # when the subscription began (the anchor of a new one)
    change_at: Optional[int] = None           # when a plan change took effect (the anchor of an upgrade)
    env: str = "prod"                         # prod | sandbox | test
    customer: Optional[str] = None
    last_order: Optional[str] = None          # the invoice or order that paid the current period
    last_payment_ref: Optional[str] = None    # what a refund is made against (Stripe: the payment intent)
    last_amount_minor: Optional[int] = None
    currency: Optional[str] = None
    paid_at: Optional[int] = None
    consent: Optional[Dict[str, Any]] = None
    replaces: Optional[str] = None            # store_sub id of the subscription this one replaced (Google: linkedPurchaseToken of an upgrade, downgrade or resubscribe): the anchor rules look at it, and it ends at once
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Applied:
    stale: bool = False
    user: str = ""
    primary: Optional[str] = None             # sub key of the primary subscription
    duplicates: List[str] = field(default_factory=list)
    entitlement: Optional[Dict[str, Any]] = None
    sub: Optional[Dict[str, Any]] = None


# ----------------------------------------------------------------------------- events: once per store event id
def begin_event(channel: str, event_id: str, *, now: Optional[float] = None) -> str:
    """'new' (first time: go), 'retry' (seen but not finished: go again, the grants are idempotent) or 'done' (finished before: do nothing)."""
    now = int(time.time() if now is None else now)
    try:
        table().put_item(Item={"pk": f"EVT#{channel}#{event_id}", "sk": "META", "status": "received", "at": now, "ttl": now + EVENT_TTL_DAYS * 86400}, ConditionExpression="attribute_not_exists(pk)")
        return "new"
    except ClientError as e:
        if not _cancelled(e):
            raise
    row = _get(f"EVT#{channel}#{event_id}") or {}
    return "done" if row.get("status") == "done" else "retry"


def finish_event(channel: str, event_id: str, *, ok: bool = True, now: Optional[float] = None, note: str = "") -> None:
    now = int(time.time() if now is None else now)
    table().update_item(Key={"pk": f"EVT#{channel}#{event_id}", "sk": "META"}, UpdateExpression="SET #s = :s, done_at = :n, note = :note, #t = :t",
                        ExpressionAttributeNames={"#s": "status", "#t": "ttl"}, ExpressionAttributeValues={":s": "done" if ok else "failed", ":n": now, ":note": note[:200], ":t": now + EVENT_TTL_DAYS * 86400})


# ----------------------------------------------------------------------------- links (account <-> store customer)
def link_customer(user: str, customer: str) -> None:
    for pk, val in ((f"LINK#USER#{user}", {"customer": customer}), (f"LINK#CUS#{customer}", {"user_id": user})):
        table().put_item(Item={"pk": pk, "sk": "META", **val})


def account_deleted(user: str) -> bool:
    """R554: the deletion worker leaves `DEL#<account>` (14 days) before it cancels the web subscription: late provider events of that account must not recreate rows."""
    return bool(user and _get(f"DEL#{user}"))


def customer_of(user: str) -> Optional[str]:
    return (_get(f"LINK#USER#{user}") or {}).get("customer")


def user_of_customer(customer: str) -> Optional[str]:
    return (_get(f"LINK#CUS#{customer}") or {}).get("user_id")


def remember_payment(payment_ref: str, channel: str, store_sub: str, order: Optional[str], amount_minor: Optional[int], user: str) -> None:
    """The way back from a charge to its subscription (a refund or a dispute names the payment, not the subscription). Once per payment."""
    try:
        table().put_item(Item={"pk": f"PAYREF#{channel}#{payment_ref}", "sk": "META", "channel": channel, "store_sub": store_sub, "order": order, "amount_minor": amount_minor, "user_id": user},
                         ConditionExpression="attribute_not_exists(pk)")
    except ClientError as e:
        if not _cancelled(e):
            raise


def recall_payment(payment_ref: str, channel: str = "web") -> Optional[Dict[str, Any]]:
    return _get(f"PAYREF#{channel}#{payment_ref}")


def record_checkout(session_id: str, user: str, sku_id: str, consent: Dict[str, Any], *, locale: str, country: Optional[str], now: float) -> None:
    """The proof of consent (design 5.3): who, which product, when, which text version, which boxes, which country. Kept with the checkout (it is also in the Checkout metadata)."""
    table().put_item(Item={"pk": f"CHK#{session_id}", "sk": "META", "user_id": user, "sku": sku_id, "at": int(now), "consent_version": consent["version"], "boxes": consent["boxes"], "locale": locale,
                           **({"country": country[:2]} if country else {})})


def rate_ok(user: str, what: str, limit: int, *, now: Optional[float] = None) -> bool:
    """At most `limit` of `what` per account and hour (a DynamoDB counter that expires by itself)."""
    now = int(time.time() if now is None else now)
    res = table().update_item(Key={"pk": f"RL#{user}#{what}#{now // 3600}", "sk": "META"}, UpdateExpression="ADD n :one SET #t = :t", ExpressionAttributeNames={"#t": "ttl"},
                              ExpressionAttributeValues={":one": 1, ":t": now + 7200}, ReturnValues="UPDATED_NEW")
    return int(res["Attributes"]["n"]) <= limit


def mark_withdraw(channel: str, order_id: str) -> None:
    table().update_item(Key={"pk": order_key(channel, order_id), "sk": "META"}, UpdateExpression="SET withdraw_ref = :t", ConditionExpression="attribute_exists(pk)", ExpressionAttributeValues={":t": True})


# ----------------------------------------------------------------------------- subscriptions
def subs_of(user: str) -> List[Dict[str, Any]]:
    out, kw = [], {"IndexName": "by_user", "KeyConditionExpression": Key("gsi_user").eq(user) & Key("gsi_sk").begins_with("SUB#"), "ConsistentRead": False}
    while True:
        res = table().query(**{k: v for k, v in kw.items() if k != "ConsistentRead"})
        out += [_clean(i) for i in res.get("Items", [])]
        if not res.get("LastEvaluatedKey"):
            return out
        kw["ExclusiveStartKey"] = res["LastEvaluatedKey"]


def get_sub(channel: str, store_sub: str) -> Optional[Dict[str, Any]]:
    return _get(sub_key(channel, store_sub))


def _anchor_for(old: Optional[Dict[str, Any]], upd: SubUpdate) -> int:
    """Docs 3.3 anchor rules. New subscription: the store's original start. Renewal and resubscribe of the same store subscription: keep it (no credit farming by cancelling and buying again). Upgrade:
    a new anchor at the change date (the new plan's first part arrives at once; the old plan's unused credits keep their own end date). Downgrade: keep it until the renewal that applies it, then the new plan starts a new anchor."""
    if not old:
        return int(upd.orig_start or upd.period_start)
    if old.get("sku") == upd.sku:
        return int(old["anchor"])
    new_row, old_row = pay_catalog.sku(upd.sku), pay_catalog.sku(old["sku"])
    if new_row and old_row and pay_catalog.rank(new_row) > pay_catalog.rank(old_row):
        return int(upd.change_at or upd.snapshot_at)
    return int(upd.period_start)


def _first_bundle_pct(upd: SubUpdate, prior: Optional[Dict[str, Any]]) -> Optional[int]:
    """R548: an upgrade inside a paid month (a row that moves to a HIGHER plan, or a linked token that replaces a lower or unknown one) gets the first bundle of the new plan only in proportion to the part of the
    billing period that is left, the share the store charges (Play CHARGE_PRORATED_PRICE, Apple and Stripe proration). 100 at a renewal-time change. None: not an upgrade (a renewal, a downgrade, a new purchase)."""
    new_row = pay_catalog.sku(upd.sku)
    if prior is None:
        if not upd.replaces:
            return None
    else:
        old_row = pay_catalog.sku(prior["sku"])
        if prior["sku"] == upd.sku or not (old_row and new_row and pay_catalog.rank(new_row) > pay_catalog.rank(old_row)):
            return None
    if upd.period_end is None:
        return None
    length = int(upd.period_end) - int(upd.period_start)
    if length <= 0:
        return None
    left = int(upd.period_end) - int(upd.change_at or upd.snapshot_at)
    return max(0, min(100, (left * 100) // length))


def apply_update(upd: SubUpdate, *, now: Optional[float] = None) -> Applied:
    """Idempotent: the same snapshot twice, or an older one after a newer one, changes nothing. Returns what applies to the account afterwards."""
    now = time.time() if now is None else now
    if upd.channel not in CHANNELS or upd.state not in STATES:
        raise ValueError("unknown channel or state")
    if not upd.user:
        raise ValueError("a subscription needs its account")
    row_sku = pay_catalog.sku(upd.sku)
    if not row_sku or row_sku["kind"] != "plan":
        raise ValueError(f"unknown plan product {upd.sku}")
    key = sub_key(upd.channel, upd.store_sub)
    old = _get(key)
    if old and upd.snapshot_at < int(old.get("snapshot_at") or 0):
        return Applied(stale=True, user=upd.user, sub=old)
    predecessor = _get(sub_key(upd.channel, upd.replaces)) if upd.replaces and upd.replaces != upd.store_sub else None
    state = upd.state
    if old and old.get("state") in ("refunded", "revoked") and state in ("active", "grace", "hold") and (
            upd.last_order is None or upd.last_order == old.get("refunded_order") or int(upd.period_end or 0) <= int(old.get("period_end") or 0)):
        state = old["state"]   # a refund sticks to its own paid period: a store that still says "active" for it does not undo it (a real new payment does)
    anchor = _anchor_for(old or predecessor, upd)
    item: Dict[str, Any] = {
        "pk": key, "sk": "META", "gsi_user": upd.user, "gsi_sk": key, "user_id": upd.user, "channel": upd.channel, "store_sub": upd.store_sub, "sku": upd.sku, "plan": row_sku["plan"], "interval": row_sku["interval"],
        "state": state, "period_start": int(upd.period_start), "renews": bool(upd.renews), "anchor": anchor, "env": upd.env, "snapshot_at": int(upd.snapshot_at), "updated_at": int(now),
        "first_paid_at": int((old or {}).get("first_paid_at") or upd.paid_at or upd.period_start), "created_at": int((old or {}).get("created_at") or now),
    }
    if upd.period_end is not None:
        item["period_end"] = int(upd.period_end)
    for k, v in (("grace_until", upd.grace_until), ("customer", upd.customer or (old or {}).get("customer")), ("last_order", upd.last_order), ("last_payment_ref", upd.last_payment_ref),
                 ("last_amount_minor", upd.last_amount_minor), ("currency", upd.currency), ("consent", upd.consent or (old or {}).get("consent"))):
        if v is not None:
            item[k] = v
    for k in ("refunded_order", "withdrawn_at", "refunded_minor", "last_recheck_at"):   # kept across snapshots (R551: last_recheck_at is the sweep's once-per-hour limit)
        if (old or {}).get(k) is not None:
            item[k] = old[k]
    cfg = plans.config()   # R548: decided once, when this subscription is first seen or changes to a higher plan (docs/PLAN_CHANGE_ABUSE_R548.md)
    for k in ("first_pct", "first_cycle"):   # kept for the life of the subscription (the entitlement carries them to the wallet)
        if (old or {}).get(k) is not None:
            item[k] = old[k]
    if cfg.get("plan_abuse_guard_on"):
        pct = _first_bundle_pct(upd, old if old else predecessor)
        if pct is not None:
            item["first_pct"] = pct
    if old is None and not upd.replaces and cfg.get("plan_first_cycle_weekly"):   # a NEW purchase (no linked token): its first month is released in weekly parts
        item["first_cycle"] = True
    if upd.paid_at:
        item["last_paid_at"] = int(upd.paid_at)
    elif (old or {}).get("last_paid_at"):
        item["last_paid_at"] = old["last_paid_at"]
    item.update(upd.extra or {})
    table().put_item(Item=item)
    if predecessor and predecessor.get("state") in LIVE + ("pending", "hold"):   # replaced: it ends now, so a change of plan is never reported as two live subscriptions
        table().update_item(Key={"pk": predecessor["pk"], "sk": "META"}, UpdateExpression="SET #s = :s, renews = :f, period_end = :e, replaced_by = :r, updated_at = :n",
                            ExpressionAttributeNames={"#s": "state"}, ExpressionAttributeValues={":s": "expired", ":f": False, ":e": min(int(predecessor.get("period_end") or now), int(upd.change_at or upd.snapshot_at)), ":r": key, ":n": int(now)})
    out = project(upd.user, now=now, fresh=[item])   # R551: the row just written (the index is eventually consistent: it may not list it yet)
    out.sub = item
    return out


def _live(sub: Dict[str, Any], now: float) -> bool:
    if sub.get("state") not in LIVE:
        return False
    if entitlements.never_zero():   # R551: our clock never ends a store subscription: a row that the store last called active or grace stays live until a store answer says otherwise (the sweep asks)
        return True
    end, grace = sub.get("period_end"), sub.get("grace_until")
    return end is None or now < int(end) or (sub.get("state") == "grace" and grace is not None and now < int(grace))


def overdue(sub: Dict[str, Any], now: float) -> bool:
    """R551: a row that says live but whose period (and grace) is over by our clock: the store has not told us what happened (late renewal, lost message, outage). The sweep re-reads exactly these."""
    if sub.get("state") not in LIVE or sub.get("period_end") is None:
        return False
    end, grace = int(sub["period_end"]), sub.get("grace_until")
    return now >= end and not (sub.get("state") == "grace" and grace is not None and now < int(grace))


PENDING_KEEP_S = 24 * 3600   # R551: how long a purchase that Play calls paid but has not given an end date to yet may stand in for the plan it replaced


def _pending_protects(sub: Dict[str, Any], now: float) -> bool:
    return sub.get("state") == "pending" and bool(sub.get("pending_reason")) and now - int(sub.get("created_at") or now) < PENDING_KEEP_S


def _score(sub: Dict[str, Any], now: Optional[float] = None) -> tuple:
    row = pay_catalog.sku(sub["sku"]) or {"kind": "plan", "plan": sub["plan"], "interval": sub["interval"]}
    stale = 1 if (now is not None and overdue(sub, now)) else 0   # R551: a row that is not overdue wins over one that is (a zombie live row must not outrank the current plan)
    return (1 - stale, pay_catalog.rank(row), int(sub.get("period_end") or 9_999_999_999))


def project(user: str, *, now: Optional[float] = None, fresh: Optional[List[Dict[str, Any]]] = None) -> Applied:
    """Write the one entitlement record of the account from its subscriptions (all channels): the live one of the highest plan, then the latest end, is the PRIMARY. The others stay stored; a second live
    subscription is reported in `duplicates` (the caller refunds or warns). An account whose plan was set by hand (source admin) is never overwritten by a store event."""
    now = time.time() if now is None else now
    subs = subs_of(user)
    if fresh:   # R551: rows the caller has just written replace what the (eventually consistent) index returned
        keys = {f["pk"] for f in fresh}
        subs = [x for x in subs if x["pk"] not in keys] + list(fresh)
    out = Applied(user=user)
    live = sorted((s for s in subs if _live(s, now)), key=lambda x: _score(x, now), reverse=True)
    ent = entitlements.get(user)
    if ent and ent.get("source") == "admin" and ent.get("plan") != "free" and entitlements.evaluate(ent, now=now)["state"] in LIVE:
        pay_metrics.emit("AdminPlanKept")
        return out
    if live:
        primary = live[0]
        out.primary, out.duplicates = primary["pk"], [s["pk"] for s in live[1:]]
        if out.duplicates:
            pay_metrics.emit("DuplicateSubscription")
        _write_live(user, primary, ent, now)
    else:
        # nothing live: show the most relevant ended one (hold first, then the latest end) so the account reads the right state, and take the credits away
        ended = sorted(subs, key=lambda s: (1 if s.get("state") == "hold" else 0, int(s.get("period_end") or 0)), reverse=True)
        held = entitlements.never_zero() and any(_pending_protects(x, now) for x in subs)
        ent_sub = next((x for x in subs if ent and x["pk"] == ent.get("store_sub")), None)
        if held:   # R551: Play says a new purchase is paid but has not given an end date yet: the plan it replaced is not taken away until it does (or for a day at most)
            pay_metrics.emit("PendingKeptPlan")
            logger.warning("PAY_PENDING_KEEPS_PLAN user_tag=%s", plans.user_tag(user))
        elif ended and ent and ent.get("store_sub") == ended[0]["pk"] and ent.get("state") != _off_state(ended[0], now):
            entitlements.set_state(user, _off_state(ended[0], now), now=now, by="pay")
        elif entitlements.never_zero() and ent_sub and ent.get("source") in CHANNELS and ent.get("state") != _off_state(ent_sub, now) and not _live(ent_sub, now):
            entitlements.set_state(user, _off_state(ent_sub, now), now=now, by="pay")   # R551: the record's own subscription ended (the store said so) while another row sorts first: the record follows it
        out.primary = ended[0]["pk"] if ended else None
    for s in subs:   # remember which one drives the account
        want = s["pk"] == out.primary
        if bool(s.get("primary")) != want:
            table().update_item(Key={"pk": s["pk"], "sk": "META"}, UpdateExpression="SET #p = :p", ExpressionAttributeNames={"#p": "primary"}, ExpressionAttributeValues={":p": want})
    ent_now = entitlements.get(user)
    if plans.enabled() and ent_now:
        eff = entitlements.evaluate(ent_now, now=now)
        wallet.ensure_plan_grants(user, eff, now=now)   # releases the first part at once; takes the plan credits away when there is no plan (idempotent)
    out.entitlement = ent_now
    return out


def _off_state(sub: Dict[str, Any], now: float) -> str:
    st = sub.get("state")
    if st in ("hold", "refunded", "revoked"):
        return st
    return "expired"


def _same(ent: Dict[str, Any], want: Dict[str, Any]) -> bool:
    for k, v in want.items():
        e = ent.get(k)
        if v is None:
            if e is not None:
                return False
        elif isinstance(v, (str, bool)):
            if e != v:
                return False
        elif e is None or int(e) != v:
            return False
    return True


def _write_live(user: str, sub: Dict[str, Any], ent: Optional[Dict[str, Any]], now: float) -> None:
    state = sub["state"] if _live(sub, now) else "expired"
    want = {"plan": sub["plan"], "state": state, "source": sub["channel"], "interval": sub["interval"], "anchor": int(sub["anchor"]), "period_end": _n(sub.get("period_end")),
            "renews": bool(sub.get("renews")), "grace_until": _n(sub.get("grace_until")) if state == "grace" else None, "store_sub": sub["pk"]}
    if ent and _same(ent, want):
        return   # already exactly this: a replay writes nothing (and so never moves the anchor)
    until = _n(sub.get("period_end"))
    entitlements.set_plan(user, sub["plan"], until=until, interval=sub["interval"], source=sub["channel"], renews=bool(sub.get("renews")), anchor=int(sub["anchor"]), product_id=sub["sku"], now=now, by="pay",
                          extra={"store_sub": sub["pk"], "env": sub.get("env"), "first_pct": sub.get("first_pct"), "first_cycle": sub.get("first_cycle")}, past_end_ok=True)
    if state == "grace":
        entitlements.set_state(user, "grace", grace_until=_n(sub.get("grace_until")), now=now, by="pay")


# ----------------------------------------------------------------------------- strikes
def add_strike(user: str, ref: str, *, now: Optional[float] = None, cfg: Optional[Dict[str, Any]] = None) -> int:
    """One strike per refund that found credits already spent (docs 3.8). Once per `ref`. Returns the account's strikes. At `refund_strikes_review` the account is flagged for a person to look at,
    at `refund_strikes_pause` flagged for a pause: no function may write the flags table, so a person applies the pause (scripts/pay_admin.py strikes). Nothing is ever carried as debt."""
    now = int(time.time() if now is None else now)
    cfg = plans.config() if cfg is None else cfg
    try:
        table().put_item(Item={"pk": f"STRIKE#{ref}", "sk": "META", "user_id": user, "at": now}, ConditionExpression="attribute_not_exists(pk)")
    except ClientError as e:
        if not _cancelled(e):
            raise
        return int((_get(f"USR#{user}") or {}).get("strikes") or 0)
    res = table().update_item(Key={"pk": f"USR#{user}", "sk": "META"}, UpdateExpression="ADD strikes :one SET last_strike_at = :n", ExpressionAttributeValues={":one": 1, ":n": now}, ReturnValues="UPDATED_NEW")
    strikes = int(res["Attributes"]["strikes"])
    flags = {}
    if strikes >= int(cfg["refund_strikes_review"]):
        flags["review"] = True
    if strikes >= int(cfg["refund_strikes_pause"]):
        flags["pause"] = True
    if flags:
        table().update_item(Key={"pk": f"USR#{user}", "sk": "META"}, UpdateExpression="SET " + ", ".join(f"{k}_flag = :{k}" for k in flags), ExpressionAttributeValues={f":{k}": True for k in flags})
        pay_metrics.emit("RefundStrikePause" if flags.get("pause") else "RefundStrikeReview")
    return strikes


def user_flags(user: str) -> Dict[str, Any]:
    return _get(f"USR#{user}") or {}


# ----------------------------------------------------------------------------- packs
def apply_pack(user: str, sku_id: str, order_id: str, *, channel: str = "web", amount_minor: Optional[int] = None, currency: Optional[str] = None, env: str = "prod",
               consent: Optional[Dict[str, Any]] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Credits of a pack, once per order (`<channel>#<order id>` in wallet.grant_paid). A replay returns granted False and changes nothing."""
    now = time.time() if now is None else now
    row = pay_catalog.sku(sku_id)
    if not row or row["kind"] != "pack":
        raise ValueError(f"unknown pack {sku_id}")
    credits = pay_catalog.pack_credits(row)
    okey = order_key(channel, order_id)
    item = {"pk": okey, "sk": "META", "gsi_user": user, "gsi_sk": okey, "user_id": user, "channel": channel, "order": order_id, "sku": sku_id, "credits": credits, "clawed": 0, "amount_minor": amount_minor,
            "currency": currency, "env": env, "paid_at": int(now), "created_at": int(now), "status": "paid", **({"consent": consent} if consent else {})}
    try:
        table().put_item(Item={k: v for k, v in item.items() if v is not None}, ConditionExpression="attribute_not_exists(pk)")
    except ClientError as e:
        if not _cancelled(e):
            raise
    granted = wallet.grant_paid(user, credits, f"{channel}#{order_id}", now=now)
    if granted:
        table().update_item(Key={"pk": okey, "sk": "META"}, UpdateExpression="SET granted_at = :n", ExpressionAttributeValues={":n": int(now)})
        pay_metrics.emit("PackGranted", dims={"channel": channel})
    return {"granted": granted, "credits": credits, "order": _get(okey)}


def get_order(channel: str, order_id: str) -> Optional[Dict[str, Any]]:
    return _get(order_key(channel, order_id))


def _claw(order: Dict[str, Any], ref: str, want: int, *, now: float, strike: bool) -> Dict[str, Any]:
    """Take `want` credits (never more than are left to take on the order) from the paid bucket, once per `ref`."""
    left = max(0, int(order["credits"]) - int(order.get("clawed") or 0))
    take = min(left, max(0, int(want)))
    if take <= 0:
        return {"removed": 0, "shortfall": 0, "applied": False}
    removed, shortfall, applied = wallet.claw_back_paid(order["user_id"], take, f"{order['channel']}#{order['order']}#{ref}", now=now)
    if applied:
        table().update_item(Key={"pk": order["pk"], "sk": "META"}, UpdateExpression="ADD clawed :t, shortfall :s SET last_refund_ref = :r, refunded_at = :n",
                            ExpressionAttributeValues={":t": take, ":s": shortfall, ":r": ref, ":n": int(now)})
        pay_metrics.emit("RefundCount", dims={"channel": order["channel"]})
        if shortfall > 0 and strike:
            add_strike(order["user_id"], f"{order['channel']}#{order['order']}#{ref}", now=now)
    return {"removed": removed, "shortfall": shortfall, "applied": applied}


def refund_pack(channel: str, order_id: str, refund_id: str, refund_minor: int, *, now: Optional[float] = None, strike: bool = True) -> Dict[str, Any]:
    """A (partial) refund of a pack: the credits claw back in proportion to the money returned, never more than the pack held. Once per refund id; the last bit of a full refund takes the rest."""
    now = time.time() if now is None else now
    order = get_order(channel, order_id)
    if not order:
        return {"removed": 0, "shortfall": 0, "applied": False, "unknown_order": True}
    total = int(order.get("amount_minor") or 0)
    done = int(order.get("refunded_minor") or 0)
    if _get(f"RFD#{channel}#{order_id}#{refund_id}") is not None:
        return {"removed": 0, "shortfall": 0, "applied": False}
    new_total = done + int(refund_minor)
    want = int(order["credits"]) if total <= 0 or new_total >= total else int(order["credits"]) * new_total // total - int(order.get("clawed") or 0)
    res = _claw(order, f"refund-{refund_id}", want, now=now, strike=strike)
    if res["applied"] or want <= 0:
        try:
            table().put_item(Item={"pk": f"RFD#{channel}#{order_id}#{refund_id}", "sk": "META", "user_id": order["user_id"], "at": int(now)}, ConditionExpression="attribute_not_exists(pk)")
            table().update_item(Key={"pk": order["pk"], "sk": "META"}, UpdateExpression="ADD refunded_minor :m SET #s = :s", ExpressionAttributeNames={"#s": "status"},
                                ExpressionAttributeValues={":m": int(refund_minor), ":s": "refunded" if (total <= 0 or new_total >= total) else "partly_refunded"})
        except ClientError as e:
            if not _cancelled(e):
                raise
    return res


def dispute_pack(channel: str, order_id: str, dispute_id: str, *, now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    order = get_order(channel, order_id)
    if not order:
        return {"removed": 0, "shortfall": 0, "applied": False, "unknown_order": True}
    res = _claw(order, f"dispute-{dispute_id}", int(order["credits"]), now=now, strike=True)
    if res["applied"]:
        table().update_item(Key={"pk": order["pk"], "sk": "META"}, UpdateExpression="SET #s = :s, disputed_removed = :r", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": "disputed", ":r": res["removed"]})
    return res


def reverse_dispute_pack(channel: str, order_id: str, dispute_id: str, *, now: Optional[float] = None) -> int:
    """A won dispute: the credits that were removed come back (once per dispute id)."""
    now = time.time() if now is None else now
    order = get_order(channel, order_id)
    if not order or not int(order.get("disputed_removed") or 0):
        return 0
    n = int(order["disputed_removed"])
    if wallet.grant_paid(order["user_id"], n, f"{channel}#{order_id}#reversed-{dispute_id}", now=now, subject="refund_adjustment"):
        table().update_item(Key={"pk": order["pk"], "sk": "META"}, UpdateExpression="ADD clawed :m SET #s = :s REMOVE disputed_removed", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":m": -n, ":s": "paid"})
        return n
    return 0


# ----------------------------------------------------------------------------- plan refunds and disputes
def used_plan_credits(user: str, anchor: int) -> int:
    """Plan credits of this subscription (this anchor) that were spent: granted - what is left - what a revoke took."""
    used = 0
    for b in wallet._table().query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with("B#"), ConsistentRead=True)["Items"]:
        if b.get("kind") == "plan" and f"-{int(anchor)}-" in str(b["sk"]):
            used += max(0, int(b.get("granted") or 0) - int(b.get("remaining") or 0) - int(b.get("revoked") or 0))
    return used


def _end_plan(channel: str, store_sub: str, state: str, order_id: Optional[str], *, now: float) -> Optional[Dict[str, Any]]:   # state: refunded or revoked
    sub = get_sub(channel, store_sub)
    if not sub:
        return None
    if sub.get("state") != state or (order_id and sub.get("refunded_order") != order_id):
        table().update_item(Key={"pk": sub["pk"], "sk": "META"}, UpdateExpression="SET #s = :s, renews = :f, updated_at = :n, ended_at = :n" + (", refunded_order = :o" if order_id else ""),   # R450: ended_at, so a won dispute restores only what THIS ending removed
                            ExpressionAttributeNames={"#s": "state"}, ExpressionAttributeValues={":s": state, ":f": False, ":n": int(now), **({":o": order_id} if order_id else {})})
    project(sub["user_id"], now=now)
    return get_sub(channel, store_sub)


def refund_plan(channel: str, store_sub: str, order_id: str, refund_id: str, refunded_minor_total: int, order_total_minor: int, *, now: Optional[float] = None, strike: bool = True,
                state: str = "refunded") -> Dict[str, Any]:
    """A refund of a plan payment. The WHOLE payment returned: the plan goes to `refunded` and the unused plan credits are removed. Less than the whole: recorded, rights unchanged (a person decides).
    Idempotent: `refunded_minor_total` is the store's cumulative number, so the same event twice, or events out of order, end in the same state."""
    now = time.time() if now is None else now
    sub = get_sub(channel, store_sub)
    if not sub:
        return {"state": None, "unknown_subscription": True}
    if refunded_minor_total > int(sub.get("refunded_minor") or 0):   # the store's number is cumulative: only ever raised
        try:
            table().update_item(Key={"pk": sub["pk"], "sk": "META"}, UpdateExpression="SET refunded_minor = :v", ConditionExpression="attribute_not_exists(refunded_minor) OR refunded_minor < :v", ExpressionAttributeValues={":v": int(refunded_minor_total)})
        except ClientError as e:
            if not _cancelled(e):
                raise
    if order_total_minor <= 0 or refunded_minor_total < order_total_minor:
        pay_metrics.emit("PartialPlanRefund")
        return {"state": sub["state"], "partial": True}
    used = used_plan_credits(sub["user_id"], int(sub["anchor"]))
    new = _end_plan(channel, store_sub, state, order_id, now=now)
    wallet.revoke_plan_credits(sub["user_id"], now=now)
    if used > 0 and strike and not sub.get("withdrawn_at"):
        add_strike(sub["user_id"], f"{channel}#{store_sub}#{refund_id}", now=now)
    pay_metrics.emit("RefundCount", dims={"channel": channel})
    return {"state": (new or {}).get("state"), "partial": False, "used_credits": used}


def dispute_plan(channel: str, store_sub: str, order_id: str, dispute_id: str, *, now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    sub = get_sub(channel, store_sub)
    if not sub:
        return {"state": None, "unknown_subscription": True}
    used = used_plan_credits(sub["user_id"], int(sub["anchor"]))
    new = _end_plan(channel, store_sub, "refunded", order_id, now=now)
    wallet.revoke_plan_credits(sub["user_id"], now=now)
    if used > 0:
        add_strike(sub["user_id"], f"{channel}#{store_sub}#dispute-{dispute_id}", now=now)
    pay_metrics.emit("RefundCount", dims={"channel": channel})
    return {"state": (new or {}).get("state"), "used_credits": used}


def reverse_plan_refund(channel: str, store_sub: str, *, now: Optional[float] = None) -> Dict[str, Any]:
    """A won dispute (or a reversed refund): the subscription is what the store says again and the removed plan credits come back. The adapter re-reads the store right after, so the state is repaired by
    the next apply_update; this clears the sticky refund and restores the buckets."""
    now = time.time() if now is None else now
    sub = get_sub(channel, store_sub)
    if not sub or sub.get("state") not in ("refunded", "revoked"):
        return {"restored": 0}
    live = sub.get("period_end") is None or now < int(sub["period_end"])
    table().update_item(Key={"pk": sub["pk"], "sk": "META"}, UpdateExpression="SET #s = :s, updated_at = :n REMOVE refunded_order", ExpressionAttributeNames={"#s": "state"}, ExpressionAttributeValues={":s": "active" if live else "expired", ":n": int(now)})
    project(sub["user_id"], now=now)
    return {"restored": wallet.restore_plan_credits(sub["user_id"], now=now, since=int(sub["ended_at"]) if sub.get("ended_at") is not None else None)}


# ----------------------------------------------------------------------------- the 14-day refund of unused credits (web)
def withdraw_quote(user: str, *, now: Optional[float] = None) -> Dict[str, Any]:
    """What a withdrawal would return NOW: {eligible, reason, until, refund_minor, currency, unused_credits, sub, payment_ref}. Plans: the subscription began less than 14 days ago; the refund is the
    last payment x the share of the period's credits NOT used (nothing used = all of it). Credits already used are not refunded. Packs are quoted per order by quote_pack_withdrawal."""
    now = time.time() if now is None else now
    subs = [s for s in subs_of(user) if s.get("channel") == "web" and s.get("state") in LIVE]
    if not subs:
        return {"eligible": False, "reason": "no_web_plan"}
    sub = sorted(subs, key=_score, reverse=True)[0]
    until = int(sub["first_paid_at"]) + WITHDRAW_DAYS * 86400
    base = {"eligible": False, "until": until, "sub": sub["pk"], "currency": sub.get("currency"), "payment_ref": sub.get("last_payment_ref")}
    if now >= until:
        return {**base, "reason": "window_over"}
    if sub.get("withdrawn_at") or not sub.get("last_payment_ref") or not sub.get("last_amount_minor"):
        return {**base, "reason": "nothing_to_refund"}
    per_month = plans.scaled(plans.PLANS[sub["plan"]]["credits_per_month"])
    period_credits = per_month * (12 if sub["interval"] == "year" else 1)
    used = min(period_credits, used_plan_credits(user, int(sub["anchor"])))
    amount = int(sub["last_amount_minor"]) * (period_credits - used) // period_credits
    return {**base, "eligible": amount > 0, "reason": None if amount > 0 else "all_used", "refund_minor": amount, "used_credits": used, "unused_credits": period_credits - used}


def withdraw_done(channel: str, store_sub: str, *, now: Optional[float] = None) -> Dict[str, Any]:
    """After the money was returned and the store subscription was cancelled: the plan ends now, the unused plan credits go, no strike (the person used a right)."""
    now = time.time() if now is None else now
    sub = get_sub(channel, store_sub)
    if not sub:
        return {"state": None}
    table().update_item(Key={"pk": sub["pk"], "sk": "META"}, UpdateExpression="SET withdrawn_at = :n", ExpressionAttributeValues={":n": int(now)})
    new = _end_plan(channel, store_sub, "refunded", sub.get("last_order"), now=now)
    wallet.revoke_plan_credits(sub["user_id"], now=now)
    pay_metrics.emit("Withdrawal", dims={"channel": channel})
    return {"state": (new or {}).get("state")}


def quote_pack_withdrawal(channel: str, order_id: str, *, now: Optional[float] = None) -> Dict[str, Any]:
    """A pack: within 14 days of buying, the unused credits (what is left in the paid bucket, at most the pack's own) are refunded pro rata to the amount paid."""
    now = time.time() if now is None else now
    order = get_order(channel, order_id)
    if not order:
        return {"eligible": False, "reason": "unknown_order"}
    until = int(order["paid_at"]) + WITHDRAW_DAYS * 86400
    left_to_refund = int(order["credits"]) - int(order.get("clawed") or 0)
    bucket = wallet._table().get_item(Key={"user_id": order["user_id"], "sk": f"B#{wallet.NEVER:010d}#paid#main"}, ConsistentRead=True).get("Item") or {}
    unused = min(left_to_refund, int(bucket.get("remaining") or 0))
    amount = int(order.get("amount_minor") or 0) * unused // int(order["credits"]) if int(order["credits"]) else 0
    amount = max(0, amount - int(order.get("refunded_minor") or 0))
    ok = now < until and amount > 0
    return {"eligible": ok, "reason": None if ok else ("window_over" if now >= until else "all_used"), "until": until, "refund_minor": amount, "unused_credits": unused, "currency": order.get("currency")}
