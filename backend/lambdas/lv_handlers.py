"""The stage functions of the long-video state machine (backend/lv_stack.py), thin handlers over the `lv` library. One module, several entry points (the CDK function `handler` is `lv_handlers.<name>`).

Every stage reads what it needs from S3 by key, writes its result by key and SKIPS when its result key already exists (the chunk keys of lv/chunks.py), so a Step Functions redrive or a Lambda retry never pays twice.
Paid steps (a Transcribe job, a model call) go through `RowLedger.guard` first: the job's hard cost cap, enforced on the job row (lv/jobs.py). No retry loop on a paid call: Step Functions Retry applies only to transient
Lambda/SDK errors.

Event (every stage gets the video's context, plus its own item):
  job_id, user_id, video_id, key (the original: `orig/<user>/...` in the work bucket, or `v/<user>/...` of a My media video in the media bucket, R237), credits (of this video), cap_usd, prompt, target_s, language, app_language, mixed_languages, render, locale
  probe -> {duration_s, has_audio, fingerprint, method, chunks, windows, width, height, range_start_s, range_end_s, trim, ...}; chunk stages add `chunk`, `fingerprint`, `method`; timeline adds `window`; render_segment adds `item`, `fps`.
R227, TRIM: a video may carry `trim {start_s, end_s}` (any length, source seconds). It lives on the job row (videos[i].trim, written by the API at start and kept by a resume); `probe` reads it from there and stores it in facts.json, and every
later stage reads the range from the facts (`lv.trim.span_of_facts`). All times stay in source seconds: chunk and window plans start at start_s and end at end_s, only that range is transcribed and scanned, the cut list lies inside it.
S3 layout: lv/s3store.py. Environment: LV_BUCKET, LV_LIBRARY_BUCKET (R237: the media bucket, read-only, `v/` originals of the person's own library videos), LV_JOBS_TABLE, LV_STAGE, LAUNCHER_FUNCTION, LV_CREDITS, LV_THREADS, PLAN_MODEL_ID.
"""
import json
import logging
import os
import shutil
import tempfile
import time
from typing import Any, Dict, List, Optional

from common import failure_kinds, lv_plan
from lv import stt_vocab, chunks as lvchunks, cutlist, entries as lventries, frames, jobs, library_source as lvlib, media, passes, pricing, s3store, scenes as lvscenes, settle as lvsettle, speech_gate, stt as lvstt, stt_chunks, trim as lvtrim
from lv.jobs import CostHardCapExceeded, RowLedger

logger = logging.getLogger()
logger.setLevel(logging.INFO)

SOURCE_URL_SECONDS = 3 * 3600
MAX_RENDER_SEGMENTS = 400
SCHEMA_RESULT = "vmk.longvideo.result.v1"
_clients: Dict[str, Any] = {}


# ------------------------------------------------------------------------------------------------ errors (the class name is the failure code Step Functions records)
class LvSourceMissing(Exception):
    pass


class LvLibrarySourceMissing(LvSourceMissing):
    """R237: the My media video this job reads in place is gone (the person deleted it meanwhile), or the key is not one of their own library originals. Terminal: all credits back; the text says to choose another video."""


class LvUnreadable(Exception):
    pass


class LvPlanLimit(Exception):
    pass


class LvEmptySelection(RuntimeError):
    pass


class LvMissingResult(RuntimeError):
    pass


class LvBlocked(Exception):
    """The request, or the words of the parts chosen for the summary, were stopped by the safety check (the SAME check the normal create flow uses: common/intake.py, scope "safety"). A terminal failure: all credits back."""


# ------------------------------------------------------------------------------------------------ plumbing
def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def bucket() -> str:
    return _env("LV_BUCKET")


def s3c() -> Any:
    if "s3" not in _clients:
        import boto3
        _clients["s3"] = boto3.client("s3")
    return _clients["s3"]


def transcribe_c() -> Any:
    if "transcribe" not in _clients:
        import boto3
        _clients["transcribe"] = boto3.client("transcribe")
    return _clients["transcribe"]


def table() -> Any:
    if "table" not in _clients:
        _clients["table"] = jobs.table()
    return _clients["table"]


def threads() -> int:
    return int(_env("LV_THREADS", "3"))


def llm_call() -> Any:
    return _clients.get("llm")      # None: passes.default_llm (Bedrock). Tests put a recorded-output function here.


