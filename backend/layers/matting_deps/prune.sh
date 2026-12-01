#!/usr/bin/env bash
# Called by build_layer.sh with the layer's python/ folder. Keeps ONLY what the CPU interpreter imports (measured R344: 5 modules, 2 shared libraries); drops the GPU/NPU delegates, converter, vendors,
# AOT tools and calibration wrappers. ai-edge-litert 2.4.1 unzipped 43 MB -> 19.4 MB (aarch64). The accelerator libraries are only dlopen'ed when asked for, so their absence means CPU (XNNPACK).
set -euo pipefail
pkg="$1/ai_edge_litert"
find "$pkg" -mindepth 1 -maxdepth 1 \
  ! -name __init__.py ! -name interpreter.py ! -name 'metrics_*.py' ! -name '_pywrap_litert_interpreter_wrapper*.so' ! -name libLiteRt.so ! -name libpywrap_litert_common.so \
  -exec rm -rf {} +
rm -rf "$1/bin"
