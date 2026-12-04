"""The request guardrail (R523, docs/GUARDRAILS_DESIGN.md): one Amazon Bedrock guardrail per stage, Standard tier, through the geography's cross-Region
guardrail profile (eu.guardrail.v1:0 for eu-west-1: the text stays in eu-central-1, eu-west-1, eu-west-3 or eu-north-1).

Two resources: the guardrail (its DRAFT) and a numbered version, which is what the functions call. The policy itself (filters, strengths, the three denied
topics) is in common/guardrails.py, so code and infrastructure read the same lists. Changing the policy changes the version's description (a hash of
the policy), which makes CloudFormation publish a new version; the functions get the new number in their environment on the same deploy.
Nothing calls the guardrail until the knobs `guardrails_on` / `guardrails_output_on` (or their shadow variants) are switched on.
"""
import hashlib
import importlib.util
import json
import os
from typing import Iterable

from aws_cdk import CfnOutput, aws_bedrock as bedrock, aws_iam as iam, aws_lambda as _lambda
from constructs import Construct

# the policy lists of the runtime module, loaded by file path (stdlib only at import time) so the CDK app does not put the Lambda packages on its path
_spec = importlib.util.spec_from_file_location("videomk_guardrails_policy", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lambdas", "common", "guardrails.py"))
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)  # type: ignore[union-attr]

# the cross-Region guardrail profile of each geography, and the Regions a request may be served in (AWS docs "guardrails-cross-region-support", 4 Dec 2026)
PROFILES = {"eu": ("eu.guardrail.v1:0", ("eu-central-1", "eu-west-1", "eu-west-3", "eu-north-1")),
            "us": ("us.guardrail.v1:0", ("us-east-1", "us-east-2", "us-west-2"))}
BLOCKED_MESSAGE = "This request was stopped by the safety check."   # required by the API; never shown to anyone (the apps show our own neutral messages)


def geography(region: str) -> str:
    return "eu" if region.startswith("eu-") else "us"


def policy_hash() -> str:
    return hashlib.sha256(json.dumps({"filters": G.FILTERS, "topics": G.TOPICS}, sort_keys=True).encode()).hexdigest()[:12]


class RequestGuardrail(Construct):
    def __init__(self, scope: Construct, cid: str, *, stage: str, account: str, region: str) -> None:
        super().__init__(scope, cid)
        profile_id, self.destinations = PROFILES[geography(region)]
        self.account, self.region = account, region
        self.profile_id = profile_id
        filters = [bedrock.CfnGuardrail.ContentFilterConfigProperty(
            type=t, input_strength=i, output_strength=o, input_modalities=["TEXT"], output_modalities=["TEXT"]) for t, (i, o) in G.FILTERS.items()]
        topics = [bedrock.CfnGuardrail.TopicConfigProperty(name=n, definition=v["definition"], examples=list(v["examples"]), type="DENY") for n, v in G.TOPICS.items()]
        self.guardrail = bedrock.CfnGuardrail(
            self, "Guardrail", name=f"videomk-{stage}-requests", description="VideoMK request and script safety (R523): content filters and three denied topics",
            blocked_input_messaging=BLOCKED_MESSAGE, blocked_outputs_messaging=BLOCKED_MESSAGE,
            cross_region_config=bedrock.CfnGuardrail.GuardrailCrossRegionConfigProperty(guardrail_profile_arn=f"arn:aws:bedrock:{region}:{account}:guardrail-profile/{profile_id}"),
            content_policy_config=bedrock.CfnGuardrail.ContentPolicyConfigProperty(filters_config=filters, content_filters_tier_config=bedrock.CfnGuardrail.ContentFiltersTierConfigProperty(tier_name="STANDARD")),
            topic_policy_config=bedrock.CfnGuardrail.TopicPolicyConfigProperty(topics_config=topics, topics_tier_config=bedrock.CfnGuardrail.TopicsTierConfigProperty(tier_name="STANDARD")),
        )
        self.version = bedrock.CfnGuardrailVersion(self, "Version", guardrail_identifier=self.guardrail.attr_guardrail_id, description=f"policy {policy_hash()}")
        self.env = {"GUARDRAIL_ID": self.guardrail.attr_guardrail_id, "GUARDRAIL_VERSION": self.version.attr_version}
        CfnOutput(self, "GuardrailId", value=self.guardrail.attr_guardrail_id)
        CfnOutput(self, "GuardrailVersion", value=self.version.attr_version)

    def grant(self, fns: Iterable[_lambda.Function]) -> None:
        """The environment, and the one right in ONE managed policy attached to every role that screens (bedrock:ApplyGuardrail on this guardrail and on the
        profile in each Region it may be served in). A managed policy, not inline statements: the launcher's inline policy is at its size limit, and one more
        statement spilled it into a CDK overflow policy (a resource per role, and other tests read only the inline policies)."""
        fns = list(fns)
        for fn in fns:
            for k, v in self.env.items():
                fn.add_environment(k, v)
        self.policy = iam.ManagedPolicy(self, "ApplyPolicy", description="R523: apply the request guardrail (docs/GUARDRAILS_DESIGN.md)",
                                        statements=[statement(self.account, self.region, self.guardrail.attr_guardrail_arn, self.profile_id, self.destinations)],
                                        roles=[fn.role for fn in fns if fn.role is not None])


def statement(account: str, region: str, guardrail_arn: str, profile_id: str, destinations: Iterable[str]) -> iam.PolicyStatement:
    """This guardrail, and the geography's profile in each Region it may be served in."""
    return iam.PolicyStatement(actions=["bedrock:ApplyGuardrail"], resources=[guardrail_arn] + [f"arn:aws:bedrock:{r}:{account}:guardrail-profile/{profile_id}" for r in destinations])


def grant_imported(fns: Iterable[_lambda.Function], *, account: str, region: str, guardrail_id: str, version: str) -> None:
    """For the stacks of their own (vidup, lv) that read the guardrail's id and version from the deployed launcher (main_stack_values)."""
    profile_id, dest = PROFILES[geography(region)]
    for fn in fns:
        fn.add_environment("GUARDRAIL_ID", guardrail_id)
        fn.add_environment("GUARDRAIL_VERSION", version)
        fn.add_to_role_policy(statement(account, region, f"arn:aws:bedrock:{region}:{account}:guardrail/{guardrail_id}", profile_id, dest))
