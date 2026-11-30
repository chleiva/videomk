"""R264: edit pricing and the total-length rule (common/edit_pricing.py, common/pricing.edit_price, engine/edit_gate.py, engine/handlers/editor_apply.py; docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md section 3).
The preview is free; a Publish costs what it makes again (scenes, voices, added seconds) with a minimum; free changes cost nothing; a refused edit says why in two languages; a failed Publish returns its credits.
Moto and pure: no model, no render, no AWS."""
import copy
import json

import boto3
import pytest

from common import deletion, edit_pricing, ledger, plans, pricing, wallet
from engine import edit_gate, edits
from engine.handlers import edit_failed_handler, editor_apply, editor_get
from tests.tests_helpers import PLAN_WITH_IMAGE

USER, VID = "u1", "vid1"
NARR = "Light enters a raindrop, bends, bounces off the back and bends again as it leaves the drop."


def make_plan(n=4):
    plan = copy.deepcopy(PLAN_WITH_IMAGE)
    plan.update({"language": "en", "tts": {"provider": "polly", "voice": "Amy"}, "voices": {"narrator": "Amy"}, "captions": True})
    for i, b in enumerate(plan["beats"][:n]):
        b["id"] = f"{i + 1:08x}"
    plan["beats"] = plan["beats"][:n]
    return plan


# ======================================================================== the price as lines (pure)
def price(facts, **knobs):
    cfg = {"edit_pricing_on": True, **knobs}
    return pricing.edit_price(facts, {**{k: v[0] for k, v in plans.KNOBS.items()}, "credit_scale": 10, "pricing_model": "v2", **cfg})


def test_worked_example_one_two_scenes_in_a_one_minute_1080p_video_cost_the_minimum():
    r = price({"scenes_remade": 2, "scenes_total": 5, "now_s": 60, "original_s": 60, "resolution": "1080p"})
    assert r["chargeable"] and r["credits"] == 10 and r["total"] == 10 and r["rounding"] == 0
    assert [(ln["key"], ln["quantity"], ln["rate"], ln["credits"]) for ln in r["lines"]] == [("edit_scenes", 2, 2.0, 4.0), ("edit_minimum", 1, 6.0, 6.0)]        # 2 x 2 = 4, topped up to the minimum of 10 (1 of today's credits)
    s1 = pricing.edit_price({"scenes_remade": 2, "scenes_total": 5, "now_s": 60, "original_s": 60, "resolution": "1080p"}, {**{k: v[0] for k, v in plans.KNOBS.items()}, "edit_pricing_on": True, "credit_scale": 1})
    assert s1["credits"] == 1


def test_worked_example_two_five_scenes_and_forty_seconds_added_in_a_five_minute_4k_video():
    r = price({"scenes_remade": 5, "scenes_added": 2, "scenes_total": 40, "added_s": 40, "now_s": 340, "original_s": 300, "resolution": "2160p"})
    assert [(ln["key"], ln["quantity"], ln["rate"], ln["credits"]) for ln in r["lines"]] == [("edit_scenes", 5, 12.0, 60.0), ("edit_length", 40, 1.0, 40.0)]     # 5 x (2 x 6) + 40 s at 60 a minute (4K, the long rate: minute 4 on)
    assert r["credits"] == 100 == r["total"] and r["rounding"] == 0 and r["chargeable"]
    assert [ln["key"] for ln in r["lines"]] and r["lines"][1]["detail"]["per_minute"] == 60.0


def test_added_length_is_the_price_lists_per_minute_rate_by_the_second_first_rate_under_three_minutes():
    short = price({"added_s": 30, "now_s": 90, "original_s": 60, "resolution": "1080p", "scenes_added": 1, "scenes_total": 6})
    assert [(ln["key"], ln["credits"]) for ln in short["lines"]] == [("edit_length", 5.0), ("edit_minimum", 5.0)] and short["credits"] == 10        # 30 s at 10 a minute = 5, then the minimum
    long = price({"added_s": 120, "now_s": 420, "original_s": 300, "resolution": "1080p", "scenes_added": 4, "scenes_total": 30}, credits_per_output_minute_long=12.0)
    assert long["lines"][0]["credits"] == 24.0 and long["credits"] == 24                                                                              # 2 minutes at the 12 a minute long rate
    assert price({"added_s": 0.4, "scenes_remade": 0, "scenes_total": 3, "now_s": 20, "resolution": "1080p"})["credits"] == 10                          # a started second counts, the minimum applies


