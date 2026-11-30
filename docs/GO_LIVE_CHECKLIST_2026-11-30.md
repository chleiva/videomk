# VideoMK: go-live readiness checklist

Started 30 Nov 2026. Owner: Christian. Kept by the lead; updated as items close.

**What "going to production" means here:** real customers can sign up on Android, iPhone and the web, make videos, and pay (Google Play Billing on Android, Apple in-app purchase on iPhone, Stripe on the web), on a production stage that is separate from QA.

**Rule for launch:** nothing charges real money until every item marked GATE is ticked and the owner says go.

Status marks: `[x]` done, `[~]` in progress, `[ ]` not started. Who: **O** = owner only, **L** = lead and agents.

---

## 0. Decisions already taken

- [x] Production is a new `prod` stage inside the AWS account that has the AI model access (today's QA account, eu-west-1). QA stays for testing. (The old production account has no model quota; AWS closed the requests.)
- [x] Payments by channel: web = Stripe, Android = Google Play Billing, iPhone = Apple in-app purchase. Stripe is never offered inside the mobile apps.
- [x] One Create flow, one video; long videos are understood internally (never called "summary" to the person).
- [x] Credit model approved: finer credits (10 = 1 old), public price list (1080p 10 per minute, 12 from minute 4; 4K 60 per minute; long videos watched 1 per minute; first 20 attachments free then 1 per 7), 10-second window after Create, cancel pays for work started.
- [x] Launch plan prices (to confirm, section 3): Pro USD 14.99 / 149.99, Max USD 39.99 / 399.99.

---

## 1. Product quality (QA must be solid first)

- [x] One Create flow on Android, iPhone and web (photos + videos together, no warnings, no questions).
- [x] Long videos from My media understood and cherry-picked (live check passed).
- [x] Many short clips + many photos mix (live check passed: 5 clips + 53 photos, length on target).
- [x] Cartoon style shows the person's photos and videos (live check passed; framing polish deployed, not yet re-checked live).
- [x] Lost-photos race fixed; too-long script repaired or trimmed; one automatic retry.
- [x] No dead-end cards; "Edit and send again" restores the draft; duplicate send fixed (Android).
- [x] Scene previews in Edit video (Android).
- [~] Time estimate honest (server live line; tuning deploying). **L**
- [ ] GATE: one full pass by the owner on a real phone of each platform with his own media: Create, long phone video, cartoon, edit, cancel, delete account. **O**
- [ ] iPhone and web: "Edit and send again" restore, duplicate guard, server time line, corrected Credits sheet (Android has them). **L**
- [ ] Whole phone videos on iPhone and web (Android has it). **L**
- [ ] Speech in a cartoon scene heard by a person (only checked from the timeline so far). **O/L**
- [ ] Known engine gaps accepted or fixed: whiteboard does not show photos on the board; speech gate can miss speech in loud noise; right-to-left languages unsupported. **O decides**

## 2. Money: credits, prices, usage

- [x] Server quote (one price, one time estimate) live on QA, used by Android and iPhone.
- [x] Credits ledger, receipts, usage API built and deployed on QA (switched off).
- [~] 10-second window, staged cancel, edit pricing, total-length rule for edits (server). **L**
- [ ] Apps: window card, "Why N credits?" sheet, cancel sheet, receipt, new Credits screen, Usage (Activity, Summary). Android, iPhone, web. **L**
- [ ] Public price list and calculator on the website. **L**
- [ ] Flip on the production stage from day one: `pricing_model v2`, `credit_scale 10`, `ledger_on`, `usage_api_on`, window and staged cancel on. **L**
- [ ] All texts that say "1 credit per minute" or "4K = 3x" replaced (apps, website, terms, store listings). **L**
- [ ] GATE: a paid test video on production shows the same number in the quote, the charge, the receipt and the usage page. **L**
- [ ] Cost alarms: per-video cap, daily ceilings (digest, clip analysis), monthly AWS budget alarm to the owner's email. **L**, email from **O**
- [ ] 4K cartoon render cost investigated (it is about 3 times slower than photo scenes). **L**

## 3. Payments

Design in progress (R266). Until it lands, treat this list as the minimum.

**Owner actions (start now):**
- [ ] Stripe: confirm the legal entity and country on the account; activate payments; decide tax registrations (VAT). **O**
- [ ] Stripe keys (restricted key + webhook signing secret) placed in a file on the Mac; tell the lead the path. Never in chat. **O**
- [ ] App Store Connect: Paid Apps agreement signed, banking and tax forms complete. **O**
- [ ] App Store Connect: in-app purchase key for server verification, sandbox tester accounts. **O**
- [ ] Play Console: payments profile (merchant account) set up; licence testers added. **O**
- [ ] Google Cloud: Pub/Sub topic for Play purchase notifications and access for the service account (the lead will give exact steps). **O**
- [ ] Confirm launch prices and whether to sell one-off credit packs. **O**

**Build (lead):**
- [ ] Product catalogue: stable product ids per store, mapped to plans and credits in one server table.
- [ ] One entitlement engine; server-side verification only (Apple signed transactions + server notifications; Play purchase tokens + real-time notifications; Stripe webhooks with signature checks).
- [ ] Subscriptions: renewals, grace, billing retry, cancel at period end, upgrade and downgrade, one active subscription per account across channels.
- [ ] Refunds, chargebacks, revocations: credits clawed back by a clear rule; abuse flags.
- [ ] Restore purchases (iPhone), manage-subscription links, receipts in Usage.
- [ ] Web checkout: Stripe Checkout, Customer Portal, Stripe Tax, the EU/UK withdrawal-right consent line.
- [ ] Daily reconciliation against each store; alarms on webhook failures; revenue report.
- [ ] Payments in their own stack (the main stack is near the 500-resource limit).
- [ ] GATE: sandbox end-to-end on each channel: buy, renew, cancel, refund, restore; credits and receipts correct.
- [ ] GATE: one real purchase on production per channel by the owner, refunded afterwards.

## 4. Production infrastructure

Plan in progress (R265).

- [~] Two stages coexist in one account without touching QA (stage-scoped names; proof by `cdk diff` that QA is unchanged). **L**
- [ ] Production stacks deployed: main, uploads, share, long video, digest, admin, payments. **L**
- [ ] Production settings: plans enforced, launch knobs, quotas, free-plan allowances, no unlimited accounts except named staff. **L**
- [ ] Data safety: point-in-time recovery on tables, buckets not auto-deleted, deletion protection, lifecycle rules, log retention. **L**
- [ ] Protection: rate limits and WAF on the API and website, throttling, abuse limits for free accounts. **L**
- [ ] Monitoring: alarms for errors, failed workflows, dead-letter queues, ledger failures, cost alerts; a simple status view. **L**
- [ ] Domains: app.videomk.com, login.videomk.com, share links, certificates; DNS records in the existing zone. **L**
- [ ] Sign-in providers repointed: Apple Services ID and Google OAuth redirect URIs for production. **O** (console access), steps from **L**
- [ ] Email sending for sign-up codes at production volume (sender identity, limits). **L**, approval from **O** if AWS asks
- [ ] App links: `apple-app-site-association` and `assetlinks.json` on the web domain. **L**
- [ ] Pre-flight script green (quotas, names, certificates, parameters, alarms). **L**
- [ ] GATE: scripted smoke test on production: sign up, make a 30-second video, quote, cancel, delete account.
- [ ] Rollback plan written and tried once. **L**
- [ ] Old production account: left as is until launch is stable, then retired. **L**

## 5. Security and privacy

- [ ] Exposed keys rotated (the ones flagged earlier). **O**
- [ ] Long-lived deploy key replaced by MFA-protected access. **O** with steps from **L**
- [ ] Admin console on production with MFA enforced server-side; a second emergency admin. **L/O**
- [ ] Biometric app lock (optional, off by default). **L** (can follow launch)
- [ ] Secrets only in the secret store; none in the repo, build files or chat. **L**
- [ ] Account deletion deletes everything on every stack (checked by test). **L**
- [ ] Safety: prompt, photo, clip and transcript checks on; zero-tolerance categories strike; own-clip rules as tuned on 30 Nov. **L**
- [ ] The three old evidence screenshots that show the owner's private video text: remove or keep. **O decides**
- [ ] Security review of the week's changes (roles, new routes, signed links). **L**

## 6. Legal texts (owner sign-off needed)

- [ ] Terms of service updated: credits, price list, 10-second window, cancel rule, refunds, subscriptions, AI-made content. **L drafts, O signs**
- [ ] Privacy policy matches real behaviour: what is stored and for how long (uploads 2 days, library until deleted, transient videos 7 days, digests 30 days), AI providers used, children in family media, deletion. **L drafts, O signs**
- [ ] Refund policy and subscription terms published. **L drafts, O signs**
- [ ] EULA choice for the App Store (Apple's standard or our own). **O**
- [ ] Company details, support email and support page. **O**
- [ ] Legal review by a professional (recommended before charging). **O**

## 7. iPhone: App Store

Audit done (R267, `docs/STORE_COMPLIANCE_AUDIT_2026-11-30.md`). **Verdict: the iPhone app cannot be submitted as it stands.** The codes E1 to E12 are the audit's fix list; Apple's rule number is in brackets.

**Must fix before submitting (all GATE):**
- [ ] E1. Production back end live and the release build pointed at it; an App Store build scheme; a reviewer account with real credits, written into the review notes. (2.1) **L**
- [ ] E2. Sign in with Apple live on production next to Google, or an email-only sign-in for iPhone. Today's test build is email only because both social switches are off on QA. (4.8) **L**, Apple Services ID and key from **O**
- [ ] E3. One-time consent screen that says photos, video frames, voice and prompts are sent to named AI providers, with a row in Settings and the consent stored on the server. (5.1.2) **L**
- [ ] E4. "Report this video" inside the app. (1.2; Google Play asks for the same) **L**
- [ ] E5. Privacy manifest completed (required-reason entries and collected data types); check with Xcode's privacy report. **L**
- [ ] E6. Privacy policy and terms corrected to match real behaviour: all AI providers named, audio is sent for dictation and video sound, how sharing works, what is stored and for how long. (5.1.1) **L drafts, O signs**
- [ ] E7. Custom rating prompt replaced by Apple's standard review request. (5.6.1) **L**
- [ ] E8. "Coming soon" chips, the "Beta" label and test-account lines removed from release builds (both apps). (2.1) **L**
- [ ] E9. In-app purchase with StoreKit: bought credits never expire, Restore Purchases, no mention of buying on the web, plan credits described as an included allowance. (3.1.1) **L**, follows the payments design
- [ ] E10. iPhone only for version 1.0 (no iPad build, no iPad screenshots). Lead's recommendation; say if you want iPad. (2.4.1) **L**
- [ ] E11. Age rating answers recorded; position on age checks for the US states that now require them; terms say 16+. (5.1.4) **L** prepares, **O** confirms

**Submission package:**
- [ ] App Privacy ("nutrition label") answers entered from the audit's table. **L** prepares, **O** confirms
- [ ] Permission texts specific and true (photos, microphone, speech, notifications). **L**
- [ ] Account deletion in the app, easy to find (exists; verify on the release build). **L**
- [ ] Review notes (draft is in the audit, section D1), screenshots, description, keywords, support URL, privacy URL. **L** prepares, **O** approves
- [ ] Built with the required Xcode and SDK; export compliance answered. **L**
- [ ] Written no-training and retention terms from the AI providers on file. **O**
- [ ] GATE: release build tested on a real iPhone; VoiceOver pass. **O/L**
- [ ] Submit for review. **O** presses submit (or tells the lead to)

## 8. Android: Google Play

Audit done (R267). Passing today: target API level, photo picker without broad media permissions, in-app account deletion.

- [ ] In-app reporting of AI-made content (same work as E4). GATE. **L**
- [ ] Play Billing at library version 8 or later. GATE. **L**
- [ ] Position on credits bought on one platform and spent on another (Play limits virtual currency to the app it was bought in). **L** proposes in the payments design, **O** decides
- [ ] E12. Data safety form redone: audio is collected (dictation), two background upload services exist, location counts as precise. The earlier draft is wrong. **L** prepares, **O** confirms
- [ ] Foreground-service declaration in Play Console, with the short demo video. **L** prepares, **O** uploads
- [ ] Content rating, ads declaration, app access instructions for review. **L** prepares, **O** confirms
- [ ] Developer account type checked: personal accounts created after 13 Nov 2023 need a 12-tester, 14-day closed test before production. **O**
- [ ] Account deletion web page (Play requires a URL). **L**
- [ ] "Coming soon" and test-account lines removed (part of E8). **L**
- [ ] Release build points at production; no debug hooks. **L**
- [ ] Store listing: texts, screenshots, feature graphic. **L** prepares, **O** approves
- [ ] GATE: release build tested on a real Android phone; TalkBack pass. **O/L**
- [ ] Staged rollout to production (start at a small percentage). **L** on the owner's go

## 9. Web

- [ ] New Create and all later fixes deployed to the production website. **L**
- [ ] Plans page, checkout, customer portal, usage page. **L**
- [ ] Price list and calculator page. **L**
- [ ] Terms, privacy, refund, account-deletion pages live. **L**
- [ ] Real-server test of web uploads (1 GB video, 20-minute video), quote and price-change handling. **L**

## 10. Notifications

- [ ] Firebase project and Apple push key provided (file on the Mac, never in chat). **O**
- [ ] "Your video is ready" push on Android and iPhone; opt-in handled per store rules. **L**

## 11. Launch day and after

- [ ] Go/no-go review of every GATE in this file. **O + L**
- [ ] Order: production stacks, smoke test, DNS, web, Android staged rollout, iPhone release after approval.
- [ ] First 48 hours: watch errors, failed videos, cost per video, payments webhooks, refunds; a named person on call. **L**
- [ ] Support inbox watched; reply templates for refunds and failed videos. **O**
- [ ] First weekly review: cost against credits, margins by plan, rates review. **O + L**
- [ ] Marketing module (VideoMK Pulse) and platform registrations continue separately. **O**

---

## What the owner should do first

1. Stripe: entity, country, activate payments; put the keys in a file on the Mac.
2. App Store Connect: Paid Apps agreement, banking, tax.
3. Play Console: payments profile.
4. Confirm launch prices and whether to sell credit packs.
5. Rotate the exposed keys.
6. Test the current Android build with your own media and say what is still wrong.

## Where the details live

| Topic | Document |
|---|---|
| Production stage | `docs/PRODUCTION_STAGE_PLAN_2026-11-30.md` (in progress) |
| Payments | `docs/PAYMENTS_DESIGN_2026-11-30.md` (in progress) |
| Store compliance | `docs/STORE_COMPLIANCE_AUDIT_2026-11-30.md` |
| Credits and prices | `docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md`, `docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md` |
| Usage screens | `docs/USAGE_AND_CREDITS_SCREEN_DESIGN_2026-11-30.md` |
| Create experience | `docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md` |
| Sign-in security | `docs/AUTH_BIOMETRICS_MFA_DESIGN_2026-11-30.md` |
| All requests | `docs/REQUIREMENTS_TRACKER.csv` |
