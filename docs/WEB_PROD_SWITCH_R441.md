# Web app switched to production (R441, 3 December 2026)

Owner approval: "GO" on the production web switch with the Apple button, 3 Dec 2026. The lead confirmed after the publish: keep the prod-pointing build, no rollback.

app.videomk.com now talks to the prod stage (`backend.videomk.com`, `login.videomk.com`), with the Google, Apple and email sign-in buttons. Before this it was built against QA (docs/WEB_LIVE_2026-12-01.md). Only files changed: `cdk diff` of `videomk-app-site` showed only the three bucket-deployment resources, and the existing CSP already allows both hosts. The marketing site videomk.com was not touched. USD 0 live spend: no video, no model, render or speech call, no prod knob changed.

Labels: **[measured]** an answer from a tool, **[code]** read in the repo.

## 1. What was built and published

| | |
|---|---|
| Built from | `main` at `cbda47cd` (worktree branch `worktree-agent-aa65a73a8e3b9d563`, no code change) |
| Command | `backend/scripts/site.sh app` from `backend/` (profile `default`, account 464863885161, us-east-1), after a `cdk diff` check |
| Published | 3 Dec 2026 about 16:27 UTC (`/signin` last-modified 16:27:51 GMT); CloudFront `E2PEGI20IYCMSO` invalidation `I4BY25CRL0EZ0AU27UKGWYH1S2` `/*`, Completed |
| Bucket | `videomk-app-site-bucket83908e77-nbxnd4c8l2rf`; 81 files in the new build; all 81 compared byte-identical with the bucket after the deploy |

Build values (all public by design, none secret):

| Variable | Value |
|---|---|
| `PUBLIC_API_BASE` | `https://backend.videomk.com` |
| `PUBLIC_AUTH_DOMAIN` | `https://login.videomk.com` |
| `PUBLIC_COGNITO_CLIENT_ID` | `3cso41rg3c5sdsmirgis0e13a1` (prod web client, callback `https://app.videomk.com/auth/callback`) |
| `PUBLIC_AUTH_GOOGLE` / `PUBLIC_AUTH_APPLE` | `1` / `1` |
| `PUBLIC_SITE_URL` / `PUBLIC_APP_URL` | `https://videomk.com` / `https://app.videomk.com` |
| `PUBLIC_SHARE_API_BASE` | `https://guj450121i.execute-api.eu-west-1.amazonaws.com` (`ShareApiUrl` of `videomk-prod-share`, read from CloudFormation) |
| not set | `PUBLIC_APP_STORE_URL`, `PUBLIC_PLAY_STORE_URL` (no store badge), `PUBLIC_SCENE_STYLE`, `PUBLIC_CREATE_V2` (as before) |

## 2. Prod server is older than main: how the web build copes

The prod backend runs `a0f57435`. The capabilities answer of prod was read with the reviewer account (sign-in through the hosted page, one GET, nothing printed) [measured]: HTTP 200, 41 keys. It has no `visual_style`, `upload_optimise`, `flow_v2` or sfx block. In the client [code] `parseCapabilities` copies a feature only when its block is present (`visual_style` needs `available: true`), so the Style row and the others stay hidden. A scratch vitest run of `parseCapabilities` on the real prod answer parsed it and returned none of `visual_style`, `upload_optimise`, `flow_v2` (test file removed afterwards). Prod also reports `purchases` all false and `can_upgrade` false (no plans on sale, consistent with the terms).

## 3. Verification before publishing

| Check | Result |
|---|---|
| Web vitest, full | 1433 passed, 3 failed, 1 unhandled error. The failures are not from this work (same code as main, no change): 14 px font-size source rules in `marketing.test` and `tokens.test` (`src/styles/create-v2.css`), the key `share.title` in the app-player area of `catalog.test`, and a jsdom `returnValue` error. Recorded by `scripts/record_test_run.py` (label `web-vitest`, with the raw log). **Open for the lead.** |
| Sign-in, callback and capabilities tests | `authUrl`, `capsAuth`, `capsLoad`, `create`, `capsLine`: 74 of 74 passed (label `web-vitest-signin-caps`) |
| Built output | grep of `build/app` for `amazoncognito.com`, `videomk-qa`, the QA client id `7g62...`, QA API host `rj1uhfqld0`, QA share host `xolfxgozc3`, QA pool id, `api.videomk.com`: 0 each. The only `localhost` is the dev branch of the redirect helper (`location.hostname==="localhost"`), as before. Hosts found: `backend.videomk.com`, `login.videomk.com`, the prod share host |
| Playwright on the built site served locally (with the live CSP header) | `/signin` on laptop and phone: buttons "Continue with Apple", "Continue with Google", "Continue with email"; requests only to the local host and `login.videomk.com`; 0 console errors, 0 CSP violations. Apple and Google buttons start `https://login.videomk.com/oauth2/authorize?...&identity_provider=SignInWithApple` (or `Google`) (aborted, nothing sent) |
| Signed-in, built site against the prod API (reviewer account, tokens injected, every non-GET aborted) | `/generations`, `/new`, `/wallet`, `/settings`, `/media` render. API calls all 200: `ai-consent`, `videos`, `wallet`, `capabilities`, `plan`, `watermark`, `library/items`, `library/summary`. Create shows the composer with the absent features hidden. The only blocked call was the free `POST videos/quote` |
| Manifest | `site.webmanifest` name VideoMK, icons 192 and 512, standalone; unchanged shape |

