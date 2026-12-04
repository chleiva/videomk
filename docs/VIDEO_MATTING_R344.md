# R344: the cut-out person on a black lightboard (build, branch `r344-matte`)

Status: built and tested locally, NOT deployed, no CDK change made (the exact change is in section 6). Spend: USD 0 (no AWS, no model API). This builds on the research branch `r344-matting` (licence audit,
benchmark and cost model in its copy of this file; its `backend/scripts/matting_proto.py` is not used). Owner request (R335/R336/R344): the PERSON of the uploaded video is cut out of their background and
shown on BLACK beside a neon sketchboard, so person and board feel like one scene. Rules: licence-clean, cheapest possible, deterministic where possible, NEVER crop or frame on heads (the video plays whole at
its own shape), the person stays the person's own video.

## 1. What was built

| Piece | Where |
|---|---|
| Typed field `edit.cutout` = `off` / `key` / `person`, default off, present only when asked | `common/edit_split.py` (`CUTOUTS`, `clean_cutout`, `clean_into`, `fields_of`); the request check's typed schema `common/intake.py` (`_EDIT_SHAPE`, `_EDIT_READ`); flows through `edit_intent` (same path as `layout`) -> route -> `plan_handler` -> `recording_plan.build_many(cutout=)` -> `layers.split.cutout` -> timeline -> chunk. No planner or writer prompt rule (a test greps for it). |
| `person` mode: `alpha_video(src, out)` | `engine/matting.py` |
| `key` mode: `key_alpha(src, out)` (green screen) | `engine/matting.py` |
| Compositing: `matte_over`, `matte_mask_graph`, `segment_graph(matte=)`, `matte_for`, `panel_alpha` | `engine/recording_split.py` |
| Black ground: look `lightboard` (colours only) | `recording_split.LOOKS` |
| Model + licence | `engine/assets/selfie/` (`selfie_segmenter.tflite` 249,537 B, `selfie_segmenter_landscape.tflite` 250,177 B, `LICENSE-APACHE-2.0.txt`) |
| Runtime layer recipe | `layers/matting_deps/` (`requirements-nodeps.txt`, `prune.sh`, README); `build_layer.sh` now runs an optional `<layer>/prune.sh` and accepts manylinux_2_27 wheels |
| Invented clip, proof | `scripts/matting_invented_clip.py`, `scripts/matting_proof_r344.py` |
| Tests | `tests/test_matting_r344.py` (17 tests) |

### `person` (the model)
Google MediaPipe Selfie Segmentation, run by Google's LiteRT interpreter (`ai-edge-litert`, Apache-2.0; the successor of `tflite-runtime`). Everything around the model is numpy + Pillow (OpenCV 141 MB and scipy do not fit
the layer):
1. The frame keeps its OWN aspect: it is scaled to fit the model's input and padded with its edge colour; the padding is cut off the answer. **Measured: stretching a 9:16 selfie into the 256x256 square made the model
   find nothing for most frames (mean confidence 0.003 to 0.07); fitting it with padding gives mean IoU 0.97.** Wide sources use the 256x144 landscape model, others the 256x256 one.
2. Motion-adaptive temporal smoothing at the model's size (still pixels are averaged with the last frame, moving pixels follow the new one): less flicker, no ghost on a moving hand.
3. The edge: bicubic upscale of the float map, a smoothstep between confidence 0.35 and 0.65 (the blurry band becomes a short clean ramp), a 1.6 px Gaussian feather.
4. Chunk friendly: `alpha_video(src, out, start=, duration=, warmup=8)` decodes 8 frames before the span, runs them through the smoother, drops them. Test: first frames of a separately computed chunk differ from the
   continuous run by less than 2 % of the alpha range.
5. Output: a grey H.264 video (high quality, full range), one frame per source frame of the span, working size (long side at most 720), aligned to the span's first frame. The renderer scales it to the panel.

### `key` (the green screen, no model, R336)
`key_alpha`: the key colour is the median of the corner patches of the FIRST frame of the source (the largest group of corners that agree, top two first, so wide shoulders in a lower corner do not poison it; fewer
than two agreeing corners = `MattingError`, the cut-out is refused and the plain panel is kept). Same colour for every chunk of a video. ffmpeg `chromakey` + erosion + soft edge produces the mask; `despill_chain` gives the
`despill` filter (green or blue) applied to the person's colour so no tint stays on the edge. One ffmpeg command; about 25x faster than real time on this Mac.

