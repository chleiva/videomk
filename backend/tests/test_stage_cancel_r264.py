"""R264: cancel = pay for the work that has started (common/stage_cancel.py, docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md section 4). Shares per stage from measured cost, the render counted per chunk, the preview and its
token, 409 `cancel_changed`, failures on our side refunded in full as ever, a dropped long video's line returned, ledger rows and the receipt. Rows made with `grace` (pay_rules v3) and the knob `cancel_policy` staged only:
every other row, and every released app, still gets the whole charge back. Moto and pure: no model, no AWS."""
import json
import math
import time
from decimal import Decimal

import pytest

from common import deletion, dropped_parts, i18n, ledger, plans, stage_cancel, wallet
from generate_video.handlers import mark_failed_handler
from tests.test_ledger_flow_r262 import rows  # noqa: F401
from tests.test_video_cancel_delete import CANCEL, _body, _cancel, _item, _video, stops  # noqa: F401  (fixtures)
from tests.test_video_retry import USER, _event, env  # noqa: F401  (the fixture)

STAGED = {"cancel_policy": "staged"}


@pytest.fixture(autouse=True)
def clean(env):  # noqa: F811
    deletion.set_key(b"k" * 32)
    plans.set_config(dict(STAGED))
    wallet.balance(USER)
    wallet.give_credits(USER, 500)   # the rows below are charged from the person's real wallet
    yield
    plans.set_config(None)
    deletion.set_key(None)


def video36(env, minutes=3.0, four_k=False, parts="video=30,attachments=6", credits=36, **extra):  # noqa: F811
    """The design's example: a 3 minute 1080p video with 60 photos = 36 credits (6 for watching the photos, 30 for the video), made with `grace` (pay_rules v3), past its window."""
    opts = {"target_minutes": minutes, **({"resolution": "2160p"} if four_k else {})}
    extra.setdefault("grace", {"state": "started", "until": Decimal("1"), "started_at": Decimal("1"), "seconds": 10})
    return _video(env, "STARTED_PROCESSING", credits=credits, pay_rules="v3", price_parts=parts, request_json=json.dumps({"options": opts, "library_media": []}), **extra)


def ledgered(env, vid, credits):  # noqa: F811
    """The helper charged the wallet without a ledger row: take the same credits again WITH one, as Create does, and point the row at the new charge."""
    wallet.refund(USER, json.loads(_item(env, vid)["charge"]))
    taken = wallet.charge(USER, credits, movement=ledger.Movement("video", video_id=vid, quoted=credits, minutes=1, scale=1))
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET #c = :c", ExpressionAttributeNames={"#c": "charge"}, ExpressionAttributeValues={":c": json.dumps(taken)})


def stamp(env, vid, **attrs):  # noqa: F811
    sets, names, vals = [], {}, {}
    for i, (k, v) in enumerate(attrs.items()):
        names[f"#a{i}"], vals[f":v{i}"] = k, v
        sets.append(f"#a{i} = :v{i}")
    env.ddb.Table("Videos").update_item(Key={"video_id": vid}, UpdateExpression="SET " + ", ".join(sets), ExpressionAttributeNames=names, ExpressionAttributeValues=vals)


def preview(env, vid, **kw):  # noqa: F811
    ev = _event(vid, resource=CANCEL, **kw)
    ev["body"] = json.dumps({"preview": True})
    r = env.sl.handler(ev, None)
    assert r["statusCode"] == 200
    return _body(r)


def cancel_with(env, vid, body=None, **kw):  # noqa: F811
    ev = _event(vid, resource=CANCEL, **kw)
    ev["body"] = json.dumps(body) if body is not None else None
    return env.sl.handler(ev, None)


