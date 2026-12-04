"""R533 (docs/ILLUSTRATIONS_REFUND_R533.md; owner 4 Dec 2026: "for anything you want to charge up front, you need to refund it if not generated").

The illustrations line of R521 is charged up front at the cap of 3; when the video is ready, floor(line x (3 - shown) / 3) comes back, once. Money first: the rule at every scale, the
count of what the finished video really shows, exactly once under replays, retries, resume, cancel and a concurrent cancel, never below zero, never for an account that paid nothing,
the ledger row of its own reason, the partial-return record a later full refund respects, the delivery words (EN/ES), the honest quote label, the margin report. Fake AWS (moto), no model
call, USD 0."""
import inspect
import json
import math
import os
import sys
import uuid
from decimal import Decimal

import pytest
from boto3.dynamodb.conditions import Key

from common import delivery, dropped_parts, edit_pricing, experimental_refund, illustrations_refund as ir, ledger, pictures_choice, plans, pricing_labels, stage_cancel, wallet
from tests.test_video_retry import USER, env  # noqa: F401  (the fixture)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture(autouse=True)
def _ledger_off(monkeypatch):
    monkeypatch.setenv("LEDGER_ON", "0")
    yield
    plans.set_config(None)


# ============================================================================================== the rule (pure)
def test_the_rule_at_the_app_scale_and_at_scale_one():
    assert [ir.due(10, k) for k in (0, 1, 2, 3)] == [10, 6, 3, 0]     # the app (x10): every unused slot comes back, rounded down
    assert [ir.due(1, k) for k in (0, 1, 2, 3)] == [1, 0, 0, 0]       # x1: the ledger's smallest unit is 1 credit: only a video with none shown gets it back
    assert ir.due(10, 7) == 0 and ir.due(10, -2) == 10 and ir.due(0, 0) == 0 and ir.due(None, 0) == 0


@pytest.mark.parametrize("scale", [1, 2, 5, 10, 100])
def test_what_is_kept_always_covers_the_pictures_shown_r358(scale):
    line = pictures_choice.illustration_ledger_credits(scale)
    for shown in range(0, ir.CAP + 1):
        kept = line - ir.due(line, shown)
        assert 0 <= ir.due(line, shown) <= line
        assert kept / scale * pictures_choice.USD_PER_CREDIT + 1e-9 >= shown * pictures_choice.ILLUSTRATION_USD   # never under the real cost of what the video shows


# ============================================================================================== what the finished video shows
def plan_with(*media):
    return {"beats": [{"id": f"b{i}", "scene": {"type": "image"}, "media": m} for i, m in enumerate(media)]}


def tl_with(*assets, gallery=()):
    scenes = [{"type": "image", "duration": 3, "props": {"asset": a}} for a in assets]
    if gallery:
        scenes.append({"type": "gallery", "duration": 4, "props": {"assets": list(gallery)}})
    return {"scenes": scenes}


def test_only_a_generated_picture_the_finished_video_still_shows_counts():
    plan = plan_with({"asset": "a1", "illustration": True, "illustration_made": True, "illustration_paid": True},   # generated and shown
                     {"asset": "a2", "illustration": True, "illustration_made": True, "illustration_paid": True},   # generated, then dropped by a guard (not in the timeline)
                     {"asset": "a3", "illustration": True},                                                        # a picture our catalog already had: free, not one
                     {"asset": "s4", "illustration_paid": True},                                                   # paid, rejected by the verifier: the stock photo stayed
                     {"gallery": [{"asset": "g1", "illustration_made": True}, {"asset": "g2"}]})                   # a gallery shot generated and shown
    got = ir.made_in_video(plan, tl_with("a1", "a3", "s4", gallery=("g1", "g2")))
    assert got == {"shown": 2, "generated": 4}
    assert ir.made_in_video(plan, tl_with("s4"))["shown"] == 0                                    # a replaced picture: the file is not shown, the slot comes back
    many = plan_with(*[{"asset": f"x{i}", "illustration_made": True} for i in range(5)])
    assert ir.made_in_video(many, tl_with(*[f"x{i}" for i in range(5)]))["shown"] == ir.CAP      # never above the cap the line was priced on
    assert ir.made_in_video({}, {}) == {"shown": 0, "generated": 0}


