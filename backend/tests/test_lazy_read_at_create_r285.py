"""R285 (docs/LAZY_MEDIA_ANALYSIS_2026-11-30.md sections 3 and 5): under lazy a request with many UNREAD videos reads a shortlist; pinned items are always read; the day's breaker degrades to what is read; the digest's
verdict is written on the item; eager reads everything attached exactly as before. Real launcher and workflow steps, moto, a fake for every model, no network, no spend."""
import json
import shutil

import pytest

import prepare_media as PM
import understand_media as UM
from common import library as lib
from common import media_state as MS
from common import plans, vidup as V
from tests.test_lazy_media_analysis_r285 import UNSAFE, knob, models  # noqa: F401
from tests.test_media_videos import venv  # noqa: F401
from tests.test_media_videos_raw import A, _make, add_raw, row, run_clip, world  # noqa: F401
from tests.test_plans import give_plan, plans_on  # noqa: F401
from tests.test_hardening import launcher  # noqa: F401
from tests.test_prepare_after_create import _row, _state, balance, generate, sent, step, video_row, wf  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.fixture(scope="module")
def many(tmp_path_factory):
    d = tmp_path_factory.mktemp("manyclips")
    return [_make(d / f"v{i}.mp4", seconds=2, size="160x120", rate=5, audio=False, extra=("-metadata", f"comment=clip-{i}", "-metadata", f"creation_time=2024-0{1 + i % 9}-1{i % 9}T10:00:00Z")) for i in range(10)]


def add_all(wf, many, n=10):   # noqa: F811
    return [add_raw(wf, A, many[i], taken=f"2024-{1 + i:02d}-05T10:00:00")[0] for i in range(n)]


def ids(state):
    return [e["id"] for e in state.get("prepare_media") or []]


# ======================================================================== the shortlist, as data
def cand(i, taken=None, pinned=False):
    return {"id": f"m{i:02d}", "taken": taken, "pinned": pinned}


def test_the_budget_is_what_the_length_can_show_times_the_knob_and_never_below_the_floor():
    assert MS.read_budget(0.5, {}) == 8 and MS.read_budget(1, {}) == 16 and MS.read_budget(3, {}) == 50 and MS.read_budget(12, {}) == 204   # defaults: factor 2.0, floor 8
    assert MS.read_budget(3, {"lazy_read_factor": 1.0}) == 25 and MS.read_budget(3, {"lazy_read_factor": 4.0}) == 100 and MS.read_budget(0.5, {"lazy_read_min": 30}) == 30
    assert plans.KNOBS["lazy_read_factor"][0] == 2.0 and plans.KNOBS["lazy_read_min"][0] == 8


def test_every_pinned_item_is_read_even_when_pins_alone_pass_the_budget():
    cs = [cand(i, f"2024-01-{i + 1:02d}", pinned=i % 2 == 0) for i in range(20)]
    read, left = MS.shortlist(cs, 4)                                      # 10 pins, a budget of 4
    assert [m for m in read] == [f"m{i:02d}" for i in range(0, 20, 2)] and len(left) == 10 and not set(read) & set(left)
    read, left = MS.shortlist(cs, 14)                                     # room for the 10 pins and 4 more
    assert set(f"m{i:02d}" for i in range(0, 20, 2)) <= set(read) and len(read) == 14 and sorted(read + left) == sorted(c["id"] for c in cs)


def test_without_scores_the_rest_is_spread_over_the_capture_dates_and_the_answer_is_deterministic():
    cs = [cand(i, f"2024-{1 + i // 4:02d}-{1 + i % 4:02d}") for i in range(40)]
    read, left = MS.shortlist(cs, 5)
    assert len(read) == 5 and read[0] == "m00" and read[-1] == "m39" and read == MS.shortlist(cs, 5)[0]   # first and last day always in, evenly between
    months = sorted({c["taken"][:7] for c in cs if c["id"] in read})
    assert len(months) >= 4                                                # not one afternoon
    assert MS.shortlist(list(reversed(cs)), 5)[0] != [] and set(MS.shortlist(cs, 5)[1]) == set(left)


