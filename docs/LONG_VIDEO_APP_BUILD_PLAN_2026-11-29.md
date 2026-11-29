# Long-video summaries: build plan for the three clients (R223, rework 2, 29 Nov 2026)

For the lead to hand to three client agents (Android, iOS, web). Design and exact copy: `docs/LONG_VIDEO_APP_SCREENS_2026-11-29.md` (**the design**). Mockups: `docs/media/r223/`. Contract: `LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md` (with the R222 additions). Backend side of the Create-led flow and the removal of the 5-second clip path: `LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md` (branch `lv-list-knobs`). Design only: nothing here was built, no deploy, spend USD 0.

**What changed since the first plan (owner feedback 29 Nov):** the entry is Create's own attach button, not a card; an attached video is the whole footage of a summary; no 5-second limit or picker anywhere; the Create text is the brief; optional Trim of any length; up to 4 videos; video wins over photos; the old clip path (R203) is retired. The separate-card and separate-quote-screen assumptions are dropped.

Every agent reads first: the contract, the design (sections 1 to 3 and 5), `MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md` (R216), `CREATE_FIRE_AND_FORGET_DESIGN.md` (R205), and its platform's tokens. Each agent works on its own branch, runs tests through `scripts/record_test_run.py --by <label>`, builds nothing on the other platforms, spends nothing (every test uses recorded answers) and does not run the full backend suite.

## 1. Order and size

Recommended order: **Android, then iOS, then web.**

