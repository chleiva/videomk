# Board scenes in any video (R317) and cartoon only when asked (R319), 1 Dec 2026

## Verdict (R317)

1. A general video could not contain a board because the board was built as a whole-video LOOK, not as a scene type: seven separate gates each said "only in a whiteboard video".
2. The planner never "thought of it" because it never saw it: the scene menu and the `scene_type` enum of a real-look video did not list `whiteboard`, so the model's grammar could not even write the word.
3. The owner's video (9:16, 183 s, Spanish) went to web research; with web research Auto offers one look only (footage). The whiteboard look was not a candidate, and it would have been all or nothing anyway.
4. Its 19 beats were 17 graphics and 2 photographs. About 7 of them (two timelines, a steps list, a diagram, an icons list, two bullet lists) explain a process: a board would have drawn those better.
5. Nothing in the render blocks a board inside another theme: the element paints its own paper, captions carry their own pill, the timeline links boards run by run. There is no pen sound today, so nothing to mute.
6. Built, behind the knob `board_scenes_in_any_video` (default ON): ONE more line in the scene menu, the existing board step for the chosen beats, deterministic limits in code, per-beat fallback.
7. Limits: at most a quarter of the beats, at most 2 board beats a minute, 12 a video; a board is 1 to 3 beats; 2 other scenes between boards; never beat 1; never a pause.
8. A whiteboard video is unchanged: saved plans and every existing prompt hash to the same value as on main (tests).
9. Extra cost when the planner uses boards: about USD 0.03 to 0.10 a video (one board pass, at most one rewrite); USD 0.00 when it chooses none.
10. Not proven live: the one paid plan-only run picked the whole whiteboard look by itself, so the mixed path has not yet been seen with a real model (see "Live check").

## 1. Why it could not happen: every gate

| # | Gate | Where (origin/main) |
|---|------|------|
| 1 | Scene menu: a real-look video lists the plain and specialised types only; `whiteboard` is listed only when the look is whiteboard | `engine/v3/prompts/menu.py:61, 72-91` |
| 2 | Enum: `Run.types` is the menu's list and the beat-sheet schema's `scene_type` enum is built from it; the element is `hidden` | `engine/v3/stages.py:441, 622`, `engine/v3/schemas.py:73-78, 229`, `engine/scenes/elements/whiteboard.py:422` |
| 3 | Look choice: whiteboard is one DIRECTION for the whole video; under Auto it is offered only for some kinds of video and never with web research, photos or a deck; the policy is on only for that look | `engine/art_direction.py:191-206, 295-299` |
| 4 | Plan validation: a `whiteboard` scene outside a whiteboard policy scope is refused and becomes a title card | `engine/plan.py:617-618, 625-629` |
| 5 | Look enforcement: in a real-look video every board is converted to bullets or a card; the look's share must be 100 % graphics and media | `engine/art_direction.py:26, 629-634` |
| 6 | Whole-video behaviour tied to the same flag: theme forced to paper, text beats turned into boards, settle and the score loop only when `policy.allowed`, drawing search context only then | `engine/whiteboard_policy.py:1301-1337, 970-974`, `engine/v3/director.py:251-253, 348-349, 406-408`, `engine/v3/whiteboard.py:211` |
| 7 | Board prompt written for a whole video ("the first beat opens the first board with the video's title", "the LAST beat sums up", "ends the video on all boards together") | `engine/v3/prompts/whiteboard.py:7-11` |
| 8 | Props stage: a failed board pass raises (the video fails); the "too many scenes without props" check is skipped whenever a sheet has a board | `engine/v3/whiteboard.py:83`, `engine/v3/stages.py:1454, 1641` |
| 9 | Warning "whiteboard twice in a row" is filtered only for the look | `engine/plan.py:510`, `engine/v3/director.py:407` |

