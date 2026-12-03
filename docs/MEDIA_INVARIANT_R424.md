# R424: the media invariant, repair and real backdrops (build log of slices S0 to S3)

Owner order, 3 Dec 2026: "crack on with the research, the solution proposal and implementation, quickly, as a priority: product quality, we are going live soon". The research and design are
`docs/MEDIA_SOURCING_FALLBACK_R422.md` (root cause: a picture scene planned from the prompt "All about india" lost its image and `timeline.py` silently turned it into a bare title card).
This file records what was BUILT. Spend: USD 0 live (no model, speech, image or render-service call, no new video; local rendering and saved plans only).

Knobs (runtime, `plans_admin.py config set <knob> true|false`, no deploy; they travel in the request's and the plan's `ai` like the R308 knobs, so a request or an edit without them runs exactly as before):

| Knob | Slice | Default QA | Default prod | What it switches |
|---|---|---|---|---|
| `media_invariant_on` | S1, S2 | see each slice | OFF | the hard pre-render check and the deterministic repair of a lost picture scene |
| `text_backdrops_on` | S3 | see each slice | OFF | a real backdrop under every title-like scene (the repaired scenes always get one) |

Calm pin: `backend/tests/test_calm_golden_text_scenes_r424.py` (fixture `calm_golden_text_r424.json`, recorded BEFORE the first change) renders title, headline, list, chart, data, text and image scenes at 16:9, 9:16 and 1:1
through the real renderer and pins every frame (exact SHA-256 on the recording stack, a tolerant perceptual hash elsewhere). With the knobs off it must stay green, byte for byte. `test_calm_golden_r341.py` stays green too.

## S0 telemetry (always on, reads only)
- `engine/media_trace.py`: a per-beat trace the sourcing code writes to (`note(source, ...)`): searches per source, candidates returned, the catalog's best score against its floor, the reviewer's verdict,
  the queries tried. Stored in the beat's media as `media["search"]` (about 300 bytes). No-op when no trace is open; cannot raise. Instrumented: `catalog_pick.try_catalog`, `stock.gather`, `stock.scout_reviewed`, `make_clip`.
- `engine/media_contract.py` (S0 part): `has_media(beat, info)` mirrors exactly the branches of `build_timeline` that degrade to a title; `stats(plan, infos)` is the per-video record.
- The timeline step logs `MEDIA_CONTRACT video=<id> rev=<n> {json}` (warning level), emits one embedded-metric line (namespace `videomk/Media`, or `videomk/<stage>/Media`: PicturesPlanned, PicturesFound,
  PicturesLost, PicturesRetyped, PicturesMerged, PicturesBackdropped) and, on a first render, writes `media_stats` (a JSON string) on the video row. No new AWS resource.
- Record fields: `planned`, `found`, `lost`, `retyped`, `merged`, `backdropped`, `text_backdrops`, `lost_ids`, `beats`, `att` (searches per source), `cands` (candidates per source),
  `catalog_best_of_misses`, `review` (verdict counts), `searches`.
- `scripts/media_fallback_report.py`: read-only rollup over a stage's videos table (fallback share, repair mix, searches per source).

## S1 the contract and the hard pre-render check (knob `media_invariant_on`, default OFF on every stage until S2)
- `media_contract.check(plan, infos, missing)` lists every picture scene (image, clip, gallery, annotated_image) that would reach the renderer without a picture: code `no_asset` (the search found nothing or nothing passed the
  check) or `asset_missing` (the beat names a file that storage no longer has: the render would draw a placeholder). `has_media` mirrors exactly the branches of `build_timeline` that degrade to a title.
- The timeline step (`handlers/timeline_handler.py`) reads the plan's `ai` knobs, asks storage once per asset key (`awsio.head`, an error counts as present), and builds with the knob on:
  `timeline.build_timeline` calls `media_contract.enforce` first and, after the scenes are built, `check_scenes` as the assertion (bare card, placeholder, alt text of a picture used as the text).
  Any violation raises `MediaContractViolation` (it lists the scenes) BEFORE the render fan-out, so no render money is spent; the timeline step first writes the record (`mode: violation`, the scene ids and codes) on the video row.
