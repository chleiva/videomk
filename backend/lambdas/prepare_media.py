"""Prepare the library videos of a Create request AFTER Create (docs/CREATE_FIRE_AND_FORGET_DESIGN.md, R192 first slice).

Released apps prepared a library video when it was attached, waited for it, and the launcher answered 409 `video_preparing` / `video_not_prepared` when it was not ready. The new apps send
`prepare_after_create: true` with the request: the launcher accepts a library video that is not prepared yet (credits taken as always) and the generate workflow's FIRST steps (engine_v2.py
`V2PrepareStart`, `V2Wait`, `V2PrepareCheck`, all served by the launcher function: no new function, no new resource) prepare it, wait for it with a bound, bring the clips into the video's own
assets (the same `bring_video_clips` the launcher always used) and go on to the plan step unchanged.

A clip that cannot be prepared is LEFT OUT and noted on the video record (`skipped_media`: [{id, reason}], reasons below); the video is made without it (decision D1 of the design,
`SKIP_UNPREPARED_CLIPS`). Only when nothing at all is left to make the video from does the step fail, and the workflow's MarkFailed refunds exactly as for any failure.

State machine input (the whole Create request, as always) gains `prepare_media: [{id, start, sound}]` (the library videos still to prepare; `video_assets` holds the ids of the clips already
ready) and, while waiting, `prepare: {deadline, entries}`. Every step returns the whole state.
"""
import logging
import os
import time
from decimal import Decimal
from typing import Any, Dict, List, Optional

import boto3

from common import media_state as MS
from common import vidup as V
from common import vidup_prepare as prepare

logger = logging.getLogger()

SKIP_UNPREPARED_CLIPS = True   # D1 (owner has not answered): a video that cannot be prepared is made without it and the video says so. False: the video fails and its credits go back.
WAIT_SECONDS = int(os.environ.get("PREPARE_WAIT_S", "300"))   # how long the workflow waits for the preparation (QA: 14-31 s each, queue at most 35 s); then the clip is left out (reason `slow`)
STEP_ENV = "PREPARE_MEDIA_STEP"   # "1" on the launcher only where the generate workflow has the prepare steps: without it the launcher keeps answering 409 to a library video that is not ready

# Plain reason codes of a skipped clip (neutral: a safety verdict is never named)
GONE, UNUSABLE, LIMIT, SLOW, UNAVAILABLE = "gone", "unusable", "limit", "slow", "unavailable"
REASONS = (GONE, UNUSABLE, LIMIT, SLOW, UNAVAILABLE)
PHASE = "preparing"


class NothingUsable(Exception):
    """Every clip was left out and the request had nothing else to make a video from: the workflow fails (MarkFailed, refund)."""


class ClipNotPrepared(Exception):
    """SKIP_UNPREPARED_CLIPS is off and a clip could not be prepared."""


def enabled() -> bool:
    return os.environ.get(STEP_ENV) == "1"


def wants(body: Dict[str, Any]) -> bool:
    """The request opts in (`prepare_after_create: true`, sent by the apps that no longer wait) AND the workflow here has the steps. Anyone else keeps the 409."""
    return enabled() and body.get("prepare_after_create") is True


def count_pending(options: Dict[str, Any]) -> None:
    """For the plan's own limits (clips per video): the library videos still to prepare count as clips. Undone by `uncount_pending`."""
    pend = list(options.get("prepare_media") or []) + list(options.get("understand_media") or [])   # R251: a long video to understand counts as one clip of the video, as one to prepare does
    if pend:
        options["video_assets"] = list(options.get("video_assets") or []) + [f"pending:{e['id']}" for e in pend]


def uncount_pending(options: Dict[str, Any]) -> None:
    if options.get("prepare_media") or options.get("understand_media"):
        kept = [c for c in options.get("video_assets") or [] if not str(c).startswith("pending:")]
        if kept:
            options["video_assets"] = kept
        else:
            options.pop("video_assets", None)


