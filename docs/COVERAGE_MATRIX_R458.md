# R458: coverage matrix, feature x frame shape x look (3 Dec 2026)

Code and data: `backend/lambdas/engine/coverage_matrix.py`. Test: `backend/tests/test_coverage_matrix_r458.py` (it enumerates every cell and fails on a combination that does not work
and is not declared, on a declared limit that now passes, and when this table is out of date).

Every cell is the result of a deterministic probe (geometry, plan rules, the stand-zone data, the local board score): no model, no network, no render.
`supported` = the probe passes. `thin` = it works, with a declared limit. `blocked` = declared as not offered (none today).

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
| cast_1_backdrops: enough catalog backdrops for one character | supported | thin | supported | thin |
| cast_2_backdrops: enough catalog backdrops for two characters | supported | thin | supported | thin |
| cast_3_backdrops: enough catalog backdrops for three characters | supported | thin | supported | thin |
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

| feature | shape | look | what the probe found |
|---|---|---|---|
| cast_1_backdrops | 9:16 | cartoon | 2 backdrop(s) (need 6): tall_castle_tower, tall_rainbow_vertical |
| cast_1_backdrops | 4:5 | cartoon | 3 backdrop(s) (need 6): tall_castle_tower, tall_home_garden_vertical, tall_rainbow_vertical |
| cast_2_backdrops | 9:16 | cartoon | 2 backdrop(s) (need 6): tall_castle_tower, tall_rainbow_vertical |
| cast_2_backdrops | 4:5 | cartoon | 2 backdrop(s) (need 6): tall_castle_tower, tall_rainbow_vertical |
| cast_3_backdrops | 9:16 | cartoon | 2 backdrop(s) (need 6): tall_castle_tower, tall_rainbow_vertical |
| cast_3_backdrops | 4:5 | cartoon | 2 backdrop(s) (need 6): tall_castle_tower, tall_rainbow_vertical |

**Why.** the vector catalog was drawn for 16:9 (139 scenes, also served as 1:1) and has only 17 tall scenes, of which 2 hold a cast (tall_castle_tower, tall_rainbow_vertical; a third, tall_wind_turbines_vertical, is held back for its motion). The video is still made: the cast stands on the drawn ground (meadow or beach) when no catalog backdrop fits the topic.

**What would close it.** at least 6 cartoon backdrops drawn TALL (9:16 master, 1080 x 1920, served as 9:16 and centre-cropped to 4:5) in the catalog's flat-vector style: layered SVG package (manifest.json, one SVG per depth layer, thumb.jpg, meta.json) with a flat walkable ground across the lower 40 % that holds three characters and a board, built with backend/scripts/vector_catalog_build.py and audited with backend/scripts/vector_stand_audit.py. Suggested set: classroom, city street, kitchen, living room, park, laboratory, office, night sky. Image generation is paid: owner decision. Free alternative already in the code: switch on the knob presenter_backdrops_on (5 backdrops in every shape, waiting for the owner's approval of the R437 art).

Procedural backdrops were considered: the drawn ground (`engine/procedural_ground.py`: a meadow, and a beach for sea topics) already serves every shape and every cast size, and it is the
fallback that keeps these cells `thin` instead of `blocked`. A topic backdrop (a classroom, a street) is drawn art with a checked stand zone and stage plan; drawing more of them by code would
be new art that the owner has not seen, so none was added.

## What the matrix found and fixed

* **Whiteboard with the creator's own clips** (`own_clips_kept`): a narrated own clip at the opening, a second one in a row, or a third one within a minute was turned into a board by the
  look's picture budget (`art_direction._enforce_whiteboard`); the clip was then missing from the plan and the director's guard failed the video (`ClipDropped`). Fixed: the creator's own clip is
  never turned into a board; it counts against the budget of real pictures, so stock pictures give way to it.
* **The creator's own photo and clip, whole** (`own_photo_whole`, `own_clip_whole`): R459.

## How to add a feature, a shape or a look

Add the feature to `FEATURES` with a probe; a new shape (`format_options.ASPECTS`) or look (`LOOKS`) gets its cells by itself. Run the test, fix what fails or declare it in `DECLARED`
with the reason and what is needed, then paste `coverage_matrix.markdown()` into this file.