- A scene that is a title although its beat planned something else (a map whose place could not be resolved, a collage without photos, ...) is marked `props.backdrop = {"kind": "auto"}` (`mark_fallback_titles`): a fallback is
  a designed text scene over a picture, never a bare card (real-look videos only; a whiteboard or cartoon video draws its own sheet).
- Render time: a timeline built with the knob on carries `media_invariant: true` (part of the chunk hash only then, so every other chunk hash is unchanged); with it `viz_scenes._placeholder` draws no card: the alt text of
  a picture on a plain card cannot appear.
- Knob plumbing: `common/plans.py` (None = stage default from `PLANS_MEDIA_INVARIANT_DEFAULT` / `PLANS_TEXT_BACKDROPS_DEFAULT`, set in `plans_feature.py`; no variable at all = off), `common/ai_knobs.py` (they travel in the request and the
  plan like the R308 knobs; a request or an edit without them runs exactly as before). No new AWS resource.
- Tests: `backend/tests/test_media_invariant_r424.py`: every degrade point of the R422 audit that applies at plan/timeline time (rows 1 to 5, 7, 9, 16, 18, 22 as picture scenes, rows 10 to 13, 19 and 20 as not-picture scenes), the knob-off legacy pin, the chunk hash,
  the owner's India plan, the storage check, the knobs, and the timeline step against moto (violation recorded, knob off unchanged, storage check).

## S2 deterministic repair (knob `media_invariant_on`, default ON on QA, OFF on prod)
`engine/media_repair.py`, called by `media_contract.enforce` for every violation `check` lists. No model, no network, USD 0. The narration is never dropped: every repair keeps the beat, its audio, its words and its timing
(the property test over 120 random plans pins that every scene keeps its id, start, duration and audio, and that the video is exactly as long as without the repair). In order:
1. **Retype a place to the existing `map` element.** `place_names` reads the scene's alt and search words; every span must resolve with the OFFLINE resolver (`scenes/elements/_resolve.py`, the bundled Natural Earth data: countries,
   regions, frames such as "South Asia" and "Europe", cities), the names must cover at least 60 % of the content words (view words such as "satellite view of", filler and years do not count), and no person or event cue
   (portrait, soldiers, parade, war, ...) may appear; a city written in lower case is skipped (a common word). The result is a `focus` map (`mode: focus`, up to 4 names, title "India and South Asia") with its `resolved` patch
   built offline, so no Wikidata call; the map budget of the element (`max_per_video` 3) is respected. The owner's satellite scene becomes the map of India and its neighbours (still in the scratchpad `media_invariant_r424/`).
2. **Merge with the neighbour's verified still.** The previous beat's picture, else the next one's: same asset, no second credit (it runs on the neighbour's scene and in the description), the Ken Burns move that CONTINUES the
   neighbour's (in/out, left/right swap, so the zoom ends where the next scene's starts: tested pixel-close at the cut), a user's own photo keeps its `photo` id so its contain rule (never a cropped face) still applies. Never across a chapter
   start, never more than two merged scenes per picture, never footage (a clip would restart), a gallery is not a source.
3. **A title over a real backdrop.** The narration's own first clause (`plan.card_text`), never the alt of the missing picture; `props.backdrop = {"kind": "auto"}` is resolved by S3 (a silent beat with nothing to say uses its punch word).
- It works on a COPY: the plan the timeline step stored is never changed, so an edit derives the same repair from the same plan and media. `MediaContractViolation` is raised only if the check after the repair still lists something.
- A file that storage no longer has is treated as lost before the check (`_without_gone`): the same repairs apply; the record carries `asset_missing`.
- `first_gate` `no_fallback_card` accepts a title that carries a backdrop (a designed scene) and still refuses a bare card.
- QA default: `plans_feature.py` sets `PLANS_MEDIA_INVARIANT_DEFAULT` to 1 on every stage but prod; `plans_admin.py config show` says the same.
- Tests: `test_media_repair_r424.py` (the owner's India plan: the satellite scene becomes the map, every other scene byte-identical; a reconstruction of the Explain WW2 queries, 17 picture scenes of which 7 lost; place/not-place table;
  merge, motion continuity, chapter, cap, footage, own photo; backdrop text; the property test over 120 random plans and masks; the knob-off byte-for-byte test over 40 random plans; the renderer draws the map, the merge is seamless, no
  placeholder card), `test_media_repair_e2e_r424.py` (the real handlers, moto, a real draft render: the stock search finds nothing, the video completes), `test_media_fallback_invariant_r422.py` (the xfail of R422 is now a plain test).

