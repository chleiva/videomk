"""Video upload (docs/VIDEO_UPLOAD_2026-11-28.md): the person's own short clips as scene material. This module is the shared core: limits, keys, the clip record,
the caps (per account and day, global money ceiling), the kill switches, the description the planner reads and the placement rules. No media work here (vidup_media.py)
and no network.

Records live in the existing usage table (no new table; the launcher already reads it), UTC days, a TTL on every item:
  {user_id: 'vidrec:<user>',  day: <clip id>}     the clip: status, metadata, description, costs, keys           (TTL 15 days)
  {user_id: 'vidup:<user>',   day: 'YYYY-MM-DD'}  n    clips this account started today (the daily cap, atomic ADD with a condition)
  {user_id: 'vidup:global',   day: 'YYYY-MM-DD'}  micros   money reserved/spent by ALL accounts today, in millionths of a dollar (the ceiling)
  {user_id: 'vidhash:<user>', day: <sha256>}      clip   the ready clip this account already has for that exact file (never analysed twice)
  {user_id: 'vidbad',         day: <sha256>}      a file that was refused: refused again without a single paid call                (TTL 30 days)

Status: pending (slot made, nothing uploaded) -> analysing -> ready | rejected | failed. Only `ready` is ever usable. `rejected` = the checks said no (nothing stored,
nothing passed on). `failed` = the checks could not run (fails closed, same result for the video; the daily count is given back).
"""
import datetime
import hashlib
import logging
import os
import re
import time
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import boto3
from botocore.exceptions import ClientError

from common import entitlements, ops_switches, photo_ids, plans

logger = logging.getLogger()

