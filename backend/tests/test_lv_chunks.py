"""Long-video slice 2: chunk plan with ownership, stable keys, resumable per-chunk results, and the deterministic merge of scene cuts across chunk joins (no model, no network)."""
import os

import pytest

from lv import chunks as C, media, scenes
from tests import lv_helpers as H


def test_plan_for_two_hours_has_twelve_chunks_that_partition_the_video():
    plan = C.plan_chunks(7200.0)
    assert len(plan) == 12 and plan[0]["start"] == 0 and plan[-1]["end"] == 7200
    assert plan[0]["own_start"] == 0.0 and plan[-1]["own_end"] == 7200.0
    for a, b in zip(plan, plan[1:]):
        assert a["own_end"] == b["own_start"]                        # no gap, no overlap between the stretches the chunks own
        assert b["start"] == pytest.approx(a["end"] - media.CHUNK_OVERLAP_S)   # the span itself overlaps by 2 s
        assert a["own_end"] == pytest.approx(a["end"] - media.CHUNK_OVERLAP_S / 2)   # the border is the middle of the overlap
    assert all(c["start"] <= c["own_start"] < c["own_end"] <= c["end"] for c in plan)


def test_plan_short_video_is_one_chunk_and_a_short_tail_joins_the_last():
    assert [(c["start"], c["end"]) for c in C.plan_chunks(300.0)] == [(0.0, 300.0)]
    assert [(c["start"], c["end"]) for c in C.plan_chunks(1230.0)] == [(0.0, 600.0), (598.0, 1230.0)]    # a tail under a fifth of the size (here 30 s) joins the last chunk
    assert [(c["start"], c["end"]) for c in C.plan_chunks(660.0)] == [(0.0, 660.0)]
    assert C.plan_chunks(0.0) == []


def test_owner_index():
    plan = C.plan_chunks(1800.0)
    assert C.owner_index(plan, 10.0) == 0 and C.owner_index(plan, plan[0]["own_end"] - 0.01) == 0 and C.owner_index(plan, plan[0]["own_end"]) == 1 and C.owner_index(plan, 1800.0) == len(plan) - 1


def test_key_is_stable_and_changes_with_each_input():
    ch = {"start": 0.0, "end": 600.0}
    k = C.chunk_key("fp1", "scenes", ch, {"a": 1})
    assert k == C.chunk_key("fp1", "scenes", dict(ch, index=7), {"a": 1}) and len(k) == 40
    assert len({k, C.chunk_key("fp2", "scenes", ch, {"a": 1}), C.chunk_key("fp1", "audio", ch, {"a": 1}), C.chunk_key("fp1", "scenes", ch, {"a": 2}),
                C.chunk_key("fp1", "scenes", {"start": 0.0, "end": 601.0}, {"a": 1}), C.chunk_key("fp1", "scenes", ch, {"a": 1}, version="lv3")}) == 6


