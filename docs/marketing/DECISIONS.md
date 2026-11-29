# VideoMK Pulse: owner decisions D1-D6 (taken 29 Nov 2026, tracker R200)

Recorded by the architect/spec agent on the day. Names, ids and endpoints are the same in every file of the pack (product name **VideoMK Pulse**, technical prefix `mkt`, endpoint ids `S01`-`S27`, stacks `videomk-<stage>-svc`, `-mkt-core`, `-mkt-pub`, and the skeleton `-extapi`). The pre-decision options and recommendations that were put to the owner are in git history (`WORK_PACKAGES.md` section 8 before this revision).

| # | Decision | Date | Status |
|---|---|---|---|
| D1 | SLA: parked | 29 Nov 2026 | decided |
| D2 | External API: internal only first, skeleton kept, external only if hyper-secure at near-zero cost | 29 Nov 2026 | decided |
| D3 | Platforms: YouTube, LinkedIn, TikTok, Instagram, WhatsApp; direct, no aggregator | 29 Nov 2026 | decided |
| D4 | Pricing parked; web payments with Stripe | 29 Nov 2026 | decided |
| D5 | Same AWS account; one workspace per customer company | 29 Nov 2026 | decided |
| D6 | Name: VideoMK Pulse | 29 Nov 2026 | decided (delegated by the owner) |

**Positioning (one line):** *VideoMK Pulse is the daily heartbeat of a brand's videos: tell it your brand once, and it plans, makes and, with your approval, publishes a steady stream of on-brand videos.*

---

## D1. SLA: "too early to think about this"

**Decision.** Park it. The batch/SLA document stays as research and as **internal engineering targets** only. No customer-facing SLA tiers, no compensation rules, no Economy tier in the MVP or the requirements. Measured per-video timings stay as facts.
**Rationale.** There are no customers yet; a published SLA is a contract that costs money to breach, and the numbers behind it are still estimates. The measured facts (325-568 s per video, 30 videos in about 20-45 min on-demand) are enough to set expectations informally.
**What changed in the pack.**
* `BATCH_INFERENCE_AND_SLA.md`: banner at the top; section 6 rewritten as "Internal engineering targets" (Standard/Express/Scheduled/Economy tiers, price effect column, compensation and make-good credit rules and the SLA export removed); `express` is described as an internal queue-priority flag; batch stays gated (G1-G3).
* `PRODUCT_REQUIREMENTS.md`: NFR-07 now says internal targets only; the quote (US-C04, section 9) shows an indicative time estimate, not an ETA by tier.
* `WORK_PACKAGES.md`: WP-M11 "SLA" replaced by "Timing" (measure and tune, no compensation); phase table and D-table updated.
* `DATA_MODEL_AND_STATE.md`: `sla_tier` removed from the campaign; "SLA clock" is an internal timing clock. `ARCHITECTURE.md`: SLA wording replaced by "internal target window". `PUBLISHING_AND_COMPLIANCE.md` section 9 (Terms outline): no SLA in v1. `README_HANDOFF.md`: SLA text removed.
**Kept (facts).** Bedrock batch is **not** available for Sonnet 5.5 / Haiku 5.5: **re-verified on 29 Nov 2026** on the AWS model cards (Service Tiers: Standard yes; Priority, Flex, Reserved, Batch no), second pass after the 28 Nov read. Batch needs at least 100 records per job and a 24 h default window.

## D2. External API: internal only first, keep the skeleton

