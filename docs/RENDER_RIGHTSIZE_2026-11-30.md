# Render right-sizing (R295 quick win, 30 Nov 2026)

Branch `r295-render-rightsize`. Not deployed. QA account, eu-west-1. Backend only.

## 0. Answer in five lines

1. **Memory: not reduced anywhere.** The owner's rule is "reserved memory at least 2 times the highest ever seen". The 10 GB chunk function has seen 4,900 MB (limit for "leave at 10,240 MB" is 5 GB), so 4K stays at 10,240 MB. The HD function (4,096 MB) has already seen 2,740 MB, which is below the rule today; I did not touch it. Nothing in the evidence supports a cut. 3 GB for 4K is off the table.
2. **ARM (Graviton) for the two render chunk functions: built, measured, recommended.** Same memory, same time-out, same code, same ffmpeg (7.0.2 on both). Measured on the same chunks: **4K render cost 30 to 42 % lower, 1080p 38 % lower**, and the chunks are 13 to 28 % quicker, not slower.
3. **Cost of a 12-minute 4K cartoon: USD 6.50 to about USD 3.90 (range 3.8 to 4.6). A 3-minute 1080p video: USD 0.27 to USD 0.17.** The credits the customer pays do not change.
4. **Render minutes go down, not up:** the 12-minute 4K example from about 24 to about 18 minutes (range 18 to 21).
5. **One new resource** (the arm64 layer), no new function: main stack 484 to 485 of 500. The deploy must build the arm64 layer first (section 7). Going back is one deploy with `-c renderArch=x86_64`.

Spend of this job: USD 3.43 of the USD 5.00 cap, USD 1.57 left (USD 1 kept for the end-to-end video after the deploy). Section 9.

## 1. What the render path reserves today

From `backend/engine_v2.py`, `backend/backend_stack.py` and the live functions (Lambda configuration read on QA, all `x86_64`, Python 3.12, one shared layer `EngineDepsLayer`: numpy 1.26.4, Pillow 10.4.0, imageio-ffmpeg 0.6.0 which carries ffmpeg 7.0.2, resvg-py 0.5.0).

| Function | Serves | Memory | Time-out | `/tmp` | Architecture |
|---|---|---|---|---|---|
| `v2_render_chunk` | every chunk the timeline step marks `big` (the final render of a 4K video) | 10,240 MB | 600 s | 1,024 MB | x86 |
| `v2_render_chunk_hd` | every other chunk (720p, 1080p, previews and drafts of any size) and the per-segment watermark steps (`mark_ops`) | 4,096 MB (`hdRenderMemoryMb`, 0 = off) | 600 s | 1,024 MB | x86 |
| `v2_audio` | the mix | 10,240 MB | 300 s | 2,048 MB | x86 |
| `v2_finalize` | concatenation, closing card, upload | 10,240 MB | 900 s with recovery (600 without) | 8,192 MB | x86 |
| `v2_timeline`, `v2_edit_prep`, `v2_recover`, `v2_reenter`, `mark_failed`, `mark_rejected` | small steps | 3,008 MB (the floor `lambdaMemoryFloor`) | 10 to 60 s | 512 MB | x86 |
| `v2_plan`, `v2_beat` | models | 4,096 MB | 900 s, 300 s | 512 MB | x86 |

The resolution picks the function by `$.big` in a Choice state; a context value `renderConcurrency` (32) sets how many chunks run at once (the Step Functions inline Map allows 40). `-c lambdaMemoryCap` (10,240 on qa and prod) caps every function.

## 2. Why 10,240 MB

* `25aa4ada` (24 Nov): "Lambda memory is generous (floor 3008 MB, heavy steps 10240 MB)". At that date chunk, audio and finalize all went from 3,008 to 10,240 MB as one decision ("the AI is the cost, not the compute"), before 4K existed.
* `793d428f` (25 Nov): the self-test's 4K measurement "killed the 3 GB function": the first hard evidence that 4K needs more than 3 GB.
* `docs/FOUR_K.md`: for a 180-frame 4K piece, local estimate of **about 5.5 GB at worst** (3.2 to 3.7 GB of Python for card and diagram scenes, whose sprites are built at 8x, plus 1.4 to 1.6 GB of encoder). The deploy refuses `2160p` below 10,240 MB.
* So it was the **4K chunk** that needed it. Audio and finalize got 10,240 MB with the blanket decision of 24 Nov; finalize also needs the CPU for its ffmpeg pass and 8 GB of `/tmp`.
* `docs/COST_LEVERS_2026-11-28.md` already moved HD chunks to 4,096 MB (peak 1.4 GB then).
* No document or commit records a real out-of-memory failure in the render path. History says the same (next section).