def src_bucket(ctx: Dict[str, Any]) -> str:
    """The bucket the original lies in (R237). `orig/...` is the work bucket; `v/...` is a My media video, read IN PLACE from the media bucket (read-only role rights, nothing copied). The key tells which one; a `v/` key is
    accepted only when it is this person's own library original (`v/<user_id>/...`), checked here in EVERY stage that reads the source and never trusted from the execution input."""
    key = ctx["key"]
    if not lvlib.is_library_key(key):
        if ctx.get("digest"):   # R247, the digest stack: originals are the person's own lv uploads (`orig/<user>/<id>` of the lv upload bucket, read only), checked here in every stage like a library key
            if not lvlib.own_original(str(ctx.get("user_id") or ""), key):
                raise LvSourceMissing("the key is not one of this person's own uploads")
            return _env("LV_ORIGINALS_BUCKET") or bucket()
        return bucket()
    if not lvlib.key_ok(str(ctx.get("user_id") or ""), key):
        raise LvLibrarySourceMissing("the key is not one of this person's own library originals")
    return _env("LV_LIBRARY_BUCKET") or _missing_library_bucket()


def _missing_library_bucket() -> str:
    raise LvLibrarySourceMissing("this stack has no library bucket configured")


def source(ctx: Dict[str, Any]) -> str:
    """Where ffmpeg reads the original: a signed https URL of the object (ranged reads, nothing is downloaded). Tests replace this with a local path."""
    opener = _clients.get("source")
    if opener:
        return opener(ctx)
    return s3store.presign_get(s3c(), src_bucket(ctx), ctx["key"], SOURCE_URL_SECONDS)


def _store(ctx: Dict[str, Any], fingerprint: Optional[str] = None) -> s3store.S3Store:
    """Chunk results of ONE FILE of one person: shared by every job on the same file. R247, the digest stack: under the digest's own prefix `dg/<user>/<digest>/c/`, so every file of a digest is under the person's prefix."""
    if ctx.get("digest"):
        return s3store.S3Store(bucket(), f"dg/{ctx['user_id']}/{ctx['job_id']}/c/{fingerprint}/", s3c())
    return s3store.S3Store(bucket(), f"work/{ctx['user_id']}/{fingerprint}/", s3c())


def _jobstore(ctx: Dict[str, Any]) -> s3store.S3Store:
    """What depends on the job (timeline, selection, cut list). R247, the digest stack: `dg/<user>/<digest>/w/<video>/`."""
    if ctx.get("digest"):
        return s3store.S3Store(bucket(), f"dg/{ctx['user_id']}/{ctx['job_id']}/w/{ctx['video_id']}/", s3c())
    return s3store.S3Store(bucket(), f"work/{ctx['job_id']}/{ctx['video_id']}/", s3c())


def _ledger(ctx: Dict[str, Any]) -> RowLedger:
    return RowLedger(table(), ctx["job_id"], float(ctx["cap_usd"]))


def _tmp(prefix: str = "lv") -> str:
    return tempfile.mkdtemp(prefix=prefix + "-")


def _facts(ctx: Dict[str, Any]) -> Dict[str, Any]:
    f = _jobstore(ctx).get("facts")
    if f is None:
        raise LvMissingResult("facts.json is missing")
    return f


def _must(store: s3store.S3Store, key: str) -> Any:
    v = store.get(key)
    if v is None:
        raise LvMissingResult(f"missing result {store.prefix}{key}.json")
    return v


def _scene_params(method: str) -> Dict[str, Any]:
    return {"method": method, "fps": lvscenes.ANALYSIS_FPS, "min_scene": lvscenes.MIN_SCENE_S}


