# R360: the neon lightboard with the person cut out (R325 + R344 as ONE feature)

Branch `r360-lightboard` (from main, with `origin/r325-neon-look` and `origin/r344-matte` merged). Not deployed. USD 0, no AWS, invented content only.

## 1. One look, not two
* The cut-out's own `lightboard` look no longer exists. `edit_split.clean_look` already read the word as `neon`; `recording_split.LOOKS` lost its `lightboard` row (a stored plan that says it is read as `neon` in `geometry`).
* `edit_split.look_default({look, cutout}, recording=True)`: `edit.look` said (paper, night, neon) always wins; else neon when `edit.cutout` is `person` or `key`; else paper. `clean_cutout(True)` is `person` (the bool of the first R325 hook).
* Plan: `layers.split.look` = that value, `layers.split.cutout` = `person|key` only when on. The intake schema (`_EDIT_SHAPE`) has both `look` and `cutout`; the prompt text stayed under the size guard (`_EDIT_READ` 2249 < 2250 chars; other sentences were tightened without changing meaning).

## 2. The render
Neon is black all over the frame (`LOOKS["neon"]`), the board is the neon board of R325 and takes all the room that the person's own-aspect panel leaves. With a cut-out the panel is the person alone: alpha from `panel_alpha`/`segment_graph(matte=)` (choke and soft edge of R344), no rounded card, and since R360 no card shadow either (`_static_layer` skips the panel shadow when `cutout` is on). The player's video is never cropped; only the background is removed. A chunk whose matte cannot be made renders the plain panel (logged `CUTOUT_UNAVAILABLE`).

## 3. CDK (the main stack sits AT the 500-resource limit)
QA with the prod flags is exactly 500 resources before and after this change (prod 496). A new `LayerVersion` would have been the 501st, so:
* **arm64 (qa, prod)**: the runtime is built INTO `engine_deps_arm64` (`ARCH=arm64 backend/layers/build_layer.sh engine_deps matting_deps`; `matting_deps/merge_into_arm64`). That layer is already attached to `v2_render_chunk` and `v2_render_chunk_hd` only, so the runtime is on those two and no other function. No new resource.
* **x86_64 (renderArch=x86_64 only)**: `engine_deps` is shared by every x86 function, so the runtime is its own layer, `MattingDepsLayer` (one resource), added by `EngineV2` to the two render functions only.
* `backend_stack` refuses an arm64 deploy whose built layer lacks `ai_edge_litert` (skipped by `CDK_SKIP_LAYER_CHECK=1`, for synth tests).
* `v2_finalize` may invoke the launcher (the `EDIT_PRICING_FN` pattern of R264; one statement, only the launcher): it asks for `edit_op cutout_refund`. No wallet right was added to any render-path function.

Unzipped size (code `backend/lambdas` without caches + layers; limit 250 MB = 262,144,000 bytes; the same bundle goes to both render functions):

| render arch | code | layers | total | free |
|---|---|---|---|---|
| arm64 | 28.2 MB | `engine_deps_arm64` with the runtime 125.6 MB (108 + 18.9 matting, rounded du) | 153.8 MB | 96.2 MB |
| x86_64 | 28.2 MB | `engine_deps` 147.5 + `matting_deps` 22.2 | 198.0 MB | 52.0 MB |

`tests/test_lightboard_cdk_r360.py` computes it from the built layer dirs when they exist (skips otherwise) and keeps a 20 MB margin.

## 4. Price (owner rule R358: a paid path has its own line)
* Knob `cutout_credits_per_minute` (default 10 ledger credits per STARTED output minute at the x10 reference scale = 1 credit-minute; scaled with the ledger like the other knobs; 0 = free).
* `quote_api.add_cutout` (inside `edit_route`, so the quote and Create share it): only for `edit.cutout` person or key, a recording-led video, a split layout that can be made (its supplement above 0). `price_of(..., cutout_ref=)` adds ONE line `edit_cutout` ("Cut-out of you from your background (returned if it cannot be made)") after the base and the extra-scenes line; the quote answers `edit_cutout {credits, mode, per_minute_reference, refund_if_unavailable, experimental}`.
* Create keeps the line on the row (`edit_cutout` in ledger credits, `edit_cutout_mode`). Return: a split that makes no board returns the boards' supplement AND the cut-out (`edit_refund.supplement` adds `edit_cutout`); a cut-out that falls back to the plain panel returns just its line, once (`edit_refund.cutout`, marker `edit_cutout_refunded`), asked by `finalize_handler` through the launcher when a rendered chunk comes back without `cutout`.
* Nothing else changed: 30 s plain 10, 3 min 30, 5 min 54, 1 min from a 64 s recording 13, 4K 1 min 60 (pinned by a test with the live knobs).
* Example: an 85 s recording in the split layout with a cut-out costs the base, the extra scenes and 20 (2 started minutes) as its own line.

## 5. Experimental label
Knob `experimental_cutouts` (default `person`; `key` is plain chroma keying). `capabilities.experimental.cutouts` + `cutout_note` (en, es); `edit_cutout.experimental` in the quote; `experimental: true` on the video record when `edit_cutout_mode` is in the list.

## 6. Still to do
Real-footage hair/glasses test (licence-clean clip), a live Lambda timing of `person` on an arm64 render function (the report's estimate is 47 s per video minute at 4 GB), the x86 wheel check on a real Lambda, app wording/UI for the cut-out switch and the Experimental label, the margin-report line for the cut-out (`scripts/margin_report.py`), and the real USD cost of the added render time once measured. Pre-existing and not touched: the R337 credit tests and the 495-resource guard of `test_grace_cdk_r264` fail on main already; `edit_supplement` is stored in app credits while the wallet breakdown is in ledger credits (at scale 10 the boards' return would be one tenth of the charge): check before the ledger scale is 10 live.
