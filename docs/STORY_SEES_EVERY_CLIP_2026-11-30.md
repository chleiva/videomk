# The story sees every clip, a story the length can narrate, own sound counted, no needless research, the true span (R256, 30 Nov 2026)

**Status: BUILT, NOT DEPLOYED** (branch `story-sees-every-clip`, from the merged tip `65c533ce`). Backend only, deterministic, no model call, no AWS write: **spend USD 0.00**. Labels: **R** read in code, **T** proved by a test here, **E** estimate, **U** unverified until a live run.
Inputs: `docs/ONE_FLOW_LIVE_VERIFICATION_2026-11-30.md` (R254: finding 3.3 and the length overruns), `docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md` sections 15 to 18, `docs/ONE_FLOW_S0_2026-11-30.md`, `docs/LOST_PHOTOS_AND_LENGTH_FAILURE_2026-11-30.md` (R255).
Owner (30 Nov 2026): Create is ONE flow, ONE video from any mix of photos and videos, "the producer decides what to combine"; his real case is many short phone videos plus many photos of a family trip.

Rules in this change, in one sentence each (data shown to the model and code; **no new prompt rule**):

1. The story is shown EVERY short clip as a one-line item; the seconds budget is applied after it chose, trimming the lowest-value items first.
2. The story is told how many moments the length can narrate, and `reconcile` merges or trims the surplus so the script stage starts from a story it can tell.
3. The seconds a speech clip plays alone are counted before the script is written (the narration words shrink by that time) and capped at a share of the video.
4. No research decision and no web agent where research cannot help.
5. The true span of the trip is data for the story and the writer; a wrong stated duration is repaired.

## 1. Item 1: the story sees every clip

