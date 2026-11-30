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

### What happened: a freeze was NOT reproduced on the emulator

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

The emulator is a fast machine (an M3 core is several times faster than a mid-range phone core) with nothing else running, and the files are small. **So the owner's complete freeze did not happen here; what was measured is where the main thread's time goes, what grows with the number of videos, and which costs are paid per progress tick.** The ranking below is by measured cost and by how it scales; the scale argument (a phone is 3 to 5 times slower, the system is busy, and the list grows to hundreds of items) is a judgment, not a measurement on a phone.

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

## 3. Not part of the baseline but found

* `RawUploadService` and the photo queue both start the same foreground service; the Android 15 `onTimeout` is handled (clean stop, resume on open), but nothing resumes the queue while the app is closed (`START_NOT_STICKY`), and there is no network constraint, no backoff with spread, no thermal or battery rule.
