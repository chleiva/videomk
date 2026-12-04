# Upgrade nudge and Android purchases runbook (R543, 4 Dec 2026)

Owner problem: Android prod-pointing test build 484800, Free plan. Picking more than 30 photos only said "you can only select 30 photos". No way to upgrade.
Owner rule: whenever a Free account hits ANY limit of a paid plan the app says plainly "You're on the Free plan. To <do this> you need to upgrade", names the lowest plan that unlocks it, and offers a button that opens the plans. Stripe is never offered inside the mobile apps. Credits are never related to minutes of video in this copy.

## 1. Why there was no way to upgrade (measured)

1. **The "only 30" wall was Android's own photo picker.** The app opened the system picker with `maxItems = room left` (30). The picker itself refuses the 31st tap with its own text; the app never sees it and cannot add a button. Fixed: on a plan whose number is below what a higher plan allows (`plan_max_photos` < `max_photos`) the picker is opened at its normal size, the first N are kept and the rest raise the nudge.
2. **`can_upgrade` is a hard-coded `False`** (`backend/lambdas/common/plans.py: PURCHASES_LIVE = False`). Every refusal and the quote say `can_upgrade: false`, and the Android "See plans" action on the Create limit line was drawn only when it was true. So no limit ever offered a way on.
3. **The only entry to plans was the Credits sheet row "Plans"**, drawn only when `purchases.google` is true AND `pay_api_base` is set (`PlansEntry.visible`). Both are off on prod, so even the Credits sheet had nothing.
4. Locked options (4K chip, lengths over the cap, watermark modes) were disabled and silent; a tap did nothing.

## 2. Audit: every limit and what the person saw before and sees now

| Limit | Server source | Before | Now |
|---|---|---|---|
| Photos and videos per video (picker, grid, My media picker, select all) | `plan_max_photos`, quote issue `plan_photos`, 403 `plan_photos` | system picker wall, or a 4 s note | nudge "use more than N photos and videos in one video" |
| Same, at Create (quote line) | quote `issues[]` | line with "See plans" only when `can_upgrade` | line always has Upgrade / See plans, opens the nudge |
| Same, 403 on send (`CreateStop.Plan`) | `plan_photos` | text, OK | text, OK, plus Upgrade / See plans |
| Video length over the plan | `lengths.locked`, 403 `plan_length` | disabled row with the plan tag | tap opens nudge "make videos longer than X" (menu and Video settings) |
| Resolution (4K) | `resolutions[].requires_plan`, 403 `plan_resolution` | disabled chip | tap opens nudge "make videos in 4K" (Options and Video settings) |
| Watermark modes (no watermark, custom) | `watermark.modes[].requires_plan` | disabled menu item | tap opens nudge |
| Premium looks | look option `requires_plan` | dimmed tile, nothing | tap on a plan-locked tile opens nudge |
| Video clips not on plan | `video_upload.requires_plan`, 403 `plan_video_upload` | a note | note plus nudge |
| Better dictation | `dictation.requires_plan` | small Pro line | the line is tappable, opens nudge |
| Free creation paused, used up, monthly cap, first-video budget | 403 `free_*`, `first_video_budget_spent` | server sentence, OK | server sentence plus Upgrade / See plans |
| Priority queue, storage, library video count, commercial use | `locked[]`, `library_videos_full`, storage meter | informational only | NOT yet wired to a tap (see section 8); kinds and sentences exist |

## 3. Design

