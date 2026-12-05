"""R405 added the SCRIPT_EFFORT knob (env var on the plan step, or the CDK context `scriptEffort`); on 3 Dec 2026 the owner decided HIGH effort for the script model on QA
(the cost rise is about 6 percent of a whole video, under his 2x rule). It is set the persistent way: backend/stages.json, qa entry, "context": {"scriptEffort": "high"}, which
app.py lays over the CDK context on every `-c stage=qa` deploy (no flag to remember). Production does NOT get it (the lead decides prod with the owner's yes).
Deterministic: reads stages.json, the app.py wiring, and synthesizes the real main stack (no AWS call, no model call, USD 0, no resource added)."""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
STAGES = json.load(open(os.path.join(ROOT, "stages.json")))
APP = open(os.path.join(ROOT, "app.py")).read()


def test_qa_and_prod_both_have_high_script_effort_in_their_stage_context():
    assert STAGES["qa"]["context"] == {"scriptEffort": "high"}
    assert STAGES["prod"]["context"]["scriptEffort"] == "high"   # owner decision 5 Dec 2026: prod as QA
    from engine import llm
    assert STAGES["qa"]["context"]["scriptEffort"] in llm.SCRIPT_EFFORTS


def test_app_py_lays_the_stage_context_over_the_cdk_context_unless_a_flag_wins():
    assert '_stage_cfg.get("context")' in APP and "if app.node.try_get_context(_k) is None:" in APP and "app.node.set_context(_k, _v)" in APP


def _env_values(template, key):
    out = []
    for res in template["Resources"].values():
        if res["Type"] == "AWS::Lambda::Function":
            variables = (res["Properties"].get("Environment") or {}).get("Variables") or {}
            if key in variables:
                out.append(variables[key])
    return out


@pytest.fixture(scope="module")
def synth():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    def build(context, outdir):
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            from backend_stack import BackendStack
            os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
            app = cdk.App(context=context, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), outdir))
            stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                                 env=cdk.Environment(account="123456789012", region="eu-west-1"))
            return Template.from_stack(stack).to_json()
        finally:
            os.chdir(cwd)
    return build


def test_the_qa_stack_built_with_the_stage_context_sets_high_effort_on_the_plan_step_functions(synth):
    ctx = {"stage": "qa", "engine": "v2", **STAGES["qa"]["context"]}   # exactly what app.py puts in the context for `-c stage=qa`
    t = synth(ctx, "vmk-script-effort-qa")
    values = _env_values(t, "SCRIPT_EFFORT")
    assert values and set(values) == {"high"}


def test_without_the_context_the_stack_sets_no_script_effort_so_the_code_default_medium_applies(synth):
    t = synth({"stage": "qa", "engine": "v2"}, "vmk-script-effort-none")
    assert _env_values(t, "SCRIPT_EFFORT") == []
