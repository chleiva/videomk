# Web app publish to production (R446, 3 December 2026)

Owner approval (3 Dec 2026): "Yes, please deploy the web fixes ... including the thumbnails and the library picker, the new free plan screen, as well as the editor features". Same procedure as R441 (docs/WEB_PROD_SWITCH_R441.md), same production build values. USD 0 live spend: no video, no model, render or speech call, no prod knob changed, backend not deployed, marketing site videomk.com not touched.

Labels: **[measured]** an answer from a tool, **[code]** read in the repo.

## 1. What shipped

| | |
|---|---|
| Built from | `main` at `3d9ab6b8` (R445) plus one fix of this run, `35b6b711` (see 2). Live at about 20:15 UTC, `/signin` last-modified Thu 03 Dec 2026 20:15:36 GMT |
| Build id | The site carries no build number. The live build is told by the hashed sign-in script `_astro/signin.astro_astro_type_script_index_0_lang.D6j7wCtR.js` (the R441 build was `...DZvZMAij.js`), the auth chunk `auth.Dmrip3gs.js`, and the git commit above. 85 files, all byte-identical to the local build when fetched from `https://app.videomk.com` (sha1 of every body, 0 mismatches) |
| Command | `backend/scripts/site.sh app` from `backend/` (profile `default`, account 464863885161, us-east-1), after `cdk diff videomk-app-site -c appSite=1`: only the three bucket-deployment resources changed (`SourceObjectKeys`) |
| CloudFront | `E2PEGI20IYCMSO`, invalidation `IDCTNWSJCH9UVGYO65OZP5Q5RJ` `/*`, Completed |
| Bucket | `videomk-app-site-bucket83908e77-nbxnd4c8l2rf`; the bucket deployment does not prune, so old hashed files stay (the 20 QA-pointing ones listed in the R441 doc section 6 are still there and still unreferenced) |

Build values (public by design): `PUBLIC_API_BASE=https://backend.videomk.com`, `PUBLIC_AUTH_DOMAIN=https://login.videomk.com`, `PUBLIC_COGNITO_CLIENT_ID=3cso41rg3c5sdsmirgis0e13a1`, `PUBLIC_AUTH_GOOGLE=1`, `PUBLIC_AUTH_APPLE=1`, `PUBLIC_SHARE_API_BASE=https://guj450121i.execute-api.eu-west-1.amazonaws.com`, `PUBLIC_SITE_URL=https://videomk.com`, `PUBLIC_APP_URL=https://app.videomk.com`. Not set: `PUBLIC_APP_STORE_URL`, `PUBLIC_PLAY_STORE_URL` (no store badge, no QR), `PUBLIC_SCENE_STYLE`, `PUBLIC_CREATE_V2`. No QA value anywhere.

Included since R441 (everything on main in `frontend/`): R439 library picker with the sticky Add button; R442 foreign-session and 401 handling (token whose `aud` is another client is never sent, one refresh then one repeat), thumbnail fallbacks (gif, then cover, then none) and the aspect-aware player pane; R443 and R445 free-account screen on Create and Videos ("Free videos will be made in the app", "The VideoMK app is coming soon to the App Store and Google Play", credits line, See plans), the plans page and the rail chip; R429-W0 editor fixes; all other web changes merged on main.

## 2. A defect found and fixed on the way: `/wallet/plans` was not published

`site.sh app-build` copied only `wallet/index.html`. `/wallet/plans` and `/wallet/return` have their own pages in the Astro build (`frontend/dist-app/wallet/plans`, `.../return`) but were not copied, so on the live site CloudFront answered the app root and the person was sent to `/generations` after one second [measured on the R441 build: HTTP 200, 435 bytes, the redirect stub]. "See plans" is the primary button of the new free-account screen, so shipping without the fix would have put a dead button on the main new screen. Fix (commit `35b6b711`): `site.sh` now also copies `wallet/plans` and `wallet/return` into `build/app`. A status 200 on `/wallet/plans` proves nothing on this site (unknown paths answer 200 with the root page): the check that counts is the page title (`Plans | VideoMK`, 17 KB) and the byte comparison. `/wallet/return` is the checkout return page; with web purchases off nothing links to it, shipped for completeness.

## 3. Verification before publishing

