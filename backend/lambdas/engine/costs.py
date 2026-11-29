"""Per-video cost accounting with a hard cap, kept on the video item (DynamoDB ADD is atomic)."""
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from decimal import Decimal
from typing import Optional

import boto3
from botocore.exceptions import ClientError

# Two thresholds per video, both length-aware (R199, docs/COST_CAP_AND_FALLBACK_2026-11-29.md "R199"):
#   SOFT (the alert threshold, the R198 formula): min(ceiling, max(floor, allowance x minutes asked)). Crossing it NEVER stops a video: it is recorded once (`cost_alert` on the video row, a log line,
#   a CloudWatch metric, a row for the owner console) so a video that is becoming unprofitable is seen. MAX_VIDEO_COST_USD is its floor, MAX_VIDEO_COST_PER_MIN_USD its allowance per minute asked,
#   MAX_VIDEO_COST_CEILING_USD its ceiling; MAX_VIDEO_COST_PER_MIN_USD=0 gives a flat soft threshold. Edits (`cost_r<n>` fields) keep their flat per-revision budget MAX_VIDEO_COST_USD as a hard stop.
#   HARD (the stop): min(ceiling, max(floor, allowance x minutes asked)), never below the soft threshold. Crossing it fails the video with CostHardCapExceeded: not retryable, not resumable.
MAX_COST_USD = float(os.environ.get("MAX_VIDEO_COST_USD", "1.50"))   # the SOFT floor (and an edit's flat budget): every video of up to MAX_COST_USD / MAX_COST_PER_MIN_USD minutes (7.5) has exactly this soft threshold
MAX_COST_PER_MIN_USD = float(os.environ.get("MAX_VIDEO_COST_PER_MIN_USD", "0.20"))
MAX_COST_CEILING_USD = float(os.environ.get("MAX_VIDEO_COST_CEILING_USD", "6.00"))
HARD_COST_USD = float(os.environ.get("HARD_VIDEO_COST_USD", "3.00"))   # the HARD floor: no video is ever stopped below it, whatever length it asked for or whether the length is known
HARD_COST_PER_MIN_USD = float(os.environ.get("HARD_VIDEO_COST_PER_MIN_USD", "0.40"))   # 12 minutes: 4.80, the owner's "about USD 5"; QA measured 1.3 to 1.6 for a 12-minute video
HARD_COST_CEILING_USD = float(os.environ.get("HARD_VIDEO_COST_CEILING_USD", "8.00"))   # nothing is allowed past this, whatever the settings say (the longest video is 12 minutes)

# $ per unit, estimates: override via env for your negotiated/current rates
TTS_PER_CHAR = {"gemini": float(os.environ.get("TTS_GEMINI_PER_CHAR", "0.000016")),    # ~$10/M audio tokens at ~25 tok/s, ~15 chars/s
                "openai": float(os.environ.get("TTS_OPENAI_PER_CHAR", "0.000018")),
                "polly": float(os.environ.get("TTS_POLLY_PER_CHAR", "0.000016")),    # neural: ~$16 per 1M characters (list price; verify)
                "mock": 0.0}


class CostCapExceeded(RuntimeError):
    """An edit passed its per-revision budget (flat MAX_VIDEO_COST_USD), or a video row written before R199 that failed on the old single cap (the video can continue now: `common/failure_kinds.py`)."""


class CostHardCapExceeded(CostCapExceeded):
    """The HARD cap of a video was passed (R199): the workflow fails it, it is NOT retryable and NOT resumable (`common/failure_kinds.py`, code `CostHardCapExceeded`), the person is told it is on our side."""


_LENGTHS: "OrderedDict[str, Optional[float]]" = OrderedDict()   # video id -> the minutes asked for (None: the row says none), kept for this container: the length never changes while a video is made
_LENGTHS_MAX = 256
_lengths_lock = threading.Lock()