def test_the_engine_marks_generated_pictures_and_a_resumed_beat_keeps_the_mark():
    from engine import image_ondemand
    from engine.handlers import beat_handler, finalize_handler
    src = inspect.getsource(image_ondemand)
    assert src.count("job.made = True") == 2 and 'again.made = old.get("state") in ("done", "duplicate")' in src
    bsrc = inspect.getsource(beat_handler.make_photo)
    assert 'out["illustration_paid"] = True' in bsrc and 'out["illustration_made"] = True' in bsrc
    assert '"illustration_made", "illustration_paid"' in inspect.getsource(beat_handler.make_gallery)
    fsrc = inspect.getsource(finalize_handler.handler)
    assert "_illustrations_counts(video_id, tl)" in fsrc and fsrc.index("_illustrations_counts(") < fsrc.index('update_status(video_id, "COMPLETE"') < fsrc.index("_illustrations_refund(")


def test_a_resumed_beat_of_a_generated_picture_is_still_made(monkeypatch):
    from engine import clip_ondemand, image_ondemand

    class Store:
        def get(self, pk, sk):
            return {"state": "done", "clip_id": "cid1"}

    monkeypatch.setattr(image_ondemand.clip_config, "flag", lambda: True)
    monkeypatch.setattr(image_ondemand.cs, "current", lambda: Store())
    monkeypatch.setattr(image_ondemand, "current", lambda: object())
    monkeypatch.setattr(image_ondemand.clip_config, "config", lambda: {"image_video_cap": 3, "image_enabled": True, "master_enabled": True, "start_deadline_s": 99})
    monkeypatch.setattr(image_ondemand.ondemand, "entitlement", lambda ctx: "max")
    monkeypatch.setattr(image_ondemand.ondemand, "decision", lambda *a, **k: None)
    job = image_ondemand.begin(video_id="v", beat_id="b1", query="q", alt="", narration="", plan={}, ctx={"user_id": "u"})
    assert isinstance(job, clip_ondemand.Job) and job.clip_id == "cid1" and job.made is True
    monkeypatch.setattr(image_ondemand.cs, "current", lambda: type("S", (), {"get": lambda self, pk, sk: {"state": "library_hit", "clip_id": "cid2"}})())
    assert image_ondemand.begin(video_id="v", beat_id="b1", query="q", alt="", narration="", plan={}, ctx={"user_id": "u"}).made is False


def test_finalize_reads_nothing_for_a_video_without_the_line(monkeypatch):
    from engine.handlers import finalize_handler
    reads = []
    monkeypatch.setattr(finalize_handler, "get_video_item", lambda vid: {"video_id": vid, "plan_key": "p"})
    monkeypatch.setattr(finalize_handler.awsio, "get_json", lambda k: reads.append(k) or {})
    assert finalize_handler._illustrations_counts("v", {}) == {} and reads == []           # every other video: exactly as before
    monkeypatch.setattr(finalize_handler, "get_video_item", lambda vid: {"video_id": vid, "plan_key": "p", "illus_line": 10})
    monkeypatch.setattr(finalize_handler.awsio, "get_json", lambda k: plan_with({"asset": "a1", "illustration_made": True}))
    assert finalize_handler._illustrations_counts("v", tl_with("a1")) == {"illus_made": 1, "illus_generated": 1}
    monkeypatch.setattr(finalize_handler.awsio, "get_json", lambda k: 1 / 0)
    assert finalize_handler._illustrations_counts("v", {}) == {}                            # a failed read: no count, nothing is returned, the video is not lost


