#!/usr/bin/env python3
"""Build ledger rows (R262, docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md "Backfill") for the videos a stage already has, so an account's usage page is not empty on the day the ledger goes live.

  AWS_PROFILE=qa python backend/scripts/ledger_backfill.py                       # DRY RUN (the default): counts only, writes nothing
  AWS_PROFILE=qa python backend/scripts/ledger_backfill.py --user <sub>          # dry run for one account
  AWS_PROFILE=qa python backend/scripts/ledger_backfill.py --apply               # writes the rows (prod asks you to type prod)

NOT RUN by the build that wrote it. It reads the videos table (user, id, created_at, status, credits_charged, charge, refunded, kept_credits, credit_scale, cancelled_at, failed_at, duration_s) and NOTHING else of a
video: never the prompt, the title or any media. One transaction per video: the charge row, its once-only pointer, the return row (when the video was refunded: a failed, rejected or cancelled one) with its pointer,
and the day counters. Idempotent: a video whose pointer already exists is skipped, so a second run, or a run after the live ledger wrote the same video, changes nothing. Rows older than the retention (25 months) are not written.
Honest about what it cannot know: no price lines (the receipt says it is not itemised), no balance after, no buckets; the return of a failed video is dated at its failure time when the row has one, else at its creation; grants and
expiries before the ledger are not rebuilt (their buckets were deleted by TTL). Every row is marked `backfilled`. An account with `charge` empty and credits above 0 was an unlimited account: its rows say `charged 0, would_cost N`.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lambdas"))

from common import ledger  # noqa: E402

FIELDS = "video_id, user_id, created_at, #s, credits_charged, charge, refunded, kept_credits, credit_scale, cancelled_at, failed_at, duration_s, retries, pricing_model"


def _epoch(v: Any, default: float) -> float:
    if v is None or v == "":
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.strptime(str(v), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return default


def build(item: Dict[str, Any], now: float, table_name: str = "WALLET") -> Optional[Tuple[List[Dict[str, Any]], Dict[str, Any]]]:
    """(the transaction items of one video, a small report) or None when there is nothing to write (no credits, too old). Pure: no AWS."""
    user, vid = str(item.get("user_id") or ""), str(item.get("video_id") or "")
    credits = int(item.get("credits_charged") or 0)
    if not user or not vid or credits <= 0:
        return None
    os.environ.setdefault("WALLET_TABLE", table_name)
    at = _epoch(item.get("created_at"), now)
    if ledger._ttl(at) <= now:   # older than the retention: it would be removed at once
        return None
    scale = int(item.get("credit_scale") or 1)
    retries = int(item.get("retries") or 0)
    unlimited = str(item.get("charge") or "") in ("", "[]")
    status = str(item.get("status") or "")
    refunded = bool(item.get("refunded"))
    mid = f"c-{vid}" + (f"-r{retries}" if retries else "")
    sk = ledger.row_sk(int(at * 1000), mid)
    day = time.strftime("%Y-%m-%d", time.gmtime(at))
    minutes = int(-(-float(item.get("duration_s") or 0) // 60)) if item.get("duration_s") else 0
    row: Dict[str, Any] = {"user_id": user, "sk": sk, "mid": mid, "type": "charge", "subject": "video", "at": int(at), "at_ms": int(at * 1000), "day": day, "credits": 0 if unlimited else -credits, "committed": credits,
                           "scale": scale, "video_id": vid, "backfilled": True, "ttl": ledger._ttl(at),
                           "status": "not_charged" if unlimited else ("done" if status == "COMPLETE" else "making")}
    if minutes:
        row["minutes"] = minutes
    if unlimited:
        row["would_cost"] = credits
    items: List[Dict[str, Any]] = [{"Put": {"TableName": ledger._tn(), "Item": row}}, ledger._pointer_put(user, mid, sk, at)]
    adds: Dict[str, Dict[str, Any]] = {day: {("would" if unlimited else "used"): credits, ("w_video" if unlimited else "u_video"): credits, "videos": 1, "minutes": minutes}}
    returned = 0
    if refunded and not unlimited:
        returned = max(0, credits - int(item.get("kept_credits") or 0))
        reason = {"CANCELLED": "cancelled", "REJECTED": "refused"}.get(status, "failed")
        rat = _epoch(item.get("cancelled_at") or item.get("failed_at"), at)
        rmid = f"r-{mid}"
        rsk = ledger.row_sk(int(rat * 1000), rmid)
        rday = time.strftime("%Y-%m-%d", time.gmtime(rat))
        row.update({"returned": returned, "returned_at": int(rat), "reason": reason, "rets": [{"mid": rmid, "at": int(rat), "credits": returned, "reason": reason}],
                    "status": ledger.status_after(reason, returned, credits, row["status"])})
        ret = {"user_id": user, "sk": rsk, "mid": rmid, "type": "return", "subject": "video", "at": int(rat), "at_ms": int(rat * 1000), "day": rday, "credits": returned, "scale": scale, "reason": reason, "ref": mid,
               "attached": True, "video_id": vid, "backfilled": True, "ttl": ledger._ttl(rat)}
        items += [{"Put": {"TableName": ledger._tn(), "Item": ret}}, ledger._pointer_put(user, rmid, rsk, rat)]
        radd = adds.setdefault(rday, {})
        radd["returned"], radd["r_video"] = radd.get("returned", 0) + returned, radd.get("r_video", 0) + returned
        if returned >= credits:   # the whole video came back: it was never a video made (neither the video nor its minutes count)
            adds[day]["videos"], adds[day]["minutes"] = 0, 0
    for d, add in adds.items():   # one Update per day item: a transaction cannot touch an item twice, and the charge day and the return day may be the same
        di = ledger._day_item(user, d, scale, at, add)
        if di:
            items.append(di)
    return items, {"user": user, "credits": credits, "returned": returned, "unlimited": unlimited}


def run(wallet_table: Any, videos_table: Any, apply: bool, user: Optional[str] = None, now: Optional[float] = None, out=print) -> Dict[str, Any]:
    """Scan the videos table (projection only), build and (with `apply`) write. Returns the counts."""
    from botocore.exceptions import ClientError
    now = time.time() if now is None else now
    os.environ["WALLET_TABLE"] = wallet_table.name
    kw: Dict[str, Any] = {"ProjectionExpression": FIELDS, "ExpressionAttributeNames": {"#s": "status"}}
    if user:
        from boto3.dynamodb.conditions import Attr
        kw["FilterExpression"] = Attr("user_id").eq(user)
    counts = {"videos_seen": 0, "to_write": 0, "written": 0, "already_there": 0, "skipped": 0, "credits": 0, "returned": 0, "users": 0}
    seen_users = set()
    key = None
    while True:
        res = videos_table.scan(**kw, **({"ExclusiveStartKey": key} if key else {}))
        for item in res.get("Items", []):
            counts["videos_seen"] += 1
            built = build(item, now, wallet_table.name)
            if built is None:
                counts["skipped"] += 1
                continue
            items, rep = built
            counts["to_write"] += 1
            counts["credits"] += rep["credits"]
            counts["returned"] += rep["returned"]
            seen_users.add(rep["user"])
            if not apply:
                continue
            try:
                wallet_table.meta.client.transact_write_items(TransactItems=items)
                counts["written"] += 1
            except ClientError as e:
                if e.response.get("Error", {}).get("Code") not in ("TransactionCanceledException", "ConditionalCheckFailedException"):
                    raise
                counts["already_there"] += 1   # the pointer exists: this video is already in the ledger
        key = res.get("LastEvaluatedKey")
        if not key:
            break
    counts["users"] = len(seen_users)
    out(json.dumps({"mode": "APPLY" if apply else "DRY RUN (nothing written)", **counts}, indent=2))
    return counts


def main() -> None:
    import boto3
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--user", help="only this account (Cognito sub)")
    ap.add_argument("--apply", action="store_true", help="write the rows (default: dry run)")
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "stages.json")))[a.stage]
    if a.apply and a.stage == "prod" and input("This writes PRODUCTION ledger rows. Type 'prod': ") != "prod":
        sys.exit("cancelled")
    session = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
    names = [t for page in session.client("dynamodb").get_paginator("list_tables").paginate() for t in page["TableNames"] if t.startswith(f"videomk-{a.stage}-")]
    pick = {}
    for key, part in (("wallet", "WalletTable"), ("videos", "VideosTable")):
        got = [t for t in names if part in t]
        if len(got) != 1:
            sys.exit(f"expected one {part} for stage {a.stage}, found {got}")
        pick[key] = got[0]
    ddb = session.resource("dynamodb")
    run(ddb.Table(pick["wallet"]), ddb.Table(pick["videos"]), a.apply, a.user)


if __name__ == "__main__":
    main()
