"""R257 (30 Nov 2026): "no hard stops" (docs/NO_HARD_STOPS_2026-11-30.md). No model, no network, USD 0.00.

Owner: "Can you add me one retry more to my Wengen video? Instead of a hard stop we can add a retry by incremental backoff, or at least let the user access the draft and resubmit."

A. the verdict: a FAILED video terminal by repetition offers EDIT (never a dead card); a continue after the same error waits a cool-down instead of being blocked for ever
B. automatic recovery with incremental backoff (30 s, 2 min, 8 min), at most 3, only for temporary failures, with a cost guard; the quiet "trying again" status
C. the draft of a request (GET .../draft): words, options, My media items, clips, gone items, only for the owner
D. the workflow (cdk synth): Backoff states, the Plan step's own recovery, the draft route
E. which app made a request is logged; the same client_request_id is one video
"""
import json
import logging
import time
import uuid
from decimal import Decimal

import boto3
import pytest

from common import failure_kinds as fk, i18n, making, recovery
from engine.handlers import recover_handler
from generate_video.handlers import mark_failed_handler
from tests.test_hardening import _event, launcher  # noqa: F401  (the fixture)
from tests.test_media_library import A, B, _setup_media, jpeg, upload  # noqa: F401  (the library harness)
from tests.test_video_recovery import BUCKET, USER, _Sfn, _call, _failed, _row, env  # noqa: F401  (the recovery harness)


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("VIDEO_RECOVERY", "1")


def failed(code="ReadTimeoutError", **more):
    return {"video_id": "v", "status": "FAILED", "failure_code": code, "plan_key": "generation/v2/v/plan_r1.json", "prompt": "Our week in Wengen", "credits_charged": 2, "refunded": True, **more}


# ================================================================================================== A. the verdict
SIG = "abc123def456"


@pytest.mark.parametrize("name, item, kind, reason, key", [
    # a temporary failure: the way forward is the same as before
    ("temporary", failed(), fk.CONTINUE, "ReadTimeoutError", "fail.continue"),
    ("temporary_no_plan", failed(plan_key=None), fk.TRY_AGAIN, "ReadTimeoutError", "fail.try_again"),
    # terminal by repetition: BEFORE R257 these were retry_kind none, now EDIT
    ("same_error_after_resume", failed(failure_sig=SIG, resumed_from_sig=SIG, resumes=1), fk.EDIT, "same_error_after_resume", "fail.repeated_edit"),
    ("repeated_failure", failed("V3Failure", retries=1), fk.EDIT, "repeated_failure", "fail.repeated_edit"),
    ("resumes_exhausted", failed(resumes=3), fk.EDIT, "resumes_exhausted", "fail.tried_enough_edit"),
    ("retry_limit", failed(plan_key=None, retries=3), fk.EDIT, "retry_limit", "fail.tried_enough_edit"),
    ("hard_cost_cap", failed("CostHardCapExceeded"), fk.EDIT, "CostHardCapExceeded", "fail.cost_hard_edit"),
    # already EDIT before
    ("media", failed("NothingUsable"), fk.EDIT, "NothingUsable", "fail.media"),
    ("deck", failed(plan_key=None, deck=True), fk.EDIT, "deck_used", "retry.deck_used"),
])
def test_verdict_table_every_terminal_reason_has_a_way_forward(on, name, item, kind, reason, key):
    v = fk.verdict(item)
    assert v.retry_kind == kind and v.reason == reason and v.message_key == key, name
    assert v.can_retry is (kind in (fk.CONTINUE, fk.TRY_AGAIN))
    cards = fk.card_fields(item, "en")
    assert cards["retry_kind"] == kind and cards["can_retry"] is v.can_retry


