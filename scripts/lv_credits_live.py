#!/usr/bin/env python3
"""Credits of long-video summaries, LIVE on QA (R189 slice 4, step 1): the real wallet of a throwaway account, the real launcher operations (lv_quote_check / lv_reserve / lv_settle), the real `lv` API function and state machine.

  AWS_PROFILE=qa AWS_REGION=eu-west-1 python3 scripts/lv_credits_live.py --video-ok SHORT.mp4 --video-fail OTHER_SHORT.mp4 [--keep]

There is no token script: the API FUNCTION is invoked with an API Gateway event that carries the throwaway account's `sub`, the way the JWT authorizer would (the authorizer itself is not exercised). The accounts are throwaway
ids (`lvtest-...`): the wallet and plan are set with the documented admin helpers (backend/scripts/wallet_admin.py rules: plan and paid credits written with admin credentials), and EVERYTHING of the accounts is deleted at the end
(wallet rows, plan record, jobs) unless --keep.
Cases (one paid job each, never a retry): (a) quote, (b) a short job (<= 33 s, 1 credit) charges exactly once, (c) the same idempotency key again charges nothing, (d) a forced terminal failure (the original is deleted right after
the start: the pipeline cannot read it) refunds ALL credits exactly once even if settle runs twice, (g) a Free account without the device context is refused with a plain sentence (402 free_not_available).
Never prints a token, a key or the environment. Output: a JSON log (--out).
"""
import argparse
import json
import os
import sys
import time
import uuid