def default_minutes(options: Dict[str, Any]) -> float:
    try:
        return float(options.get("target_minutes") or os.environ.get("DEFAULT_TARGET_MINUTES", "3"))
    except (TypeError, ValueError):
        return 3.0


def select_reads(user_id: str, options: Dict[str, Any], prompt: str, picks: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None, *,
                 relevance: Optional[Any] = None) -> Optional[Dict[str, int]]:
    """R285 (lazy only): a request with MANY videos that have never been read reads only a shortlist of them (docs/LAZY_MEDIA_ANALYSIS_2026-11-30.md section 3). Runs AFTER the plan gate, so the plan's
    item limit still counts everything attached. `options['prepare_media']` and `options['understand_media']` lose the videos that are not shortlisted; the ones already read (or already prepared) are
    never cut, and known refused ones stay (they are refused at no cost). `picks` = the entries the person made a choice for ({id: {start, sound}}): always read. Returns {n: left unread, read, budget}
    or None when nothing was cut. Input selection in data: no prompt, no model; the one text embedding behind `relevance` is a Cohere call of about USD 0.00002 (E)."""
    cfg = cfg if cfg is not None else __import__("common.plans", fromlist=["plans"]).config()
    if not MS.lazy(cfg):
        return None
    prep, und = list(options.get("prepare_media") or []), list(options.get("understand_media") or [])
    entries = prep + und
    if not entries:
        return None
    from common import library
    rows = library.batch_get(user_id, [e["id"] for e in entries])
    want_v = MS.safety_version(cfg)
    unread = [e for e in entries if MS.needs_read(rows.get(e["id"]), want_v)]
    budget = MS.read_budget(default_minutes(options), cfg)
    if len(unread) <= budget:
        return None
    cands = [{"id": e["id"], "taken": (rows.get(e["id"]) or {}).get("taken"), "pinned": e["id"] in picks} for e in unread]
    scores = (relevance or MS.relevance_scores)(user_id, prompt, [c["id"] for c in cands])
    read, left = MS.shortlist(cands, budget, scores)
    if not left:
        return None
    gone, rank = set(left), {m: i for i, m in enumerate(read)}
    unread_ids = {e["id"] for e in unread}

    def keep(lst: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        known = [e for e in lst if e["id"] not in unread_ids]   # read already, or known refused: free, always kept
        fresh = sorted((e for e in lst if e["id"] in unread_ids and e["id"] not in gone), key=lambda e: rank[e["id"]])   # started in priority order: a breaker that trips mid-video has read the best first
        return known + fresh
    for key, lst in (("prepare_media", prep), ("understand_media", und)):
        if lst:
            new = keep(lst)
            if new:
                options[key] = new
            else:
                options.pop(key, None)
    logger.info("LAZY_SELECT user_unread=%s read=%s left=%s budget=%s pinned=%s", len(unread), len(read), len(left), budget, sum(1 for c in cands if c["pinned"]))
    return {"n": len(left), "read": len(read), "budget": budget}


def row_fields(options: Dict[str, Any]) -> Dict[str, Any]:
    """Fields for the new video's record: the phase the apps show as 'getting your videos ready'."""
    if options.get("understand_media"):   # R251: the first thing the workflow does is to understand the long videos: the card says so ("Watching your videos", n of m)
        return {"understand_phase": {"n": 0, "of": len(options["understand_media"])}, **({"prepare_phase": PHASE} if options.get("prepare_media") else {})}
    return {"prepare_phase": PHASE} if options.get("prepare_media") else {}


# ----------------------------------------------------------------------------- the steps
def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def _lam():
    return boto3.client("lambda")


def _files_there(rec: Dict[str, Any]) -> bool:
    try:
        boto3.client("s3").head_object(Bucket=os.environ["VIDUP_BUCKET"], Key=rec["mezz_key"])
        return True
    except Exception:   # noqa: BLE001 - a missing key, or no right to ask: "not there" (the clip is made again)
        return False


def _reason_for(exc: BaseException) -> str:
    if isinstance(exc, V.Refused):
        return LIMIT   # the plan's daily clips, or the day's budget
    if isinstance(exc, V.Paused):
        return UNAVAILABLE
    if isinstance(exc, prepare.Failure):
        return GONE if exc.code == "not_found" else UNUSABLE if exc.code in ("rejected", "bad_request") else UNAVAILABLE
    return UNAVAILABLE


def deferred_by_cap(exc: BaseException) -> Dict[str, Any]:
    """R397: a clip left out because the ACCOUNT's own daily upload allowance is spent (not the plan's clip count, not the global ceiling): `{"deferred": "upload_daily_limit"}`, else {}.
    The reason stays `limit` (the word released apps know); the video is made from what was read (no hard stop), the file stays in My media and is read at its next use, after 00:00 UTC."""
    return {"deferred": V.DAILY_LIMIT_CODE} if isinstance(exc, V.Refused) and getattr(exc.error, "code", "") == V.DAILY_LIMIT_CODE else {}


def _start_one(user: str, e: Dict[str, Any], loc: str) -> Dict[str, Any]:
    out = {"id": e["id"], "start": e.get("start", 0.0), "sound": bool(e.get("sound"))}
    try:
        status, cid, rec = prepare.start(user, e["id"], out["start"], out["sound"], loc=loc, invoke=lambda fn, payload: _lam().invoke(FunctionName=fn, InvocationType="Event", Payload=payload),
                                         files_there=_files_there)
    except Exception as exc:   # noqa: BLE001 - one clip never stops the others: it is left out with its reason
        if not isinstance(exc, (V.Refused, V.Paused, prepare.Failure)):
            logger.exception("PREPARE_MEDIA_START_FAILED")
        return {**out, "s": "skip", "reason": _reason_for(exc), **deferred_by_cap(exc)}
    if V.usable(rec):
        return {**out, "s": "ready", "clip": cid}
    if rec and rec.get("status") in (V.REJECTED, V.FAILED):
        return {**out, "s": "skip", "reason": UNUSABLE if rec.get("status") == V.REJECTED else UNAVAILABLE}
    return {**out, "s": "wait", "clip": cid}


def start_step(state: Dict[str, Any], loc: str = "en") -> Dict[str, Any]:
    user = str(state["user_id"])
    entries = [_start_one(user, e, loc) for e in state.get("prepare_media") or []]
    logger.info("PREPARE_MEDIA_START video=%s n=%s waiting=%s", state.get("video_id"), len(entries), sum(1 for e in entries if e["s"] == "wait"))
    return {**state, "prepare": {"deadline": int(time.time()) + WAIT_SECONDS, "entries": entries}, "prepare_done": False}


def _settle(user: str, e: Dict[str, Any], now: float, deadline: float) -> Dict[str, Any]:
    if e["s"] != "wait":
        return e
    rec = V.get_record(user, e["clip"])
    st = rec.get("status") if rec else None
    if st == V.READY:
        return {**e, "s": "ready"}
    if st == V.REJECTED:
        return {**e, "s": "skip", "reason": UNUSABLE}
    if rec is None or st == V.FAILED:
        return {**e, "s": "skip", "reason": UNAVAILABLE}
    if now > deadline or now - int(rec.get("created") or now) >= prepare.PREPARE_STALE_S:
        return {**e, "s": "skip", "reason": SLOW}
    return e


def check_step(state: Dict[str, Any], loc: str = "en") -> Dict[str, Any]:
    user, video_id = str(state["user_id"]), str(state["video_id"])
    prep = state.get("prepare") or {}
    now, deadline = time.time(), float(prep.get("deadline") or 0)
    entries = [_settle(user, e, now, deadline) for e in prep.get("entries") or []]
    if any(e["s"] == "wait" for e in entries):
        return {**state, "prepare": {**prep, "entries": entries}, "prepare_done": False}
    return finish(state, entries, user, video_id, loc)


def finish(state: Dict[str, Any], entries: List[Dict[str, Any]], user: str, video_id: str, loc: str) -> Dict[str, Any]:
    import sf_launcher as sl   # the launcher's own copy of the clips into the video's assets (imported here: the launcher imports this module)

    skipped = [{"id": e["id"], "reason": e["reason"], **({"deferred": e["deferred"]} if e.get("deferred") else {})} for e in entries if e["s"] == "skip"]
    if skipped and not SKIP_UNPREPARED_CLIPS:
        raise ClipNotPrepared(",".join(s["reason"] for s in skipped))
    ids = list(dict.fromkeys(list(state.get("video_assets") or []) + [e["clip"] for e in entries if e["s"] == "ready"]))
    opts: Dict[str, Any] = {"video_assets": ids}
    extra: Dict[str, Any] = {}
    if ids:
        bad, extra = sl.bring_video_clips(user, video_id, opts, loc, str(state.get("prompt") or ""))
        if bad:
            raise RuntimeError("could not bring the clips into the video")
    elif not (state.get("media") or state.get("library_media") or state.get("deck") or int((state.get("understand") or {}).get("ready") or 0)):   # R251: understood videos are something to make a video from
        _note(video_id, skipped, {})
        raise NothingUsable(",".join(s["reason"] for s in skipped) or "no clips")
    _note(video_id, skipped, extra)
    out = {k: v for k, v in state.items() if k not in ("prepare_media", "prepare", "video_assets")}
    if opts.get("video_assets"):
        out["video_assets"] = opts["video_assets"]
        if opts.get("video_assets_key"):   # many clips: the planner's data is in S3 (vidup.spill_assets)
            out["video_assets_key"] = opts["video_assets_key"]
    out["prepare_done"] = True
    logger.info("PREPARE_MEDIA_DONE video=%s clips=%s skipped=%s", video_id, len(ids), len(skipped))
    return out


def _note(video_id: str, skipped: List[Dict[str, str]], extra: Dict[str, Any]) -> None:
    """The record: what was left out (the finished video shows it), the cost of the clips (as the launcher wrote it when it brought them itself), and no more 'preparing' phase.
    The cost is added once even when the step runs again (a retry): the add carries a condition on the record having no clip cost yet."""
    from botocore.exceptions import ClientError

    def write(with_cost: bool) -> None:
        sets, vals, adds = [], {}, []
        if skipped:
            sets.append("skipped_media = :sk")
            vals[":sk"] = skipped
        if with_cost:
            sets.append("vidup_ids = :ids")
            vals[":ids"] = list(extra.get("vidup_ids") or [])
            adds += ["c_vidup :cv", "cost_usd :cv"]
            vals[":cv"] = Decimal(str(extra["c_vidup"]))
        expr = ("SET " + ", ".join(sets) if sets else "") + (" ADD " + ", ".join(adds) if adds else "") + " REMOVE prepare_phase"
        kw: Dict[str, Any] = {"ExpressionAttributeValues": vals} if vals else {}
        if with_cost:
            kw["ConditionExpression"] = "attribute_not_exists(c_vidup)"
        _table().update_item(Key={"video_id": video_id}, UpdateExpression=expr.strip(), **kw)

    try:
        try:
            write(extra.get("c_vidup") is not None)
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            write(False)   # the cost is already on the record (this step ran before): only the note and the phase
    except Exception:   # noqa: BLE001 - the note is never worth a failed video; the clips are already in the video
        logger.exception("PREPARE_MEDIA_NOTE_FAILED video=%s", video_id)


def handle(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The step the generate workflow calls (payload `{prepare_media_step: "start" | "check", state: {...the whole input...}}`); returns the whole state."""
    state = dict(event.get("state") or {})
    loc = str(state.get("locale") or "en")
    return start_step(state, loc) if event.get("prepare_media_step") == "start" else check_step(state, loc)
