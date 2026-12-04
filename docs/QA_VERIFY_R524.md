# R524 verification: the person cut-out v2 gate (R517) live on QA, and the six-source diagram (R514)

Date 4 Dec 2026. Tracker row R524. (The test-evidence records of this run carry labels ending in `r523` and `by` qa-verify-r523: R523 was taken by another session while this one worked.) QA stage only (account 552357225438, eu-west-1). Production not touched (no deploy, no knob, no read beyond what QA shares).
Owner approval: live QA check of cut-out v2 with a hard cap of USD 1.00 (relayed by the lead). Three videos, made one after the other, no retry, no extra video. No mobile build.

**Verdicts.** A (rotated phone clip, v2): **PASS on the look** (pale block, plant and room strip gone, back of the head whole), but the render time is a **new risk**
(section 2). B (cropped Davos clip): **FAIL against the expectation**: the safety net did NOT hand the chunks back to v1; the picture itself looks clean (no blue blobs).
C (six-source diagram, 4:5): **NOT EXERCISED**: the planner made no diagram, so R514 stays unproven live; it also changed "six" companies to "eight" (new defect).
Spend USD 0.2481 of the 1.00 cap.

## 1. What QA runs, and the knob window

| | |
|---|---|
| Deployed | origin/main `7a771762` (no change under `backend/lambdas` from `d9454448`, which holds the R517 commits `93621b34`, `1fb53d38`, `423b249a`). Stack `videomk-qa` UPDATE_COMPLETE 2026-12-04 14:53:08 UTC |
| How | from this agent's own worktree (the shared `/tmp/vmk-merge` layers were gone): `build_layer.sh engine_deps vidup_deps tracer_deps apple_deps lv_deps` and `ARCH=arm64 build_layer.sh engine_deps matting_deps`, then `cdk diff` / `cdk deploy videomk-qa` with the QA flags of `/tmp/deploy_stack.sh qa` (output dir in the scratchpad). `pgrep` showed only an iOS simulator test run (another session, `test-without-building`); disk 13 GB free |
| `cdk diff` | 39 functions code + `EngineDepsLayer` content (x86, requires replacement = a new layer version). The rebuilt x86 layer was compared with the live `EngineDepsLayerA230D6EE:3`: only `bin/f2py` (shebang path), numpy's `RECORD`, a `.pyi` and a `__pycache__` differ. The arm64 render layer's fingerprint was unchanged (`EngineDepsArmLayer4375D5DC:6` kept). No IAM, nothing removed |
| Other QA stacks | not deployed: `videomk-qa-vidup`, `-lv`, `-lvd` bundle only `lambdas/common` and `engine/llm.py`, unchanged since `d310d3b6` (the only server change is `engine/matting.py`) |
| Render package | `v2_render_chunk` code downloaded after the deploy = `backend/lambdas` of the commit (0 files differ); holds `engine/assets/selfie/selfie_multiclass_256x256.tflite` (16,371,837 bytes). `v2_render_chunk_hd` has the same CodeSha256. Size: code 72.0 MB + arm layer 129.6 MB unzipped = 201.6 MB of 250 MB |
| Knob window | `cutout_v2_on` set **true** at 2026-12-04 14:58:27 UTC, set back to **false** at 15:18:30 UTC (after A and B; C needs no cut-out) and checked with `config show --stage qa`: `cutout_v2_on False`. No other knob touched (`safety_judge_on` True, `short_budget_up_on` False, as before) |

Tests before the deploy, each in its own process, all passed on `7a771762` (and recorded again on `5a18fe1f` after the rebase, same results, ledger rule; no change under `backend/lambdas` since the deployed commit):
`test_cutout_v2_gate_r517` 13, `test_cutout_regression_r515` 9 + 1 skipped (runtime), `test_scene_overflow_r514` 32, `test_qa_defects_r512` 20, calm pins r341 2, r424 1, r434 2, r425 2, r431 1, r432 1, `test_watermark_r408` 14.

## 2. Spend and Lambda timings

| Video | id | cost_usd | c_render | c_stt | c_vidup | Total | Request to COMPLETE |
|---|---|---|---|---|---|---|---|
| A | `11a1c92d-abff-5cca-899b-22bdc272bc9d` | 0.012712 | 0.052731 | 0 | 0 | 0.0654 | 578 s |
| B | `7082e833-8f27-5123-9171-01f5df201dcb` | 0.011614 | 0.046573 | 0 | 0 | 0.0582 | 530 s |
| C | `2aedf672-b9a6-5e2d-bd8a-4e13f9dc0655` | 0.106270 | 0.016772 | 0 | 0 | 0.1230 | 250 s |
| Library adds (A, B sources) | | | | | | 0.0015 (`c_up`) | |
| **All** | | | | | | **USD 0.2481** | |

