"""AI data consent (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md): the record, the version, the three routes, the enforcement knob (off = the old behaviour; on = 403 `ai_consent_required`
at generate / retry / resume, Better dictation and the video-upload analysis), the status in capabilities, and the account deletion. Fake AWS, fake provider: nothing is paid."""
import base64
import json
import re

import pytest

import capabilities_api
import dictation_api
import vidup_api
import wallet_api
from common import ai_consent, deletion, i18n, plans, stt
from tests.test_hardening import _event, launcher  # noqa: F401  (the fixture)
from tests.test_plans import OPEN, USER, OTHER, app_event, body_of, give_plan, plans_on  # noqa: F401  (fixtures)

RES = "/users/{user_id}/ai-consent"
AUDIO = base64.b64encode(b"x" * 20000).decode()


@pytest.fixture
def world(plans_on, monkeypatch):
    ai_consent.set_resource(None)
    yield plans_on
    ai_consent.set_resource(None)


def knobs(**kw):
    plans.set_config({**OPEN, **kw})


def route(method, user=USER, body=None, headers=None, path_user=None):
    ev = app_event(user=user, body=body, resource=RES, method=method, headers=headers)
    ev["pathParameters"] = {"user_id": path_user or user}
    if body is None:
        ev["body"] = None
    return wallet_api.handler(ev, None)


def put(version=1, platform="ios", app_version="1.0.3", **kw):
    return route("PUT", body={"version": version, "platform": platform, "app_version": app_version}, **kw)


# ======================================================================== the knobs
def test_the_knobs_are_dark_by_default(world):
    c = plans.config()
    assert c["ai_consent_required"] is False and c["ai_consent_version"] == 1
    assert ai_consent.enforced() is False and ai_consent.required_version() == 1


def test_a_bad_knob_value_is_refused_by_the_admin_coercion():
    with pytest.raises(ValueError):
        plans._coerce("ai_consent_version", 0)
    with pytest.raises(ValueError):
        plans._coerce("ai_consent_required", "maybe")
    assert plans._coerce("ai_consent_required", "on") is True and plans._coerce("ai_consent_version", "2") == 2


# ======================================================================== status, give, withdraw
def test_a_new_account_has_not_consented_and_the_status_carries_the_providers(world):
    r = route("GET")
    b = body_of(r)
    assert r["statusCode"] == 200 and r["headers"]["Cache-Control"] == "no-store"
    assert b["consented"] is False and b["consent"] is None and b["required"] is False and b["version"] == 1
    assert [p["id"] for p in b["providers"]] == ["aws", "openai", "tavily"] and all(p["name"] and p["what"] for p in b["providers"])
    assert b["privacy_url"] == "https://videomk.com/privacy"


def test_the_status_follows_the_language(world):
    es = body_of(route("GET", headers={"X-Locale": "es"}))
    assert es["privacy_url"] == "https://videomk.com/es/privacy" and "Amazon Bedrock" in es["providers"][0]["what"] and "voz" in es["providers"][1]["what"]


def test_giving_consent_stores_version_time_platform_and_app_version(world):
    r = put()
    b = body_of(r)
    assert r["statusCode"] == 200 and b["consented"] is True
    c = b["consent"]
    assert c["version"] == 1 and c["platform"] == "ios" and c["app_version"] == "1.0.3" and re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", c["at"])
    item = world.ddb.Table("Usage").get_item(Key={"user_id": f"aiconsent:{USER}", "day": "v"})["Item"]
    assert item["version"] == 1 and "ttl" not in item   # no expiry: it stays until withdrawn or the account is deleted
    assert body_of(route("GET"))["consented"] is True


def test_the_same_version_again_keeps_the_first_date(world):
    first = body_of(put())["consent"]["at"]
    ai_consent.give(USER, {"version": 1, "platform": "android", "app_version": "9"}, "en", now=4_000_000_000)
    assert body_of(route("GET"))["consent"]["at"] == first and body_of(route("GET"))["consent"]["platform"] == "ios"


@pytest.mark.parametrize("body", [None, [], {}, {"version": "1", "platform": "ios"}, {"version": True, "platform": "ios"}, {"version": 1, "platform": "windows"}, {"version": 1, "platform": "ios", "app_version": "x" * 33},
                                  {"version": 1, "platform": "ios", "app_version": 5}])
def test_bad_bodies_are_refused_and_nothing_is_stored(world, body):
    r = route("PUT", body=body) if body is not None else wallet_api.handler({**app_event(resource=RES, method="PUT"), "body": "not json"}, None)
    assert r["statusCode"] == 400 and body_of(r)["code"] == "bad_request"
    assert "Item" not in world.ddb.Table("Usage").get_item(Key={"user_id": f"aiconsent:{USER}", "day": "v"})


def test_a_version_bump_asks_again_and_a_stale_version_is_refused(world):
    put()
    knobs(ai_consent_version=2)
    assert body_of(route("GET"))["consented"] is False and body_of(route("GET"))["version"] == 2
    r = put(version=1)
    assert r["statusCode"] == 409 and body_of(r)["code"] == "ai_consent_version" and body_of(r)["version"] == 2
    assert put(version=3)["statusCode"] == 409
    b = body_of(put(version=2))
    assert b["consented"] is True and b["consent"]["version"] == 2


