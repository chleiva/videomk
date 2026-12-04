"""R192 first slice (docs/CREATE_FIRE_AND_FORGET_DESIGN.md): a library video is prepared AFTER Create, by the generate workflow's first steps (lambdas/prepare_media.py), for the apps that send
`prepare_after_create: true`; released apps keep the 409. A clip that cannot be prepared is left out and noted (decision D1). The 6-clip backstop has a machine code. Deterministic: moto, the real
launcher and analysis code, ffmpeg on tiny files, every model stubbed (the `world` of the raw-video tests), no network, no paid call."""
import json
import os
import time

import pytest

import prepare_media as PM
import sf_launcher
from common import library as lib
from common import making, plans, vidup as V, vidup_prepare
from tests.test_hardening import _event, launcher  # noqa: F401  (launcher is a fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import A, add_raw, clips, keys, prepare, run_clip, world  # noqa: F401  (fixtures: world, clips)
from tests.test_plans import give_plan, plans_on  # noqa: F401  (fixture)

PROMPT = "My cat and the beach this summer"


@pytest.fixture
def wf(world, launcher, monkeypatch):   # noqa: F811
    """The raw-video world plus the launcher, with the Create workflow's steps switched on and the analysis start going to the same stand-in function."""
    monkeypatch.setenv("PREPARE_MEDIA_STEP", "1")
    monkeypatch.setenv("MEDIA_BUCKET", "media-bucket")
    monkeypatch.setattr(sf_launcher, "_s3", world.s3)
    monkeypatch.setattr(PM, "_lam", lambda: world.lam)
    monkeypatch.setattr(PM, "_files_there", lambda rec: True)
    assets = os.environ["ASSETS_BUCKET"]
    world.assets = assets
    world.launcher = launcher
    return world


def generate(wf, library, rid, user=A, **extra):
    return wf.launcher.handler(_event(user=user, body={"prompt": PROMPT, "target_minutes": 0.5, "client_request_id": rid, "library_media": library, **extra}), None)


def sent(wf):
    return json.loads(wf.launcher.fake.calls[-1]["input"])


def video_row(wf, video_id):
    return wf.launcher._dynamodb.Table("Videos").get_item(Key={"video_id": video_id}).get("Item")


def step(kind, state):
    return PM.handle({"prepare_media_step": kind, "state": state}, None)


def balance(user=A):
    from common import wallet
    return sum(b["remaining"] for b in wallet.balance(user)["buckets"])


# ======================================================================== accept: Create no longer waits
def test_released_apps_keep_the_409_and_new_apps_are_accepted_with_the_credits_taken_and_the_phase_on_the_card(wf, clips):
    mid, _ = add_raw(wf, A, clips["end"])
    pick = [{"id": mid, "start": 1, "sound": True}]
    before = balance()
    r = generate(wf, pick, "old-client-0001")                                  # no field: exactly what it always did
    assert r["statusCode"] == 409 and json.loads(r["body"])["code"] == "video_not_prepared" and wf.launcher.fake.calls == [] and balance() == before
    r = generate(wf, pick, "new-client-0001", prepare_after_create=True)
    assert r["statusCode"] == 202, r["body"]
    state = sent(wf)
    assert state["prepare_media"] == [{"id": mid, "start": 1.0, "sound": True}] and "library_media" not in state and "video_assets" not in state   # nothing is prepared or brought yet
    assert balance() < before                                                  # the credits are reserved at accept, refunded as today when the workflow fails
    row = video_row(wf, state["video_id"])
    assert row["status"] == "STARTED_PROCESSING" and row["prepare_phase"] == "preparing" and "c_vidup" not in row
    assert making.prepare_view(row) == {"phase": "preparing"}
    assert json.loads(row["request_json"])["options"]["prepare_media"] == state["prepare_media"]                 # "Try again" starts the same request: it prepares again (cached, free)
    assert V.used_today(A) == 0 and wf.lam.calls[-1:] == [{"mode": "library_ingest", "user": A, "id": mid}]   # nothing was prepared by the launcher itself (the last analysis call is the add of the video)


