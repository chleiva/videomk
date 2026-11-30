"""R248: the ledger scale migration (backend/scripts/credits_scale_migration.py), on fixture data in moto. Never run against a real account. The default is a dry run; --apply multiplies every wallet
bucket, the credit counts kept beside them, the videos being made and the ledger knobs, with a marker so a second run changes nothing and a half-done run resumes; --reverse brings it back, rounding up for the
person; long-video credits (not scaled) hold the run back; the plan table and the free allowance follow `credit_scale` at read time."""
import json
import os
import sys
from decimal import Decimal

import boto3
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import credits_scale_migration as M  # noqa: E402

from common import plans, wallet  # noqa: E402
from tests.test_plans import OPEN, T0, USER, give_plan, plans_on  # noqa: E402,F401  (fixture)

PARAM = "/videomk/qa/plans/config"
LV_OFF = {"lv_enabled_free": False, "lv_enabled_pro": False, "lv_enabled_max": False}


@pytest.fixture
def world(aws):
    ssm = boto3.client("ssm", region_name="us-west-2")
    ssm.put_parameter(Name=PARAM, Value=json.dumps({**LV_OFF, "welcome_credits": 2, "free_weekly_credits": 4, "cost_per_credit_usd": 0.15}), Type="String")
    w, v = aws.Table("Wallet"), aws.Table("Videos")
    w.put_item(Item={"user_id": "u1", "sk": "META", "signup_at": 1})
    w.put_item(Item={"user_id": "u1", "sk": "B#0000001000#signup#a", "kind": "signup", "remaining": 3, "granted": 5, "expires_at": 1000})
    w.put_item(Item={"user_id": "u1", "sk": "B#9999999999#paid#main", "kind": "paid", "remaining": 7, "granted": 20, "expires_at": 9_999_999_999})
    w.put_item(Item={"user_id": "u2", "sk": "B#0000002000#plan#p", "kind": "plan", "remaining": 30, "granted": 30, "expires_at": 2000, "plan": "pro"})
    w.put_item(Item={"user_id": "u2", "sk": "B#0000002000#plan#empty", "kind": "plan", "remaining": 0, "granted": 5, "expires_at": 2000})
    w.put_item(Item={"user_id": "u1", "sk": "REF#apple-1", "credits": 20, "at": 1})
    w.put_item(Item={"user_id": "u2", "sk": "PLAN#pro#1#0000#w0", "credits": 7, "at": 1})
    taken = json.dumps([{"sk": "B#9999999999#paid#main", "n": 2}])
    v.put_item(Item={"video_id": "making", "user_id": "u1", "status": "ASSETS_CREATION", "credits_charged": 2, "free_credits": 0, "charge": taken})
    v.put_item(Item={"video_id": "done", "user_id": "u1", "status": "COMPLETE", "credits_charged": 3, "free_credits": 0, "charge": taken})
    v.put_item(Item={"video_id": "refunded", "user_id": "u1", "status": "ASSETS_CREATION", "credits_charged": 3, "charge": taken, "refunded": True})
    return type("W", (), {"w": w, "v": v, "ssm": ssm})()


def run(world, frm=1, to=10, apply=False, **kw):
    lines = []
    rep = M.run(world.w, world.v, world.ssm, PARAM, frm, to, apply, out=lines.append, plans_mod=plans, **kw)
    return rep, lines


def bucket(world, user, sk):
    return world.w.get_item(Key={"user_id": user, "sk": sk})["Item"]


def raw(world):
    return json.loads(world.ssm.get_parameter(Name=PARAM)["Parameter"]["Value"])


def snapshot(world):
    return json.dumps({"w": sorted(world.w.scan()["Items"], key=lambda i: (i["user_id"], i["sk"])), "v": sorted(world.v.scan()["Items"], key=lambda i: i["video_id"]), "p": raw(world)}, default=str, sort_keys=True)


