# Production stage in the QA account: plan, code and runbook (R265, 30 Nov 2026)

**Owner (30 Nov 2026):** "Let's get everything ready to deploy live. I want to go to production... start charging in production. If the production AWS account is not ready, we can swap: we can use QA as production."
**Lead's decision:** production becomes a NEW `prod` stage inside the QA account and region (552357225438, eu-west-1), next to `qa`. Separate stacks, tables, buckets, Cognito pool and SSM config; the videomk.com names stay, with DNS records written in the old account's zone.
**Status: PLAN DONE, code synth-tested and unit-tested, NOTHING DEPLOYED, nothing created or changed in either AWS account. Spend USD 0.**

Everything below was read from the code at `978617cf` (merged tip) and from both accounts with read-only calls (profile `qa`, profile `default`), 30 Nov 2026. Branch `prod-stage`.

## 0. Read this first

### 0.1 What changed in the repo (all behind the new stage; qa is byte-identical)

| Change | Where |
|---|---|
| Stage-scoped physical names (`videomk-<stage>-<name>`) for the 40 Lambda functions, 2 state machines, REST API name, deck converter, Transcribe job names and 4 CloudWatch namespaces; qa keeps its names (`"legacyNames": true`) | `backend/stage_names.py`, `backend_stack.py`, `engine_v2.py`, `deck.py`, `lv_stack.py`, `lv_digest_stack.py`, `vidup_stack.py`, `admin_stack.py`, `plans_feature.py`, `account_deletion.py`, `clips_obs.py`, runtime: `common/free_grants.py`, `engine/ondemand.py`, `engine/costs.py`, `lv_handlers.py` |
| `prod` in `stages.json` now points at the QA account; the launch flags are in `stages.json` under `"context"` (one command, same stack every time; `-c` still wins) | `backend/stages.json`, `backend/app.py` |
| The API custom domain and the Cognito sign-in domain need DNS in ANOTHER account: the stack takes the issued certificate (`-c apiCertArn`, `-c authCertArn`) and prints the target to put in the zone; it creates no record | `backend_stack.py` (outputs `ApiDomainTarget`, `AuthDomainTarget`) |
| Production hardening: user pool deletion protection, DynamoDB deletion protection on every retained table (aspect), usage table retained, sign-up e-mail through SES from `no-reply@videomk.com`, no localhost in CORS, no admin-password flow on the mobile client, one account-wide API Gateway role owned by qa | `backend_stack.py`, `prod_guards.py`, `stages.json` |
| New stack `videomk-prod-guard`: alerts topic (address from SSM, not the repo), monthly budget by tag, regional WAF on the API, CloudTrail, five alarms the main stack lacks (API 5xx, failed generate runs, Lambda concurrency at 80 % of the account limit, throttles, LEDGER_TX_FAILED) | `backend/guard_stack.py` |
| Read-only preflight (green/red table), cut-over smoke test, stack-by-stack deploy script | `backend/scripts/prod_preflight.py`, `prod_smoke.py`, `deploy_prod.sh` |
| iOS: `testflight.sh --prod` archives the Release configuration against production; web build refuses the retired pool's client id; web CSP allows the eu-west-1 HTTP APIs | `mobile/ios/scripts/testflight.sh`, `backend/scripts/site.sh`, `backend/app_site_stack.py` |
| Tests: 33 new (stage names, collisions, protection, limits, DNS, guard stack, preflight against moto) | `backend/tests/test_stage_names_r265.py`, `test_prod_preflight_r265.py`, `fixtures/qa_physical_names_r265.json` |

### 0.2 Decisions I need from the lead (each has my recommendation)

| # | Decision | Recommendation | Why |
|---|---|---|---|
| D1 | `PURCHASES_LIVE` and the store products | R266 owns it. Hooks listed in section 3.6 | |
| D2 | Free credits need a device proof (`require_device_proof`, prod default ON). **No released client sends one** (no App Attest or Play Integrity code in either app) | Set the knob to `false` at launch, keep every other abuse limit, ship the attest clients, then switch it on | With it on, nobody in production gets a welcome or weekly credit, on any platform |
| D3 | `-c appleRevoke=1` (Sign in with Apple token revocation, an App Store rule for apps that offer Apple sign-in) | **Needs a split of the main stack first**: it adds 14 resources and the main stack lands on exactly 500. Prod main is 486 now | Decide which feature moves to its own stack (candidate: R266 payments goes to `videomk-prod-pay`; Apple revoke needs a nested stack or the account-deletion API moved) |
| D4 | The QA-first looks (cartoon scenes, whiteboard, presenters, nine languages, polyglot) | **Off in prod** until reviewed: tests pin them to qa on purpose (`test_looks`, `test_languages`). To switch on: add the keys to `stages.json` prod | They were gated by the owner |
| D5 | `firstVideoPolicy` (30 s sketch first video, 45 s Free cap) | On in prod (it is in `stages.json`); it is the experience the owner decided on 29 Nov | |
| D6 | Monthly budget amount | USD 400 as a first guess (`-c budgetUsd`). The only existing budget is `videomk-qa-monthly` USD 60, now too low for two stages | I have no spend history for paying traffic |
| D7 | Lambda concurrency | **Ask AWS for 1000 now** (Service Quotas, free). The account has 400, qa reserves 105, prod reserves 90, and every video's render fans out to 32 | Without it about six videos in parallel across both stages |
| D8 | Where app.videomk.com lives | **Leave the static site in the old account** (only a rebuild with the new addresses), move later | Zero risk now; the stack hard-codes the old zone and certificate |

### 0.3 The 15-line runbook (details in section 7)

1. `scripts/prod_preflight.py --mode pre --old-profile default` (what is red today: certificates, alert address, SES; everything else is green).
2. Owner: Apple and Google consoles (add the new return URI), SES production access, budget address (section 9).
3. Lead: ask for Lambda concurrency 1000; create `/videomk/prod/alert_email`, the plans config and the other parameters (section 3.4).
4. Lead: request three ACM certificates (`backend.videomk.com` eu-west-1; `login.videomk.com` and `share.videomk.com` us-east-1), add the validation CNAMEs in the old zone, wait for ISSUED; create the SES identity and its three DKIM CNAMEs.
5. `API_CERT_ARN=... SMOKE_AUTH=1 scripts/deploy_prod.sh main deploy` (default Cognito domain, smoke flag on). Checkpoint: stack CREATE_COMPLETE, 486 resources.
6. `deploy_prod.sh vidup deploy`, then `share deploy`, then `main2 deploy` (adds the vidup and share addresses, switches the smoke flag off).
7. `lv`, `lvd`, `tracer`, `clips`, `admin` (+ `admin2` with the console host), `guard`: one `deploy` each, `diff` first.
8. Set the plans knobs (section 3.3) with `plans_admin.py config set` (prod asks you to type `prod`).
9. Smoke: `prod_smoke.py --stage prod --dry` (USD 0), then once for real (USD 0.30 to 0.50). Preflight `--mode post` must be all green.
10. DNS switch, in this order (section 4.4): delete the old pool's `login.videomk.com` domain, redeploy with `main2` and `AUTH_CERT_ARN`, upsert the `login` alias; replace the `backend` record (A to the old API becomes a CNAME to the new one).
11. Rebuild and redeploy the web app with the prod addresses (old account, `site.sh app`); build iOS with `testflight.sh --prod`, Android with the `-PvmkProd*` properties.
12. Open the budget and alarm e-mails; confirm the SNS subscriptions (two e-mails).
13. Watch 48 hours (section 7.4): free-budget counters, 5xx, `LedgerTxFailed`, concurrency, cost per video.
14. Rollback: redeploy the previous commit of the stack, switch the kill switches in the console, re-point DNS back (section 7.5).
15. Old account: decommission plan in section 7.6 (not now).

