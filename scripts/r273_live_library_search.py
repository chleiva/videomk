#!/usr/bin/env python3
"""R273: live check of the library search on QA with a THROWAWAY user and neutral test pictures (never the owner's account).

Uploads a few pictures (alpine peaks, beach, cat) with capture dates and NO location (what Android's photo picker gives), then runs the same kinds of question the owner typed two ways:
  deployed  = POST /library/search on the deployed QA API (the code that is live now)
  local     = this checkout's library_search.search() against the same QA table, vectors and models (the fix, before it is deployed)
Prints only test-picture names, counts and modes. Cleans everything up. Costs fractions of a cent (one embedding per picture and per question, one small-model call per question).
Usage: AWS_PROFILE=qa python3 scripts/r273_live_library_search.py --images DIR --out FILE.json
"""
import argparse
import hashlib
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid

import boto3

STACK = "videomk-qa"
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PICS = [  # file, name, capture time, lat, lon
    ("alps0.jpg", "alps-a", "2026-05-10T10:00:00", None, None), ("alps1.jpg", "alps-b", "2026-05-11T10:00:00", None, None),
    ("alps20.jpg", "alps-c", "2026-05-12T10:00:00", None, None), ("alps21.jpg", "alps-d", "2026-05-12T15:00:00", None, None),
    ("beach0.jpg", "beach-a", "2026-10-02T10:00:00", None, None), ("beach1.jpg", "beach-b", "2026-10-03T10:00:00", None, None),
    ("cat0.jpg", "cat-a", "2022-08-02T10:00:00", None, None), ("cat1.jpg", "cat-b", "2022-08-03T10:00:00", None, None),
]
QUESTIONS = ["switzerland", "Wengen", "snow peaks in Switzerland", "May", "cat on the sofa", "beach in October", "snow peaks in March 2030"]