**Decision.** Internal only first (IAM-signed, same AWS account). Keep the skeleton for an external API. Go external only if it can be made hyper-secure at near-zero cost.
**Rationale.** The owner is hyper-concerned about security and cyber attacks, and there is no customer asking. An external API adds an attack surface (credentials, abuse, cost runaway, SSRF) that is worth opening only for a real pilot and only behind a reviewed design.
**What changed in the pack.**
* New `EXTERNAL_API_SECURITY.md`: separate stack `videomk-<stage>-extapi`, OFF by default; invite-only; credentials shown once, rotation, instant revocation; **recommended auth: OAuth2 client-credentials (Cognito) + API-key usage plan + IP allow-list**, compared with HMAC signing and mTLS; tenant from the credential; scopes; per-key spend caps; **WAF** (needs a REST API: WAF cannot attach to an HTTP API); pre-signed URLs with conditions; SSRF-safe signed webhooks; logging, alarms, kill switch; STRIDE table, OWASP API Top 10 mapping, pre-launch checklist with an independent pen test; itemised cost (**E**: about USD 15 per month idle, about USD 25 with 3 customers and 1 M requests, about USD 13/23 from Feb 2027 when AWS WAF pricing changes); go/no-go: **stay internal until the checklist passes**.
* `VIDEOMK_SERVICE_API.md`: new section 2A "External gateway: skeleton, not enabled" (exposure table per endpoint id, scopes, flag, host); OpenAPI gets `x-vmk-exposure` tags and a disabled external server entry; one contract version `1.0.0` for both fronts. `ARCHITECTURE.md`: `-extapi` stack row marked skeleton; diagram label. `WORK_PACKAGES.md`: WP-X1 (parked) and risk R17.
**Open.** The owner may later accept or reject the residual risks listed in `EXTERNAL_API_SECURITY.md` section 13; a pen-test quote is needed before any go decision.

## D3. Platforms: five, direct, no aggregator

**Decision.** YouTube, LinkedIn, TikTok, Instagram and WhatsApp, with direct connectors. No aggregator (advice below: keep one only as a TikTok contingency).
**Rationale.** Owner priority list; direct connectors avoid a recurring per-profile fee and a second processor for tokens and video.
**What changed in the pack.**
* `PUBLISHING_AND_COMPLIANCE.md` revised (research re-read on 29 Nov 2026, sources dated): connector table for all five; sections 2A LinkedIn, 2B Instagram, 2C TikTok, 2D WhatsApp (what a "WhatsApp publication" means, consent, templates, 24 h window, per-message pricing by category, verification, limits), 2E order of delivery, 2F aggregator advice; section 11 **OWNER ACTIONS** (step-by-step registrations with lead times); legal list extended.
* **Order:** manual download (S1), YouTube (S3), LinkedIn then Instagram (S4), TikTok then WhatsApp (S5). Reasons: documented quotas and native scheduling for YouTube; self-serve member posting for LinkedIn; Instagram shares the Meta app and Business Verification with WhatsApp; TikTok has the least predictable gate (audit) and forces a per-post creator confirmation; WhatsApp is messaging with consent and per-message cost.
* **Key findings the owner should know:** (1) TikTok: unaudited apps post privately only, and TikTok's UX rules (privacy chosen per post with no default, no pre-ticked toggles, preview and consent) mean **no unattended auto-publish to TikTok**. (2) WhatsApp is **messaging**: a "publication" is a template send to the customer's own opted-in contacts through the customer's own WhatsApp Business account, with a cost preview and cap; WhatsApp Channels/Status have no official posting API. (3) Meta Business Verification and App Review, and the TikTok audit, are the longest lead items.
* `PRODUCT_REQUIREMENTS.md`: US-P05 (LinkedIn, Instagram), US-P06 (TikTok), US-P07 (WhatsApp), phases S4/S5. `WORK_PACKAGES.md`: WP-P4..P7, risks R15, R16. `DATA_MODEL_AND_STATE.md`: connector platforms, `audience_list`, publication `kind`. `ARCHITECTURE.md`: connector labels, scheduler row.
**Aggregator advice (one paragraph).** Going direct is right for YouTube, LinkedIn, Instagram and WhatsApp. The only place an aggregator could help is TikTok, because the audit cannot be rushed and aggregators already hold audited apps; they cost about USD 149-599 per month per profile bundle (secondary source, 27 Nov research) and add a second processor and the same UX duties. Do not sign anything now; keep the option as a contingency behind our `Publisher` interface if the TikTok audit is rejected or stalls for about 8 weeks.

