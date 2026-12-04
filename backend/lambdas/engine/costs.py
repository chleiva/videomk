"""Per-video cost accounting with a hard cap, kept on the video item (DynamoDB ADD is atomic)."""
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from decimal import Decimal
from typing import Any, Dict, Optional

import boto3
from botocore.exceptions import ClientError

# Two thresholds per video, both on the video's TOTAL cost = cost_usd + c_render (`total_cost`: the render is NOT inside cost_usd; a 12-minute 4K video of the owner had cost_usd 1.58 and c_render 13.00), both length-aware in
# CREDIT-minutes (minutes asked x the resolution's credit multiplier, 4K = `format_options.MULTIPLIER_4K`, 3: what the video was sold for) and both checked where money is spent (`add_cost`, the start of each render chunk, `add_render`, finalize). (R199, docs/COST_CAP_AND_FALLBACK_2026-11-29.md "R199"):
#   SOFT (the alert threshold, the R198 formula): min(ceiling, max(floor, allowance x minutes asked)). Crossing it NEVER stops a video: it is recorded once (`cost_alert` on the video row, a log line,
#   a CloudWatch metric, a row for the owner console) so a video that is becoming unprofitable is seen. MAX_VIDEO_COST_USD is its floor, MAX_VIDEO_COST_PER_MIN_USD its allowance per minute asked,
#   MAX_VIDEO_COST_CEILING_USD its ceiling; MAX_VIDEO_COST_PER_MIN_USD=0 gives a flat soft threshold. Edits (`cost_r<n>` fields) keep their flat per-revision budget MAX_VIDEO_COST_USD as a hard stop.
#   HARD (the stop): min(ceiling, max(floor, allowance x minutes asked)), never below the soft threshold. Crossing it fails the video with CostHardCapExceeded: not retryable, not resumable.
MAX_COST_USD = float(os.environ.get("MAX_VIDEO_COST_USD", "1.50"))   # the SOFT floor (and an edit's flat budget): every video of up to MAX_COST_USD / MAX_COST_PER_MIN_USD minutes (7.5) has exactly this soft threshold
MAX_COST_PER_MIN_USD = float(os.environ.get("MAX_VIDEO_COST_PER_MIN_USD", "0.20"))
MAX_COST_CEILING_USD = float(os.environ.get("MAX_VIDEO_COST_CEILING_USD", "6.00"))
HARD_COST_USD = float(os.environ.get("HARD_VIDEO_COST_USD", "3.00"))   # the HARD floor: no video is ever stopped below it, whatever length it asked for or whether the length is known
HARD_COST_PER_MIN_USD = float(os.environ.get("HARD_VIDEO_COST_PER_MIN_USD", "0.40"))   # per CREDIT-minute (minutes asked x 4K's multiplier 3): 12 minutes 1080p 4.80, the owner's "about USD 5"; 12 minutes 4K would be 14.40, so the hard ceiling (10.00) binds
CREDIT_VALUE_USD = float(os.environ.get("CREDIT_VALUE_USD", "0.354"))   # R248: what a PAID credit of ledger scale 1 NETS us after the 15 % store fee at worst (Max yearly 0.354, Pro yearly 0.472). It was the GROSS 0.278, 18 % too high (docs/CREDITS_VS_COST_AUDIT_2026-11-30.md section 1.3). A video whose total cost passes paid credits x this is flagged `unprofitable`.
# The video row says more at Create (R248): `net_credit_usd` (the runtime knob net_credit_value_usd at that moment, per credit of scale 1) and `credit_scale` (the ledger unit the video was charged in): the value of ONE credit of that video is net / scale. This constant is the fallback for rows without them.
SOFT_EXTRA_FACTOR = float(os.environ.get("SOFT_EXTRA_FACTOR", "2.0"))   # R248: a video's attachments and source minutes (its `est_extra_usd`, estimated at Create by common/pricing.extras_cost_estimate_usd) raise the alert threshold by this many times the estimate
HARD_EXTRA_FACTOR = float(os.environ.get("HARD_EXTRA_FACTOR", "3.0"))   # ... and the hard cap by this many times (never above HARD_COST_CEILING_USD). No attachments and no sources: est_extra_usd is 0 and every threshold is exactly what it was
HARD_COST_CEILING_USD = float(os.environ.get("HARD_VIDEO_COST_CEILING_USD", "10.00"))   # nothing is allowed past this, whatever the settings say (the longest video is 12 minutes)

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
_BASIS: "OrderedDict[str, dict]" = OrderedDict()   # video id -> {multiplier, credits, free_credits}: what the video was sold for (does not change while it is made)
MAKING = ("STARTED_PROCESSING", "PLOT_CREATION", "ASSETS_CREATION")   # the statuses of a video being made (common/recovery.MAKING): thresholds are about the making of a video, not an edit of a finished one


