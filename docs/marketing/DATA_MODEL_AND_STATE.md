# Marketing module: data model, access patterns and state machines (R200, 29 Nov 2026)

Single DynamoDB table `mkt` (on demand, PITR on), entity prefixes in the keys (why: `ARCHITECTURE.md` section 4). Names here are the canonical ones used in every file of the pack (product name **VideoMK Pulse**; technical prefix `mkt`).

**Workspace (decision D5, 29 Nov 2026):** a workspace is the container inside VideoMK Pulse that holds one business's media, credit balance and videos. **Default: ONE workspace per customer company; brand kits are records inside it** (`BK#` rows under the same `W#<w>` partition). A separate workspace per brand exists only on request (separate billing or strict separation) and is simply a second `W#` row with its own `vmk_account`; a user may be a member of several workspaces (`USER#` mirror rows). There is **no** "one workspace per brand kit" rule. IDs are random (ULID, 26 chars) with a type prefix: `w_`, `bk_`, `c_`, `it_`, `vj_`, `pb_`, `cn_`, `ev_`.

## 1. Entities and keys

| Entity | PK | SK | Key fields (besides keys) |
|---|---|---|---|
| **workspace** | `W#<w>` | `META` | `name`, `plan` (opaque plan code: `trial` until the owner decides plans and prices, decision D4), `state` (`active|paused|suspended|deleting`), `vmk_account` (VideoMK workspace account id from `S01`), `region`, `locale`, `created_at`, `daily_usd_cap`, `kill` flags |
| **member** | `W#<w>` | `M#<user>` | `role` (`owner|admin|editor|approver|viewer`), `email_hash`, `invited_by`, `state` |
| **brand_kit** | `W#<w>` | `BK#<bk>` | `name`, `tagline`, `languages[]`, `tone` (<=80), `audience`, `voice_by_language{}`, `look_default{look,cast,extras}`, `colors[]`, `logo_asset`, `forbidden_terms[]`, `forbidden_claims[]`, `disclaimers{platform:text}`, `dos[]`, `donts[]`, `cta{}`, `hashtag_policy{}`, `platforms[]{platform,aspect,resolution,max_s}`, `rights_confirmed_at`, `version` (int, bumped on edit; campaigns pin a version) |
| **asset** | `W#<w>` | `A#<bk>#<library_id>` | `library_id` (VideoMK library item id), `kind` (photo/video), `title`, `desc_digest`, `allowed` (bool), `uses` (count) |
| **campaign** | `W#<w>` | `CP#<c>` | `brand_kit`, `brand_version`, `goal_type`, `topic`, `audience`, `count`, `cadence{type,tz,time,dow[]}`, `own_media_only`, `looks_mix{}`, `approval_mode`, `budget_cap_usd`, `credit_cap`, `publish_targets[]`, `state`, `state_reason`, `queued_at`, `completed_at`, `quote{credits,usd_band,eta_hint}`, `spent{usd,credits}`, `calendar_version` |
| **plan_item** | `W#<w>` | `C#<c>#I#<seq4>` | `item_id` (`it_`), `seq`, `slot_at` (publish slot, UTC) + `tz`, `produce_by` (ready-by time), `title`, `angle`, `brief` (one line -> VideoMK prompt), `series`, `look`, `length_s`, `asset_hints[]`, `cta_variant`, `state`, `attempt`, `video_id` (current), `failure_kind`, `checks{}` (brand check result), `cost{usd,credits}`, `GSI1PK/SK` (sparse), `GSI2PK` |
| **video_job** | `W#<w>` | `C#<c>#I#<seq4>#V#<attempt>` | `video_id` (VideoMK), `idem_key` (`<item_id>:<attempt>`), `mode` (standard/express/batch), `vmk_status`, `phase`, `making` summary (scene_done/total), `cost{c_script,c_speech,c_render,c_stt,c_vidup,cost_usd}`, `charged`, `credits`, `failure{status,can_retry,resumable,failed_stage,reject_reason,kind}`, `resumes`, `started_at`, `finished_at`, `assets{video,cover,srt,gif}` pointers (S3 keys in the module bucket if copied; else re-signed by `S21`) |
| **publication** | `W#<w>` | `C#<c>#I#<seq4>#P#<target>` | `connector_id`, `platform`, `kind` (`post`; `send` for a WhatsApp broadcast), `audience_list` (WhatsApp), `cost_cap_usd` (WhatsApp), `privacy`, `title`, `description`, `tags[]`, `ai_label` (bool, default true when required), `publish_at`, `state`, `platform_video_id`, `url`, `attempt`, `error{code,kind}`, `quota_units`, `metrics{views,likes,watch_s,asof}` |
| **connector_account** | `W#<w>` | `CN#<cn>` | `platform` (`youtube|linkedin|instagram|tiktok|whatsapp`; for `whatsapp` also `waba_id`, `phone_number_id`), `display_name` (channel name), `external_id_hash`, `scopes[]`, `secret_ref` (Secrets Manager ARN, **never the token**), `state` (`connected|needs_reconnect|revoked`), `consented_by`, `consented_at`, `expires_hint`, `daily_posts` counter |
| **audience_list** (WhatsApp, S5) | `W#<w>` | `AL#<al>` | `name`, `count`, `s3_key` (the contact file, encrypted, under `w/<w>/audiences/`, never in rows), `consent_text_version`, `consent_confirmed_by/at`, `optout_count`, `country_mix{}`; opt-out numbers kept as salted hashes in `OO#<al>#<hash>` rows |
| **approval** | `W#<w>` | `C#<c>#I#<seq4>#A#<ts>` | `actor`, `decision` (`approve|reject|skip|edit_requested`), `comment` (<=500), `via` (`app|link`) |
| **event** (audit) | `W#<w>` | `E#<yyyymmdd>#<ts>#<ev>` | `actor{kind,id}`, `type`, `entity`, `ids`, `request_id`, `ip_hash`; no content |
| **usage** | `W#<w>` | `U#<yyyymm>#<c>` | `videos`, `credits`, `usd`, `publications`, `by_state{}` |
| **billing** | `W#<w>` | `B#SUB` / `B#GRANT#<id>` / `B#INV#<id>` | subscription state, credit grants into VideoMK (`ref` = idempotency), invoices |
| **sys config** | `SYS#CFG` | `<name>` | kill switches, global caps (also mirrored in SSM) |

