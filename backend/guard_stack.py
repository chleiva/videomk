"""Production safety net of a stage, in a stack of its own (R265, docs/PRODUCTION_STAGE_PLAN_2026-11-30.md section 5): `videomk-<stage>-guard`.

    cdk deploy videomk-prod-guard -c stage=prod -c guard=1 [-c guardApiId=<REST API id>] [-c budgetUsd=400] [-c wafRateLimit=4000] [-c guardTrail=0]

What it holds (it reads nothing from the main stack except the API's id, and only to attach the firewall):
  * an SNS topic `videomk-<stage>-guard-alerts` with ONE e-mail subscription whose address is read at deploy time from the SSM String parameter /videomk/<stage>/alert_email
    (the address is never in the repo; the parameter is created by a person, outside the repo);
  * a monthly AWS Budget for the resources tagged stage=<stage> (the QA account also holds other projects): alerts at 50 / 80 / 100 % of the real spend and at 100 % of the forecast;
  * a regional WAF web ACL on the REST API stage: AWS known-bad-inputs and IP-reputation groups (block) and a per-IP rate rule (block). Not the "common" group: its 8 KB body rule would refuse
    a long Create request;
  * alarms the main stack does not have: API 5xx, failed generate executions, the account's Lambda concurrency at 80 % of its limit (two stages share it), Lambda throttles, and
    LEDGER_TX_FAILED (a credit movement written without its ledger row) from the four functions that move credits. Their names start with `videomk-<stage>-`, so the owner console's
    rule forwards them to its alert topic as well;
  * a CloudTrail trail of management events (the QA account has none) in a retained, versioned bucket.
No Lambda code runs in this stack. Nothing here is on the request path except the firewall.
"""
import os
from typing import Optional

from aws_cdk import CfnDynamicReference, CfnDynamicReferenceService, CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_budgets as budgets, aws_cloudtrail as cloudtrail, aws_cloudwatch as cw, aws_cloudwatch_actions as cw_actions, aws_iam as iam, aws_logs as logs, aws_s3 as s3
from aws_cdk import aws_sns as sns, aws_sns_subscriptions as subs, aws_wafv2 as waf
from constructs import Construct

import stage_names

ALERT_EMAIL_PARAM = "/videomk/{stage}/alert_email"
LEDGER_FUNCTIONS = ("VideoGenerationSFLauncher", "wallet_api", "mark_failed_handler", "mark_rejected_handler")   # the functions that call common/wallet.py


def alert_param(stage: str) -> str:
    return ALERT_EMAIL_PARAM.format(stage=stage)


class GuardStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, stage: str, api_id: Optional[str] = None, budget_usd: float = 400.0, waf_rate_limit: int = 4000, trail: bool = True,
                 lambda_concurrency_limit: int = 400, **kw) -> None:
        super().__init__(scope, cid, description=f"VideoMK {stage}: alerts topic, monthly budget, API firewall, extra alarms, CloudTrail. No customer data.", **kw)
        name = f"videomk-{stage}-guard"
        topic = sns.Topic(self, "Alerts", topic_name=f"{name}-alerts", display_name=f"VideoMK {stage} guard", enforce_ssl=True)
        topic.add_subscription(subs.EmailSubscription(CfnDynamicReference(CfnDynamicReferenceService.SSM, alert_param(stage)).to_string()))
        topic.add_to_resource_policy(iam.PolicyStatement(sid="BudgetsAndAlarmsOfThisAccount", actions=["sns:Publish"], resources=[topic.topic_arn],
                                                         principals=[iam.ServicePrincipal("budgets.amazonaws.com"), iam.ServicePrincipal("cloudwatch.amazonaws.com")],
                                                         conditions={"StringEquals": {"aws:SourceAccount": self.account}}))
        action = cw_actions.SnsAction(topic)

        # ---- the monthly budget of this stage (tag stage=<stage> must be an active cost allocation tag: Billing, Cost allocation tags)
        def note(kind: str, pct: int) -> budgets.CfnBudget.NotificationWithSubscribersProperty:
            return budgets.CfnBudget.NotificationWithSubscribersProperty(
                notification=budgets.CfnBudget.NotificationProperty(notification_type=kind, comparison_operator="GREATER_THAN", threshold=pct, threshold_type="PERCENTAGE"),
                subscribers=[budgets.CfnBudget.SubscriberProperty(subscription_type="SNS", address=topic.topic_arn)])
        budgets.CfnBudget(self, "MonthlyBudget", budget=budgets.CfnBudget.BudgetDataProperty(
            budget_name=f"{name}-monthly", budget_type="COST", time_unit="MONTHLY", budget_limit=budgets.CfnBudget.SpendProperty(amount=budget_usd, unit="USD"),
            cost_filters={"TagKeyValue": [f"user:stage${stage}"]}),
            notifications_with_subscribers=[note("ACTUAL", 50), note("ACTUAL", 80), note("ACTUAL", 100), note("FORECASTED", 100)])

        # ---- the firewall of the API stage
        def managed(rule_name: str, group: str, priority: int) -> waf.CfnWebACL.RuleProperty:
            return waf.CfnWebACL.RuleProperty(
                name=rule_name, priority=priority, override_action=waf.CfnWebACL.OverrideActionProperty(none={}),
                statement=waf.CfnWebACL.StatementProperty(managed_rule_group_statement=waf.CfnWebACL.ManagedRuleGroupStatementProperty(vendor_name="AWS", name=group)),
                visibility_config=waf.CfnWebACL.VisibilityConfigProperty(cloud_watch_metrics_enabled=True, sampled_requests_enabled=True, metric_name=f"{name}-{rule_name}"))
        acl = waf.CfnWebACL(
            self, "ApiAcl", name=f"{name}-api", scope="REGIONAL", default_action=waf.CfnWebACL.DefaultActionProperty(allow={}),
            visibility_config=waf.CfnWebACL.VisibilityConfigProperty(cloud_watch_metrics_enabled=True, sampled_requests_enabled=True, metric_name=f"{name}-api"),
            rules=[
                waf.CfnWebACL.RuleProperty(
                    name="RatePerIp", priority=0, action=waf.CfnWebACL.RuleActionProperty(block={}),
                    statement=waf.CfnWebACL.StatementProperty(rate_based_statement=waf.CfnWebACL.RateBasedStatementProperty(limit=waf_rate_limit, aggregate_key_type="IP", evaluation_window_sec=300)),
                    visibility_config=waf.CfnWebACL.VisibilityConfigProperty(cloud_watch_metrics_enabled=True, sampled_requests_enabled=True, metric_name=f"{name}-rate")),
                managed("KnownBadInputs", "AWSManagedRulesKnownBadInputsRuleSet", 1),
                managed("IpReputation", "AWSManagedRulesAmazonIpReputationList", 2),
            ])
        if api_id:
            waf.CfnWebACLAssociation(self, "ApiAclAssociation", web_acl_arn=acl.attr_arn, resource_arn=f"arn:aws:apigateway:{self.region}::/restapis/{api_id}/stages/prod")

        # ---- alarms
        period = Duration.minutes(5)
        ge = cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD
        quiet = cw.TreatMissingData.NOT_BREACHING
        machine_arn = f"arn:aws:states:{self.region}:{self.account}:stateMachine:{stage_names.scoped(stage, 'generate_video_workflow_v2')}"
        alarms = [
            cw.Alarm(self, "Api5xx", metric=cw.Metric(namespace="AWS/ApiGateway", metric_name="5XXError", dimensions_map={"ApiName": stage_names.api_name(stage), "Stage": "prod"}, statistic="Sum", period=period),
                     threshold=5, evaluation_periods=1, comparison_operator=ge, treat_missing_data=quiet, alarm_description="The customer API answered 5 or more server errors in 5 minutes."),
            cw.Alarm(self, "GenerateFailed", metric=cw.Metric(namespace="AWS/States", metric_name="ExecutionsFailed", dimensions_map={"StateMachineArn": machine_arn}, statistic="Sum", period=period),
                     threshold=3, evaluation_periods=1, comparison_operator=ge, treat_missing_data=quiet, alarm_description="3 or more video workflows failed in 5 minutes (each failed video is refunded by the failure handler; this is the pattern alarm)."),
            cw.Alarm(self, "LambdaConcurrency", metric=cw.Metric(namespace="AWS/Lambda", metric_name="ConcurrentExecutions", statistic="Maximum", period=period),
                     threshold=int(lambda_concurrency_limit * 0.8), evaluation_periods=2, comparison_operator=ge, treat_missing_data=quiet,
                     alarm_description="Lambda concurrency of the WHOLE account (both stages and any other project) is at 80 % of its limit: new videos start to be throttled."),
            cw.Alarm(self, "LambdaThrottles", metric=cw.Metric(namespace="AWS/Lambda", metric_name="Throttles", statistic="Sum", period=period),
                     threshold=10, evaluation_periods=1, comparison_operator=ge, treat_missing_data=quiet, alarm_description="Lambda throttled 10 or more calls in 5 minutes (account level)."),
        ]
        for base in LEDGER_FUNCTIONS:
            fname = stage_names.scoped(stage, base)
            group = logs.LogGroup.from_log_group_name(self, f"{base}Log", f"/aws/lambda/{fname}")
            logs.MetricFilter(self, f"{base}LedgerFilter", log_group=group, metric_namespace="videomk/Ledger", metric_name="LedgerTxFailed", metric_value="1",
                              filter_pattern=logs.FilterPattern.literal("LEDGER_TX_FAILED"), default_value=0)
        alarms.append(cw.Alarm(self, "LedgerTxFailed", metric=cw.Metric(namespace="videomk/Ledger", metric_name="LedgerTxFailed", statistic="Sum", period=period), threshold=1, evaluation_periods=1,
                               comparison_operator=ge, treat_missing_data=quiet,
                               alarm_description="A credit movement was written WITHOUT its ledger row (the money is right, the receipt line is missing): read the log line LEDGER_TX_FAILED and run scripts/ledger_backfill.py."))
        for a in alarms:
            a.add_alarm_action(action)

        # ---- CloudTrail (management events; the first copy in an account is free)
        if trail:
            bucket = s3.Bucket(self, "TrailBucket", block_public_access=s3.BlockPublicAccess.BLOCK_ALL, encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True, versioned=True,
                               removal_policy=RemovalPolicy.RETAIN, lifecycle_rules=[s3.LifecycleRule(expiration=Duration.days(400), noncurrent_version_expiration=Duration.days(30))])
            cloudtrail.Trail(self, "Trail", trail_name=f"{name}-trail", bucket=bucket, is_multi_region_trail=True, include_global_service_events=True, enable_file_validation=True,
                             management_events=cloudtrail.ReadWriteType.ALL)
        CfnOutput(self, "AlertTopicArn", value=topic.topic_arn)
        CfnOutput(self, "AlertEmailParameter", value=alert_param(stage), description="SSM String parameter holding the address: create it BEFORE deploying; confirm the subscription e-mail afterwards")
        CfnOutput(self, "WebAclArn", value=acl.attr_arn)