## 4. Verification on the live site [measured]

| Check | Result |
|---|---|
| Pages | `/`, `/signin`, `/auth/callback`, `/generations`, `/delete-account`, `/site.webmanifest`, `/favicon.svg`: 200. Signed-out visits to app screens end on `/signin` |
| Headers | HSTS one year, `X-Robots-Tag: noindex, nofollow`, HTML `no-cache`, CSP with `connect-src` allowing `backend.videomk.com`, `login.videomk.com` and `*.execute-api.eu-west-1` (it also still lists the QA hosted-login host: harmless, remove at the next stack change) |
| Sign-in page, live browser | the three buttons on laptop and phone; requests to `app.videomk.com` and `login.videomk.com` only; no console error, no CSP violation |
| Apple | the authorize link answers 302 to `https://appleid.apple.com/auth/authorize?...redirect_uri=https%3A%2F%2Flogin.videomk.com%2Foauth2%2Fidpresponse&scope=email&response_type=code&response_mode=form_post` |
| Google | 302 to `https://accounts.google.com/o/oauth2/v2/auth?...redirect_uri=https%3A%2F%2Flogin.videomk.com%2Foauth2%2Fidpresponse` |
| Hosted login page | `https://login.videomk.com/login?client_id=3cso...&redirect_uri=https://app.videomk.com/auth/callback` answers 200 |
| API | unauthenticated `GET backend.videomk.com/capabilities` 403, `/users/x/capabilities` 401; preflight from `https://app.videomk.com` 204 with `access-control-allow-origin: *` and the headers the app sends (`Authorization`, `X-Locale`, `X-Timezone`) |
| Signed-in, live origin | same five screens and the same eight GETs, all 200; 0 CSP violations (one console error = the blocked quote POST) |

Evidence files (not in the repo): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r441_web_prod/` (`data/prod_capabilities.json`, `shots/`, `shots_live/`, `tools/smoke.mjs`, `tools/signed.mjs`, `tools/prod_caps.py`).

## 5. Snapshot and rollback

Before any change the whole bucket (the QA-pointing build) was synced to `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r441_web_prod/rollback/app` (782 objects, 12 MB), with the object list (`data/s3_listing_before.txt`), the CloudFront config (`data/cf_config_before.json`, `cf_dist_before.json`) and `data/ROLLBACK_NOTE.txt`. There is no build number in the site: the live build is told by `/signin` last-modified and the hashed file `_astro/signin.astro_astro_type_script_index_0_lang.DZvZMAij.js` (QA build: `...BEq-OaE8.js`).

Roll back to the QA-pointing build (profile `default`, minutes; the scratch folder is temporary, so after it is gone rebuild the previous values from docs/WEB_LIVE_2026-12-01.md with `site.sh app`):

```
AWS_PROFILE=default aws s3 sync <snapshot>/rollback/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete --cache-control "no-cache, max-age=0, must-revalidate"
AWS_PROFILE=default aws cloudfront create-invalidation --distribution-id E2PEGI20IYCMSO --paths '/*'
```

## 6. The 20 stale files (left in place)

The stack's bucket deployment does not prune: the bucket went from 782 to 831 objects (+49 new names; 750 old ones, not in the new build, remain). 20 of the old files still hold QA strings: `_astro/config.{AEIPMHny,B4I5E0_J,teipuH8n}.js`, `createV2.*` (6 files) and `WatchPage.*` (11 files). Checked: none of the 81 files of the live build (HTML, JS, CSS, manifest) names any of them, and HTML is `no-cache` and was invalidated. **Not pruned**: I cannot prove that no browser tab still holds an older HTML page that lazily loads one of these chunks (the owner may have one open on the QA build, which would then break mid-session instead of working until reload). The files are in the rollback snapshot. To prune later: delete those 20 keys (or all 750 keys not in `data/new_files.txt` of the evidence folder) after the owner has reloaded, `aws s3 rm` per key, then invalidate `/_astro/*`.

## 7. Not verified

- A complete Apple or Google sign-in to the end on prod (the redirects start correctly; Apple's page accepting the Services ID was not opened), e-mail sign-up on prod (SES sandbox, docs/PRODUCTION_SWITCH_R389.md blocker 1), creating a video, a share link and its Report page, upload, account deletion: all writes, not done (USD 0 rule).
- The free-credit claim for a new visitor on prod.
- Safari, Firefox and real phones (desktop Chrome with a phone profile only).
- The 3 failing web tests above: not caused by this switch, not fixed here.

## 8. Things to know

- Sessions stored in a browser belong to the QA pool: the first visit after the switch ends on the sign-in page, and QA videos are no longer listed on the web (the phones still use QA until their prod builds).
- The prod pool has 0 customers besides test accounts; both prod clients still carry the smoke sign-in flag (docs/PRODUCTION_SWITCH_R389.md 1.4).
- The CSP still lists the QA hosted-login host; removing it is a stack change for later, not needed now.
