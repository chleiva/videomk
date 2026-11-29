# Batch inference, stage waves and timing targets for a month of videos (R200, 29 Nov 2026; SLA parked by decision D1)

> **Decision D1 (owner, 29 Nov 2026): "too early to think about this" for any SLA.** This document is kept as **research and internal engineering TARGETS only**. There are **no customer-facing SLA tiers, no compensation or credit-back rules, no Economy tier and no delivery-time promise** in the MVP, the requirements, the work packages or any price text. The measured per-video timings below remain facts and may be used for an indicative estimate in the UI ("typically about 5 to 10 minutes per video"), never as a commitment. The filename keeps `SLA` only so existing links work.

Research read on **29 Nov 2026**. Labels: **V** verified on an AWS page or in the QA account today (read-only), **S** secondary source (search summary, blog), **M** measured on QA (read-only), **E** my estimate, **CNV** could not verify.
No paid call was made for this document (spend USD 0.00).

## 0. Headline (read this first)

1. **The Bedrock batch endpoint's 50 % discount is not available for the models VideoMK uses today.** The AWS model cards of **Claude Sonnet 5.5** and **Claude Haiku 5.5** (the models in `common/model_roles.py`) show, in their Service Tiers table, *Standard: yes; Priority, Flex, Reserved, Batch: no* (**V**, docs.aws.amazon.com model cards, read 29 Nov). The QA account has batch quotas listed for Claude Haiku 4.5, Sonnet 4.5/4.6, Opus 4.5/4.6/5 and **none for Sonnet 5, Sonnet 5.5 or Haiku 5.5** (`aws service-quotas list-service-quotas --service-code bedrock`, **V**). Of the three 5.x cards I read (Sonnet 5.5, Haiku 5.5, Opus 5), Opus 5 is the only one with Batch = yes; Sonnet 5 was not read (a secondary source says no). Anthropic's own Message Batches API is also not offered on the bedrock-mantle endpoint (**S**).
2. **Even if it were available, the saving is small for this product.** Measured on QA, the model "plan" stages are about **47 %** of a short 1080p video's cost (USD 0.054 of 0.114); render, speech and stock/other are the rest and are not discounted by batch. A 50 % discount on the batchable stages would cut a 30-video campaign from USD 3.41 to 2.60 (**-24 %**, hypothetical). Switching today to the batch-capable older models (Sonnet 4.6 / Haiku 4.5 at batch price) saves only **-10 %** (USD 0.33) and risks the quality rule (section 3).
3. **On-demand parallel production meets a tighter internal target than batch ever could**: measured 325-568 s per video; 30 videos at 10 in flight finish in about 20-45 min (**E**). Batch windows are 24 h by default (**V**). Recommendation (internal engineering, not a customer commitment): **build the module on on-demand with a stage-wave abstraction, ship batch later behind a gate** (section 8): the module's cost optimisation comes first from format choices (1080p instead of 4K, short lengths, reuse), not from batch.

## 1. What Bedrock batch inference is (documented facts)

