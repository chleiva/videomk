"""R209: 'Video clips are not available right now.' for an account that should have had clips, and the trace that finds the cause next time.

That sentence is `plan.video_upload.top`, said only when a clip refusal names NO plan that could fix it (`requires_plan` is None, i.e. no plan has `video_upload`).
Three places decide about clips and they must agree: `vidup.check` (the clip API and My media), `plans.check_create` through `plan_gate` (the Create launcher) and
`vidup.capabilities` (what the apps are told). The capabilities answer already let an unlimited (staff / test) account ignore the plan table; the other two did not,
so they refused what capabilities offered. Every refusal now leaves one structured line: VIDEO_CLIP_REFUSED {code, plan, unlimited, user (6 hex of a hash), path, status}."""
import json
import logging
import re

import boto3
import pytest

import plan_gate
from common import ops_switches, plans, vidup as V
from tests.test_plans import OPEN, USER, app_event, give_plan, plans_on  # noqa: F401  (fixtures)

OTHER = "88888888-aaaa-bbbb-cccc-222222222222"
CLIP = "a" * 32
SENTENCE = "Video clips are not available right now."


@pytest.fixture
def clips_on(plans_on, monkeypatch):
    monkeypatch.setenv("VIDUP_BUCKET", "vidup-test")
    monkeypatch.setenv("ALLOW_UNLIMITED_ACCOUNTS", "1")
    monkeypatch.delenv("UNLIMITED_DAILY_VIDEO_CLIPS", raising=False)
    ops_switches.set_state({})
    yield plans_on
    ops_switches.set_state({})


def unlimited(user, on=True):
    boto3.resource("dynamodb", region_name="us-west-2").Table("Flags").put_item(Item={"user_id": user, "unlimited": on})


def no_plan_has_clips(monkeypatch):
    for p in plans.ORDER:
        monkeypatch.setitem(plans.PLANS[p], "video_upload", False)


def create_gate(user, options):
    """The launcher's own check, as sf_launcher calls it."""
    gate = plan_gate.begin(user, app_event(user=user))
    return plan_gate.check(gate, options, "en", explicit_length=False, default_minutes=0.5)


def refusals(caplog):
    out = []
    for r in caplog.records:
        m = re.match(r"VIDEO_CLIP_REFUSED (\{.*\})$", r.getMessage())
        if m:
            out.append(json.loads(m.group(1)))
    return out


# ------------------------------------------------------------------ the three paths agree for an unlimited account
def test_an_unlimited_account_gets_clips_on_all_three_paths_even_when_the_plan_table_has_none(clips_on, monkeypatch):
    unlimited(OTHER)
    no_plan_has_clips(monkeypatch)
    plan, r = V.check(OTHER)                                                      # the clip API / My media: used to raise Refused "not available right now"
    assert plan == "max" and r["video_upload"] is True and r["video_clips_per_day"] == 500
    cap = V.capabilities(OTHER, plans.public_limits(plans.rights("max")), plans.config())
    assert cap["available"] is True and cap["clips_per_day"] == r["video_clips_per_day"] and cap["clips_per_video"] == r["video_clips_per_video"] and cap["requires_plan"] is None
    options = {"video_assets": [CLIP]}
    assert create_gate(OTHER, options) is None                                    # the launcher: used to answer 403 plan_video_upload


def test_plans_off_the_clip_check_still_knows_an_unlimited_account(clips_on, monkeypatch):
    unlimited(OTHER)
    monkeypatch.setenv("PLANS_ENABLED", "0")                                      # `entitlements.effective` knows no flag then; capabilities always read it
    plan, r = V.plan_rights(OTHER)
    cap = V.capabilities(OTHER, plans.public_limits(plans.rights("free")), plans.config())
    assert (plan, r["video_clips_per_day"]) == ("max", 500) and cap["clips_per_day"] == 500 and cap["available"] is True    # used to be ("free", 3) against 500


def test_the_unlimited_ceiling_is_one_number_for_check_and_capabilities(clips_on, monkeypatch):
    unlimited(OTHER)
    monkeypatch.setenv("UNLIMITED_DAILY_VIDEO_CLIPS", "7")
    assert V.check(OTHER)[1]["video_clips_per_day"] == 7
    assert V.capabilities(OTHER, plans.public_limits(plans.rights("free")), plans.config())["clips_per_day"] == 7


