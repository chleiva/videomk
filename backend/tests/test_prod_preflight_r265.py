"""R265: scripts/prod_preflight.py is read-only and tells the truth. Tested against moto (no AWS account, no cost)."""
import json
import os
import sys

import boto3
import pytest
from moto import mock_aws

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
import prod_preflight as pp  # noqa: E402
import stage_names  # noqa: E402

CFG = stage_names.stages()["prod"]
REGION, ACCT = CFG["region"], CFG["account"]


class Spy:
    """A boto3 client factory that records every API call name: the preflight must never call a write or read a secret value."""
    def __init__(self):
        self.calls = []

    def __call__(self, service, region):
        client = boto3.client(service, region_name=region)
        spy = self

        def hook(**kw):
            spy.calls.append(kw["event_name"].split(".")[-1])
        client.meta.events.register("before-call", hook)
        return client


class FakeCf:
    """moto's CloudFormation needs a package that is not in the venv: a tiny stand-in with the two calls the preflight makes."""
    def __init__(self, stacks=None, resources=None):
        self.stacks, self.resources = stacks or {}, resources or {}

    def describe_stacks(self, StackName):
        if StackName not in self.stacks:
            raise RuntimeError("does not exist")
        return {"Stacks": [{"StackName": StackName, "StackStatus": self.stacks[StackName], "Parameters": [{"ParameterKey": "Qualifier", "ParameterValue": "hnb659fds"}]}]}

    def list_stack_resources(self, StackName):
        return {"StackResourceSummaries": self.resources.get(StackName, [])}


class FakeIdp:
    def describe_user_pool_domain(self, Domain):
        return {"DomainDescription": {}}


class Router(Spy):
    def __init__(self, **fakes):
        super().__init__()
        self.fakes = fakes

    def __call__(self, service, region):
        return self.fakes[service] if service in self.fakes else super().__call__(service, region)


@pytest.fixture(autouse=True)
def aws_env(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "x", "AWS_DEFAULT_REGION": REGION}.items():
        monkeypatch.setenv(k, v)


def status(pf, area, name_part):
    hits = [r for r in pf.results if name_part in r.name]
    assert hits, [r.name for r in pf.results]
    return hits[0].status


def make(spy=None):
    return pp.Preflight("prod", spy or Spy(), CFG)


@mock_aws
def test_parameters_are_checked_by_name_and_no_value_is_ever_read():
    spy = Spy()
    ssm, sm = boto3.client("ssm", region_name=REGION), boto3.client("secretsmanager", region_name=REGION)
    ssm.put_parameter(Name="/videomk/google_oauth_client_id", Value="SHOULD-NOT-BE-READ", Type="String")
    ssm.put_parameter(Name="/videomk/openai_api_key", Value="SHOULD-NOT-BE-READ", Type="SecureString")
    sm.create_secret(Name="/videomk/google_oauth_client_secret", SecretString="SHOULD-NOT-BE-READ")
    pf = make(spy)
    pf.parameters()
    assert status(pf, "parameters", "SSM /videomk/google_oauth_client_id") == pp.PASS
    assert status(pf, "parameters", "SSM /videomk/apple_key_id") == pp.FAIL               # missing and needed (Apple sign-in is on)
    assert status(pf, "parameters", "SSM /videomk/prod/alert_email") == pp.FAIL            # the budget and alerts need it
    assert status(pf, "parameters", "SSM /videomk/openai_api_key") == pp.PASS
    assert status(pf, "parameters", "SSM /videomk/tavily_api_key") == pp.WARN              # optional key: a warning, not a stop
    assert status(pf, "parameters", "Secret /videomk/google_oauth_client_secret") == pp.PASS
    assert status(pf, "parameters", "Secret /videomk/apple_private_key") == pp.FAIL
    assert "SHOULD-NOT-BE-READ" not in json.dumps([r.__dict__ for r in pf.results])
    assert not {"GetParameter", "GetParameters", "GetSecretValue", "GetParametersByPath"} & set(spy.calls), spy.calls


@mock_aws
def test_it_only_reads(monkeypatch):
    spy = Router(cloudformation=FakeCf({"CDKToolkit": "CREATE_COMPLETE"}), **{"cognito-idp": FakeIdp()})
    pf = make(spy)
    for fn in (pf.names_free, pf.parameters, pf.stacks, pf.bootstrap):
        pf.guard(fn.__name__, fn.__name__, fn)
    writes = [c for c in spy.calls if not c.startswith(("Describe", "List", "Get", "Head"))]
    assert not writes, writes


