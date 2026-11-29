#!/usr/bin/env python3
"""Size check of the long-video Lambda layer (R189): layer + function code must stay under 250 MB unzipped (the Lambda limit for a function and ALL its layers together).

  python3 scripts/lv_layer_size.py            # needs backend/layers/lv_deps/python (backend/layers/build_layer.sh lv_deps)
Prints the sizes, the static ffmpeg found in the layer, and exits 1 when over the limit or when ffmpeg is missing. The function code is the bundle that backend/lv_stack.py builds (common, lv, engine/llm.py, the handlers).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(os.path.dirname(HERE), "backend")
LIMIT = 250 * 1024 * 1024
MARGIN = 20 * 1024 * 1024   # keep this much free for the day a library grows


def size(path: str) -> int:
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            p = os.path.join(root, f)
            if not os.path.islink(p):
                total += os.path.getsize(p)
    return total


def main() -> int:
    layer = os.path.join(BACKEND, "layers", "lv_deps", "python")
    if not os.path.isdir(layer):
        print("layer not built: run backend/layers/build_layer.sh lv_deps")
        return 1
    sys.path.insert(0, BACKEND)
    import lv_stack
    code = lv_stack.bundle(os.path.join(os.environ.get("TMPDIR", "/tmp"), "lv_size_bundle"))
    lsz, csz = size(layer), size(code)
    ff = [os.path.join(r, f) for r, _, fs in os.walk(os.path.join(layer, "imageio_ffmpeg", "binaries")) for f in fs if f.startswith("ffmpeg")] if os.path.isdir(os.path.join(layer, "imageio_ffmpeg", "binaries")) else []
    mb = lambda n: f"{n / 1048576:.1f} MB"   # noqa: E731
    print(f"layer {mb(lsz)}  code {mb(csz)}  total {mb(lsz + csz)}  limit {mb(LIMIT)}  free {mb(LIMIT - lsz - csz)}")
    for p in ff:
        print(f"ffmpeg: {os.path.relpath(p, layer)} {mb(os.path.getsize(p))} executable={os.access(p, os.X_OK)}")
    ok = lsz + csz + MARGIN <= LIMIT and bool(ff) and all(os.access(p, os.X_OK) for p in ff)
    print("OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
