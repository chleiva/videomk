"""R351 consents (docs/R351_CODE_NOTES.md): photo time/place (default OFF, server drops without it), the Terms/age acceptance record, marketing opt-in with proof, withdrawal, account deletion,
and that My media uploads are held by the AI consent when its knob is on. Fake AWS: nothing is paid."""
import json
import re

import pytest

import wallet_api
from common import ai_consent, consents, deletion, library, plans
import library_api
import sf_launcher
from tests.test_hardening import _event, launcher  # noqa: F401  (the fixture)
from tests.test_plans import OPEN, USER, OTHER, app_event, body_of, plans_on  # noqa: F401  (fixtures)

RES = "/users/{user_id}/ai-consent"


@pytest.fixture
def world(plans_on):
    consents.set_resource(None)
    ai_consent.set_resource(None)
    yield plans_on
    consents.set_resource(None)
    ai_consent.set_resource(None)


def call(method, query=None, body=None, user=USER, path_user=None, ip="203.0.113.7"):
    ev = app_event(user=user, body=body, resource=RES, method=method, ip=ip)
    ev["pathParameters"] = {"user_id": path_user or user}
    ev["queryStringParameters"] = query
    if body is None:
        ev["body"] = None
    return wallet_api.handler(ev, None)


def put(kind, version=None, platform="web", **kw):
    version = consents.WORDING[kind] if version is None else version   # the wording in force (photo_meta is 2 since R462)
    extra = {k: kw.pop(k) for k in ("user", "ip", "path_user") if k in kw}
    return call("PUT", body={"kind": kind, "version": version, "platform": platform, "app_version": "1.0.3", **kw}, **extra)


def item(world, kind, user=USER):
    return world.ddb.Table("Usage").get_item(Key={"user_id": f"{consents.PREFIX[kind]}{user}", "day": "v"}).get("Item")


# ---------------------------------------------------------------- default OFF
def test_a_new_account_has_given_nothing(world):
    b = body_of(call("GET", {"kind": "all"}))
    assert b["photo_meta"]["granted"] is False and b["marketing"]["granted"] is False and b["terms"]["accepted"] is False
    assert b["terms"]["min_age"] == 18 and b["privacy_url"].endswith("/privacy")
    assert consents.photo_meta_allowed(USER) is False


def test_the_old_ai_consent_route_is_untouched(world):
    b = body_of(call("GET"))
    assert "providers" in b and "photo_meta" not in b


# ---------------------------------------------------------------- photo time and place
def test_photo_consent_is_recorded_with_version_time_platform(world):
    r = put("photo_meta", platform="ios")
    assert r["statusCode"] == 200 and body_of(r)["photo_meta"]["granted"] is True
    it = item(world, "photo_meta")
    assert it["version"] == 2 and it["platform"] == "ios" and it["state"] == "granted" and "ttl" not in it and re.match(r"^\d{4}-\d\d-\d\dT", it["at"])
    assert "ip" not in it   # the place consent keeps no IP: not needed as proof
    assert consents.photo_meta_allowed(USER) is True and consents.photo_meta_allowed(OTHER) is False


def test_withdrawal_switches_it_off_and_keeps_the_proof_of_the_grant(world):
    put("photo_meta")
    b = body_of(call("DELETE", {"kind": "photo_meta"}))
    assert b["photo_meta"]["granted"] is False and b["photo_meta"]["withdrawn_at"]
    assert item(world, "photo_meta")["state"] == "withdrawn" and item(world, "photo_meta")["at"]
    assert consents.photo_meta_allowed(USER) is False
    assert put("photo_meta")["statusCode"] == 200 and consents.photo_meta_allowed(USER) is True   # and it can be given again, as a new grant
    assert call("DELETE", {"kind": "photo_meta"}, user=OTHER)["statusCode"] == 200   # withdrawing what was never given is not an error


