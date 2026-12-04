# R528: diagrams, the small renderer fixes (item 2 of R522)

Owner, 4 Dec 2026, on the ranked plan of `docs/DIAGRAMS_REVIEW_R522.md`: "Small rendered fixes, good ... all sounds good to me", with his OK to
re-record the pinned calm frames of the diagram family where the fix improves them. This is item 2 only: a conservative first step in the
existing renderers. The redesign ("diagram v3", its own knob) and the planner rules (item 1) are separate tasks and were not touched.

Spend: **USD 0** (no model, speech, image or render-service call; no deploy; no knob change; no mobile file). Everything below was drawn
locally by the real `Renderer`.

## What changed

| # | Where | Change |
|---|---|---|
| 1 | `scenes/flow_scenes.py` `diagram_ordered`, `icon_for_node`, `_node` | **Numbers 1, 2, 3 only where the content has an order.** The rule comes from the scene's own shape (`flow_pick.topology`): a chain or a loop is ordered; a star (a hub and its members: the UN and its five countries, six companies), a free graph, the parts of a stack (`flow_pick.features` `stack`) and nodes without arrows are not. A boolean `ordered` prop wins when present (the planner sends none today, and the sanitizer does not keep one yet). Without order, a diagram whose nodes mostly have no icon gets **no badge at all**: no tile, the words centred in the card (they were fitted to the narrower box beside the tile, so they still fit). Where most nodes have an icon the old rule stays (icon, else the plain marker). |
| 1 | `scenes/flow_v2.py` `_icons`, `build`, `_marker` | The same rule in flow v2 (QA): a hub's spokes and a stack's parts are never numbered; a node without icon gets a small plain dot in its marker (`NO_BADGE`). Chains and loops keep their numbers. |
| 1 | `scenes/flow_scenes.py` `sure_icon`, `plan.py` diagram nodes, `flow_v2._icons` | **Sure icons only.** The writer's node icon word is resolved with `card_style.confident_glyph` (the icon's own name or a curated synonym; never a tag, fuzzy or neutral match, never a forbidden alarm glyph the label does not name). Refused before, now: `alert` (was `rss`), `arrow` (was `log-in`), `coin` (`bitcoin`), `bill` (`euro`), `step` (`dot`), `crowd` (`crown`), `nation` (`exclamation-mark`). A refused word gives no icon (the rule above then decides number or nothing). The automatic match of a label's words (`style_kit.match_icon`) already had that floor. List icons (`bullets` `icons`, `clean_icon`) were left as they are: they are pinned by other calm pins. |
| 2 | `plan.py` `_diagram_nodes_kept` | **The hub survives the trim.** The sanitizer keeps 8 nodes; a star written spokes first with 9+ nodes lost its hub (8 unrelated names). Now the node with the most connections (3 or more), when it falls beyond the 8th place, replaces the last spoke: a star of 7 spokes and its hub. A diagram of 8 nodes or fewer, or whose hub is already among the first 8, is unchanged. |
| 3 | `scenes/diagram_fit.py` `FRAME_MIN`, `_plan_diagram` | **Type size from the frame, not the longest label.** The plan first aims at 38 x the frame's type scale (16:9 38, 9:16 46, 1:1 43, 4:5 44) and tries every arrangement there (grown boxes, rows, columns), then steps down 4 % at a time to the label-based reference of before (always tried exactly), and only below that does a plan count as shrunk (last resort, logged as before). Example: the Silk Road cards in 16:9 were 34 px because "Rome's eastern provinces" had to fit a narrow card; now 38 px in taller cards. |
| 3 | `scenes/diagram_fit.py` `fit_to_frame` | A clean plan whose boxes and edge labels fill less than the content box in both directions grows as a whole (boxes, gaps, type, edge labels), up to 1.25x, centred, and is checked again with the same rules (every word in its box, labels in free space, nothing outside, no short word cut, the same line breaks); else the plan is kept. Most legacy plans already span the width, so it acts rarely (2 of 80 audit plans: 5-node chains in 9:16, 1.06x and 1.11x). |
| 3 | `scenes/diagram_fit.py` `_grid_candidates` | **A wrapped diagram uses the frame**: rows aim at 140 px (x the type scale in tall and square frames) instead of the smallest height that fits (the 9:16 hub used to be a thin band at 48 % of its box; now 85 %). **The hub is the hero**: up to 1.3x a spoke's height; in 16:9 a card about two spokes wide instead of a bar across the whole frame; a star keeps its spokes in two rows with the hub between them (and with more rows the hub still sits in the middle); without edge labels the rows may sit closer when the frame is short. |
| 3 | `scenes/flow_scenes.py` `layout`, `draw`, `hub_of` | In the legacy 16:9 layout a star's hub is up to 1.6x a spoke's height, and without an `emphasis` the hub of a star is drawn as the strong node (filled in the accent). |
| 4 | `scenes/diagram_fit.py` `plan_diagram` | **The never-hyphenate-short-words guard on every diagram** (the `flow_v2` mark condition is gone). "Citi- es", "Far- mers", "Practi- se" are no longer drawn by diagrams without the mark (production, where `flow_v2_on` is off). |

Not changed: the 16:9 timeline first-card margin (see open items), flowchart, sequence, funnel, versus, steps, timeline drawing, the
planner, knobs.

## The overflow audit (`backend/tests/scene_overflow_audit.py`, 792 combinations)

