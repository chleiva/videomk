"""Long-video slice 1: the cost ledger with its hard cap, the two model passes with RECORDED model outputs (fixtures), the model role. No model call, no network."""
import json
import os

import pytest

from common import model_roles
from lv import passes
from lv.ledger import CapExceeded, Ledger

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "lv")


def reply(name):
    with open(os.path.join(FIX, name)) as f:
        return f.read()


class Recorded:
    """A llm_call that returns the saved model output; counts calls and keeps what it was given."""

    def __init__(self, text, tokens_in=9000, tokens_out=700, model="global.anthropic.claude-sonnet-5-5"):
        self.text, self.calls = text, []
        self.meta = {"model": model, "tokens_in": tokens_in, "tokens_out": tokens_out, "cost_usd": (tokens_in * 2 + tokens_out * 10) / 1e6, "stop_reason": "end_turn"}

    def __call__(self, system, user, **kw):
        self.calls.append({"system": system, "user": user, **kw})
        return self.text, dict(self.meta)


MOSAIC = {"index": 1, "jpeg": b"\xff\xd8x\xff\xd9", "cells": [{"n": 1, "t": 0.5, "scene": 0}, {"n": 2, "t": 6.5, "scene": 1}]}
SEGS = [{"start": 0.5, "end": 5.5, "speaker": "S1", "text": "Welcome."}]
SCENES = [{"id": 0, "t0": 0.0, "t1": 6.0}, {"id": 1, "t0": 6.0, "t1": 11.0}]


def test_ledger_totals_by_kind_and_saves_json(tmp_path):
    led = Ledger(cap_usd=0.4, run_id="r1")
    led.add_transcribe("transcribe", 300, 0.03, words=700)
    led.add_bedrock("timeline", {"model": "m", "tokens_in": 1000, "tokens_out": 100, "cost_usd": 0.003}, images=2)
    with led.timed("scenes"):
        pass
    s = led.summary()
    assert s["total_usd"] == pytest.approx(0.033, abs=1e-4) and s["transcribe_minutes"] == 5.0 and s["bedrock_images"] == 2 and s["bedrock_tokens_in"] == 1000
    led.save(str(tmp_path / "l.json"))
    assert json.load(open(tmp_path / "l.json"))["by_kind"]["transcribe"] == 0.03
    assert "total=" in led.table()


def test_guard_raises_before_a_step_that_would_pass_the_cap():
    led = Ledger(cap_usd=0.05)
    led.guard("a", 0.04)                      # fine
    led.add("a", "bedrock", 0.04)
    with pytest.raises(CapExceeded) as e:
        led.guard("b", 0.02)                  # 0.04 + 0.02 > 0.05
    assert e.value.stage == "b" and e.value.cap == 0.05
    led.guard("c", 0.01)                      # exactly at the cap is allowed


def test_cap_comes_from_the_environment_with_a_default_of_forty_cents(monkeypatch):
    monkeypatch.delenv("LV_MAX_USD", raising=False)
    assert Ledger().cap == 0.40
    monkeypatch.setenv("LV_MAX_USD", "0.25")
    assert Ledger().cap == 0.25
    monkeypatch.setenv("LV_MAX_USD", "nonsense")
    assert Ledger().cap == 0.40


def test_the_role_is_sonnet_low_and_tunable_by_environment(monkeypatch):
    for v in ("LV_TIMELINE_MODEL_ID", "LV_TIMELINE_EFFORT", "PLAN_MODEL_ID"):
        monkeypatch.delenv(v, raising=False)
    assert model_roles.lv_model_and_effort("lv_timeline") == (model_roles.SONNET_DEFAULT, "low")
    monkeypatch.setenv("LV_TIMELINE_MODEL_ID", "some-other-model")
    monkeypatch.setenv("LV_TIMELINE_EFFORT", "medium")
    assert model_roles.lv_model_and_effort("lv_timeline") == ("some-other-model", "medium")
    assert set(model_roles.ROLES) == {"intake_check", "intake_confirm", "upload_safety", "upload_confirm"}   # the safety table is untouched


def test_timeline_pass_sends_transcript_cuts_legend_and_images_and_cleans_the_reply():
    led, llm = Ledger(), Recorded(reply("timeline_reply.json"))
    out = passes.timeline_pass((0.0, 28.0), SEGS, SCENES, [MOSAIC], led, wish="the bees", llm_call=llm)
    c = llm.calls[0]
    assert "[0] S1: Welcome." in c["user"] and "Scene cuts (seconds): 0-6, 6-11" in c["user"] and "Image 1 (cells row by row, second of each): 1=0.5, 2=6.5" in c["user"] and "interested in: the bees" in c["user"]
    assert c["images"] == [MOSAIC["jpeg"]] and c["output_format"] is passes.TIMELINE_SCHEMA and c["effort"] == "low" and c["thinking"] == "off"
    assert len(out["entries"]) == 5 and out["entries"][0]["start_s"] == 0.0 and out["entries"][-1]["end_s"] == 28.0
    assert led.summary()["bedrock_images"] == 1 and led.total() == pytest.approx(0.025, abs=1e-6)


