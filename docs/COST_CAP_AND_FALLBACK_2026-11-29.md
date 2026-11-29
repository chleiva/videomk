# R198: the cost cap of a long video, the research a fallback paid twice, and the cartoon board that v3 could not read (2026-11-29)

> **R199 (same day) changed what this cap does:** the formula below is now the SOFT (alert) threshold, which never stops a video; the video is stopped by a much higher HARD cap, and a failure that no retry can fix is no longer offered a retry. See sections 7 to 12.

Built on the QA video `59952656-488b` (12 minutes, Spanish, cartoon with cast fox/priya/bear and a board, 4K, 85 beats, staged). It failed twice with `CostCapExceeded: video exceeded the $1.50 cost cap`.
All measurements below are read-only (DynamoDB projection, S3 plan JSON, CloudWatch Logs, Step Functions history, QA, eu-west-1). Spend by this work: USD 0.00 (no model, speech or render call).

## 1. What happened to that video

| Step | Facts |
|---|---|
| 11:46:53Z first run | Plan step 166 s: v3 ran 100 s, failed in section 1 (`s2r.sec1.board`), `v3_fallback_cost` 0.179; v2 planned the whole video again (66 s). Plan cost: c_research 0.389, c_script 0.767 (0.179 v3 + 0.588 v2). |
| Beats step | 67 of 85 beats had speech when `cost_usd` reached 1.49973 (c_speech 0.341). The next speech charge was refused: cap 1.50. Failed `CostCapExceeded`, refunded (24 credits). |
| 12:03:25Z "Continue" (`-x1`) | Failed again after 67 s, the same error, at `make_audio` of the first beat without speech (the `$1.50` check). It could not finish. |

**Does the cap apply to new spend only after a resume? No.** `add_cost` compares the video's whole `cost_usd` with the cap (`attribute_not_exists(cost_usd) OR cost_usd <= cap - usd`). `recovery_base_usd` / `recovery_base_render`
are bookkeeping for reports (`docs/VIDEO_RECOVERY_2026-11-29.md` 3.4: "`cost_usd` keeps its hard cap across resumes"); nothing reads them to give a resume new room. A resume of a video that failed AT the cap therefore
fails at its first paid step again, which is what `-x1` did. 18 of 85 beats (1,863 of 8,553 characters) still need speech: about USD 0.06 (Polly generative at 0.00003 per character) to 0.10 (the 0.051 per character this
video averaged, retakes included), so it needs a cap of about 1.6, not 1.50. With the new cap (2.40 for 12 minutes, below) the next "Continue" can finish (resumes used 1 of 3).

## 2. The cap: `min(ceiling, max(floor, allowance x minutes asked))`

Measured on QA (completed videos, cost_usd by length asked; the length is `target_seconds` of each stored plan; 316 plans):

| Length asked | Videos | cost_usd median | p90 | max | USD per minute: median / p90 / max |
|---|---|---|---|---|---|
| 1 min or less | 161 | 0.111 | 0.199 | 0.313 | 0.160 / 0.284 / 0.400 |
| 2 min | 25 | 0.156 | 0.464 | 0.608 | 0.078 / 0.232 / 0.304 |
| 3 min | 33 | 0.226 | 0.294 | 0.398 | 0.075 / 0.098 / 0.133 |
| 5 min | 8 | 0.469 | 0.999 | 0.999 | 0.094 / 0.200 / 0.200 |
| 12 min (7 videos, 25 Nov, v2, 1080p) | 7 | 1.339 | 1.414 | 1.414 | 0.112 / 0.118 / 0.118 |
| 5 min or more (all) | 15 | | | | 0.103 / 0.133 / 0.200 |

A 12-minute video (v2, no fallback) already cost 0.98 to 1.41 against the flat 1.50: it only fitted by luck. Parts of this video: research 0.39 (0.19 of it the repeat), script 0.77, speech about 0.40 when finished.
`cost_usd` excludes the render (`c_render`), which has no cap.

