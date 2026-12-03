"""R424 (docs/MEDIA_SOURCING_FALLBACK_R422.md part 4). Slice S0: telemetry (what the picture search did, how many picture scenes were planned, found and lost). Deterministic: no model, no
network, invented or sanitised content (the owner's saved 'All about india' plan text, tests/fixtures/media_invariant_r424/india_plan.json: generic content, no personal media or ids)."""
import copy
import json
import os
import threading
import types

import pytest

from engine import catalog_pick, media_contract, media_trace, stock

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "media_invariant_r424")


def india():
    return json.load(open(os.path.join(FIX, "india_plan.json")))


def infos_of(plan):
    from engine.timeline import beat_info_from_plan
    return beat_info_from_plan(plan)


# ----------------------------------------------------------------------------- the trace
def test_trace_is_a_noop_without_begin_and_never_raises():
    media_trace.bind(None)
    media_trace.note("catalog", cands=3, best=0.2)
    media_trace.query("x")
    assert media_trace.end(True) == {}


def test_trace_sums_candidates_keeps_the_best_score_and_counts_searches():
    media_trace.begin()
    media_trace.note("catalog", cands=3, best=0.255, floor=0.35)
    media_trace.note("catalog", search=False, out="none")
    media_trace.note("openverse", cands=2)
    media_trace.note("openverse", cands=1)
    media_trace.note("review", search=False, out="rejected_all", cands=3)
    media_trace.query("indian subcontinent from space")
    media_trace.query("indian subcontinent from space")
    out = media_trace.end(False)
    assert out["att"] == 3 and out["out"] == "lost" and out["q"] == ["indian subcontinent from space"]
    assert out["src"]["catalog"] == {"calls": 2, "cands": 3, "best": 0.255, "floor": 0.35, "out": "none"}
    assert out["src"]["openverse"]["cands"] == 3 and out["src"]["review"]["out"] == "rejected_all"
    assert media_trace.end() == {}   # closed


def test_a_worker_thread_counts_into_the_trace_it_is_bound_to():
    t = media_trace.begin()
    th = threading.Thread(target=lambda: (media_trace.bind(t), media_trace.note("unsplash", cands=4)))
    th.start()
    th.join()
    assert media_trace.end(True)["src"]["unsplash"]["cands"] == 4


def test_the_trace_is_bounded():
    media_trace.begin()
    for i in range(40):
        media_trace.note("s%d" % i, cands=1)
        media_trace.query("q%d" % i)
    out = media_trace.end()
    assert len(out["src"]) <= media_trace.MAX_SOURCES and len(out["q"]) <= media_trace.MAX_QUERIES


def test_stock_gather_and_review_leave_their_numbers_in_the_trace(monkeypatch):
    monkeypatch.setattr(stock, "openverse_search", lambda q, fetch, **kw: [{"provider": "openverse", "id": "a", "title": "x"}, {"provider": "openverse", "id": "b", "title": "y"}])
    monkeypatch.setattr(stock, "unsplash_search", lambda q, key, fetch, **kw: [])
    media_trace.begin()
    cands = stock.gather("india from space", unsplash_key="k", fetch=lambda *a, **k: None)
    assert len(cands) == 2
    out = media_trace.end()
    assert out["src"]["openverse"]["cands"] == 2 and out["src"]["unsplash"]["cands"] == 0 and out["att"] == 2 and out["q"] == ["india from space"]


def test_stock_reviewer_rejection_is_recorded(monkeypatch):
    monkeypatch.setattr(stock, "gather", lambda q, **kw: [{"provider": "openverse", "id": "a", "title": "t", "thumb_url": "u"}, {"provider": "openverse", "id": "b", "title": "t2", "thumb_url": "u2"}])
    media_trace.begin()
    res = stock.scout_reviewed("q", "narration", "alt", review=lambda *a, **k: (None, "wrong picture", 0.001, []))
    assert res["jpeg"] is None and res["rejected_all"]
    assert media_trace.end()["src"]["review"]["out"] == "rejected_all"


def test_a_catalog_miss_records_how_close_it_came(monkeypatch):
    fake = types.SimpleNamespace(enabled=lambda: True, search=lambda q, a, k=3: [{"id": "i1", "score": 0.255}], min_score=lambda: 0.35, log_demand=lambda *a, **k: None)
    monkeypatch.setattr(catalog_pick, "catalog", fake)
    media_trace.begin()
    assert catalog_pick.try_catalog("indian subcontinent from space", "n", "alt", "vid") is None
    out = media_trace.end()
    assert out["src"]["catalog"]["best"] == 0.255 and out["src"]["catalog"]["floor"] == 0.35 and out["src"]["catalog"]["out"] == "none"


