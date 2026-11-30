#!/usr/bin/env python3
"""R256: how many refusal marks of files (`vidbad` rows of the usage table) are NOT confirmed refusals under today's rules, counted by reason, rule version and week written. READ ONLY, counts only: no hash, no
user and no content is ever printed, and nothing is written or deleted (the code in `common/vidup.is_bad_hash` already judges an unconfirmed mark again; this only shows how big the stale set is).

  AWS_PROFILE=qa python backend/scripts/vidbad_report.py [--stage qa] [--region eu-west-1]

What the rows store: `code`, `reason` (the refusing check's category: `policy:<category>`, `moderation:<category>`, `transcript:...`; a library mark stores none), `ttl` (written + 30 days, so the week written is
read from it), and since R256 `confirmed` (true: the provider's own flag or a confirmed vision verdict) and `rule` (2). The stage is not stored: the reason's prefix says which check it was. An older row (no `confirmed`)
counts as confirmed only when its reason is `policy:<category>` (`common/vidup.mark_confirmed`).
Defaults to stage qa; the stack's usage table is found by name (`videomk-<stage>-...Usage...`)."""
import argparse
import collections
import datetime
import os
import sys

import boto3

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))


def classify(item):
    """(confirmed, label of the row's shape) for one `vidbad` row; pure, no AWS (tested)."""
    from common import vidup as V
    reason = str(item.get("reason") or "")
    kind = reason.split(":", 1)[0] if reason else "no reason (library)"
    if reason.startswith("policy:"):
        kind = "policy:<category>" if V.mark_confirmed({"reason": reason}) else reason.split(":", 1)[0] + ":" + (reason.split(":", 1)[1].split(" ")[0] if ":" in reason else "")
    elif reason.startswith("moderation:"):
        kind = "moderation:*"
    elif reason.startswith("transcript:"):
        kind = "transcript:*"
    rule = item.get("rule")
    return V.mark_confirmed(item), f"{kind} / rule {int(rule) if rule is not None else 'old'}"


def week_written(item, ttl_s=30 * 86400):
    """The ISO week the row was written in (its TTL minus the 30 days), or 'unknown'."""
    try:
        t = float(item["ttl"]) - ttl_s
        y, w, _ = datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isocalendar()
        return f"{y}-W{w:02d}"
    except (KeyError, TypeError, ValueError):
        return "unknown"


def summarise(items):
    """-> {"total", "confirmed", "unconfirmed", "by_shape": {shape: n}, "unconfirmed_by_shape": {...}, "unconfirmed_by_week": {...}}"""
    out = {"total": 0, "confirmed": 0, "unconfirmed": 0, "by_shape": collections.Counter(), "unconfirmed_by_shape": collections.Counter(), "unconfirmed_by_week": collections.Counter()}
    for it in items:
        ok, shape = classify(it)
        out["total"] += 1
        out["confirmed" if ok else "unconfirmed"] += 1
        out["by_shape"][shape] += 1
        if not ok:
            out["unconfirmed_by_shape"][shape] += 1
            out["unconfirmed_by_week"][week_written(it)] += 1
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--region", default="eu-west-1")
    a = ap.parse_args()
    sess = boto3.Session(profile_name=os.environ.get("AWS_PROFILE") or None, region_name=a.region)
    ddb = sess.client("dynamodb")
    names = [t for p in ddb.get_paginator("list_tables").paginate() for t in p["TableNames"] if t.startswith(f"videomk-{a.stage}-") and "Usage" in t]
    if len(names) != 1:
        sys.exit(f"expected one usage table for stage {a.stage}, found {len(names)}")
    items, kw = [], {"TableName": names[0], "KeyConditionExpression": "user_id = :u", "ExpressionAttributeValues": {":u": {"S": "vidbad"}}}
    while True:
        r = ddb.query(**kw)
        for it in r.get("Items", []):
            items.append({k: (float(v["N"]) if "N" in v else v.get("S", v.get("BOOL"))) for k, v in it.items() if k in ("reason", "code", "confirmed", "rule", "ttl")})
        if "LastEvaluatedKey" not in r:
            break
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]
    s = summarise(items)
    print(f"stage {a.stage} (read only): {s['total']} refusal marks, {s['confirmed']} confirmed, {s['unconfirmed']} unconfirmed (judged again with today's rules when the file comes back)")
    print("by shape (reason kind / rule):")
    for k, n in sorted(s["by_shape"].items(), key=lambda x: -x[1]):
        print(f"  {n:6d}  {k}")
    print("unconfirmed by shape:")
    for k, n in sorted(s["unconfirmed_by_shape"].items(), key=lambda x: -x[1]):
        print(f"  {n:6d}  {k}")
    print("unconfirmed by week written:")
    for k, n in sorted(s["unconfirmed_by_week"].items()):
        print(f"  {n:6d}  {k}")


if __name__ == "__main__":
    main()
