# R432: text over a picture is readable over ANY picture (the contrast guarantee)

Owner feedback, 3 Dec 2026, on the QA video "Apollo 11: launch, landing and return": a picture scene (a NASA public-domain Saturn V technical drawing: light blue-grey, black line art, small black labels) carried a huge white date "July 16, 1969" with a dark drop shadow, centred over it. The white text collided with the drawing's labels and had no contrast ("wrong contrast of the text, image looks ok").
Spend: USD 0 live (no model, speech, image or render-service call, no video made; local rendering of invented pictures only). No new AWS resources.

## 1. Where the bug came from

`engine/scenes/viz_scenes.py` `_draw_word` draws "one big word over a picture (a silent beat's punchline)" (the planner's `word` prop on `image`, `gallery` and `clip` scenes): white ink, 56 to 210 px, with ONE help: a black drop shadow at (4, 7) and alpha 140 (R408 fitted its size and lines, never its contrast). Nothing looked at the picture under it. Over a light, busy or white picture the shadow does not make a ground: the glyphs sit on the picture's own brightest pixels. The same file draws the credit line (`_credit_line`, 22 / 26 px white at 0.7 alpha, top right) the same way, and `engine/dynamic_render.py` draws the pop word, the credit and the pop captions with a heavy outline only.

Audit (measured on RENDERED pixels, `backend/scripts/text_contrast_audit_r432.py`, probe in `backend/tests/contrast_probe_r432.py`): WCAG contrast of the ink against the brightest 1 percent (p99) of the picture under the glyphs, 16:9 and 9:16, 720p renders of invented pictures. Target 4.5:1 (small text), 3:1 (large: 24 px, or 18.66 px bold, and up at 1080p scale). `*` = fails.

| Treatment (what draws it) | white | light drawing | snow | busy texture | mid-grey | dark | Verdict |
|---|---|---|---|---|---|---|---|
| Big word (`_draw_word`, shadow only) | 1.0 * | 1.0 * | 1.1 * | 1.2 * | 4.0 | 10.6 | THE BUG: unreadable over anything light or busy |
| Credit line (`_credit_line`, 0.7 alpha white) | 1.0 * | 1.0 * | 1.1 * | 1.1 * | 2.9 * (16:9), 3.0 | 7.4 to 8.3 | same bug, small text |
| Captions chip (`captions.py`, dark chip 0.80 to 0.88) | 12 to 16 | 12 to 16 | 13 to 16 | 13 to 17 | 17 to 18 | 19 to 20 | fine by construction |
| Kicker, lower third, chapter header (R426 dark glass 0.78) | 9.7 to 10 | 9.5 to 12 | 10.3 to 10.9 | 10.4 to 11 | 14.8 | 17 to 19 | fine by construction |
| Chapter card title over its hero photo (`K.backdrop`, darkened) | 8.2 | 9.7 | 8.7 to 9.0 | 13.8 | 14.6 | 18.5 | fine |
| Title over an R424 backdrop (`backdrop.CAP`) | 8.4 to 8.6 | 9.8 to 10.5 | 9.2 | 13.4 | 14.2 | 18.4 | fine |
| Clip card caption and credit (over the darkened glow of the clip) | 5.3 to 5.8 | 7.7 | 6.3 to 6.5 | 10.8 to 11.9 | 12.3 | 16.5 to 18.9 | fine, margin thin on white |
| Dynamic pop word, credit, pop captions (outline only) | no ground under the glyphs | | | | | | same bug, fixed the same way |
| Cover title, "scrim" layout (`cover.compose`: share image, frame 0, poster card; white title on a bottom gradient) | 1.1 to 1.7 * | 1.2 to 1.9 * | 1.4 to 2.2 * | 1.4 to 2.4 * | n/a | n/a | the gradient is still thin where the first line sits: fails on a light photograph (16:9, 9:16, 1:1) |

So there were two undefended places in the calm engine (the big word and the credit line, both direct draws over a picture), three in dynamic mode (pop word, credit, pop captions) and one outside the frames (the cover title). Every other text over a picture already sits on its own dark glass or on a darkened backdrop. The R426 glass and the caption chip are now proven by measurement too (the matrix below), not only by construction.

## 2. The treatment ladder (`engine/text_contrast.py`)

Brand ink stays WHITE. At draw time the picture under the text is measured and the text gets what it needs, in this order, only as much as needed:

1. **Measure.** The glyph rectangles come from the text `engine/text_fit.py` already laid out (`fit_block` for the word, `fit_line` for the credit): nothing new is drawn or fitted here. The picture under them is reduced 4 design units per pixel (`Image.reduce`, a box average); from that small image: the brightest colour (mean of the top 2 percent), the relative luminance at the 99th percentile, and the edge density (share of pixels with a visible step to a neighbour). Target: 4.5:1, or 3:1 for large text (`target_for(size, bold)`); the plan aims 10 percent above it because the analysis is a reduced image and the check is on full-resolution pixels.
2. **(a) Soft local scrim.** A feathered rounded darkening (cool near-black `(8, 10, 20)`) under the glyphs only: the glyph rectangles grown by 0.32 type sizes and blurred with sigma 0.15 type sizes (98 percent under the edge of a glyph, then a long soft fall-off): never a hard box, never the whole picture. Alpha is the smallest that takes the brightest colour to the target (bisection, capped at 0.74; pure white needs 0.55 for 4.5:1 and 0.46 for 3:1, so the cap always reaches the target).
3. **(b) Local frosted blur**, only where the picture under the text is busy (edge density above 0.10: line art, labels, foliage, crowds). The least blur of 0.35, 0.6, 0.85, 1.0 that calms it (radius 9 design units, the cheap reduce-blur-enlarge of `overlays.glass`), then the scrim is planned on the BLURRED pixels, so over busy pictures it stays softer than the raw picture would need. Line art and labels no longer fight the glyphs.
4. **(c) Calmest place for the big word** (stills only: `image` scenes, never a clip or a gallery, where the picture moves). Candidates: the rule's centre, the lower third and (never for a person's own media) the upper third, each a rectangle the size of the fitted word that stays inside the safe box (`frame.box`, above the caption band) and clear of every pinned rectangle (watermark rectangle, credit line, kicker, lower third, chapter header; a candidate only just in the way slides clear of it). The word moves only when the centre is busy or bright and a candidate costs at most 70 percent of it (cost = edge density + 0.35 x brightness). It is decided on the picture at the middle of its camera move (a small image cached on the source picture, a pure function of it), so the word stays where it is the whole scene and never jumps. No face detection: a person's own media (`photo`, `user`, `user_clip`) only ever uses the rule's centre or lower third; nothing is ever cropped.