def test_fingerprint(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    a.write_bytes(os.urandom(3_000_000))
    b.write_bytes(a.read_bytes())
    data = bytearray(a.read_bytes())
    data[-5] ^= 1
    c.write_bytes(bytes(data))
    assert C.fingerprint_file(str(a)) == C.fingerprint_file(str(b)) != C.fingerprint_file(str(c))
    (tmp_path / "tiny").write_bytes(b"x")
    assert len(C.fingerprint_file(str(tmp_path / "tiny"))) == 32


@pytest.mark.parametrize("make_store", [lambda tmp: C.MemoryStore(), lambda tmp: C.LocalStore(str(tmp / "store"))])
def test_a_retry_skips_the_finished_chunks(make_store, tmp_path):
    store, plan, calls = make_store(tmp_path), C.plan_chunks(1800.0), []

    def flaky(c):
        calls.append(c["index"])
        if c["index"] == 2 and calls.count(2) == 1:
            raise RuntimeError("worker died")
        return {"index": c["index"], "cuts": [[c["start"] + 1, 0.5, "cut"]]}
    with pytest.raises(RuntimeError):
        C.run_chunks(plan, flaky, store, "fp", "scenes")
    assert calls == [0, 1, 2]
    r = C.run_chunks(plan, flaky, store, "fp", "scenes")
    assert calls == [0, 1, 2, 2] and r["computed"] == [2] and r["skipped"] == [0, 1] and [x["index"] for x in r["results"]] == [0, 1, 2]
    r = C.run_chunks(plan, flaky, store, "fp", "scenes")
    assert r["computed"] == [] and r["skipped"] == [0, 1, 2] and calls == [0, 1, 2, 2]
    r = C.run_chunks(plan, flaky, store, "fp", "scenes", {"method": "fast"})      # other parameters: nothing is reused
    assert r["computed"] == [0, 1, 2]
    r = C.run_chunks(plan, flaky, store, "OTHER FILE", "scenes")
    assert r["computed"] == [0, 1, 2]


def test_local_store_ignores_a_corrupt_file(tmp_path):
    s = C.LocalStore(str(tmp_path))
    (tmp_path / "k.json").write_text("{not json")
    assert s.get("k") is None and not s.has("nothing")
    s.put("k", {"a": 1})
    assert s.get("k") == {"a": 1}


# ---- the merge of cuts across joins

def _res(*cuts):
    return {"cuts": [[t, s, "cut"] for t, s in cuts]}


def test_merge_a_cut_on_the_join_seen_by_both_neighbours_appears_once():
    plan = C.plan_chunks(1300.0)          # chunk 0: 0-600, chunk 1: 598-1300; border at 599
    r0 = _res((100.0, 0.4), (598.9, 0.50))
    r1 = _res((599.0, 0.45), (900.0, 0.3))      # the same cut one frame later in the other chunk's grid
    out = scenes.merge_chunk_cuts(plan, [r0, r1], 1300.0)
    assert [round(c[0], 1) for c in out] == [100.0, 598.9, 900.0] or [round(c[0], 1) for c in out] == [100.0, 599.0, 900.0]
    assert len(out) == 3


def test_merge_a_cut_in_the_overlap_that_only_the_non_owner_saw_is_dropped_and_the_owners_is_kept():
    plan = C.plan_chunks(1300.0)
    r0 = _res((595.0, 0.4), (598.5, 0.45))         # chunk 0 owns up to 599
    r1 = _res((598.6, 0.9), (600.5, 0.4))          # 598.6 lies in chunk 0's stretch, so chunk 1's copy is dropped even though its score is higher; 600.5 is chunk 1's own
    out = scenes.merge_chunk_cuts(plan, [r0, r1], 1300.0)
    assert [(round(c[0], 1), c[1]) for c in out] == [(595.0, 0.4), (598.5, 0.45), (600.5, 0.4)]


def test_merge_is_independent_of_the_order_the_chunks_finished_in():
    plan = C.plan_chunks(1800.0)
    res = [_res((50.0, 0.4), (598.9, 0.3)), _res((599.1, 0.35), (900.0, 0.5), (1197.5, 0.4)), _res((1198.0, 0.3), (1500.0, 0.6))]
    a = scenes.merge_chunk_cuts(plan, res, 1800.0)
    b = scenes.merge_chunk_cuts(list(reversed(plan)), list(reversed(res)), 1800.0)
    assert a == b and [round(c[0]) for c in a] == [50, 599, 900, 1198, 1500]


def test_merge_gives_global_times_and_drops_cuts_outside_the_video():
    plan = C.plan_chunks(1000.0)
    assert len(plan) == 2
    out = scenes.merge_chunk_cuts(plan, [_res((0.0, 0.5), (300.0, 0.4)), _res((650.0, 0.4), (1000.0, 0.4), (1005.0, 0.4))], 1000.0)
    assert [c[0] for c in out] == [300.0, 650.0]


def test_cuts_on_the_chunk_joins_of_a_real_video_appear_once_and_chunked_equals_single_pass(tmp_path):
    path = H.concat_video(str(tmp_path / "v.mp4"))                    # cuts at 6, 11, 18, 22 (28 s)
    spans = media.plan_spans(28.0, 11.0, 2.0)                         # (0,11) (9,22) (20,28): joins sit exactly on the cuts at 11 and 22
    assert spans == [(0.0, 11.0), (9.0, 22.0), (20.0, 28.0)]
    for method in ("full", "fast"):
        res = scenes.detect(path, 28.0, chunks=spans, method=method)
        ts = sorted(c["t"] for c in res["cuts"])
        assert len(ts) == 4 and all(abs(t - k) <= 0.25 for t, k in zip(ts, H.KNOWN_CUTS)), (method, ts)
        assert res["chunks"]["n"] == 3
    single = scenes.detect(path, 28.0, method="full")
    chunked = scenes.detect(path, 28.0, chunks=spans, method="full")
    assert [round(c["t"], 1) for c in single["cuts"]] == [round(c["t"], 1) for c in chunked["cuts"]]


def test_detect_with_a_store_resumes(tmp_path):
    path = H.concat_video(str(tmp_path / "v.mp4"))
    store = C.LocalStore(str(tmp_path / "store"))
    spans = media.plan_spans(28.0, 11.0, 2.0)
    first = scenes.detect(path, 28.0, chunks=spans, store=store, method="full")
    assert first["chunks"]["computed"] == [0, 1, 2] and first["chunks"]["skipped"] == []
    second = scenes.detect(path, 28.0, chunks=spans, store=store, method="full")
    assert second["chunks"]["computed"] == [] and second["chunks"]["skipped"] == [0, 1, 2] and second["cuts"] == first["cuts"]
    third = scenes.detect(path, 28.0, chunks=spans, store=store, method="fast")      # another method is another key
    assert third["chunks"]["computed"] == [0, 1, 2]
