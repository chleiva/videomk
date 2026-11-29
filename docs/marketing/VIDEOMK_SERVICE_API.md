# VideoMK service API: the contract between the marketing module and VideoMK (R200, 29 Nov 2026)

**Internal only first** (same AWS account, IAM-authenticated; owner decision D2, 29 Nov 2026). The **external gateway is a skeleton, not enabled**: the contract below is written so that an external customer API can sit in front later with no change of meaning, and section 2A keeps that skeleton (exposure table, stack name, flag, versioning) current. Going external requires the security design and checklist in `EXTERNAL_API_SECURITY.md` to pass. Base path `/svc/v1`. Pack index: `README_HANDOFF.md`; architecture: `ARCHITECTURE.md`.
Every endpoint is tagged **EXISTS** (a route or function that works today, with file), **EXTENDS** (exists; fields or behaviour to add), or **NEW** (to build; stack named). Today's consumer routes use **Cognito only** and path `/users/{user_id}/...` where `{user_id}` must equal the caller's token `sub` (403 otherwise): that is why a service gateway is needed. Source of truth for today's behaviour: `docs/CREATE_API.md`, `backend/lambdas/sf_launcher.py`, `get_video.py`, `list_videos.py`, `video_retry.py`, `backend/backend_stack.py` (routes at lines 601-915), `media_library.py`.

## 1. Where it lives and who builds it
* **Stack `videomk-<stage>-svc`** (NEW, HTTP API v2 + about 10 thin Lambdas + a subscriptions table + EventBridge bus `videomk-<stage>-events`), pattern of `vidup_stack.py`/`share_stack.py`: reads the main stack's table/bucket/function names from the deployed launcher (or `-c` values), **no cross-stack references**, deletable on its own. Estimated 130 resources (E). **The main stack gains 0 resources**: its handlers get code (and inline-policy statements on existing roles) only. Owner: VideoMK/lead (an engine-side deliverable, WP-SVC in `WORK_PACKAGES.md`); the marketing session consumes it and builds against fakes first.
* The thin Lambdas **reuse the existing code paths** (launcher validation and charge, wallet, library, editor, get/list) by importing the same `common/` modules, with `user_id = <workspace account id>` instead of a Cognito `sub`. They do not duplicate business rules.
* **Workspace account** (decision D5: one per **workspace**, and a workspace is by default one per customer company with brand kits as records inside it; a separate workspace per brand only on request): a VideoMK account row (entitlements, wallet, media, safety record, videos) keyed by a synthetic id `wa_<ulid>` with no Cognito user. It carries plan `business` (commercial use, no forced watermark, own logo allowed, Max-class limits: 12 min, 4K, 300 GB; see section 8). Engineering risk (**R-SVC-1**): audit every consumer of `user_id` for a Cognito assumption (account deletion, share revoke, Apple revoke, device proof, i18n lookups); `docs/ACCOUNT_DELETION.md`, `common/deletion.py`, `common/identity.py`.

## 2. Authentication and tenant context

| Option | Verdict |
|---|---|
| **HTTP API with IAM authorisation (SigV4)** | **Chosen.** No secrets to rotate, caller identity = the module's IAM role, resource policy limits `execute-api:Invoke` to that role. CloudTrail shows every call. |
| Lambda function URL with IAM auth | works, no throttling/usage plans, awkward routing; not chosen |
| Private API / VPC endpoint | needs VPCs the stacks do not have; later if a VPC is introduced |
| Cognito client-credentials | needs a second user pool and scopes; useful only for the external API |
| Share the consumer API with a service user | rejected: path `{user_id}` must equal the token sub, one human-style account for all tenants would break isolation, caps and strikes |

* **Tenant context**: the path carries `{account}` (the workspace account id). The svc authoriser checks the caller role's **owner tag** equals the tag stored on that account at creation (`S01` stores `owner_principal` = the role ARN). A role can only act on accounts it created. Header `X-Vmk-Actor: <opaque ref>` (module user id hash) is stored in the audit trail of mutating calls; `X-Request-Id` is echoed; `Idempotency-Key` on every POST; `X-Locale: en|es` for messages.
* **Later external (skeleton, NOT enabled, decision D2)**: see section 2A. Authentication is **not** the earlier "API key only" idea: the recommended design is OAuth2 client-credentials (Cognito resource server) plus an API-key usage plan, WAF and IP allow-lists (`EXTERNAL_API_SECURITY.md` section 5).

## 2A. External gateway: skeleton, NOT enabled (decision D2)

Status: **skeleton only**. Nothing below is built or deployed; it exists so the contract stays external-ready and nothing is lost. Enabling it requires the pre-launch checklist and go/no-go in `EXTERNAL_API_SECURITY.md` (sections 11 and 13): the recommendation is to **stay internal until it passes**.

