# Long renders: what they cost, why finalize timed out, how long a video takes (R201, 29 Nov 2026)

Branch `long-render-finalize` (backend only, not deployed). QA, read-only AWS (Videos table, Step Functions history, CloudWatch Logs, S3 list, Lambda configuration), no paid or live call.
Video investigated: `59952656` on QA, the owner's phone video "Fox, Priya y Bruno: tres idiomas, una aventura" (12 minutes, cartoon, Spanish, 85 beats, 2160p, 24 credits).

## 0. Answers

| Question | Answer |
|---|---|
| Is this expected? | No, it is two bugs. (1) The finishing step cannot finish a 12-minute 4K video: it needs 24 to 34 minutes of compute in a function that is stopped at 15. It was never going to work. (2) The app says "About 8 min left" because the phone computes its own number from a fixed formula that knows neither the resolution nor the look and cannot go past its own end. |
| How long can a video take? | Measured on QA: 1 to 12 minutes at 1080p, 3 to 8 minutes of waiting. A 12-minute 4K cartoon: about 30 minutes (p50) and 40 (p90) once finalize is fixed: the render alone is 170 chunks, 32 at a time, 230 s each = 24 minutes. Section 6. |
| What does it cost behind the scenes? | This video: render USD 6.50 (not 13.00), plus USD 1.58 of models and speech, plus about USD 0.3 of the failed finishing attempts, plus about USD 0.3 for the new per-segment mark. The same video at 1080p: about USD 1.1 of render. The credits for the 4K one are USD 8.00 at most (Max monthly). Section 2. |
| Why 13.00? | The finalize step added the render's GB-seconds to the video every time it ran, and it ran twice (the Step Functions retry after the timeout): 2 x 6.50. Fixed: counted once per run. |
| Fix | The watermark is drawn per cached segment in parallel; finalize only concatenates (stream copy). Measured locally on synthetic 4K: the finalize function's work goes from 333 s to 16 s for the same video (20x). A finalize timeout is no longer retried and ends with failure code `FinalizeTimeout`. The server now says how long a video takes (`eta_*`). |

## 1. What happened to the video (Step Functions history)

| Execution | Start (UTC) | What happened |
|---|---|---|
| original | 11:46:53 | Plan 2 min 49 s, then Beats failed with `CostCapExceeded` ($1.50 cap, fixed by R198 in another branch); Recover, ReEnter, again; FAILED 11:51 |
| `-x1` | 12:03:25 | resume: the same `CostCapExceeded` at Beats; FAILED 12:04 |
| `-x2` | 12:27:58 | the same; FAILED 12:29 |
| `-x3` | 12:54:37 | the cap now allowed it (R198 deployed): Beats 13 s (cached), Timeline, **170 render chunks** 12:54:56 to 13:18:29 (23.5 min), then V2Finalize |
| `-x3` finalize 1 | 13:18:29 | `Sandbox.Timedout` after 900.00 s (3.5 GB of 10 GB used) |
| `-x3` finalize 2 | 13:33:36 | the Step Functions retry (`States.TaskFailed`, 1 attempt): `Sandbox.Timedout` again at 13:48:36 |
| `-x3` recovery | 13:48:37 | Catch -> Recover (`auto_recoveries` 1) -> ReEnter -> Beats, Timeline, Render again: **all 170 chunks cached** (`cached: true`, no GB-seconds), 1.5 minutes |
| `-x3` finalize 3 | 13:49:21 | killed by the state machine's 60-minute limit at 13:54:37 (`States.Timeout`); the Lambda itself kept running to its own 15-minute limit |
| end | 13:54:37 | execution guard marked the video `FAILED`, `failure_code = TIMED_OUT`, `failed_stage = producing`, already refunded; `resumes = 3` (the limit) |

Nothing was rendered twice: x0 to x2 never reached the render (they died at Beats), x3 rendered each chunk once (`cached: false` for all 170, no failed or retried chunk), and the recovery run found all 170 in S3 (370,781,120 bytes, 170 objects, `generation/v2/59952656.../segments/`). The RENDER_VERSION content-hash cache works.

