# Production switch: readiness audit, runbook and blockers (R389, 2 Dec 2026)

Read-only audit of stage `prod` (account 552357225438, eu-west-1, profile `qa`) against stage `qa`, taken 2 Dec 2026 about 17:30 UTC from `main` at `e20c93d8`. Nothing was written to AWS, DNS, the apps or any mailbox. No secret value was read: only names, statuses and non-secret settings appear here. Spend: USD 0.00. Labels: **[measured]** read from AWS or DNS today; **[code]** read in the repo; **[docs]** read in AWS documentation today; **[unknown]** could not be checked.

## 0. Summary for the owner

**Verdict: the production back end is built, healthy and ready for free-only traffic, but it should not take real sign-ups until four things are fixed, and only some of them need you.**

Top blockers, ranked (details in section 3):

1. **E-mail sign-up codes will not reach real people** (SES sandbox, request denied). The prod user pool sends through SES; in the sandbox it can mail only verified addresses. [measured, docs] Needs a decision today.
2. **Alerts reach nobody.** The only alert subscription (`hello@videomk.com` on `videomk-prod-guard-alerts`) is still `PendingConfirmation`; `chris@agilegency.com` is subscribed nowhere; 20 of the 25 prod alarms have no action (they wait for the admin console stack, not deployed); the budget alarm points at the same unconfirmed topic. [measured]
3. **Nothing points at prod yet, and the apps cannot be redirected without new builds.** Android, iPhone and web read the API address, Cognito domain and client id at build time; no remote config exists. Today phones and web run on QA. [code]
4. **Prod lacks assets and settings QA has** (empty image catalog, no animated-background loops, no "Report this video" route on the share stack, cartoon v2 layout, experimental refund, clip switches). One is a store rule (report route). [measured]

Not a blocker if you launch **without charging**: payments (no pay stack on prod, no store products, no Stripe secrets even on QA). The published terms already say plans are not on sale. Charging is a second, later switch.

**Minimal path (2.9):** today fix mail fallback and alerts, copy the missing assets, deploy two small stack updates, do the DNS and Cognito domain steps (login domain down about 20 to 30 minutes, nobody uses it), run the smoke, build and deploy the web app. Web can be live on prod today or tomorrow. Android needs a new build and a staged production rollout (tomorrow if the Play account allows production directly). iPhone needs a new build and App Store review: days, not today. QA keeps working for current testers throughout.

## 1. Readiness audit

### 1.1 Stacks [measured]

| Stack | prod | qa |
|---|---|---|
| main | `videomk-prod` UPDATE_COMPLETE 2 Dec 16:03, 496 resources | `videomk-qa` UPDATE_COMPLETE 2 Dec 17:03 |
| uploads | `-vidup` CREATE_COMPLETE | `-vidup` UPDATE_COMPLETE |
| share | `-share` CREATE_COMPLETE (1 Dec 21:20) | `-share` UPDATE_COMPLETE |
| long video / digest | `-lv`, `-lvd` UPDATE_COMPLETE 2 Dec ~12:5x | same |
| tracer, clips-obs | `-wb-tracer`, `-clips-obs` CREATE_COMPLETE | `-wb-tracer` only |
| guard (WAF, trail, budget, alarms) | `-guard` CREATE_COMPLETE | none (prod only, intended) |
| payments | **none** (see 1.6) | `-qa-pay` UPDATE_COMPLETE, dark |
| admin console | **`videomk-admin-prod` missing** | `videomk-admin-qa` |

`prod_preflight.py --mode post` today: 36 pass, 2 warn, 2 FAIL (admin console missing; "customer user pool found" is a false FAIL, the pool exists). `--mode pre`: 25 pass, 9 warn, 1 FAIL (SES production access). Certificates for backend (eu-west-1), login and share (us-east-1) all ISSUED. Bedrock Sonnet 5.5 and Haiku 5.5 quotas 6M and 10M tokens a minute. Lambda concurrency limit 1000 (647 unreserved).

CloudFormation termination protection is off on both main stacks; resource-level protection is on in prod (1.10).

### 1.2 Function configuration, prod against qa [measured]

Environment variables, memory, timeout and architecture of the prod functions were compared with their QA twins. Memory, timeout, architecture and every feature flag match (render concurrency 32, languages, whiteboard, presenters, vector scenes, forced watermark, ARM, recovery, first-video policy). Differences:

| Difference | prod | qa | Verdict |
|---|---|---|---|
| `ALLOW_UNLIMITED_ACCOUNTS` | 0 | 1 | intended |
| `PLANS_REQUIRE_DEVICE_PROOF_DEFAULT` | 1 | 0 | intended; knob `require_device_proof` is false on prod, so no proof is demanded |
| `METRIC_STAGE`, pool ids, function and workflow names | stage scoped | unscoped | intended |
| `REPORT_ENABLED` on `-share`, `-share-watch`; `-share-report` function and `/report` route | **absent** | present | **UNINTENDED**: no "Report this video" on public share pages (Apple 1.2, Play UGC). The share stack was deployed without `-c shareFeedbackTable=<FeedbackTableName>` [code share_stack.py:116-131] |
| `device_api` function | exists | none | intended (deviceProof=1; unused until clients send proof) |
| `FEEDBACK_FROM` on `feedback_digest` | hello@videomk.com | empty | intended (needs SES, see blocker 1) |

