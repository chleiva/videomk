# R515: the owner's bad cut-out (QA video 8e341125), the root cause, and a cut-out regression set

Date 4 Dec 2026. Read-only on AWS, USD 0 (no model API, no render, no new video, no deploy). Knob `cutout_v2_on` stays as the lead left it (QA stored false, prod off); nothing was switched on.

## 1. Which video, which stage, which matte

| Video | Stage | Made | Source clip | Layout | Matte | Result |
|---|---|---|---|---|---|---|
| `8e341125-828b-52ee-9ff6-561847e642cb` | QA | 4 Dec 09:57 UTC, 2160p, 95 s, split_left, panel 608 x 1080 at x 0, director on (cold open = "your best moment first") | library `69cb6b49f5b24bc3` | split_left | **`layers.split.matte = "v2"`** (plan and timeline) | the bad one: white block above the head, plant and room bits at the left, cut hair edge |
| `5c019a97-922c-5442-9e22-278f2993d968` | QA | 2 Dec 22:43 UTC, 1080p, split_right, panel 480 x 852 | the same clip `69cb6b49f5b24bc3` | split_right | none (v1) | the one he liked |
| `cb44549f-356e-542b-ba16-946bd65a238f` | QA | 2 Dec 20:05 UTC, 1080p, split_right | `5ede78a8a1de45ff` (same recording uploaded earlier, now deleted) | split_right | none (v1) | also v1 |

Nothing with this title exists on prod (the prod videos table was searched read-only). The request of 8e341125 carried `cutout_v2_on: true` in its `ai` knobs; the render chunks (`render_gbs` 14,788) all decided v2.

## 2. Root cause (reproduced offline, same frames, real entry point `matting.alpha_video`)

The clip is a phone recording stored as **3840 x 2160 HEVC with a display rotation of 90 degrees**. ffmpeg 7.1 (the render layer's and this Mac's) prints the rotation as
`displaymatrix: rotation of 90.00 degrees`. `matting.probe` only knew the old `rotate : 90` tag, so it reported a LANDSCAPE 3840 x 2160 clip. The decoder autorotates, so every frame was the upright
portrait picture **squeezed into a 720 x 406 landscape working frame** (3.2 times wider than tall it should be).

* v1 (the 250 KB landscape model) copes with the squeezed face: its mask is softer than it could be but clean. That is why every v1 video of this clip looked fine.
* v2 (the multiclass model, square input) on the squeezed frame takes the pale door frame above the head for the person (the white block, joined to the head and reaching the top edge), keeps the plant
  and a strip of room at the left, and its outline jitters (flicker 1.46 vs 0.18 grey levels on still parts, 13.5 vs 1.1 per mille of visible pops). The panel scales the mask back to portrait, so the
  block appears as a tall white rectangle above the head, exactly the owner's screenshot.
* Not the cause: the "best moment first" reorder (the chunks are ordinary spans of the same source), the 2160p path (the mask is always made at 720 px and scaled), the panel crop (full frame, no padding
  crop), the R377 halo (same defect with and without it) or the safety of R383. The R491 offline proof used an UPRIGHT proxy of a landscape clip, so it never met a rotated phone clip.
* The same bug hit the chair clip (another 3 Dec phone recording, rotation -90, 10-bit HLG): deployed v2 there cuts away a shoulder and keeps the window (flicker 2.8 vs 0.2).

Stills (masks only, no picture): `docs/cutout_regression_r515/masks_v1_deployed_v2_fixed_v2.jpg`, rows = this clip and the chair clip, columns = v1, deployed v2, fixed v2.

## 3. What changed (all inside the v2 path; v1 is byte for byte as before, tested)

1. **Rotation** (`matting.probe(..., display_matrix=True)`, `probe_text`): v2 reads both rotation forms; a phone's portrait clip is masked upright at its own shape (406 x 720). v1, the key mode and
   `soften` keep the old reading (see section 6: v1 has the same latent squeeze).
2. **Temporal smoothing of the final v2 edge** (`V2_TSMOOTH = 0.85`): the picture-guided edge read each frame's sensor noise; the same motion-adaptive average as the model's answer now runs on the final
   alpha (started 2 warm-up frames early so chunks still join). Flicker on still parts falls 10 to 45 % on every clip.
