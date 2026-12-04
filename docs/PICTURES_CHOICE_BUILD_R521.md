# R521: the creator's picture choice, built on the server (Pictures On / Off / Auto)

Date 4 Dec 2026. Tracker row R521. Builds the design of docs/PICTURES_CHOICE_REVIEW_R519.md, which the owner approved on 4 Dec 2026, with the
root causes of docs/EVAL_VIDEO_AI_NEWS_R516.md. Offline phase: **USD 0** (no model, speech, image or render call; no deploy; no knob changed on any
stage; no mobile file). The live experiment (USD 2.00 owner budget) is prepared in section 7, not run.

## 1. The owner's decisions, as built

| # | Decision (4 Dec 2026) | Where in code |
|---|---|---|
| 1 | The planner's "does this topic need pictures?" decides only on Auto; pictures chosen = delivered, no question; no pictures = none | `common/pictures_choice.settle`; `engine/v3/director.py` (the S0 `visual` flag only picks the tier) |
| 2 | Auto = pictures for every real-look topic (1 scene in 2 for news and ideas, 2 in 3 for visual topics); off only for a short code list (code tutorial, maths derivation, the creator's own slides, a fixed quote) | `pictures_choice.TIERS`, `off_reason` |
| 3 | Off keeps our drawn charts, maps, diagrams, icons and the moving background; drops photos, clips, web images, generated illustrations; attached media wins over Off with a note | `pictures_choice.enforce_off`, the menu (`Case.images/clips = False`), `asked` (`own_media_wins`) |
| 4 | Real = pictures On on the server (API id stays `real`); Mix keeps working, its real scenes follow the On rule | `pictures_choice._form` (Real tile, Mix, stock ingredients); the floor counts a Mix's boards |
| 5 | Real company logos descoped: never found, fetched or drawn | `engine/picture_sources.py` (`REFUSED`: logo services and general web image search), the prompts ("never a company logo") |
| 6 | No generated pictures of real people or of the news event as if real | the prompts, the clip menu line for web videos, the "Illustration" / "Illustrative footage" labels |

## 2. The knob

ONE knob, `pictures_choice_on` (`common/plans.py`, stage default `PLANS_PICTURES_CHOICE_DEFAULT` in `backend/plans_feature.py`: **"1" on QA, "0" in
production**; `scripts/plans_admin.py` both places; `common/ai_knobs.BOOL`; `backend/env_parity.json` decision `align`, docs/ENV_PARITY.md regenerated).
It travels like every `ai_*` knob: launcher config -> the request's `ai` -> the plan step -> the stored plan -> the beat and timeline steps.

**Knob off = byte for byte today's code**, proven by a golden made on the code BEFORE this change (section 5): the s1 prompt and schema, the scene menu,
the craft guide, the beat-sheet problems for the AI-news and the three liked videos (with and without the visual flag), the look measure and enforce
record, the delivery entries, the brief for five prompts and four forms, the look parse and the price all hash the same. Nothing in the launcher
reads the `pictures` field with the knob off (it is ignored as any unknown field always was).

## 3. What the server now does, row by row (the R519 table)

| Creator's choice | Resolved | What the planner is told and checked | Tests |
|---|---|---|---|
| **Auto**, nothing said, news / ideas topic (AI news) | **On, tier news (1 in 2)**, why `auto_news` | the PICTURES ON note (1 in 2, a picture in the first two beats, never 3 in a row, numbers and ideas on a picture of their subject), `visual` {evidence, subject} on every beat, the floor in the repair rounds, generic clips again in a web video | `test_row_auto_news_topic_gets_pictures_one_in_two`, the AI-news replays |
| **Auto**, visual topic (Silk Road, Apollo) | On, tier visual (2 in 3) | R430's own VISUAL TOPIC note, unchanged, plus the `visual` field sentence | `test_row_auto_visual_topic...`, the liked-videos test |
| **Auto**, the short list | **Off**, why `code_tutorial` / `maths_derivation` / `own_slides` / `fixed_quote` | as Off below; the record says why | `test_auto_switches_pictures_off_only_for_the_short_code_list` |
| **Real** tile | **On** (by `real`), whatever S0 says | as Auto On; the tier from S0 | `test_row_real_tile_is_pictures_on...` |
| **Real**, N photos per minute (API) | On | N stays a ceiling for stock photographs; 0 = no stock photos, the floor is carried by clips, maps, own media, illustrations | `test_row_real_with_photos_per_minute...` |
| **Real**, Stock videos only, web topic | On (by `ingredients`) | stock clips are REOPENED for a web video with pictures On (generic footage, labelled "Illustrative footage", never the event); before, nothing was left | `test_row_real_stock_videos_only_on_a_web_topic_keeps_its_source` |
| **Mix** (Real + sketch) | On (by `mix`) | the floor counts the boards code places; the real scenes follow the On rule | `test_row_mix_real_scenes_follow_the_on_rule_and_boards_count` |
| **Sketch** (whiteboard) | n/a (a look of its own); words "no pictures" = Off: its one real picture per 30 s becomes a board | `test_row_sketch...` |
| **Cartoon** | n/a, untouched | `test_row_cartoon_is_untouched` |
| Words "use real photos", "with lots of photos" (+ 8 more languages) | On (source words, evidence quoted) | as On | `test_the_words_reader`, `test_row_words_real_photos...` |
| Words "no pictures", "only text" (9 languages) | **Off** | no image / gallery / clip / annotated image on the menu, no density note (even for a visual topic), anything left is retyped to our own card by code, no opening photograph | `test_row_words_no_pictures_is_off_even_for_a_visual_topic`, `test_off_drops_only...`, `test_director_with_pictures_off...` |
| **Own photos attached**, Auto | On (by `own_media`); the photo story as before (the floor does not run on own-media videos: they are the pictures) | `test_row_own_photos...` |
| Own photos + words "no pictures" | On, why `own_media_wins`, the refusal kept as `conflict` | `test_row_own_photos_with_auto_and_with_words_off` |
| **Only use my media** | On, own only (`own_media_only` unchanged) | `test_row_own_media_only_is_on` |
| Form Real + words "no pictures" | On (the form wins), `conflict` = the words, reason `form_choice_wins` | `test_form_beats_words...`, `test_the_brief_carries_the_field_only_with_the_knob` |
| Typed field `pictures: "off"` with Real | Off (the typed field is the most specific form choice) | same |

The typed form field `pictures` (`on` / `off` / `auto`; absent = auto; auto is never stored, so the fingerprint of an old request does not move) is
validated by `common/look_choice.parse_pictures` and read by `lambdas/sf_launcher.py` only while the knob is on (400 for any other value). It joins
`video_retry.DRAFT_OPTIONS`, and the resolved rule is stored in the plan (`plan["pictures"]`), so a retry, a resumed plan or an edit keeps it.
Precedence (one function, `pictures_choice.asked`): the typed field > the tile, ingredients and attached media > the words > Auto. The word reader is
deterministic and runs FIRST, whatever the model reading says (the model reader has no picture field; adding one is a later, optional step).

## 4. The planner, the floor and the sourcing

* **The floor as ordinary problems** (`stages.sheet_problems`, field `pictures`, never hard): at least one beat in two (two in three for a visual
  topic) is a picture (image, gallery, clip, map, annotated image, own media; a Mix's boards), one of the first two beats is one, never three beats in
  a row without one. Each problem names ONE beat (plain text types first, charts and numbers last, spread over the video). A floor the rounds did
  not meet never fails a video (`failing_now` leaves it out) and the record says it. **The floor alone buys at most one repair round**; when other
  checks already need a round, the floor rides in it (no extra call: `test_the_floor_alone_buys...`, `test_a_sheet_whose_only_fault_is_the_floor...`).
* **`visual` per beat in the same s1 call** (schema field, required with pictures On): `{evidence: photo | clip | illustration | map | chart | text,
  subject: "<concrete noun phrase>", backdrop?: "<subject>"}`. `backdrop` is optional and unused: room for the owner's "graphic scenes on a relevant
  blurred picture" idea (lead, 4 Dec), not built. The repair patch can set `visual` too. The props stage reads the subject ("Picture subject (photo):
  'London skyline' (search for this...)"), so the sourcing searches for a concrete thing.
* **Web videos**: stock clips reopened with pictures On (`clips_ok` in the director); the clip menu line says generic footage, never the event;
  every such clip carries `pic_kind: illustrative` and is labelled **"Illustrative footage"** (nine languages, `engine/scene_i18n.py`).
* **The ladder** (`engine/picture_sources.py`, one allow-list): own media -> stock and archives (Openverse, Commons, Pexels, Pixabay, Unsplash last,
  NASA, Smithsonian CC0, Library of Congress no-known-restrictions) -> our catalog -> a generic labelled clip -> ONE generated illustration (catalog
  first; at most **3 per video** with the picture rule, `image_ondemand.begin(video_cap=3)`; Max and test accounts only, as always; labelled
  **"Illustration"**) -> only then a text scene over the video's own blurred picture. A test reads every host the engine calls: each is an allowed
  picture source or listed as not one; no general web image search or logo service exists (`include_images` stays False in the research search).
  The R487 / R492 / R512 guards are untouched (their suites pass, section 5).
* **The s1 overshoot (R516 C2, USD 0.10 lost on 292666c3)**: NOT changed. The cut-off call wrote 8,600 tokens with an empty answer: the budget went
  to thinking, not to the beat sheet, so a bigger limit would have paid for more of the same and a smaller one cuts more often. There is no safe
  deterministic fix without measuring the thinking split live; it is listed for the live run (section 7, read `tokens_out` and `stop_reason` of s1).

## 5. Replays and tests (deterministic, USD 0)

| Plan | Before (as made) | Floor today's check | With the floor |
|---|---|---|---|
| AI news 292666c3 (Auto, news tier) | 0 of 9 pictures, 0 % of the time, longest 65.2 s, first picture never, 3 light/dark flips (scorecard script reproduces R516) | the saved first answer FAILS: 0 of 10, need 5, none in the first two, 10 in a row; problems at beats 2, 3, 5, 6, 8 | stand-in writer replay: the floor met after the existing rounds (8 of 10 picture beats: the stand-in also answered the specialised-type beats with photographs; a real writer's choice is unproven until the live run). A writer that ignores the floor: one round, the video is still made, the record says "partial" |
| Silk Road R510 (Auto, visual) | 8 of 9 planned, 7 of 9 shown (81 %, longest 8.1 s) | 0 new problems, both tiers | unchanged; the record says "7 of 9 scenes ... 1 had no safe picture" (beat 2's photograph was not found in R510) |
| Silk Road R490 | 7 of 9 planned (opens on a stat, picture in beat 2) | 0 new problems, both tiers | unchanged |
| Apollo 11 R464 | 6 of 9 (opens on a stat) | 0 new problems, both tiers | unchanged |

Tests: `backend/tests/test_pictures_choice_r521.py` (75: the knob and stage default; the knob-off golden; the words in nine languages and their
precision; the form field; every R519 row; the AI-news floor replay and the stand-in writer; one-round rule; the liked videos; the patch schema and the
props hint; the prompt notes; Off by code; the honest look record and delivery line; the timeline shortfall; the brief field only with the knob; the
host allow-list; illustrations capped, labelled and priced; the price line; the margin report line; the director end to end on the recorded v3
fixture with On, Off and the knob off; the scorecard). The golden: `backend/tests/pictures_choice_r521_golden.py` and
`backend/tests/fixtures/pictures_choice_r521/knob_off_golden.json` (made by running the helper on `git archive 970169ea backend/lambdas`). Evidence
labels: see the tracker row and `test-evidence/` (R521 runs: the new suite, the regression set, each calm pin in its own process, the R440 / R449 /
R451 / R464 / R487 / R492 / R512 suites).

## 6. The honest record

* `plan["pictures"]`: `{asked, source, by, evidence?, conflict?, resolved, tier, share, why, planned: {pictures, beats, need, first_two, longest_run, ok}}`,
  and after the timeline `delivered: {scenes, of, seconds_share, illustrations, longest_without_s, short, floor_ok}`.
* `art_direction.measure` with the knob on: the real look's `share` is the time with a PICTURE (photographs, galleries, clips, maps), never text
  graphics (O9). The look record's `ok` is the floor, `min_share` the tier, and the canned "Real pictures tell this topic best." of an Auto video is
  replaced by a true one: "Shown with real pictures where a safe one exists." / "Told with text and our own graphics, without photographs." (EN/ES).
* One delivery line (`code: pictures_choice`), written at plan time and rewritten by the timeline step from what the video really shows (plan and
  video row): "Pictures On (Real): 7 of 9 scenes, 81 % of the time." / "Pictures On: 0 of 9 scenes ... For some scenes we found no picture that was
  safe and right, so they show text instead." (`partial_no_safe_picture`) / "You asked for no pictures, but your own photos and videos are in the
  video" (`own_media_wins`) / the Auto off reasons. Spanish sentences exist; the asked value inside them ("On (Real)") is still English: a small
  follow-up when the apps get the row. The media stats of the row carry `pictures` (resolved, scenes, of, share, short, illustrations).
* Lead's backlog note (chapter label "Who signed" over a photograph of a government building): a cheap deterministic hook now exists: each picture
  beat carries `visual.subject` (what the writer meant the picture to show). A label or chapter title drawn over a picture can be checked against the
  picture's record OR that subject with the existing `qa_defects_r487.supported_label` matcher; a label supported by neither is dropped (the notice
  stays). Not built here (labels are another agent's area); about half a day with tests on the R487 fixtures.

## 7. Credits (R358)

* Stock pictures, catalog reuse and the extra searches: no line (USD 0.01-0.03 per video, inside today's price, R516).
* **Generated illustrations: a line of their own**, "Illustrations made for ideas that have no photograph" (`credits.line.illustrations`, EN/ES, no
  number in the label): ceil(cap 3 x USD 0.05 / USD 0.15 per credit) = **1 credit at x1 (10 in the app)**, added by `quote_api.with_illustrations`
  from `pictures_choice.illustration_ref` (the quote and Create call the same function). Charged only when the knob is on AND the account can generate
  (Max, test, unlimited: `clip_config.GENERATE_PLANS`; Free and Pro never generate, so they never pay it) AND the request can get one (not a sketch or
  cartoon look, not pictures Off, no own media, not a deck). Up front, at the cap (P90 = the cap until measured): a 1-minute Max video goes from 2 to
  3 credits at x1. **Lead/owner decision**: keep it up front (simple, never under the cost) or move to "charged only when generation ran" (needs a
  post-video debit that does not exist today). **Settled by R533 (owner 4 Dec 2026: "refund it if not generated")**: still charged up front, and when the
  video is ready floor(line x (3 - pictures shown) / 3) comes back once (10/6/3/0 at x10; at x1 only 0 shown returns its 1 credit), ledger reason
  `illustrations_unused`, a delivery line, the label says so: `docs/ILLUSTRATIONS_REFUND_R533.md`.
* `scripts/margin_report.py` ILLUSTRATIONS line: per video with pictures On, generated pictures x USD 0.05 against what the line covers (USD 0.15):
  `ok` / `OVER: raise the line` / no data. Tests pin the price (`test_the_illustrations_price_line`), that the USD per picture equals
  `clip_config.image_price_usd`, and the line.

## 8. What the apps need (separate task; nothing here touches a mobile file)

* Send `pictures: "auto" | "on" | "off"` on Create, the quote and the review (absent = auto). Show the row "Pictures: Auto / On / Off" under the Auto tile
  only (under Real it is On; under Sketch / Cartoon hidden). Off with media attached: the chip disabled ("Your own photos and videos are used").
* Read the price line `illustrations` (label key `credits.line.illustrations`) like the other lines.
* Read the delivery entry `field: pictures, code: pictures_choice` (status applied / adapted, reasons `pictures_on_delivered`,
  `partial_no_safe_picture`, `own_media_wins`, `pictures_off_delivered`, `code_tutorial`, `maths_derivation`, `own_slides`, `fixed_quote`); the server
  words it (`delivery.line`).
* The Real tile rename is copy only; the API id stays `real`. A `capabilities.looks.pictures` block is not added yet (the apps task can add it with
  the row: `{param: "pictures", default: "auto", options: [auto, on, off], shown_when: {looks: ["auto"]}}`).

## 9. The live experiment (prepared, NOT run; owner budget USD 2.00 for this evaluation video, all agents together)

Preconditions: this code deployed to QA by the lead (another agent deploys QA), `pictures_choice_on` true on QA (the stage default; check with
`plans_admin.py config show --stage qa`), the same Max test account as 292666c3, one video at a time, stop at the cap, no retry of a bad run.
Benign inputs only (the account-safety rule): the prompt is the owner's own news request.

| Run | Request (Create body; same options as 292666c3: `aspect "4:5"`, `platform "linkedin"`, `target_minutes 1.0`, `language "en"`, `resolution "1080p"`, captions on, music auto, no media, no documents) | Expected cost |
|---|---|---|
| 0 Baseline | QA `292666c3` itself (already made) | 0 |
| A Fix, fixed words | `prompt`: the 9 narration lines of 292666c3 joined with a blank line between them (section 2 of R516 / `plan_r1_292666c3.json` beats 1-9, word for word), `script_mode: "as_written"`, `look` absent (Auto) | USD 0.20-0.40 (script 0.08-0.12, speech 0.025, render 0.05, picture review 0.02-0.05, up to 3 illustrations 0.15) |
| B Fix, the original prompt | `prompt`: "Explain everything that is happening to AI, you know, check where is the direction for the next upcoming weeks and months. What is new, how AI is shaping the work of people, how AI is shaping the jobs, everything." (word for word), `look` absent | USD 0.30-0.50 (research 0.03, script 0.11-0.21, render 0.05, pictures as A) |
| Reserve | one repeat of B only if A and B disagree, or B at `aspect "9:16"` | up to USD 0.50 |
| **Total** | | about USD 0.55-0.90; worst case with the reserve about 1.40; **hard stop at 2.00** |

Scorecard per run (R516 section 6): run `python backend/scripts/pictures_scorecard_r521.py timeline_r1.json plan_r1.json` (from the video's QA
folder, read only) for lines 1, 2, 3, 5, 8 and the picture record; the lead adds from the video and its row: 4 longest gap without a new element
(ffmpeg frame differences at 10 fps without the caption band; baseline 6.1 s, aim <= 4 s), 6 on-screen words not spoken (aim: every listed item
spoken), 7 named things shown (baseline 0 of 9, aim >= 5), 9 wrong pictures (aim 0: each picture's record supports its label; no logo; no generated
real person or event), 10 cost and credits (row `cost_usd + c_render + c_stt + c_vidup`; aim <= USD 0.30 per 2 credits, or the priced line) and the s1
`tokens_out` / `stop_reason` (the overshoot of section 4), 11 the owner's blind side-by-side rating of 0 / A / B on his phone (decisive). Aims for
1-3: picture share >= 50 %, longest stretch <= 8 s, first picture <= 4 s; the record must say "Pictures: asked Auto - delivered N of M scenes" and,
where a picture was missing, "partial". Record each run with `scripts/record_test_run.py --manual --result pass|fail --notes "<numbers, spend>"
--artifact <scorecard json>`.

## 10. Unproven, and follow-ups

* How a REAL writer answers the floor and the `visual` field (the stand-in proves the mechanics only); how often stock finds a safe picture for an
  abstract subject; the real number of generated illustrations per video (the margin line will show it). All need the live run.
* The model brief reader has no `pictures` field (the keyword reader covers the nine languages; an optional later step).
* Spanish delivery line: the asked value ("On (Real)") is English inside the sentence.
* `media_contract` (O7) and `qa_defects_r440.pacing` (O8) were not changed: with the floor at plan time they check a plan that already asks for
  pictures; their own definitions are unchanged.
* The illustrations price is up front at the cap (section 7): an owner decision.
* Backdrop subjects for graphic scenes (`visual.backdrop`): room only, nothing reads it.