def test_withdrawing_removes_the_record_and_is_safe_to_repeat(world):
    put()
    b = body_of(route("DELETE"))
    assert b["consented"] is False and b["consent"] is None
    assert "Item" not in world.ddb.Table("Usage").get_item(Key={"user_id": f"aiconsent:{USER}", "day": "v"})
    assert route("DELETE")["statusCode"] == 200
    assert put()["statusCode"] == 200 and body_of(route("GET"))["consented"] is True   # and the person can agree again


def test_the_routes_need_the_signed_in_account_and_stay_private(world):
    put()
    assert route("GET", path_user=OTHER)["statusCode"] == 403 and route("PUT", path_user=OTHER, body={"version": 1, "platform": "ios"})["statusCode"] == 403 and route("DELETE", path_user=OTHER)["statusCode"] == 403
    noauth = app_event(resource=RES, method="GET")
    noauth["requestContext"] = {}
    assert wallet_api.handler(noauth, None)["statusCode"] == 401
    assert body_of(route("GET", user=OTHER))["consented"] is False   # another account's agreement is not visible or shared
    assert route("PATCH")["statusCode"] == 405


# ======================================================================== enforcement
def dictate(user=USER):
    ev = app_event(user=user, body={"audio": AUDIO, "mime": "audio/webm", "seconds": 30})
    r = dictation_api.handler(ev, None)
    return r["statusCode"], body_of(r)


class Provider:
    def __init__(self):
        self.calls = 0

    def transcribe(self, audio, mime, languages, prompt="", claimed=None):
        self.calls += 1
        return {"text": "Make a video about my coffee shop", "language": "en", "seconds": 30, "cost_usd": stt.cost_usd(30), "model": "gpt-transcribe", "provider": "openai"}


@pytest.fixture
def provider(world, monkeypatch):
    p = Provider()
    monkeypatch.setattr(stt, "provider", lambda name=None: p)
    give_plan(USER, "pro")
    return p


def test_knob_off_dictation_works_without_consent(provider):
    code, b = dictate()
    assert code == 200 and b["text"].startswith("Make a video") and provider.calls == 1


def test_knob_on_dictation_is_refused_until_the_person_agrees_and_the_audio_goes_nowhere(provider):
    knobs(ai_consent_required=True)
    code, b = dictate()
    assert code == 403 and b["code"] == "ai_consent_required" and b["version"] == 1 and b["message"] and provider.calls == 0
    put()
    assert dictate()[0] == 200 and provider.calls == 1
    route("DELETE")
    assert dictate()[1]["code"] == "ai_consent_required" and provider.calls == 1   # withdrawal bites at once


def test_the_refusal_is_in_the_persons_language(provider):
    knobs(ai_consent_required=True)
    ev = app_event(body={"audio": AUDIO, "mime": "audio/webm"}, headers={"X-Locale": "es"})
    assert "Acepta" in body_of(dictation_api.handler(ev, None))["message"]


def gen(launcher, user=USER, resource="/users/{user_id}/videos/generate", method="POST", **kw):
    ev = app_event(user=user, resource=resource, method=method, **kw)
    return launcher.handler(ev, None)


def test_knob_off_generate_is_as_before(world, launcher):
    r = gen(launcher)
    assert r["statusCode"] == 202 and len(launcher.fake.calls) == 1


def test_knob_on_generate_retry_and_resume_need_the_consent_and_nothing_starts(world, launcher):
    knobs(ai_consent_required=True)
    for res in ("/users/{user_id}/videos/generate", "/users/{user_id}/videos/{video_id}/retry", "/users/{user_id}/videos/{video_id}/resume"):
        r = gen(launcher, resource=res)
        assert r["statusCode"] == 403 and body_of(r)["code"] == "ai_consent_required", res
    assert launcher.fake.calls == []
    put()
    assert gen(launcher)["statusCode"] == 202 and len(launcher.fake.calls) == 1


def test_knob_on_nothing_that_sends_no_content_is_refused(world, launcher):
    knobs(ai_consent_required=True)
    for res, method in (("/users/{user_id}/videos/{video_id}/cancel", "POST"), ("/users/{user_id}/videos/{video_id}", "DELETE"), ("/users/{user_id}/videos/{video_id}/draft", "GET")):
        r = gen(launcher, resource=res, method=method)
        assert body_of(r).get("code") != "ai_consent_required", res
    r = gen(launcher, resource="/users/{user_id}/videos/quote")
    assert body_of(r).get("code") != "ai_consent_required"


def test_another_accounts_consent_does_not_count(world, launcher):
    knobs(ai_consent_required=True)
    put(user=OTHER)
    assert gen(launcher)["statusCode"] == 403


def test_a_version_bump_stops_the_launcher_again(world, launcher):
    knobs(ai_consent_required=True)
    put()
    assert gen(launcher)["statusCode"] == 202
    knobs(ai_consent_required=True, ai_consent_version=2)
    assert gen(launcher, body={"prompt": "A different short explainer about volcanoes", "target_minutes": 0.5})["statusCode"] == 403


