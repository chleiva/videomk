"""R212 (owner, 29 Nov 2026): a conversation of 2+ characters changes place ONCE, at a chapter boundary, from 10 presenter scenes on (art_direction.two_places).

Deterministic and read-only on what the planner already emits (`beat["chapter"]`): no prompt rule, no model call. The new backdrop comes from the eligible set (the ranking of `stand_backdrops`),
differs from the first, holds the same number of characters, and follows every stage rule of docs/CARTOON_STAGE_PLANS_2026-11-29.md because its layout is its own stored stage plan.
"""
import json
import os
import random
from types import SimpleNamespace

import pytest

from engine import art_direction as ad
from engine import stage_plan as sp
from engine import stand_zone as sz
from engine.frame import Frame
from engine.scenes.elements import presenter as pe

HERE = os.path.dirname(os.path.abspath(__file__))
CAST4 = ["fox", "bear", "owl", "cat"]
CASTS = {1: ["owl"], 2: ["fox", "bear"], 3: ["parrot", "turtle", "fox"], 4: CAST4}


def _lay(props, aspect, captions=True):
    fr = Frame.parse(aspect, "1080p")
    return pe.layout(props, SimpleNamespace(frame=fr, captions=captions, top=fr.margin_top, bottom=fr.content_bottom(captions), box=fr.box(captions)))


def _beats(n, chapters=(), held_every=0):
    """n presenter beats with the structure the planner emits: `chapter` on the first beat of a chapter, a new heading per beat (or a held repeat every `held_every`)."""
    out = []
    for i in range(n):
        held = bool(held_every) and i % held_every == held_every - 1
        props = {"heading": f"H{i - 1 if held else i}", "points": ["a", "b"]}
        if held:
            props["held"] = True
        out.append({"id": str(i), "narration": " ".join(["word"] * 20), **({"chapter": f"C{i}"} if i in chapters else {}), "scene": {"type": "presenter", "props": props}})
    return out


def _ranked(aspect, n):
    """The eligible backdrops of a cast size in the order stand_backdrops ranks them (full-size figures first, then the id; the topic is equal)."""
    return sorted(sz.capable(aspect, n), key=lambda b: (ad._figure_tier(b, aspect, n), b))