def _length_cap(minutes: Optional[float], floor: float, per_min: float, ceiling: float) -> float:
    try:
        m = float(minutes) if minutes is not None else 0.0
    except (TypeError, ValueError):
        return floor
    if not (m > 0) or m != m or per_min <= 0:
        return floor
    return round(max(floor, min(max(ceiling, floor), per_min * m)), 6)


def soft_for(minutes: Optional[float]) -> float:
    """The SOFT (alert) threshold of a video that was asked to be `minutes` long: the floor (MAX_COST_USD) for every video up to 7.5 minutes or whose length is unknown, more for a longer one, never
    above the ceiling (and never below the floor, whatever the settings say). Crossing it records an alert; it never stops the video."""
    return _length_cap(minutes, MAX_COST_USD, MAX_COST_PER_MIN_USD, MAX_COST_CEILING_USD)


cap_for = soft_for   # the R198 name: that formula is now the soft threshold


def hard_for(minutes: Optional[float]) -> float:
    """The HARD cap: max(HARD floor, 0.40 x minutes asked), at most the hard ceiling, and never below the soft threshold of the same video. Crossing it fails the video (CostHardCapExceeded)."""
    return round(max(_length_cap(minutes, HARD_COST_USD, HARD_COST_PER_MIN_USD, HARD_COST_CEILING_USD), soft_for(minutes)), 6)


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


def stage_of_function() -> str:
    """The step of the workflow this container runs (from the Lambda's own name): where the cost was crossed."""
    name = os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "").lower()
    for needle, stage in (("plan", "planning"), ("beat", "producing"), ("timeline", "producing"), ("render", "producing"), ("audio", "producing"), ("finalize", "finishing"), ("recover", "recovery"), ("edit", "editing")):
        if needle in name:
            return stage
    return "unknown"


_ALERTED: "OrderedDict[str, bool]" = OrderedDict()   # videos whose soft alert this container knows is recorded: no read or write per charge after the first
_HARD_NOTED: "OrderedDict[str, bool]" = OrderedDict()   # the same for the hard stop
_alert_lock = threading.Lock()


def _remember(book: "OrderedDict[str, bool]", video_id: str) -> None:
    with _alert_lock:
        book[video_id] = True
        book.move_to_end(video_id)
        while len(book) > _LENGTHS_MAX:
            book.popitem(last=False)


def _seen(book: "OrderedDict[str, bool]", video_id: str) -> bool:
    with _alert_lock:
        return video_id in book


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _facts(video_id: str, table_name: Optional[str]) -> dict:
    """What the alert says about the video: the minutes asked, the planner, the look, the resolution (small fields of the row; the prompt is never copied)."""
    out: dict = {"minutes": None, "planner": "unknown", "look": "auto", "resolution": "default"}
    try:
        item = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).get_item(
            Key={"video_id": video_id}, ProjectionExpression="request_json, planner, #l, resolution", ExpressionAttributeNames={"#l": "look"}).get("Item") or {}
        opts = (json.loads(item.get("request_json") or "{}") or {}).get("options") or {}
        v = opts.get("target_minutes")
        out["minutes"] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None
        if item.get("planner") in ("v2", "v3", "v2-fallback"):
            out["planner"] = item["planner"]
        lk = item.get("look")
        out["look"] = str((lk.get("chosen") if isinstance(lk, dict) else None) or opts.get("look") or "auto")[:30]
        out["resolution"] = str(item.get("resolution") or opts.get("resolution") or "default")[:10]
    except Exception:   # noqa: BLE001 - the facts are information
        pass
    return out


def emit_metric(name: str, **props) -> None:
    """One CloudWatch metric through the function's log (embedded metric format: no API call, no permission), no dimension: each stage is its own account. The properties ride along in the same line."""
    try:
        print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": "videomk/Cost", "Dimensions": [[]], "Metrics": [{"Name": name, "Unit": "Count"}]}]},
                          name: 1, **props}))
    except Exception:   # noqa: BLE001
        pass