# ----------------------------------------------------------------------------- the numbers of a video
def test_has_media_mirrors_every_branch_that_degrades_to_a_title():
    f = media_contract.has_media
    assert f({"scene": {"type": "title"}}, {}) is None
    assert f({"scene": {"type": "image"}}, {"asset": "k"}) is True and f({"scene": {"type": "image"}}, {}) is False
    assert f({"scene": {"type": "clip"}}, {"clip_asset": "k"}) is True and f({"scene": {"type": "clip"}}, {"asset": "still"}) is True and f({"scene": {"type": "clip"}}, {}) is False
    assert f({"scene": {"type": "gallery"}}, {"gallery": [{"asset": "a"}]}) is True and f({"scene": {"type": "gallery"}}, {"gallery": [{"query": "q"}]}) is False
    assert f({"scene": {"type": "annotated_image"}}, {"element": {"asset": "k"}}) is True
    assert f({"scene": {"type": "annotated_image"}}, {"element": {"asset": "k"}, "element_failed": True}) is False


def test_stats_of_the_owners_india_video_one_picture_lost_of_six():
    plan = india()
    rec = media_contract.stats(plan, infos_of(plan))
    assert (rec["planned"], rec["found"], rec["lost"]) == (6, 5, 1)   # the doc: 6 picture scenes planned, 1 fell back, 5 real
    assert rec["lost_ids"] == ["3dedf265"] and rec["beats"] == 19
    assert rec["att"] == {"catalog": 1, "openverse": 1, "unsplash": 1}
    assert rec["cands"]["openverse"] == 2 and rec["catalog_best_of_misses"] == [0.255] and rec["review"] == {"rejected_all": 1}
    assert (rec["retyped"], rec["merged"], rec["backdropped"]) == (0, 0, 0)


def test_the_record_fits_the_row_and_the_metric_line_is_embedded_format(capsys):
    plan = india()
    rec = media_contract.stats(plan, infos_of(plan))
    assert len(media_contract.dumps(rec)) < 1800 and json.loads(media_contract.dumps(rec))["lost"] == 1
    media_contract.emit(rec)
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["PicturesPlanned"] == 6 and line["PicturesLost"] == 1
    assert {m["Name"] for m in line["_aws"]["CloudWatchMetrics"][0]["Metrics"]} >= {"PicturesPlanned", "PicturesFound", "PicturesLost", "PicturesRetyped", "PicturesMerged", "PicturesBackdropped"}


def test_saving_to_the_row_needs_a_table_and_never_raises(monkeypatch):
    monkeypatch.delenv("VIDEOS_TABLE", raising=False)
    assert media_contract.save_to_row("v", {"lost": 0}) is False
    monkeypatch.setenv("VIDEOS_TABLE", "no-such-table")
    assert media_contract.save_to_row("v", {"lost": 0}) is False   # no AWS here: the failure is swallowed


def test_a_plan_without_pictures_has_zero_planned():
    plan = {"beats": [{"id": "a", "scene": {"type": "title", "props": {}}, "narration": "x", "media": {"duration": 3}}]}
    rec = media_contract.stats(plan, infos_of(plan))
    assert (rec["planned"], rec["lost"]) == (0, 0)


def test_the_rollup_script_reads_the_rows_the_timeline_step_writes():
    import importlib.util
    spec = importlib.util.spec_from_file_location("media_fallback_report", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "media_fallback_report.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    plan = india()
    rec = media_contract.stats(plan, infos_of(plan))
    rows = [{"media_stats": media_contract.dumps(rec), "created_at": "2026-12-03T09:04:00Z"}, {"media_stats": media_contract.dumps({**rec, "lost": 0, "found": 6, "lost_ids": []}), "created_at": "2026-12-03T10:00:00Z"},
            {"created_at": "2026-12-03T11:00:00Z"}, {"media_stats": "not json", "created_at": "2026-12-03T11:00:00Z"}, {"media_stats": media_contract.dumps(rec), "created_at": "2026-11-01T00:00:00Z"}]
    res = mod.analyse(rows, since="2026-12-01")
    assert (res["videos"], res["videos_with_a_loss"], res["planned"], res["lost"]) == (2, 1, 12, 1) and abs(res["lost_share"] - 1 / 12) < 1e-9
    assert res["searches_by_source"]["catalog"] == 2 and "lost 1 (8.3 %)" in mod.render(res)
