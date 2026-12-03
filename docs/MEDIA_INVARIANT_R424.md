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
