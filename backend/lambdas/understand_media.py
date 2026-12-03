"""UNDERSTAND the long library videos of a Create request, and CUT the moments the plan uses (R251, docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md).

Two groups of steps of the generate workflow, served by the launcher function exactly like `prepare_media.py` (the workflow calls it by name: no new function, no new resource):

  understand_step "start"   one `digest_client.start` for every library video longer than the light threshold (`common/understand.LIGHT_S`): the digest service (R247) reads it where it lies. Cheap and at once.
  understand_step "check"   one poll of the digests (the workflow waits between polls with a growing pause, up to `UNDERSTAND_MAX_WAIT_S`: 20 minutes). Each source ends as
                              ready      its digest is read (cut to its share of the planner's token budget) and kept in S3 (`understood.json`);
                              fallback   unavailable, failed, too slow, or any other trouble: the source is prepared the way a library video always was (the first `used_seconds` from the start the person chose) and the
                                         video is still made; a warning is written on the video's record;
                              dropped    the safety reading refused it, or it is gone: it is left out and listed in `skipped_media` (reason `unusable` / `gone`: neutral, never a safety word), as an unusable clip is.
                            When every source has ended, the fallbacks join `prepare_media` and the workflow goes on to the prepare steps.
  understand_step "merge"   (after the prepare steps) the digests become planner assets, numbered after the short clips (`common/understand.moment_assets`), the real digest cost is stamped on the video row
                              (`c_digest`, inside `cost_usd`), the phase 'understanding' is removed. Nothing here calls a model or reads a source.
  cut_step "start" / "check"   (after the plan) ONLY the moments the plan shows are cut from the originals: the clip pipeline's own prepare (`vidup_prepare.start(length=...)`: ranged reads, the safety verdict of every
                            cut, the description, the sound check, cached per source + start + length), at most `CUT_MAX_INFLIGHT` at a time. A moment that cannot be cut is taken out of the plan (`media_plan.drop_moment`) and the
                            plan goes on; the video is never failed for it. The cut moments' files are copied into the video's own assets (`uclip_V<n>.mp4`) and their record is filled in the plan; their cost (`c_vidup`) is
                            charged once.

Every step returns the whole state. A step that raises is caught by the workflow, which goes on WITHOUT the digest (understand) or with the plan as it is (cut): the digest never fails a video.
"""
import json
import logging
import os
import time
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import boto3

from common import digest_client as DC
from common import edit_intent as EI
from common import fanout, media_state as MS, understand as U, vidup as V
from common import vidup_prepare as prepare

logger = logging.getLogger()

PHASE_UNDERSTAND = "understanding"
PHASE_CUT = "cutting"
MAX_WAIT_S = int(os.environ.get("UNDERSTAND_MAX_WAIT_S", str(U.DEFAULT_MAX_WAIT_S)))   # the knob: how long the workflow waits for the digests (20 minutes), then each source that is not ready falls back
CUT_WAIT_S = int(os.environ.get("CUT_MAX_WAIT_S", "600"))                               # how long the workflow waits for the cuts; a moment not cut by then is taken out of the plan
CUT_MAX_INFLIGHT = int(os.environ.get("CUT_MAX_INFLIGHT", "20"))                        # cuts running at once (the analysis function's reserved concurrency is 20 on QA, 5 on prod: the rest wait their turn, none is lost)
POLL_FAILURES_MAX = 6                                                                    # polls in a row that could not reach the digest function, before the wait is given up
UNDERSTOOD_FILE = "understood.json"
RECORDING_FILE = "recording.json"   # R314: the recording of a recording-led video (its facts, where it lies, its spoken words): common/understand.recording_doc

# reasons written on the record / skipped_media
GONE, UNUSABLE = "gone", "unusable"
FALLBACK_REASONS = ("unavailable", "failed", "slow", "paused", "too_long", "too_big", "not_ready", "unreadable", "error", "off")

# digest `start` / `status` answers that mean what
_READY, _OPEN = "ready", ("queued", "running")


# ----------------------------------------------------------------------------- helpers
def _table():
    return boto3.resource("dynamodb").Table(os.environ.get("VIDEOS_TABLE", "Videos"))


def _s3():
    return boto3.client("s3")


def _bucket() -> str:
    return os.environ["ASSETS_BUCKET"]


def _get_json(key: str) -> Any:
    return json.loads(_s3().get_object(Bucket=_bucket(), Key=key)["Body"].read().decode("utf-8"))


def _put_json(key: str, obj: Any) -> None:
    _s3().put_object(Bucket=_bucket(), Key=key, Body=json.dumps(obj, separators=(",", ":")).encode("utf-8"), ContentType="application/json")


def understood_key(video_id: str) -> str:
    return f"generation/v2/{video_id}/assets/{UNDERSTOOD_FILE}"


def recording_key(video_id: str, n: int = 1) -> str:
    """The recording's own file; the 2nd, 3rd ... recording of a video that joins several (R326) is `recording_2.json` ..."""
    return f"generation/v2/{video_id}/assets/{RECORDING_FILE if n == 1 else RECORDING_FILE.replace('.json', f'_{n}.json')}"


def enabled(cfg: Optional[Dict[str, Any]] = None) -> bool:
    """The launcher can call the digest service (`DIGEST_FUNCTION`), the workflow here has the steps (`UNDERSTAND_STEP=1`, set by the stack with the digest flag) AND the runtime knob `video_understanding` is on."""
    return U.server_enabled(cfg)


