"""R254 (docs/ONE_FLOW_LIVE_VERIFICATION_2026-11-30.md, part C): the quote returns EVERY plan issue in the plan gate's order, its capacity respects the plan's item cap, the digest service's `estimate` says per
source whether its digest is cached, and the quote's ETA uses that. Deterministic: moto, fixtures, no model, no network, USD 0."""
import json
import time

import pytest

import lv_digest_api as DA
import quote_api
from common import digest_client, pricing, plans
from lv import digest as D, digest_store as DS
from tests.test_lv_digest_api_r247 import DBUCKET, L1, L2, USER, api, call, mark_ready  # noqa: F401  (api is a fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_plans import give_plan, plans_on  # noqa: F401  (fixture)
from tests.test_quote_api import A, key_and_config, launcher, quote, funded  # noqa: F401  (fixtures)


# ------------------------------------------------------------------------------------------------ plans.violations
def test_the_plan_gate_lists_every_limit_in_one_stable_order_and_check_create_raises_the_first(plans_on):  # noqa: F811
    opts = {"target_minutes": 5, "resolution": "2160p", "media": ["p"] * 40, "video_assets": ["v"]}
    got = [e.code for e in plans.violations(dict(opts), "free", plans.config(), default_minutes=3.0)]
    assert got == ["plan_length", "plan_resolution", "plan_photos"]
    with pytest.raises(plans.PlanError) as e:
        plans.check_create(dict(opts), "free", plans.config(), default_minutes=3.0)
    assert e.value.code == "plan_length"
    only_photos = {"target_minutes": 0.5, "media": ["p"] * 40}
    assert [x.code for x in plans.violations(only_photos, "free", plans.config())] == ["plan_photos"]
    ok = {"target_minutes": 0.5, "media": ["p"] * 3}
    assert list(plans.violations(ok, "free", plans.config())) == []
    plans.check_create(ok, "free", plans.config())   # no raise


def test_a_request_that_breaks_two_limits_shows_both_and_a_released_app_reads_the_first(launcher, plans_on):  # noqa: F811
    funded(A, 3)
    st, q = quote(launcher, resolution="2160p", target_minutes=3, declared={"photos": 60})
    assert st == 200 and q["allowed"] is False
    assert [i["code"] for i in q["issues"]] == ["plan_length", "plan_resolution", "plan_photos"]
    assert q["issues"][0]["code"] == "plan_length" and q["issues"][2]["limit"] == {"photos_per_video": 30}
    st, q = quote(launcher, target_minutes=0.5)
    assert q["allowed"] is True and q["issues"] == []
    give_plan(A, "max", now=time.time())
    st, q = quote(launcher, resolution="2160p", target_minutes=12, declared={"photos": 400})
    assert q["issues"] == [] and q["allowed"] is True


# ------------------------------------------------------------------------------------------------ capacity and the plan's item cap
def test_capacity_respects_the_plan_cap_and_never_suggests_a_longer_video_for_it():
    base = pricing.capacity(3.0, 40, [], presets=[0.5, 1, 2, 3, 5], plan_max_minutes=5.0)
    assert base["fits_all"] is True and base["photos_fit"] == 40 and base["plan_cap"] is None and base["limited_by"] is None   # the length alone allows 40 photos
    capped = pricing.capacity(3.0, 40, [], presets=[0.5, 1, 2, 3, 5], plan_max_minutes=5.0, max_items=30)
    assert capped["fits_all"] is False and capped["photos_fit"] == 30 and capped["would_leave_out"] == 10 and capped["plan_cap"] == 30 and capped["limited_by"] == "plan" and capped["suggested_minutes"] is None
    short = pricing.capacity(0.5, 40, [], presets=[0.5, 1, 2, 3, 5], plan_max_minutes=5.0, max_items=30)
    assert short["limited_by"] == "plan" and short["photos_fit"] <= 30 and short["suggested_minutes"] is None
    within = pricing.capacity(0.5, 10, [], presets=[0.5, 1, 2, 3, 5], plan_max_minutes=5.0, max_items=30)
    assert within["plan_cap"] == 30 and within["limited_by"] in (None, "length") and within["fits_all"] == (within["limited_by"] is None)


