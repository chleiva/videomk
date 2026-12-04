"""WP3 of Engine v3: the staged director (engine/v3/director.py, stages.py, hooks.py; docs/ENGINE_V3_REVIEW_2026-11-29.md sections 4 and 7).

Deterministic: no model, no network, USD 0.00. The model's answers are RECORDED shapes in tests/fixtures/v3 (built by tests/fixtures/v3/build_fixtures.py from the real BeatSheet and Scenes
schemas); `Fake` plays them back through the same `chat` seam the real call uses, and every request it receives is kept so the tests can read what the director sent (system, conversation,
schema, model, effort, thinking)."""
import copy
import hashlib
import json
import os
import re
import threading
from typing import Any, Callable, Dict, List, Optional

import pytest

from engine import art_direction, library, plan as plan_mod, research
from engine.llm import CACHE_BREAK, PRIMARY_MODEL, REVIEW_MODEL
from engine.v3 import director as v3, hooks, prompts as P, schemas as S, stages
from engine.v3.stages import Reply
from tests.test_engine_e2e import env as plan_env, start_video   # noqa: F401  (the Plan step against moto, the model stubbed)

HERE = os.path.dirname(__file__)
FX = os.path.join(HERE, "fixtures", "v3")
LAMBDAS = os.path.abspath(os.path.join(HERE, "..", "lambdas"))
TRACKS = library.clean_catalog(json.load(open(os.path.join(HERE, "fixtures", "v3_prompts", "music_catalog.json"), encoding="utf-8")))
COST = {"s1": 0.03, "s1r": 0.005, "s1o": 0.01, "s2": 0.02, "s2r": 0.004, "board": 0.03, "music": 0.0003, "small": 0.0002}
SCENARIOS = ["en_3min", "es_3min", "tiktok_30s", "staged_12min", "whiteboard_1min", "cartoon_2min"]


def fixture(name: str) -> Dict[str, Any]:
    return json.load(open(os.path.join(FX, name + ".json"), encoding="utf-8"))


class Fake:
    """The model, replaying a fixture. `over` replaces the answer of a kind of call: over["s1"] = callable(record) -> text or dict (a dict is dumped as JSON)."""

    def __init__(self, fx: Dict[str, Any], **over: Any) -> None:
        self.fx, self.over, self.calls, self.lock = fx, over, [], threading.Lock()
        self.language = fx["request"].get("language") or "en"

    def section(self, rec: Dict[str, Any]) -> int:
        m = re.search(r"ONE SECTION, (\d+) of", rec["messages"][0]["content"]) or re.search(r"Intent: scene (\d+)\.", rec["messages"][0]["content"])
        return int(m.group(1)) - 1 if m else 0

    def kind(self, rec: Dict[str, Any]) -> str:
        s, many = rec["system"], len(rec["messages"]) > 1
        for key, k in (("Three small decisions", "s0"), ("background music", "music"), ("moving background", "background"), ("check the narration", "grounding"), ("correct the narration", "grounding_rewrite")):
            if key in s:
                return k
        if rec["thinking"] == "off":   # the small calls: Haiku, or Sonnet low for the look, the polyglot calls and the length extension
            return "small"
        if s.startswith("You are the head writer"):
            return "s1o"
        if s.startswith("You fill in the PROPS"):
            return "s2r" if many or "failed checks" in rec["messages"][-1]["content"] else "s2"
        if s.startswith("You draw the boards"):
            return "boardr" if many else "board"
        return "s1r" if many else "s1"

    def __call__(self, system, messages, *, schema=None, model=None, effort="medium", thinking=None, max_tokens=4000):
        rec = dict(system=system, messages=copy.deepcopy(messages), schema=schema, model=model, effort=effort, thinking=thinking, max_tokens=max_tokens)
        rec["user"] = rec["messages"][0]["content"]
        rec["kind"] = kind = self.kind(rec)
        with self.lock:
            self.calls.append(rec)
        if kind in self.over:
            out = self.over[kind](rec)
        else:
            out = self.default(kind, rec)
        if isinstance(out, Exception):
            raise out
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
        many = len(messages) > 1
        return Reply(text, {"model": model, "cost_usd": COST.get(kind, COST["small"]), "tokens_in": 1000, "tokens_out": 500, "cache_read_tokens": 2000 if many else 0,
                            "cache_write_tokens": 800 if many else 0, "stop_reason": "end_turn"})

    def default(self, kind: str, rec: Dict[str, Any]):
        fx = self.fx
        if kind == "s0":
            return {"language": self.language, "variant": "", "skills": ["explainer-education"], "visual": False}
        if kind == "music":
            return {"track": TRACKS[0]["id"]}
        if kind == "s1o":
            return fx["outline"]
        if kind == "s1":
            return fx["s1"][min(self.section(rec), len(fx["s1"]) - 1)]
        if kind == "s2":
            return fx["s2"][min(self.section(rec), len(fx["s2"]) - 1)]
        if kind == "board":
            return fx["s2"][0]
        if kind in ("s1r", "s2r", "boardr"):
            return {"beats": []}
        return "{}"

    def of(self, kind: str) -> List[Dict[str, Any]]:
        return [c for c in self.calls if c["kind"] == kind]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for k in ("WHITEBOARD", "PRESENTERS"):
        monkeypatch.setenv(k, "1")
    for k in ("VECTOR_SCENES", "POLYGLOT", "BG_ANIMATED", "BG_LOOPS"):
        monkeypatch.setenv(k, "0")
    from engine.whiteboard import library as wb_library
    monkeypatch.setattr(wb_library, "search", lambda name, k=1: [])
    yield


def run(name_or_fx, fake: Optional[Fake] = None, *, ask_big: Optional[Callable[..., str]] = None, notes: Optional[str] = None, monkeypatch=None, **kw):
    fx = fixture(name_or_fx) if isinstance(name_or_fx, str) else name_or_fx
    req = fx["request"]
    fake = fake or Fake(fx)
    got = notes if notes is not None else fx["notes"]
    real = research.gather_notes
    research.gather_notes = lambda topic, **k: (got, [{"title": "Vaccine", "url": "https://en.wikipedia.org/wiki/Vaccine", "publisher": "Wikipedia"}])
    try:   # restored here, not only by this file's autouse fixture: other test files import run() and must not leave the stub behind (it broke test_engine / test_quality_fixes)
        res = v3.direct(req["prompt"], minutes=req["minutes"], options=req.get("options"), language=req.get("language"), music_tracks=TRACKS, chat=fake,
                        ask_small=kw.pop("ask_small", lambda s, u, n=120: ""), ask_big=ask_big or (lambda s, u, **k: "{}"), **kw)
    finally:
        research.gather_notes = real
    return res, fake


