"""The pay stack after Apple (R282): what was added (only with `-c payApple=1`), least privilege of the two new functions, the one secret read by name, the layer that holds the only dependency, the public
notification route, throttle, alarms, and that the main stack was not touched. Synthesised, nothing deployed."""
import json
import os

import pytest

from tests.test_pay_cdk_r279 import actions, fn, of, statements, synth  # noqa: F401  (synth is the fixture)

SLICE2_RESOURCES = 65   # docs/PAYMENTS_SLICE2_2026-11-30.md section 1
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture(scope="module")
def layer(tmp_path_factory):
    d = tmp_path_factory.mktemp("apple_layer")
    (d / "python").mkdir()
    (d / "python" / "marker.txt").write_text("stands in for the built layer")
    return str(d)


@pytest.fixture
def ap(synth, layer):
    return lambda stage="qa", **kw: synth(stage, apple=True, apple_layer_dir=layer, **kw)


def count_of(t):
    return len(t["Resources"])


def test_apple_is_off_by_default_and_the_stack_is_exactly_slice_two(synth):
    t = synth()
    assert count_of(t) == SLICE2_RESOURCES and not of(t, "AWS::Lambda::LayerVersion")
    assert not [r for r in of(t, "AWS::ApiGatewayV2::Route").values() if "apple" in r["Properties"]["RouteKey"]]
    assert "APPLE_SECRET_NAME" not in json.dumps(t)


def test_apple_adds_the_functions_the_layer_the_routes_and_the_alarms_and_no_custom_resource(ap):
    t = ap()
    n = count_of(t)
    assert n == SLICE2_RESOURCES + 20 == 85, n   # reported in docs/PAYMENTS_SLICE3_2026-11-30.md
    assert len(of(t, "AWS::Lambda::Function")) == 8 and len(of(t, "AWS::Lambda::LayerVersion")) == 1 and len(of(t, "AWS::CloudWatch::Alarm")) == 20
    assert not [v for v in t["Resources"].values() if v["Type"].startswith("Custom::")] and n < 100


def test_the_layer_is_on_exactly_the_four_functions_that_check_apple_signatures(ap):
    t = ap()
    layer_id = next(iter(of(t, "AWS::Lambda::LayerVersion")))
    for short in ("ahook", "aapi", "worker", "reconcile"):
        assert {"Ref": layer_id} in fn(t, short)["Properties"]["Layers"], short
    for short in ("hook", "api", "ghook", "gapi"):
        assert "Layers" not in fn(t, short)["Properties"], short
    layer_props = next(iter(of(t, "AWS::Lambda::LayerVersion").values()))["Properties"]
    assert layer_props["CompatibleRuntimes"] == ["python3.12"] and layer_props["CompatibleArchitectures"] == ["x86_64"]
    assert all(f["Properties"]["Architectures"] == ["x86_64"] for f in of(t, "AWS::Lambda::Function").values())   # the layer is built for x86_64 (build_layer.sh)


def test_the_notification_receiver_can_only_read_the_apple_secret_and_send_to_the_queue(ap):
    t = ap()
    assert actions(t, "ahook") == {"secretsmanager:GetSecretValue", "sqs:SendMessage", "sqs:GetQueueAttributes", "sqs:GetQueueUrl"}
    secret = [s for s in statements(t, "ahook") if "secretsmanager:GetSecretValue" in s["actions"]]
    assert len(secret) == 1 and "secret:videomk/qa/pay/apple-*" in secret[0]["resources"] and "pay/stripe" not in secret[0]["resources"] and "pay/google" not in secret[0]["resources"]


def test_the_owner_function_has_no_queue_no_scan_no_delete_and_only_the_apple_secret(ap):
    t = ap()
    acts = actions(t, "aapi")
    assert not [a for a in acts if a.startswith("sqs:") or a in ("dynamodb:Scan", "dynamodb:DeleteItem", "secretsmanager:PutSecretValue", "ssm:PutParameter")]
    secrets = [s["resources"] for s in statements(t, "aapi") if "secretsmanager:GetSecretValue" in s["actions"]]
    assert len(secrets) == 1 and "pay/apple-*" in secrets[0] and "pay/stripe" not in secrets[0] and "pay/google" not in secrets[0]
    for s in statements(t, "aapi"):
        assert '"*"' not in s["resources"].replace('"Fn::Join"', "") or "log" in s["resources"].lower()
    ents = [x for x in statements(t, "aapi") if "videomk-qa-Entitlements" in x["resources"]]
    assert ents and all("dynamodb:DeleteItem" not in x["actions"] for x in ents) and not [x for x in statements(t, "aapi") if "Flags" in x["resources"]]


def test_only_the_apple_functions_the_worker_and_the_reconcile_can_read_the_apple_secret(ap):
    t = ap()
    def reads(short, name):
        return any("secretsmanager:GetSecretValue" in s["actions"] and f"pay/{name}-*" in s["resources"] for s in statements(t, short))
    for short in ("ahook", "aapi", "worker", "reconcile"):
        assert reads(short, "apple"), short
    for short in ("hook", "api", "ghook", "gapi"):
        assert not reads(short, "apple"), short
    assert not reads("ahook", "stripe") and not reads("aapi", "stripe") and not reads("ahook", "google") and not reads("aapi", "google")


