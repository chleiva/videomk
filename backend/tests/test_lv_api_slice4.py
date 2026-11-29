"""Long-video slice 4, the API: the daily limit per person, the plain sentence for free credits that cannot be spent, cancel (stops the execution, refunds what is unfinished once, deletes the originals when asked), resume (only
temporary failures, charged again under its own charge id, chunk results reused by the same stages), and the multipart upload for files over 5 GB. The launcher and Step Functions are fakes; moto S3 and DynamoDB."""
import json

import pytest

import lv_api as A
from common import failure_kinds
from lv import credits as lvcredits, jobs, settle as lvsettle
from tests.test_lv_api import BUCKET, RID, UP, USER, api, call, ev, facts  # noqa: F401  (the fixture and helpers of the slice-3 API tests)


def start(rid=RID, **body):
    return call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": rid, **body})


def fail_video(api, jid, code="States.TaskFailed", sig="sig-a"):
    api.s3.put_object(Bucket=BUCKET, Key=f"orig/{USER}/{UP}", Body=b"x" * 2000)      # the original is still stored (7 days)
    jobs.set_video(api.t, jid, "v1", status="failed", stage="failed", failure_code=code, failure_sig=sig)
    return lvsettle.run(api.t, jid)


# ------------------------------------------------------------------------------------------------ the daily limit
def test_the_daily_limit_is_per_person_counts_started_jobs_only_and_is_friendly(api, monkeypatch):
    monkeypatch.setenv("LV_JOBS_PER_DAY", "2")
    assert start("request-0000001")[0] == 202 and start("request-0000002")[0] == 202
    st, b = start("request-0000003")
    assert st == 429 and b["code"] == "daily_limit" and b["limit"] == 2 and "2 long summaries today" in b["message"] and "tomorrow" in b["message"] and b["resets_at"].endswith("T00:00:00Z")
    assert jobs.get(api.t, jobs.job_id_for(USER, "request-0000003")) is None and len(api.sf.started) == 2 and [c[0] for c in api.la.calls] == ["reserve", "reserve"]      # no job, no charge
    assert start("request-0000001")[0] == 200                                    # a repeated request is the first job: it does not count again
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000009"}, user="another-person")
    assert st == 202                                                             # the limit is per person
    es = A.handler({**ev("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000004"}), "headers": {"x-locale": "es"}})
    assert es["statusCode"] == 429 and "límite diario" in json.loads(es["body"])["message"]


def test_a_start_that_is_refused_or_cannot_start_does_not_use_up_the_day(api, monkeypatch):
    monkeypatch.setenv("LV_JOBS_PER_DAY", "1")
    api.la.reserve_answer = {"ok": False, "code": "insufficient_credits", "balance": 0, "needed": 3}
    assert start("request-0000001")[0] == 402
    api.la.reserve_answer = None
    api.sf.fail = RuntimeError("states down")
    assert start("request-0000002")[0] == 500
    api.sf.fail = None
    assert start("request-0000003")[0] == 202                                    # the one allowed job of the day is still free
    assert start("request-0000004")[0] == 429


def test_the_default_limit_is_ten_jobs_a_day(api):
    assert jobs.jobs_per_day() == 10


# ------------------------------------------------------------------------------------------------ free credits that cannot be spent
def test_free_credits_that_cannot_be_spent_get_a_plain_sentence_not_arithmetic(api):
    api.la.reserve_answer = {"ok": False, "code": "free_not_available", "reason": "no_context", "balance": 0, "needed": 1}
    st, b = start()
    assert st == 402 and b["code"] == "free_not_available" and b["message"] == "Free credits cannot be used for long-video summaries on this account or device. You can choose a plan to summarize long videos."
    assert "credits and you have" not in b["message"] and jobs.get(api.t, jobs.job_id_for(USER, RID)) is None and api.sf.started == []
    api.la.reserve_answer = {"ok": False, "code": "free_not_available", "reason": "web", "balance": 0, "needed": 1}
    st, b = start("request-0000002")
    assert st == 402 and b["message"].startswith("Free credits are used in the VideoMK app")