Not gates (they already work for a board anywhere): the timeline links each run of consecutive boards on its own (`engine/whiteboard_policy.py:928-967`, called from `engine/timeline.py:213`); the element paints the whole frame with paper (`engine/scenes/elements/whiteboard.py:393`); captions draw their own box (`engine/scenes/captions.py`); cue timing is per scene (`engine/sync.py:235`); edits re-tie a board to its words (`engine/edits.py:82`); the first-video gate scores any board it finds (`engine/first_gate.py:147`). Sound: there is no pen sound in the engine (`engine/audio.py`), so nothing changes.

## 2. The owner's video (read only, counts only)

- Found on QA: 9:16, 1080p, Spanish, 183 s, planner v3, created 2026-12-01 11:22 UTC.
- Look: Auto, applied `real`, recipe `footage`, candidates `["footage"]`. Why: the request went through web research, and with web research `candidates` returns footage only (gate 3). `auto_hold` was `["cartoon"]`; the whiteboard was not held, it was simply never offered.
- Scene types (19 beats): stat 4, bullets 2, timeline 2, kinetic_text 2, chart 2, image 2, icons 1, area 1, steps 1, diagram 1, checklist 1. By time: 90 % graphics, 10 % photographs.
- Beats a board would explain better: 6 (timeline), 11 (timeline), 12 (steps), 17 (diagram); possibly 2 (icons), 5 and 8 (bullets). Under the limits below (4 board beats for 19 beats) that is two boards, for example 11-12 and 17.

## 3. Design

- Menu, not rules. `Case.board_scenes` adds one entry after `timeline`: "a hand-drawn board: a marker draws simple pictures, labels and arrows as the narration names them; how something works, a process, a cycle, cause and effect; two or three beats in a row share one board". Nothing else in the beat-sheet prompt changes (a test compares the two menus).
- Offered when (`engine/board_scenes.offered`): the knob is on, the WHITEBOARD switch is on, the look is real, the video is a minute or longer, no own photos or videos, no deck, no cast of speakers. Web research does not exclude it. Serious topics may use it.
- Policy: the video gets `whiteboard_policy.Policy(allowed=False, scenes=True)`: board scenes pass validation, but nothing of the whole-video look runs (no paper theme, no "every beat a board").
- Limits in code (`engine/board_scenes.py`): see the numbers below. First as repair requests to the writer (the pattern the photo, clip and element budgets already use), then settled by code: a beat over the limits gets a normal type (`diagram`, `bullets`, alternating) before its props are written; the finished plan is checked once more.
- Board step: the same board pass (Sonnet medium, free JSON, same sanitizer). Its system prompt differs from the whiteboard video's in two paragraphs only (no "first board opens the video", no "last beat sums up", no final view of all boards).
- Fallback, per beat: the pass fails or a board is still refused after the rounds -> that beat becomes `diagram`/`bullets` and gets props from one ordinary props request; if that fails too it is a card, as for any scene. The last step (`finish`) never raises.
- Quality: the same `compose`, `retie`, `keep_busy`, score and model-free repairs; at most ONE rewrite round (a whiteboard video has two). A board that still has a hard defect (overlap, off the board, a mark through something) becomes a normal scene; softer complaints ship, as in a whiteboard video.
- Drawings only: the board menu is the drawings library; presenter and cast figures are excluded (R319 below). No cartoon character can be placed: `presenter` and `vector_scene` are not on a real video's menu.
- Render: no code change needed. The board scene carries its paper; the video's theme, captions, music and closing card stay. In and out are the normal cross-fades. A run of one board has no pan and no final "wall".

### Limits chosen

| Limit | Value | Why |
|---|---|---|
| Share of beats | 25 % | the menu's own "about one beat in four" for anything that is not a plain picture |
| Per minute | 2 board beats (one two-beat board a minute) | a board is an insert, not a look |
| Per video | 12 beats | cost bound of the board step |
| Run | 1 to 3 beats | `whiteboard_policy.BOARD_MAX_BEATS`, as today |
| Spacing | 2 other scenes between boards | so two boards never read as a whiteboard section |
| Beat 1 | never | the hook is a picture or a number; an empty sheet of paper is a weak first second |
| Pause | never | a pause holds a picture |
| Video | 6 beats or more, 1 minute or more | shorter videos use the short-form menu (no diagrams or timelines either) |

