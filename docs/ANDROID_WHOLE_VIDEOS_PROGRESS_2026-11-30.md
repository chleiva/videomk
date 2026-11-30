# Android Create: whole phone videos, Create that does not wait for videos, and the progress phases (R253, 30 Nov 2026)

**Status: BUILT NOT RELEASED.** Branch `android-whole-videos-progress` (from `d2d93e72`, the merged tip with R249 and R251). No backend change, no deploy, no bundle, **spend USD 0.00** (one throwaway QA user to read the capabilities, the quote and the slot route, deleted afterwards, no video created; one headless emulator `pi35`, shut down after). Specs followed: `docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md` (3.6, 3.7, 3.12 to 3.16, 4, 7), the client contract of `docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md` section 7; builds on `docs/ANDROID_CREATE_C0C2_2026-11-30.md` and `docs/ANDROID_CREATE_C3_QUOTE_2026-11-30.md`.

Owner's rule that rules this slice: ONE flow, ONE video from any mix of photos and videos of ANY length; the producer understands long videos and picks the moments; no limit of 5 or 15 seconds, no questions, no warnings.

## 1. What was built

### A. Whole-file phone videos (the owner's main case)

| Piece | Where | What it does |
|---|---|---|
| Capabilities | `core/VideoClip.kt` `VideoUploadCaps.wholeFile`, `WholeFileLimits` | `video_upload.whole_file` (anything but a real `true` is false), `whole_file_limits {max_bytes, max_seconds, light_seconds, transient_days, transient_bytes}`. Flag false (older server, knob off): **exactly as before** (a phone video is cut on the phone). |
| The decision | `core/RawVideos.kt` `WholeRules.isWhole`, `ComposerViewModel.addVideos` / `routeVideos` | A phone video longer than `light_seconds` (20 s) **or of unknown length** goes up whole; one of 20 s or less keeps today's clip path. A short video also goes whole when the clip pipeline has no room left (never refused for that). The picked video is probed once for its length and poster. |
| The upload | `core/RawVideoQueue.kt`, `data/RawVideoController.kt` (R216 machinery, reused, not copied) | A second instance of the R216 queue (`whole-videos`, its own saved state) with `transient: true` in the slot request: 64 MiB multipart parts, resumable from the last part (`parts_done`), fresh links by id, three tries, WorkManager/foreground service as for My media. Real percent from the parts. A big file waits for Wi-Fi by the ONE shared rule (`UploadGate`: its bytes are reported to the gate, so photos and clips count them too), one tap **Use mobile data**. |
| Duplicate | `RawItem.libId`, `owned` | The same file already in My media answers `duplicate`: its library item is used and is **never** deleted by the app (`owned` is true only when the server says the item is transient). |
| Limits | `RawVideoQueue.maxBytes/maxSeconds`, `RawProblem.TooBig/TooLong/TransientFull` | Over `max_bytes`: "This video is 24.8 GB. The most we can add is 20 GB." Over `max_seconds`: "This video is 5 h 10 min. The most we can use is 4 h." (no Trim: see below). 402 `transient_full`: "You have a lot of videos waiting to be used. Try again after your video is made." with Try again. All fail at once, per item, no call, the others go on. |
| Removal | `RawVideoQueue.remove/clear` + `discard` hook, `ComposerViewModel.removeItems/commitRemoval` | Removing (grid, sheet; the 6 s Undo window as for clips) stops the upload and, when the server holds a transient copy, deletes it (`POST items/delete`). A copy still mid-upload has no row to delete: the server's own sweeper abandons it. |
| Strip, grid, sheet | `ComposerViewModel.items`, `AttachUi.kt`, `LibraryClipUi.kt` | The tile shows the phone's own poster, the length badge, the real bar, the Wi-Fi/connection marks, the red ring and "!". The video sheet shows "20:14 · 4.2 GB", the failure in the app's words, Try again, Remove; **no Trim** for a whole video. TalkBack: "Video, 20:14, uploading 38 percent". |
| In Create | `ComposerViewModel.peekForSend`, `core/MediaWaits.kt` | A whole video that is ready is a plain `library_media` id (`{id, start 0, sound}`), with `prepare_after_create: true` like any library video. One that is not ready is a wait of the request (B). |
| The quote | `QuoteRules.inputs(pendingWholeSeconds)` | A whole video still going up is **declared with its real length** (not cut to the used seconds): the server counts its source minutes. |

