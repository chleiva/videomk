"""R544 (docs/DIAGRAM_V3_R541.md, "R544"): a chain or a loop that the narration says stays a diagram. Offline, deterministic, USD 0: it replays the stored plan of the live QA run of 4 Dec 2026
(tests/fixtures/r544_hurricane_live_plan.json: 17 beats, planner v3, look real, 16:9, pictures On, visual tier 2 in 3) and never calls a model. That run had ZERO diagrams although the prompt
asked for a cause-and-effect chain and the water cycle as a loop: the picture floor counted a diagram as "not a picture" (12 of 17 beats had to be photographs, only 5 beats were left for
stat, scale, versus and everything else) and its repair round turned diagram beats into photographs first; the R541 'specialised types' count also took one more of those five."""
import copy
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from common import ai_knobs, diagram_caps, pictures_choice as pc  # noqa: E402
from engine import diagram_v3_plan as D  # noqa: E402
from engine.v3 import prompts as P, stages  # noqa: E402
from engine.v3.prompts import case as C, genres  # noqa: E402
from tests.test_diagram_v3_r541 import CHAIN, N, RING, plan_of, sc  # noqa: E402

FX = json.load(open(os.path.join(HERE, "fixtures", "r544_hurricane_live_plan.json")))
CHAIN_BEAT, LOOP_BEAT = 2, 8      # "Warm water evaporates, so moist air rises. Clouds and storms build ..." and "Rain feeds rivers, the rivers reach the sea, and the loop starts again."

HURRICANE_CHAIN = {"title": "How a hurricane builds", "nodes": N(("a", "Warm sea water", "waves"), ("b", "Moist air rises", "cloud"), ("c", "Clouds and storms build", "cloud"), ("d", "Wind spins", "wind"), ("e", "Storm strengthens", "zap")),
                   "edges": [["a", "b", "so"], ["b", "c", "then"], ["c", "d", "so"], ["d", "e", "so"]], "cues": [0.3, 1.2, 2.4, 3.6, 4.8]}
WATER_LOOP = {"title": "The water cycle", "nodes": N(("a", "Ocean evaporates"), ("b", "Vapour rises", "cloud"), ("c", "Clouds form", "cloud"), ("d", "Rain falls", "cloud-rain"), ("e", "Rivers reach the sea", "waves")),
              "edges": [["a", "b"], ["b", "c"], ["c", "d"], ["d", "e"], ["e", "a"]], "cues": [0.3, 1.2, 2.4, 3.6, 4.2]}


@pytest.fixture(autouse=True)
def knobs():
    ai_knobs.set({})
    yield
    ai_knobs.set({})


def on():
    ai_knobs.set({"diagram_v3_on": True})


def sheet_beats(chain=True, loop=True):
    """The stored beats as a beat sheet: what the writer chose, with the chain beat and the loop beat as the diagrams they say."""
    out = []
    for i, b in enumerate(FX["beats"]):
        t = b["plan_type"]
        if (i == CHAIN_BEAT and chain) or (i == LOOP_BEAT and loop):
            t = "diagram"
        out.append({"narration": b["narration"], "scene_type": t, "intent": "what the beat shows", "visual": {"evidence": "photo" if t != "diagram" else "chart", "subject": "a storm over the sea"}})
    return out


def full(beats):
    return {"legit": True, "title": "How a hurricane forms", "description": "A chain, a loop and a comparison.", "mood": "tense", "theme": "midnight", "voices": [{"id": "narrator"}], "sources_used": [], "beats": beats}

def test_the_fixture_is_the_live_run_with_no_diagram_and_a_full_floor():
    assert len(FX["beats"]) == 17 and not [b for b in FX["beats"] if b["plan_type"] == "diagram" or b["timeline_type"] == "diagram"]
    assert FX["pictures"]["tier"] == "visual" and FX["pictures"]["share"] == [2, 3]
    beats = sheet_beats(chain=False, loop=False)
    assert pc.floor_verdict(beats, "visual")["pictures"] == 12 == pc.floor_verdict(beats, "visual")["need"]   # not one picture to spare: only five beats were left for everything else


