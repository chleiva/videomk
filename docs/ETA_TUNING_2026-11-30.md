# ETA tuning after two live runs (R259b, 30 Nov 2026)

Branch `eta-tuning` (off the merged tip c096a303). Status: BUILT, NOT DEPLOYED. Spend USD 0. Continues `docs/ETA_CALCULATOR_2026-11-30.md`.

The lead's two live polls of the deployed model (R246 live: 1-minute cartoon 9:16 with 44 photos + 4 clips, 228 s; R256 live: 2-minute real 9:16 with 60 photos + 15 clips, 326 s) showed the same weakness:
"Almost done" for the last 100 to 170 s, an estimate that sat at 30 s while 40 to 100 s were really left, a legacy `eta_seconds` frozen at 60, and, for the second run, an estimate short throughout.

## 1. What was wrong (found, not guessed)

| Symptom | Cause | Fix |
|---|---|---|
| Estimate sits at 30 s while chunks remain | **The chunk total was never stamped on QA.** The timeline function had no write right on the videos table (its IAM covers S3 only), so `render_started` was swallowed as AccessDenied: no `making_rn`, so the render had no sub-progress and ran on the model's own clock, which ran out. (The polls of run 1 show `phase: render` with no `phase_done/total`.) | IAM: `dynamodb:UpdateItem` on the videos table for the timeline function (`engine_v2.py`, one statement, no resource). **Needs a deploy of the main stack.** And the model no longer depends on it: chunks stored without a total are counted against the model's chunk count (never fewer than one more). |
| Floor replaced an honest estimate | With no chunk stored and the clock past its end, the remainder was 0 and the 30 s floor decided. | No chunk stored: the model's clock but never under a third of a chunk time; once the clock has run out a fresh remainder `45 s + 35 % of the overrun`. Chunks remain: never under a third of a chunk time (was 5 s). One wave (<= 32 chunks, as in both runs): half the model's clock, half the progress made. Several waves: whole waves left less the age of the running one (4K case unchanged). |
| "Almost done" with 100 to 170 s to go | The line used the **expected** remainder against a 120 s threshold. | The number SHOWN is now the **p80** of what is left (`left_s.shown`); "Almost done" only up to **60 s of that** (was 120 s of the expected). A phase with no measurable progress (plan, a render with no chunk stored) adds its own spread: a slow render is slow to the end. |
| Short throughout on run 2 | Plan: 78 s against 34 predicted (the v3 story step reads every photo and clip). Render: 226 s against 184. | Two drivers fitted on the fixture (below). |
| `eta_seconds` frozen at 60 | `max(60, expected)`. | The legacy field follows the live line: `left_s.shown`, and **0 while the line says "Almost done"** (the web build shows "under a minute" for 0). Null while stalled, as before. |

## 2. The two drivers (own media): what the data supports

`qa_runs.json` now has 346 usable runs (354 completed). 1080p, default look, split by what the person attached:

| Attached | n | Render, actual / model | Chunks per minute | Median chunk | Plan, actual / base plan |
|---|---|---|---|---|---|
| nothing | 260 | 0.98 | 3.9 | 104 s | 0.93 |
| 20+ photos, no clips | 3 | 0.57 | 4.6 | 60 s | 1.41 |
| 1 or more clips | 10 | **1.24** | 3.9 | **155 s** | 0.95 |

* **Clips slow the render** (n = 10, plus the two live runs: 16 rows incl. 4K): factor `render_clip_x` = **0.18**, full from 5 clips. Photos alone do not (3 runs, faster than the model: not used, too thin).
* **Own media lengthens the plan** (v3 planner, 30+ items: 7 rows incl. the two live runs; older planner rows are 1.0 to 1.3): `plan_media_b` = **23.4 s per asked minute**, ramping up to 40 photos + clips. It explains run 2's 78 s plan (model 82 s).
* Chunks per minute with own media is not higher than without: no chunk-count driver.
* The two live runs are known only through their polls (their rows were deleted with the throwaway users): `docs/fixtures/eta/live_runs.json` holds their facts, phase seconds and polls (R256b's from its Step Functions record, R246f's read off its polls, +-5 s; chunk counts assumed 12 and 14).
* `media_extra` (an extra widening for own-media videos) is in the code at **1.0 (off)**: with the two drivers the history needs none (82.7 % coverage on the own-media runs without it).

## 3. The display point: long, on purpose

The number shown is the p80 of the remainder, so it is at least the time really left about four times in five:

| Replay of the 342 measured runs, polled at 0, 10, ... 95 % of their length (3 806 polls) | before the tuning | after |
|---|---|---|
| number shown >= time really left | 64.5 % (the deployed model showed the expected) | **86.0 %** (the expected alone: 65 %) |
| "Almost done" said with more than 90 s really left | 27 % (of 1 858 times: the threshold was 120 s of the expected) | **3.6 %** (of 221 times) |
| own-media runs only: shown >= truth | 66.4 % | 82.7 % |
| at Create: shown >= the real total | n/a | 82 % (median shown / actual 1.36) |

The cost of that bias is paid at the start: the shown number is about 1.35 times the median run (a 3.7-minute run starts at "About 6 min left", a 5.4-minute one at "About 7 min"). `total_p80` (short 1.35, mid 1.44, long 1.2) is a fitted knob; lowering it trades coverage for a shorter start (1.25: 75 % at Create, 85 % over the replay).

