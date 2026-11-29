#!/usr/bin/env python3
"""ONE live check on QA of a big library video (R216): a real multi-GB file goes through the REAL customer HTTP path of My media (Cognito login -> API Gateway -> library API), by multipart,
with an interruption in the middle (fresh links by id, the same slot), then the analysis completes (poster, facts, vector) and the original answers ranged reads. QA only.

  AWS_PROFILE=qa AWS_REGION=eu-west-1 python3 scripts/r216_large_upload_check.py --email-file F --password-file F --video FILE --out DIR [--interrupt-after 3]

The throwaway QA user and its plan (Pro) are made and removed by the caller (docs/MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md). ONE file, one part at a time, no retry loop on the paid step (complete is
called once). The ID token stays in memory (never printed or written); signed links are used and never stored. Writes DIR/run.json (ids, sizes, timings, no links).
Cost: S3 PUT requests (about 0.005 USD per 1,000), the object for a few minutes, one analysis run (about 0.005 USD): under 0.02 USD for 3 GB.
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


class Api:
    def __init__(self, base, tok, sub):
        self.base, self.tok, self.sub = base.rstrip("/"), tok, sub

    def call(self, method, path, body=None, query=""):
        req = urllib.request.Request(f"{self.base}/users/{self.sub}/library{path}{query}", data=json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.tok, "X-Locale": "en"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                t = r.read().decode()
                return r.status, json.loads(t) if t else None
        except urllib.error.HTTPError as e:
            t = e.read().decode()
            try:
                return e.code, json.loads(t)
            except ValueError:
                return e.code, {"raw": t[:200]}


def put_part(url, data):
    req = urllib.request.Request(url, data=data, method="PUT")
    with urllib.request.urlopen(req, timeout=900) as r:
        return r.headers["ETag"]


def read_part(f, offset, length):
    f.seek(offset)
    return f.read(length)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--email-file", required=True)
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--interrupt-after", type=int, default=3, help="parts sent before the links are asked for again (0: never)")
    ap.add_argument("--max-wait", type=int, default=900, help="seconds to wait for the analysis")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    size = os.path.getsize(a.video)
    sess = boto3.Session(profile_name="qa", region_name="eu-west-1")
    outs = {o["OutputKey"]: o["OutputValue"] for o in sess.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}
    pool, cid = outs["UserPoolId"], outs["MobileClientId"]
    idp = sess.client("cognito-idp")
    email, pw = open(a.email_file).read().strip(), open(a.password_file).read().strip()
    r = idp.admin_initiate_auth(UserPoolId=pool, ClientId=cid, AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": email, "PASSWORD": pw})
    tok = r["AuthenticationResult"]["IdToken"]   # the main API's authorizer takes the ID token
    sub = idp.admin_get_user(UserPoolId=pool, Username=email)["Username"]
    api = Api(outs["ApiUrl"], tok, sub)
    run = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "size_bytes": size, "checks": {}}

    def check(name, ok, detail=""):
        run["checks"][name] = {"ok": bool(ok), "detail": str(detail)[:300]}
        print(("PASS " if ok else "FAIL ") + name, str(detail)[:200], flush=True)
        json.dump(run, open(os.path.join(a.out, "run.json"), "w"), indent=1)
        if not ok:
            sys.exit(f"check failed: {name}")

    st, s = api.call("GET", "/summary")
    v = (s or {}).get("videos") or {}
    run["summary_videos"] = v
    check("summary_limits", st == 200 and v.get("max_file_bytes", 0) >= 20_000_000_000 and v.get("max_seconds", 0) >= 14_400, {k: v.get(k) for k in ("max_file_bytes", "max_seconds", "limit_bytes", "can_add")})
    check("fits_the_plan", v.get("can_add") and v.get("limit_bytes", 0) >= size, f"limit_bytes={v.get('limit_bytes')} size={size}")
    used_before = (s or {}).get("used_bytes")

    t0 = time.time()
    st, slot = api.call("POST", "/items", {"items": [{"size_bytes": size, "content_type": "video/mp4"}]})   # the bulk shape; no sha256, as for any big file
    item = ((slot or {}).get("items") or [{}])[0]
    check("slot", st == 200 and item.get("status") == "upload" and item.get("upload", {}).get("type") == "multipart", {"status": item.get("status"), "code": item.get("code"), "message": item.get("message")})
    mid, up = item["id"], item["upload"]
    ps, parts = up["part_size"], up["parts"]
    run.update({"id": mid, "part_size": ps, "parts": len(parts), "expires_in": item.get("expires_in")})
    check("big_parts", (size <= 2 * 1024 ** 3 or ps == 64 * 1024 ** 2) and sum(p["bytes"] for p in parts) == size, f"part_size={ps} parts={len(parts)}")

    etags = {}
    resumed = False
    with open(a.video, "rb") as f:
        n = 0
        while n < len(parts):
            p = parts[n]
            if a.interrupt_after and n == a.interrupt_after and not resumed:
                resumed = True
                st, c = api.call("POST", f"/items/{mid}", {"links": True})   # what an app does when its links are old: the same slot, what arrived is kept
                done = {d["n"]: d["etag"] for d in (c or {}).get("parts_done", [])}
                check("fresh_links_same_slot", st == 200 and c.get("id") == mid and c.get("status") == "upload" and set(done) == set(range(1, a.interrupt_after + 1)) and all(etags[k] == done[k] for k in done),
                      {"status": st, "parts_done": sorted(done), "id_same": (c or {}).get("id") == mid})
                parts = c["upload"]["parts"]
                continue
            t1 = time.time()
            etags[p["n"]] = put_part(p["url"], read_part(f, (p["n"] - 1) * ps, p["bytes"]))
            n += 1
            if n % 5 == 0 or n == len(parts):
                print(f"  part {n}/{len(parts)} {round((time.time() - t1), 1)} s", flush=True)
    run["upload_s"] = round(time.time() - t0)

    st, c = api.call("POST", f"/items/{mid}", {"parts": [{"n": k, "etag": etags[k]} for k in sorted(etags)]})   # ONE complete: starts the paid work
    check("complete", st == 202, {"status": st, "answer": c})
    t2 = time.time()
    last, final = None, None
    while time.time() - t2 < a.max_wait:
        st, j = api.call("GET", "/items", query=f"?ids={mid}")
        it = ((j or {}).get("items") or [{}])[0]
        if it.get("status") != last:
            print(round(time.time() - t2), "poll", it.get("status"), flush=True)
            last = it.get("status")
        if it.get("status") in ("ready", "rejected", "failed", "duplicate", "not_found"):
            final = it
            break
        time.sleep(3)
    run["analysis_s"] = round(time.time() - t2)
    check("analysis_ready", final and final.get("status") == "ready", {"status": (final or {}).get("status"), "code": (final or {}).get("code"), "wall_s": run["analysis_s"]})

    st, d = api.call("GET", f"/items/{mid}")
    run["facts"] = {k: d.get(k) for k in ("w", "h", "fps", "duration", "bytes", "has_audio", "taken")}
    check("facts", st == 200 and d.get("bytes") == size and d.get("duration", 0) > 0 and d.get("w", 0) >= 1000, run["facts"])

    def head(url, rng=None):
        req = urllib.request.Request(url, headers={"Range": rng} if rng else {})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.headers.get("Content-Type"), r.headers.get("Content-Range"), len(r.read(2048))

    th, po = head(d["thumb_url"]), head(d["poster_url"])
    orig = head(d["url"], "bytes=0-1023")
    check("thumbnail_and_poster", th[0] == 200 and th[1] == "image/jpeg" and po[0] == 200 and po[1] == "image/jpeg", {"thumb": th[:2], "poster": po[:2]})
    check("original_ranged_read", orig[0] == 206 and (orig[2] or "").endswith(f"/{size}"), {"status": orig[0], "range": orig[2]})

    st, sm = api.call("GET", "/summary")
    run["used_bytes_after_add"] = (sm or {}).get("used_bytes")
    check("counted_in_the_library", (sm or {}).get("used_bytes", 0) - (used_before or 0) == size and sm["videos"]["used_bytes"] >= size, {"used_bytes": run["used_bytes_after_add"]})

    st, dl = api.call("POST", "/items/delete", {"ids": [mid]})   # clean up what this check added
    st2, sm2 = api.call("GET", "/summary")
    check("deleted_and_space_returned", st == 200 and (dl or {}).get("deleted") == 1 and (sm2 or {}).get("used_bytes") == used_before, {"deleted": (dl or {}).get("deleted"), "used_bytes": (sm2 or {}).get("used_bytes")})
    run["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    json.dump(run, open(os.path.join(a.out, "run.json"), "w"), indent=1)
    print("ALL PASSED", json.dumps({k: run[k] for k in ("size_bytes", "parts", "upload_s", "analysis_s")}))


if __name__ == "__main__":
    main()
