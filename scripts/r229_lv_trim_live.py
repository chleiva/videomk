#!/usr/bin/env python3
"""R229: two live checks of the long-video summariser on QA through the REAL customer HTTP path (throwaway Cognito user, access token, API Gateway authorizer, lv API).

  python scripts/r229_lv_trim_live.py --work DIR --secrets DIR setup
  python scripts/r229_lv_trim_live.py --work DIR --secrets DIR short  --video short15.mp4          # check 1 (ONE paid job, about USD 0.02)
  python scripts/r229_lv_trim_live.py --work DIR --secrets DIR trimfree --video nasa30.mp4        # upload + free quotes + bad trims + capabilities (no paid call)
  python scripts/r229_lv_trim_live.py --work DIR --secrets DIR trimrun                            # check 2 (ONE paid job, about USD 0.08)
  python scripts/r229_lv_trim_live.py --work DIR --secrets DIR listcheck
  python scripts/r229_lv_trim_live.py --work DIR --secrets DIR cleanup

QA only. Never prints a token or password (the password lives in a 0600 file under --secrets, deleted at cleanup). One job per paid step, no retry loop. State (ids, answers without signed links) goes to WORK/state.json.
"""
import argparse
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

import boto3
from boto3.dynamodb.conditions import Key

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lv_live_run import post_file  # noqa: E402

POOL_FN = "VideoGenerationSFLauncher"