| Topic | Fact | Status |
|---|---|---|
| Call | `CreateModelInvocationJob` (control plane): `jobName`, `roleArn`, `modelId`, `inputDataConfig` (S3 folder or file), `outputDataConfig`; optional `modelInvocationType` (`InvokeModel` default or `Converse`), `timeoutDurationInHours`, `vpcConfig`, `clientRequestToken` (idempotency), `tags` | V |
| Input | JSONL; each line `{"recordId": "...", "modelInput": {...}}`; `modelInput` = the same body as `InvokeModel` for that model (`anthropic_version`, `max_tokens`, `messages`, `system`, ...). If `recordId` is omitted Bedrock adds it in the output | V |
| Order | Output order is **not guaranteed** to match input order: always key on `recordId` | V |
| Output | one `<input>.jsonl.out` per input file in the output prefix: `{recordId, modelInput, modelOutput}` per success; an `error` object (`errorCode`, `errorMessage`) replaces `modelOutput` on a failed record; plus `manifest.json.out` with `totalRecordCount`, `processedRecordCount`, `successRecordCount`, `errorRecordCount`, `inputTokenCount`, `outputTokenCount` | V |
| **Per-record failure** | job still `Completed`; failed lines carry `error`; the caller re-queues failed `recordId`s (as on-demand retries or in the next wave) | V |
| Window | `timeoutDurationInHours`: default **24**, valid **24 to 168**. No faster option and **no published completion-time guarantee** | V |
| Job states / events | `Submitted, Validating, Scheduled, InProgress, Completed, PartiallyCompleted, Failed, Stopping, Stopped, Expired`; state changes are published to **EventBridge** (no polling needed) | S (states recalled from the API model; EventBridge notification is stated on the batch page, V; the monitor page was not re-read) |
| Quotas per model (QA account, eu-west-1) | **minimum 100 records per job** (not adjustable), max records per job and per file 100,000 (adjustable), input file 1 GB (not adjustable), job size 5 GB (not adjustable), **100** submitted+in-progress jobs per base model (adjustable). Listed for Haiku 4.5, Sonnet 4.5/4.6, Opus 4.5/4.6/5; **no line for Sonnet 5.5 / Haiku 5.5** | V |
| Models and regions | Support is per model; Claude entries in the batch table: 3 Haiku, 3/3.5/3.7 Sonnet, **Haiku 4.5, Opus 4.5, 4.6, Opus 5, Sonnet 4, 4.5, 4.6**, via cross-region inference profiles in eu-west-1 and us-west-2 among many regions (Sonnet 4.6 also single-region in eu-west-2). No Sonnet 5.5 / Haiku 5.5 row | V |
| Inference profiles | The batch table has a "cross-region inference profile support" column; whether a `global.` profile id is accepted as `modelId` is not stated on the page read | CNV (test in the spike) |
| Tool use | `InvokeModel` jobs may use the model's native tool-use fields; `Converse` jobs with `toolConfig` fail with 400. A batch has **no turn loop**: a tool loop needs one wave per turn | V |
| Structured output | supported with both invocation types (`output_config.format` on `InvokeModel`) | V (page), model-specific check in the spike |
| Images | Claude batch input can carry base64 image blocks (JSONL line size within the 1 GB file quota); S3 locations only for Nova examples | S/CNV |
| Thinking / effort | same body fields as on-demand; Sonnet 5.5's `output_config.effort` and `thinking` rules are 5.5-specific and do not apply to 4.x models | V (model cards) |
| **Prompt caching** | an AWS ML blog advises on-demand because caching "does not work with batch"; the two discounts are not documented as stacking | S (CNV: test in the spike) |
| Price | "select models" at **50 % lower** than on-demand (pricing page, **V**); the Claude price tables did not load in my fetch (**CNV**), so per-model batch prices below are 50 % of the repo's `llm.DEFAULT_PRICES` |  V/CNV |
| Other tiers | **Flex** (50 % below Standard, `"service_tier": "flex"`, synchronous API, slower) exists for some models; **not** supported by Sonnet 5.5 or Haiku 5.5 (model cards, **V**) | V |
| Prices of the models in use (repo, `llm.DEFAULT_PRICES`) | Sonnet 5.5 USD 2 / 10 per MTok (in/out), Haiku 5.5 0.10 / 0.50; Sonnet 4.x 3 / 15, Haiku 4.5 1 / 5. A third-party tracker lists Sonnet 5.5 at 2/10 global and 2.20/11 for the US geo profile (**S**): an EU geo profile likely carries the same ~10 % premium (**CNV**) | L/S |
| Prod account | tracker R002: production Bedrock is **denied Claude 5.x** and runs Sonnet 4.6 / Haiku 4.5 until access is granted. Those two **do** support batch. So batch is technically possible on prod today and not on QA's 5.5 | tracker |

**Re-verified on 29 Nov 2026 (second pass, this revision): the AWS model cards for Claude Sonnet 5.5 (launched 28 Sep 2026) and Claude Haiku 5.5 (launched 7 Oct 2026) still show, in the Service Tiers table, Standard = yes and Priority, Flex, Reserved and Batch = no.** The finding stands: Bedrock batch is not available for the planner models; re-read both cards monthly (WP-B1).

Sources: AWS Bedrock user guide pages `batch-inference`, `batch-inference-supported`, `batch-inference-create`, `batch-inference-data`, `batch-inference-results`, `service-tiers-inference`, model cards `model-card-anthropic-claude-sonnet-5-5`, `-haiku-5-5`, `-sonnet-4-6`, `-haiku-4-5`, `-opus-5`, AWS pricing page, AWS General Reference quotas (all read 29 Nov 2026); Service Quotas API on the QA account (read-only); AWS ML blog and search summaries (**S**).

## 2. How the v3 planner maps to waves

