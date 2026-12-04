# QA defects, seventh round: the defects of the two R510 videos (the cut-out on the owner's clip, the Silk Road)

Date 4 Dec 2026. Tracker row R512.
Spend of this work: USD 0.00. No model, speech, render, image or video call, no network request, no new video, no deploy, no mobile build. Everything is replayed from what the R510 run saved.
Source: `docs/QA_VERIFY_R510.md` (A `73f73cdb` cut-out v2, B `85cce69e` Silk Road; the owner said both look great and asked for the fixes).
Knobs: the picture rules behind `sourcing_v2_on` (ON on QA, OFF on prod); no new knob, no new AWS resource. The watermark zones and the side of a split are plain fixes (they change nothing for a video that is
not a split recording, and nothing for a split with the panel on the left). Nothing was deployed.
New module: `backend/lambdas/engine/qa_defects_r512.py` (words and the records' own fields only: no picture is looked at, no face is recognised). Thin hooks in `timeline.py`, `stock.py`, `style_plan.py`,
`qa_defects_r492.py`, `watermark_spec.py`, `recording_render.py`, `common/edit_split.py`, `common/intake.py`.
Replay: `backend/scripts/qa_replay_r512.py` on `backend/tests/fixtures/qa_r510/silkroad_r510.json` (93 KB, the saved plan, the as-built timeline and the seven candidate pools of B; no account data), on top of the
R492 replay. The reviewer in the replay is a stand-in that repeats the live choice; what is proven is what the CODE does around it.
Tests: `backend/tests/test_qa_defects_r512.py` (20). The file imports the new module, so none of it runs on the code before; its first test pins the live defects as saved.

## What was wrong and what changed
| # | Seen | Cause | Fix | Where |
|---|---|---|---|---|
| 1 | B: the gallery's Parthian shot is an Unsplash "brown concrete building near green trees under blue sky during daytime" under "the Parthian Empire" | The R492 people/name check covered spares only; a gallery shot was never asked to show what its question names | Every gallery shot found by search must have a record (title, entity, caption) that names a name of its question ("Nisa", "Parthian"), the video's own title names aside. It fails only when its record names none of them AND names nothing else at all (a stock description); a record that names something else ("Apollo 11 Recovery Area" for "Apollo capsule Pacific splashdown", "The Apollo 11 Prime Crew" for Neil Armstrong) is left to the reviewer and the earlier rounds (so the Apollo results of R464/R487 are unchanged). A failing shot goes and the gallery is marked `cut`: R492's short-gallery rule then labels what is left, now also when ONE shot is left (one labelled picture), or makes it a text scene | `shot_unnamed`, `check_shots`; `timeline.py`; `qa_defects_r492.short_galleries` |
| 2 | B: the opening strap is the photograph's own description, "Intricate gold embroidery with waves and floral motifs" | R492 removed descriptions as clip straps only; for a photograph the R487 swap put the record's title in, and its capital "Intricate" counted as a name | A picture's strap that is (mostly) its record's description sentence (3 words or more, no proper name, at least 60 % of its words the record's own) is no strap; a picture that only illustrates keeps the notice alone. "Dhow in Indian Ocean", "Chinese junk", "Colosseum", "City walls, Xi'an", "Hagia Sophia Istanbul" stay | `is_description`; `style_plan.py` |
| 3 | B: the Great Wall ("Great Wall of China July 2006", the Ming wall) under "Han China" | R490's refusal of every Great Wall picture was the MODEL reviewer's, not a rule. No rule compares eras: `qa_defects_r440.mismatch` reads missions, ships, events and photograph years against the years a beat names (this beat names none), and `label_conflict` (R440 D7) only guards a label. The record names no dynasty, the question names Han, so nothing deterministic could fire; this time the reviewer took it (question "Han dynasty Great Wall ruins" vs R490's "Great Wall of China Han") | An era rule. A beat "names an ancient era" when the periods, centuries or BCE years it names end before 1500 (a gallery shot: its own question first; a line naming Han, the Parthians and Byzantium ends in 1453). A record of a LATER era is refused: one that names a later dynasty or century ("Ming", "16th century"), or a standing monument whose visible form is later (the Great Wall: 1368) unless the record names the beat's own period (a Han section names Han). Refused before the reviewer in the search (`record: refused`, never shown, never stored), in the timeline for a stored gallery shot, and as a blurred backdrop | `era_clash`, `era_end`, `STANDING`; `stock.scout_waterfall`, `check_shots`, `qa_defects_r492.backdrop_fits` |
| 4 | B: "Dhow in Indian Ocean", a modern motor cargo dhow, under "Arab dhows and Austronesian ships sailed sea routes too" | Its record says nothing of its era; the beat names no era | For a vessel (dhow, junk, ship, boat ...) under a beat that names an ancient era: a record that says motor, diesel, engine, steam, modern, container, the 20th or 21st century, or a year from 1900 on is refused (the age of sail, the 1880 Lai Afong boats, stays). A vessel whose record says nothing of its era stays, marked illustrative. The live beat names NO era, so its picture stays as it was (it was already marked illustrative): this rule does not change the live video | `era_clash` (vessel part), `vessel_illustrative`, `check_shots` |
| 5 | A: the VideoMK mark (auto, bottom right) over the cut-out person and the end of the caption chip, panel on the right | The mark's placement knows the frame's caption box and credit line only, not the split panel | A split recording's timeline writes the panel (with the caption chip on it, or the caption line under it) and the headline as `zones` into its watermark entry (server-written, lenient parse only: the API still refuses the key). The placement keeps clear of them (with the usual 10-unit gap) in place of the credit line, which a recording does not have. Panel right: the mark goes top right, full size, (1601, 38)-(1882, 104) in 1080p units, over the empty black above the panel. Panel left: the mark is exactly where it was (tested with and without captions) | `watermark_spec.split_zones`, `clean_zones`, `layout`; `timeline.plan_watermark` (`split_geo`); `recording_render.build_timeline` |
| 6 | A: a real hand kept by the v2 mask floats beside the person, cut straight | See below: decided NOT to change the mask | none | none |
| 7 | A: "Show what I say next to me" read as split_left (owner, 14d44198) and split_right (R510 A) | The request check model chooses the side; the reading's rule says "split when no side is said", but nothing held the model to it | A deterministic default after the reading: when the words name no side (left / right in en, es, fr, de, it, pt; "all right", "right now", "looks right", "left over" are no side), a split is the layout's default side, split_left. With a side word the model's side stands (it knows which of the two goes where). Not a model change; the reading's text is unchanged (it already says it, and its size guard leaves 10 characters) | `edit_split.names_side`, `settle_side`; `intake.check` |

## 6: the hand at the edge, measured, and why no rule
The real v2 mask path (`matting.alpha_video`, the multiclass model, run locally on the owner's clip from 2.0 to 4.5 s; every 6th frame's confidence before the clean-up saved in the scratchpad):
* The hand is NOT cut by the panel edge. The source is a phone recording of a TV; the person's picture on the TV spans x 23 to 247 of the mask's 256 (y 14 to 141 of 144). The hand is cut by the TV picture's
  left edge, about 9 % inside the frame; in the panel that looks like a cut in mid-air. No region in any sampled frame touches the frame border, so the rule as proposed (a second region that touches the
  panel edge) would fire on 0 frames.
* It is the subject's own hand (and in 3.3 to 4.0 s both hands), separate from the body in 15 of 25 sampled frames (11 % to 22 % of the person's area) and joined to the body through the arm, or not
  seen at all, in the other 10 (2.2, 2.7, 2.8, 3.2 s; from 4.1 s on both arms join). A per-frame rule that drops a separate region cut by a straight inner edge would make the hands blink on and off several times a second, which is worse
  than a hand cut by the TV's edge.
* So: no mask change. R491's rules stay as they are (small islands go, a second big region stays, a second person is kept). What a fix would need: a region tracked across frames (drop it only when it never
  joins the person within about half a second; the chunk can buffer frames for that) or a soft fade of the alpha along a straight inner picture edge; both need a look on real clips before they ship.

## Before and after (replay of the saved run: `python backend/scripts/qa_replay_r512.py`)
| | Live R510 | Saved plan, this timeline | Saved pools, this beat step and timeline (reviewer as live) |
|---|---|---|---|
| Scenes with a picture | 5 of 9 | 5 of 9 | 5 of 9 |
| Sharp picture seconds | 33.1 s | 33.1 s | 33.1 s |
| First picture / longest stretch without one | 0.0 s / 8.1 s | 0.0 s / 8.1 s | 0.0 s / 8.1 s |
| The empires scene | gallery of 3: Great Wall (Ming) for Han, a generic ruin for the Parthians, Hagia Sophia; no labels, notice only | one picture, Hagia Sophia, labelled "Hagia Sophia Istanbul" (`shots_refused`: the wall `era:great wall after 220`, the ruin `unnamed:nisa parthian`) | the same; the wall never reaches the reviewer (`record: refused`), the ruin goes in the timeline |
| Opening strap | "Intricate gold embroidery with waves and floral motifs / Illustrative image" | "Illustrative image" | the same |
| Other straps | "Dhow in Indian Ocean / Illustrative image", "Chinese junk / Illustrative image" | unchanged | unchanged |
| Backdrop of scene 2 ("114 BCE ... Han China") | the Great Wall picture, blurred | the camel caravan clip, blurred | the same |
| Era refusals in the seven saved pools | none | only the two Great Wall pictures of the Han shot's pool | the same |
| Sync report | 20 items, 8 anchored, ok | unchanged | unchanged |
The R492 replay of the R490 run prints exactly what it printed before (compared line by line); the Apollo replays of R464 and R487 keep the numbers their tests pin.

Cut-out video A (its saved geometry and watermark option):
| | Live R510 | This code |
|---|---|---|
| Watermark, panel right | bottom right (1618, 993)-(1898, 1058): on the panel, over the person and the caption chip | top right (1601, 38)-(1882, 104): clear of the panel, the chip and the headline |
| Watermark, panel left | bottom right (1618, 993)-(1898, 1058) | the same, unchanged |
| Side for "Show what I say next to me" | split_left once, split_right once | split_left both times (both saved readings) |

## Stills (`docs/qa_defects7_r512/`, made by `backend/scripts/qa_defects_stills_r512.py`; no face of anyone)
"Before" of B are the live frames already in `docs/qa_verify_r510/`. "After" is this code's timeline of the saved plan drawn by the engine's renderer with the files the live run stored.
| | Before | After |
|---|---|---|
| Opening strap | `qa_verify_r510/silkroad_opening_strap_is_description.jpg` | `opening_strap_after_saved_plan.jpg` (the notice alone) |
| Empires scene | `qa_verify_r510/silkroad_gallery_great_wall_for_han.jpg`, `qa_verify_r510/silkroad_gallery_parthian_generic_ruin.jpg` | `empires_one_labelled_picture_after_saved_plan.jpg` |
| Watermark on a split recording, panel right (a schematic: the person is a plain grey shape) | `watermark_split_right_before.jpg` | `watermark_split_right_after.jpg` |

## Tests and pins
`test_qa_defects_r512.py` 20 passed. The seven calm pins (`test_calm_golden_r341`, `_text_scenes_r424`, `_sketchboard_r434`, `test_maps_calm_golden_r425`, `test_calm_golden_flow_r431`,
`test_calm_golden_text_over_picture_r432`) and `test_watermark_r408` pass, each in its own process; NO pin changed (the R408 golden rects and stills are for a video without zones, which is every video but a
split recording). The R449, R451, R464, R487, R492 and R491 test files pass; no older test was edited.

## Honest limits
* All by words. A record that names the right thing over a picture of something else is not caught; a picture whose record names nothing is now refused as a gallery shot for a named people, also when it
  happens to show the right thing.
* The name check runs in the timeline, not before the reviewer: a fresh run does not get a second chance at the Nisa pool's better candidate ("Parthian ivory rhytons from Old Nisa") when the reviewer picks
  the generic ruin; the shot is dropped instead. The era check does run before the reviewer.
* The standing-monument table has one entry (the Great Wall). The Xi'an city wall (also Ming) is not in it: R490/R492 kept it, marked illustrative, under "114 BCE".
* The vessel rule did not change this video: its beat names no era. Whether the dhow picture is modern is not in its record.
* The empires scene now shows one of three empires, labelled; the voice still names three. The planner asked for pictures no stock source holds for Han and the Parthians.
* The watermark move is computed and drawn offline; the final stage was not run on a real split video. The side default holds only when the reading is a split: a reading of `full` for "next to me" is not
  changed here.
* Item 6 is not fixed.

## What a live check would prove (for the lead to ask the owner)
One split cut-out video from the owner's clip with "next to me" (expected: panel LEFT, mark bottom right as before) is the cheap one, about USD 0.08; one with the words "my video on the right" (panel right,
mark top right) proves the move, about USD 0.08. A Silk Road video proves item 1 to 3 only if its planner again asks for a Han wall and a Parthian site (one plan, about USD 0.16, may not exercise them).