Not stored: tokens, video bytes (VideoMK keeps them; module copies only exports the owner downloads, TTL 7 days), prompts beyond the one-line brief, narration text (read from VideoMK when needed for a check, not persisted).

## 2. Indexes and access patterns

| GSI | Keys | Sparse? | Used by |
|---|---|---|---|
| GSI1 `due` | `GSI1PK = DUE#<yyyymmddhh>#<shard 0-3>`, `GSI1SK = <epoch>#<item_id>` | yes: only items in `scheduled`, `queued-retry`, `approved` (publish), `publishing` | 5-min **sweeper**: Query the current and next hour buckets for work whose time has come |
| GSI2 `vid` | `GSI2PK = VID#<video_id>`, `GSI2SK = <workspace>#<item_id>` | yes | map a VideoMK event/poll result to its item |
| GSI3 `ops` | `GSI3PK = OPS#<state>#<shard>`, `GSI3SK = <updated_at>#<item_id>` | yes: items in `making`, `checking`, `publishing`, `late` | hourly **reconciler** for stuck items and the `late` alarm |

| # | Access pattern | Query |
|---|---|---|
| AP1 | list workspaces of a user | member lookup table `USER#<user>` mirror rows (`PK=USER#<user>`, `SK=W#<w>`) |
| AP2 | get workspace + brand kits | Query `PK=W#<w>`, `SK begins_with BK#` |
| AP3 | list campaigns of a workspace | Query `PK=W#<w>`, `SK begins_with CP#` (campaign rows use `CP#`, their items use `C#<c>#I#`, so the two never mix) |
| AP4 | calendar of a campaign | Query `PK=W#<w>`, `SK begins_with C#<c>#I#` (items ordered by `seq4`) |
| AP5 | one item with jobs and publications | Query `SK begins_with C#<c>#I#<seq4>` |
| AP6 | what is due now (production, publish) | GSI1 Query current hour buckets (4 shards) |
| AP7 | item for a VideoMK video | GSI2 |
| AP8 | stuck or late items | GSI3 |
| AP9 | audit log of a workspace by date | Query `SK begins_with E#<yyyymmdd>` |
| AP10 | usage of a month | Query `SK begins_with U#<yyyymm>` |
Item cap per campaign 60 and per workspace 5,000 active items keep every Query small; no scan anywhere (tests assert no `scan` call).