def test_a_stale_wording_version_is_refused_and_a_read_failure_is_not_consent(world, monkeypatch):
    r = put("photo_meta", version=7)
    assert r["statusCode"] == 409 and body_of(r)["code"] == "consent_version" and body_of(r)["version"] == 2
    put("photo_meta")
    monkeypatch.setitem(consents.WORDING, "photo_meta", 3)
    assert consents.photo_meta_allowed(USER) is False   # the wording changed: asked again
    monkeypatch.setitem(consents.WORDING, "photo_meta", 2)
    monkeypatch.setattr(consents, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert consents.photo_meta_allowed(USER) is False   # the safe side


@pytest.mark.parametrize("body", [None, [], {}, {"kind": "x", "version": 1, "platform": "web"}, {"kind": "photo_meta", "version": "1", "platform": "web"}, {"kind": "photo_meta", "version": True, "platform": "web"},
                                  {"kind": "photo_meta", "version": 1, "platform": "windows"}, {"kind": "photo_meta", "version": 1, "platform": "web", "app_version": "x" * 33},
                                  {"kind": "terms", "version": 1, "platform": "web"}, {"kind": "terms", "version": 1, "platform": "web", "confirmed": "yes"}])
def test_bad_bodies_are_refused_and_nothing_is_stored(world, body):
    ev = app_event(resource=RES, method="PUT", body=body)
    ev["pathParameters"] = {"user_id": USER}
    if body is None:
        ev["body"] = "not json"
    r = wallet_api.handler(ev, None)
    assert r["statusCode"] == 400 and body_of(r)["code"] == "bad_request"
    assert all(item(world, k) is None for k in consents.KINDS)


def test_routes_need_the_signed_in_account(world):
    put("photo_meta")
    assert call("GET", {"kind": "all"}, path_user=OTHER)["statusCode"] == 403
    assert body_of(call("GET", {"kind": "all"}, user=OTHER))["photo_meta"]["granted"] is False
    assert call("PATCH", {"kind": "all"})["statusCode"] == 405


# ---------------------------------------------------------------- the server drops what it must not keep
def slot(i=0, **extra):
    return {"size": 1000 + i, "sha256": f"{i:064x}", "taken": "2026-06-05T09:00:00", "lat": 51.5074, "lon": -0.1278, "src": "exif", **extra}


def test_library_slots_drop_time_and_place_without_consent_and_round_with_it():
    s = library.valid_slot(slot())
    assert s["lat"] == 51.51 and s["lon"] == -0.13 and s["taken"] == "2026-06-05T09:00:00"   # what the validator keeps (rounded to about 1 km)


def test_sf_launcher_drops_media_meta_and_library_times_for_an_account_without_consent(world):
    options = {"media": ["a" * 16], "media_meta": {"a" * 16: {"taken": "2026-06-05T09:00:00", "lat": 51.51, "lon": -0.13}}, "understand_media": [{"id": "L1", "taken": "2026-06-05T09:00:00", "tsrc": "exif", "tz": "+01:00", "dur": 5}]}
    sf_launcher.drop_unconsented_meta(USER, options)
    assert "media_meta" not in options and options["no_media_meta"] is True and options["understand_media"] == [{"id": "L1", "dur": 5}]
    put("photo_meta")
    options2 = {"media_meta": {"a" * 16: {"taken": "2026-06-05T09:00:00"}}, "understand_media": [{"id": "L1", "taken": "2026-06-05T09:00:00"}]}
    sf_launcher.drop_unconsented_meta(USER, options2)
    assert options2["media_meta"] and "no_media_meta" not in options2 and options2["understand_media"][0]["taken"]


def test_library_body_time_facts_are_dropped_for_bulk_and_single_video_adds():
    b = library_api._without_time({"items": [{"size": 5, "taken": "2026-01-01T00:00:00", "tz": "+01:00", "name": "x"}], "taken": "2026-01-01T00:00:00", "size": 5})
    assert b == {"items": [{"size": 5}], "size": 5}


def test_my_media_uploads_are_held_by_the_ai_consent_when_its_knob_is_on(world):
    def up():
        ev = app_event(resource="/users/{user_id}/library/uploads", method="POST", body={"items": [{"size": 10, "sha256": "a" * 64}]})
        ev["pathParameters"] = {"user_id": USER}
        return library_api.handler(ev, None)
    plans.set_config({**OPEN, "ai_consent_required": True})
    r = up()
    assert r["statusCode"] == 403 and body_of(r)["code"] == "ai_consent_required"
    plans.set_config({**OPEN, "ai_consent_required": False})
    assert up()["statusCode"] != 403 or body_of(up()).get("code") != "ai_consent_required"


# ---------------------------------------------------------------- terms (the light clickwrap line) and marketing (proof)
def test_terms_acceptance_is_recorded_without_a_gate_and_cannot_be_withdrawn(world):
    assert put("terms", platform="android")["statusCode"] == 400   # needs confirmed: the app sends it only after the line was shown and the person continued
    r = put("terms", platform="android", confirmed=True)
    b = body_of(r)["terms"]
    assert b["accepted"] is True and b["platform"] == "android" and b["min_age"] == 18
    first = b["at"]
    put("terms", platform="web", confirmed=True, user=USER)
    assert body_of(call("GET", {"kind": "all"}))["terms"]["at"] == first   # the first acceptance keeps its date
    assert call("DELETE", {"kind": "terms"})["statusCode"] == 400


def test_marketing_opt_in_keeps_the_proof_and_withdrawal_is_recorded(world):
    assert body_of(call("GET", {"kind": "all"}))["marketing"]["granted"] is False
    r = put("marketing", platform="web", ip="198.51.100.9")
    assert body_of(r)["marketing"]["granted"] is True
    it = item(world, "marketing")
    assert it["version"] == 1 and it["platform"] == "web" and it["ip"] == "198.51.100.9" and it["app_version"] == "1.0.3" and it["at"] and it["state"] == "granted"
    w = body_of(call("DELETE", {"kind": "marketing"}))["marketing"]
    assert w["granted"] is False and w["withdrawn_at"]
    it = item(world, "marketing")
    assert it["state"] == "withdrawn" and it["at"] and it["withdrawn_at"]   # the proof of the first tick stays; the withdrawal is dated


def test_a_forged_ip_value_is_not_stored(world):
    put("marketing", ip="not an ip; drop table")
    assert "ip" not in item(world, "marketing")


# ---------------------------------------------------------------- capabilities and deletion
def test_capabilities_carry_the_consents_block(world):
    import capabilities_api
    put("photo_meta")
    ev = app_event(method="GET")
    r = capabilities_api.handler(ev, None)
    assert r["statusCode"] == 200
    b = body_of(r)["consents"]
    assert b["photo_meta"]["granted"] is True and b["marketing"]["granted"] is False


def test_deleting_the_account_removes_every_consent_record(world):
    for k in consents.KINDS:
        put(k, **({"confirmed": True} if k == "terms" else {}))
    assert all(item(world, k) for k in consents.KINDS)
    for p in consents.PREFIX.values():
        assert p in deletion.USAGE_PREFIXES
    t = world.ddb.Table("Usage")
    for p in consents.PREFIX.values():
        t.delete_item(Key={"user_id": f"{p}{USER}", "day": "v"})


def test_the_request_check_that_sends_text_to_a_model_is_held_by_the_ai_consent_when_its_knob_is_on(world):
    import video_brief
    ev = app_event(resource="/users/{user_id}/videos/brief", method="POST", body={"prompt": "A short film about the sea and a lighthouse"})
    ev["pathParameters"] = {"user_id": USER}
    plans.set_config({**OPEN, "ai_consent_required": True})
    r = video_brief.handler(ev, None)
    assert r["statusCode"] == 403 and body_of(r)["code"] == "ai_consent_required"


# ---------------------------------------------------------------- videos follow the same consent (R352 hook connected)
VIDEO_FACTS = {"created": "2026-07-04T13:12:00.000000Z", "tags": {"lat": 41.9, "lon": 12.5, "local": "2026-07-04T15:12:00+0200"}}


def test_a_video_with_a_location_tag_and_a_creation_time_stores_and_uses_nothing_without_consent(world):
    from common import library_video_raw as raw, video_meta
    assert video_meta.allowed(USER) is False and video_meta.allowed("") is False
    assert raw.capture_time({}, VIDEO_FACTS, USER) is None              # the container's creation time is not used: the add time is
    assert raw.capture_place(USER, {}, VIDEO_FACTS) == {}               # the container's location tag is not named or stored
    assert raw.slot_place(USER, {"lat": 41.9, "lon": 12.5}) == {}       # the phone's own coordinates are dropped too
    assert raw.capture_time({"taken": "2026-01-01T10:00:00"}, VIDEO_FACTS, USER) == "2026-01-01T10:00:00"   # (the slot's time is already dropped at the slot without consent: vidup_api / library_api)
    assert raw.capture_time({}, VIDEO_FACTS) is None                     # no account given: the safe side


def test_the_same_video_stores_and_uses_both_with_consent_and_stops_after_withdrawal(world):
    from common import library_video_raw as raw, video_meta
    put("photo_meta")
    assert video_meta.allowed(USER) is True and video_meta.allowed(OTHER) is False
    assert raw.capture_time({}, VIDEO_FACTS, USER) == "2026-07-04T13:12:00"
    got = raw.capture_place(USER, {}, VIDEO_FACTS)
    assert got.get("pl") and "Rome" in got["pl"] and "lat" not in got and "lon" not in got
    assert "Rome" in raw.slot_place(USER, {"lat": 41.9, "lon": 12.5})["pl"]
    call("DELETE", {"kind": "photo_meta"})
    assert raw.capture_time({}, VIDEO_FACTS, USER) is None and raw.capture_place(USER, {}, VIDEO_FACTS) == {}


# ---------------------------------------------------------------- R462: the wording of 4 Dec 2026 (docs/CONSENT_WORDING_R462.md)
def test_the_photo_wording_is_version_2_and_a_grant_of_the_old_wording_is_asked_again(world):
    assert consents.WORDING == {"photo_meta": 2, "terms": 1, "marketing": 1}
    r = put("photo_meta", version=1)                                                              # a client that still shows the old text
    assert r["statusCode"] == 409 and body_of(r)["code"] == "consent_version" and body_of(r)["version"] == 2
    world.ddb.Table("Usage").put_item(Item={**consents._key("photo_meta", USER), "state": "granted", "version": 1, "at": "2026-12-02T10:00:00Z", "platform": "web"})   # given under the old wording
    assert consents.photo_meta_allowed(USER) is False                                             # not consent to the new text: time and place are dropped until the person answers again
    b = body_of(call("GET", {"kind": "all"}))["photo_meta"]
    assert b["granted"] is False and b["version"] == 2 and b["at"] is None                        # the default stays OFF (GDPR decision of 1 Dec 2026)
    assert put("photo_meta")["statusCode"] == 200 and consents.photo_meta_allowed(USER) is True


def test_the_three_clients_carry_the_approved_wording_and_version_2():
    """The owner's text of R462 is in the web, Android and iOS string files, in English and Spanish, and each client sends wording version 2 for photo_meta. The 'never sell' and 'Not now' lines are unchanged."""
    import json as _json
    import os as _os
    import xml.etree.ElementTree as ET

    root = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", ".."))
    en = {"title": "Use the time and place of your photos?",
          "ask": "With the time and place of your photos and videos, your video can tell the story day by day and name the places you visited.",
          "why": "The time puts your media in order and makes chapters such as \u2018Day 1\u2019 and \u2018Day 2\u2019. The place lets the story say \u2018Lisbon\u2019 instead of \u2018a city\u2019. "
                 "Without them the video is still made, in the order you added the files and without place names.",
          "not": "We never sell it. We keep only the time and a place rounded to about 1 km, never the exact spot. You can switch it off in Settings at any time and ask us to delete it.",
          "works": "Choosing \u201cNot now\u201d changes nothing else: VideoMK works fully without it."}
    web = {lang: _json.load(open(_os.path.join(root, "frontend", "src", "i18n", f"common.{lang}.json"), encoding="utf-8")) for lang in ("en", "es")}
    droid = {lang: {s.get("name"): (s.text or "") for s in ET.parse(_os.path.join(root, "mobile", "android", "app", "src", "main", "res", folder, "strings_consent.xml")).getroot()}
             for lang, folder in (("en", "values"), ("es", "values-es"))}
    ios = _json.load(open(_os.path.join(root, "mobile", "ios", "Packages", "VideoMKCore", "Sources", "VideoMKCore", "Strings", "Localizable.xcstrings"), encoding="utf-8"))["strings"]
    for k, text in en.items():
        assert web["en"][f"consent.photo_{k}"] == droid["en"][f"consent_photo_{k}"] == ios[f"consent.photo.{k}"]["localizations"]["en"]["stringUnit"]["value"] == text, k
        es = web["es"][f"consent.photo_{k}"]
        assert es == droid["es"][f"consent_photo_{k}"] == ios[f"consent.photo.{k}"]["localizations"]["es"]["stringUnit"]["value"] and es != text, k
    assert "día a día" in web["es"]["consent.photo_ask"] and "«Día 1»" in web["es"]["consent.photo_why"] and "«Lisboa»" in web["es"]["consent.photo_why"]
    src = lambda *p: open(_os.path.join(root, *p), encoding="utf-8").read()   # noqa: E731
    assert "{ photo_meta: 2, terms: 1, marketing: 1 }" in src("frontend", "src", "lib", "consents.ts")
    assert "kind == .photoMeta ? 2 : 1" in src("mobile", "ios", "Packages", "VideoMKCore", "Sources", "VideoMKCore", "Consents.swift")
    assert "if (kind == ConsentKind.PhotoMeta) 2 else 1" in src("mobile", "android", "app", "src", "main", "kotlin", "com", "videomk", "app", "core", "Consents.kt")
