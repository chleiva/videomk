# Videos in My media (R185, designed and built 2026-11-28)

> **SUPERSEDED IN PART (R186, 29 Nov 2026) by `docs/MEDIA_VIDEOS_RAW_2026-11-29.md`.** The owner decided that the Media library stores the video **as it is** (raw original), like a photo: no question, no trimming, no sound choice, no "Adding" wording at upload; the 5 seconds, the sound question and the checks belong to the moment a video is produced (Create). Sections marked **SUPERSEDED** below no longer describe what a person gets or what the clients must build: 1 (the one idea), 2 (the 5 s copy files and `snd`/`desc` at keep time), 3 (add and use flows), 4 (size, caps and cost), 7 (the add and Create rows of the API), 11 (Add, Upload progress, Strings, the sound question). Everything else here still holds and the raw design builds on it: the `kind` filter and counts, listing, collections, search (hybrid), delete paths, kill switch, the plan gate for clips, `POST /library/items {clip_id}` ("Keep in my media" from Create, which keeps the 5 s copy because the phone only ever uploads the cut and the original never outlives the analysis), legacy items (they keep playing their 5 s copy next to raw ones).

**Status: BACKEND built and tested on branch `media-videos-backend`; deployed to QA only (see section 12); NO client built.** The clients follow from the brief in section 11. Web client: built on branch `media-videos-web`, see `docs/MEDIA_VIDEOS_WEB_2026-11-28.md`.
Related: `docs/MEDIA_LIBRARY.md` (the photo library this extends), `docs/VIDEO_UPLOAD_2026-11-28.md` (the clip pipeline this reuses), `docs/CLIP_LED_PLANNING_2026-11-28.md`.

## 1. What the person gets (SUPERSEDED by the raw design; see the note at the top)
The Media tab holds **photos and videos**. They add a video clip next to photos, see them apart (All, Photos, Videos, with counts), search both ("my cat on the sofa" finds the clip by what it shows),
put both in collections, and use a library video in Create (attach it as a clip) exactly like a photo, with nothing uploaded or analysed again. A clip they uploaded in Create can be saved with one tap
("Keep in my media"). Rules do not change: **the first 5 seconds are used**, a long file is cut on the phone, the safety review is silent, 150 MB cap on the cut, per-plan daily clip limits, `c_vidup` carries the cost.

**The one idea: a library video is a Create clip that was kept.** There is no second pipeline, no second model call and no second safety review. A clip is added with the existing video-upload API (slot, upload,
analyse). `POST /library/items {clip_id}` then moves the READY clip into the library. Everything else (listing, collections, quota, delete, search) is the photo library's own code with a `kind` attribute.

## 2. Data model (SUPERSEDED for new videos: raw videos have `raw: true`, `ext`, `ct`, `fps`, no `clip`/`desc` at add; this table stays true for the R185 items already kept)
A library item is a row `m#<id>` in the existing `MediaTable`. Photos have no `kind`; videos have `kind = "video"`. No new table, no new index.