**Trim for whole videos: not built.** Section 7 of the digest contract has no per-item range for an understood source (`start` is used only if the digest falls back). No Trim is offered for them (a library video keeps its Trim for the 15-second fallback, as before). Nothing says "first 15 seconds" for a long video anywhere (the string scan test stays green).

### B. C3b: videos no longer block Create

| Piece | Where | What it does |
|---|---|---|
| App-scope clip pipeline | `AppContainer.clipper` (one `ClipController`), `ClipController.clearAfterSend(keep)`, `stateOf`, `changes` | The clips cut on the phone live in the app, not in the composer: a clip the request is still waiting for leaves the draft but keeps being cut, uploaded and prepared. The composer shows the draft's clips through a listener. |
| The saved request waits on the device | `core/MediaWaits.kt` (`MediaWait`, `WaitState`, `MediaSource`, `MediaWaits.take/view`), `CreateQueue.kt` (`QueuedCreate.waits`, `phoneVideos`, runner) | Create saves the request with its photos AND the phone videos that are not ready (cut, uploading, preparing, held, **failed**): the card appears at once ("Uploading 2 of 5"). The runner moves what is ready into the request (a whole video as a library id, a clip as a clip id) and sends Create when none is left. Nothing blocks Create: the old "wait" and "remove it first" lines are gone (strings deleted). |
| Kicked by the device | `AppViewModel.onMediaChanged` | The card follows the real state (percent, held, failed) from the device, with no call to the server; the runner is kicked only when a video became ready or failed, not at every percent. |
| Survives a kill | queue state (`keepDone`: a ready video stays in the saved queue with its library id until a Create takes it), `CreateQueueWorker` | A whole video: its upload resumes from the last part (service, or the worker for up to 8 minutes in the foreground as data sync, then the runner looks again every minute). A short clip is gone with the process: the card says "1 didn't upload" with **Skip them** (Try again is not offered: nobody knows the clip any more). |
| Failed items after Create | `CreateQueueRunner.retryWaits / skipFailedWaits`, `AppViewModel.skipFailedVideos`, `PendingCard` | "N didn't upload" with **Try again** (only where it can help), **Skip them** (the video is made with the rest) and Remove. (R249 deviation 6 closed.) |
| A refusal Create reads in place | `CreateQueueRunner.remove(id, cancelWaits=false)` | The draft still owns its videos: they go on uploading. Removing the card or the draft cancels them. |
| Draft photos while the app is closed | not built | The draft photo queue is the composer's; it continues while the app is in the background but not after the process is gone. Needs the same worker; see known gaps. |

### C. C4: progress

| Piece | Where | What it does |
|---|---|---|
| Server phases | `core/Models.kt` `ServerPhase`, `UsedCounts`; `VideoItem.serverPhase/used` | `phase` `understanding` / `cutting` / `preparing`, `phase_done`, `phase_total` (held at the total), the server's localized `phase_line`; an unknown phase is `Other` and changes nothing. `used {photos, clips, total, sources, moments}` is read. |
| The Videos row | `ProgressPhases.overlay`, `rememberMakingSnapshot`, `MakingCard` | Uploading (the real percent as one thin bar, "Uploading · 62%", "3.4 GB · about 6 min left" where the time is only from a speed this phone measured, "4.1 GB to send" while it waits for Wi-Fi) then **the server's own line as it is** ("Watching your videos (1 of 3)") with its real share, then Writing, then Making with "Cutting the best moments (0 of 8)" as one quiet line under it. |
| The time left | `EtaLine`, `EtaStore`, `AppState.etas` | "About 12 min left" only from the quote's `eta.high` kept at Create (counted from the moment the server took the request); past it: "Taking longer than usual. We're still working on it." No estimate, no line. |
| The detail | `core/ProgressPhases.kt`, `MakingUi.PhaseSteps`, `VideoDetailScreen` | The steps: Uploaded, **Watching your videos** (only for a video made with videos), Writing your story, Making your video, with the server's line under the one in work; "You can leave the app. We will tell you when it is ready."; **Cancel video** as a quiet text button at the foot with one confirmation ("Cancel this video?" "Your credits come back." Keep going), also from the menu. |
| Accessibility | | The step in work and the status line are polite live regions; the Uploading percent is announced at 25, 50, 75 and 100 only (`QuarterAnnouncer`); every row says its state ("Writing your story, now"); 48 dp targets; the bar and the status are never colour alone. |
| Notifications | `CreateQueueRunner.WifiWait`, `SendNotifier.waitingWifi`, `UseMobileDataReceiver` | The ready notification is the existing one. New: after **30 minutes** waiting for Wi-Fi (once per wait, not while the app is on screen) "Your video is waiting for Wi-Fi / Connect to Wi-Fi to send 3.4 GB, or use mobile data." with the action **Use mobile data**. |
| Result | | `left_out_line` (R249) is the one counts line; `used` is read and not drawn (the server gives counts only, so no "What we used" sheet). |

