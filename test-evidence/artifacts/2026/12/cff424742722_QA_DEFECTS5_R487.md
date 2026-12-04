# QA defects, fifth round: the defects of the R464 Apollo 11 video (labels, repeat, spares, the Moon walk)

Date 4 Dec 2026. Tracker row R487.
Spend of this work: USD 0.00. No model, speech, render, image or video call and no network request; no new video (the owner has not approved one). Everything is replayed from what the R464 run saved.
Source: `docs/QA_VERIFY_R464.md` (video `6ed8337e-b917-542f-9c91-3d03df3c269d`, verdict FAIL).
Knob: everything is behind `sourcing_v2_on` (ON on QA, OFF on prod). No new knob, no new AWS resource. With the knob off the search, the beat step, the timeline and every frame are what they were (a test pins it; the seven calm pins pass, each in its own process). Flow N7 is not touched. Nothing was deployed.
New module `backend/lambdas/engine/qa_defects_r487.py` (pure helpers, words only: no picture is looked at, no face is recognised) with thin hooks in `style_plan.py`, `stock.py`, `handlers/beat_handler.py`, `media_repair.py`, `timeline.py`, `qa_defects_r449.py`, `qa_defects_r464.py`.
Tests: `backend/tests/test_qa_defects_r487.py` (32). The file imports the new module, so none of it can run on the code before; its first test pins the live defects as saved.

## What the replay is
`backend/tests/fixtures/qa_r464/apollo_r464.json` (118 KB, no account data) holds the saved plan, the as-built timeline and the nine candidate pools of the live run. It is made by `python backend/scripts/qa_replay_r487.py --build <folder of the saved run>`.
`backend/scripts/qa_replay_r487.py` runs the real code on it (on top of the replays of R451 and R464): the timeline builder on the saved plan with the live word timings, and the real beat step fed from the saved pools.
The reviewer in the replay is a stand-in, not the model: it repeats the live choice with the live verdict (a second choice for the launch picture and the Kennedy picture, as the live trace says). With `also=True` it also names the next picture found for the same question, as the real reviewer may. So the replay proves what the code does around the reviewer, not what the model will choose.

