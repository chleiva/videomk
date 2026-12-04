# Sketchboard overlap: root cause and the occupancy model (R542, 4 Dec 2026)

Owner screenshot (cartoon presenter, Spanish, sketch-board scene "Spanx"): a title, a drawn shirt, a 2-bar chart (Antes 0 / Año 1: 4), and at the right "Oprah 2000" with a big "4" of
"4 millones $" written over its "r" ("Opgah"), "millones" and "$" loose under it, and a tick cut by the edge of the card. Rule from the owner: text over text must NEVER happen; a region that is
taken takes nothing else; a slight touch is tolerable, this is a defect; fix the root, not another patch.

Spend: USD 0.00 for the diagnosis and the fix (local layout and renders only).

## 1. Where the layout lives

One compiler lays out every board, the hand-drawn whiteboard element and the board inside a cartoon-presenter scene alike: `engine/whiteboard/spec.py` `compile_board` (the presenter calls
`whiteboard.build`, which calls it; there is no other call site). A planner item is a drawing, a written block, a chart, a text or drawing placed `near` another, an emphasis mark or an arrow.

## 2. Root cause (verified, not assumed)

Before this change `compile_board` placed every solid thing ON ITS OWN:

* a zone item gets its zone's rectangle; a block that does not fit grows into FREE cells only (`grown`), and when it still does not fit at the minimum letter size (`TEXT_MIN`) the layout simply
  runs past the zone (`hand.layout` stops shrinking at `min_size` and returns a taller block; the caller then `y = y0` and the block hangs below its zone, onto the next one);
* a thing placed `near` another (`_free_side`) takes the side with the least overlap and, when every side overlaps, the least bad one: it is placed on top of something;
* the chart's rectangle is the whole zone, not its ink, and its unit/label written beside it is a separate item with its own position;
* the only check was a REPORT after the fact: `report["overlaps"]` / `warnings` ("x and y overlap"), a box test with a 6 % area threshold. Nothing read it at render time. The plan-level self-check
  (`score.defects`, `whiteboard_policy.make_safe`) read it before render, but only for plans from the model and only by asking the model again; the renderer shipped whatever came out.

So there was no shared occupancy model: each element knew about the others only through a few special cases (text gap for two texts, marks fitted to ink), and no rule said "a region that is taken
takes nothing else". Measured: 1500 random boards (5 shapes x 5 languages x 60 seeds, `tests/sketch_sweep_r542.py`) laid out by the old compiler: **760 (51 %) had at least one pair of solid
things whose real ink crossed** (Spanish 169/300, English 163/300, Japanese 141/300, Chinese 143/300, Korean 144/300). With the occupancy settle: 0 of 1500, 36 low-priority things dropped in total.
The owner's exact scene could not be rebuilt (his plan is not saved here); the same class reproduces as text on text on narrow boards (two xl texts in one zone, a wrapped "4 millones $" block over a callout).

The tick: `fit_mark` allowed marks to run `MARK_OUT` (70 units) outside the board ("the frame keeps paper there"); in a cast scene the board is a card and the paper is cut. A tick or cross now stays inside.

## 3. Earlier fixes and why none of them generalised

| Commit | What it fixed | Why it did not hold |
|---|---|---|
| `5b0f13c7` (27 Nov) shared board never overlaps what is already on it | beats that share a board kept the zones of a board of their own | plan level (compose / make_safe / untangle), only for shared boards, and only reads a report |
| `1abe7f3c` (27 Nov) clear gap between texts (real ink), `_apart_texts` | two TEXTS placed `near` one another | pairwise, only text vs text, only for `near` items; a text vs a chart or a block taller than its zone is not touched |
| `b0531a44` marks and arrows never touch anything | marks, arrows | fitted to the ink of things already placed; says nothing about two solids |
| `5d06faae` (R220) chart labels fitted to their bars | labels vs labels inside one chart | inside one element; the chart vs anything else was still its zone box |
| R354, R434 | where the board sits in the frame | the board's outer rectangle, not what is inside |

Each patch handled one pair of element kinds in one place; the invariant was never stated, so the next pair (a wrapped unit block over a text callout) fell through.

## 4. The fix: one occupancy stage (`engine/whiteboard/occupancy.py`)

After all solid things are placed (zone items, then the `near` ones) and BEFORE marks and arrows are fitted, `compile_board` runs `occupancy_settle`:

