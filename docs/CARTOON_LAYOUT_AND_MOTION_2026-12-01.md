# Cartoon look: layout v2 and character motion v2 (R306, 1 Dec 2026)

Owner (1 Dec 2026): the proportions of the cartoon look are not good, in landscape and in portrait; the characters must be bigger and better distributed and the content must get more
space; this must be deterministic and not part of the model's work; and the movements of the arms and the body are unnatural.

What this work delivers, behind one knob (`cartoon_layout`, default `v1`: nothing changes until it is flipped):

* a **layout table** (`backend/lambdas/engine/cartoon_layout.py`): a pure function `layout_for(scene, aspect)` that returns rectangles, with quality checks that repair by taking the next
  candidate, never by calling a model;
* **motion v2** (`backend/lambdas/engine/character_gestures.py`, style `v2`): the body takes part, more gestures from a larger library, smoother arm curves, a mouth that follows the letters,
  a personality per character.

No model call, no prompt change, no new AWS resource, no new speech provider. Cartoon stays labelled Experimental (R275).

Pictures (invented content, the drawn ground as backdrop): `docs/cartoon_layout_2026-12-01/before_after_16x9.jpg`, `..._9x16.jpg`, `..._1x1.jpg`, `..._4x5.jpg` (every layout, v1 left, v2
right) and `motion_v1_vs_v2.png` (the curves).

## 1. What exists (read before changing anything)

* The characters ARE rigged: each of the ten has separate vector pieces (head, eyes open and closed, three mouths, torso, upper arm, forearm, five hand shapes, thigh, shin, tail) with pivots
  (`engine/assets/vector_characters/<id>/presenter.json`, `engine/vector_presenter.py`). Arms are two bones posed by ANGLES with joint limits. No new rig was needed.
* Motion v1 (`character_gestures.py`) already had gesture phases (preparation, stroke, hold, return), a breath, blinks at irregular times and a weight shift. Its weakness is not the arm
  solver: it is how LITTLE happens and how little of the body joins in (numbers below).
* Layout v1: over a backdrop the positions come from stored stage plans (`engine/stage_plan.py`), in the plain stage from fixed shares (`presenter._layout_plain`, `group_layout`). The
  person's own photo or video uses the hero stage (`engine/cartoon_hero.py`, R274).
* Speech: Polly. The pipeline keeps WORD timings only; there are no visemes anywhere in the product. Nothing was added.

## 2. Measurements of today (v1)

Instrument: `backend/scripts/r306_cartoon_harness.py` (the real renderer, saved invented scenes, all four shapes, 1 to 3 characters, 9 kinds of content; 216 layouts). Figure height = top of
the head to the feet as a share of the frame height. Content area = share of the frame. Backdrop: the drawn ground.

| Shape | Cast | Figure height v1 | Content area v1 (list of 4 points) | What is wrong |
|---|---|---|---|---|
| 16:9 | 1 | 57.5 % | 33.7 % | card 52 % of the width; 11 % empty at the right edge; a lone speaker with no content stands at x 20 %, the rest of the frame is empty |
| 16:9 | 2 | 49.2 % | 33.7 % | with no content the two stand at the two EDGES with an empty middle |
| 16:9 | 3 | 49.1 % | 30.0 % | |
| 9:16 | 1 | 29.8 % | 18.4 % | the card is 20.6 % of the height; the row beside the figure (60 % of the width, 580 px high) is empty |
| 9:16 | 2 | 25.7 % | 21.0 % | a gap between card and heads; heads counted 14 units taller than they are |
| 9:16 | 3 | 24.5 % | 24.2 % | |
| 1:1 | 1 | 34.1 % | 19.9 % | card over the top of the band, figure small; in the plain stage the card runs OVER the figure's face and the chart's numbers land on its title |
| 1:1 | 2 | 29.5 % | 22.9 % | |
| 1:1 | 3 | 28.0 % | 26.5 % | |
| 4:5 | 1 | 37.7 % | 22.7 % | |
| 4:5 | 2 | 32.6 % | 26.0 % | |
| 4:5 | 3 | 30.9 % | 30.0 % | |