@mock_aws
def test_names_free_flags_a_function_that_already_has_the_stage_in_its_name():
    pf = make(Router(cloudformation=FakeCf(), **{"cognito-idp": FakeIdp()}))
    pf.names_free()
    assert status(pf, "names", "no Lambda function") == pp.PASS and status(pf, "names", "no stack of this stage exists") == pp.PASS
    iam, lam = boto3.client("iam", region_name=REGION), boto3.client("lambda", region_name=REGION)
    role = iam.create_role(RoleName="r", AssumeRolePolicyDocument="{}")["Role"]["Arn"]
    import io, zipfile
    buf = io.BytesIO()
    zipfile.ZipFile(buf, "w").writestr("a.py", "def h(e, c): pass")
    lam.create_function(FunctionName="videomk-prod-v2_plan", Runtime="python3.12", Role=role, Handler="a.h", Code={"ZipFile": buf.getvalue()})
    pf2 = make(Router(cloudformation=FakeCf(), **{"cognito-idp": FakeIdp()}))
    pf2.names_free()
    assert status(pf2, "names", "no Lambda function") == pp.WARN


@mock_aws
def test_post_checks_find_unprotected_tables_and_a_missing_stack():
    ddb = boto3.client("dynamodb", region_name=REGION)
    ddb.create_table(TableName="t-open", BillingMode="PAY_PER_REQUEST", AttributeDefinitions=[{"AttributeName": "k", "AttributeType": "S"}], KeySchema=[{"AttributeName": "k", "KeyType": "HASH"}])
    cf = FakeCf({"videomk-prod": "CREATE_COMPLETE"}, {"videomk-prod": [{"ResourceType": "AWS::DynamoDB::Table", "PhysicalResourceId": "t-open"}]})
    pf = make(Router(cloudformation=cf))
    pf.stacks()
    assert status(pf, "stacks", "videomk-prod") == pp.PASS and status(pf, "stacks", "videomk-prod-vidup") == pp.FAIL and status(pf, "stacks", "videomk-prod-clips-obs") == pp.WARN
    pf.protection()
    assert status(pf, "protection", "deletion protection on") == pp.FAIL
    ddb.update_table(TableName="t-open", DeletionProtectionEnabled=True)
    pf2 = make(Router(cloudformation=cf))
    pf2.protection()
    assert status(pf2, "protection", "deletion protection on") == pp.PASS and status(pf2, "protection", "no autoDeleteObjects") == pp.PASS
    cf.resources["videomk-prod-share"] = [{"ResourceType": "Custom::S3AutoDeleteObjects", "PhysicalResourceId": "x"}]
    pf3 = make(Router(cloudformation=cf))
    pf3.protection()
    assert status(pf3, "protection", "no autoDeleteObjects") == pp.FAIL


@mock_aws
def test_knobs_must_be_the_launch_values():
    ssm = boto3.client("ssm", region_name=REGION)
    ssm.put_parameter(Name="/videomk/prod/plans/config", Type="String", Value=json.dumps({"pricing_model": "v1", "credit_scale": 10, "ledger_on": True, "usage_api_on": True, "enforce": True, "welcome_credits": 20}))
    pf = make()
    pf.knobs()
    assert status(pf, "knobs", "pricing_model") == pp.FAIL and status(pf, "knobs", "credit_scale") == pp.PASS and status(pf, "knobs", "welcome_credits") == pp.PASS
    assert status(pf, "knobs", "require_device_proof") == pp.WARN


@mock_aws
def test_certificates_missing_is_a_failure_and_a_pending_one_is_not_enough():
    pf = make()
    pf.certificates()
    assert status(pf, "certificates", "backend.videomk.com") == pp.FAIL and status(pf, "certificates", "login.videomk.com") == pp.FAIL
    boto3.client("acm", region_name=REGION).request_certificate(DomainName="backend.videomk.com", ValidationMethod="DNS")
    pf2 = make()
    pf2.certificates()
    assert status(pf2, "certificates", "backend.videomk.com") == pp.FAIL   # PENDING_VALIDATION is not ISSUED


def test_quota_and_ses_checks_that_cannot_run_are_reported_not_hidden():
    class Boom:
        def __call__(self, service, region):
            raise RuntimeError("no network")
    pf = pp.Preflight("prod", Boom(), CFG)
    results = pf.run("pre")
    assert results and all(r.status == pp.SKIP for r in results if r.area in ("quotas", "ses", "certificates"))


def test_render_and_exit_code(capsys, monkeypatch):
    out = pp.render([pp.Result("a", "ok", pp.PASS), pp.Result("b", "bad", pp.FAIL, "why"), pp.Result("c", "meh", pp.WARN)])
    assert "1 pass, 1 warn, 1 FAIL, 0 skipped" in out and "why" in out


def test_the_stage_account_guard(monkeypatch):
    with mock_aws():
        pf = pp.Preflight("prod", Spy(), {**CFG, "account": "999999999999"})
        pf.account_matches()
        assert status(pf, "account", "credentials belong") == pp.FAIL   # moto's account is 123456789012
