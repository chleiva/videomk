"""Owner directive, 2 Dec 2026: "For the Haiku model, the minimum we should always use is medium. We cannot use low effort of Haiku. That's very bad."

Deterministic: a fake Bedrock client records each request body, no live call. Every place that builds a Bedrock body is exercised (engine/llm.complete and complete_tools, the v3 conversation
call, the intake client); the source scan fails on any `effort="low"` that goes together with the Haiku model."""
import ast
import inspect
import io
import json
import os

import pytest

from common import intake, model_roles
from engine import llm
from engine.v3 import stages

HAIKU = "global.anthropic.claude-haiku-5-5"
HAIKU_EU = "eu.anthropic.claude-haiku-5-5"
SONNET = "global.anthropic.claude-sonnet-5-5"
TOOLS = [{"name": "t", "description": "d", "input_schema": {"type": "object", "properties": {}}}]
BELOW = [None, "none", "minimal", "low"]
RANK = model_roles.EFFORT_RANK


class Fake:
    def __init__(self):
        self.bodies = []

    def invoke_model(self, modelId, body):
        self.bodies.append(json.loads(body))
        return {"body": io.BytesIO(json.dumps({"content": [{"type": "text", "text": "{}"}], "usage": {"input_tokens": 1, "output_tokens": 1}, "stop_reason": "end_turn"}).encode())}


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(llm, "_client", f)
    monkeypatch.setattr(llm, "_cache_broken", False)
    monkeypatch.setattr(intake, "_bedrock_client", lambda timeout: f)
    return f


def _paths(model, effort, thinking=None):
    """Every request builder of the engine, asked for (model, effort)."""
    kw = {} if effort is None else {"effort": effort}
    t = {} if thinking is None else {"thinking": thinking}
    llm.complete("s", "u", max_tokens=300, model=model, **kw, **t)
    llm.complete_tools("s", [{"role": "user", "content": "q"}], TOOLS, model=model, **kw, **t)
    stages.llm_chat("s", [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}, {"role": "user", "content": "q2"}], model=model, effort=effort or "low", max_tokens=300, **t)
    return ["complete", "complete_tools", "v3_converse"]


@pytest.mark.parametrize("effort", BELOW + ["medium", "high"])
@pytest.mark.parametrize("model", [HAIKU, HAIKU_EU, "global.anthropic.claude-haiku-5-5-custom"])
def test_every_haiku_request_builder_sends_medium_or_higher(fake, model, effort):
    names = _paths(model, effort)
    assert len(fake.bodies) == len(names) == 3
    for name, body in zip(names, fake.bodies):
        sent = body["output_config"]["effort"]
        assert RANK[sent] >= RANK["medium"], (name, sent)
        assert sent == (effort if effort in ("medium", "high") else "medium"), name   # raised to medium, never to something else; medium and high untouched


@pytest.mark.parametrize("effort", BELOW)
def test_the_floor_also_holds_with_thinking_off(fake, effort):
    _paths(HAIKU, effort, thinking="off")
    for body in fake.bodies:
        assert body["output_config"]["effort"] == "medium" and body["thinking"] == {"type": "disabled"}


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
def test_sonnet_effort_is_not_touched_by_the_floor(fake, effort):
    llm.complete("s", "u", model=SONNET, effort=effort)
    llm.complete_tools("s", [{"role": "user", "content": "q"}], TOOLS, model=SONNET, effort=effort)
    assert [b["output_config"]["effort"] for b in fake.bodies] == [effort, effort]


def test_the_default_effort_of_complete_tools_is_medium(fake):
    assert inspect.signature(llm.complete_tools).parameters["effort"].default == "medium"
    llm.complete_tools("s", [{"role": "user", "content": "q"}], TOOLS, model=HAIKU)
    assert fake.bodies[0]["output_config"]["effort"] == "medium"


@pytest.mark.parametrize("env_model", [None, HAIKU_EU])
def test_the_intake_client_sends_medium_for_the_haiku_role(fake, monkeypatch, env_model):
    if env_model:
        monkeypatch.setenv("INTAKE_CHECK_MODEL_ID", env_model)
    intake._ask_model("intake_check", "s", "u", max_tokens=700, timeout=intake.MODEL_TIMEOUT_S)
    assert fake.bodies[0]["output_config"]["effort"] == "medium"


def test_the_intake_client_floors_an_operator_override_below_medium(fake, monkeypatch):
    monkeypatch.setitem(model_roles.ROLES, "intake_check", ("INTAKE_CHECK_MODEL_ID", "haiku", "low"))   # the table itself saying low is still floored where the body is built
    intake._ask_model("intake_check", "s", "u", max_tokens=700, timeout=intake.MODEL_TIMEOUT_S)
    assert fake.bodies[0]["output_config"]["effort"] == "medium"


