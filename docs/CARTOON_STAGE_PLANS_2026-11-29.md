# Cartoon stage plans: where characters stand and where the board goes (R206, 2026-11-29)

Owner report (29 Nov 2026, QA video "Hello, Hola, Hallo: Three Cartoon Friends Teach Languages", 12:03, 1080p, 16:9, parrot + turtle + fox on the playground, scene "¿Cuántas maneras hay de decir hola?"):
"The characters are not respecting the horizontal line where they can stand; the red one (parrot) is floating in the air. For every single background we must know the horizontal line where characters can
be placed without looking out of place: a straight horizontal line on the ground. The messages (the presentation board) are BEHIND the green character; I don't see any room for them. With 3 characters
either group the three on one side and put the board on the other side; with 2 it might be in the middle but be very careful. This must be deterministically fitted on screen, NOT decided by the LLM: the
horizontal line is a y position we already know; the positioning for 2/3/4 characters and where to show the presentation board must be deterministic and defined per background in advance."

Frames (all small JPGs, `docs/design/cartoon_stage/`): `owner_frame_before.jpg`, `diag_old_polygons.jpg`, `owner_frame_after.jpg`, `diag_new_mask.jpg`, `contact_sheet.jpg` (+ the single stills), `audit_suspects.jpg`.

## 1. Diagnosis (evidence, no paid call)

The video id in the brief (`59952656-...`) is another QA video ("Fox, Priya y Bruno"). The one with this title is `c1b69abd-9547-550d-be70-47dcb50b8830` (found in the QA videos table by title, read-only); its saved plan and
timeline are `generation/v2/c1b69abd-.../plan_r1.json` and `timeline_r1.json`. Planner v3, the first beat (id `b32576e1`) is the scene of the photo: `presenter`, `heading "? = 3"`, 2 points, `backdrop playground_empty`,
`cast [parrot, turtle, fox]`. I rendered that scene locally with the engine's own renderer (`Renderer.frame_at`, 1080p) and got the owner's picture: `owner_frame_before.jpg`.

**(a) The parrot's feet.** Backdrop `playground_empty`, in `vector_stand_zones.json`, `usable`, served in 16:9 and 1:1, 16:9 ground line `y = 0.6689` (band 0.5856 to 0.7707), cast 1 to 3. Three causes, all in the data or in
how the data was used, none in the character art:
1. **Wrong ground data.** The model's ground polygon was a band across the whole width from y 0.57 to 0.72 plus the foreground; the hazard drawn for the play structure (x 0.10 to 0.38) did not reach the stairs at
   x 0.0 to 0.12, so the foot of the stairs and the structure's base counted as lawn. `diag_old_polygons.jpg` is what the old engine believed (green = ground, red = hazards, yellow line = the ground line, dots = the feet).
2. **The ground was drawn in the wrong place on the screen (all backdrops).** Zone polygons are in the coordinates of the backdrop's own picture (the thumbnail the model looked at). The renderer draws every
   catalog scene **12 percent larger than the frame and shows its middle** (`vector_scene.MARGIN = 1.12`), and the scene then pushes in by up to 7 percent (near layers) and pans 2.5 percent. I measured it by fitting the thumbnail to
   rendered frames (scale 1.12 at the start, 1.14 half way, 1.15 to 1.17 at the end). The old mask ignored this, so every ground edge and every hazard was believed to be 12 to 20 percent closer to the centre than it is
   on screen: the same picture row the engine called "lawn" showed the base of the structure. The 2.2 percent erosion was meant to cover "a little" motion; the real shift is 5 to 10 times that at the edges.
3. **The line itself was high.** The "ground line" came from a free search that stopped at the first row where the old mask had ground under three slots (y 0.669), i.e. up at the structure, not at the lawn in front of it.

Feet anchor: **not a cause.** I drew every character of the library (ines, david, priya, mateo, fox, owl, bear, cat, parrot, turtle) at rest and measured the sprite: the lowest pixel is the sole of the foot, 0 to 0.5 drawing
units under the `ground` row (at most one pixel at 1080p), figure height 285.6 to 288.4 units. No sprite padding under the feet. The test `test_every_character_has_its_feet_on_the_line_not_the_sprite_box...` keeps it so. The
contact shadow under the feet is the presenter's own (it was already part of the style) and is unchanged.

