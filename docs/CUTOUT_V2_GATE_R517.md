# R517: person cut-out v2 against the gate "no worse than v1 on every clip"

Date 4 Dec 2026. Follow-up to R515 (`docs/CUTOUT_REGRESSION_R515.md`). USD 0: no LLM, render, speech or image-model call, no new video, no deploy, no mobile build. Knob `cutout_v2_on` untouched
(QA stored false, prod off). v1, the production cut-out, is unchanged byte for byte: every change sits inside the v2 path (`alpha_video(..., v2=True)`), which only runs with the knob on.

## 1. What R515 left failing, and why

* **Chair clip, head notch.** In about 40 % of the frames of the 25 s span, v2 cut a piece out of the back of the head (dark hair against a white wall). Per stage (scratchpad stills): the multiclass
  model itself calls that hair background (p_background 0.8 to 0.9); the clean-up and the guided edge only keep its answer. It is **not** a resolution problem: on two square tiles (twice the detail) the
  model still drops the same hair (measured: notch 0.0028 of the frame, 54 % of frames, same as R515). Tiles did cut the chair clip's pops and flicker below v1's.
* **Video-call clip, straight outline.** The clip is a phone recording of a TV. The person in the TV picture is cut off by the picture's own bottom edge (and the screen's border). v2's crisp guided edge
  follows that edge exactly, v1's soft edge blurs it. The stills `docs/cutout_v2_gate_r517/call_straight_edges_v1_v2new.png` (masks only, bottom third of the frame; yellow = the mask's straight runs,
  blue = the frame's own long straight edges) show every yellow run lying on a blue line. Measured: of v2's straight outline (0.192 of the outline), 0.002 lies away from the frame's own straight
  edges (v1: 0.159 and 0.007). So this is the metric, not v2. **Gate change, with this justification:** the straight-outline metric now counts only straight runs more than 3 px away from the frame's own
  long straight luma edges (steps of 24 grey levels along 24 px or more). This hides nothing on the other clips: the verdict is the same under both forms (new_rot, chair, drawn: v2 at or below v1 in both; Davos: v1 keeps
  the burned-in caption box, 0.406 / 0.123 against v2's 0.119 / 0.068).
* **New finding: the Davos clip as the panel really sees it.** R515 measured Davos on the whole frame. In production the R383 padding detection crops a clip with flat padding to its content rectangle
  (`padding.content_rect` of this clip: x 0.059, y 0.213, w 0.881, h 0.619), and the mask is made on that crop. Measured on the crop (`davosc` below), R515's v2 is clearly WORSE than v1: flicker 0.735
  against 0.195, pops 6.5 against 1.8, and it drops the dark jacket below the burned-in captions (the white caption lines cut the body in two for the model). Neither tiles nor the notch fill change that
  (the model does not see the jacket). The safety net now catches it (section 3).

## 2. The fix (all inside v2)

1. **Tiles + a whole-frame pass** (`TiledSegmenter`, `V2_TILES = "portrait"`, `TILE_MERGE = "avg_full"`). An upright frame (taller than 1.2 x its width) is scaled so its short side is the model's 256 px;
   the long side is covered by square 256 x 256 tiles overlapping by at least 20 % (two tiles for 9:16), blended linearly across the overlap (no seam), and the result is averaged with one padded pass of
   the whole frame. The whole pass gives the context a tile without the head lacks: tiles alone opened holes in the dark jacket of the Davos clip (hole 0.0019 against v1's 0.0001); max-merges of the
   tiles and the whole pass kept part of that (0.0011). Landscape and nearly square frames keep one pass (the call clip is unchanged). Three model runs per upright frame.
2. **Notch fill** (`fill_notches`, `NOTCH_FILL = True`). Where v1 (the small model, already run beside v2) is sure (>= 0.8) and v2 is not (< 0.5), in a region that touches v2's person, inside the upper
   45 % of the person's rows, the R377 colour test decides: the local colour of what v2 is sure is person (F) and of what both models call background (B) is measured (radius 4.7 % of the map's long
   side); a pixel's place t on the line B -> F caps what it gets back: min(v1, t). Hair the colour of the hair beside it comes back; a wall, a window, a chair or a door v1 kept and v2 rightly dropped has
   the background's colour and stays out; where F and B have nearly the same colour (contrast under 40) nothing comes back. Limits: a bite deeper than the colour radius from the wall is not judged; lower
   on the body (a desk, a chair) nothing is given back. Nothing finds a face or a head: two masks and the frame's colours.
3. **The safety net's two new checks** (section 3).

v1 untouched: the R344/R377/R383/R491/R515 suites pass, and the v1 rows of the table are the same masks as R515's (same numbers).

## 3. The safety net (per chunk, falls back to v1's mask for the whole chunk, existing trace fields)

R515's checks stay (extra region, pale block, area jump). R517 adds, per frame and judged per chunk with the same rule (>= 8 % of the frames and at least 3, the whole chunk, never single frames):

* **`core_loss`: v2 drops part of the person v1 kept.** At a quarter of the size: v1's sure core (its mask > 200, eroded one cell), only its upper 45 % of rows (`SAFE_CORE_BAND`, head, hair, shoulders:
  a chair, desk or caption box lower down is not checked). A lost cell (v2 < 64) does not count when its colour is clearly the local background's (t < 0.5 on the line from what both masks call
  background to what both call person; the frame's own colours stand in where none are near): those are the R491 wins (wall, window, door). Where colours cannot tell, the loss counts (v1 is the safe
  side). A frame is suspect when the largest lost region is more than 3 % of the band's core (`SAFE_CORE = 0.97`) AND at least 0.3 % of the frame. Why the band: on the whole height the check fires on
  the call clip's toy and white door (v2 right, 24 % of frames) and the Davos wall; in the band it fires only on R515's chair notch.