Today planner v3 (`engine/v3/director.py`, `stages.py`, `small.py`) runs per video inside ONE Lambda (`v2_plan`, 15 min) calling `engine/llm.complete()` synchronously, stage after stage. Every Bedrock call in the per-stage ledger (`v3_stages`) is a **single-turn structured call**; the only multi-turn tool loop is the web researcher (not in `v3_stages`; encyclopedia research is deterministic HTTP + two tiny Haiku calls). Stages and waves:

| Wave | Stage(s) | Model / effort (`model_roles.py`) | Kind | Batchable? | Depends on |
|---|---|---|---|---|---|
| W0 | S0 small decisions (language, variant, producer), `s0_look`, research queries/decide | Haiku low (look: Sonnet low) | single-turn, tiny | Yes (but dollars ~0) | request |
| R | research fetch (Wikipedia/web search) or the **web research agent** (tools `web_search`, `read_page`) | Sonnet medium agent | **tool loop** | **No** (keep on-demand; one wave per turn is absurd) | W0 |
| W1 | S1 beat sheet (optionally S1a treatment first) | Sonnet medium | single-turn, structured | Yes | R |
| D1 | deterministic validation of the sheet (length, words, scene types) | none (Lambda) | code | n/a | W1 |
| W1r | S1r patch of failing beats | Sonnet medium | single-turn, **depends on D1** | Yes, as an extra wave, only for failing videos (3 of 10 on QA, M) | D1 |
| W2 | S2 scene props (groups g1..gN, or board pass) | Sonnet low | single-turn, structured | Yes | W1/W1r |
| D2 | sanitize/score (whiteboard `score.py`), coverage checks | none | code | n/a | W2 |
| W2r | S2r / `s2r.board.fix1` patch of failing scenes/boards | Sonnet low-medium | single-turn, **depends on D2** | Yes, extra wave (5 of 10 videos, M; whiteboard patches are the dearest single calls, USD 0.04-0.16) | D2 |
| W3 | grounding flag + rewrite, polyglot finish, length extension | Haiku/Sonnet low | single-turn | Yes, only for videos that need it (3 of 10) | W2 |
| W4 | S4 music pick, background | Haiku low | single-turn | Yes (dollars ~0) | W2 |
| P | speech (Polly generative, per beat), alignment | not an LLM | AWS API (`us-east-1`) | Not discounted: Polly has async tasks but no batch price (**CNV**); **8 SynthesizeSpeech (generative) requests/s** default quota (**V**, QA us-east-1) | W2 |
| Rn | render chunks (Lambda 10 GB, ~30 s of video each, Map concurrency 32), finalize | not an LLM | Lambda / Step Functions | n/a | P |

So a month of videos = **6 waves** (W0, W1, W1r, W2, W2r, W3/W4 combined) interleaved with deterministic steps, then speech and render. Each wave needs the previous wave's output of **the same video**, so videos advance in lockstep per wave and the slowest record of each wave gates the next.

Records per 30-video campaign (from M records/video: W0 2.4-2.8, W1 1.0, W1r 0.2-0.3, W2 1.0-1.1, W2r 0.4-0.7, W4 1.6): about **72 / 30 / 7 / 30 / 15 / 48**. With a **100-record minimum per job**, **no wave of one 30-video campaign is eligible on its own**: batch needs pooling across campaigns and tenants (about 3-4 campaigns per wave at the same moment), a collector that waits to fill a wave, and cross-tenant job batching (privacy: S3 prefix per job, records keyed by tenant; Bedrock isolates customers, our own tenants share a job: acceptable internally, **legal flag** if external).

## 3. Cost: measured per stage, and what batch would change

Source: the 10 completed planner-v3 videos on QA with a stored per-stage ledger (`v3_stages`, projection-only scan of the Videos table, no ids printed; 29 Nov). 5 of them are short 1080p (32-64 s) = the realistic marketing format. USD per video, mean:

