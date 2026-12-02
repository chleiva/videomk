"""R399: the runtime template catalog (common/templates.py) in the CDK stack: TEMPLATES_CATALOG_BUCKET and a read of templates/* on the capabilities, launcher (quote + Create) and request-check functions.
Adds NO resource to the main stack (it is near 500). The `tpl:<day>` statistics row is the launcher's, which already has the usage table read-write."""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
FUNCS = {"capabilities": "CapabilitiesFunction", "launcher": "VideoGenerationSFLauncher", "brief": "VideoBriefFn"}


@pytest.fixture(scope="module")
def templates():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        from backend_stack import BackendStack
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        out = {}
        for name, ctx in (("off", {"intakeEnabled": "1"}), ("on", {"intakeEnabled": "1", "imageCatalog": "1"})):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-tpliam-{name}"))
            stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                                 env=cdk.Environment(account="123456789012", region="eu-west-1"))
            out[name] = Template.from_stack(stack).to_json()
        yield out
    finally:
        os.chdir(cwd)


def _fn(t, prefix):
    (key, fn), = [(k, v) for k, v in t["Resources"].items() if v["Type"] == "AWS::Lambda::Function" and k.startswith(prefix) and "ServiceRole" not in k and "Custom" not in k and len(k) == len(prefix) + 8]
    return fn


def _statements(t, fn):
    role = fn["Properties"]["Role"]["Fn::GetAtt"][0]
    out = []
    for v in t["Resources"].values():
        if v["Type"] == "AWS::IAM::Policy" and {"Ref": role} in v["Properties"]["Roles"]:
            out += v["Properties"]["PolicyDocument"]["Statement"]
    return out


def _templates_reads(stmts):
    return [s for s in stmts if "s3:GetObject" in (s["Action"] if isinstance(s["Action"], list) else [s["Action"]]) and "templates/*" in json.dumps(s["Resource"])]


@pytest.mark.parametrize("who", sorted(FUNCS))
def test_catalog_on_gives_the_bucket_name_and_a_templates_only_read(templates, who):
    t = templates["on"]
    fn = _fn(t, FUNCS[who])
    assert "TEMPLATES_CATALOG_BUCKET" in fn["Properties"]["Environment"]["Variables"]
    reads = _templates_reads(_statements(t, fn))
    assert len(reads) == 1
    assert reads[0]["Action"] == "s3:GetObject" and "CatalogBucket" in json.dumps(reads[0]["Resource"])
    assert json.dumps(reads[0]["Resource"]).count("/*") == 1   # templates/* only: never the whole bucket, no listing, no write


@pytest.mark.parametrize("who", sorted(FUNCS))
def test_catalog_off_adds_nothing(templates, who):
    t = templates["off"]
    fn = _fn(t, FUNCS[who])
    assert "TEMPLATES_CATALOG_BUCKET" not in fn["Properties"]["Environment"]["Variables"]
    assert not _templates_reads(_statements(t, fn))
    assert "templates/*" not in json.dumps(t)


def test_no_preview_base_and_no_new_statistics_grant(templates):
    t = templates["on"]
    assert "TEMPLATES_PREVIEW_BASE" not in json.dumps(t)   # previews have no public path yet
    stmts = _statements(t, _fn(t, FUNCS["launcher"]))
    assert any(s["Action"] != "s3:GetObject" and "dynamodb:PutItem" in json.dumps(s["Action"]) and "LeadingKeys" not in json.dumps(s) and "UsageTable" in json.dumps(s["Resource"]) for s in stmts)   # the launcher writes `tpl:<day>` with its existing usage-table grant


def test_the_launcher_statement_does_not_overflow_its_policy_into_a_new_resource(templates):
    assert not [k for k in templates["on"]["Resources"] if "OverflowPolicy" in k]