def _console_row(kind: str, video_id: str, fields: dict) -> None:
    """The row the owner console reads (usage table, partition `costalert:<UTC day>`, sort key `<video id>:<soft|hard>`: counts and small facts, no account id, no text). Best effort."""
    table = os.environ.get("USAGE_TABLE")
    if not table:
        return
    try:
        day = time.strftime("%Y-%m-%d", time.gmtime())
        item = {"user_id": f"costalert:{day}", "day": f"{video_id}:{kind}", "video_id": video_id, "kind": kind, "ttl": int(time.time()) + 100 * 86400,
                **{k: (Decimal(str(round(v, 6))) if isinstance(v, float) else v) for k, v in fields.items() if v is not None}}
        boto3.resource("dynamodb").Table(table).put_item(Item=item)
    except Exception:   # noqa: BLE001 - the console row is information: the video row, the log line and the metric are the record
        logging.warning("COST_ALERT_ROW_NOT_SAVED video=%s kind=%s", video_id, kind)


def _record(kind: str, video_id: str, total: float, threshold: float, part: Optional[str], table_name: Optional[str]) -> None:
    """Write `cost_alert` (soft) or `cost_hard_stop` (hard) on the video row ONCE (the first writer wins), then the log line, the metric and the console row. Never raises."""
    attr = "cost_alert" if kind == "soft" else "cost_hard_stop"
    book = _ALERTED if kind == "soft" else _HARD_NOTED
    try:
        facts = _facts(video_id, table_name)
        rec = {("threshold" if kind == "soft" else "cap"): Decimal(str(round(threshold, 6))), "cost_usd_at_cross": Decimal(str(round(total, 6))), "stage": stage_of_function(), "part": part or "",
               "minutes": Decimal(str(facts["minutes"])) if facts["minutes"] is not None else None, "planner": facts["planner"], "look": facts["look"], "resolution": facts["resolution"],
               "first_crossed_at": _now_iso()}
        rec = {k: v for k, v in rec.items() if v is not None}
        try:
            boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).update_item(
                Key={"video_id": video_id}, UpdateExpression="SET #a = :a", ConditionExpression="attribute_exists(video_id) AND attribute_not_exists(#a)",
                ExpressionAttributeNames={"#a": attr}, ExpressionAttributeValues={":a": rec})
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":   # recorded by another container (or the row is gone): nothing more to say
                _remember(book, video_id)
                return
            raise
        _remember(book, video_id)
        flat = {("threshold" if kind == "soft" else "cap"): float(threshold), "usd": float(total), "stage": rec["stage"], "part": part or "", "minutes": facts["minutes"], "planner": facts["planner"], "look": facts["look"],
                "resolution": facts["resolution"], "at": rec["first_crossed_at"]}
        if kind == "soft":
            logging.warning("VIDEO_COST_ALERT video=%s usd=%.4f threshold=%.2f stage=%s minutes=%s planner=%s", video_id, total, threshold, rec["stage"], facts["minutes"], facts["planner"])
            emit_metric("VideoCostAlert", video=video_id, usd=round(total, 4), threshold=round(threshold, 2), stage=rec["stage"])
        else:
            logging.error("VIDEO_COST_HARD_STOP video=%s usd=%.4f cap=%.2f stage=%s minutes=%s planner=%s", video_id, total, threshold, rec["stage"], facts["minutes"], facts["planner"])
            emit_metric("VideoCostHardStop", video=video_id, usd=round(total, 4), cap=round(threshold, 2), stage=rec["stage"])
        _console_row(kind, video_id, flat)
    except Exception:   # noqa: BLE001 - recording must never fail a charge or hide the stop itself
        logging.warning("COST_ALERT_NOT_RECORDED video=%s kind=%s", video_id, kind)


def _after_charge(video_id: str, total: float, part: Optional[str], table_name: Optional[str]) -> None:
    """After a successful charge to the video's `cost_usd`: if the total is past the SOFT threshold of this video, record it once. Costs nothing for a video under the soft floor (every charge of almost every video)."""
    if total <= MAX_COST_USD or _seen(_ALERTED, video_id):
        return
    try:
        soft = soft_for(requested_minutes(video_id, table_name))
        if total > soft:
            _record("soft", video_id, total, soft, part, table_name)
    except Exception:   # noqa: BLE001
        pass


