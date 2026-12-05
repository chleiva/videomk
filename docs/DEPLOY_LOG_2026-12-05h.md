# Deploy log 5 Dec 2026 (h): company address without "c/o SG Accounting," on web, web only (USD 0)

Code: origin/main 2b7f0ad9 (frontend/src/data/legal.ts COMPANY_ADDRESS). Web account 464863885161, us-east-1, profile `default`. Built from a clean detached worktree of that commit (/private/tmp/vmk-addr). purchases_web_on and all config unchanged. No backend deployed. No secrets in this log.

| Step | Result |
|---|---|
| Rollback copy first | whole buckets synced to scratchpad `.../scratchpad/ad/rb/app` (21 MB) and `/site` (26 MB) |
| App | R446 prod values (prodenv.sh), `site.sh app-build`; grep of `build/app` and `build/site` for amazoncognito.com, videomk-qa, api.videomk.com: 0; prod client id present, only prod hosts. `cdk diff videomk-app-site -c appSite=1`: only the three bucket deployments. Deployed 86 s; E2PEGI20IYCMSO invalidated (I5UELP7YKQR9S0CBD27GU0LMWX) |
| Public site | `site.sh build`; `cdk diff videomk-site -c site=1 -c sitePhase=full`: only the files bucket deployment. Deployed 66 s; E1WN1N8YXNFBUD invalidated (IBFH6D7JHEOPJNL22F6HX5CD3J) |
| Checked live | videomk.com: /terms/ /privacy/ /refunds/ /support/ /delete-account/ in en, es, ko, ja: all 200, "Wimborne" present, "c/o SG Accounting" 0. Home pages (all 4 languages) 200, carry no address (by design). app.videomk.com: /delete-account/ in 4 languages 200 with Wimborne, no c/o; /terms/ /privacy/ /refunds/ /support/ and the language home pages are 301 to videomk.com (existing behaviour), where they pass. |
| Other sources | the string "SG Accounting" remains only in internal docs (docs/LEGAL_SIGNOFF_2026-11-30.md, docs/gdpr/01_RECORD_OF_PROCESSING.md, a test-evidence copy); none in the web build output (sitemap, JSON-LD, meta tags clean) |

Note: the pgrep check showed only another session's waiting shell, no cdk process; one cdk ran at a time.

## Rollback
`AWS_PROFILE=default aws s3 sync <scratchpad>/ad/rb/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete` and `.../ad/rb/site s3://videomk-site-bucket83908e77-xzfbaf0m1igh --delete`, then invalidate `/*` on E2PEGI20IYCMSO and E1WN1N8YXNFBUD. Otherwise revert and redeploy.
