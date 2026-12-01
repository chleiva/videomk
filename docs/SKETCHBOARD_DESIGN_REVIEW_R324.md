# Sketchboard design review (R324, with R318), 1 Dec 2026

## Verdict in 12 lines

1. The sketchboard's **system** is ahead of the field: drawings and writing land on the spoken word, boards are laid out and self-checked without a person, and a render never fails. No tool I read about claims all three.
2. The sketchboard's **surface** is where the "ten years old" feeling comes from: one even Sharpie line weight, a flat off-white sheet, four primary inks and one handwriting voice. That is the 2014 doodle-video vocabulary.
3. Keep: the pen that follows real strokes, word-tied timing, the one-framing-per-board rule, the final pull-back over all boards. These are the identity.
4. Biggest gap, cheapest fix: **paper and light**. Today's paper is a flat colour (its mottling is under one grey level). Lit paper with a fine grain changes the first impression and can cost nothing per frame.
5. Second: **colour**. Orange ink on the paper measures 2.2:1, green 3.6:1, red 3.9:1 (measured today); written orange words fail the 4.5:1 text bar. A restricted palette (one ink, one accent, one highlight) is both more modern and more readable.
6. Third: **line hierarchy**. Every drawing is forced to the same line weight; the best work uses a heavy outer line, a light inner line and a pen that visibly presses and lifts.
7. Fourth: **captions** speak a different visual language (a dark app-style pill on a paper video). They should belong to the board.
8. Fifth: **9:16** uses the landscape 3x3 grid; the product's own notes call tall videos the weakest. Vertical is the main format in 2026.
9. Motion is competent but uniform: one easing curve everywhere, a camera that never moves inside a board. A 2 to 3 % slow push-in and a short "settle" on each finished thing are the restrained modern additions.
10. Sound: I found no marker sound in the engine. Pen-down intervals are already known per stroke; a soft marker sound is the one effect that has a meaning here.
11. Built in this pass: a look-variant module (`studio`, `night`) and a camera drift, with 12 deterministic tests, wired into nothing. **Not built: the before/after stills, the clips and the GIF** (see "What was not done").
12. Recommendation: ship slice 1 (lit paper, baked into the board, behind a variant) and slice 2 (palette) first; they carry most of the visible gain at near-zero render cost and no layout risk.

## What was not done, and why

The brief sets a stop line: free disk under 8 GB. `df` showed 7.4 GB when I started and 6.98 GB an hour later (other work on the machine). I therefore wrote nothing but source, tests, this document and the evidence ledger (kilobytes):

* **No QA videos were downloaded and no frames were extracted.** My view of today's look comes from the code, from the three reference pictures in `docs/whiteboard/` that I opened (`final_board_en.jpg`, `final_contact_sheet_en.jpg`, `final_4k_crop100_cloud.jpg`) and from boards rendered in memory and measured, never seen. I did not watch motion. Scores for motion, camera, transitions, pacing and sound are therefore **provisional**: read from code and one contact sheet.
* **No stills, clips or GIF exist.** Nothing is under `scratchpad/r324/`. The prototype variants have passed numeric tests (contrast, determinism, light fall-off, cost) but **nobody has looked at them**; their constants are first guesses, not tuned.
* No prototype of the timeline card or chart (R318): design only, below.

Once about 1 GB is free, the stills and clips are a short job: the variant module and a neutral board are ready (the 354 drawing packages are already cached in `/tmp/whiteboard`, so nothing is downloaded).

## 1. Today's look (from code and reference pictures)