# ============================================================ the table of shares and the design's example
def test_the_shares_add_up_and_the_classes_follow_resolution_and_minutes():
    assert all(abs(sum(v) - 100) < 1e-9 for v in stage_cancel.DEFAULT_SHARES.values())
    cls = lambda minutes, k: stage_cancel.share_class({"request_json": json.dumps({"options": {"target_minutes": minutes, **({"resolution": "2160p"} if k else {})}})})   # noqa: E731
    assert [cls(m, False) for m in (0.25, 1, 1.01, 3, 3.5, 12)] == ["hd_1", "hd_1", "hd_3", "hd_3", "hd_4", "hd_4"]
    assert [cls(m, True) for m in (0.25, 1, 3, 3.01, 12)] == ["4k_3", "4k_3", "4k_3", "4k_4", "4k_4"]
    assert stage_cancel.share_class({}) == "hd_3"


def test_what_a_stop_returns_at_each_stage_of_the_design_example(env):  # noqa: F811
    """36 credits: watching 6, then the 30 split 15 / 4.5 / 10.5 over 6 render chunks (the doc's section 4.1): 30, 15, 10, 8, 1, 0 back."""
    vid = video36(env)
    seen = []

    def now():
        p = preview(env, vid)
        seen.append((p["stage"], p["returns_credits"], p["keeps_credits"]))
        return p
    assert now()["of_credits"] == 36                                                      # the work has just started (the window is over): the photos are being read
    stamp(env, vid, making_p0=Decimal("100"), status="PLOT_CREATION")
    now()
    stamp(env, vid, making_p1=Decimal("200"), status="ASSETS_CREATION", making_plan="{}")
    now()
    stamp(env, vid, making_rn=6)
    now()                                                                                  # the timeline said 6 chunks: the concurrency (32) puts all 6 in flight at once without the start stamps
    stamp(env, vid, making_rs={0, 1, 2, 3, 4, 5}, making_rd={0, 1})
    now()
    assert seen[0] == ("watching", 30, 6) and seen[1] == ("writing", 15, 21) and seen[2] == ("voices", 10, 26) and seen[3][1:] == (0, 36)
    # with the start stamps of the chunks the render is counted chunk by chunk
    vid = video36(env)
    stamp(env, vid, making_p0=Decimal("100"), making_p1=Decimal("200"), status="ASSETS_CREATION", making_plan="{}", making_rn=6)
    got = []
    for started in ({0}, {0, 1, 2, 3, 4}, {0, 1, 2, 3, 4, 5}):
        stamp(env, vid, making_rs=started)
        p = preview(env, vid)
        got.append((len(started), p["returns_credits"]))
    assert got == [(1, 8), (5, 1), (6, 0)]                                                 # chunk 1 started: 8 of 36 back; chunk 5 of 6 started: 1 back; chunk 6: nothing
    stamp(env, vid, making_f0=Decimal("300"), making_step="finish")
    assert preview(env, vid)["stage"] == "finishing" and preview(env, vid)["returns_credits"] == 0


def test_the_render_is_due_chunk_by_chunk_and_the_numbers_only_fall(env):  # noqa: F811
    vid = video36(env, minutes=12, parts="video=100,attachments=0", credits=100)
    stamp(env, vid, making_p0=Decimal("1"), making_p1=Decimal("2"), status="ASSETS_CREATION", making_plan="{}", making_rn=40)
    last, returns = None, []
    for k in range(0, 41, 8):
        stamp(env, vid, making_rs=set(range(k)) or {0})
        r = preview(env, vid)["returns_credits"]
        returns.append(r)
        assert last is None or r <= last
        last = r
    assert returns[0] > returns[-1] == 0 and len(returns) == 6


@pytest.mark.parametrize("cls,minutes,four_k,expected", [("hd_1", 1, False, [60, 15, 25]), ("hd_3", 3, False, [50, 15, 35]), ("hd_4", 6, False, [35, 15, 50]), ("4k_3", 2, True, [35, 5, 60]), ("4k_4", 6, True, [10, 5, 85])])
def test_every_class_returns_the_measured_shares_at_each_stage(env, cls, minutes, four_k, expected):  # noqa: F811
    vid = video36(env, minutes=minutes, four_k=four_k, parts="video=100", credits=100)
    assert stage_cancel.share_class(_item(env, vid)) == cls
    stamp(env, vid, making_p0=Decimal("1"), status="PLOT_CREATION")
    assert preview(env, vid)["returns_credits"] == 100 - expected[0]                       # writing started: its share is due
    stamp(env, vid, making_p1=Decimal("2"), status="ASSETS_CREATION", making_plan="{}")
    assert preview(env, vid)["returns_credits"] == 100 - expected[0] - expected[1]         # voices and pictures started
    stamp(env, vid, making_rn=4, making_rs={0, 1, 2, 3})
    assert preview(env, vid)["returns_credits"] == 0