def test_a_voice_only_change_is_cheap_a_look_change_is_capped_at_a_share_of_a_new_video():
    v = price({"scenes_voice": 30, "scenes_total": 30, "now_s": 300, "original_s": 300, "resolution": "1080p"})
    assert [(ln["key"], ln["quantity"], ln["credits"]) for ln in v["lines"]] == [("edit_voices", 30, 15.0)] and v["credits"] == 15
    look = price({"look_all": True, "scenes_total": 60, "now_s": 300, "original_s": 300, "resolution": "2160p"})
    assert look["lines"][0]["credits"] == 180.0 and look["lines"][0]["detail"]["capped_at"] == 180.0 and look["credits"] == 180        # 60 x 12 = 720, never above 60 % of a new 5 minute 4K video (300)
    small = price({"look_all": True, "scenes_total": 5, "now_s": 60, "original_s": 60, "resolution": "1080p"})
    assert small["credits"] == 10 and small["lines"][0]["credits"] == 6.0 and small["lines"][0]["detail"]["capped_at"] == 6.0                   # 5 x 2 = 10, capped at 60 % of a new 1 minute video (6), then the minimum of 10


def test_nothing_made_again_is_free_and_every_rate_is_a_knob():
    assert price({"scenes_total": 9, "now_s": 50})["chargeable"] is False
    base = {"scenes_remade": 20, "scenes_total": 40, "now_s": 600, "original_s": 600, "resolution": "1080p"}
    assert price(base)["credits"] == 40 and price(base, edit_scene_credits=3.0)["credits"] == 60 and price(base, edit_min_credits=100.0)["credits"] == 100 and price(base, edit_cap_share=0.1)["credits"] == 10
    assert price(base, credit_scale=1)["credits"] == 4


# ======================================================================== what an edit makes again (facts)
def test_facts_say_what_changed_since_the_plan_that_was_paid_for():
    base = make_plan()
    new = copy.deepcopy(base)
    new["beats"][0]["narration"] = "A completely new opening sentence about how rainbows appear in the sky."   # words changed
    new["beats"][1]["scene"]["props"]["nodes"][0]["label"] = "Sun"                                             # picture changed
    new["beats"][2]["speaker"] = "narrator"
    new["voices"] = {"narrator": "Ruth"}                                                                       # the voice of every beat changed: beat 3 and 4 have only that
    new["title"] = "A new title"
    new["beats"].append({"id": "000000aa", "narration": NARR, "scene": {"type": "title", "props": {"title": "More", "subtitle": "Added"}}})
    f = edit_gate.facts(base, new, base)
    assert f["scenes_remade"] == 2 and f["scenes_voice"] == 2 and f["scenes_added"] == 1 and f["scenes_total"] == 5 and f["look_all"] is False
    assert f["added_s"] > 3 and f["now_s"] > f["published_s"] and f["original_s"] == f["published_s"] and f["resolution"] == "1080p"
    assert pricing.edit_price(f, {"edit_pricing_on": True, "credit_scale": 10})["chargeable"]


@pytest.mark.parametrize("op", [{"op": "set_meta", "title": "Another title"}, {"op": "set_meta", "description": "Another description"}, {"op": "set_chapter", "id": "00000001", "title": "New chapter"},
                                {"op": "move", "id": "00000001", "to": 2}, {"op": "delete", "id": "00000004"}, {"op": "set_sfx", "id": "00000002", "sfx": None}])
def test_titles_chapters_reorder_delete_and_sound_make_nothing_again(op):
    base = make_plan()
    new, _ = edits.apply_ops(base, [op])
    f = edit_gate.facts(base, new, base)
    assert (f["scenes_remade"], f["scenes_voice"], f["scenes_added"], f["added_s"], f["look_all"]) == (0, 0, 0, 0.0, False)
    assert pricing.edit_price(f, {"edit_pricing_on": True})["chargeable"] is False


@pytest.mark.parametrize("op", [{"op": "set_meta", "theme": "paper"}, {"op": "set_meta", "captions": False}, {"op": "set_meta", "mood": "tense"}])
def test_the_look_of_the_whole_video_re_renders_every_scene(op):
    base = make_plan()
    new, _ = edits.apply_ops(base, [op])
    f = edit_gate.facts(base, new, base)
    assert f["look_all"] is True and f["scenes_remade"] == 0
    r = pricing.edit_price(f, {"edit_pricing_on": True, "credit_scale": 10})
    assert r["chargeable"] and r["lines"][0]["quantity"] == 4 and r["credits"] == 10         # 4 scenes x 2 = 8: the minimum of 10