def add_cost(video_id: str, usd: float, table_name: str | None = None, field: str = "cost_usd", part: str | None = None) -> float:
    """Atomically add `usd`. For the making of a video (`cost_usd`): it is refused only past the HARD cap (`hard_for`: the hard floor, or more for a long video; the length is read only when the floor
    refuses) with CostHardCapExceeded (the job fails, not retryable, quota refunded); a total past the SOFT threshold (`soft_for`) is recorded once as `cost_alert` and never stops the video.
    An edit's own field (`cost_r<n>`) keeps its flat budget and raises CostCapExceeded. With `part` the same amount is also added to the video's `c_<part>` attribute, so each video carries its own breakdown."""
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

    if field != "cost_usd":   # an edit's own per-revision budget, flat, as before
        try:
            return charge(MAX_COST_USD)
        except ClientError as e:
            if not refused(e):
                raise
            raise CostCapExceeded(f"video exceeded the ${MAX_COST_USD:.2f} cost cap") from e
    try:
        total = charge(HARD_COST_USD)   # the hard floor first: no extra call for any video that is under it (almost every charge)
    except ClientError as e:
        if not refused(e):
            raise
        floor_error = e
        cap = hard_for(requested_minutes(video_id, table_name))
        total = None
        if cap > HARD_COST_USD:
            try:
                total = charge(cap)
            except ClientError as e2:
                if not refused(e2):
                    raise
                floor_error = e2
        if total is None:
            _record("hard", video_id, current_cost(video_id, table_name, default=cap), cap, part, table_name)   # once per video; also makes sure the soft alert exists
            if not _seen(_ALERTED, video_id):
                _record("soft", video_id, current_cost(video_id, table_name, default=cap), soft_for(requested_minutes(video_id, table_name)), part, table_name)
            raise CostHardCapExceeded(f"video exceeded the ${cap:.2f} hard cost cap") from floor_error
    _after_charge(video_id, total, part, table_name)
    return total


def current_cost(video_id: str, table_name: Optional[str] = None, default: float = 0.0) -> float:
    """The video's `cost_usd` right now (one projected read), for a record: `default` when it cannot be read."""
    try:
        item = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).get_item(Key={"video_id": video_id}, ProjectionExpression="cost_usd").get("Item") or {}
        return float(item.get("cost_usd") or default)
    except Exception:   # noqa: BLE001
        return default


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
        logging.warning("CACHE_TOKENS_NOT_SAVED video=%s", video_id)


LAMBDA_GBS_USD = float(os.environ.get("LAMBDA_GBS_USD", "0.0000166667"))   # x86 Lambda, $ per GB-second (list price)


def render_cost(gbs: float) -> float:
    return round(max(0.0, float(gbs)) * LAMBDA_GBS_USD, 6)


def add_render(video_id: str, gbs: float, table_name: str | None = None) -> float:
    """Add the render chunks' compute to the video: `render_gbs` (GB-seconds) and `c_render` (USD, estimated from wall time x memory; the bill rounds to 1 ms and adds cold starts).
    NOT part of `cost_usd` and not under its hard cap (a 12-minute 4K render alone is about $1.9): the plans economics read `cost_usd + c_render`. Never raises."""
    usd = render_cost(gbs)
    if usd <= 0:
        return 0.0
    try:
        boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).update_item(
            Key={"video_id": video_id}, UpdateExpression="ADD c_render :c, render_gbs :g",
            ExpressionAttributeValues={":c": Decimal(str(usd)), ":g": Decimal(str(round(float(gbs), 2)))})
    except Exception:   # noqa: BLE001
        logging.warning("RENDER_COST_NOT_SAVED video=%s", video_id)
        return 0.0
    return usd
