# Create: fire and forget (R192, design, 29 Nov 2026)

**Status: design approved; FIRST SLICE (WP0 + WP1 + WP2, library videos only) BUILT, see section 10 (branch `fire-forget-build`). WP3 (durable background upload, Android and iOS clients) BUILT, see section 11 (R205, branch `durable-upload`).** WP4 to WP6 are not built.
Evidence labels: **C** read in code (file:line), **L** read from QA logs/metrics today (read-only, counts and codes only, no user data), **E** estimate or hypothesis.
Owner request: "I send the videos, I send the prompt, done, the app works in the background. It doesn't even let me go. Problems come as a push notification. No warnings on Create."

## 1. Decisions needed from the owner (3)

| # | Decision | Recommendation |
|---|---|---|
| D1 | A clip that cannot be prepared (unreadable, refused by the safety check, daily clip allowance used) | **Make the video without it** and say so on the done card and in the same "ready" push; fail and refund only when nothing usable is left. No question, no pause. |
| D2 | Push provider. There is no server push today. | **Firebase Cloud Messaging for both Android and iOS** (one sender, one token table; iOS reaches it through an APNs key you upload to Firebase). You provide: a Firebase project and one APNs auth key (same kind of input as the pending DeviceCheck key). Until then the existing local "Tell me when it's ready" keeps working. |
| D3 | A question nobody answers | **Wait 24 h with one reminder at 6 h, then go ahead with our best guess** (the video is made as if the check had no question, which is what every client already does when the check is slow or fails) and the card says so. Credits stay reserved the whole time. |

## 2. What happens today (investigation)

### 2.1 "Preparing videos", all three clients: it is a client-side gate in front of Create

| Question | Answer |
|---|---|
| What is it? | Not a library thing and not a transcode on the phone. When a My media video is attached, the client asks the server to **prepare** the chosen 5 seconds: `POST /users/{u}/video-uploads/from-library {library_id,start,sound}` (`backend/lambdas/vidup_api.py:135`), then polls `GET video-uploads/{clip_id}` until `ready`. The server cuts the 5 s from the raw original by ranged reads, runs the normal clip analysis (`vidup_analyse.py:398`, vision verdict, description, optional speech-to-text), and writes an ordinary clip record. About USD 0.003 per clip (**L**). |
| When does it run? | **At attach time** (after the "Which 5 seconds?" sheet is answered or dismissed), not at Create. `LibraryClipController.choose/prepare/poll` (Android `core/LibraryClips.kt:100-168`, iOS `LibraryClips.swift:157`, web `lib/libraryClips.ts:93`). This matches `MEDIA_VIDEOS_RAW_2026-11-29.md` section 6 ("the app calls prepare as soon as the person attaches the video"); the doc's "prepare at Create" means only that Create *resolves* the prepared clip. |
| Why does it block Create? | Two reasons that agree: (1) **server precondition**: the launcher resolves each library video to its prepared clip and answers `409 video_preparing / video_not_prepared` if there is none (`sf_launcher.py:270-280`), so a video that is not ready cannot be sent; (2) **client gate** on top: `libraryClipper.gate` is `Wait` while any clip is `NeedsChoice`/`Preparing` **or `Failed(Stalled)`**, and Create returns early with "Your videos are being prepared. Create will be ready in a moment." (Android `ComposerViewModel.kt:392-395`, iOS `CreateView.swift:732`, web `Composer.tsx:211-224`). It is a client-only wait mirroring the 409; there is no server-side reason a prepare must finish before Create. |
| What else holds the person on the screen? | (a) Create itself: `CreateSubmit.closeIsBlocked(Starting)`: while the request check ("Checking your request", up to ~4 s, `video_brief`) and the send run, the form is locked and the close icon does nothing; **the phone's photos are uploaded inside that send** (`AppViewModel.send`, `uploadPhotos`, memory-only `photoData`). (b) The prepare/poll coroutines live in the Composer ViewModel scope, so they survive navigation inside the app but are **lost when the process dies**, and a draft with unprepared videos has no persistence. (c) Back is `BackHandler { close() }` (`CreateScreen.kt:314`); no background job exists that could carry the draft on. |
| If the user leaves mid-way | Within the app: preparation continues (ViewModel alive) but nothing sends the video; the draft is lost on discard. Process killed: the draft, the attached files and any partial upload are gone; the server's prepared clips stay cached for 14 days, so re-attaching is instant and free. |