* `core/UpgradeNudge.kt`: `LimitKind`, `UpgradeReason(kind, requiresPlan, number, text)`, `UpgradeNudge` (sentence, lowest-plan line, button label, mode), `UpgradeNudges` (one process-wide host state, like the undo bar).
* `ui/UpgradeNudgeUi.kt`: `UpgradeNudgeDialog`, `PlansInfoSheet` (read-only plans), `Nudge` helpers for call sites. Hosted once in `Root.kt`.
* The lowest plan is never hard-coded: the refusal's `requires_plan`, else the plan's own `locked[]` list (now parsed, with the `plans` catalog, in `PlanInfo`).
* **Gating (never a purchase that cannot complete).** The button says **Upgrade** and opens the buy sheet only when the server says `purchases.google: true` with `api_base` (stage switch). Inside the buy sheet the buy button is live only when Play returned prices for the products (`PlansPhase.Ready`); no Play, no prices, switch off: the sheet shows the honest line and the plans read-only. Otherwise the button says **See plans** and opens `PlansInfoSheet`: plan names and what each includes (server numbers), "Subscriptions are not available yet.", Terms, Privacy. No price, no Subscribe or Buy wording, no external link, nothing about Stripe.
* Play policy in the buy sheet (unchanged, already built R280): Play's own price, renewal sentence with cancel instructions, Manage subscription (Play page), Restore, Terms, Privacy.
* Strings: `values`, `-es`, `-ko`, `-ja` `strings_nudge.xml` (ko and ja machine translated like the rest, add to `docs/I18N_KO_JA_REVIEW.md` list). Test checks same keys and placeholders in all four, and that no nudge text mentions credits, Stripe or links.
* Tests: `UpgradeNudgeTest` (JVM). No UI (instrumented) test existed for plans; none added (no emulator run).

## 4. Purchase switches (read-only check 4 Dec 2026, SSM `/videomk/<stage>/plans/config`)

| | QA | Prod |
|---|---|---|
| `purchases_google_on` | absent (off) | absent (off) |
| `purchases_apple_on` | absent (off) | absent (off) |
| `purchases_web_on` | **true** | absent (off) |
| `pay_api_base` | `https://c32rxz4cne.execute-api.eu-west-1.amazonaws.com` | absent |
| pay stack | `videomk-qa-pay` deployed; secret `videomk/qa/pay/stripe` only (no `.../google`, no `.../apple`) | **`videomk-prod-pay` does not exist**; no `videomk/prod/pay/*` secrets |

So Android shows no plans and no buy path on either stage today. Nothing was flipped.

## 5. Android Play Billing on production only (Stripe web off, iOS off): runbook

Nothing below has been run. Prod and QA share AWS account 552357225438, region eu-west-1, profile `qa`. Prod changes need the owner's go (and `plans_admin.py` asks to type `prod`). Check `pgrep -fl 'cdk|deploy_'` is empty before any deploy.

**A. Deploy the prod pay stack** (Stripe stays dark: its routes answer 501 while `purchases_web_on` is off; the stripe secret is read at run time, so it need not exist):

```
cd backend
AWS_PROFILE=qa AWS_REGION=eu-west-1 npx --yes aws-cdk@latest diff   videomk-prod-pay --no-change-set -c stage=prod -c pay=1 -c payReturnOrigin=https://app.videomk.com -c payAlertEmail=hello@videomk.com
AWS_PROFILE=qa AWS_REGION=eu-west-1 npx --yes aws-cdk@latest deploy videomk-prod-pay --require-approval never -c stage=prod -c pay=1 -c payReturnOrigin=https://app.videomk.com -c payAlertEmail=hello@videomk.com
```
(Alert mail goes to the still unconfirmed topic route: confirm the SNS email first, see R389 1.7.) Note the outputs `PayApiUrl`, `GoogleWebhookUrl`, `GoogleSecretName` (`videomk/prod/pay/google`). Prod default is live mode for Stripe, which does nothing without the secret.

**B. Create the secret** `videomk/prod/pay/google` (owner supplies the key; I never see it). JSON as in PAYMENTS_SLICE2 section 5: `service_account` (whole JSON key), `package_name` `com.videomk.app`, `push_audience` (= the prod `GoogleWebhookUrl`), `push_email` (`videomk-pubsub-push@videomk-billing.iam.gserviceaccount.com`), `link_key` (40+ random characters, different from QA, never changed after launch: `openssl rand -hex 24`). Store with `aws secretsmanager create-secret --name videomk/prod/pay/google --secret-string file://<file> ` from a file outside the repo, then delete the file.

**C. Pub/Sub push subscription `play-rtdn-prod`** on topic `play-rtdn` (owner, Cloud Console, A7h), endpoint and audience = prod `GoogleWebhookUrl`. Then Play Console "Send test message" (A9).