def test_the_new_field_is_ignored_where_the_workflow_has_no_steps(wf, clips, monkeypatch):
    monkeypatch.delenv("PREPARE_MEDIA_STEP")
    mid, _ = add_raw(wf, A, clips["end"])
    r = generate(wf, [{"id": mid, "start": 1, "sound": True}], "new-client-0002", prepare_after_create=True)
    assert r["statusCode"] == 409 and json.loads(r["body"])["code"] == "video_not_prepared"                     # a server without the steps behaves as before
    assert not PM.wants({"prepare_after_create": True}) and PM.wants({"prepare_after_create": True}) is False
    monkeypatch.setenv("PREPARE_MEDIA_STEP", "1")
    assert PM.wants({"prepare_after_create": True}) and not PM.wants({}) and not PM.wants({"prepare_after_create": "yes"})


def test_a_ready_library_video_and_a_new_app_go_the_old_way_at_accept(wf, clips):
    mid, _ = add_raw(wf, A, clips["end"])
    cid = prepare(A, mid, start=1, sound=True)[1]["clip"]["id"]
    run_clip(cid)
    r = generate(wf, [{"id": mid, "start": 1, "sound": True}], "new-client-0003", prepare_after_create=True)
    assert r["statusCode"] == 202
    state = sent(wf)
    assert "prepare_media" not in state and [c["id"] for c in state["video_assets"]] == ["V1"]                    # nothing to wait for: brought at accept, as before
    assert "prepare_phase" not in video_row(wf, state["video_id"])


# ======================================================================== the workflow's steps
def test_the_steps_prepare_wait_bring_the_clip_charge_its_cost_once_and_clear_the_phase(wf, clips):
    mid, _ = add_raw(wf, A, clips["end"])
    assert generate(wf, [{"id": mid, "start": 1, "sound": True}], "new-client-0004", prepare_after_create=True)["statusCode"] == 202
    state = sent(wf)
    video_id = state["video_id"]
    n_before = len(wf.lam.calls)
    s1 = step("start", state)
    assert s1["prepare_done"] is False and s1["prepare"]["entries"][0]["s"] == "wait" and s1["prepare"]["deadline"] > time.time()
    cid = s1["prepare"]["entries"][0]["clip"]
    assert wf.lam.calls[n_before:] == [{"user": A, "clip": cid}] and V.get_record(A, cid)["status"] == V.ANALYSING and V.used_today(A) == 1   # the same preparation the apps asked for, once
    s2 = step("check", s1)
    assert s2["prepare_done"] is False                                         # the analysis has not run: the workflow waits (Wait state, 10 s) and asks again
    run_clip(cid)
    s3 = step("check", s2)
    assert s3["prepare_done"] is True and "prepare_media" not in s3 and "prepare" not in s3
    assert [c["id"] for c in s3["video_assets"]] == ["V1"] and s3["video_assets"][0]["clip"] == cid and s3["video_id"] == video_id    # what the plan step reads, unchanged
    # R353 (ecd39dfc, GDPR): the request text is not in the workflow input or in any step's state (AWS keeps that 90 days, undeletable); the video's record holds it and the Plan step reads it back.
    from common import exec_input
    assert "prompt" not in state and "prompt" not in s3 and PROMPT not in json.dumps(state) + json.dumps(s3)
    assert video_row(wf, video_id)["prompt"] == PROMPT and exec_input.hydrate(s3, video_row(wf, video_id))["prompt"] == PROMPT
    pfx = f"generation/v2/{video_id}/assets/"
    assert keys(wf, pfx, wf.assets) == [pfx + "uclip_V1.m4a", pfx + "uclip_V1.mp4"]
    row = video_row(wf, video_id)
    cost = float(V.get_record(A, cid)["c_vidup"])
    assert "prepare_phase" not in row and "skipped_media" not in row and float(row["c_vidup"]) == pytest.approx(cost) and row["vidup_ids"] == [cid] and float(row["cost_usd"]) == pytest.approx(cost)
    step("check", s2)                                                          # a retried step (Step Functions retries) adds nothing twice
    assert float(video_row(wf, video_id)["c_vidup"]) == pytest.approx(cost) and float(video_row(wf, video_id)["cost_usd"]) == pytest.approx(cost)
    assert making.prepare_view(video_row(wf, video_id)) == {}


