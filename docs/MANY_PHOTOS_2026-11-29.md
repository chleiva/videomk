# Many photos and videos in one video (R230, R231) - 29 Nov 2026

Owner reports (29 Nov 2026, Android, QA backend):

1. 84 photos attached in Create, the account with unlimited credits: bottom sheet "Not on your plan - A video can use up to 60 photos. Nothing was charged." *"We shouldn't have a 60 photos limit. We should have more than 100, maybe 200 or more."*
2. Library picker, Videos tab, 6 selected: toast "Up to 6 videos in one video. Remove one to add another." *"It's allowing a maximum of 6 videos. We should have the same number in total of photos and videos. It can be any number."*

Rules this work implements:

* **ONE total per video: photos + videos together.** There is no separate cap on videos any more (it was 2 / 4 / 6 by plan, 6 as the hard backstop).
* The total is a **runtime plan knob** (no deploy): `photos_per_video_free` 30, `photos_per_video_pro` 200, `photos_per_video_max` 300 (plans config, `scripts/plans_admin.py config set <knob> <value>`; 1 to 300).
* **Unlimited (staff / test) accounts have no plan cap**, only the technical maximum **300** (`common/photo_ids.MAX_PHOTOS`), the same rule as R209 for video clips.
* A refusal says the real number and how many were picked, and names an upgrade only when a higher plan really allows more.
* Clients follow the server's number (`plan_max_photos` of GET `.../capabilities`) and show "N of M photos and videos".

## 1. Why the owner saw 60

His account is an unlimited test account, which has **the rights of Max** (`entitlements.evaluate`), and Max allowed 60 photos (Free 10, Pro 30). `plans.check_create` refused 84 > 60 with `plan_photos`; "Max" is the top plan, so the `.top` sentence ("A video can use up to 60 photos.") was used and the app drew it under its fixed title "Not on your plan". The app itself let him pick 84 because every client had its own fixed 100.

## 2. Every limit found

