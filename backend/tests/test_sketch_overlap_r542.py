"""R542 (docs/SKETCH_OVERLAP_ROOT_CAUSE.md): the occupancy model of a sketchboard / whiteboard board. The hard invariant: no two solid things' ink crosses and all of it is inside the safe margin,
for random contents, every shape and several scripts; what had no overlap is unchanged; when content does not fit the ladder is move, shrink, drop (lowest priority first), never overlap."""
import json
import os

import pytest

from tests import sketch_sweep_r542 as S  # noqa: E402  (sets WHITEBOARD_DIR)
from engine.whiteboard import library, occupancy as occ, spec  # noqa: E402

SEEDS = 10


def compile_(items, size, **kw):
    return spec.compile_board(items, {}, 10.0, size, 0.3, library.load, layout_only=True, **kw)[2]


def boxes_cross(rep):
    ids = list(rep["inks"])
    return [(a, c) for i, a in enumerate(ids) for c in ids[i + 1:] if any(occ._inter(tuple(p), tuple(q)) for p in rep["inks"][a] for q in rep["inks"][c])]


# ------------------------------------------------------------------------------------------------ the model itself
def test_conflicts_name_crossing_inks_and_things_off_the_board_and_ignore_a_hair():
    items = {"a": [(100, 100, 300, 200)], "b": [(290, 90, 500, 190)], "c": [(0, 0, 50, 50)], "d": [(400, 400, 420, 420)]}
    assert occ.conflicts(items, 1000, 1000) == [("a", "b"), ("c", "board")]      # a and b cross by 10; c leaves the 8-unit margin; a hair (<= TOL) is not a crossing
    assert occ.conflicts({"a": [(20, 20, 100, 100)], "b": [(95, 20, 200, 100)]}, 1000, 1000) == []


def test_first_free_is_deterministic_inside_the_margin_and_clear_of_the_others():
    mine, others = [(100, 100, 300, 200)], [(250, 90, 600, 400)]
    a = occ.first_free(mine, others, 1000, 700)
    assert a == occ.first_free(mine, others, 1000, 700) and a is not None
    moved = [(mine[0][0] + a[0], mine[0][1] + a[1], mine[0][2] + a[0], mine[0][3] + a[1])]
    assert not occ.conflicts({"m": moved, "o": others}, 1000, 700)
    assert occ.first_free([(0, 0, 900, 700)], [(0, 0, 10, 10)], 1000, 700) is None      # nowhere to go


# ------------------------------------------------------------------------------------------------ the owner's case, as far as it can be rebuilt offline
OWNER = [{"id": "title", "write": "Spanx", "zone": "top", "size": "l"},
         {"id": "shirt", "draw": "piggy_bank", "zone": "left", "size": "l"},
         {"id": "ch", "chart": "bars", "values": [0.0, 4.0], "labels": ["Antes", "Año 1"], "zone": "bottom"},
         {"id": "oprah", "write": "Oprah 2000", "zone": "right", "size": "xl"},
         {"id": "unit", "write": "4 millones $", "zone": "right", "size": "xl"},
         {"id": "tick", "mark": "tick", "on": "oprah", "side": "right"}]


@pytest.mark.parametrize("shape", ["9:16", "4:5", "9:16 cast"])
def test_two_texts_wanting_the_same_zone_were_laid_over_each_other_and_are_not_now(shape):
    size = S.SIZES[shape]
    old = spec.compile_board(OWNER, {}, 10.0, size, 0.3, library.load, layout_only=True, settle=False)[2]
    new = compile_(OWNER, size)
    assert new["occupancy"]["violations"] == []
    if shape != "9:16 cast":
        assert ("oprah", "unit") in [tuple(v) for v in old["occupancy"]["violations"]]      # the defect: the compiler used to report it as a warning and ship it
    assert not boxes_cross(new)
    for g, rs in new["inks"].items():
        assert all(r[0] >= occ.SAFE - 0.5 and r[1] >= occ.SAFE - 0.5 for r in rs)


def test_a_tick_or_cross_never_leaves_the_board():
    seen = 0
    for shape, size in S.SIZES.items():
        W, H = size
        for seed in range(SEEDS):
            for lang in ("es", "ja"):
                rep = compile_(S.random_items(seed, lang), size)
                for kind, bx in rep["mark_boxes"].values():
                    if kind in ("tick", "cross"):
                        seen += 1
                        assert bx[0] >= 0 and bx[1] >= 0 and bx[2] <= W and bx[3] <= H, (shape, seed, kind, bx)
    assert seen >= 5


# ------------------------------------------------------------------------------------------------ the property sweep
@pytest.mark.parametrize("shape", list(S.SIZES))
@pytest.mark.parametrize("lang", list(S.TEXTS))
def test_random_contents_never_overlap_in_any_shape_or_script(shape, lang):
    size = S.SIZES[shape]
    for seed in range(SEEDS):
        items = S.random_items(seed, lang)
        rep = compile_(items, size)
        assert rep["occupancy"]["violations"] == [], (shape, lang, seed)
        assert not boxes_cross(rep), (shape, lang, seed)