def test_an_ordinary_account_is_still_held_by_the_plan_table_on_all_three_paths(clips_on, monkeypatch):
    no_plan_has_clips(monkeypatch)
    with pytest.raises(V.Refused) as e:
        V.check(USER)
    body = e.value.error.body("en")
    assert e.value.error.code == "video_upload_plan" and e.value.error.requires_plan is None and body["message"] == SENTENCE        # THE sentence: no plan to point at
    cap = V.capabilities(USER, plans.public_limits(plans.rights("free")), plans.config())
    assert cap["available"] is False and cap["requires_plan"] is None
    refused = create_gate(USER, {"video_assets": [CLIP]})
    assert refused["statusCode"] == 403 and json.loads(refused["body"])["code"] == "plan_video_upload" and json.loads(refused["body"])["message"] == SENTENCE


def test_with_a_plan_that_has_clips_the_refusal_names_the_plan_not_right_now(clips_on, monkeypatch):
    monkeypatch.setitem(plans.PLANS["free"], "video_upload", False)               # only Free lacks it: Pro fixes it
    with pytest.raises(V.Refused) as e:
        V.check(USER)
    assert e.value.error.requires_plan == "pro" and "on your plan" in e.value.error.body("en")["message"]


# ------------------------------------------------------------------ the trace
def test_every_clip_refusal_leaves_one_structured_line_without_the_account_id(clips_on, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    no_plan_has_clips(monkeypatch)
    with pytest.raises(V.Refused):
        V.check(USER)
    create_gate(USER, {"video_assets": [CLIP]})
    V.capabilities(USER, plans.public_limits(plans.rights("free")), plans.config())
    seen = refusals(caplog)
    assert [(x["path"], x["code"]) for x in seen] == [("vidup.check", "video_upload_plan"), ("plans.check_create", "plan_video_upload"), ("vidup.capabilities", "video_upload_plan")]
    tag = plans.user_tag(USER)
    assert len(tag) == 6 and all(x["user"] == tag and x["unlimited"] is False and x["plan"] in ("free", "") for x in seen)
    text = " ".join(r.getMessage() for r in caplog.records)
    assert USER not in text and USER[:8] not in text                              # the id never appears, only 6 hex characters of its hash


def test_the_line_says_unlimited_for_a_test_account_and_covers_the_pause_the_quota_and_too_many_clips(clips_on, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    unlimited(OTHER)
    ops_switches.set_state({V.STOP_SWITCH: True})
    with pytest.raises(V.Paused):
        V.check(OTHER)
    ops_switches.set_state({})
    monkeypatch.setenv("UNLIMITED_DAILY_VIDEO_CLIPS", "1")
    _, r = V.check(OTHER)
    V.reserve_clip(OTHER, "max", r, plans.config())
    with pytest.raises(V.Refused):
        V.reserve_clip(OTHER, "max", r, plans.config())
    assert create_gate(OTHER, {"video_assets": [format(i, "032x") for i in range(1, 8)]}) is None      # R230: 7 clips are fine now
    assert create_gate(OTHER, {"video_assets": [format(i, "032x") for i in range(501)]})["statusCode"] == 403    # R230: 7 clips are fine now; 501 photos and videos are over the one technical total
    seen = {(x["path"], x["code"]): x for x in refusals(caplog)}
    assert set(seen) == {("vidup.check", "video_upload_paused"), ("vidup.reserve_clip", "video_upload_quota"), ("plans.check_create", "plan_photos_total")}
    assert all(x["unlimited"] is True and x["user"] == plans.user_tag(OTHER) for x in seen.values())
    assert seen[("vidup.reserve_clip", "video_upload_quota")]["status"] == 429


def test_the_clip_api_answers_and_logs_a_plan_refusal(clips_on, monkeypatch, caplog):
    import vidup_api as A
    caplog.set_level(logging.WARNING)
    no_plan_has_clips(monkeypatch)
    ev = app_event(user=USER, body={"size_bytes": 5_000_000, "content_type": "video/mp4", "use_audio": False}, resource="/users/{user_id}/video-uploads")
    ev["pathParameters"] = {"user_id": USER}
    ev["requestContext"]["http"] = {"method": "POST"}
    ev["rawPath"] = f"/users/{USER}/video-uploads"
    out = A.handler(ev, None)
    assert out["statusCode"] == 403 and json.loads(out["body"])["message"] == SENTENCE
    assert [(x["path"], x["code"]) for x in refusals(caplog)] == [("vidup.check", "video_upload_plan")]