# ------------------------------------------------------------------------------------------------ cancel
def test_cancel_stops_the_execution_refunds_what_is_unfinished_once_and_can_delete_the_originals(api):
    st, b = start()
    jid = b["id"]
    assert b["can_cancel"] is True
    api.s3.put_object(Bucket=BUCKET, Key=f"orig/{USER}/{UP}", Body=b"x" * 2000)
    st, c = call("POST /long-videos/{id}/cancel", {"delete_originals": True}, path={"id": jid})
    assert st == 200 and c["status"] == "cancelled" and c["credits"] == {"reserved": 3, "refunded": 3, "charged": 0} and c["progress"][0]["status"] == "cancelled" and "can_cancel" not in c
    assert c["user_message"] == "This summary was cancelled. The credits for the parts that were not finished were returned." and c["originals_deleted"] == 1
    assert api.sf.stopped == [f"arn:aws:states:us-west-2:123456789012:stateMachine:lv:{jid}"] and api.la.settled == [(jid, "v1", 3, "cancelled")]
    assert "Contents" not in api.s3.list_objects_v2(Bucket=BUCKET, Prefix=f"orig/{USER}/")
    st, again = call("POST /long-videos/{id}/cancel", {}, path={"id": jid})
    assert st == 409 and again["code"] == "not_running" and len(api.la.settled) == 1                       # nothing is refunded twice
    lvsettle.run(api.t, jid)                                                                                # the EventBridge ABORTED event runs settle later: still once
    assert len(api.la.settled) == 1 and jobs.get(api.t, jid)["state"] == "cancelled"


def test_a_late_stage_cannot_reopen_a_cancelled_job(api):
    jid = start()[1]["id"]
    call("POST /long-videos/{id}/cancel", {}, path={"id": jid})
    jobs.progress(api.t, jid, "v1", "timeline")                                                           # a stage that was still running when the execution was stopped
    with pytest.raises(Exception):
        jobs.set_video(api.t, jid, "v1", _unless=jobs.NOT_CLOSED, stage="done", status="done")             # and the result writer
    row = jobs.get(api.t, jid)
    assert row["state"] == "cancelled" and row["vids"]["v1"]["status"] == "cancelled"


def test_cancel_keeps_the_videos_that_finished_and_refunds_the_others(api):
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}, {"upload_id": UP}], "client_request_id": RID})
    jid = b["id"]
    jobs.set_video(api.t, jid, "v1", status="done", stage="done", pct=100)
    st, c = call("POST /long-videos/{id}/cancel", {}, path={"id": jid})
    assert st == 200 and c["status"] == "cancelled" and api.la.settled == [(jid, "v2", 3, "cancelled")] and c["credits"]["charged"] == 3       # v1 stays charged: it was delivered


def test_cancel_is_the_persons_own_and_a_finished_job_has_nothing_to_cancel(api):
    jid = start()[1]["id"]
    assert call("POST /long-videos/{id}/cancel", {}, path={"id": jid}, user="someone-else")[0] == 404 and call("POST /long-videos/{id}/cancel", {}, path={"id": "nope"})[0] == 404
    jobs.set_video(api.t, jid, "v1", status="done", stage="done", pct=100)
    jobs.set_job(api.t, jid, state="done", stage="done", settled=True)
    st, b = call("POST /long-videos/{id}/cancel", {}, path={"id": jid})
    assert st == 409 and b["code"] == "not_running" and "already finished" in b["message"] and api.la.settled == []
    api.s3.put_object(Bucket=BUCKET, Key=f"orig/{USER}/{UP}", Body=b"x" * 2000)
    st, b = call("POST /long-videos/{id}/cancel", {"delete_originals": True}, path={"id": jid})
    assert st == 200 and b["status"] == "done" and b["originals_deleted"] == 1 and api.la.settled == []     # the finished job keeps its result; only the originals go


# ------------------------------------------------------------------------------------------------ resume
@pytest.fixture
def recovery(monkeypatch):
    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    monkeypatch.setenv("MAX_VIDEO_RESUMES", "2")


def resume(jid, **kw):
    return call("POST /long-videos/{id}/resume", {}, path={"id": jid}, **kw)