| Part | What it is today | Where |
|---|---|---|
| Paper | One colour (251, 249, 244) plus low-frequency mottling of about 0.8 grey levels; no light, no grain, no edge | `whiteboard/board.py` `Board.__init__` |
| Ink | Neutral black (26, 26, 30); blue, red, orange, green; five pastel fills. Measured contrast on paper: black 18:1, blue 4.45:1, red 3.89:1, green 3.55:1, orange 2.2:1 | `board.py` constants |
| Line | Library drawings are regrown or thinned to ONE line weight per board; code-drawn strokes vary 7 to 8 % in width and taper 20 % at the ends | `core.raster_package`, `core.stroke_svg` |
| Reveal | Ink appears along the real pen path, growing end softened over 0.035 s; fills arrive as a diagonal zigzag | `core.reveal_map`, `Board.place` |
| Pen | A drawn marker seen from above with a soft shadow; glides between strokes on a shallow arc, lifts away when idle more than 1.1 s. No hand | `board.draw_marker`, `pen_at` |
| Writing | Two open-licence hands (Patrick Hand "neat", Caveat "casual"), pen or marker; Latin script only | `whiteboard/hand.py` |
| Easing | One quintic smooth-step for camera, pen travel and pans | `board.ease` |
| Camera | Whole board, still for all scenes of the board; 0.8 s pan between boards; final pull-back over all boards (3.8 s) | `elements/whiteboard.py` |
| Captions | Dark rounded pill, white semibold sans, active word in blue (the `paper` theme) | `scenes/captions.py` |
| Frame rate | 30 fps | timeline |
| Cost (measured in the product docs, QA) | 0.24 to 0.28 s a frame at 1080p, peak 1.5 GB of the 10 GB function | `docs/WHITEBOARD.md` |

## 2. Benchmark

Facts carry a link; lines marked *opinion* are mine.

**Whiteboard tools proper**
* VideoScribe's 2026 releases are library and workflow: a word-by-word transcript on the audio track, an image-style filter (Illustrated, Line Art, Comic, Flat, Expressive), 36 recurring characters with poses, new templates, a much larger image library [1][2]. Nothing in them changes how drawing looks. *Opinion:* the incumbent's rendering is where it was; we are not behind it.
* Golpo (AI whiteboard explainer) sells the look as a **menu of styles**: Sharpie sketch, chalkboard, technical diagram, "pen in hand", crayon, dry erase, "professional clean"; black and white on the low plans, colour on higher ones; 9:16 and landscape; a "live hand draws every frame as narration plays" [3][4]. *Opinion:* the lesson is the menu: one engine, several surfaces (paper, slate, blueprint). Our renderer can do that with constants.
* NotebookLM's video overviews (Oct 2025) ship Whiteboard as one of six, now eight, named visual styles next to Watercolor, Paper-craft, Retro Print, Heritage, Anime, plus a custom style [5][6]. *Opinion:* this is what a mainstream viewer now meets under the word "whiteboard": a textured, lit, illustrated surface, not a doodle on flat white.

**Hand-drawn interface language (Excalidraw, tldraw)**
* tldraw makes shapes look drawn with **stable, seeded** imperfection: offsets seeded by the shape's id so nothing jitters between renders, **two passes** per line with different offsets to imitate ink on textured paper, and corner rounding that depends on the angle [7]. Excalidraw exposes "roughness" per shape through rough.js [8].
* *Opinion:* this is the modern hand-drawn signature: precise layout, imperfect line. We already have the seeded wobble; we lack the second pass and the weight contrast.

**Motion design generally (2026)**
* Trend roundups for 2026 agree on texture over polish: grain, paper edges, visible hand-made marks, subtle wobble; kinetic typography is the most cited format because most short video is watched muted; vertical is the main format [9][10][11]. These are agency and vendor blogs, not research; I take the direction, not the detail.
* Kurzgesagt describes its own work as vector illustration with flat 2D animation and some 3D [12]; analyses credit a tightly held palette and simple round shapes [13]. *Opinion:* the takeaway for us is palette discipline per video, not their style.

**Short-form retention and captions**
* Vendor tests report gains for word-by-word captions with a coloured active word (figures from 18 % to 34 %), and attention windows of 1.4 to 3 s; none has a published method [14][15]. We already have word-by-word captions. *Opinion:* the claim worth acting on is the first two seconds: something must be drawn at once.

**Accessibility**
* WCAG sets 4.5:1 for text contrast (3:1 for large text), and its guidance on motion names parallax and large translations as triggers for vestibular reactions; a commonly cited rule keeps motion small in the central field [16][17].

