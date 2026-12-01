# Pricing for the typical margin: measured cost per class and a price table (R358, 1 Dec 2026)

**Status: ANALYSIS + one read-only script.** Branch `r358-margin` (from `a85dcc4f`). No knob changed, no price changed in code, no deploy, no AWS write, spend **USD 0.00** (one scan of the QA videos table, a projection of numeric and structural fields only; the prompt, title, narration, request JSON, user ids and e-mails are never read into the output; the user id is read only to decide "test account" and only a boolean survives). Labels: **M** measured on QA rows, **R** read in code, **E** estimate.

Tool: `backend/scripts/margin_report.py` (tests `backend/tests/test_margin_report_r358.py`, 15, deterministic). `--all-in` keeps only rows that carry `c_render`; `--emit-table` prints the `price_floor_table` JSON; `--json` for the raw numbers.

## 0. The rule and the verdict

Owner rule R358: Pro USD 20 for 30 credits, Max USD 100 for 200 credits a month. After the 15 % store cut the lowest net per credit is **Max monthly 85 / 200 = 0.425** (Pro monthly 17 / 30 = 0.567). The typical margin is the target (Pro about 74 %, Max about 65 %), so **one credit may cover about USD 0.15 of real cost** (0.425 x 0.35 = 0.149; Pro: 0.567 x 0.26 = 0.147). A class needs `ceil(P90 real cost / 0.15)` credits per started minute (n >= 5), `ceil(worst x 1.3 / 0.15)` when n < 5. Real cost = `cost_usd` + `c_render` (the render is NOT inside `cost_usd`; c_stt, c_vidup, c_intake, c_script, c_speech, c_research, c_photos are) + 0.02 per video for what the row does not track.

| # | Finding |
|---|---|
| 1 | At the planned v2 price (1 credit per started minute at 1080p, 6 at 4K) the **typical** video is near or over target: whiteboard 1080p 61 % at the median, cartoon 64 %, photo montage 76 %, real stock 80 % (Max monthly). At **P90** cost the classes under the target are **whiteboard (40 %), cartoon (44 %)**, real stock (64 %) and a hair on montage (66 %). |
| 2 | Nothing measured **loses money at the median** under v2 at 1080p. Today's rule (1 per started minute) is the same price, so the same verdicts hold today; the 4K classes are priced well above their cost in v2 (6 a minute against a need of 2.2 to 4.9). |
| 3 | **Overpriced**: recording-led videos (cost 0.02 to 0.05 per started minute against 1 to 2 credits), 4K whiteboard / montage / real at 6 a minute, long-source understanding (about 3.5x), the director supplement (E, sized from estimates). |
| 4 | **Not measurable on QA** (section 5): realized margin of paying users (all 12 paid entitlements are `source: admin`, i.e. comped), dubbing, edits, failed work, attachments, source minutes per row. |
| 5 | The old floor (R321: `2 x P90 / 0.236` = 2.46 a minute for the sketch look) is **stricter than R358** (0.29 / 0.15 = 1.93). R358 replaces its constant: section 4. |

## 1. Measured cost per class (QA, all-in sample, 98 rows with `c_render`)

Sample: 364 completed, not refunded rows (22 Nov to 1 Dec 2026); **98 carry `c_render`** (since 28 Nov) and are the all-in sample (older rows omit the render, about half of the cost: they understate it, the script prints them without `--all-in` for comparison). **Test accounts: 329 of 364 rows, USD 103.11; real accounts 35 rows, USD 3.11** (all free-plan or first videos; QA has no paying customer). The cost of a class does not depend on who paid, so the class table uses every completed row; test cost is reported only as a total.

USD per video, then per STARTED minute (what a credit pays for). Charged = what the rows actually paid per started minute (older rows used other rules; not the list price). "v2" = the list price after the flip at scale 10 (credits_per_output_minute 10, credits_4k_multiplier 6), in credit-minutes. Need = P90 per minute / 0.15 rounded up to 0.1 (n < 5: worst x 1.3). Margin at Max monthly.