Chosen: **floor 1.50** (`MAX_VIDEO_COST_USD`, unchanged), **allowance 0.20 USD per minute asked** (`MAX_VIDEO_COST_PER_MIN_USD`: 1.5x the p90 of videos of 5+ minutes, the worst per-minute cost seen, 1.7x the 12-minute p90),
**ceiling 6.00** (`MAX_VIDEO_COST_CEILING_USD`): 3 min 1.50, 5 min 1.50, 7.5 min 1.50, 8 min 1.60, 10 min 2.00, 12 min 2.40; nothing can go past 6.00 whatever the settings.

* `MAX_VIDEO_COST_USD` is kept as the **floor**, not as an absolute override: the stack sets it on every function (always "1.50"), so "it wins when set" would have made the change a no-op everywhere. To get the old flat cap back
  set `MAX_VIDEO_COST_PER_MIN_USD=0` (CDK context `maxVideoCostPerMinUsd`); to move the ceiling, `maxVideoCostCeilingUsd`. A floor above the ceiling is never cut down.
* The length is the `target_minutes` the launcher stored in the video row's `request_json` (every video has it, `sf_launcher` writes it before the workflow starts). `costs.add_cost` charges against the floor first (no extra call for any video under it, i.e. almost every charge); only when the floor refuses does `costs.requested_minutes` read the row (one
  projected `GetItem` per video per container, remembered, bounded to 256 videos) and the charge is tried once more against the video's own cap; a row without a length, an unreadable row, or a DynamoDB error gives the floor (an error is not remembered, the next charge reads again).
* Untouched: the first-video cap (USD 0.45, `engine/first_gate.py`, a separate check), edit budgets (`cost_r<n>` fields use the flat floor), `c_render`, the admin daily cap. The only reader of the cap is `costs.add_cost`
  (planning, speech, photo and clip reviews, on-demand media all go through it).
* The plan, beat and finalize functions already have read access to the Videos table; no IAM change.

### Is a 12-minute 4K cartoon video under water? No, but thin at the cap.
24 credits (12 minutes x 2 for 4K). Price per credit (`docs/PLANS.md`, `docs/CREDITS.md`): Max $39.99 / 120 = **$0.333** monthly, $0.278 on the yearly plan; the 12-minute and 4K rights exist on Max only; packs $0.40 to $0.50.
Revenue: **$8.00** (Max monthly), $6.67 (Max yearly), $9.60 to $12.00 (packs). Cost: `cost_usd` about 1.2 for a clean v3 video (1.6 for this one, with the repeat), plus the 4K render about **$1.9** (`engine/costs.py`: "a 12-minute 4K render alone is about
$1.9"; `c_render` is not on this row yet): **$3.1 clean, $3.5 for this video, $4.3 if it reached the new cap**. Margin before store fees: 56% (Max monthly), 48% (Max yearly); after a 15% fee 49% and 38%; after 30% on a yearly
sale 25%, and 8% for a video that spent the whole cap. A video that is resumed is not charged again, so a second failure turns the margin negative for that video (cost is ours): the resume limit (3) is the control.

## 3. Research paid twice on a fallback: it was, and now it is not

v3 researches (the web agent once, then once per section of a long video, in parallel) BEFORE it writes. When a writing stage fails, `direct()` calls v2's director, which started again from research: this video paid the 8 section
researches twice (`c_research` 0.389; research of a staged 12-minute v2 video on QA is 0.18 to 0.41, median 0.22, so about 0.19 was the repeat). v3's own ledger (`v3_stages`) does not contain research, so the 0.179 shown as the
fallback cost is the writing only. v3's searches were not billed at all (only v2's `searches` count reached `plan_handler`).

