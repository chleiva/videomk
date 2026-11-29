"""The stage functions of the long-video state machine (backend/lv_stack.py), thin handlers over the `lv` library. One module, several entry points (the CDK function `handler` is `lv_handlers.<name>`).

Every stage reads what it needs from S3 by key, writes its result by key and SKIPS when its result key already exists (the chunk keys of lv/chunks.py), so a Step Functions redrive or a Lambda retry never pays twice.
Paid steps (a Transcribe job, a model call) go through `RowLedger.guard` first: the job's hard cost cap, enforced on the job row (lv/jobs.py). No retry loop on a paid call: Step Functions Retry applies only to transient
Lambda/SDK errors.

Event (every stage gets the video's context, plus its own item):
  job_id, user_id, video_id, key (the original, in the work bucket), credits (of this video), cap_usd, prompt, target_s, language, app_language, mixed_languages, render, locale
  probe -> {duration_s, has_audio, fingerprint, method, chunks, windows, width, height, ...}; chunk stages add `chunk`, `fingerprint`, `method`; timeline adds `window`; render_segment adds `item`, `fps`.
S3 layout: lv/s3store.py. Environment: LV_BUCKET, LV_JOBS_TABLE, LV_STAGE, LAUNCHER_FUNCTION, LV_CREDITS, LV_THREADS, PLAN_MODEL_ID.
"""
import json
import logging
import os
import shutil
import tempfile
import time
from typing import Any, Dict, List, Optional

from common import failure_kinds
from lv import chunks as lvchunks, credits as lvcredits, cutlist, entries as lventries, frames, jobs, media, passes, pricing, s3store, scenes as lvscenes, stt as lvstt, stt_chunks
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


class LvUnreadable(Exception):
    pass


class LvPlanLimit(Exception):
    pass


class LvEmptySelection(RuntimeError):
    pass


class LvMissingResult(RuntimeError):
    pass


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


def source(ctx: Dict[str, Any]) -> str:
    """Where ffmpeg reads the original: a signed https URL of the object (ranged reads, nothing is downloaded). Tests replace this with a local path."""
    opener = _clients.get("source")
    if opener:
        return opener(ctx)
    return s3store.presign_get(s3c(), bucket(), ctx["key"], SOURCE_URL_SECONDS)


def _store(ctx: Dict[str, Any], fingerprint: Optional[str] = None) -> s3store.S3Store:
    """Chunk results of ONE FILE of one person: shared by every job on the same file."""
    return s3store.S3Store(bucket(), f"work/{ctx['user_id']}/{fingerprint}/", s3c())


def _jobstore(ctx: Dict[str, Any]) -> s3store.S3Store:
    """What depends on the job (timeline, selection, cut list)."""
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


def _plan(ctx: Dict[str, Any]) -> Dict[str, Any]:
    return lvstt.language_plan(ctx.get("language") or None, ctx.get("app_language") or None, None, bool(ctx.get("mixed_languages")))


