# One flow, three live checks and the small server items (R254, 30 Nov 2026)

**Status: LIVE CHECKS DONE on QA (30 Nov, 07:28 to 07:52 UTC, after the deploy of `d2d93e72`); FIXES BUILT, NOT DEPLOYED** (branch `one-flow-verify`, from `d2d93e72`). Spend **USD 0.702** of the task cap 1.50 (case 1 0.191, case 2 0.200, case 3 0.312; no retry, one video per case, nothing in parallel). Labels: **R** read in code, **T** proved by a test, **M** measured live, **U** unverified. Nobody could LISTEN to a video here: every "plays with its own sound" below is proved from the timeline (the clip's audio file on the scene, the word times, the scene's audio level), not by ear.

## 1. Verdicts

### Case 1: the owner's case (real look, 9:16, 1 minute): 12 clips + 30 dated photos, "Tell the story of our trip" - PASS, with four things to know

| Bar item | Verdict | Evidence |
|---|---|---|
| The story mixes clips and photos in a sensible order | **PASS** (thin) | 16 scenes: 4 chapters of photos (Smokies, coast and wetlands, Mount Rainier, Zion and Arches) with 2 clips in the middle ("then we flew on, watching the ground slip away", "a playful break with the fish"). Only **2 of the 12 clips** reached the video (see 3.3); the clips are not placed by when they were filmed (see 3.1, fixed server-side, not yet seen live) |
| Own clips above V9 work | **PASS** | the video uses **V12**; the plan has two own-clip scenes and no stock clip. 12 clips, all `ready` in 25.5 s (4 uploads at a time) |
| A speech clip plays ALONE with its own sound; the narration comes before it | **PASS (from numbers)** | V1 = the 13 s clip of an airport announcement. Scene 5 (23.40-27.36 s) shows it under the narration "Then we flew on, watching the ground slip away below us." (words end at 27.06 s); scene 6 (27.36-40.39 s) plays the whole clip: `clip_audio` set, `silent` true, **no word** in the window, mean level -12.9 dB against -16 to -21 dB on the narrated scenes. Its transcript (22 words) was heard by the clip path (`audio_state speech`). Four clips had speech (V1, V4, V5, V9); only V1 was shown to the story |
| No stock substitutes | **PASS** | no `clip_query` scene; both clip scenes are `user_clip` |
| Nothing forced after the closing line | **PASS** | the last beat is the closing photo with the closing line (72.06 s) and a 3.8 s outro; no added scene for an unused clip; plan warnings list no insertion |
| `left_out_line` true | **PASS** | `used {photos 30, clips 2, total 42}`, `left_out 10` (the 10 clips), line "Your video uses 32 of your 42 photos and videos, the ones that fit its length best." |
| Zero strikes | **PASS** | safety rows 0 |
| Cost and time | USD **0.191** (expected 0.35); COMPLETE **197 s** after Create (clips 25.5 s and photos 5.3 s before); the quote said 249-418 s |

Things to know: the video is **75.9 s for 60 s asked** (the plan said "estimated 75 s, cut 2 sentences to 70 s", then the 13 s whole-clip beat and the outro); the narration says "Eleven days, four landscapes" for photos that span six days (model text, not data); the quote's `capacity` said **25 photos and 3 clips** (leave 14 out) while the video used **30 photos and 2 clips** (left out 10); the clips were 1280x720 (CC0 footage), three of them 9:16 crops of it, so the 9:16 "own phone clip" look of real 4K portrait footage is still **U**.

### Case 2: cartoon (fox + owl), 16:9, 1 minute: one 10-minute library video + 8 photos, "Cartoon friends watch my trip videos on a big screen and comment" - PASS on five of six, the speech item NOT EXERCISED

