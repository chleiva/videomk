# Long-video summarization as a service: design (R189, 29 Nov 2026)

**Status: DESIGN ONLY (branch `lv-design`). No code, no deploy, no paid call was made.** Starts after Engine v3 is proven stable. Base: `origin/ccr-3c41ecff-680028` at 9b44f6e.
Labels on every number: **M** measured on QA (read from existing QA records), **L** list price (read today: AWS Price List API for Fargate and Transcribe, OpenAI docs, `llm.DEFAULT_PRICES`, `common/stt.py`), **V** read from a provider page today, **E** my estimate (to be replaced by a measurement in work package 1), **CNV** could not verify.
Spend rules (AGENTS.md, R182) apply to everything below: deterministic first, ONE visual LLM call per window, Haiku only for lean tasks, Sonnet low/medium otherwise (`common/model_roles.py`), per-job hard cap, no retry loops on paid calls.

## 1. Summary and decisions needed

**What it is.** A tool where a person uploads one or more long videos (5 min minimum, up to 2 h each) and says what they want ("summarize", "only the parts about X", "every scene where Y"). Upload only stores the original. At Create (credits reserved) the service extracts the audio, transcribes it, finds scene cuts deterministically, shows a sample of frames (packed as mosaics) plus the transcript to ONE model call per 30-minute window, and writes a **timeline index** (mm:ss start/end, what happens, who speaks, topics). A selection step guided by the person's prompt picks segments. Output is a JSON timeline, a selection with a cut list, optionally a rendered cut (ffmpeg), or a **treatment** for the Producer that feeds the v3 beat sheet with the person's footage as media. The same engine and the same wallet serve a customer API.

**Headline numbers (section 7).** Cost to us about **USD 0.015 per source minute** (range 0.009 to 0.022, **E** except STT 0.0045 **L**) plus about 0.03 per job. 5 min about USD 0.09, 30 min about 0.37, 2 h about 1.6 (profile B; best/worst in section 7). Speech-to-text is 20 to 50 % of it. Recommended price: **1 credit per started 5 minutes per video, at least 1 per video** (owner idea was 1 credit per minute: 5x dearer, margin 15 to 35x, a 2 h video would eat a whole Max month). Margin at the recommended rule: 2.5x (worst profile, 5 min) to 6.8x (best profile, 2 h) after store fees on the cheapest credit (Max, USD 0.283 net), against about 2x on generation today.

**Decisions needed from the owner (5):**
| # | Decision | My recommendation |
|---|---|---|
| D1 | Credit rule: owner's 1 credit per source minute, or 1 per started 5 minutes per video (min 1)? | **1 per started 5 min per video**, shown before Create, refund on failure. Cost is unmeasured at long form, so start at this price and only ever lower it. 1 per minute stays possible: one constant (`SOURCE_SECONDS_PER_CREDIT`). |
| D2 | Speech-to-text for long video. `gpt-transcribe` (what `common/stt.py` uses, USD 0.0045/min **L**) returns **text only: no timestamps, no speaker labels, 25 MB per file (V today)**. Amazon Transcribe batch (USD 0.0060/min **L**, price list) returns word timestamps and can label speakers. | **Amazon Transcribe for long video** (+USD 0.0015/min, about +10 % of total) because the index needs timestamps and "who speaks" needs diarization. The owner's earlier distrust of AWS Transcribe was about dictation accuracy; this use needs timestamps first. If the owner refuses AWS: `gpt-transcribe` on silence-cut utterance groups (works, no speaker labels, hundreds of calls for 2 h). Also needs the privacy page to say uploaded video audio goes to the processor (the dictation approval covered voice requests only). Dictation stays on OpenAI either way. |
| D3 | Limits and retention. Per video: Free 5 min, Pro 30 min, Max 120 min; per job (all videos): 15 / 120 / 360 min; per file 20 GB; originals kept in the service bucket 7 days after the job unless saved to My media; transcript and index 30 days. | As stated. Each limit is a plan knob (no app update). |
| D4 | Customer API: self-serve or private beta? Credits can only be bought in the stores today (`PURCHASES_LIVE = False`, no web checkout). | **Private beta**: API keys issued by an admin, credits granted by `wallet_admin.py`. Self-serve billing is a separate decision after v1 and needs a web payment provider. |
| D5 | Live QA budget for this feature before launch. | USD 1.00 for the first slice (one 5-minute video, expected 0.09 to 0.25), then one 30-minute and one 2-hour QA run, each with a written cap (about USD 0.75 and USD 3.00), approved by the lead. |

## 2. User flow

| Step | What the person sees / what happens | Cost to us |
|---|---|---|
| 1 Upload | Add video(s) in Media (the existing raw upload: multipart, resumable, bulk). Tile settles when stored. **No check, no description, no embedding.** Facts only (duration, size, codecs, has audio, poster), read with ranged reads | compute about USD 0.0003 (**E**); today's R186 add also runs a vision verdict (about 0.001 **M**): moved to Create, section 9 |
| 2 Choose | "Summarize this" tile action, or attach to Create with a prompt ("what do you want from it?"; default "a summary of the whole video"), output length, and mode (timeline only, cut video, make a video) | none |
| 3 Quote | `POST /summaries/quote` returns credits per video and total, the person's balance, and any plan limit hit. Price is a pure function of duration, so it is exact before Create. Shown as "Processing: 6 credits" | none (no model call) |
| 4 Create | Tap Create: the credits are **reserved** (charged to buckets, breakdown kept), job row written, state machine started. Nothing paid runs before this point | |
| 5 Processing | Progress by stage per video: Checking, Listening, Watching, Building the timeline, Choosing parts. Each video has its own bar; **Cancel** at any time | |
| 6 Result | Timeline (tap a line to play from there), the selected parts highlighted with a one-line reason each, the cut video if asked (download/share), "Make a video from this" (generation credits, normal price rules, shown before) and "Ask again" with another prompt | "Ask again" costs about USD 0.01 (selection only): free for 3 per index, then 1 credit |

