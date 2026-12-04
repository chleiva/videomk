# R489 verification: one Apollo 11 video after the fifth-round fixes (R487)

Date 4 Dec 2026. Tracker row R489.
QA stage only (account 552357225438, eu-west-1). One video, approved by the owner on 4 Dec 2026 (expected about USD 0.16, cap USD 0.30). No retry, no second video, no A/B, prod not touched.
Verdict: PASS, the first of five Apollo 11 videos with no failed line. Three flaws are listed below, and five of the R487 proofs were not exercised because this plan never needed them (no Kennedy beat, no lost picture, no stretch that called for a spare).

## What QA was running
Stack `videomk-qa` deployed from main at `7ddeda78` with `/tmp/deploy_qa_commit.sh` (UPDATE_COMPLETE 2026-12-04 01:07:22 UTC; it ran `a9eed390`, before R487, until then). No cdk or deploy process was running before the deploy (`pgrep -fl 'cdk|deploy_'` empty).
Before the deploy, at `7ddeda78`, each in its own pytest process: `test_qa_defects_r487` (32 passed) and the seven calm pins (`test_calm_golden_r341` 2, `_text_scenes_r424` 1, `_sketchboard_r434` 2, `test_maps_calm_golden_r425` 2, `test_calm_golden_flow_r431` 1, `test_calm_golden_text_over_picture_r432` 1, `test_watermark_r408` 14), all passed. Their first evidence lines collided in the ledger with the R488 records pushed meanwhile, so the same eight runs were repeated and recorded at `9a44a24c` (same engine code for these tests; main gained only `card_style.py` and `scenes/captions.py`, which are NOT on QA).
The code package of the live `v2_beat` and `v2_timeline` functions (LastModified 01:07:30 UTC) was downloaded and eleven files compared with main at `7ddeda78` (`qa_defects_r487.py`, `qa_defects_r464.py`, `qa_defects_r451.py`, `qa_defects_r449.py`, `stock.py`, `style_plan.py`, `beat_handler.py`, `timeline_handler.py`, `media_repair.py`, `engine/timeline.py`, `common/timeline.py`): identical in both functions.
Knobs (`plans_admin.py config show --stage qa`): `sourcing_v2_on`, `media_invariant_on`, `text_backdrops_on`, `flow_v2_on`, `text_contrast_on`, `maps_v2_on`, `visual_style_on`, `scene_i18n_on` all True.
Same test account, request and prompt as R448, R449, R457 and R464 (`target_minutes` 1.0, 16:9, 1080p, language en, `visual_style` auto, price quote token; no script). The prompt, word for word:
"The Apollo 11 mission in 1969: the Saturn V launch, the lunar module landing, the first steps on the Moon, and the return to Earth. Mention Neil Armstrong, Buzz Aldrin and Michael Collins."

| | R489 (this run) | R464 | R457 |
|---|---|---|---|
| Video id | `7dba6170-d18c-5f1f-95c8-8af4b30caebd` | `6ed8337e-b917-542f-9c91-3d03df3c269d` | `bd3c0885-5bcc-591d-af95-17297e15ca5f` |
| Spend (cost_usd + c_render + c_stt + c_vidup) | USD 0.1850 (0.149160 + 0.035850 + 0 + 0) | USD 0.1570 | USD 0.1460 |
| Wall time | 352 s | 311 s | 249 s |
| Planner | `planner: v3`, every stage once, no fallback | v3 | v3 |
| Scenes / length | 9 / 61 s (63.4 s file with the end card) | 9 / 61 s | 9 / 61 s |
| Scenes with a picture | 6 of 9: 5 single images, 1 gallery of two | 6 of 9 (one a repeat) | 5 of 9 |
| Sharp picture seconds | 41.0 s of 61 s | 40.7 s | 30.4 s |
| Different files shown sharp | 7, each once | 8; one of them twice | 6, each once |
| First picture | 0.0 s | 7.0 s | 7.7 s |
| Longest stretch without a picture | 7.7 s (`media_pacing: {longest_s: 7.7, at: bc2d472e, over: false}`; the closing number scene) | 9.1 s | 9.6 s |
| Picture beats planned / found / lost | 6 / 6 / 0 | 6 / 5 / 1 | 5 / 5 / 0 |
| Spares stored / shown | 3 in the plan (4 files downloaded) / 0 | 0 / 0 | n/a |

The spend is USD 0.028 above R464: the script stage cost more (`c_script` 0.1213) and the render used more (`c_render` 0.0359). Under the cap.