def _row(wf, video_id, **extra):
    wf.launcher._dynamodb.Table("Videos").put_item(Item={"video_id": video_id, "user_id": A, "status": "STARTED_PROCESSING", "prepare_phase": "preparing", **extra})


def _state(video_id, entries, **extra):
    return {"user_id": A, "video_id": video_id, "prompt": PROMPT, "usage_day": "2026-11-29", "target_minutes": 0.5, "prepare_media": entries, **extra}


def test_a_clip_that_cannot_be_prepared_is_left_out_noted_and_the_video_goes_on_with_what_is_left(wf, clips):
    good, _ = add_raw(wf, A, clips["end"])
    wf.m.verdict = (False, "no", {"policy": "violence", "sure": True}, 0.0007)                                   # the check refuses the next preparation (neutral wording for the person)
    _row(wf, "vid-skip-1")
    s1 = step("start", _state("vid-skip-1", [{"id": good, "start": 0.0, "sound": False}, {"id": "9" * 16, "start": 0.0, "sound": False}], media=["photo1"]))
    entries = {e["id"]: e for e in s1["prepare"]["entries"]}
    assert entries["9" * 16]["s"] == "skip" and entries["9" * 16]["reason"] == "gone" and entries[good]["s"] == "wait"
    run_clip(entries[good]["clip"])                                            # the refused verdict: the clip record is `rejected`
    assert V.get_record(A, entries[good]["clip"])["status"] == V.REJECTED
    done = step("check", s1)
    assert done["prepare_done"] is True and "video_assets" not in done and done["media"] == ["photo1"]            # the photo still makes a video
    row = video_row(wf, "vid-skip-1")
    assert sorted(row["skipped_media"], key=lambda s: s["id"]) == sorted([{"id": good, "reason": "unusable"}, {"id": "9" * 16, "reason": "gone"}], key=lambda s: s["id"])
    assert "prepare_phase" not in row
    view = making.prepare_view({**row, "status": "COMPLETE"})
    assert len(view["skipped_media"]) == 2 and {s["reason"] for s in view["skipped_media"]} == {"unusable", "gone"} and "phase" not in view
    assert "violence" not in json.dumps(row, default=str)                      # a safety verdict is never named


def test_when_nothing_is_left_the_step_fails_so_the_workflow_refunds(wf, clips):
    _row(wf, "vid-skip-2")
    s1 = step("start", _state("vid-skip-2", [{"id": "8" * 16, "start": 0.0, "sound": False}]))
    with pytest.raises(PM.NothingUsable):
        step("check", s1)
    row = video_row(wf, "vid-skip-2")
    assert row["skipped_media"] == [{"id": "8" * 16, "reason": "gone"}] and "prepare_phase" not in row


def test_a_plan_without_the_right_or_a_spent_allowance_is_a_skipped_clip_with_the_reason_limit(wf, clips, monkeypatch):
    mid, _ = add_raw(wf, A, clips["end"])
    monkeypatch.setitem(plans.PLANS["pro"], "video_upload", False)
    _row(wf, "vid-skip-3")
    s1 = step("start", _state("vid-skip-3", [{"id": mid, "start": 0.0, "sound": False}], media=["p"]))
    assert s1["prepare"]["entries"][0]["s"] == "skip" and s1["prepare"]["entries"][0]["reason"] == "limit" and V.used_today(A) == 0
    monkeypatch.setitem(plans.PLANS["pro"], "video_upload", True)
    monkeypatch.setitem(plans.PLANS["pro"], "video_clips_per_day", 1)
    V.reserve_clip(A, "pro", plans.rights("pro", plans.config()), plans.config())                  # today's allowance is used
    _row(wf, "vid-skip-3b")
    s2 = step("start", _state("vid-skip-3b", [{"id": mid, "start": 0.0, "sound": False}], media=["p"]))
    assert s2["prepare"]["entries"][0]["s"] == "skip" and s2["prepare"]["entries"][0]["reason"] == "limit"