### D. Clean-ups

"Skip them" (above); the strings `vclip_wait_to_create` and `vclip_remove_to_create` (the two gates of the old Create) are deleted in en and es.

## 2. The server contract as read, and what QA really answers

Probe `scripts/r253_whole_probe.py` (free, no video, a throwaway user, deleted afterwards; recorded `r253-qa-whole-probe`, artifact `whole_probe.json`): **22 of 22 checks pass against QA**. `video_upload` says `whole_file: true`, `understands_long_videos: true`, `whole_file_limits {max_bytes 20 GB, max_seconds 14400, light_seconds 20, transient_days 7, transient_bytes 20 GB, upload "library_raw_multipart", flag "transient"}`; the library's slot route REFUSES a non-boolean `transient` (`bad_request`, "'transient' must be true or false") before reserving anything, which proves QA knows the field without creating a thing; the quote answers a declared 20-minute and a declared 4-hour video (2 and 3 credits, time 543 to 889 s and 770 to 1253 s, against 219 to 338 s for a declared 14-second clip: the quote counts the source minutes) and refuses nothing for length (the one issue QA gives is the Free plan's own 45-second video length). No contract mismatch. Read in code (`backend/lambdas/common/library_video_raw.py`, `vidup.py`, `making.py`):

| # | Finding | Effect |
|---|---|---|
| 1 | The raw slot route answers a refused item as `status: "error"` with `code` (`transient_full` is one) and the message in **English only** (`"Too many videos waiting to be used. Try again after your video is made."`). | The app words it itself (en/es), not the server's sentence. |
| 2 | `phase` / `phase_done` / `phase_total` / `phase_line` are on BOTH `list_videos` and `get_video` (`making.prepare_view`); `understanding` only while the status is the starting one, `cutting` only while it is making. | Handled as designed. |
| 3 | There is no delete for a transient item that is still uploading (a `pend` row); `POST items/delete` is for ready items. | A removal during the upload only stops it; the server's sweeper abandons the slot. |
| 4 | A `duplicate` answer for a file that is in My media carries a library item WITHOUT `transient`. | The app uses its id and never deletes it. |
| 5 | The photo picker's access to a picked video lasts while the app process lives. | A whole upload survives the user leaving the app (foreground service) and a swipe from the recents; it does **not** survive the system killing the process or a reboot: the file then reads as "no longer on your phone" (`FileGone`, Remove). To go further the picker must keep a persistable grant (`ACTION_OPEN_DOCUMENT`) or the app must copy the file, which a 20 GB video does not allow. Known gap. |

## 3. Deviations from the spec, and why

| # | Spec | Built | Why |
|---|---|---|---|
| 1 | Trim for any length, also for a whole video | No Trim for a whole video | The server contract has no per-item range for an understood source. |
| 2 | Uploads continue while the app is closed (foreground service) | For a whole video yes; for the draft's photos no; for a short clip no | Photos and short clips are tied to the composer's queue / the process; a whole video has the R216 service and the worker. |
| 3 | "3.4 GB · about 6 min left" | The time only when this phone has measured a speed | The R216 rule: never invented. |
| 4 | A phase list with a big "Now" card (mockup 09) | The steps list under the existing Making screen (hero, strip, live line) | Keeps the Making screen's own design; the mockup's card is not a second screen. |
| 5 | "What we used" sheet | Not built | The server gives counts only (the left-out line is shown). |
| 6 | Edit and send again restores everything | A whole video that was already taken by the request is not restored | See known gaps. |

## 4. Tests

