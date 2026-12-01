"""The stage functions of the DIGEST state machine (backend/lv_digest_stack.py, R247): UNDERSTAND one source video and store a few-token text digest of it. One execution per source. Thin handlers over `lv.digest*`; the
probe, the scene pass and the speech to text stages are the long-video stack's own (`lv_handlers`), reused unchanged, with two switches in the event: `digest` (its files live under `dg/<user>/<digest>/`, its source must be the
person's own) and `speech_gate` (no Transcribe job for a chunk with no speech in it).

Event (the execution input, plus each stage's own output): job_id (= the digest id, the cache key), user_id (the OWNER), video_id ("v1"), key (the original: `orig/<user>/<id>` of the lv upload bucket, or `v/<user>/...` of My media,
read in place), credits 0, credit_mode off, cap_usd, digest true, speech_gate true.

  probe -> screen (the clip path's safety reading, before any paid step) -> [Chunks: scenes (not for a short clip) in parallel with speech to text (gated)] -> merge -> describe (candidate moments, frames, contact sheets, posters)
  -> finish (gist, text check, the digest document, the row) ; any failure -> fail (the row says why; the slot and the day's reservation are given back)
No retry loop on any paid call (Step Functions retries only transient Lambda errors). Every paid step goes through the job row's hard cost cap first.
"""
import json
import logging
import time
from decimal import Decimal
from typing import Any, Dict, List, Optional

from common import failure_kinds
from lv import digest as D, digest_passes as DP, digest_store as DS, face_pass, jobs, s3store, stt as lvstt, stt_chunks, chunks as lvchunks, scenes as lvscenes
import lv_handlers as H

logger = logging.getLogger()
logger.setLevel(logging.INFO)
REFUSED_CODES = ("DigestRefused", "DigestBlocked")
SCHEMA_STORED = "vmk.digest.v1"


class DigestTooLong(Exception):
    pass


class DigestTooBig(Exception):
    pass


class DigestRefused(Exception):
    """The safety reading refused the source (a real verdict, or an unsure one): terminal and cached like a result; the text of the reason is a policy code, never the content."""


class DigestBlocked(Exception):
    """The words said in the source were stopped by the create flow's own text check."""


class DigestCheckFailed(Exception):
    """The safety reading could not run (a throttled or failed model call): temporary, nothing is cached as refused."""


def _count(ctx: Dict[str, Any], *, calls: int = 0, images: int = 0, tin: int = 0, tout: int = 0) -> None:
    try:
        H.table().update_item(Key={"job_id": ctx["job_id"]}, UpdateExpression="ADD model_calls :c, model_images :i, tokens_in :a, tokens_out :b", ExpressionAttributeValues={":c": int(calls), ":i": int(images), ":a": int(tin), ":b": int(tout)})
    except Exception:   # noqa: BLE001 - a counter, never a failure
        pass


def _meta_counts(ledger: Any, stage: str) -> Dict[str, int]:
    es = [e for e in ledger.entries if e.get("stage") == stage and e.get("kind") == "bedrock"]
    return {"calls": len(es), "images": sum(int(e.get("images") or 0) for e in es), "tin": sum(int(e.get("tokens_in") or 0) for e in es), "tout": sum(int(e.get("tokens_out") or 0) for e in es)}


