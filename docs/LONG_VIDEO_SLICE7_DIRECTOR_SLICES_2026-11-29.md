# Long video, slice 7 (R231, 29 Nov 2026): the director reads the speech of a long continuous shot, and cuts land between words

Two real quality problems found by the live trim check (R229, `docs/media/r229/`), both matter for family footage (long shots, people talking, few scene cuts). Both are fixed with plain code. **No prompt rule, no new model call, no new prompt text: only the data given to the existing selection prompt changes.** Not deployed: the lead deploys the `lv` stack.

| Problem | Before | After |
|---|---|---|
| 1. The director read 600 characters of a 10-minute single-scene range | 1 line, **4.9 %** of the speech text (the R229 note said 6 %) | **10 lines of about 60 s, 100 %** of the speech text |
| 2. Cuts inside a word, in dense speech | recorded 2-hour cuts: 10 of 28 inside a word, 2 after R213; the R229 range: 12 % of the cuts after R213 | recorded cuts **0 of 28**; the R229 range **0.9 %** (12 of 1,308 cuts) |

## 1. What the director reads

### 1.1 What was wrong

`transcript_by_scene` wrote one line per scene and kept at most 600 characters of it (the beginning 60 %, the end 40 %). A talking head or a long continuous shot is ONE scene, so a 10-minute range reached the model as two sentences at the start and two at the end ("the transcript only covers a few lines (600-623 and 1190-1200)"). The selection chose topics from the timeline summaries, not from the words.

### 1.2 What changed

| Rule | Value | Where |
|---|---|---|
| A scene up to 90 s is one line, as before | | `entries.scene_slices` |
| A longer scene is cut into `ceil(length / 60 s)` **time slices** of about 60 s (30 to 90 s). Each boundary goes to the end of a spoken sentence (a speech segment whose text ends with . ? !) near its ideal place, else to the end of any speech segment (a pause of 1 s, a change of speaker), else it stays at the ideal place | `LV_SLICE_S` = 60 | `entries.scene_slices` |
| Every line (a scene or a slice) has **its own start-end** and carries the speech segments that START inside it, so no text is repeated | | `entries.transcript_by_scene` |
| The text budget is shared by **water-filling**: every line keeps its whole text up to 1,800 characters (90 s of speech at 230 words a minute); if the total is over the budget, the longest lines are cut to one common limit, each keeping its beginning and its end; short lines are never touched | budget `LV_SELECT_TRANSCRIPT_CHARS` **24,000** (was 8,000), line limit **1,800** (was 600), floor 40 | `entries._fill_level` |
| Thousands of tiny scenes (floor of 40 characters per line over the budget): consecutive lines are joined in groups, so the bound holds | | `entries.transcript_by_scene` |
| A trim (R227): speech and scenes outside the range are ignored and no line reaches outside it (`span` is passed on from `selection_user`) | | `passes.selection_user` |

Thinning a very long video is therefore **even**: every slice keeps a line with text, the middle is never dropped.

### 1.3 Exactly which prompt inputs change

| Prompt | Changes? |
|---|---|
| Timeline prompt (system and user), one per 30-minute window | **No.** Its transcript is the whole window, one line per segment, as before (bounded by the window: 31 minutes of speech is at most about 11,000 tokens for a fast talker) |
| Selection system prompt | **No** |
| Selection user prompt: the wish, the target length, the line about the video length, the timeline lines (`merge_identical` still collapses identical consecutive parts into one line with their cut points, R189 5a) | **No** |
| Selection user prompt: the block `Transcript by scene (seconds):` | **Yes.** Same line format (`start-end speaker [seg start-end]: text | ...`), but long scenes become several lines (one per slice), the line limit is 1,800 not 600 and the budget is 24,000 not 8,000 characters |

### 1.4 The R229 case, before and after (`transcript_by_scene` for seconds 600 to 1200 of the NASA StarTalk interview, one scene)

