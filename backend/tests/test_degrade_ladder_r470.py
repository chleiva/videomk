"""Slice 6 of docs/AI_FLOW_REDESIGN.md (R470): brief problems in the repair rounds, the degrade ladder, the best valid script, the refund hook. Knob `degrade_ladder_on`.

Deterministic: no model, no network, no AWS, USD 0.00. The model's answers are the recorded shapes of tests/fixtures/v3 (the same `Fake` as tests/test_v3_director.py), broken on
purpose where a repair or a rung is to be exercised; the expected delivery record is a golden file (tests/fixtures/degrade_ladder/record_golden.json)."""
import copy
import inspect
import json
import os

import pytest

from common import ai_knobs, creative_brief, delivery, edit_refund, plans
from engine import brief_problems as bp, degrade, plan as plan_mod
from engine.handlers import plan_handler
from engine.v3 import stages
from tests.test_v3_director import Fake, broken, env, fixture, restore_research, run   # noqa: F401 - `env` and `restore_research` are autouse fixtures of the director's tests

HERE = os.path.dirname(__file__)
GOLDEN = os.path.join(HERE, "fixtures", "degrade_ladder", "record_golden.json")
CORPUS = json.load(open(os.path.join(HERE, "fixtures", "degrade_ladder", "wishes_corpus.json"), encoding="utf-8"))
ON = {"degrade_ladder_on": True, "delivery_record_on": True, "creative_brief_on": True}


@pytest.fixture(autouse=True)
def knobs():
    creative_brief.use(None)
    ai_knobs.set({})
    yield
    ai_knobs.set({})
    creative_brief.use(None)


def on(**more):
    ai_knobs.set({**ON, **more})


class Fake(Fake):   # noqa: F811 - the director's Fake, also answering a request that must write no prompt-cache entry (`cache=False`: the extra repair round)
    def __call__(self, system, messages, *, cache=True, **kw):
        return super().__call__(system, messages, **kw)


# ====================================================================================================== the ladder is data
def test_the_knob_exists_is_off_by_default_and_travels_with_the_ai_knobs():
    assert degrade.KNOB == "degrade_ladder_on" and degrade.KNOB in ai_knobs.BOOL
    assert plans.KNOBS[degrade.KNOB][0] is False
    assert ai_knobs.from_config({degrade.KNOB: True}) == {degrade.KNOB: True} and ai_knobs.from_config({degrade.KNOB: "yes"}) == {}
    assert degrade.on() is False
    on()
    assert degrade.on() is True


@pytest.mark.parametrize("element", ["chart", "map", "equation", "diagram"])
def test_a_scene_ladder_is_retry_then_simpler_then_another_visual_and_the_text_card_last(element):
    rungs = degrade.LADDERS[element]
    assert [r["kind"] for r in rungs] == list(degrade.RUNG_KINDS) and [r["rung"] for r in rungs] == [1, 2, 3, 4]
    assert rungs[0]["code"] is None and rungs[-1]["kind"] == "text_card" and rungs[-1]["delivered"] == "text card"
    assert len({r["code"] for r in rungs[1:]}) == 3


def test_the_script_and_fact_ladders_are_in_the_order_the_owner_approved():
    assert [r["kind"] for r in degrade.LADDERS["script"]] == ["retry", "deterministic", "best_valid", "extra_repair", "fail"]
    assert [r["kind"] for r in degrade.LADDERS["fact"]] == ["supported", "stated_generally", "sentence_dropped", "kept_unchecked"]
    assert degrade.LENGTH_MARGIN == 0.10 and degrade.EXTRA_ROUND == 1 and stages.MAX_ROUNDS == 2   # the two rounds per stage stay; ONE more only beyond the 10 % rule


def test_every_rung_has_a_typed_code_with_a_plain_line_in_english_and_spanish():
    codes = [r["code"] for rungs in degrade.LADDERS.values() for r in rungs if r["code"]] + list(degrade.BUDGET_CODES.values()) + ["timeline_as_dated_card", "element_refused_swapped", "fact_sentence_dropped"]
    for code in codes:
        if code == "script_failed_length":   # the last rung of the script is a failed, refunded video: it has no record (the row's `plan_failed_code` says it)
            continue
        assert code in delivery.CODES, code
        field, status, reason, _ = delivery.CODES[code]
        if status is None:
            continue
        assert status == "adapted" and reason in delivery.REASON_TEXT, code
    new = [k for k in delivery.REASON_TEXT if k.split("_as_")[0] in ("chart", "map", "equation", "diagram", "timeline") or k.endswith("_simpler")
           or k.startswith(("script_", "structure_", "element_", "fact_sentence"))]
    assert len(new) >= 25
    for key in new:
        en, es = delivery.REASON_TEXT[key]["en"], delivery.REASON_TEXT[key]["es"]
        assert en and es and en != es and en.endswith(".") and es.endswith("."), key
        entry = {"field": "elements.chart", "asked": "chart", "delivered": "55 s", "reason": key}
        assert "{" not in delivery.line(entry, "en") and "{" not in delivery.line(entry, "es")
    assert set(degrade.FAMILY.values()) == {"chart", "map", "equation", "diagram"} and all(t in plan_mod.SCENE_TYPES for t in degrade.FAMILY)