Fix (deterministic, `engine/research_memo.py`, no change to v2's `director.py`, which a test keeps byte-identical): while v3 runs, `researcher.research_web` and `research.gather_notes` keep every result that found a source;
while v2 runs after a fallback, a research the memo can answer is answered from it. Matching: same text and language (the request's own research) or, for the sections of a long video (v2 writes a new outline), the kept
section that shares the most words with the new one (words of the request itself not counted; at least 1 shared word and a Jaccard score of 0.10; each kept result is handed out once); no match, or a research that found nothing:
made and paid as before. The reused searches are now billed once (`c_research`), the reused research cost is stored as `v3_research_reused_usd` on the row and `research.v3_research_reused` in the plan info.
Real saving for this video had the fix been there: about **USD 0.19** (half of `c_research`; the exact split is not on the row). Verified with fakes (`tests/test_r198_cap_fallback.py`: through the Plan step a v3 -> v2 fallback makes ONE research, bills its
two searches once, and a v2 video alone makes the same one research).

## 4. Why v3 failed in section 1 of a cartoon video: "8 of 8 scenes have no usable props after 2 round(s)"

* `s2r.sec1.board`: the `.board` tag is the props call for **presenter beats of a cartoon look with the `board` extra** (`stages.write_props` -> `free_props`), not a whiteboard-look call. A cartoon with boards has one scene type
  (`presenter`) whose props are a hand-drawn board; v3 asks for it with no schema (free items), at effort medium, and reads the answer tolerantly.
* Root cause (reproduced offline with the real boards of the v2 plan as the model's answer): the props call has **no answer envelope in its prompt** (the whiteboard board pass says `{"beats": [{"beat", "board", "items"}]}`; the presenter spec says only
  `presenter: {board: {items: [...]}}`), and the reader accepted exactly one envelope, `{"beats": [{"n"|"beat", "props"|"items"}]}`. Of 10 plausible envelopes 7 failed with exactly this message (a bare JSON list, a dict by beat number,
  `props.items` without `board`, `board` as a dict, the beat number as text, `boards`/`scenes` instead of `beats`, ...): every beat is "no board for this beat" or "presenter needs a heading, ... or a board", the repair round
  repeats the same envelope (6.6k tokens of output over the two repairs: whole boards written again, USD 0.0855), and the section fails 8 of 8, so v3 hands the request to v2. `loose_json` also takes the first `{` of a bare list.
* Not the cause: Spanish, the cast or polyglot speakers, the staged path as such, the vector/presenter policy scopes (module-wide, the pool threads see them), the v2 sanitizer (it accepts the real boards).
* Why it was never seen: the recorded `cartoon_2min` fixture has no board (heading and points, `case.board` False); the only live cartoon v3 video (10:59Z, 14 presenter beats) had no boards either; no staged v3 video had run live
  (the 8 completed v3 videos since 10:00Z are 1 to 3 minutes). WP7 covered EN 3-minute real and ES 1-minute whiteboard only.
* Fixed in code, no prompt change: `stages.board_rows` / `board_props` read all the envelopes above (and a row with no number when there are as many rows as beats asked); `V3Failure` now carries what the last round still said
  (`... after 2 round(s) (unusable: presenter needs a heading ...)`), so the next failure names its cause on the row. Tests: 12 envelopes through `free_props`, the failure reason, the reader.
* If a prompt change is ever wanted (not made, not needed by the fix): one sentence in the props call for board scenes naming the answer, as `s2_user` does for the schema path ("Answer {"beats": [{"n": <beat number>, "props": {"board":
  {"items": [...]}}}]} with one entry per beat listed"), would remove the guesswork; the least invasive place is the user message of `free_props`, not the shared system prompt. A repaired board that is rejected for a reason
  (an unknown item field) is still reported to the model as `unusable: <reason>`.
* Worth knowing, not changed: when MOST beats of a section have no usable props v3 falls back for the whole video (`HARD_SHARE`), and the fallback pays v2's full plan (0.59 here) on top. A section-level salvage (a heading card
  per beat) would keep v3 but make a 12-minute video of heading cards when boards were asked for; v2 gives boards. Left as is.

## 5. How often this fallback happens (QA, since v3 became the default, about 10:00Z on 29 November)

`scripts/v3_fallback_report.py` (projection only) and a scan of the Videos table at 12:20Z: 12 videos created since 10:00Z carry a planner stamp or failed in planning:

| | Videos | Note |
|---|---|---|
| planner `v3`, complete or running | 11 | whiteboard 3 (1 to 3 min), real 4, cartoon 1 (2 min, no board), 3 newer ones of 3 or 4 beats; none staged |
| planner `v2-fallback` | **1** | this video: `[s2r.sec1.board] V3Failure: s2.sec1: 8 of 8 scenes have no usable props after 2 round(s)`, wasted v3 cost USD 0.1794 |
| failed in planning, not a fallback | 1 | `GateFailed` (the first-video gate, USD 0.07) |

