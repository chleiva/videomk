# The long hold at the end, and the picture name line on a clip (R499, R500; 4 Dec 2026)

Two things seen in the deploy round 3 verification (`docs/DEPLOY_LOG_2026-12-04b.md`, QA videos D `cf3bc217` and E `877499c6`). Investigated from the saved plans and
timelines (`plan_r1.json`, `timeline_r1.json` read from the QA bucket; no model, no render, USD 0). Nothing was changed in code: both are by design today, and the better
behaviour needs an owner or lead decision (below).

## R499: "bakery worker shaping dough" on the first clip of video D

**What it is.** The editorial style's lower third (R426, `engine/style_plan.assign`, drawn by `engine/overlays.py`): every `image` and `clip` scene from the system's own
pictures gets a short name line from the planner's `alt` (`style_plan.label_of`: cut at the first comma or dash, at most `label_words` words). The planner wrote
`alt: "bakery worker shaping dough near glowing ovens"`; the label is its first four words. Intended, not a metadata leak: the same strap says "Illustrative image" on the
gallery and the coffee picture (R430/R440).

**Why it looks wrong here.**

1. In a promo for one named bakery (and in script mode, where the creator wrote every word), a documentary-style name line over stock footage reads like a file description and
   says "this is a generic bakery worker", against the creator's message.
2. For a CLIP the label is not checked against the footage's own record: the checks of R440/R451/R464/R487 (`label_conflict`, `stage_label`, `people_label`,
   `supported_label`) run only when the scene carries `pic_meta` / `pic_caption`, which pictures get from the sourcing record and clips do not (D's clip props in the timeline:
   `alt`, `asset`, `credit`, `overlay`). The Pixabay record of this clip ("dough, woman, working, ... baker, bakery") supports it; another clip could get an unsupported name.

**Options (decision needed; each is small, deterministic and testable on recorded timelines):**

* (a) No picture name lines in script mode, and none in videos that use the `product-marketing` guide (a promo names the business, not the stock picture). The
  "Illustrative image" notice stays.
* (b) Clips get the same `supported_label` check as photographs, reading the clip's ledger title as its record (`media.ledger.title`).
* (c) Both. Recommended: (c).

## R500: one thing held on screen at the end for a long time

**Measured (saved timelines):**

