# Board anchors and wrong drawings (R215, 2026-11-29)

Owner rules kept: no new prompt text, no extra model call. Deterministic code on the planner's output. Polly only for speech.
QA video `af444f93-...` (R214) passed but showed two weaknesses of the cartoon board (the hand-drawn board beside the characters).

## 1. What was really wrong (found in the saved data, no paid call)

| Symptom in R214 | Real cause |
|---|---|
| 26 of 109 board items more than 0.5 s before the word that names them | (a) `sync.lead_in`: when the first named word came late in a beat, ALL cues were squeezed to 1.0, 1.9, 2.8 ... s (0.9 s steps), up to 3.5 s before their words (7 of the 20 beats). (b) The planner's `say` word is often a neighbour of the name, not the name: the bee drawn at "Tula" (the bee is said 1.2 s later), the hive at "tiny". The old sync check compared an item only with its own `say`, so (b) was invisible to it. |
| Stop sign for the honeycomb / hexagons | The planner asked for `hexagon`. Not in the library, so the search took its best hit above the floor 0.30: the stop sign (an octagon, score 0.445). No rule asked whether the hit was the thing. |
| Tap for "runny" | The planner asked for `water drop`. The library HAS a water drop, but the name table gave the first drawing that lists "water drop" as a synonym: the tap. Same bug hit 27 other library names (cell gave battery, milk gave cow, child gave baby ...). |

Raw planner names came from the planner checkpoint of the re-run (`s2.board` reply), saved under `backend/tests/fixtures/board_anchors/af444f93.json` (`raw_items`).

## 2. Fix 1: board items tied to the word that names them

`backend/lambdas/engine/board_anchors.py`, called from `engine/sync.py` `apply` for a presenter scene with a board, on a copy (the plan keeps what the planner wrote).

| Step | Rule |
|---|---|
| Label of an item | The text a written item says; for a drawing its asked name (head noun first), its own id ("hive"), and the library's single-word names (English and Spanish, never the tags). Arrows, marks, charts and a bare "?" have none. |
| Match | Same word or plural/-ing/-ed form, accent tolerant (3). Head noun of a compound ("hive" in "beehive") (2). A name the library knows the drawing by ("sunshine") (1). Searched only in this beat's own narration. |
| Choice | The planner's word stays when it already names the item. Otherwise the best match (drawings choose before written lines). A written phrase finishes on the last of its words said together ("little water" on "water"). A name said twice goes to the first saying, the second item with the same name to the second. |
| Not named | The planner's word stays if it keeps the narration order of the items around it; else a free content word between its neighbours; else it follows the previous item (no cue of its own, as before). |
| Order | Narration order (an arrow or mark never before what it points at). A heading (first item, written, top zone) is never after the first drawing: it keeps the planner's word or goes just before the first drawing. |
| Spacing | The renderer's own `MIN_GAP_S` (0.30 s) between consecutive cues, cue = word start - 0.15 s, never before 0.1 s. Unchanged. |
| Lead-in | The squeeze to 0.9 s steps is not used for these boards. A drawing finishes on its word and the pen starts before it, so the first item may wait for its word; only a first word later than `BOARD_FIRST_S` = 4.5 s brings the first item forward (the rest stay on their words). |

Also fixed: `sync.find_mentions` tied a ONE-word anchor to the tightest cluster, so "flower ... flower" went to the second saying. A one-word anchor now takes the first saying after the previous item (multi-word anchors unchanged).

New metric `board_anchors.board_report(timeline)`: each labelled item's cue against the word that names it (nearest one when said twice). `early` = more than 0.5 s before; `early_all` also counts headings kept first on purpose. `sync.report` (the old check) is unchanged and reproduced by a test: 109 items, 26 early on the saved R214 timeline.

### Replay on saved data (real word timings, real boards, no model)

| Video | Check | Before | After |
|---|---|---|---|
| af444f93 (R214, 20 beats) | sync check: early / late / mean gap / ok | 26 / 2 / 0.51 s / False | **0 / 0 / 0.15 s / True** |
| | against the naming word: early (headings excluded) | 15 of 57 named | **0 of 60** |
| | same, headings kept first on purpose included | 24 | 6 (all headings, 0.75 to 7.2 s before their words) |
| 59952656 (85 beats, ES/DE/EN) | sync check: early / late / mean gap | 231 / 6 / 1.54 s | **0 / 1 / 0.15 s** |
| | against the naming word: early (headings excluded) | 61 of 139 named | **3 of 138** |
| | headings included | 90 | 9 |
| c1b69abd (12 min) | no board (headings and points) | n/a | n/a |