@pytest.fixture(autouse=True)
def restore_research():
    real = research.gather_notes
    yield
    research.gather_notes = real


# ---------------------------------------------------------------------------------------------- the six scenarios, happy path
@pytest.mark.parametrize("name", SCENARIOS)
def test_the_happy_path_of_each_scenario_makes_a_v3_plan_without_a_patch_round(name):
    res, fake = run(name)
    assert res["legit"] and res["plan"]["planner"] == "v3" and "v3_fallback" not in res["research"], res["research"].get("v3_fallback")
    plan, fx = res["plan"], fixture(name)
    assert plan["language"] == (fx["request"].get("language") or "en") and plan["title"] and plan["beats"] and plan["music"]["track"] == TRACKS[0]["id"]
    assert all(b["id"] and b["scene"]["type"] in plan_mod.SCENE_TYPES for b in plan["beats"])
    assert not fake.of("s1r") and not fake.of("s2r")
    assert name == "whiteboard_1min" or not fake.of("boardr")   # the whiteboard fixture is the QA vaccine plan whose boards fail the v2 score: the v3 score loop (WP4) patches them
    # the stage costs add up to what the handler is told to add to the video
    stage_cost = res["research"]["v3"]["stages"]
    assert round(sum(s["cost_usd"] for s in stage_cost.values()), 6) == res["spend"]["parts"]["script"] == res["research"]["v3"]["cost_usd"]
    assert all(c["model"] == REVIEW_MODEL and c["thinking"] == "off" and c["effort"] == "medium" for c in fake.calls if c["kind"] in ("s0", "music"))   # small calls: Haiku, thinking OFF
    assert all(c["model"] == PRIMARY_MODEL and c["thinking"] is None for c in fake.calls if c["kind"] in ("s1", "s1r", "s2", "s2r", "s1o"))


def test_en_3min_calls_one_beat_sheet_one_props_call_and_the_small_ones():
    res, fake = run("en_3min")
    kinds = [c["kind"] for c in fake.calls]
    assert kinds.count("s1") == 1 and kinds.count("music") == 1 and kinds.index("s1") < kinds.index("s2") < kinds.index("music")
    s1, s2 = fake.of("s1")[0], fake.of("s2")[0]
    assert s1["effort"] == "medium" and all(c["effort"] == "low" for c in fake.of("s2"))
    assert len(fake.of("s2")) == len(stages.type_groups(sorted({b["scene_type"] for b in fixture("en_3min")["s1"][0]["beats"]}))) >= 2   # 8 types do not fit one schema: one call per group
    assert s1["system"].startswith(P.CORE_PROMPT) and CACHE_BREAK in s1["system"]
    types = P.allowed_scene_types(P.Case())
    assert s1["schema"]["properties"]["beats"]["items"]["properties"]["scene_type"]["enum"] == types
    props_types = {b["scene_type"] for b in fixture("en_3min")["s1"][0]["beats"]}
    assert {t for c in fake.of("s2") for t in re.findall(r"^- (\w+): ", c["system"], re.M)} == props_types   # the props stage sees the specs of the chosen types only
    assert "THE PERSON" not in s1["user"] and "Return the JSON beat sheet now." in s1["user"] and s1["user"].count("Answer format:") == 1


def test_the_whiteboard_menu_is_one_type_and_the_boards_come_from_the_board_pass():
    res, fake = run("whiteboard_1min")
    s1 = fake.of("s1")[0]
    assert s1["schema"]["properties"]["beats"]["items"]["properties"]["scene_type"]["enum"] == ["whiteboard"]
    assert not fake.of("s2") and len(fake.of("board")) == 1 and fake.of("board")[0]["system"].startswith("You draw the boards")
    assert all(b["scene"]["type"] == "whiteboard" for b in res["plan"]["beats"]) and res["plan"]["theme"] == "paper" and res["plan"]["whiteboard"]["decision"] == "whiteboard"
    assert not fake.of("board")[0]["schema"]   # free-form items: read tolerantly, one patch round for the boards the sanitizer refuses


def test_the_cartoon_look_has_presenter_beats_only_and_the_character_is_cast_by_the_policy():
    res, fake = run("cartoon_2min")
    assert fake.of("s1")[0]["schema"]["properties"]["beats"]["items"]["properties"]["scene_type"]["enum"] == ["presenter"]
    plan = res["plan"]
    assert {b["scene"]["type"] for b in plan["beats"]} == {"presenter"} and {b["scene"]["props"]["character"] for b in plan["beats"]} == {"fox"} and plan["look"]["applied"] == "cartoon"


def test_staged_long_video_has_an_outline_then_the_first_section_alone_then_the_rest():
    res, fake = run("staged_12min")
    plan = res["plan"]
    kinds = [c["kind"] for c in fake.calls]
    assert kinds.count("s1o") == 1 and kinds.count("s1") == 8 and kinds.count("s2") == 8 and not fake.of("s1r")
    first_s1 = next(i for i, c in enumerate(fake.calls) if c["kind"] == "s1")
    assert "ONE SECTION, 1 of 8" in fake.calls[first_s1]["messages"][0]["content"]
    others = [i for i, c in enumerate(fake.calls) if c["kind"] == "s1" and i != first_s1]
    first_s2_of_1 = next(i for i, c in enumerate(fake.calls) if c["kind"] == "s2" and "scene 1." in c["messages"][0]["content"])
    assert first_s1 < first_s2_of_1 and all(first_s1 < i for i in others)
    assert len(plan["beats"]) == 72 and [b["chapter"] for b in plan["beats"] if b.get("chapter")] == [s["title"] for s in fixture("staged_12min")["outline"]["sections"]]
    systems = {c["system"] for c in fake.of("s1")}
    assert len(systems) == 1   # every section reads the same cached prefix
    assert res["plan"]["theme"] == "sunrise" and plan["planner"] == "v3" and res["research"]["staged"]["sections"] == 8


