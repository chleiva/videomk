# Engine v3: the whiteboard look (WP4, 2026-11-29)

Owner rule: **no quality loss in whiteboard / cartoon output**. This package changes where the whiteboard boards are written and how failing boards are repaired; it changes no threshold, no layout code and no
model-free repair. Code: `backend/lambdas/engine/v3/whiteboard.py` (new), the whiteboard functions of `engine/v3/hooks.py`. Tests: `backend/tests/test_v3_whiteboard.py` (28, deterministic, USD 0).
Live plan-only run: **not done** (see "Live run" below). Spend in this work package: USD 0.00.

## Design

```
beat sheet (S1, WP3)  ->  S2 BOARD PASS  ->  v2's deterministic steps  ->  S2r SCORE LOOP  ->  v2's final repair
                          Sonnet 5.5 medium   validate_plan, enforce,       only the failing boards,   fill_words, notes
                          WP1 board prompt    settle (compose, retie,       same conversation,         for what still fails
                          + retrieved         keep_busy)                    Sonnet medium, <= 2 rounds
                          drawings
```

* **S2 board pass** (`whiteboard.board_pass`, reached through `hooks.whiteboard_board_pass`, called by `stages.write_props` for a whiteboard beat sheet). The system prompt is
  `prompts.board_pass_system(aspect, menu, new_drawings)` (WP1; the drawing menu is v2's retrieval, `hooks.whiteboard_menu`, so only the drawings that fit the video are listed, or the whole list when
  `WB_SEARCH` is off). One call per beat sheet (per section for a staged video) because a board spans two or three beats and the model must plan the whole picture. Sonnet 5.5, effort medium.
  **Output format: free JSON read tolerantly** (`whiteboard_policy.loose_json`), not structured output. The items are free-form (five item kinds, optional fields on each); a strict schema runs into
  the two limits WP3 measured on Bedrock (at most 24 optional fields, and a compiled-grammar size limit), and per-group schemas would split one board across calls. A beat whose board the whiteboard
  element's sanitizer refuses is asked for again in the same conversation (at most 2 times, WP3's rule); an answer with no JSON at all fails the stage and the request falls back to v2.
* **S2r score loop** (`whiteboard.review`, reached through `hooks.whiteboard_review(..., calls=, sessions=)`; without `calls` the hook is v2's review unchanged).
  The guard is v2's own deterministic score (`engine/whiteboard/score.py`), with no change to any threshold (`MIN_SOLID_PER_10S`, `MIN_COVERAGE`, `MIN_TEXT`, `MIN_BUSY`, `MAX_IDLE_S`, `DIRECTOR_KINDS` ...).
  1. Score every board as the renderer will lay it out; run v2's model-free repairs first (`whiteboard_policy._repair`: make_safe, make_clean, fill_out, mend). A board that passes after them is never sent to a model.
  2. Boards that still fail for a reason only the model can mend (`needs_director`: count, arrow, crossed, small, late, layout, gap) are written again. **Only those boards** are in the message
     (complaints in plain words, the narration, the board as it is). The call continues the board-pass conversation (same system prompt, the beats and the model's own answer as earlier turns, so the
     prefix is a cache read); when the narration changed since (grounding rewrite, a cut) or the video is staged, a fresh conversation with the same system prompt starts instead. Sonnet 5.5 medium
     (`ENGINE_V3_REVIEW` section 5: low was measured worse for spatial layout), output budget `director_budget(boards)` (6,000 + 3,200 per board, as v2 measured it).
  3. The rewrite goes through the sanitizer, `compose`, `retie`, `keep_busy`, the score and v2's repairs again, and is kept only if the whole video then scores at least as well (`score.better`: fewer
     failing boards, then fewer complaints, then fuller): v2's own acceptance rule.
  4. Round 2 repeats 1-3 on what still fails, with the result of round 1 said to the model ("scored no better, those boards stand" / "still fail"). At most 2 rounds.
  5. **Fallback for a board that still fails: v2's behaviour for that board**: the final model-free repair (`_repair(..., words=True)`, `fill_words`) and its complaint in the warnings. A model error, an answer that is not
     JSON (asked once more), or an answer with no usable board never fails the plan: the boards stand as v2 would leave them.