def _row_trim(ctx: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The video's trim: the event's own (tests, a direct run), else the one the API stored on the job row (the state machine does not carry it). None = the whole video."""
    t = ctx.get("trim")
    if not (isinstance(t, dict) and t):
        t = None
        for v in (jobs.get(table(), ctx["job_id"]) or {}).get("videos") or []:
            if v.get("video_id") == ctx["video_id"]:
                t = v.get("trim")
    if not isinstance(t, dict) or not t:
        return None
    return {"start_s": float(t["start_s"]), "end_s": float(t["end_s"])}


def keep_words(ctx: Dict[str, Any]) -> bool:
    """R314: does this run keep the spoken words (a digest asked with `words`: `words.json` beside the digest)? The event's own `keep_words` when it carries it (the stages that get the whole execution input, tests);
    else, for a digest, the flag on its row (the chunk stages get a fixed selection of the input from the state machine, which is not changed for this: like the trim, the row is the source). Never for a long-video job."""
    if "keep_words" in ctx:
        return ctx.get("keep_words") is True
    if not ctx.get("digest"):
        return False
    return (jobs.get(table(), ctx["job_id"]) or {}).get("words") is True


def _plan(ctx: Dict[str, Any]) -> Dict[str, Any]:
    return lvstt.language_plan(ctx.get("language") or None, ctx.get("app_language") or None, None, bool(ctx.get("mixed_languages")))


# ------------------------------------------------------------------------------------------------ probe
def probe(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Facts of the original and the chunk plan. Raises LvSourceMissing (no such object), LvUnreadable (not a video, no picture), LvPlanLimit (longer than what was charged)."""
    ctx = event
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "probe")
    sb = src_bucket(ctx)
    library = lvlib.is_library_key(ctx["key"])
    foreign = sb != bucket()   # R247: the media bucket, or the lv upload bucket read by the digest stack: this role has no list right there, so a missing object answers 403
    try:
        head = s3c().head_object(Bucket=sb, Key=ctx["key"])
    except Exception as e:   # noqa: BLE001
        code = getattr(e, "response", {}).get("Error", {}).get("Code")
        if code in ("404", "NoSuchKey", "NotFound") or (foreign and code in ("403", "AccessDenied", "Forbidden")):   # the media bucket gives this role no list right: a deleted object answers 403, not 404
            raise (LvLibrarySourceMissing("the library video is not there any more") if library else LvSourceMissing("the original is not there")) from e
        raise
    size = int(head["ContentLength"])
    fp = s3store.fingerprint(sb, ctx["key"], head.get("ETag", ""), size)
    try:
        facts = media.probe(source(ctx), size_bytes=size)
    except ValueError as e:
        raise LvUnreadable(str(e)[:200]) from e
    if not facts.get("has_video") or float(facts.get("duration_s") or 0) < lv_plan.MIN_SOURCE_SECONDS:
        raise LvUnreadable("no picture or shorter than one second")
    src_dur = float(facts["duration_s"])
    try:   # R227: the trim, checked again against the real length of the file (the API checked it at start)
        trim = lvtrim.parse(_row_trim(ctx), src_dur)
    except lvtrim.BadTrim as e:
        raise LvUnreadable(f"bad trim: {e}") from e
    t0, t1 = lvtrim.span(src_dur, trim)
    dur = t1 - t0   # what is processed and paid for: the trimmed length (the whole file without a trim)
    minutes = dur / 60.0
    if pricing.credits_for(minutes) > int(ctx.get("credits") or 0) and ctx.get("credit_mode") != "off":
        raise LvPlanLimit(f"{minutes:.1f} minutes is more than was charged")
    method = lvscenes.choose_method(facts, dur)
    facts = {**facts, "fingerprint": fp, "method": method, **({"trim": trim} if trim else {}), "range_start_s": round(t0, 3), "range_end_s": round(t1, 3)}
    _jobstore(ctx).put("facts", facts)
    plan = lvchunks.plan_chunks(dur, start=t0)
    wins = media.window_plan(dur, start=t0)
    return {"duration_s": src_dur, "range_start_s": round(t0, 3), "range_end_s": round(t1, 3), "trim": trim, "has_audio": bool(facts["has_audio"]), "fingerprint": fp, "method": method, "chunks": plan,
            "windows": [{"index": i, "t0": a, "t1": b} for i, (a, b) in enumerate(wins)], "width": facts.get("width"), "height": facts.get("height"), "codec": facts.get("codec")}


# ------------------------------------------------------------------------------------------------ one chunk: scene pass
def scenes(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    ctx, c = event, event["chunk"]
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "chunks")
    store = _store(ctx, ctx["fingerprint"])
    key = lvchunks.chunk_key(ctx["fingerprint"], "scenes", c, _scene_params(ctx["method"]))
    if store.has(key):
        return {"index": c["index"], "skipped": True}
    t0 = time.time()
    led = _ledger(ctx)
    with led.timed("scenes"):
        src = source(ctx)
        r = lvscenes.detect_chunk_fast(src, c["start"], c["end"], threads=threads()) if ctx["method"] == "fast" else lvscenes.detect_chunk_full(src, c["start"], c["end"], threads=threads())
        res = lvscenes._jsonable(r)
    store.put(key, res)
    return {"index": c["index"], "skipped": False, "method": res.get("method"), "cuts": len(res["cuts"]), "wall_s": round(time.time() - t0, 1)}


