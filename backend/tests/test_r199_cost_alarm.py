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


def row(video_id: str, minutes: Any = None, resolution: str = "1080p", **more: Any) -> Dict[str, Any]:
    out = {"video_id": video_id, "user_id": USER, "status": "ASSETS_CREATION", **more}
    if minutes is not None:
        out["request_json"] = json.dumps({"options": {"target_minutes": minutes, "aspect": "16:9", "resolution": resolution, "look": "cartoon"}, "library_media": []})
    return out


BOOKS = (costs._LENGTHS, costs._BASIS, costs._ALERTED, costs._HARD_NOTED, costs._LOSS_NOTED, costs._RENDER_KNOWN)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for book in BOOKS:
        book.clear()
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "v2_beat")
    yield
    for book in BOOKS:
        book.clear()


def video(aws, vid):
    return aws.Table("Videos").get_item(Key={"video_id": vid})["Item"]


# ------------------------------------------------------------------------------------------------ A. the two thresholds
@pytest.mark.parametrize("minutes,mult,soft,hard", [(0.25, 1, 1.5, 3.0), (1, 1, 1.5, 3.0), (3, 1, 1.5, 3.0), (3, 2, 1.5, 3.0), (5, 2, 2.0, 4.0), (7.5, 1, 1.5, 3.0), (8, 1, 1.6, 3.2), (10, 1, 2.0, 4.0),
                                                   (12, 1, 2.4, 4.8), (12, 2, 4.8, 9.6), (1, 3, 1.5, 3.0), (3, 3, 1.8, 3.6), (12, 3, 6.0, 10.0), (30, 1, 6.0, 10.0), (600, 2, 6.0, 10.0)])
def test_the_thresholds_table_in_credit_minutes_soft_is_twenty_cents_and_hard_forty_with_a_floor_and_a_ceiling(minutes, mult, soft, hard):
    """On the TOTAL cost (tracked + render), in credit-minutes: the minutes asked x the resolution's multiplier (3 for 4K since R202: a 12-minute 4K video is 36 credit-minutes, soft 7.20 and hard 14.40 before the ceilings, which bind: 6.00 and 10.00)."""
    assert costs.soft_for(minutes, mult) == pytest.approx(soft)
    assert costs.hard_for(minutes, mult) == pytest.approx(hard)
    if mult == 1:
        assert costs.cap_for(minutes) == pytest.approx(soft)   # cap_for is the R198 name of the soft formula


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
    assert costs.hard_for(2) == 3.0 and costs.hard_for(4) == 4.0 and costs.hard_for(12) == 5.0 and costs.hard_for(6, 2) == 5.0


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
    assert (alert["stage"], alert["planner"], alert["look"], alert["resolution"], alert["part"]) == ("producing", "v3", "cartoon", "1080p", "speech") and alert["first_crossed_at"].endswith("Z")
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


def test_a_video_under_the_value_of_one_credit_pays_no_extra_read_or_write(aws, monkeypatch):
    aws.Table("Videos").put_item(Item=row("small", 3))
    reads = []
    monkeypatch.setattr(costs, "requested_minutes", lambda *a, **k: reads.append(a) or 3)
    for _ in range(10):
        costs.add_cost("small", 0.02)   # 0.20 in all: under 0.354, what one paid credit nets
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
    assert cards["can_retry"] is False and cards["retry_kind"] == "edit" and cards["resumable"] is False and cards["user_message"].startswith("Lo sentimos")   # R257: EDIT (the request is stored), never a card with no way forward
    import get_video
    r = get_video.handler({"pathParameters": {"user_id": "u1", "video_id": vid}, "headers": {"X-Locale": "en"}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}, None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 409 and body["status"] == "FAILED" and body["can_retry"] is False and body["retry_kind"] == "edit" and body["resumable"] is False
    assert body["user_message"].startswith("Sorry, we cannot process this video.")
    ok = _failed(env)
    body = json.loads(get_video.handler({"pathParameters": {"user_id": "u1", "video_id": ok}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}}, None)["body"])
    assert body["can_retry"] is True and body["retry_kind"] == "continue" and body["resumable"] is True and "Continue" in body["user_message"]


