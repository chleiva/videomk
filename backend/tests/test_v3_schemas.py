"""WP2 of Engine v3: schemas, validators and the opt-in LLM arguments (docs/ENGINE_V3_REVIEW_2026-11-29.md sections 4.3, 5 and 8).

Deterministic: no model, no network (a fake Bedrock client records the request body)."""
import copy
import hashlib
import io
import json

import pytest
from botocore.exceptions import ClientError

from engine import llm, plan as plan_mod
from engine.scenes import registry as reg
from engine.v3 import schemas as S

HAIKU = "global.anthropic.claude-haiku-5-5"
SONNET = "global.anthropic.claude-sonnet-5-5"
CLAUDE4 = "eu.anthropic.claude-sonnet-4-5-v1:0"
TOOLS = [{"name": "t", "description": "d", "input_schema": {"type": "object", "properties": {}}}]
SCHEMA = {"type": "object", "properties": {"language": {"type": "string", "enum": ["en", "es"]}}, "required": ["language"], "additionalProperties": False}


class Fake:
    def __init__(self, content=None, usage=None, fail_first=None):
        self.calls = []
        self.content = content or [{"type": "text", "text": "ok"}]
        self.usage = usage or {"input_tokens": 1, "output_tokens": 1}
        self.fail_first = fail_first

    def invoke_model(self, modelId, body):
        self.calls.append((modelId, body))
        if self.fail_first and len(self.calls) == 1:
            raise self.fail_first
        return {"body": io.BytesIO(json.dumps({"content": self.content, "usage": self.usage, "stop_reason": "end_turn"}).encode())}


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(llm, "_client", f)
    monkeypatch.setattr(llm, "_cache_broken", False)
    monkeypatch.setattr(llm, "STRUCTURED_OUTPUT_MODE", "format")
    return f


def body_of(f, i=-1):
    return json.loads(f.calls[i][1])


# ---------------------------------------------------------------------------------------------- defaults preserve today's request, byte for byte
SYS_CACHE = "A" * 3500 + llm.CACHE_BREAK + "tail"
# sha256 of "<model>\n<body>" produced by the code BEFORE WP2 (engine/llm.py at origin/ccr-3c41ecff-680028)
GOLDEN = {
    "complete_sonnet": "f942433ced90b9beb1edc91803af5879ff33274ec6744293ca1bc5fc2c9b125e",
    "complete_sonnet_effort": "401e4c242f67030dc761682e0f2729f69d5686dc1469e155978a6851b8996b85",
    "complete_haiku": "43130568a700310ef1dd314c60483bc05e9ada3470ef0491388d2b486ca3ebb5",
    "complete_claude4": "e820634653b143632d408a856620abf0b0242f67099c403205f1cab35e92078a",
    "complete_cache": "4b61ee1d8de88a798f653f6ccaa5b9816609ee5549da3265bd3137ae4f023c6b",
    "complete_images": "a6891ed8eb3542eb32857e7e9988d68169d0be1dfc6e449df01cf9ff8423c873",
    "tools_default": "298e77d66f2219bf7c0253f77d64444ad6eb0fd5aaf6a43b007a97f295f17300",
    "tools_sonnet_none": "fa5fbebf9fe4cc56059bcdbcd9d3b7c5b1ee2feff0bda92d6cc6a5918a5b624d",
    "tools_claude4": "0376b9bf275b43df89a5f1453f742f02edd7e56c88c27c7188022ed993ac6946",
}


def test_request_bodies_are_byte_identical_when_the_new_arguments_are_omitted(fake):
    msgs = [{"role": "user", "content": "q"}]
    runs = {
        "complete_sonnet": lambda: llm.complete("sys", "hi"),
        "complete_sonnet_effort": lambda: llm.complete("sys", "hi", max_tokens=300, effort="low"),
        "complete_haiku": lambda: llm.complete("sys", "hi", max_tokens=20, model=HAIKU, effort="low"),
        "complete_claude4": lambda: llm.complete("sys", "hi", model=CLAUDE4, temperature=0.3),
        "complete_cache": lambda: llm.complete(SYS_CACHE, "hi"),
        "complete_images": lambda: llm.complete("sys", "hi", images=[b"\xff\xd8abc"]),
        "tools_default": lambda: llm.complete_tools("sys", msgs, TOOLS),
        "tools_sonnet_none": lambda: llm.complete_tools(SYS_CACHE, msgs, TOOLS, max_tokens=500, model=SONNET, effort="medium", tool_choice={"type": "none"}),
        "tools_claude4": lambda: llm.complete_tools("sys", msgs, TOOLS, model=CLAUDE4),
    }
    for name, run in runs.items():
        n = len(fake.calls)
        run()
        model, body = fake.calls[n]
        assert hashlib.sha256((model + "\n" + body).encode()).hexdigest() == GOLDEN[name], name


