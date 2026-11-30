"""R264: the grace window (common/grace.py, docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md). A Create that says `grace: true` reserves the credits as today and starts NOTHING paid for `grace_seconds`; hold and start ride on the
resume route, a cancel in the window or in a hold is free (ledger reason `window_cancel`), the window is stored once (a replay never restarts it), old apps (no `grace`) are untouched. Moto and pure: no model, no AWS."""
import json
import time
import uuid
from decimal import Decimal

import pytest

from common import grace, ledger, plans, wallet
from tests.test_video_retry import BUCKET, USER, _body, _event, _item, env  # noqa: F401  (the fixture)

GENERATE = "/users/{user_id}/videos/generate"
RESUME = "/users/{user_id}/videos/{video_id}/resume"
CANCEL = "/users/{user_id}/videos/{video_id}/cancel"
PROMPT = "A short explainer about how black holes form"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("GRACE_WORKFLOW", "1")
    plans.set_config({})
    yield
    plans.set_config(None)


def create(env, user=USER, crid=None, **body):  # noqa: F811
    ev = {"pathParameters": {"user_id": user}, "headers": {}, "resource": GENERATE, "httpMethod": "POST", "requestContext": {"authorizer": {"claims": {"sub": user}}},
          "body": json.dumps({"prompt": PROMPT, "target_minutes": 1, **({"client_request_id": crid} if crid else {}), **body})}
    return env.sl.handler(ev, None)


def post(env, vid, resource, body=None, user=USER):  # noqa: F811
    ev = _event(vid, user=user, resource=resource)
    ev["body"] = json.dumps(body) if body is not None else None
    return env.sl.handler(ev, None)


def sent(env, i=-1):  # noqa: F811
    return json.loads(env.sfn.calls[i]["input"])


def wait_until_over(env, vid):  # noqa: F811
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET #g.#u = :p", ExpressionAttributeNames={"#g": "grace", "#u": "until"}, ExpressionAttributeValues={":p": Decimal(str(time.time() - 1))})


# ============================================================ old apps
def test_an_app_that_does_not_send_grace_gets_no_window_no_stamp_and_no_new_field(env):  # noqa: F811
    r = create(env, crid="old-app-0000001")
    assert r["statusCode"] == 202
    body = _body(r)
    assert "grace" not in body and "pay_rules" not in body and "phase" not in body
    it = _item(env, body["video_id"])
    assert "grace" not in it and "pay_rules" not in it and "price_parts" not in it
    assert "grace_s" not in sent(env)                     # the workflow starts at its entry: no extra state, no delay
    assert wallet.balance(USER)["balance"] == 4           # the 1-minute video was charged as always (5 welcome credits)


# ============================================================ the window
def test_grace_true_charges_as_today_and_opens_one_window_of_the_knob(env):  # noqa: F811
    t0 = time.time()
    r = create(env, grace=True, crid="new-app-00000001")
    body = _body(r)
    assert r["statusCode"] == 202 and body["pay_rules"] == "v3" and body["phase"] == "grace"
    g = body["grace"]
    assert g["state"] == "counting" and g["window_s"] == 10 and g["seconds_left"] in (9, 10) and g["credits"] == 1 and g["server_now"] and g["ends_at"] and g["max_hold_s"] == 600
    it = _item(env, body["video_id"])
    assert it["pay_rules"] == "v3" and it["grace"]["state"] == "counting" and t0 + 9 <= float(it["grace"]["until"]) <= time.time() + 10.5 and it["price_parts"] == "video=1"
    assert sent(env)["grace_s"] == 10                      # the workflow goes through V2Graced? first
    assert wallet.balance(USER)["balance"] == 4            # the credits are set aside now, starting will not charge again


def test_the_window_length_is_a_knob_and_zero_means_no_window_but_still_the_v3_rules(env):  # noqa: F811
    plans.set_config({"grace_seconds": 25})
    b = _body(create(env, grace=True, crid="new-app-00000002"))
    assert b["grace"]["window_s"] == 25 and sent(env)["grace_s"] == 25
    plans.set_config({"grace_seconds": 0})
    b = _body(create(env, grace=True, crid="new-app-00000003", target_minutes=2))
    assert "grace" not in b and b["pay_rules"] == "v3" and "grace_s" not in sent(env)
    assert "grace" not in _item(env, b["video_id"]) and _item(env, b["video_id"])["pay_rules"] == "v3"


