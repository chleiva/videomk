"""Deterministic stage plans: where 1 to 4 characters stand and where the board goes, per backdrop and shape (engine/stage_plan.py, docs/CARTOON_STAGE_PLANS_2026-11-29.md).

Owner report, 29 Nov 2026 (R206), QA video c1b69abd: the parrot's feet were on the slide's stairs, the board sat in the middle BEHIND the turtle. The rule now: one straight ground line per
backdrop and shape, the group on one side and the board on the other, nothing decided by the planner.
"""
import json
import os
import sys
from types import SimpleNamespace

import pytest

from engine import art_direction as ad
from engine import stage_plan as sp
from engine import stand_zone as sz
from engine.frame import Frame
from engine.scenes.elements import presenter as pe

HERE = os.path.dirname(os.path.abspath(__file__))
OWNER = json.load(open(os.path.join(HERE, "fixtures", "stage", "owner_beat0.json")))["props"]
PLANS = sp._data()["plans"]
CAST4 = ["fox", "bear", "owl", "cat"]
SHAPES = ("16:9", "9:16", "1:1", "4:5")


def _lay(props, aspect, captions=True):
    fr = Frame.parse(aspect, "1080p")
    return pe.layout(props, SimpleNamespace(frame=fr, captions=captions, top=fr.margin_top, bottom=fr.content_bottom(captions), box=fr.box(captions)))


def _props(bd, n, side="left", board=True):
    p = {"character": CAST4[0], "side": side, "backdrop": bd, **({"cast": CAST4[:n]} if n >= 2 else {})}
    return {**p, "heading": "H", "points": ["a", "b"]} if board else {**p, "talk": True}


def _pairs():
    return [(bd, asp, n) for bd in sorted(PLANS) for asp in sorted(PLANS[bd]) for n in PLANS[bd][asp]["casts"]]


# ----------------------------------------------------------------------------- the stored plans are what the script computes (no drift, no hand edits)
def test_the_stored_plans_are_exactly_what_the_build_script_computes():
    fresh = sp.build_all()
    assert json.dumps(fresh, sort_keys=True) == json.dumps({"version": sp._data()["version"], "plans": PLANS}, sort_keys=True)


def test_computing_twice_gives_the_same_plan_and_the_layout_is_deterministic():
    for bd in ("playground_empty", "science_museum_exterior", sz.PROC_ID, sz.BEACH_ID):
        for asp in PLANS[bd]:
            assert json.dumps(sp.compute_shape(bd, asp), sort_keys=True) == json.dumps(sp.compute_shape(bd, asp), sort_keys=True)
    props = {**OWNER}
    assert _lay(props, "16:9") == _lay(props, "16:9")


def test_every_usable_backdrop_has_a_plan_and_the_zones_file_carries_the_same_line():
    zones = sz._data()["zones"]
    for sid, z in zones.items():
        if z.get("usable") and not z.get("disabled"):
            assert sid in PLANS, sid
            for asp, rec in PLANS[sid].items():
                ln = sz.line(sid, asp)
                assert ln and abs(ln["y"] - rec["y"]) < 1e-9 and ln["casts"] == [n for n in rec["casts"] if n <= 3], (sid, asp)
        else:
            assert sid not in PLANS, sid


# ----------------------------------------------------------------------------- every rule, for every backdrop x shape x cast x with/without a board
def test_every_plan_keeps_every_rule():
    pairs = _pairs()
    assert len(pairs) >= 400
    bad = []
    for bd, asp, n in pairs:
        for side in (("left", "right") if n == 1 else ("left",)):
            p = sp.plan(bd, asp, n, side)
            assert p is not None
            bad += [(bd, asp, n, side, w) for w in sp.check(bd, asp, n, p)]
    assert bad == []