Fallback rate 1 of 12 v3 requests (8%); the one fallback is the only request of the two never-tested-live combinations (cartoon with board, staged). All earlier videos have no stamp (v2). Nothing else fell back. Expect more fallbacks
from the paths that have not run live (staged videos, cartoon boards, polyglot cast, photo or clip videos): `v3_fallback_reason` now says why.

## 6. Tests and what is left

`tests/test_r198_cap_fallback.py` (49 tests): cap formula and bounds, the 12-minute video that may pass 1.50 and stops at 2.40, the 3-minute video that keeps 1.50, the failed video's resume (18 beats) now fits, a row without a length gets
1.50, a read error falls back and is not remembered, no read under the floor and one read per video past it, edits not length-aware; the memo (once, per language, sections by words, encyclopedia notes with their fetch errors, miss = unchanged arguments); the fallback
through the Plan step (one research, searches billed once, nothing to reuse = as before); 12 board envelopes; the failure reason. `tests/test_v3_small.py` had one assertion that encoded the double research (v2 researching again after
a fallback): updated. `tests/test_planner_switch.py::test_the_stack_gets_an_environment_variable_and_no_new_resource` fails on this laptop before and after (the installed `aws_cdk` has no `aws_s3vectors`): not related.

Deploy notes for the lead: backend only (plan, beat, finalize functions), new env knobs have defaults in code and in `backend_stack.py` (`maxVideoCostPerMinUsd`, `maxVideoCostCeilingUsd` contexts). After the deploy, press "Continue from where it stopped"
on the failed video again (the failed `-x1` resume used one of 3). Anything already running keeps the old cap until its containers are replaced.


---

# R199: soft threshold (alert), hard cap (stop), failures that cannot be retried, alarm and console view (2026-11-29)

Trigger: the owner's 12-minute QA video failed THREE times with `CostCapExceeded` because "Continue" was offered each time although it could not succeed. His decisions (29 Nov, verbatim intent): (1) a failure that is NOT RECOVERABLE must not offer a retry, and the person is told clearly what to do and what to expect;
(2) the cap is too tight: be MORE FLEXIBLE per video but ALARM when a video passes the normal threshold (2.40 could be it), capture unprofitable videos somewhere visible (dashboard, analytics) with an alarm; (3) a much higher HARD STOP (about USD 5 for a normal 12-minute video): fail it, do NOT let the user retry, and show a friendly "we cannot process this video, internal error, we are investigating" message.
Spend by this work: USD 0.00 (no model, speech or render call; read-only DynamoDB scan of QA for the numbers below).

## 7. The two thresholds (`engine/costs.py`)

| | SOFT (alert) | HARD (stop) |
|---|---|---|
| Formula | `min(ceiling, max(floor, allowance x minutes asked))` | the same shape with its own settings, never below the soft value |
| Floor / allowance / ceiling | 1.50 / 0.20 USD a minute / 6.00 | **3.00 / 0.40 USD a minute / 8.00** |
| Settings (env on the engine functions; CDK context) | `MAX_VIDEO_COST_USD` (`maxVideoCostUsd`), `MAX_VIDEO_COST_PER_MIN_USD` (`maxVideoCostPerMinUsd`, 0 = flat), `MAX_VIDEO_COST_CEILING_USD` (`maxVideoCostCeilingUsd`) | `HARD_VIDEO_COST_USD` (`hardVideoCostUsd`), `HARD_VIDEO_COST_PER_MIN_USD` (`hardVideoCostPerMinUsd`, 0 = flat floor), `HARD_VIDEO_COST_CEILING_USD` (`hardVideoCostCeilingUsd`) |
| 1 min / 3 min / 5 min / 7.5 min | 1.50 | 3.00 |
| 8 / 10 / **12 min** | 1.60 / 2.00 / **2.40** | 3.20 / 4.00 / **4.80** |
| Crossing it | recorded ONCE, the video goes on | `CostHardCapExceeded`, the workflow fails the video: no retry, no continue, credits back |