# ---- the routes refuse what cannot succeed
def test_the_resume_and_the_retry_of_a_terminal_video_are_refused_with_the_friendly_message_and_nothing_starts(env):
    vid = _failed(env, code="CostHardCapExceeded")
    before = _row(env, vid)
    status, body = _call(env, vid)   # resume
    assert status == 409 and body["code"] == "not_retryable" and body["can_retry"] is False and body["retry_kind"] == "edit" and "investigating" in body["message"] and "send it again" in body["message"]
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
    for name in ("failure_sig", "resumed_from_sig", "cost_alert", "cost_hard_stop", "unprofitable"):
        assert name in env.vr.STALE_ATTRS


def test_the_automatic_recovery_never_tries_a_terminal_failure_again(env):
    vid = _failed(env, status="ASSETS_CREATION")
    err = {"Error": "CostHardCapExceeded", "Cause": json.dumps({"errorType": "CostHardCapExceeded", "errorMessage": "video exceeded the $4.80 hard cost cap"})}
    assert recover_handler.decide({"video_id": vid, "failed_state": "Beats", "error": err}, None) == {"again": False, "n": 0, "wait_s": 0}
    assert "auto_recoveries" not in _row(env, vid)
    ok = recover_handler.decide({"video_id": vid, "failed_state": "Beats", "error": {"Error": "ReadTimeoutError", "Cause": "x"}}, None)
    assert ok["again"] is True   # a temporary failure still gets its one automatic try


def test_the_workflow_does_not_retry_the_hard_cap():
    src = open(os.path.join(os.path.dirname(__file__), "..", "engine_v2.py")).read()
    assert 'add_retry(errors=["CostHardCapExceeded"], max_attempts=0)' in src and src.index("CostHardCapExceeded") < src.index('beat_t.add_retry(errors=["States.TaskFailed"]')   # first match wins: ahead of the 429 retries


def test_the_engine_may_leave_the_console_rows_and_nothing_else_of_the_usage_table():
    src = open(os.path.join(os.path.dirname(__file__), "..", "engine_v2.py")).read()
    # R385 (6b8df486, 2 Dec 2026): the same write-only statement names ONE more partition, `drawmiss:*` (the drawing miss log: counts only, one row per video, 90-day ttl; common/drawing_misses.py).
    # The whole statement is pinned: these two actions, this table, exactly these two partitions, and it is the only place the engine's steps are given the usage table by partition.
    assert ('for fn in (plan_fn, beat_fn, finalize_fn, *self.chunk_fns):\n            fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:PutItem", "dynamodb:UpdateItem"], resources=[usage_table.table_arn], '
            'conditions={"ForAllValues:StringLike": {"dynamodb:LeadingKeys": ["costalert:*", "drawmiss:*"]}}))') in src
    assert src.count("dynamodb:LeadingKeys") == 1 and src.count("usage_table.table_arn") == 1
    from common import drawing_misses
    assert drawing_misses.PARTITION == "drawmiss:"
    assert 'fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:UpdateItem"], resources=[videos_table.table_arn]))' in src   # the render chunks read and update the video's row (their cost, the total check)


def test_the_new_settings_reach_the_engine_functions():
    src = open(os.path.join(os.path.dirname(__file__), "..", "backend_stack.py")).read()
    for name, default in (("HARD_VIDEO_COST_USD", "3.00"), ("HARD_VIDEO_COST_PER_MIN_USD", "0.40"), ("HARD_VIDEO_COST_CEILING_USD", "10.00"), ("CREDIT_VALUE_USD", "0.354")):
        assert f'"{name}"' in src and default in src


# ------------------------------------------------------------------------------------------------ C. the console
def alert_row(vid, kind="soft", usd=2.5, at="2026-11-29T12:00:00Z", **more):
    base = {"video_id": vid, "kind": kind, "usd": usd, "total_usd": usd, "tracked_usd": usd, "render_usd": 0.0, "stage": "producing", "minutes": 12.0, "planner": "v3", "look": "cartoon", "resolution": "1080p", "at": at,
            "credits": 12.0, "free_credits": 0.0, "revenue": 3.336}
    base["threshold" if kind == "soft" else "cap" if kind == "hard" else "revenue_usd"] = {"soft": 2.4, "hard": 4.8, "loss": 3.336}[kind]
    return {**base, **more}


