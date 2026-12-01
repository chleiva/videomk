# Payments: web (Stripe), Android (Google Play Billing), iOS (Apple in-app purchase), one wallet (R266, design, 30 Nov 2026)

**Status: DESIGN DONE, NOT BUILT.** Design plus a read-only audit of the repo. No code, no deploy, no store or Stripe call that creates anything, no secret read or printed. Spend **USD 0.00**. Branch `payments-design` (from `978617cf`). Every external rule below was read on **30 Nov 2026** from the URL given next to it (section 9 lists them all and what I could NOT verify). Labels: **R** read in the repo, **W** read on the web today, **M** from memory or a secondary source, to be verified before it is relied on.

**Owner words (30 Nov 2026):** "I want to go to production. I want to connect everything to Stripe, start charging in production... For the Android app, launch it in production with in-app purchases. For iOS we have to make sure it's 100% compliant with what Apple review expects, because I have had many apps rejected by Apple recently."

## 0. Recommendation (read this first)

Build **one entitlement engine** in its own sibling stack `videomk-<stage>-pay` and let three thin adapters feed it: **Stripe Checkout + Billing** on the web, **Google Play Billing Library 9.1.0** on Android, **StoreKit 2** on iOS. The server is the only source of truth: the apps send a signed transaction (Apple JWS) or a purchase token (Google), the server verifies it with the store, and a store webhook (App Store Server Notifications V2, Play real-time developer notifications over Pub/Sub, Stripe webhooks) keeps renewals, refunds and grace in sync; a daily reconciliation compares our records with each store. The repo already holds the hard half: the entitlements record, the weekly plan-credit release, the idempotent `grant_paid`, the ledger, `revoke_plan_credits`; what is missing is every line that talks to a store or to Stripe, all three client purchase flows, and the catalogue table. **Order for the soonest revenue with the least review risk:** engine plus Stripe web first (no store review; it proves the engine and the refund rules on real money), then Google Play (Android production is quick to review and is the owner's first ask), then Apple last because it carries the review risk and the owner wants it flawless; start the long-lead owner paperwork for all three **today** (Apple Paid Apps agreement and banking, Play payments profile, Stripe activation: these take days and nobody can speed them up). **Launch with subscriptions only** (Pro and Max, monthly and yearly, no trial); add **two credit packs** one slice later on all three channels at once, because Apple lets credits bought elsewhere be used in the iOS app only if the same items are also sold by in-app purchase there (3.1.3(b)). In the apps: **no link, no mention, no price comparison with the web**; that is the position that cannot be rejected, and the US link-out exception is in court and moving (section 3.7). One hard gate sits outside payments: **prod Bedrock quotas are 0** (memory `prod-readiness-2026-11-29`), so prod cannot render a paid video; nothing may charge in production until that is fixed.

### Questions for the owner (6, each with my recommendation)

| # | Question | Recommendation |
|---|---|---|
| Q1 | Which legal entity sells (the proposal says Agilegency; country?), and should the web use **Stripe Managed Payments** (Stripe is merchant of record: it collects and files sales tax and VAT in 80+ countries, handles disputes and withdrawal cooling-off) or **Stripe Tax** (we remain the seller and must register for VAT and sales tax ourselves)? Managed Payments needs an eligibility review, the seller in a supported country (GB, US, most of the EU qualify) and shows "Sold through Link" on receipts; its fee is not published on the pages I read. | One entity on all three channels. **Apply for Managed Payments now** (it removes UK VAT, EU OSS and US state registrations from the launch path); keep Stripe Tax plus accountant registrations as the fallback if Stripe declines. |
| Q2 | Sell credit packs at launch? You declined packs on 27 Nov (PLANS_PROPOSAL 5.3). | **Not in the first release, yes one slice later**: two packs, 200 credits for $9.99 and 450 for $19.99 (never expire), on web, Android and iOS together. Reason: running out mid-month is the best buying moment, and packs earn more per credit than Max yearly (section 2.3). |
| Q3 | Prices and trial: keep the approved plan prices (Pro 20.00 / 200.00, Max 100.00 / 1000.00 USD (owner 1 Dec 2026; Max credit price is below Pro (Max 100 / 200 = 0.50 against Pro 20 / 30 = 0.667, 25 percent lower; owner, 1 Dec 2026: Pro 20 / Max 100 with 200 credits).), UK and EU as in the proposal) and **no free trial or intro price** at launch? | Yes to both. The free plan is the trial; an intro offer adds a review surface (disclosure rules on both stores) and costs up to 4.50 or 18 USD of credits per person. Revisit with 30 days of data. |
| Q4 | Refund and withdrawal policy for the web and for abuse (section 5.3): 14-day full refund of unused credits on the web in every country as goodwill, withdrawal waiver wording at checkout, strikes for refund-after-use. | Approve the text in 5.3 and have one lawyer read it before the first live charge (a July 2026 EU court ruling narrows the digital-content waiver, 5.3). |
| Q5 | Order: Android and web production first, iOS submission when its slice is done (about 3 to 4 weeks after Android)? | Yes. Do not hold Android and web for Apple. |
| Q6 | Regional prices: set UK and EU prices by hand as in the proposal (Pro 17.99 GBP / 20 EUR, Max 86.99 / 100), or let each store convert the USD price? | By hand for GBP and EUR, auto-convert elsewhere at launch; Max yearly in the EU leaves only about 7 % margin at p90 cost, so do not discount it further. Enroll in Apple's **Small Business Program** (15 %) before the first sale. |

## 1. What exists today (audit, read-only)

**Verdict: the server half is a well-built ledger-and-entitlement foundation with four routes that answer 501; the store half (verification, webhooks, billing client code, paywall, checkout) does not exist anywhere.** `PURCHASES_LIVE = False` makes every client say `can_upgrade: false`.

| Area | What | Where (file:line) | State |
|---|---|---|---|
| API | `POST /users/{user_id}/purchases/{store}` (Cognito) and `POST /purchases/webhooks/{store}` (public), store = apple, google (user route) and apple, google, web (webhook) | route creation `backend/plans_feature.py:103,105`; handler `backend/lambdas/plans_api.py:39-62`, `not_built()` at `:35-36` answers **501 `purchases_unavailable`** | **STUB** (contract documented in the module docstring `plans_api.py:1-17` and `docs/PLANS.md` section 9) |
| Plans | `PURCHASES_LIVE = False` (a code constant, not a knob; one value for every channel and stage) | `backend/lambdas/common/plans.py:22`; read at `:342`, `plans_api.py:32,36` and `entitlements.py:154` | **STUB** (needs per-channel runtime knobs) |
| Catalogue | `PRICES_USD` (US base prices) and `PRODUCTS` (product ids for apple, google, web) | `plans.py:47-56`; served in `catalog()` `plans.py:438-445` | **REAL data, never verified against a store**; ids are the ones this doc keeps |
| Entitlements | one item per account `{plan, state active/grace/expired/refunded, source admin/apple/google/web, interval, anchor, period_start, period_end, grace_until, renews, product_id, log}` | `common/entitlements.py:23-24` (STATES, SOURCES), `evaluate()` `:59`, `effective()` `:83`; table in `plans_feature.py:49` | **REAL**; read-only for every request function (IAM, tested in `tests/test_plans_cdk.py`); **no `hold`/`revoked` state, no store ids, no event log** |
| Entitlement writers | `set_plan()` (a new call starts a new anchor unless `anchor=` is given), `set_state()` (grace default 16 days), `delete()` | `entitlements.py:101,124,142`; callers today: `scripts/wallet_admin.py plan ...` only | **REAL, admin-only**; the engine will call them |
| Plan credits | weekly release (four tranches), anchored to the subscription, once per `PLAN#<plan>#<anchor>#<month>#w<j>` marker; Max carries one month, cap 400 (4,000 at x10); no active plan removes plan credits | `common/wallet.py:143-196` (`ensure_plan_grants`), tranches `:199-225` | **REAL and idempotent without any store event id**; units follow knob `credit_scale` at read time (`plans.py:287-298`) |
| Revoke | `revoke_plan_credits()` zeroes unused plan buckets; never below zero | `wallet.py:228-243` | **REAL**; no equivalent for bought (`paid`) credits |
| Bought credits | `grant_paid(user, credits, ref)`: one never-expiring `paid` bucket, once per `REF#<ref>`, ledger row `subject=purchase` in the same transaction | `wallet.py:589-605`; `give_credits()` admin wrapper `:324` | **REAL**; credits are **in the current scale** (caller must multiply by `credit_scale`); **no claw-back function** |
| Ledger | R262 grant rows for `plan`, `paid`, `purchase`; receipts and Usage API | `common/ledger.py:333` (`grant_items`); `lambdas/usage_api.py`; knobs `ledger_on`, `usage_api_on` (`plans.py:135-136`, both **off** by default) | **REAL, dark** |
| Plan read | `GET /users/{id}/plan` returns plan, plans with product ids, `purchases: {apple, google, web}` (all false), `can_upgrade` | `plans_api.py:28-33`, route `plans_feature.py:100-102` | **REAL** |
| Daily metrics | EventBridge 00:20 UTC, free-usage metrics only | `plans_feature.py:148`, `lambdas/plans_daily.py` | **REAL, no revenue or subscription metric** |
| Apple layer | `backend/layers/apple_deps` = `cryptography==43.0.3` only (App Attest, DeviceCheck, Sign in with Apple revoke) | `layers/apple_deps/requirements.txt`, `layers/build_layer.sh:5` | **REAL but not enough**: no JWT, no App Store Server library, no HTTP client for Google, no `stripe` |
| Device proof | App Attest verify, DeviceCheck two-bit calls (`api.devicecheck.apple.com`), Play Integrity knob (off) | `common/device_proof.py:163,196,251,260`; secrets `videomk/<stage>/devicecheck`, `.../play_integrity` named in `plans_feature.py:129` | **BUILT behind knobs; the owner's DeviceCheck key and the Play Integrity link are still missing** (memory `waiting-on-user`). Not purchase code, but the same stage-scoped secret pattern to copy |
| Account deletion | deletes entitlements and wallet rows; wording on purchase records exists | `common/deletion.py:498,676`; `frontend/src/data/legal/delete.ts:24` | **REAL; no warning about a live store subscription**, no Stripe cancel |
| Terms | "Buying credits is not available yet..." | `frontend/src/data/legal/terms.ts:30` (+ ES file) | **placeholder**: needs the section in 5.4 |
| Android client | **no billing dependency** (`libs.play.review.ktx` is the only Play library, `mobile/android/app/build.gradle.kts:130`); no `BILLING` permission; Credits sheet says "Pro and Max plans are coming soon" (`strings_pass2.xml:51`, shown at `ui/WalletScreen.kt:91` and `ui/CreateScreen.kt:648`, rule in `core/CreditsModel.kt:49`); `PlanState.canUpgrade` parsed (`core/Plans.kt:52`); "See plans" action routes to the wallet sheet (`strings_cx2.xml:14`, `ui/CreateScreen.kt:473`) | **MISSING billing; UI hooks exist** |
| Android link-out to flag | `ui/MediaScreen.kt:615`: when `can_upgrade` is true the "Get more storage" button opens `https://videomk.com/storage` in the browser. **That is a payment steer to a non-Play method the day `can_upgrade` flips** (Play Payments policy section 4). Must be replaced by the in-app plans screen before the flag flips | **BLOCKER-IN-WAITING** |
| iOS client | **no StoreKit use anywhere** (no `import StoreKit` in `mobile/ios/VideoMK` or `Packages`); no `.storekit` test file; no entitlements file; `MediaView.swift:433-434` `upgradeURL = nil` (button hidden, correct); `CreateView.swift:636,645` "See plans" to the wallet sheet (`model.requestCredits`, `AppModel.swift:40`); `WalletView.swift:5` "nothing to buy yet" | **MISSING StoreKit; UI hooks exist** |
| Web client | wallet page shows plan name and limits, "never a buy button" (`frontend/src/lib/plan.ts:1-3`, `components/app/CreateLocked.tsx:3`, `Composer.tsx:87`); `Composer.tsx:679` and `MediaPage.tsx:292` render a "see plans" link to `APP_PATHS.credits = /wallet` (`lib/links.ts:7`) when `can_upgrade`; **no checkout, no Stripe** | **MISSING checkout; link target exists** |
| Secrets for payments | none named: no Apple IAP key, no Play billing service account, no Stripe keys, no webhook secrets | grep over `backend/`, `scripts/` | **MISSING** |
| Tests | `tests/test_plans.py`, `test_plans_cdk.py`, `test_wallet.py`, `test_free_grants.py` cover the entitlement and wallet logic; the 501 stubs are asserted | `backend/tests` | **REAL; nothing for stores** |
| Store accounts | App Store Connect API key in `.env` for TestFlight upload (`mobile/ios/scripts/testflight.sh:11-13`); Play upload via fastlane with a service account that sits in **another project's folder** and holds "release to testing tracks" only (memory `play-upload-api`; `docs/ANDROID_RELEASE.md`) | | **upload only, not billing** (see section 6) |

Gaps that matter for the build, in order: (1) no `hold`/`revoked` states and no per-store subscription records (the single entitlement item cannot say which store sub it came from); (2) `grant_paid` has no inverse, and bought credits live in one bucket; (3) `PURCHASES_LIVE` is a constant; (4) the Android storage link-out; (5) account deletion does not tell the person about a live subscription; (6) the main stack is at **490 of 500 resources with every flag on** (R262), so payments cannot live there.

## 2. Product catalogue for launch

### 2.1 Subscriptions (launch)

Credits are in the approved x10 unit (R258). `plans.PLANS` keeps the plan numbers (30 and 120 in reference units, scaled by the knob at read time); the catalogue only points at the plan.

| SKU (internal) | Plan | Billing | USD base | UK / EU (proposal) | Credits | Apple product id | Google (subscription / base plan) | Stripe price `lookup_key` |
|---|---|---|---|---|---|---|---|---|
| `pro_monthly` | Pro | month | 20.00 | 17.99 GBP / 20.00 EUR | 300 a month (75 a week) | `com.videomk.app.pro.monthly` | `videomk_pro` / `monthly` | `pro_monthly` |
| `pro_yearly` | Pro | year | 200.00 | 179.99 / 200.00 | 300 a month, not 3,600 at once | `com.videomk.app.pro.yearly` | `videomk_pro` / `yearly` | `pro_yearly` |
| `max_monthly` | Max | month | 100.00 | 86.99 / 100.00 | 2,000 a month (500 a week), one month carries, cap 4,000 | `com.videomk.app.max.monthly` | `videomk_max` / `monthly` | `max_monthly` |
| `max_yearly` | Max | year | 1000.00 | 869.99 / 1000.00 | 2,000 a month | `com.videomk.app.max.yearly` | `videomk_max` / `yearly` | `max_yearly` |

* These ids are **the ones already in code and docs** (`plans.py:48-56`, `PLANS.md` section 9). Keep them: Apple and Google never let a product id be reused or renamed, so the cheapest safe choice is to use what is written down and never delete one (retire by removing from sale).
* **Apple:** one subscription group "videomk plans". **Ranking (my change to PLANS.md section 9): 1 `max.yearly`, 2 `max.monthly`, 3 `pro.yearly`, 4 `pro.monthly`**, so that every move to a higher plan or from monthly to yearly is an *upgrade* (immediate, prorated refund) and every move down is a *downgrade* (at the next renewal). The old "Max level 1, Pro level 2" would make monthly-to-yearly a crossgrade that waits for the renewal (W: https://developer.apple.com/app-store/subscriptions/). Verify in the sandbox before submission.
* **Family Sharing: off** for every subscription (W: it "can't be undone" once on; credits are per account, so sharing a subscription across five people would break the wallet model).
* **Billing grace period: on, 16 days** for all renewals (W: Apple offers 3, 16 or 28 days; matches the repo's 16-day default `entitlements.py:135`). Google: grace on, account hold on, **Pause off** (we do not model a paused plan).
* **Free trial / intro offer: none at launch** (Q3). **Price-increase consent** is handled by each store; the server only reads the new price from the notification (Apple `PRICE_INCREASE`, Google `SUBSCRIPTION_PRICE_STEP_UP_CONSENT_UPDATED`).
* **Sign-up wording rule (both stores):** a subscription must give "sustained or recurring value"; lump-sum currency belongs in in-app products (W: Play Subscriptions policy https://support.google.com/googleplay/android-developer/answer/9900533). Our plan gives limits (length, 4K, watermark, storage, queue) **and** an allowance, so describe it as "Pro plan with a monthly allowance of credits", never as "buy 300 credits a month".

### 2.2 Credit packs (consumables; recommended one slice after launch, Q2)

| SKU | Credits (x10 units) | USD | Apple product id | Google one-time product id | Stripe `lookup_key` | Notes |
|---|---|---|---|---|---|---|
| `credits_200` | 200 (20 one-minute videos at 1080p) | 9.99 | `com.videomk.app.credits.200` | `videomk_credits_200` | `credits_200` | **never expire** (Apple 3.1.1 W: "Any credits... purchased via in-app purchase may not expire") |
| `credits_450` | 450 | 19.99 | `com.videomk.app.credits.450` | `videomk_credits_450` | `credits_450` | |
| (later) `credits_5000` | 5,000 | 199.99 | `...credits.5000` | `videomk_credits_5000` | `credits_5000` | the audit's large pack (CREDITS_VS_COST_AUDIT 1.1: 500 old units); not at launch |

* Apple type: **consumable**. Google: **one-time product** (consumed after the grant). Stripe: **payment mode** Checkout, `invoice_creation` on so the buyer gets an invoice PDF.
* Pack credits go into the existing never-expiring `paid` bucket via `grant_paid` (`wallet.py:589`), so they are spent last-expiring-first like today (soonest-expiring buckets first: free and plan credits go before paid ones, which is what the person wants).
* **Parity rule:** a pack sold on one channel must be sold on all three (Apple 3.1.3(b), section 3.7). So packs ship on web, Android and iOS in the same slice.

### 2.3 Money per credit (the audit's cost data, x10 units, mean all-in cost 0.0163 USD per credit, p90 0.0243)

Store fees as read today: Apple 15 % (Small Business Program; W: standard is 30 % first year, 15 % after) on every product; Google **subscriptions 10 % + 5 % billing fee = 15 %**, **one-time products 20 % + 5 % = 25 % for new installs in the US, UK and EEA** (W: https://support.google.com/googleplay/android-developer/answer/112622; secondary sources disagree on details, confirm on the Play fee page); web: card fee about 2.9 % + 0.30 USD (Stripe), plus the Managed Payments fee if chosen (unknown) and tax (excluded).

| Product | Gross per credit | Net, Apple | Net, Google | Net, web (card only) | Margin at mean cost, Apple / Google / web | At p90 cost, Google |
|---|---|---|---|---|---|---|
| Pro monthly | 0.0500 | 0.0425 | 0.0425 | 0.0467 | 62 / 62 / 65 % | 43 % |
| Max monthly | 0.0333 | 0.0283 | 0.0283 | 0.0314 | 42 / 42 / 48 % | 14 % |
| Max yearly | 0.0278 | 0.0236 | 0.0236 | 0.0264 | 31 / 31 / 38 % | -3 % |
| Pack 200 at 9.99 | 0.0500 | 0.0425 | **0.0375** | 0.0470 | 62 / **57** / 65 % | 35 % |
| Pack 450 at 19.99 | 0.0444 | 0.0378 | **0.0333** | 0.0425 | 57 / **51** / 62 % | 27 % |

Reading: a pack credit earns more than any Max credit, so packs do not cannibalise Max; on Google a pack nets about 12 % less than on Apple because of the one-time fee, which is why packs wait one slice and are priced above Max per credit. (Max yearly at p90 is the thin spot already flagged in the audit.)

### 2.4 Rules, per channel

| Topic | Apple | Google Play | Stripe (web) |
|---|---|---|---|
| Upgrade (Pro to Max, monthly to yearly) | immediate; Apple refunds the prorated old price; new transaction, same `originalTransactionId` | `launchBillingFlow` with `SubscriptionUpdateParams`, replacement mode with proration, immediate | Customer Portal "switch plan" or a Checkout update; prorated invoice |
| Downgrade | at next renewal (Apple notification `DID_CHANGE_RENEWAL_PREF` subtype `DOWNGRADE`) | deferred replacement mode, at renewal | portal; at period end |
| Cross-grade across channels | **never**: one active subscription per account (section 3.5) | same | same |
| Resubscribe after expiry | `SUBSCRIBED/RESUBSCRIBE` | `SUBSCRIPTION_PURCHASED` (new token, `linkedPurchaseToken`) | new Checkout |
| Family sharing | off | n/a | n/a |
| Regional price | USD base, UK and EU set by hand, others store-converted | same (base plan regional configs) | one Price per currency under the same `lookup_key` is not allowed in the portal (W: portal limitation, one price per product and interval): use one currency (USD) at launch and let **Adaptive Pricing** (Managed Payments) or Stripe's currency options localise |
| Tax | the store collects and remits (lead's brief) | the store collects and remits | **Managed Payments** (Stripe is merchant of record) or **Stripe Tax** with our registrations; tax codes `txcd_10105001` (AI as a service, personal use) or `txcd_10105002` (business use); set `tax_behavior` per price |
| Price change | raise in the store; Apple asks existing subscribers for consent above its thresholds | same with step-up consent | new Price, move the `lookup_key`, new customers only |

### 2.5 The ONE server table (knob-driven, no app release to change)

SSM parameter `/videomk/<stage>/pay/catalog` (JSON, validated on load with a fallback to the code default, the same pattern as `plans.config()`), edited with a new `scripts/pay_admin.py catalog show|set` (mirrors `plans_admin.py config`). The apps read the product ids from `GET /users/{id}/plan` (`plan.plans[].products` already exists, `plans.py:438`), so **a new SKU, a retired SKU or a changed credit amount needs no app release**; only the store price needs the store.

```json
{
 "version": 1,
 "skus": {
  "pro_monthly":  {"kind": "plan", "plan": "pro", "interval": "month", "active": true, "rank": 4,
                   "apple": "com.videomk.app.pro.monthly", "google": {"product": "videomk_pro", "base_plan": "monthly"}, "stripe": "pro_monthly"},
  "pro_yearly":   {"kind": "plan", "plan": "pro", "interval": "year",  "active": true, "rank": 3, "apple": "com.videomk.app.pro.yearly",  "google": {"product": "videomk_pro", "base_plan": "yearly"},  "stripe": "pro_yearly"},
  "max_monthly":  {"kind": "plan", "plan": "max", "interval": "month", "active": true, "rank": 2, "apple": "com.videomk.app.max.monthly", "google": {"product": "videomk_max", "base_plan": "monthly"}, "stripe": "max_monthly"},
  "max_yearly":   {"kind": "plan", "plan": "max", "interval": "year",  "active": true, "rank": 1, "apple": "com.videomk.app.max.yearly",  "google": {"product": "videomk_max", "base_plan": "yearly"},  "stripe": "max_yearly"},
  "credits_200":  {"kind": "pack", "credits_ref": 200, "active": false, "apple": "com.videomk.app.credits.200", "google": {"product": "videomk_credits_200"}, "stripe": "credits_200"},
  "credits_450":  {"kind": "pack", "credits_ref": 450, "active": false, "apple": "com.videomk.app.credits.450", "google": {"product": "videomk_credits_450"}, "stripe": "credits_450"}
 },
 "knobs": {"purchases_apple_on": false, "purchases_google_on": false, "purchases_web_on": false,
           "sandbox_credit_cap": 50, "refund_strikes_review": 2, "refund_strikes_pause": 3, "past_due_grace_days": 7, "verify_per_hour": 20}
}
```

* Plans: credits come from `plans.PLANS` (single source, already x10 aware). Packs: `credits_ref` is in the reference x10 unit; the engine grants `credits_ref * credit_scale / 10` (integer) so the x10 flip stays consistent.
* The three `purchases_*_on` knobs **replace the constant `PURCHASES_LIVE`**: `can_upgrade` and `purchases:{apple,google,web}` in `GET .../plan` follow them per channel, per stage, at runtime (cached, like plans config). Prices shown to people never come from this table: the store sheet or Checkout shows them (Apple and Google require the price the store shows to be the price charged).

## 3. Architecture: one entitlement engine, three channels

### 3.1 Picture

```
 iOS (StoreKit 2)        Android (Billing 9.1.0)          Web (app.videomk.com)
   signed JWS ----+        purchase token ----+             Checkout session (hosted)
                  v                            v                         v
   POST /purchases/apple      POST /purchases/google      POST /purchases/web/checkout  -> Stripe Checkout
                  \                  |                     /
                   +-----> PAY API (own REST API, Cognito) <---- user routes (owner only)
                                      |
   Apple ASSN V2 --> /webhooks/apple  |  /webhooks/google <-- Pub/Sub push (RTDN)   /webhooks/stripe <-- Stripe
        (JWS signature)               |       (Google OIDC token)                       (Stripe-Signature)
                   \                  |                     /
                    verify -> dedupe (event table) -> SQS -> WORKER
                                      |
                       ENGINE: fetch the store's truth, normalise to ONE SubUpdate,
                       upsert PaySubscription, pick the primary, write entitlements (set_plan/set_state),
                       grant packs (grant_paid), claw back (new), ledger rows (existing)
                                      |
   main stack: entitlements table, wallet table, ledger (names via SSM, no CloudFormation export)
   daily RECONCILE (EventBridge) vs Apple / Google / Stripe  ->  metrics, alarms, revenue report
```

### 3.2 Principles

1. **The server decides.** The app never says "I bought Pro". It sends a signed transaction or a token; the server verifies it with the store and reads plan, expiry and owner from the store's answer. A client that lies gets a 4xx.
2. **Events are hints, the store is the truth.** Every handler re-reads the subscription from the store API (Apple Get All Subscription Statuses, Google `purchases.subscriptionsv2.get`, Stripe retrieve subscription) and applies the result idempotently. Out-of-order, duplicate or missing events then cannot corrupt state; the daily reconcile closes the rest. (Google says the same: RTDN "tell you only that the purchase state changed", W: rtdn-reference; Stripe: events can arrive out of order and twice, W: webhooks.)
3. **One engine, one normal form**, so Apple, Google and Stripe differ only in an adapter file of about 200 lines.
4. **Everything is idempotent by a store id**: events by their own id; plan credits by `PLAN#plan#anchor#month#week` (exists); packs by `REF#<store>#<transaction or order id>` (exists in `grant_paid`).
5. **No silent negatives**: claw-backs floor at zero, the shortfall is written and flagged (3.6).

### 3.3 The state machine (one subscription, three stores)

Stored per store subscription in the new table (`PaySubscription`), and projected to the single entitlement item.

| Our state | Rights | Plan credits | Apple | Google | Stripe |
|---|---|---|---|---|---|
| `active` | yes | released weekly | `SUBSCRIBED`, `DID_RENEW`; status 1 | `SUBSCRIPTION_STATE_ACTIVE` | `active`, `trialing` (unused) |
| `active` + `renews: false` ("cancelled, ends on D") | yes until `period_end` | released until `period_end` | `DID_CHANGE_RENEWAL_STATUS/AUTO_RENEW_DISABLED` | `SUBSCRIPTION_STATE_CANCELED` (not yet expired) | `cancel_at_period_end = true` |
| `grace` | yes until `grace_until` | none new | `DID_FAIL_TO_RENEW/GRACE_PERIOD`; renewalInfo `gracePeriodExpiresDate` | `SUBSCRIPTION_STATE_IN_GRACE_PERIOD` (`expiryTime` is extended) | `past_due`, for `past_due_grace_days` (default 7), then expired |
| `hold` (**new**) | **no** (plan reads Free) | none | `DID_FAIL_TO_RENEW` without grace, then `GRACE_PERIOD_EXPIRED`; billing retry up to 60 days (W) | `SUBSCRIPTION_STATE_ON_HOLD` | `unpaid` |
| `expired` | no | plan credits removed at expiry (existing rule `wallet.py:149-152`) | `EXPIRED` (voluntary, billing retry, price increase, product not for sale) | `SUBSCRIPTION_STATE_EXPIRED` | `canceled`, `incomplete_expired` |
| `refunded` | no | `revoke_plan_credits` | `REFUND` | voided purchase notification (productType 1) or `SUBSCRIPTION_REVOKED` | `charge.refunded` full, or `charge.dispute.created` |
| `revoked` (**new**, treated like refunded) | no | revoke | `REVOKE` | `SUBSCRIPTION_REVOKED` | subscription deleted by us |
| `pending` | **no** | none | StoreKit `.pending` (Ask to Buy), no transaction yet | `SUBSCRIPTION_STATE_PENDING` | `incomplete` |

* **Code change in the existing module:** add `hold` and `revoked` to `entitlements.STATES` (`entitlements.py:23`); `evaluate()` already maps any state outside active/grace to Free (`:64-76`), so only the labels the apps show change. Add fields `store_sub` (the PaySubscription key) and `env` (`prod`, `sandbox`, `test`) to the entitlement item.
* **Event ordering:** each store gives a time (Apple `signedDate`, Google `eventTimeMillis`, Stripe `created`, which is only seconds, so ties are broken by re-reading). A row stores `last_event_at` and `version`; the engine applies a state only after re-reading the store, so a stale event re-reads current truth and changes nothing.
* **Anchor rules** (the monthly dates credits count from): a new subscription takes the store's original purchase date as `anchor` (the PLANS.md contract); a renewal and a resubscribe of the same store subscription keep the anchor (no credit farming by cancelling and re-buying); **an upgrade starts a new anchor at the change date** (the new plan's first tranche arrives at once; unused credits of the old plan keep their own end date, so an upgrade never destroys credit); a downgrade keeps the anchor until the renewal that applies it, then the new plan starts a new anchor.

### 3.4 Apple (StoreKit 2 and App Store Server)

| Step | Detail |
|---|---|
| Account link | `appAccountToken` = the account id (the Cognito sub is a UUID: `extract_cognito_sub`) passed in `product.purchase(options: [.appAccountToken(uuid)])`. Apple returns it in every transaction and notification (W: https://developer.apple.com/documentation/storekit/transaction/appaccounttoken.md). It is an opaque id, not personal data. |
| Client to server | after `.success(.verified)`: `POST /users/{id}/purchases/apple {"signed_transactions": ["<JWS>", ...]}` (array for restore; the existing contract sends one `signed_transaction`, keep it as an alias). The client calls `transaction.finish()` only after a 200. A transaction listener (`Transaction.updates`) starts at launch; `Transaction.unfinished` and `currentEntitlements` are posted at launch (W: Apple says to do this for purchases that happen outside the app, offer codes, Ask to Buy approvals). |
| Server verifies | the official App Store Server Library for Python (`app-store-server-library`, W: https://github.com/apple/app-store-server-library-python): `SignedDataVerifier` with Apple's root certificates bundled in the layer, our bundle id, `app_apple_id` (required for Production), environment; reject a different bundle id or an unexpected environment. Then call **Get All Subscription Statuses** (and Transaction History for packs) with the in-app-purchase key to read renewal info and the current status (**M**: endpoint paths are from memory, the Apple page returned only its title; the library wraps them). |
| Ownership checks | `transaction.appAccountToken` must equal the path user. **Mismatch: 409 `belongs_to_another_account`** (stops two VideoMK accounts sharing one Apple subscription on a shared device). **No token** (an offer code redeemed in the App Store, an old purchase): the first caller may claim it, once, and the claim is recorded. |
| Webhook | App Store Server Notifications V2, one URL for production and one for sandbox in App Store Connect; HTTPS, TLS 1.2+; answer 200-206 for success, 4xx or 5xx to make Apple retry; V2 retries 5 times (1, 12, 24, 48, 72 h after the previous attempt), **sandbox sends once and never retries** (W: https://developer.apple.com/documentation/appstoreservernotifications/responding-to-app-store-server-notifications.md). Missed notifications are recoverable with Get Notification History; the weekly **Request a Test Notification** doubles as a heartbeat. Types handled: `SUBSCRIBED` (INITIAL_BUY, RESUBSCRIBE), `DID_RENEW` (BILLING_RECOVERY), `DID_FAIL_TO_RENEW` (GRACE_PERIOD), `GRACE_PERIOD_EXPIRED`, `EXPIRED` (VOLUNTARY, BILLING_RETRY, PRICE_INCREASE, PRODUCT_NOT_FOR_SALE), `DID_CHANGE_RENEWAL_STATUS`, `DID_CHANGE_RENEWAL_PREF` (UPGRADE, DOWNGRADE), `OFFER_REDEEMED`, `PRICE_INCREASE`, `REFUND`, `REFUND_REVERSED`, `REFUND_DECLINED`, `REVOKE`, `CONSUMPTION_REQUEST`, `ONE_TIME_CHARGE` (packs), `RENEWAL_EXTENDED`, `TEST` (W: https://developer.apple.com/documentation/appstoreservernotifications/notificationtype.md). |
| Packs | `ONE_TIME_CHARGE` or the client POST; grant keyed `REF#apple#<transactionId>`. `CONSUMPTION_REQUEST`: answer through Send Consumption Information with how much of the pack is spent (slice 5; it lowers refund losses). |
| Restore | button calls `AppStore.sync()` (shows an Apple sign-in prompt, only on a tap; W: sync().md) then posts `currentEntitlements`. A new device needs no restore (StoreKit already has the transactions). |
| Sandbox vs production | the signed data carries `environment`. **Production backend accepts `Sandbox` transactions** because App Review pays in the sandbox against the Release build, which talks to prod. Those grants are flagged `env: sandbox`, capped (`sandbox_credit_cap`, default 50 credits, once per account), and never counted as revenue. **QA backend** is the target of the *sandbox* notification URL (TestFlight builds use the QA backend and the sandbox); the *production* notification URL points at prod. |

### 3.5 Google Play (Billing Library 9.1.0 and Developer API)

| Step | Detail |
|---|---|
| Library | **Play Billing Library 9.1.0** (released 2026-06-18; 9.0.0 on 2026-05-19). Deprecation table: version 7 ended **31 Aug 2026**, 8 ends 31 Aug 2027, 9 ends 31 Aug 2028 (W: https://developer.android.com/google/play/billing/release-notes and .../deprecation-faq). Use `billing-ktx:9.1.0`. Pending purchases must be enabled for one-time products (`enablePendingPurchases(PendingPurchasesParams.newBuilder().enableOneTimeProducts().build())`). |
| Console prerequisite | **a build containing the Billing Library must be uploaded to some track before Play Console lets you create products** (W: getting-ready). So the first Android slice ships the library to the internal track (lead can do with the existing fastlane access), then products are created. |
| Account link | `setObfuscatedAccountId(<id>)` at `launchBillingFlow`. Google wants an obfuscated value; use `HMAC-SHA256(per-stage key, user id)` truncated to 32 hex characters, stored with the account in the `LINK#` item the server returns from `POST /purchases/prepare` (so the webhook can map back). The same id lets Google detect fraud. |
| Client to server | `POST /users/{id}/purchases/google {"purchase_token", "product_id", "kind": "sub"|"pack"}` (extends the existing contract that sends `subscription_id`). The server calls `purchases.subscriptionsv2.get` (state, line items `productId`/`expiryTime`/`latestSuccessfulOrderId`, `externalAccountIdentifiers.obfuscatedExternalAccountId`, `linkedPurchaseToken`, `testPurchase`, W: subscriptionsv2 reference), checks the obfuscated id equals the caller, grants, then **acknowledges** (subscriptions) or **consumes** (packs) from the server (W: integrate: "within three days so that the purchase isn't automatically refunded"; for consumables with a backend Google recommends `purchases.products:consume`). A rejected purchase is **revoked with a refund immediately** (`subscriptionsv2.revoke` with `fullRefund`, or `orders.refund` with `revoke=true`), never left to expire. |
| Pending | the client shows "waiting for approval" while the purchase is `PENDING`; **grant only when it becomes PURCHASED** (W: integrate). The webhook and the client's `onPurchasesUpdated` both lead to the same idempotent grant. |
| Webhook (RTDN) | a Pub/Sub topic in a **Google Cloud project we create**; the Play Console app is linked to it (Monetize > Monetization setup); the topic grants **`google-play-developer-notifications@system.gserviceaccount.com` the Pub/Sub Publisher role**; choose "subscriptions and all voided purchases" plus one-time product events when packs ship. **Push subscription** with an authenticated service-account token to `https://<pay host>/purchases/webhooks/google`; the endpoint verifies Google's OIDC token (audience, issuer, service account email) and answers 2xx. Dedupe by `messageId`; ignore other package names. Notification types handled: 1 RECOVERED, 2 RENEWED, 3 CANCELED, 4 PURCHASED, 5 ON_HOLD, 6 IN_GRACE_PERIOD, 7 RESTARTED, 9 DEFERRED, 12 REVOKED, 13 EXPIRED, 20 PENDING_PURCHASE_CANCELED, 22 PRICE_STEP_UP_CONSENT_UPDATED; `voidedPurchaseNotification` (refund or chargeback); `oneTimeProductNotification` 1 and 2; `pendingRefundReviewNotification` (log first, `orders.reviewrefund` later) (W: rtdn-reference). |
| One topic, two stages | RTDN is configured **per app**, and QA and prod builds share `com.videomk.app`. Make **two push subscriptions on the one topic** (prod endpoint, QA endpoint); each stage processes only tokens whose obfuscated id maps to one of its own accounts and drops the rest with 200. |
| Restore | `queryPurchasesAsync` at launch and on resume; unknown tokens are posted. |
| Test purchases | `testPurchase` on the subscription marks a licence-tester purchase: the prod backend accepts it as `env: test` with the same caps as Apple sandbox. |
| Account hold | `ON_HOLD` is `hold` (no rights); Google restores access when payment is fixed (`SUBSCRIPTION_RECOVERED`). |

### 3.6 Stripe (web)

| Step | Detail |
|---|---|
| Create session | `POST /users/{id}/purchases/web/checkout {"sku", "locale", "consent": {...}}` (Cognito, owner only) creates a **Checkout Session** (hosted page, Stripe-hosted; `mode: subscription` for plans, `mode: payment` for packs), `client_reference_id = user id`, a Stripe Customer created once and linked (`LINK#cus_...`), the price by `lookup_key` (so the amount changes without code), `automatic_tax` on (or Managed Payments), `subscription_data.metadata.user_id` and `payment_intent_data.metadata.user_id`, `billing_address_collection: required`, `tax_id_collection` on, `invoice_creation` on for packs, `success_url` and `cancel_url` back to `app.videomk.com/wallet`. Never fulfil from the redirect. |
| Refuse duplicates | if the account has an active or grace subscription from any source the route answers **409 `plan_managed_elsewhere`** with `managed_by`; packs are always allowed. |
| Fulfil from webhooks | `checkout.session.completed` (link customer to user; packs with `payment_status=paid`: grant `REF#stripe#<payment_intent>`; delayed methods through `checkout.session.async_payment_succeeded` / `_failed`), `invoice.paid` (renewal; **confirm the subscription status is `active` before extending**, W: subscriptions webhooks), `invoice.payment_failed`, `invoice.payment_action_required`, `customer.subscription.updated`, `.deleted`, `.paused`, `charge.refunded`, `charge.dispute.created` and `.closed`, `radar.early_fraud_warning.created`. |
| Webhook safety | verify `Stripe-Signature` on the **raw body** with the endpoint's `whsec_` secret, 5-minute tolerance (never 0), accept more than one `v1` entry during secret rotation; deduplicate by event id; return 2xx quickly (the event goes to SQS first); events are not ordered, so re-read the subscription; Stripe retries live events for up to three days with back-off, sandbox events three times over a few hours, manual resend works for 15 days in the Dashboard and 30 days by CLI (W: https://docs.stripe.com/webhooks). Optionally allow only Stripe's published IPs. |
| Manage and cancel | `POST /users/{id}/purchases/web/portal` creates a **Customer Portal** session (5-minute-lived URL): update card, invoices, switch among the four plans, cancel at period end. Limits that matter: a subscription with a schedule or a trial is cancel-only; max 10 products; not in an iframe (W: https://docs.stripe.com/customer-management). |
| Test and live | Stripe test-mode (sandbox) keys on QA, live keys on prod; **separate webhook endpoints and secrets per mode**. Subscription tests use **test clocks**. |
| Managed Payments option | needs eligibility review; supported seller countries include GB, US and most of the EU; products must carry an eligible tax code (we qualify: AI as a service codes exist); no Connect, no subscriptions created outside Checkout or Payment Links, no custom domain on the checkout page; customers see "Sold through Link"; Stripe sends receipts, handles disputes and refunds within 60 days in some cases; on a customer data-deletion request Stripe cancels the subscription (W: https://docs.stripe.com/payments/managed-payments and its eligibility and how-it-works pages). |

### 3.7 One wallet, and what the stores allow (the safest launch position)

| Question | Apple | Google | Our position |
|---|---|---|---|
| May credits or a plan bought on another channel work in the app? | **Yes, if the same items are also sold by in-app purchase in the app** (3.1.3(b): "Multiplatform Services... access content, subscriptions, or features they have acquired in your app on other platforms or your web site... provided those items are also available as in-app purchases within the app", W) | Policy text says virtual currencies "must only be used within the app or game title for which they were purchased" (Payments policy section 5, W). VideoMK is one cross-platform service, so this reads as met, but it is **not spelled out**: low risk, ask Play support only if a review flags it | one wallet; **sell every SKU type on every channel** (plans and packs, same credit amounts) |
| May the app link to, mention or price-compare the web? | **No** outside the US storefront (3.1.1(a), W: "apps and their metadata may not include buttons, external links, or other calls to action that direct customers to purchasing mechanisms other than in-app purchase"; 3.1.3 says apps in that section "cannot, within the app, encourage users to use a purchasing method other than in-app purchase, except for... the United States storefront") | **No** (Payments policy section 4, W: "apps may not lead users to a payment method other than Google Play's billing system" in listings, promotions, webviews, buttons, links, ads, sign-up flows), except enrolled programmes | **Zero mentions in both apps.** No "cheaper on the web", no web URL for buying, no QR codes, no "manage on the web" link |
| US link-out exceptions today | Apple: no entitlement needed on the US storefront, **but** the zero commission comes from a contempt order that is under Supreme Court appeal, Apple has asked a court for up to 15 %, and IAP must still be offered (W via search: reporting of 16 Nov 2026, https://www.techtimes.com/articles/330796/20261116/apple-supreme-court-contempt-epic-says-27-link-fee-defied-order-solicitor-general-disagrees.htm and https://www.revenuecat.com/blog/growth/apple-anti-steering-ruling-monetization-strategy) | Google: an "external content links" programme for US users needs enrolment, and fee terms differ by source (W: https://support.google.com/googleplay/android-developer/answer/16470497) | **Do not use at launch.** Revisit only after a ruling, with its own design (it would be one flag and one screen) |
| Where the app may speak of a web-bought plan | n/a | n/a | Neutral text without a store name or a URL: "Your plan was bought outside this app. Change or cancel it where you bought it." **Apple 2.3.10** also forbids names of other mobile platforms in the app, so the iOS app never says "Google Play", and the Android app does not say "App Store" (symmetry) |

### 3.8 Rules that cut across channels

* **One active subscription per account.** The apps hide plan purchase when `plan.managed_by` is another source and show where it is managed (neutral wording above). The server enforces it: `prepare` and the web checkout answer 409 for a plan when another source is active or in grace. If a second subscription is bought anyway (two devices, a race): the `PaySubscription` row is kept; the **primary** is the highest plan, then the latest expiry; only the primary drives the entitlement and credits; Google and Stripe duplicates are **revoked with a full refund automatically within the hour** (`subscriptionsv2.revoke`, Stripe cancel plus refund); an Apple duplicate cannot be refunded by us, so the account gets a banner "You have two subscriptions; cancel one in Settings > Subscriptions" and a support alert. A metric `DuplicateSubscription` is alarmed.
* **Credits per period** go through the ledger by the existing weekly release (`ensure_plan_grants`, ledger kind `plan`); packs through `grant_paid` (ledger subject `purchase`). Both are idempotent by their own keys, so a replayed event cannot double-grant.
* **Refunds and chargebacks claw back unspent credits**; nothing silent:
  1. Plan refund, revoke or dispute: `revoke_plan_credits` (existing; unused plan credits only) and the plan goes to `refunded`.
  2. Pack refund or dispute: **new `wallet.claw_back_paid(user, credits, ref)`** removes up to the pack's credits from the `paid` bucket, floors at zero, writes a ledger row `type: grant, credits: -n, subject: refund_adjustment` in the same transaction, and records the **shortfall** (credits already spent) on the order.
  3. A shortfall adds one **strike** to the account (`refund_strikes`). Strike `refund_strikes_review` (default 2): flagged for a person to look at; strike `refund_strikes_pause` (default 3): the account is paused with the existing safety pause until support clears it. No debt is carried and no balance goes below zero; the Usage screen shows "Refund adjustment" with the number so nothing disappears unexplained.
  4. Apple `REFUND_REVERSED` and a won Stripe dispute re-grant what was removed (idempotent: `REF#...#reversed`).
* **Account deletion with a live subscription.** Apple and Google subscriptions **cannot be cancelled by us**: before deleting, the app shows "Deleting your account does not cancel your subscription. Billing continues in the store until you cancel" with the store's own manage button (iOS `AppStore.showManageSubscriptions`, Android the Play subscriptions page) and, if the person insists, deletion goes ahead (Apple W: "notify them that billing will continue through Apple and ask them to cancel their subscription before continuing"; may offer deletion at expiry only if immediate deletion is also offered). **Stripe** subscriptions we can cancel: the deletion worker cancels the subscription at once (no proration refund; the 14-day rule in 5.3 still applies on request) and deletes the Customer's payment methods (the customer record stays for tax records). Purchase records needed by law stay minimal and unlinked from the profile (the delete page already says so, `delete.ts:24`). A renewal arriving for a deleted account is acknowledged (200), stored as an orphan, and raises `OrphanRenewal` for support (the store is still charging that person: email them).
* **Sandbox, test and stage separation.**

| | QA stage | Prod stage |
|---|---|---|
| Apple | TestFlight/Beta build -> QA backend; sandbox Apple accounts; the **sandbox** notification URL -> QA | Release build -> prod backend; **production** notification URL -> prod; App Review's sandbox purchases arrive at prod and are accepted as `env: sandbox` with a credit cap |
| Google | licence testers, internal and closed tracks; RTDN second push subscription -> QA; test cards | real purchases; licence-tester purchases accepted as `env: test`, capped |
| Stripe | test-mode keys and webhook secret; test clocks | live keys and webhook secret |
| Money | none | real; every `purchases_*_on` knob **off at deploy**, flipped one channel at a time |

* **Secrets** (names only, none exist yet): see section 6, step C.
* **Security:** Apple JWS chain verified to the bundled root, bundle id and environment checked; Google Pub/Sub OIDC token verified and the content never trusted (always re-fetched); Stripe signature on the raw body with timestamp tolerance; every event deduplicated by id; **no client claim is trusted** (plan, price and credits always come from the store response); user routes are owner-only (path user must equal the token sub, as `plans_api.py:44-50`); per-user verify rate limit (`verify_per_hour` 20, a DynamoDB counter) on top of API Gateway throttles; tokens and JWS are never logged (a hash prefix only); the webhook functions have no write access to anything but the pay table, the queue, the entitlements and wallet tables.
* **Observability:** metrics `videomk/Pay` (WebhookReceived/Rejected per store, EventProcessed/Failed, DLQDepth, VerifyFailed, DuplicateSubscription, OrphanRenewal, RefundCount, ReconcileMismatch, GrossRevenueUsd per store and kind); alarms with an **SNS topic and the owner's email** (today alarms say "No action attached", `plans_feature.py:116,154,157`): any message in the dead-letter queue, any failed event, a webhook silent 7 days while subscriptions are active (Apple: the weekly test notification), any reconcile mismatch, 5 or more refunds in a day, any duplicate subscription or orphan renewal. **Daily reconcile** (EventBridge, 03:10 UTC): for each subscription not expired plus those that expired in the last 48 hours, re-read the store and compare with the entitlement; repair idempotently; emit the mismatch count. **Revenue report:** `scripts/pay_report.py` (like `plans_admin.py report`): active subscriptions and MRR per plan and store, new, renewals, refunds, packs, net after store fees (the fee table in 2.3 as knobs).
* **Resource budget:** the main stack is at 490 of 500 with every flag on (R262), so payments go in a **sibling stack `videomk-<stage>-pay`**. Estimate 70 to 90 resources: one single-table DynamoDB table (items `SUB#`, `ORD#`, `EVT#`, `LINK#`; one GSI by user), one SQS queue plus dead-letter queue, five functions (verify and checkout API, three webhooks, worker, reconcile) with roles, one layer `pay_deps` (`app-store-server-library`, `stripe`, `google-auth`, `requests`; the Google REST calls are plain HTTPS, no `google-api-python-client`, to keep it small), its own REST API with Cognito authorizer and throttles (prod: custom domain `pay.videomk.com`; QA: the default execute-api host), an EventBridge rule, six alarms, an SNS topic. **No CloudFormation exports to or from the main stack**: the pay stack reads the entitlements and wallet table names from SSM (`/videomk/<stage>/pay/tables`) and builds IAM from them, so neither stack can block the other's deletion. The 501 stubs in the main stack (`plans_feature.py:103,105` and `plans_api.py:39-62`) are removed in the same slice (about 7 resources back); `GET .../plan` stays in the main stack and returns `purchases.api_base` (SSM) so the apps and the web know the pay host.

### 3.9 Pay API (new contract; the old routes are replaced)

| Route | Auth | Purpose |
|---|---|---|
| `POST /users/{id}/purchases/prepare` | Cognito, owner | returns `{apple_app_account_token, google_obfuscated_account_id, can_buy: {plan, pack}, managed_by}`; writes the `LINK#` mapping; refuses a plan purchase with 409 when another source is active |
| `POST /users/{id}/purchases/apple` | Cognito, owner | verify JWS (one or many), 200 with the body of `GET .../plan` |
| `POST /users/{id}/purchases/google` | Cognito, owner | verify token, grant, acknowledge or consume, same 200 body |
| `POST /users/{id}/purchases/web/checkout` | Cognito, owner | `{url}` of the Checkout Session |
| `POST /users/{id}/purchases/web/portal` | Cognito, owner | `{url}` of the Customer Portal |
| `POST /purchases/webhooks/{apple,google,stripe}` | public, signature is the credential | verify, dedupe, enqueue, 200 |

Errors (stable codes, the clients map them to text): `purchases_unavailable` (knob off), `plan_managed_elsewhere`, `belongs_to_another_account`, `verification_failed`, `already_granted` (200, idempotent), `rate_limited`, `store_unavailable`.

## 4. Client UX per platform (spec, minimalist, compliant)

Design language: the calm one-decision screens of `docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md` (calm lines, one primary action, no urgency tricks) and the five-block Credits screen of `docs/USAGE_AND_CREDITS_SCREEN_DESIGN_2026-11-30.md` (48 dp targets, WCAG 2.2 AA, meaning never by colour alone, en and es). The entry is the Credits screen row **"Get credits or a plan"** (already specified there as block 5; it shows only when `purchases.<this store>` is true), and the existing "See plans" actions (`cx.see_plans`) lead to the same place.

### 4.1 Plans screen (the paywall), one screen on each platform

Layout: a short list of the three plans as inset grouped rows (Free shown as the current state, not a purchase), a **Monthly | Yearly** control, the selected plan's included list, one primary button, then the required footer. **No countdown timers, no "limited offer", no pre-ticked upsell, no hiding the close button.**

| Element | Required by | Our implementation |
|---|---|---|
| Plan name, length and what it includes | Apple 3.1.2(c) and Schedule 2; Play Subscriptions policy | "Pro. Billed monthly. 300 credits a month (75 a week), videos up to 5 minutes, no watermark, 100 GB storage." The credit allowance is described as a monthly allowance that is released weekly and **ends if unused** (Pro; Max carries one month), written plainly |
| **Full price charged as the most prominent price**; a per-month figure for a yearly plan smaller | Apple (W, subscriptions page: "The amount billed must be the most prominent pricing element"); Play ("annual plans that mainly show monthly pricing" is a violation) | price from the store object (`Product.displayPrice`, Play `formattedPrice`), never typed by us; yearly: "149.99 USD per year" large, "12.50 a month" small and grey |
| Renewal terms | both | one line under the button: "Renews automatically every month until you cancel. Cancel any time in your store account settings." |
| How to cancel / manage | both (Apple W: in-app `showManageSubscriptions`; Play: easy cancellation link) | "Manage subscription" opens the store's own page |
| **Restore purchases** | Apple (3.1.1 and sync(), W) | a text button on the screen (iOS); Android restores automatically, with a small "Check my purchases" in the same place (calls `queryPurchasesAsync`) |
| Links to **Terms of Use (EULA)** and **Privacy Policy** | Apple (W: in the app and in App Store metadata) | two links at the foot; EULA = Apple's standard EULA unless our Terms carry Apple's minimum clauses (LEGAL_DRAFT_NOTES fact 8); both also in App Store Connect and Play listing |
| Prices match the store sheet | Play Payments section 6 | never a number from our server in the button |
| No hidden or dormant features | Apple 2.5.19 (W) | the purchase UI is **live in the build submitted for review**, not switched on later by a flag for everyone; the review demo account also has a ready Pro plan (admin `set_plan`) so reviewers see paid features without paying |

Current plan view (for subscribers): plan, state and date in words ("Renews Dec 14", "Ends Dec 14, not renewing", "Payment problem: update your payment method in your store account settings; your plan stays until Dec 20", "Paused: payment on hold"), the next weekly release ("75 more arrive Mon, Dec 7", already built `next_plan_release`), **Manage subscription** and **Change plan** (opens the same Plans screen; upgrades happen in the store sheet).

### 4.2 Purchase flow states (every one has text, a retry where it helps, and never a dead end)

| State | iOS | Android | Copy (en / es) |
|---|---|---|---|
| Loading prices | skeleton rows; on failure no prices at all | same | "Can't load prices right now. Try again." / "No se pueden cargar los precios ahora. Inténtalo de nuevo." Never show a made-up price |
| Purchasing | the system sheet | the Play sheet | none of ours |
| User cancelled | nothing, back to the screen | nothing | no error message |
| **Pending** (Ask to Buy; Play pending payment) | `.pending`: a calm row | `PENDING` purchase | "Waiting for approval. Your plan will start as soon as it is approved." / "Esperando aprobación. Tu plan empezará en cuanto se apruebe." |
| Verifying (server call) | spinner on the button | same | "Setting up your plan..." / "Preparando tu plan..." |
| **Network lost after the store charged** | transaction left unfinished; retried at launch and on foreground | token kept; retried at launch | "Payment received. We are finishing your setup. Keep the app open, or open it again later; nothing is lost." / "Pago recibido. Estamos terminando la configuración. Mantén la app abierta o vuelve a abrirla; no se pierde nada." |
| Success | row turns into "You're on Pro" | same | "You're on Pro. 75 credits are in your wallet; the next 75 arrive Mon, Dec 7." / "Ya tienes Pro. Tienes 75 créditos; los siguientes 75 llegan el lun., 7 dic." |
| Already subscribed (same store) | "You already have this plan." | same | / "Ya tienes este plan." |
| `plan_managed_elsewhere` | no buy button; text below | same | "Your plan was bought outside this app. Change or cancel it where you bought it." / "Tu plan se compró fuera de esta app. Cámbialo o cancélalo donde lo compraste." (no store name, no URL) |
| `belongs_to_another_account` | restore result | same | "This purchase belongs to another VideoMK account." / "Esta compra pertenece a otra cuenta de VideoMK." |
| Billing unavailable (no Play Store, kids mode) | n/a | `BILLING_UNAVAILABLE` (9.0 adds the blocked case) | "Purchases aren't available on this device." / "Las compras no están disponibles en este dispositivo." |
| Grace / hold banner | on the Credits and Plan screens | same | "We couldn't renew your plan. Update your payment method in your store account settings." / "No pudimos renovar tu plan. Actualiza tu método de pago en los ajustes de tu cuenta de la tienda." + Manage button |
| Refunded / revoked | plan returns to Free; Usage row "Refund adjustment" | same | "Your plan was refunded and has ended." / "Tu plan fue reembolsado y ha terminado." |

### 4.3 Pack sheet (slice 4)

A bottom sheet from "Get credits": two rows "200 credits, 9.99 USD" and "450 credits, 19.99 USD" (price from the store), one line "Bought credits never expire.", the same footer without renewal text, **no Restore for packs** (consumables are not restorable; Apple's text asks for a restore mechanism for "restorable" purchases only). Pending, verifying and network-loss states as above.

### 4.4 Receipts and history in Usage

R262's ledger already writes `subject: purchase` and `plan` grant rows. Activity shows "Plan credits, Pro, +75" and "Bought 200 credits, +200"; the receipt page of a purchase shows product, date, credits added, balance after and an order reference (last 8 characters of the store order id) with the line "The store sent you the receipt for the payment." (iOS: "Apple sent..." is allowed; never name the other store). Refund rows read "Refund adjustment" with the number. The web Usage page adds the Stripe invoice link. Price paid is **not** copied into the ledger (the store and Stripe own the money record).

### 4.5 Wording that avoids rejection

| Do | Do not |
|---|---|
| "Pro plan, monthly allowance of 300 credits" | "Buy 300 credits a month" (lump-sum currency dressed as a subscription) |
| "Manage subscription" opening the store page | any link to videomk.com for buying, upgrading, storage, or managing a plan (fix `MediaScreen.kt:615` first) |
| "Plan bought outside this app. Change it where you bought it." | "cheaper on the web", "save 20 % at videomk.com", "Buy on Android", the name of the other store (Apple 2.3.10), QR codes |
| the store's own price strings | a price typed in our strings or sent by our server |
| full price large, per-month small | "only 12.50 a month" as the headline for a yearly plan |
| "Restore purchases" on iOS | a hidden or renamed restore |
| "Free is free: 1 credit a day" style honest limits | "Try free for 7 days" (we have no trial) |

## 5. Compliance checklists

### 5.1 Apple (App Review Guidelines, W: https://developer.apple.com/app-store/review/guidelines/, read 30 Nov 2026, first 100,000 of 114,384 characters; section 5.6 onward not read)

| Rule | Text (short) | Our answer | Status after build |
|---|---|---|---|
| 3.1.1 | Unlock features, subscriptions, currencies "you must use in-app purchase"; no own mechanisms | StoreKit for every digital purchase in the app; Stripe not offered in the app | by design |
| 3.1.1 | "Any credits... purchased via in-app purchase may not expire, and you should make sure you have a restore mechanism for any restorable in-app purchases" | **packs never expire** (paid bucket); plan credits are a subscription allowance, described as such and in the review notes (**moderate risk: the wording "credits" plus expiry is the one thing a reviewer may question; the answer is that they are a monthly allowance of a subscription, not a purchase of currency**); Restore button | design decision; flag in review notes |
| 3.1.1(a) | outside the US storefront no buttons, links or calls to action to other purchase methods | zero mentions, zero links | by design |
| 3.1.2(a) | subscriptions need ongoing value, last at least 7 days, work on all the user's devices | monthly and yearly; one wallet across devices | by design |
| 3.1.2(b) | seamless upgrade and downgrade; no accidental duplicate variants | one group, ranked 1 to 4 (2.1); one active subscription per account | sandbox test T6 |
| 3.1.2(c) | "clearly describe what the user will get for the price"; Schedule 2 terms | 4.1 table | in the UI spec |
| 3.1.3(b) | other-platform purchases usable in the app **only if** the items are also IAP in the app | all SKU types sold by IAP on iOS | packs and plans together |
| 3.1.3 (others) | reader apps, enterprise, person-to-person, physical goods, free companion | **not applicable** (video generation is consumed in the app and on the web; not a reader app) | no exception relied on |
| 2.1(b) | in-app purchases "complete, up-to-date, visible to the reviewer and functional"; explain in notes if anything cannot be reviewed | live purchase UI in the review build; review notes with the sandbox steps and the demo account | before each submission |
| 2.5.19 | "Don't include any hidden, dormant, or undocumented features" | no purchase UI behind a server flag that is off for the reviewer | purchase knobs on at the review submission |
| 2.3.2 | metadata must say that listed items require purchases | store description: "Free plan; Pro and Max are optional subscriptions" | metadata |
| 2.3.10 | no names, icons or imagery of other mobile platforms in the app or metadata | no "Google Play" or "Android" strings in iOS | copy rule 4.5 |
| 5.1.1(v) and Apple's account-deletion page (W: https://developer.apple.com/support/offering-account-deletion-in-your-app/) | in-app deletion of the whole account; "If a person has an auto-renewable subscription, notify them that billing will continue through Apple and ask them to cancel"; link to manage subscriptions | in-app deletion exists (`DeleteAccountView.swift`); add the subscription warning and the manage button (3.8) | slice 3 |
| 4.8 | equivalent login service | Sign in with Apple already offered | existing |
| Privacy label | add Purchases | update App Privacy answers | metadata |

### 5.2 Google Play

| Rule | Text (short) | Our answer |
|---|---|---|
| Payments policy 2 | in-app digital purchases "must use Google Play's billing system" (W: https://support.google.com/googleplay/android-developer/answer/9858738) | Play Billing for every digital purchase in the app |
| Payments policy 4 | "apps may not lead users to a payment method other than Google Play's billing system" (listings, promotions, webviews, buttons, links, ads, sign-up flows) | zero mentions or links; remove the storage link-out |
| Payments policy 5 and 6 | virtual currencies used only within the title; "clearly and accurately inform users about the terms and pricing"; "In-app pricing must match the pricing displayed in the user-facing Play billing interface" | store prices only |
| Subscriptions policy | disclose price, frequency, renewal terms; easy cancel (a link to the Play subscription centre); "sustained or recurring value"; no one-time benefit dressed as a subscription; free-trial naming rules; do not cancel a subscription without the user's request | 4.1 and 2.1 |
| Play Billing Library version | new apps and updates must use a supported version | **9.1.0**; 7 ended 31 Aug 2026 (W: deprecation-faq) |
| Acknowledge in 3 days | "within three days so that the purchase isn't automatically refunded and entitlement revoked" | server acknowledges or consumes inside the verify call; a reconcile sweep for unacknowledged purchases |
| Console data forms | Data safety "Financial info" currently "No... update when Play Billing is added" (`ANDROID_RELEASE.md` row 95) | update to Purchase history (Play Billing); privacy policy update |
| Billing permission | `com.android.vending.BILLING` | added by the library |

### 5.3 Consumer law for the web checkout (not legal advice; one lawyer reads this before the first live charge, Q4)

| Rule | Source (W) | Our implementation |
|---|---|---|
| **UK**: for digital content not on a tangible medium the trader must not start supply inside the cancellation period unless the consumer gave **express consent** and **acknowledged that the right to cancel will be lost** | The Consumer Contracts Regulations 2013, reg. 37, https://www.legislation.gov.uk/uksi/2013/3134/regulation/37 (page up to date to 26 Nov 2026) | a pre-checkout panel on app.videomk.com with **two unticked boxes**, both required, before the Stripe redirect |
| **EU**: Directive 2011/83/EU Art. 16(m): the withdrawal right ends for digital content if "performance has begun with the consumer's prior express consent and his acknowledgment that he thereby loses his right of withdrawal" | https://www.legislation.gov.uk/eudr/2011/83/article/16 (search result, not fetched in full) | same two boxes; keep proof (below) |
| **Caution (new)**: the CJEU held on 9 July 2026 (Sky Österreich, C-234/25) that a **streaming offer is a digital service** that cannot use the digital-content exception, and that Art. 16(m) is read strictly (secondary reports: https://www.insideprivacy.com/consumer-protection/cjeu-decides-when-streaming-subscriptions-are-subject-to-the-right-of-withdrawal/). Whether credits and generated videos are "content" or a "service" is the lawyer's call | secondary source | **so we do not rely on the waiver alone**: we also grant a **14-day full refund of unused credits** on the web in every country (below) |
| **EU withdrawal button**: from **19 June 2026** online traders must give a "withdraw from the contract here" function followed by a confirm step during the withdrawal period | https://www.williamfry.com/knowledge/world-consumer-rights-day-part-3-mandatory-withdrawal-button-coming-june-2026/ (secondary; national transposition varies) | the web Plan page shows **"Withdraw from this purchase"** for 14 days after a web purchase, then a confirm step; it triggers the refund flow (Stripe refund) and revokes what is unspent. Under Managed Payments Stripe applies regional cooling-off itself; still show the button |
| Consent proof | accountability | store `{user, sku, time, text version, boxes ticked, country}` in the `ORD#`/`SUB#` item and in the Checkout metadata (`consent_v`) |
| Invoices and tax ids | Stripe Checkout `invoice_creation`, `tax_id_collection`; subscription invoices are automatic | on; a business buyer enters a VAT id; Stripe Tax or Managed Payments computes tax (Q1) |

**Checkout wording (en / es), two boxes:**
1. "I want my credits and plan to start now, and I agree that videomk can begin providing the service immediately." / "Quiero que mis créditos y mi plan empiecen ahora y acepto que videomk comience a prestar el servicio de inmediato."
2. "I understand that once I use credits or the service has been provided, I lose my right to cancel for those credits and that service." / "Entiendo que, cuando use créditos o el servicio se haya prestado, pierdo mi derecho de desistimiento respecto de esos créditos y ese servicio."

**Refund policy text to publish (en; es to be translated by the same pass):** "Web purchases: you can ask for a full refund of credits you have not used within 14 days of buying, in any country, from the Plan page or at hello@videomk.com. Credits already used are not refunded, except where the law says otherwise or the service did not work. If you cancel a plan, it stays active until the end of the period you paid for and does not renew. Purchases made in the App Store or Google Play are refunded by Apple or Google under their rules: use your store's order history. Credits from a refunded purchase are removed from your wallet when they are still unused."

### 5.4 Terms and privacy changes needed (extends LEGAL_DRAFT_NOTES item 11)

Terms: plans and billing (auto-renewal, how to cancel per channel), credits (plan credits expire, bought credits never expire), price changes, taxes, the 5.3 refund policy and withdrawal wording, store terms (Apple's standard EULA), what happens on refund or chargeback (unspent credits are removed, strikes), account deletion and subscriptions (we cannot cancel a store subscription). Replace the "not available yet" paragraph (`terms.ts:30`, and the ES file). Privacy: purchase data (receipts, transaction ids, store identifiers, Stripe customer id), processors (Apple, Google, Stripe), retention for tax. Both en and es.

## 6. Owner actions (ordered; where to click; who)

Legend: **L** the lead can do it with access that already exists; **O** only the owner (identity, money, legal acceptance, or a Google or Apple login the lead does not hold). Long-lead items first.

| # | Action | Where | Who | Lead time |
|---|---|---|---|---|
| A1 | Confirm the seller entity for all three channels (Q1) | n/a | O | now |
| A2 | **Apple:** sign the **Paid Applications Agreement** (only the Account Holder can; W) | App Store Connect > Business > Agreements > Paid Apps > View and Agree to Terms | O | minutes, then Apple review of banking and tax: days |
| A3 | **Apple:** enter **banking** and **tax** information; apply to the **Small Business Program** | App Store Connect > Business (banking, tax forms); Small Business Program page (W: https://developer.apple.com/app-store/small-business-program/; approved rate starts after the fiscal month, per secondary sources) | O | days |
| A4 | **Google:** create or link the **payments profile** and a merchant profile in Google Payments Center, link it to the Play developer account (W: getting-ready) | Play Console > Setup > Payments profile (or pay.google.com) | O | days (identity checks) |
| A5 | **Stripe:** create the account for the seller entity, finish activation (identity, bank, business details, **public business name, support email, statement descriptor, Terms and Privacy URLs**), then apply for **Managed Payments** (Q1) | dashboard.stripe.com > Settings > Business; Settings > Managed Payments / Tax | O | days |
| A6 | **Tax:** if no Managed Payments, register for tax where the accountant says (UK VAT, EU OSS non-union scheme, US thresholds), then enable Stripe Tax and set the origin address | Stripe > Tax | O (with the accountant) | weeks if needed |
| A7 | **Google Cloud:** create a project (suggest `videomk-billing`), enable the Pub/Sub API and the Google Play Android Developer API, create topic `play-rtdn`, grant `google-play-developer-notifications@system.gserviceaccount.com` Pub/Sub Publisher on it, create service account `videomk-billing@...` (JSON key stored straight in Secrets Manager, never in the repo). **Do not reuse the existing upload service account**: it lives in another business's project (`propertyinventory-ai`) and should keep release-to-testing only | console.cloud.google.com; Play Console > Setup > API access to link the project | **O** unless the lead has `gcloud` auth to a Google account that owns the Play developer account (not seen in the repo) | 1 hour |
| A8 | **Play Console:** invite the new service account with **View financial data, orders and cancellation survey responses** and **Manage orders and subscriptions** (and the product-management permission the Monetization API asks for; verify the names at grant time) | Play Console > Users and permissions > Invite new users | **O** (account owner or admin) | minutes |
| A9 | **Play Console:** Monetize > Monetization setup > Real-time developer notifications: enter the topic name, **Send test message**, pick "subscriptions and all voided purchases" (packs later: all one-time events) | Play Console > Monetize > Monetization setup | O (or L with the permission above) | minutes |
| A10 | **Apple:** create the **In-App Purchase key** (a different key type from the TestFlight upload key) and note key id and issuer id; the `.p8` downloads once | App Store Connect > Users and Access > Integrations > In-App Purchase (verify the menu name; the Apple key page returned 404 to me) | O (Admin or Account Holder) | minutes |
| A11 | **Apple:** set the **App Store Server Notifications V2** production URL (prod pay host) and sandbox URL (QA pay host) | App Store Connect > App > App Information > App Store Server Notifications (**M**, verify) | L once the hosts exist, O if the role is missing | minutes |
| A12 | **Apple products:** create the subscription group "videomk plans" and the four subscriptions (or let us create them with the **App Store Connect API**: the API covers subscription groups, subscriptions, prices per territory, localisations and review images with an Admin or App Manager role; W: Apple's managing-auto-renewable-subscriptions pages, listing from search; the first products must be submitted with an app version and need a review screenshot **M**). Add the localised names, 16-day grace, family sharing off | App Store Connect > App > Monetization > Subscriptions | **L** (the existing ASC API key, if it has App Manager or Admin; verify the key's role) | 1 to 2 days |
| A13 | **Apple sandbox testers** (3 accounts) | App Store Connect > Users and Access > Sandbox > Test Accounts | L (or O) | minutes |
| A14 | **Play products:** after the first Billing-enabled build is on a track, create subscriptions `videomk_pro` and `videomk_max` with base plans `monthly` and `yearly`, grace period on, account hold on, pause off; later the two one-time products. The Monetization API can create them (`monetization.subscriptions.create`, W: reference) | Play Console > Monetize > Products > Subscriptions | **L** after A8 | 1 day |
| A15 | **Play licence testers** and a closed test group | Play Console > Settings > License testing | L | minutes |
| A16 | **Stripe keys:** a **restricted** live key and a restricted test key (Checkout Sessions, Customers, Billing Portal sessions, Subscriptions read and write, Refunds write, Prices and Products read, Invoices, Charges and Events read); a separate short-lived setup key to create Products, Prices (with `lookup_key`s) and the portal configuration; webhook endpoints created with the API, each with its own `whsec_` (the **secret values go only to Secrets Manager**; I never need to see them) | Stripe > Developers > API keys | O creates the keys; **L** runs the setup script and stores the secrets if the owner gives the key through the secure channel the lead already uses | 1 hour |
| A17 | **Stripe:** activate the **Customer Portal** (cancel at period end, switch among the four plans, invoices, update card) | Stripe > Settings > Billing > Customer portal | L via API after A16, else O | minutes |
| A18 | **Legal sign-off:** Terms, Privacy, refund and withdrawal text, EULA choice, one lawyer read (Q4) | n/a | O | days |
| A19 | **AWS prod:** fix the Bedrock quota blocker (a Support Center case) before any prod charge | AWS console | O | unknown |
| A20 | **Store listings:** Play Data safety and Apple privacy label updates for purchases; review notes and demo account for the iOS submission | consoles | L drafts, O submits where it is the owner's account | slice 3 |

Secret and parameter names (nothing is created in this pass): Secrets Manager `videomk/<stage>/pay/apple_iap` (`issuer_id`, `key_id`, `private_key`, `bundle_id`, `app_apple_id`), `videomk/<stage>/pay/google_play` (service account JSON), `videomk/<stage>/pay/google_pubsub` (push audience and service account email), `videomk/<stage>/pay/stripe` (`secret_key` restricted, `webhook_secret`), `videomk/<stage>/pay/link_key` (HMAC key for the Google obfuscated id); SSM (not secret) `/videomk/<stage>/pay/catalog`, `/videomk/<stage>/pay/tables`, `/videomk/<stage>/pay/api_base`. IAM: each function reads only the secrets it needs.

## 7. Build plan, tests and gates

### 7.1 Slices (S about 2 days, M about 4 to 6, L about 8 to 10 working days of one agent; the Mac runs one mobile build at a time)

| # | Slice | Effort | What | Why here |
|---|---|---|---|---|
| 0 | Owner paperwork starts | S (lead time, not work) | A1 to A6, A18 | everything else waits on it |
| 1 | **Engine + pay stack + Stripe web** | L | `videomk-<stage>-pay` stack (table, queue, API, webhooks, worker, reconcile, alarms, SNS), catalogue and knobs, state machine, `claw_back_paid`, `hold`/`revoked`, strikes, Stripe Checkout, Portal, webhooks, consent panel, withdrawal button, wallet page "Get credits or a plan" on the web, terms text, `pay_admin.py`, `pay_report.py`, remove 501 stubs; all knobs **off** | first revenue needs no store review; proves refunds, state machine and reconcile on real money; every later channel is a small adapter |
| 2 | **Google Play** | M | `pay_deps` Google adapter, RTDN push, PBL 9.1.0 in the Android app, plans screen, restore, pending, manage link, **remove the storage link-out**, deletion warning, internal track, then closed, then production | the owner's first ask; Play review is quick |
| 3 | **Apple** | L | App Store Server adapter, StoreKit 2 client, plans screen, restore, Ask to Buy, deletion warning, review notes, demo account, sandbox end to end on TestFlight, submit | the review risk lives here; last on purpose, so the engine is proven |
| 4 | **Packs** | M | catalogue activation, pack sheet and purchase on all three channels at once, `CONSUMPTION_REQUEST`, claw-back tests | needs the parity rule |
| 5 | **Hardening** | M | revenue report, Apple consumption data, reconcile repair, Google `ReviewRefund`, price-change handling, alarm tuning, first live smoke test on each channel | after real traffic |

Revenue order: week 1 to 3 slice 1 (web live, Q1 permitting); week 3 to 4 Android production; week 5 to 7 iOS review. Paperwork (A2 to A6) must be done before the matching slice reaches "live".

### 7.2 Test plan (deterministic first, USD 0 until the live smoke tests)

| Channel | Offline, in CI (no network) | Sandbox end to end (scripted + manual) |
|---|---|---|
| Engine | pure tests of the state machine (every row of 3.3), **property test: any ordering and duplication of a recorded event stream ends in the same entitlement as one reconcile**, anchor rules (renew, upgrade, resubscribe), claw-back floor and strikes, `credit_scale` 1 and 10, one-active-subscription and duplicate handling, moto DynamoDB and SQS | n/a |
| Apple | JWS fixtures signed with a **test CA** and a verifier configured with that root (the library takes the roots as input); notification fixtures for every type in 3.4; env mismatch and bundle mismatch rejects | TestFlight Beta build on QA + 3 sandbox accounts: buy each plan, accelerated renewals (monthly renews in minutes; Settings > Developer sandbox controls, W), upgrade, downgrade, cancel, expiry, **failed renewal into grace and billing retry** (Apple's sandbox failing-renewal test), Ask to Buy, interrupted purchase, restore on a second device, restore under a different VideoMK account (expect 409), refund request flow, deletion with a live subscription |
| Google | recorded `subscriptionsv2` JSON and RTDN payloads for every type in 3.5; OIDC token verification with a test key; acknowledge and consume called once; pending-to-purchased | licence testers on the internal track against QA: buy, renew (test renewal rates are accelerated, **M**), upgrade and downgrade replacement modes, cancel, hold (test card that declines), pending (slow test card), refund from the console, restore after reinstall, a purchase with the wrong obfuscated id |
| Stripe | webhook payloads built and signed with a test secret; replay and tolerance tests; duplicate event ids; out-of-order events | test mode on QA with **test clocks**: card success, 3-D Secure (`4000 0025 0000 3155`), decline (`4000 0000 0000 9995`), a dispute card, renewal x3, upgrade via the portal, cancel at period end, refund from the Dashboard, withdrawal button |
| Cross-channel | the two-subscription race and the neutral wording | a person subscribes on web then opens each app (no buy button), then tries to buy on the second store anyway (duplicate handling) |

### 7.3 "Ready to charge" and launch gates (all must be true, per channel)

1. **Prod Bedrock quotas fixed** and one paid-plan video rendered end to end on prod (blocker today).
2. All sandbox scenarios above pass on QA, recorded with `scripts/record_test_run.py --manual`; reconcile shows zero mismatches over 3 days of test traffic.
3. Stage secrets and webhooks configured on prod; Apple test notification, Google test message and a Stripe test event delivered to **prod**; alarms and the SNS email confirmed by a deliberate failure.
4. Legal sign-off (A18) and the pages live: Terms, Privacy, refund policy, EULA link, delete-account page, **in en and es**.
5. Store side: Apple review passed with IAP visible and working; Play production release approved; Stripe account activated; Small Business Program and Managed Payments decisions made.
6. Deploy prod with every `purchases_*_on` knob **off**, then turn one channel on at a time; **live smoke test with the owner's own card on each channel** (buy, see credits and plan, refund, see credits removed), watching the revenue report and alarms.
7. No client mentions another channel (a grep test over the three code bases for the forbidden strings in 4.5 runs in CI).

## 8. Open risks (what could still bite)

| Risk | Why | Mitigation |
|---|---|---|
| Apple questions plan credits that expire | 3.1.1 text on expiring credits targets purchased currency; ours are a subscription allowance | wording, review notes, packs never expire; accept one review round |
| Apple dormant-feature rule | a purchase UI that only some users see | live in the review build, demo account with a plan |
| Google one-time fee (25 %) | packs nets less on Google | packs priced above Max per credit; revisit if Google's fee page changes |
| EU withdrawal law moving (CJEU July 2026; withdrawal button; a Commission proposal to ease pre-contract duties is pending) | counsel needed | 14-day goodwill refund on web, two consent boxes, withdrawal button, Managed Payments |
| Managed Payments declined or fee high | eligibility review | Stripe Tax fallback with registrations |
| Sandbox grants on prod | App Review needs them | env flag, cap of 50 credits once per account, excluded from revenue |
| Duplicate subscription on Apple | we cannot refund it | prevention in UI and server, banner and alert |
| The existing Play upload service account sits in another business's project | billing access should be separate | new dedicated project and service account (A7) |
| Stripe fee for Managed Payments unknown | not on the pages read | ask Stripe before Q1 is answered; margins in 2.3 exclude it |

## 9. Sources (read 30 Nov 2026 unless marked)

Apple: App Review Guidelines https://developer.apple.com/app-store/review/guidelines/ (first 100,000 of 114,384 characters; **the 'last updated' date is not on the page**; sections 2.1, 2.3.2, 2.3.10, 2.5.19, 3.1.1 to 3.1.5, 4.8, 5.1.1 read). Subscriptions https://developer.apple.com/app-store/subscriptions/ . Account deletion https://developer.apple.com/support/offering-account-deletion-in-your-app/ . Notification types https://developer.apple.com/documentation/appstoreservernotifications/notificationtype.md . Responding and retries https://developer.apple.com/documentation/appstoreservernotifications/responding-to-app-store-server-notifications.md . ASSN V2 https://developer.apple.com/documentation/appstoreservernotifications/app-store-server-notifications-v2.md . appAccountToken https://developer.apple.com/documentation/storekit/transaction/appaccounttoken.md . sync() https://developer.apple.com/documentation/storekit/appstore/sync().md . Sandbox https://developer.apple.com/documentation/storekit/testing-in-app-purchases-with-sandbox.md . Offer codes and transaction listener https://developer.apple.com/documentation/storekit/supporting-subscription-offer-codes-in-your-app.md . Agreements https://developer.apple.com/help/app-store-connect/manage-agreements/sign-and-update-agreements . Server library https://github.com/apple/app-store-server-library-python . ASC API subscription pages (search listing only): https://developer.apple.com/documentation/appstoreconnectapi/managing-auto-renewable-subscriptions.md , .../creating-auto-renewable-subscription-groups.md , .../configuring-subscription-prices-across-territories.md . Small Business Program https://developer.apple.com/app-store/small-business-program/ (search snippet only). US link-out status (secondary): https://www.techtimes.com/articles/330796/20261116/apple-supreme-court-contempt-epic-says-27-link-fee-defied-order-solicitor-general-disagrees.htm , https://www.revenuecat.com/blog/growth/apple-anti-steering-ruling-monetization-strategy .

Google: Billing Library release notes https://developer.android.com/google/play/billing/release-notes . Deprecation https://developer.android.com/google/play/billing/deprecation-faq . Integrate https://developer.android.com/google/play/billing/integrate . Getting ready https://developer.android.com/google/play/billing/getting-ready . RTDN reference https://developer.android.com/google/play/billing/rtdn-reference . Payments policy https://support.google.com/googleplay/android-developer/answer/9858738 . Subscriptions policy https://support.google.com/googleplay/android-developer/answer/9900533 . Service fees https://support.google.com/googleplay/android-developer/answer/112622 . US external content links https://support.google.com/googleplay/android-developer/answer/16470497 (search result). API: https://developers.google.com/android-publisher/api-ref/rest/v3/purchases.subscriptionsv2 and https://developers.google.com/android-publisher/api-ref/rest/v3/monetization.subscriptions .

Stripe: webhooks https://docs.stripe.com/webhooks . Subscription webhooks https://docs.stripe.com/billing/subscriptions/webhooks.md . Customer portal https://docs.stripe.com/customer-management.md . Managed Payments https://docs.stripe.com/payments/managed-payments.md , .../eligibility.md , .../how-it-works.md . Tax in Checkout https://docs.stripe.com/tax/checkout.md .

Law: UK CCR 2013 reg. 37 https://www.legislation.gov.uk/uksi/2013/3134/regulation/37 . EU Directive 2011/83/EU Art. 16 https://www.legislation.gov.uk/eudr/2011/83/article/16 (search result). EU withdrawal button https://www.williamfry.com/knowledge/world-consumer-rights-day-part-3-mandatory-withdrawal-button-coming-june-2026/ (secondary). CJEU C-234/25 https://www.insideprivacy.com/consumer-protection/cjeu-decides-when-streaming-subscriptions-are-subject-to-the-right-of-withdrawal/ (secondary).

**Not verified (marked M above), check before relying:** App Store Server API endpoint paths (the Apple page returned only its title); that first in-app purchases must be submitted together with an app version; the exact App Store Connect menu names for the in-app purchase key and the notification URLs; sandbox renewal speeds; Google grace-period and hold lengths and test-renewal speeds; the Play service-account permission names and the Play subscriptions deep link; Stripe Managed Payments fee; Google fee detail (secondary sources conflict); Apple price points for UK and EU; whether the existing App Store Connect API key may create subscriptions; the EU Art. 16(m) text beyond the quoted clause.
