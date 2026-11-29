#!/usr/bin/env python3
"""ONE live long-video job on QA through the REAL customer HTTP path (R211): Cognito login -> JWT -> API Gateway authorizer -> lv API, nothing invoked directly.

  AWS_PROFILE=qa AWS_REGION=eu-west-1 python3 scripts/lv_live_http.py --email-file F --password-file F --video FILE --out DIR [--prompt ...] [--target 300] [--multipart]
  ... --step probe        only login + one quote of a nominal length + a call without a token (no cost)

Login: `admin-initiate-auth` (ADMIN_USER_PASSWORD_AUTH, enabled on the mobile app client) for a QA test user; the access token is kept in memory, refreshed by logging in again before it expires and NEVER printed or written.
Flow: quote (minutes only) -> upload slot (multipart: parts, PUT, complete) -> quote with the upload -> start -> poll -> result links. ONE job, no retry loop. Prints no token, password or environment.
State (ids, timings, answers without links) goes to OUT/run.json; the signed result links are used to download the result JSON and the summary video into OUT.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

import boto3

POOL_FROM_FN = "VideoGenerationSFLauncher"


class Api:
    def __init__(self, sess, base, client_id, pool, email, password):
        self.idp = sess.client("cognito-idp")
        self.base, self.client_id, self.pool, self.email, self.password = base.rstrip("/"), client_id, pool, email, password
        self.tok, self.tok_at = None, 0.0
        self.logins = 0

    def login(self):
        r = self.idp.admin_initiate_auth(UserPoolId=self.pool, ClientId=self.client_id, AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": self.email, "PASSWORD": self.password})
        self.tok, self.tok_at = r["AuthenticationResult"]["AccessToken"], time.time()
        self.logins += 1

    def token(self):
        if not self.tok or time.time() - self.tok_at > 2400:
            self.login()
        return self.tok

    def call(self, method, path, body=None, auth=True, headers=None, raw=False):
        h = {"Content-Type": "application/json", "X-Locale": "en"}
        if auth:
            h["Authorization"] = "Bearer " + self.token()
        h.update(headers or {})
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                txt = r.read().decode()
                return r.status, (json.loads(txt) if txt else None), time.time() - t0
        except urllib.error.HTTPError as e:
            txt = e.read().decode()
            try:
                return e.code, json.loads(txt), time.time() - t0
            except ValueError:
                return e.code, {"raw": txt[:200]}, time.time() - t0


def put_part(url, data):
    req = urllib.request.Request(url, data=data, method="PUT")
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.headers["ETag"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--email-file", required=True)
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--video")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--language", default="en")
    ap.add_argument("--target", type=float, default=None)
    ap.add_argument("--multipart", action="store_true")
    ap.add_argument("--step", default="all", choices=["probe", "all"])
    ap.add_argument("--nominal-minutes", type=float, default=120.0)
    ap.add_argument("--poll", type=int, default=15)
    ap.add_argument("--max-wait", type=int, default=4500)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.stage == "prod":
        sys.exit("QA only")
    os.makedirs(a.out, exist_ok=True)
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "stages.json")))[a.stage]
    sess = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
    outs = {o["OutputKey"]: o["OutputValue"] for o in sess.client("cloudformation").describe_stacks(StackName=f"videomk-{a.stage}-lv")["Stacks"][0]["Outputs"]}
    env = sess.client("lambda").get_function_configuration(FunctionName=POOL_FROM_FN)["Environment"]["Variables"]
    pool = env["USER_POOL_ID"]
    clients = sess.client("cognito-idp").list_user_pool_clients(UserPoolId=pool, MaxResults=20)["UserPoolClients"]
    cid = [c["ClientId"] for c in clients if "Mobile" in c["ClientName"]][0]
    email, pw = open(a.email_file).read().strip(), open(a.password_file).read().strip()
    api = Api(sess, outs["LvApiUrl"], cid, pool, email, pw)
    run = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "steps": {}}

    def save():
        json.dump(run, open(os.path.join(a.out, "run.json"), "w"), indent=1)

    # 0. auth checks
    st, b, _ = api.call("POST", "/long-videos/quote", {"videos": [{"minutes": 1}]}, auth=False)
    run["steps"]["no_token"] = {"status": st}
    st, b, _ = api.call("POST", "/long-videos/quote", {"videos": [{"minutes": 1}]}, auth=True, headers={"Authorization": "Bearer not.a.token"})
    run["steps"]["bad_token"] = {"status": st}
    t0 = time.time()
    api.login()
    run["steps"]["login_s"] = round(time.time() - t0, 2)
    st, q, dt = api.call("POST", "/long-videos/quote", {"videos": [{"minutes": a.nominal_minutes}], **({"target_seconds": a.target} if a.target else {})})
    run["steps"]["quote_nominal"] = {"status": st, "answer": q, "s": round(dt, 2)}
    save()
    print("no_token", run["steps"]["no_token"], "bad_token", run["steps"]["bad_token"], "login_s", run["steps"]["login_s"])
    print("quote nominal", st, json.dumps(q))
    if a.step == "probe" or st != 200:
        return

    # 1. upload (multipart)
    path = a.video
    size = os.path.getsize(path)
    t0 = time.time()
    st, slot, _ = api.call("POST", "/long-videos/upload-slot", {"size_bytes": size, "content_type": "video/mp4", "multipart": bool(a.multipart)})
    assert st == 201, (st, slot)
    uid = slot["upload_id"]
    run["upload_id"] = uid
    if a.multipart:
        m = slot["multipart"]
        ps, n = m["part_size_bytes"], m["parts"]
        etags = []
        with open(path, "rb") as f:
            for first in range(1, n + 1, m["max_urls_per_call"]):
                nums = list(range(first, min(first + m["max_urls_per_call"], n + 1)))
                st, urls, _ = api.call("POST", "/long-videos/upload-slot/parts", {"upload_id": uid, "part_numbers": nums})
                assert st == 200, (st, urls)
                for u in urls["urls"]:
                    data = f.read(ps)
                    etags.append({"part_number": u["part_number"], "etag": put_part(u["url"], data)})
        st, comp, _ = api.call("POST", "/long-videos/upload-slot/complete", {"upload_id": uid, "parts": etags})
        assert st == 200, (st, comp)
        run["steps"]["complete"] = comp
        run["parts"] = n
    else:
        raise SystemExit("single-POST path is covered by lv_live_run.py; this run uses multipart")
    run["upload_s"] = round(time.time() - t0, 1)
    save()
    print("uploaded", size, "bytes in", run["upload_s"], "s")

    # 2. quote with the real upload
    body = {"videos": [{"upload_id": uid}], **({"target_seconds": a.target} if a.target else {})}
    st, q, dt = api.call("POST", "/long-videos/quote", body)
    run["steps"]["quote_upload"] = {"status": st, "answer": q, "s": round(dt, 2)}
    save()
    print("quote upload", st, json.dumps(q))
    if st != 200 or not q.get("ok"):
        raise SystemExit("quote says not ok; stopped before any spend")

    # 3. start
    key = "r211-" + uuid.uuid4().hex[:16]
    sb = {"videos": [{"upload_id": uid}], "prompt": a.prompt, "language": a.language, "client_request_id": key, **({"target_seconds": a.target} if a.target else {})}
    t_start = time.time()
    st, job, dt = api.call("POST", "/long-videos", sb)
    run["steps"]["start"] = {"status": st, "answer": job, "s": round(dt, 2)}
    save()
    print("start", st, json.dumps(job))
    if st != 202:
        raise SystemExit("start refused")
    jid = job["id"]
    run["job_id"] = jid
    # the same key again must charge nothing
    st2, dup, _ = api.call("POST", "/long-videos", sb)
    run["steps"]["start_again"] = {"status": st2, "duplicate": (dup or {}).get("duplicate"), "same_id": (dup or {}).get("id") == jid}
    print("start again", run["steps"]["start_again"])

    # 4. poll
    last = None
    trail = []
    while time.time() - t_start < a.max_wait:
        st, j, _ = api.call("GET", f"/long-videos/{jid}")
        if st != 200:
            print("poll status", st, j)
            time.sleep(a.poll)
            continue
        cur = (j["status"], j["stage"], tuple(p["pct"] for p in j.get("progress", [])))
        if cur != last:
            trail.append({"t": round(time.time() - t_start, 1), "status": j["status"], "stage": j["stage"], "pct": [p["pct"] for p in j.get("progress", [])], "eta": j.get("eta_seconds")})
            print(trail[-1])
            last = cur
        if j["status"] in ("done", "degraded", "failed", "cancelled"):
            break
        time.sleep(a.poll)
    run["wall_s"] = round(time.time() - t_start, 1)
    run["trail"] = trail
    run["final"] = {k: v for k, v in j.items() if k != "result"}
    run["logins"] = api.logins
    save()
    print("final", j["status"], "wall", run["wall_s"], "credits", j.get("credits"))
    if j["status"] in ("done", "degraded"):
        for v in j["result"]["videos"]:
            for key_, name in (("result_url", "result.json"), ("summary_video_url", "summary.mp4")):
                if v.get(key_):
                    with urllib.request.urlopen(v[key_], timeout=600) as r, open(os.path.join(a.out, name), "wb") as f:
                        f.write(r.read())
    else:
        print("failure:", json.dumps({k: j.get(k) for k in ("error_code", "retry_kind", "user_message", "can_retry")}))


if __name__ == "__main__":
    main()