# ======================================================================== the total-length rule
def test_the_allowed_length_is_the_plan_maximum_and_a_sane_growth_of_the_original():
    free_mode = edit_pricing.allowed_seconds(100, 300, {"edit_pricing_on": False, "edit_free_growth_pct": 25})
    assert free_mode == {"allowed_s": 125.0, "growth_s": 125.0, "plan_max_s": 300.0, "by": "growth"}
    paid = edit_pricing.allowed_seconds(100, 300, {"edit_pricing_on": True, "edit_max_multiple": 2.0, "edit_growth_floor_s": 60})
    assert paid["allowed_s"] == 200.0 and paid["by"] == "growth"
    assert edit_pricing.allowed_seconds(30, 300, {"edit_pricing_on": True, "edit_max_multiple": 2.0, "edit_growth_floor_s": 60})["allowed_s"] == 90.0     # a very short video can still grow by the floor
    assert edit_pricing.allowed_seconds(200, 300, {"edit_pricing_on": True, "edit_max_multiple": 3.0, "edit_growth_floor_s": 60}) == {"allowed_s": 300.0, "growth_s": 600.0, "plan_max_s": 300.0, "by": "plan"}   # never above the plan's maximum
    assert edit_pricing.allowed_seconds(400, 300, {"edit_pricing_on": False, "edit_free_growth_pct": 25})["allowed_s"] == 300.0                             # a video above its plan (a downgrade): still no further


def test_the_rule_is_off_by_default_and_never_refuses_an_edit_that_does_not_make_the_video_longer():
    facts = {"now_s": 500, "published_s": 500, "original_s": 100}
    cfg = plans.clean_config({})
    assert edit_pricing.quote(USER, {"facts": facts, "mode": "final"}, cfg)["ok"] is True                                              # knob off: as before
    on = plans.clean_config({"edit_length_rule_on": True})
    assert edit_pricing.quote(USER, {"facts": facts, "mode": "final"}, on)["ok"] is True                                               # already too long, not longer: editable
    out = edit_pricing.quote(USER, {"facts": {"now_s": 160, "published_s": 100, "original_s": 100}, "mode": "preview"}, on)
    assert out["ok"] is False and out["code"] == "edit_too_long" and out["key"] == "edit.too_long_growth" and out["params"] == {"now": 160, "allowed": 125}
    assert edit_pricing.quote(USER, {"facts": {"now_s": 120, "published_s": 100, "original_s": 100}, "mode": "preview"}, on)["ok"] is True


def test_the_plan_maximum_names_the_plan_in_the_refusal(monkeypatch):
    monkeypatch.setattr(edit_pricing, "plan_max_seconds", lambda user, cfg: 300.0)
    on = plans.clean_config({"edit_length_rule_on": True, "edit_pricing_on": True, "edit_max_multiple": 10.0})
    out = edit_pricing.quote(USER, {"facts": {"now_s": 320, "published_s": 280, "original_s": 200}, "mode": "final"}, on)
    assert out["ok"] is False and out["key"] == "edit.too_long_plan" and out["params"]["allowed"] == 300


