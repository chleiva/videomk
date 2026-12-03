#!/usr/bin/env python3
"""R427: replay the picture scenes that the R424 fixtures lose (the saved 'All about india' plan and the reconstructed 'Explain WW2' plan) through the new sourcing routes, OFFLINE, on the recorded answers of the
public Wikipedia, Wikimedia Commons and Openverse APIs (tests/fixtures/sourcing_v2_r427/http.json.gz, recorded by sourcing_v2_record_r427.py). No network, no model: the reviewer (Haiku, USD) is NOT replayed.

What it counts, per lost picture scene:
  wiki     candidates the Wikipedia/Commons entity route would show the reviewer (the named thing resolved to an article, files with an allowed machine-readable licence, size and shape fit)
  openverse candidates the relaxed Openverse search would show, over the query variants (CC0, PDM, CC BY)
  legacy   the same raw Openverse answers under the OLD client-side bar (width 1600, shape 1.3): an UPPER bound of what the old search could have shown (the old query also filtered on the server)
A scene is "recovered" when at least one route has a candidate for the reviewer. Whether the reviewer accepts it is the part that costs money and is not replayed here.

    python backend/scripts/sourcing_v2_replay_r427.py [--json]
"""
import gzip
import json
import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(ROOT, "lambdas"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from engine import assets, media_contract, media_trace, netsafe, query_rewrite, stock, timeline, wiki_media   # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures")
HTTP = os.path.join(FIX, "sourcing_v2_r427", "http.json.gz")


def load_http() -> Dict[str, Any]:
    return json.load(gzip.open(HTTP, "rt"))


def lost_scenes(name: str) -> List[Dict[str, Any]]:
    plan = json.load(open(os.path.join(FIX, "media_invariant_r424", name + ".json")))
    lost = {v["id"] for v in media_contract.check(plan, timeline.beat_info_from_plan(plan))}
    out = []
    for b in plan["beats"]:
        if b["id"] in lost:
            p = b["scene"]["props"]
            out.append({"id": b["id"], "query": p.get("image_query", ""), "alt": p.get("alt", ""), "narration": b.get("narration", ""), "aspect": (plan.get("frame") or {}).get("aspect", "16:9")})
    return out


def _legacy_ok(r: Dict[str, Any]) -> bool:
    w, h = int(r.get("width") or 0), int(r.get("height") or 0)
    return str(r.get("license", "")).lower() in assets.ALLOWED_LICENSES and str(r.get("url") or "").startswith("https://") and w >= assets.MIN_WIDTH and h > 0 and w / h >= 1.3


def replay_scene(s: Dict[str, Any], http: Dict[str, Any], unrecorded: List[str]) -> Dict[str, Any]:
    raw: List[Dict[str, Any]] = []

    def fetch(url: str, headers: Any = None) -> Any:
        if url not in http:
            unrecorded.append(url)
            raise netsafe.FetchError("not recorded", status=404)
        d = http[url]
        if isinstance(d, dict) and "results" in d:
            raw.extend(d["results"])
        return d

    media_trace.begin()
    wiki = wiki_media.candidates(s["query"], s["alt"], s["narration"], aspect=s["aspect"], fetch=fetch)
    trace = media_trace.end(bool(wiki))
    ov: List[Dict[str, Any]] = []
    seen = set()
    for v in query_rewrite.variants(s["query"], s["alt"], s["narration"]):
        for c in stock.openverse_search(v, fetch, relaxed={"aspect": s["aspect"], "by_sa": False}):
            if c["id"] not in seen:
                seen.add(c["id"])
                ov.append(c)
    legacy = {r.get("id") for r in raw if _legacy_ok(r)}
    return {"id": s["id"], "query": s["query"], "wiki": [c["id"] for c in wiki], "openverse": [c["id"] for c in ov], "legacy": len(legacy), "wiki_trace": (trace.get("src") or {}).get("wiki", {}),
            "recovered": bool(wiki or ov), "recovered_by_wiki": bool(wiki)}


def run() -> Dict[str, Any]:
    http = load_http()
    unrecorded: List[str] = []
    out: Dict[str, Any] = {"unrecorded": unrecorded}
    for name in ("india_plan", "ww2_plan"):
        rows = [replay_scene(s, http, unrecorded) for s in lost_scenes(name)]
        out[name] = {"lost": len(rows), "recovered": sum(r["recovered"] for r in rows), "recovered_by_wiki": sum(r["recovered_by_wiki"] for r in rows),
                     "recovered_by_openverse_only": sum(1 for r in rows if r["recovered"] and not r["recovered_by_wiki"]), "legacy_upper_bound": sum(1 for r in rows if r["legacy"]), "rows": rows}
    return out


def main() -> None:
    res = run()
    if "--json" in sys.argv:
        print(json.dumps(res, indent=1))
        return
    for name in ("india_plan", "ww2_plan"):
        r = res[name]
        print(f"{name}: {r['lost']} lost picture scenes; recovered with a candidate for the reviewer: {r['recovered']} (Wikipedia/Commons {r['recovered_by_wiki']}, Openverse relaxed only {r['recovered_by_openverse_only']}); "
              f"old search upper bound {r['legacy_upper_bound']}")
        for row in r["rows"]:
            print(f"  {row['id']:9} {row['query'][:34]:34} wiki {len(row['wiki']):2}  openverse {len(row['openverse']):2}  old-bar {row['legacy']:2}  {row['wiki_trace'].get('out', '-')}")
    print("unrecorded requests:", len(res["unrecorded"]))


if __name__ == "__main__":
    main()