## 4. What the person would have seen at each poll (reconstructed rows, the same stamps the pipeline writes)

"Before" is what the deployed model said (the lead's polls). "After" replays the tuned model on the reconstructed row at the same second (chunks assumed 12 / 14, stored spread over the second half of the render). The replay needs the stamps: the same table with the chunk total NOT stamped (the first deploy's state) gives the same lines within a minute (a test runs both).

**Run 2 (R256 live): 2 min, real look, 60 photos + 15 clips, 326 s in all**

| Poll (s) | Really left | Before (line, expected) | After (line, expected, shown) | Phase (stamps) |
|---|---|---|---|---|
| 2.8 | 323 s | About 5 min left, 277 s | **About 7 min left**, 289 s, 405 s | plan  |
| 9.0 | 317 s | About 4 min left, 229 s | **About 7 min left**, 283 s, 399 s | plan  |
| 34.0 | 292 s | About 4 min left, 219 s | **About 7 min left**, 258 s, 374 s | plan  |
| 96.1 | 230 s | About 3 min left, 179 s | **About 5 min left**, 184 s, 262 s | render 0/12 |
| 127.3 | 199 s | About 3 min left, 148 s | **About 4 min left**, 153 s, 231 s | render 0/12 |
| 158.5 | 168 s | Almost done, 117 s | **About 4 min left**, 122 s, 199 s | render 0/12 |
| 190.8 | 135 s | Almost done, 84 s | **About 3 min left**, 89 s, 167 s | render 0/12 |
| 222.7 | 103 s | Almost done, 53 s | **About 3 min left**, 119 s, 143 s | render 1/12 |
| 253.9 | 72 s | Almost done, 30 s | **About 3 min left**, 112 s, 133 s | render 5/12 |
| 285.1 | 41 s | Almost done, 31 s | **About 2 min left**, 59 s, 67 s | render 9/12 |
| 317.1 | 9 s | Almost done, 30 s | **Almost done**, 46 s, 52 s | finish  |

Shown >= really left: before 1 of 11 polls, after 11 of 11.

**Run 1 (R246 live): 1 min, cartoon, 44 photos + 4 clips, 228 s in all**

| Poll (s) | Really left | Before (line, expected) | After (line, expected, shown) | Phase (stamps) |
|---|---|---|---|---|
| 4.0 | 224 s | About 4 min left, 229 s | **About 6 min left**, 253 s, 352 s | plan  |
| 14.0 | 214 s | About 4 min left, 201 s | **About 6 min left**, 243 s, 342 s | plan  |
| 65.0 | 163 s | About 4 min left, 180 s | **About 5 min left**, 203 s, 262 s | scenes 4/10 |
| 75.0 | 153 s | About 3 min left, 162 s | **About 5 min left**, 189 s, 264 s | render 0/14 |
| 96.0 | 132 s | About 3 min left, 142 s | **About 5 min left**, 168 s, 243 s | render 0/14 |
| 126.0 | 102 s | Almost done, 111 s | **About 4 min left**, 138 s, 213 s | render 0/14 |
| 157.0 | 71 s | Almost done, 81 s | **About 3 min left**, 142 s, 177 s | render 1/14 |
| 187.0 | 41 s | Almost done, 50 s | **About 2 min left**, 82 s, 97 s | render 8/14 |
| 208.0 | 20 s | Almost done, 30 s | **Almost done**, 39 s, 45 s | render 13/14 |
| 218.0 | 10 s | Almost done, 30 s | **Almost done**, 46 s, 52 s | finish  |

Shown >= really left: before 9 of 10 polls, after 10 of 10. This run got worse at the start (expected 253 against 224 really left, shown 352: the clip driver makes a 4-clip cartoon 12 % slower than it was) and better from 126 s on (no "Almost done" with 100 s to go).

## 5. Contract changes

* `eta.left_s` gains `shown` (seconds); `eta.line` and `eta.minutes` are made from it. `expected` stays the honest median. Apps keep reading `eta.line`.
* `eta.almost` means under about a minute of `shown`.
* Legacy `eta_seconds` = `left_s.shown`, or 0 while "Almost done", or null while stalled. Web reads it unchanged.
* Quote: `eta_seconds` gains `shown` (the p80 of the whole run): the Create screen may show it instead of `expected` ("slightly long, never short").
* Wording rules of the first doc stand ("About N min left", "Almost done", "Taking longer than usual", never a countdown the server did not confirm).

## 6. What to deploy

The main stack once: `engine_v2.py` (IAM only: the timeline function may update the video row), the Lambda code (`common/eta.py`, `pricing.py`, `quote_api.py`). Then poll one video with 10+ clips and check `phase_total` appears in the render phase of `eta` (that proves the stamp works). No new resource.

## 7. Risks

* The replay's chunk completion times are a reconstruction (the real times of a run's chunks are not kept): the render's sub-progress behaviour is validated on QA only once the stamp is live.
* Clip and plan drivers rest on 16 and 7 rows; whiteboard, 4K and long-video runs remain thin (see section 1 of the first doc).
* The start of a run reads long by design (section 3).
