# QA defects, third round: the visible defects of the R449 Apollo 11 video (N1 to N6)

Date 3 Dec 2026. Tracker row R453 (the brief named this work R451; that tracker number was taken on main by the video creation guide, so the row is R453 and the files keep the briefed names).
Spend of this work: USD 0.00. No model, speech, render or video call, no QA video, no network request of any kind: everything is replayed from what the R449 run saved.
Source: `docs/QA_VERIFY_R449.md` (video `173d98c2-880c-57e8-b117-f58518e20dc7`, findings N1 to N8).
Knobs: everything is behind `sourcing_v2_on` (the notice words also read `scene_i18n_on`). No new knob, no new AWS resource. With `sourcing_v2_on` off the timeline, the beat step and every frame are what they were (tests pin it; the six calm pins pass, each in its own process).
New module `backend/lambdas/engine/qa_defects_r451.py` (pure helpers). Tests: `backend/tests/test_qa_defects_r451.py` (65). On the code of R449 27 of them fail, each for the defect it names; here all pass.

## What the replay is
`backend/tests/fixtures/qa_r449/apollo_r449.json` holds the saved plan, the as-built timeline and the eight candidate pools the live searches stored (trimmed to the fields the code reads; 101 KB; no account data).
`backend/scripts/qa_replay_r451.py` runs the real code on it:
* the timeline builder on the saved plan, with the live word timings. On the code of R449 this reproduces the live timeline scene for scene (checked before any change);
* the real beat step (`make_photo`, `make_gallery`, the sourcing waterfall, the guard), fed from the saved pools instead of the web.

The reviewer in the replay is a stand-in, not the model: it takes the picture the live reviewer took for each beat, with the live verdict (exact or only an illustration), and for a gallery shot the first picture whose title names the shot's person. So the replay proves what the code does around the reviewer, not what the model will choose.
One caption is not from the pools: the pools do not keep captions, so the caption of `Saturn V 9.jpg` in the fixture is the one the R449 verifier read on Commons and quoted in `docs/QA_VERIFY_R449.md` (marked in the fixture).

## What was wrong and what changed
| # | Seen in the video | Cause found in the saved data | Fix | Where |
|---|---|---|---|---|
| N1 | The crew portrait 4 times sharp (opening scene and all 3 gallery shots), 14.5 s of the first 20.3 s, then blurred behind the quote | (1) Every beat stores its own copy of a file (`img_<beat>_<hash>.jpg`), so nothing saw that four keys were one file. (2) The mission's group picture led the first group of every gallery shot, and the reviewer took it three times. (3) The backdrop rule counted keys, and allowed a blur two scenes after the sharp use | One sharp use per FILE in a video: a file is known by the content hash at the end of its key. The timeline removes the repeats: a gallery with two other pictures gives its copy up first, else an exact picture keeps the file before an illustration, the earlier use on a tie. A beat that loses its copy becomes a calm text scene over a backdrop, never a neighbour's picture (`no_repeat`). A picture a person chose in the editor is never removed. A gallery drops a file it holds twice at the beat step. A gallery shot looks first at the pictures whose title names its own subject (`own_first`). A file is never the blurred backdrop of the two scenes after its sharp use, and uses are counted per file | `qa_defects_r451.dedupe_infos`, `dedupe_shots`, `names_subject`; `timeline.py`; `media_repair.py`; `beat_handler.py`; `stock.py`; `backdrop_plan.py` |
| N2 | No "Illustrative image" on scene 1 (`pic_kind: illustrative`, no overlay) | A picture scene with a big number gets no lower third, so the notice had nowhere to go | Such a scene gets the notice alone: a slim strap in the type of a lower third's second line, bottom left like every lower third. The words come from `scene_i18n` when its knob is on (nine languages; nl, pl, fi are new), else the six of R440 | `style_plan.py`, `overlays.py` (`sm`), `scene_i18n.py` |
| N3 | "650 million" across Michael Collins's face for about 6 s | The number goes to the calmest band of the picture (R432). On this portrait that was the top band, where a face is | No face detector (project rule). When the picture's own title or caption, or the scene's query and alt, says people (crew, portrait, astronauts, president, family ...), the timeline writes `word_at: low` and the number is drawn in the lower band of the safe box. It clears the small notice sideways (at most 12 percent of the width), other pinned rectangles by moving up, and never above a floor below the centre. Other pictures keep the R432 rule | `qa_defects_r451.people_picture`, `timeline.py`, `text_contrast.low_place`, `scenes/viz_scenes.py` |
| N4 | Three genuine Apollo 11 photographs marked "Illustrative image" | The reviewer's "not the exact moment" verdict was the only test | A second choice is still a second choice (the exact moment is looked for first), but it carries no notice when the beat is about the video's mission, the guard has nothing against the picture, and its own record, or the question it was found for, names the mission with its number. The trace says `kind: same_mission`. A guard flag, a diagram, a map, a drawing, or a record that names no mission stay marked | `stock.py` (`genuine`), `qa_defects_r451.confirmed` |
| N5 | "Saturn V liftoff" over the rollout photograph | The label is the planner's alt; nothing compared it with the file | The beat step keeps the file's own caption (`caption`, 240 characters). In the label step a label that says launch or liftoff, over a file whose title or caption says rollout, crawler, checkout or assembly and does not say launch, takes the file's word: "Saturn V rollout, 1969" (the year when the file names exactly one). "Launch Complex" and "launch pad" are places, not a launch | `qa_defects_r451.stage_label`, `style_plan.py`, `stock.py`, `beat_handler.py`, `timeline.py` |
| N6 | Trace `year:1105 vs 1969`, `year:2000 vs 1969` | Every 4-digit run that looked like a year was a year: a piece of an Openverse id (`54d0001c-1105-...`) and of a NASA id (`GPN-2000-001164`) | Years are read from prose and dates only: a token that stands alone or sits in a date; never one touched by a letter or sitting inside an id. The known id forms that do carry a year (S73-, KSC-69PC-, an 8-digit date) still do. A photograph's year must be 1800 to 2100 | `qa_defects_r440.prose_years`, `years_of`, `mismatch` |

