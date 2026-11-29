"""Per-video cost accounting with a hard cap, kept on the video item (DynamoDB ADD is atomic)."""
import json
import os
import threading
from collections import OrderedDict
from decimal import Decimal
from typing import Any, Dict, Optional

import boto3
from botocore.exceptions import ClientError

MAX_COST_USD = float(os.environ.get("MAX_VIDEO_COST_USD", "1.50"))   # the FLOOR of a video's cap: every video of up to MAX_COST_USD / MAX_COST_PER_MIN_USD minutes (7.5) has exactly this cap
# A length-aware cap (R198, docs/COST_CAP_AND_FALLBACK_2026-11-29.md): a 12-minute video's script and speech alone cost about $1.1 to $1.4 on QA, so a flat $1.50 failed it at its Beats step.
# cap = min(CEILING, max(floor, per-minute allowance x the minutes the person asked for)). MAX_VIDEO_COST_PER_MIN_USD=0 gives the old flat cap back; the ceiling is the absolute limit.
MAX_COST_PER_MIN_USD = float(os.environ.get("MAX_VIDEO_COST_PER_MIN_USD", "0.20"))
MAX_COST_CEILING_USD = float(os.environ.get("MAX_VIDEO_COST_CEILING_USD", "6.00"))

# $ per unit, estimates: override via env for your negotiated/current rates
TTS_PER_CHAR = {"gemini": float(os.environ.get("TTS_GEMINI_PER_CHAR", "0.000016")),    # ~$10/M audio tokens at ~25 tok/s, ~15 chars/s
                "openai": float(os.environ.get("TTS_OPENAI_PER_CHAR", "0.000018")),
                "polly": float(os.environ.get("TTS_POLLY_PER_CHAR", "0.000016")),    # neural: ~$16 per 1M characters (list price; verify)
                "mock": 0.0}


class CostCapExceeded(RuntimeError):
    pass


_LENGTHS: "OrderedDict[str, Optional[float]]" = OrderedDict()   # video id -> the minutes asked for (None: the row says none), kept for this container: the length never changes while a video is made
_LENGTHS_MAX = 256
_lengths_lock = threading.Lock()


def cap_for(minutes: Optional[float]) -> float:
    """The cost cap of a video that was asked to be `minutes` long: the floor (MAX_COST_USD) for every video up to 7.5 minutes or whose length is unknown, more for a longer one, never
    above the ceiling (and never below the floor, whatever the settings say)."""
    base = MAX_COST_USD
    try:
        m = float(minutes) if minutes is not None else 0.0
    except (TypeError, ValueError):
        return base
    if not (m > 0) or m != m or MAX_COST_PER_MIN_USD <= 0:
        return base
    return round(max(base, min(max(MAX_COST_CEILING_USD, base), MAX_COST_PER_MIN_USD * m)), 6)


def requested_minutes(video_id: str, table_name: Optional[str] = None) -> Optional[float]:
    """The length the person asked for, from the stored request of the video row (`request_json.options.target_minutes`); None when the row has none or cannot be read right now.
    Read once per video per container (a miss because of an error is not remembered, so the next call tries again)."""
    with _lengths_lock:
        if video_id in _LENGTHS:
            _LENGTHS.move_to_end(video_id)
            return _LENGTHS[video_id]
    try:
        res = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).get_item(Key={"video_id": video_id}, ProjectionExpression="request_json")
        raw = (res.get("Item") or {}).get("request_json")
        m = None
        if raw:
            opts = (json.loads(raw) or {}).get("options") or {}
            v = opts.get("target_minutes")
            m = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None
    except Exception:   # noqa: BLE001 - an unreadable row never raises the cap: the floor applies this time
        return None
    with _lengths_lock:
        _LENGTHS[video_id] = m
        while len(_LENGTHS) > _LENGTHS_MAX:
            _LENGTHS.popitem(last=False)
    return m


PARTS = ("speech", "script", "research", "photos", "stock", "deck", "stt", "vidup", "intake")   # what a cost paid for: narration, the script's language models, web research, the user's photos, stock photo/clip reviews (and the library brief, quality gate and policy checks of media on demand), the request check