| Bar item | Verdict | Evidence |
|---|---|---|
| Moments of the long video play on the board screen, not cut to the first seconds | **PASS** | 4 moments of the 10-minute film at **80.0, 199.3, 262.4 and 590.2 s** (V1, V3, V4, V10; digest 10 moments, 1 source, `UNDERSTAND_DONE moments=10`, `CUT_DONE cut=4`), shown inside the big screen next to fox and owl |
| Photos on the board | **PASS** | 5 of 8 on the screen (P1, P3, P7, P8, P4); P2, P5, P6 "left out for the length asked" |
| A speech moment keeps its own sound with nobody talking over it | **NOT EXERCISED (and why, 3.2)** | the digest says "no speech": the 34 s announcement inside the film (159-193 s) was missed by the speech gate. Seen in other checks: case 3 (real look, long video) and R246 (cartoon, a short clip with speech). Not seen: cartoon + speech moment of a long video |
| Characters comment before/after | **PASS** | a fox/owl exchange on every scene ("Very deep, Fox! Now we fly.", "The town looks tiny! And look, planes on the runway, zoom!"); the clip scenes carry the clip's ambient sound under them (-13 to -16 dB) |
| No canned lines read aloud | **PASS** | all 10 lines are about the shown photo or clip |
| Order sensible | **PASS** | three photos of the forest and the meadow, the canyon, then four moments (coast, town, planes, the tank), the harbour photo last |
| Cost and time | USD **0.200** (expected 0.40), digest USD 0.0131 (no transcription), COMPLETE **239 s** after Create (understanding 74 s, cut of 4 moments 12 s); 61.0 s for 60 asked; line "6 of your 9" (5 photos + the film) is true |

### Case 3: videos only (real look, 16:9, 2 minutes): the 10-minute NASA Crew-2 coverage, no photos, "Summarize this broadcast" - PASS

| Bar item | Verdict | Evidence |
|---|---|---|
| Many moments of the one source, in time order | **PASS** | **9 of 10 moments** at 0.0, 20.5, 42.5, 99.0, 166.4, 228.8, 353.3, 439.2 and 483.6 s (V1-V6, V8-V10), strictly increasing; `used {sources 1, moments 9}`; no story call (videos only), the director chose from the candidates |
| Each speech moment with its own sound | **PASS (from numbers)** | 9 silent beats of 5.8 to 11.6 s with `clip_audio` and **no word inside**; mean level -14.6 to -21.6 dB. All 10 moments have `speech: true` in the digest (587 s of 600 s transcribed) |
| Narration links them and is not over speech | **PASS** | 9 narration beats of 2.8 to 8.1 s, each **ends 0.3 to 0.8 s before** its moment starts (e.g. the last word at 5.07 s, the clip at 5.38 s); the text follows the digest ("Four astronauts are going to the space station", "Partnerships come up again and again", "The countdown is proceeding nominally"); one sentence that copied the clip's description was removed by the engine's guard; 3 explainer scenes (definition, steps, checklist) |
| A sensible summary | **PASS** | title "Reused Crew Dragon: Inside a Crewed Launch Broadcast"; the order is the broadcast's own (crew introduced, reuse of the capsule, partnerships, future missions, suit-up, countdown); closing line "Watch the full broadcast if you want the launch itself." |
| Cost and time | USD **0.312** (expected 0.40): `c_digest` **0.0743** (expected about 0.07), `c_research` 0.0290, `c_script` 0.0489, `c_speech` 0.0415, `c_vidup` 0.0242 (9 cuts), `c_render` 0.0935; COMPLETE **675 s** after Create (understanding **375 s**, plan 37 s, cut 25 s, beats 6 s, render 216 s); the quote said 443-703 s. 142 s for 120 s asked (+18 %) |

## 2. What was run

Throwaway Max user per case (Cognito, created and deleted by `scripts/r254_live_cases.py`; derived from `r251_live_run3.py` and `r243_live_one_flow.py`), the customer HTTP path only, ONE `generate` request per case, no retry. Cleanup after each (all read back): video deleted, clip records and files through the API, library items and originals, digest purged (1 digest, 11 files), uploads and generation prefixes swept (0 left), usage rows, wallet, entitlements, safety rows, Cognito user. QA only.

| | Case 1 | Case 2 | Case 3 |
|---|---|---|---|
| Request | real, 9:16, 1 min, 1080p, 12 clips (4 with speech, 2 ambient, 6 mute; `use_audio` as the app sets it) through the clip path + 30 photos with EXIF dates through `POST /uploads` | cartoon, cast fox + owl, 16:9, 1 min, 1080p, ONE 600 s library video (raw-video upload, 177 MB) + 8 photos in My media | real, 16:9, 2 min, 1080p, ONE 600 s library video (73 MB), no photos |
| Video id | `12e07a15` | `69b1ebae` | `1e01d6c8` |
| Planner | v3 | v3 | v3 |
| Credits | 1 | 1 | 2 |
| Cost USD (`cost_usd` + `c_render`) | 0.1610 + 0.0301 = **0.1912** | 0.1251 + 0.0745 = **0.1996** | 0.2180 + 0.0935 = **0.3115** |
| Of which | c_script 0.0919, c_vidup 0.0285 (12 clips), c_speech 0.0218, c_photos 0.0187 | c_script 0.0449, c_speech 0.0426, c_photos 0.0147, c_digest 0.0131, c_vidup 0.0097 | c_script 0.0489, c_digest 0.0743, c_speech 0.0415, c_research 0.0290, c_vidup 0.0242 |
| Wall time after Create | 197 s | 239 s | 675 s |
| Video | 75.9 s, 1080x1920 | 61.0 s | 142.0 s |