| # | Where | Old value | Why it existed | New value | Cost per item |
|---|---|---|---|---|---|
| 1 | `common/plans.py` PLANS `photos_per_video` | Free 10, Pro 30, Max 60 | plan ladder (docs/PLANS.md) | knobs `photos_per_video_<plan>`: 30 / 200 / 300, runtime | see section 4 |
| 2 | `plans.check_create` | refused above the plan's number, also for unlimited accounts (they are Max) | enforcement | unlimited: technical maximum only; the total counts photos + clips + library videos | - |
| 3 | `common/plans.py` PLANS `video_clips_per_video` and the `plan_video_clips` refusal | 2 / 4 / 6 clips per video | clip analysis cost, clips are rare | no separate cap: the field now equals `photos_per_video` (capabilities `video_upload.clips_per_video` reports the same number); the refusal is `plan_photos` over the total | clip analysis about USD 0.03 |
| 4 | `common/photo_ids.MAX_PHOTOS` (launcher `validate_options`, uploads, `valid_media_ids`, `valid_media_meta`) | 100 | "the engine catalogues them on contact sheets" | **300**, the technical maximum | - |
| 5 | `engine/format_options.MAX_PHOTOS` -> capabilities `max_photos` | 100 | mirror of 4 (a test checks) | 300 | - |
| 6 | `common/vidup.MAX_IDS_PER_VIDEO` (launcher `video_assets`, `video_brief`, library videos) | 6 | hard backstop for clips | 300 (= the total) | clip analysis about USD 0.03 each |
| 7 | API Gateway request model of `POST .../generate` (`backend_stack.py`) | `media` 100, `library_media` 100, `video_assets` 6 items | body validation before any code runs | 300 each (a test pins the first two to `MAX_PHOTOS`) | - |
| 8 | `uploads_api` count per call and per day | 1..100 a call, **600 photos a day** | abuse ceiling | 1..300 a call (one quota write, all or none), **1500 a day**; the presigned POST lives `min(3600, 900 + 8 x count)` s | S3 PUT, negligible |
| 9 | `sf_launcher` `head_object` per photo, library `copy_object` per photo, `bring_video_clips` | sequential: 300 would not fit the launcher's 10 s | - | 16 at a time (`common/fanout.py`) | negligible |
| 10 | `video_retry` (check, restore, copy up) | sequential | - | 16 at a time | negligible |
| 11 | `mark_failed_handler.keep_uploads` | `media[:200]` | bound | `media[:MAX_PHOTOS]` | S3 copy |
| 12 | `engine/usermedia.prepare` | all cleaned copies held in memory (up to 3 MB each in a 4K video: 300 would be about 1 GB in a 4 GB function) | - | chunks of 40 (`PREPARE_CHUNK`) | - |
| 13 | `engine/handlers/plan_handler` story call `max_tokens` | 4,500 flat (cut a 300-photo story off, then silently replaced it by the mechanical grouping) | - | `curate.story_max_tokens(n)`: 4,500 up to 60 photos, then +60 a photo, at most 24,000 (100: 6,900; 200: 12,900; 300: 18,900); a cut-off answer is logged `PHOTO_STORY_CUT` | see section 4 |
| 14 | `engine/curate.max_used(minutes)` (length capacity) | 85 % of the seconds, 1.0 s a photo (51 a minute) | collages show several at once | unchanged (see section 6) | - |
| 15 | `common/lv_plan.MAX_VIDEOS` and `lv_api.MAX_VIDEOS` (long-video summaries) | 4 videos a job | cost and the workflow's history | per plan: the same knob (30 / 200 / 300), unlimited: 300 backstop; plus **`MAX_JOB_MINUTES = 600`** of source video in one job (old worst case: 4 x 123.6 = 494 min) | credits: 1 per 5 minutes of each video (unchanged) |
| 16 | `lv/eta` job estimate | the slowest video (right for up to 4 side by side) | - | waves of `VIDEO_CONCURRENCY = 4`: `lv.eta.job` | - |
| 17 | `common/library.MAX_IDS`, `MAX_SLOTS_PER_CALL`, library search page | 100 a call | page sizes of the library API, not per-video limits | unchanged (the apps chunk) | - |
| 18 | `common/plans.py` `library_videos`, `storage_bytes` | 10 / 500 / 1000 videos, 2 / 100 / 300 GB | My media storage (a different limit: what a person may keep) | unchanged | storage |
| 19 | Web `MAX_VIDEO_PHOTOS` (create.ts), `MAX_SELECT` (library.ts) | 100 | client copy | `lib/photoLimit.ts`, follows `plan_max_photos` | - |
| 20 | Android `PhotoLimits.MAX_PHOTOS`, `VideoCap.MAX = 6` | 100 and 6 | client copies | follow the server; one total | - |
| 21 | iOS `PhotoLimits.maxPhotos`, `VideoCap.max = 6` | 100 and 6 | client copies | follow the server; one total | - |
| 22 | iOS APIClient: any 403 is "unauthorized" (sign-out) | - | - | `plan_photos` is read as a refusal (message shown); other `plan_*` codes keep the old behaviour (see section 8) | - |
| 23 | Android `AndroidManifest` heap | default | prepared JPEGs wait in RAM until uploaded: 200-300 x about 0.5-1 MB | `largeHeap="true"` (check on a device) | - |

Not limits of this feature (checked): the intake safety check is text only (no per-photo call; the photo safety verdict is part of the contact-sheet call); the renderer loads photos per 30 s chunk (memory is bounded by the chunk, not by the count); Step Functions input holds ids only (300 x 16 characters + `media_meta` about 25 KB, far under 256 KB); the plan is written to S3, only `beat_ids` go through the workflow; `PHOTO_ID_RE` is `P\d{1,3}` (up to P999).

## 3. Message texts

