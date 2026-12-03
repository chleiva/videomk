#!/usr/bin/env python3
"""R385: the drawing MISS LOG report. READ-ONLY (Query on the usage table, nothing written), free (no model, no network beyond DynamoDB).

  python scripts/drawing_misses_report.py [--profile qa] [--stage qa] [--region eu-west-1] [--days 30] [--top 25] [--min-count 2] [--lang en] [--source board|card|ondemand] [--json]
  python scripts/drawing_misses_report.py --from-file rows.json        # offline: rows as the table keeps them (a list of items), for a check or a fixture

Reads the rows common/drawing_misses.py writes (partition `drawmiss:<UTC day>`, one row per video, 90-day ttl, counts only). Prints, per language, the most missed words with
how many videos missed them, how many cards became type-only, and for each word whether the library already has it under another name:

  SYNONYM   the word is a title or synonym of a drawing (`library.by_name`), or one of its stemmed words is a word that drawing is known by: a FALSE miss (a plural, a phrasing, the
            accept rule), to be fixed by a synonym or by the matcher, not by a new drawing. The candidate ids follow.
  GAP       nothing in library_index.json is close: a real gap, a candidate for a new drawing.

The check is lexical and offline (the index ships with the code: assets/whiteboard/library_index.json); it does not embed anything. Words seen fewer than --min-count times are hidden
(default 2: a rare wording never shows). Test accounts are never in the log.
"""
import argparse
import collections
import datetime
import json
import os
import sys
from typing import Any, Dict, Iterable, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

PARTITION = "drawmiss:"
SOURCES = ("board", "card", "ondemand", "pick")


def library_hits(term: str) -> List[str]:
    """Ids of drawings the library already has for this word or phrase, by name or synonym, or by a shared (stemmed) word. Offline, lexical."""
    from engine.whiteboard import library, retrieval

    found: List[str] = []
    term = term.split("~")[0].strip()      # R417 'pick' terms are "<label> ~ <object>": the gap is the label
    oid = library.by_name(term)
    if oid:
        found.append(oid)
    toks = [t for t in retrieval.tokens(term) if len(t) > 2]
    for t in toks:
        oid = library.by_name(t)
        if oid and oid not in found:
            found.append(oid)
    if toks and not found:
        want = set(toks)
        for it in library.index().get("items", []):
            ks = set(library.keywords(it["id"]))
            if want <= ks:      # every word of the phrase is a word this drawing is known by
                found.append(it["id"])
    return found[:5]


def parse_row(item: Dict[str, Any]) -> Dict[str, Any]:
    terms = []
    for s in item.get("t") or []:
        parts = str(s).split("|", 2)
        if len(parts) == 3 and parts[0] in SOURCES:
            terms.append(tuple(parts))
    return {"terms": terms, "cards": int(item.get("cards", 0)), "type_only": int(item.get("cards_type_only", 0)), "scenes_type": int(item.get("scenes_type", 0))}


def build(rows: Iterable[Dict[str, Any]], *, top: int = 25, min_count: int = 2, lang: str = "", source: str = "", hits=library_hits) -> Dict[str, Any]:
    """The report as data. `rows` are table items. Counts are videos (a row is one video, a term is counted once per video)."""
    videos = cards = type_only = scenes_type = 0
    by_lang: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for item in rows:
        r = parse_row(item)
        videos += 1
        cards += r["cards"]
        type_only += r["type_only"]
        scenes_type += r["scenes_type"]
        for s, lg, term in r["terms"]:
            if (lang and lg != lang) or (source and s != source):
                continue
            by_lang[lg][(term, s)] += 1
    out_langs: Dict[str, List[Dict[str, Any]]] = {}
    hidden = 0
    for lg in sorted(by_lang):
        merged: Dict[str, Dict[str, Any]] = {}
        for (term, s), n in by_lang[lg].items():
            m = merged.setdefault(term, {"term": term, "count": 0, "sources": {}})
            m["count"] += n
            m["sources"][s] = m["sources"].get(s, 0) + n
        ranked = sorted(merged.values(), key=lambda m: (-m["count"], m["term"]))
        shown = [m for m in ranked if m["count"] >= min_count]
        hidden += len(ranked) - len(shown)
        for m in shown[:top]:
            ids = hits(m["term"]) if lg in ("en", "es", "und") else []      # the index holds English and Spanish names only
            m["library"] = "SYNONYM" if ids else ("GAP" if lg in ("en", "es", "und") else "n/a")
            m["ids"] = ids
        out_langs[lg] = shown[:top]
    return {"videos": videos, "cards": cards, "cards_type_only": type_only, "card_scenes_type": scenes_type, "hidden_below_min_count": hidden, "languages": out_langs}


def render(rep: Dict[str, Any]) -> str:
    L = [f"drawing misses: {rep['videos']} videos with a miss row; cards {rep['cards']}, type-only {rep['cards_type_only']}"
         + (f" ({100 * rep['cards_type_only'] / rep['cards']:.0f}%)" if rep["cards"] else "") + f"; card scenes that became type scenes {rep['card_scenes_type']}"]
    for lg, rows in rep["languages"].items():
        L.append(f"\n[{lg}]  word  (videos; sources)  library")
        for i, m in enumerate(rows, 1):
            src = ",".join(f"{k}:{v}" for k, v in sorted(m["sources"].items()))
            L.append(f"  {i:2d}. {m['term']:<40s} {m['count']:4d}  ({src})  {m['library']}" + (f" -> {', '.join(m['ids'])}" if m["ids"] else ""))
    if rep["hidden_below_min_count"]:
        L.append(f"\n({rep['hidden_below_min_count']} words seen fewer than the minimum count are hidden)")
    return "\n".join(L)


def load_rows(profile: str, stage: str, region: str, days: int, table: str = "") -> List[Dict[str, Any]]:
    import boto3
    from boto3.dynamodb.conditions import Key

    s = boto3.Session(profile_name=profile, region_name=region)
    if not table:
        names = [t for t in s.client("dynamodb").list_tables()["TableNames"] if t.startswith(f"videomk-{stage}-UsageTable")]
        if not names:
            raise SystemExit(f"no usage table found for stage {stage}")
        table = names[0]
    tbl = s.resource("dynamodb").Table(table)
    rows: List[Dict[str, Any]] = []
    today = datetime.datetime.now(datetime.timezone.utc).date()
    for d in range(min(max(days, 1), 90)):
        day = (today - datetime.timedelta(days=d)).isoformat()
        kw: Dict[str, Any] = {"KeyConditionExpression": Key("user_id").eq(PARTITION + day), "ProjectionExpression": "t, cards, cards_type_only, scenes_type"}
        while True:
            res = tbl.query(**kw)
            rows += res.get("Items", [])
            if "LastEvaluatedKey" not in res:
                break
            kw["ExclusiveStartKey"] = res["LastEvaluatedKey"]
    return rows


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profile", default="qa")
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--region", default="eu-west-1")
    ap.add_argument("--table", default="")
    ap.add_argument("--days", type=int, default=30, help="at most 90 (the retention)")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--min-count", type=int, default=2)
    ap.add_argument("--lang", default="")
    ap.add_argument("--source", default="", choices=("",) + SOURCES)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--from-file", default="")
    a = ap.parse_args(argv)
    if a.from_file:
        with open(a.from_file, encoding="utf-8") as f:
            rows = json.load(f)
    else:
        rows = load_rows(a.profile, a.stage, a.region, a.days, a.table)
    rep = build(rows, top=a.top, min_count=a.min_count, lang=a.lang, source=a.source)
    print(json.dumps(rep, indent=2, ensure_ascii=False) if a.json else render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
