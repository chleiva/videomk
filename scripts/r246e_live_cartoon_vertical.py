#!/usr/bin/env python3
"""R246 live check on QA (screen made for the media): ONE 1-minute 9:16 1080p cartoon video (look cartoon, cast david + mateo, extra board, own media only) from about 40 dated public-domain photos + 4 short clips
(two portrait), through the customer HTTP path, as the apps do it. Derived from scripts/r243_live_one_flow.py (no runtime knob is changed).

  AWS_PROFILE=qa python scripts/r246e_live_cartoon_vertical.py --photos DIR --clips DIR --out DIR [--minutes 0.75] [--cap-usd 0.7]

Creates a throwaway Cognito user (random email and password, kept only in memory), gives it the Max plan (backend/scripts/wallet_admin.py), logs in with the ID token,
reads capabilities, uploads the photos the way the apps do (POST .../uploads -> one presigned POST per photo, 4 at a time), uploads the clips (video API: slot, POST, analyse, poll),
sends ONE generate request (no retry), polls, downloads the video, reads the plan and the cost fields, then deletes the video, the clips, the uploads, the Cognito user and its wallet
and plan rows. The token and the password are never printed or written. QA only.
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
PROMPT = "Tell the story of our trip"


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
    ap.add_argument("--photos", required=True)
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

    email, pw = f"r246e-{secrets.token_hex(4)}@example.org", "Aa1!" + secrets.token_urlsafe(14)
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
        st, caps = api("GET", f"/users/{sub}/capabilities")
        run["steps"]["capabilities"] = {"status": st, "max_photos": caps.get("max_photos"), "plan_max_photos": caps.get("plan_max_photos"), "plan": (caps.get("plan") or {}).get("id"),
                                        "clips_per_video": (caps.get("video_upload") or {}).get("clips_per_video"), "looks_with_media": (caps.get("looks") or {}).get("looks_with_media"), "long_video_max_videos": (caps.get("long_video") or {}).get("max_videos")}
        print("capabilities", run["steps"]["capabilities"], flush=True)
        save()

        # ---- photos: the apps' path: one presign call, then 4 presigned POSTs at a time
        files = sorted(glob.glob(os.path.join(a.photos, "*.jpg")))
        t0 = time.time()
        st, slots = api("POST", f"/users/{sub}/uploads", {"count": len(files)})
        assert st == 200 and len(slots["uploads"]) == len(files), (st, str(slots)[:200])
        run["steps"]["presign"] = {"status": st, "count": len(files), "s": round(time.time() - t0, 2), "expires_in": slots.get("expires_in")}

        def post(item):
            f, slot = item
            body, ct = multipart(slot["fields"], os.path.basename(f), open(f, "rb").read(), "image/jpeg")
            req = urllib.request.Request(slot["url"], data=body, method="POST", headers={"Content-Type": ct})
            for attempt in (1, 2, 3):
                try:
                    with urllib.request.urlopen(req, timeout=120) as r:
                        return r.status
                except Exception:
                    time.sleep(attempt)
            return 0
        t1 = time.time()
        with ThreadPoolExecutor(4) as ex:
            codes = list(ex.map(post, zip(files, slots["uploads"])))
        media = [s["id"] for s in slots["uploads"]]
        run["steps"]["photos_upload"] = {"count": len(files), "ok": sum(1 for c in codes if 200 <= c < 300), "bytes": sum(os.path.getsize(f) for f in files), "s": round(time.time() - t1, 1)}
        print("photos", run["steps"]["photos_upload"], flush=True)
        save()
        assert run["steps"]["photos_upload"]["ok"] == len(files)

        # ---- clips: the video API (slot -> POST -> analyse -> poll until ready); 22 synthetic clips (sound on four) + the 4K60 HEVC clip (slot first, uploaded in its own thread)
        vbase = ((caps.get("video_upload") or {}).get("api_url") or "").rstrip("/")
        run["steps"]["video_caps"] = {k: (caps.get("video_upload") or {}).get(k) for k in ("available", "clips_per_day", "clips_per_video", "max_bytes", "used_seconds")}
        print("video caps", run["steps"]["video_caps"], flush=True)
        clip_files = sorted(glob.glob(os.path.join(a.clips, "*.mp4"))) if a.clips and vbase else []
        SOUND = {"c2_street_music_portrait.mp4", "c3_night_street.mp4", "c4_astronauts_speech.mp4"}   # the person keeps the sound of three clips (street music, street, real speech); the first is mute
        marks = {}   # per file: t_slot, t_up_done, t_analyse, t_ready, upload bytes

        def one_clip(f):
            name = os.path.basename(f)
            m = marks.setdefault(name, {})
            data = open(f, "rb").read()
            m["bytes"] = len(data)
            m["t_slot"] = time.time()
            st, slot = call("POST", f"{vbase}/users/{sub}/video-uploads", {"size_bytes": len(data), "content_type": "video/mp4", "use_audio": name in SOUND})
            if st not in (200, 201) or "upload" not in (slot or {}):
                return {"file": name, "status": st, "answer": str(slot)[:200]}
            body, ct = multipart(slot["upload"]["fields"], name, data, "video/mp4")
            urllib.request.urlopen(urllib.request.Request(slot["upload"]["url"], data=body, method="POST", headers={"Content-Type": ct}), timeout=900).read()
            m["t_up_done"] = time.time()
            m["t_analyse"] = time.time()
            st2, an = call("POST", f"{vbase}/users/{sub}/video-uploads/{slot['id']}/analyse")
            clip_ids.append((name, slot["id"]))
            return {"file": name, "id": slot["id"][:8], "analyse": st2, "slot_used_seconds": slot.get("used_seconds"), "slot_max_bytes": slot.get("max_bytes")}
        t2 = time.time()
        with ThreadPoolExecutor(4) as ex:
            futs = [ex.submit(one_clip, f) for f in clip_files]
            # the polling of finished clips runs while the uploads go on
            pending = {}
            clip_report = []
            deadline = time.time() + 900
            while time.time() < deadline:
                for nm, cid_ in list(clip_ids):
                    if nm in pending:
                        continue
                    st3, j = call("GET", f"{vbase}/users/{sub}/video-uploads/{cid_}")
                    clip = (j or {}).get("clip") or j or {}
                    if clip.get("status") in ("ready", "rejected", "failed"):
                        pending[nm] = clip.get("status")
                        marks[nm]["t_ready"] = time.time()
                if all(f.done() for f in futs) and all(nm in pending for nm, _ in clip_ids):
                    break
                time.sleep(2)
            clip_report = [f.result() for f in futs]
        ready_names = dict(pending)
        order = {os.path.basename(f): n for n, f in enumerate(clip_files)}
        clip_ids.sort(key=lambda x: order.get(x[0], 99))   # V1.. in the order of the files, the 4K clip last
        t_an0 = min((m["t_analyse"] for m in marks.values() if "t_analyse" in m), default=t2)
        t_ready = max((m["t_ready"] for m in marks.values() if "t_ready" in m), default=t2)
        per_clip = {n: {"bytes": m.get("bytes"), "upload_s": round(m.get("t_up_done", 0) - m["t_slot"], 1) if "t_up_done" in m else None,
                        "analyse_s": round(m["t_ready"] - m["t_analyse"], 1) if "t_ready" in m and "t_analyse" in m else None} for n, m in marks.items()}
        run["steps"]["clips"] = {"files": len(clip_files), "report": clip_report, "statuses": ready_names, "s": round(time.time() - t2, 1), "batch_from_first_analyse_to_last_ready_s": round(t_ready - t_an0, 1), "per_clip": per_clip}
        print("clips", json.dumps({k: v for k, v in run["steps"]["clips"].items() if k not in ("report", "per_clip")}), flush=True)
        save()
        usable = [c for n, c in clip_ids if ready_names.get(n) == "ready"]
        # the clip records (timing per phase, durations, costs): read from the usage table, never printed in full
        try:
            from boto3.dynamodb.types import TypeDeserializer
            ut = table("UsageTable")
            q = ddb.query(TableName=ut, KeyConditionExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": f"vidrec:{sub}"}})
            des = TypeDeserializer()
            recs = {}
            for it in q.get("Items", []):
                r = {k: des.deserialize(v) for k, v in it.items()}
                nm = next((n for n, c in clip_ids if c == r["day"]), r["day"][:8])
                recs[nm] = {k: (float(r[k]) if hasattr(r.get(k), "as_tuple") else r.get(k)) for k in ("status", "duration", "source_duration", "w", "h", "audio_state", "audio_used", "used_seconds", "c_vidup", "described") if k in r}
                recs[nm]["timing_ms"] = {k: int(v) for k, v in (r.get("timing_ms") or {}).items()}
                recs[nm]["cost_parts"] = {k: float(v) for k, v in (r.get("cost_parts") or {}).items()}
            run["steps"]["clip_records"] = recs
            print("clip c_vidup total", round(sum(float(r.get("c_vidup") or 0) for r in recs.values()), 4), flush=True)
        except Exception as e:  # noqa: BLE001
            run["steps"]["clip_records"] = repr(e)[:200]
        save()

        # ---- ONE generate request, no retry
        body = {"prompt": PROMPT, "target_minutes": a.minutes, "media": media, "aspect": "9:16", "resolution": "1080p", "language": "en", "look": "cartoon", "cast": ["david", "mateo"], "extras": ["board"], "own_media_only": True, "client_request_id": "r246e-" + time.strftime("%H%M%S"),
                **({"video_assets": usable} if usable else {})}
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