## 4. Cost and the knob

- Model: Sonnet 5.5 medium (USD 2 / 10 per million tokens in / out). Ledger of whiteboard videos on QA (29 Nov to 1 Dec, 5 videos): board pass input 5,000 to 7,900 tokens (mostly the fixed prompt and the drawing list), output about 370 tokens a beat at the median, up to 1,500; USD 0.007 a beat at the median, 0.016 at worst. Rewrites: USD 0.026 to 0.043 for one or two boards.
- A general 3-minute video with two boards (4 beats): about USD 0.03 to 0.06 for the pass, plus 0 to 0.04 for one rewrite: USD 0.03 to 0.10. The owner's video cost USD 0.24 in all.
- Worst case, bounded by code: 12 beats, output cap 25,200 tokens for the pass and one rewrite of the same size: about USD 0.50. Not seen in the ledger.
- No boards chosen: USD 0.00 extra (about 45 input tokens for the menu line).
- Off switch: `python backend/scripts/plans_admin.py config set board_scenes_in_any_video false` (no deploy; new videos only). Default ON. It travels with the `ai_*` knobs (`common/ai_knobs.py`): the launcher writes it into the request, the Plan step reads it. A request without it (an edit, an older video, a test) runs with it off.

## 5. Live check (one paid plan-only run, USD 0.207)

