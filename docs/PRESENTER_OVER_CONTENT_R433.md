# R433: "Presenter over content", a talking head cut out over the content (phase 1: research, spec, feasibility, stills, build plan)

Owner request, 3 Dec 2026: a template that is a talking head, but not on black: the talking head sits on an automatic background (a video or photos the user provides), has a transparent background and overlaps whatever is presented (sketch drawings, photos from the library, ...). "The style must be really good: follow best practices for this type of talking head."

Phase 1 only: research, design spec, feasibility, prototype stills, phase 2 plan. **No app or engine code was changed.** Spend: USD 0 (no model, speech, image or render-service call, no video, no AWS write, no web scraping; the best practice is from the author's knowledge of 2026 news, explainer and creator formats, no source quoted as a measurement).
Labels: **R** read in code or docs, **M** measured in an existing doc, **E** estimate, **P** proposal (a number to be proved on stills and then on one or two real QA videos, not a fact).
Related: `docs/TEMPLATES_R387.md` (catalog, slots, suggestions), `docs/VIDEO_MATTING_R344.md` (cut-out, R374, R377, R383), `docs/RECORDING_LED_SPLIT_R337.md` (R354, R418 split), `docs/STYLE_ROW_R426.md` (overlays), `docs/MEDIA_INVARIANT_R424.md` (backdrops), `docs/MAPS_V2_R425.md`, `docs/SOURCING_V2_R427.md`, `docs/PRICING_MARGIN_R358.md`, `docs/COST_LEVERS_2026-11-28.md`.
Not touched (in flight elsewhere): the R424 to R432 files.

Review stills (stand-in presenter, publishable): scratchpad `presenter_r433/review/index.html` (folder path in section 4). Real-person composites: `presenter_r433/private/` only (labelled PRIVATE, never committed).

---

## 0. The short answer

1. **It is feasible, and the hard half already exists.** The person cut-out (`engine/matting.py`: MediaPipe selfie model, motion-adaptive smoothing, R377 edge choke and colour coverage, R383 padding guard, fail-soft with refund) and the alpha compositing over a Python-drawn layer (`recording_split.segment_graph(matte=)`, `matte_over`) are built and tested. What does not exist: a render route that puts the cut-out over a FULL-FRAME content track (today the cut-out runs only on the split layout, on black or paper, beside a board), a content track that follows the words every 4 to 8 s, the finishing that makes a cut-out look filmed (shadow, light wrap, rim, dim), and layout and state rules.
2. **Five layouts, chosen by code from aspect, content kind and Style** (section 2.1): A anchored presenter over full-bleed content (the default), B text behind the presenter (hook and chapter openers), C split (lists, steps, sketch boards), D bubble bust (vertical and square when the content must be big), E full presenter punch (emphasis, hook, call to action).
3. **No new model call.** Scene boundaries come from the sentences and word times of the recording (`speech.py`, `segment_boards` dynamic programming with other limits); the content kinds and subjects come from the existing edit director's one optional typed call (`cutaways.choose`: sentence, kind, subject, duration), with the deterministic `select` as fallback. The call needs a bigger limit profile (more scenes per minute), priced inside the existing supplement.
4. **Price is covered by today's lines** (recording-led 1 credit a started minute, cut-out 1, picture supplement 1 to 2): modelled margin 76 to 91 % at the Max net per credit, above the 65 % target, EXCEPT when the cut-out is off or falls back and the pictures are stock and many (10 min: about 53 %). That needs an owner decision on a content-scene supplement line (section 2.7). No price changed here.
5. **Known cut-out weaknesses decide the quality**: tight head-and-shoulders clips whose torso touches the source's side edges look like a floating rectangle; an LED or coloured wall can leave a blob (the "small blue patch by the shoulder", reproduced here from the saved R377 masks); hair and glasses are the model's weak spot; the mask is 720 px long side. Section 3 lists fixes: most are small (edge-touch fade, despill, mask quality gate that falls back to a card), light wrap, rim and shadow are new render code, a better matte model is an owner/licence decision and paid compute (not now).
6. **Phase 2: about 27 to 33 engineer days in 8 slices, MVP (layout A with photos, backdrops and the template) about 14 to 16 days**, behind a knob `presenter_layouts_on` (ON on QA, OFF on prod, the R424 to R426 stage-default pattern), calm pins recorded first (section 5).

---

## 1. Best practice: how a presenter over content is composed (2026)

The numbers are the proposal P for the first build. They come from how news desks, explainer channels and creator tools (text-behind-subject, split presenter plus b-roll, picture-in-picture, vertical talking head with b-roll) compose the shot, translated into this engine's design units (short side 1080, `engine/frame.py`).

### 1.1 Ten rules with numbers

| # | Rule | Numbers (P) |
|---|---|---|
| 1 | **Scale: a medium close-up, anchored to the bottom edge.** The presenter is a bust cut by the frame at the chest, never a floating cut-out with a hard bottom (only the bust bubble D fades its torso out). Height is measured from the top of the hair (matte top) to the frame bottom. | A: 16:9 55 to 65 % of the frame height, 9:16 46 to 52 %, 1:1 55 to 60 %, 4:5 52 to 56 %. E punch: 100 to 115 % (16:9), 80 to 95 % (9:16). D bust: 28 to 36 %. C split: 90 to 100 % of the height beside the content. |
| 2 | **Position by the rule of thirds, content on the other side.** In 16:9 the head centre sits on a vertical third line (x 30 to 36 % or 64 to 70 % of the width); the content's focal side is the opposite one. In 9:16 and 4:5 the presenter is centre-right or centre-left (x 56 to 66 %) and the content is above. Eye line (matte top plus 24 % of the bust height, no face finder) lands at 45 to 55 % of the frame height in A, 33 to 40 % in E. Headroom in E: 3 to 8 % of the height above the hair. | The side alternates per chapter (at most one flip per 20 s, never inside a sentence); RTL languages mirror. No gaze is detected, so "looking room" comes from consistency, not from the face. |
| 3 | **Content moves away from the presenter.** The focal side of the photo or clip is placed opposite the presenter; Ken Burns pushes toward the empty side; text, strap and kickers sit on the content side. | Ken Burns 4 to 6 % zoom over 4 to 8 s on own photos (never more: no face finder, so an own photo is never cropped hard), up to 12 % on stock; direction away from the presenter. |
| 4 | **Cut-away rhythm.** Content changes every 3 to 6 s for video b-roll and 4 to 8 s for photos (never under 3 s); the presenter alone (E) returns on emphasis. A change lands 0.15 to 0.25 s BEFORE the word that names the new content, never mid-word. | E punch 1.5 to 4 s, at most one per 15 to 20 s; hook punch in the first 2.5 s; call to action in the last 4 s. A layout stays at least 3 s before changing (no ping-pong). Presenter alone never longer than 6 s except by choice. |
| 5 | **Edge and cut-out finish.** Pull the model's edge in, replace the old background's colour in the edge band, soften. | Choke 1 px at the 720 working size (about 1.5 px at 1080p, R377 default), colour decontamination in a 4 px band, feather 0.8 to 1.5 px design. |
| 6 | **Make the presenter belong to the scene.** A thin rim on the edge facing the light, light wrap, one soft contact shadow on the content, a gentle dim and desaturation of the content in a soft zone around the presenter, a small colour match. Skin tone is never re-graded beyond the match. | Light wrap 4 to 6 px at 1080p, 20 to 30 % (20 to 25 % on hair against bright content); rim 1.5 to 2.5 px, 25 to 30 %; contact shadow sigma 2 to 2.5 % of the bust height, 35 to 45 %, offset 1.2 % down and 1 % away from the light; content dim 15 to 25 % in a soft zone 1.3 times the presenter's width, desaturation 10 to 15 %; mean colour shift 15 to 20 % of the difference; skin hue within 5 degrees of the source. |
| 7 | **Text behind the person (depth title).** At the start and at chapter openers only: at most 4 words in at most 2 lines, bold capitals or the Editorial serif, 75 to 92 % of the frame width, the presenter hides at most 30 % of the glyph area, content dimmed 30 to 40 % and blurred 3 to 5 px so the title reads. | 1.5 to 3.5 s; at most 3 per video, at least 20 s apart; needs a clean matte (quality gate), else an ordinary title over the dimmed content. |
| 8 | **Safe zones.** Never under the platform UI, the corner mark or the captions; the face box stays above the caption band. | Use `engine/frame.py`: caption bottom y 1010 / 1600 / 1020 / 1290 (16:9, 9:16, 1:1, 4:5), margins x 140 / 72 / 80 / 80, top 70 / 310 / 150 / 150, right button column 130 px in 9:16, platform bottom 320 px in 9:16. With a presenter of the sizes above the head box ends at y 679, 1341, 717, 927, the caption band starts at 871, 1431, 871, 1136: clear in every aspect (stills: `safe_zones.jpg`). |
| 9 | **Name strap and titles.** One strap per presenter, 0.6 to 1.0 s after the presenter first appears, 4 to 5 s, beside or just above the head box, never over the face; content labels (R426 `alt` straps) are suppressed while it shows. Captions: two lines at most, 7 words (9:16) / 11 (16:9), 46 to 58 design px with a 4 px outline, in their band. | Strap: R426 variants (Editorial hairline, Documentary glass bar, Social chip), `titles.name`, `titles.role` (R387), only text the person gave. A recording that already burns captions or a name label shows them twice: a person's switch, no detection. |
| 10 | **Sound.** The presenter's own voice, polished (`voice_polish`, stage target -14 LUFS, -1.5 dBTP); the background video muted by default; a music bed 12 to 18 dB under the voice with the existing side-chain ducking; no effects except an optional short whoosh at an E punch in and out (at most one per 20 s, meaningful only, R411). | Music default off (as the lightboard template, a "Change this" row), background video sound off unless the person asks. |

### 1.2 How the five shapes are used in 2026 formats (why these five)

* **News and explainer desks**: presenter lower-left or lower-right at 55 to 65 % over a full-bleed shot or an over-the-shoulder panel, lower-third strap, a quick cut to full presenter on a key line. = A, E.
* **Creator "depth" effects**: a big word between the background and the person (text behind subject), used on the hook and chapter changes only (overuse reads as a filter). = B.
* **Presenter plus b-roll in vertical**: content on top, presenter in the bottom half, captions over the chest; or a small bust in a corner when the b-roll must be big. = C stack, D.
* **Lists, steps, diagrams, sketch boards**: the presenter on one side flush to the frame, the board on the other (the R418 split already does this with a card; the cut-out version drops the card). = C.
* **Picture-in-picture**: a rounded card or a bust; here always the whole video or the matte (never a circle crop of the face: the "whole at its own aspect" rule). = D, and the fallback when the cut-out is unavailable.

---

## 2. Design spec

### 2.1 The layouts, deterministic from aspect, content and Style

Geometry is a pure function (a Frame and the matte box in, rectangles out), like `overlays.layout_*` and `recording_split.geometry`. Placement uses only the **matte's bounding box** (top of the mask = top of the hair) to normalise the scale: the source frame is never cropped (translated and scaled whole), and nothing finds or follows a face. `tests/test_no_face_r354.py` must stay green and is extended to the new module.

| Layout | When (first match wins) | Presenter | Content | Overlay and text |
|---|---|---|---|---|
| **E punch** | hook (first 2.5 s), a sentence with an emphasis signal (number, "never", "always", a question) at most one per 15 to 20 s, the last 4 s | 16:9 108 % of the height, head centre at x 34 %, 9:16 80 to 95 %, 1:1 100 %, 4:5 92 %; scale and position ease in 0.4 s | the current content, blurred 8 to 10 px and dimmed to 50 % | one keyword of 1 to 3 words (stat or key term, `text_fit`), Social: accent colour |
| **B depth title** | the first scene when a title exists (the hook text of the director), a chapter opener; not Editorial-restrained unless the person's style is Social or Documentary (Editorial may use it once, at the start) | 16:9 80 %, 9:16 70 %, centred; needs a clean matte | dimmed 34 % and blurred 4 px | the title in the raw layer BELOW the presenter (free in the existing composite: Python draws raw frames, ffmpeg overlays the presenter on top) |
| **C split** | the scene's kind is a board, steps, list, chart or timeline (the director's `board` / `chart` / `timeline`, the R410 steps cards) | 16:9: flush to the frame's side, 90 to 98 % high, head centre at x 20 to 22 %; 9:16 stack: content card in the upper 55 %, presenter flush at the bottom 43 %; 1:1: flush left 86 % | the board or steps card takes the rest (R418 numbers, `split_layout.fit_board`), neon on dark for Social and Documentary, paper for Editorial; no card around the presenter | the board's own headline; captions over the presenter's chest as in R418 |
| **D bust** | 9:16 or 1:1 and the scene's content must be big (a map, a diagram, a user video, a photo with a named subject) | 28 to 36 % high, left or right inside the margins, torso fades out over its last 20 to 25 % (it ends above the caption box) | full-bleed | a kicker label (R426) on the content, captions in their band |
| **A anchored** (default) | everything else | 16:9 64 %, 9:16 50 %, 1:1 58 %, 4:5 54 %, flush to the bottom, centre at x 66 to 73 % (or 27 to 34 % mirrored) | full-bleed, Ken Burns or clip, focal point on the opposite side, dimmed 15 to 25 % near the presenter | name strap beside or above the head box; R426 labels, kickers and the R425 locator inset on the content side (the locator already gives way to a strap) |