### 2.2 Why the two clips stalled (second screenshot): **not a server failure; most likely a client rule. Fix regardless.**

Facts (**L**, QA analyse + api logs and CloudWatch metrics for the last 14 h; no user ids read):
* Every `from-library` prepare in that window ended `status=ready` in **14 to 31 s** of Lambda time (every one I counted in the window); **0** `failed`, **0** `Task timed out`, **0** errors in the analyse function; the only API error in 3 days is an old IAM gap of 28 Nov. The 120 s Lambda timeout (`vidup_stack.py:112`) was never reached.
* Async queue delay (analyse has reserved concurrency 5, shared with raw-library ingest, `retry_attempts=0`): max **35 s**, 13 throttles in the busy hour; Lambda re-queues throttled events, so this adds seconds, not minutes.
* So the server finished well inside the client's budget. "Still preparing, taking longer than expected" is `VideoProblem.Stalled`, which the client raises in only two ways (`LibraryClips.kt:167,172`): **(1)** `elapsed > GIVE_UP_MILLIS` (5 min, wall clock, `VideoClip.kt:323`) checked **before** the next status call, so a phone that was asleep, backgrounded or dozing during the poll `delay` comes back after 5 minutes and declares a stall without asking the server once more; **(2)** five consecutive status exceptions of any kind (token refresh, a dropped connection, a parse error) (`MAX_STATUS_ERRORS=5`). Then `gate` treats `Stalled` as `Wait` (`LibraryClips.kt:141`), which is why the banner never goes away and why Create stays disabled even though the clips are ready.
* **E (to confirm in one deterministic test, no model):** (1) is the most likely, because "Try again" re-asks and the server answers a cached ready clip at once. I could not map the owner's two clips to log lines (no user ids). Source length is unlikely to matter: only the first 5 s is read (ranged reads) and HEVC is on the allowed list.
* **Bug to fix regardless (WP0):** give-up must make one last status call before declaring `Stalled`; `Stalled` must never be a gate; status errors count only if consecutive and tolerate token refresh. In the new design the client no longer polls at all (section 4), but the same rule is worth keeping for the job card's file progress.

### 2.3 The failed Create: "'video_assets' must be a list of at most 6 different clip ids"

* Cause (**C**): `sf_launcher.py:132-133` and `:283-284`. Library videos become clips and are **merged with the clips taken in Create** (`merged = video_assets + library clips`); if that is more than `vidup.MAX_IDS_PER_VIDEO = 6` (`common/vidup.py:33`) the launcher returns a raw English string with no `code`, the same text for every plan, and no i18n. The plan limit has its own friendly answer (`plan_video_clips`: Free 2, Pro 4, Max 6 per video, `plans.py:30-40,271`); the 6 is the hard backstop and neither the plan check nor the picker counts the merged total up front. The exact mix on the owner's request (clips taken in Create plus 2 library videos) is not in the logs I read.
* Fix (WP0, backend S): give the over-cap answer a `code` (`too_many_clips`) and a localized plain sentence ("A video can use up to N clips. Remove M."); count library videos in the same place as the plan gate. Client side: the cap becomes a **picker-time check on every platform; R191 adds it, this design does not duplicate it.**
* After Create, a deterministic server validation can still fail (race, old client, plan change). Rule: the job ends `FAILED`, credits refunded once, the push says a plain sentence in the person's language ("We could not start your video: it uses more clips than your plan allows. Edit and send again."), the card offers **Edit and send again** (reopens Create with prompt and attachments filled in) and **no Try again** (the job row carries `retryable:false` for deterministic codes; `video_retry` already refuses when retried enough). Raw server text is never shown (mapped from `code`, unknown codes get one generic sentence).

### 2.4 Server side: can the whole job run after Create?