## 3. History: every invocation in the log retention (QA, 22 to 30 Nov)

CloudWatch Logs Insights over the whole retention (14 days, logs start 22 Nov; 28 Nov for the HD function): REPORT lines, numbers only (no titles, prompts or file names were read or copied). Memory in MB as Lambda reports it.

| Function | Invocations | Max memory p50 / p90 / p99 / **max** | Seconds p50 / p90 / p99 / **max** | Out-of-memory, `Runtime.ExitError`, "signal: killed", "Task timed out", `Status: timeout` |
|---|---|---|---|---|
| `v2_render_chunk` (10,240) | 3,469 | 986 / 3,012 / 3,973 / **4,900** | 84 / 231 / 354 / **465** | **0** |
| `v2_render_chunk_hd` (4,096) | 3,983 | 804 / 1,994 / 2,335 / **2,740** | 18 / 120 / 200 / **381** | **0** |
| `v2_audio` (10,240) | 403 | 414 / 718 / 1,674 / **1,719** | 6 / 16 / 49 / 51 | **0** |
| `v2_finalize` (10,240) | 403 | 349 / 886 / 2,973 / **3,502** | 5 / 40 / 182 / 901 | 9 timeouts (the known 12-minute 4K finalize that could not finish, fixed by `docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md`) |

Reading it:

* The 10 GB chunk function has had **356 invocations above 3 GB, 195 above 3.5 GB, 30 above 4 GB, maximum 4,900 MB** (today, on videos other than the benchmark ones). 3 GB for 4K would kill about one chunk in ten. Under the owner's rule 2 x 4,900 MB = 9.8 GB: no smaller size passes. 6,144 MB is below the rule too.
* Time on the 10 GB function: **32 invocations above 360 s (60 % of the time-out) and 4 above 450 s, maximum 465 s of 600 s**. That is today, on x86, at the full size. A smaller memory size would make this worse. (ARM makes it better, section 5.)
* HD: maximum 2,740 MB on 4,096 MB is 67 %: it already does not meet "2 times". It never died. I changed nothing there.
* Audio: maximum 1.7 GB; 2 x gives 3.4 GB, so 4,096 MB would pass the rule. It is 400 invocations of 6 s median: the saving is cents. Left at 10,240 MB (its measured seconds are not worth a risk in the mix).
* Finalize: 3.5 GB maximum and a time problem, not a memory one. Left alone.

## 4. Benchmark: what was measured and on what

Method: temporary copies of `v2_render_chunk` (same code zip, role, environment, time-out, `/tmp`; names `vmk-bench-render-*`, tag `purpose=r295-bench`), one environment value changed: `VIDEOS_TABLE` points at a table that does not exist, so a replay cannot write the real video's cost row or progress (the replay's own results come back in the REPORT line). Each replay uses the **same chunk event** as the live run with a new output hash (so the answer is never a cached one); results are read from the REPORT line (billed duration, max memory used). Parallel replays on separate containers; Lambda noise between two runs of the same chunk is +-20 to 30 %, so each comparison uses many chunks and repeats.

Media (all generated by me, none from a customer or the owner): one throwaway QA user per run (deleted afterwards).

| Set | Video made | Chunks | What is in it |
|---|---|---|---|
| 4K cartoon | 1 min, 2160p, cartoon look with a cast (the costliest look per minute, section 2.2 of the 29 Nov doc: 6.1x 1080p) | 15 chunks of 98 to 157 frames; 8 replayed (lightest, median, heaviest) several times | cartoon vector scenes |
| 4K clips and collage | 1 min, 2160p, six 48 MP photos (8,000 x 6,000 JPEG), a 20 s 4K60 HEVC clip with sound, a 90 s 1080p clip with sound, three 12 s clips | 12 chunks, all replayed, plus 2 built by me spanning two scenes (a clip boundary, a clip into the collage) | 5 clip scenes, 1 photo collage |
| 4K diagrams and cards | 1 min, 2160p, a prompt asking for diagrams, flow chart, comparison cards, timeline | 13 chunks, 7 replayed (the 3 slowest included) | stat, bullets, steps, flowchart, diagram, timeline scenes |
| 1080p cartoon | 30 s, 1080p, cartoon | 7 chunks, all replayed | presenter scenes |