def test_the_knob_overrides_the_shares_of_a_class_and_refuses_a_bad_table():
    cfg = plans.clean_config({"cancel_stage_shares": {"hd_1": [10, 10, 80]}})
    assert cfg["cancel_stage_shares"] == {"hd_1": [10.0, 10.0, 80.0]} and stage_cancel.shares_for("hd_1", cfg) == [10.0, 10.0, 80.0] and stage_cancel.shares_for("hd_3", cfg) == [50.0, 15.0, 35.0]
    assert plans._coerce("cancel_stage_shares", json.dumps({"4k_3": [1, 1, 2]})) == {"4k_3": [25.0, 25.0, 50.0]}   # the admin script passes a JSON string; the shares are scaled to 100
    for bad in ({"nope": [1, 2, 3]}, {"hd_1": [1, 2]}, {"hd_1": [0, 0, 0]}, {"hd_1": [1, -1, 3]}, [1]):
        with pytest.raises(ValueError):
            plans._coerce("cancel_stage_shares", bad)
    assert plans._coerce("cancel_policy", "staged") == "staged"
    with pytest.raises(ValueError):
        plans._coerce("cancel_policy", "half")


# ============================================================ the sentence, in two languages
def test_the_sentence_says_how_close_it_is_and_what_stopping_returns(env):  # noqa: F811
    assert stage_cancel.line(1, 36, 2, False, False, "en") == "About 2 min from done. Stopping now returns 1 of 36 credits."
    assert stage_cancel.line(12, 36, None, False, False, "en") == "Stopping now returns 12 of 36 credits."
    assert stage_cancel.line(0, 36, 1, False, False, "en") == "About 1 min from done. Stopping now returns nothing."
    assert stage_cancel.line(8, 36, None, True, False, "en") == "Almost done. Stopping now returns 8 of 36 credits."
    assert stage_cancel.line(36, 36, None, False, True, "en") == "Nothing has started yet. Stopping returns all 36 credits."
    assert stage_cancel.line(1, 36, 2, False, False, "es") == "Faltan unos 2 min. Detenerlo ahora devuelve 1 de 36 créditos."
    assert stage_cancel.line(0, 36, 1, False, False, "es") == "Faltan unos 1 min. Detenerlo ahora no devuelve nada."
    assert i18n.t("cancel.sheet.stop", "es", returns=15) == "Detener y recuperar 15" and i18n.t("cancel.sheet.keep", "en") == "Keep making"
    vid = video36(env)
    stamp(env, vid, making_p0=Decimal("100"), status="PLOT_CREATION")
    p = preview(env, vid)
    assert p["line"].endswith("Stopping now returns 15 of 36 credits.") and p["staged"] is True and p["window"] is False and [s["key"] for s in p["stages"]] == ["watching", "writing", "voices", "making"]


# ============================================================ the token and 409 cancel_changed
def test_a_cancel_with_the_token_keeps_exactly_what_was_shown_and_returns_the_rest(env, stops):  # noqa: F811
    plans.set_config({**STAGED, "ledger_on": True})
    vid = video36(env)
    stamp(env, vid, making_p0=Decimal("100"), status="PLOT_CREATION")
    p = preview(env, vid)
    before = wallet.balance(USER)["balance"]
    r = cancel_with(env, vid, {"token": p["token"]})
    b = _body(r)
    assert r["statusCode"] == 200 and b["refunded"] == 15 and b["kept"] == 21 and b["status"] == "CANCELLED"
    it = _item(env, vid)
    assert int(it["kept_credits"]) == 21 and it["cancel_reason"] == "user" and it["refunded"] is True and wallet.balance(USER)["balance"] == before + 15
    d = json.loads(it["cancel_detail"])
    assert d["kind"] == "staged" and d["kept"] == 21 and d["returned"] == 15 and d["of"] == 36 and d["stage"] == "writing" and [s["key"] for s in d["stages"]] == ["watching", "writing", "voices", "making"]
    ch = ledger.find_charge(USER, f"c-{vid}") if ledger.enabled() else None
    assert _body(cancel_with(env, vid, {"token": p["token"]}))["refunded"] == 0          # a second tap returns nothing more