| Piece | Today | What is needed |
|---|---|---|
| Launcher (`sf_launcher.handler`) | One synchronous request: validates, safety gate (`gate_and_look`), plan gate, checks every photo exists in S3, resolves library videos to **already prepared** clips (409 otherwise), charges (`wallet.charge`, exact buckets stored in the row), writes the row, starts the Step Functions execution (`:497-640`). Idempotent: `client_request_id` gives a deterministic `video_id` (uuid5) and replays return 202 (`:369,500`). | Accept `library_media` entries **without** a prepared clip (store `{id,start,sound}`), and accept a request whose device files are still on the phone. Everything cheap and deterministic stays synchronous at accept time (plan, credits quote, safety of the prompt, caps). |
| Credits | Hold = charge at start, exact refund on failure/cancel (`wallet.refund`, `refund_video`, cancel route `video_retry.cancel_handler`, safety net `recover_handler.guard`); refunded once (`refunded` flag). | Nothing new. Reserve at accept, refund on any pre-generation failure with the same function. A skipped clip does not change the price (price depends on length). |
| Prepare as a workflow step | `vidup_api.from_library` + `vidup_analyse.run` (record `analysing` -> `ready`), cached by `hash+start+sound`, counted against daily clip allowance and the global budget. | A first step `PrepareMedia` runs the same function for each pending library entry (parallel, Catch per entry), then `bring_video_clips` runs unchanged. Idempotent by the existing cache key. |
| Recovery/resume | `docs/VIDEO_RECOVERY_2026-11-29.md`: `Recover`, `guard`, `POST .../resume` creating execution `<id>-x<n>` with `{resume:true}`; nothing that exists is rebuilt. | Reused: the job's `phase` and per-entry state live on the Videos row; a re-entered execution skips finished steps. |
| Questions | `video_brief` (Haiku, 4 s, scope `full`): safety, support, look and at most 3 questions with 2-5 options; the client shows them in a **blocking sheet before generate** (`CreateSheetKind.Asking`); a slow or failed check just proceeds without a brief (`INTAKE_AND_SAFETY.md`). **No server state for a question exists**, and the 60-minute execution timeout makes waiting inside it unsafe. | Run the same call (no new prompt) as a job step; if it returns questions, park the job in `NEEDS_ANSWER`. |
| Stack limits | Main stack is at about 490 of 500 resources and had 503 with three routes (`MEDIA_VIDEOS_RAW`). | **No new API route and no new main-stack function:** ride on existing routes with a body discriminator (the R186 precedent), put the new small state machine and sender in the vidup stack or a new `-job` stack (pattern of `vidup_stack.py`). Check `cdk diff` first. |

### 2.5 Uploads from the phone

| Item | Today |
|---|---|
| Photos in Create | Resized in memory and sent by presigned POST **inside the Create send** (Android `AppViewModel.send`: `uploadPhotos`, progress "Preparing 3 of 7"); memory-only (`photoData`), no resume, not backgrounded. |
| Videos taken in Create (device file) | The phone cuts the first 5 s (`ClipMedia`) and uploads the small clip while the draft is open (`VideoClip.kt`), in the ViewModel scope; no resume after a kill. |
| Raw videos to My media | The good pattern: bulk slots, multipart **resumable** upload (`parts_done` from the server fills what the phone lost), state saved at every step (`RawVideoQueue.kt:120`), **Android data-sync foreground service** (`RawVideoController.kt:279`, manifest FOREGROUND_SERVICE_DATA_SYNC), **iOS background `URLSession`** (`RawUploads.swift:48`). No WorkManager. |
| Backgrounded/killed | Raw queue: resumes on next launch (and iOS by the OS session). Photos and Create clips: lost. |

### 2.6 Push today

* **Server: nothing.** No device-token table, no FCM/APNs/SNS sender, no events (grep of `backend/`: only admin/alarm SNS). The owner-facing "video ready" is a **local** notification: iOS `ReadyNotifier` (`MakingScreen.swift:120`), Android `data/ReadyNotifier.kt`; both poll while the OS keeps the app alive (Android every 15 s for up to 30 min) and both say so ("there is no push yet"). Android already declares `POST_NOTIFICATIONS`; the "Tell me when it's ready" switch asks for permission. `MakingEvents.onFinished` is the prepared seam.
* Needed for this feature: token registration, a sender, three templates, the per-event dedupe (section 6).

## 3. Target flow (what the person sees)