def test_with_scores_half_of_the_room_goes_to_the_best_fits_and_ties_keep_the_order_given():
    cs = [cand(i, f"2024-01-{i + 1:02d}") for i in range(20)]
    scores = {c["id"]: 0.1 for c in cs}
    scores.update({"m17": 0.9, "m03": 0.8, "m11": 0.7})
    read, _ = MS.shortlist(cs, 6, scores)
    assert {"m17", "m03", "m11"} <= set(read) and len(read) == 6          # room 6: 3 by fit, 3 by spread
    tie = MS.shortlist(cs, 4, {c["id"]: 0.5 for c in cs})[0]
    assert tie[:2] == ["m00", "m01"]                                       # equal scores: the order the person chose


def test_nothing_is_cut_when_the_unread_fit_the_budget():
    cs = [cand(i) for i in range(5)]
    assert MS.shortlist(cs, 5) == ([c["id"] for c in cs], []) and MS.shortlist(cs, 50)[1] == []


def test_a_failed_relevance_reading_is_only_a_weaker_shortlist():
    def boom(text):
        raise RuntimeError("no model")
    assert MS.relevance_scores(A, "cat on the sofa", ["a"], embed_text=boom) is None and MS.relevance_scores(A, "  ", ["a"]) is None
    sc = MS.relevance_scores(A, "x", ["a", "b"], embed_text=lambda t: [1.0, 0.0], get_vectors=lambda mids: {"a": [1.0, 0.0], "b": [0.0, 1.0]})
    assert sc["a"] == pytest.approx(1.0) and sc["b"] == pytest.approx(0.0)


# ======================================================================== the launcher
def test_lazy_reads_a_shortlist_always_with_the_pinned_ones_and_charges_exactly_what_eager_charges(wf, many):   # noqa: F811
    knob(media_analysis_mode="lazy", lazy_read_min=2, lazy_read_factor=1.0)                         # 0.5 minute: room for 4 unread videos
    vids = add_all(wf, many)
    assert models(wf)["vision"] == 0                                                                 # ten adds, no reading
    pins = [vids[2], vids[7]]
    asked = [{"id": v, "start": 1, "sound": False} if v in pins else v for v in vids]
    before = balance()
    r = generate(wf, asked, "lazy-many-0001", prepare_after_create=True)
    assert r["statusCode"] == 202, r["body"]
    state = sent(wf)
    got = ids(state)
    assert len(got) == 4 and set(pins) <= set(got) and got[:2] == pins                                # pins first, always read
    charged_lazy = before - balance()
    assert video_row(wf, state["video_id"])["lazy_unread"] == {"n": 6, "read": 4, "budget": 4}
    assert models(wf)["vision"] == 0 and V.used_today(A) == 0                                         # Create itself reads nothing: the workflow's steps do, for these four only
    knob(media_analysis_mode="eager")
    before = balance()
    r = generate(wf, asked, "eager-many-0001", prepare_after_create=True)
    assert r["statusCode"] == 202
    state_e = sent(wf)
    assert len(ids(state_e)) == 10 and "lazy_unread" not in video_row(wf, state_e["video_id"])        # eager prepares every video attached, as it always did
    assert before - balance() == charged_lazy                                                           # the price follows what is attached, not what was read


def test_lazy_under_the_budget_or_with_everything_already_read_cuts_nothing(wf, many):   # noqa: F811
    knob(media_analysis_mode="lazy", lazy_read_min=4, lazy_read_factor=1.0)
    vids = add_all(wf, many, 6)
    r = generate(wf, vids[:4], "lazy-few-0001", prepare_after_create=True)                           # 4 unread, room for 4
    assert r["statusCode"] == 202 and len(ids(sent(wf))) == 4 and "lazy_unread" not in video_row(wf, sent(wf)["video_id"])
    for v in vids[:4]:                                                                              # read by earlier videos: they cost nothing and are never cut
        MS.record_safety(A, v, MS.VERIFIED, 1)
        MS.record_analysis(A, v, 0.001)
    r = generate(wf, vids, "lazy-few-0002", prepare_after_create=True)                               # 6 attached, 2 unread: all stay
    assert r["statusCode"] == 202 and sorted(ids(sent(wf))) == sorted(vids)