**Progress / cancel / failure / refund rules (the same rule everywhere, one function `lv_settle(job)`):**
| Event | Credits |
|---|---|
| Cancel before the first paid call (usually the first 20 to 60 s: probe and audio extraction are not paid calls) | full refund |
| Cancel later | videos not yet started are refunded; the video in progress is charged (its paid calls are spent) |
| A video fails after retries (technical) | that video's credits are refunded; other videos continue and are delivered |
| A video is refused by the safety checks | refunded; the usual policy record/strike rules apply (real verdicts only, not "unsure"); neutral wording "We could not use this video" |
| Degraded result (transcript fine, visual pass failed): timeline from speech only, flagged `degraded: true` | 50 % refunded (rounded down), the person can accept or re-run once free |
| Job hits its hard cost cap | stops, delivers what exists, remaining videos refunded |
| Unlimited (test/staff) accounts | `wallet.charge` returns `[]` (nothing taken, nothing to refund), still counted against `UNLIMITED_DAILY_SOURCE_MINUTES` (new ceiling, default 300) and the job cap; never in prod (`ALLOW_UNLIMITED_ACCOUNTS=0`) |
Free-plan accounts: free credits are spendable only where `free_grants.spend_gate` allows (mobile, device proof); processing credits count against the global `free_daily_budget_credits` like any other free credit. A Free person can process one 5-minute video with the welcome credits (1 credit).

## 3. Pipeline: stages

All stages run inside one Step Functions execution per job (outer Map over videos, inner Map over 10-minute chunks, then windows of 30 minutes). Costs are per **source minute**, profile B (phone footage, 1080p H.264, 40 % speech, about 3 cuts per minute; model in section 7). Latency is **E** for a 30-minute video unless noted.
| # | Stage | Kind | Model / effort | Cost per source min | Latency | Failure handling |
|---|---|---|---|---|---|---|
| 0 | Quote and reserve credits | deterministic | none | 0 | < 1 s | no charge if refused (402/403/413) |
| 1 | Probe + normalise facts (ffprobe over ranged reads), safety of the container (codec/size/duration/fps bounds, reuse `vidup_media.validate`) | det. | none | 0.0001 **E** | 5 s | unusable file: `rejected`, refund |
| 2 | Chunk plan (10-min chunks, 2 s overlap) | det. | none | 0 | < 1 s | |
| 3 | Audio extract: 16 kHz mono Opus 24 kbps per chunk (about 0.18 MB/min), silence map (`silencedetect`) | det. | none | 0.0001 **E** | 20 to 60 s per chunk, parallel | retry x2 (Lambda Retry), chunk missing audio: "no audio track" path (visual-only index) |
| 4 | Speech-to-text | provider | Transcribe batch (D2); words + timestamps (+ speakers) | **0.0060 L** (gpt-transcribe 0.0045 L) | 1 to 4 min per 30 min (**CNV**) | provider error: retry with backoff x3, then degraded (visual only) |
| 5 | Scene cuts (section 5): coarse keyframe pass then fine pass | det. | none | 0.0004 **E** | 30 to 90 s per chunk, parallel | fallback fixed-interval scenes (every 20 s) |
| 6 | Frame sampling + mosaics (Pillow) | det. | none | 0.0001 **E** | 20 s per chunk | |
| 7 | Safety (transcript text via `intake.check` scope safety; mosaics via free provider moderation then Haiku low verdict; a sure unsafe verdict is confirmed by Sonnet low as in `vision_verdict`) | LLM, only Haiku unless positive | Haiku 5.5 low (confirm: Sonnet 5.5 low) | 0.0002 **E** (0.0003 per mosaic **M** on the 9-frame sheet) | 10 s | fails closed (refund) |
| 8 | Pass 1: boundaries from the transcript (topic changes, speaker turns) | LLM | Sonnet 5.5 low, structured output | 0.0007 **E** | 20 to 40 s per window | one repair round, then boundaries from silences only |
| 9 | Pass 2: ONE visual call per 30-minute window: up to 8 mosaics (288 frames) + frame time list + transcript window + pass-1 boundaries -> timeline entries | LLM | Sonnet 5.5 low, structured output, prompt cache on the stable prefix | 0.0053 **E** | 40 to 90 s per window | one repair round; on failure the window falls back to pass-1 + transcript only (degraded) |
| 10 | Reduce (more than one window): merge entries across window joins, write chapters and a global summary | LLM | Sonnet 5.5 low | 0.0007 to 0.002 **E** | 30 to 60 s | falls back to concatenation without chapters |
| 11 | Selection (section 6) | LLM + det. validators | Sonnet 5.5 medium (low for "summary of everything") | about 0.03 per job **E** | 20 to 40 s | validators + 2 patch rounds, then deterministic default: evenly spread top entries by importance |
| 12 | Cut render (if asked): ffmpeg cut list, stream-copy when cuts land on keyframes else re-encode | det. | none | 0.0004 per OUTPUT minute **E** | about 0.5x real time | retry once; else deliver the cut list only |
| 13 | Persist, settle credits, webhook | det. | none | < 0.0001 | | idempotent writes |
Planning cost: about USD 0.013 per source minute (profile B, 30 min and more) plus the job flat part. Cheaper levers in section 11.

## 4. Chunking, parallelism, resumability, compute, stack layout

