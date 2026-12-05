# Out of credits: no dead end, and a plan that is never stale (R549, 5 Dec 2026)

Owner screenshots (prod build 484805, Free account after a test subscription ended): a dark screen with only "You have used your free credits. Choose a plan to keep creating." and a close X, no button; and a Credits sheet that still said "Plan: Max" after the server said Free.

## Root cause 1: the dead end

The sentence is the server's `plan.free.used` text, delivered in `free.message` of the wallet and capabilities. When a Free account has no credit and `free.available` is false, `CreateGate.locked` returns a `Locked` state and Create draws `LockedCreate` (CreateScreen.kt) instead of the composer. That screen drew the server sentence, the optional "resumes" line and the gallery showcase, and nothing else (its own comment said "nothing can be bought yet, so no button", true in R280 and never revisited). R543 added the upgrade nudge to the Create stop sheet (`StopBody`, `CreateStop.Plan`) and the limit line, which only exist inside the composer, so this full-screen state before the composer was missed. The "Continue your draft?" row above it is the draft banner, which is shown above the gate.

## Fix 1

- `LockedCreate` now always has one button: pending purchase = "See purchase status" (opens the plans sheet, which shows the pending card), Google Play plans on = "Upgrade", otherwise "See plans" (read-only plans with the honest line). The close X above it stays. The rule is `OutOfCredits.action(purchasePending, mode)` (core/Plans.kt), unit tested.
- The Free plan's own next free credit date is shown when the server gives one: `free.resumes_at`, else the wallet's `next_free_credit_at` (never for reasons `off`, `not_available`, `app_only`).
- Credits sheet: the Plans entry row was hidden when purchases are off, so a Free account with 0 credits saw text only. It now shows "See plans" in that case.

## Root cause 2: the stale plan

The wallet (with the plan in it) is held in memory only and was refreshed rarely (Library load, when the Credits sheet opened but drawn from the old copy meanwhile, and not at all if the refresh failed, which silently kept the old plan). The capabilities copy on disk (`CapsStore`) also feeds the plan name until a fresh answer arrives.

## Fix 2

- `AppState.walletFresh`: true only after a server answer since the wallet was last marked old; `AppViewModel.invalidateWallet()` marks it old. The Credits sheet marks it old on opening and refreshes; the plan row, the free message and the "Your plan" marker in the Plans sheet are not drawn while it is old (a failed refresh leaves them hidden, never wrong).
- Root `refreshPlan()` (wallet + capabilities) runs on app resume, whenever the Plans sheet opens, after a purchase result (done, failed, nothing found) and, through `ComposerViewModel.onPlanRefused`, whenever a request is refused for plan reasons (`CreateStop.Plan`, the 402/403 plan codes). Insufficient-credits refusals already refreshed the wallet.
- The credit pill shows only the balance (no plan name), and it follows the same refreshed wallet.

## Audit of states with text and no action (Create, Library, Credits)

| State | Result |
|---|---|
| Locked Create (free used up / paused / off) | Was a dead end. Fixed: Upgrade / See plans / See purchase status, plus close. |
| Credits sheet, Free with 0 credits, purchases off | Was text only. Fixed: "See plans" row. |
| Create stop sheet (plan refusal) | OK (OK + Upgrade/See plans, R543). |
| Create stop sheet (blocked, not supported, paused) | OK (Edit request or OK). |
| Credit short card / confirm card | OK (Get credits, Edit). |
| Limit line on Create | OK (Upgrade/See plans when a plan limit; credits shortage opens Credits). |
| Library load failure | OK (Try again). |
| Library empty | OK (the New video button). |
| Caps notice on Create | OK (Try again when failed). |
| Plans sheet (every phase) | OK (read-only plans, Try again, Close always there, Terms and Privacy). |

## Tests

`OutOfCreditsTest` (JVM): the action matrix, the gate with and without a next-free date, the wiring in Create, Root, the Credits sheet and the view models, and the new string in en, es, ko, ja. Full suite: 1586 run, 2 failures that are not from this change: `BrandTest` (ko/ja strings that write the name "VideoMK" with a particle, 68 hits in older files) and `LocalWipeTest` (the R545 preference file `vmk_pending_marker_` is not on the account-wipe list; a GDPR gap to fix separately).

Copy rules kept: credits are never related to minutes; price and terms stay visible in the plans sheet; no external payment link.