The words come from one re-transcription of that range with Amazon Transcribe (fixture `backend/tests/fixtures/lv/r231_startalk_600_1200.json`, 1,887 words, 10,344 characters of speech, 189 words a minute). The BEFORE block below is what the old code gives for it, and it shows the same lines the R229 director note named (600-623 and 1190-1200).

BEFORE (1 line, 605 characters, 4.9 % of the speech):

```
600-1200 S1 [600.4-615.1]: Nano PO, you know, I'm not sure they actually calculated that, but um, it's definitely true that we are all in freefall around the planet, and, um, you know, we are, we are experiencing the gravitational pull of Earth, which is actually what keeps us in orbit around Earth. | S1 [615.2-622.9]: So you could also look at it that way, that … redirect as necessary. | S3 [1190.8-1197.4]: So I would see the future as involving both. I, I would love to go on a mission with robots as well, I mean we could bring humans and robots together. | S2 [1198.9-1199.8]: So just to be clear,
```

AFTER (10 lines, 11,655 characters, 100 % of the speech; the line spans are `600-659.91`, `659.91-720.14`, `720.14-776.82`, `776.82-843.68`, `843.68-896.14`, `896.14-958.49`, `958.49-1023.98`, `1023.98-1075.01`, `1075.01-1143.53`, `1143.53-1200`). The first two lines, shortened here only for the page:

```
600-659.91 S1 [600.4-615.1]: Nano PO, you know, I'm not sure ... keeps us in orbit around Earth. | S1 [615.2-622.9]: So you could also look at it that way, that we're not zero G in that sense, but the freefall aspect of zero gravity, I'd say we're in it. | S1 [623.4-626.1]: Do we land ourselves on the right side of your argument? | S2 [628.5-636.9]: I'm gonna look up all my metric prefixes ... | S3 [640.0-658.0]: Yeah, and I think the other difference is that we are constantly disturbing this microgravity environment. ... | S3 [658.1-659.9]: So we're still disturbing that all the time.
659.91-720.14 S2 [661.8-668.6]: So let's talk about food. The different segments of the International Space Station ... | S2 [669.0-676.6]: And so do each of you like trade food with each other when you get bored with your meatloaf or something? | ... | S3 [686.1-706.4]: Well, we do, so NASA has a food lab, ...
```