def test_a_stage_that_starts_after_the_sheet_was_drawn_answers_409_with_the_new_number(env, stops):  # noqa: F811
    vid = video36(env)
    stamp(env, vid, making_p0=Decimal("100"), status="PLOT_CREATION")
    p = preview(env, vid)
    assert p["returns_credits"] == 15
    stamp(env, vid, making_p1=Decimal("200"), status="ASSETS_CREATION", making_plan="{}")      # the voices began while the person was reading
    before = wallet.balance(USER)["balance"]
    r = cancel_with(env, vid, {"token": p["token"]})
    b = _body(r)
    assert r["statusCode"] == 409 and b["code"] == "cancel_changed" and b["preview"]["returns_credits"] == 10 and b["preview"]["stage"] == "voices" and b["preview"]["token"] != p["token"]
    assert _item(env, vid)["status"] != "CANCELLED" and wallet.balance(USER)["balance"] == before and stops == []    # nothing happened
    r2 = cancel_with(env, vid, {"token": b["preview"]["token"]})
    assert r2["statusCode"] == 200 and _body(r2)["refunded"] == 10


@pytest.mark.parametrize("how", ["none", "garbage", "other_video", "other_attempt", "tampered"])
def test_a_missing_or_wrong_token_never_cancels_a_staged_row(env, stops, how):  # noqa: F811
    vid = video36(env)
    other = video36(env)
    stamp(env, vid, making_p0=Decimal("100"), status="PLOT_CREATION")
    tok = {"none": None, "garbage": "x.y.z", "other_video": preview(env, other)["token"], "other_attempt": None, "tampered": None}[how]
    good = preview(env, vid)["token"]
    if how == "tampered":
        head, payload, sig = good.split(".")
        tok = f"{head}.{payload}.{sig[::-1]}"
    if how == "other_attempt":
        stamp(env, vid, retries=1)
        tok = good
    r = cancel_with(env, vid, {"token": tok} if tok else None)
    assert r["statusCode"] == 409 and _body(r)["code"] == "cancel_changed" and "returns_credits" in _body(r)["preview"]
    assert _item(env, vid)["status"] in ("PLOT_CREATION",) and stops == []


def test_a_token_of_another_account_does_not_work(env, stops):  # noqa: F811
    vid = video36(env)
    tok = preview(env, vid)["token"]
    wallet.balance("u2")
    r = cancel_with(env, vid, {"token": tok}, user="u2")
    assert r["statusCode"] == 404


# ============================================================ who it applies to
def test_a_row_without_the_v3_stamp_gets_everything_back_whatever_the_knob_says(env, stops):  # noqa: F811
    vid = _video(env, "ASSETS_CREATION", credits=4, c_render=Decimal("0.5"), making_p0=Decimal("1"))
    p = preview(env, vid)
    assert p["returns_credits"] == 4 and p["staged"] is False and p["keeps_credits"] == 0
    r = cancel_with(env, vid)                                                              # an old app sends no body and no token
    assert _body(r)["refunded"] == 4 and "kept" not in _body(r)


def test_a_v3_row_with_the_policy_left_on_full_returns_everything_and_asks_for_no_token(env, stops):  # noqa: F811
    plans.set_config({"cancel_policy": "full"})
    vid = video36(env)
    stamp(env, vid, making_p0=Decimal("100"), making_p1=Decimal("200"), status="ASSETS_CREATION", making_plan="{}", making_rn=3, making_rs={0, 1, 2})
    assert preview(env, vid)["returns_credits"] == 36
    assert _body(cancel_with(env, vid))["refunded"] == 36