def test_a_temporary_failure_says_continue_and_resume_charges_again_and_reuses_the_stored_chunks(api, recovery):
    jid = start()[1]["id"]
    api.t.update_item(Key={"job_id": jid}, UpdateExpression="SET committed_micros = :m", ExpressionAttributeValues={":m": 200_000})     # USD 0.20 was spent by the first run
    out = fail_video(api, jid)
    assert out["state"] == "failed" and api.la.settled == [(jid, "v1", 3, "failed")]
    st, g = call("GET /long-videos/{id}", path={"id": jid})
    assert g["can_retry"] is True and g["retry_kind"] == "continue" and "picks up where it stopped" in g["user_message"] and g["credits"] == {"reserved": 3, "refunded": 3, "charged": 0}
    api.api_started = len(api.sf.started)
    st, r = resume(jid)
    assert st == 202 and r["status"] == "queued" and r["resumed"] is True and r["credits"]["refunded"] == 0 and r["progress"][0]["status"] == "queued"
    assert api.la.calls[-1] == ("reserve", f"{jid}~r1")                                  # a charge of its own: the first charge already has its refund marker
    arn, name, inp = api.sf.started[-1]
    assert name == f"{jid}-r1" and inp["videos"] == [{"video_id": "v1", "key": f"orig/{USER}/{UP}", "credits": 3}] and inp["job_id"] == jid and inp["cap_usd"] == pytest.approx(0.20 + 0.05 + 0.025 * 12)
    row = jobs.get(api.t, jid)
    assert row["state"] == "queued" and int(row["resumes"]) == 1 and "settled" not in row and "resume_lock" not in row and row["vids"]["v1"]["cref"] == f"{jid}~r1" and row["vids"]["v1"]["resumed_from_sig"] == "sig-a"
    assert resume(jid)[0] == 409                                                          # running again: nothing to continue
    # it fails again, for another reason: refunded under the resume's own charge id
    fail_video(api, jid, sig="sig-b")
    assert api.la.settled[-1] == (f"{jid}~r1", "v1", 3, "failed") and len(api.la.settled) == 2


def test_the_same_error_after_a_resume_and_the_resumes_used_up_are_terminal(api, recovery):
    jid = start()[1]["id"]
    fail_video(api, jid, sig="same")
    assert resume(jid)[0] == 202
    fail_video(api, jid, sig="same")                                                      # the resume ran the same step and it failed the same way
    st, b = resume(jid)
    assert st == 409 and b["code"] == "not_retryable" and b["can_retry"] is False and "do not need to do anything" in b["message"] and len(api.sf.started) == 2
    api.t.update_item(Key={"job_id": jid}, UpdateExpression="SET resumes = :n", ExpressionAttributeValues={":n": 2})
    api.t.update_item(Key={"job_id": jid}, UpdateExpression="SET vids.v1.failure_sig = :s", ExpressionAttributeValues={":s": "other"})
    assert jobs.resumable_videos(jobs.get(api.t, jid)) == []                              # MAX_VIDEO_RESUMES = 2 reached


def test_a_terminal_failure_or_a_running_job_cannot_be_resumed_and_nothing_is_charged(api, recovery):
    jid = start()[1]["id"]
    assert resume(jid)[0] == 409 and len(api.la.calls) == 1                               # still running
    fail_video(api, jid, code="LvUnreadable")
    st, b = resume(jid)
    assert st == 409 and b["code"] == "not_retryable" and b["retry_kind"] == "edit" and "could not read" in b["message"] and len(api.la.calls) == 1 and len(api.sf.started) == 1
    assert resume(jid, user="someone-else")[0] == 404


def test_resume_needs_the_credits_and_the_original_and_unlocks_when_it_cannot_go_on(api, recovery):
    jid = start()[1]["id"]
    fail_video(api, jid)
    api.s3.put_object(Bucket=BUCKET, Key=f"orig/{USER}/{UP}", Body=b"x" * 2000)
    api.la.reserve_answer = {"ok": False, "code": "insufficient_credits", "balance": 1, "needed": 3}
    st, b = resume(jid)
    assert st == 402 and b["code"] == "insufficient_credits" and "resume_lock" not in jobs.get(api.t, jid) and jobs.get(api.t, jid)["state"] == "failed"
    api.la.reserve_answer = None
    api.s3.delete_object(Bucket=BUCKET, Key=f"orig/{USER}/{UP}")
    n = len(api.la.calls)
    st, b = resume(jid)
    assert st == 409 and b["code"] == "source_missing" and "no longer stored" in b["message"] and len(api.la.calls) == n and "resume_lock" not in jobs.get(api.t, jid)
    api.s3.put_object(Bucket=BUCKET, Key=f"orig/{USER}/{UP}", Body=b"x" * 2000)
    assert resume(jid)[0] == 202                                                          # the lock was released: it works once the original is back


def test_a_resume_that_cannot_start_returns_its_new_charge_at_once(api, recovery):
    jid = start()[1]["id"]
    fail_video(api, jid)
    api.s3.put_object(Bucket=BUCKET, Key=f"orig/{USER}/{UP}", Body=b"x" * 2000)
    api.sf.fail = RuntimeError("states down")
    st, b = resume(jid)
    assert st == 500 and b["code"] == "start_failed"
    assert api.la.settled[-1] == (f"{jid}~r1", "v1", 3, "failed") and jobs.get(api.t, jid)["state"] == "failed" and jobs.get(api.t, jid)["settled"] is True


