# Long 4K/60 phone videos in My media (R216, 29 Nov 2026)

**Status: backend, Android, iOS and web changed on branch `media-large-upload`; deployed to QA (22:04Z) and live-checked on QA (section 8b). Production not deployed.**
Trigger: the owner tried to add a 16:51 video from his Android phone (4K, 60 fps) and got "This video is larger than 2 GB. Try a smaller one."
Builds on `docs/MEDIA_VIDEOS_RAW_2026-11-29.md` (R186: the library stores the video as it is, multipart, ranged reads).

## 1. What was wrong (plain words)
* The 2 GB limit was one number on the server (`MAX_FILE_BYTES`), repeated as a default in the web app and in two sentences in the Android app. A phone records 4K at 60 fps at **400 to 700 MB a minute**, so 16:51 is **about 7 to 11 GB**.
* Raising only that number would not have been enough. Four more limits sat behind it: the video **length** (10 minutes, checked after the upload and again when a part of the video is chosen for Create), the plan's **video space** (Pro 20 GB: three such videos), the **size of one answer** carrying 32 MiB part links, and **links that last 2 hours** (a 10 GB upload on a slow line outlives them, and a big file could only resume by reading the whole file again to hash it).
* Nothing in the analysis needed changing for size: the add reads the file **by range** from S3 (ffmpeg over a signed https link: the index, the first 5 seconds, three single frames), it never downloads it, and it makes no transcript (the 5 seconds of sound are extracted only when a video is made, R186).

## 2. Every limit found, and its new value
| Where | Old | New | Why |
|---|---|---|---|
| Server, size of one file (`library_video.MAX_FILE_BYTES`, shown to apps as `summary.videos.max_file_bytes`) | 2 GB | **20 GB** | 10 to 11 GB is a normal 16-minute 4K60 clip, 20 GB leaves room for 30 to 50 minutes; same ceiling as the long-video summarization upload (`lv.err.too_big`: 20 GB). S3 multipart takes 5 TB and 10,000 parts (20 GB = 299 parts of 64 MiB) |
| Server, length (`vidup.LIBRARY_MAX_SOURCE_SECONDS`, `summary.videos.max_seconds`) in the add check, the prepare step for Create, and the launcher's `start` of a library video | 10 minutes (600 s) | **4 hours** (14,400 s) | the file is read by range, so length costs nothing; 20 GB over 4 hours is still 11 Mbit/s. The Create *phone clip* path keeps its 10 minutes (R203, a different path) |
| Plan video space (`plans.PLANS[..].library_video_bytes`) | Free 1 / Pro 20 / Max 50 GB | **Free 1 / Pro 60 / Max 200 GB** | Pro now holds about nine 6.5 GB videos. The library total is unchanged (2 / 100 / 300 GB, shared with photos) |
| Single presigned POST vs multipart | POST up to 100 MB | unchanged | S3 would take a 5 GB single PUT; multipart is used above 100 MB |
| Multipart part size | 32 MiB | 32 MiB up to 2 GiB, **64 MiB above** (`part_size` from the slot, never a constant) | a 20 GB file is 299 links, not 597; files started before the change resume with the same parts |
| One answer carrying part links (Lambda response 6 MB, API Gateway 10 MB, about 1.5 KB a link) | 50 items x 64 links worst case 5 MB | at most **2,000 links per answer** (`MAX_LINKS_PER_ANSWER`); extra items answer `batch_full` and are asked in the next bulk; the first item is always let through | a bulk of 50 big videos would have broken the answer |
| Upload links | 2 hours, resume only by hashing the whole file | 2 hours; **`POST /items/{id} {links: true}`** gives fresh links for the SAME slot (same id, `parts_done`); apps renew them before a part when they are older than 100 minutes; up to **4** renewals (was 2) | a 20 GB upload on 10 Mbit/s takes 4.5 hours; no 20 GB hash on the phone |
| Unfinished upload, sweeper | gives the space back 12 h after the slot (even if still uploading) | 12 h after the **last time the app asked** (asking for links again counts) | a slow upload is not cut off |
| Hash on the phone | files up to 150 MB (bigger: the server fingerprints) | unchanged; apps no longer hash big files to resume | |
| Analysis function (`vidup-analyse`) memory / ephemeral disk / concurrency | 6 GB / 1 GB / 5 | unchanged (nothing is downloaded: the disk holds 5 seconds of frames) | |
| Analysis function timeout | 120 s | **240 s** | margin for a probe plus 4 ranged decodes of a 20 GB 4K HEVC file; each ffmpeg call keeps its own 60 to 90 s limit |
| `library_api` timeout 30 s, API Gateway 29 s | | unchanged | creating the multipart upload and signing 299 links takes well under a second; the **complete** of 299 parts is the one call to watch (live check) |
| Transcribe (2 GB / 4 h per file), Rekognition, Step Functions | | **not on this path** | the add makes no transcript and starts no state machine; the vision model sees ONE contact sheet; moderation is the free text-free check |
| DynamoDB item size, S3 Vectors | | unchanged | one ~1 KB row per video, one poster vector |
| Pixel limits (4096 px long side, 3840x2160, 120 fps) | | unchanged | 4K UHD at 60 fps passes. **Left**: DCI 4K (4096x2160 = 8.8 MP) and 8K phones are refused; a one-line change if wanted |
| Android upload call timeout per part | 15 min | unchanged | a 64 MiB part needs at least 0.6 Mbit/s |
| S3 lifecycle: abort incomplete multipart | 2 days | unchanged | an upload paused for more than 2 days starts again |
| Daily adds per account 300, bulk 50 | | unchanged | |