def test_explicit_none_and_false_are_the_same_as_omitting(fake):
    llm.complete("sys", "hi")
    llm.complete("sys", "hi", thinking=None, output_format=None, output_mode=None)
    llm.complete_tools("sys", [{"role": "user", "content": "q"}], TOOLS)
    llm.complete_tools("sys", [{"role": "user", "content": "q"}], TOOLS, thinking=None, output_format=None, cache_history=False)
    assert fake.calls[0] == fake.calls[1] and fake.calls[2] == fake.calls[3]


# ---------------------------------------------------------------------------------------------- thinking
def test_thinking_off_per_model_uses_the_documented_parameter(fake):
    llm.complete("sys", "hi", model=HAIKU, effort="low", max_tokens=20, thinking="off")
    b = body_of(fake)
    assert b["thinking"] == {"type": "disabled"} and b["output_config"] == {"effort": "low"} and b["max_tokens"] == 20
    llm.complete("sys", "hi", model=SONNET, effort="low", thinking="off")
    assert body_of(fake)["thinking"] == {"type": "between_tools"}   # `disabled` is a 400 on Sonnet 5.5
    llm.complete("sys", "hi", model=HAIKU, thinking=False)   # effort None -> medium, allowed
    assert body_of(fake)["thinking"] == {"type": "disabled"}
    llm.complete("sys", "hi", model=CLAUDE4, thinking="off")   # older models do not take the field
    assert "thinking" not in body_of(fake)


def test_thinking_on_adaptive_dict_and_the_guards(fake):
    llm.complete("sys", "hi", model=SONNET, thinking="on")
    assert body_of(fake)["thinking"] == {"type": "adaptive"}
    llm.complete("sys", "hi", model=SONNET, thinking={"type": "adaptive", "display": "summarized"})
    assert body_of(fake)["thinking"] == {"type": "adaptive", "display": "summarized"}
    with pytest.raises(ValueError):
        llm.complete("sys", "hi", model=SONNET, effort="xhigh", thinking="off")   # off is accepted at effort high or below only
    with pytest.raises(ValueError):
        llm.complete("sys", "hi", model="global.anthropic.claude-opus-5-5", thinking="off")   # cannot be disabled at all
    with pytest.raises(ValueError):
        llm.complete("sys", "hi", model=HAIKU, thinking="sometimes")
    assert len(fake.calls) == 2   # the refused ones never reached the model


def test_thinking_reaches_complete_tools(fake):
    llm.complete_tools("sys", [{"role": "user", "content": "q"}], TOOLS, model=HAIKU, thinking="off")
    assert body_of(fake)["thinking"] == {"type": "disabled"}


