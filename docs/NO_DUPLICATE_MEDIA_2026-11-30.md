# No duplicate media in My media (R271) and more than 100 files per add (R272), 30 Nov 2026

Owner, R271: "We need to make sure we never duplicate photos. Even if the user is uploading a duplicate, we just need to check if it's the same file... maybe even a hash. We should not duplicate it... We can then show to the user we automatically avoided X number of duplicates."
Owner, R272: "The media uploader only allows me to select 100 files... more than 100 files we should be able to upload for sure."

**Result of the audit: R271 was already built** (docs/MEDIA_LIBRARY.md, MEDIA_VIDEOS_RAW_2026-11-29.md): a same-file pointer row `h#<hash>` written with a condition at slot time, status `duplicate`, one line for the person. The owner saw it work ("54 photos added. 28 were already there."). This change audits every path, fixes the real small gaps, and adds a clean-up script. Nothing was redesigned.

## 1. What identifies "the same file" (per person, never across people)

| File | Key sent as `sha256` | Computed from | Where the same key is computed |
|---|---|---|---|
| Photo | SHA-256 of the **prepared JPEG** (upright, at most 2048 px, no metadata: the exact bytes uploaded) | the app's own re-encode of the picked photo | the server re-hashes the uploaded bytes at ingest and rejects a mismatch, so the key is the real content |
| Video up to 150 MiB (web: 128 MiB) | SHA-256 of the whole file (the original, untouched) | the original bytes | the server stores what the client said |
| Video above that | **`vmkfp1`**: SHA-256 of `"vmkfp1\|<size>\|"` then the first, middle (centred) and last 4 MiB (the whole file when at most 12 MiB) | 12 MiB read, never the file | `library_video_raw.fingerprint` computes the same thing from the stored object (ranged reads) |
| Clip kept from Create | SHA-256 of the 5 s cut | the device cut | `h#<digest>` of the clip record |

Same name or date alone is never enough; a different name with the same bytes is a duplicate. Shared test vector (size 13,000,000, byte i = (i * 31 + 7) mod 251): `vmkfp1` = `b656aa407ceb505ab1e72945a9eb49f1cfed183d0100cb10997c3bc29277cbee`; size 1,000,000: `607bd71e7d4f5231b70d41a8f9d5f7bf343626ea63500ac2deefed9dd0e658b6`. It is pinned in the server, Android, iOS and web tests.

Measured and estimated cost of hashing on the phone (labelled): the fingerprint reads 12 MiB, so well under a second at any size (estimate: three ranged reads at 100 to 400 MB/s). A full SHA-256 of 150 MiB is about 0.3 s to 1.5 s on a recent phone (estimate: ARMv8 SHA instructions, 100 to 500 MB/s, file read bound); it was measured on this Mac only for the Swift fingerprint test (13 MB file, 3.4 s in a debug build of the test, which includes generating the bytes). No phone measurement was possible in this session.

## 2. Contract (unchanged routes, one field's meaning widened)

Photos, `POST /users/{user}/library/uploads {items: [{size, sha256, taken?, lat?, lon?}]}` (1 to 100):
```json
{"uploads": [{"index": 0, "status": "upload", "id": "9f3a...", "url": "https://...", "fields": {"key": "o/<you>/9f3a....jpg"}},
             {"index": 1, "status": "duplicate", "duplicate_of": "41bc..."},
             {"index": 2, "status": "no_space"}], "used_bytes": 1200000, "limit_bytes": 2000000000}
```
Videos, `POST /users/{user}/library/items {items: [{size_bytes, content_type, sha256?, taken?}]}` (1 to 50): each answer is `upload`, `duplicate` (with the existing `item`), `processing`, `failed` or `error`. **`sha256` may now also be the `vmkfp1` of a big file** (any 64 hex characters are accepted; no server change). A duplicate reserves nothing, takes no daily count and uploads nothing.

## 3. Coverage table (from the code)

| Way of adding | Server | Android | iOS | Web |
|---|---|---|---|---|
| Library Add, photos | `create_slots`: `h#` pointer, conditional write | hash of prepared JPEG, duplicate honoured, "N were already there" | same (`LibraryUploadQueue`), "N were already there" | same (`upload.ts`), "already in your library" |
| Library Add, videos | `init_upload`/`init_batch`: `h#` pointer; no hash: server fingerprint after upload, duplicate rejected | full hash up to 150 MiB; **above: nothing was sent (gap, fixed: fingerprint)**; duplicate honoured | same; **gap fixed** | up to 128 MiB; **gap fixed** |
| Keep a clip in My media (from Create) | `keep_clip`: `h#<digest>`, `duplicate` | `KeepResult.duplicate` | same | same |
| Add from Create: "My media" pick | no upload (existing ids) | n/a | n/a | n/a |
| Add from Create: add to library inside the picker | as above | the same two queues | the same queues | the same queues |
| Create: phone photos for ONE video | temporary copies (2 days), not library | not a library path | not a library path | not a library path |
| Create: whole phone videos (transient) | `init_upload` with `transient: true`: a hash that is already a library video is reused (`duplicate`) | `RawPhase.Duplicate`, never deleted by us | same | same |
| Any import or share path | none exist: the server has exactly three writers (`create_slots`, `init_upload`/`init_batch`, `keep_clip`), all behind the pointer | | | |