* **Cartoon look**: unchanged. Its boards are the small per-beat boards beside a character (`presenter` + `board`); v2 has no score loop for them (`score.py` scores `whiteboard` scenes), so there is nothing to
  drive a patch loop and the WP3 path (`stages.free_props`, sanitizer rounds, `art_direction.settle_boards`) stays. The review does not ask for anything else for the cartoon look.
* **Cost record**: every call goes through `Calls.call`, stages `s2.board`, `s2r.board` (sanitizer rounds), `s2r.board.fix1`, `s2r.board.fix2` (score loop), `.retry` (unreadable JSON), so `result["spend"]` includes them.

Edits outside the two owned files (all minimal; WP3 tests updated for them): `stages.py` (`Run.board_sessions`; `write_props` calls the hook for whiteboard beats instead of `free_props`),
`director.py` (one line: the review hook gets `calls` and `run.board_sessions`), `tests/test_v3_director.py` (the happy-path assertion "no `boardr` call" excludes the whiteboard fixture, whose QA boards
fail the v2 score and are now patched by the loop). `stages.free_props` keeps a whiteboard branch that is no longer reached (left for the cartoon path's sake and to keep the WP3 diff small).

## Prompt: what the board pass says versus v2's whiteboard block (the quality-critical part)

v2's block is `Policy.prompt_block()` (read by the test only; v3 code never reads it). Without the drawing list: v2 6,135 characters (16:9) / 6,284 (9:16); v3 board pass 5,903 / 6,052 (96 %).
The saving of the WP1 split is therefore not in this block (the v2 beat-sheet call also carried 40 scene specs and the block; v3's beat sheet has neither); **no density or pacing rule was shortened**.
`test_the_v3_board_prompt_keeps_every_number_the_score_checks_that_v2s_prompt_has` pins that all of these appear in both texts, word for word:

8 to 12 drawings and written phrases per board; about 15 to 20 seconds; 7 to 10 items per beat; never more than 9 drawings and texts; 4 or 5 drawings or written phrases (never fewer than 3);
at least 7 of its 9 zones; one item finishes about every 3 or 4 words; never more than 5 words pass with nothing finishing; first item tied to the 4th to 6th word; a drawing's word at least 3 words after the
previous item's; about 4 words of pen time for a drawing, 1 or 2 for an arrow; 1 or 2 marks; lists at most 4 lines of 1 to 3 words; drawings size l; labels 1 to 3 words, tool pen; numbers size l or xl; one drawing or text per zone;
last beat underlined twice; arrows never across a third item.

What v3 does not repeat (WP1 rule-move table R124-R127): "write the narration so that it names what is drawn" (a beat-sheet rule now, in the look snippet), "a beat that writes its own title always gets a
new board" (code: `compose`), the second statement that arrows join neighbours, and the shorter new-drawing example.

## Offline comparison, v2 against v3, on the saved plans (no model, USD 0)

Same input, same recorded model answer. The four plans of `tests/fixtures/whiteboard_plans/review_cost_qa_2026-11-28.json` are real QA plans of 2026-11-28 as they stood just before v2's review, with the
director's recorded rewrite. v2 = `whiteboard_policy.review` with that answer; v3 = `whiteboard.review` with the same answer as its round-1 reply (round 2 gets an empty answer, i.e. the model mends nothing more).

| Plan | Boards | Failing as written | v2 final failing | v3 final failing | Items / board, solid / board, coverage, pen busy (v2 = v3) | v3 patch rounds |
|---|---|---|---|---|---|---|
| p3 fr 16:9 | 4 | 2 | 0 | 0 | 12.8, 8.2, 0.382, 0.57 | 1 |
| p4 de 16:9 | 5 | 3 | 0 | 0 | 10.2, 7.0, 0.345, 0.63 | 1 |
| p5 it 1:1 | 6 | 2 | 0 | 0 | 7.2, 5.0, 0.427, 0.64 | 1 |
| p7 nl 16:9 | 4 | 3 | 2 | 2 | 11.2, 7.8, 0.386, 0.62 | 2 (second answer empty) |
| **Total** | **19** | **10 (53 %)** | **2 (10.5 %)** | **2 (10.5 %)** | identical boards on every plan | |

* The final plans are **identical** (`beats` equal, every score number equal): the v3 loop with the same answer reproduces v2's pass rate and density exactly. Boards that pass are never touched
  (`test_a_plan_whose_boards_all_pass_makes_no_model_call`); only failing boards are in the message (`test_the_loop_only_sends_the_boards_that_fail...`).
* **Density limits**: no beat holds more than the sanitizer's 20 items / 9 drawings and writings (`engine/scenes/elements/whiteboard.py` `MAX_ITEMS`, `MAX_SOLID`, both planners), and per board
  v3's item and solid counts equal v2's on every plan (`test_no_board_has_more_items_than_v2s_density_limits_and_none_is_thinner_than_v2s`). The saved shipped v2 plans
  (`es_vacuna_916_r2`, `fr_sea_salt_r2`, `vaccine_es_916_qa`) are inside the same limits (largest beat 10 items, largest board 17).
* v2's reference rate from the live studies: 4 of 36 boards failing after the review (11 %, 8 runs, `WHITEBOARD_VACCINE_REGRESSION_2026-11-28.md`); 2 of 19 here (10.5 %): the same.
* Rewrites that score worse are not kept (`test_a_rewrite_that_scores_worse_is_not_kept`); after 2 rounds the plan equals v2's model-free result (`test_at_most_two_rounds...`).

## What the offline comparison cannot show (open until the live run)

The comparison above fixes the model's answer, so it proves the **loop** is v2-equivalent. It cannot show whether the v3 **board pass** (WP1 prompt, written after the narration instead of with it, Sonnet medium)
produces boards that fail the score as rarely as v2's one-call plan did (v2: 0 to 3 of 4-6 boards failing before the review, mean 1.5 per video; 0.5 after). The one live plan-only run
(`scripts/v3_whiteboard_plan_only.py`, below) is the first sample; one run is not a proof either way, as `WHITEBOARD_VACCINE_REGRESSION` showed (run-to-run variance 0 to 3).

## Live run (R182): not executed

The one allowed plan-only run (1-minute whiteboard, QA, cap USD 0.25) was blocked by the permission system when started (a paid Bedrock call from this session was denied), so nothing was spent and no live
fixture exists. Everything needed is ready:

```
AWS_PROFILE=qa python3 scripts/v3_whiteboard_plan_only.py --out backend/tests/fixtures/v3/whiteboard_live_1min --max-cost 0.25
scripts/record_test_run.py --by wp4-v3-whiteboard --manual --result pass --notes "live plan-only whiteboard run, spend USD x" --artifact backend/tests/fixtures/v3/whiteboard_live_1min.report.json
```

It writes `.plan.json`, `.report.json` (spend by stage, score first and final, patch rounds) and `.record.json` (every model reply in order). `test_the_recorded_live_whiteboard_run_replays_offline_to_the_same_plan`
is skipped until `whiteboard_live_1min.record.json` exists, then replays the whole run through `direct()` with no model and checks that the plan and its score are reproduced.
Expected cost (estimate, not measured): beat sheet 0.03-0.05, board pass 0.05-0.10 (thinking is most of it), 0-2 patch rounds 0.02-0.08 each: about USD 0.10-0.25, so the cap can bind on a bad draw.
The request is the same as the saved v2 reference (es, 9:16, 1 minute, vaccines) so its score can be set beside the 8 v2 runs.

## Risks

1. Board-pass quality is unmeasured live (above). Mitigations in code: v2's whole model-free repair chain, the score loop on the same thresholds, the v2 fallback for any stage failure in `director.direct`.
2. The narration is written before the boards (v2 wrote both in one call, so the writer could name what is drawn). If narrations name few drawable things, boards fail `count`; the model-free `fill_words` and the
   loop address it, and the look snippet of the beat sheet carries the rule. Watch the first live videos' `plan["whiteboard"]["score"]["first"]` against v2's.
3. A patch round is a Sonnet medium call with a thinking-heavy output (v2 measured USD 0.02-0.15): two rounds can cost twice v2's single rewrite. Round 2 only runs for boards that still fail after round 1.
4. `compose` regroups the whole trial plan, so a kept rewrite takes the whole trial boards (as in v2); a kept rewrite never lowers the number of passing boards (`score.better`).
5. The conversation reuse is skipped for staged videos and after a narration change (fresh conversation, same system prompt): correct, but a cache miss on the earlier turns.
6. `whiteboard_policy._repair` is a private v2 function used on purpose, so v3 repairs exactly as v2 does; a rename in v2 breaks `test_v3_whiteboard.py` at once.
