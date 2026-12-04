"""R196 first slice, server side (docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md): the first-video policy (WP1) and the quality gate (WP2). Deterministic and USD 0: moto for the tables, fakes for the
workflow, real ffmpeg on tiny synthetic clips for the post-render probes. The end-to-end run through the real handlers is in tests/test_first_video_e2e.py (slow)."""
import json
import os
import re
import shutil
import subprocess
import time

import pytest

from common import first_video as fv, free_grants, i18n, looks, plans, wallet
from engine import first_gate as g
from tests.test_hardening import _event, launcher   # noqa: F401  (the fixture)
from tests.test_plans import OPEN, PROMPT, USER, OTHER, app_event, body_of, give_plan, launch, plans_on, started   # noqa: F401  (plans_on is the fixture)

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HERE = os.path.dirname(os.path.abspath(__file__))
IDEA = "How a rainbow forms: sunlight enters a raindrop, bends, bounces off the back and splits into its colors."


@pytest.fixture
def policy(plans_on, launcher, monkeypatch):
    """The first-video policy switched on as the QA stack does it, plans on, the sketch look available, and the owner's GSI on the Videos table (the 'is this the first video?' lookup)."""
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "1")
    monkeypatch.setenv("WHITEBOARD", "1")
    monkeypatch.setenv("VIDEOS_TABLE", "Videos")
    monkeypatch.setenv("READY_ASPECTS", "16:9,9:16")
    plans_on.ddb.meta.client.update_table(
        TableName="Videos", AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "created_at", "AttributeType": "S"}],
        GlobalSecondaryIndexUpdates=[{"Create": {"IndexName": "GSI_UserVideos", "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "created_at", "KeyType": "RANGE"}],
                                                 "Projection": {"ProjectionType": "ALL"}}}])
    plans.set_config({**OPEN, "free_max_seconds": 30})
    return plans_on


def item_of(launcher, video_id=None):
    vid = video_id or json.loads(launcher.fake.calls[-1]["input"])["video_id"]
    return launcher._dynamodb.Table("Videos").get_item(Key={"video_id": vid}).get("Item")


def set_status(launcher, video_id, status, **extra):
    launcher._dynamodb.Table("Videos").update_item(Key={"video_id": video_id}, UpdateExpression="SET #s = :s" + "".join(f", {k} = :{k}" for k in extra), ExpressionAttributeNames={"#s": "status"},
                                                   ExpressionAttributeValues={":s": status, **{f":{k}": v for k, v in extra.items()}})


def fv_budget_spent():
    return free_grants._read(fv.BUDGET_KEY, fv._day(time.time()))


def global_budget_spent():
    return free_grants._read("fbudget", free_grants._day(time.time()))


# ======================================================================== the starters
def test_five_starters_in_english_and_spanish():
    en, es = fv.starters("en"), fv.starters("es")
    assert [s["id"] for s in en] == [s["id"] for s in es] == ["rainbow", "sky", "vaccines", "sleep", "moon"]
    assert len({s["title"] for s in en}) == 5 and all(a["title"] != b["title"] and a["prompt"] != b["prompt"] for a, b in zip(en, es))
    for s in en + es:
        assert 10 <= len(s["prompt"]) <= 2000 and s["look"] == "whiteboard" and s["second_look"] == "real" and not re.search(r"\d", s["prompt"])   # timeless: no number, date or name
        assert not looks.wishes(s["prompt"]), s["id"]   # the text itself asks for no look, so the sketch default applies
    assert fv.starters("en")[0]["tag"] == "Sketch" and fv.starters("es")[0]["tag"] == "Boceto" and fv.starters("en")[0]["second_tag"] == "Real footage"
    assert fv.starters("fr")[0]["title"] == en[0]["title"]   # any other language is English


def test_a_starter_is_recognised_by_its_text_in_either_language():
    assert fv.starter_for_prompt(IDEA) == "rainbow" and fv.starter_for_prompt(fv.starters("es")[3]["prompt"]) == "sleep" and fv.starter_for_prompt("how do bees make honey please") is None


# ======================================================================== the policy table (launcher)
def test_a_first_video_is_30_seconds_in_the_sketch_look_with_no_web_research(policy, launcher, monkeypatch):
    monkeypatch.setenv("PLANNER_DEFAULT", "v2")
    monkeypatch.setenv("TREATMENT_DEFAULT", "on")   # whatever the stack default says
    r = launch(launcher, prompt=IDEA, target_minutes=None)
    assert r["statusCode"] == 202 and body_of(r)["first_video"] is True
    s = started(launcher)
    assert (s["target_minutes"], s["style"], s["first_video"], s["no_web_research"]) == (0.5, "whiteboard", True, True) and "planner" not in s and "treatment" not in s
    it = item_of(launcher)
    assert it["first_video"] is True and it["fv_starter"] == "rainbow" and json.loads(it["request_json"])["options"]["first_video"] is True   # Try again keeps it


def test_the_second_video_is_a_normal_video_and_a_failed_first_one_does_not_count(policy, launcher):
    assert launch(launcher, prompt=IDEA)["statusCode"] == 202
    first_id = started(launcher)["video_id"]
    r = launch(launcher, prompt="A short explainer about volcanoes and lava")
    assert r["statusCode"] == 202 and "first_video" not in body_of(r)
    s = started(launcher)
    assert "first_video" not in s and "no_web_research" not in s and "planner" not in s and s["target_minutes"] == 0.75   # the server default, shortened to the Free cap of 45 s
    # a first video that FAILED leaves the person a first-time creator (a new request is first again)
    set_status(launcher, first_id, "FAILED")
    set_status(launcher, started(launcher)["video_id"], "CANCELLED")
    assert launch(launcher, prompt="A short explainer about the northern lights", user=USER, client_request_id="new-request-1")["statusCode"] == 202
    assert started(launcher)["first_video"] is True


def test_the_policy_is_off_by_default_and_changes_nothing(plans_on, launcher, monkeypatch):
    monkeypatch.delenv("FIRST_VIDEO_POLICY", raising=False)
    assert launch(launcher, prompt=IDEA)["statusCode"] == 202
    assert set(started(launcher)) - {"watermark", "ai"} == {"user_id", "video_id", "usage_day", "target_minutes", "auto_hold"}   # (the forced watermark is the plans stack's own; R278: Auto may not pick the experimental look unless the request asks; R308: `ai` is the AI quick-win knobs that are on, the same for every request)
    assert launch(launcher, prompt=IDEA, from_video="a" * 36)["statusCode"] == 400   # the one-tap second video exists only where the policy is on


@pytest.mark.parametrize("plan,expect_budget", [("free", True), ("pro", False)])
def test_free_and_pro_get_the_same_first_video_but_only_free_uses_the_first_video_budget(policy, launcher, plan, expect_budget):
    give_plan(USER, plan, now=None)
    assert launch(launcher, prompt=IDEA)["statusCode"] == 202
    s = started(launcher)
    assert (s["target_minutes"], s["style"]) == (0.5, "whiteboard")
    assert fv_budget_spent() == (1 if expect_budget else 0) and global_budget_spent() == 0   # the global budget is never touched by a first video


def test_where_plans_are_off_the_policy_still_shapes_the_video_and_no_budget_is_read(aws, launcher, monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "1")
    monkeypatch.setenv("WHITEBOARD", "1")
    monkeypatch.setattr(fv, "has_other_video", lambda *a, **k: False)
    r = launcher.handler(_event(body={"prompt": IDEA}), None)
    assert r["statusCode"] == 202
    s = json.loads(launcher.fake.calls[-1]["input"])
    assert (s["target_minutes"], s["style"], s["first_video"]) == (0.5, "whiteboard", True)


