"""R227 task 4: the backend-safe first steps of the removal of the 5-second clip path (docs/LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md section 3, steps 0, 1 and the compatibility story of 3), behind the plans knob
`vidup_retired`, OFF by default. OFF: nothing at all changes (the existing clip suites are the proof; two checks here). ON: capabilities.video_upload says unavailable (same shape, enabled false, requires_plan null);
the clip API and a Create request that carries clips answer 503 `video_upload_paused` with the sentence released apps already show; photos, My media, reads/deletes of existing clips and every string released apps match stay."""
import json

import boto3
import pytest

import sf_launcher
import vidup_api as VA
from common import i18n, plans, vidup as V
from tests.test_hardening import _event, launcher  # noqa: F401  (fixture)
from tests.test_plans import OPEN, USER, app_event, give_plan, plans_on  # noqa: F401  (fixtures)
from tests.test_video_upload import BUCKET, call, env  # noqa: F401  (fixtures)

PAUSED_TEXT = "Adding video clips is paused for a while. Photos still work."
CLIP = "a" * 32


def test_the_knob_is_off_by_default_and_documented_as_a_runtime_plans_knob():
    assert plans.KNOBS["vidup_retired"][0] is False and plans.config()["vidup_retired"] is False and V.retired() is False
    assert "vidup_retired" in plans.clean_config({"vidup_retired": True}) and plans.clean_config({"vidup_retired": True})["vidup_retired"] is True


def test_off_nothing_changes_for_the_clip_api_and_capabilities(env, monkeypatch):
    monkeypatch.setenv("VIDUP_API_URL", "https://v.example")
    body = {"size_bytes": 3_000_000, "content_type": "video/mp4", "use_audio": False}
    assert call("POST", body=body)[0] == 201
    c = V.capabilities(USER, plans.public_limits(plans.rights("free")), plans.config())
    assert c["enabled"] is True and c["available"] is True and c["paused"] is False


def test_on_capabilities_say_unavailable_in_the_same_shape(env, monkeypatch):
    monkeypatch.setenv("VIDUP_API_URL", "https://v.example")
    free = plans.public_limits(plans.rights("free"))
    before = V.capabilities(USER, free, plans.config())
    plans.set_config({**OPEN, "vidup_retired": True})
    after = V.capabilities(USER, free, plans.config())
    assert set(after) == set(before)                                                 # no key appears or goes: released apps parse it as before
    assert after["enabled"] is False and after["available"] is False and after["paused"] is False and after["requires_plan"] is None
    assert after["clips_per_day"] == before["clips_per_day"] and after["used_seconds"] == before["used_seconds"] and after["formats"] == before["formats"]


def test_on_new_clips_are_refused_with_the_code_and_sentence_released_apps_show_and_nothing_is_counted(env):
    plans.set_config({**OPEN, "vidup_retired": True})
    body = {"size_bytes": 3_000_000, "content_type": "video/mp4", "use_audio": False}
    code, b = call("POST", body=body)
    assert code == 503 and b["code"] == "video_upload_paused" and b["message"] == PAUSED_TEXT and V.used_today(USER) == 0
    # the other two ways to make a clip: from a library video (PREPARE) and the analysis of a pending one
    ev = app_event(user=USER, body={"library_id": "x" * 8, "start": 0})
    ev["requestContext"]["http"] = {"method": "POST"}
    ev["rawPath"] = f"/users/{USER}/video-uploads/from-library"
    ev["pathParameters"] = {"user_id": USER}
    r = VA.handler(ev, None)
    assert r["statusCode"] == 503 and json.loads(r["body"])["code"] == "video_upload_paused"
    code, b = call("POST", cid=CLIP, analyse=True)
    assert code == 503 and b["code"] == "video_upload_paused"
    # reading and deleting what exists still works
    assert call("GET")[0] == 200 and call("DELETE", cid=CLIP)[0] == 204
    plans.set_config({**OPEN})
    assert call("POST", body=body)[0] == 201                                         # the flag is a switch both ways, no deploy


def test_on_the_released_strings_and_codes_are_kept():
    assert i18n.t("vidup.paused", "en") == PAUSED_TEXT and i18n.t("vidup.paused", "es").startswith("Agregar clips de video está en pausa")
    # R230/R231 (38ef6b6b, 30 Nov 2026): no separate cap on videos any more, photos and videos share ONE total per video, and the message says so. The key is kept; its text is pinned whole.
    assert i18n.t("vidup.too_many_clips", "en", max=6) == "A video can use up to 6 photos and videos together. Remove some and send it again."
    assert i18n.t("vidup.too_many_clips", "es", max=6) == "Un video puede usar hasta 6 fotos y videos juntos. Quita algunos y envíalo de nuevo."
    assert sf_launcher.too_many_clips_text() == f"'video_assets' must be a list of at most {V.MAX_IDS_PER_VIDEO} different clip ids"
    e = V.retired_refusal()
    assert (e.code, e.status, e.key) == ("video_upload_paused", 503, "vidup.paused")


def test_on_a_create_request_with_clips_gets_the_paused_answer_before_any_charge_and_photos_still_work(launcher, plans_on, monkeypatch):
    monkeypatch.setenv("VIDUP_BUCKET", "vidup-test")
    give_plan(USER, "pro")
    body = {"prompt": "My cat and the beach this summer", "target_minutes": 0.5, "client_request_id": "retire-test-0001", "video_assets": [CLIP]}
    plans.set_config({**OPEN, "vidup_retired": True})
    r = launcher.handler(_event(user=USER, body=body), None)
    assert r["statusCode"] == 503, r["body"]
    assert json.loads(r["body"]) == {"code": "video_upload_paused", "message": PAUSED_TEXT} and launcher.fake.calls == []
    # the backstop text released apps match is unchanged and still comes first for a malformed list
    r = launcher.handler(_event(user=USER, body={**body, "video_assets": ["not-an-id"]}), None)
    assert r["statusCode"] == 400 and "'video_assets' must be a list" in json.loads(r["body"])["message"]
    # OFF: the old behaviour for the same request (the clip is not ready: 400 clip_not_ready), and a request without clips goes through either way
    plans.set_config({**OPEN})
    r = launcher.handler(_event(user=USER, body={**body, "client_request_id": "retire-test-0002"}), None)
    assert r["statusCode"] == 400 and json.loads(r["body"])["code"] == "clip_not_ready"
    plans.set_config({**OPEN, "vidup_retired": True})
    plain = {k: v for k, v in body.items() if k != "video_assets"}
    assert launcher.handler(_event(user=USER, body={**plain, "client_request_id": "retire-test-0003"}), None)["statusCode"] == 202