# ---------------------------------------------------------------------------------------------- the patch loop
def broken(name, edit):
    fx = fixture(name)
    edit(fx["s1"][0])
    return fx


def test_a_patch_round_repairs_only_the_failing_beats_in_the_same_conversation():
    orig = fixture("en_3min")

    def edit(sheet):
        sheet["beats"][2]["narration"] = "Too short."                                    # beat 3: under the minimum
        sheet["beats"][6]["narration"] = " ".join(["word"] * 90)                         # beat 7: over the maximum
    fx = broken("en_3min", edit)
    fixed = {3: "Every day your immune system fights invaders you never notice, from door handles to crowded trains.",
             7: "No live disease is needed. The body sees the harmless piece, treats it as an enemy, and builds its defences in a quiet week."}

    def patch(rec):
        return {"beats": [{"n": 3, "narration": fixed[3]}, {"n": 7, "narration": fixed[7]}, {"n": 5, "narration": "This beat was not asked for and must be ignored by the director."}]}
    res, fake = run(fx, Fake(fx, s1r=patch))
    assert res["plan"]["planner"] == "v3"
    r = fake.of("s1r")
    assert len(r) == 1 and len(fake.of("s1")) == 1 and len(fake.of("s2")) == len(stages.type_groups(sorted({b["scene_type"] for b in orig["s1"][0]["beats"]})))   # one patch call; the beat sheet and the props are written once
    call = r[0]
    assert [m["role"] for m in call["messages"]] == ["user", "assistant", "user"] and call["system"] == fake.of("s1")[0]["system"]   # the same conversation: the prefix is a cache read
    assert json.loads(call["messages"][1]["content"])["beats"][2]["narration"] == "Too short."
    assert call["schema"]["properties"]["beats"]["items"]["properties"]["n"]["enum"] == [3, 7]
    assert "beat 3" in call["messages"][2]["content"] and "beat 7" in call["messages"][2]["content"] and "beat 4" not in call["messages"][2]["content"]
    narr = [b["narration"] for b in res["plan"]["beats"]]
    want = [b["narration"] for b in orig["s1"][0]["beats"]]
    assert narr[2] == fixed[3] and narr[6] == fixed[7] and narr[4] == want[4]   # beat 5's unasked change was ignored
    assert [n for i, n in enumerate(narr) if i not in (2, 6)] == [n for i, n in enumerate(want) if i not in (2, 6)]   # every other beat is exactly as written
    assert res["research"]["v3"]["events"]["s1_patch_round"] == 1 and res["research"]["v3"]["stages"]["s1r"]["calls"] == 1


def test_a_second_round_is_the_last_one_and_a_clean_answer_ends_the_loop_early():
    fx = broken("en_3min", lambda sh: sh["beats"][1].__setitem__("narration", "Short one."))
    answers = iter([{"beats": [{"n": 2, "narration": "Still short."}]}, {"beats": [{"n": 2, "narration": "The World Health Organization declared smallpox gone in 1980, the only human disease ever wiped out on purpose."}]}])
    res, fake = run(fx, Fake(fx, s1r=lambda rec: next(answers)))
    assert len(fake.of("s1r")) == 2 and res["plan"]["planner"] == "v3"
    assert [m["role"] for m in fake.of("s1r")[1]["messages"]] == ["user", "assistant", "user", "assistant", "user"]
    assert res["plan"]["beats"][1]["narration"].startswith("The World Health Organization")


def test_over_budget_photos_clips_and_a_title_opening_are_patched_not_turned_into_cards():
    def edit(sheet):
        sheet["beats"][0]["scene_type"] = "title"                                                            # beat 1 a title card
        sheet["beats"][2]["narration"] = "A clip beat with far too many words. " * 6                         # a clip over the narration limit
    fx = broken("en_3min", edit)
    seen = {}

    def patch(rec):
        seen.setdefault("msg", rec["messages"][-1]["content"])
        return {"beats": [{"n": 1, "scene_type": "image", "intent": "a photograph of a smallpox ward"}, {"n": 3, "scene_type": "image", "intent": "commuters on a train"}]}
    res, fake = run(fx, Fake(fx, s1r=patch))
    assert "beat 1" in seen["msg"] and "title card" in seen["msg"] and "beat 3" in seen["msg"] and "clip beat has at most" in seen["msg"]
    s2_user = fake.of("s2")[0]["messages"][0]["content"]
    assert "Beat 1 | scene type: image" in s2_user and "Beat 3 | scene type: image" in s2_user   # the props stage works from the patched sheet


def msg_of(calls, stype):
    return next(c["messages"][-1]["content"] for c in calls if f'"{stype}"' in json.dumps(c["schema"]))


