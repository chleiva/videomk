"""R265 (docs/PRODUCTION_STAGE_PLAN_2026-11-30.md): two stages in ONE account and region (qa and prod in 552357225438, eu-west-1).

What must hold: (1) qa keeps every physical name it had (no replacement of a deployed function, state machine, table or bucket: the frozen list below), (2) no name of prod equals a name
of qa for any resource type whose name is unique per account and region, (3) prod's data resources are retained and protected, (4) prod stays under the 500-resource limit with the launch
flags, (5) the places that need DNS in another account ask for the certificate instead of creating records.
"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
STAGES = json.load(open(os.path.join(ROOT, "stages.json")))
FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "qa_physical_names_r265.json")
ACCT, REGION = STAGES["prod"]["account"], STAGES["prod"]["region"]
PROD_EXTRA = {"apiCertArn": f"arn:aws:acm:{REGION}:{ACCT}:certificate/00000000-0000-0000-0000-000000000000", "authDomain": "login.videomk.com",
              "authCertArn": f"arn:aws:acm:us-east-1:{ACCT}:certificate/00000000-0000-0000-0000-000000000001", "socialSkipCheck": "1"}
QA_CTX = {"readyAspects": "16:9,9:16,1:1,4:5", "betaAspects": "9:16,1:1,4:5", "intakeEnabled": "1", "readyResolutions": "720p,1080p,2160p", "deckToVideo": "1", "imageCatalog": "1",
          "socialGoogle": "1", "socialApple": "1", "clipsOnDemand": "1", "planner": "v3", "videoUpload": "1", "videoDigest": "1", "lvDeletion": "1", "vidupApiUrl": "https://x.execute-api.eu-west-1.amazonaws.com",
          "shareBucket": "videomk-qa-share-x", "shareDistributionId": "EX"}
# the resource types whose name is unique per account and region (or per account), and the property that holds it
UNIQUE = {"AWS::Lambda::Function": "FunctionName", "AWS::StepFunctions::StateMachine": "StateMachineName", "AWS::DynamoDB::Table": "TableName", "AWS::S3::Bucket": "BucketName",
          "AWS::S3Vectors::VectorBucket": "VectorBucketName", "AWS::Logs::LogGroup": "LogGroupName", "AWS::SQS::Queue": "QueueName", "AWS::SecretsManager::Secret": "Name",
          "AWS::Cognito::UserPoolDomain": "Domain", "AWS::SNS::Topic": "TopicName", "AWS::Budgets::Budget": "BudgetName", "AWS::WAFv2::WebACL": "Name", "AWS::CloudTrail::Trail": "TrailName",
          "AWS::CloudWatch::Dashboard": "DashboardName", "AWS::SSM::Parameter": "Name", "AWS::IAM::Role": "RoleName", "AWS::ApiGateway::RestApi": "Name", "AWS::ApiGatewayV2::Api": "Name"}
MAIN_ADMIN = lambda stage, sc: {"videos_table": "V", "usage_table": "U", "flags_table": "F", "state_machine_arn": f"arn:aws:states:{REGION}:{ACCT}:stateMachine:{sc('generate_video_workflow_v2')}",
                                "customer_pool_id": f"{REGION}_C", "plans_param": f"/videomk/{stage}/plans/config", "engine_functions": {sc("v2_plan"): 4096}}


def names_of(template: dict) -> set:
    out = set()
    for r in template["Resources"].values():
        key = UNIQUE.get(r["Type"])
        v = (r.get("Properties") or {}).get(key) if key else None
        if isinstance(v, str):
            out.add((r["Type"], v))
    return out


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """Every stack of both stages, synthesized once: {stage: {stack name: template json}}."""
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    import stage_names
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        import admin_stack, lv_digest_stack, lv_stack, object_tracer, share_stack, vidup_stack, guard_stack, clips_obs
        from backend_stack import BackendStack, _web_origins
        out = {}
        for stage, extra in (("qa", QA_CTX), ("prod", PROD_EXTRA)):
            cfg = STAGES[stage]
            sc = lambda n, s=stage: stage_names.scoped(s, n)
            env = cdk.Environment(account=cfg["account"], region=cfg["region"])
            ctx = {"stage": stage, **(cfg.get("context") or {}), **extra, "vidupApiUrl": "https://x.execute-api.eu-west-1.amazonaws.com", "shareBucket": f"videomk-{stage}-share-x", "shareDistributionId": "EX"}
            def mk(n, c=None):   # app.py does the same for a stage with "deletionProtection": true
                a = cdk.App(context=c or {"stage": stage}, outdir=str(tmp_path_factory.mktemp(f"{stage}{n}")))
                if cfg.get("deletionProtection"):
                    from prod_guards import DeletionProtect
                    cdk.Aspects.of(a).add(DeletionProtect())
                return a
            t = {}
            app = mk("main", ctx)
            t[f"videomk-{stage}"] = Template.from_stack(BackendStack(app, f"videomk-{stage}", stage=stage, stage_cfg=cfg, env=env)).to_json()
            main_v = {"usage_table": "U", "flags_table": "F", "entitlements_table": "E", "safety_table": "S", "plans_param": f"/videomk/{stage}/plans/config", "customer_pool_id": f"{REGION}_a", "client_ids": ["c"], "media_table": "M"}
            t[f"videomk-{stage}-vidup"] = Template.from_stack(vidup_stack.VideoUploadStack(mk("vu"), f"videomk-{stage}-vidup", stage=stage, main=main_v, web_origins=_web_origins(cfg), is_prod=stage == "prod",
                                                                                                                         analyse_concurrency=int((cfg.get("context") or {}).get("vidupConcurrency") or (5 if stage == "prod" else 20)), env=env)).to_json()
            t[f"videomk-{stage}-lv"] = Template.from_stack(lv_stack.LongVideoStack(mk("lv"), f"videomk-{stage}-lv", stage=stage, main={"flags_table": "F", "customer_pool_id": f"{REGION}_a", "client_ids": ["c"]}, web_origins=_web_origins(cfg), is_prod=stage == "prod", env=env)).to_json()
            t[f"videomk-{stage}-lvd"] = Template.from_stack(lv_digest_stack.VideoDigestStack(mk("lvd"), f"videomk-{stage}-lvd", stage=stage, main={"flags_table": "F", "caller_roles": [f"arn:aws:iam::{ACCT}:role/a"]}, is_prod=stage == "prod", env=env)).to_json()
            t[f"videomk-{stage}-share"] = Template.from_stack(share_stack.ShareStack(mk("sh"), f"videomk-{stage}-share", stage=stage, videos_table_name="V", assets_bucket=f"videomk-{stage}-{ACCT}", user_pool_id=f"{REGION}_a", client_ids=["c"], env=env)).to_json()
            t[f"videomk-admin-{stage}"] = Template.from_stack(admin_stack.AdminStack(mk("ad"), f"videomk-admin-{stage}", stage=stage, main=MAIN_ADMIN(stage, sc), host=None, env=env)).to_json()
            t[f"videomk-{stage}-wb-tracer"] = Template.from_stack(object_tracer.ObjectTracerStack(mk("tr"), f"videomk-{stage}-wb-tracer", stage=stage, plan_model_id="", env=env)).to_json()
            if stage == "prod":
                t["videomk-prod-guard"] = Template.from_stack(guard_stack.GuardStack(mk("gd"), "videomk-prod-guard", stage="prod", api_id="abc123", env=env)).to_json()
                t["videomk-prod-clips-obs"] = Template.from_stack(clips_obs.ClipsObsStack(mk("co"), "videomk-prod-clips-obs", env=env)).to_json()
            out[stage] = t
        return out
    finally:
        os.chdir(cwd)


def all_names(stage_templates: dict) -> set:
    return set().union(*(names_of(t) for t in stage_templates.values()))


# ----------------------------------------------------------------------------- stage_names
def test_qa_keeps_its_names_and_a_new_stage_gets_the_stage_in_them():
    import stage_names as sn
    assert sn.legacy("qa") and sn.scoped("qa", "v2_plan") == "v2_plan" and sn.launcher("qa") == "VideoGenerationSFLauncher" and sn.api_name("qa") == "videomk-api"
    assert not sn.legacy("prod") and sn.scoped("prod", "v2_plan") == "videomk-prod-v2_plan" and sn.launcher("prod") == "videomk-prod-VideoGenerationSFLauncher" and sn.api_name("prod") == "videomk-prod-api"
    assert sn.legacy(None) and sn.legacy("")   # a construct built alone in a test (no stage) keeps the plain names
    assert not sn.legacy("prod") and all(len(sn.scoped("prod", n)) <= 64 for n in ("VideoGenerationSFLauncher", "v2_render_chunk_hd", "mark_rejected_handler"))


def test_only_qa_is_marked_legacy_in_stages_json():
    assert [s for s, c in STAGES.items() if c.get("legacyNames")] == ["qa"]


# ----------------------------------------------------------------------------- the collision proof
def test_qa_physical_names_are_exactly_the_frozen_list(world):
    """The names qa has today (main stack + its sibling stacks). A change here is a replacement of a deployed resource: it fails this test on purpose."""
    got = sorted(f"{t}|{n}" for t, n in all_names(world["qa"]))
    if os.environ.get("R265_WRITE_FIXTURE"):
        json.dump(got, open(FIXTURE, "w"), indent=0)
    assert got == json.load(open(FIXTURE))


def test_no_physical_name_of_prod_is_a_name_of_qa(world):
    both = all_names(world["qa"]) & all_names(world["prod"])
    assert not both, sorted(both)[:10]


def test_every_named_resource_of_prod_carries_the_stage(world):
    for stack, t in world["prod"].items():
        for typ, name in names_of(t):
            if name == "login.videomk.com":   # the sign-in host is a public hostname on purpose (it moves from the old pool: plan section 4)
                continue
            assert "prod" in name, (stack, typ, name)


def test_the_function_names_that_used_to_collide_are_scoped(world):
    qa_fns = {n for ty, n in names_of(world["qa"]["videomk-qa"]) if ty == "AWS::Lambda::Function"}
    prod_fns = {n for ty, n in names_of(world["prod"]["videomk-prod"]) if ty == "AWS::Lambda::Function"}
    assert {"VideoGenerationSFLauncher", "v2_plan", "plans_api", "capabilities_api", "deck_prep", "account_deleter"} <= qa_fns
    assert {"videomk-prod-VideoGenerationSFLauncher", "videomk-prod-v2_plan", "videomk-prod-plans_api", "videomk-prod-capabilities_api", "videomk-prod-deck_prep", "videomk-prod-account_deleter"} <= prod_fns
    assert len(qa_fns) == len(prod_fns) - 1   # prod also has device_api (deviceProof)
    machines = {n for ty, n in names_of(world["prod"]["videomk-prod"]) if ty == "AWS::StepFunctions::StateMachine"}
    assert machines == {"videomk-prod-generate_video_workflow_v2", "videomk-prod-edit_video_workflow_v2"}


def test_the_account_wide_cloudwatch_role_of_api_gateway_is_created_by_qa_only(world):
    has = lambda t: any(r["Type"] == "AWS::ApiGateway::Account" for r in t["Resources"].values())
    assert has(world["qa"]["videomk-qa"]) and not has(world["prod"]["videomk-prod"])


def test_prod_functions_reference_prod_names_only(world):
    t = world["prod"]["videomk-prod"]
    blob = json.dumps(t)
    assert '"VideoGenerationSFLauncher"' not in blob.replace("videomk-prod-VideoGenerationSFLauncher", "")
    for r in t["Resources"].values():
        if r["Type"] == "AWS::Lambda::Function" and "Environment" in r.get("Properties", {}):
            env = r["Properties"]["Environment"]["Variables"]
            for k in ("PLANS_CONFIG_PARAM", "CLIPS_CONFIG_PARAM"):
                if k in env:
                    assert "/videomk/prod/" in env[k]
            assert env.get("ALLOW_UNLIMITED_ACCOUNTS", "0") == "0"


# ----------------------------------------------------------------------------- prod is protected
def test_prod_data_is_retained_protected_and_never_auto_deleted(world):
    for stack, t in world["prod"].items():
        res = t["Resources"].values()
        auto = [r for r in res if r["Type"] == "Custom::S3AutoDeleteObjects"]
        if stack == "videomk-admin-prod":   # only the console's static page (rebuilt from the repo, no data); its audit bucket is object-locked and retained
            assert len(auto) == 1 and auto[0]["Properties"]["BucketName"] == {"Ref": "SiteE53D7754"}
        else:
            assert not auto, stack
        for r in res:
            if stack == "videomk-admin-prod" and r["Type"] == "AWS::S3::Bucket" and r.get("DeletionPolicy") == "Delete":
                continue   # the console's static page
            if r["Type"] in ("AWS::S3::Bucket", "AWS::S3Vectors::VectorBucket", "AWS::S3Vectors::Index", "AWS::SecretsManager::Secret", "AWS::Cognito::UserPool"):
                assert r.get("DeletionPolicy") == "Retain", (stack, r["Type"])
            if r["Type"] == "AWS::DynamoDB::Table":
                assert r.get("DeletionPolicy") == "Retain" and r["Properties"].get("DeletionProtectionEnabled") is True, (stack, r["Properties"].get("TableName"))


def test_prod_tables_with_customer_data_have_point_in_time_recovery(world):
    t = world["prod"]["videomk-prod"]
    pitr = {k.split("Table")[0]: r["Properties"].get("PointInTimeRecoverySpecification", {}).get("PointInTimeRecoveryEnabled") for k, r in t["Resources"].items() if r["Type"] == "AWS::DynamoDB::Table"}
    for must in ("Videos", "Wallet", "AccountFlags", "Plans", "MediaLibrary", "Feedback"):
        assert any(k.startswith(must) and v for k, v in pitr.items()), (must, pitr)


def test_prod_user_pool_cannot_be_deleted_and_sends_mail_through_ses(world):
    (pool,) = [r for r in world["prod"]["videomk-prod"]["Resources"].values() if r["Type"] == "AWS::Cognito::UserPool"]
    assert pool["Properties"]["DeletionProtection"] == "ACTIVE"
    if STAGES["prod"].get("userPoolEmail") == "cognito_default":   # 3 Dec 2026 (0ad96abc): SES production access was denied, so prod uses Cognito's built-in sender until it is granted (tests/test_prod_email_cognito_default.py holds that side)
        assert pool["Properties"].get("EmailConfiguration", {}).get("EmailSendingAccount", "COGNITO_DEFAULT") == "COGNITO_DEFAULT"
    else:                                                           # the line removed from stages.json: back to SES, exactly as before
        ec = pool["Properties"]["EmailConfiguration"]
        assert ec["EmailSendingAccount"] == "DEVELOPER" and "no-reply@videomk.com" in ec["From"] and ec["ReplyToEmailAddress"] == "hello@videomk.com"
    (qpool,) = [r for r in world["qa"]["videomk-qa"]["Resources"].values() if r["Type"] == "AWS::Cognito::UserPool"]
    assert "DeletionProtection" not in qpool["Properties"] and "EmailConfiguration" not in qpool["Properties"]   # qa is untouched


def test_prod_clients_have_no_test_hooks(world):
    t = world["prod"]["videomk-prod"]
    for r in t["Resources"].values():
        if r["Type"] == "AWS::Cognito::UserPoolClient":
            p = r["Properties"]
            assert "ALLOW_ADMIN_USER_PASSWORD_AUTH" not in p.get("ExplicitAuthFlows", [])
            assert not [u for u in p.get("CallbackURLs", []) + p.get("LogoutURLs", []) if "localhost" in u]
    blob = json.dumps([r for r in t["Resources"].values() if r["Type"] == "AWS::S3::Bucket"])
    assert "localhost" not in blob


def test_prod_launch_flags_are_on_the_launcher(world):
    t = world["prod"]["videomk-prod"]
    (fn,) = [r for r in t["Resources"].values() if r["Type"] == "AWS::Lambda::Function" and r["Properties"].get("FunctionName") == "videomk-prod-VideoGenerationSFLauncher"]
    env = fn["Properties"]["Environment"]["Variables"]
    assert env["ALLOW_UNLIMITED_ACCOUNTS"] == "0" and env["VIDEO_RECOVERY"] == "1" and env["FIRST_VIDEO_POLICY"] == "1" and env["PLANS_REQUIRE_DEVICE_PROOF_DEFAULT"] == "1" and env["PLANS_ENABLED"] == "1"
    sizes = [r["Properties"].get("MemorySize") for r in t["Resources"].values() if r["Type"] == "AWS::Lambda::Function" and "MemorySize" in r["Properties"]]
    assert max(sizes) == 10240   # prod now lives in an account that allows it (4K needs it)


# ----------------------------------------------------------------------------- limits and DNS
def test_every_prod_stack_is_under_the_500_resource_limit_with_the_launch_flags(world):
    counts = {k: len(t["Resources"]) for k, t in world["prod"].items()}
    assert all(n < 500 for n in counts.values()), counts
    assert counts["videomk-prod"] <= 490, counts   # ten in hand, always. 3 Dec 2026: it stood at 496; the 81 per-route invoke permissions became one per function (api_integration.py), 427 now. Over 490: move something out of the main stack, do not raise this
    perms = [r["Properties"] for r in world["prod"]["videomk-prod"]["Resources"].values() if r["Type"] == "AWS::Lambda::Permission" and r["Properties"]["Principal"] == "apigateway.amazonaws.com"]
    fns = [json.dumps(p["FunctionName"]) for p in perms]
    assert len(fns) == len(set(fns)), "one invoke permission per function on the main API: build routes with api_integration.lambda_integration"
    assert all(json.dumps(p["SourceArn"]).count("VideoMkApi") == 1 and '/*/*/*"' in json.dumps(p["SourceArn"]) for p in perms)   # still only THIS API may invoke


def test_prod_asks_for_its_certificates_instead_of_creating_dns(world):
    t = world["prod"]["videomk-prod"]
    types = {r["Type"] for r in t["Resources"].values()}
    assert "AWS::Route53::RecordSet" not in types and "AWS::CertificateManager::Certificate" not in types
    assert {"AWS::ApiGateway::DomainName", "AWS::ApiGateway::BasePathMapping"} <= types
    assert {"ApiDomainTarget", "AuthDomainTarget", "ApiHost"} <= set(t["Outputs"])
    (dom,) = [r for r in t["Resources"].values() if r["Type"] == "AWS::ApiGateway::DomainName"]
    assert dom["Properties"]["DomainName"] == "backend.videomk.com" and dom["Properties"]["RegionalCertificateArn"].endswith("0000")


def test_prod_without_the_api_certificate_is_refused_with_the_reason(tmp_path):
    import aws_cdk as cdk
    from backend_stack import BackendStack
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        ctx = {"stage": "prod", **STAGES["prod"]["context"], "socialSkipCheck": "1"}
        with pytest.raises(ValueError, match="apiCertArn"):
            BackendStack(cdk.App(context=ctx, outdir=str(tmp_path)), "videomk-prod", stage="prod", stage_cfg=STAGES["prod"], env=cdk.Environment(account=ACCT, region=REGION))
    finally:
        os.chdir(cwd)


def test_vidup_concurrency_is_sized_for_a_shared_account(world):
    for stage, want in (("qa", 20), ("prod", 10)):   # app.py: the stage's `vidupConcurrency` from stages.json, else 20 (qa) / 5 (prod)
        (fn,) = [r for r in world[stage][f"videomk-{stage}-vidup"]["Resources"].values() if r["Type"] == "AWS::Lambda::Function" and r["Properties"].get("FunctionName") == f"videomk-{stage}-vidup-analyse"]
        assert fn["Properties"].get("ReservedConcurrentExecutions") == want
    assert STAGES["prod"]["context"]["vidupConcurrency"] == "10"


# ----------------------------------------------------------------------------- the guard stack
def test_guard_stack_has_the_budget_firewall_trail_and_alarms_that_notify(world):
    t = world["prod"]["videomk-prod-guard"]
    by = {}
    for r in t["Resources"].values():
        by.setdefault(r["Type"], []).append(r)
    (b,) = by["AWS::Budgets::Budget"]
    assert b["Properties"]["Budget"]["BudgetName"] == "videomk-prod-guard-monthly" and b["Properties"]["Budget"]["CostFilters"] == {"TagKeyValue": ["user:stage$prod"]}
    assert len(b["Properties"]["NotificationsWithSubscribers"]) == 4
    (acl,) = by["AWS::WAFv2::WebACL"]
    assert acl["Properties"]["Scope"] == "REGIONAL" and {r["Name"] for r in acl["Properties"]["Rules"]} == {"RatePerIp", "KnownBadInputs", "IpReputation"}
    assert len(by["AWS::WAFv2::WebACLAssociation"]) == 1 and len(by["AWS::CloudTrail::Trail"]) == 1
    assert len(by["AWS::CloudWatch::Alarm"]) == 5 and all(a["Properties"].get("AlarmActions") for a in by["AWS::CloudWatch::Alarm"])
    assert len(by["AWS::Logs::MetricFilter"]) == 4
    blob = json.dumps(t)
    assert "{{resolve:ssm:/videomk/prod/alert_email}}" in blob and "@" not in blob.replace("no-reply", "")   # the address is read at deploy time, never in the template
    assert all(r["Properties"].get("DeletionPolicy") != "Delete" for r in by["AWS::S3::Bucket"]) and by["AWS::S3::Bucket"][0].get("DeletionPolicy") == "Retain"


def test_the_owner_console_of_prod_is_mfa_protected_and_scoped(world):
    t = world["prod"]["videomk-admin-prod"]
    (pool,) = [r for r in t["Resources"].values() if r["Type"] == "AWS::Cognito::UserPool"]
    assert pool["Properties"]["MfaConfiguration"] == "ON" and pool["Properties"]["DeletionProtection"] == "ACTIVE"
    assert any("videomk-prod-v2_plan" in json.dumps(r["Properties"].get("Environment", {})) for r in t["Resources"].values() if r["Type"] == "AWS::Lambda::Function")


# ----------------------------------------------------------------------------- app.py end to end (what the lead runs)
def test_app_py_synthesizes_prod_from_stages_json_alone(tmp_path):
    ctx = {"stage": "prod", **{k: v for k, v in PROD_EXTRA.items()}}
    env = {**os.environ, "CDK_OUTDIR": str(tmp_path), "CDK_CONTEXT_JSON": json.dumps(ctx), "CDK_SKIP_LAYER_CHECK": "1", "CDK_DEFAULT_ACCOUNT": "", "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, "app.py"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]
    t = json.load(open(tmp_path / "videomk-prod.template.json"))
    names = {x["Properties"].get("FunctionName") for x in t["Resources"].values() if x["Type"] == "AWS::Lambda::Function"}
    assert "videomk-prod-VideoGenerationSFLauncher" in names and "videomk-prod-device_api" in names   # the flags came from stages.json
    wrong = subprocess.run([sys.executable, "app.py"], cwd=ROOT, env={**env, "CDK_DEFAULT_ACCOUNT": "464863885161", "CDK_OUTDIR": str(tmp_path / "x")}, capture_output=True, text=True)
    assert wrong.returncode != 0 and "Refusing" in (wrong.stderr + wrong.stdout)   # the old production account's credentials cannot deploy the new stage


def test_the_alert_address_is_read_from_ssm_at_deploy_time_not_written_in_the_repo(tmp_path):
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    import admin_stack
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        t = Template.from_stack(admin_stack.AdminStack(cdk.App(outdir=str(tmp_path)), "videomk-admin-prod", stage="prod", main=MAIN_ADMIN("prod", lambda n: f"videomk-prod-{n}"), host=None,
                                                       alert_email="ssm:/videomk/prod/alert_email", env=cdk.Environment(account=ACCT, region=REGION))).to_json()
    finally:
        os.chdir(cwd)
    subs = [r for r in t["Resources"].values() if r["Type"] == "AWS::SNS::Subscription"]
    assert len(subs) == 1 and "{{resolve:ssm:/videomk/prod/alert_email}}" in json.dumps(subs[0]["Properties"]["Endpoint"])


def test_the_main_stack_has_room_for_the_payments_agent_but_not_for_apple_revoke(world):
    """The plan kept `-c appleRevoke=1` (14 resources) out of prod's flags because the main stack had no room (486, then 496 of 500). Since 3 Dec 2026 the stack is at 427 (one invoke
    permission per function), so room is no longer the reason; the flag is still not a launch flag until the owner turns it on."""
    n = len(world["prod"]["videomk-prod"]["Resources"])
    assert 400 <= n <= 490   # the budget of test_every_prod_stack_is_under_the_500_resource_limit_with_the_launch_flags; a sudden drop under 400 means a feature fell out of prod's flags
    assert "appleRevoke" not in STAGES["prod"]["context"]


def _alarm_namespaces(t):
    return {(r["Properties"].get("Namespace") or "") for r in t["Resources"].values() if r["Type"] == "AWS::CloudWatch::Alarm"} | \
           {m.get("MetricStat", {}).get("Metric", {}).get("Namespace", "") for r in t["Resources"].values() if r["Type"] == "AWS::CloudWatch::Alarm" for m in r["Properties"].get("Metrics", [])}


def test_metric_namespaces_are_per_stage_where_the_account_is_shared(world):
    """CloudWatch namespaces are per account and region: qa's free-spend, clip-spend, cost and account-deletion numbers must not feed prod's alarms (and the other way round)."""
    qa = _alarm_namespaces(world["qa"]["videomk-qa"]) | _alarm_namespaces(world["qa"]["videomk-admin-qa"])
    prod = _alarm_namespaces(world["prod"]["videomk-prod"]) | _alarm_namespaces(world["prod"]["videomk-admin-prod"])
    assert {"videomk/Plans", "videomk/AccountDeletion", "videomk/Cost"} <= qa
    assert {"videomk/prod/Plans", "videomk/prod/AccountDeletion", "videomk/prod/Cost"} <= prod
    assert not {n for n in prod if n.startswith("videomk/") and n.count("/") == 1} - {"videomk/Admin"}, prod   # no stage-less videomk/* namespace left in prod's alarms (videomk/Admin carries a Stage dimension)
    import re
    (flt,) = [r for r in world["prod"]["videomk-prod"]["Resources"].values() if r["Type"] == "AWS::Logs::MetricFilter" and "AccountDeletion" in json.dumps(r)]
    assert flt["Properties"]["MetricTransformations"][0]["MetricNamespace"] == "videomk/prod/AccountDeletion"
    for stage, tpl in (("qa", world["qa"]["videomk-qa"]), ("prod", world["prod"]["videomk-prod"])):
        envs = [r["Properties"]["Environment"]["Variables"] for r in tpl["Resources"].values() if r["Type"] == "AWS::Lambda::Function" and "Environment" in r["Properties"] and r["Properties"].get("FunctionName", "").find("deck_prep") < 0]   # the deck converter is a container with its own small environment and emits no metric
        assert all(("METRIC_STAGE" in e) == (stage == "prod") for e in envs), stage
    from clips_obs import ClipsObsStack
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    t = Template.from_stack(ClipsObsStack(cdk.App(), "c", stage="prod", env=cdk.Environment(account=ACCT, region=REGION))).to_json()
    assert {r["Properties"]["Namespace"] for r in t["Resources"].values()} == {"videomk/prod/Clips"}


def test_the_runtime_emitters_follow_the_same_rule(monkeypatch):
    import importlib
    for mod, base in (("common.free_grants", "Plans"), ("engine.ondemand", "Clips")):
        monkeypatch.delenv("METRIC_STAGE", raising=False)
        m = importlib.reload(importlib.import_module(mod))
        assert m.NAMESPACE == f"videomk/{base}"
        monkeypatch.setenv("METRIC_STAGE", "prod")
        m = importlib.reload(m)
        assert m.NAMESPACE == f"videomk/prod/{base}"
    monkeypatch.delenv("METRIC_STAGE", raising=False)
    importlib.reload(importlib.import_module("common.free_grants"))
    importlib.reload(importlib.import_module("engine.ondemand"))
    assert 'os.environ["LV_STAGE"] + "-"' in open(os.path.join(ROOT, "lambdas", "lv_handlers.py")).read()   # Transcribe job names carry the stage except qa's
