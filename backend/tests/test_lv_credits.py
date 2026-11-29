"""Long-video slice 3: the main stack's side of the credits (common/lv_credits.py, three internal operations of the launcher) on moto's wallet, and the launcher's routing. Charged up front per video (1 credit per started
5 minutes), refunded ONCE per (job, video) and never above what was charged, the plan limits checked before anything is charged, and an HTTP request can never reach these operations."""
import json

import pytest

from common import lv_credits, wallet
import sf_launcher

T0 = 1_800_000_000.0


def buckets(user):
    return {b["kind"]: b["remaining"] for b in wallet.balance(user)["buckets"]}


def reserve(user="u", job="j1", minutes=(12, 3), **kw):
    return lv_credits.handle({"op": "lv_reserve", "user_id": user, "job_id": job, "videos": [{"video_id": f"v{i + 1}", "minutes": m} for i, m in enumerate(minutes)], **kw})


def test_reserve_charges_each_video_by_its_own_length_and_a_settle_gives_back_once(aws):
    wallet.grant_paid("u", 30, "ref1")
    before = wallet.balance("u")["balance"]
    r = reserve()
    assert r["ok"] and r["per_video"] == {"v1": 3, "v2": 1} and r["credits"] == 4 and r["plan"] == "pro"      # 12 min -> 3 credits, 3 min -> 1 credit
    assert wallet.balance("u")["balance"] == before - 4
    s = lv_credits.handle({"op": "lv_settle", "user_id": "u", "job_id": "j1", "video_id": "v1", "credits": 3, "reason": "failed"})
    assert s == {"ok": True, "refunded": 3} and wallet.balance("u")["balance"] == before - 1
    s2 = lv_credits.handle({"op": "lv_settle", "user_id": "u", "job_id": "j1", "video_id": "v1", "credits": 3, "reason": "failed"})
    assert s2["refunded"] == 0 and s2.get("already") and wallet.balance("u")["balance"] == before - 1       # once
    big = lv_credits.handle({"op": "lv_settle", "user_id": "u", "job_id": "j1", "video_id": "v2", "credits": 99, "reason": "x"})
    assert big["refunded"] == 1                                                                              # never more than was charged for that video
    assert wallet.balance("u")["balance"] == before


def test_a_half_refund_for_a_degraded_video_comes_from_the_same_buckets(aws):
    wallet.grant_paid("u", 30, "ref1")
    before = wallet.balance("u")["balance"]
    assert reserve(minutes=(30,))["credits"] == 6 and wallet.balance("u")["balance"] == before - 6
    r = lv_credits.handle({"op": "lv_settle", "user_id": "u", "job_id": "j1", "video_id": "v1", "credits": 3, "reason": "degraded"})
    assert r["refunded"] == 3 and wallet.balance("u")["balance"] == before - 3


def test_plan_limits_are_checked_before_anything_is_charged(aws):
    wallet.grant_paid("u", 30, "ref1")
    before = wallet.balance("u")["balance"]
    r = reserve(minutes=(32,))                         # the Pro plan allows 30 minutes per video, 31:30 with the tolerance (plans off: every account is treated as Pro)
    assert r["ok"] is False and r["code"] == "plan_limit" and r["max_minutes"] == 30 and r["max_minutes_allowed"] == 31.5 and wallet.balance("u")["balance"] == before
    assert reserve(minutes=(30,))["ok"]                # exactly the limit is allowed
    q = lv_credits.handle({"op": "lv_quote_check", "user_id": "u", "videos": [{"minutes": 32}]})
    assert q["ok"] and q["quote"]["ok"] is False and q["plan"] == "pro"


def test_not_enough_credits_puts_the_earlier_videos_back(aws):
    wallet.balance("u")                                # 5 welcome credits
    before = wallet.balance("u")["balance"]
    r = reserve(minutes=(12, 20))                      # 3 + 4 credits: the second cannot be paid
    assert r["ok"] is False and r["code"] == "insufficient_credits" and r["needed"] == 7
    assert wallet.balance("u")["balance"] == before    # the first video's 3 credits are back, and no refund marker is left to block a later job
    assert reserve(minutes=(12,), job="j2")["ok"]


def test_an_unlimited_account_is_never_charged_and_has_nothing_to_refund(aws):
    wallet.set_unlimited("t", True)
    r = reserve(user="t", minutes=(12,))
    assert r["ok"] and r["unlimited"] is True and r["credits"] == 3
    assert lv_credits.handle({"op": "lv_settle", "user_id": "t", "job_id": "j1", "video_id": "v1", "credits": 3, "reason": "failed"}) == {"ok": True, "refunded": 0}


def test_quote_check_has_the_price_the_plan_and_the_balance(aws):
    wallet.grant_paid("u", 10, "r")
    q = lv_credits.handle({"op": "lv_quote_check", "user_id": "u", "videos": [{"minutes": 5.01}, {"minutes": 4.99}]})
    assert q["quote"]["credits"] == 3 and [v["credits"] for v in q["quote"]["videos"]] == [2, 1] and q["balance"] == 15 and q["enough_credits"] is True
    assert lv_credits.handle({"op": "lv_quote_check", "user_id": "", "videos": []}) == {"ok": False, "code": "bad_request"}