| Wave | Short 1080p (5 videos) | All 10 (32 s-3 min, 4 with 4K) | Records / video (short) | Videos needing the wave (short / all) |
|---|---|---|---|---|
| W0 small decisions | 0.0006 | 0.0006 | 2.4 | 5/5, 10/10 |
| W1 beat sheet | 0.0189 | 0.0299 | 1.0 | 5/5, 10/10 |
| W1r beat patch | 0.0038 | 0.0065 | 0.2 | 1/5, 3/10 |
| W2 scene props | 0.0240 | 0.0285 | 1.0 | 5/5, 10/10 |
| W2r props/board patch | 0.0062 | 0.0295 | 0.4 | 2/5, 5/10 |
| W3 checks/rewrites | 0 | 0.0032 | 0 | 0/5, 3/10 |
| W4 music/background | 0.0003 | 0.0004 | 1.6 | 5/5, 10/10 |
| **Planner stages (batchable)** | **0.0538** | **0.0987** | | |
| Research agent and other plan calls (not in the ledger; by difference `c_script` - ledger) | 0.0108 | 0.0055 | tool loop | not batchable |
| Speech (`c_speech`, Polly) | 0.0152 | 0.0296 | | not discounted |
| Render (`c_render`, Lambda) | 0.0218 | 0.1439 (4K dominates: 0.17-0.71 per 4K video) | | not discounted |
| Stock, intake, other (`cost_usd` - script - speech) | 0.0120 | 0.0112 | | no |
| **Total per video** | **0.1135** | **0.2878** | | |

Worked table for a **30-video campaign of short 1080p videos** (all numbers x 30 of the short column):

| Scenario | Planner stages | Everything else | Campaign total | vs today |
|---|---|---|---|---|
| A. Today, on-demand Sonnet/Haiku 5.5 (**M**) | 1.61 | 1.80 | **3.41** | - |
| B. Hypothetical: batch available on 5.5, 50 % off the planner stages (**E**, needs gate G1) | 0.81 | 1.80 | **2.60** | **-24 %** |
| C. Batch on **Sonnet 4.6 / Haiku 4.5** now (50 % of their list price; Haiku stages cost MORE than 5.5 on-demand: 0.50/2.50 vs 0.10/0.50) (**E**) | 1.28 | 1.80 | **3.07** | **-10 %** |
| D. On-demand, but 1080p not 4K and 30-45 s lengths (choose formats) | same | same | same | the render line of a 4K video is 8-30x a 1080p one (M) |
| Mixed bag (the "all 10" column x 30): A 8.63; B 7.15 (-17 %); C 7.99 (-7 %) | | | | |

Why C is not recommended: (1) quality rule: v3 prompts, effort levels and the cartoon/whiteboard output were tuned and reviewed on 5.5; moving stages to 4.x is a quality study (owner rule: no quality loss in whiteboard/cartoon; study cost needs the lead and owner, `AGENTS.md`). (2) The 5.5 effort/thinking parameters differ from 4.x (`llm.thinking_param`, `ENGINE_V3_REVIEW` section 5). (3) The saving is USD 0.011 per video. (4) Caching: a 5.5 cache read costs 0.05x (0.025x from 7 Oct per the pricing page note, **V**); batch has no caching (**S**), so the repair waves lose their cached prefix: C's saving shrinks further. **Where batch is worth it:** only if AWS enables it on 5.5 (gate G1), at campaigns large enough to fill waves (hundreds of videos per day), and only for the W1/W2 waves.

**Other levers ranked by effect on the same table (all deterministic or format choices):**
| Lever | Effect on a short video | Notes |
|---|---|---|
| 1080p (or 720p) instead of 4K for social | render 0.02 vs 0.17-0.18 for 63 s (M) | platforms cap at 1080p anyway (`SOCIAL_PUBLISHING_RESEARCH.md` risks) |
| 30-45 s lengths | planner and speech scale with beats; cost is near-linear in length | VideoMK credit rule: 15-60 s = 1 credit |
| Reuse: one calendar call per campaign (not per video), library reuse of media | calendar ~0.07 per campaign | |
| Avoid the whiteboard patch round | `s2r.board.fix1` single call was 0.157 and 0.043 (M) | engine concern, not marketing |
| Keep prompt caching on (already) | cache reads 0.05x | batch would disable it (S) |
| Speech: nothing cheaper without leaving Polly | owner rule: Polly only | |

## 4. Latency: per wave, per video, per campaign