1. They type the request, attach photos and videos. **Create is enabled as soon as there is a prompt.** No "preparing" line, no amber card, no "Which 5 seconds?" blocking (the question stays optional and never gates; unanswered means "from the start, no sound", as `dismiss()` already does).
2. Tap Create. The server accepts in about a second (cheap checks, credits reserved, price was already shown). If the phone is offline, the job is saved on the phone as **Waiting for connection** and sent automatically later. The Create screen closes straight onto Home.
3. On Home the request is a **job card**: title, a thin progress line and one calm sentence.

| Card sentence | Phase |
|---|---|
| Sending your files, 3 of 7 | device files uploading (real bytes/percent), continues in the background |
| Getting your videos ready | server prepares library videos (no number needed; the person does nothing) |
| Needs your answer: Who is this for? [Answer] | a clarifying question |
| Working on it | the existing making flow (scenes, etc.) |
| Ready [Play] / Made without 1 clip [Play] | done |
| Needs attention: 2 files did not send [Try again] [Remove] | upload failed after retries |
| Could not make it: <plain reason> [Edit and send again] | failed, credits back |

4. The person can leave the app. Push only for: **ready**, **needs your answer**, **could not make it / needs attention**. Never for "uploaded" or "started". Notification permission is asked **after the first accepted Create**, on the job card, with the reason ("We'll tell you when it's ready, or if we need something from you. Nothing else."); a "no" costs nothing (the card is the fallback and the existing local notifier stays).
5. Question UX: the card shows the same question sheet content (up to 3 questions, 2-5 options) in a normal sheet opened from the card or the push. It never blocks anything else. Skip = best guess now. Unanswered: reminder at 6 h (the only second push), best guess at 24 h, card says "We chose for you" (D3).

## 4. State machines

**Client (one persisted job record per Create, survives kill):**
`Draft -> Queued (offline or sending) -> Accepted(video_id) -> {Uploading n/m | Server phases mirrored from the row} -> Done | Failed | Cancelled`.
The record holds: `client_request_id` (reused on every retry, so a lost answer never duplicates or double-charges), prompt/options, attachment list with local URIs and per-file upload state, accepted `video_id`. Files are referenced by URI as the raw queue does; **photos are written to the app cache before Create** (not memory) so a kill does not lose them. Deleting an attached file mid-upload removes it from the record; the job continues without it (server `files_expected` is patched by the `files-complete` call listing what was sent).

**Server (new `phase` on the Videos row, before the existing statuses):**
`RECEIVING` (files expected, waiting) -> `PREPARING` (library entries) -> `NEEDS_ANSWER` (optional) -> existing `ASSETS_CREATION ... COMPLETE` | `FAILED` (refunded) | `CANCELLED` (refunded). Old apps never see the new values: they send the old request and get the old flow (`deferred:true` flag opts in).

A small **pre-flight state machine** owns RECEIVING..NEEDS_ANSWER and then starts the unchanged generate state machine (so its 60-minute timeout is not eaten by waiting): `WaitFiles` (until `files-complete` or the deadline) -> `PrepareMedia` (Map over library entries, Catch per entry = skip with a reason) -> `Intake` (the existing `video_brief` call; questions -> `NEEDS_ANSWER`, `waitForTaskToken` with a 24 h timeout, answers or timeout continue) -> `StartGenerate` (existing `start_execution`). Deadline for files: 48 h, then cancel and refund (a push at 30 min "Open VideoMK to finish sending your files" is the only nudge).

## 5. API and data model (no new routes)

| Change | Detail |
|---|---|
| `POST /videos/generate` (existing) | New optional `deferred: true`, `files:[{id,kind,size}]` (device files still to come), `library_media` entries `{id,start,sound}` accepted unprepared. Answer 202 `{video_id, uploads:[slot...]}` (same presign as `uploads_api`). Replay by `client_request_id` returns the same answer. Deterministic refusals (credits, plan, cap, safety) stay synchronous with `code`. |
| Files done | Body discriminator on an existing video route (precedent: R186 `POST /items/{id}`): `{files_complete:[ids]}`; advances `RECEIVING`. |
| Answers | Same route, `{answers:[...]}`; or skipped. Calls `SendTaskSuccess`. |
| `GET /videos/{id}` and list | Add `phase`, `progress:{files_done,files_total}`, `question:{...}|null`, `notes:[{kind:"skipped_clip", name?}]`, `retryable`, `error_code` (never raw text). |
| Row fields | `phase`, `files_expected`, `files_done`, `receive_deadline`, `prepare:[{id,start,sound,state,clip_id,reason}]`, `question`, `answers`, `answered_by:"user"|"default"`, `skipped:[...]`, `push:{ready,failed,asked,reminded}` (dedupe flags, conditional writes), `retryable`. Credits: existing `charge`, `refunded`. |
| Push | `POST /devices/push-token` on the existing device route family (`device_api`) with `{platform, token}`; item `push#<device>` in an existing table; sender Lambda (FCM HTTP v1) with three templates in the person's language; removed on account deletion (`account_deleter`) and on token errors. |
| Error mapping | Every server `code` -> one plain localized sentence; unknown -> one generic sentence. Raw `message` strings are never shown. |