def test_capacity_counts_clips_and_photos_against_the_cap_together():
    clips = [{"id": f"V{i}", "duration": 5.0, "speech": ""} for i in range(1, 11)]
    c = pricing.capacity(5.0, 25, clips, presets=[1, 2, 3, 5], plan_max_minutes=5.0, max_items=30)
    assert c["limited_by"] == "plan" and c["clips_fit"] + c["photos_fit"] <= 30 and c["would_leave_out"] == 35 - (c["clips_fit"] + c["photos_fit"]) and c["fits_all"] is False
    free = pricing.capacity(5.0, 25, clips, presets=[1, 2, 3, 5], plan_max_minutes=5.0, max_items=60)
    assert free["limited_by"] != "plan" and free["plan_cap"] == 60


def test_the_quote_capacity_carries_the_plan_cap(launcher, plans_on):  # noqa: F811
    funded(A, 3)
    st, q = quote(launcher, target_minutes=0.5, declared={"photos": 40})
    assert st == 200 and q["limits"]["max_total"] == 30
    assert q["capacity"]["plan_cap"] == 30 and q["capacity"]["limited_by"] == "plan" and q["capacity"]["fits_all"] is False and q["capacity"]["photos_fit"] <= 30
    assert q["capacity"]["suggested_minutes"] is None   # a longer video does not lift the plan's item cap
    st, q = quote(launcher, target_minutes=0.5, declared={"photos": 3})
    assert q["capacity"]["limited_by"] in (None, "length")


# ------------------------------------------------------------------------------------------------ the digest service says what is cached
def test_the_estimate_says_per_source_whether_the_digest_is_cached_and_charges_nothing_for_it(api):  # noqa: F811
    r = call("estimate", sources=[{"ref": "plain", "duration_s": 960}, {"ref": "l1", "library_item_id": L1}])
    by = {x["ref"]: x for x in r["results"]}
    assert by["plain"]["cached"] is False and by["l1"]["cached"] is False and by["l1"]["charge_usd"] == by["l1"]["typical_usd"] > 0
    assert api.sent == [] and DS.spent_today(api.t) == 0.0                                       # still no side effect
    did = call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["digest_id"]
    mark_ready(api, did)
    r = call("estimate", sources=[{"ref": "l1", "library_item_id": L1}, {"ref": "l2", "library_item_id": L2}, {"ref": "plain", "duration_s": 960}])
    by = {x["ref"]: x for x in r["results"]}
    assert by["l1"]["cached"] is True and by["l1"]["charge_usd"] == 0.0 and by["l1"]["typical_usd"] > 0
    assert by["l2"]["cached"] is False and by["plain"]["cached"] is False
    assert r["total"]["charge_usd"] == pytest.approx(by["l2"]["charge_usd"] + by["plain"]["charge_usd"], abs=1e-3)
    assert call("start", sources=[{"ref": "a", "library_item_id": L1}])["results"][0]["action"] == "cached"   # and a start really is answered from the cache: the estimate told the truth
    api.t.update_item(Key={"job_id": did}, UpdateExpression="SET expires_at = :e", ExpressionAttributeValues={":e": "2020-01-01T00:00:00Z"})
    assert call("estimate", sources=[{"ref": "l1", "library_item_id": L1}])["results"][0]["cached"] is False   # an expired digest is not cached


def test_the_estimate_is_the_callers_own_and_a_bad_source_never_stops_the_others(api):  # noqa: F811
    r = call("estimate", sources=[{"ref": "mine", "library_item_id": L1}, {"ref": "gone", "library_item_id": "0f" * 8}, {"ref": "hint", "library_item_id": "0f" * 8, "duration_s": 600}, {"ref": "bad"}])
    by = {x["ref"]: x for x in r["results"]}
    assert by["mine"]["cached"] is False and "typical_usd" in by["mine"]
    assert by["gone"]["status"] == "not_found" and by["gone"]["cached"] is False and "typical_usd" not in by["gone"]
    assert by["hint"]["cached"] is False and by["hint"]["moments_cap"] == D.moments_cap(600.0)   # a hint keeps an unresolvable source estimable
    assert by["bad"]["status"] == "invalid" and by["bad"]["cached"] is False
    other = call("estimate", user="99999999-aaaa-4bbb-8ccc-333333333333", sources=[{"ref": "stolen", "library_item_id": L1}])["results"][0]
    assert other["status"] == "not_found" and other["cached"] is False                              # another person's id looks exactly like a missing one


