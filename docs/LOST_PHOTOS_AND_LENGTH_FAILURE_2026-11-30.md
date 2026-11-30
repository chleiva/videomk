# Lost photos and a too-long script (R255, 30 Nov 2026)

Two failures on the owner's own account on QA, the morning of 30 Nov, with the family photos from Switzerland.

## What the owner saw

1. "Not allowed: None of your photos could be used (photo not found). Try different photos." on a 5-minute video made from 84 My media photos and 3 library videos.
2. "Didn't finish" on a 1-minute 9:16 video made from the same 84 photos.

## Failure 1: the photos were deleted under the video (root cause)

The launcher copied each chosen library photo to `uploads/<user>/<photo id>.jpg`. That key is the same for EVERY video of that person that uses the same photo. The engine's Plan step reads each upload,
writes its own clean copy next to the video and deletes the upload. The 5-minute video waited minutes in the new understand phase; a second video made 70 s later from the same 84 photos ran its Plan step first
and deleted the shared copies; when the first video's Plan step came, `photos: 84 uploaded, 0 usable` in 622 ms, and "no usable photo" is a REJECTION ("Not allowed"). Before R251's understand phase the window was
seconds, so it almost never happened. It could also hit two videos made close together, a retry, a resume, and phone uploads whose ids the app sends twice.

### Fix (mechanism chosen)

Every video copies its photos to an id of its own: `photo_ids.video_media_id(video_id, source_id)` = first 16 hex of sha256("video_id:source_id"). Deterministic, so a retry of the same video derives the
same ids with nothing stored. `sf_launcher.bring_photos` (replaces `bring_library_photos`) does it for library photos AND phone uploads, after the duplicate-request claim:

* library photo: copied from the library to the video's own key; its capture time and place name come along under the new id;
* phone upload: copied from `uploads/<user>/<id>.jpg` to the video's own key; the shared original is deleted once the workflow has started (`drop_originals`), so it lives no longer than before. A Create that fails
  earlier (credits, price change) leaves the originals for the person's next tap. A second Create with the same phone ids after that gets the existing clean 400 "one of your photos didn't finish uploading".
* the video's request and the workflow input carry the new ids; `library_media` (the library ids) stays in the stored request, which is how a retry finds the library photo again.
* all under `uploads/<user>/`: the 2-day lifecycle rule and account deletion (`uploads/<user>/`) already cover them. A Create that fails after the copies (credits, price change) leaves the copies for at most 2 days.
* `video_retry.restore_media` maps each video id back to its library id (same derivation, plus the old rule for videos made before this change) and re-copies from the library under the video's own id.
* CDK: the launcher role may now `s3:DeleteObject` on `uploads/*` (main stack).

Resume of a failed Plan step, replan and "Try again" read the video's own ids; nothing else can touch them. The follow-up video (R196) carries no photos (a first video has none).

### If every photo is still gone (a fault of ours)

The Plan step no longer REJECTS it. When every photo is skipped as `photo not found` it raises `PhotosLost`: the video FAILS (status `FAILED`, `failure_code: PhotosLost`), is refunded, and is resumable with
"Try again", which puts the photos back from the library or the kept copies. Text (en and es, `fail.photos_lost`): "We lost your photos on our side while making this video. This is our fault, not yours..." plus
"You were not charged" when true. Photos that are unreadable or flagged still reject as before ("Try different photos") because that IS about the photos.

**Which field tells the app**: `status` is `FAILED` (not `REJECTED`) with `retry_kind: "try_again"`, `can_retry: true` and a `user_message`. Android's "Not allowed" label is driven by `status == REJECTED`;
a REJECTED video keeps `retry_kind: "none"`. The client needs no change to show the right words: show `user_message`.

## Failure 2: "the narration totals 150 words for about 90 asked" (root cause)

A photo story of 17 moments: many short beats (about 9 words each), total 150 words against 90. The length check adds a hard problem with no beat number when the total is over 1.6 times the target; the repair
loop only runs while some beat is named; no single beat was long (the per-beat check names beats over 1.25 times the average), so ZERO repair rounds ran and the stage raised `V3Failure`. No automatic retry existed.

The budget is right, not too small: 1 minute, 17 moments: 60 s - 2.5 s (opening and ending) - 17 x 0.95 s (lead-in and tail of each spoken beat) = 41 s of speech x 2.4 words/s x 0.94 = 90 words. R246 and R251 did
not shrink it; 17 moments in a minute is 3.5 s each, and 6 words (the minimum of a narrated beat) would already be 102 words.

### Fix

* `length_problems` (engine/v3/stages.py): when the total is over by far and no beat stands out, EVERY narrated beat except the protected opening and closing lines is named, each with its words times target/total
  (not below 6). This uses the existing repair message and patch schema.
* After the rounds, an over-length total between 1.6x and 2.0x the target is not fatal: `shed_narration` cuts it by code (trailing sentences of multi-sentence beats, never mid-sentence, never the first or last
  line, a beat keeps 6 words; then spread-out photo moments become silent holds of 3 s, within the silence rules: at most a third of the beats, never two in a row, so none is dropped with its photo),
  logs `V3_LENGTH_SHED`, and the stage goes on. With the real numbers (150 words for 90, 17 moments): 105 words and an estimated 67 s for 60 asked remain (5 holds), `fit_script` reports it fits (the timeline
  tightens the pauses), the first and last lines are intact, every photo keeps its place. A little over is carried rather than the video lost. Beyond 2.0x the writer ignored the length: the stage still fails, resumable.
  Under-length is unchanged.
* One automatic fresh attempt (`plan_handler`): a planner stage that ends in `V3Failure` is asked again once (the checkpoint forgets the failed stage's answers, so it is a real new call; earlier stages are read back
  free), `V3_AUTO_RETRY stage= reason=` is logged, `v3_auto_retry` is set on the video row, the first attempt's cost is recorded. At most once per video, no loop. Worst-case extra cost: one more stage attempt;
  this failure spent USD 0.039 on 4 calls in all, so a retry adds about USD 0.03 to 0.06 (a 3-minute video's s1 is larger).
* "Continue from where it stopped" on a plan-stage failure: it re-asks the failed stage as a new call (the checkpoint forgets the answers of the stage that failed), it does not replay the same answer.

## Tests

`backend/tests/test_r255_lost_photos_and_length.py` (and the updated library test): two videos from the same library photos in both plan orders, understand-delayed plus quick video, phone ids reused, double tap,
a Create that fails leaves the originals, retry and old-video restore, lifecycle and deletion prefixes, all-photos-missing is a resumable failure in en and es, the exact 150-for-90 case (repair round asked, shed by code,
protected lines kept), the single automatic retry, and the Spanish `transient_full` sentence (R253).
