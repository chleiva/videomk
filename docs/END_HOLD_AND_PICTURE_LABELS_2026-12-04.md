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