| Video | Asked | Speech (Polly, measured) | Words | Last scene | After the last word | Why |
|---|---|---|---|---|---|---|
| E "Why do cats purr? 30 seconds" | 30 s | 19.76 s (6.02 + 6.47 + 7.27) | 56 (budget 58) | 17.59 to 30.40 s | **5.15 s** (tail 0.55 + its share of the stretch 1.6 + end hold 1.6 + outro 1.4), then the closing card | the timeline stretch (`timeline.stretch_to`) |
| D script mode, 90 words | (the text's own, 33 s) | 28.87 s | 90 | 24.45 to 33.12 s | 1.95 s (tail 0.55 + outro 1.4) | no stretch (script mode) |

**Video D is not padding.** "Mill Street" is the last scene's big word (`word` prop) over a narrated 8.67 s scene ("Come in for a coffee ... open every day until six"),
held for the whole scene by design; only 1.95 s follow the last word, then the closing card. Script mode never stretches (`timeline_handler.fixed_text`).

**Video E is the stretch.** The words fit their budget (56 of 58) and the speech estimate was right (20.46 s estimated, 19.76 s measured: `length.estimate_speech` is about
4 % high). But the short-form budget (`plan.expected_words(0.5)` = 58 words) gives about 20 s of speech, and the timeline's overhead (0.40 s lead + 0.55 s tail per scene, 1.4 s
outro) brings the video to 24.0 s: 6.4 s short of 30.4 s (30 s + the 0.4 s margin). `stretch_to` puts at most 1.6 s on each spoken scene (4.8 s) and the remaining 1.6 s on the
last scene (under `MAX_END_FREEZE` 2.5 s). The English and Spanish budgets are deliberately not lengthened by a model (`length.EXTEND_FITTED`: "they come out a little short
by design, held 1 to 1.6 s a scene"); that design was fitted on longer videos with many scenes. With three scenes the shortfall has few places to go, and the last caption
("Same sound, different messages.") stays up about 8 s with music only for the last 5 s.

**Options, with E's numbers:**

| Option | After the last word | Length | Notes |
|---|---|---|---|
| Today | 5.15 s | 30.4 s | |
| A. The last caption clears 0.6 s after its last word (the recording path's `LINGER_S`); picture and music stay | 5.15 s, no frozen caption | 30.4 s | caption layer of the render: a render change (cached segments), needs a render check, not done here |
| B. No end freeze when the stretch passes 1 s a scene: spread it all over the spoken scenes (`MAX_END_FREEZE` only for longer videos) | 4.1 s | 30.4 s | small (`stretch_to`), but each scene then holds 2.1 s after its words |
| C. Slice 6's 10 % rule in the timeline: stretch only to 90 % of the asked length when the script is short, with the record's `script_length_off` line ("a little shorter than you asked (27 s for 30 s)") | 3.1 s | 27.4 s | changes the rule "a video is never shorter than the length asked" (`stretch_to`); price unchanged (started minutes); owner decision |
| D. Short-form English budget about 15 % higher (a 30 s video: about 67 words, the speech then fills about 23.7 s) | about 2.8 s | 30.4 s | the root; a prompt number (`plan.expected_words` for `is_short`), needs a small paid check of 3 to 5 videos before it ships |

**Recommendation:** D as the root fix (with a lead-approved paid check: about USD 0.07 a 30 s video, 3 videos = about USD 0.21), and A for any shortfall that remains.
B and C are not recommended on their own (B moves the hold to every scene; C needs the owner). Not implemented here: none of these is both small and safe without a render check
or a paid check, and the R492 first-video gate (which measures against the timeline's own word times) is unaffected today.

## Built (4 Dec 2026, lead decisions; on main, NOT deployed, USD 0)

The lead decided R499 (c) and R500 (1) + (2) on 4 Dec 2026. All deterministic, tested in `backend/tests/test_end_hold_labels_r499_r500.py` (33 tests) and against the existing
label, timeline, length, first-gate (R492) and calm golden suites (1867 passed, no pin re-recorded: none changed).

### R499 (c)

1. **No name lines** in a script-mode video (`plan.script_mode.mode == "creator_text"`) and in a video made with the `product-marketing` guide (`plan.skills`):
   `engine/style_plan.no_name_lines`. The system's images and clips get no planner-written strap; the "Illustrative image" notice of a second choice stays (it is not a name).
   No knob: it rides on the visual style (`visual_style_on`) like every lower third. Video D replayed: the clip strap "bakery worker shaping dough" is gone.
2. **Clips are held to their own record**: with `sourcing_v2_on` (like the photograph checks of R440/R451/R464/R487), a clip's name line is checked with
   `qa_defects_r487.supported_label` against the clip's ledger title(s) read from its beat's media in the plan (`style_plan.clip_record`: Pixabay's tags, Pexels'/NASA's title, every clip
   of a montage). A label the record does not support is **dropped** (never swapped for the tags: tags are no name). Example: "Eiffel Tower at night" over a clip tagged
   "paris, night, city, lights" shows no strap; "Golden Gate Bridge in fog" over "golden gate bridge, san francisco, fog" keeps it. A clip without a ledger title is not judged.
   As with photographs, only the capitalised names of a label are judged (a lowercase phrase such as "bakery worker shaping dough" names nothing and passes).
   The clip's scene props are unchanged (no `pic_meta` added), so clip chunk hashes only change where the strap itself changes.

### R500 (1): short-form budget about 15 % higher (knob `short_budget_up_on`, OFF) -- SUPERSEDED

**Superseded on 4 Dec 2026 by "R500 (1), measured rate" below: the flat x1.15 failed its QA check (deploy log 04c). The knob keeps its name; what it switches on is now the measured budget.**

`engine/plan.expected_words` multiplies the short-form budget by `SHORT_BUDGET_UP` = 1.15 for an English or Spanish video under a minute with no uploaded photos, when the knob is on
(`plan.short_budget_up`). The writer's target, the "too short" repair (`length_problem`), the "too long" repair (`long_problem`) and the v3 stages all read `expected_words`, so they move
together and a script written to the budget is never refused. Other languages (lengthened by `length.extend_script`), photo videos and videos of a minute or more are untouched.

| Asked | Words today | With the knob | Speech at 2.63 / 2.83 w/s (median / video E) | Before the stretch | Longest accepted (x1.08) at 2.63 w/s |
|---|---|---|---|---|---|
| 15 s | 26 | 30 | 11.4 / 10.6 s | 14.7 / 13.9 s | 15.5 s (+3 %) |
| 30 s | 58 | 66 | 25.1 / 23.3 s | 29.4 / 27.6 s | 31.3 s (+4 %) |
| 45 s | 89 | 103 | 39.2 / 36.4 s | 44.4 / 41.6 s | 47.4 s (+5 %) |

The video length is unchanged: the timeline still stretches to the asked length, and `length.fit_script` still cuts a script estimated past 3 %, `tighten` and `overrun` past 5 %. The
tests pin: the knob off is byte for byte the old table; at the budget the stretch makes up less than 10 %; the longest script the length check accepts stays inside the asked length + 10 %;
a 66-word 30 s script passes both repairs and is not cut. Flip (after deploy and the paid check below): `plans_admin.py config set short_budget_up_on true`.

### R500 (2): the last caption clears after its last word

`engine/timeline.mark_caption_clear` writes `cap_clear: true` on the LAST spoken scene of a video (not a silent, voiceless or recording-led one). The caption drawer
(`engine/scenes/captions.draw_captions`, calm renderer and the dynamic renderer's calm captions) then fades the caption out over 0.2 s starting 0.6 s after the last word
(`CLEAR_AFTER_S`, the recording path's `LINGER_S`). The picture, the music, the big word ("Mill Street" in D stays: it is the scene's own word) and the length are unchanged.
The key enters the chunk fingerprint only when present, so only the final chunk of a new video re-renders; every scene and timeline without the mark (all calm golden pins) is byte for byte
what it was. The R492 first-video gate measures speech, not captions: unaffected. Video E with it: the caption "Same sound, different messages." leaves 0.6 s after "messages." instead of
staying about 8 s.

### The paid check for R500 (1) of the first try (run on QA in round 4: FAILED, see the deploy log 04c; the re-check of the measured budget is at the end of this document)

Three short videos on QA, one after the other (never in parallel, no retries), planner v3, look auto, no uploads, captions on, default voice:

| # | Prompt (word for word) | Language | Length |
|---|---|---|---|
| 1 | `Why do cats purr? 30 seconds` (video E's prompt) | en | 30 s |
| 2 | `How do bees make honey? A short explainer.` | en | 45 s |
| 3 | `¿Por qué el cielo es azul? Explicación corta.` | es | 30 s |

Before: `plans_admin.py config show` (knob `short_budget_up_on` true on QA, nothing else changed). For each video read the saved `plan_r1.json` and `timeline_r1.json` (read-only) and record:

* **words**: spoken words of the plan against `expected_words` (66 / 103 / 66): the script must pass the plan step without a length failure (no `length_problem` / `long_problem` left
  after the repair rounds, no `GateFailed`, status COMPLETE);
* **speech seconds**: sum of the beats' measured `media.duration` against the asked length: expect about 0.75 to 0.85 of it (today 0.66 for E);
* **natural length before the stretch**: speech + 0.95 s a spoken beat + 1.4 s; **stretch per scene** (`timeline.duration` minus that, shared over the spoken scenes): expect under 1 s a scene and
  no end freeze;
* **length**: `timeline.duration` within the asked length +10 % (and never under it: the stretch);
* **after the last word**: last scene's duration minus its last word's end: expect about 2 to 3 s (E today 5.15 s), and the caption gone 0.6 s after the last word on the final frames
  (one still at last word + 1 s);
* **fit_script cuts** (`plan.length_cut` or the `length_cut` delivery line): none expected;
* **spend**: `cost_usd + c_render + c_stt + c_vidup + c_brief` per video; stop at USD 0.30.

Pass: all three COMPLETE with no validator failure, length within +10 %, speech share at least 0.75, after-the-last-word under 3.5 s. Fail on any: leave the knob off and report the numbers.
Record with `scripts/record_test_run.py --manual --label r500-short-budget-qa --result pass|fail --notes "<the table and the spend>"`.

## R500 (1), measured rate (4 Dec 2026, after the round 4 QA check; on main, NOT deployed, knob `short_budget_up_on` still OFF, USD 0)

**What failed.** The round 4 check with the flat x1.15 (`docs/DEPLOY_LOG_2026-12-04c.md` section 4): speech share 0.704 (cats en 30 s, 64 of 66 words), 0.771 (bees en 45 s, 97/103), 0.700 (sky es 30 s,
67/66 and "The script was lengthened"); length +1 %; after the last word 3.02 / 2.91 / 3.94 s. **Root cause:** the budget counted 2.4 words a second x 0.94 (calibration) x 1.15 = 2.6 words a
second, but a SHORT explainer is said faster: the 174-video median 2.63 (`length.WORDS_PER_S["en"]`) is of long videos. The writer did land on its count (0.94 to 0.97 of it): the count was too small.

**Measured rates** (saved QA plans, words / seconds of the beats' measured media, plain speech; `backend/tests/fixtures/r500_budget/qa_round4_plans.json`):

| Video | Voice | Words | Speech | Words a second |
|---|---|---|---|---|
| V5 cats 30 s | Amy | 64 | 21.13 s | 3.03 |
| V6 bees 45 s | Amy | 97 | 34.70 s | 2.80 |
| V1 bakery (script) | Amy | 90 | 28.99 s | 3.10 |
| V3 cats, faster | Amy | 69 | 22.53 s before the x1.15 stretch (19.59 s after) | 3.06 |
| round 3 video E | Amy | 56 | 19.76 s | 2.83 |
| V7 sky es 30 s | Sergio | 67 | 21.01 s | 3.19 |
| (length.py note) | Carlos | | | 3.02 |

**The new budget** (`engine/plan.measured_short_words`, used by `expected_words` only when the knob is on, the video is short-form, English or Spanish, and has no uploaded photos):

* `SHORT_WORDS_PER_S` = **en 3.15** since the round 5 re-check (see "R500 round 5" below; it was 3.0, Amy's round 4 median 3.03 rounded down), **es 3.2** (Sergio, Spain's default, 3.19). Per language, as asked: Ruth is fitted 2 % faster than Amy by characters; Carlos
  (3.02) and Lupe (the Latin American default, about 8 % slower by her character fit) get a slightly fuller script, which the cap keeps uncut.
* speech asked = min(`SHORT_SPEECH_SHARE` **0.80** x the length, cap); cap = (length x `length.CUT_ABOVE` 1.03 - (expected beats **+ 1**) x 0.95 s - 1.4 s fade) / `SHORT_ESTIMATE_MARGIN` **1.05** (the
  character estimate of `fit_script` runs up to 5 % over Amy's measured speech: measured / estimated 0.949 to 0.993 on V1, V3, V5, V6). So a script at the count in one more beat than asked is
  not cut. The writer lands at 0.94 to 0.97 of its count, so the speech fills about 0.76 to 0.80.
* words = speech asked x the rate x the pace tempo (`pace_on`: Faster x1.15, Slower /1.15; no narration keeps the narrated count).
* The writer's count, `length_problem` / `long_problem`, the v3 stage repairs, `length_budget`, the deterministic shed and the 10 % ladder all read `expected_words`: one number.
* `length.extend_script` treats Sergio and Carlos as fitted while the measured budget applies (`n_photos` passed by the v3 director): no lengthening call, no "The script was lengthened".
  A photo video, another language or a video of a minute or more: as before.
* Knob off: the table of before, byte for byte (pinned).

| Asked | Before (knob off) | Flat x1.15 (failed) | en 3.0 (round 5, missed by 0.003) | **Measured, en 3.15** | **Measured, es** | Faster en / es | Slower en / es |
|---|---|---|---|---|---|---|---|
| 15 s | 26 | 30 | 32 | **33** (cap: 10.7 s of speech) | **34** | 38 / 39 | 29 / 29 |
| 30 s | 58 | 66 | 72 | **75** (24.0 s x 3.15 = 75.6) | **76** | 86 / 88 | 65 / 66 |
| 45 s | 89 | 103 | 108 | **113** (36.0 s x 3.15 = 113.4) | **115** | 130 / 132 | 98 / 100 |

15 s cannot reach 0.80: the pauses of three beats and the fade are a third of it (the cap); its share is about 0.68 to 0.71. The QA criteria are for 30 and 45 s.

**Replayed on the saved QA videos** (`backend/tests/test_r500_measured_budget.py`; this table is of en 3.0, the round 5 replay with en 3.15 is below): the real timeline builder on the saved plans reproduces the QA timelines exactly (30.4 / 45.4 / 30.4 s,
3.02 / 2.91 / 3.94 s after the last word, every scene duration). Then each video is written to the new count at the writer's measured landing (each beat keeps its share, its own words and its
voice's measured seconds a word):

| Video | Words | Speech share | Length | After the last word (QA was) | length_cut | lengthened |
|---|---|---|---|---|---|---|
| cats en 30 s | 69 of 72 | 0.76 | 30.4 s | 2.81 s (3.02) | none | no |
| bees en 45 s | 101 of 108 | 0.80 | 45.4 s | 2.86 s (2.91) | none | no |
| sky es 30 s (Sergio) | 72 of 76 | 0.75 | 30.4 s | 3.39 s (3.94) | none | no (it was, with the knob off) |
| cats faster (V3, Amy x1.15) | 78 of 82 | 0.74 (0.78 at the count; it was 0.65) | 30.4 s | under 3.5 s | none | no |

At the count itself: share 0.79 to 0.86, no cut, except the long-word bees text in 5 beats (one more than asked), whose estimate (46.4 s) passes the cut line (46.35 s) by 0.05 s: one sentence
would go (pinned; the writer lands at 0.94, where nothing is cut). The longest script the check accepts (x1.08) at the slowest measured rate (Amy 2.80, Carlos 3.02) ends inside the length + 10 %.

**The Spanish end hold (3.94 s) has the same cause, not the end padding:** V7's speech was 21.0 s in 3 scenes, 5.14 s short of 30.4 s; each scene got the most stretch (1.6 s) and the last 0.35 s
more: 0.55 tail + 1.6 + 0.35 + 1.4 fade = 3.9 s. The fixed end padding alone (tail + fade) is 1.95 s. Filled to the new count it is 3.39 s (projection). It is the case closest to the limit (3 beats,
the stretch shared by fewer scenes); if the paid check lands it over 3.5 s, the remaining lever is the timeline (option A/B above: a render change), not the budget.

### R500 round 5: en 3.15 (4 Dec 2026; on main, NOT deployed, knob `short_budget_up_on` still OFF, USD 0)

The round 5 re-check (`docs/DEPLOY_LOG_2026-12-04d.md` section A) passed every criterion but one number: the cats video (en 30 s) wrote 72 of 72 words, Amy read them at **3.21** words a
second, speech 22.42 s, share **0.747** against the 0.75 floor. Bees (en 45 s) 108/108, 0.830; sky (es 30 s, Sergio) 77/76, 0.774; after the last word 2.69 / 2.70 / 2.47 s; no cut, no
lengthening. The lead moved the English rate to **3.15** (Spanish stays 3.2). The new counts are in the table above (30 s English: **75**; the speech asked, 24.0 s, and the cap are
unchanged; only the words a second move).

**Replayed** (`backend/tests/fixtures/r500_budget/qa_round5_plans.json`, the round 5 plans and timelines read-only; the builder reproduces every scene duration and the time after the last word).
Round 5's writer landed on its count, so each video is written to the new count with its own words and its voice's measured seconds a word:

| Video | Words (new count) | Speech share | Length | After the last word (QA was) | length_cut | lengthened |
|---|---|---|---|---|---|---|
| cats en 30 s | 75 (72) | **0.779** (0.747) | 30.4 s | 2.71 s (2.69) | none (none up to 78 words, +4 %) | no |
| bees en 45 s | 113 (108) | 0.869 (0.830) | 45.4 s | 2.52 s (2.70) | none (none up to 117 words) | no |
| sky es 30 s (Sergio) | 76 (76, unchanged) | 0.763 (0.774 at 77 words) | 30.4 s | 2.78 s (2.47) | none | no |

Bees and the Spanish video are not pushed into a cut or a lengthening and stay well under 3.5 s after the last word. Residual risks, pinned in the tests and stated plainly:
* the round 4 texts (slower: Amy 2.80 to 3.03 words a second, longer words) written to the EXACT new count lose one sentence to `fit_script` (cats V5 in 4 beats: 31.8 s estimated against the
  30.9 s cut line; bees V6 in 5 beats: 47.9 s against 46.35 s, as before at 108). At the writer's round 4 landing (0.94 to 0.97 of the count) nothing is cut;
* the longest script the length check accepts (x1.08, 81 words) at Amy's slowest rate (2.80) is 33.2 s before the cut at 30 s, +10.6 % (the cut then brings it to 1.03 by its estimate);
* a writer landing at 0.94 of the new count on the cats text (70 words) gives 0.728: the rate cannot fix a low landing (that is the share).

### Re-check after deploy (lead; paid; QA only; ONE video since round 5, cap USD 0.12, expected about USD 0.08)

**From round 5 on the re-check is the cats video only** (bees and the Spanish video passed in round 5 and the Spanish count does not change). Deploy main to QA, set the knob, make video 1
below with the same settings, read the same numbers, apply the same pass rule, set the knob back to false. Expected count: **75** (`int(24.0 x 3.15)`). The three-video procedure below is
kept for reference (round 5 ran it with the counts 72 / 108 / 76).

Before: deploy main to QA; `plans_admin.py config show --stage qa`; `plans_admin.py config set short_budget_up_on true --stage qa` (nothing else changed; `pace_on` may stay as it is, the three prompts
do not ask for a pace). Three videos, one after the other (never in parallel, no retry), the round 3/4 throwaway QA user (test credits, excluded from margins), planner v3, look auto, no uploads,
captions on, default voice, the SAME prompts and lengths as round 4:

| # | Prompt (word for word) | Language | Length | Count to expect |
|---|---|---|---|---|
| 1 | `Why do cats purr? 30 seconds` | en | 30 s | **75** (72 in round 5) |
| 2 | `How do bees make honey? A short explainer.` | en | 45 s | 113 (108 in round 5; not re-run) |
| 3 | `¿Por qué el cielo es azul? Explicación corta.` | es | 30 s | 76 (Sergio for a European region; Lupe elsewhere: note which; not re-run) |

For each, from the saved `plan_r1.json` and `timeline_r1.json` (read-only) record: words (sum of the beats' narration) against the count; speech = sum of the beats' `media.duration`; **speech share** =
speech / asked length; **length** = `timeline.duration`; **after the last word** = the last spoken scene's duration minus its last word's end (scene time); `plan.length_cut` / the `length_cut`
delivery line; the `length_extended` delivery line ("The script was lengthened"); status; spend = `cost_usd + c_render + c_stt + c_vidup + c_brief`.

**Pass** (the cats video; all three in round 5): COMPLETE with no validator failure; speech share **>= 0.75**; length within the asked length **+10 %** (and not under it); after the last word **< 3.5 s**; **no** `length_cut` and
**no** "lengthened". Fail on any: `plans_admin.py config set short_budget_up_on false --stage qa` and report the table; the replay test file shows which constant to move (a voice faster than 3.2
words a second in Spanish or 3.15 in English means the rate; a writer landing under 0.94 means the share). Record with
`scripts/record_test_run.py --manual --label r500-measured-budget-qa --result pass|fail --notes "<the table and the spend>" --artifact <the stills>`. Production only after a pass.

## R503: a file's name as a picture's name line (4 Dec 2026; on main, NOT deployed, no knob, USD 0)

QA video V3 (deploy log 04c) showed "2014-10-18 Suckling His Blankey" over a cat. It is not the creator's file: it is the record title of an Openverse/Wikimedia photograph (its uploader's
date-prefixed file name, `ledger.title` -> `pic_meta`). The planner's label "Cat kneading a blanket" was judged unsupported by R487 (the capital C of "Cat" reads as a name the record does not
contain) and R487's fallback, the record's own title (`qa_defects_r487.record_label`), only refused 5-digit runs and underscores.

Fix: `engine/qa_defects_r440.raw_title`: a date opening or closing a title or written with underscores, camera and phone file names (IMG_, DSC, DSCN, PXL_, VID_, MVIMG, GOPR, DJI ...),
WhatsApp/Screenshot names, a file extension inside a title, camera and phone models (Canon EOS 5D, Nikon D750, iPhone 12, Samsung Galaxy S21). Used by `real_caption` (R440), `record_label`
(R487, after the archive id is cut) and as a last guard in `style_plan.assign` before any strap is drawn. A descriptive file name is judged without its extension ("Golden Gate Bridge at
night.jpg" stays a label). The creator's own photos get no name lines (`not own`), so a caption the creator wrote is not touched. V3 replayed: no strap on that picture (none is better than a
file name). Open (R487, not changed here): a sentence-initial capital in the planner's label ("Cat") is judged as a name. Tests: `backend/tests/test_raw_photo_titles_r503.py` (50).

## R504: stock-clip name lines (4 Dec 2026, after deploy round 5; on main, NOT deployed, no new knob (rides on `sourcing_v2_on` like R499 (2)), USD 0)

Round 5 (deploy log 04d section 4) showed stock clips carrying the planner's lower-case description as a name line: "close view of a sleeping cat breathing gently" (A1), "campo abierto bajo cielo
despejado" (A3), "Domestic cat resting on a person's lap" and "Calm cat being gently petted on a sofa" (B1). R499 (2) held a clip's label to its ledger record, but a description names nothing,
so nothing was left to check and it passed.

Lead decision: a stock clip shows a name line **only** when the label is a **proper name** its own record supports. `engine/qa_defects_r487.proper_names` (a capitalised run that is not a
lone sentence-initial capital, "Golden Gate Bridge", "Longs Peak", "Torre Eiffel", an acronym; a lone first capital counts only when the record itself writes it with a capital, "Colorado" in
"Lenticular cloud over Longs Peak, Colorado") and `clip_name_supported` (that name, and every naming word of the label, stands in the clip's ledger titles: one clip or all clips of a montage;
the record's tags in small letters support a name but never make a description one). `engine/style_plan.assign`: a clip whose label fails is drawn with no name line, never swapped for the record's
words; a clip without a record gets none either (it was "not judged"). Unchanged: photographs (their R440/R451/R464/R487/R503 rules: round 5's "puesta de sol roja en el mar" photo strap stays),
the "Illustrative image" notice, the creator's own clips (never a strap), script mode and promos (no names, R499), and everything with `sourcing_v2_on` off.
Tests: `backend/tests/test_clip_name_lines_r504.py` (round 5's clip labels and ledger titles), and the R499 / R503 tests updated where they pinned a clip description being shown.

## R500 re-check after deploy: cats video, en 3.15 (4 Dec 2026, QA at `ea8c58f0`): **PASS**

`short_budget_up_on` set true on QA for this one video (the plan records `ai.short_budget_up_on: true`) and back to false right after; production not touched (knob not stored there).
One video, the round 3/4 throwaway QA test user, planner v3, look auto, no uploads, captions on, default voice, 16:9 720p, no retry.

| Prompt | Video | Words / count | Voice | Speech | Share | Length | After the last word | length_cut / lengthened | USD |
|---|---|---|---|---|---|---|---|---|---|
| Why do cats purr? 30 seconds (en 30 s) | `ea41c8fa-4487-57f9-ac90-a4e40d4cae52` | 73 / 75 (0.973) | Amy | 24.95 s | **0.832** | 30.4 s (+1.3 %) | 2.05 s | none / none | 0.0738 |

COMPLETE, 984 frames = 32.8 s x 30 (30.4 s + the 2.4 s VideoMK card). Amy read at 2.93 words a second (round 5: 3.21), 4 beats, scenes stat / image / clip / image. The last caption
("Next time, check the rest of the cat.") is on screen 0.3 s before the last word ends and cleared 1 s after it (`cap_clear` on the last spoken scene; stills in the evidence record).
Delivery: `as_asked`, one line, "Language: English / The video is narrated in English." (es: "Idioma: inglés / El video está narrado en inglés."); no duplicates, no missing title or line.
Spend: cost_usd 0.0546 + c_render 0.0185 + c_brief 0.0008 (c_stt, c_vidup 0) = **USD 0.0738** (cap 0.12). Evidence: `r500-cats-recheck-qa` (pass). Production switch: the lead's decision.
