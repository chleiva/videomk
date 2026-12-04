# Background picker live in production (R488)

Owner, 3 to 4 Dec 2026: the presenters and backdrops must be live ("Make them live. Go with all those. Go ahead") and "people should be able to select also the backgrounds" in the UI. The picker itself is R485 (`docs/BACKGROUND_PICKER_R485.md`); the presenters and backdrops went live as R484 (`docs/PRESENTERS_LIVE_R484.md`).

Status: **live in production on 4 Dec 2026**. Server code `b1c0d34c` (stack `videomk-prod` UPDATE_COMPLETE 00:55 UTC), knob `stage_background_on` stored true at 00:57 UTC, web app `app.videomk.com` published 01:03 UTC from the same commit. USD 0 spent. No video was made. QA was not deployed.

## 1. What was found before the deploy

| Fact | Value |
|---|---|
| Production server code | `8dc0cc53` (deployed 3 Dec 2026 23:53 UTC, R484). It has no picker code: capabilities had no `looks.backdrop` |
| Stored knobs | SSM `/videomk/prod/plans/config` version 32, 30 keys (`docs/background_live_r488/prod_config_before.json`, `prod_config_show_before.txt`). `stage_background_on` and `custom_background_on` not stored: both off (the picker follows the stage default, off in production) |
| Web app | the R446 build of 3 Dec 20:15 UTC (no picker) |

## 2. What is set now

| Knob (production) | Before | Now |
|---|---|---|
| `stage_background_on` | off (not stored) | **true** (stored) |
| `custom_background_on` | off | off, not touched ("My own picture": its price line is not settled, R358) |
| every other knob | | unchanged: `config show` before and after differ in exactly one line (`prod_config_show_before.txt`, `prod_config_show_after.txt`); the parameter went from version 32 to 33 |

The pay stacks, the web payment knobs and Stripe were not touched.

## 3. The commit, and what else shipped with it (`8dc0cc53..b1c0d34c`, 31 commits)

`b1c0d34c` was the newest commit of main when the tests were run. Main has moved since (R487, R475, R458 tall backdrops, R462 wording): those are NOT in production.

Changes a customer can see or get without a knob:

| Change | Note |
|---|---|
| **Brand kit (R474)**: Settings > Brand in the web app (colour, font, logo, closing card); a saved brand is used in every new video of that account unless switched off for the video; `capabilities.brand`; the brand API on the watermark routes | **For the lead's eye.** It has no knob: it is on wherever the watermark feature is (stack switch `-c brandKit=0` removes it). Every plan, 0 credits, no paid call. Tests green (`test_brand_kit.py` in the run below), but no real video with a brand has been looked at yet (docs/BRAND_KIT.md, open item). Nothing changes for an account that saves no brand (calm pins) |
| Price line label of documents: "Reading your document (pages after the free ones)" (was "after the first 10") | text only (R262) |
| A report sent from a public share page now expires after 24 months (R353) | share stack |
| The data export includes the saved brand settings | |
| Main stack 496 to 427 resources: one invoke permission per function instead of one per route | no behaviour change; the routes the web app calls when signed in, and the price check, answered after the deploy |

Shipped but off or dormant in production: the Apollo 11 fix round R464 (rides on `sourcing_v2_on`, **off** in production; the calls outside the knob read data that only exists with the knob on); the request reading call of the AI flow slices 3 and 4 (`creative_brief_model_on` off, and `creative_brief_on` off); the dub mix length fix (`dub_enabled` off); the payment consent text with "VideoMK" capitalised (payments off); "My own picture" (`custom_background_on` off).

Web app (`35b6b711..b1c0d34c` in `frontend/`): the Background pill and surface (R485, R485b), the Brand section in Settings and the brand switch in Create's Extras (shown only to an account with a saved brand), no sideways scroll of Create at 1280 px. Nothing else.

## 4. Tests (USD 0)

Run on `b1c0d34c` before the deploy, each calm pin in its own pytest process: `test_calm_golden_r341` (2), `_text_scenes_r424` (1), `_sketchboard_r434` (2), `test_maps_calm_golden_r425` (2), `test_calm_golden_flow_r431` (1), `test_calm_golden_text_over_picture_r432` (1), `test_watermark_r408` (14), `test_background_picker_r485` (106): all passed. Web: `backdrop.test.ts` + `backdrop.test.tsx` 60 of 60; full vitest 1607 passed, 1 failed (`catalog.test.ts` `share.title`, known) and the known jsdom unhandled error. Neighbours of what else ships (brand kit, R484, R437, stack budget, share report, price lines, R464, creative brief, brief reading): 1390 passed, 1 failed: `test_brief_reading.py::test_the_knob_is_off_by_default...` fails only after other files in the same process (a test leaves the brief forced on); alone the file passes 360 of 360. It concerns a knob that is off; not chased.

