#!/usr/bin/env python3
"""R427: replay the picture scenes that the R424 fixtures lose (the saved 'All about india' plan and the reconstructed 'Explain WW2' plan) through the new sourcing routes, OFFLINE, on the recorded answers of the
public Wikipedia, Wikimedia Commons, Openverse, NASA and Smithsonian APIs (tests/fixtures/sourcing_v2_r427/http.json.gz for S4 and S5, http_s6.json.gz for S6; recorded by sourcing_v2_record_r427.py and
sourcing_v2_record_s6.py; the Library of Congress answer in the recording is its 403 bot challenge). No network, no model: the reviewer (Haiku, USD) is NOT replayed.

What it counts, per lost picture scene:
  wiki     candidates the Wikipedia/Commons entity route would show the reviewer (the named thing resolved to an article, files with an allowed machine-readable licence, size and shape fit)
  archive  candidates the public-domain archives would show (S6: NASA, Library of Congress, Smithsonian, only for the subjects their routes accept; each record's licence checked)
  openverse candidates the relaxed Openverse search would show, over the query variants (CC0, PDM, CC BY)
  legacy   the same raw Openverse answers under the OLD client-side bar (width 1600, shape 1.3): an UPPER bound of what the old search could have shown (the old query also filtered on the server)
A scene is "recovered" when at least one route has a candidate for the reviewer. Whether the reviewer accepts it is the part that costs money and is not replayed here.

    python backend/scripts/sourcing_v2_replay_r427.py [--json]
"""
import gzip
import json
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(ROOT, "lambdas"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from engine import archive_media, assets, media_contract, media_trace, netsafe, query_rewrite, stock, timeline, wiki_media   # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures")
HTTP = os.path.join(FIX, "sourcing_v2_r427", "http.json.gz")
HTTP_S6 = os.path.join(FIX, "sourcing_v2_r427", "http_s6.json.gz")   # S6: NASA, Library of Congress (a recorded 403 bot challenge) and Smithsonian answers
SI_KEY = "DEMO_KEY"                                                    # the public demo key the answers were recorded with (production uses the owner's)


def load_http() -> Dict[str, Any]:
    """The S4 and S5 answers (Wikipedia, Commons, Openverse) and the S6 ones (archives) in one map; a value {"__error__": status} is a recorded refusal."""
    return {**json.load(gzip.open(HTTP, "rt")), **json.load(gzip.open(HTTP_S6, "rt"))}


def recorded_fetch(http: Dict[str, Any], unrecorded: Optional[List[str]] = None, raw: Optional[List[Any]] = None):
    """A fetch that answers from the recording: an unrecorded URL fails (and is listed), a recorded refusal raises like the server did.
    Any www.loc.gov URL answers with the recorded refusal (its bot challenge answered every request alike)."""
    def fetch(url: str, headers: Any = None) -> Any:
        if url not in http and url.startswith("https://www.loc.gov/"):
            raise netsafe.FetchError("recorded refusal", status=403)
        if url not in http:
            if unrecorded is not None:
                unrecorded.append(url)
            raise netsafe.FetchError("not recorded", status=404)
        d = http[url]
        if isinstance(d, dict) and "__error__" in d:
            raise netsafe.FetchError("recorded refusal", status=int(d["__error__"]))
        if raw is not None and isinstance(d, dict) and "results" in d and "response" not in d:
            raw.extend(d["results"])
        return d
    return fetch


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
    fetch = recorded_fetch(http, unrecorded, raw)
    media_trace.begin()
    wiki = wiki_media.candidates(s["query"], s["alt"], s["narration"], aspect=s["aspect"], fetch=fetch)
    arch = archive_media.candidates(s["query"], s["alt"], s["narration"], aspect=s["aspect"], smithsonian_key=SI_KEY, client=archive_media.Client(fetch, gap=0.0))
    trace = media_trace.end(bool(wiki or arch))
    ov: List[Dict[str, Any]] = []
    seen = set()
    for v in query_rewrite.variants(s["query"], s["alt"], s["narration"]):
        for c in stock.openverse_search(v, fetch, relaxed={"aspect": s["aspect"], "by_sa": False}):
            if c["id"] not in seen:
                seen.add(c["id"])
                ov.append(c)
    legacy = {r.get("id") for r in raw if _legacy_ok(r)}
    src = trace.get("src") or {}
    return {"id": s["id"], "query": s["query"], "wiki": [c["id"] for c in wiki], "archive": [(c["provider"], c["id"]) for c in arch], "openverse": [c["id"] for c in ov], "legacy": len(legacy),
            "wiki_trace": src.get("wiki", {}), "archive_trace": {k: src[k] for k in ("nasa", "loc", "smithsonian") if k in src}, "routes": archive_media.route(s["query"], s["alt"]),
            "recovered": bool(wiki or arch or ov), "recovered_by_wiki": bool(wiki), "recovered_by_archive": bool(arch and not wiki),
            "recovered_before_s6": bool(wiki or ov)}   # what S5 alone gave (Wikipedia/Commons, or Openverse relaxed)


def run() -> Dict[str, Any]:
    http = load_http()
    unrecorded: List[str] = []
    out: Dict[str, Any] = {"unrecorded": unrecorded}
    for name in ("india_plan", "ww2_plan"):
        rows = [replay_scene(s, http, unrecorded) for s in lost_scenes(name)]
        out[name] = {"lost": len(rows), "recovered": sum(r["recovered"] for r in rows), "recovered_by_wiki": sum(r["recovered_by_wiki"] for r in rows),
                     "recovered_before_s6": sum(r["recovered_before_s6"] for r in rows), "recovered_by_archive": sum(r["recovered_by_archive"] for r in rows),
                     "recovered_by_openverse_only": sum(1 for r in rows if r["recovered"] and not r["recovered_by_wiki"] and not r["recovered_by_archive"]),
                     "legacy_upper_bound": sum(1 for r in rows if r["legacy"]), "rows": rows}
    return out


def main() -> None:
    res = run()
    if "--json" in sys.argv:
        print(json.dumps(res, indent=1))
        return
    for name in ("india_plan", "ww2_plan"):
        r = res[name]
        print(f"{name}: {r['lost']} lost picture scenes; recovered with a candidate for the reviewer: {r['recovered']} (before S6 {r['recovered_before_s6']}; Wikipedia/Commons {r['recovered_by_wiki']}, "
              f"archives only {r['recovered_by_archive']}, Openverse relaxed only {r['recovered_by_openverse_only']}); old search upper bound {r['legacy_upper_bound']}")
        for row in r["rows"]:
            print(f"  {row['id']:9} {row['query'][:34]:34} wiki {len(row['wiki']):2}  archive {len(row['archive']):2} {','.join(row['routes']) or '-':12} openverse {len(row['openverse']):2}  old-bar {row['legacy']:2}  {row['wiki_trace'].get('out', '-')}")
    print("unrecorded requests:", len(res["unrecorded"]))


if __name__ == "__main__":
    main()