`scripts/cost_probe.py` is the pattern: `engine.v3.director.direct` run locally against QA Bedrock, no render. One run: "How compound interest works for a beginner", 90 s, 9:16, English.
Result: Auto chose the WHOLE whiteboard look (11 of 11 beats boards, theme paper), so the general-video path was not exercised. Stages: s1 0.022, board pass 0.045, two rewrites 0.136. No second run was made (one run allowed).
What this shows: for a pure "how it works" request with no web research, Auto already goes all-whiteboard; the mixed video is for requests that Auto keeps as footage (web research, real things, the owner's case). Next check, when allowed: the same request with style `real` (about USD 0.10), or a deployed QA video of a topic that needs web research.
If the planner then never picks the board: the smallest structural lever is the entry's place in the menu (now after `timeline`; first among the idea pictures is the next step), not a prompt rule.

## Not verified

- The planner choosing a board by itself in a general video (above).
- A real rendered video with audio: only local stills (16:9, 9:16, 1:1, 4:5, draft size).
- Staged videos (4 minutes and more): limits run per section and again on the joined plan; covered by unit tests of the functions, not by a full staged replay.
- An EDIT of a general video that contains boards uses the same per-scene path as a whiteboard video's edit; not tested here.

---

# R319: cartoon only when the person asks

Owner (1 Dec 2026): cartoon appears only when the person selects the cartoon style or asks for it in the request. Otherwise the agent "should not even be aware that a cartoon mode exists". The sketchboard is different: it stays a tool. Confirmed reading: "animals and cartoons" means the cartoon mode's cast (characters that act or talk); a plain drawing of the subject on a board stays.
This replaces R278's "Auto may pick cartoon for some topics unless the look is held" (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): the hold is no longer what keeps cartoon out.

## What could leak before (origin/main)

| Leak | Where | Open by default? |
|---|---|---|
| Auto offered presenter / conversation / presenter_board for kids, fun, tutorial and coding topics; only the knob `experimental_looks` (through `auto_hold`) kept it out | `engine/art_direction.py:191-206, 209-213` | closed only by a knob; open if the knob is emptied, the read fails (fail open), or the stored request has no hold (retries of older rows) |
| A request naming several languages became a cartoon conversation with an animal cast, recorded as "by you", past the hold and the serious-topic rule | `engine/polyglot.py:179-204`, `engine/v3/director.py:239-246` | YES on QA |
| The polyglot extract prompt ("a children's cartoon video ... the characters", a list of character ids) was sent for any request with a languages cue, whatever the look | `engine/polyglot.py:109-121` | YES on QA |
| The Auto look call always described three cartoon directions, even when none was a candidate | `engine/art_direction.py:162-174` | YES (whenever Auto had two candidates) |
| A whiteboard chosen on a stage without the whiteboard fell through to Auto with nothing held | `engine/art_direction.py:267, 281-283` | no stage is set up that way today |
| Board menus always offered presenter-like figures (someone presenting, pointing, a teacher at a board, two people talking) and a "friendly robot" | `engine/whiteboard/retrieval.py:26-30` | YES |
| A character or mascot could be asked for as a new drawing ("friendly fox", "talking owl") | `engine/object_ondemand.py:33` | where drawings on demand are on |
| Already closed: a `presenter` or `vector_scene` cannot be named in a non-cartoon beat sheet (enum), is refused by plan validation and converted by the look enforcement | `engine/v3/schemas.py`, `engine/plan.py:619-622`, `engine/art_direction.py:629-634` | no |

## The rule, in code

- `art_direction.candidates`: no cartoon recipe, ever. `decide` has a last gate: any cartoon recipe under Auto becomes footage (`CARTOON_NOT_ASKED_DROPPED`).
- `art_direction.cartoon_asked(prompt, options)`: the one fact. True for the form (look or style cartoon, a cast, a presenter character) or the words (`common/looks.wishes`: cartoon, characters).
- Polyglot: `shape_options` makes a cartoon conversation only when `cartoon_asked`; the director does not call the extract step otherwise.
- `AUTO_SYSTEM`: the cartoon lines are gone (Auto can no longer pick them).
- Validator `art_direction.drop_unasked_cartoon`: a cartoon or character scene in a non-cartoon plan becomes a normal scene; log `CARTOON_NOT_ASKED_DROPPED`, ledger note `cartoon_not_asked_dropped`.
- Boards: `retrieval.CAST_FIGURES` (`person_presenting`, `person_pointing`, `teacher`, `two_talking`, `robot`) are not offered to a board and, if named, are drawn as `person_standing`. The library has no tag that separates a character from a subject drawing (the tag "cartoon" sits only on the plain cat and dog), so this is a list by id. Kept: the 20 animals, the plain people (doctor, scientist, family, person_*), the faces. On-demand drawings refuse mascot, character, cartoon, talking, puppet, avatar, presenter.

## Exceptions kept in non-cartoon prompts (asserted in tests)

"Write the way a good presenter talks" (core prompt: a manner of speaking); "the studio casts the closest voice" (voices); "clean animated titles, charts and maps" (the footage direction); "an animation, diagram, simulation" (what stock footage must not be); "characters" as a length in letters. The request check (`common/intake.py`, `common/looks.py`) still names cartoon and characters: it is the reader of the person's wish, not the planner.

## Open, for the lead

- Word-cue false positives: `common/looks.py` reads some ordinary requests as a character wish ("How to travel with a cat", "Tips for talking to people at parties", "The history of cartoons"). Those still become cartoon "by words". Not changed here: tightening the patterns needs its own table of requests.
- The typed wish of the request check (`look.wish`) is not passed to the planner: only the word cue and the form are. A request whose words the cue misses but the model reads as cartoon now gets no cartoon (before, the lifted hold let Auto pick it). To honour the typed wish, the launcher must pass it and the Plan step must forward it (`sf_launcher.py`, `plan_handler.py`: outside this change).
- A multilingual request without a cartoon wish is now a normal video with no note saying why the languages were not used.
- Tests of older behaviour updated: `test_art_direction.py`, `test_look_aware_options.py`, `test_auto_hold_r278.py`, `test_polyglot.py`, `test_polyglot_path.py`. Two failures found there were older than this work (a stale test spy; a fixture line dropped as a repeat) and were repaired in the tests.