## 3. Scores

Today versus the best I found for each line (a different leader per line). **p** = provisional (motion not watched).

| | Today | Best | The gap in one line |
|---|---|---|---|
| Line and pen quality | 6 | 9 | one weight, little pressure; clip-art feel |
| Paper and lighting | 3 | 9 | flat sheet, no light, no grain |
| Colour | 5 | 9 | four primaries; orange and green fail text contrast |
| Typography | 6 | 9 | one voice; titles differ only by size |
| Layout and hierarchy | 8 | 9 | strong (measured, self-checked); title can drift |
| Motion and easing | 6 p | 9 | one curve for everything; nothing settles |
| Camera | 5 p | 9 | still inside a board (chosen for legibility) |
| Transitions | 7 p | 8 | pan and final wall are good and ours |
| Sound | 3 p | 8 | no pen sound found in the engine |
| Pacing and density | 7 p | 9 | bars exist (4 things per 10 s); slow first seconds |
| Captions | 5 | 9 | app-style pill on a paper video |
| 9:16 native feel | 5 | 9 | landscape grid in a tall frame |
| Delight | 6 | 9 | the pull-back delights; little else surprises |

## 4. The gaps, one by one

Effort S = under 2 days, M = up to a week, L = more. "Cost" is per video at render.

| Gap | What the watcher feels | What the best do | Smallest change | Effort | Risk to reliability | Cost | New assets |
|---|---|---|---|---|---|---|---|
| Paper | "a slide", flat, digital | lit, grained surfaces [5][9] | bake a key-light fall-off (5 %) and a static fine grain into `Board.paper` once per board | S | none to layout; golden stills change only in the variant | none per frame (static picture; grain is static so the encoder pays once) | none |
| Colour | dated, school primaries; pale words | held palettes [13] | per-video palette: ink + one accent + one highlight; darker orange and green for WRITTEN words | S | low: constants; a test pins 4.5:1 for every writing ink | none | none |
| Line | clip-art | weight contrast, two passes [7] | (a) pressure 7 % to about 15 % and a longer taper on code-drawn strokes; (b) a second, offset pass on arrows and marks; (c) later: redraw library art with a heavy outline and light inner lines | a,b S; c L | a,b low (marks' clearances are measured from the centre line; re-run the marks tests); c touches the library | none | c: library art |
| Captions | two products on one screen | captions styled with the piece [11] | a `board` caption style: ink-coloured text on the paper band, a highlighter stroke behind the active word, no pill | M | medium: legibility over drawings in tall frames; keep the pill as fallback when ink is underneath | none | none |
| 9:16 | landscape squeezed | vertical-first layouts [9] | the 2-column, 4-row grid for tall frames already named as next step in `docs/WHITEBOARD.md` | M | medium: layout code; the fixtures and score cover it | none | none |
| Camera | static, "screenshot" | slow push-in | 2 to 3 % drift over each board (`look.drift`) | S | low for layout; **defeats the resting-frame cache** | every frame is resampled; must be timed per chunk before shipping | none |
| Motion | mechanical evenness | varied easing, settle | fills ease in as a wash (0.25 s) instead of a hard zigzag edge; a finished drawing's label lands with a 4-frame ink "press" | M | low | small | none |
| Sound | silent drawing | foley tied to action | a soft marker sound during pen-down intervals, ducked under the voice; the stroke times exist | M | low (audio mix only) | none at render | one licence-clean or self-recorded marker loop |
| Typography | one voice | two voices | titles in the broad marker with a highlight sweep; labels in the pen (both tools exist) | S | low | none | none |
| Hook | slow start | something happens in 2 s [14] | first drawing starts by 0.3 s and the title follows it, on 9:16 | S | low (`first_at` exists) | none | none |

## 5. Prototype (code only)

`backend/lambdas/engine/whiteboard/look.py`, new, imported by nothing (a test asserts it):

* `apply(frame, variant)`: `classic` returns the frame itself; `studio` = lit paper (5 % fall-off from an upper-left key light, a slight warm shift), static fine grain (about 1.5 levels), blue-black ink (20, 26, 44) and a slow 9 % variation of ink density; `night` = slate board (24, 30, 41) with chalk-light ink, hue kept.
* `drift(view, t, dur, size, amount)`: a one-direction push-in about the view's centre.
* `contrast(a, b)`: WCAG ratio, for the palette tests.

Measured in memory on the neutral "tides" board, all four aspects: black-ink contrast 18:1 today, 16.4:1 in `studio`, 12.3:1 chalk on slate in `night`; blue stays blue on the slate at 4.5:1 or better. Same size, deterministic bytes. Fields kept per frame size: under 16 MB at 1080p.

**Cost, honestly:** as a per-frame pass `studio` took **109 ms a 1080p frame** on this Mac, more than the board frame itself (55 to 85 ms locally). That is not shippable as written. The production form is to bake light, grain and ink tone into the board's own arrays when the board is built (once, about half a second today), which costs nothing per frame and keeps the resting-frame cache. The marker sprite then needs its own small tone adjustment.

Tests: `backend/tests/test_whiteboard_look_r324.py` (12) with `test_el_whiteboard.py` (30): 42 passed, recorded under label `sketchboard-design-r324`.

## 6. For the owner's eye: three directions

| | A. Studio paper (recommended) | B. Slate | C. Blueprint |
|---|---|---|---|
| Surface | warm white, lit from upper left, fine grain | deep blue-grey, chalk-light line | pale blue-grey grid paper |
| Ink | blue-black + one accent (coral) + yellow highlight | chalk white + one accent (amber) + teal | navy + one accent (orange) |
| Feels like | today's board, photographed well | night mode, premium, tech | engineering, finance, "technical" |
| Risk | lowest: same identity | fills and pastel colours need a second look | grid competes with handwriting |
| State | prototype in code, unseen | prototype in code, unseen | not built |

Recommendation: A as the new default candidate after the owner sees stills; B as a selectable variant ("dark"); C later, if at all. Decisions needed: (1) A/B/C; (2) one accent colour per video or today's four inks; (3) marker sound yes or no; (4) pen sprite or a hand (I recommend staying with the pen: a hand covers too much of a 9:16 frame).

## 7. Roadmap

| Slice | What | Effort | Verification (all deterministic) |
|---|---|---|---|
| 0 | Render the missing stills and clips from `look.py` (4 aspects, before/after; two 6 s side-by-side clips; GIF) and tune constants by eye | S | owner looks |
| 1 | Bake the chosen surface into `Board` behind `look` on the board props; default unset = byte-identical | S | golden still unchanged by default (hash); variant: pixel probes for light fall-off and grain amplitude; render time per chunk within 5 % of today; peak memory unchanged |
| 2 | Palette: writing inks at 4.5:1 or better, one accent per video | S | contrast test over every ink and fill; fixtures re-scored |
| 3 | Line: stronger pressure and taper, second pass on arrows and marks | S | marks and arrows tests (zero collisions stays zero); stroke-width probes |
| 4 | Captions in board style, pill as fallback | M | contrast probe under the active word on every fixture board, four aspects |
| 5 | Tall grid (2 x 4) | M | score fixtures: coverage and smallest writing on 9:16 and 4:5 |
| 6 | Camera drift, wash fills, settle | M | frame-time per chunk; drift is monotonic; no writing leaves the content box |
| 7 | Marker sound | M | audio envelope test: sound only inside pen-down intervals, ducked under speech |

Beyond the renderer: 60 fps for drawing motion (doubles frames and render cost; try on one chunk first); a dark variant offered in the apps; HDR is not worth it for line art; cover pictures that use the finished board in the chosen surface; a reduced-motion export (no drift, cuts instead of pans); non-Latin handwriting (today Latin only); a caption contrast floor in every theme.

## 8. The plain chart, timeline and list scenes (R318)

Not prototyped. Read from `scenes/style_kit.py` and `flow_scenes.py`: gradient accent cards, soft shadows, a drifting dot grid, eight accent pairs, spring reveals. *Opinion:* these are tidy 2021 product-UI cards; next to the board they look like another product. To make the two feel like one:

* The same surface: the lit, grained paper (or slate) behind cards instead of a pale flat gradient.
* One accent per video, shared with the board's accent; drop the two-colour gradients for a flat accent with an ink-coloured outline.
* Timeline: one drawn line that grows along the steps with the pen's easing, numbered stops ringed by hand (the board's circle mark), the active step under a highlighter sweep.
* Chart: bars filled with the board's wash, values written in the label hand, axis as one drawn stroke.
* The same caption style.