# ------------------------------------------------------------------------------------------------ probe
def probe(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The lv probe (facts, chunk plan), then the digest's limits (4 h, 20 GB) and the light/full decision, written on the row."""
    ctx = event
    out = H.probe(ctx, context)
    dur = float(out["duration_s"])
    facts = H._facts(ctx)
    if dur > D.MAX_SOURCE_S + 60:
        raise DigestTooLong(f"{dur / 3600:.1f} hours is more than the 4 hours a digest reads")
    if int(facts.get("size_bytes") or 0) > D.MAX_SOURCE_BYTES:
        raise DigestTooBig("the file is over 20 GB")
    light = D.is_light(dur)
    try:
        jobs.set_job(H.table(), ctx["job_id"], duration_s=Decimal(str(round(dur, 2))), has_audio=bool(out["has_audio"]), light=light, width=int(out.get("width") or 0), height=int(out.get("height") or 0))
    except Exception:   # noqa: BLE001
        logger.exception("DIGEST_ROW_FACTS_FAILED")
    return {"duration_s": dur, "has_audio": bool(out["has_audio"]), "fingerprint": out["fingerprint"], "method": out["method"], "chunks": out["chunks"], "width": out.get("width"), "height": out.get("height"), "codec": out.get("codec"),
            "light": light, "range_start_s": 0.0, "range_end_s": dur}


# ------------------------------------------------------------------------------------------------ screen
def screen(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The safety reading of the source BEFORE any paid speech or description: up to 9 frames spread over the video on ONE contact sheet, judged by the clip path's own verdict (common/vision_policy: the small model, the bigger one
    confirms a sure unsafe verdict, fails closed). Refused: `DigestRefused` (terminal; a confirmed verdict is also recorded against the account like a stopped upload). The check itself failing: `DigestCheckFailed` (retryable)."""
    ctx, pr = event, event["probe"]
    jobs.progress(H.table(), ctx["job_id"], ctx["video_id"], "screen")
    js = H._jobstore(ctx)
    if js.has("screen"):   # a redrive or a retried call: the verdict is already paid for (an unsafe one never gets this far: it raises before it is stored)
        return {"ok": True, "skipped": True}
    led = H._ledger(ctx)
    facts = H._facts(ctx)
    times = DP.screen_times(float(pr["duration_s"]), bool(pr.get("light")))
    with led.timed("screen_frames"):
        imgs = DP.grab_frames(H.source(ctx), times, int(facts.get("width") or 0), int(facts.get("height") or 0), threads=H.threads())
    if not imgs:
        raise H.LvUnreadable("no picture could be read from the video")
    portrait = DP.grab_size(int(facts.get("width") or 0), int(facts.get("height") or 0)) == DP.GRAB_PORTRAIT
    sheet = DP.build_sheet([(f"{i + 1}", imgs[t]) for i, t in enumerate(sorted(imgs))], portrait)
    led.guard("screen", D.SCREEN_USD)
    ask = H._clients.get("screen_verdict")
    v = DP.screen(sheet, ask)
    led.add("screen", "bedrock", v["cost_usd"], kind_of="screen", images=1)
    _count(ctx, calls=1, images=1)
    if v["ok"]:
        js.put("screen", {"ok": True, "frames": len(imgs), "reason": ""})
        return {"ok": True, "frames": len(imgs)}
    if v["reason"].startswith("policy:check failed") or v["reason"] == "policy:unreadable":
        raise DigestCheckFailed(v["reason"][:120])
    if v["real"]:   # a confirmed verdict: recorded against the account, as the clip path does (best effort: the refusal stands without the record)
        try:
            from common import safety
            if safety.enabled():
                safety.record_block(ctx["user_id"], v["reason"].split(":", 1)[1], "model", f"digest:{ctx['job_id']}")
        except Exception:   # noqa: BLE001
            logger.exception("DIGEST_SAFETY_RECORD_FAILED")
    raise DigestRefused(v["reason"][:120])


# ------------------------------------------------------------------------------------------------ merge
def merge(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Scenes (one scene for a short clip, the merged chunk cuts for a long one) and the transcript of the whole video, from the per-chunk results."""
    ctx, pr = event, event["probe"]
    jobs.progress(H.table(), ctx["job_id"], ctx["video_id"], "merge")
    chunks = pr["chunks"]
    store, js = H._store(ctx, pr["fingerprint"]), H._jobstore(ctx)
    dur = float(pr["duration_s"])
    if pr.get("light"):
        sc = {"scenes": [{"id": 0, "t0": 0.0, "t1": round(dur, 3), "cut_score": None}], "cuts": [], "fallback_chunks": [], "method": "light"}
    else:
        sres = [H._must(store, lvchunks.chunk_key(pr["fingerprint"], "scenes", c, H._scene_params(pr["method"]))) for c in chunks]
        cuts = lvscenes.merge_chunk_cuts(chunks, sres, dur, 0.0)
        sc = {"scenes": lvscenes.scenes_from_cuts(cuts, dur, 0.0), "cuts": [{"t": round(x[0], 3), "score": round(x[1], 4), "kind": x[2]} for x in cuts],
              "fallback_chunks": [[c["start"], c["end"]] for c, r in zip(chunks, sres) if r.get("fallback")], "method": pr["method"]}
    js.put("scenes", sc)
    tr: Dict[str, Any] = {"segments": [], "pauses": [], "language": None, "degraded": False}
    gated = 0
    tres: List[Dict[str, Any]] = []
    if pr["has_audio"]:
        plan = H._plan(ctx)
        tres = [H._must(store, lvchunks.chunk_key(pr["fingerprint"], "stt", c, stt_chunks.stt_params(plan, True))) for c in chunks]
        tr = stt_chunks.assemble(chunks, tres)
        tr["degraded"] = any(r.get("degraded") for r in tres)
        gated = sum(1 for r in tres if r.get("no_speech"))
        tr["chunks_without_speech"] = gated
        tr["chunks"] = len(tres)
        gates = []
        for c, r in zip(chunks, tres):
            g = r.get("gate") or store.get(lvchunks.chunk_key(pr["fingerprint"], "stt", c, stt_chunks.stt_params(plan, True)) + "-gate")
            if g:
                gates.append({"chunk": c["index"], **g})
        tr["gate"] = gates[:4]
    if H.keep_words(ctx):   # R314: the words of the whole source (none for a file with no sound), a work file until `finish` has checked them (then `words.json` beside the digest)
        js.put("words", {"words": stt_chunks.assemble_words(chunks, tres) if pr["has_audio"] else [], "complete": not tr["degraded"]})
    js.put("transcript", tr)
    if tr["degraded"]:
        jobs.set_video(H.table(), ctx["job_id"], ctx["video_id"], degraded=True)
    return {"scenes": len(sc["scenes"]), "segments": len(tr["segments"]), "language": tr.get("language"), "degraded": bool(tr["degraded"]), "chunks_without_speech": gated}


# ------------------------------------------------------------------------------------------------ describe
def _quality_flags(w: Dict[str, Any], images: Dict[float, Any]) -> None:
    from lv import frames
    arrs = [images[t] for t in w["frame_times"] if t in images]
    w["black"] = bool(arrs) and all(frames.is_black(a) for a in arrs)
    w["blur"] = bool(arrs) and all(frames.sharpness(a) < frames.BLUR_VAR for a in arrs)
    w["dh"] = frames.dhash(arrs[0]) if arrs else None


def _link_duplicates(pool: List[Dict[str, Any]]) -> None:
    """Near-duplicate windows (the dHash of their first frame within DUP_BITS of each other): code, no model. They are linked both ways through `similar` (the numbers of the others); select_final keeps the better one."""
    from lv import frames
    for i, a in enumerate(pool):
        for b in pool[i + 1:]:
            if a.get("dh") is not None and b.get("dh") is not None and bin(a["dh"] ^ b["dh"]).count("1") <= frames.DUP_BITS:
                a.setdefault("similar", []).append(b["n"])
                b.setdefault("similar", []).append(a["n"])


def _fallback_seen(w: Dict[str, Any]) -> str:
    said = D.clamp_words(w.get("said") or "", 8)
    return f"people talk: \"{said}\"" if said else "part of the video (not described)"


def describe(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Candidate moments (deterministic), frames, contact sheets, ONE small-model call per sheet of ten, then the moments kept and their posters. A short clip is ONE moment and ONE call."""
    ctx, pr = event, event["probe"]
    jobs.progress(H.table(), ctx["job_id"], ctx["video_id"], "describe")
    js = H._jobstore(ctx)
    done = js.get("describe")
    if done is not None:   # a redrive: the sheets are already paid for
        return {"pool": done["pool_n"], "kept": len(done["kept"]), "degraded": done["degraded"], "failed_moments": len(done["failed"]), "skipped": True}
    facts, sc, tr = H._facts(ctx), H._must(js, "scenes"), H._must(js, "transcript")
    dur = float(pr["duration_s"])
    segs, pauses = tr["segments"], tr.get("pauses") or []
    light = bool(pr.get("light"))
    w_px, h_px = int(facts.get("width") or 0), int(facts.get("height") or 0)
    portrait = DP.grab_size(w_px, h_px) == DP.GRAB_PORTRAIT
    led = H._ledger(ctx)
    src = H.source(ctx)
    degraded = bool(tr.get("degraded"))
    cap = D.moments_cap(dur)
    if light:
        win = D.light_window(dur)
        win.update(n=1, frame_times=D.frame_times(win, light=True), said=D.said_text(segs, 0.0, dur, 12), speech_frac=round(D.speech_fraction(segs, 0.0, dur), 3))
        with led.timed("frames"):
            images = DP.grab_frames(src, win["frame_times"], w_px, h_px, threads=H.threads())
        if not images:
            raise H.LvUnreadable("no picture could be read from the clip")
        res = DP.light_pass(images, win, segs, led, portrait=portrait, llm_call=H.llm_call())
        c = _meta_counts(led, "describe")
        _count(ctx, calls=c["calls"], images=c["images"], tin=c["tin"], tout=c["tout"])
        row = res["row"] or {}
        win.update(seen=row.get("seen") or _fallback_seen(win), interest=row.get("interest"), quality=row.get("quality") or "ok", exclude=False, prior=D.prior(win))
        degraded = degraded or bool(res["degraded"])
        final = [dict(win, score=D.final_score(win))]
        pool_lines = [{"n": 1, "start_s": win["start_s"], "end_s": win["end_s"], "seen": win["seen"], "said": win["said"]}]
        gist = res["gist"]
        n_pool, failed = 1, [] if not res["degraded"] else [1]
    else:
        windows = D.plan_windows(dur, sc["scenes"], segs, pauses)
        pool = D.select_pool(windows, D.pool_size(cap), dur)
        for i, w in enumerate(pool, start=1):
            w.update(n=i, frame_times=D.frame_times(w), said=D.said_text(segs, w["start_s"], w["end_s"], 12))
        times = sorted({t for w in pool for t in w["frame_times"]})
        with led.timed("frames"):
            images = DP.grab_frames(src, times, w_px, h_px, threads=H.threads())
        pool = [w for w in pool if any(t in images for t in w["frame_times"])]
        if not pool:
            raise H.LvUnreadable("no picture could be read from the video")
        for w in pool:
            _quality_flags(w, images)
        _link_duplicates(pool)
        res = DP.describe_pass(pool, images, segs, led, portrait=portrait, llm_call=H.llm_call())
        c = _meta_counts(led, "describe")
        _count(ctx, calls=c["calls"], images=c["images"], tin=c["tin"], tout=c["tout"])
        for w in pool:
            r = res["rows"].get(w["n"])
            sim = sorted(set(w.get("similar") or []) | set((r or {}).get("similar") or []))
            q = "poor" if (w["black"] or w["blur"]) else ((r or {}).get("quality") or "ok")
            w.update(seen=(r or {}).get("seen") or _fallback_seen(w), interest=(r or {}).get("interest"), quality=q, exclude=bool((r or {}).get("exclude")), similar=sim)
        degraded = degraded or bool(res["degraded"])
        final = D.select_final(pool, cap, dur)
        pool_lines = [{"n": w["n"], "start_s": w["start_s"], "end_s": w["end_s"], "seen": w["seen"], "said": w["said"]} for w in pool]
        gist, n_pool, failed = "", len(pool), res["failed"]
    # posters of the moments kept: the middle frame, under the person's prefix
    pre = D.prefix(ctx["user_id"], ctx["job_id"]) + "poster/"
    kept: List[Dict[str, Any]] = []
    for k, w in enumerate(final, start=1):
        have = [t for t in w["frame_times"] if t in images]
        key = ""
        if have:
            key = f"{pre}m{k}.jpg"
            H.s3c().put_object(Bucket=H.bucket(), Key=key, Body=DP.jpeg(images[have[len(have) // 2]]), ContentType="image/jpeg")
        kept.append({"k": k, "n": w["n"], "start_s": w["start_s"], "end_s": w["end_s"], "seen": w["seen"], "interest": w.get("interest"), "quality": w.get("quality"), "score": w.get("score"), "speech_frac": w.get("speech_frac", 0.0),
                     "prior": w.get("prior"), "poster_key": key})
    face = face_pass.face_of(images, source_wh=(w_px, h_px))   # R337c: where the speaker's head is, from the frames already grabbed (None on any trouble: the digest is then what it was)
    js.put("describe", {"light": light, "cap": cap, "pool": pool_lines, "kept": kept, "gist": gist, "degraded": degraded, "failed": failed, "pool_n": n_pool, **({"face": face} if face else {})})
    return {"pool": n_pool, "kept": len(kept), "degraded": degraded, "failed_moments": len(failed)}


# ------------------------------------------------------------------------------------------------ finish
def _text_check(ctx: Dict[str, Any], segments: List[Dict[str, Any]], whole: bool = False, seen: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """The words said in the source through the create flow's own text check (the same one the lv safety stage uses: up to two small-model calls over evenly sampled slices of the transcript). A block is recorded against the
    account like a stopped request. Returns the category when blocked.
    R314, `whole` (a digest that keeps the words, which are then shown as subtitles and played as the person's own voice): every slice is checked (up to the stage's four calls: 32,000 characters, about half an hour of
    speech). `seen` is filled with `checked`: True only when ALL the text was read and the model answered every call (a check that fell back on the word screen, or a text that had to be sampled, is not "checked")."""
    text = " ".join(str(s.get("text") or "").strip() for s in segments if s.get("text"))
    if not text.strip():
        if seen is not None:
            seen["checked"] = True
        return None
    calls = H._slices(text) if whole else H._slices(text)[:2]
    sampled = len(text) > H.SAFETY_CHARS * len(calls)
    answered = True
    for piece in calls:
        r = H._check_text(ctx, piece, "digest")
        if r["block"]:
            return str(r["block"])
        answered = answered and r.get("source") != "fallback"
    if seen is not None:
        seen["checked"] = answered and not sampled
    return None


def finish(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The gist (ONE call of the bigger model over the pool lines; none for a short clip), the check of the words, the digest document, the row. The work files of the run are deleted: only `dg/<user>/<id>/digest.json` and the
    posters stay (30 days)."""
    ctx, pr = event, event["probe"]
    jobs.progress(H.table(), ctx["job_id"], ctx["video_id"], "finish")
    cur = jobs.get(H.table(), ctx["job_id"]) or {}
    if cur.get("state") == "ready" and cur.get("digest_key"):   # a redrive after the digest was written: nothing to pay or write
        return {"digest_id": ctx["job_id"], "moments": int(DS.num(cur.get("moments") or 0)), "tokens": int(DS.num(cur.get("tokens") or 0)), "digest_key": cur["digest_key"], "skipped": True}
    js = H._jobstore(ctx)
    facts, ds, tr = H._facts(ctx), H._must(js, "describe"), H._must(js, "transcript")
    led = H._ledger(ctx)
    segs = tr["segments"]
    dur = float(pr["duration_s"])
    light = bool(ds["light"])
    words = js.get("words") if H.keep_words(ctx) else None   # R314: only a digest asked with `words`
    seen: Dict[str, Any] = {}
    blocked = (_text_check(ctx, segs, whole=True, seen=seen) if words is not None else _text_check(ctx, segs)) if segs else None
    if blocked:
        raise DigestBlocked(blocked)
    has_speech = bool(segs)
    header = {"duration_s": dur, "has_audio": bool(pr["has_audio"]), "has_speech": has_speech}
    degraded = bool(ds["degraded"])
    why: Dict[int, str] = {}
    language = (tr.get("language") or "")
    language = (language.split("-")[0].lower() if language else "")
    if light:
        gist = ds["gist"] or ds["kept"][0]["seen"]
    else:
        out = DP.gist_pass(header, ds["pool"], [m["n"] for m in ds["kept"]], led, llm_call=H.llm_call())
        c = _meta_counts(led, "gist")
        _count(ctx, calls=c["calls"], tin=c["tin"], tout=c["tout"])
        degraded = degraded or out["degraded"]
        why, language = out["why"], (out["language"] or language)
        gist = out["gist"] or D.clamp_chars(" ".join(m["seen"] for m in ds["kept"][:3]), D.GIST_CHARS)
    if not has_speech:
        language = ""   # nobody speaks: the contract says "" (the live check showed "en" guessed by the gist call for a trip film with no speech)
    moments = []
    for m in ds["kept"]:
        w = {**m, "seen": m["seen"], "why": why.get(m["n"], ""), "score": m["score"]}
        mm = D.to_moment(m["k"], w, segs, m["poster_key"])
        moments.append(mm)
    row = H.table().get_item(Key={"job_id": ctx["job_id"]}, ConsistentRead=True).get("Item") or {}
    src = DS.num(row.get("source") or {})
    ident = {"kind": src.get("kind") or ("library" if H.lvlib.is_library_key(ctx["key"]) else "upload"), "ref": src.get("ref") or ""}
    cost = D.cost_record(row)
    speech = {"chunks": tr.get("chunks"), "chunks_without_speech": tr.get("chunks_without_speech", 0), "gate": tr.get("gate") or []} if tr.get("chunks") is not None else None
    doc = D.build(ctx["job_id"], ctx["user_id"], ident, {"duration_s": dur, "has_audio": pr["has_audio"], "width": facts.get("width"), "height": facts.get("height")}, gist=gist, language=language, has_speech=has_speech, moments=moments,
                  light=light, degraded=degraded, cost=cost, speech=speech, speech_s=D.speech_fraction(segs, 0.0, dur) * dur, face=ds.get("face"))
    errs = D.validate(doc)
    if errs:
        raise RuntimeError("digest failed its own schema: " + ", ".join(errs[:5]))
    key = D.prefix(ctx["user_id"], ctx["job_id"]) + "digest.json"
    H.s3c().put_object(Bucket=H.bucket(), Key=key, Body=D.to_json(doc).encode("utf-8"), ContentType="application/json")
    if words is not None:   # R314: the spoken words, kept beside the digest for the same 30 days and under the same prefix (a purge and account deletion remove them with it); written only after the text check passed
        wkey = D.words_key(ctx["user_id"], ctx["job_id"])
        wdoc = D.words_doc(ctx["job_id"], words.get("words") or [], language=str(tr.get("language") or ""), duration_s=dur, complete=bool(words.get("complete")), text_checked=bool(seen.get("checked", not segs)))
        H.s3c().put_object(Bucket=H.bucket(), Key=wkey, Body=json.dumps(wdoc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), ContentType="application/json")
        jobs.set_job(H.table(), ctx["job_id"], words_key=wkey)
    row = H.table().get_item(Key={"job_id": ctx["job_id"]}, ConsistentRead=True).get("Item") or row
    DS.finish_ready(H.table(), ctx["job_id"], digest_key=key, moments=len(doc["moments"]), tokens=doc["header"]["tokens"], cost=D.cost_record(row), light=light, degraded=degraded, has_speech=has_speech, language=language,
                    duration_s=dur, poster_prefix=D.prefix(ctx["user_id"], ctx["job_id"]) + "poster/")
    _end(ctx, "ready")
    for sub in ("c/", "w/"):   # the run's work files (chunk results, scenes, transcript): not needed once the digest exists
        try:
            s3store.delete_prefix(H.s3c(), H.bucket(), f"dg/{ctx['user_id']}/{ctx['job_id']}/{sub}")
        except Exception:   # noqa: BLE001 - the 30-day rule of the prefix removes them anyway
            logger.exception("DIGEST_WORK_CLEANUP_FAILED")
    return {"digest_id": ctx["job_id"], "moments": len(doc["moments"]), "tokens": doc["header"]["tokens"], "digest_key": key}


# ------------------------------------------------------------------------------------------------ end of a digest (success or failure): the slot, the day's money, the metric
def _end(ctx: Dict[str, Any], outcome: str) -> None:
    t = H.table()
    row = jobs.get(t, ctx["job_id"]) or {}
    try:
        if row.get("reserved_micros") is not None and row.get("rday") and not row.get("budget_settled"):
            t.update_item(Key={"job_id": ctx["job_id"]}, UpdateExpression="SET budget_settled = :t", ConditionExpression="attribute_not_exists(budget_settled)", ExpressionAttributeValues={":t": True})
            DS.settle_budget(t, str(row.get("owner") or ctx.get("user_id")), str(row["rday"]), float(row["reserved_micros"]) / 1e6, float(row.get("committed_micros") or 0) / 1e6)
    except Exception as e:   # noqa: BLE001 - already settled by a parallel end, or a counter that cannot be written: logged, the slot is still given back
        if getattr(e, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            logger.exception("DIGEST_BUDGET_SETTLE_FAILED")
    DS.give_slot(t, ctx["job_id"])
    emit_metrics(row, outcome)


def emit_metrics(row: Dict[str, Any], outcome: str) -> None:
    """CloudWatch Embedded Metric Format on stdout: the digest's cost in USD and its length, by outcome. Namespace VideoMK/VideoDigest."""
    import os
    cost = float(row.get("committed_micros", 0) or 0) / 1e6
    doc = {"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": "VideoMK/VideoDigest", "Dimensions": [["Stage"], ["Stage", "Outcome"]],
                                                                               "Metrics": [{"Name": "DigestCostUSD", "Unit": "None"}, {"Name": "SourceMinutes", "Unit": "None"}, {"Name": "Digests", "Unit": "Count"}]}]},
           "Stage": os.environ.get("LV_STAGE", "qa"), "Outcome": outcome, "DigestCostUSD": round(cost, 6), "SourceMinutes": round(float(row.get("duration_s", 0) or 0) / 60.0, 2), "Digests": 1, "digest_id": row.get("job_id"),
           "light": bool(row.get("light")), "usd_transcribe": float(row.get("usd_transcribe_micros", 0) or 0) / 1e6, "usd_bedrock": float(row.get("usd_bedrock_micros", 0) or 0) / 1e6, "usd_compute": float(row.get("usd_compute_micros", 0) or 0) / 1e6}
    print(json.dumps(doc))