def test_the_role_tables_never_name_haiku_below_medium(monkeypatch):
    for k in list(os.environ):
        if k.endswith("_EFFORT") or k.endswith("_MODEL_ID"):
            monkeypatch.delenv(k, raising=False)
    haiku = model_roles.haiku()
    seen = 0
    for table, fn in ((model_roles.ROLES, model_roles.model_and_effort), (model_roles.LV_ROLES, model_roles.lv_model_and_effort), (model_roles.V3_ROLES, model_roles.v3_model_and_effort)):
        for role in table:
            model, effort = fn(role)
            if model == haiku:
                seen += 1
                assert RANK[effort] >= RANK["medium"], role
    assert seen >= 5


def test_floor_effort_unit():
    f = model_roles.floor_effort
    assert [f(HAIKU, e) for e in (None, "none", "minimal", "low", "medium", "high", "xhigh", "max")] == ["medium", "medium", "medium", "medium", "medium", "high", "xhigh", "max"]
    assert [f(SONNET, e) for e in (None, "low", "medium")] == [None, "low", "medium"]


# ------------------------------------------------------------------------------------------------- max_tokens: the thinking counts against it
def test_a_haiku_call_that_may_think_gets_room_for_the_thinking_and_one_that_cannot_does_not(fake):
    room = model_roles.HAIKU_THINKING_ROOM
    llm.complete("s", "u", max_tokens=300, model=HAIKU)                                   # may think (medium)
    llm.complete("s", "u", max_tokens=300, model=HAIKU, thinking="off")                   # cannot think: the answer budget stands
    llm.complete("s", "u", max_tokens=300, model=HAIKU, thinking={"type": "adaptive"})
    llm.complete("s", "u", max_tokens=300, model=SONNET)                                  # not Haiku: untouched
    llm.complete_tools("s", [{"role": "user", "content": "q"}], TOOLS, max_tokens=300, model=HAIKU)
    assert [b["max_tokens"] for b in fake.bodies] == [300 + room, 300, 300 + room, 300, 300 + room]
    assert room >= 2000


def test_the_small_haiku_limits_in_the_code_all_get_room(fake):
    """The limits of the small Haiku calls (clip rewrite 120, clip verify and catalogue pick 300, media_policy names 1500, ...): each carries the room on the wire unless thinking is off."""
    for mt in (120, 300, 700, 1000, 1200, 1500, 1800, 2500):
        llm.complete("s", "u", max_tokens=mt, model=llm.REVIEW_MODEL)
    assert all(b["max_tokens"] >= mt + model_roles.HAIKU_THINKING_ROOM for b, mt in zip(fake.bodies, (120, 300, 700, 1000, 1200, 1500, 1800, 2500)))


def test_the_intake_check_has_room_and_a_timeout_that_fits_its_lambda(fake):
    intake._ask_model("intake_check", "s", "u", max_tokens=700, timeout=intake.MODEL_TIMEOUT_S)
    assert fake.bodies[0]["max_tokens"] == 700 + model_roles.HAIKU_THINKING_ROOM
    assert 2 * intake.MODEL_TIMEOUT_S + intake.CONFIRM_TIMEOUT_S <= 20      # the video_brief Lambda is 20 s (request_intake.py): two attempts and the second opinion


# ------------------------------------------------------------------------------------------------- source scan
ROOT = os.path.join(os.path.dirname(__file__), "..")
LOW = {"low", "minimal", "none"}


def _sources():
    for base in ("lambdas", "scripts"):
        for d, _, files in os.walk(os.path.join(ROOT, base)):
            for f in files:
                if f.endswith(".py"):
                    yield os.path.join(d, f)


def test_no_call_passes_a_low_effort_together_with_a_haiku_model():
    bad = []
    for path in _sources():
        src = open(path, encoding="utf-8").read()
        if "effort" not in src:
            continue
        for node in ast.walk(ast.parse(src)):
            if not isinstance(node, ast.Call):
                continue
            if not any(k.arg == "effort" and isinstance(k.value, ast.Constant) and k.value.value in LOW for k in node.keywords):
                continue
            seg = (ast.get_source_segment(src, node) or "").lower()
            if "review_model" in seg or "haiku" in seg or "model=model," in seg and "primary_model" not in seg and "sonnet" not in seg and "model_roles.sonnet" not in seg and "haiku" in src.lower():
                bad.append(f"{os.path.relpath(path, ROOT)}:{node.lineno}")
    assert not bad, "effort low with a Haiku model: " + ", ".join(bad)


def test_the_documented_sonnet_low_site_is_still_sonnet():
    """clip_gate stays at low on PRIMARY_MODEL (Sonnet): the owner's directive is about Haiku only."""
    src = open(os.path.join(ROOT, "lambdas", "engine", "clip_gate.py"), encoding="utf-8").read()
    assert 'llm.PRIMARY_MODEL, effort="low"' in src
