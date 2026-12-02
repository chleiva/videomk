"""R397 (owner, 2 Dec 2026, production): a daily USD allowance for the paid reading of uploaded videos PER ACCOUNT (Pro 2, Max 5, Free 0.5 chosen by the lead), on top of the global ceiling.
Deterministic: moto, no model, no network, USD 0. Reached = DEFERRED (typed `upload_daily_limit`, 429 with the reset time), never failed; staff exempt; 0 = no cap; plan = the CURRENT plan."""
import json
import shutil
import threading
import time

import pytest

import prepare_media as PM
from common import i18n, making, plans, vidup as V
from tests.test_plans import OPEN, OTHER, USER, give_plan, plans_on  # noqa: F401  (fixtures)

W = V.WORST_CASE_USD


def ALL_PLANS(usd):
    return {f"vidup_user_daily_usd_{p}": usd for p in ("free", "pro", "max")}


def knob(**kw):
    plans.set_config({**OPEN, **kw})


def rights(plan="free"):
    return plans.rights(plan, plans.config())


def reserve(user=USER, usd=W, plan="free"):
    return V.reserve_budget(plan, rights(plan), plans.config(), usd, user=user)


def refused(user=USER, usd=W):
    with pytest.raises(V.Refused) as e:
        reserve(user, usd)
    return e.value.error


# ---------------------------------------------------------------- the knobs
def test_the_knobs_exist_with_the_owner_numbers_and_the_same_validation_as_the_global_one():
    k = plans.config()
    assert (k["vidup_user_daily_usd_pro"], k["vidup_user_daily_usd_max"], k["vidup_user_daily_usd_free"], k["vidup_global_daily_usd"]) == (2.0, 5.0, 0.5, 5.0)   # global default NOT changed
    for name in ("vidup_user_daily_usd_free", "vidup_user_daily_usd_pro", "vidup_user_daily_usd_max"):
        assert plans.KNOBS[name][1:] == plans.KNOBS["vidup_global_daily_usd"][1:] and plans._coerce(name, "1.5") == 1.5 and plans._coerce(name, 0) == 0.0
        for bad in (-1, "x", 1e9):
            with pytest.raises(ValueError):
                plans._coerce(name, bad)
    plans.set_config({"vidup_user_daily_usd_pro": "oops"})
    assert plans.config()["vidup_user_daily_usd_pro"] == 2.0   # a bad stored value is the default, as for every knob


# ---------------------------------------------------------------- caps per plan
@pytest.mark.parametrize("plan,cap", [("free", 0.5), ("pro", 2.0), ("max", 5.0)])
def test_each_plan_has_its_own_cap_and_the_next_reservation_over_it_is_deferred(plans_on, plan, cap):   # noqa: F811
    knob(vidup_global_daily_usd=1000)
    if plan != "free":
        give_plan(USER, plan)
    assert V.user_cap_usd(USER) == (plan, cap)
    n = int(cap / 0.1)
    for _ in range(n):
        reserve(usd=0.1, plan=plan)
    err = refused(usd=0.1)
    assert err.code == "upload_daily_limit" and err.status == 429 and V.user_spent_today(USER) == pytest.approx(cap)
    assert V.spent_today() == pytest.approx(cap)   # the refused one left nothing on either counter


def test_a_lapsed_paid_plan_is_free(plans_on):   # noqa: F811
    knob(vidup_global_daily_usd=1000)
    give_plan(USER, "max", until=int(time.time()) + 3600)
    assert V.user_cap_usd(USER)[0] == "max"
    give_plan(USER, "max", until=int(time.time()) - 86400 * 20, now=time.time() - 86400 * 40)   # a period that ended 20 days ago (past any grace)
    from common import entitlements
    assert entitlements.effective(USER)["plan"] == "free" and V.user_cap_usd(USER) == ("free", 0.5)