def max_wait_s() -> int:
    try:
        from common import plans
        return int(plans.config().get("understand_max_wait_s") or MAX_WAIT_S)
    except Exception:   # noqa: BLE001
        return MAX_WAIT_S


def _set_phase(video_id: str, attr: str, n: int, of: int) -> None:
    try:
        _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET #a = :p", ExpressionAttributeNames={"#a": attr}, ExpressionAttributeValues={":p": {"n": int(n), "of": int(of)}})
    except Exception:   # noqa: BLE001 - the progress is information, never a reason to fail a video
        logger.exception("UNDERSTAND_PHASE_NOT_WRITTEN")


def _entry(e: Dict[str, Any], **kw: Any) -> Dict[str, Any]:
    return {"id": e["id"], "start": e.get("start", 0.0), "sound": bool(e.get("sound")), "dur": e.get("dur"), "hear": e.get("hear", True), **({"taken": e["taken"]} if e.get("taken") else {}), **({"tsrc": e["tsrc"]} if e.get("tsrc") else {}), **({"tz": e["tz"]} if e.get("tz") else {}), **({"where": e["where"]} if e.get("where") else {}),
            **({"rec": True} if e.get("rec") else {}), **kw}   # R314 `rec`: the recording of a recording-led video (its digest keeps the spoken words)


