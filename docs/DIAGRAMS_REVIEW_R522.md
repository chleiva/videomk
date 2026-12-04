# R522: why the diagrams look odd, and a redesign proposal (phase 1: review only)

Owner, 4 Dec 2026: "Maps are amazing. Charts are good. The DIAGRAMS are the only thing I have never been happy with, I don't know
why; they are a bit odd. It might work for something very technical if they are properly made."

Phase 1 is a design critique and a proposal. Nothing was changed in the engine, the planner, a knob or a deploy. Spend: **USD 0**
(no model, speech, image or render-service call). Production data was only read: the saved timelines of the QA stage
(`s3://videomk-qa-.../generation/v2/*/timeline_r*.json`, 462 videos) and the knob values of both stages (`plans_admin.py config show`).
All pictures below were drawn locally by the real `Renderer` from saved or invented props; the three mock-ups by a throw-away prototype
on the engine's own Canvas, fonts and icons (not shipped, not in the repo as code).

Pictures: `docs/diagrams_review_r522/` (small JPEGs). Full-size copies for the review page are in the session scratchpad
(`review_diagrams/media/`).

---

## 1. What customers actually saw (QA, 462 videos)

| | |
|---|---|
| Videos with a `diagram` or `flowchart` scene | **144 of 462 (31 %)** |
| `diagram` scenes | **233** (9th most used scene type: more than chart 53, timeline 81, map 32) |
| Diagrams per video | 1 in 100 videos, 2-3 in 32, 4-8 in 12 (one hash-table video has 8, a history video 7) |
| Node count | 2: 2, 3: 68, **4: 123**, 5: 34, 6: 5, 7: 1 |
| Shape (topology, `flow_pick.topology`) | chain 164, free graph 50, star 18, loop 1 |
| Drawn by | the legacy diagram (`flow_scenes.draw`) in **225 of 233**; only 8 carry the flow v2 mark. **Production has `flow_v2_on = False`** (checked today), so every prod diagram is the legacy look |
| Edge labels | 140 scenes have at least one |
| Node badge | **118 scenes show numbers 1, 2, 3 ...** (fewer than half the nodes matched an icon), 115 show Lucide glyphs (45 of those nodes the neutral dot) |

**What the 239 diagram/flowchart scenes were about** (read one by one; `scratchpad .../diag/classify.py`):

| Content | Scenes | Examples | The better scene |
|---|---|---|---|
| A real process, mechanism, causal chain or structure | 142 (59 %) | hash table (8 scenes), MOSFET, model routing, light in a raindrop, magma, a bill through Congress, Fresnel lens | a diagram, properly made |
| **A list dressed as a flow or hub** (no arrow means anything) | **44 (18 %)** | "Who it suits: Couples -> Sharers -> Families -> Home workers", "Security Council permanent members" (UN -> 5 countries), "Animal signals", "Three buckets", the six-company warning | bullets with icons, an icon row, a statement card with names |
| **Places or a route** | **21 (9 %)** | Paris historic axis (5 different videos), "Rail from Maze Hill", "The Tiber's journey", Silk Road empires, "The road to Jericho" | a map (the owner: "maps are amazing") |
| Eras, dates, an order in time | 16 (7 %) | "The tour" (first animals ... giants), "2026 opening order", Apollo 11 return | a timeline, or photographs |
| People and story characters | 10 (4 %) | "Jean frente a las trampas", "The big chase: Pancake, Pip, Sammy, Wally", "EU-UK summit" (3 politicians) | photographs, a gallery, a cast card |
| The parts of one thing | 4 | "Apollo 11 spacecraft" (drawn as a growth staircase), bridge forces, Earth's layers | an annotated picture or a cut-away |
| Numbers | 2 | "England: +0.8 %, -3.3 %, £216,000" as three boxes | a chart or stat |

So **about four diagrams in ten should not have been diagrams.** The look cannot fix those: the arrow between "Couples" and "Sharers"
says something false, and the eye reads it as a mistake.

**Timing against the voice** (`sync.py`: each node's reveal time from the renderer's own `reveal_times` vs the first time the narration says a word of its label):

| | nodes | shown within 1 s of the word | more than 1 s early | more than 1 s late | label never said |
|---|---|---|---|---|---|
| scenes with cues (166) | 623 | 57 % | 15 % | 15 % | 13 % |
| scenes without cues (67, built before 24 Nov) | 284 | 22 % | 25 % | 30 % | 24 % |

