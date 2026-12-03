#!/usr/bin/env python3
"""R425 (maps v2): the small extra Natural Earth layers (public domain) for rivers and lakes, built next to the files `build_geo.py` writes. Dev-time only: needs numpy.

  python scripts/build_geo_extra.py <dir with the Natural Earth .geojson files> [--out lambdas/engine/assets/geo]

Inputs (https://github.com/nvkelso/natural-earth-vector/tree/master/geojson): ne_50m_rivers_lake_centerlines, ne_50m_lakes, ne_110m_rivers_lake_centerlines, ne_110m_lakes.
Output, the same `.npz` format as `build_geo.py` (see its docstring; the loader is `scenes/elements/_geo.py`): `rivers_50.npz`, `rivers_110.npz` (open polylines: one "ring" is a
line, `hole` is 0, the feature meta is [name, scalerank]) and `lakes_50.npz`, `lakes_110.npz` (polygons, meta [name]). Together about 0.4 MB.
The coastline layer needs no file: it is the outline of the land polygons already bundled (`land_50`, `land_110`).
"""
import argparse
import json
import os
import sys
from typing import Any, Dict, List

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_geo as B  # noqa: E402


def lines(geom: Dict[str, Any]) -> List[Any]:
    if geom["type"] == "LineString":
        return [geom["coordinates"]]
    if geom["type"] == "MultiLineString":
        return geom["coordinates"]
    return []


def build_lines(features: List[Dict[str, Any]], metas: List[Any], tol: float, min_len: float, path: str) -> int:
    xy: List[np.ndarray] = []
    off = [0]
    feat: List[int] = []
    for fi, f in enumerate(features):
        for ln in lines(f["geometry"]):
            r = np.asarray(ln, np.float64)[:, :2]
            if len(r) < 2:
                continue
            r = B.rdp(r, tol)
            if float(np.hypot(r[-1, 0] - r[0, 0], r[-1, 1] - r[0, 1])) < min_len and len(r) < 4:
                continue
            q = np.rint(r * B.SCALE).astype(np.int64)
            d = np.vstack([q[:1], np.diff(q, axis=0)])
            xy.append(d.astype(np.int32))
            off.append(off[-1] + len(q))
            feat.append(fi)
    meta = json.dumps(metas, ensure_ascii=False, separators=(",", ":")).encode()
    np.savez_compressed(path, xy=np.vstack(xy), off=np.array(off, np.int32), feat=np.array(feat, np.int32), hole=np.zeros(len(feat), np.uint8), meta=np.frombuffer(meta, np.uint8))
    return os.path.getsize(path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "lambdas", "engine", "assets", "geo"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    total = 0
    for res, tol, min_len, lake_area in (("110m", 0.0, 0.0, 0.0), ("50m", 0.02, 0.15, 0.015)):
        feats = B.load(a.src, f"ne_{res}_rivers_lake_centerlines")
        feats = [f for f in feats if f["geometry"] and (f["properties"].get("featurecla") or "").lower().startswith("river")]
        metas = [[(f["properties"].get("name") or "")[:40], int(f["properties"].get("scalerank") or 9)] for f in feats]
        size = build_lines(feats, metas, tol, min_len, os.path.join(a.out, f"rivers_{res[:-1]}.npz"))
        print(f"rivers_{res}: {len(feats)} rivers, {size / 1024:.0f} KB")
        total += size
        lakes = [f for f in B.load(a.src, f"ne_{res}_lakes") if f["geometry"]]
        lmeta = [[(f["properties"].get("name") or "")[:40]] for f in lakes]
        size = B.build_layer(lakes, lmeta, 0.01 if res == "50m" else 0.0, lake_area, os.path.join(a.out, f"lakes_{res[:-1]}.npz"))
        print(f"lakes_{res}: {len(lakes)} lakes, {size / 1024:.0f} KB")
        total += size
    print(f"total {total / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
