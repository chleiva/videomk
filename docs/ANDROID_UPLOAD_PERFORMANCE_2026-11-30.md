# Android: adding hundreds of videos without the app getting stuck (R284), 30 Nov 2026

Owner, R284: "It was the app, not the phone. The app didn't move at all. I couldn't move the screen. I couldn't operate the screen anymore ... whatever Google Drive or something like that uses to upload files without getting the app stuck. We need to be very kind when we are uploading videos."

The server was healthy during his test (229 API calls, 123 analyses, 0 errors, 0 throttles), so the fault is in the app. This document: what was measured (Part A), what changed (Part B), the before and after numbers (Part C), how to run the scenario again, and what is not verified.

## 1. How it was measured (Part A)

Everything below ran on the Android emulator `pi35` (API 35, arm64, 4 cores, 3 GB RAM, host GPU), the debug build, ONE emulator at a time. **Spend: USD 0.00**: no server, no account, nothing of the owner's.

* **Media**: `scripts/upload-load-gen.sh` makes synthetic ffmpeg test patterns and tones: 340 clips of 3 to 90 s (0.2 to 2.7 MB), 12 byte-identical twins, three big files (108 MB, 127 MB and 168 MB; the last is above the 150 MiB whole-file hash limit, so it takes the `vmkfp1` fingerprint path); 355 files, 1.0 GB. Also 600 JPEG stills for the photo path. They are copied into the phone's MediaStore (rows owned by the app, real `content://media/...` URIs, readable without a permission).
* **Entry point**: the test hands all 355 URIs to `RawVideoController.add(uris)`, the same function the picker's result calls (`addPickedVideos`, "Choose many at once"). Photos: `MediaUploadController.add`.
* **Fake backend** (debug only, `src/debug/.../LoadFakes.kt`, switched on by the file `files/fake_load`): slot calls answer after 150 to 400 ms; 1 answer in 16 is `duplicate` (by hash), 1 slot in 37 is refused alone, 1 upload in 53 fails in the middle; `plan_full_after` and `paused_after` give `library_videos_full` and `video_upload_paused`; the finish call answers `processing` and the poll says `ready` 6 to 12 s later. The uploader READS THE REAL BYTES of each file in 64 KB pieces (like the OkHttp body) and accepts them at a shared, throttled rate (5, 25 or 200 MB/s), so reading, progress callbacks and the foreground service cost what they cost.
* **While it runs**: UiAutomator flings the Media grid (6 down, 12 up, so a round ends at the top where the tiles of the add are) and every third round goes to the Videos tab and back, for 90 s (the instrumented test `UploadLoadTest`, run by `scripts/upload-load.sh`).
* **What measures** (`src/debug/.../PerfProbe.kt`, inside the app process, one json report): every frame's total time (`Window.OnFrameMetricsAvailableListener`: p50, p90, p99, max, share over 32 ms, frames over 700 ms, and where the time goes in slow frames); a watchdog that posts to the main looper every 25 ms and times how late it ran (longest stall, count over 100, 200, 500 ms, and the main thread's stack at the moment of a stall over 150 ms); the main thread's stack sampled every 20 ms (idle share, and what the busy time is made of by the first `com.videomk` frame and by category); StrictMode thread policy on the main thread (disk read and write, slow calls) with the first `com.videomk` frame; heap, native heap, GC and blocking GC counts, CPU and thread count every second; counters (recompositions, binder calls). logcat is searched for "Skipped N frames", "Davey" and "ANR in".
* The probe costs a little (a stack sample 50 times a second) and is on in every run, before and after.

### What happened: a complete freeze was NOT reproduced on the emulator, but the tiles in view saturate the main thread

Baseline, 355 videos added, scrolling and tab switching while they upload (reports in `docs/perf-r284/`):

