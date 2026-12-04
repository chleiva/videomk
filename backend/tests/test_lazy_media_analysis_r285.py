"""R285 lazy media analysis (docs/LAZY_MEDIA_ANALYSIS_2026-11-30.md): under the knob `media_analysis_mode` = lazy a video added to My media is NOT read by any model; its verdict is given once, at first use.
Real ffmpeg on generated clips, moto, a fake for EVERY model (the `world` fixture of test_media_videos_raw counts each call). No network, no spend."""
import json
import shutil

import pytest

import vidup_analyse as W
from common import library as lib
from common import media_state as MS
from common import plans, vidup as V
from tests.test_media_library import A, B, call  # noqa: F401
from tests.test_media_videos import venv  # noqa: F401
from tests.test_media_videos_raw import add_raw, clip_status, clips, lcall, prepare, row, run_clip, sha_of, vstatus, world  # noqa: F401
from tests.test_plans import give_plan, plans_on  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")

UNSAFE = (False, "policy:graphic_gore", {"policy": "graphic_gore", "sure": True}, 0.0007)
UNSURE = (False, "policy:unsure", {"policy": "none", "sure": False}, 0.0004)
BROKEN = (False, "policy:check failed (ReadTimeout)", {}, 0.0)


def knob(**kw):
    plans.set_config({k: v for k, v in {**plans.config(), **kw}.items() if v is not None})


@pytest.fixture
def lazy(world):   # noqa: F811
    knob(media_analysis_mode="lazy")
    return world


def models(world):
    m = world.m
    return {"vision": m.vision, "mod": m.mod_img, "stt": m.stt, "describe": m.describe, "embed": m.embed}


# ======================================================================== the knob
def test_the_knob_defaults_to_eager_and_only_takes_eager_or_lazy():
    assert plans.KNOBS["media_analysis_mode"][0] == "eager" and plans.KNOBS["media_safety_version"][0] == 1
    assert plans._coerce("media_analysis_mode", "lazy") == "lazy" and plans._coerce("media_analysis_mode", "eager") == "eager"
    with pytest.raises(ValueError):
        plans._coerce("media_analysis_mode", "later")
    assert MS.mode({}) == "eager" and MS.mode({"media_analysis_mode": "lazy"}) == "lazy" and MS.mode({"media_analysis_mode": "junk"}) == "eager"
    assert MS.safety_version({}) == 1 and MS.safety_version({"media_safety_version": 3}) == 3


# ======================================================================== tier 1: the add
def test_a_lazy_add_calls_no_model_but_the_one_embedding_and_reserves_nothing(lazy, clips):
    mid, _ = add_raw(lazy, A, clips["end"])
    assert models(lazy) == {"vision": 0, "mod": 0, "stt": 0, "describe": 0, "embed": 1}            # tier 1: the poster's embedding is the only model call
    r = row(A, mid)
    assert r["st"] == "ready" and r["analysis"] == {"v": 0} and "safety" not in r and r["ma"] == "lazy" and "bday" not in r and "bres" not in r
    assert vstatus(A, mid)["status"] == "ready" and vstatus(A, mid)["item"]["duration"] == 6.0 and vstatus(A, mid)["item"]["has_audio"]
    assert V.spent_today() == 0                                                                    # nothing reserved, nothing settled: the day's analysis budget never sees an add
    assert 0.0005 <= float(r["c_up"]) < 0.0007                                                       # tier 1 = the embedding (0.0005, the fixed estimate) + a little compute: no verdict in it
    assert lazy.s3.head_object(Bucket="media-bucket", Key=f"v/{A}/{mid}/poster.jpg")["ContentLength"] > 500
    assert MS.safety_state(r, 1) == MS.UNREAD and MS.needs_read(r, 1)


def test_a_lazy_add_cannot_be_paused_by_the_days_budget(lazy, clips):
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(clips["end"]), "content_type": "video/mp4"})
    lazy.s3.put_object(Bucket="media-bucket", Key=b["upload"]["fields"]["key"], Body=clips["end"])
    knob(vidup_global_daily_usd=0.005)
    V._add_global(V.today(), 6000, None)                                                           # the day already spent more than the ceiling
    code, r = lcall(A, "POST", "/items/{item_id}", {}, item_id=b["id"])
    assert code == 202 and r["status"] == "processing" and row(A, b["id"])["st"] == "processing" and V.spent_today() == pytest.approx(0.006)
    W.handler(lazy.lam.calls[-1])
    assert row(A, b["id"])["st"] == "ready" and V.spent_today() == pytest.approx(0.006)            # still untouched by the add