# ============================================================================================== the money (moto)
def funded(env, credits=40, line=10, made=0, charge=None, status="COMPLETE", **extra):  # noqa: F811
    """A Max video charged `credits` (the illustrations line inside), finished, with the engine's count."""
    wallet.balance(USER)
    wallet.give_credits(USER, 100)
    vid = str(uuid.uuid4())
    taken = charge if charge is not None else wallet.charge(USER, credits, movement=ledger.Movement("video", video_id=vid, quoted=credits, minutes=1, scale=plans.credit_scale()) if ledger.enabled() else None)
    item = {"video_id": vid, "user_id": USER, "prompt": "p", "status": status, "created_at": "2026-12-04T10:00:00Z", "title": "T", "credits_charged": credits, "charge": json.dumps(list(taken)),
            **({"illus_line": line} if line is not None else {}), **({"illus_made": made} if made is not None else {}), **extra}
    env.ddb.Table("Videos").put_item(Item=item)
    return vid


def row(env, vid):  # noqa: F811
    return env.ddb.Table("Videos").get_item(Key={"video_id": vid}, ConsistentRead=True)["Item"]


def bal():
    return wallet.balance(USER)["balance"]


@pytest.mark.parametrize("made,back", [(0, 10), (1, 6), (2, 3), (3, 0)])
def test_the_unused_part_comes_back_once_at_the_app_scale(env, made, back):  # noqa: F811
    vid = funded(env, made=made)
    before = bal()
    r = ir.settle(vid, USER)
    assert r["credits"] == back and r["state"] == ("returned" if back else "kept") and bal() - before == back
    it = row(env, vid)
    assert int(it["illus_refund_credits"]) == back and int(it["illus_refund_made"]) == made and int(it["illus_refund_line"]) == 10 and it.get("illus_refund_at")
    if back:
        assert int(it["parts_returned_n"]) == back and sum(x["n"] for x in json.loads(it["parts_returned_takes"])) == back
    else:
        assert "parts_returned_n" not in it
    again = ir.settle(vid, USER)                                                        # a second finalize, a Step Functions re-run, a double event
    assert again["credits"] == 0 and again["state"] == "already" and bal() - before == back


@pytest.mark.parametrize("made,back", [(0, 1), (1, 0), (2, 0), (3, 0)])
def test_at_scale_one_only_a_video_with_none_shown_gets_the_credit(env, made, back):  # noqa: F811
    vid = funded(env, credits=3, line=1, made=made)
    before = bal()
    assert ir.settle(vid, USER)["credits"] == back and bal() - before == back


def test_nothing_without_the_line_without_a_count_or_before_the_video_is_finished(env):  # noqa: F811
    for kw in ({"line": None}, {"line": 0}, {"made": None}, {"status": "STARTED_PROCESSING"}, {"status": "FAILED"}):
        vid = funded(env, **kw)
        before = bal()
        assert ir.settle(vid, USER) == {"credits": 0, "state": "none"} and bal() == before
        assert "illus_refund_at" not in row(env, vid)                                  # knob off, own media (no line), an old engine (no count), not finished: no mark either
    vid = funded(env)
    assert ir.settle(vid, "someone-else")["state"] == "none" and "illus_refund_at" not in row(env, vid)   # only the video's own owner


def test_an_account_that_paid_nothing_gets_nothing(env):  # noqa: F811
    vid = funded(env, charge=[])                                                        # unlimited / test account: the charge is empty (R358: test cost)
    before = bal()
    assert ir.settle(vid, USER)["state"] == "none" and bal() == before


def test_a_failed_or_cancelled_video_already_got_everything_and_wins(env):  # noqa: F811
    vid = funded(env, credits=40, made=0)
    before = bal()
    assert wallet.refund_video(row(env, vid), reason="cancelled") == 40                 # the full refund path first (a cancel, a failure)
    assert ir.settle(vid, USER)["state"] == "none" and bal() - before == 40             # never the line twice


