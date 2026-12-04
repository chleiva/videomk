# R491: a clearly better cut-out of the person (`cutout=person`)

Status (4 Dec 2026): built and tested locally, NOT deployed. Behind the knob `cutout_v2_on` (ON on QA, OFF in production). Spend: USD 0 (no model API, no render, no new video; read-only look at the QA
table and bucket). Builds on docs/VIDEO_MATTING_R344.md (R344 the build, R377 the pale fringe, R383 branded clips), which stay as they are when the knob is off.

## 1. What the owner saw, and why

QA video `14d44198` (4 Dec, 16:9, split left, neon, cut-out person; the source is a phone recording of a TV that shows a video call, 3840 x 2160, 20 s). Reproduced offline from a 720p proxy of the source with
the render's own mask code:

| What it looked like | Cause |
|---|---|
| Ragged, stepped outline | The mask comes from a 250 KB model that sees the frame at 256 x 144. Its answer is upscaled 5 times; the edge is a staircase a few pixels off the real outline. |
| Wall kept between the raised arms and the head, a toy with a giraffe pattern left of the shoulder | The small model fills the space between an arm and the body and keeps objects that touch the person. It is sure about it (confidence near 1), so no clean-up of the mask alone can remove it. |
| The hard-edged black rectangle at the shoulder | NOT a mask hole, letterbox, crop box or blocked region. It is a real thing in the room: the dark glass pane of a cabinet door behind the arm, inside the patch of wall the model kept. On black, a dark object with straight edges inside a pale patch reads as a rectangle bitten out of the picture. Once the wall patch is gone the rectangle is gone. |
| Hands and shoulders chopped, flicker | The small model changes its mind from frame to frame on fast hands; the outline jumps. |
| Chair parts beside the neck (the owner's own recording, 3 Dec, the R439 experiment) | Same cause. That experiment (a second look by the same model, DeepLab, a static plate, a width rule; knob `cutout_clean_on`, never merged) could not remove it: its own numbers show 0 % of the chair removed on the owner's still. |

So the base model is the limit, and the fix is a better model plus a deterministic finish.

## 2. What changed (knob on)

1. **Model**: Google's MediaPipe *multiclass selfie segmentation* (`selfie_multiclass_256x256.tflite`, a small vision transformer, 16.4 MB, six classes per pixel: background, hair, body skin, face skin,
   clothes, accessories). The person is everything that is not background. Same runtime as before (LiteRT, builtin operators only: it loads with the plain resolver, the R374 lesson is tested).
2. **Rescue**: the small model still runs beside it (1 to 2 ms). Where the big model finds almost no person and the small one does (measured: the big model finds nothing at all on a DRAWN figure), the small
   model's answer is used, blended over about 10 frames so the mask never jumps. On real people the rescue stays at 0.
