"""R192 first slice on the infrastructure (docs/CREATE_FIRE_AND_FORGET_DESIGN.md section 2.4, "no new route and no new main-stack function"): the generate workflow gains states only. The
launcher function serves the prepare steps and is imported BY NAME, so the stack gains no function, role, log group or policy of its own. The whole main stack cannot be synthesized on a machine without
the s3vectors module (the same limit as the other main-stack CDK tests), so this synthesizes the EngineV2 construct alone and checks the main stack's wiring in its source."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


def synth(prepare_name):
    import aws_cdk as cdk
    from aws_cdk import Duration, aws_dynamodb as ddb, aws_lambda as _lambda
    from aws_cdk.assertions import Template
    from engine_v2 import EngineV2

    app = cdk.App()
    stack = cdk.Stack(app, "t", env=cdk.Environment(account="123456789012", region="eu-west-1"))
    videos = ddb.Table(stack, "Videos", partition_key=ddb.Attribute(name="video_id", type=ddb.AttributeType.STRING))
    usage = ddb.Table(stack, "Usage", partition_key=ddb.Attribute(name="user_id", type=ddb.AttributeType.STRING))

    def make_fn(cid, name, handler, *, timeout, memory=256, env=None, layers=None, ephemeral_mb=None):
        return _lambda.Function(stack, cid, function_name=name, runtime=_lambda.Runtime.PYTHON_3_12, handler=handler, code=_lambda.Code.from_inline("x"), timeout=timeout, memory_size=memory)

    layer = _lambda.LayerVersion.from_layer_version_arn(stack, "L", "arn:aws:lambda:eu-west-1:123456789012:layer:l:1")
    failed, rejected = make_fn("F", "mf", "x.y", timeout=Duration.seconds(10)), make_fn("R", "mr", "x.y", timeout=Duration.seconds(10))
    EngineV2(stack, "E", make_fn=make_fn, engine_layer=layer, videos_table=videos, assets_bucket="assets", mark_failed_fn=failed, mark_rejected_fn=rejected, usage_table=usage, env={},
             account="123456789012", region="eu-west-1", recovery=True, prepare_media_fn_name=prepare_name)
    return Template.from_stack(stack).to_json()


@pytest.fixture(scope="module")
def t():
    return {"off": synth(""), "on": synth("VideoGenerationSFLauncher")}


def machine(tpl):
    (m,) = [v for v in tpl["Resources"].values() if v["Type"] == "AWS::StepFunctions::StateMachine" and v["Properties"]["StateMachineName"] == "generate_video_workflow_v2"]
    return json.dumps(m["Properties"]["DefinitionString"])


def states(tpl):
    text = machine(tpl)
    # the definition is a Fn::Join of strings and refs: rebuild the JSON with placeholders for refs
    parts = json.loads(json.dumps(tpl["Resources"]))
    (m,) = [v for v in parts.values() if v["Type"] == "AWS::StepFunctions::StateMachine" and v["Properties"]["StateMachineName"] == "generate_video_workflow_v2"]
    joined = "".join(p if isinstance(p, str) else "ARN" for p in m["Properties"]["DefinitionString"]["Fn::Join"][1])
    return json.loads(joined)


def test_the_steps_add_no_resource_to_the_stack(t):
    assert len(t["on"]["Resources"]) == len(t["off"]["Resources"])                         # states and one policy statement: nothing else (the main stack is at 491 of 500)
    kinds = lambda x: sorted(v["Type"] for v in x["Resources"].values())   # noqa: E731
    assert kinds(t["on"]) == kinds(t["off"])
    assert not [v for v in t["on"]["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("FunctionName") == "VideoGenerationSFLauncher"]   # imported by name, not created


def test_without_the_name_the_workflow_is_exactly_what_it_was(t):
    assert "Prepare" not in machine(t["off"]) and states(t["off"])["StartAt"] == "V2Resume?"
    assert states(t["off"])["States"]["V2Resume?"]["Default"] == "V2Plan"


def test_the_workflow_prepares_first_and_waits_in_a_bounded_loop(t):
    sm = states(t["on"])
    st = sm["States"]
    assert sm["StartAt"] == "V2Resume?"
    assert st["V2Resume?"]["Default"] == "V2Graced?" and st["V2Graced?"]["Default"] == "V2NeedsPrepare?" and st["V2Resume?"]["Choices"][0]["Next"] == "V2ResumeStart"          # a resumed video has its plan: it never prepares again (R264: nor waits in a grace window; a start without `grace_s` goes straight on)
    needs = st["V2NeedsPrepare?"]
    assert needs["Choices"][0]["Variable"] == "$.prepare_media[0]" and needs["Choices"][0]["IsPresent"] is True and needs["Choices"][0]["Next"] == "V2PrepareStart" and needs["Default"] == "V2Plan"
    assert st["V2PrepareStart"]["Next"] == "V2PrepareCheck" and st["V2PrepareCheck"]["Next"] == "V2PrepareDone?"
    done = st["V2PrepareDone?"]
    assert done["Choices"][0]["Variable"] == "$.prepare_done" and done["Choices"][0]["BooleanEquals"] is True and done["Choices"][0]["Next"] == "V2Plan" and done["Default"] == "V2PrepareWait"
    assert st["V2PrepareWait"] == {"Type": "Wait", "Seconds": 10, "Next": "V2PrepareCheck"}
    for name, step in (("V2PrepareStart", "start"), ("V2PrepareCheck", "check")):
        task = st[name]
        assert task["Parameters"] == {"prepare_media_step": step, "state.$": "$"} and task["ResultPath"] == "$" and task["Type"] == "Task"
        assert task["Catch"][0]["Next"] == "V2MarkFailed" and task["Catch"][0]["ResultPath"] == "$.error"                         # a step that fails: MarkFailed refunds
        assert "States.TaskFailed" not in json.dumps(task["Retry"])                                                               # "nothing usable" is not retried


def test_the_state_machine_may_invoke_the_launcher_by_name_and_only_that(t):
    text = json.dumps(t["on"]["Resources"])
    assert "function:VideoGenerationSFLauncher" in text
    assert "function:VideoGenerationSFLauncher" not in json.dumps(t["off"]["Resources"])


SRC = open(os.path.join(ROOT, "backend_stack.py")).read()


def test_the_main_stack_wiring_is_variables_and_one_statement_only_where_video_upload_is_on():
    assert 'prepare_media_fn_name=stage_names.launcher(stage) if str(self.node.try_get_context("videoUpload")' in SRC   # R265: the launcher's name carries the stage
    block = SRC[SRC.index("R192 (docs/CREATE_FIRE_AND_FORGET_DESIGN.md)"):]
    block = block[: block.index("if self.node.try_get_context(\"vidupApiUrl\")")]
    assert "if v2 is not None:" not in block and 'add_environment("ANALYSE_FUNCTION", analyse_name)' in block and 'add_environment("PREPARE_MEDIA_STEP", "1")' in block
    assert 'actions=["lambda:InvokeFunction"], resources=[f"arn:aws:lambda:{self.region}:{self.account}:function:{analyse_name}"]' in block
    assert 'analyse_name = f"videomk-{stage}-vidup-analyse"' in block                                                              # the fixed name of the analysis function (vidup_stack.py `{name}-analyse`)
    assert len(re.findall(r"PREPARE_MEDIA_STEP", SRC)) == 3                                                                         # the launcher and the capabilities function, and (R346) the name handed to the request check's in-process quote (no right with it)
