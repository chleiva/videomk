# AI quick wins (R308, 1 December 2026)

The quick wins of the AI audit (docs/AI_AUDIT_2026-12-01.md, section 13, the rows marked QW), built as small
separate changes. Each change that can alter what a model is sent, or what the code does with an answer, has
ONE knob. No rule or instruction was added to a planner or writer prompt: the changes are request parameters,
the order and size of what is sent, numbers in the data, and work moved to code.

Branch `r308-ai-quick-wins`. Tests: `backend/tests/test_ai_quick_wins_r308.py` (46, no model, no network).
Status: merged to main (41e04447), deployed to QA on 1 December 2026, live proof done (section "Live proof").

## How a knob reaches the code

| Step | Where |
|---|---|
| The knobs, with defaults | `backend/lambdas/common/plans.py` (`ai_*`), set with `python backend/scripts/plans_admin.py config set <knob> <value>` |
| Read once per request | the launcher (`sf_launcher.py`) writes the knobs that are on into the request as `ai` (never taken from the body) |
| The plan step | `ai_knobs.set(event["ai"])` at its start; copies them into the stored plan |
| The beat step | reads them from the plan |
| The clip analysis worker | cannot read knobs: `describe_schema` rides on the clip record, written by the upload API and the prepare step |

A request with no `ai` field (a video already running at the deploy, an edit, a script, every older test)
runs with every knob off: the code is then what it was. Switching a knob off acts on new videos within a
minute, no deploy. `common/ai_knobs.py` lists the knobs.

## The knobs

| Knob | Default | Item, finding | What it does |
|---|---|---|---|
| `ai_repair_as_new_request` | on | 1, F1 | beat-sheet and board repairs are small requests of their own, no cache entry written |
| `ai_thinking_off` | on | 2, F8 | the Haiku pickers and describers answer without thinking first |
| `ai_thinking_off_photo_sheets` | OFF | 2, F24 | the same for the photo contact sheets (that call also gives the photo safety flag) |
| `ai_parallel_props` | on | 3, F6 | the board pass and the props groups of one unit run at the same time |
| `ai_parallel_prep` | on | 3, F26 | S0, the encyclopedia queries and the fetch start while the photos are read |
| `ai_parallel_finish` | on | 3, F7 | background, music and pronounce run at the same time |
| `ai_word_target_bias` | 0.12 | 4, F4 | the word count GIVEN to the writer of a topic video of about 1 to 1.5 minutes is lowered by this share (0 = off) |
| `ai_sentence_trim` | on | 4, F4 | a beat over 70 words is cut at a sentence end, not at word 70 |
| `ai_schema_prose_off` | OFF | 5, F14 | the beat-sheet prompt no longer spells out the JSON shape the schema enforces |
| `ai_s1_cache_staged_only` | on | 6, F25 | the beat-sheet prefix is cached only for a video written in sections |
| `ai_describe_schema` | on | 8, F18 | the clip description is asked for with an output schema, thinking off, no second try |
| `ai_skip_encyclopedia_personal` | on | 10, F23 | no encyclopedia notes for a personal story made from the person's own media |
| (none) | always | 7, F20 | seconds, thinking share and stop reason per stage are kept on the video row |

Rollback of any item: set its knob to `false` (or `ai_word_target_bias` to `0`).

## Item by item

### 1. Repairs as requests of their own (F1)

- Before: the beat-sheet repair re-sent the whole first exchange and marked it for the cache; its output
  schema is another one, so the cache was never read (301,325 tokens written, 0 read, 27 calls on QA).
- Now: one message. The writer's own system prompt (no checkpoint), the request line, the language line, the
  failing beats with two beats either side as they stand, the person's pictures of those beats, the notes that
  match them, and the SAME repair message. Same output schema, model, effort and limit. A second round is
  again a request of its own, showing the sheet as it then stands.
- Board repairs: the sanitizer rounds of the board pass and of the cartoon boards send only the failing beats
  (for a whiteboard, with the other beats of the same board) with the row that was answered for each. The
  whiteboard score loop starts a request of its own (its message already carried every board it asks about);
  a second round continues that short conversation, uncached.
- Code: `stages.beat_repair_user`, `stages.board_repair_user`, `whiteboard.board_mates`, `Calls.call(cache=False)`.
- Tests: with the same recorded answers the plan and the warnings are identical to the old path; the request
  has one message, no `cache_control` anywhere, the same schema; knob off is the old conversation.
- Expected (not yet measured live): beat-sheet repair input about 11,160 tokens at 1.25 times the price down to
  about 5,000 to 6,500 at the plain price; no `cache_write` on `s1r` or `s2r.board*`.