**Total USD 0.702 (cap 1.50).** No `c_stt` outside `c_vidup` / `c_digest`.

Artifacts (force-added): `docs/media/r254/case{1,2,3}_contact_sheet.jpg` (24 frames each, 147 / 264 / 189 KB), `case{1,2,3}_phone.mp4` (1.4 / 1.4 / 2.0 MB), `case*_plan.json`, `case*_timeline.json`, `case*_scenes.json` (per scene: clip, `clip_audio`, word window, level), `case*_run.json` (every status polled, state-machine times, CloudWatch lines, cost split, cleanup), `case{2,3}_digest.json` (the digest the planner read). Review helper: `scripts/r254_review.py`. **I looked at 24 frames of each video** (the contact sheets) and the plans beat by beat.

### Material and licences (nothing of the owner's)

* **Trip film** (cases 1 and 2): 1280x720 re-assembly of CC0 stock from the Internet Archive collection "Public Domain CC0 Air Travel Stock Video Footage" (`PublicDomainCc0AirTravelStockVideoFootage`: Liftoff at Charleston Airport, Flight between Charleston and Miami, Landing at Miami International, summer 2013) and "Aquarium Stock Video (Charleston, SC, USA, 2013)" (`aquarium-stock-video`); both items carry the CC0 1.0 `licenseurl`. The 34 s public-address announcement in it is the speech of clips V1 and V4 and of the missed stretch in case 2.
* **Talk** (case 3): NASA/SpaceX Crew-2 launch coverage, Internet Archive `Crew-2_NASA_SpaceX_Launch`, file `NASA_SpaceX_Crew2_Launch_Part2_1468337.mp4` (the 720p original, minutes 30 to 40, re-encoded at 720p), CC0 1.0 (NASA work).
* **Speech clips V5 and V9**: Wikimedia Commons, "The Seven Days of Leave No Trace" Day 7 (`Be Considerate of Others`, Flickr id 11571149015) and Day 2 (`Dispose of Waste Properly`, 11484884576), National Park Service, licence "Public domain". **Portrait clip** V10: NPS "Grand Canyon Nat Park - S Rim Mather Point 041 (b-roll)" (6146174256), public domain. Three clips (V8, V10, V11) are 9:16 centre crops of 1280x720 material.
* **Photos** (30 in case 1, 8 of them in case 2): Wikimedia Commons, all "CC0" or "Public domain": Great Smoky Mountains (7: Cabin at Tipton Place; Sarah Stierch Oct 2023; vertical camera view; Mountain Stream; Road in GSMNP; two PD NPS photos), Miami (Marina and skyline at night; Miami skyline with rain shafts), Sunset view from an airplane window, Mount Rainier (6 NPS photos: avalanche lilies, hikers viewing wildflowers, lupine, wildflowers, from Pinnacle Peak, from Spray Park), Everglades (EVER1503, EVER1646, EVER3302, anhingas path), Olympic OLYM2074, Zion Canyon Overlook Trail, Arches NP (8 photos, HCP, 10 Nov 2022, CC0). Exact titles and pages: `docs/media/r251` source lists and the `File:` titles above. EXIF dates (11 to 16 April 2026) were written by us.
* Downloads stayed in `/private/tmp/r254src` (about 530 MB, deleted at the end); free disk never went below 9 GB.

## 3. What the checks showed

### 3.1 A phone clip carries no capture time (FIXED here, not deployed, not seen live)