Render chunks (CloudWatch REPORT). A 1080p video renders on **`v2_render_chunk_hd` (4,096 MB arm64, timeout 600 s)**, not on the 10 GB function R510 measured (that one is for 4K only):

| Video | Chunks (s of video) | Duration per chunk | Max memory | Finalize (10 GB) |
|---|---|---|---|---|
| A (v2 kept, upright 720 x 1280, 30 fps) | 10.0, 10.1 | **444.0 s, 452.3 s** (init 1.3 s) | 1,043 / 976 MB | 30.1 s |
| B (v2 kept, cropped 952 x 1188, 25 fps) | 10.0, 10.0 | **392.2 s, 399.7 s** | 998 / 1,043 MB | 26.4 s |
| C (no cut-out) | 2 | 74.3 s, 130.2 s | 1,043 / 998 MB | 35.5 s |
| Owner's v1 video of A's clip, 1080p (`5c019a97`, 2 Dec, 4K HEVC 60 fps source) | 9 x about 10 s | render_gbs 2,858 for 89 s: about 79 s per chunk on average | | |

No timeout, no memory error. But: **a 10 s upright cut-out chunk with v2 takes 444-452 s on the 4 GB function, 74-75 % of its 600 s limit**, about 1.5 s per output frame
(the R517 estimate of about 210 s was for the 10 GB function). The same chunk, re-run on this Mac through the deployed code, takes 105-114 s for the mask alone (model 253-268 ms a frame:
three model runs a frame on the tiles path + v1). The render logs print `Error in cpuinfo: failed to parse the list of possible processors`, so the LiteRT CPU runtime may not see the
cores. A's source is a 720p proxy (section 3), so decoding was cheap; with the real 4K HEVC 60 fps phone file the decode adds time (the v1 video of that file used about 79 s a chunk).
Likely result for a real upright phone clip at 1080p with v2: **about 500 s or more per chunk, and a timeout is possible** (the Step Functions retry then runs the chunk twice more).
Cost: c_render USD 0.053 for 20 s of video (2.6 x the v1 video's rate per second). The cut-out credit line (1 credit a minute, about USD 0.15 of cost room) still covers it at about USD 0.16 a minute,
but only just. Recommendation: keep `cutout_v2_on` false until the HD chunk is shortened for v2 cut-outs (e.g. 5 s chunks) or cut-out chunks go to the 10 GB function, and the cpuinfo
thread question is answered.

## 3. A: the owner's rotated phone clip, v2

Source: the owner's rotated clip (`69cb6b49f5b24bc3`, 3840 x 2160 HEVC, rotation 90, owner's bad v2 video `8e341125`) is **no longer in QA** (library row and S3 file deleted).
The lead named `e69ece6e1e6a4156`, but that is the landscape TV-call clip of R491/R510, not the rotated one, and the expectations (pale block above the head, room strip, back of the head) are
the rotated clip's. So A used the only copy left: the R515 proxy of that clip (1280 x 720 H.264, display rotation 90 kept, 30 fps), its first 20 s, with the owner's own voice from his
video's sound track (`8e341125` mix from 8.4 s = source 0 s), added to the R438 test account's library (`6c3aba7e9c624317`, library: 720 x 1280, rot 90). Request as R510 at 1080p:
"Use my recording. Show what I say next to me and keep my voice.", 16:9, captions on, music off, whiteboard look neon, `layout: split`, `cutout: person`, sound from 0 s. Quote 3 credits, charged 3.

| Expectation | Result |
|---|---|
| matte v2 | `cutout_matte: v2` on the row, timeline `split.matte = "v2"`, `edit_cutout_mode: person` |
| `cutout_safety_chunks` on the row | present: **0** (no chunk fell back; no `CUTOUT_SAFETY` / `CUTOUT_UNAVAILABLE` log) |
| no pale block above the head | **PASS**: the white door-frame block of `8e341125` is gone in every compared frame (3, 10, 17 s) |
| no room strip | **PASS**: the plant and the room at the left are gone; one exception: at about 2 s a small green leaf touches the top-left of the head and a grey speck sits left of the cheek for a few frames |
| back of the head intact | **PASS**: the hair outline is whole in every compared frame; the hair edge is slightly ragged at the top |
| Layout | `split_left` this time (panel 608 x 1080 at x 0) |