## 6. Failure and retry cases

| Case | Behaviour |
|---|---|
| Offline at Create | Saved locally, card "Waiting for connection", sent on reconnect with the same `client_request_id`; cancel/delete from the card. |
| Answer lost after accept | Replay with the same id returns the existing job (exists today). |
| Upload fails (network, 4xx expired link) | Auto-retry with backoff and fresh links (raw queue does this); after 3 tries the file shows "did not send" with **Try again** / **Remove** on the card; the job stays `RECEIVING`; push only if still stuck at 30 min and app not running. |
| App backgrounded / killed mid-upload | Android foreground service keeps going; iOS background session continues; on next launch the queue resumes from `parts_done`; photos from the cache files. |
| User deletes an attached file mid-upload | Removed from the record, upload aborted, job proceeds without it; if nothing is left to make a video from, the job is cancelled and refunded. |
| Low storage | Before Create the client checks free space for the cache copies; if too low it uploads photos straight from the source URIs and says nothing unless it fails; a failed copy is a normal "did not send" with Try again. |
| Library video deleted before prepare | Skipped (reason `gone`), rule D1. |
| A clip cannot be prepared (rejected, quota, failed) | **Rule D1: continue without it.** Reason recorded, one line on the done card ("Made without 1 clip: IMG_5.MOV could not be used"), included in the ready push, never its own push. All unusable and no photos -> `FAILED`, refunded, push "We could not use your videos". Safety refusals use neutral wording and keep the existing strike/policy rules (real verdicts only). |
| Deterministic server failure after accept | Section 2.3: failed, refunded, plain push, **Edit and send again**, no Try again. |
| Transient server failure | Existing `Recover` / `resume`; the card shows "Working on it" until it really fails. |
| Question never answered | D3. |
| Cancel | Existing cancel route: refund once, files cleared; allowed in every phase from the card. |

## 7. The cap and the long-video plans (R189)

* The count cap is a **render/planner limit on short moments**, not a cost limit: each clip uses 5 s of its source (`USED_SECONDS`), prepare costs about USD 0.0025 to 0.007 per clip including describe and compute (**L**, QA `VIDUP_DONE`), so 6 clips cost about USD 0.02 per video whatever the source length. Source minutes do not enter the cost of a clip.
* Recommendation: **keep a clip count, as plan knobs (Free 2, Pro 4, Max 6, `plans.py`); keep 6 as the hard ceiling**; do not turn it into minutes. Do not raise it before one QA render shows the planner can place more than 6 moments in a 3-minute video.
* Long video is a different unit: LV design (`LONG_VIDEO_SUMMARIZATION_DESIGN.md`) costs about **USD 0.015 per source minute** (**E**; speech-to-text 20 to 50 %) with limits in **source minutes** per video and per job (Free 5/15, Pro 30/120, Max 120/360, D3 of that doc) and price 1 credit per started 5 min. When it lands, a video attached for summarization counts against that minute budget and **not** against the clip cap; the picker shows whichever applies. Same fire-and-forget job model (that design also has quote, reserve, refund, resume), so the job card and push are built once here and reused.

## 8. Effort and work packages (dependency order; start after R191 is merged)