| Item | Skeleton definition |
|---|---|
| Stack and flag | `videomk-<stage>-extapi`, deployed only with `-c extapi=1` (absent = nothing exists); no business data inside; deletable alone |
| Host and base path | `https://api.<domain>/v1` on a custom domain behind AWS WAF; the default `execute-api` endpoint is disabled; API Gateway **REST API** (WAF cannot attach to the HTTP API used by the internal gateway) |
| Authentication | OAuth2 client-credentials (Cognito resource server, scopes below) + API key (usage plan) + per-customer IP allow-list; the tenant (`{account}`) is derived from the credential server-side, so the external path **drops `{account}`** (`POST /v1/videos`) |
| Scopes | `videomk/read`, `videomk/quote`, `videomk/write`, `videomk/library`, `videomk/webhooks`, `videomk/edit` |
| Customers | invite-only private beta, admin-created, no self-signup; test keys `vmk_test_` return canned output at zero cost |
| Contract | the **same OpenAPI document** (`info.version 1.0.0`), each path tagged `x-vmk-exposure: internal` or `external`; the external server entry is marked `x-vmk-enabled: false` (section 10); the external subset forbids unknown properties in requests |
| Spend and rate | per-key daily credit and USD caps, usage plan rate/burst/quota, prepaid credits only (`EXTERNAL_API_SECURITY.md` 4) |

**Which endpoint ids are exposed externally** (all others stay internal, IAM only):

| Exposure | Ids | External path (account implicit) |
|---|---|---|
| external, scope `videomk/read` | S06, S13, S14, S21, S25, S26 | `GET /v1/capabilities`, `/v1/videos/{id}`, `/v1/videos`, `/v1/videos/{id}/assets`, `/v1/health`, `/v1/limits` |
| external, `videomk/quote` | S10 | `POST /v1/videos/quote` |
| external, `videomk/write` | S11, S12, S15, S16, S17, S18 | `POST /v1/videos`, `POST /v1/videos:batch`, `.../cancel`, `.../retry`, `.../resume`, `DELETE /v1/videos/{id}` |
| external, `videomk/library` | S07, S08 | `/v1/library/...` (pre-signed POST, 5 min) |
| external, `videomk/webhooks` | S23, S24 | `/v1/subscriptions` (HTTPS only, allowlisted hosts, signed) |
| external, `videomk/edit` (off by default) | S19, S20 | `/v1/videos/{id}/plan`, `/v1/videos/{id}/edits` |
| **never external** | S01, S02, S03, S04, S05, S09 (internal intake), S22, S27 | account creation, wallet and grants, usage rollups, deletion, state changes are admin/module only (S09 is run inside S11 externally, not exposed) |
External differences: signed download URLs expire in 15 minutes (internal 1 h); `X-Vmk-Actor` is not accepted from outside; error bodies carry `request_id` and no internals; `Idempotency-Key` is mandatory on every POST.

## 3. Conventions
| Topic | Rule |
|---|---|
| Format | JSON UTF-8; timestamps ISO 8601 UTC; money as USD numbers with 4 decimals; ids opaque strings |
| Errors | VideoMK's existing shape is kept verbatim so one adapter serves both clients: `{"message": "...", "code": "insufficient_credits", ...extra}` with HTTP status as today; the svc adds `request_id`. Codes today: `insufficient_credits` 402 (`balance`, `needed`), `plan_length|plan_resolution|plan_photos|plan_watermark|watermark_premium|free_not_available` 403, `free_budget_spent|free_monthly_cap` 429, safety `{status:"blocked"}` 400, `paused` 429 (`retry_after`), `attachments_unavailable|retry_limit|rejected|not_failed|no_request|deck_used|not_cancellable|try_again|not_deletable|busy` 409, `not_found` 404, `video_preparing|video_not_prepared` 409, `too_many_video_clips` 400. New: `batch_unavailable` 409, `account_state` 409, `idempotency_conflict` 409, `quota_exceeded` 429, `bad_request` 400. |
| Idempotency | `Idempotency-Key` (24 h) -> for videos mapped to the existing `client_request_id` (8-64 chars; `video_id = uuid5(user, key)`): same key + same body returns the original (HTTP 202 `workflow already started`); different body -> 409 `idempotency_conflict` (NEW check) |
| Pagination | `limit` (default 50, max 200) + `cursor` (opaque); lists include `next_cursor` |
| Rate limits | per caller role 50 req/s burst 100 (HTTP API throttle); per account: 60 video creates/min, 600/day, 10 videos making at once (20 in the internal priority mode) (all knobs, `S26` shows them); headers `X-RateLimit-Remaining`, `Retry-After` |
| Versioning | **one contract version for both fronts**: OpenAPI `info.version` `1.0.0`, path `/svc/v1` (internal) and `/v1` (external subset, section 2A); additive changes only inside v1 (new optional fields, new endpoints); breaking changes -> `/svc/v2`; deprecations announced with `Deprecation` and `Sunset` headers and a 6-month overlap (12 months when external) |
| Never | return secrets, other accounts' ids, prompts of other accounts; log bodies |

