"""The digest's rows (R247): ONE row per digest in the digest stack's own jobs table, keyed by the digest id (= the cache key, per person). It is a job row of lv/jobs.py (the stage functions and the cost ledger work on it unchanged)
with the digest's own fields, and it carries NO `user_id` attribute (the owner is `owner`), so it is in no list of a person's jobs.

  state     queued -> running -> ready | failed | refused        (a ready row is the cache entry; `expires_at` / `ttl` say when it goes)
  owner, source {kind, ref, size_bytes, duration_s, etag}, key (the original: `orig/<user>/<id>` of the lv upload bucket or `v/<user>/...` of My media), light, duration_s, has_audio,
  attempts, execution_arn, digest_key (S3), moments, tokens, code / reason (a failure or a refusal), cost (c_digest), slot (True while the row holds one of the global concurrency slots), reserved_micros + day (the daily money reservation)

What is guarded here, each with ONE conditional write (so any number of concurrent callers see the same answer):
  claim()          idempotent start: the first caller creates the row, the others JOIN it; a ready digest is a cache hit; a failed one is restarted at most MAX_ATTEMPTS times (never a retry loop on paid work)
  take_slot()      global concurrency: at most `limit` digests run at once, whatever the number of sources asked for; the rest wait in the queue
  reserve_budget() the daily money ceilings, global and per person (knobs DIGEST_GLOBAL_DAILY_USD, DIGEST_USER_DAILY_USD): the worst case of a digest is reserved BEFORE it is queued, settled to the real cost when it ends
"""
import os
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from lv import digest as D, jobs

MAX_ATTEMPTS = 3
RETRY_AFTER_S = 120
NON_RETRYABLE = {"LvUnreadable", "LvSourceMissing", "LvLibrarySourceMissing", "DigestRefused", "DigestTooLong", "DigestTooBig", "CostHardCapExceeded", "DigestBlocked"}
SLOT_ROW = "DIGACTIVE"
OPEN_STATES = ("queued", "running")


def now_iso(t: Optional[float] = None) -> str:
    return datetime.fromtimestamp(time.time() if t is None else t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _micros(usd: float) -> int:
    return int(round(float(usd) * 1_000_000))


def _code(e: Exception) -> str:
    return getattr(e, "response", {}).get("Error", {}).get("Code", "")


def global_daily_usd() -> float:
    """The day's money ceiling for ALL digests of ALL accounts (USD; 0 = none): the stack's setting (env DIGEST_GLOBAL_DAILY_USD, `-c lvdDailyUsd`), which the owner can LOWER at run time with a number `digest_global_daily_usd` in the ops
    item of the flags table (the same item as the kill switches; read once a minute; it can only restrict, like every switch there: a larger value is ignored)."""
    try:
        env = float(os.environ.get("DIGEST_GLOBAL_DAILY_USD", "5"))
    except ValueError:
        env = 5.0
    try:
        from common import ops_switches
        v = ops_switches.state().get("digest_global_daily_usd")
        if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) and float(v) >= 0 and (env <= 0 or float(v) < env):
            return float(v)
    except Exception:   # noqa: BLE001 - fails open, like every switch
        pass
    return env


def user_daily_usd() -> float:
    try:
        return float(os.environ.get("DIGEST_USER_DAILY_USD", "3"))
    except ValueError:
        return 3.0


def max_active() -> int:
    try:
        return max(1, int(os.environ.get("DIGEST_MAX_ACTIVE", "8")))
    except ValueError:
        return 8


# ------------------------------------------------------------------------------------------------ rows
def new_row(did: str, owner: str, ident: Dict[str, Any], key: str, *, duration_s: float, has_audio: Optional[bool], width: int = 0, height: int = 0, codec: str = "", light: Optional[bool], now: Optional[float] = None,
            est_usd: float = 0.0, words: bool = False) -> Dict[str, Any]:
    t = time.time() if now is None else now
    minutes = max(float(duration_s or 0.0), 1.0) / 60.0
    cap = D.cap_usd(max(float(duration_s or 0.0), 1.0))
    v = {"video_id": "v1", "key": key, "minutes": minutes, "credits": 0, "has_audio": bool(has_audio), "size_bytes": int(ident.get("size_bytes") or 0), "cls": "1080p_h264"}
    row = jobs.new_row(did, owner, [v], prompt="", target_s=None, language="", app_language="", mixed_languages=False, render=False, locale="en", credits=0, credit_mode="off", cap_usd=cap, now=t)
    row.pop("user_id", None)   # not a customer job: no entry in the by_user list of the jobs table
    row.update(kind="digest", owner=owner, source={k: (Decimal(str(x)) if isinstance(x, float) else x) for k, x in ident.items()}, key=key, light=light if light is not None else None, duration_s=Decimal(str(round(float(duration_s or 0), 2))),
               has_audio=bool(has_audio), width=int(width or 0), height=int(height or 0), codec=str(codec or ""), attempts=1, last_start_at=now_iso(t), est_usd=Decimal(str(round(est_usd, 5))), version=D.VERSION,
               ttl=int(t) + (D.CACHE_DAYS + 2) * 86400)
    if light is None:
        row.pop("light")
    if words:   # R314: this digest keeps the spoken words (`words.json`) and transcribes without the speech gate; absent on every other row
        row["words"] = True
    return row


