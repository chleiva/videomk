# VideoMK Pulse (the marketing module): product requirements (R200, 29 Nov 2026; owner decisions D1-D6 applied)

Status: draft for build. Product name **VideoMK Pulse** (owner decision D6, 29 Nov 2026; technical prefix `mkt` stays in stack, code and API names). **Positioning: VideoMK Pulse is the daily heartbeat of a brand's videos: tell it your brand once, and it plans, makes and (with your approval) publishes a steady stream of on-brand videos.** Pack index: `README_HANDOFF.md`; the six owner decisions and what they changed: `DECISIONS.md`.
Labels used everywhere: **M** measured on QA, **L** list/documented value read on the date shown, **E** my estimate, **CNV** could not verify.
Owner brief (29 Nov 2026, verbatim intent): an AI marketing module, **independent** of the VideoMK app, for business customers and content producers; it learns the brand once, works in **campaigns**, produces "your daily video", can publish automatically to YouTube and other networks **with consent** (or the person downloads), runs daily or as a whole month in one batch, and keeps cost low.

## 1. Personas and jobs to be done

| ID | Persona | Situation | Job to be done | What "done" feels like |
|---|---|---|---|---|
| P1 | **Small business owner** (beach bar, dentist, shop) | No time, no designer, 1-3 social accounts, one brand voice, 1-2 languages | "Keep my channels alive every day without me thinking about it." | Opens the app on Sunday, approves next week's 7 videos in 3 minutes, never edits |
| P2 | **Agency / freelancer** (5-30 client brands) | Many brands, needs approval from clients, invoices per client | "Run 30-day plans for each client, show them a calendar, get sign-off, publish." | One workspace with one brand kit per client brand (a client that needs separate billing or strict separation gets its own workspace), client approval link, usage per brand kit |
| P3 | **Content creator** (YouTube, Shorts, TikTok) | Own face/voice rules, wants consistent series, own photos/clips | "Turn my themes and my footage into a steady stream of videos and keep my style." | Gives a theme + 20 photos, gets a month of Shorts, downloads or auto-publishes |

## 2. User stories (MoSCoW; phase = when it ships; see `WORK_PACKAGES.md`)

Phases: **S1** first slice (QA, one tenant, no publishing), **S2** batch/scale and scheduling, **S3** YouTube publishing, **S4** LinkedIn and Instagram, analytics, **S5** TikTok and WhatsApp, **L** later. Order and reasons: `PUBLISHING_AND_COMPLIANCE.md` 2E.

