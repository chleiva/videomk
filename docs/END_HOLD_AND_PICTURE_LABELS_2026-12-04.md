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

### R500 (1): short-form budget about 15 % higher (knob `short_budget_up_on`, OFF)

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

### The paid check for R500 (1): run ONLY after the lead has deployed and flipped the knob on QA (cap USD 0.30; about USD 0.21)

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
