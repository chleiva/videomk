# R457 verification: one Apollo 11 video after the third-round fixes (R453, N1 to N6)

Date 3 Dec 2026. Tracker row R457 (the brief called this R454; R454 to R456 were taken on main while the run was made).
QA stage only (account 552357225438, eu-west-1). One video, as approved by the owner through the lead (expected USD 0.17 to 0.19, cap USD 0.30). No application code changed, no deploy, no knob changed, no retry, prod not touched.

## What QA was running
Stack `videomk-qa` UPDATE_COMPLETE, last update 2026-12-03 22:20:14 UTC (the R453 deploy from `67e4d3a9`), unchanged before and after the run; no cdk or deploy process running.
The code package of the live `v2_timeline` and `v2_beat` functions was downloaded and compared file by file with `backend/lambdas` of main at `b19e9043`: no difference (the commits between `67e4d3a9` and `b19e9043` touch only docs and evidence).
`engine/qa_defects_r451.py` is in the package. Main moved to `59af8d6b` during the work (`sf_launcher.py`, the language choice of R454); that change was not on QA when the video was made.
Knobs (`plans_admin.py config show --stage qa`): `sourcing_v2_on`, `media_invariant_on`, `text_backdrops_on`, `flow_v2_on`, `text_contrast_on`, `maps_v2_on`, `visual_style_on`, `sketchboard_layout_v3_on`, `scene_i18n_on` all True (the plan's `ai` block agrees).
Same test account and request as R448 and R449 (prompt verbatim, `target_minutes` 1.0, 16:9, 1080p, language en, `visual_style` auto, price quote token; no script).

| | R457 (this run) | R449 |
|---|---|---|
| Video id | `bd3c0885-5bcc-591d-af95-17297e15ca5f` | `173d98c2-880c-57e8-b117-f58518e20dc7` |
| Spend (cost_usd + c_render + c_stt + c_vidup) | USD 0.1460 (0.117501 + 0.028470 + 0 + 0) | USD 0.1688 |
| Wall time | 249 s | 290 s |
| Planner / fallback | `planner: v3`, no `v3_fallback` field, every v3 stage ran once | v3 |
| Scenes / length | 9 / 61 s (63.4 s file with the end card) | 9 / 61 s |
| Picture scenes | 5 of 9: 4 single images, 1 gallery | 6 of 9 |
| Sharp picture seconds | 30.4 s of 61 s | 39.9 s |
| Different files shown sharp | 6 (each once) | 5 (one of them 4 times) |
| Longest stretch without a picture | 9.6 s (`media_pacing: {longest_s: 9.6, at: 20835510, over: false}`, the closing quote); first picture at 7.7 s | 8.4 s, first at 0 s |
| Beats found / planned / lost | 5 / 5 / 0 | 6 / 6 / 0 |

Review folder (not published): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/qa_r454_video/`
(`v2/original.mp4`, `review_540p.mp4` 3.2 MB, `contact_a.jpg`, `contact_b.jpg`, `stills/` 40 frames, `v2/s3/` plan, timeline and checkpoint, `v2/row.json`, `assets/` the seven stored pictures, `cands/` the candidate pools, `work/` scripts and run log).

## The plan this time
1 number "650 million" (text over a blurred picture), 2 launch picture, 3 crew gallery, 4 lunar module picture, 5 quote "The Eagle has landed", 6 Moon surface picture, 7 timeline of the three dates, 8 splashdown picture, 9 Kennedy quote (text over a blurred picture).
The plan differs from R449: the opening number is no longer drawn on a picture, and Kennedy is a quote scene, not a picture beat. So two of the fixes had nothing to act on.

## Against the R453 acceptance list
| Item | Result | What the video and the trace show |
|---|---|---|
| No file shown sharp twice | PASS by the rule, visible flaw left | Six stored files, six different content hashes, each sharp once. The third gallery shot (Collins) had chosen the same file as the second (`..g1_1515a9a5` and `..g2_1515a9a5`); the beat step dropped the repeat. No `media_dedupe` field in the timeline (the timeline had nothing to remove). No blurred copy within two scenes of the sharp use. But the two gallery files are two scans of the SAME official crew portrait (see D2) |
| Gallery: three different files, `own_first` in the trace | FAIL | `own_first: {calls 2, n 2}` is in the trace, but the gallery shows two pictures, not three, and neither is a portrait of one man: Openverse "The Apollo 11 Prime Crew (33112598678)" for the Armstrong shot and Commons "Apollo 11 Crew.jpg" for the Aldrin shot. The reviewer took a group portrait for every shot |
| Opening number clear of faces (`word_at: low`), notice on scene 1 if the picture only illustrates | NOT EXERCISED | Scene 1 is a number scene over a blurred backdrop (the lunar module photo), not a picture scene. No `word_at`, no `pic_kind`. No face under the number. N2 and N3 stay unproven live |
| Notices only on pictures that are not Apollo 11 | PASS | No "Illustrative image" anywhere, and every picture is an Apollo 11 picture. Trace: lunar module `review: picked_second via wiki, kind same_mission`; splashdown `picked_second via wiki, kind same_mission`; launch and Moon surface `picked`. The case "a picture that is not Apollo 11 keeps its notice" did not occur |
| Launch label matches the photograph | PASS | Scene 2 (7.7 s): Commons "Saturn V 9" (the rollout of 20 May 1969), lower third "Saturn V rollout". The planner's alt said "Saturn V launch, Kennedy Space Center, 1969" |
| No year read from an id in `guard.why` | PASS | The only refusals: `mission:apollo 4 vs 11` (2 refused, lunar module beat) and `mission:apollo 15 vs 11` (6 refused, splashdown beat). No `year:` reason at all |
| `pic_meta` in the timeline | PASS | All four single-picture scenes carry `pic_meta` (the file's own title); three also carry `pic_caption`. The gallery has none (it never had) |
| Kennedy picture if a Kennedy beat is planned | NOT EXERCISED | Scene 9 is a quote scene ("Landing a man on the Moon and returning him safely to the Earth", President John F. Kennedy, May 25, 1961) over a blurred Moon-surface backdrop. No Kennedy picture beat was planned, no Kennedy photo in the video |
| Pacing against R449 (6 of 9, 39.9 s, 8.4 s) | WORSE, within the limit | 5 of 9, 30.4 s sharp, longest stretch 9.6 s (under the 10 s limit, so no repair), first picture at 7.7 s. The planner wrote five picture beats this time; none was lost |

Other trace fields: `media_stats.review: {picked 3, picked_second 2}`, `searches 48`, `att.guard 2`, `att.mission 7`, `att.own_first 2`; `media_contract: {checked 5, violations 0}`; `media_backdrops: {assigned 4, tiers {photo 4}}`;
`sync: {items 6, anchored 4, early 0, late 0, mean_abs_delta 0.15, ok true}` (R449 had `ok false`); `loc: blocked` and `smithsonian: no_key` on every beat (as before).

## What every scene looks like (all 40 stills looked at)
| Scene | Time | On screen | Remarks |
|---|---|---|---|
| 1 | 0 to 7.7 s | "Key number", 650 million, "viewers watched the landing on television", over a dark blurred picture | Readable. The number counts up: at 0.6 s the frame says "538 million" while the voice says 650 (D5) |
| 2 | 7.7 to 13.8 s | Apollo 11 Saturn V on the crawlerway, chapter plate "Three men, one rocket", strap "Saturn V rollout", Florida inset | Right picture, right label. The voice says the rocket "left Kennedy Space Center" over a rollout picture: honest label, still not a launch |
| 3 | 13.8 to 19.6 s | The crew portrait, then the crew portrait again (a slightly wider scan, other credit) | D2. Captions sit on the suits, not on faces |
| 4 | 19.6 to 27.0 s | Apollo 11 lunar module in the assembly building, chapter plate "Landing on the Moon" | Genuine LM-5. No label at all on the picture (D3) |
| 5 | 27.0 to 33.3 s | Quote "The Eagle has landed." over the blurred rollout picture | Readable. The quote is small on a mostly empty frame |
| 6 | 33.3 to 39.1 s | A flag and grey ground, heavily pixelated, strap "Astronaut on Moon" | D1 |
| 7 | 39.1 to 46.1 s | Timeline July 16, 20, 24 over the blurred lunar module picture | Readable, clean |
| 8 | 46.1 to 51.4 s | Columbia in the water with the recovery raft, chapter plate "The way home", strap "Columbia splashdown", Pacific inset | Genuine Apollo 11 recovery. Credit chip flaw (D4) |
| 9 | 51.4 to 61.0 s | Kennedy quote over the blurred Moon surface, lower half almost black | Readable. 9.6 s of text to end the video |
| End card | 61.0 to 63.4 s | "Made with VideoMK", videomk.com | Fine |

No wrong-mission picture. No text on a face. No bare card. No duplicate caption. Watermark present on every frame.

## New defects seen in this video (not fixed here)
1. D1, scene 6 (33.3 to 39.1 s): the picture is Commons "Apollo 11 Tranquility Base panoramic (JSC2007-E-045375)", stored at 1920 x 151 pixels (a strip almost 13 times wider than high). To fill the 16:9 frame the video shows a slice about 270 pixels wide blown up seven times: blurred and blocky, and the slice shows the flag and ground, no astronaut and no lunar module. The strap says "Astronaut on Moon" and the voice says Armstrong walked on the Moon. The trace shows other candidates were refused for `size_or_shape`, so the shape test did not catch this one (`review: picked via related`). This is the most visible fault of the video: the central moment of the story has the worst picture.
2. D2, scene 3 (13.8 to 19.6 s): the gallery shows the official crew portrait twice. The two files differ (other scan, other source, other hash), so the one-use-per-file rule does not see it; R453 named this limit. The Collins shot chose the Commons crew file again and was dropped. Much better than R449 (the portrait is sharp for 5.8 s, not 14.5 s, and is never blurred behind a later scene), but a viewer still sees one photograph twice and no portrait of each man. The pool of the Collins shot held single-person NASA frames (S69-35504, S69-35505, S69-35507 are in it); the reviewer did not take them.
3. D3, scene 4 (19.6 to 27.0 s): the lunar module in a hall, under the chapter plate "Landing on the Moon", while the voice says the two men "flew the lunar module Eagle down". No strap, no notice. The label ("Lunar module Eagle") was held back by the spacing rule between two straps: scene 2's strap started 11.85 s earlier and the documentary style asks for 12 s. With N4 the notice is gone too (correct by the rule: it is an Apollo 11 picture), so nothing tells the viewer this is the spacecraft before flight.
4. D4, scene 8 (46.1 to 51.4 s): the credit chip reads "Photo: Creator:National Aeronautics and Space Administration (NASA) (CC0)": the word "Creator:" leaks from the source record and the line is long and very small. The strap "Columbia splashdown" sits on a recovery picture (capsule already in the water with the raft); R453 said this label is not corrected.
5. D5, scene 1 (0 to about 1 s): the number counts up, so the first frames show another figure ("538 million" at 0.6 s). It settles on 650 million before the voice says it. Cosmetic, but a cover or a paused frame shows a wrong number.
6. D6, pacing: two picture-free stretches at the two ends: no picture for the first 7.7 s and none for the last 9.6 s. Fewer pictures than R449 (5 scenes against 6, 30.4 s against 39.9 s). Within the rule; it is the planner's choice of scenes, which varies from run to run.

## Still unproven live
* N2 (the notice on a big-number picture) and N3 (the number kept off faces): no picture scene with a number in this plan.
* The Kennedy picture: no Kennedy picture beat in this plan (third run in a row).
* A notice staying on a picture that is NOT Apollo 11: no such picture was chosen.
* The gallery notice (R449 E2) and the pacing repair (R449 E3): not triggered.
* The timeline's own removal of a repeated file (`media_dedupe`, `no_repeat`): the beat step removed the only repeat before the timeline saw it.
* Sound: not listened to. The trace says the words are in step (`sync.ok true`).

## Verdict
Proven live: no file is sharp twice, the notices are gone from genuine Apollo 11 pictures, the launch label says rollout, no year is read from an id, the photograph's own title reaches the timeline.
Not proven: N2, N3 and Kennedy (the plan did not ask for them).
Recorded as FAIL: the gallery goal is not met (two pictures, both the same crew portrait, no single portraits) and the Moon-walk scene shows a blown-up, blocky strip of a panorama under a label that names something not in the frame.
No second video was made.