Review folder (not published): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/review_r487/media/` (`review_540p.mp4` 5.0 MB, `contact_a.jpg`, `contact_b.jpg`, the three worst stills, two good ones).
Raw run folder: `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/qa_r489_video/` (plan, timeline, candidate pools, stored pictures with the spares, 39 stills, the original file).

## The plan this time
1 launch picture with the number "34.5 MN" on it, 2 crew gallery, 3 lunar module picture, 4 Columbia picture, 5 quote "The Eagle has landed", 6 Moon walk picture, 7 diagram "Eagle's return to orbit", 8 splashdown picture with "July 24" on it, 9 number "8 days" (text over a blurred picture).
New against R464: the video opens on a picture; two numbers sit over pictures (the first time in five runs); the Moon walk has a picture of its own (the first time in three runs); no Kennedy beat was planned.

## Scorecard
| Line | Result | What the video and the trace show |
|---|---|---|
| One sharp use per file | PASS | Seven files, each sharp once. The crew gallery's second and third searches chose the same NASA file (`9556fe45`); it is shown once. Blurred backdrops reuse two pictures (quote: the Armstrong picture; closing number: the Moon walk picture), blurred only |
| Labels name only what the record says | PASS | Two straps in the whole video. "Lunar Module" + "Illustrative image" over a file whose record says "Technik Museum Speyer - Replica Apollo Lunar module 01" (the planner wrote "Lunar Module Eagle, Moon, July 1969": Eagle, Moon and the date were dropped). "Buzz Aldrin on the Moon" over a file whose record says "Buzz Aldrin Walking Surface Moon" (the planner's "1969" was dropped). No strap on the launch picture, the gallery, Columbia or the splashdown. No Saturn V over a crowd, no name on an unnamed man |
| Launch picture | PASS | Commons "Apollo 11 astronauts pose with their Saturn V rocket": the three men with the rocket on the pad behind them. Not a liftoff, and nothing on screen says it is; the voice says "three men sat atop a Saturn V" |
| Kennedy | NOT EXERCISED | No Kennedy beat in this plan; the voice does not name him. The refusal (`person: refused`) and the text scene were not seen live |
| Spare stored | PASS | `spare` in the trace: `att.spare 4`; beat trace `spare: {calls 2, n 1}` (gallery), `{calls 1, n 1}` (Columbia), `{calls 1, n 1}` (splashdown). Three spares in the plan, each with a record and `genuine`: "PATRICK AFB, Fla." (NASA), "Apollo 11 Command Module Columbia (NASM2016-04274)" (Smithsonian), "[Astronauts in Lifeboat After Apollo 11 Splashdown]" (NASA). Two of them beside second choices and one by a gallery: the widening of R487 works |
| Spare shown | NOT EXERCISED | First picture at 0.0 s and no stretch over 8 s, so the pacing repair had nothing to do. No spare is on screen |
| First picture by about 4 s | PASS | 0.0 s (the plan opens on a picture) |
| No stretch over 8 s | PASS | 7.7 s, the closing number scene; the 2.4 s end card follows it |
| A number over a spare sits low and readable | NOT EXERCISED for a spare; PASS for a number over a picture | "34.5 MN" and "July 24" both carry `word_at: low`. The first sits across the men's chests and belts, below every face; the second across the lower part of the raft, below the hoods. White with a shadow, readable in every still. Both fade in and out |
| A lost picture is a clean text scene | NOT EXERCISED | No picture was lost (6 planned, 6 found) |
| Gallery of different pictures | PASS, with a flaw | Two different pictures: Armstrong with Jack Reeder (1.9 s), the crew walking out in their suits (4.2 s). Three were planned; the third was the same file as the second and was dropped, and the gallery's spare was not used to fill the place. The voice names three men over two pictures (the second shows all three) |
| Notices | PASS | "Illustrative image" only on the museum replica. None on the genuine Apollo 11 pictures |
| Years and missions | PASS | Refused: `year:2006 vs 1969` (launch beat), `mission:apollo 15 vs 11` (six files, splashdown beat) |
| Credit line | PASS | "Photo: NASA (Public domain)", "Photo: Clemens Vasters (BY 2.0)", "Photo: Smithsonian (CC0)", "Photo: themet (CC0 1.0)". Short, readable in the 1280-pixel stills |
| Strips and blur | PASS, with a flaw | No strip, no blown-up strip. But the Moon walk file is 1024 x 687 (every other stored picture is 1600 or 1920 wide); filling a 1920-wide frame with a slow zoom it is visibly soft at full size (`worst2`). Fine at phone size |
| Density | PASS, aims met | 6 of 9 scenes, 41.0 s sharp, first picture 0.0 s, longest stretch 7.7 s (R464: 6 of 9 with a repeat, 40.7 s, 7.0 s, 9.1 s; R457: 5 of 9, 30.4 s, 7.7 s, 9.6 s). The gain is the opening and the stretch, not the count |

Other trace fields: `sync: {items 6, anchored 4, aligned_beats 9, early 0, late 0, mean_abs_delta 0.15, ok true}`; `media_contract: {checked 6, violations 0}`; `searches 77`; `review: {picked 2, picked_second 4}`; `group_last: {calls 3, n 7}`, `own_first: {calls 2}`.

## What every scene looks like (all 39 stills looked at)
| Scene | Time | On screen | Remarks |
|---|---|---|---|
| 1 | 0 to 10.1 s | Armstrong, Collins and Aldrin in shirts, the Saturn V on the pad behind; "34.5 MN" low | Genuine, fits the words. No strap |
| 2 | 10.1 to 16.2 s | Armstrong with an older man (black and white), then the suited crew walking out; chapter plate "Launch from Florida" | Two pictures, no label. The older man (Jack Reeder) is not named, nor is anyone |
| 3 | 16.2 to 23.0 s | A lunar module replica in a museum hall, a German wall text and a suited dummy in view; chapter plate, strap "Lunar Module", "Illustrative image" | Honest label, weak picture: the voice says "took Eagle down toward the Sea of Tranquility" over a museum hall |
| 4 | 23.0 to 27.5 s | Instrument panel of Columbia (Smithsonian) | Genuine Apollo 11 object, no label; the voice says "Collins orbited above in Columbia" |
| 5 | 27.5 to 32.7 s | Quote "The Eagle has landed." over a blurred picture | Readable |
| 6 | 32.7 to 39.9 s | Aldrin on the lunar surface by the lander's leg; strap "Buzz Aldrin on the Moon" | The Moon walk at last. Soft at full size (small file) |
| 7 | 39.9 to 47.0 s | Diagram, three steps: Lifted off, Lower half as launch pad, Rejoined Collins; chapter plate "Coming home" | Readable, steps arrive with the words |
| 8 | 47.0 to 53.3 s | Columbia in the water, the crew in the raft; "July 24" low | Genuine. The Pacific map inset of the plan is not on screen |
| 9 | 53.3 to 61.0 s | "Key number", 8 days, over a blurred picture | Counts up ("6 days" at 0.6 s), as before |
| End card | 61.0 to 63.4 s | "Made with VideoMK", videomk.com | Fine |

No text on a face. No bare card. Watermark on every frame.

## What the R487 fixes did live
* Labels from the record: proven. Both straps were cut down to what the record says; every other alt the planner wrote stayed off screen.
* No repeat: nothing tried to repeat (no lost picture, no long stretch). The same file chosen twice inside the gallery is shown once.
* Spares beside second choices and by a gallery: stored, for the first time (0 in R464). Shown: not needed.
* A lost picture as a whole-clause text scene: not seen.
* Kennedy by office and name: not seen.
* The reworded "also" line of the reviewer: it now names second pictures (three spares came from it or from unused second choices); the main choices were no worse than before (`picked 2, picked_second 4`).

## Flaws seen in this video (not fixed here)
1. The lunar module picture is a museum replica with a wall text and a dummy. Marked "Illustrative image", so it is honest, but it is the weakest picture of the video, and a genuine Apollo 11 picture existed in the pools of earlier runs.
2. The Moon walk file is small (1024 x 687) and soft on a 1080p frame. The size gate lets it through; a floor near the frame width, or a smaller zoom for small files, would help.
3. The gallery shows two pictures for three names; its spare could have taken the third place.
4. The closing number counts up through a wrong figure ("6 days"); known, by design (D6 of R464).
5. The Pacific inset planned for the splashdown scene is not on screen. Not looked into.

## Still unproven live
* A spare on screen and the new pacing repair; a number over a spare.
* A lost picture as a clean text scene; the last net against a repeat after a repair.
* The Kennedy rule (a person asked for by office and name).
* The strip and size gate and the scan comparison of R464: nothing triggered them again.
* Sound: not listened to, in any of the five runs. The trace says the words are in step (`sync.ok true`); nothing more is claimed. Music, voice quality and loudness are unjudged.
* One video is one plan. The plan differed from R464 (it opened on a picture and had no Kennedy beat), so part of the gain is the planner's choice, not the fixes.

No second video was made.
