# One timeline for the person's photos and videos, and no picture twice (R296, 30 Nov 2026)

**Status: BUILT, NOT DEPLOYED** (branch `r296-timeline`, from `a8aa5492`). Backend only, no app code, no new AWS resource (the main stack stays at 484 of 500). The lead merges and deploys.
Switch: plans knob `timeline_order_on` (default **on**, set it to false to go back to the old order and no repairs; no deploy). Spend: **USD 0.0824** in all (one planner run on QA's models, see section 9).
Labels: **T** proved by a test here, **R** read in code, **M** measured on the owner's real videos (ids and counts only), **U** not verified.

The owner (30 Nov): "When you upload 100 photos it's very important to be very precise about the chronology... This has to be deterministic. It doesn't need the agent to think about it... If there are 20 photos that happened on a particular date, you have the date for the group of photos, not per photo... We have to make the life of the agent easy."

Standing rules kept: no new rule or instruction in any prompt (the planner gets different DATA in the layout it already had; the rules are code); sorting, grouping and repeats are code and tested without a model; one Create flow, no question or warning to the person; no private content in this repo (ids, counts and times only, invented fixtures).

## 1. What was wrong on the real video, in numbers (M)

Two videos of the owner's account between 20:50Z and 21:45Z on QA, both Spanish, both 303 s. The one the owner called "about 5 minutes" is **A** (310 items).

| | A (`253d7587`, 21:06Z) | B (`1180ae74`, 21:16Z) |
|---|---|---|
| Items attached | 269 photos (131 from the phone, 138 from My media) and 41 video sources (33 clips, 8 long videos with 19 moments) = 52 video items | 48 phone photos and 22 phone clips |
| Used in the plan | 108 photos, 18 video items, 57 scenes | 38 photos, 22 clips, 43 scenes |
| Photos with a capture time | 269 of 269 (naive local clock, no zone, no source kept) | 48 of 48 |
| Photos with a place | 0 | 0 |
| Video items with a time | 33 of 52: **12 are the day and minute the phone cut or sent the clip (30 Nov 20:20 to 20:24), not the filming**; 19 are the moments of the long videos (from the library) and 2 are right | **0 of 22** |
| Video items with no time | 19 (the short videos of My media: the library knew their time, the clip carried none) | 22 |
| Order the items were given | photos P1..P269 in capture-time order (the one place that was right); videos V1..V52 in the order the ids were attached (phone clips, then My media clips, then the moments of the long videos): decided by attach order, not by time | photos in time order, clips in attach order |
| Scenes that show a picture an earlier scene showed | 7 of 57: all 7 the same clip in the NEXT scene (a still of its first frame while the narrator speaks, then the clip with its own sound: by design); **0 photos shown twice** | 0 |
| Near-identical photo pairs (64-bit difference hash, same picture or a burst) | 13 pairs = 8 clusters (19 photos, 11 extra copies); 0 pairs of the same picture across the two roads (phone vs My media); 0 clusters shown in two scenes | 1 cluster (2 photos) |
| Scenes that told an event twice (narration word overlap) | 0 of 57 | 0 |
| Pairs of used photos taken within 60 s of each other but shown in DIFFERENT scenes | **22** (6 within 10 s), 1 to 54 scenes apart | 0 |
| Scenes whose pictures come from more than one day | **6** (one opening scene shows photos of four different days) | 0 |
| Scenes earlier than the scene before them (by photo time) | **6** of 47 scenes with a known time; longest run in order 37 of 47; by moment 10; the video ends with four scenes of 4 May after 16 May | 0 of 15 |

What happened, in plain words (the owner's "something happened again the next after"): the planner was free to put any photo in any scene. It mixed days inside a scene, it shows the shots of one minute in scenes far apart, and the clips whose time was missing or false were placed wherever the writer liked. Nothing in code kept the order.

### The road each time takes, and where it is lost (R)

| Road | What is sent | Where it is lost or wrong |
|---|---|---|
| Android photo from the phone (Create) | EXIF DateTimeOriginal else DateTime, local clock, in `media_meta`, for every uploaded photo (131 of 131 in A) | no zone (OffsetTimeOriginal is not read); no gallery date and no file-name date for photos without EXIF (messaging apps strip it); the system photo picker (`PickMultipleVisualMedia`) keeps the date but removes the place unless the app asks for the original (it does not: 0 of 269 photos had a place) |
| Android My media photo | the same read, in the upload slot, kept on the library row (138 of 138 in A) | same as above |
| Android video added to My media ("whole video") | **nothing**: `RawItem` has no `taken` | the server falls back to the container's creation time, which is UTC, and kept it as if it were the local clock a photo has |
| Android clip cut in Create | nothing; the app cuts with MediaMuxer, which writes the moment of the cut as the creation time | 12 of 14 phone clips in A got a time of 30 Nov 20:2x |
| A short video of My media used as a clip | (library row has the time) | the clip record made for it has no time: **19 of 27 library videos reached the planner with none** |
| A long video of My media | library time, plus where the moment starts | kept, 19 of 19 moments; but a container time is UTC |
| iPhone | photo EXIF, video `creationDate` (wall clock as written) | the offset in the string is cut off; no gallery or file-name fallback |
| Web | photo EXIF | videos send nothing: container UTC |
| Server (`usermedia.normalize`) | EXIF date | kept the DATE only (the time of day was dropped) and the order ignored what the files held |

## 2. The capture-time rule (T) — `common/timeline.py`, one pure function for every item

`stamp(facts)` takes what an item has and returns `{at, src, conf, prec, tz, utc}`. Local wall clock `YYYY-MM-DDTHH:MM:SS`, the form the apps and the library always used.

| Order of trust | Source | conf | Notes |
|---|---|---|---|
| 1 | EXIF DateTimeOriginal (else DateTime), with OffsetTimeOriginal when present | high | read on the phone, or on the server from the first 256 KB of an upload that came with no time |
| 2 | the phone gallery's date taken | medium | local |
| 3 | a time already settled upstream (`taken`, with `src` when the app says which) | medium | |
| 4 | the video container's creation time | medium (zone known) / low | **UTC**: moved to local time with the item's zone; with none, with the one zone every item that knows its zone shares (`common_tz`, never guessed when two zones are in play); else kept as UTC and flagged `utc` |
| 5 | a date in the file name (IMG_20261130_143000, PXL_...123, 2026-11-30 14.30.00, Screenshot_..., IMG-20261130-WA0004) | low | only the date is read (a name with no clock gives the DAY, `prec: day`, placed at noon); the name is never stored |
| 6 | nothing | none | the item keeps its attach order |

Never used: the file's modified time and the upload time. Skipped: a time before 2000 (an unset clock, 1904, 1970) or more than two days ahead; a container time within an hour of the moment the clip was sent (that is the cut or the send, not the filming: **12 of 14 phone clips in A**).

## 3. The order (T)

`order(items)` is total and stable: dated items by time (ties: attach order, then id); an item with no time sits right after the dated item of ITS OWN KIND attached before it (photos are attached in one list, videos in another: a video has no neighbour among the photos); before the first dated one of its kind when it was attached before all of them. An item of a kind that has no dated item at all is an orphan: last, in attach order, in a moment of its own with "no capture time". Same input, same output on every run (a shuffled copy of the list gives the same order, tested on 120 items); 500 items take well under a second (tested: 450 photos and 50 videos).
The attach order the server knows is: phone photos first, then My media photos, videos in the order of their ids (the apps do not send the order the person picked them in: **U**).

Two cameras with different clocks: we do **not** guess a correction. Each camera keeps its own order exactly, the merge is by the clocks as written, and the interleaving between the two is as wrong as the clocks are (test: two cameras an hour apart, each device's order intact, no stamp shifted).

## 4. The moments (T)

`groups()` cuts the ordered items into moments: a new one starts at another day or part of day (morning 05-12, afternoon 12-18, evening 18-22, night 22-05, the item's local clock; the small hours belong to the evening before, so a party past midnight is ONE moment on ONE date), after a gap of 3 hours or more, and where the place changes (both known, at least 15 minutes apart: walking past two towns is one moment). Items with no time stay in the moment of the item before them. Each moment has ONE header: date, part of day, place, counts.

The catalogue the story writer gets keeps the layout it had (a header, then lines); the data changes. Invented example, 6 photos and 1 clip, P2 is a second shot of P1's moment:

```
BEFORE (the story call)                                                      AFTER
Groups by day and session (from the photos' own dates):                       Photos and videos by moment, in time order (dates from their own data):
G1: Fri 05 Jun, morning, Lakeside - P1-P2 (2 photos)                          G1: Fri 05 Jun 2026, morning, Lakeside (1 photo)
G2: Fri 05 Jun, afternoon, Old Harbour - P3 (1 photos)                          P1: a boat on the water | landscape | GPS place: Lakeside | the same moment as 1 more shot not listed
G3: Fri 05 Jun, night, Old Harbour - P4 (1 photos)                            G2: Fri 05 Jun 2026, afternoon, Old Harbour (1 photo, 1 video)
G4: Sat 06 Jun, night, Old Harbour - P5 (1 photos)                              P3: a market stall | city | GPS place: Old Harbour
G5: Sat 06 Jun, morning - P6 (1 photos)                                         V1: waves at the pier; 8 s clip
Photos:                                                                       G3: Fri 05 Jun 2026, night, Old Harbour (2 photos)
P1: a boat on the water | landscape | taken Fri 05 Jun 09:10 | GPS place: ...    P4: fireworks over the pier | event | GPS place: Old Harbour
P2: a boat on the water, closer | landscape | taken Fri 05 Jun 09:10 | ...       P5: the last fireworks | event | GPS place: Old Harbour
P3: a market stall | city | taken Fri 05 Jun 15:20 | ...                     G4: Sat 06 Jun 2026, morning (1 photo)
P4: fireworks over the pier | event | taken Fri 05 Jun 23:50 | ...              P6: a quiet breakfast | food
P5: the last fireworks | event | taken Sat 06 Jun 00:20 | ...
P6: a quiet breakfast | food | taken Sat 06 Jun 08:05
Videos:
Short clips:
  V1: waves at the pier; 8 s clip, taken Fri 05 Jun 15:40
```
Before: the date on every line, the fireworks cut in two moments on two dates, the video in a section of its own. After: photos and videos in one time order, one dated header per moment, the fireworks one moment, no date per item, the second shot of P1 not listed. The director's catalogue (the moments of the story) gets the same header once per moment and no `taken` per photo; when one scene crosses midnight both headers are written. The rules text of both prompts is **unchanged** (T: the director's rules block is byte-equal with and without moments). The story prompt's own "grouped by day and session" sentence is the one it already carried when most photos are dated.
Used only when most photos have a time (`DATED_SHARE`, 0.7: the rule that always decided whether the clock orders the story); the share counts the photos, and the videos when there are no photos, so undated videos never turn a dated trip into an undated one. Below it the catalogue is the old one.

## 5. Repeats (T)

| Kind | Rule | Why |
|---|---|---|
| exact | the same file hash; or two photos whose 64-bit difference hash differs in at most 2 bits, whenever they were taken | the same picture from two roads (phone copy and My media copy are different bytes after the clean-up, so the file hash cannot see it) |
| burst | at most 6 bits and at most 120 s apart | burst shots, the same pose twice |
| video | the same file hash; or the same capture time and the same length within 0.3 s | a video attached twice. The moments of ONE long video are never repeats of each other |

The hash is made from the 768 px thumbnail the prepare step already has: no extra read, no paid call. Library items already cannot hold the same file twice; this closes the same hole inside ONE request across the roads. The representative of a moment is the best quality the picture reading gave (good, ok, poor), then the earliest. The story writer sees ONE photo per moment, marked "the same moment as N more shots not listed"; the others are listed as unused with the reason `same moment` and kept in the plan's `story_ids.alternates` (ids only), so nothing reads as "it happened again". They stay in the director's photo list: the repair below may use them.
**U**: a photo and a video of the same moment are not matched (no picture hash of a video without reading it; the embedding lives behind a paid or remote read the plan step does not make).

## 6. The repairs in code (T) — `engine/timeline_plan.py`, after the writer, before the plan is checked

| Rule | Repair when broken | When no repair is safe |
|---|---|---|
| A picture once (a moment counts once: the shots of one cluster are one) | swap in the unused photo of the same moment closest in time (its representative, an alternate only when the representative cannot be shown); never another shot of a moment already shown | taken out of a gallery that has others; kept in a scene that has no other picture (`repeat_kept`), and a clip is never swapped for a photo (`repeat_kept`) |
| A scene from one moment or neighbouring moments | swap in an unused photo of the scene's own moment, else take the stranger out | kept (`span_kept`) when it is the scene's only picture |
| Scenes follow the moments in time order (when most photos are dated) | the scenes outside the longest run already in order move to their place; the narration travels with its scene; chapter titles stay at their places in the video | a scene whose narration leans on its place (`then`, `later`, `the next day`, `luego`, `al día siguiente`, `puis`, `dann`, `poi`, `depois`...) stays and the others are put in order around it (`reorder_kept_narration`) |

Not touched, ever: the opening and the closing scene, a scene the plan marks `callback` (a deliberate return: neither swapped nor moved), the same clip in two scenes in a row (the lead-in and the clip itself), the scenes without pictures, and a scene whose pictures have no time (it stays where the writer put it; a picture with no time counts only when the dated ones on both sides of it, of its own kind, are in the same moment). Order is by MOMENT: scenes of one moment keep the writer's order.
Why a repair and not a new model call: every one is a choice among data we already hold, costs nothing, and cannot make the narration say something new. Where a repair would break the narration (an empty scene, a "then" that points at what came before) we leave the scene as written and COUNT it: `plan["timeline_report"]` (counts only), the log line `TIMELINE_ENFORCE`, and one warning line.

| Case on saved plans (test) | swapped | dropped | kept | moved | kept for narration |
|---|---|---|---|---|---|
| true to time already | 0 | 0 | 0 | 0 | 0 |
| a second shot of a shown moment | 1 | 0 | 0 | 0 | 0 |
| the same photo twice, a burst mate exists | 1 | 0 | 0 | 0 | 0 |
| the same photo twice, nothing to swap in (gallery / single scene) | 0 | 1 | 1 | 0 | 0 |
| a scene two moments away (swap / drop) | 1 / 0 | 0 / 1 | 0 | 0 | 0 |
| one scene out of order | 0 | 0 | 0 | 1 | 0 |
| the same, with "The next day" in its narration | 0 | 0 | 0 | 0 | 1 |
| one saved plan with all three | 1 | 0 (span 1) | 0 | 1 | 0 |

**Replay without a model on the owner's saved plan A (numbers only):** the new timeline makes **23 moments** over 14 days (sizes 1 to 104, median 7), 310 items, **0 photos and 18 video items without a time** (after the cut-time guard and the library time: 13 of the 19 library videos matched by length in this replay), **6 clusters of repeats** (13 photos, 7 extra copies). The repair on the old plan would flag **18 of 57 scenes**: 5 scenes with pictures two or more moments away, 12 scenes moved, 1 left for its narration; 0 repeats (the clip pairs are exempt); scenes earlier than the one before them by moment: **10 before, 4 after** (the four are the opening and closing scenes, one narration-pinned scene and scenes of undated clips). Plan B: 2 moments (48 photos of one day, and the 22 undated clips as a last moment with no date), 1 cluster, **0 scenes flagged**.

## 7. The knob and the plumbing (R/T)

`plans.py` `timeline_order_on` (bool, default true). The launcher reads it and writes `options.timeline_off: true` only when it is off (never from the request body); the plan step passes it to the photo numbering, the story catalogue, the director's catalogue and the repairs. Off = exactly the old order and old catalogues, no alternates, no repairs.
The roads now keep where a time came from: photo and clip metadata accept `src`, `tz`, `gallery`, `name` (see section 8); library rows keep `tsrc` and `tz`; a raw video whose time came from the container is stamped `tsrc: container`; a clip cut from a My media video gets the library's time; the long videos' moments carry it; the capture time is kept with its second now; `video_retry` numbers restored photos by the same rule.

## 8. What the apps must send (the server is ready; no app was changed)

All optional, all checked, a wrong one is dropped (never a refusal). Same four fields on every road that carries a time:

| Field | Value | Where |
|---|---|---|
| `taken` | `YYYY-MM-DDTHH:MM:SS`, local wall clock of the best source the phone has (exists today) | `media_meta[id]` of Create, the My media photo slot, `POST /library/videos` body, the video clip slot |
| `src` | `exif`, `gallery`, `container` or `name`: where `taken` came from | same |
| `tz` | the UTC offset of `taken`, `+02:00` (EXIF OffsetTimeOriginal; else the phone's zone at that instant) | same |
| `gallery` | the gallery's date taken, local wall clock (a second source for a photo with no EXIF) | photos |
| `name` | the file name: only its date is read, the name is never stored | photos and videos |

| App | Change | Size |
|---|---|---|
| Android photos | read `TAG_OFFSET_TIME_ORIGINAL`, fall back to MediaStore `DATE_TAKEN` and the file name when EXIF is empty; send `src`, `tz` | small (`PhotoExif.kt`, `PhotoMeta.kt`) |
| Android whole videos (**the biggest gap**) | send `taken` (from `MediaMetadataRetriever.METADATA_KEY_DATE` or `DATE_TAKEN`, converted to the local clock), `src`, `tz` in the init body: today `RawItem` carries none, so every Android video time is UTC | small (`RawVideoController.kt:409`, `RawVideoQueue.kt`) |
| Android clips cut in Create | send the ORIGINAL's `taken` with the slot, before the cut rewrites it | small |
| iPhone | keep the offset in `creationDate` (`RawUploads.swift:436` cuts it off): send `tz`; `src` | small |
| Web | videos send nothing (container UTC): send `tz` from the browser only if a zone is wanted for them | optional |

Not done here because there is no compile check and other agents use the toolchains: the lead lists these for the app owners. Until Android sends `taken` and `tz` for videos, a container time stays UTC with no zone and (when the photos agree on one zone) is moved by that zone.

## 9. Tests and the real check

| Suite | Result |
|---|---|
| `tests/test_timeline_r296.py` (new) | 60 passed |
| planner, curate, catalogue, photos, story, clips, v3 prompts and director, treatment, one-flow, dup beats, cartoon media (`r296-planner-curate-catalogue`) | 916 passed, 2 failed (both in `test_v3_treatment.py`, both fail on origin/main too) |
| library, raw videos, launcher, prepare-after-create, plans, hardening (`r296-library-launcher`) | 280 passed, 4 failed (the four below, all on origin/main too) |
| the plan-only check on QA's models (`r296-plan-check-qa-models`, manual) | pass |

Six tests fail on origin/main before this work and still do (`test_plans.py` 2, `test_media_videos.py` 2, `test_v3_treatment.py` 2); none is touched by R296.

**The real check (plan only, see why).** The new code is not deployed, so a Create on QA would run the old code. The new planning code was run locally with QA's real models on invented media: 40 generated pictures over 3 days (30 with EXIF and its offset, 5 with a gallery date only, 5 with a date in the file name only), two burst series of 3, 6 generated clips (container time in UTC, one with none), scrambled attach order, 1 minute, look `real`. No speech, no render, no clip analysis, no AWS write, nothing to delete.

| Check | Result |
|---|---|
| numbering = true time order of the 40 photos, from three sources of time | yes (40 of 40) |
| clip times as the planner got them | 5 of 6 moved from UTC to local by the photos' zone; the sixth has none |
| moments | 6 (3 days: morning, afternoon, evening / morning, afternoon / morning); **0 of 45 items sit in a moment whose date or part of day differs from their true local time** |
| clusters | both bursts found; the writer saw one shot each, the other four are `same moment` alternates |
| no picture twice | 33 pictures shown in 11 scenes, 33 distinct, one per moment |
| scenes in moment order | yes for the 10 scenes whose pictures have a time; the 11th shows the clip with no time and stays where the writer put it |
| repairs | 0 needed: the plan arrived in order (the catalogue alone did it) |
| spend | story 0.0143, photos 0.0030, planner 0.0651 = **USD 0.0824** (c_render 0, c_stt 0, c_vidup 0); cap was 1.00; one generation, no retries |

## 10. Not verified

- Not deployed; the QA behaviour of the new code in the full pipeline (render, speech, edits) is **U**. A second look on QA after the lead deploys is the next step.
- The size of the clock skew in the owner's long videos: their times are container UTC (Android sent none) and the photos' are local; the zone was never sent. In Central Europe in May that is 2 hours. Rows in My media made before this change have no `tsrc`, so their stored time is read as local.
- A photo and a video of the same moment are not matched; only photos (hash) and videos (same file or same time and length).
- Inside one moment the scenes keep the writer's order; only the order of moments is enforced.
- The narration test is a short word list in seven languages: a scene that leans on its place without one of those words can still be moved.
- The attach order is a proxy (phone photos, then My media photos, videos by id).
- The replay's library-time restoration is an estimate by clip length.
- The plan now stores a 16-digit picture hash per photo (`ph`) and the counts `timeline_report`: no text, no content.

## 11. Files

New: `backend/lambdas/common/timeline.py`, `backend/lambdas/engine/timeline_plan.py`, `backend/tests/test_timeline_r296.py`. Changed: `engine/usermedia.py` (one order, EXIF time and zone, difference hash), `engine/curate.py` (the catalogue by moment, alternates), `engine/v3/prompts/snippets.py` and `assemble.py` (the director's catalogue), `engine/v3/stages.py` (`enforce_timeline`), `engine/handlers/plan_handler.py`, `engine/awsio.py`, `common/photo_ids.py`, `common/library.py`, `common/library_video_raw.py`, `common/vidup.py`, `common/understand.py`, `understand_media.py`, `sf_launcher.py`, `video_retry.py`, `common/plans.py`, and two existing tests whose numbering expectation changed (`test_photos.py`, `test_photo_meta.py`).

## 12. The live check on QA after the merge and deploy (R296 and R297 together, 30 Nov 2026, 22:41Z)

One real Create on QA (video `eb26177e`, main stack at the merge, knob `timeline_order_on` unset = on, no `timeline_off` in the request), throw-away user and generated media: the 40 pictures and 6 clips of section 9 in scrambled attach order. Photos uploaded as the app does (fresh JPEG with no metadata, `media_meta` with `taken`, `src`, `tz`; five with only a file name); clips added to My media as transient raw videos with no `taken` (as Android does) and used with `prepare_after_create`. Spanish, 1 minute, `look: real`, a request for a conversation between two friends about the three days, naming Notting Hill and Hyde Park.

| Check | Result |
|---|---|
| The knob | on (not in the SSM config, so the default; `timeline_off` absent from the workflow input) |
| Catalogue by moment | 6 moments, one dated header each (Sat 12 Sep morning / afternoon / evening, Sun 13 Sep morning / afternoon, Mon 14 Sep morning), no `taken` per photo (rebuilt from the stored plan with the deployed code: the story prompt itself is not logged); `STORY_JSON`: one shot per burst, `story_ids.alternates = {P2: [P3, P4], P31: [P30, P32]}` |
| Numbering = true time order | yes, 40 of 40 (from EXIF, gallery date and file name) |
| No picture twice | 33 pictures in 11 scenes, 33 distinct (28 photos, 5 clips), one per moment |
| Scenes in moment order | yes: moments 0,1,1,1,2,-,3,3,4,4,5 (the one scene shown as "-" is the undated clip V6, left where the writer put it) |
| `plan.timeline_report` | groups 6, clusters 2, every repair count 0 (the plan arrived in order), chronological true |
| Voices | 2 speakers, every one of 11 lines has a Spanish voice (marta Lucia 6, luis Sergio 5) |
| `plan.say` | `{"Hyde Park": "Jáid Park", "Notting Hill": "Nóting Jil"}` |
| Language identification of the 4 lines with an English name (Transcribe, es-ES, es-US, en-US, en-GB, 4 jobs, deleted) | Spanish on all 4: es-US 0.997, es-US 0.512, es-ES 0.718, es-US 0.554 (the two short lines of about 3 s score low, none is English) |
| Spend | cost_usd 0.1162 (it already contains c_vidup 0.0080) + c_render 0.0293 = **USD 0.1455**; asked formula cost_usd + c_render + c_vidup = 0.1535; identification: 4 clips of 2.6 to 4.4 s, under USD 0.01 (not in the row); cap 1.00 |
| Cleanup | video, library, uploads, account data deleted through the account deletion API and checked (no S3 object, no DynamoDB row left); the disabled Cognito user was then deleted by hand; the two Transcribe-job checks show none left |

**What failed.** One thing, and it is a deployment gap, not the code: the clips' times arrived as UTC read as local. The library rows of the 6 clips have `taken` (container, UTC) and **no `tsrc`**: the Lambda that writes it (`videomk-qa-vidup-analyse`, stack `videomk-qa-vidup`) was last updated at 20:24Z, before the merge; only the main stack (22:41Z) carries R296. So V1 to V5 are two hours early (V1 12:50 for a true 14:50), nothing converts them, and **V2 sits in the afternoon moment instead of the evening one** (true 19:50 local). The dates are right; 4 of 5 dated clips are in the right moment and the photos are 40 of 40. Deploying the `videomk-qa-vidup` stack closes it (rows made after that carry `tsrc: container` and are moved by the photos' zone). Nothing was patched live.

## 13. The apps now send the time (R296 follow-up, 30 Nov 2026, branch `r296-apps-capture-time`)

Labels as above: **T** a unit test, **E** measured on the Android emulator against QA (generated media with known times, a throwaway user, deleted afterwards), **R** read in code, **U** not verified.

### 13.1 What the server contract really is (found while reading `common/timeline.py`; two things in section 8 are not as written)

- **`src: container` means "`taken` is the container's UTC time"** (`stamp()` moves a stored `src: container` by `tz`; test line 517 of `test_timeline_r296.py`: `taken 07:00, tsrc container, tz +02:00` gives 09:00). Section 8 says `taken` is always the local wall clock; an app that converts to local time AND says `src: container` is shifted twice. So the apps send a time read from a container as the **local wall clock, the `tz` that was used, and no `src`** (the server reads it as the phone's own local time, medium trust, same as a container time with a known zone). `src` is only ever `exif`, `gallery` or `name`.
- **The clip slot (`POST video-uploads`, `vidup_api.py:140`) keeps `taken` only**: it ignores `src` and `tz` (E: the clip record holds `taken`, no `tsrc`, no `tz`). The apps send all three anyway; the clip's time is right (local wall clock), only its zone and source are not kept. Fix on the server when wanted: store `src` and `tz` in `put_record` next to `taken` (two lines, the planner already reads `tsrc` and `tz` of the record).
- `name` is read for photos (`valid_media_meta`) but **not for raw videos** (`library_video_raw` reads `taken`, `src`, `tz` only) and a date-only `taken` is refused (400) for a video. A video whose name has only the day (WhatsApp `VID-20261130-WA0001`) is therefore sent as noon of that day with `src: name`: the server cannot know it is a placeholder.

### 13.2 What Android sends now, per road

| Road | Before | Now | Proof |
|---|---|---|---|
| My media whole videos (`POST /library/items`, `RawInit`) | `taken` field existed in the code and was never filled: no time at all, the server used the container's UTC | `taken`, `tz`, `src`: gallery date taken (a MediaStore uri that says its modified time too), else the container's creation time moved to the local clock of the phone's zone AT THAT DATE, else a date in the file name, else nothing. Asked once per video, one at a time, right before its slot is asked for | **T** `CaptureTimeTest`, `RawVideosTest` (once, one at a time, failure is no time); **E** rows below |
| Create whole videos (over 20 s, transient) | same | same, and the container date the composer's probe already read is reused (no second read of the file) | **E** transient row: `taken 2026-07-16T08:15:00`, `tz +02:00` for a container time `06:15Z` |
| Clips cut in Create (first seconds, `POST video-uploads`) | no time sent: the server fell back to the cut's own creation time (the moment of the cut) | the ORIGINAL's `taken`, `src`, `tz`, read at the pick (the cut always starts at the original's first second, so no offset inside the video is needed). The kept copy ("Keep in my media") now carries it too (`POST /library/items {clip_id, taken}`) | **T** `VideoClipTest` (never the cut); **E** clip records |
| Create phone photos (`media_meta`) | `taken` (EXIF, no zone), `lat`, `lon` | plus `src: exif` and `tz` (EXIF `OffsetTimeOriginal`, else `OffsetTime`); with no EXIF date the gallery date as `gallery` (+`tz`) when the provider can be trusted, else the date in the file name as `name` (only the date part, e.g. `20261130_143000`, never the name) | **T**; **E** `media_meta {taken, src exif, tz +02:00}` logged from the real Create queue |
| My media photos (`POST /library/uploads`) | `taken`, `lat`, `lon` | the same facts | **T**; **E** rows below |
| "Choose many at once" (document picker), photos and videos | same as above | same facts; this is the one road where the real file name is available, so a date in the name is used | **E** rows below |

Only ONE of `taken` (EXIF) / `gallery` / `name` is sent for a photo (the server trusts them in the order EXIF, gallery, taken, container, name: a second one would only get in the way; with both `taken` and `gallery` the server would take the gallery date over the EXIF one). The Settings switch for photo dates switches all of them off together, and it covers videos too (a video is read for its time only when the switch is on; before this change videos sent no time, so there was nothing to switch). The saved journal and queue files only gain optional keys (`src`, `tz`, `gallery`, `name`; `tsrc`, `tz`, `tw` for a video): an older build reads them as before, and a file saved by an older build reads in the new one (**T**). Metadata is read off the main thread, one item at a time, no full-file read: the container date is the retriever's header read, the gallery date one cheap query.

### 13.3 What each Android road can read (E: emulator API 35, phone zone Europe/Madrid, files pushed with known times)

| Source | System photo picker (Create "From your phone", My media "Photos and videos") | "Choose many at once" (document picker) |
|---|---|---|
| uri | `content://media/picker/...` (authority `media`) | `content://com.android.providers.media.documents/...` |
| Photo EXIF date + offset (from the private copy) | yes | yes |
| Real file name | **no**: a number (`##########.jpg`) | yes |
| MediaStore `date_taken` | answered for EVERY item, but for a file with no real date it is the file's **modified time** (3 of 3 generated undated files came back as their push time). `date_modified` is not answered and the open file's own modified time reads "now", so a real date cannot be told from the fallback: **not used** | no column |
| Video container date (retriever) | yes (2 of 3; the third had none) | yes |

What MediaStore itself holds for the same files (`content query`, not reachable from the app through a picker): `date_taken` is the EXIF time with its offset (`09:30 +02:00` stored as `07:30Z`), the container's UTC instant for a video, and **NULL** when the file has no date (no fallback to the modified time). A direct MediaStore uri (`content://media/external/...`) says `date_taken` AND `date_modified`: there the date is used when the two differ. No system picker on this emulator gives such a uri, so **the `gallery` source is built and unit-tested but was not seen on a real road (U)**; the picker's own grid shows the file's modified time as "taken" for undated files, which is why it is never trusted.

The first build of this work trusted the picker's `date_taken`: three undated generated files were stored with their modified time as the capture time (`gallery`, 23:52:21 the evening they were pushed). That is the failure the brief warned about; the rule above came from that measurement and the read-back below is from the final build.

### 13.4 The read-back on QA (E, throwaway user, plan max, stored rows read from the tables; pick order scrambled on purpose in every run)

| File (generated, invented name) | What it holds | My media, system picker | My media, Choose many at once | Create |
|---|---|---|---|---|
| `harbor_walk.jpg` | EXIF 2026:07:15 09:30:00, OffsetTimeOriginal +02:00 | `taken 2026-07-15T09:30:00`, `tsrc exif`, `tz +02:00` | the same | `media_meta {taken 2026-07-15T09:30:00, src exif, tz +02:00}` |
| `IMG_20260320_184500.jpg` | no EXIF, a date in the name | none (the picker hides the name) | `taken 2026-03-20T18:45:00`, `tsrc name` | none |
| `market_stall.jpg` | nothing | none | none | none |
| `lake_walk.mp4` (3 s) | container 2026-07-15T07:30:00Z (summer) | `taken 2026-07-15T09:30:00`, `tz +02:00`, no `tsrc` | the same | clip: `taken 2026-07-15T09:30:00` (+ `tz`, `src` sent, not kept) |
| `quiet_street.mp4` (3 s) | container 2026-01-15T07:30:00Z (winter) | `taken 2026-01-15T08:30:00`, `tz +01:00` | the same | clip: `taken 2026-01-15T08:30:00` |
| `PXL_20260102_030405123.mp4` (3 s) | no container date, a date in the name | none | `taken 2026-01-02T03:04:05`, `tsrc name` | clip: none |
| `long_pier_walk.mp4` (22 s, goes up whole) | container 2026-07-16T06:15:00Z | | | transient row `taken 2026-07-16T08:15:00`, `tz +02:00` |

The summer file gets `+02:00` and the winter one `+01:00` on a phone whose clock was on winter time the day it was run: the zone is the one in force at the filming date. Nothing was generated (0 video rows for the user; Create was tapped with the network off, the saved request was removed and the app data cleared before the network came back). Spend: the library's own upload cost read from the rows, `c_up` 0.0006 a video, `c_vidup` 0.0013 a clip, photos 0: about **USD 0.02** in all (cap 0.20).

### 13.5 What the iPhone sends now, per road (T: `swift test` in VideoMKCore, 878 tests; the app target was compiled for the simulator; **U** no run on a simulator or phone)

| Road | Before | Now | Proof |
|---|---|---|---|
| Whole videos (`RawUploads.swift`, `RawProbe`) | the creation date string cut to its first 19 characters (**the offset was thrown away**); a text ending in `Z` (UTC, what a non-iPhone file or a bare container holds) went out as if it were local time; an instant with no text was formatted with the phone's zone as it is NOW | `taken` = the wall clock the phone wrote, `tz` = the offset written beside it (`+0200` becomes `+02:00`); a `Z` text or a bare instant is moved to the local clock of the phone's zone AT THAT DATE with that offset; no `src` (a container time, see 13.1); nothing when the date is unset (1904, 1970) or ahead | **T** `CaptureTimeVideoTests`, `CaptureTimeZoneTests` (summer and winter in Madrid, the night the clocks change, New York, Kolkata, a phone in London writing `+0000`) |
| Clips cut in Create (`PickedMovie.ingest`) | no time: the server fell back to the cut's own creation time | the ORIGINAL's `taken` and `tz`, read from its header BEFORE the copy or the cut, sent with the clip slot; the kept copy ("Keep in my media") carries it | **T** `VideoClipTests` (slot gets the original's time; a service with only the old call still works) |
| Create phone photos, My media photos | EXIF `taken`, `lat`, `lon` | plus `src: exif` and `tz` (`OffsetTimeOriginal`, else `OffsetTime`), in `media_meta`, in the My media photo slot and in the saved queue and journal | **T** `PhotoMetaTests`, `CaptureTimeBodyTests`, `CaptureTimeSavedFormsTests` (an EXIF file with `OffsetTimeOriginal` written and read back through ImageIO; old saved files read) |
| "Gallery" and "name" sources | not sent | **not available on iPhone**: the Photos picker hands over the picked bytes or a private copy under a random name, and the app has no photo-library read grant (and must not ask for one). PhotoKit's `creationDate` is an instant with no zone of its own (PhotoKit has none), so it would be converted with the phone's zone at that date; that road is not built because it needs the read permission. | |

The Settings switch for dates covers the iPhone's video times as well (it already covered the photos'). Saved files only gain optional keys (`src`, `tz`; `tsrc`, `tz` for a video): an older build reads them as before, and old files read in the new build (**T**).

**Not verified on the iPhone (U):** a real pick on a simulator or phone against QA (the pickers need the system UI and a signed-in account; not cheap enough here); that a real iPhone video really carries `com.apple.quicktime.creationdate` with the offset (read in code: `AVAsset.creationDate`'s string value is that item on a camera video); the system picker's answers (it is not the Android one: no `date_taken` question exists, the bytes and the file come as they are).

### 13.6 Web (note only, nothing built)

What `frontend` sends today: **photos** `taken` from the browser's own EXIF reader (`src/lib/exif.ts`: DateTimeOriginal, local wall clock, no zone) and `lat`/`lon`, in the library slot request and in `media_meta`; **videos nothing** (`rawVideos.ts` and `videoClips.ts` send no time, so the server falls back to the container's UTC time with no zone, the same gap Android had). `File.lastModified` is the file's modified time, not a capture time: never send it.

What a fix would take (small, one agent, no server change): (1) in `exif.ts` read tag `0x9011` (`OffsetTimeOriginal`) and `0x9010` (`OffsetTime`) from the same Exif IFD it already walks and send `src: "exif"` and `tz` next to `taken` (about 20 lines and tests, JPEG only; HEIC and PNG have no reader in the browser, as today); (2) for videos, read the container's creation time from the header with `file.slice()` reads (walk the top-level boxes to `moov`, read `mvhd`: 100 to 150 lines, MP4 and MOV, no full-file read, with a cap for a `moov` at the end of a huge file), move it to the local clock with `Intl.DateTimeFormat` for the browser's zone at that date, and send `taken` and `tz` with no `src` (the rule of 13.1) on the raw video init and the clip slot; (3) a date in the file name with the same expression as `timeline._NAME` for a file whose header has nothing (the file name is available in the browser, unlike on the iPhone and the Android picker). No gallery date exists on the web. Same Settings switch for dates as the photos already have.

## 14. R405 (2 Dec 2026): a family story of videos only, out of order and the same bath twice

The owner's QA video `c725c677` (1 Dec, 22:35Z, Spanish, "the first months of the first year", 25 library videos and 35 phone clips, 60 sources, 40 shown, **0 photos**, planner v3). **M** = measured on the saved plan and records (ids and times only; the fixture in `backend/tests/fixtures/timeline_r404` has invented descriptions, dates moved by two years and placeholder narration).

**Root cause (M, R).** Every source had a capture time (all 25 library videos with `taken` and `tz`; the 35 phone clips with `taken` kept; every moment of a long video carries `moment.taken`): the clients were not the cause. Three gaps in code:
1. `assemble._timeline` returned nothing when the request had no photos, so a request of VIDEOS ONLY got no moments, no dates and no time order in the prompt; `clips_snippet` listed the clips in the order they were attached (the phone clips V1..V35, then the moments of the long videos V36 and up: two separate sweeps through the same year).
2. The writer used 12 clips; the other 44 were added by `plan.ensure_video_clips` (every clip the person gave is shown) AFTER `enforce_timeline` had run, in attach order. Replay of the saved plan: scenes in 41 moments, **7 time inversions** (the first scene is a clip of 27 Oct, the second 2 Nov, the third 29 Oct; a moment of 7 Dec 2023 in scene 13, the rest of December in scene 32; a milestone-blanket clip of June at scene 44 among May; the whole second sweep starts again at December 2023). `plan.timeline_report` said chronological true because it only counted the 12 writer scenes (`scenes: 12` of 56).
3. Repeats: clip V8 in 3 scenes (the lead-in pair by design, then a third use), and the two takes of the first bath (V9 and V10, filmed 9 s apart, two files, descriptions 'a baby in a bath is washed with a yellow sponge') in scenes 9-10 and 18-19; clips were never swapped by the repeat rule (`repeat_kept`) and two files of one moment were not known to be one moment.

**Fix (all deterministic, no prompt rule, knob `timeline_order_on` still switches it off).**
| | |
|---|---|
| Prompt data | videos-only requests get the moments too: `clips_snippet(tl=, headers=True)` lists clips and moments in capture-time order under one dated header per moment (the same `TL.header`); with photos the clips are in time order, the photos' catalogue unchanged |
| Second pass | `enforce_timeline(final=True)` runs again after `ensure_video_clips` and `scrub_placed`; its counts are `plan.timeline_report_final` (`timeline_report` is the first pass) |
| A clip once | a clip shown again (not the lead-in pair: the next scene showing something) is swapped for the unused clip or moment closest in time (fit recomputed, the media record forgotten so the plan step resolves it again); a silent scene that only shows it again is removed; a narrated one is kept and counted (`repeat_kept`); the second scene of a lead-in pair follows the swapped clip |
| One moment once | two short clips at most 120 s apart whose descriptions share at least 30 % of their words (first five letters) are ONE moment (`TL.video_clusters`); the second take is swapped like a repeat. The moments of one long video are never twins. The hard guard before the render does not call the second take lost (`timeline_plan.not_lost_by_twin`) |
| The person's order | a prompt that asks for another order (not chronological, reverse, flashback, start with the best, 'al azar', 'sin orden cronologico', French, German, Italian, Portuguese) switches the move of scenes off; a picture is still shown once |
| Lead-in pair | a lead-in and its clip with only picture-less scenes between them are put back together |
Replay without a model of the saved plan: 7 inversions before, **0 across moments after** (4 remain inside one day part: the order is by moment, as designed), 18 scenes moved, the repeat of V8 and the second bath take swapped. 13 new tests (`tests/test_timeline_r404.py`).

**Effort knob (R405).** `SCRIPT_EFFORT` (low, medium, high, xhigh, max; default medium; read at each call): the beat sheet `s1`, its repair `s1r`, the section writer `s2`/`s2r` and the outline `s1o`. A cut-off answer is asked again one level lower (high retries at medium). Set it on the plan step's function without a deploy of code, or `cdk deploy -c scriptEffort=high`.

**Effort measurement (plan only, one sample each, the first section's call and the outline, QA models; spend USD 0.68 in all including a first full run that stopped at the clip guard, see below).** medium: `s1.sec1` 6.2 s, 609 output tokens, USD 0.0649; `s1o` 9.1 s, 989 out, USD 0.0184. high: `s1.sec1` 19.1 s, 1,997 out, USD 0.0752 (+16 %); `s1o` 15.5 s, 1,598 out, USD 0.0209 (+13 %). The saved video's script cost was USD 0.2166 of USD 1.209 in all (cost_usd 1.0201 + c_render 0.1889: digest 0.4606, vidup 0.2907, speech 0.0515, render 0.1889): high is about +USD 0.03 to 0.09 on the script (central +0.07, x1.3), **+2.5 % to +7.5 % of the whole video** and +10 to 30 s on the plan step. Quality (n = 1, confounded by the outline and a research fetch that differed between the runs): medium's first section drifted into encyclopedia facts about a cot mobile; high stayed on the personal story and wrote half the words. Not enough to claim more.
