"""R533 (docs/ILLUSTRATIONS_REFUND_R533.md; owner 4 Dec 2026: "for anything you want to charge up front, you need to refund it if not generated").

The illustrations line of R521 (`credits.line.illustrations`, common/pictures_choice.illustration_ref) is charged UP FRONT at the cap of 3 generated pictures. When the video is finished,
the part of the line for the pictures the finished video does NOT show comes back, once:

    returned = floor(line x (3 - shown) / 3)        line = the ledger credits of the line in this attempt's charge; shown = generated for this video AND in the finished video (0..3)

    scale 10 (the app, line 10):  0 shown -> 10 back, 1 -> 6, 2 -> 3, 3 -> 0
    scale 1  (line 1):            0 shown -> 1 back,  1 or 2 -> 0 (the ledger's smallest unit is 1 credit), 3 -> 0

In one sentence for the customer: "You pay only for the drawn pictures your video really shows; the rest of that line comes back when the video is ready."
Rounding is DOWN (a person never gets back more than the part they paid for, as common/dropped_parts.py), so what is kept always covers the shown pictures at USD 0.05 each (R358):
kept = ceil(line x shown / 3) >= shown x 0.05 / 0.15 credits at every scale.

What counts as shown (`made_in_video`): a picture the engine generated (or paid to generate) for THIS video (beat media `illustration_made`, set by engine/handlers/beat_handler.py from
engine/image_ondemand.py) whose file is still in the finished timeline. A picture of our catalog that was already there (a library hit) cost nothing and is not one; a generated picture
that was rejected, replaced or dropped by the pacing / repeat / repair guards is not shown, so its slot is returned (the generation cost stays ours: `illus_generated` on the row, the margin
report line ILLUSTRATIONS shows it).

When: the finalize step of the FIRST render (rev 1, final), after the row is COMPLETE (engine/handlers/finalize_handler.py writes `illus_made` and `illus_generated` with COMPLETE and asks the
launcher, which holds the wallet, through the `edit_op` "illustrations_refund"). Exactly once per attempt: ONE DynamoDB transaction holds the bucket updates, the ledger return (reason
`illustrations_unused`, its own once-only id `r-c-<video>[-r<n>]-i`) and the video row update, conditioned on: COMPLETE, the caller's video, no `illus_refund_at` yet, not `refunded` (a failed
or cancelled attempt already got everything back: that path wins), no goodwill refund, and the partial-return record unchanged since it was read. A replay, a second finalize, a Step Functions
re-run or a concurrent cancel therefore returns nothing twice and never below zero. What came back joins the partial-return record (`parts_returned_n`, `parts_returned_takes`), so a later full
refund (wallet.refund_video), the goodwill refund and the staged cancel return only the rest.

Who: only an attempt whose charge really holds the line (`illus_line` on the row, written by Create from the same price). Unlimited and test accounts are charged nothing (their charge is
empty), so nothing is returned (R358: their cost is test cost). A "Try again" of a row priced the v1 way is charged the length only (quote_api.retry_credits): no line, nothing returned.
Never raises: the money bookkeeping never loses a video; a failure is one log line ILLUSTRATIONS_REFUND_FAILED and the row keeps `illus_made` so it can be settled again.
"""
import json
import logging
import math
import os
import time
from typing import Any, Dict, Iterable, List, Optional, Set

from botocore.exceptions import ClientError

from common import dropped_parts, ledger, pictures_choice, plans, wallet

logger = logging.getLogger()

CAP = pictures_choice.ILLUSTRATION_CAP
REASON = "illustrations_unused"   # common/ledger.RETURN_REASONS; the receipt words: common/pricing_labels `credits.reason.illustrations_unused`
SUFFIX = "i"
FIELD = "illustrations"           # the delivery entry (common/delivery.view)
CODE = "illustrations_refund"
MAKE_GOOD_S = 86400               # a bucket that ended meanwhile: a 24 hour make-good, as every other return of a video (wallet.refund)


# ================================================================================================ the rule (pure)
def due(line: int, shown: int, cap: int = CAP) -> int:
    """Ledger credits to return: floor(line x (cap - shown) / cap), never below 0, never above the line."""
    line, cap = max(0, int(line or 0)), max(1, int(cap))
    unused = cap - min(cap, max(0, int(shown or 0)))
    return int(math.floor(line * unused / cap + 1e-9))


