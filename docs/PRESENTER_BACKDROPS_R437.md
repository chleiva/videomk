# Presenter backdrops (R437)

Owner brief (3 Dec 2026): around five business-casual, realistic, good-looking backgrounds for the new human presenter characters (R436): a bright open office, a glass meeting room with a skyline, a cosy home office, a co-working loft with brick and warm lamps, a neutral studio. Each in the four video shapes.

Status: **Live in production on 3 Dec 2026, commit `8dc0cc53`** (R484, docs/PRESENTERS_LIVE_R484.md): the owner approved them ("Make them live"), the server code with the 20 packages was deployed and the knob `presenter_backdrops_on` is stored as true in production (it is on by default on QA). Switch them off again without a deploy: `plans_admin.py config set presenter_backdrops_on false --stage prod`. There is no backdrop picker: the plan step chooses a backdrop by search over the catalog.

## 1. What ships

20 JPEG packages (5 backdrops x 4 shapes) in `backend/lambdas/engine/assets/presenter_backdrops/<backdrop>_<16x9|9x16|1x1|4x5>/` (`bg.jpg` plus a `manifest.json` with one raster layer, motion push 0.05 / pan 0.02). They ship inside the engine code package: no bucket, no fetch (`engine/scenes/elements/vector_scene.package_folder` looks there first). 2.1 MB in all (about 55 to 150 KB each, JPEG quality 90, progressive).

| Backdrop | Look | 16:9 / 9:16 / 1:1 / 4:5 (KB) |
|---|---|---|
| `office_bright` | bright open office, daylight, plants, glass partition, grey-beige floor | 113 / 111 / 83 / 98 |
| `meeting_glass` | glass meeting room, city skyline (sky toned down so a board keeps an edge), grey floor | 110 / 129 / 102 / 94 |
| `home_office_cosy` | bookshelf, warm lamp, monstera, wooden floor | 117 / 145 / 124 / 108 |
| `coworking_loft` | brick wall, warm hanging lamps, plants, pale wood floor | 149 / 151 / 134 / 132 |
| `studio_neutral` | soft gradient wall, desk lamp, empty floor | 66 / 66 / 65 / 53 |

Sizes: 2048x1152, 1152x2048, 1536x1536, 1280x1600 (a picture per shape: nothing is cropped from another shape, so no face or object is ever cut). Every picture is an empty room: no people, no text, no logos, a clean empty floor in the lower part for the feet, a calm wall in the middle where a board hangs.

Catalog: 20 items (`category: business`, `kind: raster`, `knob: presenter_backdrops_on`, one aspect each) in `common/vector_catalog_index.json`, **hidden** unless the knob is on for the run (`vector_catalog.load_index` filters items that carry `knob`; every reader of the catalog goes through it). With the knob off the catalog, the zones and the stage plans of the other 159 backdrops are byte-identical (pinned, section 4). Search vectors (Cohere Embed v4 via Bedrock, never Titan; a 384 px thumbnail as image vector and a description as text vector, 1024 d) make them findable by topic on QA ("glass meeting room with city skyline for a finance presenter" gives `meeting_glass_16x9` at 0.79). Ground zones and stage plans (feet row, figure sizes, board rectangles for 1 to 4 characters) are stored like every other backdrop (`vector_stand_zones.json`, `vector_stage_plans.json`, built by `vector_stage_build.py`), and `stand_zone` / `stage_plan` now know 1:1 and 4:5 as native shapes and a `served` list.

## 2. How they were made (provenance, spend)

* Generation: `backend/scripts/presenter_backdrops_r437_generate.py`, OpenAI `gpt-image-2.6-flare`, medium quality, at the exact shipped size, one prompt family (an out-of-focus eye-level interior photograph used as an empty background plate, with composition rules for the floor and the middle). 33 images in the ledger (candidates, up to two per shape); the chosen one per (backdrop, shape) is named in `docs/presenter_backdrops_r437/selection.json`. Every prompt, model, size, date and cost is in `docs/presenter_backdrops_r437/manifest.json`, with the sha256 of the source and of the shipped picture.
* Post (local pixels, no model): `backend/scripts/presenter_backdrops_r437_build.py --src <candidates>`, idempotent (same sources, same bytes): exact shape; a floor seam, where the model painted a patch of foreground floor against the far floor, softened into a ramp; one grade per backdrop (hue pulled to the 16:9 master, a light blur everywhere and a stronger one where a board hangs, exposure so the board paper keeps an edge, a soft vignette; the glass room also has a highlight roll-off); **the calm patch under the pinned watermark rectangle**; JPEG 90.
* Calm patch: the VideoMK lockup rectangle (`_locator._WM_RECTS`, pinned by `tests/test_watermark_r408.py`), grown 2.5 percent for the push-in and the pan, is replaced by a harmonic fill (the smoothest picture that meets the colours around it; a blur of a shelf next to a wall gave grey mud), feathered over 4 percent of the width. Result on the shipped JPEGs, measured on the pinned rectangle itself: mean gradient 0.01 to 0.26 grey levels per pixel (limit 0.5), luma std 0.4 to 16 (limit 19).
* Search vectors: `backend/scripts/presenter_backdrops_r437_vectors.py` (idempotent; the build keeps vectors already made).
* Spend, from `docs/presenter_backdrops_r437_spend.jsonl`: images and checks USD 1.644, search vectors USD 0.0124 (40 Cohere embeddings, estimate at list price), no regeneration in this pass (nothing needed it). Total about USD 1.657, under the USD 5 ceiling.
* Ownership: OpenAI assigns its right in outputs to the user (`docs/IMAGE_CATALOG.md` section 1.3); counsel should read it before production use. The pictures contain no real person, text or brand.