# ------------------------------------------------------------------------------------------------ the quote's ETA uses it
def test_the_eta_reads_each_source_as_cached_or_not_when_the_service_says_so():
    cold = pricing.eta(2.0, source_minutes=[16, 2], digest=True)
    film_cached = pricing.eta(2.0, source_minutes=[16, 2], digest=True, cached_flags=[True, False])
    short_cached = pricing.eta(2.0, source_minutes=[16, 2], digest=True, cached_flags=[False, True])
    both = pricing.eta(2.0, source_minutes=[16, 2], digest=True, cached_flags=[True, True])
    assert film_cached["low"] < cold["low"] and short_cached["low"] == cold["low"] and both["low"] <= film_cached["low"]   # only the cached LONG one shortens the wait (the old reading assumed the shortest were cached)
    assert pricing.eta(2.0, source_minutes=[16, 2], digest=True, cached_flags=[False, False]) == cold
    assert pricing.eta(2.0, source_minutes=[16, 2], digest=True, cached_flags=[True]) == cold   # a flag list of the wrong length is ignored (the old rule)


def test_digest_cached_asks_only_about_library_sources_and_never_raises(monkeypatch):
    monkeypatch.setattr(quote_api.understand_media, "enabled", lambda cfg=None: True)
    monkeypatch.setattr(digest_client, "enabled", lambda: True)
    seen = []

    def fake(user, sources, client=None):
        seen.append(sources)
        return {"ok": True, "results": [{"ref": s["ref"], "cached": s["ref"] == "b" * 16} for s in sources]}
    monkeypatch.setattr(digest_client, "estimate", fake)
    longs = [{"id": "a" * 16, "origin": "library", "source_s": 900.0}, {"id": "c" * 32, "origin": "clip", "source_s": 60.0}, {"id": "b" * 16, "origin": "library", "source_s": 600.0}, {"id": "declared1", "origin": "declared", "source_s": 900.0}]
    assert quote_api.digest_cached("u", longs, {}) == [False, False, True, False]
    assert [s["ref"] for s in seen[0]] == ["a" * 16, "b" * 16] and all(s["library_item_id"] == s["ref"] and s["duration_s"] > 0 for s in seen[0])
    monkeypatch.setattr(digest_client, "estimate", lambda *a, **k: (_ for _ in ()).throw(digest_client.DigestUnavailable("down")))
    assert quote_api.digest_cached("u", longs, {}) is None                                         # the service is down: no flags, the quote still answers
    assert quote_api.digest_cached("u", [longs[1], longs[3]], {}) is None                          # nothing to ask about
    monkeypatch.setattr(digest_client, "enabled", lambda: False)
    assert quote_api.digest_cached("u", longs, {}) is None


def test_the_quote_reports_the_cached_sources_and_a_cached_film_is_quicker(launcher, venv, monkeypatch):  # noqa: F811
    funded(A, 10)
    from tests.test_lv_library_source_r237 import put as put_item
    mid = "ab" * 8
    put_item(A, mid, dur=960, size_b=300_000_000, w=1920, h=1080, vc="h264", aud=True)
    monkeypatch.setattr(quote_api.understand_media, "enabled", lambda cfg=None: True)
    monkeypatch.setattr(digest_client, "enabled", lambda: True)
    flag = {"cached": False}
    monkeypatch.setattr(digest_client, "estimate", lambda user, sources, client=None: {"ok": True, "results": [{"ref": s["ref"], "cached": flag["cached"]} for s in sources]})
    st, cold = quote(launcher, target_minutes=2, library_media=[mid])
    assert st == 200 and cold["attachments"]["sources"] == 1 and cold["attachments"]["cached_sources"] == 0
    flag["cached"] = True
    st, warm = quote(launcher, target_minutes=2, library_media=[mid])
    assert warm["attachments"]["cached_sources"] == 1 and warm["eta_seconds"]["low"] < cold["eta_seconds"]["low"] and warm["credits"] == cold["credits"]   # the ETA is honest, the price does not move


