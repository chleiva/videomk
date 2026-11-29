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

## 7. The two thresholds (`engine/costs.py`), on the TOTAL cost

**Total cost = `cost_usd` + `c_render`** (`costs.total_cost`). `cost_usd` is the tracked cost (models, speech, searches, photo and clip analysis, dictation: the parts `c_script`, `c_speech`, `c_research`, `c_photos`, `c_stock`, `c_deck`,
`c_stt`, `c_vidup`, `c_intake` are INSIDE it, `c_stt` and `c_vidup` are charged into it, so they are not added again); `c_render` is the Lambda compute of the render chunks and is NOT inside it. The R198 cap and the first version of this
work looked at `cost_usd` only, so the owner's 12-minute 4K video (`59952656`: `cost_usd` 1.58, **`c_render` 13.00**, total 14.59 against 24 credits, about USD 6.7 at the worst credit price) would never have alarmed.
The thresholds are in **credit-minutes**: the minutes asked x the resolution's credit multiplier (4K = 3 since R202, it was 2), i.e. what the video was sold for (a row charged before R202 keeps the multiplier stored on it); the settings keep their names (`..._PER_MIN_USD` is now per credit-minute).

| | SOFT (alert) | HARD (stop) |
|---|---|---|
| Formula, on the total | `min(ceiling, max(floor, allowance x credit-minutes))` | the same shape with its own settings, never below the soft value |
| Floor / allowance / ceiling | 1.50 / 0.20 USD per credit-minute / 6.00 | **3.00 / 0.40 USD per credit-minute / 10.00** |
| Settings (env on the engine functions; CDK context) | `MAX_VIDEO_COST_USD` (`maxVideoCostUsd`), `MAX_VIDEO_COST_PER_MIN_USD` (`maxVideoCostPerMinUsd`, 0 = flat), `MAX_VIDEO_COST_CEILING_USD` (`maxVideoCostCeilingUsd`) | `HARD_VIDEO_COST_USD` (`hardVideoCostUsd`), `HARD_VIDEO_COST_PER_MIN_USD` (`hardVideoCostPerMinUsd`, 0 = flat floor), `HARD_VIDEO_COST_CEILING_USD` (`hardVideoCostCeilingUsd`) |
| 1, 3, 5, 7.5 min 1080p; 1 min 4K | 1.50 | 3.00 |
| 8 / 10 / **12 min 1080p** | 1.60 / 2.00 / **2.40** | 3.20 / 4.00 / **4.80** |
| 3 min 4K (9 credit-minutes) | 1.80 | 3.60 |
| 5 min 4K / **12 min 4K** (R202, multiplier 3) | 3.00 / **6.00** (ceiling binds; 7.20 uncapped) | 6.00 / **10.00** (ceiling binds; 14.40 uncapped) |
| (before R202, multiplier 2: 5 min 4K / 12 min 4K) | 2.00 / 4.80 | 4.00 / 9.60 |
| Crossing it | recorded ONCE, the video goes on | `CostHardCapExceeded`, the workflow fails the video: no retry, no continue, credits back |
| **Unprofitable** (a third mark, not a threshold) | the total passes **paid credits x `CREDIT_VALUE_USD` (0.278)**: recorded once as `unprofitable`, the video goes on | |

Revenue side (`docs/CREDITS.md`, `docs/PLANS.md`): a credit earns USD 0.333 on Max monthly, 0.278 on Max yearly (the lowest paying price, used as the break-even), 0.40 to 0.50 in packs. Revenue = `credits_charged` minus `free_credits`, times 0.278 (`CREDIT_VALUE_USD`); a video made on free credits only
earns nothing and is not called unprofitable (it still has its thresholds). `credits_charged`, `free_credits`, `credit_value_usd` and `revenue_usd` are written on every `cost_alert`, `cost_hard_stop` and `unprofitable` record.

**Measured on QA, read-only (331 video rows, 29 Nov, `c_render` exists only on the 50 most recent videos, the older ones were rendered before it was tracked)**

