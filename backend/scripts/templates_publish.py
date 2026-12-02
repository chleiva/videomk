#!/usr/bin/env python3
"""R393: validate and publish the template catalog of a stage (configuration only: no Lambda deploy), or roll it back.

  python3 backend/scripts/templates_publish.py --stage qa                    # DRY RUN (default): validate, compare with what is published, show what would happen
  python3 backend/scripts/templates_publish.py --stage qa --apply            # upload (history copy first, then the live object)
  python3 backend/scripts/templates_publish.py --stage qa --rollback         # DRY RUN of a rollback to the previous published version
  python3 backend/scripts/templates_publish.py --stage qa --rollback --apply
  python3 backend/scripts/templates_publish.py --offline                     # validate only (no AWS at all)

Checks (the same code the Lambdas use, common/templates.py): schema, typed settings through the existing validators, slots, EN and ES strings, unique ids and order, preview keys exist (a file under --previews-dir,
or an object already published), and VERSION BUMPS: a template whose settings or slots changed must have a higher `version`; `catalog_version` must go up for any change. Live object: s3://<catalog bucket>/templates/catalog.json,
history: templates/history/catalog-<UTC>-v<catalog_version>.json, previews: templates/<preview key>. The Lambdas cache the live object for 60 s and fall back to the copy bundled in the code.
Cost: USD 0 (S3 requests only). Stages: qa and prod live in the same account (profile qa), each with its own catalog bucket, so a template can be tested on QA before prod.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
from common import templates  # noqa: E402

STAGES = {"qa": {"profile": "qa", "region": "eu-west-1", "account": "552357225438"}, "prod": {"profile": "qa", "region": "eu-west-1", "account": "552357225438"}}   # = common/catalog_store._STAGES (not imported: it needs numpy)
LIVE, HISTORY = "templates/catalog.json", "templates/history/"


class Store:
    """The five operations the script needs, over a stage's catalog bucket (tests pass a fake with the same methods)."""

    def get(self, key: str) -> Optional[bytes]: raise NotImplementedError
    def put(self, key: str, data: bytes, content_type: str) -> None: raise NotImplementedError
    def has(self, key: str) -> bool: raise NotImplementedError
    def list(self, prefix: str) -> List[str]: raise NotImplementedError


class S3Store(Store):
    def __init__(self, stage: str):
        import boto3
        c = STAGES[stage]
        self.bucket = f"videomk-{stage}-catalog-{c['account']}"
        self.s3 = boto3.Session(profile_name=c["profile"], region_name=c["region"]).client("s3")

    def get(self, key):
        try:
            return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except self.s3.exceptions.NoSuchKey:
            return None

    def put(self, key, data, content_type):
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, CacheControl="max-age=60")

    def has(self, key):
        try:
            self.s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:   # noqa: BLE001
            return False

    def list(self, prefix):
        out, token = [], None
        while True:
            r = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=prefix, **({"ContinuationToken": token} if token else {}))
            out += [o["Key"] for o in r.get("Contents", [])]
            token = r.get("NextContinuationToken")
            if not token:
                return sorted(out)


def _load(raw: Optional[bytes]) -> Optional[Dict[str, Any]]:
    return json.loads(raw.decode("utf-8")) if raw else None


def check(new: Dict[str, Any], old: Optional[Dict[str, Any]], store: Optional[Store], previews_dir: Optional[str], strict: bool) -> List[str]:
    errs = templates.validate_catalog(new, strict_previews=strict)
    if errs:
        return errs
    errs += templates.version_problems(new, old)
    if old is not None:
        changed = json.dumps(new, sort_keys=True) != json.dumps(old, sort_keys=True)
        if changed and new["catalog_version"] <= old.get("catalog_version", 0):
            errs.append(f"catalog_version must go up from {old.get('catalog_version')} (it is {new['catalog_version']})")
    for t in new["templates"]:
        pv = t["preview"]
        if pv.get("placeholder"):
            continue
        for k in ("image", "loop"):
            key = pv[k]
            local = os.path.join(previews_dir, key) if previews_dir else None
            if local and os.path.isfile(local):
                continue
            if store is not None and store.has("templates/" + key):
                continue
            errs.append(f"template {t['id']!r}: preview {k} {key!r} not found (put the file under --previews-dir or publish it first)")
    return errs