# ====================================================================================================== the rungs of a scene: exhaustive table
#  (scene type asked, the writer's props, narration) -> (rung kind, code, scene type delivered)
SCENES = [
    # ---- charts
    ("chart", {"kind": "bar", "title": "Cases", "labels": ["1960", "1980", "2000"], "values": [441, "many", 0.1]}, "Cases fell.", "simpler", "chart_simpler", "chart"),
    ("chart", {"data": [{"name": "2020", "value": 3}, {"name": "2021", "value": 5}]}, "It grew.", "simpler", "chart_simpler", "chart"),
    ("pie", {"slices": [{"label": "Rent", "value": 60}, {"label": "Food", "value": 40}]}, "Most goes to rent.", "simpler", "chart_simpler", "chart"),
    ("area", {"series": [["Q1", 10], ["Q2", 14], ["Q3", 9]]}, "Sales moved.", "simpler", "chart_simpler", "chart"),
    ("stacked", {"rows": [{"category": "A", "total": 7}, {"category": "B", "total": 9}]}, "Two groups.", "simpler", "chart_simpler", "chart"),
    ("scatter", {"points": [{"x": "a", "y": 1}, {"x": "b", "y": 2}]}, "They rise together.", "simpler", "chart_simpler", "chart"),
    ("bar_race", {"bars": [{"name": "Tokyo", "value": 37}, {"name": "Delhi", "value": 32}]}, "Tokyo leads.", "simpler", "chart_simpler", "chart"),
    ("chart", {"title": "Prices", "data": [{"name": "2020", "value": 3}], "unit": "%"}, "Prices were flat.", "other_visual", "chart_as_stat", "stat"),
    ("chart", {"labels": ["a", "b", "c"], "values": ["x"]}, "Sales rose 40% in 2024.", "other_visual", "chart_as_stat", "stat"),
    ("chart", {}, "About 3 million people moved that year.", "other_visual", "chart_as_stat", "stat"),
    ("pie", {"value": "72%", "label": "of the budget"}, "Most of it.", "other_visual", "chart_as_stat", "stat"),
    ("chart", {}, "Nothing to count here at all, friends.", "text_card", "chart_as_text_card", "title"),
    ("chart", {"labels": ["a"], "values": ["x"]}, "It has 3 parts.", "text_card", "chart_as_text_card", "title"),   # a bare small number says nothing: no card invents its meaning
    ("chart", None, "No props came back.", "text_card", "chart_as_text_card", "title"),
    # ---- maps
    ("map", {"mode": "route", "stops": ["Lisbon"]}, "We start in Lisbon.", "simpler", "map_simpler", "map"),
    ("map", {"places": ["Peru", "Chile"], "title": "The Andes"}, "Along the Andes.", "simpler", "map_simpler", "map"),
    ("map", {"arcs": [{"from": "Rome"}]}, "From Rome.", "simpler", "map_simpler", "map"),
    ("map", {"mode": "points", "points": [[12.5, 41.9]]}, "A dot on the coast.", "text_card", "map_as_text_card", "title"),   # coordinates are not a name
    ("map", {}, "Somewhere far away.", "text_card", "map_as_text_card", "title"),
    # ---- equations
    ("equation", {"steps": [{"formula": "E = mc^2", "note": "energy"}, {"formula": "\\frac{1}{"}]}, "Energy equals mass.", "simpler", "equation_simpler", "equation"),
    ("equation", {"steps": ["a^2 + b^2 = c^2", "\\sqrt{"]}, "The squares add up.", "simpler", "equation_simpler", "equation"),
    ("equation", {"formula": "\\frac{"}, "A fraction.", "text_card", "equation_as_text_card", "title"),   # typesetting commands are never shown as text
    ("equation", {}, "No formula came back.", "text_card", "equation_as_text_card", "title"),
    # ---- diagrams and their family
    ("diagram", {"nodes": ["Seed", "Sprout", "Tree"]}, "A seed becomes a tree.", "simpler", "diagram_simpler", "diagram"),
    ("flowchart", {"steps": ["Mix", "Bake", "Cool"]}, "Mix, bake, cool.", "simpler", "diagram_simpler", "diagram"),
    ("steps", {"items": [{"title": "Sign up"}, {"title": "Pay"}]}, "Two steps.", "simpler", "diagram_simpler", "diagram"),
    ("sequence", {"stages": [{"name": "Egg"}, {"name": "Larva"}, {"name": "Adult"}]}, "Three stages.", "simpler", "diagram_simpler", "diagram"),
    ("funnel", {"stages": [{"label": "Visitors", "value": 1000}, {"label": "Buyers", "value": 30}]}, "Few buy.", "simpler", "diagram_simpler", "diagram"),
    ("timeline", {"events": ["1969: Moon landing", {"year": 1972, "text": "Last crewed landing"}]}, "From 1969 to 1972.", "simpler", "diagram_simpler", "timeline"),
    ("timeline", {"events": [{"date": "1969", "label": "Moon"}]}, "In 1969.", "text_card", "diagram_as_text_card", "title"),
    ("diagram", {"nodes": [{"id": "a", "label": "Only one"}]}, "One thing.", "text_card", "diagram_as_text_card", "title"),
    ("diagram", {}, "Nothing came back.", "text_card", "diagram_as_text_card", "title"),
]


@pytest.mark.parametrize("stype,props,narration,kind,code,to", SCENES)
def test_a_refused_scene_lands_on_the_expected_rung(stype, props, narration, kind, code, to):
    scene, step = degrade.scene(stype, props, narration)
    assert (step["kind"], step["code"], scene["type"], step["to"]) == (kind, code, to, to)
    assert step["element"] == degrade.FAMILY[stype] and step["rung"] == degrade.rung(step["element"], kind)["rung"]
    assert plan_mod.sanitize_props(scene["type"], copy.deepcopy(scene["props"])) == scene["props"]   # what a rung delivers is a scene the engine accepts as it is
    wrapped, step2 = degrade.scene(stype, {degrade.RAW: props} if isinstance(props, dict) else props, narration)
    assert (wrapped, step2) == (scene, step)   # the props stage's wrapper is read the same way


OTHER = [
    ("chart", {"kind": "bar", "title": "US measles cases", "labels": ["1960", "1980"], "values": [441.0, 13.5], "unit": "k", "highlight": 1}, "Cases fell.", "chart_as_stat", "stat"),
    ("map", {"mode": "focus", "focus": ["Kyoto", "Nara"], "title": "Old capitals"}, "Two old capitals.", "map_as_photo", "image"),
    ("equation", {"steps": [{"formula": "E = mc^2", "note": "energy"}]}, "Energy.", "equation_as_formula_card", "title"),
    ("diagram", {"title": "Water", "nodes": [{"id": "a", "label": "Rain"}, {"id": "b", "label": "River"}, {"id": "c", "label": "Sea"}], "edges": [["a", "b"]]}, "Rain to sea.", "diagram_as_list", "bullets"),
    ("flowchart", {"steps": ["Mix", "Bake"]}, "Mix then bake.", "diagram_as_list", "bullets"),
    ("timeline", {"events": [{"date": "1796", "label": "First vaccine"}, {"date": "1885", "label": "Rabies vaccine"}]}, "Two dates.", "diagram_as_list", "bullets"),
]


