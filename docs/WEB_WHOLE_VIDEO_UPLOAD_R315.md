# Whole video upload on the web (R315, part of R314; 1 Dec 2026)

Owner: "iPhone and web need to be like Android." A recording must reach the server whole, or the engine cannot keep it whole (`docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md`, sections 0 and 1.1).
This is the contract the Android app uses (R253), read from its code and from the server, and what the web now does with it. An iPhone port uses the same contract.

## 1. The contract (Android, R253; server R251)

All calls are the library's own: `{API}/users/{me}/library...`, the person's token, `X-Locale`. No new endpoint.

**Where it is offered.** `GET .../capabilities` -> `video_upload.whole_file: true`, `video_upload.prepare_after_create: true` and
`video_upload.whole_file_limits {max_bytes 20000000000, max_seconds 14400, light_seconds 20, transient_days 7, transient_bytes 20000000000, upload "library_raw_multipart", flag "transient"}`
(`common/vidup.py` `_whole_file_block`). Absent or false: every video keeps the clip path.

**Threshold.** A video of this device LONGER than `light_seconds` goes whole. At or under it: the clip path (video-uploads API, first `used_seconds`). A length the device cannot
read goes whole. With no clip left today a short video goes whole too (Android `WholeRules.isWhole`, `routeVideos`).

| Step | Call | Body | Answer |
|---|---|---|---|
| Slot | `POST /items` | `{items: [{size_bytes, content_type, sha256?, taken?, src?, tz?, transient: true}]}` (1 to 50) | `{items: [{index, status, ...}]}`, one per item, never all-or-nothing |
| Upload, up to 100 MB | presigned `POST` to S3 | the answer's `fields`, then the file as the last field | 204 |
| Upload, larger | presigned `PUT` per part | bytes `(n-1)*part_size` to `n*part_size` of the file | 200 with header `ETag` (keep it) |
| Fresh links | `POST /items/{id}` | `{links: true}` | the slot answer again, with `parts_done [{n, bytes, etag}]`; or where the file went (`processing`, `failed`, `ready`, `rejected`); 404 = slot gone |
| Complete | `POST /items/{id}` | `{parts: [{n, etag}]}` (multipart) or `{}` (single POST; also the retry of a `failed` one) | 202 `{status: "processing"}`, or 200 `{status: "ready", item}`; 400 `unfinished` = parts missing, upload again |
| Poll | `GET /items?ids=a,b,c` (up to 50, every 2 s) | | `{items: [{id, status, item?, code?, message?}]}` |
| Remove | `POST /items/delete` | `{ids: [id]}` | deletes the file, frees its bytes, aborts an open multipart upload |