The cover title (`cover.compose`, layout "scrim") takes the same step after its own gradient: `compose(..., contrast=True)` measures what the gradient left under the title and adds only what is missing (`cover.build`, `cover.in_frame`, `poster_frame.build`, `cover_hash` carry the flag only for a timeline made with the knob on; the VideoMK mark is not touched). Measured over light pictures: 1.1 to 2.4 before, 3.3 to 4.7 after.

Animation: the scrim and the blur fade in and out with the text (their strength is the text's own alpha, so a word that comes in at 0.4 s darkens its ground as it arrives and releases it as it leaves; no frame differs from the next by a hard step); they sit at rest position, the small rise of the entrance does not move them. Calm and dynamic: the same module serves both (`dynamic_render.py`: pop word, credit, pop captions; the scrim grows in with the spring).

Cost model: the plan is a pure function of the reduced pixels and is cached per picture region (key: the region's own reduced bytes, size, target, ink alpha), so a still picture is analysed once however many frames show it. The scrim shape is cached too (`_feather`, an LRU emptied by `renderer.release_caches`). Measured numbers are in section 5.

## 3. The knob

`text_contrast_on` (`common/plans.py`, `common/ai_knobs.py`): `None` = the stage default `PLANS_TEXT_CONTRAST_DEFAULT` set in `plans_feature.py`: **ON on QA, OFF on prod** (same pattern as R424, R425, R426; `scripts/plans_admin.py` sets the same default in `config` and `report` so `config show` says what the functions do). Runtime, no deploy: `plans_admin.py config set text_contrast_on true --stage prod`. The plan's `ai` carries it to the timeline step, which writes `text_contrast: true` into the timeline ONLY when on; the renderer reads it into `SceneCtx.text_contrast`; the chunk hash carries `tc: 1` only for such timelines. Knob off: no key anywhere, no import of `engine/text_contrast.py`, every frame and every chunk hash is what it was (proved by the calm pins below).

## 4. Tests (all deterministic, USD 0)

`backend/tests/test_text_contrast_r432.py` (see the count in the ledger): the numbers (WCAG targets at 1080p scale, the scrim alpha needed over pure white), the plan (pure, cached per region, scrim alone on a calm picture, blur only on a busy one), the knob and its stage default, the timeline flag and chunk hash, and, MEASURED ON RENDERED PIXELS:
- big word: 6 pictures (white, light technical drawing, snow, busy texture, mid-grey, dark) x 4 aspects x 3 texts (date, a long Spanish sentence, CJK): ink against the p99 of what is under the glyphs at least the target (3:1; the single brightest pixel at least 2.6:1);
- the bug itself without the knob (white word on the light drawing: under 1.5:1);
- credit line: 6 pictures x 4 aspects at 4.5:1 (3:1 in 9:16, 1:1 and 4:5, where it is 26 px), and on a gallery and a clip;
- R426 kicker, lower third, chapter header and the caption chip, 6 x 4: at least the target (all at 9:1 and more); clip card caption, chapter card hero, title over an R424 backdrop;
- the word stays in the safe box and clear of every pinned rectangle (watermark, credit, kicker, lower third, chapter), 4 aspects x 4 pictures x 4 texts including a one-word 34-letter string, Spanish and CJK;
- the calmest third: it leaves a busy middle for a calm third and stays there the whole scene, stays put on a calm picture, never uses the upper third of a person's own media, never lands on a pinned rectangle, still moves with a credit line in the corner;
- the treatment fades in and out with the word (no step between two frames larger than 14 grey levels); before the word arrives the frame equals the knob-off frame;
- a render only ADDS under the text (pixel diff on and off: the watermark rectangle, the caption band and the bottom of the frame are untouched, the change is local); the caption chip and the watermark corner are pixel identical;
- dynamic mode: pop word, credit and pop captions over 6 pictures x 2 aspects at 3:1 (credit 4.5:1 in 16:9);
- the cover title over 4 light pictures x 3 aspects (under 2.6:1 without the knob, at least 3:1 with it; the default cover is byte for byte today's), the OG card, the poster card and the cover hash.
`backend/tests/test_calm_golden_text_over_picture_r432.py` (new calm pin, recorded BEFORE the engine change in commit `df785373`): 19 cases and 39 frames of picture scenes with text (image + word in 3 aspects and 3 scripts, own photo, gallery, clips, framed card clip, overlay kicker / lower third / chapter, chapter card over its hero, captions over a picture, dynamic image, clip and gallery) byte-identical with the knob off. The older pins `test_calm_golden_r341.py`, `test_calm_golden_text_scenes_r424.py`, `test_maps_calm_golden_r425.py` and `test_watermark_r408.py` stay green, each run in its own pytest process.

## 5. After (knob on) and cost

Same probe, knob on (16:9 | 9:16 | 1:1 | 4:5; targets 3:1 for the big word, 4.5:1 for the credit at 22 px in 16:9 and 3:1 at 26 px in the other shapes; the plan aims 10 percent above the target):

| Treatment | white | light drawing | snow | busy texture | mid-grey | dark |
|---|---|---|---|---|---|---|
| Big word | 3.2 to 3.3 | 3.4 to 3.7 | 3.3 | 3.3 to 3.4 | 4.0 (untouched) | 10.6 (untouched) |
| Credit line | 5.0 (16:9), 3.5 | 4.8 (16:9), 3.3 to 3.4 | 5.0 (16:9), 3.5 | 5.0 (16:9), 3.5 to 3.7 | 5.1 (16:9), 3.6 | 7.4 to 8.3 (untouched) |

Cost, measured by `scripts/text_contrast_stills_r432.py` and a fresh-process run per mode (CPU time, because the machine was shared and heavily loaded; 1080p, 16:9, a scene with the word and the credit; `cost.txt` and `memory.txt` in the review folder):
- a frame that shows the word or the credit: +3.6 ms CPU on a still, calm picture (plan cache hit: 45 to 49 ms), +21 to 33 ms where the camera move changes the picture under the text every frame (the analysis runs again: 45 to 64..77 ms); a frame without text: +0;
- peak memory: +8 to +14 MB (white picture), +25 to +30 MB (busy or drawn picture, where the frosted blur is made) at 1080p; the scrim is painted straight on the picture through a cached feather mask and no whole-region copy is kept (4K canvases are 4x that, transient);
- nothing changes for a video made with the knob off (no import, no key, no hash).

## 6. Review stills (invented pictures; a synthetic stand-in for the drawing, never the owner's screenshot)

`python backend/scripts/text_contrast_stills_r432.py --out <dir>`; scratchpad copy: `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/contrast_r432/`: `contact_16x9_calm.png`, `contact_9x16_calm.png`, `contact_16x9_dynamic.png` (rows: light drawing, white, snow, busy, grey, dark; BEFORE | AFTER), `full_16x9_drawing_before.png` / `_after.png` and the 9:16 pair, `moved_before.png` / `moved_after.png` (the word leaves a busy middle band), `overlays_and_captions.png`. The stand-ins prove the mechanism and the numbers, not how a real photograph looks: judge on 1 to 2 real QA videos before the prod flip.

## 7. Not done, next

- The word does not move over a clip or a gallery (the picture changes under it; the scrim and blur follow the live pixels instead). A per-shot decision would need the clip's first frames.
- The dynamic pop texts are treated at their settled size; during the spring pop the scrim is the settled size and fades in with the pop.
- Prod: `plans_admin.py config set text_contrast_on true --stage prod` by the lead after 1 to 2 QA videos (the Apollo 11 prompt is the natural check).
- Recording-led edits (`recording_finish.py` lower thirds and callouts, burned subtitles) draw their own chips and were not touched.