Two more things found on the way:
* The timeline handler read the beats' media before it set the plan's knobs, so `pic_meta` (the photograph's own title, R440 D7) never reached a live timeline: the saved live timeline has none. The handler now sets the knobs first. Without this, N3 and N5 would also have done nothing live.
* The same N6 bug read 2000 out of `Kennedy Giving Historic Speech to Congress - GPN-2000-001658`: for a 1961 beat that is a hard refusal (2000 against 1961) whenever the record brings no caption or date that says 1961. A test pins that the title alone now passes the guard.

N7 (the flow draws a sequence as rising steps): not changed. The drawing is chosen in `flow_pick.candidates` and pinned by the flow calm pin; it is not a small fix.
N8 (`sync.ok false`, 1 late of 7): not looked at.

## Before and after, from the replay
| | Live R449 | Saved plan, this timeline (the pictures the live run chose) | Saved pools, this beat step and timeline |
|---|---|---|---|
| Files shown sharp more than once | crew portrait 4 times | none | none |
| Longest time one file is sharp in the first 20.4 s | 14.5 s | 7.1 s | 7.4 s |
| Blurred backdrop of a file shown sharp in the two scenes before | the quote scene | none | none |
| Picture scenes / sharp seconds | 6 of 9 / 39.9 s | 5 of 9 / 32.5 s | 6 of 9 / 39.9 s |
| Different files | 5 | 5 | 7 |
| Longest stretch without a picture | 8.4 s | 8.4 s | 8.4 s |
| "Illustrative image" notices | 3 (all on genuine Apollo 11 photographs), none on scene 1 | 3 (the saved verdicts are kept) | 0 |
| Launch label | Saturn V liftoff | Saturn V liftoff (the saved plan has no caption) | Saturn V rollout, 1969 |
| Guard refusals for a year | `year:1105`, `year:2000` (both wrong) | | `year:2006` (a 2006 photograph of the logo: right) |
| Gallery | crew, crew, crew | one picture of the crew | Armstrong, Aldrin (the crew portrait stays with the opening scene) |

The middle column costs one picture scene: with the saved picks the portrait is the only picture the opening and the gallery have, so one of them becomes a text scene (the opening, where it was only an illustration). The first picture is then at 7.4 s. The right column loses nothing.

## Stills (`docs/qa_defects3_r451/`, made by `backend/scripts/qa_defects_stills_r451.py`)
The run's photographs were not fetched (offline work). Each picture in an "after" still is a frame of the saved video in which that picture is on screen, with the credit line painted out. The two gallery files this code picks were never downloaded by anyone, so they are grey cards that say so.
| Scene | Before (frame of the live video) | After |
|---|---|---|
| 1 | `scene1_before_live.jpg`: the number on a face, no notice | `scene1_after_new_beat_step.jpg`: the number in the lower band, no notice (N4: it is an Apollo 11 photograph). `scene1_after_illustrative_kept.jpg`: the same with the live verdict kept, to show the notice. `scene1_after_saved_plan.jpg`: the saved plan, where the opening becomes a text scene |
| 3 | `scene3_before_live.jpg`: the three cuts of the gallery, one photograph | `scene3_after_new_beat_step.jpg`: two different files (placeholders). `scene3_after_saved_plan.jpg`: one picture of the crew |
| 5 | `scene5_before_live.jpg`: the quote over the blurred crew portrait | `scene5_after_new_beat_step.jpg`: over the blurred rollout photograph (three scenes back). `scene5_after_saved_plan.jpg`: over the moving background (no free picture) |

## Honest limits
* The reviewer is a stand-in. Which Armstrong and Aldrin pictures the model accepts, and whether it accepts any, is for the next video. If it turns down the named pictures, the gallery falls back to the group portrait once, and the timeline keeps one sharp use.
* N3 is words, not sight: a picture of people whose title, caption, query and alt say nothing of people keeps the R432 placement, and a number over it can still land on a face. The lower band is also not proof of no face (a close portrait fills the frame); it is where faces usually are not.
* N4 trusts the record. A file found for the question "Apollo 11 ..." in the NASA library, or in the mission's Commons category, counts as the mission's own picture even when its title is "Saturn Apollo Program".
* N5 is an English word list (Commons and NASA captions are English) with four stages. A Spanish label ("Despegue del Saturn V") is not corrected. A recovery photograph under "Apollo 11 splashdown" is not touched.
* The file identity is the content hash of the stored JPEG. The same photograph from two sources, or at two sizes, is two files and can still repeat. A library picture or a person's own photo has no hash in its key and is never deduplicated.
* The R449 pacing repair can still reuse a picture as a sharp scene (marked `reused`, with the notice) when a stretch of more than 10 s has no picture. That is its job and was left alone.
* The media repair's "merge" (a lost picture beat continues its neighbour's picture, R424) still repeats a picture, under the lost beat's own alt, for beats that lost their picture for any other reason than a repeat. Not changed here; worth a look.
* An edit of an old video rebuilds its timeline with this rule, so a repeated file in an existing QA video disappears on its next edit.
* One R449 test helper changed: its replay gave every download the same bytes, which since this rule means one file. It now gives one picture per address. No assertion of R449 changed.

## Still unproven live
The Kennedy beat (no run has planned and found it; the N6 fix removes one reason), the gallery notice (R449 E2), the pacing repair (R449 E3), everything the real reviewer decides, and all six fixes above on a real render.

## Proposed next verification (needs the owner's approval; not made)
ONE QA video, the same Apollo 11 prompt and settings as R448 and R449 (16:9, 1 minute, Style Auto, all knobs on), after QA is deployed from this merge. Expected cost about USD 0.17 to 0.19 (R449 measured 0.1688; these fixes add no model call), cap USD 0.30.
Look for: no file sharp twice (`media_dedupe` in the timeline, if anything had to be removed); the gallery's three shots are different files and the trace has `own_first`; the opening number clear of every face (`word_at: low`); notices only on pictures that are not Apollo 11 (`review.kind: same_mission` in the trace); the launch label against what the photograph shows; no `guard.why` with a year that is an id; `pic_meta` present in the timeline's picture scenes; and, if the plan has one, the Kennedy picture.
