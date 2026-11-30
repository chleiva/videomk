# Lazy media analysis (R285), 30 Nov 2026

Owner (30 Nov 2026), after a test add of hundreds of videos ran into the daily analysis budget: "Video analysis should only be triggered when there is video processing to create a new video, never when uploading media. Nobody checks at upload: you can upload any photo or video to S3, Google Drive or Dropbox... so we need to know that a media file is safe to use only when we have to use it. It is a lazy one-off process: once we mark a file as safe, we should have a safety v1 flag on it set to verified."

**Status: built behind the knob `media_analysis_mode` (default `eager` = today, byte for byte).** Branch `lazy-media-analysis` from `e0ba3928`. Spend USD 0.00 (no model, speech or render call, no deploy, no AWS write). Labels: **M** measured by an earlier record in `docs/`, **L** list price, **E** my estimate, **R** read in code, **T** shown by a test of this branch (fakes for every model).

## 0. Verdict

| Question | Answer |
|---|---|
| Does the lead's three-tier design hold? | **Yes, with four corrections the code forced** (section 3). The big one: **the add of a video already reads nothing but the verdict** (R), so tier 1 is today's add minus ONE paid call; and the deferred read at use is **not a new step**: the worker that already prepares every clip at first use gets one extra function in front. |
| What does lazy save at add? | The vision verdict (USD 0.0003 to 0.0007, **M**) and the provider moderation call (free), **and the whole budget path**: the USD 0.01 reserved per add against `vidup_global_daily_usd`, which is what made hundreds of adds stall and what produced `video_upload_paused` (R, section 1.3). Tier 1 per video: about USD 0.0005 to 0.0007 (**E**, derived) against USD 0.00083 to 0.00096 today (**M**): **about 35 to 45 % less at add; 100 % less budget use**. The Cohere embedding (USD 0.0005, **E**) is the largest part that stays. |
| Where does the money go instead? | To first use, inside a video that charges credits: the verdict once per read video, USD 0.0005 to 0.001 (**E**). An item used twice pays it once; an item never used never pays. Per USED item lazy costs a little MORE than eager (a second ranged read to sample frames, USD 0.0001 to 0.0003, **E**); per UNUSED item it costs less. |
| Biggest real saving | **At Create with a big selection.** Today every attached video is prepared (`prepare_media`) whatever the video's length can show; 300 videos = 300 clip analyses (about USD 0.69, **M**) and the workflow only waits 300 s (`WAIT_SECONDS`), which at the analysis concurrency of prod (5) reads about 80 clips: the rest are left out as `slow`. The shortlist (section 5) bounds the reads by what the length can show times a knob. |
| Search | **Keeps everything it has today.** A video is found by its poster's embedding (made at add, both modes) and, after first use, by description words (made at first use, both modes). Lazy changes neither (R, section 2.3). |
| Clients | **No change needed.** The wire states of an add are the same (`uploading`, `processing`, `ready`, `failed`, `rejected`, `duplicate`); `processing` still lasts a few seconds (poster and embedding), then `ready`. What disappears is `rejected` for safety and `video_upload_paused` at add. Nothing waits on a state that no longer comes (section 7). |

## 1. What exists, verified in code (every claim of the brief)