Limits of the heavy-input case, said plainly: the product caps what the render sees. An uploaded photo is at most 10 MB (a 48 MP JPEG of 3.5 MB went through) and is kept at most 4,096 px on the long side for a 4K video; a clip is normalised to a 1080p working copy of at most 20 s (the 4K60 HEVC and the 90 s clip arrived as that). The picture chunks are at most 180 frames. So the benchmark covers the **real worst inputs the render can be given**, but not a bigger source than the product lets through. I did not find a way to put more than two clip scenes in one 180-frame piece (scenes are 5 to 12 s); two was built by hand.

Raw rows (135 replays): `docs/RENDER_RIGHTSIZE_2026-11-30_benchmark.csv`.

### 4.1 Size sweep that was run (information only: nothing is shipped from it)

| Chunk | Reserved | Arch | n | Median s | Worst s | USD per chunk (list price) | Max memory MB |
|---|---|---|---|---|---|---|---|
| 1080p cartoon | 4,096 (today) | x86 | 9 | 100 | 116 | 0.0066 | 758 |
| 1080p cartoon | 3,008 | x86 | 7 | 101 | 117 | 0.0047 | 694 |
| 1080p cartoon | 2,048 | x86 | 7 | 104 | 119 | 0.0034 | 690 |
| 4K cartoon (two heaviest) | 10,240 (today) | x86 | 2 of 21 | 259 to 268 | 279 | 0.043 | 2,473 |
| 4K cartoon (same two) | 3,008 | x86 | 2 | 273 | 278 | 0.013 | 1,872 |

Time does not grow when memory falls from 10,240 to 3,008 MB (4K) or from 4,096 to 2,048 MB (1080p): a chunk uses about 1.4 busy cores. That is the saving a memory cut could give: about 70 % of the 4K render and 50 % of the HD render. **It is not shippable under the owner's rules** for three reasons the table cannot show: (a) the history has chunks at 4.0 to 4.9 GB (30 invocations) that a 3 GB function would kill; (b) the benchmark chunk that used 2.5 GB at 10 GB used 1.7 GB at 3 GB (Python holds on to memory it is allowed to), so "memory used" at a small size is not the need; (c) the safety net that would catch a miss was not built (section 6). I could not identify which scene made the 4.9 GB chunks (they were not mine and I did not read other people's videos): the benchmark's heaviest were 3.8 GB (diagram/card), 3.4 GB (collage), 3.1 GB (long clip).

## 5. ARM (Graviton), the change that ships

### 5.1 What it took (about one hour, small and safe)

* The layer: the four packages all have `manylinux2014_aarch64` wheels; imageio-ffmpeg 0.6.0 carries `ffmpeg-linux-aarch64-v7.0.2` (the x86 one is `x86_64-v7.0.2`: **same version, so `-filter_complex_script` and every filter behave the same**; both builds list every filter the engine uses and encode a mark-like overlay + geq + libx264 clip on Lambda: probe on both architectures). The arm64 copy is 108 MB unzipped (the x86 one 148 MB), 44 MB zipped.
* `backend/layers/build_layer.sh`: `ARCH=arm64 backend/layers/build_layer.sh engine_deps` builds `engine_deps_arm64/python` from the same `requirements.txt` (new `ARCH` variable; the default is unchanged).
* CDK: `make_fn(arm=True)`; `EngineV2(engine_layer_arm=...)`; the two chunk functions get `Architecture.ARM_64` and the arm64 layer. **No new function.** The architecture change of an existing function is an in-place update. Everything else (audio, finalize, plan, beat, timeline, media library, watermark API) stays on x86 with the shared layer, because they are not the cost and share the layer.
* Switch: `renderArch` in `stages.json` (`arm64` for qa and prod) or `-c renderArch=arm64|x86_64` on the command line (the command line wins). A bare synth (the guard tests) stays x86.
* Cost record: `render_gbs` and `c_render` keep meaning "USD at the x86 list price per GB-second". `costs.priced_gbs()` counts an arm64 second at 0.8 (`ARM_PRICE_RATIO`, list prices 0.0000133334 / 0.0000166667). Used by the chunk handler and the three per-segment watermark steps; finalize (x86) is unchanged. No other cost or price code assumed the size or the architecture.

