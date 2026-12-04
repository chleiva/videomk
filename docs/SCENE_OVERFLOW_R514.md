# R514: six numbered cards in one row (4:5), root cause, fix and overflow audit

Owner report, 4 Dec 2026 (phone screenshot): a scene "A rare joint warning on encryption" with six numbered cards in one row
(Amazon, Apple, Google, Microsoft, OpenAI, Anthropic): cards too narrow, the number badge printed over the word ("1Amazon",
"6" under "Anthropic"), "Microsoft" cut into "Mi- cr- os- oft", the last card out of the frame. USD 0 for this round: no
model, speech, image or render-service call; read-only AWS; no deploy.

## Verdict: not a regression of the last days

| | |
|---|---|
| Video | QA stage, video `292666c3`, created 2026-12-04 10:02 UTC, **4:5** (1080x1350; the screenshot looks square), planner v3 |
| Built by | QA deploy round 5 of `61a86ae9` (deployed 07:13 UTC; the same commit went to production) |
| Scene | `diagram`, 7 nodes, star_in topology (6 sources -> hub "AI threatens encryption"), style `cards`, flow v2 mark `{"st": "editorial"}` |
| Drew it | the OLD diagram (`flow_scenes.draw` + `diagram_fit.plan_diagram`), as the fallback of flow v2 |

Local reproduction from the saved timeline (`generation/v2/292666c3.../timeline_r1.json`), same frame at t = 11 s, with the
code of each commit (git archive of `backend/lambdas`, no cloud):

| Code | Frame |
|---|---|
| `61a86ae9` (built it, QA and prod since round 5) | broken, byte-identical to current main before this fix |
| `b1c0d34c` (prod before round 5) | broken, byte-identical |
| `7ddeda78` (QA before today) | broken, byte-identical |
| `6d8f8762` (before flow v2, R431, 3 Dec) | broken (same picture) |
| `1ca58b22` (before R235, 30 Nov) | broken differently: no hyphen, "Microsoft" and "Anthropic" overrun their cards, badges over words |

So the six-in-a-row layout has been broken since the 4:5 / tall layouts went in (25 Nov, `c388a632`), and the hyphen cut since
R235 (30 Nov, `6ff56423`). It was never hit because the planner rarely wrote a star with six spokes for a tall frame. The
diagram code did not change after R440 (`f0d59421`, 3 Dec 16:32).

## Root cause (two layers)

1. **flow v2 gave up by a few pixels.** For a star in a tall frame flow v2 draws a hub over a two-column grid
   (`flow_v2._radial_tall`). Three rows of cards (124 px floor each) + the two-line hub + spoke needed 700 px; the 4:5 content
   box under a two-line title has about 690. `_radial_tall` returned None, so the scene fell back to the old diagram.
2. **The old diagram puts every layer in one row.** Its tall-frame plan (`diagram_fit._tall_candidates`, "column") lays each
   layer side by side: six sources in a 920 px wide frame are 123 px boxes, whose text box after the badge tile is 23 px wide.
   Nothing fits at any size, so the planner reached its last path (`overflow=True`, logged `DIAGRAM_FIT_LAST_RESORT ... overflow=True`):
   every word split with a hyphen at a 40 px width ("Mi-cr-os-oft") and the text centred in the 23 px box, so it spread left
   over the badge and right past the card (and the frame).

## What changed

All changes act only when the old plan was broken (a guard predicate); a plan that fits keeps its pixels (the seven calm
pins pass unchanged, fixtures not touched).

| Where | Change | Guard |
|---|---|---|
| `scenes/flow_v2.py` `_radial_tall` | when the normal hub layout does not fit, a compact one: cards shrink to their words (never under the badge), shorter gaps and spoke | only where it used to return None |
| `scenes/flow_v2.py` `_radial_tall` | a spoke to a card of the 2nd/3rd row that would run across a card above now runs up the gutter between the two columns | only when the straight spoke hits a card |
| `scenes/flow_v2.py` `build` | a variant whose label boxes overlap each other is not used (long words on a 16:9 journey) | only on overlap |
| `scenes/diagram_fit.py` `plan_diagram` | a broken plan (overflow, or a word shorter than 12 characters cut with a hyphen) is planned again with `grid` candidates: a wide layer wraps into rows of 4/3 (16:9) or 3/2 (tall, square); a star's hub sits between the two rows of its spokes; no short word is ever cut; taken when clean (`SCENE_OVERFLOW_FIXED` log) | overflow: every diagram. Short-word cut: diagrams with the `flow_v2` mark (every timeline built now, knob `flow_v2_on`) |
| `scenes/flow_scenes.py` `_node` | a plan that still overflows prints its words from the right of the badge, never over it | only when a line is wider than its box |
| `scenes/list_scenes.py` spotlight, keywords | the lit item moves 10/16 px and grows 3 %; when that pushed a long word out of the frame the look is fitted again with that headroom | only when the drawn line would spill |
| `text_fit.note_overflow` | runtime guard: what stays broken after the fallback is counted (`scene_overflow`) and logged `SCENE_OVERFLOW kind=... aspect=... nodes=...` (a metric filter on the render logs can count it) | |