def get(t: Any, did: str) -> Optional[Dict[str, Any]]:
    return jobs.get(t, did)


def _expired(row: Dict[str, Any], now: float) -> bool:
    exp = str(row.get("expires_at") or "")
    return bool(exp) and exp <= now_iso(now)


def is_cached(row: Optional[Dict[str, Any]], now: Optional[float] = None) -> bool:
    """True when a start would be answered from the cache (`claim` says `cached`): a ready digest that has not expired."""
    return bool(row) and row.get("state") == "ready" and not _expired(row, time.time() if now is None else now)


def is_free(row: Optional[Dict[str, Any]], now: Optional[float] = None) -> bool:
    """True when a start would cost nothing new for this existing row: a fresh ready digest, a run in progress (join it), a refusal, or a failure that will not be tried again now. (No row, an expired one, or a failure that may be
    retried is NOT free: it needs the day's money reserved first.)"""
    n = time.time() if now is None else now
    if not row:
        return False
    st = row.get("state")
    if st == "ready":
        return not _expired(row, n)
    if st in OPEN_STATES or st == "refused":
        return True
    if st == "failed":
        return str(row.get("code") or "") in NON_RETRYABLE or int(row.get("attempts") or 1) >= MAX_ATTEMPTS or str(row.get("finished_at") or "") > now_iso(n - RETRY_AFTER_S)
    return True


def claim(t: Any, row: Dict[str, Any], now: Optional[float] = None) -> Tuple[str, Dict[str, Any]]:
    """Idempotent start. -> (action, row): `started` (created now: the caller queues it), `joined` (queued or running: nothing to do), `cached` (ready and not expired: free), `restarted` (failed or expired: queued again, attempt n+1: the
    caller queues it), `failed` (failed for good, or out of attempts, or too soon after the last failure), `refused` (the source was refused by the safety check: terminal, cached like a result)."""
    n = time.time() if now is None else now
    if jobs.put_new(t, row):
        return "started", row
    cur = get(t, row["job_id"]) or {}
    st = cur.get("state")
    if st == "ready" and not _expired(cur, n):
        return "cached", cur
    if st in OPEN_STATES:
        return "joined", cur
    if st == "refused":
        return "refused", cur
    if st == "ready":   # expired, the TTL has not removed it yet: build it again
        return _restart(t, cur, n, "ready")
    if st == "failed":
        if str(cur.get("code") or "") in NON_RETRYABLE or int(cur.get("attempts") or 1) >= MAX_ATTEMPTS:
            return "failed", cur
        if str(cur.get("finished_at") or "") > now_iso(n - RETRY_AFTER_S):
            return "failed", cur
        return _restart(t, cur, n, "failed")
    return "joined", cur


def _restart(t: Any, cur: Dict[str, Any], n: float, was: str) -> Tuple[str, Dict[str, Any]]:
    attempts = int(cur.get("attempts") or 1)
    try:
        t.update_item(Key={"job_id": cur["job_id"]}, UpdateExpression="SET #s = :q, stage = :q, attempts = :n, last_start_at = :now, committed_micros = :z, usd_transcribe_micros = :z, usd_bedrock_micros = :z, usd_compute_micros = :z, "
                      "vids.v1 = :v REMOVE settled, finished_at, code, reason, execution_arn, digest_key, slot, expires_at, cost, poster_prefix, words_key",
                      ConditionExpression="#s = :was AND attempts = :old", ExpressionAttributeNames={"#s": "state"},
                      ExpressionAttributeValues={":q": "queued", ":n": attempts + 1, ":now": now_iso(n), ":z": 0, ":was": was, ":old": attempts, ":v": {"stage": "queued", "pct": 0, "status": "queued"}})
    except Exception as e:   # noqa: BLE001
        if _code(e) == "ConditionalCheckFailedException":   # somebody else restarted it first: join them
            return "joined", get(t, cur["job_id"]) or cur
        raise
    return "restarted", get(t, cur["job_id"]) or cur


def mark_running(t: Any, did: str, arn: str) -> None:
    jobs.set_job(t, did, execution_arn=arn, state="running", stage="queued")