class Ctx:
    def __init__(self, a):
        self.a = a
        cfg = json.load(open(os.path.join(HERE, "..", "backend", "stages.json")))["qa"]
        self.cfg = cfg
        self.sess = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
        cf = self.sess.client("cloudformation")
        self.outs = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName="videomk-qa-lv")["Stacks"][0]["Outputs"]}
        self.main_outs = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName="videomk-qa")["Stacks"][0]["Outputs"]}
        self.lam = self.sess.client("lambda")
        env = self.lam.get_function_configuration(FunctionName=POOL_FN)["Environment"]["Variables"]
        self.env = env
        self.pool = env["USER_POOL_ID"]
        self.idp = self.sess.client("cognito-idp")
        self.ddb = self.sess.resource("dynamodb")
        self.s3 = self.sess.client("s3")
        self.bucket = self.outs["LvBucket"]
        self.jobs_t = self.ddb.Table(self.outs["LvJobsTable"])
        self.wallet_t = self.ddb.Table(env["WALLET_TABLE"])
        self.ent_t = self.ddb.Table(env["ENTITLEMENTS_TABLE"])
        os.makedirs(a.work, exist_ok=True)
        self.state_path = os.path.join(a.work, "state.json")
        self.state = json.load(open(self.state_path)) if os.path.exists(self.state_path) else {}
        self.tok = None
        self.tok_at = 0.0
        self.idtok = None

    def save(self):
        json.dump(self.state, open(self.state_path, "w"), indent=1, default=str)

    def creds(self):
        d = self.a.secrets
        return open(os.path.join(d, "email")).read().strip(), open(os.path.join(d, "pw")).read().strip()

    def client_id(self):
        cl = self.idp.list_user_pool_clients(UserPoolId=self.pool, MaxResults=20)["UserPoolClients"]
        return [c["ClientId"] for c in cl if "Mobile" in c["ClientName"]][0]

    def login(self):
        email, pw = self.creds()
        r = self.idp.admin_initiate_auth(UserPoolId=self.pool, ClientId=self.client_id(), AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": email, "PASSWORD": pw})["AuthenticationResult"]
        self.tok, self.idtok, self.tok_at = r["AccessToken"], r["IdToken"], time.time()

    def token(self):
        if not self.tok or time.time() - self.tok_at > 2400:
            self.login()
        return self.tok

    def call(self, method, path, body=None, base=None, auth=True, token="access"):
        h = {"Content-Type": "application/json", "X-Locale": "en"}
        if auth:
            self.token()
            h["Authorization"] = "Bearer " + (self.tok if token == "access" else self.idtok)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request((base or self.outs["LvApiUrl"]).rstrip("/") + path, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                txt = r.read().decode()
                return r.status, (json.loads(txt) if txt else None)
        except urllib.error.HTTPError as e:
            txt = e.read().decode()
            try:
                return e.code, json.loads(txt)
            except ValueError:
                return e.code, {"raw": txt[:200]}

    def admin(self, *args):
        env = dict(os.environ, AWS_PROFILE=self.cfg["profile"], AWS_REGION=self.cfg["region"])
        r = subprocess.run([sys.executable, os.path.join(HERE, "..", "backend", "scripts", "wallet_admin.py"), *args, "--stage", "qa"], capture_output=True, text=True, env=env)
        if r.returncode:
            sys.exit("wallet_admin failed: " + r.stderr[-300:])
        return r.stdout


def strip_links(o):
    if isinstance(o, dict):
        return {k: ("<signed link>" if k.endswith("_url") and isinstance(v, str) else strip_links(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [strip_links(x) for x in o]
    return o


def balance(c):
    st, q = c.call("POST", "/long-videos/quote", {"videos": [{"minutes": 0.5}]})
    assert st == 200, (st, q)
    return q["balance"]


def upload(c, path):
    size = os.path.getsize(path)
    t0 = time.time()
    st, slot = c.call("POST", "/long-videos/upload-slot", {"size_bytes": size, "content_type": "video/mp4"})
    assert st == 201, (st, slot)
    post_file(slot["upload"], path, "video/mp4")
    print("uploaded", size, "bytes in", round(time.time() - t0, 1), "s")
    return slot["upload_id"], round(time.time() - t0, 1)


def run_job(c, name, body, poll=10, max_wait=1500):
    t0 = time.time()
    b0 = balance(c)
    st, job = c.call("POST", "/long-videos", body)
    print("start", st, json.dumps(strip_links(job))[:900])
    c.state[name] = {"balance_before": b0, "start_status": st, "start": strip_links(job), "start_body": {k: v for k, v in body.items()}}
    c.save()
    if st != 202:
        return None
    jid = job["id"]
    c.state[name]["job_id"] = jid
    st2, dup = c.call("POST", "/long-videos", body)
    c.state[name]["start_again"] = {"status": st2, "duplicate": (dup or {}).get("duplicate"), "same_id": (dup or {}).get("id") == jid}
    print("start again", c.state[name]["start_again"])
    trail, last, j = [], None, None
    while time.time() - t0 < max_wait:
        st, j = c.call("GET", f"/long-videos/{jid}")
        if st != 200:
            print("poll", st, j)
            time.sleep(poll)
            continue
        cur = (j["status"], j["stage"], tuple(p["pct"] for p in j.get("progress", [])))
        if cur != last:
            trail.append({"t": round(time.time() - t0, 1), "status": j["status"], "stage": j["stage"], "pct": [p["pct"] for p in j.get("progress", [])], "eta": j.get("eta_seconds")})
            print(trail[-1])
            last = cur
        if j["status"] in ("done", "degraded", "failed", "cancelled"):
            break
        time.sleep(poll)
    c.state[name]["wall_s"] = round(time.time() - t0, 1)
    c.state[name]["trail"] = trail
    c.state[name]["final"] = strip_links(j)
    c.state[name]["balance_after"] = balance(c)
    c.save()
    print("final", j["status"], "wall", c.state[name]["wall_s"], "credits", j.get("credits"), "balance", b0, "->", c.state[name]["balance_after"])
    if j["status"] in ("done", "degraded"):
        for v in j["result"]["videos"]:
            for key_, fn in ((("result_url"), f"{name}_result.json"), ("summary_video_url", f"{name}_summary.mp4")):
                if v.get(key_):
                    with urllib.request.urlopen(v[key_], timeout=600) as r, open(os.path.join(c.a.work, fn), "wb") as f:
                        f.write(r.read())
    else:
        print("failure:", json.dumps({k: j.get(k) for k in ("error_code", "retry_kind", "user_message", "can_retry")}))
    row = c.jobs_t.get_item(Key={"job_id": jid}, ConsistentRead=True)["Item"]
    c.state[name]["job_row"] = {k: (str(v) if not isinstance(v, (str, int, float, bool, type(None))) else v) for k, v in row.items() if k not in ("user_id",)}
    c.save()
    return j


def cmd_setup(c):
    email = f"lvtest-r229-{uuid.uuid4().hex[:8]}@example.com"
    pw = secrets.token_urlsafe(18) + "Aa1!"
    os.makedirs(c.a.secrets, exist_ok=True)
    os.chmod(c.a.secrets, 0o700)
    for n, v in (("email", email), ("pw", pw)):
        p = os.path.join(c.a.secrets, n)
        with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write(v)
    c.idp.admin_create_user(UserPoolId=c.pool, Username=email, UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}], MessageAction="SUPPRESS")
    c.idp.admin_set_user_password(UserPoolId=c.pool, Username=email, Password=pw, Permanent=True)
    u = c.idp.admin_get_user(UserPoolId=c.pool, Username=email)
    sub = [x["Value"] for x in u["UserAttributes"] if x["Name"] == "sub"][0]
    c.state["sub"] = sub
    c.state["email"] = email
    c.save()
    c.admin("plan", sub, "--plan", "pro")
    c.admin("give", sub, "10")
    c.login()
    print("user created, sub", sub, "balance", balance(c))


def cmd_short(c, a):
    print("EXPECTED COST about USD 0.02 (15 s source: Transcribe 0.0015 + Bedrock ~0.015 + compute)")
    uid, up_s = upload(c, a.video)
    st, q = c.call("POST", "/long-videos/quote", {"videos": [{"upload_id": uid}]})
    c.state["short_quote"] = {"status": st, "answer": q}
    print("quote", st, json.dumps(q))
    c.save()
    assert st == 200 and q.get("ok"), "quote not ok"
    body = {"videos": [{"upload_id": uid, "name": "short15.mp4"}], "prompt": "", "language": "en", "client_request_id": "r229-short-" + uuid.uuid4().hex[:10]}
    run_job(c, "short", body, poll=5, max_wait=600)


def cmd_trimfree(c, a):
    uid, up_s = upload(c, a.video)
    c.state["trim_upload_id"], c.state["trim_upload_s"] = uid, up_s
    dur = float(a.duration)
    st, qu = c.call("POST", "/long-videos/quote", {"videos": [{"upload_id": uid}]})
    c.state["quote_untrimmed"] = {"status": st, "answer": qu}
    print("quote untrimmed", st, json.dumps(qu))
    st, qt = c.call("POST", "/long-videos/quote", {"videos": [{"upload_id": uid, "trim": {"start_s": 600, "end_s": 1200}}]})
    c.state["quote_trimmed"] = {"status": st, "answer": qt}
    print("quote trimmed", st, json.dumps(qt))
    bad = {
        "end_le_start": {"start_s": 900, "end_s": 900},
        "end_lt_start": {"start_s": 1200, "end_s": 600},
        "start_negative": {"start_s": -1, "end_s": 600},
        "end_beyond_by_3s": {"start_s": 600, "end_s": dur + 3.0},
        "len_under_5s": {"start_s": 600, "end_s": 603},
        "start_past_end": {"start_s": dur + 10, "end_s": dur + 40},
        "strings": {"start_s": "600", "end_s": "1200"},
        "not_object": [600, 1200],
    }
    res = {}
    b0 = balance(c)
    for k, t in bad.items():
        st, r = c.call("POST", "/long-videos/quote", {"videos": [{"upload_id": uid, "trim": t}]})
        res[k] = {"quote_status": st, "code": (r or {}).get("code")}
    # and through Start (nothing charged, no job)
    st, r = c.call("POST", "/long-videos", {"videos": [{"upload_id": uid, "trim": {"start_s": 1200, "end_s": 600}}], "client_request_id": "r229-bad-" + uuid.uuid4().hex[:8]})
    res["start_inverted"] = {"status": st, "code": (r or {}).get("code"), "message": (r or {}).get("message")}
    # clamp: an end 1.5 s past the duration is accepted (quote only)
    st, r = c.call("POST", "/long-videos/quote", {"videos": [{"upload_id": uid, "trim": {"start_s": 1500, "end_s": dur + 1.5}}]})
    res["end_beyond_by_1_5s_clamped"] = {"quote_status": st, "trim": ((r or {}).get("videos") or [{}])[0].get("trim")}
    res["balance_unchanged"] = balance(c) == b0
    c.state["bad_trims"] = res
    c.save()
    print(json.dumps(res, indent=1))
    # capabilities (main API, ID token)
    st, cap = c.call("GET", f"/users/{c.state['sub']}/capabilities", base=c.main_outs["ApiUrl"], token="id")
    c.state["capabilities_status"] = st
    c.state["capabilities_long_video"] = (cap or {}).get("long_video")
    c.save()
    print("capabilities", st, json.dumps((cap or {}).get("long_video")))


def cmd_trimrun(c, a):
    print("EXPECTED COST about USD 0.08 (Transcribe ~600 s = 0.06, Bedrock ~0.03, compute ~0.01)")
    uid = c.state["trim_upload_id"]
    body = {"videos": [{"upload_id": uid, "name": "startalk30.mp4", "trim": {"start_s": 600, "end_s": 1200}}], "prompt": "the main points", "language": "en", "target_seconds": 120,
            "client_request_id": "r229-trim-" + uuid.uuid4().hex[:10]}
    run_job(c, "trim", body, poll=10, max_wait=1200)


def cmd_listcheck(c, a):
    out = {}
    st, p1 = c.call("GET", "/long-videos?limit=1")
    out["page1"] = {"status": st, "n": len(p1["items"]), "has_cursor": bool(p1.get("next_cursor")), "ids": [i["id"] for i in p1["items"]], "source": [i.get("source") for i in p1["items"]]}
    cur = p1.get("next_cursor")
    ids = list(out["page1"]["ids"])
    if cur:
        st, p2 = c.call("GET", "/long-videos?limit=1&cursor=" + cur)
        out["page2"] = {"status": st, "n": len(p2["items"]), "next_cursor": p2.get("next_cursor"), "ids": [i["id"] for i in p2["items"]], "source": [i.get("source") for i in p2["items"]]}
        ids += out["page2"]["ids"]
    st, full = c.call("GET", "/long-videos?limit=20")
    out["full"] = {"status": st, "n": len(full["items"]), "ids": [i["id"] for i in full["items"]], "source": [i.get("source") for i in full["items"]], "next_cursor": full.get("next_cursor")}
    out["no_dup_no_miss"] = sorted(ids) == sorted(out["full"]["ids"]) and len(set(ids)) == len(ids)
    st, bad = c.call("GET", "/long-videos?limit=1&cursor=abc.def")
    out["bad_cursor"] = {"status": st, "code": (bad or {}).get("code")}
    c.state["list"] = out
    c.save()
    print(json.dumps(out, indent=1))


def cmd_cleanup(c, a):
    sub = c.state.get("sub")
    rep = {}
    if sub:
        jobs = []
        r = c.jobs_t.query(IndexName="by_user", KeyConditionExpression=Key("user_id").eq(sub))
        jobs = [i["job_id"] for i in r["Items"]]
        for jid in jobs:
            c.jobs_t.delete_item(Key={"job_id": jid})
        prefixes = [f"orig/{sub}/", f"work/{sub}/"] + [f"{p}/{j}/" for j in jobs for p in ("work", "res", "lv-scratch", "render")]
        n = 0
        for pfx in prefixes:
            for page in c.s3.get_paginator("list_objects_v2").paginate(Bucket=c.bucket, Prefix=pfx):
                for o in page.get("Contents", []):
                    c.s3.delete_object(Bucket=c.bucket, Key=o["Key"])
                    n += 1
        for it in c.wallet_t.query(KeyConditionExpression=Key("user_id").eq(sub), ConsistentRead=True)["Items"]:
            c.wallet_t.delete_item(Key={"user_id": sub, "sk": it["sk"]})
        c.ent_t.delete_item(Key={"user_id": sub})
        rep = {"jobs_deleted": len(jobs), "s3_objects_deleted": n}
        rep["wallet_rows_left"] = len(c.wallet_t.query(KeyConditionExpression=Key("user_id").eq(sub), ConsistentRead=True)["Items"])
        rep["jobs_left"] = len(c.jobs_t.query(IndexName="by_user", KeyConditionExpression=Key("user_id").eq(sub))["Items"])
        rep["entitlement_left"] = "Item" in c.ent_t.get_item(Key={"user_id": sub}, ConsistentRead=True)
        rep["s3_left"] = sum(len(page.get("Contents", [])) for p in prefixes for page in c.s3.get_paginator("list_objects_v2").paginate(Bucket=c.bucket, Prefix=p))
    try:
        email, _ = c.creds()
        c.idp.admin_delete_user(UserPoolId=c.pool, Username=email)
        rep["cognito_user_deleted"] = True
    except Exception as e:  # noqa: BLE001
        rep["cognito_user_deleted"] = str(e)[:120]
    for n in ("email", "pw"):
        try:
            os.remove(os.path.join(c.a.secrets, n))
        except OSError:
            pass
    c.state["cleanup"] = rep
    c.save()
    print(json.dumps(rep, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--secrets", required=True)
    ap.add_argument("cmd", choices=["setup", "short", "trimfree", "trimrun", "listcheck", "cleanup"])
    ap.add_argument("--video")
    ap.add_argument("--duration", default="1816.171")
    a = ap.parse_args()
    c = Ctx(a)
    {"setup": lambda: cmd_setup(c), "short": lambda: cmd_short(c, a), "trimfree": lambda: cmd_trimfree(c, a), "trimrun": lambda: cmd_trimrun(c, a), "listcheck": lambda: cmd_listcheck(c, a), "cleanup": lambda: cmd_cleanup(c, a)}[a.cmd]()


if __name__ == "__main__":
    main()
