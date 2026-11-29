"""Long-video slice 3: the consumer API function (lambdas/lv_api.py) on moto: quote, upload slot, start (idempotent, credits before the execution, refunded when the execution cannot start), status with eta and failure fields,
ownership, the kill switch. The launcher is a fake with the same three answers; no AWS, no network, no cost."""
import json

import boto3
import pytest
from moto import mock_aws

import lv_api as A
from common import ops_switches
from lv import credits as lvcredits, jobs

BUCKET, TABLE, SM = "lv-api-bucket", "lv-api-jobs", "arn:aws:states:us-west-2:123456789012:stateMachine:lv"
USER = "user-1"
RID = "client-request-0001"
UP = "a" * 32 + ".mp4"


class FakeSfn:
    def __init__(self):
        self.started, self.fail = [], None

    def start_execution(self, stateMachineArn, name, input):
        if self.fail:
            raise self.fail
        self.started.append((stateMachineArn, name, json.loads(input)))
        return {"executionArn": f"{stateMachineArn}:{name}"}

    stopped = None

    def stop_execution(self, executionArn, error="", cause=""):
        self.stopped = (self.stopped or []) + [executionArn]
        return {}


class FakeLauncher:
    def __init__(self):
        self.calls, self.reserve_answer, self.settled = [], None, []

    def quote(self, user, videos, tz=None, client=None):
        from lv import pricing
        q = pricing.quote(videos, plan="pro")
        self.calls.append(("quote", len(videos)))
        return {"ok": True, "plan": "pro", "quote": q, "balance": 12, "unlimited": False, "enough_credits": q["credits"] <= 12}

    def reserve(self, user, job, videos, ctx=None, tz=None, client=None):
        from lv import pricing
        self.calls.append(("reserve", job))
        if self.reserve_answer:
            return self.reserve_answer
        return {"ok": True, "credits": sum(pricing.credits_for(v["minutes"]) for v in videos), "plan": "pro"}

    def settle(self, user, job, vid, credits, reason, client=None):
        self.settled.append((job, vid, credits, reason))
        return {"ok": True, "refunded": credits}


def facts(minutes=12.0, **kw):
    return {"key": f"orig/{USER}/{UP}", "size_bytes": 5_000_000, "minutes": minutes, "has_audio": True, "width": 1920, "height": 1080, "codec": "h264", "bit_depth": 8, "cls": "1080p_h264", **kw}