Style (R426 `visual_style`, price neutral, `auto` by aspect, platform and length): **Editorial** restrained: cool grade, dim 18 %, hairline strap, at most one B (the start) and one E per 25 s, calm easing; **Documentary**: warm grade, dim 22 %, glass strap with accent bar, B at chapter openers (at most 3), E per 20 s; **Social** (9:16 under a minute by `auto`): larger presenter (+12 %), accent chip strap, capital titles, B at the start and E per 15 s, pop captions (the caption variant is the open R426 follow-up). `reduced_motion` makes every transition a 0.25 s crossfade with no scale animation, no Ken Burns, rim and shadow unchanged.

Transitions: a layout changes only at a scene boundary; presenter scale, position and the content swap run together over 0.35 to 0.5 s (`PanelAnim` ease, a pure function of time so chunk-parallel renders are identical); never inside a sentence; a minimum dwell of 3 s.

Side rule: `auto` = presenter right in LTR, alternating at each chapter (at least 25 s), mirrored for RTL; the person can fix a side in "Change this" later (not in slice 1).

### 2.2 Content sources and their order (the content track)

The content track is a list of scenes tiling the recording's timeline (the spine). For each scene the first source that applies wins:

1. **The person's own background video** (a second video the person marks as background): the base layer for the WHOLE video, played in order, muted, **whole at its own aspect** (a vertical clip in a landscape frame is shown whole over a blurred copy of itself, R354 rule `fit`; **cropped by `cover` only when the request says so**, enlargement at most 1.5x and crop loss at most 35 % as `vidup.placement_rule`). When it is shorter than the need, the remaining scenes use sources 2 to 6; when longer, only the part used is rendered; it is never looped as a trick and never held frozen for more than 1 s.
2. **The person's own photos** (My media, `own_media` rules): in the order of their ids matched to the sentences by `own_media.place_with_match` (their descriptions against the words), one photo per scene, Ken Burns 4 to 6 %, shown whole over a blurred copy when a crop would lose more than 12 % (stricter than the clip rule because nothing here knows where a face is), never a hard crop, credits none. `own_media_only` is honoured (no stock when the person said so).
3. **Library, stock and Wikipedia pictures** (R427 waterfall, `stock.scout_waterfall`: catalog, Wikipedia and Commons by the named thing, Openverse relaxed, last resort), verified by the existing reviewer; credit line as today.
4. **Sketchboard drawings and diagrams** (the C layout): boards from `split_boards` (typed call, deterministic keyword board as fallback, R417 label guard), neon, paper or the card style of the Style; steps cards (R410) for ordered lists.
5. **Maps** (R425 `map` element, offline resolver, the R424 repair rules) when the sentence names a place and no picture was found; the locator inset gives way to the strap.
6. **Backdrops** (R424 ladder: the video's own nearest verified picture, a frame of the nearest clip, a shipped 3D loop, the procedural dark backdrop `bg_animated`; never a plain colour, never a text card) when nothing else exists. With NO background media at all and no sentence with a subject, the whole track is the ladder with slow drift and the R426 title layout at the start: the video is a presenter in a designed room, never black.

A scene with no source of its own **carries over** the previous scene's picture with a continuing Ken Burns move (R424 `media_repair` merge rule: same asset, no second credit, never across a chapter start, at most two scenes per picture).

### 2.3 Scene boundaries follow the words

* Segmenter `segment_scenes(rows, duration, profile)`: the `segment_boards` dynamic programming (cuts at sentence starts, pause and topic-change bonus, deterministic) with the profile limits `min 3.5 s, aim 6.0 s (photos 6.5, video 4.5), max 10 s, hook scene 2.5 s`, at most 120 scenes.
* The time of a content change comes from the sentence's own words (`speech.candidates`: the naming word), minus the lead 0.15 to 0.25 s; a change never starts inside the first 1.2 s or in the last 1.0 s; a sentence that is itself longer than 10 s is cut at its biggest pause.
* A layout request follows the same boundaries (section 2.1 table), so a punch never splits a sentence.

### 2.4 What the planner is asked to produce (no extra call)

* Reused: the edit director's single typed call (`edit_director/cutaways.py` `SCHEMA`: per item `s` sentence number, `kind` picture / board / chart / timeline, `subject`, `duration_s`, plus `chapter_titles`) and its deterministic fallback `select` / `pick`. The `presenter` limit profile raises the caps this call and the picker apply: today at most 2 per minute, 12 per video, 30 % share, one per 20 s, first 5 s, last 6 s (**R**); for this template about 8 to 12 content scenes per minute, no share cap, gap 3.5 s, first 1.2 s, last 1.0 s. The model's answer stays advisory: code owns every limit (as today).
* Raised ceilings: `MODEL_MAX_TOKENS` 900 to about 2,200 (30 items at about 45 tokens), `MODEL_CEILING_USD` 0.05 to about 0.08 (E), chunking by 90 s of speech when a recording is longer (a talk of up to 10 minutes is about 7 calls of at most USD 0.03, E; or one call per 3 minutes).
* A sentence with no candidate gets `kind: picture` with the sentence's own noun phrase as subject (a deterministic noun pass like the R425 place-noun pass), then the carry-over rule.
* `layers.split.boards` and `layers.cutaways` keep their existing forms (typed segments); a new `layers.over` list holds `{t0, t1, layout, side, content: {kind, key|props}}` entries validated like `rs.validate` and clipped per chunk for the hash.
* The planner line of R426 (specific `alt` labels, `chapter` titles) is reused for content labels and chapter plates; nothing is added to the writer prompt.

### 2.5 Fallbacks (nothing is ever bare)

| Case | Result |
|---|---|
| no background media at all | the R424 ladder under layout A, title layout at the start (above) |
| a picture lost | R424 repair (map, merge, backdrop); `media_invariant_on` pre-render check applies |
| `CUTOUT_UNAVAILABLE`, the mask guard says "padding only", the quality gate says "too risky" (section 3) | the presenter shows as the **whole video in a rounded card** at the layout's place (A: 34 % of the width in 16:9, 9:16 bottom card 46 %), B becomes an ordinary title over the dimmed content, E becomes the video full frame; the cut-out credit line is returned (the R374 path) and the note `cutout_not_made` says so |
| no speech | the template needs speech (slot `needs_speech`); not offered |
| recording shorter than 15 s | not offered (slot `min_s`) |

### 2.6 Template (data, `templates_catalog.json` version 5 -> new entry `presenter_over`)

Working name "Presenter over content" / "Presentador sobre el contenido". Promise: "You talk, your pictures and videos appear behind you." Listed only when `presenter_layouts_on`, `cutout_person_enabled` and the stage's whiteboard capability say so (a template whose settings the stage lacks is simply not listed, R393). Experimental label like the lightboard while the cut-out is Experimental.

* **Slots**: `video` (the recording of the person, `video_own`, 1, `needs_speech`, 15 s to 600 s as the lightboard); `media` (optional, `photos_clips`, up to 200 photos and clips, "Pictures and videos to show behind me"), with a **role** per attachment: `presenter` (the recording) or `background` (a video meant as the base layer; a plain clip with speech is the presenter). The role is a new request field (the R404 attach-chip idea), set by the slot tile; absent = the first video with speech is the presenter and the others are content. `name`, `role` text (optional, 40 characters). A reference document slot (R404 `reference`) is **not** offered until that design is built.
* **Settings it sets (SOFT)**: `layout: over` (new typed value next to `auto` and `split`; routes the recording-led plan to the new render), `cutout: person`, `voice_polish: on`, `visual_style: auto`, `captions: true`, `aspect: 16:9` (a vertical person recording is offered 9:16 or 4:5 in "Change this" instead of black bars), `length: recording`, `music: off`, `own_media_only` untouched.
* **Changeable (at most 3)**: `visual_style`, `cutout` (person / key / off, a card when off), `music`. Adaptable: the same plus `layout` (back to `split`).
* **Scaffold** (plain, no brackets, under 160 characters, R411): "Use my recording and show my pictures behind me." / "Usa mi grabación y muestra mis imágenes detrás de mí."
* **Suggestions** (deterministic, quiet, R387 section g): new rule **A6** before A2: exactly one video with speech (15 s to 10 min) AND at least 3 other photos or clips attached -> "Looks like a recording with pictures. Show them behind you?" (`presenter_over`); A2 (lightboard) stays for a video alone. Prompt words (lexical, EN/ES): "over my photos", "behind me", "presenter", "news style", "explainer with me", "sobre mis fotos", "detrás de mí", "presentador", "estilo noticiero". A person-recording-only request with the words keeps the first match rule.
* **Planner block**: the DECIDED SETTINGS block lists `layout=over cutout=person visual_style=auto`; adaptation as today.

### 2.7 Price: existing lines, margin check, owner decisions

Today's lines (R): recording-led **1 credit per started minute** (rounded table R421; no class row), cut-out **1 credit per started minute** (`cutout_credits_per_minute` 10 at the x10 reference scale; returned when it falls back), the director supplement from the length alone (`edit_director/pricing.supplement_credits`, live code: picture-only 1 credit up to 4 min, 2 up to 10 min; board 1 / 2 / 3 / 4 / 5 for 1 / 2 / 3 / 5 / 10 min), own media as attachments (1 unit per 7 above 20) and a background video over 20 s as a **source** (`source_minute_credits` 1.0 unit a started minute, minimum 3 units), voice polish free. 4K multiplies the base as today. Typed fields in the price token: `layout`, `cutout`, `visual_style` (`vstyle=`), `template=id@v;touched;expanded`. A new `layout: over` value is bound the same way.

Real unit costs (USD): recording-led base P90 0.026 to 0.055 per started minute, split P90 0.039, director extras P90 0.027 (**M**, `PRICING_MARGIN_R358.md` section 1, n = 2 to 4); Transcribe 0.006 a minute in code (the brief said 0.024, open, `RECORDING_LED_EDIT_ANALYSIS`); cut-out about 0.0025 (R344) to 0.004 (R377 refine) a video minute (**E**, 3x slower than the Mac assumed, not measured on Lambda); a source minute 0.0085 to 0.0095 plus 0.030 per source (**M**, audit); a stock picture about 0.01 at P90 (reviewer calls, Openverse free, **E**; the code's `cutaways.USD_P90` says 0.02, **E**); the director call about 0.03 to 0.08 per video (**E**); board call up to 0.10 per video; HD render about 0.028 a minute after the 4 GB function (**E**); voice polish under 0.0001 a minute.
New work per started minute (**E**): composite of a second 1080p layer and the matte 0.03.

Model: cost per video = minutes x (0.006 + 0.04 + 0.03 + 0.004 cut-out) + pictures (8 a minute x 0.01) + 0.05 director; revenue = credits x 0.425 (Max monthly net, the lowest; Pro 0.567):

| Case | 1 min | 3 min | 5 min | 10 min |
|---|---|---|---|---|
| Credits charged today (base + cut-out + picture supplement) | 3 | 7 | 12 | 22 |
| Stock pictures, cut-out on: cost / margin / credits needed at 0.15 | 0.21 / 84 % / 2 | 0.53 / 82 % / 4 | 0.85 / 83 % / 6 | 1.65 / 82 % / 12 |
| same, worst picture price 0.02 | 0.29 / 77 % / 2 | 0.77 / 74 % / 6 | 1.25 / 75 % / 9 | 2.45 / 74 % / 17 |
| Own media only, cut-out on | 0.13 / 90 % | 0.29 / 90 % | 0.45 / 91 % | 0.85 / 91 % |
| Stock pictures plus a board call (C layouts) | 0.31 / 76 % | 0.63 / 79 % | 0.95 / 81 % | 1.75 / 81 % |
| **Stock pictures, cut-out off or fallen back (credits 2 / 4 / 7 / 12)** | 0.21 / 76 % | 0.52 / 70 % | 0.83 / 72 % | 1.61 / 68 % (53 % at the worst picture price) |

Verdict: every case with the cut-out on clears the 65 % target (R358) by a wide margin, because the cut-out line (1 credit a minute for about 0.004 of cost) carries the slack. The thin case is no cut-out with many stock pictures, long. **Owner decisions (none applied):** (1) is a separate "pictures behind you" supplement line wanted, sized from the scenes per minute (about 1 credit per started minute above 3 sourced pictures a minute, returned when none is sourced), so the template stays on target with the cut-out off; (2) keep the cut-out at 1 credit a minute for this layout (it is Experimental and priced for the lightboard); (3) confirm the picture price (0.01 vs 0.02) with the first measured rows before any change; (4) price for a background video over 20 s is the existing source line, no change proposed. A new paid path needs its price, a test and a margin-report line (rule R358): the supplement, if approved, ships with them.

---

## 3. Feasibility and gaps

What the existing pipeline does (**R**/**M**): `person` mode (MediaPipe selfie segmenter, Apache-2.0, 256 px model, mask at most 720 px on the long side, mean IoU 0.974 on an invented clip), `key` mode for a green or blue screen (IoU 0.978, no model, `despill` filter on the colour), motion-adaptive smoothing (still pixels averaged with the last frame, up to 0.6 weight), 8 warm-up frames per chunk (join error under 2 % of the alpha range), R377 edge refine (choke 1 px, colour coverage in a 4 px zone, 0.9 px blur; bright-wall fringe 28 to 5 grey levels), R383 padding guard and content rectangle for branded clips, R374 builtin-ops models and fail-soft with refund, knob `cutout_person_enabled`, Experimental label (`experimental_cutouts`). Speed on the Mac 145 to 163 fps (1080x1920 and 1920x1080), about 23 s a video minute with the refine; **estimated** 70 s extra Lambda time a minute (4 GB, about USD 0.004), a 10 s chunk about 8 s longer (limit 600 s), layer +18.9 MB, total 154 MB of 250 (arm64). **Not measured on Lambda**: time, memory, cold start; x86 wheel.

Known artefacts (reproduced from the saved masks of the local test clip, stills kept PRIVATE): (a) a **blue blob by the shoulder/ear** where a lit LED wall is classed as person (the R383 guard drops flat padding, not a lit textured wall); (b) **hard rectangular edges** where the torso fills the source width and bottom (a tight head-and-shoulders clip): the cut-out is a rectangle with a face; (c) the source's **burned-in captions and name label** stay (double captions); (d) hair and glasses (model rounds hair into a dome; thin frames lost) untested on real footage; (e) the mask is upscaled 1.5x at 1080p and 3x at 4K: soft edge on the presenter at 4K; (f) the first frames of a chunk and fast hands: small ghosts for a few frames.

| Piece needed | State | Size | Needs |
|---|---|---|---|
| Matte at source fps, temporal smoothing, chunk warm-up | done (R344) | none | live Lambda timing (cents, needs the lead's cap) |
| Choke and feather | done (R377) | none | none |
| **Edge-touch fade** (fade the matte over 6 to 8 % of the width where it touches the SOURCE sides; bottom stays hard because the output frame cuts it) | missing | **quick** (numpy in `alpha_video`, about 1 day with tests) | none |
| **Despill for `person`** (blue or green tint on edge pixels; today only `key`) | missing | **quick** (estimate the wall tint from the corner patches or the band outside the mask, one numpy or ffmpeg `despill` step, 1 day) | none |
| **Mask quality gate** (per clip, deterministic: share of mask area outside the largest component, saturated-colour blobs outside the main body, side-touch share, mean alpha in the lower band, flicker of area between frames) deciding the layout class or the card fallback | missing | **quick to medium** (2 to 3 days; thresholds need 3 to 5 real clips, owner or licence-clean) | real test clips |
| Full colour decontamination (replace edge colours by interior colours, foreground estimation) | partly (R377 alters alpha only) | medium: a second small "clean foreground" video at working size used in the edge band, or Python-side compositing at about 2 to 3x the render time | new render code, performance proof |
| **Light wrap, rim light, contact shadow, content dim and desaturation** | missing | medium (ffmpeg graph: `alphaextract`, `gblur`, `blend`, `geq`; or numpy on the alpha at working size; the unverified filters of the Lambda ffmpeg 7.0.2, R326 note 1) | new render code; stills proof first (section 4) |
| **Presenter scale and position keyframing** (piecewise eased x, y, scale per chunk, layout swaps) | missing (`PanelAnim` is a breath, `panel_factor_expr` handles inserts) | medium (3 to 4 days) | new render code |
| **Cut-out over a full-frame content track** (a new route beside `recording_split.render_chunk`: raw frames for content, ffmpeg overlay of the alpha-merged presenter, overlays and captions) | missing; `segment_graph(matte=)` is the model | **medium-large** (6 to 8 days with tests) | new render code |
| **Text behind the person** | the matte is a layer mask in the same overlay order: title in the raw layer, presenter on top | **quick once the route exists** (2 days: layout, glyph-cover rule, mask gate) | none |
| Background dim or blur under the presenter | numpy or `gblur` on the content layer in a zone derived from the alpha | quick to medium (in the finish step above) | none |
| Content track, segmenter, limit profile | missing; building blocks exist (`segment_boards`, `cutaways.pick`, `own_media`, R427, R424, R425) | medium (5 to 6 days) | the director call's bigger caps (about USD 0.08 a video, E) |
| User video as the base layer | missing for recording-led; the clip placement rules exist (`vidup.placement_rule`) | medium (2 to 3 days inside the content track) | the attachment role field |
| Audio: polish, ducking, mute of the base video | polish and ducking done (R378, MUSIC.md); base video is muted by construction | quick | none |
| 4K | works; mask stays 720 working size (soft edge) | quick to decide | owner: ship 4K for this template or cap at 1080p (cost and softness) |
| A better matte model (hair, glasses) | not licence-clean in this repo (RVM GPL, MatAnyone non-commercial, RMBG CC BY-NC) | large | **owner decision** (licence, compute), **paid compute: none now** |
| Memory and quota on the render Lambdas | 4 GB HD function, 10 GB for 4K; the matte adds a second 720 px decode per chunk; concurrency unchanged | unknown | live timing on one QA render when the owner lifts the spend rule |

Hard rules, checked: no face is detected or followed (placement from the matte box, the source frame is never cropped, only translated and scaled); the user's footage plays whole at its own aspect except in the cut-out layout the person chose (the person is shown as the matte inside the whole frame); the watermark is a final layer and is untouched (`test_watermark_r408.py` stays green and is one of the pins); all text goes through `engine/text_fit.py`.

---

## 4. Prototype stills (local, USD 0)

Folder: `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/presenter_r433/` with `review/index.html` (mobile friendly, light and dark), `review/*.jpg` (20 stills, 2.2 MB, **stand-in only**: an invented faceless mannequin matte, procedural city, mountain and room pictures, library sketch strokes from the repo's own drawing packages), `private/` (PRIVATE composites of the third-party clip, never published), `tools/` (the scripts: `plib.py`, `layouts.py`, `make_review.py`, `make_private.py`; Python with numpy, cv2 and Pillow, about 40 s on the Mac).

What they show: layouts A (16:9, 9:16, 1:1, 4:5, mirrored), B (16:9, 9:16), C (16:9 neon board, 9:16 stack, 1:1 steps cards), D (9:16, 1:1), E (16:9, 9:16); the three Styles on layout A; the five-step edge and light ladder on a bright and a dark scene; the edge-touch fade; the background treatment; the R424 ladder under the layout; the safe zones of the four aspects with the presenter and head boxes. The real-clip composites (local only) confirmed three things: the cut-out of a tight head-and-shoulders clip is a rectangle with a face, the LED-wall blob is real, and the source's own captions double ours.
Limits of the stills: the stand-in is flat and the matte is ideal; real hair, motion, compression and real photographs will look worse in places; light wrap at 30 % is too strong on hair against bright content (use 20 to 25 %); the lower third on a busy picture needs the luminance rule and a scrim (R387 strap design) that the stills do not draw.

---

## 5. Phase 2 build plan

Order matters: pins first, then the render route with one layout, then content, then the rest. Every slice is merged only after its tests pass, behind the knob, with the calm pins green.

**Knobs** (`common/plans.py`, stage default in `backend/plans_feature.py` like `PLANS_VISUAL_STYLE_DEFAULT`, travel in the request's `ai` through `common/ai_knobs.py`): `presenter_layouts_on` (None = stage default **ON on QA, OFF on prod**; off: `layout: over` is accepted and means `split` or `auto`, the template is not listed, every plan and frame is what it was), `presenter_edge_fx_on` (default ON with the parent: shadow, wrap, rim, dim), `presenter_text_behind_on` (S4), `presenter_scenes_per_min` (0 = profile default 10, a cap for cost). Prod flip by the lead after 1 to 2 QA videos.

**Calm pins to record FIRST (before any code, S0):** (1) the recording-led plain and split renders: `test_split_flush_r418` pixel geometry and the tolerant stills, `test_recording_split_r337`, `test_split_layout_r354`, `test_split_segments_r354`; (2) `test_calm_golden_r341`, `test_calm_golden_text_scenes_r424`, `test_maps_calm_golden_r425`; (3) `test_watermark_r408` and the other watermark tests; (4) `test_matting_r344`, `test_matting_halo_r377`, `test_padding_r383`, `test_cutout_failsoft_r374`; (5) `test_no_face_r354`; (6) `test_templates_catalog_r387` and `test_templates_publish_r393`. New: a golden fixture `calm_golden_over_r433.json` recorded on the unchanged code for a plain recording and a split recording (hash of the chunks), and the knob-off byte-identity test of the timeline for every typed value.

| Slice | Content | Files (new = N) | Tests | Effort |
|---|---|---|---|---|
| S0 pins and knob | the pins above, knob plumbing, `layout: over` accepted (no effect with the knob off), capabilities value, price-token binding | `common/plans.py`, `backend/plans_feature.py`, `common/ai_knobs.py`, `common/edit_fields.py`, `common/edit_split.py`, `tests/calm_golden_over_r433` (N) | knob off byte-identical, 400 on bad value, token binds `layout=over` | 1.5 d |
| S1 render core, layout A, fallback card | `engine/presenter_over.py` (N: pure geometry, matte-box scale, regions per aspect), `engine/recording_over.py` (N: the route: raw content frames, alpha-merged presenter, edge finish, overlays, captions, chunk hash), reuse `matting.alpha_video`, `recording_split.matte_for`, `matte_over`, R426 `overlays` (strap, kicker), R424 backdrop for the first content, card fallback with the R374 refund | above plus `engine/recording_render.py` hook, `engine/matting.py` (edge-touch fade, despill) | pixel geometry in 4 aspects (as R418), presenter flush bottom, no crop of the source (translation and scale only), safe-zone proofs, only-adds diff, determinism, chunk join, caption and watermark untouched, no-face test | 7 d |
| S2 content track | `engine/over_scenes.py` (N: `segment_scenes`, source order, carry-over), `edit_director/cutaways.py` limit profile `presenter`, raised caps and chunked call, `edit_director/wire.py` (`layers.over`), own photos and background video placement (`own_media`, `vidup.placement_rule`), R427, R424, R425 hooks, the attachment `role` field (`sf_launcher`, `quote_api`) | as listed | boundaries on words (property tests), source order table, own media never cropped hard, `own_media_only`, no mid-word change, scenes per minute, price lines for sources, media invariant with the track | 6 d |
| S3 layouts C, D, E and transitions | keyframed region and scale (`PanelAnim` extension), layout schedule (`over_schedule.py` N: hook, emphasis, CTA, dwell, side alternation), C with `split_boards` and the R410 steps cards, D bust fade, E punch | `recording_split.py` helpers, `presenter_over.py` | schedule rules table, transitions pure function of time, reduced motion, 4 aspects | 5 d |
| S4 text behind the person | title in the raw layer, glyph-cover rule, mask gate, max 3 | `recording_over.py`, `overlays.py` title layout reuse | cover at most 30 %, determinism, fallback title | 2 d |
| S5 matte quality | gate (`matting.quality`), matte-touch classes choosing A / C / D / card, blue-blob guard (extend `padding.py` zone logic), light wrap and rim tuning from real clips | `engine/matting.py`, `engine/padding.py` | synthetic clips for each class (extend `scripts/matting_invented_clip.py`), thresholds from 3 to 5 licence-clean or owner clips | 4 d |
| S6 template and rollout | catalog entry `presenter_over` v1 (version bump 5), slots and roles, suggestion rule A6 and lexical keywords EN/ES, capabilities, prompt-guide entry, publish with `templates_publish.py`, web slot tile role (web 1 d; phones follow the catalog, role chip later) | `data/templates_catalog.json`, `common/template_suggest.py`, `docs/prompt_guide_content.json`, `frontend/src/lib/templates.ts`, `Templates.tsx` | catalog schema, suggestion vectors (+ ports for web, Android, iPhone), price vectors, expand/quote/Create parity | 4 d |
| S7 verification | local stills of the real renderer in 4 aspects, `--manual` evidence, then 1 to 2 real QA videos (own account, at most USD 1 each, only when the owner lifts the no-live-spend rule), margin line | evidence | stills, one 4-aspect set, one real video | 2 d |
| Total | | | | about 31 d (range 27 to 33); MVP S0 + S1 + S2 (photos and backdrops only) + S6 about 15 d |

Reuse map: **R426** overlays (strap, kicker, chapter plate, glass panel, title layout), Style resolution and planner line; **R424** backdrop ladder (the no-media case and the dim layer), `media_invariant` check and repair merge; **R425** map scene and locator inset (with `locator_rect` avoiding the strap); **R427** sourcing waterfall for pictures; R410 steps cards and R412/R414 text fit for every string; R418 geometry (flush anchoring), R354 whole-frame panel rules; R378 voice polish; R411 template conventions; R387 suggestion and catalog machinery.

Risks: (1) real hair and glasses on real clips (no licence-clean clip in the repo; ask the owner for 3 to 5 clips of himself, kept outside the repo); (2) the LED-wall blob and tight-crop clips need the quality gate to fall back honestly, a visible limit to say in the template card; (3) filters unverified on the Lambda ffmpeg 7.0.2 (R326 note 1) and the ffmpeg graph's size (a second 1080p input per chunk: memory and time unmeasured, 4 GB HD function is the one to prove); (4) the director call at 10 scenes a minute is a different load than 2 (token ceiling, quality of 30 items, chunking); (5) own-photo Ken Burns without a face finder is restricted to 4 to 6 %, which can look static on long scenes: accept it; (6) price: the no-cut-out cost case (section 2.7); (7) a `layout: over` value touches the typed-field validators on web, Android and iPhone only through the catalog and `capabilities` (no app release needed), but the slot role UI does need one web change and later two phone changes; (8) Social pop captions are an open R426 follow-up (`scenes/captions.py`).

---

## 6. Open owner questions

1. Is the layout set A to E right, and is B (text behind the person) wanted in Editorial at all (one at the start) or only in Social and Documentary?
2. Cut-out Experimental label stays? And when the mask gate says "too risky", fall back silently to the rounded whole-video card (proposed) or ask the person?
3. A "pictures behind you" supplement line (section 2.7) so the template keeps the margin with the cut-out off, and the cut-out price for this layout (1 credit a minute today).
4. Background video: muted always (proposed) or with a "keep its sound at 10 %" choice; may it play from its start only (proposed), or should the person pick the start?
5. Presenter side: automatic alternation (proposed) or a fixed side with a "Change this" row; any wish for the left side as default in LTR?
6. 4K for this template (the mask stays 720 px, soft edge) or cap at 1080p?
7. Real test clips: 3 to 5 clips of the owner (hair, glasses, tight frame, a wall with a screen), kept outside the repo, to set the gate thresholds and tune the light wrap.
8. When the owner lifts "no live spend": one live Lambda timing of `person` on an arm64 render function (a few cents) and one or two real QA videos of this template.
9. A better matting model (licence-clean) is a separate research item: wanted now or after the first ship?

## 7. Verification record and spend

Spend: **USD 0**. Verification: local stills built and inspected (`--manual` evidence `presenter-spec`, label `presenter-over-stills`), no test of repo code was needed (no code changed); the repo's own tests were not run (no code change; the Mac was busy, load about 8 to 9). No real-person image is in the repo, in this document or in the review folder.