**(b) The board.** There was no board position: the content rectangle of a 16:9 group is a CONSTANT of `presenter.group_layout`: `GROUP_WIDE[3] = ((0.10, 0.285, 0.90), 0.78, (0.405, 0.785))`, figures at 10 / 28.5 / 90 percent of the width
and the content between 40.5 and 78.5 percent, whatever the cast or the backdrop (x 777 to 1507 in the owner's frame). Then, over a backdrop, `_stage` + `stand_zone.place` moved the figures sideways to wherever ground was
(up to 25 percent of the width) and never looked at the card. The turtle's slot (28.5 percent) was moved to 49.5 percent (x 951) and stood in the middle of the card. Nothing checked card against figures.

## 2. The fix

One pure function of the zone and the frame, computed offline and stored (`backend/lambdas/engine/stage_plan.py`; the renderer reads only `backend/lambdas/common/vector_stage_plans.json`).

Per backdrop and served shape:
* **the ground line**: ONE straight feet row `y` (share of the height), the same for every cast size. Chosen as the row where the most cast sizes (1 to 3, then 4) have a valid plan, preferring figures that keep their size, then the
  lowest row (nearest the viewer); never below the caption lines (`FEET_GAP` 0.025 of the height above them) and never above 30 percent of the height;
* **the walkable x runs** on that row (`runs`);
* **a plan per cast size N = 1, 2, 3, 4**: the x of every figure (cast order kept, left to right), the figure height (a share of the frame height, from the nominal 0.60 / 0.54 / 0.50 / 0.46 in 16:9, smaller with distance and
  never below 0.72 of nominal), and the board rectangle.

### Rule table

| N | 16:9 (wide) | 1:1, 4:5, 9:16 (square and tall) |
|---|---|---|
| 1 | The figure on its side (the planner's `side` is honoured when that side has a plan, else the other), as near as the ground allows to 20 percent from the edge. The board on the OTHER side of the frame, wholly beyond the figure, 33 to 52 percent of the width wide. | The figure left or right (30 / 70 percent), on the line. The board ABOVE its head, full width. |
| 2 | **Between** only if both figures can stand near the two edges and the clear gap between their bodies (minus 2.5 percent each side) is at least 42 percent of the width: the board is centred in the gap. Otherwise **beside**: both figures together on the side that leaves the board the most room, board on the other. | Both in a row on the line, centred on the nearest ground, board above. |
| 3 | The three TOGETHER on one side (the side that leaves the board the most room; ties: left), the board on the other side, 33 to 52 percent wide. | A row of three, board above. |
| 4 | As 3 (a tighter group, smaller figures). The product still serves at most 3 characters (API and `presenter.MAX_CAST`); the plans for 4 are stored and tested, and the layout accepts 4. | A row of four, board above. |

Always: the figure's body box (measured silhouettes, 58 units left and 88 right of the feet, 300 high at the figure's scale; the fox and cat tails reach 85) keeps 3 percent of the width from the frame edge; heads stay below the
top margin; figures are 140 drawing units apart (bodies do not touch); the board stays inside the frame's safe box (margins, top margin = clear of the corner mark's rows, above the caption band), keeps 2.5 percent of the
width from the bodies, is never smaller than 33 percent of the width (wide) or 15 / 20 / 18 percent of the height (9:16 / 1:1 / 4:5), and is drawn BEFORE the figures (so it can never be in front of one, and because nothing overlaps it
is never behind one either). A board that is a card, a chart, a picture or a hand-drawn board uses the same rectangle; a scene with no board (`talk`) keeps the same places so the figures do not jump between scenes.
**No valid placement for a backdrop, shape and N: the backdrop has no plan for that N** (`stand_zone.holds` is False, `art_direction.stand_backdrops` / `_enforce_cartoon` already choose another backdrop and finally the drawn ground,
`ground_floor`, which has plans in every shape). Nothing about positions is in any prompt: the planner's prompt says "Do not write `character` or any layout"; the policy code (not the model) writes `side`; the renderer now ignores it for
2 or more characters and the plan decides (test `test_the_planner_cannot_move_a_conversation_the_plan_decides`). No prompt rule was added.

### Where it lives
* `engine/stage_plan.py`: `compute_shape` / `compute_zone` / `build_all` (the computation), `plan`, `casts`, `record` (read), `check`, `layout_problems` (the rules), `silhouettes`, `real_boxes` (measured sprites).
* `engine/stand_zone.py`: the mask now follows the scene's real zoom, push and pan (`MARGIN`, `MOTION_GROUND`, `MOTION_OBJECT`, `to_picture`); `place`, `depth_scale`, `derive_lines` (old free search) are gone;
  `holds` / `capable` / `eligible` / `violations` keep their API and now read the plans; `violations` also runs the board-versus-figures rules.
