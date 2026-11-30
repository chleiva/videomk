# Payments slice 2: Google Play Billing (R280, 30 Nov 2026)

**Status: SERVER BUILT AND TESTED, ANDROID BUILT INCLUDING THE REAL PLAY BILLING GATEWAY (JVM-TESTED ONLY, NOT YET RUN ON A DEVICE), NOT DEPLOYED, SWITCH OFF.** Branch `payments-slice2` (from `03a2c981`, the slice 1 tip). Design: `docs/PAYMENTS_DESIGN_2026-11-30.md` (R266) section 3.5 and 4. Slice 1: `docs/PAYMENTS_SLICE1_2026-11-30.md` (R279). No Google call was made, no Play Console or Google Cloud access was used, no AWS write happened, spend was USD 0.00.

**Update 30 Nov 2026 (branch `play-billing-gateway`):** the blocker is gone. `billing-ktx:9.1.0` is in the Gradle cache and declared, and the real `PlayBillingGateway` is written and bound (section 7). It has been compiled, JVM-tested and run through R8, never on a device: **`purchases_google_on` stays off until the licence-tester run (section 8) has passed.**

## 1. What is built

| Part | Where | What it does |
|---|---|---|
| Google adapter | `backend/lambdas/common/pay_google.py` | Play Developer API client (urllib, no SDK, no layer), service-account sign-in, OIDC check of the Pub/Sub push, state mapping, acknowledge, revoke, upgrade and downgrade through linked purchase tokens, refund and revoke claw-back. Feeds the SAME engine (`pay_engine.SubUpdate`, `apply_update`, `refund_plan`). |
| Real RS256 with the standard library | same file | PKCS#8 parse, PKCS#1 v1.5 padding and `pow`. Checked in tests against OpenSSL and `cryptography` (byte-identical signatures). **So no new dependency is needed.** |
| Owner routes | `lambdas/pay_google_api.py` | `POST /users/{id}/purchases/google/prepare`, `.../verify`, `.../restore` (Cognito, owner only). 501 `purchases_unavailable` while the knob is off. |
| Push receiver | `lambdas/pay_google_hook.py` | `POST /purchases/webhooks/google`. Verifies Google's OIDC token, queues, 200. Fails closed. |
| Worker and reconcile | `pay_worker.py`, `pay_reconcile.py` | One queue, one worker for both channels (messages carry `channel`). The daily reconcile re-reads every live Play subscription, repairs, and acknowledges any purchase still unacknowledged. |
| Engine, small and channel-neutral | `pay_engine.py`, `pay_catalog.py` | `SubUpdate.replaces` (the anchor rules read the replaced subscription, and it ends at once, so a plan change is never two live subscriptions); `refund_plan(..., state=)` so `revoked` and `refunded` are both reachable; `pay_catalog.by_google`. Nothing forked; slice 1's 205 tests pass unchanged. |
| Switch | `common/plans.py` | `purchases.google` in the plan and capabilities answers is true only when `purchases_google_on` is on AND `pay_api_base` is set. Apple stays off. |
| Pay stack | `backend/pay_stack.py` | **46 resources before, 65 after (+19)**: 2 functions with roles, policies, log groups and permissions, 2 integrations, 2 routes, 5 alarms. **Nothing added to the main stack** (`tests/test_plans_cdk.py` and `tests/test_grace_cdk_r264.py` untouched and passing). |
| Android | `core/PlayBilling.kt`, `core/PayApi.kt`, `ui/PlansSheet.kt`, `data/PendingTokensPrefs.kt`, `strings_pay.xml` (EN and ES) | The plans sheet and the whole purchase state machine, behind `BillingGateway` and `PayApi`, with fakes in the tests. |

## 2. How it works