# ------------------------------------------------------------------------------------------------ the unused-uploads rule is tied to the published privacy text
def test_the_unused_uploads_rule_and_the_privacy_policy_say_the_same_number_of_days():
    """The design (ONE_FLOW 3.6) says 7 days for a draft id, but the PUBLISHED privacy policy says "Deleted automatically within 2 days" for uploads that were never used. Raising the S3 rule to 7 would make that
    sentence false, so it stays at 2 until the policy text, the legal notes and the apps' stale-draft time are changed together (R254 reports it; the owner decides). This test fails when only one side moves."""
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parents[2]
    stack = (root / "backend" / "backend_stack.py").read_text()
    days = int(re.search(r'id="expire-orphan-uploads", prefix="uploads/", expiration=Duration\.days\((\d+)\)', stack).group(1))
    policy = (root / "frontend" / "src" / "data" / "legal" / "privacy.ts").read_text()
    # R270 (1c3efc1d, 30 Nov 2026) reworded the row's label in the legal drafts ("Uploads that were never used" -> "Photos and clips you upload that are never used"); the number did not move.
    # The legal text is not touched here: only the sentence this test looks for. The Spanish page must say the same number.
    said = int(re.search(r"Photos and clips you upload that are never used\", \"Deleted automatically within (\d+) days\"", policy).group(1))
    policy_es = (root / "frontend" / "src" / "data" / "legal" / "privacy.es.ts").read_text()
    said_es = int(re.search(r"Fotos y clips que subes y nunca se usan\", \"Se eliminan automáticamente en un plazo de (\d+) días\"", policy_es).group(1))
    assert days == said == said_es == 2


# ------------------------------------------------------------------------------------------------ a short clip carries when it was filmed (found by the live check, case 1)
def test_a_believable_capture_time_is_kept_and_anything_else_is_dropped():
    from common import vidup as V
    now = 1_780_000_000.0   # 2026
    assert V.norm_taken("2026-04-11T09:10:00Z", now) == "2026-04-11T09:10:00" and V.norm_taken("2026-04-11 09:10", now) == "2026-04-11T09:10:00" and V.norm_taken("2026-04-11", now) == "2026-04-11T00:00:00"
    assert V.norm_taken("2026-04-11T09:10:00.000000Z", now) == "2026-04-11T09:10:00"
    for bad in (None, "", "yesterday", "1904-01-01T00:00:00Z", "1970-01-01T00:00:00Z", "2031-01-01T00:00:00", "2026-13-40T00:00:00", 12345, {"x": 1}):
        assert V.norm_taken(bad, now) == "", bad


def test_the_planner_asset_of_a_clip_has_the_time_from_the_slot_else_from_the_container_else_none():
    from common import vidup as V
    base = {"w": 1280, "h": 720, "duration": 10.0, "audio_used": False, "asset_key": "k", "summary": "a lake", "lines": ["a"]}
    a = V.assets_for_plan([{**base, "clip_id": "c1", "taken": "2026-04-11T09:10:00", "created_tag": "2026-04-12T10:00:00"}, {**base, "clip_id": "c2", "created_tag": "2026-04-12T10:00:00"}, {**base, "clip_id": "c3"}, {**base, "clip_id": "c4", "taken": "garbage"}])
    assert [x.get("taken") for x in a] == ["2026-04-11T09:10:00", "2026-04-12T10:00:00", None, None] and "taken" not in a[2]   # the app's value wins; no time: the key is absent, nothing else changes


def test_the_story_catalogue_says_when_a_short_clip_was_taken_like_a_photo_and_places_it_by_that_time():
    from engine import curate
    clips = [{"id": "V1", "duration": 10.0, "summary": "A plane lifts off", "speech": "", "taken": "2026-04-11T09:10:00"}, {"id": "V2", "duration": 8.0, "summary": "Fish in a tank", "speech": ""}]
    text = curate.clip_catalogue_text(clips)
    assert "V1: A plane lifts off; 10 s clip, taken Sat 11 Apr 09:10" in text and "V2: Fish in a tank; 8 s clip" in text and "V2: Fish in a tank; 8 s clip, taken" not in text
    assert curate.clip_stamp(clips[0]) == "2026-04-11T09:10:00" and curate.clip_stamp(clips[1]) == ""
    moment = {"id": "V3", "duration": 8.0, "moment": {"src": 1, "taken": "2026-04-12T08:00:00"}}
    assert curate.clip_stamp(moment) == "2026-04-12T08:00:00"                                      # a long video's moment keeps its own stamp