def finish_ready(t: Any, did: str, *, digest_key: str, moments: int, tokens: int, cost: Dict[str, Any], light: bool, degraded: bool, has_speech: bool, language: str, duration_s: float, poster_prefix: str,
                 now: Optional[float] = None) -> None:
    n = time.time() if now is None else now
    t.update_item(Key={"job_id": did}, UpdateExpression="SET #s = :r, stage = :d, settled = :t, finished_at = :f, expires_at = :e, digest_key = :k, moments = :m, tokens = :tk, light = :l, degraded = :dg, has_speech = :hs, "
                  "#lang = :lg, duration_s = :du, poster_prefix = :pp, #c = :c, vids.v1.#st = :ready, vids.v1.pct = :h",
                  ExpressionAttributeNames={"#s": "state", "#c": "cost", "#st": "status", "#lang": "language"},
                  ExpressionAttributeValues={":r": "ready", ":d": "done", ":t": True, ":f": now_iso(n), ":e": now_iso(n + D.CACHE_DAYS * 86400), ":k": digest_key, ":m": int(moments), ":tk": int(tokens), ":l": bool(light), ":dg": bool(degraded),
                                             ":hs": bool(has_speech), ":lg": language or "", ":du": Decimal(str(round(float(duration_s), 2))), ":pp": poster_prefix, ":c": _dec(cost), ":ready": "done", ":h": 100})


def finish_failed(t: Any, did: str, code: str, *, refused: bool = False, reason: str = "", now: Optional[float] = None) -> None:
    n = time.time() if now is None else now
    t.update_item(Key={"job_id": did}, UpdateExpression="SET #s = :s, stage = :g, settled = :t, finished_at = :f, code = :c, reason = :r, vids.v1.#st = :vs",
                  ExpressionAttributeNames={"#s": "state", "#st": "status"},
                  ExpressionAttributeValues={":s": "refused" if refused else "failed", ":g": "failed", ":t": True, ":f": now_iso(n), ":c": code[:80], ":r": reason[:200], ":vs": "failed"})


def _dec(v: Any) -> Any:
    if isinstance(v, float):
        return Decimal(str(round(v, 6)))
    if isinstance(v, dict):
        return {k: _dec(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_dec(x) for x in v]
    return v


def num(v: Any) -> Any:
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, dict):
        return {k: num(x) for k, x in v.items()}
    if isinstance(v, list):
        return [num(x) for x in v]
    return v


def status_view(row: Dict[str, Any], *, cached: bool = False, now: Optional[float] = None) -> Dict[str, Any]:
    """What the caller sees of a digest: id, status, stage, light, and when ready the moments, tokens, gist, expiry and the c_digest cost. `charge_usd` is what THIS request cost (0 for a cache hit or a join); `cost` is what the
    digest cost when it was made. Never a bucket key or a model name."""
    st = str(row.get("state") or "queued")
    out: Dict[str, Any] = {"digest_id": row["job_id"], "status": st, "stage": str((row.get("vids") or {}).get("v1", {}).get("stage") or row.get("stage") or "queued"), "pct": int(num((row.get("vids") or {}).get("v1", {}).get("pct") or 0))}
    if "light" in row:
        out["light"] = bool(row["light"])
    if st == "ready":
        out.update(moments=int(num(row.get("moments") or 0)), tokens=int(num(row.get("tokens") or 0)), has_speech=bool(row.get("has_speech")), language=row.get("language") or "", duration_s=num(row.get("duration_s") or 0),
                   expires_at=row.get("expires_at"), degraded=bool(row.get("degraded")), cost=num(row.get("cost") or {}))
    if st in ("failed", "refused"):
        out.update(code=str(row.get("code") or ""), **({"reason": str(row.get("reason") or "")} if row.get("reason") else {}), retryable=(st == "failed" and str(row.get("code") or "") not in NON_RETRYABLE and int(num(row.get("attempts") or 1)) < MAX_ATTEMPTS))
    if row.get("words") is True:   # R314: only on a digest asked with `words`
        out["words"] = bool(row.get("words_key")) if st == "ready" else True
    if st in OPEN_STATES:
        out["cost_so_far_usd"] = round(float(num(row.get("committed_micros") or 0)) / 1e6, 5)
    out["cached"] = bool(cached)
    return out