## What was wrong and what changed
| # | Seen in the video | Cause | Fix | Where |
|---|---|---|---|---|
| 1 | "Saturn V launch" over a launch-day press crowd with no rocket | The label is the planner's alt. The record of the file (title "KENNEDY SPACE CENTER, FLA (KSC-69PC-401)", a caption about news people) never says "Saturn V" | A label names only what the photograph's own record names. Every naming word of the label (the capitalised names: "Saturn V", "Kennedy", "Eagle") must stand in the record: its title, its caption, its credit. "V" and "5" count as one number. When one does not: (1) the label without it, when a supported name is left ("Lunar Module Eagle" is "Lunar Module"); (2) else the other parts of what the planner wrote that the record supports, with the year only when the record says it ("Kennedy Space Center, 1969"); (3) else the record's own title as a label, without its id numbers; (4) else no label. A picture without any record is not judged | `qa_defects_r487.supported_label`, `record_label`; `style_plan.py` |
| 1 | "President Kennedy" over a man who appears to be Lyndon Johnson (an Unsplash file, "man in black suit standing on red and white flag") | The record names nobody; the old person check only looked at words like "president", and the title has the word "man" | The same rule: "Kennedy" is not in the record, nothing else is supported, the title names nothing: no name. The picture only illustrates, so the strap is the notice alone: "Illustrative image". And at the search: a second choice (a picture the reviewer itself called an illustration) for a beat that asks for a person by office and name ("President Kennedy", "Queen Victoria") must name that person in its record, or it is not used: the beat is a text scene (`person: refused` in the trace). An exact pick is not touched | `supported_label`, `missing_person`; `style_plan.py`, `stock.scout_waterfall` |
| 2 | The lunar module photograph sharp in scenes 5 and 7 | The pacing repair of R449 reuses a picture another scene shows when a stretch over 10 s holds a title scene | No repair shows a found picture twice. (a) The reuse of R449 is switched off (`qa_defects_r449.REUSE = False`); only spare pictures repair a stretch. (b) The older repair of R424 that let a lost picture show the neighbour's picture again ("merge") is off with the knob; the person's own photo may still run on. (c) A last net after all repairs: when a found file, or another scan of it, is sharp in two scenes, one keeps it and the other image scenes become text scenes. A picture chosen in the editor is never touched (it stays, even twice), nor the person's own photos | `qa_defects_r449.repair_pacing`, `media_repair.repair_one`, `qa_defects_r487.no_repeat`; `timeline.py` |
| 3 | No spare was stored: the opening stayed text, the Moon walk fell to the repeat | A spare was kept only beside an exact pick, and four of the five pictures were second choices; a gallery kept none | A spare may now be stored beside a second choice and by a gallery (one per gallery). Sources, all of them pictures the reviewer looked at: what it names in "also", and the second choices it took in other groups that were not used. Gates: the mission and year guard, a record of its own (its label can only come from there), the strip and size gate and the scan signature at download, and, beside a second choice, only a genuine picture of the video's own subject (its record names the mission). The reviewer's "also" line now asks for pictures "fitting this moment as well as your choice does", so it can answer beside a second choice too. The pacing repair picks a genuine spare before one that only illustrates, then the one whose record shares most words with the beat, then the nearest. A number over a spare always sits in the lower band | `qa_defects_r487.spare_candidates`, `spare_rank`; `stock.py`, `beat_handler.py`, `qa_defects_r464.repair_pacing` |
| 4 | The Moon walk without a picture showed the lunar module again under "Then Armstrong became the first human to walk…" | See 2; and the text of a lost picture was the first eight words with an ellipsis | Without a spare the scene is a text scene: a whole clause without the joining word ("Armstrong became the first human to walk on the Moon") over a blurred backdrop that is not the picture before it. No label, no notice | `qa_defects_r487.card_line`; `media_repair.py` |

## Before and after, from the replay (`python backend/scripts/qa_replay_r487.py`)
| | Live R464 | Saved plan, this timeline (the pictures the live run chose; no spare in it) | Saved pools, this beat step and timeline, reviewer as live | The same, reviewer also names a second picture |
|---|---|---|---|---|
| Scenes with a picture | 6 of 9 (one is the repeat) | 5 of 9 | 4 of 9 | 7 of 9 |
| Sharp picture seconds | 40.8 s | 34.9 s | 28.6 s | 50.6 s |
| Different files / a file sharp twice | 8 / the lunar module twice | 8 / none | 7 / none | 10 / none |
| First picture | 7.0 s | 7.0 s | 7.0 s | 0.0 s |
| Longest stretch without a picture | 9.1 s | 10.0 s | 10.0 s | 6.2 s |
| Launch strap | Saturn V launch | Kennedy Space Center, 1969 | Kennedy Space Center, 1969 | Kennedy Space Center, 1969 |
| Lunar module strap | Lunar Module Eagle | Lunar Module | Lunar Module | Lunar Module |
| Moon walk scene | the lunar module again, "Then Armstrong became the first human to walk…", "Illustrative image" | text: "Armstrong became the first human to walk on the Moon" | the same text scene | a spare of the last gallery, labelled by its own title "Apollo 11 Command module Columbia" |
| Kennedy scene | the other man, "President Kennedy", "Illustrative image" | the same picture (a saved plan cannot refuse a picture it holds), strap "Illustrative image" alone | picture refused (`person: refused`); text: "Kennedy's promise of a Moon landing by decade's end was kept" | the same text scene |
| Opening | number over a blurred picture | the same | the same | "650 million" low over a spare of the lunar module beat (the Earth over the lunar horizon) |
| Second number scene (9.1 s) | number over a blurred picture | the same | the same | "34.5 MN" low over a spare of the launch beat |
| Spares stored / shown | 0 / 0 | 0 / 0 | 0 / 0 | 4 / 3 |