### 1.3 Runtime knobs (`/videomk/<stage>/plans/config`) [measured]

Prod has: pricing v2, credit_scale 10, 4K 6x / 60 a minute, 10 and 12 credits a minute, ledger on, usage API on, enforce on, **welcome_credits 30, free_weekly_credits 30, free_daily_budget_credits 150, first_video_daily_budget 200**, require_device_proof false, cost_per_credit_usd 0.015, stock pools. The requested free-credit settings are all present and correct. Context `freeCreditsAlarm` is 150.

| Knob | prod | qa | Verdict |
|---|---|---|---|
| `cartoon_layout` | absent (v1) | v2 | unintended?: new cartoon videos on prod use the old layout; owner chose layout A (v2) |
| `experimental_refund_on` | absent (off) | true | **UNINTENDED**: the published terms promise one goodwill refund for an experimental video; turn on or change the text |
| `media_analysis_mode` | absent (eager) | lazy | unintended: R285 lazy analysis is what was tested |
| `vidup_global_daily_usd` | absent (default 5) | 25 | plan said 10; preflight warns; set on purpose |
| `video_clips_per_day_pro/max` | absent (100/500 defaults) | 100/500 | same values, intended |
| `eta_cal`, `prompt_tap_*`, `dub_enabled`, `free_web` | absent | set | intended; copying `eta_cal` gives calibrated time estimates on day one (optional) |
| `purchases_*_on`, `pay_api_base` | absent (off) | absent | intended: payments dark |
| `ai_consent_required` | absent (off) | absent (off) | decide, see 2.5 |

Clip kill switches live in a separate parameter. `/videomk/qa/clips/config` = image_enabled true, object_enabled true; **`/videomk/prod/clips/config` does not exist**, and both default to false [code clip_config.py:56,69], so on prod AI image clips and object cut-outs are OFF. They cost money; "same as QA" means set both true with `scripts/clips_admin.py config set --stage prod`. Plan-config changes on prod can be blocked by the auto-mode classifier unless the owner says them in plain words (memory).

### 1.4 Cognito [measured]

| | prod `eu-west-1_aMcJ8a2Rm` | qa `eu-west-1_NiWZ6eHoo` |
|---|---|---|
| Users | **0** | 38 (7 `@videomk.test`, 26 external Google sign-ins, 5 others) |
| Deletion protection | ACTIVE | inactive |
| E-mail | SES, From `VideoMK <no-reply@videomk.com>`, reply-to hello@, identity videomk.com | `COGNITO_DEFAULT` |
| Hosted domain | default `videomk-prod-225438.auth.eu-west-1.amazoncognito.com`, **no custom domain yet** | default |
| Pre sign-up trigger | `videomk-prod-auth_presignup` | `auth_presignup` |
| Web client `3cso41rg3c5sdsmirgis0e13a1` | callback `https://app.videomk.com/auth/callback`, logout `https://app.videomk.com/`, no localhost, code flow, scopes email openid profile, IdPs COGNITO + Google + SignInWithApple, no secret | same plus localhost |
| Mobile client `4hckfrknlafnljjl5keojcmv3c` | callback `com.videomk.app://auth/callback`, logout `com.videomk.app://auth/signout`, same IdPs | same scheme |
| Identity providers | Google, SignInWithApple | present |

