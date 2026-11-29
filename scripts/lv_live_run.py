#!/usr/bin/env python3
"""ONE live long-video job on QA through the REAL API function of the `lv` stack (R189 slice 3), driven the way the app would: quote -> upload slot -> upload -> quote with the upload -> start -> poll -> result.

  AWS_PROFILE=qa AWS_REGION=eu-west-1 python3 scripts/lv_live_run.py --video FILE --prompt "..." [--language en] [--mixed] [--target 70] --out DIR

Authentication: the HTTP API is behind a Cognito token and there is no documented token script, so this calls the API FUNCTION directly (`lambda invoke` of videomk-<stage>-lv-api) with an API Gateway event that carries the test account's `sub` the way the
JWT authorizer would. Everything behind the authorizer (the handler, the probe, the job row, the Step Functions execution, the status answers) is the real code and the real resources; the authorizer itself is not exercised.
Spend (printed at the end, from the job row): Transcribe at the assumed USD 0.024 per minute, Bedrock tokens at list price, Lambda compute at the list price. ONE job, no retry loop. Never prints a token, a key or the environment.
"""
import argparse
import json
import os
import sys
import time
import urllib.request
import uuid

import boto3

STAGE_PCT_NOTE = "probe 5, chunks 15, merge 55, timeline 62, reduce 72, select 78, render 88, result 97, done 100"


def api_call(lam, fn, route, body=None, sub="", path=None, locale="en"):
    ev = {"routeKey": route, "body": json.dumps(body) if body is not None else None, "headers": {"x-locale": locale}, "pathParameters": path or {},
          "requestContext": {"authorizer": {"jwt": {"claims": {"sub": sub}}}}}
    r = lam.invoke(FunctionName=fn, Payload=json.dumps(ev).encode())
    out = json.loads(r["Payload"].read())
    if r.get("FunctionError"):
        raise SystemExit(f"function error: {str(out)[:400]}")
    return out["statusCode"], (json.loads(out["body"]) if out.get("body") else None)


