# Raw videos in My media (R186, designed and built 2026-11-29)

**Status: BACKEND + DOCS (branch `media-videos-raw`). No client changed.** Supersedes the "kept 5 s silent copy" design of `docs/MEDIA_VIDEOS_2026-11-28.md` (sections 1 to 4 and 7: marked there). Everything in that doc that is not named here stays (listing, `kind` filter, counts, collections, search, delete, kill switch, plan gate for clips).
Owner decision (tracker R186, 29 Nov): the Media library **stores the video as it is**, exactly like photos. No question, no trimming, no sound choice, no "checking" word when adding. The 5 seconds, the sound question and the checks belong to the moment a video is **produced** (a library video attached to Create).

## 1. The idea in four lines
1. **Add**: the phone/browser uploads the original file untouched, straight to the media bucket (`v/<user>/<id>/original.<ext>`), multipart when it is big. The server reads only the first seconds with ffmpeg (ranged reads, no download), makes the poster (360 and 720 px), reads the facts, runs ONE small silent verdict, embeds the poster, and the tile is `ready`. The person sees a tile with a progress ring, nothing else.
2. **Browse / search**: tiles = posters. Search works by what the poster shows ("cat on the sofa") from the first minute, by description words after the video was first used.
3. **Use in Create**: attaching a library video asks (in Create) "keep the sound?" and optionally a start moment. A **prepare** step cuts the first 5 s (from `start`), makes the normal mezzanine, runs the existing silent verdict on the cut, describes it, transcribes only if `sound`. It produces an ordinary clip record, cached by `hash + start + sound`, so reuse costs nothing. The Create request names the video and the choices; the launcher finds the prepared clip.
4. **Play**: the detail answer carries a signed link to the original (1 h) and the 720 px poster.

## 2. Data model (same `MediaTable`, no new table or index)
Row `m#<id>`: `kind: "video"`, `raw: true`. Legacy rows of R185 (5 s copy, `clip` attribute, no `raw`) keep working unchanged.

| Attribute | Meaning |
|---|---|
| `st` | `pending` (slot given) -> `processing` (file complete, worker running) -> `ready`; or `failed` (technical, the same file can be completed again), `rejected` (not usable; no file, no counters, row removed by the sweeper after a day) |
| `size_b`, `ct`, `ext` | bytes of the original (checked after upload), content type, extension (mp4, mov, webm) |
| `hash` | sha256 the client sent (optional), else a server fingerprint of the file (`vmkfp1`: size + first, middle and last 4 MiB). Same-file pointer `h#<hash>`: the same file is never stored twice |
| `mpu` | multipart upload id while uploading (to resume, abort, clean) |
| `w`, `h`, `dur`, `fps`, `vc`, `ac`, `aud`, `rot` | displayed size, seconds (real length, at most 600), frame rate, video and audio codec, has sound, rotation of the file |
| `taken?`, `added`, `srt` | wall-clock capture time from the phone, else the container's creation time, UTC added time, sort key `<taken or added>#<id>` |
| `c_up`, `upcharged?` | what adding cost (verdict + compute + embedding); charged ONCE to the first video that uses a clip made from it (`c_vidup`) |
| `desc`, `lines` | empty at add; filled the first time the video is prepared (so search by words works after first use) |
| `nov` | the poster could not be embedded (found by words after first use, and in the timeline) |

Other rows as before: `kv#<srt>` (videos index, `txt` empty until first use), `h#<hash>`, `cm#...`, `stats` (`used`, `nv`, `vb`: **reserved when the slot is given**, so caps cannot be overshot by parallel adds, and returned on rejection/abandon), `facets`.
Files (media bucket, private, Intelligent-Tiering): `v/<user>/<id>/original.<ext>`, `v/<user>/<id>/poster.jpg` (720 px), `t/<user>/<id>.jpg` (360 px, the tile, same as photos).
Prepared clips: ordinary `vidrec:<user>/<clip>` records and `clips/<user>/<clip>/` files in the vidup bucket (14-day expiry), found by pointer `vidhash:<user>` / `<hash>:l<start x10>:<a|n>`.