def _length_cap(minutes: Optional[float], floor: float, per_min: float, ceiling: float, multiplier: float = 1.0) -> float:
    try:
        m = float(minutes) * float(multiplier) if minutes is not None else 0.0   # credit-minutes: the minutes asked x the resolution's credit multiplier (4K: 3), so a 4K video's allowance grows with what it was sold for
    except (TypeError, ValueError):
        return floor
    if not (m > 0) or m != m or per_min <= 0:
        return floor
    return round(max(floor, min(max(ceiling, floor), per_min * m)), 6)


def soft_for(minutes: Optional[float], multiplier: float = 1.0, extra_usd: float = 0.0) -> float:
    """The SOFT (alert) threshold on the video's TOTAL cost (`total_cost`) for a video asked to be `minutes` long at a resolution of credit `multiplier`: the floor (MAX_COST_USD) up to 7.5 credit-minutes or when
    the length is unknown, more for a longer or dearer one, never above the ceiling (and never below the floor). Crossing it records an alert; it never stops the video."""
    base = _length_cap(minutes, MAX_COST_USD, MAX_COST_PER_MIN_USD, MAX_COST_CEILING_USD, multiplier)
    return base if not extra_usd or extra_usd <= 0 else round(min(max(base, HARD_COST_CEILING_USD), base + SOFT_EXTRA_FACTOR * float(extra_usd)), 6)   # R248: the extras only ever add room (never above the hard ceiling)


cap_for = soft_for   # the R198 name: that formula is now the soft threshold


def hard_for(minutes: Optional[float], multiplier: float = 1.0, extra_usd: float = 0.0) -> float:
    """The HARD cap on the TOTAL cost: max(HARD floor, 0.40 x credit-minutes), at most the hard ceiling, and never below the soft threshold of the same video. Crossing it fails the video (CostHardCapExceeded)."""
    base = max(_length_cap(minutes, HARD_COST_USD, HARD_COST_PER_MIN_USD, HARD_COST_CEILING_USD, multiplier), soft_for(minutes, multiplier))
    if extra_usd and extra_usd > 0:   # R248: attachments and source minutes add room to the stop (a 3 x 40 minute job estimated at 1.1 had a 3.00 floor), never past the ceiling
        base = max(base, min(HARD_COST_CEILING_USD, base + HARD_EXTRA_FACTOR * float(extra_usd)))
    return round(base, 6)


def total_cost(item: dict) -> float:
    """The real cost of making a video: its tracked cost (`cost_usd`: models, speech, searches, photo and clip analysis, dictation; the parts c_script, c_speech, c_research, c_photos, c_stock, c_deck, c_stt, c_vidup,
    c_intake are INSIDE it) plus its render (`c_render`, Lambda compute of the render chunks; NOT in `cost_usd`)."""
    def f(k: str) -> float:
        try:
            return float((item or {}).get(k) or 0)
        except (TypeError, ValueError):
            return 0.0
    return round(f("cost_usd") + f("c_render"), 6)


def revenue_of(credits: float, free_credits: float, credit_value: Optional[float] = None) -> float:
    """What the video earned: the PAID credits it was charged x the value of a credit (CREDIT_VALUE_USD; 0 for a video made on free credits only: that is marketing, not an unprofitable sale)."""
    try:
        paid = max(0.0, float(credits or 0) - float(free_credits or 0))
    except (TypeError, ValueError):
        return 0.0
    return round(paid * (CREDIT_VALUE_USD if credit_value is None else credit_value), 6)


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


def _num(v: Any, default: float) -> float:
    try:
        return float(v) if v is not None and not isinstance(v, bool) else default
    except (TypeError, ValueError):
        return default