def test_the_default_is_a_dry_run_that_writes_nothing(world):
    before = snapshot(world)
    rep, lines = run(world)
    assert rep["apply"] is False and snapshot(world) == before and world.w.get_item(Key={"user_id": M.MARKER_USER, "sk": M.MARKER_SK}).get("Item") is None
    assert rep["wallet"]["buckets"] == 4 and rep["wallet"]["credits_before"] == 40 and rep["wallet"]["credits_after"] == 400 and rep["videos"]["in_flight"] == 1
    assert rep["knobs"]["welcome_credits"] == {"from": 2, "to": 20} and rep["knobs"]["credit_scale"] == {"from": 1, "to": 10} and rep["knobs"]["free_daily_budget_credits"] == {"from": 15, "to": 150}
    assert any("DRY RUN" in x for x in lines)


def test_apply_multiplies_every_number_of_credits_and_marks_the_rows(world):
    rep, _ = run(world, apply=True)
    a, p = bucket(world, "u1", "B#0000001000#signup#a"), bucket(world, "u1", "B#9999999999#paid#main")
    assert (a["remaining"], a["granted"], a["credit_scale"]) == (30, 50, 10) and (p["remaining"], p["granted"]) == (70, 200)
    assert bucket(world, "u2", "B#0000002000#plan#empty")["remaining"] == 0
    assert bucket(world, "u1", "REF#apple-1")["credits"] == 200 and bucket(world, "u2", "PLAN#pro#1#0000#w0")["credits"] == 70 and "credit_scale" not in bucket(world, "u1", "META")
    making, done = world.v.get_item(Key={"video_id": "making"})["Item"], world.v.get_item(Key={"video_id": "done"})["Item"]
    assert json.loads(making["charge"]) == [{"sk": "B#9999999999#paid#main", "n": 20}] and making["credits_charged"] == 20 and making["credit_scale"] == 10   # a failure now refunds the new unit
    assert done["credits_charged"] == 3 and "credit_scale" not in done and world.v.get_item(Key={"video_id": "refunded"})["Item"]["credits_charged"] == 3    # history stays as it was
    k = raw(world)
    assert (k["credit_scale"], k["welcome_credits"], k["free_weekly_credits"], k["free_daily_budget_credits"], k["first_video_daily_budget"], k["free_daily_credits"]) == (10, 20, 40, 150, 1000, 0)
    assert k["cost_per_credit_usd"] == pytest.approx(0.015)
    mark = world.w.get_item(Key={"user_id": M.MARKER_USER, "sk": M.MARKER_SK})["Item"]
    assert (mark["state"], mark["scale"], mark["from"]) == ("done", 10, 1) and rep["wallet"]["changed"] == 6


def test_a_second_run_changes_nothing_and_a_half_done_run_resumes_without_doubling(world):
    run(world, apply=True)
    once = snapshot(world)
    rep, lines = run(world, apply=True)
    assert rep.get("noop") and snapshot(world) == once and any("Already at scale 10" in x for x in lines)
    # a crash after the first row: that row is at 10 and marked, the others still hold their old numbers, the marker says running and the knob is not set
    world.w.delete_item(Key={"user_id": M.MARKER_USER, "sk": M.MARKER_SK})
    for user, sk, fields in (("u1", "B#9999999999#paid#main", {"kind": "paid", "remaining": 7, "granted": 20, "expires_at": 9_999_999_999}),
                             ("u2", "B#0000002000#plan#p", {"kind": "plan", "remaining": 30, "granted": 30, "expires_at": 2000, "plan": "pro"}),
                             ("u1", "REF#apple-1", {"credits": 20, "at": 1}), ("u2", "PLAN#pro#1#0000#w0", {"credits": 7, "at": 1})):
        world.w.put_item(Item={"user_id": user, "sk": sk, **fields})
    world.w.put_item(Item={"user_id": M.MARKER_USER, "sk": M.MARKER_SK, "state": "running", "from": 1, "scale": 10, "at": 1})
    ssm_raw = raw(world)
    ssm_raw["credit_scale"] = 1
    world.ssm.put_parameter(Name=PARAM, Value=json.dumps(ssm_raw), Type="String", Overwrite=True)
    run(world, apply=True)
    assert bucket(world, "u1", "B#0000001000#signup#a")["remaining"] == 30 and bucket(world, "u1", "B#9999999999#paid#main")["remaining"] == 70      # 30, not 300: marked rows are skipped
    assert bucket(world, "u2", "B#0000002000#plan#p")["remaining"] == 300 and raw(world)["credit_scale"] == 10


