#!/usr/bin/env python3
"""R256 live check on QA (derived from r254_live_cases.py: only the CloudWatch patterns differ). R254 live checks on QA (one flow): ONE video per case through the customer HTTP path, a throwaway Max user, no retry, cleaned up fully.

  case 1  owner's case: ~12 phone-style clips (vidup path: slot, POST, analyse; the speech/ambient ones with sound on) + ~30 dated photos (POST /uploads), real look, 9:16, 1 minute
  case 2  cartoon (fox + owl), 16:9: ONE 10-minute library video + 8 photos in My media
  case 3  videos only, real look: ONE long talk in My media, no photos

  AWS_PROFILE=qa python3 scripts/r254_live_cases.py --case N --out DIR --prompt TEXT --minutes M --aspect A [--look cartoon --cast fox owl] [--photos DIR] [--photo-path uploads|library] [--clips DIR] [--videos FILE ...] [--cap-usd 0.6]

Records capabilities, the free quote, every status the app would see while polling, the state machine's per-state times, CloudWatch lines, the plan, the stored timeline, the clip records (audio state, transcript), the cost split,
the digest cache proof and the cleanup (video, library items, clips, digests by purge, uploads, rows, user). The token and the password are never printed or written. QA only. Derived from scripts/r251_live_run3.py and r243_live_one_flow.py.
"""
import argparse
import glob
import hashlib
import json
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
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

