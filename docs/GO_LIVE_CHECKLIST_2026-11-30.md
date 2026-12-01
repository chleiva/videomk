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
- [x] Launch plan prices (to confirm, section 3): Pro USD 20.00 / 200.00, Max USD 100.00 / 1000.00 (200 credits a month). Max credit price is below Pro (Max 100 / 200 = 0.50 against Pro 20 / 30 = 0.667, 25 percent lower; owner, 1 Dec 2026: Pro 20 / Max 100 with 200 credits).

---

## 1. Product quality (QA must be solid first)

- [x] One Create flow on Android, iPhone and web (photos + videos together, no warnings, no questions).
- [x] Long videos from My media understood and cherry-picked (live check passed).
- [x] Many short clips + many photos mix (live check passed: 5 clips + 53 photos, length on target).
- [x] Cartoon style shows the person's photos and videos (live check passed; framing polish deployed, not yet re-checked live).
- [x] Lost-photos race fixed; too-long script repaired or trimmed; one automatic retry.
- [x] No dead-end cards; "Edit and send again" restores the draft; duplicate send fixed (Android).
- [x] Scene previews in Edit video (Android).
- [x] Time estimate honest (server live line, tuning live on QA). **L**
- [~] Library search works (R273). Cause: photos arrive without place data, so place words matched nothing and the whole timeline came back. Fixed on the server and checked live on QA; Android search states fixed in build 480265. Left: owner re-tests on his own library; decide how to get place data on Android (test the media-location permission on picked photos). **L/O**
- [~] More than 100 files per add on Android (R272): "Choose many at once" with no limit, bounded batches, restart-safe queue; in build 480265, tested with 2,000 fake files, not yet on a phone. Daily caps stay (2,000 photos, 1,000 videos per account) and the shared video-analysis budget is USD 5 a day. iPhone and web not yet hardened for very large adds. **L/O**
- [~] Cartoon labelled Experimental on every client, removable from the server (R275), seen on an Android emulator. Owner decisions of 30 Nov built: one goodwill refund per account for a Cartoon video (R277; on for QA, checked live: 1 credit back, second call gives nothing more) and Auto offers Cartoon only when the request asks for it (R278, live on QA). Terms section drafted on `legal-drafts`. Left: owner tries it on his phone; lawyer question on the label.
- [~] Cartoon scenes with the person's media: flags fixed (R274); four layouts on the review board for the owner's choice (lead recommends A, hero stage; about 2.5 days to build). **O** chooses
- [ ] GATE: one full pass by the owner on a real phone of each platform with his own media: Create, long phone video, cartoon, edit, cancel, delete account. **O**
- [ ] iPhone and web: "Edit and send again" restore, duplicate guard, server time line, corrected Credits sheet (Android has them). **L**
- [ ] Whole phone videos on iPhone and web (Android has it). **L**
- [ ] Speech in a cartoon scene heard by a person (only checked from the timeline so far). **O/L**
- [ ] Known engine gaps accepted or fixed: whiteboard does not show photos on the board; speech gate can miss speech in loud noise; right-to-left languages unsupported. **O decides**

## 2. Money: credits, prices, usage

- [x] Server quote (one price, one time estimate) live on QA, used by Android and iPhone.
- [x] Credits ledger, receipts, usage API built and deployed on QA (switched off).
- [x] 10-second window, staged cancel, edit pricing, total-length rule for edits: server built and on QA, switched off (R264, `docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md`). 4K is 60 credits a minute in the new price model. **L**
- [ ] One live check on QA of the window and a mid-way cancel (2 short videos, under USD 0.50). **L**
- [ ] Apps: window card, "Why N credits?" sheet, cancel sheet, receipt, new Credits screen, Usage (Activity, Summary). Android, iPhone, web. **L**
- [ ] Public price list and calculator on the website. **L**
- [ ] Flip on the production stage from day one: `pricing_model v2`, `credit_scale 10`, `ledger_on`, `usage_api_on`, window and staged cancel on. **L**
- [ ] All texts that say "1 credit per minute" or "4K = 3x" replaced (apps, website, terms, store listings). **L**
- [ ] GATE: a paid test video on production shows the same number in the quote, the charge, the receipt and the usage page. **L**
- [ ] Cost alarms: per-video cap, daily ceilings (digest, clip analysis), monthly AWS budget alarm to the owner's email. **L**, email from **O**
- [ ] 4K cartoon render cost investigated (it is about 3 times slower than photo scenes). **L**