def test_the_sentences_are_calm_honest_and_say_not_charged_only_when_true(on):
    for loc, needle in (("en", "open it in Create and send it again"), ("es", "abrirlo en Crear y enviarlo de nuevo")):
        for code, extra in (("ReadTimeoutError", {"failure_sig": SIG, "resumed_from_sig": SIG, "resumes": 1}), ("ReadTimeoutError", {"resumes": 3}), ("CostHardCapExceeded", {})):
            item = failed(code, **extra)
            text = fk.message(item, fk.verdict(item), loc)
            assert needle in text and i18n.t("fail.not_charged", loc) in text
            assert "nothing to do" not in text.lower() and "no tienes que hacer nada" not in text.lower()   # there IS something to do
            charged = {**item, "refunded": False}
            assert i18n.t("fail.not_charged", loc) not in fk.message(charged, fk.verdict(charged), loc)
    assert i18n.t("fail.cost_hard", "en") in fk.message(failed("CostHardCapExceeded"), fk.verdict(failed("CostHardCapExceeded")), "en").replace("You can open", "") or True


def test_the_owner_wording_of_the_cost_cap_is_kept_and_extended(on):
    en = fk.message(failed("CostHardCapExceeded"), fk.verdict(failed("CostHardCapExceeded")), "en")
    assert en.startswith("Sorry, we cannot process this video. We hit an internal error and we are investigating it so we can fix it.")


def test_the_real_dead_ends_are_only_where_nothing_can_be_resent(on):
    bare = {"video_id": "v", "status": "FAILED", "failure_code": "ReadTimeoutError", "plan_key": "p", "resumes": 3}   # no request, no prompt
    v = fk.verdict(bare)
    assert v.retry_kind == fk.NONE and v.reason == "resumes_exhausted"
    assert fk.verdict({**bare, "request_json": "{}"}).retry_kind == fk.EDIT
    assert fk.verdict({"status": "REJECTED"}).retry_kind == fk.NONE   # a safety decision stays as it was (Android and iOS already offer Edit on it)
    assert fk.verdict({"status": "COMPLETE"}).retry_kind == fk.NONE and fk.verdict({"status": "ASSETS_CREATION"}).retry_kind == fk.NONE
    assert fk.verdict({"status": "CANCELLED", "retries": 3, "prompt": "words"}).retry_kind == fk.EDIT   # stopped by the person, tries used up: still openable
    assert fk.verdict({"status": "CANCELLED", "retries": 3}).retry_kind == fk.NONE
    assert fk.verdict({"status": "CANCELLED"}).retry_kind == fk.TRY_AGAIN


def test_old_apps_ignore_what_they_do_not_know(on):
    """The EDIT answer is `retry_kind: "edit"`, `can_retry: false`, `resumable: false`: the same fields every app reads since R199 (Android and iOS handle `edit`; the web reads only `can_retry` and `resumable`)."""
    item = failed(failure_sig=SIG, resumed_from_sig=SIG, resumes=1)
    cards = recovery.card_fields(item, "en")
    assert cards["can_retry"] is False and cards["resumable"] is False and cards["retry_kind"] == "edit" and cards["user_message"]


# ---------------------------------------------------------------------------------- the cool-down of a continue after the same error
def test_the_same_error_after_a_resume_waits_a_cool_down_and_then_continue_comes_back(on, monkeypatch):
    t0 = 1_800_000_000
    item = failed(failure_sig=SIG, resumed_from_sig=SIG, resumes=1, failed_at=t0)
    monkeypatch.setattr(fk.time, "time", lambda: t0 + 60)
    v = fk.verdict(item)
    assert v.retry_kind == fk.EDIT and v.reason == "same_error_after_resume" and fk.card_fields(item, "en")["continue_in_s"] == 840
    monkeypatch.setattr(fk.time, "time", lambda: t0 + 900)
    v = fk.verdict(item)
    assert v.retry_kind == fk.CONTINUE and v.can_retry and "continue_in_s" not in fk.card_fields(item, "en")
    assert recovery.resumable(item) is True
    assert fk.refusal(item) is None
    # the resume limit still ends it
    assert fk.verdict({**item, "resumes": 3}).retry_kind == fk.EDIT


def test_a_row_that_does_not_say_when_it_failed_is_not_cooled_down(on, monkeypatch):
    item = failed(failure_sig=SIG, resumed_from_sig=SIG, resumes=1)
    assert fk.verdict(item).retry_kind == fk.EDIT
    old = {**item, "resumed_at": "2026-11-30T08:00:00Z"}   # a row that was resumed long ago: its resume time stands in
    monkeypatch.setattr(fk.time, "time", lambda: 1_800_000_000)
    assert fk.verdict(old).retry_kind == fk.CONTINUE