## 3. Add flow and API (library base URL `/users/{user_id}/library`)
| Call | Answer |
|---|---|
| `POST /videos {size_bytes, content_type, sha256?, taken?}` | 201 `{status: "upload", id, upload, expires_in}`: `upload` = `{type: "post", url, fields}` up to 100 MB, else `{type: "multipart", part_size, parts: [{n, url}]}` (32 MiB parts, presigned PUT, `ETag` header kept by the client). Or 200 `{status: "duplicate", item}` (known hash: nothing to upload), or 200 `{status: "upload"|"processing", id, ...}` when the same file was started before (a fresh link; `parts_done` for a multipart so the client resumes) |
| `POST /videos/{id}/complete {parts?: [{n, etag}]}` | 202 `{status: "processing", id}`: completes the multipart, checks the real size, starts the work. Idempotent; also the retry after `failed` |
| `GET /videos/{id}` | `{id, status: "uploading"\|"processing"\|"ready"\|"failed"\|"rejected"\|"duplicate", item?, code?, message?}`. Poll every 2 s |
| `GET /items`, `/items/{id}`, `/search`, collections, `POST /items/delete`, `/delete-all`, `/summary` | as built; raw videos are items like any other (detail: `url` original, `poster_url`, `original: true`, `used_seconds: 5`) |
| `POST /items {clip_id}` ("Keep in my media" from Create) | unchanged. The phone only ever uploads the 5 s cut and the original never outlives the analysis, so this stores **the 5 s copy** (a legacy-style item); it is no longer the way to add a video in Media |
| vidup API `POST /users/{user_id}/video-uploads/from-library {library_id, start?, sound?}` | the **prepare** step: 200 `{clip}` when cached and ready, 202 `{clip}` while preparing (poll the existing `GET video-uploads/{clip_id}`), 4xx as for clips (`video_upload_quota`, `video_upload_plan`, `video_upload_paused`, `bad_request`, `not_found`) |
Errors keep the library's shape `{message, code?}` in en/es: 400 `unsupported_type`, 413 `too_big` (2 GB), 402 `library_videos_full` (`limit_items, used_items, limit_bytes, used_bytes, requires_plan`) or `storage_full`, 403 `video_upload_plan`, 429 `library_video_adds` (daily), 503 `video_upload_paused`. **Kill switch**: `stop_video_upload` (plan knob `vidup_enabled`) keeps stopping adding (init, complete and prepare); listing, playing, searching, deleting keep working.
Sanity limits: type whitelist `video/mp4`, `video/quicktime`, `video/webm`, `video/x-m4v` (codecs h264, hevc, vp8, vp9, av1, mpeg4 inside; raw `.hevc`/`.h264` elementary streams are not accepted: phones never produce them), 2 GB per file, **10 minutes measured server-side** (container duration; a lie in the header only makes ffmpeg read less), 4096 px long side, at most 120 fps, 40 adds a day per account.

## 4. What happens at add, and what it costs (the "invisible and cheap" part)
ffmpeg reads the object through a **signed https URL with ranged reads** (never a download). Input format is forced (`mov,mp4` or `matroska`), the protocol whitelist is `https,tcp,tls,crypto`, so a playlist or a crafted file cannot reach another host. A moov-at-end MP4 costs one extra range read of the moov box (a few hundred KB) and then seeks back: tested against a local range server (bytes served are counted: the first-seconds read of a large file touches a small fraction of it).
1. probe (duration, size, rotation, fps, codecs, audio, creation time) -> validate against the limits above;
2. ONE pass over the first 5 s (1 frame per second) + up to 3 single-frame seeks at 25/50/75 % when the file is longer than 12 s (so the verdict also sees the body of a long file);
3. poster = the first frame that is not black, written at 720 px and 360 px;
4. **silent verdict at add** (free provider moderation on the sheet, then the existing vision verdict `vidup_analyse.vision_verdict`, ONE call on a contact sheet of at most 8 frames), fails closed, a real policy verdict is recorded like a stopped clip (strike, known-bad hash), "unsure" is a plain refusal;
5. poster embedded with Cohere Embed v4 (image) and stored as the video's vector; row `ready`.
No description, no transcription at add. The person is told nothing about step 4: a refusal looks like "We could not add this video."