**D. Point the main API at the pay stack, then flip, in this order** (only after products exist and a licence-tester run passed on QA):
```
python backend/scripts/plans_admin.py config set pay_api_base <prod PayApiUrl> --stage prod        # types 'prod'
python backend/scripts/plans_admin.py config set purchases_google_on true --stage prod             # types 'prod'
python backend/scripts/plans_admin.py config show --stage prod | grep -E 'purchases|pay_api_base'
```
Rollback: `config set purchases_google_on false --stage prod` (live within a minute, no deploy). `purchases_web_on` and `purchases_apple_on` stay absent. Because `pay_api_base` is set, `purchases.web` stays false only while `purchases_web_on` is off: do not set it.

**E. App**: the Billing library is already in the app (9.1.0). The production bundle needs no change for the switch: the app reads `purchases.google` from capabilities.

**Order that avoids a dead paywall**: A, B, C done and `GoogleTestMessage` counted, products active (section 6), QA licence-tester purchase verified (the QA stack has the same code), then D. If D is flipped before products exist the sheet shows "Can't load prices" with Try again and the plans read-only: honest, but a Google reviewer sees no price. So flip D only when products are active.

## 6. Owner checklist, ordered by dependency (PAYMENTS_SLICE2 section 5)

| Step | Item | State | Can be done by API? |
|---|---|---|---|
| 1 | A7a Google Cloud project `videomk-billing` | open (no key exists) | yes with gcloud, but needs the owner's Google login; click path below |
| 2 | A7b Enable Play Android Developer API and Cloud Pub/Sub API | open | gcloud `services enable` |
| 3 | A7c Topic `play-rtdn`, A7d Publisher role for `google-play-developer-notifications@system.gserviceaccount.com` | open | gcloud |
| 4 | A7e Service account `videomk-billing` + JSON key (goes straight into Secrets Manager) | open | gcloud (key creation), owner must do it |
| 5 | A7f, A7g push service account and token-creator role | open | gcloud |
| 6 | Deploy prod pay stack (A above); get `GoogleWebhookUrl` | open | yes (lead) |
| 7 | A7h push subscriptions `play-rtdn-qa` and `play-rtdn-prod` with audience = URL | open | gcloud |
| 8 | A8 invite `videomk-billing` service account in Play Console (View financial data, Manage orders and subscriptions) and link the project (Setup > API access) | open | **no**, Console only |
| 9 | A9 Monetization setup: topic `projects/videomk-billing/topics/play-rtdn`, Send test message, content "Subscriptions and all voided purchases" | open | **no**, Console only |
| 10 | Upload an app bundle that contains the Billing permission (the lead's next build) to a track | open (the lead builds) | fastlane (existing key) |
| 11 | A14 Products: subscriptions `videomk_pro`, `videomk_max`, base plans `monthly`, `yearly`, grace period on, account hold on, pause off, prices Pro USD 20 / 200, Max USD 100 / 1000 (Play lets you set local prices) | open | **probably no**: see below |
| 12 | A15 Licence testers (Settings > License testing) and an internal testing group | open | **no**, Console only |
| 13 | Data safety: add "Purchase history", update privacy text | open | no |
| 14 | Secret `videomk/<stage>/pay/google` (B above) | open | yes (lead) |
| 15 | Flip D | after all | yes (lead, owner go) |

**Can the existing service account create the products by API?** The key in the memory note (`play-publisher@propertyinventory-ai`, another Google project) was given "Release apps to testing tracks" only. Creating subscriptions needs the Play Developer API `monetization.subscriptions` calls and the Play Console permission to manage products and subscriptions on the app (a different permission), so with the permission it holds today the answer is no. I did not call any Play API (rule: do not touch the owner's Play Console). If the owner adds "Manage store presence" or the product/subscription permission for that account, products can be created with the API, but the first subscription in a new app still requires that an uploaded build declares the Billing permission, and prices per region and the tester list remain Console clicks. Plan on doing step 11 by hand.

**Click-by-click (owner)**
1. console.cloud.google.com > New project `videomk-billing`. APIs and services > Library > enable "Google Play Android Developer API" and "Cloud Pub/Sub API".
2. Pub/Sub > Topics > Create topic `play-rtdn`. Topic > Permissions > Add principal `google-play-developer-notifications@system.gserviceaccount.com` role Pub/Sub Publisher.
3. IAM > Service accounts > Create `videomk-billing` > Keys > Add key > JSON. Do not save it in the repo; give it to the lead to store in Secrets Manager. Create `videomk-pubsub-push` (no roles, no key); on it, grant `service-<project number>@gcp-sa-pubsub.iam.gserviceaccount.com` "Service Account Token Creator".
4. Pub/Sub > Subscriptions > Create `play-rtdn-prod`: topic `play-rtdn`, Delivery Push, endpoint = prod `GoogleWebhookUrl`, Enable authentication with `videomk-pubsub-push@videomk-billing.iam.gserviceaccount.com`, Audience = same URL.
5. play.google.com/console > Users and permissions > Invite new users > `videomk-billing@videomk-billing.iam.gserviceaccount.com` > app VideoMK > permissions "View financial data, orders and cancellation survey responses" and "Manage orders and subscriptions". Setup > API access: link project `videomk-billing`.
6. Monetize with Play > Monetization setup > Real-time developer notifications: topic `projects/videomk-billing/topics/play-rtdn`, content "Subscriptions and all voided purchases" > Send test message (expect success).
7. Monetize with Play > Products > Subscriptions > Create subscription: id `videomk_pro`, name Pro; add base plan id `monthly` (auto-renewing, 1 month, USD 20, grace period on, account hold on), base plan `yearly` (1 year, USD 200). Repeat `videomk_max` (USD 100 / 1000). Activate each base plan. No free trial or intro offers (the app sells base plans only).
8. Settings > License testing: add the owner's test Gmail accounts; Testing > Internal testing: add them to the tester list and opt in.
9. App content > Data safety: add "Purchase history" collected for app functionality; update the privacy page text.

## 7. What Google's reviewer will see, and the risk

* With switch D on and products active, any account that opens Credits > Plans (or taps Upgrade on a limit) reaches the Play plans sheet with Play prices, renewal terms with cancel instructions, Manage subscription, Restore, Terms, Privacy.
* **Risk: reviewer accounts on Max.** Max accounts on prod are not unlimited (the flag is ignored there), so the Credits sheet still shows the Plans row. But a Max plan set by `wallet_admin.py` has no Play subscription: the sheet's "current" is empty so it offers "Choose Pro / Choose Max", and the server may answer `plan_managed_elsewhere` ("Your plan was bought outside this app"). A Max reviewer also never meets a limit, so no nudge. Recommendation: give Google a **Free** review account (with its 2 welcome credits) and write in the app-access instructions: "Open Create, add more than 30 photos or choose 4K: an Upgrade prompt appears; Upgrade opens the plans with Play prices. Or Credits > Plans." Keep a Max account only for the owner's own tests. Purchases are not required for review; the reviewer must only be able to reach the paywall and see price, terms and cancel information.
* Wording check for review: no external payment link, no Stripe, no "buy outside" text anywhere in the app; "Subscriptions are not available yet." appears only where Play billing is off.
* If prod is flipped on with no product active in Play, Google sees an empty paywall: do not request production review before step 11 is done and a licence tester has bought on the internal track.

## 8. Left undone

* Taps for priority queue, storage meter, library video count and commercial-use notes (kinds and sentences exist; the call sites need design: these are informational today).
* Deck/document page limits (R408) are not plan limits today.
* `can_upgrade` stays a server constant (false). The app no longer depends on it. A later cleanup can derive it from the purchase switches; do not change it in the same release as the first prod purchase.
* Web and iOS: out of scope here. iOS list is in the hand-off report: no read-only plans view, `can_upgrade`-gated links, silent locked options, photo picker wall (PHPicker limit), `purchases.apple` off and no Apple products, and the same reviewer-account issue (Apple reviewer account must be Free-plan or show StoreKit paywall; guideline 3.1.2 needs terms and price visible).

## 9. Spend and safety

USD 0. Read-only AWS: SSM plans config, CloudFormation stack list and outputs, Secrets Manager names only. No Google, Apple or Stripe call. No purchase attempted.