Slot statuses: `upload` (`id`, `expires_in` 7200, `upload {type: "post", url, fields}` or `{type: "multipart", part_size, parts [{n, url, bytes}]}`; part size 32 MiB, 64 MiB for a file over 2 GiB:
always the slot's own number), `duplicate` (`item`: the same file is already there, nothing to send), `processing` / `failed` (`id`: sent before), `error` (`code`, `message` in the person's language).
Error codes: `transient_full` (402: the account's whole videos waiting to be used pass `transient_bytes`), `too_big` (413), `unsupported_type`, `bad_request`, `video_upload_plan` (403),
`video_upload_paused` (503), `library_video_adds` (429, the day's adds), `batch_full` (ask for this item again in the next call).
Poll statuses: `uploading`, `processing`, `ready` (`item`), `failed` (complete again), `rejected` (`code` `too_long` / `too_big` / `unsupported`, or none), `duplicate`, `not_found`.
The item: `{id, kind: "video", original: true, duration, has_audio, bytes, w, h, thumb_url, transient: true}`. A transient video is never in the library's lists or search.

**Same file.** `sha256` is the full hash for a small file (Android up to 150 MB, web up to 128 MiB), else the sampled fingerprint `vmkfp1` (12 MiB read). The same key finds the same slot
again: an interrupted upload answers `upload` with `parts_done`, so it carries on from the next missing part.

**Limits and clean-up (server).** 4 h and 20 GB a file. Transient videos have their own counter (20 GB an account), not the library's storage and not the plan's video caps.
An unfinished slot is dropped after 12 h, a video stuck in `processing` becomes `failed` after 2 h, a ready transient video is deleted 7 days after its last use (a Create that names it starts the clock again).

**In the requests.** A ready whole video is a library video:
- brief (`POST .../videos/brief`): `library_media: [{id, start: 0, sound}]`; optional `videos_pending` (integer, 0 to 100): attached videos with no id yet (R314).
- quote (`POST .../videos/quote`): the same `library_media`; one still on its way is in `declared.videos` with its REAL length in seconds.
- Create (`POST .../videos/generate`): `library_media: [{id, start: 0, sound}]` and `prepare_after_create: true`. Without that flag the launcher answers 409 `video_not_prepared` and never understands a long video whole.
`sound` = the switch "Use the sound of my videos" AND the file has sound.

**Android only.** The queue survives a killed app and a restart; Wi-Fi rule for big uploads; automatic tries with a growing wait; Create does not wait (the saved request waits for its videos and sends itself).

## 2. What the web does now

- `lib/wholeRules.ts` (pure): reads `whole_file` and its limits from capabilities (`light_seconds` is the server's, never a constant), decides whole or clip, builds the entries above.
- `lib/clipPrep.ts`: after the first look at the file (length, sound, poster) a video over the threshold is handed, untouched, to the whole-video queue. Nothing is cut or recorded again.
- `lib/rawVideos.ts` `RawAdder` with `{transient: true, keep: true}` (the queue My media already uses): slot, single POST or parts, complete, poll. `keep`: a ready video stays in the queue with its library id.
- Memory: the file is never read whole. Each part is `file.slice(a, b)` sent by XMLHttpRequest (the browser streams it from disk). Hashing reads the file only up to 128 MiB; above that 12 MiB.
- Bounds: 3 videos at once, one part at a time for each (as Android), so at most 3 parts in flight (32 or 64 MiB each).
- Progress: the tile in the attachment strip shows the real share of the bytes. States: waiting, uploading N percent, preparing (the server works), ready, did not upload.
- Retry: a part is tried 3 times (0.8 s, 1.6 s apart). Then the tile says it did not upload; Try again, or the browser coming back online, carries on from the next missing part
  (the parts that arrived are not sent again). Links older than 100 min are renewed before a part starts; a 403 renews them (up to 4 times).
- Remove or cancel: the upload stops at once. A ready copy this draft uploaded (the server says `transient`) is deleted with `POST /items/delete`. A video that was already in My media, or a
  transient copy that was already there, is never deleted. An unfinished slot is left to the server's 12 h sweep.
- A refresh or a closed tab mid-upload loses the queue (the browser asks before closing while something is going up). Nothing is charged. Attaching the same file again within 12 h carries on
  from the parts that arrived.
- Create still waits for uploads by itself ("Starting when your uploads are done"). `videos_pending` is sent whenever the request check is asked while a video has no id yet.
- A whole video that did not upload stops Create with one line ("A video didn't upload. Try again, or remove it."). It is never left out silently.
- A My media video longer than the threshold: no cut is prepared at attach time; it rides on `prepare_after_create` and the server understands it whole (before this the web cut it to its first seconds, because it never sent the flag).
- Request check `status: "not_supported"` with `reason: "needs_media"`: the sheet's title is "Attach your recording" / "Adjunta tu grabación"; an empty `suggestion` is not shown.
- No back-end change. CORS was already right for the web: the library bucket allows `PUT` and `POST` from the web origins and exposes `ETag` (`backend/media_library.py:29`); the API allows any origin.

## 3. Browser limits

- The tab must stay open and awake. A background tab keeps uploading in Chrome, Edge and Firefox; a sleeping laptop or a discarded tab stops it (then: Try again, or attach again).
- Safari (Mac and iPhone): uploads stop when the page is suspended in the background or the phone locks. iPhone Safari may also fail to hand over files of several GB from Photos; the Files app works better.
- A video the browser cannot decode (some HEVC or ProRes `.mov` in Chrome) has no length here: it goes whole and the server reads it. No poster is shown until it is ready.
- 20 GB at 20 Mbit/s up is about 2 h 15 min: longer than one set of links, hence the renewals above.

## 4. Tests

`frontend/src/lib/wholeRules.test.ts` (rules, bodies, words) and `frontend/src/lib/wholeVideos.test.ts` (the real network code against a fake library and a fake S3: slicing, retry, resume, statuses, removal, routing).
