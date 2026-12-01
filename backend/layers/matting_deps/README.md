# matting_deps (R344)

The runtime of the person cut-out (`engine/matting.py`): `ai-edge-litert==2.4.1` (Apache-2.0), pruned to the CPU interpreter (19.4 MB unzipped on aarch64). Attach it, with `engine_deps`, ONLY to the render chunk
functions (`v2_render_chunk`, `v2_render_chunk_hd`). Build: `ARCH=arm64 backend/layers/build_layer.sh matting_deps` (and without ARCH for x86_64). The model (249 KB) and its licence are in `engine/assets/selfie/`.
Size arithmetic and the CDK change still to make: `docs/VIDEO_MATTING_R344.md`.