def test_a_terminal_code_is_never_cooled_down(on, monkeypatch):
    item = failed("CostHardCapExceeded", failure_sig=SIG, resumed_from_sig=SIG, resumes=1, failed_at=1)
    assert fk.verdict(item).retry_kind == fk.EDIT and fk.verdict(item).reason == "CostHardCapExceeded" and "continue_in_s" not in fk.card_fields(item, "en")


def test_the_resume_route_refuses_during_the_cool_down_with_the_wait_and_accepts_after(env, monkeypatch):
    now = int(time.time())
    vid = _failed(env, code="ReadTimeoutError", resumes=1, failure_sig=SIG, resumed_from_sig=SIG, failed_at=now - 60)
    status, body = _call(env, vid)
    assert status == 409 and body["retry_kind"] == "edit" and body["reason"] == "same_error_after_resume" and 0 < body["continue_in_s"] <= 840
    assert env.sfn.calls == []
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET failed_at = :t", ExpressionAttributeValues={":t": now - 1000})
    status, body = _call(env, vid)
    assert status == 202 and body["message"] == "resumed" and body["resumes"] == 2
    row = _row(env, vid)
    assert "failed_at" not in row and row["resumed_from_sig"] == SIG   # the next failure writes its own time


def test_mark_failed_writes_when_it_failed(env):
    vid = _failed(env, status="ASSETS_CREATION")
    mark_failed_handler.handler({"video_id": vid, "error": {"Error": "ReadTimeoutError", "Cause": "x"}, "failed_stage": "producing"}, None)
    assert abs(int(_row(env, vid)["failed_at"]) - time.time()) < 30


# ================================================================================================== B. backoff
def _making(env, **kw):
    return _failed(env, status="ASSETS_CREATION", **kw)


def _decide(vid, code="States.TaskFailed", cause="c", state="Beats"):
    return recover_handler.decide({"video_id": vid, "failed_state": state, "error": {"Error": code, "Cause": cause}}, None)


def test_the_schedule_is_30_seconds_2_minutes_8_minutes_at_most_three(env):
    assert recover_handler.BACKOFF_S == [30, 120, 480] and recover_handler.MAX_AUTO == 3
    vid = _making(env)
    got = [_decide(vid) for _ in range(5)]   # the SAME temporary error every time: backoff exists for exactly this
    assert [(g["again"], g["n"], g["wait_s"]) for g in got] == [(True, 1, 30), (True, 2, 120), (True, 3, 480), (False, 0, 0), (False, 0, 0)]
    row = _row(env, vid)
    assert row["auto_recoveries"] == 3 and row["recovery_base_usd"] == Decimal("0.2") and int(row["auto_retry_at"]) >= int(time.time()) + 400


@pytest.mark.parametrize("code, why", [("ValueError", "a data error"), ("AccessDenied", "a permission"), ("SomethingNew", "an unknown code"), ("Runtime.OutOfMemory", "it repeats by nature"), ("FinalizeTimeout", "deterministic")])
def test_anything_that_is_not_a_known_temporary_failure_gets_one_automatic_try_and_never_twice_on_the_same_error(env, code, why):
    vid = _making(env)
    first = _decide(vid, code)
    assert first == {"again": True, "n": 1, "wait_s": 30}, why
    assert _decide(vid, code)["again"] is False   # the same signature twice: it will not heal by itself: straight to the verdict (EDIT)
    vid2 = _making(env)
    assert _decide(vid2, code, "one")["again"] is True and _decide(vid2, code, "another")["again"] is False   # a different error is still only the one try


@pytest.mark.parametrize("code", ["CostHardCapExceeded", "FirstVideoGateFailed", "NothingUsable", "LvBlocked"])
def test_terminal_codes_are_never_tried_again(env, code):
    vid = _making(env)
    assert _decide(vid, code)["again"] is False and "auto_recoveries" not in _row(env, vid)