| Attribute (video) | Meaning |
|---|---|
| `id` | 16 hex, the library id (not the clip id) |
| `kind` | `"video"` |
| `st` | `ready` (a video enters the library only when its clip is ready: no `pending` state, no sweeper) |
| `w`, `h`, `dur` | pixel size of the normalised copy (at most 1080p), seconds (at most 5, one decimal in the API) |
| `aud`, `snd` | the file has sound / the person kept it (`audio_used`). Speech is transcribed only when kept |
| `desc`, `lines` | summary line and one line per second (at most 5) from the clip analysis. Shown to the person, searched |
| `size_b` | bytes of the copy plus the sound file if kept (counts against the library's byte quota like a photo) |
| `added`, `taken?`, `srt` | UTC time added, wall-clock capture time if the phone sends it, sort key `<taken or added>#<id>` (the Timeline index sorts photos and videos together) |
| `hash` | sha256 of the uploaded cut (same-file pointer `h#<sha256>`: the same file is never added twice) |
| `clip` | id of the clip record (`vidrec:<user>/<clip>`) that carries the cost and the transcript |
| `cols`, `nov` | collections; `nov` = no vector (the embedding failed, the words still match literally) |

Other rows: `kv#<srt>` (the videos' own index: id and the words of the description, so "videos newest first" and word search are one small query however many photos there are), `h#<sha256>`,
`cm#<collection>#<srt>` (collection membership, shared with photos), `stats` (`used` bytes of everything, `n` photos, `nv` videos, `vb` video bytes), `facets` (years count both kinds).

Files (media bucket, private, Intelligent-Tiering): `v/<user>/<id>.mp4` (the normalised 5 s H.264 copy, silent, no metadata), `v/<user>/<id>.m4a` (only when the sound is kept),
`t/<user>/<id>.jpg` (the poster frame, 360 px, used as the tile thumbnail so thumbnail links, collection covers and the cache rules are the photos' own). The ingest queue only watches `o/`, so these keys trigger nothing.
One vector per video in the photos' index (key `<user>:<id>`, metadata `user, ts, year, kind: video`).

### Relation to Create clips
| | Create clip (`vidrec:`) | Library video |
|---|---|---|
| Files | `clips/<user>/<clip>/` in the vidup bucket, **expire after 14 days** unless used | `v/` and `t/` in the media bucket, **kept until deleted** |
| Record | 15-day TTL | the clip record loses its TTL while the library holds the video (`kept: <id>`, `src: media`), and its keys point at the library copy. It stays the cost carrier (`c_vidup`, `charged_to`) and the holder of the transcript |
| Same file again | `vidhash:<user>` pointer (TTL), answered 200 `duplicate` at upload | the pointer loses its TTL, so the same file added in Create later is still answered `duplicate` (no slot, no count, no analysis) and says `kept: true, library_id` |
After keeping, the working copies under `clips/` are deleted at once.

## 3. Flows (SUPERSEDED: "Add a video in Media" and "Use a library video in Create" are replaced by section 3 and 6 of the raw doc; "Keep in my media" below still holds)
**Add a video in Media.** device cut (first 5 s) -> `POST video-uploads` (sha256 of the cut, `use_audio`) -> upload -> `POST .../analyse` -> poll `GET .../video-uploads/{id}` until `ready` -> `POST /library/items {clip_id, taken?}`
-> `{status: "added" | "duplicate", item}`. The clip's daily count (Free 3, Pro 10, Max 25) applies exactly as in Create. A clip that is `rejected` or `failed` is never offered to keep (the apps say the same neutral line as in Create).

**Keep in my media (from Create).** The same last call, on the clip the person just uploaded. Idempotent: the same clip, or another clip record of the same file, answers `duplicate` with the existing item. Allowed for 14 days after the clip is ready.

**Use a library video in Create.** `POST /videos/generate` takes `library_media: [ids]` as before; the ids may now be photos or videos. The launcher moves the videos out of `library_media` into the clip path
(their clip ids join `video_assets`) before the plan gate, so: the plan counts them as clips (Free 2, Pro 4, Max 6 per video, together with clips uploaded in Create), they leave `photos_per_video` alone, the planner gets the
stored description, the copy is read from the library (`v/`) into the video's own assets (`uclip_V<n>.mp4/.m4a`) like any clip, and the clip's `c_vidup` is charged to the first video that uses it, never twice (the same `claim_cost`).
**No upload, no analysis, no model call.** A request check (`POST /videos/brief`) may send `library_media` too; it reads the stored lines from the item. An id that is not the caller's, or a video that was deleted, is 400
(`clip_not_ready` for a video, "no longer in your library" for a photo); nothing is copied or charged.

## 4. Retention, storage cost and caps (SUPERSEDED: the caps are now 1 / 20 / 50 GB of originals, see section 5 of the raw doc; the numbers below are the old 5 s copy design)
Library videos stay until the person deletes them or the account is deleted. A lapsed or downgraded plan never deletes anything: over the cap the library is view, play and delete only (adding answers 402), the same rule as photos.

**Size of one stored clip** (5 s, CRF 23, at most 1080p, 30 fps, silent): 3 to 6 MB for phone footage (planning value **5 MB**, ceiling **10 MB**), plus about 60 KB of sound when kept, plus a 25 KB poster. Measured on the QA test clip below; real phone clips should be re-measured on QA before the caps are final.
**S3 list prices** (check the AWS pages): Intelligent-Tiering $0.023/GB-month for the first 30 days, $0.0125 after 30 days unwatched, $0.004 after 90 days (instant retrieval, no fee), monitoring $0.0025 per 1,000 objects of 128 KB or more; PUT/COPY $0.005 per 1,000; transfer out $0.09/GB.
**Per kept video** (one-off): copy requests under $0.00002, DynamoDB about 6 writes $0.00001, Cohere text embedding of about 350 tokens at $0.12 per million tokens **$0.00004**; the analysis ($0.0012 to $0.0023) was already paid when the clip was added. At rest: 5 MB x $0.0125/GB = $0.00006 a month (first month $0.00012).
Viewing: a preview or full play fetches the 5 MB copy, $0.00045; a heavy month of 200 plays is about $0.09.

**Proposed caps** (plan knobs `library_videos`, `library_video_bytes` in `common/plans.py`, server side, no app update; the daily clip caps still apply, so filling the cap takes Free 4 days, Pro 50, Max 40):
| Plan | Videos | Video bytes | At the cap, first month (all at $0.023/GB) | At the cap, at rest ($0.0125/GB + monitoring) | After 90 days ($0.004/GB) | Share of plan price (first month) | One-off to fill (analysis at $0.0023) |
|---|---|---|---|---|---|---|---|
| Free | 10 | 100 MB | $0.0023 | $0.0013 | $0.0004 | n/a | $0.023 |
| Pro | 500 | 5 GB | $0.12 | $0.065 | $0.021 | 0.8 % of $14.99 | $1.15 |
| Max | 1000 | 10 GB | $0.23 | $0.13 | $0.042 | 0.6 % of $39.99 | $2.30 |
Both limits apply; the library's own byte quota (2 / 100 / 300 GB) is shared with photos, so videos can never take more than the plan allows. Playing at the extreme (200 plays a month) adds $0.09. Even all three at the cap cost cents a month; the model cost of the clips is
the one in `VIDEO_UPLOAD_2026-11-28.md` section 7. The 14-day expiry of unused Create clips stays (it is what keeps abandoned uploads from costing anything).

## 5. Deletion paths
* **Delete an item** (`POST /library/items/delete`, photos and videos mixed): files (`v/`, `t/`), vector, rows (`m#`, `kv#`, `cm#`, `h#`), counters (`used`, `nv`, `vb`), year facet, collection counts, and the clip record with its same-file pointer. File and vector first, rows last, so a failed step leaves a listed item that can be deleted again, never an orphan. The same file can be added again afterwards.
* **Delete a collection**: the videos stay in the library (like photos). **Remove from collection**: the membership row and counts only.
* **Delete everything** (`POST /library/delete-all`): `o/`, `t/`, `v/` prefixes, all rows, vectors, and every clip record kept by the library.
* **Account deletion** (`common/deletion.py`): `MEDIA_PREFIXES` now includes `v/<user>/` (files, and the vector of any video whose row is gone is found through its file name); media rows (including `kv#`) go with the partition; `vidrec:`/`vidhash:` go in the usage step as before. The worker's role gains `s3:DeleteObject` and `ListBucket` for `v/*`. Tested with two people: only the deleted person's data goes.
* **Delete a clip in Create** (`DELETE video-uploads/{id}`) of a kept clip is a no-op (204): the library owns the files; deleting the library item removes it.

## 6. Search
`POST /library/search {query, kind?, limit?}` is the existing hybrid search: the question is read into `{text, from, to, places}`; a question that only names a time or place is the timeline (filtered, complete, both kinds);
otherwise the text is embedded and the vector index queried, now with videos in it. Additions:
* each video is embedded **once, at keep time, as a document**: summary + the per-second lines + the transcript **only when its sound is kept** (at most 1,000 characters), through the same Cohere Embed v4 model and space as photos and queries. Cost about $0.00004 a video; a search is unchanged (about $0.0004).
* **literal words**: the video index rows hold the same text; a query whose words (stop words removed) all appear in a video's description or kept speech puts that video first (`score` 1.0), partial matches follow the vector hits. This is what makes "gull" find a clip even if the vector is not close, and what keeps a video findable when its embedding failed. At most three pages (about 1,000 videos) are read, only the caller's.
* the vector query always asks for the most S3 Vectors returns (100) and the kind filter and the counts are applied to that list; the filter always begins with `user = caller` (tested: no query without it) and rows are re-read under the caller's partition.
* the answer carries `counts: {photo, video, all, exact}` of what the question matched, for the chips.

## 7. API (all routes need the Cognito token; `{user}` must be the caller; the library's base URL is unchanged) (the `POST /library/items` row and the `POST /videos/generate` row are SUPERSEDED in part: raw videos are added with `POST /library/videos`, and Create takes `{id, start, sound}` entries; see the raw doc)
Video object: `{id, kind: "video", added, taken?, w, h, bytes, duration, has_audio, sound, description, thumb_url, collections}`; the single-item answer adds `url` (the stored mp4, valid 10 minutes) and `lines`.
Photos gain `kind: "photo"`. **An app that sends no `kind` gets photos only** (so builds from before videos never receive an item they cannot show); the new apps always send `kind`.
| Endpoint | Change |
|---|---|
| `GET /library/summary` | `+ counts {photo, video, all}` (`count` stays photos), `+ videos {enabled, paused, limit_items, used_items, limit_bytes, used_bytes, can_add}` |
| `GET /library/items?kind=photo\|video\|all&limit&cursor&from&to&collection&place&counts=1` | `kind` filter (default photo); cursor paging for each kind; `counts=1` adds `counts {photo, video, all, exact}` for the view (free without filters, a bounded COUNT with them); `collection=` also filters by kind; `place=` returns no videos (clips carry no place) |
| `POST /library/items` `{clip_id, taken?}` | **new**: keep a ready clip. 200 `{status: "added"\|"duplicate", item}`. 400 `clip_not_ready`, 402 `library_videos_full` (`limit_items, used_items, limit_bytes, used_bytes, requires_plan`) or `storage_full`, 403 `video_upload_plan`, 503 `video_upload_paused`, 502 `keep_failed` |
| `GET /library/items/{id}` | video: `url`, `lines` |
| `POST /library/items/delete` | photos and videos in one list |
| `POST /library/search` | `+ kind`, `+ counts`, videos in results (`score` 1.0 for a literal match) |
| collections (`GET/POST .../collections`, `.../items`) | `+ counts {photo, video, all}`; `count` stays photos; adding a video works as for a photo |
| `POST /library/delete-all` | also `v/`, vectors, kept clip records |
| `POST /videos/generate` | `library_media` may name videos (become clips, counted by the plan as clips; 400 `clip_not_ready`) |
| `POST /videos/brief` | optional `library_media` (video lines are read from the item) |
| `GET capabilities` | `limits.library_videos`, `limits.library_video_bytes` |
| vidup `POST video-uploads` | an already kept file answers 200 `duplicate` with `kept: true, library_id` |
| vidup `GET video-uploads/{id}` | `+ kept, library_id` (no `thumb_url` for a kept clip: the library item has the poster); `DELETE` of a kept clip is 204 and deletes nothing |
`organize/*` (automatic collections) ignores videos. Errors keep the library's shape `{message, code?}`; messages are in the person's language (en, es).

## 8. Kill switch and failure modes
**Kill switch**: the same `stop_video_upload` (plans knob `vidup_enabled`, ops item, admin console). Paused: adding (`POST /library/items` and the clip upload) answers 503 `video_upload_paused`; listing, playing, searching, deleting and using library videos in Create keep working (as ready clips do today).
| Failure | What happens |
|---|---|
| Clip expired (14 days) before it was kept, or its files are gone | 400 `clip_not_ready`; nothing reserved |
| Copy to the library fails | the reserved bytes are returned, copied files removed, 502 `keep_failed`; the clip is untouched, try again |
| Library write conflicts (many at once) | retried; then 503 busy, files removed; same file added at the same time: the second is `duplicate` |
| Embedding fails (model outage) | the video is kept, marked `nov`, found by its words and in the timeline; no retry job yet (section 13) |
| Clip record lost after keeping | a Create request for the video answers 400 `clip_not_ready` (delete and add again); cannot happen without a manual delete |
| Plan cap or byte quota reached | 402 with the numbers; nothing deleted; the apps show the line from section 11 |
| Over the cap after a downgrade | view, play, delete only |
| Library video used in a video | copy failure 400 `clip_not_ready`, nothing charged; cost charged once |

## 9. Infrastructure (the main stack must stay under 500 resources)
Built with no new bucket, table, queue, function, role, index or stack. `cdk synth` of the main stack with dummy credentials, `-c videoUpload=1`: **422 resources before, 425 after** (+1 `AWS::ApiGateway::Method` for `POST /library/items`, +2 `AWS::Lambda::Permission` for it). The rest is policy text on existing roles:
library function: `v/*` next to `o/*`, `t/*`; `s3vectors:PutVectors`; `GetObject`/`DeleteObject` on the vidup bucket's `clips/*` only (no list, no put, no other prefix); launcher: `GetObject` on `v/*` in its separate retry policy (a statement more on its default policy made CDK drop the tombstone rights: see the test); account worker: `v/*`; request check: read-only on the media table (one variable).
The vidup stack needs a code deploy only (delete guard, `kept` in the clip view); its lifecycle rules are unchanged (the library copy lives in the media bucket). Tests: `tests/test_media_videos.py` (behaviour), `tests/test_media_videos_cdk.py` (resources and permissions).

## 10. Security
Same rules as the photo library, plus: the clip id is looked up only in the caller's partition (`vidrec:<sub>`), and the source keys must start with `clips/<sub>/` or the keep is refused; destination keys are built from the token's `sub` and a server-made id; no key, hash, cost or transcript appears in any answer (tested); signed links are made only after the ownership lookup; kept speech is the only speech stored and only when the person kept the sound (otherwise it is dropped at analysis and never in the library); another person's clip or item is "not found"; a vector query always begins with `user = caller`; the cursor for videos holds only a sort position (the partition is rebuilt from the token); the per-account daily clip cap and the plan caps bound add/delete cycles; the safety review is the clip pipeline's own and cannot be skipped (a library video exists only if its clip passed it).

## 11. Client UX brief (iOS, Android, web; one design, three native expressions) (SUPERSEDED for **Add**, **Upload progress per tile** and **Strings**: no sound question, no device cut, no "Adding" wording; read the client delta at the end of the raw doc. Structure, Tiles, Multi-select, Preview (now of the original), Empty states, Create and Accessibility stand, with `kind: video` tiles showing the real length)
Goal: calm, modern 2026, native to each platform (Apple HIG with the system materials on iOS; Material 3 on Android; WCAG 2.2 AA on web), a designer-quality screen, not a retrofit.

**Structure.** Large title "Media". Storage meter as now (opens the Storage sheet; the sheet gains "Videos 12 of 500"). Search bar: "Search photos and videos. Try 'cat on the sofa'". Then, under the search bar, the **segmented filter All | Photos | Videos with counts** ("All 128", "Photos 120", "Videos 8"; 1.2k style above 999). iOS: segmented control (or the system glass segmented bar); Android: M3 `SingleChoiceSegmentedButtonRow`; web: a `radiogroup` of three buttons. It sticks under the search bar while scrolling. The counts come from `summary.counts`, and from `search.counts` or `items?counts=1` while searching or filtering (the understood-query chips stay, removable, above the grid). The choice is remembered per device; default **All**. The apps always send `kind`.
**Add.** One "+" (toolbar button on iOS, extended FAB or top bar action on Android, a button on web) opens a small menu: **Photos** or **Videos**. Videos opens the system picker filtered to videos (iOS `PHPickerFilter.videos`, Android `PickVisualMedia.VideoOnly`, web `<input accept="video/*">`), the phone cuts the first 5 seconds (same code as Create), one question the first time: "Keep this clip's sound?" (a switch, remembered, default off), then the upload queue. First time only, one line: "Videos keep their first 5 seconds."
**Tiles.** Square, 3 columns on phones, 4 on tablets, grouped by month with sticky headers as now. A video tile is the poster with: a small translucent **play badge** (center, 28 pt, SF Symbol `play.fill` / M3 `play_arrow`), a bottom-left **duration chip** "0:04" (12 pt semibold white on a 60 % black scrim, contrast at least 4.5:1) and, only when the sound is kept, a small speaker mark next to it. No other badge. Photo tiles stay clean.
**Multi-select.** Long-press selects, drag extends, the bar offers Add to collection, Make a video, Delete. "Make a video" with videos in the selection shows the plan's room ("2 of your videos fit in a video on this plan", from `limits.video_clips_per_video`); over it, the button explains and offers the plan prompt only when `can_upgrade`. Delete confirms with the numbers by kind ("Delete 3 photos and 1 video?").
**Preview.** Long-press (and a Preview action in the context menu) on a video tile opens a preview that **autoplays muted and loops** the stored copy (`GET /library/items/{id}` gives `url`; start fetching when the press begins, show the poster until the first frame). iOS: context-menu preview; Android: a bottom sheet or popup preview; web: popover on hover and long-press. Tap opens the viewer (swipe between items; a video page plays with the system player, sound on when it was kept; under it "What happens" lists the second-by-second lines, collapsed by default; info: length, size, date, collections; actions: add to collection, Make a video from this, delete). Reduced motion or data-saver: show the poster with a play button, never autoplay.
**Upload progress per tile.** The tile appears at once with the device poster and a progress ring. One word for the whole path: **"Adding"** (cutting, uploading and preparing are all "Adding", percent only while bytes move). Done: the ring completes and the tile settles (no banner). Failure: the tile shows a small retry mark; the sheet line is "We could not add this video. Try again, or choose another." **Never say check, scan, verify, safety, review or moderation** anywhere, including accessibility strings and error codes shown to people (same wording rules as clips). Limits are said as limits: "You have added today's clips. They come back tomorrow." (`video_upload_quota`), "Your videos are full (10 videos). Pro holds more. You can also delete some." (`library_videos_full`; the server sends the message, in en and es).
**Empty and edge states.** Videos filter with none: a friendly illustration, "No videos yet", one button "Add a video", one line about the 5 seconds. Search with no video match: "No videos match. Try other words." (counts still shown). Offline: cached tiles, Add disabled with a line. Feature paused (`summary.videos.paused`) or not deployed (`enabled: false`): hide "Videos" in the Add menu, keep the filter (existing videos stay usable). `can_add: false`: the menu item stays and explains why.
**Create.** The composer's "My media" opens this same screen in picking mode (photos and videos together, same filter, search and counts); the sheet's confirm shows "Add 4 (1 video)". Picked videos go in `library_media` with the photos. A clip uploaded in the composer shows **"Keep in my media"** (calls `POST /library/items {clip_id}`), which turns into "In My media" (a check mark) on success or when the server answers `duplicate`; a file already kept answers `kept: true` at upload, so the composer shows "In My media" from the start.
**Accessibility.** Tile labels: photo "Photo, 14 July 2024, Phuket"; video "Video, 4 seconds, with sound, 14 July 2024. Waves roll onto a beach." (the description is the one line from the server). Segments: "Videos, 8 items, selected". Custom actions on every tile for what long-press does (Select, Preview, Add to collection, Delete); a visible Preview button on web for keyboard users (Enter opens, Space selects). Upload status in a polite live region ("Adding 2 videos", "Added"). Targets at least 44 pt / 48 dp; Dynamic Type and font scale (the segmented bar wraps its counts under the names, never truncates); focus rings at 3:1; reduced motion; light and dark; a poster alt equals the tile label. Haptics only for selection and completion, light.
**Strings** (en/es, all server or catalog based): Adding / Agregando; Keep in my media / Guardar en mis medios; In My media / En mis medios; No videos yet / Aún no hay videos; Videos keep their first 5 seconds / Los videos conservan sus primeros 5 segundos; Keep this clip's sound? / ¿Conservar el sonido de este clip?.

## 12. QA result (28 Nov 2026, account 552357225438, eu-west-1)
Deployed from commit `de02d47`: the vidup stack first (code only: two functions changed), then the main stack with `/tmp/deploy_qa_commit.sh` (`cdk diff` before each: main stack = +1 method `POST /library/items`, +2 invoke permissions, a new API deployment, code and policy text on existing functions and roles, nothing destroyed; vidup stack = two function code changes).
One real end-to-end with a generated 4 s clip (640x360, silent, 382 KB), a throw-away QA user (deleted at the end, with everything it made):
| Step | Result |
|---|---|
| Create slot, upload, analyse | 201, S3 204, 202; **ready in 7.2 s**; description "A test-pattern style scene of coloured vertical bars with a moving rainbow streak and grey shapes that change.", 4 lines; `c_vidup` **USD 0.0013** |
| `POST /library/items {clip_id, taken}` | 200 `added`; video 4.0 s, no sound, 316,238 bytes; media bucket holds exactly `v/<sub>/<id>.mp4` and `t/<sub>/<id>.jpg`; working copies in the vidup bucket: 0 left; the clip record lost its TTL, `kept` = the item id, `src: media` |
| Keep again, and the same file in Create | 200 `duplicate` (same item); upload create answers 200 `duplicate: true, kept: true, library_id` (no slot, no count, no analysis) |
| Summary and listing | `counts {photo 0, video 1, all 1}`, `videos {enabled, limit_items 10, used_items 1, can_add}`; `kind=video` 1 item, `kind=photo` 0, `kind=all` 1, no `kind` 0 (an old app sees only photos) |
| Detail | `url` plays: 200, `video/mp4`, 316,238 bytes; 4 per-second lines; no key in the link |
| Search `test-pattern`, `kind=video` | semantic mode, the video first (`score` 1.0 literal match), `counts` exact; the same word without `kind`: no video returned |
| Attach to Create (nothing rendered) | `POST /videos/brief` with `library_media: [id]`: 200; `POST /videos/generate` with the library video plus two clip ids on a Free account: 403 `plan_video_clips` at the plan gate, before any charge, copy or render, which shows the launcher counted the library video as a clip |
| Delete | item deleted: media objects 0, clip record gone, counts back to 0, used bytes 0; test user deleted |
IAM simulation on the deployed roles: launcher may `GetObject` on `v/*` and nothing else there; the library function may `GetObject` and `DeleteObject` on the vidup bucket's `clips/*` and may not `PutObject` there nor read `in/*`.
**Spend**: clip analysis USD 0.0013 (read from the record) plus the embedding of the description (about 0.00004), two searches (about 0.0008) and the request check and plan gate calls (about 0.003): **about USD 0.005**, under the USD 0.30 cap. Evidence: `test-evidence` (manual record, with the e2e log).
**Not verified on QA**: the launcher's real copy of a library video into a video's assets under its own role (the code path is unit-tested, the permission is simulated, no video was rendered by design); a long phone clip and real phone footage sizes (the size table in section 4 is a planning value); the preview playback in a client (no client yet).

## 13. Not done, and decisions for the lead
* **Default of `kind`**: absent means photos (protects old builds). If the lead prefers `all`, it is one line in `library.check_kind`, but the shipped apps would then receive videos.
* **Caps** (Free 10 / 100 MB, Pro 500 / 5 GB, Max 1000 / 10 GB) are proposals; they live in `PLANS` and can change without an app update.
* **Free gets library videos** (same reason as Free clips: a clip costs a quarter of a cent). To remove, set `library_videos` to 0 for Free.
* The tile thumbnail is the 360 px poster (photos use 480). A 480 px poster is a one-line change in the analysis worker (`M.poster`), and would need the vidup stack deployed.
* No backfill job for videos whose embedding failed (`nov`): they are found by words. A small sweeper (like the photo one) can re-embed them.
* The vector is of the description only; the poster frame is not embedded as an image. Adding the image vector (about $0.0005 a video) would let "red balloon" match what is drawn even when the description misses it.
* Smart (automatic) collections ignore videos on purpose; a "this month's videos" suggestion can come later.
* A kept clip stays in Create's recent-clips list (`kept: true`); the apps may hide those.
* Clients: web, Android, iOS follow this brief; the contract above is final unless the clients find a gap.
