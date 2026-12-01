# Credits against cost: where we spend, what we charge, what to charge (R244, analysis, 30 Nov 2026)

**Status: ANALYSIS ONLY.** Branch `credits-cost-audit` (from `b300016`). No app or backend code, no deploy, no paid call (USD 0.00), QA read-only (one DynamoDB scan of the videos table, numeric cost fields only, aggregates printed, nothing personal). Labels: **M** measured on QA rows or a recorded run, **L** list price or a price constant in the code, **E** my estimate, **R** read in code, not executed.

**Owner decision (30 Nov 2026, verbatim):** "Pricing needs to be aligned with the cost. So if the cost is bigger because we are attaching more videos, we need to charge more. That's totally fine. Later we'll define if we have to specify this better. Maybe we have to 10x all the credits and make sure like every 10 attachments we do this, etc. So we'll have to decide on some credits everywhere where we are spending money, of course."

## 0. Verdict (read this first)

| Question | Answer |
|---|---|
| Is a credit priced near cost today? | **For a plain video, yes but thin.** All-in cost (cost_usd + c_render) is **USD 0.163 per credit** on average, 0.152 median, 0.243 p90, 0.347 worst (M, 60 completed videos). A credit nets us 0.425 (Pro monthly), 0.283 (Max monthly), 0.236 (Max yearly) after the 15 % store fee. Margin of a plain 1-minute video: **62 % / 43 % / 32 %**; at p90 cost: **43 % / 14 % / -3 %**. |
| Where is money spent and not charged? | Attachments and source understanding in the new flow (cases C and D lose money at today's rule), long videos (cost per credit rises with length), playback of My media originals, late cancel/fail of big renders, free edits, web research, free plan. Section 2. |
| Where do we charge much more than cost? | **Long-video understanding already priced** (1 credit per started 5 minutes per video): margin 80 to 90 % (M). The architecture's proposal would charge **29 credits (about USD 14 gross at Pro rate) for a 5-minute video from three 40-minute sources, which cost us about USD 2.3**. Aligned with cost means lower there too. |
| The numbers the owner has been quoting | "97 photos + 3 clips, 2 min = USD 0.20" is `cost_usd` only. **All-in with the render it is USD 0.254** (`c_render` 0.0535 is not in `cost_usd`), USD 0.127 per credit (M, `r230_live_run.json`). |
| Recommendation | One model, section 4: ledger unit x10 **now** (before any store product or customer exists), output price unchanged (10 per minute, x3 for 4K), plus two priced extras (source minutes, attachments) at a 70 % target margin, every number a runtime knob. |

## 1. THE MAP: where a user action spends money

Sample: QA videos table, **341 rows** (22 to 29 Nov 2026): 326 complete, 6 failed, 2 rejected; **60 complete rows carry `c_render`** and are the all-in sample (total USD 29.02: script 31 %, **render 51 %**, speech 11 %, research 6 %, photos, clips, stock, dictation, intake together 1.5 %).

### 1.1 What a credit is worth (money side)

The repo has no constant for the money price of a credit. It is implied by the plan prices (`common/plans.PRICES_USD`, `docs/PLANS_PROPOSAL_2026-11-27.md` section 4). `cost_per_credit_usd` (0.15) is a COST used to show dollars; `engine/costs.CREDIT_VALUE_USD` (0.278) is the worst GROSS credit (Max yearly) used by the R199 unprofitable check. I work with a parameter **N = net revenue per credit after the 15 % store fee** (US; the EU after VAT is about 10 % lower).

| Plan | Price | Credits | Gross per credit | **Net per credit N** | Store product today |
|---|---|---|---|---|---|
| Free | 0 | 2 welcome + 4 a week (knobs, QA) | 0 | 0 | none |
| Pro monthly / yearly | 20.00 / 200.00 (was 14.99 / 149.99) | 30 a month | 0.667 / 0.556 | **0.567 / 0.472** | not live (`PURCHASES_LIVE = False`) |
| Max monthly / yearly | 100.00 / 1000.00 (was 39.99 / 399.99) | 200 a month, carry 1 month, cap 400 (was 120 / 240) | 0.500 / 0.417 | **0.425 / 0.354** | not live |

Update 1 Dec 2026 (owner): Max credit price is below Pro (Max 100 / 200 = 0.50 against Pro 20 / 30 = 0.667, 25 percent lower; owner, 1 Dec 2026: Pro 20 / Max 100 with 200 credits). `net_credit_value_usd` is now 0.354 (the lowest-value paid credit, Max yearly); the 0.236 / 0.283 figures in the rest of this audit describe the earlier prices and are kept as history.
| Packs (proposed, not in the stores) | 9.99 / 19.99 / 199.99 | 20 / 45 / 500 | 0.50 / 0.44 / 0.40 | 0.43 / 0.38 / 0.34 | none |

Margin definition below: (credits x N - cost) / (credits x N). Planning reference: **N_ref = 0.283** (Max monthly, the one `lv/pricing.CREDIT_NET_USD_CHEAPEST` uses).

### 1.2 The map

| # | User action | What is spent (units, code) | Unit cost USD | Driver | Credits charged today | Margin today at N = 0.425 / 0.283 / 0.236 |
|---|---|---|---|---|---|---|
| 1 | **Video, plain, text only, 1080p, up to 1 min** | script LLM (Sonnet 5.5 plan call, retry, board review for whiteboard), Polly speech, render chunks (Lambda GB-s), stock reviews (Haiku) | **0.160 mean, 0.151 p50, 0.243 p90, 0.298 max** (M, n = 40 with render) | started minutes, look, language | **1 per started minute**, x3 for 4K (`wallet.credits_for_minutes`, max 12) | 62 / 43 / 32 % mean; 43 / 14 / -3 % at p90 |
| 1a | ... script part | `c_script` (Sonnet 5.5 at 2 / 10 USD per M tokens) | 0.054 to 0.19 for 30 to 60 s; whiteboard 0.14 to 0.33 before caching (M, docs/COST_LEVERS) | words, retries, review | in 1 | |
| 1b | ... speech | `c_speech` (Polly generative, about 900 characters a minute) | about 0.03 per narrated minute (M) | minutes | in 1 | |
| 1c | ... render | `c_render` (`render_gbs` x 0.0000166667, estimate) | **1080p 0.048 per minute up to 3 min, 0.078 per minute above 3 min; 4K 0.24 per minute; a 12-minute 4K cartoon 6.75** (M, n = 38 / 10 / 5 / 7 / 1) | minutes, resolution | in 1; 4K x3 | |
| 1d | Web research (Tavily + model) | `c_research` | **0.17 mean where used (max 0.39)**; cost per credit 0.204 with research against 0.155 without (M, n = 10) | request needs facts | none extra | with research: 52 / 28 / 14 % |
| 1e | Music | synthesised and curated library (docs/MUSIC.md) | 0 (E) | | in 1 | |
| 1f | Image / clip catalogue lookups | library reuse, no model call | 0 (E); on-demand generation (Max only, flag off): image 0.044, clip 0.58 to 0.72, sketch sheet 0.04 (M, docs/LIBRARY_ON_DEMAND) | | none; capped **USD 2.90 a month per Max account**, 10 a day / 150 a month platform | |
| 2 | **Photo analysis** | contact sheets (Haiku) + ONE story call (Sonnet) + director sees used photos | **0.0005 to 0.0008 per photo** (M, docs/MANY_PHOTOS); the 97-photo run: `c_photos` 0.0372 | photos (up to 300; 500 planned) | none (in the minutes) | n/a: tiny per photo, 300 photos = 0.15 to 0.25 |
| 3 | **Clip analysis** (vidup, 5 s clips today) | vision verdict + description + optional STT of 5 s + 6 GB Lambda | **0.0013 without sound, 0.0024 with; reserved worst case 0.03** (M); measured `c_vidup` mean 0.0103 per video with 1 to 3 clips (n = 14) | clips | none; daily clip quota 3 / 10 / 25, global USD 5 a day | n/a |
| 4 | **Long-video understanding** (lv: Transcribe, scenes, timeline, select) | Amazon Transcribe 0.006 per minute, Sonnet timeline + select, Lambda | **0.0082 to 0.0095 per source minute; 2 h = 1.004** (Transcribe 0.722 = 72 %, Bedrock 0.235, compute 0.047); 30 min 0.245; 33 s 0.030 (M) | source minutes, one fixed part per source | **1 per started 5 min per video, min 1** (`lv/pricing`); 2 h = 24 | **89 / 83 / 80 %** (5 min); 90 / 85 / 82 % (2 h) |
| 5 | **Dictation** in Create | OpenAI `gpt-transcribe` 0.0045 per minute (V); Free uses the phone engine | per video `c_stt` mean 0.0020, max 0.0038 (M, n = 9); cap per day Pro 600 s = 0.045, Max 1,200 s = 0.09 | seconds spoken, retries | none (in `cost_usd`) | absolute worst month: Pro 1.35, Max 2.70 |
| 6 | **My media**: photo upload | S3 Intelligent-Tiering, 480 px thumb, Cohere Embed v4 image, S3 Vectors, 3 DynamoDB writes | storage 0.023 / 0.0125 / 0.004 per GB-month (day 0 to 30 / 30 to 90 / after, L); embedding **0.0001 to 0.0005 per photo (E, not measured)**; search 0.0004 (E) | photos, GB | none; plan space 2 / 100 / 300 GB; 2,000 uploads and 400 searches a day | full plan at rest: Pro 100 GB 0.6 a month, Max 300 GB 1.2; first month 2.3 / 6.9 |
| 6a | My media: video add | ranged-read probe, one vision verdict, poster embedding | **0.004 to 0.006 per video, any size** (E, R216); storage of a 20 GB file: 0.46 first month, 0.25, then 0.08 | videos, GB | none; Pro 60 GB, Max 200 GB of video, 300 adds a day | Max 200 GB video: 4.60 first month, 0.80 at rest |
| 6b | **My media: playback / download of an original** | S3 egress 0.09 per GB after the account's 100 GB free a month | **a full play of a 6 GB original 0.54; of 20 GB 1.80** (L); previews 0.001 | plays x file size | **none; no per-account transfer cap found**; 720p proxy not built | n/a |
| 7 | **Re-render / edit** (editor apply, "edit" workflow) | only changed render chunks; no LLM or speech call (R: `edit_prep_handler`, `editor_apply`) | per changed 30 s chunk about 0.02 to 0.04 (E from 1c); full 12-min 1080p re-render about 1.07, 4K 6.50 (M, R201) | chunks changed | **none (edits free)**; 60 edits a day per account (`EDIT_DAILY_LIMIT`) | n/a |
| 7a | 4K | render x 4.6 to 8.3 against 1080p | per credit 0.175 mean (M, n = 7, older videos at x2 credits) | | x3 credits (R202) | 12 min 4K at 36 credits: 2 % / 18 % margin at N = 0.236 / 0.283 (M, cost 8.33) |
| 8 | **Share link** | S3 copy of the MP4 + CloudFront egress, no expiry (R: share_stack) | **0.0024 per full view of a 3-min video (28 MB)** (E, 0.085 per GB) | views | none | tail: 1 M views = about 2,400 |
| 9 | **Failed, cancelled, rejected run** | everything spent up to the stop; credits refunded in full, once (`wallet.refund_video`) | QA: mean 0.019, 12 rows, 0.3 % of QA spend (M); worst case per attempt the **hard cap 4.80 (12 min) / 10.00 (4K)** (R199); 12-min 4K measured 8.33 | where it stops | refunded | 0 revenue, full cost |
| 9a | Retry ("Try again") | a new attempt, charged as a new video, refunded if it fails | as row 1 | | charged again | |
| 10 | **First free video** (FIRST_VIDEO_POLICY, QA) | a 30 to 45 s video on a free credit | **0.13 p50, 0.16 p90, 0.27 max** (M, n = 14, docs/FIRST_VIDEO) | | free; budgets: all free credits 15 a day (0.163 x 15 = **2.45 a day, 73 a month**), first videos 100 a day (**16 a day, 490 a month** at most) | pure cost |
| 11 | **Deck to video** | one vision pass (Haiku), writing, Polly, render | models 0.015 to 0.038 + Polly 0.03 to 0.056 + render; **0.12 to 0.25 for 1:46 to 3:01** (M local, E render) | slides, minutes | started minutes (3 min = 3) | about as row 1 |
| 12 | **Notifications** | push through APNs / FCM, mail through SES | not metered; no per-user cost found in the repo (E: 0) | | none | n/a |
| 13 | **Estimated, flow not built yet (R240)**: digest of a short video | 3 to 5 frames + one caption line | **0.003 per short video** (E); cut of a used moment 0.003 (M) | attachments | none | see section 3 |

### 1.3 Plan economics today (US store, one month, every credit used)

Ancillary at rest = My media storage + dictation cap + clip cap (Pro 0.6 + 1.35 + 0.69 = 2.64; Max 1.2 + 2.70 + 1.73 = 5.8, from the docs above). "60 % used" is the plan proposal's assumption.

| Plan | Kept after store fee | Credit cost + ancillary, all used, mean cost | Margin, all used, mean / p90 | Margin at 60 % used, mean / p90 |
|---|---|---|---|---|
| Pro monthly | 12.74 | 7.53 | **41 % / 22 %** | 56 % / 45 % |
| Pro yearly | 10.62 a month | 7.53 | 29 % / 7 % | 48 % / 34 % |
| Max monthly | 33.99 | 25.36 | **25 % / -3 %** | 48 % / 31 % |
| Max yearly | 28.33 a month | 25.36 | **10 % / -23 %** | 38 % / 18 % |

Two findings that matter for the credit model:
* **Cost per credit rises with video length**: 0.160 (up to 1 min), 0.156 (1 to 3 min), **0.185 (over 3 min; 12-min 1080p: 2.81 for 12 credits = 0.234)**. A 12-minute 1080p video earns **17 % at Max monthly and 1 % at Max yearly**. 1 credit per minute is a flat price on a cost that is not flat.
* **The R199 "unprofitable" check overstates revenue**: it values a paid credit at the gross 0.278 (`CREDIT_VALUE_USD`), the net after the store fee is 0.236 (0.21 in the EU).

## 2. THE GAPS, ranked by exposure

"Heavy" = a heavy paying user in a month; "worst" = what one account can cost with the caps that exist. Caps found: daily quotas (clips 3 / 10 / 25, library uploads 2,000, searches 400, video adds 300, uploads 1,500 photos, edits 60, unlimited accounts 50 videos), Free budgets (15 and 100 credits a day), dictation (600 / 1,200 s a day, 100,000 s global = 7.50 a day), vidup global USD 5 a day, **R199**: SOFT alert at 1.50 + 0.20 per credit-minute (12 min = 2.40, ceiling 6.00; records `cost_alert`, never stops), HARD stop at max(3.00, 0.40 x credit-minutes), at most 10.00 (fails, no retry), CloudWatch alarms on both.

| Rank | Gap | Cost, heavy / worst | Charged today | Caps that limit it | Why it ranks here |
|---|---|---|---|---|---|
| 1 | **Source understanding and many attachments in the new Create** (R240 cases C and D). Case C (3 x 40 min, 5 min): cost 2.1 to 2.5; D (100 videos + 400 photos, 3 min): 1.1 to 1.4 (E) | A Max account spending its 120 credits on C-type videos: 24 videos, **cost 55 against 34 net revenue = -21 a month**; on D-type: 40 videos, 50 against 34 = -16 a month. Pro on D: 12.5 against 12.75 = 0 margin | C: 5 credits (+1.42 net at Max monthly), D: 3 credits (0.85) | credits only; R199 hard stop is **length-based and blind to attachments**: C's upper estimate 2.5 sits within 20 % of the 3.00 hard floor, a bigger source set fails | the largest per-video loss, and it is the thing being built. Also: if the digest reuses lv with `credits: 0`, the lv price (80 to 90 % margin) disappears |
| 2 | **Playback and download of My media originals** | heavy: 10 plays of a 6 GB original = **5.4 a month**; worst: 100 plays of a 20 GB original = **180 a day** per account | none | signed link life 10 min; nothing per account; the account-wide 100 GB a month is free, then 0.09 per GB | no cap, no proxy, and a normal use (watching your own 4K) is the expensive one |
| 3 | **Late cancel or late failure of a big render**, credits refunded in full | worst per attempt: **4.80 (12 min 1080p), 10.00 (4K)**; measured 12-min 4K: 8.33 plus 0.3 of failed finalize attempts | refunded, cost sunk | hard cap; no retry of a terminal failure (R199); **no per-day video-count cap for paying accounts found in the launcher** (only unlimited accounts 50 a day); alarms fire after the spend | zero revenue with full cost; QA's average failure is tiny (0.019) only because QA rarely runs long videos |
| 4 | **Long videos at 1 credit per minute** | heavy Max, ten 12-minute 1080p videos a month: 28 against 34 net = **17 % margin** (1 % on yearly); research adds 0.17 each | 12 credits | soft alert 2.40 | cost per credit rises with length (above) |
| 5 | **Web research, whiteboard review, retries inside a 1-credit video** | +0.03 to 0.41 per video; heavy Pro, 30 research videos a month: **+5** on 12.74 kept | none extra | R199 alert only | cost per credit 0.204 against 0.155: thins Max yearly to 14 % |
| 6 | **Free plan and first video** | per heavy Free account 2.3 to 2.9 a month (14 to 18 credits x 0.163); ceilings **73 a month** (all free credits) and **490 a month** (first-video budget, if all 100 a day are used) | free by design | knobs `free_daily_budget_credits` 15, `first_video_daily_budget` 100, device proof, IP and email rules | a marketing budget, bounded, but the 100-a-day counter is the large one |
| 7 | **Edits and re-renders are free** | heavy: 100 edits a month at 0.02 to 0.04 = **2 to 4** (E); theoretical ceiling 60 a day x full re-render 1.07 = **64 a day** (4K: 390) | none | 60 a day per account; an edit has a flat 1.50 soft budget (`costs.py` comment; not verified that the render counts) | cheap per edit, no price signal |
| 8 | **Share links** | 0.0024 per view; tail 1 M views of a 28 MB video = about **2,400** | none | none found (no expiry, no per-share cap, no visitor count) | tail risk, not a monthly cost |
| 9 | **My media storage, embeddings, searches** | Max 300 GB: first month 6.9, at rest 1.2; embeddings 7 to 30 once per 66,000 photos (E); search 0.16 a day at the 400 cap | none | plan quota (hard), daily upload and search caps | inside the plan's price |
| 10 | **Dictation** | practical 0.002 per video; absolute worst Pro 1.35, Max 2.70 a month; global 225 a month | none | per-account seconds, global 100,000 s a day, kill switch | small and capped |
| 11 | **Clip analysis** | 0.0013 to 0.0024 each; at the daily caps Pro 0.69, Max 1.73 a month | none | caps + USD 5 a day global | small; but the new flow raises volume (100 clips): caps need a rethink |
| 12 | **On-demand library generation** (Max only, flag off) | up to 2.90 a month per Max account, 150 a month platform | none | allowance formula `kept - credits - floor`, per-type counters | bounded by design |

## 3. OPTIONS for one credit model

Cases from `docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md` section 3.5. Costs are the design's **E** figures (midpoints), split into the plain video of the same length ("base", consistent with the M measurements: 30 s 0.13, 2 min 0.30, 3 min 0.38 to 0.45) and the extras (understanding, cut, chapters). The plain 1-minute video is **M**.

| Case | Output | Attachments | Sources over 20 s | Total cost | Base | Extras |
|---|---|---|---|---|---|---|
| A | 30 s | 97 (22 videos of 15 s + 75 photos) | none | 0.24 | 0.12 | 0.12 |
| B | 2 min | 41 (1 video of 16 min + 40 photos) | 16 min | 0.60 | 0.33 | 0.27 |
| C | 5 min | 3 (videos of 40 min) | 3 x 40 min | 2.30 | 1.05 | 1.25 |
| D | 3 min | 500 (100 videos of 15 s + 400 photos) | none | 1.25 | 0.46 | 0.79 |
| Plain | 1 min text | 0 | none | 0.16 (M) | 0.16 | 0 |

### (a) The architecture's proposal as it stands
Output credits as today, **+ 1 per started 5 minutes of each source over 20 s, + 1 per started 100 attachments above the first 25** (section 3.6 of the design). Both knobs. Note: by that rule case B is **7**, not 6 as the design table says (41 attachments = 16 above 25 = one started block).

### (b) Finer-grained model, as the owner sketched: ledger x10
Credit unit becomes one tenth of today's. Output **10 per started minute** (x3 for 4K, unchanged value). Extras priced from measured cost at a target margin m on N_ref 0.283 (one new credit = 0.0283):
* **source minutes**: cost 0.0085 per source minute (M) -> price = 0.0085 / ((1 - m) x 0.0283) = **0.75 / 1.0 / 1.5 credits per source minute at m = 60 / 70 / 80 %**, at least 3 per source (fixed part 0.03 per source, M: 33 s = 0.030);
* **attachments**: blended cost 0.00114 each (22 videos + 75 photos, and the 500 mix, E) -> **0.10 / 0.14 / 0.20 credits per attachment** (1 credit per 10 / 7 / 5), first 20 free;
* **storage and egress are not credits**: see section 4 (plan space, add-on blocks sold as products).

Output price per minute that would give the same target on the BASE video, for reference (cost 0.16 mean), at N = 0.425 / 0.283 / 0.236: 9.4 / 14.1 / 16.9 new credits for 60 %, 12.5 / 18.8 / 22.6 for 70 %, 18.8 / 28.3 / 33.9 for 80 %, against today's **10**. So today's output price is a 43 % margin at Max monthly; moving it is a separate decision (question 2).

### (c) Simpler: cost-plus on the extras, "a credit pays for about 15 cents of work"
Output credits as today. Extras = the server's own cost estimate of understanding + cut + chapters (the estimator `lv.pricing.estimate_cost` already exists; the digest estimate is new) divided by **one knob, `work_usd_per_credit` = 0.15** (the repo's own `cost_per_credit_usd`), rounded up. No separate rule per kind of attachment; margin on extras = 1 - 0.15 / N (58 / 47 / 36 %), the same as a plain video. 0.10 gives 72 / 65 / 58 %.

