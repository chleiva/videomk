"""R458: the coverage matrix (engine/coverage_matrix.py, docs/COVERAGE_MATRIX_R458.md): every feature x frame shape x look is PROVEN by a deterministic probe or DECLARED as a known limit.

The matrix fails when a combination stops working (a new hole), when a declared limit is closed without removing its declaration, and when a new frame shape or look is added without its
cells passing. It also holds the test of the hole it found: a whiteboard video with the creator's own clips used to lose the clip and fail (ClipDropped).

Deterministic: geometry, plan rules and recorded planner answers. No model, no network, no render, USD 0.00.
"""
import copy

import pytest

from common import vidup
from engine import art_direction as ad, coverage_matrix as cm, format_options, media_plan, plan as plan_mod, stand_zone
from tests import test_v3_director as TD
from tests.test_clip_led_planning import SEEN as CLIPS
from tests.test_v3_director import env, restore_research  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def stage(monkeypatch):
    for k in ("WHITEBOARD", "PRESENTERS", "VECTOR_SCENES"):   # the looks of the stage are ON (as on QA): the matrix says what the product can do, not what one stage has switched off
        monkeypatch.setenv(k, "1")
    from engine.whiteboard import library as wb_library
    monkeypatch.setattr(wb_library, "search", lambda name, k=1: [])


# ============================================================================= 1. the matrix
def test_the_matrix_is_the_cross_product_of_what_the_product_offers():
    assert cm.ASPECTS == tuple(format_options.ASPECT_IDS) == ("16:9", "9:16", "1:1", "4:5")
    assert cm.LOOKS == ("real", "cartoon", "whiteboard")
    cells = cm.cells()
    assert len(cells) == len(set(cells)) == sum(len(spec["looks"]) for spec in cm.FEATURES.values()) * len(cm.ASPECTS)
    for feature, spec in cm.FEATURES.items():
        assert spec["what"] and callable(spec["probe"]) and set(spec["looks"]) <= set(cm.LOOKS) and spec["looks"]
        for aspect in cm.ASPECTS:
            for look in spec["looks"]:
                assert (feature, aspect, look) in cells                                          # no feature skips a frame shape
    for look in cm.LOOKS:   # every look has the basics in every shape
        assert {f for f, a, lk in cells if lk == look} >= {"frame", "chosen_look", "look_with_own_media", "transitions", "thumbnail_choice"}


@pytest.mark.parametrize("cell", cm.cells(), ids=lambda c: f"{c[0]}|{c[1]}|{c[2]}")
def test_every_combination_is_proven_or_declared(cell):
    r = cm.probe(cell)
    state = cm.status(cell, r)
    assert state != "HOLE", f"{cell} does not work and is not declared as a known limit: {r['detail']}. Fix it, or declare it in coverage_matrix.DECLARED with the reason and what is needed."
    assert state != "STALE", f"{cell} is declared as a limit but its probe passes now ({r['detail']}): remove it from coverage_matrix.DECLARED."
    assert state in ("supported", "thin", "blocked") and r["detail"]


def test_every_declared_limit_names_a_real_cell_with_a_reason_and_what_would_close_it():
    cells = set(cm.cells())
    for cell, d in cm.DECLARED.items():                                                           # none today (the tall cartoon cells were closed on 4 Dec 2026); the rule stays for the next one
        assert cell in cells, f"{cell} is declared but is not a combination the product has"
        assert d["status"] in ("thin", "blocked") and len(d["reason"]) > 40 and len(d["needs"]) > 40
        assert "1080 x 1920" in d["needs"] or d["status"] == "blocked"                           # an asset request says the size


def test_an_unknown_combination_or_a_crashing_probe_is_a_hole_never_a_pass(monkeypatch):
    def boom(aspect, look):
        raise RuntimeError("no such shape")
    monkeypatch.setitem(cm.FEATURES, "new_feature", {"what": "x", "looks": ("real",), "probe": boom})
    cell = ("new_feature", "16:9", "real")
    assert cell in cm.cells() and cm.probe(cell)["ok"] is False and "RuntimeError" in cm.probe(cell)["detail"] and cm.status(cell) == "HOLE"
    monkeypatch.setitem(cm.DECLARED, ("frame", "16:9", "real"), {"status": "thin", "reason": "x", "needs": "y"})
    assert cm.status(("frame", "16:9", "real")) == "STALE"