| R229 range (10 minutes, one scene) | Before | After |
|---|---|---|
| Lines in the transcript block | 1 | 10 (one per slice, each with its own start-end, covering 600 to 1200 without a gap) |
| Characters / estimated tokens (3.5 characters a token, the guard's count) | 605 / 173 | 11,655 / 3,330 |
| Share of the speech text the director reads | **4.9 %** | **100 %** |
| Tokens of the selection call | 1,636 input (R229, recorded) | about **4,800** (1,636 - 173 + 3,330 at the guard's count; about 4,200 at the 4.3 characters a token real English takes). Extra cost about USD 0.006 |

### 1.5 Token budget for a single continuous scene (the 10 minutes above repeated; selection input = 400 + 200 tokens a source minute for the timeline lines, the estimate of `lv/pricing.py`, plus the transcript block)

| Single scene | Speech (chars) | Block before: lines, chars, share | Block after: lines, chars, share | Selection input tokens, before to after | Input cost at USD 2 per million tokens |
|---|---|---|---|---|---|
| 10 min | 10,344 | 1, 604, 5.0 % | 10, 11,588, **100 %** | 2,573 to **5,711** | 0.0051 to 0.0114 |
| 30 min | 31,032 | 1, 604, 1.7 % | 30, 24,179, **68 %** | 6,573 to **13,308** | 0.0131 to 0.0266 |
| 2 h | 124,128 | 1, 604, 0.4 % | 120, 24,900, **16 %** (about 200 characters, two or three sentences, for every one of the 120 slices) | 24,573 to **31,514** | 0.0491 to 0.0630 |

The block is bounded at the budget plus the 10 to 14 characters of line prefix, about 7,100 tokens, **whatever the length** (test `test_the_budget_holds_for_a_single_scene_of_any_length_and_the_thinning_is_even`). A 2-hour single scene costs about USD 0.014 more per selection call than before; the 5-minute and 10-minute videos about USD 0.003 to 0.006. If the lead wants more of a 2-hour talk to reach the model, `LV_SELECT_TRANSCRIPT_CHARS` is one number: each extra 8,000 characters is about 2,300 tokens, USD 0.0046 per selection call.

A video with many scenes (the 30-minute live fixture, 12 scenes): before 7 lines and 57 % of the speech; after 9 lines and 100 %.

### 1.6 Cost model

`lv/pricing.py`: the transcript part of the selection estimate was `min(2,300, 110 tokens a minute)`; it is now `min(7,063, 330 tokens a minute)` (330 = the measured 1,166 characters a minute with markers at 3.5 characters a token). The estimate rises by USD 0.003 (5 min) to 0.013 (2 h) for one selection. Margin table (profile B realistic / profile C 4K worst case with 3 selections, cheapest net credit 0.283):

| Minutes (credits) | Realistic cost before to after | Margin before to after | Worst cost before to after | Worst margin before to after |
|---|---|---|---|---|
| 5 (1) | 0.064 to 0.067 | 4.5x to 4.2x | 0.115 to 0.124 | 2.46x to **2.28x** (tightest cell) |
| 10 (2) | 0.111 to 0.117 | 5.1x to 4.8x | 0.189 to 0.207 | 3.0x to 2.7x |
| 30 (6) | 0.296 to 0.309 | 5.7x to 5.5x | 0.477 to 0.517 | 3.56x to 3.28x |
| 30.27 (7) | 0.299 to 0.312 | 6.6x to 6.3x | 0.481 to 0.521 | 4.1x to 3.8x |
| 60 (12) | 0.583 to 0.597 | 5.8x to 5.7x | 0.914 to 0.954 | 3.7x to 3.56x |
| 120 (24) | 1.157 to 1.170 | 5.9x to 5.8x | 1.788 to 1.828 | 3.8x to 3.7x |

The job cap formula is unchanged (0.05 + 0.025 per minute; cap over estimate stays 2.5x to 3.5x, test). `test_lv_pricing.py` bounds moved with a comment each: Bedrock estimate for the measured 30-minute job at most 2.2x its real cost (was 1.9x; the measured jobs carried at most 2,300 transcript tokens), worst cost per credit under 0.09 (was 0.082), tightest margin above 2.2x (was 2.4x). The margin table in `LONG_VIDEO_SLICE6_CUTS_CONCURRENCY_2026-11-29.md` section 3.4 is superseded by this one.

## 2. Cuts in continuous speech

### 2.1 What was wrong

R213 moves a cut that sits inside a word to the nearest PAUSE (a gap of 0.25 s or more between two words) within 3 s (start) or 4 s (end). In speech with no such pause in reach the cut stayed where the model put it: R229 had a segment ending mid-sentence with the next 0.25 s pause 5 s away; R213 measured 2 of 28 cuts in a word on the recorded 2-hour run.

### 2.2 What is stored (S3 only, same objects as before)

The `pauses` list of each chunk result and of the assembled transcript object now holds, in the same shape `[gap_start, gap_end, sentence_end]`:

| Entry | Width | Use |
|---|---|---|
| Pause | 0.25 s or more (read from 0.24: times are stored to 10 ms) | first choice, exactly as R213 |
| Word gap | 0.12 to 0.25 s | tier 2 |
| Sentence end with no real gap (the word before ends with . ? ! and the next word follows within 0.12 s, or overlaps) | a point `[t, t, 1]` | tier 3 |

| Size | Pauses only (R213) | Now |
|---|---|---|
| 1,705 words (2-hour fixture, 14 windows) | 115 entries, 2.6 KB | 203 entries, 4.6 KB |
| 1,887 words (R229 range, 10 minutes) | 100 entries, 2.2 KB | 199 entries, 4.3 KB |
| 2 hours (19,291 words, scaled) | about 29 KB | about **52 KB** in the S3 `transcript` object (166 KB before, so about 190 KB); nothing in a Step Functions payload or a DynamoDB row (the job row stays 1.3 KB) |

Old transcripts: a chunk result stored before this change has pauses only. `PauseMap` then has no word gaps and no points, and `snap_to_pauses` behaves exactly as under R213 (test `test_a_transcript_stored_before_r231_behaves_exactly_as_under_r213`). A video whose chunks are cached from before the deploy (same file, within 7 days) keeps the old behaviour until its chunks are transcribed again.

### 2.3 The rule (`lv/cutlist.py`, `_pause_move`)

Nothing changes while a pause is in reach: the cut already in a pause or in silence stays, and a cut in a word moves to the nearest sentence-ending pause, else the nearest plain pause (R213). **Only when that finds nothing** (dense speech) and the transcript has word gaps:

| Tier | Candidates inside the window | Pick |
|---|---|---|
| (a cut already in a word gap) | | stays: it is not inside a word |
| 2 | word gaps of 0.12 s or more | sentence-final gap first, then the widest, then the nearest to the model's time |
| 3 | sentence ends with no real gap (Transcribe punctuation) | the nearest |
| none | | the model's time stays, as before |

The same limits apply to every tier: the window (3 s start, 4 s end), the minimum segment length (10 s, or its own length), never within 0.3 s of a neighbour, never outside the trim range (`start_s` to `duration_s`), the +-15 % target band (the inward-only or outward-only redo of R213 and the "skipped" fallback are shared). The selection notes say how many cuts used which tier ("N of them to a word gap and M to a sentence end (continuous speech, no pause of 0.25 s within reach)").

### 2.4 Results, offline, on real word timings

Cut points are the PLAYED moments (start - 0.15 s, end + 0.15 s). "Inside a word" uses word timing with 50 ms slack; "inside speech" is the segment test of R211 (more than 0.5 s inside a transcript segment: it cannot tell a cut in a word from a cut in a sentence pause, see R213 section 1.3); "at a sentence end" means the cut lies between a word ending with . ? ! and the next word (50 ms slack).

| Data | Measure | No snapping | R213 (pauses 0.25 s) | **Now** |
|---|---|---|---|---|
| Recorded 2-hour cut set (28 cut points, fixture `r213_crew2_words.json`) | inside a word | 10 | 2 | **0** |
| | inside speech (segment test) | 9 | 7 | 7 |
| | at a sentence end | 17 | 23 | 23 |
| | total length (target 300 s, band 255 to 345) | 295.2 | 308.0 | 307.5 |
| R229 range, 120 random selections of 4 to 7 segments inside 600 to 1200 s (1,308 cut points, dense speech) | inside a word | 625 (47.8 %) | 173 (13.2 %) | **12 (0.9 %)** |
| | inside speech (segment test) | 914 (69.9 %) | 771 (58.9 %) | 756 (57.8 %) |
| | at a sentence end | 304 (23.2 %) | 636 (48.6 %) | **738 (56.4 %)** |

The two cuts that stayed in a word in R213 now land on a word gap (start 1250.95 s moves to 1249.41 s, a 0.24 s gap; end 2376.66 s moves to 2374.63 s, a 0.22 s gap). The segment test barely moves because a word gap is still inside a transcript segment: this is the measure's limit, not a miss. The R229 case (a segment ending at 1008.1 s, no 0.25 s pause within 5 s) now ends at 1009.32 s in a 0.22 s gap between "2020s" and "and then".

Of the remaining 12 cuts in a word (0.9 %), 10 have no gap of 0.12 s and no sentence end anywhere in their window (3 s for a start, 4 s for an end: a run of words with no real gap, three of them around 1057 s), and 2 have a gap in reach that the minimum length, a neighbour or the target band forbids. Those keep the model's time, as designed.

## 3. Tests

| Suite | Result |
|---|---|
| `backend/tests/test_lv_director_slices_r231.py` (new, 26 tests) | 26 passed |
| `backend/tests/test_lv_*.py` (28 files: entries, cutlist, pause snap, stt, pricing, handlers, api, stack CDK synth, render and the rest) | 464 passed |

New tests: slices cover the range without a gap or overlap, in order, each 30 to 90 s, inner boundaries at segment ends and nearly all at sentence ends; a scene of 90 s or less is one line and a short transcript gives the same text as before; the R229 case (10 lines, 100 % of the speech, under 4,000 tokens); text never duplicated and every segment in exactly one line (40 random transcripts, no budget); a segment belongs to the slice it starts in; the budget holds for 10, 30 and 120 minutes with even thinning, every slice present; a 2-hour selection prompt under 32,000 tokens and USD 0.07; a trim keeps every line inside its range; deterministic and the input untouched; 3,000 tiny scenes still bounded; `merge_identical` still gives one line for 14 identical parts beside ten transcript slices, with the R227 range line; `selection_pass` end to end with a recorded reply; `gaps_from_words` (gaps, points, overlap, full-width stops) and its trip through `parse_transcribe`, `chunk_result` and `assemble`; `PauseMap` keeping pauses, word gaps and points apart and an old list having no fallback; tier 2 (best gap, sentence-final gap beats a wider one), tier 3, nothing in the window, a cut already in a gap stays, a pause in reach still wins; a transcript stored before this change gives the R213 answer; property test on 60 random dense speeches (trim range, neighbours, minimum length, target band, idempotent, and never more cuts inside a word than R213, clearly fewer overall); the recorded 2-hour replay (10, 2, 0) and the R229 random selections (47.8 %, 13.2 %, 0.9 %).

Reproduce the numbers of this page (no AWS, no cost): `python3 scripts/r231_director_slices_metrics.py` (writes `docs/media/r231/metrics.json`; "before" is taken from commit a359bc3 with `git show`).

## 4. Spend

| Item | Cost |
|---|---|
| One Amazon Transcribe job, 600 s of the CC0 NASA StarTalk item (en-US, speaker labels), the R229 range | **USD 0.060** (stated before: 0.06; cap for this task 0.30) |
| Bedrock, render, speech upload, video upload | 0 (nothing was run through the app) |
| Total | **USD 0.060** |

The source file (178 MB, Internet Archive item `2019_1125_interview_with_neil_degrasse_tysons_startalk_radio_1275260`, licence CC0 1.0) was downloaded to `/tmp/vmk-r231-src` and deleted afterwards; free disk stayed above 17 GB. The Transcribe input, output and job were deleted. The fixture keeps the words (a transcript of a public-domain broadcast), not the audio.

## 5. What the lead deploys

Stack **`videomk-qa-lv`** only (one bundle). The CDK diff should show code changes only (no config, no state machine change):

| Function | Why |
|---|---|
| `videomk-qa-lv-sttparse` | `parse_transcribe` stores the word gaps and sentence ends (new runtime path) |
| `videomk-qa-lv-select` | the new transcript block of the selection prompt, the new cut tiers |
| `videomk-qa-lv-api` | the quote's cost estimate (transcript tokens) |
| the other `lv` functions | shared code bundle only |

The main stack needs no deploy (its launcher uses `lv.pricing` only for the cost shown in a quote, never for credits or limits).

After deploying, one cheap check without a long job: a 5 to 10 minute video of one person talking, through the app. Look in the work prefix: `transcript.json` has `pauses` with entries narrower than 0.25 s and entries of width 0 (`[t, t, 1]`); the `selection_raw` call in the ledger (`user_chars`) is about 11,000 characters for 10 minutes of speech instead of about 3,000; the selection `notes` may say `N of them to a word gap`. A video whose chunks are cached from before the deploy keeps the old cut behaviour (no new gaps in the cached chunk), but its selection prompt already has the slices.