| Price class | n | median / video | P90 / video | max / video | median / min | P90 / min | charged / min | v2 / min | **need / min** | margin v2 at median / P90 | Verdict at v2 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| whiteboard (sketch) 1080p | 19 | 0.243 | 0.982 | 1.944 | 0.164 | 0.253 | 0.82 | 1.0 | **1.7** | 61 % / 40 % | UNDER TARGET |
| whiteboard 4K | 3 | 0.334 | 1.128 | 1.128 | 0.282 | 0.285 | 1.43 | 6.0 | 2.5 (x1.3) | 89 % / 89 % | overpriced |
| cartoon 1080p | 23 | 0.228 | 0.521 | 2.830 | 0.154 | 0.236 | 0.89 | 1.0 | **1.6** | 64 % / 44 % | UNDER TARGET |
| cartoon 4K | 6 | 3.267 | 4.323 | 4.323 | 0.544 | 0.720 | 2.44 | 6.0 | **4.9** | 79 % / 72 % | ok (tight at 12 min) |
| photo / own-media montage 1080p | 17 | 0.138 | 0.431 | 0.576 | 0.104 | 0.144 | 0.80 | 1.0 | 1.0 | 76 % / 66 % | ok |
| photo / own-media montage 4K | 7 | 1.989 | 3.439 | 3.439 | 0.331 | 0.491 | 2.50 | 6.0 | 3.3 | 87 % / 81 % | overpriced (2x) |
| real stock footage 1080p | 12 | 0.219 | 0.917 | 2.211 | 0.085 | 0.153 | 0.82 | 1.0 | **1.1** | 80 % / 64 % | UNDER TARGET (by 0.1) |
| real stock footage 4K | 1 | 1.002 | 1.002 | 1.002 | 0.251 | 0.251 | 2.25 | 6.0 | 2.2 (x1.3) | 90 % | overpriced (n = 1) |
| recording-led plain 1080p / 4K | 2 / 1 | 0.055 / 0.165 | 0.079 / 0.165 | 0.079 / 0.165 | 0.021 / 0.055 | 0.026 / 0.055 | 1.0 / 3.0 | 1.0 / 6.0 | 0.3 / 0.5 | 95 % / 94 % | overpriced (n tiny) |
| recording-led split layout | 4 | 0.039 | 0.078 | 0.078 | 0.020 | 0.039 | 1.75 | 1.0 | 0.4 (x1.3) | 95 % | overpriced |
| recording-led director extras (cutaways) | 3 | 0.031 | 0.081 | 0.081 | 0.016 | 0.027 | 2.14 | 1.0 | 0.3 (x1.3) | 96 % | overpriced |
| deck | 1 | 0.130 | 0.130 | 0.130 | 0.033 | 0.033 | 0.75 | 1.0 | 0.3 | 92 % | no data |
| long-video summarisation, per job (lv-jobs, understanding only) | 5 | 0.033 | 0.791 | 0.791 | n/a | n/a | 1 credit (median) | rule 1 per 5 source min | per job 5.3 (P90) | n/a | see section 3 |

Also from the rows (M, all-in): **length matters**. Per started minute at 1080p, minutes 4 and up cost more than 1 to 3: real stock median 0.143 vs 0.076 (+88 %, P90 0.184 vs 0.095, need 1.3 vs 0.7), cartoon 0.221 vs 0.152 (n = 3), whiteboard 0.190 vs 0.153 (n = 2). The `credits_per_output_minute_long` knob (launch value 12) is the right lever and is consistent with this; its sample is still small. The whiteboard row of R321 (n = 49 with estimated render, P90 0.270, 0.29 with allowance) is a larger sample than the 19 here: **I use the R321 number for whiteboard 1080p (need 1.9)**; the class's 4K P90 is 0.358 / 0.38 there (need 2.5).