def test_a_clip_that_is_too_slow_is_left_out_after_the_bounded_wait(wf, clips):
    mid, _ = add_raw(wf, A, clips["end"])
    _row(wf, "vid-skip-4")
    s1 = step("start", _state("vid-skip-4", [{"id": mid, "start": 0.0, "sound": False}], media=["p"]))
    s2 = step("check", s1)
    assert s2["prepare_done"] is False
    late = {**s2, "prepare": {**s2["prepare"], "deadline": int(time.time()) - 1}}
    s3 = step("check", late)
    assert s3["prepare_done"] is True and video_row(wf, "vid-skip-4")["skipped_media"] == [{"id": mid, "reason": "slow"}]
    assert PM.WAIT_SECONDS == 300


def test_decision_d1_is_one_constant_off_means_the_video_fails_instead(wf, clips, monkeypatch):
    monkeypatch.setattr(PM, "SKIP_UNPREPARED_CLIPS", False)
    _row(wf, "vid-skip-5")
    s1 = step("start", _state("vid-skip-5", [{"id": "7" * 16, "start": 0.0, "sound": False}], media=["p"]))
    with pytest.raises(PM.ClipNotPrepared):
        step("check", s1)


def test_a_clip_taken_in_create_and_a_prepared_library_video_are_brought_together_in_order(wf, clips):
    mid, _ = add_raw(wf, A, clips["end"])
    cid = prepare(A, mid, start=1, sound=True)[1]["clip"]["id"]
    run_clip(cid)
    from tests.test_media_videos import make_clip
    own = make_clip(A, seed="taken-in-create")
    _row(wf, "vid-mix-1")
    s1 = step("start", _state("vid-mix-1", [{"id": mid, "start": 1.0, "sound": True}], video_assets=[own]))
    assert s1["prepare"]["entries"][0]["s"] == "ready" and s1["prepare"]["entries"][0]["clip"] == cid       # cached: no new clip, no new cost
    done = step("check", s1)
    assert done["prepare_done"] and [c["clip"] for c in done["video_assets"]] == [own, cid] and [c["id"] for c in done["video_assets"]] == ["V1", "V2"]
    assert V.used_today(A) == 1                                                # only the earlier preparation counted