def post_file(slot, path, content_type):
    """The presigned POST of the upload slot: multipart form with the signed fields first and the file last."""
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in slot["fields"].items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    head = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="x"\r\nContent-Type: {content_type}\r\n\r\n'.encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    size = os.path.getsize(path)
    body_len = sum(len(p) for p in parts) + len(head) + size + len(tail)

    class Body:
        def __init__(self):
            self.chunks = parts + [head]
            self.f = open(path, "rb")
            self.stage = 0

        def read(self, n=-1):
            if self.stage == 0:
                if self.chunks:
                    return self.chunks.pop(0)
                self.stage = 1
            if self.stage == 1:
                d = self.f.read(1 << 20)
                if d:
                    return d
                self.stage = 2
                return tail
            return b""

    req = urllib.request.Request(slot["url"], data=Body(), method="POST", headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Content-Length": str(body_len)})
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--video", required=True)
    ap.add_argument("--prompt", default="")
    ap.add_argument("--language", default="")
    ap.add_argument("--mixed", action="store_true")
    ap.add_argument("--target", type=float, default=None)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--sub", default="lv-live-test-" + uuid.uuid4().hex[:8], help="the test account's id (any string: the authorizer is not exercised)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--poll", type=int, default=20)
    ap.add_argument("--max-wait", type=int, default=3600)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sess = boto3.Session()
    cf, lam, db = sess.client("cloudformation"), sess.client("lambda"), sess.resource("dynamodb")
    outs = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName=f"videomk-{a.stage}-lv")["Stacks"][0]["Outputs"]}
    fn, table, bucket = outs["LvApiFunction"], outs["LvJobsTable"], outs["LvBucket"]
    log = {"stage": a.stage, "video": os.path.basename(a.video), "events": []}
    t_all = time.time()

    st, q0 = api_call(lam, fn, "POST /long-videos/quote", {"videos": [{"minutes": 12.15, "width": 1280, "height": 720}]}, a.sub)
    print("quote before upload:", st, {k: q0[k] for k in ("credits", "ok", "plan", "max_video_minutes", "eta_seconds_p50", "eta_seconds_p90", "eta_note")})
    st, slot = api_call(lam, fn, "POST /long-videos/upload-slot", {"size_bytes": os.path.getsize(a.video), "content_type": "video/mp4"}, a.sub)
    assert st == 201, slot
    t0 = time.time()
    print("upload:", post_file(slot["upload"], a.video, "video/mp4"), f"{time.time() - t0:.1f}s", slot["upload_id"])
    st, q1 = api_call(lam, fn, "POST /long-videos/quote", {"videos": [{"upload_id": slot["upload_id"]}]}, a.sub)
    print("quote with the upload (probed in the function):", st, {k: q1[k] for k in ("credits", "ok", "eta_seconds_p50", "eta_seconds_p90", "eta_long") if k in q1}, q1["videos"])
    body = {"videos": [{"upload_id": slot["upload_id"]}], "prompt": a.prompt, "client_request_id": "live-" + uuid.uuid4().hex[:16], "render": not a.no_render, "mixed_languages": a.mixed}
    if a.language:
        body["language"] = a.language
    if a.target:
        body["target_seconds"] = a.target
    t_start = time.time()
    st, job = api_call(lam, fn, "POST /long-videos", body, a.sub)
    print("start:", st, json.dumps({k: job.get(k) for k in ("id", "status", "credits", "eta_seconds_p50", "eta_seconds_p90", "eta_note", "eta_long", "message", "code")}))
    assert st == 202, job
    jid = job["id"]
    log.update(job_id=jid, quote_before=q0, quote_upload=q1, start=job)
    last = None
    while time.time() - t_start < a.max_wait:
        time.sleep(a.poll)
        st, g = api_call(lam, fn, "GET /long-videos/{id}", None, a.sub, {"id": jid})
        line = (g["status"], g["stage"], tuple((p["stage"], p["pct"], p["status"]) for p in g["progress"]), g.get("eta_seconds"), g.get("eta_overrun"))
        if line != last:
            print(f"+{time.time() - t_start:6.0f}s", g["status"], g["stage"], [(p["stage"], p["pct"]) for p in g["progress"]], "eta_left", g.get("eta_seconds"), "overrun" if g.get("eta_overrun") else "")
            log["events"].append({"t": round(time.time() - t_start), "status": g["status"], "stage": g["stage"], "eta_seconds": g.get("eta_seconds")})
            last = line
        if g["status"] in ("done", "degraded", "failed", "cancelled"):
            break
    wall = time.time() - t_start
    log["wall_s"] = round(wall)
    log["final"] = g
    row = db.Table(table).get_item(Key={"job_id": jid}, ConsistentRead=True)["Item"]
    cost = {"committed_usd": float(row.get("committed_micros", 0)) / 1e6, "transcribe_usd": float(row.get("usd_transcribe_micros", 0)) / 1e6, "bedrock_usd": float(row.get("usd_bedrock_micros", 0)) / 1e6,
            "compute_usd": float(row.get("usd_compute_micros", 0)) / 1e6, "cap_usd": float(row.get("cap_usd", 0)), "credits": int(row.get("credits", 0)), "credits_refunded": int(row.get("credits_refunded", 0))}
    log["cost"] = cost
    print("status:", g["status"], f"wall {wall:.0f}s", "cost:", cost)
    if g["status"] in ("done", "degraded"):
        for v in g["result"]["videos"]:
            with urllib.request.urlopen(v["result_url"], timeout=120) as r:
                res = json.loads(r.read())
            json.dump(res, open(os.path.join(a.out, f"result_{v['video_id']}.json"), "w"), indent=1, ensure_ascii=False)
            if v.get("summary_video_url"):
                urllib.request.urlretrieve(v["summary_video_url"], os.path.join(a.out, f"summary_{v['video_id']}.mp4"))
            print("result:", v["video_id"], v["status"], "timeline entries", len(res["timeline"]["entries"]), "segments", len(res["selection"]["segments"]), "selection s", res["selection"]["total_s"], "language", res.get("language"),
                  "outputs", res["outputs"])
    else:
        print("failure:", {k: g.get(k) for k in ("error_code", "can_retry", "retry_kind", "user_message")})
    json.dump(log, open(os.path.join(a.out, "live_log.json"), "w"), indent=1, default=str)
    print("total script time", round(time.time() - t_all), "s; job", jid, "bucket", bucket)


if __name__ == "__main__":
    sys.exit(main())
