#!/usr/bin/env python3
"""The ONE live check of the video digest (R247, docs/VIDEO_DIGEST_CONTRACT_2026-11-30.md section 11): digest a few real sources on QA, show the digests (tokens, cost, seconds), then digest them AGAIN to prove the cache.

  python backend/scripts/digest_live_check.py --user <qa account sub> trip=/path/trip16min.mp4 talk=/path/talk10min.mp4 c1=/path/a.mp4 c2=/path/b.mp4 c3=/path/c.mp4          # DRY RUN: the plan and the estimates, nothing spent
  AWS_PROFILE=qa python backend/scripts/digest_live_check.py --run --user <sub> trip=... talk=... c1=... c2=... c3=...                                                  # the real run

Only stage qa (the account is checked against stages.json; prod is refused). Each file goes to the lv upload bucket as `orig/<user>/<id>.<ext>` (the digest reads it in place), the digest API function is invoked directly (your
credentials need lambda:InvokeFunction on `videomk-qa-lvd-api`), the status is polled, the digests are read inline and printed, `start` is called a second time and must answer `cached` with `charge_usd` 0. The uploaded originals are
deleted at the end (`--keep` leaves them). Spend: the sum of the digests' own `c_digest_usd` is checked against `--cap-usd` (default 0.60) while polling; the estimate is printed first and the run refuses to start when it passes the cap.
No secret is printed. Downloads of test videos belong OUTSIDE the repo; delete them when done.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
from lv import digest as D   # noqa: E402

EXTS = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
TERMINAL = ("ready", "failed", "refused", "not_found", "expired")


def probe_seconds(path: str) -> float:
    """The length of a local file with ffprobe (0 when it cannot be read)."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path], capture_output=True, text=True, timeout=60)
        return float(out.stdout.strip() or 0)
    except Exception:   # noqa: BLE001
        return 0.0


