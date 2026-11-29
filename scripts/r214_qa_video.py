#!/usr/bin/env python3
"""ONE real QA video through the customer HTTP path (R214): Cognito admin-initiate-auth on the mobile client for a throwaway QA user -> POST generate -> poll -> download.

  AWS_PROFILE=qa AWS_REGION=eu-west-1 python3 scripts/r214_qa_video.py --email-file F --password-file F --out DIR

Cartoon look, cast parrot + turtle + fox (a conversation), extra `board`, 3 minutes, 16:9, 1080p. ONE POST, no retry, no parallel call. QA only.
The access token stays in memory (never printed or written); the signed video link is used to download the mp4 and is not stored.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

import boto3

STACK = "videomk-qa"
PROMPT = ("A parrot, a turtle and a fox chat about how bees make honey. They explain it to each other in three parts: where the nectar comes from, what happens "
          "inside the hive, and why honey keeps for years. One of them shows a board with the title 'From flower to honey' and a short list of the steps.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email-file", required=True)
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=3.0)
    ap.add_argument("--poll", type=int, default=20)
    ap.add_argument("--max-wait", type=int, default=2400)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sess = boto3.Session(profile_name="qa", region_name="eu-west-1")
    outs = {o["OutputKey"]: o["OutputValue"] for o in sess.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}
    base = outs["ApiUrl"].rstrip("/")
    pool, cid = outs["UserPoolId"], outs["MobileClientId"]
    idp = sess.client("cognito-idp")
    email, pw = open(a.email_file).read().strip(), open(a.password_file).read().strip()
    r = idp.admin_initiate_auth(UserPoolId=pool, ClientId=cid, AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": email, "PASSWORD": pw})
    tok = r["AuthenticationResult"]["IdToken"]   # the main API uses a Cognito user-pool authorizer: it takes the ID token
    sub = idp.admin_get_user(UserPoolId=pool, Username=email)["Username"]

    def call(method, path, body=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok, "X-Locale": "en"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                t = resp.read().decode()
                return resp.status, json.loads(t) if t else None
        except urllib.error.HTTPError as e:
            t = e.read().decode()
            try:
                return e.code, json.loads(t)
            except ValueError:
                return e.code, {"raw": t[:200]}

    body = {"prompt": PROMPT, "target_minutes": a.minutes, "look": "cartoon", "cast": ["parrot", "turtle", "fox"], "extras": ["board"], "aspect": "16:9", "resolution": "1080p", "language": "en",
            "client_request_id": "r214-" + time.strftime("%H%M%S")}
    t0 = time.time()
    st, ans = call("POST", f"/users/{sub}/videos/generate", body)
    print("generate", st, json.dumps(ans)[:400], flush=True)
    run = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "user_id": sub, "request": {k: v for k, v in body.items()}, "generate": {"status": st, "answer": ans}}
    json.dump(run, open(os.path.join(a.out, "run.json"), "w"), indent=1)
    if st != 202:
        sys.exit("start refused; nothing retried")
    vid = ans["video_id"]
    last = None
    while time.time() - t0 < a.max_wait:
        st, j = call("GET", f"/users/{sub}/videos/{vid}")
        key = (st, (j or {}).get("status"), json.dumps((j or {}).get("making"), sort_keys=True)[:200])
        if key != last:
            print(round(time.time() - t0), st, (j or {}).get("status"), json.dumps((j or {}).get("making"))[:200], flush=True)
            last = key
        if st == 200 or (j or {}).get("status") in ("FAILED", "CANCELLED", "REJECTED"):
            break
        time.sleep(a.poll)
    run.update({"video_id": vid, "wall_s": round(time.time() - t0), "final_status": st, "final": {k: v for k, v in (j or {}).items() if k != "url"}})
    json.dump(run, open(os.path.join(a.out, "run.json"), "w"), indent=1)
    if st == 200 and j.get("url"):
        urllib.request.urlretrieve(j["url"], os.path.join(a.out, "video.mp4"))
        print("downloaded", os.path.getsize(os.path.join(a.out, "video.mp4")), "bytes")
    print("done", vid, "status", (j or {}).get("status"), "wall_s", run["wall_s"])


if __name__ == "__main__":
    main()