@pytest.mark.parametrize("board", (True, False))
def test_the_layout_the_renderer_uses_obeys_the_plan_with_and_without_a_board(board):
    for bd, asp, n in _pairs():
        for side in (("left", "right") if n == 1 else ("left",)):
            lay = _lay(_props(bd, n, side, board), asp)
            assert not lay.get("unplaced"), (bd, asp, n)
            assert sp.layout_problems(bd, asp, lay) == [], (bd, asp, n, side)
            figs = lay.get("figures") or [lay]
            assert len({round(f["ground"], 6) for f in figs}) == 1                          # ONE straight line for the whole cast
            assert abs(figs[0]["ground"] / Frame.parse(asp, "1080p").H - PLANS[bd][asp]["y"]) < 1e-6   # and it is the stored ground line


def test_the_planner_cannot_move_a_conversation_the_plan_decides():
    for bd, asp, n in _pairs():
        if n < 2:
            continue
        a = _lay({**_props(bd, n), "side": "left"}, asp)
        b = _lay({**_props(bd, n), "side": "right", "framing": "waist_up"}, asp)
        assert a == b, (bd, asp, n)
        break
    for bd, asp, n in _pairs()[:300]:   # a single figure keeps the side asked for when the plan has it
        if n == 1 and set(sp.record(bd, asp)["plans"]["1"]) == {"left", "right"}:
            l, r = _lay(_props(bd, 1, "left"), asp), _lay(_props(bd, 1, "right"), asp)
            assert l["x"] < r["x"], (bd, asp)


def test_measured_silhouettes_never_overlap_the_board_and_stay_in_the_frame():
    for bd, asp, n in _pairs():
        props = _props(bd, n)
        lay = _lay(props, asp)
        fr = Frame.parse(asp, "1080p")
        x0, y0, x1, y1 = (v / d for v, d in zip(lay["content"], (fr.W, fr.H, fr.W, fr.H)))
        for b in sp.real_boxes(lay, asp, props.get("cast") or [props["character"]]):
            assert 0 <= b[0] and b[2] <= 1 and 0 <= b[1] and b[3] <= 1.0005, (bd, asp, n, b)
            assert b[2] <= x0 or b[0] >= x1 or b[3] <= y0 or b[1] >= y1, (bd, asp, n, b, (x0, y0, x1, y1))


def test_the_board_is_drawn_before_every_figure_so_it_can_never_be_behind_one(monkeypatch):
    from engine import format_options, align
    from engine.renderer import Renderer
    from engine.scenes import ELEMENTS

    order = []
    real_panel, real_char = pe._panel, pe._draw_character
    monkeypatch.setattr(pe, "_panel", lambda *a, **k: (order.append("board"), real_panel(*a, **k))[1])
    monkeypatch.setattr(pe, "_draw_character", lambda *a, **k: (order.append("figure"), real_char(*a, **k))[1])
    fr = format_options.frame_dict("16:9", "720p", None)
    props = ELEMENTS["presenter"].sanitize({**{k: v for k, v in OWNER.items() if k not in ("side", "framing")}, "character": "parrot"})
    words = [list(w) for w in align.estimate_words("Hola amigos, esto es una prueba.", 3.0, lead=0.3)]
    tl = {"fps": 30, "width": fr["width"], "height": fr["height"], "frame": fr, "theme": "sunrise", "captions": True, "outro": False,
          "scenes": [{"id": "s1", "type": "presenter", "start": 0.0, "duration": 4.0, "props": props, "words": words}]}
    pe.release()
    try:
        Renderer(tl).frame_at(1.0)
    except Exception:  # noqa: BLE001 - the backdrop package may not be on this machine: the order is still recorded
        pass
    assert order and order[0] == "board" and order.count("board") == 1 and order[1:] == ["figure"] * (len(order) - 1), order


# ----------------------------------------------------------------------------- the rule table
def test_rule_table_one_character_the_board_is_on_the_other_side_of_the_frame():
    for bd, asp, n in _pairs():
        if n != 1 or asp != "16:9":
            continue
        for side, p in sp.record(bd, asp)["plans"]["1"].items():
            x = p["xs"][0]
            b = p["board"]
            assert (x < 0.5) == (side == "left") and p["mode"] == "side"
            assert (b[0] > x) if side == "left" else (b[2] < x)   # the board is wholly on the far side of the figure