def test_returned_first_then_a_full_refund_returns_only_the_rest(env):  # noqa: F811
    vid = funded(env, credits=40, made=1)
    before = bal()
    assert ir.settle(vid, USER)["credits"] == 6
    assert wallet.refund_video(row(env, vid), reason="failed") == 34                    # the later full refund respects the partial-return record
    assert bal() - before == 40                                                         # in total exactly the charge, never more
    it = row(env, vid)
    assert sum(int(x["n"]) for x in experimental_refund.returnable(it)) == 34           # the goodwill refund would see the same rest
    assert stage_cancel.net_charged({**it, "credits_charged": 40}) == 34


def test_a_cancel_that_lands_between_the_read_and_the_write_wins(env, monkeypatch):  # noqa: F811
    vid = funded(env, credits=40, made=0)
    stale = dict(row(env, vid))
    before = bal()
    assert wallet.refund_video(row(env, vid), reason="cancelled") == 40                 # the cancel commits after settle read the row
    reads = iter([stale])
    real = ir._item
    monkeypatch.setattr(ir, "_item", lambda v: next(reads, None) or real(v))
    r = ir.settle(vid, USER)
    assert r["credits"] == 0 and r["state"] == "none" and bal() - before == 40         # the transaction's condition refused it; the second read saw `refunded`
    assert "illus_refund_at" not in row(env, vid)


def test_a_partial_return_already_on_the_row_is_merged_and_never_returned_twice(env):  # noqa: F811
    vid = funded(env, credits=40, made=0)
    it = row(env, vid)
    takes = dropped_parts.take_from(json.loads(it["charge"]), 5)
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET parts_returned_n = :n, parts_returned_takes = :t",
                                        ExpressionAttributeValues={":n": 5, ":t": json.dumps(takes)})
    before = bal()
    assert ir.settle(vid, USER)["credits"] == 10
    it = row(env, vid)
    assert int(it["parts_returned_n"]) == 15 and sum(x["n"] for x in json.loads(it["parts_returned_takes"])) == 15
    assert wallet.refund_video(it, reason="failed") == 25 and bal() - before == 35     # 5 came back before this test's balance read: 10 + 25 here, 40 in all


def test_never_more_than_the_attempt_still_holds(env):  # noqa: F811
    vid = funded(env, credits=4, line=10, made=0)                                       # a quoted price that fell below the line (Create keeps the line <= the charge; belt and braces here)
    before = bal()
    assert ir.settle(vid, USER)["credits"] == 4 and bal() - before == 4
    assert wallet.refund_video(row(env, vid)) == 0                                      # nothing is left to return: never below zero


def test_plan_and_bought_credits_the_line_comes_back_to_the_longest_living_bucket(env):  # noqa: F811
    from common import entitlements  # noqa: F401
    wallet.balance(USER)
    wallet.give_credits(USER, 30)                                                       # bought (never expire)
    t = env.ddb.Table("Wallet")
    plan_b = wallet._bucket(USER, "plan", 20, int(__import__("time").time()) + 20 * 86400, __import__("time").time(), name="max")
    t.put_item(Item=plan_b)
    vid = str(uuid.uuid4())
    taken = wallet.charge(USER, 40)                                                     # soonest-expiring first: the plan credits, then bought
    kinds = {x["sk"].split("#")[2]: x["n"] for x in taken}
    assert kinds.get("plan") and kinds.get("paid")
    env.ddb.Table("Videos").put_item(Item={"video_id": vid, "user_id": USER, "status": "COMPLETE", "credits_charged": 40, "charge": json.dumps(list(taken)), "illus_line": 10, "illus_made": 0,
                                           "pay_rules": "v3", "grace": {"state": "started", "until": Decimal("1"), "started_at": Decimal("1"), "seconds": 10}})   # with a grace window that passed
    assert ir.settle(vid, USER)["credits"] == 10
    back = json.loads(row(env, vid)["parts_returned_takes"])
    assert [x["sk"].split("#")[2] for x in back] == ["paid"]                            # the bought bucket (it lives longest) gets it back


