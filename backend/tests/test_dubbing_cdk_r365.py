"""R365: the audio step makes the second voice (Polly, only) and can ask the launcher to return its line: one IAM statement and one environment variable on an existing function, no new resource,
no change of memory or time limit (the prod stack is near the 500-resource limit)."""
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


@pytest.fixture(scope="module")
def template():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        from backend_stack import BackendStack
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        app = cdk.App(context={"stage": "qa", "engine": "v2"}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-r365-dub"))
        stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                             env=cdk.Environment(account="123456789012", region="eu-west-1"))
        yield Template.from_stack(stack).to_json()
    finally:
        os.chdir(cwd)


def _fn(t, name):
    return next(v for v in t["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("FunctionName") == name)


def _statements(t, name):
    role = _fn(t, name)["Properties"]["Role"]["Fn::GetAtt"][0]
    return [s for v in t["Resources"].values() if v["Type"] == "AWS::IAM::Policy" and {"Ref": role} in v["Properties"].get("Roles", []) for s in v["Properties"]["PolicyDocument"]["Statement"]]


def test_the_audio_step_may_ask_polly_for_speech_and_nothing_else_about_speech(template):
    st = _statements(template, "v2_audio")
    polly = [s for s in st if "polly:SynthesizeSpeech" in (s["Action"] if isinstance(s["Action"], list) else [s["Action"]])]
    assert len(polly) == 1 and polly[0]["Effect"] == "Allow"
    assert not any("bedrock" in a for s in st for a in (s["Action"] if isinstance(s["Action"], list) else [s["Action"]]))   # the translation is the plan step's call: the audio step has no model right
    assert _fn(template, "v2_audio")["Properties"]["MemorySize"] == 10240 and _fn(template, "v2_audio")["Properties"]["Timeout"] == 300   # unchanged


def test_the_audio_step_can_invoke_the_launcher_for_the_dub_refund_only(template):
    env = _fn(template, "v2_audio")["Properties"].get("Environment", {}).get("Variables", {})
    assert "EDIT_PRICING_FN" in env
    inv = [s for s in _statements(template, "v2_audio") if "lambda:InvokeFunction" in (s["Action"] if isinstance(s["Action"], list) else [s["Action"]])]
    assert len(inv) == 1 and len(inv[0]["Resource"] if isinstance(inv[0]["Resource"], list) else [inv[0]["Resource"]]) == 1
