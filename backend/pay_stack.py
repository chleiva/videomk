"""The pay stack `videomk-<stage>-pay` (R279, docs/PAYMENTS_DESIGN_2026-11-30.md 3.8 and docs/PAYMENTS_SLICE1_2026-11-30.md): everything that talks to a payment provider, in a sibling stack, because the main
stack is at 483 of 500 resources on QA and 490 on prod. It adds NOTHING to the main stack and the main stack learns nothing from it: no CloudFormation export either way. The main stack's table
and parameter names come in by context (`-c payMainValues=...`) or from the deployed launcher, the way the share, vidup and long-video stacks do it; the apps learn the pay address from the knob
`pay_api_base` (set once with `plans_admin.py config set pay_api_base <ApiUrl output>`), so the main stack is untouched.

    cdk deploy videomk-<stage>-pay -c stage=<stage> -c pay=1 [-c payAlertEmail=... -c payStripeSecret=videomk/<stage>/pay/stripe -c payReturnOrigin=https://app.videomk.com]

What it holds (slice 1: Stripe on the web; slice 2, R280: Google Play, docs/PAYMENTS_SLICE2_2026-11-30.md):
  table      one single-table DynamoDB table (subscriptions, orders, event ids, links, strikes), GSI by user, TTL
  queue      a FIFO queue (group = Stripe customer: one account's events one at a time) and its dead-letter queue
  functions  hook (public webhook receiver: verifies the signature, queues; reserved concurrency 5), worker (the only writer of plans and credits; reserved 2), api (Checkout, Portal, refund; Cognito),
             reconcile (daily 03:10 UTC)
  API        its own HTTP API: GET|POST /users/{user_id}/purchases/web/{action} (Cognito JWT, same pool as the main API) and POST /purchases/webhooks/stripe (public); throttled
  Google     ghook (public receiver of the Pub/Sub push: checks Google's OIDC token, queues; reserved 5), gapi (prepare, verify, restore for the signed-in owner); the worker and the reconcile also read Play.
             Routes POST /users/{user_id}/purchases/google/{action} (Cognito) and POST /purchases/webhooks/google (public). One secret `videomk/<stage>/pay/google`, read by name at run time.
  Apple      (slice 3, R282, only with `-c payApple=1`, which needs the layer built first: `backend/layers/build_layer.sh apple_deps`) ahook (public receiver of App Store Server Notifications V2: checks the JWS chain and
             ES256 signature against Apple Root CA G3, bundle id and environment, queues; reserved 5), aapi (prepare, verify, restore for the signed-in owner); the worker and the reconcile also read the App Store.
             Routes POST /users/{user_id}/purchases/apple/{action} (Cognito) and POST /purchases/webhooks/apple (public). One secret `videomk/<stage>/pay/apple`, read by name at run time. The layer `apple_deps`
             (`cryptography`, the only dependency: the real ECDSA and X.509 checks) is attached to those four functions and to nothing else.
  alerts     an SNS topic (an email when `payAlertEmail` is given) and alarms on the dead-letter queue, failed events, worker errors, rejected signatures, reconcile mismatches, refunds, duplicates, orphans
Secrets are READ AT RUN TIME from Secrets Manager by NAME (`videomk/<stage>/pay/stripe`: {"secret_key", "webhook_secret"}); the stack only gets permission to read that one name and holds no value.
"""
import json
import os
import shutil
from typing import Any, Dict, List, Optional

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack, aws_apigatewayv2 as apigw2, aws_apigatewayv2_authorizers as authorizers, aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_cloudwatch as cw, aws_cloudwatch_actions as cw_actions, aws_dynamodb as dynamodb, aws_events as events, aws_events_targets as targets, aws_iam as iam, aws_lambda as _lambda
from aws_cdk import aws_lambda_event_sources as sources, aws_logs as logs, aws_sns as sns, aws_sns_subscriptions as subs, aws_sqs as sqs
from constructs import Construct

