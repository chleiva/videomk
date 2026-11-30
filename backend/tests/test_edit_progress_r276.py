"""R276: what an edit tells the editor while it runs (engine/edit_progress.py, common/eta.edit_estimate, docs/EDIT_PUBLISH_PROGRESS_2026-11-30.md). Pure and moto: no model, no render, no AWS."""
import pytest

from common import eta
from engine import edit_progress as ep
from engine.handlers import render_chunk_handler

T0 = 1_000_000.0


def row(phase="rendering", since=0.0, **prog):
    return {"edit_state": "RENDERING", "edit_started_at": T0 - 100, "edit_prog": {"p": phase, "t": T0 - since, **prog}}


def test_no_progress_unless_the_edit_is_rendering():
    assert ep.view({"edit_state": "READY", "edit_prog": {"p": "rendering"}}, T0) is None
    assert ep.view({}, T0) is None


def test_the_first_seconds_have_a_phase_and_nothing_else():
    v = ep.view(row("preparing", 2), T0)
    assert v == {"phase": "preparing", "scope": None, "changed_only": None, "scenes": None, "done": None, "total": None, "eta_s": None, "late": False}


def test_a_row_without_the_map_is_still_a_preparing_edit():
    v = ep.view({"edit_state": "RENDERING", "edit_started_at": T0 - 5}, T0)
    assert v["phase"] == "preparing" and v["done"] is None and v["eta_s"] is None


def test_rendering_counts_the_chunks_that_really_render_and_never_more_than_the_total():
    r = row("rendering", 20, n=8, ct=68, cn=25, scope="changed_only", est={"r": 394.0, "f": 160.0})
    r["edit_rd"] = set(range(10))
    v = ep.view(r, T0)
    assert (v["phase"], v["done"], v["total"], v["scenes"], v["scope"], v["changed_only"]) == ("rendering", 10, 25, 8, "changed_only", True)
    assert v["eta_s"] == 535 and v["late"] is False   # 394 - 20 + 160, to the nearest 5 s
    r["edit_rd"] = set(range(40))   # a stray count is capped
    assert ep.view(r, T0)["done"] == 25


def test_whole_video_says_so_and_changed_only_is_null_while_unknown():
    assert ep.view(row("rendering", 1, ct=10, cn=9, scope="whole_video", est={"r": 100, "f": 20}), T0)["changed_only"] is False
    assert ep.view(row("rendering", 1), T0)["changed_only"] is None


def test_all_chunks_rendered_leaves_only_the_finishing_time():
    r = row("rendering", 300, ct=68, cn=25, scope="changed_only", est={"r": 394.0, "f": 160.0})
    r["edit_rd"] = set(range(25))
    v = ep.view(r, T0)
    assert v["done"] == v["total"] == 25 and v["eta_s"] == 160 and v["late"] is False


def test_a_render_past_its_own_estimate_shows_no_number_instead_of_a_stale_one():
    v = ep.view(row("rendering", 500, ct=68, cn=25, scope="changed_only", est={"r": 394.0, "f": 160.0}), T0)
    assert v["late"] is True and v["eta_s"] is None and v["total"] == 25
    f = ep.view(row("finishing", 200, ct=68, cn=25, est={"r": 394.0, "f": 160.0}), T0)
    assert f["late"] is True and f["eta_s"] is None and f["done"] == f["total"] == 25
    ok = ep.view(row("finishing", 60, ct=68, cn=25, est={"r": 394.0, "f": 160.0}), T0)
    assert ok["eta_s"] == 100 and ok["late"] is False


def test_garbage_in_the_row_never_breaks_the_answer():
    v = ep.view({"edit_state": "RENDERING", "edit_prog": {"p": "nonsense", "cn": "x", "est": {"r": "a"}, "scope": "huh"}}, T0)
    assert v["phase"] == "preparing" and v["scope"] is None and v["eta_s"] is None


@pytest.mark.parametrize("total,new,scope", [(68, 25, "changed_only"), (68, 34, "changed_only"), (68, 35, "whole_video"), (68, 68, "whole_video"), (12, 0, "changed_only"), (0, 0, None)])
def test_scope_is_whole_video_above_half_the_chunks(total, new, scope):
    assert ep.scope_of(total, new) == scope
    assert ep.scope_of(total, None) is None


def test_the_segment_key_is_the_one_the_render_chunk_uses():
    h = "0123456789abcdef01234567"
    for draft in (True, False):
        assert ep.segment_key("vid1", h, draft) == render_chunk_handler.segment_key("vid1", h, draft)