def _assets_shown(tl: Dict[str, Any]) -> Set[str]:
    """Every picture file the finished timeline shows: a scene's `asset`, the shots of a gallery (`assets`), the photo of a frame (`photo` when it is a key)."""
    out: Set[str] = set()
    for s in (tl or {}).get("scenes") or []:
        p = (s.get("props") or {}) if isinstance(s, dict) else {}
        for k in ("asset", "photo"):
            if isinstance(p.get(k), str) and p[k]:
                out.add(p[k])
        for k in ("assets", "photos"):
            for a in p.get(k) or []:
                if isinstance(a, str) and a:
                    out.add(a)
    return out


def _made(plan: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    """The beat media (and gallery shots) of the plan, flattened."""
    for b in (plan or {}).get("beats") or []:
        m = (b or {}).get("media") if isinstance(b, dict) else None
        if not isinstance(m, dict):
            continue
        yield m
        for g in m.get("gallery") or []:
            if isinstance(g, dict):
                yield g


def made_in_video(plan: Dict[str, Any], tl: Dict[str, Any]) -> Dict[str, int]:
    """{"shown": generated pictures of this video the finished timeline still shows (0..cap), "generated": pictures paid for this video (used or not)}. Pure."""
    shown_files = _assets_shown(tl)
    made_files = {m["asset"] for m in _made(plan) if m.get("illustration_made") and isinstance(m.get("asset"), str) and m.get("asset")}
    paid = sum(1 for m in _made(plan) if m.get("illustration_paid") or m.get("illustration_made"))
    return {"shown": min(CAP, len(made_files & shown_files)), "generated": paid}


def _repays(item: Dict[str, Any]) -> bool:
    """A "Try again" of this row is charged what it paid (the line included), as quote_api.retry_credits decides; a v1 row is charged the length only."""
    return bool((str(item.get("pricing_model") or "") == "v2" or item.get("price_look") or item.get("reuse_kind") or item.get("shorts_of")) and item.get("credits_charged"))


def line_of_attempt(item: Dict[str, Any], scale_now: Optional[int] = None) -> int:
    """Ledger credits of the illustrations line inside THIS attempt's charge (0: not charged)."""
    line = int(item.get("illus_line") or 0)
    if line <= 0:
        return 0
    if int(item.get("retries") or 0) > 0:
        if not _repays(item):
            return 0
        was = max(1, int(item.get("credit_scale") or 1))
        now = max(1, int(scale_now if scale_now is not None else plans.credit_scale()))
        line = int(line * now // was)
    return line


def _returnable(item: Dict[str, Any]) -> List[Dict[str, Any]]:
    """What this attempt's charge still holds (the breakdown less a late stop's kept part and less what already came back)."""
    try:
        breakdown = json.loads(item.get("charge") or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(breakdown, list):
        return []
    breakdown = [x for x in breakdown if isinstance(x, dict) and x.get("sk") and int(x.get("n") or 0) > 0]
    if item.get("kept_credits"):
        breakdown = wallet._keep_back(breakdown, int(item["kept_credits"]))   # noqa: SLF001
    if item.get("parts_returned_takes"):
        breakdown = dropped_parts.minus(breakdown, item["parts_returned_takes"])
    return breakdown


def _merge(old_json: Any, new: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    try:
        old = json.loads(old_json) if old_json else []
    except (TypeError, ValueError):
        old = []
    out: Dict[str, Dict[str, Any]] = {}
    for x in list(old) + list(new):
        if isinstance(x, dict) and x.get("sk"):
            cur = out.setdefault(x["sk"], {**x, "n": 0})
            cur["n"] = int(cur["n"]) + int(x.get("n") or 0)
    return list(out.values())


# ================================================================================================ the money (the launcher)
def _videos():
    import boto3
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def _item(video_id: str) -> Dict[str, Any]:
    return _videos().get_item(Key={"video_id": video_id}, ConsistentRead=True).get("Item") or {}


def settle(video_id: str, user: Optional[str] = None, *, now: Optional[float] = None, tz: Optional[str] = None) -> Dict[str, Any]:
    """Return the unused part of the illustrations line of this video, once. -> {"credits": returned now, "state": ...}. state: `returned`, `kept` (every slot shown: a 0 marker is written),
    `already` (settled before), `none` (no line in this attempt, nothing charged, not finished, refunded, no count from the engine), `failed`. Never raises."""
    now = time.time() if now is None else now
    try:
        for _ in range(3):
            item = _item(video_id)
            if not item or (user is not None and str(item.get("user_id") or "") != str(user)):
                return {"credits": 0, "state": "none"}
            if item.get("illus_refund_at") is not None:
                return {"credits": 0, "state": "already", "returned": int(item.get("illus_refund_credits") or 0)}
            if str(item.get("status") or "") != "COMPLETE" or item.get("refunded") or item.get("exp_refund_at") or item.get("illus_made") is None:
                return {"credits": 0, "state": "none"}
            line = line_of_attempt(item)
            left = _returnable(item)
            if line <= 0 or not left:
                return {"credits": 0, "state": "none"}
            shown = max(0, min(CAP, int(item.get("illus_made") or 0)))
            n = min(due(line, shown), sum(int(x["n"]) for x in left))
            done = _write(item, n, shown, line, left, now, tz)
            if done is not None:
                return done
        logger.warning("ILLUSTRATIONS_REFUND_BUSY video=%s (the row or a bucket kept changing; settle again)", video_id)
        return {"credits": 0, "state": "failed"}
    except Exception:   # noqa: BLE001 - money bookkeeping never loses the video
        logger.exception("ILLUSTRATIONS_REFUND_FAILED video=%s (the unused part of the illustrations line was NOT returned; settle again)", video_id)
        return {"credits": 0, "state": "failed"}


def _row_update(item: Dict[str, Any], n: int, shown: int, line: int, takes: List[Dict[str, Any]], now: float) -> Dict[str, Any]:
    """The video row's part of the transaction: the marker, the counts and (when credits move) the partial-return record, under every once-only condition."""
    names = {"#s": "status"}
    values: Dict[str, Any] = {":at": int(now), ":c": int(n), ":m": int(shown), ":l": int(line), ":u": str(item["user_id"]), ":done": "COMPLETE"}
    sets = "SET illus_refund_at = :at, illus_refund_credits = :c, illus_refund_made = :m, illus_refund_line = :l"
    cond = "user_id = :u AND #s = :done AND attribute_not_exists(illus_refund_at) AND attribute_not_exists(refunded) AND attribute_not_exists(exp_refund_at)"
    if n > 0:
        old_n = item.get("parts_returned_n")
        values.update({":n": int(old_n or 0) + int(n), ":t": json.dumps(_merge(item.get("parts_returned_takes"), takes), separators=(",", ":"))})
        sets += ", parts_returned_n = :n, parts_returned_takes = :t"
        if old_n is None:
            cond += " AND attribute_not_exists(parts_returned_n)"
        else:
            values[":old"] = old_n
            cond += " AND parts_returned_n = :old"
    return {"Update": {"TableName": _videos().name, "Key": {"video_id": item["video_id"]}, "UpdateExpression": sets, "ConditionExpression": cond,
                       "ExpressionAttributeNames": names, "ExpressionAttributeValues": values}}


def _write(item: Dict[str, Any], n: int, shown: int, line: int, left: List[Dict[str, Any]], now: float, tz: Optional[str]) -> Optional[Dict[str, Any]]:
    """The one transaction. The answer, or None when a condition cancelled it (the caller reads the row again)."""
    user, video_id = str(item["user_id"]), str(item["video_id"])
    takes = dropped_parts.take_from(left, n) if n > 0 else []
    items: List[Dict[str, Any]] = []
    if takes:
        t = wallet._table()   # noqa: SLF001
        buckets = ledger._all_buckets(user)   # noqa: SLF001
        by_sk = {b["sk"]: b for b in buckets}
        credited: List[Dict[str, Any]] = []
        for x in takes:
            k, b = int(x["n"]), by_sk.get(x["sk"])
            if b is not None and int(b["expires_at"]) > now:
                items.append({"Update": {"TableName": t.name, "Key": {"user_id": user, "sk": x["sk"]}, "UpdateExpression": "SET remaining = remaining + :n",
                                         "ConditionExpression": "attribute_exists(sk) AND expires_at > :now", "ExpressionAttributeValues": {":n": k, ":now": int(now)}}})
                credited.append({"sk": x["sk"], "n": k, "kind": b.get("kind") or ledger.kind_of_bucket(x["sk"])})
            else:   # its bucket ended: a 24 hour make-good bucket, in the same transaction
                mg = wallet._bucket(user, "refund", k, int(now + MAKE_GOOD_S), now)   # noqa: SLF001
                items.append({"Put": {"TableName": t.name, "Item": mg}})
                credited.append({"sk": mg["sk"], "n": k, "kind": "refund"})
        if ledger.enabled() or wallet._ledgered_charge(user, video_id, item):   # noqa: SLF001
            ret = ledger.Return(REASON, video_id=video_id, attempt=int(item.get("retries") or 0), suffix=SUFFIX)
            charge_id = ret.resolved_charge_id()
            charge = ledger.find_charge(user, charge_id) if charge_id else None
            first = by_sk.get(takes[0]["sk"])
            led, _ = ledger.return_items(user, ret, n=n, credited=credited, all_buckets=buckets, now=now, tz=tz, charge=ledger.decode_row(charge) if charge else None,
                                         scale=int(first.get("credit_scale") or 1) if first is not None else None)
            items += led
    items.append(_row_update(item, n, shown, line, takes, now))
    try:
        wallet._tx(items)   # noqa: SLF001
    except ClientError as e:
        if wallet._cancelled(e):   # noqa: SLF001
            return None
        raise
    logger.info("ILLUSTRATIONS_REFUND video=%s shown=%d line=%d returned=%d", video_id, shown, line, n)
    return {"credits": int(n), "state": "returned" if n > 0 else "kept", "shown": shown, "line": line}


# ================================================================================================ the words (the delivery record)
WORDS = {
    "none": {"en": "We did not need the drawn pictures, so {n} {credits} came back to your balance.",
             "es": "No necesitamos las ilustraciones, así que te devolvimos {n} {credits}.",
             "ko": "일러스트가 필요하지 않아서 {n} 크레딧을 잔액으로 돌려드렸어요.",                        # ko/ja: machine translation (docs/I18N_KO_JA_GLOSSARY.md), the unit is literal (no particle after a placeholder)
             "ja": "イラストは不要だったため、{n}クレジットを残高に返却しました。"},
    "some": {"en": "Your video shows {shown} of the drawn pictures; the unused part, {n} {credits}, came back to your balance.",
             "es": "Tu video muestra {shown} de las ilustraciones; la parte no usada, {n} {credits}, volvió a tu saldo.",
             "ko": "동영상에 일러스트 {shown}개가 나와요. 사용하지 않은 부분인 {n} 크레딧을 잔액으로 돌려드렸어요.",
             "ja": "動画にはイラストが{shown}点使われています。使わなかった分の{n}クレジットを残高に返却しました。"},
}


def delivery_entry(item: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The entry the finished video's delivery record shows when credits came back (common/delivery.view adds it from the row: the row is the one place the money is written). None otherwise."""
    it = item or {}
    try:
        n = int(it.get("illus_refund_credits") or 0)
    except (TypeError, ValueError):
        return None
    if it.get("illus_refund_at") is None or n <= 0:
        return None
    shown = int(it.get("illus_refund_made") or 0)
    return {"field": FIELD, "status": "applied", "asked": f"up to {CAP}", "delivered": str(shown), "source": "default", "code": CODE, "reason": "illustrations_returned", "credits": n, "shown": shown}


def line(entry: Dict[str, Any], loc: str) -> str:
    n, shown = int(entry.get("credits") or 0), int(entry.get("shown") or 0)
    word = ("crédito" if n == 1 else "créditos") if loc == "es" else ("credit" if n == 1 else "credits")
    texts = WORDS["some" if shown > 0 else "none"]
    return texts.get(loc, texts["en"]).format(n=n, credits=word, shown=shown)