def test_costly_videos_join_the_alert_rows_with_the_video_records():
    rows = [alert_row("a1", "soft", 2.5), alert_row("b2", "soft", 2.6, at="2026-11-29T13:00:00Z"), alert_row("b2", "hard", 4.8, at="2026-11-29T14:00:00Z"), alert_row("c3", "soft", 2.45, at="2026-11-29T15:00:00Z"),
            alert_row("d4", "loss", 3.4, at="2026-11-29T16:00:00Z")]
    records = {"a1": {"video_id": "a1", "status": "COMPLETE", "cost_usd": 3.1}, "b2": {"video_id": "b2", "status": "FAILED", "failure_code": "CostHardCapExceeded", "cost_usd": 4.8},
              "c3": {"video_id": "c3", "status": "ASSETS_CREATION", "cost_usd": 2.9}}
    items = rollup.costly_items(rows, records, {}, exclude_test=False)
    assert [x["video_id"] for x in items] == ["a1", "b2", "c3", "d4"]
    a, b, c, d = items
    assert (a["kind"], a["outcome"], a["total_usd"], a["threshold"], a["minutes"], a["planner"], a["look"], a["resolution"], a["stage"], a["unprofitable"]) == ("soft", "finished", 3.1, 2.4, 12.0, "v3", "cartoon", "1080p", "producing", False)
    assert a["marks"] == ["soft"] and (b["kind"], b["outcome"], b["cap"], b["total_at_cross"], b["marks"]) == ("hard", "stopped at the hard cost cap", 4.8, 2.6, ["soft", "hard"]) and c["outcome"] == "still being made"
    assert d["kind"] == "loss" and d["unprofitable"] is True and d["marks"] == ["loss"] and d["revenue_usd"] == 3.336   # under its soft threshold but above what it earned
    counts = rollup.costly_counts(items)
    assert counts["cost_alerts"] == 3 and counts["hard_stops"] == 1 and counts["unprofitable"] == 2 and counts["costly_usd"] == pytest.approx(3.1 + 4.8 + 2.9 + 3.4)   # b2 (4.8 against 3.336 earned) and d4
    assert counts["loss_usd"] == pytest.approx((4.8 - 3.336) + (3.4 - 3.336)) and next(x for x in items if x["video_id"] == "b2")["unprofitable"] is True
    assert rollup.costly_counts(None) == {"cost_alerts": None, "hard_stops": None, "unprofitable": None, "costly_usd": None, "loss_usd": None}
    assert "user" not in json.dumps(items)


def test_the_total_of_a_costly_video_includes_the_render_the_day_index_does_not_carry():
    """The owner's 12-minute 4K video: tracked 1.58, render 13.00 (c_render is not on the day index: the engine's row carries it)."""
    row_soft = alert_row("own", "soft", 4.9, resolution="2160p", threshold=4.8, render_usd=3.0, tracked_usd=1.9, total_usd=4.9, credits=24.0, revenue=6.672)
    row_final = alert_row("own", "hard", 14.59, resolution="2160p", cap=9.6, render_usd=13.0, tracked_usd=1.58, total_usd=14.59, credits=24.0, revenue=6.672, at="2026-11-29T15:00:00Z")
    item = rollup.costly_items([row_soft, row_final], {"own": {"video_id": "own", "status": "FAILED", "failure_code": "CostHardCapExceeded", "cost_usd": 1.58}}, {}, exclude_test=False)[0]
    assert (item["tracked_usd"], item["render_usd"], item["total_usd"], item["unprofitable"], item["revenue_usd"]) == (1.58, 13.0, 14.59, True, 6.672)


