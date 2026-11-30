# The time calculator (R259, 30 Nov 2026)

Owner: "Time for completion. Again, not real at all, not actual. We need to understand how to properly calculate estimated time for completion based on the number of photos, the length of the videos,
etc., the known latency of the LLMs, etc. So we also need a calculator for estimated time for completion."

The screenshot: a 5-minute 4K cartoon created 14 minutes ago said "About 4 min left" at "Scene 41 of 41 - Putting the scenes together"; a 1-minute video 14 minutes old said "About 2 min left".
Both numbers were counted down **on the phone** from one fixed formula that knows neither the resolution nor the look and never looks at what the run is doing.

Status: BUILT, NOT DEPLOYED (branch `eta-calculator`). Spend: USD 0 (read-only Step Functions and DynamoDB reads on QA; no model call, no render).

Files: `backend/lambdas/common/eta.py` (the model and the live time left), `eta_fit.py` (the fit), `eta_cal.py` (the self-calibration), `backend/scripts/eta_calibration.py` (measure and fit),
`docs/fixtures/eta/` (the anonymised table and the fit), `backend/tests/test_eta_r259.py` (36 tests).

## 1. What was measured

`python backend/scripts/eta_calibration.py collect --stage qa --days 14 --out docs/fixtures/eta/qa_runs.json` reads, **read only**, the Step Functions history of `generate_video_workflow_v2` (every top-level
state with its times, every render chunk and every scene task, peak parallelism) and the facts of the matching video rows (minutes asked, resolution, look, photos, clips, scenes, chunks, whether it had a
watermark pass). One row per completed video, **no ids, prompts, titles or media names** (a test pins that). `fit` then fits the model and prints the error table.

Data on QA (21 to 30 Nov 2026, everything the 90-day history holds): 389 executions, 350 completed runs, 342 usable (8 left out: rejected prompts, resumed runs, stuck-and-rescued runs over 50 minutes).

| Where the data is | runs |
|---|---|
| 1080p, default/real look | 265 (170 of them 1 minute or less; 72 of 2-3 min; 14 of 4-6 min; 9 of 7+ min) |
| 1080p cartoon | 27 (22 of <=1 min; 4 of 2-3; **1 of 12 min**) |
| 1080p whiteboard | 25 (23 of <=1 min; **2** of 2-6 min) |
| 4K (all looks) | 18 (11 photo stories, **5 cartoon, 2 whiteboard**) |
| 720p | 7 |
| with a watermark pass (long, marked) | 10 |
| with photos from the request / with clips | 13 / 12 (the row only records the request for 163 of 350) |
| with long videos to understand (digest, cut) | **7** |

Thin, and said plainly: everything 4K except photo stories, whiteboard above 1 minute, anything above 6 minutes, every run with long videos (7, whose lengths the row does not record), the watermark pass (10),
free-plan and Max-plan differences (all QA runs are test accounts), and **load**: all of this is one account on a quiet stage, so queueing behind other people's renders is not in the numbers.

## 2. The formula (every number is a knob in `common/eta.py`, fitted on the table above)

A video is five phases in a row; total = sum of the phases x `total_adjust` (1.061: the median run is 6 % longer than its parts). Each phase is `fixed + rate x driver`, nothing else.

| Phase | What happens | Formula (seconds) | Fitted numbers | n |
|---|---|---|---|---|
| understand | Create until the plan starts: long videos are watched (digest), clips and photos made ready | longest of: clips `ceil(n/concurrency) x 15`, photos `15 + 0.14 x n`, each long source `60 + 10 x its minutes` (max 480; 5 if cached), floor 3 | the quote's constants of R243/R247/R251/R254 (M for a clip and for 10 to 16 min sources, E above) | 7 |
| plan | the script | `plan_a[look] + plan_b[look] x minutes` | default/real 20.1 + 6.13; cartoon 18.3 + 10.99; whiteboard 12.7 + 60.15 | 283 / 32 / 27 |
| scenes | the cut of the moments (long videos only: 13.5 s) and the voices and pictures of every scene | `3.9 + 0.51 x scenes` (+13.5 when long videos are used); scenes = `1.1 + 4.62 x minutes` until the plan says | scenes per minute 4.62 | 337 / 5 |
| render | the timeline, the picture chunks, the watermark pass | `2.4 + 53.5 + 0.97 x waves x chunk_s(resolution, look) + mark`; waves = `ceil(chunks / 32)`; chunks = `ceil(minutes x chunks_per_min)`; mark = `14 + 2.59 x minutes x px` when marked and `seconds x px >= 100` | chunks per minute and seconds per chunk below; a 4K picture is never quicker than the same video in HD | 342 / 10 |
| finish | stitching, cover, preview | `1.6 + 1.94 x minutes x px` (px = 4 for 4K, else 1) | | 342 |