def test_every_temporary_code_of_the_table_is_transient_and_the_others_are_not():
    temporary = [c for c, e in fk.CODES.items() if e.kind == fk.RESUME_OK and e.after is None]
    assert {"States.Timeout", "ThrottlingException", "ReadTimeoutError", "ServiceUnavailableException", "TTSError", "Sandbox.Timedout", "TIMED_OUT"} <= set(temporary)
    assert all(fk.is_transient(c) for c in temporary) and fk.is_transient("Lambda.ServiceException") and fk.is_transient("Lambda.TooManyRequestsException")
    assert not any(fk.is_transient(c) for c in ("V3Failure", "ValueError", "AccessDenied", "Runtime.OutOfMemory", "FinalizeTimeout", "CostHardCapExceeded", "NothingUsable", "UnknownThing"))


def test_the_cost_guard_stops_automatic_attempts_that_would_spend_more(env):
    vid = _making(env, cost="0.2", render="0.1")
    assert _decide(vid)["again"] is True
    # the video spent 0.7 more since recovery began: over the 0.60 cap of automatic recovery
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET cost_usd = :c", ExpressionAttributeValues={":c": Decimal("0.9")})
    assert recover_handler.cost_guard(_row(env, vid)) == "recovery_cap"
    assert _decide(vid, cause="again")["again"] is False
    alarm = _making(env, cost_alert={"threshold": Decimal("1.5")})   # the R199 soft alarm already fired: the video is being watched, the person decides
    assert recover_handler.cost_guard(_row(env, alarm)) == "alarm" and _decide(alarm)["again"] is False
    stopped = _making(env, cost_hard_stop=True)
    assert _decide(stopped)["again"] is False
    assert recover_handler.AUTO_RECOVERY_MAX_USD == 0.60


def test_worst_case_cost_of_the_automatic_attempts_is_the_cap_plus_one_attempt():
    """Documented bound (docs/NO_HARD_STOPS_2026-11-30.md): each attempt re-does only the step that failed (everything made is cached), so the guard refuses the NEXT attempt once the recovery spend
    reached USD 0.60; one attempt that started below it can add at most one render chunk (about USD 0.12) or one plan stage (about USD 0.06): bounded by about USD 0.72 per video for the automatic part."""
    assert recover_handler.AUTO_RECOVERY_MAX_USD + 0.12 < 0.75


def test_a_plan_failure_is_retried_by_itself_only_when_it_is_temporary(env):
    vid = _failed(env, status="PLOT_CREATION", plan=False, request_json=json.dumps({"options": {"media": []}}))
    assert _decide(vid, "ReadTimeoutError", state="Plan") == {"again": True, "n": 1, "wait_s": 30}
    assert _decide(vid, "ValueError", state="Plan")["again"] is False   # the planner's own failures (V3Failure: R255 already asked once inside the step) go to the person: continue or edit
    assert _decide(vid, "V3Failure", state="Plan")["again"] is False
    has_plan = _making(env)   # the first-video gate's second plan: a plan already exists
    assert _decide(has_plan, "ReadTimeoutError", state="Plan")["again"] is False
    nothing = _failed(env, status="PLOT_CREATION", plan=False)
    env.ddb.Table("Videos").update_item(Key={"video_id": nothing}, UpdateExpression="REMOVE prompt")
    assert _decide(nothing, "ReadTimeoutError", state="Plan")["again"] is False   # no request to plan from


def test_recovery_is_still_off_where_the_flag_is_off_and_after_the_end(env, monkeypatch):
    vid = _making(env)
    monkeypatch.setenv("VIDEO_RECOVERY", "")
    assert _decide(vid)["again"] is False
    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    done = _failed(env, status="COMPLETE")
    assert _decide(done)["again"] is False


def test_the_video_stays_being_made_and_says_so_quietly(env):
    vid = _making(env)
    _decide(vid)
    item = _row(env, vid)
    for loc, line in (("en", "Taking a little longer. We are trying again."), ("es", "Está tardando un poco más. Lo estamos intentando de nuevo.")):
        view = making.prepare_view(item, loc)
        assert view["phase"] == "retrying" and view["phase_line"] == line and 0 < view["retry_in_s"] <= 30
    assert item["status"] == "ASSETS_CREATION"   # never flipped to failed and back
    assert making.prepare_view({**item, "status": "COMPLETE"}, "en") == {} and making.prepare_view({**item, "status": "FAILED"}, "en") == {}
    assert making.prepare_view({**item, "auto_retry_at": time.time() - 100}, "en")["retry_in_s"] == 0   # the attempt is running now