* **Measured extents.** `occupancy.rects`: a written block is the pen path of its real letters (`word_inks`: the handwriting font's own glyph outlines per script, wrapped, plus half the stroke);
  a chart is its stroke box plus every number and label it writes; a drawing is its box less the empty corners (the cross `_own_inks` already used for marks).
* **One block.** A chart and its unit/label/value texts (`near`) are a group: they are moved and dropped together (`group_of`).
* **Hard invariant.** `occupancy.conflicts`: no two things' ink rectangles cross by more than `TOL` = 6 units in both axes, and nothing nearer than `SAFE` = 8 units to the board's edge.
* **Deterministic ladder** for the loser of the first conflict (priority: title 85 / chart 90 / drawing in a zone 80, then a text in a zone 60, then a drawing 50 and a text 40 beside another; ties: the later
  item loses): (1) move to the nearest free place on a 24-unit lattice (`first_free`, ties by |dy| then dx), (2) shrink (0.88, 0.76, 0.64, 0.52; a text block also wraps narrower and its size goes down to
  `TEXT_MIN`, never below), moving again after each shrink, (3) last, the loser and its group are dropped. The settle repeats until nothing crosses (at most 40 rounds, then the loser of what is left is
  dropped whatever it is: an overlap is never shipped). Placement is redone from scratch each round with the overrides, so everything beside a moved thing follows it.
* **Decoration.** Marks and arrows are fitted afterwards round the settled solids, as before; a tick or cross is kept inside the board (an underline replaces it when there is no room).
* **Assertion.** `report["occupancy"]` (`moved`, `shrunk`, `dropped`, `rounds`, `violations`) is computed from the finished geometry; `violations` is `[]` by construction and the property test
  fails the build if it is not. In production the ladder above is the fallback; no assertion can fail a render.
* **Splitting a beat in two** (the last rung of the owner's list) is not done here: it is a planner decision (the narration, the timing and the cues of two beats). A dropped thing is named in
  `report["occupancy"]["dropped"]`; the narration still says it. Listed under "what remains".

No knob: a board with no conflict is byte for byte what it was (`test_what_had_no_overlap_is_unchanged_byte_for_byte`; the calm pin `test_calm_golden_sketchboard_r434` and the whiteboard tests pass unchanged). Only
a board that WOULD have shipped an overlap changes, and the tick/cross no longer leaves the board. The plan-level scorer (`score.defects`) still measures the plan as written (`settle=False`) so the
self-check, the "own board when it does not fit" rule and its tests keep their meaning.

## 5. Other scene types (checked, not all fixed)

| Scene | Layout | Invariant today |
|---|---|---|
| Whiteboard, cast-scene board | `compile_board` | fixed here |
| Presenter card chart (`presenter._draw_chart`) | slot grid: one slot per bar, labels wrapped inside their slot, value above the bar | each text is bounded by its own slot, so no crossing across slots; with 5 or 6 bars of long values the value labels can touch (40-unit text over a slot of about 100). Not changed. |
| Presenter card points / title (`_cards_v2`, `text_lists`) | one column of fitted lines | one flow, no free placement: cannot overlap |
| Data charts (`scenes/elements/data.py`, `viz_scenes`) | bar/line/pie: labels fitted per slot, legend separate | per-element fitting; legend vs plot not checked by a shared model |
| Maps (`maps.py`, `_mapdraw2`) | labels with their own collision list (`_mapdraw2`, 5 mentions) | handled inside the map; marker vs title not checked |
| Diagram v3 | another agent's work: not touched | n/a |

Cheap next step for the card chart and map labels: call `occupancy.conflicts` on their text rectangles in a test (no renderer change); then add the same ladder.

## 6. Tests

`tests/test_sketch_overlap_r542.py` (37): the model (crossing, margin, a hair, `first_free` deterministic), the owner's content in three shapes (old compiler overlapped, new does not), tick/cross inside, the
property sweep (5 shapes x 5 scripts: Spanish, English, Japanese, Chinese, Korean x 10 seeds: `violations == []`, no real ink crossing), the sweep has teeth (the old compiler fails on it), unchanged output where there was
no overlap, determinism, the degrade order on an impossibly small board, chart + unit stay one block, a real frame. Seeds: `tests/sketch_sweep_r542.py`.

## 7. What remains

* Split into two beats when something is dropped (planner side).
* Card charts and data-chart legends under the same invariant (section 5).
* The planner still gets "overlap" complaints from `score.defects` (measured as written) and may spend a rewrite round on them; with the settle that rewrite is no longer needed for safety. Turning
  that check off would save model calls; left as it was so nothing else changes.
* `test_calm_golden_text_scenes_r424` fails on `main` before and after this change (stat and long-title stills; another agent's diagram work), not touched.

## 8. Live check (QA, commit 29549659)

One Spanish cartoon-presenter video (David, board, 16:9 720p, 33 s, 4 beats), cost about USD 0.15, 2 credits, throwaway user and video deleted. Frames every 3 s: no title, drawing, chart or
written line overlaps another (the pen on screen is the marker animation). The planner did not produce the owner's exact shirt + callout + unit + tick layout, so the proof of the fix is the offline sweep.
Evidence: `test-evidence` record `r542-qa-live-spanx`.