# ------------------------------------------------------------------------------------------------ one chunk: speech to text (start, then Step Functions polls, then parse)
def stt_start(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    ctx, c = event, event["chunk"]
    store = _store(ctx, ctx["fingerprint"])
    plan = _plan(ctx)
    key = lvchunks.chunk_key(ctx["fingerprint"], "stt", c, stt_chunks.stt_params(plan, True))
    got = store.get(key)
    if got is not None and not got.get("degraded"):
        return {"done": True, "chunk_key": key}
    dur = float(c["end"]) - float(c["start"])
    name = "lv-" + ("" if (os.environ.get("LV_STAGE") or "qa") == "qa" else os.environ["LV_STAGE"] + "-") + key[:32]   # R265: Transcribe job names are one namespace per account and region; two stages (qa, prod) share the QA account, and the same video has the same key in both
    tc = transcribe_c()
    out_key = f"lv-scratch/{ctx['job_id']}/{name}/out.json"
    in_key = f"lv-scratch/{ctx['job_id']}/{name}/in.flac"
    existing = None
    try:
        existing = tc.get_transcription_job(TranscriptionJobName=name)["TranscriptionJob"]
    except Exception as e:   # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") != "BadRequestException":   # BadRequestException = no such job
            raise
    est = lvstt.estimate_cost(dur)
    if existing is not None and existing.get("TranscriptionJobStatus") in ("IN_PROGRESS", "COMPLETED", "QUEUED"):   # a redrive found the job of the first run: no second job, no second charge
        return {"done": False, "job_name": name, "out_key": out_key, "est_usd": est, "chunk_key": key, "resumed": True}
    if existing is not None:   # failed earlier: the name is free again
        try:
            tc.delete_transcription_job(TranscriptionJobName=name)
        except Exception:   # noqa: BLE001
            pass
    led = _ledger(ctx)
    led.guard("transcribe", est)
    work = _tmp("stt")
    try:
        path = os.path.join(work, "in.flac")
        if dur < 1.0 or not media.extract_audio(source(ctx), path, start=float(c["start"]), duration=dur):
            led.release("transcribe")
            store.put(key, {"segments": [], "language": None, "billed_seconds": 0.0, "cost_usd": 0.0, "no_audio": True})
            return {"done": True, "chunk_key": key, "no_audio": True}
        if ctx.get("speech_gate"):   # R247, the digest: no Transcribe job (72 % of the cost of a long run) for audio with no speech in it: trips, drones, concerts, wind. The numbers are kept with the chunk result.
            gate = (_clients.get("speech_gate") or speech_gate.detect)(path)
            if not gate.get("speech"):
                led.release("transcribe")
                store.put(key, {"segments": [], "language": None, "billed_seconds": 0.0, "cost_usd": 0.0, "no_speech": True, "gate": gate})
                return {"done": True, "chunk_key": key, "no_speech": True}
            store.put(key + "-gate", gate)   # the numbers behind a YES are kept too (the digest header shows them: a wrong YES is a Transcribe job paid for nothing, a wrong NO lost words)
        s3c().upload_file(path, bucket(), in_key)
    except Exception:
        led.release("transcribe")
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    args: Dict[str, Any] = {"TranscriptionJobName": name, "Media": {"MediaFileUri": f"s3://{bucket()}/{in_key}"}, "MediaFormat": "flac", "OutputBucketName": bucket(), "OutputKey": out_key,
                            "Settings": {"ShowSpeakerLabels": True, "MaxSpeakerLabels": lvstt.MAX_SPEAKERS}, **lvstt.language_args(plan)}
    try:
        if stt_vocab.with_vocabulary(args, tc):   # R370: the static vocabulary of a fixed language, only when READY (free); a refusal over it retries without it
            try:
                tc.start_transcription_job(**args)
            except Exception:   # noqa: BLE001
                logger.warning("STT_VOCAB_REFUSED job=%s: started without the vocabulary", name)
                tc.start_transcription_job(**stt_vocab.without_vocabulary(args))
        else:
            tc.start_transcription_job(**args)
    except Exception:
        led.release("transcribe")
        raise
    return {"done": False, "job_name": name, "out_key": out_key, "est_usd": est, "chunk_key": key, "mode": plan["mode"]}


def stt_parse(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    ctx, c = event, event["chunk"]
    st = event["stt"]
    store = _store(ctx, ctx["fingerprint"])
    job = (event.get("poll") or {}).get("TranscriptionJob") or {}
    status = job.get("TranscriptionJobStatus")
    led = _ledger(ctx)
    led.adopt("transcribe", float(st["est_usd"]))
    dur = float(c["end"]) - float(c["start"])
    name = st["job_name"]
    try:
        if status == "COMPLETED":
            doc = json.loads(s3c().get_object(Bucket=bucket(), Key=st["out_key"])["Body"].read().decode("utf-8"))
            parsed = lvstt.parse_transcribe(doc, word_list=keep_words(ctx))   # R314: the words themselves only for a digest asked to keep them
            res = stt_chunks.chunk_result(c, {**parsed, "billed_seconds": lvstt.billed_seconds(dur), "cost_usd": lvstt.estimate_cost(dur)})
            store.put(st["chunk_key"], res)
            led.add_transcribe("transcribe", res["billed_seconds"], res["cost_usd"], language=res.get("language"), words=res.get("words"), chunk=c["index"])
            return {"index": c["index"], "segments": len(res["segments"]), "language": res.get("language"), "degraded": False}
        # a failed job is not billed: no cost, the chunk is marked degraded (the video goes on from the pictures there) and the booked estimate is given back
        led.release("transcribe")
        store.put(st["chunk_key"], {"segments": [], "language": None, "billed_seconds": 0.0, "cost_usd": 0.0, "degraded": True, "error": str(job.get("FailureReason") or status)[:200]})
        return {"index": c["index"], "segments": 0, "language": None, "degraded": True}
    finally:
        try:
            s3store.delete_prefix(s3c(), bucket(), f"lv-scratch/{ctx['job_id']}/{name}/")
        except Exception:   # noqa: BLE001 - the bucket lifecycle sweeps the scratch prefix after a day
            pass
        try:
            transcribe_c().delete_transcription_job(TranscriptionJobName=name)
        except Exception:   # noqa: BLE001
            pass


# ------------------------------------------------------------------------------------------------ light stages: merge, reduce, result, failure
def merge(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Scenes (deterministic merge across chunk joins) and the transcript of the whole video, from the per-chunk results."""
    ctx, pr = event, event["probe"]
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "merge")
    chunks = pr["chunks"]
    store, js = _store(ctx, pr["fingerprint"]), _jobstore(ctx)
    sres = [_must(store, lvchunks.chunk_key(pr["fingerprint"], "scenes", c, _scene_params(pr["method"]))) for c in chunks]
    r0, r1 = float(pr.get("range_start_s") or 0.0), float(pr.get("range_end_s") or pr["duration_s"])   # R227: the range that is processed (an execution that began before trims existed has no range fields: the whole file)
    cuts = lvscenes.merge_chunk_cuts(chunks, sres, r1, r0)
    sc = {"scenes": lvscenes.scenes_from_cuts(cuts, r1, r0), "cuts": [{"t": round(x[0], 3), "score": round(x[1], 4), "kind": x[2]} for x in cuts],
          "fallback_chunks": [[c["start"], c["end"]] for c, r in zip(chunks, sres) if r.get("fallback")], "method": pr["method"]}
    js.put("scenes", sc)
    tr: Dict[str, Any] = {"segments": [], "language": None, "degraded": False}
    if pr["has_audio"]:
        plan = _plan(ctx)
        tres = [_must(store, lvchunks.chunk_key(pr["fingerprint"], "stt", c, stt_chunks.stt_params(plan, True))) for c in chunks]
        tr = stt_chunks.assemble(chunks, tres)
        tr["degraded"] = any(r.get("degraded") for r in tres)
        tr["degraded_chunks"] = [c["index"] for c, r in zip(chunks, tres) if r.get("degraded")]
        tr["language_plan"] = plan["mode"]
    js.put("transcript", tr)
    if tr["degraded"]:
        jobs.set_video(table(), ctx["job_id"], ctx["video_id"], degraded=True)
    return {"scenes": len(sc["scenes"]), "cuts": len(sc["cuts"]), "segments": len(tr["segments"]), "language": tr.get("language"), "degraded": bool(tr["degraded"])}


def timeline(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """ONE model call for one 30-minute window: the mosaics of its frames, the transcript and the scene cuts. Skipped when the window's result exists."""
    ctx, w = event, event["window"]
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "timeline")
    js = _jobstore(ctx)
    key = f"timeline_w{w['index']}"
    if js.has(key):
        return {"window": w["index"], "skipped": True}
    facts, sc, tr = _facts(ctx), _must(js, "scenes"), _must(js, "transcript")
    led = _ledger(ctx)
    r0, r1 = lvtrim.span_of_facts(facts)
    with led.timed("mosaics"):
        pk = frames.sample_and_pack(source(ctx), sc["scenes"], r1 - r0, span=(float(w["t0"]), float(w["t1"])), info=facts, threads=threads())   # the budget follows the range's length; scenes and times are source time
    moz = pk["mosaics"]
    for m in moz:   # kept 7 days next to the other work files: the evidence of what the model was shown
        s3c().put_object(Bucket=bucket(), Key=f"work/{ctx['job_id']}/{ctx['video_id']}/mosaics/w{w['index']}_m{m['index']}.jpg", Body=m["jpeg"], ContentType="image/jpeg")
    tl = passes.timeline_pass((float(w["t0"]), float(w["t1"])), tr["segments"], sc["scenes"], moz, led, wish=ctx.get("prompt") or "", llm_call=llm_call())
    tl["frames"] = {"kept": len(pk["samples"]), "dropped": pk["dropped"], "mosaics": len(moz)}
    js.put(key, tl)
    return {"window": w["index"], "skipped": False, "entries": len(tl["entries"]), "cost_usd": tl["meta"].get("cost_usd")}


def reduce_timeline(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The windows as ONE timeline: later windows start where the earlier end, long entries are split at sentence ends, scene cuts or pauses (deterministic, no model)."""
    ctx, pr = event, event["probe"]
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "reduce")
    js = _jobstore(ctx)
    parts = [_must(js, f"timeline_w{w['index']}") for w in pr["windows"]]
    sc, tr = _must(js, "scenes"), _must(js, "transcript")
    model_entries = passes.merge_windows(parts)
    ents = lventries.split_long_entries(model_entries, tr["segments"], [c["t"] for c in sc["cuts"]], max_s=lventries.MAX_ENTRY_S)
    tl = {"schema": "vmk.timeline.slice2", "model_entries": len(model_entries), "max_entry_s": lventries.MAX_ENTRY_S, "duration_s": pr["duration_s"], "language": (parts[0]["language"] if parts else ""),
          "degraded": bool(tr.get("degraded")), "entries": ents, **({"range": {"start_s": pr["range_start_s"], "end_s": pr["range_end_s"]}} if pr.get("trim") else {})}
    js.put("timeline", tl)
    return {"entries": len(ents), "model_entries": len(model_entries), "language": tl["language"]}


def select(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """ONE model call for the selection, the deterministic validators, the cut list; the per-segment items of the render Map."""
    ctx = event
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "select")
    js = _jobstore(ctx)
    facts, tl, sc, tr = _facts(ctx), _must(js, "timeline"), _must(js, "scenes"), _must(js, "transcript")
    r0, r1 = lvtrim.span_of_facts(facts)   # R227: the range that may be used (the whole file without a trim); all times are source seconds
    led = _ledger(ctx)
    raw = js.get("selection_raw")
    if raw is None:
        target = ctx.get("target_s")
        raw = passes.selection_pass(tl["entries"], r1 - r0, led, prompt=ctx.get("prompt") or "", target_s=float(target) if target else None, llm_call=llm_call(), segments=tr["segments"], scenes=sc["scenes"],
                                    span=(r0, r1) if facts.get("trim") else None)
        js.put("selection_raw", raw)
    with led.timed("validate"):
        val = cutlist.validate_selection(raw["segments"], r1, raw["target_s"], cuts=[c["t"] for c in sc["cuts"]], speech=tr["segments"], mode=raw["mode"], pauses=tr.get("pauses") or [], start_s=r0)
        val["segments"] = lvtrim.clamp_segments(val["segments"], r0, r1)
        cl = lvtrim.clamp_segments(cutlist.build_cut_list(val["segments"], r1, start_s=r0), r0, r1, keys=("src_start", "src_end"))
    if not cl:
        raise LvEmptySelection("the selection kept no segment")
    fps = cutlist.render_fps(facts)
    q = cutlist.quantize_cut_list(cl, fps)
    selection = {"schema": "vmk.selection.slice1", "mode": raw["mode"], "prompt": raw["prompt"], "target_s": raw["target_s"], "segments": val["segments"], "total_s": val["total_s"],
                 "notes": val["notes"] + ([raw["notes"]] if raw.get("notes") else [])}
    js.put("selection", selection)
    js.put("cut_list", {"fps": fps, "segments": q})
    items = [{"i": i, "src_start": s["src_start"], "frames": s["frames"]} for i, s in enumerate(q)][:MAX_RENDER_SEGMENTS]
    return {"segments": len(val["segments"]), "total_s": val["total_s"], "target_s": raw["target_s"], "fps": fps, "render_items": items, "expected_out_s": round(q[-1]["out_end"], 3)}


# ------------------------------------------------------------------------------------------------ render (a Map of per-segment runs, then the join)
def render_segment(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    ctx, item = event, event["item"]
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "render")
    key = f"render/{ctx['job_id']}/{ctx['video_id']}/seg/{int(item['i']):04d}.mp4"
    try:
        s3c().head_object(Bucket=bucket(), Key=key)
        return {"i": item["i"], "skipped": True}
    except Exception as e:   # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") not in ("404", "NoSuchKey", "NotFound"):
            raise
    facts = _facts(ctx)
    work = _tmp("seg")
    try:
        out = os.path.join(work, "seg.mp4")
        led = _ledger(ctx)
        with led.timed("render_segment"):
            r = media.run(cutlist.segment_command(source(ctx), {"src_start": item["src_start"], "frames": item["frames"]}, out, facts, float(ctx["fps"]), threads=threads()), timeout=840)
        if r.returncode != 0 or not os.path.exists(out):
            raise RuntimeError(f"segment {item['i']} failed: " + r.stderr.decode("utf-8", "replace")[-300:])
        s3c().upload_file(out, bucket(), key)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"i": item["i"], "skipped": False}


def render_join(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    ctx = event
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "render", pct=93)
    js = _jobstore(ctx)
    facts, cl = _facts(ctx), _must(js, "cut_list")
    q = cl["segments"]
    out_key = f"res/{ctx['job_id']}/{ctx['video_id']}/summary.mp4"
    work = _tmp("join")
    try:
        files = []
        for i in range(len(q)):
            p = os.path.join(work, f"seg{i:04d}.mp4")
            s3c().download_file(bucket(), f"render/{ctx['job_id']}/{ctx['video_id']}/seg/{i:04d}.mp4", p)
            files.append(p)
        out = os.path.join(work, "summary.mp4")
        led = _ledger(ctx)
        with led.timed("render_join"):
            cutlist.join_segments(files, q, source(ctx), out, work, facts)
        chk = cutlist.check_output(out, q[-1]["out_end"])
        s3c().upload_file(out, bucket(), out_key, ExtraArgs={"ContentType": "video/mp4"})
    finally:
        shutil.rmtree(work, ignore_errors=True)
    try:
        s3store.delete_prefix(s3c(), bucket(), f"render/{ctx['job_id']}/{ctx['video_id']}/seg/")
    except Exception:   # noqa: BLE001 - expires after a day anyway
        pass
    return {"output_key": out_key, "duration_s": chk["duration_s"], "expected_s": chk["expected_s"], "ok": chk["ok"], "segments": len(q)}


# ------------------------------------------------------------------------------------------------ result, failure, settle
def write_result(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The result writer: ONE JSON per video (facts, timeline, selection, cut list, transcript summary, outputs, usage) under res/ (30 days), and the video's row set to done (or degraded)."""
    ctx = event
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "result")
    js = _jobstore(ctx)
    facts, tl, sel, tr, cl = _facts(ctx), _must(js, "timeline"), _must(js, "selection"), _must(js, "transcript"), _must(js, "cut_list")
    out = event.get("rendered") or {}
    row = jobs.get(table(), ctx["job_id"]) or {}
    degraded = bool(tr.get("degraded")) or bool((row.get("vids") or {}).get(ctx["video_id"], {}).get("degraded"))
    res = {"schema": SCHEMA_RESULT, "job_id": ctx["job_id"], "video_id": ctx["video_id"], "prompt": ctx.get("prompt") or "", "degraded": degraded,
           "source": {**{k: facts.get(k) for k in ("duration_s", "width", "height", "fps", "codec", "has_audio")}, **({"trim": lvtrim.public(facts["trim"])} if facts.get("trim") else {})}, "language": tl.get("language") or tr.get("language"),
           "timeline": tl, "selection": sel, "cut_list": cl["segments"], "transcript": {"language": tr.get("language"), "segments": len(tr["segments"]), "speakers": tr.get("speakers"), "speakers_scope": tr.get("speakers_scope"),
                                                                                       "degraded_chunks": tr.get("degraded_chunks") or []},
           "outputs": ({"summary_video": {"key": out["output_key"], "duration_s": out.get("duration_s")}} if out.get("output_key") else {}), "created_at": jobs.now_iso()}
    result_key = f"res/{ctx['job_id']}/{ctx['video_id']}/result.json"
    s3c().put_object(Bucket=bucket(), Key=result_key, Body=json.dumps(res, ensure_ascii=False).encode("utf-8"), ContentType="application/json")
    jobs.set_video(table(), ctx["job_id"], ctx["video_id"], _unless=jobs.NOT_CLOSED, stage="done", pct=100, status="degraded" if degraded else "done", result_key=result_key, **({"output_key": out["output_key"]} if out.get("output_key") else {}))
    return {"video_id": ctx["video_id"], "status": "degraded" if degraded else "done", "result_key": result_key}


def fail_video(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Catch target of a video's branch: the failure is recorded on the row (the other videos go on) and settle refunds this video."""
    ctx, err = event, event.get("error") or {}
    code = failure_kinds.clean_code(err.get("Error"))
    logger.error("LV_VIDEO_FAILED job=%s video=%s code=%s cause=%s", ctx.get("job_id"), ctx.get("video_id"), code, str(err.get("Cause"))[:300])
    jobs.set_video(table(), ctx["job_id"], ctx["video_id"], status="failed", failure_code=code, stage="failed", failure_sig=failure_kinds.signature(err))
    return {"video_id": ctx["video_id"], "failed": True, "code": code}


def sfn_c() -> Any:
    if "sfn" not in _clients:
        import boto3
        _clients["sfn"] = boto3.client("stepfunctions")
    return _clients["sfn"]


def settle(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The end of the job (also called by the EventBridge rule when an execution fails, times out or is aborted, and by the hourly schedule: the sweeper). The logic is lv/settle.py (shared with the API's cancel). Safe to run twice."""
    if lvsettle.is_schedule(event):
        return lvsettle.sweep(table(), sfn_c())
    job_id = lvsettle.job_id_of(event or {})
    if not job_id:
        return {"settled": False, "reason": "no job"}
    return lvsettle.run(table(), job_id)



# ------------------------------------------------------------------------------------------------ safety (the normal create flow's check, reused: common/intake.check scope "safety" + the deterministic screen of common/safety.py)
SAFETY_ESTIMATE_USD = 0.01          # booked before each check call (the small model reads at most SAFETY_CHARS: about 2,000 tokens in, a few out)
SAFETY_CHARS = 8000                 # the same cut as the deck gate (plan_handler) and the upload transcript gate
SAFETY_MAX_CALLS = 4                # chosen words beyond 4 x 8,000 characters are sampled evenly (the check never costs more than 4 small-model calls per video)


def _check_text(ctx: Dict[str, Any], text: str, source: str) -> Dict[str, Any]:
    """One safety verdict for one piece of text: {block, source, cost_usd}. The model call goes through the job's cap like every paid step; a model that cannot answer falls back to the deterministic screen (intake.check does that)."""
    ask = _clients.get("safety_check")
    led = _ledger(ctx)
    led.guard("safety", SAFETY_ESTIMATE_USD)
    try:
        if ask:
            chk = ask(text)
            block, src, cost = chk.get("block"), chk.get("source", "model"), float(chk.get("cost_usd") or 0.0)
            soft = bool(chk.get("soft"))
        else:
            from common import intake
            c = intake.check(text, options={}, attempts=2, scope="safety")
            block, src, cost, soft = c.block, c.source, c.cost_usd, c.soft
    except Exception:
        led.release("safety")
        raise
    led.add("safety", "bedrock", cost, kind_of="safety")
    if block and not soft:   # (R509: a soft refusal of the safety judge is refused but never recorded) a real verdict is recorded against the account like a stopped request (3 stops in 24 h pause the account): common/safety.py. Best effort: the refusal stands without the record.
        try:
            from common import safety
            if safety.enabled():
                safety.record_block(ctx["user_id"], str(block), src if src in ("model", "judge") else "fallback", f"lv:{source}:{text[:200]}")
        except Exception:   # noqa: BLE001
            logger.exception("LV_SAFETY_RECORD_FAILED")
    return {"block": block, "source": src, "cost_usd": round(cost, 6)}


def _slices(text: str) -> List[str]:
    parts = [text[i:i + SAFETY_CHARS] for i in range(0, len(text), SAFETY_CHARS)]
    if len(parts) <= SAFETY_MAX_CALLS:
        return parts
    idx = [round(i * (len(parts) - 1) / (SAFETY_MAX_CALLS - 1)) for i in range(SAFETY_MAX_CALLS)]
    return [parts[i] for i in idx]


def chosen_text(selection: Dict[str, Any], transcript: Dict[str, Any]) -> str:
    """The words of the parts chosen for the summary: the transcript segments that overlap a selected segment, in order, once each."""
    segs = transcript.get("segments") or []
    out: List[str] = []
    seen = set()
    for sel in selection.get("segments") or []:
        a, b = float(sel["start_s"]), float(sel["end_s"])
        for i, s in enumerate(segs):
            if i not in seen and float(s["end"]) > a and float(s["start"]) < b:
                seen.add(i)
                out.append(str(s.get("text") or ""))
    return " ".join(x.strip() for x in out if x and x.strip())


def safety(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """`{"op": "prompt" | "transcript", "event": <the state>}`. `prompt`: the person's request text, checked ONCE per job (before any paid step; the result is stored, so the other videos of the job and a resume do not ask again).
    `transcript`: the words of the chosen parts, after the selection and BEFORE the render. A block is the terminal failure LvBlocked (plain message, all credits back by settle). Cost per job: one small-model call for a
    request text (about USD 0.001) plus up to four for the chosen words of a video (about USD 0.001 each); none when there is no request text and no speech."""
    op, ctx = str((event or {}).get("op") or ""), (event or {}).get("event") or {}
    if op == "prompt":
        text = str(ctx.get("prompt") or "").strip()
        if not text:
            return {"checked": False}
        js = s3store.S3Store(bucket(), f"work/{ctx['job_id']}/_job/", s3c())
        res = js.get("safety_prompt")
        if res is None:
            res = _check_text(ctx, text, "prompt")
            js.put("safety_prompt", res)
        if res["block"]:
            raise LvBlocked(f"request blocked: {res['block']}")
        return {"checked": True, "cost_usd": res["cost_usd"]}
    if op == "transcript":
        js = _jobstore(ctx)
        res = js.get("safety_transcript")
        if res is None:
            text = chosen_text(_must(js, "selection"), _must(js, "transcript"))
            block, cost, calls = None, 0.0, 0
            for piece in _slices(text):
                r = _check_text(ctx, piece, "transcript")
                cost, calls = cost + r["cost_usd"], calls + 1
                if r["block"]:
                    block = r["block"]
                    break
            res = {"block": block, "cost_usd": round(cost, 6), "calls": calls, "chars": len(text)}
            js.put("safety_transcript", res)
        if res["block"]:
            raise LvBlocked(f"chosen parts blocked: {res['block']}")
        return {"checked": True, "calls": res["calls"], "cost_usd": res["cost_usd"]}
    raise ValueError(f"unknown safety op {op!r}")


# ------------------------------------------------------------------------------------------------ the light function: one Lambda, several small steps (each a separate entry above)
def light(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """`{"op": "merge" | "reduce_timeline" | "write_result" | "fail_video", "event": <the state>}`: the steps that are plain S3 and table work, in ONE function (fewer resources for the same least-privilege role)."""
    ops = {"merge": merge, "reduce_timeline": reduce_timeline, "write_result": write_result, "fail_video": fail_video}
    op = str((event or {}).get("op") or "")
    if op not in ops:
        raise ValueError(f"unknown op {op!r}")
    return ops[op](event["event"], context)