### Worked examples (credits shown to the person; in (b) also in today's credits)

| Case | (a) credits | (c) at 0.15 | (b) at 60 % | (b) at **70 %** | (b) at 80 % |
|---|---|---|---|---|---|
| A: 22 videos + 75 photos, 30 s | **2** | 2 | 18 (1.8) | **21 (2.1)** | 26 (2.6) |
| B: 16 min + 40 photos, 2 min | **7** | 4 | 36 (3.6) | **39 (3.9)** | 50 (5.0) |
| C: 3 x 40 min, 5 min | **29** | 14 | 143 (14.3) | **170 (17.0)** | 233 (23.3) |
| D: 100 videos + 400 photos, 3 min | **8** | 9 | 79 (7.9) | **99 (9.9)** | 127 (12.7) |
| Plain 1 min text only | **1** | 1 | 10 (1.0) | **10 (1.0)** | 10 (1.0) |

Whole-video gross margin at N = 0.425 / 0.283 / 0.236:

| Case | (a) | (c) 0.15 | (b) 60 % | (b) **70 %** | (b) 80 % |
|---|---|---|---|---|---|
| A (cost 0.24) | 72 / 58 / 49 | 72 / 58 / 49 | 69 / 53 / 44 | **73 / 60 / 52** | 78 / 67 / 61 |
| B (0.60) | 80 / 70 / 64 | 65 / 47 / 36 | 61 / 41 / 29 | **65 / 47 / 36** | 72 / 58 / 49 |
| C (2.30) | 81 / 72 / 66 | 61 / 42 / 30 | 62 / 43 / 32 | **69 / 53 / 44** | 77 / 65 / 58 |
| D (1.25) | 63 / 45 / 34 | 67 / 51 / 41 | 63 / 44 / 33 | **69 / 54 / 44** | 77 / 65 / 58 |
| Plain 1 min (0.16) | 62 / 43 / 32 | same | same | same | same |