# ---------------------------------------------------------------------------------------------- structured output
def test_output_format_goes_into_output_config_format(fake):
    llm.complete("sys", "hi", model=HAIKU, effort="low", output_format=SCHEMA)
    b = body_of(fake)
    assert b["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}}
    assert "tools" not in b and "output_format" not in b   # the deprecated top-level name is never sent
    llm.complete("sys", "hi", model=HAIKU, output_format={"type": "json_schema", "schema": SCHEMA})   # an already wrapped one is not wrapped twice
    assert body_of(fake)["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    llm.complete("sys", "hi", model=CLAUDE4, output_format=SCHEMA)
    assert body_of(fake)["output_config"] == {"format": {"type": "json_schema", "schema": SCHEMA}} and body_of(fake)["temperature"] == 0.5


def test_output_format_with_thinking_off_is_the_probe_request(fake):
    llm.complete("sys", "hi", model=HAIKU, effort="low", max_tokens=60, thinking="off", output_format=SCHEMA)
    b = body_of(fake)
    assert b["thinking"] == {"type": "disabled"} and b["output_config"]["format"]["schema"] == SCHEMA


def test_the_tool_fallback_carries_the_schema_in_one_tool_and_returns_the_input_as_json(monkeypatch):
    f = Fake(content=[{"type": "tool_use", "id": "x", "name": "respond", "input": {"language": "es"}}])
    monkeypatch.setattr(llm, "_client", f)
    monkeypatch.setattr(llm, "_cache_broken", False)
    text, _ = llm.complete("sys", "hi", model=SONNET, output_format=SCHEMA, output_mode="tool")
    b = body_of(f)
    assert json.loads(text) == {"language": "es"}
    assert b["tools"] == [{"name": "respond", "description": llm.structured_tool(SCHEMA)["description"], "input_schema": SCHEMA, "strict": True}]
    assert b["tool_choice"] == {"type": "auto"}   # a forced choice is a 400 on Sonnet 5.5
    assert "respond" in b["system"] and "output_config" in b and "format" not in b["output_config"]
    llm.complete("sys", "hi", model=CLAUDE4, output_format=SCHEMA, output_mode="tool")
    assert body_of(f)["tool_choice"] == {"type": "tool", "name": "respond"}   # older models may be forced


def test_structured_mode_can_be_set_for_the_process(monkeypatch):
    f = Fake()
    monkeypatch.setattr(llm, "_client", f)
    monkeypatch.setattr(llm, "STRUCTURED_OUTPUT_MODE", "tool")
    llm.complete("sys", "hi", model=HAIKU, output_format=SCHEMA)
    assert body_of(f)["tools"][0]["name"] == "respond"


def test_the_text_of_a_structured_reply_is_unchanged_in_format_mode(fake):
    text, meta = llm.complete("sys", "hi", model=HAIKU, output_format=SCHEMA)
    assert text == "ok" and meta["model"] == HAIKU


# ---------------------------------------------------------------------------------------------- cache checkpoint for complete_tools history
def _loop_messages():
    return [{"role": "user", "content": "find it"},
            {"role": "assistant", "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "tool_use", "id": "a", "name": "t", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "result"}]}]


def test_cache_history_is_opt_in_and_marks_only_the_last_block(fake):
    msgs = _loop_messages()
    before = copy.deepcopy(msgs)
    llm.complete_tools("sys", msgs, TOOLS, model=SONNET)
    assert "cache_control" not in json.dumps(body_of(fake))
    llm.complete_tools("sys", msgs, TOOLS, model=SONNET, cache_history=True)
    sent = body_of(fake)["messages"]
    assert sent[-1]["content"][-1]["cache_control"] == {"type": "ephemeral"} and sent[-1]["content"][-1]["tool_use_id"] == "a"
    assert json.dumps(sent).count("cache_control") == 1   # one checkpoint, none left on earlier turns
    assert msgs == before   # the caller's list is not changed


def test_cache_history_honours_the_system_cache_break_and_counts_cache_tokens(monkeypatch):
    f = Fake(usage={"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 2000, "cache_creation_input_tokens": 100})
    monkeypatch.setattr(llm, "_client", f)
    monkeypatch.setattr(llm, "_cache_broken", False)
    _, _, meta = llm.complete_tools(SYS_CACHE, [{"role": "user", "content": "q"}], TOOLS, model=SONNET, cache_history=True)
    b = body_of(f)
    assert isinstance(b["system"], list) and b["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert b["messages"][-1]["content"] == [{"type": "text", "text": "q", "cache_control": {"type": "ephemeral"}}]   # a plain string becomes a block
    assert meta["cache_read_tokens"] == 2000 and meta["cache_write_tokens"] == 100
    assert meta["cost_usd"] == pytest.approx(llm.estimate_cost(SONNET, 10, 5, 2000, 100))
    # without it the meta keeps today's keys
    _, _, meta0 = llm.complete_tools("sys", [{"role": "user", "content": "q"}], TOOLS, model=SONNET)
    assert set(meta0) == {"model", "tokens_in", "tokens_out", "cost_usd"}


def test_cache_history_does_not_mark_a_thinking_block():
    assert llm.history_checkpoint([{"role": "assistant", "content": [{"type": "thinking", "thinking": "x", "signature": "s"}]}])[0]["content"][0].get("cache_control") is None
    assert llm.history_checkpoint([]) == []


def test_a_model_that_rejects_the_cache_field_is_repeated_once_without_it(monkeypatch):
    err = ClientError({"Error": {"Code": "ValidationException", "Message": "cache_control is not supported"}}, "InvokeModel")
    f = Fake(fail_first=err)
    monkeypatch.setattr(llm, "_client", f)
    monkeypatch.setattr(llm, "_cache_broken", False)
    llm.complete_tools("sys", [{"role": "user", "content": "q"}], TOOLS, model=SONNET, cache_history=True)
    assert len(f.calls) == 2 and "cache_control" in f.calls[0][1] and "cache_control" not in f.calls[1][1]
    assert llm._cache_broken is True
    monkeypatch.setattr(llm, "_cache_broken", False)


# ---------------------------------------------------------------------------------------------- schemas from the registry
BUILTIN_SAMPLES = {
    "title": {"title": "Why the sky is blue", "subtitle": "A short story of light"},
    "bullets": {"heading": "Three things", "items": ["One", "Two", "Three"], "style": "cards", "accent": "teal"},
    "diagram": {"title": "Flow", "nodes": [{"id": "a", "label": "Start"}, {"id": "b", "label": "End", "icon": "flag"}], "edges": [["a", "b", "then"]]},
    "chart": {"kind": "bar", "title": "Visitors", "labels": ["2020", "2021", "2022"], "values": [1.5, 2, 3.25], "unit": "M"},
    "timeline": {"title": "Events", "events": [{"date": "1990", "label": "First"}, {"date": "2000", "label": "Second"}]},
    "stat": {"value": "73%", "label": "of people agree"},
    "quote": {"text": "Less is more.", "attribution": "Mies"},
    "image": {"image_query": "red fox in snow", "alt": "A fox"},
    "gallery": {"image_queries": ["eiffel tower", "louvre museum"], "alt": "Paris"},
    "clip": {"clip_query": "waves on rocks", "alt": "sea waves breaking"},
}


@pytest.fixture(scope="module")
def elements():
    reg.load_all()
    return reg.ELEMENTS


def test_every_scene_type_the_director_can_use_has_a_schema(elements):
    types = S.known_scene_types()
    assert set(S.BUILTIN_PROPS) <= set(types) and set(types) >= {n for n, e in elements.items() if not e.hidden}
    assert not {n for n, e in elements.items() if e.hidden} & set(types)   # presenter, slide, vector_scene, whiteboard are written by special paths
    assert set(S.known_scene_types(include_hidden=True)) >= set(types) | {"whiteboard"}
    for t in types:
        sc = S.props_schema(t)
        assert sc["type"] == "object" and sc["additionalProperties"] is False and sc["properties"], t
    with pytest.raises(ValueError):
        S.props_schema("nope")


def test_element_schemas_accept_the_elements_own_samples_and_the_sanitiser_agrees(elements):
    for name in S.known_scene_types(include_hidden=True):
        if name in S.BUILTIN_PROPS:
            continue
        for sample in elements[name].samples:
            assert S.check(sample, S.props_schema(name)) == [], (name, S.check(sample, S.props_schema(name)))


def test_builtin_schemas_agree_with_plan_sanitize_props():
    assert set(BUILTIN_SAMPLES) == set(S.BUILTIN_PROPS)
    for name, sample in BUILTIN_SAMPLES.items():
        assert S.check(sample, S.props_schema(name)) == [], name
        plan_mod.sanitize_props(name, sample)   # the real cleaner accepts it too
        extra = dict(sample, surprise=1)
        assert S.check(extra, S.props_schema(name)), name   # closed objects
        for req in S.props_schema(name)["required"]:
            assert S.check({k: v for k, v in sample.items() if k != req}, S.props_schema(name)), (name, req)


def test_enums_and_optional_keys_come_from_the_element_docs(elements):
    assert S.props_schema("pictogram")["properties"]["icon"]["enum"] == ["person", "dot", "square", "heart", "house"]
    assert "title" not in S.props_schema("pictogram")["required"]   # `title (<=50, optional)`
    assert "winner" not in S.props_schema("versus")["required"] and S.props_schema("versus")["properties"]["winner"] == {"type": "string", "enum": ["a", "b"]}
    assert S.props_schema("chart")["properties"]["kind"]["enum"] == ["bar", "line"]
    assert S.props_schema("scale_compare")["properties"]["items"]["items"]["properties"]["value"]["type"] in ("integer", "number", "anyOf") or "anyOf" in S.props_schema("scale_compare")["properties"]["items"]["items"]["properties"]["value"]


def _no_limits(node):
    if isinstance(node, dict):
        for k, v in node.items():
            assert k not in ("minLength", "maxLength", "minimum", "maximum", "minItems", "maxItems", "pattern", "format", "$ref", "oneOf", "allOf"), k
            _no_limits(v)
            if k == "type" and v == "object":
                assert node.get("additionalProperties") is False
    elif isinstance(node, list):
        for v in node:
            _no_limits(v)


def test_schemas_use_only_what_structured_output_supports():
    types = S.known_scene_types()
    for sc in (S.beat_sheet_schema(types, speakers=["maya", "leo"]), S.scenes_schema(types), S.patch_schema(types, beats=[2, 5]), S.music_schema(["a", "b"]),
               S.language_variant_schema(["en", "es"]), S.producer_schema(["x", "y"]), S.direction_schema(["footage", "whiteboard"])):
        _no_limits(sc)
        json.dumps(sc)


def test_beat_sheet_scene_type_enum_is_built_per_video():
    sc = S.beat_sheet_schema(["title", "bullets", "image"])
    beat = sc["properties"]["beats"]["items"]
    assert beat["properties"]["scene_type"]["enum"] == ["title", "bullets", "image"]
    assert "speaker" not in beat["properties"] and "chart" not in json.dumps(sc)
    assert S.beat_sheet_schema(["title"], speakers=["maya"])["properties"]["beats"]["items"]["properties"]["speaker"]["enum"] == ["maya"]
    assert sc["properties"]["mood"]["enum"] == ["calm", "bright", "tense"]
    assert sc["required"] == ["legit", "title", "description", "mood", "beats"]
    with pytest.raises(ValueError):
        S.beat_sheet_schema([])
    with pytest.raises(ValueError):
        S.beat_sheet_schema(["hologram"])


def test_scenes_schema_has_one_branch_per_allowed_type_with_that_types_props():
    sc = S.scenes_schema(["title", "chart"])
    branches = sc["properties"]["beats"]["items"]["anyOf"]
    assert [b["properties"]["scene_type"]["enum"][0] for b in branches] == ["title", "chart"]
    assert branches[1]["properties"]["props"] == S.props_schema("chart") and "kind" in branches[1]["properties"]["props"]["properties"]
    one = S.scenes_schema(["stat"])["properties"]["beats"]["items"]
    assert "anyOf" not in one and one["properties"]["props"] == S.props_schema("stat")


def test_the_patch_schema_can_only_name_the_listed_beats():
    sc = S.patch_schema(["title", "stat"], beats=[5, 2, 2])
    for branch in sc["properties"]["beats"]["items"]["anyOf"]:
        assert branch["properties"]["n"]["enum"] == [2, 5]
    assert "enum" not in S.patch_schema(["title"])["properties"]["beats"]["items"]["anyOf"][0]["properties"]["n"]


# ---------------------------------------------------------------------------------------------- validators
def _sheet(**over):
    base = {"legit": True, "title": "How black holes form", "description": "A short explainer.", "mood": "calm", "beats": [
        {"narration": "Stars end their lives in different ways.", "scene_type": "image", "intent": "a dying star"},
        {"narration": "Some collapse under their own weight.", "scene_type": "bullets", "intent": "the three steps", "chapter": "Collapse"},
        {"narration": "", "scene_type": "image", "intent": "let it land", "pause": {"hold": 4, "why": "the key line comes next"}},
        {"narration": "What is left is a black hole.", "scene_type": "stat", "intent": "the one number"}]}
    base.update(over)
    return base


TYPES = ["title", "bullets", "image", "stat", "chart"]


def test_a_good_beat_sheet_has_no_problems_and_a_refusal_needs_nothing_else():
    assert S.validate_beat_sheet(_sheet(), TYPES) == []
    assert S.validate_beat_sheet({"legit": False, "reason": "unsafe", "title": "", "description": "", "mood": "calm", "beats": []}, TYPES) == []


def test_validate_beat_sheet_lists_each_problem_with_its_beat_number():
    sheet = _sheet()
    sheet["beats"][0]["scene_type"] = "hologram"                     # not allowed for this video
    sheet["beats"][1]["narration"] = ""                              # silent without a pause
    sheet["beats"][2]["pause"]["hold"] = 30                          # out of range
    del sheet["beats"][3]["intent"]                                  # structure
    sheet["title"] = "T" * 80
    problems = S.validate_beat_sheet(sheet, TYPES)
    by_beat = {}
    for p in problems:
        by_beat.setdefault(p["beat"], []).append(p["field"])
    assert 1 in by_beat and "scene_type" in by_beat[1]
    assert S.failing_beats(problems) == [1, 4]   # structural problems stop the semantic ones: repair those first
    sheet["beats"][0]["scene_type"] = "image"
    del_fixed = copy.deepcopy(sheet)
    del_fixed["beats"][3]["intent"] = "the number"
    problems = S.validate_beat_sheet(del_fixed, TYPES)
    assert S.failing_beats(problems) == [2, 3]
    assert {(p["beat"], p["field"]) for p in problems} == {(None, "title"), (2, "narration"), (3, "pause.hold")}
    assert S.repair_request(problems)[1] == {"beat": 2, "error": "narration: empty narration without a pause"}
    assert S.repair_request(problems)[0] == {"error": "title: title must be 1-60 characters (it is 80)"}


def test_validate_beat_sheet_never_raises_on_garbage():
    for junk in (None, [], "text", {"beats": "x"}, {"legit": True}, {"legit": True, "title": 3, "description": "", "mood": "calm", "beats": [1]}):
        out = S.validate_beat_sheet(junk, TYPES)
        assert out and all({"beat", "field", "error"} <= set(p) for p in out)


def test_speaker_must_be_in_the_cast_and_extra_keys_are_refused():
    sheet = _sheet()
    sheet["beats"][0]["speaker"] = "bob"
    assert S.failing_beats(S.validate_beat_sheet(sheet, TYPES, speakers=["maya", "leo"])) == [1]
    sheet["beats"][0]["speaker"] = "maya"
    assert S.validate_beat_sheet(sheet, TYPES, speakers=["maya", "leo"]) == []
    sheet["beats"][1]["colour"] = "red"
    assert S.failing_beats(S.validate_beat_sheet(sheet, TYPES, speakers=["maya"])) == [2]


def _scenes(types):
    samples = {"image": BUILTIN_SAMPLES["image"], "bullets": BUILTIN_SAMPLES["bullets"], "stat": BUILTIN_SAMPLES["stat"], "title": BUILTIN_SAMPLES["title"], "chart": BUILTIN_SAMPLES["chart"]}
    return {"beats": [{"n": i, "scene_type": t, "props": copy.deepcopy(samples[t])} for i, t in enumerate(types, start=1)]}


def test_validate_scenes_finds_the_failing_beats_only():
    types = ["image", "bullets", "image", "stat"]
    assert S.validate_scenes(_scenes(types), types) == []
    bad = _scenes(types)
    bad["beats"][1]["props"]["items"] = "not a list"       # schema
    bad["beats"][2]["props"]["image_query"] = "  "         # schema fine, sanitize_props refuses
    bad["beats"][3]["scene_type"] = "chart"                # echoed type differs from the beat sheet
    problems = S.validate_scenes(bad, types)
    assert S.failing_beats(problems) == [2, 3, 4]
    assert {p["beat"]: p["field"] for p in problems}[2].startswith("props.items")
    assert any(p["beat"] == 3 and "unusable for image" in p["error"] for p in problems)
    assert S.validate_scenes(bad, types, sanitize=False) != problems and S.failing_beats(S.validate_scenes(bad, types, sanitize=False)) == [2, 4]


def test_validate_scenes_missing_duplicate_and_stranger_entries():
    types = ["image", "stat"]
    s = _scenes(types)
    s["beats"].append(dict(s["beats"][0]))                              # beat 1 twice
    s["beats"].append({"n": 9, "scene_type": "stat", "props": {}})      # no such beat
    problems = S.validate_scenes(s, types)
    assert (1, "n") in {(p["beat"], p["field"]) for p in problems} and (9, "n") in {(p["beat"], p["field"]) for p in problems}
    s2 = _scenes(types)
    del s2["beats"][1]
    assert S.validate_scenes(s2, types) == [{"beat": 2, "field": "props", "error": "no scene for this beat"}]
    assert S.validate_scenes("x", types)[0]["beat"] is None


def test_a_patch_replaces_only_the_listed_beats():
    sheet = _sheet()
    types = [b["scene_type"] for b in sheet["beats"]]
    good = {"beats": [{"n": 2, "narration": "A rewritten second beat."}, {"n": 4, "narration": "New last line.", "scene_type": "stat", "props": BUILTIN_SAMPLES["stat"]}]}
    assert S.validate_patch(good, [2, 4], types, TYPES) == []
    patched = S.apply_patch(sheet, good, [2, 4])
    assert patched["beats"][1]["narration"] == "A rewritten second beat." and patched["beats"][3]["props"] == BUILTIN_SAMPLES["stat"]
    assert patched["beats"][0] == sheet["beats"][0] and patched["beats"][2] == sheet["beats"][2] and sheet["beats"][1]["narration"].startswith("Some")   # the input is not changed
    # a patch that touches a beat it was not asked about
    sneaky = {"beats": [{"n": 1, "narration": "changed"}, {"n": 2, "narration": "ok"}]}
    assert [(p["beat"], p["field"]) for p in S.validate_patch(sneaky, [2], types, TYPES)] == [(1, "n")]
    assert S.apply_patch(sheet, sneaky, [2])["beats"][0] == sheet["beats"][0]
    # missing replacement, bad type, empty narration, unusable props
    broken = {"beats": [{"n": 2, "narration": " "}, {"n": 4, "scene_type": "hologram", "props": {}}]}
    got = {(p["beat"], p["field"]) for p in S.validate_patch(broken, [2, 4, 5], types + ["image"], TYPES)}
    assert got == {(2, "narration"), (4, "scene_type"), (5, "patch")}
    assert S.validate_patch(None, [1], types)[0]["field"] == "patch"
    unusable = {"beats": [{"n": 3, "scene_type": "image", "props": {"image_query": " ", "alt": "x"}}]}
    assert "unusable for image" in S.validate_patch(unusable, [3], types, TYPES)[0]["error"]


def test_music_language_producer_replies():
    tracks = ["calm-one", "bright-two"]
    assert S.validate_music({"track": "calm-one"}, tracks, 10) == []
    assert S.validate_music({"track": "calm-one", "changes": [{"beat": 5, "track": "bright-two"}]}, tracks, 10) == []
    assert S.validate_music({"track": "nope"}, tracks, 10)
    assert S.validate_music({"track": "calm-one", "changes": [{"beat": 1, "track": "bright-two"}]}, tracks, 10)[0]["field"] == "changes.beat"
    too_many = {"track": "calm-one", "changes": [{"beat": b, "track": "bright-two"} for b in (3, 5, 7)]}
    assert S.validate_music(too_many, tracks, 10)[0]["field"] == "changes"
    assert S.validate_music(None, tracks, 10)
    assert S.validate_language_variant({"language": "es", "variant": "es-MX"}, ["en", "es"]) == []
    assert S.validate_language_variant({"language": "es", "variant": ""}, ["en", "es"]) == []
    assert S.validate_language_variant({"language": "es", "variant": "en-GB"}, ["en", "es"])
    assert S.validate_language_variant({"language": "xx", "variant": ""}, ["en", "es"])
    assert S.validate_producer({"skills": ["a"]}, ["a", "b", "c"]) == []
    assert S.validate_producer({"skills": ["a", "b", "c"]}, ["a", "b", "c"])
    assert S.validate_producer({"skills": ["z"]}, ["a"])
    sc = S.direction_schema(["footage", "cartoon"])
    assert S.check({"direction": "cartoon", "why": "fits"}, sc) == [] and S.check({"direction": "x", "why": "y"}, sc)


def test_the_validator_subset():
    assert S.check(3, {"type": "integer"}) == [] and S.check(True, {"type": "integer"}) and S.check(float("nan"), {"type": "number"})
    assert S.check([1, "a"], {"type": "array", "items": {"type": "integer"}}) == ["$[1]: expected integer, got str"]
    assert S.check("a", {"anyOf": [{"type": "integer"}, {"type": "string"}]}) == []
    assert S.check("a", {"anyOf": [{"type": "integer"}, {"type": "boolean"}]})
