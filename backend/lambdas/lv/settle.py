"""The end of a long-video job: refunds by the design's rules (once per video), the final state, the cost metric, and the sweeper for orphan reservations. Shared by the settle function (state machine, EventBridge, schedule) and
the API (cancel), so a cancelled job and a failed job are settled by the SAME code.

`run(t, job_id, cancelled=False)`: safe to run any number of times. Every refund is guarded twice: a conditional write of `vids.<video>.refunded` on the job row, and the launcher's own once-only marker `LVREF#<job>#<video>` (common/lv_credits.py),
so neither a re-run nor two settles at the same moment can return credits twice. The wallet knows a video's charge by `credit_ref` (the job id, or `<job>~r<n>` for the charge of a resume).

`sweep(t, ...)`: an EventBridge schedule (hourly) finds jobs that are still `queued` or `running` more than LV_SWEEP_HOURS (default 4: the machine times out at 3 hours) after their last start and have NO running execution
(the API died between the reservation and StartExecution, or a status event was lost), and settles them as failed: all credits back, once.
"""
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

from lv import credits as lvcredits, jobs

logger = logging.getLogger()
SWEEP_HOURS_DEFAULT = 4.0


def run(t: Any, job_id: str, cancelled: bool = False, emit: bool = True) -> Dict[str, Any]:
    row = jobs.get(t, job_id)
    if not row:
        return {"settled": False, "reason": "no such job"}
    if row.get("state") in jobs.TERMINAL_STATES and row.get("settled"):
        return {"settled": True, "state": row["state"], "again": True}
    cancelled = bool(cancelled or row.get("cancel_requested"))
    plan = jobs.settle_plan(row, cancelled=cancelled)
    refunded = 0
    for v in row.get("videos") or []:   # a video that did not finish is failed (or cancelled), whatever its last progress write said (a late write from a stage that was still running)
        st = (row.get("vids") or {}).get(v["video_id"]) or {}
        if st.get("status") not in ("done", "degraded", "failed", "cancelled"):
            if cancelled:
                jobs.set_video(t, job_id, v["video_id"], status="cancelled", stage="failed")
            else:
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
            out = lvcredits.settle(row["user_id"], jobs.credit_ref(job_id, v), r["video_id"], r["credits"], r["reason"])
            refunded += int(out.get("refunded") or 0)
        except Exception:   # noqa: BLE001 - logged for the owner: the marker is set, so a re-run does not double; the refund is then done by hand
            logger.exception("LV_REFUND_FAILED job=%s video=%s credits=%s", job_id, r["video_id"], r["credits"])
    after = jobs.get(t, job_id) or row
    marked = sum(int(float((x or {}).get("refunded") or 0)) for x in (after.get("vids") or {}).values())
    t.update_item(Key={"job_id": job_id}, UpdateExpression="SET #s = :s, stage = :g, settled = :t, finished_at = :f, credits_refunded = :r" + (", error_code = :e" if plan["error_code"] else ""),
                  ExpressionAttributeNames={"#s": "state"}, ExpressionAttributeValues={":s": plan["state"], ":g": "done" if plan["state"] in ("done", "degraded") else "failed", ":t": True, ":f": jobs.now_iso(), ":r": marked,
                                                                                       **({":e": plan["error_code"]} if plan["error_code"] else {})})
    row = jobs.get(t, job_id) or row
    if emit:
        emit_metrics(row, plan["state"])
    return {"settled": True, "state": plan["state"], "refunded": refunded, "refunds": plan["refunds"]}