def add_cost(video_id: str, usd: float, table_name: str | None = None, field: str = "cost_usd", part: str | None = None) -> float:
    """Atomically add `usd`; raises CostCapExceeded (job fails, quota refunded) if the video's cap would be passed (`cap_for`: the floor, or more for a long video; the length is read only when the floor refuses).
    With `part` the same amount is also added to the video's `c_<part>` attribute, so each video carries its own breakdown."""
    if not field.replace("_", "").isalnum():
        raise ValueError("bad cost field")
    if part is not None and part not in PARTS:
        raise ValueError("bad cost part")
    if usd <= 0:  # nothing to record (e.g. mock provider); also avoids a no-op write
        return 0.0
    table = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos"))

    def charge(cap: float) -> float:
        res = table.update_item(
            Key={"video_id": video_id},
            UpdateExpression="ADD #f :c" + (", #p :c" if part else ""),
            ConditionExpression="attribute_not_exists(#f) OR #f <= :room",
            ExpressionAttributeNames={"#f": field, **({"#p": f"c_{part}"} if part else {})},
            ExpressionAttributeValues={":c": Decimal(str(round(usd, 6))), ":room": Decimal(str(round(cap - usd, 6)))},
            ReturnValues="UPDATED_NEW",
        )
        return float(res.get("Attributes", {}).get(field, usd))

    def refused(e: ClientError) -> bool:
        return e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"

    try:
        return charge(MAX_COST_USD)   # the floor first: no extra call for any video that is under it (almost every charge)
    except ClientError as e:
        if not refused(e):
            raise
        floor_error = e
    cap = cap_for(requested_minutes(video_id, table_name)) if field == "cost_usd" else MAX_COST_USD   # only the making of the video is length-aware; an edit's own per-revision budget is as it was
    if cap > MAX_COST_USD:
        try:
            return charge(cap)
        except ClientError as e:
            if not refused(e):
                raise
            floor_error = e
    raise CostCapExceeded(f"video exceeded the ${cap:.2f} cost cap") from floor_error


def add_tokens(video_id: str, tokens: dict, table_name: str | None = None) -> None:
    """Add token counts (today: `cache_read_tokens`, `cache_write_tokens` of prompt caching) to the video item. Information only: never raises."""
    names = {k: v for k, v in tokens.items() if k in ("cache_read_tokens", "cache_write_tokens") and int(v) > 0}
    if not names:
        return
    try:
        boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).update_item(
            Key={"video_id": video_id}, UpdateExpression="ADD " + ", ".join(f"#{i} :{i}" for i in range(len(names))),
            ExpressionAttributeNames={f"#{i}": k for i, k in enumerate(names)}, ExpressionAttributeValues={f":{i}": int(v) for i, v in enumerate(names.values())})
    except Exception:   # noqa: BLE001 - a counter must never fail a video
        import logging
        logging.warning("CACHE_TOKENS_NOT_SAVED video=%s", video_id)


LAMBDA_GBS_USD = float(os.environ.get("LAMBDA_GBS_USD", "0.0000166667"))   # x86 Lambda, $ per GB-second (list price)


def render_cost(gbs: float) -> float:
    return round(max(0.0, float(gbs)) * LAMBDA_GBS_USD, 6)


def add_render(video_id: str, gbs: float, table_name: str | None = None, token: str | None = None) -> float:
    """Add the render chunks' compute to the video: `render_gbs` (GB-seconds) and `c_render` (USD, estimated from wall time x memory; the bill rounds to 1 ms and adds cold starts).
    NOT part of `cost_usd` and not under its hard cap (a 12-minute 4K cartoon render is about $6.5, measured 29 Nov: docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md): the plans economics read `cost_usd + c_render`. Never raises.
    `token` makes the add idempotent: the same token is counted ONCE per video (`render_billed`, a string set). The finalize step runs again after a Step Functions retry, a recovery or a
    resume with the SAME render result: without a token a retried finalize counted the whole render twice (QA 29 Nov: 2 x USD 6.50 = the USD 13.00 on a video whose finalize timed out)."""
    usd = render_cost(gbs)
    if usd <= 0:
        return 0.0
    values: Dict[str, Any] = {":c": Decimal(str(usd)), ":g": Decimal(str(round(float(gbs), 2)))}
    expr, cond = "ADD c_render :c, render_gbs :g", None
    if token:
        expr += ", render_billed :set"
        cond = "attribute_not_exists(render_billed) OR NOT contains(render_billed, :tok)"
        values.update({":set": {str(token)[:64]}, ":tok": str(token)[:64]})
    try:
        kw: Dict[str, Any] = {"ConditionExpression": cond} if cond else {}
        boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).update_item(Key={"video_id": video_id}, UpdateExpression=expr, ExpressionAttributeValues=values, **kw)
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return 0.0   # already counted (a finalize that ran again): nothing to add
        import logging
        logging.warning("RENDER_COST_NOT_SAVED video=%s", video_id)
        return 0.0
    except Exception:   # noqa: BLE001
        import logging
        logging.warning("RENDER_COST_NOT_SAVED video=%s", video_id)
        return 0.0
    return usd


def render_token(parts: Any) -> str:
    """A short stable token of what was billed: the sorted (key, gbs) pairs of the segments of one run (the same render result gives the same token, a different run another one)."""
    import hashlib
    return hashlib.sha1(repr(sorted((str(k), round(float(g), 2)) for k, g in parts)).encode("utf-8")).hexdigest()[:20]