# ======================================================================== the whole flow: apply, quote, charge, refund
@pytest.fixture
def flow(aws, monkeypatch):
    deletion.set_key(b"k" * 32)
    s3 = boto3.client("s3", region_name="us-west-2")
    s3.create_bucket(Bucket="videomk.com", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    monkeypatch.setenv("ASSETS_BUCKET", "videomk.com")
    monkeypatch.setenv("EDIT_STATE_MACHINE_ARN", "arn:aws:states:us-west-2:123456789012:stateMachine:edit")
    monkeypatch.setenv("EDIT_PRICING_FN", "launcher")
    started = []
    monkeypatch.setattr(editor_apply, "_sfn", type("S", (), {"start_execution": staticmethod(lambda **kw: started.append(kw) or {})})())
    calls = []

    def call(payload):   # the direct invoke of the launcher, with the JSON round trip a Lambda invoke makes
        calls.append(payload["edit_op"])
        return json.loads(json.dumps(edit_pricing.handle(json.loads(json.dumps(payload, default=str))), default=str))
    monkeypatch.setattr(edit_gate, "call", call)
    from engine import awsio
    awsio.put_json(f"generation/v2/{VID}/plan_r1.json", make_plan())
    aws.Table("Videos").put_item(Item={"video_id": VID, "user_id": USER, "status": "COMPLETE", "plan_key": f"generation/v2/{VID}/plan_r1.json", "rev": 1, "final_rev": 1, "duration_s": 30, "title": "Rainbows",
                                       "video_uri": "s3://videomk.com/videos/u1/vid1/r1.mp4", "edit_state": "READY"})
    wallet.balance(USER)
    wallet.give_credits(USER, 50)
    plans.set_config({"ledger_on": True})

    class F:
        pass
    f = F()
    f.ddb, f.started, f.calls, f.s3 = aws, started, calls, s3
    yield f
    plans.set_config(None)
    deletion.set_key(None)


def apply(base_rev=1, ops=None, mode="final", locale=None, **body):
    ev = {"pathParameters": {"user_id": USER, "video_id": VID}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}, "headers": {"X-Locale": locale} if locale else {},
          "body": json.dumps({"base_rev": base_rev, "ops": ops, "mode": mode, **body})}
    r = editor_apply.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def settle(f):
    """The render of the last edit has ended (the editor's optimistic lock lets the next edit in)."""
    f.ddb.Table("Videos").update_item(Key={"video_id": VID}, UpdateExpression="SET edit_state = :r", ExpressionAttributeValues={":r": "READY"})


def row(f):
    return f.ddb.Table("Videos").get_item(Key={"video_id": VID})["Item"]


def balance():
    return wallet.balance(USER)["balance"]


OPS = [{"op": "set_narration", "id": "00000002", "text": NARR}, {"op": "set_narration", "id": "00000003", "text": "Each color bends by a different amount, which spreads the white light into a spectrum."}]


def test_with_the_knobs_off_an_edit_is_free_and_nothing_new_is_written(flow):
    before = balance()
    status, body = apply(ops=OPS)
    assert status == 202 and "charged" not in body and balance() == before
    it = row(flow)
    assert "edit_charge" not in it and "edit_paid_rev" not in it and it["rev"] == 2
    status, body = apply(base_rev=2, ops=None, mode="final", quote=True)
    assert status == 200 and body["edit_quote"]["credits"] == 0 and body["edit_quote"]["token"] is None and body["edit_quote"]["pricing_on"] is False and body["edit_quote"]["limits"]["rule_on"] is False