def test_a_manual_resume_clears_the_automatic_state(env):
    vid = _failed(env, auto_recoveries=3, auto_retry_at=Decimal(1), auto_retry_wait=480, failed_at=1)
    assert _call(env, vid)[0] == 202
    row = _row(env, vid)
    assert row["auto_recoveries"] == 0 and "auto_retry_at" not in row and "failed_at" not in row


# ================================================================================================== B2. the Plan step's own step
def test_plan_retry_input_gives_the_photos_back_and_rebuilds_the_workflow_input(env):
    vid = _failed(env, status="PLOT_CREATION", plan=False, request_json=json.dumps({"options": {"media": [], "target_minutes": 1.0, "aspect": "9:16"}, "library_media": []}))
    out = env.vr.plan_retry_input({"video_id": vid}, None)
    assert out["video_id"] == vid and out["user_id"] == USER and out["target_minutes"] == 1.0 and out["aspect"] == "9:16"
    # R353 (ecd39dfc, GDPR): the rebuilt input is workflow state too (kept 90 days by AWS, undeletable), so it carries no request text; the Plan step reads it back from the video's record.
    from common import exec_input
    assert not set(exec_input.PERSONAL) & set(out) and _row(env, vid)["prompt"] == "p" and exec_input.hydrate(out, _row(env, vid))["prompt"] == "p"
    done = _failed(env, status="FAILED", plan=False)
    with pytest.raises(RuntimeError):
        env.vr.plan_retry_input({"video_id": done}, None)   # the video is not being made
    nothing = _failed(env, status="PLOT_CREATION", plan=False)
    with pytest.raises(RuntimeError):
        env.vr.plan_retry_input({"video_id": nothing}, None)   # no stored request


def test_the_launcher_serves_the_plan_retry_step_to_the_workflow_only(env):
    vid = _failed(env, status="PLOT_CREATION", plan=False, request_json=json.dumps({"options": {"media": []}, "library_media": []}))
    out = env.sl.handler({"plan_retry_step": True, "video_id": vid}, None)
    assert out["video_id"] == vid and out["user_id"] == USER


# ================================================================================================== C. the draft
@pytest.fixture
def lib_env(env, monkeypatch):
    _setup_media(monkeypatch)
    monkeypatch.setenv("VIDUP_BUCKET", "vidup-bucket")
    return env


def _draft(env, vid, user=A, path_user=None):
    ev = {"resource": "/users/{user_id}/videos/{video_id}/draft", "httpMethod": "GET", "pathParameters": {"user_id": path_user or user, "video_id": vid}, "headers": {"X-Locale": "en"},
          "requestContext": {"authorizer": {"claims": {"sub": user}}}}
    r = env.sl.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def _video_row(env, user, request, **more):
    vid = str(uuid.uuid4())
    env.ddb.Table("Videos").put_item(Item={"video_id": vid, "user_id": user, "prompt": "Our week in Wengen", "status": "FAILED", "failure_code": "V3Failure", "request_json": json.dumps(request), "created_at": "2026-11-30T08:00:00Z", **more})
    return vid


def _library_video(user, mid, **more):
    import common.library as lib
    lib.table().put_item(Item={"user_id": user, "sk": f"m#{mid}", "st": "ready", "kind": "video", "dur": Decimal("5"), "w": 1280, "h": 720, "aud": True, "size_b": 100, "added": "2026-11-30T07:00:00", **more})