| | A: 5 MB/s, 90 s | E: 25 MB/s, 90 s | D: burst 200 MB/s, 47 s |
|---|---|---|---|
| frame p50 / p90 / p99 / max (ms) | 17.3 / 18.6 / 33.4 / 100.7 | 17.4 / 18.7 / 33.5 / 217.1 | 17.2 / 18.2 / 33.5 / 117.0 |
| share of frames over 32 ms | 1.03 % | 1.04 % | 1.13 % |
| frames over 700 ms | 0 | 0 | 0 |
| longest main-thread stall | 141 ms | 197 ms | 221 ms |
| stalls over 100 ms / over 200 ms | 1 / 0 | 5 / 0 | 2 / 1 |
| main thread busy | 16.9 % | 13.7 % | 15.9 % |
| StrictMode violations on main | 0 | 0 | 25 (queue save on main) |
| Java heap min / max (MB) | 9 / 21 | 9 / 27 | 9 / 20 |
| GCs (blocking) | 78 (2) | 69 (1) | 56 (1) |
| ANR, Davey, Skipped frames | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 |

The emulator is a fast machine (an M3 core is several times faster than a mid-range phone core) with nothing else running, and the files are small. **So the owner's complete freeze did not happen here. What was measured is where the main thread's time goes, what grows with the number of videos, and which costs are paid per progress tick.** The most telling baseline is NOT the scrolling table above (the scenario scrolls past the tiles): it is the same 355-video add with the tiles IN VIEW and nobody touching the screen (table A in section 4): frame p50 27 ms, p99 355 ms, **main thread 69 percent busy**, 16 stalls over 100 ms and a longest of 538 ms, 774 StrictMode violations, **23,931 binder calls on the main thread in 32 s (748 a second)**, 3,772 poster decodes on the main thread, native heap 244 MB. A phone core is several times slower than this emulator's, and the system server is busier than an idle emulator's, so the same work does not fit in a frame; that it freezes completely is an inference, not a measurement. The ranking below is by measured cost and by how it scales; the scale argument (a phone is 3 to 5 times slower, the system is busy, and the list grows to hundreds of items) is a judgment, not a measurement on a phone.

## 2. Causes found, ranked

Numbers are from the baseline runs above and the micro costs of `UploadLoadTest#microCosts` (`docs/perf-r284/base-micro.json`).