def test_dont_wait_next_time_is_grace_false_same_rules_no_window(env):  # noqa: F811
    b = _body(create(env, grace=False, crid="new-app-00000004"))
    assert b["pay_rules"] == "v3" and "grace" not in b and "grace_s" not in sent(env)


def test_a_stack_whose_workflow_has_no_grace_states_never_opens_a_window(env, monkeypatch):  # noqa: F811
    monkeypatch.delenv("GRACE_WORKFLOW")
    b = _body(create(env, grace=True, crid="new-app-00000005"))
    assert "grace" not in b and b["pay_rules"] == "v3" and "grace_s" not in sent(env)


def test_grace_must_be_a_boolean(env):  # noqa: F811
    for bad in ("yes", 1, [True]):
        r = create(env, grace=bad)
        assert r["statusCode"] == 400 and "grace" in _body(r)["message"]
    assert env.sfn.calls == [] and wallet.balance(USER)["balance"] == 5


def test_a_replay_with_the_same_request_id_never_restarts_the_window_and_charges_once(env):  # noqa: F811
    first = _body(create(env, grace=True, crid="queued-grace-0001"))
    vid = first["video_id"]
    until = _item(env, vid)["grace"]["until"]
    time.sleep(1.1)
    again = create(env, grace=True, crid="queued-grace-0001")
    g = _body(again)["grace"]
    assert again["statusCode"] == 202 and _body(again)["video_id"] == vid and g["state"] == "counting" and g["seconds_left"] <= first["grace"]["seconds_left"] - 1   # what is LEFT, never a fresh 10
    assert _item(env, vid)["grace"]["until"] == until and len(env.sfn.calls) == 1 and wallet.balance(USER)["balance"] == 4


# ============================================================ hold and start
def test_hold_pauses_start_resumes_and_both_are_idempotent(env):  # noqa: F811
    vid = _body(create(env, grace=True, crid="new-app-00000006"))["video_id"]
    r = post(env, vid, RESUME, {"grace": "hold"})
    g = _body(r)["grace"]
    assert r["statusCode"] == 200 and g["state"] == "held" and g["hold_left_s"] in (599, 600) and g["hold_ends_at"] and _body(r)["phase"] == "grace"
    held_until = _item(env, vid)["grace"]["hold_until"]
    again = _body(post(env, vid, RESUME, {"grace": "hold"}))["grace"]
    assert again["state"] == "held" and _item(env, vid)["grace"]["hold_until"] == held_until      # a second hold does not extend it
    r = post(env, vid, RESUME, {"grace": "start"})
    assert r["statusCode"] == 200 and _body(r)["grace"]["state"] == "started" and "phase" not in _body(r)
    assert _body(post(env, vid, RESUME, {"grace": "start"}))["grace"]["state"] == "started"        # "Already started"
    assert _body(post(env, vid, RESUME, {"grace": "hold"}))["grace"]["state"] == "started"         # too late to hold: it has started
    assert wallet.balance(USER)["balance"] == 4                                                     # starting never charges again
    assert float(_item(env, vid)["grace"]["started_at"]) <= time.time()


def test_start_now_ends_the_window_at_once(env):  # noqa: F811
    vid = _body(create(env, grace=True, crid="new-app-00000007"))["video_id"]
    assert _body(post(env, vid, RESUME, {"grace": "start"}))["grace"]["state"] == "started"


def test_a_hold_after_the_window_ended_is_a_start(env):  # noqa: F811
    vid = _body(create(env, grace=True, crid="new-app-00000008"))["video_id"]
    wait_until_over(env, vid)
    assert _body(post(env, vid, RESUME, {"grace": "hold"}))["grace"]["state"] == "started"        # the window is over: whatever was tapped, it starts


def test_the_resume_route_refuses_what_it_cannot_do(env):  # noqa: F811
    vid = _body(create(env, grace=True, crid="new-app-00000009"))["video_id"]
    assert post(env, vid, RESUME, {"grace": "pause"})["statusCode"] == 400
    old = _body(create(env, crid="old-app-0000002", target_minutes=2))["video_id"]
    r = post(env, old, RESUME, {"grace": "hold"})
    assert r["statusCode"] == 409 and _body(r)["code"] == "no_window"
    assert post(env, vid, RESUME, {"grace": "hold"}, user="u2")["statusCode"] == 404             # not another person's video
    post(env, vid, CANCEL)
    assert post(env, vid, RESUME, {"grace": "hold"})["statusCode"] == 409 and _body(post(env, vid, RESUME, {"grace": "start"}))["code"] == "not_making"


