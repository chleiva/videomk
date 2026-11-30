# Video recovery: why videos failed, and how a failed video now continues (2026-11-29)

Owner report (iOS, 28-29 Nov): videos "fail all the time after a long time producing"; each failure wasted money and he had to start again from scratch.
Branch `resume-failed-videos`. QA only. Flag `videoRecovery` (CDK context, default ON on QA, OFF on prod until the owner says).

## 1. What failed (QA, read-only investigation)

Sources: QA Videos table (312 rows), Step Functions history of every FAILED/ABORTED execution of `generate_video_workflow_v2` (13 failed since 24 Nov), CloudWatch logs of
`v2_plan`, `v2_finalize` and the render/beat functions (3 days of REPORT lines), no model calls. The request records the `platform` the person picked (youtube, shorts, ...), not
the app, so "iOS" cannot be proven from the data; both causes below hit any client that sends the options the iOS app sends (`premium_looks: true`, watermark `presence: moments`).

| Root cause | Videos | Where it failed | Wasted before failing |
|---|---|---|---|
| A. `max(a,b,c)` in the watermark expression (ffmpeg `max` takes TWO arguments): the final stage fails for every watermarked video with 3+ appearances, i.e. longer than about 70 s (`presence: moments`). Introduced by the decoupled final stage (4619e6c, QA from 28 Nov 22:47). | `ec40ac1e` (3 min, 29 Nov 00:52 and its "Try again" 00:59) | Finalize, after the whole render and TTS | 6 m 37 s + 5 m 45 s of compute, about USD 0.24 + 0.30 (script 0.10, speech 0.08, render 0.12 per run), then refunded |
| B. The plan answer is cut off at the output limit by the model's own thinking (Sonnet 5.5, effort medium, 11,200 tokens for 2 min, 13,800 for 3 min) THREE times in a row, each call paid, then `ValueError: no JSON object in model output`. The retry loop asked again with the same limit. The spend was not even recorded on the video (a failed plan left `cost_usd` empty). | `b246d995` (2 min, 29 Nov, and its retry), `548df5a2` (3 min, 28 Nov), `b7aebce5` (2 min, 27 Nov, completed on the second attempt) | Plan, 4 m 18 s to 5 m 21 s | about USD 0.35-0.45 per failed attempt (3 x 11-14k output tokens at USD 10 per million, plus input), 4 failed attempts in 3 days |
| C. Bedrock read timeout (420 s) on a 12-minute plan | `2940b088` (25 Nov) | Plan, 5 m 29 s | small (one call) |
| D. `TypeError` in photo curation (`curate.curate` returned None) | `23b08887`, `e40df885` (27 Nov) | Plan, 14 s | none; fixed since (both videos completed on retry) |

Not causes (checked): no Lambda timeout, no out-of-memory and no throttling in 3 days (finalize max 181 s / 1.9 GB of 10 GB; render chunk max 399 s of 600 s; HD chunk 380 s;
beat 128 s; audio 24 s). `AccessDenied` failures of 24 Nov were an old IAM gap, long fixed. No idempotency duplicates seen. Every failure was refunded (`refunded: true`, all 13).

Latent risk found: finalize re-encodes the whole video once (4K 63 s with the watermark took 183 s). It scales with length, so a **4K watermarked video of about 3.3 minutes or more would hit
the 10-minute Lambda limit** (and 15 minutes, the Lambda maximum, at about 5 minutes). This round raises the limit to 15 minutes; the real fix (apply the mark per cached segment, in parallel)
is a decision for the owner (section 6).

Why retry did not help: "Try again" (`POST .../retry`) clears the working files, runs the plan, the TTS and the render from scratch and charges again. For cause A it failed the same way
(a deterministic bug), costing the full price twice. For B it re-ran the three paid calls.

## 2. Fixes of the causes

* A: `final_stage._max_tree` nests `max` as a balanced binary tree; the ffmpeg error now keeps its first lines (the old message kept only the echoed expression). **A watermark problem can no longer
  fail a video**: if the overlay fails, the final stage tries the same mark always visible and white only, and if that fails delivers the finished master without mark or closing card
  (`info.fallback` = `plain_mark` | `no_mark`, logged as `WATERMARK_OVERLAY_FAILED`). Tested with real ffmpeg on a 10-minute timeline with 45 appearances (`moments` and `always`).
* B: after an answer that is cut off, the next script call gets 1.5x the limit and effort `low` (never the same call again); the cost of a failed plan is written to the video.

## 3. Recovery design

Principle: nothing that exists is made again. Plan JSON, speech (content-hashed audio), render segments (content-hashed) and the timeline are all in S3 under `generation/v2/<video>/`;
the steps after the plan (`Beats`, `Timeline`, `Render`, `Finalize`) are idempotent and already skip what is cached. So **recovery = re-enter the tail at `Beats` with the stored plan**,
which costs only what is missing (usually nothing but the failed step).

