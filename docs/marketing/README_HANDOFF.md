# VideoMK Pulse (the marketing module): handoff pack (tracker R200, written 29 Nov 2026; owner decisions D1-D6 recorded the same day)

You are picking this up with no access to the conversation that produced it. Everything you need to start is in this folder. Base: `origin/ccr-3c41ecff-680028` (the pack came in with branch `marketing-module-spec`; the decisions revision is branch `marketing-module-spec2`). Nothing was deployed, no code was written, no paid call was made (spend USD 0.00; read-only AWS on QA and web research only).

**Product name: VideoMK Pulse.** One-line positioning: *the daily heartbeat of a brand's videos: tell it your brand once, and it plans, makes and, with your approval, publishes a steady stream of on-brand videos.* (Stack and code names keep the technical prefix `mkt`.)

**The six owner decisions (29 Nov 2026) are final for this pack; read `DECISIONS.md` first** (one page per decision: text, rationale, what changed). In short: D1 SLA parked; D2 internal API only, external skeleton kept; D3 YouTube, LinkedIn, TikTok, Instagram, WhatsApp direct, no aggregator; D4 pricing parked, Stripe for web payments; D5 same AWS account, one workspace per customer company; D6 name VideoMK Pulse. **Owner actions with long lead times (Google, Meta, TikTok, LinkedIn registrations) are listed step by step in [`PUBLISHING_AND_COMPLIANCE.md` section 11](PUBLISHING_AND_COMPLIANCE.md#11-owner-actions-start-the-long-lead-registrations-now): they should start now.**

## 1. Index

| File | Read it for |
|---|---|
| `README_HANDOFF.md` (this) | summary, decisions pointer, what you can rely on, rules, deploy, glossary, kickoff prompt |
| `DECISIONS.md` | **the six owner decisions D1-D6**, date, rationale, what changed in the pack |
| `PRODUCT_REQUIREMENTS.md` | personas, user stories with ids and MoSCoW/phase, brand kit, campaigns, calendar, approval loop, web billing (no prices), NFRs |
| `ARCHITECTURE.md` | contexts and Mermaid diagram, three stacks, single table, scheduler decision, failure/refund rules, security, cost model, build-vs-reuse, module API outline |
| `BATCH_INFERENCE_AND_SLA.md` | **Bedrock batch research (read the headline)**, stage waves, measured per-stage costs, worked 30-video table, internal timing targets (SLA parked), engine work package |
| `VIDEOMK_SERVICE_API.md` | the contract with VideoMK: auth, 27 endpoints `S01`-`S27` tagged EXISTS/EXTENDS/NEW, the **external gateway skeleton (not enabled)**, shapes, events, OpenAPI excerpt, 5 sequence diagrams |
| `EXTERNAL_API_SECURITY.md` | D2: defence-in-depth design for a later external front door, auth comparison, WAF/Cognito/API Gateway prices, threat model, checklist, go/no-go |
| `PAYMENTS_STRIPE.md` | D4: Stripe Checkout/Billing/Tax mapped to the credit wallet, webhook security, what not to do |
| `PUBLISHING_AND_COMPLIANCE.md` | D3: YouTube, LinkedIn, Instagram, TikTok, WhatsApp connectors with current rules, order of delivery, **owner actions checklist (section 11)**, consent, AI labelling, licences, GDPR, the legal review list |
| `DATA_MODEL_AND_STATE.md` | entities, keys, indexes, access patterns, four state machines, idempotency, retention |
| `WORK_PACKAGES.md` | work packages with owners, first slice and its test cost, test strategy, risks, the decisions table |

## 2. The product in one page

**What.** VideoMK Pulse is a separate product for businesses and content producers. The owner states brand guidance once (name, logo, colours, tone, voices, languages, forbidden words, disclaimers, platforms). The owner then creates **campaigns** ("30 days about beaches, using our photos"). An LLM plans a calendar of distinct ideas (one model call per campaign); the module orders the videos from VideoMK through a service API, checks each against the brand rules in code, lets the owner approve or edit, and either publishes (YouTube first, then LinkedIn, Instagram, TikTok and WhatsApp sends, always with explicit consent) or offers downloads. Cadence is **daily** ("your daily video") or **all at once** (a month in one go). The credit cost is quoted before launch and capped; prices are not decided yet (D4).

**How it is built.** Independent: its own CDK stacks (`mkt-core`, `mkt-pub`) and code folder; a VideoMK-side gateway stack `videomk-<stage>-svc` is the only door into VideoMK (IAM-signed API, workspace accounts, per-item batch create, status, cancel/retry/resume, editor operations, events). Same AWS account as VideoMK (QA first; prod untouched until the owner says: D5). An external API front door is only a skeleton (`videomk-<stage>-extapi`, off by default: D2). The main VideoMK stack gets 0 new resources (it is at 491 of 500 on QA). The first slice does not even need the gateway: it uses the **existing consumer API** through an adapter.

**Findings that change the plan (read before building):**
1. **Bedrock's 50 % batch discount is not available for Claude Sonnet 5.5 / Haiku 5.5** (AWS model cards and QA service quotas, 29 Nov; **re-verified on the AWS model cards on 29 Nov 2026, second pass: Batch = no for both**). Batch needs >= 100 records per job and has a 24 h default window. Even if enabled, it would save at most 24 % of a 30-video campaign (USD 3.41 -> 2.60). The internal timing target uses on-demand parallel production (30 videos in about 20-45 min, estimated from measured 325-568 s per video); no customer SLA (D1). Batch is a gated later work package. Details: `BATCH_INFERENCE_AND_SLA.md`.
2. The announced failure fields `retry_kind` and `user_message` are **not in the repo** at 1b22df4. Today's fields: `can_retry`, `resumable`, `failed_stage`, `resumes_left`, `charged`, `reject_reason`. Code against an adapter (`FailureView`).
3. Today's consumer API requires a Cognito user and `{user_id}` = token `sub`; cost fields (`c_*`) are **not** returned by `get_video`/`list_videos`; there is no per-request voice option; videos of other planners than v3 may lack stage ledgers. All handled as EXTENDS items in `VIDEOMK_SERVICE_API.md`.
4. YouTube allows **100 uploads per day for the whole Cloud project** (all tenants); raising it needs an audit. **TikTok** needs a per-post creator confirmation (no unattended auto-publish) and posts privately until audited; **WhatsApp** is messaging to opted-in contacts with per-message cost, not social publishing (`PUBLISHING_AND_COMPLIANCE.md` 2C, 2D).
5. Credits can be bought only in the app stores today; business customers pay on the web with **Stripe** (D4 decided: `PAYMENTS_STRIPE.md`); consumer in-app credits stay on the stores.

## 3. What exists in VideoMK today that you can rely on (pointers)

| Need | Exists | Where |
|---|---|---|
| Create video (all options: platform, aspect, resolution, captions, language, look/cast/extras, brief, own_media_only, library media, video clips, theme, watermark) | yes, `POST /users/{user}/videos/generate`, idempotent via `client_request_id` | `docs/CREATE_API.md`, `backend/lambdas/sf_launcher.py` (`validate_options` line 105), route in `backend/backend_stack.py` 601-915 |
| Request check + safety | yes | `POST .../videos/brief`, `docs/INTAKE_AND_SAFETY.md`, `video_brief.py` |
| Status and list, cover, GIF, making progress, `can_retry`, `resumable` | yes | `get_video.py`, `list_videos.py`, `common/making.py`, `common/recovery.py` |
| Cancel, retry (charged), resume (free), delete | yes | `video_retry.py`, `docs/VIDEO_RECOVERY_2026-11-29.md` |
| Editor: read plan, apply ops (13 ops) | yes (v2 engine videos) | `GET .../videos/{id}/plan`, `POST .../edits`, `engine/edits.py`; v2 operation layer is design only: `docs/OPEN_PROJECT_FORMAT_AND_EDITOR_DESIGN.md` |
| Capabilities (aspects, resolutions + credit multiplier, platforms, languages, lengths, looks, cast, plan limits) | yes (no voices list) | `GET .../capabilities`, `capabilities_api.py`, `docs/CREATE_API.md` |
| Voices and languages | Polly generative; en es fr de it pt nl pl fi on QA; voice picked by language/region/brief; no request field | `engine/voices.py`, `docs/LANGUAGES.md` |
| Wallet, credits, plans, refunds, unlimited testers (QA only) | yes | `common/wallet.py`, `common/plans.py`, `docs/CREDITS.md`, `docs/PLANS.md` |
| Cost caps (length-aware USD cap, alarms), v3 per-stage ledger | yes | `docs/COST_CAP_AND_FALLBACK_2026-11-29.md`, `v3_stages` on the video row, `scripts/v3_fallback_report.py` |
| My media library, raw videos, bulk, search | yes | `docs/MEDIA_LIBRARY.md`, `docs/MEDIA_VIDEOS_RAW_2026-11-29.md`, `media_library.py` |
| Share links (CDN, share bucket) | yes | `backend/share_stack.py`, `docs/SHARE_PREVIEWS_2026-11-28.md` |
| Extra-stack pattern | yes | `backend/app.py` (flags `share`, `vidupStack`, `admin`...), `vidup_stack.py`, `share_stack.py`, `admin_stack.py` |
| Customer-API design to copy (keys, webhooks, errors, credit port) | design | `docs/LONG_VIDEO_SUMMARIZATION_DESIGN.md` section 8 and 10 |
| Social publishing research | yes (27 Nov) | `docs/SOCIAL_PUBLISHING_RESEARCH.md` |
| Planner v3 stages and models | yes | `docs/ENGINE_V3_REVIEW_2026-11-29.md`, `ENGINE_V3_SWITCH.md`, `engine/v3/`, `common/model_roles.py` |
| Admin console, kill switches | yes | `docs/ADMIN_CONSOLE_DESIGN_2026-11-28.md`, `admin_stack.py` |
| Test evidence | yes | `scripts/record_test_run.py`, `scripts/verify_test_evidence.py`, `test-evidence/README.md` |
Measured numbers used across the pack come from a read-only scan of the QA Videos table (10 completed planner-v3 videos with stage ledgers) and from `docs/ENGINE_V3_LIVE_QA_2026-11-29.md`, `docs/COST_CAP_AND_FALLBACK_2026-11-29.md`.

## 4. Non-negotiable rules for the next session

* **QA only.** Account **552357225438**, region **eu-west-1**, profile `qa`. Nothing on prod (account 464863885161, us-west-2) without the owner. Never print or dump env, tokens, keys or secrets; never commit them.
* **Spend discipline** (`AGENTS.md`, owner rule R182): deterministic checks first (unit tests, fakes, recorded fixtures, `cdk synth/diff`); every paid call (LLM, speech, image/video, render) gets its expected cost written down before it runs; **hard cap USD 1.00 per agent** unless the lead sets a higher cap in writing; at most 1-2 real videos per verification; no parallel fan-out of paid calls; no retry loops on paid calls; record actual spend (`cost_usd + c_render + c_stt + c_vidup`, plus any direct Bedrock/Polly) in the final report and in the `--manual` evidence note; weekly QA ceiling about USD 25 (lead).
* **Tests and evidence:** run tests and verifications through `scripts/record_test_run.py --by <your-agent-label> --label <suite>` and commit the `test-evidence/` files with the work; non-pytest checks with `--manual --result pass|fail --notes ... --artifact ...`; never edit `test-evidence/` by hand; verify with `scripts/verify_test_evidence.py` before pushing.
* **Machine:** 16 GB laptop: **never the full backend suite**; one heavy process at a time; one mobile build at a time; about three heavy agents at most.
* **Git:** never `git add -A` (add files by name); push only to the branch you were given; no PR unless asked; commit trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; record every new requirement in `docs/REQUIREMENTS_TRACKER.csv` (append at the end, careful CSV quoting, do not reorder).
* **Product rules from the owner:** Polly only for speech output (no other speech provider); **no quality loss in whiteboard or cartoon looks**; **do not bias prompts**: simple prompts, no special-case rules, no name lists (brand rules are enforced by code on the stored plan, not by prompt text); never silently drop a chosen look; a safety stop stops the video; owner wants deploy without asking on QA (and prod only with the owner); be proactive.
* **Independence:** the module touches VideoMK **only** through the service API. Do not modify `backend/` except through the work packages marked SVC/ENG and only when the lead assigns them. The main stack must stay at 0 new resources.
* Embedding rule from memory notes: Cohere Embed v4 via Bedrock, never Titan (relevant only if the module ever embeds).

## 5. Deploying to QA by hand (the lead's scripts live in the lead's /tmp)

The repo has `backend/scripts/deploy.sh` (refuses unless the profile's account matches `stages.json`) and the extra-stack pattern in `backend/app.py`. The manual equivalent for a module stack, run on a machine with the `qa` profile:
```
cd marketing/cdk                       # your new CDK app (WP-M00), modelled on backend/app.py
export AWS_PROFILE=qa AWS_REGION=eu-west-1 AWS_DEFAULT_REGION=eu-west-1
aws sts get-caller-identity --query Account --output text      # must print 552357225438
npx aws-cdk@latest bootstrap aws://552357225438/eu-west-1      # once
npx aws-cdk@latest diff   videomk-qa-mkt-core -c stage=qa -c mkt=1 [-c svcApiId=<id> ...]
npx aws-cdk@latest deploy videomk-qa-mkt-core -c stage=qa -c mkt=1 --require-approval never
```
Context flags carry names the module needs from the VideoMK side (service API id/URL, event bus name), read the same way `vidup_stack.main_stack_values` reads them; never cross-stack references. VideoMK-side stacks (`videomk-qa-svc`) are deployed by the lead with `-c svc=1` in the same pattern (see `app.py` for `share`, `vidupStack`). Context flags for the main stack (planner, looks, languages, models: `-c planner=v3`, `readyAspects`, `videoLanguages`, `planModelId`, `reviewModelId`, `maxVideoCostPerMinUsd`...) are documented in `docs/DEPLOY.md`, `docs/ENGINE_V3_SWITCH.md`, `docs/COST_CAP_AND_FALLBACK_2026-11-29.md` and `backend/stages.json`; ask the lead for the exact flag set currently on QA.
**Prerequisites to ask the lead for before the live smoke:** a QA service tester account (the unlimited flag exists only on QA, set by an admin) and how to obtain its token without printing it.

## 6. Glossary
| Term | Meaning |
|---|---|
| **Workspace** (module) | in plain words: a **separate container inside VideoMK Pulse that holds one business's media, credit balance and videos** (plus its brand kits, campaigns and members). **Recommended default (D5): ONE workspace per customer company, with the brand kits as records inside it.** A separate workspace per brand only if a customer asks for separate billing or strict separation (then a second workspace; nothing else changes). Earlier drafts proposed one workspace for every brand kit; that was dropped as needlessly complex |
| Workspace account (`wa_...`) | the VideoMK-side account (one per workspace) that a workspace's videos and credits live in (plan `business`) |
| Brand kit | the stored brand guidance of one brand |
| Campaign | a goal + topic + cadence + N items + approval mode + cap |
| Plan item (`it_...`) | one planned video of a campaign (a calendar slot) |
| Video job (`vj_...`) | one VideoMK video made for an item (attempts are numbered) |
| Publication | one post of an item to one connector account |
| Connector | an OAuth link to a platform account (YouTube channel...) |
| Slot | the planned publish time of an item |
| Produce-by | the time an item must be `ready` (slot minus lead, default 24 h) |
| Wave | one stage of the planner run for many videos together (batch idea) |
| Gate G1/G2/G3 | conditions to start batch work (`BATCH_INFERENCE_AND_SLA.md` 8) |
| VideoMK Pulse | product name of the module (D6); `mkt` is the technical prefix |
| D1-D6 | the six owner decisions of 29 Nov 2026 (`DECISIONS.md`) |
| `S01`-`S27` | service API endpoint ids |
| EXISTS / EXTENDS / NEW | state of an endpoint today / to add fields / to build |
| M, L, E, CNV, V, S | measured, list value, estimate, could not verify, verified, secondary source |
| v3 / v2 | planner versions; `v2-fallback` = v3 failed and v2 planned (`ENGINE_V3_SWITCH.md`) |
| K0-K5 | editor operation cost classes |
| Credit | one started minute of video (15-60 s = 1; 4K x2) |
| `c_script`, `c_speech`, `c_render`, `c_stt`, `c_vidup`, `cost_usd` | cost fields on the video row (USD) |

## 7. KICKOFF PROMPT (paste into the new session)

```
You are the build agent for VideoMK Pulse, the VideoMK marketing module (tracker R200; technical prefix `mkt`). Repo: /Users/chleiva/code/videomk. Create a worktree from the branch that carries docs/marketing/ (marketing-module-spec, or its merge) and a new branch of your own named by the lead; push only that branch; no PR, no deploy to prod, no `git add -A`, commit trailer "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>". Read AGENTS.md first, then docs/marketing/README_HANDOFF.md, DECISIONS.md (the six owner decisions of 29 Nov 2026 are final: SLA parked, internal API only with the external gateway as a disabled skeleton, five direct platforms, pricing parked and Stripe for web payments, same AWS account with ONE workspace per customer company, name VideoMK Pulse) and the other files in docs/marketing/. QA only (account 552357225438, eu-west-1, profile qa); never print or commit secrets.

Goal: build the FIRST SLICE (WP-M00..M06, M09 and the smallest slice of M07 in docs/marketing/WORK_PACKAGES.md section 3): brand kit, campaign + AI calendar generation (one model call per campaign), quote, creation of 3 videos on QA through the EXISTING consumer API via a VideoMKClient adapter (CognitoClient), brand checks in code on the stored plan, manual download. The module is independent: new folder marketing/ with its own CDK app and stacks; the backend/ folder and the main stack stay untouched (0 new resources). Code against the interface in docs/marketing/VIDEOMK_SERVICE_API.md and keep a FakeVideoMK so the svc gateway can replace the adapter later.

Rules: deterministic tests first (state machines, validators, fakes, recorded fixtures from backend/tests/fixtures/v3); run tests only for marketing/tests, never the full backend suite on the 16 GB laptop; every test run through scripts/record_test_run.py --by <your-label> --label <suite>; commit test-evidence/ with the work; verify with scripts/verify_test_evidence.py before pushing. Spend: state the expected cost before any live call; cap USD 1.00 for you (expected 0.25-0.40: one calendar call for 3 items about 0.05, three 30 s 1080p videos about 0.2-0.33); one live run, no retry loops; record the real spend (cost_usd + c_render + c_stt + c_vidup + your own Bedrock calls) in your final report and in the --manual evidence note. Product rules: Polly only; no quality loss in whiteboard/cartoon; do not bias prompts (short prompts, no rule lists, no name lists: brand rules are checked by code after planning); safety stops are final.

First steps: (1) ask the lead for a QA tester token mechanism (do not print it); (2) WP-M00 scaffold and cdk synth with resource counts; (3) WP-M01 interface + FakeVideoMK + FailureView + fixtures; (4) WP-M02 state machines with table-driven tests; then M03-M06, then the single live smoke. Report back: files, tests recorded (with evidence sha), spend, what blocks S2 (the svc stack WP-SVC1-5 is VideoMK-side and not yours unless the lead assigns it). Do not start batch inference work (gated, see BATCH_INFERENCE_AND_SLA.md), the external API stack (parked, EXTERNAL_API_SECURITY.md), publishing connectors or Stripe (later phases; the owner starts the platform registrations in PUBLISHING_AND_COMPLIANCE.md section 11 now, and they take weeks). Never write prices or SLA promises into code, UI strings or docs.
```
