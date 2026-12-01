#!/usr/bin/env python3
"""Give feedback rows written before R353 a `ttl` (24 months after `createdAt`), so DynamoDB removes them like new ones (docs/gdpr/03_RETENTION_SCHEDULE.md row 20).

  AWS_PROFILE=qa python backend/scripts/feedback_ttl_backfill.py --table <FeedbackTableName>             # dry run: counts only
  AWS_PROFILE=qa python backend/scripts/feedback_ttl_backfill.py --table <FeedbackTableName> --apply     # writes `ttl` on the rows that have none
Rows already past the 24 months get a ttl in the past, so they are removed within DynamoDB's usual delay. Only `ttl` is written; no text is read into the output (counts only).
"""
import argparse
import calendar
import time

import boto3

RETENTION_DAYS = 730   # = backend/lambdas/common/feedback.RETENTION_DAYS


def run(table, apply: bool) -> dict:
    n = {"rows": 0, "without_ttl": 0, "already_expired": 0, "written": 0}
    last = None
    now = int(time.time())
    while True:
        res = table.scan(ProjectionExpression="feedbackId, createdAt, #t", ExpressionAttributeNames={"#t": "ttl"}, **({"ExclusiveStartKey": last} if last else {}))
        for r in res["Items"]:
            n["rows"] += 1
            if "ttl" in r:
                continue
            n["without_ttl"] += 1
            try:
                created = calendar.timegm(time.strptime(str(r["createdAt"]), "%Y-%m-%dT%H:%M:%SZ"))
            except (KeyError, ValueError):
                created = now   # no readable date: it gets the full period from today
            ttl = created + RETENTION_DAYS * 86400
            n["already_expired"] += ttl <= now
            if apply:
                table.update_item(Key={"feedbackId": r["feedbackId"]}, UpdateExpression="SET #t = :t", ConditionExpression="attribute_not_exists(#t)", ExpressionAttributeNames={"#t": "ttl"}, ExpressionAttributeValues={":t": ttl})
                n["written"] += 1
        last = res.get("LastEvaluatedKey")
        if not last:
            return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--table", required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    print(run(boto3.resource("dynamodb").Table(a.table), a.apply))
