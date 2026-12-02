"""PREPARE a RAW library video as a clip (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6): cut the first 5 s from `start`, once per `hash + start + sound`, count it as a clip of the day and
guard it with the global budget. ONE function for the two callers: the video-upload API (`POST .../video-uploads/from-library`, what released apps call at attach time) and the
Create workflow's PrepareMedia step (docs/CREATE_FIRE_AND_FORGET_DESIGN.md: the new apps attach a library video and send, the server prepares it AFTER Create).

`start()` does the cheap work only (checks, reservations, the record, the asynchronous start of the analysis); the analysis itself runs in the analysis function, as it always did.
Raises vidup.Paused / vidup.Refused (a plan or budget refusal) / Failure (everything else, with the catalog key the API answers with).
"""
import json
import logging
import os
import time
import uuid
from typing import Any, Callable, Dict, Optional, Tuple

from common import intake, media_state as MS, plans, vidup as V
from common import library as lib
from common import library_video_raw as raw

logger = logging.getLogger()

PREPARE_STALE_S = 600   # a preparing clip that has not finished in this long is taken as lost (the worker died): the next request makes a new one


class Failure(Exception):
    """A refusal that is not a plan or budget one: `status`, a stable `code`, the i18n `key` of its sentence; `stopped` is the safety pause answer (a ready-made body) when that is the reason."""

    def __init__(self, status: int, code: str, key: str, *, stopped: Optional[Dict[str, Any]] = None):
        super().__init__(code)
        self.status, self.code, self.key, self.stopped = status, code, key, stopped