| ID | As a... | I want... | MoSCoW | Phase |
|---|---|---|---|---|
| US-B01 | owner | to create a **brand kit** once: name, logo, colours, fonts, tone of voice, audience, languages | Must | S1 |
| US-B02 | owner | to set **default voice per language**, default look, aspect and platforms | Must | S1 |
| US-B03 | owner | to list **forbidden words/claims** and **required disclaimers** and have every video checked against them | Must | S1 |
| US-B04 | owner | to give **do/don't examples** (a sentence I like, one I hate) that steer tone | Should | S2 |
| US-B05 | owner | to upload **brand assets** (logo, product photos, clips) into a library and tick which a campaign may use | Must | S1 |
| US-B06 | owner | to paste my website or a short brief and get a **draft brand kit** to correct | Could | S4 |
| US-B07 | agency or multi-brand owner | several **brand kits as records inside one workspace** (one workspace per customer company, decision D5), each with its own channels; usage shown per brand kit; a separate workspace per brand only on request (separate billing or strict separation) | Must | S2 |
| US-C01 | owner | to create a **campaign** from a goal and topic ("30 days about beaches, show our photos") | Must | S1 |
| US-C02 | owner | to choose **cadence**: daily, N per week, or **all at once** (whole month) | Must | S1 (all at once) / S2 (daily) |
| US-C03 | owner | to choose with or **without my own assets** (own_media_only vs stock allowed) | Must | S1 |
| US-C04 | owner | to see a **credit quote** (how many credits the campaign will use) and an indicative time estimate before launching (no delivery-time promise, decision D1) | Must | S1 |
| US-C05 | owner | an **AI content calendar**: N distinct ideas, a series structure, no near-duplicates, seasonality | Must | S1 |
| US-C06 | owner | to reorder, edit, drop or add calendar items before launch | Must | S1 |
| US-C07 | owner | to **pause, resume, stop** a campaign; stopped items are not charged | Must | S2 |
| US-C08 | owner | the campaign to **respect a budget cap** and stop itself at it | Must | S1 |
| US-D01 | owner | "your daily video": one video produced every day for a chosen local time and shown on a Today screen | Must | S2 |
| US-D02 | owner | a notification when today's video is ready, with Approve / Edit / Skip | Should | S2 |
| US-A01 | owner | **approval modes** per campaign: auto-publish, review-then-publish, download-only | Must | S1 (download-only) / S3 (others) |
| US-A02 | owner | to **edit one video** (shorter, change a line, swap a photo) with the VideoMK editor operations | Should | S2 |
| US-A03 | owner | to **regenerate** one item with a changed brief, cost shown first | Must | S1 |
| US-A04 | agency | to send a client a **review link** and record approve/reject with comment | Should | S4 |
| US-P01 | owner | to **download** every finished video (MP4, cover, captions) in a zip or one by one | Must | S1 |
| US-P02 | owner | to **connect YouTube** with explicit consent and publish at a chosen time | Must | S3 |
| US-P03 | owner | caption, hashtags, description, chapters, thumbnail and **AI-content label** prepared for each platform | Must | S3 |
| US-P04 | owner | a **kill switch**: one tap stops all publishing for a campaign, a channel or the workspace | Must | S3 |
| US-P05 | owner | publish to **LinkedIn** (member profile, then company page) and **Instagram Reels** (professional accounts) with consent and approval | Must | S4 |
| US-P06 | owner | publish to **TikTok** with the creator's per-post confirmation (privacy, interactions, disclosure): review-then-publish only, no unattended auto-publish; blocked to private posts until TikTok's audit passes | Should | S5 |
| US-P07 | owner | send a finished video (or its link) by **WhatsApp** to **my own opted-in contacts**, through my WhatsApp Business account, with a cost preview and a hard cap per send; this is messaging, not social publishing (`PUBLISHING_AND_COMPLIANCE.md` 2D) | Should | S5 |
| US-M01 | owner | to pay on the web (Stripe, `PAYMENTS_STRIPE.md`) for a subscription and credit top-ups (plan names and prices not decided yet), see balance and what each campaign cost | Must | S2 |
| US-M02 | owner | automatic top-up or stop when credits run out (my choice) | Should | S2 |
| US-T01 | agency | **roles**: owner, editor, approver, viewer; invite by email | Should | S2 |
| US-T02 | owner | an **audit log** of who approved, edited, published, connected, deleted | Must | S3 |
| US-X01 | owner | views and engagement per video from the platform, shown on the calendar | Could | S4 |
| US-X02 | owner | the next plan to **learn from what worked** (optional, off by default) | Could | L |
| US-L01 | owner | to delete a campaign, a brand kit or my whole account and have data, files and platform tokens removed | Must | S1 (data) / S3 (tokens) |

## 3. Non-goals (first versions)
* No live-action or avatar-of-the-owner video; no cloning of a person's voice (Polly voices only, owner rule).
* No ad buying, no paid promotion, no comment moderation, no inbox.
* No editing UI beyond what the VideoMK editor operations offer; no timeline editor in the module.
* No cross-posting of one file to every network by default (platform specs differ; see `PUBLISHING_AND_COMPLIANCE.md`).
* No analytics-driven auto-rewriting of the brand kit.
* Not a replacement of the VideoMK consumer apps; consumers keep using them unchanged.

## 4. Brand kit (what is stored; all optional except name, language, tone)

| Field | Detail | Used by |
|---|---|---|
| `name`, `tagline`, `website` | text | planner brief, captions |
| `logo` | library asset id (PNG/SVG-rendered PNG); light and dark variants | VideoMK watermark `custom` (Max-class entitlement, business plan) |
| `colors` | up to 3 hex; mapped to VideoMK `theme` only where the look honours colours (`look_choice.HONOURS`: real and cartoon yes, whiteboard no) | create options |
| `fonts` | **informational in v1** (the engine has a fixed font set: Inter, Playfair Display, DejaVu Sans Mono, STIX, handwriting fonts); brand fonts are a later engine feature | none in v1 (flagged) |
| `tone` | one short phrase (max 80 chars) + 3 adjectives | `brief.tone` (VideoMK intake key, short string) |
| `audience` | one short phrase | `brief.audience` |
| `voice_by_language` | map `language -> Polly voice name` | `options.voice` (EXTENDS; until then `brief.notes`, see API doc) |
| `languages` | main + extras (VideoMK ready languages: en es fr de it pt nl pl fi on QA) | `language` |
| `platforms` | each with aspect, resolution, max seconds, cadence, publish account | `platform`, `aspect`, `resolution` |
| `look_default` | `auto|real|whiteboard|cartoon`, `cast`, `extras` | `look`, `cast`, `extras` |
| `forbidden_terms` | words and phrases the narration and on-screen text must never contain (owner types them: **no built-in lists in the product**) | deterministic checker after planning (not a prompt) |
| `forbidden_claims` | free-text rules ("never promise results") | planner brief line + human review flag |
| `required_disclaimers` | text appended to description/caption per platform and, if needed, a closing line | publishing step |
| `dos_donts` | up to 5 example lines each, "like this / never like this" | calendar planner only (short) |
| `cta` | text + URL per platform | description, pinned comment, last beat brief |
| `hashtag_policy` | fixed tags, max count, banned tags | publishing step |
| `legal` | claims owner confirms they hold rights to uploaded assets | consent record |

