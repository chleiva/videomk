#!/usr/bin/env python3
"""Reading tools for the first-video vetting run (R196 WP3, docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md). Nothing here calls a model, a voice or a render service: USD 0.00.

  python3 scripts/first_video_vet.py plan  --plan plan.json [--seconds 30] [--aspect 9:16]        the pre-render checks on a saved plan (a plan from scripts/v3_plan_only.py)
  python3 scripts/first_video_vet.py video --mp4 out.mp4 --plan plan.json [--timeline tl.json] [--seconds 30]    the post-render checks on a finished MP4 (ffmpeg, local)
  AWS_PROFILE=qa python3 scripts/first_video_vet.py report [--days 1] [--region eu-west-1]       gate results of real first videos from the Videos table (read only)

`report` projects only video_id, created_at, status, first_video_gate, fv_attempts, fv_starter, planner, c_script, c_speech, c_render, duration_s: no user id, prompt, title or email is read or
printed. The exit code of `plan` and `video` is 1 when a hard check fails, so a saved plan or clip can be checked in a loop. Thresholds live in backend/lambdas/engine/first_gate.py (THRESHOLDS).
"""
import argparse
import collections
import datetime
import json
import os
import sys
from typing import Any, Dict, Iterable, List

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend", "lambdas"))

PROJECTION = "video_id, created_at, #st, first_video_gate, fv_attempts, fv_starter, planner, c_script, c_speech, c_render, duration_s"


def table_lines(checks: List[Dict[str, Any]]) -> List[str]:
    return [f"{'ok  ' if c['ok'] else ('FAIL' if c['hard'] else 'note')}  {c['name']:<18} {c['detail']}" for c in checks]


def summarise(items: Iterable[Dict[str, Any]], since: str) -> Dict[str, Any]:
    """Gate results of the first videos created at or after `since` (ISO): counts by outcome, which checks failed, cost per video, starters."""
    from engine import first_gate as g
    out: Dict[str, Any] = {"videos": 0, "ungated": 0, "by_action": collections.Counter(), "failed_checks": collections.Counter(), "attempts": collections.Counter(), "by_starter": collections.Counter(),
                           "costs": [], "durations": []}
    for it in items:
        if str(it.get("created_at") or "") < since:
            continue
        out["videos"] += 1
        rec = g.loads(it.get("first_video_gate"))
        if not rec:
            out["ungated"] += 1
            continue
        out["by_action"][f"{rec.get('stage')}:{rec.get('action')}"] += 1
        out["attempts"][int(it.get("fv_attempts") or rec.get("attempt") or 1)] += 1
        for name in list(rec.get("fail") or []) + list((rec.get("prev") or {}).get("fail") or []) + list((rec.get("first") or {}).get("fail") or []):
            out["failed_checks"][name] += 1
        if it.get("fv_starter"):
            out["by_starter"][str(it["fv_starter"])] += 1
        out["costs"].append(g.item_cost(it))
        if it.get("duration_s") is not None:
            out["durations"].append(float(it["duration_s"]))
    return out


def print_summary(s: Dict[str, Any]) -> None:
    print(f"first videos: {s['videos']} ({s['ungated']} without a gate record)")
    for title, key in (("gate outcomes", "by_action"), ("attempts", "attempts"), ("failed checks (both attempts)", "failed_checks"), ("by starter", "by_starter")):
        print(f"{title}: " + (", ".join(f"{k}={v}" for k, v in sorted(s[key].items(), key=lambda kv: str(kv[0]))) or "none"))
    if s["costs"]:
        c = sorted(s["costs"])
        print(f"cost script+speech+render: median {c[len(c) // 2]:.3f}, max {c[-1]:.3f}, total {sum(c):.3f} USD")
    if s["durations"]:
        d = sorted(s["durations"])
        print(f"finished duration: median {d[len(d) // 2]:.0f} s, max {d[-1]:.0f} s")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--plan", required=True)
    p.add_argument("--seconds", type=float, default=30.0)
    p.add_argument("--aspect", default="9:16")
    v = sub.add_parser("video")
    v.add_argument("--mp4", required=True)
    v.add_argument("--plan")
    v.add_argument("--timeline")
    v.add_argument("--seconds", type=float, default=30.0)
    r = sub.add_parser("report")
    r.add_argument("--days", type=float, default=1.0)
    r.add_argument("--region", default=os.environ.get("AWS_REGION") or "eu-west-1")
    r.add_argument("--table", default=os.environ.get("VIDEOS_TABLE"))
    args = ap.parse_args()

    from engine import first_gate as g
    if args.cmd == "plan":
        checks = g.pre_checks(json.load(open(args.plan, encoding="utf-8")), target_seconds=args.seconds, aspect=args.aspect)
    elif args.cmd == "video":
        from engine import media
        plan = json.load(open(args.plan, encoding="utf-8")) if args.plan else None
        tl = json.load(open(args.timeline, encoding="utf-8")) if args.timeline else None
        checks = g.post_checks(args.mp4, duration=media.ffprobe_duration(args.mp4), target_seconds=args.seconds, tl=tl, plan=plan)
    else:
        import boto3
        ddb = boto3.Session(region_name=args.region).resource("dynamodb")
        name = args.table
        if not name:
            names = [t for t in boto3.Session(region_name=args.region).client("dynamodb").list_tables()["TableNames"] if "VideosTable" in t]
            if len(names) != 1:
                sys.exit(f"could not find the Videos table (found {names}); pass --table")
            name = names[0]
        since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=args.days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        items, kwargs = [], {"ProjectionExpression": PROJECTION, "ExpressionAttributeNames": {"#st": "status"}, "FilterExpression": "attribute_exists(first_video_gate) OR attribute_exists(fv_starter)"}
        while True:
            res = ddb.Table(name).scan(**kwargs)
            items += res.get("Items", [])
            if not res.get("LastEvaluatedKey"):
                break
            kwargs["ExclusiveStartKey"] = res["LastEvaluatedKey"]
        print_summary(summarise(items, since))
        return 0
    print("\n".join(table_lines(checks)))
    bad = g.failed(checks)
    print("HARD FAIL: " + ", ".join(bad) if bad else "all hard checks pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