## 4. Races and old apps

* Same file twice in one batch: photos, the second answers `duplicate_of` the first (server, `seen`); videos, the Android queue now asks once (the second is "already there" as soon as the first has an id); before, both uploaded the same slot.
* Parallel adds of the same file: the pointer `Put` has `attribute_not_exists`, inside the same transaction as the item row, so exactly one wins; the loser releases its reserved bytes and answers `duplicate`. Tested (`test_media_library.py`, `test_media_videos_raw.py`).
* A file that arrives without a hash (old app, web above 128 MiB before this): the server fingerprints the stored object at the start of the add, before any analysis, and rejects a copy as `duplicate`, removing the file.
* A deleted item removes its pointer (only if it still points at it), so the file can be added again. A duplicate reserves nothing.
* Old app builds that send no fingerprint keep working exactly as before.

## 5. What the person sees

One calm line after a batch, nothing when zero: "54 photos added. 28 were already there." (Android and iOS), "23 videos added, 2 already in My media" (web, Android and iOS videos). Announced to TalkBack and VoiceOver. No dialog.

## 6. Gaps found and what was done

| Gap | Effect | Status |
|---|---|---|
| Videos above 150 MiB (128 MiB web) sent no key | a known big video was uploaded in full, then rejected after the upload (bandwidth, time, a daily count) | **fixed** on Android, iOS, web: the app sends `vmkfp1` (12 MiB read) |
| The same video twice in one Android add | both entries uploaded the same slot | **fixed** (queue asks once) |
| Photo key = hash of the app's re-encode | the same photo picked again matches only if the re-encode gives identical bytes: true on one phone and one OS/app version, **not guaranteed after an OS or app update that changes the JPEG encoder, and never between iPhone, Android and web** | **not fixed** (needs a second key for the ORIGINAL bytes and a pointer for it in `create_slots`, about 120 lines of server code plus the three clients; the design is a pointer alias `als` on the item). Near-duplicates from another app are out of scope |
| Videos of 128 to 150 MiB: web sends a fingerprint, Android and iOS a full hash | the same file from web and from a phone is not matched | **not fixed** (the server could store both keys; a rare window) |
| Items added before the check, or by two clients with different keys | possible duplicates | script below; **QA dry run: 0 duplicates** |

## 7. Clean-up script

`backend/scripts/dedupe_library.py` (dry run by default; `--apply --yes-i-mean-it` removes). It groups the READY photos and raw videos of ONE person by kind and byte size (one `ListObjectsV2` per person, size and ETag from the listing), confirms equal single-part ETags, and for files uploaded in parts compares the server `vmkfp1` (three ranged GETs); items with the same stored `hash` are one group too. It keeps the oldest, adds the kept item to the collections of the others, points the removed items' same-file keys at the kept item, and deletes the rest with the library's own delete (files, thumbnail, vector, rows, counters, facets). Cost: about USD 0.005 per 1,000 list requests plus at most 12 MiB of ranged reads per file in a multipart group; a 20,000 file library is well under USD 0.10. Every photo row already has a `hash` (the slot call requires it) and a raw video gets its fingerprint at add, so no backfill is needed. Tested with moto (`tests/test_dedupe_library.py`): dry run changes nothing, apply keeps the oldest and moves collections and keys, same size with different bytes is not a duplicate, another person's file is never compared, multipart videos with different part sizes are matched by fingerprint, the shared vector.

## 8. More than 100 files per add (R272)

The 100 was Android's system photo picker (`MediaStore.getPickImagesMaxLimit()`). **Add** now opens two plain choices: "Photos and videos" (the phone's picker, with the hint "Your phone's picker takes up to 100 at a time.") and "Choose many at once" ("Open an album or a folder and select all. No limit."), the system document picker. No permission was added (no READ_MEDIA_*). The same two choices are in Create's "add to library" button. Picking 100 twice queues both. Create's "From your phone" picker and the empty Videos state still use the phone's picker (the person opens it again; Create's total is the plan's, up to 500).

Caps between the picker and the stored item, and what each is now:

| Cap | Was | Now |
|---|---|---|
| Phone picker | 100 per pick | unchanged; "Choose many at once" has none |
| Photo slot call (server `MAX_SLOTS_PER_CALL`, client `batchSize`) | 100 | unchanged (2,000 photos = 20 calls) |
| Daily photo adds (`LIBRARY_UPLOADS_PER_DAY`, env, no code) | 2,000 per account per day, 429 after | unchanged; the app now stops asking at the first 429 and says the server's sentence ("You have added many photos today. The rest can be added tomorrow."), instead of one failed call per 100 |
| Video bulk call, daily video adds | 50 per call, 1,000 per day | unchanged |
| Hashing and slots for videos | every video was hashed and given a slot before the first upload | a window of 60 (`SLOTS_AHEAD`): the first byte goes up after 60 files, not 2,000. **R284 (docs/ANDROID_UPLOAD_PERFORMANCE_2026-11-30.md): the window is now 30, refilled when half empty, one file hashed at a time, hashing overlapping the uploads; the queue is a journal, and a big add is one panel instead of a tile per video** |
| "Preparing N of M" for photos | all originals copied to cache, then all prepared | windows of 24: copy, prepare, queue, upload starts at once; memory and disk stay flat |
| Prepared photo files on disk | all kept until the batch is dismissed (about 2 MB each: 4 GB for 2,000) | the newest 120 finished keep their file, the rest are freed |
| Saved queue | rewritten completely at every change (2,000 items: about 0.6 to 1 MB each time) | written at most every 0.6 s (photos) and 1 s (videos), flushed on pause and at the end |
| Picks held in memory and on disk | n/a | a list of references saved to `intake.txt`; after a restart the unprepared picks carry on |
| Android persisted URI grants | system limit (a few hundred per app: 128 on older Android, 512 on newer) | grants are asked for, released as soon as a photo is copied or a video is done, so a big add does not use them up; if the system still drops one, that file says "no longer on the phone" and a second pick is free (duplicates cost nothing) |
| Foreground service | videos only | photos too (one quiet notification, "Adding 120 files, 31 done"); Android 15 data-sync time limit: `onTimeout` stops cleanly, the saved queue resumes when the app opens |
| Plan or storage reached | each file answered `no_space` or a video error, one call per 100 or 50 | photos: when the last of a call does not fit, the rest are marked "no space" at once; videos: `library_videos_full` or `storage_full` fails the rest at once; what was uploaded stays; "Try again" when there is room (Pro 100 GB and 500 videos, Max 300 GB and 1,000) |
| 2,000 video posters and facts | read one after the other before the next tile appeared | tiles 100 at a time; posters in the background |

**At 2,000 mixed files**: the list is saved, tiles appear 100 at a time, at most 3 files upload at once, 60 videos are ahead at most, the queue is written a few times a second at most, the app survives a restart (tested with fake queues, not a real upload), and at the plan's limit it stops with one clear state and keeps what is uploaded.

**Not covered / remaining**: iOS has no 100 ceiling (`selectionLimit 0`) but its raw video queue still hashes and asks for slots for the whole list before the first upload, and has no "plan full" fast stop or twin handling (the Android changes are not ported); the web was not audited for very large adds (it has no picker ceiling; slot calls are chunked at 50 videos or 100 photos). Original-bytes photo key (section 6). Whole gallery of 20,000 files: not in scope.

## 9. Cost per item at upload (numbers from code and recorded rows)

* **Photo**: S3 storage of about 2 MB at USD 0.023/GB-month first month (about USD 0.00005); thumbnail about 30 KB (negligible); embedding by Cohere Embed v4: **estimated** USD 0.0001 to 0.0005 per photo (docs/MEDIA_LIBRARY.md says "measure on QA"; no recorded row found); DynamoDB about 4 writes (USD 0.000005); S3 Vectors under USD 0.000001. No LLM, no safety call at upload for photos. About **USD 0.0002 to 0.0006 per photo** (estimated). 20,000 photos: about USD 4 to 12, once.
* **Video**: **measured on QA** USD 0.00083 on average for 12 tiny videos and 0.00096 for a 105 MB one (vision verdict 0.0003 to 0.0007 on one contact sheet, poster embedding 0.0005 which is a fixed estimate, compute under 0.0001); planning value USD 0.003 to 0.004 with big 4K files (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 4). Storage of a 60 MB clip: about USD 0.0014 in the first month. 20,000 videos: about USD 17 to 80 of analysis (measured to planning).
* **Global limits that bite first at 2,000 or 20,000 files** (from `plans.py`, `library_video_raw.py`): `vidup_global_daily_usd` = USD 5.00 per day for ALL accounts' clip and video analysis (each add reserves USD 0.01 and settles to the real cost), so about 2,000 videos a day would take most of it and 5,000 at planning cost would pause adds (`video_upload_paused`); the analysis function has reserved concurrency 5; photos 2,000 per account per day; videos 1,000 per account per day. A 20,000 file library therefore takes at least 10 days for photos, 20 for videos at today's settings.

Not verified: a real upload on a phone, TalkBack on the new sheet, the iOS app target (only the Core package was built and tested).