* **Full `:app:testDebugUnitTest`: 935 tests, 0 failed** (base 892; +43: `WholeVideosTest` 16, `MediaWaitsTest` 14, `ProgressPhasesTest` 13). Recorded as `android-unit-full` (the first record of this branch is a FAIL: the existing `LocalWipeTest` caught the new preference file `video_eta`, which is now on the wipe list; the second is the pass). Recorded `android-compile-debug-release-androidtest`: `compileDebugKotlin`, `compileReleaseKotlin`, `compileDebugAndroidTestKotlin` green.
* New JVM suites: `WholeVideosTest` (16: caps, the decision, the request flag, parts and real progress, resume after a kill, duplicate, transient_full, size and length limits, removal and the delete rules, the shared network rule, the quote), `MediaWaitsTest` (14: Create while videos upload, failed / lost / Wi-Fi / offline waits, Try again and Skip them, the 30-minute notification, removal and the draft's ownership, the saved form, the clip pipeline in the app scope, the card in the app, Use mobile data), `ProgressPhasesTest` (13: the phases and their lines, an unknown phase, the steps, the time left, Spanish). * Instrumented (`WholeVideosUiTest`, 5 tests + `captures` and `capturesWifi`, emulator `pi35`, headless, shut down after; fake server `fake_whole`, `fake_net`, `fake_phase`, `fake_quote`; each test in its own process because the app's queues live in the process): a 20-minute video uploading with no warning and Create tapped meanwhile, waiting for Wi-Fi on the card, a failed upload, the phases in the row and the detail, the cancel confirmation.

## 5. Screenshots (`docs/media/r253/`, emulator `pi35`, fake server, each under 300 KB) against the mockups

| Shot | Mockup | Matches / differs |
|---|---|---|
| `r253_01_create_20min_uploading` | 07 | Matches: ONE 64 dp tile with the poster, the length badge "20:14", the real bar, "1 video ›  · Uploading N%", the time line "Takes about 15 min. You can leave the app." (the quote's `eta.high`), Create with its price. No warning, no "15 s", no question, no Trim (a whole video has none). Differs: no "20 min" in the counter (the counter says "1 video"); the mock's Trim shortcut is not offered. |
| `r253_02_videos_row_uploading` | 08 (row 1) | Matches: title, "Uploading · 1%" with the real share as one thin bar, "4.1 GB · about 14 min left" (the time from the speed this phone measured). The card keeps the app's own gradient card (the mock draws a flat card). |
| `r253_03_create_waiting_for_wifi`, `r253_04_videos_row_waiting_for_wifi` | 12 | Matches: the Wi-Fi-off mark on the tile, "· Waiting for Wi-Fi  Use mobile data", no dialog; on the card "Waiting for Wi-Fi", "4.2 GB to send", Use mobile data and Remove. |
| `r253_05_create_upload_failed`, `r253_06_videos_row_upload_failed` | 11 | Matches: red ring and "!", "· 1 didn't upload  Try again"; after Create the card says "1 didn't upload" with Try again, **Skip them**, Remove (R249 deviation 6 closed). |
| `r253_07_row_watching` | 08 (row 2) | Matches: the server's own line "Watching your videos (1 of 3)" with its real share as the bar and "About 15 min left" (from the quote's estimate at Create). |
| `r253_08_detail_watching` | 09 | Matches: the steps Uploaded (check), **Watching your videos** (the live ring), Writing your story, Making your video; the server's line once; "About 15 min left"; "You can leave the app. We will tell you when it is ready."; **Cancel video** at the foot. Differs: the big "Now" card of the mock is the existing Making screen (hero, title, live line) with the steps under it (deviation 4); the existing "Tell me when it's ready" switch stays. |
| `r253_09_row_writing`, `r253_10_row_making_cutting`, `r253_11_row_unknown_phase` | (spec 3.13) | Writing; Making with "Cutting the best moments (0 of 8)" as one quiet line; a phase the app does not know leaves the card as it is. |
| `r253_12_cancel_confirm` | (spec 3.12) | One confirmation: "Cancel this video?" "Your credits come back." Cancel video / Keep going. |
| `r253_light_c1..c6`, `r253_large_c1..c6`, `r253_es_c1..c6` | 07, 08, 09, 12 | The same six screens (c1 Create with the 20-minute video uploading, c2 its Videos row, c3 Create waiting for Wi-Fi, c4 its row, c5 the row watching, c6 the detail) in **light**, at **200% text** (the detail scrolls, nothing is cut, the actions stay reachable) and in **Spanish** ("Viendo tus videos (1 de 3)", "Faltan unos 15 min", "Cancelar video"). |

