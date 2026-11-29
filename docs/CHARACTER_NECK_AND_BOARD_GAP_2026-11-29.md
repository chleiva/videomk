# Priya's neck and the half-empty "Names" board (R234, 2026-11-29)

Owner report (29 Nov 2026, screenshot of a QA cartoon video, 9:16, three characters on a rainbow meadow): "Priya does not have neck????", and the board at the top of the same frame
shows the title "Names" and ONE name, "Priya", at the very bottom with a big empty space between them.

Spend: USD 0 (read-only AWS, local rendering, no model, speech or render call). Not deployed.

## The video

QA video `956ac3c3-447f-5a4d-a2ab-e93fe248c84d` ("Hola, Hallo, Bonjour! Three Friends, Three Languages", 9:16, user hash `1077da`, 22:49 UTC, 80 beats, planner v3). Cast `david`, `priya`, `mateo`
(the boy in the yellow hoodie is David, not a boy called Mateo; the chef is Mateo). The frame is beat `ec0b5dd5` (German narration, translation "My name is Priya! Pri-ya. We clap together:
clap, clap! Mateo, what is your name?"), backdrop `tall_rainbow_vertical`. I drew that beat again with the engine's own renderer from the saved timeline (`generation/v2/956ac3c3-.../timeline_r1.json`,
trimmed copy in `backend/tests/fixtures/r234/names_scene_timeline.json`) and got the owner's picture pixel for pixel (`docs/media/r234/r234_names_scene_2.0s_before_after.jpg`, left half).

## Part 1: the missing neck

### What it really was (two causes, both in the data, neither in a prompt)

1. **The head hung from the bottom edge of its drawing, and Priya's ponytail hangs lower than her chin.** The rig puts the head's pivot at the bottom edge of `head.svg` on the neck point
   of the torso (`vector_presenter.Presenter.__init__`: the manifest pivot of every head is `[w/2, h]`). For most heads the bottom edge IS the chin. Priya's low ponytail made her drawing
   13.3 units (the head is 100) taller under the chin, so her chin floated 13.3 units above the neck point. Nora (pigtails, 12.7) and Mia (curls, 8.0) are drawn the same way.
2. **Her torso drawing has an empty notch where the neck and the top of the chest belong.** The art between the two white collar tips, above the teal V of the scrubs, is transparent (the
   source sheet had no neck piece; the library has no neck part at all, `docs/CHARACTER_ANIMATION_PROOF.md` lists "a neck piece" as a wish). With the head 13 units too high, the
   notch (9.7 units to the apex of the V) was open under the chin: the hill and the house behind her showed through. Total 23.0 units of backdrop between chin and clothes. That is the
   "no neck" the owner saw (it is a see-through hole, not a short neck).

Nothing else: the head scale, the stage plan's figure scaling (R206 to R208) and the lean and bob animation do not make it; the animation only widens it by up to 2.7 units
(a shrug lifts the neck point 1.8, a breath 1.0), which matters for characters with almost no overlap (below).

### The other characters (the owner asked)

Every character is drawn the same way (head over torso, the chin resting on the collar: a flat style with no visible neck for 12 of the 14; the boy and the chef "look better" because
their collar and hood are drawn up behind the chin). Library of 14 (the ten presenters, plus Leo, Mia, Nora and Sam, the walking-rig children that are not in the presenter cast).
Measured on the pixels, head and body drawn separately, in the strip 12 units either side of the centre under the chin (`engine/neck_check.py`, `scripts/neck_report.py`):

| Character | In the presenter cast | Head drawing, empty rows under the chin | Before: backdrop under the chin at rest / in the worst pose | Verdict before | After: at rest / worst pose | Verdict after | What changed |
|---|---|---|---|---|---|---|---|
| priya | yes | 13.3 | 23.0 / 25.7 | **GAP** | 0.0 / 0.0 | ok (skin neck 9.3) | head hangs from the chin; notch filled with her skin colour; drawn size 0.99 to 1.04 |
| nora | no | 12.7 | 8.7 / 11.3 | **GAP** | 0.0 / 0.0 | ok | head hangs from the chin |
| mia | no | 8.0 | 3.7 / 4.3 | **GAP** | 0.0 / 0.0 | ok | head hangs from the chin |
| bear | yes | 0.7 | 1.3 / 4.3 | **GAP** (hairline) | 0.0 / 0.0 | ok | head hangs from the chin; 2.5 units lower (`neck_drop`) |
| cat | yes | 1.0 | 0.0 / 0.0 | ok | 0.0 / 0.0 | ok | head 1.0 unit lower (the chin pad) |
| david | yes | 0.7 | 0.0 / 0.0 | ok | 0.0 / 0.0 | ok | head 0.7 unit lower (the chin pad) |
| fox, ines, leo, mateo, owl, parrot, sam, turtle | yes (all but leo, sam) | 0.7 to 1.0 | 0.0 to 0.0 / 0.0 to 1.0 | ok | 0.0 / 0.0 | ok | head 0.7 to 1.0 unit lower |

