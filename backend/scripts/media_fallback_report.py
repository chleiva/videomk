#!/usr/bin/env python3
"""The picture-fallback rate of a stage, from the `media_stats` the timeline step writes on every first render (R424 S0, docs/MEDIA_SOURCING_FALLBACK_R422.md).

  python scripts/media_fallback_report.py [--profile qa] [--region eu-west-1] [--stage qa] [--since 2026-12-03] [--json]

READ-ONLY. One scan of the stage's videos table with a projection of three fields (`media_stats`, `created_at`, `status`): never a prompt, title or narration, never a user id.
Prints, over the videos that carry the record: picture scenes planned / found / lost, the share lost, what the repair did (retyped to a map, merged with a neighbour, given a backdrop),
videos with at least one lost picture, the searches per source and how often the catalog came close (best score of its misses). Pure functions (`parse`, `analyse`) take plain dicts.
"""
import argparse
import json
import sys
from typing import Any, Dict, Iterable, List, Optional

FIELDS = ["media_stats", "created_at", "status"]


def parse(raw: Any) -> Optional[Dict[str, Any]]:
    try:
        v = json.loads(raw) if isinstance(raw, str) else raw
        return v if isinstance(v, dict) and "planned" in v else None
    except (TypeError, ValueError):
        return None


def analyse(rows: Iterable[Dict[str, Any]], since: str = "") -> Dict[str, Any]:
    recs: List[Dict[str, Any]] = []
    for r in rows:
        if since and str(r.get("created_at") or "") < since:
            continue
        s = parse(r.get("media_stats"))
        if s is not None:
            recs.append(s)
    tot = {k: sum(int(s.get(k) or 0) for s in recs) for k in ("planned", "found", "lost", "retyped", "merged", "backdropped", "text_backdrops")}
    att: Dict[str, int] = {}
    for s in recs:
        for k, v in (s.get("att") or {}).items():
            att[k] = att.get(k, 0) + int(v or 0)
    misses = sorted(b for s in recs for b in (s.get("catalog_best_of_misses") or []) if isinstance(b, (int, float)))
    return {"videos": len(recs), "videos_with_a_loss": sum(1 for s in recs if int(s.get("lost") or 0) > 0), **tot, "lost_share": (tot["lost"] / tot["planned"]) if tot["planned"] else 0.0,
            "searches_by_source": att, "catalog_misses": len(misses), "catalog_best_median": misses[len(misses) // 2] if misses else None}


def render(res: Dict[str, Any]) -> str:
    return "\n".join([
        f"PICTURE FALLBACK REPORT: {res['videos']} videos with media_stats, {res['videos_with_a_loss']} with at least one lost picture",
        f"picture scenes: planned {res['planned']}, found {res['found']}, lost {res['lost']} ({res['lost_share'] * 100:.1f} %)",
        f"repair: retyped to a map {res['retyped']}, merged with a neighbour {res['merged']}, given a backdrop {res['backdropped']}; text scenes with a backdrop {res['text_backdrops']}",
        f"searches by source: {json.dumps(res['searches_by_source'], sort_keys=True)}; catalog misses {res['catalog_misses']} (median best score {res['catalog_best_median']})"])


def load(profile: str, region: str, stage: str) -> List[Dict[str, Any]]:
    sys.path.insert(0, __file__.rsplit("/", 1)[0])
    import boto3
    import margin_report as M
    s = boto3.Session(profile_name=profile, region_name=region)
    names: List[str] = []
    kw: Dict[str, Any] = {}
    while True:
        r = s.client("dynamodb").list_tables(**kw)
        names += r["TableNames"]
        if "LastEvaluatedTableName" not in r:
            break
        kw = {"ExclusiveStartTableName": r["LastEvaluatedTableName"]}
    m = [n for n in names if n.startswith(f"videomk-{stage}-VideosTable")]
    if len(m) != 1:
        sys.exit(f"expected one videos table for stage {stage}, found {len(m)}")
    return [M._plain(r) for r in M._scan(s, m[0], FIELDS)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=None)
    ap.add_argument("--region", default="eu-west-1")
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--since", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    res = analyse(load(a.profile, a.region, a.stage), a.since)
    print(json.dumps(res, indent=1, sort_keys=True) if a.json else render(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