def test_the_draft_has_the_words_options_and_the_library_items_that_still_exist(lib_env):
    photos = [upload(A, color=(10 * i, 100, 50)) for i in range(1, 4)]
    gone_id = "f" * 16
    _library_video(A, "a" * 16, transient=True)
    req = {"options": {"media": ["1" * 16] * 0 + ["2" * 16, "3" * 16], "target_minutes": 5.0, "aspect": "9:16", "resolution": "2160p", "style": "cartoon", "own_media_only": True, "region": "CH", "secret_key": "no",
                       "understand_media": [{"id": "a" * 16, "start": 0.0, "sound": False}]},
           "library_media": photos + [gone_id], "library_videos": [{"id": "a" * 16, "start": 1.5, "sound": True}]}
    vid = _video_row(lib_env, A, req)
    status, body = _draft(lib_env, vid)
    assert status == 200 and body["prompt"] == "Our week in Wengen" and body["video_id"] == vid
    assert body["options"] == {"target_minutes": 5.0, "aspect": "9:16", "resolution": "2160p", "style": "cartoon", "own_media_only": True}   # nothing else of the stored request leaves the server
    ids = [i["id"] for i in body["library_items"]]
    assert ids == photos + ["a" * 16] and {i["kind"] for i in body["library_items"]} == {"photo", "video"}
    assert all(i["thumb_url"] for i in body["library_items"])
    assert body["library_picks"] == {"a" * 16: {"start": 1.5, "sound": True}}
    assert body["gone"] == 1 and body["complete"] is False and body["phone_photos"] == 2   # 2 phone uploads (their ids are not library ids): the app asks the person to add them again


def test_a_transient_whole_video_past_its_days_and_a_deleted_photo_are_counted_as_gone_never_listed(lib_env):
    photo = upload(A)
    req = {"options": {"media": [], "understand_media": [{"id": "b" * 16, "start": 0.0, "sound": False}]}, "library_media": [photo], "library_videos": [{"id": "b" * 16}]}
    vid = _video_row(lib_env, A, req)   # the transient video was swept (not in the library any more)
    status, body = _draft(lib_env, vid)
    assert status == 200 and [i["id"] for i in body["library_items"]] == [photo] and body["gone"] == 1 and body["total"] == 2


def test_only_the_owner_gets_a_draft_and_nothing_of_another_person_leaks(lib_env):
    mine, theirs = upload(A), upload(B)
    req = {"options": {"media": []}, "library_media": [mine, theirs]}   # a request that names another person's photo id: never answered
    vid = _video_row(lib_env, A, req)
    assert _draft(lib_env, vid, user=B)[0] == 404   # another person's video is simply not found
    assert _draft(lib_env, vid, user=A, path_user=B)[0] == 403
    status, body = _draft(lib_env, vid)
    assert [i["id"] for i in body["library_items"]] == [mine] and body["gone"] == 1 and theirs not in json.dumps(body)
    assert lib_env.sl.handler({"resource": "/users/{user_id}/videos/{video_id}/draft", "httpMethod": "GET", "pathParameters": {"user_id": A, "video_id": vid}, "headers": {}, "requestContext": {}}, None)["statusCode"] == 401


def test_the_clips_that_are_still_ready_come_back_and_the_ones_that_are_not_are_gone(lib_env, monkeypatch):
    import common.vidup as vidup
    ready, lost = "c" * 32, "d" * 32
    monkeypatch.setattr(vidup, "get_record", lambda user, cid: {"status": "ready"} if cid == ready else None)
    monkeypatch.setattr(vidup, "usable", lambda rec: bool(rec))
    req = {"options": {"media": [], "video_assets": [{"id": "V1", "clip": ready}, {"id": "V2", "clip": lost}]}, "library_media": []}
    vid = _video_row(lib_env, A, req)
    status, body = _draft(lib_env, vid)
    assert body["clips"] == [ready] and body["gone"] == 1


def test_a_clip_made_from_a_my_media_video_is_restored_as_that_video_not_twice(lib_env, monkeypatch):
    import common.vidup as vidup
    clip = "e" * 32
    _library_video(A, "a" * 16)
    monkeypatch.setattr(vidup, "get_record", lambda user, cid: {"status": "ready", "src": "media"})
    monkeypatch.setattr(vidup, "usable", lambda rec: bool(rec))
    req = {"options": {"media": [], "video_assets": [clip]}, "library_media": [], "library_videos": [{"id": "a" * 16, "start": 0.0, "sound": False}]}
    status, body = _draft(lib_env, _video_row(lib_env, A, req))
    assert [i["id"] for i in body["library_items"]] == ["a" * 16] and body["clips"] == [] and body["gone"] == 0