def test_eager_is_what_it_was_the_add_reads_reserves_and_writes_no_new_field(world, clips):
    mid, _ = add_raw(world, A, clips["end"])                                                       # knob absent = eager
    assert models(world) == {"vision": 1, "mod": 1, "stt": 0, "describe": 0, "embed": 1}
    r = row(A, mid)
    assert "analysis" not in r and "safety" not in r and "ma" not in r and "read_lock" not in r      # byte for byte the item it always was
    assert float(r["c_up"]) >= 0.0012                                                                # embedding + the verdict (the fake's 0.0007): what tier 1 no longer pays
    assert MS.safety_state(r, 1) == MS.VERIFIED and not MS.known_out(r, 1)                           # ... which counts as checked at add, under version 1
    assert MS.safety_state(r, 2) == MS.UNREAD


def test_a_known_bad_file_is_still_refused_at_a_lazy_add_for_free(lazy, clips):
    V.mark_bad_hash(sha_of(clips["end"]), "rejected", "policy:graphic_gore", True)
    mid, _ = add_raw(lazy, A, clips["end"])
    assert row(A, mid)["st"] == "rejected" and models(lazy)["vision"] == 0 and models(lazy)["embed"] == 0


# ======================================================================== tier 2: first use reads once
def test_first_use_reads_the_whole_video_once_and_records_the_verdict_and_the_analysis(lazy, clips):
    mid, _ = add_raw(lazy, A, clips["end"])
    code, b = prepare(A, mid, start=0, sound=False)
    assert code == 202
    assert models(lazy)["vision"] == 0                                                              # preparing is cheap: nothing is read until the worker runs
    cid = b["clip"]["id"]
    assert run_clip(cid) == {"status": "ready"}
    assert models(lazy)["vision"] == 2 and models(lazy)["mod"] == 2                                 # the whole video's verdict (once) + the cut's own
    r = row(A, mid)
    assert r["safety"]["verdict"] == "verified" and r["safety"]["v"] == 1 and r["safety"]["at"] and "why" not in r["safety"]
    assert r["analysis"]["v"] == 1 and float(r["analysis"]["cost"]) > 0 and not MS.needs_read(r, 1) and "read_lock" not in r
    rec = V.get_record(A, cid)
    assert float(rec["cost_parts"]["vision_source"]) == pytest.approx(0.0007)                       # what the first use cost is on the clip, so on the video that charged for it


def test_second_use_of_the_same_video_reads_no_whole_video_again_not_even_for_another_cut(lazy, clips):
    mid, _ = add_raw(lazy, A, clips["end"])
    run_clip(prepare(A, mid, start=0)[1]["clip"]["id"])
    before = models(lazy)
    code, again = prepare(A, mid, start=0)                                                          # the same cut: cached clip
    assert code == 200 and models(lazy) == before
    cid2 = prepare(A, mid, start=1)[1]["clip"]["id"]                                                # another cut: the clip path runs, the whole-video verdict does not
    assert run_clip(cid2) == {"status": "ready"}
    after = models(lazy)
    assert after["vision"] == before["vision"] + 1 and after["mod"] == before["mod"] + 1           # the cut's own only
    assert row(A, mid)["safety"]["v"] == 1


def test_an_item_that_is_never_used_is_never_read(lazy, clips):
    used, _ = add_raw(lazy, A, clips["end"])
    unused, _ = add_raw(lazy, A, clips["other"])
    run_clip(prepare(A, used)[1]["clip"]["id"])
    assert "safety" not in row(A, unused) and row(A, unused)["analysis"] == {"v": 0}


