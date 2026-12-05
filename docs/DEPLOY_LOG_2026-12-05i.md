# Deploy log 5 Dec 2026 (i): cancel on delete (R554) switched on, QA and production (USD 0)

Owner approved the permission change (deleter role gets the pay table and the Stripe secret). Code deployed: f1eed40d (the code already live; later commits such as R555 were NOT deployed here, so the change is exactly the wiring). Account 552357225438, eu-west-1, profile `qa`. Clean worktrees /private/tmp/vmk-deploy-qa2 and /private/tmp/vmk-deploy-prod2 at f1eed40d (layers symlink kept), no cdk running before each step (a web deploy by another agent was waited for). No secrets in this log. No real Stripe call, no real payment or cancellation.

## Diff (QA and prod, identical shape)
`cdk diff` showed 2 resources only: `AccountDeleterFn` ServiceRole DefaultPolicy and `AccountDeleterFn`.
* IAM on the deleter role: Scan, GetItem, DeleteItem, BatchWriteItem on the pay table (that table only); PutItem on the pay table with condition LeadingKeys `TAX#*` and `DEL#*`; GetSecretValue on `videomk/<stage>/pay/stripe-*` (the CDK partial ARN of the one secret; the suffix is the random part).
* Env on the deleter: PAY_TABLE, STRIPE_SECRET_NAME, PLANS_CANCEL_ON_DELETE_DEFAULT=1. No Lambda code change, no other role, table, domain or replaced resource.
* Flags: `-c payTable=<pay table> -c payStripeSecret=videomk/<stage>/pay/stripe`. QA table videomk-qa-pay-PayTable001178A0-1QQ6MWEY2ARP8 (script qa2 with the two flags). Prod table videomk-prod-pay-PayTable001178A0-1PK30VKXHR115 (the two flags added to the `main2` line of deploy_prod.sh in the worktree only, not committed; SMOKE_AUTH=1, API/AUTH certificates as before).

## QA
Deployed 97 s. Verified with get-role-policy: the statements above and nothing else about the pay table or secrets; env vars present. Tests (ledger label cancel-on-delete-r554-wired): 89 passed (cancel-on-delete, account deletion, deletion CDK, deletion wiring). End-to-end: throwaway QA user (prod_smoke.py --stage qa --dry, random example.org address, no subscriptions, USD 0) deleted through the real endpoint: the job's `subscriptions` step ran (cancelled 0, store_managed 0), `payments` ran (rows 0, kept 0), fails 0, no deleter errors. (The same script's price-model FAILs are QA config differences from prod expectations, unrelated; the Cognito sign-in of a deleted user goes within about 2 hours by design, so its last check timed out at 10 minutes.)

## Production
Deployed 108 s. Deleter env and policy verified as on QA. `plans_admin.py config show --stage prod` identical before and after. Prod pay Lambdas (api, gapi, ghook, hook, reconcile, worker): 0 ERROR/Traceback/FAILED in the logs, checked right after the deploy and again 10 minutes later (0 at 10:39 UTC, deployed 10:28 UTC; deleter log also 0). `purchases_web_on` not touched (off).

## Rollback
Redeploy without the two `-c` flags (the IAM statements and env vars go away; the step is then skipped like before).
