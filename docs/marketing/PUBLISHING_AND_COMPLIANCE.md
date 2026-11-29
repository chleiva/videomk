# Publishing, consent and compliance for the marketing module (R200, 29 Nov 2026)

Base research: `docs/SOCIAL_PUBLISHING_RESEARCH.md` (read 27 Nov 2026 on primary platform pages; its tags **VERIFIED / SECONDARY / UNVERIFIED / ESTIMATE** are kept). **Re-verified on 29 Nov 2026 by this document:** YouTube `videos.insert` (quota, default privacy, scopes) and EU AI Act Article 50 timing. Everything else below is the 27 Nov state: **re-read the platform page before building each connector** (policies changed within weeks in Nov 2026). Not legal advice: section 10 lists what needs a lawyer.

## 1. Connector summary and phase

| Platform | Phase | Auth and scopes | Approval before real customers | Hard limits | Scheduling | AI-label field | Token life |
|---|---|---|---|---|---|---|---|
| **YouTube Data API v3** | **S3 (MVP)** | OAuth 2.0 code flow, `access_type=offline`, `youtube.upload` (also `youtube`, `youtube.force-ssl`, `youtubepartner` accepted) | Google sensitive-scope verification, "up to 10 days", demo video; until then "unverified app" screen and **100 new users total** (V27 Nov) | **100 `videos.insert` calls per day per Cloud project, 1 unit in the Video Uploads bucket (V29 Nov)**; raising needs an API Compliance Audit + quota form | native `status.publishAt` (video must be private and never published) | `status.containsSyntheticMedia` | refresh token until revoked; dies after 6 months unused, **7 days if the consent screen is in Testing**; max 100 live refresh tokens per account per client |
| **Instagram Reels / Facebook Page Reels** | S4 | Instagram Login or Facebook Login: `instagram_business_content_publish`, `pages_manage_posts` | Meta Business Verification + App Review for Advanced Access (**2 to 8+ weeks**, S) | IG: professional account required; 100 API posts/24 h; FB: 30 reels/24 h/Page; MP4 H.264/AAC, 3 s-15 min, 300 MB, 9:16 | none natively (app-side) for IG; FB `SCHEDULED` 10 min-29 d | `is_ai_generated=true` (IG container) | IG long-lived 60 days, refreshable |
| **TikTok Content Posting API** | S4 | Login Kit + `video.publish` (Direct Post) or `video.upload` (inbox draft) | app review (days to 2 weeks) AND a content **audit** for public posts (weeks, S); until audited: **private-only, 5 posting users/24 h**, accounts must be private (V27 Nov, guidelines updated 2026-08-04); iOS/Android app must be live in the stores | ~15 posts/day/creator; MP4/MOV/WebM, 23-60 fps, up to 4 GB; duration per creator (3, 5 or 10 min) | none in the API read; module holds and posts | `post_info.is_aigc=true` | access 2 h, refresh 180 days, **rotates every use** |
| **LinkedIn** | S4 | "Share on LinkedIn" `w_member_social`; pages need Community Management API approval | product add (self-serve) for members; pages by approval | MP4 3 s-30 min, 75 KB-500 MB | none documented | none found | 60 days, no programmatic refresh: **user reconnects about every 60 days** |
| **X** | later | OAuth 2.0 PKCE, `tweet.write`, `offline.access` | none; **pay per use** since Feb 2026 (USD 0.015/post, 0.20 with a URL) | 20 min / 8 GB (Premium 125 min) | module holds | none found | 2 h, refresh with `offline.access` |
| Share sheet / download | **S1** | none | none | none | none | reminder text only | n/a |
Instagram personal accounts cannot be published to by API (many customers will use download). A platform file spec table is kept in the connector code (module re-checks length, size, aspect before upload: **publish a 1080p rendition, never the 4K master**; the module asks for 1080p at creation).