def _basis(video_id: str, table_name: Optional[str] = None) -> dict:
    """What the video was sold for: the credit multiplier of its resolution, the credits charged and how many of them were free. Read once per video per container; unknown = multiplier 1, no revenue."""
    with _lengths_lock:
        if video_id in _BASIS:
            return _BASIS[video_id]
    out = {"multiplier": 1.0, "credits": 0.0, "free_credits": 0.0, "resolution": "default", "credit_value": CREDIT_VALUE_USD, "extra_usd": 0.0}
    try:
        item = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).get_item(
            Key={"video_id": video_id}, ProjectionExpression="credits_charged, free_credits, credits_multiplier, resolution, request_json, credit_scale, net_credit_usd, est_extra_usd").get("Item") or {}
        opts = (json.loads(item.get("request_json") or "{}") or {}).get("options") or {}
        res = str(item.get("resolution") or opts.get("resolution") or "default")
        mult = item.get("credits_multiplier")
        if not isinstance(mult, (int, float, Decimal)) or isinstance(mult, bool) or not mult:
            from . import format_options
            mult = format_options.credits_multiplier(res)
        scale = max(1.0, _num(item.get("credit_scale"), 1.0))   # R248: the ledger unit of THIS video's credits (rows before the migration have none: 1)
        net = _num(item.get("net_credit_usd"), CREDIT_VALUE_USD) or CREDIT_VALUE_USD   # per credit of scale 1: the knob as it was at Create
        out = {"multiplier": float(mult), "credits": float(item.get("credits_charged") or 0), "free_credits": float(item.get("free_credits") or 0), "resolution": res[:10],
               "credit_value": net / scale, "extra_usd": max(0.0, _num(item.get("est_extra_usd"), 0.0))}
    except Exception:   # noqa: BLE001 - not remembered: the next call reads again
        return out
    with _lengths_lock:
        _BASIS[video_id] = out
        while len(_BASIS) > _LENGTHS_MAX:
            _BASIS.popitem(last=False)
    return out


def limits(video_id: str, table_name: Optional[str] = None) -> dict:
    """The soft threshold, the hard cap and the revenue of THIS video, all on its TOTAL cost: {soft, hard, revenue, minutes, multiplier, credits, free_credits}."""
    minutes, b = requested_minutes(video_id, table_name), _basis(video_id, table_name)
    extra = b["extra_usd"] if os.environ.get("COST_ALARM_COUNTS_EXTRAS", "1") != "0" else 0.0   # R248: the knob cost_alarm_counts_extras is stamped on the row as est_extra_usd = 0 when off; this env switch is the engine's own off switch
    return {"soft": soft_for(minutes, b["multiplier"], extra), "hard": hard_for(minutes, b["multiplier"], extra), "revenue": revenue_of(b["credits"], b["free_credits"], b["credit_value"]), "minutes": minutes,
            "multiplier": b["multiplier"], "credits": b["credits"], "free_credits": b["free_credits"], "resolution": b["resolution"], "credit_value": b["credit_value"], "extra_usd": extra}


PARTS = ("speech", "script", "research", "photos", "stock", "deck", "stt", "vidup", "intake", "reuse", "guard")   # what a cost paid for: narration, the script's language models, web research, the user's photos, stock photo/clip reviews (and the library brief, quality gate and policy checks of media on demand), the request check, W3.2 the translation and safety check of a video made again in another language (c_reuse, docs/MAKE_ANOTHER.md), R523 the guardrail's OUTPUT check of the finished plan and its one rewrite (c_guard, docs/GUARDRAILS_DESIGN.md)


def stage_of_function() -> str:
    """The step of the workflow this container runs (from the Lambda's own name): where the cost was crossed."""
    name = os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "").lower()
    for needle, stage in (("plan", "planning"), ("beat", "producing"), ("timeline", "producing"), ("render", "producing"), ("audio", "producing"), ("finalize", "finishing"), ("recover", "recovery"), ("edit", "editing")):
        if needle in name:
            return stage
    return "unknown"