def plan(sources: dict) -> dict:
    """What the run would be: per source its length and the estimate; the total typical and worst case (pure, no AWS)."""
    rows, tot, worst = [], 0.0, 0.0
    for name, path in sources.items():
        d = probe_seconds(path)
        e = D.estimate_cost(d if d > 0 else 600.0, True) if d > 0 else D.estimate_cost(600.0, True)
        rows.append({"name": name, "path": os.path.basename(path), "duration_s": round(d, 1), "light": D.is_light(d), "moments_cap": D.moments_cap(d), "typical_usd": e["typical_usd"], "max_usd": e["max_usd"]})
        tot += e["typical_usd"]
        worst += e["max_usd"]
    return {"sources": rows, "typical_usd": round(tot, 4), "max_usd": round(worst, 4)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("sources", nargs="+", help="name=path (the file to digest)")
    ap.add_argument("--user", required=True, help="the QA account's id (the token `sub`)")
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--run", action="store_true", help="really do it (default: print the plan and stop)")
    ap.add_argument("--cap-usd", type=float, default=0.60)
    ap.add_argument("--timeout-min", type=float, default=30.0)
    ap.add_argument("--keep", action="store_true", help="keep the uploaded originals")
    ap.add_argument("--save-dir", default="", help="write each full digest (and its status) as <ref>.json here")
    ap.add_argument("--tokens", type=int, default=900, help="the token budget of the inline view that is printed")
    a = ap.parse_args()
    if a.stage != "qa":
        print("only stage qa: this check never touches prod")
        return 2
    srcs = {}
    for s in a.sources:
        name, _, path = s.partition("=")
        if not path or not os.path.isfile(path) or not path.lower().endswith(EXTS):
            print(f"not a video file: {s!r}")
            return 2
        srcs[name] = path
    p = plan(srcs)
    print(json.dumps(p, indent=1))
    if p["max_usd"] > a.cap_usd:
        print(f"REFUSED: the worst case {p['max_usd']} is over the cap {a.cap_usd}")
        return 3
    if not a.run:
        print("dry run: nothing was uploaded or spent (add --run)")
        return 0
    import boto3
    with open(os.path.join(HERE, "..", "stages.json")) as f:
        cfg = json.load(f)[a.stage]
    sess = boto3.Session(profile_name=os.environ.get("AWS_PROFILE") or cfg["profile"], region_name=cfg["region"])
    acct = sess.client("sts").get_caller_identity()["Account"]
    if acct != cfg["account"]:
        print(f"refusing: stage {a.stage} belongs to account {cfg['account']} but the credentials are for {acct}")
        return 2
    bucket, fn = f"videomk-{a.stage}-lv-{acct}", f"videomk-{a.stage}-lvd-api"
    s3, lam = sess.client("s3"), sess.client("lambda")
    ids, keys = {}, []
    for name, path in srcs.items():
        up = uuid.uuid4().hex + os.path.splitext(path)[1].lower()
        s3.upload_file(path, bucket, f"orig/{a.user}/{up}")
        keys.append(f"orig/{a.user}/{up}")
        ids[name] = up

    def call(payload):
        r = lam.invoke(FunctionName=fn, InvocationType="RequestResponse", Payload=json.dumps({"user_id": a.user, **payload}).encode())
        out = json.loads(r["Payload"].read().decode())
        if r.get("FunctionError") or not out.get("ok"):
            raise SystemExit("the digest API answered: " + json.dumps(out)[:300])
        return out

    try:
        body = [{"ref": n, "upload_id": ids[n], **({"duration_s": row["duration_s"]} if row["duration_s"] else {})} for n, row in zip(srcs, p["sources"])]
        t0 = time.time()
        first = call({"op": "start", "sources": body})
        by = {r["ref"]: r for r in first["results"]}
        print("start:", json.dumps(first["summary"]))
        done, spent, seen_at = {}, 0.0, {}
        while time.time() - t0 < a.timeout_min * 60:
            st = call({"op": "status", "digest_ids": [r["digest_id"] for r in first["results"] if r.get("digest_id")]})["results"]
            done = {r["digest_id"]: r for r in st if r["status"] in TERMINAL}
            for d_id in done:
                seen_at.setdefault(d_id, round(time.time() - t0, 1))   # seconds from the start call to the first poll that saw it finished (10 s resolution)
            spent = sum(float(r.get("cost", {}).get("c_digest_usd", 0)) for r in st) + sum(float(r.get("cost_so_far_usd", 0)) for r in st)
            if spent > a.cap_usd:
                print(f"STOP: {spent:.4f} USD spent, over the cap {a.cap_usd} (the running digests cannot be cancelled: they end by themselves)")
                break
            if len(done) == len(st):
                break
            time.sleep(10)
        secs = time.time() - t0
        got = call({"op": "get", "digest_ids": list(done), "inline": True, "max_tokens": a.tokens})["results"]
        total = 0.0
        for g in got:
            ref = next(n for n, r in by.items() if r.get("digest_id") == g["digest_id"])
            c = g.get("cost", {})
            total += float(c.get("c_digest_usd", 0))
            print(f"\n== {ref}: {g['status']}  moments {g.get('moments')}  tokens {g.get('tokens')}  cost {c.get('c_digest_usd')}  (transcribe {c.get('transcribe_seconds')} s, {c.get('model_calls')} model calls)  done after {seen_at.get(g['digest_id'])} s")
            if g.get("digest"):
                print(D.render_text(g["digest"]))
            if a.save_dir:
                os.makedirs(a.save_dir, exist_ok=True)
                full = call({"op": "get", "digest_ids": [g["digest_id"]], "inline": True})["results"][0]
                with open(os.path.join(a.save_dir, f"{ref}.json"), "w") as f:
                    json.dump({"status": {k: v for k, v in full.items() if k != "digest"}, "seconds_to_ready_10s_resolution": seen_at.get(g["digest_id"]), "digest": full.get("digest")}, f, indent=1, ensure_ascii=False)
        print(f"\nall digests: {secs:.0f} s wall, {total:.4f} USD (estimate {p['typical_usd']}, cap {a.cap_usd})")
        again = call({"op": "start", "sources": body})
        print("again:", json.dumps(again["summary"]), [(r["ref"], r.get("action"), r.get("charge_usd")) for r in again["results"]])
        if not all(r.get("action") == "cached" and r.get("charge_usd") == 0 for r in again["results"] if r["status"] == "ready"):
            print("CACHE CHECK FAILED")
            return 1
    finally:
        if not a.keep:
            for k in keys:
                s3.delete_object(Bucket=bucket, Key=k)
    return 0


if __name__ == "__main__":
    sys.exit(main())