Margin on the extras alone at N = 0.283: (a) A 58 %, B 81 %, C 82 %, **D 44 %**; (b) at 70 %: A 61, B 52, C 64, D 57 (the cut step and the per-source fixed part are not priced separately, so (b) lands 5 to 15 points under its target); (c): 52 to 58 %.

### Comparison

| | (a) as proposed | (b) x10, finer | (c) cost-plus |
|---|---|---|---|
| **What the person sees before Create** | ONE integer (2 / 7 / 29 / 8); parts in `credits_parts` | ONE integer (21 / 39 / 170 / 99) | ONE integer (2 / 4 / 14 / 9) |
| Predictability | Rules a person can learn ("a long source costs more"), step jumps (a 5-min source of 5:01 pays double) | Smooth: pays per source minute and per 7 attachments; the number of the same video barely moves when one photo is added | Opaque (a formula over an estimate), changes with model prices and the estimator; rounding up per video |
| Honesty about cost | Over-charges long sources (82 % extras margin), **under-charges 100+ short attachments (44 %)**, rule per 100 is coarse | Within 5 to 15 points of the chosen target for every case; both directions | Equal margin on every extra by construction; only as good as the estimate |
| Migration, wallets | none (integers, same unit) | **every balance and plan number x10, one scripted pass** (no customers, QA only); see below | none |
| Migration, store products | none exist (no IAP code in the apps, `PURCHASES_LIVE` False) | none exist; later products are subscriptions whose credits come from `plans.PLANS`, so x10 is a server table (listing text must match) | none |
| Migration, **released apps** | the apps compute the price on the phone (`Lengths.credits` Android, `credits(forMinutes:)` iOS, `Composer.tsx`): **they cannot show the new number**; they need the server quote | same, plus every hard-coded sentence ("1 minute costs 1 credit") is wrong | same as (a) |
| Engineering | **M**: quote function, knobs, `credits_parts`, charge from the quote, partial refund | **L**: (a)'s work + ledger/knob/threshold x10, lv rule, wallet migration, copy in 3 clients x 2 languages, terms | **M**: needs the digest estimator and a validation of estimate against actual |