def test_a_known_refused_item_is_not_a_candidate_it_is_left_out_at_no_cost(wf, many):   # noqa: F811
    knob(media_analysis_mode="lazy", lazy_read_min=2, lazy_read_factor=1.0)
    vids = add_all(wf, many)
    MS.record_safety(A, vids[0], MS.REFUSED, 1, "policy:graphic_gore")
    MS.record_safety(A, vids[1], MS.UNSURE, 1, "unsure")
    assert not MS.needs_read(row(A, vids[0]), 1) and MS.known_out(row(A, vids[1]), 1)
    r = generate(wf, vids, "lazy-out-0001", prepare_after_create=True)
    got = ids(sent(wf))
    assert vids[0] in got and vids[1] in got and len(got) == 2 + 4                                   # they ride along (and are refused for free below); the budget is for the unread
    _row(wf, "vid-lazy-out")
    spent = V.spent_today()
    s1 = step("start", _state("vid-lazy-out", [{"id": vids[0], "start": 0.0, "sound": False}, {"id": vids[1], "start": 0.0, "sound": False}], media=["p"]))
    assert {e["s"] for e in s1["prepare"]["entries"]} == {"skip"} and {e["reason"] for e in s1["prepare"]["entries"]} == {"unusable"}
    assert V.spent_today() == spent and V.used_today(A) == 0 and models(wf)["vision"] == 0          # not counted, not reserved, not read


# ======================================================================== the breaker, the left-out items, the time
def test_when_the_days_breaker_trips_mid_video_the_rest_is_left_out_and_the_video_is_made_from_what_was_read(wf, many):   # noqa: F811
    knob(media_analysis_mode="lazy", vidup_global_daily_usd=0.05)                                    # room for one reservation of 0.03, not two
    vids = add_all(wf, many, 3)
    _row(wf, "vid-breaker")
    s1 = step("start", _state("vid-breaker", [{"id": v, "start": 0.0, "sound": False} for v in vids], media=["photo1"]))
    st = [e["s"] for e in s1["prepare"]["entries"]]
    assert st == ["wait", "skip", "skip"] and {e["reason"] for e in s1["prepare"]["entries"][1:]} == {"limit"}
    run_clip(s1["prepare"]["entries"][0]["clip"])
    done = step("check", s1)
    assert done["prepare_done"] is True and [c["id"] for c in done["video_assets"]] == ["V1"]        # a video from the one that was read (and the photo): never a failed video for the breaker
    assert video_row(wf, "vid-breaker")["skipped_media"] == [{"id": vids[1], "reason": "limit"}, {"id": vids[2], "reason": "limit"}]
    assert row(A, vids[0])["safety"]["verdict"] == "verified" and "safety" not in row(A, vids[1])   # the unread ones stay unread: nothing was recorded for them


def test_a_refused_item_is_left_out_through_the_existing_mechanism_counted_and_never_named(wf, many):   # noqa: F811
    knob(media_analysis_mode="lazy")
    vids = add_all(wf, many, 2)
    wf.m.verdict = UNSAFE
    _row(wf, "vid-refused")
    s1 = step("start", _state("vid-refused", [{"id": v, "start": 0.0, "sound": False} for v in vids], media=["photo1"]))
    for e in s1["prepare"]["entries"]:
        if e["s"] == "wait":
            run_clip(e["clip"])
    done = step("check", s1)
    assert done["prepare_done"] is True and "video_assets" not in done and done["media"] == ["photo1"]
    r = video_row(wf, "vid-refused")
    assert sorted(r["skipped_media"], key=lambda s: s["id"]) == sorted([{"id": v, "reason": "unusable"} for v in vids], key=lambda s: s["id"])
    assert "gore" not in json.dumps(r, default=str) and "policy" not in json.dumps(r, default=str)
    assert len(wf.m.strikes) == 2


def test_the_digest_verdict_is_written_on_the_item_only_under_lazy(world, many):   # noqa: F811
    knob(media_analysis_mode="lazy")
    mid, _ = add_raw(world, A, many[0])
    other, _ = add_raw(world, A, many[1])
    UM._stamp_items(A, [{"id": mid, "s": "ready", "cost": 0.031}, {"id": other, "s": "drop", "reason": "unusable"}])
    assert row(A, mid)["safety"]["verdict"] == "verified" and row(A, mid)["analysis"]["v"] == 1 and float(row(A, mid)["analysis"]["cost"]) == pytest.approx(0.031)
    assert row(A, other)["safety"]["verdict"] == "refused" and row(A, other)["safety"]["why"] == "digest"
    knob(media_analysis_mode="eager")
    third, _ = add_raw(world, A, many[2])
    UM._stamp_items(A, [{"id": third, "s": "ready", "cost": 0.03}])
    assert "safety" not in row(A, third) and "analysis" not in row(A, third)                            # eager leaves the item exactly as it was
