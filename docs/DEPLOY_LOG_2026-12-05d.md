# Deploy log 5 Dec 2026 (d): R551 never zero credits for a paying store plan (USD 0)

Code: fdf0dc07 (main stack, both stages) and 816370d7 (pay stacks, both stages; the only difference is `pay_reconcile.py`, which only the pay stack uses). Account 552357225438, eu-west-1, profile `qa`. Clean detached worktrees /private/tmp/vmk-deploy-qa2 and /private/tmp/vmk-deploy-prod2 (layers kept, untouched), one cdk at a time, none running before each. No secrets in this log.

## QA
* Main stack (`qa2.sh diff` then `deploy`, 106 s): 39 Lambda functions, code (S3Key) only; 8 also gain env var PLANS_NEVER_ZERO_DEFAULT=1. No other resource.
* Pay stack `videomk-qa-pay` (`pay2.sh`): diff = new rule ExpirySweep (rate 30 minutes, event `{"mode":"expiry_sweep"}` on the reconcile function), its Lambda permission, alarm ExpiryCheckUnreachableAlarm, plus 8 functions code and env var. Deployed 112 s; redeployed at 816370d7 (code only), 41 s.
* Checks: `plans_admin.py config show --stage qa`: `never_zero_on` True (default True), `expiry_recheck_minutes` 60. Invoke of the sweep (read-only): `{"candidates":0,...}`, no Google call (no live overdue QA subscription).

## Production
* Main stack: `scripts/deploy_prod.sh main2 diff` then `deploy` with API_CERT_ARN and AUTH_CERT_ARN of the live certificates (backend.videomk.com eu-west-1, login.videomk.com us-east-1) and SMOKE_AUTH=1 as before. Diff: 40 Lambda functions, code only; 9 gain env var PLANS_NEVER_ZERO_DEFAULT=1. Nothing else (no IAM, table, domain, workflow). Deployed 114 s.
* Pay stack `videomk-prod-pay` (no payApple, Stripe off): diff = the same 3 new resources (ExpirySweep rule, permission, ExpiryCheckUnreachableAlarm) plus 6 functions code and env var. Deployed 101 s; redeployed at 816370d7 (6 functions, code only), 39 s.
* `plans_admin.py config show --stage prod` before and after: identical apart from the new knob rows (`never_zero_on` True by default, `expiry_recheck_minutes` 60); `plan_abuse_guard_on` stays True as stored. The knob needs no flip: the stage default is ON (`PLANS_NEVER_ZERO_DEFAULT=1`; prod Lambdas checked: pay worker and wallet_api carry it).
* Read-only checks after the final deploy: sweep invoke -> `{"candidates":0,"checked":0,"renewed":0,"ended":0,"unreachable":0,"limited":0,"skipped":0}`; daily reconcile invoke -> `{"checked":7,"mismatches":0,"errors":0}` (7 Play subscription rows re-read from Google with get calls, nothing changed); ERROR filter on the six pay log groups, last 15 minutes: 0 except the one failed sweep invoke described below.

## Finding during the deploy
The first sweep invoke on production (before the 816370d7 fix) failed: the reconcile handler read the Stripe secret first and production has none (web payments off). CloudWatch shows the same error for the nightly 03:10 run: the daily reconcile had never worked on production. Fixed (Stripe key read only when a web row is read) and redeployed; the reconcile now runs and found 0 mismatches. Side effect: `videomk-prod-pay-ReconcileErrorsAlarm` is in ALARM state (from the failed nightly run and my one failed invoke); it clears by itself within a day. If an email arrived for it, this is why.

## Rollback
1. `plans_admin.py config set never_zero_on false --stage prod` (immediate, no deploy): back to the clock deciding.
2. The sweep can be paused with `aws events disable-rule` on `videomk-prod-pay-ExpirySweep...` (it only reads the store and applies its answer).
3. Code: redeploy c7f4c70e (R548 code) with the same commands.
