# R547: QA failure of 4 Dec 2026, a 12-minute Spanish video ended TIMED_OUT after one hour

Video `5b161b6a-50f4-5502-83a5-72fecef0582b` (QA, owner account, Android 484800 to 484802), "La hora de dormir sin batallas: rutinas que dan calma", 12 minutes, 1080p, planner v3.
Created 2026-12-04 21:03:25 UTC. `status FAILED`, `failure_code TIMED_OUT`, `failed_stage producing`, `refunded true` (25 credits), `cost_usd 1.27` (`c_render` 0.40).
The card showed the generic "stopped part of the way, probably for a temporary reason. Continue it".

## Root cause (from the Step Functions history and the Lambda logs, read-only)

1. Render chunk 11 is one "versus" scene of 34.9 s (1,048 frames). A chunk is a whole scene or more, and an ordinary 1080p chunk had no frame limit (only 4K and cartoon videos did).
   Every other chunk of the video ran at 0.12 to 0.40 s a frame on the 4 GB render function; chunk 11 ran at 0.574 s a frame, so it needed about 601 s of the function's 600.
   It timed out three times with identical input (21:21, 21:31, 21:41), memory 755 MB (not an out-of-memory). Local replay of the saved scene is not slow (0.1 s a frame on a laptop, like the
   other chunks), and the first run's timeline was overwritten by the recovery, so WHY this scene was slower on Lambda is not proven; that it exceeded 600 s is measured.
2. The three tries were identical because the render chunk states retried every task failure, a Lambda time limit included. The finishing step already carried the rule "a Lambda time limit
   is deterministic: never retried"; the render chunks did not. 30 of the video's 60 minutes went there.
3. Recover re-entered with 18 minutes left and re-ran the beats. One stock-footage search (the beat of the same scene) stood still for the beat function's whole 300 s, twice (21:47, 21:52);
   the third try took 54 s. Nothing limited the total time of a search (per-socket-read timeouts only; a Bedrock read timeout of 420 s, longer than the beat's 300 s; a thread pool that waits for
   every worker). Which call stood still is inferred (no log line is written while it waits).
4. The second render started with about 10 minutes left; chunk 11 needed more than that. The workflow's 60-minute limit ended the run, and the execution guard marked it `TIMED_OUT`,
   which the app shows as the generic card (the guard knows the code, not the slow step).

Even without the beat stall, the second render would have failed again: the cause was the chunk, not bad luck.

## Fix

* `timeline_handler.plan_chunks`: an ordinary chunk of more than `CHUNK_MAX_FRAMES_HD` frames (default 800, 0 = off) is drawn as even pieces (the 4K / cartoon mechanism). Chunk 11 becomes
  524 + 524 frames (about 300 s at the slowest rate seen). A chunk of 800 frames or fewer keeps its plan and hash exactly, so cached segments and every video with shorter scenes are unchanged
  (no plans knob: no frame changes). A timeline may carry its own smaller `chunk_max_frames`, so the segment mark and the watermark re-export compute the same pieces.
* `engine_v2.py`: the render chunk states never retry `Sandbox.Timedout` (first matching retrier wins).
* `recover_handler`: a render time limit makes the recovery halve the pieces (400, 200, floor 120 frames), stored as `chunk_cap` on the row and handed to the timeline step by the re-entry and by a
  manual "Continue". A retry now changes something.
* `clips.bounded` (`CLIP_SEARCH_HARD_S`, 120 s): a stock search that stands still is given up on and the beat falls back to its photo. `netsafe.fetch_bytes`: a body has a total deadline
  (the larger of 30 s and twice the per-read timeout).
* Not changed: the generic card text. A follow-up could record the failed step on the row for the execution guard.

Tests: `backend/tests/test_qa_failure_r547_long_es_video.py` (22, offline, saved timeline `tests/fixtures/r547/timeline_failed_video.json`, USD 0). Labels `r547-*` in test-evidence, calm pins each in
their own process.

## Prod

Prod has the same class: `videomk-prod-v2_render_chunk_hd` 4 GB, 600 s, workflow limit 3600 s, recovery on, same chunk plan and retries. Needs this deploy (no knob to flip: the split is the
default, `CHUNK_MAX_FRAMES_HD`). Not deployed by this work.

## Live result (QA, 5 Dec 2026)

* QA deployed from commit 0cd5f69f (`cdk diff` first: only the Lambda code of 39 functions and the two workflow definitions changed). The QA flags live outside the repository
  (/tmp/deploy_stack.sh was lost); they were rebuilt from `env_parity.json` "qa_deploy_context" plus `shareBucket`, `shareDistributionId` and `vidupApiUrl` read from the live
  stack, and a diff with no unrelated change proved them. Script: scratchpad `w/qa2.sh` (not in the repository).
* "Continue from where it stopped" (the launcher's resume route, owner's user id): execution `5b161b6a-...-x1` SUCCEEDED in 9 min 44 s, status COMPLETE, 12:03, 1920x1080.
  Scene 11 was planned as two pieces of 524 frames (233 s and 236 s on the render function; before: one chunk of 1,048 frames over 600 s). No failed task in the run.
  Frames reviewed, including across the seam of the two pieces (no jump). Cost of the continue about USD 0.26.

## Prod (5 Dec 2026, owner pre-authorised after the QA result)

`scripts/deploy_prod.sh main2` from commit 0cd5f69f, with the values the live prod stack already has (API and login-domain certificates, admin password flow on as it was). `cdk diff` first: only Lambda code
(40 functions) and the two workflow definitions changed. After: `plans_admin.py config show --stage prod` identical before and after; prod chunk states carry `Sandbox.Timedout MaxAttempts 0`;
workflow limit still 3600 s; Cognito mobile client flows unchanged; only `videomk-prod` was updated. `CHUNK_MAX_FRAMES_HD` is the code default (800), not a stored knob.