def test_a_retry_pays_the_line_again_only_where_it_is_charged_again(env):  # noqa: F811
    assert ir.line_of_attempt({"illus_line": 10}) == 10
    assert ir.line_of_attempt({"illus_line": 10, "retries": 1, "credits_charged": 30}) == 0                                   # v1 row: "Try again" charges the length only
    assert ir.line_of_attempt({"illus_line": 10, "retries": 1, "credits_charged": 30, "pricing_model": "v2", "credit_scale": 10}, scale_now=10) == 10
    assert ir.line_of_attempt({"illus_line": 1, "retries": 2, "credits_charged": 3, "price_look": "real", "credit_scale": 1}, scale_now=10) == 10   # rescaled like quote_api.retry_credits
    import quote_api
    for it in ({"pricing_model": "v2", "credits_charged": 3}, {"price_look": "real", "credits_charged": 3}, {"credits_charged": 3}, {"reuse_kind": "shape", "credits_charged": 3}):
        repaid = quote_api.retry_credits(it, 1.0, None, plans.clean_config({})) == 3
        assert ir._repays(it) is repaid                                                 # the same rule as the retry's own price
    vid = funded(env, credits=40, made=0, retries=1)                                    # a v1 retry finished: no line in its charge, nothing returned
    assert ir.settle(vid, USER)["state"] == "none"
    vid = funded(env, credits=40, made=0, retries=1, pricing_model="v2", credit_scale=1)
    plans.set_config({"credit_scale": 1})
    assert ir.settle(vid, USER)["credits"] == 10


def test_a_new_attempt_starts_without_the_last_attempts_marks():
    import video_retry
    for a in ("illus_made", "illus_generated", "illus_refund_at", "illus_refund_credits", "illus_refund_made", "illus_refund_line", "parts_returned_n", "parts_returned_takes"):
        assert a in video_retry.STALE_ATTRS
    assert "illus_line" not in video_retry.STALE_ATTRS                                   # the line is the video's price, kept for the next attempt


def test_the_edit_op_settles_once_for_the_owner(env):  # noqa: F811
    vid = funded(env, made=2)
    before = bal()
    assert edit_pricing.handle({"edit_op": "illustrations_refund", "user_id": "intruder", "video_id": vid}) == {"refunded": 0, "state": "none"}
    assert edit_pricing.handle({"edit_op": "illustrations_refund", "user_id": USER, "video_id": vid}) == {"refunded": 3, "state": "returned"}
    assert edit_pricing.handle({"edit_op": "illustrations_refund", "user_id": USER, "video_id": vid}) == {"refunded": 0, "state": "already"}
    assert bal() - before == 3


def test_settle_never_raises(env, monkeypatch):  # noqa: F811
    vid = funded(env, made=0)
    monkeypatch.setattr(ir.wallet, "_tx", lambda items: 1 / 0)
    before = bal()
    assert ir.settle(vid, USER) == {"credits": 0, "state": "failed"} and bal() == before and "illus_refund_at" not in row(env, vid)   # nothing half-done: it can be settled again