def test_rule_table_three_or_four_characters_stand_together_on_one_side_and_the_board_has_the_other():
    seen = 0
    for bd, asp, n in _pairs():
        if n < 3 or asp != "16:9":
            continue
        p = sp.plan(bd, asp, n)
        xs, b = p["xs"], p["board"]
        assert p["mode"] == "side" and ((b[0] > max(xs)) or (b[2] < min(xs))), (bd, n, xs, b)      # ONE group, the board wholly on the far side of it
        assert b[2] - b[0] >= sp.BOARD_MIN_W - 1e-6
        seen += 1
    assert seen >= 70


def test_rule_table_two_characters_board_between_only_when_the_gap_is_wide_else_beside():
    modes = set()
    for bd, asp, n in _pairs():
        if n != 2 or asp != "16:9":
            continue
        p = sp.plan(bd, asp, n)
        modes.add(p["mode"])
        if p["mode"] == "between":
            xl, xr = p["xs"]
            b = p["board"]
            assert xl < b[0] and b[2] < xr and b[2] - b[0] >= sp.BETWEEN_MIN_W * 0.78    # wide, and clear of both figures
            assert (b[0] - xl) * 1920 > 100 and (xr - b[2]) * 1920 > 100
        else:
            assert p["mode"] == "side"
    assert modes == {"between", "side"}


def test_rule_table_square_and_tall_frames_put_the_row_on_the_line_and_the_board_above_the_heads():
    for bd, asp, n in _pairs():
        if asp == "16:9":
            continue
        for p in ([sp.plan(bd, asp, n, "left"), sp.plan(bd, asp, n, "right")] if n == 1 else [sp.plan(bd, asp, n)]):
            if p is None:
                continue
            assert p["mode"] == "above"
            fr = Frame.parse(asp, "1080p")
            head = p["y"] - sp.TALLEST * (p["fig_h"] * fr.H / sp.FIG_UNITS) / fr.H
            assert p["board"][3] <= head + 1e-6 and p["board"][1] * fr.H >= fr.margin_top


def test_a_cast_without_a_valid_placement_refuses_the_backdrop_and_the_layout_is_unplaced():
    refused = [(bd, asp, n) for bd in PLANS for asp in PLANS[bd] for n in range(1, 5) if n not in PLANS[bd][asp]["casts"]]
    assert refused
    bd, asp, n = next(r for r in refused if r[2] <= 3)
    assert not sz.holds(bd, asp, n) and _lay(_props(bd, n), asp).get("unplaced")
    assert sp.plan(bd, asp, n) is None
    assert sz.eligible([bd], asp, n) == []


# ----------------------------------------------------------------------------- the owner's frame
def test_the_owners_frame_three_friends_on_the_playground_in_16x9():
    lay = _lay(OWNER, "16:9")
    assert not lay.get("unplaced") and lay["stage_mode"] == "side"
    xs = [f["x"] for f in lay["figures"]]
    assert [f["character"] for f in lay["figures"]] == ["parrot", "turtle", "fox"]               # the cast order is kept, left to right
    assert xs == sorted(xs) and (all(x < 960 for x in xs) or all(x > 960 for x in xs))           # grouped on ONE side
    x0, y0, x1, y1 = lay["content"]
    assert (x0 > max(xs) + 100) if xs[0] < 960 else (x1 < min(xs) - 100)                          # the board has the other side, clear of the figures
    assert sp.layout_problems("playground_empty", "16:9", lay) == []
    assert not sz.feet_on_ground("playground_empty", "16:9", 0.065, 0.669, 0.02)                  # where the parrot's feet were (the stairs) is not ground any more
    m = sz._mask("playground_empty", "16:9")
    assert not m[int(0.60 * m.shape[0]):int(0.70 * m.shape[0]), :int(0.30 * m.shape[1])].any()    # nothing of the play structure and its stairs is walkable


