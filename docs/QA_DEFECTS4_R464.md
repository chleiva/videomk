# QA defects, fourth round: the visible defects of the R457 Apollo 11 video (D1 to D6)

Date 4 Dec 2026. Tracker row R486 (the brief named this work R464; the files keep the briefed name).
Spend of this work: USD 0.00. No model, speech, render or video call and no network request: everything is replayed from what the R457 run saved. (The one live video that checks it is in `docs/QA_VERIFY_R464.md`.)
Source: `docs/QA_VERIFY_R457.md` (video `bd3c0885-5bcc-591d-af95-17297e15ca5f`, defects D1 to D6).
Knob: everything is behind `sourcing_v2_on` (ON on QA, OFF on prod). No new knob, no new AWS resource. With the knob off the search, the beat step, the timeline and every frame are what they were (tests pin it; the seven calm pins pass, each in its own process).
New module `backend/lambdas/engine/qa_defects_r464.py` (pure helpers) with thin hooks in `stock.py`, `handlers/beat_handler.py`, `handlers/timeline_handler.py`, `style_plan.py`, `qa_defects_r449.py`, `qa_defects_r451.py`. `timeline.py`, `renderer.py`, `format_options.py` and `plan_handler.py` are not touched.
Tests: `backend/tests/test_qa_defects_r464.py` (34). The file imports the new module, so on the code before R464 none of them can run; the first test pins the five live defects as saved.

## What the replay is
`backend/tests/fixtures/qa_r457/apollo_r457.json` (90 KB, no account data) holds the saved plan, the as-built timeline and the seven candidate pools of the live run.
`backend/scripts/qa_replay_r464.py` runs the real code on it (it reuses the replay of R451):
* the timeline builder on the saved plan with the live word timings. On the code before R464 this reproduces the live timeline scene for scene (checked before any change: same types, starts, lengths and props for all nine scenes);
* the real beat step, fed from the saved pools. Every "download" is a picture of the size the source states, so a strip stays a strip.

Three things in the fixture are not from the live run and are marked in its note: the grey signature (`sig`) of each stored picture, computed from the stored files; two 96-pixel copies of the two crew portrait scans; and the three captions the live plan kept, written back on their pool candidates.
The reviewer in the replay is a stand-in, not the model: it repeats the live choice when that picture is in the group it is shown, else (gallery shot) the first picture whose title names the shot's person, else nothing. With `also=True` it also names a second picture of the group, as the real reviewer may since this work. So the replay proves what the code does around the reviewer, not what the model will choose.

