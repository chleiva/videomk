"""The job row of the `lv` stack (DynamoDB `lv-jobs`, HASH job_id), the job's cost ledger with its HARD CAP, and the answer the apps read (`view`).

Row (all written by the API at start or by the stage functions with narrow UpdateItem calls; the clients never see `charge`, the cap or any cost):
  job_id, user_id, created_at (ISO), state (queued|running|done|degraded|failed|cancelled), stage, prompt, target_s, language, app_language, mixed_languages, render (bool), locale,
  videos [{video_id, key, minutes, cls, has_audio, size_bytes, credits}]   fixed at start
  vids {video_id: {stage, pct, status (queued|running|done|degraded|failed), failure_code, result_key, output_key, refunded}}   progress, written by the stages
  credits (reserved at start), credits_refunded, credit_mode (launcher|off), cap_usd, committed_micros, usd_transcribe_micros, usd_bedrock_micros, usd_compute_micros, execution_arn, error_code, ttl.

THE COST CAP IN CODE: `RowLedger.guard(stage, estimate)` is called BEFORE every paid step (a Transcribe job, a model call). It books the estimate on the row with ONE conditional UpdateItem
(`committed_micros <= cap - estimate`), so ten chunks asking at the same moment cannot overspend together; past the cap it raises `CostHardCapExceeded` (a terminal failure, failure_kinds: never retryable) and the step is
not started. When the step has run, `add_*` replaces the booked estimate with the actual cost (a negative or positive delta). A step that crashed between the two leaves its estimate booked (conservative: the cap can only
bite earlier, never later). Nothing here retries a paid call.
"""
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional

from common import failure_kinds, i18n
from lv import eta as lveta, pricing
from lv.ledger import CapExceeded, Ledger

NAMESPACE = uuid.UUID("0b7f5d2e-3a41-4c68-9f4e-6d2c1a8b7e90")
TTL_DAYS = 90
STAGE_PCT = {"queued": 0, "probe": 5, "chunks": 15, "merge": 55, "timeline": 62, "reduce": 72, "select": 78, "render": 88, "result": 97, "done": 100}
TERMINAL_STATES = ("done", "degraded", "failed", "cancelled")


class CostHardCapExceeded(CapExceeded):
    """The job's hard cost cap would be passed by the next paid step. The class name is the failure code Step Functions records (failure_kinds: terminal, `fail.lv_cost` here)."""


def _micros(usd: float) -> int:
    return int(round(float(usd) * 1_000_000))


def job_id_for(user_id: str, client_request_id: str) -> str:
    """One job per (account, request id): a repeated start returns the first job."""
    return str(uuid.uuid5(NAMESPACE, f"{user_id}|{client_request_id}"))


def now_iso(now: Optional[float] = None) -> str:
    return datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def table(name: Optional[str] = None) -> Any:
    import os
    import boto3
    return boto3.resource("dynamodb").Table(name or os.environ["LV_JOBS_TABLE"])


def new_row(job_id: str, user_id: str, videos: List[Dict[str, Any]], *, prompt: str, target_s: Optional[float], language: str, app_language: str, mixed_languages: bool, render: bool, locale: str,
            credits: int, credit_mode: str, cap_usd: float, render_output_min: float = 0.0, now: Optional[float] = None) -> Dict[str, Any]:
    t = time.time() if now is None else now
    return {"job_id": job_id, "user_id": user_id, "created_at": now_iso(t), "state": "queued", "stage": "queued", "prompt": prompt[:600], "target_s": Decimal(str(target_s)) if target_s else Decimal(0),
            "language": language, "app_language": app_language, "mixed_languages": bool(mixed_languages), "render": bool(render), "locale": locale, "credits": int(credits), "credits_refunded": 0,
            "credit_mode": credit_mode, "render_output_min": Decimal(str(round(float(render_output_min), 3))), "cap_usd": Decimal(str(round(cap_usd, 4))), "committed_micros": 0, "usd_transcribe_micros": 0, "usd_bedrock_micros": 0, "usd_compute_micros": 0,
            "videos": [{**v, "minutes": Decimal(str(round(float(v["minutes"]), 3)))} for v in videos], "vids": {v["video_id"]: {"stage": "queued", "pct": 0, "status": "queued"} for v in videos},
            "ttl": int(t) + TTL_DAYS * 86400}


