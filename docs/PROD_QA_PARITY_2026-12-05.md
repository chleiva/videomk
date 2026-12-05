# Production versus QA: parity audit, 5 Dec 2026 (read-only audit, one fix, USD 0)

Owner order: "prod is WAY BEHIND: make PROD as GOOD as QA in ALL features". Scope of this audit: everything except the product knobs the lead flipped today (listed in section 1). Both stages live in account 552357225438, eu-west-1 (profile `qa`). No secret value, no Bedrock call, no Stripe/Google/Apple call, no spend. Method: CloudFormation resource lists, Lambda configuration and code zips (hashes and file diffs), `plans_admin.py config show`, `env_parity.py --live`, Cognito, SNS, CloudWatch, S3, ACM, CloudFront, DNS (read-only; one benign HEAD/POST per URL).

## 1. Where the code is

| Stack | QA code | Prod code | Verdict |
|---|---|---|---|
| videomk (main, 40 functions) | 2b7f0ad9 content (before R555) | f7b608d9 (R554 + R555) | prod is AHEAD of QA (R555 web currency only in pay_api, pay_catalog, pay_stripe, plans) |
| videomk-pay (6 functions) | 2b7f0ad9 content | f7b608d9 | prod ahead (R555). QA also has AppleApiFn, AppleHookFn, Apple layer (see table 3) |
| videomk-vidup | 17db6e60-era | 865a3279-era (R547) | only common/plans.py and ai_knobs.py differ (knob defaults); no feature gap |
| videomk-share | before ko/ja share text | with ko/ja share text | prod ahead of QA |
| videomk-lv, videomk-lvd | same code, same layer hashes | same | equal |
| videomk-wb-tracer | 4 Dec | 1 Dec | no code or config difference found (same 5 resources) |
| Layers (engine, engine-arm, lv, vidup, apple) | | | content hashes identical on both stages |

Origin/main tip minus the held-back work: prod is at f7b608d9. What prod lacks of main is only R556 (4af6ea3b, 58c2113e watermark "Made with", knob off in prod): not touched, another agent deploys it. Resource shapes of every stack are identical apart from the intended items in table 2.

## 2. Table: fixed today

