#!/usr/bin/env python3
"""Finds and removes duplicate files in people's My media (R271). READ ONLY unless --apply is given. Never run for real without the lead's word.

Why it exists: new adds are already protected (a same-file pointer `h#<hash>` written with a condition at slot time, docs/NO_DUPLICATE_MEDIA_2026-11-30.md), but a file can
have been added twice before that, or by two clients that fingerprint differently (a video of 128 to 150 MiB is hashed in full by the apps and fingerprinted by the server when it
came from the web; a photo is hashed after the app resized it, so a different app version can produce other bytes). The pointers cannot see those; the files can.

How a duplicate is recognised (per person, never across people), without downloading the library:
  1. Group the READY photos and raw videos by kind and byte size (one ListObjectsV2 per person: size and ETag come with the listing, no GET).
  2. A size group with two or more files is a duplicate group when every file is a single-part upload (its ETag is the MD5 of the bytes) and the ETags are equal.
  3. When a member was uploaded in parts (large videos: the ETag depends on the part size), the members of the group are compared by the server's own fingerprint
     (`vmkfp1`: size and the first, middle and last 4 MiB, three ranged GETs, never the whole file).
  Items linked by the same stored `hash` are one group too.
Cost: ListObjectsV2 about USD 0.005 per 1,000 requests (1,000 objects each), a DynamoDB query per person, and at most 12 MiB of ranged reads per file in a group that holds
a multipart file (USD 0.0004 per 1,000 requests; same-region transfer is free). For a library of 20,000 files: well under USD 0.10.

What --apply does for each group: keeps the OLDEST item (`added`, then id); adds the kept item to every collection the others were in (unless it already holds 50, the
collection limit); points the others' same-file keys at the kept item (so adding that file again is still recognised); deletes the others with the library's own delete
(files, thumbnail, vector, rows, counters, facets, collection counts). Prepared clips made from a deleted video go with it. Dry run (the default) prints numbers only: never a
file name, a title, a place or a hash.

  backend/scripts/dedupe_library.py --stage qa --profile qa --region eu-west-1                       # dry run, every person
  backend/scripts/dedupe_library.py --table T --bucket B --user <sub>                                 # one person
  backend/scripts/dedupe_library.py --stage qa --profile qa --region eu-west-1 --apply --yes-i-mean-it # removes the extras
"""
import argparse
import hashlib
import os
import sys
from typing import Any, Dict, Iterable, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from boto3.dynamodb.conditions import Attr, Key   # noqa: E402

from common import library as lib   # noqa: E402
from common import library_video_raw as raw   # noqa: E402

FP_BLOCK = raw.FP_BLOCK


def users(limit: Optional[int] = None) -> List[str]:
    """Every person with a library (their `stats` row)."""
    out, last = [], None
    while True:
        res = lib.table().scan(FilterExpression=Attr("sk").eq("stats"), ProjectionExpression="user_id", **({"ExclusiveStartKey": last} if last else {}))
        out += [r["user_id"] for r in res.get("Items", [])]
        last = res.get("LastEvaluatedKey")
        if not last or (limit and len(out) >= limit):
            return out[:limit] if limit else out


def ready_items(user: str) -> Dict[str, Dict[str, Any]]:
    """The ready photos and raw videos of one person (a legacy 5 second clip and a transient video are not library files to compare)."""
    out: Dict[str, Dict[str, Any]] = {}
    last = None
    while True:
        res = lib.table().query(KeyConditionExpression=Key("user_id").eq(user) & Key("sk").begins_with("m#"), **({"ExclusiveStartKey": last} if last else {}))
        for it in res.get("Items", []):
            if it.get("st") != "ready" or it.get("transient"):
                continue
            if lib.is_video(it) and not raw.is_raw(it):
                continue
            out[it["sk"][2:]] = it
        last = res.get("LastEvaluatedKey")
        if not last:
            return out


def object_key(user: str, mid: str, it: Dict[str, Any]) -> str:
    return raw.original_key(user, mid, str(it.get("ext") or "mp4")) if lib.is_video(it) else lib.orig_key(user, mid)


def listing(user: str) -> Dict[str, Tuple[int, str]]:
    """key -> (size, etag) of the originals of one person (photos `o/`, raw videos `v/`), from the listing alone."""
    out: Dict[str, Tuple[int, str]] = {}
    for prefix in (f"o/{user}/", f"v/{user}/"):
        token = None
        while True:
            res = lib.s3().list_objects_v2(Bucket=lib.bucket(), Prefix=prefix, **({"ContinuationToken": token} if token else {}))
            for o in res.get("Contents", []):
                out[o["Key"]] = (int(o["Size"]), str(o["ETag"]).strip('"'))
            token = res.get("NextContinuationToken")
            if not token:
                break
    return out


