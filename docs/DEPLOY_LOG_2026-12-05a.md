# Deploy log 5 Dec 2026 (a): web app and public site, Terms and Refunds text (USD 0)

Why: publish the Terms without the "four weekly parts" wording, and without "paid plans are not on sale" (Google Play purchases are on for prod). Owner decision: no lawyer review, publish.

## Text change (commit 4811e39f, on top of b7c0f02f)
Terms (sections 1 summary, 7 plans, 8 buying) and Refunds intro, en/es/ko/ja: "Paid plans are sold through Google Play on Android; purchases on the web and on iPhone are not available yet." Section 8 also says: a Google Play subscription renews automatically until you cancel, cancel at any time in your Google Play subscriptions, refunds follow Google Play's policy. No credit-to-minutes wording. Subscription texts already carried the Google Play terms. Privacy already lists purchase confirmations from the store (Apple and Google) in all four languages, no change needed. Tests: `vitest run src/data/legal src/i18n` 112 passed (ledger label web-legal-plans-r546).

## Deploy (profile `default`, account 464863885161, us-east-1)
| Step | Result |
|---|---|
| Rollback copy first | whole buckets synced to scratchpad `.../scratchpad/r546/rb/app` (20 MB) and `/site` (26 MB) |
| App | `prodenv.sh` (R446 values), `site.sh app-build`; grep of `build/app` for amazoncognito.com, videomk-qa, QA client id, QA hosts, api.videomk.com: 0. `cdk diff videomk-app-site -c appSite=1`: only the three bucket deployments. Deployed; CloudFront E2PEGI20IYCMSO invalidation IBGYGV26IYRCB4XQRHMA5SCJUM |
| Public site | `site.sh build`, `cdk diff videomk-site -c site=1 -c sitePhase=full`: only the files bucket deployment. Deployed; E1WN1N8YXNFBUD invalidation ICSSK6I9EP9JUYM5ZX5OILKJ4Y |
| Checked live | 200: videomk.com/, /es/, /ko/, /ja/, /terms/, /es/terms/, /ko/terms/, /ja/terms/, /refunds/, app.videomk.com/signin. The four Terms pages served equal the build; "four weekly" 0 in each; the English Terms carry the new sentence |

## Rollback
`AWS_PROFILE=default aws s3 sync <scratchpad>/r546/rb/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete` and `.../rb/site s3://videomk-site-bucket83908e77-xzfbaf0m1igh --delete`, then invalidate `/*` on E2PEGI20IYCMSO and E1WN1N8YXNFBUD. The scratchpad is temporary; otherwise revert 4811e39f and redeploy.
