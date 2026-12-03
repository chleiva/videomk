# Payments slice 1: entitlement engine, pay stack, Stripe on the web (R279, 30 Nov 2026)

**Status (3 Dec 2026, R444): MERGED INTO `main` (`96dfb65d`), reviewed for production readiness, NOT DEPLOYED, ALL SWITCHES OFF, waiting for the owner's Stripe test keys.** Go-live runbook, review findings, test plan and the owner's list: `docs/PAYMENTS_WEB_GOLIVE_R444.md`. R444 changes to this slice: duplicate plan also read from Stripe's own subscription list, refund line on the Checkout page, idempotency key and consent time, customer relink guard, portal upgrades charged at once and downgrades scheduled, `stripe_setup.py` (key from Secrets Manager; the setup key is `videomk/<stage>/pay-setup/stripe`, not under the runtime pattern), `stripe_sandbox.py` (test clocks), `pay_admin.py cancel`. Section 5's `pay_stripe_setup.py` still works (key from a file) and is what `stripe_setup.py` runs. Original status: BUILT AND TESTED, branch `payments-slice1` (from `bc605cc7`). Design: `docs/PAYMENTS_DESIGN_2026-11-30.md` (R266). No Stripe call was made, no Stripe account or key was used, no AWS write happened, spend was USD 0.00.

This slice is the engine and the web channel. Google Play (slice 2) and Apple (slice 3) plug into the same engine later. Packs are in the engine and the web checkout but are **off** in the catalogue (design Q2: one slice later, on all three channels together).

## 1. What is built

| Part | Where | What it does |
|---|---|---|
| Entitlement engine | `backend/lambdas/common/pay_engine.py` | Turns verified store facts into plan state and credits. One normal form (`SubUpdate`) for every channel. Idempotent per store event id. Refund and chargeback claw-back. Strikes. The 14-day withdrawal. |
| Catalogue | `common/pay_catalog.py` | The SKUs (Pro and Max, monthly and yearly, plus two packs that are off). Read from the SSM parameter `/videomk/<stage>/pay/catalog`, default in code. |
| Wallet and ledger | `common/wallet.py`, `common/ledger.py` | New `claw_back_paid` (the inverse of `grant_paid`, floors at zero, one ledger row "Refund adjustment") and `restore_plan_credits`. The existing ledger is not forked. |
| Entitlement states | `common/entitlements.py` | `hold` and `revoked` added. `set_plan` can record a period that is over but still in grace, and carries `store_sub` and `env`. |
| Stripe | `common/pay_stripe.py` | A small urllib client (no SDK, no new dependency, no layer), the real webhook signature check, the adapter from Stripe's facts to the engine, checkout, portal, withdrawal. |
| Consent | `common/pay_consent.py` | The two unticked boxes (EN and ES), versioned, and the refund policy text. |
| Pay stack | `backend/pay_stack.py`, wired in `backend/app.py` with `-c pay=1` | `videomk-<stage>-pay`, 46 resources. See section 3. |
| Functions | `lambdas/pay_webhook.py`, `pay_worker.py`, `pay_api.py`, `pay_reconcile.py` | Receiver, worker, owner API, daily reconcile. |
| Switches | `common/plans.py` knobs | `purchases_web_on`, `purchases_google_on`, `purchases_apple_on` (all false), `pay_api_base`, `pay_tax_mode`, `past_due_grace_days`, `refund_strikes_review`, `refund_strikes_pause`. |
| Plan and capabilities answers | `plans_api.py`, `capabilities_api.py` | `purchases` is `{apple, google, web[, api_base]}`. `web` is true only when the web switch is on and `pay_api_base` is set. |
| Web | `frontend/src/lib/pay.ts`, `components/PlansPage.tsx`, `PayReturn.tsx`, `pages/wallet/plans.astro`, `return.astro` | Plans page, consent boxes, Checkout, Manage subscription, withdrawal, return pages. EN and ES. |
| Scripts | `backend/scripts/pay_stripe_setup.py`, `pay_admin.py` | One-time Stripe setup (dry run by default), catalogue and status tools. |

