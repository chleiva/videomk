"""R403: the alarm action of a stage (the SNS topic of the guard stack) attached to the alarms of the other stacks WITHOUT creating anything.

The topic `videomk-<stage>-guard-alerts` belongs to the guard stack (guard_stack.py). Its ARN is in stages.json (`alertTopicArn`) and is imported with `sns.Topic.from_topic_arn`:
no resource, no export, no cross-stack reference, so no cycle with the guard stack and no extra resource in the main stack. An alarm action is a property of the alarm
(`AlarmActions`); the topic's own policy already lets CloudWatch alarms of the account publish (guard_stack.py, BudgetsAndAlarmsOfThisAccount).

A stage with no `alertTopicArn` (qa: it has no guard stack and no topic) is left exactly as it was: no action.

Usage, first line after `super().__init__` of a stack that owns alarms:   alarm_actions.attach(self, stage)
It is a CDK Aspect, so an alarm added to the stack later is covered too. Alarms that already have an action of their own (pay_stack, admin_stack) are not in these stacks.
"""
from typing import Optional

import jsii
from aws_cdk import Aspects, IAspect, aws_cloudwatch as cw, aws_cloudwatch_actions as cw_actions, aws_sns as sns
from constructs import Construct, IConstruct

import stage_names


def topic_arn(stage: Optional[str]) -> Optional[str]:
    return (stage_names.stages().get(stage or "") or {}).get("alertTopicArn") or None


@jsii.implements(IAspect)
class _AlarmAction:
    def __init__(self, scope: Construct, arn: str) -> None:
        self._topic = sns.Topic.from_topic_arn(scope, "GuardAlertsImported", arn)   # imported: not a CloudFormation resource
        self._action = cw_actions.SnsAction(self._topic)

    def visit(self, node: IConstruct) -> None:
        if isinstance(node, cw.Alarm):
            node.add_alarm_action(self._action)


def attach(scope: Construct, stage: Optional[str]) -> bool:
    arn = topic_arn(stage)
    if not arn:
        return False
    Aspects.of(scope).add(_AlarmAction(scope, arn))
    return True
