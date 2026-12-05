# Deploy log 5 Dec 2026 (g): pay stack text (R553) and cancel on delete (R554), QA and production (USD 0)

Code: f1eed40d (on top of c9fd5161), docs/CANCEL_ON_DELETE_R554.md. Account 552357225438, eu-west-1, profile `qa`. Clean detached worktrees /private/tmp/vmk-deploy-qa2 and /private/tmp/vmk-deploy-prod2 moved to the commit (layers symlink kept), one cdk at a time, none running before each. No secrets in this log. No real Stripe or Google call was made.

## Tests (ledger)
cancel-on-delete-r554: 293 passed (new file 8 tests, deletion, deletion CDK, GDPR, pay Stripe/handlers/engine/CDK). android-delete-play-note-r554: LocalizationTest + AccountDeletionTest, gradle --offline, passed.

## QA
* Pay stack `videomk-qa-pay` (payApple=1): diff = 8 functions, code only (carries the REFUND_POLICY sentence of R553 and the deleted-account guard). Deployed 40 s.
* Main stack `videomk-qa` (qa2.sh, no payTable): diff = Lambda code only; deployed 107 s. The deletion step `subscriptions` is in the code but SKIPPED on QA (no PAY_TABLE on the worker), exactly like the existing `payments` step.
* NOT deployed on QA: the wiring `-c payTable=<QA pay table> -c payStripeSecret=videomk/qa/pay/stripe`. Its diff (scratchpad qa2-diff-r554.txt) = the same Lambda code plus ONE IAM change on the account deleter role: Scan/GetItem/DeleteItem/BatchWriteItem on the pay table, PutItem on the pay table limited to leading keys `TAX#*` and `DEL#*`, GetSecretValue on `videomk/qa/pay/stripe-*`; env PAY_TABLE, STRIPE_SECRET_NAME, PLANS_CANCEL_ON_DELETE_DEFAULT=1. The brief said code/env only, so it was not applied (an attempt was refused by the permission system and not retried).

## Production
* Pay stack `videomk-prod-pay` (no payApple): diff = 6 functions, Code and Metadata only. Deployed 34 s. Logs of the six functions: 0 ERROR in 15 minutes.
* Main stack (`deploy_prod.sh main2`, certificates and SMOKE_AUTH=1 as before): diff = 40 functions, Code and Metadata only, no IAM. Deployed 137 s.
* `plans_admin.py config show --stage prod` before and after: identical.
* Same state as QA: the worker has no PAY_TABLE, so `subscriptions` and `payments` are skipped on prod today. No purchase exists on prod (`purchases_web_on` off), so nothing is left uncancelled.

## BEFORE purchases_web_on is flipped (lead)
Deploy the main stack (QA first, then prod `main2`) with `-c payTable=<PayTableName of videomk-<stage>-pay> -c payStripeSecret=videomk/<stage>/pay/stripe` (prod table videomk-prod-pay-PayTable001178A0-1PK30VKXHR115). Expect: Lambda code unchanged plus the IAM statements above on the deleter role and the three env vars. `deploy_prod.sh` has no way to pass extra context: add the two flags to the `main2` line. Then the step is live and fail-safe (a person with Stripe data whose cancel cannot run waits, retries and alarms; it never skips).

## Rollback
Redeploy c9fd5161 (or 97730d26) with the same commands (code only). The deleted-account marker rows (`DEL#...`) expire by TTL and are ignored by older code.