## 6. Acceptance (spec section 7), re-marked

| # | Item | Result |
|---|---|---|
| 14 | A video of any length (6 s, 20 min, 2 h) shows no warning about its length when within limits | **pass** (a 20-minute video: no line at all; over the server's limits: the honest line with the numbers) |
| 15, 16 | No question; uploads start when attached | **pass** for photos, short clips, whole videos |
| 17 | Metered and Wi-Fi hold, "Use mobile data", no modal | **pass** also for whole videos (one shared rule, bytes counted together) |
| 18 | Create before uploads end, Videos row at once with "Uploading N%" first | **pass** for photos, short clips AND whole videos (R249 deviation 1 closed) |
| 19 | Kill and resume | **partial**: a whole video resumes from the last part (service, or the worker); the draft's photos and short clips do not outlive the process; a picked file is readable while the process lives (finding 5) |
| 20 | Removing cancels the upload and deletes the copy | **pass** (a whole video: the upload stops, a transient copy is deleted; a duplicate of a My media video never is) |
| 26 | Trim reachable, never required | **partial**: not for whole videos (no per-item range in the contract) |
| 27 | After Create the Videos row shows the phases of 3.13; the detail lists only the phases that apply | **pass** (no "Watching" step for a photo-only video; unknown phases tolerated) |
| 28 | "Your video is ready" notification; "waiting for Wi-Fi" notification after 30 minutes | **pass** (the ready one existed; the Wi-Fi one is new, once per wait, with Use mobile data) |
| 29 | A failed item: "N didn't upload", Try again, Skip them after Create | **pass** |
| 31 | `left_out_line` once; "What we used" sheet | **partial**: the line (R249); no sheet (the server gives counts only) |
| 32 | 48 dp, TalkBack labels, polite announcements at 25/50/75/100 | **pass by construction and tests** (live regions, `QuarterAnnouncer`, row labels); no TalkBack run |
| 33, 34 | 200% text, dark and light | **pass** (captures) |

## 7. Known gaps and notes for iOS and web

* **The picker's access to a video ends with the process** (finding 5): a whole upload survives leaving the app and a swipe from the recents (foreground service), not the system killing the process or a reboot. The next step is a persistable grant (`ACTION_OPEN_DOCUMENT`) for videos or reading through `MediaStore` with the media permission. A short clip is not kept at all (as before) and says "didn't upload / Skip them".
* **Draft photos while the app is closed**: not built (the composer's queue). The same worker could carry them (the saved request's own upload does).
* **Edit and send again**: a whole video that was READY comes back as a library video (its transient copy is still on the server for 7 days); one still going up is not restored.
* A transient copy that is still uploading cannot be deleted from the server (no row yet): the server's sweeper abandons it.
* The `phase` text of an unknown phase is shown nowhere (the card is left as it is); only its counts are read.
* The server's `transient_full` sentence is English only: the app words it.
* **iOS, copy**: `WholeRules.isWhole` (the flag, `light_seconds`, unknown length goes whole); `RawInit.transient` and `RawSlot.Duplicate` (use the item's id, delete only an item whose JSON says `transient: true`); `RawProblem.TransientFull/TooLong/TooBig` and their words; `MediaWait` / `WaitState` / `MediaWaits.take`: the saved request holds its videos as waits and takes them as they get ready, sends Create when none is left, and offers Try again and Skip them; `ProgressPhases.rows` (the steps; the Watching step only for a video made with videos) and `overlay` (the server's line as it is, the real share as the bar, "Cutting the best moments" as a quiet line); `EtaLine.left` (the time only from the quote's `eta.high` at Create, rounded like the Create line, the "Taking longer than usual" line past it); `WifiWait.due` (30 minutes, once per wait). The URLSession background upload (R252's plan) gives the iPhone the kill-survival the Android picker cannot.
* Web: no Wi-Fi rule and no background; a whole video is a plain multipart upload with `transient: true`; the rest (phases, the time line, Cancel with one confirmation) is the same.
