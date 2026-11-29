# Long-video summaries: build plan for the three clients (R223, 29 Nov 2026)

For the lead to hand to three client agents (Android, iOS, web). Design and exact copy: `docs/LONG_VIDEO_APP_SCREENS_2026-11-29.md` (call it **the design**). Mockups: `docs/media/r223/`. Contract: `LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md`. Design only: nothing here was built, no deploy, spend USD 0.

Every agent reads first: the contract, the design (sections 2, 3, 5), `MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md` (R216), `CREATE_FIRE_AND_FORGET_DESIGN.md` (R205), and its own platform's tokens. Each agent works on its own branch, runs tests through `scripts/record_test_run.py --by <label>`, never builds the other platforms, spends nothing (no live call: everything below is testable with recorded answers), and does not run the full backend suite.

## 1. Order and size

Recommended order: **Android, then iOS, then web.**

| Order | Client | Why here | Size (new files / touched files / hours of agent work) |
|---|---|---|---|
| 1 | **Android** | The owner tests on his Samsung (Play internal track works without Chrome); the R216 queue, foreground-service upload and WorkManager notifier already exist there; JVM tests run without a device on the 16 GB Mac, so logic and fixtures can be finished and trusted; its pure logic becomes the golden fixtures the other two copy. | 20 / 6 / 28 to 34 h |
| 2 | **iOS** | Same logic, ported against the Android fixtures (so no re-design); Swift package tests need no simulator; the app target cannot be built on this setup (R216 said so), so SwiftUI is written to the existing components and checked by the owner's Beta archive. Riskiest to verify, hence second not third: bugs found on Android reach it before it ships. | 17 / 6 / 24 to 30 h |
| 3 | **Web** | A browser cannot wait in the background and a 12 GB upload through a tab is unrealistic, so web is the lowest-value first release and the easiest to deploy last (the prod web deploy is the lead's switch). Vitest is fast. | 13 / 5 / 16 to 22 h |

Total about 70 to 85 hours across three agents; Android first in full (logic, UI, tests), then iOS and web can run in parallel if the Mac allows one heavy process at a time (one mobile build at a time, about three heavy agents max: never two builds together). Justification for not starting with web: nothing it would learn is cheaper than what Android's tests teach, and its upload path is the weakest.

Each client lands in **three slices** the lead can merge separately: (A) logic, models, API client, queue and tests, no UI (safe to merge, nothing visible); (B) quote, progress, result, failure and list screens behind `capabilities.long_video.enabled`; (C) entry card, Videos banner and row, notifications, polish. With the flag off nothing is visible, so a slice can ship to QA early.

## 2. Shared contract points (identical on all three)

| Point | Rule |
|---|---|
| Auth and base URL | Customer-pool access token as `Authorization: Bearer`; base URL = the `LvApiUrl` stack output, delivered to the app the way the main API URL is (config / capabilities; **ask the lead where**). `X-Locale: en|es` on every call. |
| Capabilities | `capabilities.long_video` **(R222, confirm shape)**: `enabled`, `max_minutes` (per plan), `daily_jobs`, `credits_per_5min`, resolution multipliers. The entry is hidden unless `enabled`. Read through the existing `CapsLoader` / `CapsLoading` / `capsLoad.ts` (R217 classes, retries, last good answer kept). |
| Idempotency | One `client_request_id` per Summarize tap (8 to 120 chars of `A-Za-z0-9._:-`; use `lv-` + UUID), saved in the durable queue before anything is sent, reused for every retry of Start; a NEW id only for the "try again" kind. |
| Upload | `POST /long-videos/upload-slot {size_bytes, content_type, multipart: true}`; parts of `part_size_bytes` (64 MiB) with `PUT`; at most 50 part links per call; renew links older than 100 minutes (a link lives one hour: ask for the batch again as R216 does); keep every ETag; `POST .../complete`; a 400 `bad_request` on complete means start the upload again. The original is kept 7 days. Content types `video/mp4`, `quicktime`, `x-matroska`, `webm`, `x-m4v`. |
| Quote | before the upload: `{minutes, width, height, codec, bit_depth, has_audio, size_bytes}` read on the phone; after: `{upload_id}`. Free, repeatable. Show `credits`, never compute them. Show `max_video_minutes_allowed` rounded down. |
| Start | `POST /long-videos` with `videos:[{upload_id}]`, `prompt?`, `target_seconds?`, `language?`, `mixed_languages?`, `client_request_id`, `ctx` (device context; free credits need it). `duplicate: true` is a success. |
| Poll, cancel, resume | `GET /long-videos/{id}`; `POST .../cancel {delete_originals?}` while `can_cancel`; `POST .../resume` only for `retry_kind: continue`, price shown before the tap. |
| Terminal rule | never a retry button on `can_retry: false`; `continue` -> resume; `try_again` -> new Start with a new id. |
| Time | `eta_seconds_p50/p90` for the range; `eta_seconds` for what is left; `null` + `eta_overrun` = "taking longer than usual", never a made-up number; `eta_long` -> show `eta_note`. |
| Server texts | `user_message`, `message`, `eta_note`, `lv.cancelled*`, `lv.degraded` come translated: show as they come, never edit, never append a sentence that could contradict them. |
| Credits wording | "not charged" only when `credits.charged == 0`; "returned" only from `credits.refunded`. |
| Result links | signed, `expires_in` 3600: ask again, never store them; results 30 days, originals 7. |
| Cost | never USD, never margin, never a model name (the API sends none). |

### 2.1 Backend asks (for the lead, to R222 or a small follow-up; none blocks slice A)

| # | Ask | Why |
|---|---|---|
| B1 | `GET /long-videos` list: `items[]` with `id, status, stage, pct, created_at, credits{reserved,refunded,charged}, minutes (source), summary_seconds, title? (the prompt or ""), can_cancel, error_code?, retry_kind?, user_message?, degraded?`, newest first, `limit` + `cursor` | the list screen; without `minutes` it cannot say "from 2 h" |
| B2 | `poster_url` (signed JPEG, one frame of the first selected segment) per ready item, and `poster` in the job answer | same poster on every device; today the phone must make it |
| B3 | `eta_minutes: [a, b]` in quote and job answers (the server's own rounding) | no client rounding to disagree with `eta_note` |
| B4 | `capabilities.long_video.daily_jobs_used` and `resets_at` | warn before the tap instead of after |
| B5 | Confirm `enabled` versus `plan_no_long_video` (403): is a plan without the feature `enabled: false` (card hidden) or `enabled: true` with `daily_jobs: 0` (locked card)? The design shows the locked card only for the second | upsell versus clean hide |
| B6 | Resolution multipliers: the contract says 4K has none. If `credits_per_5min` is no longer 1, the quote already carries it; confirm the screens may say "1 credit for every 5 minutes" only when the multiplier is 1, else the rule line is hidden | copy truth |
| B7 | **My media as a source** (`videos:[{library_item_id}]`, server-side copy from the library object to the lv bucket, multipart copy above 5 GB) | the biggest UX gain after v1: a video already in My media is never uploaded twice (owner question 3) |
| B8 | A signed GET of the original for the "open in original on any device" button | not recommended: transfer out costs about USD 0.09 per GB (R216 section 4); v1 opens only a copy that is still on the phone |

## 3. Pure logic every client implements once, with the same golden tests

One shared fixture folder, created by the Android agent at `docs/fixtures/lv_client/` (the one place all three can read; each client's test copies or reads it, never re-writes it) with `quote_*.json`, `job_*.json`, `list_*.json`, `cases.json` (input, expected). Every client's test loads the same files; a change to a rule changes one fixture and three tests fail together. Fixtures come from the recorded real answers in the contract and `docs/lv_2h_run_2026-11-29/` (`run.json`, `result_v1.json`), plus hand-made error bodies.

| Module (Android / iOS / web) | What | Cases to pin |
|---|---|---|
| `LongVideoRules` / `LongVideoRules.swift` / `lib/longVideo.ts` | duration and ETA formatting, plan-limit display (floor to minute), stage-to-step mapping, percent rule, chip choice, credits plural, `resets_at` to local time | 5 / 12 / 30:16 / 60 / 120 / 123.6 min to credits shown 1 / 3 / 7 / 12 / 24 / 25 (as the quote says); 260 s / 390 s to "4 to 7"; 148 / 221 to "2 to 4"; p50 = p90 to one number; `eta_seconds` null + overrun; stage `probe` to Checking, `chunks`/`merge` to Listening, `timeline`/`reduce`/`select` to Finding, `render` to Cutting, `result`/`done` to Finishing; Pro 31.5 min to "31 min", Max 123.6 to "2 h 3 min", Free 6.5 to "6 min"; every status to its chip |
| `LongVideoError` | class of a failure (connection / server / sign-in / plan / daily / credits / paused / blocked / continue / try-again / terminal), exactly the R217 classes plus the contract's codes | each code of contract section 5 and 77 (`daily_limit` 429 with `resets_at`, `account_paused` 403, `plan_no_long_video` 403, `insufficient_credits` 402, `free_not_available` 402, `paused` 503, `not_ready` 503, `source_missing` 409, `still_settling` 409, 5xx, timeout, 401 after one refresh) |
| `LongVideoQueue` | the durable request (R205 style): states `waiting_wifi, uploading, quoting, price_changed, starting, started, failed`; saved to disk at every step; the id, options, shown credits, local file reference, upload parts and ETags | kill and restart at each state; duplicate Start answer; price changed; balance short after upload (402) keeps the upload; app restart after Start never starts twice |
| `LongVideoPoller` | the polling plan below | simulated clock |
| `LongVideoMoments` | `selection.segments` + `cut_list` to rows (src time, duration, reason, `out_start`) | the 14 real moments of `result_v1.json` |

## 4. Polling strategy

| Situation | Interval | Notes |
|---|---|---|
| First 30 s after Start | 5 s | the first stages are quick (probe 6 s on the real run) |
| 30 s to 5 min | 10 s | |
| after 5 min | 15 s | contract band is 5 to 15 s |
| Screen is the list | 15 s while any item is `queued` or `running`, one fetch on open and on pull | one list call, not one per item |
| Failure of a poll (network, 5xx, 429) | 15, 30, 60 s then 60 s; 429 honours `Retry-After` | "Reconnecting…" after two in a row; never turns the job red; stops after 15 minutes of failures and shows the connection line with Try again (the job continues on the server) |
| 401 | refresh the token once, retry; then the sign-in line | |
| 404 on a job | stop; "We could not find this summary." (server text) | |
| Terminal (`done`, `degraded`, `failed`, `cancelled`) | stop and never poll again | one last read gives the result links |
| App goes to background (Android `ON_STOP`, iOS `scenePhase != .active`, web `visibilitychange` hidden) | **stop the timer**; no polling in the background | on return: one immediate poll, then the schedule from the top (not from where it was) |
| Added jitter | plus or minus 10 % | so many phones do not align |

Completion while the app is not on screen (Firebase is not set up):

* **Android**: on Start, enqueue a one-time WorkManager request (`LongVideoNotifyWork`, initial delay = `eta_seconds_p90`, network required, backoff 5 min, up to 12 tries). It polls once per run and, on a terminal status, posts the exact local notification through the existing `ReadyNotifier` channel pattern and finishes; if still running it asks WorkManager to retry. Cancelled when the app sees the terminal status first. Respects the `making_notify` preference and the system notification permission (request it at the first Summarize tap, with the reason in the sheet text, as the Making switch does).
* **iOS**: schedule a `UNTimeIntervalNotificationRequest` at Start + p90 with the neutral "should be ready" text (an app that is not running cannot ask the server), cancel it when the app sees the terminal status, and post the exact local notification if it does see it while backgrounded. A `BGAppRefreshTask` may be registered as a bonus but is never relied on.
* **Web**: the poller runs while the tab is open (browser throttles to about once a minute in a hidden tab, which is fine); Notification API only with permission; the tab title gets a leading dot when ready.
* When Firebase push arrives, the server sends it and these local jobs become the fallback; no screen changes.

## 5. Where to reuse existing code

| Need | Android | iOS | Web |
|---|---|---|---|
| Large upload, parts, ETags, link renewal, Wi-Fi hold, speed average, size and time advice | `core/RawVideoQueue.kt`, `core/RawAdvice.kt`, `core/RawVideos.kt`, `data/RawVideoController.kt`, `core/MediaApi.kt` (`rawLinks`): **generalize the queue's part loop behind an interface** (`PartUploader` with media-library and long-video implementations); do not copy it | `VideoMKCore/RawVideoQueue.swift`, `RawUploadAdvice.swift`, `RawVideos.swift`, `VideoMK/RawUploads.swift` (`PathMeter`, no cellular for Wi-Fi-only requests) | `lib/rawVideos.ts`, `lib/uploadAdvice.ts`, `components/app/BigAddDialog.tsx`, `useRawAdder.ts` |
| Size and time sheet | `ui/MediaVideosUi.kt` `RawOfferSheet` | `RawUploads.swift` confirmation dialog | `BigAddDialog.tsx` |
| Durable request, fire and forget, resume after a kill | `core/CreateQueue.kt`, `data/CreateQueueWork.kt` (R205): same shape for `LongVideoQueue` | `VideoMKCore/CreateQueue.swift`, `VideoMK/CreateQueueApp.swift` | `useUploadQueue.ts`, `PendingVideos.tsx` (a tab can only resume while open) |
| Capabilities, retries, last good answer, the three failure classes and their wording | `core/CapsLoader.kt` (R217, branch `caps-load-failure`) | `VideoMKCore/CapsLoading.swift`, `CapsCache.swift` (R218, branch `caps-ios-web`) | `lib/capsLoad.ts`, `components/app/CapsLine.tsx` |
| "Tell me when it's ready" switch and local notification | `data/ReadyNotifier.kt`, `ui/MakingUi.kt` | `MakingScreen.swift` (notification code) | none (Notification API, new) |
| Making card look (brand gradient, banner on Videos) | `ui/MakingUi.kt`, `ui/LibraryScreen.kt` | `MakingCard.swift`, `LibraryView.swift` | `PendingVideos.tsx`, `VideosPage.tsx` |
| Tokens, shadows, haptics | `core/DesignTokens.kt`, `ui/Theme.kt`, `ui/Haptics.kt` | `DesignTokens.swift`, `Theme.swift`, `DesignKit.swift` | `styles/tokens.css`, `ui.css` |
| Floating bar, entry on Create | `ui/Root.kt` (`FloatingBar`), `ui/CreateScreen.kt` | `CreateView.swift` | `Composer.tsx`, `appNav.ts` |
| Plans and wallet (See plans, Get credits) | `ui/WalletScreen.kt`, `core/Plans.kt` | `WalletView.swift` | `lib/plan.ts`, `lib/account.ts` |
| Share and save a file | system share sheet and MediaStore (new, small) | `ShareLink` / `UIActivityViewController`, `PHPhotoLibrary` add-only (new, small; add `NSPhotoLibraryAddUsageDescription` to `InfoPlist.xcstrings`) | `navigator.share` with a file, else download |
| Player | `ui/PlayerComponents.kt` | `PlayerView.swift` | `lib/player.ts` |

## 6. String keys (en and es), the complete list

Naming: Android `lv_<group>_<name>` in a new `strings_longvideo.xml` (values and values-es); iOS the same words with dots in `Localizable.xcstrings` (`lv.card.title`); web `frontend/src/i18n/app-longvideo.en.json` / `.es.json` with the same dotted keys, registered in `i18n/catalog.ts`. The English and Spanish text of every key is in design section 3 (the single source: do not retype text in this plan). **Reused as they are**: `common_try_again`, `common_cancel`, `making_notify`, `making_notify_off`, `mvid_estimate_*`, `mvid_offer_mobile`, `mvid_status_wifi`.

**New keys defined in the design section 3 tables:** `lv_card_title lv_card_sub lv_card_a11y lv_card_locked_sub lv_row_title lv_banner_title lv_checking_title lv_checking_sub lv_err_unreadable lv_err_too_big lv_no_sound lv_pick_another lv_quote_credits lv_quote_length lv_quote_rule lv_row_summary lv_row_time lv_row_upload lv_row_balance lv_options_title lv_cta_summarize lv_quote_foot lv_price_changed lv_price_changed_cta lv_opt_focus lv_opt_focus_hint lv_opt_length lv_opt_len_short lv_opt_len_std lv_opt_len_long lv_opt_lang lv_opt_lang_auto lv_opt_mixed lv_opt_mixed_help lv_over_body lv_cut_note lv_get_credits lv_daily_when lv_daily_cta lv_daily_foot lv_offline_quote lv_err_server lv_err_conn lv_err_signin lv_offer_title lv_offer_wifi lv_offer_now lv_waiting_start lv_progress_title lv_progress_line lv_eta_left lv_eta_upload lv_eta_overrun lv_leave_note lv_reconnecting lv_stop_upload lv_stop lv_notify_*` (7) and the result, failure and list keys `lv_default_title lv_result_title lv_result_meta lv_share lv_save lv_saved lv_save_failed lv_moments lv_moment_row lv_show_all lv_open_original_a11y lv_credits_used lv_credits_used_returned lv_keep_note lv_delete_original lv_delete_original_body lv_expired lv_chip_returned lv_chip_none lv_continue_price lv_empty_title lv_empty_body lv_empty_cta lv_list_title`.

**Keys the design shows as plain words in tables and that need a name (added here, same text as the design):**

| Key | English | Español |
|---|---|---|
| `lv_step_upload` / `lv_step_upload_sub` | Uploading / Sending it. You can leave the app. | Subiendo / Enviándolo. Puedes salir de la app. |
| `lv_step_check` / `_sub` | Checking / Making sure we can read it. | Revisando / Comprobando que podemos leerlo. |
| `lv_step_listen` / `_sub` | Listening / Reading what is said, part by part. | Escuchando / Leyendo lo que se dice, parte por parte. |
| `lv_step_find` / `_sub` | Finding the best moments / Choosing what matters most. | Buscando los mejores momentos / Eligiendo lo más importante. |
| `lv_step_cut` / `_sub` | Cutting / Putting the moments together. | Cortando / Uniendo los momentos. |
| `lv_step_finish` / `_sub` | Finishing / Getting your summary ready. | Terminando / Preparando tu resumen. |
| `lv_chip_wifi` | Waiting for Wi-Fi | Esperando Wi-Fi |
| `lv_chip_uploading` | Uploading · {pct}% | Subiendo · {pct}% |
| `lv_chip_ready` / `lv_chip_ready_partly` | Ready / Ready · partly from pictures | Listo / Listo · en parte con imágenes |
| `lv_chip_failed` / `lv_chip_cancelled` / `lv_chip_expired` | Didn't finish / Cancelled / Expired | No se terminó / Cancelado / Caducado |
| `lv_fail_not_made` | Summary not made | Resumen no hecho |
| `lv_fail_paused` | Paused for now | En pausa por ahora |
| `lv_fail_unfinished` | It didn't finish | No se terminó |
| `lv_cancelled_title` | Summary stopped | Resumen detenido |
| `lv_continue` / `lv_not_now` | Continue / Not now | Continuar / Ahora no |
| `lv_try_again_price` | Try again | Reintentar (same as `common_try_again`; the price is on the button) |
| `lv_see_plans` | See plans | Ver planes |
| `lv_back_to_list` | Back to long videos | Volver a videos largos |
| `lv_ok` | OK | Aceptar |
| `lv_stop_up_title` / `lv_stop_up_body` | Stop the upload? / Nothing was charged. | ¿Detener la subida? / No se cobró nada. |
| `lv_stop_title` / `lv_stop_body` | Stop this summary? / You get all {n} credits back. The summary is not made. | ¿Detener este resumen? / Recuperas los {n} créditos. El resumen no se hace. |
| `lv_keep_uploading` / `lv_keep_going` | Keep uploading / Keep going | Seguir subiendo / Seguir |
| `lv_stop_upload_confirm` / `lv_stop_confirm` | Stop upload / Stop summary | Detener subida / Detener resumen |
| `lv_stop_delete` / `lv_stop_delete_ios` | Also delete the uploaded video / Stop and delete the uploaded video | Borrar también el video subido / Detener y borrar el video subido |
| `lv_card_see_list` | See your long videos | Ver tus videos largos |
| `lv_lang_*` | the language names already in the apps' language list | |

Together that is about 130 strings per language (the design's tables plus the added ones), reviewed in Spanish at +30 % width. A unit test per client checks that every key exists in both languages and that no key is used in code without a definition (the apps already have such a test for existing strings; extend it).

## 7. Test plan (no device, no network, no spend)

| Client | Command | What it proves |
|---|---|---|
| Android | `./gradlew :app:testDebugUnitTest --tests 'com.videomk.app.*LongVideo*'` through `scripts/record_test_run.py --by <label> --label android-lv-jvm -- ...` (one Gradle process at a time on the 16 GB Mac) | rules, error classes, queue state machine with a fake store and a fake API (MockWebServer as in `ApiClientTest`), poller with a virtual clock, moments from the real `result_v1.json`, string parity en/es, and `DesignTokensTest` extended with the new pairs |
| iOS | `swift test` in `mobile/ios/Packages/VideoMKCore` (`LongVideo*Tests`) | the same fixtures, same expected values; the app target is not built here (as R216 said): a compile check by `xcodebuild` belongs to the lead's Beta archive |
| Web | `npm test` (vitest) in `frontend`, then `npm run astro -- check` if it exists | rules, error classes, queue (fake IndexedDB as `useUploadQueue` tests do), string parity, `tokens.test.ts` |
| All | the shared fixtures folder | one change, three failures |
| Visual | render each screen once at the mockup size with the platform's preview tool (Compose preview screenshot test if the repo has one, SwiftUI preview by the owner, a vitest-rendered snapshot for web) and attach to the evidence note | layout against `docs/media/r223/` |
| Accessibility | unit tests assert the label strings and the announce-only-on-step-change rule (the poller emits an event only when the step changes); manual TalkBack and VoiceOver passes are listed as not done until the owner or a device run does them | |

Record each run with `scripts/record_test_run.py --by <agent> --label <suite>` and commit `test-evidence/` with the work. A live run against QA is **not** part of the build: one real QA check (a short video, a few cents) is the lead's decision after a QA build, under the spend rules, using the existing `scripts/lv_live_http.py` pattern, not the app.

## 8. Slices and acceptance per client

| Slice | Android / iOS / web content | Done when |
|---|---|---|
| A: logic | models for quote, job, list, capabilities block; API client (all routes of contract section 1); `LongVideoRules`, `Error`, `Queue`, `Poller`, `Moments`; fixtures; strings en/es | all tests green; nothing visible; flag off |
| B: screens | Quote (with Options and sheets), Progress, Result, Failure, List, Cancel dialogs; deep link from a notification to Result or List | each state of design section 3 reachable from a fake API in a preview; accessibility labels in place |
| C: entry | Create card, Videos banner and Long videos row, notifications (WorkManager / local), share and save | the full flow runs end to end against a fake API; QA build is the lead's step |

Acceptance checklist (design bar section 8, per screen): one gradient primary, word budget stated, locked honest waits, failure keeps the input, light and dark and Spanish and largest text and reduced motion shots, screen reader pass written down, 20 pt gutter, tokens only.

## 9. Open product questions for the owner (3, each with a recommendation)

1. **Does the Free plan see the card?** Free allows only 5 minutes (6:30 with tolerance) and cannot spend free credits on this, so for most Free people the feature is a locked door. *Recommendation:* show a **locked card** ("Included in Pro and Max", opens See plans) to Free accounts, but only after their first finished video, so it never competes with the first-video journey; hide it entirely when the service is switched off. It is the clearest reason to upgrade (a 2-hour summary costs 24 credits, a fifth of the 120 credits of a Max month; a Pro month of 30 credits holds about five 30-minute videos at 6 to 7 credits each, and Pro cannot summarize a 2-hour video at all).
2. **Charge when the upload ends (one tap), or ask again after the upload?** *Recommendation:* **one tap, charge at the end of the upload**, with the plain line "Nothing is charged until the upload finishes" and a confirmation only if the exact price changed. A 12 GB upload can take an hour; asking the person to come back and tap again breaks fire and forget, and nothing is lost if they stop (nothing was charged; the upload is kept 7 days for a top-up).
3. **How soon should "from My media" come?** Today a video already in My media (up to 20 GB, R216) would have to be uploaded a second time; the backend only starts from its own upload. *Recommendation:* ship v1 phone-only, and build **B7 (start from a My media video, a server-side copy)** straight after: one S3 copy per summary (cents), the biggest saving of time for the person, no phone upload at all. Playing the original from any device (B8) stays out: it costs transfer out; v1 opens the original only when it is still on the phone.

## 10. Risks the agents should know

* R222 shapes are assumed (section 2.1): build slice A against the assumed JSON in fixtures and change the fixtures, not the code structure, when R222 lands.
* iOS cannot be compiled or run here: keep SwiftUI to existing components; the owner's Beta archive is the first real build.
* Android 15 limits the foreground-service upload (R216): a very large upload may pause until the app opens; the "Waiting" and "Uploading" lines must say so honestly (the existing R216 copy does).
* The ETA is a model; the screens say "about" everywhere and handle `eta_overrun`.
* Moment titles are the model's English or app-language `reason`; they are shown as they come (one language per video). If a video is mixed-language, a title can be in the other language: acceptable, note it in QA.