## 2. Rules the engine keeps

* **The store is the truth.** Every Stripe event only says "look again". The worker re-reads the subscription from Stripe and applies what it finds. A duplicate, late or out-of-order event cannot corrupt state.
* **Idempotent everywhere.** Event ids (`EVT#`), plan credits (the existing `PLAN#...` markers), packs (`<channel>#<order id>` in `grant_paid`), claw-backs (one marker per refund or dispute), strikes (one per refund). A snapshot older than the stored one is ignored.
* **One entitlement record per account.** The primary subscription is the live one of the highest plan, then the latest end. A second live subscription is counted (metric `DuplicateSubscription`). A plan set by hand (source `admin`, for example the review demo account) is never overwritten by a store event.
* **Anchor rules.** New subscription: Stripe's start date. Renewal: keeps the anchor. Upgrade (higher plan, or monthly to yearly): a new anchor at the change, the old plan's unused credits keep their own end date. Downgrade: keeps the anchor until the renewal that applies it.
* **Failed renewal.** `past_due` keeps the plan for `past_due_grace_days` (default 7) after the paid-through date, with no new credits. After that it is `hold` (plan reads Free). Recovery restores it.
* **Refunds.** A full refund of a plan payment ends the plan and removes unused plan credits. A partial one is recorded and changes no rights. A refund sticks to its own paid period (a new payment un-sticks it). Pack refunds claw back credits in proportion to the money returned, never more than the pack held, never below zero. Credits already spent are the shortfall: it is recorded, adds a strike, and is never carried as debt.
* **Strikes.** At `refund_strikes_review` (2) the account is flagged for review. At `refund_strikes_pause` (3) it is flagged for a pause. **A function cannot apply the pause**: no pay function may write the flags table. A person applies it (`pay_admin.py strikes` lists the accounts).
* **Disputes.** A dispute ends the plan (or claws back the pack). A won dispute gives it back, once.
* **14-day withdrawal (web).** Within 14 days of the first payment the person can withdraw. The refund is the last payment times the share of the period's credits not used. The plan ends at once. No strike. Packs: unused share within 14 days of buying.
* **Money.** Integer minor units only. Credits follow `credit_scale` (tests run at 1 and 10; Pro is 30 or 300 a month, Max 120 or 1,200; a pack of 200 reference credits is 20 or 200).

## 3. The pay stack

`videomk-<stage>-pay` is a sibling stack. **It adds zero resources to the main stack** and the main stack learns nothing from it (no export, no import). The guard `backend/tests/test_plans_cdk.py` passes untouched.