Other measured defects: the points of a card are drawn down to 26 units (v1's floor); portrait is the landscape idea stacked with the same small card; the hero stage's guides are 16 to 24 %
of the height in the tall and square shapes.

Motion v1, one character saying a 9 second line (`motion_stats.csv`, `plot_ines_v1_vs_v2.png`):

| Symptom | v1 number |
|---|---|
| Hands leave rest | 2 gestures and 1 beat in 9 s; one arm at rest 80 % of the time; the hands home for more than 3 s in the middle of the line |
| Stiff torso | weight shift 2.1 units from side to side (0.7 % of the body height); body up/down 0.9 units |
| Breath | chest scale 1.3 %, shoulders do not move |
| Head | 2.0 units up/down in all; never turns; the eyes never leave the viewer (look 0.0) |
| No anticipation or follow-through in the body | the body does not dip before a gesture nor settle after its stroke (0 units) |
| Arm curve | speed profile with corners (trapezoid): forearm jerk 7 550 deg/s3 RMS on one "open" gesture |
| Mouth | sine per syllable: 8.2 shape changes a second, 5 single-frame shapes in 9 s (flicker) |
| Everyone alike | every character uses the same amplitudes and tempo |

Against the 12 principles: staging (small, off-centre), anticipation and follow-through (arms only, not the body), secondary action (none in head and torso while speaking), timing (long
dead stretches), exaggeration (amplitudes under 1 % of the body), appeal (identical characters).

## 3. The layout system (v2)

**Safe band.** From the top margin (+10 or +20 units: under the corner mark and the platform header) to the FEET LINE (8 units above the caption lines; over a backdrop: its stage plan's
ground line). Whole figures stand on that line: nothing is cut by the frame, nothing is behind the captions. 16:9: y 90 to 825; 9:16: 320 to 1390; 1:1 and 4:5: 160 to 837 / 1095.

**Arrangements.** `solo` (no content: the cast centred), `beside` (cast at one side, content takes the rest of the band), `flank` (cast at both sides, content between), `stack` (content
across the top, cast in a row under it: portrait uses the height, it is not a shrunk landscape layout).

**The table** (figure height as a share of the frame height; first entry preferred). 37 numbered layouts (`LAYOUT_NO`). `depth` was added in the second pass (section 11); the before and after table below is the FIRST pass, section 11 has the final numbers for conversations in the tall and square shapes.

| Shape | Cast | No content | With content |
|---|---|---|---|
| 16:9 | 1 | solo 0.66 | beside 0.64 |
| 16:9 | 2 | solo 0.64 | flank 0.56, beside 0.52 |
| 16:9 | 3 | solo 0.60 | beside 0.54, flank 0.52 |
| 9:16 | 1 | solo 0.52 | beside 0.40, stack 0.34 |
| 9:16 | 2 | solo 0.50 | stack 0.29, depth 0.40 |
| 9:16 | 3 | solo 0.38 | stack 0.26, depth 0.36 |
| 1:1 | 1 | solo 0.60 | beside 0.58 |
| 1:1 | 2 | solo 0.58 | flank 0.48, stack 0.36 |
| 1:1 | 3 | solo 0.56 | beside 0.36, stack 0.32, depth 0.46 |
| 4:5 | 1 | solo 0.62 | beside 0.58, stack 0.40 |
| 4:5 | 2 | solo 0.58 | flank 0.44, stack 0.38, depth 0.46 |
| 4:5 | 3 | solo 0.52 | stack 0.34, beside 0.34, depth 0.36 |

**Other numbers.** Edge margin of a silhouette 3 % of the width (9:16: the 130 unit platform column stays free); gap between two characters 1.2 % (5 % when they talk with no content);
gap between a character and the content 2 %; gap between content and heads 1.4 % of the height; the content ends 1.2 % above the feet line. Silhouettes are the MEASURED ones
(`cartoon_hero.SIL`, `ABOVE`), not a nominal box.

**Shape of the content** (width / height): title 0.9 to 3.2, list 0.5 to 2.4, chart 0.85 to 2.6 (at least 620 units wide), picture 0.55 to 2.6, board 0.75 to 2.6. The region is cut to the
shape, never stretched.

**Text.** The size of the points is estimated without a font (`text_size`). Rule: never under 38 units while a smaller character avoids it (v1: 26). Each candidate is tried at 100, 92, 84
and 76 % of its figure height: the characters shrink BEFORE the text does. The other way round, a short card under the characters gives back the height it does not need: the characters are
tried at 160, 145, 130 and 115 % while the words stay at 44 units or more (64 for a title).

**Quality checks** (`problems`, run on every candidate before anything is drawn): figure inside the safe edges; head under the safe top; feet on the line; feet on the backdrop's ground
(`stand_zone.feet_on_ground`); figures do not overlap; a figure never smaller than v1 drew it (`MIN_FIG`); content inside the band; content never over a face or a body; content at least
30 % wide and 15 % high; content area at least v1's (`MIN_AREA`); text size; chart and title minimum width. **Repair:** the next rung, the other side, the next arrangement; among the
candidates that pass, the best score wins (figure height + readable content, the table's order breaks ties). Nothing passes with the minimums: the same without the area and text minimums
(the words first). Still nothing: the v1 layout is drawn. Never a model.

**The person's photo or video** keeps the hero stage (R274). v2 only raises the guides (`HERO_FIG`, cast factor 0.85 against 0.71) and steps them down again until the screen is at least
as large as the v1 screen (`hero_place`). The picture is never smaller than today.

### Before and after (drawn ground, list of four points unless said)

| Shape | Cast | Figure v1 | Figure v2 | Factor | Content v1 | Content v2 | Factor |
|---|---|---|---|---|---|---|---|
| 16:9 | 1 | 57.5 % | 64.0 % | 1.11 | 33.7 % | 51.3 % | 1.52 |
| 16:9 | 2 | 49.2 % | 56.0 % | 1.14 | 33.7 % | 41.9 % | 1.24 |
| 16:9 | 3 | 49.1 % | 54.0 % | 1.10 | 30.0 % | 35.0 % | 1.17 |
| 9:16 | 1 | 29.8 % | 40.0 % | 1.34 | 18.4 % | 33.2 % | 1.80 |
| 9:16 | 2 | 25.7 % | 26.7 % | 1.04 | 21.0 % | 24.0 % | 1.14 |
| 9:16 | 3 | 24.5 % | 26.0 % | 1.06 | 24.2 % | 24.6 % | 1.02 |
| 1:1 | 1 | 34.1 % | 58.0 % | 1.70 | 19.9 % | 41.1 % | 2.07 |
| 1:1 | 2 | 29.5 % | 40.3 % | 1.37 | 22.9 % | 33.5 % | 1.46 |
| 1:1 | 3 | 28.0 % | 30.2 % | 1.08 | 26.5 % | 31.6 % | 1.19 |
| 4:5 | 1 | 37.7 % | 58.0 % | 1.54 | 22.7 % | 41.8 % | 1.84 |
| 4:5 | 2 | 32.6 % | 44.0 % | 1.35 | 26.0 % | 28.6 % | 1.10 |
| 4:5 | 3 | 30.9 % | 31.3 % | 1.01 | 30.0 % | 32.8 % | 1.09 |

No content (the cast talks): 16:9 57.5 / 49.2 / 49.1 % become 66 / 64 / 60 %; 9:16 29.8 / 25.7 / 24.5 % become 52 / 50 / 35 %; 1:1 34.1 / 29.5 / 28.0 % become 60 / 58 / 56 %; 4:5
37.7 / 32.6 / 30.9 % become 62 / 58 / 52 %, centred. With a title or two points under two or three characters in 9:16: 33 to 38 % (v1: 25 %).
Hero stage guides, wide picture: 16:9 47.7 / 32.2 / 34.7 % become 57.2 / 46.2 / 35.2 %; 9:16 22.4 / 21.3 / 23.0 % become 24.7 / 24.5 / 24.7 %; a tall clip in 9:16 with one guide: 31 %
becomes 38 %. Screen areas unchanged.

**First-pass limit.** Portrait with two or three characters AND a full list gained only 2 to 14 %. The second pass (section 11) changes that for two characters; three in 9:16 stay as they are, for the reason given there.

Full tables: `measure_v1.csv`, `measure_v2.csv` (scratchpad, paths at the end).

## 4. The motion system (v2)

Everything is a pure function of (the words and their timings, the character, a seed, the layout's free room): the same input gives the same frames on any machine, in any order of frames.

| Part | v2 | v1 |
|---|---|---|
| Gesture library | wave, count (1 to 3 fingers), compare, shrug, present (open hand toward the content), thumb, open palms, **chop** (a "no", a number of 4 or more, a hard fact), **offer** (one palm held out: "we", "our", "I"), beat | no chop, no offer |
| Scheduler | per sentence, from the text (greeting, ordinal or list, contrast, question, "look/this", praise, strong words, negation, first person), the stroke 60 ms before the word; never the same gesture twice in a row (a running count is one idea); a sentence without a cue gets one of open / present / chop / offer on one of its four most stressed words, a kind its neighbours do not have | the same cues less two; the fill-in was always "open" and only on the single most stressed word |
| Density | up to 22 a minute x energy; the hands rest 0.9 s at least before a fill-in; beats 1.0 s apart on 85 % of the candidates | 13 a minute; 4.0 s; 1.6 s on 60 %; holds were cut and gestures dropped to keep the hands home 30 % of the time |
| Arm curve | minimum-jerk reach (zero speed and acceleration at both ends) with a 5 % wind-up over its first 70 %; overshoot 7 % x energy, settles as exp(-5.5 t)(1 - cos 11 t); peak forearm speed held under 270 deg/s by lengthening the preparation; where the reserved time is too short for that (a hand raised to the head, a gesture that starts from another gesture's pose) the v1 curve is used | trapezoid speed, 3 % wind-up, 4.5 % overshoot |
| Breath | chest 2.2 %, shoulders 0.7 units, head 1.4 units, period 3.7 to 4.3 s per character | 1.3 %, 0, 1.0 |
| Weight shift | 4 to 7 units side to side every 3.6 to 7.2 s / tempo, 1.1 s each; hips out, shoulders counter-lean 0.45 deg per unit, the head stays upright (0.35), the body dips up to 1 unit while the weight travels | 2.2 to 3.8 units every 5 to 10 s |
| Speech rhythm | the head nods and the chest dips on stressed words (never closer than 0.42 s / tempo), with a small alternating tilt (1.3 deg) | nods on gesture strokes only |
| Anticipation, follow-through | the body dips 1.5 units and leans 0.6 deg away as a hand leaves; the stroke lands in the body as a damped spring (1.3 units, exp(-5 t) sin 11 t), the head follows 70 ms later; the body leans 0.9 deg into a held one-handed gesture; the shoulders lift 1.1 units with a raised hand | arms only |
| Eyes and head | a speaker looks at the viewer; at the start of a sentence it may turn to the one it talks to (34 %) or to the content (18 %) for 0.9 to 2.1 s; a listener watches the speaker and glances at the content or the viewer; the eyes get there in 80 ms, the head follows in 380 ms and turns 30 % as far | eyes on the viewer, short random darts |
| Mouth | from the LETTERS of each word and its timing: a e o wide, i u half, m b p closed, other consonants half, vowels twice as long; every shape held at least 2 frames; closes between words only when the gap is over 3 frames | sine per syllable, single-frame shapes |
| Personality (energy, gesture size, tempo) | Inés 1.00 1.00 1.00; David 0.90 0.95 0.95; Priya 1.00 0.95 1.00; Mateo 1.15 1.05 1.05; fox 1.20 1.04 1.15; owl 0.80 0.92 0.85; bear 0.90 1.05 0.80; cat 1.00 0.94 1.05; parrot 1.25 1.05 1.20; turtle 0.72 0.90 0.75 | all 1.00 |
| Limits | shoulder -8 to 80 deg, forearm -130 to 200, wrist 50; lean 4 deg; chin never sinks more than 2.6 units; segment speed under 400 deg/s and acceleration under 4 500 deg/s2 (`engine/arm_check.py`) | same instrument |

Measured on the same 9 s line (Inés): gestures 2 become 3 (wave, count, shrug; the longest stretch with the hands home is under 3.6 s by test); weight shift 2.1 becomes 10.0 units; body
up/down 0.9 becomes 2.6; breath 1.3 % becomes 2.2 %; head 2.0 becomes 2.8 units and it turns (eyes 0 becomes 2.8); forearm jerk on one gesture 7 550 becomes 4 350 deg/s3 (open), 7 640
becomes 4 900 (present), 7 350 becomes 4 140 (shrug), 6 325 becomes 5 920 (count); mouth 8.2 becomes 5.2 changes a second, single-frame shapes 5 become 0.

## 5. Tests (deterministic, no model, USD 0)

`backend/tests/test_cartoon_layout_v2.py`, 144 tests: the knob and its path; a v1 timeline and its chunk hashes are byte for byte what they were (hash values taken on origin/main); the
table for every shape, cast and kind with the numeric targets; 1 500 random scenes never break a geometry rule; a backdrop without ground at one side moves the cast or refuses; the presenter
under v1 and v2; the hero screen never smaller; real frames in four shapes; the arm instrument over every gesture, every ordered pair and every cut (4 characters, over 200 cases each); joint
limits and no teleport on spoken lines; same seed, same poses and the same pixels; jerk under v1's; strokes within 100 ms of their word; no gesture twice in a row and no constant period;
the body takes part; the mouth; three characters do not move alike; v1's gesture plan and arm samples unchanged; golden numbers of 72 layouts
(`tests/fixtures/cartoon_layout/v2_golden.json`); speed. The existing cartoon suites pass unchanged. Runs are in `test-evidence/`.

Two tests of `tests/test_plans.py` (photo limits, 400 against 202) fail on origin/main without this work as well: not touched.

## 6. Performance

Local (Apple silicon, one process, 1080p, the renderer's `_draw_spec`, 210 frames each):

| Scene | v1 ms per frame | v2 ms per frame | Change |
|---|---|---|---|
| 16:9, two characters and a card | 46 | 49 | +7 % |
| 16:9, one character, no content | 32 | 34 | +6 % |
| 9:16, two characters, no content | 33 | 41 | +24 % |
| 9:16, one character and a card | (51 on a warm run) | 51 | about 0 |

A pose costs 0.06 ms in v1 and 0.10 ms in v2. The frame cost follows the PIXELS of the characters: where they are twice as tall (the portrait two-shot with no content) a frame costs a
quarter more; elsewhere 6 to 7 %. The 15 % target holds for scenes with content and not for the talk-only portrait scenes. Not measured on Lambda arm64 (no deploy in this job): see
"Not verified".

## 7. Artwork

No new artwork is needed for this release. What the art cannot do yet, as a precise request for later:

1. **Brows** (2 pieces per character, pivot at the inner end): none exist, so surprise, doubt and emphasis cannot show on the face.
2. **Mouths**: three shapes exist (closed, half, wide). Add four: "o/u" (round), "f/v" (teeth on lip), "l/th" (tongue), "smile closed". Then the letter mapping gets 7 shapes.
3. **Hands**: add "fist", "palm down" and "point with the whole hand, side view" (the chop is drawn with the open hand today).
4. **A three-quarter head** per character (a second head piece): a head that turns is a 30 % slide of the flat head today.
5. **Hair or accessory piece with its own pivot** (Inés's hair, the fox's scarf ends, the owl's ear tufts) for follow-through.
Format as today: one SVG per piece, the pivot in `presenter.json`, drawn at the same scale as the existing pieces.

## 8. Rollout

* The knob: `cartoon_layout` in `common/plans.py` (`v1` default). `scripts/plans_admin.py config set cartoon_layout v2` on a stage: NEW videos carry `cartoon_layout: "v2"` in their plan
  (launcher writes it into the request, the plan step stores it). The timeline copies it only when it is v2; the chunk hash then also carries `CARTOON_V2_VERSION` (`engine/timeline.py`).
  A plan without it is v1: every existing video, its re-renders and its edits are unchanged, and their cached segments stay valid. `RENDER_VERSION` was not touched.
* Local override for stills and tests: environment variable `CARTOON_LAYOUT=v2`.
* Compare on QA: make the same request twice (knob v1, then v2), or re-render a saved plan with `"cartoon_layout": "v2"` added.
* Back: set the knob to `v1`. Videos already made with v2 keep v2 (their plan says so).
* When v2 pixels change: bump `CARTOON_V2_VERSION` and refresh the golden fixture (`R306_WRITE_GOLDEN=1`) after looking at the stills.

## 9. Not verified, not done

* **No real video was made** (spend USD 0.00). The code is not deployed and this job may not deploy or change QA knobs; the two real videos (one 9:16, one 16:9, v1 against v2 on the same
  plan, `c_render` and render time) are owed once the lead deploys the branch to QA and sets the knob.
* Lambda arm64 frame time and chunk cost: not measured (local numbers above).
* Catalog backdrops with a hand-drawn ground mask: the ground check is unit tested with a synthetic mask and with the drawn ground; no catalog package was on this machine, so no still
  over a real catalog backdrop was looked at. A candidate whose feet leave the ground is refused and the v1 stage-plan layout is the last resort.
* The text size check is an estimate (average letter width), not the renderer's own fit.
* The plain stage (no backdrop at all) in 16:9 drew one character from the waist up (78 % of the height visible, legs under the captions); v2 draws the whole figure at 66 %. Every
  cartoon video has at least the drawn ground, so this is rare.
* Motion was judged by instruments and by frame strips, not by a person watching the clips.

## 10. Where the evidence is

Scratchpad `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r306_cartoon/`:
`contact_before_after_<shape>.jpg` (4 sheets), `pairs/` (108 before and after pairs), `before/` and `after/` (432 stills, `measure_v1.csv`, `measure_v2.csv`), `clips/` (4 scenes: v1, v2 and
side by side, 7 s each), `motion/` (`plot_ines_v1_vs_v2.png`, `motion_stats.csv`, the per-frame curves), `tools/` (the scripts; also `backend/scripts/r306_cartoon_harness.py` and
`r306_cartoon_motion.py`).

## 11. Second pass (1 Dec, after the lead's review): conversations with content in the tall and square shapes

Targets set by the lead for portrait with content: the active speaker at least 40 % of the frame height (cast of two) or 34 % (cast of three), content at least 33 % of the frame, no face
under the content.

**New arrangement `depth`.** The active speaker stands in front at the table's height; the listeners stand behind it at 75 % of that size (`LISTEN_K`), 1 % of the frame height higher
on the ground (`DEPTH_RISE`) and partly behind its shoulder. Slots are spaced so that a speaker's body (44 units either side) never covers a listener's face (46 units either side). Every
character keeps its SLOT whoever speaks and the content's rectangle is the same for every speaker (it is sized for the widest the group gets): between two lines only the SIZES change.
A listener is never under 85 % of the smallest figure v1 drew for that cast. The speaker is drawn last, so its gestures are in front; the hands' free room (`presenter.rooms`) already keeps
a gesture off a neighbour.

**The move between scenes** (the cross-fade that was "not verified"). `presenter_policy.link` (v2 timelines only) writes into each scene the props that decided the layout of the scene
before when the same cast was already standing there (`prev_stage`). The scene then starts with its characters exactly where they stood, holds them for 0.20 s (the renderer's 0.4 s
cross-fade is past its middle: no double figures), and moves place and size over 0.38 s with a minimum-jerk ease (`cartoon_layout.MOVE_T0`, `MOVE_S`, `blend_figures`). The
character is rasterised once at its final size and the drawn layer is scaled about the feet; the performance (gestures, hands' room) is the scene's own from its first frame. A change of
speaker is the same move: the new speaker grows, the old one shrinks. Looked at frame by frame: `docs/cartoon_layout_2026-12-01/scene_change_9x16.jpg` (every second frame across a cut
from a talk scene to a card scene). One thing visible there: for about 0.2 s a character still on its way stands over the card that is fading in.

**Measured** (drawn ground; speaker height and content area as shares of the frame; "v2a" = the first pass, where it was measured; "-" = not kept):

| Shape, cast, content | Speaker v1 | v2a | v2 now | Content v1 | v2a | v2 now | Layout | Targets |
|---|---|---|---|---|---|---|---|---|
| 9:16, 2, list | 25.7 % | 26.7 % | 40.0 % | 21.0 % | 24.0 % | 21.4 % | depth | speaker met, content not |
| 9:16, 2, picture | 25.7 % | - | 36.8 % | 21.0 % | - | 23.0 % | depth | neither |
| 9:16, 2, chart | 25.7 % | - | 29.0 % | 21.0 % | - | 21.9 % | stack (a chart needs 620 units of width) | neither |
| 9:16, 3, list / picture / chart | 24.5 % | 26.0 % (list) | 26.0 % | 24.2 % | 24.6 % (list) | 24.6 % | stack | neither |
| 4:5, 2, list or picture | 32.6 % | 44.0 % (list) | 46.0 % | 26.0 % | 28.6 % (list) | 35.5 % | depth | both met |
| 4:5, 2, chart | 32.6 % | - | 38.6 % | 26.0 % | - | 32.4 % | depth | close (38.6 / 32.4) |
| 4:5, 3, list or picture | 30.9 % | 31.3 % (list) | 33.4 % | 30.0 % | 32.8 % (list) | 33.7 % | depth | content met, speaker 33.4 of 34 |
| 4:5, 3, chart | 30.9 % | - | 34.0 % | 30.0 % | - | 30.4 % | stack | speaker met |
| 1:1, 2, list | 29.5 % | 40.3 % | 40.3 % | 22.9 % | 33.5 % | 33.5 % | flank | both met |
| 1:1, 3, list | 28.0 % | 30.2 % | 35.8 % | 26.5 % | 31.6 % | 33.8 % | depth | both met |
| 1:1, 3, picture | 28.0 % | - | 42.6 % | 26.5 % | - | 29.8 % | depth | speaker met |

Faces under content: 0 in all 216 layouts. Hero stage (the person's photo or video) with two or three guides: unchanged in this pass (the picture stays the hero, R274).

**Why 9:16 cannot meet both targets.** The safe band of a 9:16 frame is y 320 to 1365 over a backdrop (54 % of the height: platform header and corner mark above, captions and the
platform's buttons below) and 918 units wide for characters (the 130 unit button column). A card of 33 % of the frame is 684 000 square units: beside a group it must be 669 wide over the
whole band, which leaves 308 units for the group, and ONE character at 40 % of the height is already 300 to 370 units wide. Under a full-width card (982 wide) 33 % is 697 units of
height, which leaves 348 units (18 %) for the characters. So with two characters the choice was the speaker at 40 % with the content at v1's size or larger (taken), and with three
characters no arrangement gives 34 % without the content falling to 12 to 17 % (measured: depth 0.34 gives 14.5 %, a stacked row with the speaker at 0.34 gives 17.3 %; v1 has 24.2 %), so
three stay stacked. What would unlock it, each an owner decision: (a) listeners from the waist up behind a drawn foreground edge (new artwork per backdrop: the rig can crop anywhere above
the hands' rest height, but something must hide the cut, and legs behind the captions were refused before); (b) one caption line in portrait cartoon scenes (+76 units, 4 % of the height);
(c) only the speaker and the one spoken to on screen while a list is shown (the third steps out).

**Performance of the portrait two-shot with no content (+24 % a frame).** Profile of that frame (42 ms): background 13 ms, the drawn ground 6, the two characters 14 (turning and pasting their
pieces 8, doubling and pasting the layers 5), captions 4, the 2x reduce 4. The characters' share grows with their PIXELS: they are 1.95 times as tall as in v1 (50 % against
25.7 %), 3.8 times the area, and their cost goes from about 6 to 14 ms. Bringing it under 15 % means drawing them no taller than 42 % of the frame (a + b h2 fitted on the two
measurements), which gives back a fifth of the gain the owner asked for; the only other lever is the renderer's 2x supersampling of the character layer, which is shared with every look.
Not changed. Cost, from the per-frame numbers: +8 ms a frame here; if the arm64 render function is three times slower than this machine (an assumption: not measured) that is +24 ms a
frame at 4 GB (USD 0.0000533 a second), so a 60 second video made ONLY of such scenes (1 800 frames) costs 43 more seconds of render: about USD 0.002. Scenes with content cost +6 to 7 %.
The move between scenes adds one layer resize per moving character for 11 frames per scene.

**Tests added**: the portrait targets above, the slots and the card fixed whoever speaks, the move (eased, monotone, exact at both ends, no frame over a fifth of the way, one performance
for the whole scene), the link step (v2 only; a v1 timeline is untouched), property test extended to `depth`. 148 tests in the file.

## 12. Third pass (1 Dec): the platform's own zones, one-line captions, the third character off stage

**What the platforms publish** (read on 1 Dec 2026 with the fetch tool; all three are guidance for ADS, none publishes numbers for ordinary posts):

| Platform | Source | Top | Bottom | Sides |
|---|---|---|---|---|
| YouTube Shorts | Google, "Universal video ad safe zones" (services.google.com/fh/files/misc/universalsafezones-youtube.pdf), official | 288 | 672 | left 48, right 192 |
| Instagram Reels | Meta Ads Guide (facebook.com/business/ads-guide/update/video/instagram-reels), official | 14 % (269) | 35 % (672) | 6 % (65) each |
| TikTok | ads.tiktok.com help: "downloadable safe zone files" only, no numbers on the page. Secondary, not official (manypixels.co, measured from TikTok's template): | 240 | 660 | 120 each, 180 button column |

These are LARGER than what the product reserves (bottom 320, right 130, top 310). They are not applied: captions that end 672 units above the bottom would sit in the middle of the
picture and the stage would lose a fifth of the frame. The assumption "Shorts needs less than TikTok" is not what Google publishes. A decision for the lead; the table is one line of code.

**In code** (`cartoon_layout.PLATFORM_ZONE`, `stage_frame`; v2 timelines only, 9:16 only; every other shape already has its captions a thin margin above the edge):

| Platform of the request | Bottom zone | Right column | Captions end at | Safe band (y) | Band height |
|---|---|---|---|---|---|
| tiktok, reels, shorts | 320 | 130 | 1600 | 320 to 1485 | 60.7 % |
| other (the default), youtube, linkedin, x, instagram_feed | 80 | 0 | 1840 | 320 to 1725 | 73.2 % |
| v1 (any platform), for comparison | 320 | 130 | 1600 | 320 to 1365 over a backdrop | 54.4 % |

The TOP stays at 320 on every platform: the product's own corner mark sits at y 200 to 308 of every 9:16 video (a final layer, the same for every account). Risk to know: `other` is
the DEFAULT platform, so a person who chooses nothing and posts to TikTok gets captions under TikTok's own caption. Over a backdrop the feet stand just above the captions when the
backdrop's ground holds them there, else on the stage plan's line. The table's 9:16 figure heights grow with the band (`REF_BAND`).

**One-line captions** (9:16, v2): a caption page has at most 4 words (it was 7 in two lines), which fits one line at the caption size 58 (the existing shrink-to-fit still guards a rare
long page). One line gives 77 units back. This changes the captions of the whole v2 9:16 video (shorter pages, changing more often), not only of its cartoon scenes.

**Measured, 9:16, drawn ground** (speaker height / content area, shares of the frame; v1 is the same on every platform):

| Cast, content | v1 | v2 tiktok / reels / shorts | v2 other |
|---|---|---|---|
| 1, none | 29.8 % / - | 58.0 % / - | 69.9 % / - |
| 2, none | 25.7 % / - | 51.3 % / - | 56.5 % / - |
| 3, none | 24.5 % / - | 33.9 % / - | 38.8 % / - |
| 1, list | 29.8 % / 18.4 % | 44.6 % / 35.2 % | 53.8 % / 31.3 % |
| 2, list | 25.7 % / 21.0 % | 39.3 % / 22.3 % (depth) | 39.0 % / 29.8 % (stack) |
| 3, list | 24.5 % / 24.2 % | 29.0 % / 27.6 % | 40.2 % / 28.7 % |
| 1, chart | 29.8 % / 18.4 % | 44.6 % / 23.2 % | 45.2 % / 22.8 % |
| 2, chart | 25.7 % / 21.0 % | 32.3 % / 24.5 % | 39.0 % / 29.8 % |
| 3, chart | 24.5 % / 24.2 % | 29.0 % / 27.6 % | 35.0 % / 33.5 % |
| 2, picture | 25.7 % / 21.0 % | 37.5 % / 22.2 % (depth) | 39.0 % / 29.8 % |
| 3, picture | 24.5 % / 24.2 % | 29.0 % / 27.6 % | 35.0 % / 33.5 % |
| 1 / 2 / 3, the person's wide photo | 22.4 / 21.3 / 23.0 % / 26.8 % | 24.7 / 24.5 / 24.7 % / 26.8 % | the same (the hero stage's table does not follow the band yet) |

Against the targets (speaker 40 % for two, 34 % for three, content 33 %): on `other` the speaker is met for three and within one point for two, the content reaches 29 to 33.5 %;
on the three platforms with overlays two characters reach 39 % with content at v1's size, and three stay under (29 %).

**The third character off stage (`duo`): built, looked at, NOT used.** Two on stage as a depth pair, the third waiting wholly outside the frame and coming in with the eased move when
its turn comes. On the stills and the clip (`docs/cartoon_layout_2026-12-01/duo_rejected_9x16.jpg`) the speaker reaches 37 % with content 25 %, but the one who leaves crosses behind the
other two on its way out, a member of the conversation is gone from the picture for a whole line, and every change of speaker moves two characters at once. That reads worse than the
stacked row (29 % / 27.6 % with everyone present), so the row stays. The arrangement is kept in the code behind `try_duo` (not reachable from a plan) with its test.

**Performance, recorded:** unchanged decision: the larger characters cost +24 % a frame in the talk-only portrait two-shot (larger still on `other`, where they are 56 % of the height);
estimate about USD 0.002 to 0.003 per 60 second video made only of such scenes on the 4 GB arm64 render function, under the assumption that it is three times slower than this machine.
Not measured on Lambda.

**Not verified in this pass:** captions and characters under a real platform's interface; a catalog backdrop whose ground ends above the new feet line (unit rule only: it falls back to
the stage plan's line); non-cartoon scenes of a v2 9:16 video with the lower one-line captions (their own boxes are unchanged, only the caption moved). `CARTOON_V2_VERSION` is 2 and
a v2 chunk hash now carries the platform.

## 13. Real videos on QA (1 Dec 2026, after the owner approved the look; knob `cartoon_layout v2` set on QA by the lead)

Two videos through the customer path (`scripts/r306_live_cartoon.py`: a throwaway user, ONE generate request each, no retry, one at a time; user, videos and rows deleted afterwards).
Invented prompt (two or three friends explain why the sea is salty, with a list on screen), 30 seconds each, 1080p, planner v3, four presenter scenes each over the drawn beach.

| Video | Cast | Platform | cost_usd | c_render | Total | Wall time | Render chunks (billed seconds, 4 GB arm64) |
|---|---|---|---|---|---|---|---|
| 9:16 | fox, owl | other | 0.0435 | 0.0200 | 0.0635 | 127 s | 30.9, 45.1, 54.5, 55.0, 58.8, 61.7, 64.7 = 370.7 s |
| 16:9 | fox, owl, bear | tiktok (no effect in 16:9) | 0.0355 | 0.0164 | 0.0518 | 78 s | 29.2, 30.9, 43.9, 45.7, 48.7, 49.2, 51.9 = 299.5 s |

Spend: USD 0.1153 in total (cap 1.00). Only ONE zone table was exercised by a real video (9:16 `other`): the platform changes nothing outside 9:16, so the tiktok table is covered by
tests and local stills only.

**Seen in the frames** (6 frames and a 12 second clip per video, and 12 frames across a scene change):
* v2 is what was rendered: one-line captions at the lower place, whole figures with their feet on the sand just above the captions, the layouts of the table (9:16: card across the top,
  the pair under it, up to about 50 % of the height while the card is short; 16:9: three at the left, the card at the right).
* No face under content. Feet on the ground in every frame looked at.
* The move between scenes works as designed: from the picture scene to the list scene the pair grows over about 0.4 s, no double figures.
* Gestures are made (open palms, a count on "Reason one", a hand held out).
* Faults, all small: (1) 9:16 `other`: the finger tips of the owl's open hand are cut by the right edge of the frame for a few frames (with no button column the figure stands 3 % from
  the edge and an open hand reaches past it); (2) a gesturing hand passes in front of the neighbour's arm (9:16 pair, 16:9 owl's count hand over the fox's side); (3) 9:16: the owl's ear
  tufts touch the lower edge of the card when it breathes in; (4) the characters change size between two list scenes when the card grows by a point (eased, but a change the plan did not ask for).
  Fixes for a next pass: an edge margin of 5 % where there is no button column, a wider gap in `stack`, one figure height per run of scenes with the same kind of content.

**Cost against v1.** There is no way to re-render a saved plan as v1 without changing the stage-wide knob, so this is from the local per-frame numbers (+6 to 7 % for scenes with content):
v1 would be about USD 0.0187 (9:16) and 0.0153 (16:9) of render, about USD 0.001 less per 30 second video. The +24 % case (a talk-only portrait two-shot) did not occur: every scene
of both videos had content.

**Lambda arm64 per frame.** 927 frames each: 400 ms a frame billed for 9:16 and 323 ms for 16:9, everything included (start, drawing, encoding, the watermark steps that run on the same
function). That is 6 to 8 times this machine, not the 3 times assumed in sections 11 and 12: the estimate for a 60 second video made only of talk-only portrait scenes becomes about
USD 0.005 more than v1 (was 0.002 to 0.003).

## 14. The four faults of the first real videos, fixed (1 Dec 2026)

Picture: `docs/cartoon_layout_2026-12-01/faults_before_after.jpg` (top: frames of the real QA videos; bottom: local renders after the fixes, invented scene, same casts).

| Fault | Fix (deterministic) | Where |
|---|---|---|
| 1. Finger tips cut by the frame edge | Under v2 a hand, held or on its way, keeps 2 % of the width from the left and right edge (`HAND_EDGE`); it was allowed 15 % of a hand PAST the edge, and unlimited on its way. With too little room the existing rules apply: the gesture is folded, made by the other hand, or made in front of the body | `presenter.rooms(strict=True)` |
| 2. A hand in front of the neighbour | The room toward a neighbour ends at the neighbour's whole measured silhouette plus 4 units (`HAND_GAP`); it was its body only (46 units), so a hand could cover its arm. In `depth` the speaker stands in front by design and is drawn last; a listener does not gesture | `presenter.rooms` |
| 3. Ear tufts on the card's edge | A card over the characters now ends `HEAD_ROOM` (9 drawing units at the figure's scale) plus the 1.4 % gap above the measured height: the height a head reaches while the character breathes, shifts and settles | `cartoon_layout._candidate` (stack) |
| 4. Sizes changing when a card gains a point | The link step (v2 timelines) finds each run of consecutive list scenes of the same cast and gives every scene of it the run's LARGEST card to be laid out for (`fit_points`, `fit_heading`): one figure size and one card rectangle for the whole run. The size changes only when the kind of content changes or a run's largest card needs smaller characters | `presenter_policy.link`, `presenter._layout_v2` |

Tests (in `tests/test_cartoon_layout_v2.py`, 169 in all): hand tips computed from the rig over two spoken lines for every speaker in five shape and platform combinations, casts of one to
three, with and without content: never outside the picture, never past a neighbour's body; every one of the ten characters drawn over a spoken line: its highest pixel stays under its
measured height plus the head room, and the card ends a clear gap above it; a run of list scenes of one, two and four points: one size and one card, the move between them starts exactly
at the size before, another cast or a chart ends the run, a v1 timeline gets nothing.

Cost of fix 1 and 2: an arm with less room than its gesture needs makes it in front of the body, so characters that stand close to an edge or to each other gesture more often in front
of the chest than with an open arm. Not confirmed on Lambda: the fixes are not deployed (the lead deploys); the one extra real video allowed for this (9:16, tiktok) was NOT made, since
it would have rendered the old code. `CARTOON_V2_VERSION` is 3.

## 15. Confirmation on QA after the four fixes (1 Dec 2026, main 64cf3dee deployed, knob v2)

One 9:16 video, platform `tiktok`, fox and owl, 30 seconds (a picture scene, then three list scenes of 2, 2 and 3 points), through the customer path with a throwaway user (deleted).
cost_usd 0.0363 + c_render 0.0162 = USD 0.0525; wall time 111 s; render 301.3 billed seconds on the 4 GB arm64 function (7 invocations: 27.9 to 56.6 s), 325 ms a frame all in.
Total real spend of R306: USD 0.168 (three videos).

Seen in the frames (12 across the video, 4 kept, a 12 second clip):
* The tiktok table: captions in one line ending at y 1600, nothing in the 320 units under them; the pair stands at the left, the card at the right (the `depth` layout: the one who speaks
  in front and larger, the other behind, its face free).
* Fix 1: no hand or finger tip leaves the picture. Fix 2: no hand passes in front of the neighbour (the gestures seen are made in front of the speaker's own body). Fix 4: the card keeps
  one rectangle and each character one speaking size and one listening size across the three list scenes. Fix 3 (head room under a card) is not exercised here: in `depth` the card is
  beside the characters, not above them; it stays covered by the test of all ten characters and the local stills.
* Still to look at, not faults of the four: the TEXT of the card is smaller in the three-point scene than in the two-point scenes (the lock holds the characters and the card, not the
  size of the words); with both arms short of room the speaker's gestures are all in front of the chest; the card's right edge runs into the 130 unit button column (as content always
  did in v1).

