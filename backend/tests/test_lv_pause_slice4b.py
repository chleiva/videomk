"""Long-video slice 4b: the account-level safety pause (3 standard stops in 24 h) also blocks STARTING and RESUMING a long video. The rule is the normal create flow's own (common/intake.paused ->
common/safety.account_state, same table, same thresholds); the stops of the long-video safety stage are recorded in that table, so they count. moto only: fake launcher, fake Step Functions, fake safety verdicts. USD 0.00."""
import json
import time

import boto3
import pytest

import lv_api as A
from common import intake, safety
from lv import jobs
from tests.test_lv_api import BUCKET, RID, UP, USER, api, call, ev, facts  # noqa: F401  (fixture and helpers)
from tests.test_lv_api_slice4 import fail_video, recovery, resume, start  # noqa: F401
from tests.test_lv_handlers import USER as H_USER, env, video  # noqa: F401  (the stage fixtures: used by the stage test below)

CATEGORY = "hate_harassment"      # a standard (not zero-tolerance) category


def make_tables(monkeypatch):
    """The main stack's stop table (SAFETY_TABLE) and the staff flags table (FLAGS_TABLE, `safety:<sub>` items), in the moto of the running fixture."""
    db = boto3.resource("dynamodb", region_name="us-west-2")
    db.create_table(TableName="SafetyT", KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "ts", "KeyType": "RANGE"}],
                    AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "ts", "AttributeType": "N"}], BillingMode="PAY_PER_REQUEST")
    db.create_table(TableName="Flags", KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    monkeypatch.setenv("SAFETY_TABLE", "SafetyT")


@pytest.fixture
def stops(monkeypatch):
    """The main stack's stop table, in the moto of the `api` fixture (the lv API reads it through SAFETY_TABLE)."""
    make_tables(monkeypatch)
    assert safety.severity(CATEGORY) == safety.STANDARD


def record(user, n, *, ago_s=60):
    for i in range(n):
        safety.record_block(user, CATEGORY, "model", f"prompt {i}", now=time.time() - ago_s + i)


def no_wallet_change(api, n_calls=0):
    assert len(api.la.calls) == n_calls and api.sf.started == [] and api.la.settled == []


def test_a_paused_account_cannot_start_a_long_video_and_nothing_is_charged_or_started(api, stops):
    record(USER, 3)
    st, b = start()
    assert st == 403 and b["code"] == "account_paused" and b["can_retry"] is False and b["retry_kind"] == "none"
    assert b["message"] == "Video creation is paused on your account for now. Please try again later." and b["message"] == intake.paused(USER, "en")["message"]      # the normal flow's own sentence
    assert "Retry-After" not in A.handler(ev("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID}))["headers"]
    assert jobs.get(api.t, jobs.job_id_for(USER, RID)) is None and api.t.scan()["Items"] == []
    no_wallet_change(api)                                                                  # no reserve, no execution, no refund: the wallet was never touched
    text = json.dumps(b).lower()
    assert "stop" not in text and "safety" not in text and "strike" not in text           # the rule is never named


def test_the_message_is_spanish_for_a_spanish_app(api, stops):
    record(USER, 3)
    r = A.handler({**ev("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": RID}), "headers": {"x-locale": "es"}})
    b = json.loads(r["body"])
    assert r["statusCode"] == 403 and b["code"] == "account_paused" and b["message"] == "La creación de videos está en pausa en tu cuenta por ahora. Inténtalo de nuevo más tarde."
    no_wallet_change(api)


def test_two_stops_an_old_window_another_person_and_a_cleared_account_start_normally(api, stops):
    record(USER, 2)
    assert start("request-0000001")[0] == 202                                              # two stops: not paused
    record("someone-else", 3)
    assert start("request-0000002")[0] == 202                                              # another person's pause is theirs
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000003"}, user="someone-else")
    assert st == 403 and b["code"] == "account_paused"
    record("old-stops", 3, ago_s=3 * 86400)                                                # three stops, but days apart from now: the 24 h pause is over
    st, b = call("POST /long-videos", {"videos": [{"upload_id": UP}], "client_request_id": "request-0000004"}, user="old-stops")
    assert st == 202
    assert len(api.la.calls) == 3 and len(api.sf.started) == 3


def test_an_account_with_no_stop_table_or_an_unreadable_one_starts_normally(api, monkeypatch):
    make_tables(monkeypatch)
    monkeypatch.delenv("SAFETY_TABLE")
    assert start("request-0000001")[0] == 202                                              # SAFETY_TABLE not set: nothing to check
    monkeypatch.setenv("SAFETY_TABLE", "NoSuchTable")
    assert start("request-0000002")[0] == 202                                              # fails open, like the normal flow: a storage hiccup never stops a paying person


def test_a_zero_tolerance_hold_also_refuses_a_start(api, stops):
    safety.record_block(USER, "minors_sexual", "model", "x")
    st, b = start()
    assert st == 403 and b["code"] == "account_paused" and b["retry_kind"] == "none" and b["message"] == intake.paused(USER, "en")["message"] and "on hold" in b["message"]
    no_wallet_change(api)


def test_a_repeated_start_of_a_job_that_began_before_the_pause_returns_that_job(api, stops):
    jid = start("request-0000001")[1]["id"]
    record(USER, 3)
    st, b = start("request-0000001")
    assert st == 200 and b["id"] == jid and b["duplicate"] is True                         # a double tap is not a new start: nothing new is charged either way
    assert start("request-0000002")[0] == 403
    assert len(api.la.calls) == 1 and len(api.sf.started) == 1


def test_quote_and_cancel_and_status_stay_allowed_while_paused(api, stops):
    jid = start("request-0000001")[1]["id"]
    record(USER, 3)
    assert call("POST /long-videos/quote", {"videos": [{"minutes": 12}]})[0] == 200
    assert call("GET /long-videos/{id}", None, path={"id": jid})[0] == 200
    st, c = call("POST /long-videos/{id}/cancel", {}, path={"id": jid})
    assert st == 200 and c["status"] == "cancelled" and len(api.la.settled) == 1           # the person can still stop a job and get the credits back


def test_resume_is_refused_while_paused_and_works_after(api, stops, recovery):
    jid = start()[1]["id"]
    fail_video(api, jid)
    api.s3.put_object(Bucket=BUCKET, Key=f"orig/{USER}/{UP}", Body=b"x" * 2000)
    record(USER, 3)
    n_calls, n_started = len(api.la.calls), len(api.sf.started)
    st, b = resume(jid)
    assert st == 403 and b["code"] == "account_paused" and b["can_retry"] is False and b["retry_kind"] == "none"
    assert len(api.la.calls) == n_calls and len(api.sf.started) == n_started and "resume_lock" not in jobs.get(api.t, jid)      # not charged, not locked, nothing started
    safety.clear(USER)                                                                    # staff `clear` (scripts/safety_admin.py): earlier stops no longer count
    assert resume(jid)[0] == 202                                                          # the row stayed failed and resumable


def test_the_third_stop_recorded_by_the_long_video_safety_stage_pauses_the_account(env, monkeypatch):
    """The stage (lv_handlers._check_text) writes through safety.record_block into the SAME table the normal flow reads: three stage blocks = the pause, at the normal threshold."""
    import lv_handlers as H
    make_tables(monkeypatch)
    H._clients["safety_check"] = lambda text: {"block": CATEGORY, "source": "model", "cost_usd": 0.001}
    for i in range(2):
        assert H._check_text(env.ctx, f"text {i}", "prompt")["block"] == CATEGORY
        time.sleep(0.002)                                                                  # distinct millisecond keys
        assert intake.paused(H_USER, "en") is None and A._account_paused(H_USER, "en") is None      # one and two: not paused yet
    assert H._check_text(env.ctx, "text 3", "transcript")["block"] == CATEGORY
    assert len(safety.records(H_USER)) == 3 and {r["category"] for r in safety.records(H_USER)} == {CATEGORY}
    paused = intake.paused(H_USER, "en")
    assert paused and paused["status"] == "paused" and paused["retry_after"] > 0
    r = A._account_paused(H_USER, "en")                                                    # and the long-video start now says so
    assert r["statusCode"] == 403 and json.loads(r["body"])["code"] == "account_paused"
    assert safety.account_state(H_USER).reason == "pause_24h"