| WP | Work | Backend | Android | iOS | Web |
|---|---|---|---|---|---|
| 0 | Fixes regardless: poll gives up only after a last status call and `Stalled` never gates (client, in WP3); `too_many_clips` code + localized sentence (backend); error-code mapping | S | S | S | S |
| 1 | Server prepares: launcher accepts unprepared library videos; `PrepareMedia` step with continue-without rule (D1); done-card note | M | - | - | - |
| 2 | **Client: remove every gate and warning from Create**, Create closes on accept onto a job card (phases of section 3, reusing `PendingVideo`/Making card); no polling of prepare | - | M | M | S |
| 3 | Durable job record + background upload: photos to cache files, device clips and raw files through the existing foreground service / background `URLSession`; `files-complete`; offline queue | M (phases, deadline sweeper, refund) | L | L | M (web cannot upload in the background: "keep this tab open until your files are sent"; library-only videos are fully fire-and-forget) |
| 4 | Push: Firebase project (owner input), token route, sender, three templates, dedupe, permission moment after first Create, notification tap opens the card | L | M | M | S (web push is a later option) |
| 5 | Async questions: pre-flight state machine, `NEEDS_ANSWER`, answers body, reminder, default at 24 h; card + sheet reuse | M | S | S | S |
| 6 | Analytics and QA hooks (below) | S | S | S | S |

**Minimal first slice = WP1 + WP2 (library videos only):** attach, type, Create; the job card shows "Getting your videos ready"; no gate, no polling, a clip that fails is skipped and noted; existing local notifier reports ready/failed; device photos still send in the app as today (the screen closes at once because the send moves to the app-level pending job, `AppViewModel.submit`, not the screen). This removes exactly what the owner complained about, needs no push project and no new upload machinery. WP3 then makes uploads durable; WP4 adds real push; WP5 questions.

## 9. Analytics and QA hooks

Events (counts only, no content): `create_accepted{files,library_videos,offline}`, `job_phase{phase,ms}`, `upload_progress/resumed/failed{kind,tries}`, `prepare_skipped{reason}`, `question_asked/answered/defaulted`, `push_sent/opened{kind}`, `permission{asked,granted}`, `edit_and_send_again`.
Deterministic QA (no model): fake-clock tests for the poll rule and the 24 h default; launcher tests with unprepared library entries and the cap code; `PrepareMedia` with recorded `from_library` fixtures; state-machine tests for phases and refunds once; client tests for kill/resume with a stub uploader. One real run after WP1: one video with 2 library videos (expected cost about USD 0.10 to 0.20 on QA, within the USD 1.00 cap, written in the brief before running).

## 10. First slice built (WP0 + WP1 + WP2, 29 Nov 2026, branch `fire-forget-build`)

Spend USD 0.00 (no live model, speech or render call; local tests with stand-ins only).