# ======================================================================== refused and unsure items are left out and stay out
def test_a_refused_item_is_rejected_marked_struck_and_costs_nothing_the_next_time(lazy, clips):
    mid, _ = add_raw(lazy, A, clips["end"])
    lazy.m.verdict = UNSAFE
    cid = prepare(A, mid)[1]["clip"]["id"]
    assert run_clip(cid) == {"status": "rejected"}
    r = row(A, mid)
    assert r["st"] == "ready" and r["safety"]["verdict"] == "refused" and r["safety"]["why"] == "policy:graphic_gore" and "analysis" in r and r["analysis"]["v"] == 0   # kept in the library, silently unusable (decision D2)
    assert V.is_bad_hash(sha_of(clips["end"])) and lazy.m.strikes == [(A, cid)]
    # No description of refused content is asked for, paid for or stored. R308 item 8 (0d83e11f, 1 Dec 2026) writes the knob `describe_schema: true` on every clip record when
    # the analysis is started (the worker cannot read the knob): a boolean switch, the one place where the word may appear. No description field, no description cost.
    rec = V.get_record(A, cid)
    assert rec["status"] == "rejected" and rec.pop("describe_schema") is True and "describe" not in json.dumps(rec, default=str)
    assert not {"lines", "summary", "described", "transcript"} & set(rec) and set(rec["cost_parts"]) == {"vision_source", "compute"}
    calls, seen, spent = len(lazy.lam.calls), models(lazy), V.spent_today()
    code, b = prepare(A, mid, start=2)                                                              # a later video: refused before anything is reserved
    assert code == 400 and b["code"] == "rejected" and len(lazy.lam.calls) == calls and models(lazy) == seen
    assert V.spent_today() == spent and "check" not in json.dumps(b).lower().replace("check_failed", "")


def test_an_unsure_item_is_left_out_without_a_strike_and_stays_out_until_the_policy_version_rises(lazy, clips):
    mid, _ = add_raw(lazy, A, clips["end"])
    lazy.m.verdict = UNSURE
    assert run_clip(prepare(A, mid)[1]["clip"]["id"]) == {"status": "rejected"}
    r = row(A, mid)
    assert r["safety"]["verdict"] == "unsure" and lazy.m.strikes == [] and not V.is_bad_hash(sha_of(clips["end"]))
    seen = models(lazy)
    assert prepare(A, mid, start=1)[0] == 400 and models(lazy) == seen                              # stays out
    knob(media_safety_version=2)                                                                    # the policy changed: a new look at its next use
    lazy.m.verdict = (True, "", {"policy": "none", "sure": True}, 0.0004)
    code, b = prepare(A, mid, start=1)
    assert code == 202
    assert run_clip(b["clip"]["id"]) == {"status": "ready"} and row(A, mid)["safety"]["v"] == 2 and row(A, mid)["safety"]["verdict"] == "verified"


def test_a_moderation_flag_of_the_provider_refuses_with_a_confirmed_mark(lazy, clips):
    mid, _ = add_raw(lazy, A, clips["end"])
    lazy.m.mod, lazy.m.mod_flagged = "moderation:violence/graphic", True
    assert run_clip(prepare(A, mid)[1]["clip"]["id"]) == {"status": "rejected"}
    assert row(A, mid)["safety"]["verdict"] == "refused" and V.bad_hash_mark(sha_of(clips["end"]))["confirmed"] is True and lazy.m.vision == 0   # the free provider flag stops it before the paid reviewer


def test_a_failed_reading_is_not_a_verdict_it_fails_the_clip_and_the_next_use_tries_again(lazy, clips):
    mid, _ = add_raw(lazy, A, clips["end"])
    lazy.m.verdict = BROKEN
    cid = prepare(A, mid)[1]["clip"]["id"]
    assert run_clip(cid) == {"status": "failed"}
    r = row(A, mid)
    assert "safety" not in r and "read_lock" not in r and lazy.m.strikes == [] and not V.is_bad_hash(sha_of(clips["end"]))
    lazy.m.verdict = (True, "", {"policy": "none", "sure": True}, 0.0004)
    code, b = prepare(A, mid)                                                                       # the failed clip is forgotten: a new try
    assert code == 202 and run_clip(b["clip"]["id"]) == {"status": "ready"} and row(A, mid)["safety"]["verdict"] == "verified"


# ======================================================================== policy version, twins, mixed modes
def test_raising_the_policy_version_reads_again_at_the_next_use_only(lazy, clips):
    used, _ = add_raw(lazy, A, clips["end"])
    idle, _ = add_raw(lazy, A, clips["other"])
    run_clip(prepare(A, used)[1]["clip"]["id"])
    run_clip(prepare(A, idle)[1]["clip"]["id"])
    seen = models(lazy)
    knob(media_safety_version=2)
    assert models(lazy) == seen and row(A, used)["safety"]["v"] == 1                                # nothing happens by itself
    code, b = prepare(A, used)                                                                      # the same cut, cached under version 1: not reused
    assert code == 202 and run_clip(b["clip"]["id"]) == {"status": "ready"}
    assert models(lazy)["vision"] == seen["vision"] + 2 and row(A, used)["safety"]["v"] == 2 and row(A, idle)["safety"]["v"] == 1   # only the used one was read again