Server (en / es; same i18n key names as before, new ones added; released apps show the server's `message`):

| Key | en |
|---|---|
| `plan.photos` | You can use up to {max} photos in one video. Choose {max} or fewer (you picked {picked}). {plan_name} lets you use up to {more}. |
| `plan.photos.top` | You can use up to {max} photos in one video. Choose {max} or fewer (you picked {picked}). |
| `plan.media` (photos and videos together) | You can use up to {max} photos and videos together in one video. Choose {max} or fewer (you picked {picked}). {plan_name} lets you use up to {more}. |
| `plan.media.top` | You can use up to {max} photos and videos together in one video. Choose {max} or fewer (you picked {picked}). |
| `plan.photos_max` (the technical maximum, 300) | A video can use up to {max} photos and videos together. Choose {max} or fewer (you picked {picked}). |
| `vidup.too_many_clips` (`too_many_video_clips`, now with `max` and `picked`) | A video can use up to {max} photos and videos together. Remove some and send it again. |
| `lv.err.too_many_videos` (long summaries, 400) | A summary can use up to {max} videos. Choose {max} or fewer (you picked {picked}). |
| `lv.err.job_too_long` | A summary can use up to {max} hours of video in all. The videos you picked add up to {hours} hours: remove some or trim them. |

The 403 is `code: plan_photos`, `limit: {photos_per_video: N}`, `requires_plan` null when no higher plan allows more. The upgrade is offered only to a HIGHER plan whose number covers what was picked (odd knob settings can no longer name the plan the person is on).

## 4. Cost per photo and the caps

Prices from `engine/llm.py` (USD per million tokens): Sonnet 5 2.0 in / 10.0 out; Haiku 5 0.10 / 0.50.

| Stage | Per photo | 100 | 200 | 300 |
|---|---|---|---|---|
| Intake: upload (S3 PUT, GET, delete) and the 300 safety checks | no model call (the safety verdict is in the contact-sheet answer) | ~0 | ~0 | ~0 |
| Catalogue: 1 contact sheet per 10 photos (about 1,000 image + 600 text tokens in, 900 out, Haiku) | USD 0.00006 | 0.006 | 0.012 | 0.018 |
| Story: one text call (about 46 tokens in and 30 to 60 out per photo, Sonnet) | USD 0.0004 to 0.0007 | 0.04 to 0.07 | 0.08 to 0.14 | 0.12 to 0.21 |
| Script: the director sees the used photos (about 40 tokens each) | USD 0.00008 | 0.008 | 0.012 (at most 153 used in 3 min) | 0.02 |
| **Total before render** | about USD 0.0005 to 0.0008 | **0.05 to 0.08** | **0.10 to 0.16** | **0.15 to 0.25** |
| Render | depends on the video's minutes, not on the photos | | | |
| Storage of the cleaned copies | about 0.5 MB a photo, USD 0.00001 a month | | | |

Caps: Free 30 (USD 0.02), Pro 200 (USD 0.10 to 0.16), Max 300 (USD 0.15 to 0.25). One credit costs us about USD 0.15 (`cost_per_credit_usd`), so even 300 photos add about one credit of cost to a 3-minute video that is charged 3 credits at least. Free's 30 fits Free's length (45 s asked: 38 photos fit). All three numbers are knobs; lower one if the real bill says so. Videos (clips) cost about USD 0.03 each to analyse, which is the cost the daily clip quota and the daily money ceiling (`vidup_global_daily_usd`) keep in check (not changed here, see section 8).

## 5. What changed, per layer

**Backend**
* `common/plans.py`: knobs, `rights()` reads them, `check_create` counts photos + clips against the one total, `unlimited` bypass, honest `PlanError` params (`picked`, `more`); `common/wallet.py` reports the technical maximum as `photos_per_video` for an unlimited account (capabilities `plan_max_photos`).
* `common/photo_ids.py`, `engine/format_options.py`, `common/vidup.py`, `backend_stack.py` (API model), `uploads_api.py`, `common/usage.consume(n=...)`, `common/fanout.py`, `sf_launcher.py`, `video_retry.py`, `generate_video/handlers/mark_failed_handler.py`, `video_brief.py`.
* Long videos: `common/lv_plan.py` (`max_videos`, `MAX_JOB_MINUTES`, capabilities `long_video.max_videos`, `max_job_minutes`, per plan `max_videos`), `lv_api.py`, `common/lv_credits.py` (the charge refuses `too_many_videos` before anything is taken), `lv/eta.py`.
* Engine: `engine/usermedia.py` (chunks), `engine/curate.py` + `handlers/plan_handler.py` (story room).
* i18n en + es (the repo ships no other language), `scripts/plans_admin.py` notes.

**Clients** (nothing built; the lead builds)
* Web: `lib/photoLimit.ts` (one value for the page, set by `parseCapabilities`), Composer, My media, MediaPicker (`limitByKind` with a total), counter "84 of 200 photos and videos" near the limit.
* Android: `PhotoLimits` follows `plan_max_photos` (`ComposerViewModel.applyCapabilities`); `VideoCap` is the same total; the library picker has no video cap (the toast of the screenshot is gone); counters and strings say "photos and videos"; new title "Too many photos" for a `plan_photos` sheet (en/es); `largeHeap`.
* iOS: `PhotoLimits` follows the server (`CreateModel.applyLoadedCaps`), `VideoCap` is the same total, clips and photos count each other, `plan_photos` is a readable refusal instead of a sign-out, strings en/es.

## 6. Engine behaviour with 200 photos and 3 minutes (what happens today)

Deterministic parts, tested without a model (`tests/test_many_photos_r230.py`):

* Upload: one presign call for all photos (300 conditional writes became one), 4 at a time from the phone.
* Launcher: 300 HEADs and, for My media photos, 300 copies at 16 at a time (about 1 to 2 s instead of 10 or more).
* Plan step (4 GB, 15 min): cleaned copies in chunks of 40; 20 contact sheets (200 photos) described 5 at a time; one story call (about 9,500 input tokens for 200 photos, 13,700 for 300 with every field filled).
* **Capacity**: `curate.max_used(3) = 153`. With 200 photos in 3 minutes **153 are used and 47 are left out** as `surplus` (poor quality and near-duplicates first, then the middle thins out evenly; first and last photo stay). 300 photos need 5.9 minutes (`minutes_for`): in 5 minutes 255 are used, in 8 minutes all 300. The apps already tell the person this before sending (`PhotoCapacity.hint`, with a suggested longer length) and sending is still allowed. The video's length is **not** extended automatically: credits depend on the length asked, so a silent extension would charge more than the screen showed.
* If the story answer is cut off or unusable, `reconcile` falls back to a mechanical grouping that still uses the capacity (collages of up to 6 at this pace); a cut-off is logged.
* Pace for 200 photos in 3 minutes is "dense" (0.8 s a photo): collages of 5 to 9 are the main device (`photo_collage`, minimum 4 s a scene). Unverified until a live run: how long the finished video really is when many collages each need their 4 s minimum; the timeline never makes a video shorter than asked, and the narration of photo beats is kept to one or two sentences.
* The director's `expected_beats` still uses the photo count (not the moment count) in two places (`v3/director.py` lines for the look policy and `fit_script`'s `min_beats`); with photos nothing is dropped (`drop_beats` is off), so it only shapes the art-direction expectation. Left as is.

