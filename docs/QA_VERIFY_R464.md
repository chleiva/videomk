# R464 verification: one Apollo 11 video after the fourth-round fixes (D1 to D5)

Date 4 Dec 2026. Tracker row R486 (the brief called this work R464; the files keep that name).
QA stage only (account 552357225438, eu-west-1). One video, as approved by the owner through the lead (expected USD 0.15 to 0.20, cap USD 0.30). No retry, no second video, prod not touched.
Verdict: FAIL. Three labels sit on pictures that do not show what they say, and one file is shown sharp twice. The fixes that had something to act on worked; the pacing fix (spare pictures) never fired.

## What QA was running
Stack `videomk-qa` deployed from main at `42dabc9b` with `/tmp/deploy_qa_commit.sh` (UPDATE_COMPLETE 2026-12-04 00:12:16 UTC; it ran `67e4d3a9` before). No other cdk or deploy process was running.
The code package of the live `v2_beat` and `v2_timeline` functions was downloaded and seven files compared with main (`qa_defects_r464.py`, `stock.py`, `style_plan.py`, `beat_handler.py`, `timeline_handler.py`, `qa_defects_r451.py`, `qa_defects_r449.py`): identical.
Knobs: `sourcing_v2_on`, `media_invariant_on`, `text_backdrops_on`, `flow_v2_on`, `text_contrast_on`, `visual_style_on`, `scene_i18n_on` all True.
Same test account, request and prompt as R448, R449 and R457 (`target_minutes` 1.0, 16:9, 1080p, language en, `visual_style` auto, price quote token; no script). The prompt, word for word:
"The Apollo 11 mission in 1969: the Saturn V launch, the lunar module landing, the first steps on the Moon, and the return to Earth. Mention Neil Armstrong, Buzz Aldrin and Michael Collins."

| | R464 (this run) | R457 |
|---|---|---|
| Video id | `6ed8337e-b917-542f-9c91-3d03df3c269d` | `bd3c0885-5bcc-591d-af95-17297e15ca5f` |
| Spend (cost_usd + c_render + c_stt + c_vidup) | USD 0.1570 (0.127117 + 0.029886 + 0 + 0) | USD 0.1460 |
| Wall time | 311 s | 249 s |
| Planner | `planner: v3`, every stage once (`s1r` ran once) | v3 |
| Scenes / length | 9 / 61 s (63.4 s file with the end card) | 9 / 61 s |
| Scenes with a picture | 6 of 9: 4 single images (one of them a repeat), 2 galleries | 5 of 9 |
| Sharp picture seconds | 40.7 s of 61 s | 30.4 s |
| Different files shown sharp | 8; one of them twice | 6, each once |
| First picture | 7.0 s | 7.7 s |
| Longest stretch without a picture | 9.1 s (`media_pacing: {longest_s: 9.1, at: bb229073, repaired: [a8efe906], before_s: 10.0}`) | 9.6 s |
| Picture beats planned / found / lost | 6 / 5 / 1 | 5 / 5 / 0 |