### 3.1 Inside the pipeline (automatic, no person involved)
* Finalize gets one Step Functions retry (backoff); `Beats`/`Chunks`/`Audio` keep theirs.
* A `Catch` on `Beats`, `Timeline`, `Render` and `Finalize` no longer goes straight to `MarkFailed`. It goes to **`Recover`** (`engine/handlers/recover_handler.decide`): it counts
  `auto_recoveries` on the video (conditional write, at most `MAX_AUTO_RECOVERIES` = 2), refuses to loop on the same error twice (`last_error_sig`), and answers `again`. `again` runs
  `ReEnter` (`recover_handler.prep`: rebuilds the tail's input from the item and the stored plan, no model) and the tail again. Otherwise `MarkFailed`, as before.
* The failing step is recorded as `failed_stage`: `planning` (Plan), `producing` (Beats, Timeline, Render) or `finishing` (Finalize), and `failed_state`.
* The state machine timeout goes from 45 to 60 minutes (the loop needs room); finalize from 10 to 15 minutes.
* A safety net for executions that end without going through `MarkFailed` (timeout, abort by an operator): an EventBridge rule on Step Functions status changes calls
  `recover_handler.guard`, which marks the video FAILED and refunds it, only if the video is still "being made" and the ended execution is its current one.

### 3.2 User-triggered resume
`POST /users/{user}/videos/{video_id}/resume` (Cognito, no body, `X-Locale`), served by the launcher like retry/cancel.
* Only the owner, only `FAILED`, only when `resumable` (a stored plan, `failed_stage` is not `planning`... a plan that exists is enough), at most `MAX_RESUMES` = 3 per video.
* **Credits**: never charged. The failed attempt was refunded when it failed (`refunded` stays set, so a second failure refunds nothing twice), and a resume costs the customer nothing: the
  video that the platform failed to deliver is completed at our cost. (Alternative: re-hold the credits; see decisions.) Cost to us is recorded.
* A new execution `<id>[-r<retries>]-x<n>` starts with `{resume: true}`; its first state `Resume?` goes to `ReEnter` and then the same tail. Redrive of the failed execution was
  rejected: the failure ended in `V2MarkFailed` and a `Fail` state (the execution history ends in a state that already ran its side effects: status FAILED, refund), so a redrive would
  restart at the Fail state; and a new execution keeps the old history readable.
* The item goes `FAILED -> ASSETS_CREATION` by one conditional write (two taps: one wins; the other gets 200 `already running`); progress continues in the same card.
* Answers: `202 {"message": "resumed", video_id, status, resumes, failed_stage}`, `200 already running`, `409 not_failed | not_resumable | resume_limit`, `404 not_found`, `503 maintenance`.
* "Start over" (the existing retry route, charged like a new video) stays for what cannot be resumed (planning failures, resume limit reached).

### 3.3 Status and capabilities
`GET .../videos` and `GET .../videos/{id}` (409 body): a FAILED item carries `resumable: true|false`, `failed_stage`, `resumes_left`. `GET .../capabilities`:
`video_recovery: {"available": true, "max_resumes": 3}` (absent where the flag is off: apps then show only "Start over"/"Try again" as before).

Every card item also carries `title_or_preview` (the title, else `prompt_preview` stored at creation, else the first words of the prompt; never "Untitled video"), `charged` (false after a
refund; a resumed video is never charged again), and while not finished `requested_minutes` / `requested_aspect` for the length and shape chip.

### 3.4 Cost guard
Automatic recoveries at most 2 per attempt (and never twice on the same error); resumes at most 3 per video; `cost_usd` keeps its hard cap across resumes (`MAX_VIDEO_COST_USD`);
the video records `recovery_base_usd` / `recovery_base_render` (the cost when recovery first started), so the recovery cost is `cost_usd + c_render - those` on the same row.

## 4. Clients
Failed card: **"Try again from where it stopped"** (resume) when `resumable`, plus remove; **"Start over"** (retry route) only when it is not resumable or the resumes are used.
Calm wording, no technical terms: "Something went wrong while finishing your video. Nothing is lost: we can pick up from where it stopped."; progress continues in the same card.
iOS first (this round), Android and web follow the same contract.

## 5. Verification
See the end of this file (filled in after the QA run).

## 6. Decisions for the lead / owner
1. Resume is free for the customer (default) or re-holds the credits.
2. Prod: flag off until QA is accepted; prod must not be deployed from a commit without fix A (the watermark final stage is in the current branches).
3. 4K long videos: apply the mark per segment (parallel) instead of one finalize pass.

## 7. R257 (30 Nov): no hard stops
The automatic recovery of 3.1 now waits (30 s, 2 min, 8 min) between attempts, tries up to 3 times for a temporary failure, covers the Plan step, and stops at a cost guard; a terminal-by-repetition failure
offers "Edit and send again" instead of nothing; a continue after the same error is allowed again after a 15 minute cool-down. See `docs/NO_HARD_STOPS_2026-11-30.md`.