def put_new(t: Any, row: Dict[str, Any]) -> bool:
    """Write the row only if the job does not exist. False when it already does (a repeated start)."""
    try:
        t.put_item(Item=row, ConditionExpression="attribute_not_exists(job_id)")
        return True
    except Exception as e:   # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def get(t: Any, job_id: str) -> Optional[Dict[str, Any]]:
    return t.get_item(Key={"job_id": job_id}, ConsistentRead=True).get("Item")


NOT_CLOSED = "attribute_not_exists(settled) AND attribute_not_exists(cancel_requested)"   # a job that was settled or cancelled is final: a stage still running (Lambdas are not killed by StopExecution) must not reopen it


def set_video(t: Any, job_id: str, video_id: str, _unless: str = "", **fields: Any) -> None:
    """Progress of one video: `stage`, `pct`, `status`, ... written under vids.<video_id> only (parallel videos never overwrite each other). `_unless` adds a condition (NOT_CLOSED for stage writes)."""
    names = {"#v": video_id, **{f"#f{i}": k for i, k in enumerate(fields)}}
    values = {f":x{i}": (Decimal(str(v)) if isinstance(v, float) else v) for i, v in enumerate(fields.values())}
    t.update_item(Key={"job_id": job_id}, UpdateExpression="SET " + ", ".join(f"vids.#v.#f{i} = :x{i}" for i in range(len(fields))), ExpressionAttributeNames=names, ExpressionAttributeValues=values,
                  ConditionExpression="attribute_exists(job_id)" + (f" AND {_unless}" if _unless else ""))


def set_job(t: Any, job_id: str, _unless: str = "", **fields: Any) -> None:
    names = {f"#f{i}": k for i, k in enumerate(fields)}
    values = {f":x{i}": (Decimal(str(v)) if isinstance(v, float) else v) for i, v in enumerate(fields.values())}
    t.update_item(Key={"job_id": job_id}, UpdateExpression="SET " + ", ".join(f"#f{i} = :x{i}" for i in range(len(fields))), ExpressionAttributeNames=names, ExpressionAttributeValues=values,
                  ConditionExpression="attribute_exists(job_id)" + (f" AND {_unless}" if _unless else ""))


def progress(t: Any, job_id: str, video_id: str, stage: str, pct: Optional[int] = None) -> None:
    """Best effort: a failure to write progress never fails the stage. Never writes into a settled or cancelled job."""
    try:
        set_video(t, job_id, video_id, _unless=NOT_CLOSED, stage=stage, pct=STAGE_PCT.get(stage, 0) if pct is None else pct, status="running")
        set_job(t, job_id, _unless=NOT_CLOSED, state="running", stage=stage)
    except Exception:   # noqa: BLE001
        pass