Those first records were made in this worktree on top of the ledger of `b1c0d34c`; main's ledger moved meanwhile, so by the rule in `test-evidence/README.md` they were recorded again on main's ledger (commit `7ddeda78`: the pins and the R485 tests the same; web 60 of 60 and 1626 passed with the same one known failure; the brand kit, R484, R437, stack budget, share report and price line files 661 passed; brief reading alone 360) and the first run is kept as the manual record `r488-tests-at-deploy-commit` with its raw lines. Labels (by `agent-r488-background-live`): `r488-calm-r341`, `r488-calm-text-scenes-r424`, `r488-calm-sketchboard-r434`, `r488-calm-maps-r425`, `r488-calm-flow-r431`, `r488-calm-text-over-picture-r432`, `r488-watermark-r408`, `r488-background-picker-r485`, `r488-web-background-picker`, `r488-web-vitest-full`, `r488-brand-kit`, `r488-brief-reading-alone`; manual: `r488-tests-at-deploy-commit`, `r488-prod-deploy`, `r488-prod-readonly-checks`, `r488-live-web-background`.

## 5. Deploy and publish

1. `pgrep -fl 'cdk|deploy_'`: no deploy running. `/tmp/deploy_prod_commit.sh b1c0d34c`: `videomk-prod-vidup`, `videomk-prod-share`, `videomk-prod` (as `main2`) all exit 0.
2. From `backend/`: `echo prod | python scripts/plans_admin.py config set stage_background_on true --stage prod`.
3. Web, the R446 procedure: bucket snapshot first (section 7), `source prodenv.sh` (the R446 production values; `PUBLIC_APP_STORE_URL`, `PUBLIC_PLAY_STORE_URL`, `PUBLIC_SCENE_STYLE`, `PUBLIC_CREATE_V2` unset), `scripts/site.sh app-build`, the checks below, `cdk diff videomk-app-site -c appSite=1` (only the three bucket deployments change), `scripts/site.sh app`. CloudFront `E2PEGI20IYCMSO` invalidation `IB2ZEHE4ZLOMSY2YZ56ZVZY8ZF` Completed. Live build: `/signin` last-modified Fri 04 Dec 2026 01:03:15 GMT, sign-in script `...C6japOdF.js`, `Composer.DUJe_Dxk.js`.

## 6. Verified, with no paid call

| Check | Result |
|---|---|
| Production capabilities, reviewer account, GET, en and es, before the deploy | no `looks.backdrop`, no `brand` |
| After the deploy, knob still off | `looks.backdrop` = `{available: false, options: []}`; besides it the answer differs from before only by the new `brand` block and the documents label |
| After the flip (the config is cached 60 s) | `looks.backdrop.available` true, five options in this order: `office_bright` Office, `meeting_glass` Glass meeting room, `home_office_cosy` Home office, `coworking_loft` Loft, `studio_neutral` Studio (Spanish: Oficina, Sala de reuniones acristalada, Oficina en casa, Loft, Estudio), each with a picture for 16:9, 9:16, 1:1 and 4:5; `custom.available` false; `extra_credits` 0. The rest of the answer equals the knob-off answer (hash). Files `prod_capabilities_*_summary.json` |
| The price check on production (`POST .../videos/quote`: free, no model, creates nothing), cartoon with Amara | no backdrop, `auto`, `office_bright` and `{"id": "studio_neutral"}`: 200, 30 credits each (no extra). `beach`: 400 with the list of values. The own picture (`{"id": "custom", ...}`): 400. File `prod_quote_check.json` |
| Deployed code of `videomk-prod-v2_plan` and `videomk-prod-VideoGenerationSFLauncher`, downloaded | `sf_launcher.py`, `common/stage_background.py`, its thumbnails, `engine/stage_backdrop.py`, `engine/art_direction.py` byte-equal to `b1c0d34c` |
| Built web output | 85 files; `amazoncognito.com`, `videomk-qa`, the QA client id, the QA API and share hosts, store URLs: 0 files each |
| Built site served locally against the production API (before publishing) | same result as the live check below |
| Live files | 85 of 85 local build files equal the live bodies (sha1) |
| LIVE web app `app.videomk.com`, headless Chrome, reviewer account, 1440 px, 393 px, and 393 px in Spanish. GETs and the free price check pass; every other non-GET would be aborted (none was sent). Create was never pressed | the Background pill is there ("Background: Automatic"; "Fondo"); it opens Automatic and the five rooms, each with its picture; **"My own picture" is not shown**; choosing Office marks it, the pill says "Office", the preview appears in the frame's shape, and the next price check carries `"backdrop": "office_bright"` and answers 200; with Automatic the price check has no `backdrop` key; no console error, no sideways scroll (`live_web_background.json`, `live_web_background_laptop.png`, `_phone.png`, `_phone_es.png`) |