def apply(new: Dict[str, Any], store: Store, previews_dir: Optional[str], now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    data = json.dumps(new, ensure_ascii=False, indent=1).encode("utf-8")
    for t in new["templates"]:   # previews first: the catalog never points at a missing file
        pv = t["preview"]
        if not pv.get("placeholder") and previews_dir:
            for k in ("image", "loop"):
                p = os.path.join(previews_dir, pv[k])
                if os.path.isfile(p):
                    ct = "video/mp4" if p.endswith(".mp4") else "image/webp" if p.endswith(".webp") else "image/jpeg" if p.endswith((".jpg", ".jpeg")) else "image/png"
                    store.put("templates/" + pv[k], open(p, "rb").read(), ct)
    hist = f"{HISTORY}catalog-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(now))}-v{new['catalog_version']}.json"
    store.put(hist, data, "application/json")   # the history copy first, then the live object
    store.put(LIVE, data, "application/json")
    return {"history": hist, "live": LIVE, "sha": hashlib.sha256(data).hexdigest()[:12]}


def rollback_target(store: Store) -> Optional[str]:
    """The newest history object whose content differs from the live one (= the previous published version)."""
    live = store.get(LIVE)
    for key in sorted(store.list(HISTORY), reverse=True):
        if store.get(key) != live:
            return key
    return None


def main(argv: Optional[List[str]] = None, store: Optional[Store] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", choices=sorted(STAGES), default="qa")
    ap.add_argument("--file", default=templates.BUNDLED, help="the catalog JSON to publish (default: the copy bundled in the code)")
    ap.add_argument("--previews-dir", default=os.path.join(HERE, "template_previews"), help="a folder holding the preview files named by the catalog keys (default: backend/scripts/template_previews, committed with the repo)")
    ap.add_argument("--strict", action="store_true", help="refuse placeholder previews (use for prod)")
    ap.add_argument("--apply", action="store_true", help="really upload / roll back (default is a dry run)")
    ap.add_argument("--rollback", action="store_true", help="put the previous published version back")
    ap.add_argument("--offline", action="store_true", help="validate only, no AWS")
    a = ap.parse_args(argv)
    if a.offline:
        store = None
    elif store is None:
        store = S3Store(a.stage)
    mode = "APPLY" if a.apply else "DRY RUN"
    if a.rollback:
        if store is None:
            print("rollback needs AWS (not --offline)")
            return 2
        key = rollback_target(store)
        if not key:
            print("nothing to roll back to (no older history copy)")
            return 1
        print(f"[{mode}] rollback {a.stage}: live <- {key}")
        if a.apply:
            store.put(LIVE, store.get(key) or b"", "application/json")
            print("done; the Lambdas pick it up within about 60 s")
        return 0
    new = json.load(open(a.file, encoding="utf-8"))
    old = _load(store.get(LIVE)) if store is not None else None
    errs = check(new, old, store, a.previews_dir, a.strict)
    ids = [f"{t['id']}@{t['version']}{' (gated)' if t['gated'] else ''}" for t in sorted(new.get("templates", []), key=lambda t: t.get("order", 0))] if isinstance(new, dict) and isinstance(new.get("templates"), list) else []
    print(f"[{mode}] stage={a.stage} catalog_version={new.get('catalog_version') if isinstance(new, dict) else '?'} templates: {', '.join(ids)}")
    if errs:
        print("REFUSED:")
        for e in errs:
            print("  -", e)
        return 1
    print("valid" + (" (offline: no comparison with the published copy)" if store is None else f"; published version: {old.get('catalog_version') if old else 'none'}"))
    if a.apply and store is not None:
        print("uploaded:", json.dumps(apply(new, store, a.previews_dir)))
    elif a.apply:
        print("--apply needs AWS (not --offline)")
        return 2
    else:
        print("dry run: nothing uploaded (add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