def test_the_launcher_routes_operation_events_only_when_there_is_no_api_context(aws, monkeypatch):
    wallet.grant_paid("u", 10, "r")
    out = sf_launcher.handler({"op": "lv_quote_check", "user_id": "u", "videos": [{"minutes": 5}]}, None)
    assert out["ok"] and out["quote"]["credits"] == 1
    http = {"op": "lv_reserve", "user_id": "u", "job_id": "j", "videos": [{"video_id": "v1", "minutes": 5}], "requestContext": {"http": {}}, "httpMethod": "POST"}
    assert lv_credits.internal(http) is False
    out = sf_launcher.handler(http, None)               # an API-shaped event goes the normal way (401: no token), the operation is NOT run
    assert out.get("statusCode") == 401 and wallet.balance("u")["balance"] == 15
    assert lv_credits.internal({"op": "other"}) is False and lv_credits.handle({"op": "lv_nope"}) == {"ok": False, "code": "unknown_op"}


# ------------------------------------------------------------------------------------------------ slice 4: plan limits per plan and the free-credit gate, with plans ON (as on QA and prod)
from tests.test_plans import give_plan, plans_on  # noqa: E402,F401  (the fixture: plans switched on with their tables)

PRO_USER, MAX_USER, FREE_USER = "pro-user-aaaa-bbbb-cccc-111111111111", "max-user-aaaa-bbbb-cccc-222222222222", "free-user-aaaa-bbbb-cccc-33333333333"


def reserve_for(user, minutes, job="jp"):
    return lv_credits.handle({"op": "lv_reserve", "user_id": user, "job_id": job, "videos": [{"video_id": "v1", "minutes": minutes}]})


def test_the_plan_limits_free_5_pro_30_max_120_are_enforced_on_the_launcher_side_before_anything_is_charged(plans_on):
    give_plan(PRO_USER, "pro")
    give_plan(MAX_USER, "max")
    for u in (FREE_USER, PRO_USER, MAX_USER):
        wallet.grant_paid(u, 100, "p-" + u[:4])
    for user, plan, limit in ((FREE_USER, "free", 5), (PRO_USER, "pro", 30), (MAX_USER, "max", 120)):
        before = wallet.balance(user)["balance"]
        over = reserve_for(user, limit * 1.05 + 2, job="over-" + plan)        # beyond the tolerance (limit + max(90 s, 3 %))
        assert over["ok"] is False and over["code"] == "plan_limit" and over["plan"] == plan and over["max_minutes"] == limit and wallet.balance(user)["balance"] == before     # refused, nothing charged
        q = lv_credits.handle({"op": "lv_quote_check", "user_id": user, "videos": [{"minutes": limit * 1.05 + 2}]})
        assert q["plan"] == plan and q["quote"]["ok"] is False
        ok = reserve_for(user, limit, job="ok-" + plan)
        assert ok["ok"] is True and ok["plan"] == plan and wallet.balance(user)["balance"] == before - ok["credits"]                                                        # exactly the limit is allowed
    assert reserve_for(MAX_USER, 120, job="max-long")["credits"] == 24                                                                                                    # 2 hours = 24 credits


def test_free_credits_without_the_device_context_are_refused_with_the_free_not_available_code(plans_on):
    now = int(__import__("time").time())
    wallet._table().put_item(Item=wallet._bucket(FREE_USER, "signup", 3, now + 7 * 86400, now))        # only free credits
    r = reserve_for(FREE_USER, 4.0, job="jf")
    assert r["ok"] is False and r["code"] == "free_not_available" and r["needed"] == 1 and wallet.balance(FREE_USER)["balance"] == 3   # nothing taken
    assert wallet._table().get_item(Key={"user_id": FREE_USER, "sk": "LVCHG#jf#v1"}).get("Item") is None


def test_a_degraded_video_gets_half_back_rounded_down_and_a_failed_one_all(aws):
    from lv import jobs
    row = {"videos": [{"video_id": "v1", "credits": 5}, {"video_id": "v2", "credits": 3}, {"video_id": "v3", "credits": 4}], "vids": {"v1": {"status": "degraded"}, "v2": {"status": "failed"}, "v3": {"status": "done"}}}
    assert jobs.settle_plan(row)["refunds"] == [{"video_id": "v1", "credits": 2, "reason": "degraded"}, {"video_id": "v2", "credits": 3, "reason": "failed"}]
    wallet.grant_paid("u", 30, "ref1")
    before = wallet.balance("u")["balance"]
    assert reserve(minutes=(25, 12))["credits"] == 8
    assert lv_credits.handle({"op": "lv_settle", "user_id": "u", "job_id": "j1", "video_id": "v1", "credits": 5 // 2, "reason": "degraded"})["refunded"] == 2
    assert wallet.balance("u")["balance"] == before - 6