---

## 1. Inventory (read-only)

### 1.1 Stacks and the flags QA uses today

Source: `/tmp/deploy_stack.sh`, `deploy_lv_qa.sh`, `deploy_lvd_qa.sh`, `deploy_vidup_sha.sh`, `deploy_qa_commit.sh`, `backend/app.py`, `stages.json`.

| Stack (qa today) | Command flags (QA) | prod: how it is deployed now | Resources qa / prod |
|---|---|---|---|
| `videomk-qa` | `-c stage=qa -c engine=v2 -c readyAspects=16:9,9:16,1:1,4:5 -c betaAspects=9:16,1:1,4:5 -c intakeEnabled=1 -c readyResolutions=720p,1080p,2160p -c deckToVideo=1 -c imageCatalog=1 -c socialGoogle=1 -c socialApple=1 -c clipsOnDemand=1 -c httpUserAgent=... -c planner=v3 -c videoUpload=1 -c vidupApiUrl=<vidup output> -c shareBucket=<share output> -c shareDistributionId=<share output> -c videoDigest=1 -c lvDeletion=1` (videoRecovery and firstVideoPolicy default ON for qa in code) | the same flags are in `stages.json` `prod.context` (plus `deviceProof=1`, `feedbackSesRegion=eu-west-1`); only the three values that exist after other stacks come from the script | 479 / **486** |
| `videomk-<stage>-vidup` | `-c vidupStack=1 -c stage=qa` (reads the launcher's settings) | `deploy_prod.sh vidup`; concurrency 10 (qa 20) | 32 / 29 |
| `videomk-<stage>-share` | `-c share=1 -c sharePoolId -c shareClientIds -c shareVideosTable` | `deploy_prod.sh share` reads them from the main stack | 23 / 20 |
| `videomk-<stage>-lv` | `-c longVideo=1` | `deploy_prod.sh lv` | 95 / 92 |
| `videomk-<stage>-lvd` | `-c lvDigest=1 -c lvdCallers=["VideoGenerationSFLauncher","v2_plan"]` | callers are in `stages.json`; the stage scopes the names | 72 / 69 |
| `videomk-<stage>-wb-tracer` | `-c objectTracer=1` (needed by `clipsOnDemand`) | `deploy_prod.sh tracer` | 5 / 5 |
| `videomk-<stage>-clips-obs` | `-c clipsAlarms=1` (not deployed on qa today) | `deploy_prod.sh clips` | 2 / 2 |
| `videomk-admin-<stage>` | `-c admin=1` (two deploys: passkey bound to the console host) | `admin` then `admin2`; alert address from SSM (`-c adminAlertEmail=ssm:/videomk/prod/alert_email`) | 56 / 56 |
| `videomk-prod-guard` | new | `deploy_prod.sh guard` | - / 18 |
| web app, public site, mail forwarder | old account, us-east-1 (`site.sh`, `app.py -c appSite=1 / site=1 / mail=1`) | unchanged (D8) | |

Main stack headroom on prod with the launch flags: **486 of 500**. `appleRevoke=1` makes it 500 (D3); the payments agent (R266) needs room too, so payments should be a sibling stack, like vidup.

### 1.2 Names that collide when two stages share one account and region

Found by synthesizing the qa main stack and listing every literal physical name (`tests/fixtures/qa_physical_names_r265.json` is the frozen list), then reading the runtime code for names built at run time.

| Kind | Fixed name (qa today) | Count | Collision | Fix |
|---|---|---|---|---|
| Lambda functions, main stack | `VideoGenerationSFLauncher`, `v2_plan`, `v2_beat`, `v2_timeline`, `v2_render_chunk`, `v2_render_chunk_hd`, `v2_audio`, `v2_finalize`, `v2_recover`, `v2_reenter`, `v2_edit_prep`, `v2_edit_failed`, `v2_editor_get`, `v2_editor_apply`, `engine_selftest`, `execution_guard`, `mark_failed_handler`, `mark_rejected_handler`, `list_videos`, `get_video`, `wallet_api`, `uploads_api`, `plans_api`, `plans_daily`, `dictation_api`, `gallery_api`, `capabilities_api`, `video_brief`, `watermark_api`, `library_api`, `library_ingest`, `library_sweeper`, `feedback_api`, `feedback_digest`, `account_api`, `account_deleter`, `auth_presignup`, `unconfirmed_cleanup`, `decks_api`, `deck_prep` | 40 | A second deploy would fail with "function already exists" or, worse, take over qa's | `videomk-prod-<name>` |
| Log groups | `/aws/lambda/<each of the above>` (made by the log-retention resource) | 40 | Shared log group, mixed logs, one retention | follows the function name |
| Step Functions | `generate_video_workflow_v2`, `edit_video_workflow_v2` | 2 | same | `videomk-prod-<name>` |
| API Gateway REST API name | `videomk-api` | 1 | Allowed to repeat, but every script and dashboard that says "videomk-api" would be ambiguous | `videomk-prod-api` (WAF and alarms use the name) |
| API Gateway account setting | `AWS::ApiGateway::Account` (CloudWatch role), one per account and region | 1 | The second stack overwrites it, and deleting either stack later leaves it pointing at a deleted role | only qa creates it (no stage logs, nothing reads the role) |
| CloudWatch namespaces without a stage dimension | `videomk/Plans` (free spend alarms), `videomk/Clips`, `videomk/Cost` (the console's cost alarms, hard stop), `videomk/AccountDeletion` | 4 | **qa's numbers would raise prod's alarms and the console's hard-stop alert** | `videomk/prod/Plans` etc., functions get `METRIC_STAGE` |
| Transcribe job names | `lv-<hash of the video's content>` | 1 rule | Same video in qa and prod = same job name in one account and region: a job of the other stage is "resumed" and writes to its bucket | `lv-prod-<hash>` (qa unchanged) |
| Already stage-scoped (no change) | buckets `videomk-<stage>-<account>`, `-catalog-`, `-media-`, `-vec-`, `-vidup-`, `-lv-`, `-lvd-`; catalog tables; Cognito pool `videomk-<stage>` and domain prefix `videomk-<stage>-225438`; secret `videomk/<stage>/deletion_key`; SSM `/videomk/<stage>/plans/config` and `/clips/config`; vidup, lv, lvd, share, admin, tracer function names | | none | |
| Shared on purpose | SSM `/videomk/google_oauth_client_id`, `apple_services_id`, `apple_team_id`, `apple_key_id`, `openai_api_key`, `unsplash_access_key`, `tavily_api_key`, `pixabay_api_key`, `catalog_demand_salt`, `feedback_email_to`; secrets `/videomk/google_oauth_client_secret`, `/videomk/apple_private_key` | 12 | Both stages read the same provider keys, the same Google OAuth client and Apple Services ID | fine (section 4.5); a separate client per stage would need stage-scoped parameter names (not done) |

IAM roles, EventBridge rules, SQS queues, layers and CloudFront OACs are unnamed in the code (CloudFormation generates the name from the stack), so they cannot collide.

### 1.3 Quotas the two stages share (account 552357225438, eu-west-1, read 30 Nov)

| Quota | Value | Used by qa today | Prod adds | Verdict |
|---|---|---|---|---|
| Lambda concurrent executions | 400 (unreserved 295) | reserved 105 (lv 50, lvd 35, vidup 20) | reserved 90 (lv 50, lvd 35, vidup 10); every video renders up to 32 chunks at once | tight: **raise to 1000** (D7). AWS keeps 100 unreserved, so at most 300 can ever be reserved at 400 |
| Bedrock tokens per minute | Sonnet 5.5 6M (cross-region and global), Haiku 5.5 10M | qa tests | the launch | shared: do not run QA load tests in a launch window. The old production account has 0 for every Claude 5.x quota (checked again today) |
| Transcribe concurrent jobs | 250 | long-video tests | long-video, digest | fine |
| Step Functions StartExecution | bucket 1300, 300 per second | | | fine |
| API Gateway throttle | 10,000 req/s account, stage limit 60 req/s, burst 120 (`backend_stack.py`) | | | stage limit is per stage; revisit past 50 active users |
| Polly (us-east-1, called by the engine) | `SynthesizeSpeech` 3000 billed characters per request, QA runs the same engine against it today | | | no change from QA; check Polly throttling in the 48-hour watch; narration text leaves eu-west-1 (privacy policy, section 5.7) |
| SES | sandbox, 200 e-mails a day, 1 per second, no `videomk.com` identity in either region | | sign-up codes | **blocker for real sign-ups** (section 4.6) |
| Cognito built-in e-mail | 50 a day for the whole account | | | not used by prod (SES, section 4.6) |
| Another project lives in this account | `plorer-inspection-dev-*` stacks, a Cognito pool, secrets | | | shares every quota above, and the budget. The `project` tag separates cost; stage tag added for prod (section 5.5) |

### 1.4 CDK bootstrap

`CDKToolkit` in the QA account, eu-west-1: `CREATE_COMPLETE`, qualifier **`hnb659fds`** (the default), bootstrap version 34. Every videomk stage already deploys with it, so **no new qualifier and no new bootstrap is needed** (the old account used a custom one, `vmk`, which no longer matters). The guard stack's CloudTrail bucket and the stacks' assets use the same toolkit buckets.

---

## 2. Making two stages coexist (and the proof that qa is untouched)

Rule: `stage_names.scoped(stage, name)` returns the name unchanged where `stages.json` says `"legacyNames": true` (only `qa`), else `videomk-<stage>-<name>`. A construct built outside any stage (a test) keeps plain names. Metric namespaces follow the same rule through `METRIC_STAGE`, which only non-legacy stages set.

**Proof that qa is untouched (three independent checks):**

1. **Template identity.** I synthesized all eight stacks of qa (main, vidup, lv, lvd, share, admin, wb-tracer, clips-obs) at the merged tip `978617cf` and at my branch, same flags: every template is **identical** (the main stack 479 resources, all of them equal). The only difference is the code asset hash of four runtime files I had to touch (below), which updates function code in place and replaces nothing.
2. **`cdk diff videomk-qa --no-change-set` against the deployed stack** (profile qa, flags of `deploy_stack.sh qa`): the only differences are Lambda code hashes, the engine layer's content hash (my scratch layer folder is empty, so this one is an artifact of the check; the real deploy uses the built layer) and one IAM statement that the deployed stack still has and the current code already dropped (`dynamodb:UpdateItem` of the timeline function on the videos table: it comes from the commit, not from this work). **No resource is replaced for a name, no table, bucket, pool, API or state machine changes.**
3. **A frozen name list and a collision test.** `tests/fixtures/qa_physical_names_r265.json` lists the 130 account-unique names qa has (70 functions, 32 log groups, 6 buckets, 4 HTTP APIs, 4 queues, 4 state machines, 3 tables...). `test_qa_physical_names_are_exactly_the_frozen_list` fails on any change; `test_no_physical_name_of_prod_is_a_name_of_qa` synthesizes both stages and checks that no (type, name) is in both; `test_every_named_resource_of_prod_carries_the_stage` checks every prod name has `prod` in it (except `login.videomk.com`).

**Runtime files I changed (qa behaviour unchanged, but the Lambda code hash moves):** `common/free_grants.py`, `engine/ondemand.py`, `engine/costs.py` (namespace follows `METRIC_STAGE`; unset = old namespace), `lv_handlers.py` (Transcribe job name gets the stage unless qa), `common/catalog_store.py` and `common/clip_store.py` (the `prod` entry of their admin-tool table now says the QA account). The next QA deploy therefore updates code of all functions, as every merge does.

**Resource counts with the launch flags:** main 486, vidup 29, lv 92, lvd 69, share 20, admin 56, wb-tracer 5, clips-obs 2, guard 18 (total 777). All under 500; main has 14 left.

---

## 3. Production configuration

### 3.1 Flag set for launch (`stages.json` `prod`)

| Flag | Value | Note |
|---|---|---|
| account, region, profile | 552357225438, eu-west-1, `qa` | `app.py` refuses a deploy with another account's credentials (test: the old account's id is refused) |
| `production` / `deletionProtection` / `lambdaMemoryCap` | true / true / 10240 | prod used to cap Lambda at 3008 MB (old account); 4K needs 10240 |
| `videoRecovery`, `firstVideoPolicy` | true, true | needs each other |
| `bgAnimated`, `bgLoops`, `forceWatermark` | true | as the old prod stage had them |
| context: `engine=v2 planner=v3 readyAspects betaAspects readyResolutions=720p,1080p,2160p intakeEnabled deckToVideo imageCatalog clipsOnDemand socialGoogle socialApple videoUpload videoDigest lvDeletion` | as QA | |
| context: `deviceProof=1` | on | builds the device API (App Attest); needs `layers/apple_deps` (exists) |
| context: `vidupConcurrency=10`, `lvDailyUsdCeiling=25`, `lvdDailyUsd=5`, `lvdUserDailyUsd=3`, `lvdCallers` | | vidup 5 -> 10 because the account is no longer a new one; the dollar ceilings are the stack defaults, written down |
| context: `feedbackSesRegion=eu-west-1` | | feedback digest sends from `hello@videomk.com` through the SES identity of THIS account |
| `userPoolSesFrom=no-reply@videomk.com`, reply-to `hello@videomk.com` | | Cognito sends sign-up and reset e-mails through SES (section 4.6) |
| `callbackUrls` / `logoutUrls` | only `https://app.videomk.com/...` (no `videomk.com`, no localhost) | clean start: no old tabs to drain. Mobile redirect `com.videomk.app://auth/callback` is fixed in the stack |
| `externalDns`, `apiHost=backend.videomk.com` | | `api.videomk.com` is held by another account (docs/DEPLOY.md) |
| NOT in prod (D3, D4) | `appleRevoke`, `accountTombstone`, `vectorScenes`, `whiteboard`, `presenters`, `videoLanguages`, `polyglot`, `adminPasswordAuth`, `lvCreditsOff`, `socialSkipCheck`, `planModelId`/`reviewModelId` | the models default to Claude 5.5 through the global profiles |

Test-only switches that never reach prod: `ALLOW_UNLIMITED_ACCOUNTS` is `0` (the unlimited flag is ignored), `PLANS_REQUIRE_DEVICE_PROOF_DEFAULT` is `1` (see D2), App Attest development environment `0`, mobile client has no admin-password flow, no localhost anywhere, `lvCreditsOff` is refused for prod by the stack.

### 3.2 Unlimited and test accounts

None by default (the flag is ignored in prod, `scripts/wallet_admin.py` says so). Admin procedure when the owner needs to try a paid path: `wallet_admin.py give <email> <n> --stage prod` (asks you to type `prod`), or a plan record `wallet_admin.py plan <email> --plan max --until <date> --stage prod`. Both write to tables no runtime function can write; both are logged by CloudTrail. App Store and Play review accounts: create them as normal accounts and give them credits the same way.

### 3.3 Runtime knobs: proposed launch values (set after the first deploy)

One parameter, written by `python backend/scripts/plans_admin.py config set <knob> <value> --stage prod` (live in 60 s; absent = defaults). The stack never creates it, so a deploy cannot reset it.

| Knob | Launch value | QA today | Reason |
|---|---|---|---|
| `pricing_model` | `v2` | v1 (default) | the quote and itemized price; every client of this release reads the quote |
| `credit_scale` | `10` | 1 | the ledger x10 (R248). **Set before any account exists**, so no migration is needed |
| `credits_per_output_minute` / `_long` | 10 / 12 | default / default | price list v3: minutes 1-3 at 10, from minute 4 at 12 (reference units) |
| `credits_4k_multiplier` / `credits_4k_per_minute_long` | 6 / 60 | 6 / 60 | 4K = 60 credits a minute (owner's approved list) |
| `source_minute_credits`, `source_min_credits`, `source_free_seconds`, `attachments_free`, `attachments_per_credit`, `quote_max_credits` | 1.0, 3, 20, 20, 7, 800 | defaults | audit section 3 values |
| `ledger_on`, `usage_api_on` | `true`, `true` | off | receipts and the Usage screen; with the wallet empty there is nothing to backfill |
| `enforce` | `true` | default | plan limits enforced |
| `welcome_credits` | `20` | 2 | **the free knobs are in ledger units, so they scale with `credit_scale`**: 2 credits at scale 1 = two minutes = 20 at scale 10 (two 30 s sketch videos, which price as one minute each) |
| `free_weekly_credits` | `40` | 4 | same rule (about four one-minute videos a week) |
| `free_daily_budget_credits` | `150` | 15 | all free credits of all accounts in a UTC day: 15 minutes of video, about USD 2.25 a day worst case |
| `first_video_daily_budget` | `300` | 100 | 30 first videos a day, about USD 4.50 worst case; raise when marketing starts |
| `cost_per_credit_usd` | `0.015` | 0.15 | the dollar shown and the free-spend alarm use it per LEDGER credit |
| `net_credit_value_usd` | `0.354` (default) | default | it is per scale-1 credit and is scaled by the code |
| `free_web` | `true` | true | web may grant free credits; the global budgets above are the cap |
| `require_device_proof` | `false` (D2) | stage default | no client sends a proof yet; flip to `true` the day the attest clients ship |
| `block_disposable_email`, `claims_per_ip_day` 3, `claims_per_ip_block_day` 10, `signups_per_ip_hour` 5 | defaults | defaults | keep them; they are the abuse control while the device proof is off |
| `vidup_global_daily_usd` | `10` | 25 (QA) / 5 (default) | clip analysis ceiling across accounts; the analysis worker is capped at 10 concurrent |
| `stt_global_daily_seconds` | `50000` | 100000 default | dictation about USD 3.75 a day at launch |
| `lv_jobs_per_day_free/pro/max` | defaults 2 / 10 / 30 | | long-video exposure, docs/LONG_VIDEO_PLAN_LIMITS |
| `video_clips_per_day_pro/max` | 100 / 500 | 100 / 500 | as QA (the one-flow create) |
| grace window | 16 days | | not a knob: `entitlements.set_state(... grace)` default, matching the stores' billing grace |

Stack-level values written in `stages.json` or passed by `-c` (none is a secret): `dailyVideoLimit` 5 videos per person per day (default), R199 cost thresholds `MAX_VIDEO_COST` 1.50 / 0.20 per minute / 6.00 and hard cap `HARD_VIDEO_COST` 3.00 / 0.40 / 10.00 (defaults, as QA), R257 automatic recovery stops at `AUTO_RECOVERY_MAX_USD` 0.60 of extra cost per video and 3 attempts (defaults, no change), `freeCreditsAlarm` is **150** in the prod context (the stack default of 15 is in ledger credits and would fire on a normal day at scale 10). The daily USD ceilings of the long-video and digest stacks (25 and 5) are in the context too.

### 3.4 Parameters and secrets to create (names only; values set by the owner or the lead, never in the repo)

| Name | Type | Who | Status in the QA account today |
|---|---|---|---|
| `/videomk/prod/alert_email` | SSM String | lead (owner's address) | **missing**: the guard and admin stacks read it at deploy time |
| `/videomk/feedback_email_to` | SSM String | lead | missing (the daily feedback mail does nothing without it) |
| `/videomk/prod/plans/config` | SSM String (JSON) | `plans_admin.py config set` | created by the first `set` |
| `/videomk/prod/clips/config` | SSM String (JSON) | `clips_admin.py config set` | created by the first `set`; QA has `image_enabled` and `object_enabled` true |
| `/videomk/google_oauth_client_id`, `/videomk/apple_services_id`, `/videomk/apple_team_id`, `/videomk/apple_key_id` | SSM String | exist (shared) | present |
| `/videomk/google_oauth_client_secret`, `/videomk/apple_private_key` | Secrets Manager | exist (shared) | present |
| `/videomk/openai_api_key`, `/videomk/unsplash_access_key`, `/videomk/tavily_api_key`, `/videomk/pixabay_api_key`, `/videomk/catalog_demand_salt` | SSM SecureString | exist (shared) | present; `pexels_api_key` and `openverse_api_key` are optional and absent |
| `videomk/prod/devicecheck`, `videomk/prod/play_integrity` | Secrets Manager | owner, later | absent: DeviceCheck key and Play Integrity link are still the owner's open items; the knobs stay off |
| `videomk/prod/deletion_key` | Secrets Manager | created by the stack | |

### 3.5 Admin console for prod

`videomk-admin-prod`: pool with MFA `ON` (authenticator app), passkey with user verification, no self sign-up, no e-mail recovery, deletion protection ON in prod, audit bucket with Object Lock (compliance, 400 days) retained, alerts topic with the address from SSM, and the rule that forwards every alarm named `videomk-prod-*` to that topic (the new guard alarms included). Two deploys because the passkey is bound to the console's address: `admin`, read `ConsoleHost`, `ADMIN_HOST=<it> admin2`. The first admin user is created from the command line (docs/ADMIN_RUNBOOK.md). Per docs/AUTH_BIOMETRICS_MFA_DESIGN_2026-11-30.md the open items before launch are: a second break-glass admin, and the decision to keep the `cloudfront.net` address (a later custom domain makes every admin register again).

### 3.6 Hooks for `PURCHASES_LIVE` (R266)

`PURCHASES_LIVE` is the constant in `lambdas/common/plans.py` (False). The route `POST /users/{user}/purchases/{store}` and the public `POST /purchases/webhooks/{store}` already exist and answer 501. R266 needs: store product ids (`PRODUCTS` table), the App Store server notification and Google RTDN endpoints on `backend.videomk.com` (the webhook route is already public and not behind the Cognito authorizer; WAF rate limit applies), Secrets Manager entries named like `videomk/prod/apple_iap` and `videomk/prod/google_play` (not created here), the entitlement writer (a separate function, `entitlements.set_plan`), and a sibling stack for its functions (main has 14 resources left). The guard stack's WAF already covers the webhook path.

---

## 4. Domains, certificates, sign-in, e-mail

### 4.1 Recommendation for the API: a custom domain (`backend.videomk.com`)

The apps are in stores and cannot be changed instantly. A custom name lets us move the backend (a new region, a new account, a stage swap) with a DNS change instead of an app release. Cost: one regional certificate and one CNAME. `api.videomk.com` cannot be used (held by another account); `backend.videomk.com` already was the chosen name. The execute-api URL keeps working as a fallback.

### 4.2 Records to create or change in the old account's zone (`Z07620702J1XHOWB4O7NZ`, lead's `default` profile)

TTL 300 on everything (the existing validation records use 300).

| When | Name | Type | Value | Purpose | Rollback |
|---|---|---|---|---|---|
| Before deploy | `_<token>.backend.videomk.com` | CNAME | the value `acm describe-certificate` shows (eu-west-1, qa profile) | validates the API certificate. The old account's validation record for the same host stays (the tokens differ per account) | delete it |
| Before deploy | `_<token>.login.videomk.com` | CNAME | from the us-east-1 certificate | validates the sign-in certificate | delete it |
| Before deploy (optional) | `_<token>.share.videomk.com` | CNAME | from the us-east-1 certificate | share links domain | delete it |
| Before deploy | three `<token>._domainkey.videomk.com` | CNAME | from `sesv2 create-email-identity` (Easy DKIM, eu-west-1) | the QA account may sign mail as videomk.com. The three existing `_domainkey` records belong to the old account's identity and stay | delete them |
| Switch day | `login.videomk.com` | A alias (CloudFront) | stack output `AuthDomainTarget` (the CloudFront name, hosted zone `Z2FDTNDATAQYW2`) | sign-in on our own host. Today it points at the old pool's CloudFront | UPSERT back to `dbpdzgyue79en.cloudfront.net` (only works while the old domain exists) |
| Switch day | `backend.videomk.com` | DELETE the A alias to `d-bprt6gtbmd.execute-api.us-west-2...`, CREATE CNAME to the output `ApiDomainTarget` (`d-xxxx.execute-api.eu-west-1.amazonaws.com`) in one change batch | the API | Rollback: the reverse batch |
| After deploy (optional) | `share.videomk.com` | CNAME | output `ShareHost` is the CloudFront name | share links | delete |
| Unchanged | `app.videomk.com` A/AAAA to `d2wh9vzgdulv65.cloudfront.net`, `videomk.com`, `www`, MX, SPF (`include:amazonses.com`, already there), DMARC | | | the web app, the public site, inbound mail (old account) | |

### 4.3 Certificates (all issued in the QA account; validation by the CNAMEs above)

| Host | Region | Used by | Command |
|---|---|---|---|
| `backend.videomk.com` | eu-west-1 | API Gateway regional custom domain (`-c apiCertArn`) | `aws acm request-certificate --profile qa --region eu-west-1 --domain-name backend.videomk.com --validation-method DNS` |
| `login.videomk.com` | us-east-1 (Cognito custom domains use CloudFront) | `-c authCertArn` | same with `--region us-east-1` |
| `share.videomk.com` | us-east-1 | share distribution (`SHARE_CERT_ARN`, `SHARE_HOST`) | same |

`aws acm describe-certificate --profile qa --region <r> --certificate-arn <arn> --query 'Certificate.DomainValidationOptions[0].ResourceRecord'` prints the CNAME to create. The preflight turns green when each is ISSUED.

### 4.4 Order of operations for login.videomk.com and its downtime

Today the name belongs to the OLD pool (`videomk-prod`, us-west-2, 6 users, no app points at it): a CloudFront alias cannot be on two distributions, so the new pool cannot take it until the old pool lets go.

1. First deploy of `videomk-prod` WITHOUT `AUTH_CERT_ARN`: the pool starts on the default domain `videomk-prod-225438.auth.eu-west-1.amazoncognito.com`. All smoke tests use it. The old name is untouched.
2. On switch day, old account: `aws cognito-idp delete-user-pool-domain --profile default --region us-west-2 --user-pool-id us-west-2_6tlFjB71A --domain login.videomk.com`.
3. `API_CERT_ARN=<arn> AUTH_CERT_ARN=<arn> scripts/deploy_prod.sh main2 deploy` (`main2`, not `main`: it also passes the vidup and share addresses, so nothing is removed from the functions): replaces the pool's domain with the custom one (about 15 minutes, CloudFront).
4. Zone: UPSERT `login.videomk.com` A alias to `AuthDomainTarget`.
5. Check `https://login.videomk.com/login?client_id=<web client>&response_type=code&redirect_uri=https://app.videomk.com/auth/callback` answers 200.

Downtime of `login.videomk.com`: from step 2 to step 4, about 20 to 30 minutes, with nobody on it. Sign-in through the default domain keeps working throughout, so the apps are not affected if you ship them on the default domain first (not recommended: apps would then need an update to move).

### 4.5 Google and Apple (owner)

Both providers only ever call Cognito's `/oauth2/idpresponse` on the pool's domain. Because the stages read the **same** parameters, the same Google OAuth client and the same Apple Services ID serve qa and prod: **add, do not replace**.

| Console | Add |
|---|---|
| Google Cloud, OAuth client (the one in `/videomk/google_oauth_client_id`) | Authorised redirect URI `https://login.videomk.com/oauth2/idpresponse`; Authorised JavaScript origin `https://login.videomk.com`. For smoke tests before the switch also `https://videomk-prod-225438.auth.eu-west-1.amazoncognito.com/oauth2/idpresponse` |
| Apple, Identifiers, Services ID (`/videomk/apple_services_id`) | Domains and Subdomains `login.videomk.com`; Return URLs `https://login.videomk.com/oauth2/idpresponse` (and the default-domain one for the smoke test) |
| Apple, same Services ID | the `AppleRevokeReturnUrl` output, only when D3 is solved |
| Apple, App ID `com.videomk.app` | Sign in with Apple capability (already needed by the app) |

Mobile apps use the custom scheme `com.videomk.app://auth/callback`, already on the prod mobile client. Web uses `https://app.videomk.com/auth/callback`. No universal links are used (no `apple-app-site-association` or `assetlinks.json` exists in the repo and no screen needs one): nothing to publish on the web domain for launch. If share links should open the app later, both files go on `share.videomk.com` (and the app needs the associated-domains entitlement).

### 4.6 E-mail: how sign-up codes are sent

Today: **Cognito's built-in sender** (the pool has no e-mail configuration): limited to 50 e-mails a day for the whole account, from `no-reply@verificationemail.com`. That is a launch blocker. Prod now sends through SES from `no-reply@videomk.com` (stack setting, reply-to `hello@videomk.com`). Required, in order: (1) create the SES domain identity `videomk.com` in **eu-west-1** (`aws sesv2 create-email-identity --profile qa --region eu-west-1 --email-identity videomk.com`), add the three DKIM CNAMEs, wait for `VerifiedForSendingStatus`; (2) **request SES production access** (the account is in the sandbox: 200 a day, verified recipients only; owner-level request with the use case "transactional sign-up and receipt e-mail, no marketing"); (3) deploy. Without (2) real users never receive their code. The feedback digest uses the same identity (`feedbackSesRegion` eu-west-1). Bounce and complaint handling: add an SES configuration set with an SNS topic before sending to real people (not built; the volume at launch is tiny).

---

## 5. Data and safety

### 5.1 Clean start: what the old production account would lose (read-only counts, 30 Nov)

| Item | Count |
|---|---|
| Cognito pool `videomk-prod` (us-west-2) | **6 users** |
| Videos table | **4 videos** |
| Wallet rows / usage rows / feedback / entitlements | 9 / 7 / 1 / (plans were off) |
| Media library, intake safety, account flags, account deletion | 0 |

The owner says no real customers exist, so nothing is migrated. If any of the 6 users is a person, ask them to sign up again; their 4 videos stay in `videomk-prod-464863885161` until the decommission.

### 5.2 Backups, retention, protection (read from the synthesized prod templates)

| Resource | Setting in prod |
|---|---|
| DynamoDB (12 tables main; 1 each in lv, lvd, admin) | removal policy RETAIN, **deletion protection ON** (aspect), point-in-time recovery ON for videos, wallet, flags, catalog, media, safety, feedback, entitlements; OFF on purpose for the usage counters (TTL data), claims (salted hashes: "a claim that expired must not come back"), demand and deletion tombstones (a backup would keep deleted people's data) |
| S3: assets, media, catalog | RETAIN, no autoDeleteObjects anywhere except the admin console's static page, block public access, TLS only, SSE-S3. **No versioning on the assets and media buckets, on purpose**: deleting a video or an account must remove the bytes (GDPR). Catalog bucket is versioned. Lifecycle: uploads 2 days, working files 7 days, finished videos Intelligent-Tiering, orphan multiparts 2 days |
| S3 Vectors (photos, catalog) | RETAIN |
| Cognito customer pool | RETAIN + deletion protection ACTIVE; admin pool the same |
| Secrets (deletion key) | RETAIN |
| Logs | 2 weeks for Lambdas, 1 month for the long-video stacks; CloudTrail 400 days |
| Restore | `aws dynamodb restore-table-to-point-in-time` makes a NEW table; swapping it in needs a deploy that points the stack at it (practice once on qa before launch) |

### 5.3 Firewall and rate limiting

`videomk-prod-guard` attaches a regional WAF to the REST API stage: per-IP rate rule (4000 requests per 5 minutes, block; `-c wafRateLimit`), AWS known-bad-inputs and IP-reputation groups (block). The managed "common" group is not used: its 8 KB body rule would refuse a long Create request. The API stage keeps its 60 req/s, burst 120 limit; there is no per-user usage plan (access is by Cognito JWT; per-user limits are the daily quotas in the usage table). CloudFront for the web app is in the old account (D8); a WAF there is optional.

### 5.4 Alarms and notifications

| Alarm | Where | Notifies |
|---|---|---|
| API 5xx, failed generate executions, Lambda concurrency at 80 %, Lambda throttles, LEDGER_TX_FAILED | guard stack | its alert topic + the console topic (name prefix `videomk-prod-`) |
| Account deletion failures and DLQ, free cost and free credits, dictation errors | main stack (no action of their own) | forwarded by the console's rule |
| Cost: video above threshold, hard stop, unprofitable video, rollup stopped | admin stack | console topic |
| Long video / digest: errors, throttles, failed executions, DLQs, daily USD ceiling, API 5xx | lv, lvd stacks | forwarded by the console's rule |
| Monthly budget 50 / 80 / 100 % actual and 100 % forecast | guard stack | alert topic |
| Library ingest DLQ | none exists today | add one when the library is busy (follow-up) |

Both topics send mail to the address in `/videomk/prod/alert_email`; each subscription needs a one-time confirmation click.

### 5.5 Budgets and billing alarms

The guard stack's budget is filtered by the tag `stage=prod`. `app.py` adds that tag to every resource of a stage marked `"production"` (qa gets none, so none of its resources is touched; `project=videomk` is on everything already). One manual step: activate the cost allocation tags `project` and `stage` in Billing (Cost allocation tags), otherwise the filter matches nothing and the budget never fires. The existing `videomk-qa-monthly` budget (USD 60, account-wide) stays as it is (D6).

### 5.6 Least-privilege review of the roles changed this week

From the synthesized prod templates (every statement with `Resource: *` is listed; there are 12, all for services with no resource-level permissions):

| Role (function) | What it can do | Verdict |
|---|---|---|
| Launcher | `s3:DeleteObject` on `generation/v2/*`, `uploads/*`, `videos/*` and `s3:PutObject` on `uploads/*` (R255 copies photos to their own ids; delete a finished video); `states:DescribeExecution`/`StopExecution` on this stage's executions only | OK. Prefix-bound; `ListBucket` only with `videos/*` prefix condition |
| Digest (lvd) and long video (lv) | read `v/*` originals of the stage's media bucket (read-only), write their own buckets; Transcribe `*` (not scopable); `logs:PutResourcePolicy` `*` is Step Functions' standard log delivery grant | OK; the lvd API is invokable only by the roles passed in `lvdCallers` (resource policy) |
| Video upload analysis | read/write its own bucket, read plans config and the media table | OK |
| Owner console | CloudWatch read `*` (no resource level), cannot touch credits, plans or videos | OK |
| Engine render/beat | Polly `SynthesizeSpeech` `*` (service limitation), Bedrock on `foundation-model/*` (global profiles need the regionless ARN) | OK |

Cross-stage: no prod role references a qa name. The main stack's functions can only reach prod tables and buckets, because every ARN is built from the stage's own names.

### 5.7 Abuse limits and GDPR basics

Free accounts: disposable e-mail list blocked (default on), 3 free claims per IP per day, 10 per /24, 5 sign-ups per IP per hour, one free allowance per identity and (when the clients send it) device; global daily free budgets (section 3.3). Region: all customer data in eu-west-1. **Data that leaves the region, to name in the privacy policy:** Polly speech in us-east-1; Claude through Bedrock **global** inference profiles (requests may be processed in any commercial region); the dictation provider; stock-photo and web-research lookups send search terms only. Deletion: `POST /users/{id}/account/delete` removes data, an optional tombstone (off in prod, D3 note) would keep a salted hash of the e-mail for 90 days against free-credit abuse and must be stated in the policy if turned on. The privacy page on videomk.com must be re-read against this list before launch (owner/legal).

---

## 6. Apps

### 6.1 Build settings

| App | Setting | Value for production | QA builds keep |
|---|---|---|---|
| Android | `-PvmkProdApiBase`, `-PvmkProdAuthDomain`, `-PvmkProdClientId` (release build type; `backend()` in `app/build.gradle.kts`) | `https://backend.videomk.com`, `https://login.videomk.com`, the `MobileClientId` output | `-PvmkReleaseBackend=qa` (internal track) and debug builds |
| Android | Google and Apple buttons | default ON when `vmkProdApiBase` is set; Apple needs `-PvmkAuthApple=true` | off against QA |
| iOS | `VMK_API_BASE`, `VMK_AUTH_DOMAIN`, `VMK_CLIENT_ID` (Release configuration; Info.plist keys `VMKApiBase`, `VMKAuthDomain`, `VMKClientID`) | same three values, from the environment: `VMK_API_BASE=... VMK_AUTH_DOMAIN=... VMK_CLIENT_ID=... mobile/ios/scripts/testflight.sh --prod` (also sets Google and Apple to `YES`) | Beta configuration (default `testflight.sh`) against QA |
| Web | `PUBLIC_API_BASE`, `PUBLIC_AUTH_DOMAIN`, `PUBLIC_COGNITO_CLIENT_ID` (`UserPoolClientId` output, **no default any more**), `PUBLIC_AUTH_GOOGLE=1`, `PUBLIC_AUTH_APPLE=1`, `PUBLIC_SHARE_API_BASE=<ShareApiUrl>` | `site.sh app` in the old account with those variables | `astro dev` against QA |

### 6.2 Versioning

Android: `vmkVersionName` 1.0.0 for the production track; `vmkBuildNumber` is Play's version code and is **one counter for the whole app across tracks** (it must rise on every upload): keep the minutes-since-2026-01-01 convention for both QA internal builds and production builds. iOS: one app record, version 1.0, build numbers continue (TestFlight is at 53; the next upload is 54 and so on, managed automatically by `manageAppVersionAndBuildNumber`). Because both a QA-pointing and a prod-pointing binary exist under one bundle id, **write the backend in the TestFlight build notes** ("QA" or "PROD") and promote only `--prod` builds to the App Store. Never send the QA binary to review.

### 6.3 What must differ from QA builds

Release-compiled (no `#if DEBUG` code) in both Beta and Release, so the code is the same; what differs is the three addresses and the social switches. No fake or debug hooks reach a store build; no "test" label appears (the "Account: Test" line is shown only for an unlimited account, and prod ignores that flag). Smoke accounts are created by `prod_smoke.py` and deleted by it.

---

## 7. Cut-over runbook with checkpoints and rollback

All stack commands run from `backend/` with the QA account's profile (the script sets it and refuses any other account). `diff` is the default mode; add `deploy` to apply. Every deploy prints nothing secret.

### 7.1 Before any deploy

```
cd backend
python scripts/prod_preflight.py --mode pre --old-profile default
```
Today it shows 24 pass, 6 warn, 5 FAIL: the FAILs are the two certificates, the alert address and SES. Expected green before step 7.2: everything except the optional `share` certificate and DeviceCheck / Play Integrity secrets (warnings).

Lead, in the QA account (all are creates, so they are yours to run after reading this):
```
aws service-quotas request-service-quota-increase --profile qa --region eu-west-1 --service-code lambda --quota-code L-B99A9384 --desired-value 1000   # concurrent executions
aws ssm put-parameter --profile qa --region eu-west-1 --type String --name /videomk/prod/alert_email --value '<owner address>'
aws ssm put-parameter --profile qa --region eu-west-1 --type String --name /videomk/feedback_email_to --value '<owner address>'
aws acm request-certificate --profile qa --region eu-west-1 --domain-name backend.videomk.com --validation-method DNS
aws acm request-certificate --profile qa --region us-east-1 --domain-name login.videomk.com --validation-method DNS
aws sesv2 create-email-identity --profile qa --region eu-west-1 --email-identity videomk.com
```
then the CNAMEs of section 4.2, then wait until `prod_preflight.py --mode pre` shows the certificates ISSUED.

### 7.2 Deploy order (each step: `diff`, read, `deploy`)

| # | Command | Checkpoint |
|---|---|---|
| 1 | `API_CERT_ARN=<arn> SMOKE_AUTH=1 scripts/deploy_prod.sh main deploy` | CREATE_COMPLETE; outputs `ApiUrl`, `UserPoolId`, `UserPoolClientId`, `MobileClientId`, `ApiDomainTarget`; 486 resources |
| 2 | `scripts/deploy_prod.sh vidup deploy` | output `VidupApiUrl` |
| 3 | `scripts/deploy_prod.sh share deploy` (optional `SHARE_CERT_ARN`, `SHARE_HOST`) | outputs `ShareApiUrl`, `ShareBucketName` |
| 4 | `API_CERT_ARN=<arn> scripts/deploy_prod.sh main2 deploy` | adds the vidup and share addresses; **switches the smoke flag off**; update only |
| 5 | `scripts/deploy_prod.sh lv deploy`, `lvd deploy`, `tracer deploy`, `clips deploy` | each CREATE_COMPLETE |
| 6 | `scripts/deploy_prod.sh admin deploy`, then `ADMIN_HOST=<ConsoleHost> scripts/deploy_prod.sh admin2 deploy` | create the first admin from the command line (docs/ADMIN_RUNBOOK.md) |
| 7 | `scripts/deploy_prod.sh guard deploy` | confirm the two e-mail subscriptions; `aws wafv2 list-web-acls` shows the ACL |
| 8 | `python scripts/plans_admin.py config set pricing_model v2 --stage prod`, and the rest of section 3.3 (one `set` per knob; `config show` to read back) | `prod_preflight.py --mode post` knobs section green |

Step 1 uses the default Cognito domain on purpose (4.4). If `DomainName` creation says the name already exists, delete the old account's custom domain first: `aws apigateway delete-domain-name --profile default --region us-west-2 --domain-name backend.videomk.com` (nobody uses it).

### 7.3 Smoke tests and the DNS switch

```
python scripts/prod_smoke.py --stage prod --dry     # USD 0: sign-in, capabilities (v2, scale 10), quote, account delete
python scripts/prod_smoke.py --stage prod           # one 30 s video (stops at USD 0.50), one video cancelled at once (credits back), account delete
python scripts/prod_preflight.py --mode post        # must be all green (it FAILs while the smoke flag is on)
```
Then: the DNS switch of 4.4 and 4.2 (login first, backend second), `curl -s https://backend.videomk.com/capabilities` (401 or 403 is the right answer without a token; a TLS or 404 error is not), then the app builds of section 6, then the web app (`PUBLIC_COGNITO_CLIENT_ID=<UserPoolClientId> PUBLIC_API_BASE=https://backend.videomk.com ... backend/scripts/site.sh app`, old account).

### 7.4 Watch for 48 hours

Console: videos by status, cost per video, the free-budget counters, alarms. CloudWatch: `videomk/prod/Plans` (FreeCreditsSpent), `videomk/prod/Cost` (hard stops), `videomk/Ledger LedgerTxFailed` (must stay 0), Lambda `ConcurrentExecutions` against 400 (or 1000), WAF blocked requests (a burst of blocks from carrier IPs means the rate limit is too low: `-c wafRateLimit=...` and redeploy guard), Bedrock throttles in the engine logs, SES bounce and complaint rates (above 5 % or 0.1 % SES pauses the account), sign-up mail delivery. Daily: `scripts/cost_report.py`-style spend against the budget.

### 7.5 Rollback

| Situation | Action |
|---|---|
| Bad deploy of a stack | deploy the previous commit of the same step (`git checkout <sha>` in the deploy worktree, `deploy_prod.sh <step> deploy`); tables, buckets and the pool are retained and protected, so a failed update never drops data |
| Videos failing | console kill switches (`stop_*`), or `plans_admin.py config set free_daily_budget_credits 0 --stage prod`; automatic recovery and refunds are on |
| DNS | `login`: upsert back to the old CloudFront name (recreate the old pool's domain first); `backend`: the reverse change batch. The apps keep working only if the old backend still has Bedrock access, which it does not: a DNS rollback is only for sign-in; for the API the rollback is a deploy |
| Data | DynamoDB point-in-time restore into a new table (35 days) |
| Total | prod stacks can be deleted: tables, buckets, pool, secrets and vectors are retained by policy and deletion protection (turn protection off on purpose first) |

### 7.6 Decommission of the old account (not now)

After 30 days of clean prod: export the 4 videos if wanted, delete `videomk-prod` (us-west-2; its retained tables and buckets by hand), delete the old pool, the `backend` regional domain and certificate; keep `videomk-site`, `videomk-app-site`, `videomk-mail` and the zone (they stay in that account unless D8 moves the static sites). The old account's `vmk` bootstrap (`CDKToolkit-vmk`) can then go, if no other project uses it.

---

## 8. Tools

| Tool | What | Safe because |
|---|---|---|
| `backend/scripts/prod_preflight.py --mode pre|post` | quotas, names free, certificates issued, parameters present (by name, never value), SES, bootstrap, old-pool hand-over; after deploy: stacks, flags, deletion protection and recovery, no autoDelete, client flows, alarms with actions, WAF, budget, trail, knobs. Green/red table, exit 1 on FAIL | read-only calls only; a unit test proves it makes no write call and never reads a secret value (moto) |
| `backend/scripts/prod_smoke.py` | sign-in, capabilities, quote, one real 30 s video (cost cap 0.50), cancel + refund, account delete, user removal | needs the smoke flag; `--dry` is USD 0 |
| `backend/scripts/deploy_prod.sh` | the order above, `diff` by default, account check | refuses another account |

Not built (named so nobody assumes): SES configuration set with bounce handling, an alarm on the library ingest DLQ, AWS Config, GuardDuty, a WAF on the old account's CloudFront, a per-stage Google client and Apple Services ID.

## 9. Only the owner can do these

| # | Item | Where |
|---|---|---|
| 1 | Add the prod return URI and origin to the Google OAuth client and the Apple Services ID (section 4.5) | Google Cloud console, Apple developer account |
| 2 | Request SES production access for the QA account in eu-west-1 | AWS console (SES) or the lead with the owner's use-case text |
| 3 | Give the address for alerts, budgets and feedback (the lead stores it in the three SSM parameters; I never see it) | owner to lead |
| 4 | Activate cost allocation tags `project` and `stage` | AWS Billing console (account root or billing permission) |
| 5 | Add the DNS records of section 4.2 if the registrar or zone is not reachable by the lead's `default` profile | the zone is in the old account; the lead has that profile |
| 6 | Apple DeviceCheck key and Play Integrity link (D2) | Apple developer and Play Console |
| 7 | Store listings: App Store Connect (privacy answers, review account), Play Console (data safety, production track access: a new personal account needs 12 testers for 14 days first, docs/ANDROID_RELEASE.md) | |
| 8 | Privacy policy re-read against section 5.7; terms; the price list text | owner and legal |
| 9 | Decide D3 (Apple revoke), D4 (looks and languages), D6 (budget) and the payments plan (R266) | owner and lead |

## 10. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| One account, two stages | a QA test can eat Bedrock tokens, Lambda concurrency or Transcribe slots a customer needs | concurrency to 1000; no QA load tests in launch windows; the guard alarm at 80 % |
| Another project (`plorer-inspection`) shares the account | same quotas and the same bill | the `project` and `stage` tags and the budget filter |
| API Gateway may refuse `backend.videomk.com` while the old regional domain exists | first deploy fails | the fallback in 7.2 (delete the old domain) |
| SES sandbox | no sign-up codes | section 4.6, before step 7.2.1 |
| No device proof in the clients | zero free credits if the knob stays on | D2 |
| Main stack at 486 | payments and Apple revoke do not fit | D3: sibling stacks |
| Bedrock global profiles process requests in any region | the "EU only" claim is false for prompts | privacy policy, section 5.7 |
| `appleRevoke` and the account deletion for Apple users have never run against real Apple | App Store review risk | D3, test with a real Apple ID before submission |
| Deploy from a dirty tree changes the Lambda asset hash (the `lambdas` folder is hashed with its `__pycache__`) | an unexpected "everything changed" diff | deploy from a clean worktree (as `/tmp/vmk-deploy-qa` does) |
| Five tests fail on the merged tip before my change (`test_bg_loops_wiring` x2, `test_looks` x3), and four more suites are slow | none from this work | reported to the lead; unchanged by this branch |

## 11. Evidence and spend

Test runs and manual verifications are recorded through `scripts/record_test_run.py` (label prefix `r265-`). Spend: **USD 0** (no model, render, speech or paid call; AWS reads only; `cdk synth` and `cdk diff --no-change-set` only).
