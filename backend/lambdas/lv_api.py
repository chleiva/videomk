"""Long-video summarization, consumer API (R189 slice 3). One function behind the HTTP API of the `lv` stack (backend/lv_stack.py), every route behind the customer pool's token. The person is the token's `sub`: there is
no user id in the path.

  POST /long-videos/upload-slot  {size_bytes, content_type}                          -> 201 {upload_id, upload: {url, fields}, max_bytes}
  POST /long-videos/quote        {videos: [{upload_id} | {minutes, width?, height?, codec?, bit_depth?, has_audio?, size_bytes?}], render?}   -> {credits, videos, ok, issues, plan, max_video_minutes, balance, enough_credits, eta_*}
  POST /long-videos              {videos: [{upload_id}], prompt?, target_seconds?, language?, mixed_languages?, render?, client_request_id}  (or header Idempotency-Key)  -> 202 {id, status, credits, eta_*}
  GET  /long-videos/{id}         -> {id, status, stage, progress, credits, eta_*, can_retry/retry_kind/user_message when failed, result when done}
Refusals carry `code`: bad_request 400, unreadable 400, too_big 413, plan_limit 403, insufficient_credits 402, free_not_available 402, paused 503, not_ready 503, not_found 404.

What the answers never contain: any cost figure, margin, charge breakdown, bucket key or model name. The quote shows credits (an exact function of the lengths: 1 per started 5 minutes per video), the plan's limit, the balance and
how long it will take (never a made-up number: eta.py).
Order of a start (docs/LONG_VIDEO_STACK_PLAN.md section 5): checks -> job row (conditional) -> credits reserved (ONE invoke of the main launcher) -> Step Functions execution named by the job id. If the execution cannot start,
the credits go back at once and the row says `failed_to_start`. Nothing paid runs before this point.
"""
import json
import logging
import os
import re
import time
import uuid
from typing import Any, Dict, List, Optional

from botocore.client import Config

from common import i18n, ops_switches
from common.identity import extract_cognito_sub
from lv import credits as lvcredits, eta as lveta, jobs, media, pricing, s3store

logger = logging.getLogger()
HEADERS = {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Locale,Idempotency-Key", "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
           "Cache-Control": "no-store"}
MAX_VIDEOS = 4
MAX_UPLOAD_BYTES = 5 * 1024 ** 3          # one presigned POST; larger files need the multipart flow (next slice). The plan limit is 20 GB (pricing.MAX_FILE_BYTES).
MIME_EXT = {"video/mp4": "mp4", "video/quicktime": "mov", "video/x-matroska": "mkv", "video/webm": "webm", "video/x-m4v": "m4v"}
UPLOAD_ID = re.compile(r"^[0-9a-f]{32}\.(mp4|mov|mkv|webm|m4v)$")
PROMPT_MAX = 600
SIGNED_SECONDS = 3600
SWITCH = "stop_long_video"
_clients: Dict[str, Any] = {}


