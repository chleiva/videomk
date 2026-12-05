"""The pay stack after Google Play (R280): what was added, least privilege of the two new functions, the one secret read by name, the public push route, throttle, alarms, and that the main stack was not
touched. Synthesised, nothing deployed."""
import json
import os

from tests.test_pay_cdk_r279 import ORIGINS, MAIN, actions, fn, of, statements, synth  # noqa: F401  (synth is the fixture)

SLICE1_RESOURCES = 46   # docs/PAYMENTS_SLICE1_2026-11-30.md section 3
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_google_adds_exactly_nineteen_resources_to_the_pay_stack(synth):
    t = synth()
    n = len(t["Resources"])
    assert n == SLICE1_RESOURCES + 19 + 3 == 68, n   # R551: +3 = the half-hourly expiry sweep rule, its permission and the unreachable alarm
    assert len(of(t, "AWS::Lambda::Function")) == 6 and len(of(t, "AWS::CloudWatch::Alarm")) == 16 and not [v for v in t["Resources"].values() if v["Type"].startswith("Custom::")]


def test_the_push_receiver_can_only_read_the_google_secret_and_send_to_the_queue(synth):
    t = synth()
    assert actions(t, "ghook") == {"secretsmanager:GetSecretValue", "sqs:SendMessage", "sqs:GetQueueAttributes", "sqs:GetQueueUrl"}
    secret = [s for s in statements(t, "ghook") if "secretsmanager:GetSecretValue" in s["actions"]]
    assert len(secret) == 1 and "secret:videomk/qa/pay/google-*" in secret[0]["resources"] and "pay/stripe" not in secret[0]["resources"]


def test_the_owner_function_has_no_queue_no_scan_no_delete_and_only_the_google_secret(synth):
    t = synth()
    acts = actions(t, "gapi")
    assert not [a for a in acts if a.startswith("sqs:") or a in ("dynamodb:Scan", "dynamodb:DeleteItem", "secretsmanager:PutSecretValue", "ssm:PutParameter")] and "dynamodb:Scan" not in acts
    secrets = [s["resources"] for s in statements(t, "gapi") if "secretsmanager:GetSecretValue" in s["actions"]]
    assert len(secrets) == 1 and "pay/google-*" in secrets[0] and "pay/stripe" not in secrets[0]
    for s in statements(t, "gapi"):
        assert '"*"' not in s["resources"].replace('"Fn::Join"', "") or "log" in s["resources"].lower()
    ents = [x for x in statements(t, "gapi") if "videomk-qa-Entitlements" in x["resources"]]
    assert ents and all("dynamodb:DeleteItem" not in x["actions"] for x in ents) and not [x for x in statements(t, "gapi") if "Flags" in x["resources"]]


def test_the_stripe_functions_cannot_read_the_google_secret_and_the_engines_functions_can(synth):
    t = synth()
    def reads(short, name):
        return any("secretsmanager:GetSecretValue" in s["actions"] and f"pay/{name}-*" in s["resources"] for s in statements(t, short))
    assert not reads("hook", "google") and not reads("api", "google")
    assert reads("worker", "google") and reads("reconcile", "google") and reads("worker", "stripe") and reads("ghook", "google") and reads("gapi", "google")
    assert not reads("ghook", "stripe") and not reads("gapi", "stripe")


def test_the_google_secret_is_read_by_name_only_and_no_value_is_in_the_template(synth):
    t = synth()
    s = json.dumps(t)
    for short in ("worker", "reconcile", "ghook", "gapi"):
        assert fn(t, short)["Properties"]["Environment"]["Variables"]["GOOGLE_SECRET_NAME"] == "videomk/qa/pay/google"
    for f in of(t, "AWS::Lambda::Function").values():
        for k, v in f["Properties"]["Environment"]["Variables"].items():
            assert not (isinstance(v, str) and ("BEGIN PRIVATE KEY" in v or v.startswith("ya29.") or "iam.gserviceaccount.com" in v)), k
    assert "BEGIN PRIVATE KEY" not in s and "private_key" not in s
    assert "secret:videomk/qa/pay/other-*" in json.dumps(synth(google_secret_name="videomk/qa/pay/other"))
    assert "videomk/prod/pay/google" in json.dumps(synth("prod"))