- Not verified: the quality of a repair written from the failing beats and their neighbours instead of the
  whole conversation. The live proof shows validity only if a repair round happens.

### 2. Thinking off on the Haiku pickers (F8, F24)

- Stock pick, clip check, clip reword, catalogue pick, clip brief, library quality check, pronounce.
- Not touched: every safety call (`vision_policy`, `media_policy`, intake, `clip_gate`, deck). The photo
  contact sheets have their own knob, OFF: that call also gives the photo safety flag (the audit asks for 30
  pictures first).
- Replays on invented inputs (12 calls, USD 0.0027): 12 of 12 answers valid by the production parsers.

| Call | Output tokens, thinking default | off | Seconds default | off | Verdict |
|---|---|---|---|---|---|
| stock pick, 6 pictures | 461 | 55 | 2.83 | 0.88 | another of 6 unrelated pictures (n = 1) |
| catalogue pick | 140 | 9 | 1.16 | 0.55 | same |
| library quality check | 160 | 160 | 1.17 | 1.17 | same |
| clip check, 3 frames | 55 | 49 | 0.83 | 0.84 | same |
| clip brief (2 recorded inputs) | 125, 124 | 127, 129 | 0.96, 0.88 | 1.45, 1.01 | same `reusable` |
| pronounce (2 recorded inputs) | 22, 9 | 22, 9 | 0.59, 0.51 | 0.61, 0.58 | same answer |

- Not verified: pick quality on real stock pictures (the replay pictures were unrelated drawings).

### 3. Independent calls at the same time (F6, F7, F26)

- `ai_parallel_props`: the board pass and each props group are independent requests; they run side by side
  (at most 4), results merged in the old order. A long video in sections keeps them in line inside each
  section (its sections already run side by side: no second fan-out, same Bedrock load as today).
- `ai_parallel_prep`: for a request with photos, S0 starts while the photos are read; the encyclopedia queries
  and fetch too when the planner is certain to fetch them (no web tools, or a request web research skips).
  The planner uses each early result only for exactly the input it would have asked with; otherwise, and when
  the early work failed, it asks in line where a failure is handled as it always was.
- `ai_parallel_finish`: the background choice (shown a copy of the plan as it stood at its old place), the
  music choice and the Plan step's pronounce call run together on the finished script.
- Same calls, same stage names, same cost record. A failure: the first failing task in order raises, as before;
  the only difference is that the tasks beside it were also asked (and are in the cost record).
- A first video whose gate asks for a second plan runs pronounce on both plans (before: on the last one only):
  about USD 0.0001 more on those videos.
- Retry rules for Bedrock are unchanged (one retry, standard mode).
- Expected: 5 to 20 s from 2 minutes up (props), 1 to 5 s on photo videos (prep), about 1 s (finish). The
  audit's four live videos had one props group each: no gain there.

### 4. The word count the writer is given (F4)

Measured here, beat-sheet replays on the audit's invented topic (Sonnet 5.5 medium):

| Length | Count given | Words written | Times the true count |
|---|---|---|---|
| 1 minute (true 130) | 130 | 186, 172 (audit), 179 | 1.43, 1.32, 1.38 |
| 1 minute | 114 | 141, 166 | 1.08, 1.28 |
| 1 minute | 98 | 158, 161 | 1.22, 1.24 |
| 3 minutes (true 390) | 390 | 414, 357 | 1.06, 0.92 |
| 3 minutes | 358 | 323 | 0.83 |
| 30 s short-form (true 58) | 58 | 59, 59 | 1.02 |

- At 1 minute the writer writes the 8 of the "6 to 8 beats" it is offered at about 21 words each. A lower
  count helps (1.38 to about 1.2 times, and no beat was sent back for length in 4 of 4 runs, against 2 of 3),
  a still lower one does not. So the default is the audit's own 0.12.
- At 3 minutes and in short-form the writer is on the length: nothing is lowered there.
- Rule in code (`snippets.given_words`): lowered only for a video that is not short-form, has no photo story
  and needs under 250 words (the line under which no script is ever sent back as too short). The checks after
  the writer keep the true count.
- A photo story is NOT lowered (not measured; too few words would leave pictures held in silence). Each
  chapter header carries its share of the words as a number.
- First videos (30 s short-form) are not affected: they are already on target, so this does not change the
  first-video gate.
- `length.trim_to_words`: a beat over 70 words keeps whole sentences, else is cut at a clause break.
- `stages.length_budget`: per beat-sheet stage [true count, count given, words written, words after repairs]
  is kept on the video (item 7) and logged as `V3_LENGTH_BUDGET`, so the next tuning reads real videos.
