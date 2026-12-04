# R458: coverage matrix, feature x frame shape x look (3 Dec 2026)

Code and data: `backend/lambdas/engine/coverage_matrix.py`. Test: `backend/tests/test_coverage_matrix_r458.py` (it enumerates every cell and fails on a combination that does not work
and is not declared, on a declared limit that now passes, and when this table is out of date).

Every cell is the result of a deterministic probe (geometry, plan rules, the stand-zone data, the local board score): no model, no network, no render.
`supported` = the probe passes. `thin` = it works, with a declared limit (none today). `blocked` = declared as not offered (none today).

### real

| feature | 16:9 | 9:16 | 1:1 | 4:5 |
|---|---|---|---|---|
| frame: the picture size of the shape, at 720p, 1080p and 4K | supported | supported | supported | supported |
| chosen_look: the look chosen in the form is the look of the video | supported | supported | supported | supported |
| look_with_own_media: the chosen look is kept with the creator's photos or clips attached | supported | supported | supported | supported |
| own_photo_whole: the creator's photo is shown whole at its own shape, never cropped | supported | supported | supported | supported |
| own_clip_whole: the creator's clip is shown whole at its own shape, never cropped | supported | supported | supported | supported |
| own_clips: every clip shape has a placement (fill, fit or card) | supported | supported | supported | supported |
| transitions: the calm transitions (fade, dip, push, wipe) | supported | supported | supported | supported |
| thumbnail_choice: the creator's choice of the poster frame | supported | supported | supported | supported |

### cartoon

| feature | 16:9 | 9:16 | 1:1 | 4:5 |
|---|---|---|---|---|
| frame: the picture size of the shape, at 720p, 1080p and 4K | supported | supported | supported | supported |
| chosen_look: the look chosen in the form is the look of the video | supported | supported | supported | supported |
| look_with_own_media: the chosen look is kept with the creator's photos or clips attached | supported | supported | supported | supported |
| own_clips: every clip shape has a placement (fill, fit or card) | supported | supported | supported | supported |
| cast_1_stands: one character has ground to stand on | supported | supported | supported | supported |
| cast_2_stands: two characters have ground to stand on | supported | supported | supported | supported |
| cast_3_stands: three characters have ground to stand on | supported | supported | supported | supported |
| cast_1_backdrops: enough catalog backdrops for one character | supported | supported | supported | supported |
| cast_2_backdrops: enough catalog backdrops for two characters | supported | supported | supported | supported |
| cast_3_backdrops: enough catalog backdrops for three characters | supported | supported | supported | supported |
| presenter_backdrops: the five presenter backdrops (knob presenter_backdrops_on) | supported | supported | supported | supported |
| transitions: the calm transitions (fade, dip, push, wipe) | supported | supported | supported | supported |
| thumbnail_choice: the creator's choice of the poster frame | supported | supported | supported | supported |

### whiteboard

| feature | 16:9 | 9:16 | 1:1 | 4:5 |
|---|---|---|---|---|
| frame: the picture size of the shape, at 720p, 1080p and 4K | supported | supported | supported | supported |
| chosen_look: the look chosen in the form is the look of the video | supported | supported | supported | supported |
| look_with_own_media: the chosen look is kept with the creator's photos or clips attached | supported | supported | supported | supported |
| own_clips_kept: a whiteboard video keeps every clip the creator attached | supported | supported | supported | supported |
| board_layout: a hand-drawn board fits the frame | supported | supported | supported | supported |
| transitions: the calm transitions (fade, dip, push, wipe) | supported | supported | supported | supported |
| thumbnail_choice: the creator's choice of the poster frame | supported | supported | supported | supported |

## Declared limits

None today.

**Closed on 4 Dec 2026: cartoon backdrops in the tall shapes.** On 3 Dec 2026 six cells were declared `thin`: `cast_1_backdrops`, `cast_2_backdrops` and `cast_3_backdrops` in 9:16 (2 backdrops for a bar
of 6: tall_castle_tower, tall_rainbow_vertical) and in 4:5 (3, 2, 2). Six tall backdrops drawn in code now ship with the engine (docs/TALL_BACKDROPS_R458.md): city street, forest clearing, moon
surface, classroom, harbour quay, mountain village. Each is a 1080 x 1920 layered SVG package with a flat empty ground across the lower 40 %, holds one to three characters and a board in 9:16 and
as the centre crop in 4:5, and costs nothing to make (no model). Counts now: 9:16 has 8 / 8 / 8 backdrops for a cast of 1 / 2 / 3, and 4:5 has 9 / 8 / 8. The probe counts real stage plans
(`stand_zone.capable`), and `tests/test_coverage_matrix_r458.py` also loads and draws every one of the six packages, so the bar cannot be met by index rows alone.

Still true: when no catalog backdrop fits the topic, the cast stands on the drawn ground (`engine/procedural_ground.py`: a meadow, and a beach for sea topics), in every shape and for every cast size.
The knob `presenter_backdrops_on` adds 5 more per shape (R437).

## What the matrix found and fixed

* **Whiteboard with the creator's own clips** (`own_clips_kept`): a narrated own clip at the opening, a second one in a row, or a third one within a minute was turned into a board by the
  look's picture budget (`art_direction._enforce_whiteboard`); the clip was then missing from the plan and the director's guard failed the video (`ClipDropped`). Fixed: the creator's own clip is
  never turned into a board; it counts against the budget of real pictures, so stock pictures give way to it.
* **The creator's own photo and clip, whole** (`own_photo_whole`, `own_clip_whole`): R459.

## How to add a feature, a shape or a look

Add the feature to `FEATURES` with a probe; a new shape (`format_options.ASPECTS`) or look (`LOOKS`) gets its cells by itself. Run the test, fix what fails or declare it in `DECLARED`
with the reason and what is needed, then paste `coverage_matrix.markdown()` into this file.
