# Pro to Max upgrade fails in Google Play's sheet (R546, 5 Dec 2026)

Owner (licence tester, prod build 484803/484804): bought Pro (works); in Plans chose Max monthly; Google Play's own bottom sheet showed "Error / Server error / OK". Our prod pay Lambdas (`videomk-prod-pay-gapi`, `-api`) saw no request, so the failure is before our server.

## What the app passed (read from the code, proven)

`PlansController.buy` -> `PlayBillingGateway.launch` -> `RealPlayClient.launch`:
* product details of `videomk_max`, offer token of the Max monthly base offer (from Play's own query, so correct for the new product);
* `SubscriptionProductReplacementParams(oldProductId = "videomk_pro", replacementMode = CHARGE_PRORATED_PRICE (2))` on that product;
* `setObfuscatedAccountId(hash)` once; billing library 9.1.0 (`libs.versions.toml`);
* **no `SubscriptionUpdateParams`: the old purchase token was found by the app (`replaceToken`), carried in `PurchaseRequest`, and then dropped by the gateway** (the code comment and the slice 2 doc, section 7 point 3, said "not a token: Play finds the old purchase by product", read from bytecode, never confirmed on a device).

## What Google's documentation says (developer.android.com, "Upgrade, downgrade, or change subscriptions", fetched 5 Dec 2026)

"Use SubscriptionProductReplacementParams for replacement (preferred)": `setSubscriptionProductReplacementParams()` sets old product id and the item-level mode, **and "the existing purchase level update params `BillingFlowParams.setSubscriptionUpdateParams()` should be constructed with `setOldPurchaseToken()`"**. The code sample sets both. Other rules checked against us: changing between two different subscription products is allowed (all subscriptions of the app can be replaced, no "group" concept); `CHARGE_PRORATED_PRICE` is valid for auto-renewing to auto-renewing across products (the restricted mode lists apply to prepaid plans and to base-plan switches inside one product); `KEEP_EXISTING` needs the same product (we never use it); mode numbers are the new set (2 and 5, pinned by a test). Pro monthly to Max monthly has the same billing period, no period rule applies.

## Most likely cause (inferred, not proven on a device)

The missing old purchase token. Play received a replacement for another product without the purchase being replaced and answered a generic ERROR in its own sheet ("Server error"); the call itself returned OK, which is why neither our log nor our server saw anything. Other candidates ruled out by the code: wrong mode (valid), Pro offer token for Max (token comes from Max's own details), obfuscated id twice (set once), period mismatch (none). Not excluded: a licence-tester or Play Console side issue (for example a subscription setting for replacement, or a propagation delay like the permission one on 4 Dec); the new log line will say.

## Fix (Android, this commit)

* `launch` now also sends `SubscriptionUpdateParams.setOldPurchaseToken(token)` for a plan change (Upgrade: `CHARGE_PRORATED_PRICE`; downgrade or yearly to monthly: `DEFERRED`; mapping unchanged). A first purchase sends neither.
* Visibility: the failed launch and the listener's error now log the response code AND Play's debug message (`billing launch: error (6) debug="..."`), with any run of 24+ token-like characters replaced by `[x]`, 200 characters at most. Tokens and account ids are never logged. `DEVELOPER_ERROR`, `ERROR`, `SERVICE_UNAVAILABLE`, `ITEM_UNAVAILABLE` already map through `PlayMapping.classify`.
* Failure path: any failed plan change (no held token, launch refused, Play error event) shows "We couldn't start the change. Nothing was charged. Try again in a moment." (en, es, ko, ja; ko and ja in docs/I18N_KO_JA_REVIEW.md) with a Dismiss button; the sheet stays usable (`canBuy` true), no restore loop. While a pending purchase marker exists the R545 card replaces the plan list, so no second purchase is offered. A failure sheet error never shows the generic purchase-confirm text for a change.
* Note: Play's own error dialog (the sheet) cannot be intercepted; it only closes with OK. If it still appears, the debug line of the listener (when Play sends one) is the evidence.

## Server (checked, no change, no deploy)

`pay_google.prepare` returns `current` from the effective entitlement (plan, interval) while the plan is active or in grace, which is what the app uses to pick mode and the old product. `snapshot` reads `linkedPurchaseToken` into `SubUpdate.replaces`, `change_at = start` for a linked purchase, and the engine ends the old row at once (backend tests in `backend/tests` using `pay_fakes.py` cover linked upgrades). Nothing in the server was involved in the failure: no request arrived.

## Tests

`PlayBillingGatewayTest` (old token reaches the port for a change, none for a first purchase, debug line sanitised, listener debug), `PlayBillingTest` (change failure words, sheet stays usable, strings in four languages). 94 Android unit tests in the three Play suites pass offline (recorded, USD 0).

## Licence-tester retry steps (owner)

1. Install the next build (the lead builds it). Sign in with the licence-tester account that holds Pro (or buy Pro first).
2. Open Plans, choose Max monthly, tap the button. Expect Play's sheet showing the change with a prorated charge (test card, nothing real is charged).
3. Confirm. Expect "Setting up your plan", then "You're on Max"; Credits shows Max.
4. If Play's sheet shows an error again: note the exact time and tell the lead; the app log (`adb logcat -s PlayBilling`) has the code and Play's debug text. Do not retry many times.
5. Also try Max to Pro (a downgrade): Play says the change happens at the renewal (test renewals are minutes long).
Unverified until step 3 passes: whether Play accepts the change for licence testers on prod.