def test_the_report_and_the_table_cover_every_cell():
    rows = cm.report()
    assert len(rows) == len(cm.cells()) and {r["status"] for r in rows} <= {"supported", "thin", "blocked"}
    thin = [r for r in rows if r["status"] == "thin"]
    assert thin == [] and cm.DECLARED == {}                                                       # the six tall cartoon cells were thin until the tall backdrops of 4 Dec 2026
    md = cm.markdown()
    assert all(f"### {lk}" in md for lk in cm.LOOKS) and "| thin |" not in md and "HOLE" not in md and "STALE" not in md
    doc = open("../docs/COVERAGE_MATRIX_R458.md", encoding="utf-8").read()
    assert md.strip() in doc, "docs/COVERAGE_MATRIX_R458.md is out of date: paste coverage_matrix.markdown() into it"


# ============================================================================= 2. the hole that was declared: cartoon backdrops in the tall shapes (closed, counted, pinned)
TALL_DRAWN = ["tall_city_street", "tall_classroom", "tall_forest_clearing", "tall_harbour_quay", "tall_moon_surface", "tall_mountain_village"]


def test_the_cartoon_backdrop_counts_per_shape_reach_the_bar_in_every_shape():
    count = {a: [len(cm.cast_backdrops(a, n)) for n in (1, 2, 3)] for a in cm.ASPECTS}
    assert count["9:16"] == [8, 8, 8] and count["4:5"] == [9, 8, 8]                               # the review found 2 and 3; the six drawn tall backdrops were added on 4 Dec 2026
    assert min(count["16:9"]) >= 40 and min(count["1:1"]) >= 40
    assert cm.cast_backdrops("9:16", 3) == sorted(["tall_castle_tower", "tall_rainbow_vertical"] + TALL_DRAWN)
    assert all(c >= cm.MIN_CAST_BACKDROPS for a in cm.ASPECTS for c in count[a])
    for n in (1, 2, 3):
        for a in ("9:16", "4:5"):
            assert cm.probe((f"cast_{n}_backdrops", a, "cartoon"))["ok"]


def test_the_bar_is_met_by_real_packages_that_ship_with_the_code_not_by_index_rows_alone():
    import os

    from engine import vector_scene as vs
    from engine.scenes.elements import vector_scene as el

    for sid in TALL_DRAWN:
        folder = el.package_folder(sid)
        assert folder == os.path.join(vs.TALL_DIR, sid)                                           # no bucket, no fetch
        im = vs.frame_for(folder, 270, 480, 1.0, 6.0)                                             # it draws (resvg), in its own shape
        assert im.size == (270, 480) and len(im.getcolors(100000)) > 20
        assert vs.frame_for(folder, 432, 540, 1.0, 6.0).size == (432, 540)                        # and as the centre crop of 4:5


def test_a_cartoon_is_still_made_in_every_shape_the_cast_stands_on_the_drawn_ground():
    for aspect in cm.ASPECTS:
        for n in (1, 2, 3):
            assert all(stand_zone.holds(g, aspect, n) for g in stand_zone.DRAWN), (aspect, n)     # procedural, every shape: the fallback when no catalog backdrop fits the topic
    assert stand_zone.entry(stand_zone.PROC_ID)["native"] == "any" and stand_zone.entry(stand_zone.BEACH_ID)["native"] == "any"


def test_the_presenter_backdrops_add_five_per_shape_and_are_behind_their_knob():
    for aspect in cm.ASPECTS:
        r = cm.probe(("presenter_backdrops", aspect, "cartoon"))
        assert r["ok"] and r["count"] == 5
        with_knob = cm.cast_backdrops(aspect, 3, with_knob=True)
        assert len(with_knob) == len(cm.cast_backdrops(aspect, 3)) + 5
    assert len(cm.cast_backdrops("9:16", 3, with_knob=True)) == 13


