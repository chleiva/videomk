"""The credits LEDGER (R262, docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md): ONE immutable row per credit movement, written in the SAME DynamoDB transaction as the wallet change.

Everything lives in the existing wallet table (HASH user_id, RANGE sk), in the person's own partition, so deleting the account (common/deletion.step_wallet deletes the whole partition) deletes it, and no query can ever
cross to another person:

  L#<epoch_ms 13 digits>#<movement id>   the movement row. Newest first = one Query, ScanIndexForward=False. TTL `ttl` = written + `ledger_retention_months` (25).
  LI#<movement id>                       a pointer {row: <the L# sort key>}: lookup of a row by its movement id (and by video id: `c-<video_id>`), and the ONCE-ONLY guard (a conditional put in the same transaction:
                                         a replay with the same id can never write a second row nor a second return).
  D#<local day>#s<scale>                 day counters (ADD in the same transaction): credits used / returned by category, videos, minutes, would-cost for unlimited accounts. A month is at most 31 reads.

Movement ids are deterministic where a retry must not double-write: `c-<video_id>` (a charge; `-r<n>` for the n-th "Try again" attempt), `r-<charge id>[-<suffix>]` (a return), `g-<bucket>` (a grant), `x-<bucket>` (an expiry).
A return is its own immutable row AND updates a small rollup on the charge row (`returned`, `rets`, `status`) in the same transaction, so the Activity list shows ONE row per video with what came back on it.

DARK: everything here is a no-op unless the knob `ledger_on` is true (or env LEDGER_ON=1), except that a RETURN is ledgered whenever the charge it returns was (the pointer exists), so a function that cannot read the knobs
(the failure handlers) still closes what the launcher opened. The ledger never blocks money: a charge or a refund whose ledger part cannot be written is done without it and logged (LEDGER_TX_FAILED).
No free text from the person is ever stored here (the title is joined from the video row at read time: docs section "Privacy").
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Tuple

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from common import plans

logger = logging.getLogger()

ROW, POINTER, DAY = "L#", "LI#", "D#"
CATEGORIES = ("video", "sources", "items", "edit", "summary")
EXPIRY_ROW_KINDS = ("signup", "weekly", "plan", "refund", "paid")   # a daily credit (plans off) that ends every night is not a row
FULL_REASONS = ("failed", "not_started", "refused", "start_failed")   # a full return for these makes the chip "Returned"; a cancel makes it "Stopped"
STOP_REASONS = ("cancelled", "window_cancel")
RETURN_REASONS = FULL_REASONS + STOP_REASONS + ("lower_use", "part_dropped", "make_good", "experimental_refund", "illustrations_unused")   # R533: the unused part of the illustrations line (common/illustrations_refund.py)
GOODWILL_REASONS = ("experimental_refund",)   # R277: the video stays made and shown; the return is a goodwill refund (the day counter keeps the video)
MONTH_SECONDS = int(30.5 * 86400)
NEVER = 9_999_999_999


# ------------------------------------------------------------------------------------------------ switches and small helpers
def enabled(cfg: Optional[Dict[str, Any]] = None) -> bool:
    """Is the ledger written? Env LEDGER_ON (1/0) wins (tests, a function that cannot read the knobs), else the plans knob `ledger_on`. Never raises."""
    env = os.environ.get("LEDGER_ON")
    if env in ("1", "0"):
        return env == "1"
    try:
        return bool((plans.config() if cfg is None else cfg).get("ledger_on"))
    except Exception:   # noqa: BLE001
        return False


def _table():
    return boto3.resource("dynamodb").Table(os.environ["WALLET_TABLE"])


def _tn() -> str:
    return os.environ["WALLET_TABLE"]


def _d(x: Any) -> Decimal:
    return Decimal(str(round(float(x), 4)))


def _ttl(now: float, cfg: Optional[Dict[str, Any]] = None) -> int:
    try:
        months = int((plans.config() if cfg is None else cfg).get("ledger_retention_months", 25))
    except Exception:   # noqa: BLE001
        months = 25
    return int(now) + months * MONTH_SECONDS


def row_sk(at_ms: int, mid: str) -> str:
    return f"{ROW}{int(at_ms):013d}#{mid}"


def kind_of_bucket(sk: str) -> str:
    """`B#<expiry>#<kind>#<name>` -> kind."""
    parts = str(sk).split("#")
    return parts[2] if len(parts) > 3 else "unknown"


def _local_day(now: float, tz: Optional[str]) -> str:
    from common import wallet
    return wallet.local_day(now, tz)[0]


def category_of(line_key: str) -> str:
    return {"sources": "sources", "items": "items"}.get(line_key, "video")


def allocate(mv_lines: List[Dict[str, Any]], rounding: float, amount: float, subject: str) -> Dict[str, Decimal]:
    """Split `amount` credits over the categories in proportion to a charge's lines (the rounding line goes to the video part). Exact to 4 decimals and always adds up to `amount`."""
    weights: Dict[str, float] = {}
    for ln in mv_lines or []:
        weights[category_of(ln.get("key", ""))] = weights.get(category_of(ln.get("key", "")), 0.0) + float(ln.get("credits") or 0)
    if rounding:
        weights["video"] = weights.get("video", 0.0) + float(rounding)
    if subject in ("edit", "summary") or not weights or sum(weights.values()) <= 0:
        return {subject if subject in CATEGORIES else "video": _d(amount)}
    total = sum(weights.values())
    out: Dict[str, Decimal] = {}
    left = _d(amount)
    names = [k for k in weights if weights[k] > 0]
    for i, k in enumerate(names):
        part = left if i == len(names) - 1 else _d(float(amount) * weights[k] / total)
        out[k] = part
        left -= part
    return out


