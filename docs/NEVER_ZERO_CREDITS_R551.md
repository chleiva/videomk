# R551: a paying customer never sees zero credits or a lapsed plan because of us

Owner rule (5 Dec 2026, firm): a customer with an active, renewing store subscription must never lose the plan or the plan credits because of timing, delays, retries, outages, out-of-order messages or any bug of ours. The plan and its credits are removed only when the STORE (Google, Apple, Stripe) says the subscription really ended (expired, revoked, refunded, voided), never because our clock passed `period_end` before the renewal message arrived.

Knob: `never_zero_on` (env default `PLANS_NEVER_ZERO_DEFAULT=1` on every stage, production included; a stored value wins; `plans_admin.py config set never_zero_on false --stage prod` switches it off at once, no deploy). Second knob: `expiry_recheck_minutes` (60).

## 1. What happened to the owner's account (evidence from prod, read-only)

Entitlement log of user 82c5e444 on 5 Dec 2026 (UTC): Max renewed every 5 minutes from 01:42:21 (anchor) to 02:12:27, then `expired` at 02:12:49. Our recorded `period_end` was 02:17:20, five minutes AFTER the expiry. So this was not our clock.

Pay table rows and Cloudwatch logs (prod pay stack):
* The Max token (`g_b246...`) ends at 02:12:47 in the pay table: `state expired`, `period_end` cut to 02:12:47 (the rule "a replaced subscription ends when its replacement begins", `apply_update`, predecessor update), snapshot 02:12:51.
* A new Pro token (`g_3525...`, `linked_from` = the Max token, created 02:12:49) appears at the same second: Play replaced Max with a new Pro purchase (a licence-tester resubscribe / plan change).
* The worker and the Play API function logged `PAY_GOOGLE_NO_EXPIRY state=SUBSCRIPTION_STATE_ACTIVE` four times between 02:12:50 and 02:12:52: Play answered "active" for the new Pro token but with NO `expiryTime` yet. The R548 guard (`state_of`: a live state without an end date grants nothing) made that row `pending`: no rights.
* Result: the Max row was ended by the replacement, the Pro row was pending, `project()` found nothing live, set the entitlement to `expired` and `ensure_plan_grants` removed the Max plan credits. (The Pro row later got an end date, 02:17:49, and was refunded at 08:08.)

Proven: the sequence above (rows, log lines, entitlement log). Not our clock, not a SUBSCRIPTION_EXPIRED message, not the reconcile (no reconcile log in that window). Inferred: that the owner (or the licence-tester flow) chose Pro in the Play sheet at 02:12:47; the app or Play Console history would confirm. Why Play gave no expiry for a few seconds is Play behaviour we cannot see; the rule below makes it harmless.

For the owner's account: it is a licence-tester test subscription, which ends legitimately after about six renewals (the Max token reached exactly 30 minutes = six periods). Correct behaviour: Max stays until Google says the Max token ended (here 02:12:47, when the Pro purchase replaced it); the replacement then carries the plan once Google gives it an end date. With R551 the Max plan and credits would have stayed through the seconds in which the Pro purchase had no end date (up to 24 hours at most), and then followed the Pro purchase.

## 2. Map of every path that can end a plan or remove plan credits (before R551)

