#!/usr/bin/env python3
"""R427: record the HTTP answers of the free public Wikipedia, Wikimedia Commons and Openverse APIs for the picture scenes the R424 fixtures lose (tests/fixtures/media_invariant_r424), so the sourcing
tests and the recovery replay run offline. A handful of polite, sequential GETs (1.5 s apart, descriptive User-Agent, no key, no image download); run it by hand, never from a test.

    python backend/scripts/sourcing_v2_record_r427.py            # records tests/fixtures/sourcing_v2_r427/http.json.gz (url -> parsed JSON)

It runs the real code (`wiki_media.candidates`, `stock.openverse_search` with the relaxed filters for every query variant) with a recording fetch, so the recorded URLs are exactly the ones the code asks for.
"""
import gzip
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
os.environ.setdefault("HTTP_USER_AGENT", "videomk/1.0 (sourcing fixture recorder; low volume, sequential)")

from engine import netsafe, query_rewrite, stock, wiki_media   # noqa: E402

GAP_S = 1.5
FIX = os.path.join(ROOT, "tests", "fixtures")
OUT = os.path.join(FIX, "sourcing_v2_r427", "http.json.gz")


def lost_beats():
    """(fixture, id, query, alt, narration, aspect) of every picture scene without media in the two R424 fixtures."""
    sys.path.insert(0, ROOT)
    from engine import media_contract, timeline
    out = []
    for name in ("india_plan", "ww2_plan"):
        plan = json.load(open(os.path.join(FIX, "media_invariant_r424", name + ".json")))
        lost = {v["id"] for v in media_contract.check(plan, timeline.beat_info_from_plan(plan))}
        for b in plan["beats"]:
            if b["id"] in lost:
                p = b["scene"]["props"]
                out.append((name, b["id"], p.get("image_query", ""), p.get("alt", ""), b.get("narration", ""), (plan.get("frame") or {}).get("aspect", "16:9")))
    return out


def main() -> None:
    rec = json.load(gzip.open(OUT, "rt")) if os.path.exists(OUT) else {}
    calls = {"n": 0}

    def fetch(url, headers=None):
        if url in rec:
            return rec[url]
        time.sleep(GAP_S)
        calls["n"] += 1
        data = netsafe.fetch_json(url, timeout=25)
        rec[url] = data
        return data

    try:
        for name, bid, q, a, n, aspect in lost_beats():
            print(name, bid, q, "->", query_rewrite.variants(q, a, n), flush=True)
            got = wiki_media.candidates(q, a, n, aspect=aspect, fetch=fetch)
            print("   wiki candidates:", [(c["id"], c["license"], c["rank"]) for c in got], flush=True)
            for v in query_rewrite.variants(q, a, n):
                try:
                    stock.openverse_search(v, fetch, relaxed={"aspect": aspect, "by_sa": False})
                except netsafe.FetchError as e:
                    print("  openverse failed", v, e, flush=True)
    finally:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with gzip.GzipFile(OUT, "wb", mtime=0) as gz:   # mtime 0: the same answers give the same bytes
            gz.write(json.dumps(rec, sort_keys=True, separators=(",", ":")).encode())
        print("real requests this run:", calls["n"], "recorded urls:", len(rec), "bytes:", os.path.getsize(OUT))


if __name__ == "__main__":
    main()