3. **Safety net per chunk** (`safety_frame`, `safety_verdict`): beside v2, v1's mask of the same frame (the small model already runs for the R491 rescue, same smoother) is made and encoded to a second
   file. Per frame, at a quarter size: the largest region v2 keeps and v1 drops (`extra`), how pale it is, and the area ratio. A frame is suspect when that region is >= 4 % of the frame, or >= 0.8 % and
   half of it brighter than 165 grey levels (a door, a wall, a lamp), or v2's area exceeds 1.35 x v1's + 1 %. When >= 8 % of a chunk's frames (and at least 3) are suspect, the WHOLE chunk takes v1's mask
   (never single frames, so nothing jumps inside a chunk). Trace: stats `matte = "v1_safety"` and `safety {...}`, log `CUTOUT_SAFETY`, chunk render info `cutout_matte`/`cutout_safety`, and on the
   video row `cutout_matte = "v2"`, `cutout_safety_chunks`, `cutout_safety` (finalize `matte_row`). Cost: one more `to_alpha` + R377 refine + grey encode per frame (about 10 to 15 ms on 100+).
   Never-crop rule kept: nothing finds a face or a head; it compares two masks and the brightness of what one adds.

## 4. The regression set (every cut-out source the owner used that still exists)

Sources streamed read-only as 1280 px proxies that KEEP the stored orientation and rotation tag (so `probe` sees what the render sees); scratchpad only, faces never in the repo. Three 3 s spans per clip
(270 frames), all four variants through the real `alpha_video`.