def test_caps_are_per_account_not_shared(plans_on):   # noqa: F811
    knob(vidup_global_daily_usd=1000, vidup_user_daily_usd_free=0.03)
    reserve(USER)
    assert refused(USER).code == "upload_daily_limit"
    reserve(OTHER)   # another account still has its own allowance


def test_zero_means_no_cap_for_that_plan(plans_on):   # noqa: F811
    knob(vidup_global_daily_usd=1000, vidup_user_daily_usd_free=0)
    assert V.user_cap_usd(USER) is None
    for _ in range(40):
        reserve(usd=0.1)
    assert V.user_spent_today(USER) == pytest.approx(4.0)   # counted (settle stays symmetric), never refused


def test_staff_and_unlimited_accounts_are_exempt_from_the_account_cap_but_not_the_global_one(plans_on):   # noqa: F811
    from common import wallet
    knob(vidup_user_daily_usd_free=0.03, vidup_global_daily_usd=0.07)
    import os
    import boto3
    boto3.resource("dynamodb", region_name="us-west-2").Table(os.environ["FLAGS_TABLE"]).put_item(Item={"user_id": OTHER, "unlimited": True})
    assert wallet.is_unlimited(OTHER) and V.user_cap_usd(OTHER) is None
    reserve(OTHER)
    reserve(OTHER)   # 0.06: over the cap a free account has, fine for staff
    with pytest.raises(V.Refused) as e:   # the day's global ceiling (0.07) still applies on top
        reserve(OTHER)
    assert e.value.error.code == "video_upload_paused" and e.value.error.status == 503


# ---------------------------------------------------------------- reset, settle, release, global
def test_the_counter_belongs_to_a_utc_day_and_starts_again_at_midnight(plans_on, monkeypatch):   # noqa: F811
    knob(vidup_global_daily_usd=1000, vidup_user_daily_usd_free=0.03)
    t0 = 1_800_000_000 - 1_800_000_000 % 86400 + 86400 - 5   # 5 s before a UTC midnight
    clock = {"t": t0}
    monkeypatch.setattr(time, "time", lambda: clock["t"])
    monkeypatch.setattr(V, "today", lambda: time.strftime("%Y-%m-%d", time.gmtime(clock["t"])))
    reserve()
    assert refused().limit["resets_at"] == time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime(t0 + 5)) and 0 < refused().limit["resets_in_s"] <= 5
    clock["t"] = t0 + 6   # after 00:00 UTC
    reserve()
    assert V.user_spent_today(USER) == pytest.approx(0.03)
    k = V._table().get_item(Key={"user_id": f"vidup:{USER}", "day": f"usd:{V.today()}"})["Item"]
    assert int(k["ttl"]) > t0 and int(k["ttl"]) - t0 <= V.TTL_COUNTER_S + 10   # a TTL on every counter


def test_settle_gives_back_the_unused_part_and_release_the_whole_reserve_on_both_counters(plans_on):   # noqa: F811
    knob(vidup_global_daily_usd=1000, vidup_user_daily_usd_free=0.07)
    d = reserve()
    reserve()
    assert refused().code == "upload_daily_limit"
    V.settle_budget(d, W, 0.01, user=USER)   # the real cost was a third of the worst case
    assert V.user_spent_today(USER) == pytest.approx(0.04) and V.spent_today() == pytest.approx(0.04)
    reserve()                                  # room again (0.07 of 0.07)
    assert refused().code == "upload_daily_limit"
    V.release_budget(d, W, user=USER)
    assert V.user_spent_today(USER) == pytest.approx(0.04) and V.spent_today() == pytest.approx(0.04)


def test_the_global_ceiling_still_applies_and_its_refusal_gives_the_accounts_share_back(plans_on):   # noqa: F811
    knob(vidup_global_daily_usd=0.04)
    reserve()
    with pytest.raises(V.Refused) as e:
        reserve(OTHER)
    assert e.value.error.code == "video_upload_paused" and V.user_spent_today(OTHER) == 0 and V.spent_today() == pytest.approx(W)