Before / after (the owner's scene, 4:5, t = 11 s; 480 px wide, no faces):

- `docs/scene_overflow_r514/owner_45_before_61a86ae9.jpg` (what the owner saw)
- `docs/scene_overflow_r514/owner_45_after_flow_v2.jpg` (now: flow v2 hub over two columns, spokes in the gutter)
- `docs/scene_overflow_r514/owner_45_after_fallback_grid.jpg` (the fallback, if flow v2 cannot: spokes, hub, spokes)

## The overflow audit (`backend/tests/scene_overflow_audit.py`)

17 scene kinds that lay out text in boxes x 4 shapes x item counts 2, 3, 4, 5, 6, 8 x two word sets (short: Amazon ... Anthropic,
Mistral; long: Constantinople, Donaudampfschifffahrt, Bundesverfassungsgericht ...), rendered with the real `Renderer` at 720p
after the last reveal, with Canvas.text and the icon painter recorded. Checks: text outside the content box (side margins, above
the caption band), text over text (catches "1Amazon"), text over an icon tile, a word under 12 characters cut with a hyphen,
content text under `MIN_READABLE_PX`. 784 drawn combinations (8 more are refused by the sanitizer: the kind needs 3+ items).

**Failing combinations: 49 before, 21 after.** Cell = item counts that fail (s = short words, l = long words).

| kind | 16:9 | 9:16 | 1:1 | 4:5 |
|---|---|---|---|---|
| bullets rail, icons, cards | pass | pass | pass | pass |
| bullets spotlight | pass | pass | pass | before FAIL l2 / after pass |
| bullets keywords | pass | pass | before FAIL l4 / after pass | before FAIL l2,l4 / after pass |
| diagram star (no flow v2 mark) | before FAIL l6,l8,s6,s8 / after pass | before FAIL l6,l8,s3,s4,s5,s6,s8 / after FAIL s3,s4,s5 | same as 9:16 | same as 9:16 |
| diagram star (flow v2 mark) | before FAIL l8 / after pass | pass | before FAIL l6,s3,s4,s5,s6 / after pass | pass at 720p (the owner's 1080p frame failed: fixed, see tests) |
| diagram chain | pass | pass | pass | pass |
| diagram chain (flow v2 mark) | before FAIL l6,l8 / after pass | pass | pass | pass |
| timeline | FAIL every count (before and after) | pass | pass | pass |
| steps, steps with detail | pass | pass | pass | pass |
| checklist, icons, ranking, funnel, versus | pass | pass | pass | pass |

### Still open (not fixed this round)

Update 4 Dec 2026 (R528, `docs/DIAGRAMS_SMALL_FIXES_R528.md`): item 1 is fixed (the guard acts on every diagram, the R431 pin re-recorded with the
owner's OK); the audit now fails only the 12 timeline 16:9 rows (item 2, which waits for an OK on the R424 pin).

1. **Diagram star without the flow v2 mark, 3-5 short sources, tall and square frames**: the legacy plan cuts "Ama-zon",
   "Citi-es". These are timelines built before the knob or with it off. The R431 calm pin (`diagram_hub_9x16`, `diagram_hub_1x1`,
   `diagram_ladder4_16x9`) pins exactly this defect ("Citi- es", "Far- mers", "Practi- se"): with the short-word guard on for
   every diagram, seven pinned frames change (`docs/scene_overflow_r514/pinned_hub_916_today_vs_guard.jpg`, left today, right
   with the guard). Re-recording a calm pin needs the owner's say, so the guard acts there only on overflow. **Owner action:**
   allow re-recording those seven frames of `calm_golden_flow_r431.json`; then drop the `marked` condition in `plan_diagram`.
2. **Timeline, 16:9, every count**: the first event's card is centred on the first dot, so its date and label start at x = 60-80
   (the side margin is 140). Inside the frame, outside the title-safe margin. Cause: `draw_timeline` (16:9) runs the line from x = 180 to 1740 and clamps
   each card to x >= 60 (`bx = min(max(cx - box_w / 2, 60), ...)`), not to the 140 px margin. A fix moves every landscape timeline (calm pins R424/R341 cover it):
   owner decision, same as 1.
3. **flow v2 hub layout in 1:1 with six spokes** does not fit even compact; the fallback (wrapped rows, hub between) draws it
   clean. A three-column hub layout for 1:1 would look closer to the designed one.
4. The audit runs at 720p; the owner's frame failed at 1080p but passed at 720p (flow v2 gave up by a few pixels at one scale
   only). The owner fixture is checked at 1080p in the tests; the audit could add a 1080p pass for the tall shapes.
5. The runtime guard is a log line and a counter, not yet a field in the delivery/trace record (the render Lambda would have to
   read `text_fit.stats()` after a chunk).

Not covered by the audit: quote, stat, title, lower thirds / name lines, table, sequence, dialogue, presenter points (single
texts or their own fit code, R408/R412); charts' axis labels.

## Tests and evidence

- `backend/tests/test_scene_overflow_r514.py` (32 tests): the owner's scene (fixture `tests/fixtures/scene_overflow_r514_owner.json`)
  is drawn by flow v2 as a hub over two columns in 4:5 and 9:16, with no label over a badge, no spoke over a card; rendered it has
  no audit problem in 4:5, 1:1, 9:16; the fallback re-plans clean in all four shapes (hub between its spokes) and renders clean;
  the 16 audit combinations fixed this round; the short-word predicate, `wrap_text` never cutting a short word, the runtime counter,
  a clean plan not re-planned. On the old code (`61a86ae9`) 30 of the 32 fail.
- Calm pins, each in its own process: R341, R424, R434, R425, R431, R432, R408: pass, fixtures unchanged.
- Related suites: diagram text fit, flow v2, text fit R408, steps fit R407, QA defects R440/R464, quality backlog, scene styles,
  visual style R426, text clean: 1059 passed, 1 skipped.

## What a live check needs

One QA video (about USD 0.10-0.15, within the 1 USD cap; the owner said no live spend now, so only when lifted): the owner's
prompt in 4:5, or any prompt that makes a star with 6 sources ("six companies signed a joint letter"). Look at the scene: a hub
over two columns of cards (or spokes, hub, spokes), whole words, badges beside the words, nothing past the margins; the render
logs should show no `SCENE_OVERFLOW` line.