## What was wrong and what changed
| # | Seen in the video | Cause found in the saved data | Fix | Where |
|---|---|---|---|---|
| D1 | Moon walk (33 to 39 s): a blocky slice of a panorama under "Astronaut on Moon" | The Commons file is 32454 x 2554 (12.7 to 1). The size bar had a lower limit for width over height (1.25) and no upper one, so it passed; it was stored 1920 x 151 and enlarged 7.15 times to cover the frame | A picture wider than 3 to 1 (or taller than 1 to 3) is a strip: refused by the size bar, never shown to the reviewer (`shape` in the trace). The picture AS STORED is checked too: a strip, or one that would be enlarged more than 2.5 times to cover a landscape frame, is not used (`out: strip` or `too_small`). The search goes on to the next group; with nothing left the beat has no picture and is a text scene, as for any picture not found | `qa_defects_r464.unfit`, `stored_unfit`, `fit_group`; `stock.relaxed_fits`, `stock.scout_waterfall` |
| D1 | The label named an astronaut the frame did not show | The label is the planner's alt; nothing compared it with the file | A label that names people (astronaut, crew, president ...) over a photograph whose own title and caption (six words or more) name no person-word says the rest of what the planner wrote: "Tranquility Base, 1969". Words only; no picture is looked at | `qa_defects_r464.people_label`; `style_plan.py` |
| D2 | The official crew portrait twice in the gallery (two scans, two sources, two hashes) | One use per FILE (R451) is by content hash; two scans are two files. And the group portrait was in the first group of every astronaut's search | (1) Every stored picture gets a small grey signature (32 pixels wide, 4 bits a pixel, about 0.5 KB in the plan). Two signatures are compared crop-tolerantly (the middle of one is looked for inside the other at 25 scales). The two crew scans differ by 16.6 of 255; every other pair of pictures of the R448, R449 and R457 runs by 28 or more; the limit is 22 (under 12 without, else with two shared title words). The gallery drops the second scan at the beat step; the timeline treats another scan of a file as that file, across beats too. (2) In a gallery shot about one person the pictures whose title says a group (crew, team, family ...) and does not name the person are looked at LAST, in a review of their own, and only when nothing of the person was found (`group_last`, `via: group` in the trace). (3) A picture whose own title names the shot's person and which the reviewer calls only an illustration is kept without the notice. A gallery left with two pictures shows two; with one it is a normal picture scene; never a repeat | `qa_defects_r464.sig`, `same_sig`, `clusters`, `distinct_shots`, `split_group`; `beat_handler.py`, `qa_defects_r451.dedupe_infos`, `stock.scout_waterfall` |
| D3 | No label on the lunar module (19.6 s) | The strap two scenes earlier started 11.85 s before; the documentary style asks for 12 s between two lower thirds | The gap only stops crowding now: a picture scene whose neighbour before it carries no lower third gets its label when the last one started 5 s ago or more. Two labelled pictures in a row still wait for the style's gap | `qa_defects_r464.label_due`; `style_plan.py` |
| D4 | "Photo: Creator:National Aeronautics and Space Administration (NASA) (CC0)", shrunk to fit | The creator field of the source record went on screen as it came; a line too long for its 720 px box is shrunk from 28 px down to 16 px | The credit names the author or agency shortly: field prefixes go (Creator:, Photographer:, Photo by), a long agency is its short name (NASA, ESA, NOAA, USGS ...), "from <place>" goes, 28 characters at most, cut at a word. "Photo: NASA (CC0)". With that length the line is drawn at its full 28 px (a test measures it with the engine's own font). Contrast was already handled by the text-contrast guard of R440 (ink at 90 percent over a planned scrim); nothing to change there | `qa_defects_r464.credit_name`, `credit_line`; `stock.credit_line` |
| D5 | 5 of 9 scenes with a picture, first picture at 7.7 s, 9.6 s without one at the end | The planner wrote five picture beats. The pacing repair of R449 only acts on a stretch over 10 s that holds a title scene, and it REUSES a picture (a second sharp use of a file) | Spare pictures. The reviewer is asked, in the same call, which other pictures of the group also fit exactly (`"also"`, at most two; one line added to its instructions). The beat step downloads one of them and stores it beside the beat's picture (`media.spare`; no further review; never for a gallery shot; never a strip, a small file or another scan of the beat's own picture). The timeline then repairs: when the opening has no picture for more than 4 s, or any stretch for more than 8 s, a number scene of that stretch becomes a picture scene with its number over the spare of the nearest beat, and a title scene that stands for a lost picture shows a spare labelled by its own title (or not at all). A spare must pass the mission guard for the beat it is shown on, is never a file or a scan another scene shows, says "Illustrative image" unless its own record names the video's mission, and is credited in the description. Quotes, lists, timelines and titles the planner wrote are never changed. The old repair of R449 still runs after it | `qa_defects_r464.parse_also`, `pick_spare`, `repair_pacing`, `spare_ledgers`; `stock.py`, `beat_handler.py`, `qa_defects_r449.repair_pacing`, `timeline_handler.py` |
| D6 | The opening number counts up through "538 million" | Design, not a bug: every number scene counts from 20 percent of its value to the value in 1.5 s (`easing.count_up`), pinned by the calm goldens | Not changed (optional in the brief). To end it, a count-up would have to be dropped for numbers that are quoted facts; that is a design decision for the owner | |

