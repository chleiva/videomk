"""Credits wallet. 1 credit = 1 started minute of video (a 10-second video costs 1, 61 seconds costs 2); a 4K video costs `format_options.MULTIPLIER_4K` times that (3: priced by its measured cost, R202; docs/FOUR_K.md).

Credits live in *buckets* so each kind can expire on its own and the soonest-expiring is spent first:
  daily   1 free credit a day, expire at the end of the user's local day (no hoarding)
  signup  5 welcome credits, expire after 30 days
  paid    bought through the stores, never expire (one bucket per user, increased per purchase)
  refund  a make-good when a refund finds its original bucket already expired (valid 24 h)
  plan    the monthly credits of a paid plan (docs/PLANS.md): granted once per monthly date, Pro's end at the next date, Max's live one month longer (balance capped at 240)
The amounts are server config (env), so they change without an app update. Where plans are on (common/plans.enabled()) the free amounts come from the owner's knobs
(common/plans.config()) and a free credit is granted only after the eligibility step (common/free_grants.py); off, everything below behaves as it always did.

Table (WALLET_TABLE): HASH user_id, RANGE sk.  META item `sk="META"`; bucket items `sk="B#<expiry>#<kind>#<id>"` so a query returns
them in spending order; `REF#<id>` items make purchase grants idempotent.
"""
import json
import logging
import math
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from common import entitlements, free_grants, ledger, plans

logger = logging.getLogger()

NEVER = 9_999_999_999
MAX_MINUTES = 12
UNLIMITED_DISPLAY = 999  # what an unlimited account's balance reads as, so older app builds still let it send


class InsufficientCredits(Exception):
    def __init__(self, balance: int, needed: int):
        super().__init__(f"{needed} credits needed, {balance} available")
        self.balance, self.needed = balance, needed


class FreeNotAvailable(InsufficientCredits):
    """The account has enough credits only by counting free ones, and free credits may not be spent on this request (`reason`: web, no_device, denied, no_context)."""

    def __init__(self, balance: int, needed: int, reason: str):
        super().__init__(balance, needed)
        self.reason = reason


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def rules() -> Dict[str, int]:
    if plans.enabled():   # the owner's knobs decide (docs/PLANS.md)
        cfg = plans.config()
        return {"credit_unit_seconds": 60, "max_minutes": MAX_MINUTES, "signup": int(cfg["welcome_credits"]), "daily": int(cfg["free_daily_credits"]),
                "signup_valid_days": int(cfg["welcome_valid_days"])}
    return {"credit_unit_seconds": 60, "max_minutes": MAX_MINUTES, "signup": _int("WALLET_SIGNUP_CREDITS", 5), "daily": _int("WALLET_DAILY_CREDITS", 1),
            "signup_valid_days": _int("WALLET_SIGNUP_VALID_DAYS", 30)}


def credits_for_minutes(minutes: float, resolution: Optional[str] = None) -> int:
    """THE price of a video under the model v1, the one place it is worked out (R248: the arithmetic lives in `common/pricing.price(model="v1")`, the same function the quote and Create use). Started minutes, at least 1:
    0.2 -> 1, 1 -> 1, 1.01 -> 2, 12 -> 12; times the resolution's multiplier (`engine.format_options.RESOLUTIONS`: 1 for 720p and 1080p, 3 for 4K), so 3 minutes at 2160p -> 9; times the ledger scale
    (knob `credit_scale`, 1 until the x10 migration). No or unknown resolution: times 1. Under the model v2 (attachments and sources) see `quote_api.price_of`."""
    from common import pricing
    from engine.format_options import credits_multiplier   # the options table (plain data, no dependencies) is the only input

    return pricing.price(minutes, multiplier=1, model="v1", v1_multiplier=credits_multiplier(resolution))["credits"]


def _table():
    return boto3.resource("dynamodb").Table(os.environ["WALLET_TABLE"])


def _tx(items: List[Dict[str, Any]]) -> None:
    _table().meta.client.transact_write_items(TransactItems=items)


def _cancelled(e: ClientError) -> bool:
    return e.response.get("Error", {}).get("Code") in ("TransactionCanceledException", "ConditionalCheckFailedException")


def local_day(now: float, tz: Optional[str]) -> Tuple[str, float]:
    """(YYYY-MM-DD in the user's timezone, epoch of the next local midnight). Unknown timezone names fall back to UTC."""
    zone: Any = timezone.utc
    if tz:
        try:
            zone = ZoneInfo(tz)
        except Exception:
            zone = timezone.utc
    dt = datetime.fromtimestamp(now, zone)
    return dt.strftime("%Y-%m-%d"), (dt.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).timestamp()


def _bucket(user_id: str, kind: str, amount: int, expires: int, now: float, name: Optional[str] = None) -> Dict[str, Any]:
    scale = plans.credit_scale()   # R248: a bucket made while the ledger is scaled says so (scripts/credits_scale_migration.py reads it, so the reverse is exact); at scale 1 the row is exactly what it always was
    return {"user_id": user_id, "sk": f"B#{expires:010d}#{kind}#{name or uuid.uuid4().hex[:12]}", "kind": kind, "remaining": amount, "granted": amount,
            "expires_at": expires, "created_at": int(now), **({"ttl": expires + 7 * 86400} if expires < NEVER else {}), **({"credit_scale": scale} if scale != 1 else {})}


def _signup_block(user_id: str, now: float) -> Optional[str]:
    if not os.environ.get("DELETION_TABLE"):
        return None
    from common import deletion

    return deletion.signup_block(user_id, now=now)