def test_scene_props_that_the_sanitizer_refuses_or_the_narration_never_says_are_patched_by_a_focused_request():
    """WP5: a patch is a request of its own (the failing beats, their previous props, the error, the spec of the failing type only), not the first exchange again: in the first live run each
    patch re-sent about 5,000 tokens and wrote them to a cache no later round read."""
    fx = fixture("en_3min")
    bad = copy.deepcopy(fx["s2"][0])
    bad["beats"][5]["props"]["items"] = ["Unrelated alpha", "Unrelated beta", "Unrelated gamma"]     # bullets whose items the narration never says
    bad["beats"][7]["props"]["values"] = ["many", "few", "none"]                                       # a chart that plan.sanitize_props refuses
    fix = {"beats": [{"n": 6, "scene_type": "bullets", "props": {"heading": "Inside a vaccine", "items": ["A harmless piece of the germ", "Water and salts", "A tiny amount of stabiliser"]}},
                     {"n": 8, "scene_type": "chart", "props": {"kind": "bar", "title": "US measles cases", "labels": ["1960", "1980", "2000"], "values": [441, 13.5, 0.1], "unit": "k"}}]}
    fx2 = dict(fx, s2=[bad])
    res, fake = run(fx2, Fake(fx2, s2r=lambda rec: fix))
    calls = fake.of("s2r")
    assert len(calls) == 2   # the two failing scenes are in two groups of types: each group repairs its own
    firsts = {c["system"]: c for c in fake.of("s2")}
    for call in calls:
        assert [m["role"] for m in call["messages"]] == ["user"] and CACHE_BREAK not in call["system"]   # no conversation to re-send, no cache to write
        first = next(c for c in firsts.values() if f'"{call["schema"]["properties"]["beats"]["items"]["properties"]["scene_type"]["enum"][0]}"' in json.dumps(c["schema"]))
        assert len(call["system"]) < len(first["system"]) and len(call["messages"][0]["content"]) < len(first["messages"][0]["content"]) + 1500   # the failing type's spec only, the failing beat only
    bullets, chart = msg_of(calls, "bullets"), msg_of(calls, "chart")
    assert "Beat 6" in bullets and "never says" in bullets and "Unrelated alpha" in bullets and "Beat 8" in chart and "Beat 1 " not in bullets + chart   # what it wrote and what is wrong with it
    assert {t for c in calls for t in re.findall(r"^- (\w+): ", c["system"], re.M)} == {"bullets", "chart"} and all(len(set(re.findall(r"^- (\w+): ", c["system"], re.M))) == 1 for c in calls)
    br = {n: b for n, b in enumerate(res["plan"]["beats"], start=1)}
    assert br[6]["scene"]["props"]["items"][0] == "A harmless piece of the germ" and br[8]["scene"]["props"]["values"] == [441.0, 13.5, 0.1]
    assert "scene replaced" not in " ".join(res["warnings"]) and len(fake.of("s1")) == 1


# ---------------------------------------------------------------------------------------------- failure: v2 fallback
def _stored(env_, video_id):
    import boto3
    item = env_.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    return item, json.loads(boto3.client("s3", region_name="us-west-2").get_object(Bucket="videomk.com", Key=item["plan_key"])["Body"].read())


# ---------------------------------------------------------------------------------------------- the shape of the plan
def shape(x):
    if isinstance(x, dict):
        return {k: shape(v) for k, v in x.items()}
    if isinstance(x, list):
        return [shape(x[0])] if x else []
    return type(x).__name__


@pytest.mark.parametrize("name", ["en_3min", "es_3min", "tiktok_30s"])
def test_the_plan_has_the_shape_the_steps_after_it_read(name):
    """The contract of the Beats, Timeline and Render steps, the editor and the edits (planner v2's plan had this shape; since R210 this test, not a comparison, pins it)."""
    res, _ = run(name)
    plan = res["plan"]
    assert {"title", "description", "mood", "theme", "language", "beats", "voices", "sources", "music", "planner"} <= set(plan) and set(res) >= {"legit", "plan", "warnings", "research", "spend"}
    assert isinstance(plan["title"], str) and isinstance(plan["voices"], dict) and plan["voices"] and isinstance(plan["sources"], list) and plan["planner"] == "v3"
    assert set(plan["music"]) >= {"track"}
    for b in plan["beats"]:
        assert set(b) >= {"id", "narration", "scene"} and isinstance(b["narration"], str) and isinstance(b["scene"]["props"], dict) and b["scene"]["type"] in plan_mod.SCENE_TYPES


# ---------------------------------------------------------------------------------------------- prompt sizes (WP1's budgets, measured on what the director really sent)
S1_BUDGET, S2_BUDGET = 12000, 10000   # review section 4.2 / 4.1: the beat-sheet system+user without the notes, and the props system


@pytest.mark.parametrize("name", ["en_3min", "es_3min", "tiktok_30s", "cartoon_2min", "staged_12min"])
def test_the_prompts_the_director_sends_stay_within_the_wp1_budgets(name):
    _, fake = run(name)
    for c in fake.of("s1"):
        user = c["messages"][0]["content"]
        no_notes = user.split("Grounding notes")[0] if "Grounding notes" in user else user
        system = c["system"].replace(CACHE_BREAK, "")
        assert len(system) <= S1_BUDGET and len(system) + len(no_notes) <= S1_BUDGET + 1500, (name, len(system), len(no_notes))   # +1500: the answer-format note and a section's outline
    for c in fake.of("s2"):
        assert len(c["system"]) <= S2_BUDGET, (name, len(c["system"]))
    assert len(fake.of("music")[0]["system"]) < 8500   # the catalogue, cached


# ---------------------------------------------------------------------------------------------- short videos and code, clip density
def test_a_short_video_keeps_the_short_form_menu_and_a_coding_topic_adds_code():
    fx = fixture("tiktok_30s")
    _, fake = run(fx)
    enum = fake.of("s1")[0]["schema"]["properties"]["beats"]["items"]["properties"]["scene_type"]["enum"]
    assert "code" not in enum and set(enum) == P.menu.SHORT_FORM_SIMPLE
    fx2 = copy.deepcopy(fx)
    fx2["request"]["prompt"] = "How a Python function works"
    _, fake = run(fx2)
    enum = fake.of("s1")[0]["schema"]["properties"]["beats"]["items"]["properties"]["scene_type"]["enum"]
    assert "code" in enum and set(enum) == P.menu.SHORT_FORM_SIMPLE | {"code"}
    assert "- code:" in fake.of("s1")[0]["system"]
    assert v3.code_topic("Cómo programar en Python", []) and v3.code_topic("x", ["coding-tutorial"]) and not v3.code_topic("How bees make honey", ["science-wonder"])


def test_the_visual_topic_flag_of_the_small_step_drives_the_photo_and_clip_push():
    fx = fixture("en_3min")
    _, off = run(fx)
    _, on = run(fx, Fake(fx, s0=lambda rec: {"language": "en", "variant": "", "skills": ["explainer-education"], "visual": True}))
    assert "VISUAL TOPIC" not in off.of("s1")[0]["messages"][0]["content"] and "VISUAL TOPIC" in on.of("s1")[0]["messages"][0]["content"]
    # a guide that is itself a visual one needs no call
    assert hooks.visual_topic(["travel-places"], False) is True   # a guide that is itself a visual one decides alone
    assert hooks.visual_topic([], True) is True and hooks.visual_topic([], False) is None