_ALERTED: "OrderedDict[str, bool]" = OrderedDict()   # videos whose soft alert this container knows is recorded: no read or write per charge after the first
_HARD_NOTED: "OrderedDict[str, bool]" = OrderedDict()   # the same for the hard stop
_LOSS_NOTED: "OrderedDict[str, bool]" = OrderedDict()   # the same for "cost above revenue"
_RENDER_KNOWN: "OrderedDict[str, float]" = OrderedDict()   # the video's c_render as this container last saw it (so the atomic charge can leave room for it)
_alert_lock = threading.Lock()


def _remember(book: "OrderedDict[str, Any]", video_id: str, value: Any = True) -> None:
    with _alert_lock:
        book[video_id] = value
        book.move_to_end(video_id)
        while len(book) > _LENGTHS_MAX:
            book.popitem(last=False)


def _seen(book: "OrderedDict[str, Any]", video_id: str) -> bool:
    with _alert_lock:
        return video_id in book


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _facts(video_id: str, table_name: Optional[str]) -> dict:
    """What the alert says about the video: the planner and the look (small fields of the row; the prompt is never copied). Minutes, resolution and credits come from `limits`."""
    out: dict = {"planner": "unknown", "look": "auto"}
    try:
        item = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).get_item(
            Key={"video_id": video_id}, ProjectionExpression="request_json, planner, #l", ExpressionAttributeNames={"#l": "look"}).get("Item") or {}
        opts = (json.loads(item.get("request_json") or "{}") or {}).get("options") or {}
        if item.get("planner") in ("v2", "v3", "v2-fallback", "deck"):
            out["planner"] = item["planner"]
        lk = item.get("look")
        out["look"] = str((lk.get("chosen") if isinstance(lk, dict) else None) or opts.get("look") or "auto")[:30]
    except Exception:   # noqa: BLE001 - the facts are information
        pass
    return out


def emit_metric(name: str, **props) -> None:
    """One CloudWatch metric through the function's log (embedded metric format: no API call, no permission), no dimension: each stage is its own account. The properties ride along in the same line."""
    try:
        print(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": "videomk/Cost" if not os.environ.get("METRIC_STAGE") else "videomk/%s/Cost" % os.environ["METRIC_STAGE"], "Dimensions": [[]], "Metrics": [{"Name": name, "Unit": "Count"}]}]},
                          name: 1, **props}))
    except Exception:   # noqa: BLE001
        pass


def _console_row(kind: str, video_id: str, fields: dict) -> None:
    """The row the owner console reads (usage table, partition `costalert:<UTC day>`, sort key `<video id>:<soft|hard|loss>`: counts and small facts, no account id, no text). Best effort."""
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


ATTR = {"soft": "cost_alert", "hard": "cost_hard_stop", "loss": "unprofitable"}
BOOK = {"soft": _ALERTED, "hard": _HARD_NOTED, "loss": _LOSS_NOTED}


