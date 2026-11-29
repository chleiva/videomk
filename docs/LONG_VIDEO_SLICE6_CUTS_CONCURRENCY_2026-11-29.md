# Long video, slice 6 (R213, 29 Nov 2026): cut points at pauses, 13 chunks at once, right-sized timeline function

Three improvements found by the real 2-hour run (R211, `docs/LONG_VIDEO_2H_RUN_2026-11-29.md`). All deterministic, no new model call, no prompt rule. Not deployed: the lead deploys the `lv` stack.

| Task | Change | Result |
|---|---|---|
| 1. Cuts inside speech | word-level pauses from Transcribe, kept per chunk; `lv/cutlist.snap_to_pauses` moves a cut that sits inside a spoken word to the nearest pause | cut points inside a spoken word on the recorded 2-hour cuts: **10 of 28 before, 2 of 28 after** |
| 2. Chunk concurrency | 10 to 13 (`lv/eta.py`, `lv_stack.py`), Scenes reserved concurrency 20 to 30 | a 2-hour job has no second wave: quoted p50 / p90 335 / 503 s to **260 / 390 s** |
| 3. Timeline function | memory 6144 to **3008 MB** (not the 1536-2048 suggested: see 3.2), compute estimate follows the real Lambda bill | about USD 0.009 less per 2-hour job; estimate now equals the real bill |

## 1. Cut points inside speech

### 1.1 What was wrong

`validate_selection` snapped starts and ends to Transcribe SEGMENT edges only (segments are 5 to 20 s long) and to scene cuts, within 1.5 s (a trimmed end within 5 s). If none was near, the model's time stayed, wherever it fell: in the middle of a word. The word items were thrown away by `parse_transcribe` after it built the segments.

### 1.2 What it does now

| Step | Where | What |
|---|---|---|
| Keep the pauses | `lv/stt.py` `pauses_from_words` (called by `parse_transcribe`) | every gap of **0.25 s or more** between two consecutive words, as `[gap_start, gap_end, sentence_end]` (sentence_end = 1 when the word before ends with `. ? !`, also full-width forms). About 20 bytes a pause; the 2-hour run has about 19,000 words and a few thousand pauses (tens of KB) |
| Carry them | `lv/stt_chunks.py` `chunk_result`, `assemble` | in the per-chunk result object in S3 (global times), then in the `transcript` object in S3 (`pauses` next to `segments`; a pause belongs to the chunk that owns its middle, like a segment). **Nothing new goes through a Step Functions payload or a DynamoDB row** (the job row stays 1.3 KB) |
| Use them | `lv/cutlist.py` `snap_to_pauses`, called LAST in `validate_selection` (after the trim and the length rules, which only know segment edges); `lv_handlers.select` and `lv/pipeline.py` pass `pauses=` | see the rules below |

Rules of `snap_to_pauses` (constants at the top of `cutlist.py`):

* A cut is judged at the moment it is PLAYED: start minus 0.15 s, end plus 0.15 s (`PAD_S`, `build_cut_list`).
* A cut already in a pause (50 ms slack) or in silence stays. Only cuts inside a spoken word move.
* Window: a start moves at most **3 s**, an end at most **4 s**. Among the pauses in the window: the nearest one that **ends a sentence** (the word before ends with . ? ! or the pause is 1 s or wider), else the nearest plain pause. The cut goes to the pause centre; in a pause wider than 1 s it goes 0.5 s inside it on the speech side (a start just before the speech that follows, an end just after the speech that stopped), so a 10 s silence does not become dead air.
* Never: a segment shorter than min(its own length, 10 s); two segments closer than 0.3 s; out of order; outside `[0, duration]`.
* The ±15 % target band: if snapping would take the total out of the band the selection was in, it is redone moving cuts only inward (too long) or only outward (too short); if that does not fit either, the unsnapped list is kept (a note says so).
* No pause in the window (or a transcript stored before this change, which has no pauses): the old behaviour, unchanged. The notes of the selection say `moved N cut points out of spoken words to the nearest pause (word timing)`.
* Silence information: the pipeline has **no** `silencedetect` data (only scene cuts), so none was used. The audio check below is offline, for validation only.