Measured on QA (read-only scan, 331 video rows, 29 Nov): completed videos cost 0.07 to 0.09 USD a minute for 2 to 3 minutes (max 0.30), 0.13 median for 1 minute (max 0.31; a 15-second video 0.35 a minute, 0.09 USD in all);
the dearest long videos seen: the 12-minute 4K cartoon of the owner at 1.58 so far (v3 -> v2 fallback, still being made after "Continue"), the 12-minute v2 videos of 25 Nov at 1.13 to 1.41, one 5-minute video at 1.00 (0.20 a minute). So the hard cap of a 12-minute video, 4.80, is 3.0x the dearest 12-minute video ever seen
(3.4x the v2 maximum): room for a v3 fallback that pays twice and a retake of every beat, still a cap. The soft threshold 2.40 is 1.5x the dearest. The ceiling 8.00 is what even a mistaken setting cannot exceed (the longest video is 12 minutes).
**Profit at the cap:** a 12-minute 4K video earns 8.00 USD (Max monthly, 24 credits at 0.333) and its 4K render alone is about 1.9: at the soft threshold the video costs 2.4 + 1.9 = 4.3 (46 % margin before store fees), at the hard cap 4.8 + 1.9 = 6.7 (16 % margin; about break-even after a 15 % store fee, a loss on the yearly plan at 6.67 revenue). That is why the hard stop is a stop and not a ceiling to aim at, and why the alert fires at 2.40.

* The cap is still `cost_usd` TOTAL across attempts and resumes (not "new spend only"): a video merely over its SOFT threshold resumes and finishes (the QA 12-minute video at 1.5 and 18 beats left needs about 0.1). Only the hard cap refuses a charge.
* `add_cost` stays atomic: the hard FLOOR is tried first (one `UpdateItem`, no extra read for any video under 3.00); only when the floor refuses is the length read (once per video per container) and the charge tried against the video's hard cap. After a successful charge past `MAX_VIDEO_COST_USD` (1.50) the soft threshold of that video is checked (the same cached length); under 1.50 nothing extra happens.
* Edits (`cost_r<n>` fields) and the first-video cap (0.45, `engine/first_gate.py`) are untouched: an edit that passes its flat budget still raises `CostCapExceeded` (the parent class of `CostHardCapExceeded`).
* `cap_for` is kept as the R198 name of `soft_for`. A video row that failed with `CostCapExceeded` before R199 is `resume_ok`: its cap is higher now, "Continue" can finish it.

## 8. What is captured when a video passes a threshold

