# Cost against price, everything we sell (R322, audit, 1 Dec 2026)

**Status: AUDIT ONLY.** Branch `cost-audit-r322`. No product code, no knob, no price changed. No paid call (USD 0.00 of model, speech, Transcribe or render). QA read-only: DynamoDB scans, CloudWatch Lambda metrics, 4 Cost Explorer reads (about USD 0.04). Labels: **M** measured, **L** list price or constant in code, **E** estimate. The numbers come from `backend/scripts/cost_audit_r322.py` (read-only, prints aggregates only).

## 0. Verdict (12 lines)

1. **The 2x rule is not met almost anywhere.** At the worst credit value (USD 0.236 net, Max yearly) 61 of the 88 measured videos earn less than 2x their cost and 11 earn less than their cost. Median ratio 1.64, tenth-worst 0.97.
2. **No segment with a usable sample passes 2x at P90.** Best: real footage 1080p at 1.3. Worst: cartoon 4K 0.69, sketchboard 1080p 0.89, cartoon presenter 1080p 0.66 (one outlier in nine).
3. **Why:** the price is 1 credit a minute for every look and 3 for 4K. The cost is not flat: sketchboard costs USD 0.27 a minute at P90, real footage 0.18, cartoon 4K 1.03.
4. **Render is 62 % of all cost** (80 % at 4K). The 30 Nov move to ARM cuts it by about a third; with that, cartoon 4K is still 0.85 and sketchboard 0.80 (the sketchboard is model cost, not render).
5. **Retries and repairs** are 4 % of cost overall, but **26 to 30 % of a sketchboard video** and up to 34 % of one video. They are on the row, so the measured cost already includes them.
6. **What the row does not see:** about 30 % of the AWS bill for models, speech and compute on 28 to 30 Nov is on no video row. Part is our own testing; the structural part is about USD 0.04 a video plus re-run render chunks and timed-out model calls.
7. **Refunded videos:** we kept USD 10.05 of cost on 12 refunded rows (9 % of tracked cost; one 12-minute 4K video is USD 8.33 of it). Price must carry about 5 %.
8. **Free to the person, paid by us:** edits (a measured 4K edit cost USD 0.60), long videos attached in Create (digest, P90 USD 0.021 a source minute), My media analysis, dictation. Only the standalone long-video service passes 2x.
9. **The credit is worth less than the code says** in the UK and EU (VAT inside the shelf price: 0.21 to 0.23) and at Apple's standard 30 % (0.194). The AWS bill also carries 20 % tax (USD 51 in November); if we cannot reclaim it, every cost here is 1.2x.
10. **Recommended price (x10 ledger, per started minute):** real footage and photos 18, cartoon 20, sketchboard 25; 4K: real 40, sketchboard 35, cartoon 75. Today all are 10 and 30. Section 5.
11. **Samples are small and are our own tests** (75 of 88 on test accounts, four days, 4K over-represented). Treat the table as a floor to re-measure after two weeks of real use, not as final prices.
12. **Guardrails proposed:** a nightly cost-per-minute against price check per look and resolution in the admin console, a unit test that fails when a rate is under 2x the stored P90 table, and a repair budget per video. Section 7.

## 1. How it was measured

- **Videos table (QA), 370 rows, 22 Nov to 1 Dec 2026.** 353 with a status, 344 complete. Only **88 complete rows carry the render cost** (`c_render` is written since 28 Nov, R199). Those 88 are the all-in sample; cost = `cost_usd + c_render`. The other 256 are used only for the model and speech part.
- **Revenue** = the credits of the live rule (1 per started minute asked, x3 at 4K, `wallet.py:68-75`) x USD 0.236. The credits really charged differ on 7 of 88 rows (test accounts). Free credits are counted as if paid: the question is whether the price covers the cost.
- **Cost per minute** is per STARTED minute (what is charged), so a 30 second video counts as one minute.
- **P90** is nearest-rank: with n under 10 it is the worst video of the group.
- **Not typical:** 75 of 88 rows are test accounts, 11 Free, 2 Pro. Many are the lead's and agents' checks of new looks (cartoon 4K, 12-minute runs). 19 of 88 are 4K. No 720p video is in the all-in sample. One deck video, without render. Deleted videos are gone from the table.
- **Render price in the sample is x86.** ARM started late on 30 Nov (100,432 of 1,786,935 GB-seconds that day, M from the bill). Section 2.3 shows the same table with the render of older rows x 0.65 (R295 measured 30 to 42 % lower) and USD 0.04 a video added for untracked work.

## 2. (a) The measured table

Tracked money in the all-in sample: USD 61.88. **Render 62 %, script 23 %, speech 8 %, research 4 %, own clips 1 %, own photos 1 %,** digest, stock and dictation under 1 % each.

### 2.1 By look and resolution (as measured, x86 render)

| Look / resolution | n | Cost per min P50 | P90 | Max | Revenue per min | Ratio P50 | Ratio P90 | Retry + repair share | Render share | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| Real, stock footage / 1080p | 11 | 0.121 | 0.179 | 0.183 | 0.236 | 1.95 | 1.32 | 14 % | 33 % | under 2 |
| Real + own photos or clips / 1080p | 10 | 0.115 | 0.174 | 0.187 | 0.236 | 2.05 | 1.36 | 0 % (n 1) | 19 % | under 2 |
| Real, own media only / 1080p | 6 | 0.111 | 0.194 | 0.194 | 0.236 | 2.12 | 1.21 | 2 % | 31 % | under 2, n small |
| Cartoon, conversation / 1080p | 14 | 0.208 | 0.221 | 0.234 | 0.236 | 1.13 | 1.07 | 0 % | 51 % | under 2 |
| Cartoon, presenter / 1080p | 9 | 0.124 | 0.356 | 0.356 | 0.236 | 1.91 | **0.66** | 5 % | 49 % | **under 1** (P90 is one video) |
| Sketchboard (whiteboard) / 1080p | 19 | 0.214 | 0.265 | 0.298 | 0.236 | 1.10 | **0.89** | 30 % (n 4) | 10 % | **under 1** |
| Real, stock footage / 4K | 1 | 0.327 | 0.327 | 0.327 | 0.708 | 2.16 | 2.16 | 10 % | 66 % | n = 1 |
| Real + own media / 4K | 3 | 0.260 | 0.381 | 0.381 | 0.708 | 2.72 | 1.86 | 0 % | 52 % | under 2, n small |
| Real, own media only / 4K | 4 | 0.406 | 0.583 | 0.583 | 0.708 | 1.75 | 1.21 | 1 % | 79 % | under 2, n small |
| Cartoon, conversation / 4K | 8 | 0.695 | 1.030 | 1.030 | 0.708 | 1.02 | **0.69** | 1 % | 83 % | **under 1** |
| Sketchboard / 4K | 3 | 0.314 | 0.369 | 0.369 | 0.708 | 2.25 | 1.92 | 17 % | 60 % | under 2, n small |
| **All 1080p** | 69 | 0.146 | 0.240 | 0.356 | 0.236 | 1.62 | **0.98** | 9 % | 34 % | **under 1** |
| **All 4K** | 19 | 0.406 | 0.861 | 1.030 | 0.708 | 1.75 | **0.82** | 2 % | 80 % | **under 1** |

