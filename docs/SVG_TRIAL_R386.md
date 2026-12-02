# R386: board objects drawn as SVG by the model (trial)

Status: TRIAL. Nothing is registered in the library, nothing is deployed, USD 0 live spend (the drawings are the work of the agent that wrote this; no image, speech or render call).
Files: style guide and findings here; validator and packager `backend/scripts/svg_drawing_check.py`; renderer `backend/scripts/svg_trial_render.py`; contact-sheet builder `backend/scripts/svg_trial_sheet.py`;
tests `backend/tests/test_svg_drawing_check.py`; the 20 drawings `docs/svg_trial_r386/*.svg` (NOT in `engine/assets`).

## What the library actually is (read from code and 354 packages)

A drawing is a package `w/<id>.json` (docs/LIBRARY_ON_DEMAND.md, `engine/whiteboard/library.py`, `core.raster_package`): `w`, `h` (172..774 x 237..575, median 520 x 470), `width` (the marker, 11..23, median 16;
line / larger side 0.019..0.045, median 0.030), `ink` (the outline as FILLED vtracer shapes in a `scale(0.25)` group: not strokes), `strokes` (the pen's centre line, 1..25 polylines, median 6, in drawing order),
`fills` (one SVG mask per enclosed area) and `fill_colours` (names from `spec.FILLS`: yellow, orange, red, pink, purple, blue, light_blue, green, brown, grey, none; at most two colours per drawing), plus `meta`.
At draw time the engine re-weights every outline to one line (`LINE` = 22 board units), reveals the ink along `strokes` in order with a round pen (`reveal_map`), then colours the fills with a marker
(`place_under`), except neon (outline only, one glow colour per drawing). Looks: paper (ink 26,26,30), night (ink 236,240,246, fills x0.8), neon (black, one of cyan, magenta, yellow, green).

The look of the 354: thick, even, rounded black marker line; closed shapes; white interiors; flat pastel fill on the body only (metal grey, wood/leather/bread brown, light blue glass, yellow for gold and light,
red for warm things); slight hand wobble; no text, no shading, no hatching; one object, centred, tight crop.

## Style guide for a drawing written as SVG

The SVG is an authoring format; `svg_drawing_check.py package` builds the library package from it with the library builder's own vectoriser (`whiteboard_proto/vectorize.mask_to_svg`), so the engine reads it like a traced drawing.

| Rule | Value (checked by `svg_drawing_check.py check`) |
|---|---|
| Canvas | `viewBox="X Y W H"`, tight crop (`crop` command); larger side 400..800 (hard 300), other side 160..800; ink within the viewBox; drawing centred within 4% |
| Line | ONE `stroke-width` on the ink group, 10..22; width / larger side 0.020..0.045 (aim 0.030, e.g. 16 on 520); black, round caps and joins; no per-element width or colour |
| Ink strokes | `<g id="ink">`, 4..24 elements (aim 6..20) in DRAWING ORDER: the big outline of the body first, then the head before the body, the frame before its wheels, big parts before small details, left to right and top to bottom |
| Elements | path (absolute M L H V C Q Z, one subpath, at most 40 commands), circle, ellipse, rect (rx), line, polyline. No transform, style, class, opacity, dash, text, image, script, use, filter, gradient, animation, link, event attribute, DOCTYPE |
| Stroke length | at least 1.2 line widths (no specks); no duplicate strokes; pen length 1.5..12 x the larger side |
| Fills | `<g id="fills">` 0..6 closed shapes, each `data-fill` from the engine palette (above), at most 2 different colours (metal grey, gold yellow, wood brown, glass light_blue, warm red; none for paper, screens, eyes, gaps); a fill is the body shape itself, it may run under the line |
| Corners | rounded: rect rx 10..36, paths with rounded turns; a sharp corner only where the real object has one (a cuff, a roof) |
| Content | no text or digits, no alarming glyphs; ONE object; centred; simple (the library's median is 6 strokes and 3 fill areas) |
| Size | file at most 12 KB (the 20 trial files: 0.5 to 1.1 KB, mean 0.7 KB) |
| Detail | the line is 3% of the drawing: gaps under about 1.5 line widths close up (the handshake's fingers, the kettle's handle loop); leave room or leave the detail out |

Package conversion adds a small, deterministic hand wobble (1.1 units, low frequency) to the pen path before the line is stroked, because ruler-straight vector lines are the first thing that looks unlike the traced library.

## The 20 drawings, judged honestly (contact sheets under scratchpad `svg_trial/`)

Library counterpart exists for 18 of the 20 (kettle and radiator have none; padlock, coffee cup, lightbulb, bread loaf are `lock`, `cup`, `light_bulb`, `bread` under other ids). All 20 were drawn anyway, for the side-by-side.

| Verdict | Drawings |
|---|---|
| Library grade (would pass an owner review as is) | radiator, padlock, heart, eye, lightbulb, calendar, shopping cart, wallet, microphone, stopwatch, magnifier, trophy, bread loaf, laptop (14) |
| Usable, a little off | kettle (handle loop cramped), coffee cup (handle's inner stroke hooks), megaphone (proportions stretched; the library's is nicer) (3) |
| Fail | handshake (reads as one clasped blob, no fingers), alarm clock (bells read as cat ears), chess knight (lumpy, ear spike, the library's silhouette is far better) (3) |

One revision round was spent on 7 drawings (alarm clock, megaphone, handshake, knight, bread, kettle, cup): it fixed bread and improved megaphone and kettle, and did not rescue alarm clock, handshake or knight (the v1 files and sheet are in scratchpad `svg_trial/v1/`).
The pattern: objects that are geometric (circles, rounded rectangles, arcs: clock face, calendar, cart, lock, radiator, magnifier, stopwatch, laptop, wallet) come out as well as the library and often cleaner;
organic or articulated objects (hands, animals, faces of a mane or an ear) do not, because the model cannot see its own drawing without a render-and-look loop, and a 3% line closes the small gaps.

Consistency with the library: same line weight (the engine re-weights it), same palette, same fill logic, same corner softness, same crop. Differences a viewer can see side by side: the SVG drawings are slightly more regular and a little
less "hand-made"; details are fewer (the library bulb has a filament in two curls and a screw thread; mine has a plain thread band); closed shapes show a tiny seam where the pen path closes (visible at the circle's start in the draw-on).

Legibility at card size (112 px): all 17 non-failing drawings read at a glance next to the library's (`card_size.png`, mine on the upper row of each pair). Night and neon: the converter produces one package for all looks; neon drops fills and takes the glow colour, as for the library, with no failure.

Draw-on (stopwatch in paper and neon, laptop, trophy; `drawon_*.png`): the pen follows the strokes in the order written, the outline is revealed under a round tip as for traced drawings, fills arrive after the pen (the stopwatch's wedge).
Failure case: a closed circle starts and ends at the same point and shows a 2 to 3 px notch where the wobbled path does not meet exactly (the converter pins the last point to the first, the line's width variation still shows it at high zoom).

## Effort and cost (estimates: no token meter was available inside the session)

* Output per drawing: the SVG itself is 0.5 to 1.1 KB, about 250 to 400 tokens (coordinate-heavy text tokenises poorly); planning the geometry (where each stroke goes, which shapes to fill) took roughly 400 to 900 more tokens, so about 0.7 to 1.3k output tokens per drawing for a first draft, 2 to 3x that for the hard ones.
* The 20 drawings, two batches of writing plus one revision of 7: about 25 to 30k output tokens in all, a few minutes of generation; the deterministic steps (check, crop, package, render all looks and contact sheets) took 14 s for all 20.
* In money, at an assumed USD 15 per million output tokens: about USD 0.01 to 0.02 per drawing for a first draft. That is NOT cheaper than the image path, which the prototype notes measured at USD 0.0063 per object (sheet of six) and USD 0.014 per ACCEPTED object including the vision gate
  (docs/WHITEBOARD_PHASE_1A_2026-11-27.md, docs/WHITEBOARD_PROTOTYPE_2026-11-27.md; method C there, language-model strokes with 1 draw and 2 fixes, was USD 0.013 to 0.021). The gains of SVG are consistency, no tracing artefacts, an editable source, and a deterministic gate; the price is the same order.
* A render-and-look loop (the model sees a PNG of its own drawing and fixes it) would very likely rescue some of the three failures but doubles or triples the cost per drawing (image tokens in, a second draw out). Not tried here (owner spend rules).

## Recommendation

GO, narrowly, for geometric objects; NO-GO as the general route for every missed word.

* Use SVG for the top missed words that are rigid or geometric objects (appliances, tools, containers, devices, vehicles seen from the side, signs, furniture): in the trial 14 of 20 were library grade after at most one revision, 3 more usable, and the 3 failures were all organic or articulated.
* Keep the image model (or skip the word and let the board write its label) for people, hands, animals, plants, faces, anything organic. Do not spend retries on them: 3 of 3 organic or articulated attempts failed, a second pass did not help.
* It is not a saving in money; decide on consistency and control. If the owner wants cost down, the cheap lever is the sheet-of-six image build (USD 0.0063 per object), not SVG.

Pipeline, nothing of it built beyond steps 2 to 4 here:
1. Generate: one model call per word with this style guide and two or three library drawings as examples in the prompt (cacheable); output one SVG. Ask for 6 to 20 strokes in drawing order, fills named by palette colour.
2. Validate: `svg_drawing_check.py check` (deterministic, free); on an error send the message list back for ONE retry; `crop` fixes viewBox and centring automatically.
3. Package and render: `svg_drawing_check.py package` then the real engine renderer in paper, night and neon plus three draw-on frames (`svg_trial_sheet.py`), a contact sheet next to the nearest library drawing.
4. Review: the owner (or a vision gate, as `lib_build.py` uses) accepts or rejects from the sheet; the vision gate also writes `meta` (titles EN and ES, synonyms, tags) and the area colours, as the builder does today. Budget a reject rate of about 1 in 4 for geometric words.
5. Register: copy the package to the catalog bucket `w/<id>.json` and add the item to `library_index.json` (id, category, titles, synonyms, tags, aspect, areas, strokes, draw_s); embed with `scripts/whiteboard_embed.py fill` (Cohere Embed v4, about USD 0.00002 per item).
6. Deploy: the index ships with the engine code (a deploy), the package is read from the bucket; the takedown path is the existing one.
Open items before step 5 could run: `aspect`, `areas`, `draw_s` and `category` of the index item are computed by `lib_index.py` from a package (use it unchanged on the converted package); a safety pass (`library_safety.py`) as for every other drawing.
