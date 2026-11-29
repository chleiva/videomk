"""R199 (docs/COST_CAP_AND_FALLBACK_2026-11-29.md "R199"): two cost thresholds per video (soft = alert, hard = stop), the failure kinds that decide whether a retry or a continue is offered, and the
alarm and console view of videos that cost too much.

Deterministic: no model, no network, USD 0.00 (moto for the tables, recorded shapes for the errors, fakes for the workflow)."""
import json
import os
import sys
from decimal import Decimal
from typing import Any, Dict

import boto3
import pytest

from common import failure_kinds as fk, i18n, recovery
from engine import costs
from engine.handlers import recover_handler
from generate_video.handlers import mark_failed_handler
from tests.test_video_recovery import _call, _failed, _row, env  # noqa: F401  (the launcher's retry and resume routes against moto, a fake workflow)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "admin_console", "lambdas"))
import admin_rollup as rollup   # noqa: E402

USER = "u1"


def row(video_id: str, minutes: Any = None, **more: Any) -> Dict[str, Any]:
    out = {"video_id": video_id, "user_id": USER, "status": "ASSETS_CREATION", **more}
    if minutes is not None:
        out["request_json"] = json.dumps({"options": {"target_minutes": minutes, "aspect": "16:9", "resolution": "2160p", "look": "cartoon"}, "library_media": []})
    return out


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for book in (costs._LENGTHS, costs._ALERTED, costs._HARD_NOTED):
        book.clear()
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "v2_beat")
    yield
    for book in (costs._LENGTHS, costs._ALERTED, costs._HARD_NOTED):
        book.clear()


def video(aws, vid):
    return aws.Table("Videos").get_item(Key={"video_id": vid})["Item"]


# ------------------------------------------------------------------------------------------------ A. the two thresholds
@pytest.mark.parametrize("minutes,soft,hard", [(0.25, 1.5, 3.0), (1, 1.5, 3.0), (3, 1.5, 3.0), (5, 1.5, 3.0), (7.5, 1.5, 3.0), (8, 1.6, 3.2), (10, 2.0, 4.0), (12, 2.4, 4.8), (30, 6.0, 8.0), (600, 6.0, 8.0)])
def test_the_thresholds_table_soft_is_the_r198_formula_and_hard_is_forty_cents_a_minute_with_a_floor_and_a_ceiling(minutes, soft, hard):
    assert costs.soft_for(minutes) == pytest.approx(soft) and costs.cap_for(minutes) == pytest.approx(soft)   # cap_for is the R198 name of the soft formula
    assert costs.hard_for(minutes) == pytest.approx(hard)


@pytest.mark.parametrize("bad", [None, 0, -3, "x", float("nan"), [], {}])
def test_an_unknown_length_gets_the_floors(bad):
    assert costs.soft_for(bad) == 1.5 and costs.hard_for(bad) == 3.0


def test_the_hard_cap_is_never_below_the_soft_threshold_and_the_settings_move_it(monkeypatch):
    monkeypatch.setattr(costs, "HARD_COST_PER_MIN_USD", 0.05)   # a mistake in the settings: the hard cap would be under the soft one
    assert costs.hard_for(12) >= costs.soft_for(12) == 2.4
    monkeypatch.setattr(costs, "HARD_COST_PER_MIN_USD", 0.0)    # 0: a flat hard floor for every length
    assert costs.hard_for(12) == 3.0
    monkeypatch.setattr(costs, "HARD_COST_PER_MIN_USD", 1.0)
    monkeypatch.setattr(costs, "HARD_COST_CEILING_USD", 5.0)
    assert costs.hard_for(2) == 3.0 and costs.hard_for(4) == 4.0 and costs.hard_for(12) == 5.0