def multipart(fields, filename, data, ctype):
    b = "----r251" + uuid.uuid4().hex
    out = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    out.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n'.encode() + data + b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--minutes", type=float, default=1.0)
    ap.add_argument("--aspect", default="16:9")
    ap.add_argument("--look", default="real")
    ap.add_argument("--cast", nargs="*", default=[])
    ap.add_argument("--photos", default=None)
    ap.add_argument("--photo-path", default="library", choices=["uploads", "library"])
    ap.add_argument("--clips", default=None, help="directory of cNN.mp4 (vidup path); a clip is sent with sound unless its name is in --mute")
    ap.add_argument("--mute", nargs="*", default=[])
    ap.add_argument("--videos", nargs="*", default=[], help="library videos (raw-video slot); FILE or FILE@taken-ISO")
    ap.add_argument("--cap-usd", type=float, default=0.6, help="cancel the video when its cost passes this (the task's hard cap is 1.5 in all)")
    ap.add_argument("--poll", type=int, default=8)
    ap.add_argument("--max-wait", type=int, default=2400)
    a = ap.parse_args()
    PROMPT = a.prompt

    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sess = boto3.Session(profile_name="qa", region_name="eu-west-1")
    cf = sess.client("cloudformation")
    outs = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}
    base, pool, cid = outs["ApiUrl"].rstrip("/"), outs["UserPoolId"], outs["MobileClientId"]
    account = sess.client("sts").get_caller_identity()["Account"]
    assets_bucket, media_bucket = outs["AssetsBucketName"], outs["MediaLibraryMediaBucketNameFDA655EE"]
    vidup_bucket, lvd_bucket = f"videomk-qa-vidup-{account}", f"videomk-qa-lvd-{account}"
    idp, ddb, s3, lam, logs, sfn = sess.client("cognito-idp"), sess.client("dynamodb"), sess.client("s3"), sess.client("lambda"), sess.client("logs"), sess.client("stepfunctions")
    names = [t for p in ddb.get_paginator("list_tables").paginate() for t in p["TableNames"] if t.startswith(f"{STACK}-")]
    table = lambda part: next(t for t in names if part in t)  # noqa: E731
    run = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "steps": {}, "case": a.case, "prompt": a.prompt, "caps_usd": {"task_hard": 1.5, "script": a.cap_usd}}
    t_start = time.time()

    def save():
        json.dump(run, open(os.path.join(a.out, "run.json"), "w"), indent=1, default=str)

    email, pw = f"r256-{secrets.token_hex(4)}@example.org", "Aa1!" + secrets.token_urlsafe(14)
    idp.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=pw, Permanent=True)
    sub = idp.admin_get_user(UserPoolId=pool, Username=email)["Username"]
    run["throwaway_user"] = sub[:8] + "..."
    video_id, item_ids, photo_ids, clip_ids = None, {}, [], []
    tok = {"v": None}
    try:
        subprocess.run([sys.executable, os.path.join(ROOT, "backend", "scripts", "wallet_admin.py"), "plan", sub, "--plan", "max"], check=True, env={**os.environ, "AWS_PROFILE": "qa"}, capture_output=True, text=True)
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
        lib = f"/users/{sub}/library"
        st, caps = api("GET", f"/users/{sub}/capabilities")
        run["steps"]["capabilities"] = {"status": st, "video_upload": caps.get("video_upload"), "looks_with_media": (caps.get("looks") or {}).get("looks_with_media"), "pricing": caps.get("pricing")}
        print("capabilities video_upload", json.dumps(caps.get("video_upload"))[:600], flush=True)
        save()

        # ---- photos: the library's slots (POST /library/uploads) or the apps' draft path (POST /uploads), presigned POSTs
        files = sorted(glob.glob(os.path.join(a.photos, "*.jpg"))) if a.photos else []
        media_ids = []
        t0 = time.time()
        if files and a.photo_path == "library":
            items = [{"size": os.path.getsize(f), "sha256": sha256_file(f)} for f in files]
            st, slots = api("POST", f"{lib}/uploads", {"items": items})
            assert st == 200, (st, str(slots)[:300])
            for f, up in zip(files, slots["uploads"]):
                assert up["status"] == "upload", up
                body, ct = multipart(up["fields"], os.path.basename(f), open(f, "rb").read(), "image/jpeg")
                urllib.request.urlopen(urllib.request.Request(up["url"], data=body, method="POST", headers={"Content-Type": ct}), timeout=120).read()
                photo_ids.append(up["id"])
        elif files:
            st, slots = api("POST", f"/users/{sub}/uploads", {"count": len(files)})
            assert st == 200 and len(slots["uploads"]) == len(files), (st, str(slots)[:200])

            def post(item):
                f, slot = item
                body, ct = multipart(slot["fields"], os.path.basename(f), open(f, "rb").read(), "image/jpeg")
                req = urllib.request.Request(slot["url"], data=body, method="POST", headers={"Content-Type": ct})
                for attempt in (1, 2, 3):
                    try:
                        with urllib.request.urlopen(req, timeout=120) as r:
                            return r.status
                    except Exception:  # noqa: BLE001
                        time.sleep(attempt)
                return 0
            with ThreadPoolExecutor(4) as ex:
                codes = list(ex.map(post, zip(files, slots["uploads"])))
            assert all(200 <= c < 300 for c in codes), codes
            media_ids = [s["id"] for s in slots["uploads"]]
        run["steps"]["photos_upload"] = {"count": len(files), "path": a.photo_path, "bytes": sum(os.path.getsize(f) for f in files), "s": round(time.time() - t0, 1)}
        print("photos uploaded", run["steps"]["photos_upload"], flush=True)
        save()

        # ---- clips: the video API as the apps do it (slot -> POST -> analyse -> poll until ready)
        video_assets = []
        clip_files = sorted(glob.glob(os.path.join(a.clips, "*.mp4"))) if a.clips else []
        if clip_files:
            vbase = ((caps.get("video_upload") or {}).get("api_url") or "").rstrip("/")
            assert vbase, "no video_upload api_url in capabilities"
            t2 = time.time()

            def one_clip(f):
                name = os.path.basename(f)
                data = open(f, "rb").read()
                st, slot = call("POST", f"{vbase}/users/{sub}/video-uploads", {"size_bytes": len(data), "content_type": "video/mp4", "use_audio": name not in a.mute})
                assert st in (200, 201) and "upload" in (slot or {}), (name, st, str(slot)[:200])
                body, ct = multipart(slot["upload"]["fields"], name, data, "video/mp4")
                urllib.request.urlopen(urllib.request.Request(slot["upload"]["url"], data=body, method="POST", headers={"Content-Type": ct}), timeout=900).read()
                st2, _an = call("POST", f"{vbase}/users/{sub}/video-uploads/{slot['id']}/analyse")
                assert st2 in (200, 202), (name, st2)
                return name, slot["id"]
            with ThreadPoolExecutor(4) as ex:
                pairs = list(ex.map(one_clip, clip_files))
            clip_ids.extend(pairs)   # in file order: V1.. follow it
            statuses, deadline = {}, time.time() + 900
            while time.time() < deadline and len(statuses) < len(pairs):
                for nm, cid_ in pairs:
                    if nm not in statuses:
                        st3, j = call("GET", f"{vbase}/users/{sub}/video-uploads/{cid_}")
                        clip = (j or {}).get("clip") or j or {}
                        if clip.get("status") in ("ready", "rejected", "failed"):
                            statuses[nm] = {"status": clip.get("status"), "code": clip.get("code"), "reason": str(clip.get("reason") or "")[:100]}
                time.sleep(3)
            video_assets = [cid_ for nm, cid_ in pairs if (statuses.get(nm) or {}).get("status") == "ready"]
            run["steps"]["clips"] = {"files": len(clip_files), "ready": len(video_assets), "statuses": statuses, "s": round(time.time() - t2, 1)}
            print("clips", json.dumps({k: v for k, v in run["steps"]["clips"].items() if k != "statuses"}), flush=True)
            bad = {k: v for k, v in statuses.items() if v["status"] != "ready"}
            if bad:
                print("clips not ready:", json.dumps(bad), flush=True)
            try:   # the clip records (audio state, transcript text only as a length) for the sound check
                from boto3.dynamodb.types import TypeDeserializer
                q = ddb.query(TableName=table("UsageTable"), KeyConditionExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": f"vidrec:{sub}"}})
                des = TypeDeserializer()
                recs = {}
                for it in q.get("Items", []):
                    r = {k: des.deserialize(v) for k, v in it.items()}
                    nm = next((n for n, c in clip_ids if c == r["day"]), r["day"][:8])
                    recs[nm] = {k: (float(r[k]) if hasattr(r.get(k), "as_tuple") else r.get(k)) for k in ("status", "duration", "source_duration", "w", "h", "audio_state", "audio_used", "c_vidup", "described") if k in r}
                    recs[nm]["transcript_words"] = len(str(r.get("transcript") or "").split())
                    recs[nm]["transcript_head"] = str(r.get("transcript") or "")[:90]
                run["steps"]["clip_records"] = recs
            except Exception as e:  # noqa: BLE001
                run["steps"]["clip_records"] = repr(e)[:200]
            save()

        # ---- library videos: the raw-video slot (single POST up to 100 MB, multipart parts above), then complete
        def add_video(path, label, taken=None):
            data_size = os.path.getsize(path)
            t1 = time.time()
            st, r = api("POST", f"{lib}/items", {"size_bytes": data_size, "content_type": "video/mp4", "sha256": sha256_file(path), **({"taken": taken} if taken else {})})
            assert st in (200, 201), (label, st, str(r)[:300])
            mid = r["id"]
            up = r["upload"]
            if up["type"] == "post":
                body, ct = multipart(up["fields"], "v.mp4", open(path, "rb").read(), "video/mp4")
                urllib.request.urlopen(urllib.request.Request(up["url"], data=body, method="POST", headers={"Content-Type": ct}), timeout=900).read()
                parts = None
            else:
                parts = []
                with open(path, "rb") as f:
                    for p in up["parts"]:
                        chunk = f.read(p["bytes"])
                        req = urllib.request.Request(p["url"], data=chunk, method="PUT", headers={"Content-Length": str(len(chunk))})
                        with urllib.request.urlopen(req, timeout=900) as resp:
                            parts.append({"n": p["n"], "etag": resp.headers["ETag"]})
            st, c = api("POST", f"{lib}/items/{mid}", {"parts": parts} if parts else {})
            assert st == 202, (label, st, str(c)[:300])
            return {"id": mid, "bytes": data_size, "upload_s": round(time.time() - t1, 1), "type": up["type"], "t_complete": time.time()}
        for n, spec in enumerate(a.videos, 1):
            path, _, taken = spec.partition("@")
            item_ids[f"v{n}"] = add_video(path, f"v{n}", taken or None)
        run["steps"]["videos_upload"] = {k: {kk: vv for kk, vv in v.items() if kk != "t_complete"} for k, v in item_ids.items()}
        print("videos uploaded", json.dumps(run["steps"]["videos_upload"]), flush=True)
        save()

        # ---- wait until every library item is ready (the app does the same)
        deadline = time.time() + 900
        ready = {}
        n_lib = len(item_ids) + len(photo_ids)
        while n_lib and time.time() < deadline and len(ready) < n_lib:
            for mid in photo_ids:
                if mid not in ready:
                    st, it = api("GET", f"{lib}/items/{mid}")
                    if st == 200:
                        ready[mid] = it
            for k, v in item_ids.items():
                if v["id"] not in ready:
                    st, rr = api("GET", f"{lib}/items?ids={v['id']}")
                    it = ((rr or {}).get("items") or [{}])[0]
                    if st == 200 and it.get("status") in ("ready", "rejected", "failed") or (it.get("kind") == "video" and it.get("duration")):
                        ready[v["id"]] = it
                        v["t_ready"] = time.time()
            time.sleep(3)
        if n_lib:
            run["steps"]["library_ready"] = {"ready": len(ready), "of": n_lib, "s_after_start": round(time.time() - t_start, 1),
                                             "videos": {k: {"status": ready.get(v["id"], {}).get("status"), "duration": ready.get(v["id"], {}).get("duration"), "has_audio": ready.get(v["id"], {}).get("has_audio")} for k, v in item_ids.items()}}
            print("library ready", json.dumps(run["steps"]["library_ready"]), flush=True)
            save()
            assert len(ready) == n_lib, "not everything became ready"

        library_media = [v["id"] for v in item_ids.values()] + photo_ids   # bare ids: a video's own sound is kept (the default of the new flow)
        shared = {k: v for k, v in (("media", media_ids), ("library_media", library_media), ("video_assets", video_assets)) if v}
        # ---- the free quote
        st, q = api("POST", f"/users/{sub}/videos/quote", {"target_minutes": a.minutes, "resolution": "1080p", **shared})
        run["steps"]["quote"] = {"status": st, **{k: (q or {}).get(k) for k in ("credits", "credits_parts", "eta_seconds", "capacity", "attachments", "allowed", "issues", "model")}}
        print("quote", json.dumps(run["steps"]["quote"], default=str)[:700], flush=True)
        save()

        # ---- ONE generate request, no retry
        body = {"prompt": PROMPT, "target_minutes": a.minutes, **shared, **({"prepare_after_create": True} if library_media else {}), "aspect": a.aspect, "resolution": "1080p", "language": "en", "look": a.look,
                **({"cast": a.cast} if a.cast else {}), "client_request_id": "r256-" + time.strftime("%H%M%S")}
        t3 = time.time()
        st, ans = api("POST", f"/users/{sub}/videos/generate", body)
        run["steps"]["generate"] = {"status": st, "answer": str(ans)[:400], "attachments": len(media_ids) + len(library_media) + len(video_assets)}
        print("generate", st, str(ans)[:300], flush=True)
        save()
        if st != 202:
            raise SystemExit("start refused; nothing retried")
        video_id = ans["video_id"]
        vt = table("VideosTable")
        last, cost, cancelled = None, 0.0, False
        timeline = []
        j = {}
        while time.time() - t3 < a.max_wait:
            st, j = api("GET", f"/users/{sub}/videos/{video_id}")
            try:
                row = ddb.get_item(TableName=vt, Key={"video_id": {"S": video_id}}).get("Item") or {}
                cost = float(row.get("cost_usd", {}).get("N", 0)) + float(row.get("c_render", {}).get("N", 0))
                stage = row.get("stage", {}).get("S")
            except Exception:  # noqa: BLE001
                stage = None
            mk = (j or {}).get("making") or {}
            view = {k: (j or {}).get(k) for k in ("status", "phase", "phase_done", "phase_total", "phase_line")}
            view.update(stage=stage, scene_done=mk.get("scene_done"), scene_total=mk.get("scene_total"), live_line=mk.get("live_line"), http=st)
            eta_ = (j or {}).get("eta") or {}
            run.setdefault("eta_polls", []).append({"t": round(time.time() - t3, 1), "status": (j or {}).get("status"), "line": eta_.get("line"), "left_s": eta_.get("left_s"), "stalled": eta_.get("stalled"), "late": eta_.get("late"),
                                                    "eta_seconds": (j or {}).get("eta_seconds"), "p50": (j or {}).get("eta_seconds_p50"), "p90": (j or {}).get("eta_seconds_p90")})   # R259: the live time left, read at every poll
            key = json.dumps(view, sort_keys=True, default=str)
            if key != last:
                timeline.append({"t": round(time.time() - t3, 1), **view, "cost_so_far": round(cost, 4)})
                print(round(time.time() - t3), json.dumps(view, default=str), "cost", round(cost, 3), flush=True)
                last = key
            if cost > a.cap_usd and not cancelled:
                print("COST CAP: cancelling", cost, flush=True)
                api("POST", f"/users/{sub}/videos/{video_id}/cancel")
                cancelled = True
            if st == 200 or (j or {}).get("status") in ("FAILED", "CANCELLED", "REJECTED"):
                break
            time.sleep(a.poll)
        run["polling_timeline"] = timeline
        row = ddb.get_item(TableName=vt, Key={"video_id": {"S": video_id}}).get("Item") or {}

        def plain(v):
            if "N" in v:
                return float(v["N"])
            if "S" in v:
                return v["S"]
            if "BOOL" in v:
                return v["BOOL"]
            if "M" in v:
                return {k: plain(x) for k, x in v["M"].items()}
            if "L" in v:
                return [plain(x) for x in v["L"]]
            return None
        keep = ("cost_usd", "c_render", "c_script", "c_speech", "c_photos", "c_vidup", "c_digest", "c_stt", "c_intake", "c_research", "status", "n_beats", "planner", "title", "failure_code", "stage", "credits_charged",
                "skipped_media", "understand_fallback", "moments_dropped", "media_used", "video_assets_key", "est_extra_usd", "n_attach", "vidup_ids")
        flat = {k: plain(v) for k, v in row.items() if k in keep}
        total = round(sum(float(flat.get(k) or 0) for k in ("cost_usd", "c_render")), 4)
        run.update({"video_id": video_id, "wall_s": round(time.time() - t3), "final_http": st, "row": flat, "total_cost_usd": total,
                    "response_fields": {k: (j or {}).get(k) for k in ("used", "left_out", "left_out_line", "title", "duration_s", "look", "planner", "skipped_media")}})
        print("response fields", json.dumps(run["response_fields"], default=str), flush=True)
        print("row", json.dumps(flat, default=str), flush=True)
        save()
        if st == 200 and (j or {}).get("url"):
            urllib.request.urlretrieve(j["url"], os.path.join(a.out, "video.mp4"))
            pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=width,height,codec_type", "-of", "json", os.path.join(a.out, "video.mp4")], capture_output=True, text=True)
            run["ffprobe"] = json.loads(pr.stdout or "{}")
        stp, plan = api("GET", f"/users/{sub}/videos/{video_id}/plan")
        if stp == 200:
            json.dump(plan, open(os.path.join(a.out, "plan.json"), "w"), indent=1, default=str)
        save()

        # ---- what the story call was shown and what the plan kept: the stored plan, the timeline and the digests (all removed by the cleanup below)
        try:
            pfx = f"generation/v2/{video_id}/"
            keys = [o["Key"] for pg in s3.get_paginator("list_objects_v2").paginate(Bucket=assets_bucket, Prefix=pfx) for o in pg.get("Contents", [])]
            run["generation_keys"] = [k[len(pfx):] for k in keys if not k.endswith((".mp3", ".mp4", ".m4a", ".jpg", ".png", ".wav"))][:40]
            for name in ("plan_r1.json", "timeline_r1.json", "assets/video_assets.json"):
                if pfx + name in keys:
                    open(os.path.join(a.out, name.replace("/", "_")), "wb").write(s3.get_object(Bucket=assets_bucket, Key=pfx + name)["Body"].read())
            ids_ = [v["id"] for v in item_ids.values()]
            if not ids_:
                raise RuntimeError("no library video: no digests")
            r = lam.invoke(FunctionName="videomk-qa-lvd-api", InvocationType="RequestResponse", Payload=json.dumps({"op": "start", "user_id": sub, "sources": [{"ref": i, "library_item_id": i} for i in ids_]}).encode())
            st_ = json.loads(r["Payload"].read().decode())
            dids = [x["digest_id"] for x in st_.get("results", []) if x.get("digest_id")]
            g = lam.invoke(FunctionName="videomk-qa-lvd-api", InvocationType="RequestResponse", Payload=json.dumps({"op": "get", "user_id": sub, "digest_ids": dids, "inline": True}).encode())
            json.dump(json.loads(g["Payload"].read().decode()), open(os.path.join(a.out, "digests_full.json"), "w"), indent=1)
            run["cache_proof_early"] = [{k: x.get(k) for k in ("status", "action", "charge_usd")} for x in st_.get("results", [])]
        except Exception as e:  # noqa: BLE001
            run["artefact_fetch_error"] = repr(e)[:200]
        # ---- state machine times per state
        try:
            arn = os.environ.get("STATE_MACHINE_ARN") or sfn.list_state_machines(maxResults=50)["stateMachines"]
            if not isinstance(arn, str):
                arn = next(m["stateMachineArn"] for m in arn if m["name"] == "generate_video_workflow_v2")
            ex_arn = arn.replace(":stateMachine:", ":execution:") + ":" + video_id
            ev, tok2 = [], None
            while True:
                r = sfn.get_execution_history(executionArn=ex_arn, maxResults=1000, **({"nextToken": tok2} if tok2 else {}))
                ev += r["events"]
                tok2 = r.get("nextToken")
                if not tok2:
                    break
            t0e = ev[0]["timestamp"]
            entered = [(e["stateEnteredEventDetails"]["name"], (e["timestamp"] - t0e).total_seconds()) for e in ev if e["type"].endswith("StateEntered")]
            first = {}
            for n, t in entered:
                first.setdefault(n, round(t, 1))
            run["state_machine"] = {"first_entered_s": first, "polls": {k: sum(1 for n, _ in entered if n == k) for k in ("V2UnderstandCheck", "V2UnderstandWait", "V2PrepareCheck", "V2CutCheck")}, "total_s": round((ev[-1]["timestamp"] - t0e).total_seconds(), 1)}
            print("state machine", json.dumps(run["state_machine"]), flush=True)
        except Exception as e:  # noqa: BLE001
            run["state_machine"] = repr(e)[:200]
        # ---- CloudWatch lines of this run
        start_ms = int(t3 * 1000) - 5000
        lines = {}
        for grp, pats in (("/aws/lambda/v2_plan", ["CLIP_CAPACITY", "STORY_POOL", "STORY_CLIPS", "STORY_JSON", "STORY_MOMENTS_BOUND", "RESEARCH_SKIPPED", "V3_DURATION_FIXED", "V3_AUTO_RETRY", "V3_LENGTH_SHED", "plan warnings", "ART_DIRECTION", "research:"]), ("/aws/lambda/VideoGenerationSFLauncher", ["UNDERSTAND_", "CUT_", "PREPARE_MEDIA"]),
                          ("/aws/lambda/videomk-qa-vidup-analyse", ["MOMENT_", "CLIP_MODERATION_SCORE", "CLIP_UNSURE_ALLOWED", "CLIP_REFUSED", "SAFETY_STRIKE", "SAFETY_STATE_UNAVAILABLE", "VIDUP_DONE"])):
            for pat in pats:
                try:
                    r = logs.filter_log_events(logGroupName=grp, startTime=start_ms, filterPattern=f'"{pat}"', limit=30)
                    lines[f"{grp.split('/')[-1]}:{pat}"] = [e["message"].strip()[:600] for e in r["events"]]
                except Exception as e:  # noqa: BLE001
                    lines[f"{grp}:{pat}"] = [repr(e)[:100]]
        run["cloudwatch"] = lines
        try:   # the strikes written for this user (the safety table), read BEFORE the cleanup removes them
            q = ddb.query(TableName=table("SafetyTable"), KeyConditionExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": sub}})
            run["safety_rows"] = {"count": len(q.get("Items", [])), "categories": [i.get("category", {}).get("S") for i in q.get("Items", [])]}
        except Exception as e:  # noqa: BLE001
            run["safety_rows"] = repr(e)[:120]
        print("safety rows", json.dumps(run["safety_rows"]), flush=True)
        for k, v in lines.items():
            for m in v:
                print("LOG", k, "|", m[:300], flush=True)
        save()

        # ---- the cache proof: the digest client's start for the same sources (no second video, nothing paid)
        def lvd(payload):
            r = lam.invoke(FunctionName="videomk-qa-lvd-api", InvocationType="RequestResponse", Payload=json.dumps(payload).encode())
            return json.loads(r["Payload"].read().decode())
        r2 = lvd({"op": "start", "user_id": sub, "sources": [{"ref": v["id"], "library_item_id": v["id"]} for v in item_ids.values()]})
        run["cache_proof"] = {"ok": r2.get("ok"), "summary": r2.get("summary"), "results": [{k: x.get(k) for k in ("status", "action", "cached", "charge_usd", "moments", "tokens", "cost")} for x in r2.get("results", [])]}
        print("cache proof", json.dumps(run["cache_proof"], default=str), flush=True)
        save()
    finally:
        for _nm, _c in clip_ids:   # the clip records and files go through the API as the app deletes them
            try:
                call("DELETE", f"{((caps.get('video_upload') or {}).get('api_url') or '').rstrip('/')}/users/{sub}/video-uploads/{_c}")
            except Exception:  # noqa: BLE001
                pass
        clean = {}
        try:
            if video_id:
                clean["delete_video"] = api("DELETE", f"/users/{sub}/videos/{video_id}")[0]
        except Exception as e:  # noqa: BLE001
            clean["delete_video"] = repr(e)[:80]
        try:
            for k, v in item_ids.items():   # the digests first (the item id is the ref), then the library items with their originals
                try:
                    pr = lam.invoke(FunctionName="videomk-qa-lvd-api", InvocationType="RequestResponse", Payload=json.dumps({"op": "purge", "user_id": sub, "ref": v["id"]}).encode())
                    clean[f"purge_{k}"] = json.loads(pr["Payload"].read().decode())
                except Exception as e:  # noqa: BLE001
                    clean[f"purge_{k}"] = repr(e)[:80]
            ids = [v["id"] for v in item_ids.values()] + photo_ids
            if ids:
                clean["delete_library_items"] = api("POST", f"/users/{sub}/library/items/delete", {"ids": ids})[0]
        except Exception as e:  # noqa: BLE001
            clean["library"] = repr(e)[:80]
        left = {}
        try:
            for name, bucket, prefixes in (("assets", assets_bucket, [f"uploads/{sub}/", f"videos/{sub}/", f"generation/v2/{video_id}/" if video_id else "generation/v2/__none__/"]), ("media", media_bucket, [f"o/{sub}/", f"t/{sub}/", f"v/{sub}/"]),
                                           ("vidup", vidup_bucket, [f"in/{sub}/", f"clips/{sub}/"]), ("lvd", lvd_bucket, [f"dg/{sub}/"])):
                n = 0
                for prefix in prefixes:
                    for pg in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
                        keys = [{"Key": o["Key"]} for o in pg.get("Contents", [])]
                        if keys:
                            s3.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
                            n += len(keys)
                left[name + "_objects_removed_by_sweep"] = n   # 0 = the API deletes already removed everything
        except Exception as e:  # noqa: BLE001
            left["s3"] = repr(e)[:120]
        clean.update(left)
        try:
            sys.path.insert(0, os.path.join(ROOT, "backend", "lambdas"))
            from common.deletion import USAGE_PREFIXES
            ut = table("UsageTable")
            n = 0
            for p in USAGE_PREFIXES:
                for it in ddb.query(TableName=ut, KeyConditionExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": f"{p}{sub}"}}).get("Items", []):
                    ddb.delete_item(TableName=ut, Key={"user_id": it["user_id"], "day": it["day"]})
                    n += 1
            clean["usage_rows_deleted"] = n
        except Exception as e:  # noqa: BLE001
            clean["usage_rows"] = repr(e)[:80]
        for part, ks in (("MediaLibraryMediaTable", ("user_id", "sk")), ("Wallet", None), ("Entitlements", None), ("AccountFlags", ("user_id",)), ("SafetyTable", None)):
            try:
                t = table(part)
                keyn = [k["AttributeName"] for k in ddb.describe_table(TableName=t)["Table"]["KeySchema"]]
                q = ddb.query(TableName=t, KeyConditionExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": sub}})
                for it in q.get("Items", []):
                    ddb.delete_item(TableName=t, Key={k: it[k] for k in keyn})
                clean[part] = len(q.get("Items", []))
            except Exception as e:  # noqa: BLE001
                clean[part] = repr(e)[:80]
        try:
            n = 0
            for pg in ddb.get_paginator("scan").paginate(TableName=table("lvd-jobs"), FilterExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": sub}}):
                n += len(pg.get("Items", []))
            clean["lvd_job_rows_left"] = n
        except Exception as e:  # noqa: BLE001
            clean["lvd_job_rows_left"] = repr(e)[:80]
        try:
            idp.admin_delete_user(UserPoolId=pool, Username=email)
            clean["cognito_user"] = "deleted"
        except Exception as e:  # noqa: BLE001
            clean["cognito_user"] = repr(e)[:80]
        run["cleanup"] = clean
        run["total_wall_s"] = round(time.time() - t_start)
        save()
        print("cleanup", json.dumps(clean, default=str), flush=True)


if __name__ == "__main__":
    main()