**What changes if credits are multiplied by 10 (read from code):** `plans.PLANS` `credits_per_month` 30 / 120 and `credits_cap` 240; knobs `welcome_credits` 2, `free_weekly_credits` 4, `free_daily_credits`, `free_daily_budget_credits` 15, `first_video_daily_budget` 100, `cost_per_credit_usd` 0.15; `wallet.credits_for_minutes` and `rules()["credit_unit_seconds"]` 60; every wallet bucket row (`remaining`, `granted`, `REF#`, `LVCHG#` records); the weekly tranches (30 -> 7+7+7+9 becomes 75 x 4); `lv_plan.CREDIT_MINUTES`, `lv/pricing`, `lv_credits`; `engine/costs.CREDIT_VALUE_USD` (0.278 -> 0.0278, better: a net-value knob 0.0236) and `revenue_of`; `clip_config` credit cost; admin console revenue and reports; capabilities answers. Purchases grant credits from the plan table (`entitlements`, `wallet.grant_paid(credits, ref)` takes the number from the verified product): nothing in a store yet carries a credit count. Text with the unit: legal terms ("1 credit covers one started minute", `terms.ts` / `terms.es.ts`), marketing `pricing.body` and `faq.a_cost`, web `credits.row_minute`, iOS "1 minute costs 1 credit.", the apps' price code. **The one real deadline: do it before the first store product, the first production account, or a released build that prices on the phone is in customers' hands.**

