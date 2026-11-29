#!/usr/bin/env python3
"""How many videos fell back from planner v3 to v2, why, and what the failed v3 calls cost. Read-only.

  python scripts/v3_fallback_report.py [--days 7] [--profile qa] [--region eu-west-1] [--table <name>]

The table is found like scripts/cost_report.py does (`videomk-<profile>-VideosTable...`) unless --table or $VIDEOS_TABLE is given. The scan is paginated and projects only
video_id, created_at, planner, v3_fallback_reason, v3_fallback_cost, c_script, status: no user id, no email, no title is ever read or printed.
See docs/ENGINE_V3_SWITCH.md "Checking fallbacks".
"""
import argparse
import collections
import datetime
import os
import re
import sys
from typing import Any, Dict, Iterable, List

PROJECTION = "video_id, created_at, planner, v3_fallback_reason, v3_fallback_cost, c_script, #st"
NAMES = {"#st": "status"}


def normalise(reason: str, width: int = 80) -> str:
    """Group key of a reason: the stage tag kept, digits and ids collapsed, first `width` characters."""
    r = re.sub(r"\s+", " ", str(reason or "").strip())
    m = re.match(r"(\[[^\]]*\] )?(.*)", r)
    r = (m.group(1) or "") + re.sub(r"\d+(\.\d+)?", "N", m.group(2))   # the stage tag keeps its digits (s1, s2)
    return r[:width] or "(no reason stored)"


def summarise(items: Iterable[Dict[str, Any]], since: str) -> Dict[str, Any]:
    """Counts by planner and the grouped fallback reasons, for the videos created at or after `since` (an ISO timestamp)."""
    by_planner: Dict[str, int] = collections.Counter()
    reasons: Dict[str, Dict[str, float]] = {}
    wasted = 0.0
    for it in items:
        if str(it.get("created_at") or "") < since:
            continue
        planner = str(it.get("planner") or "(none: before the stamp)")
        by_planner[planner] += 1
        if planner == "v2-fallback":
            cost = float(it.get("v3_fallback_cost") or 0)
            row = reasons.setdefault(normalise(it.get("v3_fallback_reason")), {"n": 0, "cost": 0.0})
            row["n"] += 1
            row["cost"] += cost
            wasted += cost
    return {"by_planner": dict(by_planner), "reasons": reasons, "wasted": wasted}


def render(s: Dict[str, Any], days: int) -> str:
    total = sum(s["by_planner"].values())
    out = [f"Videos created in the last {days} day(s): {total}"]
    for k in sorted(s["by_planner"], key=lambda k: -s["by_planner"][k]):
        out.append(f"  {k:28s} {s['by_planner'][k]:5d}")
    fb = s["by_planner"].get("v2-fallback", 0)
    v3 = s["by_planner"].get("v3", 0)
    if fb + v3:
        out.append(f"v3 fallback rate: {fb} of {fb + v3} videos that asked for v3 ({fb / (fb + v3) * 100:.0f}%)")
    out.append(f"Fallback reasons (first 80 chars, numbers shown as N); wasted v3 cost in total ${s['wasted']:.4f}")
    for reason, row in sorted(s["reasons"].items(), key=lambda kv: -kv[1]["n"]):
        out.append(f"  {int(row['n']):4d}  ${row['cost']:.4f}  {reason}")
    if not s["reasons"]:
        out.append("  (none)")
    return "\n".join(out)


def scan(table: Any) -> List[Dict[str, Any]]:
    """Paginated, projection only."""
    items, kwargs = [], {"ProjectionExpression": PROJECTION, "ExpressionAttributeNames": NAMES}
    while True:
        res = table.scan(**kwargs)
        items.extend(res.get("Items", []))
        if not res.get("LastEvaluatedKey"):
            return items
        kwargs["ExclusiveStartKey"] = res["LastEvaluatedKey"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--profile", default="qa")
    ap.add_argument("--region", default="eu-west-1")
    ap.add_argument("--table", default=os.environ.get("VIDEOS_TABLE", ""))
    a = ap.parse_args()
    import boto3   # here, so the pure functions above import without AWS
    s = boto3.Session(profile_name=a.profile, region_name=a.region)
    table = a.table or next(t for t in s.client("dynamodb").list_tables()["TableNames"] if t.startswith(f"videomk-{a.profile}-VideosTable"))
    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=a.days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = scan(s.resource("dynamodb").Table(table))
    print(f"[{table}] {len(items)} items scanned")
    print(render(summarise(items, since), a.days))
    return 0


if __name__ == "__main__":
    sys.exit(main())
