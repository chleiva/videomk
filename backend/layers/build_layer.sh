#!/usr/bin/env bash
# Build a Lambda layer for linux/x86_64 (or linux/aarch64 with ARCH=arm64) + Python 3.12 from <layer>/requirements.txt.
# No Docker needed: pip is told to fetch manylinux wheels, so it works from macOS/Linux/CI alike.
#
#   ARCH=arm64 backend/layers/build_layer.sh engine_deps   builds the Graviton copy into engine_deps_arm64/ (R295: the render functions run on arm64; same requirements.txt, aarch64 wheels, same ffmpeg 7.0.2)
#   backend/layers/build_layer.sh [engine_deps|apple_deps|lv_deps ...]    (default: engine_deps; apple_deps is only needed with `cdk deploy -c appleRevoke=1`; lv_deps with `-c longVideo=1`, then scripts/lv_layer_size.py)
set -euo pipefail
cd "$(dirname "$0")"

layers=("$@")
if [ ${#layers[@]} -eq 0 ]; then layers=(engine_deps); fi

ARCH="${ARCH:-x86_64}"
case "$ARCH" in
  x86_64) PLATFORMS=(--platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 --platform manylinux_2_27_x86_64); SUFFIX="" ;;
  arm64|aarch64) PLATFORMS=(--platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 --platform manylinux_2_27_aarch64); SUFFIX="_arm64" ;;
  *) echo "ARCH must be x86_64 or arm64"; exit 1 ;;
esac

for src in "${layers[@]}"; do
  [ -f "$src/requirements.txt" ] || { echo "skip $src (no requirements.txt)"; continue; }
  layer="$src$SUFFIX"   # the arm64 copy lives next to the x86 one: <layer>_arm64/python
  echo "==> building $layer ($ARCH)"
  rm -rf "$layer/python"
  mkdir -p "$layer/python"
  python3 -m pip install \
    --quiet --upgrade \
    "${PLATFORMS[@]}" \
    --implementation cp --python-version 3.12 \
    --only-binary=:all: \
    --target "$layer/python" \
    -r "$src/requirements.txt"
  # Packages whose own dependencies the layer does not need (`<layer>/requirements-nodeps.txt`, installed with --no-deps): onnxruntime lists sympy, protobuf, flatbuffers, coloredlogs and packaging, which its
  # InferenceSession never imports (measured R337c: 68 MB with them, 47 MB without); numpy is in requirements.txt.
  if [ -f "$src/requirements-nodeps.txt" ]; then
    python3 -m pip install \
      --quiet --upgrade --no-deps \
      "${PLATFORMS[@]}" \
      --implementation cp --python-version 3.12 \
      --only-binary=:all: \
      --target "$layer/python" \
      -r "$src/requirements-nodeps.txt"
  fi
  # A layer that keeps only part of what it installs says so in `<layer>/prune.sh` (called with the python/ folder; matting_deps keeps the 5 modules and 2 libraries the LiteRT CPU interpreter loads).
  if [ -f "$src/prune.sh" ]; then bash "$src/prune.sh" "$layer/python"; fi
  # Trim what Lambda never needs (the unzipped limit for function + layers is 250 MB).
  find "$layer/python" -type d \( -name __pycache__ -o -name tests -o -name test \) -prune -exec rm -rf {} + 2>/dev/null || true
  find "$layer/python" -name '*.pyi' -delete
  du -sh "$layer/python" | sed "s|^|    size: |"
  # R360: the Graviton render functions' own layer is engine_deps_arm64 (attached to v2_render_chunk and v2_render_chunk_hd ONLY), and the main stack is at the 500-resource limit, so a layer that names a target in
  # `<layer>/merge_into_arm64` (matting_deps: engine_deps) is copied INTO that target's arm64 folder instead of being a resource of its own. Build the target first: `ARCH=arm64 build_layer.sh engine_deps matting_deps`.
  # The x86_64 copy stays a separate layer (renderArch=x86_64 only: engine_deps is shared by every x86 function, the matting runtime must not be).
  if [ -n "$SUFFIX" ] && [ -f "$src/merge_into_arm64" ]; then
    target="$(tr -d '[:space:]' < "$src/merge_into_arm64")$SUFFIX"
    [ -d "$target/python" ] || { echo "build $target first (it is the layer $src merges into)"; exit 1; }
    cp -R "$layer/python/." "$target/python/"
    du -sh "$target/python" | sed "s|^|    merged into $target: |"
  fi
done
