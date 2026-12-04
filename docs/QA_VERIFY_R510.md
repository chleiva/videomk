# R510 verification: two live QA videos, the cut-out v2 (R491) and a Silk Road check after the sixth defect round (R507, built as R492)

Date 4 Dec 2026. Tracker row R510.
QA stage only (account 552357225438, eu-west-1). Exactly two videos, approved by the owner on 4 Dec 2026 ("yes, you can proceed"), made one after the other. Cap USD 0.50 for both. No retry, no A/B, no third video, prod not touched, no mobile build.
Verdicts: A (cut-out v2) PASS: the cut-out is clearly cleaner than the owner's video of the same clip, at about 38 % more render-chunk time. B (Silk Road) PASS on every line the sixth round changed that this plan exercised; the sea route, the number over a spare and the labelled short gallery were NOT exercised by this plan, so they stay unproven live.

## What QA was running
Deployed for this run: origin/main `ea8c58f0` with `/tmp/deploy_qa_commit.sh` (stack `videomk-qa` UPDATE_COMPLETE 2026-12-04 09:15:50 UTC; `pgrep -fl 'cdk|deploy_'` empty before). `bfd73e00` (newer) changes nothing under `backend/` or `frontend/`.
Before the deploy, in that commit, each in its own process through `scripts/record_test_run.py`: `test_qa_defects_r492` 22 passed, `test_cutout_quality_r491` 11 passed 3 skipped (runtime tests skip on the Mac), the seven calm pins (`r341`, `r424`, `r434`, `r425`, `r431`, `r432`) and `test_watermark_r408` all passed.
The code package of `v2_render_chunk` was downloaded after the deploy and compared with `backend/lambdas` of `ea8c58f0`: identical (0 files differ). It holds `engine/assets/selfie/selfie_multiclass_256x256.tflite` (16,371,837 bytes).
Size on the render function (arm64): code 59.3 MB unzipped (38.9 MB zipped) + layer `EngineDepsArmLayer:6` 131.7 MB unzipped = 191.0 MB of the 250 MB limit.
Knobs (`plans_admin.py config show --stage qa`): `cutout_v2_on`, `sourcing_v2_on`, `maps_v2_on`, `media_invariant_on`, `text_backdrops_on`, `flow_v2_on`, `text_contrast_on`, `visual_style_on`, `scene_i18n_on`, `sketchboard_layout_v3_on` all True.
Same test account as R438, R489, R490 (Max, unlimited test account).