def s3c() -> Any:
    if "s3" not in _clients:
        import boto3
        _clients["s3"] = boto3.client("s3", region_name=os.environ.get("AWS_REGION") or "us-east-1", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _clients["s3"]


def sfn() -> Any:
    if "sfn" not in _clients:
        import boto3
        _clients["sfn"] = boto3.client("stepfunctions")
    return _clients["sfn"]


def table() -> Any:
    if "table" not in _clients:
        _clients["table"] = jobs.table()
    return _clients["table"]


def bucket() -> str:
    return os.environ["LV_BUCKET"]


def _resp(status: int, body: Optional[Dict[str, Any]] = None, extra: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    from common.http import _default
    return {"statusCode": status, "headers": {**HEADERS, **(extra or {})}, "isBase64Encoded": False, "body": "" if body is None else json.dumps(body, default=_default)}


def _err(status: int, code: str, key: str, loc: str, **p: Any) -> Dict[str, Any]:
    return _resp(status, {"code": code, "message": i18n.t(key, loc, **p)}, {"Content-Language": loc, **({"Retry-After": "300"} if status == 503 else {})})


def _body(event: Dict[str, Any]) -> Dict[str, Any]:
    try:
        raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            import base64
            raw = base64.b64decode(raw).decode("utf-8")
        b = json.loads(raw)
        return b if isinstance(b, dict) else {}
    except (ValueError, TypeError):
        return {}


def _stopped() -> bool:
    try:
        return ops_switches.state().get(SWITCH) is True
    except Exception:   # noqa: BLE001 - fails open, like every switch
        return False


def _num(v: Any, lo: float, hi: float) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= float(v) <= hi:
        return None
    return float(v)


def source_url(key: str) -> str:
    return s3store.presign_get(s3c(), bucket(), key, 900)


def probe_upload(user: str, upload_id: str) -> Dict[str, Any]:
    """Facts of an uploaded original (read where it lies, ranged reads). Raises LookupError (not there), ValueError (not a readable video)."""
    key = f"orig/{user}/{upload_id}"
    try:
        head = s3c().head_object(Bucket=bucket(), Key=key)
    except Exception as e:   # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            raise LookupError(key) from e
        raise
    size = int(head["ContentLength"])
    f = media.probe(source_url(key), size_bytes=size)
    if not f.get("has_video") or float(f.get("duration_s") or 0) <= 0:
        raise ValueError("no picture")
    return {"key": key, "size_bytes": size, "minutes": float(f["duration_s"]) / 60.0, "has_audio": bool(f["has_audio"]), "width": f.get("width"), "height": f.get("height"),
            "codec": f.get("codec"), "bit_depth": f.get("bit_depth"), "cls": pricing.video_class(f.get("width") or 0, f.get("height") or 0, f.get("codec") or "h264", f.get("bit_depth") or 8)}


def _facts_from_request(user: str, raw: Any, loc: str) -> Any:
    """[{facts}] for the videos of a quote or a start, or an error response."""
    if not isinstance(raw, list) or not raw or len(raw) > MAX_VIDEOS:
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    out: List[Dict[str, Any]] = []
    for v in raw:
        if not isinstance(v, dict):
            return _err(400, "bad_request", "lv.err.bad_request", loc)
        uid = v.get("upload_id")
        if uid is not None:
            if not isinstance(uid, str) or not UPLOAD_ID.match(uid):
                return _err(400, "bad_request", "lv.err.bad_request", loc)
            try:
                f = probe_upload(user, uid)
            except LookupError:
                return _err(404, "not_found", "lv.err.unreadable", loc)
            except ValueError:
                return _err(400, "unreadable", "lv.err.unreadable", loc)
            out.append({**f, "upload_id": uid})
            continue
        m = _num(v.get("minutes"), 0.01, 24 * 60)   # a quote before the upload: the person says how long it is
        if m is None:
            return _err(400, "bad_request", "lv.err.bad_request", loc)
        out.append({"minutes": m, "has_audio": v.get("has_audio") is not False, "size_bytes": int(_num(v.get("size_bytes"), 0, 1 << 50) or 0), "width": int(_num(v.get("width"), 0, 20000) or 0),
                    "height": int(_num(v.get("height"), 0, 20000) or 0), "codec": str(v.get("codec") or "h264")[:16], "bit_depth": int(_num(v.get("bit_depth"), 8, 16) or 8),
                    "cls": pricing.video_class(int(_num(v.get("width"), 0, 20000) or 0), int(_num(v.get("height"), 0, 20000) or 0), str(v.get("codec") or "h264"), int(_num(v.get("bit_depth"), 8, 16) or 8))})
    return out


def _eta(videos: List[Dict[str, Any]], render_out_min: float, loc: str) -> Dict[str, Any]:
    best = None
    for v in videos:
        e = lveta.estimate(v["minutes"], v.get("cls") or "1080p_h264", bool(v.get("has_audio", True)), render_out_min)
        best = e if best is None or e[0] > best[0] else best
    if not best:
        return {}
    out: Dict[str, Any] = {"eta_seconds_p50": best[0], "eta_seconds_p90": best[1], "eta_note": lveta.note(best[0], best[1], loc)}
    if best[0] >= lveta.LONG_FROM_S:
        out["eta_long"] = True
    return out


def _render_minutes(videos: List[Dict[str, Any]], target_s: Optional[float], render: bool) -> float:
    if not render:
        return 0.0
    from lv import passes
    return max((((target_s or passes.default_target(v["minutes"] * 60.0)) / 60.0) for v in videos), default=0.0)


# ------------------------------------------------------------------------------------------------ routes
def upload_slot(user: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    b = _body(event)
    size, ctype = b.get("size_bytes"), str(b.get("content_type") or "").split(";")[0].strip().lower()
    if isinstance(size, bool) or not isinstance(size, int) or size < 1000 or ctype not in MIME_EXT:
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    if size > pricing.MAX_FILE_BYTES or size > MAX_UPLOAD_BYTES:
        return _err(413, "too_big", "lv.err.too_big", loc)
    upload_id = f"{uuid.uuid4().hex}.{MIME_EXT[ctype]}"
    key = f"orig/{user}/{upload_id}"
    post = s3c().generate_presigned_post(Bucket=bucket(), Key=key, Fields={"Content-Type": ctype}, Conditions=[{"Content-Type": ctype}, ["content-length-range", 1000, size]], ExpiresIn=3600)
    return _resp(201, {"upload_id": upload_id, "upload": post, "max_bytes": size, "expires_in": 3600, "kept_days": 7}, {"Content-Language": loc})


def quote(user: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    b = _body(event)
    facts = _facts_from_request(user, b.get("videos"), loc)
    if isinstance(facts, dict):
        return facts
    render = b.get("render") is not False
    try:
        chk = lvcredits.quote_check(user, [{k: v for k, v in f.items() if k in ("minutes", "has_audio", "size_bytes", "width", "height", "codec", "bit_depth")} for f in facts])
    except lvcredits.CreditsUnavailable:
        logger.exception("LV_QUOTE_UNAVAILABLE")
        return _err(503, "not_ready", "lv.err.not_ready", loc)
    q = chk["quote"]
    plan = chk.get("plan") or "free"
    rows = [{"minutes": round(r["minutes"], 2), "credits": r["credits"], **({"issues": r["issues"]} if r["issues"] else {}), **({"upload_id": f["upload_id"]} if f.get("upload_id") else {})} for f, r in zip(facts, q["videos"])]
    limit_issues = [i for r in q["videos"] for i in r["issues"]]
    out = {"credits": q["credits"], "videos": rows, "ok": not limit_issues, "issues": limit_issues, "plan": plan, "max_video_minutes": pricing.PLAN_MAX_VIDEO_MIN.get(plan, pricing.PLAN_MAX_VIDEO_MIN["free"]),
           "balance": chk.get("balance"), "unlimited": bool(chk.get("unlimited")), "enough_credits": chk.get("enough_credits"), "credit_rule": "1 credit per started 5 minutes of each video",
           **_eta(facts, _render_minutes(facts, _num(b.get("target_seconds"), 1, 3600), render), loc)}
    return _resp(200, out, {"Content-Language": loc})


def _idempotency(event: Dict[str, Any], body: Dict[str, Any]) -> str:
    h = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
    raw = h.get("idempotency-key") or body.get("client_request_id") or ""
    raw = str(raw).strip()
    return raw[:120] if re.match(r"^[A-Za-z0-9._:-]{8,120}$", raw) else ""


def start(user: str, event: Dict[str, Any], loc: str) -> Dict[str, Any]:
    if _stopped():
        return _err(503, "paused", "lv.err.paused", loc)
    b = _body(event)
    rid = _idempotency(event, b)
    if not rid:
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    job_id = jobs.job_id_for(user, rid)
    t = table()
    first = jobs.get(t, job_id)
    if first:   # a repeated start (a retry of the app, a double tap): the first job, nothing new is charged
        return _resp(200, {**jobs.view(first, loc), "duplicate": True}, {"Content-Language": loc})
    facts = _facts_from_request(user, b.get("videos"), loc)
    if isinstance(facts, dict):
        return facts
    prompt = str(b.get("prompt") or "").strip()[:PROMPT_MAX]
    target_s = _num(b.get("target_seconds"), 1, 3600) if b.get("target_seconds") is not None else None
    if b.get("target_seconds") is not None and target_s is None:
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    language = str(b.get("language") or "").strip()[:12]
    app_language = i18n.normalize(loc) or ""
    render = b.get("render") is not False
    videos = [{"video_id": f"v{i + 1}", "key": f["key"], "minutes": f["minutes"], "cls": f["cls"], "has_audio": f["has_audio"], "size_bytes": f["size_bytes"], "credits": pricing.credits_for(f["minutes"])} for i, f in enumerate(facts)]
    row = jobs.new_row(job_id, user, videos, prompt=prompt, target_s=target_s, language=language, app_language=app_language, mixed_languages=bool(b.get("mixed_languages")), render=render, locale=loc,
                       credits=sum(v["credits"] for v in videos), credit_mode=lvcredits.mode(), cap_usd=jobs.cap_for_videos(videos),
                       render_output_min=_render_minutes(facts, target_s, render))
    if not jobs.put_new(t, row):
        return _resp(200, {**jobs.view(jobs.get(t, job_id) or row, loc), "duplicate": True}, {"Content-Language": loc})
    try:
        res = lvcredits.reserve(user, job_id, [{"video_id": v["video_id"], "minutes": v["minutes"], "size_bytes": v["size_bytes"], "has_audio": v["has_audio"], **{k: f.get(k) for k in ("width", "height", "codec", "bit_depth")}}
                                               for v, f in zip(videos, facts)], ctx=b.get("ctx") if isinstance(b.get("ctx"), dict) else None)
    except lvcredits.CreditsUnavailable:
        logger.exception("LV_RESERVE_UNAVAILABLE")
        t.delete_item(Key={"job_id": job_id})
        return _err(503, "not_ready", "lv.err.not_ready", loc)
    if not res.get("ok"):
        t.delete_item(Key={"job_id": job_id})
        code = res.get("code")
        if code == "plan_limit":
            worst = max(v["minutes"] for v in videos)
            return _resp(403, {"code": "plan_limit", "message": i18n.t("lv.err.plan_limit", loc, minutes=int(round(worst)), max=int(res.get("max_minutes") or 0)), "plan": res.get("plan"), "max_video_minutes": res.get("max_minutes"),
                               "issues": res.get("issues") or []}, {"Content-Language": loc})
        if code in ("insufficient_credits", "free_not_available"):
            return _resp(402, {"code": code, "message": i18n.t("lv.err.credits", loc, needed=res.get("needed"), balance=res.get("balance")), "balance": res.get("balance"), "needed": res.get("needed")}, {"Content-Language": loc})
        return _err(400, "bad_request", "lv.err.bad_request", loc)
    exec_input = {"job_id": job_id, "user_id": user, "locale": loc, "prompt": prompt, "target_s": target_s or 0, "language": language, "app_language": app_language, "mixed_languages": bool(b.get("mixed_languages")),
                  "render": render, "cap_usd": float(row["cap_usd"]), "credit_mode": lvcredits.mode(), "videos": [{"video_id": v["video_id"], "key": v["key"], "credits": v["credits"]} for v in videos]}
    try:
        r = sfn().start_execution(stateMachineArn=os.environ["STATE_MACHINE_ARN"], name=job_id, input=json.dumps(exec_input))
        jobs.set_job(t, job_id, execution_arn=r["executionArn"])
    except Exception as e:   # noqa: BLE001 - the credits go back at once (once, by the launcher's own marker)
        if getattr(e, "response", {}).get("Error", {}).get("Code") != "ExecutionAlreadyExists":
            logger.exception("LV_START_FAILED")
            for v in videos:
                try:
                    lvcredits.settle(user, job_id, v["video_id"], v["credits"], "failed_to_start")
                except Exception:   # noqa: BLE001
                    logger.exception("LV_START_REFUND_FAILED job=%s video=%s", job_id, v["video_id"])
            jobs.set_job(t, job_id, state="failed", stage="failed", error_code="START_FAILED", credits_refunded=row["credits"], settled=True)
            return _resp(500, {"code": "start_failed", "message": i18n.t("create.start_failed", loc), "id": job_id}, {"Content-Language": loc})
    cur = jobs.get(t, job_id) or row
    return _resp(202, {**jobs.view(cur, loc), **_eta(facts, _render_minutes(facts, target_s, render), loc)}, {"Content-Language": loc})


def get_job(user: str, job_id: str, loc: str) -> Dict[str, Any]:
    row = jobs.get(table(), job_id) if re.match(r"^[0-9a-f-]{36}$", job_id or "") else None
    if not row or row.get("user_id") != user:
        return _err(404, "not_found", "lv.err.not_found", loc)
    out = jobs.view(row, loc)
    if row.get("state") in ("done", "degraded"):
        vids = []
        for v in row.get("videos") or []:
            st = (row.get("vids") or {}).get(v["video_id"]) or {}
            if st.get("result_key"):
                item: Dict[str, Any] = {"video_id": v["video_id"], "status": st.get("status"), "result_url": s3store.presign_get(s3c(), bucket(), st["result_key"], SIGNED_SECONDS)}
                if st.get("output_key"):
                    item["summary_video_url"] = s3store.presign_get(s3c(), bucket(), st["output_key"], SIGNED_SECONDS)
                vids.append(item)
        out["result"] = {"videos": vids, "kept_days": 30, "expires_in": SIGNED_SECONDS}
    return _resp(200, out, {"Content-Language": loc})


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    loc = i18n.pick_locale(event)
    user = extract_cognito_sub(event)
    if not user:
        return _resp(401, {"message": i18n.t("err.unauthorized", loc)})
    route = str((event or {}).get("routeKey") or "")
    try:
        if route == "POST /long-videos/upload-slot":
            return upload_slot(user, event, loc)
        if route == "POST /long-videos/quote":
            return quote(user, event, loc)
        if route == "POST /long-videos":
            return start(user, event, loc)
        if route == "GET /long-videos/{id}":
            return get_job(user, str(((event or {}).get("pathParameters") or {}).get("id") or ""), loc)
    except Exception:   # noqa: BLE001
        logger.exception("LV_API_ERROR route=%s", route)
        return _resp(500, {"message": i18n.t("err.internal", loc) if "err.internal" in i18n.EN else "error"})
    return _resp(404, {"code": "not_found", "message": i18n.t("lv.err.not_found", loc)})
