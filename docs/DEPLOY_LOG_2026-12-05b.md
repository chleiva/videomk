# Deploy log 5 Dec 2026 (b): QA, R548 plan-change abuse guard (USD 0)

Commit a32188c3, deployed to QA only (account 552357225438, eu-west-1, profile `qa`), from a clean detached worktree at that commit. Prod not touched.

| Stack | Flags | Diff before | Result |
|---|---|---|---|
| videomk-qa | same as `backend/env_parity.json` qa_deploy_context | 39 Lambda functions: code S3Key only; 8 also gain env vars PLANS_PLAN_ABUSE_GUARD_DEFAULT and PLANS_FIRST_CYCLE_WEEKLY_DEFAULT. No other resource types | deployed, 135 s |
| videomk-qa-pay | `-c stage=qa -c pay=1 -c payApple=1 -c payReturnOrigin=http://localhost:4321 -c payAlertEmail=hello@videomk.com` | 8 Lambda functions, code only | deployed, 44 s |

No stored knob changed.

## Checks
* `plans_admin.py config show --stage qa`: `plan_abuse_guard_on` True (default True); `plan_first_cycle_weekly` True (default True). Note: the QA stage default for weekly first cycle is ON (as the commit says for QA), not off; prod default stays off.
* Unauthenticated POST to the pay Google webhook: 401. Apple webhook with an empty or junk body: 500 `{"code":"unavailable"}` (not accepted; not investigated here, looks like Apple verification is not available on QA; compare with the earlier QA behaviour before relying on it).
* `tests/test_plan_change_abuse_r548.py`: 57 passed (ledger label r548-qa-deploy-check).