## Spend
| Video | cost_usd | c_render | c_stt | c_vidup | Total |
|---|---|---|---|---|---|
| A `73f73cdb-e179-5b4e-a8fe-85a985ab049a` | 0.014484 | 0.060087 | 0 | 0 | USD 0.0746 |
| B `85cce69e-5d1e-565c-b535-d169e0d2ad74` | 0.109583 | 0.046186 | 0 | 0 | USD 0.1558 |
| Both | | | | | USD 0.2304 |
Not on a video row: the library add of the clip (one 156 MB upload and its add-time analysis; the row does not record a c_vidup for it) and the request check of the brief for A (`c_brief` 0.000819 is on A's row). Under the USD 0.50 cap.

## A: the cut-out v2 on the owner's own clip
Source: the owner's library video `e69ece6e1e6a4156` (the clip of his QA video `14d44198`: a phone recording of a TV showing a video call, 3840 x 2160, HEVC 60 fps, 20.3 s, 156 MB). Read from the QA media bucket and added unchanged to the test account's library through the app's own API (`POST /library/items`, multipart upload, complete, ready in 32 s); the owner's account and files were not touched.
Request as the owner's: prompt "Use my recording. Show what I say next to me and keep my voice.", 16:9, 2160p, length auto, captions on, music off, look whiteboard with the neon sketch style, `layout: split`, `cutout: person`, the library video with its sound from 0 s, `prepare_after_create`. Quote 5 credits (4K minute 3, board scenes 1, cut-out 1), the same as the owner's.
Difference from the owner's video: the request check put the recording on the RIGHT this time (`split_right`, the owner's was `split_left`), and there is no director pass. So the panel is at x 920 instead of x 0, same size (1000 x 562 in 1080p units).
The plan step wrote `layers.split.matte = "v2"` (the owner's video had none): the v2 mask was used. No `CUTOUT_UNAVAILABLE` in the logs, `cutout_not_made` empty, the cut-out credit kept.

### Render time (CloudWatch REPORT lines of `v2_render_chunk`, 10,240 MB arm64)
| | Owner's video `14d44198` (old mask, 01:30 UTC) | A (v2 mask) |
|---|---|---|
| Chunks (seconds of video) | 6, 6, 4.87, 3.3 | 6, 6, 8.27 |
| Duration per chunk | 41.1, 44.6, 78.1, 101.3 s | 102.0, 130.5, 132.8 s |
| Sum of chunk time / per second of video | 265 s / 13.1 s | 365 s / 18.0 s (+38 %) |
| Slowest chunk (wall) | 101 s | 133 s (limit 600 s) |
| Init (cold start) | 1.26 to 1.62 s | 1.26 to 1.56 s (no change from the 16 MB model) |
| Max memory used | 2.78 to 3.09 GB | 3.13 to 3.29 GB of 10 GB |
| Finalize | n/a | 70.9 s, 2.5 GB |
| render_gbs / c_render | 2,828 / USD 0.047 | 3,605 / USD 0.060 |
| Whole video, request to COMPLETE | about 5 min | 376 s |
No timeout, no memory error. The R491 estimate (mask 4x, about USD 0.089 a video minute) was pessimistic: the whole chunk, of which the mask is only a part, costs about 38 % more; the cut-out's own line (1 credit a minute, about USD 0.15 of cost room) is not threatened. Measured on one 20 s clip only.

### Look (all frames of the panel compared at the same source times, 1 s apart, and at 4K)
| What the owner saw (R491) | A |
|---|---|
| Toy with a giraffe pattern left of the shoulder | Gone in every compared frame (`qa_verify_r510/cutout_toy_shoulder_before_after.jpg`) |
| Wall kept between raised hands and head | Gone; the wall between the fingers is gone at 4K (`qa_verify_r510/cutout_hand_4k_before_after.jpg`) |
| The black cabinet rectangle at the shoulder | Gone (it went with the wall patch, as R491 said) |
| Ragged outline | Smoother: outline roughness 1.128 to 1.099 (measured on the composite, mask = brighter than the black ground) |
| Flicker | Equal where the picture is still (mask change 0.0038 to 0.0037 per frame); slightly more overall (0.0118 to 0.0138) because more real hand is now kept |
| Kept share of the panel | 25.2 % to 26.0 % (wall gone, a hand at the edge kept: see below) |
Seen and still not right:
1. The VideoMK watermark (bottom right, auto position) now sits over the cut-out person and the end of the caption chip, because the panel moved to the right. Never the case with the panel on the left. Likely cause: the watermark's auto position does not avoid the split panel. NEW defect, not a cut-out defect.
2. At 3 s a hand from the video call enters at the frame's left edge; v2 keeps it (a second large region is kept by design), so a hand cut straight by the panel edge floats beside the person. It is a real hand (checked on the source); the old mask dropped it.
3. A thin dark rim follows the hands and fingers at 4K (both masks; from the edge choke or the TV picture's own sharpening).
4. Small coloured specks above the hair (the video call's interface on the TV) and the straight cut along the bottom of the TV picture remain, as before.
5. The panel layout side changed from left to right for the same words: the reading of "next to me" is not stable between two requests.
Stills with a face (full frames and side-by-side panels) are in the review folder only; the repo holds two crops without a face.

## B: the Silk Road after the sixth defect round
Request exactly as R438 and R490 (`target_minutes` 1.0, 16:9, 1080p, language en, `visual_style` auto, price quote token, no uploads, no script). Prompt word for word:
"The Silk Road: how silk, spices and ideas travelled from Xi'an to Venice. Follow the main route city by city, say which empires it crossed, and explain why the sea routes eventually replaced it."
Planner v3, every stage once, no fallback. 9 scenes / 61 s (63.4 s file with the end card). Wall time 517 s (R490: 371 s). Credits 2.

The plan this time: 1 silk (embroidery photograph) with "6,400 kilometres" spoken, 2 Zhang Qian 114 BCE (picture lost: title over a blurred picture), 3 route map Xi'an to Venice (7 stops), 4 gallery Han / Parthian / Byzantium (3 shots), 5 camel clip, 6 dhow, 7 versus "Camel caravan vs Sailing ship", 8 Chinese junk, 9 regions map "Silk land and sea routes" (9 countries).

| Line | R490 | B | Result |
|---|---|---|---|
| Scenes with a picture | 6 of 9 (one the Rome spare) | 5 of 9 (gallery, clip, three photographs) | as the R492 replay predicted (5 of 9) |
| Sharp picture seconds | 39.8 s | 33.1 s | lower, honest |
| First picture | 0.0 s (Rome) | 0.0 s (silk embroidery) | PASS |
| Longest stretch without a picture | 6.4 s | 8.1 s (title "It began around 114 BCE" over the blurred Great Wall picture; `media_pacing.longest_s` 8.1, not repaired: the only spare was refused) | over the 8 s aim by 0.1 s |
| No thing sharp twice (by entity) | FAIL (Colosseum twice) | 7 files, 7 different things, each sharp once | PASS |
| Spare floor (no Rome opening) | FAIL | One spare stored (Unsplash "a large building with towers"), refused live: `media_meaning.spares_refused [{at 89a03b5a, spare_of 855aead0, why meaning}]`; the opening is the beat's own silk picture | PASS (floor fired live for the first time) |
| Gallery labelled or a text scene | FAIL (2 of 4, unlabelled) | 3 shots for the 3 empires named, cut on their words (0, 3.06, 4.66 s; "Parthian" at 2.91 s, "Byzantium" at 4.43 s). Not short, so no labels (as built). But see defect 1 | PASS by the rule; the short-gallery labels were NOT exercised |
| Sea map by sea, caption true | FAIL | NOT EXERCISED: no sea route in this plan. The second map is a regions map (9 countries); its caption "A web linking Asia, Africa, Europe" is true | unproven |
| Map stops in step with the voice | FAIL (6 early, ok false) | `sync {items 20, anchored 8, early 0, late 0, mean_abs_delta 0.15, ok true}`; route map cues 0.15 s before each name, all 7 stops including Venice | PASS |
| Clip strap | description in small letters | none on the clip | PASS |
| Number backing | patch behind "km" | NOT EXERCISED: no number scene ("6,400" is only spoken and in the caption) | unproven |
| Labels supported by the record | PASS | PASS: "Intricate gold embroidery with waves and floral motifs" (the record's title), "Dhow in Indian Ocean", "Chinese junk" (record entity Junk), each with "Illustrative image"; "Illustrative image" alone on the gallery | PASS, see defect 2 |
| Years | not exercised | only spoken years and the title "It began around 114 BCE" (from the narration); no year guard fired | not exercised |
| Flows / timelines | none | none; one versus panel (new), readable | not exercised |
| Map stops of the route map | 4 stops, no Venice | 7 stops, Xi'an to Venice, in order, labels readable | PASS |
| Text over picture, captions, credits, watermark | PASS | PASS in all 39 stills; credits short; watermark on every frame; no text on a face | PASS |

### Defects seen in B (not fixed here)
1. The gallery's Parthian shot is an Unsplash picture titled "brown concrete building near green trees under blue sky during daytime": a generic stone ruin, not Parthian, shown for 1.6 s under "the Parthian Empire" with only "Illustrative image". Honest, but meaningless. Likely cause: the reviewer accepted an illustrative picture for "Nisa Parthian fortress ruins" from a stock source whose record names nothing; no rule asks a gallery shot that names a people to show something its record ties to that people (the R492 people/dynasty check is for spares only).
2. The opening strap is the photograph's own long description ("Intricate gold embroidery with waves and floral motifs") over a scene about 6,400 km of road. R492 removed descriptions as clip straps only; a photograph still gets its record title as a strap even when it is a sentence describing what is seen.
3. The Han shot is the Great Wall (Commons "Great Wall of China July 2006", the later wall) under "Han China". No false label, but the era rule that refused all Great Wall pictures in R490 did not fire this time (the query was "Han dynasty Great Wall ruins").
4. "Dhow in Indian Ocean" is a modern motor cargo dhow under "Arab dhows and Austronesian ships sailed sea routes too" (labelled illustrative).
5. 8.1 s without a picture at scene 2, because its only spare was rightly refused; the backdrop is the gallery's Great Wall picture, blurred, two scenes before it is seen sharp.

## Still unproven live
* The sea path by sea, the restored "Red Sea" stop and the caption rewrite (no sea route map in this plan).
* The low number over a spare with the full-width band (no number scene).
* A short gallery labelled shot by shot, or rewritten as a text scene (no shot was lost).
* A lost picture as a clean text scene (scene 2 became a title over a blurred picture, which is the backdrop tier, not the text-scene path).
* The census-map refusal in the stock search (no trace of `record: refused` was looked for in this run's pools; the Nisa query returned a generic ruin, not census maps).
* For A: the cut-out on a light wall (R377), on branded clips (R383), on a drawn figure (the rescue), in Spanish; the cost on a long recording; a split-left layout with v2.
* Sound: not listened to in either video. Both files have an audio track (A 22 s, B 63.4 s); voice, music, loudness and the owner's own voice track in A are unjudged.
* One video is one plan. A second Silk Road plan could differ on every line above.

## Where things are
Review folder (scratchpad, not published; A's full frames show a face and stay out of the repo): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/review_r508/media/` with `cutout/` (540p review copy, `contact_after_frames.jpg`, `contact_panel_before_after.jpg`, best, worst and 4K crops) and `silkroad/` (540p review copy, `contact_a.jpg`, `contact_b.jpg`, best and worst stills).
Raw run folders: `.../scratchpad/review_r508/a/` (source, owner's earlier video, A's plan, timeline, final file, metrics) and `.../scratchpad/review_r508/b/` (row, plan, timeline, checkpoint, pools, stored pictures, 39 stills, final file).
Repo stills (no face): `docs/qa_verify_r510/`.
