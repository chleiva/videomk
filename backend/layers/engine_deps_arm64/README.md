# engine_deps_arm64 (R295)

The Graviton (arm64) copy of the `engine_deps` layer, used only by the render chunk functions (`v2_render_chunk`, `v2_render_chunk_hd`).
Same `requirements.txt` as `../engine_deps`, aarch64 manylinux wheels. Build it (the `python/` folder is not committed):

    ARCH=arm64 backend/layers/build_layer.sh engine_deps

Deploy with `-c renderArch=x86_64` to keep these two functions on x86 and the shared layer (this folder is then unused).