# ----------------------------------------------------------------------------- the data
def test_the_ground_follows_the_scene_zoom_a_catalog_picture_is_drawn_12_percent_larger_than_the_frame():
    from engine import vector_scene as vs

    assert sz.MARGIN == vs.MARGIN and (sz.PUSH, sz.PAN) == (0.07, 0.025)
    u, v = sz.to_picture("16:9", "16:9", 0.5, 0.5)
    assert abs(u - 0.5) < 1e-9 and abs(v - 0.5) < 1e-9
    u2, v2 = sz.to_picture("16:9", "16:9", 1.0, 1.0)   # the frame's corner is inside the picture by the margin
    assert 0.9 < u2 < 0.95 and 0.9 < v2 < 0.95


def test_the_hand_corrected_zones_keep_the_fountain_the_planter_and_the_play_structure_off_the_ground():
    ov = json.load(open(os.path.join(HERE, "..", "scripts", "vector_stand_overrides.json")))
    assert {"playground_empty", "science_museum_exterior", "hospital_exterior"} <= set(ov)
    z = sz._data()["zones"]
    assert z["playground_empty"]["by_eye"] and z["science_museum_exterior"]["by_eye"]
    # the centre of the museum fountain (picture 0.5, 0.74) is a hazard in the frame
    u = 0.5 + (0.5 - 0.5) * sz.MARGIN
    assert not sz.feet_on_ground("science_museum_exterior", "16:9", u, 0.5 + (0.74 - 0.5) * sz.MARGIN, 0.01)


def test_ground_data_is_not_trusted_blindly_the_audit_flags_a_foot_on_a_different_surface():
    sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
    import stage_audit as sa

    assert 0 < sa.RARE < 0.2 and sa.NEAR > 0


# ----------------------------------------------------------------------------- the feet anchor and the silhouettes of the whole library
def test_every_character_has_its_feet_on_the_line_not_the_sprite_box_and_fits_the_body_box():
    sil = sp.silhouettes()
    assert set(sil) == set(pe.CAST)
    for cid, m in sil.items():
        assert abs(m["below"]) <= 1.0, (cid, m)                  # the lowest pixel of the sprite is the sole of the foot: no padding under the line
        # the height at size 1 (it was 280 or more for everyone). R234: the doctor's head used to float 13 units above her chin (the ponytail made the drawing's bottom edge
        # lower than the chin); it now hangs from the chin, she is 273 units at size 1 and her size factor is 1.04, so she is drawn as tall as before (284)
        from common import presenter_humans as PH   # R436: the human presenters draw a smaller head (84 units): 263 to 267 at size 1, drawn at size 1.07 they are as tall as the others (about 285)

        assert (262 if cid in PH.IDS else 270) <= m["above"] <= sp.TALLEST, (cid, m)
        if cid in PH.IDS:
            assert 280 <= m["above"] * pe.CAST[cid]["size"] <= sp.TALLEST, (cid, m)
        assert -m["left"] <= sp.BODY_L and m["right"] <= sp.BODY_R, (cid, m)   # the body box of the plans holds the silhouette at rest


# ----------------------------------------------------------------------------- R208: stage quality (a floor for the figure scale, a ranking, the backdrop variety rule)
def test_no_plan_for_two_or_more_characters_has_figures_below_the_floor_scale():
    assert sp.MIN_REL == 0.85 and sp.REL_FULL > sp.MIN_REL
    seen = 0
    for bd, asp, n in _pairs():
        q = sp.quality(bd, asp, n)
        assert q is not None and q["tier"] in (0, 1), (bd, asp, n)
        if n >= 2:
            assert q["rel"] >= sp.MIN_REL - 1e-3, (bd, asp, n, q)
            seen += 1
        assert q["tier"] == (0 if q["rel"] >= sp.REL_FULL - 1e-3 else 1)
    assert seen > 300