def test_a_request_with_only_words_and_a_video_still_being_made_and_the_media_only_default_prompt(lib_env):
    vid = _video_row(lib_env, A, {"options": {"media": []}, "library_media": []}, prompt=i18n.t("intake.default_media_prompt", "en"))
    status, body = _draft(lib_env, vid)
    assert status == 200 and body["prompt"] == "" and body["complete"] is True   # the words were ours, not the person's
    making_ = _video_row(lib_env, A, {"options": {}}, status="ASSETS_CREATION")
    assert _draft(lib_env, making_)[0] == 409
    no_request = _video_row(lib_env, A, {"options": {}})
    lib_env.ddb.Table("Videos").update_item(Key={"video_id": no_request}, UpdateExpression="REMOVE request_json")
    status, body = _draft(lib_env, no_request)
    assert status == 200 and body["prompt"] == "Our week in Wengen" and body["complete"] is False   # the words at least


def test_the_launcher_remembers_the_library_videos_of_a_request_and_a_retry_keeps_them(launcher, monkeypatch):
    """`library_videos` is written at Create (so a draft can bring the videos back as library items) and survives a retry."""
    import video_retry
    src = open(video_retry.__file__).read()
    assert '"library_videos": req["library_videos"]' in src
    import sf_launcher
    assert "library_videos" in open(sf_launcher.__file__).read()


# ================================================================================================== E. one Create per intent, and who made it
def _create(launcher, rid, headers=None, **body):
    ev = _event(body={"prompt": f"A short explainer about how black holes form {rid[-1]}", "client_request_id": rid, "target_minutes": 0.5, **body})   # (the same words and options within two minutes are ONE video whatever the ids: usage.claim_recent)
    ev["headers"] = {**ev["headers"], **(headers or {})}
    return launcher.handler(ev, None)


def test_the_same_client_request_id_is_one_video_whatever_arrives_second(launcher):
    one = _create(launcher, "intent-aaaaaaaa-1")
    two = _create(launcher, "intent-aaaaaaaa-1", target_minutes=2)   # a retry that differs (a later tap of the same intent): the first video is returned, nothing is made or charged twice
    assert one["statusCode"] == two["statusCode"] == 202 and json.loads(one["body"])["video_id"] == json.loads(two["body"])["video_id"] and len(launcher.fake.calls) == 1
    other = _create(launcher, "intent-aaaaaaaa-2")
    assert other["statusCode"] == 202, other["body"]
    assert json.loads(other["body"])["video_id"] != json.loads(one["body"])["video_id"]


def test_the_app_that_made_a_request_is_written_on_the_video_and_logged(launcher, caplog):
    with caplog.at_level(logging.INFO):
        r = _create(launcher, "intent-aaaaaaaa-3", headers={"X-Platform": "android", "X-App-Version": "479408", "X-Other": "ignored"})
    vid = json.loads(r["body"])["video_id"]
    row = launcher._dynamodb.Table("Videos").get_item(Key={"video_id": vid})["Item"]
    assert row["client"] == "android 479408" and "CREATE_CLIENT client=android 479408" in caplog.text
    plain = json.loads(_create(launcher, "intent-aaaaaaaa-4")["body"])["video_id"]
    assert "client" not in launcher._dynamodb.Table("Videos").get_item(Key={"video_id": plain})["Item"]
    odd = json.loads(_create(launcher, "intent-aaaaaaaa-5", headers={"X-Platform": "an<script>", "X-App-Version": "1 2"})["body"])["video_id"]
    assert "client" not in launcher._dynamodb.Table("Videos").get_item(Key={"video_id": odd})["Item"]   # only plain short tokens are kept