## D4: Pricing parked; payments with Stripe

**Decision.** Pricing is too early: remove detailed pricing and keep only cost-per-video facts. The web payment provider is **Stripe** (the owner has an active account).
**Rationale.** No customers, no tested willingness to pay; the cost facts are real, the ladder was a guess. Stripe is already set up and covers Checkout, Billing, Tax and invoices with no card data on our servers.
**What changed in the pack.**
* New `PAYMENTS_STRIPE.md`: scope (business web purchases only), mapping Stripe objects to workspace, plans and the credit wallet (grants via `S03`, idempotent by payment/invoice id), webhook events and handling, webhook security (signature on raw body, restricted keys, dedupe, Secrets Manager), test mode first, Stripe Tax and VAT, invoices, fees read on 29 Nov 2026, and what not to do (no card data, no consumer in-app digital goods on the web, consumer iOS/Android stays on the stores).
* `PRODUCT_REQUIREMENTS.md` section 10 rewritten (ladder, margins and volume discounts removed; cost facts kept); US-M01 points to Stripe. `ARCHITECTURE.md` section 11 keeps measured costs only. `WORK_PACKAGES.md` WP-M12 = Stripe, R13 updated. `DATA_MODEL_AND_STATE.md`: workspace `plan` is an opaque code (`trial` until decided). `README_HANDOFF.md`: price text removed.
**Open.** Credit clawback on refund/dispute (needs an admin-only adjust operation on `S03`); the owner confirms the legal entity/country of the Stripe account and registers for VAT where required; Apple/Google rules on a separate business web purchase need a legal check before any app mentions it.

## D5. AWS topology and workspace granularity

**Decision.** Same AWS account (QA 552357225438, eu-west-1 first; the prod account stays untouched until the owner says). **One workspace per customer company**; brand kits are records inside it. A separate workspace per brand only if a customer asks for separate billing or strict separation.
**Rationale.** One bill, one IAM boundary, least moving parts. A "workspace" is simply a separate container inside VideoMK Pulse that holds one business's media, credit balance and videos; most customers are one company with one or a few brands, so one workspace is the natural unit. The earlier recommendation (one workspace per brand kit) isolated safety strikes and caps but multiplied accounts and billing for no customer benefit; it stays available on request.
**What changed in the pack.**
* `README_HANDOFF.md`: plain-words explanation of "workspace" and the recommended default. `DATA_MODEL_AND_STATE.md`: top note, `brand_kits_per_workspace` is a knob (default 10) instead of "1 (Agency 5)", workspace plan codes opaque. `PRODUCT_REQUIREMENTS.md`: persona P2, US-B07, section 11. `VIDEOMK_SERVICE_API.md`: S01 and section 1 (one workspace account per workspace). `WORK_PACKAGES.md`: R6 and WP-SVC1. `PUBLISHING_AND_COMPLIANCE.md` section 6. `ARCHITECTURE.md`: header and identity row.

## D6. Name: VideoMK Pulse

**Decision.** The module is **VideoMK Pulse** (the daily heartbeat of a brand's videos). Product and UX naming use it; stack names and code keep the technical prefix `mkt-*`. The old working name "Campaigns" is retired as a product name ("campaign" remains the name of the entity: a goal, a topic, a cadence and N items).
**Rationale.** The owner delegated the choice; "Pulse" says "regular, alive, daily" which is the product promise (the daily video), and keeps the VideoMK family name.
**What changed in the pack.** Titles and text in all files; positioning line above and in `PRODUCT_REQUIREMENTS.md` and `README_HANDOFF.md`; the kickoff prompt; the "Campaigns" admin-console page is now a "Pulse" page. Domain and trademark checks for "VideoMK Pulse" are an owner/legal item (a quick search and registration before the first customer-visible screen).