## S3 real backdrops under title-like scenes (knob `text_backdrops_on`, default ON on QA, OFF on prod)
- **Plan time** (`engine/backdrop_plan.py`, called at the end of `build_timeline`): `props.backdrop = {kind, ...}` on every title, quote, stat, counter, definition, kinetic text, bullets, checklist, ranking, versus, table,
  timeline, steps and chart scene (knob on), and, with the media invariant, on every repaired scene (`{"kind": "auto"}` from S2). Order: 1. the video's OWN verified photograph nearest to the scene (an image, a gallery shot, a framed photo),
  in the same chapter or at most 4 scenes away; 2. a frame of the video's own nearest stock clip; 3. one of the shipped 3D loops (`backgrounds/loops`, dark mode, only when BG_LOOPS is on and the index has one that fits);
  4. the procedural dark background with slow motion (`bg_animated`, mood table of `background.py`): never a plain colour. Only the footage look and the paper board (a whiteboard, cartoon, neon or night video draws its own sheet).
  The same picture may sit behind several text scenes in a row, drifting the other way on each. The timeline carries `media_backdrops {assigned, tiers}`; the video row `text_backdrops` and `backdrop_tiers`.
- **Draw time** (`engine/backdrop.py`, hooked in `Renderer._draw_spec`, nothing runs without the prop): a photo or clip frame is shrunk to a tenth, blurred, darkened to at most 0.32 of white (curve 0.85), enlarged in float and dithered
  (no banding), cached ONCE per picture and frame shape (three at most, emptied by `release_caches`), then each frame is one crop-and-resize with a slow drift and a 5 percent push. The scene is handed `theme_over(theme)`: a light theme borrows
  midnight's palette, text and muted colours are lifted to 4.5:1 and accents to 3:1 against the brightest pixel a backdrop can have. The layout code of every scene is untouched (they use the shared text_fit as before); captions keep the video's own theme
  and place; the watermark is drawn by the final stage and is not part of a scene's canvas (`test_watermark_r408.py` stays green). Calm and dynamic both render it.
- **Never face crops**: the picture is used whole (a centred cover at its own proportions, no focus point, no detail zoom) and blurred past recognition; a person's own photo is never repeated sharp.
- **Legibility is tested, not hoped for**: no pixel of a photo backdrop exceeds the cap for white, saturated, checkerboard and noise pictures at 9:16, 16:9 and 1:1 (so white text has 6.5:1 and over); the procedural backdrop's quiet middle clears 4.5:1 for four styles.
- **Cost, 1080p, Mac, 90 frames per variant, one process each** (`scripts/backdrop_stills_r424.py --one`): plain 25 to 27 ms a frame; photo or clip backdrop 37 to 39 ms (+11 ms); procedural gradient 74 to 76 ms (+49 ms, the existing `bg_animated` cost, last-resort tier only);
  4K title 59 ms plain, 75 ms with a photo. Peak memory: 330 MB plain, 307 photo, 293 clip, 276 gradient (the plain figure carries the same scene cache): no rise, so no Lambda memory change. A clip backdrop loads the clip like its own scene does.
  Stills before/after at 9:16, 16:9, 1:1 (scratchpad `backdrops_r424/`, regenerate with `python backend/scripts/backdrop_stills_r424.py --out <dir>`).
- Tests: `test_text_backdrops_r424.py` (60: contrast, cap, whole-picture, scene design unchanged, every kind at every aspect, calm and dynamic, cache bounded, tier order, chapters, which scenes, which looks, determinism, the India plan with both knobs,
  knobs alone, chunk hash, the timeline step records it), the calm pins `test_calm_golden_r341.py` and `test_calm_golden_text_scenes_r424.py` (knobs off: byte identical).