* `engine/scenes/elements/presenter.py`: `layout()` over a backdrop is `_stand`: it reads the plan. `_stage`, `_stand_one` and the fixed centre content of the old 16:9 backdrop layout are removed. The plain (no backdrop) layouts are unchanged.
* `common/vector_stage_plans.json` (new, 124 KB) and `vector_stand_zones.json` (its `ground_line` per shape is the plan's line, band y +- 0.004, casts 1 to 3).
* `scripts/vector_stage_build.py` (builds both from the zones and `scripts/vector_stand_overrides.json`, no model call; `--check`), `scripts/stage_verify.py` (every plan, the engine's layout), `scripts/stage_audit.py` (the
  thumbnail audit), `scripts/stage_stills.py` (the pictures). `vector_stand_build.py`, `vector_stand_rederive.py` and `procedural_ground_build.py` now call the same build.

## 3. The data that was corrected

* **The zoom (all 159 backdrops, and the drawn grounds are exempt because they are painted in frame coordinates).** The mask is drawn for the scene's whole motion: the ground must hold at 9 poses of its layer (z 0.4: scale 1.12 to
  1.153, pan +- 0.013 of the width) and a hazard blocks at 9 poses of the nearest layer (z 1: scale 1.12 to 1.198, pan +- 0.025), then eroded 1.8 percent of the height (was 2.2 percent for everything). All 157 manifests use the default
  push 0.07 and pan 0.025 (checked in the QA catalog bucket).
* **By eye** (`scripts/vector_stand_overrides.json`, applied by the build; polygons in thumbnail coordinates):
  * `playground_empty`: the lawn (y 0.55 and down) minus the play structure with its stairs and slide, the two swing legs, the seesaw, the sandbox and the two corner bushes.
  * `science_museum_exterior`: the fountain and its pool were not a hazard (the audit put the feet in the pool): hazard added.
  * `hospital_exterior`: the round planter at the entrance: hazard added.
* **How the class of error was looked for** (no model, USD 0.00): `stage_audit.py` compares the colour under every planned foot with the colours of the whole ground mask on the thumbnail (a foot on stairs, a pool or a
  desk is on a surface almost no ground pixel resembles). It ranked the (backdrop, shape) pairs; I looked at the ranked ones from the top (`audit_suspects.jpg`) and at a contact sheet of every backdrop with its planned feet
  (4 pages of 20). Real errors found: the playground stairs, the museum fountain, the hospital planter; a library desk top that an earlier rule had refused for lack of a line is still refused (I
  tried reviving it and the audit caught the feet on the desk, so the revival was removed). Not errors (checked by eye): road and runway scenes (flagged for lane markings), pond and river backdrops with the feet on the
  bank a few rows above the water. **Not looked at individually:** the water edges of the pond and river backdrops are 2 to 5 percent of the height from the feet; this is the polygon quality of the original model audit.
* **Eligibility (`usable` = may hold characters), before to after:** 125 to 61 of 159 backdrops. Cast sizes held per shape (1 / 2 / 3, then 4): 16:9 78 / 61 / 60 to 57 / 54 / 49 (43 hold four); 1:1 107 / 78 / 77 to 54 / 52 / 51 (49);
  9:16 5 / 4 / 3 to 5 / 5 / 5 (4); 4:5 12 / 5 / 3 to 6 / 5 / 5 (5). The 64 backdrops that lose their characters (the ones I measured: all of a dozen) have their ground starting at 77 to 82 percent of the frame height on screen (the lawn or floor begins
  where the caption lines are, once the zoom is applied), so a whole figure cannot stand on it above the captions; before, the old mask put the ground 12 percent closer to the centre and the figure on the lower edge of
  the picture; and in 1:1 / 4:5 the old layout cut the figure at the waist so its feet were off screen (now whole figures, as the owner wants). They stay available for scenes without characters:
  abstract_misty_lake_minimal, abstract_mountain_layers, airport_runway_plane, bank_building, bedroom_window_morning, bicycle_lane_city, camping_lake_night, cherry_blossom_temple, city_skyline_day, city_skyline_dusk,
  cloud_kingdom, coast_cliffs, cooling_tower_steam, deep_ocean_reef, dutch_windmill_polder, ev_charging_street, factory_skyline, geothermal_steam, glacier_arctic, greek_temple_ruins, highway_interchange,
  laboratory_building, library_entrance_hall, living_room_plants, market_square_stalls, medieval_castle_hill, medieval_village_street, mountain_lake, mountain_pass_road, office_tower_dusk, old_harbour_fort, old_town_street,
  pharmacy_street, pine_forest_valley, pirate_cove_island, railway_station_platform, research_lab_dusk, rice_terraces, rocket_launch_pad, rooftop_city_view, satellite_dish_field, skyscraper_district, smart_city_day,
  snowy_forest_night, solar_wind_farm, spa_stones_pond, space_playground_kids, stock_exchange_facade, submarine_deep_sea, swimming_pool, tall_city_tower, tall_forest_trail, tall_hospital_tower, tall_rocket_vertical,
  tall_space_vertical, tall_sunflower_field, tall_sunset_beach_vertical, tall_train_viaduct, telescope_hill_stars, train_through_hills, tropical_beach, underwater_castle_kids, vineyard_hills, winter_village.
  (Some backdrops keep 16:9 or 1:1 but not the other shape: the table above counts shapes.) The drawn ground (`ground_floor`, `ground_beach`) has plans for 1 to 4 characters in all four shapes and is the fallback.
  If more variety is wanted, the way is more backdrops whose lawn starts higher in the picture, or a caption position change, not a looser rule.