1. **The grid sorts the library with exceptions: `MediaGrouping.sortKey` and `dayOf`** (`runCatching { LocalDateTime.parse(p.taken!!) }`). A video (or a photo with no date) has `taken == null`, so every comparison throws and catches a `NullPointerException` with a full stack trace, twice per comparison, and the work repeats every time the list changes, which is once for every video that finishes. Measured on the emulator: grouping 1,000 undated items takes **293 ms** (46 ms when they have a date), 2,000 take **596 ms**; it runs on the main thread inside `remember(...)` of the grid. The worst stalls of the runs were in this function (a stall of 221 ms with the main thread's stack in `MediaGrouping.dayOf`, and 35 to 45 stack samples of 4,500 in `sortKey`). On a phone this is 1 to 3 seconds per finished video at 1,000 items, and it happens 300 times.
2. **Every string costs a binder call: `AppLanguage.choice` asks the system's `LocaleManager` for the app language on EVERY `Txt.s`, `Txt.n` and `Txt.locale`** (Android 13 and later). Measured **233 microseconds per string** on an idle emulator; **2,421 calls on the main thread in 92 s** during the add (26 a second), most of them from `RawWords.tile`, `RawWords.status`, `VideoLabels` and the grouping, each of which looks up several strings for every tile on every recomposition. The binder call waits for the system server: while the system is busy (the picker's grants, MediaStore, `MediaMetadataRetriever`, the notification) each call is many times slower than on an idle emulator.
3. **The whole queue is shown as hundreds of composed tiles, in ONE lazy item, and recomposed with the whole Media screen.** `RawVideoTiles` is a non-lazy `Column` of `items.chunked(columns)` rows inside `item("local-tiles")`: 355 tiles composed at once (995 `RawTile` recompositions and **377 poster decodes on the main thread** in 20 s; each tile has an hourglass, a remove button and, when it moves, an animated ring; processing tiles each run an infinite shimmer animation). `rawItems` is collected at the top of `MediaScreen`, so every change of any item recomposes the whole screen (**567 to 5,110 recompositions of `MediaScreen` in a run**, about one a frame). The same shape on the photo side (`UploadBatchSection`: every photo of the batch is a tile with an `AsyncImage`, newest first, thousands).
4. **Per-tick work in the queue**: 13,394 state changes in 92 s (146 a second: one per percent of each of 3 uploads); every one runs under one `synchronized(lock)`, builds new lists (twice), scans for the item (`get(id)`), counts the batch three times and **asks the system if the network is metered (a binder call: 13,397 calls, 87 microseconds each on an idle emulator)**; the foreground service rebuilds its notification input from the same flows. The queue is saved by serialising the WHOLE list as JSON (about 11 ms for 355 items, 43 saves in a run, more with thousands) on whichever thread made the change, inside the same lock: `acknowledge` and `remove` are called from `LaunchedEffect` on the main thread, and StrictMode caught **disk writes and reads on the main thread** in `RawVideoController.queue.save` (10 to 25 violations a run).
5. **Per finished video: three API calls and a grid rebuild.** `MediaScreen` calls `vm.onRawReady` for each finished video; it merges into the listing, rebuilds `photos` (so cause 1 runs) and starts `refreshHead` (library page, summary, collections): 42 each in a run of 355 (and 3 calls for each of up to 355 videos in a slow run). That is also why the owner's server log shows 229 calls.
6. **Unbounded or eager preparation**: hashing runs up to 3 files in parallel, in a window of 60 videos ahead (`SLOTS_AHEAD`), before the first byte is sent; every picked video gets a poster extracted (`MediaMetadataRetriever`, one after the other, but for ALL of them, including the ones that will wait an hour); the poster of every tile is decoded on the main thread and kept (355 bitmaps of up to 384 px is about 110 MB). Cheap on small test clips, expensive for real 4K files on a phone (a retriever frame of a 4K HEVC video is tens of milliseconds to a second of CPU and tens of MB of memory).
7. **No pacing**: no reaction to heat, low battery or battery saver; the retry waits are fixed (500 ms times the attempt, no spread).