**Aggregator option** (`docs/SOCIAL_PUBLISHING_RESEARCH.md` 5C): Ayrshare (white-label profile per customer, USD 149-599/month tiers per profile bundle), Zernio, Upload-Post. For a **B2B product** with USD 29-189 plans, per-profile fees of USD 3-30 are tolerable and ship TikTok/Instagram/Facebook in days instead of months, but add a second processor for tokens and video (DPA, transfer, deletion propagation). Rule kept from that doc: wrap whatever is used behind our own `Publisher` interface so a platform can move between direct and aggregator. Decision D3 (`WORK_PACKAGES.md`).

## 2. YouTube in detail (MVP connector)
* **Flow**: separate web (confidential) OAuth client in the Google Cloud project, "Connect YouTube" opens the system browser (Google blocks embedded webviews), callback on our HTTPS endpoint (`mkt-pub` stack), tokens to Secrets Manager. Consent screen **published to Production** (Testing expires tokens in 7 days). Sign in with Google does **not** give posting rights (its scopes are `openid email profile`, `docs/AUTH_SOCIAL.md`).
* **Upload**: `videos.insert` resumable, `status.privacyStatus=private` + `status.publishAt` for scheduled posts (exact timing owned by YouTube), or `public/unlisted` for immediate. Default privacy is **public** if unset and unverified projects are **no longer forced private** (V29 Nov, change dated 2 Nov 2026) -> the module always sets privacy explicitly.
* **Fields the module sets**: `snippet.title` (<=100 chars), `description` (the YouTube-ready description from `S21`: chapters, image credits, sources, plus the brand's required disclaimer and CTA), `tags` (<=500 chars total), `categoryId`, `defaultLanguage`; `status.selfDeclaredMadeForKids` (ask the owner once per campaign), `status.containsSyntheticMedia`, `paidProductPlacementDetails.hasPaidProductPlacement` (no longer defaults to false: ask the owner), `status.license`. Thumbnail via `thumbnails.set` using the designed cover (`cover_url`); custom thumbnails need a verified channel (**CNV**).
* **Shorts**: any square or vertical video up to 3 minutes is classed as a Short automatically (YouTube Help 15424877, S27 Nov); no API flag; ask for 9:16 and <= 60 s.
* **Capacity: 100 uploads/day for the whole project, across all tenants.** At 1 video/day per daily-plan tenant, **100 tenants exhaust it**; a monthly all-at-once publishing of 30 videos by one tenant would use a third of a day's quota. Module policy: a global counter and a per-workspace daily limit (default 3/day), "try tomorrow" state, an alarm at 50 % and the **audit + Quota Extension Form filed when daily use reaches ~50 % of the cap** (lead time unpublished). Cost to us: USD 0.
* **Developer-policy obligations** (policy page updated 2026-11-06, S27 Nov): users keep final control of what is published (no silent title/description changes, no appended text without consent: **the owner approves the rendered title/description**); privacy policy names YouTube API Services and links Google's policy; in-product revoke; on revoke delete the user's API data within 7 days; re-verify authorisation and video existence every 30 days if API data is stored >30 days; never collect Google credentials.
* **Inauthentic content** (renamed from "repetitious content" 15 Jul 2025): a **monetisation** rule against mass-produced, templated content (S). Mitigations in the product: distinct angle per item (calendar validators), look and asset variety, own assets, human approval of the first posts, no duplicate uploads across channels, post-rate caps; say so in the Terms. Spam/automation limits on Meta and TikTok are similar in spirit (S).

## 3. Consent model
| Level | Requirement | Record |
|---|---|---|
| Connector | explicit OAuth consent by a workspace owner/admin for **one platform account**; the screen states what the module can do (upload and schedule videos you approve), scopes, and how to revoke | `connector_account.consented_by/at`, scopes, consent text version, IP hash |
| Campaign publish authorisation | separate switch per campaign and per target: "I allow Campaigns to publish campaign X to channel Y automatically" (default off; `auto_publish` mode requires it; `review_then_publish` records each approval) | `campaign.publish_targets` + `approval` rows |
| First posts | first 3 posts on a new connector always need manual approval, whatever the mode | counter on connector |
| Kill switch | workspace owner button + admin SSM switch `stop_mkt_publish`; `held` state; a held publication never posts without a new approval | audit event |
| Revocation | disconnect in app -> revoke at the platform, delete secret, mark publications `revoked`; if the user revokes at Google/TikTok/Meta first, the 30-day re-verification and `invalid_grant` handling set `needs_reconnect` and stop all posting | |
| Token handling | Secrets Manager + KMS, only connector Lambdas can decrypt, never logged or returned; refresh on use; TikTok rotation replaced each time; LinkedIn reminder at day 50; handle `invalid_grant` as "Reconnect", not retries | `ARCHITECTURE.md` section 8 |
| Minors | do not connect accounts of under-age users; `madeForKids` asked | |
| Withdrawal | consent can be withdrawn any time; data deletion rules in `ARCHITECTURE.md` 9 | |

## 4. AI-generated content labelling
| Rule | Detail | Status |
|---|---|---|
| YouTube | disclose **realistic altered or synthetic content** (including AI-generated music and realistic generated scenes); not required for clearly unrealistic animation or for script/caption help (YouTube Help 14328491, S27 Nov); API field `containsSyntheticMedia` | V (27 Nov) |
| Meta | `is_ai_generated=true` on IG Reels; Threads `is_made_with_ai=true` | V (27 Nov) |
| TikTok | `post_info.is_aigc=true` ("Creator labeled as AI-generated") | V (27 Nov) |
| LinkedIn, X | no API field found | UNVERIFIED |
| **EU AI Act Art. 50** | transparency duties applied from **2 Aug 2026**; Commission guidelines 20 Jul 2026; deployers must **disclose deepfakes** (50(4)); providers of generative systems must mark outputs **machine-readable** (50(2)), with a grace to **2 Dec 2026** for systems already on the market before 2 Aug 2026 (S: law-firm summaries; one result noted the Commission explorer still showing pre-amendment text: **read the Official Journal wording**) | S (29 Nov) |
**Product rules (proposal):** (1) default `containsSyntheticMedia`/`is_aigc`/`is_ai_generated` **ON** for every published video that has Polly narration, generated music or realistic generated imagery (that is almost every VideoMK video); the owner may switch it off only with a visible explanation and the choice is recorded; never silently off. (2) Put a human-readable line in the description where the platform has no field. (3) **VideoMK-side work (flag for legal and the engine owner):** machine-readable marking of the output file (metadata and/or C2PA manifest) to satisfy Art. 50(2) for the VideoMK system itself; not in the repo today; the marketing module only forwards the label. (4) The deepfake test: stock photos and cartoon/whiteboard graphics are not deepfakes; a realistic presenter avatar or cloned person would be (not offered).

## 5. Music, stock and voice licences (flag for legal)
| Asset | Source | Issue |
|---|---|---|
| Music | procedural synth (own, licence-free, `docs/MUSIC.md`) and a curated **Lyria 3.5** catalogue (about USD 0.08/song) | **confirm Google's terms allow commercial publication of Lyria output and Content ID safety** (the doc itself says "check each licence's commercial terms"); synthetic music may need the AI label |
| Stock photos/clips | stock providers with credit lines on screen and in the description (`youtube_description`) | check each provider's licence for commercial social use, attribution, "no resale as standalone"; raw stock redistribution in exported packages is a separate open item (`OPEN_PROJECT_FORMAT_AND_EDITOR_DESIGN.md` 5.2/6.5) |
| Narration | Amazon Polly generative voices (owner rule: Polly only) | confirm AWS service terms for commercial use of synthesized speech and any disclosure duty; no voice cloning offered |
| Customer assets | uploaded to the library | customer warrants rights; a takedown flow for customer assets is **new** (`common/takedown.py` only covers generated clips and shows the record pattern); repeat-infringer policy |
| Fonts | Inter, Playfair Display, DejaVu, STIX, handwriting fonts | open licences, confirm for rendered video |

## 6. Brand safety and moderation
* Reuse VideoMK **intake/safety** unchanged: `S09` and the check inside `S11` (a safety stop stops the video, nothing charged; strikes per account: 3 blocks in 24 h pause creation for 24 h, 8 in 30 days hold for review, `docs/INTAKE_AND_SAFETY.md`). **A workspace account is one VideoMK account**, so one agency client's violations can pause every campaign of that workspace: use one workspace account per brand kit for Agency plans (open point D5).
* Module additions: forbidden terms/claims checker on the stored plan (deterministic, owner-supplied lists, no built-in word lists, per the "no name lists" rule); required disclaimers appended; regulated-category handling (health, finance, alcohol, gambling, politics, children): the owner declares the category when creating the brand kit; those campaigns default to `review_then_publish` and cannot use auto-publish without an extra confirmation.
* Moderation of what is published = the owner's responsibility under the Terms; the module keeps the audit trail.

## 7. Copyright and claims
Customers warrant rights to uploaded assets; generated content may still draw Content ID claims on music (low for synthetic music, not zero). Process: a takedown/notice address, a counter-notice path, a repeat-infringer policy, quick unpublish (kill switch) per video. Owner of the process: legal + support (flag).

## 8. Data protection
Controller/processor: customer = **controller** of campaign content and its audience data; VideoMK/Agilegency = **processor** for that content and **controller** for account, billing and security data (flag). Needs: a DPA with customers, a sub-processor list (AWS incl. Bedrock/Anthropic models, Google/YouTube and each connector platform, payment provider, email provider), transfer mechanism for US processing (QA is eu-west-1, prod us-west-2, Bedrock global profiles), DSAR and deletion process (`ARCHITECTURE.md` 9), breach process, privacy policy additions (YouTube API Services statement, Google permissions link, Limited Use wording, social-connection data categories), app-store forms if the apps ever surface this.

## 9. Terms for business customers (outline)
Acceptable use and prohibited content; rights warranty for assets and brand marks; the customer is responsible for approving content, for AI disclosure choices and for platform terms; no guarantee of reach/monetisation; SLA and credit rules (`BATCH_INFERENCE_AND_SLA.md` 6); fair-use limits; payment and refunds (credits non-refundable except failed videos, as today); data export and 30-day deletion window; liability cap and indemnity; termination.

## 10. Needs LEGAL review (numbered)
1. Music licences: Lyria output for commercial social publication; Content ID exposure.
2. Stock photo/clip licences for commercial campaigns and attribution wording.
3. Polly synthesized speech: commercial use and any disclosure obligation.
4. EU AI Act Art. 50(2) machine-readable marking of VideoMK output and 50(4) deepfake disclosure wording for deployers; the 2 Dec 2026 date for existing systems.
5. YouTube API Services Developer Policies and Terms: privacy policy text, 7-day deletion, 30-day re-verification, "user final control" of metadata; Limited Use wording.
6. Meta, TikTok, LinkedIn, X developer terms (automation, unoriginal-content rules) before each connector.
7. Controller/processor split, DPA, sub-processors, transfer mechanism, EU residency promise (geo vs global Bedrock profile).
8. Business Terms (liability, SLA credits, indemnity, rights warranty, regulated categories).
9. Takedown, counter-notice and repeat-infringer process.
10. Tax and billing entity for web payments (credits sold outside the stores).
11. Audit-log retention period (2 years proposed) against deletion rights.
12. Use of a payment/aggregator processor holding tokens (if D3 = aggregator).

## 11. Owner actions to start the clocks (same list as `docs/SOCIAL_PUBLISHING_RESEARCH.md` section 8, reduced to the MVP)
1. Google Cloud: enable YouTube Data API v3, create the **web OAuth client**, add `youtube.upload` (ask in the Verification Center whether it can join the in-flight verification), prepare a demo video of connect + upload, keep the consent screen in Production.
2. Privacy policy / Terms updates (section 8-9).
3. Decide D3 (platforms and aggregator); only then start TikTok app review, Meta Business Verification (UK company documents) and the LinkedIn product.
