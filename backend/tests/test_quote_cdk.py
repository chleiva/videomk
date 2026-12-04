"""R248 on the infrastructure: POST /users/{user_id}/videos/quote is one new API Gateway resource served by the EXISTING launcher function (no new function, role or table), with the Cognito authorizer, the
Create body's model and validator, CORS preflight, and the launcher allowed to read the key that signs the price token. The whole main stack cannot be synthesized on a machine without the s3vectors module
(the same limit as the other main-stack CDK tests: tests/test_prepare_media_cdk.py), so this checks the stack's wiring in its source, and the pieces that need no stack for real."""
import os
import re

SRC = open(os.path.join(os.path.dirname(__file__), "..", "backend_stack.py")).read()
LAUNCHER = open(os.path.join(os.path.dirname(__file__), "..", "lambdas", "sf_launcher.py")).read()


def test_the_quote_is_a_static_resource_under_videos_served_by_the_launcher_with_cognito_and_the_create_model():
    assert 'quote_res = videos.add_resource("quote")' in SRC
    assert SRC.index('quote_res = videos.add_resource("quote")') < SRC.index('video_item = videos.add_resource("{video_id}")')   # next to generate, a static path beats {video_id}
    # 047c454f (4 Dec 2026, prod main stack 496 -> 427 resources): every route is built with api_integration.lambda_integration, which is the same proxy integration with ONE invoke
    # permission per function for the whole API instead of one or two per route. The settings are pinned in that helper; the permission itself is checked on the synthesized stack below.
    helper = open(os.path.join(os.path.dirname(__file__), "..", "api_integration.py")).read()
    assert "return apigw.LambdaIntegration(fn, proxy=True, allow_test_invoke=False, scope_permission_to_method=False)" in helper and "apigw.LambdaIntegration(launcher_fn" not in SRC
    m = re.search(r'quote_res\.add_method\("POST", lambda_integration\(launcher_fn\), request_validator=validator, request_models=\{"application/json": generate_model\}, \*\*cognito_auth\)', SRC)
    assert m and SRC.index("cognito_auth = dict(") < m.start() and SRC.index("generate_model = api.add_model(") < m.start() and SRC.index("validator = api.add_request_validator(") < m.start()
    assert '(quote_res, ["POST", "OPTIONS"])' in SRC   # CORS preflight with the other routes
    assert SRC.count("lambda_integration(launcher_fn)") >= 6 and "quote_fn" not in SRC and "Function(self, \"Quote" not in SRC   # no function of its own


def test_the_create_model_lets_the_price_token_through_and_bounds_it():
    assert re.search(r'"price_token": apigw\.JsonSchema\(type=apigw\.JsonSchemaType\.STRING, max_length=600\)', SRC)


def test_no_statement_is_added_to_the_launcher_role_for_the_key_plans_already_grants_it():
    assert "deletion.key_secret.grant_read(launcher_fn)" not in SRC     # one more statement overflows the launcher role's policy into a new resource (tests/test_video_upload_cdk.py counts them)
    assert 'read_key = iam.PolicyStatement(actions=["secretsmanager:GetSecretValue"], resources=[deletion.key_secret.secret_arn])' in open(os.path.join(os.path.dirname(__file__), "..", "plans_feature.py")).read()


def test_the_launcher_routes_the_path_before_the_maintenance_check_so_a_quote_works_while_videos_are_paused():
    i = LAUNCHER.index('resource.endswith("/videos/quote")')
    assert i < LAUNCHER.index("ops_switches.maintenance(event)") and "return quote_api.handler(event, context)" in LAUNCHER[i:i + 400]


# ---------------------------------------------------------------------------------------------- the real main stack (it synthesizes on this machine: aws_s3vectors is installed)
import json
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


@pytest.fixture(scope="module")
def tpl():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        from backend_stack import BackendStack
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        app = cdk.App(context={"stage": "qa", "engine": "v2"}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-quote-cdk"))
        stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                             env=cdk.Environment(account="123456789012", region="eu-west-1"))
        yield Template.from_stack(stack).to_json()
    finally:
        os.chdir(cwd)


def of(t, kind):
    return {k: v for k, v in t["Resources"].items() if v["Type"] == kind}


def test_the_synthesized_stack_has_the_quote_route_with_cognito_the_launcher_and_the_validator(tpl):
    res = {k: v for k, v in of(tpl, "AWS::ApiGateway::Resource").items() if v["Properties"]["PathPart"] == "quote"}
    assert len(res) == 1
    (rid,) = res
    methods = {m["Properties"]["HttpMethod"]: m["Properties"] for m in of(tpl, "AWS::ApiGateway::Method").values() if m["Properties"].get("ResourceId") == {"Ref": rid}}
    assert set(methods) == {"POST", "OPTIONS"}
    post = methods["POST"]
    assert post["AuthorizationType"] == "COGNITO_USER_POOLS" and post.get("AuthorizerId") and post.get("RequestValidatorId") and "application/json" in post["RequestModels"]
    uri = json.dumps(post["Integration"]["Uri"])
    launcher_ids = [k for k, v in of(tpl, "AWS::Lambda::Function").items() if v["Properties"].get("FunctionName", "").endswith("SFLauncher") or "SFLauncher" in json.dumps(v["Properties"].get("FunctionName", ""))]
    assert launcher_ids and any(i in uri for i in launcher_ids)
    assert post["Integration"]["Type"] == "AWS_PROXY"
    # 047c454f: the function this route calls has exactly ONE API Gateway invoke permission, for any stage, method and path of THIS API and of no other
    (fn_id,) = [i for i in launcher_ids if i in uri]
    perms = [p["Properties"] for p in of(tpl, "AWS::Lambda::Permission").values() if p["Properties"]["FunctionName"] == {"Fn::GetAtt": [fn_id, "Arn"]}]
    assert len(perms) == 1 and perms[0]["Principal"] == "apigateway.amazonaws.com" and perms[0]["Action"] == "lambda:InvokeFunction"
    (api_id,) = of(tpl, "AWS::ApiGateway::RestApi")
    arn = json.dumps(perms[0]["SourceArn"])
    assert arn.endswith('"/*/*/*"]]}') and arn.count('"Ref": "%s"' % api_id) == 1 and arn.count('"Ref": "VideoMkApi') == 1


def test_the_launcher_role_can_read_the_deletion_key_that_signs_the_token(tpl):
    key_ids = [k for k, v in of(tpl, "AWS::SecretsManager::Secret").items() if "DeletionKey" in k or "KeySecret" in k]
    assert key_ids
    launcher_roles = {k for k, v in of(tpl, "AWS::Lambda::Function").items() if "SFLauncher" in json.dumps(v["Properties"].get("FunctionName", ""))}
    assert launcher_roles
    granted = False
    for pol in of(tpl, "AWS::IAM::Policy").values():
        stmts = pol["Properties"]["PolicyDocument"]["Statement"]
        for s in stmts:
            acts = s["Action"] if isinstance(s["Action"], list) else [s["Action"]]
            if "secretsmanager:GetSecretValue" in acts and any(k in json.dumps(s["Resource"]) for k in key_ids):
                roles = json.dumps(pol["Properties"]["Roles"])
                granted = granted or any(r in roles for r in ("SFLauncher", "Launcher"))
    assert granted
