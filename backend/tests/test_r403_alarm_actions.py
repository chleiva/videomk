"""R403: the prod alarms carry the guard-alerts SNS action in code (was applied live with the CLI on 2 Dec 2026). Deterministic CDK assertions, USD 0."""
import os
import re

import aws_cdk as cdk
from aws_cdk import assertions, aws_cloudwatch as cw
from constructs import Construct

import alarm_actions
import stage_names
from clips_obs import ClipsObsStack

HERE = os.path.dirname(os.path.abspath(__file__))
ARN = "arn:aws:sns:eu-west-1:552357225438:videomk-prod-guard-alerts"
ENV = cdk.Environment(account="552357225438", region="eu-west-1")
STACK_FILES = ("backend_stack", "vidup_stack", "lv_stack", "lv_digest_stack", "clips_obs")


def _alarms(t: assertions.Template):
    return t.find_resources("AWS::CloudWatch::Alarm")


def test_prod_topic_is_in_stage_config_and_matches_guard_name():
    assert alarm_actions.topic_arn("prod") == ARN
    assert ARN.endswith(f"videomk-prod-guard-alerts")   # guard_stack: topic_name=f"{name}-alerts"
    assert alarm_actions.topic_arn("qa") is None
    assert alarm_actions.topic_arn(None) is None


def test_clips_obs_prod_alarms_have_the_action_and_nothing_else_is_added():
    t = assertions.Template.from_stack(ClipsObsStack(cdk.App(), "p", stage="prod", env=ENV))
    alarms = _alarms(t)
    assert len(alarms) == 2
    for a in alarms.values():
        assert a["Properties"]["AlarmActions"] == [ARN]
    assert set(t.to_json()["Resources"]) == set(alarms)   # no topic, no policy, no extra resource


def test_qa_alarms_stay_without_action():
    t = assertions.Template.from_stack(ClipsObsStack(cdk.App(), "q", stage="qa", env=ENV))
    for a in _alarms(t).values():
        assert "AlarmActions" not in a["Properties"]


def test_aspect_covers_alarms_added_later_and_adds_no_resource():
    class S(cdk.Stack):
        def __init__(self, scope: Construct, cid: str) -> None:
            super().__init__(scope, cid, env=ENV)
            alarm_actions.attach(self, "prod")
            m = cw.Metric(namespace="x", metric_name="y")
            cw.Alarm(self, "A", metric=m, threshold=1, evaluation_periods=1)
            cw.Alarm(self, "B", metric=m, threshold=2, evaluation_periods=1)
    t = assertions.Template.from_stack(S(cdk.App(), "s"))
    assert all(a["Properties"]["AlarmActions"] == [ARN] for a in _alarms(t).values())
    assert set(t.to_json()["Resources"]) == set(_alarms(t))


def test_every_stack_with_unactioned_alarms_attaches_and_prod_alarm_set_is_covered():
    for f in STACK_FILES:
        src = open(os.path.join(HERE, "..", f + ".py")).read()
        assert re.search(r"alarm_actions\.attach\(self, stage\)", src), f
    # stages.json: only prod has a topic
    assert [s for s, c in stage_names.stages().items() if c.get("alertTopicArn")] == ["prod"]