## 4. The owner's frame after the fix
`owner_frame_after.jpg`: same scene, same plan: the three on the lawn at one straight line in front of the play structure (y 0.773 of the height, caption lines clear), the board on the other side, nothing overlapping.
`diag_new_mask.jpg`: the new ground (green) follows the lawn on screen; the line (yellow), the three feet and the board (cyan).
`contact_sheet.jpg`: playground 16:9 and 1:1 with 3 characters, tall rainbow 9:16 and 4:5 with 3 (the playground is a landscape picture, so it is served in 16:9 and 1:1 only), playground 16:9 with 2 (board beside), museum
16:9 with 2 (board between).

## 5. How to add or correct a backdrop
1. Add the backdrop to the catalog as before (`vector_catalog_*`), and its stand record: model audit (`vector_stand_audit.py`) or by hand: `ground` and `hazards` polygons in the thumbnail's coordinates, `native` shape.
2. If a polygon is wrong, do NOT edit the zones file: add `{"<id>": {"add_hazards": [...]}}` (or `ground`, `hazards`, `reason`, `add_reason`, `usable`, `disabled`) to `backend/scripts/vector_stand_overrides.json`.
3. `python backend/scripts/vector_stage_build.py` (no model call) rewrites `vector_stand_zones.json` and `vector_stage_plans.json`; look at the planned feet with `python backend/scripts/stage_audit.py --thumbs <dir with <id>/thumb.jpg>` and at
   `stage_stills.py`; commit both JSON files. `vector_stage_build.py --check` and `test_the_stored_plans_are_exactly_what_the_build_script_computes` fail when they are stale.
4. A backdrop with no plan in any shape is simply not offered to characters; nothing else to do.

## 6. Verification
* `backend/tests/test_stage_plan.py` (19 tests): stored plans equal the computation; determinism; every plan keeps every rule for every backdrop x shape x N 1..4 (both sides for 1); the renderer's own layout obeys the plan with
  and without a board (449 plans); the planner's side changes nothing for 2+ characters; measured silhouettes never overlap the board and stay in the frame; the board is drawn before every figure; the rule table for N = 1, 2, 3/4
  and the square/tall frames; refusal; the owner's frame (fixture `tests/fixtures/stage/owner_beat0.json`); the zoom constants equal the renderer's; the corrected zones; every character's feet on the line and inside the body box.
* `backend/scripts/stage_verify.py`: 1142 layouts (61 backdrops, all shapes, N 1..4, with and without board, both sides), 0 failures; prints the table above.
* Suites run (`scripts/record_test_run.py --by r206-stage`, `test-evidence/`): stage plans, stand zone, sea backdrop, art direction, presenters, arms, vector policy / presenter / cast / scene, polyglot, look choice, whiteboard policy,
  cap fallback: 594 passed. Not run: the full suite. One CDK test of `test_presenters.py` fails in a fresh worktree (needs the built Lambda layer folder); it is deselected in the final record and unrelated.
* Existing tests changed: `test_stand_zone.py` thresholds for the number of 16:9 backdrops that hold 3 and 1 characters (40 / 60 to 40 / 50: the stricter rules above). Nothing else.
* Spend: USD 0.00 (no model, no render of a video; stills only; QA reads: S3 and DynamoDB, read-only).

## 7. Not verified / limits
* The ground of a catalog picture is approximated by the layer depths 0.4 (ground) and 1.0 (objects); the real layers of a scene differ and a few objects sit in a middle layer. Real frames at the end of the scene were not checked
  for every backdrop; the playground, egypt and museum were checked at several times.
