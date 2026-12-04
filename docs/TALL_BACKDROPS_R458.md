# R458: six tall cartoon backdrops, drawn in code (4 Dec 2026)

Why: the coverage matrix (docs/COVERAGE_MATRIX_R458.md) found that a cartoon in 9:16 had 2 backdrops that hold a cast, and 4:5 had 3 (the bar is 6). These six close it at no cost: each is an
original drawing written as plain SVG shapes in `backend/scripts/tall_backdrops_r458_art.py`. No model, no generated picture, no traced or third-party art; USD 0.00.

Status: on main, **not deployed**. The owner has **not yet seen the art**: the contact sheet is in `test-evidence/artifacts/` (record `tall-backdrops-r458-stills`). They are ordinary catalog items (no
knob): once the engine is deployed, a tall cartoon whose topic names one of these places stands there. To hold one back without a deploy of new art: set `"disabled": true` on its item in
`common/vector_catalog_index.json` and its zone in `common/vector_stand_zones.json` (the reversible retire switch every catalog scene has).

## What ships

| id | place | layers | motion | found for (keywords, English and Spanish) |
|---|---|---|---|---|
| `tall_city_street` | shops with striped awnings, pale skyline, two street lamps, a paved square | 5 | clouds drift | city, street, town, shop, market, ciudad, calle, tienda ... |
| `tall_forest_clearing` | two big trees, a wall of pines, mountains, an earth path on grass | 6 | clouds drift, the big trees sway | forest, woods, trees, nature, wildlife, bosque, naturaleza ... |
| `tall_moon_surface` | grey moon ground with shallow craters, a rocket, a habitat dome, a ringed planet, stars | 5 | none | space, moon, planet, rocket, astronaut, espacio, luna, cohete ... |
| `tall_classroom` | a warm wall with a window, a clock, a bookshelf, a globe, bunting, a wooden floor | 3 | none | school, classroom, lesson, study, exam, library, books, escuela, clase ... |
| `tall_harbour_quay` | stone quay with mooring posts, sea, two sailing boats, a lighthouse, gulls, a sun | 6 | clouds and gulls drift, the boats bob | harbour, port, boat, lighthouse, sea, coast, puerto, barco, mar ... |
| `tall_mountain_village` | chalets and a church under three snowy peaks, pines, a fence, a flowering meadow | 6 | clouds drift | mountain, village, alps, countryside, valley, montaña, pueblo ... |

* Canvas 1080 x 1920 (9:16). Served whole in 9:16 and as the centre crop in 4:5 (`vector_policy.SCENE_SHAPE`); never stretched to a wide shape.
* Package: `backend/lambdas/engine/assets/tall_backdrops/<id>/` with `manifest.json`, one SVG per depth layer (back to front, `z` 0 to 0.5), `thumb.jpg` (216 x 384) and `meta.json`. 13 to 29 KB of
  SVG each, 340 KB for all six: they ship **inside the engine code** (`engine/scenes/elements/vector_scene.package_folder` looks in `vector_scene.TALL_DIR` before the bucket), so there is nothing to
  upload and no IAM to change.
* Style: the catalog's flat look. Flat fills, one dark outline (`#3b3442`), sky blue, meadow greens and warm earth tones; far things get a lighter outline. No text, no logos, no people.

## The ground and the safe zones

* The ground begins at 0.589 of the height (`art.GY`) and the **lower 40 percent is flat and empty on purpose**: only low texture (floor joints, grass marks, small flowers, shallow craters). Fence
  posts, mooring posts, lamp feet and tree feet end by 0.62, behind the feet row.
* Stand zone (`common/vector_stand_zones.json`): one rectangle from 0.605 to the bottom, no hazards. `vector_stage_build.py` computed the stage plans exactly as for every other backdrop: the feet row
  at 0.711 of the frame in 9:16 and 0.806 in 4:5, full-size figures for 1, 2 and 3 characters, the board above them.
* Platform zones in 9:16 (engine/frame.py: header to 200 of 1920, bottom bar the last 320, button column the right 130): the board, the characters and the captions stay inside; the backdrop only
  shows sky or floor there. The `cast3_zones` stills in the contact sheet mark the three zones in red.
* Captions sit on the floor: its luminance spread is small (test: standard deviation under 22 grey levels, no dark object below 0.64).

## How the planner finds them (no model call)

The catalog search compares Cohere vectors. Making the two vectors per item is a paid call (about USD 0.004 for all six), and live spend is paused, so the items carry `"vectors": "pending"` and a
`keywords` list. `vector_catalog.search` scores an item without vectors by `keyword_score`: one whole word of the request that is a keyword gives 0.34, two or more 0.40 (the catalog's floor is 0.30,
the credible floor for a stage is 0.24). So "a day in a fishing harbour" stands on the quay today. A topic none of them names (for example a tax return) still gets the castle, the rainbow or the
drawn ground, as before. An item that has its vectors is never scored by keywords.

**Left to do when spend is allowed again:** `AWS_PROFILE=qa python backend/scripts/tall_backdrops_r458_build.py --vectors` (12 Cohere Embed v4 embeddings through Bedrock, about USD 0.004, written to
`docs/vector_catalog_spend.jsonl`). After that the six are found by meaning in any language, like the rest of the catalog.

## Rebuild and checks

* `python backend/scripts/tall_backdrops_r458_build.py` writes the packages, the six catalog items, the six stand zones and the stage plans. Idempotent; the other 177 items, 179 zones and 81 stage
  plans are untouched (checked: equal before and after).
* `python backend/scripts/tall_backdrops_r458_build.py --check` fails when a shipped file is not what the code draws. Never edit an SVG by hand: change the art code and rebuild.
* `python backend/scripts/tall_backdrops_r458_stills.py OUTDIR` draws the review stills with the real renderer (empty, three characters with the zones marked, one character, two characters in 4:5)
  and the contact sheet.
* Tests: `backend/tests/test_tall_backdrops_r458.py` (packages, catalog, stage plans and layout for 1 to 3 characters in both shapes, the empty ground, the keyword search, the stage choice by
  topic) and `backend/tests/test_coverage_matrix_r458.py` (the six cells pass; every package loads and draws).

## Honest weak points

* The art is simple and geometric: cleaner than the generated catalog scenes, with less texture. Side by side with `tall_castle_tower` it reads as the same family, not the same hand.
* The floors are plain by design. Without characters (a `vector_scene` beat with no cast) the lower part looks empty.
* Keyword matching is literal: "metropolis" does not find the city street until the vectors exist. English and Spanish only.
* In 4:5 the top and bottom 15 percent are cropped: the bunting of the classroom and the top of the big trees are outside the frame.