def test_a_read_problem_with_the_knob_on_stops_the_request_without_sending_anything(world, monkeypatch):
    from botocore.exceptions import ClientError
    knobs(ai_consent_required=True)

    def broken(user):
        raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException"}}, "GetItem")
    monkeypatch.setattr(ai_consent, "get", broken)
    r = ai_consent.refusal(USER, "en")
    assert r["statusCode"] == 503 and json.loads(r["body"])["code"] == "ai_consent_unavailable"
    knobs()
    assert ai_consent.refusal(USER, "en") is None   # knob off: no read at all


def test_knob_off_never_reads_the_record(world, monkeypatch):
    monkeypatch.setattr(ai_consent, "get", lambda user: (_ for _ in ()).throw(AssertionError("read")))
    assert ai_consent.refusal(USER, "en") is None


def vidup_event(path, method="POST", user=USER, clip=None):
    pp = {"user_id": user, **({"clip_id": clip} if clip else {})}
    return {"pathParameters": pp, "rawPath": path, "requestContext": {"http": {"method": method}, "authorizer": {"jwt": {"claims": {"sub": user}}}}, "headers": {}, "body": json.dumps({"library_id": "m" * 12})}


def test_video_upload_analysis_and_library_prepare_need_the_consent(world):
    knobs(ai_consent_required=True)
    clip = "a" * 32
    for path, c in ((f"/users/{USER}/video-uploads/{clip}/analyse", clip), (f"/users/{USER}/video-uploads/from-library", None)):
        r = vidup_api.handler(vidup_event(path, clip=c), None)
        assert r["statusCode"] == 403 and json.loads(r["body"])["code"] == "ai_consent_required", path
    assert vidup_api.handler(vidup_event(f"/users/{USER}/video-uploads", "GET"), None)["statusCode"] != 403   # listing sends nothing to a provider
    put()
    r = vidup_api.handler(vidup_event(f"/users/{USER}/video-uploads/{clip}/analyse", clip=clip), None)
    assert json.loads(r["body"]).get("code") != "ai_consent_required"   # past the gate (the clip itself does not exist here: not_found)


def test_video_upload_is_untouched_with_the_knob_off(world):
    clip = "a" * 32
    r = vidup_api.handler(vidup_event(f"/users/{USER}/video-uploads/{clip}/analyse", clip=clip), None)
    assert json.loads(r["body"]).get("code") != "ai_consent_required"


# ======================================================================== capabilities
def caps(user=USER, **kw):
    return body_of(capabilities_api.handler(app_event(user=user, **kw), None))


def test_capabilities_carry_the_status_so_no_extra_call_is_needed(world):
    c = caps()["ai_consent"]
    assert c["required"] is False and c["version"] == 1 and c["consented"] is False and [p["id"] for p in c["providers"]] == ["aws", "openai", "tavily"]
    put()
    knobs(ai_consent_required=True, ai_consent_version=1)
    c = caps()["ai_consent"]
    assert c["required"] is True and c["consented"] is True and c["consent"]["platform"] == "ios"
    knobs(ai_consent_required=True, ai_consent_version=2)
    assert caps()["ai_consent"]["consented"] is False and caps()["ai_consent"]["version"] == 2


# ======================================================================== deletion
def test_the_account_deletion_removes_the_record(world):
    put()
    put(user=OTHER)
    assert "aiconsent:" in deletion.USAGE_PREFIXES
    out = deletion.step_usage(USER, deletion.Budget())
    assert out["rows"] >= 1
    assert "Item" not in world.ddb.Table("Usage").get_item(Key={"user_id": f"aiconsent:{USER}", "day": "v"})
    assert "Item" in world.ddb.Table("Usage").get_item(Key={"user_id": f"aiconsent:{OTHER}", "day": "v"})   # nobody else's


# ======================================================================== the texts
def test_provider_texts_are_plain_and_true_to_the_audit(world):
    names = {p["id"]: p for p in ai_consent.PROVIDERS}
    assert set(names) == {"aws", "openai", "tavily"}
    for p in ai_consent.PROVIDERS:
        for lang, text in p["what"].items():
            assert text and text[-1] in ".。" and not re.search(r"\s[-–—]\s|[–—]", text), (p["id"], lang)
    assert "Anthropic" in names["aws"]["what"]["en"] and "Cohere" in names["aws"]["what"]["en"] and "Polly" in names["aws"]["what"]["en"]
    assert "speech" in names["openai"]["what"]["en"] and "safe" in names["openai"]["what"]["en"]
    assert "never your photos" in names["tavily"]["what"]["en"] and "improve its own service" in names["tavily"]["what"]["en"]   # what the privacy page says about Tavily


def test_error_texts_exist_in_both_languages_without_dashes():
    for key in ("consent.required", "consent.invalid", "consent.version"):
        en, es = i18n.t(key, "en"), i18n.t(key, "es")
        assert en != es and en != key and es != key and not re.search(r"\s[-–—]\s|[–—]", en + es)
