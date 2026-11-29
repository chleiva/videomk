# Long-video summarization, slice 5a: real Transcribe price, job cap, Bedrock calibration, plan-limit tolerance, deduped timeline (R189, 29 Nov 2026)

Cause: the live 30-minute test on QA (job `12782bba...`, 30.27 min, real cost **USD 0.245**, booked in code 0.79, cap 1.26, refused on Pro with "allows 30 min" until it was run on a Max test account). Spend of this slice: **USD 0.00** (tests and CDK only, no live job).

## 1. Transcribe price: 0.024 -> 0.006 per minute

The AWS Price List (service code `transcribe`, usage type EU-TranscribeAudio, eu-west-1, flat, effective 2026-11-01) says **USD 0.0001 per second = 0.006 per minute**. `lv/stt.py LV_TRANSCRIBE_USD_PER_MIN` now defaults to 0.006 (env override kept; the 15 s minimum billed per job is kept). Pricing, the job ledger, the cap and the quote all read that one constant. The live job's 1,820 billed seconds are USD 0.182, not 0.728.

## 2. Job hard cap: `0.05 + 0.025 per source minute` (was 0.05 + 0.04)

| source minutes | cap | estimate, profile B (1080p, render 10 %) | cap / estimate | estimate, worst profile C (4K HEVC 10-bit) | cap / estimate |
|---|---|---|---|---|---|
| 5 | 0.175 | 0.061 | 2.9x | 0.079 | 2.2x |
| 30.27 | **0.807** (was 1.261) | 0.284 | 2.8x | 0.350 | 2.3x |
| 60 | 1.55 | 0.553 | 2.8x | 0.683 | 2.3x |
| 120 | 3.05 | 1.096 | 2.8x | 1.355 | 2.3x |

About 3x the estimate for any length (3.3x the real cost of the live job), so a job that runs normally never meets it, while a runaway (a retried paid step) still stops at about three complete jobs of spend. The guard books estimates before each paid step as before; the tests (`test_lv_handlers.py` hard-cap tests, parallel guards) pass unchanged. Resume cap = money already spent + the cap of the redone videos (same rule).

## 3. Bedrock estimate calibration (`lv/pricing.py`)

Measured Bedrock cost of the real jobs (timeline + selection): 33 s clip 0.0121, 5 min 0.0221 (slice 1), 12.15 min 0.0520 (slice 3, eleven concatenated clips: profile C), 30.27 min 0.0511 (live test). Old constants: 30-minute estimate 0.113 (2.2x), the 33-second one 0.007 (0.6x, too LOW). New: timeline tokens in `2000 + 350 per minute`, out `400 + 50 per minute` (per 30-minute window, times the profile factor), selection unchanged, and **`BEDROCK_SAFETY = 1.4`** on both parts. Estimate / real: 33 s **1.48x**, 5 min **1.34x**, 12.15 min (C) **1.36x**, 30.27 min **1.82x** (the 30-minute job is cheaper per minute than shorter ones, a linear fit cannot follow that; it errs on the high side). Deterministic, tests pin the four points (>= 1.3x, <= 1.9x). Estimate of the live job at the real price: 0.281 against a real 0.245 (1.15x).

## 4. Margin table (cheapest net credit 0.283; D1 price rule unchanged)

| minutes (credits) | realistic cost (B, 1 selection, render 10 %) | per credit | margin | worst (C, 4K HEVC 10-bit, 3 selections) | per credit | margin |
|---|---|---|---|---|---|---|
| 1 (1) | 0.025 | 0.025 | 11.1x | 0.054 | 0.054 | 5.2x |
| 5 (1) | 0.061 | 0.061 | 4.6x | 0.107 | 0.107 | **2.6x** (tightest cell: one credit buys a whole 5 minutes) |
| 10 (2) | 0.106 | 0.053 | 5.4x | 0.174 | 0.087 | 3.2x |
| 30 (6) | 0.281 | 0.047 | 6.0x | 0.433 | 0.072 | **3.9x** |
| 30.27 (7) | 0.284 | 0.041 | 7.0x | 0.436 | 0.062 | 4.5x |
| 60 (12) | 0.553 | 0.046 | 6.1x | 0.826 | 0.069 | 4.1x |
| 120 (24) | 1.096 | 0.046 | 6.2x | 1.611 | 0.067 | 4.2x |

At the old 0.024 the margin of the same rows was about 2x. Tests: `test_lv_pricing.py` (margin bounds, the live job, the old price still reachable with the env var).

## 5. Plan-limit tolerance ("features are not blocked, they are priced")

A video is within the plan limit when **duration <= limit + max(90 s, 3 % of the limit)**: Free 5:00 -> 6:30, Pro 30:00 -> 31:30, Max 120:00 -> 123:36. One function, `lv/pricing.within_plan_limit` (`limit_allowed_seconds`), used by `pricing.quote` AND by the launcher side `common/lv_credits.reserve/quote_check` (which build their limits from `pricing.quote`, so there is no second copy). **Credits still follow the real length** in started 5-minute blocks: 30.27 min = 7 credits, as quoted. The quote carries `max_video_minutes` (the plan's 30) and the new `max_video_minutes_allowed` (31.5); the 403 `plan_limit` carries both too; an issue text says "the pro plan allows 30 min per video (31.5 min with the usual tolerance)". Boundary tests: 30:00 ok, 31:30 ok, 31:31 refused, Free 5:00 / 6:30 ok / 6:31 refused, Max 120:00 / 123:36 ok / 123:37 refused (`test_lv_pricing.py`, `test_lv_credits.py` with the wallet on moto, `test_lv_api.py`).

## 6. Timeline dedupe before the selection prompt (`lv/entries.merge_identical`)

Consecutive entries with the same normalised text (title without a `(i/n)` suffix + summary, lower case, letters and digits) become ONE entry spanning the run (first id, `merged_ids`, importance = highest, speakers/topics = union, `cut_points` = the original boundaries inside it). The selection prompt shows `[e1-e6] 0-267.2 importance 1 Event title card: ... (cut points 44.53, 89.07, ...)`, so the boundaries chosen by the 45 s split (sentence ends, scene cuts, pauses) stay visible. `timeline.json` still holds the split entries (the split logic and the validators are unchanged); the merge happens inside `passes.selection_user`. No prompt rule was added. **Recorded live timeline (`result_v1.json`): 45 entries -> 13, timeline text in the prompt 10,520 -> 3,454 characters (-67 %)**; the closing footage text appears once instead of five times, the title card once instead of six. Tests: `test_lv_entries.py` (merge, neighbours only, the recorded timeline from `tests/fixtures/lv/live_2026-11-29/lv_live_a_timeline.json`, split still works).

## 7. Deploy

Lv stack `videomk-qa-lv` only (pricing, cap, stt constant, tolerance in the API function, dedupe in select). The launcher-side tolerance (`common/lv_credits.py`) lives in the MAIN stack: until the lead deploys it, a Pro quote through the launcher still refuses 30:16 (the old limit rule); the lv API's own plan-limit response already shows `max_video_minutes_allowed`.

Evidence: label `lv-slice5a-targeted` (351 passed: all `test_lv_*.py` plus `test_i18n.py`).