def fail(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Catch target of the state machine: the failure is written on the row (a refusal as `refused`, anything else as `failed` with its code), the slot and the day's reservation are given back. Safe to run twice."""
    ctx, err = event, event.get("error") or {}
    code = failure_kinds.clean_code(err.get("Error"))
    logger.error("DIGEST_FAILED digest=%s code=%s cause=%s", ctx.get("job_id"), code, str(err.get("Cause"))[:300])
    refused = code in REFUSED_CODES
    cause = str(err.get("Cause") or "")
    reason = ""
    if refused:
        try:   # the cause is the JSON of the exception: errorMessage is the policy code (or the blocked category), never the person's content
            reason = str(json.loads(cause).get("errorMessage") or "")[:120]
        except (ValueError, AttributeError):
            reason = ""
    DS.finish_failed(H.table(), ctx["job_id"], code, refused=refused, reason=reason)
    _end(ctx, "refused" if refused else "failed")
    return {"digest_id": ctx["job_id"], "failed": True, "code": code, "refused": refused}


def light(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """`{"op": "merge" | "finish" | "fail", "event": <the state>}`: the steps that are plain S3, table and small-model work, in ONE function."""
    ops = {"merge": merge, "finish": finish, "fail": fail}
    op = str((event or {}).get("op") or "")
    if op not in ops:
        raise ValueError(f"unknown op {op!r}")
    return ops[op](event["event"], context)


# ------------------------------------------------------------------------------------------------ the starter (SQS) and the sweeper
def _sfn() -> Any:
    return H.sfn_c()


def execution_input(row: Dict[str, Any]) -> Dict[str, Any]:
    return {"job_id": row["job_id"], "user_id": row["owner"], "video_id": "v1", "key": row["key"], "credits": 0, "credit_mode": "off", "cap_usd": float(DS.num(row.get("cap_usd") or 0)), "prompt": "", "target_s": 0, "language": "",
            "app_language": "", "mixed_languages": False, "render": False, "locale": "en", "digest": True, "speech_gate": row.get("words") is not True,   # R314: a digest that keeps the words transcribes ALL the sound (no gate: it has missed speech, and the gate saves little on a recording of a person talking)
            **({"keep_words": True} if row.get("words") is True else {})}


def _wait_for_slot(t: Any, did: str) -> bool:
    """A slot for this digest: taken at once, or when one is freed within DIGEST_STARTER_WAIT_S seconds (default 12, polled every 2 s: a short clip takes about 20 s, so waiting here keeps the slots busy instead of idling until the
    message comes back after the queue's visibility timeout). False when none came free: the message goes back."""
    import os
    try:
        wait = float(os.environ.get("DIGEST_STARTER_WAIT_S", "12"))
    except ValueError:
        wait = 12.0
    waited = 0.0
    while True:
        if DS.take_slot(t, did):
            return True
        if waited >= wait:
            return False
        time.sleep(2.0)
        waited += 2.0


def starter(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """SQS consumer: one message = one digest id. Starts the execution when the row is still queued and a global concurrency slot is free; else the message goes back (partial batch failure) and is tried again after the queue's
    visibility timeout. A message for a row that is gone, or no longer queued, is dropped (a redelivery, a cancel). Returns {batchItemFailures}."""
    import os
    t = H.table()
    failures: List[Dict[str, str]] = []
    no_slot = False
    for rec in (event or {}).get("Records") or []:
        mid = rec.get("messageId")
        try:
            did = str(json.loads(rec["body"]).get("digest_id") or "")
        except (ValueError, KeyError, AttributeError):
            continue
        if not D.ID_RE.match(did):
            continue
        if no_slot:   # the first message found every slot taken: the others in this batch wait too, without a table call each
            failures.append({"itemIdentifier": mid})
            continue
        row = jobs.get(t, did)
        if not row or row.get("kind") != "digest" or row.get("state") != "queued":
            continue
        if not _wait_for_slot(t, did):
            no_slot = True
            failures.append({"itemIdentifier": mid})
            continue
        try:
            r = _sfn().start_execution(stateMachineArn=os.environ["DIGEST_STATE_MACHINE_ARN"], name=f"{did}-a{int(DS.num(row.get('attempts') or 1))}", input=json.dumps(execution_input(row)))
            DS.mark_running(t, did, r["executionArn"])
        except Exception as e:   # noqa: BLE001
            if getattr(e, "response", {}).get("Error", {}).get("Code") == "ExecutionAlreadyExists":   # a redelivery of a message whose execution already started
                DS.mark_running(t, did, os.environ["DIGEST_STATE_MACHINE_ARN"].replace(":stateMachine:", ":execution:") + f":{did}-a{int(DS.num(row.get('attempts') or 1))}")
                continue
            DS.give_slot(t, did)
            logger.exception("DIGEST_START_FAILED digest=%s", did)
            failures.append({"itemIdentifier": mid})
    return {"batchItemFailures": failures}


def settle(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Two callers: EventBridge when an execution FAILED, TIMED_OUT or was ABORTED (its name is `<digest id>-a<n>`), and the hourly schedule (the sweeper)."""
    if isinstance(event, dict) and event.get("source") == "aws.events" and event.get("detail-type") == "Scheduled Event":
        return sweep(H.table(), _sfn(), sqs_send=_requeue)
    name = str((event or {}).get("detail", {}).get("name") or (event or {}).get("job_id") or "")
    did = name[:32]
    if not D.ID_RE.match(did):
        return {"settled": False, "reason": "no digest"}
    t = H.table()
    row = jobs.get(t, did)
    if not row or row.get("settled"):
        return {"settled": False, "reason": "nothing open"}
    status = str((event.get("detail") or {}).get("status") or "FAILED")
    DS.finish_failed(t, did, "States." + {"TIMED_OUT": "Timeout", "ABORTED": "Aborted"}.get(status, "TaskFailed"))
    _end({"job_id": did, "user_id": row.get("owner")}, "failed")
    return {"settled": True, "digest_id": did}


def _requeue(did: str) -> None:
    import os
    import boto3
    boto3.client("sqs").send_message(QueueUrl=os.environ["DIGEST_QUEUE_URL"], MessageBody=json.dumps({"digest_id": did}))


def sweep(t: Any, sfn: Any, sqs_send: Any = None, now: Optional[float] = None, queued_after_s: float = 900.0, running_after_s: float = 4 * 3600.0) -> Dict[str, Any]:
    """Hourly: (1) a digest still `queued` after 15 minutes whose message may have been lost (the API died between the row and the queue) gets its message again; (2) a digest `running` for 4 hours with no running execution is
    failed and its slot and reservation are given back; (3) the slot counter is made equal to the rows that hold a slot (a crash between the two writes of take_slot cannot leak a slot for ever). -> {requeued, failed, active}."""
    from boto3.dynamodb.conditions import Attr
    n = time.time() if now is None else now
    items: List[Dict[str, Any]] = []
    kw: Dict[str, Any] = {"FilterExpression": Attr("kind").eq("digest")}
    while True:
        r = t.scan(**kw)
        items += r.get("Items", [])
        if "LastEvaluatedKey" not in r:
            break
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]
    requeued, failed, held = [], [], 0
    for row in items:
        did, st = row["job_id"], row.get("state")
        if row.get("slot"):
            held += 1
        started = str(row.get("last_start_at") or "")
        if st == "queued" and started < DS.now_iso(n - queued_after_s) and sqs_send:
            sqs_send(did)
            requeued.append(did)
        elif st == "running" and started < DS.now_iso(n - running_after_s):
            arn = row.get("execution_arn")
            live = False
            if arn:
                try:
                    live = sfn.describe_execution(executionArn=arn).get("status") == "RUNNING"
                except Exception as e:   # noqa: BLE001
                    live = getattr(e, "response", {}).get("Error", {}).get("Code") != "ExecutionDoesNotExist"
            if not live:
                DS.finish_failed(t, did, "States.Timeout")
                _end({"job_id": did, "user_id": row.get("owner")}, "failed")
                failed.append(did)
                held = held - (1 if row.get("slot") else 0)
    t.update_item(Key={"job_id": DS.SLOT_ROW}, UpdateExpression="SET n = :n", ExpressionAttributeValues={":n": max(0, held)})
    return {"requeued": requeued, "failed": failed, "active": held}