Items that lost their own cue (drawn right after the previous item, as before): 109 -> 106 on af444f93 (marks that found no free word between neighbours).
The headings kept first on purpose are the board's name ("From flower to honey" up while the parrot says "Hello, friends!"); a heading is not forced behind the drawings.
Limits: the first named word later than 4.5 s still pulls the first item forward (a few ES/DE beats); an item whose name the narrator never says (the hive of beat 1: "beehive" is never said) is not measurable and is placed between its neighbours.

## 3. Fix 2: a drawing only when it is the thing asked for

`engine/whiteboard/library.py` and the whiteboard sanitizer (`scenes/elements/whiteboard.py`).

| Change | Detail |
|---|---|
| Minimum-match rule `library.accepts(asked, hit)` | A drawing found by MEANING is used only if the search is sure (score >= `SURE_SCORE` 0.55, the figure `object_ondemand` already used) OR at least half of the asked words are among the drawing's own words (id, titles, synonyms, tags, English and Spanish, folded and stemmed). Otherwise the item is written as the name in a box (the existing "written label"; with `CLIPS_ON_DEMAND` the real drawing is then made, as before). |
| Name table order | `library.by_name`: ids and titles first, then synonyms that are part of the drawing's own id, then every other synonym. "water drop" is the water drop, "water" is the water drop. All 354 library ids now resolve to themselves (27 did not). |
| Same missing drawing | Written once per board (three hexagons were three boxes "hexagon"). |
| Why not a score threshold alone | Measured (30 phrases, 30 embeddings, about USD 0.00001): wrong matches score 0.445 (hexagon -> stop sign), 0.43 (spoon -> chef), 0.38 (runny -> running person); right matches by meaning score 0.42 to 0.56 (dollar bill -> banknote 0.42, puppy -> dog 0.48, faucet -> tap 0.56). The ranges overlap, so a score alone cannot separate them; a shared word can. |
| Cost of the rule | A true hypernym with no shared word ("tulip" -> flower, 0.30) is now a written label. A wrong picture is worse than none. |
| No new artwork | The library has no honeycomb, hexagon or liquid drawing for these names; the water drop was there all along and is now found. |

Search stub scores in the tests (`search_probe_scores.json`): hexagon stop_sign 0.4452, honeycomb bee 0.3105, spoon chef 0.4293, runny person_running 0.3767, water drop water_drop 0.6782 / tap 0.4828, faucet tap 0.5603, octagon stop_sign 0.561, cooking pot pot 0.6237.

### Drawings that change on the saved plans

| Video | Drawings | Change |
|---|---|---|
| af444f93 (planner's raw names through the new sanitizer) | 34 | **6 change**: 4 stop signs (beats 11, 12) become the word `hexagon` written once per board (the 2 repeats are dropped); 2 taps (beats 13, 14, asked as `water drop`) become the water drop. 28 unchanged (bee, flower, sun, leaf, cake, house, hive, honey jar, the chef for "spoon" which shares a word with the drawing). |
| 59952656 | 93 | not replayable: the raw names were not saved (video made before the planner checkpoint); every drawing is a plain library id (sun, heart, cloud ...), so the rule would not touch exact names. |
| c1b69abd | 0 | no board |

## 4. Tests (no model, no network)

`backend/tests/test_board_anchors.py` (37 tests): table of the real mismatches (hexagon, honeycomb, runny rejected; water drop, bee, flower, hive, honey jar, sun, water kept), the library names, the sync check reproduced on the saved R214 timeline, unit cases (bee/Tula, repeats, head noun, Spanish plural, phrase end, heading, arrows and marks order, held board, plan untouched), and the replay on both saved QA videos. Fixtures: `backend/tests/fixtures/board_anchors/`. `test_library_on_demand.py` was updated: a weak match with no shared word is now written (the on-demand maker still makes it).
Already failing before this work (unchanged): `test_whiteboard_marks.py::test_no_board_ships_with_a_mark_or_arrow_touching_anything[es_vacuna_qa]`.

## 5. Spend and deploy

Spend: about USD 0.00001 (30 Cohere embedding calls on QA to calibrate; no LLM, speech or render). Deploy: the engine Lambdas (generate_video / render path that imports `engine/`), nothing else: no new setting, no prompt change. Applies to new videos and to re-renders; existing plans are untouched until re-rendered (the timeline step re-anchors, the sanitizer rule applies when a plan is made).