def _record(kind: str, video_id: str, cost: float, render: float, threshold: float, part: Optional[str], table_name: Optional[str], lim: dict) -> None:
    """Write `cost_alert` (soft), `cost_hard_stop` (hard) or `unprofitable` (total cost above revenue) on the video row ONCE (the first writer wins), then the log line, the metric and the console row.
    `cost` is the tracked cost (cost_usd), `render` the render cost (c_render): the total is their sum. Never raises."""
    attr, book, total = ATTR[kind], BOOK[kind], round(cost + render, 6)
    try:
        facts = _facts(video_id, table_name)
        key = {"soft": "threshold", "hard": "cap", "loss": "revenue_usd"}[kind]
        rec = {key: Decimal(str(round(threshold, 6))), "total_usd_at_cross": Decimal(str(total)), "cost_usd_at_cross": Decimal(str(round(cost, 6))), "render_usd_at_cross": Decimal(str(round(render, 6))),
               "stage": stage_of_function(), "part": part or "", "minutes": Decimal(str(lim["minutes"])) if lim["minutes"] is not None else None, "planner": facts["planner"], "look": facts["look"],
               "resolution": lim["resolution"], "credits_charged": Decimal(str(lim["credits"])), "free_credits": Decimal(str(lim["free_credits"])), "credit_value_usd": Decimal(str(round(lim.get("credit_value", CREDIT_VALUE_USD), 6))),
               "revenue_usd": Decimal(str(lim["revenue"])), "first_crossed_at": _now_iso()}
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
        flat = {("cap" if kind == "hard" else "threshold" if kind == "soft" else "revenue_usd"): float(threshold), "usd": total, "total_usd": total, "tracked_usd": round(cost, 6), "render_usd": round(render, 6),
                "stage": rec["stage"], "part": part or "", "minutes": lim["minutes"], "planner": facts["planner"], "look": facts["look"], "resolution": lim["resolution"], "credits": lim["credits"],
                "free_credits": lim["free_credits"], "revenue": lim["revenue"], "at": rec["first_crossed_at"]}
        if kind == "soft":
            logging.warning("VIDEO_COST_ALERT video=%s usd=%.4f threshold=%.2f stage=%s minutes=%s planner=%s render=%.2f", video_id, total, threshold, rec["stage"], lim["minutes"], facts["planner"], render)
            emit_metric("VideoCostAlert", video=video_id, usd=round(total, 4), threshold=round(threshold, 2), stage=rec["stage"])
        elif kind == "hard":
            logging.error("VIDEO_COST_HARD_STOP video=%s usd=%.4f cap=%.2f stage=%s minutes=%s planner=%s render=%.2f", video_id, total, threshold, rec["stage"], lim["minutes"], facts["planner"], render)
            emit_metric("VideoCostHardStop", video=video_id, usd=round(total, 4), cap=round(threshold, 2), stage=rec["stage"])
        else:
            logging.warning("VIDEO_UNPROFITABLE video=%s usd=%.4f revenue=%.2f credits=%s stage=%s minutes=%s render=%.2f", video_id, total, threshold, lim["credits"], rec["stage"], lim["minutes"], render)
            emit_metric("VideoCostUnprofitable", video=video_id, usd=round(total, 4), revenue=round(threshold, 2), stage=rec["stage"])
        _console_row(kind, video_id, flat)
    except Exception:   # noqa: BLE001 - recording must never fail a charge or hide the stop itself
        logging.warning("COST_ALERT_NOT_RECORDED video=%s kind=%s", video_id, kind)


def _touch_rows(video_id: str, item: dict, cost: float, render: float) -> None:
    """The finishing step refreshes the console rows of a video that was recorded: its total cost now (the render is added after the alert), so the list shows what the video really cost. Best effort."""
    table = os.environ.get("USAGE_TABLE")
    if not table:
        return
    for kind in ("soft", "hard", "loss"):
        rec = item.get(ATTR[kind])
        if not isinstance(rec, dict) or not rec.get("first_crossed_at"):
            continue
        try:
            boto3.resource("dynamodb").Table(table).update_item(
                Key={"user_id": "costalert:" + str(rec["first_crossed_at"])[:10], "day": f"{video_id}:{kind}"}, UpdateExpression="SET total_usd = :t, tracked_usd = :c, render_usd = :r",
                ConditionExpression="attribute_exists(user_id)", ExpressionAttributeValues={":t": Decimal(str(round(cost + render, 6))), ":c": Decimal(str(round(cost, 6))), ":r": Decimal(str(round(render, 6)))})
        except Exception:   # noqa: BLE001
            pass