def test_a_row_that_changed_while_the_script_read_it_is_left_alone(world, monkeypatch):
    real = M._scan

    def scan_then_spend(table, **kw):
        items = real(table, **kw)
        if "sk" in (items[0] if items else {}):   # a charge lands after the read: the conditional write must refuse the stale value
            table.update_item(Key={"user_id": "u1", "sk": "B#9999999999#paid#main"}, UpdateExpression="SET remaining = :r", ExpressionAttributeValues={":r": 6})
        return items
    monkeypatch.setattr(M, "_scan", scan_then_spend)
    rep, _ = run(world, apply=True)
    assert bucket(world, "u1", "B#9999999999#paid#main")["remaining"] == 6 and rep["wallet"]["skipped"] >= 1                                          # untouched; a second run converts it


def test_the_reverse_gives_back_the_old_numbers_and_rounds_up_for_the_person(world):
    run(world, apply=True)
    world.w.update_item(Key={"user_id": "u1", "sk": "B#9999999999#paid#main"}, UpdateExpression="SET remaining = :r", ExpressionAttributeValues={":r": 61})   # 6.1 credits left after some v2 spending
    rep, lines = run(world, 10, 1, apply=True)
    assert bucket(world, "u1", "B#9999999999#paid#main")["remaining"] == 7 and bucket(world, "u1", "B#0000001000#signup#a")["remaining"] == 3 and rep["wallet"]["inexact"] == 1
    assert bucket(world, "u2", "B#0000002000#plan#empty")["remaining"] == 0 and raw(world)["credit_scale"] == 1 and raw(world)["welcome_credits"] == 2 and raw(world)["cost_per_credit_usd"] == pytest.approx(0.15)
    assert world.v.get_item(Key={"video_id": "making"})["Item"]["credits_charged"] == 2 and run(world, 1, 10, apply=True)[0]["wallet"]["buckets"] == 4          # and forward again works


def test_long_video_credits_are_not_scaled_so_the_run_refuses_while_they_are_on(world):
    k = raw(world)
    k["lv_enabled_pro"] = True
    world.ssm.put_parameter(Name=PARAM, Value=json.dumps(k), Type="String", Overwrite=True)
    before = snapshot(world)
    rep, lines = run(world)                                                                       # a dry run only warns
    assert rep["lv_on"] == ["lv_enabled_pro"] and any("WARNING long-video" in x for x in lines)
    with pytest.raises(SystemExit):
        run(world, apply=True)
    assert snapshot(world) == before
    run(world, apply=True, lv_ok=True)
    assert raw(world)["credit_scale"] == 10


def test_a_marker_that_disagrees_stops_the_run(world):
    world.w.put_item(Item={"user_id": M.MARKER_USER, "sk": M.MARKER_SK, "state": "done", "from": 1, "scale": 10, "at": 1})
    with pytest.raises(SystemExit):
        run(world, 1, 100, apply=True)
    world.w.put_item(Item={"user_id": M.MARKER_USER, "sk": M.MARKER_SK, "state": "running", "from": 1, "scale": 10, "at": 1})
    with pytest.raises(SystemExit):
        run(world, 10, 1, apply=True)
    k = raw(world)
    k["credit_scale"] = 5
    world.ssm.put_parameter(Name=PARAM, Value=json.dumps(k), Type="String", Overwrite=True)
    with pytest.raises(SystemExit):
        run(world, 1, 10, apply=True)


