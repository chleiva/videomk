# Cancel on delete (R554, 5 Dec 2026)

Owner rule: money must never keep being taken from a person who deleted the account. Before this change account deletion did not touch Stripe (and, found while building it, the live QA and prod deletion workers had no `PAY_TABLE`, so the `payments` step was skipped on both).

## How it works
* New deletion step `subscriptions` (`common/deletion.step_subscriptions`), second in `STEPS`, right after `begin` and before anything is removed; it runs again at the start of `recheck` (a checkout made with a still-valid token is cancelled before its rows go).
* It finds the person's live web subscriptions from the pay table (SUB# rows, channel web, state active/grace/hold/pending) AND from Stripe's own list for the person's customer(s) (statuses in `LIVE_STRIPE_STATUSES`), so a subscription missing from our table is still found.
* Before the first cancel it writes a marker row `DEL#<account>` in the pay table (list of subscription ids, expires by TTL after 14 days). The pay stack (`pay_stripe.snapshot` and checkout events) ignores late Stripe events of an account with a marker, so the `customer.subscription.deleted` event that our own cancel causes recreates no row, wallet or link.
* Cancel = Stripe `DELETE /v1/subscriptions/<id>` with `prorate=false`, `invoice_now=false`, idempotency key `acctdel-<account>-<job start>-<subscription>`. A 404 (already gone) counts as done.
* Fail safe: any other Stripe error (network, 5xx, 429, key refused) or a missing Stripe secret for a person who has Stripe data raises; the job retries with the normal backoff (30 s doubling to 15 min, 30 tries, about 7 hours), logs `ACCOUNT_DELETION_FAILED step=subscriptions` (the existing alarm) and then `stuck`. No later step runs while it fails. A person with no Stripe data is never held up.
* Audit: the `payments` step still keeps the minimal `TAX#<hashed ref>` record of each real subscription (7 years); it now adds `ended_by: account_deletion` when this deletion cancelled it. No account id, customer id or e-mail. The 14-day withdrawal refund is NOT applied: the owner decides (`pay_admin.py`).
* Google Play and Apple: the server does not cancel them; they are only counted (`store_managed` in the step's counts). Google does have `purchases.subscriptionsv2.cancel` (POST .../purchases/subscriptionsv2/tokens/{token}:cancel, `DEVELOPER_REQUESTED_STOP_PAYMENTS` stops the next payment, scope androidpublisher; the older `purchases.subscriptions.cancel` is deprecated) but it needs the billing service account's "Manage orders and subscriptions" permission, which could not be verified without a real call, and the deletion worker has no Google credentials. Not built; a later slice if the owner wants it.
* Knob: env `PLANS_CANCEL_ON_DELETE_DEFAULT` on the deletion worker, "1" (on) on QA and prod because it only prevents charges; "0" skips the step.

## Wiring (CDK, main stack)
`-c payTable=<PayTableName>` (existing, R353) now also lets the worker PutItem `DEL#*` markers; new `-c payStripeSecret=videomk/<stage>/pay/stripe` sets `STRIPE_SECRET_NAME` and lets the worker read that one secret. Without `payTable` the step (like `payments`) is skipped.

## What the delete screens say
Android delete sheet (en, es, ko, ja), new string `deletion_play_note`: "If you pay for a plan through Google Play, cancel it in the Play Store first. Deleting your account does not cancel a Google Play subscription." Nothing is blocked. The web delete-account page already says store subscriptions are not cancelled; its line about website subscriptions ("deleting does not cancel, cancel in the billing portal first") is now conservative but true-enough, to be reworded at the next web deploy. iPhone: gap (no purchases on iPhone yet; the Apple cancel is also not possible from the server).

## Tests
`tests/test_cancel_on_delete_r554.py` (8): no live web subscription left after deletion and another person untouched; found at Stripe with no row; Stripe down = retry and nothing after it runs; refused cancel retries, 404 done; no config + Stripe data = wait; Play counted not called, knob off; step order; late Stripe event of a deleted account recreates nothing. Ledger labels cancel-on-delete-r554 and android-delete-play-note-r554.