def check_total(video_id: str, *, cost: Optional[float] = None, render: Optional[float] = None, part: Optional[str] = None, table_name: Optional[str] = None, enforce: bool = True,
                final: bool = False) -> float:
    """The check of the TOTAL cost (`cost_usd` + `c_render`) of a video that is being made, run where money is spent: after a charge past the soft floor, at the start of every render chunk, when a chunk's
    render cost is added, and when finalize starts. Records the soft alert, the hard stop and "cost above revenue" once each; with `enforce` raises CostHardCapExceeded past the hard cap. `final`: also refresh
    the console rows with the total as it is now. A video that is not being made (an edit of a finished one) is left alone. -> the total (0.0 when it could not be read)."""
    item = None
    if cost is None or render is None or final:
        try:
            item = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).get_item(
                Key={"video_id": video_id}, ProjectionExpression="cost_usd, c_render, #s, cost_alert, cost_hard_stop, unprofitable", ExpressionAttributeNames={"#s": "status"}, ConsistentRead=True).get("Item") or {}
        except Exception:   # noqa: BLE001 - an unreadable row never stops a video
            return 0.0
        if str(item.get("status") or "") not in MAKING:
            return total_cost(item)
        cost = float(item.get("cost_usd") or 0) if cost is None else cost
        render = float(item.get("c_render") or 0) if render is None else render
    _remember(_RENDER_KNOWN, video_id, render)
    total = round(cost + render, 6)
    try:
        lim = limits(video_id, table_name)
        if total > lim["soft"] and not _seen(_ALERTED, video_id):
            _record("soft", video_id, cost, render, lim["soft"], part, table_name, lim)
        if lim["revenue"] > 0 and total > lim["revenue"] and not _seen(_LOSS_NOTED, video_id):
            _record("loss", video_id, cost, render, lim["revenue"], part, table_name, lim)
        if total > lim["hard"]:
            if not _seen(_HARD_NOTED, video_id):
                if not _seen(_ALERTED, video_id):
                    _record("soft", video_id, cost, render, lim["soft"], part, table_name, lim)
                _record("hard", video_id, cost, render, lim["hard"], part, table_name, lim)
            if enforce:
                raise CostHardCapExceeded(f"video exceeded the ${lim['hard']:.2f} hard cost cap (total ${total:.2f}: cost ${cost:.2f} + render ${render:.2f})")
        if final and item is not None:
            _touch_rows(video_id, item, cost, render)
    except CostHardCapExceeded:
        raise
    except Exception:   # noqa: BLE001 - the check never breaks a video by itself
        logging.warning("COST_CHECK_FAILED video=%s", video_id)
    return total


def add_cost(video_id: str, usd: float, table_name: str | None = None, field: str = "cost_usd", part: str | None = None) -> float:
    """Atomically add `usd` to the video's tracked cost. For the making of a video (`cost_usd`) the HARD cap is on the TOTAL cost (`total_cost`: cost_usd + c_render): the charge is refused (CostHardCapExceeded: the job fails,
    not retryable, quota refunded) when it would pass the hard cap minus the render cost this container knows about, and after a charge past the soft floor `check_total` reads the whole row (the render cost too), records
    the soft alert and "cost above revenue" once each and raises past the hard cap. A total past the SOFT threshold never stops the video. An edit's own field (`cost_r<n>`) keeps its flat budget and raises
    CostCapExceeded. With `part` the same amount is also added to the video's `c_<part>` attribute, so each video carries its own breakdown."""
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
    render_known = _RENDER_KNOWN.get(video_id, 0.0)   # the render cost this container has seen for the video (0 before it has looked)
    try:
        total = charge(max(0.0, HARD_COST_USD - render_known))   # the hard floor first: no extra call for any video that is under it (almost every charge)
    except ClientError as e:
        if not refused(e):
            raise
        floor_error = e
        lim = limits(video_id, table_name)
        render = current_render(video_id, table_name)
        total = None
        if lim["hard"] - render > HARD_COST_USD - render_known:
            try:
                total = charge(lim["hard"] - render)
            except ClientError as e2:
                if not refused(e2):
                    raise
                floor_error = e2
        if total is None:
            cost_now = current_cost(video_id, table_name, default=lim["hard"])
            _remember(_RENDER_KNOWN, video_id, render)
            if not _seen(_HARD_NOTED, video_id):
                if not _seen(_ALERTED, video_id):
                    _record("soft", video_id, cost_now, render, lim["soft"], part, table_name, lim)
                _record("hard", video_id, cost_now, render, lim["hard"], part, table_name, lim)
            raise CostHardCapExceeded(f"video exceeded the ${lim['hard']:.2f} hard cost cap") from floor_error
    if video_id in _RENDER_KNOWN:   # this container has already looked at the whole row: from here the atomic charge keeps the hard cap, and only the alerts are decided locally (no read)
        total_now = total + _RENDER_KNOWN[video_id]
        lim = limits(video_id, table_name)
        if (total_now > lim["soft"] and not _seen(_ALERTED, video_id)) or (lim["revenue"] > 0 and total_now > lim["revenue"] and not _seen(_LOSS_NOTED, video_id)):
            check_total(video_id, cost=total, render=_RENDER_KNOWN[video_id], part=part, table_name=table_name)
    elif total > min(MAX_COST_USD, CREDIT_VALUE_USD) or HARD_COST_USD - render_known < total:   # past the value of one paid credit (a 1-minute video earns that much) or the soft floor: the whole row is looked at once (the render cost too)
        check_total(video_id, cost=total, part=part, table_name=table_name)
    return total


