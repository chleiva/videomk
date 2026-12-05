# Deploy log 5 Dec 2026 (k): prod script writing effort HIGH, admin password sign-in OFF (USD 0)

Code: origin/main dec10cbc (R557 length fix 23d731bd + stages.json prod `scriptEffort: "high"`; R556 watermark commits included, prod knob off by default). Backend account 552357225438 eu-west-1 (profile `qa`). Worktree /private/tmp/vmk-deploy-prod2 moved by fast-forward to dec10cbc; layers symlink untouched; no other cdk was running. No live model call, no secret in this log.

## Change
* Owner decision 5 Dec: prod script model effort = high, as QA. `backend/stages.json` prod context `scriptEffort: "high"`; the `env:SCRIPT_EFFORT` line removed from `backend/env_parity.json` (QA and prod now equal), `docs/ENV_PARITY.md` regenerated, `test_script_effort_qa_cdk.py` and `test_env_parity_r456.py` updated: 19 passed (test-evidence ledger).
* Owner decision (later the same day): admin password sign-in on prod OFF, so main2 was deployed WITHOUT SMOKE_AUTH=1.

## Deploy
`deploy_prod.sh main2 deploy` with API/AUTH certificate variables, no SMOKE_AUTH, and the two cancel-on-delete flags `-c payTable=videomk-prod-pay-PayTable001178A0-1PK30VKXHR115 -c payStripeSecret=videomk/prod/pay/stripe` added to the main2 line in the worktree only (uncommitted). `cdk diff` first: 40 Lambda functions Code + Metadata; `SCRIPT_EFFORT` added on 17 functions (v2 plan/beat/timeline/render chunk (x2)/audio/finalize/edit prep/recover/re-enter/edit failed/editor get/editor apply/self test, library api/ingest/sweeper); mobile client ExplicitAuthFlows loses ALLOW_ADMIN_USER_PASSWORD_AUTH; no IAM, no other resource, no pay table or secret change. Deployed 152 s, finished 11:16 UTC.

## Checks (read only)
* get-function-configuration: SCRIPT_EFFORT=high on exactly those 17 functions; account_deleter still has PAY_TABLE and STRIPE_SECRET_NAME.
* describe-user-pool-client before/after: mobile client differs only by the removed ALLOW_ADMIN_USER_PASSWORD_AUTH (flows now ALLOW_REFRESH_TOKEN_AUTH) and LastModifiedDate; providers COGNITO, Google, SignInWithApple unchanged; the web client (hosted-UI/PKCE) has no change.
* app.videomk.com /signin/: 200.
* Prod config show before/after: identical except `watermark_made_with_on` False to True, set by another session during the window (not by this deploy, not a code default).
* `prod_preflight.py --mode post`: 37 pass, 1 warn, 3 FAIL: share ReportLimits table deletion protection off, one autoDeleteObjects custom resource, "customer user pool found" blank. None touches this change (no IAM/table/pool resource in the diff); not fixed here.
* Logs of plan/pay/engine (v2_*, Launcher, account_deleter) Lambdas: 0 ERROR/Traceback/FAILED in the minutes after deploy (second check in the final report).

## Notes
* `prod_smoke.py` sign-in needs the admin password flow: when a smoke run is wanted, deploy main2 once with SMOKE_AUTH=1 and again without it afterwards.
* Cost: script at high is about +USD 0.07 on a USD 1.21 video (about +6 %, about 0.023 USD per minute; COST_LEVERS section 8, R405 measurement). At R358 (1 credit about USD 0.15 cost) that is about 0.5 credit per video; margin at the median falls 6 to 7 points (whiteboard 61 to 55 %, cartoon 64 to 57 %, stock 80 to 74 %, montage 76 to 69 %). `price_floor` is still OFF on prod; section 8 proposes raising its table by about +0.03 per minute to restore the margin.

## Rollback
Remove `scriptEffort` from the prod context in stages.json and redeploy main2 the same way (keep the two flags; add SMOKE_AUTH=1 only if the password flow is wanted back).