# ------------------------------------------------------------------------------------------------ global concurrency
def take_slot(t: Any, did: str, limit: Optional[int] = None) -> bool:
    """One of the `limit` concurrent-digest slots, taken for this digest (False when all are in use). The row's `slot` flag makes a second call for the same digest a no-op that answers True."""
    lim = max_active() if limit is None else int(limit)
    try:
        t.update_item(Key={"job_id": did}, UpdateExpression="SET slot = :t", ConditionExpression="attribute_exists(job_id) AND attribute_not_exists(slot)", ExpressionAttributeValues={":t": True})
    except Exception as e:   # noqa: BLE001
        if _code(e) == "ConditionalCheckFailedException":
            return bool((get(t, did) or {}).get("slot"))   # already holds one (a redelivered message): fine; the row is gone: no
        raise
    try:
        t.update_item(Key={"job_id": SLOT_ROW}, UpdateExpression="ADD n :one SET #t = :ttl", ConditionExpression="attribute_not_exists(n) OR n < :lim", ExpressionAttributeNames={"#t": "ttl"},
                      ExpressionAttributeValues={":one": 1, ":lim": lim, ":ttl": int(time.time()) + 30 * 86400})
        return True
    except Exception as e:   # noqa: BLE001
        if _code(e) == "ConditionalCheckFailedException":
            t.update_item(Key={"job_id": did}, UpdateExpression="REMOVE slot")   # none free: give the flag back, the message waits
            return False
        raise


def give_slot(t: Any, did: str) -> bool:
    """Gives the digest's slot back, once (the flag is removed by a conditional write; a second call, or a digest that holds none, does nothing)."""
    try:
        t.update_item(Key={"job_id": did}, UpdateExpression="REMOVE slot", ConditionExpression="attribute_exists(slot)")
    except Exception as e:   # noqa: BLE001
        if _code(e) == "ConditionalCheckFailedException":
            return False
        raise
    try:
        t.update_item(Key={"job_id": SLOT_ROW}, UpdateExpression="ADD n :m", ConditionExpression="n > :z", ExpressionAttributeValues={":m": -1, ":z": 0})
    except Exception:   # noqa: BLE001
        pass
    return True


def active_count(t: Any) -> int:
    return int((t.get_item(Key={"job_id": SLOT_ROW}, ConsistentRead=True).get("Item") or {}).get("n", 0))


# ------------------------------------------------------------------------------------------------ money
def day_of(now: Optional[float] = None) -> str:
    return datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).strftime("%Y%m%d")


def _add(t: Any, key: str, micros: int, ceiling: Optional[int], now: float) -> None:
    kw: Dict[str, Any] = {}
    vals: Dict[str, Any] = {":n": micros, ":ttl": int(now) + 3 * 86400}
    if ceiling is not None:
        kw["ConditionExpression"] = "attribute_not_exists(micros) OR micros <= :room"
        vals[":room"] = ceiling - micros
    t.update_item(Key={"job_id": key}, UpdateExpression="ADD micros :n SET #t = :ttl", ExpressionAttributeNames={"#t": "ttl"}, ExpressionAttributeValues=vals, **kw)


def reserve_budget(t: Any, owner: str, usd: float, now: Optional[float] = None) -> Optional[str]:
    """Reserves the worst case of ONE digest against today's global ceiling and the person's. -> None when reserved, else which ceiling stopped it: `global` or `user`. Both counters are conditional writes, so any number of parallel
    starts cannot pass them together; a ceiling of 0 means none."""
    n = time.time() if now is None else now
    day, m = day_of(n), _micros(usd)
    g, u = _micros(global_daily_usd()), _micros(user_daily_usd())
    if g > 0 and m > g:   # a single digest that alone passes the ceiling (the counter does not exist yet on the first start of the day, and a missing counter passes the condition below)
        return "global"
    if u > 0 and m > u:
        return "user"
    try:
        _add(t, f"DIGDAY#{day}", m, g if g > 0 else None, n)
    except Exception as e:   # noqa: BLE001
        if _code(e) == "ConditionalCheckFailedException":
            return "global"
        raise
    try:
        _add(t, f"DIGDAYU#{owner}#{day}", m, u if u > 0 else None, n)
    except Exception as e:   # noqa: BLE001
        _add(t, f"DIGDAY#{day}", -m, None, n)
        if _code(e) == "ConditionalCheckFailedException":
            return "user"
        raise
    return None


def settle_budget(t: Any, owner: str, day: str, reserved_usd: float, actual_usd: float, now: Optional[float] = None) -> None:
    """The digest ended: the reservation becomes what was really spent (no condition: the money is spent; at most one digest over)."""
    n = time.time() if now is None else now
    delta = _micros(actual_usd) - _micros(reserved_usd)
    if delta:
        _add(t, f"DIGDAY#{day}", delta, None, n)
        _add(t, f"DIGDAYU#{owner}#{day}", delta, None, n)


def spent_today(t: Any, now: Optional[float] = None) -> float:
    return float((t.get_item(Key={"job_id": f"DIGDAY#{day_of(now)}"}).get("Item") or {}).get("micros", 0)) / 1e6