- Not verified: the effect on real requests; the sample is one invented topic.

### 5. The JSON shape in the beat-sheet prompt (F14): built, OFF

- With the knob on, the three lines of the core prompt that restate the schema go; the meaning the schema
  cannot say stays, in the shape's own words (`core.MEANING`). 254 characters, about 130 input tokens a call,
  USD 0.0003. The audit counted 889 characters, but most of them are the meaning of fields, which stays.
- Replays, 5 with the shape removed: every answer valid by the schema, `sources_used` and `intent` filled.
- Why OFF: at 3 minutes the runs without the shape wrote 323, 342 and 349 words against 414 and 357 with it.
  Two and three runs cannot tell that from noise, the saving is small, and a shorter script is a worse video.
  It waits for the eval set.

### 6. The beat-sheet cache checkpoint (F25)

- A video written in one call sends its beat-sheet request with no checkpoint (no 25 percent surcharge on
  2,900 to 4,000 tokens: about USD 0.002 a video). A long video in sections is unchanged.
- Not verified: nothing else reads that prefix today. A second plan of the first-video gate inside 5 minutes
  would have read it (a few cents a month at most).

### 7. The per-call record on the video (F20)

- `v3_calls` on the video row, next to `v3_stages`: `{"t": {stage: [seconds, thinking share %, unusual stop
  reason]}, "len": {beat-sheet stage: [true count, given, written, after repairs]}, "step": {photos, plan,
  early}}`. Stage names and numbers only, about 300 bytes for a short video, capped at 6 kB, never returned
  by `get_video`.
- The thinking share is an estimate (the output tokens that are not the visible answer, 3.3 characters a
  token): a few points high on long Sonnet answers.
- Covers the planner's calls. Not covered: the photo sheets and story (their total is in `step.photos`), the
  beat step's calls, clip analysis.

### 8. Clip description (F18): the schema half done, the reuse half not

- Done: `ai_describe_schema`. The description call carries the schema of the shape its prompt always asked
  for and thinking off, and is asked once. Replay on drawn pictures (2 calls, USD 0.0006): both forms valid,
  5 lines each; the schema costs 228 input tokens and removes the broken answer and its second paid call.
- Not done: reuse of the digest's line for a cut moment. The audit read this through a helper and the code
  differs: a moment is cut and analysed AFTER the plan, the worker has no access to the digest's row, and a
  cached cut is later reused as an ordinary clip, which wants per-second lines. It needs the line to ride on
  the clip record and a decision on that cache: a task of its own.

### 9. Speech cache across videos (F19): skipped

The audit has no measured reuse ("depends on repeats; not measured"). The brief says to skip in that case.
To decide it later: count repeated (voice, engine, text hash) lines per account over a month of real use.

### 10. No encyclopedia notes for a personal story (F23)

- `researcher.skip_notes_reason`: code only, a function of the request and the media. Skipped when the
  person's own photos or videos are attached and the request asks for no facts about a topic, or the video is
  own media only. A request with own media that asks for facts (explain, history of, a guide, practical
  facts) keeps its notes; a topic video is not touched.
- The writer is told there are no notes in the words it always was. No query call, no fetch, nothing sent
  again to the props call.
- Expected from the audit's captures: about 1,500 input tokens less in two Sonnet calls (USD 0.004), 3 to 4 s.
- Not verified: the wording of real personal requests in other languages than English and Spanish (the rule's
  word lists are those two; any other request with own media and no such word is treated as personal).

## Not in this job

The three fail-open safety paths (F9, F11, F21): they change safety behaviour and have their own task.

## Baseline failures seen while testing (not caused by this work)

Checked on a clean checkout of `origin/main` (0ff807e9): `test_plans` 2, `test_wp8_media_intake` 1,
`test_v3_treatment` 2, `test_first_video` 1, `test_video_recovery` 1, `test_deck` 1, `test_lv_retire_r227` 1,
`test_looks` 3; and 3 tests of `test_digest_moments_r251` that fail only when run after the video upload
suites (they pass alone).

## Live proof on QA (1 December 2026, after the deploy of 41e04447)

Three videos, one at a time, one throwaway Max account, the audit's own invented prompts, pictures and clips,
prompt tap on. All three COMPLETE. Baseline = the audit's captures of the same requests (section 12).