## 3. State machines

### 3.1 Campaign
```
draft -> planning -> planned -> queued -> running -> completed
   |         |          |          |         |  \-> stopped (owner)
   |         |          |          |         \---> paused <-> running
   |         \-> plan_failed (retry)             \-> blocked (safety/paused VideoMK account, cap, credits)
   \--------------------------------------------------> deleting -> deleted
```
| From | To | Trigger | Failure kinds / notes |
|---|---|---|---|
| draft | planning | `calendar:generate` | `plan_failed` after one repair round (model error); retry free of charge to the owner (module cost) |
| planned | queued | `launch` (quote accepted, budget reserved, assets confirmed) | refused with `insufficient_credits`, `cap_exceeded`, `workspace_paused`, `connector_not_ready` |
| queued | running | first item dispatched | internal timing clock started at `queued_at` (no customer SLA, decision D1) |
| running | blocked | VideoMK `429 paused`/safety hold, `402 insufficient_credits`, budget cap reached | items not yet made stay `planned/scheduled`; owner action resumes |
| running | paused | owner or kill switch | in-flight items finish; none dispatched |
| running | completed | every item in a final state (`published`, `ready` under download-only, `skipped`, `rejected`, `failed` accepted) | |
| any | stopped | owner stop | queued items cancelled (`S15`), not charged |
| any | deleting | owner delete | cascade in section 5 |

### 3.2 Plan item
```
planned -> scheduled -> queued -> making -> checking -> ready -> approved -> publishing -> published
              |           |         |          |          |         |            \-> failed_publish (retry/needs_reconnect)
              |           |         |          |          |         \-> rejected -> (regenerate => new attempt)
              |           |         |          \-> needs_review (brand check failed) -> edit/approve/regenerate
              |           |         \-> failed (technical) | blocked (safety) | cancelled
              \-> skipped   \-> late (slot passed, not ready)
```
| Transition | Rule |
|---|---|
| scheduled -> queued | `produce_by` reached or immediately for `all_at_once`; governor `max_in_flight` respected |
| queued -> making | `S11` accepted (HTTP 202 or `workflow already started`), `video_id` stored |
| making -> checking | VideoMK `COMPLETE` |
| checking -> ready | brand checks pass (forbidden terms in plan narration/text, disclaimers present, length within platform max) |
| checking -> needs_review | any check fails; owner chooses edit (`S20`), approve anyway (recorded), regenerate |
| ready -> approved | per approval mode: `auto_publish` immediate; `review_then_publish` owner action; `download_only` never publishes (item stays `ready`) |
| approved -> publishing | slot reached and connector `connected` and daily quota available |
| making -> failed | VideoMK `FAILED` and not recoverable by the one automatic resume/retry allowed; `failure_kind` set |
| making -> blocked | VideoMK `REJECTED` (safety) or 429 paused: terminal, campaign `blocked` |
| any -> late | `now > slot_at` and state before `ready` (daily mode) |
| rejected/failed -> new attempt | `attempt += 1`, new idempotency key `<item>:<attempt>`; charged like a new video; previous video kept |

