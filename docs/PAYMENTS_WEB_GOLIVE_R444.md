# Payments, web go-live prep: Stripe test mode on QA (R444, 3 Dec 2026)

**Status: READY FOR THE OWNER'S KEYS. Nothing deployed, no Stripe call made, no AWS write, USD 0.00.** Everything below that touches Stripe waits for the owner to store test-mode keys (section 4, step 2). Design: `docs/PAYMENTS_DESIGN_2026-11-30.md` (R266). Engine and Stripe adapter: `docs/PAYMENTS_SLICE1_2026-11-30.md`.

## 0. What this run found and did

**Owner decisions of 3 Dec 2026, built in:** the seller is Agilegency Ltd (UK); the web uses Stripe Managed Payments (Stripe is the merchant of record) with a knob to fall back to plain Checkout plus Stripe Tax (section 3); the 14-day refund wording is approved.

1. **The merge was already done.** Slices 1, 2 and 3 are on `main` (merges `96dfb65d` slice 1, `c6095cd2` slice 2, `bad4490d` slice 3). `git log origin/main..origin/payments-slice{1,2,3}` is empty. All purchase knobs are OFF by default (`purchases_web_on`, `purchases_google_on`, `purchases_apple_on`), Apple stays off the stack unless `-c payApple=1`. Nothing to merge.
2. **Tests on current main plus this work**: 653 pay tests pass (engine, Stripe, handlers, CDK, switches, setup, Google, Apple, the new fixtures). Calm pins: `test_calm_golden_r341` 2, `test_calm_golden_text_scenes_r424` 1, `test_calm_golden_sketchboard_r434` 2, `test_maps_calm_golden_r425` 2, each in its own process, all pass. `test_plans_cdk`: 13 pass, **1 fails and it also fails on untouched main** (`test_plans_stay_frugal_with_cloudformation_resources`: the all-flags dev synth is 500 resources, the test allows 495; QA is at 496 of 500 by the lead's number). No pay code adds a resource to the main stack. Not caused by this work; needs the lead (raise the test limit with a note, or free resources).
3. **A stale pin on main fixed**: `test_pay_setup_r279` still pinned the old USD 14.99 / 39.99 prices; the catalogue is Pro 20 / 200, Max 100 / 1000 since R358 (`plans.PRICES_USD`). The test now pins the catalogue. Prices were not changed.
4. **Gaps found in the Stripe adapter, fixed** (section 2), a setup script that reads the key from Secrets Manager, a sandbox helper for test clocks, an admin cancel/refund path, recorded-shape event fixtures, the runbook below.
5. **Web client**: nothing to build. `frontend/src/lib/pay.ts` and `PlansPage.tsx` / `PayReturn.tsx` (slice 1) already have checkout, portal, withdrawal and the return pages, EN and ES. R443 (locked Create screen, plans page) has no branch yet; this work does not touch the frontend. Interface R443 must keep using (all in `lib/pay.ts`, tested): `getPlanView()` (is the web allowed to buy, who manages the plan), `getOptions(apiBase)` (consent texts, withdrawal quote), `checkoutBody(sku, consent, ticked)` then `startCheckout(apiBase, body)` (returns a Stripe URL, only `*.stripe.com` is followed), `openPortal(apiBase)`, `quoteWithdraw` / `confirmWithdraw`, `returnState(search)`, `planReady(view)`. A 409 from checkout carries `managedBy`: show where the plan is managed (`stateLine` already has `elsewhere`).

## 1. Where the system stands today (read from the repo)

* Pay stack `videomk-<stage>-pay` (`backend/pay_stack.py`), a sibling of the main stack: **zero resources added to the main stack**. The main API's stubbed routes `POST /users/{id}/purchases/{store}` and `POST /purchases/webhooks/{store}` are untouched (tested). The web talks to the pay stack's own HTTP API, whose address the main API hands out as `purchases.api_base` (knob `pay_api_base`).
* Every Stripe event is only a hint: the worker re-reads the subscription from Stripe and applies it idempotently (`pay_stripe.snapshot`, `pay_engine.apply_update`). One entitlement record per account across web, Google and Apple.
* **Important for testing: app.videomk.com now talks to the PROD stage** (R441, `docs/WEB_PROD_SWITCH_R441.md`). The live web cannot be used to test the QA pay stack. QA Stripe test mode is tested from a local web dev server pointed at QA (section 5.1), with `payReturnOrigin=http://localhost:4321` on the QA pay stack (that origin is already in QA's allowed callback and CORS list). Prod gets `https://app.videomk.com` as its return origin.

## 2. Review of the Stripe adapter (production readiness)

| Area | Finding | Action |
|---|---|---|
| Webhook signature | HMAC-SHA256 over `t.payload` on the **raw body**, `hmac.compare_digest`, any `v1` may match (rotation, `webhook_secret_previous`), timestamp window 300 s (never 0), bad body refused; wrong-mode events (test event on a live stage and the reverse) are acknowledged and dropped. Tested with tampering, stale, future, rotated, re-serialised. | OK. New test replays the recorded fixtures through the real check, including a late genuine delivery. |
| Replay protection | Window plus: FIFO queue deduplication on the event id, then `EVT#` once-only record in the worker (`begin_event`), failure retried five times then dead-letter alarm. | OK. The fixture test delivers every event twice and expects `duplicate` the second time. |
| Idempotency | All Stripe writes carry an idempotency key. **Gap**: the checkout key was `chk-<user>-<sku>-<minute>` while the metadata `consent_at` changed every second, so a double click inside a minute sent the same key with different parameters, which Stripe refuses (surfaced as a 502). | Fixed: `consent_at` in the Checkout metadata is the minute (the exact time stays in the `CHK#` proof row), and the key also carries a fingerprint of the parameters, so a changed language or country is a new key and an identical double click is the same session. Tested. |
| `checkout.session.completed` | Links customer to user from `client_reference_id` (set by our server from the verified sign-in, never from the browser), then re-reads the subscription. **Gap**: a conflicting claim on an already linked customer would silently relink it. | Fixed: a customer belongs to one account; a conflicting claim is ignored, counted (`CustomerLinkConflict`) and logged. Tested. |
| `invoice.paid`, `invoice.payment_failed`, `invoice.payment_action_required` | Re-read, apply. Failed renewal: plan kept `past_due_grace_days` (7) after the paid-through date with no new credits, then `hold` (reads Free), recovery restores. | OK (engine tests, both credit scales, and the new fixture life-cycle). Dashboard retry setting in section 4 step 1 must match (cancel after the last retry). |
| `customer.subscription.updated / deleted / paused / resumed` | Re-read; cancel at period end keeps the plan to the end, `canceled` is `expired`. | OK. Fixtures cover cancel-at-period-end, resume, past due, deleted. |
| `charge.refunded` | Cumulative refund total, so replays and late events move nothing; full refund of a plan ends it and removes unused plan credits, partial is recorded only; strike only when credits were used and it was not a withdrawal. | OK. Fixtures: partial then full. |
| Disputes | `charge.dispute.created` ends the plan (or claws a pack back); `closed` with `won` gives it back once. | OK. Fixtures. |
| Customer to user tie | `client_reference_id` + `subscription_data.metadata.user_id` + `LINK#` rows; the browser sends only a SKU and the consent. | OK. |
| **One plan per account** | The route refused only from **our** table (active or grace, any source). **Gap**: a subscription Stripe has but our table does not yet (webhook still on the way), or one on hold, did not block a second checkout. | Fixed: for plans, checkout also lists the customer's subscriptions in Stripe and refuses (409 `plan_managed_elsewhere`, message "use Manage subscription") while any is `active, trialing, past_due, unpaid, incomplete, paused`. A plan from Google/Apple still gives 409 with `managed_by` (`google`/`apple`) so the page says where to manage it. Packs stay allowed. Tested (six statuses, other account, ended subscription). The daily reconcile and the `DuplicateSubscription` alarm remain the second net (`-c payDuplicateAction=refund` is available, default alert). |
| Customer Portal | cancel at period end, update card, invoices, switch among the four prices. **Gaps in the setup script**: upgrades used `create_prorations` (billed at the next invoice, but the engine gives the new plan's credits at once) and downgrades were not scheduled (Stripe would apply them immediately, the engine assumes the renewal). | Fixed: `proration_behavior: always_invoice` and `schedule_at_period_end` for `decreasing_item_amount` and `shortening_interval`. Known edge: after a mid-period upgrade the "last payment" the engine sees is the proration invoice, so a 14-day withdrawal right after an upgrade refunds that amount only. Note Stripe's rule that a subscription with a schedule (a pending downgrade) is cancel-only in the portal until the change applies. |
| Return URLs | `success_url = <origin>/wallet/return?result=success&session_id={CHECKOUT_SESSION_ID}`, `cancel_url = .../wallet/return?result=cancel`, portal returns to `<origin>/wallet`. The return page never fulfils; it polls the plan. | OK. `<origin>` is `payReturnOrigin` (prod default `https://app.videomk.com`). |
| EN / ES copy | Every `plan.pay.*` message exists in both languages (checked); consent boxes and refund policy EN and ES (`pay_consent.py`); Checkout page language follows the person's locale. | OK. |
| 14-day refund text at checkout | The refund policy sits on the plans page next to the two consent boxes, but the Stripe-hosted page showed nothing. | Fixed: `custom_text.submit.message` on the Checkout page (EN and ES, under 1200 characters, `pay_consent.CHECKOUT_NOTE`) says the 14-day refund of unused credits, where to ask, and how cancelling works. The legal text still needs the lawyer's read (Q4). |
| Tax settings | `pay_tax_mode`: `managed` (**now the default**, owner decision: `managed_payments[enabled]=true`, and none of the parameters Stripe controls) or `stripe_tax` (plain Checkout: `automatic_tax`, `tax_id_collection`, billing address required). Product tax code `txcd_10105001` is on Stripe's eligible list; prices `tax_behavior: exclusive` unless chosen otherwise. | Fixed: managed mode used to send `billing_address_collection` and `invoice_creation` (packs), which Managed Payments does not allow. Both modes tested. Section 3. |
| Invoices | Under Managed Payments Stripe (Link) sends receipts, invoices and refund emails itself; in the fallback mode subscription invoices are automatic and receipts depend on a Dashboard switch. The portal shows invoice history. | Runbook step 1. |
| Managed Payments differences | Stripe may cancel (data-deletion request), refund (within 60 days, on its own) or accept a dispute; a deleted subscription answers 404 on re-read, which used to retry five times into the dead-letter queue. | Fixed: the deleted event is applied from its own object; later events for a vanished subscription are acknowledged. Section 3. |
| Admin cancel / refund | None existed (only the person's own withdrawal). | Added `pay_admin.py cancel <user> [--refund \| --at-period-end] [--strike] [--apply]`: dry run by default, acts only through Stripe (cancel, refund of the last payment in full), the engine follows from the webhook events, no strike unless asked. Tested. |
| Setup script | `pay_stripe_setup.py` read the key from a file. | New `stripe_setup.py` reads it from Secrets Manager, shows a plan first, stores the signing secret straight into Secrets Manager (never printed), detects drift (price amount, product name and tax code, webhook event list). |
| Secrets exposure | The runtime policy grants `GetSecretValue` on `videomk/<stage>/pay/stripe-*`. A setup key stored as `videomk/<stage>/pay/stripe-setup` would have been readable by the Lambdas. | The setup key lives under **`videomk/<stage>/pay-setup/stripe`** (tested not to match the runtime pattern) and is deleted after setup. |
| Stripe API version | Pinned `2025-03-31.basil`, readers accept both shapes. | OK; confirm in Workbench that the account accepts it (section 4, step 1; the Managed Payments pages require basil or later). |

Not fixed, listed as gaps for later: Terms, Privacy and delete-account page changes (design 5.4; the Terms page says purchases are not available: **must change before `purchases_web_on` goes on, even on QA if real people can reach it**), the account-deletion worker cancelling the Stripe subscription, `pay_report.py`, price-change handling, "no webhook for 7 days" alarm (`-c paySilentAlarm=1` when there are payers).

## 3. Q1 DECIDED by the owner (3 Dec 2026): Agilegency Ltd (UK) sells, through Stripe Managed Payments

Owner decisions: the seller is **Agilegency Ltd (UK)**; the web uses **Stripe Managed Payments** (Stripe is the merchant of record: it collects, files and remits VAT and sales tax in 80+ countries, handles fraud, disputes and transaction support); the **14-day refund wording is approved** (`pay_consent.py`, the Checkout line). Still to be confirmed by a lawyer: the consent boxes (Q4 lawyer read before the first live charge).

What the Stripe pages say (read 3 Dec 2026: `payments/managed-payments/set-up`, `update-checkout`, `how-it-works`, `eligibility`) and what the code does about each:

| Stripe says | In the code |
|---|---|
| Set `managed_payments[enabled]=true` on the Checkout Session. **API version `2025-03-31.basil` or later: no Preview header is needed any more** (the brief expected a Preview version; the pages now say basil or later, which is the version the stack already pins). | `pay_tax_mode = managed` adds `managed_payments: {enabled: true}`. `API_VERSION` unchanged. The first sandbox call proves it. |
| Remove parameters Stripe controls: `automatic_tax`, `tax_id_collection`, `customer_update[name/address]`, `payment_method_types`, `payment_method_configuration`, `adaptive_pricing`, shipping, Connect fields, `invoice_creation`, `subscription_data.invoice_settings`, `subscription_data.default_tax_rates`. Stripe collects the name and billing address itself. | None of them is sent in managed mode (and `billing_address_collection` is not sent either). Tested against the whole list. In the plain fallback mode they are sent as before. |
| Products need an eligible digital tax code. `txcd_10105001` (AIaaS, cloud based, personal use) **is on the eligible list**; business use is `txcd_10105002`. GB is a supported seller location. | The setup script already puts `txcd_10105001` on both products and fixes a product whose code differs. |
| Payment methods are chosen by Stripe (dynamic payment methods; settings by Stripe's own page, support.stripe.com/questions/payment-method-configurations-for-managed-payments). Cards, Apple Pay, Google Pay, Link ("Onelink") everywhere; local methods by country; Klarna and Afterpay off. | Nothing to configure in code. Delayed methods are handled by the existing `checkout.session.async_payment_*` events (a subscription whose first payment is pending is `pending` until `invoice.paid`). |
| Events are the usual ones (`checkout.session.*`, `invoice.*`, `customer.subscription.*`, `charge.*`). Customers can also **cancel or change the subscription on Stripe's own Link website**, and **Stripe may refund within 60 days on its own** (eligible refund requests are auto-approved unless the Dashboard setting is changed) and **handles disputes itself** (it may accept one). A refund includes the tax. | All of these arrive as the same events and are applied from Stripe's truth: cancel or change = `customer.subscription.*`; a Stripe-made full refund = `charge.refunded` ends the plan and removes unused plan credits (amounts include tax on both sides, so "full" is still full); a dispute still ends the plan, won gives it back. A Stripe-made refund counts as a refund strike only if credits had been used (same rule as before); consider switching the Dashboard auto-approve setting off if that is not wanted. Tested (`test_a_refund_stripe_makes_by_itself...`). |
| **Data deletion**: if a customer asks Stripe to delete their data, Stripe cancels the subscription and deletes the Subscription, Invoice, Charge, Customer objects. | A re-read that answers 404 used to retry five times and land in the dead-letter alarm. Now `customer.subscription.deleted` is applied from the event's own subscription object when Stripe no longer has it, and any other event for a vanished subscription is acknowledged (`SubscriptionGone` metric). Tested. |
| Receipts, invoices, refund emails and some renewal emails are sent **by Stripe (Link), not by us; the Dashboard receipt settings do not affect them**. Upcoming-renewal, expired-card and failed-payment emails are still ours to set (Settings, Billing, Subscriptions and emails). Customer sees "Sold through Link" and the statement shows `LINK.COM* <your descriptor>`. | Runbook step 1 updated. The checkout page footer shows Stripe's standard payment terms. |
| Customer Portal is allowed ("additional subscription management from your own website"); `subscription.default_payment_method` cannot be set through the API for these subscriptions, but the customer can in the portal. | Nothing in the code sets it. |
| Only **new** subscriptions bought through a Managed Payments Checkout are covered; existing ones are not. No custom domain on the checkout page; no Connect; subscriptions only through Checkout. | We create subscriptions only through Checkout (the sandbox helper creates test ones through the API: they are plain Stripe subscriptions and are not Managed Payments). |
| Prices use the price's own `tax_behavior` (default exclusive, "Include tax in prices" in Dashboard Tax settings). | `stripe_setup.py --tax-behavior exclusive` (default) or `inclusive`. **Open question for the owner, below.** |

**Fallback switch.** `plans_admin.py config set pay_tax_mode stripe_tax --stage <stage>` gives plain Checkout with Stripe Tax (Agilegency Ltd is then the seller and must register for tax itself). It is a knob only: **there is no automatic fallback**, because who the seller is is a legal fact (a session refused because Managed Payments is not active answers a plain 502 `store_unavailable`, once, in the mode that was asked for). The default is `managed` from this change on; with the web switch off it changes nothing.

**Open question for the owner (Q1b): tax-exclusive or tax-inclusive prices.** Exclusive (the Stripe default): the page says USD 20 and Checkout adds VAT or sales tax on top (UK and EU buyers pay more than USD 20). Inclusive: USD 20 is what everybody pays and our net falls by the tax in taxed countries; consumer-facing prices in the UK and EU are normally shown tax-inclusive. A Stripe price's `tax_behavior` cannot be changed later, so decide before the first live price (test prices can be remade: `stripe_setup.py --tax-behavior inclusive --fix-prices --apply`). I recommend **inclusive for a consumer app sold in the UK and EU**; the margin effect is a cost, so the lead should price it in before the owner decides.

### Fees and margin on the web (owner's brief, 3 Dec 2026)

Managed Payments adds **3.5% of the full amount including tax** on top of the normal Stripe processing fees (card fee, plus international and currency-conversion fees where they apply) and Stripe Billing's pay-as-you-go fee on subscriptions. The lead's all-in estimate is **about 6 to 7% on the web against 15% for Apple and Google at their small-business rates**. The percentages other than the 3.5% are not re-checked here (Stripe's pricing page was not read): confirm on stripe.com/pricing before the live launch.

Margin at the design's mean all-in cost of USD 0.0163 per displayed credit (x10 scale; design 2.3), current prices (Pro USD 20 for 300 credits, Max USD 100 for 2000), tax excluded from the fee base for simplicity:

| Product | Gross per credit | Net, Apple / Google (15%) | Net, web at 6.5% | Net, web at 8.5% (US card, USD 20 plan, fixed 30c counted) | Margin Apple / Google | Margin web 6.5% | Margin web 8.5% |
|---|---|---|---|---|---|---|---|
| Pro monthly | 0.0667 | 0.0567 | 0.0623 | 0.0610 | 71.2% | 73.8% | 73.3% |
| Max monthly | 0.0500 | 0.0425 | 0.0468 | 0.0463 | 61.6% | 65.1% | 64.8% |

Reading: the web keeps about 1.5 to 3.5 margin points more than the stores, not 8 points, because the cost of a credit dominates; the web fee is about half of a store's. The older table in design 2.3 (card fee only, Managed Payments fee "unknown", old prices) is superseded by this one. Inclusive prices would lower the web column by the tax share in taxed countries (about 20 percent of the gross in the UK and most of the EU: net per credit falls by that share before the fee), which is why Q1b matters.

## 4. Runbook: pay stack on QA in Stripe TEST mode (sandbox)

Who: **O** = owner (Stripe Dashboard and his own terminal), **L** = lead or an agent. QA stage = account `552357225438`, region `eu-west-1`, AWS profile `qa`. All commands from the repo root. **Secret names and JSON shapes are final:**

| Secret | JSON | Who reads it |
|---|---|---|
| `videomk/qa/pay/stripe` | `{"secret_key": "rk_test_...", "webhook_secret": "whsec_..."}` (optional `webhook_secret_previous` during a rotation) | the pay Lambdas, at run time, by name |
| `videomk/qa/pay-setup/stripe` | `{"secret_key": "rk_test_..."}` | only the setup and sandbox scripts run by a person; delete when done. Its name is outside the pattern the Lambdas may read. |

### Order in short (two steps for the webhook secret)

1. **Owner**: Dashboard (step 1), create the keys, store the **runtime key** (and the setup key) with the commands of step 2. Tell the lead "stored".
2. **Lead**: deploys the pay stack (step 3) and **tells the owner the webhook URL** (`<PayApiUrl>/purchases/webhooks/stripe`).
3. **Webhook signing secret, either way**: (a) **default, nothing for the owner to do**: the lead runs `stripe_setup.py --stage qa --apply`, which creates the endpoint with the 15 events through the API and writes the signing secret straight into `videomk/qa/pay/stripe`; or (b) the owner creates the endpoint in the Dashboard with that URL and the event list below, and stores the `whsec_` with the `store_whsec` command of step 2.

### Step 1 (O): Stripe Dashboard, sandbox / test mode, once

1. Sign in at dashboard.stripe.com and switch the **Test mode / sandbox** toggle on (top right). Everything below is in test mode.
2. Settings, **Business, Public details**: public business name (Agilegency Ltd / VideoMK as the owner decides), **support email (hello@videomk.com: Stripe uses it for every Managed Payments escalation, keep it read)**, statement descriptor, website `https://videomk.com`, Terms `https://videomk.com/terms`, Privacy `https://videomk.com/privacy`. Settings, **Checkout**: the same Terms and Privacy links (the Managed Payments page footer shows them).
3. **Apply for and activate Managed Payments**: dashboard.stripe.com/settings/managed-payments (Stripe reviews the business: GB is a supported location, AI as a service tax codes are eligible). Set the refund auto-approval preference there as the owner wants. Activation in sandbox is needed for the sandbox test; if it is not yet active the first checkout answers 502 and the lead can switch `pay_tax_mode stripe_tax` to test the rest.
4. Settings, **Billing, Subscriptions and emails**: turn on **Smart Retries**, the one-week schedule, and under "If all retries for a payment fail" choose **Cancel the subscription**. Keep the emails for failed payments, expiring cards and upcoming renewals on. (Receipts, invoices and refund emails are sent by Stripe itself under Managed Payments; the receipt settings do not apply.)
5. Settings, **Tax**: Managed Payments handles tax collection and remittance; set **Include tax in prices** to the owner's answer to Q1b (default: not included).
6. Settings, **Branding**: logo and colour (the Managed Payments page keeps Stripe's standard footer).
7. Payment methods: nothing to set for Managed Payments (Stripe chooses; see its support page for the configuration).
8. Developers, **API keys, Create restricted key**, twice, in test mode: `videomk-qa-runtime` and `videomk-qa-setup`. Exact permissions (everything else **None**; names as the Dashboard lists them, **[unverified without an account]**: if a sandbox call answers 403 the error names the missing permission):

   | Key | Permissions |
   |---|---|
   | `videomk-qa-runtime` | **Checkout Sessions: Write**. **Customers: Write**. **Customer portal: Write** (creates portal sessions). **Subscriptions: Write**. **Charges and Refunds: Write**. **PaymentIntents: Read**. **Invoices: Read**. **Prices: Read**. **Products: Read**. **Events: Read**. |
   | `videomk-qa-setup` (temporary, deleted after setup) | **Products: Write**. **Prices: Write**. **Customer portal: Write** (it also covers configurations). **Webhook Endpoints: Write**. For the sandbox helper also **Customers: Write**, **Subscriptions: Write**, **PaymentMethods: Write**, **Test clocks: Write**. In sandbox only, if the list is confusing, a standard `sk_test_...` key may be stored as the setup secret (test data only). |

   Reveal each key once and paste it **only into the hidden prompt** of step 2. Never into chat, email, a repo file or a commit.

### Step 2 (O): store the keys in Secrets Manager (nothing is echoed, nothing enters shell history)

Run in your own terminal (zsh or bash). `read -s` means "silent" in bash but "save to history" in zsh, so the prompt below uses `stty -echo; read -r`, which hides the paste in both and keeps the value out of the command line and out of history. The temporary file is private (umask 077) and removed.

```
export AWS_PROFILE=qa AWS_REGION=eu-west-1 AWS_DEFAULT_REGION=eu-west-1
store() {   # store <secret name> <description>: the restricted key becomes {"secret_key": ...}
  printf "Paste the key for %s, then Enter (hidden): " "$1"; stty -echo; read -r KEYVAL; stty echo; echo
  umask 077; T="$(mktemp)"; KEYVAL="$KEYVAL" python3 -c 'import json,os;print(json.dumps({"secret_key":os.environ["KEYVAL"]}))' > "$T"
  aws secretsmanager create-secret --name "$1" --description "$2" --secret-string "file://$T" --query Name --output text
  rm -f "$T"; unset KEYVAL T
}
store videomk/qa/pay/stripe "VideoMK QA Stripe sandbox: runtime key and webhook signing secret"
store videomk/qa/pay-setup/stripe "VideoMK QA Stripe sandbox: setup key (delete after setup)"
```

Each call prints only the secret's name. Only if you take path (b) for the webhook secret (you created the endpoint in the Dashboard), later run:

```
store_whsec() {   # adds webhook_secret to videomk/qa/pay/stripe, keeping secret_key
  printf "Paste the webhook signing secret (whsec_...), then Enter (hidden): "; stty -echo; read -r WH; stty echo; echo
  umask 077; T="$(mktemp)"
  CUR="$(aws secretsmanager get-secret-value --secret-id videomk/qa/pay/stripe --query SecretString --output text)" WH="$WH" \
    python3 -c 'import json,os;d=json.loads(os.environ["CUR"]);d["webhook_secret"]=os.environ["WH"];print(json.dumps(d))' > "$T"
  aws secretsmanager put-secret-value --secret-id videomk/qa/pay/stripe --secret-string "file://$T" --query Name --output text
  rm -f "$T"; unset WH T
}
store_whsec
```

Rotating a key later: delete nothing, run the same pattern with `put-secret-value` instead of `create-secret`.

### Step 3 (L): deploy the pay stack on QA (no purchase is possible yet: every route answers 501)

```
cd backend
AWS_PROFILE=qa AWS_REGION=eu-west-1 npx --yes aws-cdk@latest diff videomk-qa-pay --no-change-set -c stage=qa -c pay=1 -c payReturnOrigin=http://localhost:4321 -c payAlertEmail=<owner email>
AWS_PROFILE=qa AWS_REGION=eu-west-1 npx --yes aws-cdk@latest deploy videomk-qa-pay --require-approval never -c stage=qa -c pay=1 -c payReturnOrigin=http://localhost:4321 -c payAlertEmail=<owner email>
```

(`npx aws-cdk@latest`: the CLI on the Mac, 2.1129, is older than the library needs, as `deploy_prod.sh` does.) The stack reads the main stack's names from the deployed launcher. SNS asks the alert address to confirm: the owner clicks the email. Outputs: `PayApiUrl` (webhook URL = it plus `/purchases/webhooks/stripe`), `PayTableName`, `StripeSecretName`.

### Step 4 (L): create the Stripe objects (the first script call to Stripe)

```
python backend/scripts/stripe_setup.py --stage qa            # dry run: reads Stripe, prints what it would create (4 prices, 2 products with tax code txcd_10105001, portal, webhook for <PayApiUrl>/purchases/webhooks/stripe)
python backend/scripts/stripe_setup.py --stage qa --apply    # creates them; the webhook signing secret goes straight into videomk/qa/pay/stripe (webhook_secret). Skip this if the owner took path (b)
python backend/scripts/stripe_setup.py --stage qa            # again: must change nothing
aws secretsmanager delete-secret --secret-id videomk/qa/pay-setup/stripe --force-delete-without-recovery --profile qa --region eu-west-1
```

Prices from `plans.PRICES_USD`: Pro 20.00 a month / 200.00 a year, Max 100.00 / 1000.00 (lookup keys `pro_monthly`, `pro_yearly`, `max_monthly`, `max_yearly`), USD only, `tax_behavior exclusive` unless `--tax-behavior inclusive`. The endpoint listens to these 15 events (`pay_stripe.HANDLED_EVENTS`), API version `2025-03-31.basil`: `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, `invoice.paid`, `invoice.payment_failed`, `invoice.payment_action_required`, `customer.subscription.created`, `.updated`, `.deleted`, `.paused`, `.resumed`, `charge.refunded`, `charge.dispute.created`, `charge.dispute.closed`, `radar.early_fraud_warning.created`.

### Step 5 (L): point the main API at the pay stack and switch the web on (QA only)

```
python backend/scripts/plans_admin.py config set pay_api_base <PayApiUrl> --stage qa
python backend/scripts/plans_admin.py config set pay_tax_mode managed --stage qa           # the default; `stripe_tax` is the fallback if Managed Payments is not active yet
python backend/scripts/plans_admin.py config set purchases_web_on true --stage qa          # only when the Terms page no longer says purchases are unavailable, or only the owner's test accounts reach QA
```

Off again: `plans_admin.py config set purchases_web_on false --stage qa`. Prod stays off: nothing in this run touches prod.

### Production later (not now)

Same steps with `--stage prod`, live keys (`rk_live_...`), `stripe_setup.py --stage prod --live`, `payReturnOrigin=https://app.videomk.com` (default), `-c payLivemode` at its prod default, Managed Payments active in live mode, and the launch gates of design 7.3 (prod Bedrock quota, legal sign-off, Terms page live, a live smoke test with the owner's own card, Q1b decided).

## 5. Test plan (Stripe test mode on QA)

### 5.1 Setup of the test session

* Web: `cd frontend && PUBLIC_API_BASE=https://rj1uhfqld0.execute-api.eu-west-1.amazonaws.com/prod PUBLIC_AUTH_DOMAIN=https://videomk-qa-225438.auth.eu-west-1.amazoncognito.com PUBLIC_COGNITO_CLIENT_ID=7g62dmqrbs2prbvffqihi39b25 npm run dev` (public QA values from `docs/WEB_LIVE_2026-12-01.md`, port 4321), sign in with a QA test account. The plans page is `/wallet/plans`. (app.videomk.com is on the prod stage since R441.)
* Watch an account: `python backend/scripts/pay_admin.py status <user id> --stage qa`. Recording: each pass goes in with `scripts/record_test_run.py --by payments-web --label stripe-sandbox-qa --manual --result pass --notes "... spend USD 0, Stripe test mode" --artifact <screenshots>`.
* Cards (Stripe test cards, any future expiry, any CVC): success `4242 4242 4242 4242`; 3-D Secure `4000 0025 0000 3155`; decline `4000 0000 0000 9995`; attaches then fails when charged `4000 0000 0000 0341`; dispute `4000 0000 0000 0259`. Under Managed Payments the page also asks for email and phone; a Link ("Onelink") test passcode is `000000`.

### 5.2 Checklist

| # | Case | How | Expect |
|---|---|---|---|
| 1 | Dark | `purchases_web_on` off: open `/wallet/plans`; `POST .../purchases/web/checkout` | page says plans cannot be bought here yet; 501 |
| 2 | Switch on | step 5 | plans page shows Pro and Max, boxes unticked, pay button off until both are ticked |
| 3 | Managed Payments page | Pro monthly, card 4242, billing address in the UK, then in the US and in Spain | the page is Stripe's Managed Payments page ("Sold through Link"), shows the 14-day refund line (EN, then ES), tax added (exclusive) or included per Q1b; if Stripe refuses the session the answer is a plain 502: read the Stripe error in the pay API's log (`PAY_STRIPE_ERROR`) and check that Managed Payments is active, that `custom_text` is accepted, then fall back with `pay_tax_mode stripe_tax` |
| 4 | Buy, success | continue from 3 | return page "Setting up your plan..." then Pro; `status` shows plan Pro source web, first credits, `CHK#` consent proof; Dashboard shows the tax withheld |
| 5 | Duplicate refused | plans page again; call checkout by hand; a second tab opened before the first purchase finished | no buy form, "Manage subscription"; 409 `plan_managed_elsewhere`, also as soon as Stripe has the subscription |
| 6 | 3-D Secure, decline | a second test account, cards 3155 and 9995 | plan appears only after the challenge; a decline shows in Stripe and no plan appears |
| 7 | Renewals, test clock | `stripe_sandbox.py start --stage qa --user <id>` (dry run, then `--apply`), `advance --days 31` three times. (Sandbox subscriptions made through the API are plain Stripe ones, not Managed Payments: this tests the engine, not the page.) | each renewal keeps the anchor and grants the month once; Dashboard, Developers, Events, Resend: nothing changes |
| 8 | Failed renewal | `breakcard` (card 0341), `advance --days 31`, then `advance --days 8` | plan stays (grace), no new credits; after 7 days reads Free (hold); `fixcard`, pay the open invoice: plan returns |
| 9 | Portal | "Manage subscription" | portal opens on billing.stripe.com, returns to `/wallet`; also open the customer's Link order page and cancel there: the plan shows "ends on ..." within seconds |
| 10 | Upgrade, downgrade | portal: Pro to Max, then back | Max charges the difference at once with a new anchor; the downgrade is scheduled for the renewal |
| 11 | Cancel at period end | portal | "Ends on ... and does not renew"; after the date (test clock) plan is Free |
| 12 | Refund from Dashboard (as Stripe would) | partial, then the rest | partial: plan stays, recorded; full: plan ends, unused plan credits removed |
| 13 | Admin refund and cancel | `pay_admin.py cancel <id> --refund` (dry run), then `--apply` | refund and cancel in Stripe, engine follows, no strike |
| 14 | Dispute | card 0259, close as won | plan ends; won: plan and credits return once |
| 15 | Withdrawal in 14 days | plans page "Withdraw from this purchase" | amount shown (unused share of the last payment, tax included), confirm: refund, plan ends, no strike |
| 16 | Spanish | switch language | every string on plans, return pages, the refund line on the Stripe page |
| 17 | Alarms | 20 calls with a bad signature (`curl -X POST <hook> -H 'Stripe-Signature: t=1,v1=00' -d '{}'`) | alarm email; reconcile run once from the console shows `checked` |
| 18 | Cross-channel | give an account a Google or Apple plan by hand (`wallet_admin.py plan`), try web checkout | 409 with `managed_by`, page says where to manage it |
| 19 | Data deletion | in the Dashboard delete a sandbox customer (or let Stripe cancel): the subscription ends | plan ends, no dead-letter message |

Automatic coverage with no network: `tests/test_pay_stripe_fixtures_r444.py` (recorded-shape event fixtures through the real signature check and the worker, each event twice; the gap tests; Managed Payments parameters, default and fallback; gone subscription; Stripe-made refund), `tests/test_stripe_setup_r444.py` (setup script, sandbox helper, `pay_admin cancel`). When QA keys exist, replace the fixture files with captures from the Dashboard (Developers, Events, copy the JSON); the test replays whatever is in `tests/fixtures/stripe/`.

## 6. What I need from the owner

1. **Stripe sandbox** set up per step 1 (business details for Agilegency Ltd, support email, Smart Retries).
2. **Apply for Managed Payments** (dashboard.stripe.com/settings/managed-payments) and say when it is active in sandbox.
3. **Two restricted test keys** created with the exact permission list of step 1.8 and **stored with the `store` commands of step 2** (runtime and setup). Tell the lead only "stored".
4. **Webhook secret**: nothing, if the lead runs `stripe_setup.py --apply` (default); otherwise create the endpoint with the URL the lead gives you and run `store_whsec`.
5. **Click the SNS confirmation email** after the deploy and name the address for `payAlertEmail`.
6. **Q1b**: prices tax-inclusive or tax-exclusive (recommended: inclusive for UK and EU consumers; decide before the first live price).
7. **Q4**: a lawyer's read of the consent boxes (the refund wording is approved).
8. **Terms and Privacy pages** still say purchases are unavailable: change before `purchases_web_on` is on anywhere real people can reach.
9. Later, for live: live-mode Managed Payments activation, a live restricted key pair, and the owner's own card for the smoke test.

## 7. Risks

* **Managed Payments is activated by Stripe's review**: until it is active in the account (sandbox and live) a managed checkout is refused (502). The fallback is a deliberate knob, never automatic, and changes who the seller is.
* `custom_text` (the refund line) and `locale` are not on Stripe's list of unsupported parameters, but they were not tried with Managed Payments: check item 3 of the checklist first; if Stripe refuses them, the refund line moves to the plans page only (the approved text is already there).
* Restricted-key permission names are written from memory of the Dashboard (no account to check): a sandbox call may answer 403 naming a missing permission; adding it is one click.
* The live web is on the prod stage: QA payments are tested from a local dev server only; do not point the prod web build at a QA pay stack.
* `test_plans_cdk` frugal test already fails on main (500 resources in the all-flags synth against a limit of 495): any change to the main stack needs the lead's call. Pay work does not touch it.
* Under Managed Payments Stripe may refund a customer within 60 days without our approval and may accept disputes: revenue and plan state follow Stripe's decision; only the auto-approval preference in the Managed Payments settings limits it.
* An upgrade followed by a withdrawal inside 14 days refunds only the proration invoice (section 2).
* Web fee about 6 to 8.5% all-in (3.5% Managed Payments on the full amount including tax, plus processing and Billing fees): not re-verified on Stripe's pricing page.