def _ensure_grants_plans(user_id: str, *, now: float, tz: Optional[str], ctx: Optional[Dict[str, Any]], ent: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Where plans are on: the wallet row (created without any credit), the plan's monthly credits, then the free grants behind their eligibility step.
    Returns (the META row, the effective entitlement); ({}, ent) for an account that is being deleted."""
    t = _table()
    unlimited = is_unlimited(user_id)
    ent = entitlements.effective(user_id, now=now, unlimited=unlimited) if ent is None else ent
    meta = t.get_item(Key={"user_id": user_id, "sk": "META"}, ConsistentRead=True).get("Item")
    if meta is None:
        block = _signup_block(user_id, now)
        if block == "deleting":
            return {}, ent
        day, _ = local_day(now, tz)
        meta = {"user_id": user_id, "sk": "META", "signup_at": int(now), "last_daily_key": day, "last_daily_utc_day": int(now // 86400),
                "welcome_state": "denied" if block else "pending", **({"signup_denied": block} if block else {})}
        try:
            t.put_item(Item=meta, ConditionExpression="attribute_not_exists(user_id)")
            if not unlimited:
                free_grants.note_first_seen(ctx, now)
        except ClientError as e:
            if not _cancelled(e):
                raise
            meta = t.get_item(Key={"user_id": user_id, "sk": "META"}, ConsistentRead=True).get("Item") or meta
    ensure_plan_grants(user_id, ent, now=now)
    meta = free_grants.ensure(user_id, meta, ctx=ctx, plan=ent["plan"], unlimited=unlimited, now=now, tz=tz)
    return meta, ent


PROVISIONAL_S = 7 * 86400


def _grant_end(ent: Dict[str, Any]) -> Optional[int]:
    """The end that limits which months are released. R551: a plan whose period is over by our clock but that the store has not ended (`verifying`) still releases the cycle that begins at that end, and only that one (a week
    of weekly parts at most): a renewal that is late never leaves a paying account with an empty plan, a store that never answers never gives a second month. Once per month key, so the real renewal grants nothing twice."""
    end = ent.get("period_end")
    if ent.get("verifying") and end is not None:
        return int(end) + PROVISIONAL_S
    return None if end is None else int(end)


def ensure_plan_grants(user_id: str, ent: Dict[str, Any], *, now: Optional[float] = None) -> int:
    """The monthly credits of a paid plan, once per monthly date counted from the subscription's anchor (so a yearly plan gets twelve grants, and a wallet that was not
    opened for a while catches up on what is still valid). Pro: 30 that end at the next date. Max: 120 that live one date longer; the plan balance never exceeds the plan's
    cap (240). A grant is keyed by plan, anchor and month (PLAN#...), so it happens once whatever the concurrency. No active paid plan: any plan credit left is removed
    (a plan that ended, was refunded or was downgraded to Free takes its credits with it). Returns the credits granted now."""
    now = time.time() if now is None else now
    if not ent.get("grants_credits"):
        if ent.get("record_plan"):   # there was a plan: its credits end with it
            if ent.get("state") == "hold" and entitlements.never_zero():   # R551: a plan on hold (the store is retrying the payment) has no rights, but the credits it already granted stay until they end by their own date; only the store ending it (expired, refunded, revoked) takes them
                return 0
            revoke_plan_credits(user_id, now=now, why="refund" if ent.get("state") in ("refunded", "revoked") else "lapse")
        return 0
    p, anchor, tn = plans.PLANS[ent["plan"]], int(ent["anchor"] or ent["period_start"] or now), _table().name
    if now < anchor:
        return 0
    pend = _grant_end(ent)   # R551: the period is over by our clock but the store has not said it ended: the plan runs on, and this cycle's bundle is released (once, by its own key, so the renewal that arrives later grants nothing twice; if the store says it ended, the unused credits are taken back)
    cfg = plans.config()
    weekly, guard, first_weekly = bool(cfg["plan_weekly_release"]), bool(cfg["plan_abuse_guard_on"]), bool(cfg["plan_first_cycle_weekly"])   # R548: the guard and the first-cycle release (docs/PLAN_CHANGE_ABUSE_R548.md)
    k_now = 0
    while entitlements.add_months(anchor, k_now + 1) <= now:
        k_now += 1
    base = f"PLAN#{p['id']}#{anchor}#"
    if entitlements.never_zero():
        restore_lapsed_plan_credits(user_id, p, anchor, now=now)   # R552: the plan is active again inside the cycle it paid for: what a transient lapse took back (and was not spent) comes back first
    done = {x["sk"] for x in _table().query(KeyConditionExpression=Key("user_id").eq(user_id) & Key("sk").begins_with(base), ConsistentRead=True)["Items"]}
    granted = 0
    for k in range(max(0, k_now - int(p["rollover_months"])), k_now + 1):
        start, expires = entitlements.add_months(anchor, k), entitlements.add_months(anchor, k + 1 + int(p["rollover_months"]))
        if expires <= now or (pend is not None and start >= int(pend)):   # nothing to give: already over, or a month that was not paid for
            continue
        month_ref = f"{base}{k:04d}"
        if month_ref in done:   # the whole month was released at once (weekly release off, or before it existed)
            continue
        if guard and ent.get("state") == "grace" and k == k_now and k >= 1:   # R548: the month that began at the renewal whose payment is failing gets no bundle until Play says it was paid (months before it still catch up)
            continue
        bundle = plans.scaled(p["credits_per_month"])
        if guard and k == 0 and ent.get("first_pct") is not None:   # R548: the first bundle after an upgrade inside a paid month: the share of the period that is left
            bundle = bundle * max(0, min(100, int(ent["first_pct"]))) // 100
        amounts = tranches(bundle)
        todo = [j for j in range(TRANCHES) if f"{month_ref}#w{j}" not in done]
        if weekly or (first_weekly and k == 0 and ent.get("first_cycle")):   # R548: the first month of a new purchase is weekly even when the release is off   # only the weeks that have begun (and that were paid for): a wallet first read mid-cycle gets the elapsed weeks at once, the rest follow weekly
            todo = [j for j in todo if tranche_start(anchor, k, j) <= now and not (pend is not None and tranche_start(anchor, k, j) >= int(pend))]
            groups = [([j], f"{month_ref}#w{j}") for j in todo]
        else:       # switched back to the monthly bundle: what is left of this month, in one grant, and the month is marked done
            groups = [(todo, month_ref)] if todo else []
        for js, ref_sk in groups:
            have = sum(int(b["remaining"]) for b in _live_buckets(user_id, now) if b["kind"] == "plan")
            total = sum(amounts[j] for j in js)
            amount = max(0, min(total, plans.scaled(p["credits_cap"]) - have))
            items: List[Dict[str, Any]] = [{"Put": {"TableName": tn, "Item": {"user_id": user_id, "sk": ref_sk, "credits": amount, "at": int(now)}, "ConditionExpression": "attribute_not_exists(user_id)"}}]
            if amount > 0:
                bucket = {**_bucket(user_id, "plan", amount, expires, now, name=f"{p['id']}-{anchor}-{k:04d}-w{js[0]}"), "plan": p["id"]}
                items.append({"Put": {"TableName": tn, "Item": bucket}})
                items += ledger.grant_items(user_id, kind="plan", credits=amount, sk=bucket["sk"], now=now, tz=None, extra={"plan": p["id"]})   # R262: the grant's ledger row, in the same transaction
            try:
                _tx(items)
                granted += amount
            except ClientError as e:
                if not _cancelled(e):
                    raise
    if guard:
        _trim_higher_plan_credits(user_id, p, now)
    return granted


def _trim_higher_plan_credits(user_id: str, p: Dict[str, Any], now: float) -> int:
    """R548: after a downgrade (the account is on `p` and still holds plan credits of a HIGHER plan), what is above `p`'s cap is removed, taken from the higher plan's credits that live longest. Pro keeps up to 30
    (300 in the app), so a Max month that was bought and left unspent does not turn into Max credits under a Pro plan. Idempotent; never touches the credits of `p` itself or lower. Returns how many were removed."""
    live = [b for b in _live_buckets(user_id, now) if b["kind"] == "plan"]
    higher = [b for b in live if int((plans.PLANS.get(b.get("plan")) or {}).get("rank", 0)) > int(p["rank"])]
    if not higher:
        return 0
    excess = sum(int(b["remaining"]) for b in live) - plans.scaled(p["credits_cap"])
    removed = 0
    for b in sorted(higher, key=lambda b: (-int(b["expires_at"]), b["sk"])):
        take = min(excess - removed, int(b["remaining"]))
        if take <= 0:
            break
        try:
            _table().update_item(Key={"user_id": user_id, "sk": b["sk"]}, UpdateExpression="SET remaining = remaining - :t, trimmed = if_not_exists(trimmed, :z) + :t, trimmed_at = :n",
                                 ConditionExpression="remaining >= :t", ExpressionAttributeValues={":t": take, ":z": 0, ":n": int(now)})
            removed += take
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
    return removed


TRANCHES = 4
WEEK_SECONDS = 7 * 86400


def tranches(total: int) -> List[int]:
    """A monthly bundle released in four weekly parts: floor(total / 4) in weeks 1 to 3 and the REST in week 4, so the parts always add up to the bundle (Pro 30 = 7 + 7 + 7 + 9, Max 200 = 4 x 50; at the x10 ledger scale 2000 = 4 x 500)."""
    q = total // TRANCHES
    return [q] * (TRANCHES - 1) + [total - q * (TRANCHES - 1)]


def tranche_start(anchor: int, k: int, j: int) -> int:
    """When part j (0 to 3) of cycle k is released: the cycle's start plus j x 7 days (UTC seconds, no daylight-saving shift). Part 3 starts on day 21, inside every month."""
    return entitlements.add_months(anchor, k) + j * WEEK_SECONDS


def next_plan_release(ent: Dict[str, Any], *, now: float) -> Dict[str, Any]:
    """What the apps show for a paid plan: when the next part of the bundle arrives and how many credits it holds ({} when there is nothing coming: a plan that ends, or release off)."""
    cfg = plans.config()
    first_only = bool(cfg["plan_first_cycle_weekly"] and ent.get("first_cycle")) and not cfg["plan_weekly_release"]   # R548: weekly parts only in the first month of a new purchase
    if not ent.get("grants_credits") or not (cfg["plan_weekly_release"] or first_only):
        return {}
    pend = _grant_end(ent)
    p, anchor = plans.PLANS[ent["plan"]], int(ent["anchor"] or ent["period_start"] or now)
    amounts, k = tranches(plans.scaled(p["credits_per_month"])), 0
    while entitlements.add_months(anchor, k + 1) <= now:
        k += 1
    if first_only and k > 0:
        return {}
    for kk in (k, k + 1):
        if first_only and kk > 0:
            return {}
        for j in range(TRANCHES):
            at = tranche_start(anchor, kk, j)
            if at > now:
                if pend is not None and at >= int(pend):
                    return {}
                return {"next_renewal_at": _iso(at), "renews_on": _iso(at)[:10], "next_release_credits": amounts[j], "release": "weekly"}
    return {}


def revoke_plan_credits(user_id: str, *, now: Optional[float] = None, why: str = "refund") -> int:
    """Remove the unused plan credits (a refund, or a plan that ended). Only what is still there is taken: a balance never goes below zero. Returns how many were removed.
    R552: `why` is written on the bucket: "lapse" (the plan ended or was held by the store's word: it can come back if the same paid cycle is active again) or "refund" (refund, dispute, revoke, withdrawal: never comes back by itself)."""
    now = time.time() if now is None else now
    removed = 0
    for b in _live_buckets(user_id, now):
        if b["kind"] != "plan":
            continue
        try:
            res = _table().update_item(Key={"user_id": user_id, "sk": b["sk"]}, UpdateExpression="SET remaining = :z, revoked = :n, revoked_at = :t, revoked_why = :w", ConditionExpression="remaining > :z",
                                       ExpressionAttributeValues={":z": 0, ":n": int(b["remaining"]), ":t": int(now), ":w": why}, ReturnValues="UPDATED_OLD")
            removed += int((res.get("Attributes") or {}).get("remaining") or 0)
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
    return removed


def restore_lapsed_plan_credits(user_id: str, p: Dict[str, Any], anchor: int, *, now: float, only_untagged: bool = False, dry: bool = False) -> int:
    """R552 (docs/RESTORE_AFTER_LAPSE_R552.md): the plan `p` is ACTIVE again with the same anchor, so the same paid cycle: the unspent credits that a lapse (the store said expired for a moment, a token swap) took back
    return. Only buckets of this plan and anchor, revoked with why "lapse" (a refund is never undone here), not yet ended by their own date; at most what was revoked (spent credits stay spent: a revoked bucket has
    nothing left to spend), within the plan's cap. One bundle per paid cycle: the bucket is the cycle's own, the PLAN# markers are untouched. Idempotent (conditional on the bucket still being revoked and empty).
    `only_untagged` (the repair script): also buckets revoked before R552 wrote `revoked_why`. Returns the credits that came back (dry: that would come back)."""
    cap = plans.scaled(p["credits_cap"])
    have = sum(int(b["remaining"]) for b in _live_buckets(user_id, now) if b["kind"] == "plan")
    back = 0
    for b in _table().query(KeyConditionExpression=Key("user_id").eq(user_id) & Key("sk").begins_with("B#"), ConsistentRead=True)["Items"]:
        if b.get("kind") != "plan" or b.get("plan") != p["id"] or int(b.get("revoked") or 0) <= 0 or int(b.get("remaining") or 0) != 0 or int(b.get("expires_at") or 0) <= now:
            continue
        if not str(b["sk"]).split("#", 3)[-1].startswith(f"{p['id']}-{int(anchor)}-"):
            continue   # another subscription's cycle (a new anchor gets its own bundle, by the store's real billing periods)
        why = b.get("revoked_why")
        if why != "lapse" and not (why is None and only_untagged):
            continue
        take = min(int(b["revoked"]), max(0, cap - have - back))
        if take <= 0:
            continue
        if dry:
            back += take
            continue
        left = int(b["revoked"]) - take
        try:
            _table().update_item(Key={"user_id": user_id, "sk": b["sk"]}, ConditionExpression="remaining = :z AND revoked = :r",
                                 UpdateExpression="SET remaining = :t, restored_at = :n, restored_total = if_not_exists(restored_total, :z) + :t" + (", revoked = :left" if left else " REMOVE revoked, revoked_at, revoked_why"),
                                 ExpressionAttributeValues={":z": 0, ":r": int(b["revoked"]), ":t": take, ":n": int(now), **({":left": left} if left else {})})
            back += take
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
    if back and not dry:
        logger.warning("PLAN_CREDITS_RESTORED user_tag=%s plan=%s credits=%s", plans.user_tag(user_id), p["id"], back)
    return back


def restore_plan_credits(user_id: str, *, now: Optional[float] = None, since: Optional[int] = None) -> int:
    """R279: undo revoke_plan_credits for the buckets that have not ended yet (a refund was reversed, or a dispute was won). Only a bucket that was revoked and is still empty is touched, so it is
    idempotent. R450: `since` (the moment that plan ended) leaves alone buckets revoked EARLIER by another cause (a withdrawn or admin-reset plan): the sandbox gave 7 credits back twice.
    A bucket revoked before `revoked_at` existed has no time and is still restored. Returns how many credits came back."""
    now = time.time() if now is None else now
    back = 0
    for b in _table().query(KeyConditionExpression=Key("user_id").eq(user_id) & Key("sk").begins_with("B#"), ConsistentRead=True)["Items"]:
        if b.get("kind") != "plan" or int(b.get("revoked") or 0) <= 0 or int(b.get("remaining") or 0) != 0 or int(b.get("expires_at") or 0) <= now:
            continue
        if since is not None and b.get("revoked_at") is not None and int(b["revoked_at"]) < int(since):
            continue
        try:
            _table().update_item(Key={"user_id": user_id, "sk": b["sk"]}, UpdateExpression="SET remaining = :r REMOVE revoked, revoked_at, revoked_why", ConditionExpression="remaining = :z AND revoked = :r",
                                 ExpressionAttributeValues={":z": 0, ":r": int(b["revoked"])})
            back += int(b["revoked"])
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
    return back


def ensure_grants(user_id: str, *, now: Optional[float] = None, tz: Optional[str] = None, ctx: Optional[Dict[str, Any]] = None) -> None:
    """Welcome credits the first time we see a user; then the day's free credits once per local day. Race-safe (conditional writes).
    Where plans are on, see _ensure_grants_plans (`ctx` = free_grants.context(event): without it no free credit is granted)."""
    now = time.time() if now is None else now
    if plans.enabled():
        _ensure_grants_plans(user_id, now=now, tz=tz, ctx=ctx, ent=None)
        return
    r, t = rules(), _table()
    day, midnight = local_day(now, tz)
    meta = t.get_item(Key={"user_id": user_id, "sk": "META"}, ConsistentRead=True).get("Item")
    tn = t.name
    if meta is None:  # first sight: welcome credits now; the daily credits start with the next local day
        block = _signup_block(user_id, now)
        if block == "deleting":
            return  # this account is being deleted (docs/ACCOUNT_DELETION.md): no row, no grant
        meta_item = {"user_id": user_id, "sk": "META", "signup_at": int(now), "last_daily_key": day, "last_daily_utc_day": int(now // 86400), **({"signup_denied": block} if block else {})}
        items: List[Dict[str, Any]] = [{"Put": {"TableName": tn, "Item": meta_item, "ConditionExpression": "attribute_not_exists(user_id)"}}]
        if r["signup"] > 0 and not block:   # 'returning': the verified email or federated name of an account deleted recently (owner's switch, docs/ACCOUNT_DELETION.md): no second welcome credit
            bucket = _bucket(user_id, "signup", r["signup"], int(now + r["signup_valid_days"] * 86400), now)
            items.append({"Put": {"TableName": tn, "Item": bucket}})
            items += ledger.grant_items(user_id, kind="signup", subject="welcome", credits=r["signup"], sk=bucket["sk"], now=now, tz=tz, all_buckets=[])
        try:
            _tx(items)
        except ClientError as e:
            if not _cancelled(e):
                raise
        return
    utc_day = int(now // 86400)
    # Claimable when the user's LOCAL day and the UTC day have both moved on: at most one claim per UTC day, so sending different
    # timezones cannot earn extra days, while an honest user still gets a fresh 2 each local day.
    if r["daily"] > 0 and meta.get("last_daily_key") != day and utc_day > int(meta.get("last_daily_utc_day", -1)):
        try:
            daily = _bucket(user_id, "daily", r["daily"], int(midnight), now, name=day)
            _tx([
                {"Update": {"TableName": tn, "Key": {"user_id": user_id, "sk": "META"}, "UpdateExpression": "SET last_daily_key = :d, last_daily_utc_day = :u",
                            "ConditionExpression": "attribute_not_exists(last_daily_key) OR (last_daily_key <> :d AND last_daily_utc_day < :u)",
                            "ExpressionAttributeValues": {":d": day, ":u": utc_day}}},
                {"Put": {"TableName": tn, "Item": daily}},
            ] + ledger.grant_items(user_id, kind="daily", credits=r["daily"], sk=daily["sk"], now=now, tz=tz))
        except ClientError as e:
            if not _cancelled(e):
                raise


def _flags():
    return boto3.resource("dynamodb").Table(os.environ["FLAGS_TABLE"])


def unlimited_allowed() -> bool:
    """Off by default and set to 1 by the stack only for non-production stages: in production the flag is ignored even if someone writes it."""
    return os.environ.get("ALLOW_UNLIMITED_ACCOUNTS") == "1"


def is_unlimited(user_id: str) -> bool:
    """Test and staff accounts. The flag lives in its own table (FLAGS_TABLE) that the runtime Lambdas can only READ: it is written only
    with AWS admin credentials (`scripts/wallet_admin.py`), never through the API and never by a function that handles user input.
    Keyed by the immutable Cognito `sub`, never by email (users can change their email)."""
    if not unlimited_allowed() or not user_id or not os.environ.get("FLAGS_TABLE"):
        return False
    item = _flags().get_item(Key={"user_id": user_id}).get("Item") or {}
    return item.get("unlimited") is True


def set_unlimited(user_id: str, on: bool = True) -> None:
    """Admin only (needs write access to FLAGS_TABLE, which no Lambda role has). Touches only its own attributes (`unlimited`, `set_at`): the row may also hold other
    admin-written flags (`planner_beta`, `treatment`: common/treatment_switch.py), which a put or a delete of the whole row would wipe."""
    if on:
        _flags().update_item(Key={"user_id": user_id}, UpdateExpression="SET unlimited = :t, set_at = :n", ExpressionAttributeValues={":t": True, ":n": int(time.time())})
        return
    try:
        row = _flags().update_item(Key={"user_id": user_id}, UpdateExpression="REMOVE unlimited, set_at", ConditionExpression="attribute_exists(user_id)", ReturnValues="ALL_NEW").get("Attributes") or {}
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return   # no row: nothing to switch off
        raise
    if set(row) <= {"user_id"}:   # nothing else on the row: remove it, as before
        _flags().delete_item(Key={"user_id": user_id})


def give_credits(user_id: str, credits: int, note: str = "admin") -> bool:
    """Add paid (never-expiring) credits by hand, once per call (a fresh reference each time)."""
    return grant_paid(user_id, credits, f"{note}-{uuid.uuid4().hex[:10]}", subject="admin")


def _live_buckets(user_id: str, now: float) -> List[Dict[str, Any]]:
    res = _table().query(KeyConditionExpression=Key("user_id").eq(user_id) & Key("sk").begins_with("B#"), ConsistentRead=True)
    return [b for b in sorted(res["Items"], key=lambda b: b["sk"]) if int(b["remaining"]) > 0 and int(b["expires_at"]) > now]


def next_expiry(buckets: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """R262: what ends next, from the live buckets: {"at": ISO 8601 UTC, "credits": what ends at that moment, "kind": the bucket kind (the soonest first)} or None when nothing that is held ends."""
    ending = sorted((b for b in buckets if int(b["remaining"]) > 0 and int(b["expires_at"]) < NEVER), key=lambda b: (int(b["expires_at"]), b["sk"]))
    if not ending:
        return None
    first = ending[0]
    at = int(first["expires_at"])
    return {"at": _iso(at), "credits": sum(int(b["remaining"]) for b in ending if int(b["expires_at"]) == at), "kind": first["kind"]}


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def next_free_credit(user_id: str, *, now: Optional[float] = None, tz: Optional[str] = None, meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """When the next daily free credit can be claimed, by the same rule ensure_grants applies: the user's local day (X-Timezone) AND the UTC day must both have
    moved on since the last claim, so it is the later of the next local midnight and the next UTC midnight after the last claim. The credit is added the first
    time the wallet is read or a video is started after that moment (nothing is pushed). {} when daily credits are switched off.
    {"next_free_credit_at": ISO 8601 UTC, "next_free_credits": how many, "next_daily_at": the same moment as epoch seconds (the older field)}"""
    r = rules()
    if r["daily"] <= 0:
        return {"next_daily_at": None, "next_free_credit_at": None, "next_free_credits": 0}
    now = time.time() if now is None else now
    if meta is None:
        meta = _table().get_item(Key={"user_id": user_id, "sk": "META"}).get("Item") or {}
    _, midnight = local_day(now, tz)
    at = int(max(midnight, (int(meta.get("last_daily_utc_day", 0)) + 1) * 86400.0))
    return {"next_daily_at": at, "next_free_credit_at": _iso(at), "next_free_credits": r["daily"]}


def _bucket_view(b: Dict[str, Any]) -> Dict[str, Any]:
    return {"kind": b["kind"], "remaining": int(b["remaining"]), "expires_at": int(b["expires_at"]) if int(b["expires_at"]) < NEVER else None}


def _balance_plans(user_id: str, *, now: float, tz: Optional[str], ctx: Optional[Dict[str, Any]], grant: bool = True) -> Dict[str, Any]:
    """The wallet where plans are on: the same fields as before plus `plan` (which plan, its limits, what is locked and which plan unlocks it, whether upgrading can be
    bought yet) and `free` (what the Free plan offers and whether this account can make a free video now). `grant=False` only reads (GET capabilities)."""
    cfg = plans.config()
    if grant:
        meta, ent = _ensure_grants_plans(user_id, now=now, tz=tz, ctx=ctx, ent=None)
    else:
        ent = entitlements.effective(user_id, now=now)
        meta = _table().get_item(Key={"user_id": user_id, "sk": "META"}).get("Item") or {"welcome_state": "pending"}
    live = _live_buckets(user_id, now)
    unlimited = bool(ent["unlimited"])
    r = plans.rights(ent["plan"], cfg)
    if unlimited:   # the same ceiling the dictation service applies, so what is shown is what is allowed
        r["stt_seconds_per_day"] = plans.unlimited_stt_seconds()
        r["photos_per_video"] = plans.TECHNICAL_MAX_PHOTOS   # R230: no plan cap on photos for an unlimited/test account (check_create applies the same rule)
    free = free_grants.summary(user_id, plan=ent["plan"], unlimited=unlimited, meta=meta, buckets=live, ctx=ctx, cfg=cfg, now=now)
    paid = ent["plan"] != "free"   # a paid plan (or a test account on Max's rights) has no weekly FREE window: only its own next release is shown
    allowance = {**free_grants.next_credit(meta, {**cfg, "weekly_allowance": False} if paid else cfg, now, tz), **(next_plan_release(ent, now=now) if paid else {})}
    spendable = [b for b in live if not (ent["plan"] == "free" and not unlimited and b["kind"] in free_grants.FREE_KINDS and free["reason"] in ("app_only", "not_available"))]
    return {"balance": UNLIMITED_DISPLAY if unlimited else sum(int(b["remaining"]) for b in spendable), "unlimited": unlimited, "buckets": [_bucket_view(b) for b in live],
            **allowance, "rules": rules(), "next_expiry": next_expiry(spendable),
            "plan": {**entitlements.public(ent), "limits": plans.public_limits(r), "locked": plans.locked(ent["plan"], cfg), **({"allowance": allowance} if allowance.get("next_renewal_at") else {}),
                     "plan_credits": sum(int(b["remaining"]) for b in live if b["kind"] == "plan")},
            "free_creation": free["mode"], "free": free, "can_upgrade": plans.PURCHASES_LIVE}


def balance(user_id: str, *, now: Optional[float] = None, tz: Optional[str] = None, ctx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    if plans.enabled():
        return _balance_plans(user_id, now=now, tz=tz, ctx=ctx)
    ensure_grants(user_id, now=now, tz=tz)
    live = _live_buckets(user_id, now)
    meta = _table().get_item(Key={"user_id": user_id, "sk": "META"}).get("Item") or {}
    unlimited = is_unlimited(user_id)
    return {"balance": UNLIMITED_DISPLAY if unlimited else sum(int(b["remaining"]) for b in live), "unlimited": unlimited,
            "buckets": [_bucket_view(b) for b in live],
            **next_free_credit(user_id, now=now, tz=tz, meta=meta), "rules": rules(), "next_expiry": next_expiry(live)}


def charge(user_id: str, credits: int, *, now: Optional[float] = None, tz: Optional[str] = None, ctx: Optional[Dict[str, Any]] = None, movement: Optional["ledger.Movement"] = None) -> List[Dict[str, Any]]:
    """Take `credits`, soonest-expiring first. Returns the breakdown (needed to refund exactly what was taken).
    Raises InsufficientCredits. Concurrent requests can never overspend: every bucket update is conditional on what it still holds.
    Where plans are on, a Free account's free credits are only spendable when the request passes free_grants.spend_gate (FreeNotAvailable otherwise).
    R262 `movement` (common/ledger.Movement): when the ledger is on, ONE immutable ledger row is written in the SAME transaction as the bucket updates (idempotent by the movement's id: a replay of the same video is
    charged as before and not written twice); the returned list is then a `ledger.Takes` (a plain list that remembers the movement). Off, or without `movement`: exactly what it always did."""
    now = time.time() if now is None else now
    gate = None
    mv = movement if (movement is not None and ledger.enabled()) else None
    if plans.enabled():
        meta, ent = _ensure_grants_plans(user_id, now=now, tz=tz, ctx=ctx, ent=None)
        if ent["unlimited"]:
            return _unlimited_charge(user_id, credits, mv, now, tz)
        if ent["plan"] == "free":
            gate = free_grants.spend_gate(ctx, meta, plans.config(), now)
    else:
        ensure_grants(user_id, now=now, tz=tz)
        if is_unlimited(user_id):
            return _unlimited_charge(user_id, credits, mv, now, tz)   # nothing taken, so a failed video has nothing to refund
    if mv is not None:
        ledger.sweep_expired(user_id, now=now, tz=tz)   # the credits that ended since the last movement get their "ended" row (best effort)
    ledger_tries = 0
    for _ in range(5):
        live = _live_buckets(user_id, now)
        live_all = live   # the balance AFTER a charge counts every live bucket, also the ones a Free account may not spend
        if gate is not None:
            every = sum(int(b["remaining"]) for b in live)
            live = [b for b in live if b["kind"] not in free_grants.FREE_KINDS]
            if sum(int(b["remaining"]) for b in live) < credits <= every:
                raise FreeNotAvailable(sum(int(b["remaining"]) for b in live), credits, gate)
        have = sum(int(b["remaining"]) for b in live)
        if have < credits:
            raise InsufficientCredits(have, credits)
        need, takes = credits, []
        for b in live:
            take = min(need, int(b["remaining"]))
            takes.append({"sk": b["sk"], "n": take})
            need -= take
            if need == 0:
                break
        items = [{"Update": {"TableName": _table().name, "Key": {"user_id": user_id, "sk": x["sk"]}, "UpdateExpression": "SET remaining = remaining - :n",
                             "ConditionExpression": "remaining >= :n AND expires_at > :now", "ExpressionAttributeValues": {":n": x["n"], ":now": int(now)}}} for x in takes]
        result: List[Dict[str, Any]] = takes
        if mv is not None:
            led_items, result = ledger.charge_items(user_id, mv, credits=credits, takes=takes, all_live=live_all, now=now, tz=tz)
            items = items + led_items
        try:
            _tx(items)
            return result
        except ClientError as e:
            if mv is not None:
                if _cancelled(e) and ledger.pointer(user_id, result.mid):   # the same movement was written before (a replay): charge as always, write nothing twice
                    mv = None
                    continue
                ledger_tries += 1
                if not _cancelled(e) or ledger.part_failed(e, len(takes)) or ledger_tries >= 3:   # the ledger part itself is what fails: the money moves without its row
                    logger.exception("LEDGER_TX_FAILED charge (done without the ledger row) user=%s", user_id)
                    mv = None
                    continue
            if not _cancelled(e):
                raise  # a concurrent spend changed a bucket: read again and retry
    raise InsufficientCredits(0, credits)


def _unlimited_charge(user_id: str, credits: int, mv: Optional["ledger.Movement"], now: float, tz: Optional[str]) -> List[Dict[str, Any]]:
    """An unlimited (test/staff) account takes nothing; with the ledger on its usage page still works: a row with `charged 0, would_cost N`. Best effort."""
    if mv is not None and credits > 0:
        try:
            items, _ = ledger.charge_items(user_id, mv, credits=credits, takes=[], all_live=[], now=now, tz=tz, unlimited=True)
            _tx(items)
        except Exception:   # noqa: BLE001 - a usage row must never stop a test account's video (a replay finds the pointer taken)
            logger.warning("LEDGER_UNLIMITED_ROW_NOT_WRITTEN", exc_info=True)
    return []


def refund(user_id: str, breakdown: List[Dict[str, Any]], *, now: Optional[float] = None, ret: Optional["ledger.Return"] = None, tz: Optional[str] = None) -> int:
    """Put taken credits back where they came from; if that bucket has expired meanwhile, give a 24-hour make-good instead.
    R262: when the charge was written to the ledger (`breakdown` is the `ledger.Takes` that `charge` returned, or `ret` names the charge), the return is ONE transaction: the bucket updates, the return's own ledger row, the
    rollup on the charge row and the day counters (once-only by the return's id). Otherwise, and whenever that transaction cannot be written, exactly what it always did."""
    now = time.time() if now is None else now
    if ret is None and isinstance(breakdown, ledger.Takes) and breakdown.ledgered:
        ret = ledger.Return("not_started", charge_id=breakdown.mid)
    if ret is not None and breakdown:
        done = _refund_with_ledger(user_id, breakdown, ret, now, tz)
        if done is not None:
            return done
    t, total = _table(), 0
    for x in breakdown:
        n = int(x["n"])
        try:
            t.update_item(Key={"user_id": user_id, "sk": x["sk"]}, UpdateExpression="SET remaining = remaining + :n",
                          ConditionExpression="attribute_exists(sk) AND expires_at > :now", ExpressionAttributeValues={":n": n, ":now": int(now)})
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            t.put_item(Item=_bucket(user_id, "refund", n, int(now + 86400), now))
        total += n
    return total


def _refund_with_ledger(user_id: str, breakdown: List[Dict[str, Any]], ret: "ledger.Return", now: float, tz: Optional[str]) -> Optional[int]:
    """The transactional return. Returns the credits given back, 0 when this very return was already written (a replay), or None when it could not be done this way (the caller then does the plain refund)."""
    try:
        charge_id = ret.resolved_charge_id()
        if isinstance(breakdown, ledger.Takes) and breakdown.row:
            charge = ledger.get_row(user_id, breakdown.row)
        else:
            charge = ledger.find_charge(user_id, charge_id)
        if charge is None and not ledger.enabled():
            return None   # a charge from before the ledger, and the ledger is off here: nothing to close
        total = sum(int(x["n"]) for x in breakdown)
        for _ in range(3):
            buckets = ledger._all_buckets(user_id)
            by_sk = {b["sk"]: b for b in buckets}
            items: List[Dict[str, Any]] = []
            credited: List[Dict[str, Any]] = []
            for x in breakdown:
                n, b = int(x["n"]), by_sk.get(x["sk"])
                if b is not None and int(b["expires_at"]) > now:
                    items.append({"Update": {"TableName": _table().name, "Key": {"user_id": user_id, "sk": x["sk"]}, "UpdateExpression": "SET remaining = remaining + :n",
                                             "ConditionExpression": "attribute_exists(sk) AND expires_at > :now", "ExpressionAttributeValues": {":n": n, ":now": int(now)}}})
                    credited.append({"sk": x["sk"], "n": n, "kind": b.get("kind") or ledger.kind_of_bucket(x["sk"])})
                else:   # its bucket has ended: a 24 hour make-good bucket, in the same transaction
                    mg = _bucket(user_id, "refund", n, int(now + 86400), now)
                    items.append({"Put": {"TableName": _table().name, "Item": mg}})
                    credited.append({"sk": mg["sk"], "n": n, "kind": "refund"})
            first = by_sk.get(breakdown[0]["sk"]) if breakdown else None
            led_items, rid = ledger.return_items(user_id, ret, n=total, credited=credited, all_buckets=buckets, now=now, tz=tz, charge=ledger.decode_row(charge) if charge else None,
                                                 scale=int(first.get("credit_scale") or 1) if first is not None else None)
            try:
                _tx(items + led_items)
                return total
            except ClientError as e:
                if not _cancelled(e):
                    raise
                if ledger.pointer(user_id, rid):
                    return 0   # this return is already recorded and applied
        return None
    except Exception:   # noqa: BLE001 - the money comes back even when the ledger part cannot be written
        logger.exception("LEDGER_TX_FAILED refund (done without the ledger row) user=%s", user_id)
        return None


def _keep_back(breakdown: List[Dict[str, Any]], keep: int) -> List[Dict[str, Any]]:
    """The breakdown of a charge without `keep` credits, taken from the first entries (the soonest-expiring buckets: the ones that cost the person least)."""
    out, left = [], max(0, int(keep))
    for x in breakdown:
        n = int(x["n"])
        cut = min(n, left)
        left -= cut
        if n - cut > 0:
            out.append({**x, "n": n - cut})
    return out


def refund_video(item: Dict[str, Any], keep: int = 0, reason: str = "failed") -> int:
    """Refund what a video was charged, exactly once (failed or rejected videos cost nothing). Safe to call twice. `keep` (R248, late cancels, default 0 = everything comes back): credits that are NOT
    given back (the sunk part), recorded on the row as `kept_credits`."""
    charge_json, video_id, user_id = item.get("charge"), item.get("video_id"), str(item.get("user_id") or "")
    if not charge_json or not video_id or not user_id:
        return 0
    try:
        done = boto3.resource("dynamodb").Table(os.environ["VIDEOS_TABLE"]).update_item(
            Key={"video_id": video_id}, UpdateExpression="SET refunded = :t" + (", kept_credits = :k" if keep > 0 else ""), ConditionExpression="attribute_not_exists(refunded) AND attribute_not_exists(exp_refund_at)",   # R412: a charge already returned as the one-time goodwill refund is never returned a second time
            ExpressionAttributeValues={":t": True, **({":k": int(keep)} if keep > 0 else {})}, ReturnValues="ALL_NEW")
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return 0
        raise
    breakdown = json.loads(charge_json)
    given = ((done or {}).get("Attributes") or {}).get("parts_returned_takes") or item.get("parts_returned_takes")
    if given:   # R264: a part of this charge already came back (a long video the engine dropped): only the rest is returned now (common/dropped_parts.py)
        from common import dropped_parts
        breakdown = dropped_parts.minus(breakdown, given)
    ret = ledger.Return(reason, video_id=str(video_id), attempt=int(item.get("retries") or 0)) if (ledger.enabled() or _ledgered_charge(user_id, video_id, item)) else None   # R262: closes the charge row of this attempt
    return refund(user_id, _keep_back(breakdown, keep) if keep > 0 else breakdown, ret=ret)


def _ledgered_charge(user_id: str, video_id: str, item: Dict[str, Any]) -> bool:
    """Was this attempt's charge written to the ledger? (A pointer read: a function that cannot read the knobs, the failure handlers, still closes what the launcher opened.)"""
    try:
        return ledger.pointer(user_id, ledger.Return("failed", video_id=str(video_id), attempt=int(item.get("retries") or 0)).resolved_charge_id() or "") is not None
    except Exception:   # noqa: BLE001
        return False


def grant_paid(user_id: str, credits: int, ref: str, *, now: Optional[float] = None, tz: Optional[str] = None, subject: str = "purchase") -> bool:
    """Add purchased credits once per store transaction `ref` (False when this ref was already granted). Paid credits never expire."""
    now = time.time() if now is None else now
    ensure_grants(user_id, now=now, tz=tz)
    tn = _table().name
    paid_sk = f"B#{NEVER:010d}#paid#main"
    try:
        _tx([*ledger.grant_items(user_id, kind="paid", subject=subject, credits=credits, sk=paid_sk, now=now, tz=tz, mid=f"g-ref-{ref}"),
             {"Put": {"TableName": tn, "Item": {"user_id": user_id, "sk": f"REF#{ref}", "credits": credits, "at": int(now)}, "ConditionExpression": "attribute_not_exists(user_id)"}},
             {"Update": {"TableName": tn, "Key": {"user_id": user_id, "sk": f"B#{NEVER:010d}#paid#main"},
                         "UpdateExpression": "ADD remaining :n, granted :n SET kind = :k, expires_at = :e, created_at = if_not_exists(created_at, :now)" + (", credit_scale = :sc" if plans.credit_scale() != 1 else ""),
                         "ExpressionAttributeValues": {":n": credits, ":k": "paid", ":e": NEVER, ":now": int(now), **({":sc": plans.credit_scale()} if plans.credit_scale() != 1 else {})}}}])
        return True
    except ClientError as e:
        if _cancelled(e):
            return False
        raise


def claw_back_paid(user_id: str, credits: int, ref: str, *, now: Optional[float] = None, tz: Optional[str] = None, subject: str = "refund_adjustment") -> Tuple[int, int, bool]:
    """R279: the inverse of grant_paid. Remove up to `credits` from the never-expiring `paid` bucket after a refund or a dispute, once per `ref`. A balance never goes below zero: what is
    already spent is the SHORTFALL. Returns (removed, shortfall, applied); `applied` False when this ref was done before (nothing changes, so a replayed event cannot take twice).
    One transaction writes the marker (REF#clawback#<ref>), the bucket change and, when the ledger is on, one row `type: grant, credits: -n, subject: refund_adjustment`."""
    now = time.time() if now is None else now
    credits = max(0, int(credits))
    tn, paid_sk = _table().name, f"B#{NEVER:010d}#paid#main"
    marker = {"Put": {"TableName": tn, "Item": {"user_id": user_id, "sk": f"REF#clawback#{ref}", "credits": credits, "at": int(now)}, "ConditionExpression": "attribute_not_exists(user_id)"}}
    row = _table().get_item(Key={"user_id": user_id, "sk": paid_sk}, ConsistentRead=True).get("Item")
    have = int((row or {}).get("remaining") or 0)
    take = min(credits, have)
    items: List[Dict[str, Any]] = [marker]
    if take > 0:
        items.append({"Update": {"TableName": tn, "Key": {"user_id": user_id, "sk": paid_sk}, "UpdateExpression": "ADD remaining :n", "ConditionExpression": "remaining >= :t",
                                 "ExpressionAttributeValues": {":n": -take, ":t": take}}})
        items += ledger.clawback_items(user_id, credits=take, sk=paid_sk, now=now, tz=tz, subject=subject, mid=f"c-ref-{ref}")
    try:
        _tx(items)
        return take, credits - take, True
    except ClientError as e:
        if not _cancelled(e):
            raise
    if _table().get_item(Key={"user_id": user_id, "sk": f"REF#clawback#{ref}"}, ConsistentRead=True).get("Item"):
        return 0, 0, False
    return claw_back_paid(user_id, credits, ref, now=now, tz=tz, subject=subject)   # the balance changed under us (a video was charged between the read and the write): read again, once more