## 3. Honest weak points

* **Home office wood floor**: fine plank lines remain (caption band gradient about 2 grey levels per pixel, the busiest of the twenty; the caption chip is 80 to 88 percent opaque, so text stays readable). The calm patch under the mark in 9:16, 1:1 and 4:5 sits on the bookshelf and shows as a soft smear (it is under the lockup in the video, not hidden by it).
* **Co-working loft** is the busiest: the brick is blurred (sigma 5 px at 2048) to keep a board readable, so it is less crisp than the others.
* **Floors**: the grey polished floors of the office and the glass room were the worst for a hard horizontal seam in 1:1 and 4:5 (faint in 9:16). After the post a residue of at most 2 grey levels over 3 rows at 256 px remains (same order as the other backdrops); not visible on a phone, visible if one looks for it with the contrast pushed.
* **Glass room**: the sky had to be toned down (knee at 0.60 luminance, slope 0.45) so the paper of a board keeps 1.27 : 1 against it; it is a calmer, less sunny skyline than the raw picture.
* **Pot at the left edge of the 16:9 office and glass room**: its hazard box was removed, because the ground mask grows hazards with the push-in and the erosion and refused every 1-character v3 stage (the figure stands in front of the pot, feet below its base). A test now asks the real v3 layout for 1 to 3 characters on all 20.
* The pictures are AI generated: a close look at furniture details (chair legs, shelf books) shows the usual softness; they are blurred on purpose as depth of field.

## 4. Tests (`backend/tests/test_presenter_backdrops_r437.py`, 247 cases, offline)

Registry contract (every backdrop in every shape, size, manifest, valid ground mask with a mannequin on it, stage plan, hidden catalog item, search vectors, total size); readability measured on the real pixels (board paper against the median and the brightest tenth behind every board rectangle of the stage plans: at least 1.30 and 1.15 : 1; a white chip 1.28 and 1.13; white caption text on the theme's caption box over the brightest pixel of the caption band: at least 7 : 1 for every theme); calm zones (the pinned watermark rectangle, and the rectangle grown 2 percent, mean gradient under 0.5 and luma std under 19; the caption band under 2.2); the 159 zone entries, 61 stage-plan entries and 157 index items that existed before are byte-identical (sha256 fixture `tests/fixtures/presenter_backdrops_r437_existing.json`); the knob hides the items when off and lists them when on; the real v3 sketchboard stage is found for 1 to 3 characters on all 20; the provenance manifest matches the shipped bytes. The four calm pins stay green, each in its own process (`test_calm_golden_sketchboard_r434`, `test_calm_golden_r341`, `test_calm_golden_text_scenes_r424`, `test_maps_calm_golden_r425`). Pre-existing failures on main, unrelated: `test_plans.py::test_photos_per_video_follow_the_plan`, `::test_an_unlimited_account_is_held_only_by_the_technical_maximum`, `test_plans_cdk.py::test_plans_stay_frugal_with_cloudformation_resources`.

## 5. Review and switches

* Review sheets (contact sheet per backdrop across the four shapes; the same with a grey mannequin stand-in and the v3 board, one and two characters; `index.html`, mobile friendly): scratchpad `backgrounds_r437/review/` of the build session.
* The knob is `presenter_backdrops_on` (`common/plans.py`, `common/ai_knobs.py`): `PLANS_PRESENTER_BACKDROPS_DEFAULT` = 1 on QA, 0 in production (`plans_feature.py`); a stored value wins; `plans_admin.py config set presenter_backdrops_on true|false`.
* Rebuild: `python backend/scripts/presenter_backdrops_r437_build.py --src <dir of candidates>` (the 33 candidates with prompt JSON were in the session scratchpad; the shipped JPEGs and the manifest are the record). Re-embed after a changed picture: delete the item's `vi` / `vt` and run the vectors script.
* Not done: no video with a presenter on these backdrops was rendered (the human presenters of R436 are not merged); the mannequin sheets are layout checks, not a render.