def test_the_hourly_digest_tells_which_videos_once_and_a_hard_stop_first():
    snap = {"costly": {"2026-11-29": rollup.costly_items([alert_row("a1"), alert_row("b2"), alert_row("b2", "hard", 4.8, at="2026-11-29T14:00:00Z")], {}, {}, exclude_test=False)}}
    mails, seen = rollup.cost_digest(snap, {})
    assert len(mails) == 1 and mails[0][0].startswith("hard stop: 1 video stopped at the cost cap") and "a1" in mails[0][1] and "b2" in mails[0][1] and "NOT stopped" in mails[0][1] and "TOTALS" in mails[0][1]
    assert seen == ["a1:soft", "b2:hard", "b2:soft"]
    assert rollup.cost_digest(snap, {"costly_seen": seen}) == ([], seen)   # told once
    soft_only = {"costly": {"2026-11-29": rollup.costly_items([alert_row("z9")], {}, {}, exclude_test=False)}}
    assert rollup.cost_digest(soft_only, {})[0][0][0] == "1 video above the cost threshold"
    loss = {"costly": {"2026-11-29": rollup.costly_items([alert_row("z9"), alert_row("z9", "loss", 3.4)], {}, {}, exclude_test=False)}}
    assert rollup.cost_digest(loss, {"costly_seen": ["z9:soft"]})[0][0][0] == "1 video costing more than it earned" and "UNPROFITABLE" in rollup.cost_digest(loss, {})[0][0][1]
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
    assert len(stored) == 1 and stored[0]["outcome"] == "stopped at the hard cost cap" and stored[0]["ttl"] > 0 and stored[0]["total_usd"] == Decimal("4.8")
    day = t.get_item(Key={"pk": f"day#{today}", "sk": "all"})["Item"]
    assert day["hard_stops"] == 1 and day["cost_alerts"] == 1 and day["costly_usd"] == Decimal("4.8") and day["unprofitable"] == 0
    import admin_read
    monkeypatch.setattr(admin_read.c, "table", c.table)
    listed = admin_read.costly(now)
    assert listed[0]["video_id"] == "a1" and listed[0]["kind"] == "hard" and float(listed[0]["total_usd"]) == 4.8 and "user_id" not in listed[0]
    assert {"cost_alerts", "hard_stops", "unprofitable", "loss_usd"} <= set(admin_read.DAY_FIELDS)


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
    for needle in ("'Above threshold'", "'Unprofitable'", "'Hard stops'", "function costlyCard", "Costly videos", "h.costly", "UNPROFITABLE"):
        assert needle in page


# ------------------------------------------------------------------------------------------------ A2. the TOTAL cost: tracked + render, in credit-minutes, against what the video earned
def owners_video(aws, vid="own", **more):
    """The owner's 12-minute 4K video of 29 November: cost_usd 1.58, c_render 13.00, 24 credits."""
    aws.Table("Videos").put_item(Item=row(vid, 12, "2160p", cost_usd=Decimal("1.58"), c_render=Decimal("13.00"), credits_charged=24, free_credits=0, credits_multiplier=2, **more))


def test_total_cost_is_the_tracked_cost_plus_the_render_and_the_parts_are_inside_the_tracked_cost():
    item = {"cost_usd": Decimal("1.58"), "c_render": Decimal("13.00"), "c_speech": Decimal("0.34"), "c_stt": Decimal("0.1"), "c_vidup": Decimal("0.2")}
    assert costs.total_cost(item) == pytest.approx(14.58)   # c_speech, c_stt, c_vidup are parts OF cost_usd (stt and vidup are charged into it): not added again
    assert costs.total_cost({}) == 0.0 and costs.total_cost({"cost_usd": "x", "c_render": None}) == 0.0


def test_revenue_is_the_paid_credits_times_the_value_of_a_credit_and_free_credits_earn_nothing():
    assert costs.revenue_of(24, 0) == pytest.approx(24 * 0.354) and costs.revenue_of(24, 24) == 0.0 and costs.revenue_of(3, 1) == pytest.approx(2 * 0.354) and costs.revenue_of(None, None) == 0.0   # R248: the NET value of a credit (Max yearly 0.354), it was the gross 0.278
    assert costs.revenue_of(10, 0, credit_value=0.5) == 5.0


def test_a_4k_video_has_three_times_the_credit_minutes_of_the_same_video_in_1080p_and_an_older_row_keeps_its_own_multiplier(aws):
    aws.Table("Videos").put_item(Item=row("hd", 12, "1080p"))
    aws.Table("Videos").put_item(Item=row("uhd", 12, "2160p"))
    assert (costs.limits("hd")["soft"], costs.limits("hd")["hard"]) == (pytest.approx(2.4), pytest.approx(4.8))
    assert (costs.limits("uhd")["soft"], costs.limits("uhd")["hard"], costs.limits("uhd")["multiplier"]) == (pytest.approx(6.0), pytest.approx(10.0), 3.0)   # 36 credit-minutes: both ceilings bind
    aws.Table("Videos").put_item(Item=row("uhd3", 3, "2160p"))   # a short 4K video is not at a ceiling: 9 credit-minutes
    assert (costs.limits("uhd3")["soft"], costs.limits("uhd3")["hard"]) == (pytest.approx(1.8), pytest.approx(3.6))
    aws.Table("Videos").put_item(Item=row("old4k", 12, "2160p", credits_charged=24, credits_multiplier=2))   # charged before R202 at the old multiplier: the stored one decides, never the table
    assert (costs.limits("old4k")["soft"], costs.limits("old4k")["hard"], costs.limits("old4k")["multiplier"]) == (pytest.approx(4.8), pytest.approx(9.6), 2.0)