## 3. Payments

Design done (R266, `docs/PAYMENTS_DESIGN_2026-11-30.md`); nothing built yet. One entitlement engine in its own stack, fed by Stripe (web), Google Play Billing (Android) and Apple StoreKit 2 (iPhone). The server verifies every purchase with the store.

**What exists today:** plans, weekly plan credits, paid-credit grants and the ledger on the server. **What does not:** any store code in the apps, web checkout, payment secrets, refund claw-back.

**Launch catalogue (lead's decisions, say if you disagree):**
- Plans: Pro USD 20.00 a month / 200.00 a year (300 credits a month); Max USD 100.00 / 1000.00 (2,000 credits a month). UK and EU prices set by hand (Pro GBP 17.99 / EUR 20, Max GBP 86.99 / EUR 100), other countries converted by each store.
- No free trial at launch; the free plan is the trial.
- Credit packs not in the first release; one step later on all three channels together (200 credits USD 9.99, 450 credits USD 19.99, never expire).
- Order: web and Android first, iPhone when its part is done and review passes.
- Money kept after store fees: Apple and Google subscriptions 85 %, Google one-off products 75 %.

**Owner actions, in this order (long waits first; A-numbers are the design's):**
- [ ] A1. Confirm which company sells on all three channels (Agilegency Ltd?) and its country. **O**
- [ ] A2. Apple: sign the Paid Apps agreement (only the account holder can). **O**
- [ ] A3. Apple: banking and tax forms; apply to the Small Business Program (15 % fee instead of 30 %). **O**
- [ ] A4. Google: payments profile linked to the Play developer account. **O**
- [ ] A5. Stripe: activate the account for that company; apply for Managed Payments (Stripe then collects and files VAT and sales tax for us). **O**
- [ ] A6. Only if Managed Payments is refused: tax registrations with the accountant, then Stripe Tax. **O**
- [ ] A7. Google Cloud: a new project for billing with a notifications topic and its own service account (not the upload account, which belongs to another business's project). Lead gives exact steps. **O**
- [ ] A8, A9. Play Console: invite that service account with order and subscription rights; set the notifications topic. **O**
- [ ] A10. Apple: create the In-App Purchase key (file on the Mac, never in chat). **O**
- [ ] A16. Stripe: restricted keys in a file on the Mac; tell the lead the path. **O**
- [ ] A18. Legal sign-off: terms, privacy, refund and withdrawal text; one lawyer read before the first live charge (an EU court ruling of July 2026 narrows the usual waiver). **O**

**Build (lead), in slices:**
- [~] Slice 1 (R279, `docs/PAYMENTS_SLICE1_2026-11-30.md`): BUILT and merged, all switches off. Entitlement engine (idempotent, claw-back on refund and dispute, 14-day withdrawal), the `videomk-<stage>-pay` stack (46 resources, none in the main stack; signed webhook receiver, queue, worker, checkout, portal and withdrawal routes, daily reconciliation, 10 alarms), web plans page with the two consent boxes (shown only when the server says web purchases are on). 293 server tests pass. Left: deploy dark on QA (in progress); owner's Stripe test keys; sandbox run (section 6 of the slice doc); real vitest run of the web tests; Terms and Privacy still say purchases are unavailable and must change before the web switch goes on; cancelling a Stripe subscription on account deletion; revenue report.
- [~] Slice 2: Google Play (R280, `docs/PAYMENTS_SLICE2_2026-11-30.md`): BUILT and merged, switch off. Server adapter, verify and restore routes, notification receiver, reconciliation (pay stack, on QA); Android plans sheet and the real Play Billing 9.1.0 gateway (build 480377 on Play internal). No purchase has run on a device. Left: the owner's Google Cloud project and Play Console steps (section 5 of the slice doc), the secret, products, then the licence-tester script (section 8).
- [~] Slice 3: Apple (R282, `docs/PAYMENTS_SLICE3_2026-11-30.md`): BUILT and merged, switch off. Server adapter with JWS and certificate-chain verification (pinned Apple root, `cryptography` layer), verify and restore routes, notification receiver (pay stack behind `payApple`); iPhone StoreKit 2 gateway, plans sheet with Apple's subscription disclosure, Restore Purchases, manage and refund sheets. Never run against Apple: field names and certificate details are unverified until the first sandbox notification. Left: owner steps A2, A3, A10 to A13 (section 6 of the slice doc), the secret, then the 14-step sandbox script.
- [ ] Slice 4: credit packs on all three channels. About 4 to 6 days.
- [ ] Slice 5: hardening and revenue report.
- [x] Before any of it: the link in the Android app that opened the website's storage page is removed (it steered people to pay outside Google Play); storage-full messages no longer mention a larger plan. **L**
- [ ] No app ever names another way to pay; an automatic check over the three code bases enforces it.
- [ ] Products created in each store (lead, through the store APIs once the keys and rights exist); sandbox and licence testers.

**Gates:**
- [ ] GATE: every sandbox scenario passes on QA for the channel (buy, renew, upgrade, cancel, failed payment, refund, restore); reconciliation shows zero mismatches over 3 days.
- [ ] GATE: production deployed with all purchase switches off; one channel switched on at a time.
- [ ] GATE: one real purchase on production per channel with the owner's own card: credits and plan appear, refund removes them.

## 4. Production infrastructure

Plan and code done (R265, `docs/PRODUCTION_STAGE_PLAN_2026-11-30.md`); nothing deployed yet. Production is a second stage in the same AWS account as QA (eu-west-1, Ireland). Every production name carries the stage, QA keeps its names, and tests prove QA is untouched.

**Done:**
- [x] Two stages coexist in one account: 40 functions, 2 workflows, the API, metric namespaces and transcription job names are stage-scoped for production; QA is byte-for-byte the same apart from code updates.
- [x] Launch settings live in one file (`stages.json`), one deploy script (`deploy_prod.sh`), a pre-flight check (`prod_preflight.py`) and a smoke test (`prod_smoke.py`).
- [x] Data safety, alarms, budgets and protection are in the production stacks (guard stack).
- [~] Lambda concurrency raised from 400 to 1,000 (requested 30 Nov; each video uses up to 32 at once, so 400 fits only about 6 videos across both stages). **L**

**Owner actions:**
- [ ] Add the production sign-in address to the existing Google sign-in client and Apple Services ID (add, do not replace; the lead gives the exact line). **O**
- [ ] Ask AWS for email "production access" in eu-west-1 (today the account can only send 200 emails a day to verified addresses, so sign-up codes would fail). **O** approves, **L** can file the request
- [ ] Give the address for alerts, budget warnings and feedback mail. **O**
- [ ] Switch on the cost tags `project` and `stage` in AWS Billing (else the production budget alarm counts nothing). **O**, or **L** if the billing console allows
- [ ] Monthly budget alarm amount (first guess USD 400 for both stages). **O**

**Lead, in this order (the runbook has the exact commands):**
- [~] Pre-flight green. 30 Nov 13:35Z: the three certificates (backend, login, share) are requested in the new account and their validation records are in DNS; the email sender identity is created with its DKIM records in DNS (both wait for AWS to confirm). Still failing: the alert address (owner) and email production access (needs the owner's yes, then a request to AWS).
- [ ] Certificates for the API, sign-in and share addresses; email sender identity; their DNS records in the existing zone.
- [ ] Deploy production stacks: main, uploads, share, long video, digest, admin, guard (payments stack comes with the payments work). Main is at 490 of 500 resources (486 plus 4 for the consent routes), so payments and Apple sign-in revocation go in sibling stacks.
- [ ] Production settings: credits x10 from the first account (no migration needed), new price model, ledger and usage on, launch allowances.
- [ ] Device proof for free credits off at launch (no released app sends it yet); the other abuse limits stay on. Lead's decision; on again when the apps send it.
- [ ] Features only proven on QA (whiteboard, presenters, the 9 extra languages) stay off in production until cleared. **O decides** which to open
- [ ] GATE: smoke test on production: dry run (free), then one real run (about USD 0.30 to 0.50): sign up, 30-second video, quote, cancel, delete account.
- [ ] DNS switch to the new stage (sign-in address is down about 20 to 30 minutes; nobody uses it today).
- [ ] Web app rebuilt against production; iPhone and Android production builds.
- [ ] Rollback tried once (redeploy previous commit, kill switches, DNS back).
- [ ] Old production account: 6 test users and 4 videos, not migrated; retired after 30 clean days.
- [ ] Both stages share the AI model quota per minute: no QA load tests during launch windows.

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
- [ ] AWS "AI services opt-out" policy switched on for the organisation. It is off today, so AWS may use narration text and video sound sent to its speech services to improve them; the privacy policy cannot say "not used for training" until this is on. **O** approves, **L** can apply
- [ ] Media library never stores the same file twice (owner request 30 Nov, R271, in progress); one-time cleanup of existing duplicates after a dry run. **L**

## 6. Legal texts (owner sign-off needed)

- [x] Terms of service PUBLISHED 1 Dec 2026 (R310, owner decision) at videomk.com/terms, English and Spanish, corrected to what the service does today: 1 credit a minute, 4K 3 credits, cancel returns the credits, edits free, plans not on sale yet, experimental credits back once (`docs/LEGAL_PUBLISHED_2026-12-01.md`). The 10-second window, the staged cancel and the x10 price list are NOT in the published text because they are not switched on; put them back when they are. Lawyer read still open. **O**
- [x] (PUBLISHED 1 Dec 2026, R310, videomk.com/privacy; no name collected, place only with the Settings switch, videos read at first use; changelog `docs/LEGAL_PUBLISHED_2026-12-01.md`) Privacy policy matches real behaviour: what is stored and for how long (uploads 2 days, library until deleted, transient videos 7 days, digests 30 days), AI providers used, children in family media, deletion. **L drafts, O signs**
- [~] Refund policy page PUBLISHED 1 Dec 2026 (R310, videomk.com/refunds, says purchases are not on sale yet); subscription terms (purchase-screen strings) drafted, not used until purchases are built. **O signs**
- [ ] EULA choice for the App Store (Apple's standard or our own). **O**
- [ ] Company details, support email and support page. **O**
- [ ] Legal review by a professional (recommended before charging). **O**

## 7. iPhone: App Store

**Store submission package (R281):** `docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md` has every answer and text for App Store Connect and Play Console, checked against the code. Findings that must be fixed before submitting: the published privacy policy still says audio is never received and does not name OpenAI (the corrected text waits on `legal-drafts`); the iPhone Release build has no production address and no App Store scheme (E1); the production stage does not yet switch on Whiteboard, Cartoon and presenter characters, which the listing shows (lead decision: production gets the same looks as QA, Cartoon labelled Experimental; to do at bring-up, with the catalog copied); the emulator screenshots are drafts only (wrong ratio for Play). Location: Coarse on Apple's label (checked against Apple's definition), Precise on Google's form.

Audit done (R267, `docs/STORE_COMPLIANCE_AUDIT_2026-11-30.md`). **Verdict: the iPhone app cannot be submitted as it stands.** The codes E1 to E12 are the audit's fix list; Apple's rule number is in brackets.

**Must fix before submitting (all GATE):**
- [ ] E1. Production back end live and the release build pointed at it; an App Store build scheme; a reviewer account with real credits, written into the review notes. (2.1) **L**
- [ ] E2. Sign in with Apple live on production next to Google, or an email-only sign-in for iPhone. Today's test build is email only because both social switches are off on QA. (4.8) **L**, Apple Services ID and key from **O**
- [~] E3. One-time consent screen that says photos, video frames, voice and prompts are sent to named AI providers, with a row in Settings and the consent stored on the server. (5.1.2) **L**. Built for server, iPhone, Android and web (R269); seen on an Android emulator and in web screenshots; server live on QA with the switch off. Left: publish the web, switch on only after app builds with the sheet are in use, owner reads the sheet text.
- [~] E4. "Report this video" inside the app. (1.2; Google Play asks for the same) **L**. Built in both apps, on the web and on the public share page (R269); reports arrive first in the daily feedback email. Left: one report sent end to end on QA.
- [~] E5. Privacy manifest completed (required-reason entries and collected data types). Built and compiled; still to check with Xcode's privacy report on the store archive. **L**
- [x] E6. (published 1 Dec 2026, R310; lawyer read open) Privacy policy and terms corrected to match real behaviour: all AI providers named, audio is sent for dictation and video sound, how sharing works, what is stored and for how long. (5.1.1) **L drafts, O signs**
- [x] E7. Custom rating prompt replaced by Apple's standard review request (and Google's on Android). (5.6.1) **L**
- [x] E8. "Coming soon" chips, the "Beta" label and test-account lines removed from release builds (both apps). (2.1) **L**
- [ ] E9. In-app purchase with StoreKit: bought credits never expire, Restore Purchases, no mention of buying on the web, plan credits described as an included allowance. (3.1.1) **L**, follows the payments design
- [x] E10. iPhone only for version 1.0 (no iPad build, no iPad screenshots). Lead's decision; say if you want iPad. (2.4.1) **L**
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

- [~] In-app reporting of AI-made content (same work as E4). GATE. **L**. Built (R269); screen check left.
- [ ] Play Billing at library version 8 or later. GATE. **L**
- [ ] Position on credits bought on one platform and spent on another (Play limits virtual currency to the app it was bought in). **L** proposes in the payments design, **O** decides
- [ ] E12. Data safety form redone: audio is collected (dictation), two background upload services exist, location counts as precise. The earlier draft is wrong. **L** prepares, **O** confirms
- [ ] Foreground-service declaration in Play Console, with the short demo video. **L** prepares, **O** uploads
- [ ] Content rating, ads declaration, app access instructions for review. **L** prepares, **O** confirms
- [ ] Developer account type checked: personal accounts created after 13 Nov 2023 need a 12-tester, 14-day closed test before production. **O**
- [x] Account deletion web page (Play requires a URL): https://videomk.com/delete-account live in English and Spanish (R310, 1 Dec 2026); deletion from the live web app checked with a throwaway account. **L**
- [x] "Coming soon" and test-account lines removed (part of E8). **L**
- [ ] Release build points at production; no debug hooks. **L**
- [ ] Store listing: texts, screenshots, feature graphic. **L** prepares, **O** approves
- [ ] GATE: release build tested on a real Android phone; TalkBack pass. **O/L**
- [ ] Staged rollout to production (start at a small percentage). **L** on the owner's go

## 9. Web

- [x] New Create and all later fixes deployed to the live websites, 1 Dec 2026 (R310): videomk.com and app.videomk.com built from `main` and pointed at the qa stage (the live environment by the owner's decision); `docs/WEB_LIVE_2026-12-01.md`. To redo when a separate production stage exists. **L**
- [ ] Plans page, checkout, customer portal, usage page. **L**
- [ ] Price list and calculator page. **L**
- [x] Terms, privacy, refund, account-deletion pages live (R310, 1 Dec 2026, English and Spanish, dated 1 December 2026). **L**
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

1. Confirm the selling company and country (one answer unlocks Stripe, Apple and Google setup).
2. App Store Connect: Paid Apps agreement, banking, tax, Small Business Program.
3. Play Console: payments profile; check whether the account is a personal one created after 13 Nov 2023 (it would need a 12-tester, 14-day closed test).
4. Stripe: activate the account, apply for Managed Payments, put restricted keys in a file on the Mac.
5. Apple: Sign in with Apple Services ID and key, and the In-App Purchase key (files on the Mac).
6. Book one lawyer read of the terms, privacy and refund texts (drafts come from the lead).
7. Rotate the exposed keys.
8. Test the current Android build with your own media and say what is still wrong.

## Where the details live

| Topic | Document |
|---|---|
| Production stage | `docs/PRODUCTION_STAGE_PLAN_2026-11-30.md` |
| Payments | `docs/PAYMENTS_DESIGN_2026-11-30.md` |
| Store compliance | `docs/STORE_COMPLIANCE_AUDIT_2026-11-30.md` |
| Credits and prices | `docs/CREDIT_CALCULATOR_DESIGN_2026-11-30.md`, `docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md` |
| Usage screens | `docs/USAGE_AND_CREDITS_SCREEN_DESIGN_2026-11-30.md` |
| Create experience | `docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md` |
| Sign-in security | `docs/AUTH_BIOMETRICS_MFA_DESIGN_2026-11-30.md` |
| All requests | `docs/REQUIREMENTS_TRACKER.csv` |
