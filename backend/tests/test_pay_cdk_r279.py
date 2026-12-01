"""The pay stack (R279): a sibling stack, zero resources in the main one, least privilege, no secret value anywhere, throttled public webhook, alarms with an action. Synthesised, nothing deployed."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
MAIN = {"entitlements_table": "videomk-qa-Entitlements", "wallet_table": "videomk-qa-Wallet", "plans_param": "/videomk/qa/plans/config", "customer_pool_id": "eu-west-1_AbCdEf", "client_ids": ["c1", "c2"]}
ORIGINS = ["https://app.videomk.com"]


@pytest.fixture(scope="module")
def synth(tmp_path_factory):
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    from pay_stack import PayStack
    cache = {}

    def build(stage="qa", **kw):
        key = (stage, tuple(sorted(kw.items())))
        if key not in cache:
            out = tmp_path_factory.mktemp(f"pay-{stage}")
            app = cdk.App(context={"stage": stage}, outdir=str(out))
            main = {**MAIN, **{k: v.replace("qa", stage) for k, v in MAIN.items() if isinstance(v, str)}, "client_ids": ["c1", "c2"]} if stage != "qa" else MAIN
            stack = PayStack(app, f"videomk-{stage}-pay", stage=stage, main=main, web_origins=ORIGINS, return_origin="https://app.videomk.com", is_prod=stage == "prod",
                             bundle_dir=str(out / "bundle"), env=cdk.Environment(account="123456789012", region="eu-west-1"), **kw)
            cache[key] = Template.from_stack(stack).to_json()
        return cache[key]
    return build


def of(t, kind):
    return {k: v for k, v in t["Resources"].items() if v["Type"] == kind}


def fn(t, short):
    return next(v for v in of(t, "AWS::Lambda::Function").values() if v["Properties"]["FunctionName"].endswith(f"-pay-{short}"))


def statements(t, short):
    role = fn(t, short)["Properties"]["Role"]["Fn::GetAtt"][0]
    out = []
    for p in of(t, "AWS::IAM::Policy").values():
        if any(r.get("Ref") == role for r in p["Properties"].get("Roles", [])):
            for s in p["Properties"]["PolicyDocument"]["Statement"]:
                acts = s["Action"] if isinstance(s["Action"], list) else [s["Action"]]
                out.append({"actions": acts, "resources": json.dumps(s["Resource"])})
    return out


def actions(t, short):
    return {a for s in statements(t, short) for a in s["actions"]}


def test_the_pay_stack_is_small_and_has_no_custom_resources(synth):
    t = synth()
    n = len(t["Resources"])
    assert 30 <= n <= 90, n
    assert not [k for k, v in t["Resources"].items() if v["Type"].startswith("Custom::") or v["Type"] == "AWS::CloudFormation::CustomResource"]


def test_the_main_stack_is_not_part_of_this_one_and_nothing_is_exported(synth):
    t = synth()
    assert not [o for o in t.get("Outputs", {}).values() if "Export" in o]
    assert "Fn::ImportValue" not in json.dumps(t)
    assert not of(t, "AWS::Cognito::UserPool") and not of(t, "AWS::S3::Bucket")


def test_the_webhook_receiver_can_only_read_its_secret_and_send_to_the_queue(synth):
    t = synth()
    acts = actions(t, "hook")
    assert acts == {"secretsmanager:GetSecretValue", "sqs:SendMessage", "sqs:GetQueueAttributes", "sqs:GetQueueUrl"}
    assert not [a for a in acts if a.startswith("dynamodb:") or a.startswith("ssm:")]


def test_no_function_can_delete_or_scan_except_the_reconcile_scan_and_nobody_gets_a_wildcard(synth):
    t = synth()
    for short in ("hook", "worker", "api", "reconcile"):
        acts = actions(t, short)
        assert not [a for a in acts if a in ("dynamodb:DeleteItem", "dynamodb:*", "secretsmanager:*", "secretsmanager:PutSecretValue", "ssm:PutParameter", "s3:*", "sqs:*", "*")]
        for s in statements(t, short):
            assert '"*"' not in s["resources"].replace('"Fn::Join"', "")  or "log" in s["resources"].lower() or s["actions"] == ["xray:PutTraceSegments"], (short, s)
    assert "dynamodb:Scan" in actions(t, "reconcile") and "dynamodb:Scan" not in actions(t, "worker") | actions(t, "api") | actions(t, "hook")


def test_the_secret_is_read_by_name_only_and_no_value_is_in_the_template(synth):
    t = synth()
    s = json.dumps(t)
    assert "secret:videomk/qa/pay/stripe-*" in s
    for k, v in ((k, v) for f in of(t, "AWS::Lambda::Function").values() for k, v in f["Properties"]["Environment"]["Variables"].items()):
        assert not (isinstance(v, str) and (v.startswith("rk_") or v.startswith("sk_") or v.startswith("whsec_"))), k
    assert fn(t, "worker")["Properties"]["Environment"]["Variables"]["STRIPE_SECRET_NAME"] == "videomk/qa/pay/stripe"
    custom = synth(stripe_secret_name="videomk/qa/pay/other")
    assert "secret:videomk/qa/pay/other-*" in json.dumps(custom)


def test_only_the_engines_functions_touch_plans_and_credits_and_the_flags_table_is_never_named(synth):
    t = synth()
    s = json.dumps(t)
    assert "Flags" not in s and "ALLOW_UNLIMITED_ACCOUNTS" not in s and "FLAGS_TABLE" not in s
    assert "dynamodb:PutItem" not in actions(t, "hook")
    for short in ("worker", "api", "reconcile"):
        assert any("videomk-qa-Entitlements" in x["resources"] and "dynamodb:PutItem" in x["actions"] for x in statements(t, short))
        assert any("videomk-qa-Wallet" in x["resources"] for x in statements(t, short))
    for short in ("worker", "api", "reconcile"):
        ents = [x for x in statements(t, short) if "videomk-qa-Entitlements" in x["resources"]]
        assert all("dynamodb:DeleteItem" not in x["actions"] for x in ents)


def test_routes_authorizer_and_the_public_webhook(synth):
    t = synth()
    routes = {v["Properties"]["RouteKey"]: v["Properties"] for v in of(t, "AWS::ApiGatewayV2::Route").values()}
    assert set(routes) == {"GET /users/{user_id}/purchases/web/{action}", "POST /users/{user_id}/purchases/web/{action}", "POST /purchases/webhooks/stripe",
                           "POST /users/{user_id}/purchases/google/{action}", "POST /purchases/webhooks/google"}   # the two Google routes are R280's
    assert routes["POST /purchases/webhooks/stripe"].get("AuthorizationType", "NONE") == "NONE"
    for k in ("GET /users/{user_id}/purchases/web/{action}", "POST /users/{user_id}/purchases/web/{action}"):
        assert routes[k]["AuthorizationType"] == "JWT"
    auth = next(iter(of(t, "AWS::ApiGatewayV2::Authorizer").values()))["Properties"]
    assert auth["JwtConfiguration"]["Audience"] == ["c1", "c2"] and "eu-west-1_AbCdEf" in json.dumps(auth["JwtConfiguration"]["Issuer"])
    cors = next(iter(of(t, "AWS::ApiGatewayV2::Api").values()))["Properties"]["CorsConfiguration"]
    assert cors["AllowOrigins"] == ORIGINS and "*" not in cors["AllowOrigins"]


def test_the_webhook_is_throttled_and_has_a_small_reserved_concurrency(synth):
    t = synth()
    st = next(iter(of(t, "AWS::ApiGatewayV2::Stage").values()))["Properties"]
    assert st["DefaultRouteSettings"]["ThrottlingBurstLimit"] <= 20 and st["RouteSettings"]["POST /purchases/webhooks/stripe"]["ThrottlingRateLimit"] <= 25
    assert fn(t, "hook")["Properties"]["ReservedConcurrentExecutions"] == 5 and fn(t, "worker")["Properties"]["ReservedConcurrentExecutions"] == 2
    assert fn(t, "reconcile")["Properties"]["ReservedConcurrentExecutions"] == 1


def test_the_queue_is_fifo_with_a_dead_letter_queue_and_the_worker_reads_one_event_at_a_time(synth):
    t = synth()
    queues = of(t, "AWS::SQS::Queue")
    assert len(queues) == 2 and all(q["Properties"]["FifoQueue"] is True for q in queues.values())
    main = next(q["Properties"] for q in queues.values() if "RedrivePolicy" in q["Properties"])
    assert main["RedrivePolicy"]["maxReceiveCount"] == 5 and main["VisibilityTimeout"] >= 6 * 60
    esm = next(iter(of(t, "AWS::Lambda::EventSourceMapping").values()))["Properties"]
    assert esm["BatchSize"] == 1 and esm["ScalingConfig"]["MaximumConcurrency"] == 2


def test_the_table_has_a_user_index_and_ttl_and_prod_keeps_it(synth):
    qa, prod = synth(), synth("prod")
    tq = next(iter(of(qa, "AWS::DynamoDB::Table").values()))
    assert [g["IndexName"] for g in tq["Properties"]["GlobalSecondaryIndexes"]] == ["by_user"] and tq["Properties"]["TimeToLiveSpecification"]["AttributeName"] == "ttl" and tq["DeletionPolicy"] == "Delete"
    tp = next(iter(of(prod, "AWS::DynamoDB::Table").values()))
    assert tp["DeletionPolicy"] == "Retain" and tp["Properties"]["PointInTimeRecoverySpecification"]["PointInTimeRecoveryEnabled"] is True


def test_every_alarm_tells_the_topic_and_the_daily_reconcile_is_scheduled(synth):
    t = synth(alert_email="owner@example.org")
    alarms = of(t, "AWS::CloudWatch::Alarm")
    assert len(alarms) >= 9 and all(a["Properties"].get("AlarmActions") for a in alarms.values())
    assert [s["Properties"]["Endpoint"] for s in of(t, "AWS::SNS::Subscription").values()] == ["owner@example.org"]
    rule = next(iter(of(t, "AWS::Events::Rule").values()))["Properties"]
    assert rule["ScheduleExpression"] == "cron(10 3 * * ? *)"
    assert "WebhookSilentAlarm" not in json.dumps(t)
    assert "WebhookSilentAlarm" in json.dumps(synth(silent_alarm=True))
    names = {a["Properties"]["MetricName"] for a in alarms.values() if "MetricName" in a["Properties"]}
    assert {"EventFailed", "WebhookRejected", "ReconcileMismatch", "RefundCount", "DuplicateSubscription", "OrphanRenewal"} <= names


def test_stage_scoped_names_and_the_stripe_mode_per_stage(synth):
    qa, prod = synth(), synth("prod")
    assert fn(qa, "hook")["Properties"]["FunctionName"] == "videomk-qa-pay-hook" and fn(prod, "hook")["Properties"]["FunctionName"] == "videomk-prod-pay-hook"
    assert fn(qa, "hook")["Properties"]["Environment"]["Variables"]["EXPECT_LIVEMODE"] == "0" and fn(prod, "hook")["Properties"]["Environment"]["Variables"]["EXPECT_LIVEMODE"] == "1"
    assert fn(prod, "worker")["Properties"]["Environment"]["Variables"].get("METRIC_STAGE") == "prod" and "METRIC_STAGE" not in fn(qa, "worker")["Properties"]["Environment"]["Variables"]
    assert synth(livemode=True)  # a test-mode prod rehearsal or a live qa is a deliberate switch


def test_a_missing_main_value_or_a_bad_duplicate_action_is_refused(tmp_path):
    import aws_cdk as cdk
    from pay_stack import PayStack
    app = cdk.App(context={"stage": "qa"}, outdir=str(tmp_path))
    with pytest.raises(ValueError):
        PayStack(app, "x", stage="qa", main={**MAIN, "wallet_table": ""}, web_origins=ORIGINS, return_origin="https://a", bundle_dir=str(tmp_path / "b"), env=cdk.Environment(account="123456789012", region="eu-west-1"))
    with pytest.raises(ValueError):
        PayStack(app, "y", stage="qa", main=MAIN, web_origins=ORIGINS, return_origin="https://a", duplicate_action="burn", bundle_dir=str(tmp_path / "b"), env=cdk.Environment(account="123456789012", region="eu-west-1"))


def test_the_bundle_imports_with_only_its_own_files_and_a_real_config_cannot_break_it(tmp_path):
    from pay_stack import bundle
    out = bundle(str(tmp_path / "bundle"))
    code = ("import os, sys, json\nsys.path.insert(0, sys.argv[1])\nos.environ.update(PAY_TABLE='t', ENTITLEMENTS_TABLE='e', WALLET_TABLE='w', PLANS_ENABLED='1')\n"
            "import pay_api, pay_webhook, pay_worker, pay_reconcile, pay_google_api, pay_google_hook, pay_apple_api, pay_apple_hook\nfrom common import plans\n"
            "plans.set_config({'eta_cal': {}, 'cancel_stage_shares': {}, 'purchases_web_on': True, 'pay_api_base': 'https://x.example'})\nprint(plans.config()['purchases_web_on'])\n")
    r = subprocess.run([sys.executable, "-I", "-c", code, out], capture_output=True, text=True, cwd=str(tmp_path))
    assert r.returncode == 0 and r.stdout.strip() == "True", r.stderr[-800:]
    assert sorted(f for f in os.listdir(out) if f.endswith(".py")) == sorted(["pay_api.py", "pay_webhook.py", "pay_worker.py", "pay_reconcile.py", "pay_google_api.py", "pay_google_hook.py", "pay_apple_api.py", "pay_apple_hook.py"])


def test_the_stage_is_created_after_the_route_its_settings_name(synth):
    """The first QA deploy failed: "Unable to find Route by key POST /purchases/webhooks/stripe within the provided RouteSettings". The stage must depend on that route."""
    t = synth()
    stage = next(iter(of(t, "AWS::ApiGatewayV2::Stage").values()))
    hook_routes = [k for k, r in of(t, "AWS::ApiGatewayV2::Route").items() if r["Properties"]["RouteKey"] == "POST /purchases/webhooks/stripe"]
    assert hook_routes and set(hook_routes) <= set(stage.get("DependsOn") or [])


def test_every_table_of_the_pay_stack_is_covered_by_account_deletion(synth):   # R353
    import re
    from pay_stack import ACCOUNT_DELETION_COVERS
    tables = of(synth(), "AWS::DynamoDB::Table")
    assert tables and all(len([n for n in ACCOUNT_DELETION_COVERS if re.search(n, k)]) == 1 for k in tables), "a table of the pay stack is not covered by the account deletion (pay_stack.ACCOUNT_DELETION_COVERS)"
    assert next(iter(tables.values()))["Properties"]["TimeToLiveSpecification"] == {"AttributeName": "ttl", "Enabled": True}   # the kept TAX# records expire by it