Reading it honestly:
* The aims (first picture by about 4 s, no stretch over 8 s, no repeat, more picture scenes) are met only in the last column, and that column depends on the real reviewer naming second pictures. The stand-in's are invented. The live R464 reviewer was already asked for "also" and nothing was stored; whether it named pictures that the old rule threw away is not in the saved run.
* Without a spare the video has FEWER pictures than the live one: the repeat is gone (5 instead of 6 scenes) and, with a fresh search, the Kennedy picture too (4). The longest stretch is then the quote and the Moon walk text scene together, 10.02 s: a hair over the 10 s limit of R440, and the trace says `over: true`. That is the price of the rule "never a repeat".
* The spare shown on the Moon walk is a museum photograph of the command module. It is a genuine Apollo 11 picture and its label says what it is, but it is not the Moon walk. The replay cannot do better: the reviewer turned down everything the search offered for that beat.

## Stills (`docs/qa_defects5_r487/`, made by `backend/scripts/qa_defects_stills_r487.py`)
"Before" is a frame of the saved live video; "after" is this code's timeline of the saved plan drawn by the engine's renderer with the files the live run stored. A spare nobody downloaded is a grey card that says so.
| | Before | After |
|---|---|---|
| Launch label | `launch_before_live.jpg` | `launch_after_saved_plan.jpg` |
| Lunar module label | `lunar_module_before_live.jpg` | `lunar_module_after_saved_plan.jpg` |
| Moon walk | `moon_walk_before_live.jpg` (the repeat) | `moon_walk_after_saved_plan.jpg` (text scene), `moon_walk_after_spare_placeholder.jpg` |
| Kennedy | `kennedy_before_live.jpg` | `kennedy_after_saved_plan.jpg` (the notice alone; a fresh search refuses the picture) |
| Opening | `opening_before_live.jpg` | `opening_after_spare_placeholder.jpg` |

## Changed behaviour of older rounds (their tests were brought to it)
* R449: a stretch over 10 s is no longer repaired with a picture another scene shows. On the R448 plan two beats stay text scenes and the longest stretch is 14.7 s (`over: true`). The old code is still there behind `REUSE`.
* Labels of the older fixtures: "Lunar module Eagle" is "Lunar module" (the record says "Lunar Module"), "Columbia splashdown" over the lifeboat photograph is "Astronauts in Lifeboat After Apollo 11 Splashdown" (its own title), "Buzz Aldrin, Tranquility Base, 1969" is "Buzz Aldrin", an illustrative splashdown picture whose record does not name Columbia carries the notice alone.
* R464: a gallery shot may bring a spare (the gallery keeps the first); the opening takes a genuine spare before one that only illustrates; a number over a spare is always low.

## Honest limits
* The label rule is strict and by words. A correct label is lost when the record does not carry the word ("Eagle" for the lunar module of Apollo 11, a first name the title leaves out). What replaces it is always something the record says, or nothing.
* It reads the first 120 characters of the title and the first 240 of the caption (what the plan keeps). A name that stands later in a long caption counts as missing.
* The names of a label are its capitalised words; a label written all in small letters, or in a script without capitals, is not checked. Kind-of-thing words (astronaut, crew, president) stay with the person-word check of R464.
* The Kennedy picture: on a saved plan the picture stays and only the name goes. The voice still says "Kennedy" over another man with a small "Illustrative image". Only a fresh search refuses it, and only because the beat asks by office and name; "John Kennedy" without the office would not be caught.
* A picture that shows something else than its record says cannot be caught by words.
* One phrase of the reviewer's instructions changed (the "also" line). It can shift what the reviewer names; the verdict fields are read as before. Unproven until a live run.
* A spare is not a picture chosen for the beat it is shown on. It is labelled by its own title or not at all, and says "Illustrative image" unless its record names the video's mission.
* A spare costs one more download per picture beat or gallery, no model call.
* Without spares, pacing is worse than before this round (see the table). The choice between a long text stretch and a marked repeat is now always the text stretch.