| Quantity | Value | Status |
|---|---|---|
| Whole video, start to COMPLETE, 63 s whiteboard 9:16 | 325 s | M (`ENGINE_V3_LIVE_QA_2026-11-29.md`) |
| Whole video, 183 s real 16:9 | 568 s | M |
| Plan step (Lambda) | 60-136 s | M |
| Polly generative | 8 requests/s default; a 60 s video has ~8 beats; 30 videos = 240 calls = about 30 s of quota | V quota, E arithmetic |
| Lambda concurrency (QA account) | 400 total (395 unreserved); one short video uses about 10-20 concurrently (beats Map 12, render chunks, finalize) | V |
| Bedrock Sonnet 5.5 tokens per minute (global profile) | 6,000,000; Haiku 5.5 10,000,000 | V |
| 30 videos, on-demand, 10 in flight | 3 rounds x 5-10 min = **20-30 min** typical; p90 with retries **45-60 min** | E |
| 30 videos, on-demand, 20 in flight (internal priority mode, not a product tier) | **12-20 min** typical (needs Lambda concurrency quota raise to about 1,000: **E**, request via Service Quotas) | E |
| 300 videos burst on-demand | limited by Lambda/Polly: about 2-3 h at 20-30 in flight | E |
| Batch, per wave | 1-24 h, no published figure (**CNV**); upper bound 24 h x 6 waves = **6 days** unless `timeout` set 24 h and re-queued | V bound, E typical |

## 5. Render, Polly and scheduling options

| Option | Fit | Verdict |
|---|---|---|
| Keep VideoMK's Lambda render (chunks of ~30 s, 10 GB) | proven, already optimised, cost 0.02 per short 1080p video | **Use as is.** The module never renders. |
| Fargate Spot / Batch for render | cuts maybe 30-60 % of the render line (0.01 per video) | Not worth the engine work now; revisit if render >50 % of cost (4K) |
| Polly async `StartSpeechSynthesisTask` | generative rate **1 request/s** (V) | worse than synchronous 8/s; not used |
| Campaign scheduler | production starts when the item's **ready-by** time minus the internal target window is due, else at approval | sweeper, `ARCHITECTURE.md` section 5 |
| Concurrency governor | marketing module keeps `max_in_flight` per workspace (default 5, Express 10) and a global cap (default 20 on QA) so consumer traffic is never starved; VideoMK also throttles | module + `S26` limits |

## 6. Internal engineering targets (parked: no customer SLA, decision D1)

These are the numbers engineering aims at and monitors. They are **not published to customers, not in any contract, not a price lever**. Customer-facing wording, tiers, credits-back and an Economy/batch tier are deferred until the owner reopens D1.

**Timing clock (internal).** Starts when the campaign enters `queued` (calendar approved, credits reserved, assets checked). Stops when every non-cancelled item is `ready`. For a daily plan the internal target per item is: ready at least 12 h before its publish slot (production lead default 24 h). Excluded from the measurement: waiting for the owner, customer-paused time, safety-rejected items, customer-caused failures (deleted assets, no credits, cap reached), platform outages, announced maintenance.
**What breaks a target:** Bedrock throttling or outage over 30 min; Polly/Lambda quota exhaustion; a VideoMK deploy regression.

| Internal target (campaign up to 30 videos of 15-60 s, 1080p) | Basis | Measured / estimated |
|---|---|---|
| all videos `ready` within about **3 h** of `queued`; p90 about **1 h** | on-demand, 10 in flight, 325-568 s per video | per-video times **M**; round arithmetic and p90 **E** |
| faster burst (about 1 h for 30 videos) with a higher in-flight setting | 20 in flight (`mode: express` in the API is an **internal queue-priority flag**, not a product tier, not sold; the MVP uses `standard` only) | **E** (needs a Lambda concurrency quota raise) |
| daily plan: each day's video ready 12 h before its slot | sweeper tick every 5 min; YouTube native scheduling | **E**; per-video time **M** |
| batch (Bedrock) | stage waves, pooled | **not offered**: gate G1 (batch on 5.5) and G2 (at least 100 records per wave) not met; wave time **CNV** (spike WP-B1) |

**Failure handling stays as designed (not a compensation scheme):** VideoMK refunds a failed, cancelled or rejected video's credits automatically (existing exactly-once rule); the module retries once from the failed stage (`resume`, free) before telling the owner; safety `blocked` is final. A `late` daily item is shown to the owner with the options skip, publish next ready, or retry. **No make-good credits and no percentage credits are given in the MVP.**
Timing status is shown to the owner as information on the campaign page (clock start, items ready, items late); there is no SLA export.

## 7. Stage-wave design in the module (what the module does regardless of batch)