3. **Region clean-up** (`matting.clean_regions`, at the model's size, numpy only): small separate blobs are dropped (smaller than 2 % of the largest region, or up to 8 % when the model is unsure about them); a
   second big region stays (a hand that enters the frame alone, a second person); pin holes inside the person are filled (smaller than 0.4 % of the person); the gap between an arm and the body stays open.
   It never grows the person outward.
4. **Edge from the picture** (`matting.guided_alpha`, a colour guided filter in its fast form, box filters only): the outline is read from the frame at 480 px instead of from the 256 px mask, so it sits on
   the real edge of a sleeve or a finger. It may move the edge; it may not open the inside of the person or bring back far background. Where person and wall have the same colour the model's outline stays.
5. Unchanged after that: the R383 flat-padding guard, the R377 choke and colour decontamination, the motion-adaptive smoothing over time, the warm-up frames at a chunk's start, the fail-soft road
   (`CUTOUT_UNAVAILABLE`, plain panel, refund). If the big model file is missing or does not load, steps 3 and 4 run on the small model's answer.

Never-crop rule kept: nothing here finds a face or a head, nothing is cropped; the mask has the picture's own shape and the video plays whole.

Not a mask change, and not needed: the "hard rectangle" needed no fix of its own (section 1).

## 3. Knob

`cutout_v2_on` (bool). Stage default from `PLANS_CUTOUT_V2_DEFAULT` (`backend/plans_feature.py`): "1" on QA, "0" in production; a stored value wins (`plans_admin.py config set cutout_v2_on true`). It travels
with the `ai_*` knobs into the request; the PLAN step writes the decision once into the split layer (`layers.split.matte = "v2"`, only for `cutout=person`), the timeline and every render chunk carry it, so all
chunks of a video decide the same way and the chunk's hash changes only when it is on. The render chunk does not need the knob itself. Env `CUTOUT_V2=1` on the render function also turns it on (for a test).
Off: the mask is the one of before, byte for byte (tested).

## 4. Before and after

Real recording (the owner's QA video above, all 608 frames, the real entry point `matting.alpha_video`, mask at 720 x 404):

| Measure (no truth needed) | before | after |
|---|---|---|
| Share of the frame kept as person | 28.2 % | 27.0 % (the difference is wall, toy and cabinet that are gone) |
| Flicker where the picture is still (mean alpha change between frames, grey levels) | 1.22 | 0.65 |
| Edge sits on a picture edge (mean picture gradient on the outline; higher is better) | 31.7 | 40.4 |
| Outline roughness (outline length over its smoothed self; 1 = smooth) | 1.113 | 1.082 |

Second real check, 8 s of the owner's own recording with the office chair (3 Dec): the chair parts beside the neck and the object at the right elbow are gone; flicker equal (0.23); person share 44.4 % to 43.7 %.

Invented scene with the exact silhouette as truth (the test `backend/tests/test_cutout_quality_r491.py`; a drawn figure, a sloppy low-resolution model answer made from the truth; the test FAILS on the old
mask code on every line):

| Measure | before | after | limit in the test |
|---|---|---|---|
| Edge error (mean alpha error within 8 px of the true outline, 0 to 1) | 0.125 | 0.075 | 0.085 |
| Island area (mask far from the person, px) | 352 | 0 | 0 |
| Hole area (no mask deep inside the person, px) | 130 | 0 | 0 |
| Roughness (outline length over the true outline's) | 1.19 | 1.02 | 1.12 |
| Flicker on a still picture (grey levels) | 1.48 | 0.56 | 0.75 |
| IoU with the truth | 0.950 | 0.977 | better than before |

Stills (small JPEGs, no face in any of them; the full-frame sheets show a real person's face and stay out of the repo, as for R377 and R383):

* `docs/cutout_quality_r491/real_hand_source_before_after.jpg`: source, before, after. The wall between the fingers is gone.
* `docs/cutout_quality_r491/real_arm_cabinet_source_before_after.jpg`: the wall patch with the dark cabinet pane (the "black rectangle") is gone.
* `docs/cutout_quality_r491/real_hand_left_source_before_after.jpg`: the plant and wall beside the wrist are gone.
* `docs/cutout_quality_r491/invented_frame_model_before_after.jpg`: frame, model answer, before, after (island and pin hole gone, edge on the outline).

## 5. Licence audit of the new model (royalty-free for commercial use)

| Item | Finding | Evidence |
|---|---|---|
| Weights | Apache License, Version 2.0 | Google's model card "Model Card Multiclass Segmentation" (PDF at `storage.googleapis.com/mediapipe-assets/`, sha256 `59372fce...`), read in full on 4 Dec 2026: "LICENSED UNDER Apache License, Version 2.0", author Adel Ahmadyan, Google, model date May 10, 2023. The Hugging Face mirror `litert-community/MediaPipe-ImageSegmenter-Selfie-Multiclass` states `license: apache-2.0` and the same card. |
| The file | Unmodified, byte for byte Google's | Downloaded from `storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/`; 16,371,837 bytes, sha256 `c6748b12...` (pinned in the test); declared in `engine/assets/selfie/NOTICE.txt`. |
| Code | Apache-2.0 | MediaPipe repository LICENSE; runtime `ai-edge-litert` 2.4.1 (already in the layer, unchanged). Our own code around it is numpy and Pillow. |
| Training data | Google's own; no third-party dataset is named and no restriction on use is stated | The card says only: "Model is trained on thousands of samples with diverse identities". It does NOT name the data's owner or the consent terms. This is the same standing as the selfie model we already ship (R344). Honest limit: not a legal opinion; if a lawyer wants a named data source, Google does not publish one. |
| Intended use | Video conferencing, entertainment, augmented reality | Model card. Out of scope per the card: life-critical decisions, pixel-perfect masks, surveillance or identity recognition. A cut-out for a video is inside the intended use. |
| Rejected again | RVM (GPL-3.0), MatAnyone (non-commercial), RMBG-2.0 and BiRefNet-portrait class (non-commercial weights or research-only training sets), DeepLab v3 (tried in R439: weak on furniture and people) | docs/VIDEO_MATTING_R344.md section 3 and the R439 scratch results. |

Attribution: the Apache NOTICE for MediaPipe on the credits page already covers it; nothing is shown in the video.

## 6. Cost note (no price change made; the lead decides)

No paid call. The cost is Lambda time inside the render chunk.

| | before | after |
|---|---|---|
| This Mac (busy, 8 cores), mask at 720 x 404, per frame | 28 ms (model 2 ms) | 121 ms (model 61 ms on 4 threads, guided edge and clean-up about 30 ms) |
| Per video minute here (1,800 frames) | 51 s | 218 s |
| Render chunk (10,240 MB arm64), ASSUMING 3 times slower than this Mac, per video minute | about 153 s = USD 0.021 | about 654 s = USD 0.089 |
| A 6 s chunk gets longer by | about 16 s | about 68 s (limit 600 s) |

The cut-out's own credit line is 10 ledger credits per started minute at the x10 scale (1 credit; `cutout_credits_per_minute`). By the R358 rule one credit covers about USD 0.15 of real cost at the typical
margin, so USD 0.089 is covered and no credit price changes with this work. It does use about 60 % of that line's room instead of 14 %, and the Lambda figure is an assumption, not a measurement: one QA render
would measure it (see section 8). Cheaper options if the lead wants them: run the big model on every second frame and let the small model carry the frames between (about half the cost; needs its own test on
fast hands), or 2 threads less on a smaller function.

Size: the model adds 16.4 MB to the function code (`backend/lambdas`, now about 62 MB). Render functions on arm64 (QA and production): about 188 MB of 250 with the layer. The x86 fallback
(`renderArch=x86_64`) would be at about 232 MB: under the limit, but inside the 20 MB safety margin of `test_lightboard_cdk_r360` (that test skips where the layers are not built).

## 7. Tests

`backend/tests/test_cutout_quality_r491.py` (14 tests): the before/after metric that fails on the old code, region labelling, the clean-up rules, the guided edge, same-colour safety, the knob in its four files,
off by default, the plan-to-chunk road and hash, the model file's hash and notice; with the runtime installed: the model loads with builtin operators only, a v2 mask video on the invented clip (rescue,
chunk join, off = old mask byte for byte), the fallback when the big model cannot load. `test_matting_r344.py` lists the new asset. Calm pins unchanged.

## 8. What still looks bad, and what is not proven

* A hand that leaves the frame fast and blurred is still lost for a few frames (both models).
* A thin pale rim can remain on hair against a bright wall, and small light specks at a wrist (1 to 3 px).
* The model still sees 256 px: a finger-thin gap can close, glasses frames and thin straps are the model's call.
* The big model does not know drawn or cartoon people at all; the rescue hands those to the small model, so they look as before.
* Two tiles per frame (twice the model's resolution) were not tried: double the cost.
* Not run on a Lambda: speed there, the cold start with a 16 MB larger bundle, and the look in a real 4K render. One QA cut-out video after a deploy would settle all three (a few cents; needs the lead's yes).