## 2. Cost

### 2.1 Where c_render 13.00 comes from

`costs.add_render` is called at the top of `finalize_handler.handler` with the sum of `gbs` of the render segments in the event. The same event reaches finalize again after a retry, a recovery or a resume, so the same render was counted again (it had no idempotency).

| | GB-seconds | USD (x 0.0000166667) |
|---|---|---|
| 170 render chunks, `v2_render_chunk`, 10,240 MB, 39,017 s (CloudWatch REPORT: billed 39,064 s, 33 cold starts) | 390,119 (REPORT: 390,635) | **6.50** (REPORT: 6.51) |
| counted by finalize attempt 1 and by its retry (attempt 2) | 780,237.78 = `render_gbs` on the row | **13.00** = `c_render` |

Render chunk statistics (170 of them): duration p50 230 s, p90 294 s, max 330 s (limit 600); memory used p50 2.45 GB, max 2.54 GB of 10 GB; frames per chunk 94 to 166 (median 126, 21,630 in all); no failure. 54 s of compute per second of picture, 1.8 s per 4K frame. The 10 GB is bought for the CPU (6 vCPU), not the memory (see 6.4).

The other Lambdas of the `-x3` run (CloudWatch REPORT lines): `v2_beat` 85 invocations on 4,096 MB, 88 s billed, 352 GB-s (USD 0.006, cached: the speech and pictures were already made); `v2_timeline` 3,008 MB, 4 s (USD 0.0002); `v2_audio` 10,240 MB, 49 s, 486 GB-s (USD 0.008, 1.7 GB used); `v2_render_chunk_hd` not used (4K chunks are `big`). None of them is in `c_render`; together under USD 0.02. The finalize attempts (3 x 900 s x 10,240 MB = 27,000 GB-s = USD 0.45) are the only other compute worth a line.

Fixed: `add_render(video, gbs, token=...)` keeps the tokens already counted in a string set (`render_billed`) and adds nothing for the same token (the token is a hash of the sorted (segment key, gbs) pairs of the run, so an edit with other segments counts). "Try again" clears `render_billed` with the other cost fields. The finalize step also adds its own time (wall x memory, once per invocation) and the per-segment steps' time, so `c_render` now covers every compute step that succeeded (a function that timed out writes nothing: those 900 s are not in `c_render`; they cost USD 0.15 each).

**What the row should say**: `c_render` 6.50 (not 13.00). Failed finalize attempts (3 x 900 s x 10 GB) add about USD 0.45 of real spend that no field records.

### 2.2 USD per output minute by resolution and look (QA, completed videos with `c_render`, read-only)

49 videos have `c_render` (the field exists since 28 Nov; 43 at 1080p, 6 at 2160p, none at 720p). Per output minute of picture:

| Resolution | Look | n | minutes | c_render / min p50 | p90 | max |
|---|---|---|---|---|---|---|
| 1080p | whiteboard | 17 | 1 to 2 | 0.028 | 0.033 | 0.061 |
| 1080p | real (photos, clips) | 15 | 0.6 to 3 | 0.035 | 0.044 | 0.047 |
| 1080p | cartoon (presenter, vector scenes) | 11 | 1 to 2 | 0.089 | 0.111 | 0.114 |
| 1080p | all | 43 | 0.5 to 3 | 0.034 | 0.091 | 0.114 |
| 2160p | whiteboard | 3 | 0.5 to 3 | 0.233 | 0.242 | 0.244 |
| 2160p | real | 3 | 0.5 to 1.1 | 0.160 | 0.166 | 0.168 |
| 2160p | cartoon, 12 min (this video, counted once) | 1 | 12 | **0.542** | | |