def test_the_job_name_of_an_execution_status_event_maps_back_to_the_job():
    assert lvsettle.job_id_of({"detail": {"name": "0b7f5d2e-3a41-4c68-9f4e-6d2c1a8b7e90-r2"}}) == "0b7f5d2e-3a41-4c68-9f4e-6d2c1a8b7e90"
    assert lvsettle.job_id_of({"job_id": "0b7f5d2e-3a41-4c68-9f4e-6d2c1a8b7e90"}) == "0b7f5d2e-3a41-4c68-9f4e-6d2c1a8b7e90" and lvsettle.job_id_of({}) is None


# ------------------------------------------------------------------------------------------------ multipart upload
def test_a_file_over_5_gb_gets_a_multipart_slot_with_signed_part_urls(api):
    gb = 1024 ** 3
    st, b = call("POST /long-videos/upload-slot", {"size_bytes": 6 * gb, "content_type": "video/mp4"})
    assert st == 201 and "upload" not in b and b["multipart"] == {"part_size_bytes": 64 * 1024 ** 2, "parts": 96, "max_urls_per_call": 50, "url_expires_in": 3600} and b["max_bytes"] == 6 * gb
    uid = b["upload_id"]
    row = jobs.get(api.t, f"UP#{USER}#{uid}")
    assert row["parts"] == 96 and row["key"] == f"orig/{USER}/{uid}" and row["ttl"] > 0 and "UploadId" not in json.dumps(b) and row["s3_upload_id"] not in json.dumps(b)    # the person never handles the S3 upload id
    st, p = call("POST /long-videos/upload-slot/parts", {"upload_id": uid, "part_numbers": [1, 2, 96]})
    assert st == 200 and [u["part_number"] for u in p["urls"]] == [1, 2, 96] and all(u["url"].startswith("https://") and "partNumber=" in u["url"] and "uploadId=" in u["url"] for u in p["urls"])
    for bad in ([0], [97], [1, 1], list(range(1, 52)), [], "x", [True]):
        assert call("POST /long-videos/upload-slot/parts", {"upload_id": uid, "part_numbers": bad})[0] == 400
    assert call("POST /long-videos/upload-slot/parts", {"upload_id": uid, "part_numbers": [1]}, user="someone-else")[0] == 400       # not their upload
    assert call("POST /long-videos/upload-slot", {"size_bytes": 21 * gb, "content_type": "video/mp4"})[0] == 413
    st, b = call("POST /long-videos/upload-slot", {"size_bytes": 80_000_000, "content_type": "video/mp4", "multipart": True})
    assert st == 201 and b["multipart"]["parts"] == 2                                      # a small file may ask for it too (a flaky link)


def test_complete_closes_the_multipart_upload_and_the_file_is_an_ordinary_upload_id(api, monkeypatch):
    monkeypatch.setattr(A, "MULTIPART_PART_BYTES", 5 * 1024 ** 2)
    size = 11 * 1024 ** 2
    st, b = call("POST /long-videos/upload-slot", {"size_bytes": size, "content_type": "video/mp4", "multipart": True})
    uid, n = b["upload_id"], b["multipart"]["parts"]
    assert st == 201 and n == 3
    row = jobs.get(api.t, f"UP#{USER}#{uid}")
    etags = []
    for i, ln in enumerate((5 * 1024 ** 2, 5 * 1024 ** 2, 1024 ** 2), 1):
        etags.append(api.s3.upload_part(Bucket=BUCKET, Key=row["key"], UploadId=row["s3_upload_id"], PartNumber=i, Body=b"v" * ln)["ETag"])
    bad = [{"part_number": i + 1, "etag": e} for i, e in enumerate(etags)]
    assert call("POST /long-videos/upload-slot/complete", {"upload_id": uid, "parts": bad[:2]})[0] == 400                 # a part missing
    assert call("POST /long-videos/upload-slot/complete", {"upload_id": uid, "parts": [{"part_number": 1, "etag": '"x"'}, bad[1], bad[2]]})[0] == 400   # a wrong ETag
    st, done = call("POST /long-videos/upload-slot/complete", {"upload_id": uid, "parts": list(reversed(bad))})           # any order: sorted by part number
    assert st == 200 and done == {"upload_id": uid, "size_bytes": size, "kept_days": 7}
    assert api.s3.head_object(Bucket=BUCKET, Key=f"orig/{USER}/{uid}")["ContentLength"] == size and jobs.get(api.t, f"UP#{USER}#{uid}") is None
    assert call("POST /long-videos/upload-slot/complete", {"upload_id": uid, "parts": bad})[0] == 400                     # closed: nothing more to complete