| | failing |
|---|---|
| R514 before its fix | 49 |
| main before this round (= R514 after) | **21**: diagram star without the mark, 3-5 short sources, in 9:16 / 1:1 / 4:5 (9); timeline 16:9, every count, both word sets (12) |
| after this round | **12**: only the timeline 16:9 rows |

The 12 left are one layout bug: `viz_scenes.draw_timeline` clamps a landscape card to x >= 60 instead of the 140 px margin, so the first
card's date and label start at 60-80. **Not fixed here on purpose**: the one-line fix moves every 16:9 timeline frame, and the 16:9 timeline
is pinned by `test_calm_golden_text_scenes_r424` (case `timeline_16x9`), which this task must leave unchanged (the owner's OK covered the
flow pin only). Fix when the owner allows re-recording that frame: in `draw_timeline` clamp `bx` to the frame's side margin (`ctx.frame.margin_x`, 140)
instead of 60 on both sides (the two R424 `timeline_16x9` frames and the two R431 `timeline_16x9` frames would change).

The 9-node star of the audit (8 sources and the hub) used to pass only because the sanitizer had dropped its hub; it now keeps the hub and
draws clean in all four shapes (spokes, hub, spokes).

The R514 open item 3 (flow v2 hub in 1:1 with six spokes does not fit its own compact layout) is not an audit failure: the fallback draws
it clean (spokes, hub, spokes). A three-column flow v2 hub for 1:1 belongs to diagram v3.

## Calm pins

`backend/tests/fixtures/calm_golden_flow_r431.json` was re-recorded with the project's tool (`python -m tests.test_calm_golden_flow_r431 --write`
in `backend/`). **33 of its 114 frames changed, in 15 of 42 cases**; all are `diagram_*` frames; flowchart, sequence, funnel, versus, steps
and timeline frames are byte-identical, and so are the other 15 diagram cases.

| case | frames (s) | why |
|---|---|---|
| diagram_hub_16x9 | 0.5, 2, 5 | the hub taller and filled in the accent (hero); no numbers on the members |
| diagram_hub_9x16, diagram_hub_1x1 | 2, 5 | "Citi- es", "Far- mers" gone: spokes in two rows, the hub between them as the hero |
| diagram_branch_16x9 / 9x16 / 1x1 | 2, 5 | a free graph: no numbers 1, 2, 3 |
| diagram_ladder4_16x9 | 0.5, 2, 5 | "Practi- se" gone: the chain is redrawn as a row |
| diagram_ladder4_1x1, diagram_stack4_1x1 | 2, 5 | type 37.7 -> 42.6 (size from the frame); the stack has no numbers (it already showed icons) |
| diagram_silk_cards_16x9 | 0.5, 2, 5 | type 34 -> 38: one row of taller cards |
| diagram_silk_cards_1x1, diagram_silk_pills_1x1, diagram_silk_pills_9x16, diagram_eight_snake_9x16 | 2, 5 | small type increase (to the frame size) |
| diagram_cause_cards_edges_1x1 | 2, 5 | type 33.6 -> 42.6 |

Before / after stills (t = 5 s, 720p, small JPEGs; left main before this round, right after): `docs/diagrams_small_fixes_r528/`
`hub_9x16.jpg`, `hub_1x1.jpg`, `hub_16x9.jpg`, `branch_16x9.jpg`, `branch_9x16.jpg`, `ladder4_16x9.jpg`, `silk_cards_16x9.jpg`,
`cause_cards_edges_1x1.jpg`.

The other calm pins were run each in its own pytest process and are unchanged: R341, R424 (text scenes), R434 (sketchboard), R425 (maps),
R432 (text over picture), R408 (watermark).

## Tests and evidence

- `backend/tests/test_diagrams_small_fixes_r528.py`: the order rule (chain, loop, stars both ways, free graph, stack, no arrows, the hint);
  a hub's members never numbered, a chain numbered; flow v2 spokes; the tile never drawn without order (rendered); loose icon words refused,
  sure ones kept (helper and sanitizer); the hub kept for 8, 9 and 12 spokes both directions and the trim unchanged otherwise; no short-word
  cut without the mark in four shapes; the wrapped star's hub between its spokes and never smaller; the 16:9 hub a card, not a bar; the legacy
  16:9 hub taller; the type aims at the frame size; a plan with room grows, one that fills its frame does not.
- `test_quality_backlog.py`: the diagram numbering check now gives its chain edges (no arrows means no numbers).
- Evidence labels (`scripts/record_test_run.py --by agent-diagrams-r528`): `r528-diagram-fixes`, `r528-calm-pin-*` (one per pin),
  `r528-r514-flow-v2-text-fit`, `r528-overflow-audit` (manual, the audit numbers).

## What a live check needs (when live spend is allowed again)

One QA or prod-like video with a diagram that is a hub (about USD 0.10-0.15): the members carry no numbers, the hub is the larger, filled
card, no word under 12 letters is cut. Not run now (no live spend).

## Still open

1. The 16:9 timeline first card at x = 60 (above): needs the owner's OK to re-record the R424 `timeline_16x9` frames.
2. The `ordered` hint: the planner does not send it and the sanitizer drops unknown props; when item 1 (planner rules) lands, it can write
   `ordered` for a sequence the shape alone does not show (a ranking drawn as a star), and `sanitize_style_props` should keep it.
3. List icons (`bullets` `icons` via `style_kit.clean_icon`) still accept tag matches ("alert" -> rss in a bullet list); changing that moves
   frames of other calm pins.
4. Landscape chains still sit in a band (they span the width; taller cards would need larger type than the width allows): that is diagram v3.