4K is **4.6 times (real), 6.1 (cartoon) and 8.3 (whiteboard)** the render cost of 1080p per minute. It is linear in length, not superlinear: the 12-minute cartoon costs 0.542 per minute, below the 0.74 that the 1080p ratio of the cartoon look gives, there were no retries, no re-renders and no memory pressure. The cost is in the pixels (4K frames take 2.5 times longer to draw and encode, on a function with 2.5 times the memory price). The 6 minutes at 4K of c_render (USD 3.3) cost the same as 36 minutes at 1080p.

The same 12-minute video at 1080p: 12 x 0.089 = **USD 1.07 of render** (p90 1.34), on the 4,096 MB function, with 12 credits.

### 2.3 Revenue against cost

Credits: 1 credit per started minute, 4K doubles (docs/CREDITS.md): 12 minutes at 4K = 24 credits. A credit is USD 0.333 on Max monthly (39.99 / 120 credits; 24 credits = **USD 8.00**, as the lead computed), 0.278 on Max yearly (399.99 / 12 / 120), 0.50 on Pro monthly (14.99 / 30; Pro cannot make 12 minutes or 4K). docs/PLANS.md plans for USD 0.15 per credit of cost.

| 12 minutes, cartoon | Credits | Revenue (gross, Max monthly) | Models and speech (`cost_usd`) | Render | Finalize / mark | Cost | Margin |
|---|---|---|---|---|---|---|---|
| 4K, as it is | 24 | 8.00 (yearly 6.67; after a 15 to 30 % store fee 5.60 to 6.80) | 1.58 | 6.50 | about 0.3 | **about 8.4** | **about -0.4 gross, about -2 to -3 net** |
| 1080p | 12 | 4.00 | 1.58 | 1.07 | about 0.15 | about 2.8 | +1.2 gross (30 %) |

So a long 4K cartoon loses money even when it works, because 4K asks 2 times the credits for 4.6 to 8.3 times the render. The video under study was refunded and then resumed for free: its revenue is 0 and its cost so far about USD 8.5 (cost_usd 1.58 + 6.50 + the failed finalize attempts). `recovery_base_render` is 0, `recovery_base_usd` 1.49973 (the cost when the first resume started).

## 3. Finalize: what it does and why it cannot finish a long 4K video

`engine/handlers/finalize_handler.py` (10,240 MB, 8,192 MB `/tmp`, timeout 900 s with recovery, 600 s without):