def current_cost(video_id: str, table_name: Optional[str] = None, default: float = 0.0) -> float:
    """The video's `cost_usd` right now (one projected read), for a record: `default` when it cannot be read."""
    try:
        item = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).get_item(Key={"video_id": video_id}, ProjectionExpression="cost_usd").get("Item") or {}
        return float(item.get("cost_usd") or default)
    except Exception:   # noqa: BLE001
        return default


def current_render(video_id: str, table_name: Optional[str] = None) -> float:
    """The video's `c_render` right now (one projected read, consistent): 0 when it has none or cannot be read."""
    try:
        item = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).get_item(Key={"video_id": video_id}, ProjectionExpression="c_render", ConsistentRead=True).get("Item") or {}
        return float(item.get("c_render") or 0)
    except Exception:   # noqa: BLE001
        return 0.0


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


ARM_PRICE_RATIO = float(os.environ.get("ARM_PRICE_RATIO", "0.8"))   # R295: Graviton Lambda is $0.0000133334 per GB-second against $0.0000166667 on x86 (list prices, eu-west-1): 0.8


def priced_gbs(seconds: float, context: Any, machine: Optional[str] = None) -> float:
    """GB-seconds of a step in x86 price units: wall time x the function's memory, times ARM_PRICE_RATIO when the function runs on arm64 (the render chunk functions since R295).
    `render_gbs` and `c_render` keep meaning "USD at the x86 list price per GB-second": an arm64 second is counted at 0.8 of an x86 second, so `render_cost` stays one number and the row shows the bill."""
    import platform
    gbs = max(0.0, float(seconds)) * float(getattr(context, "memory_limit_in_mb", 0) or 0) / 1024.0
    if (machine or platform.machine()).lower() in ("aarch64", "arm64"):
        gbs *= ARM_PRICE_RATIO
    return round(gbs, 2)


def render_cost(gbs: float) -> float:
    return round(max(0.0, float(gbs)) * LAMBDA_GBS_USD, 6)


def add_render(video_id: str, gbs: float, table_name: str | None = None, token: str | None = None) -> float:
    """Add a render step's compute to the video: `render_gbs` (GB-seconds) and `c_render` (USD, estimated from wall time x memory; the bill rounds to 1 ms and adds cold starts).
    Called by every render chunk when it has rendered (R199; it used to be added once by finalize, after the money was spent and never when finalize did not run), so the render cost is on the row while the
    video is being made. NOT part of `cost_usd` (the plans economics read `cost_usd + c_render`: `total_cost`), but under the TOTAL thresholds: the soft alert, "cost above revenue" and a hard stop are recorded
    here (this call never raises: the render is already paid; the next chunk's `check_total` stops the video). Never raises.
    `token` makes the add idempotent: the same token is counted ONCE per video (`render_billed`, a string set), so a step that runs again (a Step Functions retry, a recovery, a resume) is not counted twice
    (QA 29 Nov: 2 x USD 6.50 = the USD 13.00 on a video whose finalize timed out and ran again; docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md)."""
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
        res = boto3.resource("dynamodb").Table(table_name or os.environ.get("VIDEOS_TABLE", "Videos")).update_item(
            Key={"video_id": video_id}, UpdateExpression=expr, ReturnValues="UPDATED_NEW", ExpressionAttributeValues=values, **kw)
        attrs = res.get("Attributes", {})
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return 0.0   # already counted (a step that ran again): nothing to add
        logging.warning("RENDER_COST_NOT_SAVED video=%s", video_id)
        return 0.0
    except Exception:   # noqa: BLE001
        logging.warning("RENDER_COST_NOT_SAVED video=%s", video_id)
        return 0.0
    try:
        check_total(video_id, render=float(attrs.get("c_render") or usd), table_name=table_name, enforce=False)
    except Exception:   # noqa: BLE001
        pass
    return usd


def render_token(parts: Any) -> str:
    """A short stable token of what was billed: the sorted (key, gbs) pairs of the segments of one run (the same render result gives the same token, a different run another one)."""
    import hashlib
    return hashlib.sha1(repr(sorted((str(k), round(float(g), 2)) for k, g in parts)).encode("utf-8")).hexdigest()[:20]