## 4. Endpoint inventory (canonical ids, used everywhere in the pack)

`{a}` = workspace account id. "Today" gives the consumer route this wraps.

| Id | Method and path | Purpose | Tag | Today (file / route) or what to add; stack |
|---|---|---|---|---|
| S01 | `POST /svc/v1/accounts` | create a workspace account, **one per module workspace** (D5: a workspace is one per customer company by default; `external_ref` = the module workspace id; fields `name`, `external_ref`, `region`, `languages`, `plan: "business"`) -> `{account, owner_principal}` | **NEW** | svc stack; writes entitlements row (plan `business`), wallet row, flags none |
| S02 | `GET /svc/v1/accounts/{a}` | plan, limits, wallet summary (`balance`, buckets), state | **EXTENDS** | wraps `GET /users/{u}/wallet` + `/plan` (`wallet_api.py`, `plans_api.py`); add `state` |
| S27 | `PATCH /svc/v1/accounts/{a}` | `state: active|paused` (module kill switch / non-payment), limits override | **NEW** | svc |
| S03 | `POST /svc/v1/accounts/{a}/credits` and `GET .../credits` | `grant` credits (`{credits, expires_in_days?, ref}`, idempotent by `ref`) and read the ledger | **NEW route over EXISTING functions** | `common/wallet.give_credits`, `grant_paid` (`wallet.py`); svc |
| S04 | `GET /svc/v1/accounts/{a}/usage?from&to&campaign_ref` | videos, credits, `cost_usd` totals per day/campaign (for reconciliation and billing) | **NEW** | svc; reads `cost_usd, c_render, c_stt, c_vidup` from the videos table by account index (needs a GSI on user+created: the table has `user_id` listing used by `list_videos.py`; check the index there) |
| S05 | `DELETE /svc/v1/accounts/{a}` | delete the account and all its data (videos, library, wallet row, entitlements) | **EXTENDS** | `account_deletion.py`/`common/deletion.py` (`docs/ACCOUNT_DELETION.md`), adapt for no-Cognito accounts (R-SVC-1) |
| S06 | `GET /svc/v1/accounts/{a}/capabilities` | aspects, resolutions + `credits_multiplier`, platforms, languages, lengths, looks, cast, watermark, plan limits | **EXISTS**; **EXTENDS** with `voices` | `capabilities_api.py` (`GET /users/{u}/capabilities`); add `voices: {language: [{name, gender, locale, lively}]}` from `engine/voices.py` and `batch: {available}` |
| S07 | `POST /svc/v1/accounts/{a}/library/items` (+ `GET`, `POST .../items/{id}` complete, `POST .../items/delete`, `GET ...?ids=` bulk poll) | brand asset upload: presigned slot (photo, raw video, bulk up to 50), complete, list, delete | **EXISTS** | `media_library.py` routes `/users/{u}/library/...`; wrapper passes account; limits per plan |
| S08 | `POST /svc/v1/accounts/{a}/library/search` | find assets by description | **EXISTS** | `library_api` search |
| S09 | `POST /svc/v1/accounts/{a}/videos/brief` | request check (safety + at most one clarifying question); nothing charged | **EXISTS** | `video_brief.py`, `POST /users/{u}/videos/brief` |
| S10 | `POST /svc/v1/accounts/{a}/videos/quote` | dry run of S11: validates options, returns credits, plan/limit checks, USD estimate band and ETA; **no charge, no workflow, no model call** | **NEW** | `sf_launcher.validate_*` + `wallet.credits_for_minutes` + `plans` gate with a `dry_run` flag; svc |
| S11 | `POST /svc/v1/accounts/{a}/videos` | create one video | **EXISTS**; **EXTENDS** | `sf_launcher.py`, `POST /users/{u}/videos/generate` (202 `{message, video_id, look?, note?}`); add `campaign_ref`, `mode`, `max_cost_usd`, `options.voice`, `Idempotency-Key` header alias of `client_request_id` |
| S12 | `POST /svc/v1/accounts/{a}/videos:batch` | create up to 50 videos in one call, **per-item results, never all-or-nothing** | **NEW** | svc loops the S11 code path with a shared `batch_key`; stops dispatching after the first 402/429-paused and reports the rest as `skipped` |
| S13 | `GET /svc/v1/accounts/{a}/videos/{id}` | status, URLs, look, cost, failure view | **EXISTS**; **EXTENDS** | `get_video.py` (200 COMPLETE with signed `url`; today **409** while not ready with `{status, making}`: svc returns 200 `{status:"making", making}` for polling); add `cost{}`, `credits{}`, `failure{}`, `campaign_ref`, `mode`, `timings{}` |
| S14 | `GET /svc/v1/accounts/{a}/videos?campaign_ref=&status=&ids=&limit&cursor` | bulk status of a campaign (one call per poll tick) | **EXISTS**; **EXTENDS** | `list_videos.py` (per user, newest first); add filters and cursor, cost fields |
| S15 | `POST /svc/v1/accounts/{a}/videos/{id}/cancel` | stop a video being made, credits of this attempt back (idempotent) | **EXISTS** | `video_retry.cancel_handler`, route `.../cancel` |
| S16 | `POST /svc/v1/accounts/{a}/videos/{id}/retry` | start over (charged like a new video), max 3 | **EXISTS** | `video_retry.py`, route `.../retry` |
| S17 | `POST /svc/v1/accounts/{a}/videos/{id}/resume` | continue a failed video from where it stopped, free, max 3 | **EXISTS** | `video_retry.resume_handler`, route `.../resume` (`docs/VIDEO_RECOVERY_2026-11-29.md`) |
| S18 | `DELETE /svc/v1/accounts/{a}/videos/{id}` | delete a video and its files (no undo) | **EXISTS** | `video_retry.py`, `DELETE .../videos/{id}` |
| S19 | `GET /svc/v1/accounts/{a}/videos/{id}/plan` | the stored plan (beats, narration, scene types, `rev`) for checks and editing | **EXISTS** | `v2.editor_get_fn`, `GET .../videos/{id}/plan` (engine v2/v3 videos only; list item `editable: true`) |
| S20 | `POST /svc/v1/accounts/{a}/videos/{id}/edits` | `{base_rev, mode: "preview"|"final", ops[<=40]}` all-or-nothing | **EXISTS**; **EXTENDS** | `v2.editor_apply_fn`, `POST .../edits` (13 ops in `engine/edits.py`); add `dry_run` + cost class later (R195 WP5) |
| S21 | `GET /svc/v1/accounts/{a}/videos/{id}/assets` | signed URLs (1 h): `video`, `cover`, `preview_gif`, `captions` (`srt`, `vtt`), `description` (YouTube-ready with chapters and credits), `credit_lines` | **NEW** | svc; combines `get_video` url, `list_videos` cover/gif, `youtube_description`; SRT/VTT need R195 WP3 (else omitted) |
| S22 | `POST/GET/DELETE /svc/v1/accounts/{a}/videos/{id}/share` | public share page link (optional) | **EXISTS** | `videomk-<stage>-share` stack (`share_api.py`, Cognito today); wrapper later |
| S23 | `POST /svc/v1/subscriptions` | subscribe to events: `{kind:"eventbridge"|"https", target, events[], account?}` -> `{id, secret?}` | **NEW** | svc; internal default = rule on bus `videomk-<stage>-events`, external = signed HTTPS (section 7) |
| S24 | `GET|DELETE /svc/v1/subscriptions/{id}` | read / remove | **NEW** | svc |
| S25 | `GET /svc/v1/health` | `{ok, version, stage, switches{stop_all, stop_batch}}` | **NEW** | svc |
| S26 | `GET /svc/v1/limits` | caller limits, per-account limits, `max_batch` | **NEW** | svc |

