# Chart labels, a line said twice, a late board label (R220, 2026-11-29)

Owner rules kept: no new prompt text, no extra model call, deterministic code on the planner's output, Polly only for speech, no overlapping text, readable contrast.
Source: QA cartoon `29aecd74-c535-5653-b4fb-072d161741bc` (bees and honey, parrot + turtle + fox, board, planner v3; R219). Everything below was found and tested on its saved data
(plan, timeline with word timings, planner checkpoint). Spend: USD 0.00 (local only; no model, speech or render call).

## 1. Chart labels unreadable (scene 16, "Water leaves")

### What was really wrong

The report said "6 labels for 3 bars". There were 3 labels. The six were their six WORDS: each two-word label ("runny nectar") was written on two lines.

| Fact (real board, chart rectangle 334 x 556 board units) | Before |
|---|---|
| Room of one bar (slot) | 111 units |
| Size of every label | 59 (the board's 76 x 0.9, allowed down to 61: it never really shrank) |
| Width of the word "nectar" at that size | 139 units, wider than the slot |
| Label boxes, left to right | x 184-323, 299-430, 414-538: neighbours overlap by 24 and 16 units; the last runs 6 units past the chart |
| Second line of the labels | y 867-993; the chart ends at 944: 49 units outside it |
| The blue mark the planner asked for round the chart | no room for a loop, so the board makes it an underline (existing rule); it sat at y 974-982, exactly through the second line |

So: (a) the label layout wrapped at the slot width but had no space between neighbours and no floor that could ever work; (b) the second line was not counted in the room under the baseline
(`1.12 x number size`, one line), so it fell outside the chart's box and into the mark. There is no second label list and no series drawn on the axis. The sanitizer already cut
the label list to the number of bars; it also cut each label at 14 characters in the middle of a word, and when a bad value was skipped the labels slid onto the wrong bars.

### The fix (`engine/whiteboard/chart_text.py`, called by `spec._chart`; `engine/scenes/elements/whiteboard.py` for the sanitizer)

| Rule | What it does |
|---|---|
| One label per bar | Centred under its bar. Labels beyond the data are dropped (sanitizer, as before); a missing label stays empty. A skipped bad value takes ITS label with it (before: labels slid). |
| Not touched when it already fits | A label clearly shorter than its slot keeps the size the board always used (0.9 x the number size, one line). "Fits" means width + half an em of clear space on each side of the slot (two neighbours are at least one em apart). |
| One size for all labels | Largest size that works for every label: first ONE line each, down to 75 percent of the start size; then TWO lines where a label has two words, down to the floor of 34 units (0.45 x 76); a one-word label stays on one line. |
| Last resort | A label that cannot fit even in two lines at the floor: every label is written at the floor and that one is cut at a letter with an ellipsis ("Precipit..."), as many letters as fit. If not even one letter fits it is not drawn (never over a neighbour). |
| Room under the baseline | Counted from the real block: one line keeps the old 1.12 x; two lines take what they need (the bars get a little lower). A label is at most a third of the chart's height. |
| Numbers over the bars | Same rule on one line, 0.3 em clear space: full number, then compact (1.23M, 988k), then smaller, down to the floor; a number that fits in no form is not drawn. |
| Sanitizer | Label cap 14 to 28 characters, cut at a word with an ellipsis (the renderer fits it). Labels and values are filtered as pairs. |
| Line charts | Same label rule under the x positions (they have no numbers on the points and no y axis text, so there is nothing to crowd). |
| Not changed | The presenter's own `chart` prop (a different drawing, already wraps and shrinks its labels) and the chart scene of ordinary videos. |

### Before and after on the real board (scene 16, units)

| | Before | After |
|---|---|---|
| Label size | 59 | 37 (one size, two lines each) |
| Label boxes (x) | 184-323, 299-430, 414-538 | 209-297, 324-406, 438-515 |
| Gap between neighbours | overlap 24 and 16 | 27 and 32 clear |
| Lowest label ink | y 993 (49 outside the chart) | y 936 (inside, chart ends 944) |
| Mark (underline) vs labels | through the second line | 38 units under the last line |

Stills (local, 1080p, the engine's own renderer, `backend/scripts/stage_stills.py` `scene_still`; the backdrop is a plain fallback because the catalog bucket is not reachable from the laptop, the board is
exactly what the video draws): `docs/media/r220/r220_scene16_chart_before.jpg`, `docs/media/r220/r220_scene16_chart_after.jpg`. Cases (EN, ES, DE labels, 4 and 6 bars, big numbers):
`docs/media/r220/r220_chart_cases_after.jpg`.

Honest limit: 37 units is about 20 px in a 1080p frame, smaller than the bar numbers. It is what fits in a third-of-the-board chart with two-word labels; with long labels in 4 to 6 bars the rule falls back to
the floor and an ellipsis (legible, never overlapping). A real fix for crowded charts would give the chart more of the board (a wider zone): a layout change, not done here.

### Tests (`backend/tests/test_chart_labels.py`, 59 cases, geometry only)

For 26 cases x bars and line (the real one; 3, 4, 6 and 8 bars with long labels in English, Spanish and German; 1 and 2 bars; a 28-letter word; big numbers; decimals; empty labels; wide, narrow and small chart
areas): every written word lies inside the chart rectangle; no two words of different texts intersect; neighbouring labels are at least 0.45 em apart; one label per bar, centred on it, two lines at most,
one shared size between 34 and 96; labels under the baseline, numbers over their bar. Plus: the real case before/after numbers, a short label untouched, extra labels dropped and labels stay with their bars,
long label cut by the sanitizer, abbreviation instead of overlap, compact numbers, and the real board laid out the way the presenter does (668 x 700): no collision in the board's own report and the mark is
below the labels.

## 2. The same line twice (beats 14 and 15)

### Root cause (planner checkpoint of the video)

| Step | Text |
|---|---|
| S1 beat sheet, beat 14 (turtle) | "Into honeycomb, Paco. It's made of beeswax, with hundreds or thousands of six-sided cells." |
| S1 beat sheet, beat 15 (fox) | "Six sides! Like tiny wax rooms, each one a little honey pot. I like that." |
| S1r patch round (asked to lengthen beats 1, 3, 6, 10, 13, 14, 16, 20), answer for n = 14 | "Six sides! Like tiny wax rooms in a big apartment house, each one a little honey pot. I like that." (the FOX's line, enlarged) |
| `apply_beat_patch` | took the text for beat 14 as it came: the turtle's answer was overwritten, the fox's line is now said twice |

So the planner did not emit the line twice in one answer, and no stage appended instead of replaced: the patch model answered with the next beat's text under the wrong number and nothing checked it. The beat
sheet as written has no repeat (tested).

### The fix (`engine/dup_beats.py`; wired in `engine/v3/stages.py`)

| Guard | Where | What it does |
|---|---|---|
| 1. Patch echo (the root cause) | `apply_beat_patch` | A patch text that repeats the beat BEFORE or AFTER the beat it was written for is not applied: the beat keeps its text. Log `V3_PATCH_ECHO beat=N`. Only when the beat has narration now (a patch that fills an empty beat is always applied). |
| 2. Dropped repeat (safety net) | `assemble`, before the sanitizer (`validate_plan`) | A beat that repeats the narrated beat before it (pauses are skipped when looking back) is dropped; the second one by default. If dropping the second would leave one speaker on both sides of the gap and dropping the first would not, the first goes (the turns go on). A chapter title on a dropped beat moves to the one that stays. Log `V3_DUP_BEAT_DROPPED beat=N repeats beat=M similarity=S words=W kept=first|second`, counted as the event `v3_dup_beat_dropped` in the video's v3 ledger, and a warning on the plan. |
| Re-timing | not needed | The timeline, the speech and the music are made after the plan; the plan is shorter by the dropped beat, nothing exists yet that has to be moved. |

What counts as a repeat (words compared without case, accents or punctuation, so any language): both texts have at least 6 words; and they are the same, or the word sets have a Jaccard of 0.9 or more, or
the shorter text is (almost) inside the longer one (0.9 of its words, and it is at least 0.7 as long). The real pair has a Jaccard of only 0.78 (the enlarged line has 4 more words) but the fox's line is
entirely inside it, so the containment rule is what catches it; the lead's 0.9 Jaccard alone would NOT have.

| Case | Repeat? |
|---|---|
| The real pair (enlarged line and the fox's line) | yes |
| Same text; same text with other case and punctuation; one word of twenty different; accents only | yes |
| One word different of ten | no |
| "Hola!" by two characters, "Yes, exactly! Well said." twice, 5 words twice | no (fewer than 6 words) |
| Six words twice | yes |
| Same question, a different answer | no |
| A 5-word echo of the first half of a long line; a 10-word line inside a 26-word one | no |
| German and Spanish pairs | yes / no as above |

### Tests (`backend/tests/test_dup_beats.py`, 25 cases)

The saved S1 sheet and S1r patch of the real video: the patch text is an echo of beat 15; applying the saved patch keeps the turtle's line and still applies the other rewrites; without the guard the same patch
makes the repeat (the cause is proven); the saved final plan of 20 beats goes through `assemble` and comes out with 19, beat 15 gone, the turns parrot-turtle-parrot kept, the log line and the ledger
event written. Edge cases: the table above, refrains, a pause between the two, speaker clash (the first goes), chapter title moved, three in a row, a plan without repeats unchanged.

## 3. The late label "runny" (scene 15)

### Root cause

Narration: "But the honey is still runny at first. It pours like juice. So why does it turn thick and sticky?" Board: heading "Runny to thick?", "?", a water drop, the label "runny" next to the drop, "thick, sticky".
The heading and the label "runny" name the same, only, saying of "runny" (word 6, 1.61 s). The heading kept it (the planner's own word), so the label was left with none: it fell back to the planner's `say`
("turn", 4.93 s) and, being written next to the drop, it also waited for the drop ("juice", 3.53 s) and the "?" in front of it: cue 4.78 s, 3.17 s after its word.

### The fix (`engine/board_anchors.py`)

| Change | Rule |
|---|---|
| Heading yields | A heading (first item, written, top zone) must not consume the only saying of a label that comes after it: an item with a `say` that is left with NO word because the heading has the only saying of its label takes it. The heading goes to the last unused mention of its own words before the first thing drawn, else to the start of the beat. A heading that nobody needs keeps its word as before; a label that has another saying later keeps it (tried and rejected: moving those too made 7 more headings jump to the start on a second saved video). |
| Written label before its drawing | A written label next to a drawing (`near`) is no longer held behind that drawing: the narrator names the label ("runny") before the drawing ("juice"), and the label is written on its word. Arrows and marks are still always after their targets, a drawing next to another still follows it. |
| Items with no word of their own | Keep the place of the planner's word in the order (before, they trailed the previous item, so the "?" and the drop would have moved to before the label). |
| Unchanged | A heading is never after the first drawing; arrows and marks after their targets; the 0.30 s minimum gap between cues; cue = word start - 0.15 s. |

### Before and after: scene 15 and the whole video (`board_report`, no model; the "before" is the deployed R215 code on the same saved words, it reproduces R219's numbers exactly)

| Scene 15 item | Word | Before (cue, gap to its word) | After |
|---|---|---|---|
| heading "Runny to thick?" | "But" (start of the beat) | 1.46 s, on "runny" | 0.28 s, at the start (the heading is up first) |
| label "runny" | runny, 1.61 s | 4.78 s, **+3.17 s late** | 1.46 s, -0.15 s (like every item) |
| "?", the drop, "thick, sticky" | first, juice, sticky | 2.02, 3.38, 5.35 | the same |

| Whole video (20 scenes, 67 labelled items, 49 named) | Before | After |
|---|---|---|
| Early (more than 0.5 s, headings kept first not counted) | 0 | 0 |
| Early including headings kept first on purpose | 6 | 7 (scene 15's heading, now at the beat's start) |
| Late (more than 0.4 s) | 1 | 0 |
| Mean gap, all named items | 0.527 s | 0.489 s |
| Of the 36 named items outside headings: within 0.3 s / mean gap | 35 / 0.228 s | 36 / 0.144 s |
| Cues that changed | | 2 of the board's cues in the whole video (the heading and the label of scene 15) |

The two older saved videos (R214 `af444f93`, 109 items; `59952656`, 85 beats), replayed with the old and new code: `af444f93` identical in every number (early 0, early incl. headings 6, late 2, mean 0.534 s);
`59952656` early 3 to 3, early incl. headings 9 to 10 (one heading moved to the start), late 3 to 2, mean gap of items outside headings 0.212 to 0.201 s, mean of all 0.346 to 0.372 s (that one heading).
The R215 tests (37) all still pass.

Honest trade: when a heading yields, it can be up to a few seconds before the words of its own title, because nothing of them is free before the first drawing; in scene 15 it is up at the beat's start, 1.3 s ahead of
"runny". That is the existing rule ("the board's name is up before the first drawing") applied to a heading that has lost its word.

### Tests (added to `backend/tests/test_board_anchors.py`, 7 cases)

Replay on the real scene 15 (the label is on its word, the heading first, the other three cues unchanged); the whole real video (every other cue of the 20 scenes unchanged, counts above); cues in order with the
0.30 s gap and arrows/marks after their targets on the real video; a heading keeps its word when no label needs it; a heading yields the only saying and goes to the beat start; a heading takes the last free mention
of its own words before the first drawing; a written label is first when named first but an arrow and a mark never are.

## 4. Files for the lead to deploy

Engine only (the Lambdas that import `engine/`: generate_video / the render path and the planner Lambda): `engine/whiteboard/chart_text.py` (new), `engine/whiteboard/spec.py`,
`engine/scenes/elements/whiteboard.py`, `engine/dup_beats.py` (new), `engine/v3/stages.py`, `engine/board_anchors.py`. No setting, no prompt change, no new dependency. New videos get all three;
existing plans re-render with the chart and the cue fixes (the timeline step) but are not re-planned (a repeat already in a saved plan stays until it is re-planned).

Not covered (open): a repeat that is not consecutive (A, X, A) is left alone; labels of a chart in a narrow zone stay small (see the honest limit in section 1).
Pre-existing failing test, unrelated to this work: `test_whiteboard_marks.py::test_no_board_ships_with_a_mark_or_arrow_touching_anything[es_vacuna_qa]` fails the same way on the commit this branch started from.