# ---------------------------------------------------------------------------------------------- the API refuses the big schema
def test_a_schema_the_api_still_turns_down_is_halved_until_it_fits():
    fx = fixture("en_3min")

    def types_of(rec):
        items = rec["schema"]["properties"]["beats"]["items"]
        return {b["properties"]["scene_type"]["enum"][0] for b in (items.get("anyOf") or [items])}

    def s2(rec):
        types = types_of(rec)
        if len(types) > 2:
            return stages.SchemaRejected("ValidationException: The compiled grammar is too large")
        return {"beats": [b for b in fx["s2"][0]["beats"] if b["scene_type"] in types]}
    res, fake = run(fx, Fake(fx, s2=s2))
    assert res["plan"]["planner"] == "v3" and res["research"]["v3"]["split_schema"] is True and res["research"]["v3"]["events"]["schema_split"] >= 1
    assert [b["narration"] for b in res["plan"]["beats"]] == [b["narration"] for b in fx["s1"][0]["beats"]] and {b["scene"]["type"] for b in res["plan"]["beats"]} >= {"image", "chart", "diagram"}
    assert not [e for e in res["warnings"] if "scene replaced" in e]


def test_the_props_groups_stay_within_the_measured_limits_of_the_api():
    groups = stages.type_groups(["image", "stat", "clip", "diagram", "bullets", "chart", "timeline", "gallery"] + ["map", "counter", "kinetic_text", "pie", "funnel", "versus", "table", "steps"])
    assert len(groups) >= 3 and [t for g in groups for t in g] == ["image", "stat", "clip", "diagram", "bullets", "chart", "timeline", "gallery", "map", "counter", "kinetic_text", "pie", "funnel", "versus", "table", "steps"]
    for g in groups:
        sc = stages.scenes_schema(g)
        assert stages.optional_count(sc) <= stages.SCHEMA_OPTIONAL_LIMIT and (len(g) == 1 or len(json.dumps(sc)) <= stages.SCHEMA_MAX_CHARS)


def test_the_schemas_of_every_scenario_are_within_what_the_api_can_take():
    for name in SCENARIOS:
        _, fake = run(name)
        for c in fake.calls:
            if c["schema"] is not None:
                assert stages.optional_count(c["schema"]) <= 40, (name, c["kind"], stages.optional_count(c["schema"]))   # (the live run settles the real limit; this pins today's sizes)
                assert len(json.dumps(c["schema"])) < 24000


# ---------------------------------------------------------------------------------------------- the person's own pictures
def photo_fixture():
    fx = fixture("en_3min")
    sheet = {"legit": True, "title": "Our week in Lisbon", "description": "A week of trams and tiles. Photos from the trip.", "mood": "bright", "theme": "sunrise", "voices": [{"id": "narrator"}], "sources_used": [],
             "beats": [{"narration": "We landed in Lisbon on a bright Saturday morning, and the city was already humming.", "scene_type": "image", "intent": "arrival", "media": ["P1"]},
                       {"narration": "The old trams climbed the steep streets, and every corner had a view worth stopping for.", "scene_type": "gallery", "intent": "trams and views", "media": ["P2", "P3"]},
                       {"narration": "By evening we were tired, happy, and already planning the next trip together.", "scene_type": "image", "intent": "sunset", "media": ["P4"]}]}
    scenes = {"beats": [{"n": 1, "scene_type": "image", "props": {"image_query": "arrival in Lisbon", "alt": "Arriving in Lisbon"}},
                        {"n": 2, "scene_type": "gallery", "props": {"image_queries": ["trams", "streets"], "alt": "trams and streets"}},
                        {"n": 3, "scene_type": "image", "props": {"image_query": "sunset over the river", "alt": "Sunset"}}]}
    photos = [{"id": f"P{i}", "key": f"k{i}", "w": 1600, "h": 1200, "orientation": "landscape", "caption": f"photo {i} of the trip"} for i in range(1, 6)]
    return dict(fx, s1=[sheet], s2=[scenes], request={**fx["request"], "minutes": 0.5}), photos


def test_the_persons_photos_are_placed_by_code_and_none_is_dropped():
    fx, photos = photo_fixture()
    res, fake = run(fx, Fake(fx), photos=photos)
    beats = res["plan"]["beats"]
    assert beats[0]["scene"]["props"]["photo"] == "P1" and beats[1]["scene"]["props"]["photos"] == ["P2", "P3"] and beats[2]["scene"]["props"]["photo"] == "P4"
    used = {b["scene"]["props"].get("photo") for b in beats} | {p for b in beats for p in b["scene"]["props"].get("photos", [])}
    assert used >= {f"P{i}" for i in range(1, 6)} and any("added scenes for unused photos" in w for w in res["warnings"])   # P5 got a scene of its own
    assert "media" in fake.of("s1")[0]["schema"]["properties"]["beats"]["items"]["properties"] and "Use EVERY photo" in fake.of("s1")[0]["messages"][0]["content"]
    assert res["plan"]["media_items"][0]["id"] == "P1" and not fake.of("s1r")


def test_an_unknown_media_id_is_a_failing_beat_that_is_patched():
    fx, photos = photo_fixture()
    fx["s1"][0]["beats"][1]["media"] = ["P2", "P9"]
    res, fake = run(fx, Fake(fx, s1r=lambda rec: {"beats": [{"n": 2, "intent": "trams and views"}]}), photos=photos)
    assert len(fake.of("s1r")) >= 1 and "unknown ids" in fake.of("s1r")[0]["messages"][-1]["content"]


# ---------------------------------------------------------------------------------------------- units of the stages
def test_apply_patch_changes_only_the_listed_beats_and_a_narrated_pause_stops_being_one():
    sheet = copy.deepcopy(fixture("en_3min")["s1"][0])
    sheet["beats"][4] = {"narration": "", "scene_type": "image", "intent": "a held picture", "pause": {"hold": 4, "why": "a moment to land"}}
    patched = stages.apply_beat_patch(sheet, {"beats": [{"n": 5, "narration": "Now a narrated line for this beat, with enough words."}, {"n": 2, "narration": "ignored"}, {"n": 6, "scene_type": "no_such_type"}]}, [5, 6],
                                      types=P.allowed_scene_types(P.Case()))
    assert "pause" not in patched["beats"][4] and patched["beats"][4]["narration"].startswith("Now a narrated line")
    assert patched["beats"][1] == sheet["beats"][1] and patched["beats"][5] == sheet["beats"][5]   # beat 2 was not asked for; beat 6's unknown type is refused
    assert sheet["beats"][4]["pause"]   # the original is untouched