# ------------------------------------------------------------------------------------------------ probe
def probe(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Facts of the original and the chunk plan. Raises LvSourceMissing (no such object), LvUnreadable (not a video, no picture), LvPlanLimit (longer than what was charged)."""
    ctx = event
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "probe")
    try:
        head = s3c().head_object(Bucket=bucket(), Key=ctx["key"])
    except Exception as e:   # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            raise LvSourceMissing("the original is not there") from e
        raise
    size = int(head["ContentLength"])
    fp = s3store.fingerprint(bucket(), ctx["key"], head.get("ETag", ""), size)
    try:
        facts = media.probe(source(ctx), size_bytes=size)
    except ValueError as e:
        raise LvUnreadable(str(e)[:200]) from e
    if not facts.get("has_video") or float(facts.get("duration_s") or 0) <= 0:
        raise LvUnreadable("no picture or no length")
    minutes = float(facts["duration_s"]) / 60.0
    if pricing.credits_for(minutes) > int(ctx.get("credits") or 0) and ctx.get("credit_mode") != "off":
        raise LvPlanLimit(f"{minutes:.1f} minutes is more than was charged")
    dur = float(facts["duration_s"])
    method = lvscenes.choose_method(facts, dur)
    facts = {**facts, "fingerprint": fp, "method": method}
    _jobstore(ctx).put("facts", facts)
    plan = lvchunks.plan_chunks(dur)
    wins = media.window_plan(dur)
    return {"duration_s": dur, "has_audio": bool(facts["has_audio"]), "fingerprint": fp, "method": method, "chunks": plan, "windows": [{"index": i, "t0": a, "t1": b} for i, (a, b) in enumerate(wins)],
            "width": facts.get("width"), "height": facts.get("height"), "codec": facts.get("codec")}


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
    name = "lv-" + key[:32]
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
        s3c().upload_file(path, bucket(), in_key)
    except Exception:
        led.release("transcribe")
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    args: Dict[str, Any] = {"TranscriptionJobName": name, "Media": {"MediaFileUri": f"s3://{bucket()}/{in_key}"}, "MediaFormat": "flac", "OutputBucketName": bucket(), "OutputKey": out_key,
                            "Settings": {"ShowSpeakerLabels": True, "MaxSpeakerLabels": lvstt.MAX_SPEAKERS}, **lvstt.language_args(plan)}
    try:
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
            parsed = lvstt.parse_transcribe(doc)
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
    cuts = lvscenes.merge_chunk_cuts(chunks, sres, pr["duration_s"])
    sc = {"scenes": lvscenes.scenes_from_cuts(cuts, pr["duration_s"]), "cuts": [{"t": round(x[0], 3), "score": round(x[1], 4), "kind": x[2]} for x in cuts],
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
    with led.timed("mosaics"):
        pk = frames.sample_and_pack(source(ctx), sc["scenes"], float(facts["duration_s"]), span=(float(w["t0"]), float(w["t1"])), info=facts, threads=threads())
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
          "degraded": bool(tr.get("degraded")), "entries": ents}
    js.put("timeline", tl)
    return {"entries": len(ents), "model_entries": len(model_entries), "language": tl["language"]}


def select(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """ONE model call for the selection, the deterministic validators, the cut list; the per-segment items of the render Map."""
    ctx = event
    jobs.progress(table(), ctx["job_id"], ctx["video_id"], "select")
    js = _jobstore(ctx)
    facts, tl, sc, tr = _facts(ctx), _must(js, "timeline"), _must(js, "scenes"), _must(js, "transcript")
    dur = float(facts["duration_s"])
    led = _ledger(ctx)
    raw = js.get("selection_raw")
    if raw is None:
        target = ctx.get("target_s")
        raw = passes.selection_pass(tl["entries"], dur, led, prompt=ctx.get("prompt") or "", target_s=float(target) if target else None, llm_call=llm_call(), segments=tr["segments"], scenes=sc["scenes"])
        js.put("selection_raw", raw)
    with led.timed("validate"):
        val = cutlist.validate_selection(raw["segments"], dur, raw["target_s"], cuts=[c["t"] for c in sc["cuts"]], speech=tr["segments"], mode=raw["mode"])
        cl = cutlist.build_cut_list(val["segments"], dur)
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
           "source": {k: facts.get(k) for k in ("duration_s", "width", "height", "fps", "codec", "has_audio")}, "language": tl.get("language") or tr.get("language"),
           "timeline": tl, "selection": sel, "cut_list": cl["segments"], "transcript": {"language": tr.get("language"), "segments": len(tr["segments"]), "speakers": tr.get("speakers"), "speakers_scope": tr.get("speakers_scope"),
                                                                                       "degraded_chunks": tr.get("degraded_chunks") or []},
           "outputs": ({"summary_video": {"key": out["output_key"], "duration_s": out.get("duration_s")}} if out.get("output_key") else {}), "created_at": jobs.now_iso()}
    result_key = f"res/{ctx['job_id']}/{ctx['video_id']}/result.json"
    s3c().put_object(Bucket=bucket(), Key=result_key, Body=json.dumps(res, ensure_ascii=False).encode("utf-8"), ContentType="application/json")
    jobs.set_video(table(), ctx["job_id"], ctx["video_id"], stage="done", pct=100, status="degraded" if degraded else "done", result_key=result_key, **({"output_key": out["output_key"]} if out.get("output_key") else {}))
    return {"video_id": ctx["video_id"], "status": "degraded" if degraded else "done", "result_key": result_key}


def fail_video(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """Catch target of a video's branch: the failure is recorded on the row (the other videos go on) and settle refunds this video."""
    ctx, err = event, event.get("error") or {}
    code = failure_kinds.clean_code(err.get("Error"))
    logger.error("LV_VIDEO_FAILED job=%s video=%s code=%s cause=%s", ctx.get("job_id"), ctx.get("video_id"), code, str(err.get("Cause"))[:300])
    jobs.set_video(table(), ctx["job_id"], ctx["video_id"], status="failed", failure_code=code, stage="failed")
    return {"video_id": ctx["video_id"], "failed": True, "code": code}


def settle(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """The end of the job (also called by the EventBridge rule when an execution fails, times out or is aborted): refunds by the design's rules, once per video (conditional marker on the row, and the launcher's own
    once-only marker), the final state, and the cost metric. Safe to run twice."""
    job_id = event.get("job_id") or (event.get("detail") or {}).get("name")
    if not job_id:
        return {"settled": False, "reason": "no job"}
    t = table()
    row = jobs.get(t, job_id)
    if not row:
        return {"settled": False, "reason": "no such job"}
    if row.get("state") in jobs.TERMINAL_STATES and row.get("settled"):
        return {"settled": True, "state": row["state"], "again": True}
    plan = jobs.settle_plan(row)
    refunded = 0
    for v in row.get("videos") or []:   # a video that did not finish is failed, whatever its last progress write said (a late write from a stage that was still running)
        st = (row.get("vids") or {}).get(v["video_id"]) or {}
        if st.get("status") not in ("done", "degraded", "failed"):
            jobs.set_video(t, job_id, v["video_id"], status="failed", stage="failed", failure_code=st.get("failure_code") or plan["error_code"] or "States.TaskFailed")
    for r in plan["refunds"]:
        v = (row.get("vids") or {}).get(r["video_id"]) or {}
        if v.get("refunded"):
            continue
        try:
            t.update_item(Key={"job_id": job_id}, UpdateExpression="SET vids.#v.refunded = :n", ConditionExpression="attribute_not_exists(vids.#v.refunded)", ExpressionAttributeNames={"#v": r["video_id"]}, ExpressionAttributeValues={":n": r["credits"]})
        except Exception as e:   # noqa: BLE001
            if getattr(e, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                continue
            raise
        try:
            out = lvcredits.settle(row["user_id"], job_id, r["video_id"], r["credits"], r["reason"])
            refunded += int(out.get("refunded") or 0)
        except Exception:   # noqa: BLE001 - logged for the owner: the marker is set, so a re-run does not double; the refund is then done by hand
            logger.exception("LV_REFUND_FAILED job=%s video=%s credits=%s", job_id, r["video_id"], r["credits"])
    after = jobs.get(t, job_id) or row
    marked = sum(int(float((x or {}).get("refunded") or 0)) for x in (after.get("vids") or {}).values())
    t.update_item(Key={"job_id": job_id}, UpdateExpression="SET #s = :s, stage = :g, settled = :t, finished_at = :f, credits_refunded = :r" + (", error_code = :e" if plan["error_code"] else ""),
                  ExpressionAttributeNames={"#s": "state"}, ExpressionAttributeValues={":s": plan["state"], ":g": "done" if plan["state"] != "failed" else "failed", ":t": True, ":f": jobs.now_iso(), ":r": marked,
                                                                                       **({":e": plan["error_code"]} if plan["error_code"] else {})})
    row = jobs.get(t, job_id) or row
    _emit_metrics(row, plan["state"])
    return {"settled": True, "state": plan["state"], "refunded": refunded, "refunds": plan["refunds"]}


def _emit_metrics(row: Dict[str, Any], state: str) -> None:
    """CloudWatch Embedded Metric Format on stdout: the job's cost in USD (Transcribe at the assumed price, Bedrock, compute at the Lambda list price), its source minutes and credits, by stage and outcome. No API call, no IAM."""
    cost = float(row.get("committed_micros", 0)) / 1e6
    minutes = sum(float(v.get("minutes") or 0) for v in (row.get("videos") or []))
    doc = {"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": "VideoMK/LongVideo", "Dimensions": [["Stage"], ["Stage", "Outcome"]],
                                                                               "Metrics": [{"Name": "JobCostUSD", "Unit": "None"}, {"Name": "SourceMinutes", "Unit": "None"}, {"Name": "CreditsReserved", "Unit": "Count"}, {"Name": "Jobs", "Unit": "Count"}]}]},
           "Stage": _env("LV_STAGE", "qa"), "Outcome": state, "JobCostUSD": round(cost, 6), "SourceMinutes": round(minutes, 2), "CreditsReserved": int(row.get("credits") or 0), "Jobs": 1,
           "job_id": row.get("job_id"), "usd_transcribe": float(row.get("usd_transcribe_micros", 0)) / 1e6, "usd_bedrock": float(row.get("usd_bedrock_micros", 0)) / 1e6, "usd_compute": float(row.get("usd_compute_micros", 0)) / 1e6,
           "cap_usd": float(row.get("cap_usd", 0))}
    print(json.dumps(doc))


# ------------------------------------------------------------------------------------------------ the light function: one Lambda, several small steps (each a separate entry above)
def light(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    """`{"op": "merge" | "reduce_timeline" | "write_result" | "fail_video", "event": <the state>}`: the steps that are plain S3 and table work, in ONE function (fewer resources for the same least-privilege role)."""
    ops = {"merge": merge, "reduce_timeline": reduce_timeline, "write_result": write_result, "fail_video": fail_video}
    op = str((event or {}).get("op") or "")
    if op not in ops:
        raise ValueError(f"unknown op {op!r}")
    return ops[op](event["event"], context)