Effort M for timeline and chart together once slice 1 exists; verification by golden stills per aspect.

## Sources

1. https://blog.videoscribe.co/whats-new-smarter-audio-syncing-and-more-consistent-visuals
2. https://blog.videoscribe.co/thousands-of-new-imagesa-whole-new-creative-range
3. https://video.golpoai.com/
4. https://www.g2.com/products/golpo/reviews
5. https://blog.google/technology/google-labs/video-overviews-nano-banana/
6. https://support.google.com/notebooklm/answer/16454555
7. https://tldraw.dev/blog/engineering-imperfection-with-draw-shapes
8. https://www.hackdesign.org/toolkit/excalidraw/
9. https://designity.com/blog/2d-animation-trends-2026
10. https://blog.videobolt.net/post/top-motion-graphics-trends-2026
11. https://www.creativebloq.com/design/graphic-design/texture-warmth-and-tactile-rebellion-the-big-graphic-design-trends-for-2026 (headline and standfirst only; the body did not load)
12. https://kurzgesagt.org/youtube/
13. https://artsatmichigan.umich.edu/ink/2019/09/27/simple-bright-beautiful-the-work-of-kurzgesagt
14. https://www.opus.pro/blog/best-caption-presets-styles-boost-retention
15. https://dev.to/bulkdl/hook-engineering-the-science-of-the-first-3-seconds-in-short-form-video-2026-2jp9
16. https://w3.org/WAI/WCAG21/Understanding/animation-from-interactions
17. https://web.dev/learn/accessibility/motion

