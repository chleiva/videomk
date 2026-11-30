# Diagram text fit (R235, 29 Nov 2026)

Owner, with a screenshot of the 12-minute QA video "How British Colonialism Reshaped the World": the last box of the flow "Metropole and colony" shows
"Colony's / interests / come se". "This is not a problem of the LLM or AI. This is a deterministic problem. Any text inside a diagram needs to be fitted there.
It needs to have a maximum, but we need to solve this deterministically ... I don't want to decrease the font size ... it means more increasing all the 3 squares."
Also in the screenshot: the travelling dot sits on the edge-label text ("rule", "interests") and the edge labels are small.

No model, no Polly, no render call was made for this work (spend USD 0). The stills were rendered locally with the project's own renderer.

## Root cause (the owner was right: it is deterministic, and it is not in the renderer)

`backend/lambdas/engine/plan.py:360` (`sanitize_props`, scene type `diagram`):

    node = {"id": nid, "label": _s(n.get("label") or nid, 26)}      # _s = whitespace collapsed, then [:26]
    edges.append([a, b] + ([_s(e[2], 22)] ...))                       # edge labels: [:22]

The model wrote "Colony's interests come second" (30 characters; the saved v3 checkpoint of the video has it). The sanitizer kept the first 26 characters, in the middle of
a word, and stored "Colony's interests come se" in `plan_r1.json`. The renderer then drew exactly what it was given: it was never asked to fit "come second", the words were
gone before the first pixel. The same plan shows "Company armies join Britis" (model: "Company armies join British Army") and, in a `flowchart`, "Foreign earnings go to Brita"
(`compare_process.py`, `_t(label, 28)`). Three of the six diagram or flowchart scenes in the final plan of that video had a word cut by a clamp.

Second, independent weakness in the renderer (`flow_scenes.py`, before): the type size was found by `style_kit.fit_lines` with a floor of 22 and, when even that did not
fit, the line was ended with an ellipsis; then `cv.wrap(...)[:ml]` cut the lines again to 2 (row) or 3 (card). The box size was fixed by the layout, never by the text. A long word
(German) therefore shrank all boxes to 22 px type, or ran out of its box.

The dot on the label: `_draw_edge` drew the pill centred on the middle of the arrow and then drew the travelling dot at its own position along the same line, after the label,
so it covered letters.

## Rules implemented (all deterministic, no model, no prompt change)

New module `backend/lambdas/engine/scenes/diagram_fit.py` (the measuring uses the renderer's own font, `Canvas.measure` / `Canvas.wrap`, like `whiteboard/chart_text.py`).

1. **The words survive the sanitizer.** `clamp_words(text, n)`: whitespace collapsed; at most `n` characters; cut at a word and ended with an ellipsis only when the text is
   longer than `n`. Maximums: node label 60, edge label 40 (they were 26 and 22, mid-word). The same helper is used for flowchart labels (60, edge 24), timeline labels (80),
   bullets items (80) and steps (40 / 80, the documented limits, now cut at a word). The director prompt still says "label (<=26)": it is now a soft target, the sanitizer is the safety bound.
2. **One type size.** The reference size is what today's renderer gives these nodes when each label is cut at the old 26 characters (`reference_size`), never below 30 (a long word used to
   push everything to 22 px). It is never made smaller unless rule 6 is reached.
3. **A diagram that was fine does not move.** If every full text fits the layout of today (`legacy`), that layout is kept.
4. **Grow, all boxes alike.** Otherwise all boxes get the same size, the smallest that holds every text: width first, then height (`row`), re-flowed with equal gaps and centred.
   Tall and square frames (`column`): one box per row, grown in height and, if needed, up to the whole content width.
5. **Rearrange, never shrink.** Otherwise the chain wraps into two rows, the second running back (`snake`), or into two columns (`u`, plain chains). The decorative looks
   `ladder` and `stack` become plain cards when they have to grow.
6. **Last resort, only for extreme text, logged.** The type goes down in 4 % steps to 80 % of the reference ("soft"); if even that does not fit, to 62 % but never below 24 px ("deep"),
   every arrangement tried at every step; and a word wider than any box is split with a hyphen (no letter lost). Every use logs
   `DIAGRAM_FIT_LAST_RESORT depth=soft|deep arrangement=... size=... ref=... hyphenated=... overflow=... nodes=N` (a `logging.warning`, like the `V3_*` events). Beyond the supported
   maximum (six boxes of 60 characters with five-word edge labels in the square frame) the plan says `overflow=True`; no word is ever dropped.
7. **Edge labels.** The pill grows with its words (lines of up to 230 units in landscape, 400 in tall frames; a word wider than that is hyphenated), is larger (32 x the frame's type scale,
   cap 36; it was 26) and is placed BESIDE the arrow in the free gap: above a horizontal stretch, to the right of a vertical one, then below or to the left, then at other points
   of the connector, each time a little farther, until it touches no node, no other label and not its own line. The gap between boxes is made as wide (or tall) as the widest label needs.
   Only if no free place exists the pill stays on the arrow, and then only where it touches no box.