### 3.3 Video job (module mirror of one VideoMK video)
VideoMK statuses (exist): `STARTED_PROCESSING`, `PLOT_CREATION`, `ASSETS_CREATION`, `COMPLETE`, `FAILED`, `CANCELLED`, `REJECTED`; extra field `phase: "preparing"` for library clips (R192).
| Failure kind (module) | Derived from | Action |
|---|---|---|
| `technical_resumable` | `FAILED`, `resumable: true`, `resumes_left > 0` | `S17` resume once automatically (free) |
| `technical_restart` | `FAILED`, `resumable: false`, `can_retry: true` | owner consent or campaign `auto_retry=1`: `S16` retry (charged) |
| `terminal` | `FAILED` with `can_retry: false` and no resumes | item `failed` |
| `cost_cap` | failure code `CostCapExceeded` (`failure_code` on the item; not in `get_video` today: EXTENDS) | no auto retry |
| `safety` | `REJECTED` or `reject_reason` or `gate_failed` | terminal, `blocked` |
| `insufficient_credits` | HTTP 402 at create | campaign `blocked` until grant |
| `plan_limit` | HTTP 403 `plan_length`/`plan_resolution`/... | quote should have caught it; fix item, re-quote |
| `paused_account` | HTTP 429 `paused` with `retry_after` | campaign `blocked` |
| `assets_unavailable` | 409 `attachments_unavailable`, `skipped_media` | owner reviews assets |
The announced `retry_kind` (`retry`/`resume`/`none`) and `user_message` map to the same kinds when VideoMK ships them (EXTENDS `S13`).

### 3.4 Publication
```
pending -> uploading -> processing -> (scheduled_at_platform) -> published
   |           |            |                  |
   |           \------------+------------------+--> failed(kind) -> pending (retry <= 3) | needs_reconnect
   \-> cancelled | revoked (consent withdrawn) | held (kill switch)
```
Failure kinds: `auth_expired` (-> `needs_reconnect`, no retry), `quota_exceeded` (retry next day), `policy_rejected` (terminal, owner told), `video_rejected_by_platform` (format; module re-checks specs), `network` (retry with backoff), `connector_revoked`. Kill switch `stop_mkt_publish` moves `pending` to `held`.

## 4. Idempotency keys
| Operation | Key | Where enforced |
|---|---|---|
| create campaign | client `Idempotency-Key` (24 h) | conditional put on `IDEMP#<key>` row |
| item -> VideoMK video | `<item_id>:<attempt>` as `client_request_id` | VideoMK (`uuid5(user, key)`, `attribute_not_exists`) |
| batch create (`S12`) | per element `idempotency_key` + batch key | svc stack |
| publication | `<item_id>:<target_id>:<attempt>` | conditional write before the platform call; platform video id stored right after upload (a crash between upload and store is resolved by searching the channel for the title/description marker before re-uploading: one `search.list` costs 100 units, only on that recovery path, **L**) |
| credit grant (`S03`) | `ref = <invoice_id>` | svc stack |
| events | `event_id` | consumer dedupe row (TTL 7 d) |

## 5. Retention and deletion cascade
| Trigger | Cascade (in order) |
|---|---|
| delete campaign | cancel in-flight (`S15`), delete VideoMK videos (`S18` per `video_id`), delete publications' scheduled schedules, revoke nothing (connectors belong to the workspace), delete rows, keep audit events and a tombstone |
| delete connector | platform revoke, delete secret, delete connector row, mark publications `revoked` |
| delete brand kit | refused while a campaign uses it; else delete kit, asset index rows (library items untouched until `S07` delete requested) |
| delete workspace | stop campaigns, delete all videos, delete library items and the VideoMK workspace account (`S05`), revoke all connectors, delete S3 prefix `w/<w>/`, delete rows except audit tombstone, send a confirmation email; 30-day soft-delete window for the owner to undo (E) |
Retention: audit events 2 years; usage rows 7 years if invoices exist (E, legal); everything else until deleted.

## 6. Limits (v1 defaults, all knobs)
`items_per_campaign` 60; `campaigns_active_per_workspace` 5; `items_in_flight` 5 (internal priority mode 10); `assets_per_brand_kit` 200; `brand_kits_per_workspace` 10 (a knob; brand kits are records inside the workspace, decision D5); `edits_per_item_per_day` 10 (VideoMK edits are capped 60/day per account); `publish_per_connector_per_day` per platform (YouTube: module budget share of the project's **100 uploads/day**, see `PUBLISHING_AND_COMPLIANCE.md`).