def test_the_length_checks_name_the_furthest_beats_and_leave_the_rest_to_the_deterministic_steps():
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=P.Case(), minutes=3.0)
    unit = stages.Unit(minutes=3.0)
    sheet = copy.deepcopy(fixture("en_3min")["s1"][0])
    assert [p for p in stages.sheet_problems(run_, unit, sheet) if p["field"] == "length"] == []
    for b in sheet["beats"][2:6]:
        b["narration"] = " ".join(b["narration"].split()[:7]) + "."
    probs = [p for p in stages.sheet_problems(run_, unit, sheet) if p["field"] == "length"]
    assert probs and {p["beat"] for p in probs} <= {3, 4, 5, 6} and all("lengthen" in p["error"] for p in probs)
    sheet = copy.deepcopy(fixture("en_3min")["s1"][0])
    for b in sheet["beats"][3:7]:
        b["narration"] = (b["narration"] + " ") * 3
    probs = [p for p in stages.sheet_problems(run_, unit, sheet) if p["field"] == "length"]
    assert probs and {p["beat"] for p in probs} <= {4, 5, 6, 7} and all("cut it to about" in p["error"] for p in probs)
    sheet["beats"][0]["narration"] = (sheet["beats"][0]["narration"] + " ") * 8 * 3
    assert 1 not in {p["beat"] for p in stages.sheet_problems(run_, unit, sheet) if p["field"] == "length"}   # the opening line is never cut


def test_heavy_elements_clips_and_stock_photos_are_checked_against_v2s_budgets():
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=P.Case(), minutes=3.0)
    unit = stages.Unit(minutes=3.0)
    sheet = copy.deepcopy(fixture("en_3min")["s1"][0])
    for i in (1, 3, 5, 7, 9):
        sheet["beats"][i]["scene_type"] = "kinetic_text"
    errs = {p["beat"] for p in stages.sheet_problems(run_, unit, sheet) if p["field"] == "scene_type"}
    assert errs == {8, 10}   # at most 3 kinetic texts: the 4th and 5th are named
    sheet = copy.deepcopy(fixture("en_3min")["s1"][0])
    for b in sheet["beats"][3:]:
        b["scene_type"] = "image"
    over = [p for p in stages.sheet_problems(run_, unit, sheet) if "stock photographs" in p["error"]]
    assert not over   # 15 images under a budget of 30
    sheet["beats"] = sheet["beats"] * 3
    assert any("stock photographs" in p["error"] for p in stages.sheet_problems(stages.Run(calls=run_.calls, case=P.Case(), minutes=3.0, rate=4.0), unit, sheet))


def test_sound_effects_are_not_asked_for_and_the_plan_has_none():
    res, fake = run("en_3min")
    assert not any("sfx" in json.dumps(c["schema"] or {}) for c in fake.calls) and not any("sfx" in b for b in res["plan"]["beats"])


# ---------------------------------------------------------------------------------------------- hooks: thin wrappers over v2's code
def test_every_small_call_is_behind_a_named_hook_and_the_director_calls_no_v2_small_caller_itself():
    for name in ("art_direction", "grounding_check_and_rewrite", "polyglot_finish", "music_choice", "small_decisions", "visual_topic", "research_tools", "polyglot_extract", "background_choice",
                 "length_extension", "whiteboard_review"):
        assert callable(getattr(hooks, name))
    src = open(os.path.join(LAMBDAS, "engine", "v3", "director.py"), encoding="utf-8").read()
    for direct_call in ("lang_mod.detect_variant", "skills_mod.select", "art_direction.decide", "art_direction.policies", "quality.ground_check", "polyglot_mod.extract", "polyglot_mod.finish",
                        "background.choose", "length_mod.extend_script", "whiteboard_policy.review"):
        assert direct_call not in src, direct_call


def test_the_hooks_delegate_to_v2_unchanged():
    plan = {"title": "T", "mood": "calm", "beats": [{"narration": "Hello there, this is the first line of the video.", "chapter": "One"}, {"narration": "", "silent": True}, {"narration": "Second."}]}
    out = hooks.music_choice(lambda s, u, schema: json.dumps({"track": TRACKS[1]["id"], "changes": [{"beat": 3, "track": TRACKS[0]["id"]}]}), TRACKS, plan, 3.0, ["explainer-education"])
    assert out["track"] == TRACKS[1]["id"] and out["changes"][0]["beat"] == 3
    assert hooks.music_choice(lambda *a: pytest.fail("no catalogue, no call"), [], plan, 3.0, []) is None
    assert hooks.music_choice(lambda *a: "garbage", TRACKS, plan, 3.0, []) is None


# ---------------------------------------------------------------------------------------------- v2 is untouched
def test_a_beat_sheet_of_mostly_specialised_types_is_patched_towards_the_plain_ten():
    """The first live run (QA, 2026-11-29): 8 of 19 beats were versus, definition, icons, steps, table ... with one photograph and one clip; the menu asks for specialised types about one beat in four."""
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=P.Case(), minutes=3.0)
    unit = stages.Unit(minutes=3.0)
    sheet = copy.deepcopy(fixture("en_3min")["s1"][0])
    assert not [p for p in stages.sheet_problems(run_, unit, sheet) if "specialised" in p["error"]]
    for i in (3, 5, 6, 7, 8, 9, 11, 12, 13, 15, 16):
        sheet["beats"][i]["scene_type"] = ["versus", "definition", "icons", "steps", "kinetic_text", "table", "checklist", "funnel"][i % 8]
    flagged = sorted(p["beat"] for p in stages.sheet_problems(run_, unit, sheet) if "specialised" in p["error"])
    assert len(flagged) == 11 - int(stages.SPECIAL_MAX_SHARE * 18 + 0.999) and flagged[0] > 1 and len(set(flagged)) == len(flagged)
    cart = stages.Run(calls=run_.calls, case=P.Case(look="cartoon", cast=("fox",)), minutes=3.0)
    assert not [p for p in stages.sheet_problems(cart, unit, sheet) if "specialised" in p["error"]]   # only the real look has a menu of many