Counts: section 11 (EXISTS 9, EXTENDS 7, NEW 11).

## 5. Key request and response shapes

### S01 create account
```json
POST /svc/v1/accounts
{"name": "Chiringuito Sol", "external_ref": "w_01HX...", "region": "ES", "languages": ["es","en"], "plan": "business"}
-> 201 {"account": "wa_01HY...", "plan": "business", "state": "active", "owner_principal": "arn:aws:iam::552357225438:role/mkt-core-..."}
```

### S10 quote (same body as S11)
```json
POST /svc/v1/accounts/wa_01HY.../videos/quote
{"prompt": "Five things to do at the beach this morning", "target_minutes": 0.5, "platform": "shorts", "aspect": "9:16", "resolution": "1080p",
 "look": "real", "language": "es", "own_media_only": true, "library_media": [{"id": "a1b2..."}], "mode": "standard"}
-> 200 {"ok": true, "credits": 1, "credits_multiplier": 1, "balance": 42,
        "usd_est": {"low": 0.07, "mid": 0.11, "high": 0.18, "basis": "QA measured, 15-60 s 1080p; E"},
        "eta_s": {"p50": 330, "p90": 600, "tier": "standard"},
        "limits": {"max_seconds": 720, "max_resolution": "2160p", "photos_per_video": 60},
        "batch": {"available": false}, "warnings": []}
-> 402 {"message": "This video needs 6 credits and you have 5.", "code": "insufficient_credits", "balance": 5, "needed": 6}
```

