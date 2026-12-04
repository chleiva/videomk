"""R210: the legacy engine v1 is gone (docs/ENGINE_V1_DECOMMISSION_2026-11-29.md).

No model, no AWS call: it synthesizes the QA stack locally and checks that nothing of v1 is left, that `-c engine=v2` is still accepted as a no-op, that any other value is refused,
that the `generate_video` package holds only what the v2 workflow uses, and that EVERY handler the stack points at can be imported (so nothing v2 depends on was removed with v1).
"""
import importlib
import json
import os
import sys

import pytest

aws_cdk = pytest.importorskip("aws_cdk")
from aws_cdk import assertions  # noqa: E402

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
V1_FUNCTIONS = {"intent_plot_handler", "assets_plan_handler", "asset_scene_handler", "assets_collect_handler", "storyboard_render_handler"}
V1_LOGICAL = ("IntentPlotFunction", "AssetsPlanFunction", "AssetSceneFunction", "AssetsCollectFunction", "StoryboardRenderFunction", "VideoDepsLayer", "GenerateVideoWorkflowRole", "GenerateVideoWorkflowE")


def _synth(**ctx):
    sys.path.insert(0, BACKEND)
    cwd = os.getcwd()
    os.chdir(BACKEND)   # Code.from_asset("lambdas") is relative to backend/
    os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")   # like every other CDK test: a clean checkout has no built engine layer (backend/layers/engine_deps/python is not in git) and this test reads the template only
    try:
        from backend_stack import BackendStack
        app = aws_cdk.App(context={"stage": "qa", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-r210-{len(ctx)}-{ctx.get('engine', 'none')}"))
        stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None}, env=aws_cdk.Environment(account="123456789012", region="eu-west-1"))
        return assertions.Template.from_stack(stack).to_json()
    finally:
        os.chdir(cwd)


# the QA flags of the deploy script (minus what needs Docker or the other stacks' outputs): the same optional parts as the real QA stack
QA_LIKE = {"engine": "v2", "readyAspects": "16:9,9:16,1:1,4:5", "betaAspects": "9:16,1:1,4:5", "intakeEnabled": "1", "readyResolutions": "720p,1080p,2160p", "imageCatalog": "1", "socialGoogle": "1",
           "socialApple": "1", "clipsOnDemand": "1", "planner": "v3", "videoUpload": "1", "vidupApiUrl": "https://example.invalid"}


@pytest.fixture(scope="module")
def default_tpl():
    return _synth(**QA_LIKE)


def test_no_v1_resource_is_left(default_tpl):
    res = default_tpl["Resources"]
    assert not [k for k in res if k.startswith(V1_LOGICAL)], [k for k in res if k.startswith(V1_LOGICAL)]
    assert not [v for v in res.values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("FunctionName") in V1_FUNCTIONS]
    machines = {v["Properties"]["StateMachineName"] for v in res.values() if v["Type"] == "AWS::StepFunctions::StateMachine"}
    assert machines == {"generate_video_workflow_v2", "edit_video_workflow_v2"}, machines   # `generate_video_workflow` (v1) is not among them
    assert len(res) <= 500 - 20, len(res)   # the exact count before and after is in the decommission doc; the limit is 500 per stack


def test_the_launcher_starts_the_v2_machine_and_the_guard_watches_it(default_tpl):
    text = json.dumps(default_tpl)
    assert "generate_video_workflow_v2" in text and "stateMachine:generate_video_workflow\"" not in text


def test_engine_v2_flag_is_a_harmless_no_op():
    explicit = _synth(engine="v2")
    assert {k: v["Type"] for k, v in explicit["Resources"].items()} == {k: v["Type"] for k, v in _synth()["Resources"].items()}


def test_any_other_engine_value_is_refused():
    with pytest.raises(ValueError, match="engine must be v2"):
        _synth(engine="v1")


def test_generate_video_keeps_only_what_v2_uses():
    pkg = os.path.join(BACKEND, "lambdas", "generate_video")
    found = sorted(os.path.relpath(os.path.join(d, f), pkg) for d, _, fs in os.walk(pkg) for f in fs if f.endswith(".py") and "__pycache__" not in d)
    assert found == sorted(["__init__.py", "auth.py", "db.py", os.path.join("handlers", "__init__.py"), os.path.join("handlers", "mark_failed_handler.py"), os.path.join("handlers", "mark_rejected_handler.py")]), found


def test_every_handler_of_the_stack_imports(default_tpl):
    lambdas = os.path.join(BACKEND, "lambdas")
    sys.path.insert(0, lambdas)
    checked, skipped = 0, []
    for lid, r in default_tpl["Resources"].items():
        if r["Type"] != "AWS::Lambda::Function":
            continue
        handler = r["Properties"].get("Handler")
        if not handler:   # a container image function
            skipped.append(lid)
            continue
        module, _, attr = handler.rpartition(".")
        path = os.path.join(lambdas, *module.split("."))
        if not (os.path.exists(path + ".py") or os.path.isdir(path)):   # code that is not from lambdas/ (inline code, another asset)
            skipped.append(lid)
            continue
        mod = importlib.import_module(module)
        assert callable(getattr(mod, attr, None)), f"{handler}: {attr} is missing"
        checked += 1
    assert checked >= 35, (checked, skipped)


# ---------------------------------------------------------------------------------------------- planner v2 (R210, second step): nothing of it is left
def test_planner_v2_is_gone_from_the_code():
    for rel in ("engine/director.py", "engine/research_memo.py", "common/planner_version.py"):
        assert not os.path.exists(os.path.join(BACKEND, "lambdas", rel)), rel
    sys.path.insert(0, os.path.join(BACKEND, "lambdas"))
    from engine import plan, staged
    for name in ("generate_plan", "system_prompt", "photos_prompt", "clips_prompt", "frame_prompt", "build_user_prompt", "scene_docs", "SYSTEM_PROMPT", "ask_with_effort"):
        assert not hasattr(plan, name), name
    assert {n for n in dir(staged) if not n.startswith("_") and callable(getattr(staged, n)) and getattr(getattr(staged, n), "__module__", "") == "engine.staged"} == {"is_staged", "section_count", "parse_outline"}
    from engine.v3 import director
    assert callable(director.direct) and not hasattr(director, "FALLBACK") and director.PLANNER == "v3"


def test_no_module_reads_a_planner_switch_or_writes_the_fallback_record():
    root = os.path.join(BACKEND, "lambdas")
    offenders = []
    for base, _, files in os.walk(root):
        if "__pycache__" in base or os.sep + "assets" in base:
            continue
        for f in files:
            if not f.endswith(".py"):
                continue
            text = open(os.path.join(base, f), encoding="utf-8").read()
            for needle in ("planner_version", "PLANNER_DEFAULT", "v2_director", "research_memo", "\"v3_fallback\"", "'v3_fallback'"):
                if needle in text:
                    offenders.append((os.path.relpath(os.path.join(base, f), root), needle))
    assert offenders == [], offenders