def _stands(aspect, n, limit=None):
    """Deterministic stand lists [first, a, b]: every `step`-th backdrop of the ranked set first, followed by the next two."""
    r = _ranked(aspect, n)
    step = 1 if limit is None else max(1, len(r) // limit)
    return [[r[i], r[(i + 1) % len(r)], r[(i + 2) % len(r)]] for i in range(0, len(r), step)]


# ----------------------------------------------------------------------------- where the cut is: only what the planner emits
def test_a_conversation_under_10_scenes_never_changes_place():
    for n in range(0, ad.TWO_PLACE_FROM):
        assert ad.conversation_cut(_beats(n, chapters=range(0, n, 3))) is None
    assert ad.conversation_cut(_beats(10, chapters={0, 5}))[:2] == (5, 5)


@pytest.mark.parametrize("n", range(10, 41))
def test_the_cut_is_the_chapter_break_nearest_the_middle_at_most_one_and_never_leaves_fewer_than_3_scenes(n):
    for chapters in (set(range(0, n, 4)), set(range(0, n, 7)), {0}, set(), {0, 1, 2, n - 2, n - 1}, set(random.Random(n).sample(range(n), 4))):
        beats = _beats(n, chapters)
        cut = ad.conversation_cut(beats)
        usable = [k for k in range(ad.STRETCH_MIN, n - ad.STRETCH_MIN + 1) if k in chapters]
        if usable:
            assert cut is not None and cut[2] == "chapter" and cut[0] in usable
            assert abs(cut[0] - n / 2) == min(abs(k - n / 2) for k in usable)   # the nearest one to the middle
        else:   # no usable chapter break: the nearest-the-middle scene whose content is new (every beat here has its own heading)
            assert cut is not None and cut[2] == "topic" and abs(cut[0] - n / 2) <= 0.5
        assert ad.STRETCH_MIN <= cut[0] <= n - ad.STRETCH_MIN and cut[1] == cut[0]


def test_without_chapters_a_held_repeat_or_a_talk_only_scene_is_not_a_topic_break():
    beats = _beats(12, held_every=2)   # every second scene repeats the one before
    beats[6]["scene"]["props"] = {"talk": True}
    cut = ad.conversation_cut(beats)
    p, q = beats[cut[0]]["scene"]["props"], beats[cut[0] - 1]["scene"]["props"]
    assert cut[2] == "topic" and not p.get("held") and p.get("heading") and p != q
    same = _beats(12)
    for b in same:
        b["scene"]["props"] = {"heading": "Same", "points": ["a"]}
    assert ad.conversation_cut(same) is None   # one topic all the way: no break, one place


def test_a_chapter_on_a_scene_without_a_character_moves_to_the_next_character_scene():
    beats = _beats(14)
    beats.insert(7, {"id": "v", "narration": "x", "chapter": "Next part", "scene": {"type": "vector_scene", "props": {"catalog_id": "playground_empty"}}})
    cut = ad.conversation_cut(beats)
    assert cut[2] == "chapter" and cut[0] == 7 and cut[1] == 8   # the 8th character scene is beat 8 (index 7 is the vector scene)


# ----------------------------------------------------------------------------- the second place
def test_the_second_place_differs_holds_the_same_n_and_prefers_the_best_tier_then_the_same_sides():
    for aspect in ("16:9", "1:1"):
        for n in (2, 3, 4):
            for stand in _stands(aspect, n):
                b = ad.second_place(stand, aspect, n)
                assert b in stand[1:] and b != stand[0] and sp.plan(b, aspect, n) is not None
                others = [o for o in stand[1:] if o != stand[0]]
                best_tier = min(ad._figure_tier(o, aspect, n) for o in others)
                assert ad._figure_tier(b, aspect, n) == best_tier
                same = [o for o in others if ad._figure_tier(o, aspect, n) == best_tier and sp.slot_sides(o, aspect, n) == sp.slot_sides(stand[0], aspect, n)]
                if same:
                    assert sp.slot_sides(b, aspect, n) == sp.slot_sides(stand[0], aspect, n)
                assert ad.second_place(list(stand), aspect, n) == b   # deterministic
    assert ad.second_place(["playground_empty"], "16:9", 3) is None and ad.second_place([], "16:9", 3) is None
    assert ad.second_place(["playground_empty", "playground_empty"], "16:9", 3) is None   # never the same place twice
    assert ad.second_place(["playground_empty", "no_such_backdrop"], "16:9", 3) is None   # no stage plan: not eligible


def test_one_character_videos_keep_the_existing_sharing_rule_untouched():
    assert ad.two_places(_beats(30, {0, 10, 20}), ["playground_empty", "rainbow_meadow", "spring_orchard"], "16:9", 1) is None
    f = ad.stretch_scenes
    assert f(12, 3, 1) == 4 and f(12, 2, 1) == 6 and f(5, 3, 1) == 5 and f(30, 5, 1) == 10   # as R208
    assert f(40, 3, 3) == 40 and f(40, 3, 2) == 40                                             # the conversation's stretch is unchanged: the change of place is two_places


# ----------------------------------------------------------------------------- the property: for N = 2, 3, 4 and 10 to 40 scenes
@pytest.mark.parametrize("n_cast", [2, 3, 4])
def test_two_places_property_over_the_stage_plans_n_2_3_4_and_10_to_40_scenes(n_cast):
    aspect = "16:9"
    stands = _stands(aspect, n_cast, limit=12)
    assert len(stands) >= 6
    for stand in stands:
        for n in range(10, 41):
            for chapters in (set(range(0, n, 6)), set()):
                beats = _beats(n, chapters)
                tp = ad.two_places(beats, stand, aspect, n_cast)
                assert tp is not None, (stand, n)
                places = [tp["first"] if k < tp["cut"] else tp["second"] for k in range(n)]
                assert sum(1 for a, b in zip(places, places[1:]) if a != b) == 1                    # at most ONE change per video (exactly one here)
                assert places[0] == stand[0] and tp["second"] != tp["first"]
                assert places.count(tp["first"]) >= ad.STRETCH_MIN and places.count(tp["second"]) >= ad.STRETCH_MIN
                assert tp["by"] == ("chapter" if chapters else "topic")
        # the two layouts the viewer sees (the cast, the figures, the board): every stage rule holds in both
        tp = ad.two_places(_beats(20, {0, 10}), stand, aspect, n_cast)
        cast = CASTS[n_cast]
        lays = []
        for bd in (tp["first"], tp["second"]):
            for speaker in cast:
                props = {"character": speaker, "side": "left", "backdrop": bd, "cast": cast, "heading": "H", "points": ["a", "b"]}
                lay = _lay(props, aspect)
                assert not lay.get("unplaced")
                assert sp.layout_problems(bd, aspect, lay) == [], (bd, sp.layout_problems(bd, aspect, lay))   # feet on the ground and on the line, no overlap with the board
                figs = lay["figures"]
                assert [f["character"] for f in figs] == cast                                              # the same characters, in the same order
                assert [f["x"] for f in figs] == sorted(f["x"] for f in figs)                              # left to right in cast order
                assert len({round(f["ground"], 6) for f in figs}) == 1                                     # ONE ground line
                assert abs(figs[0]["ground"] / Frame.parse(aspect, "1080p").H - sp.plan(bd, aspect, n_cast)["y"]) < 1e-9
            lays.append(lay)
        a, b = lays
        assert [f["character"] for f in a["figures"]] == [f["character"] for f in b["figures"]]
        if sp.slot_sides(tp["first"], aspect, n_cast) == sp.slot_sides(tp["second"], aspect, n_cast):
            sides = lambda lay: [f["x"] < Frame.parse(aspect, "1080p").W / 2 for f in lay["figures"]]
            assert sides(a) == sides(b)                                                                   # every character on the same side of the frame across the cut


def test_the_silhouettes_of_both_places_stay_on_the_ground_clear_of_the_board_and_inside_the_frame():
    aspect, n_cast = "16:9", 3
    cast = CASTS[3]
    fr = Frame.parse(aspect, "1080p")
    for stand in _stands(aspect, n_cast, limit=6):
        tp = ad.two_places(_beats(20, {0, 10}), stand, aspect, n_cast)
        for bd in (tp["first"], tp["second"]):
            lay = _lay({"character": cast[0], "side": "left", "backdrop": bd, "cast": cast, "heading": "H", "points": ["a", "b"]}, aspect)
            x0, y0, x1, y1 = (v / d for v, d in zip(lay["content"], (fr.W, fr.H, fr.W, fr.H)))
            for bx in sp.real_boxes(lay, aspect, cast):
                assert 0 <= bx[0] and bx[2] <= 1 and 0 <= bx[1] and bx[3] <= 1.0005
                assert bx[2] <= x0 or bx[0] >= x1 or bx[3] <= y0 or bx[1] >= y1


# ----------------------------------------------------------------------------- through enforce (the real path), and the saved QA video
def _plan(n, chapters, cast):
    return {"title": "t", "language": "en", "voices": {c: "Ruth" for c in cast} if len(cast) > 1 else {"narrator": "Ruth"},
            "beats": [{**b, "speaker": cast[i % len(cast)] if len(cast) > 1 else None} for i, b in enumerate(_beats(n, chapters))]}


@pytest.mark.parametrize("n_cast", [1, 2, 3])
def test_enforce_applies_the_two_places_to_a_conversation_and_leaves_shorter_videos_and_presenters_alone(n_cast):
    cast = CASTS[n_cast]
    stand = _ranked("16:9", max(n_cast, 2))[:3]
    for n in (9, 10, 11, 24, 40):
        pl = _plan(n, set(range(0, n, 5)), cast)
        for b in pl["beats"]:
            if b["speaker"] is None:
                b.pop("speaker")
        ad.enforce(pl, ad.Direction("presenter" if n_cast == 1 else "conversation", by="you", chosen="cartoon", cast=cast), backdrops=list(stand), aspect="16:9")
        places = [b["scene"]["props"]["backdrop"] for b in pl["beats"]]
        changes = sum(1 for a, b in zip(places, places[1:]) if a != b)
        assert not [r for r in pl["look"]["repairs"] if str(r.get("why", "")).startswith("stand zone")]   # the hard check removed nothing
        if n_cast == 1:
            assert places == [stand[min(2, k // ad.stretch_scenes(n, 3, 1))] for k in range(n)] if n >= 6 else len(set(places)) == 1   # the sharing rule of R208
            assert "places" not in pl["look"]
        elif n < ad.TWO_PLACE_FROM:
            assert changes == 0 and "places" not in pl["look"]
        else:
            tp = pl["look"]["places"]
            assert changes == 1 and places[0] == stand[0] and places[tp["cut"]] == tp["second"] != tp["first"] and places[tp["cut"] - 1] == tp["first"]
            assert tp["by"] == "chapter" and pl["beats"][tp["beat"]].get("chapter")
            assert pl["vector"]["backdrops"] == sorted(set(places)) if isinstance(pl.get("vector"), dict) else True
            again = json.dumps([b["scene"]["props"]["backdrop"] for b in pl["beats"]])
            ad.enforce(pl, ad.Direction("conversation", by="you", chosen="cartoon", cast=cast), backdrops=list(stand), aspect="16:9")   # the second pass the director makes: same result
            assert json.dumps([b["scene"]["props"]["backdrop"] for b in pl["beats"]]) == again


def test_a_conversation_with_only_one_eligible_backdrop_stays_in_one_place():
    cast = CASTS[3]
    pl = _plan(24, {0, 12}, cast)
    ad.enforce(pl, ad.Direction("conversation", by="you", chosen="cartoon", cast=cast), backdrops=["playground_empty"], aspect="16:9")
    assert {b["scene"]["props"]["backdrop"] for b in pl["beats"]} == {"playground_empty"} and "places" not in pl["look"]


def test_the_saved_qa_video_90_scenes_8_chapters_changes_place_once_at_chapter_44():
    fx = json.load(open(os.path.join(HERE, "fixtures", "stage", "qa_c1b69abd_structure.json")))
    beats = [{"chapter": b["chapter"], "scene": {"type": "presenter", "props": {**{k: b[k] for k in ("heading", "points", "image_query") if b[k]}, **({"held": True} if b["held"] else {})}}} for b in fx["beats"]]
    assert len(beats) == 90 and sum(1 for b in beats if b["chapter"]) == 8
    stand = sz.eligible(fx["candidates"], "16:9", 3)
    tp = ad.two_places(beats, stand, "16:9", 3)
    assert tp == {"cut": 44, "beat": 44, "by": "chapter", "first": "playground_empty", "second": "rainbow_meadow"}
    assert beats[44]["chapter"] == "Colours and animals with a funny mix-up"