### S11 create (existing body + the extensions)
Fields as `docs/CREATE_API.md`: `prompt` (string, 3 to MAX chars), `target_minutes` (0.25-12), `platform`, `aspect`, `resolution`, `captions`, `own_media_only`, `language`, `brief{audience,tone,focus,notes}` (<= 2 KB), `look`, `cast`, `extras`, `theme`, `style`, `presenter`, `watermark`, `media`, `library_media[{id,start,sound}]`, `video_assets`, `max_images_per_minute`. **New (EXTENDS):**
| Field | Meaning |
|---|---|
| `campaign_ref` | opaque string <= 64, stored on the video row, returned by S13/S14, used for `usage` and filters |
| `mode` | `standard` (default) \| `express` (an **internal queue-priority flag**, 20 in flight; not a product tier, not sold, decision D1) \| `batch` (only when `capabilities.batch.available`, else 409 `batch_unavailable` with `fallback: "standard"`) |
| `max_cost_usd` | optional per-video ceiling, **lower** than the length-aware cap (`min(6.00, max(1.50, 0.20 x minutes))`), never higher |
| `options.voice` | `{ "narrator": "<Polly voice name from capabilities.voices>" }` validated by `voices.canonical(name, language)`; honoured by the director as an explicit voice wish. **Until shipped:** put `Narrator: <name>` in `brief.notes` (<= 200 chars, existing key) |
Response `202 {"message": "workflow started", "video_id": "...", "look": {...}, "note": "..."?}`; repeat with the same key `202 {"message": "workflow already started", "video_id"}`.
Do-not-bias rule for callers: send **short** prompts and the short brief keys; never send rule lists.

### S12 batch
```json
POST /svc/v1/accounts/wa_.../videos:batch   (Idempotency-Key: <batch id>)
{"campaign_ref": "c_01HZ...", "items": [{"idempotency_key": "it_01..:1", "prompt": "...", "target_minutes": 0.5, "...": "same as S11"}, ... up to 50]}
-> 200 {"results": [{"index": 0, "status": 202, "video_id": "..."},
                    {"index": 1, "status": 402, "code": "insufficient_credits", "balance": 0, "needed": 1},
                    {"index": 2, "status": "skipped", "reason": "after_402"}], "accepted": 1, "rejected": 1, "skipped": 48}
```

### S13 status (additions marked +)
```json
{"video_id": "...", "status": "COMPLETE", "title": "...", "description": "...(YouTube-ready)", "url": "<signed 1h>",
 "aspect": "9:16", "resolution": "1080p", "duration_s": 32.4, "look": {...}, "planner": "v3", "own_media_only": true,
 "campaign_ref": "c_01HZ...",                                                     "+": "",
 "mode": "standard",
 "cost": {"cost_usd": 0.0833, "c_script": 0.0716, "c_speech": 0.0116, "c_render": 0.0149, "c_stt": 0, "c_vidup": 0, "total_usd": 0.0982},
 "credits": {"charged": 1, "refunded": 0},
 "timings": {"created_at": "...", "completed_at": "..."}}
failed: {"status": "FAILED", "can_retry": true, "resumable": true, "failed_stage": "producing", "resumes_left": 3, "charged": false,
         "failure": {"kind": "technical_resumable", "retry_kind": "resume", "user_message": "...", "code": "..."}}
while making: {"status": "ASSETS_CREATION", "phase": "preparing"?, "making": {"scene_total": 9, "scene_done": 4, "live_line": "..."}}
```
`failure.retry_kind` (`retry` | `resume` | `none`) and `user_message` are **announced but not in the repo at 1b22df4**: until then the svc derives `kind` from the existing fields (table in `DATA_MODEL_AND_STATE.md` 3.3).

### S21 assets
```json
{"video": {"url": "...", "expires_in": 3600, "resolution": "1080p", "content_type": "video/mp4"}, "cover_url": "...", "preview_gif_url": "...",
 "captions": {"srt_url": "...", "vtt_url": "..."}, "description": "text with chapters, image credits, sources", "credit_lines": ["Photo: ... (Pexels)"]}
```

## 6. Credits and billing contract
* VideoMK charges **at S11/S12 acceptance** from the workspace account's wallet (same `wallet.charge`, buckets, refunds as today: 1 credit per started minute, 4K x2, refund once per failed/cancelled/rejected attempt). `resume` is free; `retry` is charged.
* **No separate reserve/charge/refund endpoints, on purpose:** the reservation IS the charge at acceptance (conditional per bucket, no overspend under concurrency), the refund is automatic and exactly-once inside VideoMK, so a second client-driven refund path could only double-refund. If a campaign-level hold is ever wanted, add an `op: "reserve"` to `S03` backed by a hold bucket (not designed). A per-request `callback` URL is also omitted on purpose: results arrive through subscriptions (`S23`), which keeps SSRF checks and signing in one place.
* The module **grants** credits (`S03`) when a customer pays on the web through Stripe (`PAYMENTS_STRIPE.md`; subscription renewal or pack) with `ref = invoice id`; it never debits. Grants for a business plan do not expire monthly unless the module sets `expires_in_days`.
* Unlimited tester accounts exist **only on QA** (`ALLOW_UNLIMITED_ACCOUNTS`, never prod): the QA smoke uses one (`wallet.set_unlimited` by an admin with credentials; no API sets it).
* Free-plan gates (`free_grants`, device proof, `free_daily_budget`) do not apply to plan `business`.