* **`flicker`: v2 shimmers far more than v1.** With a small state carried from frame to frame, the mean change of each mask on the pixels where the picture holds still (luma change under 3 grey levels at
  quarter size). A chunk falls back when v2's is more than 1.75 x v1's + 0.1. Measured in the pipeline: the cropped Davos clip 2.5 to 3.5 x (falls back), every other chunk at most 1.0 x except R515's chair at 45 s
  (0.178 against 0.09, under the bar).

Trace as R515: stats `matte = "v1_safety"`, `safety {why: "core_loss" | "flicker" | ..., flicker: [v2, v1], core_loss_max}`, log `CUTOUT_SAFETY`, chunk `cutout_matte`/`cutout_safety`, video row
`cutout_safety_chunks`. Cost: about 2 ms a frame (numpy at quarter size).

Behaviour on the set (18 chunks): v2 kept on 14; v1 on `call` 2 s (`extra_region`, the two real hands at the frame edge, as in R515) and on all three chunks of the cropped Davos clip (`flicker`). On
R515's v2 the core check falls back on the chair's 25 s chunk (39 % of frames suspect) and is quiet everywhere else.

## 4. The regression set, v1 / v2 R515 / v2 new

Same clips, spans (3 x 3 s per clip, 270 frames) and metrics as R515, through the real `alpha_video`; v2 R515 and v2 new include their safety nets (R515's net: `call` 2 s on v1). New columns:
`straight_away` (the gate's straight metric, section 1), `core` (mean largest lost region of v1's upper core, share of the band core), `core_fr` (share of frames the net would call suspect),
`corefull_fr` (the same over the whole height: information only, see section 3). `davosc` = the Davos clip cropped to its content rectangle as production does. Gate tolerance as R515 plus core +0.003,
core_fr +0.02, straight_away +0.02.

| clip | variant | area | island | hole | rough | bright | straight | straight_away | border | flicker | pops | core | core_fr | corefull_fr | worse than v1 (R517 gate) | (R515 gate) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| new_rot | v1 (prod) | 0.634 | 0.0000 | 0.0000 | 1.038 | 0.0000 | 0.019 | 0.018 | 0.175 | 0.175 | 1.101 | 0.0000 | 0.000 | 0.000 | - | - |
| new_rot | v2 R515 | 0.632 | 0.0000 | 0.0000 | 1.068 | 0.0000 | 0.007 | 0.005 | 0.166 | 0.175 | 0.994 | 0.0001 | 0.000 | 0.000 | none | none |
| new_rot | v2 new | 0.632 | 0.0000 | 0.0000 | 1.064 | 0.0000 | 0.007 | 0.005 | 0.173 | 0.156 | 0.817 | 0.0000 | 0.000 | 0.000 | none | none |
| call | v1 (prod) | 0.287 | 0.0007 | 0.0001 | 1.117 | 0.0051 | 0.159 | 0.007 | 0.000 | 1.036 | 11.611 | 0.0000 | 0.000 | 0.000 | - | - |
| call | v2 R515 | 0.272 | 0.0006 | 0.0001 | 1.101 | 0.0043 | 0.192 | 0.002 | 0.000 | 0.613 | 5.934 | 0.0000 | 0.000 | 0.244 | none | straight |
| call | v2 new | 0.272 | 0.0006 | 0.0001 | 1.102 | 0.0043 | 0.195 | 0.003 | 0.000 | 0.613 | 5.935 | 0.0000 | 0.000 | 0.244 | none | straight |
| chair | v1 (prod) | 0.521 | 0.0000 | 0.0000 | 1.063 | 0.0418 | 0.016 | 0.005 | 0.243 | 0.204 | 1.738 | 0.0000 | 0.000 | 0.000 | - | - |
| chair | v2 R515 | 0.516 | 0.0000 | 0.0000 | 1.091 | 0.0417 | 0.006 | 0.002 | 0.193 | 0.277 | 2.655 | 0.0066 | 0.130 | 0.000 | pops, core, core_fr | pops |
| chair | v2 new | 0.522 | 0.0000 | 0.0001 | 1.089 | 0.0419 | 0.006 | 0.001 | 0.235 | 0.160 | 1.256 | 0.0000 | 0.000 | 0.000 | none | none |
| davos | v1 (prod) | 0.361 | 0.0000 | 0.0001 | 1.057 | 0.0000 | 0.406 | 0.123 | 0.000 | 0.396 | 4.430 | 0.0000 | 0.000 | 0.000 | - | - |
| davos | v2 R515 | 0.284 | 0.0002 | 0.0004 | 1.069 | 0.0000 | 0.083 | 0.043 | 0.000 | 0.450 | 3.668 | 0.0015 | 0.000 | 1.000 | none | none |
| davos | v2 new | 0.298 | 0.0002 | 0.0003 | 1.075 | 0.0000 | 0.119 | 0.068 | 0.000 | 0.327 | 2.179 | 0.0015 | 0.000 | 0.989 | none | none |
| davosc | v1 (prod) | 0.636 | 0.0000 | 0.0000 | 1.067 | 0.0000 | 0.033 | 0.015 | 0.255 | 0.195 | 1.785 | 0.0000 | 0.000 | 0.000 | - | - |
| davosc | v2 R515 | 0.519 | 0.0008 | 0.0004 | 1.085 | 0.0000 | 0.031 | 0.009 | 0.044 | 0.735 | 6.519 | 0.0000 | 0.000 | 0.993 | flicker, pops | pops, flicker |
| davosc | v2 new | 0.636 | 0.0000 | 0.0000 | 1.067 | 0.0000 | 0.033 | 0.015 | 0.255 | 0.195 | 1.785 | 0.0000 | 0.000 | 0.000 | none (all chunks v1 by the net) | none |
| drawn | v1 (prod) | 0.580 | 0.0009 | 0.0002 | 1.053 | 0.0159 | 0.228 | 0.069 | 0.054 | 0.415 | 4.183 | 0.0000 | 0.000 | 0.000 | - | - |
| drawn | v2 R515 | 0.581 | 0.0000 | 0.0001 | 1.047 | 0.0160 | 0.231 | 0.068 | 0.061 | 0.303 | 2.189 | 0.0001 | 0.000 | 0.000 | none | none |
| drawn | v2 new | 0.581 | 0.0000 | 0.0001 | 1.047 | 0.0160 | 0.231 | 0.068 | 0.061 | 0.303 | 2.120 | 0.0001 | 0.000 | 0.000 | none | none |

Chair notch stills (masks only, head region, frame 49 of the 25 s span; red = v1's sure core that v2 drops): `docs/cutout_v2_gate_r517/chair_notch_v1_r515_new.png` (v1 | v2 R515 | v2 new).

**Verdict per clip (R517 gate).** `new_rot`, `chair`, `drawn`: v2 new no worse than v1 on any metric and better on flicker and pops (chair: pops 1.26 against 1.74, the notch gone in every frame).
`call`: no worse (the straight outline is the TV's edge, section 1); much calmer (flicker 0.61 against 1.04); the 2 s chunk is v1 by the net (hands at the frame edge). `davos` (whole frame): no worse,
calmer. `davosc` (as production crops it): v2 itself is worse there; the net gives every chunk v1, so the delivered mask equals v1. **So v2 new passes the gate on every clip of the set**, with the
caveat that on the cropped Davos clip it passes because the net hands the clip back to v1, not because v2 is good there.

Not in the gate, said plainly: on the Davos clip v2 (R515 and new) drops part of the dark jacket below the burned-in captions in nearly every frame (`corefull_fr` 0.99); in production (cropped) the net
catches it through the flicker check, on the whole frame it is not caught. A full-height core check is not the answer (it fires on the call clip's toy and door, where v2 is right).

## 5. Time and the render function

Mask time per frame on this Mac (busy: another session was building and deploying; one outlier chunk at 946 ms is contention): v1 17 to 25 ms; v2 R515 90 to 120 ms; v2 new upright 162 to 207 ms
(model 100 to 120 ms: three runs), landscape 92 to 98 ms (unchanged). That is about 1.75 to 1.85 x R515's v2 on upright clips (cap 2.5 x), 1.0 x on landscape ones. Render function (R510, 10,240 MB
arm64, limit 600 s): the slowest v2 chunk measured was 133 s (landscape, untouched). An upright 60 fps chunk of 8.3 s has about 500 frames; at +75 ms a frame (Mac) to +150 ms (if Lambda is half as
fast) it adds 40 to 75 s: about 210 s at worst, well under 600 s. Memory: three 256 x 454 float maps a frame, negligible. Not run on Lambda (no deploy).

## 6. Tests

`backend/tests/test_cutout_v2_gate_r517.py` (13): the real chair fixture (`fixtures/cutout_v2_gate_r517.npz`, 61 KB: quarter-size masks at four levels and a colour-position map, no picture) - R515's
v2 is flagged by the core check on >= 8 % of frames (fails on R515, which has no such check) and v2 new keeps >= 97 % of v1's upper core on every frame (R515's masks do not); the check is quiet on
the Davos wall and the call clip's door and toy; invented frames (dark bite counts, pale wall and low desk do not; whole chunk falls back); flicker (verdict and still-pixel measure); tiles (two square
256 px tiles with >= 20 % overlap, no padding, no seam, a whole pass, landscape and square untouched, defaults read at call time); the notch fill (hair back, wall, low bite and flat colour not);
defaults in place. `test_cutout_regression_r515.py`: one test narrowed (its fixture has no colour, so the colour-reading core check is tested on the R517 fixture; R515's checks stay quiet everywhere).

## 7. What a live check would need

When live spend is allowed again: one QA cut-out video of the owner's rotated clip with `cutout_v2_on` for that request only, about 20 s at 1080p (about USD 0.05), looking at the back of the head,
the shoulders and the video row's `cutout_safety_chunks`; and the Davos clip (branded, cropped) to see every chunk fall back to v1 (`cutout_safety: flicker`), another USD 0.05. Total about USD 0.10.
Scratchpad (faces, not in the repo): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/cutreg2/`.
