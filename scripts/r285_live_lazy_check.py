#!/usr/bin/env python3
"""R285 live check on QA (D1): lazy media analysis through the LIBRARY path, as the Android Media tab does it.

  AWS_PROFILE=qa python3 scripts/r285_live_lazy_check.py --clips DIR --photos DIR --out DIR [--minutes 0.5] [--cap-usd 0.7]

What it does, once, with stock media only (never a person's media):
  1  throwaway Cognito user (random email and password kept in memory, never printed), Max plan (wallet_admin.py), the knob `media_analysis_mode` = lazy (plans_admin.py), 75 s for the 60 s config cache
  2  ADD: two raw videos to My media (slot, POST, complete, poll). Checks: no vision, moderation, speech or description call (the add's log line carries `mode=lazy` and only `embed` and `compute` parts, the
     item has `analysis.v` 0 and no `safety`), nothing reserved against the day (the `vidup:global` counter of the usage table before and after)
  3  ADD: a few photos to My media (the photo path, unchanged)
  4  the quote (free) for the request
  5  ONE generate request (no retry) with the photos and both videos from the library, `prepare_after_create`, a 30 s video: the first-use read happens once per video (clip records: `vision_source`
     once, `timing_ms.source_safety`), the verdict is stored on the item (`safety` verified v1, `analysis.v` 1), the video finishes and its plan has the clips
  6  a second use of the same two items: the same cut again (cached, no read); another cut of one video (a new clip, the whole-video verdict NOT read again)
  7  cleanup, also on failure: the video, the library items (API), the clips and their records, uploads, library rows, files and vectors, the user, its wallet, plan and safety rows
  8  the knob: if every check passed it stays `lazy`; if anything failed (or the script stopped) it is set back to `eager` at once
Prints no token, password, key or environment. Spend is read from the records and printed. QA only.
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

import boto3
from boto3.dynamodb.types import TypeDeserializer

STACK, VIDUP_STACK = "videomk-qa", "videomk-qa-vidup"
HERE = os.path.dirname(os.path.abspath(__file__))
PROMPT = "A quiet day in the forest with the bees: two short clips from my phone and a few pictures, told calmly by a friendly narrator."
DES = TypeDeserializer()


def multipart(fields, filename, data, ctype):
    b = "----r285" + uuid.uuid4().hex
    out = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    out.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n'.encode() + data + b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def plain(item):
    return {k: DES.deserialize(v) for k, v in item.items()}


def num(v):
    return float(v) if hasattr(v, "as_tuple") else v


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", required=True)
    ap.add_argument("--photos", required=True)
    ap.add_argument("--n-photos", type=int, default=3)
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=0.5)
    ap.add_argument("--cap-usd", type=float, default=0.7)
    ap.add_argument("--poll", type=int, default=10)
    ap.add_argument("--max-wait", type=int, default=1500)
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sess = boto3.Session(profile_name="qa", region_name="eu-west-1")
    cf = sess.client("cloudformation")
    outs = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}
    base, pool, cid = outs["ApiUrl"].rstrip("/"), outs["UserPoolId"], outs["MobileClientId"]
    media_bucket, vec_bucket = outs["MediaLibraryMediaBucketNameFDA655EE"], outs.get("MediaLibraryVectorBucketNameADD24178")
    assets_bucket = outs["AssetsBucketName"]
    vres = {r["LogicalResourceId"][:8]: r["PhysicalResourceId"] for r in cf.describe_stack_resources(StackName=VIDUP_STACK)["StackResources"] if r["ResourceType"] in ("AWS::Lambda::Function", "AWS::S3::Bucket")}
    analyse_fn = next(v for k, v in vres.items() if k.startswith("AnalyseF"))
    vidup_bucket = next(v for k, v in vres.items() if k.startswith("Clips"))
    idp, ddb, s3, logs = sess.client("cognito-idp"), sess.client("dynamodb"), sess.client("s3"), sess.client("logs")
    names = [t for p in ddb.get_paginator("list_tables").paginate() for t in p["TableNames"] if t.startswith(f"{STACK}-")]
    table = lambda part: next(t for t in names if part in t)  # noqa: E731
    run = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "checks": {}, "steps": {}, "spend_usd": {}}
    checks = run["checks"]

    def save():
        json.dump(run, open(os.path.join(a.out, "run.json"), "w"), indent=1, default=str)

    def check(name, ok, detail=""):
        checks[name] = {"pass": bool(ok), "detail": str(detail)[:300]}
        print(("PASS " if ok else "FAIL ") + name, str(detail)[:200], flush=True)
        save()

    email, pw = f"r285-{secrets.token_hex(4)}@example.org", "Aa1!" + secrets.token_urlsafe(14)
    idp.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=pw, Permanent=True)
    sub = idp.admin_get_user(UserPoolId=pool, Username=email)["Username"]
    run["throwaway_user"] = sub[:8] + "..."
    env = {**os.environ, "AWS_PROFILE": "qa"}
    adm = lambda script, *x: subprocess.run([sys.executable, os.path.join(HERE, "..", "backend", "scripts", script), *x], env=env, capture_output=True, text=True)  # noqa: E731
    knob = lambda verb, *x: adm("plans_admin.py", "config", verb, *x, "--stage", "qa")  # noqa: E731
    knob_lazy, tok, video_id, lib_ids, clip_ids = False, {"v": None}, None, [], []
    ut, mt = table("UsageTable"), table("MediaTable")

    def global_micros():
        it = ddb.get_item(TableName=ut, Key={"user_id": {"S": "vidup:global"}, "day": {"S": time.strftime("%Y-%m-%d", time.gmtime())}}).get("Item")
        return int(float(plain(it).get("micros") or 0)) if it else 0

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

    def post_form(slot, name, data, ctype):
        body, ct = multipart(slot["fields"], name, data, ctype)
        urllib.request.urlopen(urllib.request.Request(slot["url"], data=body, method="POST", headers={"Content-Type": ct}), timeout=300).read()

    def item_row(mid):
        it = ddb.get_item(TableName=mt, Key={"user_id": {"S": sub}, "sk": {"S": f"m#{mid}"}}).get("Item")
        return plain(it) if it else {}

    def clip_records():
        recs = {}
        for pg in ddb.get_paginator("query").paginate(TableName=ut, KeyConditionExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": f"vidrec:{sub}"}}):
            for it in pg.get("Items", []):
                r = plain(it)
                recs[r["day"]] = {"status": r.get("status"), "src_lib": r.get("src_lib"), "start": num(r.get("start")), "c_vidup": num(r.get("c_vidup")), "cost_parts": {k: num(v) for k, v in (r.get("cost_parts") or {}).items()},
                                  "timing_ms": {k: int(v) for k, v in (r.get("timing_ms") or {}).items()}, "duration": num(r.get("duration")), "described": r.get("described")}
        return recs

    def add_log_lines(ids, wait=75):
        """The add's own log line per video: mode and the cost parts (counters only, no content)."""
        t0 = time.time()
        found = {}
        while time.time() - t0 < wait and len(found) < len(ids):
            for ev in logs.filter_log_events(logGroupName=f"/aws/lambda/{analyse_fn}", startTime=int((time.time() - 3600) * 1000), filterPattern='"VIDUP_LIBRARY_DONE"').get("events", []):
                m = ev["message"]
                for i in ids:
                    if f"id={i} " in m and i not in found:
                        parts = m.split("parts=")[1].split(" total_ms")[0] if "parts=" in m else "{}"
                        found[i] = {"status": m.split("status=")[1].split()[0], "mode": m.split("mode=")[1].split()[0] if "mode=" in m else "?", "parts": json.loads(parts), "total_ms": int(m.split("total_ms=")[1].split()[0])}
            if len(found) < len(ids):
                time.sleep(5)
        return found

    try:
        adm("wallet_admin.py", "plan", sub, "--plan", "max")
        r0 = knob("set", "media_analysis_mode", "lazy")
        knob_lazy = r0.returncode == 0
        check("knob_set_lazy", knob_lazy, "plans_admin config set media_analysis_mode lazy --stage qa")
        if not knob_lazy:
            raise SystemExit("the knob could not be set; nothing was done")
        print("waiting 75 s for the 60 s config cache", flush=True)
        time.sleep(75)
        tok["v"] = idp.admin_initiate_auth(UserPoolId=pool, ClientId=cid, AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": email, "PASSWORD": pw})["AuthenticationResult"]["IdToken"]
        st, caps = api("GET", f"/users/{sub}/capabilities")
        vcap = caps.get("video_upload") or {}
        vbase = (vcap.get("api_url") or "").rstrip("/")
        run["steps"]["capabilities"] = {"status": st, "plan": (caps.get("plan") or {}).get("id"), "prepare_after_create": vcap.get("prepare_after_create"), "available": vcap.get("available")}
        check("capabilities", st == 200 and vcap.get("prepare_after_create") is True and bool(vbase), run["steps"]["capabilities"])

        # ---- 2. ADD the two videos through the library
        vfiles = sorted(glob.glob(os.path.join(a.clips, "*.mp4")))[:2]
        g0 = global_micros()
        t_add = time.time()
        added = {}
        for f in vfiles:
            data = open(f, "rb").read()
            st, slot = api("POST", f"/users/{sub}/library/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": hashlib.sha256(data).hexdigest()})
            assert st == 201 and slot.get("upload", {}).get("type") == "post", (st, str(slot)[:200])
            post_form(slot["upload"], os.path.basename(f), data, "video/mp4")
            t_c = time.time()
            st2, c = api("POST", f"/users/{sub}/library/items/{slot['id']}", {})
            assert st2 in (200, 202), (st2, str(c)[:200])
            added[slot["id"]] = {"file": os.path.basename(f), "t_complete": t_c, "bytes": len(data)}
            lib_ids.append(slot["id"])
        deadline = time.time() + 180
        while time.time() < deadline and any("ready_s" not in v for v in added.values()):
            st, j = api("GET", f"/users/{sub}/library/items?ids={','.join(added)}")
            for it in (j or {}).get("items", []):
                if it.get("status") == "ready" and "ready_s" not in added[it["id"]]:
                    added[it["id"]]["ready_s"] = round(time.time() - added[it["id"]]["t_complete"], 1)
                elif it.get("status") in ("failed", "rejected", "duplicate"):
                    added[it["id"]]["ready_s"] = it["status"]
            time.sleep(2)
        g1 = global_micros()
        rows = {m: item_row(m) for m in added}
        logs_found = add_log_lines(list(added))
        run["steps"]["add_videos"] = {"added": {m: {"file": v["file"], "ready_s": v.get("ready_s")} for m, v in added.items()}, "wall_s": round(time.time() - t_add, 1), "global_micros_before": g0, "global_micros_after": g1,
                                      "rows": {m: {"st": r.get("st"), "analysis": r.get("analysis"), "safety": r.get("safety"), "ma": r.get("ma"), "c_up": num(r.get("c_up")), "bday": r.get("bday"), "bres": r.get("bres")} for m, r in rows.items()},
                                      "logs": logs_found}
        save()
        check("add_ready", all(isinstance(v.get("ready_s"), float) for v in added.values()), {m: v.get("ready_s") for m, v in added.items()})
        check("add_rows_lazy_unread", all(r.get("st") == "ready" and r.get("analysis") == {"v": 0} and "safety" not in r and r.get("ma") == "lazy" and "bday" not in r for r in rows.values()),
              {m: [r.get("analysis"), "safety" in r, r.get("ma")] for m, r in rows.items()})
        check("add_no_model_call_but_the_embedding", len(logs_found) == len(added) and all(v["mode"] == "lazy" and set(v["parts"]) <= {"embed", "compute"} for v in logs_found.values()),
              {m: [v["mode"], sorted(v["parts"])] for m, v in logs_found.items()})
        check("add_reserved_nothing_against_the_day", g1 == g0, f"vidup:global micros {g0} -> {g1}" + ("" if g1 == g0 else " (other QA activity may explain a change)"))
        if not all(checks[k]["pass"] for k in ("add_ready", "add_rows_lazy_unread", "add_no_model_call_but_the_embedding", "add_reserved_nothing_against_the_day")):
            raise SystemExit("the add did not behave as lazy: stopped before any paid use; nothing else is created")
        add_cost = {m: num(r.get("c_up")) for m, r in rows.items()}
        run["spend_usd"]["add_videos"] = round(sum(x or 0 for x in add_cost.values()), 6)

        # ---- 3. ADD photos (the library photo path)
        pfiles = sorted(glob.glob(os.path.join(a.photos, "*.jpg")))[:a.n_photos]
        blobs = [open(f, "rb").read() for f in pfiles]
        st, up = api("POST", f"/users/{sub}/library/uploads", {"items": [{"size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for b in blobs]})
        assert st == 200 and all(u.get("status") == "upload" for u in up["uploads"]), (st, str(up)[:300])
        photo_ids = []
        for f, b, u in zip(pfiles, blobs, up["uploads"]):
            post_form(u, os.path.basename(f), b, "image/jpeg")
            photo_ids.append(u["id"])
        lib_ids += photo_ids
        deadline, ready = time.time() + 240, set()
        while time.time() < deadline and len(ready) < len(photo_ids):
            st, j = api("GET", f"/users/{sub}/library/items?limit=60")
            ready = {i["id"] for i in (j or {}).get("items", []) if i.get("id") in photo_ids}
            time.sleep(4)
        check("photos_ready", len(ready) == len(photo_ids), f"{len(ready)}/{len(photo_ids)}")

        # ---- 4. the quote (free)
        body = {"prompt": PROMPT, "target_minutes": a.minutes, "library_media": photo_ids + list(added), "aspect": "16:9", "resolution": "1080p"}
        st, q = api("POST", f"/users/{sub}/videos/quote", body)
        run["steps"]["quote"] = {"status": st, "credits": (q or {}).get("credits"), "eta_seconds": (q or {}).get("eta_seconds"), "first_read_in_eta_model": "first_read" in ((q or {}).get("eta_model") or {}), "attachments": (q or {}).get("attachments")}
        check("quote", st == 200 and run["steps"]["quote"]["first_read_in_eta_model"], run["steps"]["quote"])

        # ---- 5. ONE generate request from the library
        gbody = {**body, "style": "real", "language": "en", "client_request_id": "r285-" + time.strftime("%H%M%S"), "prepare_after_create": True}
        t3 = time.time()
        st, ans = api("POST", f"/users/{sub}/videos/generate", gbody)
        run["steps"]["generate"] = {"status": st, "answer": str(ans)[:300]}
        print("generate", st, str(ans)[:200], flush=True)
        save()
        check("generate_accepted", st == 202, run["steps"]["generate"])
        if st != 202:
            raise SystemExit("start refused; nothing retried")
        video_id = ans["video_id"]
        vt = table("VideosTable")
        last, cost, cancelled, j = None, 0.0, False, {}
        while time.time() - t3 < a.max_wait:
            st, j = api("GET", f"/users/{sub}/videos/{video_id}")
            row = ddb.get_item(TableName=vt, Key={"video_id": {"S": video_id}}).get("Item") or {}
            cost = float((row.get("cost_usd") or {}).get("N", 0)) + float((row.get("c_render") or {}).get("N", 0))
            key = (st, (j or {}).get("status"), (j or {}).get("phase"))
            if key != last:
                print(round(time.time() - t3), st, (j or {}).get("status"), (j or {}).get("phase"), "cost", round(cost, 3), flush=True)
                last = key
            if cost > a.cap_usd and not cancelled:
                print("COST CAP: cancelling", flush=True)
                api("POST", f"/users/{sub}/videos/{video_id}/cancel")
                cancelled = True
            if st == 200 or (j or {}).get("status") in ("FAILED", "CANCELLED", "REJECTED"):
                break
            time.sleep(a.poll)
        row = plain(ddb.get_item(TableName=vt, Key={"video_id": {"S": video_id}}).get("Item") or {})
        flat = {k: (num(v) if not isinstance(v, (dict, list)) else v) for k, v in row.items() if k.startswith("c_") or k in ("cost_usd", "status", "failure_code", "skipped_media", "lazy_unread", "vidup_ids", "planner", "seconds", "credits_charged")}
        run.update({"video_id": video_id, "wall_s": round(time.time() - t3), "row": flat, "total_cost_usd": round(cost, 4)})
        run["spend_usd"]["video_cost_usd_plus_render"] = round(cost, 4)
        check("video_finished", st == 200 and bool((j or {}).get("url")), f"http {st}, stored status {flat.get('status')}, wall {round(time.time() - t3)} s")
        check("no_clip_left_out", not flat.get("skipped_media"), flat.get("skipped_media"))
        check("no_shortlist_cut_for_five_items", "lazy_unread" not in flat, flat.get("lazy_unread"))
        if st == 200 and (j or {}).get("url"):
            urllib.request.urlretrieve(j["url"], os.path.join(a.out, "video.mp4"))
            pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,codec_type", "-of", "json", os.path.join(a.out, "video.mp4")], capture_output=True, text=True)
            run["ffprobe"] = json.loads(pr.stdout or "{}")
        stp, plan = api("GET", f"/users/{sub}/videos/{video_id}/plan")
        p = (plan.get("plan") or plan) if stp == 200 else {}
        own = [(b.get("scene") or {}).get("props", {}).get("user_clip") for b in p.get("beats", []) if (b.get("scene") or {}).get("props", {}).get("user_clip")]
        run["plan_own_clips"] = own
        check("video_contains_footage_from_the_clips", len(set(own)) >= 1, f"own clip scenes in the plan: {own}")

        # ---- first use: once per video
        recs = clip_records()
        first = {r["src_lib"]: r for r in recs.values() if r.get("src_lib") in added and r.get("status") == "ready"}
        run["steps"]["clip_records"] = recs
        reads = [r for r in recs.values() if "vision_source" in r["cost_parts"]]
        check("first_use_read_once_per_video", len(reads) == len(added) and {r["src_lib"] for r in reads} == set(added), f"{len(reads)} whole-video reads for {len(added)} videos")
        rows2 = {m: item_row(m) for m in added}
        check("verdict_stored_on_the_item", all((r.get("safety") or {}).get("verdict") == "verified" and int((r["safety"]).get("v") or 0) == 1 and int(((r.get("analysis") or {}).get("v")) or 0) == 1 for r in rows2.values()),
              {m: [r.get("safety"), r.get("analysis", {}).get("v")] for m, r in rows2.items()})
        src_ms = {m: (first.get(m) or {}).get("timing_ms", {}).get("source_safety") for m in added}
        run["steps"]["first_use"] = {"source_safety_ms": src_ms, "vision_source_usd": {m: (first.get(m) or {}).get("cost_parts", {}).get("vision_source") for m in added}, "cost_parts": {m: (first.get(m) or {}).get("cost_parts") for m in added},
                                     "timing_ms": {m: (first.get(m) or {}).get("timing_ms") for m in added}, "c_vidup": {m: (first.get(m) or {}).get("c_vidup") for m in added}}
        run["spend_usd"]["clips_c_vidup"] = round(sum((r.get("c_vidup") or 0) for r in recs.values()), 6)
        check("first_use_seconds_measured", all(isinstance(v, int) for v in src_ms.values()), src_ms)
        save()

        # ---- 6. a second use: the same two items, no second read
        safety_at = {m: (r.get("safety") or {}).get("at") for m, r in rows2.items()}
        before_n = len(clip_records())
        m1, m2 = list(added)
        vst, vans = call("POST", f"{vbase}/users/{sub}/video-uploads/from-library", {"library_id": m1, "start": 0, "sound": False})
        same_cut = vst == 200 and (vans or {}).get("clip", {}).get("status") == "ready"
        vst2, vans2 = call("POST", f"{vbase}/users/{sub}/video-uploads/from-library", {"library_id": m2, "start": 1, "sound": False})
        new_id = ((vans2 or {}).get("clip") or {}).get("id")
        clip_ids.append(new_id)
        deadline = time.time() + 180
        while new_id and time.time() < deadline:
            s_, jj = call("GET", f"{vbase}/users/{sub}/video-uploads/{new_id}")
            if ((jj or {}).get("clip") or {}).get("status") in ("ready", "rejected", "failed"):
                break
            time.sleep(3)
        recs2 = clip_records()
        newrec = recs2.get(new_id) or {}
        rows3 = {m: item_row(m) for m in added}
        check("second_use_same_cut_is_cached_no_new_clip", same_cut and len(recs2) == before_n + (1 if new_id else 0), f"http {vst}, clips {before_n} -> {len(recs2)}")
        check("second_use_other_cut_reads_no_whole_video_again", newrec.get("status") == "ready" and "vision_source" not in newrec.get("cost_parts", {}) and {m: (r.get("safety") or {}).get("at") for m, r in rows3.items()} == safety_at,
              f"new clip status {newrec.get('status')}, parts {sorted(newrec.get('cost_parts', {}))}, verdict timestamps unchanged: {({m: (r.get('safety') or {}).get('at') for m, r in rows3.items()} == safety_at)}")
        run["spend_usd"]["second_use_cut"] = newrec.get("c_vidup")
        st, q2 = api("POST", f"/users/{sub}/videos/quote", body)
        run["steps"]["second_quote"] = {"status": st, "eta_seconds": (q2 or {}).get("eta_seconds"), "credits": (q2 or {}).get("credits")}
        check("second_quote_no_unread_wave", st == 200 and (q2 or {}).get("credits") == (q or {}).get("credits") and (q2 or {})["eta_seconds"]["high"] <= (q or {})["eta_seconds"]["high"], run["steps"]["second_quote"])
    except BaseException as e:  # noqa: BLE001 - recorded, then the knob goes back and everything is cleaned
        check("script_completed", False, repr(e)[:200])
        raise
    finally:
        all_pass = bool(checks) and all(c["pass"] for c in checks.values()) and "script_completed" not in checks
        run["all_pass"] = all_pass
        if knob_lazy and not all_pass:
            r_ = knob("set", "media_analysis_mode", "eager")
            run["knob_back_to_eager"] = r_.returncode == 0
            print("a check failed: media_analysis_mode set back to eager:", run["knob_back_to_eager"], flush=True)
        run["knob_final"] = "lazy" if (knob_lazy and all_pass) else ("eager" if knob_lazy else "untouched (still eager)")
        save()
        if video_id and tok["v"]:   # never leave a video running: cancel it (idempotent) and wait for it to end BEFORE anything it needs is removed
            try:
                vt_ = table("VideosTable")
                if api("GET", f"/users/{sub}/videos/{video_id}")[0] != 200:   # finished videos are left alone
                    api("POST", f"/users/{sub}/videos/{video_id}/cancel")
                end = time.time() + 420
                while time.time() < end:
                    row_ = plain(ddb.get_item(TableName=vt_, Key={"video_id": {"S": video_id}}).get("Item") or {})
                    if row_.get("status") in ("FAILED", "CANCELLED", "REJECTED", "COMPLETED", "COMPLETE", "DONE") or api("GET", f"/users/{sub}/videos/{video_id}")[0] == 200:
                        break
                    time.sleep(5)
                run["video_final_status"] = row_.get("status")
            except Exception as e:  # noqa: BLE001
                run["video_settle_error"] = repr(e)[:100]
            save()
        if not a.keep:
            clean = {}

            def step(name, fn):
                try:
                    clean[name] = fn()
                except Exception as e:  # noqa: BLE001
                    clean[name] = repr(e)[:100]
            if video_id:
                step("delete_video", lambda: api("DELETE", f"/users/{sub}/videos/{video_id}")[0])
            step("library_delete_api", lambda: [api("POST", f"/users/{sub}/library/items/delete", {"ids": lib_ids[i:i + 100]})[0] for i in range(0, len(lib_ids), 100)] if lib_ids else None)

            def sweep_s3(bucket, prefixes):
                n = 0
                for prefix in prefixes:
                    for pg in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
                        keys = [{"Key": o["Key"]} for o in pg.get("Contents", [])]
                        if keys:
                            s3.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
                            n += len(keys)
                return n
            step("media_bucket_objects", lambda: sweep_s3(media_bucket, (f"o/{sub}/", f"t/{sub}/", f"v/{sub}/")))
            step("vidup_bucket_objects", lambda: sweep_s3(vidup_bucket, (f"clips/{sub}/", f"in/{sub}/")))
            step("assets_bucket_objects", lambda: sweep_s3(assets_bucket, (f"uploads/{sub}/", f"generation/v2/{video_id}/" if video_id else "generation/v2/__none__/")))

            def sweep_table(tname, pk, value, keynames):
                n = 0
                for pg in ddb.get_paginator("query").paginate(TableName=tname, KeyConditionExpression=f"{pk} = :u", ExpressionAttributeValues={":u": {"S": value}}):
                    for it in pg.get("Items", []):
                        ddb.delete_item(TableName=tname, Key={k: it[k] for k in keynames})
                        n += 1
                return n
            step("media_rows", lambda: sweep_table(mt, "user_id", sub, ("user_id", "sk")))
            step("usage_rows", lambda: sum(sweep_table(ut, "user_id", f"{p}:{sub}", ("user_id", "day")) for p in ("vidrec", "vidhash", "vidup")))
            for part in ("WalletTable", "EntitlementsTable"):
                def wipe(part=part):
                    t = table(part)
                    ks = [k["AttributeName"] for k in ddb.describe_table(TableName=t)["Table"]["KeySchema"]]
                    return sweep_table(t, "user_id", sub, ks)
                step(part.lower(), wipe)

            def wipe_safety():
                t = table("RequestIntakeSafetyTable")
                return sweep_table(t, "user_id", sub, ("user_id", "ts"))
            step("safety_rows", wipe_safety)

            def wipe_vectors():
                if not vec_bucket or not lib_ids:
                    return 0
                v = sess.client("s3vectors")
                v.delete_vectors(vectorBucketName=vec_bucket, indexName="photos", keys=[f"{sub}:{m}" for m in lib_ids])
                return len(lib_ids)
            step("vectors", wipe_vectors)
            step("cognito_user", lambda: idp.admin_delete_user(UserPoolId=pool, Username=email) or "deleted")
            run["cleanup"] = clean
            save()
            print("cleanup", json.dumps(clean), flush=True)
        print("knob_final:", run["knob_final"], "| all_pass:", all_pass, flush=True)


if __name__ == "__main__":
    main()
