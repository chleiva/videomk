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