| Check | Result |
|---|---|
| Web vitest, full (label `web-vitest`, raw log kept) | 1522 passed, 1 failed, 1 unhandled error. Same two problems as R441, not from this work: `catalog.test` "app-player: every key starts with a segment the area owns" (`share.title`) and the jsdom `returnValue` error in `leaveGuard.ts`. The two 14 px source-rule failures of R441 are gone |
| Subset: `authUrl capsAuth capsLoad create capsLine editor signin` | 157 of 157 passed (label `web-vitest-signin-caps-create-editor`) |
| Built output, grep of `build/app` | `amazoncognito.com`, `videomk-qa`, QA client id `7g62`, QA API host `rj1uhfqld0`, QA share host `xolfxgozc3`, `api.videomk.com`: 0 files each. Hosts found: `backend.videomk.com`, `login.videomk.com`, the prod share host, `videomk.com`, `app.videomk.com`, `appleid.apple.com`, `tailwindcss.com` (a comment) |
| Playwright on the built site served locally, API mocked (Chrome, all calls to non-local hosts answered in the browser, USD 0) | `check-web-locked.mjs` 97 of 97 (locked Create, Videos empty state, plans, rail chip, 390x844 and 1440x900, light and dark, EN and ES, paid account unchanged, web-purchases-on). `check-library-picker.mjs` 41 of 41 with `?createV2=1`; 39 of 41 plain, the two failing checks are the template sheet, which needs the createV2 flag that is off in the shipped bundle [code, `lib/createV2.ts`]. `check-videos-grid-r442.mjs` 10 of 10 with a copy of the script whose mock also treats `login.videomk.com` as the token host (the repo script mocks only `amazoncognito.com`, so with prod values its refresh check cannot pass; copy in the evidence folder). `check-login-redirect.mjs`: authorize URLs, `identity_provider` values, PKCE and the link-race retry pass; 2 expectations in the script are out of date (it expects Google, Apple, email: the page puts Apple first by design; and the old callback wording). Open for the lead: update that script |
| Production API, read-only, reviewer account (hosted sign-in with the web client, tokens in a 0600 file, deleted afterwards, never printed; every non-GET aborted) | built site local and live origin: `/generations`, `/new`, `/wallet`, `/wallet/plans`, `/settings`, `/media` render; 8 GETs (`ai-consent`, `wallet`, `videos`, `capabilities`, `plan`, `watermark`, `library/items`, `library/summary`) all 200; the only blocked call is the free `POST videos/quote`; 0 CSP violations; the token's `aud` is the web client, so the R442 guard lets it through. Nothing created, no credits spent (the account showed 300 credits in the first pass; only GETs were sent) |

Evidence records: `scripts/record_test_run.py` labels `web-vitest`, `web-vitest-signin-caps-create-editor`, `web-playwright-built-prod-values`, `web-prod-api-readonly-smoke`, `web-live-publish-r446` (by `web-prod-publish`). Scratch evidence (not in the repo): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r446_web_prod/` (`shots*`, `tools/`, `data/`, the script copies).

## 4. Verification on the live site [measured]

| Check | Result |
|---|---|
| Pages | `/`, `/signin`, `/new`, `/wallet`, `/wallet/plans` (title "Plans", 17 KB, not the stub), `/wallet/return`, `/generations`, `/media`, `/settings`, `/auth/callback`, `/site.webmanifest`: 200 |
| Deployed files | 85 of 85 local build files equal the live bodies; the bucket also equals the build (`diff -r`) |
| New code live | the live auth chunk `auth.Dmrip3gs.js` holds the R442 `aud` guard; the i18n chunk holds "coming soon to the App Store and Google Play"; `/badges/...` answers the root stub (no badge file shipped, none shown) |
| Sign-in page, live browser, laptop and phone | buttons "Continue with Apple", "Continue with Google", "Continue with email"; requests to `app.videomk.com` and `login.videomk.com` only; no console error, no CSP violation; Apple and Google buttons start `https://login.videomk.com/oauth2/authorize?...&identity_provider=SignInWithApple` or `Google` (aborted by the script, nothing sent) |
| Providers | the Apple authorize link answers 302 to `appleid.apple.com/auth/authorize`, the Google link 302 to `accounts.google.com/o/oauth2/v2/auth`; hosted login page 200. **Note for the lead:** the Apple redirect carries `client_id=com.videomk.signin.qa` (the Apple Services ID configured on the prod pool's Apple provider); a login-side setting, not part of the web build, unchanged by this publish |
| API | unauthenticated `GET backend.videomk.com/capabilities` 403, `/users/x/capabilities` 401 |
| Headers | HSTS one year, `X-Robots-Tag: noindex, nofollow`, HTML `no-cache`, CSP unchanged |
| QA hosts | no QA string in any live JS of the build |
| Signed-in, live origin (reviewer account, GET only) | same six screens and the same eight GETs, all 200; 0 CSP violations |

## 5. Snapshot and rollback

Before any change the whole bucket (the R441 build) was synced to `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r446_web_prod/rollback/app` (831 objects, 12 MB), with the object list (`data/s3_listing_before.txt`), the CloudFront config (`data/cf_config_before.json`, `cf_dist_before.json`) and `data/ROLLBACK_NOTE.txt`. Live build before: `/signin` last-modified Thu 03 Dec 2026 16:27:51 GMT, sign-in script `...DZvZMAij.js`.

```
AWS_PROFILE=default aws s3 sync /private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r446_web_prod/rollback/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete --cache-control "no-cache, max-age=0, must-revalidate"
AWS_PROFILE=default aws cloudfront create-invalidation --distribution-id E2PEGI20IYCMSO --paths '/*'
```

The scratch folder is temporary: after it is gone, rebuild R441's values from docs/WEB_PROD_SWITCH_R441.md at commit `cbda47cd` with `site.sh app`. Not rolled back: every check passed.

## 6. Not verified

- A complete Apple or Google sign-in to the end on prod, e-mail sign-up, creating a video, share link and Report page, upload, account deletion: writes or paid paths, not done (USD 0 rule; the reviewer account is used by Google Play reviewers and was only read).
- The free-account screen on the live site with a real FREE account (the reviewer account is not free): checked with the mocked API on the identical built files, and the live files are byte-identical to those.
- Safari, Firefox and real phones (desktop Chrome with a phone profile only).
- The one failing vitest test and the jsdom error above, and the out-of-date `check-login-redirect.mjs` expectations: not caused by this publish, not fixed here.

## 7. Things to know

- Browsers holding a session from the QA client are signed out on the first visit (R442 guard), as intended.
- Backend texts `plan.free.app_only` and `lv.err.free_app_only` still say the app exists (tracker R445); needs a backend deploy, not done here.
- The CSP still lists the QA hosted-login host (stack change for later).