Rule (owner standing rule): **do not bias prompts**. The module passes VideoMK only the short existing fields (`prompt`, `brief.tone/audience/focus/notes`, options). Brand rules that must hold are enforced **after** planning by deterministic code reading the stored plan (`GET .../plan`) and, when needed, repaired with editor ops (`set_narration`), never by adding rule lists to a prompt.

## 5. Campaigns

| Field | Values |
|---|---|
| `goal` | free text + type `awareness|promo|education|series|seasonal|evergreen` |
| `topic` | free text ("anything about beaches") |
| `audience` | short text, defaults from brand kit |
| `duration` / `count` | e.g. 30 days, N videos (1-60 in v1) |
| `cadence` | `daily@HH:MM tz`, `weekly:dow,dow`, `all_at_once` |
| `assets` | none, or library collection/ids, with `own_media_only` true/false |
| `looks` | allowed looks and a mix rule (e.g. 60 % real, 40 % whiteboard); default from brand kit |
| `approval_mode` | `auto_publish`, `review_then_publish`, `download_only` |
| `budget_cap_usd` / `credit_cap` | stops the campaign at the cap |
| `publish_targets` | list of connector accounts (empty = download only) |
| `state` | see `DATA_MODEL_AND_STATE.md` section 3 |

**Calendar generation (LLM planner, one call per campaign, NOT per video).** Input: brand kit digest (under 1.2 KB), campaign goal/topic/audience, N, cadence dates, locale holidays/seasons (deterministic table by country, no model), library digest (titles/descriptions of chosen assets), previous campaign titles (for no-repeat). Output (structured, schema-bound, Sonnet 5.5 medium, one repair round): N items `{slot_date, title, angle, one_line_brief, series?, look?, length_s, asset_hints[], cta_variant}`. Deterministic validators then check: exactly N items; angles pairwise distinct (normalised-token Jaccard < 0.6 on title+brief, and no identical first 5 words); series items consecutive and numbered; no item contains a forbidden term; length within plan limits; asset hints exist in the library. Failing items only are re-asked (patch round, as v3 S1r). Expected cost **E** USD 0.05-0.10 per campaign (about 3k tokens in, 5-7k out at USD 2/10 per MTok). Item `one_line_brief` becomes the VideoMK `prompt` (plus `brief` keys); the planner inside VideoMK writes the video itself.