## Before and after, from the replay
| | Live R457 | Saved plan, this timeline (the pictures the live run chose) | Saved pools, this beat step and timeline, reviewer as live | The same, reviewer also names a second picture |
|---|---|---|---|---|
| Scenes with a picture | 5 of 9 | 5 of 9 | 5 of 9 | 6 of 9 |
| Sharp picture seconds | 30.4 s | 30.4 s | 30.4 s | 38.1 s |
| First picture | 7.7 s | 7.7 s | 7.7 s | 0.0 s |
| Longest stretch without a picture | 9.6 s (closing quote) | 9.6 s | 9.6 s | 9.6 s |
| Different files / a file sharp twice | 6 (two are scans of one portrait) / none | 5 / none | 5 / one (see below) | 7 / none |
| Gallery | crew portrait, crew portrait | the crew portrait once, as a normal picture scene | Armstrong, Aldrin (the stand-in takes the named pictures) | the same |
| Moon walk scene | the 1920 x 151 strip, "Astronaut on Moon" | the strip (a saved plan cannot refuse a picture it already holds), "Tranquility Base, 1969" | strip refused (`shape: refused 1`), nothing else accepted; the old repair shows the lunar module picture again, marked "Illustrative image" | strip refused; a spare of the lunar module beat, no label |
| Lunar module label | none | Lunar module Eagle | Lunar module Eagle | Lunar module Eagle |
| Splashdown credit | Photo: Creator:National Aeronautics and Space Administration (NASA) (CC0) | as saved (the credit is written by the beat step) | Photo: NASA (CC0) | Photo: NASA (CC0) |
| Opening scene | number over a blurred picture | the same | the same | "650 million" over a spare of the launch beat, small "Illustrative image" |

Reading it honestly:
* Pacing improves only where a spare exists. On the saved plan there is none (the live run stored none), so its numbers do not move. The last column depends on the real reviewer naming second pictures; the stand-in's are invented.
* The longest stretch stays 9.6 s in every column: it is the closing Kennedy quote, and a quote is never turned into a picture scene. The aim of 8 s is not met for a long quote.
* Third column: when the gate refuses a beat's only accepted picture and there is no spare, the stretch without a picture was 19.1 s and the R449 repair reused the lunar module picture, with its notice. That is one file sharp twice: the old rule's choice between a long text stretch and a marked repeat. It was left as it is.

## Stills (`docs/qa_defects4_r464/`, made by `backend/scripts/qa_defects_stills_r464.py`)
"Before" is a frame of the saved live video; "after" is this code's timeline drawn by the engine's renderer with the files the live run stored. A spare nobody downloaded is a grey card that says so.
| | Before | After |
|---|---|---|
| Moon walk | `moon_before_live.jpg` | `moon_after_saved_plan_label_only.jpg` (the label; the picture itself is refused at the beat step), `moon_after_spare_placeholder.jpg` |
| Gallery | `gallery_before_live.jpg` (the two cuts) | `gallery_after_saved_plan.jpg` |
| Lunar module | `lunar_module_before_live.jpg` | `lunar_module_after_saved_plan.jpg` |
| Credit | `credit_before_live.jpg` | `credit_after.jpg` |
| Opening | `opening_before_live.jpg` | `opening_after_spare_placeholder.jpg` |

## Honest limits
* The reviewer decides. Whether it names second pictures, takes a single portrait for each astronaut, or accepts anything for the Moon walk once the panorama is gone, is for the live video.
* One line was added to the reviewer's instructions (the "also" field). It can shift a choice; the verdict fields are read as before.
* The strip rule is by shape (3 to 1), the size rule by enlargement (2.5 times) for landscape frames only: a vertical or square frame does not cover with the picture, so only the strip rule applies there.
* The signature compares pictures in grey at 32 pixels. A heavy crop (less than about 60 percent of the other picture), a mirrored copy or a recoloured one is not matched. A picture with almost no structure (a black sky) is never matched to anything. The measured margin (16.6 against 28) comes from the nine pictures of three runs: small.
* A signature is about 0.5 KB per stored picture in the plan and in the beat step's answer; a ten-minute video with eighty pictures adds about 40 KB.
* `people_label` and `group_picture` are English word lists.
* A spare costs one more download per picture beat, no model call. A spare shown on another beat is not a picture chosen for that beat: it is labelled by its own title or not at all, and says "Illustrative image" unless its record names the video's mission.
* An opening number scene keeps its number over the spare but loses its second line ("viewers watched the landing on television"); the voice says it.
* The pacing repair of R449 can still repeat a picture (marked) when a stretch of more than 10 s holds a title scene and no spare exists.
* The credit keeps the first 28 characters of a long name ("NASA Armstrong Flight Research Center / NASA/Tom Tschida" is "NASA Armstrong Flight"); the full attribution stays in the description.
* Two helpers of older tests changed, no assertion: none in R449 or R451; in `test_sourcing_archives_r427.py` the fake download gave every source the same 640 x 400 file, which is now refused for every source, so it gives the small file only to the archive it tests.