def test_the_same_file_under_another_id_reuses_the_verdict_through_the_hash_pointer(lazy, clips):
    data = clips["end"]
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": sha_of(data), "transient": True})
    t = b["id"]
    lazy.s3.put_object(Bucket="media-bucket", Key=b["upload"]["fields"]["key"], Body=data)
    lcall(A, "POST", "/items/{item_id}", {}, item_id=t)
    W.handler(lazy.lam.calls[-1])
    kept, _ = add_raw(lazy, A, data)                                                                # the person now keeps it: a second row with the same hash
    assert kept != t and row(A, kept)["hash"] == row(A, t)["hash"]
    assert lib.table().get_item(Key={"user_id": A, "sk": f"h#{sha_of(data)}"})["Item"]["mid"] == t
    MS.record_safety(A, t, MS.VERIFIED, 1)                                                          # the twin was read by an earlier use
    before = models(lazy)
    code, b = prepare(A, kept)
    assert code == 202 and run_clip(b["clip"]["id"]) == {"status": "ready"}
    after = models(lazy)
    assert after["vision"] == before["vision"] + 1                                                  # the cut's own only: the twin's verdict was copied
    assert row(A, kept)["safety"]["verdict"] == "verified"


def test_a_refused_twin_refuses_its_copy_without_a_reading(lazy, clips):
    data = clips["end"]
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": sha_of(data), "transient": True})
    t = b["id"]
    lazy.s3.put_object(Bucket="media-bucket", Key=b["upload"]["fields"]["key"], Body=data)
    lcall(A, "POST", "/items/{item_id}", {}, item_id=t)
    W.handler(lazy.lam.calls[-1])
    kept, _ = add_raw(lazy, A, data)
    MS.record_safety(A, t, MS.REFUSED, 1, "policy:graphic_gore")
    before = models(lazy)
    assert run_clip(prepare(A, kept)[1]["clip"]["id"]) == {"status": "rejected"} and models(lazy) == before and row(A, kept)["safety"]["verdict"] == "refused"


def test_an_eager_item_used_under_lazy_is_already_current_and_a_lazy_item_used_under_eager_is_read_on_demand(world, clips):
    mid_e, _ = add_raw(world, A, clips["end"])                                                      # added under eager
    knob(media_analysis_mode="lazy")
    mid_l, _ = add_raw(world, A, clips["other"])                                                    # added under lazy
    seen = models(world)
    assert run_clip(prepare(A, mid_e)[1]["clip"]["id"]) == {"status": "ready"}
    assert models(world)["vision"] == seen["vision"] + 1 and "safety" not in row(A, mid_e)         # the cut's own; no second whole-video verdict; the item is left exactly as it was
    knob(media_analysis_mode="eager")
    seen = models(world)
    assert run_clip(prepare(A, mid_l)[1]["clip"]["id"]) == {"status": "ready"}                       # the knob is eager now: the lazy item is read on demand all the same
    assert models(world)["vision"] == seen["vision"] + 2 and row(A, mid_l)["safety"]["verdict"] == "verified" and row(A, mid_l)["analysis"]["v"] == 1


def test_two_readers_of_one_item_read_it_once(lazy, clips, monkeypatch):
    mid, _ = add_raw(lazy, A, clips["end"])
    assert MS.claim_read(A, mid, now=1000) is True and MS.claim_read(A, mid, now=1001) is False      # one reader holds it
    assert MS.claim_read(A, mid, now=1000 + MS.LOCK_STALE_S + 5) is True                             # a lost reader's lock goes stale
    MS.release_read(A, mid)
    # the second worker finds the verdict the first one recorded while it waited
    assert MS.claim_read(A, mid) is True                                                           # now (real time): held by the first worker
    sleeps = []
    monkeypatch.setattr(W.time, "sleep", lambda s: (sleeps.append(s), MS.record_safety(A, mid, MS.VERIFIED, 1))[0])
    seen = models(lazy)
    assert W._verify_source(A, mid, row(A, mid), {"safety_v": 1}, {}) is False and sleeps and models(lazy) == seen