STOP_SWITCH = "stop_video_upload"
ID_RE = re.compile(r"^[0-9a-f]{32}$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
CLIP_ID_RE = re.compile(r"^V[1-9][0-9]{0,2}$")   # the planner's id of one of the person's own clips: V1 ... V999 (the total is at most 500). It was ^V[1-9]$ in the engine, so V10 and up were taken for stock footage (R243)


def is_clip_id(value: Any) -> bool:
    """True when `value` (any case, spaces around) names one of the person's own clips: V1 ... V999."""
    return bool(CLIP_ID_RE.match(str(value or "").strip().upper()))
MAX_IDS_PER_VIDEO = photo_ids.MAX_PHOTOS   # R230: the technical backstop of videos in one video (it was 6): photos and videos share ONE total, the plan's (`photos_per_video_<plan>`), at most this

MAX_BYTES = 150 * 1024 * 1024       # the file as uploaded, i.e. the cut the phone made, FLOOR of the allowance (5 s of 4K at 200 Mbps is about 125 MB); `max_bytes_for(used)` raises it with the clip length; the presigned POST enforces it
USED_SECONDS = 15.0                 # the CODE DEFAULT of how many seconds of a video a clip uses (R243: was 5). The live value is the plans knob `video_clip_seconds` (`used_seconds(cfg)`); records carry the value they were made with
HARD_MAX_USED_SECONDS = 20.0        # the ceiling of that knob = engine/clips.MAX_CLIP_SECONDS: the engine decodes at most this much of one clip
MIN_USED_SECONDS = 3.0
MAX_BYTES_PER_SECOND = 15 * 1024 * 1024   # 120 Mbps: a 4K60 phone clip is 50 to 100 Mbps (HEVC) or up to about 120 (H.264); the upload allowance grows at this rate, never below MAX_BYTES
MAX_SOURCE_SECONDS = 600.0          # a longer file is refused up front (the apps cut the first 5 s on the phone, so a long file only reaches us from an old app or a web browser)
LIBRARY_MAX_SOURCE_SECONDS = 4 * 3600.0   # a RAW library video (R216): read by ranged requests, so its length costs nothing; 4 hours is a sanity bound (20 GB of 4K60 phone video is 30 to 50 minutes, of 1080p30 about 2 hours)
MIN_SIDE, MAX_SIDE, MAX_PIXELS = 64, 4096, 3840 * 2160
MAX_FPS = 120.0
MEZZ_LONG_SIDE = 1920               # the mezzanine is never larger than 1080p-class; smaller sources are never enlarged
MEZZ_FPS = 30
MIME_OK = ("video/mp4", "video/quicktime", "video/webm")
CONTAINERS_OK = ("mov,mp4,m4a,3gp,3g2,mj2", "matroska,webm")
CODECS_OK = ("h264", "hevc", "vp8", "vp9", "av1", "mpeg4")
UPLOAD_SECONDS = 900                # validity of the presigned upload
SIGNED_GET_SECONDS = 900

# money: list prices in USD (llm.DEFAULT_PRICES, stt.RATE_PER_MINUTE_USD); the worst case is what the ceiling reserves per clip
WORST_CASE_USD = 0.03               # reserved for every analysis before it starts; settled to the real cost after (docs section 7)
INTAKE_CHECK_USD = 0.0006           # the text safety check of a transcript (the planning ceiling and the figure used when the check cannot say what it cost; the real figure (intake.Check.cost_usd) is recorded when it can
LAMBDA_USD_PER_GB_S = 0.0000166667  # x86 list price
ANALYSE_MEMORY_GB = 6.0           # about 3.5 vCPU: the 4K decode scales with the cores, so the run is short and costs about the same as at 2 GB

TTL_RECORD_S = 15 * 86400
TTL_COUNTER_S = 3 * 86400
TTL_BAD_S = 30 * 86400

PENDING, ANALYSING, READY, REJECTED, FAILED = "pending", "analysing", "ready", "rejected", "failed"


class Refused(Exception):
    """`error` is the plans.PlanError that carries the localized answer (HTTP status, stable code)."""

    def __init__(self, error: plans.PlanError):
        super().__init__(error.code)
        self.error = error


class Paused(Exception):
    pass


def _table():
    return boto3.resource("dynamodb").Table(os.environ["USAGE_TABLE"])


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ----------------------------------------------------------------------------- keys (one private bucket; every key starts with the account)
def in_key(user: str, cid: str) -> str:
    return f"in/{user}/{cid}"                 # the original as uploaded: deleted by the worker as soon as it has read it; a lifecycle rule removes strays after a day


def out_prefix(user: str, cid: str) -> str:
    return f"clips/{user}/{cid}/"             # what the person keeps: expires after 14 days unless used (lifecycle rule)


def mezz_key(user: str, cid: str) -> str:
    return out_prefix(user, cid) + "mezz.mp4"


def audio_key(user: str, cid: str) -> str:
    return out_prefix(user, cid) + "audio.m4a"


def thumb_key(user: str, cid: str) -> str:
    return out_prefix(user, cid) + "thumb.jpg"


# ----------------------------------------------------------------------------- switches, rights, caps
def paused(cfg: Dict[str, Any]) -> bool:
    return (not cfg["vidup_enabled"]) or ops_switches.stopped(STOP_SWITCH)


def retired(cfg: Optional[Dict[str, Any]] = None) -> bool:
    """R227: the 5-second clip path is retired (knob `vidup_retired`, plans config, runtime, OFF by default). New clips, and Create requests that carry clips, answer 503 `video_upload_paused`; the capabilities block says unavailable.
    It is NOT part of `paused()` / `check()`: My media videos (R216) share `check` and keep working. Existing clips can still be read and deleted."""
    cfg = plans.config() if cfg is None else cfg
    return bool(cfg.get("vidup_retired"))


def retired_refusal(plan: str = "free", user: str = "", where: str = "") -> "plans.PlanError":
    """The refusal of a retired clip path: the code and sentence released apps already show for a paused clip upload (`video_upload_paused`, `vidup.paused`)."""
    plans.log_clip_refusal(where or "vidup.retired", "video_upload_paused", user=user, plan=plan, status=503)
    return plans.PlanError("video_upload_paused", "vidup.paused", status=503, plan=plan, requires_plan=None, feature="video_upload")


def unlimited_clips_per_day() -> int:
    """Staff, test and owner accounts: no plan cap, only a hidden abuse ceiling of clip analyses a day (R186 follow-up, 29 Nov). The day's money ceiling (`vidup_global_daily_usd`) still applies to everybody."""
    return int(os.environ.get("UNLIMITED_DAILY_VIDEO_CLIPS", "500"))


def used_seconds(cfg: Optional[Dict[str, Any]] = None) -> float:
    """How many seconds of a video one clip uses NOW: the plans knob `video_clip_seconds` (3 to 20), the code default when it is not set. The apps cut this much on the phone
    (capabilities.video_upload.used_seconds); the server cuts the same from My media; every clip record keeps the value it was made with (`rec_used_seconds`)."""
    try:
        cfg = plans.config() if cfg is None else cfg
        v = float(cfg.get("video_clip_seconds") or USED_SECONDS)
    except Exception:   # noqa: BLE001 - the knob never stops an upload
        v = USED_SECONDS
    return float(min(HARD_MAX_USED_SECONDS, max(MIN_USED_SECONDS, v)))


MIN_CUT_SECONDS = 2.5               # R251: the shortest MOMENT cut from a long video (the digest's moments are 2.5 to 20 s); the knob `video_clip_seconds` keeps its own floor (MIN_USED_SECONDS)


def rec_used_seconds(rec: Optional[Dict[str, Any]]) -> float:
    """The length a clip record was made for (stamped by the API when the slot or the preparation was made); the worker has no access to the knob, so it reads this. Old records: the default."""
    try:
        v = float((rec or {}).get("used_seconds") or USED_SECONDS)
    except (TypeError, ValueError):
        v = USED_SECONDS
    floor = MIN_CUT_SECONDS if (rec or {}).get("moment") else MIN_USED_SECONDS   # R251: a record made for a moment (`moment: true`) is cut at exactly the moment's length (at least 2.5 s)
    return float(min(HARD_MAX_USED_SECONDS, max(floor, v)))


def max_bytes_for(used: float) -> int:
    """The largest upload of a clip that uses `used` seconds: 150 MB for up to 10 s, then 15 MB a second (20 s: 300 MB)."""
    return int(max(MAX_BYTES, float(used) * MAX_BYTES_PER_SECOND))


MAX_BYTES_HARD = max_bytes_for(HARD_MAX_USED_SECONDS)   # what the worker accepts whatever the knob says (the API enforces the knob's own number)


def is_unlimited(user: str) -> bool:
    try:
        from common import wallet
        return bool(wallet.is_unlimited(user))
    except Exception:   # noqa: BLE001 - reading the flag never stops an answer; an unreadable flag is "not unlimited"
        return False


def unlimited_rights(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What an unlimited (staff / test) account may do with video clips: Max's rights, clips never held by the plan table, only the hidden daily ceiling. ONE definition for
    `check` (the clip API and My media), `plans.check_create` (the launcher) and `capabilities` (what the apps are told), so the three can never disagree (R209)."""
    cfg = plans.config() if cfg is None else cfg
    r = plans.rights("max", cfg)
    r["video_upload"] = True
    r["video_clips_per_day"] = unlimited_clips_per_day()
    r["video_clips_per_video"] = MAX_IDS_PER_VIDEO   # R230: photos and videos share one total; an unlimited account only has the technical backstop
    return r


def plan_rights(user: str, cfg: Optional[Dict[str, Any]] = None) -> Tuple[str, Dict[str, Any]]:
    cfg = plans.config() if cfg is None else cfg
    ent = entitlements.effective(user)
    unlimited = bool(ent["unlimited"]) or (not plans.enabled() and is_unlimited(user))   # where plans are off `effective` knows no flag; capabilities always read it, so check must too
    if unlimited:   # staff and test accounts (never in production): Max's rights, a ceiling of their own
        return "max", unlimited_rights(cfg)
    return ent["plan"], plans.rights(ent["plan"], cfg)


def check(user: str, cfg: Optional[Dict[str, Any]] = None) -> Tuple[str, Dict[str, Any]]:
    """The plan and its rights, or raises Paused / Refused (the plan lacks the right). Before any cost. Every refusal leaves one VIDEO_CLIP_REFUSED log line."""
    cfg = plans.config() if cfg is None else cfg
    if paused(cfg):
        plans.log_clip_refusal("vidup.check", "video_upload_paused", user=user, status=503)
        raise Paused()
    plan, r = plan_rights(user, cfg)
    if not r.get("video_upload") or int(r.get("video_clips_per_day") or 0) <= 0:
        plans.log_clip_refusal("vidup.check", "video_upload_plan", user=user, plan=plan, status=403)
        raise Refused(plans.PlanError("video_upload_plan", "plan.video_upload", plan=plan, requires_plan=plans.lowest_plan(lambda x: x.get("video_upload"), cfg), feature="video_upload"))
    return plan, r


def _quota_error(plan: str, r: Dict[str, Any], cfg: Dict[str, Any], scope: str) -> plans.PlanError:
    nxt = plans.lowest_plan(lambda x: x["video_clips_per_day"] > r["video_clips_per_day"], cfg) if scope == "user" else None
    return plans.PlanError("video_upload_quota" if scope == "user" else "video_upload_paused", "vidup.quota" if scope == "user" else "vidup.paused", status=429 if scope == "user" else 503,
                           plan=plan, requires_plan=nxt, feature="video_upload", limit={"video_clips_per_day": int(r["video_clips_per_day"])})


def used_today(user: str, day: Optional[str] = None) -> int:
    return int((_table().get_item(Key={"user_id": f"vidup:{user}", "day": day or today()}).get("Item") or {}).get("n") or 0)


def spent_today(day: Optional[str] = None) -> float:
    return float((_table().get_item(Key={"user_id": "vidup:global", "day": day or today()}).get("Item") or {}).get("micros") or 0) / 1_000_000


def reserve_clip(user: str, plan: str, r: Dict[str, Any], cfg: Dict[str, Any]) -> str:
    """Count one clip against today's allowance of this account (atomic, with a condition). Returns the day. Raises Refused 429 `video_upload_quota`."""
    day, cap = today(), int(r["video_clips_per_day"])
    try:
        _table().update_item(Key={"user_id": f"vidup:{user}", "day": day}, UpdateExpression="ADD n :one SET #t = :ttl", ExpressionAttributeNames={"#t": "ttl"},
                             ConditionExpression="attribute_not_exists(n) OR n < :cap", ExpressionAttributeValues={":one": 1, ":cap": cap, ":ttl": int(time.time()) + TTL_COUNTER_S})
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            plans.log_clip_refusal("vidup.reserve_clip", "video_upload_quota", user=user, plan=plan, status=429)
            raise Refused(_quota_error(plan, r, cfg, "user")) from e
        raise
    return day


def release_clip(user: str, day: str) -> None:
    """Give a clip back to today's allowance (the checks could not run: not the person's doing). Best effort, never below zero."""
    try:
        _table().update_item(Key={"user_id": f"vidup:{user}", "day": day}, UpdateExpression="ADD n :neg", ConditionExpression="attribute_exists(n) AND n > :z",
                             ExpressionAttributeValues={":neg": -1, ":z": 0})
    except ClientError:
        pass


def _micros(usd: float) -> int:
    return int(round(float(usd) * 1_000_000))


def _add_global(day: str, micros: int, ceiling: Optional[int]) -> None:
    kw: Dict[str, Any] = {}
    vals: Dict[str, Any] = {":n": micros, ":ttl": int(time.time()) + TTL_COUNTER_S}
    if ceiling is not None:
        kw["ConditionExpression"] = "attribute_not_exists(micros) OR micros <= :room"
        vals[":room"] = ceiling - micros
    _table().update_item(Key={"user_id": "vidup:global", "day": day}, UpdateExpression="ADD micros :n SET #t = :ttl", ExpressionAttributeNames={"#t": "ttl"}, ExpressionAttributeValues=vals, **kw)


USER_USD_KNOB = "vidup_user_daily_usd_{plan}"
DAILY_LIMIT_CODE = "upload_daily_limit"


def user_cap_usd(user: str, cfg: Optional[Dict[str, Any]] = None) -> Optional[Tuple[str, float]]:
    """R397: (plan, USD a UTC day) of this account's own analysis allowance, or None when it has none: staff / unlimited accounts, and a knob set to 0. The plan is the account's CURRENT one
    (`entitlements.effective`: a lapsed or cancelled paid plan is free). The knobs are `vidup_user_daily_usd_free|pro|max`."""
    cfg = plans.config() if cfg is None else cfg
    try:
        ent = entitlements.effective(user)
        plan = ent["plan"] if ent["plan"] in plans.PLANS else "free"
        if bool(ent["unlimited"]) or (not plans.enabled() and is_unlimited(user)):
            return None
    except Exception:   # noqa: BLE001 - an unreadable plan is the lowest one; the cap never stops on a read error
        plan = "free"
    cap = float(cfg.get(USER_USD_KNOB.format(plan=plan)) or 0.0)
    return (plan, cap) if cap > 0 else None


def _user_day_key(day: str) -> str:
    return f"usd:{day}"   # the same partition as the clip count (`vidup:<user>`, so the IAM statement `vidup:*` and the account deletion already cover it); the sort key cannot clash with a plain date


def user_spent_today(user: str, day: Optional[str] = None) -> float:
    item = _table().get_item(Key={"user_id": f"vidup:{user}", "day": _user_day_key(day or today())}).get("Item") or {}
    return float(item.get("micros") or 0) / 1_000_000


def next_reset() -> Tuple[str, int]:
    """(ISO time, seconds from now) of the next 00:00 UTC, when every daily counter starts again."""
    now = int(time.time())
    nxt = (now // 86400 + 1) * 86400
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(nxt)), nxt - now


def _add_user(user: str, day: str, micros: int, ceiling: Optional[int]) -> None:
    kw: Dict[str, Any] = {}
    vals: Dict[str, Any] = {":n": micros, ":ttl": int(time.time()) + TTL_COUNTER_S}
    if ceiling is not None:
        kw["ConditionExpression"] = "(attribute_not_exists(micros) AND :n <= :ceil) OR micros <= :room"   # strict: even the first reservation of the day must fit (the global guard lets a first one through)
        vals[":room"], vals[":ceil"] = ceiling - micros, ceiling
    _table().update_item(Key={"user_id": f"vidup:{user}", "day": _user_day_key(day)}, UpdateExpression="ADD micros :n SET #t = :ttl", ExpressionAttributeNames={"#t": "ttl"}, ExpressionAttributeValues=vals, **kw)


def daily_limit_error(plan: str, cap_usd: float) -> plans.PlanError:
    at, secs = next_reset()
    return plans.PlanError(DAILY_LIMIT_CODE, "vidup.daily_limit", status=429, plan=plan, requires_plan=None, feature="video_upload",
                           limit={"cap_usd": round(float(cap_usd), 2), "resets_at": at, "resets_in_s": secs})


def reserve_budget(plan: str, r: Dict[str, Any], cfg: Dict[str, Any], usd: float = WORST_CASE_USD, user: Optional[str] = None) -> str:
    """The budget guard: reserve the worst case of ONE analysis against the account's own daily allowance (R397, only with `user`: knobs `vidup_user_daily_usd_*`; Refused 429
    `upload_daily_limit`, the clip is DEFERRED, never failed) and then against today's global ceiling (knob vidup_global_daily_usd; Refused 503 `video_upload_paused`
    when the day's total would pass it). Both are atomic conditional adds, so concurrent reservations cannot pass either cap. Returns the day (settle and release use the same one)."""
    day = today()
    mine = user_cap_usd(user, cfg) if user else None
    if user:   # every reservation of an account is counted, capped or not (exempt accounts and knob 0 have no ceiling), so settle and release are always symmetric
        try:
            _add_user(user, day, _micros(usd), _micros(mine[1]) if mine else None)
        except ClientError as e:
            if mine and e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                plans.log_clip_refusal("vidup.reserve_budget", DAILY_LIMIT_CODE, user=user, plan=mine[0], unlimited=False, status=429)
                raise Refused(daily_limit_error(mine[0], mine[1])) from e
            raise
    try:
        _add_global(day, _micros(usd), _micros(float(cfg["vidup_global_daily_usd"])))
    except ClientError as e:
        if user:
            release_budget(day, usd, user=user, only_user=True)   # the account's share goes back: the global ceiling said no, not the account
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            plans.log_clip_refusal("vidup.reserve_budget", "video_upload_paused", plan=plan, unlimited=False, status=503)   # the day's money ceiling: nobody in particular
            raise Refused(_quota_error(plan, r, cfg, "global")) from e
        raise
    return day


def settle_budget(day: str, reserved_usd: float, actual_usd: float, user: Optional[str] = None) -> None:
    delta = _micros(actual_usd) - _micros(reserved_usd)
    if delta:
        _add_global(day, delta, None)   # no condition: the work is already paid for; at most one clip over, the next one is refused
        if user:
            _settle_user(user, day, delta)


def _settle_user(user: str, day: str, delta: int) -> None:
    try:
        _add_user(user, day, delta, None)
    except Exception:   # noqa: BLE001 - the account's own counter is never worth failing a finished analysis
        logger.exception("VIDUP_USER_SETTLE_FAILED")


def release_budget(day: str, reserved_usd: float, user: Optional[str] = None, only_user: bool = False) -> None:
    try:
        if not only_user:
            _add_global(day, -_micros(reserved_usd), None)
    except Exception:   # noqa: BLE001
        logger.exception("VIDUP_RELEASE_FAILED")
    if user:
        _settle_user(user, day, -_micros(reserved_usd))


def allowance(user: str, cfg: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """R397 `capabilities.upload_allowance`: {cap_usd, used_usd (cents), resets_at}, or None for an account without a cap. One read of one row; never stops an answer."""
    try:
        cfg = plans.config() if cfg is None else cfg
        mine = user_cap_usd(user, cfg)
        if not mine:
            return None
        return {"cap_usd": round(mine[1], 2), "used_usd": round(min(user_spent_today(user), mine[1]), 2), "resets_at": next_reset()[0]}
    except Exception:   # noqa: BLE001
        logger.exception("VIDUP_ALLOWANCE_READ_FAILED")
        return None


# ----------------------------------------------------------------------------- the clip record
def _dec(v: Any) -> Any:
    if isinstance(v, float):
        return Decimal(str(round(v, 6)))
    if isinstance(v, dict):
        return {k: _dec(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [_dec(x) for x in v]
    return v


def get_record(user: str, cid: str) -> Optional[Dict[str, Any]]:
    if not ID_RE.match(str(cid or "")):
        return None
    return _table().get_item(Key={"user_id": f"vidrec:{user}", "day": cid}, ConsistentRead=True).get("Item")


def put_record(user: str, cid: str, fields: Dict[str, Any]) -> None:
    _table().put_item(Item={"user_id": f"vidrec:{user}", "day": cid, **_dec(fields), "ttl": int(time.time()) + TTL_RECORD_S})


def update_record(user: str, cid: str, fields: Dict[str, Any], *, expect: Optional[str] = None, remove: Tuple[str, ...] = ()) -> bool:
    """Merge `fields` into the record. With `expect` the update happens only when the status is that (the one-analysis guard); False when it was not."""
    names, vals, sets = {}, {}, []
    for i, (k, v) in enumerate(_dec(fields).items()):
        names[f"#f{i}"], vals[f":v{i}"] = k, v
        sets.append(f"#f{i} = :v{i}")
    expr = "SET " + ", ".join(sets) + (" REMOVE " + ", ".join(remove) if remove else "")
    kw: Dict[str, Any] = {}
    if expect is not None:
        kw["ConditionExpression"] = "#st = :expect"
        names["#st"], vals[":expect"] = "status", expect
    try:
        _table().update_item(Key={"user_id": f"vidrec:{user}", "day": cid}, UpdateExpression=expr, ExpressionAttributeNames=names, ExpressionAttributeValues=vals, **kw)
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def delete_record(user: str, cid: str) -> None:
    _table().delete_item(Key={"user_id": f"vidrec:{user}", "day": cid})


LIB_TAG_RE = re.compile(r"^[0-9a-f]{64}:l\d{1,6}:[an](:d\d{1,4})?$")   # (R251: 6 digits of start: 4 hours is 144,000 tenths; the optional `:d` is the length of a MOMENT in tenths)


def lib_tag(digest: str, start: float, sound: bool, length: Optional[float] = None) -> str:
    """The cache key of a clip made from a RAW library video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md): the video's hash, where the cut starts (tenths of a second) and whether its sound is used.
    R251: a MOMENT of a long video (a cut chosen by the producer, `length` seconds from `start`) adds its length, so the same start with another length is another clip; without `length` the key is
    exactly what it always was (the clip's length then follows the knob `video_clip_seconds`)."""
    base = f"{digest}:l{int(round(float(start) * 10))}:{'a' if sound else 'n'}"
    return base if length is None else f"{base}:d{int(round(float(length) * 10))}"


def find_by_hash(user: str, digest: str) -> Optional[str]:
    """`digest` is the file's sha256, optionally followed by ':a' / ':n' (the audio choice is part of what was analysed), or a library tag (`lib_tag`)."""
    if not (LIB_TAG_RE.match(digest or "") or (HASH_RE.match((digest or "")[:64]) and (digest or "")[64:] in ("", ":a", ":n"))):
        return None
    it = _table().get_item(Key={"user_id": f"vidhash:{user}", "day": digest}).get("Item")
    return it.get("clip") if it else None


def remember_hash(user: str, digest: str, cid: str) -> None:
    _table().put_item(Item={"user_id": f"vidhash:{user}", "day": digest, "clip": cid, "ttl": int(time.time()) + TTL_RECORD_S})


def claim_hash(user: str, digest: str, cid: str) -> bool:
    """Reserve a cache key for a clip that is about to be made (so a second request for the same cut finds it instead of starting another). False when the key is taken."""
    try:
        _table().put_item(Item={"user_id": f"vidhash:{user}", "day": digest, "clip": cid, "ttl": int(time.time()) + TTL_RECORD_S}, ConditionExpression="attribute_not_exists(#d)", ExpressionAttributeNames={"#d": "day"})
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def forget_hash(user: str, digest: str) -> None:
    _table().delete_item(Key={"user_id": f"vidhash:{user}", "day": digest})


BAD_HASH_RULE = 2   # R256: the version of the rules a refusal mark was written under (2: the person's OWN files are judged like moments: only the provider's own flag or a confirmed vision verdict is a refusal that is final)


def bad_hash_mark(digest: str) -> Optional[Dict[str, Any]]:
    """The stored mark of a refused file (`vidbad`): {code, reason?, confirmed?, rule?, ttl}, or None."""
    if not HASH_RE.match(digest or ""):
        return None
    return _table().get_item(Key={"user_id": "vidbad", "day": digest}).get("Item") or None


def mark_confirmed(item: Optional[Dict[str, Any]]) -> bool:
    """Is this mark a CONFIRMED refusal under today's rules (a confirmed vision verdict category, or the provider's own `flagged`)? Marks written since R256 say so (`confirmed`). Older rows cannot be told apart:
    a `policy:<category>` reason is a confirmed verdict (sure and confirmed by a second reading: the rule has not changed); everything else (`moderation:*` written when the provider's category SCORE of 0.2 refused a file
    as well as its flag, a transcript refusal, a library mark that stored no reason) is NOT confirmed, so the file is judged again with today's rules."""
    if not item:
        return False
    c = item.get("confirmed")
    if isinstance(c, bool):
        return c
    reason = str(item.get("reason") or "")
    if reason.startswith("policy:"):
        from common import safety
        return reason.split(":", 1)[1] in safety.CATEGORIES   # not "unsure", "unreadable", "check failed (...)"
    return False


def is_bad_hash(digest: str) -> bool:
    """Refuse this file on its hash alone, with no paid call? Only when its mark is a CONFIRMED refusal (`mark_confirmed`). An unconfirmed mark sends the file through the checks again (`vidup_analyse`: VIDBAD_REJUDGED)."""
    return mark_confirmed(bad_hash_mark(digest))


def mark_bad_hash(digest: str, code: str, reason: str = "", confirmed: bool = False) -> None:
    _table().put_item(Item={"user_id": "vidbad", "day": digest, "code": code, **({"reason": reason[:60]} if reason else {}), "confirmed": bool(confirmed), "rule": BAD_HASH_RULE, "ttl": int(time.time()) + TTL_BAD_S})


def clear_bad_hash(digest: str) -> None:
    _table().delete_item(Key={"user_id": "vidbad", "day": digest})


def claim_cost(user: str, cid: str, video_id: str) -> bool:
    """Charge the clip's cost (c_vidup) to the FIRST video that uses it: True for that video (also when asked again by it), False for any later video (they carry 0)."""
    try:
        _table().update_item(Key={"user_id": f"vidrec:{user}", "day": cid}, UpdateExpression="SET charged_to = :v", ConditionExpression="attribute_not_exists(charged_to) OR charged_to = :v",
                             ExpressionAttributeValues={":v": video_id})
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def clip_cost(rec: Dict[str, Any]) -> float:
    return float(rec.get("c_vidup") or 0)


def usable(rec: Optional[Dict[str, Any]]) -> bool:
    return bool(rec and rec.get("status") == READY)


# ----------------------------------------------------------------------------- what the planner sees
def orientation(w: int, h: int) -> str:
    r = w / float(h)
    return "square" if 0.92 <= r <= 1.08 else ("landscape" if r > 1 else "portrait")


def aspect_label(w: int, h: int) -> str:
    """The nearest common shape as text ('16:9'), else the plain ratio."""
    r = w / float(h)
    for name, v in (("16:9", 16 / 9), ("9:16", 9 / 16), ("4:3", 4 / 3), ("3:4", 3 / 4), ("1:1", 1.0), ("4:5", 0.8), ("5:4", 1.25), ("21:9", 21 / 9), ("2:3", 2 / 3), ("3:2", 1.5)):
        if abs(r - v) / v < 0.04:
            return name
    return f"{r:.2f}:1"


FRAME_PX = {"720p": 720, "1080p": 1080, "2160p": 1080}   # the short side of the frame the engine draws clips in (2160p videos use a 1080p working copy: engine/clips.py ORIENTATIONS_HD)


def frame_size(aspect: str, resolution: Optional[str]) -> Tuple[int, int]:
    """(width, height) of the picture the clip is drawn into, from the video's aspect ('16:9', '9:16', '1:1', '4:5') and resolution."""
    try:
        a, b = [float(x) for x in str(aspect or "16:9").split(":")]
    except ValueError:
        a, b = 16.0, 9.0
    short = FRAME_PX.get(str(resolution or "1080p"), 1080)
    if a >= b:
        return int(round(short * a / b)), short
    return short, int(round(short * b / a))


MAX_UPSCALE = 1.5      # a clip is never enlarged more than 1.5x (beyond that it is visibly soft)
MAX_CROP_LOSS = 0.03   # R456 (owner rule "never crop": the uploaded video plays whole at its own shape): a clip fills the frame only when it has the frame's shape (the crop loses at most 3 %); it was 0.35, which cut a quarter off a 4:3 clip in a 16:9 video


def placement_rule(cw: int, ch: int, aspect: str = "16:9", resolution: Optional[str] = "1080p") -> Dict[str, Any]:
    """The rule-based placement (the fallback when the planner gives nothing sensible, and the suggestion the planner is shown). -> {fit, why, scale, crop_loss}
      fill  the clip covers the whole frame (cropped to the frame's shape): only when the enlargement is <= 1.5x AND the crop loses <= 35 % of the picture
      fit   the whole clip, centred, over a blurred copy of itself that fills the frame: the shape is far from the frame's, but the pixels are enough (<= 1.5x)
      card  the clip at its own size (never enlarged beyond 1x) in a rounded card over the scene's background: low-resolution clips; they are never blown up to full frame
    Never upscales a blurry clip to the full frame."""
    fw, fh = frame_size(aspect, resolution)
    cover = max(fw / cw, fh / ch)
    contain = min(fw / cw, fh / ch)
    loss = 1.0 - min((cw / ch) / (fw / fh), (fw / fh) / (cw / ch))   # share of the clip's picture the cover crop throws away
    if cover <= MAX_UPSCALE and loss <= MAX_CROP_LOSS:
        return {"fit": "fill", "why": "the clip is sharp enough for the whole frame and its shape is close", "scale": round(cover, 2), "crop_loss": round(loss, 2)}
    if contain <= MAX_UPSCALE:
        return {"fit": "fit", "why": "its shape differs from the frame: shown whole over a blurred copy" if loss > MAX_CROP_LOSS else "kept whole", "scale": round(contain, 2), "crop_loss": round(loss, 2)}
    return {"fit": "card", "why": "the clip is small for this frame: shown at its own size in a card, never enlarged", "scale": round(min(1.0, contain), 2), "crop_loss": round(loss, 2)}


FITS = ("fill", "fit", "card")


def settle_fit(asked: Any, cw: int, ch: int, aspect: str, resolution: Optional[str]) -> str:
    """The planner's choice when it is sensible, else the rule. 'Sensible' = one of FITS, and never `fill` for a clip the rule says would be blown up or cropped too much
    (a blurry or badly cropped full-frame clip is the failure to avoid); `card` and `fit` are always safe for any clip."""
    rule = placement_rule(cw, ch, aspect, resolution)["fit"]
    pick = str(asked or "").strip().lower()
    if pick not in FITS:
        return rule
    if pick == "fill" and rule != "fill":
        return rule
    if pick == "fit" and rule == "card":
        return rule
    return pick


_STRIP = re.compile(r"[\x00-\x1f\x7f<>{}`\[\]\\]")
_SPACES = re.compile(r"\s+")


def clean_line(text: Any, limit: int) -> str:
    """One line of model or speech text made safe to put in the planner's prompt: no control characters, brackets, braces or backticks, one space, at most `limit` characters."""
    s = _SPACES.sub(" ", _STRIP.sub(" ", str(text or ""))).strip()
    return s[:limit].rstrip()


_TAKEN = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?")


def norm_taken(value: Any, now: Optional[float] = None) -> str:
    """R254: the capture time of a clip as the story catalogue wants it, 'YYYY-MM-DDTHH:MM:SS' (the library item's own form; a zone suffix is dropped, as for the photos' EXIF times), or '' when `value` is not a
    believable time: not a date, before 2000 (a phone's unset clock, QuickTime's 1904 epoch) or more than two days ahead. The person's app may send it with the slot (`taken`); the container's own
    creation time is the fallback (`created_tag`)."""
    m = _TAKEN.match(str(value or "").strip())
    if not m:
        return ""
    y, mo, d, hh, mi, ss = (int(x) if x else 0 for x in m.groups())
    try:
        t = datetime.datetime(y, mo, d, hh, mi, ss)
    except ValueError:
        return ""
    ref = datetime.datetime.utcfromtimestamp(time.time() if now is None else now)
    if t.year < 2000 or t > ref + datetime.timedelta(days=2):
        return ""
    return t.strftime("%Y-%m-%dT%H:%M:%S")


def _taken_fields(rec: Dict[str, Any]) -> Dict[str, Any]:
    """R296: the planner asset's capture time by the ONE rule (common/timeline.stamp): the time the phone sent with the slot, else the one the library knows for the video this clip was cut from (`taken`,
    `tsrc`, `tz` set by the launcher), else the container's creation time (UTC; dropped when it is only the moment the phone cut or sent the clip: an hour of the record's own creation). Nothing when no
    source has a believable time: the clip then keeps its attach order. -> {taken, taken_src, taken_tz?, taken_prec?} or {}."""
    from common import timeline
    st = timeline.stamp({"taken": norm_taken(rec.get("taken")) or None, "src": rec.get("tsrc"), "tz": rec.get("tz"), "container": norm_taken(rec.get("created_tag")) or None, "added": rec.get("created")})
    if not st["at"]:
        return {}
    return {"taken": st["at"], "taken_src": st["src"], **({"taken_tz": st["tz"]} if st["tz"] else {}), **({"taken_prec": st["prec"]} if st["prec"] != "second" else {}), **({"taken_utc": True} if st["utc"] else {})}


def _hinted(text: str, prompt: str) -> str:
    """R380: a clip's transcript (OpenAI gpt-transcribe text, made when the file was added, before any request existed) corrected against the term hints of THIS video's typed request. Free, deterministic, never raises."""
    if not prompt or not text:
        return text
    try:
        from lv import stt_hints
        return stt_hints.fix_text(text, prompt)[0]
    except Exception:   # noqa: BLE001
        return text


def assets_for_plan(recs: List[Dict[str, Any]], prompt: str = "") -> List[Dict[str, Any]]:
    """What the launcher passes the planning step for each clip (small: ids, the key in the video's own folder, metadata, the description). `V1`, `V2`, ... in order."""
    out = []
    for n, rec in enumerate(recs, start=1):
        lines, at = sample_lines([clean_line(x, 110) for x in (rec.get("lines") or [])])
        out.append({"id": f"V{n}", "clip": rec.get("clip_id") or rec.get("id"), "w": int(rec["w"]), "h": int(rec["h"]), "duration": float(rec["duration"]), "audio": bool(rec.get("audio_used")),
                    "key": rec.get("asset_key"), "audio_key": rec.get("asset_audio_key"), "lines": lines, **({"line_at": at} if at != list(range(1, len(lines) + 1)) else {}),
                    "summary": clean_line(rec.get("summary"), 160), "speech": _hinted(clean_line(rec.get("transcript"), 400), prompt) if rec.get("audio_used") else "",
                    **({"where": str(rec["pl"])[:80]} if rec.get("pl") else {}),   # R352: the place the phone sent (named, never coordinates)
                    **_taken_fields(rec)})   # R254 / R296: when the clip was filmed (and from which source), so the story can place it among dated photos
    return out


CLIP_SLOT_S = 6.0   # the screen time one clip is counted at in the capacity rule (engine/clip_capacity.py) and given to a clip the producer did not place: the first 6 s of it. A clip with speech is shown whole


def clip_screen_seconds(a: Dict[str, Any]) -> float:
    """How long the person's clip `a` (a planner asset: duration, speech) is shown when nothing says otherwise: its own length up to CLIP_SLOT_S, or the whole clip (at most
    HARD_MAX_USED_SECONDS) when people speak in it and its sound is kept: a voice cut off mid-sentence is worse than a long beat. At least 2.5 s (a beat is never shorter)."""
    try:
        d = float(a.get("duration") or 0.0)
    except (TypeError, ValueError):
        d = 0.0
    top = HARD_MAX_USED_SECONDS if str(a.get("speech") or "").strip() else CLIP_SLOT_S
    return round(max(2.5, min(top, d if d > 0 else CLIP_SLOT_S)), 2)


SPILL_BYTES = 100_000   # the planner's data about the clips goes into the workflow input AND the video's stored request: Step Functions allows 256 KB, a DynamoDB item 400 KB. About 1.3 KB a clip: past ~75 clips it is kept in S3 instead (R243)
MAX_PLANNER_LINES = 5   # second-by-second lines the planner reads for one clip (a 15 s clip has 15: five of them, spread over the clip, each with its own second)


def sample_lines(lines: List[str]) -> Tuple[List[str], List[int]]:
    """At most MAX_PLANNER_LINES of a clip's second-by-second lines, spread evenly over the clip (the first and the last among them), and the 1-based second of each. A clip of up to 5 s keeps all."""
    n = len(lines)
    if n <= MAX_PLANNER_LINES:
        return list(lines), list(range(1, n + 1))
    idx = sorted({int(round(j * (n - 1) / float(MAX_PLANNER_LINES - 1))) for j in range(MAX_PLANNER_LINES)})
    return [lines[i] for i in idx], [i + 1 for i in idx]


def spill_assets(options: Dict[str, Any], key: str, put: Any) -> bool:
    """Many clips: when the planner's data (`options['video_assets']`, a list of dicts) is larger than SPILL_BYTES it is written to S3 as JSON (`put(key, text)`), `options['video_assets']` becomes
    the clip ids (so 'there are clips' stays true everywhere) and `options['video_assets_key']` names the file. The plan step reads it back with `load_assets`. True when it was spilled."""
    import json as _json
    got = options.get("video_assets")
    if not isinstance(got, list) or not got or not isinstance(got[0], dict):
        return False
    text = _json.dumps(got, separators=(",", ":"))
    if len(text) <= SPILL_BYTES:
        return False
    put(key, text)
    options["video_assets"] = [a["id"] for a in got]
    options["video_assets_key"] = key
    return True


def load_assets(event: Dict[str, Any], get: Any) -> List[Dict[str, Any]]:
    """The planner's data about the clips of a request: the list in the event, or the file `spill_assets` wrote (`get(key)` -> the JSON object)."""
    got = list(event.get("video_assets") or [])
    if event.get("video_assets_key") and not (got and isinstance(got[0], dict)):   # R251: also with no list at all (a plan made again for the video: its assets are the file)
        loaded = get(str(event["video_assets_key"]))
        return [a for a in (loaded if isinstance(loaded, list) else []) if isinstance(a, dict)]
    return [a for a in got if isinstance(a, dict)]


NO_DESCRIPTION = "A short video clip (no description available)."




# ----------------------------------------------------------------------------- the description is context, never narration
# The description of a clip (the overall line, the second-by-second lines, the transcript of its sound) is data for the planner. It must never be spoken or captioned: the narrator tells
# the story, the viewer sees the picture, and the clip's own sound plays by itself. The prompt says so; `scrub_narration` is the model-free check that removes a sentence that copies
# the description (or the transcript) verbatim or nearly, so a model that ignores the prompt still cannot make the narrator read it (docs/TITLES_AND_CLIP_NARRATION_2026-11-28.md).
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_SENT = re.compile(r"(?<=[.!?\u2026])\s+")
MIN_COPY_WORDS = 4         # a sentence shorter than this is never judged a copy (a name, a short phrase)
COPY_RUN_FRAC = 0.6        # a run of consecutive shared words covering this much of the sentence (and at least MIN_COPY_WORDS words)
COPY_SET_FRAC = 0.75       # or this share of the sentence's words found in one description line, covering half of that line


def _words(text: Any) -> List[str]:
    return [w.lower() for w in _WORD.findall(str(text or ""))]


def _longest_run(a: List[str], b: List[str]) -> int:
    best = 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0] * (len(b) + 1)
        for j, y in enumerate(b, start=1):
            if x == y:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def description_units(assets: List[Dict[str, Any]]) -> List[List[str]]:
    """Every piece of what the model was told about the clips, as word lists: the overall line, each second's line, each sentence of the transcript."""
    units: List[List[str]] = []
    for a in assets or []:
        parts = [a.get("summary")] + list(a.get("lines") or []) + _SENT.split(str(a.get("speech") or ""))
        for p in parts:
            w = _words(p)
            if len(w) >= MIN_COPY_WORDS:
                units.append(w)
    return units


def copies_description(sentence: str, units: List[List[str]]) -> bool:
    t = _words(sentence)
    if len(t) < MIN_COPY_WORDS:
        return False
    ts = set(t)
    for u in units:
        run = _longest_run(t, u)
        if run >= max(MIN_COPY_WORDS, COPY_RUN_FRAC * len(t)):
            return True
        shared = len(ts & set(u))
        if len(t) >= 5 and shared >= COPY_SET_FRAC * len(ts) and shared >= 0.5 * len(set(u)):
            return True
    return False


def scrub_narration(narration: str, assets: List[Dict[str, Any]], user_text: str = "") -> Tuple[str, List[str]]:
    """(the narration without the sentences that copy a clip's description or transcript, the removed sentences). A sentence the person wrote themselves (it is inside `user_text`,
    their request and notes) is theirs to have quoted and stays."""
    units = description_units(assets)
    if not units or not str(narration or "").strip():
        return narration, []
    mine = " ".join(_words(user_text))
    kept, dropped = [], []
    for sent in _SENT.split(str(narration).strip()):
        w = " ".join(_words(sent))
        if sent.strip() and copies_description(sent, units) and not (w and w in mine):
            dropped.append(sent.strip())
        else:
            kept.append(sent)
    return " ".join(kept).strip(), dropped


SCENE_DOC = ('- clip with the PERSON\'S OWN video: {user_clip ("V1"... one of the clips listed in the request), fit ("fill", "fit" or "card"), alt (<=70 chars)}. '
             'No clip_query. The clip is theirs: place it, never invent what it shows.')


def _whole_file_block(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """R251 (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md section 7): what a NEW app reads to attach a phone video of ANY length to a Create: `whole_file` (this server understands long videos and takes a phone video as it is, through the
    My media raw-video upload with `transient: true`) and its limits. Old apps never read it; where the server does not understand long videos nothing here is true."""
    from common import library_video_raw as raw
    from common import understand
    on = bool(understand.server_enabled(cfg) and os.environ.get("PREPARE_MEDIA_STEP") == "1")
    return {"understands_long_videos": on, "whole_file": on,
            "whole_file_limits": {"max_bytes": raw.MAX_FILE_BYTES, "max_seconds": int(LIBRARY_MAX_SOURCE_SECONDS), "light_seconds": int(understand.LIGHT_S), "transient_days": raw.transient_days(cfg),
                                  "transient_bytes": raw.transient_cap_bytes(cfg), "upload": "library_raw_multipart", "flag": "transient"}}


def capabilities(user: str, limits: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What the apps need to show or hide "Add a video" (GET .../capabilities, field `video_upload`). Needs the feature deployed (VIDUP_BUCKET). Reading usage never stops the answer."""
    cfg = plans.config() if cfg is None else cfg
    on = bool(os.environ.get("VIDUP_BUCKET"))
    has, cap, per_video = bool(limits.get("video_upload")), int(limits.get("video_clips_per_day") or 0), int(limits.get("video_clips_per_video") or 0)
    unlimited = bool(on and is_unlimited(user))
    if unlimited:   # an unlimited account is never held by its plan's table (the apps grey the menu row from `available`): the same rights `check` and the launcher apply (unlimited_rights), only the hidden ceiling
        ur = unlimited_rights(cfg)
        has, cap, per_video = True, int(ur["video_clips_per_day"]), int(ur["video_clips_per_video"])
    is_paused = paused(cfg)
    left = None
    if on and has and cap:
        try:
            left = max(0, cap - used_today(user))
        except Exception:   # noqa: BLE001
            logger.exception("VIDUP_USAGE_READ_FAILED")
    available = bool(on and has and cap and not is_paused and (left is None or left > 0))
    if retired(cfg):   # R227: the same block, switched off (released apps hide "Add a video" by `available`); the other fields keep their meaning and shape
        on, available, is_paused, has = False, False, False, True   # has=True: `requires_plan` is null, there is no plan to upgrade to
    if not available and on:   # the apps will say "not available": leave the reason in the log (no tokens, only 6 hex characters of the account)
        plans.log_clip_refusal("vidup.capabilities", "paused" if is_paused else "no_clips_left" if has and cap else "video_upload_plan", user=user, unlimited=unlimited)
    return {"enabled": on, "available": available, "paused": bool(is_paused), "clips_per_day": cap, "clips_left_today": left,
            "clips_per_video": per_video, "max_bytes": max_bytes_for(used_seconds(cfg)), "used_seconds": used_seconds(cfg), "formats": list(MIME_OK), "api_url": os.environ.get("VIDUP_API_URL") or None,
            "requires_plan": None if has else plans.lowest_plan(lambda x: x.get("video_upload"), cfg),
            "prepare_after_create": os.environ.get("PREPARE_MEDIA_STEP") == "1",
            **_whole_file_block(cfg)}   # R192: this server prepares library videos AFTER Create (send `prepare_after_create: true`); otherwise Create still answers 409 for a video not prepared