## 4. RECOMMENDATION

**Model (b) at 70 %, staged.** Ledger x10 now; output price unchanged at 10 per minute (x3 for 4K); two extras at 70 % of cost; everything a runtime knob in the plans config (`scripts/plans_admin.py config set`, live in 60 s, no deploy). Reason: it is the only option that is aligned with cost in both directions (a prices D below cost and C at 82 % margin; c hides the rule), it is smooth enough that a photo added to a video does not jump the price, and it is nearly free to do **now** and expensive after launch. If the owner does not want x10, fall back to (a) with two knob changes (source rule 1 per 10 minutes, attachment block 1 per 50 above 25).

| Knob (runtime) | Default | Notes |
|---|---|---|
| `credit_unit` (credits per started output minute) | **10** | the x10 switch; 4K multiplier `MULTIPLIER_4K` stays 3 |
| `source_free_seconds` | 20 | sources at or under this are attachments only |
| `source_credits_per_min` | **1.0** (0.75 at 60 %, 1.5 at 80 %) | per started source minute, 4 h cap per source stays |
| `source_min_credits` | 3 | fixed part of a source |
| `attachments_free` | 20 | |
| `attachments_per_credit` | **7** (10 at 60 %, 5 at 80 %) | photos and short videos alike |
| `quote_max_credits` | 600 | safety ceiling per video, then refuse with a plain message |
| `net_credit_value_usd` | 0.0236 | replaces the gross `CREDIT_VALUE_USD`; used by the R199 revenue check |
| `work_usd_per_credit` | 0.0150 | admin display (today `cost_per_credit_usd`) |
| `cost_hard_floor_usd`, `cost_hard_per_estimate` | 3.00, 3 x estimate | R199 hard stop becomes estimate-aware (attachments, sources), never below today's |
| `late_cancel_free_per_day` | 3 | cancels after the render started that still refund in full; beyond it, no refund of the render part |
| `egress_gb_per_day` | 20 per account | soft cap on original downloads/plays; above: 720p proxy only |
| Free plan | `welcome` 20, `free_weekly` 40, budgets x10 | same value as today; Free extras = 0 in practice (30 attachments, 45 s) |

