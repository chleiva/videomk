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

from engine import art_direction, director as v2_director, library, plan as plan_mod, research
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
    research.gather_notes = lambda topic, **k: (got, [{"title": "Vaccine", "url": "https://en.wikipedia.org/wiki/Vaccine", "publisher": "Wikipedia"}])
    res = v3.direct(req["prompt"], minutes=req["minutes"], options=req.get("options"), language=req.get("language"), music_tracks=TRACKS, chat=fake,
                    ask_small=kw.pop("ask_small", lambda s, u, n=120: ""), ask_big=ask_big or (lambda s, u, **k: "{}"), **kw)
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
    assert all(c["model"] == REVIEW_MODEL and c["thinking"] == "off" and c["effort"] == "low" for c in fake.calls if c["kind"] in ("s0", "music"))   # small calls: Haiku, thinking OFF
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
def v2_answer(fx):
    """What v2's single script call would answer for the same request: the same beats as one JSON plan."""
    sheet, scenes = fx["s1"][0], fx["s2"][0]
    return json.dumps({"legit": True, "title": sheet["title"], "description": sheet["description"], "mood": sheet["mood"], "theme": sheet["theme"], "voices": {"narrator": {}}, "sources_used": sheet.get("sources_used") or [],
                       "music": {"track": TRACKS[0]["id"]},
                       "beats": [{"narration": b["narration"], "scene": {"type": b["scene_type"], "props": scenes["beats"][i]["props"]}} for i, b in enumerate(sheet["beats"])]})


def test_a_hard_check_still_failing_after_two_rounds_falls_back_to_v2_and_the_failed_calls_are_counted():
    fx = broken("en_3min", lambda sh: sh["beats"][3].__setitem__("narration", ""))   # an empty narration without a pause: the patch below never repairs it
    fake = Fake(fx, s1r=lambda rec: {"beats": [{"n": 4, "narration": "  "}]})
    res, _ = run(fx, fake, ask_big=lambda s, u, **k: v2_answer(fixture("en_3min")))
    assert res["plan"]["planner"] == "v2-fallback" and res["legit"] and len(res["plan"]["beats"]) == 18
    assert "narration" in res["research"]["v3_fallback"] and "after 2 round(s)" in res["research"]["v3_fallback"]
    assert len(fake.of("s1")) == 1 and len(fake.of("s1r")) == 2 and not fake.of("s2")
    assert res["spend"]["parts"]["script"] == pytest.approx(COST["s1"] + 2 * COST["s1r"] + sum(COST["small"] for c in fake.calls if c["thinking"] == "off"), abs=1e-6)   # the small S0 calls were paid before it failed
    assert res["research"]["v3"]["planner"] == "v2-fallback" and res["spend"]["tokens"]["cache_read_tokens"] == 4000


@pytest.mark.parametrize("answer,why", [("I cannot write a beat sheet for this.", "no JSON object"), ({"legit": True, "beats": []}, "missing"), ({"legit": True, "title": "t", "description": "d", "mood": "calm", "theme": "paper",
                                                                                                              "voices": [], "sources_used": [], "beats": []}, "beats")])
def test_a_schema_invalid_answer_falls_back_to_v2(answer, why):
    fx = fixture("en_3min")
    res, fake = run(fx, Fake(fx, s1=lambda rec: answer), ask_big=lambda s, u, **k: v2_answer(fx))
    assert res["plan"]["planner"] == "v2-fallback" and why in res["research"]["v3_fallback"]
    assert not fake.of("s1r") and not fake.of("s2")


def test_an_exception_in_a_v3_stage_falls_back_and_a_refusal_is_not_a_failure():
    fx = fixture("en_3min")
    res, fake = run(fx, Fake(fx, s2=lambda rec: RuntimeError("the API timed out")), ask_big=lambda s, u, **k: v2_answer(fx))
    assert res["plan"]["planner"] == "v2-fallback" and "the API timed out" in res["research"]["v3_fallback"]
    refusal = {"legit": False, "reason": "This request cannot be made safely."}
    res, fake = run(fx, Fake(fx, s1=lambda rec: refusal))
    assert res["legit"] is False and res["reason"] == refusal["reason"] and "plan" not in res and not fake.of("s2")


def test_when_v2_fails_too_the_error_carries_what_v3_spent():
    fx = broken("en_3min", lambda sh: sh["beats"].clear())
    with pytest.raises(Exception) as ei:
        run(fx, Fake(fx), ask_big=lambda s, u, **k: "not json at all")
    assert ei.value.v3_spend["parts"]["script"] > 0


def _stored(env_, video_id):
    import boto3
    item = env_.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    return item, json.loads(boto3.client("s3", region_name="us-west-2").get_object(Bucket="videomk.com", Key=item["plan_key"])["Body"].read())