| | 1: 20 photos, 1 min | 2: 40 photos + 6 clips, Spanish, two voices | 3: whiteboard 45 s |
|---|---|---|---|
| Total, s (baseline) | 124 (144) | 109 (183) | 142 (159) |
| Plan step, s (baseline) | 22.1 (33.9) | 41.7 (45.2) | 58.9 (34.7) |
| All AI `cost_usd` (baseline) | 0.061 (0.080) | 0.104 (0.111) | 0.106 (0.083) |
| Script part `c_script` (baseline) | 0.029 (0.035) | 0.048 (0.056) | 0.091 (0.070) |
| Render, USD | 0.014 | 0.012 | 0.012 |
| Model calls recorded | 8 | 10 | 9 |
| Cache written / read, tokens (baseline written) | 4,381 / 0 (8,424) | 0 / 4,381 (4,062) | 0 / 4,381 (10,355) |
| Beat-sheet call: plain in, cache write | 6,772, 0 | 8,233, 0 | 4,783, 0 |
| Repair rounds | none | none | board score loop, 1 round, kept the new boards (0 failing after) |
| Fallbacks, cut-off answers | none | none | one automatic second attempt of the board pass (see below) |
| Words: true count, given, written | 120, 120, 116 | 109, 109, 132 | 89, 89, 82 |

Render time is not this work (54 to 90 s here against 92 to 126 s in the audit's runs); it is most of the
difference in the totals. What the plan step shows:

- Every parsed answer was valid: schema stages by the API, photo sheets, story, pronounce and music by their
  parsers; every stop reason `end_turn`.
- `ai_parallel_prep`: S0 ran while the photos were read (video 1: S0 at 0.0 to 0.7 s, sheets from 1.2 s).
- `ai_skip_encyclopedia_personal`: videos 1 and 2 made no query call and no fetch (the audit's runs: one call
  and about 3 s each, 4,137 and 4,753 characters of pages); `c_research` 0.
- `ai_s1_cache_staged_only`: no cache write on any beat-sheet call (the audit's: 4,043, 4,062, 2,914 tokens).
- `ai_parallel_finish`: pronounce and music started together (video 2: both at 40.5 s).
- `ai_thinking_off`: pronounce 9 and 14 output tokens, thinking disabled. No stock picture was needed in
  these three videos, so no picker ran live.
- `ai_repair_as_new_request`: no beat-sheet repair happened, so its main saving is NOT shown live. The board
  score loop of video 3 ran as a request of its own: 5,287 plain input tokens and no cache write, against 4
  plain + 7,441 written in the audit's run. But it thought more (1,655 output tokens, 73 percent not visible,
  12.2 s, against 944 and 7.3 s), so the call cost the same (USD 0.027 against 0.028). One sample.
- `ai_parallel_props`: one props group in each video, nothing to run side by side.
- `v3_calls` was on all three rows, about 200 bytes, for example video 1:
  `{"len":{"s1":[120,120,116,116]},"step":{"early":1.1,"photos":10.6,"plan":22.1},"t":{"s0":[1.0,24,""],"s1":[6.6,20,""],"s2":[3.4,29,""],"s4_music":[0.9,41,""]}}`.
  A stage answered from the checkpoint has no entry (video 3: s0 and s1 of the second attempt).

What was worse, and why:

- Video 3 cost USD 0.023 more than the audit's run and its plan step took 24 s longer. The board pass
  answered with broken JSON, the stage failed and the existing automatic second attempt (R255) asked it
  again: USD 0.025 and about 8 s. That request is not changed by this work (same system prompt, same message,
  no schema, as before); it is the audit's finding F2. The rest of the extra time is the slower score-loop
  call above and the model-free mending.
- Video 2 wrote 132 words for 109 (1.21 times): a photo story does overshoot. One sample; photo stories stay
  un-lowered until there are more (`v3_calls.len` now records every video).

No knob needs to be switched off on this evidence. To watch: `ai_repair_as_new_request` on whiteboard videos
(if the score-loop call keeps thinking this much it saves nothing there).

First-video check: NOT run. A brand new Free account had 0 credits and the request ("why the sky is blue",
45 s) was refused with 402 `insufficient_credits`; nothing was spent.

Clean-up: both throwaway accounts, the three videos, uploads, clip records, wallet, plan and usage rows are
deleted; 0 tap objects left.

## Spend

USD 0.64 of the USD 1.50 cap. Replays on invented inputs, direct Bedrock: USD 0.33 (12 Haiku picker replays
0.0027, 15 beat-sheet replays 0.326, 2 description replays 0.0006; two beat-sheet replays, 30 s with the wrong
case, were my mistake and are discarded). Three QA videos: USD 0.310 (cost_usd + c_render: 0.075, 0.117,
0.118; of which c_vidup 0.007, c_stt 0, Polly inside cost_usd 0.058).
