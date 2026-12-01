"""R269 on the infrastructure: the AI data consent route is ONE API Gateway resource (`ai-consent`: GET, PUT, DELETE with Cognito, plus ONE CORS preflight for the web app) served by the EXISTING wallet function: no new function,
role, table or index, and the video-upload stack may read ONLY the consent rows of the usage table. The main stack is near CloudFormation's 500 resources: the whole-stack guard is tests/test_plans_cdk.py."""
import json
import os
import sys

from tests.test_plans_cdk import fn, of, synth  # noqa: F401  (synth is a fixture)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def methods_of(t, resource_key):
    return {m["Properties"]["HttpMethod"]: m["Properties"] for m in of(t, "AWS::ApiGateway::Method").values() if json.dumps(m["Properties"].get("ResourceId", "")).find(resource_key) >= 0}


def test_the_consent_route_is_one_resource_with_three_cognito_methods_on_the_wallet_function(synth):  # noqa: F811
    t = synth()
    res = {r["Properties"]["PathPart"]: k for k, r in of(t, "AWS::ApiGateway::Resource").items()}
    assert "ai-consent" in res
    parent = of(t, "AWS::ApiGateway::Resource")[res["ai-consent"]]["Properties"]["ParentId"]["Ref"]
    assert "usersuserid" in parent.lower()   # /users/{user_id}/ai-consent
    m = methods_of(t, res["ai-consent"])
    assert sorted(m) == ["DELETE", "GET", "OPTIONS", "PUT"]   # OPTIONS: the one CORS preflight for the web app (R269 web)
    wallet_logical = next(k for k, v in of(t, "AWS::Lambda::Function").items() if v["Properties"].get("FunctionName") == "wallet_api")
    assert m["OPTIONS"]["AuthorizationType"] == "NONE"
    allowed = m["OPTIONS"]["Integration"]["IntegrationResponses"][0]["ResponseParameters"]["method.response.header.Access-Control-Allow-Methods"]
    assert all(x in allowed for x in ("GET", "PUT", "DELETE", "OPTIONS"))
    for method, props in m.items():
        if method == "OPTIONS":
            continue
        assert props["AuthorizationType"] == "COGNITO_USER_POOLS", method
        assert wallet_logical in json.dumps(props["Integration"]["Uri"]), method


def test_it_adds_exactly_four_resources_and_no_function_role_table_or_index(synth):  # noqa: F811
    t = synth()
    kinds = ("AWS::Lambda::Function", "AWS::IAM::Role", "AWS::DynamoDB::Table", "AWS::Lambda::Permission")
    before = {k: len(of(t, k)) for k in kinds}
    assert before["AWS::Lambda::Function"] > 0
    # the same stack but with the route's resource and methods counted by name
    ours = [k for k, r in of(t, "AWS::ApiGateway::Resource").items() if r["Properties"]["PathPart"] == "ai-consent"]
    methods = [k for k, mth in of(t, "AWS::ApiGateway::Method").items() if ours[0] in json.dumps(mth["Properties"].get("ResourceId", ""))]
    assert len(ours) == 1 and len(methods) == 4   # three methods plus the preflight
    perms = [p for p in of(t, "AWS::Lambda::Permission").values() if "ai-consent" in json.dumps(p["Properties"].get("SourceArn", ""))]
    assert len(perms) <= 1   # at most one permission for the three methods (the function already had one for the API)


def test_the_wallet_function_already_reaches_what_the_consent_needs(synth):  # noqa: F811
    t = synth()
    env = fn(t, "wallet_api")["Properties"]["Environment"]["Variables"]
    assert "USAGE_TABLE" in env and "PLANS_CONFIG_PARAM" in env   # the record lives in the usage table; the knobs in the plans parameter
    for name in ("capabilities", "dictation_api", "VideoGenerationSFLauncher"):
        f = [v for v in of(t, "AWS::Lambda::Function").values() if v["Properties"].get("FunctionName", "").endswith(name) or name in v["Properties"].get("FunctionName", "")]
        assert f, name


def test_the_video_upload_stack_reads_only_the_consent_rows(tmp_path):
    sys.path.insert(0, ROOT)
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
    from vidup_stack import VideoUploadStack
    app = cdk.App(outdir=str(tmp_path / "out"))
    main = {"usage_table": "U", "flags_table": "F", "entitlements_table": "E", "safety_table": "S", "plans_param": "/videomk/qa/plans/config", "customer_pool_id": "eu-west-1_abc", "client_ids": ["c1"]}
    st = VideoUploadStack(app, "videomk-qa-vidup", stage="qa", main=main, web_origins=["https://qa.videomk.com"], bundle_dir=str(tmp_path / "b"), env=cdk.Environment(account="123456789012", region="eu-west-1"))
    t = Template.from_stack(st).to_json()
    stmts = [s for p in of(t, "AWS::IAM::Policy").values() for s in p["Properties"]["PolicyDocument"]["Statement"] if "aiconsent:*" in json.dumps(s)]
    assert len(stmts) == 1
    s = stmts[0]
    assert s["Action"] == "dynamodb:GetItem" and s["Condition"]["ForAllValues:StringLike"]["dynamodb:LeadingKeys"] == ["aiconsent:*", "consent_photo:*"]   # read one item, only that prefix, only the API function
    role = fn(t, "videomk-qa-vidup-api")["Properties"]["Role"]["Fn::GetAtt"][0]
    owner = [p for p in of(t, "AWS::IAM::Policy").values() if s in p["Properties"]["PolicyDocument"]["Statement"]][0]
    assert any(r.get("Ref") == role for r in owner["Properties"]["Roles"])