| # | Gap | What was wrong | Fix | Check |
|---|---|---|---|---|
| F1 | `share.videomk.com` did not work over HTTPS | DNS CNAME pointed at the prod share CloudFront but the distribution had no alias and no certificate (the share step had been deployed without `SHARE_CERT_ARN` and `SHARE_HOST`; the plan said "optional"). Browsers got a certificate-name error; the Play submission doc says the report route answers on this host | `deploy_prod.sh share deploy` from /private/tmp/vmk-deploy-prod2 at f7b608d9 with `SHARE_CERT_ARN` (ISSUED us-east-1 certificate for share.videomk.com), `SHARE_HOST=share.videomk.com`, API/AUTH certificate variables as for main2. Diff before deploy: alias, viewer certificate, SHARE_HOST env of ShareFn and WatchFn, output ShareHost. No code change, no other stack, no cancel-on-delete flags involved (main stack not touched). 234 s | root 404 (normal), `POST /report` empty body 400 (route works), the old `*.cloudfront.net` address still answers, 0 errors in the share log. New share links now use share.videomk.com; links already handed out keep working. Rollback: redeploy the share step without the two variables |
| F2 | Pending SNS confirmation of the prod pay alerts | `videomk-prod-pay-alerts` subscription of hello@videomk.com is PendingConfirmation, so 16 prod pay alarms reach nobody | Asked SNS to send the confirmation email again (one email to the owner's own address) | still pending until the link is clicked (table 4, O1) |

Nothing else was changed: no knob, no price, no plan limit, no purchase switch, no Stripe, Google or Apple account, no deploy of main, pay, lv, lvd or vidup.

## 3. Table: intended per-stage differences (nothing to fix)

| Area | QA | Prod | Why it is fine |
|---|---|---|---|
| Names, tables, queues, user pools, API ids, distributions, buckets | videomk-qa-... | videomk-prod-... | per-stage resources |
| Domains | none (default addresses) | backend.videomk.com, login.videomk.com (Cognito custom domain, certificate ISSUED), share.videomk.com (now), app.videomk.com / videomk.com served from the old account | prod domains |
| `ALLOW_UNLIMITED_ACCOUNTS` | 1 | 0 | test accounts only on QA |
| `METRIC_STAGE`, `FEEDBACK_FROM`, `RETURN_ORIGIN`, `EXPECT_LIVEMODE` | unset / empty / localhost / 0 | prod / hello@videomk.com / app.videomk.com / 1 | stage values (Stripe live mode on prod) |
| DeviceApiFunction | absent | present (deviceProof=1) | device proof is a prod free-credit guard |
| Stack removal policy | QA buckets auto-delete, Cognito deletion protection INACTIVE | retained, ACTIVE | prod safety |
| Stack-only: clips-obs, guard | none | present | prod observability and guard stacks |
| Cognito | pool videomk-qa | pool videomk-prod | identical policies, MFA setting, schema, auto-verify, Lambda trigger, email, recovery; Google and SignInWithApple providers present on both; web client callback https://app.videomk.com/auth/callback (QA also localhost); mobile client scheme com.videomk.app:// on both |
| Reserved concurrency (vidup) | 20 | 10 | sized per stage |
| Pricing and free-credit knobs | v1, scale 1, free_web on, welcome 2, free weekly 4, budgets 15/100 | v2, scale 10, free_web off, welcome 30, free weekly 30, budgets 150/200, ledger_on, usage_api_on, require_device_proof stored false | prod pricing model; owner rule: never changed here |
| `purchases_web_on`, `plan_first_cycle_weekly`, `watermark_made_with_on`, `cutout_v2_on`, guardrails acting knobs | on (cutout off) | off | owner decisions listed in the order |
| `short_budget_up_on`, `vidup_global_daily_usd` | false, 25 | true, 60 | per-stage budgets |
| QA-only test knobs | `templates_gated_on` slideshow_recording, `eta_cal`, `price_floor`, clip limits 100/500 | none | test tooling; prod's clip-analysis limits are the code defaults (Free 3, Pro 10, Max 25 a day) |
| Code defaults `PLANS_*_DEFAULT` | 1 for the 18 video knobs | 0 | stored value true wins on prod (all 17 video knobs now stored true, effective values equal to QA, checked with `plans_admin.py config show`). Aligning the code defaults is a release task (env_parity.json updated today to say so) |
| Bedrock, Polly, Transcribe, Rekognition | same account, same region, same IAM shape | same | quotas and model access are per account: Haiku 5.5 10M and Sonnet 5.5 6M tokens a minute (global and cross-region), Cohere Embed V4 1,000 requests a minute on demand; Polly Korean (Jihye, Seoyeon) and Japanese (Kazuha, Tomoko, Takumi) neural voices listed. No model was called |
| Music, backgrounds, templates catalog | 63 / 13 objects (same bytes) | 63 / 13 (same bytes) | equal. Catalog previews and templates equal (18 vs 16 only because QA keeps two extra history files). Picture index `p/`: QA 136, prod 121 objects, grows with use, not copied |
| Buckets CORS and lifecycle | origins incl. localhost | origins app.videomk.com / videomk.com | rules and lifecycles identical |
| EventBridge schedules, alarms | 11 rules, 39 alarms | 11 rules, 41 alarms | all enabled; every prod alarm has an SNS action (QA has 18 without, prod 0). Prod pay ReconcileErrors alarm shows ALARM from the 03:10 UTC run before R551 fixed the missing secret; no error since the fix (0 in the log after 10:00 UTC); it clears at its next daily evaluation |

## 4. Table: needs the owner or the lead (exact steps)

| # | Item | Why it matters | Steps |
|---|---|---|---|
| O1 | Confirm the SNS email of `videomk-prod-pay-alerts` | until then prod payment alarms (refunds, reconcile, webhook failures) are silent. Other prod topics (`videomk-prod-guard-alerts`: chris@ and hello@) and admin alerts are confirmed. This is the only unconfirmed subscription | open the new "AWS Notification - Subscription Confirmation" mail at hello@videomk.com (forwards to chris@agilegency.com), click Confirm. Or `aws sns list-subscriptions-by-topic` to see `Confirmed` |
| O2 | SCRIPT_EFFORT: QA writes scripts at `high`, prod at medium (unset) | changes the video: QA scripts do not predict prod's. Costs more model tokens per video (proposal and margin in docs/COST_LEVERS_2026-11-28.md section 8), so the credit price must be checked first (R358) | decision: yes or no. If yes: add `"scriptEffort": "high"` under `prod.context` in backend/stages.json, then `deploy_prod.sh main2` (with the certificate variables, the two cancel-on-delete `-c` flags and the same commit as the live main stack). 17 functions gain env SCRIPT_EFFORT=high. Rollback: remove it and redeploy |
| O3 | On-demand library clips and images: QA runs them, prod has no `/videomk/prod/clips/config` parameter | QA stores image_enabled and object_enabled true; the code default is all off. These are paid generations (Max and test plans only) and need the Gemini key (see O5), so this is a spend decision, not a bug | decision. If yes: `clips_admin.py config set` for the knobs on `--stage prod` (limits are in docs/CLIPS_ON_DEMAND.md) after O5 |
| O4 | Apple in-app purchase on prod | the prod pay stack has no Apple receiver (no `payApple`), QA has AppleApiFn and AppleHookFn. And the secret `videomk/<stage>/pay/apple` exists on NEITHER stage, so Apple IAP cannot work on QA either | owner: create the App Store Connect in-app purchase key (issuer id, key id, .p8) and store it in `videomk/prod/pay/apple` (and QA). Then the program deploys the pay stack with `-c payApple=1` (layer apple_deps is the same on both). App Store review needs this |
| O5 | Source keys missing on BOTH stages | stock sources that need a key silently give nothing: SSM `/videomk/gemini_api_key`, `/videomk/pexels_api_key`, `/videomk/openverse_api_key`, `/videomk/smithsonian_api_key` do not exist. Present: pixabay, unsplash, tavily, openai, feedback_email_to, apple ids. Parameters are account-wide, so QA and prod behave the same | decide which sources you want; create the keys as SecureString parameters with those names (owner signs up; never paste a key in chat) |
| O6 | Admin password auth on the prod mobile client | prod is deployed with `SMOKE_AUTH=1`, so the mobile app client of `videomk-prod` still lists ALLOW_ADMIN_USER_PASSWORD_AUTH (QA has it by default). Only IAM principals allowed to call AdminInitiateAuth can use it, it is not a public password endpoint, and preflight `--mode post` flags it. Hosted UI, Google and Apple sign-in are unaffected | recommend: switch off now that the cut-over smoke test is done. The next `main2` deploy WITHOUT `SMOKE_AUTH=1` does it (keep the certificate variables and the two cancel-on-delete flags). Cost: `prod_smoke.py` sign-in then needs a re-enable. Do it in the same deploy as O2 or the R556 release |
| O7 | `templates_off: ["slides"]` on prod (QA has none) | the Slides template (deck to video) is hidden on prod, visible on QA. The code is deployed on both (deckToVideo=1) | decision: show it? `plans_admin.py config set templates_off '[]' --stage prod` (check the syntax in the tool help). Left alone because it is a product launch choice |
| O8 | `free_web` (QA on, prod off) | cost and abuse decision, as ordered: report only | none until you decide |
| O9 | 22 music beat lists unpublished | known owner action, music bucket itself is identical | as in docs/MUSIC.md |
| O10 | Align the code defaults for the 17 video knobs (and reconcile `stages.json` qa.webLive text, which still says the live app talks to QA) | a lost stored value would silently turn prod back to the old look | next release: set the `is_prod` defaults in backend/plans_feature.py to 1 for the knobs now stored true on prod, delete the allow-list lines; main2 deploy |

## 5. Verification of the claim "QA features ON are ON in prod"

`plans_admin.py config show` of both stages was compared knob by knob (all knobs, effective values): the only differences are the intended rows of table 3. flow_v2_on, sketchboard_layout_v3_on, maps_v2_on, text_contrast_on, visual_style_on, pictures_choice_on, sourcing_v2_on, pace_on, motion_dynamic_enabled, number_localise_on, upload_optimise_on, animation_sets_on, diagram_v3_on, scene_i18n_on, plan_abuse_guard_on and the presenter and background knobs are true on both stages. The deployed function settings (memory, timeout, runtime, architecture, layers, environment: READY_ASPECTS, READY_RESOLUTIONS, READY_LANGUAGES, intake, deck to video, image catalog, social, clips on demand, video upload and digest, long-video deletion, planner v3, engine v2, vidupConcurrency) are equal on all 40 main functions apart from the rows in table 3.