Only sources 1, 3 and 7 were opened and read; 11 loaded as headline and standfirst only. All the others (2, 4 to 6, 8 to 10, 12 to 17) were read as search-result summaries, not opened, so their detail is second-hand. Vyond, Doodly, Explain Everything, Canva, Adobe Express, Descript, Synthesia and HeyGen were not researched in this pass.

## Addendum, slice 0 done (same day, after disk was freed)

Stills, clips, a GIF and a contact sheet now exist (script: `backend/scripts/sketchboard_look_stills.py OUT_DIR`; two invented boards, tides and compound interest; classic, studio, night; 16:9, 9:16, 1:1, 4:5). This replaces "nobody has looked at them" above. What I saw, and what I changed by eye:

* **Studio, first guess: almost indistinguishable from classic.** Light fall-off raised from 5 % to 10.5 %, grain from 1.5 to 3.2 levels, ink-density variation from 9 % to 12 %, a warmer far corner. Now the sheet reads as lit from the upper left; the blue-black ink is visible. It is still a restrained change: at thumbnail size the difference is the light, not the grain.
* **Night, first guess: wrong twice.** The paper's faint mottling came back as camouflage blotches on the slate, and light fills (the yellow moon, the highlighter) turned into brown stains. Fixed with a dead zone near paper white and a lift of light colours by their chroma. Now: clean slate, chalk line, gold moon, blue stays blue. Still weak: the highlighter behind red writing is a dull olive band with low contrast, and the marker's white barrel turns dark. Both need the baked form (slice 1), where fills and the pen are coloured directly instead of turned over.
* **9:16 confirms gap 5:** on both boards the content sits in the middle third with empty paper above and below.
* The clips show classic and the variant drawing in step; the variant changes nothing in timing or layout (it is a pass over the same frames).
* Not done in slice 0: the camera drift is in code and tested but not shown in a clip; no R318 stills.