Videos (clips) with many in one video: the planner prompt lists every clip (about 250 tokens each) and asks for one `clip` beat per clip. There is **no capacity rule for clips** like the photos have: 60 five-second clips in a 3-minute video will run longer than 3 minutes (the length asked is what is charged). Recommended follow-up (not done, it needs a design decision): the apps suggest a longer length from the number of attachments, as they do for photos.

## 7. Verification

* Offline, no model: the tests listed in `test-evidence/` (backend targeted files, web vitest, Swift package). Android JVM tests are written (`PhotoTest`, `AttachMenuTest`) but were **not run** (no app builds on this machine).
* Live check after the lead deploys: one QA video with about 100 public-domain photos through the app's photo upload path, a throwaway Max user, cap USD 1.50, one video, no retries. Optionally one cheap check with 2 or 3 short videos if it fits the cap. Expected cost of the 100-photo video: analysis about USD 0.05 to 0.08 plus the script and render of a 2-minute video (about USD 0.3 to 0.5).

## 8. Open items and risks

* Deploy order: server first (the new apps read `plan_max_photos` and `clips_per_video`); a new app against an OLD server would treat the old per-plan `clips_per_video` (2 / 4 / 6) as the total.
* Android keeps prepared JPEGs in memory: about 100 to 300 MB at 200 to 300 photos. `largeHeap` helps; a durable fix is to keep them as cache files. Check on a real device with 200 photos.
* Daily clip analysis quota (Free 3, Pro 10, Max 25, unlimited accounts 500) and the day's money ceiling are cost controls and were NOT changed: picking 100 *new* videos from the camera roll in one day hits the quota. My media videos already prepared are reused. The lead should decide whether those daily numbers should follow the new total.
* The long-video job backstop `MAX_JOB_MINUTES = 600` is a safety number for the workflow's 25,000-event history; unmeasured beyond 4 videos. Tune it after a live check.
* iOS still treats every other 403 `plan_*` (length, resolution, watermark) as a sign-out (the Android audit P0-2 of 27 Nov); only `plan_photos` was made a refusal here.
* The apps' own refusal sheets keep their old title "Not on your plan" in already released builds for the new messages; the message under it is honest.