@pytest.mark.parametrize("stype,props,narration,code,to", OTHER)
def test_when_the_same_kind_is_not_allowed_the_ladder_starts_at_another_visual_that_carries_the_same_information(stype, props, narration, code, to):
    scene, step = degrade.scene(stype, props, narration, start="other_visual")
    assert (step["kind"], step["code"], scene["type"]) == ("other_visual", code, to)
    shown = json.dumps(scene["props"], ensure_ascii=False)
    if stype == "chart":
        assert scene["props"] == {"value": "13.5 k", "label": "1980 · US measles cases"}   # the highlighted point, with its unit, label and the chart's title
    if stype == "map":
        assert scene["props"]["image_query"] == "Kyoto" and "Kyoto, Nara" in scene["props"]["alt"]
    if stype == "equation":
        assert scene["props"] == {"title": "E = mc^2", "subtitle": "energy"}
    if stype == "flowchart":
        assert scene["props"]["items"] == ["1. Mix", "2. Bake"]   # parts that follow one another are numbered
    if stype == "diagram":
        assert scene["props"]["items"] == ["Rain", "River", "Sea"] and scene["props"]["heading"] == "Water"
    if stype == "timeline":
        assert "1796: First vaccine" in shown and "1885: Rabies vaccine" in shown


def test_a_rung_never_invents_a_number_a_name_or_a_formula():
    for stype, props, narration, kind, code, to in SCENES:
        scene, step = degrade.scene(stype, props, narration)
        if step["kind"] == "text_card":
            assert scene == plan_mod._fallback_scene(narration)   # noqa: SLF001 - the card of before, word for word
            continue
        source = json.dumps(props, ensure_ascii=False) + " " + narration
        for value in _leaves(scene["props"]):
            if isinstance(value, str) and value and value not in ("bar", "line", "focus", "in"):
                for token in [t for t in value.replace("·", " ").replace(":", " ").split() if any(c.isalnum() for c in t)]:
                    core = token.strip(".,%")
                    assert core in source or core.rstrip("0").rstrip(".") in source or token[:-1].isdigit(), (stype, token)