# ============================================================================================== the ledger
def test_the_ledger_gets_one_return_row_of_its_own_reason(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LEDGER_ON", "1")
    vid = funded(env, credits=40, made=1)
    before = bal()
    assert ir.settle(vid, USER)["credits"] == 6 and ir.settle(vid, USER)["state"] == "already" and bal() - before == 6
    t = env.ddb.Table("Wallet")
    rows = [ledger.decode_row(i) for i in t.query(KeyConditionExpression=Key("user_id").eq(USER) & Key("sk").begins_with("L#"))["Items"]]
    rets = [r for r in rows if r["type"] == "return"]
    assert len(rets) == 1 and rets[0]["reason"] == "illustrations_unused" and rets[0]["credits"] == 6 and rets[0]["mid"] == f"r-c-{vid}-i"
    ch = [r for r in rows if r["type"] == "charge" and r.get("video_id") == vid][0]
    assert ch["returned"] == 6 and ch["status"] not in ("returned", "stopped") and ch["rets"][0]["reason"] == "illustrations_unused"   # the video is still made
    day = [ledger.decode_row(i) for i in t.query(KeyConditionExpression=Key("user_id").eq(USER) & Key("sk").begins_with("D#"))["Items"]]
    assert sum(int(d.get("videos", 0)) for d in day) == 1                               # still counted as a video made


def test_the_reason_has_words_in_both_languages():
    assert "illustrations_unused" in ledger.RETURN_REASONS and "illustrations_unused" not in ledger.FULL_REASONS + ledger.STOP_REASONS + ledger.GOODWILL_REASONS
    assert pricing_labels.EN["credits.reason.illustrations_unused"] and pricing_labels.ES["credits.reason.illustrations_unused"]


# ============================================================================================== what the person reads
def test_the_quote_line_says_the_unused_ones_come_back():
    assert "returned" in pricing_labels.EN["credits.line.illustrations"] and "devuelven" in pricing_labels.ES["credits.line.illustrations"]


def test_the_delivery_record_says_it_in_plain_words():
    item = {"status": "COMPLETE", "illus_refund_at": 1, "illus_refund_credits": 10, "illus_refund_made": 0}
    en = delivery.view(item, "en")["delivery"]
    assert en[-1]["line"] == "We did not need the drawn pictures, so 10 credits came back to your balance." and en[-1]["title"] == "Drawn pictures"
    es = delivery.view(item, "es")["delivery"]
    assert es[-1]["line"] == "No necesitamos las ilustraciones, así que te devolvimos 10 créditos." and es[-1]["title"] == "Ilustraciones"
    part = delivery.view({**item, "illus_refund_credits": 3, "illus_refund_made": 2}, "en")["delivery"][-1]["line"]
    assert part == "Your video shows 2 of the drawn pictures; the unused part, 3 credits, came back to your balance."
    one = delivery.view({**item, "illus_refund_credits": 1}, "en")["delivery"][-1]["line"]
    assert one == "We did not need the drawn pictures, so 1 credit came back to your balance."
    for loc in ("ko", "ja"):                                                             # the machine-translated locales say it too (never an empty row)
        got = delivery.view({**item, "illus_refund_credits": 6, "illus_refund_made": 1}, loc)["delivery"][-1]
        assert "6" in got["line"] and "1" in got["line"] and got["title"] == {"ko": "일러스트", "ja": "イラスト"}[loc]
        assert pricing_labels.labels()[loc]["credits.reason.illustrations_unused"]
    assert delivery.view({**item, "illus_refund_credits": 0}, "en") == {}                # nothing came back: nothing to say
    assert delivery.view({**item, "status": "MAKING"}, "en") == {}
    assert delivery.view(item, "en")["delivery_state"] == "as_asked"                     # information, never "adapted" by itself


# ============================================================================================== the margin report
def test_the_margin_report_takes_the_returned_part_off_the_line_and_the_revenue():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import margin_report as mr
    rows = [{"status": "COMPLETE", "credit_scale": 10, "credits_charged": 30, "illus_line": 10, "illus_made": m, "illus_generated": g, "illus_refund_credits": ir.due(10, m)}
            for m, g in ((0, 0), (1, 1), (2, 2), (3, 3))]
    got = mr.illustrations_line(rows)["net"]
    assert got["videos"] == 4 and got["returned_videos"] == 3 and abs(got["charged_credits"] - 4.0) < 1e-9 and abs(got["returned_credits"] - 1.9) < 1e-9
    assert abs(got["cost_usd"] - 0.30) < 1e-9 and abs(got["net_usd"] - 0.315) < 1e-9 and got["net_verdict"] == "ok"   # kept 2.1 credits = USD 0.315 against 0.30 of generations
    assert mr.facts(rows[0])["charged"] == pytest.approx(2.0)                            # 30 - 10 returned, at x10
    waste = [{"status": "COMPLETE", "credit_scale": 10, "illus_line": 10, "illus_made": 0, "illus_generated": 3, "illus_refund_credits": 10}]
    assert mr.illustrations_line(waste)["net"]["net_verdict"].startswith("OVER")        # generated, none shown: the cost stays ours (the owner's decision in the doc)
    assert mr.illustrations_line([])["net"]["net_verdict"] == "no data"
    assert all(k in mr.PROJECTION for k in ("illus_line", "illus_made", "illus_generated", "illus_refund_credits"))


# ============================================================================================== Create keeps the line on the row
def test_create_keeps_the_line_in_ledger_credits():
    src = inspect.getsource(sys.modules["sf_launcher"]) if "sf_launcher" in sys.modules else open(os.path.join(ROOT, "lambdas", "sf_launcher.py")).read()
    assert 'price_row["illus_line"] = min(int(credits), quote_api.dub_ledger(pictures_ref, plans.credit_scale(pcfg)))' in src
    import quote_api
    assert [quote_api.dub_ledger(10, s) for s in (1, 10)] == [1, 10]                     # the same unit as the quote's line (quote_api.with_illustrations)


def test_create_on_a_max_account_keeps_the_line_and_the_knob_off_keeps_none(aws, monkeypatch):
    """The real launcher (moto): a Max account, knob on, a real-look request: the row keeps `illus_line` = the quote's line in ledger credits; knob off: no line, no field."""
    import time as _t
    from tests.test_hardening import _FakeSfn
    from tests.test_plans import give_plan
    from tests.test_quote_api import A, create, funded as fund, quote, row
    import sf_launcher
    monkeypatch.setattr(sf_launcher, "_sfn", _FakeSfn())
    monkeypatch.setattr(sf_launcher, "_dynamodb", aws)
    for name, key in (("Entitlements", "user_id"), ("FreeClaims", "pk")):
        aws.create_table(TableName=name, KeySchema=[{"AttributeName": key, "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    for k, v in (("PLANS_ENABLED", "1"), ("ENTITLEMENTS_TABLE", "Entitlements"), ("FREE_CLAIMS_TABLE", "FreeClaims"), ("PLANS_REQUIRE_DEVICE_PROOF_DEFAULT", "0"), ("DUPLICATE_WINDOW_S", "0")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("PLANS_CONFIG_PARAM", raising=False)
    from common import deletion
    deletion.set_key(b"k" * 32)
    monkeypatch.setattr(deletion, "_KEY", b"k" * 32, raising=False)
    give_plan(A, "max", now=_t.time())
    fund(A, 500)
    plans.set_config({"pictures_choice_on": True, "credit_scale": 10})
    st, q = quote(sf_launcher, look="real")
    assert st == 200, q
    line = [x for x in q.get("credits_lines") or [] if x.get("key") == "illustrations"]
    assert line and int(line[0]["credits"]) == 10, (q.get("credits_lines"), q.get("pictures"))
    st, made = create(sf_launcher, look="real", price_token=q.get("price_token"))
    assert st == 202, made
    r = row(sf_launcher, made["video_id"])
    assert int(r["illus_line"]) == 10 and int(r["credits_charged"]) == int(q["credits"])
    plans.set_config({"pictures_choice_on": False, "credit_scale": 10})
    st, made = create(sf_launcher, look="real")
    assert st == 202, made
    assert "illus_line" not in row(sf_launcher, made["video_id"])