## 3. Design (what a person sees)
1. **Pick** any video. Small adds (under 1 GB together) ask nothing, as before.
2. **A file over 20 GB** is refused at once, on the phone, with the plain words: "This video is 24.8 GB. The most we can add is 20 GB." No call, no byte sent.
3. **From 1 GB together** a small sheet (iOS: a confirmation dialog, web: a dialog, Android: a bottom sheet) says: "Add 1 video?", "6.4 GB · About 27 min on this connection". The time is shown **only from a speed this phone measured on its own uploads** (a moving average of completed parts of 8 MiB or more); with no measurement it says the size only: never an invented number. On mobile data (Android `isActiveNetworkMetered`, iOS expensive or constrained) it adds "You are on mobile data. This will use 6.4 GB." and the buttons are **Add when on Wi-Fi** (primary), **Add now**, Cancel. On Wi-Fi: Add, Cancel. Web: Add, Cancel, and "Keep this tab open until it finishes."
4. **Wi-Fi only** is per video, saved with the queue: it waits (tile and one line say "Waiting for Wi-Fi", the foreground service does not run for it), stops between parts if the connection turns metered (what arrived is kept) and carries on when Wi-Fi returns. iOS also forbids cellular on the request itself. The web has no such mode (a browser cannot wait in the background).
5. **Resume**: parts are sent one at a time (3 videos at a time); the slot, the parts that arrived and their ETags are saved; after an app kill or old links the app asks `{links: true}` and carries on from the next part with the same id. If the server no longer has the slot (swept), the video starts again as a new one.
6. Plan messages: a file bigger than the plan's **whole** video space says so ("This video (6.0 GB) is bigger than all the video space in your plan (1 GB). Pro holds more.") instead of "your videos are full".

**Not built, and why**: the *optimised copy* (transcode to 1080p30 on the phone before upload, shown as a choice above 2 GB, never silent). It needs Media3 Transformer on Android and AVAssetExportSession on iOS, battery and heat tests, HDR and Dolby Vision handling and a decision whether the original is kept; none of it can be checked without a device. With Pro at 60 GB the case for it is weaker; revisit if owners hit the plan cap often. Free (1 GB) cannot hold a 6 GB video and says so with "Pro holds more".