* `new_rot`: this clip (`69cb6b49`, 3840 x 2160, rotation 90, HEVC).
* `call`: the TV video-call clip of 14d44198 (`e69ece6e`, landscape 4K 60 fps), R491's showcase.
* `chair`: the office-chair recording of 3 Dec (`7426f9fb`, 1080 x 1920 stored landscape, rotation -90, 10-bit HLG; the account's other chair clips are deleted).
* `davos`: the R383 branded clip (`62af4a60`, 1080 x 1920 webm, blue frame and band).
* `drawn`: the drawn "Sam" figure (`c8b0e84e`, 540 x 960), the R491 rescue case.
* Deleted, not testable: `b3d11669`, `5ede78a8`, `e0e82cd5`, `872e61f6`, `c4a4ad09` (the owner's other cut-out sources).

Metrics (no truth; upright frame space; v1 = production): area = kept share; island = kept outside the largest region; hole = enclosed holes; rough = outline length / smoothed outline; bright = kept pixels
that are pale and flat (luma >= 190, local spread < 8); straight = share of the outline in straight runs >= 24 px away from the frame edge; border = kept share of the top, left and right frame edges;
flicker = mean alpha change on still pixels (grey levels); pops = per mille of still pixel steps with an alpha jump > 24; ms = mask time per frame on this Mac. "Worse" = beyond a tolerance
(island/hole +0.001, bright +0.002, straight/border +0.02, rough +0.05, flicker +0.25, pops +0.5).

| clip | variant | area | island | hole | rough | bright | straight | border | flicker | pops | ms | worse than v1 on |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| new_rot | v1 | 0.634 | 0.0000 | 0.0000 | 1.038 | 0.0000 | 0.019 | 0.175 | 0.175 | 1.101 | 17 | |
| new_rot | v2 deployed | 0.710 | 0.0000 | 0.0000 | 1.034 | 0.0298 | 0.045 | 0.245 | 1.460 | 13.533 | 73 | bright, straight, border, pops, flicker |
| new_rot | v2 fixed + net | 0.632 | 0.0000 | 0.0000 | 1.068 | 0.0000 | 0.007 | 0.166 | 0.175 | 0.994 | 90 | none |
| call | v1 | 0.287 | 0.0007 | 0.0001 | 1.117 | 0.0051 | 0.159 | 0.000 | 1.036 | 11.611 | 17 | |
| call | v2 deployed | 0.277 | 0.0091 | 0.0000 | 1.096 | 0.0039 | 0.219 | 0.000 | 0.614 | 4.659 | 72 | island, straight |
| call | v2 fixed + net | 0.272 | 0.0006 | 0.0001 | 1.101 | 0.0043 | 0.192 | 0.000 | 0.613 | 5.934 | 91 | straight |
| chair | v1 | 0.521 | 0.0000 | 0.0000 | 1.063 | 0.0418 | 0.016 | 0.243 | 0.204 | 1.738 | 17 | |
| chair | v2 deployed | 0.551 | 0.0039 | 0.0010 | 1.074 | 0.0412 | 0.043 | 0.225 | 2.770 | 24.230 | 74 | island, hole, straight, pops, flicker |
| chair | v2 fixed + net | 0.516 | 0.0000 | 0.0000 | 1.091 | 0.0417 | 0.006 | 0.193 | 0.277 | 2.655 | 95 | pops (+ head notch, below) |
| davos | v1 | 0.361 | 0.0000 | 0.0001 | 1.057 | 0.0000 | 0.406 | 0.000 | 0.396 | 4.430 | 20 | |
| davos | v2 deployed | 0.285 | 0.0000 | 0.0005 | 1.074 | 0.0000 | 0.100 | 0.000 | 0.866 | 8.482 | 80 | pops, flicker |
| davos | v2 fixed + net | 0.284 | 0.0002 | 0.0004 | 1.069 | 0.0000 | 0.083 | 0.000 | 0.450 | 3.668 | 103 | none |
| drawn | v1 | 0.580 | 0.0009 | 0.0002 | 1.053 | 0.0159 | 0.228 | 0.054 | 0.415 | 4.183 | 20 | |
| drawn | v2 deployed | 0.581 | 0.0002 | 0.0001 | 1.049 | 0.0160 | 0.233 | 0.061 | 0.408 | 3.778 | 80 | none |
| drawn | v2 fixed + net | 0.581 | 0.0000 | 0.0001 | 1.047 | 0.0160 | 0.231 | 0.061 | 0.303 | 2.189 | 95 | none |

Safety net, per chunk (3 spans per clip): fixed v2 kept v2 on 14 of 15 chunks; `call` at 2 s fell back to v1 (`extra_region`, 32 % of frames: two real hands at the frame edge that v1 does not keep,
the R510 "floating hand" case). On the deployed failure (v2 forced back to the squeezed frame), every chunk of both rotated clips fell back (`new_rot` 100 % of frames suspect, `chair` 69 to 100 %).

**Verdict per clip.** `new_rot`, `davos`, `drawn`: fixed v2 is no worse than v1 on any metric (better on flicker/pops for davos and drawn, on straight edges for davos: v1 keeps the burned-in caption box
and the blue band). `call`: better on flicker (0.61 vs 1.04) and pops, island equal, but more straight outline (0.192 vs 0.159: v2's crisp edge follows the TV picture's straight bottom edge, which v1 blurs).
`chair`: equal or better everywhere except pops (+0.9 per mille, the shirt at the lower right where the white chair touches it) and a **head notch**: in about 40 % of the frames of the 25 s span the big model
calls the dark hair at the back of the head background (p_background 0.8 to 0.9 where v1 is sure it is the person), so v2 bites about 1 % of the frame out of the back of the head. The net cannot see it
(v2 drops, it does not add), and it cannot be told from a v2 win (dropping a chair or wall v1 kept) by the masks alone.

So by the rule "v2 ships only if it is not worse than v1 on every clip", **v2 does not pass yet** (chair: head notch and pops; call: straight edges, arguably cosmetic). The owner's failure itself is gone
and guarded twice (the rotation fix and the net). Recommendation: keep `cutout_v2_on` off on QA and prod; the next step for v2 is the head notch (two square tiles per portrait frame, about 2x the model
time, or a hair-aware merge with v1), then re-run this set.

## 5. Tests

`backend/tests/test_cutout_regression_r515.py` (10): the ffmpeg 7 rotation forms (v2 upright, v1 old reading), v2 asks for the rotation and v1 does not (fails on the deployed code), the net on invented
frames (pale block above the head, edge differences, small hand, big region, area jump), one odd frame never switches a chunk, the real-clip fixture (`fixtures/cutout_regression_r515.npz`, 74 KB of
packed booleans: masks and the pale pixels outside v1's person, no picture): the net fires on the deployed v2 of both rotated clips and stays quiet on the fixed v2 of all five; fixed v2 keeps no more pale
background than v1 on any clip while the deployed one did; the chunk and video-row trace; and, with the model runtime, a rotated invented clip is masked upright and matches the upright clip. The R491,
R344, R377, R383 and R374 cut-out suites and the calm pins pass (test-evidence ledger, labels `*-r515`).

## 6. Not fixed, not proven

* **v1 has the same squeeze** on rotated phone clips (it reads only the old tag), and so does `soften` and the key mode's `probe`. v1 looks fine on the owner's clips, so it was left byte for byte; reading the
  rotation there would change every live rotated cut-out (and soften copy) and needs its own regression run and the lead's yes.
* The head notch on the chair clip (section 4); hands at the frame edge make a chunk fall back to v1 (as intended, but the look changes between chunks).
* Not run on Lambda; the net and the smoothing make the v2 mask about 90 ms a frame here instead of 73 (+23 %; R510 measured the deployed v2 chunk at +38 % over v1 on Lambda). No live video was made (rule: no live spend now).
* A live check, when allowed: one QA cut-out video of the owner's rotated clip with the knob on for that request only (about USD 0.30 at 2160p for 95 s, or a 20 s 1080p span for about USD 0.05),
  looking at the head, the top edge and the video row's `cutout_safety_chunks`.
