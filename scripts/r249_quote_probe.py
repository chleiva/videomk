#!/usr/bin/env python3
"""R249: does the QA server answer `POST /users/{me}/videos/quote` and `GET capabilities` the way the Android client reads them? USD 0: no video is created, nothing is charged, no model or render call.

  AWS_PROFILE=qa python3 scripts/r249_quote_probe.py --out DIR

Creates a throwaway Cognito user (random email and password, kept in memory only), logs in with ADMIN_USER_PASSWORD_AUTH on the mobile app client, reads the capabilities (`quote`, `pricing`), asks the quote
for five requests (a plain minute; 75 declared photos and 22 declared videos at 30 s; the same at 2 minutes; 4K; a request the free plan refuses) and checks every field the app's parser
(`core/Quote.kt`, `core/CreateModels.kt`) reads: presence, type, and the rules the screens rely on. Then deletes the user. The token and the password are never printed or written.
Writes DIR/quote_probe.json (the answers with the token and ids cut) and prints one line per check. Exit code 1 when a check fails.
"""
import argparse
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request

import boto3

STACK = "videomk-qa"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sess = boto3.Session(profile_name="qa", region_name="eu-west-1")
    outs = {o["OutputKey"]: o["OutputValue"] for o in sess.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}
    base, pool, cid = outs["ApiUrl"].rstrip("/"), outs["UserPoolId"], outs["MobileClientId"]
    idp = sess.client("cognito-idp")
    email, pw = f"r249-{secrets.token_hex(4)}@example.org", "Aa1!" + secrets.token_urlsafe(14)
    idp.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=pw, Permanent=True)
    sub = idp.admin_get_user(UserPoolId=pool, Username=email)["Username"]
    record = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "capabilities": {}, "quotes": {}, "checks": []}
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        record["checks"].append({"check": name, "pass": bool(cond), "detail": detail})
        print(("PASS " if cond else "FAIL ") + name + ((" : " + str(detail)) if detail and not cond else ""), flush=True)

    try:
        token = idp.admin_initiate_auth(UserPoolId=pool, ClientId=cid, AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": email, "PASSWORD": pw})["AuthenticationResult"]["IdToken"]

        def call(method, path, body=None):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + token, "X-Locale": "en", "X-Platform": "android", "X-App-Version": "r249-probe"})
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
        check("capabilities 200", st == 200, st)
        pricing = caps.get("pricing") if isinstance(caps, dict) else None
        check("capabilities.quote is the boolean true", caps.get("quote") is True, caps.get("quote"))
        check("capabilities.pricing has model, credit_scale, quote_required, quote_path, token_ttl_s, show",
              isinstance(pricing, dict) and all(k in pricing for k in ("model", "credit_scale", "quote_required", "quote_path", "token_ttl_s", "show")), pricing)
        if isinstance(pricing, dict):
            check("pricing.credit_scale is a whole number >= 1", isinstance(pricing["credit_scale"], int) and pricing["credit_scale"] >= 1, pricing["credit_scale"])
            check("pricing.quote_path is the route the app calls", str(pricing["quote_path"]).strip("/") == "videos/quote", pricing["quote_path"])
            check("pricing.show is credits", pricing["show"] == "credits", pricing["show"])
        record["capabilities"] = {"quote": caps.get("quote"), "pricing": pricing, "video_upload_used_seconds": (caps.get("video_upload") or {}).get("used_seconds"), "max_photos": caps.get("max_photos"), "plan_max_photos": caps.get("plan_max_photos")}
        path = f"/users/{sub}/" + (str(pricing.get("quote_path")).strip("/") if isinstance(pricing, dict) and pricing.get("quote_path") else "videos/quote")

        cases = {
            "plain_1min": {"target_minutes": 1.0, "resolution": "1080p"},
            "declared_75p_22v_30s": {"target_minutes": 0.5, "resolution": "1080p", "declared": {"photos": 75, "videos": [14.0] * 22}},
            "declared_75p_22v_2min": {"target_minutes": 2.0, "resolution": "1080p", "declared": {"photos": 75, "videos": [14.0] * 22}},
            "plain_4k": {"target_minutes": 1.0, "resolution": "2160p"},
            "free_plan_too_many": {"target_minutes": 0.5, "resolution": "1080p", "declared": {"photos": 60, "videos": []}},
            # R287: the Auto length through the REAL front door (API Gateway checks the request model before the launcher; it refused the word auto until 30 Nov)
            "auto_length_10p_3v": {"target_minutes": "auto", "resolution": "1080p", "declared": {"photos": 10, "videos": [12.0] * 3}},
        }
        for name, body in cases.items():
            st, q = call("POST", path, body)
            check(f"{name}: 200", st == 200, (st, str(q)[:160]))
            if st != 200 or not isinstance(q, dict):
                continue
            red = dict(q)
            red["price_token"] = "<cut>" if q.get("price_token") else None
            record["quotes"][name] = red
            check(f"{name}: credits is a whole number >= 0", isinstance(q.get("credits"), int) and q["credits"] >= 0, q.get("credits"))
            check(f"{name}: balance is a whole number or null, enough a boolean or null", (q.get("balance") is None or isinstance(q["balance"], int)) and (q.get("enough") is None or isinstance(q["enough"], bool)), (q.get("balance"), q.get("enough")))
            eta = q.get("eta_seconds") or {}
            check(f"{name}: eta_seconds.high >= low > 0", isinstance(eta.get("high"), (int, float)) and isinstance(eta.get("low"), (int, float)) and eta["high"] >= eta["low"] > 0, eta)
            cap = q.get("capacity") or {}
            check(f"{name}: capacity has fits_all, photos_fit, clips_fit, would_leave_out and suggested_minutes", all(k in cap for k in ("fits_all", "photos_fit", "clips_fit", "would_leave_out", "suggested_minutes")), cap)
            check(f"{name}: fits_all agrees with would_leave_out", (cap.get("fits_all") is True) == (cap.get("would_leave_out") == 0), cap)
            lim = q.get("limits") or {}
            check(f"{name}: limits has max_total and plan", "max_total" in lim and "plan" in lim, lim)
            check(f"{name}: allowed is a boolean and issues a list", isinstance(q.get("allowed"), bool) and isinstance(q.get("issues"), list), (q.get("allowed"), q.get("issues")))
            check(f"{name}: price_token is a string (the app sends it with Create)", isinstance(q.get("price_token"), str) and q["price_token"].startswith("q1."), "token missing" if not q.get("price_token") else "")
            check(f"{name}: credit_scale equals pricing.credit_scale", isinstance(pricing, dict) and q.get("credit_scale") == pricing.get("credit_scale"), (q.get("credit_scale"), pricing))
            for i in q.get("issues") or []:
                check(f"{name}: issue has code and message", isinstance(i.get("code"), str) and isinstance(i.get("message"), str), i)
        qa = record["quotes"].get("auto_length_10p_3v") or {}
        check("Auto length: the quote says which length it picked (`auto` with minutes)", isinstance(qa.get("auto"), dict) and isinstance((qa.get("auto") or {}).get("minutes"), (int, float)), qa.get("auto"))
        q = record["quotes"].get("declared_75p_22v_30s") or {}
        check("75 photos and 22 videos in 30 s: the server says some would be left out", (q.get("capacity") or {}).get("would_leave_out", 0) > 0, q.get("capacity"))
        q2 = record["quotes"].get("declared_75p_22v_2min") or {}
        check("a longer length leaves out no more than a shorter one", (q2.get("capacity") or {}).get("would_leave_out", 0) <= (q.get("capacity") or {}).get("would_leave_out", 0), (q2.get("capacity"), q.get("capacity")))
        check("4K costs more than 1080p of the same length", (record["quotes"].get("plain_4k") or {}).get("credits", 0) > (record["quotes"].get("plain_1min") or {}).get("credits", 99), "")
        free = record["quotes"].get("free_plan_too_many") or {}
        check("a brand-new (Free) account: 60 attachments is an issue plan_photos, the price is still given", any(i.get("code") == "plan_photos" for i in free.get("issues") or []) and isinstance(free.get("credits"), int), free.get("issues"))
        check("a plan limit is ONE issue at a time (the first the plan check meets: length before photos); the app shows one line", len(record["quotes"].get("plain_1min", {}).get("issues") or []) <= 1, "")
    finally:
        try:
            idp.admin_delete_user(UserPoolId=pool, Username=email)
            record["user_deleted"] = True
        except Exception as e:   # noqa: BLE001
            record["user_deleted"] = repr(e)[:80]
        json.dump(record, open(os.path.join(a.out, "quote_probe.json"), "w"), indent=1, default=str)
    print("user deleted:", record.get("user_deleted"), "| checks:", sum(1 for c in record["checks"] if c["pass"]), "of", len(record["checks"]), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