1. adds the render's GB-seconds to the video (the bug above);
2. downloads the 170 segments (370 MB) and the mixed audio (the loudness normalisation, EBU R128 -14 LUFS, is done earlier by `v2_audio`: 24 s);
3. `media.mux_final`: concat with stream copy and the audio into an MP4 (half a second for a minute of video);
4. the watermark pass, `final_stage.export` (docs/WATERMARK_DECOUPLED_2026-11-28.md), **one ffmpeg pass over the whole master**: `sample_brightness` decodes every frame of the 4K master to measure the brightness under the mark, then `draw_mark` decodes it again, overlays the lockup and **re-encodes every frame** (libx264 veryfast, CRF 21, maxrate 24 Mbit/s, all threads); then the 2.4 s closing card is rendered and the audio padded;
5. the first-video gate (only a person's first video), a 3-frame GIF, the upload (2 GB at most), the Videos row.

Steps 1 to 3 and 5 take seconds. Step 4 is the cost, and it grows with the picture: nothing in it can be skipped for `presence: always` (this video) because every frame carries the mark.

### 3.1 Measured on QA (CloudWatch REPORT lines of `v2_finalize`, matched to the videos by time)

| Video | Picture | Finalize | Seconds per second of picture | Memory used |
|---|---|---|---|---|
| 4K, 32 s | 32 s | 77 s | 2.4 | 1.9 GB |
| 4K, 63 s (three videos) | 63 s | 122 s, 176 s, 181 s | 1.9 to 2.9 | 1.9 to 2.0 GB |
| **4K, 183 s (the longest 4K that ever completed)** | 183 s | **360 s** | **1.97** | 3.3 GB |
| 1080p, 63 to 64 s | 64 s | 39 to 81 s | 0.6 to 1.3 | 0.7 to 1.2 GB |
| 1080p, 123 s | 123 s | 74, 91, 144, 172 s | 0.6 to 1.4 | 0.7 to 0.85 GB |
| 1080p, 183 s | 183 s | 170 s | 0.93 | 1.1 GB |
| 1080p, 12 minutes, before the decoupled mark (25 Nov) | 721 s | 8 to 12 s | 0.01 | 0.5 to 0.7 GB |

Seconds per second is flat: finalize is linear in the length. For 721 s: **4K 1,420 s to 2,070 s (24 to 34 minutes)** against a 900 s limit: it needs at least 1.6 times the speed even at the best measured ratio. This video's finalize ran 900.00 s and was cut at 3.5 GB: it was about 45 to 60 % done. It can never finish. A 12-minute **1080p** video with the mark is 670 to 1,010 s: **also at risk** (none has been made since the mark was decoupled on 28 Nov). Longest 4K that works today: about 6 minutes at the best ratio, about 3 at the worst.

Retry policy in the machine (before this work): `invoke()` adds 3 attempts for `Lambda.ServiceException`, `Lambda.AWSLambdaException`, `Lambda.SdkClientException`, `Lambda.TooManyRequestsException`; with recovery, `States.TaskFailed` 1 more attempt after 5 s (this caught `Sandbox.Timedout`); then Catch -> Recover (at most 2 per video, never twice on the same error signature) -> ReEnter -> the tail again. One 15-minute timeout therefore became 2 attempts (30 minutes, 18,000 GB-s = USD 0.30) and a recovery whose finalize was killed by the 60-minute execution limit: a deterministic timeout repeated until the state machine ended.

## 4. The fix

### 4.1 Design (deterministic, no quality loss, no change of resolution or bitrate)

The watermark is the only reason finalize re-encodes. It is now drawn **per cached render segment, in parallel**, by the render functions that already exist (the event carries `op`; no new Lambda, no new resource: 491 of 500 is untouched). For a video with a watermark whose final stage would take about 100 s or more in one function (`seconds x pixels / 1080p >= 100`: 4K from 25 s, 1080p from 100 s; `MARK_FANOUT_WORK`, `MARK_FANOUT=0` turns it off), the timeline step sets `mark_fanout: true` and the machine runs, between Render and Finalize:

```
Render -> MarkFanOut? --no--> Finalize                      (every short video: exactly as before)
              | yes
              v
  MarkProbe (Map, one Lambda per segment: the brightness under the mark, decode only, 0.6 s each locally)
  -> MarkPlan (one step: joins the samples, works out the ink schedule exactly as the whole-master pass did, stores mark_plan_r1_<hash>.json)
  -> MarkSegments (Map, one Lambda per segment: re-encode the segment with the lockup drawn on it; a segment where no mark shows is NOT touched)
  -> Finalize (concatenate with stream copy, mux the audio, add the closing card: no video frame is encoded here except the 2.4 s card)
Any failure of the three -> MarkSkipped -> Finalize without the mark (never a lost video, as final_stage's own last fallback)
```

* `engine/segment_mark.py`: the pure parts (spans from `plan_chunks`, which brightness sample belongs to which segment, the plan, the expression shifted to the segment's clock, the ffmpeg command, the concatenation and the card). `engine/handlers/mark_ops.py`: the three steps, called from `render_chunk_handler.handler` when the event has `op`.
* Segments are independent MPEG-TS units that start on an IDR frame at timestamp 0, so marked and unmarked segments concatenate with `-c copy`. The marked segment uses the same x264 settings and the same alpha and ink expressions as the whole-master pass, with the time `T` replaced by `(T + segment start)`.
* The ink schedule needs the whole video (hysteresis between scene pieces), so it is computed once from every segment's samples (`MarkPlan`); the plan is the same as the single pass gives (test: same start colour and same flips).
* A segment is cached by content: `marked/<plan hash>_<k>.ts`. A resume finds the marked segments and draws nothing again.
* Presence `moments` (the iOS default): segments with no visible appearance are not re-encoded at all: no extra compute and no generation loss (11 of 15 segments in the benchmark below).
* The Mark steps run on the HD render function (4,096 MB) when it exists; the state stays under the 256 KB limit (the samples travel as integers: about 15 KB for 12 minutes).
* `c_render` counts the probe, plan and mark steps (they report `gbs` like a chunk).

### 4.2 Measured locally (real ffmpeg, synthetic 4K, this Mac under load: another process held about 5 cores)

Synthetic 2160p masters from `testsrc2` (a hard picture: moving detail everywhere, harder than cartoon frames), segments encoded with the production settings, `presence: moments`, ink on, closing card on:

| 60 s of 4K, 15 segments | Old (one pass in the finalize function) | New |
|---|---|---|
| finalize function | 333.5 s = **5.6 s per second of picture** (mux 0.5 s + `export` 333.0 s) | **16.2 s** (concat, mux, card) |
| probes | (inside the 333 s) | 10.1 s in all, 0.8 s the longest |
| marks | (inside the 333 s) | 149.6 s in all over 4 of 15 segments (11 skipped), 44 s the longest |
| critical path with one Lambda per segment | 333.5 s | **61.0 s** |
| ratio | | **20.6 x less work in the finalize function, 5.5 x shorter wall clock**, 1.9 x less total compute |

Both give the same video (61.96 s against 61.96 s here, the same frames, the same mark and the same ink flips; the tests below compare the pictures).

The case of the video under study, `presence: always` (every segment is marked), on 16 s of 4K in 4 segments, a quieter machine (the same code, back to back):

| 16 s of 4K, 4 segments, every one marked | Old | New |
|---|---|---|
| finalize function | 52.9 s = **3.3 s per second of picture** (the same ratio as QA's 1.9 to 2.9) | **7.9 s** (almost all of it the 2.4 s closing card at 4K; concat and mux are under 2 s) |
| probes / marks | (inside the 52.9 s) | 1.4 s in all / 47.2 s in all (15.2 s the longest) |
| total compute | 52.9 s | 56.6 s (**the same cost**: the work is cut, not added) |
| critical path | 52.9 s | **23.6 s** with 4 Lambdas; it does not grow with the length: 170 segments on 32 at a time is 6 waves of about 20 to 40 s |
| ratio | | **6.7 x less in the finalize function**, 2.2 x shorter wall clock with 4 segments (more with more) |


Scaled to the video under study (170 segments, `presence: always`, so all of them are marked): probes 170 x about 1 s, marks 170 x about 20 to 40 s on the 4 GB function, 32 at a time: **about 3 to 4 minutes, then a finalize of about 1 minute** (download 370 MB, copy, upload): instead of 15 minutes that did not end.

### 4.3 Retry policy and the new failure code

* `Sandbox.Timedout` on Finalize: **`MaxAttempts: 0`** (listed before the `States.TaskFailed` retrier) and a Catch **first in the list** that goes to `V2FinalizeTimedOut` (`EditFinalizeTimedOut` for edits), a Pass that sets `error.Error = "FinalizeTimeout"`, `failed_stage = finishing`, `failed_state = Finalize`, then MarkFailed (refund). It does not go to Recover: a deterministic time limit repeats. Other finalize failures keep the old policy (one retry, then Recover).
* **New failure code: `FinalizeTimeout`.** For R199 (`common/failure_kinds.py` is not on this base; I did not touch it): in the code table it should be `Entry(RESUME_OK, "fail.continue", after=2)` (one resume is useful after this fix is deployed, a second one is not) or `TERMINAL` until the fix is live. The recovery signature rule already refuses the same error twice.
* Tests: `tests/test_long_render_finalize.py` (state machine definitions of the generate and edit workflows with and without recovery) and the two assertions in `tests/test_video_recovery.py` that listed the Finalize catch.

### 4.4 What was not done

* No change of resolution, bitrate, preset or CRF. The per-segment marked frames are encoded with the same settings as before.
* The segment-level mark does not replace the whole-master pass for short videos (they go straight to Finalize). Those stay on the proven path.
* The render phase itself is untouched: 24 minutes for 12 minutes of 4K (6.1 below).
* The finalize function keeps 10 GB; with the per-segment path it needs under 4 GB (a later saving, about USD 0.1 a long video).

## 5. This execution and what the lead should do

* It is already over: `-x3` ended `TIMED_OUT` at 13:54:37 and the video is `FAILED` with `failure_code = TIMED_OUT`, `failed_stage = producing`, `refunded: true`, `resumes: 3`. (The prediction was exactly this: finalize 1 and 2 timed out at 13:33:31 and 13:48:36, a recovery ran finalize 3 at 13:49:21, the 60-minute limit ended it.) Nothing to stop.
* After this branch is deployed to QA, **a resume can succeed**: the plan is stored, the 170 render segments are cached in S3 (370 MB), the audio mix is stored; the resume re-enters at Beats (cached), Timeline, Render (170 cached chunks, about 1.5 minutes, no GB-seconds), then the new Probe, Plan, Mark (about 3 to 4 minutes), Finalize (about 1 minute). Expected spend of the resume: about USD 0.3 (mark steps) plus about USD 0.05 (cached chunk checks), no new render, no credits. About 6 to 8 minutes in all.
* The resume route will answer 409 `resume_limit` (`resumes = 3`, `MAX_VIDEO_RESUMES = 3`). Lowering `resumes` to 2 on that one row (a conditional DynamoDB update by the lead) lets the app's "Continue" button work; or start the resume execution `59952656-488b-5f0e-a97c-b7981caaf9bc-x4` through the same path the route uses. Segments are kept as working files for 7 days (the bucket lifecycle on `working` objects): resume within that time. Also: the row still shows `c_render` 13.00399 and `render_gbs` 780,237.78: correct it to 6.50 and 390,119 (the lead's call; the code no longer writes that).
* For any video that fails with `FinalizeTimeout` after deploy: it is a bug (the mark steps or finalize), not a retry candidate; look at `MarkSkipped` in the execution first.

## 6. Time honesty

### 6.1 Where "About 8 min left" comes from

The number is computed **on the client**, not by the server: `MakingProgress.minutesLeft` (iOS, `UploadJourney.swift`) from `ProgressEstimator.expectedSeconds` (`Library.swift`): `voiceAndVisuals 25 + 18 x minutes` and `rendering 30 + 35 x minutes` seconds, minus the time since the app saw the stage change, summed over the stages still to come. It knows neither the resolution nor the look, it restarts when the app is reopened, and it can never say more than its own total. For 12 minutes: 6 + 18 + (25 + 216) + (30 + 420) = 715 s = about 12 minutes in all, whatever the resolution; once the app has seen the "rendering" stage for longer than its expected 450 s there is nothing left to subtract, and a stage change restarts the clock (the "About 8 min left" on the owner's phone is that formula with the clock restarted by a reopened app or a stage change). The web (`eta_seconds` in `frontend/src/lib/videos.ts`) reads a server field that **no backend code wrote**: it is always empty. `making_step = finish` ("Adding the finishing touches", `making_progress.finishing`) is written when finalize starts, and "Scene 85 of 85" when the last beat's voice and picture are done: both are true at minute 25 of this video, which then needs 25 more.

### 6.2 Measured wall times (Step Functions, 315 completed videos on QA, plan to file)

| Minutes asked | Resolution | n | p50 | p90 | max |
|---|---|---|---|---|---|
| 1 or less | 720p / 1080p (older rows have no `resolution`) | 201 | 203 s | 305 s | 495 s |
| 1 or less | 2160p | 8 | 254 s | 392 s | 455 s |
| 2 to 3 | 720p / 1080p | 79 | 237 s | 340 s | 557 s |
| 2 to 3 | 2160p | 7 | 230 s | 513 s | 791 s (the only 3-minute whiteboard) |
| 4 to 6 | 720p / 1080p | 13 | 243 s | 343 s | 448 s |
| 7 to 13 (12 min) | 1080p (all before the decoupled mark, 25 Nov) | 7 | 350 s | 419 s | 448 s |
| 12 | 2160p cartoon | 1 | not finished (24 min of render + finalize) | | |

By look, 2 to 3 minutes, 1080p: whiteboard 436 s (p90 686), real 376 (515), cartoon 278 (333). A 720p video: 224 s at one minute.

### 6.3 The server's estimate (`common/eta.py`, deterministic, no I/O)

p50 = 190 s + 13.5 s per minute (planning, voices, pictures, stitch; fits the 1080p medians: 203 s at 1 minute, 230 at 3, 257 at 5, 352 at 12) + for 4K the render waves, `ceil(14.2 chunks per minute x minutes / 32) x median chunk seconds` (cartoon 230, real 150, whiteboard 100, unknown 150) + for a long watermarked video the per-segment mark and concatenation, 30 s + 3 s per minute. p90 = 1.4 x p50 (1.3 x from 10 minutes up).

| Video | p50 | p90 | Shown to the person |
|---|---|---|---|
| 1 min, 1080p | 3 min 24 s | 4 min 45 s | nothing extra |
| 3 min, 1080p | 4 min 30 s | 6 min 17 s | nothing extra |
| 12 min, 1080p, cartoon | 6 min 58 s | 9 min 45 s | nothing extra (not long) |
| 3 min, 4K whiteboard | 7 min 50 s | 10 min 57 s | nothing extra |
| 6 min, 4K cartoon | 16 min 49 s | 21 min 52 s | long: "about 15 to 25 minutes" |
| **12 min, 4K cartoon** | **29 min 58 s** | **38 min 57 s** | **"about 30 to 40 minutes"** |

A video is "long" when its p50 is 10 minutes or more. Numbers returned on every video that is being made (`GET /videos`, `GET /videos/{id}`): 

| Field | Meaning |
|---|---|
| `eta_seconds_p50`, `eta_seconds_p90` | the whole run from `created_at`: half of such videos are ready by the first, nine in ten by the second |
| `eta_seconds` | what is left at the median (at least 60); after the median, what is left to the p90; **`null` once past the p90** |
| `eta_overrun` | `true` past the p90: say "taking longer than usual, still working", never a made-up number |
| `eta_long` | `true` when the median is 10 minutes or more |
| `eta_note` | the sentence below, in the app's language (`X-Locale`) when `eta_long` |

Wording (the range is the median rounded to 5 minutes and the p90 rounded up to 5):

* en: "This is a long video: about 30 to 40 minutes. You can leave: we will tell you when it is ready."
* es: "Este es un video largo: tardará entre 30 y 40 minutos. Puedes salir: te avisaremos cuando esté listo."
* overrun (client text, not in the API yet): en "This is taking longer than usual. It is still working; we will tell you when it is ready." / es "Está tardando más de lo normal. Sigue trabajando; te avisaremos cuando esté listo."

The apps keep their formula until a client round reads these fields; the web already reads `eta_seconds`. At creation (before the request exists) the same `estimate(minutes, resolution, look)` can be shown from a table published in `GET /capabilities` (not done: no client reads it yet); until then the Create screen can say the sentence for 4K and more than 6 minutes.

### 6.4 Guardrail options for the owner (not enforced)

Measured justification: a 4K video costs 4.6 to 8.3 times the render of 1080p for 2 times the credits, and its waiting time is dominated by render waves (32 chunks at a time, 14.2 chunks per minute of picture).

| Option | Effect | Measured basis |
|---|---|---|
| A. Maximum minutes at 4K (for example 6) | 4K stays under about 15 minutes of waiting and USD 3.3 of render | 6 min 4K cartoon: 17 min p50, render about 0.54 x 6 = USD 3.3 |
| B. Auto-downgrade to 1080p above N minutes (for example over 6), said at creation | a 12-minute video: 7 minutes and USD 1.1 instead of 30 minutes and USD 6.5 | 1080p: 0.089 per minute of cartoon |
| C. Price 4K by its cost: 3 or 4 credits per minute from the 6th minute (or 4K x 3) | margin of a 12-minute 4K goes from -0.4 to +4 | credits 24 = 8.00 against cost 8.4 |
| D. Raise `renderConcurrency` from 32 to 40 (the inline Map maximum) | the 12-minute 4K render drops from 24 to about 19 minutes | 170 chunks / 32 = 5.3 waves |
| E. Test 4K chunks on 6,144 MB instead of 10,240 | up to 40 % less render compute if the time per chunk holds (they use 2.5 GB of memory and about 1.4 busy cores) | one real 12-minute run, USD 1 to 4: needs the lead's approval of spend |
| F. Show the sentence above at creation for every video whose p50 is 10 minutes or more | honesty without a limit | section 6.3 |

Recommended without further data: F always; B or A together with C before 4K is sold for long videos; D and E measured once.

## 7. Verification

* `tests/test_long_render_finalize.py`: idempotent `c_render` (same token once, a different run counts, order of the results does not matter), the measured 6.50 / 13.00, every brightness sample belongs to exactly one segment (three segmentations), the time shift moves the expression to the segment's clock (checked against the Python envelope), which segments show the mark, the fan-out threshold, **real ffmpeg: the per-segment video equals the whole-master video** (same duration with the card, the same number of frames, the same probe, the same picture within re-encoding noise, the mark where it should be, unmarked segments untouched), the ink schedule from all segments equals the whole-master schedule, the handlers with a fake S3 (probe, plan, mark, cached re-run, finalize with the card, billing token), a failed mark still delivers the video without it and without the whole-master pass, the state machine of the generate and edit workflows (finalize timeout not retried and caught first, the fan-out states, the catches, no new resource), the ETA estimate against the measurements and its card fields.
* Existing suites touched: `tests/test_video_recovery.py` (state machine), `tests/test_watermark_decoupled.py` (the allowed list of readers of the watermark gets `segment_mark.py`), `tests/test_cost_levers.py`, `tests/test_hd_render_cdk.py`.
* Evidence: `test-evidence/` (by `r201-long-render`), manual record of the local benchmark (no paid call: USD 0.00 spent).
* Spend: zero live or paid calls. AWS access was read-only (DynamoDB scan and get with projection, S3 list, CloudWatch Logs filter, Step Functions history, Lambda configuration of `v2_finalize` for the bucket name).

## 8. Deploy notes and risks

* Deploy order: the backend stack carries everything (Lambda code, state machines). No new resource; the state machine definition grows by states only.
* Risk: the first long videos go through code that only unit tests and a local benchmark exercised. The first deployed run should be the resume of this video (about USD 0.35, no credits); watch `MarkProbe`, `MarkPlan`, `MarkSegments` in its history. `MARK_FANOUT=0` in the finalize and timeline functions' environment returns every video to the old single pass.
* A mark failure delivers the video without the mark and the closing card (logged as `MARK_FANOUT_FAILED`); the Free plan's forced mark would then be missing: look for that log after the first deploy.
* Found while testing: `final_stage` (and now `segment_mark`) pass the filter graph with `-filter_complex_script`, which ffmpeg 8 removed (a newer `imageio-ffmpeg` wheel failed every watermark test with "Unrecognized option"; the bundled ffmpeg 7.1 of the current layer is fine). Do not upgrade the layer's ffmpeg to 8 without moving to `-/filter_complex`.
* Tests that synthesize the stack need `aws-cdk-lib` with `aws_s3vectors` (2.200 or later); the old copy in the system Python cannot import `catalog.py`. The `off` case of `tests/test_video_recovery.py` also needed `firstVideoPolicy=0` (the first-video policy now requires recovery): fixed in that fixture.