# ------------------------------------------------------------------------------------------------ what a movement says
class Movement:
    """What the caller knows about the credits it is about to take: the price lines of the quote, the video, the request id. Plain data; `from_price` builds it from `common.pricing.price()`."""

    def __init__(self, subject: str = "video", *, video_id: Optional[str] = None, job_id: Optional[str] = None, client_request_id: Optional[str] = None, attempt: int = 0, edit: Optional[int] = None,
                 lines: Optional[List[Dict[str, Any]]] = None, rounding: float = 0.0, quoted: Optional[int] = None, minutes: Optional[int] = None, resolution: Optional[str] = None,
                 model: Optional[str] = None, scale: Optional[int] = None, rates_version: Optional[str] = None, attachments: Optional[int] = None, would_cost: Optional[int] = None):
        self.subject, self.video_id, self.job_id, self.client_request_id, self.attempt = subject, video_id, job_id, client_request_id, int(attempt or 0)
        self.edit = edit   # the n-th paid edit of a finished video (the next slice: edit pricing): its charge id is `c-e-<video>-<n>`, never the id of a "Try again" attempt
        self.lines, self.rounding, self.quoted, self.minutes, self.resolution = lines, rounding, quoted, minutes, resolution
        self.model, self.scale, self.rates_version, self.attachments, self.would_cost = model, scale, rates_version, attachments, would_cost

    @classmethod
    def from_price(cls, result: Dict[str, Any], subject: str = "video", **kw: Any) -> "Movement":
        return cls(subject, lines=result.get("lines"), rounding=float(result.get("rounding") or 0), quoted=int(result.get("total") or result.get("credits") or 0), minutes=(result.get("inputs") or {}).get("minutes"),
                   model=result.get("model"), scale=result.get("scale"), rates_version=result.get("rates_version"), attachments=(result.get("inputs") or {}).get("attachments"), **kw)

    def charge_id(self) -> str:
        if self.video_id and self.edit is not None:
            return f"c-e-{self.video_id}-{int(self.edit)}"
        if self.video_id and self.job_id:
            base = f"c-lv-{self.job_id}-{self.video_id}"
        elif self.video_id:
            base = f"c-{self.video_id}"
        else:
            return f"c-{uuid.uuid4().hex[:20]}"
        return base + (f"-r{self.attempt}" if self.attempt else "")


