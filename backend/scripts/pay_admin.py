#!/usr/bin/env python3
"""Payments admin (R279, docs/PAYMENTS_SLICE1_2026-11-30.md). Needs AWS credentials for the stage's account; nothing here is reachable through the API.

  python backend/scripts/pay_admin.py catalog show [--stage qa]             the SKUs as the pay stack reads them (the parameter /videomk/<stage>/pay/catalog over the built-in default)
  python backend/scripts/pay_admin.py catalog set pro_monthly '{"active": false}'   change one SKU (checked before it is saved; live within a minute, no deploy)
  python backend/scripts/pay_admin.py status <user id> [--stage qa]          one account: its entitlement, its web subscriptions, strikes and flags (read only)
  python backend/scripts/pay_admin.py strikes [--stage qa]                   accounts flagged for review or pause (a person applies a pause: wallet_admin / safety hold)
  python backend/scripts/pay_admin.py cancel <user id> [--refund | --at-period-end] [--strike] [--apply] [--stage qa]
                                                                             end a person's WEB plan through Stripe: dry run unless --apply; --refund gives the last payment back in full and ends the
                                                                             plan now (no strike unless --strike); --at-period-end keeps it to the end of the paid period. The engine follows from Stripe's events.

The purchase switches themselves are plans knobs: `plans_admin.py config set purchases_web_on true`, and `plans_admin.py config set pay_api_base <PayApiUrl>`.
"""
import argparse
import json
import os
import sys

import boto3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from boto3.dynamodb.conditions import Attr, Key   # noqa: E402

from common import pay_catalog   # noqa: E402


def session(stage, write):
    cfg = json.load(open(os.path.join(HERE, "..", "stages.json")))[stage]
    if stage == "prod" and write and input("This changes PRODUCTION. Type 'prod': ") != "prod":
        sys.exit("cancelled")
    return boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])


def pay_table(s, stage):
    cf = s.client("cloudformation").describe_stacks(StackName=f"videomk-{stage}-pay")["Stacks"][0]["Outputs"]
    return s.resource("dynamodb").Table(next(o["OutputValue"] for o in cf if o["OutputKey"] == "PayTableName"))


def catalog_cmd(a):
    s = session(a.stage, a.verb == "set")
    ssm, name = s.client("ssm"), f"/videomk/{a.stage}/pay/catalog"
    try:
        raw = json.loads(ssm.get_parameter(Name=name)["Parameter"]["Value"] or "{}")
    except ssm.exceptions.ParameterNotFound:
        raw = {}
    if a.verb == "set":
        if not a.sku or not a.value:
            sys.exit("usage: catalog set <sku> '<json>'")
        raw.setdefault("skus", {})[a.sku] = {**(raw.get("skus", {}).get(a.sku) or {}), **json.loads(a.value)}
        cleaned = pay_catalog.clean(raw)
        if a.sku not in cleaned["skus"] or any(cleaned["skus"][a.sku].get(k) != v for k, v in json.loads(a.value).items() if k in ("active", "plan", "interval", "credits_ref")):
            sys.exit("that SKU is not valid (plan: pro or max, interval: month or year, pack: credits_ref a positive number)")
        ssm.put_parameter(Name=name, Value=json.dumps(raw), Type="String", Overwrite=True)
        print(f"{a.sku} saved on {a.stage} (live within a minute)")
    print(json.dumps(pay_catalog.clean(raw), indent=1))


def status_cmd(a):
    s = session(a.stage, False)
    t = pay_table(s, a.stage)
    items = t.query(IndexName="by_user", KeyConditionExpression=Key("gsi_user").eq(a.user))["Items"]
    for it in items:
        print(json.dumps({k: (int(v) if hasattr(v, "as_tuple") else v) for k, v in it.items() if k not in ("gsi_user", "gsi_sk")}, default=str))
    flags = t.get_item(Key={"pk": f"USR#{a.user}", "sk": "META"}).get("Item")
    print("flags:", json.dumps(flags, default=str) if flags else "none")


def strikes_cmd(a):
    s = session(a.stage, False)
    t = pay_table(s, a.stage)
    res = t.scan(FilterExpression=Attr("pk").begins_with("USR#") & (Attr("review_flag").exists() | Attr("pause_flag").exists()))
    for it in res["Items"]:
        print(it["pk"][4:], "strikes", int(it.get("strikes", 0)), "review" if it.get("review_flag") else "", "PAUSE" if it.get("pause_flag") else "")
    if not res["Items"]:
        print("nobody is flagged")


def cancel_cmd(a, *, client=None, boto_session=None):
    """End a person's WEB plan through Stripe (the engine follows from the webhook events). Dry run unless --apply."""
    from common import pay_engine, pay_stripe
    s = boto_session or session(a.stage, a.apply)
    if client is None:
        sm = s.client("secretsmanager")
        key = json.loads(sm.get_secret_value(SecretId=f"videomk/{a.stage}/pay/stripe")["SecretString"])["secret_key"]
        client = pay_stripe.StripeClient(str(key))
        pay_engine.set_resource(s.resource("dynamodb"))
        os.environ["PAY_TABLE"] = pay_table(s, a.stage).name
    try:
        res = pay_stripe.admin_cancel(client, a.user, refund=a.refund, at_period_end=a.at_period_end, strike=a.strike, apply=a.apply)
    except pay_stripe.PayError as e:
        sys.exit(f"{e.code}: nothing was changed")
    print(json.dumps(res, indent=1))
    if not a.apply:
        print("dry run: nothing was sent. Add --apply to do it.")
    else:
        print("sent to Stripe. The plan changes when Stripe's events arrive (seconds); check with: pay_admin.py status", a.user, "--stage", a.stage)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["catalog", "status", "strikes", "cancel"])
    ap.add_argument("verb_or_user", nargs="?")
    ap.add_argument("sku", nargs="?")
    ap.add_argument("value", nargs="?")
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--apply", action="store_true", help="cancel: really do it (default: show what would happen)")
    ap.add_argument("--refund", action="store_true", help="cancel: give the last payment back in full and end the plan now")
    ap.add_argument("--at-period-end", action="store_true", help="cancel: keep the plan to the end of the paid period, no renewal (not with --refund)")
    ap.add_argument("--strike", action="store_true", help="cancel --refund: count the refund as a strike against the account (default: no strike)")
    a = ap.parse_args()
    if a.command == "catalog":
        a.verb = a.verb_or_user or "show"
        catalog_cmd(a)
    elif a.command == "status":
        a.user = a.verb_or_user or sys.exit("status <user id>")
        status_cmd(a)
    elif a.command == "cancel":
        a.user = a.verb_or_user or sys.exit("cancel <user id>")
        cancel_cmd(a)
    else:
        strikes_cmd(a)


if __name__ == "__main__":
    main()
