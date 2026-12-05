# Deploy log 5 Dec 2026 (e): R552 credits come back after a lapse, one live balance on the web (USD 0)

Code: 065e7e87 (see docs/RESTORE_AFTER_LAPSE_R552.md). Backend: account 552357225438, eu-west-1, profile `qa`; web: account 464863885161, us-east-1, profile `default`. Clean detached worktrees /private/tmp/vmk-deploy-qa2 and /private/tmp/vmk-deploy-prod2 moved to the commit (layers untouched), one cdk at a time, none running before each. No secrets in this log.

## Tests (recorded in test-evidence/)
Backend: 823 passed (never zero R551, abuse R548, pay engine/Google/Apple/Stripe, wallet, plans, ledger, and the two new files). Web: vitest on the new `walletSync.test.ts` plus credits/create-locked/credit-confirm tests, 46 passed (the full web suite has tests that need jsdom, which is not installed here; they fail the same without this change).

## QA
* Main stack: diff = 39 Lambda functions, code only. Deployed 136 s.
* Pay stack `videomk-qa-pay`: diff = 8 functions, code only. Deployed 45 s.

## Production
* Main (`scripts/deploy_prod.sh main2 diff` then `deploy`, certificates and SMOKE_AUTH=1 as in log (d)): 40 Lambda functions, Code and Metadata only; no IAM or other resource. Deployed 137 s.
* Pay stack `videomk-prod-pay` (no payApple, Stripe off; run from the deploy-prod2 worktree, not the older /tmp/vmk-deploy-prod that /tmp/vmk-pay-prod.sh points to): diff = 6 functions, code only. Deployed 34 s.
* `plans_admin.py config show --stage prod` before and after: identical (no new knob; the restore follows `never_zero_on`).
* Web app (app.videomk.com): rollback copy of the whole bucket in the scratchpad (`r552/rb/app`, 20 MB), `site.sh app-build` with the R446 prod values (grep for amazoncognito.com, videomk-qa, api.videomk.com in build/app: 0), `cdk diff videomk-app-site -c appSite=1`: only the three bucket deployments; deployed 87 s; CloudFront E2PEGI20IYCMSO invalidated (IAJVQJAUJBVM11RMAIMCLO87K7); app.videomk.com/signin 200. The public site (videomk.com) was not changed.

## The owner's account (82c5e444), read-only
* Prod rows at 09:24 UTC: plan record max, state `expired` (log: `expired` again at 09:02:06, the next token end, still with the R551 code: confirms R551 alone does not stop this lapse), no linked token reported yet.
* Repair, DRY (`restore_lapsed_credits.py ... --stage prod --assume-active`): the bucket of the current anchor (`max-1796459223-0000-w0`, granted 2000, revoked 2000 at 08:42:09) would come back in full: 2000. Older buckets (other anchors: Pro, and two earlier Max anchors, one of them partly spent: 1526 left of 2000 when revoked) are not touched. Plain dry run (without `--assume-active`) refuses while the plan is expired, as designed.
* NOT applied. With the fix deployed, the same bucket will NOT come back by itself either (it was revoked before the fix, so it carries no reason); the repair script is the way, once the plan is active again. When the next linked token arrives, the new code will revoke (lapse) and restore by itself for later swaps.

## Rollback
1. Backend: redeploy 816370d7 with the same commands (code only; buckets revoked with `revoked_why` are still valid for the old code).
2. Web: `AWS_PROFILE=default aws s3 sync <scratchpad>/r552/rb/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete`, then invalidate `/*` on E2PEGI20IYCMSO.