def test_through_the_plan_handler_v3_is_stamped_and_costed_and_a_fallback_keeps_its_stamp_and_its_costs(plan_env, monkeypatch):
    from engine.handlers import plan_handler
    fx = fixture("en_3min")
    fake = Fake(fx)
    monkeypatch.setattr(stages, "llm_chat", fake)
    state = plan_handler.handler({**start_video(plan_env, "h-v3"), "planner": "v3", "target_minutes": 3}, None)
    item, plan = _stored(plan_env, "h-v3")
    assert state["plot"]["legit"] and plan["planner"] == item["planner"] == "v3" and len(plan["beats"]) == 18
    assert float(item["c_script"]) == pytest.approx(sum(COST.get(c["kind"], COST["small"]) for c in fake.calls), abs=1e-5)   # every v3 call is on the video
    # a request v3 cannot write: the failed calls stay on the video, next to what v2 then spent
    bad = Fake(fx, s1=lambda rec: "no beat sheet today")
    monkeypatch.setattr(stages, "llm_chat", bad)
    plan_handler.handler({**start_video(plan_env, "h-fb"), "planner": "v3", "target_minutes": 3}, None)
    item, plan = _stored(plan_env, "h-fb")
    v3_cost = sum(COST.get(c["kind"], COST["small"]) for c in bad.calls)
    assert plan["planner"] == item["planner"] == "v2-fallback" and float(item["c_script"]) >= v3_cost + 0.01 - 1e-5   # (the stub's v2 call costs $0.01)


def test_the_handler_records_what_v3_spent_when_v2_fails_too(plan_env, monkeypatch):
    import boto3
    from engine import llm
    from engine.handlers import plan_handler
    fx = broken("en_3min", lambda sh: sh["beats"].clear())
    fake = Fake(fx)
    monkeypatch.setattr(stages, "llm_chat", fake)
    def v2_model(s, u, **k):
        if k.get("max_tokens", 0) <= 400:   # the small calls of v2's director (language, producer ...)
            return "en", {"model": "m", "cost_usd": 0.0, "tokens_in": 1, "tokens_out": 1}
        raise RuntimeError("v2's script call failed too")
    monkeypatch.setattr(llm, "complete", v2_model)
    with pytest.raises(RuntimeError, match="failed too"):
        plan_handler.handler({**start_video(plan_env, "h-both"), "planner": "v3", "target_minutes": 3}, None)
    item = plan_env.Table("Videos").get_item(Key={"video_id": "h-both"})["Item"]
    assert float(item["c_script"]) > sum(COST.get(c["kind"], COST["small"]) for c in fake.calls) - 1e-6


# ---------------------------------------------------------------------------------------------- the plan is the plan v2 makes
def shape(x):
    if isinstance(x, dict):
        return {k: shape(v) for k, v in x.items()}
    if isinstance(x, list):
        return [shape(x[0])] if x else []
    return type(x).__name__


