# Web purchase launch text (R553, 5 Dec 2026)

Prepares the words and the web page for buying on the website with Stripe. `purchases_web_on` is NOT switched on: the lead flips it after the owner agrees.

## What the legal pages now say (en, es, ko, ja)
* Terms (summary, section 7, section 8): paid plans are sold through Google Play on Android and on our website by card through Stripe; purchases on iPhone are "not available yet". On the website prices are in US dollars and include tax. The monthly allowance is released at the start of each month. Stripe is the seller of record under Managed Payments: it takes the payment, collects and files sales tax or VAT and sends the receipt; we never see or store the card number. Two statements are ticked before paying; the 14-day withdrawal and the refund of unused credits are as the Refund policy says. Subscriptions renew until cancelled; for a website purchase cancel in the billing portal (Manage subscription on the Plan page, reached from Credits), where plan switch, card and invoices are too. Android sentence kept (Google Play, cancel in Play, refunds per Play policy). Website refunds are reviewed and refunded by us.
* Refunds page: same intro; website cancel via the billing portal; a short line on Stripe as seller, tax included, requests reviewed by us.
* Privacy: Stripe row now says payments on the website, seller of record (shared: email, billing details and payment method entered on Stripe's page; we get the result, invoice and customer reference, never the card number). The stale "Nothing is on sale yet, we hold no purchase data" paragraph is gone.
* Delete-account page: the old text said "paid plans are not on sale yet" and "when your account is deleted we cancel the subscription at once". The second is NOT true in code (account deletion does not call Stripe), so the page now says: cancel in the billing portal first, deleting the account does not cancel it.
* No credit-to-minutes wording, no weekly-release wording.
* Consent boxes (pay_consent.py): the two box texts and VERSION (2026-12-03.1) are unchanged. Only `REFUND_POLICY` (shown under "Refund policy" on the plans page, not recorded as consent) gains one sentence: Stripe is the seller, prices include tax, requests reviewed by us. Server text, so it reaches people only after the pay stack is redeployed (see deploy log).

## Plans page with the switch on (checked, no switch change)
Two plans (Pro, Max) with monthly/yearly price from the server catalogue (20/200, 100/1000 USD), two unticked consent boxes, "Continue to payment" off until both ticked, goes to a Stripe-hosted URL only (isStripeUrl), "Manage subscription" (portal) for web subscribers, withdrawal button within 14 days, refund policy text, return page /wallet/return with "Setting up your plan..." then the plan, or "Payment received. We are finishing your setup... Nothing is lost." if the server is slow (never a dead end, no zero-credit screen). Gap fixed: a caption under the boxes, "Prices include tax. You pay by card on Stripe's secure page; Stripe is the seller and handles the tax. We never see your card number." (key `wallet.pay_tax_note`, four languages, test added). The native apps contain no link to the web plans page.

## Gaps for the lead (not fixed here)
1. Account deletion does not cancel a Stripe subscription (slice 5 not built). The delete page now tells the truth; a build to cancel on deletion (or block deletion while a web plan is live) is recommended before or soon after the flip.
2. The Terms (shared by the apps) now mention buying on the website. The earlier text already did ("on our website through our payment provider"); the Android purchase screens do not.
3. The consent text lives in the pay stack: `REFUND_POLICY` change reaches prod only after a pay stack deploy (below).

## Tests
`vitest run src/data/legal src/i18n src/components/payUi.test.tsx src/lib/pay.test.ts` 143 passed (ledger label web-stripe-terms-r553); backend consent/pay tests 198 passed (label web-stripe-consent-r553).