8. **The dot never covers a label.** The pill is off the line; and the renderer does not draw the dot while it is inside a label's box (`dot_in_clear`), so even a label on its arrow
   cannot be covered. Animation timing is untouched (same start, duration, lead, 2.6 s pulse).
9. Untouched: icons, arrowheads, the title and its underline, the watermark layer, the reveal order and the cues.

Other scenes (the audit, below): flowchart nodes grow before their type shrinks (`_flow_fit`, node multipliers 1.0 to 1.8), its edge chips need room on their stretch and stay inside the
margins; the timeline cards grow (wider, then the type 31 to 25, then hyphen) and are never cut to 3 lines; bullet cards are not cut to 3 or 4 lines; `_fit2` (versus, table, ranking,
matrix, sequence ...) and `Canvas.fit_text` go down to 80 % of their floor and then hyphenate instead of clipping with an ellipsis.

## Guard (so this class of bug cannot return)

* `diagram_fit.check_plan(...)`: for a planned diagram, with the real font: every word of every label is written (hyphen splits aside); no line wider than the node's text box; the block not
  taller than the text box; every node and edge label inside the content area; no two nodes overlap; no label overlaps a node or another label; the pill holds its text.
* `tests/text_fit_probe.py`: a generic probe for ANY scene type. It records every `Canvas.text` and every shape (`rrect`, `card`, `polygon`) while the real renderer draws the scene, then
  checks that each text lies inside the smallest shape that contains its centre and inside the content margins (`probe`), and that every word of the sanitized props is drawn somewhere
  (`probe_words`). It runs over saved fixtures, over the samples of the process, list and compare scenes grown to their limits, and over stress strings.
* `tests/test_diagram_text_fit.py` (106 tests): sanitizer, owner case in three aspects, equal boxes and equal gaps, label placement and the dot, recorded QA cases in every look
  (`tests/fixtures/r235_qa_diagrams.json`, the texts as the model wrote them), 2 to 6 boxes, stress strings (very long words, German, Dutch, Spanish, 5-word labels, 60-character labels, Hindi, Arabic, Chinese),
  the logged event, hyphenation, the guard catching the owner's clipped text, the probe catching a deliberately bad draw.

RTL: the scenes engine has no right-to-left shaping and only the Inter font (no Devanagari, no Arabic glyphs): such text is drawn as boxes by the font. The stress set runs those strings
through the measuring and the fit so the geometry is right the day glyphs exist; real RTL support is a separate project (flagged to the owner).

## Before / after (local stills, `docs/media/r235/`, 1080p, midnight theme, scene time 7 s)

"Before" uses the props the old sanitizer produced (labels cut at 26, edge labels at 22) and the old renderer.

| Case | Aspect | Before | After |
|---|---|---|---|
| Owner: Metropole and colony | 16:9 | boxes 414x360, type 58, "come se" (4 characters lost), pills on the arrows, dot on "rule"/"interests" | boxes 395x432 all alike, type 58, "come second" in full, pills above the arrows, dot clear |
| Owner | 9:16 | boxes 836x210, type 66, "come se" | layout of today kept (it fits), type 66, "Colony's interests / come second", pills beside the arrows |
| Owner | 1:1 | boxes 820x180, type 66, "come se" | layout of today kept, type 66, full text |
| 5 boxes, 40 to 50 character labels, 4 edge labels | 16:9 | boxes 407x210 type 31, 72 characters cut | two rows (`snake`), boxes 352x250 all alike, type 31, nothing cut |
| same | 9:16 | boxes 836x160 type 60, 72 characters cut | one column grown to 936x162, type 60, nothing cut |
| same | 1:1 | boxes 820x107 type 43, 72 characters cut | two columns (`u`), boxes 438x144, type 35 (soft last resort, 81 % of 43), nothing cut |
| German long words (37-character word) | 16:9 | boxes 373x360 type 22, word cut | two rows, boxes 638x214, type 29 (soft, 97 % of the reference 30; before: 22), nothing cut |
| same | 9:16 | boxes 836x210 type 48, word cut | one column 936x118, type 39 (soft, 81 % of 48) |
| same | 1:1 | boxes 820x151 type 48, word cut | one column 920x112, type 39 (soft, 85 % of 46) |

In the three rows where the type is smaller than the "before" number, the "before" number belonged to a text with 47 to 72 characters thrown away; the full text needs more room
than the square or the tall frame has at that size, so the last resort, bounded at 80 %, is used and logged.