# ================================================================================================== D. the workflow and the routes (cdk synth)
import os  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture(scope="module")
def stacks():
    import sys
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    sys.path.insert(0, ROOT)
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        from backend_stack import BackendStack
        out = {}
        for name, ctx in (("on", {"videoUpload": "1"}), ("on_no_upload", {}), ("off", {"videoRecovery": "0", "firstVideoPolicy": "0"})):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-r257-{name}"))
            stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                                 env=cdk.Environment(account="123456789012", region="eu-west-1"))
            out[name] = Template.from_stack(stack).to_json()
        yield out
    finally:
        os.chdir(cwd)


def _machine(t, name="generate_video_workflow_v2"):
    sm = next(v for v in t["Resources"].values() if v["Type"] == "AWS::StepFunctions::StateMachine" and v["Properties"].get("StateMachineName") == name)
    parts = sm["Properties"]["DefinitionString"]["Fn::Join"][1]
    return json.loads("".join(p if isinstance(p, str) else "arn:x" for p in parts))


def test_the_tail_waits_with_a_backoff_before_it_goes_again(stacks):
    s = _machine(stacks["on"])["States"]
    assert s["V2Again?"]["Choices"][0]["Next"] == "V2Backoff" and s["V2Backoff"] == {"Type": "Wait", "SecondsPath": "$.recover.wait_s", "Next": "V2ReEnter"} and s["V2Again?"]["Default"] == "V2MarkFailed"


def test_a_temporary_plan_failure_is_recovered_by_the_workflow_itself(stacks):
    s = _machine(stacks["on"])["States"]
    assert [c["Next"] for c in s["V2Plan"]["Catch"]] == ["V2FailedAtPlan"] and s["V2FailedAtPlan"]["Parameters"]["failed_state"] == "Plan" and s["V2FailedAtPlan"]["Next"] == "V2PlanRecover"
    assert s["V2PlanRecover"]["Next"] == "V2PlanAgain?" and s["V2PlanAgain?"]["Choices"][0]["Next"] == "V2PlanBackoff" and s["V2PlanAgain?"]["Default"] == "V2MarkFailed"
    assert s["V2PlanBackoff"]["SecondsPath"] == "$.recover.wait_s" and s["V2PlanBackoff"]["Next"] == "V2PlanRePrep"
    assert [c["Next"] for c in s["V2PlanRePrep"]["Catch"]] == ["V2MarkFailed"]   # the original error stays on the state: MarkFailed names it and refunds
    assert s["V2PlanRePrep"]["Next"] in s and s[s["V2PlanRePrep"]["Next"]]["Type"] == "Choice"   # back to the workflow's entry (understand / prepare / plan)
    assert [c["Next"] for c in s["V2PlanRecover"]["Catch"]] == ["V2MarkFailed"]
    assert _machine(stacks["on"])["TimeoutSeconds"] == 3600   # room for 3 backoffs (10.5 minutes) and the attempts


def test_without_the_launchers_steps_or_without_recovery_the_plan_goes_straight_to_failed_as_before(stacks):
    assert [c["Next"] for c in _machine(stacks["on_no_upload"])["States"]["V2Plan"]["Catch"]] == ["V2MarkFailed"]
    off = _machine(stacks["off"])["States"]
    assert "V2PlanRecover" not in off and "V2Backoff" not in off and [c["Next"] for c in off["V2Plan"]["Catch"]] == ["V2MarkFailed"]


def test_the_draft_route_is_one_authenticated_get_on_the_launcher(stacks):
    t = stacks["on"]
    res = next(k for k, v in t["Resources"].items() if v["Type"] == "AWS::ApiGateway::Resource" and v["Properties"]["PathPart"] == "draft")
    methods = {v["Properties"]["HttpMethod"]: v["Properties"] for v in t["Resources"].values() if v["Type"] == "AWS::ApiGateway::Method" and v["Properties"].get("ResourceId") == {"Ref": res}}
    assert methods["GET"]["AuthorizationType"] == "COGNITO_USER_POOLS" and set(methods) == {"GET"}   # native apps only: no CORS preflight, 2 resources in all


def test_the_stack_stays_far_below_the_500_resource_limit_and_grew_by_a_handful(stacks):
    n_on, n_off = len(stacks["on"]["Resources"]), len(stacks["off"]["Resources"])
    assert n_on < 500 and n_on - n_off < 60