One node in eight is never spoken at all: the box shows words the voice does not use (the writer wrote labels, then narration in other words).

Pictures:
- `real_qa.jpg`: 20 real QA scenes re-rendered with today's main code (last frame).
- `strip_owner_hub.jpg`: the owner's 292666c3 over time (4:5, today's code). `strip_sea_glows.jpg`: a 5-node scene that is really two unrelated chains, revealed on a fixed rhythm unrelated to the voice.

## 2. The variants we produce (contact sheets)

- `variants_16x9_paper.jpg`, `variants_9x16_midnight.jpg`, `variants_4x5_paper.jpg`, `variants_1x1_midnight.jpg`: chain (short, long), causal chain with verbs, hub out, star in (the owner's six), tree, loop, two nodes; columns legacy (prod) | flow v2 documentary (QA) | flow v2 editorial (QA). All 8 sheets (4 shapes x paper/midnight) are in the scratchpad media folder.
- `counts_16x9.jpg`: 2 to 12 nodes, chain short/long and hub, legacy | v2.
- `siblings_paper.jpg`: steps, timeline, icons, bullets with icons, funnel, versus, flowchart for comparable content in the four shapes.

What the sheets show, plainly:

1. **The content lives in a band.** In 16:9 the legacy diagram fills about a third of the height; in 9:16 the whole diagram sits in the top 40 %, the lower half is empty background (every shape, both renderers, and the sibling scenes too).
2. **The type is small.** Node text is about 30 design px (the R235 reference size) and goes down to 24 in long or crowded diagrams (captions are 52, the title 44); v2 edge chips are smaller still. The labels are the smallest text on screen, smaller than the subtitle reading them.
3. **Every node is the same rounded white box** (or pill) with a small tile; nothing is bigger, darker or more important; the hub of a star is the same size as its spokes in legacy (in 16:9 the owner's six-company hub becomes a full-width thin bar between two rows).
4. **Badges number things that have no order** (UN = 1, China = 2 ...; the six companies 1 to 6; in v2 the hub's spokes are numbered round the clock, Anthropic = 6 at the top).
5. **Connectors are thin and generic.** 4-6 px orange or accent arrows, small chips for verbs ("rises", "vent" at about 22 px). In tall frames the six spokes of the owner's hub converge into a bundle of parallel lines in the gutter. The travelling dot is decoration, the same on a cause, a sequence or a membership.
6. **The v2 shapes carry meanings the content does not have.** A causal chain (magma) or a bill through Congress becomes a winding road with waypoints (`journey`: "a route"); 3-6 long steps become a ribbon timeline without dates; Apollo's three modules become a growth staircase; the tree and branch fall back to legacy.
7. **Broken cases still reach prod.** With the knob off (prod) a 5-spoke hub in 9:16 still cuts "Fa- rms do- wn- st- re- am" (R514 open item 1: the fix waits for the owner's OK to re-record 7 pinned frames). The 16:9 legacy snake sends a 4-node chain back right-to-left ("Reef" ends bottom left). A hub with 9+ nodes loses its hub: the sanitizer keeps the first 8 nodes and a star written spokes-first puts the hub last (`plan.sanitize_props`, `_list(..., 2, 8)`), so 8 company names are drawn as an unrelated zig-zag.
8. **Motion explains nothing.** Nodes pop in with the same ease-out-back at their cue (or a fixed rhythm), the one being said gets a halo, earlier ones dim. In legacy 16:9 the empty ghost slots and dashed tracks are on screen before anything is said; the claim of a star (the hub) arrives last, after six names (the owner's scene: the point "AI threatens encryption" appears at 10 s of 11.8).

## 3. Critique as a motion / information designer: the eight reasons they look odd

1. **They are used for things that are not diagrams** (about 40 %). Arrows between parallel items, a route without a map, eras without dates, characters as boxes. Nothing in the look can make a false arrow right.
2. **No hierarchy.** One box style, one size, one weight for the cause, the effect, the hub and the spokes. A good diagram has one hero (the result, the hub, the decision) at 2-3x the size of the rest.
3. **Slide-deck vocabulary.** Flat rounded white cards with a number tile, small orange arrows, a dot grid: it reads as "a slide in a corporate deck" (the owner's own words on the Silk Road scene, R431). Charts and maps feel native to video because they draw a real thing (a bar grows, a coastline appears); the diagram draws only boxes.
4. **Too small and too empty at the same time.** The structure is fitted to the text, not to the frame: small type in a narrow band, half the frame unused in tall shapes.
5. **Number badges and generic glyphs instead of pictures.** Numbers where there is no order; a UI icon matched by a fuzzy word, or a neutral dot. Nodes never carry a real picture (a volcano drawing, a photo of the Senate).
6. **Connectors without meaning.** The same arrow for "causes", "becomes", "is part of", "sends to", "is one of"; verbs in tiny chips; spokes that bundle or cross.
7. **Motion is not tied to the explanation.** Pops on a cue, a decorative dot. Professional explainers move the eye: the line fills from A to B as the voice says "so", the active step grows, the next one waits as a faint slot, the hub pulses when everything has arrived.
8. **Mismatch with the voice.** One node in eight is never said; 15 % appear early, 15 % late; in old scenes (no cues) most nodes are off by seconds. The viewer reads a box the voice has not reached, or hears a word with nothing moving.

## 4. Professional patterns for the same information (and which of our scenes already does it)

| Pattern | What it is | For | Ours today |
|---|---|---|---|
| **Kinetic icon row** | 3-6 large icons with one-word labels, revealed on the word, the current one lit | features, members, parallel items | `icons`, `bullets` style `icons` (exist; cards are small) |
| **Step ribbon** | big numbered or iconed stations on one track; the track fills to the step being said, a verb on the track, the next station a faint slot | processes, causal chains of 3-5 | none (mock-up 3) |
| **Hub with a statement** | the claim first and biggest, the members join it one by one on one trunk, the hub pulses when complete | "many X -> one Y" | flow v2 `radial` is close; mock-up 1 |
| **Statement card with signatories** | a document-like card (the claim), names arrive as chips | joint letters, coalitions, "who signed" | none (mock-up 2) |
| **Labelled map / route** | places in order on a real map | places, routes, empires, "axis of Paris" | `map` (excellent, R425) |
| **Timeline strip** | dated events on a line | eras, history | `timeline` |
| **Comparison cards** | two columns, rows | A vs B, router choices | `versus` |
| **Annotated picture** | a real photo with pins on its parts | parts of one thing (Apollo, a bridge, a lens) | `annotated_image` (at most 3 per video) |
| **Animated flow with moving dots** | particles travel the edges in the direction of the flow, only on edges that really carry something (data, water, money, signal) | architecture, pipelines, routing, circuits | the travelling dot exists but on every edge, always |
| **Progressive reveal on the words** | each element appears on the word that names it; the frame is complete when the sentence is | everything | cues exist; 57 % of nodes within 1 s |

## 5. When a diagram is the right scene, and when to refuse it

**Yes** only when an arrow is true and needed: a mechanism or causal chain (A makes B happen), a process with a hand-off (input -> step -> output),
an architecture or data flow (who sends what to whom), a decision with branches (that is `flowchart`), a loop that really repeats, a structure
where position means something (a hub that everything feeds). And the narration says the relation ("so", "which makes", "sends", "feeds").

**Refuse** (and give the beat another scene): parallel items (-> icons / bullets icons), places or a route (-> map), dates or eras (-> timeline),
people or characters (-> photographs / gallery), parts of one thing (-> annotated picture), numbers (-> chart / stat), two nodes (-> a sentence or a
versus), more than 6 nodes (-> split or steps), a "hub" that is a heading over a list (-> bullets with the heading), a beat in a visual topic where
a picture exists (history, travel, nature, news).

## 6. Root causes in the code and the planner

| Where | What it does | Effect |
|---|---|---|
| `engine/v3/prompts/menu.py` `PLAIN["diagram"]` and `MENU_INTRO` | diagram is one of the **plain** ten types ("3-7 nodes joined by arrows; causes and effects, flows, architectures") and the intro says "For structured content **prefer a diagram, chart or timeline to bullets**" | the writer reaches for a diagram whenever items come in a group; nothing says "an arrow must be true" |
| `engine/v3/stages.py` `SPECIAL_MAX_SHARE = 0.3` | caps only the specialised types; diagram is plain, so it is **not capped** | up to 8 diagrams in one video (7e8865df) |
| `engine/v3/prompts/genres.py` visual-topic rule ("a diagram only for a real mechanism ... never for a list of places or empires") | the only refusal rule, and only with `sourcing_v2_on` (**QA on, prod off**), only in visual topics | prod has no rule at all; QA has it only for history/travel style topics |
| `engine/v3/prompts/specs.py` `BASE["diagram"]` | asks for `style` and `accent` (cards, pills, ladder, stack); `nodes (3-7)`; optional icon word | the model picks a look per scene (mostly amber pills), flow v2 then ignores both; no field for the relation type, the hero node or the spoken word of each node |
| `engine/plan.py` `sanitize_props` (diagram) | keeps the first 8 nodes | a star written spokes-first loses its hub when it has 9+ nodes |
| `engine/scenes/flow_scenes.py` `_node`, `_draw_edge`, `layout`, `layout_tall` | one box sprite for every node (`sprite(... pal.surface, border)`), the number tile when fewer than half the nodes have an icon (`icon_for_node`), 6 px arrows, the same pop and focus for all; box sizes from the text (`diagram_fit`), not from the frame | the flat, small, equal look; numbers without order; a band of content |
| `engine/scenes/diagram_fit.py` | grows boxes until the text fits, then rearranges (snake, U, grid), then shrinks type and hyphenates | correct text, but the layout is decided by the longest label, not by meaning; snakes that run back |
| `engine/flow_pick.py` `candidates` | chooses journey / ribbon / stairs / radial / cards / glass from word features (dates, growth words, label length, style) | a mechanism becomes a road, long steps a timeline, three modules a staircase; free graphs (21 %) get nothing new |
| `engine/scenes/flow_v2.py` | nicer shapes, but the same node vocabulary (small markers, chips, numbers, glyphs), the same decorative dot | better than legacy, still "boxes and lines" |
| `engine/easing.reveal_times` + `props.cues` | the reveal follows cues when they exist; the label is not required to be a word the voice says | 13 % of nodes never spoken, 30 % off by more than a second |
| knob `flow_v2_on` (`common/plans.py`) | QA on, **prod off** | prod customers get only the legacy look, including the R514 open defects |

**Cheap to fix** (rules and small code): the planner rules, the 8-node hub loss, numbers only for real sequences, the label-must-be-spoken
check, using the frame (scale and centre the structure in the free box), dropping `style`/`accent` from the spec.
**A redesign** (new drawing code): the node and connector system, hierarchy, the step ribbon, the statement hub, motion tied to words.

## 7. Proposal (ranked by impact x effort x risk)

| # | Item | Impact | Effort | Risk / calm pins |
|---|---|---|---|---|
| 1 | **Planner: a diagram must earn its arrow.** Move `diagram` from `PLAIN` to `SPECIAL` (so `SPECIAL_MAX_SHARE` caps it), replace the menu line with "a real mechanism, causal chain, process or architecture whose arrows the narration says (so, makes, sends, feeds); never a list, places, dates, people or the parts of one thing", drop "prefer a diagram ... to bullets" from `MENU_INTRO`, at most 2 diagrams per video under 3 min. A deterministic check in the beat-sheet validation turns a refused diagram into the right type with the same items (list -> `bullets` icons / `icons`, places -> `map` when maps v2 is on, dates -> `timeline`, people -> `gallery`, 2 nodes -> `title`/`versus`), recorded like art-direction repairs. Tested on saved plans (the 239 classified scenes become a fixture). | very high: removes about 40 % of the odd diagrams | 2-3 days | no pixel pin changes; touches v3 planner files (owned by the pictures-choice agent now: sequence after it); a knob `diagram_rules_on` (QA on first) |
| 2 | **Small fixes in the existing renderers.** Number badges only on chains/loops (an order exists), never on hubs or free graphs; the hub kept when the sanitizer trims (keep the node with most edges); the structure scaled to the free box (tall frames: centre vertically, up to 1.25x type); the R514 short-word guard for every diagram (needs the owner's OK on 7 R431 frames). | medium | 1-2 days | **changes pinned pixels**: `calm_golden_flow_r431.json` (diagram_hub, diagram_branch, diagram_eight_snake and any frame whose badge or scale changes: up to the 90 diagram frames); prod looks change only where the knob is on |
| 3 | **Node and connector system v3 ("diagram v3")**, one design for all topologies, behind a knob `diagram_v3_on` (QA first): (a) **hierarchy**: one hero node (the result, the hub, the decision: from the graph, or `emphasis`) at 2x, filled in the accent; the rest white cards with depth (the R426 card shadow, same as text backdrops); (b) **pictures in nodes**: the sketch-library drawing when `card_style.match_illustration` is confident (volcano, lock, sun ...), else a Lucide glyph from the icon catalogue only when confident (`card_style.confident_glyph`), else a monogram or nothing; never a number unless order is the point; (c) **connectors that mean something**: a thick track (10-14 px) that **fills** from A to B on the connective word of the narration ("so", "makes", "then") with the verb written on the track in the accent, not in a chip; a moving dot only on flows of stuff (data, water, money, signal) when the writer says so; (d) **active node**: grows 4-8 %, ring and glow, the label one step bolder; done nodes stay solid, future nodes a faint slot only in landscape; (e) **layouts by meaning**: chain 2-5 = step ribbon (mock-up 3), star = statement hub on one trunk (mock-up 1), loop = ring, tree = left-to-right branch with the decision as hero; 6+ nodes split or wrap in a grid that never runs back; (f) **frame-first sizing**: type from the frame (16:9: 44-52 px labels, tall: 46-56), the box fitted afterwards, text fit by `text_fit` as today so the R514 overflow classes cannot return (the audit `scene_overflow_audit.py` gains a `diagram_v3` kind in all 4 shapes and 2-8 nodes) | very high for the 60 % that are real diagrams | 6-9 days (renderer 4-5, fit and audit 1-2, tests and stills 1-2) | new code path behind its own knob: **no pinned pixels change** while off; the R431 calm pin stays byte-identical for unmarked scenes; a new calm pin is recorded for v3 |
| 4 | **Motion tied to the words.** The writer gives each node the word the narration uses (`say`, like whiteboard items); a check that every label (or its `say`) occurs in the beat's narration, else the writer's label is rewritten to the spoken words in the repair round; cue the edge fill on the connective word | high | 2 days (planner part sequenced after the pictures agent) | none on pins (cues only move when the new field exists) |
| 5 | **Retire `style` / `accent` and the journey-for-everything pick.** The look comes from content and the video's visual style (as flow v2 already does); `journey` only for real routes when there is no map, `ribbon` only with dates, `stairs` only with growth words in the narration | medium | 1 day | flow v2 pinned tests change only where the pick changes (flow v2 frames are not in a calm pin; `test_flow_v2_r431` expectations update) |
| 6 | **Tests and a before/after still set**: the 239 classified QA scenes as a planner fixture (deterministic, no model); a stills script (this review's `sheets.py`) committed as `backend/scripts/diagram_stills_r522.py`; the overflow audit extended; a v3 calm pin | guards everything above | 1-2 days | none |

**Cost per video: USD 0** for every item (rules and drawing code; no model call is added; the repair of a refused diagram is deterministic).
Render time: the v3 node is a few sprites like today; expect the same 110-150 ms per 1080p frame (to be measured).

**A live check** (only when live spend is allowed again): 2 QA videos, about USD 0.10-0.15 each (planner v3 + speech + render): one
technical prompt ("how a hash table handles collisions", should keep 2-4 diagrams in v3 style) and one list-heavy prompt ("six companies
signed a joint warning on encryption", 4:5; should produce no diagram or the statement hub). Total about USD 0.30, within the 1 USD cap.

### Mock-ups (prototype, local, not shipped)

- `mock_hub_redesign_4x5.jpg` and `before_after_hub_4x5.jpg`: the owner's six-company scene. The statement is the hero (first, biggest, with a lock); the six names are white cards with monograms (no numbers: there is no order); one trunk in the gutter carries them to the statement; the one being said is lit and its pulse travels up the trunk. Nothing crosses a card.
- `mock_hub_as_signatories_16x9.jpg`: the same beat as it should probably be: not a diagram but a statement card with "signed by" chips that arrive as each company is named (the next two still empty slots).
- `mock_chain_redesign_16x9.jpg` and `before_after_chain_16x9.jpg`: a causal chain (magma) as a step ribbon: big icon discs, labels at 44-52 px, the track filled up to the station being narrated, the verbs on the track, the active station with its one-line explanation, the next station a faint slot. Before: prod legacy cards and QA flow v2 journey.

The mock-ups use invented wording; they are a direction for the look, not a pixel spec. Monograms stand in for logos (we do not draw brand logos).

## 8. Calm pins that would change (owner's OK needed before re-recording)

| Item | Pin | Frames |
|---|---|---|
| 1 (planner) | none | - |
| 2 (badges, hub keep, frame scaling, short-word guard) | `backend/tests/fixtures/calm_golden_flow_r431.json` (`test_calm_golden_flow_r431.py`) | the 7 R514 frames (diagram_hub 9x16/1x1, diagram_ladder4 16x9 ...) for the guard; with frame scaling or badge rules all 90 `diagram_*` frames (10 contents x 3 shapes x 3 times); flowchart, sequence, funnel, versus, steps, timeline (24 frames) unchanged |
| 3 (diagram v3) | none while the knob is off; a new `calm_golden_diagram_v3` pin is recorded | - |
| 4, 5, 6 | none (5 changes `test_flow_v2_r431` expectations, not a calm pin) | - |

R341 (`calm_golden_r341`), R424 (text scenes, timeline), R425 (maps), R432, R434: not touched by any item.

## 9. Open questions (with my recommendation)

1. **Should the planner refuse diagrams for lists, places, dates and people and switch them to icons / map / timeline / photos automatically?**
   Recommendation: yes (item 1), on QA first behind a knob; it is the largest win and costs nothing per video.
2. **Build "diagram v3" as a new look behind its own knob (no pinned pixel changes), or rework the legacy and flow v2 renderers in place (re-record about 90 pinned frames)?**
   Recommendation: a new code path behind `diagram_v3_on`, QA first; retire legacy and flow v2 when the owner is happy with v3 on 1-2 real QA videos.
3. **May the 7 R514 frames of the R431 calm pin be re-recorded now** (the "Fa- rms", "Citi- es" hyphen cut, which prod still draws because `flow_v2_on` is off there)?
   Recommendation: yes; or, simpler, turn `flow_v2_on` on in production now (flow v2 draws those cases clean), as an interim until v3.

## 10. How this review was made (reproducible, USD 0)

Scripts in the session scratchpad (`diag/`): `scan.py` (reads the saved QA timelines), `classify.py` (the hand classification), `sync.py`
(reveal vs spoken word), `sheets.py` (contact sheets with the real `Renderer`), `proto.py` (mock-ups), `compose.py` (before/after, JPEGs).
Local rendering: about 370 frames, 110-480 ms each, peak memory 2.8 GB (the 4K timelines of the real set). The saved timelines hold no account
data beyond the props and narration; no account names are in this document.

---

## 11. Addendum, phase 1b (4 Dec 2026): relevant picture backgrounds, and the diagram v3 prototype set

The owner widened the brief: bullets, lists, icons, charts with text, the whole family looks "old and odd", and they share a **plain colour
background**. His idea: every one of these scenes can sit on a **relevant** background picture or video (blurred, dimmed, graphic in front), with
plain colour and our 3D / moving backgrounds as the fallback when no relevant picture exists or the creator chose pictures Off. He asked to be challenged.
He also liked the diagram v3 idea and wants to review it on his phone before anything is built (if he does not like it, diagrams are refused instead).
Same terms: USD 0, local renders only, no engine code, knob or deploy changed. The prototype (`diag/v3proto.py` in the session scratchpad) is not
engine code and is not in the repo.

### 11.1 What exists today (backgrounds under graphic scenes)

| Piece | What it does | Prod | QA |
|---|---|---|---|
| `engine/backdrop_plan.py` `TEXT_TYPES` + knob `text_backdrops_on` (R424 S3) | a real background under title, quote, stat, counter, definition, kinetic text, **bullets, checklist, ranking, versus, table, timeline, steps, chart**. Order: the video's own nearest photo (same chapter, or at most 4 scenes away), else a frame of its own clip, else a shipped 3D loop (dark), else the procedural moving background; **never plain** | **on** (stored value) | on |
| R430 reuse policy (with `sourcing_v2_on`) | one picture backs at most 2 scenes (1 when the video has 2 pictures, none with 1), never two in a row, never next to the scene that shows it sharp (nor the 2 after it), never a picture the reviewer called a diagram, map, drawing or merely illustrative (`NO_BACKDROP_KINDS`); R492: a picture whose record shares no word with the scene's words is skipped | off: the nearest picture, reused without limit (the owner's Silk Road video had the same dhow photo behind 4 title scenes) | on |
| `engine/backdrop.py` | the photo is blurred hard (radius about 24 design px) and capped at 32 % of white so white text keeps 6.5:1; the scene gets the dark palette (`theme_over`); faces unreadable by construction | | |
| `engine/flow_plan.py` (flow v2) | only the **editorial** style's glass chain asks for a backdrop; every other diagram stays on the theme background | flow v2 off | on |
| `engine/overlays.py` (R426) | a dark glass panel under a list of up to 5 items, kickers, lower thirds (visual style) | `visual_style_on` off | on |
| `media_invariant_on` (R424 S1/S2) | a picture scene without verified media becomes a map, merges with a neighbour's picture, or carries a real backdrop; never a bare text card | on | on |
| **Not covered** | `diagram` (except editorial glass chains), `icons`, `flowchart`, `funnel`, `sequence`, `matrix`, `pie`, `pictogram`, `scale_compare` keep the light paper (or theme) background | | |

Why diagram and icons were left out: they were never in `TEXT_TYPES` (R424 was about text cards), and flow v2 assumed its own palettes on paper.
The result in R516 (the AI-news video): **3 light/dark flips** in 65 s (dark text scenes, a paper diagram, dark, paper icons, dark).

**A real-engine test (props only, no code):** `v3_bg_today_16x9.jpg`. Giving a list, a legacy diagram, a flow v2 diagram and an icon scene a
`backdrop` prop already works: the renderer paints it and hands the scene the dark palette, legible, no flip. **But the picture is unrecognisable**:
with today's blur and 32 % cap the dhow quay becomes a brown-grey blur, almost the same as the procedural background. So today the "relevant
picture" behind text is relevant only in the data; the viewer cannot see it.

### 11.2 Is the idea right? Verdict: yes, with conditions and two corrections

**Where it works**: a beat about a place (Silk Road, Paris), a thing or product (a spacecraft, a phone, a lighthouse), an industry or setting
(data centre, hospital, farm), nature (sea, sky, volcano). The picture says "where we are", the graphic says "what happens": two layers of meaning
instead of one. It also removes the light/dark flips (every graphic in the same dark-glass system) and makes the family feel like video, not slides.

**Where it does not**: abstract ideas with no honest picture (a tax rule, a statistic about "people"); a claim where a stock picture would put words
in someone's mouth (a photo of a named company's building behind "AI threatens encryption" reads as that company's statement); a video where every
beat already shows a picture (a third layer of the same picture is noise); busy pictures (the Apollo test-hall photo is colourful and full of edges:
see the tree sheet, column c: still readable, but noisy).

**Correction 1: "blurred and dimmed" the way we do it today is not enough.** The relevance must be visible: a lighter blur (about 7 px instead
of 24), the picture dimmed by about 20 % with a scrim that is darkest only behind the content and the header, and **frosted-glass cards** (the
picture blurred again under each card, a 16 % white tint, a thin light edge, a soft shadow) instead of one full-frame darkening. In code the existing
contrast rule (`backdrop.contrast`, `overlays.worst_contrast`) must hold per card, and a busy picture (high edge density) gets the stronger blur automatically.

**Correction 2: no new search for backgrounds.** A new picture for every graphic beat means more stock searches and, with stock verification on,
more paid vision checks, and more chances of a wrong picture behind a claim. The background should be the beat's own named subject **only when the
video already found and verified that picture** (it passed the R487/R492/R512 guards and is not a diagram, map or illustration), within the R430
reuse rule (at most 2 uses, never next to its sharp use). Otherwise the fallback, which is fine: the dark gradient or a 3D loop in the video's palette.

**Risks and how each is handled**: a noisy look (one background family per video: either all graphic scenes on glass over pictures or loops, or all
on paper, never mixed; stronger blur for busy pictures); a wrong picture behind a claim (only pictures that passed the guards, the R492 word-overlap
check against the scene's own words, never a photo of a party named in the claim); mismatch with the voice (the background subject comes from the
beat's narration, not from a keyword of the title); light/dark flips (the family is decided once per video); performance (the blurred base is cached per
picture and shape as today; frosted cards are a few crops per frame: estimate +10-20 ms per 1080p frame, to be measured); cost (USD 0 per video: no
new search, no model call).

### 11.3 Background policy per scene type (proposal)

Decided once per video at plan time (deterministic), stored as `props.backdrop` like today. The pictures choice of R519 applies:
**Off** = no picture backgrounds (dark gradient, 3D loop or paper, by the video's style); **On / Auto** = the policy below.

| Scene types | Background when a relevant, verified picture exists | Otherwise | Graphic on top |
|---|---|---|---|
| title, quote, stat, counter, definition, kinetic text | picture (lighter blur), in today's R424 order | 3D loop / dark gradient | type on the picture with the scrim; kicker in the accent |
| bullets, checklist, ranking, steps, timeline, **icons** | picture | 3D loop / dark gradient | frosted-glass cards, the active one filled in the accent |
| **diagram v3** (hub, ribbon, ring, tree), versus, table, flowchart, sequence | picture only when the beat names a place, thing or setting and the picture passed the guards; never a picture of a party named in the claim | dark gradient or 3D loop | frosted nodes, accent hero, tracks in the accent |
| chart, pie, pictogram, scale_compare, funnel, matrix (numbers) | **no picture** (numbers need a calm field; a picture behind bars invites false readings) | dark gradient, or paper in a paper-family video | today's chart on the dark palette |
| map, image, gallery, clip, annotated image, photo scenes | their own picture (never a backdrop) | | |
| whiteboard, cartoon, sketchboard, neon/night looks | their own sheet (unchanged) | | |

Planner / sourcing hook: each beat gets an optional `backdrop_subject` (2-5 words: a concrete place, thing or setting from its own narration, or
empty for an abstract beat). The timeline step matches it against the video's verified pictures only (no new search); a match within the R430
limits becomes `{"kind": "photo"}`, else the loop or the gradient. The pictures-choice knob of R519/R521 (`pictures_choice_on`) gates it: Off never
assigns a photo. This touches the v3 planner files (the pictures-choice agent's area), so it comes after R521.

### 11.4 The diagram v3 prototype set (for the owner's phone review)

All are real renders of the prototype (not composed by hand in an editor). The wording and numbers are invented; the photos are stock pictures
of earlier QA videos (no face); the 3D loop is the poster frame of the shipped loop `gas-brand-dark`. Small copies in `docs/diagrams_review_r522/`:

- `v3_sheet_1_hub.jpg` statement hub (six companies -> one claim), `v3_sheet_2_chain.jpg` causal chain as a step ribbon (Silk Road),
  `v3_sheet_3_loop.jpg` ring (water cycle), `v3_sheet_4_tree.jpg` branching tree (Apollo 11), `v3_sheet_5_versus.jpg` versus (Paris: metro or bike),
  `v3_sheet_6_list.jpg` a bullet list and `v3_sheet_7_icons.jpg` an icon row in the same system. Each sheet: rows 16:9, 4:5, 9:16; columns
  (a) plain paper, (b) dark gradient, (c) relevant photo with frosted cards, (d) 3D loop still.
- `v3_8_filmstrip_hub_4x5_photo_grid.jpg`: the progressive reveal of the hub (title only, the claim first, names join as they are said, complete).
- `v3_bg_today_16x9.jpg`: today's engine with only a backdrop prop added (section 11.1).

The full phone set (98 numbered JPEGs, 1080 px wide, with `CAPTIONS.md`) is in the session scratchpad `review_diagrams_v3/media/`.

What the prototype shows, honestly: one vocabulary holds across 3 shapes and 4 backgrounds (hero in the accent, frosted or white cards, thick
tracks, the active item lit, future items as empty slots, no numbers); the photo backgrounds read as places on the hub (servers), the chain (quay),
the loop (sea) and versus (Paris roofs); the Apollo test-hall photo is the busy case; the 3D loop still looks close to the dark gradient (what differs
is the loop's motion, which a still cannot show); 16:9 diagrams are small on a phone, as every 16:9 frame is.

### 11.5 Effort and risk (in addition to section 7)

| Item | Effort | Risk / pins |
|---|---|---|
| Background policy for the graphic family (add `icons`, `diagram` and the list family to the backdrop assignment; one family per video; no flips) | 1-2 days | none while behind a knob; R424 / R432 pins unchanged (new kinds only) |
| Lighter blur, scrim and frosted cards (a new treatment `photo2` beside today's `photo`) | 2-3 days | today's `photo` treatment (R432 calm pin) stays as it is; a new pin for `photo2` |
| `backdrop_subject` in the planner and matching against verified pictures | 1-2 days | v3 planner files: after R521 |
| Diagram v3 renderer (section 7, item 3) on this system | 6-9 days | own knob; no existing pin changes |

Cost per video USD 0 (no new search, no model call). A later live check: 2 QA videos (about USD 0.30), one place topic and one abstract topic (which should fall back to the gradient).

### 11.6 Questions (with recommendation)

1. **One background family per video** (graphics on frosted glass over the video's own pictures or a 3D loop, or all on paper), chosen through the
   pictures choice (Off = paper or gradient)? Recommendation: yes; it ends the flips and makes the family coherent.
2. **Numbers (charts, pies, funnels) stay off pictures** (dark gradient instead)? Recommendation: yes; a picture behind bars competes with the data.