* Polygons from the model are coarse; I reviewed by eye the audit's ranked list and every backdrop's planned feet on the thumbnail at 300 px, not each polygon edge at full size.
* Four characters are planned and tested but not served (the product limit is 3).
* QA is not redeployed: the engine code, `vector_stand_zones.json` and `vector_stage_plans.json` ship in the Lambda zip.

## 8. Stage quality (R208, 2026-11-29): a floor for the figure scale, a ranking, the places of a video

Finding (QA video `3d2fd4e0-029a-4b4d-85d4-a9bbea5f418e`, parrot + turtle + fox, 16:9): the rules of section 2 hold (feet on the line, board on its own side) but the composition is weak. Backdrop `coin_hills_whimsical` has a walkable run of
x 0 to 0.276 on its line, so the three were drawn at the plan's minimum shrink (0.72 of the size factor; 0.329 of the frame height, 0.66 of the nominal 0.50 once the distance is counted), packed into the left 28 percent of the width, a big
painted coin right behind them, and the same backdrop for all 13 scenes. No model call, no new video, USD 0.00.

### 8.1 The score and the floor
`stage_plan.quality(backdrop, shape, n)` reads the stored plan (no picture, no model) and returns: `rel` the figure scale relative to nominal (16:9: the plan's figure height over the nominal share of the cast size, 0.60 / 0.54 / 0.50 / 0.46, so the
loss to distance counts as the viewer sees it; the other shapes: the size factor), `fig_h`, `board_w`, `board_h`, `gap` (clear space between the bodies and the board), `mode`, `tier`. `backend/scripts/stage_quality.py` prints it for every plan (`--csv`, `--before`).
**Clutter behind the figures is not scored**: the stored zones hold the ground and the hazards that block it, not the painted objects behind the figures (the coin is not in any polygon); that needs the picture (vision), so it is skipped.

Data (stored plans before the rule, rel = figure height over nominal): 16:9 one character 0.81 to 0.97 (median 0.97, only distance); two 0.70 to 0.97 (10th percentile 0.84); three 0.66 to 0.97 (10th percentile 0.76; of 49 plans 4 at the 0.72 minimum, 2 at 0.8, 3 at 0.9);
four 0.69 to 0.97. 1:1: 95 of 99 one-character plans (both sides counted) and 51 of 52 two-character plans were at full size; 4:5 and 9:16 all at 1.0. Sweeping the floor over the whole catalog (backdrops holding 2 / 3 characters in 16:9): floor 0.70: 52 / 44; **0.80: 49 / 43; 0.85: 48 / 43**;
0.90: 46 / 38; 0.95: 44 / 36. 0.80 to 0.85 is a plateau (nothing in between exists), the next step costs 5 more backdrops for N=3, so:

**Rule: a plan for 2 or more characters whose figures would be below `MIN_REL = 0.85` of nominal does not exist** (`stage_plan.metrics` refuses it, in every shape; the existing refusal path then applies: `holds` is False, `stand_backdrops` / `_enforce_cartoon` pick another
backdrop and finally the drawn ground). One character is exempt (its figure is never shrunk to fit, only by distance; the lowest is 0.81). A narrower board or the board-above-heads layout does NOT restore the scale in 16:9: the limit is the walkable run on the ground
line (the group needs 2 pitches of 140 units plus the bodies), not the board, so the answer is another backdrop. The build picks the ground line per backdrop as before (most cast sizes first, then largest scales), now with the floor inside, so a row that only fits
the group small is not chosen when another row fits it bigger (3 backdrops changed rows: `forest_cottage_kids` 1:1, `hospital_exterior` and `river_valley_morning` 16:9).

Eligible backdrops (stored plans; `usable` 61 of 159 as before: one character keeps every one of them):

| shape | N=1 | N=2 | N=3 | N=4 (not served) |
|---|---|---|---|---|
| 16:9 | 57 to 57 | 54 to **48** | 49 to **43** | 43 to 35 |
| 1:1 | 54 to 54 | 52 to 52 | 51 to **50** | 49 to 46 |
| 4:5 | 6 to 6 | 5 to 5 | 5 to 5 | 5 to 5 |
| 9:16 | 5 to 5 | 5 to 5 | 5 to 5 | 4 to 4 |

Lost in 16:9 for two characters: candy_hills, classroom_window_view, container_port_cranes, river_valley_morning, science_museum_exterior (its "board between" case), server_corridor. For three: **coin_hills_whimsical**, hospital_exterior, river_valley_morning, road_trip_highway,
snowy_peaks_cabin, toy_village. Lost in 1:1 for three: cycling_road_hills. After the rule, in 16:9 with three characters, 34 of 43 backdrops hold them at (nearly) full size (rel at least 0.95), 9 a little smaller (0.87 to 0.95); with two, 41 of 48 and 7.