def test_root_cause_the_old_floor_turns_the_chain_and_the_loop_into_photographs():
    beats = sheet_beats()
    probs = pc.floor_problems(beats, "visual")                         # the rule as it was: a diagram is not a picture
    assert {CHAIN_BEAT + 1, LOOP_BEAT + 1} <= {p["beat"] for p in probs}, probs
    assert not pc.floor_verdict(beats, "visual")["ok"]


def test_a_chain_and_a_loop_within_the_limits_count_as_pictures_and_stay():
    beats = sheet_beats()
    assert diagram_caps.keep_beats(beats) == {CHAIN_BEAT, LOOP_BEAT}   # 2 minutes: two diagrams, six beats apart
    probs = pc.floor_problems(beats, "visual", diagrams=True)
    assert probs == [] and pc.floor_verdict(beats, "visual", diagrams=True)["ok"]


def test_the_beat_sheet_check_keeps_them_and_the_specialised_count_no_longer_counts_diagrams():
    on()
    case = C.Case(look="real", pictures="on", picture_tier="visual", web=False)
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=case, minutes=2.0)
    unit = stages.Unit(minutes=2.0)
    sheet = full(sheet_beats())
    hit = [p for p in stages.sheet_problems(run_, unit, copy.deepcopy(sheet)) if p["beat"] in (CHAIN_BEAT + 1, LOOP_BEAT + 1) and p["field"] in ("scene_type", "pictures")]
    assert hit == [], hit
    assert not [p for p in stages.sheet_problems(run_, unit, copy.deepcopy(sheet)) if "diagrams" in p["error"] or "specialised" in p["error"] and p["beat"] in (CHAIN_BEAT + 1, LOOP_BEAT + 1)]


def test_never_two_adjacent_and_never_more_than_one_per_45_seconds():
    on()
    case = C.Case(look="real", pictures="on", picture_tier="visual")
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=case, minutes=2.0)
    unit = stages.Unit(minutes=2.0)
    beats = sheet_beats()
    beats[LOOP_BEAT - 1]["scene_type"] = "diagram"                     # two in a row
    probs = [p for p in stages.sheet_problems(run_, unit, full(beats)) if "too many diagrams" in p["error"]]
    assert len(probs) == 1 and probs[0]["beat"] in (LOOP_BEAT, LOOP_BEAT + 1)
    many = sheet_beats()
    for i in (4, 10, 14):
        many[i]["scene_type"] = "diagram"                              # five in two minutes, not adjacent: the cap is 2
    probs = [p for p in stages.sheet_problems(run_, unit, full(many)) if "too many diagrams" in p["error"]]
    assert len(probs) == 3
    assert diagram_caps.cap(120) == 2 and diagram_caps.cap(40) == 1 and diagram_caps.cap(180) == 4


def test_knob_off_changes_nothing_in_the_checks():
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=C.Case(look="real", pictures="on", picture_tier="visual"), minutes=2.0)
    beats = sheet_beats()
    probs = stages.sheet_problems(run_, stages.Unit(minutes=2.0), full(copy.deepcopy(beats)))
    assert not [p for p in probs if "too many diagrams" in p["error"]]
    assert pc.floor_problems(beats, "visual") == pc.floor_problems(beats, "visual", diagrams=False)
    assert "counts as a picture" not in pc.beat_sheet_note("visual", True, True, False)


def test_the_prompts_say_a_chain_or_loop_is_a_diagram_and_counts_as_a_picture_only_with_the_knob():
    case = C.Case(look="real", pictures="on", picture_tier="visual", images=True, clips=True)
    off = P.menu.scene_menu(case) + genres._pictures_note(case)
    on()
    t = P.menu.scene_menu(case) + genres._pictures_note(case)
    assert "loop" in t and "counts as a picture" in t and "one per 45 seconds" in t and "at most 2 per video" not in t
    assert "counts as a picture" not in off