@pytest.mark.parametrize("name", ["en_3min", "es_3min", "tiktok_30s"])
def test_downstream_sees_the_same_plan_shape_as_v2_for_the_same_inputs(name):
    fx = fixture(name)
    res3, _ = run(fx)
    req = fx["request"]
    research.gather_notes = lambda topic, **k: (fx["notes"], [{"title": "Vaccine", "url": "https://en.wikipedia.org/wiki/Vaccine", "publisher": "Wikipedia"}])
    res2 = v2_director.direct(req["prompt"], minutes=req["minutes"], options=req.get("options"), language=req.get("language"), music_tracks=TRACKS, ask_small=lambda s, u, n=120: "",
                              ask_big=lambda s, u, **k: v2_answer(fx))
    p2, p3 = res2["plan"], res3["plan"]
    assert set(res2) | {"spend"} == set(res3) and set(p3) - {"planner"} == set(p2), (set(p3) ^ set(p2))
    assert shape({k: v for k, v in p3.items() if k not in ("planner", "beats")}) == shape({k: v for k, v in p2.items() if k != "beats"})
    assert len(p2["beats"]) == len(p3["beats"])
    for a, b in zip(p2["beats"], p3["beats"]):
        assert shape(a) == shape(b) and a["narration"] == b["narration"] and a["scene"] == b["scene"], (a, b)
    assert set(p3["music"]) == set(p2["music"]) and p3["voices"] == p2["voices"] and p3["language"] == p2["language"] and p3["sources"] == p2["sources"]
    assert p3["planner"] == "v3" and "planner" not in p2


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
def test_v2_files_are_byte_identical_to_the_commit_wp3_started_from():
    import subprocess
    root = os.path.abspath(os.path.join(LAMBDAS, "..", ".."))
    try:
        base = subprocess.run(["git", "merge-base", "HEAD", "origin/ccr-3c41ecff-680028"], cwd=root, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:   # noqa: BLE001
        base = ""
    if not base:
        pytest.skip("no git history here")
    # art_direction.py is no longer listed: R197 changed `candidates()` on purpose (Auto honours a chosen Colors or 3D background, tests/test_look_aware_options.py)
    for rel in ("engine/director.py", "engine/staged.py", "engine/plan.py", "engine/length.py", "engine/quality.py", "engine/polyglot.py", "engine/skills.py", "engine/language.py"):
        now = open(os.path.join(LAMBDAS, rel), "rb").read()
        then = subprocess.run(["git", "show", f"{base}:backend/lambdas/{rel}"], cwd=root, capture_output=True, timeout=20).stdout
        assert hashlib.sha256(now).hexdigest() == hashlib.sha256(then).hexdigest(), f"{rel} changed since WP3 started"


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


def test_a_fallback_keeps_its_reason_stage_and_cost_on_the_video_and_a_v3_video_keeps_its_stage_ledger(plan_env, monkeypatch):
    """WP10: "how many videos fell back and why" is answerable from the table (scripts/v3_fallback_report.py)."""
    from engine.handlers import plan_handler
    fx = fixture("en_3min")
    bad = Fake(fx, s1=lambda rec: "no beat sheet today")
    monkeypatch.setattr(stages, "llm_chat", bad)
    plan_handler.handler({**start_video(plan_env, "w-fb"), "planner": "v3", "target_minutes": 3}, None)
    item, _ = _stored(plan_env, "w-fb")
    assert item["planner"] == "v2-fallback"
    assert item["v3_fallback_reason"].startswith("[s1] ") and len(item["v3_fallback_reason"]) <= 300   # the stage that was running, then the reason
    assert float(item["v3_fallback_cost"]) == pytest.approx(sum(COST.get(c["kind"], COST["small"]) for c in bad.calls), abs=1e-5)   # what the failed v3 calls cost (not v2's call)
    ledger = json.loads(item["v3_stages"])
    assert "s1" in ledger and all(len(v) == 6 for v in ledger.values()) and len(item["v3_stages"]) < 2000
    # a v3 video: the ledger, no fallback fields
    good = Fake(fx)
    monkeypatch.setattr(stages, "llm_chat", good)
    plan_handler.handler({**start_video(plan_env, "w-v3"), "planner": "v3", "target_minutes": 3}, None)
    item, _ = _stored(plan_env, "w-v3")
    assert item["planner"] == "v3" and "v3_fallback_reason" not in item and "v3_fallback_cost" not in item
    assert sum(v[1] for v in json.loads(item["v3_stages"]).values()) == pytest.approx(float(item["c_script"]), abs=1e-3)
    # a v2 video carries none of it
    plan_handler.handler(start_video(plan_env, "w-v2"), None)
    item, _ = _stored(plan_env, "w-v2")
    assert item["planner"] == "v2" and not {"v3_stages", "v3_fallback_reason", "v3_fallback_cost"} & set(item)


def test_a_replan_clears_the_old_fallback_record(plan_env, monkeypatch):
    from engine.handlers import plan_handler
    fx = fixture("en_3min")
    monkeypatch.setattr(stages, "llm_chat", Fake(fx, s1=lambda rec: "no beat sheet today"))
    plan_handler.handler({**start_video(plan_env, "w-re"), "planner": "v3", "target_minutes": 3}, None)
    assert "v3_fallback_reason" in _stored(plan_env, "w-re")[0]
    monkeypatch.setattr(stages, "llm_chat", Fake(fx))
    plan_handler.handler({**start_video(plan_env, "w-re"), "planner": "v3", "target_minutes": 3}, None)
    item = _stored(plan_env, "w-re")[0]
    assert item["planner"] == "v3" and "v3_fallback_reason" not in item and "v3_fallback_cost" not in item


def test_v3_attributes_are_small_and_never_raise():
    from engine.handlers import plan_handler
    assert plan_handler._v3_attributes({}) == {} and plan_handler._v3_attributes(None) == {}
    out = plan_handler._v3_attributes({"v3_fallback": "x" * 900, "v3_fallback_stage": "s2", "v3": {"cost_usd": 0.12345678, "stages": {"s2": {"calls": 2, "cost_usd": 0.1, "tokens_in": 5, "tokens_out": 6}}}})
    assert len(out["v3_fallback_reason"]) == 300 and out["v3_fallback_reason"].startswith("[s2] ") and float(out["v3_fallback_cost"]) == pytest.approx(0.123457)
    assert json.loads(out["v3_stages"]) == {"s2": [2, 0.1, 5, 6, 0, 0]}
    assert plan_handler._v3_attributes({"v3": {"stages": {"s": "garbage"}}}) == {}   # a malformed ledger is no record, not a failed plan