def test_check_reads_only_and_says_whether_the_stage_is_consistent(world):
    out = []
    assert M.check(world.w, world.ssm, PARAM, plans_mod=plans, out=out.append)["consistent"] is True                      # never migrated: no marker, scale 1, no marks
    run(world, apply=True)
    assert M.check(world.w, world.ssm, PARAM, plans_mod=plans, out=out.append)["consistent"] is True
    k = raw(world)
    k["credit_scale"] = 1
    world.ssm.put_parameter(Name=PARAM, Value=json.dumps(k), Type="String", Overwrite=True)
    rep = M.check(world.w, world.ssm, PARAM, plans_mod=plans, out=out.append)
    assert rep["consistent"] is False and rep["knob_credit_scale"] == 1 and rep["buckets_by_scale"] == {10: 4}


def test_clips_config_is_scaled_only_when_asked(world):
    world.ssm.put_parameter(Name="/videomk/qa/clips/config", Value=json.dumps({}), Type="String")
    rep, _ = run(world, apply=True, clips_param="/videomk/qa/clips/config")
    c = json.loads(world.ssm.get_parameter(Name="/videomk/qa/clips/config")["Parameter"]["Value"])
    assert c["credits_per_month"] == 1200 and c["credit_cost_usd"] == pytest.approx(0.02) and rep["clips"]["credits_per_month"] == 1200


# ======================================================================== what the code does at scale 10
def test_the_plan_table_and_the_weekly_release_follow_the_scale(plans_on):   # noqa: F811
    plans.set_config({**OPEN, "credit_scale": 10})
    assert plans.rights("pro")["credits_per_month"] == 300 and plans.rights("max")["credits_per_month"] == 1200 and plans.rights("max")["credits_cap"] == 2400 and plans.rights("free")["credits_per_month"] == 0
    assert wallet.tranches(plans.scaled(30)) == [75, 75, 75, 75] and plans.public_limits(plans.rights("pro"))["credits_per_month"] == 300
    give_plan(USER, "pro", now=T0)
    plan_credits = sum(b["remaining"] for b in wallet.balance(USER, now=T0)["buckets"] if b["kind"] == "plan")
    assert plan_credits == 300
    one = [b for b in wallet.balance(USER, now=T0)["buckets"]]
    assert one and all(b["remaining"] >= 0 for b in one)
    plans.set_config(dict(OPEN))
    assert plans.rights("pro")["credits_per_month"] == 30


def test_new_buckets_carry_the_scale_only_while_it_is_not_one(plans_on):   # noqa: F811
    plans.set_config({**OPEN, "credit_scale": 10})
    wallet.give_credits("buyer", 50)
    rows = {r["sk"]: r for r in plans_on.ddb.Table("Wallet").scan()["Items"] if r["user_id"] == "buyer" and r["sk"].startswith("B#")}
    assert rows and all(int(r["credit_scale"]) == 10 for r in rows.values())
    plans.set_config(dict(OPEN))
    wallet.give_credits("buyer2", 5)
    assert all("credit_scale" not in r for r in plans_on.ddb.Table("Wallet").scan()["Items"] if r["user_id"] == "buyer2" and r["sk"].startswith("B#"))


def test_the_free_allowance_and_the_budget_are_the_knobs_the_script_wrote(plans_on):   # noqa: F811
    cfg = {**OPEN, "credit_scale": 10, "welcome_credits": 20, "free_daily_budget_credits": 10000}
    plans.set_config(cfg)
    assert plans.config()["welcome_credits"] == 20 and plans.usd(100) == pytest.approx(100 * 0.15) and plans.config()["free_daily_budget_credits"] == 10000
    with pytest.raises(ValueError):
        plans._coerce("welcome_credits", 501)
    assert plans._coerce("welcome_credits", 500) == 500 and plans._coerce("free_weekly_credits", 500) == 500 and plans._coerce("free_daily_credits", 100) == 100
