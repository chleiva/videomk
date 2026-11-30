#!/usr/bin/env python3
"""R253: does the QA server answer the way the Android client reads it for WHOLE-FILE phone videos? USD 0: no video is created, nothing is charged, no model, speech or render call.

  AWS_PROFILE=qa python3 scripts/r253_whole_probe.py --out DIR

Creates a throwaway Cognito user (random email and password, kept in memory only), reads `GET capabilities` (`video_upload.whole_file`, `understands_long_videos`, `whole_file_limits`) and asks
`POST videos/quote` for a request with a 20-minute video DECLARED (not uploaded). It also asks the library's raw-video slot route once with a deliberately wrong `transient` value ("yes"): a server that knows the
field refuses it with `bad_request` BEFORE anything is reserved (so nothing is created); a server that does not know the field would answer with a slot instead (the check then fails). Then deletes the user.
The token and the password are never printed or written. Writes DIR/whole_probe.json and prints one line per check. Exit code 1 when a check fails.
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
    email, pw = f"r253-{secrets.token_hex(4)}@example.org", "Aa1!" + secrets.token_urlsafe(14)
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
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + token, "X-Locale": "en", "X-Platform": "android", "X-App-Version": "r253-probe"})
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
        vu = caps.get("video_upload") if isinstance(caps, dict) else None
        check("video_upload is present", isinstance(vu, dict), vu)
        vu = vu if isinstance(vu, dict) else {}
        check("video_upload.whole_file is the boolean true (the app reads only a real true)", vu.get("whole_file") is True, vu.get("whole_file"))
        check("video_upload.understands_long_videos is a boolean", isinstance(vu.get("understands_long_videos"), bool), vu.get("understands_long_videos"))
        lim = vu.get("whole_file_limits") if isinstance(vu.get("whole_file_limits"), dict) else {}
        for k in ("max_bytes", "max_seconds", "light_seconds", "transient_days", "transient_bytes"):
            check(f"whole_file_limits.{k} is a positive number", isinstance(lim.get(k), (int, float)) and not isinstance(lim.get(k), bool) and lim[k] > 0, lim.get(k))
        check("whole_file_limits.upload is library_raw_multipart and flag is transient", lim.get("upload") == "library_raw_multipart" and lim.get("flag") == "transient", (lim.get("upload"), lim.get("flag")))
        record["capabilities"] = {"video_upload": {k: vu.get(k) for k in ("enabled", "available", "used_seconds", "whole_file", "understands_long_videos", "whole_file_limits")}}

        # the slot route knows `transient`: a wrong type is refused per item BEFORE anything is reserved
        st, ans = call("POST", f"/users/{sub}/library/items", {"items": [{"size_bytes": 2_000_000, "content_type": "video/mp4", "transient": "yes"}]})
        item = ((ans or {}).get("items") or [{}])[0] if isinstance(ans, dict) else {}
        check("the raw slot route refuses a non-boolean `transient` (bad_request), so it knows the field", (st == 400 and (ans or {}).get("code") == "bad_request") or item.get("code") == "bad_request", (st, str(ans)[:200]))
        record["transient_probe"] = {"http": st, "answer": str(ans)[:300]}

        path = f"/users/{sub}/videos/quote"
        cases = {
            "declared_20min_video": {"target_minutes": 2.0, "resolution": "1080p", "declared": {"photos": 10, "videos": [1214.0]}},
            "declared_4h_video": {"target_minutes": 3.0, "resolution": "1080p", "declared": {"photos": 0, "videos": [14400.0]}},
            "declared_short_clip": {"target_minutes": 1.0, "resolution": "1080p", "declared": {"photos": 3, "videos": [14.0]}},
        }
        for name, body in cases.items():
            st, q = call("POST", path, body)
            check(f"{name}: 200", st == 200, (st, str(q)[:160]))
            if st != 200 or not isinstance(q, dict):
                continue
            red = dict(q)
            red["price_token"] = "<cut>" if q.get("price_token") else None
            record["quotes"][name] = red
            eta = q.get("eta_seconds") or {}
            check(f"{name}: credits whole number, eta.high >= eta.low > 0", isinstance(q.get("credits"), int) and isinstance(eta.get("high"), (int, float)) and eta["high"] >= eta["low"] > 0, (q.get("credits"), eta))
            cap = q.get("capacity") or {}
            check(f"{name}: capacity fields present", all(k in cap for k in ("fits_all", "photos_fit", "clips_fit", "would_leave_out", "suggested_minutes")), cap)
        long, short = record["quotes"].get("declared_20min_video") or {}, record["quotes"].get("declared_short_clip") or {}
        check("a declared 20-minute video has a longer time estimate than a declared short clip", ((long.get("eta_seconds") or {}).get("high") or 0) > ((short.get("eta_seconds") or {}).get("high") or 1e9), (long.get("eta_seconds"), short.get("eta_seconds")))
        check("the quote is not refused for the length of a declared video (no issue about it)", not any("long" in str(i.get("code")) for i in (long.get("issues") or [])), long.get("issues"))
    finally:
        try:
            idp.admin_delete_user(UserPoolId=pool, Username=email)
            record["user_deleted"] = True
        except Exception as e:   # noqa: BLE001
            record["user_deleted"] = repr(e)[:80]
        json.dump(record, open(os.path.join(a.out, "whole_probe.json"), "w"), indent=1, default=str)
    print("user deleted:", record.get("user_deleted"), "| checks:", sum(1 for c in record["checks"] if c["pass"]), "of", len(record["checks"]), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
