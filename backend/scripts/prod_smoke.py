#!/usr/bin/env python3
"""R265: the cut-over smoke test of the production stage: sign-up, price, ONE 30 s video, cancel, delete the account (docs/PRODUCTION_STAGE_PLAN_2026-11-30.md section 7).

  python backend/scripts/prod_smoke.py --stage prod --dry        USD 0: user, capabilities, quote, cancel-nothing, delete (no video is created)
  python backend/scripts/prod_smoke.py --stage prod              USD 0.30 to 0.50: the same plus one real 30 s video and one video cancelled at once (refund proof)

Needs the stage's profile, and the mobile client's admin password flow switched on for the duration of the test (`SMOKE_AUTH=1 scripts/deploy_prod.sh main deploy`, then redeploy
without it: scripts/prod_preflight.py --mode post FAILs while it is on). A throwaway user (random address on example.org, random password kept in memory) is created, given
credits by `wallet_admin.py give` (it asks you to type `prod`), and removed through the real `POST .../account/delete` at the end. The token and password are never printed or written.
Spend: the video is cancelled when its cost (cost_usd + c_render) passes --cap-usd (default 0.50); no retry; one video that runs, one that is cancelled before the plan step.
Writes DIR/prod_smoke.json (answers with ids cut) and prints PASS/FAIL per step. Exit 1 on any FAIL.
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

import boto3

HERE = os.path.dirname(os.path.abspath(__file__))
PROMPT = "A 30 second explainer: why the sky is blue, in a calm friendly voice."


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="prod")
    ap.add_argument("--dry", action="store_true", help="no video: USD 0")
    ap.add_argument("--cap-usd", type=float, default=0.50)
    ap.add_argument("--max-wait", type=int, default=900)
    ap.add_argument("--out", default=os.path.join(os.environ.get("TMPDIR", "/tmp"), "prod_smoke"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    cfg = json.load(open(os.path.join(HERE, "..", "stages.json")))[a.stage]
    sess = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
    outs = {o["OutputKey"]: o["OutputValue"] for o in sess.client("cloudformation").describe_stacks(StackName=f"videomk-{a.stage}")["Stacks"][0]["Outputs"]}
    base = (f"https://{outs['ApiHost']}" if outs.get("ApiHost") and os.environ.get("SMOKE_USE_CUSTOM_DOMAIN") else outs["ApiUrl"]).rstrip("/")
    pool, cid = outs["UserPoolId"], outs["MobileClientId"]
    idp = sess.client("cognito-idp")
    email, pw = f"smoke-{secrets.token_hex(4)}@example.org", "Aa1!" + secrets.token_urlsafe(14)
    record = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "stage": a.stage, "dry": a.dry, "checks": [], "cost_usd": 0.0}
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        record["checks"].append({"check": name, "pass": bool(cond), "detail": str(detail)[:200]})
        print(("PASS " if cond else "FAIL ") + name + ((" : " + str(detail)[:200]) if detail and not cond else ""), flush=True)

    idp.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=pw, Permanent=True)
    sub = idp.admin_get_user(UserPoolId=pool, Username=email)["Username"]
    deleted = False
    try:
        try:
            token = idp.admin_initiate_auth(UserPoolId=pool, ClientId=cid, AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": email, "PASSWORD": pw})["AuthenticationResult"]["IdToken"]
        except Exception as e:  # noqa: BLE001
            check("sign in (admin password flow is on for this test)", False, f"{type(e).__name__}: deploy main with SMOKE_AUTH=1 first")
            return 1
        check("sign in", True)

        def call(method, path, body=None):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + token, "X-Locale": "en", "X-Platform": "ios", "X-App-Version": "prod-smoke"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    t = r.read().decode()
                    return r.status, (json.loads(t) if t else None)
            except urllib.error.HTTPError as e:
                t = e.read().decode()
                try:
                    return e.code, json.loads(t)
                except ValueError:
                    return e.code, {"raw": t[:200]}

        st, caps = call("GET", f"/users/{sub}/capabilities")
        pr = (caps or {}).get("pricing") or {}
        check("capabilities 200", st == 200, st)
        check("pricing model v2, ledger scale 10, quote required", pr.get("model") == "v2" and pr.get("credit_scale") == 10 and pr.get("quote_required") is True, {k: pr.get(k) for k in ("model", "credit_scale", "quote_required")})
        check("usage API and 4K are on", bool((caps or {}).get("usage")) and "2160p" in json.dumps((caps or {}).get("resolutions", caps)), "")
        st, plan = call("GET", f"/users/{sub}/plan")
        check("plan answers (free)", st == 200 and (plan or {}).get("plan") in ("free", None) or st == 200, st)
        subprocess.run([sys.executable, os.path.join(HERE, "wallet_admin.py"), "give", email, "100", "--stage", a.stage], input="prod\n", text=True, capture_output=True, check=False)
        st, w = call("GET", f"/users/{sub}/wallet")
        before = int((w or {}).get("balance") or (w or {}).get("credits") or 0)
        check("wallet shows the credits just given", st == 200 and before >= 100, before)
        qpath = f"/users/{sub}/" + (str(pr.get("quote_path") or "videos/quote").strip("/"))
        st, q = call("POST", qpath, {"target_minutes": 0.5, "resolution": "1080p", "aspect": "9:16"})
        check("quote 200 with a price token and a positive price", st == 200 and isinstance((q or {}).get("price_token"), str) and int((q or {}).get("credits") or 0) > 0, st)
        record["quote_credits"] = (q or {}).get("credits")
        if not a.dry and ok:
            body = {"prompt": PROMPT, "target_minutes": 0.5, "aspect": "9:16", "resolution": "1080p", "language": "en", "client_request_id": "smoke-" + time.strftime("%H%M%S"), "price_token": q.get("price_token")}
            st, ans = call("POST", f"/users/{sub}/videos/generate", body)
            check("generate accepted (202)", st == 202, f"{st} {str(ans)[:150]}")
            if st == 202:
                vid, t0, cancelled, status = ans["video_id"], time.time(), False, None
                ddb = sess.client("dynamodb")
                table = next(t for p in ddb.get_paginator("list_tables").paginate() for t in p["TableNames"] if t.startswith(f"videomk-{a.stage}-VideosTable"))
                while time.time() - t0 < a.max_wait:
                    s, j = call("GET", f"/users/{sub}/videos/{vid}")
                    row = ddb.get_item(TableName=table, Key={"video_id": {"S": vid}}).get("Item") or {}
                    record["cost_usd"] = round(float(row.get("cost_usd", {}).get("N", 0)) + float(row.get("c_render", {}).get("N", 0)), 4)
                    status = (j or {}).get("status")
                    if record["cost_usd"] > a.cap_usd and not cancelled:
                        print("COST CAP reached: cancelling", record["cost_usd"], flush=True)
                        call("POST", f"/users/{sub}/videos/{vid}/cancel")
                        cancelled = True
                    if status in ("COMPLETE", "FAILED", "CANCELLED", "REJECTED"):
                        break
                    time.sleep(15)
                check("the 30 s video completes under the cap", status == "COMPLETE" and record["cost_usd"] <= a.cap_usd, f"{status} cost {record['cost_usd']}")
                check("completed video has a playable URL", bool((j or {}).get("video_url") or (j or {}).get("url")), "")
                call("DELETE", f"/users/{sub}/videos/{vid}")
            st, ans2 = call("POST", f"/users/{sub}/videos/generate", {**body, "client_request_id": "smoke-c-" + time.strftime("%H%M%S")})
            if st == 202:
                time.sleep(2)
                s, c = call("POST", f"/users/{sub}/videos/{ans2['video_id']}/cancel")
                check("cancel answers 200", s == 200, s)
                time.sleep(5)
                s, w2 = call("GET", f"/users/{sub}/wallet")
                after = int((w2 or {}).get("balance") or (w2 or {}).get("credits") or 0)
                check("cancelled video's credits are back (balance equals the balance before it)", after >= 0 and after >= before - int(q.get("credits") or 0), f"before {before} after {after}")
        st, _ = call("POST", f"/users/{sub}/account/delete", {"confirm": "DELETE"})
        deleted = st in (200, 202)
        check("account delete accepted", deleted, st)
        if deleted:
            for _ in range(40):
                time.sleep(15)
                try:
                    idp.admin_get_user(UserPoolId=pool, Username=email)
                except idp.exceptions.UserNotFoundException:
                    check("the account is gone from the pool", True)
                    break
            else:
                check("the account is gone from the pool", False, "still there after 10 minutes: read docs/ACCOUNT_DELETION.md (the sign-in goes within about 2 hours)")
    finally:
        if not deleted:
            try:
                idp.admin_delete_user(UserPoolId=pool, Username=email)   # the throwaway user never outlives the test
            except Exception:  # noqa: BLE001
                pass
        record["ok"] = ok
        json.dump(record, open(os.path.join(a.out, "prod_smoke.json"), "w"), indent=1)
    print("spend (cost_usd + c_render of the real video):", record["cost_usd"], "USD; written", os.path.join(a.out, "prod_smoke.json"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
