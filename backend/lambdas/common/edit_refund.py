"""R333: the two returns of an edit-director video (owner decision R332: a customer is never charged for a pass-through).

  return_supplement(video_id)   the extra-scenes credits (row `edit_supplement`) come back ONCE when no picture reached the finished video. It uses the partial-return record of
                                common/dropped_parts.py (`parts_returned_n`, `parts_returned_takes`), so a later stop or failure returns only the rest and the staged cancel sees what is still paid.
  return_all(video_id)          nothing visible was added: the whole charge comes back through `wallet.refund_video` (exactly once, safe to call twice); the video still completes.
Never raises: money bookkeeping failing must not lose the video; the log line says what to look at."""
import json
import logging
from typing import Any, Dict

from botocore.exceptions import ClientError

from common import dropped_parts, ledger, wallet

logger = logging.getLogger()


def _item(video_id: str) -> Dict[str, Any]:
    return dropped_parts._table().get_item(Key={"video_id": video_id}, ConsistentRead=True).get("Item") or {}   # noqa: SLF001


def return_supplement(video_id: str) -> int:
    try:
        item = _item(video_id)
        n = int(item.get("edit_supplement") or 0)
        user = str(item.get("user_id") or "")
        if n <= 0 or not user or not item.get("charge") or item.get("refunded") or item.get("parts_returned_n") is not None:
            return 0
        breakdown = json.loads(item["charge"])
        n = min(n, sum(int(x["n"]) for x in breakdown))
        takes = dropped_parts.take_from(breakdown, n)
        try:
            dropped_parts._table().update_item(Key={"video_id": video_id}, UpdateExpression="SET parts_returned_n = :n, parts_returned_takes = :t, edit_scenes_refunded = :t2",   # noqa: SLF001
                                               ConditionExpression="attribute_not_exists(parts_returned_n) AND attribute_not_exists(refunded)",
                                               ExpressionAttributeValues={":n": n, ":t": json.dumps(takes, separators=(",", ":")), ":t2": True})
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return 0
            raise
        ret = ledger.Return("part_dropped", video_id=video_id, attempt=int(item.get("retries") or 0), suffix="p1") if (ledger.enabled() or wallet._ledgered_charge(user, video_id, item)) else None   # noqa: SLF001
        back = wallet.refund(user, takes, ret=ret)
        logger.info("EDIT_SUPPLEMENT_RETURNED video=%s credits=%s", video_id, back)
        return int(back)
    except Exception:   # noqa: BLE001
        logger.exception("EDIT_SUPPLEMENT_RETURN_FAILED video=%s", video_id)
        return 0


def return_all(video_id: str) -> int:
    try:
        item = _item(video_id)
        if not item:
            return 0
        back = wallet.refund_video(item, reason="nothing_visible")
        logger.info("EDIT_NOTHING_VISIBLE_RETURNED video=%s credits=%s", video_id, back)
        return int(back)
    except Exception:   # noqa: BLE001
        logger.exception("EDIT_NOTHING_VISIBLE_RETURN_FAILED video=%s", video_id)
        return 0