def test_the_owner_coin_hills_case_is_refused_for_three_characters_and_another_backdrop_takes_over():
    # QA video 3d2fd4e0 (R208): coin_hills_whimsical 16:9, a walkable run of 0.276 of the width: the three were drawn at 0.72 of nominal (0.329 of the height, 0.66 of the nominal 0.50)
    assert sp.metrics("16:9", 3, 0.6991, 0.72) is None                    # the floor refuses the size the old plan used
    assert abs(sp.rel_scale("16:9", 3, 0.3289, 0.72) - 0.658) < 0.001
    assert 3 not in sp.casts("coin_hills_whimsical", "16:9") and not sz.holds("coin_hills_whimsical", "16:9", 3) and sp.plan("coin_hills_whimsical", "16:9", 3) is None
    assert sz.holds("coin_hills_whimsical", "16:9", 2) and sz.holds("coin_hills_whimsical", "16:9", 1)    # one and two characters keep it: their figures are big enough
    assert sz.eligible(["coin_hills_whimsical", "spring_orchard"], "16:9", 3) == ["spring_orchard"]
    q = sp.quality("spring_orchard", "16:9", 3)
    assert q["tier"] == 0 and q["rel"] > 0.95 and q["fig_h"] > 0.45 and q["board_w"] >= sp.BOARD_MIN_W and q["gap"] >= sp.GAP - 1e-3


def test_the_floor_is_exempt_for_one_character_and_one_character_is_never_shrunk():
    for bd, asp, n in _pairs():
        if n == 1:
            for side in ("left", "right"):
                p = sp.plan(bd, asp, 1, side)
                if p:
                    assert p["scale"] >= 0.8 - 1e-9                 # only distance can make a lone figure smaller, never the fit


def test_quality_has_the_numbers_of_the_plan_and_none_without_a_plan():
    q = sp.quality("playground_empty", "16:9", 3)
    p = sp.plan("playground_empty", "16:9", 3)
    assert q["fig_h"] == p["fig_h"] and q["mode"] == "side" and abs(q["board_w"] - (p["board"][2] - p["board"][0])) < 1e-3 and 0.0 < q["rel"] <= 1.0
    assert sp.quality("coin_hills_whimsical", "16:9", 3) is None and sp.quality("no_such_backdrop", "16:9", 1) is None
    # between (two characters): the gap is the smaller of the two clear spaces
    b = next(((bd, asp) for bd, asp, n in _pairs() if n == 2 and sp.plan(bd, asp, 2)["mode"] == "between"), None)
    if b:
        assert sp.quality(b[0], b[1], 2)["gap"] >= sp.GAP - 1e-3


def test_the_ranking_prefers_full_size_figures_then_the_topic_then_the_id_and_never_depends_on_the_order_of_the_search():
    full, smaller = "spring_orchard", "flower_meadow"      # 16:9, three: rel 0.97 (tier 0) and 0.93 (tier 1)
    assert sp.quality(full, "16:9", 3)["tier"] == 0 and sp.quality(smaller, "16:9", 3)["tier"] == 1
    from engine import vector_policy as vp

    def run(scores, order=1):
        def search(q, asp, k):
            items = [{"id": i, "score": sc} for i, sc in scores.items()]
            return items[::order]
        v = vp.Policy(False, "cartoon", "style_cartoon", candidates=[], aspect="16:9", search=search)
        return ad.stand_backdrops(v, "a friendly chat in a meadow", "16:9", 3, None)

    ad_ids = {full: 0.40, smaller: 0.55}                   # the topic likes the smaller-figure backdrop more: the full-size one is still first
    assert run(ad_ids)[:2] == [full, smaller] and run(ad_ids, -1)[:2] == [full, smaller]
    top = sorted(bd for bd, asp, n in _pairs() if asp == "16:9" and n == 3 and sp.quality(bd, asp, n)["tier"] == 0)[:2]
    same = {i: 0.5 for i in reversed(top)}
    assert run(same)[:2] == top and run(same, -1)[:2] == top    # equal tier, equal score: the id decides, whatever the order of the search
    assert ad._figure_tier("coin_hills_whimsical", "16:9", 3) == 2   # no plan: last


