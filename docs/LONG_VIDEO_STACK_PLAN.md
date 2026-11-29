# Long-video summarization: the `lv` stack plan (R189, slice 2, 29 Nov 2026)

**Status: DESIGN ONLY. No CDK code, no `cdk synth`, no deploy, no AWS resource was created.** Slice 2 delivered the library parts this plan relies on (`backend/lambdas/lv/`: chunk plan and keys, keyframe-first scenes, per-chunk speech to text, entry splitting, pricing, segmented render). Labels as in the design: **M** measured (this slice or slice 1, on the 16 GB Mac), **L** list price or limit read from AWS docs, **E** estimate, **CNV** could not verify. Format of the work packages follows section 11 of `docs/LONG_VIDEO_SUMMARIZATION_DESIGN.md`.

## 1. Headline

| Question | Answer |
|---|---|
| Stack | New CDK stack `videomk-<stage>-lv` (pattern of `vidup_stack.py`: reads the main stack's table names and customer pool from the deployed launcher; no cross-stack references; deletable alone). The main stack (about 491 of 500 resources) gets **0 new resources**. |
| Resource estimate **E** | **about 92 for the consumer path** (slice 3 and 4), **about 118 with the customer API** (slice 5): both under the 125 target and the 500 hard limit. Table in section 4. |
| ffmpeg runtime | **Lambda with the static-ffmpeg layer for everything** (analysis and render). No container image and no Fargate needed for 2 h, 4K, HEVC inputs. Section 3. |
| Why it holds | Every task is one 10-minute chunk or one cut segment. Measured: a 10-minute 4K HEVC 10-bit chunk takes about 81 s of scene work with 3 threads (**M**, 7.4x real time), 4K H.264 46 s, 1080p 16 s; worst case (keyframe pass gives up, plain pass) 4K HEVC 10-bit 230 s. Lambda maximum is 900 s. |
| Biggest change from the design | The cut render becomes a **Map of per-segment runs** (seek per segment, audio in one cheap pass, stream-copy join): the slice-1 single-graph render decodes the source up to the LAST segment (**M**: 84 s for a 30 s cut at 168 s of a 3-minute 4K HEVC file; per-segment 23 s; a 2 h 4K source would take an hour in one graph). Built and tested in slice 2 (`cutlist.render_segmented`). |

## 2. Shape of the state machine (Standard workflow, one execution per job)

```
Reserve (done by the API before start, see 5)  ->  Start
 -> Map videos (max 4)                                    each video is a branch
     -> Probe (Lambda: facts, limits, chunk plan -> S3)
     -> Map chunks (max concurrency 10 per job)           item = {index, start, end, own_start, own_end, key}
         -> Scenes (Lambda: keyframe-first pass, result at work/<job>/<video>/scenes/<key>.json; skips if present)
         -> Audio+STT (Lambda starts the Transcribe job via SDK; Wait/Choice polls GetTranscriptionJob; Parse Lambda: per-chunk language plan, global times)
     -> MergeScenes (Lambda: lv.scenes.merge_chunk_cuts)
     -> Frames+Mosaics (Lambda per window: seek-based grabbing for > 1080p)
     -> Timeline (Lambda per 30-minute window, ONE model call, guarded by the job ledger)
     -> Reduce+Split (Lambda: merge windows, lv.entries.split_long_entries; more than one window adds the reduce call)
 -> Select (Lambda: transcript per scene + split timeline, ONE model call, validators)
 -> [if a cut is asked] Map segments (max 10): RenderSegment (Lambda) -> RenderJoin (Lambda: audio pass, concat copy, mux, upload)
 -> Settle (Lambda: lv_settle, refunds by the rules of design section 2, webhook/SQS later)
 Catch on any state -> Degrade or FailJob -> Settle
```
Rules carried over from the design: payloads are S3 keys only (256 KB state limit); every Lambda skips when its result key exists (`chunks.chunk_key` = hash of source fingerprint, stage, pipeline version, parameters, window), so Step Functions **redrive** and Lambda retries never pay twice; paid steps call `Ledger.guard` first (cap `pricing.job_cap_usd` = 0.05 + 0.04 per source minute); no retry loop on paid calls (Retry only on transient Lambda/SDK errors, 3 tries, exponential). Transcribe polling uses the Step Functions SDK integration (no polling Lambda).

## 3. ffmpeg on Lambda or container image or Fargate

| Option | Facts | Verdict |
|---|---|---|
| **Lambda + layer** (`imageio-ffmpeg==0.6.0`, as `vidup_deps`) | **L/M**: the wheel is 29.5 MB, the static binary 76 MB unzipped (ffmpeg 7.0.2, x86_64: libx264, native HEVC and H.264 decoders, `-skip_frame`, `showinfo`). Lambda limit is 250 MB unzipped for function plus layers: ffmpeg 76 + numpy about 70 + Pillow about 12 + our code under 1 = about 160 MB. Memory up to 10 GB (6 GB = about 3.4 vCPU, the figure all speeds above were measured at with 3 threads), ephemeral storage up to 10 GB, timeout 900 s. No ffprobe in the layer: `lv.media.probe` falls back to the text of `ffmpeg -i` (slice 2, tested: same width, height, codec, bit depth, rotation, VFR as ffprobe). | **Recommended.** Everything fits: reads go through a signed https URL (ranged reads, nothing is downloaded), per-task working set is under 1 GB of RAM (**M**: ffmpeg 330 MB, python 170 MB at 4K HEVC 10-bit) and no disk. |
| Lambda container image (10 GB) | Needed only for a newer or hardware-tuned ffmpeg, ffprobe, or more than 250 MB of libraries. Adds Docker to a deploy flow that today builds layers without Docker (`layers/build_layer.sh`), an ECR repository and image asset resources. | Not now. Switch only if a measured gap appears (for example HEVC 10-bit HDR tone-mapping, or a task above 900 s). |
| Fargate (ARM, 2 vCPU / 4 GB, USD 0.0000274/s x86, 20 % less ARM, design section 4) | No time limit, up to 200 GB disk. | Not needed: every unit of work is bounded (chunk or segment). Keep as WP13 fallback for a file whose chunk cannot be read in 900 s (for example an MPEG-TS needing a sequential read, **CNV** none seen). |

**Feasibility numbers (M, Mac 3 threads, load average 4 to 8, synthetic 3-minute files with a cut every 15 s, light grain; real footage differs, see section 2 of the slice-2 doc):**

| Source | Keyframe-first pass | Plain pass (slice 1) | 10-minute chunk, keyframe-first | 2 h CPU total |
|---|---|---|---|---|
| 720p H.264 | 146x | 112x | 4 s | 49 s |
| 1080p H.264 | 38.7x | 19.1x | 16 s | 3.1 min |
| 4K H.264 | 13.1x | 5.5x | 46 s | 9.2 min |
| 4K HEVC 8-bit | 10.9x | 4.5x | 55 s | 11 min |
| 4K HEVC 10-bit | 7.4x | 2.6x | 81 s | 16 min |

2 h = 12 chunks, concurrency 10: about 2 waves, so wall time about 3 minutes for the scene pass at 4K HEVC 10-bit. Render: per-segment encode (1080p CRF 18 medium) cost 0.77 s of 3-thread CPU per output second at 4K HEVC 10-bit (**M**: 23 s for 30 s of output), so a 30-minute cut is about 23 CPU minutes spread over a Map of 10 (each segment is seconds to a minute); the join is stream copy plus one audio pass, minutes of I/O at most. A /tmp of 10 GB is enough for the join of a 30-minute 1080p CRF 18 cut (about 1 to 2 GB).

## 4. Resources, S3 layout, table, IAM, alarms

| Group | Content | Resources **E** |
|---|---|---|
| Work bucket | one bucket (S3 managed encryption, SSL only, block public access), policy; DESTROY + auto-delete on QA (custom resource), RETAIN on prod | 6 |
| Jobs table | DynamoDB `lv-jobs`: PK `job_id`; GSI `user_id` + `created_at`; attributes in section 5; TTL 90 days | 1 |
| Lambdas (11): api, probe, scenes, frames, stt_parse, timeline, select, render_segment, render_join, settle, sweeper | function + role + default policy + log group each | 44 |
| Layer | `lv_deps` (ffmpeg, numpy, Pillow) | 1 |
| State machine | machine, role + policy, log group | 4 |
| Sweeper schedule | rule + permission (stuck jobs, orphan reservations, expired results) | 2 |
| Consumer HTTP API | API, stage, JWT authorizer (the existing customer pool), integration, 8 routes with permissions: `POST /lv/quote`, `POST /lv/jobs`, `GET /lv/jobs`, `GET /lv/jobs/{id}`, `POST /lv/jobs/{id}/cancel`, `POST /lv/jobs/{id}/resume`, `POST /lv/jobs/{id}/select`, `GET /lv/jobs/{id}/result` | 21 |
| DLQ + alarms | SQS DLQ for the state machine and the webhooks later, alarms: Lambda errors (aggregate), throttles, state machine failed, DLQ depth, oldest running job age, daily USD ceiling metric; one dashboard | 10 |
| Wiring | log-retention, SSM read of plans param, EventBridge permissions, misc | 3 |
| **Total, consumer path** | | **about 92** |
| Customer API (slice 5): second HTTP API, Lambda authorizer, keys table, webhooks table, SQS + DLQ, delivery Lambda, 9 routes | | +about 26 = **about 118** |
| Optional Fargate (WP13) | cluster, task definition, roles, log group | +5 |

**S3 prefixes and lifecycle (work bucket):**
| Prefix | Content | Lifecycle |
|---|---|---|
| `orig/<account>/<video>` | uploaded originals of the service path (the library originals stay in the media bucket and are read there) | expire after **7 days** (the job deletes it at once when the person did not ask for retention; the rule is the safety net); Intelligent-Tiering from day 0 (design section 7); abort incomplete multipart after 1 day |
| `work/<job>/<video>/<stage>/<key>.json` | chunk results, mosaics, transcript, timeline, selection | expire after 7 days |
| `res/<job>/` | result JSON, cut list, rendered cut | expire after **30 days** (the person can delete earlier) |
| `lv-scratch/<job>/` | Transcribe in/out (the adapter deletes at once) | expire after 1 day |
| `render/<job>/seg/` | per-segment video files | expire after 1 day (the join deletes them) |

**IAM (least privilege, read from the synthesized template by a test like `test_video_upload_cdk.py`):** S3 get/put/delete on the five prefixes above only; `transcribe:StartTranscriptionJob`, `GetTranscriptionJob`, `DeleteTranscriptionJob` (resource `*`: Transcribe jobs have no useful ARN condition; scoped by the job-name prefix `lv-` in the adapter); `bedrock:InvokeModel` on the Sonnet 5.5 inference profile for `timeline` and `select` only; DynamoDB on the jobs table (api, settle, sweeper; stage Lambdas only `UpdateItem` of their own progress attributes); `states:StartExecution`/`StopExecution` for the api; `lambda:InvokeFunction` on the ONE main-stack function that owns credits (section 5); `ssm:GetParameter` on the plans parameter; no wallet table access.

## 5. API contract with the main stack (credits, job status)

**Principle: the lv stack never touches the wallet table.** Credits are taken and given back by calling the main stack's wallet code through ONE direct Lambda invoke, so the lv role gets `lambda:InvokeFunction` on a single function and nothing else of the main stack. **0 new main-stack resources:** the existing launcher function (`VideoGenerationSFLauncher`, which already owns `wallet.charge`/`wallet.refund` and the video row) gets internal operations in its handler: an event with `{"op": "lv_reserve" | "lv_settle" | "lv_quote_check", ...}` and NO `requestContext` (so API Gateway traffic can never reach them); the lv role is the only principal allowed to invoke it (identity policy in the lv stack; no resource policy needed in the same account).

| Call | Input | Does | Output |
|---|---|---|---|
| `lv_quote_check` | `{user_id, videos:[{minutes, size_bytes}]}` | `pricing.quote` for the plan from `plans` (limits Free 5 / Pro 30 / Max 120 min, 20 GB), balance read, unlimited and free-spend-gate rules (`wallet.charge` dry run is NOT possible: it reads only) | `{credits, per_video, balance, limits_ok, issues}` (this is also what `POST /lv/quote` returns) |
| `lv_reserve` | `{user_id, job_id, credits, ctx}` | `wallet.charge(user_id, credits, ctx=ctx)` (conditional bucket updates, soonest-expiring first; raises `InsufficientCredits` or `FreeNotAvailable`) | `{breakdown, unlimited}` stored on the job row (`charge` JSON) |
| `lv_settle` | `{user_id, job_id, refund_credits, reason}` | refunds `refund_credits` out of the stored breakdown ONCE per (job, video): the job row carries `refunded_videos` and each refund is a conditional update (same pattern as `wallet.refund_video`, generalized in slice 3 to take a table and key) | `{refunded}` |

**Create flow (slice 3):** `POST /lv/jobs` (header `Idempotency-Key` or body `client_request_id`) -> checks (plan, limits, `lv_enabled`, kill switch `stop_long_video`, daily source-minute ceilings) -> `job_id = uuid5(account, key)` -> job row `attribute_not_exists(job_id)` (a duplicate returns the first job) -> `lv_reserve` -> `states:StartExecution(name=job_id)` -> 202. Everything checked AFTER Create/reservation, per the owner's R186 decision: nothing paid runs before this point. If StartExecution fails, `lv_settle` refunds in full and the row is marked `failed_to_start`.

**Job row (DynamoDB `lv-jobs`):** `job_id`, `user_id`, `created_at`, `state` (`queued|running|done|failed|cancelled|degraded`), `stage` + `progress` per video, `plan`, `credits` (reserved), `charge` (breakdown JSON, never returned to the client), `refunded_videos`, `credits_refunded`, `cap_usd`, `spent_usd` (the job ledger, updated per paid stage), `videos[]` (key, minutes, size, class), `execution_arn`, `result_key`, `error` (neutral wording), `ttl`.

**Status contract for clients:** `GET /lv/jobs/{id}` returns `{id, status, stage, progress:[{video_id, stage, pct}], credits:{reserved, charged, refunded}, created_at, error?}` (the shape of design section 8, so the customer API reuses it unchanged). The settle rules are design section 2 (cancel, failure, degraded, cap) implemented in ONE function `lv_settle(job)` in the settle Lambda, which calls the internal `lv_settle`.

## 6. Work packages for slice 3 and after (format of design section 11)

| WP | Content | Size | Depends on |
|---|---|---|---|
| S3-1 | **Lambda handlers over the library** (probe, scenes chunk, frames, stt chunk + parse, timeline, select, render segment, render join, settle): thin, each reads and writes its S3 key through `chunks.Store` (S3 implementation of `get/put/has`), each skips when its key exists; the job `Ledger` is a DynamoDB-backed object; tests with moto and the existing fakes | M | slice 2 |
| S3-2 | **`lv_deps` layer** (`imageio-ffmpeg`, numpy, Pillow) via `build_layer.sh lv_deps`; size check under 250 MB with code; cold-start test | S | none |
| S3-3 | **`videomk-<stage>-lv` stack**: bucket, jobs table, Lambdas, state machine (Map over videos, Map over chunks, Map over segments, Wait/Choice for Transcribe), alarms, sweeper; `cdk synth` and a resource-count test (<= 125) and an IAM test | M | S3-1, S3-2 |
| S3-4 | **Credits wiring**: internal ops in the main stack's launcher (`lv_quote_check`, `lv_reserve`, `lv_settle`), `lv_settle(job)` rules, `refund` generalized for the job table, plan knobs (`lv_enabled`, `lv_max_video_min` 5/30/120, `lv_jobs_per_day` 3/20/60, unlimited-account bypass with `UNLIMITED_DAILY_SOURCE_MINUTES`), daily USD ceiling reservation per job, tests with the wallet on moto (reserve, cancel at each stage, failure, degraded, cap, idempotent start, double settle) | M | S3-3 |
| S3-5 | **Create flow and consumer API**: the 8 routes, JWT authorizer on the existing customer pool, upload slot reuse from the media library (originals read in place), quote exactness test against `pricing.credits_for`, R186 migration switch (remove add-time analysis behind a flag, then remove) | L | S3-4 |
| S3-6 | **Live QA run** of one 30-minute and one 2-hour job (design D5: caps about USD 1.25 and 4.85 at the model's cap formula, lead approval first), STT price confirmed from Cost Explorer (`LV_TRANSCRIBE_USD_PER_MIN`) | M | S3-5 |
| later | clients (iOS, Android, web), customer API and webhooks (second API +26 resources), Producer treatment input (design WP10), evaluation set (WP12), Fargate only if S3-6 finds a task above 900 s | L | S3-5 |

## 7. Risks and open questions

1. **Real footage is not measured.** Speeds are on synthetic files with a cut every 15 s (22 % of the video examined at full rate). Continuous camera motion makes more keyframe pairs look like a change; at more than 60 % the pass falls back to the plain pass (4K HEVC 10-bit: 2.6x, 230 s per 10-minute chunk, still inside Lambda). The owner's real 30-minute phone video (design slice 2 item) is the check.
2. **Transcribe wall time**: 153 s for 68 s of audio with multi-language identification (**M**, live), 53 s for 4.97 minutes with single-language identification in slice 1: latency does not scale with length and is unmeasured for 10-minute chunks. Step Functions Wait/Choice polling is free of compute either way.
3. **Timeline output limit**: `TIMELINE_MAX_TOKENS` is 6000 and the model writes about 177 tokens per source minute, so a full 30-minute window (about 5.3k) is close to the limit. Use 20-minute windows or raise to 8000 in S3-1.
4. **Wallet via launcher invoke** keeps the main stack at 0 resources but couples two release cycles; the alternative (one new small internal function in the main stack) costs about 5 resources and a clearer boundary: decide in S3-4 after `cdk diff`.
5. **Lambda reserved concurrency** (design: 20 on QA) and the account's concurrent execution limit are not read here; the Map concurrency of 10 chunks times 2 concurrent jobs per account already needs 20 slots **CNV**.