### 5.2 Measured, same chunks, same memory (10,240 MB 4K, 4,096 MB 1080p)

| Set | Arch | n | Median s | Worst s | Mean s | USD per chunk | Max memory MB |
|---|---|---|---|---|---|---|---|
| 4K cartoon | x86 | 21 | 213 | 279 | 208 | 0.0347 | 2,473 |
| 4K cartoon | **arm64** | 20 | **154** | **265** | **157** | **0.0209** | 3,133 |
| 4K clips and collage | x86 | 17 | 80 | 96 | 75 | 0.0125 | 3,374 |
| 4K clips and collage | **arm64** | 17 | **49** | **87** | **54** | **0.0072** | 3,098 |
| 4K diagrams and cards | x86 | 13 | 131 | 234 | 148 | 0.0247 | 3,798 |
| 4K diagrams and cards | **arm64** | 13 | **77** | 249 | **129** | **0.0173** | 3,133 |
| 1080p cartoon | x86 | 9 | 100 | 116 | 99 | 0.0066 | 758 |
| 1080p cartoon | **arm64** | 9 | **72** | **101** | **76** | **0.0041** | 711 |

arm64 over x86: mean time 0.75 (cartoon), 0.72 (clips), 0.87 (diagrams), 0.77 (1080p); **cost 0.60, 0.58, 0.70, 0.62**. The slowest chunks are about the same on both (265 against 279 s; 249 against 234 s on one bullets scene, which on repeat was 204 to 235 against 209 to 230: noise). The memory used on arm64 is no higher.