| Video | Tracked `cost_usd` | Render `c_render` | **Total** | Credits | Source |
|---|---|---|---|---|---|
| 3 min 1080p | 0.22 (median) | 0.08 (max 0.19) | **0.33** (max 0.51) | 2 to 3 | 6 videos |
| 3 min 4K | 0.40 | 0.71 | **1.11** | 6 | 1 video (2 to 3 min band) |
| 12 min 1080p | 1.1 to 1.4 (v2, 25 Nov) | about 0.4 (0.034 a finished minute median, 0.114 max: 1.4 at worst) | **about 1.5 to 1.8** (2.8 worst case) | 12 | tracked from 7 videos, render from the 43 measured 1080p videos |
| 12 min 4K | about 1.4 to 1.6 | about 2.1 (0.171 a finished minute median, 0.244 max: 2.9 at worst) | **about 3.5 to 3.7** (4.5 worst case) | 24 | tracked from the 12-minute videos, render from the 6 measured 4K videos |
| **the owner's 12 min 4K video** | **1.58** | **13.00** | **14.59** | 24 | `59952656`: render 4.6 times the 3-minute 4K figure per credit (0.54 against 0.12 USD a credit); why is R201's question (finalize timing out, the render counted again) |

Render per credit: 1080p about 0.03 to 0.04, 4K about 0.09 to 0.12 on the normal videos. So a normal total is about 0.14 USD per credit (1080p) to 0.15 (4K), and the soft threshold of 0.20 per credit-minute sits 40 % above it (above the worst normal video of each class except the 12-minute 1080p worst case),
below the 0.278 a credit earns at worst, and the hard cap of 0.40 is 2.7x a normal video: 12 min 1080p 4.80 (the owner's "about USD 5"), 12 min 4K 9.60 (a little more than the 8.00 it earned at the monthly price; the ceiling 10.00 is what a mistaken setting cannot pass).
**Profit:** a normal 12-minute 4K video costs about 3.6 for 6.67 to 8.00 earned (46 to 55 % margin before store fees); at the soft threshold 4.8 (28 to 40 %); at the hard cap 9.6 it loses 1.6 to 2.9. The owner's video, stopped at 9.6 (not 14.6), would still have lost, but the loss is bounded and the alarm says so while it happens.

### R202: 4K is priced by its cost, not limited (owner, 29 Nov 2026)

Owner: "I don't want to stop the features, anyone who wants 4K can go for it, we need to price it correctly". So there is **no 4K length cap**; the 4K multiplier goes from 2 to **3** (`engine/format_options.MULTIPLIER_4K`, the one place; the wallet, the cost thresholds, the revenue on the console rows, the capabilities notes in every language and the apps all derive from it).
Credits (started minutes x multiplier): 1 min 1080p 1 / 4K 3; 3 min 3 / 9; 12 min 12 / 36 (was 2 / 6 / 24).

Measured total cost per minute (this document and `docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md`): 1080p 0.11 to 0.15; 4K 0.37 typical; 0.67 for the 12-minute 4K cartoon (render 4.6 to 8.3 times the 1080p render). Revenue per credit: 0.278 at worst (Max yearly), 0.333 Max monthly, packs 0.40 to 0.50.

| Per minute asked | Cost | Credits | Revenue at 0.278 (worst) | Cost cover (revenue / cost) | Margin | At 0.333 (Max monthly) |
|---|---|---|---|---|---|---|
| 1080p, typical | 0.11 to 0.15 | 1 | 0.278 | 1.9x to 2.5x | 46 to 60 % | 0.333: 2.2x to 3.0x |
| **4K, typical, multiplier 3** | 0.37 | 3 | 0.834 | **2.25x** | **56 %** | 1.000: 2.7x |
| 4K, typical, multiplier 2 (before) | 0.37 | 2 | 0.556 | 1.5x | 33 % | 0.667: 1.8x |
| **12-minute 4K cartoon, multiplier 3** | 0.67 | 3 | 0.834 | **1.25x** | **20 %** | 1.000: 1.5x (33 %) |
| 12-minute 4K cartoon, multiplier 2 (before) | 0.67 | 2 | 0.556 | 0.83x | **-20 %** (loss) | 0.667: 1.0x |

A whole 12-minute 4K video: 36 credits = USD 10.01 at the worst price (12.00 monthly) against a typical cost of about 4.4 and 8.0 for the cartoon; before: 24 credits = 6.67 against the same costs (a loss on the cartoon). 4K typical now sits at the 2x cover of 1080p; the heavy cartoon turns from a loss to a thin profit.

Thresholds (credit-minutes grow by the multiplier; settings unchanged, the owner's USD 3.00 hard floor is untouched): a 12-minute 4K video is 36 credit-minutes, so soft = min(6.00, max(1.50, 0.20 x 36 = 7.20)) = **6.00** and hard = min(10.00, max(3.00, 0.40 x 36 = 14.40)) = **10.00**: **both ceilings now bind** (before: 4.80 and 9.60). They still make sense: the hard cap 10.00 is the revenue of that video at the worst credit price (10.01), so a video is never allowed to cost more than it earned at worst; the soft 6.00 is above the typical 12-minute 4K cost (4.4) and below the cartoon's (8.0), which is alerted and not stopped. A 3-minute 4K video: soft 1.80, hard 3.60 (typical cost 1.11).

Videos already charged keep what they were charged: `credits_charged` and `credits_multiplier` are stored on the row; a **resume** never prices or charges (the owner's `59952656`, charged 24 at multiplier 2, is resumed for free and its thresholds still use multiplier 2: 4.80 / 9.60). A retry ("Try again" after a refund) is a new purchase and is charged at the current price. Tests: `tests/test_video_recovery.py::test_resuming_a_4k_video_charged_before_r202_never_recomputes_its_credits`, `tests/test_r199_cost_alarm.py`, `tests/test_four_k.py`.

**Where the total is checked (the render is added in another path from the tracked cost)**
* `add_cost` stays an atomic counter on `cost_usd` (one `UpdateItem`, no read for a video whose tracked cost is under 0.278, the value of one paid credit). Its condition leaves room for the render cost this container has seen for the video; the first charge past 0.278 (or past the hard floor minus the known render) reads the WHOLE row once
  (`costs.check_total`: `cost_usd`, `c_render`, status), plus the length and what the video was sold for (one cached read each per container), records the alerts and raises `CostHardCapExceeded` when the total is past the hard cap; later charges of the same container decide the alerts locally (no read) and the atomic condition keeps the hard cap.
  A video that has already spent its render (a resume) is therefore stopped by its first charge. The Plan step charges its parts through the same function.
* **Render chunks** (`render_chunk_handler`, both the 10 GB and the HD function): `check_total` before the chunk renders (one consistent read; past the hard cap the chunk raises and nothing more is spent; an edit of a finished video is left alone: only a video being made is checked), and each chunk now adds its own compute to `c_render` when it has finished
  (`costs.add_render`, atomic; it records the soft alert and "cost above revenue" and the hard stop but never raises, the render is paid). Finalize used to add the sum once at its start (after the money was spent, and again each time finalize ran again over the same chunks); it no longer adds, it runs `check_total(final=True)` before it stitches (raises past the hard cap) and refreshes the console rows with the final total.
  R201 (why the render costs this much, why finalize times out) is not touched: this only counts the render where it happens, once.
* Edits (`cost_r<n>` fields) and the first-video cap (0.45, `engine/first_gate.py`) are untouched: an edit that passes its flat budget still raises `CostCapExceeded` (the parent class of `CostHardCapExceeded`).
* `cap_for` is kept as the R198 name of `soft_for`. A video row that failed with `CostCapExceeded` before R199 is `resume_ok`.

## 8. What is captured when a video passes a threshold

On the first charge past the soft threshold (once per video, a conditional write: the first container wins):
1. **`cost_alert`** on the video row: `{threshold, total_usd_at_cross, cost_usd_at_cross, render_usd_at_cross, stage, part, minutes, planner, look, resolution, credits_charged, free_credits, credit_value_usd, revenue_usd, first_crossed_at}` (`stage`: planning | producing | finishing, from the Lambda's own name; `planner`: v2 | v3 | v2-fallback | unknown while the plan step is still running; the prompt is never copied).
2. A log line with a stable name a metric filter can count: `VIDEO_COST_ALERT video=<id> usd=<n> threshold=<n> stage=<step> minutes=<n> planner=<p>`, and a CloudWatch metric `VideoCostAlert` (embedded metric format, namespace `videomk/Cost`, no dimension: each stage is its own account).
3. One small row for the console in the usage table: partition `costalert:<UTC day>`, sort key `<video id>:soft`, fields `video_id, kind, usd (the total), total_usd, tracked_usd, render_usd, threshold, stage, minutes, planner, look, resolution, credits, free_credits, revenue, at, ttl (100 days)`; finalize refreshes `total_usd`, `tracked_usd` and `render_usd` with the final figures. No account id, no text.
At the hard cap the same four things happen with **`cost_hard_stop`** (`{cap, ...}` as above), `VIDEO_COST_HARD_STOP video=<id> usd=<total> cap=<n> stage=<step> ... render=<n>`, metric `VideoCostHardStop`, row `<video id>:hard`; a soft alert is written first if none exists. When the total passes what the video earned: **`unprofitable`** (`{revenue_usd, ...}`), `VIDEO_UNPROFITABLE video=<id> usd=<total> revenue=<n> credits=<n> ...`, metric `VideoCostUnprofitable`, row `<video id>:loss`. `usd` in every line is the TOTAL. Every write is best effort: a failure to record never fails or delays a charge (`COST_ALERT_NOT_RECORDED` in the log).
A new attempt ("Try again" = retry) clears `cost_alert`, `cost_hard_stop` and `unprofitable` with the cost counters (`video_retry.STALE_ATTRS`).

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

* **Alarms (admin stack `videomk-admin-<stage>`, the same SNS topic and email subscription as every other alert):** `videomk-admin-<stage>-cost-above-threshold` (metric `VideoCostAlert`, sum >= 1 in 1 hour, a video's total cost passed its soft threshold; NOT stopped), `videomk-admin-<stage>-cost-above-revenue` (metric `VideoCostUnprofitable`, 1 hour: the total passed what the person paid) and `videomk-admin-<stage>-cost-hard-stop` (metric `VideoCostHardStop`, sum >= 1 in 5 minutes). A CloudWatch alarm mails when it CHANGES to ALARM, not for each datapoint: a storm of costly videos is one email, then it returns to OK. No notification on OK. Three alarms, about USD 0.30 a month, plus 3 custom metrics (USD 0.90).
* **Digest (hourly rollup job):** one email per run that saw NEW costly videos, listing them (short id, cost, minutes, threshold, step, planner, look, resolution, outcome; at most 15 lines, the rest counted); a hard stop is in the subject. Told once per video per mark (`meta/alerts.costly_seen`).
* **Console:** rollup items `costly#<day>` (kept 90 days; fields video id, crossed at, kind, cost now, cost at crossing, threshold, cap, minutes, planner, look, resolution, step, status, failure code, outcome) and the day counts `cost_alerts`, `hard_stops`, `unprofitable`, `costly_usd`, `loss_usd`; tiles "Above threshold", "Unprofitable" and "Hard stops" (with 7-day lines), a "Costly videos" card (every cost is a total, tracked + render; an UNPROFITABLE marker; tap a row for the detail incl. render, earned and credits), and a status line when a hard stop or an alert happened today. A failed read of the engine's rows shows "no data", never zero.
* The rollup job reads only the usage-table partitions `costalert:*` (an IAM `LeadingKeys` condition), the engine functions write only those partitions (plan, beat, finalize and the render chunks: `PutItem` and `UpdateItem`, `LeadingKeys costalert:*`; the render chunks also get `GetItem` and `UpdateItem` on the videos table). No resource is added to the main stack (environment variables, policy statements on existing roles, and states of the existing workflow definition); the admin stack gets 3 alarms.

## 12. Deploy and what the owner has to do

* **Main stack (backend):** the plan, beat and finalize functions (new `costs.py`), MarkFailed, the launcher (retry and resume refusals), get-video and list-videos (new fields), the recovery decide function, the Beat state's retriers and the 4 new env variables per engine function (`HARD_VIDEO_COST_USD`, `HARD_VIDEO_COST_PER_MIN_USD`, `HARD_VIDEO_COST_CEILING_USD`, `CREDIT_VALUE_USD`), and the render chunk functions' read and update of the videos table. No new resources (the stack stays at 491/500). `cdk diff` shows environment variables, policy statements and the workflow definition only.
* **Admin stack (`scripts/admin_console.sh qa deploy`):** three alarms, the third alarm, the rollup's usage-table query statement, the new rollup/read code and the page (tiles and card). Deploy the main stack first (the engine writes the rows the console reads; the console shows "none" until then).
* **Owner steps:** confirm the SNS email subscription of the admin stack's alert topic (`hello@videomk.com`, pending since the first sign-in) or none of these alarms reaches him; open the console once to see "Costly videos". The apps do not need a release: old builds get the refusal message; the next builds should read `can_retry`, `retry_kind` and `user_message`.
* **Attention, the QA 12-minute 4K video (`59952656-488b`, tracked 1.58, render 13.00, total 14.59 against a hard cap of 9.60 and about 6.7 earned) is OVER the hard cap now that the total counts:** once the new code is deployed its next charge or render chunk fails it with `CostHardCapExceeded` (terminal, credits back, the friendly "we cannot process this video" message, no Continue); if it finishes before the deploy it only shows in "Costly videos" as unprofitable. Decide before deploying whether that video is to be left running.
* Verified here with fakes only: `tests/test_r199_cost_alarm.py` (73 tests), the R198 tests updated for the new semantics; `tests/test_planner_switch.py` and the CDK tests of the main stack run on this laptop only with the `aws_s3vectors` stub (the installed `aws_cdk` is too old), the same as before.