Issues:
- **Web CSP vs Cognito domain** [code app_site_stack.py:47]: the app's `connect-src` allows `login.videomk.com` and the QA default domain, **not** the prod default domain. The web app on prod must use `login.videomk.com`, so the custom-domain step (2.4 D) is required for web.
- **Google and Apple consoles [unknown, OWNER]**: I cannot read them. Both need the prod return address added (keep QA's): Google redirect `https://login.videomk.com/oauth2/idpresponse` and origin `https://login.videomk.com`; Apple Services ID domain `login.videomk.com` and return URL `https://login.videomk.com/oauth2/idpresponse`. A smoke test on the default domain needs `https://videomk-prod-225438.auth.eu-west-1.amazoncognito.com/oauth2/idpresponse` too.
- **Smoke flag**: both prod clients carry `ALLOW_ADMIN_USER_PASSWORD_AUTH` (the `SMOKE_AUTH` switch). It is server-side only (needs AWS credentials) but prod should end with it off: redeploy `main2` without `SMOKE_AUTH` after the smoke. QA's mobile client has it by design. [measured, code]

### 1.5 SES [measured, docs]

- eu-west-1: `ProductionAccessEnabled=false`, sending enabled, enforcement HEALTHY, quota **200 a day, 1 a second**, 0 sent in 24 h. Review **DENIED**, case 179611459600770. The stored request already states: transactional, website videomk.com, operator Agilegency Ltd, mail only to people who created an account (Cognito verification and reset codes, video-ready notices, receipts, deletion confirmations, forwarded replies to hello@), low volume, account-level suppression, monitoring.
- Identities: `videomk.com` verified, **DKIM SUCCESS**; `chris@plorer.ai` verified (the only verified recipient); `mail.plorer.net` (another project). **`chris@agilegency.com` is not verified**, so the daily feedback digest to it is rejected in the sandbox.
- Suppression: account level, BOUNCE and COMPLAINT. **No videomk configuration set** (only another project's) and **no SNS bounce/complaint topic**; the plan lists this as not built.
- Sandbox rules [docs request-production-access]: verified addresses or domains or the mailbox simulator only, 200 per 24 h, 1 per second; AWS first answer within 96 hours; details cannot be edited while a review is pending; `aws sesv2 put-account-details` is a documented way to request.
- What breaks [docs, Cognito email page]: with the SES configuration "you must move your AWS account out of the sandbox before Amazon Cognito can email your users"; in the sandbox Cognito "can't send messages to your users' email addresses". So **every e-mail+password sign-up confirmation, resend and forgot-password for a real person fails**. Google and Apple sign-in keep working. Also affected: the feedback digest and any SES mail.
- Old account (464863885161): SES production access granted (memory); not re-checked (outside the allowed profile).

### 1.6 Payments [measured, code]

- **No `videomk-prod-pay` stack.** QA has `videomk-qa-pay`, deployed dark 30 Nov.
- **No payment secrets on either stage.** Secrets present: `/videomk/apple_private_key`, `/videomk/google_oauth_client_secret` (social sign-in), `videomk/prod/deletion_key`, `videomk/qa/deletion_key`, and another project's. Expected payment names [code pay_stack.py]: `videomk/prod/pay/stripe` (secret_key, webhook_secret), `videomk/prod/pay/google`, `videomk/prod/pay/apple`. None exists.
- So: **no Stripe webhook endpoint, no live or test key, no Stripe products or prices, no Play Billing or App Store subscription verified end to end, on any stage.** Intended ids [PAYMENTS_DESIGN]: Apple `com.videomk.app.pro.monthly|yearly`, `com.videomk.app.max.monthly|yearly`; Google subscriptions `videomk_pro`, `videomk_max` with base plans `monthly`, `yearly`; Stripe lookup keys `pro_monthly`, `pro_yearly`, `max_monthly`, `max_yearly`. Prices: Pro USD 20 / 200 a year, Max USD 100 / 1000 a year; Pro 30 credits and Max 200 credits a month (shown x10: 300 and 2000) per the 1 Dec margin rule. The older design text still lists 300 / 2000; same numbers at scale 10, but check store and Stripe product texts say it consistently.
- All three purchase switches are off or absent: no buy button, `can_upgrade: false`. Consistent with the published terms.
- Gates before any charge (checklist section 3): sandbox scenarios per channel on QA, owner steps A1 to A18 (seller entity, Apple Paid Apps agreement and tax, Google payments profile and Cloud project, Stripe activation and restricted keys, lawyer read). None is evidenced done.

### 1.7 WAF, guard, alarms, budgets, alert recipients [measured]

- WAF: regional ACL `videomk-prod-guard-api` on the prod API. CloudTrail `videomk-prod-guard-trail` (multi-region, log validation). QA has neither (intended).
- Alarms `videomk-prod-*`: 25, all OK. **Only the 5 guard alarms (API 5xx, GenerateFailed, LambdaConcurrency, LambdaThrottles, LedgerTxFailed) have an action.** The other 20 (account deletion, long video, digest, plans free-credit/cost/dictation, vidup, clips-obs) have none; the plan routes them through a rule in the undeployed admin stack. **UNINTENDED.**
- Topic `videomk-prod-guard-alerts`: **1 subscription, `hello@videomk.com`, PendingConfirmation, 0 confirmed.** `chris@agilegency.com` is not subscribed (it is only the digest recipient). hello@ is received by the old account's forwarder, so the confirmation sits in the support mailbox. Nothing alerts today.
- Budgets: `videomk-prod-guard-monthly` USD 400, filter tag `user:stage$prod`, actual 0.0, notifications 50/80/100 percent actual and 100 forecast, **subscriber is the same unconfirmed topic**. Actual 0.0 although prod has run smoke videos suggests cost allocation tags are not active (access to read them denied) [unknown, OWNER]. `videomk-qa-monthly` USD 60 has **no filter**: it counts the whole account including prod and will fire early.

### 1.8 Secrets and parameters (names only) [measured]

Present, shared: SSM `apple_key_id`, `apple_services_id`, `apple_team_id`, `google_oauth_client_id`, `catalog_demand_salt`, `feedback_email_to`, `openai_api_key`, `pixabay_api_key`, `tavily_api_key`, `unsplash_access_key`; Secrets Manager `/videomk/apple_private_key`, `/videomk/google_oauth_client_secret`. Prod: SSM `/videomk/prod/alert_email`, `/videomk/prod/plans/config`; Secret `videomk/prod/deletion_key`. Absent: `/videomk/prod/clips/config`, `videomk/prod/devicecheck`, `videomk/prod/play_integrity` (device proof stays off), `pexels_api_key` (optional), all `.../pay/*`.

### 1.9 Content in the prod buckets [measured]

| What | prod | qa | Verdict |
|---|---|---|---|
| Music library `music/` | 63 files, 150,536,317 bytes | identical | OK |
| Image catalog table | **0 items** | 121 items (2,645 files, 206 MB) | **UNINTENDED**: `imageCatalog=1`, so the director finds nothing and falls back to stock photos |
| Animated backgrounds `backgrounds/loops/` | **missing** | 13 objects, 223 MB | **UNINTENDED**: `BG_LOOPS=1`; with no index the engine offers no loops (`bg_loops.load_index` returns an empty list) |
| Vector scenes, whiteboard drawings, presenters | in function code | | OK (flags match) |
| `watermark/` | empty | 2 objects | OK: per-user custom marks; default mark ships in code |
| Transcribe vocabularies | one shared set, same account and region: `vmk-de-DE-7aa42925`, `vmk-en-GB-c37e6064`, `vmk-en-US-c37e6064`, `vmk-es-ES-639bf1bb`, `vmk-es-US-639bf1bb`, `vmk-fr-FR-639bf1bb`, `vmk-it-IT-639bf1bb`, `vmk-nl-NL-639bf1bb`, `vmk-pt-BR-639bf1bb`, all READY | | OK (no pl or fi on either stage) |
| S3 Vectors indexes | not checkable: installed AWS CLI has no `s3vectors` command [unknown] | | check with a newer CLI |

Tools: `scripts/catalog_promote.py` (catalog), `aws s3 sync` for `backgrounds/loops/` (same account). Both write to prod.

### 1.10 Logs, backups, protection [measured]

- Log retention: all prod function log groups have 14 or 30 days except the CDK `BucketNotificationsHandler` helper; step functions 30.
- DynamoDB: 15 prod tables, **deletion protection on for all**. PITR ON for videos, wallet, entitlements, flags, media, feedback, intake safety, catalog, share links; **OFF** for deletion log, usage, free-claims, image-catalog demand, `lv-jobs`, `lvd-jobs`. Consider PITR on usage and free-claims.
- No autoDelete custom resources. Object Lock audit bucket belongs to the undeployed admin stack.
- Leftovers in prod from smoke runs: videos 3, deletion log 4, free-claims 3, usage 8; no Cognito users. Clear or accept before launch so the free-claim counters start clean (OWNER).

### 1.11 The 11 test accounts

On **QA only** (10,000,000 credits, plan Max to 2036, unlimited flag off). Prod has 0 users and ignores the unlimited flag. For reviewers and the owner's own paid-path tests create normal prod accounts and use `wallet_admin.py give|plan --stage prod` (asks you to type `prod`, CloudTrail-logged). The Apple reviewer account must exist on prod with real credits before submission (checklist E1).

## 2. The switch runbook

Commands run from `backend/` of a clean checkout at the deploy commit, profile `qa`; deploy scripts refuse any other account. Each step has a checkpoint and a rollback.

### 2.1 What points where today [measured]

| Name | Now | Target |
|---|---|---|
| `backend.videomk.com` | A alias to the OLD account's API Gateway domain, us-west-2 | QA-account regional custom domain `ApiDomainTarget` = `d-gu41qaddfk.execute-api.eu-west-1.amazonaws.com` (AVAILABLE, certificate ISSUED, base path `/` mapped to API `4a7hmr33ek` stage `prod`) |
| `login.videomk.com` | CloudFront of the OLD Cognito pool (us-west-2, 5 users) | new pool custom domain (CloudFront), certificate ISSUED in us-east-1 |
| `app.videomk.com` | CloudFront in the OLD account 464863885161 (web app built against QA) | same site rebuilt against prod; stays in the old account (`videomk-app-site`) |
| `videomk.com`, `www` | CloudFront, old account (marketing, legal pages) | unchanged |
| `share.videomk.com` | no record | optional CNAME to the prod share CloudFront `d3eq9ys8v6tf64.cloudfront.net`; the share stack has no alias yet (needs a redeploy with `SHARE_CERT_ARN`, `SHARE_HOST`; certificate ISSUED) |
| `api.videomk.com` | no record (held by another account per DEPLOY.md) | unused |
| MX / SPF / DMARC | MX inbound-smtp us-east-1 (old account forwarder), SPF `include:amazonses.com ~all`, DMARC `p=none` | unchanged |
| DNS zone | Route 53 `Z07620702J1XHOWB4O7NZ` in the OLD account (profile `default`) | unchanged |

Phones today use the QA execute-api URL `https://rj1uhfqld0.execute-api.eu-west-1.amazonaws.com/prod` and the QA Cognito default domain: **a DNS change does not move them.**

### 2.2 How each client chooses its backend [code]

| Client | Where | Server-only? |
|---|---|---|
| Android | `mobile/android/app/build.gradle.kts`: release reads `-PvmkProdApiBase`, `-PvmkProdAuthDomain`, `-PvmkProdClientId`, `-PvmkProdShareApiBase`; `-PvmkReleaseBackend=qa` builds against QA; debug is always QA; Google button on, Apple needs `-PvmkAuthApple=true`; redirect `com.videomk.app://auth/callback` fixed | **No: new build** |
| iPhone | `mobile/ios/project.yml` Release: `VMK_API_BASE`, `VMK_AUTH_DOMAIN`, `VMK_CLIENT_ID`, `VMK_SHARE_API_BASE` into Info.plist `VMKApiBase`, `VMKAuthDomain`, `VMKClientID`; `testflight.sh --prod` | **No: new build** (empty value shows "Not configured") |
| Web | Astro variables `PUBLIC_API_BASE`, `PUBLIC_AUTH_DOMAIN`, `PUBLIC_COGNITO_CLIENT_ID`, `PUBLIC_SHARE_API_BASE`, `PUBLIC_AUTH_GOOGLE=1`, `PUBLIC_AUTH_APPLE=1`; `backend/scripts/site.sh app` (profile `default`) | **No: rebuild and redeploy the static site** |
| Addresses of vidup, share, long video, pay | returned by `capabilities` per stage | server-only |
| Remote config to move apps | none | |

So the first prod apps must carry `https://backend.videomk.com`, `https://login.videomk.com` and mobile client `4hckfrknlafnljjl5keojcmv3c`. Since the names are ours, any later backend move is a DNS change, not an app release.

### 2.3 Values to use (none is a secret)

API `https://backend.videomk.com`; auth `https://login.videomk.com`; web client `3cso41rg3c5sdsmirgis0e13a1`; mobile client `4hckfrknlafnljjl5keojcmv3c`; share API = `ShareApiUrl` output of `videomk-prod-share` (today `https://guj450121i.execute-api.eu-west-1.amazonaws.com`; re-read at build time).

### 2.4 Steps, in order

DNS edits use the lead's `default` profile (old account), TTL 300.

**A. Fix blockers that need no downtime**
1. Alerts: confirm the SNS mail sent to `hello@videomk.com`; add `chris@agilegency.com` (`aws sns subscribe --topic-arn <videomk-prod-guard-alerts ARN> --protocol email --notification-endpoint chris@agilegency.com`, then confirm). Rollback: `sns unsubscribe`.
2. Alarm actions: deploy the admin stack (`scripts/deploy_prod.sh admin deploy`, then `ADMIN_HOST=<ConsoleHost> ... admin2 deploy`, first admin per docs/ADMIN_RUNBOOK.md) or ship a small change attaching the topic to the other 20 alarms. Rollback: previous commit, same step.
3. Mail path: blocker 1 in section 3.
4. Settings, owner says them in plain words: `plans_admin.py config set experimental_refund_on true --stage prod` (or edit the terms), `cartoon_layout v2`, `media_analysis_mode lazy`, `vidup_global_daily_usd 10`; `clips_admin.py config set image_enabled true` and `object_enabled true --stage prod` if wanted; read back with `config show`. Rollback: set the previous value.
5. Content: sync `backgrounds/loops/` into `s3://videomk-prod-552357225438/backgrounds/loops/`; run `catalog_promote.py` for the image catalog; check S3 Vectors indexes with a current CLI. Rollback: delete the copied prefix; catalog rows are additive.
6. Share report route: `deploy_prod.sh share deploy` with `-c shareFeedbackTable=<FeedbackTableName output of videomk-prod>` (add `SHARE_CERT_ARN` and `SHARE_HOST=share.videomk.com` now if wanted). Rollback: previous commit, same step.

**B. Smoke on the default domain (no customer impact)**
7. `python scripts/prod_preflight.py --mode pre --old-profile default`.
8. `python scripts/prod_smoke.py --stage prod --dry` (USD 0), then `python scripts/prod_smoke.py --stage prod` (one 30 s video, cap USD 0.50, one cancelled at once, account delete). Needs the smoke flag, which is on today; Google/Apple redirect for the default domain is not needed for this test (e-mail path). Rollback: the smoke deletes its own user.
9. Pre-test the API custom domain with no DNS change and no write: `curl -s -o /dev/null -w "%{http_code}\n" --resolve backend.videomk.com:443:$(dig +short d-gu41qaddfk.execute-api.eu-west-1.amazonaws.com | head -1) https://backend.videomk.com/capabilities` (401 or 403 is right; TLS error or 404 is not).
10. Close the smoke flag at step 13 (the `main2` deploy without `SMOKE_AUTH`); verify with `prod_preflight.py --mode post`.

**C. Owner consoles ("add, do not replace")**
11. OWNER: Google OAuth client and Apple Services ID entries for `login.videomk.com` (1.4). Rollback: remove the added entries.

**D. Cut-over (login first, then backend)**
12. Old account: `aws cognito-idp delete-user-pool-domain --profile default --region us-west-2 --user-pool-id us-west-2_6tlFjB71A --domain login.videomk.com` (frees the CloudFront alias; nobody signs in there).
13. `API_CERT_ARN=<arn> AUTH_CERT_ARN=<arn> scripts/deploy_prod.sh main2 deploy` (no `SMOKE_AUTH`): custom domain on the pool, about 15 minutes. Checkpoint: UPDATE_COMPLETE; `describe-user-pool` shows `CustomDomain` `login.videomk.com`. Rollback: redeploy the previous commit without `AUTH_CERT_ARN`.
14. Route 53 (old account): UPSERT `login.videomk.com` A alias (CloudFront hosted zone `Z2FDTNDATAQYW2`) to the stack output `AuthDomainTarget`. Check `https://login.videomk.com/login?client_id=3cso41rg3c5sdsmirgis0e13a1&response_type=code&redirect_uri=https://app.videomk.com/auth/callback` returns 200. Rollback: UPSERT back to `dbpdzgyue79en.cloudfront.net` (only works if the old domain still exists; nothing depends on it).
15. Route 53, ONE change batch: DELETE the A alias of `backend.videomk.com` (old us-west-2 domain) and CREATE a CNAME to `d-gu41qaddfk.execute-api.eu-west-1.amazonaws.com`. Check `curl -s -o /dev/null -w "%{http_code}" https://backend.videomk.com/capabilities` (401 or 403). Rollback: the reverse batch; but the old backend cannot make videos, so for the API the real rollback is 2.8.
16. Optional: `share.videomk.com` CNAME to the share CloudFront host (needs step 6 with the alias).
17. Web: build with the 2.3 values and run `scripts/site.sh app` (profile `default`). Keep the QA-pointing build command from docs/WEB_LIVE_2026-12-01.md for rollback. Check Google sign-in, e-mail sign-up (after blocker 1), create, share link and its Report page, delete account. Rollback: redeploy the QA-pointing build (CSP keeps both auth hosts).
18. Free-credit settings are already live (welcome 30, weekly 30, cap 150, first video 200); nothing to do.

**E. Apps**
19. Android: `./gradlew bundleRelease -PvmkBuildNumber=<next> -PvmkProdApiBase=https://backend.videomk.com -PvmkProdAuthDomain=https://login.videomk.com -PvmkProdClientId=4hckfrknlafnljjl5keojcmv3c -PvmkProdShareApiBase=<ShareApiUrl>` (version code is one counter across tracks). Test on a real phone against prod, internal track, then Production with staged rollout (about 20 percent), per ANDROID_RELEASE sections 8 and 9. QA-backed builds stay on internal testing only.
20. iPhone: `VMK_API_BASE=https://backend.videomk.com VMK_AUTH_DOMAIN=https://login.videomk.com VMK_CLIENT_ID=4hckfrknlafnljjl5keojcmv3c mobile/ios/scripts/testflight.sh --prod`; write PROD in the build notes; only `--prod` builds go to the App Store. One mobile build at a time on the 16 GB Mac.

### 2.5 Store review implications

- **Play:** production release needs the app-content declarations (Data safety redone per audit E12: audio for dictation, precise location, two foreground services with a demo video; content rating; ads; app-access instructions with a reviewer account), the in-app report path (built R269, screen check left), the account-deletion URL (live), and for purchases the Billing library (9.1.0 built) plus products after the first Billing-enabled build. With purchases dark the listing simply has none. ANDROID_RELEASE says a new personal account needs a 12-tester, 14-day closed test; memory says this is a business account so production can be requested directly: **OWNER confirms in the Console** [unknown]. Review time for a production release is not stated in what I read.
- **App Store:** the 30 Nov audit said "not submittable". Per the checklist E6, E7, E8, E10 are done and E3, E4, E5 built. **Open: E1** (prod live, release build on it, reviewer account with credits), **E2** (Sign in with Apple live on prod or email-only client; prod has the Apple provider, needs step 11), E11 (age rating, privacy label, review notes). E9 applies only when purchases ship; if a plan or credits screen shows a buy path it must be StoreKit only. Review takes days: plan iPhone for day +3 to +7.
- **Both:** turn `ai_consent_required` on only when every client in use has the consent sheet (new prod builds do, QA builds from before 1 Dec do not); for a prod that only ever sees new builds, switch it on at launch (Apple 5.1.2).

### 2.6 Data migration

None needed. Prod has no users. QA data stays on QA: 38 pool users, 350 videos, the library and the 11 test accounts. User ids differ in the new pool, so nothing can move. **OWNER: confirm no tester or friend needs content on prod.** QA builds on testers' phones keep pointing at QA.

### 2.7 First 24 hours

First 2 hours every 15 minutes, then hourly: `videomk/prod/Plans` FreeCreditsSpent against 150 a day; `videomk/prod/Cost` hard stops; Ledger `LedgerTxFailed` (must be 0); Lambda ConcurrentExecutions (limit 1000, shared with QA); WAF blocked requests (carrier-IP bursts mean the rate limit is too low: `-c wafRateLimit`, redeploy guard); Bedrock throttles in engine logs; `GenerateFailed`, `Api5xx` alarms and the `GenerateEndedBadly` rule; SES bounce rate (target below 2 percent, review at 5, pause risk at 10) and complaint rate (target below 0.1 percent, review at 0.1, pause risk at 0.5) [docs sending-review FAQ]; Cognito unconfirmed users (a rising number means mail is failing); the feedback digest next morning; spend against the USD 400 budget. No QA load tests. Name a person on call.

### 2.8 Rollback of the whole switch

Web: redeploy the QA-pointing build. Apps: halt the staged rollout; existing builds still point at QA, untouched. DNS: reverse batches of steps 14 and 15. Server: previous-commit redeploy per step; data stores are protected, a failed update never drops data. Kill switches: console `stop_*`, `plans_admin.py config set free_daily_budget_credits 0 --stage prod`. Data: PITR restore into a new table (35 days) where PITR is on (not usage or free-claims).

### 2.9 Order and the minimal path

Today (about half a day of lead time, if the owner answers section 4 items 1 to 3 and 5): section A, then B, C, D, then web (step 17). Free-only launch on web, Google/Apple sign-in, e-mail sign-up on the Cognito default fallback or SES, whichever is working.
Tomorrow: Android production build and staged rollout; iPhone build to TestFlight and, after E1, E2 and E11, to App Store review.

### 2.10 Smoke list

`prod_smoke.py --dry` and the live run (sign-in, capabilities show pricing v2 and credit scale 10, quote, one 30 s video under USD 0.50, one cancel with refund, account delete); `prod_preflight.py --mode post` green except the admin-console line until it exists; `curl` of `capabilities` on `backend.videomk.com` (401 or 403); hosted login 200; Google sign-in on web; a share link and its Report page; delete the throwaway account. I did not run the smoke (it writes to prod) and `test-evidence/` has no record of a prod smoke, so run it.

### 2.11 Go / no-go checklist (OWNER marks the owner-only items)

| # | Item | Who | State |
|---|---|---|---|
| 1 | Alerts confirmed on both addresses; all 25 alarms have an action | OWNER clicks confirmation | no |
| 2 | Mail path chosen and working: an outside address receives a sign-up code | OWNER decides | no |
| 3 | Google and Apple entries for `login.videomk.com` | **OWNER** | unknown |
| 4 | Cost allocation tags `project`, `stage` active; budget amount confirmed | **OWNER** | probably not |
| 5 | Share report route deployed | lead | no |
| 6 | Image catalog and loops copied; knob values decided | lead, OWNER says yes | no |
| 7 | Smoke dry and live pass; smoke flag closed | lead | not run |
| 8 | Cut-over D done: hosted login 200, API 401/403 | lead | no |
| 9 | Web rebuilt on prod; one full pass by the owner on his own account | **OWNER** | no |
| 10 | Prod smoke leftovers cleared or accepted | **OWNER** | |
| 11 | Lawyer read of terms, privacy, refund before the first charge (not needed for free-only) | **OWNER** | open |
| 12 | Play: declarations, production access, reviewer account | **OWNER** | partly |
| 13 | App Store: E1, E2, E11, privacy label, review notes, press submit | **OWNER** | open |
| 14 | Payments: A1 to A18 and sandbox passes per channel (charging switch only) | **OWNER** + lead | not started on prod |
| 15 | Support inbox watched; reply templates | **OWNER** | |

## 3. Blockers, ranked

### 1. SES production access (breaks e-mail sign-up for real users)

Facts [measured]: sandbox, 200 a day, verified recipients only; request DENIED (case 179611459600770); console login of 552357225438 lost; the CLI user `local-deployment` works; `aws support describe-cases` is refused (needs a paid support plan), so the case history and AWS's reason cannot be read from the CLI.

Options:

- **(a) Resubmit with the CLI.** `aws sesv2 put-account-details --production-access-enabled --mail-type TRANSACTIONAL --website-url https://videomk.com --additional-contact-email-addresses hello@videomk.com,chris@agilegency.com --contact-language EN --use-case-description "<text>"`. [docs] This is a documented way to request; AWS first answers within 96 hours; details cannot be edited while a review is pending. [unknown] Whether a request already DENIED can be resubmitted through this call, and whether a second denial is final: the pages I fetched do not say. The SES sending-review FAQ says that after a refused review "in some cases, you'll be able to submit another request if you're able to demonstrate that you resolved the issue" and that replies go through the Support Center (console). Trying costs nothing; it is a write on the production account, so the owner or lead runs it (I did not). Strengthen the text with true statements only: `videomk.com` verified with DKIM SUCCESS; account-level suppression on BOUNCE and COMPLAINT is on; mail is Cognito verification and reset codes to addresses people typed at sign-up, plus account notices; SPF `include:amazonses.com` and a DMARC record exist; unconfirmed accounts are removed after 7 days; volume estimate and monitoring. **Create what the text promises first**: an SES configuration set with SNS bounce and complaint events to a topic with a confirmed subscriber, CloudWatch alarms on `Reputation.BounceRate` and `Reputation.ComplaintRate`, and the configuration set set on the pool. Do not claim these until deployed.
- **(b) Recover console access.** [unknown] I cannot see the root e-mail or its recovery state. Standard AWS root recovery is a password reset sent to the root e-mail address, which works if the owner can still read that mailbox (general AWS practice, not fetched today). With the console the owner can answer case 179611459600770 in the Support Center, the documented way to ask AWS to reconsider [docs]. Do it in parallel with (a): free, and it shows the case history.
- **(c) Fall back / old account's SES.**
  - Cognito default e-mail [docs]: limited per day per pool ("for typical production environments the default email limit is below the required delivery volume"); the exact number is on the Cognito quotas page, which I did not fetch; the owner's brief and the plan say 50 a day. No sandbox step applies ("Omit this step if you are using the default Cognito email configuration"). From `no-reply@verificationemail.com`, or a verified address of ours plus a sending-authorization policy. Switching is a stack change (unset `userPoolSesFrom`) with 0 users to disturb; QA runs this way today.
  - **The old account's SES cannot be used by the pool in this account.** [docs, Cognito email settings] "You can't share the resources that you create in these steps across AWS accounts. For example, you can't configure a user pool in one account, and then use it with an Amazon SES email address in a different account." SES cross-account sending authorization [docs] lets a delegate account send from an identity another account owns, but that is for SES API callers; the Cognito page says the pool-to-SES link is same-account. So "send via the old account's SES with cross-account authorization" is **not supported for Cognito's built-in e-mail**. The same page notes the sandbox rule applies to "your AWS account"; which account's sandbox governs a delegate sender is [unknown].
  - What is supported [docs, custom e-mail sender trigger]: Cognito calls our Lambda with an encrypted code (KMS key and the AWS Encryption SDK to decrypt) instead of sending, and the Lambda may call SES "across AWS Regions" or hand the message to a third-party SMTP relay. The page does not say the Lambda may call SES in another account [unknown], though an ordinary SES API call from an assumed role would be normal AWS behaviour. Effort about one day (KMS key, Lambda, trigger, tests), changes the pool's Lambda configuration.
- **(d) Move production to the old account (464863885161, us-west-2): reject.** It has Bedrock quotas 0 for Claude 5.x (requests auto-closed), a 3008 MB Lambda cap and holds only the DNS zone and sites; rebuilding 8 stacks and 496 resources there would leave video generation broken. Cost: days.

**Recommendation:** do (a) and (b) today in parallel, and **launch on the fallback in (c): switch the prod pool to Cognito default mail now**, so no sign-up dies while SES is pending, with Google and Apple sign-in prominent on the sign-in screen and the daily cap watched. Move back to SES the day access is granted (one stack change). If the cap bites before approval, build the custom e-mail sender (c, last bullet). Do not do (d).

### 2. Alerts and cost guard deliver nothing
See 1.7. Confirm the subscription, add `chris@agilegency.com`, attach the topic to the 20 alarms (or deploy the admin stack), activate cost tags, give the QA budget a filter.

### 3. Apps and web still point at QA
Section 2.2. Needs the 2.3 values, the DNS and domain steps and new builds. Web is the fastest.

### 4. Parity gaps
Share report route (store rule), image catalog empty, loops missing, cartoon v2, experimental refund (terms promise it), clip switches, lazy media analysis, `vidup_global_daily_usd` (1.2, 1.3, 1.9).

### 5. Other things that would break or hurt real sign-ups on day one
1. Web CSP allows only `login.videomk.com` as the prod auth host, so the custom Cognito domain is mandatory for web.
2. Google and Apple consoles not updated: social sign-in on prod fails with a redirect mismatch until step 11 [unknown state].
3. Feedback digest to `chris@agilegency.com` is rejected by the sandbox (address not verified): verify it (one click) or send to `chris@plorer.ai`.
4. `hello@videomk.com` is both alert address and support address; the pending SNS confirmation sits in the support mailbox.
5. Smoke leftovers in prod tables and the smoke flag on both clients.
6. Privacy text and region: the legal facts file says Ireland after prod is live (LEGAL_SIGNOFF P6); check `https://videomk.com/privacy` matches before release.
7. No Apple or Play reviewer account on prod.
8. QA budget USD 60 without a filter will alarm early.
9. Concurrency: 1000 limit, 647 unreserved; each video up to 32; fine for launch.
10. PITR off on usage and free-claims tables.
11. S3 Vectors indexes unverified (CLI too old).
12. Plan credit wording: store, Stripe and web plan pages must agree with Pro 30 / Max 200 credits (shown x10) from the margin rule.

## 4. Owner-only actions

1. Say yes to resubmitting SES (a) and try root password recovery (b) for account 552357225438; and say "go with Cognito default mail until approved".
2. Click the SNS confirmation sent to hello@videomk.com; confirm chris@agilegency.com as second alert address.
3. Add the `login.videomk.com` entries to the Google OAuth client and the Apple Services ID.
4. Billing console: activate cost allocation tags `project` and `stage`; confirm the USD 400 budget.
5. Say in plain words which knobs to set on prod: cartoon v2, experimental refund, lazy media analysis, clip image and object generation, `vidup_global_daily_usd` 10.
6. Clear or keep the prod smoke leftovers; confirm no tester needs data from QA.
7. A full pass on a phone and the web on his own account after the cut-over.
8. Play Console: declarations, production access, reviewer account. App Store Connect: E1, E2, E11, privacy label, review notes, press submit.
9. For charging, later: Stripe, Apple and Google steps A1 to A18 and a lawyer read.

## 5. Risks

- E-mail sign-up on the Cognito default cap can fail to serve a spike; Google and Apple sign-in are the relief valve. A second SES denial leaves only the custom sender route.
- The login domain moves by deleting the old domain first: about 20 to 30 minutes with no sign-in on `login.videomk.com`.
- One account, two stages: QA load can eat Bedrock, Lambda and Transcribe quotas customers need.
- Day-one cost is bounded by `free_daily_budget_credits` 150 (about USD 2.25 a day), `first_video_daily_budget` 200, per-video hard caps, the USD 400 budget and the alarms, but the alarms deliver nothing until blocker 2 is fixed.
- The auto-mode classifier can block `plans_admin` changes on prod unless the owner says them explicitly.
- iPhone cannot go live today (App Store review).
- This audit is a snapshot at about 17:30 UTC on a day when both stages were deploying.

## 6. Method

AWS CLI reads only (CloudFormation, Cognito, SES, SNS, CloudWatch, WAFv2, Budgets, ACM, API Gateway, CloudFront, DynamoDB, S3 listings, Lambda configuration, Logs, SSM names plus the two non-secret config values, Secrets Manager names, Transcribe, Service Quotas); `prod_preflight.py` (read-only by test); `dig` and `curl` on public names; repository reads at `e20c93d8`; AWS documentation pages: Cognito email settings, SES request-production-access, SES sending authorization, Cognito custom e-mail sender trigger, SES sending-review FAQ. No secret value was read or written.
