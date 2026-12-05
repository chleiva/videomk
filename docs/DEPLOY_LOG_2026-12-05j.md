# Deploy log 5 Dec 2026 (j): R555 web currency on production, purchases stay OFF (USD 0)

Code: f7b608d9 (R554 cancel-on-delete + R555 currency); the later R556 watermark commit 4af6ea3b was NOT deployed. Backend account 552357225438 eu-west-1 (profile `qa`), web account 464863885161 us-east-1 (profile `default`). Worktrees /private/tmp/vmk-deploy-prod2 (backend) and /private/tmp/vmk-addr (web), both moved to f7b608d9, layers symlinks untouched, one cdk at a time. No Stripe call, no payment, no secret in this log.

## Backend
* Main stack `videomk-prod` via `deploy_prod.sh main2` (API/AUTH certificates, SMOKE_AUTH=1 as before) WITH the cancel-on-delete flags `-c payTable=videomk-prod-pay-PayTable001178A0-1PK30VKXHR115 -c payStripeSecret=videomk/prod/pay/stripe` added to the main2 line in the worktree only (uncommitted, reverted after the deploy; without them the IAM and env of log (i) would be removed). Diff: 40 Lambda functions, Code and Metadata only; no IAM, no env change, no other resource. Deployed 110 s.
* Pay stack `videomk-prod-pay` (no payApple): diff 6 functions, Code and Metadata only. Deployed 39 s.

## Web
* Rollback copy first: both buckets synced to scratchpad `j/rb/app` (21 MB) and `j/rb/site` (26 MB).
* App: R446 prod values, `site.sh app-build`; grep of build/app for amazoncognito.com, videomk-qa, api.videomk.com: 0; prod client id present. `cdk diff videomk-app-site -c appSite=1`: the three bucket deployments only. Deployed 86 s; E2PEGI20IYCMSO invalidated (ID51TABJLFZK2Z5OB5ARWYIKNY).
* Public site: `site.sh build` then `cdk diff videomk-site -c site=1 -c sitePhase=full`: no differences (the build is identical to what is live, R555 touches only app screens). Nothing deployed, no invalidation.

## Knob
`plans_admin.py config set price_options '{"pro":{"monthly":{"gbp":1849,"eur":2199},"yearly":{"gbp":18499,"eur":21999}},"max":{"monthly":{"gbp":9199,"eur":10999}}}' --stage prod` (SSM version 69, 10:48 UTC). Max yearly stays USD only. `purchases_web_on` NOT touched (False). The live Stripe prices already carry these currency options (read back by the lead).

Config before and after: only `price_options` is mine ({} to the value above). The prod config also shows 8 other knobs switched to True between my two reads (SSM versions 61 to 68, 10:43:58 to 10:44:43 UTC: enumeration_check_on, number_localise_on, narration_cjk_on, voice_longform_on, upload_optimise_on, animation_sets_on, guardrails_shadow_on, guardrails_output_shadow_on). Those were set by another session during this run, not by this deploy (each one a separate single-key write).

## Checks (read only)
* Catalogue with the prod knob (offline, plans.catalog): pro monthly usd 2000 gbp 1849 eur 2199, yearly usd 20000 gbp 18499 eur 21999; max monthly usd 10000 gbp 9199 eur 10999, yearly usd 100000 only. (The plan API needs a signed-in user; no account was created.)
* Pay `.../purchases/web/options` without a token: 401. app.videomk.com /wallet/plans/ and /signin/: 200.
* Deleter `videomk-prod-account_deleter`: env still has PAY_TABLE, STRIPE_SECRET_NAME, PLANS_CANCEL_ON_DELETE_DEFAULT=1; role policy still carries the pay table and secret statements.
* Logs of the six pay Lambdas, the deleter and plans_api: 0 ERROR/Traceback/FAILED , checked at 10:49 and again at 10:57 UTC (pay deployed 10:45): 0 each time.

## Rollback
Knob: `plans_admin.py config set price_options '{}' --stage prod` (USD only within a minute). Backend: redeploy 2330e1cc/f1eed40d the same way (keep the two flags on main2). Web: `AWS_PROFILE=default aws s3 sync <scratchpad>/j/rb/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete`, then invalidate `/*` on E2PEGI20IYCMSO.
