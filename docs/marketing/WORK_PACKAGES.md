# VideoMK Pulse (the marketing module): work packages, first slice, tests, risks, decisions (R200, 29 Nov 2026; decisions D1-D6 applied)

Sizes (repo convention): **S** under 2 days, **M** 3-6, **L** 7-15 agent-days (**E**). Owners: **MKT** = the marketing build session; **SVC** = VideoMK side, the service gateway stack (lead assigns); **ENG** = planner/engine owner; **ADM** = admin console owner; **OWNER**/**LEGAL** = non-engineering. Ids of endpoints (`S01`...) are in `VIDEOMK_SERVICE_API.md`; entity names in `DATA_MODEL_AND_STATE.md`.

## 1. Phases
| Phase | Delivers | Needs |
|---|---|---|
| **S1 first slice** | brand kit, calendar generation, quote, 3 videos made on QA through the **existing consumer API** (`CognitoClient`), brand checks, manual download. One tenant, QA only, no publishing | nothing from VideoMK (EXISTS endpoints only) |
| **S2 scale** | service gateway, workspace accounts, batch create, daily cadence, events, Stripe billing, roles, email (no SLA tiers: D1) | WP-SVC1-5 |
| **S3 publish** | YouTube connector, consent, AI labels, kill switch, audit | Google verification, legal items |
| **S4 LinkedIn + Instagram** | direct connectors, analytics, review links | Meta Business Verification + App Review, LinkedIn Community Management (owner actions A-D) |
| **S5 TikTok + WhatsApp** | TikTok (review-then-publish, audit) and WhatsApp sends to opted-in contacts | TikTok audit, Meta verification, legal items |
| **Parked** | external API (skeleton), SLA, pricing | D2, D1, D4: owner reopens |
| **Gated** | Bedrock batch waves | gate G1-G3 (`BATCH_INFERENCE_AND_SLA.md` 8) |

## 2. Epics and work packages

| WP | Epic | What | Owner | Size | Depends on | Acceptance criteria |
|---|---|---|---|---|---|---|
| WP-M00 | Foundation | `marketing/` scaffold: CDK app (`marketing/cdk/app.py`, stacks `mkt-core`, `mkt-pub`), Python package, pytest config, `scripts/` for synth and a manual deploy, tracker/test-evidence wiring | MKT | S | - | `cdk synth` of both stacks passes; resource count printed and < 300 each; main `backend/` untouched (`git diff --stat backend` empty); tests recorded via `scripts/record_test_run.py` |
| WP-M01 | Foundation | `VideoMKClient` interface, **FakeVideoMK** (deterministic simulator: success, slow, 402, 403 plan, 429 paused, failed resumable, failed restart, rejected, cost cap), `CognitoClient` (existing routes, tester token from env, never printed), `FailureView` adapter (maps existing fields and the announced `retry_kind`/`user_message`), recorded-response fixtures | MKT | M | - | contract tests: every method of the interface runs against the fake and, with a flag, one live read-only call on QA; fixtures reuse `backend/tests/fixtures/v3/*.plan.json`; no secret in logs |
| WP-M02 | Foundation | single-table data layer + repository, tenant-prefix enforcement, entity models, state machines as pure functions with table-driven tests | MKT | M | M00 | tests: every transition in `DATA_MODEL_AND_STATE.md` 3, illegal transitions raise, no query without tenant prefix, no scan, idempotent writes (replay twice = same state) |
| WP-M03 | Brand | brand kit CRUD, asset index (library ids), forbidden-terms checker (code), disclaimers, versioning | MKT | M | M02 | checker finds terms in a stored plan fixture (case, accents, plurals handled by simple normalisation, **no built-in word lists**); kit versions pinned by campaigns |
| WP-M04 | Planning | calendar planner: schema-bound call (Sonnet 5.5 medium, own model ids), validators (N items, distinct angles, series, forbidden terms, length, assets exist), one patch round, cost accounting, recorded fixtures (a saved 30-item calendar and saved bad outputs) | MKT | M | M03 | validators proven on fixtures without a model; one live call for N=3 costs under USD 0.10 and is recorded; no prompt lists rules (owner rule) |
| WP-M05 | Orchestration | campaign orchestrator (Step Functions + SQS work queue), governor `max_in_flight`, sweeper (5-min, GSI1), reconciler, internal timing clock, retry/resume policy, caps, pause/stop | MKT | L | M01, M02 | on the fake: 60-item campaign completes with injected failures; stuck-item reconciler fires; stop cancels in-flight; cap stops at the cent; replaying events never double-dispatches |
| WP-M06 | Money | quote (module side), budget caps, daily ceiling, kill switch `stop_mkt_create`, alarms | MKT | S | M05 | quote equals the VideoMK rule (`credits_for_minutes`) on a table of cases; a campaign at its cap goes `blocked` |
| WP-M07 | API/UI | module API `/mkt/v1` (own Cognito pool, JWT), minimal web app: brand kit, calendar, launch with quote, Today, downloads | MKT | L | M02-M06 | API tests incl. cross-tenant 404/403; accessibility basics; EN and ES strings |
| WP-M08 | Privacy | deletion cascade, audit log, retention rules, export | MKT | M | M02 | moto-based deletion test: no row or object of the workspace remains except the tombstone; VideoMK `S18` called per video |
| WP-M09 | Delivery | download: per-item MP4 + cover + description, zip of a campaign (TTL 7 days) | MKT | S | M05 | zip opens; links expire |
| WP-SVC1 | Service API | stack `videomk-<stage>-svc`: HTTP API IAM auth, authoriser by owner tag, S01 S02 S03 S25 S26 S27, OpenAPI file in repo (with `x-vmk-exposure` tags), resource count check | SVC | L | D5 (same account) | `cdk diff` main stack = no change; role without the tag gets 403; account create/grant/read works on QA; OpenAPI validates |
| WP-SVC2 | Service API | S06-S09, S10 quote, S11 create (+`campaign_ref`, `mode`, `max_cost_usd`, idempotency alias), S12 batch, S13/S14 (+cost, failure, filters, cursor), S15-S19, S20, S21 | SVC | L | SVC1 | contract tests against the OpenAPI; per-item results in batch; 402/429 stop-after rule; `get` returns 200 for making videos; business account can create a 30 s video on QA (cost under USD 0.15) |
| WP-SVC3 | Service API | events: `videomk-<stage>-events` bus, S23/S24, emission points in finalize/mark_failed/mark_rejected/cancel/add_cost (code + inline policy statements only), signed webhooks for external | SVC | M | SVC1 | one event per transition, dedupe by id, module rule receives it; main stack resource count unchanged |
| WP-SVC4 | Service API | plan `business` in `common/plans`, no-Cognito account audit (R-SVC-1), S04 usage, S05 delete | SVC | M | SVC1 | account deletion test; plan limits enforced; usage totals equal the sum of video rows |
| WP-SVC5 | Engine glue | `options.voice`, `capabilities.voices` + `batch`, failure fields (`retry_kind`, `user_message`, `failure_code`), cost fields in `get_video` | SVC/ENG | M | - | golden tests keep v2 prompts byte-identical; fields additive; no prompt change |
| WP-M10 | Cadence | daily cadence, produce-ahead lead, Today, `late` handling, email notifications | MKT | M | M05, SVC1 | simulated 30-day clock on the fake: one item ready per day, late path tested |
| WP-M11 | Timing | internal timing measurements and concurrency tuning from live numbers (no customer SLA, no compensation credits, no tiers: decision D1) | MKT | S | SVC2 | measured p50/p90 per video and per campaign recorded; governor tuned on the fake and on one live smoke |
| WP-M12 | Billing | **Stripe** (decision D4): Checkout + Customer Portal, verified webhook, credit grants (`S03`) idempotent by payment/invoice id, Stripe Tax, reconciliation job; test mode first; `PAYMENTS_STRIPE.md` | MKT + OWNER | L | SVC1 (or an admin grant script for S1) | signature verification tests with recorded events; grant idempotent by invoice id; reconciliation finds injected mismatch; no card data in logs/rows |
| WP-P1 | Publishing | connector framework (`Publisher` interface), consent records, Secrets Manager/KMS, publish queue, kill switch, held state | MKT | L | M02 | tokens never in logs/APIs (grep tests); consent rows immutable; kill switch holds within 60 s |
| WP-P2 | Publishing | YouTube connector (OAuth, resumable upload, `publishAt`, labels, thumbnail, quota counters) and Google verification submission | MKT + OWNER | L | P1, Google app | upload of a private test video on a test channel on QA; quota counter; revoke deletes data |
| WP-P3 | Compliance | AI-label defaults, disclaimers, `madeForKids` question, per-platform spec checker, legal list closed or accepted | MKT + LEGAL | S | P2 | label always present by default; spec checker rejects an over-length file |
| WP-P4 | Publishing | **LinkedIn** connector (member then company page; Videos API upload, version pinning) | MKT + OWNER | M | P1, LinkedIn app | private test post on a test profile; token reminder day 50 |
| WP-P5 | Publishing | **Instagram Reels** connector (Instagram Login, container flow, `is_ai_generated`, module-side scheduling) | MKT + OWNER | M | P1, Meta app review | Reel published to a test professional account; publishing-limit counter |
| WP-P6 | Publishing | **TikTok** connector with the compliant per-post UX (creator confirmation), inbox/draft mode, rotating refresh token | MKT + OWNER | L | P1, TikTok audit | private post on a test account; UX checklist from the audit passes |
| WP-P7 | Publishing | **WhatsApp** sends: connector, audience lists with consent proof, template builder, opt-out handling, cost preview and cap, quality monitor | MKT + OWNER + LEGAL | L | P1, Meta verification | send to 3 opted-in test numbers; opt-out enforced; cap stops a send |
| WP-X1 | External API (parked) | build the `videomk-<stage>-extapi` stack from `EXTERNAL_API_SECURITY.md`: only when a pilot customer exists and the owner reopens D2 | SVC | L | SVC1-3, security checklist | the go/no-go in that document; includes the independent pen test |
| WP-M13 | Analytics | YouTube Analytics/Data read, 30-day refresh, digest for the next calendar | MKT | M | P2 | metrics shown; digest optional and off by default |
| WP-M14 | Teams | roles, invitations, review link for clients | MKT | M | M07 | role matrix tests |
| WP-M15 | Ops | dashboards, alarms, runbook, admin kill switches, ADM integration (read-only page) | MKT + ADM | M | M05 | alarm drill; runbook walk-through |
| WP-B1 | Batch spike | one 100-record Bedrock batch job on Haiku 4.5 (cost about USD 0.03), then ask AWS about 5.5 batch | ENG or MKT with lead OK | S | - | answers (a)-(e) of `BATCH_INFERENCE_AND_SLA.md` 8; **not needed for S1/S2** |
| WP-ENG-BATCH | Batch | `llm_batch` adapter and resumable stage waves in planner v3 | ENG | L | gates G1-G3 | per that doc; v2 prompts byte-identical; fallback on-demand per record |

## 3. First slice (S1): deliver value fast and cheap

**Scope:** WP-M00, M01, M02, M03, M04, M05 (without daily cadence), M06 and the smallest slice of M07 (JSON API, one HTML page or CLI), M09.
Flow: create a brand kit -> create a campaign (topic + 3 items, 30 s, 9:16, 1080p, mix `real` and `whiteboard`, own library assets optional) -> calendar generation -> quote -> launch -> `CognitoClient` creates 3 videos on QA (idempotency key `item:attempt` as `client_request_id`) -> poll `GET /users/{u}/videos` -> on `COMPLETE` read the plan (`GET .../videos/{id}/plan`), run the brand checks, download MP4 + cover + description -> items `ready` -> zip. **No svc stack, no publishing, one tenant, QA only.**
Token: ask the lead for a QA service tester (unlimited flag, QA only) and the way tokens are minted (the lead's local `mint-tokens.sh`, not in the repo); never print or commit a token.

**Live test cost (spend rules, `AGENTS.md`):**
| Item | Expected | Basis |
|---|---|---|
| Calendar call, N=3 | USD 0.03-0.07 | about 3k in, 3k out tokens at 2/10 per MTok (E) |
| 3 videos, 30 s, 9:16, 1080p, 2 real + 1 whiteboard | USD 0.20-0.33 | measured 0.066 (real 32 s), 0.098-0.109 (whiteboard 32 s) (M, `ARCHITECTURE.md` 11) |
| **Total** | **about USD 0.25-0.40; hard cap USD 1.00** | stop at the cap and report; no retry loop on paid calls; one run |
Plan: use existing QA videos and saved plans as fixtures for everything that does not need a new video; run the live smoke once at the end; record with `scripts/record_test_run.py --manual --by <label> --label mkt-s1-live --result pass --notes "... spend ..." --artifact <report>`.

## 4. Test strategy
| Layer | What | Cost |
|---|---|---|
| Unit | pure state machines, validators, brand checker, quote math, key builders (table-driven) | 0 |
| Fakes | `FakeVideoMK` with scripted outcomes and latency; fake platform publisher; fake clock for 30-day daily plans | 0 |
| Contract | OpenAPI of the svc API validated against client calls and fake responses; recorded real responses (captured once from QA, secrets stripped) replayed; a "drift" test fails when fixtures and OpenAPI disagree | 0 |
| Infra | `cdk synth` + resource counts per stack (< 300), main stack diff empty, IAM assertions (module role can only `execute-api:Invoke` on svc), no `scan`, no wildcard secrets access | 0 |
| Isolation and privacy | cross-tenant read attempts (404/403), deletion cascade on moto, log scrubbing tests | 0 |
| Load (on fakes) | 1,000 items, 20 in flight, injected failures: no double dispatch, bounded retries | 0 |
| Live smoke | one per milestone: S1 (3 videos), S2 (svc: 5 videos incl. a batch of 5, USD 0.6 cap), S3 (one private YouTube upload, no model cost) | each under USD 1.00; lead sets a higher cap in writing if needed |
Run only the module's own pytest (small, `marketing/tests`); **never the full backend suite on the 16 GB laptop**.

## 5. Cost guardrails
Per-campaign `budget_cap_usd`, per-workspace daily ceiling, global daily ceiling (alarm at 80 %), per-video `max_cost_usd` lower than VideoMK's length-aware cap, no auto-retry on `CostCapExceeded`, one automatic resume per failure, quote before launch, kill switches. Weekly QA ceiling about USD 25 (lead). Spend recorded in every evidence note: `cost_usd + c_render + c_stt + c_vidup` plus Bedrock calls of the module itself.

## 6. Risks and mitigations
| # | Risk | Likelihood / impact | Mitigation |
|---|---|---|---|
| R1 | **Bedrock batch unavailable for 5.5**, owner expects 50 % saving | certain today / high (expectation) | state it first (done, re-verified 29 Nov); on-demand is faster anyway; spike and gates; format levers |
| R2 | Main stack resource limit (491/500) | high / blocks any route | module and svc in own stacks; 0 resources in main; `cdk diff` gate |
| R3 | Workspace accounts break Cognito assumptions (R-SVC-1) | medium / high | audit `user_id` consumers in WP-SVC4; start with the CognitoClient slice so the audit is not on the critical path |
| R4 | YouTube 100 uploads/day shared by all tenants; verification 10 days; audit lead time unknown | high at scale / high | per-tenant caps, counter, early audit filing, download-only fallback, start verification at WP-P2 start |
| R5 | Spam/"inauthentic content" enforcement against templated daily videos | medium / high (channel strikes) | distinct angles, human approval first posts, post caps, own assets, Terms |
| R6 | One bad brand trips VideoMK safety strikes for all campaigns of its workspace | medium / medium | default is one workspace per customer company (D5, simpler); a separate workspace per brand on request; surface `paused` per campaign; owner support path |
| R7 | Cost surprises (4K, long videos, retries, fallbacks to v2: R198 showed USD 1.58 for one 12 min video) | medium / medium | default 1080p, length limits per plan, caps, no auto retry on cap |
| R8 | Planner v3 fallback to v2 and quality variance (1 of 12 fell back on QA; staged and cartoon-board paths barely run live) | medium / medium | read `planner` and fallback reason in `S13`; QA the exact looks a campaign uses before launch |
| R9 | VideoMK failure fields `retry_kind`/`user_message` not yet in the repo | certain / low | `FailureView` adapter; SVC5 |
| R10 | Cross-region/global Bedrock profiles vs EU residency promises | medium / legal | do not promise EU-only processing until D5/legal |
| R11 | Platform policy drift (TikTok/Meta/YouTube change within weeks) | high / medium | re-read pages before each connector; connector behind `Publisher` interface |
| R12 | Token leakage | low / critical | Secrets Manager + KMS, grep tests, no tokens in DynamoDB/logs, rotation, least privilege |
| R13 | Credits sold outside the stores need a payment provider, tax entity, refunds | certain / medium | D4 decided: Stripe (`PAYMENTS_STRIPE.md`); keep money ledger in the module; reconcile daily; VAT registration by the owner |
| R15 | Platform registrations (Meta, TikTok audit, LinkedIn Community Management, Google) take weeks and can be rejected | high / high | owner actions A-D start now (`PUBLISHING_AND_COMPLIANCE.md` 11); manual download is always the fallback; aggregator only as TikTok contingency |
| R16 | TikTok rules require a per-post creator confirmation, so unattended auto-publish is not possible; WhatsApp is messaging with consent and per-message cost | certain / medium | state it in the product (US-P06, US-P07); no auto-publish promise for TikTok; WhatsApp cap and consent proof |
| R17 | Opening an external API would expose the platform to attack and cost runaway | low (parked) / critical | stays internal (D2); `EXTERNAL_API_SECURITY.md` design, checklist and go/no-go first |
| R14 | Mac capacity (16 GB): heavy local runs | medium / low | only module tests, one process at a time, no mobile builds |

## 7. Open questions (for the lead or owner, not blocking S1)
1. Who builds the svc stack and when (WP-SVC1-5 are VideoMK-side)?
2. Does the owner want the module to share the consumer Cognito pool for sign-in (single sign-on with VideoMK users) or a separate business pool? (Recommended: separate.)
3. Is a trial (free 3-video campaign) allowed? Free-plan abuse controls (device proof) do not apply to web.
4. Domain, legal entity and VAT registration for web billing (D4 decided Stripe; the owner confirms the entity and country).
5. Languages for the module UI beyond EN/ES.
6. Is a human review step by staff needed for the first customers (brand safety)?
7. Retention of generated videos for lapsed subscribers.

## 8. OWNER DECISIONS (6): all taken on 29 Nov 2026
Full text, rationale and what changed in the pack: `DECISIONS.md`.

| # | Decision | Outcome (29 Nov 2026) |
|---|---|---|
| **D1** | SLA tiers and the batch stance | **Parked** ("too early"). Batch/SLA document kept as research and internal engineering targets; no customer SLA tiers, no compensation rules, no Economy tier. Bedrock batch is not available for Sonnet 5.5 / Haiku 5.5 (re-verified 29 Nov). |
| **D2** | Internal-only or external API first | **Internal only first** (IAM-signed, same account); **skeleton kept** for an external API, built only if it can be made hyper-secure at near-zero cost: `EXTERNAL_API_SECURITY.md` (about USD 15 idle, 25 with traffic per month, **E**); stay internal until its checklist passes. |
| **D3** | Platforms and aggregator or direct | **YouTube, LinkedIn, TikTok, Instagram, WhatsApp, all direct, no aggregator** (aggregator only as a TikTok contingency); order: download, YouTube, LinkedIn, Instagram, TikTok, WhatsApp; owner actions to start now: `PUBLISHING_AND_COMPLIANCE.md` 11. |
| **D4** | Pricing and web payments | **Pricing parked** ("too early"); only cost-per-video facts kept. **Web payments: Stripe** (owner has an active account): `PAYMENTS_STRIPE.md`. |
| **D5** | AWS topology and workspace granularity | **Same AWS account** (QA 552357225438 eu-west-1 first; prod untouched). **One workspace per customer company** (brand kits are records inside); a separate workspace per brand only on request. |
| **D6** | Name of the module | **VideoMK Pulse** ("the daily heartbeat of a brand's videos"); technical prefix `mkt` stays. |