def test_a_dry_run_quotes_the_publish_and_writes_nothing(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    before, rev = balance(), row(flow)["rev"]
    status, body = apply(ops=OPS, quote=True)
    q = body["edit_quote"]
    assert status == 200 and q["chargeable"] and q["credits"] == 1 and q["total"] == 1 and q["credit_scale"] == 1 and q["pricing_on"] is True and q["token"]
    assert [ln["key"] for ln in q["lines"]] == ["edit_scenes", "edit_minimum"] and q["lines"][0]["quantity"] == 2 and q["limits"]["allowed_s"] > q["limits"]["now_s"]
    assert balance() == before and row(flow)["rev"] == rev and flow.started == []                      # nothing written, nothing charged, nothing started
    from engine import awsio  # noqa: F401
    keys = [o["Key"] for o in flow.s3.list_objects_v2(Bucket="videomk.com", Prefix=f"generation/v2/{VID}/").get("Contents", [])]
    assert not any("plan_r2" in k for k in keys)


def test_a_preview_is_always_free_a_publish_with_the_token_charges_once_through_the_ledger(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    before = balance()
    status, body = apply(ops=OPS, mode="preview")
    assert status == 202 and "charged" not in body and balance() == before and "edit_charge" not in row(flow)          # the preview is free
    settle(flow)
    q = apply(base_rev=2, ops=None, mode="final", quote=True)[1]["edit_quote"]
    assert q["credits"] == 1                                                                                           # the two scenes changed since the last PUBLISH, not since the last preview
    status, body = apply(base_rev=2, ops=None, mode="final", price_token=q["token"])
    assert status == 202 and body["charged"] == 1 and balance() == before - 1
    it = row(flow)
    rec = json.loads(it["edit_charge"])
    assert int(it["edit_paid_rev"]) == 2 and int(it["edit_seq"]) == 1 and rec["credits"] == 1 and rec["mid"] == f"c-e-{VID}-1" and rec["rev"] == 2 and it["edit_state"] == "RENDERING" and it["edit_mode"] == "final"
    ch = ledger.decode_row(ledger.find_charge(USER, f"c-e-{VID}-1"))
    assert ch["subject"] == "edit" and int(ch["committed"]) == 1 and [ln["key"] for ln in ch["lines"]] == ["edit_scenes", "edit_minimum"] and ch["video_id"] == VID


def test_a_chargeable_publish_without_the_quote_is_refused_with_the_quote_and_a_wrong_token_with_the_new_number(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    before = balance()
    status, body = apply(ops=OPS)
    assert status == 409 and body["code"] == "edit_quote_required" and body["edit_quote"]["credits"] == 1 and "1" in body["message"]
    assert balance() == before and flow.started == [] and row(flow)["rev"] == 1
    q = apply(ops=OPS, quote=True)[1]["edit_quote"]
    head, payload, sig = q["token"].split(".")
    status, body = apply(ops=OPS, price_token=f"{head}.{payload}.{sig[::-1]}")
    assert status == 409 and body["code"] == "price_changed" and body["edit_quote"]["token"] and balance() == before
    other = apply(ops=OPS[:1], quote=True)[1]["edit_quote"]                                  # the token of a smaller edit does not pay for a bigger one
    plans.set_config({"ledger_on": True, "edit_pricing_on": True, "edit_scene_credits": 40.0, "edit_cap_share": 50.0})
    status, body = apply(ops=OPS, price_token=other["token"])
    assert status == 409 and body["code"] == "price_changed" and body["edit_quote"]["credits"] == 8 and balance() == before


def test_a_price_that_fell_is_charged_lower_never_more_than_shown(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True, "edit_scene_credits": 40.0, "edit_cap_share": 50.0})
    q = apply(ops=OPS, quote=True)[1]["edit_quote"]
    assert q["credits"] == 8
    plans.set_config({"ledger_on": True, "edit_pricing_on": True, "edit_scene_credits": 20.0, "edit_cap_share": 50.0})        # the rate fell after the quote: the person pays the lower number
    before = balance()
    status, body = apply(ops=OPS, price_token=q["token"])
    assert status == 202 and body["charged"] == 4 and balance() == before - 4
    settle(flow)
    rev = int(row(flow)["rev"])
    plans.set_config({"ledger_on": True, "edit_pricing_on": True, "edit_scene_credits": 40.0, "edit_cap_share": 50.0})
    q2 = apply(base_rev=rev, ops=[{"op": "set_narration", "id": "00000004", "text": "That is why a bow of many colors appears high in the sky once a summer storm has passed."}], quote=True)[1]["edit_quote"]
    plans.set_config({"ledger_on": True, "edit_pricing_on": True, "edit_scene_credits": 40.0, "edit_cap_share": 50.0, "credit_scale": 10})
    status, body = apply(base_rev=rev, ops=[{"op": "set_narration", "id": "00000004", "text": "That is why a bow of many colors appears high in the sky once a summer storm has passed."}], price_token=q2["token"])
    assert status == 409 and body["code"] == "price_changed"                                  # a ledger flip between the quote and the Publish: the token is bound to the scale, nothing is charged


def test_too_few_credits_answers_402_and_starts_nothing(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True, "edit_scene_credits": 1000.0, "edit_cap_share": 100.0, "credit_scale": 1})
    wallet.set_unlimited(USER, False)
    q = apply(ops=OPS, quote=True)[1]["edit_quote"]
    assert q["credits"] == 100
    status, body = apply(ops=OPS, price_token=q["token"])
    assert status == 402 and body["code"] == "insufficient_credits" and body["needed"] == 100 and body["balance"] == balance() and flow.started == [] and row(flow)["rev"] == 1


def test_a_publish_that_cannot_start_or_is_busy_returns_its_credits(flow, monkeypatch):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    before = balance()
    q = apply(ops=OPS, quote=True)[1]["edit_quote"]
    monkeypatch.setattr(editor_apply, "_sfn", type("S", (), {"start_execution": staticmethod(lambda **kw: (_ for _ in ()).throw(RuntimeError("down")))})())
    status, body = apply(ops=OPS, price_token=q["token"])
    assert status == 500 and balance() == before and "edit_charge" not in row(flow) and row(flow)["edit_state"] == "FAILED"
    ch = ledger.find_charge(USER, f"c-e-{VID}-1")
    assert ch["status"] == "returned" and int(ch["returned"]) == 1 and ch["rets"][0]["reason"] == "failed"
    # busy: another edit is rendering, the optimistic lock refuses it, the credits come back
    flow.ddb.Table("Videos").update_item(Key={"video_id": VID}, UpdateExpression="SET edit_state = :r, edit_started_at = :n", ExpressionAttributeValues={":r": "RENDERING", ":n": int(__import__("time").time())})
    status, body = apply(ops=OPS, price_token=q["token"])
    assert status == 409 and body["message"] and balance() == before


def test_a_failed_publish_returns_its_credits_once_and_a_failed_preview_returns_nothing(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    before = balance()
    q = apply(ops=OPS, quote=True)[1]["edit_quote"]
    assert apply(ops=OPS, price_token=q["token"])[0] == 202 and balance() == before - 1
    edit_failed_handler.handler({"video_id": VID, "rev": 1, "mode": "preview", "error": {"Error": "States.TaskFailed"}}, None)      # another run (not the paid one) failed
    assert balance() == before - 1 and "edit_charge" in row(flow)
    edit_failed_handler.handler({"video_id": VID, "rev": 2, "mode": "final", "error": {"Error": "States.TaskFailed"}}, None)
    assert balance() == before and row(flow)["edit_state"] == "FAILED" and "edit_charge" not in row(flow) and "edit_paid_rev" not in row(flow)
    edit_failed_handler.handler({"video_id": VID, "rev": 2, "mode": "final", "error": {"Error": "States.TaskFailed"}}, None)       # once
    assert balance() == before
    ch = ledger.find_charge(USER, f"c-e-{VID}-1")
    assert ch["status"] == "returned" and len(ch["rets"]) == 1
    # the person publishes again: a new charge with its own number
    q2 = apply(base_rev=2, ops=None, mode="final", quote=True)[1]["edit_quote"]
    assert q2["credits"] == 1 and apply(base_rev=2, ops=None, mode="final", price_token=q2["token"])[1]["charged"] == 1
    assert row(flow)["edit_charge"] and json.loads(row(flow)["edit_charge"])["mid"] == f"c-e-{VID}-2" and balance() == before - 1


def test_a_stuck_paid_render_is_returned_when_the_editor_notices(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    before = balance()
    q = apply(ops=OPS, quote=True)[1]["edit_quote"]
    apply(ops=OPS, price_token=q["token"])
    flow.ddb.Table("Videos").update_item(Key={"video_id": VID}, UpdateExpression="SET edit_started_at = :n", ExpressionAttributeValues={":n": 1})
    r = editor_get.handler({"pathParameters": {"user_id": USER, "video_id": VID}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}, None)
    assert json.loads(r["body"])["edit_state"] == "FAILED" and balance() == before


def test_free_edits_cost_nothing_even_with_pricing_on(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    before = balance()
    for ops in ([{"op": "set_meta", "title": "A better title"}], [{"op": "move", "id": "00000001", "to": 2}], [{"op": "delete", "id": "00000004"}]):
        rev = int(row(flow)["rev"])
        status, body = apply(base_rev=rev, ops=ops)
        assert status == 202 and "charged" not in body, ops
        flow.ddb.Table("Videos").update_item(Key={"video_id": VID}, UpdateExpression="SET edit_state = :r", ExpressionAttributeValues={":r": "READY"})
    assert balance() == before and "edit_charge" not in row(flow)


def test_the_diff_is_against_the_last_paid_publish_so_a_change_is_never_paid_twice(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True, "edit_scene_credits": 40.0, "edit_cap_share": 50.0, "credit_scale": 1})
    wallet.give_credits(USER, 100)
    q = apply(ops=OPS[:1], quote=True)[1]["edit_quote"]
    assert q["credits"] == 4                                                                    # one scene at 40 reference credits = 4
    assert apply(ops=OPS[:1], price_token=q["token"])[0] == 202
    flow.ddb.Table("Videos").update_item(Key={"video_id": VID}, UpdateExpression="SET edit_state = :r, final_rev = :f", ExpressionAttributeValues={":r": "READY", ":f": 2})
    again = apply(base_rev=2, ops=OPS[1:], quote=True)[1]["edit_quote"]
    assert again["credits"] == 4 and again["lines"][0]["quantity"] == 1                         # the first scene was paid with the first Publish: only the second counts now


def test_a_publish_of_a_plan_the_pricing_function_cannot_reach_goes_on_free_as_before(flow, monkeypatch):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    monkeypatch.setattr(edit_gate, "call", lambda payload: None)
    before = balance()
    status, body = apply(ops=OPS)
    assert status == 202 and "charged" not in body and balance() == before


# ======================================================================== the length rule through the editor
def test_an_edit_that_makes_the_video_too_long_is_refused_with_the_reason_in_two_languages(flow):
    plans.set_config({"edit_length_rule_on": True})
    long_text = " ".join(["words"] * 65)
    ops = [{"op": "insert", "after": "00000004", "narration": long_text, "scene": {"type": "title", "props": {"title": "More", "subtitle": "And more"}}},
           {"op": "insert", "after": "00000004", "narration": long_text, "scene": {"type": "title", "props": {"title": "Even more", "subtitle": "Again"}}}]
    status, body = apply(ops=ops, mode="preview")
    assert status == 400 and body["code"] == "edit_too_long" and "seconds" in body["message"] and body["limits"]["rule_on"] is True and body["rev"] == 1
    es_status, es = apply(ops=ops, mode="preview", locale="es")
    assert es_status == 400 and "segundos" in es["message"] and es["message"] != body["message"]
    assert row(flow)["rev"] == 1 and flow.started == []                                         # nothing was written
    shorter = [{"op": "delete", "id": "00000004"}]
    assert apply(ops=shorter, mode="preview")[0] == 202                                          # an edit that does not make it longer is always fine


def test_the_rule_with_pricing_on_lets_a_paid_video_grow_to_the_multiple_but_not_past_it(flow):
    plans.set_config({"edit_length_rule_on": True, "edit_pricing_on": True, "edit_max_multiple": 1.2, "edit_growth_floor_s": 0})
    long_text = " ".join(["words"] * 65)
    ops = [{"op": "insert", "after": "00000004", "narration": long_text, "scene": {"type": "title", "props": {"title": "More", "subtitle": "And more"}}}]
    assert apply(ops=ops, mode="final", quote=True)[0] == 400
    plans.set_config({"edit_length_rule_on": True, "edit_pricing_on": True, "edit_max_multiple": 4.0, "edit_growth_floor_s": 0, "ledger_on": True})
    status, body = apply(ops=ops, mode="final", quote=True)
    assert status == 200 and body["edit_quote"]["chargeable"] and [ln["key"] for ln in body["edit_quote"]["lines"]][0] == "edit_length"


def test_the_editors_plan_answer_gives_the_counters(flow):
    plans.set_config({"edit_length_rule_on": True})
    r = editor_get.handler({"pathParameters": {"user_id": USER, "video_id": VID}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}, None)
    body = json.loads(r["body"])
    s = body["limits"]["seconds"]
    assert r["statusCode"] == 200 and s["rule_on"] is True and s["pricing_on"] is False and 0 < s["now"] < s["allowed"] <= s["plan_max"] and s["original"] == s["published"] == s["now"] and s["by"] == "growth"
    assert body["limits"]["max_words"] == 70 and body["limits"]["min_words"] == 6
    assert [b["words"] for b in body["beats"]] == [len(b["narration"].split()) for b in body["beats"]] and all(b["words"] > 0 for b in body["beats"])


def test_a_stack_without_the_pricing_function_has_no_counters_and_no_new_behaviour(flow, monkeypatch):
    monkeypatch.delenv("EDIT_PRICING_FN")
    r = editor_get.handler({"pathParameters": {"user_id": USER, "video_id": VID}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}}, None)
    assert "seconds" not in json.loads(r["body"])["limits"] and flow.calls == []
    assert apply(ops=OPS)[0] == 202 and flow.calls == []


def test_the_launcher_serves_the_edit_ops_and_never_raises(flow):
    import sf_launcher
    out = sf_launcher.handler({"edit_op": "limits", "user_id": USER, "facts": {"now_s": 40, "published_s": 40, "original_s": 40}}, None)
    assert out["limits"]["allowed_s"] == 50.0 and out["limits"]["plan_max_s"] == 720.0
    assert sf_launcher.handler({"edit_op": "nope", "user_id": USER}, None) == {"error": "bad_request"}
    assert sf_launcher.handler({"edit_op": "limits"}, None) == {"error": "bad_request"}