The story's catalogue lists a photo with "taken Sun 12 Apr 14:32" and a long video's moments with their time, but a **short clip** ("V3: <description>; 12 s clip") with none. The apps' clip path (the video-upload API) never stored one, so in case 1 the airport clip (filmed 11 April 09:10 in the container) was placed after the 12 April photos: the story cannot place the owner's phone clips among dated photos. Fix (data shown to the model, no prompt rule): the slot request accepts an optional `taken` (`YYYY-MM-DDTHH:MM:SS`; an app can send the clip's creation date), the analysis worker keeps the container's own creation time as `created_tag` (the slot's value wins; a phone's unset clock, QuickTime's 1904 epoch and anything not a date are dropped, never refused), the planner asset gets `taken`, and the catalogue prints it the way a photo's is printed ("12 s clip, taken Sat 11 Apr 09:10"); `clip_stamp` uses it so the day rules that keep a moment next to its day's photos apply to clips too. **T** (`test_video_upload.py::test_a_clip_keeps_when_it_was_filmed...`, `test_one_flow_verify_r254.py`). Whether Android and iOS cut clips keep the container time is **U**; they can send `taken` (client work, additive: older apps send nothing and nothing changes).

### 3.2 The speech gate missed clear speech in noise (NOT changed; a decision)

Case 2's digest said "A silent video" because `lv/speech_gate.analyse` answered `no_voice` / `no_pitched_runs` for the whole 292 s of audio of the film. The announcement (a public-address voice in a noisy cabin; Whisper-tiny transcribes it cleanly, and the clip path heard it in V1 and V4) has a noise floor of -32 dB, so only 4 % of the frames count as active and none holds a pitch: voiced 0.2 to 0.4 s of 13 s, no pitched run. Clean speech (V5, V9, the NASA talk) passes. I tried a second test on the same audio (speech-band envelope modulation, dynamic range, activity): it does **not** separate this speech from the engine run-up in the same film (0 to 6 s and 72 to 84 s), from the music loop or from the running-water fixtures (all five look alike on those numbers), so a numeric loosening would re-open the water failure R247 closed. Options for the lead: (a) accept (noisy speech in a long video is not transcribed; cost 0); (b) probe: when the gate says no but the audio has activity, transcribe a few 30 s windows (about USD 0.003 each) and decide on the words; (c) knob `DIGEST_SPEECH_MIN_RUN_S` does not help (the runs are 0). Not changed: a gate change needs real footage with noisy speech from several sources.

### 3.3 Short clips: the story sees 3 of 12 (a design decision, nothing is broken)

`STORY_POOL items=12 clips_shown=3 of 12 photos=30 pool_s=66.3 total_s=51.0 clip_need_s=105.1`: with 30 photos the clips may take about half of the pool, so the capacity rule (first, last, near-duplicates out, the rest thinned evenly; blind to speech) decides which 3 clips the story can choose from; it chose 2. The three speech clips in the middle (V4, V5, V9) never had a chance. That is what S0 designed; the owner's "the producer cherry-picks" holds only inside the pool. Options: widen the pool for clips, rank by speech or score, or let the story see all clips as one-line items (about 60 tokens each) and apply the seconds budget after it chose. A rule change, not a data fix: not done.

### 3.4 Smaller

* **Length**: 75.9 s for 60 s (+26 %, case 1) and 142 s for 120 s (+18 %, case 3), 61 s for 60 (case 2). The two overruns are the ones with whole-clip speech beats; the plan's own length estimate (75 s) was kept after "cut to 70 s". Credits follow the asked length.
* **Quote capacity vs the real video** (case 1): quote 25 photos + 3 clips, real 30 + 2. The quote uses the strict budget (`decide`); the story is shown the 1.3 x pool and collages pack 4 to 6 photos in one beat. An estimate, not a bug; not changed.
* **`c_research` USD 0.029** (13 % of the cost) on "Summarize this broadcast": the web research agent ran for a request that has only the person's own video. Probably wanted for the three explainer scenes; whether a videos-only summary should skip it is a product call.
* **Digest time**: 375 s for the 10-minute talk (R251 measured 164 s, R247 164 s); the quote's high end (703 s) covered the 675 s total. Not investigated (the state machine polled 15 times; Transcribe queueing is the likely part).
* The ETA of the quote was right for cases 1 and 3 (within the range) and 1.6 to 2.7 times too long for case 2 (no speech: digest 74 s); item 5.2 below makes it honest once the digest is cached, not for a no-speech film.

## 4. The server items (part C), all additive, all with tests

| # | Item | Result |
|---|---|---|
| 1 | `expire-orphan-uploads` 2 days -> 7 | **NOT changed, on purpose.** The published privacy policy (`frontend/src/data/legal/privacy.ts`, table "Uploads that were never used": "Deleted automatically within 2 days"), `docs/PHOTOS.md`, `docs/DECK_TO_VIDEO.md` and `docs/LEGAL_DRAFT_NOTES.md` all say 2 days: raising the rule would make the policy false. A guard test (`test_the_unused_uploads_rule_and_the_privacy_policy_say_the_same_number_of_days`) fails when only one side moves. To get 7: the owner approves the policy sentence, the legal notes and the apps' `STALE_MILLIS` together, then the rule. |
| 2 | digest `estimate` says `cached` per source; the quote's ETA uses it | `lv_digest_api.estimate`: a source may name `library_item_id` / `upload_id` (resolved like `start`, own only, a refusal is that source's status, a `duration_s` hint keeps it estimable); each result has `cached` (a ready digest that has not expired, the same test `claim` uses) and `charge_usd` (0 when cached), the total has `charge_usd`. `quote_api.digest_cached` asks for the request's long library sources (at most 20, never raises, `None` when the digest is off or the service is down) and `pricing.eta(cached_flags=)` reads each source as cached or not (the old reading assumed the SHORTEST were cached); `attachments.cached_sources` is added when known. **T** (5 tests). Cost of the quote: one more Lambda invoke when a library video over 20 s is attached and the digest is on (the digest resolves each item through the launcher, as `start` does). The price (credits) does not move. |
| 3 | quote `issues[]` all of them; `capacity` respects the plan cap | `plans.violations()` yields every limit the request breaks in the gate's order (length, resolution, video upload, items in total); `check_create` raises the first (unchanged); the quote returns all, a released app reads `issues[0]`. `pricing.capacity(max_items=)`: photos and videos never exceed `limits.max_total` (clips first); new `plan_cap` and `limited_by` ("plan" / "length" / null); `suggested_minutes` is null when the plan cap is the limit (a longer video does not lift it). **T**. One existing assertion of the exact `capacity` dict gained the two keys. |
| 4 | `can_upgrade` false on QA | **Intended, not a stage setting.** `common/plans.PURCHASES_LIVE = False` is a code constant ("phase 2 flips this"), the same on QA and prod, and every answer reads it (`library` reads `LIBRARY_CAN_UPGRADE=0` from its stack). There are no store products yet, so "See plans" cannot be followed. To see the button on QA it needs a per-stage switch (an SSM knob read next to `PURCHASES_LIVE`) when the store products exist; not built, nothing here depends on it. |

## 5. Tests

| Run (recorded) | Result |
|---|---|
| `r254-fixes-unit`, `r254-fixes-neighbours` | 195 passed (the new file, quote, quote CDK, digest API/client/core, plans, S0, capabilities) |
| `r254-fixes-clip-time` | 167 passed (new file, video upload, video upload engine, clip-led planning, curate) |
| `r254-fixes-engine-neighbours` | 164 passed (digest moments, quote, digest API/client, quote and digest-stack CDK) |
| `r254-fixes-s0-own-media` | 116 passed (S0, own media only, plans, video-upload CDK) |
| `r254-fixes-neighbours-2` (one process with ten files) | 7 failed, 352 passed: the **same 7 failures occur on the base `d2d93e72` in the same order** (the known order-dependent plan-step tests; each file passes alone); recorded as it ran, the suites above are the clean runs |
| `r254-live-case-1/2/3` | manual records with the real spend (see the ledger) |

New tests: `backend/tests/test_one_flow_verify_r254.py` (14), one added to `test_video_upload.py`. No test calls a model or the network.

## 6. What to deploy, and what needs a decision

**Deploy (the lead):**
1. **Main stack** (launcher / quote, engine plan step, `common`): quote (all issues, plan cap in `capacity`, `cached_sources`), `common/plans.py`, `pricing.py`, `vidup.py`, `engine/curate.py`.
2. **Video-upload stack** (`videomk-qa-vidup`): `vidup_api` (optional `taken`), `vidup_analyse` (`created_tag`).
3. **Digest stack** (`videomk-qa-lvd`): `lv_digest_api` (`estimate` with `cached`), `lv/digest_store`.
Order: 3 before 1 is not required (an older digest answers `estimate` without `cached`: every source then reads as not cached, the old behaviour). Nothing is breaking: every change is additive.
No paid re-check was run for these fixes (budget left USD 0.80; the cases above were on the deployed code). To see 3.1 live: a 1-minute run of case 1 again after the deploy and with the clips' times set (about USD 0.2, ask first).

**Decisions:** 3.2 (what to do about noisy speech in the digest gate), 3.3 (how many short clips the story sees, and whether speech counts), 3.4 (research on a videos-only summary; the length overrun with whole-clip speech beats). Item 4.1 needs the owner (privacy text). **Owner action: none for the checks.** The apps could send `taken` with each clip (Android, iOS, web: client work) so the story can place phone clips by date.