Not verified (cap USD 0): a real video with a chosen room through the live pipeline (plan, speech, render service). The enforcement in the plan step and a local still through the real renderer are covered by `test_background_picker_r485.py` on the deployed code. A chosen room on a video with no characters (softly behind text scenes) was likewise not seen in a finished video. One real video is the lead's call. Not opened: iOS and Android (section 8), Safari and Firefox.

Seen on the way, not changed: on a phone's first visit the notice "What this site keeps on your device" sits over the bottom sheet until OK is tapped (every sheet, older than this work). The 400 message for an unknown value still names the own-picture form while that knob is off.

## 7. Rollback

| What to undo | Command |
|---|---|
| Only the picker (no deploy; within a minute) | from `backend/`: `echo prod \| python scripts/plans_admin.py config set stage_background_on false --stage prod`. The web pill disappears with it (it is drawn from capabilities) |
| The stored knobs exactly as before | `aws ssm put-parameter --profile qa --region eu-west-1 --name /videomk/prod/plans/config --type String --overwrite --value file://docs/background_live_r488/prod_config_before.json` |
| The whole server deploy | `/tmp/deploy_prod_commit.sh 8dc0cc53` (check `pgrep -fl 'cdk\|deploy_'` first). The knob can stay: the old code does not know it |
| The web app (back to the R446 build) | `AWS_PROFILE=default aws s3 sync /private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r488/web_rollback/app s3://videomk-app-site-bucket83908e77-nbxnd4c8l2rf --delete --cache-control "no-cache, max-age=0, must-revalidate"` then `AWS_PROFILE=default aws cloudfront create-invalidation --distribution-id E2PEGI20IYCMSO --paths '/*'` (snapshot: 883 objects, 13 MB, taken before the publish; the folder is temporary: after it is gone, build `35b6b711` with `site.sh app`) |
| Only the brand kit | redeploy the main stack with `-c brandKit=0` (`scripts/deploy_prod.sh` has no argument for it yet: add it to `main_args`); the web section hides itself when the server does not answer for the brand |

Nothing was rolled back: every check passed.

## 8. Mobile apps

The picker is in the code of both apps but **in no build**: the apps in the stores and in testing do not show it. They need a new build each (the lead schedules it; one mobile build at a time). The app targets were never compiled with this code: expect a first-build fix or two. Android's `BackdropTest.kt` was never run.

| App | Files that carry the picker |
|---|---|
| iOS | `mobile/ios/Packages/VideoMKCore/Sources/VideoMKCore/Backdrop.swift`, `CreateModels.swift`, `Models.swift`, `GenerateBody.swift`, `Strings/Localizable.xcstrings`; `mobile/ios/VideoMK/BackdropPicker.swift`, `LookPickerSheet.swift`, `VideoSettingsSheet.swift`; tests `Tests/VideoMKCoreTests/BackdropTests.swift` |
| Android | `mobile/android/app/src/main/kotlin/com/videomk/app/core/Backdrop.kt`, `Models.kt`, `CreateModels.kt`, `GenerateBody.kt`, `CreateQueue.kt`, `OptionsRules.kt`; `ui/BackdropPicker.kt`, `ui/LookPicker.kt`, `ui/VideoSettingsSheet.kt`, `ui/ComposerViewModel.kt`; `res/values/strings_backdrop.xml`, `res/values-es/strings_backdrop.xml`; test `BackdropTest.kt` |

On mobile the row is called "Background picture" and has no preview and no own picture (R485 doc, section 6). Older app builds are unaffected: they send no `backdrop` and get today's video.