How often the last resort triggers (counted by the tests' plans, no model):

| Set | Plans | none | soft | deep | overflow |
|---|---|---|---|---|---|
| The 6 diagram scenes of the recorded QA video, own look, 16:9, 9:16, 1:1, 4:5 | 24 | 24 | 0 | 0 | 0 |
| The same x the 4 looks (cards, pills, ladder, stack), 3 aspects | 72 | 71 | 1 | 0 | 0 |
| Stress strings (long words, other languages, 5-word, 60-character), 3 aspects | 27 | 16 | 10 | 1 | 0 |
| 2 to 6 boxes with 30 to 40 character labels, 3 aspects | 15 | 10 | 4 | 1 | 0 |

Of the recorded plans, 21 keep the layout of today, 2 grow in one row, 1 uses two rows. The only recorded plan that needed the last resort is "Colony to metropole" in the `ladder` look
in the square frame (soft); the video itself uses `pills` for that scene, which does not.

## Other scene types with the same risk

Method: the probe above over every registered element and the built-in scenes, with every text grown toward its limit, at 16:9, 9:16 and 1:1.

Fixed:
* `flowchart`: label cut at 28 characters (`_t`), text shrunk to 18 px, edge chips could land on a node or leave the frame. Now 60-character words-kept labels, nodes grow first, chips need room.
* `timeline` (built-in): `cv.wrap(...)[:3]` dropped lines of a label and a long word ran out of its card; labels were cut at 55. Now whole labels, wider cards, then type, then hyphen; 80 characters.
* `bullets` cards/icons: `lines[:3]` and `lines[:4]` dropped words in the square frame; items cut mid-word at 80. Now whole items, word-aware clamp.
* `steps`: label and detail cut mid-word (40, 80), detail ran 7 px out of its card. Now word-aware clamp (same limits), `Canvas.fit_text` goes on to 80 % of its floor.
* `ranking`, `versus`, `table`, `matrix`, `sequence` (everything through `_fit2`): clipped with an ellipsis and dropped lines at the floor. Now 80 % of the floor, then hyphen, lines kept.

Found safe (no clipped text, no lost word at the limit): `sequence`, `versus`, `table`, `funnel`, `checklist`, `kinetic`, `definition`, the built-in `stat`, `chart` (bar, line) and `title`.

Found, not fixed (not clipping of a box, or outside the diagram family; listed for the lead):
* `matrix` in 9:16 and 1:1 does not draw its axis names, `scale_compare` in 1:1, the `icons` bullet grid in 1:1 and the `quote` attribution in 9:16 and 1:1 end a very long text with an
  ellipsis (single-line `_clip_w` or a line cut). Words are lost only at the character limit of those scenes.
* Built-in `chart` category labels are still cut at 16 characters in the sanitizer (the whiteboard charts have `chart_text.py`, R220).
* `stacked` chart numbers can be wider than a thin segment; `pie` centre label and `map` labels at the frame edge are flagged by the probe as false positives of the heuristic (text over a
  shape that is not its container).
* `golden_16x9.json`: `quote`, `quote_short` and `title` already failed `test_landscape_pixel_identical_to_before` on the base (1ca58b2) before this work; they were not touched. The five entries
  that this work changed on purpose (diagram_branch x2, diagram_pills paper, timeline_long x2: label placement, cards that no longer run into the caption band) were re-recorded.

## Files

* `backend/lambdas/engine/scenes/diagram_fit.py` (new): clamp, measuring, the fit, the label placement, the guard.
* `backend/lambdas/engine/scenes/flow_scenes.py`: draws from the plan (`plan_for`), new `_draw_edge`.
* `backend/lambdas/engine/plan.py`: node/edge labels, bullets items, timeline labels.
* `backend/lambdas/engine/scenes/viz_scenes.py`, `list_scenes.py`, `elements/compare_process.py`, `elements/text_lists.py`, `canvas.py`: see above.
* `backend/tests/test_diagram_text_fit.py`, `backend/tests/text_fit_probe.py`, `backend/tests/fixtures/r235_qa_diagrams.json`, `backend/tests/fixtures/golden_16x9.json` (5 entries).
* `scripts/r235_text_fit_stills.py` (the stills), `docs/media/r235/*.jpg` (before_* and after_*, three cases x three aspects).

## To deploy

Nothing was deployed. The change is Python in `backend/lambdas/engine` (and `engine/plan.py`): it ships with the stacks that bundle the engine, that is the render Lambda(s) of
`generate_video` and the create / plan path that calls `sanitize_props`. No CDK change, no new dependency, no new permission.

## For the owner to decide

1. The director prompt still says "label (<=26)". The sanitizer now keeps up to 60, so a longer label is no longer cut; if he wants shorter labels from the model, say so (a prompt change, which this work did not make).
2. Edge labels now sit above (or beside) the arrow instead of on it, and are larger. If he prefers them on the line, the dot gating already protects the text.
3. RTL and Devanagari glyphs in the scenes engine: a separate project.