def start(user: str, mid: Any, start_s: Any, sound: Any, *, loc: str, invoke: Callable[[str, bytes], None], files_there: Callable[[Dict[str, Any]], bool],
          cfg: Optional[Dict[str, Any]] = None, length: Optional[float] = None, count_quota: bool = True) -> Tuple[int, Optional[str], Optional[Dict[str, Any]]]:
    """-> (200 | 202, the clip id, its record). 200: already decided (ready with its files, or refused); 202: being prepared (by this call or an earlier one).
    `invoke(function_name, payload)` starts the analysis asynchronously; `files_there(record)` says whether a cached clip's files still exist.
    R251 (a MOMENT chosen by the producer from a long video, docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md): `length` = the seconds to cut from `start` (2.5 to 20; cached per source, start and length: `lib_tag`),
    instead of the knob's length; `count_quota` False = this cut does not count as one more clip of the day (a long video counts ONCE, whatever number of its moments are cut). The safety verdict, the
    description and the budget guard of every cut are exactly those of any clip."""
    if not isinstance(mid, str) or not lib.ID_RE.match(mid) or not isinstance(sound, bool) or isinstance(start_s, bool) or not isinstance(start_s, (int, float)) or not 0 <= float(start_s) <= V.LIBRARY_MAX_SOURCE_SECONDS:
        raise Failure(400, "bad_request", "vidup.bad_file")
    start_s = round(float(start_s), 1)
    cfg = cfg if cfg is not None else plans.config()
    plan, rights = V.check(user, cfg)   # switches and the plan's right: before any cost (raises Paused / Refused)
    stopped = intake.paused(user, loc) if os.environ.get("SAFETY_TABLE") else None
    if stopped:
        raise Failure(429, "paused", "", stopped=stopped)
    row = lib.get_item(user, mid)   # only this account's own READY video
    if not raw.is_raw(row) or not row.get("hash"):
        raise Failure(404, "not_found", "vidup.not_found")
    dur = float(row.get("dur") or 0)
    if start_s > 0 and dur - start_s < 1.0:   # at least a second must remain after the start
        raise Failure(400, "bad_request", "vidup.bad_file")
    digest = str(row["hash"])
    if V.is_bad_hash(digest):
        raise Failure(400, "rejected", "vidup.rejected")
    want_v = MS.safety_version(cfg)   # R285: the item's own verdict (given at its first use under lazy) is read here, before anything is reserved: a refused or unsure item stays out of every later video until the policy version rises
    if MS.known_out(row, want_v):
        raise Failure(400, "rejected", "vidup.rejected")
    stale = MS.safety_state(row, want_v) == MS.UNREAD and MS.safety_state(row, MS.LEGACY_V) != MS.UNREAD   # it HAD a verdict under an older version: a clip made then is not reused
    moment = length is not None
    if moment:
        if isinstance(length, bool) or not isinstance(length, (int, float)) or not V.MIN_CUT_SECONDS <= float(length) <= V.HARD_MAX_USED_SECONDS:
            raise Failure(400, "bad_request", "vidup.bad_file")
        length = round(float(length), 1)
    tag = V.lib_tag(digest, start_s, sound and bool(row.get("aud")), length)   # a video without sound is the same cut with or without the wish for it
    used = length if moment else V.used_seconds(cfg)   # R243: the knob `video_clip_seconds`; stamped on the record (the worker has no access to the knob). R251: a moment's own length
    want = max(0.5, min(used, dur - start_s)) if dur else used   # what a clip of this cut should last now
    prior = V.find_by_hash(user, tag)
    old = V.get_record(user, prior) if prior else None
    if old and stale and old.get("status") == V.READY:
        V.forget_hash(user, tag)
        old = None
    if old:
        st = old.get("status")
        if not moment and st == V.READY and float(old.get("duration") or 0.0) + 0.3 < want and files_there(old):   # made when the knob was shorter: make it again at the new length (a cached clip never silently stays shorter)
            V.forget_hash(user, tag)
            old, st = None, ""
    if old:
        if st == V.READY and files_there(old):
            return 200, prior, old
        if st == V.REJECTED:
            return 200, prior, old
        if st in (V.PENDING, V.ANALYSING) and time.time() - int(old.get("created") or 0) < PREPARE_STALE_S:
            return 202, prior, old
        V.forget_hash(user, tag)   # failed, expired files, lost: make it again
    day = V.reserve_clip(user, plan, rights, cfg) if count_quota else None   # raises Refused 429
    try:
        bday = V.reserve_budget(plan, rights, cfg, user=user)   # the budget guard: the worst case of one analysis against today's ceiling
    except V.Refused:
        if day:
            V.release_clip(user, day)
        raise
    cid = uuid.uuid4().hex
    use_audio = sound and bool(row.get("aud"))
    V.put_record(user, cid, {"status": V.ANALYSING, "use_audio": use_audio, "size_bytes": int(row.get("size_b") or 0), **({"count_day": day} if day else {}), "created": int(time.time()), "plan": plan, "src_lib": mid,
                             "start": start_s, "tag": tag, "used_seconds": used, "budget_day": bday, "budget_reserved": V.WORST_CASE_USD, "started": int(time.time()), **({"moment": True} if moment else {}),
                             **({"safety_v": want_v} if want_v != MS.LEGACY_V else {}),   # the worker has no access to the knob: the policy version rides on the record, as `used_seconds` does
                             **({"describe_schema": True} if cfg.get("ai_describe_schema") is True else {})})   # R308 (F18): and so does the knob `ai_describe_schema`
    if not V.claim_hash(user, tag, cid):   # another request for the same cut got there first: its clip is the answer, nothing is charged twice
        V.delete_record(user, cid)
        V.release_budget(bday, V.WORST_CASE_USD, user=user)
        if day:
            V.release_clip(user, day)
        wid = V.find_by_hash(user, tag) or ""
        winner = V.get_record(user, wid)
        return (202 if not V.usable(winner) else 200), (wid or None), winner
    try:
        invoke(os.environ["ANALYSE_FUNCTION"], json.dumps({"user": user, "clip": cid}).encode())
    except Exception:   # noqa: BLE001
        logger.exception("VIDUP_INVOKE_FAILED")
        V.forget_hash(user, tag)
        V.delete_record(user, cid)
        V.release_budget(bday, V.WORST_CASE_USD, user=user)
        if day:
            V.release_clip(user, day)
        raise Failure(502, "check_failed", "vidup.failed")
    return 202, cid, V.get_record(user, cid) or {"day": cid, "status": V.ANALYSING}