def classify(e: Dict[str, Any], r: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The state entry of one source from the digest service's answer to `start` (or `status`) for it: s = wait | ready | fallback | drop (+ reason, digest id, whether THIS video pays the digest)."""
    if not isinstance(r, dict):
        return _entry(e, s="fallback", reason="unavailable")
    st, did = str(r.get("status") or ""), r.get("digest_id")
    fresh = r.get("action") in ("started", "restarted")
    if did and st == _READY:
        return _entry(e, s="ready", digest=did, fresh=fresh, cost=_cost(r))
    if did and st in _OPEN:
        return _entry(e, s="wait", digest=did, fresh=fresh)
    if st == "refused":
        return _entry(e, s="drop", reason=UNUSABLE, digest=did)
    if st == "not_found":
        return _entry(e, s="drop", reason=GONE)
    reason = st if st in FALLBACK_REASONS else "failed" if st == "failed" else "unavailable"
    return _entry(e, s="fallback", reason=reason)


def _cost(r: Dict[str, Any]) -> float:
    try:
        return float((r.get("cost") or {}).get("c_digest_usd") or 0.0)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------------------------- UNDERSTAND: start
def start_step(state: Dict[str, Any], loc: str = "en") -> Dict[str, Any]:
    user, video_id = str(state["user_id"]), str(state["video_id"])
    wanted = list(state.get("understand_media") or [])
    rec_ids = EI.source_ids(state) if EI.is_recording(state) else []   # R314: the route Create stored (`edit_route`); none for every video of before. R326: one or several recordings
    if rec_ids:
        wanted = [{**e, "rec": True} if e.get("id") in rec_ids else e for e in wanted]
        if sum(1 for e in wanted if e.get("rec")) != len(set(rec_ids)):   # a recording is not among the videos to understand: it cannot be kept; today's story video is made
            state = _downgrade(state, video_id)
    results: Optional[List[Dict[str, Any]]] = None
    why = ""
    if not (os.environ.get("UNDERSTAND_STEP") == "1" and DC.enabled()):   # the knob was checked at Create; a source accepted there is read now unless the service itself is gone
        why = "off"
    else:
        try:
            res = DC.start(user, [{"ref": e["id"], "library_item_id": e["id"], **({"words": True} if e.get("rec") else {})} for e in wanted])   # R314 `words`: the recording's digest keeps its spoken words and skips the speech gate
            if res.get("ok") is True and isinstance(res.get("results"), list) and len(res["results"]) == len(wanted):
                results = res["results"]
            else:
                why = str(res.get("code") or "error")
        except Exception as exc:   # noqa: BLE001 - the digest never fails a video: every source falls back
            why = "unavailable"
            logger.warning("UNDERSTAND_START_FAILED video=%s %s", video_id, type(exc).__name__)
    entries = [classify(e, (results or [None] * len(wanted))[i]) if results else _entry(e, s="fallback", reason=why or "unavailable") for i, e in enumerate(wanted)]
    _set_phase(video_id, "understand_phase", sum(1 for x in entries if x["s"] != "wait"), len(entries))
    logger.info("UNDERSTAND_START video=%s sources=%s waiting=%s", video_id, len(entries), sum(1 for x in entries if x["s"] == "wait"))
    return {**state, "understand": {"deadline": int(time.time()) + max_wait_s(), "entries": entries, "polls": 0, "failures": 0, "wait_s": U.backoff_s(0), "done": False}, "understand_done": False}


# ----------------------------------------------------------------------------- UNDERSTAND: check
def check_step(state: Dict[str, Any], loc: str = "en") -> Dict[str, Any]:
    user, video_id = str(state["user_id"]), str(state["video_id"])
    u = dict(state.get("understand") or {})
    entries = [dict(e) for e in u.get("entries") or []]
    polls, failures = int(u.get("polls") or 0) + 1, int(u.get("failures") or 0)
    waiting = [e for e in entries if e["s"] == "wait"]
    if waiting:
        try:
            res = DC.status(user, [e["digest"] for e in waiting])
            rows = res.get("results") if res.get("ok") is True else None
            if not isinstance(rows, list) or len(rows) != len(waiting):
                raise DC.DigestUnavailable(str(res.get("code") or "off-contract"))
            failures = 0
            by_id = {r.get("digest_id"): r for r in rows if isinstance(r, dict)}
            for e in waiting:
                r = by_id.get(e["digest"])
                if r is None:
                    continue
                st = str(r.get("status") or "")
                if st == _READY:
                    e.update(s="ready", cost=_cost(r))
                elif st in _OPEN:
                    continue
                elif st == "refused":
                    e.update(s="drop", reason=UNUSABLE)
                elif st == "not_found":
                    e.update(s="fallback", reason="unavailable")   # the digest vanished (a purge): not the source's fault, the source is still there
                else:   # failed, expired, anything else: today's behaviour for this source
                    e.update(s="fallback", reason="failed" if st == "failed" else "unavailable")
        except Exception as exc:   # noqa: BLE001 - a poll that cannot reach the service is tried again; many in a row give up (the deadline below ends the wait in any case)
            failures += 1
            logger.warning("UNDERSTAND_POLL_FAILED video=%s %s (%s in a row)", video_id, type(exc).__name__, failures)
    if any(e["s"] == "wait" for e in entries) and (time.time() > float(u.get("deadline") or 0) or failures >= POLL_FAILURES_MAX):
        for e in entries:
            if e["s"] == "wait":
                e.update(s="fallback", reason="slow" if failures < POLL_FAILURES_MAX else "unavailable")
    open_n = sum(1 for e in entries if e["s"] == "wait")
    _set_phase(video_id, "understand_phase", len(entries) - open_n, len(entries))
    u.update(entries=entries, polls=polls, failures=failures, wait_s=U.backoff_s(polls))
    if open_n:
        return {**state, "understand": {**u, "done": False}, "understand_done": False}
    return _finish_check(state, u, user, video_id)


def _finish_check(state: Dict[str, Any], u: Dict[str, Any], user: str, video_id: str) -> Dict[str, Any]:
    """Every source has ended: read the digests of the ready ones (cut to their share of the planner's budget), keep them in S3, send the fallbacks to the prepare steps."""
    entries = u["entries"]
    recording: Optional[Dict[str, Any]] = None
    recs = [e for e in entries if e.get("rec")]
    if recs and EI.is_recording(state):   # R314: the recording of a recording-led video (R326: every recording of a joined video, in the order attached)
        order = EI.source_ids(state)
        recs.sort(key=lambda e: order.index(e["id"]) if e["id"] in order else len(order))
        kept: List[Dict[str, Any]] = []
        for n, e in enumerate(recs, start=1):
            got = _keep_recording(user, video_id, e, n, _prompt_of(state, video_id), _hint_sources(state, video_id)) if e["s"] == "ready" else None
            if got is None:
                break
            kept.append(got)
        if len(kept) != len(recs):   # not read, refused, or its words cannot be used (a failed transcription, a text check that did not answer): today's story video is made from them, by today's rules for each source
            state = _downgrade(state, video_id)
        else:
            recording = kept[0] if len(kept) == 1 else {**kept[0], "keys": [k["key"] for k in kept], "words": sum(k["words"] for k in kept), "has_speech": any(k["has_speech"] for k in kept)}
            for e in recs:
                e["s"] = "rec"   # kept whole (or cut): it is not a source of moments and never goes to the clip path
    ready = [e for e in entries if e["s"] == "ready"]
    views: Dict[str, Any] = {}
    if ready:
        budgets = U.token_budgets([_duration(e) for e in ready])
        groups: Dict[int, List[Dict[str, Any]]] = {}
        for e, b in zip(ready, budgets):
            groups.setdefault(b, []).append(e)
        for budget, grp in groups.items():
            for i in range(0, len(grp), 100):   # `get` with `inline` takes at most 100 digests a call
                chunk = grp[i:i + 100]
                try:
                    res = DC.get(user, [e["digest"] for e in chunk], inline=True, max_tokens=budget)
                    rows = res.get("results") if res.get("ok") is True else None
                    if not isinstance(rows, list):
                        raise DC.DigestUnavailable(str(res.get("code") or "off-contract"))
                except Exception as exc:   # noqa: BLE001 - these sources cannot be read: they fall back
                    logger.warning("UNDERSTAND_GET_FAILED video=%s %s", video_id, type(exc).__name__)
                    rows = []
                got = {r.get("digest_id"): r for r in rows if isinstance(r, dict)}
                for e in chunk:
                    r = got.get(e["digest"])
                    doc = r.get("digest") if isinstance(r, dict) and r.get("status") == _READY else None
                    if isinstance(doc, dict) and isinstance(doc.get("moments"), list) and doc["moments"]:
                        views[e["id"]] = doc
                    else:
                        e.update(s="fallback", reason="unavailable")
    ready = [e for e in entries if e["s"] == "ready"]
    fallback = [{"id": e["id"], "start": e.get("start", 0.0), "sound": bool(e.get("sound"))} for e in entries if e["s"] == "fallback"]
    drops = [{"id": e["id"], "reason": e["reason"]} for e in entries if e["s"] == "drop"]
    _stamp_items(user, entries)
    if ready:
        _put_json(understood_key(video_id), {"order": [e["id"] for e in ready], "views": {k: views[k] for k in (e["id"] for e in ready)}})
    for e in entries:
        if e["s"] == "fallback":
            logger.warning("UNDERSTAND_FALLBACK video=%s id=%s reason=%s", video_id, e["id"], e.get("reason"))
    _mark_fallbacks(video_id, [{"id": e["id"], "reason": e["reason"]} for e in entries if e["s"] == "fallback"])
    out = {k: v for k, v in state.items() if k != "understand_media"}
    pend = list(out.get("prepare_media") or []) + fallback
    if pend:
        out["prepare_media"] = pend
    cost = round(sum(float(e.get("cost") or 0.0) for e in entries if e["s"] in ("ready", "rec") and e.get("fresh")), 6)   # THIS video pays the digests it started; a cached or joined one cost it nothing
    if recording is not None:
        out["recording"] = recording   # R314: {key, words, has_speech}: the plan step reads `recording.json` from here
    return {**out, "understand": {"done": True, "ready": len(ready), "fallback": len(fallback), "drops": drops, "cost": cost, "key": understood_key(video_id) if ready else "", "entries": [
        {"id": e["id"], "s": e["s"], "keep_sound": bool(e.get("hear", True)), **({"taken": e["taken"]} if e.get("taken") else {}), **({"tsrc": e["tsrc"]} if e.get("tsrc") else {}), **({"tz": e["tz"]} if e.get("tz") else {}), **({"where": e["where"]} if e.get("where") else {})} for e in entries]}, "understand_done": True}


def _stamp_items(user: str, entries: List[Dict[str, Any]]) -> None:
    """R285 (only under media_analysis_mode lazy): the digest service read the whole source, safety first (`lv/digest_passes`), so its answer is the item's verdict: a ready digest = `verified` (and the item
    has been read for the planner: `analysis.v` 1), a refused one = `refused`. Written on the library item so every later video knows without asking. Never raises; eager leaves the item untouched."""
    try:
        from common import plans
        if not MS.lazy(plans.config()):
            return
        v = MS.safety_version()
        for e in entries:
            if e["s"] in ("ready", "rec"):
                MS.record_safety(user, e["id"], MS.VERIFIED, v)
                MS.record_analysis(user, e["id"], float(e.get("cost") or 0.0))
            elif e["s"] == "drop" and e.get("reason") == UNUSABLE:
                MS.record_safety(user, e["id"], MS.REFUSED, v, "digest")
    except Exception:   # noqa: BLE001 - the item's note is never worth a failed video
        logger.exception("UNDERSTAND_STAMP_FAILED")


def _duration(e: Dict[str, Any]) -> float:
    try:
        return float(e.get("dur") or 0.0)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------------------------- R314: the recording of a recording-led video
def _keep_recording(user: str, video_id: str, e: Dict[str, Any], n: int = 1, prompt: str = "", hint_sources: Any = ()) -> Optional[Dict[str, Any]]:
    """The recording's digest is ready: its spoken words are read (one `get`), checked for use (`understand.words_usable`: whole and screened), joined with the facts of the library item and kept as `recording.json` in the
    video's assets. -> {key, words, has_speech}, or None when anything is missing (the caller then makes today's story video). Never raises."""
    try:
        from common import library as lib, library_video_raw as raw
        res = DC.get(user, [e["digest"]], inline=True, words=True, max_tokens=U.MIN_SOURCE_TOKENS)
        rows = res.get("results") if res.get("ok") is True else None
        row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
        words = row.get("words") if row.get("status") == _READY else None
        if not U.words_usable(words):
            logger.warning("RECORDING_WORDS_NOT_USABLE video=%s complete=%s checked=%s", video_id, (words or {}).get("complete") if isinstance(words, dict) else None, (words or {}).get("text_checked") if isinstance(words, dict) else None)
            return None
        item = lib.get_item(user, e["id"])
        if not raw.is_raw(item):
            return None
        key = raw.original_key(user, e["id"], str(item.get("ext") or "mp4"))
        header = (row.get("digest") or {}).get("header") or {}
        words, fixes = glossary_words(words, prompt, hint_sources)   # R380: plus per-video hints (typed prompt/title/saved terms), every correction logged in recording.json `stt_fixes`.  R370: near-homophones of a brand word the person wrote (Cloud for Claude): free, deterministic; the board's `say` words follow the corrected word
        words, fixes = _apply_saved_spellings(user, words, fixes)   # R406: the person's own saved wrong -> right pairs (common/my_spellings.py), only when they turned "Remember this spelling" on
        doc = U.recording_doc(e["id"], item, lib.bucket(), key, words, digest_id=e["digest"], gist=str(header.get("gist") or ""))
        if fixes:
            doc["stt_fixes"] = fixes[:200]   # R380: [{i, t, original, replacement, reason}] so the change can be shown and undone (the original word is kept here)
        _put_json(recording_key(video_id, n), doc)
        logger.info("RECORDING_KEPT video=%s words=%s seconds=%s", video_id, len(doc["words"]), doc["source"]["duration"])
        return {"key": recording_key(video_id, n), "words": len(doc["words"]), "has_speech": bool(doc["words"])}
    except Exception:   # noqa: BLE001 - the recording never fails a video here: the story path takes over
        logger.exception("RECORDING_NOT_KEPT video=%s", video_id)
        return None


def glossary_words(words: Any, prompt: str, hint_sources: Any = ()) -> Tuple[Any, list]:
    """R370 + R380: `words` (a words.json document) with the glossary post-fix and then the per-video hints applied to its rows; the document itself is returned unchanged when nothing is fixed. `hint_sources`: [(kind, text)]
    (kind prompt|title|doc|saved; the prompt itself is always a source). Returns (words, corrections) with corrections = [{i, t, original, replacement, reason}]. Never raises."""
    try:
        from lv import stt_glossary, stt_hints
        orig = words.get("words") or []
        rows, _pairs = stt_glossary.glossary_fix(orig, prompt)
        fixes = [{"i": i, "t": r[0], "original": str(o[2]), "replacement": str(r[2]), "reason": "glossary"} for i, (o, r) in enumerate(zip(orig, rows)) if str(o[2]) != str(r[2])]
        srcs = [("prompt", prompt)] + [(k, t) for k, t in (hint_sources or []) if t]
        rows, more = stt_hints.hint_fix(rows, stt_hints.extract_hints(srcs), str(words.get("language") or "en"))
        fixes += more
        return ({**words, "words": rows} if fixes else words), fixes
    except Exception:   # noqa: BLE001
        return words, []


def _apply_saved_spellings(user: str, words: Any, fixes: list) -> Tuple[Any, list]:
    """R406: the words with the person's saved spellings applied (exact whole-word, accent- and case-insensitive); each change is added to `fixes` with reason "saved". Never raises: unchanged on any problem."""
    try:
        from common import my_spellings
        from engine import fix_word
        pairs = my_spellings.pairs(user)
        if not pairs or not isinstance(words, dict):
            return words, fixes
        words, more = fix_word.replace_words_doc(words, pairs)
        return words, list(fixes) + more
    except Exception:   # noqa: BLE001
        return words, fixes


def _hint_sources(state: Dict[str, Any], video_id: str) -> list:
    """R380: the other text the person gave for this video (title; a document's text is not available at this step, saved terms have no store yet). Never raises."""
    try:
        t = state.get("title")
        out = [("title", str(t))] if t else []
        try:   # R406: the person's saved spellings are hint terms too (weak: kind "saved")
            from common import my_spellings
            saved = my_spellings.saved_text(state.get("user_id")) if state.get("user_id") else ""
            if saved:
                out.append(("saved", saved))
        except Exception:   # noqa: BLE001
            pass
        return out
    except Exception:   # noqa: BLE001
        return []


def _prompt_of(state: Dict[str, Any], video_id: str) -> str:
    """R370: the person's own prompt text (evidence for the glossary), from the state or the video row; "" when unknown. Never raises."""
    try:
        if state.get("prompt"):
            return str(state["prompt"])
        return str((_table().get_item(Key={"video_id": video_id}).get("Item") or {}).get("prompt") or "")
    except Exception:   # noqa: BLE001
        return ""


def _downgrade(state: Dict[str, Any], video_id: str) -> Dict[str, Any]:
    """The recording cannot be kept as the video: the route goes back to today's story video, and the row keeps the one line that says so (`rec_note`, shown once after the video: common/making.note_view)."""
    logger.warning("RECORDING_ROUTE_DOWNGRADED video=%s", video_id)
    try:
        _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET rec_note = :n", ExpressionAttributeValues={":n": EI.NOTE_FALLBACK_STORY})
    except Exception:   # noqa: BLE001
        logger.exception("RECORDING_NOTE_NOT_WRITTEN")
    return EI.downgraded(state)


def _mark_fallbacks(video_id: str, rows: List[Dict[str, str]]) -> None:
    if not rows:
        return
    try:
        _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET understand_fallback = :f", ExpressionAttributeValues={":f": rows[:50]})
    except Exception:   # noqa: BLE001
        logger.exception("UNDERSTAND_FALLBACK_NOT_RECORDED")


# ----------------------------------------------------------------------------- UNDERSTAND: merge (after the prepare steps)
def merge_step(state: Dict[str, Any], loc: str = "en") -> Dict[str, Any]:
    """The digests become planner assets after the short clips; the record gets the digest cost and the dropped sources; the phase ends."""
    video_id = str(state["video_id"])
    u = dict(state.get("understand") or {})
    plain = V.load_assets(state, lambda k: _get_json(str(k)))
    moments: List[Dict[str, Any]] = []
    n_src = int(u.get("ready") or 0)
    if n_src and u.get("key"):
        doc = _get_json(str(u["key"]))
        keep = {e["id"]: bool(e.get("keep_sound", True)) for e in u.get("entries") or []}
        taken = {e["id"]: e.get("taken") for e in u.get("entries") or []}
        tmeta = {e["id"]: {"src": e.get("tsrc"), "tz": e.get("tz"), "where": e.get("where")} for e in u.get("entries") or []}   # R296: where each video's time came from (a container's is UTC)
        for n, sid in enumerate(doc["order"], start=1):
            moments += U.moment_assets(n, n_src, sid, doc["views"][sid], len(plain) + len(moments) + 1, sound=keep.get(sid, True), taken=taken.get(sid), taken_meta=tmeta.get(sid))
    drops = list(u.get("drops") or [])
    out = {k: v for k, v in state.items() if k not in ("understand", "understand_done", "video_assets", "video_assets_key")}
    assets = plain + moments
    assets_key = ""
    if assets:
        assets_key = f"generation/v2/{video_id}/assets/video_assets.json"
        opts: Dict[str, Any] = {"video_assets": assets}
        put = lambda key, text: _s3().put_object(Bucket=_bucket(), Key=key, Body=text.encode("utf-8"), ContentType="application/json")   # noqa: E731
        if not V.spill_assets(opts, assets_key, put):   # a few: they stay in the workflow's input; the file is written anyway (a plan made AGAIN for this video reads it back: recover_handler.replan_input)
            put(assets_key, json.dumps(assets, separators=(",", ":")))
        out["video_assets"] = opts["video_assets"]
        if opts.get("video_assets_key"):
            out["video_assets_key"] = opts["video_assets_key"]
    elif not (state.get("media") or state.get("library_media") or state.get("deck") or (EI.is_recording(state) and state.get("recording"))):   # R314: a recording kept whole is the video; it is no planner asset
        _note(video_id, drops, 0.0)
        import prepare_media as PM
        raise PM.NothingUsable(",".join(d["reason"] for d in drops) or "no videos")
    _note(video_id, drops, float(u.get("cost") or 0.0), assets_key)
    out["understood"] = {"sources": n_src, "moments": len(moments), "fallback": int(u.get("fallback") or 0), "dropped": len(drops)}
    logger.info("UNDERSTAND_DONE video=%s sources=%s moments=%s fallback=%s dropped=%s c_digest=%s", video_id, n_src, len(moments), u.get("fallback"), len(drops), u.get("cost"))
    return out


def _note(video_id: str, drops: List[Dict[str, str]], cost: float, assets_key: str = "") -> None:
    """The record: the dropped sources join `skipped_media`, the digests THIS video started are charged once (`c_digest`, inside `cost_usd`: the condition makes a rerun of the step add nothing), no more phase."""
    from botocore.exceptions import ClientError

    def write(with_cost: bool) -> None:
        sets, vals, adds = [], {}, []
        if assets_key:
            sets.append("video_assets_key = :ak")
            vals[":ak"] = assets_key
        if drops:
            sets.append("skipped_media = list_append(if_not_exists(skipped_media, :none), :sk)")
            vals[":none"], vals[":sk"] = [], drops
        if with_cost:
            adds += ["c_digest :cd", "cost_usd :cd"]
            vals[":cd"] = Decimal(str(round(cost, 6)))
        expr = ("SET " + ", ".join(sets) if sets else "") + (" ADD " + ", ".join(adds) if adds else "") + " REMOVE understand_phase"
        kw: Dict[str, Any] = {"ExpressionAttributeValues": vals} if vals else {}
        if with_cost:
            kw["ConditionExpression"] = "attribute_not_exists(c_digest)"
        _table().update_item(Key={"video_id": video_id}, UpdateExpression=expr.strip(), **kw)

    try:
        try:
            write(cost > 0)
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            write(False)
    except Exception:   # noqa: BLE001 - the note is never worth a failed video
        logger.exception("UNDERSTAND_NOTE_FAILED video=%s", video_id)
    if drops:   # R264: a long video we could not use gives back its own line of the price, once (common/dropped_parts.py; only rows made with `grace` know the split)
        from common import dropped_parts
        dropped_parts.return_dropped(video_id, [str(d.get("id") or "") for d in drops])


# ----------------------------------------------------------------------------- CUT (after the plan)
def _lam():
    return boto3.client("lambda")


def _files_there(rec: Dict[str, Any]) -> bool:
    try:
        _s3().head_object(Bucket=os.environ["VIDUP_BUCKET"], Key=rec["mezz_key"])
        return True
    except Exception:   # noqa: BLE001
        return False


def _start_cut(user: str, e: Dict[str, Any], rec: Dict[str, Any], count: bool, loc: str) -> Dict[str, Any]:
    m = rec["moment"]
    out = {"id": e["id"], "count": count}
    try:
        status, cid, crec = prepare.start(user, m["source_id"], float(m["start"]), bool(m.get("sound")), loc=loc, length=round(float(m["end"]) - float(m["start"]), 1), count_quota=count,
                                          invoke=lambda fn, payload: _lam().invoke(FunctionName=fn, InvocationType="Event", Payload=payload), files_there=_files_there)
    except Exception as exc:   # noqa: BLE001 - one cut never stops the others: its moment leaves the plan
        import prepare_media as PM
        if not isinstance(exc, (V.Refused, V.Paused, prepare.Failure)):
            logger.exception("CUT_START_FAILED")
        return {**out, "s": "skip", "reason": PM._reason_for(exc), **PM.deferred_by_cap(exc)}
    if V.usable(crec):
        return {**out, "s": "ready", "clip": cid}
    if crec and crec.get("status") in (V.REJECTED, V.FAILED):
        return {**out, "s": "skip", "reason": UNUSABLE if crec.get("status") == V.REJECTED else "unavailable"}
    return {**out, "s": "wait", "clip": cid}


def cut_start(state: Dict[str, Any], loc: str = "en") -> Dict[str, Any]:
    ids = [str(i) for i in state.get("cut_moments") or []]
    entries = [{"id": cid, "s": "queued"} for cid in ids]   # a long video counts ONCE against the day's clips, whatever number of its moments are cut: the first moment of each source carries the count (_launch_queued)
    cut = {"deadline": int(time.time()) + CUT_WAIT_S, "entries": entries, "polls": 0}
    state = {**state, "cut": cut, "cut_done": False}
    return _launch_queued(state, loc)


def _plan(state: Dict[str, Any]) -> Dict[str, Any]:
    return _get_json(str(state["plan_key"]))


def _launch_queued(state: Dict[str, Any], loc: str) -> Dict[str, Any]:
    """Start the queued cuts while fewer than CUT_MAX_INFLIGHT are running. The plan is read once; the cuts start in parallel."""
    user = str(state["user_id"])
    cut = dict(state["cut"])
    entries = [dict(e) for e in cut["entries"]]
    room = CUT_MAX_INFLIGHT - sum(1 for e in entries if e["s"] == "wait")
    queued = [e for e in entries if e["s"] == "queued"][:max(0, room)]
    if queued:
        recs = {r["id"]: r for r in _plan(state).get("video_assets") or []}
        counted = {e.get("source") for e in entries if e.get("count")}
        jobs: List[Tuple[Dict[str, Any], Dict[str, Any], bool]] = []
        for e in queued:
            rec = recs.get(e["id"])
            if rec is None or not isinstance(rec.get("moment"), dict):
                e.update(s="skip", reason="unavailable")
                continue
            src = rec["moment"]["source_id"]
            first = src not in counted
            counted.add(src)
            e["source"] = src
            jobs.append((e, rec, first))
        started = fanout.run(lambda j: _start_cut(user, j[0], j[1], j[2], loc), jobs) if jobs else []
        for (e, _rec, _first), got in zip(jobs, started):
            e.update({k: v for k, v in got.items() if k != "id"})
    cut["entries"] = entries
    _set_phase(str(state["video_id"]), "cut_phase", sum(1 for e in entries if e["s"] in ("ready", "skip")), len(entries))
    return {**state, "cut": cut, "cut_done": False}


def cut_check(state: Dict[str, Any], loc: str = "en") -> Dict[str, Any]:
    user, video_id = str(state["user_id"]), str(state["video_id"])
    cut = dict(state.get("cut") or {})
    now, deadline = time.time(), float(cut.get("deadline") or 0)
    entries = []
    for e in cut.get("entries") or []:
        e = dict(e)
        if e["s"] == "wait":
            rec = V.get_record(user, e["clip"])
            st = rec.get("status") if rec else None
            if st == V.READY:
                e["s"] = "ready"
            elif st == V.REJECTED:
                e.update(s="skip", reason=UNUSABLE)
            elif rec is None or st == V.FAILED:
                e.update(s="skip", reason="unavailable")
            elif now > deadline or now - int(rec.get("created") or now) >= prepare.PREPARE_STALE_S:
                e.update(s="skip", reason="slow")
        elif e["s"] == "queued" and now > deadline:
            e.update(s="skip", reason="slow")
        entries.append(e)
    state = {**state, "cut": {**cut, "entries": entries, "polls": int(cut.get("polls") or 0) + 1}}
    if any(e["s"] == "queued" for e in entries):
        state = _launch_queued(state, loc)
        entries = state["cut"]["entries"]
    if any(e["s"] in ("queued", "wait") for e in entries):
        _set_phase(video_id, "cut_phase", sum(1 for e in entries if e["s"] in ("ready", "skip")), len(entries))
        return {**state, "cut_done": False}
    return cut_finish(state, entries, user, video_id)


def cut_finish(state: Dict[str, Any], entries: List[Dict[str, Any]], user: str, video_id: str) -> Dict[str, Any]:
    """Every cut has ended. The moments cut are copied into the video's own assets and their record is filled in the plan; the ones that could not be cut leave the plan (the plan goes on, shorter by their beats)."""
    from engine import media_plan
    plan_key = str(state["plan_key"])
    plan = _get_json(plan_key)
    pfx = f"generation/v2/{video_id}/assets/"
    ready = [e for e in entries if e["s"] == "ready"]
    recs = {e["id"]: V.get_record(user, e["clip"]) for e in ready}
    lost = [e for e in entries if e["s"] == "skip"]
    by_plan = {r["id"]: r for r in plan.get("video_assets") or []}

    def copy(e: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        rec = recs.get(e["id"])
        if not V.usable(rec):
            return None
        n = e["id"][1:]
        src = os.environ["MEDIA_BUCKET"] if rec.get("src") == "media" and os.environ.get("MEDIA_BUCKET") else os.environ["VIDUP_BUCKET"]
        try:
            _s3().copy_object(CopySource={"Bucket": src, "Key": rec["mezz_key"]}, Bucket=_bucket(), Key=f"{pfx}uclip_V{n}.mp4", ContentType="video/mp4", MetadataDirective="REPLACE")
            audio = None
            if rec.get("audio_used") and rec.get("audio_key"):
                _s3().copy_object(CopySource={"Bucket": src, "Key": rec["audio_key"]}, Bucket=_bucket(), Key=f"{pfx}uclip_V{n}.m4a", ContentType="audio/mp4", MetadataDirective="REPLACE")
                audio = f"{pfx}uclip_V{n}.m4a"
            return {"key": f"{pfx}uclip_V{n}.mp4", "audio_key": audio, "w": int(rec["w"]), "h": int(rec["h"]), "duration": float(rec["duration"]), "audio": bool(rec.get("audio_used"))}
        except Exception:   # noqa: BLE001 - a copy that failed drops that moment, never the video
            logger.exception("CUT_COPY_FAILED id=%s", e["id"])
            return None
    copied = fanout.run(copy, ready) if ready else []
    dropped: List[str] = [e["id"] for e in lost]
    usd = 0.0
    cids: List[str] = []
    for e, got in zip(ready, copied):
        if got is None:
            dropped.append(e["id"])
            continue
        by_plan[e["id"]].update(got)
        cids.append(e["clip"])
    won = fanout.run(lambda c: V.claim_cost(user, c, video_id), cids) if cids else []
    for c, w in zip(cids, won):   # a cut already paid for by another video costs this one nothing (the first video that uses a clip carries it)
        if w:
            usd += V.clip_cost(V.get_record(user, c) or {})
    removed = 0
    for cid in dropped:
        removed += media_plan.drop_moment(plan, cid)
    _put_json(plan_key, plan)
    _cut_note(video_id, usd, cids, dropped, plan)
    out = {k: v for k, v in state.items() if k not in ("cut", "cut_done", "cut_moments")}
    out["beat_ids"] = [b["id"] for b in plan["beats"]]
    out["cut_done"] = True
    logger.info("CUT_DONE video=%s cut=%s dropped=%s beats_removed=%s c_vidup=%s", video_id, len(cids), len(dropped), removed, round(usd, 6))
    return out


def _cut_note(video_id: str, usd: float, clip_ids: List[str], dropped: List[str], plan: Dict[str, Any]) -> None:
    """The record: the cuts' cost (`c_vidup`, inside `cost_usd`; once: the condition on `cut_costed`), the clips they made (`vidup_ids`, kept so deleting the video can find them), what was taken out, no more phase;
    and `media_used` follows what the plan still shows (a source whose every shown moment was taken out is no longer used)."""
    from botocore.exceptions import ClientError

    def write(with_cost: bool) -> None:
        sets = ["moments_dropped = :md"] if dropped else []
        vals: Dict[str, Any] = {":md": len(dropped)} if dropped else {}
        adds: List[str] = []
        if with_cost:
            sets += ["cut_costed = :t", "vidup_ids = list_append(if_not_exists(vidup_ids, :none), :ids)"]
            vals.update({":t": True, ":none": [], ":ids": clip_ids})
            if usd > 0:
                adds += ["c_vidup :cv", "cost_usd :cv"]
                vals[":cv"] = Decimal(str(round(usd, 6)))
        expr = ("SET " + ", ".join(sets) if sets else "") + (" ADD " + ", ".join(adds) if adds else "") + " REMOVE cut_phase"
        kw: Dict[str, Any] = {"ExpressionAttributeValues": vals} if vals else {}
        if with_cost:
            kw["ConditionExpression"] = "attribute_not_exists(cut_costed)"
        _table().update_item(Key={"video_id": video_id}, UpdateExpression=expr.strip(), **kw)

    try:
        try:
            write(bool(clip_ids))
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            write(False)
        if dropped:
            _restate_used(video_id, plan)
    except Exception:   # noqa: BLE001 - the note is never worth a failed video
        logger.exception("CUT_NOTE_FAILED video=%s", video_id)


def _restate_used(video_id: str, plan: Dict[str, Any]) -> None:
    """After moments were taken out: the `media_used` record counts what the plan still shows."""
    from engine import media_plan
    item = _table().get_item(Key={"video_id": video_id}).get("Item") or {}
    used = dict(item.get("media_used") or {})
    if not used:
        return
    shown = media_plan.shown_ids(plan)
    left = [r for r in plan.get("video_assets") or [] if isinstance(r.get("moment"), dict) and r["id"] in shown]
    srcs_now = {int(r["moment"]["src"]) for r in left}
    plain_shown = len([r for r in plan.get("video_assets") or [] if not isinstance(r.get("moment"), dict) and r["id"] in shown])
    used["moments_used"] = plain_shown + len(left)
    used["clips_used"] = plain_shown + len(srcs_now)
    _table().update_item(Key={"video_id": video_id}, UpdateExpression="SET media_used = :u", ExpressionAttributeValues={":u": {k: int(v) for k, v in used.items()}})


def fallback_step(state: Dict[str, Any], loc: str = "en") -> Dict[str, Any]:
    """A start or a poll broke (not a digest that failed: the step itself): every video still to be understood takes the clip path, exactly as without the digest. Before the prepare steps, so they carry on with them."""
    video_id = str(state.get("video_id") or "")
    rows = [{"id": e["id"], "start": e.get("start", 0.0), "sound": bool(e.get("sound"))} for e in state.get("understand_media") or []]
    logger.warning("UNDERSTAND_FALLBACK_ALL video=%s sources=%s", video_id, len(rows))
    if EI.is_recording(state):   # R314: the recording was not read: today's story video
        state = _downgrade(state, video_id)
    _mark_fallbacks(video_id, [{"id": r["id"], "reason": "unavailable"} for r in rows])
    out = {k: v for k, v in state.items() if k not in ("understand_media", "understand", "understand_done", "understand_error", "error")}
    if rows:
        out["prepare_media"] = list(out.get("prepare_media") or []) + rows
    try:
        _table().update_item(Key={"video_id": video_id}, UpdateExpression="REMOVE understand_phase")
    except Exception:   # noqa: BLE001
        logger.exception("UNDERSTAND_PHASE_NOT_CLEARED")
    return out


# ----------------------------------------------------------------------------- the workflow's entry
def handle(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """`{understand_step: "start" | "check" | "merge", state}` or `{cut_step: "start" | "check", state}`; returns the whole state."""
    state = dict(event.get("state") or {})
    loc = str(state.get("locale") or "en")
    if event.get("understand_step"):
        return {"start": start_step, "check": check_step, "merge": merge_step, "fallback": fallback_step}[event["understand_step"]](state, loc)
    return (cut_start if event.get("cut_step") == "start" else cut_check)(state, loc)
