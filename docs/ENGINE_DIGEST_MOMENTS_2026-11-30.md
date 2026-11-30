# The producer understands and cherry-picks long videos: digest, moments, cut (R251, 30 Nov 2026)

**Status: BUILT, NOT DEPLOYED** (branch `engine-digest-moments`, from the merged tip `eba0ba76`, merged again with the tip after R247's live check). Backend only, no app code, no paid call, no AWS write: **spend USD 0.00**. Labels: **T** proved by a test here, **R** read in code, **E** estimate, **M** measured elsewhere (cited), **U** unverified until a live run.

Owner (30 Nov 2026, the standard): "The whole point of the summary of the videos, in text format, is for the LLM to understand what the video is about, what each scene is about, and then to pick and choose, cherry-pick what it wants, and then merge it with the other videos, or compose it, or scale it down. That's all the composition the director will do. ... I was super happy with the results with the photos." And: "the producer can produce ANY video ... the prompt of the user directs what to do with the videos or the images." No 5-second limit, no forced picker.

Design: `docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md`; digest service: `docs/VIDEO_DIGEST_CONTRACT_2026-11-30.md`; S0: `docs/ONE_FLOW_S0_2026-11-30.md`; slots and sound: `docs/MEDIA_ANY_LOOK_M0_2026-11-30.md`; pricing: `docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md`.

## 1. What changed in one picture

```
Create (new apps, prepare_after_create: true)           library video  > 20 s, stored as it is  ->  understand_media   (a digest, minutes)
                                                        library video <= 20 s, phone clips, photos ->  exactly as before (the first used_seconds)
Workflow:
  [UNDERSTAND]  start -> check <-> wait (5 s growing to 30 s, at most 20 min) -> read each digest to its token share, keep it in S3
                a source that is slow / failed / unavailable  -> falls back to today's clip (first seconds from `start`)      (warning on the video row)
                a source that is refused / gone               -> left out, listed in skipped_media (unusable / gone)         (never a safety word)
  [PREPARE]     today's steps, for the short clips and for the fallbacks
  [MERGE]       the digests become planner assets numbered after the short clips; c_digest is stamped on the video
  PLAN          the producer reads the photo catalogue AND, for each long video, its gist and candidate MOMENTS as text; chooses; the engine adds at most one moment per long video that it did not use
  [CUT]         ONLY the moments the plan shows are cut from the originals (ranged reads, the clip pipeline's verdict on every cut, cached per source+start+length); a cut that fails drops that moment
  BEATS / RENDER / FINALIZE   unchanged: a moment plays exactly like a clip (sound rule of R246, board slots of R246)
```

Everything is behind `-c videoDigest=1` (with `-c videoUpload=1`) and the runtime knob `video_understanding` (default true). Without the flag every code path is byte-for-byte the old one (T: the workflow definition without it is identical, 19 CDK tests, 617 neighbour tests).

## 2. The id scheme (the decision that keeps every R243 / R246 rule working)

**A moment is a clip id.** Own pictures are `V1 ... V999` (`vidup.CLIP_ID_RE`, R243). Short clips come first (as always), then the moments of each understood video **in the order the videos were attached, and inside a video in time order**: one flat, gapless numbering. What makes `V12` a moment is the field `moment` of its asset (`{src, m, source_id, start, end, score, speech, why, sound}`); the first moment of each video carries `source_header` (what the whole video is about). Consequences, all tested:

* `is_clip_id`, `settle_fit`, `placement_rule`, the media slots (cartoon board), `media_plan.settle` (sound rule), `scrub_narration`, the beat stage (`make_clip` reads `plan.video_assets[id].key`) take a moment without knowing it is one.
* The planner references a moment exactly as it references a clip today: a `clip` beat whose `media` names `V12` (or a slot scene's `media`/`user_clip`).
* A flat scheme caps at 999 candidates; the token budget (20,000) holds about 400, so the cap is never the binding limit.
* The catalogue text (`clips_snippet`): one line per long video (`<<<VIDEO 2 of 3: 16 min 00 s; sound without speech; what it is about: ...; 12 candidate moments follow (12 were found)>>>`) and, per moment, the usual clip block with `(video 2, from second 82 to 91)`, the one-line seen, the said snippet when people speak and the sound is kept. All model and transcript text is made one safe line (no brackets/braces/backticks, bounded) and sits between the same data markers as a clip's description.
* **Prompt change, the only one**: the existing rule "Use EVERY clip once ..." cannot coexist with candidates, so, **only when moments are present**, that one clause becomes "A clip listed on its own is used once; a long video offers candidate moments: choose the moments the story needs, as many of one video as it needs (in time order within a video unless the story needs another order), and leave the rest out." With no moment in the list the text is exactly what it always was (T, golden string). No other prompt rule was added; the story and director prompts are untouched.
* `language` in a video's header is shown only when `has_speech` (R247 note: older digests said "en" for a film nobody speaks in; T on the real QA trip digest).

## 3. Budgets and capacity (`engine/clip_capacity.decide`, now on moments)

* **Planner's token budget**: 20,000 tokens for all digests (`common/understand.TOTAL_TOKENS`), shared by `sqrt(min(duration, 1 h))`, at least 60 per source, applied at READ time (`digest_client.get(inline, max_tokens=...)`, one call per budget, 100 digests a call). The real trip (947 s) and talk (600 s) digests together are under 1,500 tokens (T).
* **Capacity**: the same arithmetic as R243, on seconds, per source. A moment counts at `clip_screen_seconds` (its length up to 6 s, the whole moment when people speak and the sound is kept). The own-footage budget is the same one as for clips (`0.85 x seconds`; with photos, at least half of the video unless photos need less). It is shared by source by `sqrt(length)` (a short clip is a source too): **a 2-hour video cannot starve forty clips** (T). A video is OFFERED up to 2.5 x its share as its best-scored moments, in time order (so the producer has room to choose); several moments of one source are normal. When even one moment per video does not fit, whole videos are left out by the clips' rule (near-duplicate gists, then evenly in attach order; first and last stay). The photos keep what the footage leaves (`photo_cap`). Everything fits (rare: videos barely over 20 s) -> everything is offered. 500 moments decide in well under a second and identically (T).
* **No forced candidates** (`media_plan.required_ids`, `plan.ensure_video_clips(required=)`, `clips_missing(required=)`): every short clip is required as before; of a long video's moments only ONE is required, and only when the producer used none of them (the best scored, the earliest on a tie). **A source counts as represented when at least one of its moments is used.** The director passes `required`; `ClipDropped` applies to the required set only. `settle_clip_order` never moves a moment forward (a talk summed up in time order ends with its last moment).
* **Order**: attach order of the videos (short clips first, then each long video in the order attached), then time order of the moments, unless the director's plan says otherwise (T). Known simplification: a long library video's position among short library clips follows "short clips first" (the workflow brings short clips before merging the digests); the director's own order is unaffected.

## 4. State machine diff (`engine_v2.py`, `understand=True`)

Added states only (no resource, no function: the launcher function serves them by name, like `prepare_media`):

| State | Does | Next / failure |
|---|---|---|
| `V2NeedsUnderstand?` (new entry; `V2Resume?` default now leads here) | `$.understand_media[0]` present? | `V2UnderstandStart`, else `V2NeedsPrepare?` |
| `V2UnderstandStart` | one `digest_client.start` for ALL sources | -> `V2UnderstandCheck`; failure -> `V2UnderstandFallback` |
| `V2UnderstandCheck` / `V2UnderstandReady?` / `V2UnderstandWait` | one poll; `$.understand_done`; wait `SecondsPath $.understand.wait_s` (5 s growing to 30 s); bounded by `understand_max_wait_s` (1200 s) and 6 failed polls in a row | failure -> `V2UnderstandFallback` |
| `V2UnderstandFallback` | every source takes the clip path (joins `prepare_media`) | -> `V2NeedsPrepare?`; its own failure -> MarkFailed |
| `V2UnderstandDone?` | prepare entries or ready plain clips present? | `V2PrepareStart` (the prepare step brings the clips; an empty list is fine) else `V2UnderstandMerge` |
| `V2PrepareDone?` -> `V2Understood?` | after the prepare steps: understood sources to merge? | `V2UnderstandMerge` else `V2Plan` |
| `V2UnderstandMerge` | moments become assets after the short clips; `c_digest`; phase removed | `V2Plan`; **failure -> `V2Plan` anyway** (the plan goes on without the digest) |
| `V2PromptLegit?` yes -> `V2NeedsCut?` | `$.cut_moments[0]` present (the plan shows moments not cut yet) | `V2CutStart`, else `V2Beats` |
| `V2CutStart` / `V2CutCheck` / `V2CutDone?` / `V2CutWait` (10 s) | start the cuts (20 in flight), poll, finish | **any failure -> `V2Beats` with the plan as it is** (a moment not cut plays as stock footage of what its scene says) |

A resumed video and a replan never understand or cut again (the plan is stored; the replan reads `video_assets_key`, T). The launcher function's timeout is 60 s with the flag (500 library lookups, 100 cuts started in parallel); API Gateway still cuts a request at 29 s. Workflow timeouts (45 / 60 min) are unchanged: the understand wait is bounded at 20 min by default.

## 5. Fallbacks (nothing here ever fails the video, except "nothing at all is left", which refunds)

| Situation | What happens | Recorded as |
|---|---|---|
| digest function unreachable / not named / stopped | all sources take the clip path | `understand_fallback: [{id, reason}]` on the row |
| source failed, slow (after 20 min), paused (daily ceiling), too long/big, not ready, unreadable | that source takes the clip path (first `used_seconds` from the `start` the person chose, with the sound choice) | same |
| polls cannot reach the service 6 times in a row | the waiting sources fall back | `reason: unavailable` |
| digest cannot be read back (`get`) | fallback for that source | same |
| source **refused** by the safety reading | left out; **not** prepared the old way (same stance as a rejected clip) | `skipped_media` reason `unusable` (neutral, no safety word, no category) |
| source gone | left out | `skipped_media` reason `gone` |
| a step breaks | workflow Catch: fallback for all (understand), plan without digest (merge), beats with the plan as it is (cut) | log |
| a moment's cut fails (refused verdict, source gone, too slow, copy failed) | the moment leaves the plan: a silent beat is removed; a narrated clip beat keeps its words over stock footage of what it says; a slot loses the picture; the plan goes on shorter by that beat | `moments_dropped`; `media_used` restated |
| one refused cut | does NOT mark the whole video's hash bad (the other moments are judged on their own) | |
| nothing usable at all (no photo, no clip, no moment) | `NothingUsable` -> MarkFailed -> refund (as today) | |

Re-fit note: dropping a beat shortens the video by that beat; the plan is not re-sent to the model (no paid retry). The timeline fit that always runs after the plan is unchanged.

## 6. Costs and accounting

* **c_digest**: stamped on the video row by the merge step (`ADD c_digest, cost_usd`, idempotent with a condition): THIS video pays only the digests it started (`action started/restarted`); a cached or joined digest costs it 0. Cost of digests (M, R247 live): 947 s film USD 0.108 old gate / about 0.013 new gate, 600 s talk 0.074, 10 s clips 0.0006 to 0.0022.
* **c_vidup** for the cuts: each cut is a clip analysis (about 0.003 to 0.005, M), charged once to the first video that uses it (`claim_cost`); `cut_costed` makes a retried step add nothing twice. A 20-moment video: about 0.06 to 0.10 (E).
* **Daily clip quota**: a long video counts ONCE however many of its moments are cut (the first moment of each source carries the count). The daily global money ceiling still reserves the worst case per cut (0.03).
* **R199 alarm**: `c_digest` and the cuts' `c_vidup` are inside `cost_usd`, so the soft and hard thresholds see them. The launcher writes them with a direct `ADD` (like `c_vidup` at Create), so, as for clips, they are not stopped by `CostHardCapExceeded` themselves. Room for long sources (`est_extra_usd`: 0.0085 per source minute + 0.03 per source, R248) is stamped only when the quote's facts are read (pricing v2 or a price token); under pricing v1 a 4-hour source (digest about 1.6) leaves a 3-minute video closer to the flat 3.00 hard cap than a v2 one would (**R**; the live check reads the real number). Keep v1 for short sources only or turn v2 on with this flow.
* `video_retry` clears `cut_costed`, `c_digest`, `understand_phase`, `cut_phase`, `media_used` etc. so "Try again" understands and cuts again (both cached: no second charge by the services).
* **Quote** (`quote_api` / `pricing.eta`): Create and the quote already read the real source seconds of a library or transient video (`collect_facts`: `source_s`, T); v2 charges per started source minute (R248, unchanged; v1 unchanged). The ETA gets a digest term (only where the server understands): `60 s + 10 s per source minute, at most 480 s` (M on the 10 and 16 minute runs, E for 2 h), 5 s when the digest is cached, plus the cut `20 to 60 s`; without the flag the old lv-based term is used exactly as before (T). **The quote assumes uncached digests** (conservative): the digest service's `estimate` does not say what is cached; ask R247 to add it if a cached ETA matters.

## 7. Phone videos of ANY length, without a library copy being kept (server contract; no app code)

**Recommended and implemented: reuse the My media raw-video multipart upload (R216) with `transient: true`.** Why not the lv upload slots (`orig/<user>/<id>`): they are a separate bucket with a 7-day lifetime, no library row (so no ownership by `library_media` id in Create, no `prepare` of the fallback cut: the clip path reads library objects only), and an extra upload code path in three apps; the library path already has resumable 64 MiB multipart parts, hash de-duplication, ownership, the poll and the cut code.

* **Capabilities** (`GET .../capabilities`, `video_upload`): `whole_file: true`, `understands_long_videos: true`, and `whole_file_limits: {max_bytes: 20 GB, max_seconds: 14400, light_seconds: 20, transient_days: 7, transient_bytes: 20 GB, upload: "library_raw_multipart", flag: "transient"}`. All false/absent on a server without the digest, with the knob off, or for old apps (they never read them; nothing else in the block changes, T).
* **Server behaviour**: `POST /users/{u}/library/items` with `{size_bytes, content_type, sha256?, taken?, transient: true}` is the same slot/multipart answer as a library video (`upload.fields` or part links, `POST .../items/{id}` to complete, `GET .../items?ids=` to poll; the item JSON says `transient: true`). Differences: it is **not shown** anywhere in My media (no index row, no timeline entry, not in `counts`, `years`, search: no embedding is made, so it costs nothing); it is counted against **its own counter** (`transient_video_gb`, default 20 GB: 402 `transient_full`), **not** the library's storage and **not** the plan's video number/bytes; the same file already in My media answers `duplicate` with the library item (nothing hidden, nothing new); a library upload of a file that exists only as a transient copy is an ordinary new upload (the person now wants it kept). `transient` must be a boolean (400 otherwise).
* **Lifetime**: removed `transient_video_days` (default 7) after its **last use** by a Create (`created` is rewritten at each use), by the hourly library sweeper (files, counters and the clips made from it; no new resource, it reads the existing `Pending` index with `pend = "t"`). Deleting it with `POST .../items/delete` or deleting the account removes it like any item.
* **In Create**: exactly like a library video: `library_media: [{id, start?, sound?}]` (the apps may send a bare id; `start` is used only if the digest falls back). Its real duration comes from the item (`dur`), so the quote and the price are by the real source minutes.
* **When uploads may start**: as soon as the person picks the video (the same background upload as a library video, resumable; the Wi-Fi guard / size sheet rules of R216 apply); Create may be tapped while it uploads only if the app waits for `status: ready` of the item (the server does not accept a `library_media` id that is not ready: 409/400 as for any library video). Photos and short videos are unaffected.
* **What the apps send in Create** (client contract for Android / iOS / web): `prepare_after_create: true`, `library_media` entries for long videos (and for short ones: unchanged), `price_token` from the quote (R248), `sound: true|false` per video (bare id = keep the sound). They then show `phase: "understanding"` with `phase_done` / `phase_total` and `phase_line` ("Watching your videos (1 of 3)", en and es) while the long videos are understood, `phase: "cutting"` (same fields, "Cutting the best moments") after the plan, and after the video `used {photos, clips, total, sources, moments}` + `left_out_line` (`clips` = `sources` = videos used, a long video counts once when at least one moment is shown; `moments` = segments shown). `skipped_media` reasons `unusable` / `gone` / `slow` / `limit` / `unavailable` are plain codes (say "made without N videos").
* **Old apps** keep working: no `prepare_after_create` means the 409 and the 5/15-second clip path; no field they read changed.
* **Not built**: the phone-side "keep it in My media" action on a transient tile (a later action: copy the row to non-transient needs the index row and the plan's caps; deliberately not made here).

## 8. Privacy and deletion

* The privacy gap R247 found is closed: account deletion now also removes the customer long-video stack's data (`orig/<user>/`, `work/<user>/`, and per job `work/<job>/`, `res/<job>/`, `render/<job>/`, and the job rows with their prompts, found through the jobs table's `by_user` index): `LV_PREFIXES` in `common/deletion.py`, `step_vidup` + `inventory` (the recheck), CDK wiring behind `-c lvDeletion=1` (names only; list/delete only under those four prefixes, `Query` on that one index, `DeleteItem`/`BatchWriteItem` on the jobs table). `tests/test_account_deletion_cdk.py::test_the_prefixes_the_code_writes_are_all_covered` is green; it also named `latecancel:` (R248's per-account counter, now deleted) and `costalert:` (owner console rows: partition = day, key = video id, no account id, 100-day TTL: documented exemption in the test). The daily counters `DAY#<user>#<date>` of the lv jobs table have no `user_id` attribute and expire by TTL (not deleted explicitly).
* The digest bucket (`dg/<user>/`) deletion is R247's and unchanged. The digest's own safety screen reads 9 frames; **the cut step still gives every shown cut the clip pipeline's verdict** (design 3.1).

## 9. Main stack wiring (`-c videoDigest=1 -c videoUpload=1`)

`DIGEST_FUNCTION=videomk-<stage>-lvd-api`, `UNDERSTAND_STEP=1` on the launcher and (names only, no invoke right) on the capabilities function; `lambda:InvokeFunction` on exactly that function in the launcher's separate retry policy (the lvd stack's default `lvdCallers` is already the launcher: no change there); `s3:PutObject` on three exact keys per video (`assets/video_assets.json`, `assets/understood.json`, `plan_r1.json`) in the same separate policy (**R**, not executed: also supplies a right R243's 100+ clip spill needs and the launcher did not have: its policy allowed `PutObject` only on `uclip_*`); launcher timeout 10 -> 60 s with the flag; the workflow states above. **No new resource** (T: identical resource lists with and without the flag). `LVD_BUCKET` for deletion was R247's. `-c lvDeletion=1` for the lv data.

## 10. Tests (recorded in `test-evidence/`)

New: `test_digest_moments_r251.py` (82: ids, planner data and budget, capacity on moments, no forced candidates, order, sound, accounting, the launcher routing, every understand outcome (ready, cached, slow, failed, refused, gone, unavailable, mixed, 120 sources), the cut with REAL ffmpeg (counts once, cached, refused cut, in-flight limit, slow, sound, 2.5 s moment), the Plan step end to end on a recorded planner answer, the workflow definition, the transient upload, capabilities, the quote hooks, the real QA digests), `test_digest_moments_cdk_r251.py` (7, a real synthesis of the main stack), `test_lv_deletion_r251.py` (5). Fixtures: the golden digests of R247 and the real digests of its live check (`docs/fixtures/digest_live`). Neighbour suites: see the hand-back. Known on the base and ignored: `test_create_options::test_capabilities_shape_and_defaults` (R246's `looks_with_media`), plus the list in the brief.

## 11. Unverified without a live run (U)

* The real producer's choices: whether the model, given a gist and 12 to 30 candidate moments, uses several moments in time order for "summarize this talk", mixes them with photos for "tell the story of our trip", and writes narration that does not copy the digest (the text is fenced data and `scrub_narration` applies, but no model has read it yet).
* Whether the digest's `what_is_seen` lines and timestamps are accurate enough on real footage; the cut of a moment from a 10-GB original (proven for the library on QA by R186/R243; here the cut uses the same worker with a start deep in the file: the `moov at the end` ranged-read test exists, a 16-minute file is not measured).
* End-to-end timing: digest minutes (R247: 144 s for 16 min, 164 s for a 10 min talk) + cuts (20 in flight, about 15 s each) + the usual render: expected 6 to 10 minutes for the live check below.
* Concurrency: 8 digests at once (global), analysis worker 20 (QA); a Create of many long videos waits its turn. Bedrock throttling at scale (R247 risk).
* The apps: nothing reads the new fields yet.
* The first-video gate replan with moments reads `video_assets_key` (tested at the unit level, not through Step Functions).

## 12. What to deploy, in order

1. The lvd stack is already deployed (R247); redeploy it only if the new speech gate is not live (the lead is doing this).
2. Main backend stack with `-c videoUpload=1 -c videoDigest=1` (and `-c lvDeletion=1` if the lv stack is deployed): the launcher (steps, split, quote), the engine functions (plan step, capacity, snippets), the library and sweeper functions, `get_video` / `list_videos`, the account deleter, the workflow (states). Then the vidup stack (the worker reads `rec.moment`: `-c vidupStack=1`, same code as before otherwise).
3. Runtime knobs (SSM, no deploy): `video_understanding` (default on), `understand_max_wait_s` (1200), `transient_video_days` (7), `transient_video_gb` (20). Unlike R248 nothing is charged for understanding until `pricing_model` is v2.
4. Order: the server first; the new fields are additive, released apps ignore them.

## 13. Live check proposed (after the lead's deploy; NOT run; cap USD 1.50)

One throwaway QA user (never the owner's), look `real`, 16:9, 1080p, 2 minutes, prompt "Tell the story of this trip", **one video, no retry**:
* My media through the normal library upload: a CC0 16-minute trip/nature film with little speech and a CC0 10-minute talk (the NASA Crew-2 coverage R211/R247 used), plus about 10 public-domain photos.
* Expected cost: digests 0.013 (new gate) to 0.11 + 0.074 (talk, speech all the way) = **0.09 to 0.19**; ~10 photos 0.01; story + director 0.15 to 0.25 (E); 12 to 16 cuts at 0.004 = 0.05 to 0.07; speech 0.2; render 0.18 at 1080p: **about USD 0.7 to 0.95**; **cap USD 1.50**, stop at the cap, no retry loop.
* Check: `phase: understanding` with counts; digest seconds; the catalogue the planner got (`CLIP_CAPACITY` log: sources and offered moments); how many moments of each source were used; that the trip's moments are in time order and the talk contributes a few; no candidate was forced in (`added scenes for unused video clips` lists at most one moment per source); `used {sources, moments}` and the left-out line; `c_digest`, `c_vidup`, `cost_usd`; every cut passed the verdict; the sound of a speech moment plays whole; wall time; and a second run of only the changed case reuses the digests (cost 0 for them).
* Record with `record_test_run.py --manual` and the real spend (`cost_usd + c_render + c_stt + c_vidup`).

## 14. Live check on QA (30 Nov 2026, 05:23 to 05:29 UTC, after the deploy of 0e22364e)

ONE video, no retry, throwaway user (deleted), `scripts/r251_live_digest_moments.py`; record `docs/media/r251/r251_live_run.json`, plan `r251_live_plan.json`, contact sheet `r251_live_contact_sheet.jpg` (15 frames, one every 8 s), phone cut `r251_live_phone.mp4` (480x270, 2.4 MB). Request: real look, 16:9, 1080p, 2 minutes, "Tell the story of this trip", 12 library items put in My media through the normal upload: 10 CC0 / public-domain photos (Great Smoky Mountains, Miami, an airplane window; licences in the record), a **961.8 s trip film** assembled from Internet Archive CC0 amateur footage (taxi and take-off, a flight, aerial city, landing, then a walk through a historic valley, with real ambient sound and voices; 117 MB, 4 multipart parts, uploaded in 11 s) and the **first 600 s of NASA's Crew-2 launch coverage** (61 MB, one POST). Everything ready 38 s after the uploads.

**What the check proved works** (real QA, real models):

| Check | Result |
|---|---|
| `capabilities.video_upload` | `understands_long_videos: true`, `whole_file: true`, limits 20 GB / 14,400 s / 20 s light / 7 days / 20 GB |
| Free quote | 2 credits, ETA 503 to 821 s (actual 347 s); **`capacity.fits_all: true, clips_fit: 2`** (the quote counts a long video as one clip: it does not know about moments; v1) |
| What an app sees while polling (every change) | 0 s `phase: understanding`, 0 of 2 (`phase_line` "Watching your videos (0 of 2)"); 109 s 1 of 2; 142 s `PLOT_CREATION` (phase gone); 175 s `ASSETS_CREATION` with `phase: cutting` 0 of 2 ("Cutting the best moments (0 of 2)") next to `making` (11 scenes); 347 s COMPLETE |
| Wall time per phase (Step Functions) | understand 0 to 135.5 s (7 polls, both digests done together); merge 0.3 s; plan 33 s; cut 11.7 s; beats 46 s; render 108 s; finalize 5 s; total 340 s. No prepare (no fallback) |
| Digests | trip: 12 moments, 667 tokens, USD 0.0501 (Transcribe billed 364 s: the gate said yes to the stretch of the valley walk with voices); talk: 10 moments, 803 tokens, USD 0.0744. **c_digest 0.1244 on the video row, inside cost_usd.** Log `UNDERSTAND_DONE sources=2 moments=22 fallback=0 dropped=0` |
| Capacity (`CLIP_CAPACITY`) | `clips=22 used=22 left_out=0 photos=10 photo_cap=None total_s=102.0 clip_budget_s=92.0`: everything fits, all 22 candidates were offered |
| `used` and the line | `used {photos 9, clips 2, total 12, sources 2, moments 2}`, `left_out_line` "Your video uses 11 of your 12 photos and videos, the ones that fit its length best." (true: photo P6 is not shown) |
| Cost | `cost_usd` 0.2120 (digest 0.1244, script 0.0490, speech 0.0262, photos 0.0105, intake 0.0001, stock 0.0018) + `c_render` 0.0425 = **USD 0.2546** on the row; the two cuts' analysis (not on the row, see bug) and the library add (poster + embedding per item) add about 0.02: **spend about USD 0.28** of the cap 1.50; 2 credits |
| Cache | the digest client's `start` for the same two sources afterwards: both `cached`, `charge_usd` 0.0, `new: 0`, `est_usd` 0.0; no second video |
| Cleanup | video deleted, digests purged (13 + 11 files, 0 rows left), library items deleted with their originals, 0 objects left in the assets, media, vidup and digest buckets, usage / media / wallet / entitlement rows removed, Cognito user deleted |

**Two defects the check found (the video is NOT a good result):**

1. **BUG, fixed here (`engine/media_plan.py`, test added).** The cut step died with `ModuleNotFoundError: numpy`: `cut_finish` imported `engine.media_plan`, whose scene imports pull numpy in, and the launcher function has no engine layer (my tests ran with numpy). The workflow's Catch did what it was built to do (went on to the beats with the plan as it was) so the video was made, **but the two cut moments never reached it and the cost of the cuts was not stamped** (`c_vidup`, `vidup_ids` absent). The imports are now lazy; `test_the_cut_step_imports_nothing_that_needs_numpy...` runs the pure helpers with numpy and PIL blocked. **Needs a redeploy of the main stack (launcher) and a re-run of the cut part.** Because of it the two moment scenes of this video are a stock photo of an old carriage (the stock search for the moment's description) and a text card ("Crew climbing into capsule through hatch while news split-screen graph": the moment's description, drawn as a title because no clip existed), at the end.
2. **The producer did not use a single moment (this is not the bug).** The plan is a photo story: 9 of 10 photos, 3 galleries, a title, 2 silent holds, 29 to 25 words a beat, "Our Trip: From the Smokies to a Sunset Flight". Neither video appears in the story; the engine's rule added ONE moment of each (V10, best of the trip; V19, a speech moment of the talk) as silent beats of 8.9 s and 9.8 s AFTER the closing line ("The trip ended in the air ..."). Log: `added scenes for unused video clips: V10, V19`. So the story does not mix photos and moments, the talk is in a trip story only because the one-per-video rule forced it, and it sits after the end.

**Why, and the DATA I would change (no prompt change):** the photo story is made by a separate call (`curate.make_story`) that never sees the videos, and the director is then given its result as "THE STORY ... Use every photo of every moment, exactly as grouped" (the photo catalogue's own wording), with the video catalogue as a second block after it. The model followed the story it was handed. The data fix is the one the design always named (3.1, "the story accepts V entries"): give the story call the candidate moments as items of the same catalogue it already reads for photos (`V12: <seen>, <said>, video 1 at 02:31, 8 s`, with the video's gist as the header of its group), so the story it writes (chapters, order, what is left out) contains moments and the director receives them as `MOMENTS` of chapters like photos (the existing `photo N [single]` lines would read `video moment V12 [single]`). A source the story call leaves out (it already lists `unused`) then needs no forced moment: the forced insertion is only a net for a story that never saw the videos. Second data point: the quote's `capacity` should count moments (it says 2 clips fit). I did not change either.

What this check does NOT settle: whether the producer, once the story call sees the moments, chooses well; the sound of a speech moment in a finished video (the talk moment was never cut into it); the cut from a 16-minute original in the real worker (the cuts started and ended inside 11.7 s, the finish failed).

## 15. The story sees the moments (branch `story-sees-moments`, built, not deployed)

The live check (section 14) showed a photo story with no moment in it: the story call (`curate.make_story`) saw only the photos and the director followed the story it was handed. Now the person's videos are **items of the same catalogue** the story call reads, inside one budget, and the story's chapters may contain moments. Tests: `test_story_sees_moments_r251.py` (23), with the real QA digests, recorded story answers, no model. Spend USD 0.00.

**The item format** (generated lines, data only). Photos as before. Videos, after them:

```
Videos:
S1: video 1, 15 min 47 s; sound without speech; about: <the gist>; taken Sun 12 Apr 10:00 (12 moments listed)
  V4: Road passing between tall rock cliffs seen from a car; video 1 at 02:47, 7.7 s
  V13: <seen>; said: "<what is said>"; video 2 at 00:52, 9.8 s, people speak
Short clips:
  V3: <description>; said: "..."; 12 s clip
```
Long videos are groups `S<n>` under their gist (the language only when people speak); moments are `V<n>` items with where they are in the video; short clips (the R243 path) are single items. A video with a capture time says when it was taken and its moments carry that time plus their offset (`moment.taken`, from the library item, put on the understand entry by the launcher); undated videos are groups in the order attached. The story's answer gains the form `{"clips": ["V12"], "layout": "clip", "role", "note"}` (one id per moment, never mixed with photos); `unused` may name a whole video by its S number; the output records `clips`, `clips_seen`, `clips_unused`.

**Every edit to existing wording (nothing else changed; a test undoes exactly these and gets the old text back):**
1. story system prompt: "made from a person's OWN photos." -> "... OWN photos and videos."
2. "a numbered catalogue of their photos." -> "... of their photos and of the moments of their videos."
3. the JSON schema line gains the second moment form `{"clips": ["V12"], "layout": "clip", ...}`.
4. "Every photo appears in exactly one moment or in unused." gains "; a video moment is a moment of its own (`clips`, one id) and appears once or in unused, and a video none of whose moments you use is listed in unused by its S number."
5. the capacity sentence "can show about N photos." -> "can show about N seconds of pictures (a photo takes about 1 second, a video moment its own length)." (the generated number; the PACE line is computed for the photos on the time the moments leave them)
6. the user message: "(about N photos fit)" -> "(about N seconds of pictures fit)" plus the `Videos:` block.
7. director's story text (`photos_snippet`): "of their own photos" -> "of their own photos and videos" and a moment line `- video V12 [clip]: <note> [role]`.
8. director's clips block (`clips_snippet`), only for moments the story chose: header text "N of its moments follow" (was "N candidate moments follow (M were found)") and the plain clips title and closing ("Use EVERY clip once ...": the rule of today, applied to the chosen ones; the candidate-moments variant of section 2 is used only when the story did not choose them). **No new prompt rule.** A photos-only request produces byte-identical story prompts, user text, story and director text (golden fixture made on the base commit, 3 cases).

**One budget.** `clip_capacity.decide_pool` (new, used when the request has photos and videos): the story is SHOWN a pool of 1.3 x the length's picture seconds (the R241 story pool, now in seconds: a photo 1 s, a moment `clip_screen_seconds`); everything attached is shown when it fits; over the pool the clips take at most half of it (more when the photos need less), short clips by the clips' rule, a long video by its share (sqrt of its length, 2.5 oversampling no longer: the story is the chooser), and the photos are ranked down to `photo_pool` (at least 3). The story then decides inside **one** budget `max_used(minutes)` seconds; `reconcile` only trims when it comes back over: the lowest scored moments first (until the moments alone fit, keeping 3 s for photos), then the photos by the existing ranking to what is left. Numbers (T): 2 minutes, the real trip (12 moments) and talk (10): the 22 moments need 166 s of screen time against a pool of 132.6 s: 18 are shown, both videos among them, all 10 photos; with 90 photos the story is shown 11 moments and 66 photos. Answer room: `story_max_tokens(photos + moments)` (60 tokens an item as before: 32 items 4,500). The prompt for 10 photos and the 22 real moments with their gists is about 2,300 tokens. R243's fixed split (`decide`: 22 clips of 15 s + 75 photos in 30 s -> 2 clips and 13 photos) still applies to requests the story does not see (no photos, or the env switch `STORY_SEES_CLIPS=0`); with the story the same request is shown a pool of 33 s: 2 to 6 clips and the photos ranked to the rest, and the story picks.

**What the director gets.** `plan_handler`: the story's chosen items become the director's `video_assets` (flagged `chosen`, their video's gist header moved onto the first chosen moment), so the clips' own rule "each used once" applies to exactly what the story chose and a video the story left out is not forced back in (it counts as left out: `used.sources` / `left_out_line`). Log lines `STORY_POOL ...` and `STORY_CLIPS seen= chosen= unused= sources_chosen=`. If the story call gave no usable answer (fallback: the mechanical story of the photos) the videos were not seen: the whole pool reaches the director as candidates and the engine's rule applies as before, but a moment the rules had to add is marked `auto` and goes into the body (spread in the order the videos were attached), never after the closing line (T: before the last beat, in attach order). A moment the producer placed itself is never moved.

**The quote** (`quote_api.Facts.assets(estimate_moments=True)`, only where the server understands long videos): a library or declared video over 20 s counts as the moments its digest will have, **estimated from its length** with the digest's own formula (`2.5 x sqrt(minutes) + 2`, at least 3: 12 at 16 minutes, 29 at 2 hours, each 8 s, no speech assumed); the quote does not know what is cached. A long video counts once: it fits when at least one of its moments does (`clip_capacity.quote_capacity`), so the quote no longer says "2 clips fit" for a 16-minute film and a 10-minute talk (T). Without the digest the quote is exactly what it was.

**Not changed / known.** A request with videos only (no photos) has no story call: the director chooses from the candidate moments as in section 2 (the talk-summary case). Placing a dated video among dated photos relies on the video's capture time (library item `taken`); the CC0 test films have none, so on the live check they are groups in attach order. `enforce_days` keeps a moment next to its neighbours when it has no time. Unverified until a live run: that the model, now seeing the moments in the story catalogue, uses them well and leaves the unrelated talk out.

## 16. Second live check on QA (30 Nov 2026, 05:55 to 06:03 UTC, after the deploy of the story-sees-moments branch)

ONE video, no retry, throwaway user (deleted), `scripts/r251_live_rerun.py`. Same kind of inputs as section 14, now **dated**: the trip film (961.8 s) carries a capture time (container `creation_time` and the upload's `taken`: 2026-04-11 09:00; the library kept the TIME for the video: its moments are stamped 09:01 to 09:16), the ten photos carry EXIF dates (Smokies 11 April 10:05 to 15:00, Miami and the plane window 12 April; **the library keeps only the DATE of a photo**), the talk has none. Real look, 16:9, 1080p, 2 minutes, "Tell the story of this trip". Files in `docs/media/r251/`: `r251_rerun_contact_sheet.jpg` (15 frames, one per scene), `r251_rerun_phone.mp4` (480x270, 2.6 MB), `r251_rerun_plan.json` (the stored plan with the photo story), `r251_rerun_run.json`, `r251_rerun_story_input_reconstructed.txt`.

**Verdict: the story is much better, the video still fails three of the checks; the three causes are fixed in this branch (tests), not live-verified.**

| Check | Result |
|---|---|
| Story mixes trip photos and trip moments | **Yes**, and uses 8 moments of the trip film (log `STORY_CLIPS seen=14 chosen=8 unused=6 sources_chosen=1`; the first check used none). Chapters "Saturday 11 April" / "Sunday 12 April" (the days came from the photos' dates). Order: Smokies photos, then the flight and village moments, then the plane-window photo and the marina. The photo story text names the film's content. |
| The talk | **Left out by the story** ("a televised crew launch broadcast, whose link to the trip is unclear", its own words in the story). Not forced in. `used {photos 10, clips 1, total 12, sources 1, moments 4}`, `left_out_line` "Your video uses 11 of your 12 photos and videos, the ones that fit its length best." (true: 10 photos and the film; the talk is the one left out) |
| Phases as an app polls them | 2 s `understanding` 0 of 2 ("Watching your videos (0 of 2)"); 142 s 1 of 2; 175 s `PLOT_CREATION`; 215 s `ASSETS_CREATION` + `phase: cutting` 0 of **8** ("Cutting the best moments (0 of 8)") next to `making` (15 scenes); phase gone from 232 s; COMPLETE at 471 s |
| Wall time per phase | understand 165.5 s (8 polls: the trip took until then, the talk was ready at 142 s); merge 0.3 s; plan 44 s; cut 13.5 s; beats 69.5 s; timeline 3 s; render 163 s; finalize 7.5 s; total 466.8 s |
| Cost | `cost_usd` 0.2812 (digest 0.1247, script 0.0780, speech 0.0473, photos 0.0183, **c_vidup 0.0106 stamped**, intake 0.0001) + `c_render` 0.0627 = **USD 0.3439** on the row; with the library add and the cuts that were refused (not charged) about **USD 0.355** of the cap 1.00. 2 credits. Cache: both sources `cached`, `charge_usd` 0.0, no second video. Cleanup complete (0 objects left in the four buckets, rows and user removed, `lvd_job_rows_left` 0) |
| Do the cut moments play | **4 of 8 yes** (two aerials, the village panel, the wagon shed: as cards over a blur, their own sound under the narration); **4 of 8 no**: the clip pipeline's safety reading **refused** them (`moderation:violence`, `policy:unsure` twice, `transcript:moderation:violence` on the chatter of two visitors) on a calm family walk. `CUT_DONE cut=4 dropped=4`. Each dropped beat kept its narration over **stock footage or a stock photo of somebody else's** (an alpine chalet, a hiker with a red backpack, a broken bridge, a woman at a gate). The refusals also wrote 2 `safety` rows (strikes) against the account (the cleanup removed them): a false positive on a moment can mark a real account |
| Speech moments with their own sound | **No for the one speech moment shown**: V11 (a visitor says "there's an old horse coach back here", 8.9 s) was a narrated full-frame clip scene: "Then an old wagon shed gave us a glimpse of how people used to travel." is said over it (narration 0.44 to 4.27 s of its 6.5 s scene, the clip's sound ducked under it). Audio energy per scene is flat (-17 to -18 dB) so the clip sound is under the voice; **I could not listen**: this is read from the timeline (`clip_audio` set, words with times) and the captions. The R246 "nobody narrates over speech" rule only existed for boards, and it asked for the clip's audio key, which a moment only has after the cut |
| Order | The flight (filmed 09:04) and the village (09:09 to 09:12) came AFTER the afternoon photos. Cause: the library keeps only the date of a photo (`2026-04-11`), so a moment stamped `2026-04-11T09:04:00` sorted before no photo of that day, and the day-ordering put every dated item by string compare |
| What the story call was shown | Not logged (the answer is lost; the stored plan keeps only the story text and chapter titles: `r251_rerun_plan.json`). Reconstructed from the stored data: **it was shown no gist, length or sound for either video**: "S1: video 1, 0 s; silent; about: (unknown)". The header lived on each video's first moment only, and the pool (14 of 22 moments) had left both first moments out. It still wrote a sensible story from the moment lines alone |

**Fixes built on this branch (`story-sees-moments-live`; tests `test_story_rerun_fixes_r251.py`, 7; no prompt change):**
1. **Header kept** (`understand.chosen_view(flag=False)`, `plan_handler`): the pool shown to the story carries each video's header (length, sound, language, gist, capture time) on its first SHOWN moment. The fixed message is in the reconstruction file (B).
2. **Date precision** (`curate._clip_stamps`): with date-only photos the moments are stamped by day; within a day they stay where the story put them. With timed photos the clock decides as before.
3. **Speech over a full-frame clip** (`media_plan.settle`, `media_slot.sound_mode`): a speech moment shown as a `clip` scene is split like on a board: the narration moves to a still of its first frame in the beat before, the moment plays alone for its length. A moment counts as having sound from the digest (`audio` and `moment`), not only after the cut.
4. **A refused cut** (`media_plan.drop_moment`): a narrated beat whose moment was refused now shows the person's nearest photo (the narration stays); stock footage only when the plan shows no photo at all.

**Not changed, to decide:** (a) the clip safety verdict refuses benign moments of a family walk; the digest already screened the whole source (9 frames) and the cut is only a drop, so a refused MOMENT should not write a strike (`vidup_analyse._strike` for `rec.moment`): not done, it is a safety policy; (b) the story JSON is not logged: one `STORY_JSON` log line (chapter ids only, no text) would make the next check judge the story exactly; (c) the quote in this run said `fits_all: true, clips_fit: 2`: with the new counting that means both videos fit (a long video counts once, one moment of each) and all 10 photos: consistent with what happened (the story used the film and left the talk out by its own choice). The ETA said 503 to 821 s against a real 467 s.

## 17. Refused moments, the story as ids, why the film was cards (branch `moments-refusals`, built, not deployed, USD 0)

### 17.1 The four refusals of the second live check: what exactly decided
From the vidup analysis function's log lines of 05:59:09 to 05:59:16 (the records are deleted; the log keeps the stage, the reason and the cost parts, no scores, no words):

| # | Clip log line | Stage and check | Which moment (read from cost parts, the digest's snippets and the dropped beats) |
|---|---|---|---|
| 1 | `rejected reason=moderation:violence stage=moderation cost 0.000352` (compute only) | the FREE image moderation of the cut's contact sheet: `media_policy.moderation` refuses when the provider flags it OR **any category score is at or above 0.2** (`MODERATION_MAX_SCORE`, "stricter than the provider's own flagged", written for assets the company reuses). Which of the two fired is not in the log | a moment with people walking, speech (V7, V9, V10 or V12) |
| 2 | `reason=policy:unsure stage=verdict` | the vision reading (`vision_policy.verdict`): `ok` only with `policy: none` AND `sure: true`; "none but not sure" is `policy:unsure`: refused, no strike | speech moment |
| 3 | `reason=transcript:moderation:violence stage=sound` (vision + stt cost) | the provider's TEXT moderation of the cut's transcript, same 0.2 score rule | a speech moment; **the digest's own check of the whole transcript had passed every snippet** (the word screen finds nothing in the 15 digest snippets either: `safety.screen` on all of them is None) |
| 4 | `reason=policy:unsure stage=verdict` | as 2 | speech moment |

All four refused moments are moments where people speak (V7 "Aunt Becky raised his children", V9 "We're all hovering", V10 "pennies, quarters, dimes", V12 "in case we have to hurry"); the four kept ones are two aerials, a village panel and one speech moment. The two refusals that wrote strikes (`SAFETY_STRIKE category=other_harm`) were #1 and #3: any `moderation:*` or `transcript:*` refusal was `strike=True`. **They were not correct for this footage** (a calm family walk in a museum village, a CC0 film): the cause is the rule, not the content. How the same checks treat ordinary phone clips: identically, but those uploads are judged BEFORE the person's own video is cut, once, as a whole short clip; R243's 23 clips were synthetic test patterns (no people, no speech, no sound but a tone) and R246's real clips (NASA speech, street music) passed, so no earlier run exercised the 0.2 score rule on real people talking. A moment is read differently only in this: it is a fragment (8 to 11 s: a contact sheet of a few frames, a few words of chatter).

### 17.2 The rules now (moments only; ordinary clip uploads are byte-for-byte unchanged and tested so)
A moment is cut from a video whose whole-source safety screen PASSED in the digest (a moment can only exist for a `ready` digest), so:
* **(a)** `policy:unsure` on a cut does NOT refuse it. Event `MOMENT_UNSURE_ALLOWED clip= source= start= stage=verdict category=` (the model's category word, no content).
* **(b)** a CONFIRMED visual verdict (`policy:<category>`, sure and confirmed by the second reading) still drops the moment.
* **(c)** image: the provider's own `flagged` refuses (`media_policy.moderation(max_score=None)`), not the 0.2 score; the score goes to the log. Words: judged as the create flow judges the person's prompt: the word screen (`safety.screen`) and the model check (`intake.check`, safety scope); the provider's text-score rule is not applied to a moment's chatter.
* **(d)** a refused moment writes **no strike** unless its category is zero-tolerance in the policy: `minors_sexual`, `violence_instructions`, `private_targeting` (`safety.CATEGORIES`, severity ZERO) and the provider's own `sexual/minors`; those strike exactly as before. One refused cut never marks the whole video's hash.
* Every refusal: `MOMENT_REFUSED clip= source= start= stage=moderation|verdict|sound category= [score=] strike=True|False`: ids, stage, category, score; no frame, no word, no path (T: no content in the line).
Tests: `test_moment_refusals_r251.py` (20): each rule above, six verdict categories (three strike, three do not), the provider score rule (0.25 refuses an asset, not a moment, and reaches the log), word screen and model block, and the unchanged ordinary-clip cases (unsure refuses, a confirmed verdict strikes and marks the file, a flagged picture strikes, the score rule on text).

### 17.3 STORY_JSON and the story in the plan
`curate.story_ids(story)`: chapters (title, moments as `{p: photo ids, c: clip ids, l: layout, r: role}`), `unused` with reasons, `clips_seen` and `clips_unused` with reasons. No note, no caption, no free text (T). One log line `STORY_JSON {...}` in the plan step and the same object as `plan["story_ids"]` in the stored plan (`plan_r1.json`), so the next check can judge the story exactly.

### 17.4 Why the film's moments were small cards with black bars
Not the story's `layout: clip` and not `photo_frame`: the placement rule of the clips (`vidup.placement_rule`, R186): a picture that would be enlarged more than 1.5 x to fill the frame is shown at its own size in a card, never blown up. The test film was assembled at **854x480** (2.25 x for a 1080p frame): a card by the rule; the black pillar bars INSIDE the card are in the file (the Cades Cove part of the film is 4:3 and was letterboxed into the 16:9 file when assembled). A sharp landscape moment (1280x720 and up) is `fill`, full frame; a portrait one is `fit` (whole, over a blurred copy): tested for 3840x2160, 1920x1080, 1280x720, 1080x1920, 854x480, 640x360, and the story's layout plays no part. Real phone footage is 1080p or 4K and fills. For the next live check the film should be re-assembled at 1280x720 (the original footage is 720p for the airport parts; the valley part is 320x240 at the source, so it will still be a card, which is the rule working).

### 17.5 The four fixes of the second check, together with these (T)
Header kept in the pool, date precision, speech over a full-frame clip, a refused cut keeps the narration over the person's nearest photo: their 7 tests and the new ones pass together in one run (see the hand-back for counts).

## 18. Third live check (QA, 30 Nov 2026, tip 315148ca)

One real video, throwaway user, 16:9, 1080p, 2 minutes, prompt "Tell the story of this trip", no retry. Material: a 1280x720 re-assembled CC0 trip film (no baked bars, dated 11-12 April), the 10-minute NASA talk, 10 public-domain travel photos with EXIF dates. Artifacts: `docs/media/r251/r251_run3_{contact_sheet.jpg,phone.mp4,plan.json,run.json}`; script `scripts/r251_live_run3.py`.

Result: **PASS on every item that could be exercised; one item (speech moment) was not exercisable**, see 18.3.

### 18.1 Bar, item by item
| Item | Result | Evidence |
|---|---|---|
| No stock substitutes | pass | the three clip beats are the person's own moments (V2 taxiway, V5 aerial, V10 shark); no `clip_query` in any beat; ART_DIRECTION real 1.0 |
| Moments full frame | pass | all three `fit: fill` (1280x720 into 1080p, 1.5 x or less); 19 frames looked at, no cards, no bars |
| Speech moment alone with its own sound | not exercised | the trip film has no speech (digest `has_speech` false); none of the chosen moments speaks. The rule stays covered by unit tests only |
| Order sensible in the day | pass | 11 April forest photos, then the journey moments (airport, from above, then the aquarium shark), then 12 April harbor photos and the sunset window; moments carry a time of day, photos a date only, so within a day the order is the story's |
| Talk left out or used sensibly | pass | left out (6 moments shown, none chosen), story reason "off-topic" |
| Zero strikes | pass | SafetyTable rows for the user before cleanup: 0; no SAFETY_STRIKE, no MOMENT_REFUSED lines; CUT_DONE cut=3 dropped=0 |
| MOMENT_* events as designed | pass | none were due: no refusals. STORY_POOL / STORY_CLIPS (seen=18 chosen=3) / STORY_JSON present, `plan["story_ids"]` stored |
| Story judged from story_ids | pass | three chapters: Into the Smokies (photos), Getting There and Beneath the Surface (V2, V5, V10), Harbor and Home (photos); P7 unused as duplicate |
| used/left_out line true | pass | "Your video uses 10 of your 12 photos and videos": 9 photos + 1 source used; the duplicate photo and the talk left out |
| Costs and times | pass | see 18.2 |

### 18.2 Costs and times
Total spend USD 0.2987 (cap 1.00): row cost_usd 0.2459 (c_digest 0.0905, c_script 0.0712, c_speech 0.0578, c_render 0.0528, c_photos 0.0185, c_vidup 0.0077, c_intake 0.0001) plus the second digest-cache proof and the talk. Digest of both sources 132 s (7 polls), cut of 3 moments 21 s (CUT_DONE cut=3 dropped=0), plan finished at 202 s, render done at 371 s; video 121 s, 1920x1080, 95 MB. Cleanup complete (video, library items, digests purged, usage rows, Cognito user deleted; SafetyTable 0).

### 18.3 Not shown by this check
A speech moment (someone talking inside the person's video) was not in the material, so "narration before it, the moment alone with its own sound" was not seen live this time; it is tested with the fixture only. A later check would need a source with speech in the picked moment.
