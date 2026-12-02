"""R333: the two returns of an edit-director video (owner decision R332: a customer is never charged for a pass-through).

  return_supplement(video_id)   the extra-scenes credits (row `edit_supplement`, LEDGER credits like `edit_cutout`: R361) come back ONCE when no picture reached the finished video. It uses the partial-return record of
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


def _mark_failed(video_id: str, what: str) -> None:
    """Surface a failed return for the nightly check: one ERROR line (the log filter EDIT_REFUND_FAILED) and a flag on the video row. Never raises."""
    logger.error("EDIT_REFUND_FAILED video=%s what=%s (the person was NOT given these credits back; return them by hand or retry)", video_id, what)
    try:
        dropped_parts._table().update_item(Key={"video_id": video_id}, UpdateExpression="SET edit_refund_failed = :w", ExpressionAttributeValues={":w": what})   # noqa: SLF001
    except Exception:   # noqa: BLE001
        logger.exception("EDIT_REFUND_FLAG_NOT_WRITTEN video=%s", video_id)


def cutout(video_id: str) -> Dict[str, Any]:
    """R360: the person cut-out fell back to the plain panel (`CUTOUT_UNAVAILABLE`): ITS OWN line (row `edit_cutout`, ledger credits) comes back, once, with the same claim-then-wallet-then-marker order as
    `supplement` (the partial-return record `parts_returned_*`; marker `edit_cutout_refunded`). The rest of the charge stays. -> {credits, failed}."""
    return supplement(video_id, field="edit_cutout", marker="edit_cutout_refunded", alone=True)


def dub(video_id: str) -> Dict[str, Any]:
    """R365: the second voice could not be made (translation rejected, no speech to dub, Polly failed): ITS OWN line (row `edit_dub`, ledger credits) comes back, once, with the same claim-then-wallet-then-marker
    order as `cutout` (marker `edit_dub_refunded`). The rest of the charge stays. -> {credits, failed}."""
    return supplement(video_id, field="edit_dub", marker="edit_dub_refunded", alone=True)


def supplement(video_id: str, field: str = "edit_supplement", marker: str = "edit_scenes_refunded", alone: bool = False) -> Dict[str, Any]:
    """-> {credits: n really put back, failed: bool}. Order: CLAIM the return on the row (one conditional write that blocks a second caller), then call the wallet, then write the marker
    (`parts_returned_*`, `edit_scenes_refunded`) ONLY when the wallet gave the credits back. A wallet that fails releases the claim, so a retry can return them; nothing says "returned" before it is true."""
    claimed = False
    try:
        item = _item(video_id)
        n = int(item.get(field) or 0) + (0 if alone else int(item.get("edit_cutout") or 0))   # R360: a split with no board returns the cut-out line with the boards (no layout, no cut-out)
        user = str(item.get("user_id") or "")
        if n <= 0 or not user or not item.get("charge") or item.get("refunded") or item.get("parts_returned_n") is not None:
            return {"credits": 0, "failed": False}
        breakdown = json.loads(item["charge"])
        n = min(n, sum(int(x["n"]) for x in breakdown))
        takes = dropped_parts.take_from(breakdown, n)
        try:
            dropped_parts._table().update_item(Key={"video_id": video_id}, UpdateExpression="SET edit_refund_claim = :t",   # noqa: SLF001
                                               ConditionExpression="attribute_not_exists(parts_returned_n) AND attribute_not_exists(refunded) AND attribute_not_exists(edit_refund_claim)",
                                               ExpressionAttributeValues={":t": True})
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return {"credits": 0, "failed": False}
            raise
        claimed = True
        ret = ledger.Return("part_dropped", video_id=video_id, attempt=int(item.get("retries") or 0), suffix="p1") if (ledger.enabled() or wallet._ledgered_charge(user, video_id, item)) else None   # noqa: SLF001
        back = int(wallet.refund(user, takes, ret=ret))   # (a ledgered return is once-only by its id: a replay gives 0 here and the marker below is still written)
        dropped_parts._table().update_item(Key={"video_id": video_id}, UpdateExpression="SET parts_returned_n = :n, parts_returned_takes = :t, " + marker + " = :t2 REMOVE edit_refund_claim",   # noqa: SLF001
                                           ExpressionAttributeValues={":n": n, ":t": json.dumps(takes, separators=(",", ":")), ":t2": True})
        claimed = False
        logger.info("EDIT_SUPPLEMENT_RETURNED video=%s credits=%s", video_id, back)
        return {"credits": back if back else n, "failed": False}
    except Exception:   # noqa: BLE001
        logger.exception("EDIT_SUPPLEMENT_RETURN_FAILED video=%s", video_id)
        if claimed:
            try:
                dropped_parts._table().update_item(Key={"video_id": video_id}, UpdateExpression="REMOVE edit_refund_claim")   # noqa: SLF001
            except Exception:   # noqa: BLE001
                logger.exception("EDIT_REFUND_CLAIM_NOT_RELEASED video=%s", video_id)
        _mark_failed(video_id, "supplement")
        return {"credits": 0, "failed": True}


def everything(video_id: str) -> Dict[str, Any]:
    """-> {credits, failed}. `wallet.refund_video` marks the row `refunded` before it pays; when the payment then fails that mark is taken off again so the person is not left unpaid and a retry
    (or the failure handler) can still return the charge."""
    item: Dict[str, Any] = {}
    try:
        item = _item(video_id)
        if not item:
            return {"credits": 0, "failed": False}
        back = int(wallet.refund_video(item, reason="nothing_visible"))
        logger.info("EDIT_NOTHING_VISIBLE_RETURNED video=%s credits=%s", video_id, back)
        return {"credits": back, "failed": False}
    except Exception:   # noqa: BLE001
        logger.exception("EDIT_NOTHING_VISIBLE_RETURN_FAILED video=%s", video_id)
        if item.get("charge") and not item.get("refunded"):
            try:
                dropped_parts._table().update_item(Key={"video_id": video_id}, UpdateExpression="REMOVE refunded, kept_credits")   # noqa: SLF001
            except Exception:   # noqa: BLE001
                logger.exception("EDIT_REFUND_MARK_NOT_RELEASED video=%s", video_id)
        _mark_failed(video_id, "all")
        return {"credits": 0, "failed": True}


def return_supplement(video_id: str) -> int:
    return int(supplement(video_id)["credits"])


def return_all(video_id: str) -> int:
    return int(everything(video_id)["credits"])