def test_nothing_is_kept_for_a_video_that_has_not_started_anything_paid(env, stops):  # noqa: F811
    vid = video36(env, grace={"state": "counting", "until": Decimal(str(time.time() + 30)), "seconds": 10}, parts="video=30,attachments=6")
    p = preview(env, vid)
    assert p["window"] is True and p["returns_credits"] == 36 and p["keeps_credits"] == 0 and p["stage"] == "window"
    assert _body(cancel_with(env, vid))["refunded"] == 36


# ============================================================ failures on our side are never charged
def test_a_failure_returns_the_whole_charge_whatever_stage_it_reached(env):  # noqa: F811
    vid = video36(env)
    stamp(env, vid, making_p0=Decimal("100"), making_p1=Decimal("200"), status="ASSETS_CREATION", making_plan="{}", making_rn=6, making_rs={0, 1, 2, 3, 4})
    before = wallet.balance(USER)["balance"]
    mark_failed_handler.handler({"video_id": vid, "error": {"Error": "States.TaskFailed", "Cause": "x"}}, None)
    assert wallet.balance(USER)["balance"] == before + 36 and _item(env, vid)["refunded"] is True and "kept_credits" not in _item(env, vid)


def test_a_try_again_after_a_stop_is_a_new_attempt_with_its_own_preview(env, stops):  # noqa: F811
    vid = video36(env)
    stamp(env, vid, making_p0=Decimal("100"), status="PLOT_CREATION")
    old = preview(env, vid)["token"]
    assert _body(cancel_with(env, vid, {"token": old}))["status"] == "CANCELLED"
    # the retry route clears `refunded`, the window and the stage stamps (tests/test_video_retry.py); the token of attempt 0 is bound to that attempt
    assert stage_cancel.token_keep({**_item(env, vid), "retries": 1}, old, deletion.mac)[0] is None
    assert stage_cancel.token_keep(_item(env, vid), old, deletion.mac)[0] == 21


# ============================================================ a dropped long video returns its line
def test_a_long_video_the_engine_drops_returns_its_own_line_once_and_the_stop_returns_only_the_rest(env, stops):  # noqa: F811
    plans.set_config({**STAGED, "ledger_on": True})
    vid = video36(env, parts="video=20,long_sources=10,attachments=6", price_sources=json.dumps({"lib-a": 6.0, "lib-b": 4.0}))
    ledgered(env, vid, 36)
    before = wallet.balance(USER)["balance"]
    assert dropped_parts.return_dropped(vid, ["lib-a"]) == 6
    assert dropped_parts.return_dropped(vid, ["lib-a", "lib-b"]) == 0                       # once per attempt
    assert wallet.balance(USER)["balance"] == before + 6
    it = _item(env, vid)
    assert int(it["parts_returned_n"]) == 6 and "refunded" not in it
    ch = ledger.find_charge(USER, f"c-{vid}")
    assert int(ch["returned"]) == 6 and ch["rets"][0]["reason"] == "part_dropped" and ch["status"] != "returned"      # the video is still being made: the charge stays open
    p = preview(env, vid)
    assert p["of_credits"] == 30 and p["keeps_credits"] == 10 and p["returns_credits"] == 20       # watching is due: the other source 4 + the photos 6 = 10 (the dropped one's 6 is not); writing has not started
    plans.set_config({"cancel_policy": "full", "ledger_on": True})
    r = cancel_with(env, vid)
    assert _body(r)["refunded"] == 30                                                           # not 36: the 6 that already came back are not returned twice
    assert wallet.balance(USER)["balance"] == before + 36


def test_a_row_that_knows_no_split_returns_nothing_for_a_drop(env):  # noqa: F811
    vid = video36(env)
    assert dropped_parts.return_dropped(vid, ["lib-a"]) == 0 and dropped_parts.return_dropped("no-such-video", ["x"]) == 0 and dropped_parts.return_dropped(vid, []) == 0
    assert dropped_parts.amount({"price_sources": json.dumps({"a": 0.3, "b": 0.3})}, ["a", "b", "a"]) == 0     # rounded down: never more than they paid for