def test_crossing_the_soft_threshold_records_it_once_and_never_stops_the_video(aws, caplog, capsys):
    aws.Table("Videos").put_item(Item=row("long", 12, planner="v3"))
    for _ in range(4):
        costs.add_cost("long", 0.5, part="script")   # 2.00: under the soft threshold of 2.40
    assert "cost_alert" not in video(aws, "long")
    with caplog.at_level("WARNING"):
        total = costs.add_cost("long", 0.5, part="speech")   # 2.50: over 2.40, NOT stopped
    assert total == pytest.approx(2.5)
    alert = video(aws, "long")["cost_alert"]
    assert alert["threshold"] == Decimal("2.4") and alert["cost_usd_at_cross"] == Decimal("2.5") and alert["minutes"] == Decimal("12.0")
    assert (alert["stage"], alert["planner"], alert["look"], alert["resolution"], alert["part"]) == ("producing", "v3", "cartoon", "2160p", "speech") and alert["first_crossed_at"].endswith("Z")
    line = [r.getMessage() for r in caplog.records if "VIDEO_COST_ALERT" in r.getMessage()]
    assert len(line) == 1 and "video=long" in line[0] and "usd=2.5000" in line[0] and "threshold=2.40" in line[0] and "stage=producing" in line[0]   # the stable line a metric filter counts
    emf = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    metric = next(e for e in emf if e.get("VideoCostAlert") == 1)
    assert metric["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "videomk/Cost" and metric["_aws"]["CloudWatchMetrics"][0]["Dimensions"] == [[]] and metric["video"] == "long"
    for _ in range(3):   # further charges: no second alert, no second line, the video goes on
        costs.add_cost("long", 0.1, part="speech")
    assert len([r for r in caplog.records if "VIDEO_COST_ALERT" in r.getMessage()]) == 1 and video(aws, "long")["cost_alert"] == alert
    assert video(aws, "long")["cost_usd"] == Decimal("2.8")


def test_the_alert_is_recorded_once_even_when_two_containers_cross_together(aws):
    aws.Table("Videos").put_item(Item=row("race", 12, cost_usd=Decimal("2.39")))
    costs.add_cost("race", 0.05, part="speech")
    first = video(aws, "race")["cost_alert"]
    costs._ALERTED.clear()   # another container knows nothing about it
    costs.add_cost("race", 0.05, part="speech")
    assert video(aws, "race")["cost_alert"] == first   # the conditional write keeps the first record


def test_a_video_under_the_soft_floor_pays_no_extra_read_or_write(aws, monkeypatch):
    aws.Table("Videos").put_item(Item=row("small", 3))
    reads = []
    monkeypatch.setattr(costs, "requested_minutes", lambda *a, **k: reads.append(a) or 3)
    for _ in range(10):
        costs.add_cost("small", 0.1)
    assert reads == [] and "cost_alert" not in video(aws, "small")


def test_the_alert_leaves_one_small_row_for_the_console_and_no_account_id(aws):
    aws.Table("Videos").put_item(Item=row("seen", 12, planner="v2-fallback"))
    costs.add_cost("seen", 2.6, part="script")
    rows = aws.Table("Usage").scan()["Items"]
    assert len(rows) == 1 and rows[0]["user_id"].startswith("costalert:") and rows[0]["day"] == "seen:soft"
    r = rows[0]
    assert r["kind"] == "soft" and r["usd"] == Decimal("2.6") and r["planner"] == "v2-fallback" and r["threshold"] == Decimal("2.4") and r["ttl"] > 0
    assert USER not in json.dumps(rows, default=str) and "prompt" not in r


def test_a_twelve_minute_video_may_pass_the_old_cap_and_stops_only_at_its_hard_cap_with_a_distinct_error(aws):
    aws.Table("Videos").put_item(Item=row("hard", 12))
    for _ in range(9):
        costs.add_cost("hard", 0.5, part="script")   # 4.50: far past 2.40, still running
    assert costs.add_cost("hard", 0.3, part="speech") == pytest.approx(4.8)
    with pytest.raises(costs.CostHardCapExceeded) as e:
        costs.add_cost("hard", 0.01, part="stock")
    assert "$4.80" in str(e.value) and isinstance(e.value, costs.CostCapExceeded) and type(e.value).__name__ == "CostHardCapExceeded"   # the workflow sees THIS name
    item = video(aws, "hard")
    assert item["cost_usd"] == Decimal("4.8")   # the refused charge left nothing behind
    stop = item["cost_hard_stop"]
    assert stop["cap"] == Decimal("4.8") and stop["stage"] == "producing" and "cost_alert" in item   # the soft alert exists too
    assert {r["day"] for r in aws.Table("Usage").scan()["Items"]} == {"hard:soft", "hard:hard"}


def test_a_hard_stop_is_recorded_once_however_many_charges_are_refused(aws, caplog):
    aws.Table("Videos").put_item(Item=row("many", 3, cost_usd=Decimal("2.99")))
    for _ in range(5):
        with pytest.raises(costs.CostHardCapExceeded):
            costs.add_cost("many", 0.05, part="speech")
    assert len([r for r in caplog.records if "VIDEO_COST_HARD_STOP" in r.getMessage()]) == 1


def test_a_three_minute_video_is_stopped_at_the_hard_floor_not_at_the_soft_one(aws):
    aws.Table("Videos").put_item(Item=row("short", 3))
    costs.add_cost("short", 1.4)
    assert costs.add_cost("short", 0.2) == pytest.approx(1.6)   # past 1.50: alert, goes on
    costs.add_cost("short", 1.4)
    with pytest.raises(costs.CostHardCapExceeded) as e:
        costs.add_cost("short", 0.01)
    assert "$3.00" in str(e.value)


def test_a_resume_of_a_video_that_is_merely_over_the_soft_threshold_works(aws):
    """The QA video of 29 November failed at 1.49973 on the single cap; with the soft/hard split the same row finishes its beats."""
    aws.Table("Videos").put_item(Item=row("qa59", 12, cost_usd=Decimal("2.45"), cost_alert={"threshold": Decimal("2.4")}, recovery_base_usd=Decimal("1.49973")))
    for _ in range(18):
        costs.add_cost("qa59", 0.0033, part="speech")
    assert float(video(aws, "qa59")["cost_usd"]) == pytest.approx(2.45 + 18 * 0.0033)


def test_an_edit_keeps_its_flat_budget_and_the_old_error(aws):
    aws.Table("Videos").put_item(Item=row("edit", 12))
    costs.add_cost("edit", 1.4, field="cost_r2")
    with pytest.raises(costs.CostCapExceeded) as e:
        costs.add_cost("edit", 0.2, field="cost_r2")
    assert not isinstance(e.value, costs.CostHardCapExceeded) and "cost_alert" not in video(aws, "edit")


def test_recording_never_breaks_a_charge(aws, monkeypatch):
    aws.Table("Videos").put_item(Item=row("fragile", 12))
    monkeypatch.setattr(costs, "_console_row", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(costs, "emit_metric", lambda *a, **k: 1 / 0)
    assert costs.add_cost("fragile", 2.6, part="script") == pytest.approx(2.6)   # the alert path failing changes nothing


def test_the_stage_of_a_crossing_comes_from_the_function_name(monkeypatch):
    for name, stage in (("videomk-qa-v2_plan", "planning"), ("v2_beat", "producing"), ("v2_finalize", "finishing"), ("whatever", "unknown")):
        monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", name)
        assert costs.stage_of_function() == stage


# ------------------------------------------------------------------------------------------------ B. failure kinds
def test_every_code_has_a_kind_and_words_in_english_and_spanish():
    for code, entry in fk.CODES.items():
        assert entry.kind in (fk.RESUME_OK, fk.RETRYABLE, fk.TERMINAL), code
        for loc in ("en", "es"):
            text = i18n.t(entry.message, loc)
            assert text and text != entry.message, (code, loc)
        if entry.kind == fk.TERMINAL:
            assert entry.retry_kind in (fk.EDIT, fk.NONE), code
        else:
            assert entry.after in (None, fk.AFTER), code
    for key in ("fail.internal", "fail.cost_hard", "fail.repeated", "fail.tried_enough", "fail.continue", "fail.try_again", "fail.media", "fail.not_charged", "fail.nothing_to_do"):
        assert i18n.t(key, "en") != i18n.t(key, "es") and i18n.t(key, "es") != key


def failed(code="ReadTimeoutError", **more):
    return {"video_id": "v", "status": "FAILED", "failure_code": code, "plan_key": "generation/v2/v/plan_r1.json", "credits_charged": 2, "refunded": True, **more}


@pytest.fixture
def recovery_on(monkeypatch):
    monkeypatch.setenv("VIDEO_RECOVERY", "1")


def test_the_hard_cost_cap_is_terminal_with_the_owners_words(recovery_on):
    item = failed("CostHardCapExceeded")
    v = fk.verdict(item)
    assert v.terminal and not v.can_retry and v.retry_kind == fk.NONE and v.reason == "CostHardCapExceeded"
    en, es = fk.message(item, v, "en"), fk.message(item, v, "es")
    assert en == "Sorry, we cannot process this video. We hit an internal error and we are investigating it so we can fix it. You were not charged. You do not need to do anything."
    assert es.startswith("Lo sentimos, no podemos procesar este video.") and "No se te cobró." in es and "No tienes que hacer nada." in es
    assert recovery.resumable(item) is False


def test_the_not_charged_sentence_is_only_said_when_it_is_true(recovery_on):
    item = failed("CostHardCapExceeded", refunded=False)   # the refund did not happen: the person IS charged
    text = fk.message(item, fk.verdict(item), "en")
    assert "You were not charged" not in text and "investigating" in text


def test_a_temporary_failure_offers_continue_then_try_again_without_a_plan(recovery_on):
    v = fk.verdict(failed("ReadTimeoutError"))
    assert (v.kind, v.can_retry, v.retry_kind) == (fk.RESUME_OK, True, fk.CONTINUE)
    no_plan = fk.verdict({**failed("ReadTimeoutError"), "plan_key": None})
    assert (no_plan.can_retry, no_plan.retry_kind) == (True, fk.TRY_AGAIN)
    assert fk.verdict(failed("Lambda.ServiceException")).kind == fk.RESUME_OK and fk.verdict(failed("States.Timeout")).retry_kind == fk.CONTINUE


def test_the_same_error_after_a_resume_is_terminal(recovery_on):
    err = {"Error": "ReadTimeoutError", "Cause": json.dumps({"errorType": "ReadTimeoutError", "errorMessage": "Read timeout on endpoint URL: bedrock 123"})}
    first = failed("ReadTimeoutError", failure_sig=fk.signature(err))
    assert fk.verdict(first).retry_kind == fk.CONTINUE
    again = {**first, "resumes": 1, "resumed_from_sig": fk.signature(err), "failure_sig": fk.signature({**err, "Cause": err["Cause"].replace("123", "456")})}   # a new request id, the same failure
    v = fk.verdict(again)
    assert v.terminal and v.reason == "same_error_after_resume" and v.message_key == "fail.repeated" and not v.can_retry
    other = {**again, "failure_sig": fk.signature({"Error": "ThrottlingException"})}   # a DIFFERENT failure after the resume: the resume got further, continue is still fine
    assert fk.verdict(other).retry_kind == fk.CONTINUE


def test_an_unknown_code_gets_one_more_try_and_is_terminal_after_two_attempts(recovery_on):
    assert fk.classify("SomethingNew").kind == fk.RETRYABLE and fk.classify("").kind == fk.RETRYABLE
    one = fk.verdict(failed("SomethingNew"))
    assert one.can_retry and one.retry_kind == fk.CONTINUE
    two = fk.verdict(failed("SomethingNew", resumes=1))
    assert two.terminal and two.reason == "repeated_failure"
    three = fk.verdict(failed("ValueError", retries=1))   # a retry also counts as an attempt
    assert three.terminal
    assert fk.verdict(failed("ReadTimeoutError", resumes=1)).can_retry   # a known temporary failure may be continued again (up to the resume limit)


def test_the_resumes_used_up_are_terminal(recovery_on):
    v = fk.verdict(failed("ReadTimeoutError", resumes=3))
    assert v.terminal and v.reason == "resumes_exhausted" and v.message_key == "fail.tried_enough"


def test_without_recovery_a_temporary_failure_is_try_again_and_the_retry_limit_is_terminal(monkeypatch):
    monkeypatch.delenv("VIDEO_RECOVERY", raising=False)
    assert fk.verdict(failed("ReadTimeoutError")).retry_kind == fk.TRY_AGAIN
    assert fk.verdict(failed("ReadTimeoutError", retries=3)).terminal


@pytest.mark.parametrize("code", ["FirstVideoGateFailed", "GateFailed"])
def test_a_refused_first_video_says_edit_and_uses_its_existing_words(recovery_on, code):
    item = failed(code)
    v = fk.verdict(item)
    assert v.terminal and v.retry_kind == fk.EDIT and fk.message(item, v, "en") == i18n.t("plan.fv.gate_failed", "en")


def test_media_that_cannot_be_used_says_edit_and_send_again(recovery_on):
    item = failed("NothingUsable")
    v = fk.verdict(item)
    assert v.terminal and v.retry_kind == fk.EDIT and "send it again" in fk.message(item, v, "en") and "envíalo de nuevo" in fk.message(item, v, "es")


def test_a_presentation_video_and_a_rejected_one_cannot_be_retried(recovery_on):
    assert fk.verdict({**failed("ReadTimeoutError"), "plan_key": None, "deck": True}).retry_kind == fk.EDIT
    r = fk.card_fields({"status": "REJECTED"}, "en")
    assert r["can_retry"] is False and r["retry_kind"] == "none" and r["user_message"] == i18n.t("retry.rejected", "en")


def test_a_cancelled_video_can_try_again_as_before(recovery_on):
    assert fk.card_fields({"status": "CANCELLED"}, "en") == {"can_retry": True, "retry_kind": "try_again"}
    assert fk.card_fields({"status": "CANCELLED", "retries": 3}, "en")["can_retry"] is False
    assert fk.card_fields({"status": "COMPLETE"}) == {} and fk.card_fields({"status": "ASSETS_CREATION"}) == {}


def test_the_signature_ignores_ids_and_numbers():
    a = {"Error": "X", "Cause": json.dumps({"errorType": "X", "errorMessage": "timeout after 60.1s request 5c2f1e0a-1111-2222-3333-444455556666"})}
    b = {"Error": "X", "Cause": json.dumps({"errorType": "X", "errorMessage": "timeout after 75.9s request 9d3f1e0a-1111-2222-3333-444455556666"})}
    assert fk.signature(a) == fk.signature(b) != fk.signature({"Error": "Y"})


# ---- what the apps read
def test_the_listing_and_the_single_video_carry_the_new_fields(env):
    vid = _failed(env, code="CostHardCapExceeded", stage="producing")
    item = _row(env, vid)
    cards = recovery.card_fields(item, "es")   # what list_videos adds to every card
    assert cards["can_retry"] is False and cards["retry_kind"] == "none" and cards["resumable"] is False and cards["user_message"].startswith("Lo sentimos")
    import get_video
    r = get_video.handler({"pathParameters": {"user_id": "u1", "video_id": vid}, "headers": {"X-Locale": "en"}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}, None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 409 and body["status"] == "FAILED" and body["can_retry"] is False and body["retry_kind"] == "none" and body["resumable"] is False
    assert body["user_message"].startswith("Sorry, we cannot process this video.")
    ok = _failed(env)
    body = json.loads(get_video.handler({"pathParameters": {"user_id": "u1", "video_id": ok}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}, None)["body"])
    assert body["can_retry"] is True and body["retry_kind"] == "continue" and body["resumable"] is True and "Continue" in body["user_message"]


# ---- the routes refuse what cannot succeed
def test_the_resume_and_the_retry_of_a_terminal_video_are_refused_with_the_friendly_message_and_nothing_starts(env):
    vid = _failed(env, code="CostHardCapExceeded")
    before = _row(env, vid)
    status, body = _call(env, vid)   # resume
    assert status == 409 and body["code"] == "not_retryable" and body["can_retry"] is False and body["retry_kind"] == "none" and "investigating" in body["message"]
    r = env.sl.handler({**_retry_event(vid)}, None)   # retry
    rb = json.loads(r["body"])
    assert r["statusCode"] == 409 and rb["code"] == "not_retryable" and rb["message"] == body["message"]
    assert env.sfn.calls == [] and _row(env, vid) == before   # no workflow, nothing written, nothing charged


def _retry_event(vid):
    return {"resource": "/users/{user_id}/videos/{video_id}/retry", "httpMethod": "POST", "pathParameters": {"user_id": USER, "video_id": vid}, "headers": {},
            "requestContext": {"authorizer": {"claims": {"sub": USER}}}}


def test_a_failure_that_comes_back_the_same_after_a_resume_ends_the_continue_button(env):
    err = {"Error": "ReadTimeoutError", "Cause": json.dumps({"errorType": "ReadTimeoutError", "errorMessage": "Read timeout"})}
    vid = _failed(env, code="ReadTimeoutError")
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET #s = :m", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":m": "ASSETS_CREATION"})
    mark_failed_handler.handler({"video_id": vid, "error": err, "failed_stage": "producing", "failed_state": "Beats"}, None)   # the first failure: MarkFailed writes its signature
    first = _row(env, vid)
    assert first["failure_sig"] == fk.signature(err) and recovery.resumable(first) is True
    assert _call(env, vid)[0] == 202   # the person continues
    resumed = _row(env, vid)
    assert resumed["resumed_from_sig"] == fk.signature(err) and "failure_sig" not in resumed and "failure_code" not in resumed
    mark_failed_handler.handler({"video_id": vid, "error": err, "failed_stage": "producing", "failed_state": "Beats"}, None)   # it fails the same way
    again = _row(env, vid)
    assert recovery.resumable(again) is False and fk.verdict(again).reason == "same_error_after_resume"
    calls = len(env.sfn.calls)
    status, body = _call(env, vid)
    assert status == 409 and body["code"] == "not_retryable" and body["reason"] == "same_error_after_resume" and len(env.sfn.calls) == calls


def test_a_different_failure_after_a_resume_may_be_continued_again(env):
    vid = _failed(env, code="ReadTimeoutError")
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET #s = :m, failure_sig = :s", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":m": "FAILED", ":s": "aaa"})
    assert _call(env, vid)[0] == 202
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET #s = :f, failure_sig = :s, failure_code = :c", ExpressionAttributeNames={"#s": "status"},
                                        ExpressionAttributeValues={":f": "FAILED", ":s": "bbb", ":c": "ThrottlingException"})
    assert _call(env, vid)[0] == 202


def test_a_new_attempt_forgets_the_signature_and_the_alert(env):
    for name in ("failure_sig", "resumed_from_sig", "cost_alert", "cost_hard_stop"):
        assert name in env.vr.STALE_ATTRS


def test_the_automatic_recovery_never_tries_a_terminal_failure_again(env):
    vid = _failed(env, status="ASSETS_CREATION")
    err = {"Error": "CostHardCapExceeded", "Cause": json.dumps({"errorType": "CostHardCapExceeded", "errorMessage": "video exceeded the $4.80 hard cost cap"})}
    assert recover_handler.decide({"video_id": vid, "failed_state": "Beats", "error": err}, None) == {"again": False, "n": 0}
    assert "auto_recoveries" not in _row(env, vid)
    ok = recover_handler.decide({"video_id": vid, "failed_state": "Beats", "error": {"Error": "ReadTimeoutError", "Cause": "x"}}, None)
    assert ok["again"] is True   # a temporary failure still gets its one automatic try


def test_the_workflow_does_not_retry_the_hard_cap():
    src = open(os.path.join(os.path.dirname(__file__), "..", "engine_v2.py")).read()
    assert 'add_retry(errors=["CostHardCapExceeded"], max_attempts=0)' in src and src.index("CostHardCapExceeded") < src.index('beat_t.add_retry(errors=["States.TaskFailed"]')   # first match wins: ahead of the 429 retries


def test_the_engine_may_leave_the_console_rows_and_nothing_else_of_the_usage_table():
    src = open(os.path.join(os.path.dirname(__file__), "..", "engine_v2.py")).read()
    assert '"dynamodb:LeadingKeys": ["costalert:*"]' in src and 'for fn in (plan_fn, beat_fn, finalize_fn):\n            fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:PutItem"]' in src


def test_the_new_settings_reach_the_engine_functions():
    src = open(os.path.join(os.path.dirname(__file__), "..", "backend_stack.py")).read()
    for name, default in (("HARD_VIDEO_COST_USD", "3.00"), ("HARD_VIDEO_COST_PER_MIN_USD", "0.40"), ("HARD_VIDEO_COST_CEILING_USD", "8.00")):
        assert f'"{name}"' in src and default in src


# ------------------------------------------------------------------------------------------------ C. the console
def alert_row(vid, kind="soft", usd=2.5, at="2026-11-29T12:00:00Z", **more):
    base = {"video_id": vid, "kind": kind, "usd": usd, "stage": "producing", "minutes": 12.0, "planner": "v3", "look": "cartoon", "resolution": "2160p", "at": at}
    if kind == "soft":
        base["threshold"] = 2.4
    else:
        base["cap"] = 4.8
    return {**base, **more}


def test_costly_videos_join_the_alert_rows_with_the_video_records():
    rows = [alert_row("a1", "soft", 2.5), alert_row("b2", "soft", 2.6, at="2026-11-29T13:00:00Z"), alert_row("b2", "hard", 4.8, at="2026-11-29T14:00:00Z"), alert_row("c3", "soft", 2.45, at="2026-11-29T15:00:00Z")]
    records = {"a1": {"video_id": "a1", "status": "COMPLETE", "cost_usd": 3.1}, "b2": {"video_id": "b2", "status": "FAILED", "failure_code": "CostHardCapExceeded", "cost_usd": 4.8},
              "c3": {"video_id": "c3", "status": "ASSETS_CREATION", "cost_usd": 2.9}}
    items = rollup.costly_items(rows, records, {}, exclude_test=False)
    assert [x["video_id"] for x in items] == ["a1", "b2", "c3"]
    a, b, c = items
    assert (a["kind"], a["outcome"], a["cost_usd"], a["threshold"], a["minutes"], a["planner"], a["look"], a["resolution"], a["stage"]) == ("soft", "finished", 3.1, 2.4, 12.0, "v3", "cartoon", "2160p", "producing")
    assert (b["kind"], b["outcome"], b["cap"], b["cost_at_cross"]) == ("hard", "stopped at the hard cost cap", 4.8, 2.6) and c["outcome"] == "still being made"
    assert rollup.costly_counts(items) == {"cost_alerts": 3, "hard_stops": 1, "costly_usd": pytest.approx(10.8)}
    assert rollup.costly_counts(None) == {"cost_alerts": None, "hard_stops": None, "costly_usd": None}
    assert "user" not in json.dumps(items)


def test_costly_videos_of_test_accounts_are_left_out_where_asked_and_old_facts_are_kept():
    rows = [alert_row("t1"), alert_row("k1")]
    records = {"t1": {"video_id": "t1", "plan": "test", "status": "COMPLETE", "cost_usd": 3}}
    assert [x["video_id"] for x in rollup.costly_items(rows, records, {}, exclude_test=True)] == ["k1"]
    kept = rollup.costly_items([alert_row("k1")], {}, {"k1": {"status": "COMPLETE", "cost_usd": 3.3, "code": ""}}, exclude_test=False)
    assert kept[0]["outcome"] == "finished" and kept[0]["cost_usd"] == 3.3   # its record is outside the two days read now: what the last run knew


def test_the_hourly_digest_tells_which_videos_once_and_a_hard_stop_first():
    snap = {"costly": {"2026-11-29": rollup.costly_items([alert_row("a1"), alert_row("b2"), alert_row("b2", "hard", 4.8, at="2026-11-29T14:00:00Z")], {}, {}, exclude_test=False)}}
    mails, seen = rollup.cost_digest(snap, {})
    assert len(mails) == 1 and mails[0][0].startswith("hard stop: 1 video stopped at the cost cap") and "a1" in mails[0][1] and "b2" in mails[0][1] and "NOT stopped" in mails[0][1]
    assert seen == ["a1:soft", "b2:hard"]
    assert rollup.cost_digest(snap, {"costly_seen": seen}) == ([], seen)   # told once
    soft_only = {"costly": {"2026-11-29": rollup.costly_items([alert_row("z9")], {}, {}, exclude_test=False)}}
    assert rollup.cost_digest(soft_only, {})[0][0][0] == "1 video above the cost threshold"
    storm = {"costly": {"d": rollup.costly_items([alert_row(f"v{i:02d}") for i in range(40)], {}, {}, exclude_test=False)}}
    mails, _ = rollup.cost_digest(storm, {})
    assert len(mails) == 1 and "and 25 more" in mails[0][1]   # a storm is ONE email


def test_the_digest_is_part_of_the_hourly_alerts_and_its_state_is_remembered():
    snap = {"today": "2026-11-29", "hour": {"failed": 0, "complete": 0}, "stuck": [], "budget": None,
            "costly": {"2026-11-29": rollup.costly_items([alert_row("a1")], {}, {}, exclude_test=False)}}
    mails, state = rollup.evaluate_alerts(snap, {})
    assert [m[0] for m in mails] == ["1 video above the cost threshold"] and state["costly_seen"] == ["a1:soft"]
    assert rollup.evaluate_alerts(snap, state)[0] == []


def test_the_rollup_reads_the_engines_rows_and_writes_the_costly_list_and_the_day_counts(aws, monkeypatch):
    import admin_common as c
    c.reset_clients()
    ddb = boto3.resource("dynamodb", region_name="us-west-2")
    ddb.create_table(TableName="Rollups", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
                     AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    monkeypatch.setenv("ROLLUP_TABLE", "Rollups")
    monkeypatch.setenv("STAGE", "qa")
    monkeypatch.setattr(rollup, "read_day", lambda day: ([{"video_id": "a1", "status": "FAILED", "failure_code": "CostHardCapExceeded", "cost_usd": Decimal("4.8"), "usage_day": day, "created_at": day + "T11:00:00Z"}], "index"))
    monkeypatch.setattr(rollup, "succeeded_runs", lambda since: {})
    monkeypatch.setattr(rollup, "running_runs", lambda now: [])
    monkeypatch.setattr(rollup, "signups", lambda days: {d: 0 for d in days})
    monkeypatch.setattr(rollup, "compute_cost", lambda day, now: 0.0)
    monkeypatch.setattr(rollup, "failed_step", lambda *a: "scenes")
    monkeypatch.setattr(c, "budget_knobs", lambda: {"free_daily_budget_credits": 15, "free_budget_unlimited": False, "cost_per_credit_usd": 0.15})
    monkeypatch.setattr(c, "budget_spent", lambda day: 0)
    import time
    now = time.time()
    today = c.day_of(now)
    aws.Table("Usage").put_item(Item={"user_id": f"costalert:{today}", "day": "a1:soft", "video_id": "a1", "kind": "soft", "usd": Decimal("2.5"), "threshold": Decimal("2.4"), "stage": "producing",
                                      "minutes": Decimal("12"), "planner": "v3", "look": "cartoon", "resolution": "2160p", "at": today + "T10:00:00Z"})
    aws.Table("Usage").put_item(Item={"user_id": f"costalert:{today}", "day": "a1:hard", "video_id": "a1", "kind": "hard", "usd": Decimal("4.8"), "cap": Decimal("4.8"), "stage": "producing", "at": today + "T10:30:00Z"})
    monkeypatch.setenv("USAGE_TABLE", "Usage")
    snap = rollup.collect(now)
    assert snap["costly"][today][0]["kind"] == "hard" and snap["days"][today]["hard_stops"] == 1 and snap["days"][today]["cost_alerts"] == 1 and snap["partial"] == []
    rollup.write(snap)
    t = ddb.Table("Rollups")
    stored = t.query(KeyConditionExpression=boto3.dynamodb.conditions.Key("pk").eq(f"costly#{today}"))["Items"]
    assert len(stored) == 1 and stored[0]["outcome"] == "stopped at the hard cost cap" and stored[0]["ttl"] > 0
    day = t.get_item(Key={"pk": f"day#{today}", "sk": "all"})["Item"]
    assert day["hard_stops"] == 1 and day["cost_alerts"] == 1 and day["costly_usd"] == Decimal("4.8")
    import admin_read
    monkeypatch.setattr(admin_read.c, "table", c.table)
    listed = admin_read.costly(now)
    assert listed[0]["video_id"] == "a1" and listed[0]["kind"] == "hard" and "user_id" not in listed[0]
    assert "cost_alerts" in admin_read.DAY_FIELDS and "hard_stops" in admin_read.DAY_FIELDS


def test_a_failed_read_of_the_alert_rows_is_reported_as_not_available_not_as_zero(aws, monkeypatch):
    import admin_common as c
    monkeypatch.setattr(rollup, "read_costalerts", lambda day: 1 / 0)
    monkeypatch.setattr(rollup, "read_day", lambda day: ([], "index"))
    monkeypatch.setattr(rollup, "succeeded_runs", lambda since: {})
    monkeypatch.setattr(rollup, "running_runs", lambda now: [])
    monkeypatch.setattr(rollup, "signups", lambda days: {d: 0 for d in days})
    monkeypatch.setattr(rollup, "compute_cost", lambda day, now: 0.0)
    monkeypatch.setattr(c, "budget_knobs", lambda: {"free_daily_budget_credits": 15, "free_budget_unlimited": False, "cost_per_credit_usd": 0.15})
    monkeypatch.setattr(c, "budget_spent", lambda day: 0)
    import time
    snap = rollup.collect(time.time())
    assert "cost_alerts" in snap["partial"] and all(v is None for v in snap["costly"].values()) and snap["days"][snap["today"]]["cost_alerts"] is None


def test_the_console_page_has_the_tiles_and_the_list():
    page = open(os.path.join(os.path.dirname(__file__), "..", "admin_console", "site", "app.js")).read()
    for needle in ("'Above threshold'", "'Hard stops'", "function costlyCard", "Costly videos", "h.costly"):
        assert needle in page
