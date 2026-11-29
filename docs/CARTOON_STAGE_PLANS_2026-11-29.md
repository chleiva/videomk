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