### 8.2 The ranking
`art_direction.stand_backdrops` takes the capable backdrops (those that hold the cast in this shape) and keeps the topic-near ones (score at least `CREDIBLE`), at most 3. The order is now: **tier first** (0 = figures at 0.95 of nominal or more, 1 = between the floor and 0.95),
**then the topic score** (as before), **then the id** (so equal scores never depend on the order of the search). Before, the topic score alone ordered them. The neutral fallback (no topic match) uses the same key. In the saved QA plan the candidates were
coin_hills_whimsical (no longer holds three), flower_meadow (rel 0.93, tier 1), spring_orchard (rel 0.97, tier 0): the new order is spring_orchard, flower_meadow.

### 8.3 Backdrop variety across scenes: what the rule is, what was built
Today (`art_direction._enforce_cartoon`): **a conversation (2 or more characters) stays in ONE place for the whole video** (code comment: "the characters do not move"; there is no statement about it in `docs/STAGED.md`, `docs/CARTOON_GROUND_2026-11-28.md` or the tracker, so it is a decision in the code only).
**One character**: with 2 or more backdrops and 6 or more presenter scenes the set changes once, half way (the third backdrop `stand_backdrops` offers was never used).
- **Not changed in R208: the conversation** (R212 changed it on the owner's word: once, from 10 scenes on, at a chapter boundary; section 9.1). The QA video is a three-character conversation: one place by design, continuity of place, and the three do not teleport. I did not touch it. Recommendation if the owner wants more variety there: a second place only from 10 presenter scenes on, at
  a chapter boundary (the heading changes), once, with the same cast and the plan of the second backdrop (the figures change places at that cut, which a cut hides); it needs the owner's word because it changes a deliberate rule.
- **Built: one character.** `art_direction.stretch_scenes(n_scenes, n_backdrops, n_cast)`: 1 character, 2 or more backdrops, 6 or more presenter scenes: the places are shared out evenly among at most 3 backdrops, a place lasting at least 3 scenes, changing at fixed scene counts
  (two places: half way, exactly as before; three places: thirds, 12 scenes = 4 + 4 + 4). Never two different places inside 3 scenes, never the same backdrop twice in a row (the list holds distinct ids). Tests: `test_the_places_of_a_video_follow_a_fixed_rule`,
  `test_a_presenter_video_changes_place_at_fixed_scene_counts_a_conversation_never`.

### 8.4 The engine's own layout on the saved QA plan (stills, 1080p, local, no model)
`backend/scripts/stage_stills.py OUT --timeline timeline_r1.json --scenes 3,11 --tag before|after [--backdrop ID]` (scene packages read-only from the QA catalog bucket; "before" with the stored plans of 8d09240, "after" with the new ones and the backdrop the new ranking picks). Files in `docs/design/cartoon_stage/`:
`r208_scene03_before.jpg` / `r208_scene03_after.jpg` ("Three ways to say hello"), `r208_scene11_before.jpg` / `r208_scene11_after.jpg` ("Three greetings").

| | before (coin_hills_whimsical) | after (spring_orchard) |
|---|---|---|
| figure height, share of the frame | 0.329 | 0.486 (+48 percent) |
| scale relative to nominal | 0.66 (size factor 0.72) | 0.97 |
| group on the line | x 0.07 to 0.25, line y 0.699 | x 0.20 to 0.47, line y 0.764 |
| board width, share | 0.52 | 0.35 (at the 0.33 minimum; the title wraps to two lines) |
| behind the figures | a coin about 17 percent of the width wide, behind the parrot and the turtle | a blossom tree and the hills; the board covers the house |

The same plan, the same text, the same scene timing; only the backdrop (and so the stage plan) differs. The board is narrower after (it takes what the figures leave); that is the price of figures half as big again, within the rule table.

### 8.5 The 'hHHallo!' heading
(R208: "planner content, not touched". R212 found the cause and repairs it deterministically: section 9.3.) Planner content. There is **no heading text normaliser**: `presenter.sanitize` collapses spaces and cuts a heading at 48 characters (`_s`), nothing else (no casing, repeated-letter or language check). A deterministic one would be a separate task (and a risky one for headings that are
words of another language); the test `test_there_is_no_text_normaliser_for_headings_yet_only_spaces_and_the_length_limit` records the present behaviour.

### 8.6 Verification and what ships
`test_stage_plan.py` 27 tests (8 new: floor, the coin_hills case, one-character exemption, quality numbers, ranking order and ties, the places rule, rotation through `enforce`, heading finding; stored plans equal the fresh computation as before); `stage_verify.py` 1094 layouts, 0 failures;
`vector_stage_build.py --check` up to date. Files for the deploy: `backend/lambdas/engine/stage_plan.py`, `backend/lambdas/engine/art_direction.py`, `backend/lambdas/common/vector_stage_plans.json`, `backend/lambdas/common/vector_stand_zones.json` (Lambda zip). Scripts and docs only: `backend/scripts/stage_quality.py`,
`backend/scripts/stage_stills.py`. Not verified: a real video with the new plans (none was made: spend rule); the 9 backdrops in tier 1 were judged by number, not by eye; clutter behind the figures is not scored.

## 9. R212 (29 Nov 2026): two places for a conversation, list numbers next to a badge, the 'hHHallo!' heading

All three are deterministic code on the planner's output (owner rule "don't bias the prompt": no prompt rule, no extra model call). Owner decisions of 29 Nov: "place change: yes", "strip list numbers: yes". Spend: USD 0.00 (no live call; stills are rendered locally from the saved QA plan).

### 9.1 A conversation changes place once (`art_direction.two_places`)
Until now a conversation (2 or more characters) stayed in ONE backdrop for the whole video (section 8.3). Now, **from 10 presenter scenes on, it changes place once**, at a chapter boundary. Rules:
- **When:** fewer than `TWO_PLACE_FROM = 10` presenter scenes: unchanged (one place). At most ONE change per video. Each place lasts at least `STRETCH_MIN = 3` scenes. One-character videos keep the sharing rule of 8.3 (up to 3 backdrops, at least 3 scenes each) untouched.
- **Where (what the planner emits, nothing invented):** `beat["chapter"]` is the title the planner (v3 sections, v2 chapters) puts on the first beat of a chapter. The chapter break **nearest the middle** of the presenter scenes wins (ties: the earlier one). A chapter on a scene without a character (a
  cartoon-only scene) moves to the next scene with characters. If the plan has no usable chapter break (none, or only at the very start or end), the fallback is the scene nearest the middle where the content beside the characters is NEW (a different heading, points, chart, picture or board; not a `held` repeat,
  not a talk-only scene). One topic all the way: no break, one place. The result is recorded in `plan["look"]["places"] = {cut, beat, by: "chapter"|"topic", first, second}`.
- **Which backdrop:** `art_direction.second_place` over the video's eligible set (`stand`, the list `stand_backdrops` already ranked: full-size figures first, then the topic score, then the id; each already holds this N in this shape). The first place stays `stand[0]` (the first half is exactly what it was). The second is another
  entry of the set that has a stage plan for the same N; among those: best tier first (>= 0.95 of nominal), then the one that leaves every character on the same side of the frame as in the first place (`stage_plan.slot_sides`: a character's side is `x < 0.5`), then the ranking's own order. No other eligible backdrop: one place, as before.
  The characters keep their order left to right (slot i is cast[i] in every stage plan); the side is kept where the slot geometry allows (for 3 characters the group stands on the left or the right of the frame depending on the backdrop, so a second backdrop of the other side swaps the group's side: 79 percent of the 303 pairs
  stage_verify builds keep every character on the same side).
- **Stage rules:** nothing new to implement: each place's layout IS that backdrop's stored stage plan (one ground line, the board opposite the group, `MIN_REL` 0.85 floor, board drawn before the figures, ground masks fitted to the renderer's 1.12 zoom).
- **Limit:** the eligible set is the topic-near list (at most 3). When the topic left only one eligible backdrop, there is no second place and the video stays in one (no extra search, no model call, to keep the rule deterministic).

Saved QA video (`c1b69abd`, 90 scenes, 8 chapters, parrot + turtle + fox): chapters start at scenes 0, 11, 22, 33, 44, 57, 68, 80; the middle is 45: **the cut is scene 44** ("Colours and animals with a funny mix-up", `by: chapter`), `playground_empty` before, `rainbow_meadow` after (eligible set of its candidates). Stills (local, 1080p, the engine's own renderer, `backend/scripts/stage_stills.py`
`scene_still`; JPEGs under 300 KB in `docs/media/r212/`): `r212_scene43_playground_empty.jpg` (last scene of the first place), `r212_scene44_before_same_place.jpg` (what scene 44 was: same playground), `r212_scene44_after_second_place.jpg` (the rainbow meadow: same characters on the same left side, the same
kind of single ground line, the board on the right).

### 9.2 List numbers (`engine/text_clean.py`, `clean_list_items`)
The renderer draws a number badge next to every presenter point and in the numbered bullet looks (rail, spotlight, cards, and icons when the list falls back to numbers). A planner item such as "1. hello (English)" therefore showed "1" twice. The leading number is now dropped, at the two places that normalise list items before drawing
(`presenter._sanitize` for the points; `list_scenes.draw` for bullets, only for the looks that draw a badge). Patterns: `1. Foo`, `1) Foo`, `(1) Foo`, `1 - Foo` (also en and em dash), one or two digits, then the separator and a space. **Only when the whole list is numbered in order** (item k starts with k; one item counts if it starts with 1): a mixed list, an
out-of-order list, a list that does not start at 1, German dates ("1. Mai", "3. Oktober"), "3 reasons", "2026 plan", "5G", "1.5 million", "1-2 years", "1.º premio" and headings (they have no badge) are all untouched. The QA counting list "1 - one / 2 - two / 3 - three" becomes "one / two / three" under the badges 1, 2, 3. Not covered: the numbered step badges of flow diagrams (a
separate drawing path, not seen in the saved plans).

### 9.3 Root cause of 'hHHallo!' (a heading, QA video `3d2fd4e0`, not `c1b69abd`)
The lead's id `c1b69abd` (title "Hello, Hola, Hallo: ...", 90 scenes) has no such heading anywhere in its saved plan or timeline (headings "Hola", "Hallo"; the only "Hallo!" is a caption word). The string is in **`3d2fd4e0-029a-4b4d-85d4-a9bbea5f418e`** ("How to Say Hello in English, Spanish and German", 13 scenes, planner v3), beats 5 and 6:
`heading: "hHHallo!"`, `points: ["The h is loud in German"]`, narration "Eine stumme h? Lustig! Bei "hallo" hört man das h ganz laut: hhhallo!". The saved plan and the saved timeline carry exactly that string, and the deployed video draws it as stored (`docs/media/r212/r212_hHHallo_qa_video_frame.jpg`, frame at 41 s of the QA video). So it is **not a render problem**: no drop cap, no letter-reveal animation, no
overlap of two text layers (the heading is drawn once per line by `headline_motion.text`, whole). The v3 section writer turned the spoken joke "hhhallo!" (a stretched h) into the heading and mixed the case. Nothing in the pipeline normalised headings (R208 finding), so it reached the screen.
**Fix (deterministic, no prompt change):** `text_clean.collapse_stretched`, called in `presenter._sanitize` for the heading and the points: a word made of a lowercase letter, the SAME letter in capitals (one or more), then a lowercase continuation collapses to one letter, capitalised at the start of the text or a sentence ("hHHallo!" -> "Hallo!", "Say hHHallo" -> "Say hallo"). Brand and technical words never match
(iPhone, eBay, YouTube, McDonald, pH, mRNA, fMRI). Consistent stretches ("Hhhallo!", "hhhallo!", "HHHALLO") are left alone: they read as intended emphasis, and the captions keep the narration's own "hhhallo!". Proof: `r212_hHHallo_before.jpg` / `r212_hHHallo_after.jpg` (the engine's renderer on the saved scene 5, the heading is the only difference). Regression test with the real string:
`test_text_clean.py::test_the_real_heading_hHHallo_is_collapsed_to_Hallo`.
(Separately, the crossfade between two scenes blends the WHOLE frames, so two different headings overlap for 0.4 s; that is normal and was checked on this video, not the cause.)

### 9.4 Verification
`test_text_clean.py` 85 tests (table-driven: English, Spanish, German, negatives); `test_stage_two_places.py` 45 tests (the property over the stage plans for N = 2, 3, 4 and 10 to 40 scenes: at most one change, same characters in the same order, one ground line, feet on the ground and the line, no overlap with the board, silhouettes in the frame; the cut rule; `enforce`
end to end for 1, 2, 3 characters; the saved QA structure); `test_stage_plan.py` 27 (the two old assertions about "never" adjusted). `stage_verify.py`: 1094 layouts as before plus **303 first/second pairs (1212 layouts, N = 2, 3, 4, every shape), 0 failures**. Files for the deploy (Lambda zip): `backend/lambdas/engine/art_direction.py`, `stage_plan.py`, `text_clean.py`,
`scenes/elements/presenter.py`, `scenes/list_scenes.py`. Not verified: a real video end to end (none made: the saved plan and local stills were used); the choice of second backdrop was judged on one scene by eye.