def test_count_new_asks_the_store_once_per_chunk(monkeypatch):
    from engine import awsio
    stored = {ep.segment_key("v", "a" * 24, False), ep.segment_key("v", "b" * 24, False)}
    monkeypatch.setattr(awsio, "head", lambda key: {"ContentLength": 1} if key in stored else None)
    chunks = [{"hash": c * 24, "draft": False} for c in "abcd"]
    assert ep.count_new("v", chunks) == 2
    monkeypatch.setattr(awsio, "head", lambda key: (_ for _ in ()).throw(RuntimeError("denied")))
    assert ep.count_new("v", chunks) is None   # a store that cannot be asked: no counts, never an exception


def test_the_estimate_is_the_measured_edit_runs_widened_a_quarter():
    # QA 30 Nov, the owner's 4K publish: 25 of 68 chunks rendered: chunk step 318 s, watermark pass 78 s, finalize 68 s
    e = eta.edit_estimate("final", "2160p", 307.4 / 60.0, 25)
    assert e["render"] == pytest.approx(315 * 1.25, abs=1) and e["render"] >= 318 and e["render"] + e["finish"] >= 463   # never below the 463 s that were left once the timeline existed
    assert e["finish"] >= 68 + 60   # the watermark pass (about 67 s by the Create fit) and the finalize step
    # a 12-chunk 1080p publish measured 136 s (chunks) + 33 s (mark) + 21 s (finalize)
    h = eta.edit_estimate("final", "1080p", 153 / 60.0, 12)
    assert h["render"] >= 136 and h["render"] + h["finish"] >= 190
    # previews: 7 chunks, 44 to 49 s, finalize 12 to 15 s, no watermark pass
    p = eta.edit_estimate("preview", "1080p", 0.5, 7)
    assert 49 <= p["render"] <= 70 and 13 <= p["finish"] <= 20
    # nothing to render: a cache lookup
    assert eta.edit_estimate("final", "1080p", 1.0, 0)["render"] < 10


def test_more_chunks_than_one_wave_take_more_waves():
    one = eta.edit_estimate("final", "1080p", 5.0, 32)["render"]
    two = eta.edit_estimate("final", "1080p", 5.0, 33)["render"]
    assert two == pytest.approx(2 * one, rel=0.01)


# ---------------------------------------------------------------- the writes (moto)
def test_phase_writes_are_conditional_and_chunks_form_a_growing_set(aws):
    t = aws.Table("Videos")
    t.put_item(Item={"video_id": "v1", "edit_state": "RENDERING", "edit_prog": ep.initial(T0)})
    ep.set_phase("v1", "narration", n=3)
    ep.set_phase("v1", "rendering", n=3, ct=68, cn=25, scope="changed_only", est={"r": 394.0, "f": 160.0})
    for k in (4, 4, 9, 2):   # a retried chunk counts once
        ep.chunk_done("v1", k)
    item = t.get_item(Key={"video_id": "v1"}, ConsistentRead=True)["Item"]
    assert item["edit_prog"]["p"] == "rendering" and int(item["edit_prog"]["cn"]) == 25 and item["edit_prog"]["scope"] == "changed_only" and float(item["edit_prog"]["est"]["r"]) == 394.0
    assert {int(k) for k in item["edit_rd"]} == {2, 4, 9}
    v = ep.view(item, float(item["edit_prog"]["t"]) + 30)
    assert (v["phase"], v["done"], v["total"], v["scenes"], v["changed_only"]) == ("rendering", 3, 25, 3, True) and v["eta_s"] is not None


def test_nothing_is_written_once_the_edit_is_over_or_for_a_video_that_is_not_being_edited(aws):
    t = aws.Table("Videos")
    t.put_item(Item={"video_id": "v2", "edit_state": "READY", "status": "COMPLETE"})
    ep.set_phase("v2", "rendering", ct=3)
    ep.chunk_done("v2", 1)
    item = t.get_item(Key={"video_id": "v2"})["Item"]
    assert "edit_prog" not in item and "edit_rd" not in item
    ep.set_phase("missing", "rendering", ct=3)   # no row: swallowed
    ep.set_phase("v2", "bogus")


def test_a_failed_write_never_raises(monkeypatch):
    monkeypatch.setattr(ep, "_table", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    ep.set_phase("v", "rendering")
    ep.chunk_done("v", 1)


def test_a_failed_edit_removes_its_progress_and_the_video_stays_as_it_was(aws):
    from engine.handlers import edit_failed_handler
    t = aws.Table("Videos")
    t.put_item(Item={"video_id": "v3", "edit_state": "RENDERING", "status": "COMPLETE", "edit_prog": ep.initial(T0), "edit_rd": {1, 2}})
    edit_failed_handler.handler({"video_id": "v3", "error": {"Error": "States.TaskFailed"}, "rev": 2}, None)
    item = t.get_item(Key={"video_id": "v3"})["Item"]
    assert item["edit_state"] == "FAILED" and "edit_prog" not in item and "edit_rd" not in item and item["status"] == "COMPLETE"
    assert ep.view(item, T0) is None