Chunks per minute / seconds per chunk (`cpm`, `chunk_s`):

| bucket | chunks per minute | seconds per chunk (median) | n |
|---|---|---|---|
| 720p/1080p, default or real | 3.9 | 104 | 272 |
| 720p/1080p cartoon | 13.8 | 107 | 27 |
| 720p/1080p whiteboard | 4.0 | 105 | 25 |
| 4K default or real | 12.5 | 68 | 11 |
| 4K cartoon | 14.2 | 234 | 5 |
| 4K whiteboard | 12.6 | 70 | 2 |

**low / expected / high** are p20 / p50 / p90. Method: for every measured run the actual divided by the predicted seconds (a phase of a few seconds is judged against 30 s, so 8 s that take 60 s is a 2x, not a
7x); the p20 and p90 of those ratios, per phase (`bands`) and for the total by size of run (`total_bands`: short under 300 s 0.79 / 1.51, mid under 600 s 0.75 / 1.75, long 0.80 / 1.40 kept from the first
version, only 3 runs). The total's band is **not** the sum of the phases' bands (that would be far too wide). The understand phase has its own band (0.7 / 1.7: the quote's 503 s over 296 s, E).

### "Why about 12 minutes?" (`eta.explain`, the same numbers a screen can show)

5-minute 4K cartoon, watermarked (the screenshot's video):

| Phase | Line | Expected |
|---|---|---|
| understand | nothing attached | 3 s |
| plan | 18.3 + 10.99 x 5 min | 77 s |
| scenes | 3.9 + 0.51 x 24 scenes | 17 s |
| render | 2.4 + 53.5 + 0.97 x **3 waves** (71 chunks, 32 at a time) x 234 s + watermark pass 66 s | 840 s |
| finish | 1.6 + 1.94 x 5 min x 4 | 42 s |
| **total** | p20 782 s, **p50 978 s (16 min)**, p90 1371 s (23 min) | measured: 921 and 986 s |

1-minute 1080p: plan 27 + scenes 7 + render 164 (one wave of 104 s) + finish 4 = **205 s (p20 162, p90 315)**; measured median 206, p90 310.
12-minute 1080p cartoon: 166 chunks = 6 waves of 107 s: **978 s** (measured 1040). The old formula said "under 10 minutes" for it.
1 minute with 23 clips and 79 photos: **277 s** (quote); measured 281 s. 2 minutes with two long library videos (10 and 16 min): p20 363, **expected 487**, p90 812; measured 340 to 467 (the digest term overstates by
about 40 % on the two points we have: left alone, it belongs to R251/R254, and 7 runs are too few to refit it).

## 3. How right is it (342 measured runs, the fixture the tests check)

Judged on the five phases after Create, with the scenes and chunks **estimated from the minutes** as at Create (the quote's situation; the live time left uses the real counts):

| | in-sample | 5-fold out-of-sample |
|---|---|---|
| median absolute error | **21.7 %** | 21.6 % |
| within 20 % / within 35 % | 46 % / 74 % | 47 % / 75 % |
| actual below the **high** bound (p90) | **90.1 %** | 89.8 % |
| actual above the **low** bound (p20) | 80.4 % | 80.4 % |
| bias (median predicted / actual) | 0.999 | 1.00 |

Honest reading: the **target was a median error within 20 %; it is 21.7 %**, not met. The high bound holds nine times in ten and there is no bias, but a single short video is only predictable to about a fifth: the
same 1-minute 1080p video runs from 150 to 310 s depending on how long the render chunks take (36 to 320 s each, median 104), which nothing known before the run explains (queueing, cold starts). Per bucket:

| Resolution | Look | Length | n | predicted p50 | actual p50 | actual p90 | predicted high | median error | actual <= high |
|---|---|---|---|---|---|---|---|---|---|
| 1080p | default | <=1 min | 170 | 202 s | 206 s | 310 s | 310 s | 22 % | 90 % |
| 1080p | default | 2-3 min | 72 | 224 s | 227 s | 342 s | 343 s | 26 % | 88 % |
| 1080p | default | 4-6 min | 14 | 246 s | 250 s | 346 s | 376 s | 22 % | 93 % |
| 1080p | default | 7+ min | 9 | 428 s | 366 s | 964 s | 758 s | 29 % | **78 %** |
| 1080p | cartoon | <=1 min | 22 | 205 s | 205 s | 269 s | 313 s | 18 % | 91 % |
| 1080p | cartoon | 2-3 min / 7+ min | 4 / 1 (thin) | 296 / 975 s | 302 / 1040 s | | | 23 % / 6 % | 100 % |
| 1080p | whiteboard | <=1 min | 23 | 235 s | 207 s | 291 s | 360 s | 18 % | 100 % |
| 1080p | whiteboard | 2-6 min | 2 (thin) | 319 / 522 s | 274 / 448 s | | | 16 % | 100 % |
| 4K | default | <=1 min | 6 (thin) | 220 s | 228 s | 410 s | 336 s | 20 % | **67 %** |
| 4K | default | 2-3 min | 5 (thin) | 274 s | 204 s | 289 s | 420 s | 19 % | 100 % |
| 4K | cartoon | 4-6 min | 2 (thin) | 975 s | 953 s | 979 s | 1366 s | 3 % | 100 % |
| 4K | cartoon | <=3 min | 3 (thin) | 369 to 402 s | 236 to 405 s | | | 37 to 70 % | 100 % |
| 4K | whiteboard | <=3 min | 2 (thin) | 284 / 488 s | 286 / 791 s | | | 1 % / 38 % | 100 % |
| 720p | default | <=1 min | 7 (thin) | 197 s | 224 s | 307 s | 301 s | 32 % | 86 % |

Where it does not hold: runs of 7 minutes and more (the 11-29 12-minute runs took 950 to 1022 s with a watermark pass and chunks of 138 s, twice the 11-25 runs of 350 s: 9 runs, a bimodal bucket), short 4K
photo stories (their chunks vary most), and whiteboard (the plan alone is 20 to 315 s). The 4-6 minute 4K cartoon, the case of the screenshot, is within 3 % (two runs).

## 4. The live time left (what fixes "About 4 min left" after 14 minutes)

`eta.live(item, now)` is recomputed **on the server for every poll** of `GET /videos` and `GET /videos/{id}` from what the row says really happened. Nothing counts down on the phone.

* **Where the row says it is.** `making_plan` + `making_done` (scenes done of all), `making_rn` + `making_rd` (render chunks stored of all), `making_step`/`making_f0` (the last step), `understand_phase`
  (long videos watched of all), `status`. Stamps (new, see 5): `making_p0` (plan began), `making_p1` (plan stored), `making_last` (latest scene stored), `making_rt` (latest chunk stored), `making_f0`.
  A row without stamps (older, or the instant before the first) follows the clock alone.
* **left = current phase's remainder + every later phase at its expected time.** Finished phases count 0. The current phase's remainder is: its expected time minus the time spent in it; once scenes or chunks are
  done, from them: scenes 50/50 between the model and the pace so far; render chunks as **whole waves** left (`R chunks, 32 at a time`, halfway between whole waves and the share of one wave) less the time the
  current wave has run, then the watermark pass. A render with no chunk stored yet is on the model's own clock.
* **Never a stale number.** A phase that already took longer than expected (and nothing measures it) gets `20 s + 35 % of the overrun`, growing with the overrun, continuous where the expectation ends.
  While work remains the answer is never below 30 s (20 s inside a phase, 10 s in the last step).
* **late**: the run is older than its high bound (+20 s), or a phase with no progress to measure is older than its own high bound + 45 s. The number is then a fresh remainder from real progress; the line says
  "Taking longer than usual: about N min left", and a late run never says "Almost done".
* **stalled**: nothing has moved (no scene stored, no chunk stored, the phase's own stamp) for longer than the phase's p99 = `max(120 s, 2 x the phase's high bound)` (render: 2 x the slowest chunk time).
  The line is "Taking longer than usual" with no number. R257's recovery can read `stalled` later; nothing acts on it here.
* **bands**: `left_s.low/high` narrow as the work is done (the deviation scales with the square root of the share left, never under 40 %).
* **No jitter** (`round_left`): up to 2 minutes "Almost done"; then whole minutes rounded **up** (it never says 0); in 5-minute steps above 20. The number may rise when reality says so (a slow wave); a steady run
  only steps down (a test pins it).

### The two screenshot videos at minute 0, 5, 10 and 14 (simulated runs: the same row stamps the pipeline now writes)

A. 5-minute 4K cartoon, 41 scenes, watermarked; run as measured (plan to 90 s, scenes to 104 s, three render waves done at 338, 572 and 806 s, watermark pass to 872 s, done at 920 s):

| Minute | Phase | The server says | Truth (left) | What the old app said |
|---|---|---|---|---|
| 0 | starting | "About 17 min left" (980 s; p20 13 min, p90 23 min) | 15.3 min | about 4 min |
| 5 | render, 0 of 71 chunks | "About 12 min left" (683 s) | 10.3 min | about 4 min |
| 10 | render, 64 of 71 chunks (last wave) | "About 6 min left" (307 s) | 5.3 min | about 4 min |
| 14 | render, 71 of 71 (watermark pass) | "Almost done" (74 s) | 1.3 min | "About 4 min left" |

B. 1-minute 1080p (the second card; what really held it for 14 minutes is not in the data, so three cases): normal run: minute 0 "About 4 min left" (207 s), minute 2 "Almost done", done at 3.4 min.
If its render never finishes: minute 5 "Almost done" (still inside its band: 300 s against an expected 205 s), **minute 10 "Taking longer than usual" (stalled and late), minute 14 the same**: never "About 2 min left".
If it is slow but moving (2 of 4 chunks at minute 10): "Taking longer than usual".

## 5. Stamps and the self-calibration

New stamps, written by the existing steps with one conditional update each, never raising (the Making status pattern; removed when the video completes, `making.ATTRS`):
`begin()` sets `making_p0`; `plan_attributes()` adds `making_p1` to the plan's own status write; `mark_done()` sets `making_last` in the same update that adds the scene; `finishing()` sets `making_f0`;
the **timeline step** calls `render_started(video, chunks)` (`making_rn`); every **render chunk** calls `chunk_done(video, k)` (a number set `making_rd`, so a retried chunk counts once, and `making_rt`): at most
about 170 small writes for a 12-minute 4K video; none for drafts, edits or the watermark ops. At the end the **finalize step** (first render only) writes `eta_actual`, a compact JSON of the real seconds of each phase
(`u` Create to plan, `p` plan, `s` scenes, `r` timeline + render + watermark, `f` last step, `t` all) with what drove them (`m` minutes, `px`, `lc`, `sc`, `ch`). A resumed run writes none.

Self-calibration (`common/eta_cal.py`, the **daily plans function at 00:20 UTC**: no new AWS resource; the main stack stays at 472 of 500): for each bucket (resolution class x look class) it takes the last 40 stamped
videos of the last 14 days and, with at least **8**, moves each phase's factor (plan, scenes, render, finish) toward the median of actual / fitted-prediction; **a factor stays in [0.6, 1.8]; one daily step moves it
by at most 25 % of its value**; the understand phase is not calibrated (what was attached is not on the stamp). The result is the knob **`eta_cal`** of the plans config (the one SSM parameter every function already reads,
60 s cache); the knob **`eta_freeze`** (true) makes the estimate ignore it and the job do nothing. `scripts/plans_admin.py config set eta_cal {}` clears it. The job never raises: a failure keeps the old numbers
and logs `ETA_CALIBRATION_FAILED`. It writes the parameter with a read-modify-write (every other knob kept); a `config set` in the same second could lose its change (rare; say so if it ever matters).

## 6. API (all additive)

**Quote** (`POST /users/{id}/videos/quote`): `eta_seconds` keeps `low` and `high` (old apps read `high`; the meaning is now p20 and p90 of the whole run after the upload) and gains `expected` (p50).
New `eta_parts`: `[{phase, label (the app's language), expected_s, low_s, high_s}]` for "Why about N min?" (phases under 5 s left out). `eta_model.formula` carries the lines of section 2 in English.

**Card** (`GET /videos`, `GET /videos/{id}` while the video is being made; nothing otherwise):

```
eta: { left_s: {low, expected, high},      seconds left, recomputed on the server
       phase: "understand|plan|scenes|render|finish",
       phase_done?, phase_total?,          scenes stored of all, render chunks stored of all, long videos watched of all
       minutes: 12 | null, almost: bool,   the number to say (rounded up; null when "Almost done")
       late: bool, stalled: bool,
       line: "About 12 min left" | "Almost done" | "Taking longer than usual" | "Taking longer than usual: about 6 min left",   (en or es by X-Locale)
       updated_at }
eta_seconds       expected seconds left (>= 60); null while stalled (with eta_overrun true)      <- what the released web build shows
eta_seconds_p50, eta_seconds_p90, eta_long, eta_note, eta_overrun                                 (as before)
```

## 7. Client contract (Android, iOS, web)

1. **At Create** (the quote): "About N min" from `eta_seconds.expected` (not `high`), rounded as `round_left` does. A range ("12 to 18 min") may use `low` and `high`. "Why about N min?" reads `eta_parts`.
   Keep the number as a first guess only until the first poll.
2. **On the Videos card and the Making screen**: show `eta.line` **as received**; do not count down on the device, do not compute from the stage. Poll `GET /videos/{id}` (or the list) every 5 s while the
   screen is open, every 15 s in the background, as for the Making status. Missing `eta` (an older server, or not being made): no time line.
3. **Wording**: "About 12 min left" (whole minutes, rounded up by the server); "Almost done" up to 2 minutes; "Taking longer than usual" when `stalled` or `late` with nothing to say; "Taking longer than usual:
   about 6 min left" when `late`. **Never a countdown the server did not confirm.** The number may rise; do not clamp it down on the device (an app that wants calm may hold the displayed minutes until the
   server's number rises by 2 or more).
4. **Create screen vs card**: the Create screen shows the quote's expected (before anything exists); the card shows only `eta.line`.
5. `eta.stalled` true: offer nothing destructive; the card may say "Taking longer than usual. We are looking into it." (R257's recovery may act on the same flag).

What the current builds do (read from the code): **web** reads `eta_seconds` from the list (`frontend/src/lib/videos.ts`, `minutesLeft`) and shows "About N min": it gets the new, honest number **with no
change** (and shows nothing while stalled). **Android** (`ProgressEstimator.leftText`, `MakingSnapshot.of`) and **iOS** (`UploadJourney.timeLeft`, `MakingCard`) compute the time **on the phone** from the stage and
the minutes only; the quote's number is kept per video on Android (R253) and shown on the Create screen on iOS. **A server line cannot replace their local countdown without an app change**: they do not read `eta` from the card.
What improves with no app change: web cards; the quote's `eta_seconds.high` the old apps keep at Create (now the p90 of a model that knows resolution, look and attachments). What the apps must change: read
`eta.line` (and `eta.stalled`) from the list and the single video, drop the local countdown, send `X-Locale` (already sent).

## 8. What to deploy, risks

Deploy the backend stack (main) once: changes the quote, list_videos, get_video, plans_daily, the timeline, render chunk and finalize functions (the Lambda code), `plans_feature.py` (IAM only: `ssm:PutParameter`
on the plans config for the daily function; `ssm:GetParameter` and the parameter name for the list and the single-video functions; **no new resource**). Then, on QA, make one 1-minute and one 2-minute video, poll
`GET /videos/{id}` and check `eta` moves as in section 4; after 8 videos of a bucket the next 00:20 run writes `eta_cal` (look at `ETA_CALIBRATION` in the log). Nothing is on by a switch: the time estimate is the
feature; `eta_freeze` stops the calibration.

Risks: (1) the fit is one account on a quiet stage: **load is not in it** (the self-calibration is the answer, once there are videos; a busy hour will read as late until then); (2) 4K, whiteboard, long and
long-source runs are thin (section 1); (3) the digest term overstates by about 40 % on the two measured points; (4) the render sub-progress adds up to about 170 conditional writes to a 12-minute 4K video's row
(negligible cost, one more place that writes the row); (5) the daily job's read-modify-write of the plans parameter can lose a simultaneous `config set`; (6) a row without a request (`request_json`) or without
`created_at` gets no `eta` at all (the card then shows no time, never a made-up one); (7) released Android and iOS builds keep their local countdown until the apps change.

Re-fit: `python backend/scripts/eta_calibration.py collect --stage qa --days 14 --out docs/fixtures/eta/qa_runs.json` then `... fit docs/fixtures/eta/qa_runs.json --out docs/fixtures/eta/qa_fit.json --apply`
(writes the knobs into `common/eta.py`; the test `test_the_knobs_in_the_code_are_the_fit_of_the_fixture` then proves the code equals the fit of the committed table). On prod, point `STAGES` at its profile.
