"""A long video the engine could not use gives back ITS line of the price (R264, docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md section 2; owner 30 Nov 2026 decision 4: "Yes, line 3 only").

When the understand step drops a source (the safety reading refused it, it is gone, it is unreadable), the credits that source cost (`price_sources` on the row, written at Create for rows made with `grace`) come back ONCE:
`wallet.refund(..., ret=ledger.Return("part_dropped", charge_id=..., suffix="p"))`, its own ledger row, the charge stays open (the video is still being made). The row records what came back (`parts_returned_n`, `parts_returned_takes`)
so a later stop or failure returns only the rest (`wallet.refund_video` subtracts them) and the staged cancel computes what is due on what is still paid (`stage_cancel.net_charged`). Photos and short videos (line 4) are never
itemised. Never raises: a missing split only means nothing is returned separately.
"""
import json
import logging
import math
import os
from typing import Any, Dict, List

import boto3
from botocore.exceptions import ClientError

from common import ledger, wallet

logger = logging.getLogger()


def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def amount(item: Dict[str, Any], ids: List[str]) -> int:
    """Whole credits the dropped sources paid: the sum of their lines, rounded DOWN (a person never gets back more than the part they paid for)."""
    try:
        m = json.loads(item.get("price_sources") or "{}")
    except ValueError:
        return 0
    return int(math.floor(sum(float(m.get(i, 0)) for i in dict.fromkeys(ids)) + 1e-9))


def take_from(breakdown: List[Dict[str, Any]], n: int) -> List[Dict[str, Any]]:
    """`n` credits out of a charge's breakdown, from the LAST buckets (the ones that live longest) backwards."""
    out, left = [], int(n)
    for x in reversed(breakdown):
        cut = min(int(x["n"]), left)
        if cut > 0:
            out.append({**x, "n": cut})
            left -= cut
    return list(reversed(out))


def return_dropped(video_id: str, dropped_ids: List[str]) -> int:
    """Gives back the line of every dropped source, once per attempt. Returns the credits returned (0 for nothing, or already done)."""
    try:
        if not dropped_ids:
            return 0
        item = _table().get_item(Key={"video_id": video_id}, ConsistentRead=True).get("Item") or {}
        user = str(item.get("user_id") or "")
        if not user or not item.get("price_sources") or not item.get("charge") or item.get("refunded") or item.get("parts_returned_n") is not None:
            return 0
        n = amount(item, dropped_ids)
        breakdown = json.loads(item["charge"])
        n = min(n, sum(int(x["n"]) for x in breakdown))
        if n <= 0:
            return 0
        takes = take_from(breakdown, n)
        try:   # the one-shot guard: the row says it was done before the money moves
            _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET parts_returned_n = :n, parts_returned_takes = :t", ConditionExpression="attribute_not_exists(parts_returned_n) AND attribute_not_exists(refunded)",
                                 ExpressionAttributeValues={":n": n, ":t": json.dumps(takes, separators=(",", ":"))})
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return 0
            raise
        ret = None
        if ledger.enabled() or wallet._ledgered_charge(user, video_id, item):   # noqa: SLF001
            ret = ledger.Return("part_dropped", video_id=video_id, attempt=int(item.get("retries") or 0), suffix="p1")
        back = wallet.refund(user, takes, ret=ret)
        logger.info("PART_DROPPED_RETURNED video=%s credits=%s sources=%s", video_id, back, len(set(dropped_ids)))
        return int(back)
    except Exception:   # noqa: BLE001
        logger.exception("PART_DROPPED_RETURN_FAILED video=%s", video_id)
        return 0


def returned(item: Dict[str, Any]) -> int:
    try:
        return int(item.get("parts_returned_n") or 0)
    except (TypeError, ValueError):
        return 0


def minus(breakdown: List[Dict[str, Any]], takes_json: Any) -> List[Dict[str, Any]]:
    """The breakdown of a charge without what a partial return already gave back (so a later full refund never returns it twice)."""
    try:
        given = json.loads(takes_json) if takes_json else []
    except ValueError:
        return breakdown
    left = {x["sk"]: int(x["n"]) for x in given}
    out = []
    for x in breakdown:
        n = int(x["n"]) - min(int(x["n"]), left.get(x["sk"], 0))
        if n > 0:
            out.append({**x, "n": n})
    return out