Column "worst pose": breath up, a shrug, a lean and the squash of the torso all at once. Overlap (how much of the body the head covers) after the fix is 1.7 to 6.0 units at rest for every
character: the chin rests on the collar. None is "sunk" (limit 22) and none has a neck over 30. Only Priya (9.3) and the parrot (6.3, the yellow neckerchief) show a neck at all.
Answer for the owner: three other characters had the same defect (Nora and Mia, which no video can cast yet, and the bear as a hairline); the rest only ever looked neckless in the flat style.

Full table before and after, all poses (rest, breath up, nod, shrug, lean left, lean right, worst): `python backend/scripts/neck_report.py --before` and without `--before`; the instrument measures
see-through gap, overlap and skin neck, and the verdicts are `GAP` (more than 1 unit of backdrop), `SUNK` (collar buried more than 22), `LONG` (neck more than 30), else `ok`.

### The fix (deterministic, in the rig and its data; no artwork, no prompt, no model)

| Change | Where | Detail |
|---|---|---|
| The head hangs from the chin | `vector_presenter.py` `_chin_pad`, `Presenter.__init__` | the pivot is the lowest drawn pixel within 3 units of the middle, not the bottom edge of the drawing; per-character switch `chin_anchor` (default true). Moves Priya's head down 13.3, Nora's 12.7, Mia's 8.0 and everyone else's 0.7 to 1.0 unit (about 2 pixels at 1080p) |
| Priya's notch filled | `fill_neck`, `priya/presenter.json` `"neck_fill": true` | the empty notch of her torso (the transparent pixels the collar enclose, from the collar tips to the apex of the V, straight up to just above the chin) is filled with the colour her own head shows at the chin (203,143,98): it reads as a neck and the V of her scrubs. The colour is read from her head, nothing is drawn |
| The bear's head 2.5 units lower | `bear/presenter.json` `"neck_drop": 2.5` | the head-anchor correction for a 1.3 unit hairline (his sweater starts under the chin) |
| The animation cannot open the neck | `Presenter.head_rise`, `_neck_limits`, `neck_overlap` | the lift of the chin (breath, nod, half a shrug) is clamped: it may rise until 1.5 units of body are left behind the chin and sink 3 units (never past 22 units of overlap), limits measured from each character's art at load. Where there is room (all but the bear and the parrot) ordinary motion is untouched |
| Priya keeps her height | `scenes/elements/presenter.py` `CAST["priya"]["size"]` 0.99 to 1.04 | with the head down she is 273 units at size 1 (286 before); the size factor makes up the difference: drawn height 284 against 283.5 in the QA video |
| Test tolerance | `tests/test_stage_plan.py` | the unit height floor 280 became 270 (Priya's 273, see above); the body box (58 / 88) and the feet rules are unchanged |
| Render-only helper | `Presenter.draw(only="head" | "body")` | for the instrument; the video draws as before |

Not done: a real neck for the 12 flat-style characters (needs a neck piece in the art, about USD 0.11 per character in sheet generation by the old estimate, and a decision that the style
should change). Not touched: the arms, gestures, hand rules (`test_presenter_arms.py` 102 passed).

### Before and after (JPEG, each under 300 KB)

* the owner's frame: `docs/media/r234/r234_names_scene_2.0s_before_after.jpg` and `..._6.0s_...` (whole 9:16 scene), `r234_priya_in_scene_2.0s_zoom.jpg` and `..._6.0s_zoom.jpg` (Priya zoomed);
* every character that changed visibly: `r234_priya_before_after.jpg`, `r234_nora_before_after.jpg`, `r234_mia_before_after.jpg`, `r234_bear_before_after.jpg`;
* all 14 characters, before above after: `r234_contact_sheet_all_characters.jpg`.
Made by `backend/scripts/neck_stills.py` (render with the code before the fix, render with the branch, compose): no model, local render of the real saved scene.

### Tests (no model, no network)

`backend/tests/test_neck_check.py` (69): the verdict is ok for all 14 characters in all 7 poses (and at the scale of a real video, 2 pixels per unit); a head lift or drop of 25 units cannot open
the neck or bury the collar for any of them; the chin of all characters is at the same height to 3 units; Priya regression (chin pad over 10, no gap, 5 to 15 units of skin neck of her own
colour, nothing of the backdrop under her chin over two different backdrops, the saved Names scene rendered: the pixels under her chin are skin, never the sky); the instrument sees the old
defect (with the old anchoring Priya measures over 20 units, Nora and Mia are GAP); unit tests for the chin pad, the notch fill, `only="head"`/`"body"`, `head_rise` and the data keys.
Also run: `test_vector_presenter.py` 74, `test_presenter_arms.py` 102, `test_character_gestures.py` 46, `test_presenters.py` 83, `test_stage_plan.py` + `test_stage_two_places.py` 72 + the board file below: all passed.

## Part 2: the half-empty board (not a bug: slots are fixed, items appear when named)

The saved board of beat `ec0b5dd5` has six items in nine slots (zones). Each is drawn where it will stay, at the cue of the word that names it (R215 anchoring):

| Item | Zone | Cue (s) | Word of the narration | In the frame at 2.0 s |
|---|---|---|---|---|
| "Names" (heading) | top | 0.57 | heiße (the heading is tied to the first word) | yes |
| "Priya" | bottom | 0.87 | Priya | yes |
| "David" | bottom-left | 2.77 | zusammen (he is never named: tied to a neighbouring word, between its neighbours in narration order) | no |
| handshake | centre | 3.39 | klatsch | no |
| "Mateo" | bottom-right | 4.64 | Mateo | no |
| circle round Priya (drawn as an underline: no room for a loop, R215 rule) | on priya | 5.28 | heißt | no |

So at 2.0 s the board shows "Names" and "Priya": the owner's screenshot is a correct frame of a progressive reveal, 1.9 s long (0.87 to 2.77 s), not a wrong placement and not a zero-height drawing.
Checked: no item has zero height; the slots are five distinct zones; Priya sits at the same pixels at 2.0 s and at 6.0 s (the full board: David, Priya, Mateo on the bottom row, handshake in the
middle, red underline), so nothing jumps to the bottom because its neighbours are missing: the zone is where the planner put it (`"zone": "bottom"` for Priya, `"bottom-left"` for David,
`"bottom-right"` for Mateo, `"centre"` for the handshake). There is no "space-between with one visible item" rule: the layout is computed once for all items. Evidence: stills at 2.0 s and 6.0 s
(`r234_names_scene_2.0s_before_after.jpg`, `r234_names_scene_6.0s_before_after.jpg`; the board is identical before and after because nothing in the board was changed), and the test
`tests/test_board_reveal_slots.py` (3), which pins the zones, the cue order, Priya's pixels at 2 s and 6 s, and the empty middle at 2 s.

Why it feels wrong: a row of three names is drawn one name at a time over 4 seconds, in the order they are said (Priya, then David, then Mateo), and the middle drawing arrives half way, so for 1.9 s the
board is a heading and one word. That is how the board reveal is meant to work (R215: each item is drawn at the word that names it), but a bottom row that fills from the middle outward
looks lopsided.

### The smallest change if the owner wants it (not made: it is a design choice, and it moves R215 cues)

A name that the narrator never says (David here: "We clap together" is about all three) should not wait for a far-away neighbour word. Rule: an item of a row of sibling labels (same row of the grid)
whose own name is not in the narration takes the cue of the previous item of that row plus the usual 0.30 s gap, i.e. David at about 1.2 s. At 2.0 s the board would then show "Names", "Priya" and "David"
(still no jump: the slots do not move). Cost: one rule in `board_anchors.py` ("Not named" step) and its tests; the heading rule and the narration order of named items stay. The empty middle until "klatsch"
(3.39 s) would remain: the handshake is tied to the word on purpose. Alternative without code: nothing; accept a sparse board for two seconds.

## Files to deploy

Engine (the Lambdas that import `engine/`: video render): `backend/lambdas/engine/vector_presenter.py`, `backend/lambdas/engine/neck_check.py` (instrument, harmless in the package),
`backend/lambdas/engine/scenes/elements/presenter.py` (Priya's size), `backend/lambdas/engine/assets/vector_characters/priya/presenter.json`, `.../bear/presenter.json`. Applies to every new render
and re-render of a video with Priya or the bear; existing renders are untouched. No setting, no prompt, no schema change.

## Decisions for the owner

1. Is a skin neck on Priya (9 units, from her own colour) what you meant, or do you want necks on the whole cast (needs new art)? 2. Do you want the faster row reveal for names the narrator does not say (above)?