## 7. Events (webhooks)
| Event | When | `data` |
|---|---|---|
| `video.started` | accepted | `{video_id, campaign_ref}` |
| `video.progress` | at most 1 per minute | `{scene_done, scene_total}` |
| `video.completed` | status COMPLETE | `{video_id, duration_s, cost{...}, credits{...}}` |
| `video.failed` | FAILED | `{video_id, failure{kind, retry_kind, can_retry, resumable, failed_stage}, refunded}` |
| `video.rejected` | safety | `{video_id, reject_reason}` (neutral wording) |
| `video.cancelled` | cancel | `{video_id, refunded}` |
| `account.paused` | safety pause/hold or `S27` | `{state, retry_after?}` |
| `credits.low` | balance under threshold (module sets) | `{balance}` |
| `cost.alert` | a video passed 80 % of its cap, or the account passed its daily USD ceiling | `{video_id?, usd, cap}` |
Envelope `{"id": "ev_...", "type": "video.completed", "time": "...", "account": "wa_...", "data": {...}}`; delivery at least once; consumers dedupe by `id`. **Internal**: EventBridge bus `videomk-<stage>-events` (`source: "videomk.svc"`, `detail-type` = type); the module creates a rule filtered by its account ids. **External**: HTTPS POST with `VideoMK-Signature: t=<unix>,v1=<HMAC-SHA256(secret, t + "." + body)>`, 5-minute window, 8 retries over 24 h through SQS, SSRF checks (`engine/netsafe.py`). **Emission points (EXTENDS, code only, 0 resources):** the finalize handler, `mark_failed`/`mark_rejected`/cancel handlers and `costs.add_cost`; each calls `events:PutEvents` (inline policy statement on the existing role). **Until built, the module polls S14** every 20-30 s per campaign (one call for up to 200 videos).

## 8. Plan `business` (EXTENDS `common/plans.PLANS`, admin-created)
Commercial use, no forced watermark (own logo allowed), 12-minute videos, 4K allowed (module defaults to 1080p), 300 GB media, 60 photos per video, `priority_queue` for the internal priority mode, no free grants, `video_clips_per_day` and library caps per account raised by knob. One plan record, written by `S01`. Plans today: Free/Pro/Max (`docs/PLANS.md` section 1); "Use: commercial" is a property of Pro and Max, so `business` copies Max and adds the account-level `workspace` flag.

## 9. How the brand kit and a plan item map onto S11

| Module field | S11 field | Note |
|---|---|---|
| item `brief` (one line) | `prompt` | short; the VideoMK planner writes the video |
| brand `tone` / `audience` / item angle | `brief.tone`, `brief.audience`, `brief.focus` | short strings, the existing intake keys |
| brand `voice_by_language[lang]` | `options.voice.narrator` (EXTENDS) or `brief.notes` | |
| item/brand `look`, `cast`, `extras` | `look`, `cast`, `extras` | quality rule: whiteboard and cartoon are never degraded; `look` is enforced by the engine |
| platform + aspect + max seconds | `platform`, `aspect`, `target_minutes`, `resolution` (default `1080p`) | never 4K for social |
| brand colours | `theme` only if `looks.HONOURS` allows | |
| assets | `library_media`, `own_media_only` | ids from `S07` |
| language | `language` | one of `capabilities.languages` |
| logo | `watermark{mode:"custom"}` | business plan |
| item id + attempt | `Idempotency-Key` / `client_request_id` | |
| campaign id | `campaign_ref` | |

