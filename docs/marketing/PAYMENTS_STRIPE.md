# VideoMK Pulse: web payments with Stripe (R200, decision D4, 29 Nov 2026)

**Decision made (owner, 29 Nov 2026):** the web payment provider for business subscriptions and credit top-ups is **Stripe** (the owner has an active account). **Pricing itself is not decided** ("too early"): this document defines the mechanism only. No price, plan ladder or margin is fixed anywhere in the pack; only measured cost per video is kept (`ARCHITECTURE.md` section 11). Labels: **L** read on the Stripe pricing page on 29 Nov 2026 (the page served was the **UK** site in GBP: check the page of the owner's legal entity country before budgeting), **E** estimate, **CNV** could not verify.

## 1. Scope

| In scope (web only) | Out of scope |
|---|---|
| Business customers of VideoMK Pulse paying on the web: a **subscription** (monthly or annual, units TBD) and **credit top-ups** (one-off packs) | Consumer iOS/Android credit purchases: **they stay on the stores** (Apple/Google in-app purchase), unchanged (`docs/CREDITS.md`, `docs/PLANS.md`) |
| Invoices, tax/VAT, receipts, refunds, failed-payment handling | Any price decision, discounts, margin targets (decision D4: too early) |
| Granting credits into the VideoMK workspace wallet | Card data handling (never ours), crypto, bank-transfer-only flows (later) |

## 2. How Stripe maps to what already exists

| VideoMK Pulse concept | Stripe object | Mapping rule |
|---|---|---|
| Workspace (one per customer company, `DATA_MODEL_AND_STATE.md`) | **Customer** | `customer.metadata.workspace_id = w_...`; one Stripe customer per workspace; the module stores `stripe_customer_id` on the `billing` row, never card data |
| Plan (the opaque `plan` code on the workspace, names TBD) | **Product + recurring Price** | the Price carries `metadata.plan_code` and `metadata.credits_per_period`; changing prices means new Price objects, never edits |
| Credit pack (top-up) | **Product + one-time Price** | `metadata.credits = N` |
| Buying (subscription start, top-up) | **Checkout Session** (`mode=subscription` or `mode=payment`) | created by the module API with `client_reference_id = workspace_id`, `metadata.workspace_id`, success/cancel URLs on our domain; Stripe hosts the page |
| Self-service (change plan, cancel, update card, download invoices) | **Customer Portal** | link created per session, scoped to that customer |
| Credit wallet in VideoMK | VideoMK per-workspace-account wallet; grants through `S03` | **the module grants, never debits** (`VIDEOMK_SERVICE_API.md` section 6): grant idempotent by `ref` |
| Invoice and receipt | **Invoice** (subscription invoices automatic; for packs, enable invoice creation on Checkout) | Stripe-hosted invoice PDF; the module stores the invoice id and number only |
| Tax | **Stripe Tax** | section 5 |

**Webhook to wallet flow (the only way credits are granted):**

| Stripe event | Module action | Idempotency key for `S03` |
|---|---|---|
| `checkout.session.completed` (mode payment, `payment_status=paid`) | grant `metadata.credits` to the workspace account | `ref = pi_...` (the PaymentIntent id) |
| `invoice.paid` (subscription renewal or first payment) | grant the period's credits (`credits_per_period`), optionally with `expires_in_days` | `ref = in_...` (invoice id) |
| `invoice.payment_failed` | mark billing `past_due`, e-mail the owner, after the grace period set workspace `paused` through `S27` (no new videos; existing videos stay downloadable) | n/a |
| `customer.subscription.deleted` / `updated` | update plan state; no clawback of credits already granted | n/a |
| `charge.refunded`, `charge.dispute.created` | flag the workspace, notify support; **credit clawback is an open item**: `S03` is grant-only today; proposal: an admin-only negative adjustment (`op: "adjust"`, audit-logged) added to `S03`, not exposed to Stripe handlers; until then support handles refunds manually | `ref = re_...` or `dp_...` |
Every handler is a conditional write on `B#GRANT#<ref>` (`DATA_MODEL_AND_STATE.md`), so a replayed event never grants twice. The daily reconciliation job compares Stripe paid invoices with `B#GRANT` rows and `S04` usage and alarms on any mismatch.

## 3. Security of the webhook endpoint

* Public HTTPS endpoint `POST /billing/stripe/webhook` in the module stack (separate Lambda, own role: may write `B#` rows and call `S03`/`S27`, nothing else).
* **Verify the signature on the raw body** with the endpoint **signing secret** (`Stripe-Signature`, official library `Webhook.construct_event`), tolerance 5 minutes (default), reject on any failure with 400 and a counter metric; parse JSON only after verification.
* Signing secret and API keys live in **Secrets Manager** (KMS), never in the repo, CDK context, logs or environment dumps; use **restricted API keys** (`rk_...`) with only the permissions needed (Checkout Sessions write, Customers write, Subscriptions read, Billing Portal write, Invoices read); a separate key for test and live mode.
* **Dedupe by `event.id`** (DynamoDB conditional put with a TTL of 7 days), return 2xx fast and do the work asynchronously via SQS (Stripe retries up to 3 days with backoff; our handler must tolerate out-of-order events: fetch the object from Stripe when state matters rather than trusting event order).
* The endpoint trusts nothing in the event for identity except `metadata.workspace_id` that **we** set at Checkout creation, and cross-checks that the Stripe customer id matches the stored one for that workspace (a mismatch is an alarm, not a grant).
* WAF/rate rule on the path; optional allowlist of Stripe's published webhook IPs (they can change: if used, refresh from Stripe's list); alarms on signature-failure spikes; one webhook endpoint per mode (test and live) with separate secrets.
* Kill switch: SSM flag `stop_billing_grants` makes the handler queue events without granting (so nothing is lost while investigating).