**Safety at add or deferred: decided, at add (minimal).** Reasons: private storage of unscanned user content is a compliance risk (the owner's words were about *producing*, which keeps its own full check below); the cost is about $0.0008 on a sample; hosted bytes are scanned only through that sample, never the whole 2 GB. A technical failure of the check fails closed to `failed` (retry), never to `ready`.
At production the cut (the 5 s that really enter a video) is checked again by the existing pipeline, always: the add-time sample is about hosting, the prepare-time check is about what is shown. Both are silent.

**Cost per added video** (list prices; measured values in section 12): vision verdict about $0.0008, compute (6 GB worker, 10 to 25 s of mostly waiting on ranged reads) $0.001 to $0.0025, poster embedding about $0.0005, S3 requests under $0.0001: **about $0.003 to $0.004**. Reserved against the same global daily ceiling as clips (`vidup_global_daily_usd`, reserve $0.01, settled to the real cost).
**Cost per use** (prepare, once per `hash + start + sound`, cached 14 days with the clip files): the existing clip analysis $0.0013 to $0.0023 + about $0.001 compute for the ranged read, + transcription $0.0005 for 5 s only when `sound`. It is a clip for the plan: the daily clip count (Free 3, Pro 10, Max 25) is taken when a prepare really runs, never for a cached one, and Create counts it per video (`video_clips_per_video`). The add-time cost is charged once, to the first video that uses the library video, together with the clip's own cost (`c_vidup`).

## 5. Caps and the storage cost at the cap
Plan knobs `library_videos` and `library_video_bytes` (server side, `common/plans.py`, no app update). Both apply; the library's own quota (2 / 100 / 300 GB) is shared with photos.
S3 Intelligent-Tiering list prices: $0.023/GB-month the first 30 days, $0.0125 days 30 to 90, $0.004 after 90 days (instant retrieval, no fee; monitoring $0.0025 per 1,000 objects of 128 KB or more: negligible). Transfer out $0.09/GB.
| Plan | Videos | Video bytes | Month 1, all new ($0.023) | Days 30 to 90 ($0.0125) | After 90 days ($0.004) | First month vs plan price | One-off to fill (about $0.004 each) |
|---|---|---|---|---|---|---|---|
| Free | 10 | **1 GB** | $0.023 | $0.013 | $0.004 | n/a (free) | $0.04 |
| Pro | 500 | **20 GB** | $0.46 | $0.25 | $0.08 | 3.1 % of $14.99 | $2.00 |
| Max | 1000 | **50 GB** | $1.15 | $0.63 | $0.20 | 2.9 % of $39.99 | $4.00 |
(was 100 MB / 5 GB / 10 GB for the 5 s copies.) A 2 GB file does not fit Free (1 GB): it is refused with the plan message, not cut. The first month is the worst month: a library at the cap for a year averages about 40 % of the first-month figure. Viewing: one full play of a 100 MB original is $0.009 of transfer; a 5 s preview that reads the first seconds of a faststart file is about 5 to 25 MB, $0.0005 to $0.002. Pro and Max also hold 100 and 300 GB of photos at the same prices, so videos add 20 % and 17 % to the worst-case storage of those plans, and they are the plans that pay.

## 6. Use in Create
Request shape (backwards compatible): `library_media` entries are either an id string (photo, or a video with defaults) or `{id, start?, sound?}`:
`{"library_media": ["<photo id>", {"id": "<video id>", "start": 1.5, "sound": true}]}`. `start` is seconds from the beginning (default 0, a number 0 to 599, one decimal kept; at least 1 s must remain), `sound` default **false**; a video with no audio track treats `sound` as false.
Sequence: the app calls **prepare** as soon as the person attaches the video (and again when they change the choices), polls `GET video-uploads/{clip_id}` exactly as for a phone-picked clip, and shows the clip as attached when `ready`. On Create the launcher resolves each library video to its prepared clip by `hash + start + sound`; the clip joins `video_assets` (everything after is the clip path: plan caps, copy into the video's assets, planner description, `c_vidup` charged once). If the clip is not ready the answer is 409 `video_preparing` (or `video_not_prepared` when nobody asked): the app prepares/polls and sends again. Nothing is charged before the clip exists. `POST /videos/brief` accepts the same shape and reads the lines of the prepared clip.
Prepare in the worker: the same pipeline as a phone clip (`vidup_analyse.analyse`), the source is the library object read with ranged reads from `start`, no download of the original, no re-hash (the item's hash is the key). Output: first 5 s, 1080p-class, 30 fps, H.264, silent, no metadata, optional small AAC of the sound; safety verdict on the cut; per-second description; transcript only if `sound` and only kept if it passes the text checks. First use also writes `desc`, `lines` to the library item and the words to `kv#` (search by words from then on).

## 7. Playback and proxy decision
Detail returns `url` (the original, signed 1 h: a player makes new ranged requests while it plays), `poster_url` (720 px), `thumb_url`. **Decision: serve the original, no proxy yet.** Egress is $0.09/GB: a 30 s 1080p H.264 phone clip (about 60 MB) is $0.005 per full play and the tile preview reads only the first seconds. A 720p proxy would cost a transcode per video (6 GB worker, about 0.5x real time: about $0.01 per minute of video) plus storage of about 15 MB per minute; it pays back only after about 2 full plays per video. Limits of the decision: Chrome and Firefox on desktop play HEVC `.mov` only with hardware support, so **the web viewer may need a fallback** (poster plus "download"); the lead can ask for the proxy later (it is one more worker mode and one `proxy_url`).

## 8. Search decision: poster embedding ON
The poster (384 px, as photos) is embedded with the same Cohere Embed v4 image call photos use, about **$0.0005 per video**, stored as the video's one vector (`user:id`, `kind: video`). A query like "cat on the sofa" is embedded as text in the same space and finds the video by its poster with no LLM description. Dates already work (the query's from/to filter reads `kv#<sort>` rows). Not done: embedding the 3 spread frames too (+$0.0015 each video, needs more vectors per video); first use adds description words (literal match), not a second vector.

## 9. Delete, account, infrastructure
* **Delete item**: original, 720 poster, 360 poster, vector, rows (`m#`, `kv#`, `cm#`, `h#`), counters (`used`, `nv`, `vb`), year facet, collection counts, and every **prepared clip** of that video (record, files, pointer). An unfinished multipart is aborted. File and vector first, rows last (a failed step leaves a listed item that can be deleted again).
* **Delete all / account deletion**: prefixes `o/`, `t/`, `v/` (the new keys are under `v/<user>/`; the worker's vector pass reads the id from the folder name), rows, vectors, prepared clips (pointers `vidhash:` and records `vidrec:` are in the usage step as before).
* **Main stack**: three API resources (`videos`, `{video_id}`, `complete`) with methods and preflights (no new bucket, table, queue, function, role or stack), policy text on existing roles (multipart abort/list on `v/*`, `lambda:InvokeFunction` on the vidup analysis function by its fixed name, CORS `PUT` on the media bucket). The resource count after the change is in section 12.
* **Vidup stack** (code + policy text, no new resource): the analysis worker gets `s3:GetObject` on the media `v/*`, `s3:PutObject`/`DeleteObject` on `t/*` and `v/*`, DynamoDB on the media table, `s3vectors:PutVectors`; the API function reads the media row for prepare. Needs `vidupMainValues` of the media table (read from the launcher's settings as before).

## 10. Failure modes
| Failure | What happens |
|---|---|
| Upload abandoned (app closed) | the reserved space and counters come back after 12 h (hourly sweeper); S3 aborts the multipart after 2 days anyway |
| Not a usable video, longer than 10 min, odd codec | `rejected` (`code: unsupported` / `too_long`), file deleted, space returned |
| Verdict says no, or unsure | `rejected` with the neutral wording; real policy verdicts are recorded like a stopped clip |
| Provider or storage fails (cannot run the check) | `failed`: the original stays, `POST .../complete` again retries; the sweeper removes it after a day |
| Worker dies | the sweeper marks `processing` older than 30 min as `failed` |
| Poster cannot be embedded | video is `ready` and `nov`; shows in the timeline, found by words after first use |
| Prepared clip files expired (14 days) | the next prepare makes a fresh clip (one more clip analysis) |
| Library video deleted while being prepared | the clip record stays until it expires; Create answers `video_not_prepared` |

## 11. Client delta brief (Android, iOS, web)
**Remove from the Media add flow**: the "Keep this clip's sound?" sheet and its remembered switch; the device cut of the first 5 seconds and any re-encode; the line "Videos keep their first 5 seconds" at add; the word **"Adding"** with a percent for cutting/analysing (keep a progress ring while bytes move, then the tile just settles; one neutral failure line); calls to `POST video-uploads` / `.../analyse` and `POST /library/items {clip_id}` for adding a video.
**Add in Media**: pick (any length, any resolution), compute SHA-256 if cheap (optional), `POST /videos`, upload (`post` or multipart parts with `ETag`s; resume via `parts_done`), `POST /videos/{id}/complete`, poll `GET /videos/{id}` until `ready` (tile appears at once with the device poster and ring; swap to `thumb_url` on ready). `duplicate` means "already there". Handle `library_videos_full`, `storage_full`, `too_big`, `unsupported_type`, `video_upload_paused` with the server message. Never show the words check, scan, review, safety.
**Viewer**: play `url` (the original), poster `poster_url`; the duration chip shows the real length; a note "Only the first 5 seconds are used in a video" belongs here (and in Create), using `used_seconds`.
**Add in Create**: when a library video is attached: (1) the per-clip question **"Use the sound of this clip?"** (default off, remembered per device is fine), (2) optional start moment (a scrubber over the poster/preview; default 0; `start` in seconds), (3) call the **prepare** endpoint, poll `GET video-uploads/{clip_id}` (same code as phone-picked clips), show "Preparing" until `ready`, (4) send `library_media: [{id, start, sound}]` (strings still work for photos). On 409 `video_preparing` / `video_not_prepared` prepare/poll again and resend. Phone-picked clips keep their own sound question and device cut as today.
**Sizes**: `summary.videos` now carries `max_file_bytes` (2 GB), `max_seconds` (600), `used_seconds` (5), `limit_bytes` in the new numbers.
