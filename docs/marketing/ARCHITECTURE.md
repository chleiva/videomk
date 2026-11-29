# VideoMK Pulse (the marketing module): architecture proposal (R200, 29 Nov 2026; owner decisions D1-D6 applied)

Product name **VideoMK Pulse** (D6); stack and code names keep the technical prefix `mkt`. Decisions and what they changed: `DECISIONS.md`. Topology (D5): **same AWS account as VideoMK, QA (552357225438, eu-west-1) first; the prod account is untouched until the owner says**. Labels: **M** measured on QA, **L** documented/list value, **E** estimate, **CNV** could not verify. Product behaviour: `PRODUCT_REQUIREMENTS.md`. The API between the module and VideoMK: `VIDEOMK_SERVICE_API.md` (endpoint ids `S01`...). Entities and states: `DATA_MODEL_AND_STATE.md`. Batch and SLA: `BATCH_INFERENCE_AND_SLA.md`.

## 1. Principles (non-negotiable)
1. **Independent product.** The module lives in its own CDK stacks and its own code folder (`marketing/` at the repo root, not under `backend/lambdas/`). The main VideoMK stack `videomk-qa` is at **491 of 500** CloudFormation resources (`docs/MEDIA_VIDEOS_RAW_2026-11-29.md` 3: it reached 503 once with three routes): **the module adds 0 resources there.**
2. **Only an API crosses the line.** No shared DynamoDB tables, Lambdas, buckets, Cognito pool or state machines. The existing `videomk-qa-share` stack reads the main videos table by name; **do not copy that pattern**.
3. **VideoMK stays unaware of marketing.** It sees ordinary accounts (a "workspace account") and ordinary videos. All marketing concepts (campaign, calendar, brand kit, publication) live only in the module.
4. **Adapter first.** The module codes against a `VideoMKClient` interface with two implementations: `CognitoClient` (the existing consumer API `/users/{user}/...`, usable today on QA with a tester token, zero VideoMK change) and `SvcClient` (the service API `S01`-`S27`, SigV4). The first slice ships on `CognitoClient`.
5. **Deterministic first, models second** (AGENTS.md spend rules): calendar = one model call per campaign; everything else (validation, scheduling, brand checks, publishing) is code.

## 2. Bounded contexts and components

```mermaid
flowchart LR
  subgraph Customer["Customer side"]
    WEB["VideoMK Pulse web app (later: own site stack)"]
    EXT["External API clients (skeleton, not enabled: EXTERNAL_API_SECURITY.md)"]
  end
  subgraph MKT["videomk-STAGE-mkt-core (module)"]
    API["Module API /mkt/v1 (HTTP API + JWT, own Cognito pool)"]
    BK["Brand kits + assets service"]
    CAL["Calendar planner (1 Bedrock call per campaign)"]
    ORCH["Campaign orchestrator (Step Functions)"]
    SCH["Scheduler: 5-min sweeper + EventBridge Scheduler (publish-at)"]
    VC["Video client (VideoMKClient)"]
    EVT["Event bus mkt-bus"]
    DDB[("DynamoDB single table mkt")]
    S3A[("S3 assets + exports")]
    BILL["Billing + quota service"]
  end
  subgraph PUB["videomk-STAGE-mkt-pub (module, tokens isolated)"]
    PC["Publisher connectors: YouTube (MVP), LinkedIn, Instagram, TikTok, WhatsApp"]
    SEC[("Secrets Manager + KMS: OAuth tokens")]
  end
  subgraph SVC["videomk-STAGE-svc (VideoMK side, owned by VideoMK team)"]
    GW["Service API /svc/v1 (HTTP API, IAM SigV4)"]
    ADP["Thin Lambdas reusing VideoMK code paths (launcher, wallet, library, editor)"]
  end
  subgraph VMK["videomk-STAGE (main stack, unchanged)"]
    ENG["Launcher, Step Functions, planner v3, render, wallet, library, editor"]
  end
  WEB --> API
  EXT -.-> API
  API --> BK & CAL & ORCH & BILL
  ORCH --> VC
  SCH --> ORCH
  VC -->|"SigV4 HTTPS"| GW --> ADP --> ENG
  ENG -. "events (EventBridge)" .-> EVT
  ORCH --> EVT
  EVT --> PC
  PC --> SEC
  PC -->|"HTTPS (OAuth)"| NET["YouTube / LinkedIn / Instagram / TikTok / WhatsApp"]
  BK --> S3A
  ORCH --> DDB
  BK --> DDB
```

