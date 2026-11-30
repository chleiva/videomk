"""Shared fixtures of the payments tests (R279): the pay table (with its GSI), the entitlements table, plans switched on, and a fake Stripe. No network, no keys."""
import pytest

from common import entitlements, pay_catalog, pay_engine, plans

T0 = 1_800_000_000            # 2027-01-15 08:00:00 UTC
DAY = 86400
USER = "11111111-aaaa-bbbb-cccc-222222222222"
OTHER = "99999999-aaaa-bbbb-cccc-222222222222"


def create_pay_tables(ddb):
    ddb.create_table(TableName="Pay", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
                     AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}, {"AttributeName": "gsi_user", "AttributeType": "S"}, {"AttributeName": "gsi_sk", "AttributeType": "S"}],
                     GlobalSecondaryIndexes=[{"IndexName": "by_user", "KeySchema": [{"AttributeName": "gsi_user", "KeyType": "HASH"}, {"AttributeName": "gsi_sk", "KeyType": "RANGE"}], "Projection": {"ProjectionType": "ALL"}}],
                     BillingMode="PAY_PER_REQUEST")
    ddb.create_table(TableName="Entitlements", KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")


@pytest.fixture(params=[1, 10], ids=["scale1", "scale10"])
def pay(aws, monkeypatch, request):
    """Plans on as the pay stack runs them, in both ledger scales (docs 2.1: credits follow credit_scale)."""
    create_pay_tables(aws)
    for k, v in (("PLANS_ENABLED", "1"), ("ENTITLEMENTS_TABLE", "Entitlements"), ("PAY_TABLE", "Pay")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("PLANS_CONFIG_PARAM", raising=False)
    monkeypatch.delenv("PAY_CATALOG_PARAM", raising=False)
    monkeypatch.delenv("FLAGS_TABLE", raising=False)
    monkeypatch.setenv("ALLOW_UNLIMITED_ACCOUNTS", "0")
    entitlements.set_resource(aws)
    pay_engine.set_resource(aws)
    plans.set_config({"credit_scale": request.param, "free_web": True, "welcome_credits": 0, "weekly_allowance": False})
    pay_catalog.set_catalog(None)
    yield type("P", (), {"ddb": aws, "scale": request.param})()
    plans.set_config(None)
    entitlements.set_resource(None)
    pay_engine.set_resource(None)
    pay_catalog.set_catalog(None)


def upd(sku="pro_monthly", *, user=USER, sub="sub_1", start=T0, end=None, snap=None, state="active", **kw):
    interval = pay_catalog.sku(sku).get("interval", "month")
    end = end if end is not None else pay_engine_end(start, interval)
    return pay_engine.SubUpdate(channel=kw.pop("channel", "web"), store_sub=sub, user=user, sku=sku, state=state, period_start=start, period_end=end, snapshot_at=snap if snap is not None else start,
                                renews=kw.pop("renews", True), orig_start=kw.pop("orig_start", None), **kw)


def pay_engine_end(start, interval):
    return entitlements.add_months(start, 12 if interval == "year" else 1)