| # | Path (file) | Trigger | Evidence it needs | After R551 |
|---|---|---|---|---|
| 1 | `entitlements.evaluate` (every read: `effective`, wallet balance/capabilities, GET plan) | `now >= period_end` (+grace) on an active/grace record | OUR CLOCK ONLY | store-managed records are never ended by the clock: state stays, `verifying: true` |
| 2 | `wallet.ensure_plan_grants` -> `revoke_plan_credits` (on every wallet read and after every pay update) | the evaluated entitlement does not grant credits and a plan was recorded | follows 1 (clock) or the store state | hold keeps credits; expired/refunded/revoked still revoke; no longer reached by the clock |
| 3 | `pay_engine._live` / `project` (called by every `apply_update` and by the reconcile) | row `active` with `now >= period_end` | OUR CLOCK ONLY | rows live until a store answer says otherwise; a not-overdue row outranks an overdue one |
| 4 | `project` "nothing live" branch -> `entitlements.set_state(expired/hold/refunded/revoked)` | no live row after a store snapshot | the store's state (expired/hold/refunded/revoked), or a `pending` row (no rights) | a Play purchase that is paid but has no end date yet (`pending_reason no_expiry`) keeps the old plan for up to 24 hours; the record follows its own subscription row when another row sorts first |
| 5 | `pay_google.handle_message`: EXPIRED, ON_HOLD, PAUSED, CANCELED (and every other type) | a Pub/Sub notification, which is only a hint | Google, re-read with `subscriptionsv2.get`; a read that fails raises, so SQS retries (5 tries, then the DLQ) and nothing changes | unchanged (already the store's state) |
| 6 | `pay_google.handle_message` REVOKED and voided purchase -> `end_by_refund` -> `refund_plan` -> `revoke_plan_credits` | REVOKED / voided notification | Google's notification for the current order | unchanged (legitimate: refund or revoke) |
| 7 | `apply_update` predecessor rule: a replaced token (`linked_from`) ends at once | a new token with `linkedPurchaseToken` | Google | unchanged, but the account is no longer emptied while the replacement has no end date (path 4) |
| 8 | `pay_reconcile.run` (daily 03:10 UTC): re-reads every live row and those ended in the last 48 h, `apply_update`, then `project` | schedule | Google (a failed read changes nothing) | failed read of an overdue row now raises the `ExpiryCheckUnreachable` metric |
| 9 | `pay_engine.refund_plan` / `dispute_plan` / `withdraw_done` / `_claw` | Stripe refund or dispute, Apple refund, the 14-day withdrawal, duplicate refund | the store event | unchanged |
| 10 | R548 `_trim_higher_plan_credits` | downgrade: plan credits of a higher plan above the new plan's cap | the account is on a lower plan (store state) | unchanged (never touches the plan's own credits) |
| 11 | credit buckets' own `expires_at` (plan credits end at the next monthly date, Max one date later) | clock, by design | the bucket | unchanged; the new cycle's bundle is released provisionally while `verifying` (below) |
| 12 | `scripts/wallet_admin.py plan`, admin plans (source `admin`, with `period_end`) | a person | an operator | unchanged: admin and test accounts keep their clock |

Only paths 1, 2 (via 1), 3 and 4 used something other than the store's word, and path 4 wrongly treated "paid but no end date yet" as "nothing".

## 3. The rule (implemented)

