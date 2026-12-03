"""3 Dec 2026: prod sends sign-up mail through Cognito's built-in sender while SES is sandboxed. The pool must not be replaced by the switch (EmailConfiguration is an in-place update)."""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


def _pool_email(**ctx):
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        from backend_stack import BackendStack
        cfg = {"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"], "userPoolSesFrom": "no-reply@videomk.com", "userPoolReplyTo": "hello@videomk.com"}
        cfg.update(ctx.pop("cfg", {}))
        app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-email-%d" % len(str(sorted(cfg.items())) + str(ctx))))
        stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg=cfg, env=cdk.Environment(account="123456789012", region="eu-west-1"))
        t = Template.from_stack(stack).to_json()
    finally:
        os.chdir(cwd)
    pools = [v for v in t["Resources"].values() if v["Type"] == "AWS::Cognito::UserPool"]
    assert len(pools) == 1
    return pools[0]["Properties"].get("EmailConfiguration")


def test_ses_stays_when_not_asked():
    assert _pool_email()["EmailSendingAccount"] == "DEVELOPER"


def test_cognito_default_from_stage_setting():
    assert _pool_email(cfg={"userPoolEmail": "cognito_default"}) in (None, {"EmailSendingAccount": "COGNITO_DEFAULT"})


def test_cognito_default_from_context():
    assert _pool_email(userPoolEmail="cognito_default") in (None, {"EmailSendingAccount": "COGNITO_DEFAULT"})


def test_prod_stage_asks_for_cognito_default_and_keeps_ses_address_for_revert():
    prod = json.load(open(os.path.join(ROOT, "stages.json")))["prod"]
    assert prod["userPoolEmail"] == "cognito_default" and prod["userPoolSesFrom"] == "no-reply@videomk.com"