Seen, not cut-out: caption word "tardar" heard as "estar" once (speech from the re-encoded proxy sound).

## 4. B: the cropped Davos-style branded clip (R383)

Source: the owner's library clip `62af4a604dcf4d72` (1080 x 1920 VP9 webm, 25 fps, blue frame and band, burned-in captions), first 20 s copied unchanged (`ffmpeg -c copy`) into the test
account (`aa9e3343c00e4603`). Same request as A. The padding detection found the content rectangle (x 0.059, y 0.213, w 0.881, h 0.619; panel 864 x 1080) as R517 described.

| Expectation | Result |
|---|---|
| `cutout_safety` flicker fallback to v1 on every chunk | **FAIL**: `cutout_matte: v2`, `cutout_safety_chunks: 0`, no `CUTOUT_SAFETY` log |
| no blue blobs | **PASS**: none in any frame of the contact sheet |

Cause, reproduced on this Mac at USD 0 with the deployed code (`matting.alpha_video`, v2, the live crop box `[64, 408, 952, 1188]`, the two live chunks 0-10 s and 10-20 s of the same file):
v2 flicker 0.462 vs v1 0.228 and 0.507 vs 0.262 (2.0 x and 1.9 x). The bar is 1.75 x v1 + 0.1 = 0.499 and 0.559, so both chunks keep v2, exactly as live. R517 set the bar on 3 s
spans of a **1280 px H.264 proxy** of the clip, where v2 was 2.7 to 4.1 x v1. On the original webm and 10 s chunks the gap is smaller and the net stays quiet. Whether that is a problem:
in the stills the v2 cut-out looks clean (jacket kept below the captions, no holes), but its mask still changes about twice as much as v1's on still parts of the picture. The offline gate's
numbers for Davos do not describe the live clip; the gate needs the original files and chunk-length spans.

Seen, not new to v2: the clip's own burned-in captions and the "Sam Altman" name strap stay in the cut-out, and our captions sit over them (two subtitle lines at once).

## 5. C: six-source diagram, 4:5 (R514)

Prompt (no uploads, 4:5, 1080p, en, about 30 s, `visual_style` auto): "Six companies - Amazon, Apple, Google, Microsoft, OpenAI and Anthropic - signed a rare joint letter warning that AI
threatens encryption. Show who signed it and explain in plain words why it matters." Planner v3, no fallback; 4 scenes, 33 s, 2 credits.

| Expectation | Result |
|---|---|
| a six-source diagram (hub over two columns, or spokes-hub-spokes), whole words, badges beside the text | **NOT EXERCISED**: the plan has no diagram (stat "8 tech companies signed a rare joint letter", NSA headquarters photo, spotlight bullets "Messages / Payments / Passwords", title) |
| no `SCENE_OVERFLOW` in the render logs | none (but no diagram was drawn) |
| no hyphenated short words | none seen in any frame |

New defect: the video says **"Eight tech giants, including Apple, Google, Microsoft and OpenAI"** and shows "8"; the prompt said six and named all six (Amazon and Anthropic are dropped).
Likely cause: the planner's research step (`research_decide` ran) or the model's own memory of a real news item overrode the number and the list the creator gave; nothing checks a
number or a named list in the prompt against the script. Also: the chapter label "Who signed" sits over the NSA headquarters photo, which is not who signed.
Repo still (no faces): `docs/qa_verify_r524/c_contact.jpg`.

## 6. Still unproven live

* v2 on a real 4K HEVC 60 fps upright phone file at 1080p (the timing risk of section 2); A used a 720p 30 fps proxy because the original was deleted.
* The safety net's flicker fallback on any live clip (it did not fire on B), and the `core_loss` check (no notch case).
* The R514 diagram fixes (no diagram planned). A prompt that forces a six-source star would need the planner to choose it; no way to request a scene type was used.
* Sound: not listened to.

## 7. Where things are

Review media (scratchpad, faces: not in the repo): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/review_r520/media/`
with `a/` (540p copy, contact sheet, panel strip, head crops 0.5-4 s, before `8e341125` / after A), `b/` (540p copy, contact sheet, panel strip, the local v2 mask of chunk 0),
`c/` (540p copy, contact sheet). Raw runs: `.../scratchpad/review_r520/a|b|c/` (row, plan, timeline, final file) and `.../review_r520/work/` (runner, logs, chunk re-run).
