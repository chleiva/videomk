# R541: diagram v3 (the owner-approved prototype of R522 section 11, in the real engine)

Knob `diagram_v3_on` (stage default `PLANS_DIAGRAM_V3_ON_DEFAULT`: on QA, off in production; a stored value always wins; no deploy needed to flip it:
`plans_admin.py config set diagram_v3_on true`). Off = every timeline and frame is what it was, byte for byte (the calm pins prove it).

## What it does

| # | Piece | Where |
|---|---|---|
| 1 | **Renderer.** One system: the hero (result, hub or decision) biggest and filled in the accent; cards (white on paper, frosted glass over a picture or the dark background); thick tracks that fill from item to item as the narrator reaches it, the connective word written on the track; the item being said lit, the ones before solid, the ones after empty slots; numbers only where an order exists (chain, ring). Layouts: statement hub, step ribbon, ring, tree, versus, list, icon row. Shapes 16:9, 4:5, 1:1, 9:16. Sizes come from the frame's free box (`ctx.box`) and its type scale; a label that cannot fit whole at 26 px makes the scene fall back to the old drawing (a word is never cut). | `engine/scenes/diagram_v3.py` |
| 2 | **Backgrounds.** Every scene v3 draws sits on a backdrop (the R424 picker: the video's own verified picture, a clip frame, a shipped loop or the dark procedural background; never plain). New picture treatment `photo2`: lighter blur (about 7.5 design px instead of 24), dimmed 20 %, a scrim darkest behind the header and the cards, frosted cards on top. A statement hub and a versus (named parties) never get a picture, only the dark background. | `engine/backdrop.py` (`tr: "photo2"`), `engine/diagram_v3_plan.py` |
| 3 | **Reveal.** Items appear on the narration's cues (`props.cues`), the hero first; the track fills over the last 0.45 s toward the item just said. | `Reveal` in `diagram_v3.py` |
| 4 | **A diagram must earn its arrow.** Prompt: the menu line and intro say so and `diagram` counts as a specialised type (the 30 % cap). Deterministic net at the timeline step: a diagram with no arrows becomes `icons` (every item has a sure symbol) or `bullets`; the parts of one thing, places, two nodes become `bullets`; dates become a `timeline`; more than 2 diagrams in a video under 3 minutes keeps the two strongest. Recorded in `timeline.diagram_v3.converted`. | `engine/v3/prompts/menu.py`, `engine/v3/stages.py`, `engine/diagram_v3_plan.py` |
| 5 | **16:9 timeline margin.** The first card started at x 60-80 instead of the 140 px side margin (the R528 open item). Owner approved re-recording the pin: `calm_golden_text_r424.json` and `calm_golden_flow_r431.json` re-recorded (the `timeline_16x9` frames at 2.5 s only). This fix is NOT behind the knob. | `engine/scenes/viz_scenes.py` |
| 6 | **Calm.** Knob off: nothing of the above runs (the marks are written only with the knob on; `backdrop.py` changes only for `tr: photo2`). | calm pins R341, R424, R425, R431, R432, R434 |

## Not done / left

- Pictures behind a beat only when the beat names a place or thing: today the R424 picker with its R430/R492 reuse and word-overlap rules decides; a planner `backdrop_subject` is not built.
- `icons` scenes with photo or illustration cards (R376 `card_style`) keep their own drawing.
- A chain of 7-8 nodes, a stack and a cycle in a graph are drawn by the old code.
- Places stay `bullets` (a map needs a located place); people are covered by the prompt only.
- Spend: USD 0 offline; the live checks are in the evidence notes of the run.

## R544: a chain or a loop stays a diagram (root cause of the "zero diagrams" live run)

Live QA run of 4 Dec 2026 (planner v3, look real, 16:9, about 2 min, prompt: hurricane formation as a cause-and-effect chain, the water cycle as a loop, then hurricane vs thunderstorm): 17 scenes, no diagram; the chain and the loop became a gallery, a clip and an image.
Found offline by replaying the stored plan (`tests/fixtures/r544_hurricane_live_plan.json`, no model call).

**Root cause.** Not the writer and not the 2-per-video cap. The picture rule of the video (pictures On, visual tier: 2 beats in 3) counted only image, gallery, clip and map as pictures: 12 of 17 beats had to be photographs, leaving 5 beats for every stat, scale
compare, versus and diagram. Those 5 were used (3 stats, a scale compare, a versus). The floor repair names the plain, non-photograph beats first, and a diagram is one of them, so a diagram beat was turned into a photograph; the prompt note ("a diagram between pictures is fine, at least 2 in 3 carry a
picture") pushed the writer the same way before any repair. R541 also counted a diagram as specialised seasoning (30 % cap), which took one more of the same few slots.

**Fix (all behind `diagram_v3_on`; knob off is byte-identical).**

| Piece | Where |
|---|---|
| One cap for every place: at most one diagram per 45 s of video (at least one), never two in a row, the strongest stay. Replaces R541's "2 under 3 minutes" (a long video had no cap at all). | `common/diagram_caps.py`, `engine/diagram_v3_plan.py` (`assign`), `engine/v3/stages.py` (`sheet_problems`: "too many diagrams") |
| Within that cap a diagram counts as a picture for the floor (it is drawn on a picture backdrop of its own): the floor no longer converts it, the verdict, the look record and the delivery record (`delivered.diagrams`, `floor_ok`) count it. | `common/pictures_choice.py` |
| A diagram no longer counts as specialised seasoning. | `engine/v3/stages.py` |
| Prompts: the menu line says a chain, loop or hub whose arrows the narration says IS a diagram (counts as a picture, about one per 45 s, never two in a row); the pictures notes say not to turn it into a photograph. Weak content (list, places, dates, parts of one thing, two nodes) is still refused and converted by the R541 net. | `engine/v3/prompts/menu.py`, `genres.py`, `pictures_choice.beat_sheet_note` |
| Versus: rows not said yet are not drawn (no empty bordered slots from the first frame); row labels 34 design px instead of 26 (about 17 px on a 960-wide preview, was 12), shrinking to 24 only if needed, a word is never cut (no fit falls back to the old drawing). | `engine/scenes/diagram_v3.py` |

Tests (replay of the stored plan, USD 0): `tests/test_diagram_natural_r544.py`, `tests/test_versus_slots_r544.py`; the R541 cap test was rewritten for the new cap.

**Live check (QA, 4 Dec 2026, commit 79b968a4, planner v3, look real, 16:9, about 2 min, same hurricane / water cycle / versus prompt; one run, USD 0.41 total: cost_usd 0.347 + render):** 17 scenes with 2 diagrams (a 3-node step ribbon for the chain, a 5-node ring for the water cycle, with the narration-timed reveal), the versus (rows appear as said, no empty slots, row labels legible), plus stat, clip, image, map, counter, gallery and kinetic text. Before: 0 diagrams. Open item seen: this run's picture share was lower (7 of 17 delivered, floor not met, 4 pictures short because the writer used title cards for several beats); that is the writer's choice and the picture floor's existing never-hard behaviour, not the diagram change; the record says it.