On the first charge past the soft threshold (once per video, a conditional write: the first container wins):
1. **`cost_alert`** on the video row: `{threshold, cost_usd_at_cross, stage, part, minutes, planner, look, resolution, first_crossed_at}` (`stage`: planning | producing | finishing, from the Lambda's own name; `planner`: v2 | v3 | v2-fallback | unknown while the plan step is still running; the prompt is never copied).
2. A log line with a stable name a metric filter can count: `VIDEO_COST_ALERT video=<id> usd=<n> threshold=<n> stage=<step> minutes=<n> planner=<p>`, and a CloudWatch metric `VideoCostAlert` (embedded metric format, namespace `videomk/Cost`, no dimension: each stage is its own account).
3. One small row for the console in the usage table: partition `costalert:<UTC day>`, sort key `<video id>:soft`, fields `video_id, kind, usd, threshold, stage, minutes, planner, look, resolution, at, ttl (100 days)`. No account id, no text.
At the hard cap the same four things happen with **`cost_hard_stop`** (`{cap, cost_usd_at_cross, stage, part, minutes, planner, look, resolution, first_crossed_at}`), `VIDEO_COST_HARD_STOP video=<id> usd=<n> cap=<n> stage=<step> ...`, metric `VideoCostHardStop`, row `<video id>:hard`; a soft alert is written first if none exists. Every write is best effort: a failure to record never fails or delays a charge (`COST_ALERT_NOT_RECORDED` in the log).
A new attempt ("Try again" = retry) clears `cost_alert` and `cost_hard_stop` with the cost counters (`video_retry.STALE_ATTRS`).

## 9. Failure kinds (`common/failure_kinds.py`)

One deterministic table: failure code (the error name Step Functions hands to `MarkFailed`) -> kind -> friendly text. `verdict(item)` is a pure function of the row; the list, the single-video answer, `resumable`, the retry route, the resume route and the automatic recovery all read it.

| Kind | Meaning | Codes (the table is `CODES`) | What is offered |
|---|---|---|---|
| `resume_ok` | stopped part of the way, probably temporary | `States.Timeout/TaskFailed/Runtime`, `Lambda.*`, `Sandbox.Timedout`, `Runtime.ExitError`, read and connect timeouts, throttling, service unavailable, model timeout or error, `TTSError`, `WebSearchError`, `FetchError`, `TIMED_OUT` / `ABORTED` (execution guard), `START_FAILED`, legacy `CostCapExceeded` | "Continue" (a stored plan, resumes left) else "Try again" |
| `retryable` | the request or its data went wrong, or a permission; another go MAY differ, once | `AccessDenied*`, `ValidationException`, `ValueError`, `KeyError`, `TypeError`, `RuntimeError`, `V3Failure`, `SchemaRejected`, `ResolveError`, `ImageError`, `GenError`, ... and any code the table does not know | the same, but **terminal after 2 attempts** (the first run counts; a retry or a resume is one more) |
| `terminal` | nothing the person can do here helps | `CostHardCapExceeded` (friendly "internal error, we are investigating"), `FirstVideoGateFailed` / `GateFailed` (its own words, "try another idea"), `NothingUsable`, `ClipNotPrepared`, `ClipDropped` ("choose other clips or photos and send it again") | nothing for this video; `retry_kind` says `edit` (change the request and send again) or `none` |

A failure also becomes terminal when: **the same failure signature comes back after a resume** (`failure_sig` written by MarkFailed from the error type and message with ids and numbers removed; the resume copies it to `resumed_from_sig`; equal again = the resume did not help; a DIFFERENT failure after a resume can still be continued), **the resumes are used up** (3), **the retries are used up** with no continue left, or **an unknown/data code failed twice**. A presentation (deck) video that cannot be retried says `edit` ("start again from Create").
`recover.decide` (the automatic recovery of the workflow) never tries a terminal code again, and the Beat state's `States.TaskFailed` retries do not re-run a `CostHardCapExceeded` (a retrier with `max_attempts=0` ahead of them), so a hard stop costs nothing more.

Friendly texts (English and Spanish, the languages the server ships; `common/i18n.py` keys `fail.*`), built as `<what happened> <You were not charged.> <You do not need to do anything.>`; "You were not charged." is said only when the failed attempt was refunded (it is: MarkFailed refunds once; credits and refunds behave as before, nothing in the wallet code changed):

* hard cap: "Sorry, we cannot process this video. We hit an internal error and we are investigating it so we can fix it. You were not charged. You do not need to do anything." / "Lo sentimos, no podemos procesar este video. Tuvimos un error interno y lo estamos investigando para corregirlo. No se te cobró. No tienes que hacer nada."
* any other internal terminal: "Sorry, we could not finish this video. This is on our side and we are looking into it. ..."; same error again: "We tried again and the same problem came back, so trying again will not help. ..."; used up: "We tried several times to finish this video and it did not work. ..."
* continue: "This video stopped part of the way, probably for a temporary reason. Continue it and it picks up where it stopped. You were not charged."; try again: "Something went wrong while making this video, and it may work if you try again. You were not charged."; media: "None of the clips or photos you chose could be used in this video. Choose other ones, or remove them, and send it again."

## 10. Client contract (what the apps read)

Both `GET /users/{id}/videos` (each item) and the 409 body of `GET /users/{id}/videos/{video_id}` for a video that is not finished carry, for a FAILED, CANCELLED or REJECTED video:

| Field | Type | Meaning |
|---|---|---|
| `can_retry` | bool | true ONLY when a retry or a continue can plausibly succeed. False for every terminal failure (it replaces the older list-only meaning "the retry route would accept it"). |
| `retry_kind` | `"continue"` \| `"try_again"` \| `"edit"` \| `"none"` | what to offer: `continue` = the "Continue from where it stopped" button (also `resumable: true`); `try_again` = a new attempt of the same request; `edit` = open the request to change it (other clips, another idea) and send it as a new video; `none` = no button, only the message (and Delete). |
| `user_message` | string | the friendly text above, in the language of `X-Locale` (en or es). FAILED and REJECTED only (CANCELLED has none). Show it as the explanation on the card/screen instead of a generic error. |
| `resumable`, `resumes_left`, `failed_stage`, `gate_failed` | as before | `resumable` is now also false when a continue cannot help (hard cap, same error again, unknown error twice, used up). |

`POST .../retry` and `POST .../resume` answer a terminal video with **409** `{"code": "not_retryable", "message": <the same friendly text>, "can_retry": false, "retry_kind": ..., "reason": "CostHardCapExceeded" | "same_error_after_resume" | "repeated_failure" | "resumes_exhausted" | "retry_limit" | "deck_used" | <a terminal code>, video_id, status, retries}`: no workflow is started, nothing is charged or written. Old app builds that still show the button get that message (their generic error branch shows `message`). Existing codes (`retry_limit`, `not_resumable`, `resume_limit`, `not_failed`, `rejected`, `attachments_unavailable`) are unchanged.
Old clients ignore unknown fields. Recommended for the next app builds: hide "Try again" and "Continue" when `can_retry` is false, show `user_message`, and for `retry_kind: "edit"` offer "Edit and send again".

## 11. Alarm and console

* **Alarms (admin stack `videomk-admin-<stage>`, the same SNS topic and email subscription as every other alert):** `videomk-admin-<stage>-cost-above-threshold` (metric `VideoCostAlert`, sum >= 1 in 1 hour, a video passed its soft threshold; NOT stopped) and `videomk-admin-<stage>-cost-hard-stop` (metric `VideoCostHardStop`, sum >= 1 in 5 minutes). A CloudWatch alarm mails when it CHANGES to ALARM, not for each datapoint: a storm of costly videos is one email, then it returns to OK. No notification on OK. Two alarms, about USD 0.20 a month, plus 2 custom metrics (USD 0.60).
* **Digest (hourly rollup job):** one email per run that saw NEW costly videos, listing them (short id, cost, minutes, threshold, step, planner, look, resolution, outcome; at most 15 lines, the rest counted); a hard stop is in the subject. Told once per video per kind (`meta/alerts.costly_seen`).
* **Console:** rollup items `costly#<day>` (kept 90 days; fields video id, crossed at, kind, cost now, cost at crossing, threshold, cap, minutes, planner, look, resolution, step, status, failure code, outcome) and the day counts `cost_alerts`, `hard_stops`, `costly_usd`; tiles "Above threshold" and "Hard stops" (with 7-day lines), a "Costly videos" card (tap a row for the detail), and a status line when a hard stop or an alert happened today. A failed read of the engine's rows shows "no data", never zero.
* The rollup job reads only the usage-table partitions `costalert:*` (an IAM `LeadingKeys` condition), the engine functions write only those partitions (plan, beat, finalize: `PutItem`, `LeadingKeys costalert:*`). No resource is added to the main stack (environment variables, policy statements on existing roles, and states of the existing workflow definition); the admin stack gets 2 alarms.

## 12. Deploy and what the owner has to do

* **Main stack (backend):** the plan, beat and finalize functions (new `costs.py`), MarkFailed, the launcher (retry and resume refusals), get-video and list-videos (new fields), the recovery decide function, the Beat state's retriers and the 3 new env variables per engine function. No new resources (the stack stays at 491/500). `cdk diff` shows environment variables, policy statements and the workflow definition only.
* **Admin stack (`scripts/admin_console.sh qa deploy`):** two alarms, the rollup's usage-table query statement, the new rollup/read code and the page (tiles and card). Deploy the main stack first (the engine writes the rows the console reads; the console shows "none" until then).
* **Owner steps:** confirm the SNS email subscription of the admin stack's alert topic (`hello@videomk.com`, pending since the first sign-in) or none of these alarms reaches him; open the console once to see "Costly videos". The apps do not need a release: old builds get the refusal message; the next builds should read `can_retry`, `retry_kind` and `user_message`.
* The QA 12-minute video (`59952656-488b`, now being made at about 1.6) is unaffected: it is under both thresholds.
* Verified here with fakes only: `tests/test_r199_cost_alarm.py` (59 tests), the R198 tests updated for the new semantics; `tests/test_planner_switch.py` and the CDK tests of the main stack run on this laptop only with the `aws_s3vectors` stub (the installed `aws_cdk` is too old), the same as before.