### 1.3 Validation, offline on the recorded run

Data: the recorded R211 run (`/tmp/vmk-r211-out/work`: the model's raw selection, scenes, the 762-segment transcript). The 2-hour word items were deleted with the QA copy, so the 14 cut windows were **re-transcribed once with Amazon Transcribe** (the CC0 NASA item re-downloaded to `/tmp/vmk-r213-src`, deleted afterwards): each window = the cut plus 12 s on each side, 14 sequential jobs, 10.6 audio minutes, **USD 0.0635** (stated before the call: 0.064). First check: replaying the OLD code on the recorded raw selection reproduces the recorded selection exactly (14 segments, same times), so the replay is faithful. Then the new code on the same input, with the pauses of those windows.

Cut points of the played cut list (28 = 14 starts + 14 ends):

| Measure | Before | After |
|---|---|---|
| **Inside a spoken word** (word timing, more than 50 ms from the word edges) | **10 of 28** (5 starts, 5 ends) | **2 of 28** (1 start, 1 end) |
| More than 0.5 s inside a transcript segment (the R211 test, real 762-segment transcript) | 9 of 28 (R211: 9) | 7 of 28 |
| Audio level at the cut shows no dip (under 6 dB against the 3 s around it) | 14 of 28 | 9 of 28 |
| Selection total | 295.2 s | 308.0 s (target 300, band 255 to 345) |

How to read it: the target "0 to 1 of 28" is met by one for the word-level measure (2). The segment measure only falls to 7 because most remaining cuts now sit in a **sentence pause of 0.3 to 0.7 s INSIDE a segment** (segments split only at 1 s): a clean cut that the segment test cannot tell from a cut in a word. The 2 cuts still in a word are in dense speech where the nearest pause of 0.25 s or more is outside the window (start at 1250.8 s: pauses 4.0 s before and 4.2 s after; end at 2376.8 s: none within 6 s); they keep the model time, as designed. A smaller gap tier (0.12 s) or a wider window would catch them, at the price of moving cuts farther or cutting at gaps that Transcribe times only to about 50 ms; not done. The audio dip is a noisy check (a 2 s pause with music underneath dips only 2 dB), shown for completeness.

Cost: Transcribe USD 0.0635; Bedrock 0; render 0; STT upload `c_stt` and video-upload `c_vidup` 0 (no job through the app). Total live spend **USD 0.0635** (cap 0.30).

### 1.4 Tests

`backend/tests/test_lv_pause_snap.py` (71 tests): the pause list; its trip through `parse_transcribe`, `chunk_result`, `assemble` (ownership in the overlap, a cache entry without pauses still works); the rules on small hand-made cases (nearest centre, sentence end beats a nearer plain pause inside the window and loses outside it, wide pause, already-in-pause stays, no pause keeps the time, minimum length, neighbour, end of file, target band inward only, unsnapped list back); property tests on 60 random transcripts (a snapped cut is never inside a word when a pause target is in reach, minimum length, order, no overlap, inside the source, within the windows, a moved cut ends in a pause, a clean cut never moves, **idempotent**); and the replay of the recorded run from the fixture `tests/fixtures/lv/r213_crew2_words.json` (50 KB: the model's raw selection, scene cuts and segments near the cuts, the re-transcribed words and pauses of the 14 windows, from a CC0 NASA broadcast): 10 of 28 before, at most 2 after, old path reproduces the recorded selection.

Not covered live: a fresh end-to-end job through Step Functions (spend rule: no second 2-hour job). The only new runtime path is `parse_transcribe` (tested on a Transcribe-shaped document) and the S3 objects (same shape plus one key).

## 2. Chunk concurrency 10 to 13

Changed: `CHUNK_CONCURRENCY` 10 to 13 in `backend/lambdas/lv/eta.py` and in `backend/lv_stack.py` (the Map `Chunks`). A Max-plan video (123.6 min) is 13 chunks; at 10 the last 3 waited for a free slot (R211 saw 12 chunks, a second wave of 2: chunk stage 152 s instead of about 75 s).

ETA model (constants untouched; only the number of waves changes), 1080p or 720p, render of the default target, minutes shown to the person:

| Source | Chunks | p50 / p90 before | p50 / p90 now | Shown to the person |
|---|---|---|---|---|
| 5 min | 1 | 148 / 221 s | 148 / 221 s | 2 to 4 min |
| 30 min | 3 | 220 / 330 s | 220 / 330 s | 4 to 6 min |
| 60 min | 6 | 260 / 390 s | 260 / 390 s | 4 to 7 min |
| 120 min | 12 | 335 / 503 s | **260 / 390 s** | 6 to 9 min, now **4 to 7 min** |
| 123.6 min | 13 | 335 / 503 s | **260 / 390 s** | 6 to 9 min, now **4 to 7 min** |

The live 2-hour job took 296 s at concurrency 10; with one wave the chunk stage should drop by about 75 s, so about 220 s (the model says 260: it was fitted on one small job and stays on the high side; not refit, one data point). Not verified live (a second 2-hour job is outside the spend cap).

Limits checked (read-only, profile `qa`, eu-west-1, 29 Nov 2026):

| Resource | Quota | Needed at 13 chunks | Verdict |
|---|---|---|---|
| Transcribe concurrent transcription jobs | **250** (adjustable) | 13 per video; 4 videos at once (`VIDEO_CONCURRENCY`) = 52, plus a probe job per chunk is not used (language comes from the plan) | fine |
| Transcribe `StartTranscriptionJob` | 25 per second | 13 starts within about 2 s | fine |
| Transcribe `GetTranscriptionJob` | 30 per second | one poll per chunk every 20 s = 0.65 per second for 13 | fine |
| Lambda concurrent executions (account) | 400 (355 unreserved) | 13 Scenes (6 GB) + 13 SttStart at once, 14 render segments later | fine |
| Lambda reserved concurrency of Scenes | was 20 | 13 per 2-hour job: two 2-hour jobs side by side need 26 | **raised to 30** in `lv_stack.py` (with 20 the second job's chunks throttle; the Step Functions retry of a throttled call lasts only about 75 s: 4 attempts, 5-10-20-40 s, then the video fails) |
| Bedrock | the chunk stage makes no Bedrock call; the timeline Map (4 windows at once) and the selection call are unchanged | none new | fine (the Sonnet-family request quotas listed for eu-west-1 are 1,000 to 10,000 per minute) |

Tests: `test_lv_stack_cdk.py` now really asserts the Map's `MaxConcurrency == 13 == eta.CHUNK_CONCURRENCY` (the old assertion was swallowed by a trailing comment on the same line and never ran), Scenes reserved 30 with room for two 13-chunk jobs; `test_lv_eta_jobs.py` pins the table above, the 13-chunk plan of 123.6 min, and the old 335 / 503 at concurrency 10; `test_lv_api.py` (the 4K two-hour note) moved its threshold from 300 to 240 s because the 4K median is now 276 s.

## 3. Timeline function and the compute estimate

### 3.1 Measured (CloudWatch REPORT lines, QA, read-only)

| Function | Runs | Memory set | Peak used | Longest |
|---|---|---|---|---|
| Timeline | 10 (all 30 days) | 6144 | **236 MB** | 62 s |
| Scenes | 23 | 6144 | 379 MB | 29 s |
| Render segment / join (2-hour run) | 14 / 1 | 6144 / 3008 | 318 / 320 MB | 16 / 35 s |

Billed GB-seconds of the real runs (billed seconds times memory, all 12 functions):

| Job | Scenes | Timeline | STT start | Render segments + join | Small functions | Total | USD |
|---|---|---|---|---|---|---|---|
| 120 min (R211) | 1,047 | 1,270 | 146 | 888 + 106 | 31 | **3,488 GB-s** | **0.058** |
| 30.27 min (live test) | 107 | 202 | 37 | 487 + 47 | 25 | 905 GB-s | 0.015 |

(The job row said `compute 0.0470`: that is the ledger, which prices only the timed stages at 6 GB and leaves out the wait for Bedrock; the Lambda bill is 0.058.)

### 3.2 Why 3008 MB and not 1536 or 2048

Peak memory is 236 MB, so memory is not the limit. But the function does the frame grab: one streamed `ffmpeg` decode of each 10-minute chunk of the source, CPU-bound, and **Lambda gives CPU in proportion to memory** (about 1 vCPU per 1,769 MB). Measured on the Mac (M3, one thread): 12 s per 10-minute chunk of the 854x480 60 fps source, so about 36 s per 30-minute window on one core, and the 4K sources seek frame by frame (more CPU). Model, calibrated on the 62 s runs (about 18 s frames + 45 s waiting for Bedrock at 6 GB; the split is an estimate, the ledger does not keep it):

| Memory | vCPU | Frames per window | Timeline stage of a 2-hour job (4 windows at once) | Timeline GB-s | Saved against 6144 | USD saved per 2-hour job |
|---|---|---|---|---|---|---|
| 6144 (was) | 3.5 | about 18 s | 63 s | 1,270 | | |
| **3008 (now)** | 1.7 | about 27 s | **about 71 s (+8 s)** | **722** | 548 GB-s | **0.009** |
| 2048 | 1.2 | about 39 s | about 84 s (+21 s) | 591 | 679 | 0.011 |
| 1536 | 0.9 | about 52 s | about 97 s (+34 s) | 521 | 749 | 0.012 |

2048 saves USD 0.002 more than 3008 for 13 s more on the critical path of every 2-hour job, and 1536 saves 0.001 more for another 13 s; 4K sources (frame-by-frame seeks) would stretch that further. So 3008 is the knee. It is one constant (`TIMELINE_MEMORY_MB` in `lv_stack.py`) if the lead prefers cost over seconds. The timeout (900 s, the longest run was 62 s) is untouched; the ephemeral storage (1,024 MB) too.

### 3.3 The compute estimate follows the real bill (`lv/pricing.py`)

| Constant | Was | Now | Why |
|---|---|---|---|
| `COMPUTE_CALIBRATION` (new, on seconds per source minute x 6 GB) | 1 | **2.25** | 2-hour job at the new sizes: 1,946 GB-s before the render against an estimate of 871 (2.2x); the 30-minute job 1.3x; set from the worse one, same factor for all classes (E for 1080p and 4K: not measured live) |
| `RENDER_S_PER_OUTPUT_MIN` (6 GB seconds per output minute) | 8.4 | **33** | 14 segments and the join for a 5-minute cut: 994 GB-s = 166 s of 6 GB (every segment pays its own ffmpeg start, source read and upload); 30-minute job 534 GB-s |

Estimate of the 2-hour job (720p class, 5-minute cut): compute 0.0327 + render 0.0165 = **0.049 = the real Lambda bill at the new sizes** (it was 0.0187 against a real 0.058). Whole job estimate 1.080 to 1.110 (actual R211 job 1.004 at the old size; about 0.995 at the new size). The job cap formula (0.05 + 0.025 per source minute) is **unchanged**: cap over estimate is 2.5x to 3.5x for the measured profile at every length (test), and 120 minutes worst case (4K HEVC 10-bit, profile C, 3 selections, a render of 10 %) is 1.79 against a cap of 3.05 = 1.7x (the test for the worst profile without extra selections was 2.0x, now 1.9x). Not unsafe: the cap still stops a runaway at about two complete worst-case jobs.

The ledger (`lv/ledger.py`) still prices each timed stage at 6 GB, so the timeline's `mosaics` stage is over-priced by 2x in the job row (safe side for the cap, a few cents at most); not changed.

### 3.4 Margin table (cheapest net credit 0.283; `test_lv_pricing.py` pins the bounds)

Realistic = profile B, 1080p, 1 selection, render 10 %; worst = profile C, 4K HEVC 10-bit, 3 selections.

| Minutes (credits) | Realistic cost | Margin before | Margin now | Worst cost | Worst margin before | Worst margin now |
|---|---|---|---|---|---|---|
| 1 (1) | 0.026 | 11.1x | 10.9x | 0.056 | 5.2x | 5.1x |
| 5 (1) | 0.064 | 4.6x | 4.5x | 0.115 | 2.6x | **2.5x** (tightest cell) |
| 10 (2) | 0.111 | 5.4x | 5.1x | 0.189 | 3.2x | 3.0x |
| 30 (6) | 0.296 | 6.0x | 5.7x | 0.477 | 3.9x | **3.6x** |
| 30.27 (7) | 0.299 | 7.0x | 6.6x | 0.481 | 4.5x | 4.1x |
| 60 (12) | 0.583 | 6.1x | 5.8x | 0.914 | 4.1x | 3.7x |
| 120 (24) | 1.157 | 6.2x | 5.9x | 1.788 | 4.2x | 3.8x |

The margin table in `LONG_VIDEO_SUMMARIZATION_SLICE5_2026-11-29.md` section 4 is superseded by this one (3.9x at 30 minutes is now 3.6x, 2.6x tightest is now 2.5x).

## 4. Tests run

| Suite | Result |
|---|---|
| `backend/tests/test_lv_*.py` (23 files: pricing, credits, eta, cutlist, stt, handlers, api, stack CDK synth, render, and the new pause tests) | 350 passed |
| `test_lv_pause_snap.py` alone | 71 passed |
| Live | 14 Transcribe jobs, USD 0.0635; recorded as a manual evidence entry |

Not run: the full backend suite (16 GB laptop rule), anything importing `backend_stack` (the local CDK lacks `aws_s3vectors`, pre-existing), a live job.

## 5. What the lead deploys

Stack **`videomk-qa-lv`** only (the long-video stack, `backend/lv_stack.py`); one bundle, so every function gets the new code, and the CDK diff should show exactly:

| Function | Why |
|---|---|
| `videomk-qa-lv-sttparse` | `parse_transcribe` / `chunk_result` write the pauses into the chunk result (new runtime path) |
| `videomk-qa-lv-light` | `merge` assembles `pauses` into the transcript object |
| `videomk-qa-lv-select` | `validate_selection` snaps cuts to pauses |
| `videomk-qa-lv-api` | ETA numbers (13 chunks) and the compute estimate in the quote |
| `videomk-qa-lv-timeline` | **memory 6144 to 3008** (configuration change) |
| `videomk-qa-lv-scenes` | **reserved concurrency 20 to 30** (configuration change) |
| the state machine | Map `Chunks` `MaxConcurrency` 10 to 13 |

The other functions only change by the shared code bundle. The main stack needs **no** deploy: its launcher copy of `pricing.quote` changes only the estimated cost shown in a quote, never the credits or the limits.

After deploying, one cheap check that proves the new path without a 2-hour job: a short video (a few minutes) through the app and look at `transcript.json` in the work prefix: `pauses` is a non-empty list, and the selection `notes` say `moved N cut points ... (word timing)` when a cut was inside a word. A video whose chunks are already cached from before the deploy (same file within 7 days) has no pauses and behaves as before.

Open: the 2 remaining cuts in a word (dense speech); a smaller gap tier would catch them (see 1.3). The live ETA with 13 chunks is a model value until a 2-hour job runs again.