# ============================================================================= 3. the hole it found: a whiteboard video with the creator's own clips
def narrated_clip_plan():
    return cm._clip_plan("16:9")


def test_a_narrated_own_clip_is_never_turned_into_a_board():
    """Opening, two in a row, three in a minute, over the 20 % allowance: every picture rule of the whiteboard look is broken by the creator's clips here, and every clip stays."""
    plan, assets = narrated_clip_plan()
    ad.enforce(plan, ad.Direction("whiteboard", by="you", chosen="whiteboard"))
    kinds = [(b["scene"]["type"], b["scene"]["props"].get("user_clip")) for b in plan["beats"]]
    assert kinds[0] == ("clip", "V1") and kinds[1] == ("clip", "V2") and kinds[4] == ("clip", "V3")
    assert plan_mod.clips_missing(plan, media_plan.not_on_slots(plan, assets)) == []
    assert not any(r["from"] == "clip" for r in plan["look"]["repairs"])


def test_a_stock_picture_at_the_opening_of_a_whiteboard_video_is_still_turned_into_a_board():
    plan, _ = narrated_clip_plan()
    plan["beats"][0]["scene"] = {"type": "clip", "props": {"clip_query": "a workshop", "alt": "a workshop"}}     # stock footage, not the person's
    plan["beats"][7]["scene"] = {"type": "image", "props": {"image_query": "a saw", "alt": "a saw", "ken_burns": "in"}}
    ad.enforce(plan, ad.Direction("whiteboard", by="you", chosen="whiteboard"))
    assert plan["beats"][0]["scene"]["type"] == "whiteboard" and plan["beats"][7]["scene"]["type"] == "whiteboard"     # the opening and the closing are boards
    assert plan["beats"][1]["scene"]["props"].get("user_clip") == "V2" and plan["beats"][4]["scene"]["props"].get("user_clip") == "V3"
    assert {r["why"] for r in plan["look"]["repairs"]} >= {"the opening and the closing are boards"}


def test_own_clips_count_against_the_picture_budget_so_stock_pictures_give_way_to_them():
    plan, _ = narrated_clip_plan()
    plan["beats"][6]["scene"] = {"type": "image", "props": {"image_query": "a saw", "alt": "a saw", "ken_burns": "in"}}
    ad.enforce(plan, ad.Direction("whiteboard", by="you", chosen="whiteboard"))
    assert plan["beats"][6]["scene"]["type"] == "whiteboard"                                      # three own clips already used the allowance of real pictures


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1", "4:5"])
def test_the_planner_makes_a_whiteboard_video_with_the_creators_clips_in_every_shape(aspect, env):  # noqa: F811
    """End to end through the v3 director on recorded answers (no model): the look stays whiteboard, no clip is lost, nothing raises."""
    fx = copy.deepcopy(TD.fixture("whiteboard_1min"))
    fx["request"]["options"] = {**(fx["request"].get("options") or {}), "style": "whiteboard", "aspect": aspect}
    clips = copy.deepcopy(CLIPS[:2])
    res, _ = TD.run(fx, video_assets=clips)
    plan = res["plan"]
    assert res["legit"] and plan["look"]["applied"] == "whiteboard" and plan["whiteboard"]["decision"] == "whiteboard"
    shown = [b["scene"]["props"].get("user_clip") for b in plan["beats"] if b["scene"]["type"] == "clip"]
    assert sorted(shown) == ["V1", "V2"] and plan_mod.clips_missing(plan, media_plan.not_on_slots(plan, clips)) == []
    assert sum(1 for b in plan["beats"] if b["scene"]["type"] == "whiteboard") >= 5
    fits = {b["scene"]["props"]["user_clip"]: b["scene"]["props"]["fit"] for b in plan["beats"] if b["scene"]["type"] == "clip"}
    assert set(fits.values()) <= set(vidup.FITS)