def _leaves(x):
    if isinstance(x, dict):
        for k, v in x.items():
            if k not in ("id", "edges"):
                yield from _leaves(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _leaves(v)
    else:
        yield x


@pytest.mark.parametrize("stype", sorted(set(plan_mod.SCENE_TYPES) - set(degrade.FAMILY)))
def test_a_scene_type_without_a_ladder_is_left_to_what_the_engine_did(stype):
    assert degrade.scene(stype, {}, "Some narration here.") is None and degrade.ladder_of(stype) is None


# ====================================================================================================== plan validation: knob off = as before, knob on = the ladder
def _beat(scene, text="The numbers fell from four hundred to almost nothing in forty years."):
    return {"narration": text, "scene": scene}


RAW = {"legit": True, "title": "Measles", "mood": "calm", "beats": [
    _beat({"type": "title", "props": {"title": "Measles", "subtitle": ""}}),
    _beat({"type": "chart", "props": {"kind": "bar", "title": "Cases", "labels": ["1960", "1980", "2000"], "values": [441, "a lot", 0.1]}}),
    _beat({"type": "diagram", "props": {"nodes": ["Germ", "Cell", "Antibody"]}}),
    _beat({"type": "equation", "props": {"formula": "\\frac{"}}, "A formula nobody can read stays out of the video for good."),
    _beat({"type": "map", "props": {"mode": "route", "stops": ["Lisbon"]}}),
    _beat({"type": "quote", "props": {}}),
]}
OFF_NOTES = ["beat 1: scene replaced (not a number: 'a lot')", "beat 2: scene replaced ('str' object has no attribute 'get')", "beat 3: scene replaced (unsupported character '\\\\')",
             "beat 4: scene replaced (route needs at least two stops)", "beat 5: scene replaced (quote is empty)"]


def test_knob_off_a_refused_scene_is_the_title_card_of_before_with_the_same_notes():
    def boom(*a, **k):
        raise AssertionError("the ladder must not be called with the knob off")
    real = degrade.scene
    degrade.scene = boom
    try:
        plan, warnings = plan_mod.validate_plan(copy.deepcopy(RAW))
    finally:
        degrade.scene = real
    assert [b["scene"]["type"] for b in plan["beats"]] == ["title"] * 6
    assert [str(w) for w in warnings if "scene replaced" in w] == OFF_NOTES
    assert {delivery.classify(w)["code"] for w in warnings if "scene replaced" in w} == {"scene_replaced"}
    assert plan["beats"][1]["scene"] == plan_mod._fallback_scene(RAW["beats"][1]["narration"])   # noqa: SLF001


def test_knob_on_each_element_lands_on_its_rung_and_the_note_is_typed():
    on()
    plan, warnings = plan_mod.validate_plan(copy.deepcopy(RAW))
    assert [b["scene"]["type"] for b in plan["beats"]] == ["title", "chart", "diagram", "title", "map", "title"]
    got = {c["scene"]: c for c in delivery.codes(warnings) if c.get("scene")}
    assert (got[2]["code"], got[2]["asked"], got[2]["delivered"], got[2]["rung"], got[2]["to"]) == ("chart_simpler", "chart", "simpler chart", 2, "chart")
    assert (got[3]["code"], got[3]["rung"]) == ("diagram_simpler", 2) and (got[5]["code"], got[5]["rung"]) == ("map_simpler", 2)
    assert (got[4]["code"], got[4]["rung"], got[4]["delivered"]) == ("equation_as_text_card", 4, "text card")   # the card is still possible, LAST, and it has its own code
    assert got[6]["code"] == "scene_replaced"   # a type without a ladder: as before
    assert plan["beats"][1]["scene"]["props"]["labels"] == ["1960", "2000"] and plan["beats"][1]["scene"]["props"]["values"] == [441.0, 0.1]   # only the pairs that ARE numbers
    assert [str(w) for w in warnings if "scene replaced" in w] == [OFF_NOTES[2], OFF_NOTES[4]]   # a scene that ends as a card keeps its sentence (the "most scenes refused" guard counts it)


def test_knob_on_a_map_or_equation_over_its_number_keeps_its_information_and_other_elements_stay_as_before():
    maps = [_beat({"type": "map", "props": {"mode": "focus", "focus": [place]}}) for place in ("France", "Spain", "Italy", "Portugal")]
    eqs = [_beat({"type": "equation", "props": {"formula": f"x = {i}"}}) for i in range(4)]
    codes4 = [_beat({"type": "code", "props": {"code": "print(1)", "language": "python"}}) for _ in range(5)]
    raw = {"legit": True, "title": "T", "mood": "calm", "beats": maps + eqs + codes4}
    off, off_w = plan_mod.validate_plan(copy.deepcopy(raw))
    assert [b["scene"]["type"] for b in off["beats"]] == ["map"] * 3 + ["title"] + ["equation"] * 3 + ["title"] + ["code"] * 4 + ["title"]
    assert [c["code"] for c in delivery.codes(off_w) if c["code"] != "repeat_in_a_row"] == ["scene_over_element_budget"] * 3
    on()
    plan, warnings = plan_mod.validate_plan(copy.deepcopy(raw))
    assert [b["scene"]["type"] for b in plan["beats"]] == ["map"] * 3 + ["image"] + ["equation"] * 3 + ["title"] + ["code"] * 4 + ["title"]
    assert plan["beats"][3]["scene"]["props"]["image_query"] == "Portugal" and plan["beats"][7]["scene"]["props"]["title"] == "x = 3"
    typed = [c for c in delivery.codes(warnings) if c["code"] != "repeat_in_a_row"]
    assert [c["code"] for c in typed] == ["map_as_photo_budget", "equation_as_formula_card_budget", "scene_over_element_budget"]
    assert typed[0]["rung"] == 3 and typed[2]["asked"] == "code"


# ====================================================================================================== the director, with recorded answers
def _bad_chart(fx, props):
    """The recorded props answer with the chart of beat 8 replaced (the writer's answer the checks refuse)."""
    s2 = copy.deepcopy(fx["s2"][0])
    for e in s2["beats"]:
        if e["n"] == 8:
            e["props"] = props
    return s2


def test_a_chart_the_two_rounds_cannot_mend_is_the_key_number_not_a_silent_card_and_the_record_says_so():
    fx = fixture("en_3min")
    bad = {"kind": "bar", "title": "US measles cases", "labels": ["1960"], "values": [441], "unit": "k"}
    answers = {"s2": lambda rec: _bad_chart(fx, bad), "s2r": lambda rec: {"beats": [{"n": 8, "scene_type": "chart", "props": bad}]}}
    off, fake_off = run(fx, Fake(fx, **answers))
    assert off["plan"]["beats"][7]["scene"]["type"] == "title" and len(fake_off.of("s2r")) == stages.MAX_ROUNDS
    assert [delivery.classify(w)["code"] for w in off["warnings"] if "scene replaced" in w] == ["scene_replaced"]
    on()
    res, fake = run(fx, Fake(fx, **answers))
    assert len(fake.of("s2r")) == stages.MAX_ROUNDS and len(fake.calls) == len(fake_off.calls)   # the same two rounds, not one call more
    beat = res["plan"]["beats"][7]
    assert beat["scene"] == {"type": "stat", "props": {"value": "441 k", "label": "1960 · US measles cases"}} and beat["narration"] == off["plan"]["beats"][7]["narration"]
    assert [b["scene"] for i, b in enumerate(res["plan"]["beats"]) if i != 7] == [b["scene"] for i, b in enumerate(off["plan"]["beats"]) if i != 7]   # nothing else changed
    record = delivery.build(plan=res["plan"], warnings=res["warnings"], info=res["research"])
    entry = next(e for e in record if e["field"] == "elements.chart")
    assert entry == {"field": "elements.chart", "status": "adapted", "asked": "chart", "delivered": "key number", "reason": "chart_as_stat", "code": "chart_as_stat", "scene": 8, "rung": 3}
    assert delivery.line(entry, "en") == "A chart scene could not be drawn from its data, so its key number is shown on a card."
    assert delivery.line(entry, "es") == "Una escena de tipo gráfico no se pudo dibujar con sus datos, así que su cifra principal se muestra en una tarjeta."
    assert not degrade.refunds_due(record, {"edit_supplement": 10, "edit_cutout": 10, "edit_dub": 10})   # a swap has no price of its own


def test_the_repair_round_is_told_what_the_brief_asked_and_a_refused_chart_left_by_the_rounds_is_swapped_by_code():
    fx = fixture("en_3min")
    fx["request"]["prompt"] = "How vaccines work. No charts please."
    off, fake_off = run(fx, Fake(fx))
    assert not fake_off.of("s1r") and off["plan"]["beats"][7]["scene"]["type"] == "chart"   # knob off: the words about charts change nothing, as before
    on()
    res, fake = run(fx, Fake(fx))
    rounds = fake.of("s1r")
    assert len(rounds) == stages.MAX_ROUNDS   # the wish rides in the existing rounds: two, never a third
    said = rounds[0]["messages"][-1]["content"]
    assert '- beat 8: brief: the brief asked for no chart ("No charts"); this beat is a `chart`: choose another scene type that shows the same thing' in said
    assert rounds[0]["schema"]["properties"]["beats"]["items"]["properties"]["n"]["enum"] == [8]
    beat = res["plan"]["beats"][7]
    assert beat["scene"]["type"] == "stat" and beat["scene"]["props"]["value"] == "441 k"   # the recorded writer changed nothing: code shows the chart's first number in its place
    note = next(w for w in res["warnings"] if delivery.classify(w)["code"] == "element_refused_swapped")
    assert delivery.classify(note) == {"code": "element_refused_swapped", "scene": 8, "asked": "chart", "delivered": "key number", "rung": 3, "to": "stat"}
    record = delivery.build(plan=res["plan"], warnings=res["warnings"], info=res["research"])
    extra = bp.record_entries(fx["request"]["prompt"], res["plan"], record)
    assert extra == [{"field": "elements.chart", "source": "words", "evidence": "No charts", "asked": "no chart", "status": "applied", "delivered": "none", "reason": "element_refused_kept"}]
    assert delivery.line(extra[0], "es") == "Pediste que no hubiera esto, y el video no lo tiene: gráfico."


def test_a_writer_that_obeys_the_brief_problem_needs_one_round_and_no_swap():
    fx = fixture("en_3min")
    fx["request"]["prompt"] = "How vaccines work. No charts please."
    on()
    res, fake = run(fx, Fake(fx, s1r=lambda rec: {"beats": [{"n": 8, "scene_type": "bullets"}]}))
    assert len(fake.of("s1r")) == 1 and res["plan"]["beats"][7]["scene"]["type"] != "chart"
    assert not [w for w in res["warnings"] if delivery.classify(w)["code"] == "element_refused_swapped"]


def test_an_unmet_wish_of_the_brief_never_fails_the_video():
    fx = fixture("en_3min")
    fx["request"]["prompt"] = "How vaccines work, as a top 12 list with a map."   # the recorded script numbers nothing and shows no map
    on()
    res, _ = run(fx, Fake(fx))
    assert res["legit"] and res["plan"]["planner"] == "v3"


# ====================================================================================================== the script: the 10 % rule
@pytest.mark.parametrize("have,target,used,verdict", [
    (100, 100, 0, "deliver"), (90, 100, 0, "deliver"), (110, 100, 0, "deliver"), (91, 100, 1, "deliver"), (109, 100, 1, "deliver"),
    (89, 100, 0, "repair"), (111, 100, 0, "repair"), (40, 100, 0, "repair"), (200, 100, 0, "repair"),
    (89, 100, 1, "fail"), (111, 100, 1, "fail"), (40, 100, 1, "fail"), (0, 100, 1, "fail"),
    (449, 500, 0, "repair"), (450, 500, 0, "deliver"), (550, 500, 0, "deliver"), (551, 500, 1, "fail"), (5, 0, 0, "deliver"),
])
def test_the_ten_percent_rule(have, target, used, verdict):
    assert degrade.script_verdict(have, target, used) == verdict


def _short(share):
    """en_3min with every beat cut to about `share` of its words: a valid sheet whose total length is off."""
    def edit(sheet):
        for b in sheet["beats"]:
            words = b["narration"].split()
            b["narration"] = " ".join(words[:max(plan_mod.MIN_BEAT_WORDS, int(len(words) * share))])
    return broken("en_3min", edit)


def test_knob_off_a_script_far_under_its_length_fails_the_stage_after_two_rounds_as_before():
    fx = _short(0.3)
    with pytest.raises(stages.V3Failure) as ei:
        run(fx, Fake(fx))
    assert "problem(s) remain after 2 round(s)" in str(ei.value) and not getattr(ei.value, "v3_ladder", None)


def test_beyond_ten_percent_there_is_one_more_repair_round_then_the_video_fails_with_a_typed_reason():
    fx = _short(0.3)
    on()
    fake = Fake(fx)
    with pytest.raises(stages.V3Failure) as ei:
        run(fx, fake)
    e = ei.value
    assert e.v3_ladder["code"] == "script_failed_length" and e.v3_ladder["final"] is True and e.v3_ladder["off"] > degrade.LENGTH_MARGIN and e.v3_stage == "s1x"
    assert "more than 10 % off" in str(e) and "refunded" in str(e)   # never silently
    assert len(fake.of("s1r")) == stages.MAX_ROUNDS
    extra = [c for c in fake.of("s1") if "failed checks" in c["messages"][-1]["content"]]
    assert len(extra) == degrade.EXTRA_ROUND   # ONE more repair round, a request of its own
    assert e.v3_spend["parts"]["script"] > 0


def test_the_extra_round_that_mends_the_length_delivers_the_video_and_is_counted():
    fx = _short(0.3)
    whole = fixture("en_3min")["s1"][0]["beats"]
    on()

    def writer(rec):   # the first request is the beat sheet; the extra repair round (a request of its own) gets the beats it names written again at full length
        if "failed checks" not in rec["messages"][-1]["content"]:
            return fx["s1"][0]
        return {"beats": [{"n": n, "narration": whole[n - 1]["narration"]} for n in rec["schema"]["properties"]["beats"]["items"]["properties"]["n"]["enum"]]}
    lengthen = lambda rec: {"beats": [{"n": n, "narration": whole[n - 1]["narration"]} for n in rec["schema"]["properties"]["beats"]["items"]["properties"]["n"]["enum"][:2]]}   # noqa: E731 - the ordinary rounds mend too little
    res, fake = run(fx, Fake(fx, s1=writer, s1r=lengthen))
    assert res["legit"] and res["research"]["v3"]["events"]["s1_extra_round"] == 1 and res["research"]["v3"]["stages"]["s1x"]["calls"] == 1
    assert [delivery.classify(w)["code"] for w in res["warnings"] if isinstance(w, delivery.Note) and w.code.startswith("script_")] == ["script_extra_repair"]
    assert not [e for e in delivery.build(plan=res["plan"], warnings=res["warnings"]) if e.get("code") == "script_extra_repair"]   # information and cost, not a line for the creator


def test_a_valid_script_within_ten_percent_is_delivered_with_an_honest_note(monkeypatch):
    monkeypatch.setattr(stages, "SHORT_HARD", 0.97)   # (today's hard limits are far outside 10 %; the rule itself is what is tested: a length that IS a hard problem and within the margin)
    fx = _short(0.93)
    on()
    res, fake = run(fx, Fake(fx))
    assert res["legit"] and not [c for c in fake.of("s1") if "failed checks" in c["messages"][-1]["content"]]   # no extra round within the margin
    note = next(w for w in res["warnings"] if isinstance(w, delivery.Note) and w.code == "script_length_off")
    entry = next(e for e in delivery.build(plan=res["plan"], warnings=res["warnings"]) if e.get("code") == "script_length_off")
    assert entry["field"] == "length_s" and entry["status"] == "adapted" and entry["asked"] == "180 s" and entry["reason"] == "script_shorter_within_margin" and entry["rung"] == 3
    assert 162 <= int(entry["delivered"].split()[0]) < 180 and "shorter than asked, within 10 %" in note
    assert delivery.line(entry, "en") == f"The script came out a little shorter than you asked ({entry['delivered']} for 180 s). We kept it because everything else was right."
    assert delivery.line(entry, "es").startswith("El guion quedó un poco más corto de lo pedido")


def test_a_patch_that_breaks_the_sheet_keeps_the_best_valid_sheet_in_place_of_a_failure(monkeypatch):
    fx = broken("en_3min", lambda sh: sh["beats"][1].__setitem__("narration", "Short one."))
    real = stages.apply_beat_patch
    monkeypatch.setattr(stages, "apply_beat_patch", lambda sheet, patch, only, types=None: {**real(sheet, patch, only, types), "beats": []})   # the patch leaves no beats: the structure itself is broken
    with pytest.raises(stages.V3Failure, match="the patch broke the beat sheet"):
        run(fx, Fake(fx))
    on()
    res, _ = run(fx, Fake(fx))
    assert res["legit"] and len(res["plan"]["beats"]) >= 17 and res["research"]["v3"]["events"]["s1_patch_reverted"] == 1


def test_the_plan_step_makes_no_fresh_attempt_for_a_script_the_ladder_gave_up_on_and_keeps_the_typed_reason():
    src = inspect.getsource(plan_handler)
    assert 'type(e).__name__ != "V3Failure" or getattr(e, "v3_ladder", None)' in src   # the one automatic fresh attempt (R255) stays for every other failed stage
    assert '"plan_failed_code": str(e.v3_ladder.get("code") or "")[:40]' in src
    assert degrade.script_failure("s1", 40, 100) == {"element": "script", "code": "script_failed_length", "stage": "s1", "have": 40, "target": 100, "off": 0.6, "final": True}


# ====================================================================================================== brief problems: reading and checking
@pytest.mark.parametrize("row", CORPUS["elements"], ids=lambda r: r["text"][:40])
def test_element_wishes_corpus(row):
    got = {e: w["stance"] for e, w in bp.element_wishes(row["text"]).items()}
    assert got == row["expect"], row["text"]
    for w in bp.element_wishes(row["text"]).values():
        assert w["evidence"] and w["evidence"].lower() in creative_brief.norm(row["text"]).lower()   # the quote IS in the request


@pytest.mark.parametrize("text,chapter,numbers", [
    ("Number three: sleep more.", None, [3]), ("Coming in at number 5, the humble potato.", None, [5]), ("Third, eat well. Then rest.", None, [3]), ("1. Wake up early every day.", None, [1]),
    ("En segundo lugar, el agua.", None, [2]), ("Número uno: dormir bien.", None, [1]), ("A plain line.", "5. Sleep", [5]), ("A plain line.", "#2 Water", [2]), ("A plain line.", "Sleep", []),
    ("In 1969 three astronauts flew.", None, []), ("The first vaccine came in 1796.", None, []), ("It costs 5 dollars.", None, []), ("Primero, respira. Segundo, cuenta.", None, [1, 2]),
])
def test_what_a_beat_numbers(text, chapter, numbers):
    assert bp.numbers_of(text, chapter) == numbers


def _sheet(*beats):
    return [{"narration": n, "scene_type": t} for t, n in beats]


TYPES = ["image", "clip", "bullets", "chart", "stat", "map", "diagram", "timeline", "title", "equation"]


def test_a_top_five_with_three_numbered_items_names_the_beats_to_make_the_missing_items():
    on()
    beats = _sheet(("image", "Five habits change everything."), ("image", "Number one: sleep."), ("image", "Number two: water."), ("image", "People forget to walk."), ("image", "Number three: read."),
                   ("image", "Friends matter more than we think."), ("image", "Start today."))
    got = bp.sheet_problems("Top 5 habits for a better morning", beats, TYPES)
    assert [(p["beat"], p["field"], p["hard"]) for p in got] == [(4, "brief", False), (6, "brief", False)]
    assert got[0]["error"] == 'the brief asked for a list of 5 ("Top 5"); the script numbers only 3 items: make this beat item number 4 of the 5 and say its number'
    assert "item number 5 of the 5" in got[1]["error"]
    done = _sheet(*[("image", f"Number {w}: a habit.") for w in ("one", "two", "three", "four", "five")])
    assert bp.sheet_problems("Top 5 habits for a better morning", done, TYPES) == []
    assert bp.sheet_problems("Top 5 habits for a better morning", _sheet(("image", "Habits matter."), ("image", "Sleep well."), ("image", "Drink water.")), TYPES) == []   # nothing numbered: not counted, not guessed
    over = _sheet(*[("image", f"Number {w}: a habit.") for w in ("one", "two", "three", "four", "five", "six")])
    assert [(p["beat"], "item number 6" in p["error"]) for p in bp.sheet_problems("Top 5 habits", over, TYPES)] == [(6, True)]


def test_an_element_asked_for_and_not_shown_names_the_beat_that_carries_it_and_only_when_the_menu_has_it():
    on()
    beats = _sheet(("image", "Prices matter to everyone."), ("image", "They rose 4% in 2021, 8% in 2022 and 3% in 2023."), ("image", "Wages did not follow."), ("image", "That is the squeeze."))
    got = bp.sheet_problems("Explain inflation with a chart of prices", beats, TYPES)
    assert [(p["beat"], p["error"]) for p in got] == [(2, 'the brief asked for a chart ("with a chart") and no beat shows one: make this beat a `chart` (its narration carries what a chart shows)')]
    assert bp.sheet_problems("Explain inflation with a chart of prices", beats, ["image", "clip", "title"]) == []   # this video's menu has no chart: nothing to ask the writer for
    assert bp.sheet_problems("Explain inflation with a chart of prices", _sheet(("image", "Prices matter."), ("chart", "They rose."), ("image", "The end is near.")), TYPES) == []
    assert bp.sheet_problems("Explain inflation with a chart of prices", _sheet(("image", "Prices matter."), ("image", "They rose."), ("image", "The end is near.")), TYPES) == []   # no beat carries numbers: nothing truthful to chart
    assert bp.sheet_problems("Explain inflation with a chart of prices", beats, TYPES, whole=False) == []   # one section of a long video cannot answer for the whole


def test_a_refused_board_or_element_names_every_beat_that_is_one_up_to_the_share_of_the_other_checks():
    on()
    beats = _sheet(("image", "A."), ("whiteboard", "B."), ("map", "C."), ("image", "D."), ("map", "E."), ("image", "F."), ("image", "G."), ("image", "H."), ("image", "I."), ("image", "J."))
    got = bp.sheet_problems("Explain the trade routes. No whiteboard please, and no maps.", beats, TYPES + ["whiteboard"], whole=False)
    assert [p["beat"] for p in got] == [2, 3, 5]
    assert got[0]["error"].startswith('the brief asked for no whiteboard ("No whiteboard")') and got[1]["error"].startswith('the brief asked for no map ("no maps")')
    many = _sheet(*[("map", "X.")] * 10)
    assert len(bp.sheet_problems("No maps.", many, TYPES)) == 4   # at most 40 % of the beats in one round


def test_the_record_says_what_became_of_each_checked_wish():
    on()
    plan = {"beats": [{"narration": f"Number {w}: a habit.", "scene": {"type": "image", "props": {}}} for w in ("one", "two", "three")] + [{"narration": "Sleep.", "scene": {"type": "chart", "props": {}}}]}
    record = [{"field": "structure", "status": "not_checked", "asked": "list of 5", "source": "words", "evidence": "Top 5", "reason": "structure_noted"}]
    extra = bp.record_entries("Top 5 habits with a chart and a map, no equations", plan, record)
    assert record == [{"field": "structure", "status": "adapted", "asked": "list of 5", "source": "words", "evidence": "Top 5", "reason": "structure_not_met", "delivered": "3"}]
    assert delivery.line(record[0], "en") == "You asked for a list of 5; the script numbers 3." and delivery.line(record[0], "es") == "Pediste una lista de 5; el guion numera 3."
    by = {e["field"]: e for e in extra}
    assert (by["elements.chart"]["status"], by["elements.chart"]["reason"]) == ("applied", "element_shown")
    assert (by["elements.map"]["status"], by["elements.map"]["reason"], by["elements.map"]["delivered"]) == ("adapted", "element_not_shown", "none")
    assert (by["elements.equation"]["status"], by["elements.equation"]["asked"]) == ("applied", "no equation")
    assert delivery.line(by["elements.map"], "es") == "Pediste esto: mapa. El guion no tenía nada que se pudiera mostrar así con verdad, así que el video no lo tiene."
    full = {"beats": [{"narration": f"Number {w}: a habit.", "scene": {"type": "image", "props": {}}} for w in ("one", "two", "three", "four", "five")]}
    met = [{"field": "structure", "status": "not_checked", "asked": "list of 5", "source": "words", "evidence": "Top 5", "reason": "structure_noted"}]
    bp.record_entries("Top 5 habits", full, met)
    assert (met[0]["status"], met[0]["reason"]) == ("applied", "structure_met") and delivery.line(met[0], "en") == "The video is a list of 5, as you asked."
    swapped = [{"field": "elements.chart", "status": "adapted", "asked": "chart", "code": "chart_as_stat"}]
    assert bp.record_entries("with a chart", {"beats": [{"narration": "x", "scene": {"type": "stat", "props": {}}}]}, swapped)[0]["reason"] == "element_adapted"


def test_the_typed_switches_of_the_brief_are_guarded_on_the_finished_plan():
    brief = creative_brief.resolve("Explain taxes. No music, no captions, plain background, no whiteboard please.", {}, flags={"whiteboard": True, "cartoon": True})
    assert {k for k, f in brief["fields"].items() if f["status"] == "applied"} >= {"music", "captions", "background_motion", "board_scenes"}
    clean = {"captions": False, "beats": [{"scene": {"type": "image"}}]}
    assert bp.plan_violations(brief, clean) == []
    dirty = {"music": {"track": "t"}, "captions": True, "background": {"style": "flow"}, "beats": [{"scene": {"type": "whiteboard"}}]}
    assert bp.plan_violations(brief, dirty) == ["music: asked none, plan has music", "captions: asked off, plan has captions", "background_motion: asked still, plan has a moving background", "board_scenes: asked none, plan has a board"]
    assert bp.plan_violations(None, dirty) == []


def test_brief_problems_need_the_brief_and_are_never_read_with_either_knob_off(monkeypatch):
    fx = fixture("en_3min")
    fx["request"]["prompt"] = "How vaccines work. No charts please."
    monkeypatch.setattr(bp, "sheet_problems", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    monkeypatch.setattr(bp, "enforce_refusals", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    for knobs in ({}, {"creative_brief_on": True, "delivery_record_on": True}, {"degrade_ladder_on": True}):
        ai_knobs.set(knobs)
        res, fake = run(fx, Fake(fx))
        assert res["legit"] and not fake.of("s1r") and res["plan"]["beats"][7]["scene"]["type"] == "chart"


# ====================================================================================================== refunds: only what has its own price
def test_the_priced_items_are_the_ones_the_existing_refund_mechanism_returns():
    assert degrade.PRICED == {"extra_scenes": ("edit_supplement", "supplement"), "cutout": ("edit_cutout", "cutout"), "dub": ("edit_dub", "dub")}
    for field, fn in degrade.PRICED.values():
        assert callable(getattr(edit_refund, fn))
    assert inspect.signature(edit_refund.supplement).parameters["field"].default == "edit_supplement"
    assert not set(degrade.PRICED) & (set(degrade.LADDERS) | set(degrade.FAMILY))   # no element of a ladder has a price of its own


ROW = {"edit_supplement": 30, "edit_cutout": 10, "edit_dub": 20}
SWAPS = [{"field": f"elements.{t}", "status": "adapted", "asked": t, "code": code} for t, code in (("chart", "chart_as_stat"), ("map", "map_as_photo"), ("equation", "equation_as_text_card"), ("diagram", "diagram_as_list"))] + [
    {"field": "length_s", "status": "adapted", "code": "script_length_off"}, {"field": "facts", "status": "adapted", "code": "fact_sentence_dropped"}, {"field": "facts.unverified", "status": "not_checked"},
    {"field": "structure", "status": "adapted", "reason": "structure_not_met"}, {"field": "look", "status": "not_available", "asked": "cartoon"}, {"field": "elements.chart", "status": "adapted", "code": "scene_replaced"}]


@pytest.mark.parametrize("entry", SWAPS, ids=lambda e: e.get("code") or e["field"])
def test_no_refund_for_a_swap_that_has_no_price_of_its_own(entry):
    called = []
    refund = {k: (lambda vid, k=k: called.append(k) or {"credits": 99, "failed": False}) for k in degrade.PRICED}
    record = [dict(entry)]
    assert degrade.refunds_due(record, ROW) == [] and degrade.refund_hook("v1", record, ROW, refund) == []
    assert called == [] and "refund" not in record[0]


@pytest.mark.parametrize("item,field", [("extra_scenes", "edit_supplement"), ("cutout", "edit_cutout"), ("dub", "edit_dub")])
def test_a_priced_item_asked_and_not_delivered_is_returned_once_through_the_existing_function(item, field):
    called = []
    refund = {k: (lambda vid, k=k: called.append((k, vid)) or {"credits": ROW[degrade.PRICED[k][0]], "failed": False}) for k in degrade.PRICED}
    record = SWAPS[:2] + [{"field": item, "item": item, "status": "not_available", "asked": item}, {"field": item, "item": item, "status": "adapted", "asked": item}]
    record = copy.deepcopy(record)
    assert degrade.refunds_due(record, ROW) == [{"item": item, "field": field, "credits": ROW[field]}]
    assert degrade.refund_hook("v1", record, ROW, refund) == [{"item": item, "credits": ROW[field], "returned": True}]
    assert called == [(item, "v1")] and record[2]["refund"] == {"item": item, "credits": ROW[field], "returned": True} and "refund" not in record[3]
    assert all("refund" not in e for e in record[:2])


@pytest.mark.parametrize("entry,row", [
    ({"field": "dub", "item": "dub", "status": "applied"}, ROW),                       # delivered
    ({"field": "dub", "item": "dub", "status": "not_available"}, {}),                  # asked, not delivered, but never charged on this video
    ({"field": "dub", "item": "dub", "status": "not_available"}, {"edit_dub": 0}),
    ({"field": "dub", "item": "dub", "status": "not_checked"}, ROW),
    ({"field": "dub", "item": "voice", "status": "not_available"}, ROW),               # not a priced item
    ({"field": "dub", "status": "not_available"}, ROW),                                # an entry that does not SAY it is a priced item
])
def test_no_refund_when_the_priced_item_was_delivered_was_not_charged_or_is_not_one(entry, row):
    assert degrade.refunds_due([entry], row) == []


def test_a_refund_the_wallet_did_not_make_is_never_called_returned():
    for answer in ({"credits": 0, "failed": True}, {"credits": 0, "failed": False}, RuntimeError("wallet down")):
        def fn(vid, answer=answer):
            if isinstance(answer, Exception):
                raise answer
            return answer
        record = [{"field": "dub", "item": "dub", "status": "not_available"}]
        assert degrade.refund_hook("v1", record, ROW, {"dub": fn}) == [{"item": "dub", "credits": 0, "returned": False}]
        assert record[0]["refund"]["returned"] is False


def test_the_plan_step_reads_no_row_and_returns_nothing_for_a_record_of_swaps(monkeypatch):
    on()
    monkeypatch.setattr(plan_handler, "get_video_item", lambda vid: (_ for _ in ()).throw(AssertionError("the row must not be read")))
    monkeypatch.setattr(edit_refund, "supplement", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no refund")))
    out = plan_handler._ladder_record(copy.deepcopy(SWAPS), {"beats": []}, None, "x", "v1")   # noqa: SLF001
    assert out == SWAPS
    seen = []
    monkeypatch.setattr(plan_handler, "get_video_item", lambda vid: dict(ROW))
    monkeypatch.setattr(edit_refund, "dub", lambda vid: seen.append(vid) or {"credits": 20, "failed": False})
    out = plan_handler._ladder_record(copy.deepcopy(SWAPS) + [{"field": "dub", "item": "dub", "status": "not_available"}], {"beats": []}, None, "x", "v1")   # noqa: SLF001
    assert seen == ["v1"] and out[-1]["refund"] == {"item": "dub", "credits": 20, "returned": True}


def test_the_plan_step_builds_the_same_record_as_before_without_the_ladder_knob(monkeypatch):
    plan, warnings = plan_mod.validate_plan(copy.deepcopy(RAW))
    ai_knobs.set({"delivery_record_on": True})
    monkeypatch.setattr(plan_handler, "_ladder_record", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    got = plan_handler._delivery_record({}, plan, {"warnings": warnings}, {}, None, "x", "v1")   # noqa: SLF001
    assert got == delivery.build(event={}, plan=plan, warnings=warnings, info={}) and all("rung" not in e for e in got)


# ====================================================================================================== the delivery record: golden
def _golden_record():
    on()
    plan, warnings = plan_mod.validate_plan(copy.deepcopy(RAW))
    warnings = list(warnings) + [degrade.script_note(465, 500, 180.0), degrade.extra_repair_note(300, 500),
                                 delivery.note("fact_sentence_dropped", "grounding: 2 beat(s) had the unverified sentence dropped by code, 1 unverified specific(s) stay in the narration (recorded in the plan)", n=2),
                                 delivery.note("timeline_as_dated_card", "scene checks: 1 timeline(s) with one date became a dated card", n=1)]
    record = delivery.build(plan=plan, warnings=warnings)
    return [{**e, "line_en": delivery.line(e, "en"), "line_es": delivery.line(e, "es")} for e in record]


def test_the_delivery_record_of_the_ladder_matches_the_golden_file():
    got = _golden_record()
    if os.environ.get("WRITE_GOLDEN") == "1":
        os.makedirs(os.path.dirname(GOLDEN), exist_ok=True)
        json.dump(got, open(GOLDEN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    assert got == json.load(open(GOLDEN, encoding="utf-8"))
    assert all(e["line_en"] and e["line_es"] for e in got if e.get("code") != "scene_replaced" or e.get("reason"))
    assert json.loads(delivery.dumps([{k: v for k, v in e.items() if not k.startswith("line_")} for e in got]))   # it fits the row
    view = delivery.view({"status": "COMPLETE", "delivery": delivery.dumps([{k: v for k, v in e.items() if not k.startswith("line_")} for e in got])}, "es")
    assert [e["line"] for e in view["delivery"]] == [e["line_es"] for e in got]