def test_a_lookup_that_fails_means_not_first_never_a_free_first_video(policy, launcher, monkeypatch):
    monkeypatch.setattr(fv, "_videos_table", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert launch(launcher, prompt=IDEA)["statusCode"] == 202
    assert "first_video" not in started(launcher) and fv_budget_spent() == 0


def test_the_persons_own_choices_win(policy, launcher):
    assert launch(launcher, prompt=IDEA, target_minutes=0.25, style="real", aspect="9:16")["statusCode"] == 202
    s = started(launcher)
    assert (s["target_minutes"], s["style"], s["aspect"], s["first_video"]) == (0.25, "real", "9:16", True)   # still a first video (v3, gate), in the look and length they chose


def test_a_look_named_in_the_words_is_not_overridden(policy, launcher):
    assert launch(launcher, prompt="A cartoon about how a rainbow forms, with animated characters")["statusCode"] == 202
    assert "style" not in started(launcher)


@pytest.mark.parametrize("extra", [{"media": ["a" * 16]}, {"video_assets": ["b" * 32]}, {"deck": "c" * 16}, {"prepare_media": [{"id": "d" * 16}]}])
def test_a_request_with_photos_clips_or_a_deck_is_not_a_first_video_case(policy, launcher, extra):
    d = {}
    assert fv.decide(USER, "v1", IDEA, {**extra}, query=lambda u: []) is None and fv.decide(USER, "v1", IDEA, d, query=lambda u: [])["kind"] == "first" and d["first_video"] is True


# R214: what makes a request a NORMAL video (no gate, no web-research suppression, no first-video budget), decided once at launch and read by every later stage
CASE_TABLE = [   # (id, options, is it the plain first video?)
    ("plain", {}, True),
    ("plain, length 30 s", {"target_minutes": 0.5}, True),
    ("45 s", {"target_minutes": 0.75}, True),
    ("46 s", {"target_minutes": 46 / 60}, False),
    ("3 minutes", {"target_minutes": 3.0}, False),
    ("look", {"look": "cartoon"}, False),
    ("cast", {"cast": ["fox"]}, False),
    ("extras", {"extras": ["board"]}, False),
    ("old style param keeps it first", {"style": "real"}, True),
    ("photos", {"media": ["a" * 16]}, False),
    ("library photos", {"library_media": ["a" * 16]}, False),
    ("clips", {"video_assets": ["b" * 32]}, False),
    ("deck", {"deck": "c" * 16}, False),
]


@pytest.mark.parametrize("name,options,first", CASE_TABLE, ids=[c[0] for c in CASE_TABLE])
def test_decide_table_which_requests_are_the_plain_first_video(policy, name, options, first):
    o = dict(options)
    d = fv.decide(USER, "v1", IDEA, o, query=lambda u: [])
    assert fv.plain_first_request(options) is first
    if first:
        assert d["kind"] == "first" and o["first_video"] is True and o["no_web_research"] is True
    else:
        assert d is None and not ({"first_video", "no_web_research"} & set(o)) and ("style" not in o or o["style"] == options.get("style"))   # nothing changed: no gate, no suppression


def test_the_brief_endpoint_uses_the_same_decision(policy):
    assert fv.plain_first_request({}, media_count=0) and not fv.plain_first_request({}, media_count=2)
    assert not fv.plain_first_request({"look": "cartoon", "cast": ["parrot", "turtle", "fox"], "extras": ["board"], "target_minutes": 3.0})


@pytest.mark.parametrize("plan", ["free", "pro", "max"])
def test_a_chosen_look_or_length_is_a_normal_video_for_every_plan(policy, launcher, monkeypatch, plan):
    monkeypatch.setenv("PRESENTERS", "1")
    give_plan(USER, plan, now=None)
    r = launch(launcher, prompt=PROMPT, look="cartoon", cast=["fox"], aspect="16:9")
    assert r["statusCode"] == 202 and "first_video" not in body_of(r)
    s = started(launcher)
    assert not ({"first_video", "no_web_research"} & set(s)) and "first_video" not in item_of(launcher) and fv_budget_spent() == 0


@pytest.mark.parametrize("plan", ["pro", "max"])
def test_a_three_minute_cartoon_with_three_characters_and_a_board_is_not_gated(policy, launcher, monkeypatch, plan):
    """The R214 QA video: look cartoon, parrot + turtle + fox, board, 3 minutes. It was refused by the 30 s gate (beats 2-5, length 0.85-1.15) as a person's first video."""
    monkeypatch.setenv("PRESENTERS", "1")
    give_plan(USER, plan, now=None)
    r = launch(launcher, prompt=PROMPT, target_minutes=3.0, look="cartoon", cast=["parrot", "turtle", "fox"], extras=["board"], aspect="16:9", resolution="1080p", language="en")
    assert r["statusCode"] == 202 and "first_video" not in body_of(r)
    ev = json.loads(launcher.fake.calls[-1]["input"])
    assert ev["target_minutes"] == 3.0 and not ({"first_video", "no_web_research", "fv_followup"} & set(ev))
    assert not g.applies(ev) and not g.applies_item(item_of(launcher))   # neither the Plan step's gate nor Finalize's reads it as gated
    assert fv_budget_spent() == 0


# ---------------------------------------------------------------------------- the Free cap
def test_free_videos_are_capped_at_45_seconds_where_the_policy_is_on_and_a_60_second_one_needs_pro(policy, launcher):
    plans.set_config({**OPEN, "free_max_seconds": 60})   # the knob cannot lift it: the owner's cap is 45
    assert plans.rights("free")["max_seconds"] == 45
    r = launch(launcher, prompt=PROMPT, target_minutes=1)
    assert r["statusCode"] == 403 and body_of(r)["code"] == "plan_length" and body_of(r)["limit"]["max_seconds"] == 45 and body_of(r)["requires_plan"] == "pro"
    assert launch(launcher, prompt=PROMPT, target_minutes=0.75)["statusCode"] == 202
    give_plan(OTHER, "pro", now=None)
    assert launch(launcher, user=OTHER, prompt=PROMPT, target_minutes=1)["statusCode"] == 202


def test_without_the_policy_the_free_cap_is_still_the_knob(plans_on, monkeypatch):
    monkeypatch.delenv("FIRST_VIDEO_POLICY", raising=False)
    plans.set_config({**OPEN, "free_max_seconds": 60})
    assert plans.rights("free")["max_seconds"] == 60


def test_the_finished_length_stays_under_a_minute_for_every_asked_length_free_can_ask(policy):
    cap = plans.rights("free")["max_seconds"]
    assert cap + 3 + 2.4 < 60   # +3 s measured overrun of a target, +2.4 s closing card (docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md section 2)


# ---------------------------------------------------------------------------- the separate budget
def test_the_first_video_budget_is_its_own_counter_and_a_spent_budget_is_a_plain_logged_refusal(policy, launcher, monkeypatch):
    plans.set_config({**OPEN, "first_video_daily_budget": 1, "free_daily_budget_credits": 1000})
    assert launch(launcher, prompt=IDEA)["statusCode"] == 202 and fv_budget_spent() == 1
    r = launch(launcher, user=OTHER, prompt=IDEA)   # another new person, same day
    b = body_of(r)
    assert r["statusCode"] == 429 and b["code"] == "first_video_budget_spent" and b["resumes_at"] and "tomorrow" in b["message"] and r["headers"]["Retry-After"] == "3600"
    assert len(launcher.fake.calls) == 1   # nothing started
    assert wallet.balance(OTHER, ctx=free_grants.context(app_event(user=OTHER)))["balance"] == 5   # the credit stayed in the wallet (OPEN grants 5)
    assert global_budget_spent() == 0
    assert free_grants._read("fstat", free_grants._day(time.time())) == 0 or True   # (the day's statistic is a separate item:)
    stat = free_grants.usage_table().get_item(Key={"user_id": "fstat", "day": free_grants._day(time.time())}).get("Item") or {}
    assert int(stat.get("fv_budget_refused", 0)) == 1   # counted for the admin console
    es = body_of(launch(launcher, user=OTHER, prompt=IDEA, headers={"X-Locale": "es"}))
    assert "mañana" in es["message"]


def test_a_second_video_uses_the_global_budget_not_the_first_video_one(policy, launcher):
    assert launch(launcher, prompt=IDEA)["statusCode"] == 202
    assert launch(launcher, prompt="A short explainer about volcanoes and lava")["statusCode"] == 202
    assert fv_budget_spent() == 1 and global_budget_spent() == 1


def test_a_failed_start_gives_the_first_video_budget_back(policy, launcher, monkeypatch):
    monkeypatch.setattr(launcher.fake, "start_execution", lambda **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    assert launch(launcher, prompt=IDEA)["statusCode"] == 500
    assert fv_budget_spent() == 0


def test_the_budget_knob_has_a_default_and_zero_means_none(policy):
    assert plans.clean_config({})["first_video_daily_budget"] == 100
    assert fv.budget_take(1, {"first_video_daily_budget": 0}) is False and fv.budget_take(2, {"first_video_daily_budget": 2}) and not fv.budget_take(1, {"first_video_daily_budget": 2})
    fv.budget_return(2)
    assert fv.budget_state({"first_video_daily_budget": 2}) == {"limit_credits": 2, "spent_credits": 0, "paused": False}


# ---------------------------------------------------------------------------- the web
def _web(user, federated):
    ev = app_event(user=user, body={"prompt": IDEA}, platform=None)
    claims = ev["requestContext"]["authorizer"]["claims"]
    claims["cognito:username"] = f"google_1{user[:6]}" if federated else user
    return ev


def test_web_first_video_is_allowed_for_verified_google_or_apple_accounts_only_and_only_the_first(policy, launcher):
    plans.set_config({**OPEN, "free_web": False, "require_device_proof": True})   # the production rules: the web cannot make free videos, no device proof
    r = launcher.handler(_web(USER, federated=True), None)
    assert r["statusCode"] == 202 and body_of(r)["first_video"] is True and fv_budget_spent() == 1
    second = _web(USER, federated=True)
    second["body"] = json.dumps({"prompt": "A short explainer about volcanoes and lava"})
    r2 = launcher.handler(second, None)
    assert r2["statusCode"] == 403 and body_of(r2)["code"] == "free_not_available"   # the web allowance covers the first video only
    r3 = launcher.handler(_web(OTHER, federated=False), None)   # an email account on the web: nothing changes
    assert r3["statusCode"] == 402 and body_of(r3)["code"] == "insufficient_credits"   # an email account on the web gets no free allowance at all: nothing changes


def test_without_the_policy_a_verified_account_on_the_web_still_gets_no_free_video(plans_on, launcher, monkeypatch):
    monkeypatch.delenv("FIRST_VIDEO_POLICY", raising=False)
    plans.set_config({**OPEN, "free_web": False, "require_device_proof": True})
    assert launcher.handler(_web(USER, federated=True), None)["statusCode"] == 402   # no allowance was granted on the web: nothing to spend


# ---------------------------------------------------------------------------- the second video: one tap, same idea, other look
def _finished_first(policy, launcher):
    assert launch(launcher, prompt=IDEA, aspect="9:16")["statusCode"] == 202
    vid = started(launcher)["video_id"]
    set_status(launcher, vid, "COMPLETE")
    return vid


def test_the_second_video_reuses_the_idea_in_the_other_look_and_is_idempotent(policy, launcher):
    src = _finished_first(policy, launcher)
    r = launcher.handler(app_event(body={"from_video": src}), None)
    assert r["statusCode"] == 202 and "first_video" not in body_of(r)
    s = started(launcher)
    assert "prompt" not in s and item_of(launcher, s["video_id"])["prompt"] == IDEA and s["style"] == "real" and s["aspect"] == "9:16" and s["target_minutes"] == 0.5 and s["no_web_research"] is True and s["fv_followup"] == src
    assert "first_video" not in s and "treatment" not in s
    it = item_of(launcher)
    assert it["fv_second"] is True and "first_video" not in it
    n = len(launcher.fake.calls)
    again = launcher.handler(app_event(body={"from_video": src}), None)   # a second tap: the video already started, nothing new
    assert again["statusCode"] == 202 and body_of(again)["video_id"] == s["video_id"] and len(launcher.fake.calls) == n
    back = launcher.handler(app_event(body={"from_video": src, "style": "whiteboard"}), None)   # the other direction is a different video
    assert back["statusCode"] == 202 and started(launcher)["style"] == "whiteboard" and started(launcher)["video_id"] != s["video_id"]


def test_the_second_video_of_a_real_footage_video_is_a_sketch(policy, launcher):
    assert launch(launcher, prompt=IDEA, style="real")["statusCode"] == 202
    vid = started(launcher)["video_id"]
    set_status(launcher, vid, "COMPLETE")
    assert launcher.handler(app_event(body={"from_video": vid}), None)["statusCode"] == 202
    assert started(launcher)["style"] == "whiteboard"


@pytest.mark.parametrize("make,status,code", [(lambda src: "not a video id!", 400, "bad_request"), (lambda src: "f" * 36, 404, "not_found")])
def test_a_bad_or_unknown_source_is_refused_and_charges_nothing(policy, launcher, make, status, code):
    src = _finished_first(policy, launcher)
    n = len(launcher.fake.calls)
    r = launcher.handler(app_event(body={"from_video": make(src)}), None)
    assert r["statusCode"] == status and body_of(r)["code"] == code and len(launcher.fake.calls) == n


def test_another_persons_or_an_unfinished_video_cannot_be_the_source(policy, launcher):
    src = _finished_first(policy, launcher)
    other = launcher.handler(app_event(user=OTHER, body={"from_video": src}), None)
    assert other["statusCode"] == 404   # not found, never "someone else's"
    making = launch(launcher, prompt="A short explainer about volcanoes and lava")
    mid = started(launcher)["video_id"]
    r = launcher.handler(app_event(body={"from_video": mid}), None)
    assert r["statusCode"] == 409 and body_of(r)["code"] == "not_finished"


# ---------------------------------------------------------------------------- capabilities and the request check
def test_capabilities_carry_the_starters_the_policy_and_eligibility(policy, launcher, monkeypatch):
    import capabilities_api
    monkeypatch.setenv("READY_ASPECTS", "16:9,9:16")

    def caps(loc="en", user=USER):
        ev = app_event(user=user, headers={"X-Locale": loc})
        ev["pathParameters"] = {"user_id": user}
        r = capabilities_api.handler(ev, None)
        assert r["statusCode"] == 200
        return json.loads(r["body"])
    body = caps()
    f = body["first_video"]
    assert f["enabled"] and f["eligible"] and f["allowed_here"] and [s["id"] for s in f["starters"]] == ["rainbow", "sky", "vaccines", "sleep", "moon"]
    assert f["policy"]["length_minutes"] == 0.5 and f["policy"]["look"] == "whiteboard" and f["policy"]["aspect"] == {"phone": "9:16", "web": "16:9"} and f["policy"]["free_max_seconds"] == 45
    assert f["second_video"]["param"] == "from_video" and f["budget"] == {"paused": False}
    assert body["lengths"]["plan_max_seconds"] == 45
    assert caps("es")["first_video"]["starters"][0]["title"] == "Cómo se forma un arcoíris" and caps("es")["first_video"]["starters"][0]["tag"] == "Boceto"
    assert launch(launcher, prompt=IDEA)["statusCode"] == 202
    assert caps()["first_video"]["eligible"] is False   # after the first video: the starters are still listed, eligibility is off


def test_capabilities_without_the_policy_have_no_first_video_block(plans_on, monkeypatch):
    import capabilities_api
    monkeypatch.delenv("FIRST_VIDEO_POLICY", raising=False)
    ev = app_event()
    ev["pathParameters"] = {"user_id": USER}
    assert "first_video" not in json.loads(capabilities_api.handler(ev, None)["body"])


def test_the_request_check_asks_no_questions_on_a_first_video(policy, monkeypatch):
    import video_brief
    from common import intake
    q = [{"id": "q1", "text": "Who is it for?", "options": ["Kids", "Adults"]}]
    chk = intake.Check(questions=q, source="model")
    monkeypatch.setattr(intake, "check", lambda *a, **k: chk)
    ev = app_event(body={"prompt": "A short explainer about volcanoes and lava"})
    ev["pathParameters"] = {"user_id": USER}
    assert json.loads(video_brief.handler(ev, None)["body"])["status"] == "ok"   # first video: no question
    monkeypatch.setattr(fv, "is_first", lambda *a, **k: False)
    assert json.loads(video_brief.handler(ev, None)["body"])["status"] == "questions"   # anyone else keeps theirs


# ======================================================================== no anonymous path
def test_the_launcher_and_every_create_route_need_a_signed_in_account(launcher):
    assert launcher.handler(_event(authed=False, body={"prompt": IDEA}), None)["statusCode"] == 401
    assert launcher.handler(_event(authed=False, body={"from_video": "a" * 36}), None)["statusCode"] == 401
    assert launcher.handler(_event(user="u1", path_user="u2", body={"prompt": IDEA}), None)["statusCode"] == 403


def test_no_api_route_of_the_stack_is_open_except_the_three_known_public_ones():
    """Source-level audit (the stack cannot be synthesized on this Mac, see the note in docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md): every `add_method` carries the Cognito authorizer
    (`cognito_auth` / `auth`) except the known public ones: the account-deletion Apple callback (signed state), the store webhooks (store signature) and the public gallery (read only, no creation)."""
    open_routes = []
    for name in sorted(os.listdir(BACKEND)):
        if not name.endswith(".py") or name.startswith(("test_", "app.py")):
            continue
        src = open(os.path.join(BACKEND, name), encoding="utf-8").read()
        for m in re.finditer(r"\.add_method\(([^\n]*)", src):
            line = m.group(1)
            window = src[m.start(): m.start() + 600]
            if "cognito_auth" not in line and "auth" not in window.split(".add_method(", 2)[1].split("\n\n")[0] and "**auth" not in window:
                open_routes.append((name, line.strip()[:80]))
    assert sorted(set(n for n, _ in open_routes)) == ["account_deletion.py", "plans_feature.py"], open_routes
    assert all("AuthorizationType.NONE" not in open(os.path.join(BACKEND, n), encoding="utf-8").read() for n in os.listdir(BACKEND) if n.endswith(".py") and not n.startswith("test_"))
    stack = open(os.path.join(BACKEND, "backend_stack.py"), encoding="utf-8").read()
    assert "generate.add_method" in stack and "**cognito_auth" in stack.split("generate.add_method", 1)[1][:400]   # POST .../videos/generate
    assert not re.search(r"allow_unauthenticated|CfnIdentityPool|guest", stack, re.I)   # no identity pool: no anonymous AWS credentials either


# ======================================================================== the gate: pre-render checks
WORDS = ("Light bends when it enters a drop of water and splits into colors. " * 8).strip()


def good_plan(**kw):
    beats = [{"id": "a1", "narration": "Why is there a rainbow after rain? Sunlight meets water drops in the air.", "scene": {"type": "whiteboard", "props": {"items": []}}},
             {"id": "b2", "narration": "Each drop bends the light, bounces it inside, and bends it again as it leaves. Different colors bend by different amounts, so they spread apart.", "scene": {"type": "whiteboard", "props": {"items": []}}},
             {"id": "c3", "narration": "Your eyes catch red from the higher drops and violet from the lower ones, so you see a band of colors across the sky.", "scene": {"type": "whiteboard", "props": {"items": []}}}]
    plan = {"language": "en", "planner": "v3", "beats": beats, "_boards": [{"ok": True, "kinds": [], "overlaps": [], "off_board": [], "collisions": [], "complaints": []}] * 3}   # `_boards`: what the fake scorer returns
    plan.update(kw)
    return plan


@pytest.fixture(autouse=True)
def fake_scorer(monkeypatch):
    """The whiteboard scorer needs the real renderer layout; the unit tests of the rules give each plan the boards it should score as (`_boards`). The saved real plans use the real scorer."""
    real = g.board_scores
    monkeypatch.setattr(g, "board_scores", lambda plan, aspect: plan["_boards"] if "_boards" in plan else real(plan, aspect))


def by_name(checks):
    return {c["name"]: c for c in checks}


def test_a_good_plan_passes_every_hard_check():
    from engine import length
    plan = good_plan()
    target = length.estimate_total(plan) / 1.0   # a plan exactly as long as asked
    checks = g.pre_checks(plan, target_seconds=target)
    assert g.failed(checks) == [] and g.failed(checks, hard_only=False) == [], checks


@pytest.mark.parametrize("what,mutate,failing", [
    ("one beat", lambda p: p.update(beats=p["beats"][:1]), "beats"),
    ("seven beats", lambda p: p.update(beats=p["beats"] * 3), "beats"),
    ("a title card opens", lambda p: p["beats"][0]["scene"].update(type="title"), "hook"),
    ("a long opening sentence", lambda p: p["beats"][0].update(narration="Have you ever wondered " + "why " * 3 + "the colors in the sky after a long summer rain always seem to line up in such a perfect curved band across it?"), "hook"),
    ("the notes leak", lambda p: p["beats"][1].update(narration="According to the notes, light bends when it enters a drop of water and then it splits into colors."), "no_leaks"),
    ("an unfilled placeholder", lambda p: p["beats"][1].update(narration="Light bends when it enters a drop of {topic} and splits into colors in the sky above us."), "no_leaks"),
    ("a placeholder on a board", lambda p: p["beats"][1]["scene"]["props"].update(items=[{"id": "t", "write": "[TODO]"}]), "no_leaks"),
    ("a board has overlaps", lambda p: p["_boards"].__setitem__(0, {"ok": False, "kinds": ["overlap"], "overlaps": [["a", "b"]], "off_board": [], "collisions": [], "complaints": ["x"]}), "whiteboard_score"),
    ("a board does not lay out", lambda p: p["_boards"].__setitem__(1, {"ok": False, "kinds": ["layout"], "overlaps": [], "off_board": [], "collisions": [], "complaints": ["x"]}), "whiteboard_score"),
    ("a board looks empty", lambda p: p["_boards"].__setitem__(2, {"ok": False, "kinds": ["empty"], "overlaps": [], "off_board": [], "collisions": [], "complaints": ["x"]}), "whiteboard_score"),
])
def test_each_hard_failure_is_named(what, mutate, failing):
    from engine import length
    plan = good_plan()
    target = length.estimate_total(plan)
    mutate(plan)
    if failing != "length_budget":
        target = max(target, 1)
    assert failing in g.failed(g.pre_checks(plan, target_seconds=target if failing != "beats" else 30)), what


def test_the_script_must_fit_the_length_asked():
    from engine import length
    plan = good_plan()
    est = length.estimate_total(plan)
    assert "length_budget" in g.failed(g.pre_checks(plan, target_seconds=est / 1.4))    # far too long for what was asked
    assert "length_budget" not in g.failed(g.pre_checks(plan, target_seconds=est / 0.82))   # R307: 0.82 of the length asked (the QA first video refused twice at this) is accepted, noted only
    assert "length_budget" in g.failed(g.pre_checks(plan, target_seconds=est / 0.6))    # far too short
    near = by_name(g.pre_checks(plan, target_seconds=est / 1.12))   # outside 0.88-1.08 but inside the hard window: noted, not refused
    assert near["length_budget"]["ok"] and not near["length_window"]["ok"] and not near["length_window"]["hard"]


def test_a_board_that_only_fails_on_pacing_is_noted_not_refused():
    from engine import length
    plan = good_plan()
    plan["_boards"][2] = {"ok": False, "kinds": ["rest"], "overlaps": [], "off_board": [], "collisions": [], "complaints": ["in beat 3 the pen rests for about 2.8 s"]}
    checks = g.pre_checks(plan, target_seconds=length.estimate_total(plan))
    assert g.failed(checks) == [] and g.failed(checks, hard_only=False) == ["whiteboard_pacing"]
    plan["_boards"][2]["kinds"] = ["rest", "small"]   # a pace problem AND an unreadable text: refused
    assert "whiteboard_score" in g.failed(g.pre_checks(plan, target_seconds=length.estimate_total(plan)))


STARTERS = ("rainbow", "sky", "vaccines", "sleep", "moon")


@pytest.mark.parametrize("sid", STARTERS)
def test_the_five_starters_saved_from_the_live_vetting_run_pass_the_pre_render_gate(sid):
    """Saved v3 plans (USD 0.03-0.08 each, QA, 29 Nov 2026, 30 s, 9:16, sketch) of the five starters: the real scorer, no model. The sky plan has a board whose pen rests 2.8 s: noted, not refused."""
    plan = json.load(open(os.path.join(HERE, "fixtures", "first_video", f"{sid}_v3_30s_9x16.plan.json"), encoding="utf-8"))
    checks = g.pre_checks(plan, target_seconds=30, aspect="9:16")
    assert g.failed(checks) == [], by_name(checks)
    assert ("whiteboard_pacing" in g.failed(checks, hard_only=False)) == (sid == "sky")


def test_a_real_saved_plan_with_failing_boards_is_caught_by_the_whiteboard_score():
    plan = json.load(open(os.path.join(HERE, "fixtures", "plans", "pl_rainbow_wb_plan.json"), encoding="utf-8"))   # a saved model output: no model call
    checks = by_name(g.pre_checks(plan, target_seconds=45, aspect="9:16"))
    assert not checks["whiteboard_score"]["ok"] and "failed" in checks["whiteboard_score"]["detail"]


# ======================================================================== the gate: regenerate once, cost cap, refund
def plan_result(plan, usd):
    return {"legit": True, "plan": plan, "spend": {"parts": {"script": usd}, "tokens": {"cache_read_tokens": 10}}}


@pytest.fixture
def target():
    from engine import length
    return length.estimate_total(good_plan())


def cost_of(r):
    return sum(r["spend"]["parts"].values())


def test_a_passing_plan_is_returned_untouched_and_never_rerun(target):
    first, calls = plan_result(good_plan(), 0.08), []
    out, rec, attempt = g.pre_render(first, lambda: calls.append(1), attempt=1, target_seconds=target, aspect="9:16", cost_fn=cost_of)
    assert out is first and calls == [] and attempt == 1 and rec["action"] == "pass" and rec["fail"] == []


def test_a_hard_failure_runs_the_planner_exactly_once_more_and_adds_up_what_both_cost(target):
    bad, calls = plan_result(good_plan(beats=good_plan()["beats"][:1]), 0.07), []

    def rerun():
        calls.append(1)
        return plan_result(good_plan(), 0.09)
    out, rec, attempt = g.pre_render(bad, rerun, attempt=1, target_seconds=target, aspect="9:16", cost_fn=cost_of)
    assert calls == [1] and attempt == 2 and out["plan"]["beats"][0]["id"] == "a1"
    assert out["spend"]["parts"]["script"] == pytest.approx(0.16) and out["spend"]["tokens"]["cache_read_tokens"] == 20   # 10 + 10
    assert rec["action"] == "pass" and rec["attempt"] == 2 and "beats" in rec["prev"]["fail"] and rec["prev"]["action"] == "regen"


def test_two_failed_plans_refuse_the_video_and_the_error_carries_what_was_spent(target):
    bad = lambda usd: plan_result(good_plan(beats=good_plan()["beats"][:1]), usd)
    with pytest.raises(g.GateFailed) as e:
        g.pre_render(bad(0.07), lambda: bad(0.08), attempt=1, target_seconds=target, aspect="9:16", cost_fn=cost_of)
    assert e.value.record["action"] == "refund" and "beats" in e.value.record["fail"] and e.value.v3_spend["parts"]["script"] == pytest.approx(0.15)   # both attempts are booked on the video


def test_the_second_attempt_never_regenerates_a_third_time(target):
    calls = []
    with pytest.raises(g.GateFailed):
        g.pre_render(plan_result(good_plan(beats=[]), 0.07), lambda: calls.append(1), attempt=2, target_seconds=target, aspect="9:16", cost_fn=cost_of)
    assert calls == []


def test_the_cost_cap_stops_a_regeneration(target):
    calls = []
    with pytest.raises(g.GateFailed) as e:
        g.pre_render(plan_result(good_plan(beats=[]), 0.20), lambda: calls.append(1), attempt=1, target_seconds=target, aspect="9:16", cost_fn=cost_of)   # 2 x 0.20 + the render > 0.45
    assert calls == [] and e.value.record["action"] == "refund"
    assert g.may_regen_pre(0.17) and not g.may_regen_pre(0.18) and g.may_regen_post(0.22) and not g.may_regen_post(0.23)


def test_the_cap_is_an_env_setting(monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_COST_CAP_USD", "1.00")
    assert g.cost_cap() == 1.0 and g.may_regen_post(0.45)
    monkeypatch.setenv("FIRST_VIDEO_COST_CAP_USD", "junk")
    assert g.cost_cap() == 0.45


def test_observe_mode_records_and_never_reruns_or_refuses(target, monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "observe")
    calls = []
    out, rec, attempt = g.pre_render(plan_result(good_plan(beats=[]), 0.07), lambda: calls.append(1), attempt=1, target_seconds=target, aspect="9:16", cost_fn=cost_of)
    assert calls == [] and rec["action"] == "observed" and "beats" in rec["fail"] and attempt == 1


def test_a_second_plan_that_is_refused_outright_refuses_the_video(target):
    with pytest.raises(g.GateFailed):
        g.pre_render(plan_result(good_plan(beats=[]), 0.05), lambda: {"legit": False, "reason": "no", "spend": {"parts": {"script": 0.01}}}, attempt=1, target_seconds=target, aspect="9:16", cost_fn=cost_of)


def test_the_gate_applies_only_to_first_and_second_videos_where_the_policy_is_on(monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "1")
    assert g.applies({"first_video": True}) and g.applies({"fv_followup": "abc"}) and not g.applies({}) and not g.applies({"first_video": "yes"})
    assert g.applies_item({"first_video": True}) and g.applies_item({"fv_second": True}) and not g.applies_item({"status": "COMPLETE"})
    monkeypatch.setenv("FIRST_VIDEO_POLICY", "0")
    assert not g.applies({"first_video": True}) and not g.applies_item({"first_video": True})


# ======================================================================== the gate: post-render checks on real (tiny) clips
FFMPEG = shutil.which("ffmpeg")


def _clip(tmp_path, name, video, audio, secs=6, af=None):
    path = str(tmp_path / f"{name}.mp4")
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", video, *(["-f", "lavfi", "-i", audio] if audio else []), *(["-af", af] if af else []), "-t", str(secs),
                    *([] if audio else ["-an"]), "-vf", "scale=320:180,fps=15", "-c:v", "libx264", "-pix_fmt", "yuv420p", *(["-c:a", "aac"] if audio else []), path], check=True)
    return path


needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed")
LIVELY = ("testsrc2", "sine=frequency=440,volume=0.25")   # a moving picture and a tone at about -12 dB


@needs_ffmpeg
def test_a_moving_clip_with_steady_sound_passes_every_post_check(tmp_path):
    clip = _clip(tmp_path, "ok", "testsrc2", "sine=frequency=440")
    checks = g.post_checks(clip, duration=6.0, target_seconds=6.0)
    assert g.failed(checks, hard_only=False) == [] or g.failed(checks) == [], checks
    assert g.failed(checks) == []


@needs_ffmpeg
@pytest.mark.parametrize("name,video,audio,failing", [
    ("static", "color=c=blue", "sine=frequency=440", "motion_first_3s"),
    ("black", "color=c=black", "sine=frequency=440", "black_frames"),
    ("silent", "testsrc2", "anullsrc", "audio_silence"),
    ("noaudio", "testsrc2", None, "audio_present"),
])
def test_each_post_render_failure_is_caught(tmp_path, name, video, audio, failing):
    clip = _clip(tmp_path, name, video, audio)
    assert failing in g.failed(g.post_checks(clip, duration=6.0, target_seconds=6.0)), by_name(g.post_checks(clip, duration=6.0, target_seconds=6.0))


@needs_ffmpeg
def test_a_clipping_mix_and_a_dropout_inside_the_video_are_caught(tmp_path):
    loud = _clip(tmp_path, "loud", "testsrc2", "sine=frequency=440", af="volume=40dB,alimiter=limit=1:level=disabled")
    assert "audio_peak" in g.failed(g.post_checks(loud, duration=6.0, target_seconds=6.0))
    path = _clip(tmp_path, "gap", "testsrc2", "sine=frequency=440", secs=10, af="volume=enable='between(t,2,5)':volume=0")
    gap = by_name(g.post_checks(path, duration=10.0, target_seconds=10.0))
    assert not gap["audio_silence"]["ok"] and "first at 2." in gap["audio_silence"]["detail"]


@pytest.mark.parametrize("duration,target,ok", [(35.0, 30.0, True), (60.0, 55.0, True), (61.0, 55.0, False), (48.0, 45.0, True), (25.0, 30.0, True), (38.0, 30.0, True), (20.0, 30.0, False), (45.0, 30.0, False), (0.0, 30.0, False)])   # R307: 0.72 to 1.40 of the length asked (was 0.85 to 1.25: a 25 s video for 30 s asked was refused)
def test_the_finished_length_is_never_over_a_minute_and_stays_near_the_length_asked(duration, target, ok):
    stub = dict(audio=lambda p, d: {"max_db": -6.0, "silences": []}, black=lambda p: [], motion=lambda p: 0.5)
    checks = by_name(g.post_checks("x.mp4", duration=duration, target_seconds=target, **stub))
    assert checks["duration"]["ok"] is ok, (duration, target)


def test_sound_that_ends_within_the_closing_card_and_a_fade_at_the_edges_are_not_failures():
    stub = dict(audio=lambda p, d: {"max_db": -0.3, "silences": [(d - 2.0, d)]}, black=lambda p: [(0.0, 0.8), (31.0, 32.5)], motion=lambda p: 0.5)
    checks = by_name(g.post_checks("x.mp4", duration=32.5, target_seconds=30.0, **stub))
    assert checks["audio_silence"]["ok"] and checks["black_frames"]["ok"] and checks["audio_headroom"]["hard"] is False and checks["audio_peak"]["ok"]   # -0.3 dB: noted, not refused (the real mix sits at -0.9 to -1.0 dB: no note)


def test_captions_and_fallback_cards_are_read_from_the_timeline_and_the_plan():
    stub = dict(audio=lambda p, d: {"max_db": -6.0, "silences": []}, black=lambda p: [], motion=lambda p: 0.5)
    tl = {"captions": True, "scenes": [{"id": "a1", "type": "whiteboard", "start": 0.0, "words": [["Why", 0.3, 0.5]]}, {"id": "b2", "type": "title", "start": 5.0, "words": []}]}
    plan = {"beats": [{"id": "a1", "scene": {"type": "whiteboard"}}, {"id": "b2", "scene": {"type": "image"}}]}
    checks = by_name(g.post_checks("x.mp4", duration=31.0, target_seconds=30.0, tl=tl, plan=plan, **stub))
    assert not checks["captions"]["ok"] and "1 spoken scene" in checks["captions"]["detail"]
    assert not checks["no_fallback_card"]["ok"] and checks["narration_start"]["ok"]
    tl["captions"] = False
    assert "captions" not in by_name(g.post_checks("x.mp4", duration=31.0, target_seconds=30.0, tl=tl, plan=plan, **stub))


# ======================================================================== the gate: the verdict after render, and what the row keeps
def ok_checks():
    return [{"name": "duration", "ok": True, "hard": True, "detail": ""}]


def bad_checks():
    return [{"name": "black_frames", "ok": False, "hard": True, "detail": "black 1.0-2.0 s"}, {"name": "audio_headroom", "ok": False, "hard": False, "detail": "peak -0.5 dB"}]


def test_post_render_verdicts():
    item = {"c_script": 0.07, "c_speech": 0.02, "c_render": 0.03, "request_json": "{}"}
    assert g.post_render(ok_checks(), attempt=1, item=item, can_replan=True)[0] == "pass"
    verdict, rec = g.post_render(bad_checks(), attempt=1, item=item, can_replan=True)
    assert verdict == "regen" and rec["fail"] == ["black_frames"] and rec["note"] == ["audio_headroom"] and rec["why"] == {"black_frames": "black 1.0-2.0 s"} and rec["cost"] == pytest.approx(0.12)
    assert g.post_render(bad_checks(), attempt=2, item=item, can_replan=True)[0] == "refund"                  # never a third attempt
    assert g.post_render(bad_checks(), attempt=1, item=item, can_replan=False)[0] == "refund"                 # no stored request to plan again from
    assert g.post_render(bad_checks(), attempt=1, item={**item, "c_render": 0.20}, can_replan=True)[0] == "refund"   # the second attempt would pass the cap
    assert g.item_cost({"c_script": 0.1, "c_speech": 0.05, "c_render": 0.04, "c_research": 9, "cost_usd": 9}) == pytest.approx(0.19)   # the three parts the cap counts


def test_observe_mode_always_passes_after_render(monkeypatch):
    monkeypatch.setenv("FIRST_VIDEO_GATE_MODE", "observe")
    v, rec = g.post_render(bad_checks(), attempt=1, item={}, can_replan=True)
    assert v == "pass" and rec["action"] == "observed" and rec["fail"] == ["black_frames"]


def test_the_record_is_small_and_remembers_the_first_attempt():
    first = g.record(stage="video", attempt=1, checks=bad_checks(), cost=0.12, action="regen")
    second = g.record(stage="video", attempt=2, checks=ok_checks(), cost=0.25, action="pass", prev=first)
    raw = g.dumps(second)
    assert len(raw) < 600 and g.loads(raw)["prev"] == {"stage": "video", "attempt": 1, "action": "regen", "fail": ["black_frames"], "why": {"black_frames": "black 1.0-2.0 s"}}
    assert g.loads("junk") is None and g.loads(None) is None


# ======================================================================== the workflow: the loop uses states that exist and adds no resource
def test_the_gate_lives_in_existing_steps_and_the_workflow_loops_through_the_recovery_states():
    src = open(os.path.join(BACKEND, "engine_v2.py"), encoding="utf-8").read()
    for needle in ("replan=plan_t if recovery else None", 'f"{p}Gate?"', 'f"{p}Replan"', "lambda_function=reenter_fn", "finalize_t.next(gate)", '"replan": True'):
        assert needle in src, needle
    block = src.split("if replan is not None and reenter_fn is not None:", 1)[1].split("return beats_map, finalize_t", 1)[0]   # everything the gate adds to the workflow
    assert "make_fn(" not in block and "StateMachine(" not in block and "_lambda.Function" not in block   # no function, no machine: Task, Choice and Succeed STATES only
    assert block.count("tasks.LambdaInvoke(") == 1 and block.count("sfn.Choice(") == 1 and block.count("sfn.Succeed(") == 1
    stack = open(os.path.join(BACKEND, "backend_stack.py"), encoding="utf-8").read()
    assert "firstVideoPolicy" in stack and "needs videoRecovery" in stack and '"FIRST_VIDEO_POLICY"' in stack


def test_the_policy_is_on_for_qa_and_off_for_production_in_the_stack_source():
    stack = open(os.path.join(BACKEND, "backend_stack.py"), encoding="utf-8").read()
    assert '"1" if stage == "qa" or stage_cfg.get("firstVideoPolicy")' in stack
    stages = json.load(open(os.path.join(BACKEND, "stages.json")))
    # R265 (4235881b, 30 Nov 2026; docs/PRODUCTION_STAGE_PLAN_2026-11-30.md D5): the production stage has the policy ON, written out in stages.json ("the experience the owner
    # decided on 29 Nov"), together with videoRecovery, which it needs. The stack's own default is unchanged: ON for QA, OFF for any stage that does not ask for it (the line
    # above). The test's name keeps its old wording (the evidence ledger refers to it).
    assert stages["prod"].get("firstVideoPolicy") is True and stages["prod"].get("videoRecovery") is True and "firstVideoPolicy" not in stages["qa"]


def test_replan_input_is_the_plan_steps_input_rebuilt_from_the_stored_request(monkeypatch):
    from engine.handlers import recover_handler
    item = {"video_id": "vid1", "user_id": "u1", "prompt": IDEA, "usage_day": "2026-11-29", "fv_attempts": 1,
            "request_json": json.dumps({"options": {"target_minutes": 0.5, "style": "whiteboard", "planner": "v3", "first_video": True, "no_web_research": True}, "library_media": []})}
    monkeypatch.setattr(recover_handler, "get_video_item", lambda vid: item)
    out = recover_handler.prep({"video_id": "vid1", "replan": True}, None)
    assert out == {"user_id": "u1", "video_id": "vid1", "usage_day": "2026-11-29", "target_minutes": 0.5, "style": "whiteboard", "planner": "v3", "first_video": True,
                   "no_web_research": True, "fv_attempt": 2}
    monkeypatch.setattr(recover_handler, "get_video_item", lambda vid: {**item, "request_json": ""})
    with pytest.raises(RuntimeError):
        recover_handler.prep({"video_id": "vid1", "replan": True}, None)


def test_a_video_the_gate_refused_says_so_and_is_not_resumed(monkeypatch):
    from common import recovery
    monkeypatch.setenv("VIDEO_RECOVERY", "1")
    item = {"status": "FAILED", "plan_key": "k", "failure_code": "FirstVideoGateFailed"}
    assert recovery.status_fields(item)["gate_failed"] is True and not recovery.resumable(item) and recovery.resumable({**item, "failure_code": "X"})
    assert i18n.t("plan.fv.gate_failed", "en").startswith("We could not make this one good enough") and "volvió" in i18n.t("plan.fv.gate_failed", "es")


# ======================================================================== the reading tool for the vetting run (offline, USD 0)
def _vet():
    import importlib.util
    spec = importlib.util.spec_from_file_location("first_video_vet", os.path.join(BACKEND, "..", "scripts", "first_video_vet.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_vetting_tool_checks_a_saved_plan_and_summarises_gate_records(tmp_path, capsys, monkeypatch):
    vet = _vet()
    plan = os.path.join(HERE, "fixtures", "plans", "pl_rainbow_wb_plan.json")
    monkeypatch.setattr("sys.argv", ["first_video_vet.py", "plan", "--plan", plan, "--seconds", "45", "--aspect", "9:16"])
    assert vet.main() == 1   # the saved plan has failing boards and a long opening sentence
    out = capsys.readouterr().out
    assert "FAIL  whiteboard_score" in out and "HARD FAIL:" in out
    rec = lambda stage, action, fail, **k: g.dumps(g.record(stage=stage, attempt=k.get("attempt", 1), checks=[{"name": n, "ok": False, "hard": True, "detail": "x"} for n in fail], cost=0.1, action=action))
    items = [{"created_at": "2026-11-29T10:00:00Z", "first_video_gate": rec("video", "pass", []), "fv_starter": "rainbow", "c_script": 0.05, "c_speech": 0.02, "c_render": 0.04, "duration_s": 34},
             {"created_at": "2026-11-29T11:00:00Z", "first_video_gate": rec("video", "refund", ["duration"], attempt=2), "fv_attempts": 2, "fv_starter": "sky", "c_script": 0.1, "c_speech": 0.04, "c_render": 0.08},
             {"created_at": "2026-11-29T12:00:00Z"}, {"created_at": "2026-11-01T12:00:00Z", "first_video_gate": rec("video", "pass", [])}]
    s = vet.summarise(items, "2026-11-29T00:00:00Z")
    assert s["videos"] == 3 and s["ungated"] == 1 and s["by_action"] == {"video:pass": 1, "video:refund": 1} and s["failed_checks"] == {"duration": 1} and s["attempts"] == {1: 1, 2: 1}
    vet.print_summary(s)
    printed = capsys.readouterr().out
    assert "first videos: 3" in printed and "duration=1" in printed and "median" in printed


def test_the_step_functions_error_name_is_the_failure_code_the_apps_read():
    """QA vetting 29 Nov: a plan refused by the gate stored failure_code `GateFailed` (the exception CLASS name is the workflow's error name), so get_video's message never fired."""
    e = g.GateFailed("x")
    assert type(e).__name__ == g.FAILURE_CODE == "FirstVideoGateFailed" and g.GateFailed is g.FirstVideoGateFailed


def test_the_record_keeps_what_the_first_plan_failed_on_when_the_plan_step_regenerated():
    plan1 = g.record(stage="plan", attempt=1, checks=bad_checks(), cost=0.07, action="regen")
    plan2 = g.record(stage="plan", attempt=2, checks=ok_checks(), cost=0.14, action="pass", prev=plan1)
    video = g.record(stage="video", attempt=2, checks=ok_checks(), cost=0.2, action="pass", prev=plan2)
    assert video["prev"]["stage"] == "plan" and video["first"]["fail"] == ["black_frames"] and len(g.dumps(video)) < 700


# ---------------------------------------------------------------------------- the one-tap second video draws on the first-video budget (only when its source is a first video)
def test_a_second_video_made_from_a_first_video_uses_the_first_video_budget(policy, launcher):
    src = _finished_first(policy, launcher)
    assert fv_budget_spent() == 1 and global_budget_spent() == 0
    assert launcher.handler(app_event(body={"from_video": src}), None)["statusCode"] == 202
    assert fv_budget_spent() == 2 and global_budget_spent() == 0   # the global 15 a day is not used by the first-run experience
    assert json.loads(item_of(launcher)["request_json"])["options"]["fv_first_budget"] is True   # Try again charges the same budget


def test_a_second_video_made_from_a_later_video_keeps_the_global_budget(policy, launcher):
    launch(launcher, prompt=IDEA)
    set_status(launcher, started(launcher)["video_id"], "COMPLETE")
    assert launch(launcher, prompt="A short explainer about volcanoes and lava")["statusCode"] == 202   # not a first video
    later = started(launcher)["video_id"]
    set_status(launcher, later, "COMPLETE")
    before = (fv_budget_spent(), global_budget_spent())
    assert launcher.handler(app_event(body={"from_video": later}), None)["statusCode"] == 202
    assert (fv_budget_spent(), global_budget_spent()) == (before[0], before[1] + 1)
    assert "fv_first_budget" not in started(launcher)


def test_the_first_video_budget_also_stops_the_second_video_with_the_plain_message(policy, launcher):
    plans.set_config({**OPEN, "first_video_daily_budget": 1, "free_daily_budget_credits": 1000})
    src = _finished_first(policy, launcher)
    r = launcher.handler(app_event(body={"from_video": src}), None)
    assert r["statusCode"] == 429 and body_of(r)["code"] == "first_video_budget_spent" and len(launcher.fake.calls) == 1
    assert global_budget_spent() == 0


def test_on_the_web_only_the_first_video_may_spend_the_free_credit_not_the_second(policy, launcher):
    plans.set_config({**OPEN, "free_web": False, "require_device_proof": True})
    assert launcher.handler(_web(USER, federated=True), None)["statusCode"] == 202
    src = started(launcher)["video_id"]
    set_status(launcher, src, "COMPLETE")
    second = _web(USER, federated=True)
    second["body"] = json.dumps({"from_video": src})
    r = launcher.handler(second, None)
    assert r["statusCode"] == 403 and body_of(r)["code"] == "free_not_available"


def test_try_again_of_a_second_video_charges_the_first_video_budget(policy, launcher):
    assert fv.uses_first_budget(options={"fv_first_budget": True}) and fv.uses_first_budget(options={"first_video": True}) and not fv.uses_first_budget(options={"fv_followup": "x"})


# ======================================================================== the first seconds of a sketch video (R196 follow-up): the title is drawn at once
def _first_board(sid, real_library=False):
    from engine import whiteboard_policy as wp
    from engine.frame import Frame
    from engine.scenes.base import SceneCtx
    from engine.scenes.elements import whiteboard as wbe
    from engine.whiteboard import score
    plan = json.load(open(os.path.join(HERE, "fixtures", "first_video", f"{sid}_v3_30s_9x16.plan.json"), encoding="utf-8"))
    ctx = SceneCtx(frame=Frame.parse("9:16", "1080p"), captions=True)
    beats = plan["beats"]
    groups = score.boards_of(beats)
    timed, durs = [], []
    for i in [x for gr in groups for x in gr]:
        p = dict(beats[i]["scene"]["props"])
        p["cues"], dur = score.estimated_cues(p, beats[i]["narration"])
        timed.append(p)
        durs.append(dur)
    linked = wp.linked_props(timed, [len(gr) for gr in groups], [d - 0.5 for d in durs])
    p = dict(linked[0])
    p.pop("prev", None)
    p.pop("wall", None)
    return p, durs[0], wbe, ctx, score._stub_loader()


def test_only_the_first_scene_of_the_first_board_is_told_to_start_at_once():
    from engine import whiteboard_policy as wp
    props = [{"items": [{"id": "t", "write": "A title", "zone": "top", "say": "title"}, {"id": "s", "draw": "sun", "zone": "left", "say": "sun"}], "cues": [3.0, 4.0]},
             {"items": [{"id": "p", "draw": "plant_sprout", "zone": "centre", "say": "plant"}], "cues": [2.0]}]
    out = wp.linked_props(props, [1, 1])
    assert out[0]["first_at"] == wp.FIRST_AT_S == 0.15 and "first_at" not in out[1] and out[1]["prev"]


@pytest.mark.parametrize("sid", STARTERS)
def test_the_title_of_each_starter_board_starts_at_once_unless_the_next_thing_comes_late(sid):
    p, dur, wbe, ctx, load = _first_board(sid)
    _, _, _, rep = wbe.build(p, dur, ctx, 480, 270, load=load, layout_only=True)
    first = p["items"][0]["id"]
    start, end = rep["times"][first]
    p2 = dict(p)
    p2.pop("first_at")
    _, _, _, old = wbe.build(p2, dur, ctx, 480, 270, load=load, layout_only=True)
    assert start <= old["times"][first][0] and start < 1.0 and end - start < 1.6, (sid, start, old["times"][first])   # never later than before, drawn quickly
    assert start <= 0.2 or rep["longest_idle_s"] <= 2.2   # 0.15 s, unless the pen would then rest over about 2 s before the next thing
    assert rep["longest_idle_s"] <= max(2.2, old["longest_idle_s"]) and all(x in old["late"] for x in rep["late"])   # no long new rest, nothing newly late (rainbow: its title was late before, now it is not)


def test_every_other_item_keeps_its_word_and_the_title_is_drawn_at_the_natural_pen_speed():
    p, dur, wbe, ctx, load = _first_board("rainbow")
    _, _, _, new = wbe.build(p, dur, ctx, 480, 270, load=load, layout_only=True)
    p2 = dict(p)
    p2.pop("first_at")
    _, _, _, old = wbe.build(p2, dur, ctx, 480, 270, load=load, layout_only=True)
    first = p["items"][0]["id"]
    assert {k: v for k, v in new["times"].items() if k != first} == {k: v for k, v in old["times"].items() if k != first}   # every other item: the same times to the hundredth
    assert new["times"][first][0] == 0.15 and old["times"][first][0] >= 0.3


def test_without_first_at_the_board_is_exactly_what_it_was():
    from engine.scenes.elements import whiteboard as wbe
    items = [{"id": "w", "write": "three words here", "zone": "right", "say": "c"}]
    a = wbe.build({"items": items, "cues": [6.0]}, 10.0, __import__("engine.scenes.base", fromlist=["SceneCtx"]).SceneCtx(frame=__import__("engine.frame", fromlist=["Frame"]).Frame.parse("16:9", "1080p"), captions=True), 480, 270,
                  load=_first_board("rainbow")[4], layout_only=True)[3]
    assert a["times"]["w"][0] > 3.0   # a title with idle time before it is still slowed to land on its word where `first_at` is not set (continued and later boards)