def multipart(fields, filename, data):
    b = "----r273" + uuid.uuid4().hex
    out = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    out.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + data + b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    sess = boto3.Session(profile_name=os.environ.get("AWS_PROFILE", "qa"), region_name="eu-west-1")
    outs = {o["OutputKey"]: o["OutputValue"] for o in sess.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}
    base, pool, cid = outs["ApiUrl"].rstrip("/"), outs["UserPoolId"], outs["MobileClientId"]
    idp = sess.client("cognito-idp")
    cfg = sess.client("lambda").get_function_configuration(FunctionName="library_api")["Environment"]["Variables"]
    for k in ("MEDIA_TABLE", "MEDIA_BUCKET", "VECTOR_BUCKET", "VECTOR_INDEX"):
        os.environ[k] = cfg[k]
    os.environ.update({"AWS_REGION": "eu-west-1", "AWS_DEFAULT_REGION": "eu-west-1", "BEDROCK_REGION": "eu-west-1", "AWS_PROFILE": os.environ.get("AWS_PROFILE", "qa")})
    sys.path.insert(0, os.path.join(ROOT, "backend", "lambdas"))
    from common import library as lib   # noqa: E402
    from common import library_search as search   # noqa: E402
    from engine import llm   # noqa: E402

    email, pw = f"r273-{secrets.token_hex(4)}@example.org", "Aa1!" + secrets.token_urlsafe(14)
    idp.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=pw, Permanent=True)
    sub = idp.admin_get_user(UserPoolId=pool, Username=email)["Username"]
    tok = idp.admin_initiate_auth(UserPoolId=pool, ClientId=cid, AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": email, "PASSWORD": pw})["AuthenticationResult"]["IdToken"]
    run = {"user": sub[:8] + "...", "pictures": len(PICS), "deployed": {}, "local": {}}

    def call(method, path, body=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok, "X-Locale": "en"})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                t = r.read().decode()
                return r.status, json.loads(t) if t else None, time.time() - t0
        except urllib.error.HTTPError as e:
            return e.code, {"raw": e.read().decode()[:200]}, time.time() - t0

    L = f"/users/{sub}/library"
    names = {}
    try:
        datas = [open(os.path.join(a.images, f), "rb").read() for f, *_ in PICS]
        items = [{"size": len(d), "sha256": hashlib.sha256(d).hexdigest(), "taken": t, **({"lat": la, "lon": lo} if la is not None else {})} for d, (_f, _n, t, la, lo) in zip(datas, PICS)]
        st, slots, _ = call("POST", f"{L}/uploads", {"items": items})
        assert st == 200, (st, slots)
        for d, (f, n, *_), up in zip(datas, PICS, slots["uploads"]):
            body, ct = multipart(up["fields"], f, d)
            urllib.request.urlopen(urllib.request.Request(up["url"], data=body, method="POST", headers={"Content-Type": ct}), timeout=60).read()
            names[up["id"]] = n
        for _ in range(60):   # until all are ready
            st, page, _ = call("GET", f"{L}/items?limit=100")
            if st == 200 and len(page["items"]) == len(PICS):
                break
            time.sleep(2)
        run["ready"] = len(page["items"])
        vec_keys = lib.vectors().list_vectors(vectorBucketName=os.environ["VECTOR_BUCKET"], indexName=os.environ["VECTOR_INDEX"], maxResults=500)
        run["vectors_of_user"] = sum(1 for v in vec_keys["vectors"] if v["key"].startswith(sub + ":"))
        st, summ, _ = call("GET", f"{L}")
        run["places_in_library"] = len(lib.facets(sub)["p"]) + len(lib.facets(sub)["c"])

        def label(items_):
            return [names.get(i["id"], "?") for i in items_]

        def ask(system, user):
            return llm.complete(system, user, max_tokens=300, model=llm.REVIEW_MODEL, effort="low")[0]

        def show(res, secs):
            u = res["understood"]
            return {"mode": res["mode"], "n": len(res["items"]), "top": label(res["items"])[:4], "counts": res.get("counts"), "chips": [c["kind"] + ":" + c["label"] for c in u["chips"]], "relaxed": u.get("relaxed"), "secs": round(secs, 2)}

        def run_all(tag):
            for q in QUESTIONS:
                st, res, secs = call("POST", f"{L}/search", {"query": q, "limit": 60, "kind": "all"})
                run["deployed"][f"{tag}|{q}"] = {"status": st, **(show(res, secs) if st == 200 else res)}
                t0 = time.time()
                res = search.search(sub, q, kind="all", ask=ask)
                run["local"][f"{tag}|{q}"] = show(res, time.time() - t0)
                print(q, "| deployed:", run["deployed"][f"{tag}|{q}"].get("mode"), run["deployed"][f"{tag}|{q}"].get("top"), "| local:", run["local"][f"{tag}|{q}"]["mode"], run["local"][f"{tag}|{q}"]["top"], flush=True)

        run_all("A no location, no collection")
        st, col, _ = call("POST", f"{L}/collections", {"name": "Wengen"})
        ids_by_name = {v: k for k, v in names.items()}
        call("POST", f"{L}/collections/{col['id']}/items", {"add": [ids_by_name["beach-a"], ids_by_name["cat-a"]]})   # deliberately unlike "Wengen": only the NAME can bring them first
        run_all("B collection Wengen holds beach-a and cat-a")
    finally:
        clean = {}
        try:
            ids = list(names)
            if ids:
                st, d, _ = call("POST", f"{L}/items/delete", {"ids": ids})
                clean["delete"] = st
            tbl = lib.table()
            left = tbl.query(KeyConditionExpression=boto3.dynamodb.conditions.Key("user_id").eq(sub))["Items"]
            for r in left:
                tbl.delete_item(Key={"user_id": sub, "sk": r["sk"]})
            clean["rows_removed"] = len(left)
            vk = [v["key"] for v in lib.vectors().list_vectors(vectorBucketName=os.environ["VECTOR_BUCKET"], indexName=os.environ["VECTOR_INDEX"], maxResults=500)["vectors"] if v["key"].startswith(sub + ":")]
            clean["vectors_left"] = len(vk)
            if vk:
                lib.vectors().delete_vectors(vectorBucketName=os.environ["VECTOR_BUCKET"], indexName=os.environ["VECTOR_INDEX"], keys=vk)
        except Exception as e:   # noqa: BLE001
            clean["error"] = repr(e)[:100]
        idp.admin_delete_user(UserPoolId=pool, Username=email)
        run["cleanup"] = clean
        json.dump(run, open(a.out, "w"), indent=1, default=str)
        print("cleanup", clean)


if __name__ == "__main__":
    main()