## 10. OpenAPI skeleton (YAML excerpt; full file is WP-SVC deliverable, validated in CI with an OpenAPI linter and used for contract tests and for the module's fake server)
```yaml
openapi: 3.0.3
info: {title: VideoMK service API, version: 1.0.0, x-vmk-contract: "one version for the internal and the external front; additive changes only inside 1.x"}
servers:
  - {url: "https://{api_id}.execute-api.{region}.amazonaws.com/svc/v1", description: "internal, IAM SigV4", x-vmk-enabled: true}
  - {url: "https://api.{domain}/v1", description: "external subset, skeleton: NOT enabled (EXTERNAL_API_SECURITY.md)", x-vmk-enabled: false}
security: [{sigv4: []}]
components:
  securitySchemes:
    sigv4: {type: apiKey, in: header, name: Authorization, x-amazon-apigateway-authtype: awsSigv4}
  parameters:
    Account: {name: account, in: path, required: true, schema: {type: string, pattern: "^wa_[0-9A-Za-z]{26}$"}}
    IdemKey: {name: Idempotency-Key, in: header, schema: {type: string, minLength: 8, maxLength: 64}}
  schemas:
    CreateVideo:
      type: object
      required: [prompt]
      properties:
        prompt: {type: string, minLength: 3}
        target_minutes: {type: number, minimum: 0.25, maximum: 12}
        platform: {type: string, enum: [youtube, shorts, tiktok, reels, instagram_feed, linkedin, x, other]}
        aspect: {type: string, enum: ["16:9", "9:16", "1:1", "4:5"]}
        resolution: {type: string, enum: [720p, 1080p, 2160p]}
        look: {type: string, enum: [auto, real, whiteboard, cartoon]}
        language: {type: string}
        own_media_only: {type: boolean}
        library_media: {type: array, items: {type: object, required: [id], properties: {id: {type: string}, start: {type: number}, sound: {type: boolean}}}}
        brief: {type: object, additionalProperties: {type: string}}
        campaign_ref: {type: string, maxLength: 64, x-vmk-status: EXTENDS}
        mode: {type: string, enum: [standard, express, batch], default: standard, x-vmk-status: EXTENDS}
        max_cost_usd: {type: number, x-vmk-status: EXTENDS}
        options: {type: object, properties: {voice: {type: object, properties: {narrator: {type: string}}}}, x-vmk-status: EXTENDS}
    Video:
      type: object
      properties:
        video_id: {type: string}
        status: {type: string, enum: [STARTED_PROCESSING, PLOT_CREATION, ASSETS_CREATION, COMPLETE, FAILED, CANCELLED, REJECTED]}
        url: {type: string}
        cost: {$ref: "#/components/schemas/Cost"}
        failure: {$ref: "#/components/schemas/Failure"}
    Cost:
      type: object
      properties: {cost_usd: {type: number}, c_script: {type: number}, c_speech: {type: number}, c_render: {type: number}, c_stt: {type: number}, c_vidup: {type: number}, total_usd: {type: number}}
    Failure:
      type: object
      properties: {kind: {type: string}, retry_kind: {type: string, enum: [retry, resume, none]}, user_message: {type: string}, can_retry: {type: boolean}, resumable: {type: boolean}, failed_stage: {type: string}}
    Error:
      type: object
      required: [message]
      properties: {message: {type: string}, code: {type: string}, request_id: {type: string}}
paths:
  /accounts/{account}/videos:
    x-vmk-exposure: external                  # external path: /v1/videos (account derived from the credential), scope videomk/write (POST), videomk/read (GET)
    parameters: [{$ref: "#/components/parameters/Account"}]
    post:
      x-vmk-status: EXISTS+EXTENDS            # sf_launcher.py, POST /users/{u}/videos/generate
      parameters: [{$ref: "#/components/parameters/IdemKey"}]
      requestBody: {required: true, content: {application/json: {schema: {$ref: "#/components/schemas/CreateVideo"}}}}
      responses: {"202": {description: accepted}, "400": {description: bad request or safety block}, "402": {description: insufficient_credits}, "403": {description: plan limit}, "429": {description: paused or rate limit}}
    get: {x-vmk-status: EXISTS+EXTENDS, summary: list/bulk status (filters campaign_ref, status, ids)}
  /accounts/{account}/videos/quote:
    post: {x-vmk-status: NEW, x-vmk-exposure: external, summary: dry run}
  /accounts/{account}/videos:batch:
    post: {x-vmk-status: NEW, x-vmk-exposure: external, summary: up to 50 items (20 externally), per-item results}
  /accounts/{account}/videos/{video_id}:
    get: {x-vmk-status: EXISTS+EXTENDS, x-vmk-exposure: external}
    delete: {x-vmk-status: EXISTS, x-vmk-exposure: external}
  /accounts/{account}/videos/{video_id}/cancel: {post: {x-vmk-status: EXISTS, x-vmk-exposure: external}}
  /accounts/{account}/videos/{video_id}/retry:  {post: {x-vmk-status: EXISTS, x-vmk-exposure: external}}
  /accounts/{account}/videos/{video_id}/resume: {post: {x-vmk-status: EXISTS, x-vmk-exposure: external}}
  /accounts/{account}/videos/{video_id}/edits:  {post: {x-vmk-status: EXISTS+EXTENDS, x-vmk-exposure: external}}  # scope videomk/edit, off by default
```
Paths without `x-vmk-exposure: external` are internal only. Validation in CI: the external subset of this file (paths tagged `external`, `additionalProperties: false` on request bodies) generates the REST API request models of the skeleton stack, and a drift test fails when the deployed stage and this file disagree (`EXTERNAL_API_SECURITY.md` 11, API9).