* **Account link.** `prepare` returns `HMAC-SHA256(link_key, account id)` cut to 32 hex characters (the obfuscated id the app passes to `setObfuscatedAccountId`) and writes `LINK#GOOGLE#<id>` so a notification can find the account. It also returns `current` (the plan and interval Play runs for the account) so the app knows if a choice is an upgrade or a downgrade.
* **Verify.** The app sends only the purchase token. The server reads it with `purchases.subscriptionsv2.get`; the product, base plan, state and expiry come from Google. The obfuscated id in Google's answer must equal the caller's: another account's is a 409 `belongs_to_another_account`; one with none is `verification_failed` (nothing ties it to an account; it is not acknowledged, so Google refunds it within three days). Then grant (engine), then **acknowledge** (once; a pending purchase is not acknowledged until it is paid). Replays answer `already_granted`.
* **States** (design 3.3): ACTIVE active (renews from `autoRenewEnabled`); CANCELED active until the expiry, not renewing; IN_GRACE_PERIOD grace (Play extends `expiryTime` through it); ON_HOLD and PAUSED hold (no rights); EXPIRED expired; PENDING pending (no rights, no credits); PENDING_PURCHASE_CANCELED expired; a state we do not know grants nothing. A subscription Play replaced (`replacementCancellation`) has ended.
* **Notifications are hints.** Any subscription notification re-reads the token and applies it (idempotent per Pub/Sub message id, and per token state). REVOKED (12) and `voidedPurchaseNotification` (productType 1) end the plan as `revoked` or `refunded` and take back unused plan credits; one strike per order (the refund id is the order id, so Google's two messages for one refund strike once); a refund of an older renewal order than the one paying now changes nothing.
* **Upgrade and downgrade.** Play issues a new token with `linkedPurchaseToken`. The new row replaces the old one: anchor rules of design 3.3 (upgrade, new anchor at the change; downgrade, new anchor at the renewal; same plan, anchor kept), the old row ends at once, no duplicate alarm.
* **Other stage or other app.** One Play topic feeds both stages (design). A token whose obfuscated id is not one of this stage's accounts is counted (`GoogleForeignToken`) and dropped with 200. Another package name is dropped at the receiver.
* **Duplicates.** Two live Play subscriptions are counted (`DuplicateSubscription` alarm). With `-c payDuplicateAction=refund` the reconcile revokes the later one with a full refund (`subscriptionsv2.revoke`) and ends it without a strike.
* **Least privilege** (tested). The receiver can read its secret and send to the queue, nothing else. The owner function has no queue, no scan, no delete. The Stripe functions cannot read the Google secret. No function can delete a plan or read the flags table.

## 3. The Android side

Everything is plain Kotlin behind `BillingGateway` (the Play Billing Library) and `PayApi` (our server), so the full story runs on the JVM: `PlansController` is the state machine.

* **Shown only when the server says so.** The Credits sheet shows a "Plans" row only when `purchases.google` is true and the pay address is known (`PlansEntry.visible`); the bundled default is off and the app is exactly as before. The server answering 501 mid-way hides it again.
* **Prices and currency come from Play** (`StoreProduct`: Play's own formatted price, micros, currency). The full price is the large one; a yearly plan's month is computed from Play's own price and shown small and quiet. A price Play cannot give is not shown at all ("Can't load prices right now. Try again."). A test scans strings and code for typed prices.
* **States**: loading; not available on this device; prices failed with Try again; ready; a plan bought outside the app (no buy button, neutral words, no store named); purchasing; pending ("Waiting for approval..."); setting up; payment received, finishing (token kept); verified ("You're on Pro."); failed with Try again; another account's purchase; nothing found.
* **Tokens are never lost.** A paid token is written to private storage (and committed) BEFORE the call; removed only on an answer; sent again at the next start; a refusal that cannot change (another account, unknown token) drops it. It is on the sign-out wipe list.
* **Upgrade and downgrade**: Play is told the token being replaced and a mode (`UpgradeNow` for a higher plan or monthly to yearly, `AtRenewal` for a lower one).
* **Words**: EN and ES, plain, no dashes as punctuation, no other way to pay named (a test scans for web, sites, other stores, "cheaper", "Beta", "coming soon"), no price typed. TalkBack: rows are `selectable` with a merged spoken description, the message line is a polite live region, targets are at least 48 dp (rows 64 dp, the primary button 56 dp), Material 3 components.
* **No storage link-out remains** in `MediaScreen.kt` on this branch (the design's old finding is already gone); a test keeps `videomk.com` out of it.

## 4. Assumptions where the design was silent

1. **One secret** `videomk/<stage>/pay/google` with five fields, not the design's three names (`google_play`, `google_pubsub`, `link_key`), because the brief named one. Cost: the push receiver can read the service-account key it does not need.
2. **Route shape**: `/users/{id}/purchases/google/{prepare|verify|restore}` on the pay stack's HTTP API (slice 1's pattern), not the design's `.../purchases/prepare` and `.../purchases/google`. The verify body is just `purchase_token`; the design's `product_id` and `kind` are ignored because Google says what was bought.
3. **Verify answers a small body** (`result`, `state`, `plan`, `plan_state`, `managed_by`), not the whole plan view, which lives in the main stack. The app refreshes its wallet afterwards.
4. **A purchase with no obfuscated id is refused.** Purchases from a Play promo code redeemed outside the app carry none; they are refused until a claim rule exists.
5. **Store subscription id = a hash of the purchase token**; the token itself is stored only on that row (needed to re-read it) and never logged.
6. **Licence-tester purchases** (`testPurchase`) are accepted and marked `env: test`. The design's cap (`sandbox_credit_cap`, once per account) is **not built**, as in slice 1.
7. **PAUSED and ON_HOLD both map to `hold`.** Pause is off in the console anyway.
8. **A voided purchase is a whole refund** of the plan period (the plan ends); partial refunds do not exist for subscriptions.
9. **While the knob is off the worker drops notifications** (counted `GoogleOffDropped`, not marked done) and the reconcile does not read Play.
10. **`verify_per_hour`** (20, from the design's knob table) is a constant, not yet a knob.
11. **The plan's credit numbers are not shown in the app**: the app has no plan catalogue today, and the design forbids typing numbers the server owns. The plans sheet says "Includes a monthly allowance of credits, released week by week." Add the numbers once the capabilities carry the catalogue.
12. **Replacement modes**: `UpgradeNow` should map to a prorated charge (`CHARGE_PRORATED_PRICE`) and `AtRenewal` to `DEFERRED`. Confirm both in the licence-tester run (design 7.2); the mapping is the only thing in the gateway that is a choice.
13. **Field names of Google's answers and notifications are from Google's reference as I know it** (M, not verified): no real call was made. Check one real `subscriptionsv2.get` answer at the first licence-tester purchase.
14. **HTTP API throttle** for the push route is 25 per second, burst 50 (the Stripe route's numbers).

## 5. What the owner must do (design A7 to A9, A14, A15)

| # | Action | Where | Name to use |
|---|---|---|---|
| A7a | Create a Google Cloud project | console.cloud.google.com | `videomk-billing` |
| A7b | Enable two APIs | APIs and services > Library | **Google Play Android Developer API** and **Cloud Pub/Sub API** |
| A7c | Create the topic | Pub/Sub > Topics | `play-rtdn` |
| A7d | Let Play publish to it | topic > Permissions > Add principal | `google-play-developer-notifications@system.gserviceaccount.com`, role **Pub/Sub Publisher** |
| A7e | Create the billing service account and a JSON key (stored straight into the Secrets Manager secret, never in the repo) | IAM > Service accounts | `videomk-billing` (a NEW one: never the Play upload account of the other project) |
| A7f | Create the push service account (no roles, no key) | IAM > Service accounts | `videomk-pubsub-push` |
| A7g | Let Pub/Sub sign tokens as it | IAM on `videomk-pubsub-push` | give `service-<project number>@gcp-sa-pubsub.iam.gserviceaccount.com` the role **Service Account Token Creator** |
| A7h | Two push subscriptions on the one topic | Pub/Sub > Subscriptions | `play-rtdn-qa` (endpoint = the QA stack's `GoogleWebhookUrl`) and `play-rtdn-prod` (the prod one). Delivery type **Push**, **Enable authentication**, service account `videomk-pubsub-push@videomk-billing.iam.gserviceaccount.com`, **Audience = the same URL as the endpoint** |
| A8 | Invite the billing service account to Play Console | Play Console > Users and permissions > Invite new users (and Setup > API access to link the project `videomk-billing`) | permissions **View financial data, orders and cancellation survey responses** and **Manage orders and subscriptions** (verify the names at grant time) |
| A9 | Real-time notifications | Play Console > Monetize > Monetization setup | topic `projects/videomk-billing/topics/play-rtdn`, **Send test message**, content **Subscriptions and all voided purchases** |
| A14 | Products (after a build with the Billing Library is on a track) | Play Console > Monetize > Products > Subscriptions | `videomk_pro` and `videomk_max`, base plans `monthly` and `yearly`, grace period on, account hold on, pause off |
| A15 | Licence testers and a closed or internal group | Play Console > Settings > License testing | the owner's test Google accounts |
| | Data safety form: add "Purchase history" and update the privacy text | Play Console > App content | |

**The secret** `videomk/<stage>/pay/google` (Secrets Manager; one per stage; the stack only has permission to read that name):

```
{"service_account": "<the whole JSON key file, as text>",
 "package_name": "com.videomk.app",
 "push_audience": "<the push endpoint URL, exactly as in the subscription's Audience>",
 "push_email": "videomk-pubsub-push@videomk-billing.iam.gserviceaccount.com",
 "link_key": "<40 or more random characters, a different one per stage, never changed after launch>"}
```

`link_key` must never change once people have bought: the obfuscated ids derive from it.

## 6. How to switch it on, per stage (after section 7 is done)

1. Deploy the pay stack as in slice 1 (`python app.py -c stage=<stage> -c pay=1 ...`; optional `-c payGoogleSecret=<name>`). It now has the two Google routes and outputs `GoogleWebhookUrl`, `GoogleSecretName`.
2. Create the secret above. Create the Pub/Sub push subscription for the stage with that URL as endpoint and audience (A7h).
3. In Play Console press **Send test message** (A9): the receiver answers 200 and `GoogleTestMessage` is counted. (While the knob is off the worker drops it.)
4. `plans_admin.py config set pay_api_base <PayApiUrl output> --stage <stage>` (already set if the web is on).
5. `plans_admin.py config set purchases_google_on true --stage <stage>`. **QA first.** The plan and capabilities answers then say `purchases.google: true` with `api_base`, and the Android app shows the Plans row. Production only when the launch gates of design 7.3 are true.
6. Off again: `config set purchases_google_on false`. Nothing else changes.

## 7. The real gateway (built 30 Nov 2026, branch `play-billing-gateway`)

Built against the real signatures read out of the 9.1.0 artifacts in the Gradle cache (`javap` on `billing-9.1.0.aar` and `billing-ktx-9.1.0.aar`), not from memory. Four files in `core/`:

| File | What |
|---|---|
| `PlayBillingMapping.kt` | Pure, JVM-testable. Copies of Play's data (`PlayOffer`, `PlayPhase`, `PlayPurchaseInfo`), `PlayMapping.products` (base offer only, recurring phase only, period must match the base plan name), `classify` (every response code), `purchaseEvents`, `owned`, `launchOutcome`, `replacementMode`, `retryOnce`. |
| `PlayBillingGateway.kt` | `PlayBillingGateway : BillingGateway` over a small `PlayClientPort`: one connection, one retry on a passing failure (service down, network), events from the purchases-updated listener, `releaseIfIdle()`. Tested against a fake port. |
| `PlayBillingAndroid.kt` | The only code that calls the library: `RealPlayClient`, `ForegroundActivity` (weak reference, cleared on pause), `createPlayBillingGateway`. |
| `PlayBilling.kt` (existing) | `PurchaseRequest.replaceProductId`, `PlansController.syncQuiet` (the check at start and resume), a lock around `confirm`. |

**What it does**

* `connect()`: `BillingClient.newBuilder(ctx).setListener(..).enablePendingPurchases(PendingPurchasesParams.newBuilder().enableOneTimeProducts().build()).enableAutoServiceReconnection().build()`, then `startConnection`. Not ready after `BILLING_UNAVAILABLE` or another final code: `connect()` is false ("not available on this device"). A busy service is retried once.
* `products()`: `queryProductDetails` (ktx) for `videomk_pro` and `videomk_max`; per product the offers with `basePlanId` `monthly` or `yearly`, **`offerId == null`**, and a recurring (`INFINITE_RECURRING`) phase whose period is `P1M` or `P1Y`; price, currency and offer token from Play. Trial and intro offers are never sold; a price Play cannot give is not shown (null, "Try again").
* `launch()`: `launchBillingFlow` on the resumed Activity (main thread) with `ProductDetailsParams(details, offerToken)` and `setObfuscatedAccountId`. A plan change adds `SubscriptionProductReplacementParams(oldProductId, mode)` on the product: `CHARGE_PRORATED_PRICE` for `UpgradeNow`, `DEFERRED` for `AtRenewal`. `ITEM_ALREADY_OWNED` from the launch call becomes the `AlreadyOwned` event (a restore).
* Listener: OK with a paid purchase is `Purchased`, pending is `Pending`, `USER_CANCELED` is `Cancelled`, `ITEM_ALREADY_OWNED` is `AlreadyOwned`, every other code is `Failed(<name>)` and is logged as operation, name and number only. OK with no purchases says nothing.
* `owned()`: `queryPurchasesAsync(SUBS)`; suspended subscriptions (account hold) are ignored.
* **The app never acknowledges or consumes** (a test scans the sources and the two interfaces). It sends the token to `verify` only; the server acknowledges.
* **Lifecycle.** No billing object exists while `purchases.google` is off: `AppContainer.billingGateway` is lazy and only the plans controller touches it, which only exists when the server switch is on. With it on, `Root.kt` runs `PlansController.syncQuiet()` when the capabilities say so and on every resume (at most every 30 s): kept tokens are sent again, `owned()` is read, tokens the server has not accepted in this process are verified; no message is shown except "waiting for approval". The plans sheet connects lazily through `load()`. The connection is ended on memory trim (`TRIM_MEMORY_UI_HIDDEN`) unless a Play sheet was opened and has not answered (30 minute limit), and reopened on the next call. The Activity is held weakly by an application-level callback registered at start (it holds no billing object).
* **Manifest.** The library merges in `com.android.vending.BILLING` (a normal permission, no prompt), two `<queries>` intents for the Play service, two non-exported `ProxyBillingActivity` entries and a version meta-data. The app's own manifest is unchanged. With the switch off the app makes no billing connection and nothing in the UI changes.
* **Account switch fixed on the way.** The plans controller was cached per pay address only, so a second account signing in on the same phone would have reused the first account's obfuscated id (a safe 409 on the server, but wrong). It is now cached per pay address and user id, and the old controller stops listening.

**9.1.0 facts that differ from what this section assumed before**

1. `enablePendingPurchases` needs `PendingPurchasesParams` and `build()` throws `IllegalArgumentException` unless `enableOneTimeProducts()` was called, although only subscriptions are sold. `enableAutoServiceReconnection()` exists.
2. The ktx `queryProductDetails` answers `ProductDetailsResult(billingResult, productDetailsList)`; the core call answers `QueryProductDetailsResult` with an `unfetchedProductList`, which the ktx wrapper drops.
3. `SubscriptionUpdateParams` has `setOldPurchaseToken` and `setSubscriptionReplacementMode`, and the mode setter is **deprecated**. The current way is `ProductDetailsParams.setSubscriptionProductReplacementParams(oldProductId, replacementMode)`. It is not a token: Play finds the old purchase by product (Pro to Max, or monthly to yearly of the same product, which the validation in `BillingFlowParams.build()` appears to allow when the old id equals the product being bought; read from the bytecode, confirm on a device). Both cannot be set together.
4. **Same names, different numbers**: legacy `ReplacementMode.CHARGE_FULL_PRICE` is 5 and `DEFERRED` 6; the new set has 4, 5 and a new `KEEP_EXISTING` 6. Using one set's constant with the other's setter would silently pick the wrong mode; a test pins the numbers (`UpgradeNow` is 2, `AtRenewal` is 5 in the new set).
5. There is no "9.0 blocked" response code in `BillingResponseCode` (codes: -3 SERVICE_TIMEOUT, -2 FEATURE_NOT_SUPPORTED, -1 SERVICE_DISCONNECTED, 0 OK, 1 USER_CANCELED, 2 SERVICE_UNAVAILABLE, 3 BILLING_UNAVAILABLE, 4 ITEM_UNAVAILABLE, 5 DEVELOPER_ERROR, 6 ERROR, 7 ITEM_ALREADY_OWNED, 8 ITEM_NOT_OWNED, 12 NETWORK_ERROR). Unknown codes map to a plain failure.
6. `ProductDetails`, `Purchase` and the pricing classes cannot be constructed in a JVM test (package-private constructors reading `org.json`), hence the copy-then-map split.
7. `Purchase` has `getProducts()` (not only the old `getSkus()`), `isSuspended()` and `getPendingPurchaseUpdate()`; `queryPurchasesAsync` takes `QueryPurchasesParams` (product type `SUBS`, `includeSuspendedSubscriptions` defaults to false).
8. New `BillingFlowParams.Builder.setIsOfferPersonalized` exists (left at its default).

**Release build.** `./gradlew --offline :app:minifyReleaseWithR8` passes with no extra keep rule and no missing-class report. The library ships consumer rules (keeps `com.android.vending.billing.**`, `ProxyBillingActivity`/`V2` names and the proto fields); `app/proguard-rules.pro` is unchanged. `lintVitalAnalyzeRelease` passes. No signed bundle was built.

**Still not verified (open)**

* A purchase on a real device with a licence tester: the whole section 8 script, including that `launchBillingFlow` with `SubscriptionProductReplacementParams` really performs Pro to Max, monthly to yearly and the downgrade at the renewal (the old-token path is the fallback if it does not), and whether Play also calls the listener when `launchBillingFlow` itself answers `ITEM_ALREADY_OWNED` (the gateway handles one or two events; the second restore is harmless).
* Behaviour on a device without Play Store or with an old Play Store (expected: "not available on this device").
* A Compose UI test of the plans sheet and a TalkBack pass on a device; none exist yet.

## 8. Licence-tester test script (run on QA when the section 5 steps are done; section 7 is built)

Record the whole run with `scripts/record_test_run.py --manual --result pass --notes ... --artifact ...` (cost USD 0; licence testers are not charged).

1. **Dark check.** Knob off: the Credits sheet has no Plans row; `POST .../purchases/google/verify` answers 501.
2. **Switch on** (section 6). The Plans row appears. Open it: prices come from Play (change the Play price in the console and see it change with no release).
3. **Buy Pro monthly.** Plan is Pro, source google, first weekly credits in the wallet, the purchase is acknowledged (Play Console order shows it), `pay_admin.py status <user>` shows `env: test`.
4. **Replay.** Open the screen again, tap Check my purchases: nothing changes, no second grant.
5. **Kill the network after paying**: airplane mode right after the Play sheet closes. The screen says "Payment received. We are finishing your setup...". Close the app, reconnect, open it: the plan appears (the kept token was sent again).
6. **Upgrade Pro to Max**, then Max monthly to yearly, then **downgrade** Max to Pro: the upgrade is immediate with a new anchor, the downgrade waits for the renewal (test renewals are accelerated). No duplicate alarm.
7. **Cancel** in Play: "Ends on ..., not renewing"; the plan stays to the end date.
8. **Failed renewal**: a test card that declines: grace (plan stays, no new credits), then hold (plan reads Free), fix the card: plan returns.
9. **Pending**: the slow test card: "Waiting for approval", no credits, no acknowledgement; complete it: plan starts.
10. **Refund** from Play Console (Order management): plan ends, unused plan credits removed, one strike if credits were spent; a second notification changes nothing.
11. **Reinstall** the app: sign in, the screen restores the plan (Check my purchases).
12. **Another account**: sign in as a second VideoMK account on the same phone and tap Check my purchases: "This purchase belongs to another VideoMK account."
13. **A plan bought elsewhere** (give the account a plan with `entitlements` source `web` or `admin`): no buy button, the neutral sentence.
14. **Push endpoint**: `curl -X POST <GoogleWebhookUrl>` with no token: 401; send the Play test message: 200. Twenty bad calls fire the `GooglePushRejectedAlarm`.
15. **Spanish**: switch the phone language and read every string of the screen.
16. **Reconcile**: run it once from the console; `checked` counts the Play subscriptions; stop a notification and see the reconcile repair a state next day.

## 9. Not built

* (History) The real `PlayBillingGateway` was missing when slice 2 was first merged; it is built now (section 7), and has not run on a device.
* Play Console products and listing changes (A14, Data safety), the Google Cloud project and the secret (no keys exist).
* Packs (one-time products and consumption), `orders.reviewrefund`, price step-up handling beyond re-reading (slice 4 and 5).
* The grace and hold banner on the Credits and Plan screens (design 4.2), the warning at account deletion that a Play subscription keeps billing (design 3.8), the sandbox credit cap, Compose UI and device tests (only JVM tests were run, in this order: server `tests/test_pay_google_r280.py`, `tests/test_pay_google_push_r280.py`, `tests/test_pay_cdk_google_r280.py`; Android `PlayBillingTest`).

## 10. Tests

| File | What |
|---|---|
| `backend/tests/test_pay_google_r280.py` | Every state mapping, verify (grant, ack once, replay, another account, no id, unknown token, unsold product, pending then paid, ack failure then retry), restore, prepare, owner-only and rate limit, knob off, duplicate message, renewal, grace to hold to recovered, any order of notifications, upgrade with a linked token, downgrade, resubscribe, duplicates, voided and revoked claw-back and strike once, older order, foreign token, other package, test purchase, reconcile (repair, ack sweep, switch off, duplicate revoke). Both ledger scales. |
| `backend/tests/test_pay_google_push_r280.py` | RS256 against OpenSSL and `cryptography`, the service-account sign-in, the API client on a fake transport, the push check (wrong key, audience, email, issuer, expired, alg none and HS256, unknown key, tampered, unconfigured, keys unreachable, rotated key) and the receiver (nothing queued unless authentic, 500 so Pub/Sub retries). |
| `backend/tests/test_pay_cdk_google_r280.py` | 46 to 65 resources, least privilege, the secret by name, public route and throttle, alarms, nothing in the main stack. |
| `mobile/android/.../PlayBillingTest.kt` | The switch, prices from the store, every state of the screen, purchase, cancel, pending, already owned, restore, verify fails then retry, network loss with the token kept and resent, upgrade and downgrade, the server calls on a fake server, strings (EN and ES twins, no dashes, no other way to pay, no typed price). |