The rule from the brief, with ARM at the same memory: (a) worst chunk 279 s = 46 % of the time-out (today's live worst, 465 s, is 78 % on x86: ARM can only help); (b) memory at most 3.8 GB of 10 GB = 37 %, 758 MB of 4,096 = 19 %; (c) render time of the 12-minute 4K example **falls** by 13 to 28 %.

### 5.3 The output is not byte-identical, and it is the same picture

Same chunk, x86 against arm64 (distinct output files, checked that neither was a cached answer): 11 chunks over all four sets, every frame count equal, every file different (x264 uses different assembly on ARM), **PSNR 46.8 to 51.0 dB on average, 43.7 dB the worst frame**; files 0.1 to 0.8 % larger. Above 45 dB is not visible. The x86 function itself is bit-identical to the live QA render of the same chunk (checked on two chunks), so x86 stays reproducible. A video that is resumed after a failure can hold segments of both kinds: a concatenation of x86 and arm64 segments with stream copy decodes and has the right frame count (4 segments, tested).

### 5.4 Savings

| Example | Today (x86, list price) | arm64 | Saving | Render minutes |
|---|---|---|---|---|
| 12 min, 4K, cartoon (170 chunks of 230 s: USD 6.50, 24 min) | 6.50 | **about 3.90** (cartoon 0.60; 3.77 with clips; 4.55 with diagram-heavy scenes) | **USD 2.60 (40 %)**, range USD 1.95 to 2.73 | about 24 to **about 18** (range 18 to 21) |
| 3 min, 1080p (42 chunks, 2 waves, USD 0.089 a minute) | 0.27 | **about 0.17** | **USD 0.10 (38 %)** | about 3.3 to 2.4 for the render phase |

The ratios come from the replays above (21 + 20 cartoon chunks, 17 + 17, 13 + 13, 9 + 9). The 12-minute video was not re-rendered: the saving is the measured per-chunk ratio applied to its measured cost. The mix of scenes in a long video decides where in the 0.58 to 0.70 range it lands.

## 6. Safety net (required before a memory cut) — not built, because there is no cut

The owner asked for a fallback before any cut ships. Nothing is cut, so none was built and none was proven with a forced tiny size. What would be needed when a memory cut is considered: a `Catch` on the HD task for `Runtime.OutOfMemory`, `Runtime.ExitError`, `Sandbox.Timedout` and `States.Timeout` that sets a field and sends the same event to the 10,240 MB `v2_render_chunk` (a Pass state and a Catch: states only, **no new resource**), the field counted on the video row. It would need to be tested with a fake chunk that fails with the out-of-memory error. I would not build it for ARM: the existing `States.TaskFailed` retry (2 attempts) stays, and returning to x86 is `-c renderArch=x86_64`.

## 7. What to do to deploy

1. `ARCH=arm64 backend/layers/build_layer.sh engine_deps` (builds `backend/layers/engine_deps_arm64/python`, about 1 minute; the x86 layer is built as before).
2. `cdk diff` should show: one new `AWS::Lambda::LayerVersion`; `v2_render_chunk` and `v2_render_chunk_hd` with `Architectures: arm64` and the new layer; no other function changed. Main stack resources: **484 to 485** of 500 (the guard configuration of `tests/test_plans_cdk.py`, which does not set `renderArch`, stays at 495; the same configuration with `renderArch=arm64` synthesises 496, one more, which is the layer).
3. After deploy: one video at 4K and one at 1080p. In the REPORT lines `Architecture` is not printed; check `cached: False` chunk seconds and `c_render` (arm64 seconds are counted at 0.8: a 4K 1-minute cartoon should show about USD 0.30, it was USD 0.48 on x86).
4. Rollback: deploy with `-c renderArch=x86_64`.

## 8. Not verified

* The 12-minute 4K video was not re-rendered on arm64: the saving is per-chunk ratios times its measured cost. Lambda noise between runs of one chunk is +-20 to 30 %; the sets above average 13 to 21 replays each.
* The per-segment watermark steps (probe, plan, mark) on arm64: the same code and the same ffmpeg 7.0.2, and a mark-like overlay + geq + libx264 encode ran on arm64 Lambda, but a real long watermarked video has not been made on arm64.
* An edit of a video, the first-video gate, the 4K drafts and previews on arm64 were not exercised (the same function and code).
* The memory of a 4.9 GB chunk: I did not find the scene that makes it; the largest benchmark chunk was 3.8 GB. The rule keeps 4K at 10,240 MB anyway.
* ETA: `common/eta.py` still has the x86 chunk seconds (cartoon 219 s, other 104 to 69 s). On arm64 they are about 25 % shorter, so the estimate is too long by that much in the render phase: the safe side. It is refitted by `scripts/eta_calibration.py` from the first real runs; I did not change constants without runs on the deployed function. `docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md` section 6.3 therefore still shows the x86 minutes.
* The USD 6.50 and 0.089 per minute figures are the 29 Nov measurements on x86 (not re-measured here). Customer prices (credits) are unchanged.
* The prod stage (same QA account, its own stack) gets the same switch in `stages.json`; it was not synthesised against real prod context here (a pre-existing failure of `tests/test_video_recovery.py::test_prod_keeps_it_off_until_the_owner_says`, which fails on `origin/main` too, hides that case).

## 9. Spend

| Item | USD |
|---|---|
| 4 benchmark videos (`cost_usd` + `c_render`: 0.565 + 0.225 + 0.346 + 0.089) | 1.226 |
| 135 bench replays (GB-seconds x list price, x86 0.0000166667, arm64 0.0000133334) | 2.207 |
| Total | **3.43** |
| Cap 5.00; kept for the end-to-end check after the deploy | 1.00 |

One generation at a time, no retries of a paid call; one failed attempt (photos refused for size) cost nothing. No QA knob changed, no live function touched, nothing deployed.

## 10. Tests

`backend/tests/test_r295_render_arm.py` (9: architecture and layer of each function, only the two render functions move, one resource added, memory and time-out pinned for chunk, HD, audio and finalize with and without arm64, the HD memory override, a bad value refused, `stages.json`, the layer script, the 0.8 price factor, the handlers use it). Run with `scripts/record_test_run.py --by r295-agent`: `r295-arm-cdk-and-cost` (48 passed: the new file, `test_hd_render_cdk`, `test_cost_levers`, `test_long_render_finalize`), `r295-resource-guards` (76 passed, 1 failed: `test_prod_keeps_it_off_until_the_owner_says`, which also fails on `origin/main` before my change), `r295-video-recovery-without-known-prod-failure` (52 passed); the benchmark is recorded as a manual run with `docs/RENDER_RIGHTSIZE_2026-11-30_benchmark.csv`.