import stage_names

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN_KEYS = ("entitlements_table", "wallet_table", "plans_param", "customer_pool_id", "client_ids")
LAUNCHER_FUNCTION = "VideoGenerationSFLauncher"
HANDLERS = ("pay_api.py", "pay_webhook.py", "pay_worker.py", "pay_reconcile.py", "pay_google_api.py", "pay_google_hook.py", "pay_apple_api.py", "pay_apple_hook.py")
APPLE_LAYER = os.path.join(HERE, "layers", "apple_deps")
NAMESPACE = "videomk/Pay"
# R353: every table of this stack and how account deletion treats it (the main stack's deletion worker reaches it by name: `-c payTable=<PayTableName>`). tests/test_pay_cdk_r279.py fails when a table is missing here.
ACCOUNT_DELETION_COVERS = {"PayTable": "common/deletion.step_payments: rows deleted, minimal TAX# accounting records kept 7 years (TTL)"}


def main_stack_values(session: Any, stage: Optional[str] = None) -> Dict[str, Any]:
    """The main stack's names this stack needs, from the deployed launcher's settings (and the customer pool's app clients, for the token audience)."""
    env = session.client("lambda").get_function_configuration(FunctionName=stage_names.launcher(stage))["Environment"]["Variables"]
    pool = env["USER_POOL_ID"]
    clients = [c["ClientId"] for c in session.client("cognito-idp").list_user_pool_clients(UserPoolId=pool, MaxResults=20)["UserPoolClients"]]
    return {"entitlements_table": env["ENTITLEMENTS_TABLE"], "wallet_table": env["WALLET_TABLE"], "plans_param": env["PLANS_CONFIG_PARAM"], "customer_pool_id": pool, "client_ids": clients}