def test_concurrent_reservations_never_pass_the_cap(plans_on):   # noqa: F811
    knob(vidup_global_daily_usd=1000, vidup_user_daily_usd_free=0.5)
    ok, no, lock = [], [], threading.Lock()

    def one():
        try:
            reserve(usd=0.05)
            with lock:
                ok.append(1)
        except V.Refused:
            with lock:
                no.append(1)
    ts = [threading.Thread(target=one) for _ in range(30)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(ok) == 10 and len(no) == 20 and V.user_spent_today(USER) == pytest.approx(0.5) and V.spent_today() == pytest.approx(0.5)


# ---------------------------------------------------------------- the wire
def test_the_refusal_is_typed_in_plain_words_in_english_and_spanish_and_carries_the_reset(plans_on):   # noqa: F811
    knob(vidup_global_daily_usd=1000, vidup_user_daily_usd_free=0.03)
    reserve()
    err = refused()
    en, es = err.body("en"), err.body("es")
    assert en["code"] == "upload_daily_limit" and "00:00 UTC" in en["message"] and "00:00 UTC" in es["message"] and en["message"] != es["message"]
    assert en["limit"]["cap_usd"] == 0.03 and en["limit"]["resets_at"].endswith("T00:00:00Z") and en["feature"] == "video_upload"
    assert i18n.t("vidup.daily_limit", "es") != i18n.t("vidup.daily_limit", "en") and "{" not in i18n.t("vidup.daily_limit.create", "es", n=2)


def test_capabilities_carry_the_allowance_and_it_is_null_without_a_cap(plans_on, monkeypatch):   # noqa: F811
    knob(vidup_global_daily_usd=1000)
    give_plan(USER, "pro")
    reserve(usd=0.5, plan="pro")
    a = V.allowance(USER)
    assert a["cap_usd"] == 2.0 and a["used_usd"] == 0.5 and a["resets_at"].endswith("T00:00:00Z")
    knob(vidup_global_daily_usd=1000, vidup_user_daily_usd_pro=0)
    assert V.allowance(USER) is None


def test_the_create_card_says_how_many_videos_wait_for_tomorrow_and_keeps_the_released_reason():
    item = {"skipped_media": [{"id": "a", "reason": "limit", "deferred": "upload_daily_limit"}, {"id": "b", "reason": "limit", "deferred": "upload_daily_limit"}, {"id": "c", "reason": "gone"}]}
    out = making.prepare_view(item, "en")
    assert [s["reason"] for s in out["skipped_media"]] == ["limit", "limit", "gone"]   # released apps read the same words as before
    assert out["upload_limit"]["code"] == "upload_daily_limit" and out["upload_limit"]["deferred"] == 2 and "2 videos" in out["upload_limit"]["message"] and out["upload_limit"]["resets_at"].endswith("T00:00:00Z")
    assert making.prepare_view(item, "es")["upload_limit"]["message"] != out["upload_limit"]["message"] and "upload_limit" not in making.prepare_view({"skipped_media": [{"id": "c", "reason": "limit"}]}, "en")


# ---------------------------------------------------------------- the real paths (ffmpeg, as the neighbouring suites)
pytestmark_real = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytestmark_real
def test_an_eager_add_over_the_accounts_cap_is_stored_like_a_lazy_one_and_does_not_fail(world, clips):   # noqa: F811
    from tests.test_media_videos_raw import A, lcall, row
    knob(**ALL_PLANS(0.005))   # (whatever plan the account has) below one reserve of the add (0.01)
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(clips["end"]), "content_type": "video/mp4"})
    world.s3.put_object(Bucket="media-bucket", Key=b["upload"]["fields"]["key"], Body=clips["end"])
    code, r = lcall(A, "POST", "/items/{item_id}", {}, item_id=b["id"])
    assert code == 202 and r["deferred"] == "upload_daily_limit" and r["limit"]["resets_at"].endswith("T00:00:00Z") and "00:00 UTC" in r["message"]
    assert row(A, b["id"])["st"] == "processing" and row(A, b["id"])["ma"] == "lazy" and V.spent_today() == 0 and V.user_spent_today(A) == 0