def test_the_push_route_is_public_and_throttled_and_the_owner_route_needs_the_sign_in(synth):
    t = synth()
    routes = {v["Properties"]["RouteKey"]: v["Properties"] for v in of(t, "AWS::ApiGatewayV2::Route").values()}
    assert routes["POST /purchases/webhooks/google"].get("AuthorizationType", "NONE") == "NONE"   # the push's OIDC token is the credential, checked in the function
    assert routes["POST /users/{user_id}/purchases/google/{action}"]["AuthorizationType"] == "JWT"
    st = next(iter(of(t, "AWS::ApiGatewayV2::Stage").values()))
    assert st["Properties"]["RouteSettings"]["POST /purchases/webhooks/google"]["ThrottlingRateLimit"] <= 25
    deps = set(st.get("DependsOn") or [])
    assert [k for k, r in of(t, "AWS::ApiGatewayV2::Route").items() if r["Properties"]["RouteKey"] == "POST /purchases/webhooks/google"][0] in deps
    assert fn(t, "ghook")["Properties"]["ReservedConcurrentExecutions"] == 5 and fn(t, "gapi")["Properties"]["ReservedConcurrentExecutions"] == 10
    assert fn(t, "ghook")["Properties"]["FunctionName"] == "videomk-qa-pay-ghook" and fn(t, "gapi")["Properties"]["Handler"] == "pay_google_api.handler"


def test_the_google_alarms_exist_and_every_alarm_still_tells_the_topic(synth):
    t = synth(alert_email="owner@example.org")
    alarms = of(t, "AWS::CloudWatch::Alarm")
    assert all(a["Properties"].get("AlarmActions") for a in alarms.values())
    for name in ("GoogleEventFailedAlarm", "GoogleHookErrorsAlarm", "GooglePushRejectedAlarm", "GoogleRefundsAlarm", "GoogleApiErrorsAlarm"):
        assert [k for k in alarms if k.startswith(name)], name


def test_the_stack_outputs_say_what_the_secret_holds_and_where_the_push_goes(synth):
    t = synth()
    out = t["Outputs"]
    assert "GoogleWebhookUrl" in out and "/purchases/webhooks/google" in json.dumps(out["GoogleWebhookUrl"]["Value"])
    desc = out["GoogleSecretName"]["Description"]
    for field in ("service_account", "package_name", "push_audience", "push_email", "link_key"):
        assert field in desc


def test_the_main_stack_was_not_touched_by_this_slice():
    """No resource may be added to the main stack: the pay stack is separate. The main stack's own files are the ones the guards read (tests/test_plans_cdk.py, tests/test_grace_cdk_r264.py, run with this file)."""
    src = open(os.path.join(ROOT, "pay_stack.py")).read()
    assert "videomk_stack" not in src and "Fn::ImportValue" not in src and "export_name" not in src


def test_r551_the_expiry_sweep_runs_every_thirty_minutes_on_the_reconcile_function_and_its_alarm_tells_the_topic(synth):
    t = synth()
    rules = [r for r in of(t, "AWS::Events::Rule").values() if "rate(30 minutes)" in json.dumps(r["Properties"].get("ScheduleExpression"))]
    assert len(rules) == 1
    target = rules[0]["Properties"]["Targets"][0]
    assert json.loads(target["Input"]) == {"mode": "expiry_sweep"} and "ReconcileFn" in json.dumps(target["Arn"])
    alarm = [a for a in of(t, "AWS::CloudWatch::Alarm").values() if a["Properties"].get("MetricName") == "ExpiryCheckUnreachable"]
    assert len(alarm) == 1 and alarm[0]["Properties"].get("AlarmActions")
    envs = [f["Properties"]["Environment"]["Variables"] for f in of(t, "AWS::Lambda::Function").values()]
    assert all(e.get("PLANS_NEVER_ZERO_DEFAULT") == "1" for e in envs if "PLANS_ENABLED" in e)