* **46 resources**: 1 table (GSI `by_user`, TTL, retained on prod with point-in-time recovery), 2 FIFO queues (events and dead-letter), 4 functions with roles, policies and log groups, 1 HTTP API (Cognito JWT, same pool as the main API), 1 SNS topic, 1 daily rule, 10 alarms.
* **Webhook** `POST /purchases/webhooks/stripe`: public, signature checked on the raw body (HMAC-SHA256 over `t.payload`, 5 minute window, a secret being rotated may have two), reserved concurrency 5, throttle 25 per second (burst 50). It can only read its secret and send to the queue. Test and live events never mix: each stage expects one mode.
* **Worker**: one verified event at a time (group = Stripe customer), five tries then the dead-letter queue, reserved concurrency 2. The only writer of plans and credits besides the withdrawal route.
* **API** `GET|POST /users/{user_id}/purchases/web/{options|checkout|portal|withdraw}`: owner only. Answers 501 `purchases_unavailable` until `purchases_web_on` is true.
* **Least privilege** (tested): no function can delete a plan, read the flags table, write a secret or use a wildcard. Only the reconcile can scan. The Stripe secret is read at run time by name; the stack holds no value.
* **Alarms** (all tell the SNS topic, and so the owner's email when `payAlertEmail` is given): message in the dead-letter queue, failed events, worker errors, webhook function errors, 20 bad signatures in 5 minutes, reconcile mismatch, reconcile errors, 5 refunds in a day, duplicate subscription, orphan renewal. `-c paySilentAlarm=1` adds "no webhook for 7 days" (turn it on when there are paying people).
* **Daily reconcile** at 03:10 UTC: re-reads every live web subscription (and those ended in the last 48 hours), repairs, counts mismatches. With `-c payDuplicateAction=refund` a duplicate subscription is cancelled and refunded in full; the default is `alert` (money does not move on a first release).

## 4. How to switch it on, per stage

Everything is dark until a person turns a knob. Production can be deployed with purchases off.

1. **Deploy the pay stack** (no purchase is possible yet, every route answers 501):
   `cd backend && python app.py` with `-c stage=<stage> -c pay=1 -c payReturnOrigin=<the stage's web origin> -c payAlertEmail=<owner email>`, or `cdk deploy videomk-<stage>-pay ...` with a CDK CLI new enough for the library (the CLI on this Mac is too old: it needs 2.1149 or later; `python app.py` synthesizes fine). The stack reads the main stack's names from the deployed launcher, or from `-c payMainValues='{...}'`. Add `-c payLivemode=0|1` only to override the default (prod live, others test).
2. **Create the secret** `videomk/<stage>/pay/stripe` (Secrets Manager): `{"secret_key": "<restricted key>", "webhook_secret": "whsec_..."}`.
3. **Run the Stripe setup** (section 5) once per mode.
4. **Tell the main API where the pay stack is**: `plans_admin.py config set pay_api_base <PayApiUrl output> --stage <stage>`.
5. **Switch the web on**: `plans_admin.py config set purchases_web_on true --stage <stage>`. QA first. Prod only when the launch gates of design 7.3 are true (prod Bedrock quota fixed, legal sign-off, secrets and webhook tested, one smoke test with the owner's card).
6. To turn it off again: `config set purchases_web_on false`. Nothing else changes.

Until step 5 the plan answer says `purchases.web: false`, the wallet page keeps its disabled "Coming soon" button, `/wallet/plans` says plans cannot be bought here yet and calls nothing, and the checkout routes answer 501. The mobile apps never see the web switch: `can_upgrade` is untouched, so the dormant Android storage link-out stays dormant.

## 5. What the owner must provide

| What | Exact name or place | Who |
|---|---|---|
| Stripe account activated for the seller entity, business name, support email, statement descriptor, Terms and Privacy URLs (A5) | Stripe Dashboard | Owner |
| Managed Payments application, or Stripe Tax registrations (A5, A6, Q1) | Dashboard. Knob `pay_tax_mode`: `stripe_tax` (default) or `managed` | Owner |
| A short-lived **setup key** (creates products, prices, portal configuration, webhook endpoint) | a file on the lead's machine, passed as `--key-file` (never an argument) | Owner creates it |
| A **restricted runtime key** (Checkout Sessions, Customers, Billing Portal sessions, Subscriptions read and write, Refunds write, Prices and Products read, Invoices, Charges and Events read) | Secrets Manager `videomk/<stage>/pay/stripe`, field `secret_key` | Owner creates, lead stores |
| The webhook signing secret `whsec_...` | written by the setup script to the file given with `--secret-out` (0600), then into the same secret, field `webhook_secret`. On rotation put the old one in `webhook_secret_previous` | Lead |
| Separate keys and secrets for test mode (QA) and live mode (prod) | one secret per stage | Owner |
| Alert email | `-c payAlertEmail=...` on the deploy (SNS asks the address to confirm) | Owner |
| Legal sign-off on the consent boxes and refund text (`common/pay_consent.py`), Terms and Privacy pages (design 5.4, A18) | the Terms page still says "not available yet": **it is not changed in this slice and must be updated before the web switch goes on** | Owner and lawyer |

Parameter names: SSM `/videomk/<stage>/pay/catalog` (optional, created by `pay_admin.py catalog set`), `/videomk/<stage>/plans/config` (the knobs, created by `plans_admin.py`).

Setup (dry run first, safe):

```
python backend/scripts/pay_stripe_setup.py --key-file ~/stripe-test-setup.key --webhook-url https://<PayApiUrl>/purchases/webhooks/stripe --secret-out ~/whsec-qa.txt
python backend/scripts/pay_stripe_setup.py ... --apply        # creates the 4 prices (lookup keys pro_monthly, pro_yearly, max_monthly, max_yearly), the portal configuration, the webhook endpoint
```

Idempotent. It prints the mode of the key, refuses a live key without `--live`, never prints a secret.

## 6. Sandbox test script (run once keys exist, on QA, Stripe test mode)

Run each step, then check the account with `pay_admin.py status <user id> --stage qa` and the wallet. Record the whole run with `scripts/record_test_run.py --manual --result pass --notes ... --artifact ...` (and the cost: USD 0).

1. **Dark check.** With `purchases_web_on` off: `/wallet/plans` says plans cannot be bought here yet; `POST .../purchases/web/checkout` answers 501.
2. **Switch on** (steps 4 and 5 of section 4). Wallet shows "Get more" as a link. Plans page shows Pro and Max, nothing ticked, the pay button off until both boxes are ticked.
3. **Buy Pro monthly** with card `4242 4242 4242 4242`. Return page says "Setting up your plan..." then "You are on Pro". Check: plan Pro, source web, first weekly part of credits in the wallet, `consent_*` on the subscription, a `CHK#` proof row.
4. **Second plan is refused**: open the plans page again (no buy form, "Manage subscription" shown). Call checkout by hand: 409.
5. **Renewals with a test clock** (Dashboard, attach a customer to a test clock): advance one month three times. Each renewal keeps the anchor and gives the new month's credits once. Replay an event from the Dashboard: nothing changes.
6. **Failed renewal**: card `4000 0000 0000 0341` (attaches, then fails) or swap the payment method for a declining card, advance the clock. Plan stays (grace) with no new credits. Advance past 7 days: plan reads Free (hold). Fix the card in the portal: plan returns.
7. **3-D Secure**: card `4000 0025 0000 3155`, complete the challenge. Decline: `4000 0000 0000 9995`: the return page says cancel or Stripe shows the decline and no plan appears.
8. **Upgrade and downgrade in the portal** (Pro to Max, then back): Max gets a new anchor at once; the downgrade waits for the renewal.
9. **Cancel at period end** in the portal: "Ends on ... and does not renew". After the end date the plan is Free.
10. **Refund from the Dashboard**: partial (plan stays, recorded) then the rest (plan ends, unused plan credits removed).
11. **Dispute**: card `4000 0000 0000 0259`. Plan ends. Close the dispute as won in the Dashboard: plan and credits return.
12. **Withdrawal** inside 14 days: "Withdraw from this purchase" shows the amount, confirm: refund created, subscription cancelled, plan ends, no strike.
13. **Spanish**: switch the language and check every string on the plans page and the return pages.
14. **Alarms**: send a webhook with a bad signature 20 times (curl): the alarm fires and the email arrives. Stop the worker's permission or secret once to see the dead-letter alarm (then fix it). Reconcile: run it once from the console and see `checked` in its log.
15. **Packs** (only when switched on): `pay_admin.py catalog set credits_200 '{"active": true}'`, buy, refund half, check the claw-back.

## 7. Assumptions where the design was silent

* **HTTP API, not REST API.** The siblings (share, vidup) use HTTP APIs with a JWT authorizer, which is cheaper and has fewer resources. The routes and errors are the design's. Default stage throttle 10 per second, webhook route 25.
* **Pay address through a knob.** `GET .../plan` returns `purchases.api_base` from the knob `pay_api_base`, not an SSM parameter the main stack reads, so the main stack's IAM and resources do not change.
* **Mobile flag untouched.** `can_upgrade` stays tied to the old constant (false). Only `purchases.web` follows the web switch. The "see plans" links at plan limits, which come from `can_upgrade` in refusals, are not shown on the web yet.
* **Stripe API version is pinned** to `2025-03-31.basil` (`pay_stripe.API_VERSION`). The readers accept both shapes of the fields that moved between versions. Confirm the version in the Dashboard before the first live call.
* **Managed Payments** is a knob (`pay_tax_mode: managed`) that adds `managed_payments[enabled]=true` and leaves tax to Stripe. The exact parameter name is not verified (no account yet). `stripe_tax` (default) turns on automatic tax and tax id collection.
* **Currency.** One currency (USD) at launch, as the design says. The price on the plans page is the catalogue's; Stripe's page shows the price charged.
* **Withdrawal window** is counted from the first payment of the subscription (not each renewal). The refund is pro rata to unused credits (design: credits already used are not refunded).
* **Partial refund of a plan** changes no rights. A person decides.
* **Strike pause** is a flag, not an action (least privilege, section 2).
* **Duplicate subscription** is alert-only by default.
* **Sandbox credit cap** (design: Apple and Google review traffic) is not built: Stripe test mode is a separate mode with its own keys and its own stage.
* **Same Stripe subscription, new anchor on resubscribe:** a person who cancels and buys again creates a new Stripe subscription, which gets a new anchor. The design's "no credit farming" rule is kept for the same store subscription only. The plan credits of an ended Pro plan expire at the next date anyway.
* **Account deleted while subscribed:** a renewal for an account we cannot resolve is counted (`OrphanRenewal`, alarm). Cancelling the Stripe subscription when the account is deleted is slice 5.

## 8. Not built (in order of the design)

* Google Play and Apple adapters, client code, plans screens (slices 2 and 3). Their knobs exist and show nothing.
* Packs UI (slice 4). The engine, checkout mode and catalogue entries exist and are off.
* Terms, Privacy and delete-account page changes (design 5.4). Needed before the web switch goes on.
* The deletion worker cancelling a Stripe subscription, and the warning about a live subscription at account deletion.
* `pay_report.py` (revenue report), Apple consumption data, price-change handling, weekly alarm tuning (slice 5).
* The EU withdrawal button is the "Withdraw from this purchase" button on the plans page; it shows only on the web and only for 14 days.
* Strike pause applied by a function.

## 9. Tests

| File | What |
|---|---|
| `tests/test_pay_engine_r279.py` | Engine: new, renewal, replay, stale, any order of events, upgrade, downgrade, failed renewal then recovery, hold, expiry, refunds (full, partial, replay, sticky), disputes and reversal, packs, strikes, claw-back floor, ledger row, duplicates, hand-made plans, withdrawal. Both credit scales. |
| `tests/test_pay_stripe_r279.py` | Real signature algorithm (tampered, wrong secret, stale, future, missing, rotated secret, re-serialised body), the client's wire format, every event, both Stripe shapes, duplicate delivery, out of order, checkout, portal, withdrawal. |
| `tests/test_pay_handlers_r279.py` | API behind the switch, receiver (queue, bad signature, wrong mode, secrets), worker, reconcile. |
| `tests/test_pay_cdk_r279.py` | Resource count, least privilege, no secret value, routes, throttle, queues, alarms, stage names, the bundle imports alone. |
| `tests/test_pay_switches_r279.py` | Every switch off by default, the answers follow them, the main API's stubs unchanged. |
| `tests/test_pay_setup_r279.py` | The setup script and the webhook event list. |
| `frontend/src/lib/pay.test.ts`, `components/payUi.test.tsx` | Web logic and markup, EN and ES. vitest is not installed in the main checkout, so they were run with a small stand-in runner; run them with real vitest once it is installed. |
