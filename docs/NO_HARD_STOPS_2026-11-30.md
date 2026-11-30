# No hard stops (R257, 30 Nov 2026)

Owner, after his Wengen video failed twice and the app left him with a dead card: "Can you add me one retry more to my Wengen video? Instead of a hard stop we can add a retry by incremental backoff,
or at least let the user access the draft and resubmit." Later the same day: "it is duplicating stuff" (two videos from one tap of "Edit and send again"). BUILT, NOT DEPLOYED, NOT RELEASED.

What happened to the Wengen video: it failed in the Plan step (`V3Failure` s1, a too long script, fixed since by R255: `docs/LOST_PHOTOS_AND_LENGTH_FAILURE_2026-11-30.md`). "Continue from where it stopped" failed
the same way, and `common/failure_kinds.verdict` then said TERMINAL with `retry_kind: none` TWICE over (`same_error_after_resume`, because `failure_sig == resumed_from_sig`, and `repeated_failure`, because the
failure entry's `after` is 2 attempts). The card had no action at all: his 84 photos, words and options were unreachable (only Remove).

Principle: a failed video never leaves the person at a dead end. Three layers, in this order: (1) the server retries a temporary failure by itself, with a wait that grows; (2) when it cannot, the person is
offered "Continue" again after a cool-down; (3) when that is also used up, "Edit and send again" opens Create with the request as it was: words, options, My media photos and videos, clips.

## 1. The verdict (`backend/lambdas/common/failure_kinds.py`)

| Situation | `reason` | before (`retry_kind`) | after (`retry_kind`) | message |
|---|---|---|---|---|
| temporary code (timeout, throttling, 5xx, Lambda or Step Functions error), plan stored, resumes left | the code | continue | continue | `fail.continue` |
| the same, nothing to continue from | the code | try_again | try_again | `fail.try_again` |
| the same error again after a resume, less than 15 min after the failure | `same_error_after_resume` | none | **edit** (`continue_in_s` says when Continue is back) | `fail.repeated_edit` |
| the same error again after a resume, 15 min or more after the failure, resumes left | | none (for ever) | **continue** | `fail.continue` |
| repeated failure (a data or unknown code that failed twice: `V3Failure`, `ValueError`, ...) | `repeated_failure` | none | **edit**; after the cool-down, continue while the plan or checkpoint is stored and resumes are left | `fail.repeated_edit` |
| resumes used up | `resumes_exhausted` | none | **edit** | `fail.tried_enough_edit` |
| retries ("Try again") used up | `retry_limit` | none | **edit** | `fail.tried_enough_edit` |
| the hard cost cap | `CostHardCapExceeded` | none | **edit** (the owner's sentence is kept, one sentence is added) | `fail.cost_hard_edit` |
| refused first video, unusable media, the long-video codes | the code | edit | edit | unchanged |
| a presentation video whose deck was used | `deck_used` | edit | edit | unchanged |
| CANCELLED, tries left | `cancelled` | try_again | try_again | none |
| CANCELLED, tries used up | `cancelled` | none | **edit** | none |
| REJECTED (a safety decision) | `rejected` | none | none (Android and iOS already offer Edit client-side) | `retry.rejected` |
| a row with neither a stored request nor a prompt | | none | none (nothing can be re-sent) | the old words |
| a long-video job (`lv`) failing by repetition | | none | none (the person sends a new job from their library) | the old words |

"edit" always has `can_retry: false` and `resumable: false`, so an app that only knows `can_retry` and `resumable` behaves as before (no worse). The sentences (en + es) say what is true: "This one keeps stopping
at the same step, and that is on our side. You can open it in Create and send it again: your words, photos and videos are still here." plus "You were not charged." only when the failed attempt was refunded.

Cool-down: `RESUME_COOLDOWN_S` (default 900). MarkFailed writes `failed_at` (epoch seconds); a row without it uses `resumed_at`, and a row with neither is NOT cooled down (it behaves as before). A deployed
fix between two attempts can therefore help: after 15 minutes the same failure may be continued again, up to `MAX_VIDEO_RESUMES` (3), then "edit". The 409 of a refused resume carries `continue_in_s`.

## 2. Automatic recovery with incremental backoff

Before (R199 recovery, `engine/handlers/recover_handler.py`): a failure of Beats, Timeline, Render or Finalize went to `Recover`, which counted `auto_recoveries` (at most 2), refused the same error twice, and
re-entered the tail IMMEDIATELY. A failure of the Plan step went straight to MarkFailed.

After:

* Wait states, no new resource: `Recover` returns `wait_s`; a `Wait` (`seconds_path`) sits before `ReEnter`. Schedule `AUTO_RECOVERY_BACKOFF_S` = **30 s, 2 min, 8 min**, at most **3** automatic attempts per run
  (`MAX_AUTO_RECOVERIES`). A resume by the person starts the count again.
* "Temporary" is `failure_kinds.is_transient(code)`: a known `resume_ok` code that does not carry `after` (States.Timeout, TaskFailed, Runtime, Sandbox.Timedout, the Lambda.* family, ReadTimeout,
  ConnectTimeout, EndpointConnection, Throttling, TooManyRequests, ServiceUnavailable, InternalServer, ModelTimeout, ModelError, TTSError, WebSearchError, FetchError, TIMED_OUT, ABORTED, START_FAILED).
  A temporary failure may repeat the same signature: backoff exists for exactly that. Anything else that is not terminal (a data or permission error, an unknown code, out of memory, the finalize timeout)
  gets ONE automatic attempt after 30 s and never twice on the same signature. Terminal codes (the hard cost cap, a refused first video, unusable media, the long-video codes) get none.
* The Plan step is covered: a temporary Plan failure goes `FailedAtPlan` -> `PlanRecover` -> `PlanAgain?` -> `PlanBackoff` -> `PlanRePrep` -> the workflow's entry. `PlanRePrep` is a step served by the
  launcher (`video_retry.plan_retry_input`): it rebuilds the input from the stored request and gives the photos back (`restore_media`: the upload, the kept copy, the library, the cleaned copies), because the Plan
  step may have consumed the uploads before it failed. The planner's checkpoint reads back every answer already paid for, and the stage that failed is asked again. A non-temporary Plan failure (`V3Failure`
  already got R255's one fresh attempt inside the step) is not retried here: the person continues or edits. Present only where the launcher's steps exist (`videoUpload`, on on QA).
* Cost guard (`recover_handler.cost_guard`), checked before every automatic attempt: stop when the video crossed its R199 soft threshold (`cost_alert`, or `cost_hard_stop`) or when the automatic attempts already
  added `AUTO_RECOVERY_MAX_USD` (0.60) to `cost_usd + c_render` since the first recovery began (`recovery_base_usd`/`recovery_base_render`). The hard cap of R199 still applies inside every step, and its failure is
  terminal (no automatic attempt). Each attempt writes into the same row, so the R199 alarm sees it.
* Worst-case cost of the automatic part of one video: an attempt re-does only the step that failed (everything made is cached): a Plan stage about USD 0.03 to 0.06, a render chunk about 0.12, a finalize
  pass about 0.04. Three attempts are at most about USD 0.36 in the heaviest step, under the 0.60 guard; the guard refuses the NEXT attempt once 0.60 was added, so the bound is about USD 0.72 per video.
* While it waits or runs again the video stays "being made" (never FAILED and back): the row carries `auto_retry_at`; `get_video` and the list add `phase: "retrying"`, `phase_line` ("Taking a little longer. We are
  trying again." / "Está tardando un poco más. Lo estamos intentando de nuevo."), `retry_in_s` (seconds to the next attempt, 0 once it runs). An app that does not know the phase shows `phase_line` (Android: the
  unknown phase keeps its line).
* A manual Continue clears `auto_recoveries`, `auto_retry_at` and `failed_at`.
* The state machine timeout stays 60 minutes (three waits are 10.5 minutes). The EventBridge guard still marks a video that is "being made" when an execution ends without MarkFailed.

## 3. The draft of a request (`GET /users/{user_id}/videos/{video_id}/draft`)

Served by the launcher (`video_retry.draft_handler`), Cognito, read only (it keeps working while new videos are paused). For a FAILED, CANCELLED, REJECTED or COMPLETE video of the caller (a video being made: 409
`still_making`); another person's video is 404. Answer:

```
{video_id, status, prompt, options {target_minutes, aspect, platform, resolution, language, captions, max_images_per_minute, style, theme, presenter, look, cast, extras, own_media_only},
 library_items [the library's own item JSON: photos and videos, with thumbnails], library_picks {id: {start, sound}}, clips [ready clip ids],
 phone_photos n, gone n, total n, complete bool, deck_used?}
```

* Only the caller's own library items and clips are ever answered (`library.batch_get(user, ...)` and `vidup.get_record(user, ...)` are per user), so a request that names someone else's id yields `gone`, never that
  item. Nothing else of the stored request leaves the server (no region, no keys, no engine fields).
* Library videos, including a transient whole video still inside its 7 days, come back as `library_items` with their picks (Create stores `library_videos` since this change; for older videos the ids come from
  `prepare_media` / `understand_media`). A clip made from a My media video is not listed twice. Items that no longer exist (deleted, a transient video past its days, a clip that is not ready) are counted in `gone`.
* Phone photos: the server does not keep them for this, so it says how many there were (`phone_photos`). The app tells the person in one line ("2 photos from your phone were not kept. Add them again if you want
  them."). Their uploads are removed after the plan step by design (privacy) and the app's own copy lives in the draft journal only until the request is sent.
* The words are the person's own; for a media-only request (the default sentence "Tell the story of these photos and videos.") they are empty.
* CDK: one API resource (`draft`) and its GET method on the existing `videos/{video_id}` path, integrated with the existing launcher (no CORS preflight: native apps only; the invoke permission is shared): **2** CloudFormation resources (main stack 472 -> 474 with the default flags, 483 -> 485 with every flag; the limit is 500).

## 4. One Create per intent (the owner's "duplicating stuff")

Report (lead): after "Edit and send again" on the rejected 5-minute video the server received TWO Creates 26 s apart from the owner's phone with the same words and options: the first with NO media, the second
with everything (84 library photos, 13 clips, 3 long library videos). Both charged 15 credits. The apps did send a `client_request_id` (Android: the id of the saved request), but a different one for each Create,
so the server could not dedupe them, and the content differed, so the 120 s fingerprint did not either.

Root cause found in the Android code (the two mechanisms below are both real; the server logs cannot say which of the two orders happened, because neither the app version nor the sequence was logged):

1. "Edit and send again" put the words in the field at once and brought the attachments back in the BACKGROUND, asking the server about each of the 84 library photos one after another (about 25 s: the gap) and
   each clip, while Create stayed enabled for a words-only request (`canSend`, `status.sendReady` did not know about the restore). A tap in that window sent a request without media.
2. The background restore was not tied to the draft: when the words-only request was accepted, `clearAfterSend()` emptied the draft and the late answers then landed in the next, empty draft, so a second
   request with everything was one tap away, with the same words (the draft keeps its words for the next visit).

Fix (Android, JVM-tested):

* `ComposerViewModel.restoring` / `RestoreGate`: while the request is being brought back, Create does not send (`create()` returns, `canSend` is false, the status line says "Bringing back your photos and videos..."
  / "Recuperando tus fotos y videos..."), and an answer that comes after the draft was sent or emptied (`clearAfterSend` -> `RestoreGate.reset`) lands nowhere.
* The restore takes ONE call to the new draft route (words, options, items with thumbnails, clips, gone) instead of 84 lookups; where the server has no draft the old lookups run, now 8 at a time.
* `CreateIntent`: a send that ended without the server taking it (lost connection, a 409 `price_changed`) keeps its request id for the SAME request, so tapping again can never make a second video; another request
  (other words, options or attachments, e.g. the words with its photos) gets its own id, and an accepted request ends the intent.
* Server: the launcher writes the app that made a request on the video row (`client`: "android 479408", from `X-Platform` and `X-App-Version`, plain short tokens only) and logs `CREATE_CLIENT`; the same
  `client_request_id` was and is ONE video (`video_id_for`, uuid5 of user and id), and the same words and options within 120 s are one video (`usage.claim_recent`).

## 5. What each client shows

| Client | Failed card, `retry_kind` edit / none | Quiet retry |
|---|---|---|
| Android (this change) | always a way forward: Continue / Try again as the server says, otherwise "Edit and send again" (also for `none`, a refused retry, an unknown kind, an older server that says only `can_retry: false`) and Remove; Create opens with the server's draft | `phase: retrying` is one quiet line under the status of a card that is still being made |
| iOS (to do) | already maps `edit` to "Edit and send again" (`Recovery.swift`, `VideoCards.swift`) but only offers it with a `user_message`, and `none` leaves only Remove; needs the same fallback, the draft call and the restore gate | show `phase_line` |
| web (to do) | does not read `retry_kind` at all: with `edit` the card has no button (as before). Needs `retry_kind`, a button that opens Create with the draft | show `phase_line` |

## 6. Deploy

Backend (main stack, QA with `videoRecovery=1` and `videoUpload=1`): the new state machine definition (Backoff and Plan recovery states, no new Lambda), the draft route (2 resources, the main stack goes 472 -> 474),
the launcher code. Env: nothing required (defaults: `AUTO_RECOVERY_BACKOFF_S=30,120,480`, `MAX_AUTO_RECOVERIES=3`, `AUTO_RECOVERY_MAX_USD=0.60`, `RESUME_COOLDOWN_S=900`). In-flight executions keep their old
definition. Android: build and release after the lead's check. Spend of this work: USD 0.00 (no model, no render, no network).