## 6. The "daily video" experience
* **Today** screen: today's video (cover, title, 30-s preview), buttons Approve and publish / Edit / Skip today / Make another; next 7 days strip; credit balance.
* Production happens **ahead of time**: default lead = 24 h before the publish slot (so a failure has a day to recover). Items produced early appear as "Ready" in the calendar.
* Missed day rules: if a video fails and cannot be recovered before its slot, the item is `late`; the owner chooses (publish the next ready item, skip, or retry); nothing is published without the campaign's approval mode allowing it.
* Notifications: email in S2; mobile push later (the apps' push exists for plan events only; see `docs/CREATE_FIRE_AND_FORGET_DESIGN.md` 2.6).

## 7. Approval and edit loop
* `review_then_publish`: item reaches `ready`, owner gets Approve/Edit/Reject; no response by the slot -> **not published** (default; a campaign may opt into "auto-approve after N hours" only with explicit consent recorded per campaign).
* Edit = the VideoMK editor operations through the service API (`S19`, `S20`): shorten, change a line, swap a photo, change voice; each shows cost class (K0-K5, `docs/OPEN_PROJECT_FORMAT_AND_EDITOR_DESIGN.md` 7.2) before applying. Edits cost no credits today (company pays; per-revision budget USD 1.50, 60 edits/day).
* Regenerate = new VideoMK video for the same item with an edited brief; the old video is kept until the owner deletes it. Charged like a new video (shown before).
* Human-in-the-loop controls: per-campaign approval mode; per-platform "first 3 posts need approval" (default on for a new connector); brand-check failures force review; safety `blocked`/`paused` from VideoMK stops the campaign and asks the owner.

## 8. Analytics feedback (S4, optional, off by default)
YouTube Analytics/Data API read of views, watch time, likes per published video into `publication.metrics` (30-day refresh as the YouTube policy requires for stored API data). Used (a) on the calendar and (b) as an optional "what worked" digest (top 3 and bottom 3 titles with numbers) given to the **next** calendar call. No automatic prompt rewriting. Needs extra scopes (`yt-analytics.readonly`) and a second Google verification (`PUBLISHING_AND_COMPLIANCE.md`).

## 9. Usage and price quote before launch
Quote (`POST /mkt/v1/campaigns/{id}/quote`) returns: videos, total credits, estimated company cost band (internal), credit balance, an indicative time estimate (measured typical per-video time; **not** a commitment, decision D1), publish quota check (e.g. YouTube uploads left today), and the plan limits hit. The VideoMK per-video quote is `S10`. Price depends only on length and resolution (VideoMK rule: started minutes x resolution multiplier). Table of the cost model: `ARCHITECTURE.md` section 9.

## 10. Credits and web billing (pricing deliberately not decided: decision D4)
* VideoMK sells credits only through the app stores today (`PURCHASES_LIVE = False`, no web checkout; `docs/LONG_VIDEO_SUMMARIZATION_DESIGN.md` D4). Business customers pay on the **web with Stripe** (decision made 29 Nov 2026: `PAYMENTS_STRIPE.md`): subscription and credit top-ups, webhooks grant credits into the workspace wallet (`S03`). Consumer in-app credits stay on the stores; web business purchases are separate.
* **No prices, plan ladder, volume discounts or margin targets are set** ("too early"). Plan names are opaque codes until the owner decides.
* Facts kept for later: a VideoMK credit buys one started minute (a 15-60 s video = 1 credit; 4K x2); measured company cost of a short 1080p video **USD 0.11** (M, 5 videos), a mixed bag including 4K and 2-3 minutes **USD 0.29** (M, 10 videos) (`ARCHITECTURE.md` section 11); existing consumer reference values in `docs/PLANS.md`, `docs/CREDITS.md`.
* The module keeps its own money ledger (subscriptions, invoices as Stripe ids); VideoMK keeps the credit ledger per workspace account (`S03` grant). Reconciliation job daily.

## 11. Team, workspace, roles, audit
**Workspace** = the container inside VideoMK Pulse that holds one business's media, credit balance, videos, brand kits and campaigns. **Default (decision D5): one workspace per customer company, brand kits are records inside it.** A separate workspace per brand only when a customer asks for separate billing or strict separation. Workspace -> members (owner, admin, editor, approver, viewer) -> brand kits -> campaigns. v1 (S1): one owner, one user. Roles from S2. Every state-changing call writes an `event` row (who, what, before/after ids, request id; no content) kept 2 years (`DATA_MODEL_AND_STATE.md`).

## 12. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-01 | Independence: separate CDK stacks and repo folder; talks to VideoMK **only** through the service API (`VIDEOMK_SERVICE_API.md`); no shared tables, lambdas, buckets, Cognito pool. |
| NFR-02 | Tenant isolation: every row key starts with the workspace id; every API path checks it against the caller's claims; tests prove no cross-tenant read. |
| NFR-03 | Idempotency on every create (campaign, item, video, publication); retries never double-charge or double-post. |
| NFR-04 | Spend safety: per-campaign and per-workspace caps, global daily USD ceiling, kill switches (create and publish), alarms; no unbounded retry on paid calls. |
| NFR-05 | Privacy: GDPR processor for customer content; delete cascades; no content in logs. |
| NFR-06 | Accessibility and i18n of the module's UI: EN and ES first (same as VideoMK clients). |
| NFR-07 | Timing: internal engineering targets only (`BATCH_INFERENCE_AND_SLA.md` section 6), measured and shown to the owner as information; **no SLA tiers, no compensation rules, no Economy tier in the MVP** (decision D1). |
| NFR-08 | Observability: per-campaign dashboard (items by state, cost, failures by kind), alarms, structured logs with ids only. |