# ============================================================ the workflow's check
def check(vid):
    return grace.check_step({"grace_step": True, "state": {"video_id": vid, "grace_s": 10, "user_id": USER}})


def test_the_check_waits_while_counting_and_goes_on_when_the_window_is_over(env):  # noqa: F811
    vid = _body(create(env, grace=True, crid="new-app-00000010"))["video_id"]
    out = check(vid)
    assert out["grace_wait_s"] in (1, 2) and "grace_done" not in out and out["video_id"] == vid and out["grace_s"] == 10
    wait_until_over(env, vid)
    out = check(vid)
    assert out["grace_done"] is True and "grace_wait_s" not in out and _item(env, vid)["grace"]["state"] == "started"


def test_the_check_goes_on_at_once_when_the_person_said_start(env):  # noqa: F811
    vid = _body(create(env, grace=True, crid="new-app-00000011"))["video_id"]
    post(env, vid, RESUME, {"grace": "start"})
    assert check(vid)["grace_done"] is True


def test_the_check_waits_five_seconds_while_held_and_a_hold_nobody_answers_ends_as_a_free_cancel(env):  # noqa: F811
    plans.set_config({"ledger_on": True})
    vid = _body(create(env, grace=True, crid="new-app-00000012"))["video_id"]
    post(env, vid, RESUME, {"grace": "hold"})
    assert check(vid)["grace_wait_s"] == 5
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET #g.hold_until = :p", ExpressionAttributeNames={"#g": "grace"}, ExpressionAttributeValues={":p": Decimal(str(time.time() - 1))})
    out = check(vid)
    assert out["grace_cancelled"] is True
    it = _item(env, vid)
    assert it["status"] == "CANCELLED" and it["cancel_reason"] == "hold_expired" and it["grace"]["state"] == "expired" and it["refunded"] is True
    assert wallet.balance(USER)["balance"] == 5                                                   # nothing was charged
    assert json.loads(it["cancel_detail"])["kind"] == "window"
    again = check(vid)
    assert again["grace_cancelled"] is True                                                         # the workflow ends; a second look changes nothing
    assert wallet.balance(USER)["balance"] == 5


def test_the_check_ends_the_workflow_for_a_video_that_is_gone_or_cancelled(env):  # noqa: F811
    vid = _body(create(env, grace=True, crid="new-app-00000013"))["video_id"]
    post(env, vid, CANCEL)
    assert check(vid)["grace_cancelled"] is True
    assert check(str(uuid.uuid4()))["grace_cancelled"] is True


# ============================================================ a free cancel
def test_a_cancel_in_the_window_is_free_and_leaves_the_right_ledger_rows(env):  # noqa: F811
    plans.set_config({"ledger_on": True})
    wallet.give_credits(USER, 5)
    vid = _body(create(env, grace=True, crid="new-app-00000014", target_minutes=3))["video_id"]
    assert wallet.balance(USER)["balance"] == 7
    r = post(env, vid, CANCEL)                                   # no token needed: nothing has started
    b = _body(r)
    assert r["statusCode"] == 200 and b["refunded"] == 3 and b["window"] is True and "kept" not in b
    it = _item(env, vid)
    assert it["status"] == "CANCELLED" and it["cancel_reason"] == "window" and it["grace"]["state"] == "cancelled" and wallet.balance(USER)["balance"] == 10
    ch = ledger.find_charge(USER, f"c-{vid}")
    assert ch["status"] == "stopped" and ch["reason"] == "window_cancel" and int(ch["returned"]) == 3 and ch["rets"][0]["reason"] == "window_cancel"
    assert _body(post(env, vid, CANCEL))["refunded"] == 0       # a second tap refunds nothing more
    assert len(env.sfn.calls) == 1


def test_a_cancel_during_a_hold_is_free_too(env):  # noqa: F811
    vid = _body(create(env, grace=True, crid="new-app-00000015"))["video_id"]
    post(env, vid, RESUME, {"grace": "hold"})
    r = post(env, vid, CANCEL)
    assert _body(r)["refunded"] == 1 and _item(env, vid)["status"] == "CANCELLED" and wallet.balance(USER)["balance"] == 5