## 4. Cost (list prices, eu-west-1)
Storage is S3 Intelligent-Tiering, written straight into it: $0.023 per GB-month for the first 30 days, $0.0125 for days 30 to 90, $0.004 after 90 days (instant access, no retrieval fee). Transfer in is free.
| Video | Month 1 | Days 30 to 90 | After 90 days |
|---|---|---|---|
| 2 GB | $0.046 | $0.025 | $0.008 |
| 6 GB (about 15 minutes of 4K60 HEVC) | $0.138 | $0.075 | $0.024 |
| 10 GB | $0.230 | $0.125 | $0.040 |
| 20 GB (the ceiling) | $0.460 | $0.250 | $0.080 |

**Processing per added video, whatever its size: about $0.004 to $0.006** (Lambda 6 GB x about 25 s = $0.0025; one vision verdict $0.0003 to $0.0007; one poster embedding $0.0005; S3 requests: PUT $0.005 per 1,000 parts, so $0.0015 for 20 GB; DynamoDB and ranged reads under $0.0001). Size changes only the PUT count.
**Plans**: a library at the new video cap costs, in the first month at the dearest rate, **Pro 60 GB $1.38 (9.2 % of $14.99)**, **Max 200 GB $4.60 (11.5 % of $39.99)**; after 90 days $0.24 and $0.80 a month. Free stays at 1 GB of video ($0.023): a 6 GB video is refused with the plan's words.
**Not free, and the real exposure: playback.** The detail answer signs the *original*; transfer out is $0.09 per GB after AWS's monthly free allowance, so one full play of a 6 GB original is about $0.54 (20 GB: $1.80). Previews read only the first seconds (about $0.001). A 720p proxy for playback would pay for itself after one full play of a 6 GB video (MediaConvert about $0.13 to $0.25 for 16 minutes, one-off) but is not built: decide with real usage.

## 5. Backend change list
`common/library_video.py` (20 GB, 4 h, the "bigger than your plan" message), `common/library_video_raw.py` (`part_size`, `link_count`, `MAX_LINKS_PER_ANSWER`, `batch_full`, `{links: true}`, last-asked time, hours in the too-long text), `common/vidup.py` (`LIBRARY_MAX_SOURCE_SECONDS`), `common/vidup_media.py` (`validate(info, max_seconds)`), `lambdas/vidup_analyse.py` (add and prepare use the library limit), `common/vidup_prepare.py` and `lambdas/sf_launcher.py` (start up to 4 h), `common/plans.py` (60 / 200 GB), `common/i18n.py` (en/es), `vidup_stack.py` (timeout 240 s). **No new API resource, method, table, bucket or permission** (the main stack stays at its resource count).
API additions (all on existing routes): `POST /users/{user}/library/items/{id}` with `{"links": true}` -> 200 `{status: "upload", id, upload, expires_in, parts_done}` for an unfinished slot of the caller (404 for anything else); bulk item error `code: "batch_full"`; `summary.videos.max_file_bytes` 20,000,000,000 and `max_seconds` 14,400.

## 6. Clients
| | What changed |
|---|---|
| Android | `RawVideoRules` (20 GB, 4 h, 1 GB confirm, 4 renewals), `RawAdvice.kt` (size, time, mobile-data line, speed average), `RawVideoQueue` (pre-check, Wi-Fi-only hold, `batch_full`, links by id, proactive renewal, speed learning), `MediaApi.rawLinks`, `VideoLibrary.maxFileBytes/maxSeconds`, `RawVideoController` (network callback, metered, offer flow), `RawOfferSheet` and the held tile/status in `MediaVideosUi.kt`, strings en/es. JVM tests: `RawLargeVideosTest` (21), `RawVideosTest` updated |
| iOS | `RawUploadAdvice.swift`, `RawVideoQueue.swift`, `RawVideos.swift`, `LibraryClient.rawLinks`, `VideoMK/RawUploads.swift` (`PathMeter`, offer, confirmation dialog, no cellular for Wi-Fi-only requests), `MediaView`, `AddPhotosSheet`, `VideoViews`, strings en/es. Package tests only (no simulator); **the app target was not built** |
| Web | `lib/library.ts`, `lib/rawVideos.ts` (pre-check, `batch_full`, `links`), `lib/uploadAdvice.ts`, `components/app/BigAddDialog.tsx`, `MediaPage.tsx`, i18n en/es. No Wi-Fi-only mode. Files over 128 MB are not hashed in the browser (the server fingerprints them) |