def emit_metrics(row: Dict[str, Any], state: str) -> None:
    """CloudWatch Embedded Metric Format on stdout: the job's cost in USD (Transcribe at the assumed price, Bedrock, compute at the Lambda list price), its source minutes and credits, by stage and outcome. No API call, no IAM."""
    cost = float(row.get("committed_micros", 0)) / 1e6
    minutes = sum(float(v.get("minutes") or 0) for v in (row.get("videos") or []))
    doc = {"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": "VideoMK/LongVideo", "Dimensions": [["Stage"], ["Stage", "Outcome"]],
                                                                               "Metrics": [{"Name": "JobCostUSD", "Unit": "None"}, {"Name": "SourceMinutes", "Unit": "None"}, {"Name": "CreditsReserved", "Unit": "Count"}, {"Name": "Jobs", "Unit": "Count"}]}]},
           "Stage": os.environ.get("LV_STAGE", "qa"), "Outcome": state, "JobCostUSD": round(cost, 6), "SourceMinutes": round(minutes, 2), "CreditsReserved": int(row.get("credits") or 0), "Jobs": 1,
           "job_id": row.get("job_id"), "usd_transcribe": float(row.get("usd_transcribe_micros", 0)) / 1e6, "usd_bedrock": float(row.get("usd_bedrock_micros", 0)) / 1e6, "usd_compute": float(row.get("usd_compute_micros", 0)) / 1e6,
           "cap_usd": float(row.get("cap_usd", 0))}
    print(json.dumps(doc))


def job_id_of(event: Dict[str, Any]) -> Optional[str]:
    """The job id of a settle event: `job_id`, or the execution NAME of an EventBridge status change (`<job id>` for a start, `<job id>-r<n>` for a resume: the id is the first 36 characters)."""
    name = event.get("job_id") or (event.get("detail") or {}).get("name")
    return str(name)[:36] if name else None


def is_schedule(event: Any) -> bool:
    return isinstance(event, dict) and event.get("source") == "aws.events" and event.get("detail-type") == "Scheduled Event"


def _hours() -> float:
    try:
        return float(os.environ.get("LV_SWEEP_HOURS", SWEEP_HOURS_DEFAULT))
    except ValueError:
        return SWEEP_HOURS_DEFAULT


def sweep(t: Any, sfn: Any, now: Optional[float] = None, hours: Optional[float] = None) -> Dict[str, Any]:
    """Settle the jobs that nobody will: queued or running, last started more than `hours` ago, no running execution. -> {checked, swept: [job ids], running: n}."""
    from boto3.dynamodb.conditions import Attr
    n = time.time() if now is None else now
    cutoff = jobs.now_iso(n - 3600 * (_hours() if hours is None else hours))
    f = Attr("state").is_in(["queued", "running"]) & Attr("created_at").lt(cutoff) & Attr("settled").not_exists()
    kw: Dict[str, Any] = {"FilterExpression": f}
    items: List[Dict[str, Any]] = []
    while True:
        res = t.scan(**kw)
        items += res.get("Items", [])
        if "LastEvaluatedKey" not in res:
            break
        kw["ExclusiveStartKey"] = res["LastEvaluatedKey"]
    swept, running = [], 0
    for row in items:
        if str(row.get("last_start_at") or "") >= cutoff:   # restarted by a resume recently
            continue
        arn = row.get("execution_arn")
        if arn:
            try:
                if sfn.describe_execution(executionArn=arn).get("status") == "RUNNING":
                    running += 1
                    continue
            except Exception as e:   # noqa: BLE001
                if getattr(e, "response", {}).get("Error", {}).get("Code") != "ExecutionDoesNotExist":
                    logger.exception("LV_SWEEP_DESCRIBE_FAILED job=%s", row.get("job_id"))
                    continue
        else:   # reserved, never started (the API died in between): the reason the person sees is the temporary kind
            for v in row.get("videos") or []:
                try:
                    jobs.set_video(t, row["job_id"], v["video_id"], status="failed", stage="failed", failure_code="START_FAILED")
                except Exception:   # noqa: BLE001
                    pass
        out = run(t, row["job_id"])
        logger.warning("LV_SWEPT job=%s state=%s refunded=%s", row["job_id"], out.get("state"), out.get("refunded"))
        swept.append(row["job_id"])
    return {"checked": len(items), "swept": swept, "running": running}
