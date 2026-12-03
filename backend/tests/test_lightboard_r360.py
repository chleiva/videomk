"""R360, ONE feature from two branches: the neon look (R325) and the person cut-out (R344) are the same look, the cut-out is a paid path with its own credit line (owner rule R358), `person` carries the Experimental
label, a cut-out that falls back is returned. USD 0, no AWS (moto), no model. Run with the matting venv (numpy): /tmp/vmk-w/v311; the CDK part is tests/test_lightboard_cdk_r360.py (repo .venv)."""
import json
from decimal import Decimal

import pytest

from common import edit_refund, edit_split, experimental, i18n, plans, pricing, wallet
from engine import recording_split as rs
from engine.handlers import finalize_handler, plan_handler
import quote_api
from tests.test_stage_cancel_r264 import _item, clean, video36  # noqa: F401
from tests.test_video_retry import USER, env  # noqa: F401


# ---------------------------------------------------------------------------------------------- 1. ONE look
def test_neon_is_the_lightboard_look_when_a_cutout_is_on_and_an_explicit_look_always_wins():
    assert edit_split.look_default({"cutout": "person"}, recording=True) == "neon" and edit_split.look_default({"cutout": "key"}, recording=True) == "neon"
    assert edit_split.look_default({"cutout": True}, recording=True) == "neon"                   # the older bool of the R325 hook
    assert edit_split.look_default({"cutout": "off"}, recording=True) == "paper" and edit_split.look_default({}, recording=True) == "paper"
    assert edit_split.look_default({"cutout": "person"}, recording=False) == "paper"             # only a recording-led video
    for said in ("paper", "night", "neon"):
        assert edit_split.look_default({"look": said, "cutout": "person"}, recording=True) == said   # `edit.look` wins, both ways
    assert edit_split.look_default({"look": "lightboard"}, recording=True) == "neon"             # R344's own word is the same look
    assert edit_split.clean_cutout(True) == "person" and edit_split.clean_cutout("off") == "off" and edit_split.clean_cutout("Green screen") == "key"


def test_there_is_no_second_lightboard_look_in_the_split_render_and_an_old_plan_that_says_it_is_read_as_neon():
    assert "lightboard" not in rs.LOOKS and "neon" in rs.LOOKS
    g = rs.geometry("left", False, "lightboard", 9 / 16.0)
    assert g["look"] == "neon" and rs.geometry("left", False, "neon")["look"] == "neon" and rs.geometry("left", False, "nonsense")["look"] == "paper"
    assert rs.LOOKS["neon"]["bg_top"] == rs.LOOKS["neon"]["bg_bottom"] == (0, 0, 0)               # the whole frame black
    from common import intake
    assert '"cutout": "off|key|person"' in intake._EDIT_SHAPE and '"look": "paper|night|neon"' in intake._EDIT_SHAPE


