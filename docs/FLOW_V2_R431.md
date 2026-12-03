# R431: flow v2, the flow (`diagram`) scene designed for its content

Owner, 3 Dec 2026, on the QA scene "Empires along the Silk Road" (five rounded pills, Han, Kushan, Parthia, Rome's eastern provinces, Venice, joined by small orange arrows, on a pale card): "looks like a technical slide in a history presentation. Flows are fine, but they should be way more adapted, natural, visually appealing."
Spend: USD 0 live (no model, speech, image or render-service call, no video). Local rendering of invented content only.
This work changes HOW a diagram the planner already chose is drawn. It does not touch WHEN a flow is chosen (planner, director) nor which backdrop is reused (another agent's files: `v3/`, `backdrop_plan.py`, `stock.py` are unchanged).

## Audit: what reached the flow renderer, and what was wrong

The scene is the built-in `diagram` (`scenes/flow_scenes.py`, laid out by `scenes/diagram_fit.py`, R235): nodes and edges, four looks (`cards`, `pills`, `ladder`, `stack`) and an accent chosen by the director, a faint dot grid, nodes as pills or cards with a number or icon tile, orange arrows. The content that reaches it: process steps, chains of causes, sequences of empires, places, people and eras, pipelines, hub-and-spoke ("one thing, many users"), cycles, and a few branching graphs. One renderer treated them all alike: every sequence became a row of pills (a snake after 5), every look had the same weight, the director's `accent` was nearly always `amber` (the orange of the QA video), nothing used the shape of the content (a route, a timeline, growth, a hub, a loop), and text in a node was the only illustration.
`flowchart` (decisions and branches), `steps` (R410 cards), `timeline`, `sequence` and `funnel` are other scene types with their own renderers; they are not changed (pinned byte-identical).

## The six variants, and how one is chosen

Chosen by `engine/flow_pick.py` (pure: props, aspect, style; no model, no clock) at render time, with the real font: the candidates are tried in order and the first whose text fits whole is drawn.

| Variant | What it is | Chosen for |
|---|---|---|
| `journey` | a winding route with numbered (or iconed) waypoints; a road band, a pen-head dot that draws it on, the current stop lit with an accent line under its name. 16:9: a wave, names above and below; tall and square: a trail on the left, a text column on the right | the default for a chain: places, eras, people, empires, short stops |
| `ribbon` | 16:9: a ribbon with era chips alternating above and below, a year or century in a label becomes the chip's kicker (`1440: Gutenberg's press` -> kicker 1440); tall and square: a vertical timeline | dated labels (60 percent or more carry a year, century or era); long labels in 16:9 |
| `stairs` | ascending blocks (16:9) or bars that grow longer (tall and square), a flag climbs to the stop being narrated | growth words in the title or labels (grow, scale, level, stage, tier, ladder, progress, crecimiento, nivel ...) or the director's `ladder` look |
| `radial` | a hub with spokes (16:9: round the centre; tall and square: hub on top, two-column fan), or a loop (16:9: chips round an ellipse with curved arrows; tall and square: a racetrack, a triangle for three) | a star (one node with 3 or more outgoing, or incoming, edges that touch every other node) and a closed loop of 3 or more |
| `cards` | vertical story cards on a thread, a badge on the thread | tall and square frames with sentence-like labels (38 characters or more, or 4 words on average), and social style in tall frames |
| `glass` | a minimal chain of frosted chips (the R426 glass vocabulary) with thin connectors, over the video's own backdrop; 16:9 one row (up to 5) or two rows running back | the editorial (formal) style, any chain; the plan step asks the R424 picker for the backdrop |

Order for a chain: glass (editorial) first, then stairs (growth only), ribbon (dated), ribbon or cards (long labels), cards (social, tall), then journey, ribbon, cards as the tail; stairs and cards drop out when a connector has a label (they have no connector). A free graph (branches that merge, several starts) is not a v2 case: it keeps today's layered diagram. `2` and `3` nodes are drawn at their own scale (bigger markers, bigger type, not stretched across the frame).

The style is the video's `visual_style` (R426: editorial, documentary, social); without it the look is documentary. Style changes the palette family (documentary teal / violet / emerald / sky / indigo, editorial sky / indigo / teal, social violet / rose / emerald), the type (social 1.08x, editorial 0.97x) and which variant leads. The director's `style` and `accent` are no longer used by v2 (never the orange default; `ladder` is read as "growth").
Icons: the bundled Lucide set. The writer's icon, else the node's own words (`flow_pick.HINTS`: port -> anchor, empire -> crown, harvest -> wheat, trade -> handshake ... 120 words, every name checked against the set by a test), else the number; fewer than half have a picture: all are numbered (as in a list).

## The knob and the plan step

`flow_v2_on` (`common/plans.py`, `ai_knobs.py`, `plans_feature.py`, `plans_admin.py`): `None` = the stage default `PLANS_FLOW_V2_DEFAULT`: **ON on QA, OFF on prod**, a stored value always wins; runtime `plans_admin.py config set flow_v2_on true --stage prod`, no deploy. It travels in the request's `ai` and is read by the timeline step (`engine/timeline.py`, 6 lines).
With the knob on, `engine/flow_plan.assign` writes `props.flow_v2 = {"st": style, "calm"?: true}` on every diagram scene that has a variant (a chain, star or loop of 2 to 8 nodes), only in the footage look with the paper board (`backdrop_plan.applies`: a whiteboard, cartoon, neon or night video keeps its diagrams), and for editorial chains asks `backdrop_plan.assign` for a backdrop (a backdrop another step chose is kept). The timeline records `flow_v2: {style, scenes, calm, backdrops, kinds}` only when at least one scene was marked.
Knob off: nothing runs, no prop, no timeline key, no chunk hash changes; a marked scene for which no variant fits (very long words, an odd graph) is drawn by today's code, byte for byte. No new AWS resource (main stack stays at 496/500).

## Text fit, safe area, contrast, motion

- Every label goes through `engine/text_fit.py` (`fit_block`, `fit_line`) with the real font, at layout time. A variant whose text would lose a word (ellipsis) is not used; a hyphenated very long word is the last resort and is logged (`text_fit_degraded`). Layouts are pure and cached per scene. Safe area = the R426 safe box (content box above the caption band, less the 9:16 button strip); the watermark is a final layer (`test_watermark_r408` unchanged, green).
- Contrast: palettes come from `style_kit` (ink 4.6:1 on both ends of the fill); a previous node's fill is shaded towards the extreme its ink reads best on (so the ink only gains contrast), its text never fainter than 0.78 of the theme text (4.5:1 on all three themes, tested); glass text is white on the dark glass (9.4:1 on the worst picture).
- Motion: nodes ease in on the narration cue (`props.cues`), the connector draws on toward the new node (a dot at its head), the current node is lit (halo, glow that follows it, an accent line), the previous ones dim; stairs grow from the baseline. `calm` (reduced motion): only fades, no pulse, no travelling dot, no pops (a test proves two samples of a settled scene identical).
- Reveal order is the legacy layer order (`sync.diagram_order`), so the cues of a plan still land on the right node.

## Review material
`/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/flow_r431/`: `contact_<16x9|9x16|1x1>_<paper|midnight>.png` (rows: Silk Road, dated events, growth, hub, loop, long steps, two nodes; columns BEFORE | documentary | editorial | social), `full_silk_*` (full size), `strip_silk_<aspect>.png` (the reveal at 0.3, 1, 2, 3, 4.2, 6 s). Script: `python backend/scripts/flow_stills_r431.py --out <dir> --strip`. Invented content only; the editorial backdrop is an invented picture.
Cost: warm per-frame 1080p design size, 20 frames x 5 contents x 2 aspects: before 133 ms, v2 documentary 142 ms, v2 editorial (glass) 120 ms (a loaded 16 GB Mac, load 16; the difference is inside the noise); peak memory of the whole stills run 1.2 to 1.6 GB (the same as the R426 stills; no new cache beyond a few cached sprites and one layout per scene).

## Tests
`backend/tests/test_flow_v2_r431.py` (207): knob and stage default, picker rules (dates, topology, growth, long, social, editorial, connector labels), hint icons exist, plan marks (calm, other looks untouched, backdrop for editorial, idempotent), the timeline off/on, layouts proven inside the safe box for 11 contents x 4 aspects x 3 styles, awkward text (very long words, German, CJK, emoji, Spanish, Cyrillic) x 4 aspects, 2 to 8 nodes, no overlap between bodies or texts, the road never through a label, connector labels placed, contrast (3 themes x 3 styles x shades), no orange default, every variant draws at every moment and is deterministic, marked-but-unfit = today's diagram byte for byte, calm is motion free, cues, caption band and watermark corner clear.
Calm pin recorded BEFORE the change: `backend/tests/test_calm_golden_flow_r431.py` (`fixtures/calm_golden_flow_r431.json`: 10 diagram contents in 3 aspects, plus flowchart, sequence, funnel, versus, steps, timeline in 2 aspects). Green, together with `test_calm_golden_r341`, `test_calm_golden_text_scenes_r424`, `test_maps_calm_golden_r425`, each in its own process.
Failing on main before this work, unchanged: `test_plans.py::test_photos_per_video_follow_the_plan`, `::test_an_unlimited_account_is_held_only_by_the_technical_maximum`, `test_plans_cdk.py::test_plans_stay_frugal_with_cloudformation_resources`, `test_timeline_r296.py::test_a_raw_video_row_keeps_where_the_phone_said_its_time_came_from`.

## Not done, next
- A free graph (branch that merges, several starts) and the `flowchart` / `steps` / `timeline` scenes keep their renderers (decisions and branches have no natural route); a branching variant would be the next slice.
- Social style differs from documentary by palette and type size only; a bolder grammar (stickers, capitals) belongs with the R426 caption variant.
- Real photographs under the editorial glass were judged on invented pictures: judge on 1 to 2 real QA videos before the prod flip (`plans_admin.py config set flow_v2_on true --stage prod`).
- CJK, emoji and RTL are laid out by measurement only (the scenes engine ships Inter only; same limit as R235).