1. Our clock never ends a store-managed plan (`source` google, apple or web). When `now > period_end` (and any grace) and no store message ended it, the entitlement keeps its plan, state and rights and carries `verifying: true` (also in `GET .../plan`). Credits already granted stay.
2. While `verifying`, the cycle that begins at `period_end` is released once (a week of weekly parts at most, never a second month), so a late renewal never leaves the plan empty. The grant keys are the existing `PLAN#<plan>#<anchor>#<month>` markers: the late renewal that arrives later (same anchor) finds them and grants nothing twice. If the store then says it ended, `revoke_plan_credits` takes the unused ones back (claw-back as before).
3. The sweep (`pay_reconcile.sweep`, EventBridge every 30 minutes on the reconcile function, event `{"mode": "expiry_sweep"}`): every row that is live but overdue by at least 5 minutes, plus Play rows paid but without an end date, is re-read from the store (`subscriptionsv2.get` with the stored token) and applied: renewed -> extended (metrics `LateRenewalApplied` and `ReconcileMismatch`); expired/revoked/refunded -> ended, credits removed (`ExpiryConfirmed`); ACTIVE, IN_GRACE_PERIOD, ON_HOLD, PAUSED keep their meaning (grace: rights, no new bundle; hold: no rights, credits already granted stay). Rate limit: at most one read per row per `expiry_recheck_minutes` (60), recorded before the call (`last_recheck_at` on the row, kept across snapshots), one read per candidate per run, no loop.
4. Store unreachable (401, 403, 429, 5xx, timeout): nothing changes, the plan and credits stay, metric `ExpiryCheckUnreachable` (alarm `ExpiryCheckUnreachableAlarm` to the pay SNS topic, then the owner's email); the next sweep tries again after the hour. The notification path already raises on a failed read (retry, DLQ alarm).
5. Plan on hold (the store retrying a failed payment): no rights as designed, but the plan credits already granted stay until their own end date (before: removed at once).
6. Drift both ways: the existing daily reconcile compares rows with the store and the entitlement with the rows and counts `ReconcileMismatch` (alarm). R551 adds that a late renewal found by the sweep counts as a mismatch too (a lost or very late message).
7. The app already shows the real state from `GET .../plan` (grace and hold lines exist in the Plans page); a `verifying` plan shows as the active plan (it never shows Free or zero). A "confirming" copy line is a follow-up (needs 4 languages).

## 4. Tests (`backend/tests/test_never_zero_r551.py`, 43 cases over both ledger scales; CDK tests updated: +3 resources, +1 alarm)

Late renewal after `period_end` (extends, grants the month once, duplicate message harmless); Google 401/5xx during the sweep and during a SUBSCRIPTION_EXPIRED notification keep plan and credits and raise the metric; the hourly limit; EXPIRED before RENEWED before EXPIRED again; duplicate notifications; a test subscription that really expires (Google EXPIRED) still ends and takes the credits; refund (voided) and REVOKED still end and claw back; grace keeps rights and no new bundle; hold keeps the credits already granted; the owner's case (replacement without an end date keeps Max, then follows Pro; bounded to 24 hours); admin plans keep their clock; knob off restores the old behaviour; the stage default.

## 5. Found while deploying: the daily reconcile never ran in production

The first prod invoke of the new sweep failed with `ResourceNotFoundException` on the Stripe secret: `pay_reconcile.handler` read the Stripe key before looking at any subscription, and production has no Stripe secret (web payments are off). The daily reconcile (03:10 UTC) has therefore failed every night in production since it was deployed (CloudWatch shows the same error; it was not seen because the Google rows were never checked). Fixed in the same commit: the Stripe client is created only when a web subscription is read (`_LazyStripe`), test `test_the_handlers_run_without_a_stripe_secret...`. From the redeploy on, the daily reconcile and the sweep really read Play on production.

## 6. Not proven / residual risks

* No real Google call was made in this work; the replacement-without-expiry shape is taken from the production logs and rows, not from a Play payload dump.
* A store that never answers keeps rights for ever (by design: alarm, person decides). A subscription whose notifications are lost keeps rights at most until the next sweep (30 minutes) plus the store's answer.
* While `verifying`, one provisional bundle (Pro 30 / Max 200 credits, a week of weekly parts if weekly release is on) can be spent before the store says "ended" (a failed payment that coincides with a lost message or an outage). Bounded to one cycle; the unspent part is taken back.
* The sweep scans the pay table every 30 minutes (small now; add an index on state when the table is large).
* Entitlement records whose subscription row is missing entirely are not checked against Google (the pay role has no scan on the entitlements table); the daily reconcile covers every row that exists.
* Apple and web (Stripe) follow the same engine rules and the same sweep, covered by the generic code paths and the Google tests, not by dedicated Apple/Stripe cases.
* Any other path where a real user could lose credits: a bucket's own end date (plan credits end at the next monthly date by design, so a renewal that is late by more than its provisional release would show fewer credits until it lands); account deletion; admin plan expiry; a Stripe/Apple refund (legitimate); `_trim_higher_plan_credits` after a downgrade (legitimate, R548).
