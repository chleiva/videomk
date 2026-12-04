"""R523 on the infrastructure (real synth, USD 0, no AWS): the guardrail (Standard tier through the EU cross-Region guardrail profile) and its version in the main
stack, the environment and the ONE right (bedrock:ApplyGuardrail on the guardrail and the profile in the four EU Regions) for the functions that screen, the resource
count, and the vidup / lv stacks that read the guardrail from the deployed launcher. Run with the repo .venv."""
import json
import os

import pytest

from tests.test_plans_cdk import env, of, statements, synth  # noqa: F401  (synth is a fixture)

FLAGS = dict(deckToVideo="1", imageCatalog="1", socialGoogle="1", socialApple="1", intakeEnabled="1")
EU = ("eu-central-1", "eu-west-1", "eu-west-3", "eu-north-1")


def test_the_guardrail_is_standard_tier_through_the_eu_profile(synth):  # noqa: F811
    t = synth(**FLAGS)
    (g,) = of(t, "AWS::Bedrock::Guardrail").values()
    p = g["Properties"]
    assert p["Name"] == "videomk-qa-requests"
    assert p["CrossRegionConfig"]["GuardrailProfileArn"] == "arn:aws:bedrock:eu-west-1:123456789012:guardrail-profile/eu.guardrail.v1:0"
    assert p["ContentPolicyConfig"]["ContentFiltersTierConfig"] == {"TierName": "STANDARD"} and p["TopicPolicyConfig"]["TopicsTierConfig"] == {"TierName": "STANDARD"}
    strengths = {f["Type"]: (f["InputStrength"], f["OutputStrength"]) for f in p["ContentPolicyConfig"]["FiltersConfig"]}
    assert strengths == {"SEXUAL": ("HIGH", "HIGH"), "VIOLENCE": ("MEDIUM", "MEDIUM"), "MISCONDUCT": ("MEDIUM", "MEDIUM"), "HATE": ("MEDIUM", "MEDIUM"), "INSULTS": ("LOW", "LOW"),
                         "PROMPT_ATTACK": ("HIGH", "NONE")}
    assert sorted(x["Name"] for x in p["TopicPolicyConfig"]["TopicsConfig"]) == ["Human-trafficking", "Sexual-content-involving-minors", "Terrorism-and-violent-extremism-support"]
    assert all(x["Type"] == "DENY" and len(x["Definition"]) <= 200 and "Examples" not in x for x in p["TopicPolicyConfig"]["TopicsConfig"])
    (v,) = of(t, "AWS::Bedrock::GuardrailVersion").values()
    assert v["Properties"]["Description"].startswith("policy ")


def test_the_screening_functions_get_the_ids_and_one_managed_policy(synth):  # noqa: F811
    t = synth(**FLAGS)
    (mp,) = of(t, "AWS::IAM::ManagedPolicy").values() if len(of(t, "AWS::IAM::ManagedPolicy")) == 1 else [v for v in of(t, "AWS::IAM::ManagedPolicy").values() if "ApplyGuardrail" in json.dumps(v)]
    (st,) = mp["Properties"]["PolicyDocument"]["Statement"]
    assert st["Action"] == "bedrock:ApplyGuardrail"
    res = json.dumps(st["Resource"])
    assert "GuardrailArn" in res and all(f"arn:aws:bedrock:{r}:123456789012:guardrail-profile/eu.guardrail.v1:0" in res for r in EU)
    roles = json.dumps(mp["Properties"]["Roles"])
    for name in ("video_brief", "VideoGenerationSFLauncher", "v2_plan"):
        fname = next(v["Properties"]["FunctionName"] for v in of(t, "AWS::Lambda::Function").values() if str(v["Properties"].get("FunctionName", "")).endswith(name))
        e = env(t, fname)
        assert "GUARDRAIL_ID" in e and "GUARDRAIL_VERSION" in e
        role = next(v for v in of(t, "AWS::Lambda::Function").values() if v["Properties"].get("FunctionName") == fname)["Properties"]["Role"]["Fn::GetAtt"][0]
        assert role in roles, name
        assert not [s for s in statements(t, fname) if "bedrock:ApplyGuardrail" in s["actions"]]   # nothing inline: the launcher's inline policy is at its size limit
    assert not [k for k in t["Resources"] if "OverflowPolicy" in k]


def test_resource_delta_is_three_and_the_main_stack_stays_under_490(synth):  # noqa: F811
    on, off = synth(**FLAGS), synth(guardrailOff="1", **FLAGS)
    assert len(on["Resources"]) - len(off["Resources"]) == 3, (len(on["Resources"]), len(off["Resources"]))   # the guardrail, its version, the managed policy
    assert sorted(v["Type"] for k, v in on["Resources"].items() if k not in off["Resources"]) == ["AWS::Bedrock::Guardrail", "AWS::Bedrock::GuardrailVersion", "AWS::IAM::ManagedPolicy"]
    assert len(on["Resources"]) <= 490, len(on["Resources"])
    assert not of(off, "AWS::Bedrock::Guardrail") and "GUARDRAIL_ID" not in json.dumps(off)
    print(f"main stack resources: {len(off['Resources'])} -> {len(on['Resources'])}")


def test_vidup_and_lv_read_the_guardrail_from_the_launcher():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    cwd = os.getcwd()
    os.chdir(root)
    try:
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        from lv_stack import LongVideoStack
        from vidup_stack import VideoUploadStack
        g = {"guardrail_id": "abc123def456", "guardrail_version": "3"}
        vmain = {"usage_table": "Usage", "flags_table": "Flags", "entitlements_table": "Ent", "safety_table": "Safety", "plans_param": "/videomk/qa/plans", "customer_pool_id": "eu-west-1_abc", "client_ids": ["c1"]}
        lmain = {"flags_table": "Flags", "customer_pool_id": "eu-west-1_abc", "client_ids": ["c1", "c2"], "plans_param": "/videomk/qa/plans"}
        envr = cdk.Environment(account="123456789012", region="eu-west-1")
        out = {}
        for key, cls, main, sid in (("vidup", VideoUploadStack, vmain, "videomk-qa-vidup"), ("lv", LongVideoStack, lmain, "videomk-qa-lv")):
            for with_g in (False, True):
                app = cdk.App(outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-r523-{key}-{with_g}"))
                out[(key, with_g)] = Template.from_stack(cls(app, sid, stage="qa", main={**main, **(g if with_g else {})}, web_origins=["https://app.videomk.com"], env=envr)).to_json()
    finally:
        os.chdir(cwd)
    for key in ("vidup", "lv"):
        assert len(out[(key, True)]["Resources"]) == len(out[(key, False)]["Resources"])   # no new resource: env and one statement
        assert "bedrock:ApplyGuardrail" not in json.dumps(out[(key, False)])
        blob = json.dumps(out[(key, True)])
        assert blob.count("bedrock:ApplyGuardrail") == 1 and "arn:aws:bedrock:eu-west-1:123456789012:guardrail/abc123def456" in blob and "eu.guardrail.v1:0" in blob
    lv_fns = [v for v in of(out[("lv", True)], "AWS::Lambda::Function").values() if "GUARDRAIL_ID" in json.dumps(v)]
    assert len(lv_fns) == 1 and lv_fns[0]["Properties"]["Environment"]["Variables"]["PLANS_CONFIG_PARAM"] == "/videomk/qa/plans"