# ----------------------------------------------------------------------------- the timeline step
def timeline_scenes(weak=()):
    """The stored timeline (durations and types) with the chain and the loop as diagrams (and optional weak ones at the given indices)."""
    out = []
    for i, b in enumerate(FX["beats"]):
        t, props = b["timeline_type"], {"asset": "A%d" % i, "alt": "x"}
        if i == CHAIN_BEAT:
            t, props = "diagram", copy.deepcopy(HURRICANE_CHAIN)
        elif i == LOOP_BEAT:
            t, props = "diagram", copy.deepcopy(WATER_LOOP)
        elif i in dict(weak):
            t, props = "diagram", copy.deepcopy(dict(weak)[i])
        out.append(sc(t, props, i + 1, b["duration"]))
    return out


def test_replay_chain_and_loop_survive_the_timeline_step_with_their_connectives_and_cues():
    on()
    scenes = timeline_scenes()
    rec = D.assign(scenes, plan_of())
    assert scenes[CHAIN_BEAT]["type"] == "diagram" and scenes[LOOP_BEAT]["type"] == "diagram" and rec["converted"] == []
    assert scenes[CHAIN_BEAT]["props"]["diagram_v3"] and scenes[LOOP_BEAT]["props"]["diagram_v3"]
    assert D.refusal(HURRICANE_CHAIN) is None and D.refusal(WATER_LOOP) is None


def test_replay_weak_diagrams_still_convert_and_do_not_use_the_slots_of_the_real_ones():
    on()
    lst = {"title": "Storm facts", "nodes": N(("a", "Wind", "wind"), ("b", "Rain", "cloud-rain"), ("c", "Surge", "waves")), "edges": [], "cues": [0.5, 1.5, 2.5]}
    dates = {"title": "Big storms", "nodes": N(("a", "1900: Galveston"), ("b", "1992: Andrew"), ("c", "2005: Katrina")), "edges": [["a", "b"], ["b", "c"]], "cues": [0.5, 1.5, 2.5]}
    stack = {"title": "Apollo 11 spacecraft", "nodes": N(("a", "Command module"), ("b", "Service module"), ("c", "Lunar module")), "edges": [["a", "b"], ["b", "c"]], "cues": [0.5, 1.5, 2.5]}
    scenes = timeline_scenes(weak=[(5, lst), (12, dates), (15, stack)])
    rec = D.assign(scenes, plan_of())
    assert [scenes[i]["type"] for i in (5, 12, 15)][1] == "timeline" and scenes[5]["type"] in ("icons", "bullets") and scenes[15]["type"] == "bullets"
    assert {c["why"] for c in rec["converted"]} == {"list", "dates", "stack"}
    assert scenes[CHAIN_BEAT]["type"] == "diagram" and scenes[LOOP_BEAT]["type"] == "diagram"


def test_replay_over_the_cap_the_weakest_go_and_two_adjacent_keep_the_stronger():
    on()
    scenes = timeline_scenes(weak=[(3, HURRICANE_CHAIN), (13, CHAIN)])    # chain at 2, another at 3 (adjacent), loop at 8, two more at 13: cap 2 in about 2 minutes
    rec = D.assign(scenes, plan_of())
    kept = [i for i, s in enumerate(scenes) if s["type"] == "diagram"]
    assert len(kept) == 2 and all(b - a > 1 for a, b in zip(kept, kept[1:])), kept
    assert rec["converted"] and all(c["why"] in ("too many", "adjacent") for c in rec["converted"])


def test_the_delivery_record_counts_a_v3_diagram_for_the_floor():
    on()
    scenes = timeline_scenes()
    D.assign(scenes, plan_of())
    for i, s in enumerate(scenes):   # sourcing delivered every picture
        if s["type"] in ("image", "gallery", "clip") and FX["beats"][i]["timeline_type"] in ("image", "gallery", "clip"):
            s["props"] = {**s["props"], "asset": "A%d" % i, "assets": ["a"]}
    tl = {"scenes": [{"type": s["type"], "duration": s["duration"], "props": s["props"]} for s in scenes]}
    plan = {"pictures": {"resolved": "on", "tier": "visual", "planned": {"pictures": 12}}}
    got = pc.timeline_settle(plan, tl)
    assert got["diagrams"] == 2 and got["floor_ok"] is (got["scenes"] + 2 >= 12)
    ai_knobs.set({})
    assert "diagrams" not in pc.timeline_settle({"pictures": {"resolved": "on", "tier": "visual", "planned": {"pictures": 12}}}, tl)
