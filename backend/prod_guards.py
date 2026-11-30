"""Aspects that harden a production-like stage without touching the constructs (R265). Applied by app.py where stages.json says `"deletionProtection": true` (prod; never qa).

DeletionProtect: every DynamoDB table whose removal policy is RETAIN also gets DeletionProtectionEnabled, so `delete-table` (console, CLI, a stack update that would remove the
resource) is refused until a person switches it off on purpose. Tables that are meant to disappear with the stack (DESTROY) are left alone.
"""
import aws_cdk as cdk
import jsii
from aws_cdk import aws_dynamodb as dynamodb


@jsii.implements(cdk.IAspect)
class DeletionProtect:
    def visit(self, node) -> None:
        if isinstance(node, dynamodb.CfnTable) and node.cfn_options.deletion_policy == cdk.CfnDeletionPolicy.RETAIN:
            node.deletion_protection_enabled = True