def test_the_owners_video_is_stopped_by_the_next_charge_because_its_total_is_past_the_hard_cap(aws):
    owners_video(aws)   # tracked 1.58 alone is under every threshold; with its render it is 14.58 against a hard cap of 9.60 and 6.67 earned
    with pytest.raises(costs.CostHardCapExceeded) as e:
        costs.add_cost("own", 0.01, part="speech")
    assert "$9.60" in str(e.value) and "render $13.00" in str(e.value)
    item = video(aws, "own")
    assert item["cost_hard_stop"]["cap"] == Decimal("9.6") and item["cost_hard_stop"]["render_usd_at_cross"] == Decimal("13.0") and item["cost_hard_stop"]["total_usd_at_cross"] == Decimal("14.59")
    assert item["cost_alert"]["threshold"] == Decimal("4.8") and item["unprofitable"]["revenue_usd"] == Decimal("8.496") and item["unprofitable"]["credits_charged"] == Decimal("24")
    assert {r["day"] for r in aws.Table("Usage").scan()["Items"]} == {"own:soft", "own:hard", "own:loss"}


def test_a_normal_4k_video_total_stays_quiet_and_the_alerts_come_at_their_thresholds(aws):
    aws.Table("Videos").put_item(Item=row("n4k", 12, "2160p", credits_charged=24, free_credits=0, credits_multiplier=2, c_render=Decimal("2.05")))
    costs.add_cost("n4k", 1.5, part="script")   # 3.55 in all: the normal 12-minute 4K video
    assert "cost_alert" not in video(aws, "n4k") and "unprofitable" not in video(aws, "n4k")
    costs.add_cost("n4k", 1.3, part="speech")   # 4.85: past the soft threshold 4.80 (render included), not stopped
    assert video(aws, "n4k")["cost_alert"]["total_usd_at_cross"] == Decimal("4.85") and "unprofitable" not in video(aws, "n4k")
    costs.add_cost("n4k", 4.0, part="stock")    # 8.85: more than the 8.496 it earned: unprofitable, still not stopped
    assert video(aws, "n4k")["unprofitable"]["total_usd_at_cross"] == Decimal("8.85") and "cost_hard_stop" not in video(aws, "n4k")


def test_a_video_made_on_free_credits_is_never_called_unprofitable_but_still_has_its_thresholds(aws):
    aws.Table("Videos").put_item(Item=row("free", 12, "1080p", credits_charged=12, free_credits=12))
    costs.add_cost("free", 2.6, part="script")
    item = video(aws, "free")
    assert "cost_alert" in item and "unprofitable" not in item


def test_a_short_video_that_cost_more_than_it_earned_is_flagged_even_under_the_soft_floor(aws):
    aws.Table("Videos").put_item(Item=row("tiny", 1, "1080p", credits_charged=1, free_credits=0, c_render=Decimal("0.10")))
    costs.add_cost("tiny", 0.4, part="script")   # 0.50 in all against 0.354 earned (the render is read with the row)
    assert video(aws, "tiny")["unprofitable"] is not None and "cost_alert" not in video(aws, "tiny")


def test_the_render_chunk_adds_its_cost_when_it_finishes_and_records_the_alerts_without_stopping(aws, caplog):
    aws.Table("Videos").put_item(Item=row("rend", 3, "2160p", credits_charged=6, free_credits=0, credits_multiplier=2, cost_usd=Decimal("0.4")))
    assert costs.add_render("rend", 10000.0) == pytest.approx(10000 * 0.0000166667)   # 0.17
    assert "unprofitable" not in video(aws, "rend")
    costs.add_render("rend", 100000.0)   # +1.67: 2.24 in all against 1.668 earned and a soft threshold of 1.50
    item = video(aws, "rend")
    assert float(item["c_render"]) == pytest.approx(110000 * 0.0000166667, abs=1e-5) and item["cost_alert"]["stage"] in ("producing", "unknown") and item["unprofitable"] is not None
    costs.add_render("rend", 1_000_000.0)   # +16.7: far past the hard cap: recorded, never raised (the render is already paid)
    assert video(aws, "rend")["cost_hard_stop"]["cap"] == Decimal("3.0")