# ---------------------------------------------------------------------------------------------- the plan of the live QA run (plan only, 2026-11-29, USD 0.117)
def test_the_live_plan_replays_through_v2s_validation_unchanged_and_has_the_shape_of_the_fixture_plan():
    live = json.load(open(os.path.join(FX, "live_en_3min_plan.json"), encoding="utf-8"))
    report = json.load(open(os.path.join(FX, "live_en_3min_report.json"), encoding="utf-8"))
    assert live["planner"] == "v3" and report["beats"] == len(live["beats"]) == 19 and report["total_usd"] < 0.15
    again, warns = plan_mod.validate_plan(copy.deepcopy(live), language="en")   # what an edit does with a stored plan: nothing changes
    assert [b["scene"] for b in again["beats"]] == [b["scene"] for b in live["beats"]] and [b["narration"] for b in again["beats"]] == [b["narration"] for b in live["beats"]]
    ours, _ = run("en_3min")
    flags = {"presenter", "whiteboard", "vector"}   # written only where the stage's look flags are on (the live run had them off)
    assert set(live) - flags == set(ours["plan"]) - flags and shape({k: v for k, v in live.items() if k not in {"beats", "sources", "look", "skills", "background"} | flags}) == shape(
        {k: v for k, v in ours["plan"].items() if k not in {"beats", "sources", "look", "skills", "background"} | flags})
    assert set(live["beats"][0]) - {"chapter"} == set(ours["plan"]["beats"][0])
    from engine import sync
    assert not sync.coverage_problems(live["beats"]) and 360 <= report["words"] <= 436   # the length asked for (390 words)
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=P.Case(), minutes=3.0)
    sheet = {"legit": True, "beats": [{"narration": b["narration"], "scene_type": b["scene"]["type"], "intent": "x"} for b in live["beats"]], "title": "t", "description": "d", "mood": "calm", "theme": "paper",
             "voices": [], "sources_used": []}
    assert [p for p in stages.sheet_problems(run_, stages.Unit(minutes=3.0), sheet) if "specialised" in p["error"]]   # the check added after this run sends 2 of its 8 specialised beats back


# ---------------------------------------------------------------------------------------------- R210: no fallback; a failure raises, costs what it cost and can be resumed
def broken(name, edit):
    fx = fixture(name)
    edit(fx["s1"][0])
    return fx


def test_a_stage_that_cannot_deliver_raises_with_what_it_cost_and_where_it_stopped():
    fx = fixture("en_3min")
    with pytest.raises(stages.V3Failure) as ei:
        run(fx, Fake(fx, s1=lambda rec: "I cannot write a beat sheet for this."))
    e = ei.value
    assert e.v3_spend["parts"]["script"] > 0 and e.v3_stage == "s1"   # nothing is thrown away: the failed calls are counted, and the stage is named
    fx2 = broken("en_3min", lambda sh: [b.__setitem__("narration", "") for b in sh["beats"][3:12]])   # half of the beats have no narration: not a script (R461: ONE such beat is dropped by code and the video is made, tests/test_fact_check_coverage_r461.py)
    fake = Fake(fx2, s1r=lambda rec: {"beats": [{"n": 4, "narration": "  "}]})
    with pytest.raises(stages.V3Failure, match="after 2 round"):
        run(fx2, fake)
    assert len(fake.of("s1")) == 1 and len(fake.of("s1r")) == 2 and not fake.of("s2")


def test_an_exception_in_a_stage_goes_up_and_a_refusal_is_not_a_failure():
    fx = fixture("en_3min")
    with pytest.raises(RuntimeError, match="the API timed out") as ei:
        run(fx, Fake(fx, s2=lambda rec: RuntimeError("the API timed out")))
    assert ei.value.v3_stage.startswith("s2") and ei.value.v3_spend["parts"]["script"] > 0
    refusal = {"legit": False, "reason": "This request cannot be made safely."}
    res, fake = run(fx, Fake(fx, s1=lambda rec: refusal))
    assert res["legit"] is False and res["reason"] == refusal["reason"] and "plan" not in res and not fake.of("s2")


def test_through_the_plan_handler_the_plan_and_the_video_are_stamped_v3_and_costed(plan_env, monkeypatch):
    from engine.handlers import plan_handler
    fx = fixture("en_3min")
    fake = Fake(fx)
    monkeypatch.setattr(stages, "llm_chat", fake)
    state = plan_handler.handler({**start_video(plan_env, "h-v3"), "target_minutes": 3}, None)
    item, plan = _stored(plan_env, "h-v3")
    assert state["plot"]["legit"] and plan["planner"] == item["planner"] == "v3" and len(plan["beats"]) == 18
    assert float(item["c_script"]) == pytest.approx(sum(COST.get(c["kind"], COST["small"]) for c in fake.calls), abs=1e-5)   # every call is on the video
    ledger = json.loads(item["v3_stages"])
    assert "s1" in ledger and all(len(v) == 6 for v in ledger.values()) and len(item["v3_stages"]) < 2000
    assert "v3_fallback_reason" not in item and "v3_fallback_cost" not in item and "plan_checkpoint" not in item   # the checkpoint mark goes when the plan is stored