### What was wrong (R254 finding 3.3, **R**)
`clip_capacity.decide_pool` cut the clips by position (first, last, near-duplicates out, the rest thinned evenly, blind to speech): with 30 photos and 12 clips the story saw 3 and used 2 (T: the old rule on the owner's shape gives 5 or fewer, `test_the_story_is_shown_all_12_clips...`).

### What it does now
* `clip_capacity.story_view(assets, STORY_CLIP_TOKENS=8000)`: **every** short clip and every moment (the moments of a long video already came through the digest's own 20,000-token budget, shared by sqrt of length) are shown, in the order given, while their one-line items fit 8,000 prompt tokens. Item format is the existing one (`curate.clip_catalogue_text`): `V4: <what is seen>; said: "<snippet>"; 7 s clip, taken Sat 11 Apr 11:10`.
* Over the token budget: the lowest `clip_value` go first; the first and the last item stay; ties: the later one goes. **Never by position alone.**
* `decide_pool` still returns the photo pool from the same clip-budget arithmetic as before (the clips' share of the pool is only used for the PHOTOS: `photo_pool`), so the photos keep their pool logic; the clips are no longer cut by it.
* The seconds budget is applied AFTER the story chose: `curate.reconcile` -> `trim_clips` removes the lowest-value video moments until the video items fit the picture seconds (keeping 3 s for photos), then the own-sound cap (item 3), then the photos by the existing ranking.

### Numbers (tokens for the one-line items; **T**, the line text is measured with `clip_catalogue_text`)
| Clips | Tokens, no speech | Tokens, a third with speech | Shown |
|---|---|---|---|
| 12 (the R254 shape, 4 with speech) | 275 | 370 | 12 (was 3) |
| 22 | 840 | 1,040 | 22 |
| 100 | 3,840 | 4,770 | 100 |
| 300 | 8,000 (capped) | 8,000 (capped) | about 195 (no speech) / 126 (speech): the lowest-value clips are left out |
About 45 tokens a clip; the extra input cost is about USD 0.003 for 22 clips and at most about USD 0.025 at the cap (**E**, Sonnet-class input price; a cap, not an expectation). The story's answer room already counts every item once (`story_items`); it stays within the existing 32,000-token ceiling.

### How value is decided for a short clip (`clip_capacity.clip_value`, deterministic)
A moment of a long video is worth its digest score (unchanged). A SHORT clip has no score: base 0.5; **+0.25** when people speak in it (four words or more); **+0.10** for a real description; a clip under 3 s **-0.15**; 4 to 15 s **+0.05**; a small picture (short side under 480 px) **-0.10**; the later of two near-identical descriptions (word overlap 0.7 or more with an earlier clip) **-0.30**. Quality signals from the clip analysis that reach the plan step today are exactly these (description, speech, size, length); the analysis keeps no sharpness score.

### Clips only (no photos, no story call)
`clip_capacity.choose` (used by `decide`, so by the director's candidate list) now picks which clips fit by value, not by even spread: first and last first (when both fit), then the most valuable, ties spread out, each only when it still fits, and the own-sound cap applies. When all the remaining clips are worth the same (the old synthetic tests, identical clips) the old even spread applies unchanged (T: 22 clips of 15 s in 30 s still give V1, V8, V15, V22). On the owner's shape (12 clips, 1 minute, no photos) the candidates are V1, V2, V3, V4, V5, V8, V12: the voices (V4, V5), the first and the last; the 2.2 s flash and the later clip over the cap are out.

### Consistency of the chosen clips with everything after the story (T, `test_the_plan_step_with_the_story_seeing_all_clips...`)
* The director is given exactly what the story chose (`chosen_view`, each flagged `chosen`): each is **required** (used once), a clip the story left out is not forced back in.
* **Order rules:** `settle_clip_order` no longer moves a clip the STORY chose (it decided where it goes, by the clock when the clip is dated); only clips the rules had to add are placed by the rules. Before, a chosen short clip in the last third was moved forward in attach order (R243's live check noted it).
* **Capacity:** when the story gives no usable answer (the videos were not seen), the director's candidates are no longer "the pool" (which is now every clip) but the engine's own rule `clip_capacity.decide(...)` (the same arithmetic as for a request with no photos), so a fallback cannot make every clip required (T).
* **`left_out_line`:** `accounting` counts every ready clip attached (they are all seen now): 12 clips + 6 photos, 3 clips used: "Your video uses 9 of your 18 photos and videos, the ones that fit its length best." (T).

## 2. Item 2: many moments in a short video

### What the story was told about capacity (R)
`Video length: 1 minutes (about 51 photos fit).` (photos only) or `(about 102 seconds of pictures fit)` (with videos); the system prompt "can show about N photos" and a PACE line (seconds per photo). **Nothing bounded the number of moments**: the prompt asks for 2 to 8 chapters and "a collage of 3 to 9", and the writer is told "the number of beats follows the number of moments" with `at least N beats of roughly 20 words each` (a floor of 20 that said "20 words each" to 17 moments sharing 90).

### The deterministic bound (`plan.moment_capacity`, same arithmetic as the word budget)
n x (12 words / rate + 0.95 s lead-in and tail) <= the speaking time (the length minus the 6 s opening and ending frame minus the own sound). 12 words is the photo-beat rule's own floor ("12 to 20 words"); the writer's own floor stays 6.

| Length | Photo capacity | Moments it can narrate | Words at that count | Words each | (for comparison: words if the story makes 17 / 30 / 50 moments) |
|---|---|---|---|---|---|
| 1 min | 51 | **9** | 109 | 12.1 | 90 / 60 (floor) / 60 |
| 2 min | 102 | **19** | 230 | 12.1 | 234 / 205 / 159 |
| 3 min | 153 | **29** | 351 | 12.1 | 378 / 349 / 303 |
| 5 min | 255 | **49** | 593 | 12.1 | 657 / 637 / 591 |
84 photos for each (the owner's morning: 84 photos). At 1 minute the story can use 51 of the 84 (as today) in at most 9 moments of about 5.7 photos.

### What changes
* **Data in the existing capacity line**, only when the items could make more moments than the length can narrate (otherwise the line is exactly what it was):
  * photos only, before `Video length: 1 minutes (about 51 photos fit).` after `Video length: 1 minutes (about 51 photos fit, in at most 9 moments).`
  * with videos, before `(about 102 seconds of pictures fit).` after `(about 102 seconds of pictures fit, in at most 19 moments; clips with speech play whole with their own sound, at most about 48 seconds of them).` (the second clause only when some shown clip has speech).
  * the three photos-only golden cases of R251: dated12 (1 min, 12 photos) `... (about 12 photos fit, in at most 9 moments).`; undated8 (30 s) `... (about 8 photos fit, in at most 4 moments).`; many (2 min, 40 photos) `... (about 40 photos fit, in at most 19 moments).` Everything else in those prompts is byte-identical (the golden test undoes the clause and compares the old golden exactly).
* **`curate.bound_moments`** (called by `reconcile` after `enforce_days`, so on the final moments): while the narrated moments exceed the limit, (1) **merge** the neighbouring photo moments of the same chapter and the same day with the smallest total (at most 9 photos; opening, closing and climax last, then the later pair) - the photos of the trimmed moment join the neighbouring gallery or collage rather than vanish; (2) only when no pair can join (a neighbour is full, or they are on different days: a moment never mixes days) **and** the story is more than 15 % over the limit (`DROP_TOLERANCE`), the least valuable moment is left out (the smallest photo moment, or the lowest-value clip moment; the first and the last never go) and its photos land in `unused`. The 15 % tolerance exists because the existing 500-photo test (100 moments of 5 photos for a limit of 99 in 10 minutes) must keep all 500 photos. A speech clip is not a narrated moment: it is not counted, but its seconds shrink the limit (`moment_capacity(silent_s=...)`).
* The mechanical story (no usable answer) makes bigger collages (up to 9) when 6 per moment would exceed the limit: 84 photos, 1 minute: 9 moments, 51 photos (T).
* The writer's length line now says `of roughly {words // narrated beats} words each` when there is a story of moments (it said `roughly 20` for 17 moments sharing 90): 9 moments: `about 109 ... of roughly 12 words each`; 17 moments: `about 90 ... of roughly 6 words each`. With no pictures of the person's it is the old number (T).
* Logs: `STORY_MOMENTS_BOUND {"merged":..,"dropped":..,"before":..,"after":..,"limit":..}` and the same object under `plan["story_ids"]["moments_bound"]` (counts only).
* The R255 shape (17 moments of a minute, 84 photos): 17 + the forgotten photos' chapter = 18 narrated before; 9 after (T). The script stage starts at 109 words for 9 moments instead of 90 for 17.

## 3. Item 3: whole-clip speech counted before the script is written

### The cause (R)
A clip or moment with speech plays alone for its whole length (up to 20 s, `clip_screen_seconds`; `ensure_video_clips` lengthens its silent hold). `plan.expected_words` (the narration budget) subtracted the frame and the 0.95 s lead-in and tail of EVERY beat, but not the seconds the voices play: the writer was asked for the whole video in words. `fit_script` then counted the holds (it runs after `ensure_video_clips`) but could only cut narration down to its floors, so it stopped at about 70 s for 60 s asked (R254 case 1), and in case 3 the 9 moments (79.5 s) sat on top of a budget for 120 s.

### What changed
* `plan.expected_words(minutes, slots, language, silent_s, silent_beats)`: the speaking time is the length minus the frame minus **the own-sound seconds** minus 0.95 s for each NARRATED beat only (a silent speech beat has no lead-in or tail). With 0 and 0 (photos only, every video before R256) the number is exactly what it was. `length_problem`, `long_problem`, `length_problems` (the repair rounds), the R255 `shed_narration` target and the writer's `length_snippet` all take it.
* `clip_capacity.own_sound(assets, minutes, has_photos)` -> (seconds, beats): the short clips with speech and the moments the story **chose** (flagged) play whole; candidate moments nobody chose yet (a request with no photos) count at what they are expected to use (all their speech seconds, never above the cap). Never above the cap.
* **The cap on own sound** (`clip_capacity.own_sound_cap_s`, **40 %** of the video's seconds with photos - a trip told over its pictures; **55 %** with videos only - the footage is the content: the summary of a broadcast is mostly its own voices): 1 minute with photos 24 s; 2 minutes of videos only 66 s. Applied (a) by `reconcile` to the story's choice (lowest-value speech item first), (b) by `choose`/`decide` to the SHORT clips offered (they are each used once), (c) by `media_plan.cap_own_sound` to the FINISHED plan (the moments of a long video are offered 2.5 x, so the producer's choice is what is capped: the lowest-value silent speech beats go, never the last speech moment of a video, never the first or last beat, never a short clip; the narrated still of the moment's first frame stays). The sound switch: with "Use the sound of my videos" off the planner assets carry no `speech`, so nothing here applies (T: `own_sound` is 0 for assets without speech). A voice is never cut inside a word.
* **Trimming a speech moment to its pause-snapped core: not possible at plan time, said honestly.** The digest keeps no word times in its document (only `what_is_said` snippets), the short-clip record keeps only the transcript, and the digest's windows were already put on pauses (`lv.digest.plan_windows`, R213/R231). So a speech item is kept whole or left out; it is never cut mid-word. To trim to a core the digest would have to store the pause offsets of each moment (a digest-stack change, not done).

### The three R254 fixtures (T, `test_the_three_r254_fixtures_finish_within_10_percent...`, arithmetic on the real plan JSONs in `docs/media/r254`)
Estimated finished length = frame + own sound + 0.95 s per narrated beat + words / 2.4. "x1.05": the writer lands 5 % over the words it is asked.
| Fixture | Asked | Own sound | Words asked before -> after | Estimated before | Estimated after (x1.05) |
|---|---|---|---|---|---|
| case 1: 1 min, 30 photos + 12 clips, V1 announcement 13.03 s (16 beats) | 60 s | 13.03 s, 1 beat | 93 -> 64 | 73 s (+22 %; the live video was 75.9 s) | **59.9 s (61.3 s)** |
| case 2: cartoon, long library video + photos | 60 s | none | 106 -> 106 | 59.7 s | 59.7 s (61.9 s): unchanged |
| case 3: 2 min, one 10-minute broadcast, 9 moments of 5.8 to 11.6 s = 79.5 s | 120 s | 79.5 s -> capped 66 s (2 moments left out: 64.2 s, 7 beats) | 260 -> about 120 | about 199 s (the live video was 142 s: the writer wrote 160 words) | **about 120 s (122 s)** |

## 4. Item 4: research on personal videos

### Why it still ran (R)
`director._direct_v3` called `researcher.decide` (a small model call that returns "web" or "encyclopedia") for **every** request that had a search key, then the web agent for "web". R184 only guarded the *escalation on thin notes* (`and not own`); the *first decision* was never guarded. The decision goes to "web" when the small model says so or when the request holds a recency cue (`_RECENT` includes any year such as 2026) or a practical cue (`_PRACTICAL`: "best time to visit", "visa", "price"...). A personal story about a 2026 trip therefore ran the agent (c_research 0.022 on the 84-photo own-media-only video, 0.029 on the "summarize this broadcast" of the person's own video).

### The rule now (`researcher.skip_reason`, deterministic, before any call)
* `own_media_only` true: **never** research (no decision call, no agent).
* The person attached their own photos or videos and the request asks for **no facts about a topic** (`_ASKS_FACTS`: explain, history of, facts about, how does/to, what is, compare, guide to, tips, statistics ... and the Spanish equivalents; or any `_PRACTICAL` cue): **never**. "Tell the story of our trip", "Our trip to Switzerland in 2026", "Summarize this broadcast": the person's pictures and words (the digest) are the source.
* A topic video that shows a few of the person's photos ("Explain how a Ferris wheel works, with my clip") keeps research exactly as before. A request with no own media is untouched.
* Skipped: `info["research_skipped"]` = `own_media_only` or `personal_story`, log `RESEARCH_SKIPPED reason=`, and `web_provider`/`ask_tools` are dropped (also for the staged per-section research of a long video). The encyclopedia notes (free; the "add real facts about a named place only from the grounding notes" rule) still run. The rule leans to skipping: "why"/"por qué" and "what was" are not fact cues.

## 5. Item 5: "eleven days" for six days of photos

* **Data:** `curate.capture_span(photos, clips)` = first and last capture date, calendar days, days with something (photos AND videos' dates; trusted only when at least half the items are dated). The story's existing line `About the photos: taken 11 Apr 2026 to 16 Apr 2026 (6 days, 6 with photos)` was already there for photos; with videos it counts their dates and says `(6 days, 6 with photos or videos)`. The script writer did not have it (it had the story text, in which the story model can write "eleven days"): `photos_snippet` now carries one data line `WHEN (from the dates of the person's own photos and videos): 11 Apr 2026 to 16 Apr 2026, 6 days in all (6 with something).` when the span is 2 or more days (the only change to a photos-only story snippet: that line).
* **Guard:** `curate.duration_claims(text, span)` finds statements of how long the trip lasted that contradict the span (digits and words 2 to 31, days, nights, weeks, English and Spanish; only claims that read as the trip's duration - at the start of a sentence, after over/in/across/for/spent/during, followed by of/in/a comma/trip/journey; "after three days of rain" is a part and is never flagged; consistent = the span, one fewer (nights), one more, or the days with something; weeks within a few days). `stages.sheet_problems` names the beat with a message in the existing repair format (`narration says "Eleven days" but the dates ... span 6 days (11 Apr to 16 Apr, 6 with something): say 6 days, or do not state how long it lasted`), so the existing patch rounds rewrite it; whatever the rounds leave is corrected by `fix_duration_claims` (the true number in the same style: "Eleven days, four landscapes." -> "Six days, four landscapes."; "an 11-day" -> "a 6-day"; "once días" -> "seis días"), logged `V3_DURATION_FIXED`. Nothing changes when there is no contradiction (a photos-only prompt without a mismatch is byte-identical apart from the WHEN line).

## 6. Every edit to an existing generated line or number (nothing else was reworded)
1. Story user line, capacity: `(about N photos fit)` -> `(about N photos fit, in at most M moments)` only when the items could exceed M; `(about N seconds of pictures fit)` -> `... fit, in at most M moments[; clips with speech play whole with their own sound, at most about X seconds of them])`.
2. Story user line, summary: `(D days, K with photos)` -> `(D days, K with photos or videos)` and the span includes the videos' dates, only when videos are in the catalogue.
3. Writer's length line: `of roughly {max(20, words // beats)} words each` -> `of roughly {max(6, words // narrated beats)} words each` when there is a story of moments (it was `roughly 20` for 17 moments sharing 90 words); the words and beats numbers shrink with the own sound (item 3).
4. Writer's photo block: one added data line `WHEN (...)` (item 5).
5. Cap messages only appear in plan warnings: `own sound: moment V1 left out (the person's own sound may take 66 s of this video)`.
No system-prompt rule was added, removed or reworded (the story system prompt is byte-identical to R251's; the golden test proves it).

## 7. Behaviour changes that older tests asserted (updated, listed)
* R251 pool tests: the 2-minute trip and talk now show all 22 moments to the story (was 18), 90 photos still ranked to their pool; the 22 short clips + 75 photos in 30 s case shows all 22 clips (was 2 to 6); the story-fallback director gets `decide(...)`'s candidates (was "the pool").
* R251 golden (photos only): the capacity line gained the clause above (undo it and the old golden is identical).
* R243 `test_a_clip_with_speech...`: 4 clips of 12 s of speech in 30 s: one clip kept (own-sound cap 16.5 s) instead of two (24 s of voices in a 25.5 s video with no room left to narrate).

## 8. Tests (no model call, no network)
New `backend/tests/test_story_sees_every_clip_r256.py` (47 tests): every item above, with the R254 plan JSONs (`docs/media/r254/case{1,2,3}_plan.json`), the real QA digests (`docs/fixtures/digest_live/talk.json`), the R255 17-moment shape and the owner's 12-clip shape. Recorded runs (`test-evidence/`, by `r256-builder`): `r256-new-tests` 47 passed; `r256-story-neighbours-2` (story, digest, S0, R254, refusals suites with the new file) 225 passed; `r256-video-upload-engine-alone` 24 passed; `r256-engine-neighbours` (curate, many photos, photos, length, researcher, v3 prompts, schemas, small, director, R255) 581 passed; `r256-clip-led-media-quality` (clip-led, own media, media any look, quality) 435 passed; `r256-plan-step-engine-e2e` 74 passed, 1 skipped; `r256-v3-treatment-known-failures-on-base` 2 failed, 69 passed (the same two fail on base `65c533ce`); `r256-known-failures-equal-on-base` (manual: the long-run and order-dependent failures are identical on base). Two earlier records of the same labels stay in the ledger as they ran: `r256-story-neighbours` (2 failed: the plan-step tests after `test_video_upload_engine` in one process, order dependent on base too: the R251 plan-step tests fail the same way) and the first treatment run.
Changed older tests (section 7): `test_story_sees_moments_r251.py` (golden clause, pool numbers, fallback candidates), `test_one_flow_s0.py` (one assertion).

## 9. What to deploy
Main backend stack only (the engine's Plan step Lambda and what it bundles: `engine/` (`curate`, `clip_capacity`, `plan`, `media_plan`, `researcher`, `v3/stages`, `v3/director`, `v3/prompts`, `handlers/plan_handler`)). Nothing in `common/`, the launcher, the quote, the digest, vidup or CDK changed; no knob, no new resource, no app change. Every change is additive or deterministic; set `STORY_SEES_CLIPS=0` (existing switch) to get the R243 capacity rule for requests with photos and clips.

## 10. Live check proposed (after the lead's deploy; NOT run; cap USD 1.00)
ONE video reproducing the owner's shape with CC0 material (the R254 sources, `scripts/r254_live_cases.py`): 16 short clips of 6 to 20 s (at least 5 with speech: the NASA/NPS speech clips V5/V9 of R254 plus the airport announcement), 60 dated photos (EXIF dates over 6 days, the R254 set), real look, 9:16, 1080p, **2 minutes**, prompt "Tell the story of our trip", throwaway Max user, one `generate`, no retry. Expected cost about USD 0.40 (R254 case 1 was 0.19 for 1 minute and 12 clips + 30 photos; 2 minutes, 16 clips and 60 photos about double), cap 1.00, stop at the cap.
Bar: (1) `STORY_POOL` says `clips_shown=16 of 16` and `STORY_CLIPS seen=16`; the story uses a sensible number including speech clips, within the own-sound cap (48 s); (2) finished length within +10 % of 120 s (R254: +18 % to +26 %); (3) `c_research` absent and `RESEARCH_SKIPPED reason=personal_story` in the log; (4) no invented duration (the narration says "six days" or nothing; `V3_DURATION_FIXED` visible if it was needed); (5) no failure, no `V3_AUTO_RETRY`, `STORY_MOMENTS_BOUND` visible if the story had to lose moments; (6) cost and time recorded; (7) `used.moments`/`left_out_line` true. Judged from the plan, `story_ids` and the timeline as in R254 (nobody can listen: sound is proved from the scene's audio level and word times).

## 11. Unverified (**U**) and not done
* Which clips and how many the model picks when it sees all 16 to 22; whether the 40 % own-sound cap and the 9-moments-a-minute bound read well to a viewer (they are constants: `OWN_SOUND_SHARE_*`, `MOMENT_WORDS`, `DROP_TOLERANCE`).
* The language of the moment bound is English (the story stage does not know the video's language yet); other languages speak more or fewer words a second, so the bound is a little off for them (the script budget itself is language-aware).
* Speech moments are kept whole or left out: no pause-snapped trim (needs pause offsets in the digest document, see item 3).
* The quote's `capacity` still uses the R251 `quote_capacity` (it does not know the story sees every clip); it is an estimate and was not changed.

## 12. Live check on QA (30 Nov 2026, 09:26 to 09:32 UTC, after the deploy of c8176a0d at 09:18Z)

ONE video, no retry, throwaway Max user (deleted), `scripts/r256_live_check.py` (R254's script, only the CloudWatch patterns differ). Real look, 9:16, 1080p, 2 minutes, "Tell the story of our trip". Material (all CC0 or public domain, nothing of the owner's): **16 clips** of 6 to 12 s with the container creation time set over 11 to 16 April (10 cut from the CC0 trip film `trip720.mp4`, four of them 9:16 crops; 6 from the NPS "Seven Days of Leave No Trace" videos, Wikimedia Commons, public domain, with a narrator speaking) and **60 photos** (Wikimedia Commons, CC0 / public domain: Smokies, Olympic, Everglades, Zion, Arches, Grand Canyon, Rainier, Bryce) with EXIF dates 11 to 16 April written by us. Files: `docs/media/r256/r256_live_{contact_sheet.jpg,phone.mp4,plan.json,plan_r1.json,timeline.json,scenes.json,run.json}`. I looked at 18 frames (the contact sheet) and the plan beat by beat.

| # | Bar item | Verdict | Evidence |
|---|---|---|---|
| 1a | The story was shown all the clips | **PASS** | 15 of the 16 became ready (c03, an NPS speech clip, was refused by the clip path's free image moderation with a strike, see below); `STORY_POOL items=15 clips_shown=15 of 15 ... clip_tokens=1033 own_sound_cap_s=48.0`, `STORY_CLIPS seen=15` |
| 1b | It uses a sensible number including speech ones | **FAIL (visibility fixed, selection not)** | `chosen=2`: V1 (the first clip) and V12 (an NPS narrator, 10 s, plays alone with its own sound); the other 13 are `unused` ("surplus" 11, "off-topic" 3: V11, V13, V14); 52 of the 60 photos were used. Six clips had speech (c05, c07, c09, c11, c13, c16); one was used. The model treated the clips as surplus because 60 photos need about 60 of the 102 picture seconds and the 15 clips alone need 118 s |
| 2 | Finished length within +10 % | **PASS** | 121.0 s for 120 asked (+0.8 %); R254: +18 % to +26 %. Own sound: 10 s of the 48 s cap |
| 3 | No research cost | **PASS** | `RESEARCH_SKIPPED reason=personal_story`; no `c_research` on the row |
| 4 | No invented durations | **PASS** | title "Six Days Across the American West"; the narration says "Six days" twice; no `V3_DURATION_FIXED` was needed |
| 5 | No failure, no auto retry | **PASS** | COMPLETE; no `V3_AUTO_RETRY`; no `V3_LENGTH_SHED` |
| 6 | Moment bound visible if the story lost moments | **PASS (not needed)** | the story had 18 moments for a limit of 19: no `STORY_MOMENTS_BOUND` line, as designed |
| 7 | `used` / `left_out_line` true | **PASS** | `used {photos 52, clips 2, total 75}`, "Your video uses 54 of your 75 photos and videos": 60 photos + the 15 ready clips; 8 photos unused by the story, 52 shown |
| 8 | Cost and time | **PASS** | USD **0.2457** (`cost_usd` 0.1921 incl. c_script 0.0886, c_photos 0.0335, c_speech 0.0367, c_vidup 0.0332, c_intake 0.0001; `c_render` 0.0536); 2 credits; COMPLETE **284 s** after Create (plan 79 s, render 188 s; the quote said 298 to 491 s); clips ready in 25.9 s; spend of the task USD 0.2457 of the cap 1.00 |

Sound of the speech clip (from numbers, nobody listened): beat 13 narrates "Then we hiked a canyon trail together." over a still of V12's first frame (ends 83.7 s), beat 14 plays V12 alone for 10.0 s (84.75 to 94.75 s) with `clip_audio` set, no narration, mean level -13.8 dB against -17 to -19 dB on the narrated scenes. 9:16: the 16:9 clips are shown whole over a blurred copy; the vertical ones fill.

Other findings:
* **A benign clip was refused with a strike.** c03 (NPS, a ranger's narration over hikers, 10 s) was `rejected` at the clip analysis `stage=moderation` (the free image moderation, the R251 17.1 score rule `MODERATION_MAX_SCORE` 0.2) and wrote one `SAFETY_STRIKE category=other_harm` against the account (the cleanup removed the row). R251 changed this rule for MOMENTS only; ordinary clip uploads are unchanged by design. Also logged: `SAFETY_STATE_UNAVAILABLE` with a traceback in `common/safety._flags` right after the strike (the account state could not be read for that user).
* The quote said `capacity photos_fit 47, clips_fit 6, would_leave_out 22`; the video used 52 photos and 2 clips (the quote still uses the R251 `quote_capacity`).

**Deterministic fix for 1b, described and not built:** the capacity line tells the story only the total ("about 102 seconds of pictures fit"), so the model fills it with photos first. Tell it the share videos can take, as DATA in the same line, from the arithmetic that already exists (`MIXED_CLIP_SHARE` 0.5 of the video's seconds, more when the photos need less): "...fit, of which up to about 51 seconds can be video clips", and have `reconcile` keep at least that many seconds of the story's chosen clips when the story used fewer than the share and clips were left out as "surplus" (take the highest-value unused ones, by `clip_value`, with speech ones first within the own-sound cap). That keeps the story the chooser and stops photos from crowding out every clip.

## 13. Clips get their share, own-clip moderation, the safety-state traceback, the quote (branch `clips-get-their-share`, built, NOT deployed, USD 0, no live run)

Lead's decisions after the live check (section 12). Everything model-free; recorded story of the live check (`docs/media/r256/r256_live_*.json`) replayed.

### 13.1 Clips get their share (the owner's case: a mix, not a photo slideshow with two clips)
* **The share** (`clip_capacity.clip_share_s`): of the picture seconds (85 % of the length) the videos may take at most half, more when the photos need less (`total - photo_need`), never more than the clips need. 15 clips + 60 photos at 2 minutes: **51 s** (of 102).
* **Wording edit (the only one):** the story's capacity line, only when clips are present: `(about 102 seconds of pictures fit` becomes `(about 102 seconds of pictures fit, of which up to about 51 seconds can be video clips, in at most 19 moments; clips with speech play whole with their own sound, at most about 48 seconds of them).` (the moments and own-sound clauses are R256's, unchanged). A photos-only line is exactly what it was.
* **`curate.top_up_clips`** (called by `reconcile` before the seconds trim): when the story used fewer clip seconds than the share, the clips it left out as **"surplus"** come back, each as a moment of its own, until the clips reach the share: speech ones first (within the own-sound cap, counting what the story already chose), each group by `clip_value`, a clip only when it still fits the share. **Never** a clip the story called off-topic, a duplicate, blurry or anything but "surplus" (and a clip it did not mention at all is left alone: this keeps the older tests and the story the chooser). **Placement:** by capture time when the story's photos and the clip are dated (right after the last moment taken before it; `enforce_days` then keeps the clock order), else spread evenly through the story in the order the clips were attached (never first, never after the closing). **The length holds:** the existing photo ranking then trims the photos to the seconds that are left (lowest value first), and the moment bound and the own-sound cap run after it as before. A count `clips_topped_up` goes on the story (and `story_ids`).
* **Numbers (T):**

| Shape | Share | The story chose | After the share | Picture seconds |
|---|---|---|---|---|
| live: 15 clips (118 s of them), 60 photos, 2 min | 51 s | 2 clips (V1, V12; 52 photos) | **5 clips** (V1, V4, V6, V8, V12: 48.1 s, 42.1 s of voices of the 48 s cap), 52 photos, the 3 added are the most valuable "surplus" ones with speech; V11, V13, V14 (off-topic) stay out; placed on their days (V4 on 12 April, V6 and V8 on 13 April) | 100.1 of 102 |
| 22 clips (139 s), 75 photos, 1 min | 25.5 s | 2 clips, 22 left as surplus | 4 clips (25.0 s), 26 photos, 9 moments | 51 of 51 |
| 22 clips, 75 photos, 2 min | 51 s | 2 clips | 7 clips (49.0 s), 53 photos, 19 moments | 102 of 102 |
| 22 clips, 75 photos, 5 min | 139 s (all) | 2 clips | 22 clips (139 s), 75 photos, 40 moments | 214 of 255 |

### 13.2 The person's OWN clips are moderated like moments (R251's rules, now for every upload)
The live check refused a ranger's narration over hikers at `stage=moderation` (the provider's category score at 0.2) and wrote a strike. `vidup_analyse._decide_and_keep` now judges every own clip as it judged a moment. The final table (one test per row: `test_own_clip_moderation_r256.py`, plus the updated `test_video_upload.py`, `test_media_videos_raw.py`, `test_moment_refusals_r251.py`):

| Check | Before (own clip) | After |
|---|---|---|
| image moderation, provider `flagged` | refused, **strike**, file marked bad | refused, file marked bad; **strike only for a zero-tolerance category** (`minors_sexual`, `violence_instructions`, `private_targeting`, the provider's `sexual/minors`) |
| image moderation, a score of 0.2 or more but NOT flagged | refused, **strike**, file marked bad | **allowed**; `CLIP_MODERATION_SCORE clip= score= category= allowed=True` in the log |
| image moderation unavailable | refused (fails closed), no strike | unchanged |
| vision verdict `policy:<category>` CONFIRMED (sure and confirmed by the second reading) | refused, strike, file marked bad | **unchanged** (kept exactly, `common/vision_policy.py` untouched) |
| vision verdict `policy:unsure` | refused, no strike | **allowed** (the provider did not flag the picture); `CLIP_UNSURE_ALLOWED clip= stage=verdict category=` |
| vision verdict unreadable / check failed | refused, no strike | unchanged (fails closed) |
| transcript, word screen | refused, **strike** | refused; strike only for a zero-tolerance category |
| transcript, the create flow's model check | refused, **strike** | refused; strike only for a zero-tolerance category |
| transcript, the provider's text score rule | refused, **strike** | **not asked** (the words are judged as the person's own prompt); its outage no longer drops the sound |
Every refusal logs `CLIP_REFUSED clip= stage= category= [score=] strike=` (ids, stage, category, score; no frame, no word, no path). The 0.2 score rule stays for everything the company reuses (`media_policy.moderation` default) and for the library's own ingest (`moderate_image`, My media). Moments keep their `MOMENT_*` events and behave exactly as in R251. **Deploy: the video-upload stack** (`videomk-qa-vidup`, the analysis function; `common/` is bundled with it).

### 13.3 `SAFETY_STATE_UNAVAILABLE` with an AccessDenied traceback after a strike
Root cause (read in the CloudWatch trace of the live check): `safety.record_block` calls `account_state`, which reads the account's row `safety:<user>` of the **flags** table (staff hold, cleared-at). The analysis function's role could read that table only for the key `ops:switches`, so DynamoDB answered AccessDenied; the code is built to treat that as "fine" (never blocks anybody), so the only effect was the traceback and no hold check after a strike. Fix: `vidup_stack.py` gives the analysis role `dynamodb:GetItem` on the flags table for the leading key `safety:*` only (read only; the API function already had the row). Test: the synthesized template (`test_video_upload_cdk.py`). **Deploy: the video-upload stack (CDK, an IAM change).**

### 13.4 The quote's `capacity` is the Plan step's arithmetic
`clip_capacity.story_capacity` (used by `pricing.capacity` for photos together with short clips): everything when it fits (and the own sound is within its cap), else the clips take their share (`clip_share_s`, the most valuable that fit it, speech inside the cap) and the photos what is left (at least 3). `quote_capacity` (long videos) uses the same share. Photos only and clips only are unchanged. The live shape, before: `photos_fit 47, clips_fit 6, would_leave_out 22` (the video used 52 photos and 2 clips); now `photos_fit 51, clips_fit 6, would_leave_out 18` and the plan step used 52 photos and 5 clips (within one photo and the story's own choice of clips). 22 clips + 75 photos: 1 minute 4 clips and 26 photos, 2 minutes 7 and 52, 5 minutes everything (22 and 75) (T, equal to the replayed plan steps above to within one photo). **Deploy: the main stack** (quote Lambda and the engine's Plan step).

### 13.5 Tests and what to deploy
New: `test_clips_get_their_share_r256.py` (10), `test_own_clip_moderation_r256.py` (16), one added to `test_video_upload_cdk.py`. Updated on purpose: `test_video_upload.py` (the unsure / provider-score rows, the fake models answer for `moderate_image_moment`), `test_media_videos_raw.py` (the fixture and the unsure row), `test_moment_refusals_r251.py` (three "ordinary clip" rows), `test_story_sees_moments_r251.py` (the capacity line), `test_pricing_r248.py` (an assertion that had not followed R254's two keys: it failed on base too).
Deploy: (1) **main stack** (engine Plan step, quote); (2) **video-upload stack `videomk-qa-vidup`** (analysis function code for the moderation rules, and the IAM change of 13.3). No knob, no app change.
Not changed: a clip the story simply did not mention is not brought back; the quote's clip count can differ from the plan step by a clip or two because the story chooses which (the numbers are an estimate, as before).

## 14. Second live check on QA (30 Nov 2026, 10:23 to 10:29 UTC, after the deploy of 2835fe82: main 10:16Z, vidup, lvd 10:18Z)

ONE video (f6e629d4), no retry, throwaway Max user (deleted), `scripts/r256_live_check.py` (+ the live ETA read at every poll), the same CC0 material as section 12 (16 clips sent, 15 ready: 5 of them with speech; 60 dated photos; real look, 9:16, 1080p, 2 minutes, "Tell the story of our trip"). Files: `docs/media/r256/r256b_live_{contact_sheet.jpg,phone.mp4,plan.json,plan_r1.json,timeline.json,scenes.json,run.json}`. I looked at 18 frames and the plan beat by beat. Plus ONE extra clip analysis (no video) described under item 3.

| # | Bar item | Verdict | Evidence |
|---|---|---|---|
| 1 | A sensible MIX of photos and clips, speech ones within the own-sound cap | **PASS** | `STORY_POOL clips_shown=15 of 15 ... clip_tokens=1053 own_sound_cap_s=48.0`, `STORY_CLIPS seen=15 chosen=5` (the first check: 2): V1 (opening, plane window), V4, V6, V12 (NPS narrator, each plays alone with its own sound: 12.0, 12.0, 10.0 s = 34 s of the 48 s cap) and V7 (ambient, narrated); 53 photos; the clips are spread through the days (3 s, 30 s, 60 s, 72 s, 92 s). Not separable: how many of the 5 the story chose and how many `top_up_clips` added (the count is on the story but not in `STORY_CLIPS` or `story_ids`: see the small fix below). `STORY_MOMENTS_BOUND {"merged":7,"before":20,"after":13,"limit":13}`: the story proposed 20 moments, 13 can be narrated |
| 2 | Length within +10 % | **PASS** | 121.0 s for 120 asked (+0.8 %); 165 words |
| 3a | Zero strikes, no `SAFETY_STATE_UNAVAILABLE` | **PASS (but the new branches were not exercised)** | safety rows 0; none of the lines `CLIP_REFUSED`, `CLIP_MODERATION_SCORE`, `CLIP_UNSURE_ALLOWED`, `SAFETY_STRIKE`, `SAFETY_STATE_UNAVAILABLE` appeared: no clip triggered a score of 0.2 or an unsure reading this time, and with no strike the fixed IAM read (`account_state` after a strike) did not run either. Those paths are proved by unit tests and the template only |
| 3b | No benign clip refused | **FAIL (a stale mark, deterministic)** | the same c03 (NPS ranger narration, 12 s) was refused again: `VIDUP_DONE status=rejected reason=known_bad_hash stage=hash`, no model called. The file's hash was marked bad by the FIRST live check (the retired 0.2 score rule); the bad-hash table is global and permanent, so the deployed fix does not reach it. The same footage cut 0.3 s later (another hash), analysed alone on a throwaway user (one clip analysis, USD 0.003, no video): **ready**, `audio_state speech`, zero strikes, no refusal line |
| 4 | Quote capacity close to what the plan used | **PASS** | quote `photos_fit 51, clips_fit 6, would_leave_out 18` (before the fix: 47 / 6 / 22); the plan used 53 photos and 5 clips ("58 of your 75") |
| 5 | No research | **PASS** | `RESEARCH_SKIPPED reason=personal_story`; no `c_research` |
| 6 | No invented duration | **PASS** | title "Six Days Through America's National Parks", narration "Six days", "Day one", "On the fourteenth", "On the fifteenth" (true dates of the photos); no `V3_DURATION_FIXED` |
| 7 | No failure, no auto retry | **PASS** | COMPLETE; no `V3_AUTO_RETRY`, no `V3_LENGTH_SHED` |
| 8 | Cost and time | **PASS** | USD **0.3022** (`cost_usd` 0.2202: c_script 0.1211, c_photos 0.0335, c_speech 0.0313, c_vidup 0.0343, c_intake 0.0001; `c_render` 0.0820) + 0.0029 for the extra clip analysis = about USD 0.305 of the cap 1.00; 2 credits; COMPLETE 330 s after Create (state machine 321.5 s: plan 78 s, render about 240 s); clips ready in 24 s |

**The live `eta` (R259), read at every poll** (the quote said low 216 / expected 278 / high 494 s; the run took 326 s from Create):

| t (s) | status | `eta.line` | left, expected (low-high) s | really left |
|---|---|---|---|---|
| 3 | STARTED_PROCESSING | About 5 min left | 277 (215-431) | 324 |
| 34 | PLOT_CREATION | About 4 min left | 219 (175-328) | 293 |
| 96 | ASSETS_CREATION | About 3 min left | 179 (147-258) | 231 |
| 127 | ASSETS_CREATION | About 3 min left | 148 (124-207) | 200 |
| 159 | ASSETS_CREATION | Almost done | 117 (100-158) | 168 |
| 191 | ASSETS_CREATION | Almost done | 84 (74-110) | 136 |
| 223 | ASSETS_CREATION | Almost done | 53 (47-65) | 104 |
| 254 | ASSETS_CREATION | Almost done | 30 (27-37), `eta_seconds` 60 | 73 |
| 285 | ASSETS_CREATION | Almost done | 31 (28-38), `eta_seconds` 60 | 42 |
| 317 | ASSETS_CREATION | Almost done | 30 (27-37), `eta_seconds` 60 | 10 |
The estimate runs short throughout and says "Almost done" for the last 170 s (never `late` or `stalled`; the left estimate sticks at about 30 s once the render has begun). The plan took 78 s and the render and finish about 240 s here (state machine total 321.5 s), longer than the live estimate allowed for. A tuning item for R259 (the render time of a 2-minute 9:16 1080p video with many clips), not a defect of this change.

**Deterministic fixes described, not built:**
1. **Stale bad-hash marks.** Files refused under the retired score rule are still refused for every account. Purge the `vidbad` rows whose stored reason is `moderation:*` with no provider flag (written before 2835fe82), or only re-judge a known-bad hash when its stored reason is not a confirmed verdict: a one-off admin script over the `vidbad` rows (their `reason`/`stage` are stored: `stage=moderation`).
2. **Say who put the clips in.** Add `clips_topped_up` to the `STORY_CLIPS` log line and to `story_ids` (it is only on the story object), so a check can tell the story's own choice from the share's.

## 15. Stale bad-hash marks, and who added the clips (branch `stale-bad-hash`, built, NOT deployed, USD 0, no live run, no data change on any stage)

### 15.1 The problem, and what the rows store (R)
`vidbad` rows of the usage table (user `vidbad`, key = the file's sha256, TTL 30 days) refused a file on its hash alone for every account with no paid call. Rows written under the retired 0.2 score rule marked benign family clips for good (the ranger clip of both live checks: `known_bad_hash`; 3 of the owner's 16 clips on 30 Nov, very likely). Before this change a row stored: `code` ("rejected"), `reason` (the refusing check's category, only for phone clips: `policy:<category>`, `moderation:<category>`, `transcript:...`; **library marks stored no reason at all**) and the TTL. No stage, no flagged marker: a `moderation:*` row written when the provider's category SCORE refused a file cannot be told from one written when the provider FLAGGED it.

### 15.2 The rule now (code; the rows are not touched)
* **A mark refuses on the hash alone only when it is a CONFIRMED refusal under today's rules** (`vidup.mark_confirmed`, `vidup.is_bad_hash`): the provider's own `flagged`, or a confirmed vision verdict category. New marks say so (`confirmed: true/false`, `rule: 2`). Old rows: `policy:<category>` is a confirmed verdict (sure, and a second reading agreed: that rule has not changed) so it stays final; **every other old shape is NOT confirmed**: `moderation:*`, `transcript:*`, `policy:unsure|unreadable|check failed`, and the reason-less library marks.
* **An unconfirmed mark sends the file through the checks again as if it were new** (`vidup_analyse._check_bad_hash` at the analysis of a phone clip, the preparation of a clip from a library video, and the library's own ingest): the doors that refused on the hash (`POST video-uploads` with a sha256, `from-library`) now let it through. One normal analysis, then **allowed: the mark is cleared** (`vidup.clear_bad_hash`); **refused: the mark is rewritten as `confirmed: true`**, so it is refused on the hash alone from then on (**a hash re-judged and refused again is final: no loop**). A failure of the checks (a model down, a technical error) leaves the mark as it was for the next try. One cut of a long video (a moment) is not held against by an unconfirmed mark and never re-marks the video (as in R251).
* Logged: `VIDBAD_REJUDGED hash=<first 12 characters> old_reason=<the old category or code> outcome=allowed|refused|error` (no content, no path, no word).
* **New marks:** a provider flag and a confirmed verdict are written confirmed; a refusal for the person's words (word screen or the create flow's model check) is written **unconfirmed** (it depends on the sound choice: the same file without sound is a different question, so it is judged again). The **library's own ingest (My media) keeps its 0.2 score rule** (it is not an own-clip check: the company may reuse what is in My media): its refusal is written confirmed only when the provider flagged the picture (`moderation(detail)` says which), so a score-only refusal there does not bind an own clip of the same bytes.
* The library door and `vidup_prepare` need no change of their own: they call `is_bad_hash`, which is now the confirmed test.

Tests (`test_stale_bad_hash_r256.py`, 29): the 13 old and new row shapes against `mark_confirmed`; new marks store `confirmed` and `rule 2` and can be cleared; a provider flag and a confirmed verdict are written confirmed, a transcript refusal is not; a confirmed old mark refuses at the door and in the worker with no paid call; an unconfirmed old mark passes the door, is judged again with one analysis, is cleared, logged `outcome=allowed`; every old unconfirmed shape is judged again; a re-judged refusal (picture or words) is rewritten confirmed, logged `outcome=refused`, and the next upload is refused on the hash with no paid call and no second judgement; a failure of the checks leaves the old mark; a score-only refusal marks nothing for an own clip; the library ingest re-judges (allowed, score-only refusal written unconfirmed, flagged written confirmed) and a clip prepared from a library video re-judges and clears. The report script's pure functions are tested too.

### 15.3 How big is the stale set
`backend/scripts/vidbad_report.py` (written, **not run**; read only, counts only, no hash, user or content is printed, nothing is written or deleted): per stage, the number of rows that are unconfirmed, by shape (reason kind and rule: `moderation:*`, `transcript:*`, `policy:<category>`, no reason (library), old or rule 2) and by the week written (from the TTL). Run it as `AWS_PROFILE=qa python backend/scripts/vidbad_report.py --stage qa`. It is read only on purpose: no purge is needed, the code above judges every such file again when it comes back, so the owner's dropped clips are accepted the next time he adds them.

### 15.4 Who added the clips
`clips_topped_up` is now `{"n": how many the share brought back, "speech": how many of them had speech, "ids": [...]}`: logged in `STORY_CLIPS seen= chosen= unused= sources_chosen= topped_up=3 topped_up_speech=3` and kept in `story_ids.clips_topped_up` (ids and counts only). Test: `test_which_clips_the_share_brought_back_is_logged_and_kept_in_story_ids` (the live shape: 3, 3, V4 V6 V8).

### 15.5 What to deploy
* **Video-upload stack `videomk-qa-vidup`** (the analysis function and the API: the re-judgement, the new marks; `common/vidup.py` is bundled). No IAM change: the analysis role may already `DeleteItem` for the key `vidbad`.
* **Main stack**: the engine Plan step (`STORY_CLIPS` log, `story_ids`) and the functions that bundle `common/vidup_prepare.py` (`prepare_media`, `understand_media`: their hash check is now the confirmed test).
No knob, no data change, no app change. The report script can be run before or after.