@pytestmark_real
def test_a_create_that_reads_videos_over_the_accounts_cap_defers_the_rest_and_the_video_is_made(wf, many):   # noqa: F811
    from tests.test_lazy_read_at_create_r285 import add_all
    from tests.test_lazy_media_analysis_r285 import knob as lknob
    from tests.test_media_videos_raw import run_clip
    from tests.test_prepare_after_create import _row, _state, step, video_row
    lknob(media_analysis_mode="lazy", **ALL_PLANS(0.05))   # room for one reservation of 0.03, not two (the global ceiling is untouched)
    vids = add_all(wf, many, 3)
    _row(wf, "vid-cap")
    s1 = step("start", _state("vid-cap", [{"id": v, "start": 0.0, "sound": False} for v in vids], media=["photo1"]))
    assert [e["s"] for e in s1["prepare"]["entries"]] == ["wait", "skip", "skip"] and {e.get("deferred") for e in s1["prepare"]["entries"][1:]} == {"upload_daily_limit"}
    run_clip(s1["prepare"]["entries"][0]["clip"])
    done = step("check", s1)
    assert done["prepare_done"] is True and [c["id"] for c in done["video_assets"]] == ["V1"]   # never a failed video
    sk = video_row(wf, "vid-cap")["skipped_media"]
    assert sk == [{"id": vids[1], "reason": "limit", "deferred": "upload_daily_limit"}, {"id": vids[2], "reason": "limit", "deferred": "upload_daily_limit"}]
    assert making.prepare_view(video_row(wf, "vid-cap"), "en")["upload_limit"]["deferred"] == 2


@pytestmark_real
def test_the_clip_api_defers_with_a_typed_429_keeps_the_file_and_the_clip_pending_and_settles_both_counters(env, clip_bytes):   # noqa: F811
    from tests.test_video_upload import BUCKET, call, rec, upload
    knob(**ALL_PLANS(0.05))
    first = upload(env, clip_bytes["silent"])                                  # reserve 0.03 of 0.05, analysed, settled to the real cost (a fraction of a cent)
    assert V.user_spent_today(USER) == pytest.approx(V.spent_today()) and V.user_spent_today(USER) < 0.01 and rec(first)["status"] == V.READY
    second = upload(env, clip_bytes["silent"], run=False)                       # 0.03 more: fits (0.04 of 0.05)
    code, b = call("POST", body={"size_bytes": 5000, "content_type": "video/mp4", "use_audio": False})
    cid3 = b["id"]
    env["s3"].put_object(Bucket=BUCKET, Key=V.in_key(USER, cid3), Body=b"x" * 5000)
    code, b = call("POST", cid=cid3, analyse=True)                              # 0.07 > 0.05
    assert code == 429 and b["code"] == "upload_daily_limit" and b["limit"]["resets_at"].endswith("T00:00:00Z") and "00:00 UTC" in b["message"]
    assert rec(cid3)["status"] == V.PENDING and env["s3"].head_object(Bucket=BUCKET, Key=V.in_key(USER, cid3))["ContentLength"] == 5000   # deferred: stored, not failed, nothing lost
    assert len(env["lam"].calls) == 2 and rec(second)["status"] == V.ANALYSING


try:   # fixtures of the neighbouring suites (module level import so pytest finds them here)
    from tests.test_media_videos_raw import clips, world  # noqa: F401
    from tests.test_lazy_media_analysis_r285 import models  # noqa: F401
    from tests.test_lazy_read_at_create_r285 import many  # noqa: F401
    from tests.test_media_videos import venv  # noqa: F401
    from tests.test_hardening import launcher  # noqa: F401
    from tests.test_prepare_after_create import wf  # noqa: F401
    from tests.test_video_upload import clip_bytes, env  # noqa: F401
except Exception:   # noqa: BLE001
    pass
