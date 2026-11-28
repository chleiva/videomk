#!/usr/bin/env python3
"""Time the clip analysis worker on QA with a real file (docs/CLIP_LED_PLANNING_2026-11-28.md).

  AWS_PROFILE=qa python backend/scripts/vidup_bench.py --clip bench4k.mp4 [--runs 1] [--function videomk-qa-vidup-analyse]

For each run: a throw-away account id (`clipplan-bench`), the file is put in the private bucket, a record in `analysing` is made, the worker is invoked
SYNCHRONOUSLY, the record (phase timings in `timing_ms`, costs in `cost_parts`) is printed, and every trace of the clip (record, kept files, hash entry) is removed.
Cost per run about USD 0.003 (two small-model calls and the compute). QA only: it refuses any other account.
"""
import argparse
import base64
import json
import os
import sys
import time
import uuid

import boto3

QA_ACCOUNT = "552357225438"
BUCKET = f"videomk-qa-vidup-{QA_ACCOUNT}"
USER = "clipplan-bench"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--function", default="videomk-qa-vidup-analyse")
    ap.add_argument("--audio", action="store_true", help="the person chose to use the clip's sound (adds a transcription)")
    a = ap.parse_args()
    sts = boto3.client("sts", region_name="eu-west-1")
    if sts.get_caller_identity()["Account"] != QA_ACCOUNT:
        print("not the QA account: refusing")
        return 2
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(here, "..", "lambdas"))
    ddb = boto3.client("dynamodb", region_name="eu-west-1")
    table = next(t for t in ddb.list_tables()["TableNames"] if t.startswith("videomk-qa-UsageTable"))
    os.environ["USAGE_TABLE"] = table
    from common import vidup as V   # noqa: E402
    s3 = boto3.client("s3", region_name="eu-west-1")
    lam = boto3.client("lambda", region_name="eu-west-1", config=boto3.session.Config(read_timeout=200))
    data = open(a.clip, "rb").read()
    print(f"clip {a.clip}: {len(data) / 1e6:.1f} MB")
    for n in range(a.runs):
        cid = uuid.uuid4().hex
        s3.put_object(Bucket=BUCKET, Key=V.in_key(USER, cid), Body=data, ContentType="video/mp4")
        V.put_record(USER, cid, {"status": V.ANALYSING, "use_audio": bool(a.audio), "size_bytes": len(data), "created": int(time.time()), "started": int(time.time()), "plan": "test",
                                 "budget_day": V.today(), "budget_reserved": 0.0})
        t0 = time.time()
        res = lam.invoke(FunctionName=a.function, InvocationType="RequestResponse", LogType="Tail", Payload=json.dumps({"user": USER, "clip": cid}).encode())
        wall = time.time() - t0
        payload = res["Payload"].read().decode()
        log = base64.b64decode(res.get("LogResult", "")).decode("utf-8", "replace")
        rec = V.get_record(USER, cid) or {}
        print(f"--- run {n + 1}: wall {wall:.1f} s, payload {payload}")
        for line in log.splitlines():
            if line.startswith(("REPORT", "[WARNING]", "[ERROR]")) or "VIDUP" in line:
                print("  ", line[:400])
        print("   status", rec.get("status"), "described", rec.get("described"), "timing_ms", json.dumps({k: int(v) for k, v in (rec.get("timing_ms") or {}).items()}), "cost_parts",
              json.dumps({k: float(v) for k, v in (rec.get("cost_parts") or {}).items()}))
        print("   summary:", str(rec.get("summary"))[:200])
        print("   lines:", [str(x)[:80] for x in (rec.get("lines") or [])])
        for key in (V.mezz_key(USER, cid), V.thumb_key(USER, cid), V.audio_key(USER, cid), V.in_key(USER, cid)):
            s3.delete_object(Bucket=BUCKET, Key=key)
        if rec.get("hash"):
            V.forget_hash(USER, f"{rec['hash']}:{'a' if a.audio else 'n'}")
        V.delete_record(USER, cid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
