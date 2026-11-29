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


def set_video(t: Any, job_id: str, video_id: str, **fields: Any) -> None:
    """Progress of one video: `stage`, `pct`, `status`, ... written under vids.<video_id> only (parallel videos never overwrite each other)."""
    names = {"#v": video_id, **{f"#f{i}": k for i, k in enumerate(fields)}}
    values = {f":x{i}": (Decimal(str(v)) if isinstance(v, float) else v) for i, v in enumerate(fields.values())}
    t.update_item(Key={"job_id": job_id}, UpdateExpression="SET " + ", ".join(f"vids.#v.#f{i} = :x{i}" for i in range(len(fields))), ExpressionAttributeNames=names, ExpressionAttributeValues=values,
                  ConditionExpression="attribute_exists(job_id)")


def set_job(t: Any, job_id: str, **fields: Any) -> None:
    names = {f"#f{i}": k for i, k in enumerate(fields)}
    values = {f":x{i}": (Decimal(str(v)) if isinstance(v, float) else v) for i, v in enumerate(fields.values())}
    t.update_item(Key={"job_id": job_id}, UpdateExpression="SET " + ", ".join(f"#f{i} = :x{i}" for i in range(len(fields))), ExpressionAttributeNames=names, ExpressionAttributeValues=values,
                  ConditionExpression="attribute_exists(job_id)")


def progress(t: Any, job_id: str, video_id: str, stage: str, pct: Optional[int] = None) -> None:
    """Best effort: a failure to write progress never fails the stage."""
    try:
        set_video(t, job_id, video_id, stage=stage, pct=STAGE_PCT.get(stage, 0) if pct is None else pct, status="running")
        set_job(t, job_id, state="running", stage=stage)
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


def failure_fields(item: Dict[str, Any], locale: Optional[str] = None) -> Dict[str, Any]:
    """`can_retry`, `retry_kind`, `user_message` of a failed job, from the SAME table as a failed video (common/failure_kinds.py): a terminal code (plan limit, unreadable file, original gone, cost cap) is never
    retryable and the person is told what happened, what to do and whether they were charged. `retry_kind` "try_again" means: send the same request again (a NEW job; this one was refunded)."""
    code = failure_kinds.clean_code(item.get("error_code"))
    charged = int(_num(item.get("credits") or 0)) - int(_num(item.get("credits_refunded") or 0))
    v = failure_kinds.verdict({"status": "FAILED", "failure_code": code, "retries": 0, "resumes": 0})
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
    if state == "degraded" or any(p["status"] == "degraded" for p in prog):
        out["degraded"] = True
        out["user_message"] = out.get("user_message") or i18n.t("lv.degraded", locale)
    return out


# ------------------------------------------------------------------------------------------------ settle rules (design section 2)

def settle_plan(item: Dict[str, Any]) -> Dict[str, Any]:
    """What the job's end does to the credits, from the row (pure). A video that failed: all its credits back. A degraded video: half back, rounded down. A done video: nothing. The job state: all done -> done; none done -> failed; else degraded.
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
        else:   # failed, or never finished: refunded in full
            statuses.append("failed")
            err = err or st.get("failure_code") or "States.TaskFailed"
            if credits > 0:
                refunds.append({"video_id": v["video_id"], "credits": credits, "reason": "failed"})
    if statuses and all(s == "done" for s in statuses):
        state = "done"
    elif statuses and all(s == "failed" for s in statuses):
        state = "failed"
    else:
        state = "degraded"
    return {"state": state, "refunds": refunds, "error_code": err if state != "done" else None}


def cap_for_videos(videos: List[Dict[str, Any]]) -> float:
    """The job's hard cost cap: 0.05 + 0.04 per source minute of the whole job (design section 7, lv.pricing.job_cap_usd)."""
    return pricing.job_cap_usd(sum(float(v["minutes"]) for v in videos))