def test_the_apple_secret_is_read_by_name_only_and_no_value_is_in_the_template(ap):
    t = ap()
    s = json.dumps(t)
    for short in ("ahook", "aapi", "worker", "reconcile"):
        assert fn(t, short)["Properties"]["Environment"]["Variables"]["APPLE_SECRET_NAME"] == "videomk/qa/pay/apple"
    for f in of(t, "AWS::Lambda::Function").values():
        for k, v in f["Properties"]["Environment"]["Variables"].items():
            assert not (isinstance(v, str) and ("BEGIN PRIVATE KEY" in v or "-----BEGIN" in v)), k
    assert "BEGIN PRIVATE KEY" not in s and "private_key" not in s.replace("\\\"private_key\\\"", "")   # the output description names the FIELD, never a value
    assert "secret:videomk/qa/pay/other-*" in json.dumps(ap(apple_secret_name="videomk/qa/pay/other"))
    assert "videomk/prod/pay/apple" in json.dumps(ap("prod"))


def test_qa_is_sandbox_only_and_prod_is_production_with_the_review_sandbox_rule(ap):
    qa = fn(ap(), "worker")["Properties"]["Environment"]["Variables"]
    assert qa["APPLE_ENVIRONMENT"] == "Sandbox" and "APPLE_ACCEPT_SANDBOX" not in qa
    prod = fn(ap("prod"), "worker")["Properties"]["Environment"]["Variables"]
    assert prod["APPLE_ENVIRONMENT"] == "Production" and prod["APPLE_ACCEPT_SANDBOX"] == "1"
    no_review = fn(ap("prod", apple_accept_sandbox=False), "worker")["Properties"]["Environment"]["Variables"]
    assert "APPLE_ACCEPT_SANDBOX" not in no_review
    assert fn(ap(apple_environment="Production"), "worker")["Properties"]["Environment"]["Variables"]["APPLE_ENVIRONMENT"] == "Production"
    with pytest.raises(ValueError):
        ap(apple_environment="Xcode")


def test_the_notification_route_is_public_and_throttled_and_the_owner_route_needs_the_sign_in(ap):
    t = ap()
    routes = {v["Properties"]["RouteKey"]: v["Properties"] for v in of(t, "AWS::ApiGatewayV2::Route").values()}
    assert routes["POST /purchases/webhooks/apple"].get("AuthorizationType", "NONE") == "NONE"   # Apple's signature is the credential, checked in the function
    assert routes["POST /users/{user_id}/purchases/apple/{action}"]["AuthorizationType"] == "JWT"
    st = next(iter(of(t, "AWS::ApiGatewayV2::Stage").values()))
    assert st["Properties"]["RouteSettings"]["POST /purchases/webhooks/apple"]["ThrottlingRateLimit"] <= 25
    assert [k for k, r in of(t, "AWS::ApiGatewayV2::Route").items() if r["Properties"]["RouteKey"] == "POST /purchases/webhooks/apple"][0] in set(st.get("DependsOn") or [])
    assert fn(t, "ahook")["Properties"]["ReservedConcurrentExecutions"] == 5 and fn(t, "aapi")["Properties"]["ReservedConcurrentExecutions"] == 10
    assert fn(t, "ahook")["Properties"]["FunctionName"] == "videomk-qa-pay-ahook" and fn(t, "aapi")["Properties"]["Handler"] == "pay_apple_api.handler" and fn(t, "ahook")["Properties"]["Handler"] == "pay_apple_hook.handler"


def test_the_apple_alarms_exist_and_every_alarm_still_tells_the_topic(ap):
    t = ap(alert_email="owner@example.org")
    alarms = of(t, "AWS::CloudWatch::Alarm")
    assert all(a["Properties"].get("AlarmActions") for a in alarms.values())
    for name in ("AppleEventFailedAlarm", "AppleHookErrorsAlarm", "AppleNotificationRejectedAlarm", "AppleRefundsAlarm", "AppleApiErrorsAlarm"):
        assert [k for k in alarms if k.startswith(name)], name


def test_the_outputs_say_what_the_secret_holds_and_where_apple_posts(ap):
    out = ap()["Outputs"]
    assert "/purchases/webhooks/apple" in json.dumps(out["AppleWebhookUrl"]["Value"])
    for field in ("issuer_id", "key_id", "private_key", "bundle_id", "app_apple_id"):
        assert field in out["AppleSecretName"]["Description"]


def test_without_the_built_layer_the_apple_stack_refuses_to_synthesise(synth, tmp_path):
    with pytest.raises(ValueError, match="Apple layer not built"):
        synth(apple=True, apple_layer_dir=str(tmp_path))


def test_the_google_and_stripe_parts_are_the_same_with_apple_on(synth, ap):
    off, on = synth(), ap()
    for short in ("hook", "api", "ghook", "gapi", "worker", "reconcile"):
        assert fn(off, short)["Properties"]["FunctionName"] == fn(on, short)["Properties"]["FunctionName"]
    assert actions(off, "ghook") == actions(on, "ghook") and actions(off, "hook") == actions(on, "hook")


def test_the_main_stack_was_not_touched_by_this_slice():
    """No resource may be added to the main stack: the pay stack is separate. The guards that read the main stack's own files are tests/test_plans_cdk.py and tests/test_grace_cdk_r264.py (run with this file)."""
    src = open(os.path.join(ROOT, "pay_stack.py")).read()
    assert "videomk_stack" not in src and "Fn::ImportValue" not in src and "export_name" not in src
