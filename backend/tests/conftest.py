import os
import sys

import boto3
import pytest
from moto import mock_aws

from tests.evidence_plugin import pytest_addoption, pytest_sessionstart, pytest_terminal_summary  # noqa: F401  (opt-in test-evidence record)

ROOT = os.path.join(os.path.dirname(__file__), "..", "lambdas")
sys.path.insert(0, os.path.abspath(ROOT))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
os.environ.setdefault("CLIP_RETRY", "0")   # the clip retry pass calls a model: tests that exercise it switch it on with their own stubs
os.environ.setdefault("CLIPS_NASA", "0")   # no network in tests
os.environ["VIDEOS_TABLE"] = "Videos"
os.environ["USAGE_TABLE"] = "Usage"
os.environ["WALLET_TABLE"] = "Wallet"
os.environ["FLAGS_TABLE"] = "Flags"
os.environ["ALLOW_UNLIMITED_ACCOUNTS"] = "1"
os.environ["STATE_MACHINE_ARN"] = "arn:aws:states:us-west-2:123456789012:stateMachine:generate_video_workflow_v2"


@pytest.fixture
def aws():
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="us-west-2")
        ddb.create_table(
            TableName="Videos",
            KeySchema=[{"AttributeName": "video_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "video_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        ddb.create_table(
            TableName="Usage",
            KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "day", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "day", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        ddb.create_table(
            TableName="Wallet",
            KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        ddb.create_table(
            TableName="Flags",
            KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield ddb


@pytest.fixture(autouse=True)
def _person_cutout_on_for_the_existing_suites(monkeypatch, request):
    """R374: the production default of `cutout_person_enabled` is the safety value (False until the model runs on the Lambda); the older suites test the feature itself, so they run with it ON. The R374 suite asks for the
    real default with the marker `real_cutout_default`."""
    if request.node.get_closest_marker("real_cutout_default"):
        return
    from common import plans
    monkeypatch.setitem(plans.KNOBS, "cutout_person_enabled", (True, "bool", None, None))


@pytest.fixture(autouse=True)
def _no_per_request_ai_state_between_tests():
    """The request handlers (launcher, request check, plan step) set process-wide per-request state on purpose: `creative_brief.use(...)` and `ai_knobs.set(...)` (a warm Lambda
    sets both on every request). In one pytest process that state outlived the test that called a handler and changed the next file's answers (test_brief_reading after
    test_documents_r408). Reset it after every test; modules not imported yet are left alone."""
    yield
    cb = sys.modules.get("common.creative_brief")
    if cb is not None:
        cb.use(None)
    knobs = sys.modules.get("common.ai_knobs")
    if knobs is not None:
        knobs.set({})