def test_the_engine_note_of_a_dropped_source_triggers_the_return(env, monkeypatch):  # noqa: F811
    import understand_media
    vid = video36(env, parts="video=20,long_sources=10,attachments=6", price_sources=json.dumps({"lib-a": 6.0}))
    monkeypatch.setattr(understand_media, "_table", lambda: env.ddb.Table("Videos"))
    before = wallet.balance(USER)["balance"]
    understand_media._note(vid, [{"id": "lib-a", "reason": "unusable"}], 0.0)   # noqa: SLF001
    assert wallet.balance(USER)["balance"] == before + 6


# ============================================================ the receipt and the ledger
def test_the_receipt_says_what_was_kept_and_why_per_stage(env, stops, monkeypatch):  # noqa: F811
    import usage_api
    plans.set_config({**STAGED, "ledger_on": True})
    monkeypatch.setattr(usage_api.boto3, "resource", lambda *a, **k: env.ddb)
    vid = video36(env)
    # a real charge row for this video (the helper charged without a movement): write one the way Create does
    stamp(env, vid, making_p0=Decimal("100"), status="PLOT_CREATION")
    p = preview(env, vid)
    assert _body(cancel_with(env, vid, {"token": p["token"]}))["kept"] == 21
    d = json.loads(_item(env, vid)["cancel_detail"])
    view = usage_api._cancel_view(json.dumps(d), {"type": "charge", "reason": "cancelled"}, 1, 1)   # noqa: SLF001
    assert view["kind"] == "staged" and view["kept"] == 21 and view["returned"] == 15 and view["of"] == 36 and view["stage"] == "writing"
    assert [(s["key"], s["due"]) for s in view["stages"]] == [("watching", 6.0), ("writing", 15.0), ("voices", 0.0), ("making", 0.0)]
    assert usage_api._cancel_view(json.dumps(d), {"type": "charge", "reason": "failed"}, 1, 1) is None   # noqa: SLF001  a failure is not a stop
    assert usage_api._cancel_view(json.dumps(d), {"type": "charge", "reason": "cancelled"}, 1, 10)["kept"] == 210   # noqa: SLF001  the live scale is applied


def test_the_receipt_of_a_window_cancel_has_the_window_kind_and_the_reason(env, stops, monkeypatch):  # noqa: F811
    import usage_api
    vid = video36(env, grace={"state": "counting", "until": Decimal(str(time.time() + 30)), "seconds": 10})
    cancel_with(env, vid)
    d = json.loads(_item(env, vid)["cancel_detail"])
    assert d == {"kind": "window", "kept": 0, "returned": 36, "of": 36, "stage": "window"}
    assert usage_api._cancel_view(json.dumps(d), {"type": "charge", "reason": "window_cancel"}, 1, 1)["kind"] == "window"   # noqa: SLF001


def test_a_staged_stop_writes_one_return_row_and_keeps_the_charge_row_honest(env, stops):  # noqa: F811
    plans.set_config({**STAGED, "ledger_on": True})
    vid = _video(env, "PLOT_CREATION", credits=10, pay_rules="v3", price_parts="video=10", making_p0=Decimal("100"),
                 grace={"state": "started", "until": Decimal("1"), "started_at": Decimal("1")}, request_json=json.dumps({"options": {"target_minutes": 1.0}}))
    ledgered(env, vid, 10)
    p = preview(env, vid)
    assert p["keeps_credits"] == 6 and p["returns_credits"] == 4                           # 1080p, 1 minute: writing 60 % of 10
    assert _body(cancel_with(env, vid, {"token": p["token"]}))["refunded"] == 4
    ch = ledger.find_charge(USER, f"c-{vid}")
    assert ch["status"] == "stopped" and ch["reason"] == "cancelled" and int(ch["returned"]) == 4 and len(ch["rets"]) == 1 and ch["rets"][0]["reason"] == "cancelled"
    assert math.isclose(sum(int(x["n"]) for x in json.loads(_item(env, vid)["charge"])), 10)