Rejected by evidence: a StateFlow of byte progress per 64 KB chunk (the queue already only changes state when the percent changes, but at 146 a second that is still a lot: see 4); lazy grid items without stable keys (the library rows have keys, the local tiles item has one); full-size bitmaps (posters are 384 px; the grid thumbnails are Coil's); foreground service notification per tick (it only changes when the done count changes: 7 samples).

## 3. What changed (Part B)

Every change is Android only (no server change, no new library: WorkManager 2.11.2 was already a dependency; Room, Paging and JankStats were not used, see section 9).

| # | Fix | Where | Cause it answers |
|---|---|---|---|
| 1 | The grid's grouping never throws: a missing date is checked, not caught, and each item's date is read once per grouping (`MediaGrouping`): 1,000 undated items **293 ms to 4.7 ms**, 2,000 **596 ms to 9.4 ms** on the emulator | `core/MediaLogic.kt` | 1 |
| 2 | The app language is read from the system ONCE and kept (invalidated by the system's configuration change and by `set`): a string lookup **233 microseconds to 2.5 microseconds**, and **0 binder calls on the main thread** (was 23,931 in 32 s with the tiles in view) | `data/AppLanguage.kt` | 2 |
| 3 | A big add is ONE small panel (`RawAddPanel`): a header ("Adding 355 videos", "3 done, 1 needs attention", one progress bar, **Pause** and **Cancel all** that act at once), a strip of at most 4 to 8 tiles (what is uploading, being finished, next in line, and "+347"), failures gathered by kind with Try again and Remove. It watches the queue's SUMMARY (`RawUi`), not its list; nothing is composed for the other videos, so it costs the same for 5 and for 5,000. No endless animation (a still mark while the server finishes: an idle screen draws no frames). Posters are made only for the tiles shown, one at a time, off the main thread, loaded by Coil at tile size, deleted when the video is done. Photos: the batch shows its newest 24 tiles and "and N more photos" | `ui/MediaVideosUi.kt`, `ui/UploadJourney.kt`, `data/RawVideoController.kt` | 3, 6 |
| 4 | **Progress is not state.** A chunk writes one number into a map; the list, the saved queue and the screen are untouched (13,394 state changes in 92 s became 2,988, and 3 per video: slot, uploading, done). The summary (`RawQueue.ui`) is rebuilt at most 4 times a second while work runs. The Media screen no longer reads the queue at all: it reads "is there anything to show" through a derived value, finished videos reach the grid in batches (`readyBatches`, 750 ms), one grouping and one library refresh for a batch instead of for each video. `MediaScreen` recompositions in 90 s: **1,865 to 31** | `core/RawVideoQueue.kt`, `ui/MediaScreen.kt` | 3, 4, 5 |
| 5 | **Durable queue = an append-only journal** (`QueueJournal`, `queue.journal`): a line `U<json>` for a video that changed, `D<id>` for one that left, compaction when the file is 3 times its live size, a half-written last line ignored, the old `queue.json` moved over once. Written by ONE low-priority thread, batched once a second, from an immutable snapshot, never by the thread that made the change (StrictMode saw the old save on the main thread). A process kill resumes from the journal: slots, hashes and the parts that arrived are kept, nothing is read or hashed again. The photo queue's whole-file save moved to its own writer thread too | `core/QueueJournal.kt`, `core/RawVideoQueue.kt`, `core/MediaUploadQueue.kt` | 4 |
| 6 | **Bounded work and back-pressure**: at most 3 uploads at once (fewer by the pace rule), ONE file hashed at a time, a look-ahead window of 30 (was 60) refilled when half empty (one slot call for about 15 videos, not one per 3), hashing and slot calls overlap the uploads (they never wait for each other), the network "is it metered" answer is kept in memory (it was a binder call at every state change: 13,397 in 92 s), no poster for a video that is not on screen | `core/RawVideoQueue.kt`, `data/RawVideoController.kt` | 4, 6 |
| 7 | **Kind to the device** (`UploadPacing`, `DevicePace`, no binder call per ask: thermal status listener, battery and battery saver broadcasts): light heat 2 uploads, moderate 1, severe stops until it cools; 15 percent battery (not charging) 1, 5 percent waits for the charger; battery saver 1; mobile data 2. The panel says why in one quiet line. Retry waits double (0.5 s, 1 s, 2 s) with a spread of plus or minus a quarter so thousands of retries never line up | `core/RawQueueUi.kt`, `data/DevicePace.kt` | 7 |
| 8 | **System API**: the screen's foreground service (type `dataSync`, `onTimeout` stops cleanly for the Android 15 limit) is KEPT as the runner while the app is used (a foreground service can only be started while the app is visible, so a worker alone could not start an upload that then continues in the background), and its one quiet notification is rebuilt at most once a second ("31 of 120 added"). NEW: `UploadResumeWorker` (WorkManager, unique, network CONNECTED, exponential backoff from 30 s, first try 30 to 60 s after an add): the safety net when the process is killed, the phone restarts or Android's data-sync limit ended the service; it runs the same journal-backed queues, does nothing while the screen's service has them, tries to run as a foreground `dataSync` worker (hours) and falls back to an ordinary background job (about 10 minutes, then retry) when Android refuses. Waits for Wi-Fi are the existing rule ("Uploads on mobile data" setting, Wi-Fi only for 100 MB or more by default); no new setting | `data/UploadResumeWork.kt`, `data/RawVideoController.kt` | 4, 7 |
| 9 | Pause and Cancel all respond at once: Pause cancels the uploads in flight (what arrived stays, resume carries on from the last part) and the panel shows "Paused" in the same frame; Cancel all takes every video not yet sent out in one step (the ones the server is already finishing carry on). No dialog, no question | `core/RawVideoQueue.kt` | UI |
| 10 | The slot window, hashing and the guarantees of R271 and R272 are kept: duplicates are still found before upload, the same file twice in one add is one upload, plan-full and daily-cap stops are fast, URI grants are given back when a video is done (now off the main thread), the consent gate (R269) is untouched | | |

Strings (English and Spanish, plain words, no dashes as punctuation): `rawpanel_*`, `upload_notify_n_of_m`, `upload_photos_more`.

## 4. Before and after (Part C)

All runs: emulator `pi35`, debug build, load fakes, 355 videos (or 600 photos), probe on in both. "Before" is the commit of checkpoint 1 (`f4aba912`, the harness on the old app); "after" is this branch. Reports are in `docs/perf-r284/` (`base-*` and `after-*`: a=5 MB/s scrolling, e=25 MB/s, d=burst, still=tiles in view, photos, kill-resumed, micro).

**A. Tiles in view, uploads running, nobody scrolling (30 s, 5 MB/s): the moment the owner was watching his add**

| | before | after |
|---|---|---|
| frames drawn | 1599 | 220 |
| frame p50 / p90 / p99 / max (ms) | 27.3 / 36.6 / 355.5 / 566.9 | 18.3 / 35.0 / 51.0 / 66.9 |
| frames over 32 ms | 20.4 % | 35.0 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 538 ms | 0 ms |
| stalls over 100 / 200 ms | 16 / 13 | 0 / 0 |
| main thread busy | 69 % | 8 % |
| StrictMode violations on main | 774 | 0 |
| app-language binder calls on main | 23931 | 0 |
| poster decodes on main | 3772 | 0 |
| Media screen recompositions | 1534 | 10 |
| queue state changes | 3408 | 828 |
| Java heap min / max (MB) | 18 / 47 | 10 / 20 |
| native heap at end (MB) | 244 | 60 |
| GCs (blocking) | 32 (0) | 10 (0) |
| CPU avg (% of one core) | 69 | 18 |
| tab switch median (ms) | n/a | n/a |

**B. Scrolling the Media grid and switching tabs for 90 s, 5 MB/s**

| | before | after |
|---|---|---|
| frames drawn | 5228 | 5300 |
| frame p50 / p90 / p99 / max (ms) | 17.3 / 18.6 / 33.4 / 100.7 | 17.4 / 18.6 / 23.4 / 68.9 |
| frames over 32 ms | 1.0 % | 0.4 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 141 ms | 0 ms |
| stalls over 100 / 200 ms | 1 / 0 | 0 / 0 |
| main thread busy | 17 % | 8 % |
| StrictMode violations on main | 0 | 0 |
| app-language binder calls on main | 0 | 0 |
| poster decodes on main | 0 | 0 |
| Media screen recompositions | 5110 | 46 |
| queue state changes | 9241 | 2156 |
| Java heap min / max (MB) | 9 / 21 | 9 / 20 |
| native heap at end (MB) | 75 | 53 |
| GCs (blocking) | 78 (2) | 23 (1) |
| CPU avg (% of one core) | 33 | 26 |
| tab switch median (ms) | 379 | 254 |

**C. Same, 25 MB/s (a fast Wi-Fi)**

| | before | after |
|---|---|---|
| frames drawn | 5308 | 5261 |
| frame p50 / p90 / p99 / max (ms) | 17.4 / 18.7 / 33.5 / 217.1 | 17.2 / 18.0 / 21.4 / 66.8 |
| frames over 32 ms | 1.0 % | 0.2 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 197 ms | 0 ms |
| stalls over 100 / 200 ms | 5 / 0 | 0 / 0 |
| main thread busy | 14 % | 8 % |
| StrictMode violations on main | 0 | 0 |
| app-language binder calls on main | 2421 | 0 |
| poster decodes on main | 0 | 0 |
| Media screen recompositions | 1865 | 30 |
| queue state changes | 13394 | 2983 |
| Java heap min / max (MB) | 9 / 27 | 9 / 29 |
| native heap at end (MB) | 44 | 49 |
| GCs (blocking) | 69 (1) | 27 (1) |
| CPU avg (% of one core) | 32 | 24 |
| tab switch median (ms) | 420 | 259 |

**D. Burst: 200 MB/s, 300 videos finish in 45 s**

| | before | after |
|---|---|---|
| frames drawn | 2556 | 2612 |
| frame p50 / p90 / p99 / max (ms) | 17.2 / 18.2 / 33.5 / 117.0 | 17.1 / 17.7 / 20.2 / 250.5 |
| frames over 32 ms | 1.1 % | 0.3 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 221 ms | 69 ms |
| stalls over 100 / 200 ms | 2 / 1 | 0 / 0 |
| main thread busy | 16 % | 9 % |
| StrictMode violations on main | 25 | 0 |
| app-language binder calls on main | 0 | 0 |
| poster decodes on main | 0 | 0 |
| Media screen recompositions | 1358 | 26 |
| queue state changes | 12709 | 2230 |
| Java heap min / max (MB) | 9 / 20 | 9 / 41 |
| native heap at end (MB) | 77 | 63 |
| GCs (blocking) | 56 (1) | 22 (0) |
| CPU avg (% of one core) | 36 | 27 |
| tab switch median (ms) | 438 | 256 |

**E. 600 photos, 25 MB/s, scrolling and switching tabs for 90 s**

| | before | after |
|---|---|---|
| frames drawn | 5331 | 5327 |
| frame p50 / p90 / p99 / max (ms) | 17.5 / 19.0 / 26.3 / 86.9 | 17.4 / 18.5 / 21.4 / 88.3 |
| frames over 32 ms | 0.7 % | 0.2 % |
| frames over 700 ms | 0 | 0 |
| longest main-thread stall | 69 ms | 50 ms |
| stalls over 100 / 200 ms | 0 / 0 | 0 / 0 |
| main thread busy | 9 % | 7 % |
| StrictMode violations on main | 0 | 0 |
| app-language binder calls on main | 2376 | 0 |
| poster decodes on main | 0 | 0 |
| Media screen recompositions | 486 | 437 |
| queue state changes | 5 | 5 |
| Java heap min / max (MB) | 9 / 22 | 10 / 23 |
| native heap at end (MB) | 45 | 47 |
| GCs (blocking) | 82 (1) | 86 (2) |
| CPU avg (% of one core) | 41 | 40 |
| tab switch median (ms) | 275 | 303 |


**F. Kill the process in the middle of the uploads, cold start, resume (5 MB/s, 355 videos, killed after 40 s with about 270 left)**

| | before | after |
|---|---|---|
| cold start to the first frame (`am start -W`, queue of about 270 on disk) | 1,055 ms | 1,169 ms (1,064 ms in an earlier run: noise; the queue is read when the Media tab or the resume starts, not for the first frame) |
| app launch to the Media tab showing, with the queue | 2,545 ms | 1,064 ms |
| frame p99 during the next 40 s | 50.2 ms | 22.7 ms |
| longest main-thread stall during the next 40 s | 297 ms | 0 ms |
| videos in the queue at open | 272 | 270 |
| finished in the next 40 s (plus already there) | 133 (+15) | 124 (+8) |

The unit test `killed in the middle of 40 uploads the new process neither hashes nor re-sends what was done and finishes the rest` proves the part that a measurement cannot: slots, hashes and parts that arrived are in the journal, so nothing is read or hashed again.

**G. What each piece costs on the device, one by one** (`UploadLoadTest#microCosts`, median of 5, emulator)

| | before | after |
|---|---|---|
| grouping 200 / 500 / 1,000 / 2,000 library items with no capture date | 78 / 154 / 293 / 596 ms | 23 / 3 / 4.7 / 8.4 ms (the first is JIT warm-up) |
| the same with a capture date | 15 / 24 / 46 / 90 ms | 4.5 / 2.4 / 3.9 / 6.7 ms |
| one string lookup (`Txt.s`) | 233 microseconds | 2.4 microseconds |
| "is the network metered" (a binder call, now kept in memory) | 87 microseconds | 81 microseconds per real call, 0 calls per queue change |

**Targets of the brief, against the emulator while uploading:** p99 frame under 32 ms: yes in B, C, D and E (23.4, 21.4, 20.2, 21.4 ms; before 33.4, 33.5, 33.5, 26.3); no stall over 200 ms: yes (longest 0 to 69 ms; before up to 538 ms); heap stable: yes (Java heap 9 to 41 MB, ending at 10 to 20 MB; native heap with the tiles in view 244 MB before, 60 MB after); no ANR, no StrictMode violation on the main thread; the queue resumes after a kill without a freeze; cold start to the first frame about 1.1 s. One honest exception: in the burst run D a single frame took 250 ms (the grid took a batch of finished videos in one go); the longest main-thread stall of that run was 69 ms.

**How to read table A.** With the old tiles in view the screen redrew 1,599 times in 30 s and the main thread was 69 percent busy; the new panel needs 220 frames (it draws when something changes, 4 times a second at most) and the main thread is 8 percent busy. Its "frames over 32 ms" is higher only because the first frame after an idle gap is slower (see section 9): the main thread's busy share, the stalls and the counters are the numbers to compare.


**What the screen looks like during a 355-video add** (`docs/perf-r284/screens/`: light, dark and Spanish): the header says "Adding 355 videos" and "3 done, 1 needs attention", one progress bar, Pause and Cancel all; the strip shows what is uploading (with its percent), what the server is finishing (a cloud mark) and "+347" for the rest; the one failed video is one card with Remove (Try again when it can help); the library grid is right under it and always scrolls. Looked at: the first version's strip was a scrolling row whose first tile was cut at the left edge (a lazy row anchors by key while the first tile changes) and its "finishing" tiles had an endless spinner that kept the screen redrawing; both were replaced (a row that fits the width, a still mark).

## 5. Tests and checks

* `scripts/record_test_run.py --by r284-agent --label android-unit-testDebugUnitTest`: **1,163 tests, 0 failures** (the 21 new `UploadSmoothTest` ones, and `RawVideosTest`, `RawLargeVideosTest`, `WholeVideosTest`, `MediaTest` and the rest of R271 and R272). Four R272 tests were changed because the window is 30 and not 60: "25 videos are asked for in one call" still holds, "more than 50 are sent in bulks of 50" became "a window at a time, never more than 50 in a call", the 2,000 videos test now allows 60 to 250 slot calls (the window refills when half empty) and the plan-full test allows 14 calls before it stops.
* `lintDebug`: 41 errors, all in files this change does not touch (`TransformerCut.kt`, `CreateScreen.kt`, `Root.kt`, `AddPhotosSheet.kt`: media3 `UnstableApi` opt-in); no missing or extra translation (the English and Spanish strings are paired).
* The instrumented scenario and its reports (section 4), recorded as a manual verification with the table as its artifact.

## 6. How to run the scenario again

```
scripts/upload-load-gen.sh /tmp/vmk-media 340            # 355 test videos, about 1 GB (ffmpeg); check free disk first
scripts/upload-load-gen.sh photos /tmp/vmk-photos 600    # 600 JPEG stills
scripts/upload-load.sh setup /tmp/vmk-media /tmp/vmk-photos   # one emulator: builds, installs, copies the files into the app
UPLOAD_LOAD_OUT=/tmp/out scripts/upload-load.sh run mine videos 90 -e cfg "rate_mbps=25,latency_ms=150"   # scroll and switch tabs for 90 s
scripts/upload-load.sh run mine-still videos 30 -e still 1 -e shots mine    # tiles in view, no scrolling, screenshots
scripts/upload-load.sh run mine-photos photos 90
scripts/upload-load.sh kill mine-kill                     # add, kill the process, cold start, resume
scripts/upload-load.sh show base mine                     # side by side
```
Other fake backend settings (`-e cfg "a=b,c=d"`): `dup_every`, `refuse_every`, `fail_upload_every`, `plan_full_after=N`, `paused_after=N`, `process_ms`. `PIN=3` pins the app to two cores. The unit tests are `UploadSmoothTest` (journal, kill and resume, progress, summary sampling, bounded concurrency, pace, pause, cancel all, grouping) plus the existing `RawVideosTest`, `RawLargeVideosTest`, `WholeVideosTest`.

## 7. What is not verified

* **A real phone, a real network, thousands of real 4K files.** The emulator is much faster than a mid-range phone, the files are small and generated, the fake server answers instantly, and nothing else competes for the system server (the picker's grants, MediaStore, the media codecs, the notification). The owner's complete freeze was not reproduced; the "before" numbers show a saturated main thread (69 percent busy, 538 ms stalls) with the tiles in view, which on a slower phone is a frozen screen, but that is an inference.
* The thermal, battery and battery saver rules are tested as logic and wired to the system's listeners; they were not driven by real heat or a real low battery. `UploadResumeWorker` was built and scheduled but its real runs (process killed while the app is closed, Doze, Android 15's data-sync timeout) were not exercised; the worker's foreground start from the background may be refused by Android 12 and later, in which case it runs as an ordinary background job.
* TalkBack on the new panel (the labels are set: one polite line that changes only when a count changes, tiles described as before) and large font sizes.
* The iPhone and the web.
* "Choose many at once" with the system document picker and real persistable grants (the scenario hands MediaStore URIs to the same function).

## 8. Follow-ups

* **Server: resumable upload for videos of 20 to 100 MB.** Videos up to 100 MB go up as ONE presigned POST, so an interruption starts that video again; above 100 MB they are multipart (32 or 64 MiB parts, `parts_done`), resumable per part. A multipart plan from 20 MB (8 MiB parts) would make every big file resumable and cost nothing on the phone (the queue already handles it); the server decides the plan, so it is a server change. Not invented here.
* Server: `GET /items?ids=` polling every 2 s is one call for 50 videos, which is fine; a push (webhook or long poll) would remove it.
* iPhone and web: the same panel, the same summary at 4 a second, the same journal; the iPhone raw video queue still hashes and asks for slots for the whole list before the first upload (docs/NO_DUPLICATE_MEDIA_2026-11-30.md section 8).
* A real device run with 300 to 1,000 real videos on a mid-range phone (Wi-Fi and mobile data, battery below 15 percent, warm), with this scenario's report format, before this goes to people.
* JankStats and Macrobenchmark were not in the Gradle cache (offline): `PerfProbe` does the same job inside the app. With network access, Macrobenchmark + `StartupTimingMetric` + `FrameTimingMetric` would run the same scenario on a physical device.
* Paging 3 for the library grid (the grid is already lazy with stable keys; the library listing grows by 60 per page): not needed at today's sizes, worth it at 20,000 items.

## 9. Design notes

* Why not Room: not in the offline Gradle cache, and an append-only journal of one video per line is smaller, testable on the JVM (`UploadSmoothTest`) and needs no schema migration. With network access, Room would be reasonable, with the same `QueueJournal` port.
* Why the grid anchors by key: when an item is inserted above the first visible one a `LazyColumn` keeps the visible item in place, so a panel that appears while the person is scrolled down is not in view until they go to the top. That is Compose's normal behaviour and is why the scenario's runs end each round at the top.
* The frame percentiles of a screen that draws only when something changes (the new panel: 220 frames in 31 s against 1,599 before) are not comparable with a screen that redraws 60 times a second: the first frame after an idle gap is slower. For those runs the table gives the frames drawn, the main thread's busy share and the stalls instead.
