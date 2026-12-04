# Pending purchase: paid at Google Play, not yet confirmed by our server (R545, 4 Dec 2026)

Owner screenshots, build 484803, prod, licence tester: Play took the (test) payment, our server could not verify (Google answered "insufficient permissions", a Play Console permission had not propagated), and the app showed a small line "Payment received. We are finishing your setup..." under the full plan list with a live Choose Pro button. The Credits sheet still said Plan: Free. The owner thought he had not got Pro, and he could have bought again.

## 1. How a purchase became "pending" before (measured in the code)

| Situation | Where | State | What the person saw |
|---|---|---|---|
| Play sheet returns PURCHASED | `PlansController.handle` | token written to `PendingTokensPrefs` (disk, commit) then `confirm` | "Setting up your plan" |
| Server verify answers 502 `store_unavailable`, 429, 5xx, no network | `ApiPayApi.verify` -> `VerifyOutcome.Retry` -> `PurchaseFlow.Finishing` | token kept, sent again only at next app start or resume (`syncQuiet`, 30 s gap) or when the person taps Check my purchases | one small line; **plan list and Choose button still live (`canBuy` blocked only Verifying and Pending, not Finishing)**; Credits sheet: nothing |
| Server verify says `pending` | `PurchaseFlow.Pending` | token kept | "Waiting for approval" line, buy blocked while the sheet state lives (in memory only) |
| Play says PENDING (slow payment method) | `PurchaseEvent.Pending` | in memory only | same line; lost at restart until `syncQuiet` sees it |
| Play says ITEM_ALREADY_OWNED | `PurchaseEvent.AlreadyOwned` -> `restore()` | token sent | "Setting up your plan", then nothing durable if the server cannot answer |
| Terminal refusal (`belongs_to_another_account`, `verification_failed`, `ended`) | `confirm` | token dropped | failure line |

Gap: only the token was durable. The "paid but not confirmed" fact was not, there was no automatic retry while the app stayed open, and buying stayed possible.

## 2. The PendingPurchase state machine (Android, `core/PendingPurchase.kt`, `core/PlayBilling.kt`)

A durable marker `PendingMarker(planId, startedAt, storeWaiting)` in private preferences, one per signed-in account (`data/PendingMarkerPrefs.kt`). Written BEFORE the first server call (like the token). No token inside.

| Stage (derived from the marker and the clock) | When | The person sees |
|---|---|---|
| Verifying | marker is under 60 s old | card: "Your Pro purchase is being confirmed. This can take a few minutes. You don't need to pay again." with a spinner |
| StoreWaiting | Play itself says PENDING | card: "Waiting for your payment to complete in Google Play. You don't need to pay again." |
| Delayed | 60 s or more | card plus "This is taking longer than usual. Your payment is safe. We'll keep trying, and you can close the app." |
| NeedsHelp | 1 hour or more | all of the above plus "Need help? hello@videomk.com" (plain text) |

Set when: Play returns PURCHASED (before verify), Play PENDING, ITEM_ALREADY_OWNED (whatever the server says: never offer a second purchase), a restore or quiet check finds a purchase Play holds, or verify answers Retry or `pending`.
Cleared only when: the server confirms (verified, already_granted); a refusal that cannot change (another account's purchase, unknown token, ended); Play's own pending payment is gone with nothing paid (cancelled or ended); or 7 days with nothing to send and nothing at Play. Survives restarts.

Retries (`PlansController.startRetries`, in the app scope): 5 s, 15 s, 45 s, 2 min, then every 5 min while the app is open; plus a check at every app start and resume (the 30 s quiet gap is skipped while a marker exists). Each retry sends kept tokens and any Play purchase the server has not accepted; the server's verify route is idempotent (same token, already_granted). "Check now" runs the same check on demand (`checkNow`).

UI:
* Plans sheet (`PlansSheet`): while the marker exists, ONLY the card (spinner, Check now, Close, Manage subscription = Play's own page) plus Terms and Privacy. No plan list, no price rows, no Choose button, no interval switch. Play policy: the price and renewal sentence return with the list as soon as it clears; Manage subscription and Terms stay visible.
* Credits sheet: banner "Confirming your Pro plan..." at the top, tap opens the card.
* Videos screen: a small "Confirming" pill next to the credit balance, tap opens the card.
* Success: marker cleared, wallet and plan refreshed (`onPlanChanged`, `prepare`), "You're on Pro." in the plans sheet if open, otherwise on the one bottom bar.
* Strings: `pend_*` in `values`, `-es`, `-ko`, `-ja` (`strings_pending.xml`); ko and ja machine translated, listed in `docs/I18N_KO_JA_REVIEW.md`. Credits are never related to minutes; no other way to pay is named.

## 3. Server (checked, no change)

`GoogleClient._call` maps a Google 401/403 (the service account lacks a Play Console permission: the owner's case), 429 and 5xx, and any network failure to `PayError(502, "store_unavailable")`. It is retryable and `ApiPayApi.verify` turns it (and any HTTP 5xx, 429, `rate_limited`, network loss) into `VerifyOutcome.Retry`, which the app now treats as "pending", never as a failure (token and marker kept). Only a 400 `verification_failed` (Google answers non-200 for the token itself) is terminal. Risk left: if Google ever answered 404 for a brand new token the server would call it terminal; Google documents new tokens as readable at once, so it was not changed. No backend change, no deploy.

## 4. iOS: same gap (not changed)

`mobile/ios` (`Packages/VideoMKCore/Sources/VideoMKCore/Payments.swift`) has the same gap: `PurchasesState.canBuy` blocks only `.verifying` and `.pending`, not `.finishing`; the unfinished transaction is replayed only at start; StoreKit transaction verification retried only at start, no durable pending marker, no card, buying stays possible while the server cannot verify. Same design applies (marker in UserDefaults keyed by account, `Transaction.unfinished` replay, backoff, pending card). Listed for the program.

## 5. Tests

JVM: `PendingPurchaseTest` (backoff, stage thresholds, marker before verify, restart, retry schedule in virtual time, Check now, Play PENDING, ITEM_ALREADY_OWNED while Free, terminal refusal, expiry, resume ahead of the gap, string parity in four languages, wording rules, wiring). Existing `PlayBillingTest` still covers the 502/429/500 -> Retry mapping.