def test_an_unlimited_account_gets_the_same_flow_with_a_zero_charge(env):  # noqa: F811
    wallet.set_unlimited(USER, True)
    plans.set_config({"ledger_on": True})
    b = _body(create(env, grace=True, crid="new-app-00000016"))
    assert b["grace"]["state"] == "counting" and b["grace"]["credits"] == 0                       # nothing is taken from an unlimited account: the card says 0
    before = wallet.balance(USER)["balance"]
    r = post(env, b["video_id"], CANCEL)
    assert r["statusCode"] == 200 and wallet.balance(USER)["balance"] == before and _item(env, b["video_id"])["status"] == "CANCELLED"


# ============================================================ what the apps read
def test_the_card_says_phase_grace_while_it_waits_and_nothing_when_it_started(env):  # noqa: F811
    vid = _body(create(env, grace=True, crid="new-app-00000017"))["video_id"]
    f = grace.card_fields(_item(env, vid))
    assert f["phase"] == "grace" and f["grace"]["state"] == "counting" and f["pay_rules"] == "v3"
    post(env, vid, RESUME, {"grace": "start"})
    f = grace.card_fields(_item(env, vid))
    assert "phase" not in f and f["grace"]["state"] == "started"
    assert grace.card_fields({"status": "ASSETS_CREATION"}) == {}                                 # a row without any of it: nothing new for an old app
    assert grace.view({"grace": {"state": "counting", "until": Decimal(str(time.time() - 5)), "seconds": 10}, "credits_charged": 2, "charge": "[{\"sk\": \"b\", \"n\": 2}]"})["state"] == "started"   # a countdown that ended is never drawn


def test_get_video_and_the_list_carry_the_window(env, monkeypatch):  # noqa: F811
    import get_video
    import list_videos
    vid = _body(create(env, grace=True, crid="new-app-00000018"))["video_id"]
    monkeypatch.setattr(get_video.boto3, "resource", lambda *a, **k: env.ddb)
    monkeypatch.setenv("VIDEOS_TABLE", "Videos")
    ev = {"pathParameters": {"user_id": USER, "video_id": vid}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}
    r = get_video.handler(ev, None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 409 and body["grace"]["state"] == "counting" and body["phase"] == "grace" and body["pay_rules"] == "v3" and "eta" not in body   # not "making" yet: no time left to promise
    assert list_videos.grace is grace                                                              # the list module imports the same helper (list_videos itself is exercised in tests/test_list_videos*.py)


def test_the_time_left_counts_from_the_end_of_the_window_not_from_create(env):  # noqa: F811
    from common import eta
    vid = _body(create(env, grace=True, crid="new-app-00000019"))["video_id"]
    it = _item(env, vid)
    assert eta.live(it) == {}                                       # nothing has started: the card says "starts in 10 s"
    post(env, vid, RESUME, {"grace": "hold"})
    held = _item(env, vid)
    assert eta.live(held) == {}
    post(env, vid, RESUME, {"grace": "start"})
    started = _item(env, vid)
    assert eta._started(started) == float(started["grace"]["started_at"])   # noqa: SLF001
    assert eta.live(started)["left_s"]["expected"] > 0


def test_capabilities_describe_the_window_for_the_apps():
    import capabilities_api
    g = capabilities_api.grace_info(plans.config())
    assert g["enabled"] is True and g["seconds"] == 10 and g["hold_max_s"] == 600 and g["staged_cancel"] is False and g["edit"] == {"pricing_on": False, "length_rule_on": False, "quote_field": "quote", "token_field": "price_token"}
    assert g["actions"]["hold"] == {"grace": "hold"} and g["cancel_preview"]["body"] == {"preview": True}
    assert set(g["copy"]["en"]) == set(g["copy"]["es"]) and "{credits}" in g["copy"]["en"]["grace.title"] and "créditos" in g["copy"]["es"]["grace.title"]
    plans.set_config({"grace_seconds": 0, "cancel_policy": "staged", "edit_pricing_on": True})
    g = capabilities_api.grace_info(plans.config())
    assert g["enabled"] is False and g["staged_cancel"] is True and g["edit"]["pricing_on"] is True


def test_the_workflow_has_the_grace_states_and_a_start_without_grace_s_skips_them():
    import os
    src = open(os.path.join(os.path.dirname(__file__), "..", "engine_v2.py")).read()
    for state in ("V2Graced?", "V2GraceCheck", "V2GraceWait", "V2GraceDone?", "V2GraceEnded"):
        assert f'"{state}"' in src
    assert 'is_present("$.grace_s"), sfn.Condition.number_greater_than("$.grace_s", 0)), g_check).otherwise(entry)' in src   # no `grace_s` (released apps, resumes, retries): straight to today's entry
