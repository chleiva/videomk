#!/usr/bin/env python3
"""R306 live check on QA (cartoon layout and motion v2): ONE short cartoon conversation from a prompt alone (invented content, no media), through the customer HTTP path, as the apps do it.
Derived from scripts/r246e_live_cartoon_vertical.py (no runtime knob is changed here: the lead sets `cartoon_layout`).

  AWS_PROFILE=qa python scripts/r306_live_cartoon.py --out DIR --aspect 9:16 --platform other --cast fox,owl [--minutes 0.5] [--cap-usd 0.45]

Creates a throwaway Cognito user (random email and password, kept only in memory), gives it the Max plan, logs in, sends ONE generate request (no retry), polls, downloads the video, reads
the plan and the cost fields, then deletes the video, the Cognito user and its rows. The token and the password are never printed or written. QA only.
"""
import argparse
import glob
import json
import mimetypes
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

import boto3

STACK = "videomk-qa"
PROMPT = "Two friends explain to children why the sea is salty. Show a short list of the three reasons on screen while they talk."


def multipart(fields, filename, data, ctype):
    b = "----r246" + uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    out.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n'.encode() + data + b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--photos", default="")
    ap.add_argument("--aspect", default="9:16")
    ap.add_argument("--platform", default="other")
    ap.add_argument("--cast", default="fox,owl")
    ap.add_argument("--clips", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=1.0)
    ap.add_argument("--cap-usd", type=float, default=0.7, help="cancel the video when its cost passes this (the hard cap of the check is 1.5)")
    ap.add_argument("--poll", type=int, default=15)
    ap.add_argument("--max-wait", type=int, default=2400)
    ap.add_argument("--keep", action="store_true", help="do not clean up (debugging)")
    ap.add_argument("--refund-check", action="store_true", help="R277: after the video is finished, ask for the one-time experimental refund (preview, real, then a second time) and print the answers (needs the knob experimental_refund_on)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sess = boto3.Session(profile_name="qa", region_name="eu-west-1")
    cf = sess.client("cloudformation")
    outs = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}
    base, pool, cid = outs["ApiUrl"].rstrip("/"), outs["UserPoolId"], outs["MobileClientId"]
    idp, ddb, s3 = sess.client("cognito-idp"), sess.client("dynamodb"), sess.client("s3")
    names = [t for p in ddb.get_paginator("list_tables").paginate() for t in p["TableNames"] if t.startswith(f"{STACK}-")]
    table = lambda part: next(t for t in names if part in t)  # noqa: E731
    run = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "steps": {}}

    def save():
        json.dump(run, open(os.path.join(a.out, "run.json"), "w"), indent=1, default=str)

    email, pw = f"r306-{secrets.token_hex(4)}@example.org", "Aa1!" + secrets.token_urlsafe(14)
    idp.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=pw, Permanent=True)
    sub = idp.admin_get_user(UserPoolId=pool, Username=email)["Username"]
    run["throwaway_user"] = sub[:8] + "..."
    video_id = None
    clip_ids = []
    _unused = lambda verb, *x: subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "scripts", "plans_admin.py"), "config", verb, *x, "--stage", "qa"],   # noqa: E731
                                           env={**os.environ, "AWS_PROFILE": "qa"}, capture_output=True, text=True)
    tok = {"v": None}
    try:
        subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "scripts", "wallet_admin.py"), "plan", sub, "--plan", "max"], check=True,
                       env={**os.environ, "AWS_PROFILE": "qa"}, capture_output=True, text=True)
        tok["v"] = idp.admin_initiate_auth(UserPoolId=pool, ClientId=cid, AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": email, "PASSWORD": pw})["AuthenticationResult"]["IdToken"]

        def call(method, url, body=None):
            req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok["v"], "X-Locale": "en"})
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    t = r.read().decode()
                    return r.status, (json.loads(t) if t else None)
            except urllib.error.HTTPError as e:
                t = e.read().decode()
                try:
                    return e.code, json.loads(t)
                except ValueError:
                    return e.code, {"raw": t[:300]}

        api = lambda m, p, b=None: call(m, base + p, b)  # noqa: E731
        media, usable, vbase = [], [], ""
        # ---- ONE generate request, no retry
        body = {"prompt": PROMPT, "target_minutes": a.minutes, "aspect": a.aspect, "resolution": "1080p", "language": "en", "look": "cartoon", "cast": a.cast.split(","), "platform": a.platform,
                "client_request_id": "r306-" + time.strftime("%H%M%S")}
        t3 = time.time()
        st, ans = api("POST", f"/users/{sub}/videos/generate", body)
        run["steps"]["generate"] = {"status": st, "answer": str(ans)[:400], "photos": len(media), "clips": len(usable), "s": round(time.time() - t3, 2)}
        print("generate", st, str(ans)[:300], flush=True)
        save()
        if st != 202:
            raise SystemExit("start refused; nothing retried")
        video_id = ans["video_id"]
        vt = table("VideosTable")
        last, cost, cancelled = None, 0.0, False
        while time.time() - t3 < a.max_wait:
            st, j = api("GET", f"/users/{sub}/videos/{video_id}")
            try:
                row = ddb.get_item(TableName=vt, Key={"video_id": {"S": video_id}}).get("Item") or {}
                cost = float(row.get("cost_usd", {}).get("N", 0)) + float(row.get("c_render", {}).get("N", 0))   # the cap counts cost_usd + c_render (c_vidup and c_stt are inside cost_usd)
            except Exception:  # noqa: BLE001
                pass
            if (j or {}).get("eta") is not None or (j or {}).get("eta_seconds") is not None:   # R259: what the card said at this moment, to compare with the real time left afterwards
                run.setdefault("eta_polls", []).append({"t": round(time.time() - t3), "status": (j or {}).get("status"), "eta": (j or {}).get("eta"), "eta_seconds": (j or {}).get("eta_seconds"), "p50": (j or {}).get("eta_seconds_p50"), "p90": (j or {}).get("eta_seconds_p90")})
            key = (st, (j or {}).get("status"), json.dumps((j or {}).get("making"), sort_keys=True)[:160])
            if key != last:
                print(round(time.time() - t3), st, (j or {}).get("status"), "cost", round(cost, 3), json.dumps((j or {}).get("making"))[:160], flush=True)
                last = key
            if cost > a.cap_usd and not cancelled:
                print("COST CAP: cancelling", cost, flush=True)
                api("POST", f"/users/{sub}/videos/{video_id}/cancel")
                cancelled = True
            if st == 200 or (j or {}).get("status") in ("FAILED", "CANCELLED", "REJECTED"):
                break
            time.sleep(a.poll)
        row = ddb.get_item(TableName=vt, Key={"video_id": {"S": video_id}}).get("Item") or {}
        flat = {k: (v.get("N") or v.get("S") or v.get("BOOL")) for k, v in row.items() if k.startswith("c_") or k in ("cost_usd", "status", "n_beats", "planner", "title", "plan", "photos_skipped", "failure_code", "stage", "credits_charged", "seconds", "duration_s", "skipped_media")}
        run.update({"video_id": video_id, "wall_s": round(time.time() - t3), "final_status": st, "row": flat, "total_cost_usd": round(cost, 4),
                    "response_fields": {k: (j or {}).get(k) for k in ("used", "left_out", "left_out_line", "title", "duration_s", "look", "planner")}})
        print("response fields", json.dumps(run["response_fields"]), flush=True)
        try:
            run["row_media_used"] = {k: (v.get("N") or v.get("S")) for k, v in (row.get("media_used", {}).get("M") or {}).items()}
        except Exception:  # noqa: BLE001
            pass
        save()
        print("row", json.dumps(flat), flush=True)
        if st == 200 and (j or {}).get("url"):
            urllib.request.urlretrieve(j["url"], os.path.join(a.out, "video.mp4"))
            pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,codec_type", "-of", "json", os.path.join(a.out, "video.mp4")], capture_output=True, text=True)
            run["ffprobe"] = json.loads(pr.stdout or "{}")
            print("downloaded", os.path.getsize(os.path.join(a.out, "video.mp4")), "bytes", json.dumps(run["ffprobe"])[:300], flush=True)
        if a.refund_check and st == 200:   # R277: the one-time credits back, as the apps ask for it
            rc = {}
            rc["capabilities"] = (api("GET", f"/users/{sub}/capabilities")[1] or {}).get("experimental")
            rc["video_before"] = (api("GET", f"/users/{sub}/videos/{video_id}")[1] or {}).get("experimental_refund")
            rc["wallet_before"] = api("GET", f"/users/{sub}/wallet")[1]
            rc["preview"] = api("POST", f"/users/{sub}/videos/{video_id}/cancel", {"action": "experimental_refund", "preview": True})
            rc["refund"] = api("POST", f"/users/{sub}/videos/{video_id}/cancel", {"action": "experimental_refund"})
            rc["second_try"] = api("POST", f"/users/{sub}/videos/{video_id}/cancel", {"action": "experimental_refund"})
            rc["video_after"] = (api("GET", f"/users/{sub}/videos/{video_id}")[1] or {}).get("experimental_refund")
            rc["capabilities_after"] = ((api("GET", f"/users/{sub}/capabilities")[1] or {}).get("experimental") or {}).get("refund")
            rc["wallet_after"] = api("GET", f"/users/{sub}/wallet")[1]
            rc["video_status_after"] = api("GET", f"/users/{sub}/videos/{video_id}")[0]
            run["refund_check"] = rc
            save()
            print("refund check", json.dumps(rc, default=str)[:3000], flush=True)
        # ---- the plan: what was used and left out
        stp, plan = api("GET", f"/users/{sub}/videos/{video_id}/plan")
        if stp == 200:
            json.dump(plan, open(os.path.join(a.out, "plan.json"), "w"), indent=1, default=str)
            p = plan.get("plan") or plan
            used = set()
            kinds = {}
            for b in p.get("beats", []):
                sc = (b.get("scene") or {})
                pr = sc.get("props") or {}
                kinds[sc.get("type")] = kinds.get(sc.get("type"), 0) + 1
                for pid in ([pr["photo"]] if pr.get("photo") else []) + list(pr.get("photos") or []):
                    used.add(pid)
            own = [(i, (b.get("scene") or {}).get("props", {}).get("user_clip")) for i, b in enumerate(p.get("beats", [])) if (b.get("scene") or {}).get("props", {}).get("user_clip")]
            stock = [(i, (b.get("scene") or {}).get("props", {}).get("clip_query")) for i, b in enumerate(p.get("beats", [])) if (b.get("scene") or {}).get("type") == "clip" and (b.get("scene") or {}).get("props", {}).get("clip_query")]
            run["own_clips_in_plan"] = {"order": own, "stock_clip_scenes": stock, "video_assets": [a_.get("id") for a_ in p.get("video_assets", [])],
                                        "beats": [{"i": i, "type": (b.get("scene") or {}).get("type"), "silent": bool(b.get("silent")), "hold": b.get("hold"), "words": len(str(b.get("narration") or "").split())} for i, b in enumerate(p.get("beats", []))]}
            print("own clips in plan", json.dumps({k: run["own_clips_in_plan"][k] for k in ("order", "stock_clip_scenes", "video_assets")}), flush=True)
            items = [m["id"] for m in p.get("media_items", [])]
            unused = (p.get("photo_story") or {}).get("unused") or []
            run["plan"] = {"photos_in_plan": len(items), "photos_used": len(used), "unused": len(unused), "unused_reasons": sorted({u.get("reason") for u in unused}), "beats": len(p.get("beats", [])),
                           "scene_types": kinds, "target_seconds": p.get("target_seconds"), "warnings_in_plan": len(p.get("warnings") or []), "warnings": [str(w)[:140] for w in (p.get("warnings") or []) if "clip" in str(w).lower()][:10]}
            print("plan", json.dumps(run["plan"]), flush=True)
        else:
            run["plan"] = {"status": stp, "answer": str(plan)[:200]}
        save()
    finally:
        if not a.keep:
            clean = {}
            try:
                if video_id:
                    clean["delete_video"] = api("DELETE", f"/users/{sub}/videos/{video_id}")[0]
            except Exception as e:  # noqa: BLE001
                clean["delete_video"] = repr(e)[:80]
            try:
                for _n, c in clip_ids:
                    call("DELETE", f"{vbase}/users/{sub}/video-uploads/{c}")
            except Exception as e:  # noqa: BLE001
                clean["clips"] = repr(e)[:80]
            try:
                bucket = f"videomk-qa-{boto3.client('sts', region_name='eu-west-1').get_caller_identity()['Account']}"   # the stage's assets bucket (backend_stack.ASSETS_BUCKET)
                n = 0
                for prefix in (f"uploads/{sub}/", f"generation/v2/{video_id}/" if video_id else "generation/v2/__none__/"):
                    for pg in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
                        keys = [{"Key": o["Key"]} for o in pg.get("Contents", [])]
                        if keys:
                            s3.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
                            n += len(keys)
                clean["s3_objects_deleted"] = n
            except Exception as e:  # noqa: BLE001
                clean["s3"] = repr(e)[:120]
            try:
                ut = table("UsageTable")
                n = 0
                for pk in (f"vidrec:{sub}", f"vidhash:{sub}", f"vidup:{sub}"):
                    for it in ddb.query(TableName=ut, KeyConditionExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": pk}}).get("Items", []):
                        ddb.delete_item(TableName=ut, Key={"user_id": it["user_id"], "day": it["day"]})
                        n += 1
                clean["usage_rows_deleted"] = n
            except Exception as e:  # noqa: BLE001
                clean["usage_rows"] = repr(e)[:80]
            for part in ("Wallet", "Entitlements"):
                try:
                    t = table(part)
                    ks = [k["AttributeName"] for k in ddb.describe_table(TableName=t)["Table"]["KeySchema"]]
                    q = ddb.query(TableName=t, KeyConditionExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": sub}})
                    for it in q.get("Items", []):
                        ddb.delete_item(TableName=t, Key={k: it[k] for k in ks})
                    clean[part.lower()] = len(q.get("Items", []))
                except Exception as e:  # noqa: BLE001
                    clean[part.lower()] = repr(e)[:80]
            try:
                idp.admin_delete_user(UserPoolId=pool, Username=email)
                clean["cognito_user"] = "deleted"
            except Exception as e:  # noqa: BLE001
                clean["cognito_user"] = repr(e)[:80]
            run["cleanup"] = clean
            save()
            print("cleanup", json.dumps(clean), flush=True)


if __name__ == "__main__":
    main()