class Takes(list):
    """The list of buckets a charge took (what `wallet.charge` always returned), with what the ledger needs to close the movement later: `mid` (the charge's id), `row` (its sort key), `ledgered`. A plain list to every caller and to
    json.dumps; after a JSON round trip the attributes are gone and the return finds the charge by its pointer (`find_charge`)."""
    mid: Optional[str] = None
    row: Optional[str] = None
    ledgered: bool = False
    credits: int = 0


class Return:
    """How a return is to be recorded: which charge it belongs to (`charge_id`), why (`reason`), and `suffix` for a second return of the same charge."""

    def __init__(self, reason: str, charge_id: Optional[str] = None, suffix: str = "", video_id: Optional[str] = None, attempt: int = 0):
        self.reason, self.charge_id, self.suffix, self.video_id, self.attempt = reason if reason in RETURN_REASONS else "failed", charge_id, suffix, video_id, int(attempt or 0)

    def resolved_charge_id(self) -> Optional[str]:
        if self.charge_id:
            return self.charge_id
        if self.video_id:
            return f"c-{self.video_id}" + (f"-r{self.attempt}" if self.attempt else "")
        return None


# ------------------------------------------------------------------------------------------------ the day counter
def _day_item(user: str, day: str, scale: int, now: float, add: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One `Update` item ADDing to the day counters of (day, scale); None when there is nothing to add."""
    add = {k: v for k, v in add.items() if v not in (0, Decimal(0), None)}
    if not add:
        return None
    names, values, parts = {}, {":s": int(scale), ":t": _ttl(now), ":d": day}, []
    for i, (k, v) in enumerate(sorted(add.items())):
        names[f"#a{i}"] = k
        values[f":a{i}"] = _d(v) if isinstance(v, float) or isinstance(v, Decimal) else int(v)
        parts.append(f"#a{i} :a{i}")
    names["#ttl"] = "ttl"
    return {"Update": {"TableName": _tn(), "Key": {"user_id": user, "sk": f"{DAY}{day}#s{int(scale)}"}, "UpdateExpression": "ADD " + ", ".join(parts) + " SET #ttl = :t, #day = :d, #scale = :s",
                       "ExpressionAttributeNames": {**names, "#day": "day", "#scale": "scale"}, "ExpressionAttributeValues": values}}


def _pointer_put(user: str, mid: str, sk: str, now: float) -> Dict[str, Any]:
    return {"Put": {"TableName": _tn(), "Item": {"user_id": user, "sk": f"{POINTER}{mid}", "row": sk, "at": int(now), "ttl": _ttl(now)}, "ConditionExpression": "attribute_not_exists(user_id)"}}


def pointer(user: str, mid: str) -> Optional[str]:
    """The sort key of the row of movement `mid` (strongly consistent), or None."""
    it = _table().get_item(Key={"user_id": user, "sk": f"{POINTER}{mid}"}, ConsistentRead=True).get("Item")
    return str(it["row"]) if it else None


def get_row(user: str, sk: str) -> Optional[Dict[str, Any]]:
    return _table().get_item(Key={"user_id": user, "sk": sk}, ConsistentRead=True).get("Item")


def find_charge(user: str, charge_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """The charge row of movement `charge_id` (a pointer read and a row read), or None."""
    if not charge_id:
        return None
    sk = pointer(user, charge_id)
    return get_row(user, sk) if sk else None


def _balances(all_live: Iterable[Dict[str, Any]], takes: Iterable[Dict[str, Any]] = (), plus: Iterable[Dict[str, Any]] = ()) -> Tuple[int, Dict[str, int]]:
    """(the total after, per kind after): the live buckets as they were read, minus what a charge took, plus what a return or grant gives."""
    rem = {str(b["sk"]): int(b["remaining"]) for b in all_live}
    kinds = {str(b["sk"]): str(b.get("kind") or kind_of_bucket(str(b["sk"]))) for b in all_live}
    for x in takes:
        rem[x["sk"]] = rem.get(x["sk"], 0) - int(x["n"])
    for x in plus:
        rem[x["sk"]] = rem.get(x["sk"], 0) + int(x["n"])
        kinds.setdefault(x["sk"], x.get("kind") or kind_of_bucket(x["sk"]))
    per: Dict[str, int] = {}
    for sk, n in rem.items():
        if n > 0:
            per[kinds.get(sk) or kind_of_bucket(sk)] = per.get(kinds.get(sk) or kind_of_bucket(sk), 0) + n
    return sum(per.values()), per


def part_failed(e: ClientError, n_before: int) -> bool:
    """Did a cancelled transaction fail in its LEDGER items (those after the first `n_before`: the wallet's own) rather than on a bucket? Reads `CancellationReasons` (one per item, in order); unknown = False."""
    reasons = e.response.get("CancellationReasons") or []
    return any(str((r or {}).get("Code") or "None") not in ("None", "") for r in reasons[n_before:])


# ------------------------------------------------------------------------------------------------ writing: a charge
def charge_items(user: str, mv: Movement, *, credits: int, takes: List[Dict[str, Any]], all_live: List[Dict[str, Any]], now: float, tz: Optional[str], unlimited: bool = False) -> Tuple[List[Dict[str, Any]], Takes]:
    """The transaction items of a CHARGE (to be added to the bucket updates of `wallet.charge`) and the `Takes` that remembers the movement. `unlimited`: nothing is taken, the row says `charged 0, would_cost N`."""
    scale = int(mv.scale or plans.credit_scale())
    mid = mv.charge_id()
    at_ms = int(now * 1000)
    sk = row_sk(at_ms, mid)
    day = _local_day(now, tz)
    total_after, per_kind = _balances(all_live, takes)
    row: Dict[str, Any] = {"user_id": user, "sk": sk, "mid": mid, "type": "charge", "subject": mv.subject, "at": int(now), "at_ms": at_ms, "day": day, "credits": 0 if unlimited else -int(credits),
                           "committed": int(credits), "scale": scale, "status": "not_charged" if unlimited else "making", "ttl": _ttl(now)}
    if not unlimited:
        row.update({"bal": total_after, "bal_kinds": json.dumps(per_kind, separators=(",", ":")), "buckets": json.dumps([{"kind": kind_of_bucket(x["sk"]), "n": int(x["n"])} for x in takes], separators=(",", ":"))})
    else:
        row["would_cost"] = int(credits)
    for k, v in (("video_id", mv.video_id), ("job_id", mv.job_id), ("crid", mv.client_request_id), ("model", mv.model), ("rates_version", mv.rates_version), ("res", mv.resolution)):
        if v:
            row[k] = str(v)
    if mv.minutes is not None:
        row["minutes"] = int(mv.minutes)
    if mv.attachments is not None:
        row["attachments"] = int(mv.attachments)
    if mv.lines is not None:
        row["lines"] = json.dumps(mv.lines, separators=(",", ":"))
        row["rounding"] = _d(mv.rounding)
    if mv.quoted is not None:
        row["quoted"] = int(mv.quoted)
    cats = allocate(mv.lines or [], mv.rounding, credits, mv.subject)
    add: Dict[str, Any] = {("would" if unlimited else "used"): int(credits)}
    if not unlimited:
        add.update({f"u_{k}": v for k, v in cats.items()})
    else:
        add.update({f"w_{k}": v for k, v in cats.items()})
    if mv.subject == "video":
        add.update({"videos": 1, "minutes": int(mv.minutes or 0)})
    elif mv.subject == "edit":
        add.update({"edits": 1})
    items = [{"Put": {"TableName": _tn(), "Item": row}}, _pointer_put(user, mid, sk, now)]
    di = _day_item(user, day, scale, now, add)
    if di:
        items.append(di)
    t = Takes(takes)
    t.mid, t.row, t.ledgered, t.credits = mid, sk, True, int(credits)
    return items, t


# ------------------------------------------------------------------------------------------------ writing: a return
def status_after(reason: str, returned_total: int, committed: int, current: str) -> str:
    if reason in STOP_REASONS:
        return "stopped"
    if reason in FULL_REASONS and returned_total >= committed:
        return "returned"
    return current


def return_items(user: str, ret: Return, *, n: int, credited: List[Dict[str, Any]], all_buckets: List[Dict[str, Any]], now: float, tz: Optional[str],
                 charge: Optional[Dict[str, Any]], scale: Optional[int] = None) -> Tuple[List[Dict[str, Any]], str]:
    """The transaction items of a RETURN of `n` credits: its own immutable row, the pointer (once-only), the rollup on the charge row (when there is one) and the day counters. `credited` = what the wallet part of the
    same transaction gives back (`[{"sk","n","kind"}]`, including a make-good bucket); `all_buckets` the buckets as read before (for the balance after). Returns (items, the return id)."""
    charge_mid = ret.resolved_charge_id()
    mid = f"r-{charge_mid or uuid.uuid4().hex[:20]}" + (f"-{ret.suffix}" if ret.suffix else "")
    scale = int(scale or (charge or {}).get("scale") or plans.credit_scale())   # the scale of the BUCKETS that got the credits back (the caller reads it from them: a failure handler cannot read the knob)
    at_ms = int(now * 1000)
    sk = row_sk(at_ms, mid)
    day = _local_day(now, tz)
    live = [b for b in all_buckets if int(b.get("expires_at") or NEVER) > now]
    total_after, per_kind = _balances(live, plus=credited)
    row: Dict[str, Any] = {"user_id": user, "sk": sk, "mid": mid, "type": "return", "subject": (charge or {}).get("subject") or "video", "at": int(now), "at_ms": at_ms, "day": day, "credits": int(n), "scale": scale,
                           "reason": ret.reason, "bal": total_after, "bal_kinds": json.dumps(per_kind, separators=(",", ":")), "ttl": _ttl(now),
                           "buckets": json.dumps([{"kind": x.get("kind") or kind_of_bucket(x["sk"]), "n": int(x["n"])} for x in credited], separators=(",", ":"))}
    if charge_mid:
        row["ref"] = charge_mid
    if charge:
        row["attached"] = True   # shown on its charge's row, not as a line of its own in Activity
        for k in ("video_id", "job_id"):
            if charge.get(k):
                row[k] = charge[k]
    elif ret.video_id:
        row["video_id"] = ret.video_id
    items: List[Dict[str, Any]] = [{"Put": {"TableName": _tn(), "Item": row}}, _pointer_put(user, mid, sk, now)]
    add: Dict[str, Any] = {"returned": int(n)}
    if charge:
        c_scale = int(charge.get("scale") or 1)
        n_c = int(round(n * c_scale / float(scale)))   # the rollup is in the charge row's own scale (a flip may have happened between the charge and the return: the wallet part is in the new scale)
        already = int(charge.get("returned") or 0)
        committed = int(charge.get("committed") or 0)
        lines = json.loads(charge["lines"]) if isinstance(charge.get("lines"), str) else (charge.get("lines") or [])
        cats = allocate(lines, float(charge.get("rounding") or 0), n, str(charge.get("subject") or "video"))   # the day counter of this return is in the return's scale
        add.update({f"r_{k}": v for k, v in cats.items()})
        if already + n_c >= committed and already < committed and charge.get("subject") == "video" and ret.reason not in GOODWILL_REASONS:   # the whole video is back: it is not a video made (a goodwill refund keeps it: the video stays in the library)
            add.update({"videos": -1, "minutes": -int(charge.get("minutes") or 0)})
        new_status = status_after(ret.reason, already + n_c, committed, str(charge.get("status") or "making"))
        items.append({"Update": {"TableName": _tn(), "Key": {"user_id": user, "sk": charge["sk"]},
                                 "UpdateExpression": "ADD #ret :n SET #rat = :at, #why = :why, #st = :st, #rets = list_append(if_not_exists(#rets, :e), :r)",
                                 "ConditionExpression": "attribute_exists(sk)", "ExpressionAttributeNames": {"#st": "status", "#ret": "returned", "#rat": "returned_at", "#why": "reason", "#rets": "rets"},
                                 "ExpressionAttributeValues": {":n": n_c, ":at": int(now), ":why": ret.reason, ":st": new_status, ":e": [], ":r": [{"mid": mid, "at": int(now), "credits": n_c, "reason": ret.reason}]}}})
    di = _day_item(user, day, scale, now, add)
    if di:
        items.append(di)
    return items, mid


# ------------------------------------------------------------------------------------------------ writing: grants and expiry
def grant_items(user: str, *, kind: str, credits: int, sk: str, now: float, tz: Optional[str], subject: Optional[str] = None, mid: Optional[str] = None, extra: Optional[Dict[str, Any]] = None,
                all_buckets: Optional[List[Dict[str, Any]]] = None, delivered: bool = True) -> List[Dict[str, Any]]:
    """The ledger items of a GRANT of `credits` into the bucket `sk` (welcome, daily, weekly, plan, purchase, admin, refund make-good): a row, the once-only pointer and the day counter. [] when the ledger is off or there is
    nothing to record. `all_buckets`: the buckets as they are BEFORE this grant (read here when not given). Meant to be appended to the grant's own transaction items."""
    if not enabled() or credits <= 0:
        return []
    live = all_buckets if all_buckets is not None else _all_buckets(user)
    scale = plans.credit_scale()
    mid = mid or f"g-{sk}"
    at_ms = int(now * 1000)
    row_key = row_sk(at_ms, mid)
    total_after, per_kind = _balances([b for b in live if int(b.get("expires_at") or NEVER) > now], plus=[{"sk": sk, "n": credits, "kind": kind}])
    row: Dict[str, Any] = {"user_id": user, "sk": row_key, "mid": mid, "type": "grant", "subject": subject or kind, "at": int(now), "at_ms": at_ms, "day": _local_day(now, tz), "credits": int(credits), "scale": scale,
                           "bal": total_after, "bal_kinds": json.dumps(per_kind, separators=(",", ":")), "buckets": json.dumps([{"kind": kind, "n": int(credits)}], separators=(",", ":")), "ttl": _ttl(now)}
    row.update({k: v for k, v in (extra or {}).items() if v is not None})
    items = [{"Put": {"TableName": _tn(), "Item": row}}, _pointer_put(user, mid, row_key, now)]
    di = _day_item(user, row["day"], scale, now, {"granted": int(credits)})
    if di:
        items.append(di)
    return items


def clawback_items(user: str, *, credits: int, sk: str, now: float, tz: Optional[str], subject: str = "refund_adjustment", mid: str, extra: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """R279: the ledger items of a CLAW-BACK of `credits` from the paid bucket `sk` after a refund or dispute: one row `type: grant, credits: -n, subject: refund_adjustment` (the Usage screen
    shows it as "Refund adjustment" with the number) and the once-only pointer. No day counter (a counter would call a removal a grant). [] when the ledger is off."""
    if not enabled() or credits <= 0:
        return []
    live = _all_buckets(user)
    total_after, per_kind = _balances([b for b in live if int(b.get("expires_at") or NEVER) > now], plus=[{"sk": sk, "n": -credits, "kind": "paid"}])
    at_ms = int(now * 1000)
    row_key = row_sk(at_ms, mid)
    row: Dict[str, Any] = {"user_id": user, "sk": row_key, "mid": mid, "type": "grant", "subject": subject, "at": int(now), "at_ms": at_ms, "day": _local_day(now, tz), "credits": -int(credits), "scale": plans.credit_scale(),
                           "bal": total_after, "bal_kinds": json.dumps(per_kind, separators=(",", ":")), "buckets": json.dumps([{"kind": "paid", "n": -int(credits)}], separators=(",", ":")), "ttl": _ttl(now)}
    row.update({k: v for k, v in (extra or {}).items() if v is not None})
    return [{"Put": {"TableName": _tn(), "Item": row}}, _pointer_put(user, mid, row_key, now)]


def _all_buckets(user: str) -> List[Dict[str, Any]]:
    return _table().query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with("B#"), ConsistentRead=True)["Items"]


def sweep_expired(user: str, *, now: Optional[float] = None, buckets: Optional[List[Dict[str, Any]]] = None, tz: Optional[str] = None) -> int:
    """One ledger row ("ended") for every bucket that expired with credits left and has not been written yet, dated at the moment it ended. Once per bucket: the same transaction marks the bucket (`exp_logged`)
    and a daily credit that ends every night is skipped (`EXPIRY_ROW_KINDS`). Best effort, never raises; returns the rows written. A bucket is kept 7 days after it ends (its TTL), so this has to run within a week:
    it runs on every charge and every Activity/Summary read."""
    now = time.time() if now is None else now
    if not enabled():
        return 0
    done = 0
    try:
        live = _all_buckets(user) if buckets is None else buckets
        for b in live:
            if int(b.get("expires_at") or NEVER) > now or int(b.get("remaining") or 0) <= 0 or b.get("exp_logged") or str(b.get("kind")) not in EXPIRY_ROW_KINDS:
                continue
            ended = int(b["expires_at"])
            scale = int(b.get("credit_scale") or 1)
            remaining = int(b["remaining"])
            mid = f"x-{b['sk']}"
            at_ms = ended * 1000
            sk = row_sk(at_ms, mid)
            row = {"user_id": user, "sk": sk, "mid": mid, "type": "expire", "subject": str(b["kind"]), "at": ended, "at_ms": at_ms, "day": time.strftime("%Y-%m-%d", time.gmtime(ended)), "credits": -remaining, "scale": scale,
                   "buckets": json.dumps([{"kind": str(b["kind"]), "n": remaining}], separators=(",", ":")), "ttl": _ttl(now)}
            items = [{"Update": {"TableName": _tn(), "Key": {"user_id": user, "sk": b["sk"]}, "UpdateExpression": "SET #el = :t", "ConditionExpression": "attribute_exists(sk) AND attribute_not_exists(#el) AND #rem = :r",
                                 "ExpressionAttributeNames": {"#el": "exp_logged", "#rem": "remaining"}, "ExpressionAttributeValues": {":t": True, ":r": remaining}}},
                     {"Put": {"TableName": _tn(), "Item": row}}, _pointer_put(user, mid, sk, now)]
            di = _day_item(user, row["day"], scale, now, {"expired": remaining})
            if di:
                items.append(di)
            try:
                _table().meta.client.transact_write_items(TransactItems=items)
                done += 1
            except ClientError as e:
                if e.response.get("Error", {}).get("Code") not in ("TransactionCanceledException", "ConditionalCheckFailedException"):
                    raise
    except Exception:   # noqa: BLE001
        logger.exception("LEDGER_SWEEP_FAILED")
    return done


# ------------------------------------------------------------------------------------------------ reading
def decode_row(it: Dict[str, Any]) -> Dict[str, Any]:
    """A stored row as plain Python (JSON strings opened, Decimals made ints and floats)."""
    out: Dict[str, Any] = {}
    for k, v in it.items():
        if isinstance(v, Decimal):
            out[k] = int(v) if v == v.to_integral_value() else float(v)
        else:
            out[k] = v
    for k in ("lines", "bal_kinds", "buckets"):
        if isinstance(out.get(k), str):
            try:
                out[k] = json.loads(out[k])
            except ValueError:
                out[k] = None
    if isinstance(out.get("rets"), list):
        out["rets"] = [{kk: (int(vv) if isinstance(vv, Decimal) else vv) for kk, vv in r.items()} for r in out["rets"]]
    return out


def _cursor_tag(user: str, sk: str) -> str:
    key = (os.environ.get("USAGE_CURSOR_KEY") or "usage-cursor|" + os.environ.get("WALLET_TABLE", "")).encode("utf-8")
    return base64.urlsafe_b64encode(hmac.new(key, f"{user}|{sk}".encode("utf-8"), hashlib.sha256).digest()[:16]).decode("ascii").rstrip("=")


def encode_cursor(user: str, sk: str) -> str:
    pos = base64.urlsafe_b64encode(sk.encode("utf-8")).decode("ascii").rstrip("=")
    return f"{pos}.{_cursor_tag(user, sk)}"


def decode_cursor(user: str, cursor: Any) -> Optional[str]:
    """The sort key a cursor of THIS person names, or None when malformed, not theirs or altered. The partition always comes from the caller's token."""
    if not isinstance(cursor, str) or not 10 <= len(cursor) <= 200 or cursor.count(".") != 1:
        return None
    pos, tag = cursor.split(".")
    try:
        sk = base64.urlsafe_b64decode(pos + "=" * (-len(pos) % 4)).decode("utf-8")
    except (ValueError, UnicodeError):
        return None
    if not sk.startswith(ROW) or not hmac.compare_digest(tag, _cursor_tag(user, sk)):
        return None
    return sk


FILTERS = {"videos": ("charge", ("video",)), "edits": ("charge", ("edit",)), "summaries": ("charge", ("summary",)), "added": ("grant", None), "ended": ("expire", None)}


def _wanted(row: Dict[str, Any], kind: Optional[str]) -> bool:
    if row.get("attached"):
        return False   # a return that belongs to a charge is shown on the charge
    if not kind or kind == "all":
        return True
    if kind == "returned":
        return bool(row.get("returned")) or row.get("type") == "return"
    spec = FILTERS.get(kind)
    if not spec:
        return True
    typ, subjects = spec
    return row.get("type") == typ and (subjects is None or row.get("subject") in subjects)


def page(user: str, *, limit: int = 25, cursor: Optional[str] = None, kind: Optional[str] = None, max_read: int = 100) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Newest first. Returns (the rows of the page, the next cursor or None). A filter reads at most `max_read` rows per call (then the cursor continues) so a rare kind cannot scan a whole history.
    Raises ValueError for a cursor that is not this person's."""
    start = decode_cursor(user, cursor) if cursor else None
    if cursor and start is None:
        raise ValueError("invalid cursor")
    out: List[Dict[str, Any]] = []
    read, last, more = 0, None, False
    key = {"user_id": user, "sk": start} if start else None
    while True:
        res = _table().query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with(ROW), ScanIndexForward=False, Limit=max(1, min(limit * 2, max_read - read)),
                             **({"ExclusiveStartKey": key} if key else {}))
        rows = res.get("Items", [])
        for idx, it in enumerate(rows):
            read += 1
            last = it["sk"]
            r = decode_row(it)
            if _wanted(r, kind):
                out.append(r)
            if len(out) >= limit:
                more = idx < len(rows) - 1 or bool(res.get("LastEvaluatedKey"))
                break
        if len(out) >= limit:
            break
        key = res.get("LastEvaluatedKey")
        if not key:
            break
        if read >= max_read:
            more = True
            break
    return out, (encode_cursor(user, last) if more and last else None)


def day_items(user: str, lo: str, hi: str) -> List[Dict[str, Any]]:
    """The day-counter items from local day `lo` to `hi` inclusive (YYYY-MM-DD), all scales. At most a few hundred small reads for a year."""
    res = _table().query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").between(f"{DAY}{lo}", f"{DAY}{hi}#~"))
    items = list(res["Items"])
    while res.get("LastEvaluatedKey"):
        res = _table().query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").between(f"{DAY}{lo}", f"{DAY}{hi}#~"), ExclusiveStartKey=res["LastEvaluatedKey"])
        items += res["Items"]
    return [decode_row(i) for i in items]