| Order | Client | Why here | Size (new files / touched files / hours of agent work) |
|---|---|---|---|
| 1 | **Android** | The owner tests on his Samsung (Play internal track works without Chrome) and his failing attach happened there; the R216 queue, the foreground-service upload, the WorkManager notifier and the Create composer (attach menu, chips, length chip) already exist; JVM tests run without a device on the 16 GB Mac, so logic and fixtures can be finished and trusted and become the golden fixtures of the other two. | 22 / 14 / 38 to 46 h (slice D, the clip retirement, is about 6 of them) |
| 2 | **iOS** | Same logic ported against the Android fixtures; Swift package tests need no simulator; the app target cannot be built on this setup (R216), so SwiftUI is written to existing components and checked by the owner's Beta archive. Second so that bugs found on Android reach it before it ships. | 18 / 13 / 32 to 38 h |
| 3 | **Web** | A browser cannot wait in the background and a 12 GB upload through a tab is unrealistic, so web is the lowest-value first release and the last deploy (the prod web deploy is the lead's switch). Vitest is fast. | 14 / 11 / 22 to 28 h |

Total about 90 to 110 hours across three agents. One mobile build at a time, about three heavy agents at most on the Mac: Android in full first; iOS and web can then run in parallel.

Each client lands in **four slices** the lead can merge separately: **(A) logic**: models, API client (all routes), queue, poller, rules, error classes, fixtures, strings; no UI, flag off. **(B) Create with a video**: footage chip, brief, counter, examples, live line from the free quote, length chip, photos rule, limits, Trim (behind the G1 flag), Options "Video" section, one-time hint. **(C) After the tap**: Videos banner and row, progress, cancel, result, failures, list, notifications, share and save. **(D) Retire the 5-second clip path on the client** (section 6), shipped in the same release as B and C, or earlier behind the server step 1.

## 2. Shared contract points (identical on all three)

| Point | Rule |
|---|---|
| Auth and base URL | Customer-pool access token as `Authorization: Bearer`; base URL = the `LvApiUrl` stack output (delivered the way the main API URL is: **ask the lead where**); `X-Locale: en|es` on every call. |
| Capabilities | `capabilities.long_video` (R222): `enabled`, `available`, `paused`, `requires_plan`, `max_minutes`, `max_minutes_allowed`, `daily_jobs`, `credits_per_5min`, `credit_minutes`, `max_videos` (4), `max_file_gb` (20), `plans{free,pro,max:{enabled,max_minutes,daily_jobs}}`. Show video-as-footage when `available`; `enabled: false` with `requires_plan` = the "part of {plan}" state; `requires_plan: null` = not available. Absent block (plans off) = show as before. Read through `CapsLoader` / `CapsLoading` / `capsLoad.ts` (R217 classes, retries, last good answer). |
| One request | `POST /long-videos/upload-slot {size_bytes, content_type, multipart: true}` per video; parts of `part_size_bytes` (64 MiB) by `PUT`; at most 50 part links per call, renew links older than 100 minutes (R216); keep every ETag; `.../complete`. Quote: `{videos:[{minutes, width, height, codec, bit_depth, has_audio, size_bytes, trim?}]}` before the upload, `{upload_id, trim?}` after; free; at most 4 videos; show `credits`, never compute them. Start: `POST /long-videos` with `videos:[{upload_id, name, trim?}]`, `prompt` (the brief), `target_seconds?` (only when the length chip is not Auto), `language?`, `mixed_languages?`, `client_request_id`, `ctx`. |
| Brief | `prompt` up to 600 characters: the field stops at 600 and shows `{n} / 600`; the server cuts silently beyond; the timeline pass reads only the first 300 (the quiet line from 300). Safety-checked once per job before any paid step. |
| Idempotency | one `client_request_id` per Create tap (`lv-` + UUID, 8 to 120 chars of `A-Za-z0-9._:-`), saved in the durable queue before anything is sent, reused for every retry of Start; a NEW id only for the "try again" kind. `duplicate: true` is a success. |
| Trim | `videos[i].trim = {start_s, end_s}` (**G1**): `0 <= start < end <= duration`, at least 5 s; price and plan limit follow the trimmed length; the result stays in source time. Hidden until the server says it can. |
| Photos | when a video is attached the request is a summary job and **photos are not sent**; they stay in the composer, dimmed, with `lv_photos_aside`; removing the video restores them. Only photos: the existing Create, unchanged. |
| Poll, cancel, resume | `GET /long-videos/{id}`; `POST .../cancel {delete_originals?}` while `can_cancel`; `POST .../resume` only for `retry_kind: continue`, price shown first. |
| List | `GET /long-videos?limit=&cursor=` (default 20, max 50, 90 days): items = job answer + `source{videos,minutes,name?}` + `prompt` (140) + `result` (signed links or `{expired:true}`); `next_cursor`; 400 `bad_cursor` = reload from the top. |
| Refusals | 403 `plan_no_long_video` (`requires_plan`), 429 `daily_limit` (`limit`, `plan`, `resets_at`, `resets_in_seconds`), 402 `insufficient_credits` / `free_not_available`, 403 `plan_limit`, 403 `account_paused`, 503 `paused`, 413 `too_big`, 409 `source_missing` / `still_settling` / `not_retryable`. |
| Terminal rule | never a retry button on `can_retry: false`; `continue` -> resume; `try_again` -> new Start with a new id. |
| Time | `eta_seconds_p50/p90` for the range; `eta_seconds` for what is left; `null` + `eta_overrun` = "taking longer than usual", never a made-up number; `eta_long` -> `eta_note`. |
| Server texts | `user_message`, `message`, `eta_note`, `lv.cancelled*`, `lv.degraded` come translated: show as they come, never edit, never append a sentence that could contradict them. |
| Credits wording | "not charged" only when `credits.charged == 0`; "returned" only from `credits.refunded`. |
| Result links | signed, `expires_in` 3600: ask again, never store; results 30 days, originals 7. |
| Cost | never USD, never margin, never a model name. |

## 3. Backend gaps and asks (for the lead)

| # | Gap | State | What the clients do meanwhile |
|---|---|---|---|
| G1 | **Trim** `videos[i].trim` in quote and start (about one day) | being built | Trim not drawn until the flag/answer says it works; the over-limit note then offers only See plans and Choose another |
| G2 | Video plus photos in one Create | **decided**: video wins, app-side rule | implemented as above, no backend work |
| G3 | **My media (library) video as footage**: `videos:[{library_item_id}]`, a server-side copy of the library object into the long-video bucket (multipart copy above 5 GB) | not built; **needed for the attach menu to be coherent** (owner question 2) | library videos dimmed in the picker with `lv_library_hint` |
| G4 | **Optional music** over the summary (render mix) | not built; lead default = original sound only | no music control |
| G5 | **Short videos below 30 s**: one live smoke (about USD 0.02) before the apps allow them | not run | client constant `MIN_SOURCE_SECONDS` = 5, or 30 with "Videos under 30 s cannot be summarized yet" |
| G6 | `poster_url` per ready item and in the job answer (R222 has none) | not built | poster taken on the phone from `summary_video_url` |
| G7 | `eta_minutes: [a, b]` in quote and job answers (the server's rounding) | not built | client rounding rule of the design (half up) |
| G8 | `daily_jobs_used` and `resets_at` in `capabilities.long_video` | not built (R222 exposes only `daily_jobs`) | the daily note appears at the 429 |
| G9 | The app must send `name` (file name) at start so the list can title the job (R222 accepts it) | client task | send the cleaned file name |
| G10 | Confirm: the summary length chip is not capped by the plan's normal-video length (the API takes 1 s to 1 h); confirm chip choices | to confirm | chip choices as today plus Auto, uncapped |
| G11 | A flag or answer that tells the app the server accepts `trim` (G1) | to define with G1 | hide Trim |
| G12 | The two-video ETA and the price for several videos come from the quote as they are; confirm `eta_*` for multi-video quotes is for the whole job | to confirm | show the quote's numbers |

## 4. Pure logic every client implements once, with the same golden tests

One shared fixture folder, created by the Android agent at `docs/fixtures/lv_client/` (each client's test reads it, never re-writes it): `quote_*.json`, `job_*.json`, `list_*.json`, `caps_*.json`, `cases.json` (input, expected). Fixtures come from recorded real answers (the contract, `docs/lv_2h_run_2026-11-29/run.json` and `result_v1.json`, the R222 examples in contract sections 5 to 7) plus hand-made error bodies.

| Module (Android / iOS / web) | What | Cases to pin |
|---|---|---|
| `LongVideoRules` / `.swift` / `lib/longVideo.ts` | duration and ETA formatting, plan-limit display (floor to minute), stage-to-step mapping, percent rule, chip choice, credits plural, `resets_in_seconds` to local time, brief counter and the 300-character line, trimmed time labels | 5 / 12 / 30:16 / 60 / 120 / 123.6 min to the credits the quote says (1 / 3 / 7 / 12 / 24 / 25); trim 20:00 to 1:20:00 = 60 min = 12 credits; 260 / 390 s to "4 to 7"; p50 = p90 to one number; `eta_seconds` null + overrun; `probe` to Checking, `chunks`/`merge` to Listening, `timeline`/`reduce`/`select` to Finding, `render` to Cutting, `result`/`done` to Finishing; Pro 31.5 to "31 min", Max 123.6 to "2 h 3 min", Free 6.5 to "6 min"; 599 / 600 / 601 characters; every status to its chip |
| `LongVideoComposerRules` | what a Create with video(s) means: video wins, photos dimmed and not sent, max 4 videos, the 5th refused with `lv_max_videos`, length chip Auto vs explicit `target_seconds`, hidden pills, Options section, the button label and its price (sum of the quote), what removing the video restores | video only; video + photos; photos only; 4 and 5 videos; trimmed and untrimmed totals |
| `LongVideoError` | class of a failure (connection / server / sign-in / plan limit / plan off / daily / credits / paused / blocked / continue / try-again / terminal): the R217 classes plus the contract codes | every code of section 2, 5xx, timeout, 401 after one refresh |
| `LongVideoQueue` | the durable request (R205 style): states `waiting_wifi, uploading, quoting, price_changed, waiting_credits, starting, started, failed`, saved at every step: files, trim, brief, `target_seconds`, language, the id, shown credits | kill and restart at each state; duplicate Start; price changed; balance short after the upload keeps it (402); restart after Start never starts twice; several videos upload one after another |
| `LongVideoPoller` | the plan of section 5 | simulated clock |
| `LongVideoMoments` | `selection.segments` + `cut_list` to rows (source time, duration, reason, `out_start`), one list per video | the 14 real moments of `result_v1.json` |

## 5. Polling strategy

| Situation | Interval | Notes |
|---|---|---|
| First 30 s after Start | 5 s | the first stages are quick (probe 6 s on the real run) |
| 30 s to 5 min | 10 s | |
| after 5 min | 15 s | contract band is 5 to 15 s |
| The list screen | 15 s while any item is `queued` or `running`, one fetch on open and on pull | one list call, never one per item |
| A poll fails (network, 5xx, 429) | 15, 30, 60 s then 60 s; 429 honours `Retry-After` | "Reconnecting…" after two in a row; never turns the job red; after 15 minutes of failures the connection line with Try again (the job continues on the server) |
| 401 | refresh the token once, retry; then the sign-in line | |
| 404 on a job | stop; the server sentence | |
| Terminal (`done`, `degraded`, `failed`, `cancelled`) | stop and never poll again | one last read gives the result links |
| App in the background (Android `ON_STOP`, iOS `scenePhase != .active`, web `visibilitychange` hidden) | **stop the timer**; no polling | on return: one immediate poll, then the schedule from the top |
| Jitter | plus or minus 10 % | phones do not align |

Completion while the app is not on screen (Firebase is not set up):
* **Android**: on Start, a one-time WorkManager request (`LongVideoNotifyWork`, initial delay = `eta_seconds_p90`, network required, backoff 5 min, up to 12 tries) polls once per run and, on a terminal status, posts the exact local notification through the `ReadyNotifier` channel pattern; cancelled when the app sees the terminal status first. Respects `making_notify` and the system permission (asked at the first Create with a video, with the reason in the sheet text, as the Making switch does).
* **iOS**: a `UNTimeIntervalNotificationRequest` at Start + p90 with the neutral "should be ready" text, cancelled when the app sees the terminal status, replaced by the exact one if the app is awake. `BGAppRefreshTask` only as a bonus.
* **Web**: the poller runs while the tab is open (browsers throttle a hidden tab to about once a minute, fine); Notification API only with permission; tab title dot.
* When push arrives, the server sends it and these become the fallback; no screen changes.

## 6. Retiring the old 5-second clip path (R203)

Backend order (from the backend note, section 3; each step deployable alone, QA first). The client work is **step 2**; steps 3 to 5 follow the store version table.

| Step | Who | What | The clients' part |
|---|---|---|---|
| 0 | backend | extract the ffmpeg locator and parser from `vidup_media.py` into `common/ffmpeg_tools.py`; point `lv/media.py` and `lv/cutlist.py` at it (deleting vidup first would break long videos) | none |
| 1 | backend | stop offering clips server-side: capabilities `video_upload.available: false`, `vidup_enabled` false / `stop_video_upload`; nothing deleted | old apps hide "Add a video" clips by their own rule; **new apps already ignore `video_upload`** |
| 2 | **clients** | the attach button for a video leads to the summary flow; remove the 5-second picker and the clip code | below |
| 3 | backend | keep answering old routes with a clear refusal, not 404: `POST .../video-uploads` and `video_assets` answer 503 `video_upload_paused` (the sentence released apps already show: "Adding video clips is paused for a while. Photos still work."); keep `vidup.paused`, `vidup.too_many_clips` and the `'video_assets' must be a list of at most N ...` text released apps match; keep `capabilities.video_upload` always `available: false`, `requires_plan: null` | do not touch those strings or the capabilities reading until the floor version no longer sends clips |
| 4 | backend | once old versions are below the floor: remove `video_assets` / clip `library_media` handling in `sf_launcher` / `intake`, the engine's `own_media` clip scenes and `user_clip` prompt snippets, `first_video` clip hooks, the capabilities block, plan keys `video_upload`, `video_clips_per_*`, knobs and the ops switch (and the admin toggle) | none |
| 5 | backend | delete the stack `videomk-<stage>-vidup` (check `clips/` is empty), the context flags, Lambdas and `common/vidup*.py`, `library_video*.py`, `clip_config.py`, i18n `plan.video_*` and `vidup.*`, tests | none |

Client step 2, per platform (what to delete or change; **keep the R216 My media raw-video code: it is a separate feature of the library and shares helpers with the clip path, so move shared code, never delete it blindly**):

| | Remove | Change |
|---|---|---|
| Android | `core/VideoClip.kt` and its UI (`ui/VideoClipUi.kt`, `ui/LibraryClipUi.kt`), the `vclip_*` strings (en, es), `VideoCap` and `vcap_*` (the 6-clip counter), `RejectText` clip cases, the sound-question sheet and the "first 5 s" notices and chips, `capabilities.video_upload` reading, `core/LibraryClips.kt` clip cases, the clip UI test | `core/AttachMenu.kt` (`split` sends videos to the summary flow, not the clip path; `phoneKinds` no longer depends on clip room), `ui/CreateScreen.kt` and `ComposerViewModel` (footage chips, brief counter, hidden pills, Options "Video" section), `core/CreateModels.kt` (a request has videos or photos, not clips), `core/CreateQueue.kt` (the summary request type) |
| iOS | `VideoMKCore/VideoClip.swift`, `VideoPick.swift`, `LibraryClips.swift` (clip parts), `VideoMK/ClipViews.swift`, `LibraryClipViews.swift`, the clip strings in `Localizable.xcstrings`, `video_upload` reading in `CreateModels.swift` and `APIClient.swift` | `CreateView.swift`, `CreateModel.swift` (footage chips, brief, hidden pills), `AttachMenu.swift`, `CreateQueue.swift` |
| Web | `lib/videoClips.ts`, `videoClipDeps.ts`, `components/app/ClipSheet.tsx`, `ClipTile.tsx`, `LibraryClips.tsx`, `useClipUploads.ts`, `useLibraryClips.ts` (and their tests), clip strings in `i18n/app-create.*.json`, `capabilities.video_upload` reading | `Composer.tsx` (footage chips, brief, hidden pills), `lib/create.ts`, `useUploadQueue.ts`, `MediaPage.tsx` (the library tab's video rule, G3) |

Acceptance of step 2 on each client: no code path calls `video-uploads`; no string mentions "5 seconds" or "clip"; the clip tests are gone and the rest of the suite is green; attaching a video from the phone or (when G3 exists) the library produces a footage chip; photos-only Create is byte-for-byte unchanged in the request it sends (a test records the request body before and after).

## 7. Where to reuse existing code

| Need | Android | iOS | Web |
|---|---|---|---|
| Large upload, parts, ETags, link renewal, Wi-Fi hold, speed average, size and time advice | `core/RawVideoQueue.kt`, `RawAdvice.kt`, `RawVideos.kt`, `data/RawVideoController.kt`, `core/MediaApi.kt` (`rawLinks`): **put the part loop behind an interface** (`PartUploader`: library and long-video implementations); do not copy it | `VideoMKCore/RawVideoQueue.swift`, `RawUploadAdvice.swift`, `RawVideos.swift`, `VideoMK/RawUploads.swift` (`PathMeter`, no cellular for Wi-Fi-only requests) | `lib/rawVideos.ts`, `lib/uploadAdvice.ts`, `components/app/BigAddDialog.tsx`, `useRawAdder.ts` |
| Size and time sheet | `ui/MediaVideosUi.kt` `RawOfferSheet` | `RawUploads.swift` confirmation dialog | `BigAddDialog.tsx` |
| Durable request, fire and forget, resume after a kill | `core/CreateQueue.kt`, `data/CreateQueueWork.kt` (R205): same shape for `LongVideoQueue` | `VideoMKCore/CreateQueue.swift`, `VideoMK/CreateQueueApp.swift` | `useUploadQueue.ts`, `PendingVideos.tsx` (a tab resumes only while open) |
| Capabilities, retries, last good answer, failure classes and wording | `core/CapsLoader.kt` (R217, branch `caps-load-failure`) | `CapsLoading.swift`, `CapsCache.swift` (R218, branch `caps-ios-web`) | `lib/capsLoad.ts`, `components/app/CapsLine.tsx` |
| Create composer: brief text, chips, length chip, dock, locked states | `ui/CreateScreen.kt`, `ui/CreateDockUi.kt`, `core/CreateDock.kt`, `core/ComposerLogic.kt`, `core/Lengths.kt` | `CreateView.swift`, `CreateCapsule.swift`, `ComposerPlan.swift` | `Composer.tsx`, `lib/create.ts` |
| "Tell me when it's ready" and the local notification | `data/ReadyNotifier.kt`, `ui/MakingUi.kt` | `MakingScreen.swift` | none (Notification API, new) |
| Making card look (banner on Videos) | `ui/MakingUi.kt`, `ui/LibraryScreen.kt` | `MakingCard.swift`, `LibraryView.swift` | `PendingVideos.tsx`, `VideosPage.tsx` |
| Tokens, shadows, haptics | `core/DesignTokens.kt`, `ui/Theme.kt`, `ui/Haptics.kt` | `DesignTokens.swift`, `Theme.swift`, `DesignKit.swift` | `styles/tokens.css`, `ui.css` |
| Plans and wallet (See plans, Get credits) | `ui/WalletScreen.kt`, `core/Plans.kt` | `WalletView.swift` | `lib/plan.ts`, `lib/account.ts` |
| Share and save a file | system share sheet and MediaStore (new, small) | `ShareLink` / `UIActivityViewController`, `PHPhotoLibrary` add-only (new, small; add `NSPhotoLibraryAddUsageDescription` to `InfoPlist.xcstrings`) | `navigator.share` with a file, else download |
| Player | `ui/PlayerComponents.kt` | `PlayerView.swift` | `lib/player.ts` |
| Trim preview frames | `MediaMetadataRetriever` (new, small) | `AVAssetImageGenerator` (new, small) | `<video>` plus canvas (new, small) |

## 8. String keys (en and es), the complete list

Naming: Android `lv_<group>_<name>` in a new `strings_longvideo.xml` (values and values-es); iOS the same words with dots in `Localizable.xcstrings`; web `frontend/src/i18n/app-longvideo.en.json` / `.es.json` registered in `i18n/catalog.ts`. The English and Spanish text of every key is in the design section 3 (the single source: do not retype text here). **Reused as they are** (already in the apps): `common_try_again`, `common_cancel`, `making_notify`, `making_notify_off`, `mvid_estimate_*`, `mvid_offer_mobile`, `mvid_status_wifi`, the Create button and `credits left` caption.

**New keys (about 120), as the design names them:**

`lv_hint_title lv_hint_body lv_hint_ok lv_row_title lv_banner_title lv_library_hint lv_brief_placeholder lv_brief_help lv_brief_counter lv_brief_first300 lv_brief_ex1 lv_brief_ex2 lv_brief_ex3 lv_footage_checking lv_footage_meta lv_trim lv_trimmed lv_trim_meta lv_footage_remove_a11y lv_length_auto lv_live_main lv_live_sub lv_live_multi_main lv_live_multi_sub lv_photos_aside lv_photos_remove lv_photos_count lv_max_videos lv_short_video lv_no_sound lv_err_unreadable lv_err_too_big lv_offline_price lv_opt_lang lv_opt_lang_auto lv_opt_mixed lv_opt_mixed_help lv_trim_title lv_trim_reset lv_trim_start lv_trim_end lv_trim_frame lv_trim_len lv_trim_price lv_trim_help lv_trim_min lv_trim_done lv_trim_start_a11y lv_trim_end_a11y lv_over_body lv_cta_trim lv_get_credits lv_locked lv_daily_when lv_daily_cta lv_daily_foot lv_err_server lv_err_conn lv_err_signin lv_offer_title lv_offer_wifi lv_offer_now lv_progress_title lv_progress_multi_title lv_progress_multi_sub lv_progress_line lv_waiting_start lv_eta_left lv_eta_upload lv_eta_overrun lv_leave_note lv_reconnecting lv_price_changed lv_price_changed_cta lv_wait_credits lv_notify_ready_title lv_notify_ready_text lv_notify_failed_title lv_notify_failed_text lv_notify_maybe_title lv_notify_maybe_text lv_notify_channel lv_stop_up_title lv_stop_up_body lv_stop_title lv_stop_body lv_stop_delete lv_default_title lv_result_title lv_result_meta lv_share lv_save lv_saved lv_save_failed lv_moments lv_moment_row lv_show_all lv_open_original_a11y lv_credits_used lv_credits_used_returned lv_keep_note lv_delete_original lv_delete_original_body lv_degraded_note lv_expired lv_chip_returned lv_chip_none lv_continue_price lv_fail_not_made lv_fail_paused lv_fail_unfinished lv_cancelled_title lv_continue lv_not_now lv_ok lv_see_plans lv_back_to_list lv_pick_another lv_empty_title lv_empty_body lv_empty_cta lv_list_title`

Names the design shows as plain words in tables and that need a key (same text as the design): the six steps and their explanations `lv_step_upload lv_step_upload_sub lv_step_check lv_step_check_sub lv_step_listen lv_step_listen_sub lv_step_find lv_step_find_sub lv_step_cut lv_step_cut_sub lv_step_finish lv_step_finish_sub`; the list chips `lv_chip_wifi lv_chip_uploading lv_chip_ready lv_chip_ready_partly lv_chip_failed lv_chip_cancelled lv_chip_expired`; dialog buttons `lv_keep_uploading lv_keep_going lv_stop_upload_confirm lv_stop_confirm lv_stop_delete_ios`; the Trim stepper words `lv_trim_minus_a11y lv_trim_plus_a11y` ("Back 10 seconds" / "Forward 10 seconds"; "10 segundos antes" / "10 segundos después"). About 135 strings per language in total, Spanish reviewed at +30 % width. A unit test per client checks that every key exists in both languages and is used. **Removed with the clip path:** every `vclip_*`, `vcap_*` and clip notice key (client step 2).

## 9. Test plan (no device, no network, no spend)

| Client | Command | What it proves |
|---|---|---|
| Android | `./gradlew :app:testDebugUnitTest --tests 'com.videomk.app.*LongVideo*'` through `scripts/record_test_run.py --by <label> --label android-lv-jvm -- ...` (one Gradle process at a time) | rules, composer rules, error classes, queue state machine with a fake store and fake API (MockWebServer as in `ApiClientTest`), poller with a virtual clock, moments from the real `result_v1.json`, trim math and price labels, brief counter, string parity en/es, `DesignTokensTest` extended with the new pairs, and a **request-body test** that photos-only Create is unchanged |
| iOS | `swift test` in `mobile/ios/Packages/VideoMKCore` (`LongVideo*Tests`) | the same fixtures and expected values; the app target is not built here: the compile check is the lead's Beta archive |
| Web | `npm test` (vitest) in `frontend`, then `npm run astro -- check` if present | rules, composer rules, error classes, queue (fake IndexedDB as `useUploadQueue` tests do), string parity, `tokens.test.ts`, the same request-body test |
| All | the shared fixtures folder | one change, three failures |
| Visual | render each screen once at the mockup size with the platform's preview tool and attach to the evidence note | layout against `docs/media/r223/` |
| Accessibility | unit tests assert the label strings, the announce-only-on-step-change rule, the Trim stepper steps, and the reading order lists; TalkBack and VoiceOver passes are listed as **not done** until a device run | |
| Clip retirement | a test that no code path calls the clip routes; the clip test files are deleted; the rest of the suite is green | step 2 acceptance |

Each run is recorded with `scripts/record_test_run.py --by <agent> --label <suite>` and `test-evidence/` is committed with the work. A live check against QA is **not** part of the build: after a QA build, one real check (a short video, a few cents) is the lead's decision under the spend rules, using the `scripts/lv_live_http.py` pattern. G5 (a 15-second clip, about USD 0.02) is that kind of check.

## 10. Slices and acceptance per client

| Slice | Content | Done when |
|---|---|---|
| A: logic | models for quote, job, list, capabilities block; API client for every route of the contract; `LongVideoRules`, `ComposerRules`, `Error`, `Queue`, `Poller`, `Moments`; fixtures; strings en/es | all tests green; nothing visible; flag off |
| B: Create with a video | one-time hint, footage chips (checking, ready, trimmed, several), brief with counter and examples, live line and Create price from the free quote, length chip Auto, photos rule, hidden pills, Options "Video" section, limit notes and the Trim-the-video button, Trim screen behind G1, upload size sheet after the tap | a fake API drives every state of design sections 2 and 3.1 to 3.5 in previews; labels in place |
| C: after the tap | Videos banner and row, Progress (one and several videos), cancel dialogs, Result (segments per video), failures, list and empty, notifications, share and save | the full flow runs end to end against a fake API; the QA build is the lead's step |
| D: retire the clip path | section 6, client step 2 | acceptance of step 2 |

Acceptance per screen (design bar section 8): one gradient primary, word budget stated, locked honest waits, failure keeps the input, light, dark, Spanish, largest text and reduced-motion shots, a written screen reader pass, 20 pt gutter, tokens only.

## 11. Open product questions for the owner (3, each with a recommendation)

Lead's defaults already assumed (not asked again): the video's original sound is kept, the summary length is Create's length chip (director within about 15 %), photos are set aside when a video is attached.

1. **Charge when the upload ends (one tap), or ask again after the upload?** *Recommendation:* **one tap, charge at the end of the upload**, with the plain line "Nothing is charged until the upload finishes" (shown in Progress and in the Stop dialog) and a confirmation only when the exact price changed. A 12 GB upload can take an hour; coming back to tap again breaks fire and forget, and nothing is lost if the person stops: nothing was charged and the upload is kept 7 days for a top-up.
2. **Videos already in My media: how soon can they be footage?** The attach menu has "From VideoMK"; the backend starts only from its own upload, so a video already in My media (up to 20 GB, R216) would be uploaded a second time or refused. *Recommendation:* build **G3 (a server-side copy from the library)** together with G1 before the client release, so the attach menu works the same for both sources: one S3 copy per summary (cents), no second upload. If the release cannot wait, ship with library videos dimmed and an honest line, and do not offer playback of the original from any device (transfer out costs about USD 0.09 per GB).
3. **Music over the summary?** Today the summary keeps the video's own sound and nothing else. *Recommendation:* ship v1 with original sound only; add "Add music" later as an option in the Options "Video" section (G4 needs a render mix and the music rules of `docs/MUSIC.md`), because a lecture or a launch broadcast is usually better without it and a wrong bed would hide speech.

## 12. Risks the agents should know

* **G1 (trim) and G3 (library as footage) change the screens' completeness**, not their structure; slice B ships without them (Trim hidden, library dimmed) and turns them on by capability.
* iOS cannot be compiled or run here: SwiftUI stays on existing components; the owner's Beta archive is the first real build.
* Android 15 limits the foreground-service upload (R216): a very large upload may pause until the app opens; the Waiting and Uploading lines must say so honestly (the R216 copy does).
* The ETA is a model; the screens say "about" everywhere and handle `eta_overrun`.
* Moment titles are the model's `reason`, in one language per video; a mixed-language video can show a title in the other language: acceptable, note it in QA.
* The old clip path must stay answerable for old app versions (step 3): never remove its strings or capabilities reading from a released app before the floor version moves.
