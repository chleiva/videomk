#!/usr/bin/env python3
"""R528: measure the tempo and beat phase of every track of a music folder (catalog.json + <id>.mp3) offline and write the cache the dynamic motion style reads
(`lambdas/engine/assets/music_tempo.json`). No model, no AWS, no network: ffmpeg decodes, engine/tempo.py measures (numpy only). Deterministic: the same files give the same JSON.

    python scripts/music_tempo.py --dir <folder with catalog.json and the mp3 files> [--out lambdas/engine/assets/music_tempo.json] [--write-catalog]

`--write-catalog` also stores the result as `tempo` in each entry of the folder's catalog.json (so the next `music_library.py publish` carries it); off by default.
Tracks that already carry an R342 beat list are measured too (the cache is then only a cross-check: the beat list wins at run time).
"""
import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from engine import tempo  # noqa: E402


def sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:16]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out", default=tempo.CACHE_PATH)
    ap.add_argument("--write-catalog", action="store_true")
    a = ap.parse_args()
    cat_path = os.path.join(a.dir, "catalog.json")
    with open(cat_path, encoding="utf-8") as fh:
        cat = json.load(fh)
    old = {}
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as fh:
            old = json.load(fh).get("tracks") or {}
    out = dict(old)
    for t in cat.get("tracks") or []:
        tid = str(t.get("id") or "")
        path = os.path.join(a.dir, str(t.get("file") or tid + ".mp3"))
        if not tid or not os.path.exists(path):
            print("skip", tid, "(no file)")
            continue
        digest = sha(path)
        if old.get(tid, {}).get("sha") == digest and old[tid].get("v") == tempo.VERSION:
            continue
        r = tempo.estimate(tempo.decode(path), catalog_bpm=float(t["bpm"]) if t.get("bpm") else None)
        r.update({"catalog_bpm": t.get("bpm"), "sha": digest, "v": tempo.VERSION})
        out[tid] = r
        print("%-28s catalog %5s  bpm %8.3f  first %.4f  bar %d  %-15s conf %.2f" % (tid, t.get("bpm"), r["bpm"], r["first"], r["phase"], r["src"], r["conf"]))
        if a.write_catalog:
            t["tempo"] = {k: r[k] for k in ("bpm", "first", "phase", "src")}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump({"version": tempo.VERSION, "note": "engine/tempo.py measurements (scripts/music_tempo.py); bpm, first beat (s), bar phase, src, confidence", "tracks": dict(sorted(out.items()))},
                  fh, indent=1, sort_keys=True)
        fh.write("\n")
    if a.write_catalog:
        with open(cat_path, "w", encoding="utf-8") as fh:
            json.dump(cat, fh, indent=1, ensure_ascii=False)
    print("wrote", a.out, len(out), "tracks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