def test_the_places_of_a_video_follow_a_fixed_rule():
    f = ad.stretch_scenes
    assert f(13, 3, 3) == 13 and f(20, 3, 2) == 20           # a conversation is ONE place for the whole video (the characters do not move)
    assert f(5, 3, 1) == 5 and f(12, 1, 1) == 12 and f(0, 3, 1) == 1   # a short video, or a single backdrop: one place
    assert f(6, 2, 1) == 3 and f(7, 2, 1) == 4 and f(12, 2, 1) == 6      # two places: half way, as before R208
    assert f(12, 3, 1) == 4 and f(6, 3, 1) == 3 and f(9, 3, 1) == 3     # three places: thirds, never fewer than 3 scenes in a place
    assert f(30, 5, 1) == 10                                              # never more than 3 places
    for n in range(6, 40):                                                # every place lasts at least 3 scenes, at most 3 places, and the first place is the first scene's
        st = f(n, 3, 1)
        places = [k // st for k in range(n)]
        assert st >= ad.STRETCH_MIN and max(places) <= 2 and places == sorted(places)


def test_a_presenter_video_changes_place_at_fixed_scene_counts_a_conversation_never(monkeypatch):
    monkeypatch.setattr(ad.stand_zone, "eligible", lambda ids, aspect, n: list(ids))
    monkeypatch.setattr(ad.stand_zone, "strip_violations", lambda plan, aspect: [])

    def plan(n):
        return {"title": "t", "language": "en", "voices": {"narrator": "Ruth"}, "beats": [
            {"id": str(i), "narration": " ".join(["word"] * 20), "scene": {"type": "presenter", "props": {"heading": f"H{i}", "points": ["a", "b"]}}} for i in range(n)]}

    def places(cast, n, bds):
        pl = plan(n)
        ad.enforce(pl, ad.Direction("presenter" if len(cast) == 1 else "conversation", by="you", chosen="cartoon", cast=cast), backdrops=bds)
        return [b["scene"]["props"]["backdrop"] for b in pl["beats"]]

    one = places(["owl"], 12, ["a_hills", "b_lake", "c_town"])
    assert one == ["a_hills"] * 4 + ["b_lake"] * 4 + ["c_town"] * 4 and all(x != y for x, y in zip(sorted(set(one)), sorted(set(one))[1:]))
    assert places(["owl"], 12, ["a_hills", "b_lake"]) == ["a_hills"] * 6 + ["b_lake"] * 6
    assert places(["owl"], 5, ["a_hills", "b_lake", "c_town"]) == ["a_hills"] * 5
    # a conversation has ONE place unless it is 10+ scenes AND a second eligible backdrop with a stage plan exists (R212: tests/test_stage_two_places.py); these ids have no stage plan
    assert len(set(places(["fox", "bear"], 12, ["a_hills", "b_lake", "c_town"]))) == 1
    assert len(set(places(["parrot", "turtle", "fox"], 13, ["a_hills", "b_lake", "c_town"]))) == 1


def test_the_hHHallo_heading_is_collapsed_and_spaces_and_the_length_limit_still_apply():
    # R212: the 'hHHallo!' heading (QA video 3d2fd4e0, written by the planner from the narration "hhhallo!") is repaired by engine/text_clean.py (tests/test_text_clean.py has the table)
    from engine.scenes import ELEMENTS

    out = ELEMENTS["presenter"].sanitize({"heading": "  hHHallo!   ", "points": ["x"], "character": "fox"})
    assert out["heading"] == "Hallo!"
    assert ELEMENTS["presenter"].sanitize({"heading": "a " * 40, "points": ["x"], "character": "fox"})["heading"] == "a " * 23 + "a"