def test_timeline_pass_stops_before_the_call_when_the_cap_would_be_passed():
    led, llm = Ledger(cap_usd=0.0001), Recorded(reply("timeline_reply.json"))
    with pytest.raises(CapExceeded):
        passes.timeline_pass((0.0, 28.0), SEGS, SCENES, [MOSAIC], led, llm_call=llm)
    assert llm.calls == []


def test_too_many_mosaics_for_one_call_is_refused_not_sent():
    with pytest.raises(ValueError, match="limit"):
        passes.timeline_pass((0, 10), [], SCENES, [dict(MOSAIC, index=i) for i in range(passes.MAX_IMAGES_PER_CALL + 1)], Ledger(), llm_call=Recorded("{}"))


def test_clean_entries_clips_sorts_and_removes_overlaps():
    raw = [{"start_s": 8, "end_s": 20, "title": "b"}, {"start_s": -3, "end_s": 9, "title": "a", "importance": 9}, {"start_s": 30, "end_s": 29, "title": "bad"}, {"title": "no times"}, {"start_s": 20, "end_s": 40, "title": "c"}]
    out = passes.clean_entries(raw, 0.0, 30.0)
    assert [(e["title"], e["start_s"], e["end_s"]) for e in out] == [("a", 0.0, 9.0), ("b", 9.0, 20.0), ("c", 20.0, 30.0)]
    assert out[0]["importance"] == 5


def test_merge_windows_cuts_the_overlap_and_numbers_the_entries():
    e = lambda a, b: {"start_s": a, "end_s": b, "title": "t", "summary": "s", "speakers": [], "topics": [], "importance": 3}
    parts = [{"window": [0, 1800], "entries": [e(0, 900), e(900, 1800)]}, {"window": [1740, 3600], "entries": [e(1740, 2000), e(2000, 3600)]}]
    out = passes.merge_windows(parts)
    assert [(x["id"], x["start_s"], x["end_s"]) for x in out] == [("e1", 0, 900), ("e2", 900, 1800), ("e3", 1800, 2000), ("e4", 2000, 3600)]


def test_selection_pass_default_prompt_and_target():
    led, llm = Ledger(), Recorded(reply("selection_reply.json"), tokens_in=1500, tokens_out=200)
    entries = passes.merge_windows([{"window": [0, 28], "entries": json.loads(reply("timeline_reply.json"))["entries"]}])
    for e in entries:
        e.setdefault("importance", 3)
    out = passes.selection_pass(entries, 28.0, led, prompt="", llm_call=llm)
    u = llm.calls[0]["user"]
    assert "Wanted: A summary of the whole video." in u and "about 28 seconds" in u and "[e3] 11-18 importance 5 Guest answers" in u
    assert out["mode"] == "summary" and len(out["segments"]) == 3
    assert llm.calls[0]["images"] == [] and llm.calls[0]["output_format"] is passes.SELECTION_SCHEMA
    out2 = passes.selection_pass(entries, 28.0, Ledger(), prompt="only the guest", target_s=12, llm_call=llm)
    assert "Wanted: only the guest" in llm.calls[1]["user"] and "about 12 seconds" in llm.calls[1]["user"] and out2["target_s"] == 12.0


def test_a_target_of_zero_means_as_long_as_the_request_needs():
    llm = Recorded(reply("selection_reply.json"))
    out = passes.selection_pass([{"id": "e1", "start_s": 0, "end_s": 28, "importance": 3, "title": "t", "summary": "s", "speakers": []}], 28.0, Ledger(), prompt="every part about bees", target_s=0, llm_call=llm)
    assert "as long as the request needs" in llm.calls[0]["user"] and out["target_s"] is None


def test_default_target_is_ten_percent_between_30_s_and_5_min():
    assert passes.default_target(300) == 30 and passes.default_target(1800) == 180 and passes.default_target(7200) == 300 and passes.default_target(20) == 20


def test_a_reply_that_is_not_json_raises_without_a_second_paid_call():
    llm = Recorded("sorry")
    with pytest.raises(ValueError):
        passes.timeline_pass((0, 28), [], SCENES, [MOSAIC], Ledger(), llm_call=llm)
    assert len(llm.calls) == 1


def test_schemas_are_closed_objects_with_every_key_required():
    for sch in (passes.TIMELINE_SCHEMA, passes.SELECTION_SCHEMA):
        stack = [sch]
        while stack:
            o = stack.pop()
            if o.get("type") == "object":
                assert o["additionalProperties"] is False and set(o["required"]) == set(o["properties"])
                stack += list(o["properties"].values())
            if o.get("type") == "array":
                stack.append(o["items"])