class RowLedger(Ledger):
    """The lv Ledger (guard / add / timed, used unchanged by passes.py and the stt code) backed by the job row: the cap is the job's `cap_usd`, the spent amount is `committed_micros` on the row."""

    def __init__(self, t: Any, job_id: str, cap_usd: float):
        super().__init__(cap_usd=cap_usd, run_id=job_id)
        self.t, self.job_id = t, job_id
        self._open: Dict[str, int] = {}

    def guard(self, stage: str, estimate_usd: float) -> None:
        m = _micros(estimate_usd)
        room = _micros(self.cap) - m
        try:
            self.t.update_item(Key={"job_id": self.job_id}, UpdateExpression="ADD committed_micros :m",
                               ConditionExpression="attribute_exists(job_id) AND (attribute_not_exists(committed_micros) OR committed_micros <= :room)", ExpressionAttributeValues={":m": m, ":room": room})
        except Exception as e:   # noqa: BLE001
            if getattr(e, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                row = get(self.t, self.job_id) or {}
                raise CostHardCapExceeded(stage, float(row.get("committed_micros", 0)) / 1e6, float(estimate_usd), self.cap) from e
            raise
        self._open[stage] = self._open.get(stage, 0) + m

    def adopt(self, stage: str, estimate_usd: float) -> None:
        """A paid step that began in ANOTHER function (Transcribe is started by one stage and read by another): its booked estimate is on the row, this ledger takes it over so `add` replaces it by the actual cost."""
        self._open[stage] = self._open.get(stage, 0) + _micros(estimate_usd)

    def release(self, stage: str) -> None:
        """The paid step did not run (or failed before billing): give its booked estimate back."""
        m = self._open.pop(stage, 0)
        if m:
            self.t.update_item(Key={"job_id": self.job_id}, UpdateExpression="ADD committed_micros :d", ExpressionAttributeValues={":d": -m})

    def add(self, stage: str, kind: str, usd: float, **detail: Any) -> Dict[str, Any]:
        e = super().add(stage, kind, usd, **detail)
        if detail.get("equivalent") and kind == "compute":   # `timed()` entries: the compute is metered too, and counts against the cap
            delta = _micros(usd)
        else:
            delta = _micros(usd) - self._open.pop(stage, 0)
        attr = {"transcribe": "usd_transcribe_micros", "bedrock": "usd_bedrock_micros", "compute": "usd_compute_micros"}.get(kind)
        expr = "ADD committed_micros :d" + (f", {attr} :u" if attr else "")
        vals: Dict[str, Any] = {":d": delta, **({":u": _micros(usd)} if attr else {})}
        self.t.update_item(Key={"job_id": self.job_id}, UpdateExpression=expr, ExpressionAttributeValues=vals)
        return e


# ------------------------------------------------------------------------------------------------ the answer

def _num(v: Any) -> Any:
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def stage_name(stage: str) -> str:
    return stage if stage in STAGE_PCT else "running"


def verdict_item(item: Dict[str, Any], code: str, video: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The row failure_kinds.verdict reads. A long-video job always has a stored plan (the chunk results of the file stay 7 days), so `plan_key` is set: a temporary failure is offered "continue" (the resume route) while the
    resumes last (MAX_VIDEO_RESUMES, VIDEO_RECOVERY=1 on the lv functions); the same error again after a resume is terminal (signatures)."""
    video = video or {}
    return {"status": "FAILED", "failure_code": code, "retries": 0, "resumes": int(_num(item.get("resumes") or 0)), "plan_key": "lv", "failure_sig": video.get("failure_sig"), "resumed_from_sig": video.get("resumed_from_sig")}


def failure_fields(item: Dict[str, Any], locale: Optional[str] = None) -> Dict[str, Any]:
    """`can_retry`, `retry_kind`, `user_message` of a failed job, from the SAME table as a failed video (common/failure_kinds.py): a terminal code (plan limit, unreadable file, original gone, cost cap) is never
    retryable and the person is told what happened, what to do and whether they were charged. `retry_kind` "try_again" means: send the same request again (a NEW job; this one was refunded)."""
    code = failure_kinds.clean_code(item.get("error_code"))
    charged = int(_num(item.get("credits") or 0)) - int(_num(item.get("credits_refunded") or 0))
    first_failed = next((x for x in (item.get("vids") or {}).values() if (x or {}).get("status") == "failed"), {})
    v = failure_kinds.verdict(verdict_item(item, code, first_failed))
    key = "fail.lv_cost" if code == "CostHardCapExceeded" else v.message_key
    text = i18n.t(key, locale) if key else ""
    if text and charged <= 0 and (int(_num(item.get("credits") or 0)) > 0 or item.get("credit_mode") == "off"):
        text += " " + i18n.t("fail.not_charged", locale)
    if v.terminal and v.retry_kind == failure_kinds.NONE and code not in ("CostHardCapExceeded",) and key in ("fail.internal", "fail.repeated", "fail.tried_enough"):
        text += " " + i18n.t("fail.nothing_to_do", locale)
    return {"can_retry": bool(v.can_retry), "retry_kind": v.retry_kind, **({"user_message": text} if text else {})}


def view(item: Dict[str, Any], locale: Optional[str] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """GET /long-videos/{id}. No cost figures, no charge breakdown, no keys. `result` is added by the API (signed links) for a finished job."""
    state = str(item.get("state") or "queued")
    vids = item.get("vids") or {}
    prog = [{"video_id": v["video_id"], "stage": stage_name(str((vids.get(v["video_id"]) or {}).get("stage") or "queued")), "pct": int(_num((vids.get(v["video_id"]) or {}).get("pct") or 0)),
             "status": str((vids.get(v["video_id"]) or {}).get("status") or "queued"), **({"failure_code": (vids.get(v["video_id"]) or {}).get("failure_code")} if (vids.get(v["video_id"]) or {}).get("status") == "failed" else {})}
            for v in (item.get("videos") or [])]
    reserved, refunded = int(_num(item.get("credits") or 0)), int(_num(item.get("credits_refunded") or 0))
    out: Dict[str, Any] = {"id": item["job_id"], "status": state, "stage": stage_name(str(item.get("stage") or "queued")), "progress": prog, "credits": {"reserved": reserved, "refunded": refunded, "charged": max(0, reserved - refunded)},
                           "created_at": item.get("created_at"), "videos": len(item.get("videos") or [])}
    out.update(lveta.fields(item, locale, now))
    if state == "failed" or any(p["status"] == "failed" for p in prog):
        out.update(failure_fields(item, locale))
        out["error_code"] = failure_kinds.clean_code(item.get("error_code")) if item.get("error_code") else None
    if state == "queued" or state == "running":
        out["can_cancel"] = True
    if state == "cancelled":
        out["user_message"] = i18n.t("lv.cancelled" if refunded > 0 else "lv.cancelled_none", locale)
    if state == "degraded" or any(p["status"] == "degraded" for p in prog):
        out["degraded"] = True
        out["user_message"] = out.get("user_message") or i18n.t("lv.degraded", locale)
    return out


# ------------------------------------------------------------------------------------------------ settle rules (design section 2)

def settle_plan(item: Dict[str, Any], cancelled: bool = False) -> Dict[str, Any]:
    """What the job's end does to the credits, from the row (pure). A video that failed: all its credits back. A degraded video: half back, rounded down. A done video: nothing. The job state: all done -> done; none done -> failed; else degraded.
    A CANCELLED job (`cancelled=True`): every video that did not finish is refunded in full (reason `cancelled`), the ones that finished are settled as usual; the state is `cancelled` unless every video finished.
    Returns {state, refunds: [{video_id, credits, reason}], error_code}."""
    vids = item.get("vids") or {}
    refunds: List[Dict[str, Any]] = []
    statuses: List[str] = []
    err: Optional[str] = None
    for v in item.get("videos") or []:
        st = vids.get(v["video_id"]) or {}
        status = str(st.get("status") or "")
        credits = int(_num(v.get("credits") or 0))
        if status == "done":
            statuses.append("done")
        elif status == "degraded":
            statuses.append("degraded")
            if credits // 2 > 0:
                refunds.append({"video_id": v["video_id"], "credits": credits // 2, "reason": "degraded"})
        elif cancelled and status != "failed":   # still queued or running when it was cancelled
            statuses.append("cancelled")
            if credits > 0:
                refunds.append({"video_id": v["video_id"], "credits": credits, "reason": "cancelled"})
        else:   # failed, or never finished: refunded in full
            statuses.append("failed")
            err = err or st.get("failure_code") or "States.TaskFailed"
            if credits > 0:
                refunds.append({"video_id": v["video_id"], "credits": credits, "reason": "failed"})
    if "cancelled" in statuses:
        state = "cancelled"
    elif statuses and all(s == "done" for s in statuses):
        state = "done"
    elif statuses and all(s == "failed" for s in statuses):
        state = "failed"
    else:
        state = "degraded"
    return {"state": state, "refunds": refunds, "error_code": err if state in ("failed", "degraded") else None}


def cap_for_videos(videos: List[Dict[str, Any]]) -> float:
    """The job's hard cost cap: 0.05 + 0.04 per source minute of the whole job (design section 7, lv.pricing.job_cap_usd)."""
    return pricing.job_cap_usd(sum(float(v["minutes"]) for v in videos))


# ------------------------------------------------------------------------------------------------ the daily limit per person (slice 4)
DEFAULT_JOBS_PER_DAY = 10


def jobs_per_day() -> int:
    import os
    try:
        return max(1, int(os.environ.get("LV_JOBS_PER_DAY", DEFAULT_JOBS_PER_DAY)))
    except ValueError:
        return DEFAULT_JOBS_PER_DAY


def day_key(user_id: str, now: Optional[float] = None) -> str:
    return f"DAY#{user_id}#{datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).strftime('%Y%m%d')}"


def next_day_iso(now: Optional[float] = None) -> str:
    t = time.time() if now is None else now
    return now_iso((int(t // 86400) + 1) * 86400)


def take_daily(t: Any, user_id: str, limit: int, now: Optional[float] = None) -> bool:
    """Count one started job of this person today (UTC day) with ONE conditional UpdateItem on a counter row of the jobs table: the limit holds however many requests arrive together. False when the day's limit is used."""
    n = time.time() if now is None else now
    try:
        t.update_item(Key={"job_id": day_key(user_id, n)}, UpdateExpression="ADD n :one SET #t = :ttl", ConditionExpression="attribute_not_exists(n) OR n < :limit",
                      ExpressionAttributeNames={"#t": "ttl"}, ExpressionAttributeValues={":one": 1, ":limit": int(limit), ":ttl": int(n) + 3 * 86400})
        return True
    except Exception as e:   # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def return_daily(t: Any, user_id: str, now: Optional[float] = None) -> None:
    """A start that did not become a job (refused, or it could not start) does not use up the day's count."""
    try:
        t.update_item(Key={"job_id": day_key(user_id, now)}, UpdateExpression="ADD n :m", ConditionExpression="n > :z", ExpressionAttributeValues={":m": -1, ":z": 0})
    except Exception:   # noqa: BLE001
        pass


# ------------------------------------------------------------------------------------------------ resume (slice 4)
MAX_RESUMES_DEFAULT = 2


def credit_ref(job_id: str, video: Optional[Dict[str, Any]]) -> str:
    """The id the wallet knows this video's charge by: the job id, or `<job>~r<n>` for the charge of a resume (a resume charges again, so it needs its own charge and refund records)."""
    return str((video or {}).get("cref") or job_id)


def resumable_videos(item: Dict[str, Any]) -> List[str]:
    """The failed videos of a settled job that failure_kinds says may be CONTINUED (a temporary failure, resumes left, not the same error again): their ids. Pure."""
    out: List[str] = []
    vids = item.get("vids") or {}
    for v in item.get("videos") or []:
        st = vids.get(v["video_id"]) or {}
        if st.get("status") != "failed":
            continue
        code = failure_kinds.clean_code(st.get("failure_code"))
        verdict = failure_kinds.verdict(verdict_item(item, code, st))
        if verdict.retry_kind == failure_kinds.CONTINUE and code != "CostHardCapExceeded":
            out.append(v["video_id"])
    return out


def resume_cap_usd(item: Dict[str, Any], video_ids: List[str]) -> float:
    """A resume gets the money already spent (it is sunk) plus the cap of the videos it redoes: the whole job can cost at most that."""
    again = [v for v in (item.get("videos") or []) if v["video_id"] in video_ids]
    return round(float(item.get("committed_micros") or 0) / 1e6 + cap_for_videos(again), 4)


def reset_for_resume(t: Any, job_id: str, video_ids: List[str], resumes: int, cap_usd: float, now: Optional[float] = None) -> None:
    """ONE UpdateItem: the failed videos are queued again with their own credit reference, the job is open again (no `settled`), and the resume lock is released. Conditional on the job being settled and failed or degraded."""
    names: Dict[str, str] = {"#s": "state", "#c": "cap_usd"}
    sets = ["#s = :q", "stage = :q", "resumes = :n", "#c = :cap", "last_start_at = :now", "credits_refunded = :refunded"]
    removes = ["settled", "finished_at", "error_code", "resume_lock"]
    vals: Dict[str, Any] = {":q": "queued", ":n": resumes, ":cap": Decimal(str(cap_usd)), ":now": now_iso(now), ":pre": True, ":ok1": "failed", ":ok2": "degraded"}
    row = get(t, job_id) or {}
    kept = sum(int(float((x or {}).get("refunded") or 0)) for k, x in (row.get("vids") or {}).items() if k not in video_ids)
    vals[":refunded"] = kept
    for i, vid in enumerate(video_ids):
        names[f"#v{i}"] = vid
        sets += [f"vids.#v{i}.#st = :queued", f"vids.#v{i}.stage = :q", f"vids.#v{i}.pct = :zero", f"vids.#v{i}.cref = :ref{i}", f"vids.#v{i}.resumed_from_sig = if_not_exists(vids.#v{i}.failure_sig, :none)"]
        removes += [f"vids.#v{i}.failure_code", f"vids.#v{i}.refunded", f"vids.#v{i}.failure_sig", f"vids.#v{i}.degraded"]
        vals[f":ref{i}"] = f"{job_id}~r{resumes}"
    names["#st"] = "status"
    vals[":queued"] = "queued"
    vals[":zero"] = 0
    vals[":none"] = ""
    t.update_item(Key={"job_id": job_id}, UpdateExpression="SET " + ", ".join(sets) + " REMOVE " + ", ".join(removes), ExpressionAttributeNames=names, ExpressionAttributeValues=vals,
                  ConditionExpression="settled = :pre AND (#s = :ok1 OR #s = :ok2)")