def test_a_render_chunk_starts_only_while_the_total_is_under_the_hard_cap(aws, monkeypatch):
    from engine.handlers import render_chunk_handler as h
    monkeypatch.setattr(h.awsio, "head", lambda k: False)
    monkeypatch.setattr(h.awsio, "get_json", lambda k: {"frame": {"resolution": "1080p"}})
    monkeypatch.setattr(h, "chunk_timeline", lambda tl, lo, hi: {})
    rendered = []
    monkeypatch.setattr(h.pipeline, "render_chunk", lambda *a, **k: rendered.append(1) or {"frames": 3})
    monkeypatch.setattr(h.awsio, "upload", lambda *a, **k: None)

    class Ctx:
        memory_limit_in_mb = 4096
    owners_video(aws)
    ev = {"video_id": "own", "k": 0, "hash": "a" * 24, "timeline_key": "t", "lo": 0, "hi": 1, "frames": 3}
    with pytest.raises(costs.CostHardCapExceeded):
        h.handler(ev, Ctx())
    assert rendered == [] and float(video(aws, "own")["c_render"]) == 13.0   # nothing was rendered or paid for
    aws.Table("Videos").update_item(Key={"video_id": "own"}, UpdateExpression="SET #s = :c", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":c": "COMPLETE"})
    h.handler({**ev, "k": 1}, Ctx())   # an edit of a finished video is not a video being made: it renders
    assert rendered == [1]
    aws.Table("Videos").update_item(Key={"video_id": "own"}, UpdateExpression="SET #s = :c, c_render = :z", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":c": "ASSETS_CREATION", ":z": Decimal("2")})
    h.handler({**ev, "k": 2}, Ctx())   # a normal total: it renders and adds its own cost
    assert rendered == [1, 1]


def test_finalize_checks_the_total_before_it_stitches_and_refreshes_the_console_rows(aws, monkeypatch):
    from engine.handlers import finalize_handler as fh
    owners_video(aws)
    monkeypatch.setattr(fh.awsio, "get_json", lambda k: {"fps": 30, "duration": 1.0})
    with pytest.raises(costs.CostHardCapExceeded):
        fh.handler({"video_id": "own", "user_id": USER, "rev": 1, "mode": "final", "timeline_key": "t", "render": {"segments": [{"k": 0, "key": "k", "gbs": 5}], "audio": {"key": "a"}}}, None)
    assert float(video(aws, "own")["c_render"]) == 13.0   # finalize no longer adds the chunks' cost a second time
    src = open(os.path.join(os.path.dirname(__file__), "..", "lambdas", "engine", "handlers", "finalize_handler.py")).read()
    assert "check_total(video_id, final=True)" in src and "sum(s.get(\"gbs\"" not in src   # the chunks are billed by their own handler; finalize bills only the probe/plan/mark steps and its own run, each with a token


def test_the_console_rows_are_refreshed_with_the_total_at_the_end(aws):
    aws.Table("Videos").put_item(Item=row("fin", 12, "1080p", credits_charged=12, free_credits=0))
    costs.add_cost("fin", 2.6, part="script")   # 2.60: past the soft 2.40
    row0 = aws.Table("Usage").scan()["Items"][0]
    assert row0["total_usd"] == Decimal("2.6") and row0["render_usd"] == 0
    aws.Table("Videos").update_item(Key={"video_id": "fin"}, UpdateExpression="SET c_render = :r", ExpressionAttributeValues={":r": Decimal("0.45")})
    assert costs.check_total("fin", final=True) == pytest.approx(3.05)
    row1 = aws.Table("Usage").get_item(Key={"user_id": row0["user_id"], "day": row0["day"]})["Item"]
    assert row1["total_usd"] == Decimal("3.05") and row1["render_usd"] == Decimal("0.45") and row1["tracked_usd"] == Decimal("2.6")


def test_the_unprofitable_marker_and_the_log_line_are_stable(aws, caplog, capsys):
    aws.Table("Videos").put_item(Item=row("loss", 1, "1080p", credits_charged=1, free_credits=0))
    with caplog.at_level("WARNING"):
        costs.add_cost("loss", 0.4, part="script")
    line = [r.getMessage() for r in caplog.records if "VIDEO_UNPROFITABLE" in r.getMessage()]
    assert len(line) == 1 and "video=loss" in line[0] and "usd=0.4000" in line[0] and "revenue=0.35" in line[0] and "credits=1.0" in line[0]
    emf = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    assert any(e.get("VideoCostUnprofitable") == 1 and e["_aws"]["CloudWatchMetrics"][0]["Metrics"][0]["Name"] == "VideoCostUnprofitable" for e in emf)