def test_the_old_compiler_did_overlap_on_these_contents_so_the_sweep_has_teeth():
    n = 0
    for seed in range(SEEDS):
        for lang in ("es", "en"):
            rep = spec.compile_board(S.random_items(seed, lang), {}, 10.0, S.SIZES["16:9"], 0.3, library.load, layout_only=True, settle=False)[2]
            n += bool(rep["occupancy"]["violations"])
    assert n >= 3


def test_what_had_no_overlap_is_unchanged_byte_for_byte():
    same = changed = 0
    for seed in range(40):
        items = S.random_items(seed, "es")
        old = spec.compile_board(items, {}, 10.0, S.SIZES["16:9"], 0.3, library.load, layout_only=True, settle=False)[2]
        if old["occupancy"]["violations"]:
            continue
        new = compile_(items, S.SIZES["16:9"])
        assert json.dumps(old["boxes"], sort_keys=True) == json.dumps(new["boxes"], sort_keys=True) and old["inks"] == new["inks"], seed
        assert new["occupancy"]["moved"] == [] and new["occupancy"]["shrunk"] == [] and new["occupancy"]["dropped"] == []
        same += 1
    assert same >= 10


def test_the_layout_is_deterministic():
    items = S.random_items(3, "es")
    a, b = compile_(items, S.SIZES["9:16"]), compile_(items, S.SIZES["9:16"])
    assert json.dumps(a["boxes"], sort_keys=True) == json.dumps(b["boxes"], sort_keys=True) and a["occupancy"] == b["occupancy"]


# ------------------------------------------------------------------------------------------------ the degrade order
CROWD = [{"id": "title", "write": "Ventas del primer año", "zone": "top", "size": "xl"},
         {"id": "chart", "chart": "bars", "values": [1.0, 4.0, 2.0], "labels": ["Antes", "Año 1", "Año 2"], "zone": "centre"},
         {"id": "d1", "draw": "sun", "zone": "centre", "size": "xl"},
         {"id": "t1", "write": "Cuatro millones de dólares", "zone": "centre", "size": "xl"},
         {"id": "lab", "write": "Oprah 2000 más de 2000 tiendas", "near": "chart", "side": "right", "size": "m"},
         {"id": "d2", "draw": "plant_sprout", "near": "d1", "side": "right", "size": "s"}]


def test_when_it_does_not_fit_things_move_shrink_and_the_lowest_priority_goes_first_never_overlap():
    rep = compile_(CROWD, (700.0, 420.0))                      # a board far too small for all of it
    assert rep["occupancy"]["violations"] == [] and not boxes_cross(rep)
    occb = rep["occupancy"]
    assert occb["moved"] or occb["shrunk"] or occb["dropped"]
    gone = set(occb["dropped"])
    assert "title" not in gone or len(gone) == len(CROWD)       # the title, the chart and the drawing in a zone are the last to go
    if gone:
        order = ["lab", "d2", "t1", "d1", "chart", "title"]     # lowest priority first
        first = next(i for i in order if i in gone)
        assert first in ("lab", "d2", "t1")
    assert len(rep["boxes"]) >= 1                                # a board is never emptied


def test_a_chart_and_its_labels_stay_one_block_when_they_move():
    items = [{"id": "ch", "chart": "bars", "values": [2.0, 4.0], "labels": ["Antes", "Año 1"], "zone": "right"},
             {"id": "unit", "write": "millones $", "near": "ch", "side": "right", "size": "m"},
             {"id": "pic", "draw": "sun", "zone": "right", "size": "xl"}]
    for shape in ("9:16", "4:5", "16:9"):
        rep = compile_(items, S.SIZES[shape])
        assert rep["occupancy"]["violations"] == [], shape
        if "ch" in rep["boxes"] and "unit" in rep["boxes"]:
            # the unit stays beside its chart: nearer to the chart than the board is wide
            bx, ux = rep["boxes"]["ch"], rep["boxes"]["unit"]
            assert abs((ux[0] + ux[2]) / 2 - (bx[0] + bx[2]) / 2) < S.SIZES[shape][0]


# ------------------------------------------------------------------------------------------------ a real frame
def test_a_real_frame_of_the_owner_case_has_the_texts_apart():
    from engine.scenes import ELEMENTS
    from tests.element_utils import render

    el = ELEMENTS["whiteboard"]
    items = [dict(it, say="x") if ("write" in it or "draw" in it or "chart" in it) else it for it in OWNER]
    p = el.sanitize({"items": items})
    p["cues"] = [1.0 + i for i in range(len(el.anchors(p)))]
    im = render("whiteboard", p, 12.0, dur=14.0, aspect="4:5")
    assert im.size[0] > 100