**Build first (order):**
1. **Server quote** `POST .../quote` (free, before Create) returning `credits` and `credits_parts`, the charge equal to the quote, refunds by part (a failed digest returns that source's part). This is also what lets released apps show the right number: they compute locally today.
2. **Record the cost of the new work on the video row** (`c_digest`, `c_lv`, `c_cut`, inside `cost_usd`) so every knob can be checked against actuals; the design's S4 live runs (A and B, one video each, under the USD 1.00 cap) are the measurement. Until then the extras prices are E.
3. **R199 thresholds that see attachments and sources** (today: length only).
4. **Ledger x10 migration script** for QA wallets, plan table, knobs, thresholds, lv rule, copy in apps, web and terms, in the same release as the quote.
5. **Egress control for My media originals** (720p proxy for playback; the doc says it pays after one play of 6 GB) and the late-cancel counter.
6. Re-check the base price after two weeks of real data (see question 2).

**Decisions for the owner (5):**
| # | Question | Recommendation |
|---|---|---|
| 1 | Multiply the credit by 10 now? | **Yes, now.** No store product, no production customer, nothing sold; one scripted pass on QA. Later it means notices and grandfathering. |
| 2 | Target margin, and do we touch the base video price? | **70 % on the extras; leave 10 per minute.** Today's base is 43 % at Max monthly and 14 % at p90 (full use), but plan economics assume about 60 % use (margin 48 %). Re-price after two weeks of data; the long-video tail (12 min at 17 %) first. |
| 3 | Long sources: keep the lv rule (1 credit per 5 minutes, 80 to 90 % margin, 2 h = 24) or lower it to 1 per 10 minutes (2 h = 12 at x1)? | **Lower it.** The 29 Nov decision pre-dates "aligned with the cost"; 29 credits for case C is a whole Pro month (30) for one 5-minute video. |
| 4 | Cancel after the render started: full refund today. | Keep full refund but **3 free late cancels a day**, then the render part is not refunded. |
| 5 | Storage and downloads: credits or plan? | **Plan, not credits**: space per plan, 100 GB add-on blocks as store products, a soft daily download cap and a proxy; credits only for work done on our models. |

**Flags for the owner (not legal advice):**
* **Changing what already-bought credits buy.** Charging more credits for the same action, or x10 without scaling balances, lowers the value of credits a person already holds. Free before launch; after launch it needs notice in the terms, grandfathering of existing balances and probably a store-compliant description. Do it once, now.
* **Price display.** The person must see the full cost before the charge (the design already requires one number); the charge must equal the quote, and a lower real cost must refund the difference. Apple and Google require digital credits to be sold through their billing; the product listing text ("30 credits a month") must match the number in the app, so x10 changes listing text, not product ids.
* **Terms and marketing say "1 credit per started minute"** (terms.ts, terms.es.ts, `marketing.pricing.body`, `faq.a_cost`, web, iOS strings). They change in the same release. The R204 legal review of the 4K wording is still pending.
* **Free credits and device proof** are the Free plan's cost control; production still has `require_device_proof` true with attestation not live.

## 5. What I did not measure
* The new-flow costs (digest, chapters, cut, case A to D) are the design's estimates; none was run. The first live runs (S4) calibrate the extras.
* Embedding cost per photo and search are list-based (E); the QA bill for Cohere has not been read.
* Egress figures are list prices (0.09 per GB S3, 0.085 CloudFront); no transfer metric was read. Prod was not touched; the sample is QA, mostly 1-minute test videos (40 of the 60 all-in rows), few long ones (5 above 3 minutes, 1 of 12 minutes at 1080p, 1 at 4K).
* `c_render` is an estimate of Lambda GB-seconds (about 5 % under the real render, R201).
* The "no per-day video cap for paying accounts" and "no egress cap per account" claims come from reading the launcher and docs, not from a test.

## 6. Verification record
Read: AGENTS.md, `common/plans.py`, `wallet.py`, `lv_credits.py`, `lv/pricing.py`, `engine/costs.py`, `usage.py`, `editor_apply.py`, `library` limits, `docs/CREDITS.md`, `PLANS.md`, `PLANS_PROPOSAL`, `COSTS.md`, `COST_LEVERS`, `COST_CAP_AND_FALLBACK`, `LONG_VIDEO_2H_RUN`, `LONG_VIDEO_PLAN_LIMITS`, `LONG_RENDER_COST_AND_FINALIZE`, `MANY_PHOTOS`, `MEDIA_LIBRARY`, `MEDIA_LARGE_VIDEO_UPLOAD`, `SPEECH_TO_TEXT`, `LIBRARY_ON_DEMAND`, `DECK_TO_VIDEO`, `FIRST_VIDEO_EXPERIENCE_DESIGN`, `ONE_FLOW_PHOTOS_VIDEOS_DESIGN`, the R230 live-run artifact. QA scan: DynamoDB `videomk-qa-VideosTable...` (eu-west-1, profile qa, read-only, 341 rows, numeric cost fields). Spend: USD 0.00.