**Server (WP1, no new resource).** A request that says `prepare_after_create: true` (body field; the new apps send it whenever they send a My media video) is ACCEPTED with a library video that is not prepared yet: the launcher stores
`prepare_media: [{id, start, sound}]` in the workflow input and the video record (so "Try again" prepares again, for free: the cut is cached), counts those videos as clips for the plan's limit and the 6-clip backstop, takes the credits as always and
sets `prepare_phase: "preparing"` on the record. The generate workflow (`engine_v2.py`) gains states only: `V2NeedsPrepare?` -> `V2PrepareStart` -> `V2PrepareCheck` -> `V2PrepareDone?` -> (`V2PrepareWait` 10 s -> `V2PrepareCheck`)* -> `V2Plan`.
The steps are served by the launcher function itself (`lambdas/prepare_media.py`, dispatched on `prepare_media_step`; the state machine imports the function BY NAME, so there is no circular reference and no new function, role or log group; the main stack
gains one environment variable pair and one `lambda:InvokeFunction` statement for the analysis function, the media library's precedent). `PrepareStart` runs the SAME function the video-upload API ran at attach time (`common/vidup_prepare.py`,
shared with `vidup_api.from_library`), `PrepareCheck` polls the clip records, waits at most `WAIT_SECONDS` (300; QA prepares in 14-31 s), then brings the clips into the video's own assets with the launcher's own `bring_video_clips` and returns the whole
state with `video_assets` as the plan step always read it. A resumed execution (`resume: true`) starts after the plan and never prepares again.
*Old apps*: no field, no change: a library video not prepared is still `409 video_preparing / video_not_prepared`. *A server without the steps* (`PREPARE_MEDIA_STEP` unset, v1 engine, video upload off) ignores the field and answers 409 as before; capabilities say
`video_upload.prepare_after_create: true|false`. A request whose library videos are all ready at accept is brought at accept exactly as before.
*Decision D1 (not yet answered by the owner): built as the default behind ONE constant, `prepare_media.SKIP_UNPREPARED_CLIPS = True`.* A clip that cannot be prepared (library video deleted `gone`, refused or unreadable `unusable`, daily clips or the day's budget or the plan `limit`,
no answer in time `slow`, switch off `unavailable`; a safety verdict is never named) is left out; the video is made with the rest and the record carries `skipped_media: [{id, reason}]`. `GET /videos` and `GET /videos/{id}` return `phase: "preparing"` while
the library videos are being made ready (before any plan exists) and `skipped_media` on the finished item. Only when nothing at all is left to make a video from does the step fail (`NothingUsable`), MarkFailed refunds exactly as for any failure. Setting the
constant to `False` makes any skipped clip fail the video and refund it.
**WP0.** `too_many_video_clips`: the 6-clip backstop answers 400 `{code: "too_many_video_clips", message: <the old text, so released apps still match it>, user_message: <plain sentence in the person's language>, max: 6}` from both places (a `video_assets` list over the cap,
and library + Create clips merged, now also counting videos still to prepare). The phone-clip poll (`ClipController`, `ClipController` on iOS) judges its give-up AFTER a status call and never produces `Stalled` from the clock alone; `Stalled` (five
consecutive failed status calls, or still undecided after a call past 5 minutes) is informational and never gates Create. The My media videos have no poll at all.
**Clients (WP2, Android and iOS).** No gate, no "Preparing" ring, no amber card, no "Your videos are being prepared" line. Create is enabled as soon as there is a prompt. Tapping Create sends `{id, start, sound}` plus `prepare_after_create`; the app (`AppViewModel.submitStart`,
Android; `AppModel.submit` already) sends from its own scope, so leaving the Create screen or the app does not cancel the send. Create stays on "Starting your video" only while the answer is quick (8 s with no photos, 0.9 s while photos still go up) so a refusal of the
check or the plan is still read there with the draft intact; otherwise it closes onto the Videos card: "Sending your files, n of m" (the phone's photos), then the server's own card "Getting your videos ready", then "Working on it". A refusal that comes after Create let go ends on the card in
plain words, with "Edit and send again" when the same request would fail the same way (`too_many_video_clips`, a validation text) and "Try again" for a lost connection. A finished video made without a clip says one line: "Made without 1 clip that could not be used" (card and detail; English and Spanish).
**What still happens if the OS kills the app (WP3, not built).** The phone's photos and clips taken in Create are in memory or in the app's cache: if the process is killed before they are up, the card stays as "Sending your files" until the app is opened again and the request is lost (as today). Clips taken in
Create (not library videos) are uploaded while the draft is open and still hold Create until they are ready (WP3 makes them durable). Library videos never wait on the phone.
**Web.** Not changed (a web draft with library videos still prepares at attach time and sends ready cuts; the server accepts that too).
**Tests.** `backend/tests/test_prepare_after_create.py` (16: accept without 409 for the new field and with it for old apps, the steps with the real clip preparation code and ffmpeg on tiny files, skip reasons, nothing usable, D1 constant, cost counted once on a retried step, plan/cap counting, capabilities, card fields),
`backend/tests/test_prepare_media_cdk.py` (5: the EngineV2 construct synthesized alone: same resource count and types with and without the steps, the state machine's states, the invoke right by name; the whole main stack cannot be synthesized on a Mac without `aws_s3vectors`, so its wiring is checked in source),
Android `LibraryClipsTest`, `AppViewModelTest` (background send survives the screen, plain refusals, replay), `VideoClipTest` (sleeping phone, Stalled never gates), iOS `LibraryClipsTests`.

## 11. WP3 built: the durable Create queue (R205, 29 Nov 2026, branch `durable-upload`)

Spend USD 0.00 (no live model, speech or render call). Trigger: the owner's Android Create with many photos ended on a red "Didn't finish: Network problem" card (spotty 5G); the server had no record of it, so it failed on the phone while the photos went up or the create call was sent, and "Try again" restarted from zero.

**What a person sees** (English / Spanish, plain sentences; the card is the existing Making card or the existing failure card, so it looks like the server's):

| State | Card | When |
|---|---|---|
| Waiting to send / Esperando para enviar | calm card (no shimmer), Remove | saved on the phone, first try not started or between planned tries after a server hiccup |
| Sending your files, 3 of 12 / Enviando tus archivos, 3 de 12 | Making card with the share of files up | photos going up |
| Paused: no connection... / En pausa: sin conexion... | calm card, Remove | no connection (also while a background transfer waits for one); goes on by itself |
| Couldn't send after 5 tries / No se pudo enviar tras 5 intentos | existing failure card: Try again, Remove | only a server that keeps failing; the request and photos stay saved |
| Edit and send again | existing failure card | the server refused the request itself (safety check, plan, clip count) |

A lost connection is NEVER a failure: the wait grows 15 s, 30 s, 1, 2, 5, 10, 20 min, then 30 min for as long as it takes (no limit, the card says paused). Only non-network failures (server hiccups, a refused photo link) count tries; five of them end in "Couldn't send". Try again resets the wait and the tries and CONTINUES: files that already have a server id are not sent again, the same request id is used, the words and chosen media are untouched.

**How it survives.** Tapping Create saves the whole request on the phone before anything is sent (words, options, My media choices with their 5 seconds and sound, the intake answers, clip and dictation ids, the photos as files in the app's private folder, one JSON file per request written atomically). A pure runner (`CreateQueueRunner`, the same logic and tests on Android Kotlin `core/CreateQueue.kt` and iOS Swift `CreateQueue.swift`) does, per request and one run at a time: upload each file that has no server id (3 at a time; each success is saved at once), then `POST generate` with the request id (one same-key replay for a lost answer), then delete the photo files. Every step is saved, so a kill, a reboot or a lost connection only means "continue from the last saved step".
* **Android**: WorkManager (`CreateQueueWorker`), one unique work per request, network required, its own backoff above (initial delay), a safety-net try 20 s after Create, an expedited hand-off when the app leaves the screen (foreground service type data sync, declared for WorkManager's service), the app itself also runs the queue while open and at once when a connection is back (`ConnectivityManager` callback). Survives app kill and reboot (WorkManager's own database plus the saved requests).
* **iOS**: photos travel through a URLSession with a BACKGROUND configuration (`com.videomk.app.createupload`, uploads from files, `waitsForConnectivity`; the slot id of each photo is saved beside it, so a photo that went up while the app was gone is never sent twice); the app resumes the queue when it opens, when iOS wakes it for finished transfers, when a connection returns (`NWPathMonitor`), and on a background refresh (`BGAppRefreshTask com.videomk.app.createqueue`, added to the Info.plist). Going to the background asks for extra running time to finish an in-flight create call.
* A request belongs to the account that made it (token `sub`): another account never sees or sends it; a signed-out phone keeps it for the next sign-in of that account. Account deletion wipes the folder.

**Create is idempotent** (checked, one small backend change). `sf_launcher` derives the video id from `uuid5(user, client_request_id)`, a replay returns 202 without billing, a racing double start refunds the second charge: nothing to add for money. Added: a replay of a FIRST video now answers `first_video: true` again (the phone that lost the first answer still gets the reveal and the second-video chip). Tests: `backend/tests/test_create_replay.py` (4).

**Notifications.** Firebase is not built. A local notification (only when the app is not on screen and the person allowed notifications) says "Your video request was sent" or "Your video couldn't be sent" when a background send ended; a pause is never announced. Permission is still asked only by the existing "Tell me when it's ready" switch.

**Tests.** Android `CreateQueueTest` (26) and `CreateQueueViewModelTest` (6) plus the updated `AppViewModelTest`; iOS `CreateQueueTests` (25): persist and reload, backoff table, pause never fails, resume file by file, idempotent create (same id on every ask, after a restart too), offline then online, app killed, two askers at once, other account, signed-out, five tries then Try again, notifications, removal.

**Not verified on a device**: WorkManager running while the app is killed and after a reboot (Doze), the iOS relaunch for finished background transfers and the background refresh (iOS decides when), the foreground notification of an expedited work on Android 14, and the real S3 behaviour of a background upload that waits for connectivity.

