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

**The table** (figure height as a share of the frame height; first entry preferred). 31 numbered layouts (`LAYOUT_NO`).

| Shape | Cast | No content | With content |
|---|---|---|---|
| 16:9 | 1 | solo 0.66 | beside 0.64 |
| 16:9 | 2 | solo 0.64 | flank 0.56, beside 0.52 |
| 16:9 | 3 | solo 0.60 | beside 0.54, flank 0.52 |
| 9:16 | 1 | solo 0.52 | beside 0.40, stack 0.34 |
| 9:16 | 2 | solo 0.50 | stack 0.29 |
| 9:16 | 3 | solo 0.38 | stack 0.26 |
| 1:1 | 1 | solo 0.60 | beside 0.58 |
| 1:1 | 2 | solo 0.58 | flank 0.48, stack 0.36 |
| 1:1 | 3 | solo 0.56 | beside 0.36, stack 0.32 |
| 4:5 | 1 | solo 0.62 | beside 0.58, stack 0.40 |
| 4:5 | 2 | solo 0.58 | flank 0.44, stack 0.38 |
| 4:5 | 3 | solo 0.52 | stack 0.34, beside 0.34 |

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

**Honest limit.** Portrait with two or three characters AND a full list gains only 2 to 14 %: the safe band of a 9:16 frame is 56 % of its height and a row of three is as wide as the frame
allows. More would need a different staging (see "Not done").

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
* A cut between two layouts of the same cast (a talk scene, then a card scene) cross-fades two sizes of the same characters for 0.4 s, as the hero stage already does. Not judged in a real
  video.
* The text size check is an estimate (average letter width), not the renderer's own fit.
* The plain stage (no backdrop at all) in 16:9 drew one character from the waist up (78 % of the height visible, legs under the captions); v2 draws the whole figure at 66 %. Every
  cartoon video has at least the drawn ground, so this is rare.
* Not done: a "speaker shot" for portrait conversations with a full list (the speaker large, the listeners smaller behind); it would need the owner's view on characters changing size
  between lines.
* Motion was judged by instruments and by frame strips, not by a person watching the clips.

## 10. Where the evidence is

Scratchpad `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r306_cartoon/`:
`contact_before_after_<shape>.jpg` (4 sheets), `pairs/` (108 before and after pairs), `before/` and `after/` (432 stills, `measure_v1.csv`, `measure_v2.csv`), `clips/` (4 scenes: v1, v2 and
side by side, 7 s each), `motion/` (`plot_ines_v1_vs_v2.png`, `motion_stats.csv`, the per-frame curves), `tools/` (the scripts; also `backend/scripts/r306_cartoon_harness.py` and
`r306_cartoon_motion.py`).