Not in the table (no row field): **4K long**, **dubbing / second language** (no field on the row; the speech cost is `c_speech`, Polly, about 0.03 a narrated minute regardless of language, R322), **edits** (`cost_rN`, not projected; the audit measured 0.02 to 0.04 per changed chunk, E), **source minutes** per video (`c_vidup` is the cut, not the source; the audit's M figure 0.0082 to 0.0095 per source minute, USD 0.030 fixed per source, stands).

## 2. Today against the target

Today's rule (v1): 1 credit per started minute, 3 at 4K. v2 at scale 10 is the same for 1080p (10 units = 1 credit-minute) and 6 at 4K.

| Class | Today / v2 per min | Need per min | Result |
|---|---|---|---|
| whiteboard 1080p | 1.0 / 1.0 | 1.7 to 1.9 | **under the target** at P90 (typical 61 %: just under 65 %) |
| cartoon 1080p | 1.0 / 1.0 | 1.6 | **under the target** at P90 |
| real stock 1080p | 1.0 / 1.0 | 1.1 | under by a little (minutes 4+ need 1.3) |
| montage 1080p | 1.0 / 1.0 | 1.0 | on the target |
| 4K, all classes | 3 / 6 | 2.2 to 4.9 | **today (3)**: whiteboard / montage / real fine, **cartoon under** (4.9); **v2 (6)**: over target everywhere, cartoon only just enough |
| recording-led | 1.0 to 3.0 | 0.3 to 0.5 | overpriced 2x to 7x |
| sources over 20 s | v2: 1.0 unit (0.1 credit) a started minute, minimum 3 units | 0.057 credit per minute (0.0085 / 0.15), fixed 0.2 credit | overpriced about 1.75x at 0.1 credit (margin 80 %) |
| attachments | v2: 1 unit per 7 above 20 | 0.0076 credit each (0.00114 / 0.15, E) | overpriced about 1.9x (margin 81 %); E, keep until measured |
| long-video summarisation | 1 per started 5 source minutes (min 1) | 0.057 per source minute | overpriced about 3.5x (rows: 0.0085 per source minute, 2 h 1.004 = 6.7 credits, charged 24) |

**Classes that lose money**: none at the median at 1080p. The weakest is **cartoon 4K at today's 3 a minute**: revenue 1.275 a minute (3 x 0.425) against a P90 cost of 0.72 = **44 % margin at P90** (57 % at the median); v2's 6 a minute fixes it. **Under the typical-margin target at P90**: whiteboard, cartoon, real stock. A Max account that spends all 200 credits on whiteboard 1080p minutes at P90 cost pays us 200 x 0.253 = USD 50.6 against a net of 85: **40 % margin** (target 65 %).

## 3. Proposal: price table (knob values and code changes)

All numbers are runtime knobs of the plans config unless marked CODE. Credits per started minute, in credit-minutes (scale 10: x10 units).

| Item | Today / default | Proposed | Why |
|---|---|---|---|
| `credits_per_output_minute` | 10 (= 1.0) | **10** | the base: montage is on target at 1.0, real stock needs 1.1 |
| `credits_per_output_minute_long` (minutes 4+) | 0 (= base) | **12** | measured +45 to +88 % per minute beyond 3 min |
| `credits_4k_multiplier` | 6 | **4** (4.0 a minute) | 4K needs 2.2 to 3.3 per minute in 3 of 4 classes; 6 is 2x over. Floors lift cartoon |
| `price_floor` | off | **on**, new table below | per-class need above the base |
| whiteboard floor (`hd` / `4k`) | 0.29 / 0.38, margin 2, mult 2 | **0.29 / 0.38** with the new rule: 1.93 and 2.53 a minute (rounded up to units: **1.9 / 2.6**) | the same measured P90 (n = 49 / 3); the rule changes, not the data |
| cartoon floor | none | **0.24 / 0.72**: 1.6 and **4.8** a minute | P90 of 23 and 6 rows |
| real stock floor | none | **0.16 / 0.33**: 1.1 and 2.2 | P90 of 12 rows (4K: n = 1, x1.3, covered by the 4.0 base) |
| photo montage, recording-led, deck | none | **no floor** (base 1.0 already covers their need; never go under 1 credit a minute) | need 0.3 to 1.0 |
| `source_minute_credits` | 1.0 | **0.8** (0.08 credit a minute) | need 0.057, +40 % for the spread of 0.0082 to 0.0095 and the Transcribe price assumption |
| `source_min_credits` | 3 | **3** | fixed part 0.03 x 1.3 / 0.15 = 0.26 credit; 3 units is 0.3 |
| `attachments_per_credit` | 7 | **7** (unchanged until measured) | the cost is E and the cut step is not priced; do not cut a price on an estimate |
| long-video summarisation (CODE, `lv/pricing`) | 1 per started 5 source min | **1 per started 10 source min, minimum 1** | 0.057 credit a minute needed, 0.1 charged; do it only after the per-job cost is joined to its source minutes (not possible without reading the job's media list) |
| director / split supplement (CODE, `edit_director/pricing`) | 1 to 7 credits from P90 **estimates** | **leave**, re-size when 10+ measured director rows with cutaways exist | measured cost 0.016 to 0.027 per started minute, n = 3 and 4: an order of magnitude below the estimate, but too few and too short |
| `net_credit_value_usd` | 0.236 | **0.425** (Max monthly) | R358; yearly prices were not given, see section 5 |
| `cost_per_credit_usd` | 0.15 | **0.15** (already) | the target |
| plan table (CODE, `plans.PLANS`, `PRICES_USD`) | Pro 30 / 14.99, Max 120 / 39.99 | Pro 30 / 20, Max 200 / 100 | the owner rule; `engine/costs.CREDIT_VALUE_USD` 0.278 and `lv/pricing.CREDIT_NET_USD_CHEAPEST` 0.283 become 0.425 |

Resulting prices of a 1-minute, 3-minute and 8-minute video at 1080p (credits, base 1.0 and 1.2 from minute 4; floors lift to the class need): whiteboard 2 / 6 / about 16, cartoon 2 / 5 / about 13, real stock 2 / 3 / 10, montage 1 / 3 / 9, recording-led 1 / 3 / 9. At 4K: whiteboard 3 / 8 / 22, cartoon 5 / 15 / 39, other 4 / 12 / 32 (4.0 a minute, long rate 0 so flat).

### How `price_floor` becomes the owner's rule (CODE, `common/price_floor.py`)

Today: `credits = max(base x mult, margin x p90_usd_per_min x minutes / net_credit_usd)` with margin 2 and net 0.236. The R358 rule is the same arithmetic with the margin folded into one number:

    floor credits = ceil( P90 USD per started minute x minutes / usd_per_credit )       usd_per_credit = net_per_credit x (1 - target_margin) = 0.425 x 0.35 = 0.149 ~ 0.15

* new knob `price_floor_usd_per_credit` (0.15, in credits of scale 1; divided by `credit_scale` like `net_credit_value_usd` is); when it is set the `margin` and `net_credit_value_usd` pair is ignored for the floor (kept for the R199 "unprofitable" check). `mult` stays as a safety minimum (set to 1 for the new classes; the sketch look keeps 1.0 too: R321's "2x today" was the old rule).
* `floor_credits` returns `by` ("cost" / "multiplier") and `need` as now; add the `basis` (P90 or worst x 1.3, n) to the `floor` info line so the "Why N credits?" sheet and the receipts can show it.
* `DEFAULT_TABLE` gains the classes of section 3; `HOLDABLE` stays the looks Auto can choose (whiteboard, cartoon, real); `class_for_request` already answers the look. Montage and recording-led need no row.
* the table is fed by the script: `margin_report.py --all-in --emit-table` prints `{class: {mult, hd, 4k}}` from the rows (P90, or worst x 1.3 when n < 5), valid for `price_floor.clean_table`; a test proves it. Re-run it weekly and review the diff before `plans_admin.py config set price_floor_table ...`.
* **Pro** (74 %) needs only 0.147 per credit (the same table within 2 %): one table serves both; the Max rule is the stricter.

## 4. The margin report script

`python backend/scripts/margin_report.py [--stage qa] [--since YYYY-MM-DD] [--all-in] [--no-lv] [--emit-table] [--json]`

* one scan of the stage's videos table with a **projection** (status, created_at, look, resolution, duration, credits charged / free, cost fields, c_render, c_stt, c_vidup, c_script, c_intake, c_polly, plan, edit_route ...); plus the entitlements (`user_id`, `source`), the account flags (`unlimited`, `test_account`) and the lv-jobs counters. Never the prompt, request JSON, title, narration, e-mail.
* **test accounts**: entitlement source `admin`, flags `unlimited` or `test_account`, a row whose plan is `test`, the `qa-selft` users. Only the boolean is kept, never printed; their cost is printed once as "test cost".
* prints per class (n, median, P90, max per video and per started minute, charged per minute, v2 price, need, margin, verdict) and per plan (real accounts only: credits, cost, revenue at the monthly net, margin; free plan is cost only, free credits are not revenue).
* verdicts: LOSES MONEY (Max pays less than the median cost), UNDER TARGET (below the need), OVERPRICED (above 1.5x the need), ok.
* on prod it needs the same tables (`videomk-prod-...`; `--stage prod --profile <prod profile>`); read-only.

## 5. What I could not measure

* **Realized margin of real paying users**: QA has none (12 of 12 entitlements are `source: admin`; the 35 real-account rows are free videos). The plan section of the report is ready for the prod stage.
* **Yearly plans** (R358 gives monthly prices only): Max yearly nets less per credit; at 0.425 for monthly the yearly would need a lower cost per credit. Needs the yearly prices.
* **Dubbing / second language**, **edits** (`cost_rN`), **failed and cancelled work** (refunded, so excluded: the cost of a late cancel is sunk, audit 4.80 to 10.00 worst case), **cost per source minute and per attachment** (the audit's M and E figures, not per row), **long-video summarisation per source minute** (the job's media list would have to be read; a cost per job without its minutes cannot be compared with a per-minute price: 5 done jobs, P90 0.79).
* **4K and 4+ minute classes** have n of 1 to 7 and a mix; every row marked x1.3 is a safety-factor estimate. A real study (10 rows per class) would cost about USD 8 to 12 of render and is not run (cap USD 1 per agent).
* QA videos are our own prompts, mostly 30 to 90 s; a customer mix with more 4K or 8-minute videos moves the P90.
* The 0.02 allowance per video is an estimate (plan function compute, failed render attempts); the render price per GB-second is the list price of x86 Lambda.
