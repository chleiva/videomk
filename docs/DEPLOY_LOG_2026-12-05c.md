# Deploy log 5 Dec 2026 (c): production, R548 plan-change abuse guard (USD 0)

Commit a32188c3 (code of the previous prod deploy, R547 at 0cd5f69f, plus R548) deployed to PRODUCTION (account 552357225438, eu-west-1, profile `qa`) with the owner's approval, from the clean detached worktree /private/tmp/vmk-deploy-prod2 (layers symlink kept). One cdk at a time, none running before.

## Commands
* `scripts/deploy_prod.sh main2 diff` then `deploy` with API_CERT_ARN, AUTH_CERT_ARN and SMOKE_AUTH=1 as the live prod stack already had them. Diff: 40 Lambda functions, code (S3Key) only; 9 of them also gain env vars PLANS_PLAN_ABUSE_GUARD_DEFAULT=0 and PLANS_FIRST_CYCLE_WEEKLY_DEFAULT=0. No IAM, table, domain, workflow or replaced resource. Deployed in 105 s.
* `videomk-prod-pay` with `-c stage=prod -c pay=1 -c payReturnOrigin=https://app.videomk.com -c payAlertEmail=hello@videomk.com` (no payApple, Stripe off). Diff: 6 Lambda functions, code plus the same two env vars. Deployed in 39 s.
* `plans_admin.py config set plan_abuse_guard_on true --stage prod` (from the a32188c3 copy of the script; older copies do not know the knob).
* `plan_first_cycle_weekly` NOT set: stays at its prod default, off.

## Config (`plans_admin.py config show --stage prod`)
* After the deploy, before the knob: identical to the snapshot taken before.
* After the knob: the only change is `plan_abuse_guard_on` True (stored; default False). `plan_first_cycle_weekly` False (default). The two new knob rows only appear because the new code lists them.
* The prod Lambdas (main stack and the six pay functions) carry both env defaults 0.

## Checks (read-only)
* Unauthenticated POST to the Google pay webhook: 401.
* Unauthenticated GET of plans/capabilities on the prod API: 403 (as before; no authenticated call made).
* CloudWatch `/aws/lambda/videomk-prod-pay-*` (api, gapi, ghook, hook, reconcile, worker), filter ERROR, about 7 minutes after the pay deploy: 0 events.
* The write smoke (`prod_smoke.py --dry`, creates and deletes a throwaway user) was not run: this deploy was asked to be read-only.

## Rollback
1. `plans_admin.py config set plan_abuse_guard_on false --stage prod` (immediate, no deploy).
2. If the code must go: redeploy the previous commit 865a3279 (R547 code) with the same two commands.