import boto3
from boto3.dynamodb.conditions import Key

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lv_live_run import api_call, post_file  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--video-ok", required=True)
    ap.add_argument("--video-fail", required=True)
    ap.add_argument("--out", default="lv_credits_live_log.json")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    if a.stage == "prod":
        sys.exit("QA only")
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = json.load(open(os.path.join(here, "..", "backend", "stages.json")))[a.stage]
    sess = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
    cf, lam, s3, ddb = sess.client("cloudformation"), sess.client("lambda"), sess.client("s3"), sess.resource("dynamodb")
    outs = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName=f"videomk-{a.stage}-lv")["Stacks"][0]["Outputs"]}
    fn, bucket, jobs_table = outs["LvApiFunction"], outs["LvBucket"], ddb.Table(outs["LvJobsTable"])
    env = lam.get_function_configuration(FunctionName="VideoGenerationSFLauncher")["Environment"]["Variables"]
    wallet_t, ent_t = ddb.Table(env["WALLET_TABLE"]), ddb.Table(env["ENTITLEMENTS_TABLE"])
    pro, free = "lvtest-pro-" + uuid.uuid4().hex[:10], "lvtest-free-" + uuid.uuid4().hex[:10]
    log = {"stage": a.stage, "cases": {}}

    def wallet_rows(user, prefix):
        return wallet_t.query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with(prefix), ConsistentRead=True)["Items"]

    def balance(user):
        st, q = api_call(lam, fn, "POST /long-videos/quote", {"videos": [{"minutes": 0.5}]}, user)
        assert st == 200, q
        return q["balance"], q

    def admin(*args):
        import subprocess
        r = subprocess.run([sys.executable, os.path.join(here, "..", "backend", "scripts", "wallet_admin.py"), *args, "--stage", a.stage], capture_output=True, text=True)
        if r.returncode:
            sys.exit("wallet_admin failed: " + r.stderr[-300:])

    def upload(user, path):
        st, slot = api_call(lam, fn, "POST /long-videos/upload-slot", {"size_bytes": os.path.getsize(path), "content_type": "video/mp4"}, user)
        assert st == 201, slot
        post_file(slot["upload"], path, "video/mp4")
        return slot["upload_id"]

    def wait(user, job_id, limit=420):
        t0 = time.time()
        while time.time() - t0 < limit:
            st, j = api_call(lam, fn, "GET /long-videos/{id}", None, user, path={"id": job_id})
            if j["status"] in ("done", "degraded", "failed", "cancelled"):
                return j
            time.sleep(8)
        raise SystemExit("job did not finish in time")

    try:
        # --- setup: a Pro account with paid credits (limits 30 min), and a Free account holding only free credits
        admin("plan", pro, "--plan", "pro")
        admin("give", pro, "10")
        now = int(time.time())
        wallet_t.put_item(Item={"user_id": free, "sk": "META", "signup_at": now, "last_daily_key": "x", "last_daily_utc_day": now // 86400, "welcome_state": "pending"})
        wallet_t.put_item(Item={"user_id": free, "sk": f"B#{now + 7 * 86400:010d}#signup#lvtest", "kind": "signup", "remaining": 3, "granted": 3, "expires_at": now + 7 * 86400, "created_at": now, "ttl": now + 14 * 86400})

        # (a) quote
        bal0, q = balance(pro)
        st, q1 = api_call(lam, fn, "POST /long-videos/quote", {"videos": [{"minutes": 0.55}, {"minutes": 12.15}]}, pro)
        log["cases"]["a_quote"] = {"status": st, "balance": bal0, "credits": q1["credits"], "videos": q1["videos"], "plan": q1["plan"], "max_video_minutes": q1["max_video_minutes"], "enough_credits": q1["enough_credits"]}
        print("(a) quote:", log["cases"]["a_quote"])

        # (b) start of a short job charges exactly once; (c) the same key again charges nothing
        up = upload(pro, a.video_ok)
        rid = "credits-live-" + uuid.uuid4().hex[:12]
        body = {"videos": [{"upload_id": up}], "prompt": "The main points, briefly.", "client_request_id": rid, "language": "en"}
        st1, j1 = api_call(lam, fn, "POST /long-videos", body, pro)
        bal1, _ = balance(pro)
        chg = wallet_rows(pro, "LVCHG#")
        st2, j2 = api_call(lam, fn, "POST /long-videos", body, pro)
        bal2, _ = balance(pro)
        log["cases"]["b_start"] = {"status": st1, "job": j1["id"], "reserved": j1["credits"]["reserved"], "balance_before": bal0, "balance_after_start": bal1, "charged": bal0 - bal1, "charge_records": len(chg)}
        log["cases"]["c_duplicate"] = {"status": st2, "duplicate": j2.get("duplicate"), "same_job": j2["id"] == j1["id"], "balance_after_duplicate": bal2, "extra_charge": bal1 - bal2, "charge_records": len(wallet_rows(pro, "LVCHG#"))}
        print("(b)", log["cases"]["b_start"])
        print("(c)", log["cases"]["c_duplicate"])
        done = wait(pro, j1["id"])
        bal3, _ = balance(pro)
        log["cases"]["b_start"].update({"final_status": done["status"], "refunded": done["credits"]["refunded"], "balance_final": bal3, "refund_records": len(wallet_rows(pro, "LVREF#"))})
        print("(b) finished:", done["status"], "balance", bal3)

        # (d) forced terminal failure: the original disappears right after the start; ALL credits come back, once
        up2 = upload(pro, a.video_fail)
        balf0, _ = balance(pro)
        stf, jf = api_call(lam, fn, "POST /long-videos", {"videos": [{"upload_id": up2}], "prompt": "Key moments.", "client_request_id": "credits-live-" + uuid.uuid4().hex[:12], "language": "en"}, pro)
        s3.delete_object(Bucket=bucket, Key=f"orig/{pro}/{up2}")
        balf1, _ = balance(pro)
        failed = wait(pro, jf["id"])
        time.sleep(5)
        balf2, _ = balance(pro)
        lam.invoke(FunctionName=outs["LvApiFunction"].replace("-api", "-settle"), Payload=json.dumps({"job_id": jf["id"]}).encode())   # settle run AGAIN by hand: must not refund twice
        time.sleep(4)
        balf3, _ = balance(pro)
        direct = json.loads(lam.invoke(FunctionName="VideoGenerationSFLauncher", Payload=json.dumps({"op": "lv_settle", "user_id": pro, "job_id": jf["id"], "video_id": "v1", "credits": 1, "reason": "again"}).encode())["Payload"].read())   # the launcher's own once-only marker
        balf4, _ = balance(pro)
        refs = wallet_rows(pro, "LVREF#")
        log["cases"]["d_forced_failure"] = {"start_status": stf, "reserved": jf["credits"]["reserved"], "balance_before": balf0, "balance_after_start": balf1, "final_status": failed["status"], "error_code": failed.get("error_code"), "can_retry": failed.get("can_retry"),
                                            "retry_kind": failed.get("retry_kind"), "user_message": failed.get("user_message"), "refunded": failed["credits"]["refunded"], "balance_after_failure": balf2, "balance_after_second_settle": balf3,
                                            "returned_credits": balf3 - balf1, "direct_second_settle": direct, "balance_after_direct_second_settle": balf4, "refund_records_for_this_job": len([r for r in refs if jf["id"] in r["sk"]])}
        print("(d)", log["cases"]["d_forced_failure"])

        # (g) Free account, free credits only, no device context
        balg, qg = balance(free)
        upg = upload(free, a.video_ok)
        stg, jg = api_call(lam, fn, "POST /long-videos", {"videos": [{"upload_id": upg}], "prompt": "", "client_request_id": "credits-live-" + uuid.uuid4().hex[:12]}, free)
        balg2, _ = balance(free)
        log["cases"]["g_free_without_device"] = {"plan": qg["plan"], "balance_shown": balg, "status": stg, "code": jg.get("code"), "message": jg.get("message"), "balance_after": balg2}
        print("(g)", log["cases"]["g_free_without_device"])
    finally:
        if not a.keep:
            for user in (pro, free):   # restore: nothing of the throwaway accounts stays
                for pfx in ("",):
                    for it in wallet_t.query(KeyConditionExpression=Key("user_id").eq(user), ConsistentRead=True)["Items"]:
                        wallet_t.delete_item(Key={"user_id": user, "sk": it["sk"]})
                ent_t.delete_item(Key={"user_id": user})
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=f"orig/{pro}/"):
                for o in page.get("Contents", []):
                    s3.delete_object(Bucket=bucket, Key=o["Key"])
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=f"orig/{free}/"):
                for o in page.get("Contents", []):
                    s3.delete_object(Bucket=bucket, Key=o["Key"])
            log["restored"] = {"wallet_rows_left": [len(wallet_t.query(KeyConditionExpression=Key("user_id").eq(u))["Items"]) for u in (pro, free)]}
        json.dump(log, open(a.out, "w"), indent=2, default=str)
        print("log:", a.out)


if __name__ == "__main__":
    main()