@pytest.fixture
def api(monkeypatch):
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-west-2")
        s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        db = boto3.resource("dynamodb", region_name="us-west-2")
        db.create_table(TableName=TABLE, KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        monkeypatch.setenv("LV_BUCKET", BUCKET)
        monkeypatch.setenv("LV_JOBS_TABLE", TABLE)
        monkeypatch.setenv("STATE_MACHINE_ARN", SM)
        A._clients.clear()
        sf, la = FakeSfn(), FakeLauncher()
        A._clients.update({"s3": s3, "sfn": sf, "table": db.Table(TABLE)})
        monkeypatch.setattr(lvcredits, "quote_check", la.quote)
        monkeypatch.setattr(lvcredits, "reserve", la.reserve)
        monkeypatch.setattr(lvcredits, "settle", la.settle)
        monkeypatch.setattr(A, "probe_upload", lambda user, uid: facts())
        ops_switches.set_state({})
        out = type("E", (), {})()
        out.s3, out.sf, out.la, out.t = s3, sf, la, db.Table(TABLE)
        yield out
        A._clients.clear()
        ops_switches.set_state(None)


def ev(route, body=None, user=USER, headers=None, path=None):
    return {"routeKey": route, "body": json.dumps(body) if body is not None else None, "headers": headers or {}, "pathParameters": path or {},
            "requestContext": {"authorizer": {"jwt": {"claims": {"sub": user}}}} if user else {}}


def call(route, body=None, **kw):
    r = A.handler(ev(route, body, **kw))
    return r["statusCode"], (json.loads(r["body"]) if r["body"] else None)


def test_quote_gives_credits_plan_balance_and_how_long_never_a_cost(api):
    st, b = call("POST /long-videos/quote", {"videos": [{"minutes": 12, "width": 3840, "height": 2160, "codec": "hevc", "bit_depth": 10}, {"minutes": 4.9}]})
    assert st == 200 and b["credits"] == 4 and [v["credits"] for v in b["videos"]] == [3, 1] and b["ok"] is True and b["plan"] == "pro" and b["max_video_minutes"] == 30 and b["balance"] == 12 and b["enough_credits"] is True
    assert b["eta_seconds_p50"] > 0 and b["eta_seconds_p90"] > b["eta_seconds_p50"] and "minutes" in b["eta_note"]
    text = json.dumps(b).lower()
    assert "usd" not in text and "margin" not in text and "revenue" not in text and "est_" not in text       # no cost figure ever leaves the API
    st, b = call("POST /long-videos/quote", {"videos": [{"minutes": 32}]})
    assert st == 200 and b["ok"] is False and "30" in b["issues"][0] and b["max_video_minutes"] == 30 and b["max_video_minutes_allowed"] == 31.5       # a plan limit is shown; the app decides what to offer
    assert call("POST /long-videos/quote", {"videos": []})[0] == 400 and call("POST /long-videos/quote", {"videos": [{"minutes": "x"}]})[0] == 400 and call("POST /long-videos/quote", {"videos": [{"upload_id": "../x"}]})[0] == 400


def test_a_4k_two_hour_video_is_never_blocked_it_is_priced_and_says_it_takes_long(api, monkeypatch):
    from lv import eta
    monkeypatch.setattr(eta, "LONG_FROM_S", 240)        # the live median of a 2-hour job is only a few minutes: the note is switched by this one constant (R213: 300 -> 240, the 4K median is now 276 s with all 13 chunks in one wave)
    st, b = call("POST /long-videos/quote", {"videos": [{"minutes": 120, "width": 3840, "height": 2160, "codec": "hevc", "bit_depth": 10}]})
    assert st == 200 and b["credits"] == 24 and b["eta_long"] is True and "You can leave" in b["eta_note"]


def test_upload_slot_is_a_signed_post_under_the_persons_prefix(api):
    st, b = call("POST /long-videos/upload-slot", {"size_bytes": 80_000_000, "content_type": "video/mp4"})
    assert st == 201 and b["upload"]["url"] and b["upload"]["fields"]["key"] == f"orig/{USER}/{b['upload_id']}" and b["upload_id"].endswith(".mp4") and b["kept_days"] == 7
    assert call("POST /long-videos/upload-slot", {"size_bytes": 80_000_000, "content_type": "image/png"})[0] == 400
    assert call("POST /long-videos/upload-slot", {"size_bytes": 21 * 1024 ** 3, "content_type": "video/mp4"})[0] == 413      # over 20 GB; 5 to 20 GB is the multipart flow (test_lv_api_slice4.py)


def test_start_reserves_then_starts_one_execution_named_by_the_job(api):
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "prompt": "the key moments", "client_request_id": RID, "target_seconds": 90})
    assert st == 202 and b["status"] == "queued" and b["credits"] == {"reserved": 3, "refunded": 0, "charged": 3} and b["eta_seconds_p50"] > 0
    assert [c[0] for c in api.la.calls] == ["reserve"]
    arn, name, inp = api.sf.started[0]
    assert arn == SM and name == b["id"] == jobs.job_id_for(USER, RID)
    assert inp["videos"] == [{"video_id": "v1", "key": f"orig/{USER}/{UP}", "credits": 3}] and inp["prompt"] == "the key moments" and inp["target_s"] == 90 and inp["render"] is True and inp["cap_usd"] == pytest.approx(0.05 + 0.025 * 12)
    row = jobs.get(api.t, b["id"])
    assert row["execution_arn"].endswith(name) and row["user_id"] == USER and "charge" not in row
    # the same request again (a double tap, an app retry): the first job, nothing is charged or started twice
    st2, b2 = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID})
    assert st2 == 200 and b2["id"] == b["id"] and b2["duplicate"] is True and len(api.sf.started) == 1 and len(api.la.calls) == 1
    # the Idempotency-Key header works the same
    st3, b3 = call("POST /long-videos", {"videos": [{"upload_id": UP}]}, headers={"Idempotency-Key": "header-key-0002"})
    assert st3 == 202 and b3["id"] != b["id"]
    assert call("POST /long-videos", {"videos": [{"upload_id": UP}]})[0] == 400      # no request id: refused, nothing charged
    assert len(api.la.calls) == 2


def test_refusals_charge_nothing_and_leave_no_job(api):
    api.la.reserve_answer = {"ok": False, "code": "insufficient_credits", "balance": 1, "needed": 3}
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID})
    assert st == 402 and b["code"] == "insufficient_credits" and b["needed"] == 3 and api.sf.started == [] and jobs.get(api.t, jobs.job_id_for(USER, RID)) is None
    api.la.reserve_answer = {"ok": False, "code": "plan_limit", "plan": "pro", "max_minutes": 30, "issues": ["x"]}
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "client-request-0002"})
    assert st == 403 and b["code"] == "plan_limit" and "30 minutes" in b["message"] and b["max_video_minutes"] == 30 and api.sf.started == []
    api.la.reserve_answer = None

    def boom(*a, **k):
        raise lvcredits.CreditsUnavailable("old launcher")
    api.la.reserve = boom
    lvcredits.reserve = boom
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "client-request-0003"})
    assert st == 503 and b["code"] == "not_ready" and api.sf.started == [] and jobs.get(api.t, jobs.job_id_for(USER, "client-request-0003")) is None


