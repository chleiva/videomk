# Payments slice 3: Apple in-app purchase, StoreKit 2 (R282, 30 Nov 2026)

**Status: SERVER AND iOS BUILT AND TESTED, SIMULATOR BUILD PASSES, NOT DEPLOYED, NOT RUN AGAINST APPLE, SWITCH OFF.** Branch `payments-slice3` (from `6a8b780a`, the slice 2 tip plus the Android billing gateway). Design: `docs/PAYMENTS_DESIGN_2026-11-30.md` (R266) sections 3.4 and 4. Slices 1 and 2: `docs/PAYMENTS_SLICE1_2026-11-30.md` (R279), `docs/PAYMENTS_SLICE2_2026-11-30.md` (R280). No Apple API call was made, no App Store Connect access was used, no key was read, no AWS write happened, no TestFlight upload, no archive. Spend USD 0.00. (One thing was read on the web: Apple's public documentation pages for the notification types, section 8. That is documentation, not an Apple service call.)

**`purchases_apple_on` stays off until the sandbox script in section 7 has passed on QA.** With it off the server answers 501 on every Apple route, the plan answer says `purchases.apple: false`, and the iPhone app draws no plans entry and makes no StoreKit request of any kind.

## 1. What is built

| Part | Where | What it does |
|---|---|---|
| Signature check | `backend/lambdas/common/pay_apple_jws.py`, `pay_apple_roots.py` | Real ES256 and X.509 chain verification of every Apple-signed string (section 2). |
| Apple adapter | `backend/lambdas/common/pay_apple.py` | Decoder (signature, bundle id, environment, app Apple id), App Store Server API client, status to engine state mapping, notification mapping, verify and prepare. Feeds the SAME engine (`pay_engine.SubUpdate`, `apply_update`, `refund_plan`, `reverse_plan_refund`). Nothing forked. |
| Owner routes | `lambdas/pay_apple_api.py` | `POST /users/{id}/purchases/apple/prepare`, `.../verify`, `.../restore` (Cognito, owner only). 501 `purchases_unavailable` while the knob is off. |
| Notification receiver | `lambdas/pay_apple_hook.py` | `POST /purchases/webhooks/apple`. Verifies the JWS, bundle id and environment, queues, 200. Fails closed. |
| Worker and reconcile | `pay_worker.py`, `pay_reconcile.py` | The one queue and worker now also handle `channel: apple`. The daily reconcile re-reads every live App Store subscription and repairs. |
| Catalogue and switch | `common/pay_catalog.py` (`by_apple`), `common/plans.py` | `purchases.apple` is true only when `purchases_apple_on` is on AND `pay_api_base` is set. |
| Pay stack | `backend/pay_stack.py`, `app.py` | Apple pieces behind `-c payApple=1`: **65 resources without, 85 with** (+20: 2 functions with roles, policies, log groups and permissions, 2 integrations, 2 routes, 5 alarms, the layer). **Nothing added to the main stack.** |
| iOS core | `Packages/VideoMKCore/.../Payments.swift` | `StoreGateway` and `PayAPI` protocols, `PlansController` (the whole purchase state machine), `PlansText` (the words and the subscription disclosure), `PurchasesInfo` (read from `capabilities.purchases`, off by default), `ApplePayAPI`, the durable `PendingTransactions`. |
| iOS app | `VideoMK/StoreKitGateway.swift`, `PlansSheet.swift`, `AppModel.swift`, `WalletView.swift`, `DeleteAccountView.swift` | The only StoreKit file; the plans sheet; the entry row in the Credits sheet; the deletion warning. |
| StoreKit test file | `mobile/ios/StoreKitTesting/VideoMK.storekit` | The four subscriptions for Xcode. Wired only into the `VideoMK` scheme (Debug run and test). Not in the TestFlight archive scheme, not in the app bundle (it sits outside the app's sources). |
| Strings | `Localizable.xcstrings` | 48 `pay.*` keys, English and Spanish. |

## 2. How the signatures are really checked, and the dependency

**Path taken: the real check, with `cryptography`, not the standard library.** A correct check needs ECDSA over P-256 AND P-384 and X.509 parsing. Slice 2 got away with the standard library for RS256 because RSA is a modular power; elliptic-curve code written by hand has no place in a payment gate, so it was not written.

* **Dependency:** `cryptography==43.0.3`, which is already `backend/layers/apple_deps/requirements.txt` (the layer built for App Attest, DeviceCheck and Sign in with Apple revoke, linux x86_64, Python 3.12, by `backend/layers/build_layer.sh apple_deps`). It is the ONLY dependency; no JWT library, no Apple server library, no `requests`.
* **How it reaches the Lambda:** `pay_stack.py` creates one `LayerVersion` from `layers/apple_deps` and attaches it to exactly four functions: `ahook`, `aapi`, `worker`, `reconcile`. The stack refuses to synthesise with `-c payApple=1` if the layer was not built (`Apple layer not built ...`). The other pay functions get no layer. `cryptography` is imported inside the functions, so a function without the layer raises `crypto_unavailable` and accepts nothing (a test proves it).
* **Built and tested against it:** the project venv has `cryptography 50.0.2`; every verifier test runs against it with a test CA built at test time (root P-384, intermediate P-384 with Apple's marker OID and CA flag, leaf P-256 with Apple's marker OID). The code uses only calls present in both 43 and 50 (`load_der_x509_certificate`, `verify_directly_issued_by`, `not_valid_before_utc`, ECDSA verify). The 43.0.3 layer itself was NOT built here (it needs the network); build it once before the first deploy.
* **What is checked, in order:** three base64url parts; header `alg` exactly ES256; `x5c` exactly three certificates; the root in the chain is byte for byte one of OUR trusted roots (Apple Root CA G3, bundled as public data in `pay_apple_roots.py` and pinned by its SHA-256 `63343abf...3e9179`, which is Apple's published value; the loader refuses a changed file); intermediate issued by root and leaf by intermediate (name and signature); all three certificates inside their validity at the effective time (the payload's `signedDate`, never more than 5 minutes in the future); Apple's marker OIDs on leaf (`1.2.840.113635.100.6.11.1`) and intermediate (`1.2.840.113635.100.6.2.1`); intermediate is a CA, leaf is not; leaf key is P-256; the ES256 signature (raw r||s) over `header.payload`.
* **Not done:** online revocation (OCSP) checks, which Apple's own libraries also leave off by default. This is acceptable because a notification or a client transaction is only a hint: before anything is granted the server asks the App Store Server API over TLS, and that answer's signed transactions are verified again.
* **Honest limit:** this is a purpose-built verifier, not Apple's `app-store-server-library`. The OIDs and the leaf and intermediate rules are from my memory of that library and Apple's chain layout (M, not verified against a real Apple chain: no real call was allowed). The first real sandbox notification is the proof; if it is refused with `missing_apple_oid` or `bad_chain_signature`, the log line `PAY_APPLE_NOTIFICATION_REJECTED reason=...` says which rule. If the owner prefers Apple's library, `JwsVerifier.verify` is the one function to replace; the library needs `cryptography`, `PyJWT`, `requests`, `attrs`, `pyOpenSSL`, `cattrs` in the layer (larger, more to review).

## 3. Server behaviour

* **Account link.** `appAccountToken` IS the account id (the Cognito sub is a UUID). `prepare` returns it and writes `LINK#APPLE#USER#<id>`. `verify` refuses a transaction whose token is another account's (409 `belongs_to_another_account`) or missing (400 `verification_failed`; the design's "first caller may claim it" rule is not built).
* **A notification may only create a subscription row for an account that already opened the plans screen** (the LINK above). The token is chosen by the buyer's app, so without this rule someone could attach a subscription to a stranger's account id by notification alone.
* **The app never says what it bought.** `verify` decodes the transaction only to find the originalTransactionId and the token; the plan, state and expiry come from Apple's answer to Get All Subscription Statuses (`GET /inApps/v1/subscriptions/{originalTransactionId}`, answers verified too). A test sends a transaction that says Max yearly while Apple says Pro monthly: the account gets Pro monthly.
* **Environments never mix.** A stage has ONE environment: `APPLE_ENVIRONMENT` is `Sandbox` on QA and `Production` on prod (set by the stack). Anything signed for the other one is dropped with 200 and counted (`AppleWrongEnvironment`). Sandbox, Xcode and LocalTesting transactions never reach a Production stage by notification. The one exception is the design's App Review rule: a Production stage accepts SANDBOX transactions sent by the signed-in owner through `verify`, only when `APPLE_ACCEPT_SANDBOX=1` (the stack sets it on prod; `apple_accept_sandbox=False` turns it off), marked `env: sandbox`. Store subscription ids carry the environment (`a_s_...`, `a_p_...`), so a sandbox and a production subscription never share a row. A Production notification must carry OUR app Apple id.
* **Idempotent.** Per `notificationUUID` (a FIFO dedup id and the engine's event table), per originalTransactionId (an older snapshot never overwrites a newer one), and a refund sticks to its own paid transaction. A notification only says which subscription to read again, so duplicates and any order end in the same state as one re-read.

### Notification mapping (types and subtypes read from Apple's documentation on 30 Nov 2026)

| Type / subtype | What the server does |
|---|---|
| SUBSCRIBED (INITIAL_BUY, RESUBSCRIBE) | re-read, apply: active. Resubscribe keeps the anchor |
| DID_RENEW (none, BILLING_RECOVERY) | re-read, apply: new period, anchor kept |
| DID_FAIL_TO_RENEW (GRACE_PERIOD) | re-read: status 4 becomes `grace` until `gracePeriodExpiresDate`, plan stays, no new credits |
| DID_FAIL_TO_RENEW (none) | status 3 becomes `hold`: plan reads Free |
| GRACE_PERIOD_EXPIRED | `hold` |
| EXPIRED (VOLUNTARY, BILLING_RETRY, PRICE_INCREASE, PRODUCT_NOT_FOR_SALE) | `expired`, plan credits removed |
| DID_CHANGE_RENEWAL_STATUS (AUTO_RENEW_DISABLED, AUTO_RENEW_ENABLED) | `renews` flag; rights unchanged |
| DID_CHANGE_RENEWAL_PREF (UPGRADE) | same originalTransactionId, new product: new anchor at the change date, immediate |
| DID_CHANGE_RENEWAL_PREF (DOWNGRADE, none) | the next product is recorded (`next_product`); the plan changes at the renewal with a new anchor |
| OFFER_REDEEMED (none, UPGRADE, DOWNGRADE), PRICE_INCREASE (PENDING, ACCEPTED), RENEWAL_EXTENDED | re-read, apply (the price-increase status is stored) |
| REFUND | plan ends as `refunded`, unused plan credits removed, one strike per transaction. A refund of an older renewal than the one paying now changes nothing. REFUND with subtype SEATS (not sold): ignored |
| REVOKE (Family Sharing, off in our products) | `revoked`, credits removed, no strike |
| REFUND_REVERSED | removed credits come back, then re-read |
| REFUND_DECLINED, TEST, CONSUMPTION_REQUEST, ONE_TIME_CHARGE, RENEWAL_EXTENSION, UNCLAIM_SEATS, EXTERNAL_PURCHASE_TOKEN | acknowledged and counted, nothing changes (consumables and packs are slice 4, consumption data slice 5) |
| any other type | acknowledged and counted (`AppleUnknownType`) |

Apple status to state: 1 active (`autoRenewStatus` 0 means cancelled, ends then), 4 grace (no end date given: strict `hold`), 3 hold, 2 expired, 5 revoked; a transaction with a `revocationDate` is `refunded`; any other status grants nothing. If a notification's expected state differs from the re-read, the re-read wins and `AppleStateSurprise` is counted.

* **Reconcile and alarms.** The daily reconcile reads every live Apple row from the right host (sandbox rows from the sandbox host) and repairs. New alarms: failed events, receiver errors, rejected notifications (20 in 5 minutes), refunds (5 a day), App Store Server API errors (5 an hour). Two live Apple subscriptions on an account raise the existing duplicate alarm; Apple cannot be refunded by the server, so nothing moves (design 3.8: banner and support alert).
* **Not built here:** the weekly "Request a Test Notification" heartbeat call exists as `AppleClient.request_test_notification` but nothing schedules it.

## 4. The iPhone app

* **Shown only when the server says so.** `capabilities.purchases` is parsed leniently into `PurchasesInfo` (default and bundled fallback: off; needs `apple: true` and an https `api_base`). Off: no controller, no listener, no `Product` request, no row in Credits. A server answer of 501 hides it again.
* **The state machine** (`PlansController`, 37 tests with fakes): prices only from StoreKit (`Product.displayPrice`, `price`, `priceFormatStyle`, `subscriptionPeriod`; a product whose period does not match the interval its id names is never offered; prices that cannot be loaded show "Can't load prices right now. Try again." and nothing else); `Product.purchase(confirmIn:options:)` with `appAccountToken`; `Transaction.unfinished` and `Transaction.updates` from the moment the server says on; verified results only (an unverified one grants and sends nothing); pending (Ask to Buy, SCA) grants nothing; user cancelled says nothing; a transaction is written to a durable store BEFORE it is sent and finished with `transaction.finish()` only after the server accepted it (a refusal that cannot change finishes it too so the store does not hand it back forever; a network loss keeps it unfinished and it is sent again at the next start, quietly); `currentEntitlements` at start and resume, quietly, at most every 30 seconds; explicit Restore Purchases (`AppStore.sync()` only from the tap, then what the store holds is sent); upgrade and downgrade are the store's own (`PaySkus.rank`: max yearly 4, max monthly 3, pro yearly 2, pro monthly 1); a plan bought outside the app shows neutral text and no buy button; sign-out forgets everything of the account.
* **Plans sheet** (`PlansSheet.swift`), content as the Android one: Free as current state, Monthly | Yearly, Pro and Max rows (the full price charged large, a yearly plan's month small), one primary button, then Apple's disclosure block: title and length ("Pro, 1 month subscription"), price per period, what each period includes, that plan credits are an allowance that can expire, auto-renewal until cancelled, how payment is charged, how to cancel; Restore purchases; Manage subscription (`AppStore.showManageSubscriptions`); Request a refund (`Transaction.beginRefundRequest`); Terms of Use and Privacy Policy links (`legal.terms_url`, `legal.privacy_url`). VoiceOver: rows are buttons with a combined label and the selected trait, state changes are announced; Dynamic Type through the app's role fonts; 44 pt targets, rows 64 pt.
* **Deletion** (Apple 5.1.1(v)): if the account holds an App Store subscription the delete screen says "Deleting your account does not cancel your subscription. Billing continues until you cancel it." with Manage subscription.
* **Words:** English and Spanish, plain, no dashes as punctuation, no "Beta", no "Coming soon", no mention of the web, another store or another way to pay, no price typed by us (a test scans every `pay.*` string).

## 5. Where this differs from the design, and SDK facts (checked in the iOS 26.5 StoreKit swiftinterface)

1. `Transaction.currentEntitlement(for:)` is deprecated since iOS 18.4; `Transaction.currentEntitlements` is current and is what is used.
2. `Product.purchase(options:)` exists, but the scene variant `purchase(confirmIn: some UIScene, options:)` (iOS 17) is used (iOS 18.2 adds a `UIViewController` variant); deployment target is 17.
3. `showManageSubscriptions` and `beginRefundRequest` need a `UIWindowScene`; the gateway takes the foreground active one.
4. `jwsRepresentation` is on `VerificationResult<Transaction>` (the signed string the server needs); the account token is `Product.PurchaseOption.appAccountToken(_:)` and comes back as `Transaction.appAccountToken`, as the design says.
5. Notification types and subtypes: Apple's table lists more than the design: `RENEWAL_EXTENSION` (SUMMARY, FAILURE), `UNCLAIM_SEATS`, `EXTERNAL_PURCHASE_TOKEN`, `OFFER_REDEEMED` with UPGRADE and DOWNGRADE, `REFUND` with SEATS, `DID_CHANGE_RENEWAL_PREF` with INCREASE_QUANTITY and DECREASE_QUANTITY. All are mapped (section 3).
6. The design said verify with Apple's official server library; this slice uses the purpose-built verifier of section 2 (one dependency instead of six).
7. Routes: `/users/{id}/purchases/apple/{prepare|verify|restore}` on the pay stack's API (as slice 2), not `.../purchases/apple`. `verify` takes `signed_transaction` (or a one-item `signed_transactions`); `restore` takes up to 10.
8. Secret name is `videomk/<stage>/pay/apple` (the brief), not `.../apple_iap`.
9. The sandbox credit cap (design 3.4) is NOT built (as for Google). A sandbox purchase on a Production stage gives the plan like any other, marked `env: sandbox`.
10. `Product.purchase` on a downgrade: I do not know whether StoreKit answers `.success` or `.pending`. The app handles both: a pending answer while moving to a lower plan says "Your plan will change when the current period ends." Verify in the sandbox (test T6).

## 6. What the owner must do (design A2, A3, A10 to A13), with the names to use

| # | Action | Where | Name to use |
|---|---|---|---|
| A2 | Sign the Paid Applications Agreement (Account Holder only) | App Store Connect > Business > Agreements | Paid Apps |
| A3 | Banking and tax; apply to the Small Business Program before the first sale | App Store Connect > Business; developer.apple.com/app-store/small-business-program | |
| 1 | App record exists (VideoMK, bundle id `com.videomk.app`); note its numeric **Apple ID** (App Information > General Information) | App Store Connect > Apps | `app_apple_id` of the secret |
| A12 | Subscription group | App > Monetization > Subscriptions | group reference name `videomk plans` |
| A12 | Four auto-renewable subscriptions in that ONE group. Levels (rank, 1 is highest): **1 Max Yearly, 2 Max Monthly, 3 Pro Yearly, 4 Pro Monthly** so every move up or from monthly to yearly is an upgrade (immediate) and every move down is a downgrade (at renewal) | same | below |
| | Product ids and durations (never reuse or rename an id) | | `com.videomk.app.pro.monthly` 1 month; `com.videomk.app.pro.yearly` 1 year; `com.videomk.app.max.monthly` 1 month; `com.videomk.app.max.yearly` 1 year |
| | Launch prices, USD base: Pro 14.99 a month and 149.99 a year; Max 39.99 a month and 399.99 a year. By hand for the UK (12.99, 129.99, 34.99, 349.99 GBP) and the EU (14.99, 149.99, 39.99, 399.99 EUR) as in the design; others converted by Apple. Apple's real price points may not hit these exactly: the app shows whatever Apple charges | same | |
| | Localised display names and descriptions in English and Spanish: "Pro monthly" and so on; the description says it is a plan with a monthly allowance of credits (never "buy 300 credits a month") | same | |
| | Family Sharing OFF (it cannot be turned off later). No introductory offer, no free trial. Billing Grace Period ON, 16 days, for all renewals | same | |
| | A review screenshot of the plans screen for each product (Apple asks for one; the first products are submitted together with an app version, M) | same | |
| A10 | Create the **In-App Purchase** key (not the TestFlight upload key); note **Key ID** and **Issuer ID**; the `.p8` downloads once | App Store Connect > Users and Access > Integrations > In-App Purchase (menu name M: verify) | key name `videomk-pay` |
| A11 | App Store Server Notifications **version 2** URLs: Production URL = the **prod** stack's `AppleWebhookUrl` output; Sandbox URL = the **QA** stack's `AppleWebhookUrl` output | App > App Information > App Store Server Notifications (M: verify) | |
| A13 | Three Sandbox Apple Accounts | Users and Access > Sandbox > Test Accounts | |
| | Update the App Privacy answers (Purchases) and the store description ("Free plan; Pro and Max are optional subscriptions"); put the Terms of Use link (the app links `legal.terms_url`; either use Apple's standard EULA or make sure our Terms carry Apple's minimum clauses) and the Privacy Policy link in the metadata | App Store Connect > App Information / Distribution | |

**The secret** `videomk/<stage>/pay/apple` (Secrets Manager, one per stage; the stack can read only that name; never in the repo):
`{"issuer_id": "<Issuer ID>", "key_id": "<Key ID>", "private_key": "<the full text of the .p8 file>", "bundle_id": "com.videomk.app", "app_apple_id": "<numeric Apple ID>"}`.
The environment (Sandbox or Production) is not in the secret: the stack sets it per stage.

## 7. Switching on, per stage, and the sandbox script

**Switch on (QA first):**
1. `backend/layers/build_layer.sh apple_deps` (needs the network once; builds `cryptography` for linux x86_64).
2. Create the secret above.
3. `cdk deploy videomk-qa-pay -c stage=qa -c pay=1 -c payApple=1 [-c payAlertEmail=...]` (add the same `-c` flags the slice 1 and 2 deploys used). Prod: the same with `stage=prod`; it becomes `Production` and accepts App Review's sandbox purchases through `verify`.
4. Put the stack's `AppleWebhookUrl` in App Store Connect (A11). On QA click "Request a Test Notification" in App Store Connect: the log shows `AppleTestNotification` (this proves the chain check against Apple's real root).
5. `plans_admin.py config set pay_api_base <the stack's PayApiUrl>` (already set if the web or Android is on), then `plans_admin.py config set purchases_apple_on true`. Off again: `... false`; the app hides the entry on its next capabilities answer.
6. Prod: only after the QA script passes, App Review has the demo account (section 9), the prod Bedrock quota blocker is fixed, and legal sign-off (A18) is done.

**Sandbox script (TestFlight Beta build on QA, three Sandbox Apple Accounts; record with `scripts/record_test_run.py --manual`):**
T1 Plans sheet shows four prices from Apple, none typed by us; no price when Airplane Mode (message and Try again). T2 Buy Pro monthly: sheet, "Setting up your plan", "You're on Pro", credits arrive, the Credits row shows it. T3 Cancel at the Apple sheet: nothing happens. T4 Ask to Buy (child sandbox account): "Waiting for approval", then approval: the plan appears without opening the sheet. T5 Kill the app right after paying (before the server answers): reopen: plan is set, nothing lost. T6 Upgrade Pro to Max and monthly to yearly (immediate, new anchor, one live subscription), downgrade Max to Pro (changes at the renewal; what did StoreKit answer?). T7 Accelerated renewals (Settings > Developer > Sandbox): renews, credits keep their weekly release. T8 Turn off auto-renew in Subscriptions: "ends on" date, plan stays, then expires. T9 Failed renewal into billing grace (16 days) then billing retry: plan stays in grace, then Free. T10 Restore Purchases on a second device and on a reinstall; and under a DIFFERENT VideoMK account: "This purchase belongs to another VideoMK account." T11 Request a refund from the sheet; refund granted: plan ends, unused credits removed. T12 Delete account with a live subscription: the warning and Manage subscription appear. T13 Switch `purchases_apple_on` off: entry disappears, nothing asked of StoreKit. T14 Alarms: send a bad notification (curl with a made-up body): 401, `WebhookRejected` counted.

## 8. Tests

* Server: `test_pay_apple_jws_r282.py` (32: every way a JWS can be wrong, real ES256 and chain with a test CA, the pinned root), `test_pay_apple_r282.py` (166 across both ledger scales: every status, every notification type and subtype, replay, out of order, duplicate, wrong environment, wrong bundle id, wrong token, no token, tampered JWS, other account, switch off, reconcile), `test_pay_apple_hook_r282.py` (26: receiver and API client), `test_pay_cdk_apple_r282.py` (14: resources, least privilege, secret by name, layer on four functions, routes, alarms). Slice 1 and 2 pay, wallet and plans suites pass; `test_plans.py::test_photos_per_video_follow_the_plan` and `::test_an_unlimited_account_is_held_only_by_the_technical_maximum` fail on the parent commit too (not related). `tests/test_plans_cdk.py` and `tests/test_grace_cdk_r264.py` pass unchanged. `test_pay_switches_r279.py` had one test updated: Apple now follows its own switch like Google.
* iOS: `PaymentsTests.swift` (37). The full package passes (863 tests; one timing test of the media search debouncer failed once under load and passed on the rerun). Simulator build passes. `check_strings`, `check_literals` and `check_brand` pass.
* Not run: the `.storekit` file was not loaded by Xcode or `SKTestSession` (needs Xcode); no StoreKit-hosted test target exists yet.

## 9. Review notes for App Review (to merge into `STORE_COMPLIANCE_AUDIT` D1)

```
PURCHASES. VideoMK has a free plan and two optional auto-renewable subscriptions, Pro and Max, each monthly or yearly, sold only
through in-app purchase in one subscription group ("videomk plans"). Each plan comes with a monthly allowance of credits that is released
week by week; it is an allowance of the subscription, not a purchase of currency. There are no other purchases and no trial.

HOW TO REACH IT: sign in with the demo account, tap the credits balance on the home screen, then tap "Plans". The screen shows the four
prices from the App Store, the subscription terms, Restore purchases, Manage subscription, Terms of Use and Privacy Policy.

TESTING: purchases use the App Store sandbox. Sandbox Apple Account: [email] / [password]. Choose Pro, tap "Choose Pro", confirm in the
Apple sheet; the plan appears within seconds. The demo account [email] / [password] already has a Pro plan so every paid feature can be seen
without paying; to see the purchase flow, use the second demo account [email] / [password], which has none.
Restore Purchases is on the same screen. Manage subscription opens Apple's own sheet.

Account deletion (Settings > Delete account) tells people that deleting the account does not cancel an App Store subscription and offers
Manage subscription.
```
(Brackets are the owner's. The demo account with a plan must be set with `wallet_admin.py plan`, never an unlimited account. The purchase screen is live in the review build: no flag hides it from the reviewer, guideline 2.5.19.)

## 10. Assumptions where the design was silent

1. Route shape, verify body and the small verify answer (`result`, `state`, `plan`, `plan_state`, `managed_by`) follow slice 2; the app refreshes its wallet afterwards.
2. App Store Server API facts used from memory, to be confirmed by the first real call (M): hosts `api.storekit.itunes.apple.com` and `api.storekit-sandbox.itunes.apple.com`; `GET /inApps/v1/subscriptions/{transactionId}` accepting an original transaction id; `POST /inApps/v1/notifications/test`; status values 1 to 5; JWT claims `iss`, `iat`, `exp` (at most 60 minutes), `aud=appstoreconnect-v1`, `bid`; the field names of the signed transaction and renewal info (`originalTransactionId`, `appAccountToken`, `expiresDate`, `revocationDate`, `autoRenewStatus`, `gracePeriodExpiresDate`, `autoRenewProductId`, `priceIncreaseStatus` ...) and that dates are milliseconds.
3. `verify_per_hour` is 20 (a constant, as for Google). The verify route is rate-limited per account.
4. Billing grace with no `gracePeriodExpiresDate` in the renewal info is treated as no rights.
5. Plan credit numbers are not shown in the app (the app has no catalogue; the design forbids typing numbers the server owns), as on Android.
6. The product ids are written in the app (`com.videomk.app.<plan>.<interval>`), as Android writes its own; prices, periods and currency never are.
7. The Lambda reserved concurrency of the new functions (5 and 10) adds to the 33 of slices 1 and 2; the account needs at least 100 unreserved executions (the default 1,000 is fine).

## 11. What is not built

Credit packs and consumables (`ONE_TIME_CHARGE`, `CONSUMPTION_REQUEST` answers, slices 4 and 5), the sandbox credit cap, the claim rule for transactions without a token, the weekly test-notification schedule, the App Store Server Notifications history catch-up, Family Sharing (off), offer codes and promotional offers (none sold), a banner for a grace or hold state inside the app, an StoreKit-hosted UI test, and anything on the web or Android side.