### 1.1 Adding a video (R)
* `library_video_raw.init_upload`: slot, caps, hash pointer `h#<sha>`, `V.check` (kill switch `stop_video_upload` and the plan's right `video_upload`: **not** the budget).
* `library_video_raw.complete`: head check, **`V.reserve_budget(plan, r, cfg, 0.01)` against `vidup_global_daily_usd` (default USD 5): refused = `503 video_upload_paused`**, row `processing`, async invoke of `vidup_analyse` `{mode: library_ingest}`.
* `vidup_analyse.ingest_library` -> `_ingest`: known-bad-hash check (free), `M.probe`/`validate` (ffprobe over a signed ranged URL), `M.sample` (up to 9 frames), contact sheet, **`moderate_image` (provider, free) and `vision_verdict` (Haiku, confirmed by Sonnet only for a sure unsafe one): unsure refuses**, poster 720 + tile 360, **ONE poster embedding** (Cohere Embed v4 through Bedrock, `common/library_search.embed_image`, the project rule), `mark_ready` (`st: ready`, facts, `c_up` = cost). Then `V.settle_budget`.
* No description, no transcription, no text check at add (they are in `_decide_and_keep`, which is the use path). The lead's tier 1 list is therefore today's add minus the verdict and the moderation call.
* A refusal at add (`Outcome`): the row becomes `rejected`, the file is deleted, the reservation returns, the hash is marked bad, a zero-tolerance verdict writes an account strike.

### 1.2 Using a video (R)
* The Create request names library videos in `library_media` (`id` or `{id, start, sound}`). With `prepare_after_create` (new apps) the launcher puts every video with no ready clip into `options.prepare_media`; videos longer than 20 s (`understand.LIGHT_S`) into `options.understand_media`. Released apps call `POST /video-uploads/from-library` at attach time, which is **the same function** (`common/vidup_prepare.start`): so the "as early as attached" hook exists, and lazy reading rides on it for both kinds of app.
* `vidup_prepare.start` is cheap (checks, quota, budget reservation USD 0.03 worst case, record, async invoke). The paid work is `vidup_analyse._analyse_library` -> `_decide_and_keep` on the 5 to 20 s cut: moderation (`moderate_image_moment`: only the provider's own flag refuses), the vision verdict **again on the cut** (unsure is allowed there), speech if sound is wanted, text check, description. A refused cut is a `rejected` clip record; `prepare_media._settle` turns it into `skipped_media: [{id, reason: unusable}]`; a budget refusal (`V.Refused`) becomes reason `limit`; the workflow goes on with what is ready (`SKIP_UNPREPARED_CLIPS = True`), and only fails when nothing at all is left (`NothingUsable`, refund).
* Long videos: the digest service (R247) does its own safety reading of the whole source (9 spread frames, the same `common/vision_policy.verdict`) BEFORE any paid speech (`lv/digest_passes.py`), cached per source; `understand_media.classify` maps its `refused` to a drop (`unusable`).
* So **today every video is safety-read twice before it appears in a video**: once at add (whole video) and once per cut. Lazy keeps both rules but moves the first to first use.

### 1.3 Why hundreds of adds hit the budget (R)
`complete` reserves USD 0.01 per add and `ingest_library` settles it to the real cost (about USD 0.001) when the worker finishes. The worker has reserved concurrency 5 (prod) / 20 (QA) and each takes seconds, so a bulk of hundreds leaves hundreds of reservations open at once: 300 adds x USD 0.01 = USD 3 of the USD 5 day, before any clip analysis of anyone else. The "analysis budget" tripped on reservations, not on spend. Under lazy there is no reservation at add.

### 1.4 Photos (R)
* Add: hash pointer, thumbnail, ONE Cohere embedding (estimated USD 0.0001 to 0.0005, `docs/NO_DUPLICATE_MEDIA_2026-11-30.md` section 9), no model reading, **no safety call** (`library.py`, `library_ingest.py`: no moderation import at all). Photos already follow tier 1.
* Use: the plan step reads every photo of every video in contact sheets of 10 (`engine/curate.py` `describe`/`curate`: caption, people, quality, **`exclude` = the safety review**, mode `PHOTO_REVIEW` default `on` drops the flagged ones; `PHOTO_REVIEW_MISSING` keeps an unreviewed photo). That reading is **per video and not cached** (about USD 0.00006 per photo for the review part, 0.0005 to 0.0008 with the story, **M**, `docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md`). So photos are lazy already, and re-read every time.
* Bringing photos under the same `safety`/`analysis` fields is **not cheap**: the verdict comes out of the plan step (engine lambda), which has no library id and no write path to the library table; recording it would need the plan handler to learn ids and get table access, and skipping the re-read would drop the captions the story needs. Not done; section 9.

### 1.5 Search (R)
A video is searchable through (1) its ONE poster vector (`user:id`, `kind: video`, made at add by `_ingest`; metadata carries the capture date) and (2) after first use, the description words in its index row `kv#<sort>` (`text_hits`, literal match, `_library_first_use`). The vector needs nothing but the poster. Moving the verdict to first use changes neither. (Embedding up to 3 frames instead of one is +USD 0.0015 a video and needs more vectors per video; not done, section 9.)

### 1.6 Money and time at Create (R)
* Credits already count attachments (`pricing.USD_PER_ATTACHMENT` 0.00114 E blended "photo or short video", `attachments_free` 20, `attachments_per_credit` 7) and long sources by source minute; **the charge does not depend on the mode** and is by what is attached, so the shortlist lowers our cost and not the person's price. The quote and Create read the item row's `dur` (tier 1 facts), never an analysis.
* ETA: `pricing.eta` models the analysis phase as waves of `ETA_CLIP_S` (15 to 38 s, **M**) at `quote_analysis_concurrency`.

## 2. The design as built

### 2.1 The row is the source of truth, not S3 tags
Item state lives on the library row `m#<id>` in DynamoDB: written atomically with the status transition, readable with the item in the same `get_item` the apps and the launcher already do, queryable by the sweeper and admin scripts, covered by account deletion because it is part of the row, and consistent with the hash pointer `h#`. S3 object tags would be a second store with no transaction with the row, a separate `GetObjectTagging` call per item (hundreds for a big selection), a 10-tag limit, tags that do not follow a copy, and no condition expressions for "claim this read". Tags would also put a safety state on the object the person may share by link; the row never leaves the server.

Attributes (written only for items added under lazy; an item with neither is an eager item):
```
analysis  {v: 0}                      at add: "not read yet"
analysis  {v: 1, at, cost}            once a video made from it has read it (description kept)
safety    {v, verdict, at, why}       v = knob media_safety_version when given; verdict = verified | refused | unsure; why = category only, never sent to a client
ma        "lazy"                      which mode the add ran under (the worker has no access to the knob)
read_lock <epoch>                     one reader at a time per item (conditional update; stale after 180 s)
```
Rule for an item with neither `analysis` nor `safety` (eager, or older): the verdict was given at add under policy 1, so it counts as `verified` at version 1 and **nothing is written to it**. Raising `media_safety_version` to 2 makes it (and every v1 verdict) stale: it is read again at its next use, never earlier (`common/media_state.safety_state`).

### 2.2 The three tiers
1. **At add (lazy):** hash and duplicate pointer, container validation and facts (length, size, shape, rotation, capture date, sound), poster 720 and tile 360, ONE poster embedding, `ready` with `analysis.v = 0`. Known-bad hash still refuses at once (a free read). No moderation, no vision, no speech, no description. No reservation against `vidup_global_daily_usd`, no `settle`, so **`video_upload_paused` cannot come from adding**. The kill switch and the plan's right still apply (they are rights, not money).
2. **At first use:** `vidup_analyse._verify_source`, called by `_analyse_library` before the cut (so for the clip path **and** for the moments cut of a long video). Item has a current verdict: read nothing. Its twin under another id of the same person (the `h#` pointer: a transient copy and a kept one) has one: copy it. Another reader holds the item: wait up to 60 s for its verdict. Otherwise: the same 9-frame sample, the same `moderate_image` (the library's 0.2 rule), the same `vision_verdict`, the same zero-tolerance hash mark and strike, recorded as `safety`. `refused` (a confirmed policy verdict or the provider's flag) and `unsure` (the reviewer answered and was not sure) raise the same `Outcome` as at add: the clip is `rejected` and the workflow leaves it out through the **existing** `skipped_media` (`unusable`). A technical failure (provider unavailable, unreadable answer, unreadable file) is **never recorded**: the clip fails, the next use tries again. `vidup_prepare.start` reads the verdict before reserving anything: a known refused or unsure item is left out of later videos at zero cost until the version rises. The description, speech and cut safety are the clip path as before; `analysis.v` becomes 1 with the description.
3. **Reuse forever:** `safety.v >= media_safety_version` and the cached clip: nothing read. A cached clip made under an older version is not reused (`vidup_prepare.start`).
   Long videos: the digest's own whole-source safety reading is the verdict; when the knob is lazy the Create workflow records it on the item (`verified` on a ready digest, `refused` on a refused one).

### 2.3 Where the lead's design held and where the code forced a change
| Lead's design | What the code says | Change |
|---|---|---|
| Tier 1 "no model reading, no safety verdict, no description, no transcription" | Description, transcription and text check were never at add. Only moderation + the vision verdict were | Tier 1 = today's add minus those two. The saving at add is the verdict, not "the reading" (section 0) |
| Tier 2 "start as early as attached" | The attach hook exists: `from-library` (released apps) and `PrepareMedia` (new apps) both call `vidup_prepare.start`, whose worker runs the deferred read | No new hook and no new step; the read is one function at the head of the worker |
| Refused item "left out through the existing left-out mechanism" | Exactly that: a `rejected` clip is `skipped_media` reason `unusable`, never a safety word | As designed. **Difference to eager:** at add a refusal deletes the file and removes the item; lazy keeps it in the library, silently unusable (decision D2) |
| "same file under another id reuses it through the hash pointer" | A person cannot hold the same file twice (`h#` duplicates), except a transient copy and a kept copy | Implemented through the pointer (`media_state.sibling_state`); tested. The global known-bad-hash table already covers refused files across accounts; a cross-account `verified` cache was **not** built (privacy, and the saving is small) |
| Global budget as breaker "degrade gracefully" | Already graceful at the deferred path: `V.Refused` -> `skipped_media: limit`, the video goes on | Tested for lazy; the order of the shortlist decides who is read before the breaker trips |
| Photos under `safety`/`analysis` "if cheap" | Not cheap (section 1.4) | Not done |
| Embedding "up to 3 frames if the same order as a photo" | 3 frames = 3x the embedding cost and 3 vectors per video | One poster, as today |

## 3. The shortlist (bounded reading of big selections)
Applies only when `media_analysis_mode` = lazy, in the launcher AFTER the plan gate (the plan's item limit still counts everything attached). Candidates = the request's videos that **need a reading** (no current verdict, or no description yet) and have no ready clip; videos already read are always included (they cost no verdict) and known refused ones go through `vidup_prepare.start`, which refuses them at zero cost.
* **Budget** `read_budget(minutes) = max(lazy_read_min, ceil(lazy_read_factor x floor(minutes x 60 x 0.85 / 6)))`: what the length can show (the capacity rule of `engine/clip_capacity`: 0.85 of the seconds, a short clip counted at 6 s) times the knob `lazy_read_factor` (default 2.0), at least `lazy_read_min` (default 8). Examples: 30 seconds 8 (the floor), 1 minute 8 x 2 = 16, 3 minutes 25 x 2 = 50, 12 minutes 102 x 2 = 204.
* **Order:** (1) every PINNED video, always, even above the budget; pinned = the person made a choice for it in Create (an entry `{id, start, sound}` rather than a bare id: the apps send the object only for a video with a choice); (2) half of what is left by how well the poster embedding fits the request text (cosine; one text embedding, estimated USD 0.00002, and S3 Vectors reads, no model call); (3) the rest evenly over the capture dates, so the video is not made of one afternoon. Deterministic; ties by the order the person chose. No planner prompt is touched: this is which items are in the input.
* The unread rest is not prepared and is **not** put in `skipped_media` (the apps say "Made without N clips" for that; being outside a shortlist is the producer's normal selection, like a photo the story leaves unused). It is counted on the video record as `lazy_unread: {n}` for support. Prepare entries are started in priority order, so if the breaker trips mid-video the pins and best fits were read first.

## 4. Cost per item at each tier (all USD)
| Item | Eager (today) | Lazy |
|---|---|---|
| Add of a short video | 0.00083 average of 12, 0.00096 for 105 MB (**M**, `MEDIA_VIDEOS_RAW` section 12) = verdict 0.0003 to 0.0007 + embedding 0.0005 (E) + compute under 0.0001; planning 0.003 to 0.004 for a 4K original (E). **Reserves 0.01 against the day.** | **about 0.0005 to 0.0007 (E, derived: today minus the verdict).** No reservation, no day count |
| Add of 300 videos | about 0.29 (M x 300) and 3.00 reserved at once | about 0.17 to 0.21 (E) and 0 reserved |
| First use of one video | prepare 0.0013 to 0.0033 (M) + `c_up` (the add cost) carried once | prepare 0.0013 to 0.0033 + **first-use verdict 0.0005 to 0.001 (E)** (sampling compute 0.0001 to 0.0003 + verdict 0.0003 to 0.0007) |
| Second use | prepare cached: 0 | 0 |
| Photo | add about 0.0002 to 0.0006 (E); use: reviewed in the plan step each video | the same (not changed) |
| A video of 3 minutes from 300 unread videos | 300 prepares about 0.69 and about 80 read inside the 300 s wait (prod), the rest `slow` | at most 50 read: about 0.07 to 0.17 (E) |
| A typical video: 12 videos of a lazy library | add 12 x 0.00096 = 0.012 (paid at add) + prepare 12 x 0.0023 = 0.028 | add 12 x 0.0006 = 0.007 + prepare 0.028 + first read 12 x 0.0008 = 0.010: **about 0.045 against 0.040: lazy costs about 10 % MORE for videos that are all used**, and saves the whole verdict + sampling for every video that is never used and the day-budget cliff |

## 5. Time at first use
Per video the worker does a ranged read of 9 frames, moderation and the verdict before the cut: **+3 s median, +8 s worst (E)**; no measurement was possible with a zero-spend rule. The add path measured "ready 4.4 s after complete" for a 105 MB file with poster, embedding, verdict and moderation (**M**), so sampling plus the two reviewer calls is a few seconds. The first-use waves are `ETA_CLIP_S + LAZY_FIRST_READ_S` for the videos that are unread; read ones keep `ETA_CLIP_S`. Fed into the ETA analysis phase (section 6).

## 6. Quote, ETA and pricing (done in checkpoint d)
See section 10.

## 7. Clients: what changes (nothing required)
* The add statuses on the wire are unchanged. `processing` is still returned between `complete` and `ready` (a few seconds for poster and embedding); `ready` still carries the item. Android `RawVideos.kt` (`"processing" -> Processing`), the iOS `RawVideoQueue`, and the web `rawVideos.ts` (`processing` and an unknown status count as still processing) keep working because the states still come.
* What no longer comes under lazy: `rejected` for a safety reason at add (only unsupported or too long files, duplicates and a known-bad hash remain) and `503 video_upload_paused` at add. Clients that handle them keep handling them; nothing waits on them.
* A video the person cannot use (refused at first use) simply stays out: the apps already show `skipped_media`; no new field.
* For the lead to hand over to the Android upload agent (not touched here): nothing is needed. If the Android upload pipeline stops polling `processing` early, remember an add under lazy still passes through it for a few seconds.

## 8. Safety and legal position (not legal advice; marked where I am unsure)
**What the industry does (to my knowledge, mark: some of this I could not verify here).** Large consumer storage and photo services scan stored and uploaded files for known child sexual abuse material by hash matching against lists such as the NCMEC and IWF hash sets (PhotoDNA-style perceptual hashes), and report matches to NCMEC in the US; many also scan shared or public content with classifiers. They generally do not review private uploads by a model before the owner uses them, and they generally do not have a general duty to proactively monitor private storage. I am **unsure** how far hash matching of private, never-shared files is a duty rather than a practice in each jurisdiction.

**What we would be doing under lazy.** A file is stored on upload without a safety reading. It is read (moderation plus a vision reviewer) the first time it is about to be used in a generated video. Our **public surface** is the generated video and its share link, which stay fully gated: the request text check, the cut's own moderation and verdict, the photo review in the plan step, and the video's own checks. The My media object itself is private to the account (signed links of 1 hour for the owner; no public link exists for an original). The library page shows the item only to its owner.

**Differences from today.** Eager reads at add, so an obviously prohibited video was refused and deleted on upload; lazy keeps it stored until it is used (or never reads it). That is a stored file we have not looked at, which is what any storage service has. An item refused at first use stays stored (decision D2) and silently unusable.

**Questions for the lawyer.**
1. UK Online Safety Act: is private storage with the option of a share link a "user-to-user service" or a "search service" under the Act, and does a private file with no share link fall inside the illegal-content duties? Does a private file stop being private when a share link is created, and when does the duty to assess risk attach?
2. US: the reporting duty to NCMEC (18 U.S.C. 2258A) arises when a provider has "actual knowledge" of apparent CSAM. Does a deferred scan that finds a match at first use create the knowledge, and does NOT scanning at add affect "willful blindness" arguments? What must we preserve (the file, the account data) and for how long once we detect?
3. EU Digital Services Act: are we a hosting service, and does storage for the owner alone (no dissemination to the public) count as hosting? Notice-and-action and trusted-flagger duties for the share link.
4. Is a hash-match scan at add (known-CSAM lists) expected of a service of our kind, regardless of any model reading? Which list provider is acceptable and under which agreement?
5. The photo path: we have never had a safety read at add for photos. Is that acceptable on the same reasoning?
6. Retention: what must happen to a stored file that a first-use verdict flags as zero-tolerance (delete at once, quarantine, report)? Today at add the file is deleted and the account struck.
7. Terms and privacy text: do they need to say that a file is read by an automated reviewer only when it is used in a video (the AI-consent block R269 already covers the reading itself)?

**Option, later: a cheap hash-match scan at add.** A deterministic match of the file's hash (and a perceptual hash of the poster) against a known-material list costs no model call. It would give the "we looked at add for the known worst material" position without paying for a verdict, and it is independent of lazy or eager. Not built; it needs the lawyer's answer to question 4 and a list agreement.

## 9. Not built, and why
* Photos under `safety` and `analysis` (section 1.4).
* Embedding more than the poster (section 1.5).
* Removing a refused item from the library at first use (decision D2).
* A cross-account verdict cache (privacy; the bad-hash table already covers refusals).
* Any new AWS resource (zero added; the vidup stack is unchanged: the worker reads the policy version and the mode from the item and the clip record, so it needs no config permission).

## 10. Decisions for the lead
* **D1** Flip order on QA: `config set media_analysis_mode lazy`, add 3 videos (no reservation, `ready` with `analysis.v = 0`), make one video (the verdict appears on the item), make another (no second read), flip back. A real video costs about USD 0.01.
* **D2** What to do with a refused item under lazy: keep it silently unusable (built), or delete it at the first-use refusal like eager does at add (changes the library behind the person's back; the legal answer to question 6 decides).
* **D3** Is the first-use whole-video verdict worth keeping for videos whose only use is a cut? The cut is verdicted again anyway (R, section 1.2); dropping the whole-video one would save about USD 0.0005 per read video but loses the "whole file was looked at" statement. Built as the owner asked (whole video once).
* **D4** `lazy_read_factor` 2.0 and `lazy_read_min` 8 are my numbers; a recorded run would tune them.