def test_when_the_execution_cannot_start_the_credits_go_back_at_once(api):
    api.sf.fail = RuntimeError("states down")
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID})
    assert st == 500 and b["code"] == "start_failed"
    assert api.la.settled == [(jobs.job_id_for(USER, RID), "v1", 3, "failed_to_start")]
    row = jobs.get(api.t, b["id"])
    assert row["state"] == "failed" and row["error_code"] == "START_FAILED" and int(row["credits_refunded"]) == 3


def test_kill_switch_and_auth(api):
    ops_switches.set_state({"stop_long_video": True})
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID})
    assert st == 503 and b["code"] == "paused" and api.la.calls == []
    assert call("POST /long-videos/quote", {"videos": [{"minutes": 5}]}, user=None)[0] == 401


def test_status_is_the_persons_own_with_progress_eta_failure_and_signed_result_links(api):
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID})
    jid = b["id"]
    jobs.progress(api.t, jid, "v1", "chunks")
    st, g = call("GET /long-videos/{id}", path={"id": jid})
    assert st == 200 and g["status"] == "running" and g["stage"] == "chunks" and g["progress"] == [{"video_id": "v1", "stage": "chunks", "pct": 15, "status": "running"}] and g["eta_seconds"] >= 60
    assert call("GET /long-videos/{id}", path={"id": jid}, user="someone-else")[0] == 404 and call("GET /long-videos/{id}", path={"id": "nope"})[0] == 404
    # done: signed links, no keys
    api.s3.put_object(Bucket=BUCKET, Key=f"res/{jid}/v1/result.json", Body=b"{}")
    api.s3.put_object(Bucket=BUCKET, Key=f"res/{jid}/v1/summary.mp4", Body=b"x")
    jobs.set_video(api.t, jid, "v1", status="done", stage="done", pct=100, result_key=f"res/{jid}/v1/result.json", output_key=f"res/{jid}/v1/summary.mp4")
    jobs.set_job(api.t, jid, state="done", stage="done", settled=True)
    st, g = call("GET /long-videos/{id}", path={"id": jid})
    r = g["result"]["videos"][0]
    assert g["status"] == "done" and "eta_seconds" not in g and r["summary_video_url"].startswith("https://") and "Signature" in r["result_url"] and g["result"]["kept_days"] == 30
    assert f"orig/{USER}" not in json.dumps(g) and '"charge"' not in json.dumps(g) and "execution" not in json.dumps(g)
    # failed: the person is told what happened and whether they were charged
    jobs.set_job(api.t, jid, state="failed", error_code="LvPlanLimit", credits_refunded=3)
    st, g = call("GET /long-videos/{id}", path={"id": jid})
    assert g["status"] == "failed" and g["can_retry"] is False and g["retry_kind"] == "edit" and "longer than your plan allows" in g["user_message"] and "You were not charged" in g["user_message"]
    jobs.set_job(api.t, jid, error_code="CostHardCapExceeded")
    st, g = call("GET /long-videos/{id}", path={"id": jid})
    assert g["can_retry"] is False and g["retry_kind"] == "none" and "more processing" in g["user_message"]
    jobs.set_job(api.t, jid, error_code="ThrottlingException")
    st, g = call("GET /long-videos/{id}", path={"id": jid})
    assert g["can_retry"] is True and g["retry_kind"] == "try_again"      # a transient stop: send it again (a NEW job: this one was refunded)
    es = A.handler({**ev("GET /long-videos/{id}", path={"id": jid}), "headers": {"x-locale": "es"}})
    assert json.loads(es["body"])["user_message"].startswith("Algo salió mal")      # the person's language (X-Locale)


def test_the_facts_of_an_upload_are_read_where_it_lies(api, monkeypatch, tmp_path):
    from tests import lv_helpers as V
    p = V.concat_video(str(tmp_path / "x.mp4"), audio=True)
    key = f"orig/{USER}/{UP}"
    api.s3.upload_file(p, BUCKET, key)
    monkeypatch.undo()    # the real probe_upload
    A._clients.update({"s3": api.s3})
    monkeypatch.setenv("LV_BUCKET", BUCKET)
    monkeypatch.setattr(A, "source_url", lambda k: p)
    f = A.probe_upload(USER, UP)
    assert f["key"] == key and f["has_audio"] is True and abs(f["minutes"] - 28 / 60) < 0.02 and f["cls"] == "720p_h264"
    with pytest.raises(LookupError):
        A.probe_upload(USER, "b" * 32 + ".mp4")