def test_a_failed_plan_keeps_its_costs_and_marks_the_video_resumable_and_a_replan_clears_the_marks(plan_env, monkeypatch):
    from engine.handlers import plan_handler
    fx = fixture("en_3min")
    bad = Fake(fx, s2=lambda rec: RuntimeError("the API timed out"))
    monkeypatch.setattr(stages, "llm_chat", bad)
    with pytest.raises(RuntimeError, match="timed out"):
        plan_handler.handler({**start_video(plan_env, "h-fail"), "target_minutes": 3}, None)
    item = plan_env.Table("Videos").get_item(Key={"video_id": "h-fail"})["Item"]
    assert item["plan_checkpoint"].endswith("/h-fail/v3_checkpoint.json") and item["plan_failed_stage"].startswith("s2")
    answered = [c for c in bad.calls if c["kind"] != "s2"]   # the call that raised was never answered, so it cost nothing
    assert float(item["c_script"]) == pytest.approx(sum(COST.get(c["kind"], COST["small"]) for c in answered), abs=1e-5)   # what the failed calls cost is on the video
    assert "plan_key" not in item
    # the checkpoint is in the video's own folder and holds the answers that were given
    import boto3
    body = json.loads(boto3.client("s3", region_name="us-west-2").get_object(Bucket="videomk.com", Key=item["plan_checkpoint"])["Body"].read())
    assert body["v"] == 1 and any(r["stage"] == "s1" for r in body["replies"].values()) and not any(r["stage"].startswith("s2") for r in body["replies"].values())
    # the resume: the same step again, a healthy model: s0 and s1 are NOT asked again, the video is made, the marks go
    good = Fake(fx)
    monkeypatch.setattr(stages, "llm_chat", good)
    state = plan_handler.handler({**start_video(plan_env, "h-fail"), "target_minutes": 3}, None)
    assert state["plot"]["legit"] and not good.of("s0") and not good.of("s1") and good.of("s2")
    item, plan = _stored(plan_env, "h-fail")
    assert plan["planner"] == "v3" and "plan_checkpoint" not in item and "plan_failed_stage" not in item
    assert item["plan_key"]


def test_the_checkpoint_answers_an_identical_request_at_no_cost_and_forgets_the_stage_that_failed():
    from engine.v3 import checkpoint as ck
    store = {}
    fx = fixture("en_3min")
    c1 = ck.Checkpoint("k", load=lambda key: store.get(key), save=lambda key, obj: store.__setitem__(key, json.loads(json.dumps(obj))))
    fake = Fake(fx, s2=lambda rec: "not json at all, not a scene")
    with pytest.raises(Exception) as ei:
        run(fx, fake, checkpoint=c1)
    assert ei.value.v3_checkpoint["forgot"] >= 1
    stages_kept = {r["stage"] for r in store["k"]["replies"].values()}
    assert "s1" in stages_kept and not any(s.startswith("s2") for s in stages_kept)   # the unreadable answers of the failed unit are not kept
    c2 = ck.Checkpoint("k", load=lambda key: store.get(key), save=lambda key, obj: store.__setitem__(key, json.loads(json.dumps(obj))))
    assert c2.loaded
    res, fake2 = run(fx, Fake(fx), checkpoint=c2)
    assert res["plan"]["planner"] == "v3" and not fake2.of("s1") and fake2.of("s2")
    spent = res["spend"]["parts"]["script"]
    assert spent == pytest.approx(sum(COST.get(c["kind"], COST["small"]) for c in fake2.calls), abs=1e-6)   # only what was asked again is paid
    assert res["research"]["v3"]["checkpoint"]["reused_calls"] >= 2 and res["research"]["v3"]["events"]["cache_hit"] >= 2


def test_the_research_is_kept_in_the_checkpoint_and_not_made_twice():
    from engine import researcher
    from engine.v3 import checkpoint as ck
    c = ck.Checkpoint("k")
    made = []

    def gather(topic, **k):
        made.append(topic)
        return "notes about " + topic, [{"title": "T", "url": "u", "publisher": "p"}]
    real = research.gather_notes
    research.gather_notes = gather
    try:
        with c.research_cached():
            first = research.gather_notes("rainbows", language="en")
        with c.research_cached():
            second = research.gather_notes("rainbows", language="en")
            other = research.gather_notes("lighthouses", language="en")
    finally:
        research.gather_notes = real
    assert first == second and made == ["rainbows", "lighthouses"] and other[0].endswith("lighthouses")
    assert c.summary()["reused_research"] == 1


# ---------------------------------------------------------------------------------------------- R210: the one known failure class (8 of 8 cartoon boards unusable)
def _cartoon_unit(n=4):
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=P.Case(board=True), minutes=3.0)
    sheet = {"beats": [{"narration": f"Beat number {i} says the sea is salty because rivers carry minerals.", "scene_type": "presenter", "intent": "explain"} for i in range(1, n + 1)]}
    return run_, stages.Unit(minutes=3.0), sheet


def test_boards_nobody_could_read_get_a_written_title_from_their_narration_instead_of_failing_the_section():
    run_, unit, sheet = _cartoon_unit(8)
    seen = []

    def chat(system, messages, **k):
        seen.append(1)
        return Reply("The boards are lovely, here you go: nothing readable.", {"cost_usd": 0.01})
    run_.calls.chat = chat
    good, problems, rounds = stages.free_props(run_, unit, sheet, list(range(8)), "SYSTEM", ".board")
    assert problems == [] and sorted(good) == list(range(1, 9)) and rounds == 2   # asked three times (once and two repairs), then the deterministic title
    for n, props in good.items():
        items = props["board"]["items"]
        assert len(items) == 1 and items[0]["zone"] == "top" and items[0]["write"].startswith("Beat number") and plan_mod.sanitize_props("presenter", props)
    assert run_.calls.ledger.events["board_salvaged"] == 8
    # and the whole unit no longer fails: write_unit's hard share counts only beats with NO props
    props, probs, rds = stages.write_props(run_, unit, {"beats": sheet["beats"]})
    assert all(p is not None for p in props)


def test_a_board_answer_in_any_envelope_is_still_read_not_replaced():
    run_, unit, sheet = _cartoon_unit(2)
    row = lambda n: {"beat": n, "board": {"items": [{"id": "a", "write": "Salt", "zone": "top", "say": "salty"}, {"id": "b", "draw": "wave", "zone": "centre", "say": "rivers"}]}}
    run_.calls.chat = lambda system, messages, **k: Reply(json.dumps([row(1), row(2)]), {"cost_usd": 0.01})
    good, problems, rounds = stages.free_props(run_, unit, sheet, [0, 1], "SYSTEM", ".board")
    assert problems == [] and rounds == 0 and good[1]["board"]["items"][0]["write"] == "Salt"
    assert "board_salvaged" not in run_.calls.ledger.events