## 4. Test mode first (order of work)

1. Build and test entirely in **Stripe test mode** (test keys, test cards, test clocks for renewals and failed payments, Stripe CLI `stripe listen` to the local handler). Deterministic unit tests with recorded event fixtures (no network, no cost).
2. QA stage (account 552357225438) is wired to test mode only. Live keys exist only on prod and only when the owner says (prod account is untouched until then).
3. Go-live checklist: live-mode products and prices created by the owner in the dashboard; webhook endpoint registered in live mode; one real small purchase by the owner with an immediate refund; reconciliation job green for a week; legal items done (section 6).

## 5. Tax, VAT and invoices (Stripe Tax)

* Use **Stripe Tax** on Checkout and Billing: automatic calculation, tax IDs collected on Checkout (`tax_id_collection`) so EU business customers with a VAT number get **reverse charge** where applicable; prices shown tax-exclusive for business buyers.
* The owner must **register for VAT/tax** in the jurisdictions where it applies and tell Stripe (Stripe Tax calculates and reports, but does **not** register or file for you: **CNV** exact current wording, read before launch). For EU cross-border B2C digital services the OSS scheme exists; our buyers are business customers, so most sales are B2B reverse charge.
* Fees (**L**, UK page): Stripe Tax Basic no-code 0.5 % per transaction where registered; Billing pay-as-you-go 0.7 % of billing volume; card processing for European cards 2.5 % + 20p (UK page; the EEA entity page differs: verify); Checkout has no separate fee; post-payment invoices 0.4 % capped at USD 2. **E:** for a EUR 100 subscription charge the Stripe stack costs roughly 3.7 % + a fixed fee, to be set against the video cost per unit; to be re-checked with the owner's country page.
* Invoices: Stripe-hosted, sequential numbering per account, company details and VAT ID from the dashboard settings; customers download from the Customer Portal.

## 6. What NOT to do

* **No card data ever touches our servers, logs or database.** Only Stripe-hosted Checkout and Customer Portal; no custom card form, no Stripe Elements on our domain in the first version (keeps us at the lightest PCI scope, SAQ A).
* **No consumer in-app digital goods on the web.** Consumer iOS/Android credits and plans stay on Apple/Google in-app purchase. The business web purchase is a **separate** flow for business accounts of VideoMK Pulse; the consumer apps do not link to or advertise web checkout for consumer credits. Apple and Google rules on external purchase links and on business/enterprise sales differ by region and change: **legal review before any app screen mentions the web checkout** (list item in `PUBLISHING_AND_COMPLIANCE.md` section 10).
* Do not store or derive prices in the client: the server picks the Price id from its own table by plan code.
* Do not grant credits from the browser redirect (`success_url`): only from verified webhooks.
* Do not log webhook bodies (they contain emails and addresses): log event id, type, workspace id.
* Do not use live keys on QA; do not put keys in the repo, environment files or chat; do not disable signature verification "for testing".
* Do not build a custom invoice or tax engine; do not decide prices before the owner does.

## 7. Work and open items

| Item | Detail |
|---|---|
| Work package | WP-M12 (billing) in `WORK_PACKAGES.md`: Checkout + webhook + grant + reconciliation, test mode; needs the svc `S03` (SVC1) or, for the first slice, an admin grant script |
| Owner actions | confirm the legal entity and country of the Stripe account; enable Stripe Tax and register for VAT where required; create products/prices **when pricing is decided**; add the privacy policy and terms URLs to Checkout settings; live keys and webhook secret only into Secrets Manager on prod |
| Open | credit clawback on refund/dispute (needs an admin-only adjust op); refund policy text (credits non-refundable except failed videos, as today: `PUBLISHING_AND_COMPLIANCE.md` section 9); auto top-up (US-M02) uses Stripe saved payment methods with off-session payments and SCA exceptions; annual plans |
Sources: stripe.com/pricing (UK page, read 29 Nov 2026); Stripe docs on Checkout, Billing, Tax, webhooks and restricted keys (read before building: the Stripe API changes versions regularly, pin the API version in the account and in code).
