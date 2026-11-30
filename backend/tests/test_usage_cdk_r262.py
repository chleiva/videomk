"""R262 on the infrastructure: the usage API is ONE greedy API Gateway child (`usage/{proxy+}`), GET only, Cognito, served by the EXISTING wallet function: no new function, role, table or index; the wallet function may only READ
the videos table (the title join). The main stack is near CloudFormation's 500 resources: what this adds is pinned here (the whole-stack guard is tests/test_plans_cdk.py). Real synth of the main stack."""
import json

import pytest

from tests.test_plans_cdk import WRITES, can, fn, of, statements, synth, table_id  # noqa: F401  (synth is a fixture)


def methods_of(t, resource_part):
    return {m["Properties"]["HttpMethod"]: m["Properties"] for m in of(t, "AWS::ApiGateway::Method").values() if resource_part in json.dumps(m["Properties"].get("ResourceId", ""))}


def test_the_usage_route_is_one_greedy_child_get_only_with_cognito_and_cors(synth):  # noqa: F811
    t = synth()
    res = {r["Properties"]["PathPart"]: k for k, r in of(t, "AWS::ApiGateway::Resource").items()}
    assert "usage" in res and "{proxy+}" in res
    proxy = of(t, "AWS::ApiGateway::Resource")[res["{proxy+}"]]["Properties"]
    assert proxy["ParentId"] == {"Ref": res["usage"]}
    usage = of(t, "AWS::ApiGateway::Resource")[res["usage"]]["Properties"]
    assert "usersuserid" in usage["ParentId"]["Ref"].lower()    # under /users/{user_id}
    m = methods_of(t, res["{proxy+}"])
    assert sorted(m) == ["GET", "OPTIONS"]
    assert m["GET"]["AuthorizationType"] == "COGNITO_USER_POOLS"
    wallet_logical = next(k for k, v in of(t, "AWS::Lambda::Function").items() if v["Properties"].get("FunctionName") == "wallet_api")
    assert wallet_logical in json.dumps(m["GET"]["Integration"]["Uri"])   # the wallet function answers it


def test_it_adds_no_function_role_table_or_index(synth):  # noqa: F811
    t = synth()
    assert not [k for k, v in of(t, "AWS::Lambda::Function").items() if "usage" in str(v["Properties"].get("FunctionName", "")).lower()]
    assert not [k for k in of(t, "AWS::DynamoDB::Table") if "Usage" in k and "Ledger" in k]
    wallet = of(t, "AWS::DynamoDB::Table")[table_id(t, "WalletTable")]["Properties"]
    assert not wallet.get("GlobalSecondaryIndexes") and wallet["TimeToLiveSpecification"]["AttributeName"] == "ttl" and wallet["TimeToLiveSpecification"]["Enabled"] is True   # the ledger's retention is the existing TTL


def test_the_wallet_function_can_only_read_the_videos_table_and_still_writes_the_wallet(synth):  # noqa: F811
    t = synth()
    v = table_id(t, "VideosTable")
    assert can(t, "wallet_api", "dynamodb:BatchGetItem", v)
    assert not any(can(t, "wallet_api", a, v) for a in WRITES + ("dynamodb:Query", "dynamodb:Scan"))   # by id only: it cannot list or scan anybody's videos
    assert can(t, "wallet_api", "dynamodb:UpdateItem", table_id(t, "WalletTable"))
    assert not [a for s in statements(t, "wallet_api") for a in s["actions"] if a.startswith(("s3:", "sns:", "states:", "bedrock:", "cognito"))]   # nothing new beyond what it had (no export in this slice)
    assert fn(t, "wallet_api")["Properties"]["Environment"]["Variables"]["VIDEOS_TABLE"]
