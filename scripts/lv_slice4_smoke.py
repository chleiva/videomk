#!/usr/bin/env python3
"""ONE end-to-end smoke job on QA with credits ON, plus the free live checks of slice 4 (R189 slice 4, step 6):

  AWS_PROFILE=qa AWS_REGION=eu-west-1 python3 scripts/lv_slice4_smoke.py --video SHORT.mp4 [--keep] --out LOG.json

A throwaway Pro account (`lvtest-...`, wallet and plan set like scripts/lv_credits_live.py; all deleted at the end unless --keep). In order:
  1. the multipart upload (real S3): slot with `multipart: true` -> part URLs -> PUT the part(s) -> complete -> the file is an ordinary upload id (quote probes it in place);
  2. the sweeper: the settle function invoked with the hourly schedule event (it must find nothing of this account to sweep);
  3. ONE paid job on that upload (<= 33 s, 1 credit) with the safety stage on: charged once, done, the safety verdicts' cost read from the job's stored checks, the job's own cost from its row;
  4. a SECOND job started and cancelled at once (before any paid step): the execution is stopped, the credit comes back exactly once, the original is deleted when asked.
No retry loops. Never prints a token, a key or the environment.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
import uuid

import boto3
from boto3.dynamodb.conditions import Key

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lv_live_run import api_call  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", default="lv_slice4_smoke_log.json")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    if a.stage == "prod":
        sys.exit("QA only")
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = json.load(open(os.path.join(here, "..", "backend", "stages.json")))[a.stage]
    sess = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
    cf, lam, s3, ddb = sess.client("cloudformation"), sess.client("lambda"), sess.client("s3"), sess.resource("dynamodb")
    outs = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName=f"videomk-{a.stage}-lv")["Stacks"][0]["Outputs"]}
    fn, bucket, jobs_t = outs["LvApiFunction"], outs["LvBucket"], ddb.Table(outs["LvJobsTable"])
    env = lam.get_function_configuration(FunctionName="VideoGenerationSFLauncher")["Environment"]["Variables"]
    wallet_t, ent_t = ddb.Table(env["WALLET_TABLE"]), ddb.Table(env["ENTITLEMENTS_TABLE"])
    user = "lvtest-s4-" + uuid.uuid4().hex[:10]
    log = {"stage": a.stage}
    size = os.path.getsize(a.video)

    def call(route, body=None, path=None):
        return api_call(lam, fn, route, body, user, path=path)

    def balance():
        st, q = call("POST /long-videos/quote", {"videos": [{"minutes": 0.5}]})
        return q["balance"]

    def wait(job_id, limit=420):
        t0 = time.time()
        while time.time() - t0 < limit:
            st, j = call("GET /long-videos/{id}", None, {"id": job_id})
            if j["status"] in ("done", "degraded", "failed", "cancelled"):
                return j
            time.sleep(6)
        raise SystemExit("job did not finish in time")

    def multipart_upload(path):
        st, slot = call("POST /long-videos/upload-slot", {"size_bytes": os.path.getsize(path), "content_type": "video/mp4", "multipart": True})
        assert st == 201 and "multipart" in slot, slot
        mp = slot["multipart"]
        n, psz = mp["parts"], mp["part_size_bytes"]
        st, p = call("POST /long-videos/upload-slot/parts", {"upload_id": slot["upload_id"], "part_numbers": list(range(1, n + 1))})
        assert st == 200, p
        parts = []
        with open(path, "rb") as f:
            for u in p["urls"]:
                data = f.read(psz)
                req = urllib.request.Request(u["url"], data=data, method="PUT")
                with urllib.request.urlopen(req, timeout=300) as r:
                    parts.append({"part_number": u["part_number"], "etag": r.headers["ETag"]})
        st, done = call("POST /long-videos/upload-slot/complete", {"upload_id": slot["upload_id"], "parts": parts})
        assert st == 200, done
        return slot["upload_id"], {"parts": n, "part_size_mb": psz // 2**20, "completed_size": done["size_bytes"], "file_size": os.path.getsize(path)}

    def admin(*args):
        r = subprocess.run([sys.executable, os.path.join(here, "..", "backend", "scripts", "wallet_admin.py"), *args, "--stage", a.stage], capture_output=True, text=True)
        if r.returncode:
            sys.exit("wallet_admin failed: " + r.stderr[-300:])

    try:
        admin("plan", user, "--plan", "pro")
        admin("give", user, "5")
        # 1. multipart upload on real S3
        up, mp = multipart_upload(a.video)
        st, q = call("POST /long-videos/quote", {"videos": [{"upload_id": up}]})
        log["multipart"] = {**mp, "quote_status": st, "quote_credits": q["credits"], "minutes": q["videos"][0]["minutes"]}
        print("multipart:", log["multipart"])
        # 2. the sweeper (schedule event into the settle function)
        r = lam.invoke(FunctionName=fn.replace("-api", "-settle"), Payload=json.dumps({"source": "aws.events", "detail-type": "Scheduled Event"}).encode())
        log["sweeper"] = json.loads(r["Payload"].read())
        print("sweeper:", log["sweeper"])
        # 3. the smoke job
        bal0 = balance()
        rid = "s4-smoke-" + uuid.uuid4().hex[:12]
        t0 = time.time()
        st, j = call("POST /long-videos", {"videos": [{"upload_id": up}], "prompt": "The main points, briefly.", "language": "en", "client_request_id": rid})
        assert st == 202, j
        bal1 = balance()
        done = wait(j["id"])
        wall = time.time() - t0
        bal2 = balance()
        row = jobs_t.get_item(Key={"job_id": j["id"]}, ConsistentRead=True)["Item"]
        checks = {}
        for name, key in (("request_text", f"work/{j['id']}/_job/safety_prompt.json"), ("chosen_words", f"work/{j['id']}/v1/safety_transcript.json")):
            try:
                checks[name] = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
            except Exception:   # noqa: BLE001
                checks[name] = None
        res = None
        if done["status"] in ("done", "degraded"):
            url = done["result"]["videos"][0]["result_url"]
            res = json.loads(urllib.request.urlopen(url, timeout=60).read())
        segs = (res or {}).get("selection", {}).get("segments", [])
        log["smoke_job"] = {"status": done["status"], "stage": done["stage"], "wall_s": round(wall, 1), "credits": done["credits"], "balance_before": bal0, "balance_after_start": bal1, "balance_final": bal2,
                            "safety_checks": checks, "usd": {"total": int(row.get("committed_micros", 0)) / 1e6, "transcribe": int(row.get("usd_transcribe_micros", 0)) / 1e6, "bedrock": int(row.get("usd_bedrock_micros", 0)) / 1e6,
                                                             "compute": int(row.get("usd_compute_micros", 0)) / 1e6},
                            "segments": [round(s["end_s"] - s["start_s"], 2) for s in segs], "summary_s": (res or {}).get("selection", {}).get("total_s"), "target_s": (res or {}).get("selection", {}).get("target_s"),
                            "has_summary_video": bool(done.get("result", {}).get("videos", [{}])[0].get("summary_video_url")) if done.get("result") else False}
        print("smoke:", json.dumps(log["smoke_job"]))
        # 4. start and cancel at once
        up2, _ = multipart_upload(a.video)
        balc0 = balance()
        st, jc = call("POST /long-videos", {"videos": [{"upload_id": up2}], "prompt": "Key moments.", "language": "en", "client_request_id": "s4-cancel-" + uuid.uuid4().hex[:12]})
        assert st == 202, jc
        balc1 = balance()
        stc, c = call("POST /long-videos/{id}/cancel", {"delete_originals": True}, {"id": jc["id"]})
        time.sleep(6)
        balc2 = balance()
        again = call("POST /long-videos/{id}/cancel", {}, {"id": jc["id"]})
        crow = jobs_t.get_item(Key={"job_id": jc["id"]}, ConsistentRead=True)["Item"]
        ex = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"]).client("stepfunctions").describe_execution(executionArn=crow["execution_arn"])["status"]
        gone = "Contents" not in s3.list_objects_v2(Bucket=bucket, Prefix=f"orig/{user}/{up2}")
        log["cancel_job"] = {"status": stc, "state": c["status"], "credits": c["credits"], "balance_before": balc0, "balance_after_start": balc1, "balance_after_cancel": balc2, "second_cancel": again[0], "execution": ex,
                             "originals_deleted": c.get("originals_deleted"), "original_gone": gone, "user_message": c.get("user_message"), "spent_usd": int(crow.get("committed_micros", 0)) / 1e6,
                             "refund_records": len([r for r in wallet_t.query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with("LVREF#"))["Items"] if jc["id"] in r["sk"]])}
        print("cancel:", json.dumps(log["cancel_job"]))
        sq = sess.client("sqs").get_queue_attributes(QueueUrl=outs["LvSettleDlq"], AttributeNames=["ApproximateNumberOfMessages"])["Attributes"]
        log["dlq_messages"] = int(sq["ApproximateNumberOfMessages"])
    finally:
        if not a.keep:
            for it in wallet_t.query(KeyConditionExpression=Key("user_id").eq(user), ConsistentRead=True)["Items"]:
                wallet_t.delete_item(Key={"user_id": user, "sk": it["sk"]})
            ent_t.delete_item(Key={"user_id": user})
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=f"orig/{user}/"):
                for o in page.get("Contents", []):
                    s3.delete_object(Bucket=bucket, Key=o["Key"])
            log["restored"] = {"wallet_rows_left": len(wallet_t.query(KeyConditionExpression=Key("user_id").eq(user))["Items"])}
        json.dump(log, open(a.out, "w"), indent=2, default=str)
        print("log:", a.out)


if __name__ == "__main__":
    main()