def fingerprint_of(key: str, size: int) -> str:
    """The server's `vmkfp1` fingerprint of one stored object (identical to `library_video_raw.fingerprint`, which needs a row)."""
    h = hashlib.sha256(f"vmkfp1|{size}|".encode())
    small = size <= 3 * FP_BLOCK
    for off in [0] if small else [0, size // 2 - FP_BLOCK // 2, size - FP_BLOCK]:
        end = min(size, off + (size if small else FP_BLOCK)) - 1
        h.update(lib.s3().get_object(Bucket=lib.bucket(), Key=key, Range=f"bytes={off}-{end}")["Body"].read())
    return h.hexdigest()


class _Groups:
    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        self.parent[self.find(a)] = self.find(b)


def find_groups(user: str, items: Optional[Dict[str, Dict[str, Any]]] = None) -> List[List[str]]:
    """Groups (lists of item ids, oldest first) of items of one person that hold the same file. A group has two or more."""
    items = ready_items(user) if items is None else items
    objs = listing(user)
    g = _Groups()
    by_size: Dict[Tuple[bool, int], List[str]] = {}
    by_hash: Dict[str, str] = {}
    for mid, it in items.items():
        g.find(mid)
        if it.get("hash"):
            if it["hash"] in by_hash:
                g.union(mid, by_hash[it["hash"]])
            by_hash.setdefault(it["hash"], mid)
        meta = objs.get(object_key(user, mid, it))
        if meta:
            by_size.setdefault((lib.is_video(it), meta[0]), []).append(mid)
    for (_video, size), mids in by_size.items():
        if len(mids) < 2:
            continue
        etags = {m: objs[object_key(user, m, items[m])][1] for m in mids}
        if any("-" in e for e in etags.values()):   # a multipart upload: its ETag depends on the part size, so compare by the fingerprint
            keyed: Dict[str, str] = {}
            for m in mids:
                fp = fingerprint_of(object_key(user, m, items[m]), size)
                if fp in keyed:
                    g.union(m, keyed[fp])
                keyed.setdefault(fp, m)
        else:
            keyed = {}
            for m in mids:
                if etags[m] in keyed:
                    g.union(m, keyed[etags[m]])
                keyed.setdefault(etags[m], m)
    groups: Dict[str, List[str]] = {}
    for mid in items:
        groups.setdefault(g.find(mid), []).append(mid)
    return [sorted(v, key=lambda m: (items[m].get("added") or "", m)) for v in groups.values() if len(v) > 1]


def merge(user: str, keep: str, extras: List[str], items: Dict[str, Dict[str, Any]]) -> Dict[str, int]:
    """Moves what the extras carry onto the kept item, then deletes the extras. Returns counts."""
    kept = items[keep]
    n_cols = 0
    for mid in extras:
        it = items[mid]
        for cid in sorted(it.get("cols") or []):
            if cid in (kept.get("cols") or set()):
                continue
            try:
                n_cols += lib.change_collection(user, cid, add=[keep])["added"]
                kept.setdefault("cols", set()).add(cid)
            except lib.LibraryError:
                pass
        if it.get("hash") and it["hash"] != kept.get("hash"):   # the extra's own key now leads to the kept item: the same file added again is still recognised
            lib.table().put_item(Item={"user_id": user, "sk": f"h#{it['hash']}", "mid": keep})
    lib.delete_items(user, list(extras))
    return {"deleted": len(extras), "collections_added": n_cols}


def run(*, apply: bool = False, only_user: Optional[str] = None, limit_users: Optional[int] = None, log=print) -> Dict[str, int]:
    tot = {"users": 0, "users_with_duplicates": 0, "items_scanned": 0, "groups": 0, "extra_items": 0, "extra_bytes": 0, "deleted": 0, "collections_added": 0}
    for user in [only_user] if only_user else users(limit_users):
        items = ready_items(user)
        tot["users"] += 1
        tot["items_scanned"] += len(items)
        groups = find_groups(user, items)
        if not groups:
            continue
        tot["users_with_duplicates"] += 1
        for grp in groups:
            extras = grp[1:]
            tot["groups"] += 1
            tot["extra_items"] += len(extras)
            tot["extra_bytes"] += sum(int(items[m].get("size_b") or 0) for m in extras)
            if apply:
                r = merge(user, grp[0], extras, items)
                tot["deleted"] += r["deleted"]
                tot["collections_added"] += r["collections_added"]
    log(("APPLIED" if apply else "DRY RUN (nothing changed)") + ": " + ", ".join(f"{k}={v}" for k, v in tot.items()))
    return tot


def _discover(session, stage: str, table: Optional[str], bucket: Optional[str]) -> Tuple[str, str]:
    if not table:
        names = [n for n in session.client("dynamodb").get_paginator("list_tables").paginate().build_full_result()["TableNames"] if stage in n.lower() and "media" in n.lower()]
        if len(names) != 1:
            raise SystemExit(f"cannot tell the media table for stage {stage!r} (found {len(names)}); pass --table")
        table = names[0]
    if not bucket:
        names = [b["Name"] for b in session.client("s3").list_buckets()["Buckets"] if f"-{stage}-media-" in b["Name"]]
        if len(names) != 1:
            raise SystemExit(f"cannot tell the media bucket for stage {stage!r} (found {len(names)}); pass --bucket")
        bucket = names[0]
    return table, bucket


def main(argv: Optional[Iterable[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--profile")
    ap.add_argument("--region")
    ap.add_argument("--table")
    ap.add_argument("--bucket")
    ap.add_argument("--user", help="one person (their Cognito sub)")
    ap.add_argument("--limit-users", type=int)
    ap.add_argument("--dry-run", action="store_true", default=True, help="the default: print numbers, change nothing")
    ap.add_argument("--apply", action="store_true", help="remove the extras (needs --yes-i-mean-it)")
    ap.add_argument("--yes-i-mean-it", action="store_true")
    a = ap.parse_args(list(argv) if argv is not None else None)
    if a.apply and not a.yes_i_mean_it:
        raise SystemExit("--apply also needs --yes-i-mean-it")
    import boto3

    session = boto3.Session(profile_name=a.profile, region_name=a.region)
    table, bucket = _discover(session, a.stage, a.table, a.bucket)
    os.environ["MEDIA_TABLE"], os.environ["MEDIA_BUCKET"] = table, bucket
    os.environ.setdefault("AWS_DEFAULT_REGION", session.region_name or "eu-west-1")
    if a.profile:
        os.environ["AWS_PROFILE"] = a.profile
    lib.reset_clients()
    run(apply=a.apply, only_user=a.user, limit_users=a.limit_users)
    return 0


if __name__ == "__main__":
    sys.exit(main())