## 7. Tests
Backend: `tests/test_media_videos_raw.py` (new: ceiling and 299 parts, old parts kept, bulk answer size, plan message, validator, start, sweeper touch, fresh links), `tests/test_media_videos.py` (caps and cost), `tests/test_video_upload_cdk.py` (timeout). Android JVM, iOS package, web vitest: see the evidence records. Everything is deterministic: a 20 GB video is a number, no byte moves.

## 8. Deploy and the one live check
Deploy to QA: **main backend stack** (library API, launcher, plans, i18n) and the **vidup stack** (`videomk-qa-vidup`: analysis function code and its 240 s timeout; the length check lives there). No app update is needed for the server side (an old app keeps working: it sends nothing the server refuses newly; it just still shows its old limits until updated).
Live check (after the deploy; `scripts/r216_large_upload_check.py`): a 3 GB synthetic 4K60 H.264 clip (a 15 s 60 Mbit/s 4K60 clip looped with `-stream_loop` and `-c copy`, in `/tmp/vmk-r216-src`, deleted afterwards), a throwaway Cognito user with the Pro plan, the real API: summary shows 20 GB and 4 h; one bulk slot (45 parts of 64 MiB, no hash); three parts sent; fresh links by id (same id, three `parts_done`); the rest; ONE complete; analysis ready (poster, facts, vector); thumbnail, poster and a ranged read of the original (206); the library counts the bytes; delete returns them. Expected cost **about USD 0.01** (cap 0.50).

## 9. What is left
* The optimised-copy option (section 3) and a playback proxy (section 4).
* A real device pass: Android background upload of a multi-GB file (foreground service limit on Android 15: resumes when the app opens), iOS background URLSession with a 6 GB file, the iOS dialog and Android sheet layout, TalkBack and VoiceOver.
* 8K and DCI 4K phones are still refused (pixel limits).
* An upload paused for more than 2 days is aborted by S3's lifecycle rule and starts again.

## 8b. Live check result (QA, 29 Nov 2026, 22:08Z)
A 2.19 GB synthetic 4K 60 fps H.264 clip (not 3 GB: the Mac's 8 GB free-disk floor), 285 s, 33 parts of 64 MiB, a throwaway Pro user (deleted), the real API. All 11 steps passed.
| Step | Result |
|---|---|
| Summary | `max_file_bytes` 20,000,000,000, `max_seconds` 14,400, plan video space 60 GB |
| Slot (bulk, no hash) | multipart, 33 parts of 64 MiB, Lambda 129 ms (create + 33 signed links) |
| Upload | 201 s for 2.19 GB (about 11 MB/s, 3.8 to 6.3 s per 64 MiB part), one part at a time |
| Fresh links by id after 3 parts | same id, `parts_done` 1 to 3 with the same ETags, upload carried on |
| Complete (one call) | 202; every API Lambda invocation in the window was under 0.45 s (the complete is one of them: CompleteMultipartUpload of 33 parts + head + one invoke), no gateway timeout |
| Analysis | ready 13 s after complete: 3840x2160, 59.91 fps, 285.42 s, with sound |
| Thumbnail, poster | both 200 image/jpeg |
| Original | ranged read 206, `bytes 0-1023/2192196460` |
| Library | counted 2,192,196,460 bytes; delete returned them to 0; no object or open multipart upload left |
For 299 parts (20 GB): the slot signs 299 links locally (about 1 s at most); the complete should take about 1 to 3 s (S3 assembles by part list, no data moves), far under 29 s. Not verified at that size. Cost of the check: about USD 0.003 (analysis about 0.0025, 36 PUTs 0.0002, storage minutes under 0.0001).