def test_the_panel_of_a_cutout_has_no_card_shadow_and_a_plain_panel_has_none_either_it_is_flush_with_the_frame():
    # R417: the recording panel is flush with the frame's edges, so NO panel (cut-out or plain) throws a card shadow; the board's own card keeps its soft shadow
    geo = rs.geometry("left", False, "paper", 9 / 16.0)
    base = {"geo": {**geo, "look": "paper"}, "headline": "", "panels": {}, "boards": []}
    plain = rs._static_layer(base, (1280, 720))
    cut = rs._static_layer({**base, "cutout": "person"}, (1280, 720))
    s = 1280 / float(rs.W_D)
    p, b = geo["panel"], geo["board"]
    assert (plain == cut).all()                                                                # the same ground whether or not the person is cut out
    assert p["y"] + p["h"] == 1080 and p["x"] == 0                                             # nothing under the panel to shadow
    under_board = (int((b["y"] + b["h"]) * s) + 6, int((b["x"] + b["w"] / 2) * s))             # just under the board card: its soft shadow falls here
    ground = plain[3, plain.shape[1] // 2].astype(int).sum()
    assert plain[under_board].astype(int).sum() < ground - 12
    neon = rs._static_layer({**base, "geo": {**geo, "look": "neon"}, "cutout": "person"}, (1280, 720))
    assert neon[:, int((p["x"] + p["w"]) * s): int(b["x"] * s)].max() <= 1                       # the black ground between the person and the board: nothing drawn


# ---------------------------------------------------------------------------------------------- 2. price: the cut-out is its own line, nothing else moves
LIVE = {"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12, "credits_4k_per_minute_long": 60}


def _price(minutes, cutout_ref=0, **kw):
    cfg = plans.clean_config(LIVE)
    return quote_api.price_of(minutes, kw.pop("resolution", None), None, cfg, cutout_ref=cutout_ref, **kw)


def test_the_price_samples_of_every_other_charge_are_unchanged_by_the_cutout_line():
    cfg = plans.clean_config(LIVE)
    got = [pricing.price(0.5, cfg=cfg)["credits"], pricing.price(3, cfg=cfg)["credits"], pricing.price(5, cfg=cfg)["credits"],
           pricing.price(1, cfg=cfg, source_seconds=[64])["credits"], pricing.price(1, cfg=cfg, multiplier=6.0)["credits"]]
    assert got == [10, 30, 54, 13, 60]                                                            # 30 s plain, 3 min, 5 min, 1 min from a 64 s recording, 4K 1 min (owner, 1 Dec 2026)
    for m, want in ((0.5, 10), (3, 30), (5, 54)):                                                  # price_of (the quote and Create) with no cut-out is the same number and has no cut-out line
        r = _price(m)
        assert r["credits"] == want and not [x for x in r["lines"] if x["key"] == "edit_cutout"]


def test_a_cutout_is_one_credit_minute_per_started_output_minute_as_its_own_line():
    base = _price(1, 0)
    for minutes, started in ((0.5, 1), (1.0, 1), (1.01, 2), (2.0, 2), (5.0, 5)):
        ref = quote_api.add_cutout({"route": "recording", "layout": "split_left", "length_s": minutes * 60.0, "split": {"supplement": 2}, "cutout": "person"}, plans.clean_config(LIVE))["cutout_ref"]
        assert ref == started * 10                                                                  # default knob: 10 ledger credits at scale 10 per started minute
        r = _price(minutes, ref)
        line = [x for x in r["lines"] if x["key"] == "edit_cutout"]
        assert len(line) == 1 and line[0]["credits"] == started * 10 and line[0]["label_key"] == "credits.line.edit_cutout"
        assert r["credits"] == _price(minutes, 0)["credits"] + started * 10 and r["total"] == _price(minutes, 0)["total"] + started * 10
    assert base["credits"] == 10
    # at scale 1 (an app with no x10 ledger) the same knob is 1 credit a minute: ledger = reference x scale / 10
    cfg1 = plans.clean_config({**LIVE, "credit_scale": 1})
    assert quote_api.price_of(2, None, None, cfg1, cutout_ref=20)["credits"] - quote_api.price_of(2, None, None, cfg1)["credits"] == 2
    assert "credits.line.edit_cutout" in __import__("common.pricing_labels", fromlist=["x"]).EN and "credits.line.edit_cutout" in __import__("common.pricing_labels", fromlist=["x"]).ES


def test_the_cutout_line_applies_only_to_person_or_key_on_a_split_video_that_is_made():
    cfg = plans.clean_config(LIVE)
    route = {"route": "recording", "layout": "split_left", "length_s": 64.0, "split": {"supplement": 2}}
    assert quote_api.add_cutout({**route, "cutout": "off"}, cfg).get("cutout_ref") is None
    assert quote_api.add_cutout(route, cfg).get("cutout_ref") is None
    assert quote_api.add_cutout({**route, "cutout": "key"}, cfg)["cutout_ref"] == 20 and quote_api.add_cutout({**route, "cutout": "person"}, cfg)["cutout_ref"] == 20
    assert quote_api.add_cutout({**route, "cutout": "person", "layout": "full"}, cfg).get("cutout_ref") is None        # no split layout, no cut-out
    assert quote_api.add_cutout({**route, "cutout": "person", "split": {"supplement": 0}}, cfg).get("cutout_ref") is None   # the layout cannot be made here: nothing is charged
    assert quote_api.add_cutout({**route, "cutout": "person", "route": "story"}, cfg).get("cutout_ref") is None
    free = plans.clean_config({**LIVE, "cutout_credits_per_minute": 0})
    assert quote_api.add_cutout({**route, "cutout": "person"}, free).get("cutout_ref") is None                    # the knob is the kill switch
    twice = plans.clean_config({**LIVE, "cutout_credits_per_minute": 20})
    assert quote_api.add_cutout({**route, "cutout": "person"}, twice)["cutout_ref"] == 40
    assert plans.KNOBS["cutout_credits_per_minute"][0] == 10.0
    assert plans.clean_config({"cutout_credits_per_minute": "15"})["cutout_credits_per_minute"] == 15.0


# ---------------------------------------------------------------------------------------------- 3. returned when it falls back
def test_a_cutout_that_fell_back_returns_its_own_line_once_and_a_split_with_no_board_returns_both(env):  # noqa: F811
    vid = video36(env, edit_supplement=Decimal("2"), edit_cutout=Decimal("20"))   # ledger credits (R361)
    before = wallet.balance(USER)["balance"]
    r = edit_refund.cutout(vid)
    assert r["credits"] == 20 and not r["failed"] and wallet.balance(USER)["balance"] == before + 20 and _item(env, vid)["edit_cutout_refunded"] is True
    assert edit_refund.cutout(vid)["credits"] == 0 and wallet.balance(USER)["balance"] == before + 20          # once
    both = video36(env, edit_supplement=Decimal("2"), edit_cutout=Decimal("20"))
    b2 = wallet.balance(USER)["balance"]
    p = {"layers": {}, "note": "kept whole"}
    assert plan_handler._split_refund(p, {"layout": "split_left"}, both, "en") is True
    assert wallet.balance(USER)["balance"] == b2 + 22 and _item(env, both)["edit_scenes_refunded"] is True     # the boards' extra scenes and the cut-out together: no layout, no cut-out
    none = video36(env)
    assert edit_refund.cutout(none)["credits"] == 0                                                              # a video that was not charged a cut-out returns nothing


def test_finalize_asks_for_the_return_only_when_the_cutout_was_asked_and_a_rendered_chunk_came_back_plain(monkeypatch):
    tl = {"split": {"cutout": "person"}}
    ok = [{"k": 0, "split": True, "cutout": "person"}, {"k": 1, "split": True, "cutout": "person"}]
    assert finalize_handler.cutout_fell_back(tl, ok) is False
    assert finalize_handler.cutout_fell_back(tl, [*ok, {"k": 2, "split": True, "frames": 300}]) is True        # CUTOUT_UNAVAILABLE in that chunk
    assert finalize_handler.cutout_fell_back(tl, [{"k": 0, "cached": True}]) is False                          # a chunk from the cache says nothing
    assert finalize_handler.cutout_fell_back({"split": {}}, [{"k": 0, "split": True}]) is False                 # not asked
    asked = []
    from engine import edit_gate
    monkeypatch.setattr(edit_gate, "call", lambda payload: asked.append(payload) or {"refunded": 20})
    finalize_handler._cutout_refund("v1", "u1", tl, [{"k": 0, "split": True}])
    assert asked == [{"edit_op": "cutout_refund", "user_id": "u1", "video_id": "v1"}]
    finalize_handler._cutout_refund("v1", "u1", tl, ok)
    assert len(asked) == 1
    monkeypatch.setattr(edit_gate, "call", lambda payload: 1 / 0)
    finalize_handler._cutout_refund("v1", "u1", tl, [{"k": 0, "split": True}])                                   # never raises into the video


def test_the_launcher_returns_a_cutout_only_to_the_owner_of_the_video(env, monkeypatch):  # noqa: F811
    from common import edit_pricing
    vid = video36(env, edit_cutout=Decimal("10"))
    before = wallet.balance(USER)["balance"]
    assert edit_pricing.handle({"edit_op": "cutout_refund", "user_id": "someone-else", "video_id": vid}) == {"refunded": 0}
    assert wallet.balance(USER)["balance"] == before
    assert edit_pricing.handle({"edit_op": "cutout_refund", "user_id": USER, "video_id": vid}) == {"refunded": 10} and wallet.balance(USER)["balance"] == before + 10


# ---------------------------------------------------------------------------------------------- 4. Experimental
def test_person_carries_the_experimental_label_and_key_does_not_and_the_knob_can_remove_it():
    assert experimental.cutouts({}) == ["person"] and experimental.cutout_is("person", {}) and not experimental.cutout_is("key", {})
    cap = experimental.capabilities("en", {})
    assert cap["cutouts"] == ["person"] and "experimental" in cap["cutout_note"].lower() and cap["looks"] == ["cartoon"]
    assert "experimental" not in {k for k in experimental.capabilities("en", {"experimental_cutouts": []}) if k == "cutouts"} and "cutouts" not in experimental.capabilities("en", {"experimental_cutouts": []})
    assert experimental.of_item({"edit_cutout_mode": "person"}, {}) == {"experimental": True} and experimental.of_item({"edit_cutout_mode": "key"}, {}) == {}
    assert experimental.of_item({"edit_cutout_mode": "person"}, {"experimental_cutouts": []}) == {} and experimental.of_item({"look": {"applied": "cartoon"}}, {}) == {"experimental": True}
    assert experimental.of_item({}, {}) == {}
    assert plans.clean_config({"experimental_cutouts": "key person"})["experimental_cutouts"] == ["key", "person"]
    assert plans.clean_config({"experimental_cutouts": "hair"})["experimental_cutouts"] == ["person"]            # a bad value falls back to the default (plans.clean_config never raises)
    assert i18n.t("cap.experimental.cutout_note", "es").startswith("Recortarte")


# ---------------------------------------------------------------------------------------------- 5. the route the quote and Create share
def test_edit_route_prices_the_cutout_of_a_split_recording_and_the_row_and_state_carry_it():
    from common import edit_intent
    from tests.test_recording_create_r314 import WHOLE, facts
    cfg = plans.config()
    for mode in ("person", "key"):
        r = quote_api.edit_route({"spine": "recording", "layout": "split_left", "cutout": mode}, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
        assert r["route"] == "recording" and r["cutout"] == mode and r["split"]["supplement"] > 0
        assert r["cutout_ref"] == 20 and quote_api.route_cutout(r) == 20                              # the recording is 85 s: 2 started minutes x 10
        assert edit_intent.state_of(r).get("cutout") == mode                                          # the plan step reads it from the stored state
        assert "cutout_ref" not in edit_intent.state_of(r)                                            # a price is never in the plan
    plain = quote_api.edit_route({"spine": "recording", "layout": "split_left"}, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
    assert quote_api.route_cutout(plain) == 0 and "cutout" not in plain
    none = quote_api.edit_route({"spine": "recording", "cutout": "person"}, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
    assert quote_api.route_cutout(none) == 0                                                          # a cut-out with no split layout is not made, so not charged