The module never runs planner stages. It asks VideoMK for videos with `mode: "standard" | "express" | "batch"` (`S11`, `S12`; `express` is an internal priority flag, `batch` is gated). Everything about waves lives **inside VideoMK**:
* `standard`/`express`: today's path (one Step Functions execution per video; `express` raises its queue priority; Max-class `priority_queue` exists already).
* `batch`: accepted only when the service reports `capabilities.batch.available` true for that account (gate G1/G2 met); otherwise **409 `batch_unavailable`** with `fallback: "standard"` and the module re-sends as standard (never silently: the quote shows the price of what actually runs).

## 8. WORK PACKAGE for the engine owner (isolated, flagged; not for the marketing session unless agreed)

**WP-ENG-BATCH: `llm_batch` adapter and resumable stage waves in planner v3.** Size **L** (8-12 agent-days **E**). Do **not** start before G1 (AWS enables batch for Sonnet 5.5) is confirmed by the spike below. Flag: this touches `engine/llm.py`, `engine/v3/stages.py`, `director.py`, `plan_handler.py` and the Step Functions definition: owner of planner v3 only; keep v2 byte-identical (golden tests exist) and keep the v3 switch (`ENGINE_V3_SWITCH.md`).

| Part | Design |
|---|---|
| Seam | split each v3 stage into `build(state) -> request body`, `parse(response, state) -> state`, `check(state) -> failing items` (deterministic). Today these are interleaved inside `stages.py` functions that call `llm.complete`. |
| Adapter | `engine/llm.py` gains `llm_batch.submit(records) -> job` and `collect(job)`; `complete()` stays for on-demand. Same `output_config`, schemas and cost accounting (`Ledger`), batch cost = list x 0.5 recorded per stage. |
| Orchestration | new state machine `PlanWaves` (Standard SFN) per **pool**: collector Lambda gathers `batch`-mode videos waiting at wave Wk until >=100 records or a max wait (default 30 min), writes JSONL to S3 (prefix `batch/<pool>/<wave>/`), `CreateModelInvocationJob`, waits for the EventBridge job-state event (callback token), reads `.jsonl.out`, scatters results to each video's state in S3, runs the deterministic `check`, queues failing videos into the next wave (W1r, W2r), finishes with the existing tail (`Beats`...). |
| Failure | per-record `error` -> that video re-queued once on-demand (`standard` path) so one bad record never blocks a pool; `Expired`/`Failed` job -> all its videos fall back to on-demand and the job is recorded; a video older than its internal target window is pulled out of the pool and run on-demand ("urgent"). |
| Idempotency | `clientRequestToken` = hash(pool, wave, sorted record ids); `recordId` = `<video_id>:<stage>:<attempt>`. |
| Cost guard | per-video cap (`MAX_VIDEO_COST_*`, `docs/COST_CAP_AND_FALLBACK_2026-11-29.md`) still enforced when results are booked; daily USD ceiling per pool. |
| Not batchable | research agent, edits/regeneration, retries, first-video gate, anything urgent: on-demand. |
| Spike **WP-B1** (do first, cost under USD 0.05) | One tiny batch job of 100 identical short records on **Haiku 4.5** (batch-capable) in eu-west-1 via an inference profile: confirms (a) `global.`/`eu.` profile accepted as `modelId`, (b) structured output in batch, (c) cache fields accepted or rejected, (d) wall time of a 100-record job, (e) manifest/error shape. Expected cost: 100 x (300 in, 50 out) tokens at batch price = about USD 0.03. Then ask the AWS account team (R002 already has a support channel) for the **Sonnet 5.5 / Haiku 5.5 batch roadmap**; re-read the two model cards monthly (calendar reminder in the tracker). |
| Gates | **G1** model cards show Batch = yes for the planner models (or the lead accepts a quality study for 4.x). **G2** pooled volume reaches >=100 records per wave at least 3 times a day. **G3** WP-B1 shows wave time under 6 h p90. |

## 9. Cost guardrails for the module (spend discipline, `AGENTS.md`)
* Quote before launch (`S10`); campaign `budget_cap_usd`; workspace daily USD ceiling; global daily ceiling with alarm at 80 %.
* The module itself makes few paid calls: one calendar call per campaign (about USD 0.05-0.10 **E**), brand check is code. All video cost is VideoMK's `cost_usd + c_render + c_stt + c_vidup`, read from `S13` and summed per campaign.
* QA tests of the module: fakes first; live cost under the section "first slice" of `WORK_PACKAGES.md` (3 videos, about USD 0.35-0.45).