Review folder (not published): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/review_r464/media/` (`review_540p.mp4` 4.3 MB, `contact_a.jpg`, `contact_b.jpg`, the three worst stills).

## The plan this time
1 number "650 million" (text over a blurred picture), 2 launch picture, 3 number "34.5 MN" (text over a blurred picture), 4 crew gallery, 5 lunar module picture, 6 quote "The Eagle has landed", 7 Moon walk picture (none found), 8 gallery of Columbia and the splashdown, 9 Kennedy picture.
New against R457: a Kennedy picture beat was planned and a picture was found (first time in four runs); two number scenes, both over blurred backdrops, so the number-over-a-picture fixes again had nothing to act on.

## Scorecard
| Line | Result | What the video and the trace show |
|---|---|---|
| One sharp use per file | FAIL | The lunar module photograph (`85fc8e55`) is sharp in scene 5 (30.2 to 37.2 s) and again in scene 7 (41.3 to 47.2 s). Scene 7 is the Moon walk: every picture was turned down (`review: rejected_all`, 6 reviews, 38 candidates), the stretch without a picture was 10.0 s, and the old repair of R449 put the nearest picture there, marked "Illustrative image". No spare existed, so the new repair had nothing to offer. This is the limit `docs/QA_DEFECTS4_R464.md` names |
| Gallery of three different pictures | PASS, with a flaw | Three files, three photographs, none twice: Armstrong with Jack Reeder; two astronauts in jet cockpits ("PATRICK AFB, Fla."); the official crew portrait for Collins. `group_last: {calls 3, n 7}`, `own_first: {calls 2}`, the portrait came `via: group`, as built. Not three single portraits: the second shows two men, the third all three |
| Two scans of one picture | NOT EXERCISED | Every stored picture carries a signature; no two matched (no `media_dedupe`). Nothing chose a second scan this time |
| Launch label matches the photograph | FAIL | Scene 2: Commons "KENNEDY SPACE CENTER, FLA (KSC-69PC-401)", a crowd of press people on launch day; no rocket to be seen. The strap says "Saturn V launch", the voice "a Saturn V rose". The file's caption says the people "prepare for ... the liftoff of Apollo 11", so the launch-word check of R453 lets it pass |
| Notices | PASS | "Illustrative image" only on the repeated picture and on the Kennedy picture (an Unsplash file). None on the genuine Apollo 11 pictures (`kind: same_mission` on launch, crew gallery, second gallery) |
| Years | PASS | One refusal, `year:1992 vs 1969` (a 1992 photograph). No year read from an id |
| Number off faces, strap on scene 1 | NOT EXERCISED | Both number scenes are text over a blurred backdrop. Fourth run in a row without a number over a picture |
| Kennedy | FAIL | Planned and found, but the picture (Unsplash, NOAA, "man in black suit standing on red and white flag") shows a man at the presidential lectern who appears to be Lyndon Johnson, not Kennedy; its record names nobody. The strap says "President Kennedy" with a small "Illustrative image". A name on the wrong man |
| Density | BETTER, aims not met | 6 of 9 scenes, 40.7 s sharp (R457: 5, 30.4 s). First picture at 7.0 s (aim 4 s), longest stretch 9.1 s (aim 8 s). One of the six is the repeat |
| Strips and blur | PASS | No strip, no blown-up picture. Smallest stored picture 1920 x 1198. The panorama was not offered this time (no `shape` note in the trace), so the gate itself is not proven live |
| Credit line | PASS | "Photo: NASA Kennedy Space Center (Public domain)", "Photo: NASA (Public domain)", "Photo: Project Apollo Archive (Public domain)", "Photo: Smithsonian (CC0)" (the source says "Smithsonian Institution/Eric Long"), "Photo: NOAA / Unsplash". Short, readable in the 1280-pixel stills |
| Labels | FAIL | Lunar module: "Lunar Module Eagle" is there (the D3 fix). But "Saturn V launch" over a crowd, "President Kennedy" over another man, and on the repeat "Then Armstrong became the first human to walk…" over the lunar module in a hall. The two galleries carry no label (as before) |

Other trace fields: `sync: {items 7, anchored 3, early 0, late 0, ok true}`; `media_contract: {checked 6, violations 1, backdropped 1}`; `searches 82`; `review: {picked 1, picked_second 4, rejected_all 1}`.

## What every scene looks like (all 42 stills looked at)
| Scene | Time | On screen | Remarks |
|---|---|---|---|
| 1 | 0 to 7.0 s | "Key number", 650 million, over a dark blurred picture | Readable. Counts up ("538 million" at 0.6 s), as before |
| 2 | 7.0 to 13.4 s | Press crowd by the water, chapter plate "Liftoff from Florida", strap "Saturn V launch", Florida inset | Genuine launch-day picture, wrong label |
| 3 | 13.4 to 22.5 s | "Key number", 34.5 MN, over the blurred lunar module picture | Readable. 9.1 s of text; counts up ("29.2 MN" at 0.6 s) |
| 4 | 22.5 to 30.2 s | Armstrong and an older man (black and white); two astronauts in jets; the crew portrait | Three pictures, no label. The voice names one man per picture; the second and third show more than one |
| 5 | 30.2 to 37.2 s | Lunar module in the assembly hall, chapter plate, strap "Lunar Module Eagle" | Label present |
| 6 | 37.2 to 41.3 s | Quote "The Eagle has landed." over a blurred picture | Readable |
| 7 | 41.3 to 47.2 s | The same lunar module picture, strap "Then Armstrong became the first human to walk…", "Illustrative image" | The central moment again has no picture of its own |
| 8 | 47.2 to 54.8 s | Columbia as a museum piece on black (6 s), then the recovery raft (1.5 s), chapter plate, Pacific inset | Both genuine. The museum picture is modern; the raft picture is short |
| 9 | 54.8 to 61.0 s | A man at the presidential lectern under bunting, strap "President Kennedy", "Illustrative image" | Appears to be the wrong president |
| End card | 61.0 to 63.4 s | "Made with VideoMK", videomk.com | Fine |

No text on a face. No bare card. Watermark on every frame.

## What the fixes did live
* D1 size and strip gate: nothing to refuse this time (not proven live). The person-word label check did not come up.
* D2: the group portrait waited (`group_last`) and came only for the shot that found nothing else; three different pictures. The scan comparison ran and matched nothing.
* D3: the lunar module has its label. Proven.
* D4: short credits everywhere. Proven.
* D5: no spare was stored for any beat, so the opening stayed a text scene and the Moon walk fell to the old repeat. Why: a spare is kept only when the beat's own picture is an exact pick, and four of the five found pictures were second choices (`picked_second`, `same_mission`); the one exact pick (lunar module, one review) named no second picture, or none that passed. The design is too narrow: it should also keep what the reviewer names beside a genuine second choice. Not changed after the video.

## New defects seen in this video (not fixed here)
1. "Saturn V launch" over a press crowd. A label that names a thing (a rocket) should need the photograph's record to name that thing as the subject, not only the event.
2. "President Kennedy" over a picture whose record names no one. A label that names a person should need the record to name that person, or fall back to the notice alone. `people_label` covers person-words (astronaut, president) but not proper names, and it asks for six words of record.
3. The Moon walk has no picture for the second run in a row once the bad one is refused: the reviewer turns down everything the search offers for "astronaut on the lunar surface". This is a search problem (the best-known pictures of the mission are not reached), not a gate problem.
4. The old repair repeats a picture when a spare is missing; it should prefer a text scene, or the spare rule must be widened (see D5 above).
5. Gallery shots for one person still show two or three people.
6. Both number scenes count up through a wrong figure (design; see D6 in the fix document).

## Still unproven live
* The strip and size gate, the scan comparison, the person-word label check: nothing triggered them.
* Spare pictures and the new pacing repair: never fired.
* A number over a picture (notice and placement, R453 N2 and N3): fourth run without one.
* Sound: not listened to. The trace says the words are in step (`sync.ok true`); nothing more is claimed.

No second video was made.