**Chunking.** Analysis chunk = 10 source minutes with 2 s overlap (scene cuts and silences are merged at the joins). Window = 30 minutes with 60 s overlap (so a segment crossing a join is seen whole by one window; the reduce stage deduplicates). Sizes: 5 min = 1 chunk, 1 window; 30 min = 3 chunks, 1 window; 2 h = 12 chunks, 4 windows, 1 reduce. A request may carry several videos (limit 10 per job): each video is its own branch; the selection step sees all of them.
**Parallelism** (Step Functions Map, `max_concurrency` 10 chunks per job; global ceilings by reserved concurrency of the workers, 20 on QA so one 2 h job cannot starve the others). Expected wall time **E**: 5 min about 2 to 3 min; 30 min about 4 to 6 min; 2 h about 8 to 12 min (STT latency is the unmeasured part).
**Compute.** Lead's constraint: Lambda is 15 min max. With 10-minute chunks every analysis task is a minute or two, so **Lambda is enough for analysis** and reuses what exists (the static ffmpeg layer, ranged reads over a signed https URL with the protocol whitelist, `vidup_media.change_scores/contact_sheet`, the worker pattern of `vidup_analyse`). Cost of a 6 GB Lambda task: about 90 s x 6 GB = 540 GB-s = USD 0.009 per 10 source minutes (0.0009/min **E**, **L** rate 0.0000166667/GB-s). **Fargate** (ECS, no EC2, so nothing to self-terminate; tasks end themselves) is used only for work that does not fit a short task: (a) re-encoding a long cut (more than 15 minutes of OUTPUT), (b) the slow path for odd files (moov at the end of a 10 GB file, MPEG-TS, VFR needing a full sequential read). Fargate eu-west-1 list prices (price API today, **L**): x86 USD 0.04048 per vCPU-hour and 0.004445 per GB-hour; ARM 0.03238 and 0.00356. A 2 vCPU / 4 GB x86 task is USD 0.0988/hour = 0.0000274/s; ARM is 20 % cheaper. Network: public subnet with S3 gateway endpoint, no NAT (NAT would be USD 0.045/GB of the original). AWS Batch and MediaConvert are not needed. If any EC2 is ever used (it should not be), the standing rule applies: self-terminating by default.
**Resumability.** Every stage writes its result to S3 under `lv/<account>/<job>/<video>/<stage>/<chunk>.json`, keyed by (source hash, pipeline version, parameters). A worker that finds its output skips the work (so a retry or a redrive never pays twice). State machine = Standard workflow; `Retry` on transient errors (3 tries, exponential), `Catch` -> degraded path or `FailJob`. A failed execution can be redriven from the failed state (Step Functions redrive) by `POST /summaries/{id}/resume`, same idea as `docs/VIDEO_RECOVERY_2026-11-29.md`. Payloads between states are S3 references only (256 KB state limit).
**Idempotency.** `client_request_id` (app) or `Idempotency-Key` (API) -> `job_id = uuid5(account, key)`, the execution name is the job id (a duplicate start fails fast), the job row is written with `attribute_not_exists`, credits are charged once per job and refunded once (conditional `refunded` attribute, as `wallet.refund_video`).
**Where it lives (stack layout).** The main stack `videomk-qa` is at about 491 of 500 resources, so: **new stack `videomk-<stage>-lv`** (pattern of `vidup_stack.py`: reads the main stack's table names and customer pool from the deployed launcher, no cross-stack references, deletable on its own). The consumer app talks to it with the same Cognito token (HTTP API + JWT authorizer), the customer API uses a Lambda authorizer on a second API in the same stack. A **third stack is not needed**; the later sketch API would be another stack or the same one.
| Group | Resources (estimate **E**) |
|---|---|
| Work bucket (originals of the service path, chunk artifacts, results) with lifecycle rules, bucket policy, auto-delete on QA | 5 |
| Tables: jobs, API keys + webhooks (2 DynamoDB tables; counters and credit-ledger entries stay in the main usage/wallet tables under their own prefixes, as vidup does) | 2 |
| About 12 Lambdas (api, authorizer, probe, audio, scenes, frames, safety, llm_stage, select, render, webhook, sweeper), each with role, default policy, log group | 48 |
| Step Functions state machine, its role, log group; sweeper schedule rule + permission | 6 |
| HTTP API (consumer): api, stage, JWT authorizer, integration, about 9 routes with permissions | 25 |
| HTTP API (customer): api, stage, Lambda authorizer, integration, about 9 routes with permissions | 25 |
| SQS (webhook retries) + DLQ, ffmpeg layer, alarms (about 6), dashboard | 11 |
| Optional: Fargate cluster, task definition, roles, log group | 5 |
| **Total** | **about 125 to 130** |
The main stack gets code and policy text on existing functions (launcher: accept a `source_pack` reference for "Make a video from this"), **0 new resources** if no route is added there. Check with `cdk diff` before every deploy; the test `test_plans_stay_frugal_with_cloudformation_resources` already fails on this base (481 > 480).

## 5. Frame analysis

**Scene-cut detection (deterministic, no model).** Reuse the change detector idea of `vidup_media.change_scores` (grey frames, mean absolute difference) with two passes so a 2-hour 4K file is not fully decoded:
1. **Coarse**: decode keyframes only (`-skip_frame nokey`, phones write a keyframe every 1 to 2 s) scaled to 64x36 grey + an 8x4 colour histogram (HSV). Score = max(normalised mean abs difference, histogram chi-square) between consecutive keyframes.
2. **Fine**: only in intervals whose coarse score is above `median + 3 x MAD` of the surrounding 60 s (adaptive threshold, so a shaky handheld clip and a static lecture both work), decode every frame at 10 fps and take the frame of the largest jump as the cut. A cut counts only if the frame after the next 0.3 s is also unlike the frame before (rejects flashes and a hand passing the lens); a dissolve is accepted when the cumulative difference over 0.8 s passes the threshold.
3. Scenes shorter than 1.5 s are merged with the neighbour. A scene longer than 60 s is split into sampling sub-spans (so a lecture still yields frames; the timeline entry is still one scene).
4. Fallback if decoding fails: fixed 20 s scenes. Output: `[{t0, t1, cut_score}]`.
Stock alternative with zero new code: `ffmpeg -vf select='gt(scene,0.3)',showinfo` (same family of metric); PySceneDetect's adaptive content detector is the reference to port, not a dependency (layer size).

**Sampling rule.** Per scene of length L seconds: n = clamp(ceil(L / 5), 3, 8) frames (owner asked for 5 to 10; 8 is the cap because of the token budget); always the first and last 0.3 s of the scene, the rest **stratified-jittered** (L split into equal strata, one frame per stratum with a jitter seeded by the video hash, so a re-run picks the same frames). Drop frames that are black, blurred (low Laplacian variance) or within perceptual-hash distance 5 of a kept frame of the same scene. **Global budget per source minute: floor 2, cap 8 frames** (profile A uses 2, B and C 8); when the sum exceeds the budget, the longest scenes lose frames first, then the middle frames of the rest.
**Mosaic layout.** 36 frames per mosaic (6 x 6 grid), cell 261 x 147 px (16:9; portrait video is pillar-boxed), canvas 1568 x 882 (the long edge the model reads without downscaling), 2 px gutters, a small index number in each cell corner (code-drawn, never relied on for time). The **time of every cell is given as text** in the same message ("mosaic 3: row by row: 12:05, 12:09, ... scene 41"), so the model never has to read a timecode off a thumbnail. Detail variants: 49 cells (7 x 7, 224 x 126) for talking-head content with few cuts; 25 cells (5 x 5, 313 x 176) when the person's prompt is about reading things on screen.
**Tokens.** Image tokens about w x h / 750 (the repo's 1200 x 1200 sheet measured 1.9k tokens **M**): a 1568 x 882 mosaic is about **1.84k tokens (E)**, so about 51 tokens per frame + about 9 for its text line = **60 tokens per frame (E)**. Input cost per mosaic of 36 frames at Sonnet 5.5 USD 2 per MTok: USD 0.0037 **L/E**.
**Frames per call.** One window (30 min at 8 frames/min = 240 frames = 7 mosaics): about 13k image tokens + 5k transcript + 2k frame list and instructions = **about 21 to 23k input tokens, about USD 0.045 input + about USD 0.04 output** per window **E**. Images per request on Bedrock for Sonnet 5.5: **CNV**; the design uses at most 8 images per call and slice 1 checks the limit.
**2 hours (many scenes): hierarchical map-reduce.**
| Level | Input | Output | Notes |
|---|---|---|---|
| Map (4 windows of 30 min, 60 s overlap, in parallel) | 7 mosaics + transcript + pass-1 boundaries | 30 to 90 timeline entries each (cap 3 per source minute: nearby scenes are grouped into one entry) | the prompt cache holds the instructions and schema |
| Reduce (1 call) | the 4 entry lists as compact JSON (about 90 tokens per entry, about 15 to 30k tokens) | merged entries at joins, 8 to 15 chapters, a global summary | no images: it works on text |
| Selection (section 6) | the whole index (2 h = 150 to 360 entries = 14 to 32k tokens) | the segments | above 60k tokens (several long videos) it goes chapters first, then drills into the chosen chapters |
Frames are never sent twice: the "Ask again" path and extraction drill-downs use the stored entries; only a drill-down asks a new mosaic of one region (about USD 0.005).

## 6. Selection, output schema, producer, re-render

**Workflow or agent (honest).** v1 is a **workflow**: one structured-output call (index + prompt + target length -> selection) followed by deterministic validators and at most 2 patch rounds, exactly the v3 style (`stages.py`: one call, `sheet_problems`, patch). It is "agentic" only in the sense that the model decides what to keep. A real tool loop (`get_transcript(t0,t1)`, `get_frames(t0,t1,n)`, `search_index(text)`; at most 6 calls and a dollar cap per job) is worth its cost only for **extraction questions on long videos where the index may lack the detail** ("every scene where someone holds a red cup"); it is **v2, behind a flag, enabled only if the evaluation shows a recall gap**. The person's prompt reaches: the index pass (one line: "the person is interested in ...", so descriptions are detailed where it matters; it never filters), the selection, the producer. Prompts stay short, no name lists, no special-case rules (owner rule).
**Selection modes** (the model picks from the prompt; the person can force one): `summary` (whole video, default), `parts` ("the section about X"), `extract` ("all scenes where X"), `highlights`. Target length `target_seconds` from the person (default: 10 % of the source, 30 s to 5 min).
**Validators (deterministic):** segments inside the source, start before end, 2 s minimum, overlaps merged, starts and ends **snapped to the nearest silence or scene cut within 1.5 s** (never cut mid-word), total within +-15 % of the target (trim the lowest-importance segments, or ask the model once to add), order = source order unless the mode says otherwise, at most 40 segments per output minute is refused as a jump-cut machine.

**Timeline JSON (the index, `schema: "vmk.timeline.v1"`):**
```
{ "schema": "vmk.timeline.v1", "video_id": "V1", "duration_s": 1832.4, "language": "es", "degraded": false,
  "speakers": [{"id": "S1", "label": null, "talk_s": 912.0}],              // label only when the person or the video names them
  "chapters": [{"id": "c3", "start": "12:05", "end": "18:40", "title": "...", "entry_ids": ["e21","e22"]}],
  "entries": [{"id": "e21", "start": "12:05", "end": "13:10", "start_s": 725.0, "end_s": 790.0,
               "what": "one or two plain sentences of what happens", "speaker_ids": ["S1"], "topics": ["..."],
               "visual": "what is shown (if different from the speech)", "importance": 0.0-1.0,
               "scene_ids": [41,42], "source": "speech|visual|both"}],
  "summary": "global summary, at most 120 words", "cost_usd": 0.0 }
```
**Selection JSON (`vmk.selection.v1`):** `{"mode": "summary", "prompt_hash": "...", "target_s": 90, "segments": [{"video_id": "V1", "start_s": 725.0, "end_s": 741.5, "entry_ids": ["e21"], "reason": "one line", "keep_sound": true}], "total_s": 88.5, "notes": []}`.
**Transcript output:** JSON (utterances with start/end/speaker/text), SRT, VTT. Word-level times only if the provider returns them.

**Producer / treatment (WP9).** `docs/ENGINE_V3_TREATMENT.md` and branch `engine-v3-wp9` are **not on origin** (checked 29 Nov), so this design only fixes the **input contract**: `source_pack = {videos: [{id, duration, timeline_ref, transcript_ref, poster}], selection, user_prompt, constraints: {target_s, language, aspect}}`. The Producer (Sonnet 5.5 medium, one call, structured) returns the **treatment**: `mode: "cut" | "presentation"`, an ordered list of acts, each `{kind: "source_segment" | "title" | "narration" | "other_material", source: {video_id, start_s, end_s}?, narration_brief?, duration_s, keep_sound}`. `cut` = no generation (ffmpeg only); `presentation` mixes the person's segments with narration, titles and other material, and goes to the v3 beat sheet. The Producer chooses the mode from the prompt and the selection; when the prompt does not say, the default is `cut` (cheaper, nothing invented); the person's explicit wish wins.
**Downstream changes in v3** (boundaries, section 10): own media today is the clip of at most 5 s (`vidup.USED_SECONDS`, `planner_block`: "each at most 5 seconds", `assets_for_plan`): generalise an asset to `{id, kind: "segment", video_ref, start_s, end_s, summary, speech}` with a longer limit (a segment up to 90 s), a per-beat `keep_sound` and ducking under narration, and a beat that plays a segment has its length set by the segment (as clip beats do today). The beat sheet stays the single timeline; nothing about looks changes.
**Re-render and quality rules.** The cut is made from the **original** (never from an analysis proxy): stream-copy when every cut is on a keyframe and codecs allow, else re-encode H.264 at source resolution (cap 1080p unless the plan allows 4K), CRF 18, original frame rate (VFR is normalised to constant frame rate), AAC 192 kbps, 0.25 s audio crossfades at each cut, loudness left as recorded (a gentle normalisation only if the person asks). Whiteboard and cartoon output of the v3 path is untouched by this feature (no extra compression layer, no resampling of generated frames); **the watermark stays the decoupled final layer** (`final_stage.export`, `docs/WATERMARK_DECOUPLED_2026-11-28.md`): the cut file is a master without a mark and the mark is added on export by plan, exactly as for generated videos. API customers get no mark unless their plan says so.

## 7. Credits and pricing

**Cost model** (script kept in the QA scratchpad; every LLM and compute number is **E**; STT is **L**; Sonnet 5.5 USD 2 / 10 per MTok and Haiku 5.5 USD 0.10 / 0.50 per MTok **L** from `llm.DEFAULT_PRICES`; Lambda **L**; thinking tokens counted as 2.5x of the visible output). Anchors that ARE measured (**M**, 33 QA clip records, `c_vidup`): a 5-second clip costs USD 0.0025 mean (0.0042 max): vision verdict 0.00029, describe 0.00050, STT 0.00038 to 0.00045 for 5 s, compute 0.0017. So a Sonnet-class pass costs as modelled and Lambda compute is the biggest part for tiny clips, not for long video.
Profiles: **A** talking head/lecture, 1080p H.264, 85 % speech, 0.3 cuts/min; **B** phone vlog/event, 1080p H.264, 40 % speech, 3 cuts/min; **C** fast-cut or 4K HEVC, 90 % speech, 8 cuts/min (worst case).
| Source length | A total (per min) | B total (per min) | C total (per min) | Dominant part |
|---|---|---|---|---|
| 5 min | 0.07 (0.0143) | **0.09 (0.0180)** | 0.11 (0.0221) | STT 25 to 40 %, selection call 25 to 40 % |
| 30 min | 0.26 (0.0086) | **0.37 (0.0123)** | 0.49 (0.0164) | STT 30 to 50 %, visual pass 20 to 50 % |
| 120 min | 1.01 (0.0084) | **1.62 (0.0135)** | 2.27 (0.0189) | STT, visual pass |
Per source minute by stage (profile B, 30 min): STT 0.0045 (**L**; with Transcribe 0.0060), pass 1 0.0007, visual pass 0.0053, selection 0.0011, compute 0.0005, safety 0.0001, orchestration under 0.0001 (**E**). With Transcribe (D2): add 0.0015 per minute (5 min +0.0075, 30 min +0.045, 2 h +0.18). Storage of the original: USD 0.023/GB-month first 30 days (S3 Intelligent-Tiering, `docs/MEDIA_VIDEOS_RAW_2026-11-29.md`): a 2 h 10 GB original kept 7 days is about USD 0.05. Cut render: about USD 0.0004 per output minute.
**What a credit is worth (M/L from the repo):** Pro USD 14.99 / 30 = 0.50; Max 39.99 / 120 = 0.333; packs 0.40 to 0.50; after a 15 % store fee the cheapest credit nets **USD 0.283**. A generation credit costs us 0.15 (p50 **M**) to 0.24 per minute of finished video, i.e. about 2x margin after fees.
**Rule options (price before Create is exact, it only depends on duration):**
| Rule | 5 min | 30 min | 2 h | Margin vs B cost at the cheapest credit (0.283 net) 5 / 30 / 120 min | Comment |
|---|---|---|---|---|---|
| R1 owner idea: 1 credit per started minute per video | 5 | 30 | 120 | 16x / 23x / 21x | 2 h = a whole Max month of credits; 10 videos of 40 s = 10 credits; priced like generation, which costs 4x more per minute to make |
| **R2 recommended: 1 credit per started 5 minutes per video, min 1** | **1** | **6** | **24** | **3.1x / 4.6x / 4.2x** (worst profile C: 2.5x / 3.5x / 3.0x; best A: 3.9x / 6.6x / 6.8x) | 5 videos of 40 s = 5 credits (the owner's example holds); a 12-minute video = 3 |
| R3 flat 1 credit per video up to 10 min, then 1 per started 10 min | 1 | 3 | 12 | 3.1x / 2.3x / 2.1x | simplest, too thin for 2 h |
Exact R2: `credits_for_source(seconds) = max(1, ceil(seconds / 300))` per video, summed over the job, in `common/wallet.py` next to `credits_for_minutes` (one function owns the price). Rounding is per video, per started 5 minutes, in the person's disfavour by at most 4 minutes and 59 s; ceiling per video = plan limit (Max 24 credits for 2 h). 4K sources cost the same (the analysis proxy is 720p-class; if measurement shows 4K HEVC costs more than 1.5x, add a multiplier like `format_options.RESOLUTIONS` does for 4K output).
**Included in the processing price:** the safety check, STT, index, the selection, a cut render of up to 30 output minutes, 3 re-selections per index. **Charged separately (generation, unchanged rules):** a produced video (`credits_for_minutes` of the OUTPUT length, 4K x2), narration, titles. **Failure and refund:** section 2. **Reserve:** at Create, same transaction pattern as `sf_launcher` (`wallet.charge` -> breakdown stored on the job -> `wallet.refund(breakdown)` once). **Plans:** new knobs (server config, no app update): `lv_enabled`, `lv_max_video_min` (5 / 30 / 120), `lv_max_job_min` (15 / 120 / 360), `lv_jobs_per_day` (Free 3, Pro 20, Max 60), `lv_max_job_usd_factor`; Free credits spendable only through the existing gate (never via the API); Max priority queue applies (`priority_queue`). A global daily USD ceiling reserved per job like `vidup_global_daily_usd` (reserve = the job's hard cap, settle to actual).
**Hard cap per job (cost runaway guard):** `cap_usd = 0.05 + 0.04 x source minutes` (about 2x the worst profile: 5 min USD 0.25, 30 min 1.25, 2 h 4.85), tracked in a per-job ledger the same way `engine/v3/stages.py` `Ledger` tracks model cost; each paid stage checks the remaining budget before it starts and the job stops with a partial result when it would pass the cap. No retry loop on paid calls: one repair round per LLM stage, three provider retries only for transient errors.

## 8. API (standalone video-summarization API)

Same engine, same wallet, separate customer surface (second HTTP API in the `lv` stack). Base `https://api.<domain>/v1`.
**Auth.** `Authorization: Bearer vmk_live_<random>` (test keys `vmk_test_` use no credits and canned output). Keys are stored hashed (SHA-256), shown once, bound to one **account** (a normal account row with `api_enabled` in entitlements); a Lambda authorizer resolves the key (cache 5 min), checks scopes (`jobs:write`, `jobs:read`, `webhooks`) and passes the account id. The account's wallet is the credit ledger. **No free credits via the API** (spend gate reason `api`). Keys are created and revoked by an admin tool in v1.
| Method and path | Purpose |
|---|---|
| `POST /v1/uploads` `{filename, size_bytes, content_type, sha256?}` | 201 `{upload_id, parts[]/post, expires_in}`: presigned multipart/POST to the work bucket (same mechanics as library raw upload); `POST /v1/uploads/{id}/complete` `{parts:[{n, etag}]}` stores and reads the facts (duration, codecs) |
| `POST /v1/summaries/quote` `{inputs:[{upload_id}|{url}], options}` | `{credits, per_video:[{id,duration_s,credits}], balance, limits_ok}` no charge, no model call |
| `POST /v1/summaries` (header `Idempotency-Key`) | create a job: reserves credits, 202 `{id, status:"queued", credits_reserved, links}` |
| `GET /v1/summaries/{id}` | `{id, status, stage, progress:[{video_id, stage, pct}], credits:{reserved, charged, refunded}, cost_cap, created_at, error?}` |
| `GET /v1/summaries/{id}/result` | `{videos:[{id, timeline, transcript_url}], selection, outputs:{cut_video_url?}, degraded, usage}` (timelines inline up to 1 MB, otherwise signed links) |
| `GET /v1/summaries/{id}/transcript?format=json|srt|vtt` | per video |
| `POST /v1/summaries/{id}/select` `{prompt, target_seconds?, mode?}` | "ask again" on the stored index (3 free per index, then 1 credit) |
| `POST /v1/summaries/{id}/cancel`, `POST /v1/summaries/{id}/resume` | cancel (refund rule of section 2) / redrive a failed job |
| `DELETE /v1/summaries/{id}` | removes the original, chunks, transcript, result now |
| `POST /v1/webhooks` `{url, events[]}`, `GET`, `DELETE /v1/webhooks/{id}` | endpoints; the signing secret is returned once |
| `GET /v1/account` | balance, plan limits, rate-limit state |
**Request options:** `{ "prompt": "...", "mode": "auto|summary|parts|extract|highlights", "target_seconds": 90, "language": "auto|es|en|...", "outputs": ["timeline","selection","transcript","cut_video"], "speakers": false, "webhook": "wh_..." }` (`speakers: true` needs the diarization provider of D2).
**Idempotency.** `Idempotency-Key` (24 h): same key and same body returns the original job (200), same key with a different body returns 409 `idempotency_conflict`. Credits are never charged twice.
**Webhooks.** Events `summary.started`, `summary.progress` (at most one per minute), `summary.completed`, `summary.failed`, `summary.cancelled`. Body `{id, type, created_at, data}`; header `VideoMK-Signature: t=<unix>,v1=<hex HMAC-SHA256(secret, t + "." + body)>` (reject if older than 5 min), `VideoMK-Event-Id` for dedupe. Delivery: 8 attempts over 24 h (1 min to 6 h backoff) through SQS + Lambda, any 2xx is success, a delivery log is queryable. The target URL is checked against private and metadata addresses before every send (reuse `engine/netsafe.py`), HTTPS only, 10 s timeout, no redirects.
**Rate limits and metering.** Per key: 10 requests/s burst 20; 2 concurrent jobs (Free-beta 1); 600 source minutes per day (admin-raisable); a job larger than the plan's limits is refused. Headers `X-RateLimit-Remaining`, `Retry-After`; every response carries `X-Credits-Remaining`. Metering: each job writes one ledger line `{job, account, credits, source_seconds, cost_usd, outputs}` (also the data for invoicing later).
**Errors** (`{error: {code, message, request_id}}`): 400 `bad_request`, `unsupported_media`, `too_long`; 401 `invalid_key`; 402 `insufficient_credits` (`balance`, `needed`); 403 `plan_limit` (`limit`, `value`), `account_paused`; 404 `not_found`; 409 `idempotency_conflict`, `not_ready`; 413 `too_big`; 422 `content_refused` (neutral wording); 429 `rate_limited`, `daily_minutes_exceeded`; 503 `service_paused` (kill switch `stop_long_video`, plan knob `lv_enabled`).
**Output formats.** JSON timeline, JSON selection with the **cut list** (the same segments any client can cut itself), transcript JSON/SRT/VTT, the rendered cut as MP4 (signed URL, 24 h).
**Retention (API).** Original deleted at job end unless `retain_days` (max 7) is asked; results 30 days; the customer can delete any time; no use of customer content for training; audio goes only to the STT provider named in the privacy page.

## 9. Migration from upload-time analysis, and client changes

**Today.** (1) Phone-picked clips: the app cuts 5 s on the device, uploads, calls `analyse` straight away (`vidup_analyse`, `c_vidup` about USD 0.0025 **M**), and the clip is `ready` before Create. (2) Raw library videos (R186): the add already runs probe, poster, ONE vision verdict and the poster embedding (about USD 0.001 **M**) and **prepare-at-Create is a call of the app** (`from-library`, then polling until `ready`, 7 to 9 s **M**), before the Create button works.
**Change (owner rule: nothing that costs money before Create commits).**
| Step | Change |
|---|---|
| Add (raw video) | keep: store, facts (ffprobe, ranged reads), poster 360/720 (compute only, under USD 0.0005). **Remove from add**: the vision verdict and the poster embedding; search by poster starts after the first Create (or an explicit "index my library" action later, charged). Hosting risk of unscanned bytes: private bucket, owner-only access, never shared or played to others, scanned at Create; an unused original of the service path is deleted after 7 days. A decision R186 took ("safety at add, minimal") is **reversed by owner R189**; the lead should confirm |
| Create | the request names the video and the choices (`library_media: [{id, start, sound}]` unchanged; for long video `summary_inputs`). The launcher / lv API **reserves credits first**, then starts the execution whose first state **Prepare** runs the existing `vidup_analyse.analyse` (clip) or the long pipeline (service) for each attached video, in a Map. The Plan step waits for Prepare. A short clip's prepare cost (0.0025) stays inside the video's generation price (as `c_vidup` is today); the clip counters (`video_clips_per_day`) are consumed when Prepare really runs |
| Refusal at Prepare | the whole request is refunded with the neutral message naming the tile; real verdicts record/strike exactly as today |
| Compatibility | `POST video-uploads/{id}/analyse` and `from-library` keep working for old app builds; new builds stop calling them. A `video_preparing` 409 disappears for new builds |
| Cost effect | abandoned uploads cost about USD 0.0003 instead of 0.001 to 0.003; people who Create pay the same, later |
**Client changes (list, no code).** *All three:* remove the "Preparing" chip and its polling in Create (state is now the video's Making screen); remove the per-tile verdict wording; add **Summarize** action on a library video and a "Summaries" entry; quote screen (credits per video, total, balance, plan limits, "not enough credits" with the existing paywall rules); stage progress per video with Cancel; result screen (timeline list with play-from-here, selected parts with reasons, cut video download/share, "Ask again", "Make a video from this"); partial-failure banner per video; show "Only the parts you choose are used" copy instead of "first 5 seconds"; new error codes mapped to localized text (en/es first). *iOS:* background upload already exists (`BackgroundRawUploader`); the timeline player uses AVPlayer seeking on the signed original URL (HEVC `.mov` plays natively). *Android:* the foreground upload service exists; player seeking via ExoPlayer on the signed URL. *Web:* the 2 GB / 10 min raw limits become per-plan (20 GB / 120 min on Max); HEVC may need the poster-plus-download fallback noted in R186; a 20 GB multipart upload from a browser needs part retry and resume (already in the web raw upload client).

## 10. Risks, open questions, engine boundaries

| Topic | Position |
|---|---|
| **Timestamps and speakers (biggest technical risk)** | `gpt-transcribe` returns text only (V today). Without timestamps the index has no times. Fix: D2 (Transcribe) or utterance groups cut at silences (about 8 to 25 s each, each a separate call, time = group start; also gives clean cut points). Slice 1 proves it on 5 minutes |
| 4K, HEVC, high frame rate | analysis reads a 720p-class proxy stream where possible (HEVC decode is the cost driver: C profile); cap 4096 px long side, 120 fps (as raw upload); the cut re-encode keeps source resolution up to the plan |
| VFR, rotation, odd containers | probe reads `r_frame_rate`/`avg_frame_rate`, rotation tag; the cut normalises to constant frame rate and applies rotation; MPEG-TS/AVI/MKV without cues use the Fargate slow path or are refused with a clear reason |
| No audio track / silent / music only | visual-only index (`source: "visual"`), STT skipped (saves 20 to 50 % of the cost, price unchanged); a video with no speech is detected by the silence map and skips STT per chunk |
| Copyrighted material | the person must have the rights: terms of use wording; no public sharing of source; the output cut keeps the user's responsibility. No automated rights detection in v1 (**needs legal advice**, as `PRODUCER.md` risk 1) |
| Unsafe content | text: `intake.check` scope safety on the transcript (chunked); pictures: free moderation then Haiku verdict on the mosaics (about 1 frame every 7 s sampled, so brief content can be missed: documented limit, same as upload checks today); confirm-by-Sonnet before any strike; fails closed |
| Huge files | per-file 20 GB (D3), multipart parts 32 MiB x up to 640 parts (S3 limit 10,000); ranged reads, never a full download; the account's storage plan caps apply |
| Privacy and retention | private bucket, per-account prefix, originals 7 days, results 30 days, delete-now endpoint, account deletion removes `lv/<account>/` (extend `account_deletion.py`), logs never contain transcript text (as `stt.py` logs only status), audio sent to the STT provider only; privacy page must name it |
| Cost runaway | per-job hard cap, global daily USD ceiling, per-account daily source minutes, plan limits, kill switch, no retry loops on paid calls, alarms on hourly spend and on jobs over 80 % of cap; `UNLIMITED_DAILY_SOURCE_MINUTES` for testers |
| Model limits | images per request on Bedrock (**CNV**), structured-output schema limits (v3 hit "compiled grammar too large": keep the timeline schema small, at most 24 optional fields), cut-off outputs (v3 retries once) |
| Quality | the index must be evaluated before launch: 10 videos, a human-labelled list of scene changes and topics; metrics: boundary recall at +-5 s, selection recall for extraction queries |
| STT accuracy on real accents/languages | not measured (the 5-language test was 10 s synthetic clips); needs real recordings (R-series work package 10 of the dictation plan) |
**Engine boundaries needed so the later "create a video from a sketch/prompt" API can reuse everything (listed, not designed):**
1. **Job service**: create/status/result/cancel/webhook/idempotency are generic over a `job_type` (`summarize`, later `create`).
2. **Credit port**: `quote(job) -> credits`, `reserve`, `settle`, `refund` over `common/wallet.py`, independent of the job type; `credits_for_source` and `credits_for_minutes` are two pricing functions behind one `price(job_type, params)`.
3. **Input port**: media references (`library:`, `upload:`, `url:`) resolved once to a work-bucket object, for any job type.
4. **Plan port**: the treatment / beat-sheet request is a plain JSON document (`source_pack` optional), accepted by the launcher from the consumer path and from an internal caller with `prepaid_charge`.
5. **Output port**: result bundles with signed links and formats, webhooks, retention policy.
6. **Metering and limits** (rate limits, concurrency, daily ceilings, per-job USD cap) keyed by account, shared.
7. **Safety port**: text and picture checks callable with a job id and cost recorded to the job ledger.
8. **Stack and keys**: the API gateway/authorizer/keys/webhook tables live in the `lv` stack but are job-type neutral.

## 11. Work packages, first slice, cheaper levers

| WP | Content | Size | Depends on |
|---|---|---|---|
| 1 | **Measurement spike** (first slice below): offline fixtures + one 5-min QA run; confirms STT timestamps, images per call, real token counts and costs | M | none |
| 2 | Deterministic core: probe, chunk plan, audio/silence, scene cuts (coarse+fine), sampling, mosaic builder, with unit tests on generated videos | M | 1 (parameters) |
| 3 | `lv` stack skeleton: bucket, tables, state machine, Lambdas, API (consumer), alarms; resource count check | M | 2 |
| 4 | STT adapter(s): Transcribe batch (words, speakers) and the utterance-group fallback on `common/stt.py`; privacy wording | M | D2 |
| 5 | LLM stages: pass 1, visual pass, reduce, schemas, validators, recorded-output tests; prompts kept short | L | 2, 4 |
| 6 | Selection + validators + cut list + cut render (ffmpeg), quality rules | M | 5 |
| 7 | Credits: `credits_for_source`, quote, reserve/refund/settle, job cap and daily ceilings, plan knobs, unlimited bypass, tests with the wallet table | M | 3 |
| 8 | Client work (iOS, Android, web): quote, progress, cancel, result, Ask again, error codes | L x3 | 3, 7 |
| 9 | Migration: Prepare-at-Create for short clips and raw videos, removal of add-time verdict/embedding, launcher "wait for Prepare" | M | 3 (+ v3 stable) |
| 10 | Producer/treatment input contract, v3 segment assets, `keep_sound` and ducking, "Make a video from this" | L | WP9 of v3, 6 |
| 11 | Customer API: authorizer, keys admin tool, uploads, jobs, webhooks (SQS), rate limits, docs and sandbox keys | L | 7 |
| 12 | Evaluation set and quality review (10 videos, human labels), then 30-min and 2-h QA runs with caps | M | 5, 6 |
| 13 | Fargate slow path / long cut render (only if measurement says Lambda is not enough) | S | 12 |
| 14 | Agent tools for extraction (v2 selection), behind a flag | M | 12 |

**Minimal first slice (WP1 + the thinnest part of 2, 4, 5, 6): one 5-minute QA video, expected live cost USD 0.09 to 0.15 (**E**), hard cap USD 0.40, under the USD 1.00 agent cap.**
1. Source: a 5-minute video built from existing QA videos (narrated, many scene changes; no new generation); the owner's own phone clip is slice 2.
2. **Offline first (free):** generate ffmpeg test clips with known cuts, test scene detection and the mosaic builder on stills; test the validators, cut list, credit function and refund with recorded fixtures and the wallet on moto. Record each with `scripts/record_test_run.py`.
3. **Live, one run, no retry loop:** probe + audio (Lambda or local ffmpeg) -> STT (5 min: USD 0.0225 with `gpt-transcribe` **L**, 0.030 with Transcribe **L**; run the one the owner picks in D2, the other only if the first lacks timestamps) -> pass 1 (about 0.005) -> 2 to 3 mosaics + transcript in ONE Sonnet 5.5 low call (about 0.03) -> selection "a summary in about 60 seconds" (about 0.03) -> cut list -> cut render locally. A throw-away or unlimited test account charges 1 credit (R2) to show the quote and the refund path once (no extra paid call).
4. Record **real** `cost_usd` per stage, tokens, latency, images accepted per call, whether the STT returned timestamps/speakers. Record the run with `--manual --result pass|fail --notes ... --artifact` and the spend in the note (cost_usd + STT + compute).
5. Output: timeline JSON, selection JSON, cut MP4 and a one-page review of whether the timeline is right (watched by a human on the review board).

**What would make it cheaper (ranked by size of effect, all deterministic or measurement-driven):**
| Lever | Effect |
|---|---|
| Skip STT for chunks with no speech (silence map, music only) | removes 20 to 50 % on silent/footage videos; free |
| STT on a lower-bitrate mono 16 kHz track only (already the plan); do not transcribe repeated audio (same hash cached 30 days) | no change in price per minute, avoids repeats |
| Frame budget by content: 2 per minute for static content, 8 only for fast cuts; 49-cell mosaics when text is not needed | visual pass 0.0018 (A) vs 0.0053 (B) |
| Prompt caching of the stable instructions/schema (cache read is 0.05x) | 3 to 8 % of LLM cost |
| Haiku 5.5 low for pass 1 and for the "summary of everything" selection **if** the evaluation shows no loss | pass 1: 0.0007 -> about 0.00007 per minute; selection about 0.03 -> about 0.005 per job |
| Keyframe-only coarse scene pass (`-skip_frame nokey`) and an ARM Fargate/Graviton worker for long cuts | compute 20 to 60 % off; compute is under 10 % of the total anyway |
| Cap entries at 3 per source minute (already the plan) and group scenes | keeps output tokens (the dearest per token) bounded |
| A cheaper STT for plain speech if a provider passes the owner's accuracy test (the repo lists AssemblyAI 0.0025/min, Scribe v3 0.0033/min, **V** 28 Nov; not hunted again here) | up to 0.002 per minute, only with timestamps and the owner's approval |
Biggest single lever on **price** (not cost): D1. The model says our cost is about 15 to 40 % of the net R2 price, so the room to lower the price later exists once measurements confirm it.
