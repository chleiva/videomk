# Deploy log 5 Dec 2026 (f): web purchase launch text, web only, purchases_web_on stays OFF (USD 0)

Code: this commit on top of 97730d26 (docs/WEB_STRIPE_LAUNCH_R553.md). Web account 464863885161, us-east-1, profile `default`. Built from a clean detached worktree of origin/main (/private/tmp/vmk-webstripe). No secrets in this log. No backend was deployed.

## Tests
Frontend `vitest run src/data/legal src/i18n src/components/payUi.test.tsx src/lib/pay.test.ts`: 143 passed (ledger label web-stripe-terms-r553). Backend consent/pay (koja texts, pay handlers, Stripe, Stripe fixtures): 198 passed (label web-stripe-consent-r553).

## Deploy
| Step | Result |
|---|---|
| Rollback copy first | whole buckets synced to scratchpad `.../scratchpad/ws/rb/app` (20 MB) and `/site` (26 MB) |
| App | R446 prod values (`prodenv.sh`: backend.videomk.com, login.videomk.com, prod client id, no QA values), `site.sh app-build`; grep of `build/app` for amazoncognito.com, videomk-qa, api.videomk.com: 0. `cdk diff videomk-app-site -c appSite=1`: only the three bucket deployments. Deployed 87 s; CloudFront E2PEGI20IYCMSO invalidated (IC8T4WZMI119XUFMAK1T9TO740) |
| Public site | `site.sh build`, `cdk diff videomk-site -c site=1 -c sitePhase=full`: only the files bucket deployment. Deployed 73 s; E1WN1N8YXNFBUD invalidated (IF3IP5P85XZYD8MVRKWAHNQ7H9) |
| Checked live | 200: videomk.com/, terms/ refunds/ privacy/ in en, es, ko, ja, delete-account/ (en, es), app.videomk.com/signin, /wallet/plans/, /wallet/return/. The four Terms pages served are byte-equal to the build; each has "seller of record"; the old "web and on iPhone not available" sentence: 0 in each. Refunds and Privacy in all four languages carry the Stripe seller wording |

## Not deployed: the pay stack text
`common/pay_consent.py` `REFUND_POLICY` gained one sentence (Stripe seller, prices include tax, we review requests); box texts and VERSION unchanged. It reaches the plans page only after the pay stack is redeployed (QA first, no purchase needed). Commands (clean worktree at this commit with the untracked layers symlinked; one cdk at a time):
* QA: `AWS_PROFILE=qa AWS_REGION=eu-west-1 npx aws-cdk@latest diff videomk-qa-pay --no-change-set -c stage=qa -c pay=1 -c payApple=1 -c payReturnOrigin=http://localhost:4321 -c payAlertEmail=hello@videomk.com --no-version-reporting`, then the same with `deploy ... --require-approval never` (expect 6 pay functions, code only).
* Prod: same with `videomk-prod-pay -c stage=prod -c pay=1 -c payReturnOrigin=https://app.videomk.com -c payAlertEmail=hello@videomk.com` (add the `payApple`/Stripe context the live prod pay stack already has; read its diff first: code only expected).
Until then the prod plans page shows the previous refund-policy text (without the extra sentence); everything else is live.

## Rollback
`AWS_PROFILE=default aws s3 sync <scratchpad>/ws/rb/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete` and `.../ws/rb/site s3://videomk-site-bucket83908e77-xzfbaf0m1igh --delete`, then invalidate `/*` on E2PEGI20IYCMSO and E1WN1N8YXNFBUD. Otherwise revert this commit and redeploy.
