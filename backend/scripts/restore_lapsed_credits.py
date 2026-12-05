#!/usr/bin/env python3
"""R552 repair (docs/RESTORE_AFTER_LAPSE_R552.md): give back the plan credits that a transient lapse took from an account whose plan is ACTIVE again in the same paid cycle (same plan, same anchor).

  AWS_PROFILE=... python backend/scripts/restore_lapsed_credits.py <email or user id> --stage qa            # DRY RUN (default): prints what would come back, writes nothing
  AWS_PROFILE=... python backend/scripts/restore_lapsed_credits.py <email or user id> --stage prod --apply  # applies (prod asks you to type 'prod', also for the dry run)

One account per run (no "all accounts" mode). Refuses when: the account has no active store plan right now; the plan record's log shows a refund or a revoke; a bucket was revoked with a reason that is not a lapse.
Buckets revoked before R552 carry no reason: this script (and only this script) accepts them, after the checks above. Never more than what was revoked (spent credits stay spent), never over the plan's cap,
never a bucket of another anchor (a new subscription gets its own bundle), never a bucket that has already ended by its own date. Idempotent: a second run finds nothing to restore.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

import boto3

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))
from boto3.dynamodb.conditions import Key  # noqa: E402
from common import entitlements, plans, wallet  # noqa: E402


def iso(v):
    return None if v is None else datetime.fromtimestamp(int(v), timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("who", help="email or user id (sub)")
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--apply", action="store_true", help="write the restore (default: dry run)")
    ap.add_argument("--assume-active", action="store_true", help="DRY RUN only: report what would come back once the plan is active again (the account is between two tokens right now)")
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "stages.json")))[a.stage]
    if a.stage == "prod" and input("This reads (and with --apply changes) PRODUCTION credits. Type 'prod': ") != "prod":
        sys.exit("cancelled")
    session = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
    boto3.setup_default_session(profile_name=cfg["profile"], region_name=cfg["region"])
    out = {o["OutputKey"]: o["OutputValue"] for o in session.client("cloudformation").describe_stacks(StackName=f"videomk-{a.stage}")["Stacks"][0]["Outputs"]}
    tables = [t for page in session.client("dynamodb").get_paginator("list_tables").paginate() for t in page["TableNames"]]
    wt = [t for t in tables if t.startswith(f"videomk-{a.stage}-WalletTable")]
    et = [t for t in tables if t.startswith(f"videomk-{a.stage}-") and "EntitlementsTable" in t]
    if len(wt) != 1 or len(et) != 1:
        sys.exit(f"expected one wallet and one entitlements table for stage {a.stage}, found {wt} {et}")
    os.environ.update({"WALLET_TABLE": wt[0], "ENTITLEMENTS_TABLE": et[0], "PLANS_ENABLED": "1", "PLANS_CONFIG_PARAM": f"/videomk/{a.stage}/plans/config", "PLANS_NEVER_ZERO_DEFAULT": "1"})
    uid = a.who
    if "@" in a.who:
        users = session.client("cognito-idp").list_users(UserPoolId=out["UserPoolId"], Filter=f'email = "{a.who}"')["Users"]
        if not users:
            sys.exit(f"no account with email {a.who} in {a.stage}")
        uid = next(x["Value"] for x in users[0]["Attributes"] if x["Name"] == "sub")
    now = time.time()
    rec = entitlements.get(uid)
    if not rec:
        sys.exit("no plan record: nothing to restore")
    ent = entitlements.evaluate(rec, now=now)
    print(f"plan record: plan={rec.get('plan')} state={rec.get('state')} source={rec.get('source')} env={rec.get('env')} anchor={iso(rec.get('anchor'))} period {iso(rec.get('period_start'))} .. {iso(rec.get('period_end'))} renews={rec.get('renews')}")
    for e in rec.get("log") or []:
        print(f"  log {iso(e['at'])} {e['action']} by {e.get('by')}")
    if a.assume_active and a.apply:
        sys.exit("--assume-active is for the dry run only")
    if a.assume_active:
        ent = {**ent, "plan": rec["plan"], "anchor": rec.get("anchor"), "grants_credits": True, "source": rec.get("source")}
    if not ent["grants_credits"] or ent["source"] not in ("google", "apple", "web"):
        sys.exit(f"REFUSED: the plan is not an active store plan now (effective plan {ent['plan']}, state {ent['state']}, source {ent['source']})")
    if any(str(e.get("action")) in ("refunded", "revoked") for e in rec.get("log") or []):
        sys.exit("REFUSED: the plan's log shows a refund or a revoke: credits removed for those are never restored by this script")
    p = plans.PLANS[ent["plan"]]
    buckets = [b for b in wallet._table().query(KeyConditionExpression=Key("user_id").eq(uid) & Key("sk").begins_with("B#"), ConsistentRead=True)["Items"] if b.get("kind") == "plan"]
    for b in buckets:
        print(f"  bucket {b['sk']}: granted={b.get('granted')} remaining={b.get('remaining')} revoked={b.get('revoked')} revoked_at={iso(b.get('revoked_at'))} why={b.get('revoked_why')} ends={iso(b.get('expires_at'))}")
    if any(b.get("revoked_why") not in (None, "lapse") for b in buckets if int(b.get("revoked") or 0) > 0):
        sys.exit("REFUSED: a bucket was revoked for a refund-type reason")
    before = sum(int(b["remaining"]) for b in buckets if int(b["remaining"]) > 0 and int(b["expires_at"]) > now)
    would = wallet.restore_lapsed_plan_credits(uid, p, int(ent["anchor"]), now=now, only_untagged=True, dry=True)
    print(f"plan credits live now: {before}; would restore: {would}")
    if not a.apply:
        print("DRY RUN: nothing written (add --apply)")
        return
    back = wallet.restore_lapsed_plan_credits(uid, p, int(ent["anchor"]), now=now, only_untagged=True)
    live = sum(int(b["remaining"]) for b in wallet._live_buckets(uid, now) if b["kind"] == "plan")
    print(f"APPLIED: restored {back}; plan credits now {live}")


if __name__ == "__main__":
    main()