| Context | Owns | Does not do |
|---|---|---|
| Identity and workspace | users, roles, workspaces (one per customer company by default, brand kits inside it: D5), invitations | VideoMK sign-in (separate pool) |
| Brand | brand kits, assets index, rules | storing media bytes for VideoMK use (those go to the VideoMK library via `S07`) |
| Campaign planning | campaigns, calendar generation, validators | writing videos |
| Production orchestration | plan items -> VideoMK jobs, retries, caps, internal timing clock | planner stages, rendering |
| Publishing | connectors, consent, schedule, per-platform packaging | video creation |
| Billing and quota | subscription, credit grants, caps, invoices | VideoMK's credit ledger (it only grants into it, `S03`) |
| Analytics (S4) | metrics pull and digest | |
| Audit and admin | events, kill switches, tenant admin | |

## 3. Stacks (own CDK app `marketing/cdk/`, same account, per stage)

| Stack | Holds | Resource estimate (E) | Owner |
|---|---|---|---|
| `videomk-<stage>-svc` | service API gateway for VideoMK (HTTP API with **IAM authorisation**), about 10 thin Lambdas, subscriptions table, EventBridge bus `vmk-events` rules, alarms. Pattern: `vidup_stack.py` / `share_stack.py` (reads the main stack's names from the deployed launcher or `-c` values, no cross-stack references) | 130 | **VideoMK/lead** (an engine-side deliverable; the marketing session does not build it) |
| `videomk-<stage>-mkt-core` | module API (HTTP API + JWT, own Cognito user pool), DynamoDB `mkt` table, S3 bucket, about 22 Lambdas, 2 Step Functions, Scheduler group, SQS+DLQ, `mkt-bus`, alarms, dashboard, SSM config | 230 | marketing session |
| `videomk-<stage>-mkt-pub` | connector Lambdas, OAuth start/callback routes, Secrets Manager, KMS key, publish queue + DLQ | 60 | marketing session |
| `videomk-<stage>-extapi` (**skeleton, not enabled; deploy flag `-c extapi=1` absent by default**) | external front door: WAF, API Gateway REST API, Cognito resource server, key mapper and spend guard, webhook egress; holds no business data; design, price and go/no-go in `EXTERNAL_API_SECURITY.md` | 60 (E) | VideoMK/lead, only after the security checklist passes |
| `videomk-<stage>-mkt-batch` (later, only after gate G1, `BATCH_INFERENCE_AND_SLA.md` 8) | not in the module: batch waves live inside VideoMK (engine owner) | - | engine owner |
| `videomk-mkt-app` (later) | CloudFront + S3 for the web app, like `app_site_stack.py` | 25 | marketing session |

Each stack is deployable and deletable alone (`cdk deploy videomk-qa-mkt-core -c stage=qa -c mkt=1 ...`, same context-flag pattern as `app.py`; see `README_HANDOFF.md` for the manual deploy). Check `cdk diff` before every deploy; every stack stays under 300 resources by construction.

## 4. Data stores
**DynamoDB, one table `mkt` (on demand, PITR on, deletion protection on prod), single-table design**, keys `PK`/`SK` plus 3 GSIs. Reason: the access patterns are known and tenant-scoped (a tenant's rows share a partition prefix), joins are never needed, one table keeps the stack small and the IAM policy simple, and it matches the repo's `MediaTable` pattern. Full entity and index list: `DATA_MODEL_AND_STATE.md`. Large objects (assets index exports, packages) in S3 `mkt-assets-<account>` under `w/<workspace>/...`. **No tables are shared with VideoMK.** Secrets (OAuth tokens) only in Secrets Manager under KMS (section 8), never in DynamoDB.

## 5. Event flow and scheduler

Flow for an `all_at_once` campaign (sequence diagrams of the VideoMK side are in `VIDEOMK_SERVICE_API.md`):
1. `POST /mkt/v1/campaigns` -> calendar call -> items `planned`; owner edits; `POST .../launch` after the quote.
2. Launch writes `campaign.state = queued`, freezes the calendar, reserves budget, and starts the orchestrator (Step Functions Standard, execution name = campaign id) which fans out items through an SQS **work queue** with a concurrency governor (`max_in_flight`).
3. Worker per item: `S11` create (idempotency key = `item_id:attempt`), store `video_id`, poll `S13` (or consume `video.*` events), on `COMPLETE` run brand checks (`S19` plan read + deterministic checks), store the asset pointers (`S21`), state `ready`, emit `item.ready`.
4. Approval and publish per the campaign's approval mode; publishing is a separate queue in the `mkt-pub` stack.

**Scheduler: a 5-minute sweeper plus EventBridge Scheduler one-shots only for exact publish times. Justification:**

| | Per-item EventBridge Scheduler schedules | Sweeper over a GSI (chosen for production) |
|---|---|---|
| Create/edit/pause | every edit, pause, reorder and delete must create, update or delete schedules in sync (60 items x tenants), drift is a real bug source | one conditional update on the item; nothing to keep in sync |
| Scale | fine (default quota 1M schedules; USD 1 per million invocations, **L**) | one Query per tick per due bucket (`GSI1PK = DUE#<yyyy-mm-dd-hh>`), cost negligible |
| Accuracy | seconds | up to 5 min, fine for production (lead time is hours) |
| Pause / kill switch | must delete or disable many schedules | flag check in the sweeper |
| Chosen for | **publish-at only** where a platform has no native schedule (LinkedIn, Instagram, WhatsApp sends; TikTok only when the creator confirms the post in our UI): one schedule per publication, created when the item is approved and deleted on cancel | **production starts, retries, late detection, SLA clock, daily plan** |
YouTube uses native `status.publishAt` (exact, owned by YouTube once uploaded private).

## 6. Idempotency, retries, failure and refund semantics

| Concern | Rule |
|---|---|
| Idempotency keys | campaign create: client key; item->video: `item_id:attempt` sent as VideoMK `client_request_id` (exists, 8-64 chars, `video_id = uuid5(user, key)`, double-click safe); publication: `item_id:target_id`; webhooks/events deduped by `event_id`. Every worker write is a conditional put/update. |
| Retries (module) | transient (5xx, network, throttling 429 without `paused`): exponential backoff 3 tries inside the worker; no unbounded retry on paid calls. |
| VideoMK failure kinds | read from `S13`: `status` (`FAILED`, `CANCELLED`, `REJECTED`), `can_retry`, `resumable`, `failed_stage`, `resumes_left`, `reject_reason`, `charged` (all exist today, `list_videos.py`, `recovery.py`); the announced `retry_kind` and `user_message` are **not in the repo at 1b22df4** (`grep` finds none on any branch): the module codes a `FailureView` adapter that maps both. |
| **Terminal vs resume** | `REJECTED` / safety `blocked`: terminal, never retried, no charge, campaign item `blocked`, workspace may be `paused` (429) -> orchestrator stops the campaign and asks the owner. `FAILED` with `resumable`: `POST .../resume` (free, up to 3, only after the plan exists) once automatically. `FAILED` not resumable (planning failed, resumes used): `retry` (start over, **charged like a new video**) only after owner consent or when the campaign's `auto_retry` setting allows one, else item `failed`. `CostCapExceeded`: do not auto-retry (the same input fails the same way); show owner. |
| Refunds | VideoMK refunds a failed/cancelled/rejected video's credits itself (exactly once per attempt); the module never touches balances; it reconciles daily (`S04` usage vs its own ledger). |
| Cancel / stop campaign | stop dispatching; `S15` cancel for items `queued`/`making` (refund by VideoMK); `ready` items stay downloadable. |
| Late (daily) | item `late` when the slot arrives without `ready`; owner policy in the campaign (skip / publish next ready / retry). |
| Poison items | after 2 failed attempts an item stops and needs the owner (no auto loops). |
| Dead letters | work-queue DLQ with alarm; a DLQ message never silently drops an item: a reconciler (hourly) finds items stuck in `making` longer than 2x the internal target window and re-reads VideoMK state. |

## 7. Observability
Structured JSON logs with ids only (workspace, campaign, item, video, request id; **never prompts, narration, captions or tokens**). Metrics (EMF): items by state, time `queued->ready`, VideoMK error kinds, cost per campaign (sum of `S13` cost fields), publish success rate, YouTube quota used, items past the internal timing target. Alarms: DLQ depth, `late` items, daily USD ceiling at 80 %, publish failure rate, token `invalid_grant` spikes, sweeper heartbeat missing. A dashboard per stack; the owner console (`docs/ADMIN_CONSOLE_DESIGN_2026-11-28.md`) gains one read-only "Pulse" page later through `S04`-style rollups (the console reads module numbers by API, not tables).

## 8. Security
| Topic | Design |
|---|---|
| Tenant isolation | JWT carries `workspace_ids`/role claims; every Lambda builds keys from the verified claim (`W#<id>`), never from client ids; request path ids are compared to claims (403). Unit tests: no query can be built without the tenant prefix (same test style as the media library). Item and publication ids are random (not enumerable); cross-tenant lookup returns 404. |
| Module <-> VideoMK | SigV4 from the module's IAM role to the `svc` API; **the module's role may only call `execute-api:Invoke` on the svc stage ARN** (no DynamoDB/S3 access to VideoMK). The svc API authorises the `{account}` in the path against an allow-list of workspace accounts created by the module (`S01` returns an owner tag). Same account, no cross-account in v1. |
| Least privilege | one role per Lambda group; connector Lambdas are the only ones allowed `secretsmanager:GetSecretValue` on `mkt/<stage>/tokens/*` and `kms:Decrypt` on the token key; the web/API Lambdas cannot read tokens. |
| Secrets and tokens | OAuth refresh/access tokens in Secrets Manager, one secret per connector account, encrypted with a dedicated KMS key (rotation on); `client_secret`s of the platform apps in Secrets Manager (TikTok forbids sharing them, `SOCIAL_PUBLISHING_RESEARCH.md` section 6); never logged, never returned by any API, redacted by `record_test_run.py`. Token rotation: refresh on use; TikTok refresh rotates every time; LinkedIn needs a user reconnect about every 60 days (reminder). Revocation: on disconnect, campaign delete, workspace delete: revoke at the platform, delete the secret, delete rows (YouTube: within 7 days by policy). |
| Input safety | brand text and calendar briefs pass VideoMK's `S09` intake (safety) before video creation; asset uploads go through the VideoMK library checks. Module-level abuse limits: campaigns per workspace per day, items per campaign (60), assets per brand kit. |
| Webhooks | outbound webhooks (later, external only: see `EXTERNAL_API_SECURITY.md` section 8) signed `VideoMK-Signature`-style (HMAC-SHA256, 5-min window), HTTPS only, SSRF checks as `engine/netsafe.py`. |
| Admin | kill switches `stop_mkt_create` and `stop_mkt_publish` (SSM parameters read by Lambdas, 60 s cache), step-up auth for flipping them (same pattern as the owner console). |

## 9. Privacy, retention, deletion
| Data | Retention | Deleted when |
|---|---|---|
| Brand kit, campaigns, calendar | until deleted by the owner | owner deletes; workspace delete |
| VideoMK videos and plans made for the workspace | VideoMK rule: finished videos kept until deleted (`S18`) | campaign delete calls `S18` per video (VideoMK deletes MP4s, previews, working files; "no undo") |
| Brand assets (library) | until deleted | `S07` delete; account delete removes the media prefix (`common/deletion.py`) |
| Social tokens | while connected | disconnect/delete: revoke + delete secret; YouTube API data deleted within **7 days** of revocation, re-verified every 30 days if kept (policy) |
| Publication metrics | 30 days refreshed, else dropped | with the publication |
| Audit events | 2 years (E, legal) | workspace delete keeps a minimal tombstone (ids, times) for the audit duty |
| Logs | 30-90 days, ids only | expiry |
GDPR roles: the business customer is **controller** of its brand/campaign content; VideoMK/Agilegency is **processor** for that content and a **controller** for account/billing data (flag for legal, `PUBLISHING_AND_COMPLIANCE.md` section 8). Deletion tested end to end (`WORK_PACKAGES.md` WP-M08).

## 10. Multi-region / data residency
QA runs in **eu-west-1** (account 552357225438); prod runs in **us-west-2** (account 464863885161, `stages.json`). The module lives **in the same account and region as the VideoMK stage it serves** (service API stays in-region; no cross-region calls). Bedrock calls go through `global.` inference profiles (owner rule R003): content may be processed outside the stage region (a geo `eu.` profile would keep it in EU but is ~10 % dearer, **CNV**; decision for legal if EU data-residency is promised). Polly runs in us-east-1 (existing). For EU business customers a prod-EU stage is a later decision (new region deployment of all three stacks, VideoMK included): out of scope (a later decision; D5 fixed the same-account topology).

## 11. Cost model

**Measured VideoMK cost per video** (QA, 29 Nov, 10 completed planner-v3 videos, `cost_usd + c_render`; `c_stt`, `c_vidup` zero):
| Video type | n | USD each |
|---|---|---|
| Real, 32 s, 9:16, 1080p | 1 | 0.066 |
| Whiteboard, 32 s, 9:16, 1080p | 2 | 0.098 / 0.109 |
| Real, 63-64 s, 9:16 or 4:5, 1080p | 2 | 0.174 / 0.121 |
| Real, 2 min, 4:5, 1080p | 1 | 0.265 |
| Cartoon, 2 min, 4:5, 1080p | 1 | 0.363 (render 0.189) |
| Real or whiteboard, 63 s, 4:5, **4K** | 2 | 0.260 / 0.314 |
| Whiteboard, 3 min, 16:9, **4K** | 1 | 1.108 (render 0.710) |
| 3 min plans in general (33 videos, v2 mostly) | 33 | `cost_usd` median 0.226 (excl. render) (`COST_CAP_AND_FALLBACK` table) |
| 12 min 1080p v2 | 7 | `cost_usd` 1.34 median; a 12 min 4K render alone about 1.9 (`engine/costs.py`) |

**Per campaign (30 short 1080p videos, section 3 of `BATCH_INFERENCE_AND_SLA.md`):** videos USD **3.41** (M) + calendar call about 0.07 (E) + module infra (DynamoDB/Lambda/Step Functions/SQS for ~500 state changes) under USD 0.05 (E) = **about USD 3.5**. A mixed bag with 4K and 2-3 minute videos: about USD 8.7.
**Fixed monthly infra of the three module stacks idle:** under USD 15 per stage (DynamoDB on demand, Lambda, a CloudFront site, KMS 1 key 1 USD, Secrets Manager 0.40 per secret, CloudWatch dashboards 3 USD each) (E, **L** prices).

**Bedrock on-demand vs batch (USD per million tokens, input/output):**
| Model | On-demand | Batch | Notes |
|---|---|---|---|
| Sonnet 5.5 (global profile) | 2 / 10 (repo `llm.DEFAULT_PRICES`; cache read 0.05x, 0.025x from 7 Oct per pricing note; geo US profile ~2.20/11, S) | **not supported** (model card) | planner S1/S2 |
| Haiku 5.5 | 0.10 / 0.50 | **not supported** | S0, S4 |
| Sonnet 4.6 | 3 / 15 | 1.5 / 7.5 (50 %, CNV exact) | supported in batch |
| Haiku 4.5 | 1 / 5 | 0.5 / 2.5 | supported in batch |
| Opus 5 | not in the repo table | supported (card) | not used |
Prod today runs Sonnet 4.6 / Haiku 4.5 (tracker R002).

## 12. Build vs reuse

| Capability | Reuse from VideoMK through the API | Build new in the module |
|---|---|---|
| Video planning, narration, music, render | **all** (`S11`/`S12`, planner v3) | - |
| Safety / intake | `S09` brief; safety strikes inside VideoMK | brand-rule checker (forbidden terms, disclaimers) as code |
| Own media library, search, collections | `S07`, `S08` (media library, raw videos) | brand asset index and "allowed in campaign" flags |
| Languages, voices, looks, aspects, platforms | `S06` capabilities (server-driven) | brand defaults mapping (needs `voices` in capabilities and `options.voice`: EXTENDS) |
| Editing | `S19`, `S20` editor ops (v2 engine) | approval UI and diff presentation |
| Credits ledger, plans, refunds, cost caps | VideoMK wallet per workspace account; `S03` grant | subscription, invoices, quotas, caps per campaign |
| Share links | existing share stack (optional) | publishing connectors |
| Admin console | read by API | module admin and kill switches |
| Calendar generation | Bedrock via the same role/model policy (`common/model_roles.py` idea; own ids) | calendar planner, validators, series logic |
| Scheduling, orchestration | - | sweeper, orchestrator, governor |
| Publishing, tokens, consent, platform packaging | share-sheet ideas only | connectors (`PUBLISHING_AND_COMPLIANCE.md`) |
| Analytics | - | metrics pull (S4) |
| Notifications | none useful (push is plan-event only) | email (SES) first |

## 13. Module API outline (`/mkt/v1`, JWT, JSON, cursor pagination, `Idempotency-Key` on POST)
| Resource | Methods |
|---|---|
| `/workspaces`, `/workspaces/{w}/members` | GET, POST, PATCH, DELETE |
| `/workspaces/{w}/brand-kits[/{b}]` | CRUD; `POST .../assets` registers library ids |
| `/workspaces/{w}/campaigns[/{c}]` | CRUD; `POST .../calendar:generate`, `POST .../quote`, `POST .../launch`, `POST .../pause|resume|stop` |
| `/campaigns/{c}/items[/{i}]` | GET, PATCH (title, brief, date, look), `POST .../regenerate`, `POST .../approve|reject|skip`, `GET .../download` |
| `/connectors`, `/connectors/{id}` | `POST /connectors/{platform}:start` (OAuth), callback, `DELETE` (revoke) |
| `/campaigns/{c}/publications[/{p}]` | GET, `POST .../publish-now`, `DELETE` (cancel) |
| `/workspaces/{w}/usage`, `/workspaces/{w}/events` | GET |
| `/health` | GET |
Errors `{error: {code, message, request_id}}`, same codes style as `docs/LONG_VIDEO_SUMMARIZATION_DESIGN.md` section 8.