## 11. Counts (one tag per id; "EXISTS; EXTENDS" counts as EXTENDS)
| Tag | Ids | Count |
|---|---|---|
| **EXISTS** (business logic and route exist today unchanged, behind Cognito) | S07, S08, S09, S15, S16, S17, S18, S19, S22 | **9** |
| **EXTENDS** (exists, fields or behaviour to add) | S02, S05, S06, S11, S13, S14, S20 | **7** |
| **NEW** | S01, S03, S04, S10, S12, S21, S23, S24, S25, S26, S27 | **11** |
| Total | S01-S27 | **27** |
Honest reading: **all 27 routes are new on the svc gateway** (today nothing accepts IAM auth or a workspace account); the tags say how much **business logic** is new. 9 routes are pure wrappers of existing handlers, 7 need small additive changes inside existing handlers (no new resources in the main stack), 11 need new code (S10 and S12 reuse the launcher's validation; S03 reuses `wallet.py` functions).

## 12. Sequence diagrams

### 12.1 Create + poll (one video)
```mermaid
sequenceDiagram
  participant M as Module (orchestrator)
  participant G as svc gateway (S10/S11/S13)
  participant L as VideoMK launcher
  participant W as Step Functions (planner v3, render)
  M->>G: POST /videos/quote (S10)
  G-->>M: credits, usd_est, eta
  M->>G: POST /videos (S11) Idempotency-Key it:1
  G->>L: validate, safety, charge wallet, write item
  L->>W: start execution (id = video_id)
  G-->>M: 202 {video_id}
  loop every 20-30 s (or video.* events)
    M->>G: GET /videos?campaign_ref=c (S14)
    G-->>M: statuses + making.scene_done
  end
  W-->>G: COMPLETE (finalize emits video.completed)
  M->>G: GET /videos/{id} (S13) + /assets (S21)
  G-->>M: url, cost, description
```

### 12.2 Batch campaign (30 items, governor of 5 in flight)
```mermaid
sequenceDiagram
  participant O as Orchestrator + sweeper
  participant G as svc gateway
  participant V as VideoMK
  O->>G: POST /videos:batch (S12) first 5 items
  G->>V: 5 x launcher path (charge each)
  G-->>O: results[] (202 x5)
  loop until all 30 final
    O->>G: GET /videos?campaign_ref (S14)
    G-->>O: 3 COMPLETE, 2 making
    O->>G: POST /videos:batch next items (up to free slots)
  end
  Note over O,G: 402 or 429 paused -> stop dispatching, campaign blocked, owner asked
```

### 12.3 Edit loop
```mermaid
sequenceDiagram
  participant U as Owner (app)
  participant M as Module
  participant G as svc gateway
  U->>M: "shorter intro, remove photo 2"
  M->>G: GET /videos/{id}/plan (S19)
  G-->>M: beats, rev 3
  M->>M: model proposes ops (one call) + deterministic validation
  M->>G: POST /edits {base_rev:3, mode:"preview", ops} (S20)
  G-->>M: preview video + new rev (no credits)
  U->>M: Approve
  M->>G: POST /edits {base_rev:3, mode:"final", ops}
  G-->>M: rev 4 rendering -> poll S13 -> COMPLETE
```

### 12.4 Publish (YouTube, review-then-publish)
```mermaid
sequenceDiagram
  participant S as Sweeper
  participant M as Module
  participant P as Publisher (mkt-pub)
  participant Y as YouTube Data API
  M->>M: item ready, owner approves
  S->>P: due publication (slot reached)
  P->>P: kill switch? token valid? quota left? spec ok?
  P->>M: S21 assets (signed url) -> stream to YouTube
  P->>Y: videos.insert (private + publishAt, containsSyntheticMedia) resumable upload
  Y-->>P: video id
  P->>M: publication published (url), audit event
  Note over P,Y: auth_expired -> needs_reconnect, quota_exceeded -> retry next day
```

### 12.5 Failure and refund
```mermaid
sequenceDiagram
  participant M as Module
  participant G as svc gateway
  participant V as VideoMK
  V-->>G: FAILED (refund of credits done once by VideoMK)
  M->>G: GET /videos/{id} (S13)
  G-->>M: status FAILED, resumable true, charged false
  M->>G: POST /resume (S17) free, once automatically
  alt recovered
    V-->>M: COMPLETE
  else not resumable
    M->>M: item failed, owner chooses retry (S16, charged) or skip
  end
  Note over M,V: REJECTED (safety) -> terminal, no charge, workspace may be paused (429) -> campaign blocked
```
