#!/usr/bin/env python3
"""R379: give existing finished videos a poster that is a frame of the FINISHED video (engine/poster_frame.py), instead of the old cover made from the source recording.

  python backend/scripts/poster_backfill.py --stage qa               # DRY RUN (default): lists what would change, reads nothing from S3 media, writes nothing
  python backend/scripts/poster_backfill.py --stage qa --apply       # writes (prod asks you to type prod)
  options: --limit N  --video <id>  --redo (also videos already done)

No re-render, no model call, no charge: ffmpeg reads the stored final MP4 through a short-lived signed link, takes one frame at the moment poster_frame chooses (about a fifth in,
2.5..4 s, blank frames skipped), and the row's cover_uri / cover_og_uri point at the new files (videos/<user>/<video>/r<rev>_poster.jpg and _poster_og.jpg). A row is marked
poster_src = "final" so a run can be repeated; a failed video is counted and skipped (its old cover stays). The app falls back to the GIF when a row has no cover_uri.
"""
import argparse
import json
import os
import sys
from typing import Any, Dict, Iterator, Optional

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambdas"))

from engine import poster_frame  # noqa: E402


def split_uri(uri: str):
    b, _, k = uri[5:].partition("/")
    return b, k


def needs_poster(item: Dict[str, Any], redo: bool = False) -> bool:
    ok = str(item.get("status") or "").upper() == "COMPLETE" and isinstance(item.get("video_uri"), str) and item["video_uri"].startswith("s3://")
    return ok and (redo or item.get("poster_src") != "final")


def process(item: Dict[str, Any], s3: Any, table: Any, apply: bool, ffmpeg: str) -> str:
    """-> "would" | "done" | "no_frame" | "unsafe"."""
    bucket, vkey = split_uri(item["video_uri"])
    base = f"videos/{item['user_id']}/{item['video_id']}/"
    if not vkey.startswith(base) or ".." in vkey:
        return "unsafe"
    if not apply:
        return "would"
    url = s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": vkey}, ExpiresIn=600)
    got = poster_frame.from_video(ffmpeg, url, float(item.get("duration_s") or 0))
    if got is None:
        return "no_frame"
    frame, t = got
    aspect = str(item.get("aspect") or "16:9")
    out = poster_frame.build(frame, str(item.get("title") or ""), aspect=aspect)
    rev = int(item.get("final_rev") or 1)
    own_k, og_k = f"{base}r{rev}_poster.jpg", f"{base}r{rev}_poster_og.jpg"
    s3.put_object(Bucket=bucket, Key=own_k, Body=out["own"], ContentType="image/jpeg")
    s3.put_object(Bucket=bucket, Key=og_k, Body=out["og"], ContentType="image/jpeg")
    table.update_item(Key={"video_id": item["video_id"]}, UpdateExpression="SET cover_uri = :a, cover_og_uri = :b, poster_src = :s, poster_t = :t",
                      ConditionExpression="user_id = :u",
                      ExpressionAttributeValues={":a": f"s3://{bucket}/{own_k}", ":b": f"s3://{bucket}/{og_k}", ":s": "final", ":t": str(t), ":u": item["user_id"]})
    return "done"


def scan_items(table: Any) -> Iterator[Dict[str, Any]]:
    kw: Dict[str, Any] = {}
    while True:
        res = table.scan(**kw)
        yield from res.get("Items", [])
        if not res.get("LastEvaluatedKey"):
            return
        kw["ExclusiveStartKey"] = res["LastEvaluatedKey"]


def run(items: Iterator[Dict[str, Any]], s3: Any, table: Any, *, apply: bool, ffmpeg: str = "ffmpeg", limit: Optional[int] = None, redo: bool = False, log=print) -> Dict[str, int]:
    counts: Dict[str, int] = {"seen": 0, "skipped": 0, "failed": 0}
    handled = 0
    for it in items:
        counts["seen"] += 1
        if not it or not needs_poster(it, redo):
            counts["skipped"] += 1
            continue
        if limit is not None and handled >= limit:
            break
        handled += 1
        try:
            r = process(it, s3, table, apply, ffmpeg)
        except Exception as e:   # noqa: BLE001 - one bad video never stops the run
            r = "failed"
            log(f"FAILED {it.get('video_id')}: {type(e).__name__}: {e}")
        counts[r] = counts.get(r, 0) + 1
        if r in ("would", "done"):
            log(f"{r} {it.get('video_id')} {str(it.get('title') or '')[:50]!r}")
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", choices=["qa", "prod"], required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--video")
    ap.add_argument("--redo", action="store_true")
    a = ap.parse_args(argv)
    if a.apply and a.stage == "prod" and input("type prod to write posters on PROD: ").strip() != "prod":
        return 1
    import boto3
    cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "stages.json")))[a.stage]
    session = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
    name = next(t for t in session.client("dynamodb").list_tables()["TableNames"] if t.startswith(f"videomk-{a.stage}-VideosTable"))
    table = session.resource("dynamodb").Table(name)
    items = iter([table.get_item(Key={"video_id": a.video}).get("Item") or {}]) if a.video else scan_items(table)
    ff = os.environ.get("FFMPEG_BIN", "ffmpeg")
    c = run(items, session.client("s3"), table, apply=a.apply, ffmpeg=ff, limit=a.limit, redo=a.redo)
    print(("APPLIED " if a.apply else "DRY RUN ") + json.dumps(c))
    return 0


if __name__ == "__main__":
    sys.exit(main())