The full table by look x length x resolution (25 segments, most with n of 1 to 4) is in Appendix A.

### 2.2 By length and by aspect

| Group | n | Cost per min P50 | P90 | Ratio P50 | Ratio P90 | Note |
|---|---|---|---|---|---|---|
| 1 min (includes 30 s videos) | 59 | 0.151 | 0.298 | 1.99 | 1.01 | |
| 2 to 3 min | 14 | 0.167 | 0.327 | 1.90 | 0.97 | |
| 4 to 6 min | 9 | 0.583 | 0.861 | 1.03 | 0.70 | 7 of 9 are 4K: this is resolution, not length |
| 7 to 12 min | 6 | 0.234 | 0.694 | 1.64 | 0.55 | n small; 2 are 4K |
| 16:9, 1080p | 26 | 0.157 | 0.216 | 1.51 | 1.09 | |
| 9:16, 1080p | 25 | 0.137 | 0.260 | 1.72 | 0.91 | |
| 4:5, 1080p | 15 | 0.133 | 0.243 | 1.78 | 0.97 | |
| 1:1, 1080p | 3 | 0.197 | 0.223 | 1.20 | 1.06 | n small |

Within one look and resolution the cost per minute does not clearly rise with length (sketchboard 0.24 at 1, 3 and 8 minutes; cartoon 1080p 0.21 to 0.23). Length is not the driver. **Look and resolution are.** Aspect is not a driver either.

Model and speech part only, older rows (no render, 22 to 27 Nov, M): sketchboard P50 0.177 / P90 0.259 a minute (n 31); cartoon conversation 0.085 / 0.113 (n 12); real 0.101 / 0.120 (n 9); look not recorded 0.059 / 0.123 (n 169). The sketchboard figure is stable across both samples.

### 2.3 Same table with ARM render and untracked work (sensitivity, E)

Render of rows before 1 Dec x 0.65; + USD 0.04 per video.