def bundle(out_dir: Optional[str] = None) -> str:
    """The code folder: the four handlers flat and the shared `common` package (as the video-upload stack does). Rebuilt from scratch every time, so it always matches the working tree."""
    out = out_dir or os.path.join(HERE, "build", "pay")
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(os.path.join(HERE, "lambdas", "common"), os.path.join(out, "common"), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in HANDLERS:
        shutil.copyfile(os.path.join(HERE, "lambdas", name), os.path.join(out, name))
    return out


class PayStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, stage: str, main: Dict[str, Any], web_origins: List[str], return_origin: str, is_prod: bool = False, stripe_secret_name: Optional[str] = None,
                 google_secret_name: Optional[str] = None, apple: bool = False, apple_secret_name: Optional[str] = None, apple_environment: Optional[str] = None, apple_accept_sandbox: Optional[bool] = None,
                 apple_layer_dir: Optional[str] = None, alert_email: Optional[str] = None, livemode: Optional[bool] = None, duplicate_action: str = "alert", silent_alarm: bool = False, bundle_dir: Optional[str] = None, **kw: Any) -> None:
        super().__init__(scope, cid, description=f"VideoMK payments ({stage}): Stripe webhook, checkout, worker, daily reconcile. Adds nothing to the main stack.", **kw)
        missing = [k for k in MAIN_KEYS if not main.get(k)]
        if missing:
            raise ValueError(f"the pay stack needs these names of the main stack: {', '.join(missing)}")
        if duplicate_action not in ("alert", "refund"):
            raise ValueError("duplicate_action must be alert or refund")
        keep = RemovalPolicy.RETAIN if is_prod else RemovalPolicy.DESTROY
        live = is_prod if livemode is None else livemode
        secret_name = stripe_secret_name or f"videomk/{stage}/pay/stripe"
        google_secret = google_secret_name or f"videomk/{stage}/pay/google"
        apple_secret = apple_secret_name or f"videomk/{stage}/pay/apple"
        apple_env = apple_environment or ("Production" if is_prod else "Sandbox")
        if apple_env not in ("Sandbox", "Production"):
            raise ValueError("apple_environment must be Sandbox or Production")
        accept_sandbox = is_prod if apple_accept_sandbox is None else apple_accept_sandbox   # App Review pays in the sandbox against the Release build that talks to prod (design 3.4); only a Production stage needs it
        ns = stage_names.metric_ns(stage, NAMESPACE)

        # ---- data
        table = dynamodb.Table(self, "PayTable", partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING), sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
                               billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST, time_to_live_attribute="ttl", removal_policy=keep,
                               point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(point_in_time_recovery_enabled=is_prod))
        table.add_global_secondary_index(index_name="by_user", partition_key=dynamodb.Attribute(name="gsi_user", type=dynamodb.AttributeType.STRING),
                                         sort_key=dynamodb.Attribute(name="gsi_sk", type=dynamodb.AttributeType.STRING), projection_type=dynamodb.ProjectionType.ALL)
        dlq = sqs.Queue(self, "EventsDlq", fifo=True, retention_period=Duration.days(14), encryption=sqs.QueueEncryption.SQS_MANAGED, enforce_ssl=True)
        queue = sqs.Queue(self, "EventsQueue", fifo=True, content_based_deduplication=False, visibility_timeout=Duration.seconds(360), retention_period=Duration.days(4), encryption=sqs.QueueEncryption.SQS_MANAGED,
                          enforce_ssl=True, dead_letter_queue=sqs.DeadLetterQueue(max_receive_count=5, queue=dlq))
        topic = sns.Topic(self, "PayAlerts", topic_name=f"videomk-{stage}-pay-alerts")
        if alert_email:
            topic.add_subscription(subs.EmailSubscription(alert_email))

        # ---- the names this stack is allowed to touch (all by name: no cross-stack reference)
        ent_arn = f"arn:aws:dynamodb:{self.region}:{self.account}:table/{main['entitlements_table']}"
        wal_arn = f"arn:aws:dynamodb:{self.region}:{self.account}:table/{main['wallet_table']}"
        plans_arn = f"arn:aws:ssm:{self.region}:{self.account}:parameter{main['plans_param']}"
        catalog_param = f"/videomk/{stage}/pay/catalog"
        catalog_arn = f"arn:aws:ssm:{self.region}:{self.account}:parameter{catalog_param}"
        secret_arn = f"arn:aws:secretsmanager:{self.region}:{self.account}:secret:{secret_name}-*"
        google_arn = f"arn:aws:secretsmanager:{self.region}:{self.account}:secret:{google_secret}-*"
        apple_arn = f"arn:aws:secretsmanager:{self.region}:{self.account}:secret:{apple_secret}-*"
        read_cfg = iam.PolicyStatement(actions=["ssm:GetParameter"], resources=[plans_arn, catalog_arn])
        read_secret = iam.PolicyStatement(actions=["secretsmanager:GetSecretValue"], resources=[secret_arn])
        read_google = iam.PolicyStatement(actions=["secretsmanager:GetSecretValue"], resources=[google_arn])
        read_apple = iam.PolicyStatement(actions=["secretsmanager:GetSecretValue"], resources=[apple_arn])
        pay_rw = iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query"], resources=[table.table_arn, f"{table.table_arn}/index/by_user"])
        ent_rw = iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:PutItem"], resources=[ent_arn])           # the engine's writers: set_plan, set_state (never DeleteItem: that is the deletion worker's)
        wal_rw = iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:Query", "dynamodb:PutItem", "dynamodb:UpdateItem"], resources=[wal_arn])   # grant_paid, claw_back_paid, plan credits (transactions need the item actions)
        code = _lambda.Code.from_asset(bundle(bundle_dir))
        base_env = {"PLANS_ENABLED": "1", "PAY_TABLE": table.table_name, "PLANS_CONFIG_PARAM": main["plans_param"], "PAY_CATALOG_PARAM": catalog_param, "STRIPE_SECRET_NAME": secret_name, "GOOGLE_SECRET_NAME": google_secret,
                    **({"APPLE_SECRET_NAME": apple_secret, "APPLE_ENVIRONMENT": apple_env, **({"APPLE_ACCEPT_SANDBOX": "1"} if accept_sandbox else {})} if apple else {}),
                    "HTTP_USER_AGENT": "videomk/1.0 (hello@videomk.com)", **stage_names.metric_env(stage),
                    "PLANS_PLAN_ABUSE_GUARD_DEFAULT": "0" if is_prod else "1", "PLANS_FIRST_CYCLE_WEEKLY_DEFAULT": "0" if is_prod else "1", "PLANS_NEVER_ZERO_DEFAULT": "1"}   # R548: the stage defaults of the plan-change knobs (the engine grants the credits here)
        engine_env = {"ENTITLEMENTS_TABLE": main["entitlements_table"], "WALLET_TABLE": main["wallet_table"]}   # ALLOW_UNLIMITED_ACCOUNTS and FLAGS_TABLE are NOT set: the pay stack never reads the flags table

        apple_layer = None
        if apple:
            layer_dir = apple_layer_dir or APPLE_LAYER
            if not os.path.isdir(os.path.join(layer_dir, "python")):
                raise ValueError("Apple layer not built (the Apple signature checks need `cryptography`). Run `backend/layers/build_layer.sh apple_deps` first.")
            apple_layer = _lambda.LayerVersion(self, "AppleDepsLayer", code=_lambda.Code.from_asset(layer_dir), compatible_runtimes=[_lambda.Runtime.PYTHON_3_12], compatible_architectures=[_lambda.Architecture.X86_64],
                                               description="cryptography: ES256 and X.509 chain checks of Apple's signed data (R282)")

        def make(logical: str, short: str, handler: str, *, timeout: int, memory: int, env: Dict[str, str], reserved: Optional[int], description: str, layers: Optional[List[Any]] = None) -> _lambda.Function:
            name = f"videomk-{stage}-pay-{short}"
            lg = logs.LogGroup(self, f"{logical}Logs", log_group_name=f"/aws/lambda/{name}", retention=logs.RetentionDays.ONE_MONTH, removal_policy=RemovalPolicy.DESTROY)
            return _lambda.Function(self, logical, function_name=name, runtime=_lambda.Runtime.PYTHON_3_12, architecture=_lambda.Architecture.X86_64, handler=handler, code=code, timeout=Duration.seconds(timeout),
                                    memory_size=memory, log_group=lg, reserved_concurrent_executions=reserved, environment={**base_env, **env}, description=description, layers=layers)

        hook = make("HookFn", "hook", "pay_webhook.handler", timeout=10, memory=256, reserved=5, env={"EVENT_QUEUE_URL": queue.queue_url, "EXPECT_LIVEMODE": "1" if live else "0"},
                    description="Stripe webhook receiver: verifies the signature on the raw body and queues the event (R279)")
        worker = make("WorkerFn", "worker", "pay_worker.handler", timeout=60, memory=512, reserved=2, env=engine_env, layers=[apple_layer] if apple_layer else None,
                      description="Turns a verified Stripe event into plan and credit changes through the entitlement engine (R279)")
        api_fn = make("ApiFn", "api", "pay_api.handler", timeout=20, memory=512, reserved=10, env={**engine_env, "RETURN_ORIGIN": return_origin.rstrip("/")},
                      description="Stripe Checkout, Customer Portal and the 14-day refund for the signed-in owner (R279)")
        recon = make("ReconcileFn", "reconcile", "pay_reconcile.handler", timeout=300, memory=512, reserved=1, env={**engine_env, "PAY_DUPLICATE_ACTION": duplicate_action}, layers=[apple_layer] if apple_layer else None,
                     description="Daily: re-read Stripe for every live web subscription, repair, count mismatches (R279)")
        ghook = make("GoogleHookFn", "ghook", "pay_google_hook.handler", timeout=10, memory=256, reserved=5, env={"EVENT_QUEUE_URL": queue.queue_url},
                     description="Google Play real-time notifications receiver: checks the Pub/Sub push's OIDC token and queues the message (R280)")
        gapi = make("GoogleApiFn", "gapi", "pay_google_api.handler", timeout=25, memory=512, reserved=10, env=engine_env,
                    description="Google Play purchase routes for the signed-in owner: prepare, verify, restore (R280)")
        ahook = aapi = None
        if apple:
            ahook = make("AppleHookFn", "ahook", "pay_apple_hook.handler", timeout=10, memory=256, reserved=5, env={"EVENT_QUEUE_URL": queue.queue_url}, layers=[apple_layer],
                         description="App Store Server Notifications V2 receiver: checks the JWS chain, ES256 signature, bundle id and environment, then queues the notification (R282)")
            aapi = make("AppleApiFn", "aapi", "pay_apple_api.handler", timeout=25, memory=512, reserved=10, env=engine_env, layers=[apple_layer],
                        description="Apple in-app purchase routes for the signed-in owner: prepare, verify, restore (R282)")
        for fn, statements in ((hook, [read_secret]), (worker, [pay_rw, ent_rw, wal_rw, read_cfg, read_secret, read_google] + ([read_apple] if apple else [])), (api_fn, [pay_rw, ent_rw, wal_rw, read_cfg, read_secret]),
                               (recon, [pay_rw, ent_rw, wal_rw, read_cfg, read_secret, read_google, iam.PolicyStatement(actions=["dynamodb:Scan"], resources=[table.table_arn])] + ([read_apple] if apple else [])),
                               (ghook, [read_google]), (gapi, [pay_rw, ent_rw, wal_rw, read_cfg, read_google])):
            for s in statements:
                fn.add_to_role_policy(s)
        if apple:
            for fn, statements in ((ahook, [read_apple]), (aapi, [pay_rw, ent_rw, wal_rw, read_cfg, read_apple])):
                for st in statements:
                    fn.add_to_role_policy(st)
            queue.grant_send_messages(ahook)
        queue.grant_send_messages(hook)
        queue.grant_send_messages(ghook)
        worker.add_event_source(sources.SqsEventSource(queue, batch_size=1, max_concurrency=2))   # one verified event at a time; SQS retries a failure, five tries then the dead-letter queue
        events.Rule(self, "DailyReconcile", schedule=events.Schedule.cron(minute="10", hour="3"), targets=[targets.LambdaFunction(recon, retry_attempts=1)])
        events.Rule(self, "ExpirySweep", schedule=events.Schedule.rate(Duration.minutes(30)), targets=[targets.LambdaFunction(recon, event=events.RuleTargetInput.from_object({"mode": "expiry_sweep"}), retry_attempts=0)])   # R550: re-read the store for every live subscription whose period is over (at most once an hour each); never ends a plan by the clock

        # ---- the API: owner routes (Cognito) and the public webhook, throttled
        auth = authorizers.HttpJwtAuthorizer("PayJwt", f"https://cognito-idp.{self.region}.amazonaws.com/{main['customer_pool_id']}", jwt_audience=list(main["client_ids"]))
        api = apigw2.HttpApi(self, "PayApi", api_name=f"videomk-{stage}-pay", cors_preflight=apigw2.CorsPreflightOptions(
            allow_origins=list(web_origins), allow_headers=["Content-Type", "Authorization", "X-Locale", "Accept-Language"], allow_methods=[apigw2.CorsHttpMethod.GET, apigw2.CorsHttpMethod.POST]))
        api.add_routes(path="/users/{user_id}/purchases/web/{action}", methods=[apigw2.HttpMethod.GET, apigw2.HttpMethod.POST], integration=integrations.HttpLambdaIntegration("PayApiInt", api_fn), authorizer=auth)
        hook_routes = api.add_routes(path="/purchases/webhooks/stripe", methods=[apigw2.HttpMethod.POST], integration=integrations.HttpLambdaIntegration("PayHookInt", hook))
        api.add_routes(path="/users/{user_id}/purchases/google/{action}", methods=[apigw2.HttpMethod.POST], integration=integrations.HttpLambdaIntegration("PayGoogleApiInt", gapi), authorizer=auth)
        ghook_routes = api.add_routes(path="/purchases/webhooks/google", methods=[apigw2.HttpMethod.POST], integration=integrations.HttpLambdaIntegration("PayGoogleHookInt", ghook))
        ahook_routes: List[Any] = []
        if apple:
            api.add_routes(path="/users/{user_id}/purchases/apple/{action}", methods=[apigw2.HttpMethod.POST], integration=integrations.HttpLambdaIntegration("PayAppleApiInt", aapi), authorizer=auth)
            ahook_routes = api.add_routes(path="/purchases/webhooks/apple", methods=[apigw2.HttpMethod.POST], integration=integrations.HttpLambdaIntegration("PayAppleHookInt", ahook))
        cfn_stage = api.default_stage.node.default_child
        for r in hook_routes + ghook_routes + ahook_routes:   # the stage names this route in its settings: it must be created after it (the first QA deploy failed with "Unable to find Route by key")
            cfn_stage.add_dependency(r.node.default_child)
        cfn_stage.default_route_settings = apigw2.CfnStage.RouteSettingsProperty(throttling_rate_limit=10, throttling_burst_limit=20)       # the platform's own ceiling for everything
        cfn_stage.route_settings = {"POST /purchases/webhooks/stripe": {"ThrottlingRateLimit": 25, "ThrottlingBurstLimit": 50},   # Stripe may burst; the function's own 5 concurrent slots are the second wall
                                    "POST /purchases/webhooks/google": {"ThrottlingRateLimit": 25, "ThrottlingBurstLimit": 50},
                                    **({"POST /purchases/webhooks/apple": {"ThrottlingRateLimit": 25, "ThrottlingBurstLimit": 50}} if apple else {})}

        # ---- alarms: every one tells the topic (and so the owner's email once payAlertEmail is given)
        action = cw_actions.SnsAction(topic)

        def alarm(logical: str, metric: cw.IMetric, threshold: float, description: str, *, periods: int = 1, missing_breaches: bool = False, op: cw.ComparisonOperator = cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD) -> None:
            a = cw.Alarm(self, logical, metric=metric, threshold=threshold, evaluation_periods=periods, comparison_operator=op, alarm_description=description,
                         treat_missing_data=cw.TreatMissingData.BREACHING if missing_breaches else cw.TreatMissingData.NOT_BREACHING)
            a.add_alarm_action(action)

        def m(name: str, stat: str, period: Duration, dims: Optional[Dict[str, str]] = None) -> cw.Metric:
            return cw.Metric(namespace=ns, metric_name=name, statistic=stat, period=period, dimensions_map=dims)
        web = {"channel": "web"}
        alarm("DlqAlarm", dlq.metric_approximate_number_of_messages_visible(period=Duration.minutes(5), statistic="Maximum"), 1, "A payment event is in the dead-letter queue: it failed five times. A person must look (docs/PAYMENTS_SLICE1_2026-11-30.md).")
        alarm("EventFailedAlarm", m("EventFailed", "Sum", Duration.hours(1), web), 1, "A payment event failed to process (it is retried; the dead-letter queue keeps it after five tries).")
        alarm("WorkerErrorsAlarm", worker.metric_errors(period=Duration.hours(1)), 1, "The payment worker function raised an error.")
        alarm("HookErrorsAlarm", hook.metric_errors(period=Duration.minutes(5)), 3, "The Stripe webhook receiver failed 3 or more times in 5 minutes (Stripe is retrying; its secret may be unreadable).")
        alarm("SignatureRejectedAlarm", m("WebhookRejected", "Sum", Duration.minutes(5), web), 20, "20 or more webhook calls with a bad or stale signature in 5 minutes: someone is probing the endpoint, or the signing secret is wrong.")
        alarm("ReconcileMismatchAlarm", m("ReconcileMismatch", "Sum", Duration.days(1)), 1, "The daily reconcile found a subscription or entitlement that disagreed with Stripe (it repaired it). Events may be getting lost.")
        alarm("ExpiryCheckUnreachableAlarm", m("ExpiryCheckUnreachable", "Sum", Duration.hours(1)), 1, "R550: a PAYING subscription is past its period and the store (Google, Apple or Stripe) could not be asked. Its plan and credits were KEPT; the sweep tries again in an hour. If it stays, check the store credentials and Play Console permissions.")
        alarm("ReconcileErrorsAlarm", recon.metric_errors(period=Duration.days(1)), 1, "The daily reconcile function failed.")
        alarm("RefundsAlarm", m("RefundCount", "Sum", Duration.days(1), web), 5, "5 or more refunds in a day on the web.")
        alarm("DuplicateSubscriptionAlarm", m("DuplicateSubscription", "Sum", Duration.hours(1)), 1, "One account has two live subscriptions. One must be refunded or cancelled.")
        alarm("OrphanAlarm", m("OrphanRenewal", "Sum", Duration.hours(1)), 1, "A payment arrived for an account we cannot find (deleted?). The person is still being charged: write to them.")
        gg = {"channel": "google"}
        alarm("GoogleEventFailedAlarm", m("EventFailed", "Sum", Duration.hours(1), gg), 1, "A Google Play notification failed to process (it is retried; the dead-letter queue keeps it after five tries).")
        alarm("GoogleHookErrorsAlarm", ghook.metric_errors(period=Duration.minutes(5)), 3, "The Google Play notification receiver failed 3 or more times in 5 minutes (Pub/Sub is retrying; its secret may be unreadable or Google's keys unreachable).")
        alarm("GooglePushRejectedAlarm", m("WebhookRejected", "Sum", Duration.minutes(5), gg), 20, "20 or more Google Play pushes refused (bad or missing token) in 5 minutes: someone is probing the endpoint, or the audience or service account email in the secret is wrong.")
        alarm("GoogleRefundsAlarm", m("RefundCount", "Sum", Duration.days(1), gg), 5, "5 or more Google Play refunds in a day.")
        alarm("GoogleApiErrorsAlarm", m("GoogleError", "Sum", Duration.hours(1)), 5, "5 or more failed calls to the Play Developer API in an hour: the service account may not be invited in Play Console, or Google is down.")
        if apple:
            aa = {"channel": "apple"}
            alarm("AppleEventFailedAlarm", m("EventFailed", "Sum", Duration.hours(1), aa), 1, "An App Store notification failed to process (it is retried; the dead-letter queue keeps it after five tries).")
            alarm("AppleHookErrorsAlarm", ahook.metric_errors(period=Duration.minutes(5)), 3, "The App Store notification receiver failed 3 or more times in 5 minutes (Apple retries Production ones, never Sandbox ones; its secret may be unreadable).")
            alarm("AppleNotificationRejectedAlarm", m("WebhookRejected", "Sum", Duration.minutes(5), aa), 20, "20 or more App Store notifications refused (bad signature or chain) in 5 minutes: someone is probing the endpoint.")
            alarm("AppleRefundsAlarm", m("RefundCount", "Sum", Duration.days(1), aa), 5, "5 or more App Store refunds in a day.")
            alarm("AppleApiErrorsAlarm", m("AppleError", "Sum", Duration.hours(1)), 5, "5 or more failed calls to the App Store Server API in an hour: the In-App Purchase key, key id or issuer id may be wrong, or Apple is down.")
        if silent_alarm:   # off until real traffic exists: a quiet webhook is only a sign of trouble when there are paying people
            alarm("WebhookSilentAlarm", m("WebhookReceived", "Sum", Duration.days(1), web), 1, "No Stripe webhook arrived for 7 days while there are subscriptions.", periods=7, missing_breaches=True, op=cw.ComparisonOperator.LESS_THAN_THRESHOLD)

        self.api_url = api.api_endpoint
        CfnOutput(self, "PayApiUrl", value=api.api_endpoint, description="Set the knob: plans_admin.py config set pay_api_base <this>; the Stripe webhook endpoint is <this>/purchases/webhooks/stripe")
        CfnOutput(self, "PayTableName", value=table.table_name)
        CfnOutput(self, "PayAlertsTopicArn", value=topic.topic_arn)
        CfnOutput(self, "GoogleSecretName", value=google_secret, description="Create this Secrets Manager secret: {\"service_account\": \"<key file json>\", \"package_name\": \"com.videomk.app\", \"push_audience\": \"<the push endpoint URL>\", \"push_email\": \"<push service account email>\", \"link_key\": \"<random 40+ characters>\"}")
        CfnOutput(self, "GoogleWebhookUrl", value=f"{api.api_endpoint}/purchases/webhooks/google", description="The Pub/Sub push endpoint (also the OIDC audience to put in the secret)")
        if apple:
            CfnOutput(self, "AppleSecretName", value=apple_secret, description="Create this Secrets Manager secret: {\"issuer_id\": \"<In-App Purchase key issuer id>\", \"key_id\": \"<key id>\", \"private_key\": \"<the .p8 file text>\", \"bundle_id\": \"com.videomk.app\", \"app_apple_id\": \"<numeric Apple id of the app>\"}")
            CfnOutput(self, "AppleWebhookUrl", value=f"{api.api_endpoint}/purchases/webhooks/apple", description=f"App Store Connect > App Store Server Notifications V2 URL for the {apple_env} environment of this stage")
        CfnOutput(self, "StripeSecretName", value=secret_name, description="Create this Secrets Manager secret: {\"secret_key\": \"rk_...\", \"webhook_secret\": \"whsec_...\"}")