# ======================================================================== the clip cap (WP0)
def test_the_six_clip_backstop_has_a_machine_code_a_plain_sentence_and_keeps_the_old_text(launcher):  # noqa: F811
    seven = [format(i, "032x") for i in range(1, 502)]   # R230: the backstop is the technical total of photos and videos (500), not 6
    r = launcher.handler(_event(body={"prompt": PROMPT, "video_assets": seven}), None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 400 and body["code"] == "too_many_video_clips" and body["max"] == 500 and body["picked"] == 501
    assert body["message"] == "'video_assets' must be a list of at most 500 different clip ids"                 # the shape of the text released apps match
    assert body["user_message"] == "A video can use up to 500 photos and videos together. Remove some and send it again."
    ev = _event(body={"prompt": PROMPT, "video_assets": seven})
    ev["headers"]["X-Locale"] = "es"
    es = json.loads(launcher.handler(ev, None)["body"])
    assert es["code"] == "too_many_video_clips" and es["user_message"].startswith("Un video puede usar hasta 500 fotos y videos juntos")
    dup = json.loads(launcher.handler(_event(body={"prompt": PROMPT, "video_assets": [seven[0], seven[0]]}), None)["body"])
    assert "code" not in dup and dup["message"].startswith("'video_assets' must be a list")                    # another malformed list is not the cap


def test_library_and_create_clips_over_the_cap_get_the_code_too_before_and_after_preparation(wf, clips, monkeypatch):
    from tests.test_media_videos import kept
    monkeypatch.setattr(V, "MAX_IDS_PER_VIDEO", 6)   # the code path is the same at any number: a small backstop keeps the test small
    many = [kept(A, seed=f"m{n}") for n in range(7)]
    r = sf_launcher.split_library_videos(A, {"library_media": many}, "en")
    b = json.loads(r["body"])
    assert r["statusCode"] == 400 and b["code"] == "too_many_video_clips" and "at most 6" in b["message"]
    mid, _ = add_raw(wf, A, clips["end"])
    six = [kept(A, seed=f"n{n}") for n in range(6)]
    o = {"library_media": six + [mid], "library_media_opts": {mid: {"start": 0.0, "sound": False}}}
    r = sf_launcher.split_library_videos(A, o, "en", defer=True)
    assert r["statusCode"] == 400 and json.loads(r["body"])["code"] == "too_many_video_clips"                 # 6 kept + 1 still to prepare = 7


def test_pending_library_videos_count_as_clips_for_the_plans_limit_and_are_not_left_in_the_options():
    o = {"video_assets": ["a" * 32], "prepare_media": [{"id": "x" * 16}, {"id": "y" * 16}]}
    PM.count_pending(o)
    assert len(o["video_assets"]) == 3
    plans.set_config({"photos_per_video_free": 2})   # a knob: Free holds 2 photos and videos together (30 by default)
    with pytest.raises(plans.PlanError) as e:
        plans.check_create({**o, "target_minutes": 0.25}, "free", plans.config())
    plans.set_config(None)
    assert e.value.code == "plan_photos" and "photos and videos together" in e.value.body("en")["message"]
    PM.uncount_pending(o)
    assert o["video_assets"] == ["a" * 32]
    only = {"prepare_media": [{"id": "x" * 16}]}
    PM.count_pending(only)
    PM.uncount_pending(only)
    assert "video_assets" not in only
    plain = {"video_assets": ["a" * 32]}
    PM.count_pending(plain)
    PM.uncount_pending(plain)
    assert plain == {"video_assets": ["a" * 32]}


# ======================================================================== what the apps read
def test_capabilities_say_whether_the_server_prepares_after_create(monkeypatch):
    monkeypatch.setenv("VIDUP_BUCKET", "b")
    monkeypatch.delenv("PREPARE_MEDIA_STEP", raising=False)
    plans.set_config(None)
    lim = {"video_upload": True, "video_clips_per_day": 3, "video_clips_per_video": 2}
    assert V.capabilities(A, lim)["prepare_after_create"] is False
    monkeypatch.setenv("PREPARE_MEDIA_STEP", "1")
    assert V.capabilities(A, lim)["prepare_after_create"] is True


def test_the_card_shows_the_phase_only_before_the_plan_and_skipped_media_with_plain_codes_only():
    assert making.prepare_view({"status": "STARTED_PROCESSING", "prepare_phase": "preparing"}) == {"phase": "preparing"}
    assert making.prepare_view({"status": "ASSETS_CREATION", "prepare_phase": "preparing"}) == {}
    assert making.prepare_view({"status": "COMPLETE"}) == {}
    view = making.prepare_view({"status": "COMPLETE", "skipped_media": [{"id": "a", "reason": "slow"}, {"id": "b", "reason": "violence"}, "junk"]})
    assert view == {"skipped_media": [{"id": "a", "reason": "slow"}, {"id": "b", "reason": "unavailable"}]}


def test_the_prepare_function_is_shared_with_the_video_upload_api_unchanged_for_released_apps(wf, clips):
    mid, _ = add_raw(wf, A, clips["end"])
    code, b = prepare(A, mid, start=1, sound=True)
    assert code == 202 and b["clip"]["status"] == "analysing" and b["clip"]["from_library"] == mid
    assert prepare(A, mid, start=1, sound=True)[0] == 202                      # the same cut again: the same clip, not a second one
    assert prepare(A, "a" * 16)[0] == 404 and prepare(A, mid, start=-1)[0] == 400
    with pytest.raises(vidup_prepare.Failure) as e:
        vidup_prepare.start(A, "a" * 16, 0, False, loc="en", invoke=lambda *a: None, files_there=lambda r: True)
    assert e.value.code == "not_found" and e.value.status == 404