| Look / resolution | n | Cost per min P50 | P90 | Ratio P90 | Credits per min needed for 2x (today's credits) |
|---|---|---|---|---|---|
| Real (all three kinds) / 1080p | 27 | 0.145 | 0.198 | 1.19 | 1.7 |
| Cartoon (both) / 1080p | 23 | 0.177 | 0.226 | 1.04 | 1.9 (presenter alone: 2.8) |
| Sketchboard / 1080p | 19 | 0.243 | 0.295 | 0.80 | 2.5 |
| Real (all) / 4K | 8 | 0.294 | 0.424 | 1.67 | 3.6 |
| Sketchboard / 4K | 3 | 0.290 | 0.300 | 2.36 | 2.5 |
| Cartoon / 4K | 8 | 0.497 | 0.837 | 0.85 | 7.1 |

Short videos get worse in this view (the fixed USD 0.04 weighs on one minute) and 4K gets better.

### 2.4 Retries and repairs (M, 49 rows with planner stage costs)

- Stages that exist only because a first answer was not good enough (`s1r`, `s2r`, `.fix`, `.retry`, `+retry`): USD 2.14 = **3.9 % of all-in cost, 22.7 % of script cost.**
- Per video: P50 0 %, P90 18 %, max 34 % of the video's all-in cost.
- **Sketchboard 1080p: 30 %** (n 4 with stage detail; the 8-minute sketchboard of the alert: 34 %).
- Limits in code: 2 patch rounds per stage and per section, one re-ask of a cut-off answer at 1.5x tokens. They multiply with the sections of a long video. There is no repair budget per video; only the hard cap (USD 3.00 or more) stops it.
- 7 rows were resumed or retried by the person; their cost (USD 13.27) includes the earlier attempts.

### 2.5 Failures and refunds (M)

| What | n | Credits returned | Cost we kept |
|---|---|---|---|
| Complete, then refunded (cancel, goodwill) | 3 | 29 | USD 9.70 (one 12-minute 4K video: 8.33) |
| Failed, refunded | 7 | 22 | USD 0.35 |
| Rejected | 2 | 1 | USD 0.00 |

USD 10.05 of USD 106.55 tracked = 9.4 %; without the one big video 1.7 %. A refund returns every credit and we keep nothing (`mark_failed_handler.py`, `video_retry.py`).

### 2.6 Other paid things (M unless marked)

| Thing | Sample | Cost | Charged today | Ratio at 0.236 |
|---|---|---|---|---|
| Standalone long-video summary | 6 done jobs: 17 credits, cost USD 1.49; 6 failed or cancelled: cost 0.26, 22 of 31 credits returned | 0.0082 to 0.0095 per source minute on long sources (docs, M); the QA jobs are short test sources where the fixed part dominates | 1 credit per started 5 source minutes | 2.7 on done jobs, 2.3 with the failed ones; about 5 on a long source |
| Long video attached in Create (digest) | 22 digests, 42 source minutes, USD 0.43 | P50 0.015, **P90 0.021 per source minute** | **0** (v2 line is dark) | 0 |
| Own clip analysis | 179 clips, USD 0.89 | P50 0.0038, **P90 0.0097**, max 0.0144 per clip | 0; inside the video's cost when used (USD 0.10 never reached a video) | inside the video |
| My media video add | 177 videos, USD 0.46 | P50 0.0027, P90 0.0037 | 0 | 0 |
| Dictation | 29 clips, 976 s, USD 0.073 | 0.0045 a minute (L) | 0; Pro 600 s, Max 1,200 s a day | plan cost: worst case USD 1.35 (Pro) / 2.70 (Max) a month |
| Edit and publish | 8 rows, model and speech USD 0.052 in total; render of edits is not recorded per revision | a measured 8-scene edit of a 5-minute 4K video: about USD 0.60 (docs, M) | **0** (`edit_pricing_on` false), 60 edits a day | 0 |
| Recording-led video (R314) | none built | 0.02 to 0.08 per output minute (E); Transcribe 0.006 a minute settled on the bill | 1 credit a minute (proposal) | 3 to 12; **a 60-minute recording cut to 3 minutes costs 0.36 to 1.44 against 0.71: fails** |
| Free account | n/a | 4 credits a week x cost per minute: USD 0.60 to 1.20 a week (E from 2.1) | 0 | marketing; knobs not touched |

## 3. (b) Every segment under 2x at P90, and the gap

Gap = extra revenue per minute needed for 2x at the measured P90, at USD 0.236.

| Segment | n | Ratio P90 | Revenue per min now | Needed (2 x P90) | Gap per min | In today's credits |
|---|---|---|---|---|---|---|
| Cartoon / 4K | 8 | **0.69** | 0.708 | 2.060 | 1.352 | 3 -> 8.7 |
| Cartoon presenter / 1080p | 9 | **0.66** | 0.236 | 0.712 | 0.476 | 1 -> 3.0 (one outlier; P50 needs 1.1) |
| Sketchboard / 1080p | 19 | **0.89** | 0.236 | 0.530 | 0.294 | 1 -> 2.2 |
| Cartoon conversation / 1080p | 14 | 1.07 | 0.236 | 0.442 | 0.206 | 1 -> 1.9 |
| Real, own media only / 4K | 4 | 1.21 | 0.708 | 1.166 | 0.458 | 3 -> 4.9 |
| Real, own media only / 1080p | 6 | 1.21 | 0.236 | 0.388 | 0.152 | 1 -> 1.6 |
| Real, stock / 1080p | 11 | 1.32 | 0.236 | 0.358 | 0.122 | 1 -> 1.5 |
| Real + own media / 1080p | 10 | 1.36 | 0.236 | 0.348 | 0.112 | 1 -> 1.5 |
| Real + own media / 4K | 3 | 1.86 | 0.708 | 0.762 | 0.054 | 3 -> 3.2 |
| Sketchboard / 4K | 3 | 1.92 | 0.708 | 0.738 | 0.030 | 3 -> 3.1 |

**Under 1.0 at P90 (loses money on the worst tenth): cartoon 4K, sketchboard 1080p, cartoon presenter 1080p.** Free to the person with a real cost (ratio 0): edits, digest of long attached videos, My media analysis. Not measurable: 720p, deck with render, translation.

The same rule at other credit values (credits per minute needed for sketchboard 1080p, P90 0.265): Pro monthly 0.425 -> 1.25; Max monthly 0.283 -> 1.9; Max yearly 0.236 -> 2.25; Max yearly EU after VAT 0.21 -> 2.5; Max yearly at a 30 % store fee 0.194 -> 2.7.

## 4. (c) Costs the ledger does not see

### 4.1 The AWS bill, November 2026 (M, Cost Explorer; December has no data yet)

| Service | USD | On video rows? |
|---|---|---|
| Claude Sonnet 5.5 (Bedrock) | 123.77 | partly (`c_script`, `c_research`, ...) |
| AWS Lambda | 71.25 | render chunks and finalize since 28 Nov; nothing before |
| **Tax (20 %)** | **51.14** | **no** |
| Amazon Polly (generative 20.81) | 21.64 | partly (`c_speech`) |
| Luma Ray2, Stability images, GPU EC2 | 18.00 | no: catalogue and experiments, not per video |
| KMS 4.65, DynamoDB 4.13, Secrets 3.30, CloudWatch 0.76, S3 0.73, Route 53 0.51, Step Functions 0.47, API Gateway 0.09 | 14.64 | no |
| Claude Haiku 5.5 | 3.27 | partly |
| Amazon Transcribe (19,477.7 s) | 1.59 | lv and digest ledgers 1.42, dictation 0.07 |
| Claude Sonnet 4.6, Cohere Embed 4 | 1.29 | no |
| **Total** | **306.88** | tracked on surviving rows: 65.63 + 38.08 = **103.71 (41 % before tax)** |

CloudFront and data transfer: USD 0.00 billed (inside the free allowance at QA volume).

### 4.2 The clean window: 28 to 30 Nov (render on the rows)

| Service | Bill | On video rows | Not on any row |
|---|---|---|---|
| Claude models | 31.06 | 17.66 | **13.40 (43 %)** |
| Lambda | 49.45 | 38.08 | **11.37 (23 %)** |
| Polly | 6.85 | 5.25 | 1.60 (23 %) |
| Transcribe | 1.59 | about 1.5 in the lv, digest and dictation ledgers | about 0.1 |
| **Total** | **88.95** | about 62.5 | **about 26.5 (30 %)** |

Where the unattributed part is (M where a number is given):
1. **Lambda by function** (CloudWatch, 28 to 30 Nov): render chunks 2.55 million GB-seconds = 88 % of Lambda. The rows hold 2.28 million. **About 10 % of render compute is on no surviving row:** deleted test videos, chunks that ran twice (a retried chunk is counted once by design: `render_chunk_handler.py:125`), watermark passes of edits.
2. **Steps never counted on a row:** plan USD 0.62, beat 0.53, audio 0.21, clip analysis compute 1.09, long-video functions 0.40, APIs about 0.2 in three days. About **USD 0.03 a video.** `v2_beat` failed 242 of 2,648 calls (9 %), `v2_finalize` 11 of 147: paid compute, retried by Step Functions.
3. **Model calls with no row:** videos deleted since, the agents' own evaluations and replays from laptops, catalogue jobs, admin and brief calls. Also structural and invisible: a model call that passes the 420 s read time-out is asked again by the SDK (`llm.py:166`, 2 attempts) and the first answer is paid but never counted. Throttled calls are not billed. I could not split testing from structural with the bill alone.
4. **Shared services that grow with use:** DynamoDB, Step Functions, S3 = USD 5.33 for 358 videos = **USD 0.015 a video.** KMS, Secrets and Route 53 (USD 8.5 a month) are fixed.
5. **Refunded videos:** section 2.5, 9.4 % of tracked cost.
6. **Tax:** 20 % on every line. Ask the accountant whether it is reclaimed.

**Working number for pricing (E): + USD 0.04 a video for untracked work, + 5 % for refunds.** Upper bound if all the unattributed spend were product cost: + 41 %.

## 5. (d) Every price rule

Live = charged today on QA and what released apps compute. Dark = built, behind a knob.

| # | Charges for | Formula | Where | Depends on look / resolution / source minutes / attachments | State |
|---|---|---|---|---|---|
| 1 | A video | ceil(minutes asked), 1 to 12, x 3 at 4K, x `credit_scale` (1) | `common/wallet.py:68-75`, `sf_launcher.py:878-907`, `quote_api.py:317` | no / 4K only / no / no | **Live** (`pricing_model` v1) |
| 2 | Auto length | (photos x 3 s + clip time + moments) / 0.85, floor 30 s, then rule 1 | `common/auto_length.py`, `quote_api.py:180` | no / no / no / sets the minutes | Live |
| 3 | Deck to video | rule 1 on the length the slides give | `sf_launcher.py:531`, `decks_api.py:128` | no | Live |
| 4 | Video, price list v2 | min(m,3) x 10 + (m-3) x long rate; 4K x 6; + sources; + attachments; rounded up once | `common/pricing.py:94-161` | no / 4K x 6 / yes / yes | Dark |
| 5 | Long attached video (v2) | per video over 20 s: max(3, started minutes x 1) reference credits, 240 min cap | `pricing.py:124-130` | source minutes | Dark; **today free** |
| 6 | Attachments (v2) | ceil((photos + videos - 20) / 7) reference credits | `pricing.py:131-133` | attachments | Dark; today free |
| 7 | Standalone long-video summary | 1 credit per started 5 source minutes per video, min 1; half back if degraded | `lv/pricing.py:49-54`, `lv/jobs.py:221-247` | source minutes | Live |
| 8 | Edit and publish | scenes x 2 (4K x 6), voice-only 0.5, added seconds at the minute rate, min 10, cap 0.6 x a new video (reference credits) | `pricing.py:179-233` | 4K | Dark; **today free** |
| 9 | Try again after a failure | charged again at rule 1 (the failed try was refunded); at most 3 | `video_retry.py:358-372` | as rule 1 | Live |
| 10 | Resume from where it stopped | 0; at most 3; automatic recovery capped at USD 0.60 | `video_retry.py:425-428`, `recover_handler.py:25-34` | n/a | Live |
| 11 | Failure, rejection, cancel while making | full refund, once | `mark_failed_handler.py:35`, `wallet.py:580`, `video_retry.py:702-767` | n/a | Live |
| 12 | Staged cancel, 10 s grace window | keep the share of the stages started | `common/stage_cancel.py`, `common/grace.py` | n/a | Dark |
| 13 | Experimental refund (R277) | one finished cartoon video per account, within 14 days, full | `experimental_refund.py` | look | Dark |
| 14 | Free allowance | 2 welcome + 4 a week; 15 free credits a day for everybody; first videos 100 a day; 3 claims per IP a day | `common/plans.py` KNOBS | n/a | Live (not touched) |
| 15 | Dictation, clip analysis, My media, share, download, brief, research | 0; limited per plan and per day | `plans.py:33-43`, knobs `stt_*`, `vidup_*` | n/a | Live, free |

**What a credit is worth (nothing is on sale yet: `PURCHASES_LIVE = False`):**

| Product | Price USD | Credits | Gross per credit | Net at 15 % | Net at 30 % | Net EU (VAT in price, 15 %) |
|---|---|---|---|---|---|---|
| Pro monthly | 14.99 | 30 | 0.500 | 0.425 | 0.350 | not in the docs |
| Pro yearly | 149.99 | 360 | 0.417 | 0.354 | 0.292 | not in the docs |
| Max monthly | 39.99 | 120 | 0.333 | 0.283 | 0.233 | 0.26 |
| **Max yearly** | 399.99 | 1,440 | 0.278 | **0.236** | **0.194** | **0.21** |
| Pack 20 (inactive) | 9.99 | 20 | 0.500 | Apple 0.425, Google 0.375 (25 % on one-time products), web 0.470 | 0.350 | n/a |
| Pack 45 (inactive) | 19.99 | 45 | 0.444 | Apple 0.378, Google 0.333, web 0.425 | 0.311 | n/a |

- 0.278 is the gross Max yearly credit; 0.236 = 0.278 x 0.85 is what the alarm uses now (`engine/costs.py:25`, knob `net_credit_value_usd`). The alarm text in `admin_stack.py:302` still says 0.278.
- 15 % at Apple needs the Small Business Program; enrolment is still open on the go-live list. Without it the first year is 30 %.
- `lv/pricing.py:23` calls 0.283 the cheapest credit. It is not (0.236), so long-video margins there are overstated by 17 %.
- Plans are sold as bundles. A plan that is not fully used earns more per credit used. The rule is tested at full use, as the owner asked.

## 6. (e) Recommended credits

Rule used: credits per started minute >= 2 x P90 cost per minute / 0.236, with the measured table (2.1), checked against the ARM view (2.3), rounded up. Written in the x10 ledger (10 = one of today's credits), because the answers are not whole credits. Money = Pro monthly shelf price (USD 0.50 a credit of today) and Max monthly (0.333).

| What | Today | Recommended | For the person: 1 minute at Pro / Max monthly | Ratio P90 after (measured / ARM view) | Confidence |
|---|---|---|---|---|---|
| Real footage, stock or own photos and clips, 720p and 1080p | 10 | **18** | 0.50 -> 0.90 / 0.33 -> 0.60 | 2.2 to 2.4 / 2.1 | medium (n 27) |
| Cartoon, 1080p | 10 | **20** | 0.50 -> 1.00 / 0.33 -> 0.67 | 2.1 / 2.1 (presenter outlier: 1.3) | medium (n 23); watch the presenter with board |
| Sketchboard, 1080p | 10 | **25** | 0.50 -> 1.25 / 0.33 -> 0.83 | 2.2 / 2.0 | medium (n 19 + 31 older rows agree) |
| Real, 4K | 30 | **40** (50 before ARM) | 1.50 -> 2.00 / 1.00 -> 1.33 | 1.6 / 2.2 | low (n 8) |
| Sketchboard, 4K | 30 | **35** | 1.50 -> 1.75 / 1.00 -> 1.17 | 2.2 / 2.8 | low (n 3) |
| Cartoon, 4K | 30 | **75** (90 before ARM) | 1.50 -> 3.75 / 1.00 -> 2.50 | 1.7 / 2.1 | low (n 8); or keep 4K off for cartoon until render cost falls |
| Long video attached in Create | 0 | **2 per started source minute, min 3** (the dark knob says 1) | a 10-minute source: 0 -> 2 credits of today (USD 1.00 at Pro) | 2.2 at P90 0.021 | medium (n 22, short sources) |
| Standalone long-video summary | 20 per 5 source min | **no change** | n/a | 2.3 to 5 | medium |
| Own clips above the free 20 | 0 | **1 per clip**; photos 1 per 7 (as the dark knob) | 30 clips: +1 credit of today | 2.4 at P90 0.0097 | medium (n 179) |
| Edit and publish, 1080p | 0 | **2 per changed scene, min 10** (the dark rule) | one scene: 0 -> 1 credit of today | about 2.1 (E) | low |
| Edit and publish, 4K | 0 | **20 per changed scene** (the dark rule gives 12) | 8 scenes: 0 -> 16 credits of today, capped at 0.6 x a new video | about 2 (E) | low |
| Recording-led video (R314) | n/a | the look's minute rate + the source-minute line above for recordings over 3 minutes | n/a | 3 or more (E) | none measured |
| Minutes 4 to 12 | same as 1 to 3 | **no long rate**: no evidence that a minute costs more in a long video | n/a | n/a | low (n 15) |
| Dictation, My media add, share, brief | 0 | **stay free**, keep the plan limits; lower the My media ceiling of 1,000 video adds a day (worst case USD 3.70 a day for one account) | n/a | plan cost | n/a |

Three things this table needs from the code, for R321 to generalise:
1. **The price must know the look.** Today nothing in the price depends on it, and Auto can pick the sketchboard after the quote. Either quote the resolved look, or quote the dearest look Auto may pick and return the difference.
2. **A rate table by look and resolution** (knobs), not a single 4K multiplier: the 4K factor is 2.2 for real footage, 1.4 for the sketchboard and 3.8 for cartoon.
3. **The x10 ledger** before any of it: 1.8 credits cannot be charged at scale 1.

Cheaper than raising a price, same effect on the ratio: the sketchboard repairs (30 % of its cost), the cartoon 4K render (83 % of its cost), charging the real length instead of the started minute for short videos.

## 7. (f) Risks of raising

- **Free allowance:** 4 credits a week buys four 30-second videos today. At 18 to 25 per minute and an unchanged allowance of 40 it buys one or two. That halves what a free account costs us (USD 0.60 to 1.20 a week now) and halves what a free person can try. The knobs are the owner's; nothing was changed.
- **Plan allowances:** Pro's 30 credits are 30 minutes today; 16 minutes of real footage or 12 of sketchboard after. Max's 120 becomes 66 or 48. The plan pages, the terms published on 1 Dec ("1 credit a minute, 4K 3 credits, edits free") and `plan-facts.json` all state today's rule.
- **Nothing is sold yet.** No store product is live and no customer holds paid credits. Changing later needs notice and grandfathering.
- **Price per minute for the person** at Pro monthly would be USD 0.90 to 1.25 at 1080p. The repo has no competitor price data (`docs/marketing` has none measured), so I make no claim on how that compares.
- **The sample is our own testing.** Real use may be cheaper (more short real-footage videos) or dearer (more attachments). Re-measure before fixing store listings.
- **Alternative that keeps "1 credit a minute":** make the credit dearer instead of charging more credits (fewer credits per plan at the same price). Same arithmetic, simpler words, but look and 4K still need their own rates.

## 8. (g) Guardrails so this cannot drift again

What exists: the R199 alarm on `cost_usd + c_render` per video (soft alert, hard stop at USD 3.00 or more, `unprofitable` when cost passes paid credits x 0.236), metrics `VideoCostAlert`, `VideoCostHardStop`, `VideoCostUnprofitable`, the "Costly videos" list in `videomk-admin-qa`, e-mail alarms. It fires at 1x, per video, after the money is spent, and skips free-credit videos. No test ties a price to a cost.

Proposed:
1. **Nightly table in the admin console:** per look x resolution, last 14 days: n, cost per started minute P50 and P90, credits per minute charged, ratio at P90, retry share. Red under 2.0, alarm under 1.5 with n of 20 or more. The script of this audit is the query; the admin rollup table can hold the result.
2. **A stored reference table** (`backend/tests/fixtures/cost_p90.json`: look, resolution, P90, n, date) refreshed from that nightly job by a reviewed commit, and **a unit test** that computes the price of one minute of every look and resolution from the live knob defaults and fails when price x net value is under 2 x the stored P90. A price or model change that breaks the rule then fails CI.
3. **A 2x flag next to the 1x one:** record `thin_margin` on the row when cost passes half of the revenue (all credits, free included, so free videos are seen too).
4. **A repair budget per video:** stop asking for repairs when the retry and repair stages pass 15 % of the video's revenue (or 25 % of its script cost); ship the best answer so far. Today only the round limits exist, per section.
5. **Count what is paid twice:** add the compute of a re-run chunk and of the plan, beat and audio steps to the row (`c_compute`); log a metric when the SDK re-asks a model call after a time-out; count the watermark pass of an edit and keep `c_render` per revision.
6. **One net credit value:** use the knob everywhere (`lv/pricing.py` uses 0.283, the alarm text 0.278), and add a second knob for the worst real channel (EU VAT, 30 % fee) once the store terms are known.
7. **Monthly reconciliation:** bill for models, speech, compute and Transcribe against the sum on the rows; alarm when the unattributed share is over 15 %. Tag the agents' evaluation calls (a separate inference profile or role) so testing stops hiding in the product cost.
8. **Refund cost on the dashboard:** cost kept on refunded videos as a share of tracked cost (9.4 % now).

## 9. What I could not measure

- December on the bill (Cost Explorer shows nothing for 1 Dec yet). ARM is therefore an estimate from R295, not from the bill.
- 720p, deck videos with render, translation, voice and music choices as separate segments (no rows, or no field that separates them).
- How much of the 30 % unattributed spend is our own testing against real per-video leakage.
- Model calls re-asked after a time-out (no counter exists).
- Egress for share and download (USD 0.00 billed at this volume), storage per account.
- The live knob values in SSM were not read; code defaults and the row fields (`pricing_model` v1, `credit_scale` 1, `net_credit_usd` 0.236 on the 26 newest rows) agree.
- Long sources over 20 minutes in the digest sample; real customers on any plan.


## Appendix A. Script output, as measured

`python backend/scripts/cost_audit_r322.py --profile qa` (1 Dec 2026)

## Videos table: 353 rows with a status; 344 complete; 88 complete WITH the render cost on the row (the all-in sample); net credit value used: 0.236
days of the all-in sample: 2026-11-28 to 2026-12-01; plans on the rows: {'test': 75, 'free': 11, 'pro': 2}
tracked money, all rows: cost_usd 67.94 + c_render 38.61; the all-in sample: 61.88
all-in sample by part: script 14.05 (23 %), speech 5.22 (8 %), research 2.40 (4 %), photos 0.62 (1 %), stock 0.09 (0 %), stt 0.06 (0 %), vidup 0.67 (1 %), digest 0.20 (0 %), render 38.61 (62 %)
rows with planner stage costs: 49; retry+repair stages 2.14 = 3.9 % of their all-in cost, 22.7 % of their script cost; board stages (first pass) 1.93
retry+repair share of a video's all-in cost: P50 0 %, P90 18 %, max 34 %

### (a) look x length x resolution, all-in (cost_usd + c_render) per STARTED minute; revenue = rule credits (1 per started minute, x3 at 4K) x net

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cartoon: conversation / 1 min / 1080p | 8 | 0.208 | 0.221 | 0.221 | 0.236 | 1.13 | 1.07 | n/a | 42 % | below 2.0 | 1.9 |
| cartoon: conversation / 1 min / 2160p | 3 | 0.742 | 1.030 | 1.030 | 0.708 | 0.95 | 0.69 | 2 % (n 3) | 71 % | BELOW 1.0 (n small) | 8.7 |
| cartoon: conversation / 2-3 min / 1080p | 4 | 0.167 | 0.216 | 0.216 | 0.236 | 1.41 | 1.09 | 2 % (n 4) | 48 % | below 2.0 (n small) | 1.8 |
| cartoon: conversation / 4-6 min / 2160p | 4 | 0.695 | 0.861 | 0.861 | 0.708 | 1.02 | 0.82 | 0 % (n 4) | 87 % | BELOW 1.0 (n small) | 7.3 |
| cartoon: conversation / 7-12 min / 1080p | 2 | 0.220 | 0.234 | 0.234 | 0.236 | 1.08 | 1.01 | 0 % (n 2) | 55 % | below 2.0 (n small) | 2.0 |
| cartoon: conversation / 7-12 min / 2160p | 1 | 0.694 | 0.694 | 0.694 | 0.708 | 1.02 | 1.02 | 1 % (n 1) | 81 % | below 2.0 (n small) | 5.9 |
| cartoon: presenter / 1 min / 1080p | 9 | 0.124 | 0.356 | 0.356 | 0.236 | 1.91 | 0.66 | 5 % (n 7) | 49 % | BELOW 1.0 | 3.0 |
| real (stock footage) / 1 min / 1080p | 6 | 0.066 | 0.133 | 0.133 | 0.236 | 3.59 | 1.78 | 6 % (n 5) | 27 % | below 2.0 (n small) | 1.1 |
| real (stock footage) / 2-3 min / 1080p | 3 | 0.108 | 0.132 | 0.132 | 0.236 | 2.19 | 1.78 | 12 % (n 2) | 32 % | below 2.0 (n small) | 1.1 |
| real (stock footage) / 2-3 min / 2160p | 1 | 0.327 | 0.327 | 0.327 | 0.708 | 2.16 | 2.16 | 10 % (n 1) | 66 % | ok (n small) | 2.8 |
| real (stock footage) / 4-6 min / 1080p | 1 | 0.179 | 0.179 | 0.179 | 0.236 | 1.32 | 1.32 | 17 % (n 1) | 30 % | below 2.0 (n small) | 1.5 |
| real (stock footage) / 7-12 min / 1080p | 1 | 0.183 | 0.183 | 0.183 | 0.236 | 1.29 | 1.29 | 14 % (n 1) | 36 % | below 2.0 (n small) | 1.5 |
| real + own media / 1 min / 1080p | 9 | 0.115 | 0.187 | 0.187 | 0.236 | 2.05 | 1.26 | 0 % (n 1) | 20 % | below 2.0 | 1.6 |
| real + own media / 1 min / 2160p | 3 | 0.260 | 0.381 | 0.381 | 0.708 | 2.72 | 1.86 | 0 % (n 1) | 52 % | below 2.0 (n small) | 3.2 |
| real + own media / 2-3 min / 1080p | 1 | 0.146 | 0.146 | 0.146 | 0.236 | 1.62 | 1.62 | n/a | 16 % | below 2.0 (n small) | 1.2 |
| real: own media only / 1 min / 1080p | 4 | 0.069 | 0.194 | 0.194 | 0.236 | 3.42 | 1.21 | 5 % (n 4) | 30 % | below 2.0 (n small) | 1.6 |
| real: own media only / 2-3 min / 1080p | 1 | 0.137 | 0.137 | 0.137 | 0.236 | 1.72 | 1.72 | 0 % (n 1) | 42 % | below 2.0 (n small) | 1.2 |
| real: own media only / 4-6 min / 1080p | 1 | 0.111 | 0.111 | 0.111 | 0.236 | 2.12 | 2.12 | 0 % (n 1) | 23 % | ok (n small) | 0.9 |
| real: own media only / 4-6 min / 2160p | 3 | 0.406 | 0.583 | 0.583 | 0.708 | 1.75 | 1.21 | 2 % (n 3) | 80 % | below 2.0 (n small) | 4.9 |
| real: own media only / 7-12 min / 2160p | 1 | 0.427 | 0.427 | 0.427 | 0.708 | 1.66 | 1.66 | 0 % (n 1) | 77 % | below 2.0 (n small) | 3.6 |
| whiteboard / 1 min / 1080p | 15 | 0.155 | 0.265 | 0.298 | 0.236 | 1.52 | 0.89 | 12 % (n 2) | 11 % | BELOW 1.0 | 2.2 |
| whiteboard / 1 min / 2160p | 2 | 0.265 | 0.314 | 0.314 | 0.708 | 2.67 | 2.25 | 14 % (n 1) | 53 % | ok (n small) | 2.7 |
| whiteboard / 2-3 min / 1080p | 3 | 0.239 | 0.254 | 0.254 | 0.236 | 0.99 | 0.93 | 26 % (n 1) | 12 % | BELOW 1.0 (n small) | 2.2 |
| whiteboard / 2-3 min / 2160p | 1 | 0.369 | 0.369 | 0.369 | 0.708 | 1.92 | 1.92 | 18 % (n 1) | 64 % | below 2.0 (n small) | 3.1 |
| whiteboard / 7-12 min / 1080p | 1 | 0.240 | 0.240 | 0.240 | 0.236 | 0.98 | 0.98 | 34 % (n 1) | 8 % | BELOW 1.0 (n small) | 2.0 |

### by look

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cartoon: conversation | 22 | 0.216 | 0.742 | 1.030 | 0.453 | 2.09 | 0.61 | 1 % (n 14) | 75 % | BELOW 1.0 | 6.3 |
| cartoon: presenter | 9 | 0.124 | 0.356 | 0.356 | 0.236 | 1.91 | 0.66 | 5 % (n 7) | 49 % | BELOW 1.0 | 3.0 |
| real (stock footage) | 12 | 0.121 | 0.183 | 0.327 | 0.278 | 2.29 | 1.52 | 13 % (n 10) | 39 % | below 2.0 | 1.5 |
| real + own media | 13 | 0.125 | 0.260 | 0.381 | 0.337 | 2.70 | 1.29 | 0 % (n 2) | 31 % | below 2.0 | 2.2 |
| real: own media only | 10 | 0.157 | 0.427 | 0.583 | 0.546 | 3.49 | 1.28 | 1 % (n 10) | 73 % | below 2.0 | 3.6 |
| whiteboard | 22 | 0.223 | 0.298 | 0.369 | 0.303 | 1.36 | 1.02 | 26 % (n 6) | 21 % | below 2.0 | 2.5 |

### by length

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 min | 59 | 0.151 | 0.298 | 1.030 | 0.300 | 1.99 | 1.01 | 4 % (n 24) | 38 % | below 2.0 | 2.5 |
| 2-3 min | 14 | 0.167 | 0.327 | 0.369 | 0.317 | 1.90 | 0.97 | 11 % (n 10) | 41 % | BELOW 1.0 | 2.8 |
| 4-6 min | 9 | 0.583 | 0.861 | 0.861 | 0.603 | 1.03 | 0.70 | 1 % (n 9) | 81 % | BELOW 1.0 | 7.3 |
| 7-12 min | 6 | 0.234 | 0.694 | 0.694 | 0.383 | 1.64 | 0.55 | 5 % (n 6) | 63 % | BELOW 1.0 (n small) | 5.9 |

### by resolution

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1080p | 69 | 0.146 | 0.240 | 0.356 | 0.236 | 1.62 | 0.98 | 9 % (n 33) | 34 % | BELOW 1.0 | 2.0 |
| 2160p | 19 | 0.406 | 0.861 | 1.030 | 0.708 | 1.75 | 0.82 | 2 % (n 16) | 80 % | BELOW 1.0 | 7.3 |

### by look x resolution

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cartoon: conversation / 1080p | 14 | 0.208 | 0.221 | 0.234 | 0.236 | 1.13 | 1.07 | 0 % (n 6) | 51 % | below 2.0 | 1.9 |
| cartoon: conversation / 2160p | 8 | 0.695 | 1.030 | 1.030 | 0.708 | 1.02 | 0.69 | 1 % (n 8) | 83 % | BELOW 1.0 | 8.7 |
| cartoon: presenter / 1080p | 9 | 0.124 | 0.356 | 0.356 | 0.236 | 1.91 | 0.66 | 5 % (n 7) | 49 % | BELOW 1.0 | 3.0 |
| real (stock footage) / 1080p | 11 | 0.121 | 0.179 | 0.183 | 0.236 | 1.95 | 1.32 | 14 % (n 9) | 33 % | below 2.0 | 1.5 |
| real (stock footage) / 2160p | 1 | 0.327 | 0.327 | 0.327 | 0.708 | 2.16 | 2.16 | 10 % (n 1) | 66 % | ok (n small) | 2.8 |
| real + own media / 1080p | 10 | 0.115 | 0.174 | 0.187 | 0.236 | 2.05 | 1.36 | 0 % (n 1) | 19 % | below 2.0 | 1.5 |
| real + own media / 2160p | 3 | 0.260 | 0.381 | 0.381 | 0.708 | 2.72 | 1.86 | 0 % (n 1) | 52 % | below 2.0 (n small) | 3.2 |
| real: own media only / 1080p | 6 | 0.111 | 0.194 | 0.194 | 0.236 | 2.12 | 1.21 | 2 % (n 6) | 31 % | below 2.0 (n small) | 1.6 |
| real: own media only / 2160p | 4 | 0.406 | 0.583 | 0.583 | 0.708 | 1.75 | 1.21 | 1 % (n 4) | 79 % | below 2.0 (n small) | 4.9 |
| whiteboard / 1080p | 19 | 0.214 | 0.265 | 0.298 | 0.236 | 1.10 | 0.89 | 30 % (n 4) | 10 % | BELOW 1.0 | 2.2 |
| whiteboard / 2160p | 3 | 0.314 | 0.369 | 0.369 | 0.708 | 2.25 | 1.92 | 17 % (n 2) | 60 % | below 2.0 (n small) | 3.1 |

### by applied look (whiteboard / cartoon / real / not recorded) x resolution

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cartoon / 1080p | 23 | 0.181 | 0.221 | 0.356 | 0.236 | 1.30 | 1.07 | 1 % (n 13) | 51 % | below 2.0 | 1.9 |
| cartoon / 2160p | 8 | 0.695 | 1.030 | 1.030 | 0.708 | 1.02 | 0.69 | 1 % (n 8) | 83 % | BELOW 1.0 | 8.7 |
| real / 1080p | 27 | 0.118 | 0.183 | 0.194 | 0.236 | 1.99 | 1.29 | 10 % (n 16) | 30 % | below 2.0 | 1.5 |
| real / 2160p | 8 | 0.381 | 0.583 | 0.583 | 0.708 | 1.86 | 1.21 | 2 % (n 6) | 76 % | below 2.0 | 4.9 |
| whiteboard / 1080p | 19 | 0.214 | 0.265 | 0.298 | 0.236 | 1.10 | 0.89 | 30 % (n 4) | 10 % | BELOW 1.0 | 2.2 |
| whiteboard / 2160p | 3 | 0.314 | 0.369 | 0.369 | 0.708 | 2.25 | 1.92 | 17 % (n 2) | 60 % | below 2.0 (n small) | 3.1 |

### by aspect (1080p only)

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 16:9 | 26 | 0.157 | 0.216 | 0.265 | 0.236 | 1.51 | 1.09 | 6 % (n 16) | 40 % | below 2.0 | 1.8 |
| 1:1 | 3 | 0.197 | 0.223 | 0.223 | 0.236 | 1.20 | 1.06 | n/a | 26 % | below 2.0 (n small) | 1.9 |
| 4:5 | 15 | 0.133 | 0.243 | 0.254 | 0.236 | 1.78 | 0.97 | 19 % (n 4) | 18 % | BELOW 1.0 | 2.1 |
| 9:16 | 25 | 0.137 | 0.260 | 0.356 | 0.236 | 1.72 | 0.91 | 11 % (n 13) | 32 % | BELOW 1.0 | 2.2 |

### everything

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 88 | 0.170 | 0.427 | 1.030 | 0.396 | 2.33 | 0.93 | 4 % (n 49) | 62 % | BELOW 1.0 | 3.6 |

### Older complete rows without the render (256): tracked part only, per started minute

| look | n | cost_usd/min P50 | P90 | max |
|---|---|---|---|---|
| cartoon: conversation | 12 | 0.085 | 0.113 | 0.162 |
| cartoon: presenter | 3 | 0.116 | 0.123 | 0.123 |
| deck | 1 | 0.028 | 0.028 | 0.028 |
| look not recorded | 169 | 0.059 | 0.123 | 0.304 |
| look not recorded + own media | 29 | 0.046 | 0.087 | 0.124 |
| real (stock footage) | 9 | 0.101 | 0.120 | 0.120 |
| real + own media | 2 | 0.068 | 0.168 | 0.168 |
| whiteboard | 31 | 0.177 | 0.259 | 0.313 |

### Per-video ratio (rule revenue / all-in cost), 88 videos: P10 0.97, P50 1.64, P90 3.08; under 1.0: 11, under 2.0: 61
rows where the credits charged differ from the rule (test accounts, edits of options, older rules): 7 of 88
rows flagged by the live alarm: cost_alert 7, unprofitable 7

### Failed, rejected or refunded rows: 12 of 353
| status | refunded | n | credits returned | cost we kept (cost_usd + c_render) |
|---|---|---|---|---|
| COMPLETE | True | 3 | 29 | 9.70 |
| FAILED | True | 7 | 22 | 0.35 |
| REJECTED | False | 1 | 0 | 0.00 |
| REJECTED | True | 1 | 1 | 0.00 |
rows that were resumed or retried by the person: 7 (their all-in cost 13.27)
rows with edit revisions (cost_r<n>, tracked model/speech cost of edits; the re-render adds to c_render): 8, edit cost total 0.052, max 0.020

### long-video jobs (lv): 12 jobs; states {'cancelled': 2, 'done': 6, 'failed': 4}
| state | n | source min | credits | refunded | bedrock | transcribe | compute | USD per source min P50 / P90 |
|---|---|---|---|---|---|---|---|---|
| cancelled | 2 | 9 | 23 | 14 | 0.101 | 0.022 | 0.121 | 0.0002 / 0.0278 (n 2) |
| done | 6 | 61 | 17 | 0 | 0.179 | 1.161 | 0.153 | 0.0290 / 0.0611 (n 6) |
| failed | 4 | 25 | 8 | 8 | 0.000 | 0.013 | 0.001 | 0.0000 / 0.0249 (n 4) |

### digest jobs (lvd): 22 jobs; states {'ready': 22}
| state | n | source min | credits | refunded | bedrock | transcribe | compute | USD per source min P50 / P90 |
|---|---|---|---|---|---|---|---|---|
| ready | 22 | 42 | 0 | 0 | 0.096 | 0.225 | 0.111 | 0.0151 / 0.0210 (n 22) |

### Clip analyses (usage table): 179; cost total 0.89, per clip P50 0.0038, P90 0.0097, max 0.0144; attributed to a video (`charged_to`): 0.79; never attributed to any video: 0.10
### Dictation rows: 29; seconds 976; cost 0.073
### My media videos with an analysis cost (`c_up`): 177; total 0.46, per video P50 0.0027, P90 0.0037, max 0.0042 (charged to nobody: adding to My media is free)

## Appendix B. Script output, sensitivity (render x 0.65 before 1 Dec, + USD 0.04 a video)

### by look x resolution

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cartoon: conversation / 1080p | 14 | 0.192 | 0.226 | 0.227 | 0.236 | 1.23 | 1.04 | 0 % (n 6) | 38 % | below 2.0 | 1.9 |
| cartoon: conversation / 2160p | 8 | 0.497 | 0.837 | 0.837 | 0.708 | 1.43 | 0.85 | 1 % (n 8) | 75 % | BELOW 1.0 | 7.1 |
| cartoon: presenter / 1080p | 9 | 0.144 | 0.336 | 0.336 | 0.236 | 1.64 | 0.70 | 4 % (n 7) | 29 % | BELOW 1.0 | 2.8 |
| real (stock footage) / 1080p | 11 | 0.138 | 0.163 | 0.168 | 0.236 | 1.71 | 1.45 | 14 % (n 9) | 22 % | below 2.0 | 1.4 |
| real (stock footage) / 2160p | 1 | 0.265 | 0.265 | 0.265 | 0.708 | 2.67 | 2.67 | 12 % (n 1) | 53 % | ok (n small) | 2.2 |
| real + own media / 1080p | 10 | 0.146 | 0.198 | 0.211 | 0.236 | 1.61 | 1.19 | 0 % (n 1) | 10 % | below 2.0 | 1.7 |
| real + own media / 2160p | 3 | 0.242 | 0.360 | 0.360 | 0.708 | 2.93 | 1.97 | 0 % (n 1) | 35 % | below 2.0 (n small) | 3.0 |
| real: own media only / 1080p | 6 | 0.110 | 0.213 | 0.213 | 0.236 | 2.14 | 1.11 | 2 % (n 6) | 19 % | below 2.0 (n small) | 1.8 |
| real: own media only / 2160p | 4 | 0.302 | 0.424 | 0.424 | 0.708 | 2.34 | 1.67 | 1 % (n 4) | 69 % | below 2.0 (n small) | 3.6 |
| whiteboard / 1080p | 19 | 0.243 | 0.295 | 0.328 | 0.236 | 0.97 | 0.80 | 29 % (n 4) | 7 % | BELOW 1.0 | 2.5 |
| whiteboard / 2160p | 3 | 0.290 | 0.300 | 0.300 | 0.708 | 2.44 | 2.36 | 21 % (n 2) | 45 % | ok (n small) | 2.5 |

### by applied look (whiteboard / cartoon / real / not recorded) x resolution

| segment | n | cost/min P50 | P90 | max | revenue/min | ratio at P50 | ratio at P90 | retry+repair share | render share | flag | need cr/min (1080p-credit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cartoon / 1080p | 23 | 0.177 | 0.226 | 0.336 | 0.236 | 1.33 | 1.04 | 1 % (n 13) | 37 % | below 2.0 | 1.9 |
| cartoon / 2160p | 8 | 0.497 | 0.837 | 0.837 | 0.708 | 1.43 | 0.85 | 1 % (n 8) | 75 % | BELOW 1.0 | 7.1 |
| real / 1080p | 27 | 0.145 | 0.198 | 0.213 | 0.236 | 1.63 | 1.19 | 10 % (n 16) | 19 % | below 2.0 | 1.7 |
| real / 2160p | 8 | 0.294 | 0.424 | 0.424 | 0.708 | 2.41 | 1.67 | 2 % (n 6) | 65 % | below 2.0 | 3.6 |
| whiteboard / 1080p | 19 | 0.243 | 0.295 | 0.328 | 0.236 | 0.97 | 0.80 | 29 % (n 4) | 7 % | BELOW 1.0 | 2.5 |
| whiteboard / 2160p | 3 | 0.290 | 0.300 | 0.300 | 0.708 | 2.44 | 2.36 | 21 % (n 2) | 45 % | ok (n small) | 2.5 |