### Compositing in the split render
When the plan's `layers.split.cutout` is `key` or `person`, `render_chunk` makes its OWN span of the mask (`matte_for`, a temp file in the chunk's temp dir), feeds it as input 3 and `segment_graph(matte=...)` builds:
person video -> (despill) -> alphamerge with the mask (scaled to the panel, a 8 % choke that drops the faint fringe where the old background still shows through the soft edge) -> overlay on the board's ground at the
panel's place. The panel is the whole video at its own shape (R354 geometry, no crop, no face); no rounded card; the ground is the `lightboard` look (black, light headline). A cut-out that cannot be made
(no runtime, non-flat backdrop) logs `CUTOUT_UNAVAILABLE` and the chunk renders the plain panel (the result has no `cutout` key). Without a cut-out the graph is exactly what it was (tested).

## 2. Contract (for the neon-look agent, branch r325-neon-look)

```python
rs.panel_alpha(src: str, mode: str, *, start=0.0, duration=None, out=None) -> str
```
Returns the path of a grey H.264 video (the person's alpha), frame-aligned with the span `[start, start+duration)` of `src`, working size, the picture's own shape. `mode` = the typed `edit.cutout`
(`"person"` | `"key"`). The caller deletes the file. Raises `engine.matting.MattingError`; the caller keeps the plain panel.

Render hook, in `recording_split.py`:
* `matte_for(sv, source, start, seconds, tmp) -> {"path", "despill", "stats"} | None` (reads `sv["cutout"]`; `None` = off or unavailable).
* `segment_graph(..., matte={"despill": str, "choke": float})`: input 3 is the alpha video; the panel `[pan]` it produces is an RGBA-style (yuva420p) picture whose alpha is the person; it goes through the same
  motion (`PanelAnim`), insert-crossfade and overlay code as the rounded card. The neon look takes an alpha panel through this one place.
* `matte_over(bg, panel_rgb, alpha, xy, choke=, feather=) -> frame` is the pixel reference of the same compositing (numpy), for any Python-side layer.
* Where the look plugs in: `view["geo"]["look"]` is `"lightboard"` whenever a cut-out is on; `LOOKS["lightboard"]` is colours only (black ground, light headline). The neon agent may add the neon board card and recolour
  or replace this look; `_static_layer` also draws a soft shadow for the panel rectangle, which is black on black today (invisible) and should be skipped for a cut-out when the ground is not black.
* `view["cutout"]` is part of the chunk's hash (a key only when on); nothing else about the hash changes.

## 3. Licences

| Item | Licence | Evidence |
|---|---|---|
| MediaPipe Selfie Segmentation model (both files) | Apache-2.0, Google | model card (audit in the `r344-matting` doc, section 2); licence text bundled next to the model (copied from the mediapipe repo `LICENSE`) |
| `ai-edge-litert` 2.4.1 (LiteRT / TFLite runtime) | Apache-2.0, Google | wheel `License-File: LICENSE`; no GPL/LGPL code in the pruned set (2 shared libraries, 5 python modules) |
| numpy, Pillow, ffmpeg (imageio-ffmpeg) | already in the layer: BSD, HPND, GPL static ffmpeg as before | unchanged by this work |
| Not used | RVM (GPL-3.0), MatAnyone (S-Lab, non-commercial), RMBG-2.0 (CC BY-NC 4.0 / paid), rembg default (BRIA) | audit, previous branch |

Attribution: keep the Apache NOTICE for MediaPipe/LiteRT on the credits/legal page (as the audit's lawyer question 4 says); nothing is shown in the video. Not a legal opinion.

## 4. Size arithmetic (Lambda unzipped limit 250 MB for code + layers)

Measured here with pip into scratch folders, aarch64 cp312 wheels, the same flags as `build_layer.sh`.

| Part | MB (unzipped) |
|---|---|
| `engine_deps_arm64` (numpy 1.26.4 34 + numpy.libs 27, imageio-ffmpeg 49, Pillow 8 + libs 11, resvg-py 3) | 129.3 (132,372 KB) |
| `matting_deps_arm64` = `ai-edge-litert==2.4.1` pruned (`libLiteRt.so` 6.4, `libpywrap_litert_common.so` 12.9, 5 small modules) | 18.9 (built with `ARCH=arm64 build_layer.sh matting_deps`: 19,376 KB). Unpruned wheel: 43 |
| function code `backend/lambdas` without caches (includes the 0.5 MB model and every other asset) | 29.7 (30,412 KB) |
| **Total, render chunk function** | **177.9 MB: 72 MB free** (unpruned 202 MB, also fits) |

Why a SEPARATE layer: `engine_deps` is on every engine Lambda; the runtime is only needed by the render chunk functions (`v2_render_chunk`, `v2_render_chunk_hd`). x86 (`renderArch=x86_64`) needs the
x86_64 wheel of the same package (`ARCH` unset); same size class, not built here. The runtime needs only numpy (verified by running it with all of its other declared dependencies uninstalled), so `--no-deps`
is safe. Not verified here (Mac cannot run an aarch64 Linux library): that the pruned package imports on a real Lambda, and the cold start with 19 MB more layer. The libraries link only libc, libm, libstdc++, libgcc_s
(read from the binaries); the GPU/NPU delegates are `dlopen`ed only when asked for.

## 5. Quality proof (invented clips only, USD 0)

`scripts/matting_proof_r344.py` draws an invented person (a lit, textured cartoon figure with a mouth that moves and an arm that waves) on a cluttered, moving backdrop (colour blocks, some skin-coloured on purpose)
and on a flat green screen, with the exact silhouette as ground truth. Run output: `/tmp/vmk-w/proof/` (copied to the scratchpad folder named in the report).

| | frames | mean IoU | median | worst 10 % | min |
|---|---|---|---|---|---|
| `person`, cluttered backdrop, 270x480 (6 s) | 180 | 0.974 | 0.974 | 0.962 | 0.938 |
| `key`, flat green | 180 | 0.978 | 0.978 | 0.978 | 0.977 |

Contact sheets: `contact_person.png` (frame | model mask | truth | composite on black, 4 moments), `contact_key.png`. What shows:
* body, shoulders, neck, arms: clean edge. Hair: the model rounds it off (a smooth dome): this drawn hair is a flat shape, a real head of hair would be the weak spot (the research branch measured hair as the
  main weakness, worse than Teams/Zoom).
* A halo of a few pixels forms around the head where a coloured object is near it (a blue disc merged into the mask in one frame; small ghosts appear for a few frames near the hand/torso). These are the model's
  limits (it is a 256 px model); against BLACK they are less visible than on a bright scene.
* Not tested: real hair, glasses, a second person, fast hands, low light (no licence-clean real footage; the invented figure is far from the photos the model was trained on).

Earlier finding worth keeping: the first drawn figure (flat colours, huge torso) was not recognised at all, and stretching to the square made even the improved figure vanish. A real person is a better case than this
drawing, but the stretch result is a real implementation point, now handled.

### Throughput (this Mac, Apple silicon CPU, LiteRT 2 threads, other agents running; includes ffmpeg decode, resize, smoothing, upscale, edge, feather and the H.264 encode of the mask)
| Source | fps | ms per frame | model only |
|---|---|---|---|
| 1080x1920 (vertical phone) | 145 | 6.9 | 1.8 ms |
| 720x1280 | 148 | 6.7 | 1.8 ms |
| 1920x1080 | 163 | 6.1 | 1.0 ms |
| green screen key (270x480) | about 750 | 1.3 | n/a |

The model is tiny (1 to 2 ms): decode and mask handling dominate. One minute of 30 fps video = 1800 frames = about 12 s on this Mac for `person`, about 2.4 s for `key`.

### Estimated Lambda seconds and USD per video minute (NOT measured on Lambda)
Assumption (stated, conservative): Graviton Lambda at 4 GB (about 2.3 vCPU) runs 3x slower than this Mac: about 50 fps for `person`, 10x real time for `key`. Price arm64 USD 0.0000133334 per GB-s, 4,096 MB
(the HD chunk function; the matting adds to the chunk's own seconds, it is not a separate invocation), x1.3 for the 8 warm-up frames per 10 s chunk, retries and noise.

| Mode | extra Lambda seconds per video minute | USD per video minute |
|---|---|---|
| `person` | 1800 / 50 = 36 s (x1.3 = 47 s) | 47 x 4.0 x 0.0000133334 = **about 0.0025** |
| `key` | 180 / 30 = 6 s (x1.3 = 8 s) | **about 0.0004** |
| (research branch, Longpipe large/xl on Lambda) | 108 / 216 s | 0.011 / 0.021 |

So the MediaPipe route is 4 to 8x cheaper than the previous plan's Lambda estimate (and no queue, no spot instance, no EC2 ghost risk). A 10 s chunk gets about 8 s longer (limit 600 s). A live measurement on one
render Lambda would confirm the 3x assumption (a few cents; needs the lead's cap).

## 6. Pricing, deployment, what is left

* **Pricing: nothing changed.** `edit.cutout` adds no charge today. The added real cost is about USD 0.0025 per video minute (`person`) and 0.0004 (`key`). Per the R358 rule in AGENTS.md (everything that costs money is
  charged in credits at the plan's typical margin) cut-out needs its OWN credit line, decided by the lead; inputs: the numbers above, the split supplement it rides on (`engine/split_rules.quote`), and that it only applies to
  a split video. `recording_split.quote` is not touched.
* **CDK (not made):** (1) build and add a `matting_deps` layer (arm64, plus x86_64 for `renderArch=x86_64`) in `backend_stack.py` next to `EngineDepsArmLayer`/`EngineDepsLayer`, attached to `v2_render_chunk` and
  `v2_render_chunk_hd` only (`engine_v2.py` passes `engine_layer_arm`; it needs a second layer list); (2) `scripts/lv_layer_size.py`-style check on the sum (section 4). Until then `person` mode in a deployed render raises
  `MattingError("no LiteRT runtime")` inside `matte_for`, which is caught: the plain panel is rendered and `CUTOUT_UNAVAILABLE` is logged. `key` needs nothing new (ffmpeg only).
* **Left:** pass `cutout` from the quote branch (price line) and the app wording; the apps' request check reads the field already (schema), no UI yet; the neon board look (other agent); a real hair/glasses test set with a
  licence-clean real clip and a guided-filter edge refinement (the previous branch's slice 3); a live Lambda timing; the x86 wheel check; the render chunk hash is per chunk but the mask is recomputed per retry (cheap).
* **Needs a decision:** whether `person` ships with an Experimental label (hair), and the credit line.

## R374 (2 Dec 2026): the models now use builtin operators only; fail-soft; safety switch

- Live failure (QA, Step Functions 356bc620): `RuntimeError: Encountered unresolved custom op: Convolution2DTransposeBias` in every render chunk of a `person` cut-out. Cause: both Google models contain one MediaPipe custom op, which LiteRT resolves only through its default (XNNPACK-enabled) resolver. Reproduced locally with `OpResolverType.BUILTIN_WITHOUT_DEFAULT_DELEGATES` and `BUILTIN_REF` (both fail on the original, both load the rewritten files). The earlier proof ran with the default resolver, and the earlier live check used `key` only.
- Fix: `backend/scripts/matting_builtin_model.py` rewrites that one operator as the builtin TRANSPOSE_CONV v3 (same weights, SAME padding, stride 2, bias as 4th input); outputs identical (max abs diff 0.0), so the IoU is the one measured before. Modified copies are declared in `engine/assets/selfie/NOTICE.txt`. Sizes: 249,484 B and 250,124 B.
- Fail soft: `matting.make_mask` only ever raises `MattingError`; `recording_split.matte_for` catches everything and logs `CUTOUT_UNAVAILABLE mode=person reason=<class and 120 chars>`; a once-per-process pre-flight (`matting.available`) makes every chunk decide the same way; finalize returns the cut-out line once (`cutout_refund`) and the row's `cutout_not_made` adds the plain note.
- Safety switch: knob `cutout_person_enabled` (plans.py). False: `capabilities.cutout.options` = key, off; a `person` request is made as the plain panel, not charged, with the note `cutout_off` (en/es).

## 8. R377 (2 Dec 2026): the pale fringe of the old wall around the cut-out person

- Owner's QA video (Spanish, split_left, neon, `cutout=person`, 1:29, request 356bc620): the person is cut out on black but a pale ghost of the bright wall stays along the edge: 1 to 3 px of light grey around hair, ears, jaw and along the shoulder line. The wall of that clip was a light one.
- Diagnosis (measured on the owner's render, `scratchpad/halo/`; the 652 MB source is gone from S3 (transient upload), so the proof uses three of his frames pasted on a bright wall (two) and a dark wall with a camera-soft edge and the TRUE alpha known, then the real model and the real mask code):
  1. Two causes of about equal weight. (a) The model is 256 px: its 0.35 to 0.65 band, bicubic-upscaled and feathered 1.6 px, puts the edge 1 to 3 px OUTSIDE the person (measured on the 1 to 4 px just outside the true edge: mean luminance on black 28 to 31 where the wall is about 240, a dark wall still 10). (b) The edge pixels of the camera frame are themselves a mix of person and wall; weighted by the alpha they add the wall's brightness on black, whatever the mask. The renderer's 8 % choke only trims the lowest alpha, not the ramp.
  2. Not the cause: the padding of the model input (edge colour, cut off), temporal smoothing (the clip is still in the test; a moving edge gets the same fix per frame), the head dome (hair is not lost).
- Fix, deterministic, numpy + Pillow only, in `engine/matting.refine_edge` (called per frame inside `alpha_video`, before the mask is encoded; the render graph is unchanged):
  1. choke: erode the mask by `cutout_edge_choke_px` (default 1.0 px at the 720 px working size, about 1.5 px in the panel);
  2. colour coverage in a 4 px zone around the edge: local wall colour B and person colour F are measured from the pixels the mask calls wall and person; an edge pixel's coverage t is its place on the line B to F; its alpha becomes max(t^2, the mask eroded 3 px) (a half-wall pixel counts a quarter, so the wall does not light the fringe). Where person and wall have almost the same colour (contrast under 40 grey levels) nothing changes, so it cannot make holes;
  3. a 0.9 px blur so hair does not speckle.
- Knobs (`common/plans.py` -> `ai_knobs`; also env `CUTOUT_EDGE_CHOKE_PX`, `CUTOUT_EDGE_DECONTAM`): `cutout_edge_choke_px` 0 to 4 (0 = default 1.0), `cutout_edge_decontam` 0 to 1 (0 = default 1.0). 0 means unset, so use 0.01 for off. Honest limit: the render chunk does not call `ai_knobs.set`, so today the plan knobs do not reach `person` chunks; the env var on the render function and the keyword arguments do. Defaults are on for every new cut-out.
- Stills (they show a real face, so they are NOT in the repo): the scratchpad folder `halo/` of the R377 session. Result (frame: mean luminance on black of the 1 to 4 px band just outside the person; person area vs truth), before then after: bright wall 27.9 to 4.9 (area 0.99 to 0.98), bright wall 2 31.2 to 5.4 (0.996 to 0.988), dark wall 10.5 to 3.0 (0.99 to 0.98); inside the person untouched (alpha stays 255, mean difference below 1 grey level).
- Cost: +12 to 13 ms per frame on this Mac for a 442x720 mask (from about 10 ms to about 23 ms per frame; the model itself is 1 to 2 ms); about 23 s per video minute here, assumed about 3x on Lambda (about 70 s of extra Lambda time per minute, 4 GB: about USD 0.004 per video minute, inside the cut-out's 10 credits per started minute).
- Weak spots, not fixed: fine hair against a wall of its own colour (contrast rule leaves the old edge), glasses frames and thin straps (the 256 px model decides), a wall that changes colour behind the person (B is local, radius about 6 px), a white shirt on a white wall (the person stays at the model's edge, choked 1 px). Not run on real 30 fps footage with motion on a real wall: the three frames are one real person pasted on a synthetic wall.
- Tests: `tests/test_matting_halo_r377.py` (10 tests, synthetic disc, no model).

## 9. R383 (2 Dec 2026): branded clips (a saturated frame, a header, an inner picture, a flat band)

- Owner's test: a 1080x1920 conference clip (saturated blue frame and header, the speaker in an inner rectangle of about x 60-1020, y 405-1600 with burned-in name label and captions, a flat blue band below), split-left neon, `cutout=person`. Result: the person panel with ragged blue blobs smeared below it and along its lower edge, and the whole branded card shown in the panel.
- Root cause (measured locally on the real clip with the real renderer code, USD 0; stills are third-party content and NOT in the repo): (a) the 256 px person model continues the torso into the flat saturated band below the picture: alpha 0.16 to 0.77 (mean over the band) with large soft areas, so the band's blue shows on black. (b) The panel showed the whole portrait frame (header, frame, band) instead of the picture. NOT the cause: (c) R377 edge refine (same smear with refine off, `edge_choke_px=0.01 edge_decontam=0.01`, and with it on: mean alpha in the band 0.229 vs 0.219 at 5 s, 0.77 vs 0.76 at 20 s), no alpha above the picture (0.0 everywhere above y 400).
- Fix 1, `engine/matting.alpha_video` (per frame, before the R377 refine): `padding.padding_zone` finds large (>= 4 % of the frame), spatially flat (5 x 5 spread <= 2 grey levels), saturated (max-min >= 40), uniform-colour (within 16 of the zone median), hard-edged (>= 60 % of the zone's boundary a step of >= 30) areas that span >= 75 % of the frame's width or height; the mask is zeroed there (plus the pixels of the same colour within about 24 px of it, where the model's spill sits). Only those parts are dropped; the largest blob and everything else stays. Re-checked every 10 frames. Grey, black or white walls and clothes are never zones (not saturated); a shading shirt has no hard edge. Gate: if padding was dropped and less than 1.5 % of the frame stays person, `alpha_video` raises `MattingError("CUTOUT_MASK_PADDING_ONLY ...")`: the existing fail-soft path (log `CUTOUT_UNAVAILABLE reason=CUTOUT_MASK_PADDING_ONLY ...`, plain panel, the R374 refund note). Stats gain `padding_cut` (mean share of the frame the model had called person inside padding) and `cropped`. Knob-free; `alpha_video(..., padding_guard=False)` turns it off.
- Fix 2, `engine/padding.content_rect` (timeline step, only for a plan with a split layer, env `RECORDING_PADDING=0` turns it off): 5 frames spread over the clip (one small ffmpeg decode each) give the live rectangle. A side counts as padding only if (a) the strip from the frame edge to the line is static (<= 4 grey levels of change in all 5 frames for >= 95 % of it: rendered graphics are noise-free, a camera never is), (b) mostly spatially flat (>= 70 %), (c) the line is a hard straight colour step over >= 45 % of its length and a local peak. Limits: at most 40 % of a side, at least 40 % of the area kept, at least 4 % dropped, everything that moves outside the rectangle at most 5 % of the strip, a still clip (97 % static) is never touched. The rectangle is rounded one sampled pixel INSIDE the edge line. Stored as `sources[].content` (fractions) and, once the panel exists, `panels[src].box` = source pixels (x, y, w, h, even): the panel graph, the mask decode and the panel's aspect all use exactly that box. When nothing is found, or anything is unsure: nothing changes (the whole picture, as before).
- Never crop faces: nothing here finds, frames or follows a face or a head. Only static, noise-free, flat, hard-edged padding that no sampled frame ever moves in is dropped; every pixel that moves in the sampled frames is inside the kept rectangle (tested). On this clip the box is (64, 408, 950, 1188) inside the true picture (60-1020 x 405-1598). A camera clip with a static desk or wall has noise and texture and is never detected (tested with a desk edge at 70 % of the height).
- Result on the owner's clip (cut-out on, mean alpha of the lower part after the fix): band 0.0 at 5, 20 and 40 s (was 0.23, 0.77, 0.16); the panel is the picture only (aspect 0.80 instead of 0.5625, so the person is about 40 % larger in the same panel). Cut-out off: the plain panel shows the picture only, no header or band.
- Not fixed (limits): the speaker's own burned-in captions and name label stay (they are part of the picture; no cheap deterministic test tells burned-in text from the scene, so our caption under the panel is NOT suppressed or moved, and the person must turn captions off in the video if they do not want both); a textured blue LED wall behind the person inside the picture can still give a soft blue blob next to the shoulder (visible at 20 s); a card whose padding animates or carries moving stickers is not cropped (only the mask guard applies); a notch in the picture's corner stays in the panel.
- Cost: padding detection 5 small ffmpeg frame grabs (about 1.5 s per source on this Mac, once per timeline build) and the zone check about 4 ms per frame (every 10th frame). No model, no AWS, no price change. Deploy: the timeline Lambda (`timeline_handler`, `padding.py`, `recording_render.py`) and the render Lambdas that import `engine` (`matting.py`, `recording_split.py`); both live in the shared `engine` code.
- Tests: `tests/test_padding_r383.py` (10, synthetic card, desk, still, shading shirt, bad-model mask video, normal-video regression).

## 10. R491 (4 Dec 2026): matte v2 behind `cutout_v2_on`

- A better model (Google multiclass selfie segmentation, Apache-2.0), a region clean-up and an edge read from the picture; the mask of sections 1 to 9 is what runs when the knob is off. Everything is in docs/CUTOUT_QUALITY_R491.md (cause of the ragged cut and of the "black rectangle", before/after numbers and stills, licence audit, cost note).
