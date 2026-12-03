# R423: visual quality for NO-UPLOAD videos (audit, benchmark, style system, maps, sound effects, slice plan)

Owner, 3 Dec 2026 ("we are going live soon, focus on product quality"): sketchboard videos, videos from the person's own photos and videos from their own recording are good. WHERE WE ARE WEAK: one typed request, nothing uploaded, the system provides the media ("there is where we should be much better", "visuals above all, we are very, very far"). Research and proposal only.
Spend: USD 0 live (no model, speech, image or render-service call, no video made on QA or prod; AWS read-only; local rendering and web research only). No engine file was changed: this task adds this document, the review images and the research scripts only.
Related: `docs/MEDIA_SOURCING_FALLBACK_R422.md` (media SOURCING, fallbacks, photo density: not repeated here; this document owns the VISUAL LANGUAGE and uses R422's "real backdrop under every title-like scene" as slice 1), `docs/DYNAMIC_MOTION_BUILD_R341.md`, `docs/DYNAMIC_MODE_TRENDS_R341.md`, `docs/MOTION_DEPTH_RESEARCH_R330.md`, `docs/MUSIC.md`, `docs/MAPS.md`, `docs/BACKGROUNDS_ANIMATED.md`, `docs/DECK_FIDELITY_R395.md`.
Review images (not in git except the two boards): `docs/visual_quality_r423/before_after_16x9.png`, `docs/visual_quality_r423/before_after_9x16.png`; contact sheets of today's look in the scratchpad `visual_quality_r423/before_169/before_sheet_16x9.png`, `before_916/before_sheet_9x16.png`, mock-ups `after/`. Scripts: `backend/scripts/r423_visual/` (audit, renderers, place-noun count).

## 0. The short answer

1. **The weakness is measurable.** In the 17 saved QA plans of no-upload "real pictures" videos (v3, 330 scenes, 45.7 minutes): **74 % of scenes carry no real picture** (53 % text cards, 12 % diagrams/timelines/flows, 5 % charts, 4 % maps), only **26 % show a photo or a clip**, a scene lasts **8.3 s on average with one static composition** (7.2 cuts a minute: TV-news pace, a third of an explainer's), and a plan can run **18 non-picture scenes in a row**. Every one of those scenes is a white card or centred text on the same abstract wallpaper (section 1.3).
2. **The fix is a visual language, not more scene types.** We already have 43 scene types, a map engine on public-domain Natural Earth, an animated background and a dynamic motion kit. What is missing is (a) a real picture UNDER every text-like scene, (b) an overlay vocabulary (kicker, lower third, glass panel, locator inset) so text sits ON media instead of replacing it, (c) maps used for the third of beats that name a place, (d) more than one shot per scene, (e) a small set of coherent "looks" the planner and the person can choose, (f) a few real, meaningful sound effects.
3. **Style system** (section 3): one typed `visual_style` field (Editorial / Documentary / Social; Dynamic stays as the existing `motion_style`) plus the existing `motion_style` shown as "Animations: Calm / Rich". Defaults chosen by content type and platform, always changeable, price-neutral, calm and legacy pinned byte-identical like R341.
4. **Slice 1 (3 to 4 days, highest impact for no-upload videos):** a dimmed, blurred real picture under every title, stat, kinetic, quote, definition and counter scene, overlay-style kicker and header typography, and the first `visual_style` field. Mock frames: `docs/visual_quality_r423/before_after_*.png`.
5. **Sound effects** (section 6): build a library of about 150 effects from CC0 recordings (Kenney, Freesound CC0) for the dry sounds and **Stable Audio 3 Small SFX** (Stability Community License: free commercial use under USD 1M revenue, registration required) for whooshes, risers, hits and ambience. Cash cost USD 0 to 5 (a one-off EC2 g5.xlarge is about USD 1.12 an hour; the Mac can do a handful of clips). The real cost is listening and curation (about 2 to 3 days). No other open model is commercially usable. Nothing was generated here.

## 1. PART 1: audit of what we have

### 1.1 The scene catalogue (read from the registry, `engine/scenes/`)

43 scene types: 10 built-in (`scenes/text_scenes.py`, `viz_scenes.py`) and 33 registered elements (`scenes/elements/*`, found automatically; `load_all()` reports none failed). The v3 planner is shown only the menu line of each (`v3/prompts/menu.py`); props come later from the element's `doc`.

| Family | Type | What it looks like today | When the planner picks it (menu text and rules) |
|---|---|---|---|
| Plain | `title` | centred bold heading, accent underline, grey subtitle, on the background | "a card with heading and subtitle; chapter opener or section break". Plain types are "the default" |
| Plain | `bullets` | 2-5 points; 5 sub-styles (rail with numbered discs, spotlight, icons, cards, keywords) | "2-5 short points". 42 of 330 scenes (the most common type) |
| Plain | `stat` | one giant number (or % ring) with a label | "one striking number". 38 scenes |
| Plain | `quote` | big quote mark, text, author | "a real, well-known quote" |
| Plain | `diagram`, `timeline`, `chart` | nodes and arrows; dated events on a line; bars or line | "prefer a diagram, chart or timeline to bullets" |
| Plain media | `image` | full-bleed photo, 14 % Ken Burns, bottom scrim, optional one big `word`, credit line | "one real photograph of a named place, object or person-type" |
| Plain media | `gallery` | 2-6 photos crossfading in one scene | "narration that names or compares several places or moments" (9 of 330 scenes) |
| Plain media | `clip` | full-bleed stock footage | "stock footage of generic things that move, narration under about 35 words" |
| Text | `kinetic_text`, `counter`, `definition` | one sentence word by word (max 3 per video); count-up number; term card | `kinetic_text` thesis or punchline; `counter` one figure |
| Lists | `checklist`, `ranking`, `table` | ticked rows; countdown with #1 emphasised; grid | requirements; top-N; specs |
| Compare | `versus`, `matrix` | two columns row by row; 2x2 map of options | two things on the same points |
| Data | `pie`, `stacked`, `area`, `bar_race`, `scale_compare`, `scatter`, `pictogram` | each draws on with the voice | "real numbers from the grounding notes only" |
| Process | `steps`, `flowchart`, `sequence`, `funnel` | cards with chevrons; auto-laid-out nodes; lifelines; narrowing stages | procedure, decisions, who-sends-what |
| Maps | `map` | Natural Earth map on a rounded card; 5 modes (focus, regions, points, route, arcs); camera eases in; max 3 per video, min 3 s | "named places, a route, a spread or connections". Not offered in short-form (under about a minute) videos |
| Media | `icons`, `annotated_image` | glass cards with a Lucide icon or illustration; real photo with numbered pins (max 3) | features with an obvious symbol |
| People | `headline`, `dialogue` | news-headline cards; chat bubbles | only grounded headlines; two or three real voices |
| Code | `code`, `equation` | typed-on editor; typeset steps | code and maths topics only |
| Own media only | `photo_frame`, `photo_collage`, `chapter_card` | framed photo, collage, chapter opener over a blurred photo | person's own photos only (so never in a no-upload video) |
| Special looks | `whiteboard`, `presenter`, `vector_scene`, `slide` | board, cartoon, deck | only by the look or deck policy |

Layers around the scenes: a moving procedural or pre-rendered background (`background.py`, `bg_animated.py`, `bg_loops.py`, flag-controlled, on in QA), karaoke captions, a 0.4 s crossfade between scenes, six non-tonal synthesised sound effects (`audio.py` `_BANK_BUILDERS`: whoosh, click, impact, shutter, typing, swipe), procedural or catalogue music, and the `motion_style=dynamic` kit (beat grid, punch-ins, whip/zoom/glitch, sticker stacks, pop captions, grain; opt-in only). Two things the engine does NOT have: **a lower third** (the word appears only in the recording-led and photo-frame code) and **any text-over-media vocabulary for stock pictures** besides the single `word` and a bottom scrim.

### 1.2 What decides what the viewer gets (planner facts that matter)

* The menu says the plain types are the default and "a specialised type ... at most about one beat in four"; "photographs are for named people, places and things", clips for atmosphere, "charts, diagrams and text for numbers and ideas". A request grounded on Wikipedia text therefore produces mostly stat, timeline, definition and bullets (R422 1.2 found the same).
* `SHORT_FORM_SIMPLE` (under about a minute, no own photos) removes every map, timeline, diagram, chart, table from the menu.
* `max_images_per_minute` is a ceiling (default 10), never a target.
* `map`: `max_per_video=3`; the v3 prompt line is one clause ("named places, a route, a spread or connections"); skills `travel-places`, `history-story`, `news-explainer` mention a map once.

### 1.3 Numbers from saved QA plans (read-only, `aws` profile `qa`, eu-west-1; numbers only)

121 `plan_r*.json` since 29 Nov were read; the cohort is planner v3 + no own photos or clips + look applied `real` or `mix` (the case the owner calls weak): **17 plans, 330 scenes, 45.7 minutes, 4 aspect mixes, all with an animated background**. (Whiteboard, cartoon, recording and deck plans are excluded: they are the good or different cases.) Script: `backend/scripts/r423_visual/audit_plans.py`.

| Measure | Value |
|---|---|
| Scenes with real media (`image`, `clip`, `gallery`) | **86 of 330 = 26.1 %** (25.3 % of time) |
| Text cards (title, bullets, stat, quote, definition, kinetic, counter, steps, checklist, versus, icons, table, ranking) | **174 = 52.7 %** (52.6 % of time) |
| Diagram / timeline / flow | 40 = 12.1 % |
| Charts (pie, area, chart ...) | 16 = 4.8 % |
| Maps | **14 = 4.2 %**; 8 of 17 plans had at least one |
| Top scene types | image 42, bullets 42, stat 38, clip 35, diagram 21, kinetic 19, definition 16, timeline 15, map 14, quote 13 |
| Plain `title` scenes | 11 = 3.3 % (titles are not the main problem: text-like scenes in general are) |
| `gallery` | 9 = 2.7 % |
| Scene length (= one narration chunk) | mean 8.3 s, median 8.5 s, p10 5.5 s, p90 10.8 s, max 13.9 s: **7.2 cuts a minute** |
| Longest run of non-picture scenes in one plan | 18, 15, 14, 13, 10 ... (mean run 3.4) |
| Backgrounds | 17/17 have an animated one; 11 of 17 use the `paper` theme (light gradient), 9 the "gas-brand-light" loop |
| Place nouns (heuristic, English plans, 237 beats, names the Natural Earth data resolves offline: countries, areas, populated places; some false positives such as "San") | **80 beats (34 %) name a place; only 8 of them (10 %) got a map**; 16 got an image, 9 a stat, 9 a timeline |

Reading: the pace is a TV-news pace (benchmark table below: about 7 to 8 cuts a minute) but the pictures are missing in three quarters of it, and each scene is ONE static composition for 8 seconds. An explainer cuts every 2 to 3 s (cited below).

### 1.4 Honest review of the stills (16:9 and 9:16, real renderer, QA settings: theme paper, animated bokeh background, props taken from the saved India plan)

Renderer: `engine.renderer.Renderer._draw_spec`, 720p, `BG_ANIMATED=1`; content is text only from saved plans, the photo is a procedural stand-in (no stock, no live call). Sheets: scratchpad `before_169/before_sheet_16x9.png`, `before_916/before_sheet_9x16.png`; side by side with the proposal in `docs/visual_quality_r423/before_after_16x9.png` and `before_after_9x16.png`.

* **Title, stat, kinetic text, counter**: legible, well set, but a centred headline on a pink bokeh wallpaper reads as a slide, not as video. The accent underline and the grey subtitle are the only hierarchy. In 9:16 the block sits in the middle with about half the frame empty above and below.
* **Bullets, checklist, steps, ranking, icons, versus, definition**: clean, but all of them are white cards or soft rows on the same wallpaper; six different scenes look like one template. Nothing links them to the picture the voice describes. In 9:16 the content occupies about the middle 45 % of the height.
* **Timeline**: three small tags on a thin line, lots of empty space; in 16:9 the tags are small (caption-sized) for a headline-level idea.
* **Map**: the strongest asset and the worst presented. It is a framed card with beige padding; the camera starts at world scale, so a "land neighbours of India" map shows half of Asia; the subject country (India) is not outlined or tinted when it is not in the list; labels collide ("PakistanBhutanChina", "Nepal/Myanmar"); the `points` map with a Wikidata-only place cannot resolve offline in my local render (it needs the beat-stage lookup), which also shows how a map silently turns into a title card when `prepare` fails. In 9:16 the map card is about a third of the frame height. No coastline detail, rivers, relief or any context.
* **Image**: full-bleed with a bottom scrim: the one scene that looks like video. But it is bare: no kicker, no place name, no lower third, nothing that says why it is on screen. The single `word` over it is optional.
* **Repetition and rhythm**: one wallpaper, one card style, one entrance motion (fade and a 36 px settle, deliberately calm, `headline_motion.py`) for every text scene; the same cut every 8 s.
* **Transitions**: one 0.4 s crossfade in calm mode for everything; the dynamic mode has whip/zoom/glitch but is opt-in only.

### 1.5 Top 10 visual weaknesses, ranked by how much each costs the viewer's impression

1. **74 % of scenes have no real picture** (text, diagram, chart, map); the media share is one scene in four.
2. **Text-like scenes replace the picture instead of sitting on it**: title, stat, quote, definition, kinetic and counter scenes are centred text on an abstract wallpaper (R422's owner screenshot, generalised).
3. **No overlay vocabulary**: no lower third, no kicker or chapter header, no place label, no glass panel, no locator inset; media scenes are bare.
4. **Maps are rare and under-designed**: 4 % of scenes; 34 % of beats name a place but 10 % of those get a map; none in short-form; world-scale framing, colliding labels, subject not outlined, beige card, no coast or rivers.
5. **One static composition per scene for 8 s**: 7.2 cuts a minute and no sub-shots; only 2.7 % of scenes are galleries.
6. **List, step, ranking, versus and icon scenes all look like the same white card**; they never overlay the media that explains them.
7. **Repetition**: bullets and stats lead the mix; runs of up to 18 non-picture scenes in a row; one entrance motion everywhere.
8. **Portrait frames waste space**: content in about 45 % of the 9:16 height, text and maps small.
9. **Transitions and motion are one size**: a crossfade for everything in calm; dynamic mode (whip, zoom, glitch, flash) is too strong for formal topics and is not selectable by content.
10. **Silence where there should be meaning**: six synthesised non-tonal effects exist, no real recordings, no ambience, no event-driven cues for maps, counters or chapter titles (section 6).

## 2. PART 2: benchmark rules (what a premium short looks like)

Sources fetched by this task's research pass (about 30 pages; F = number read on a fetched page, F-3P = third-party blog, D = derived arithmetic, PK = professional knowledge, NOT fetched). Where no source existed it says so: no fetched source gave measured shot lengths for Vox, Kurzgesagt, Johnny Harris or TikTok, none gave per-word caption stagger, and no platform publishes organic safe zones as readable text. Treat PK and F-3P rows as starting values to tune on stills.

**Safe areas and legibility**
* 16:9: graphics safe 5 % per edge, action safe 3.5 % (1920x1080: 96 px by 54 px graphics safe; 67 px horizontal action safe). F: EBU R95 https://tech.ebu.ch/docs/r/r095.pdf
* 9:16 (1080x1920): keep text out of top 210 px, bottom 320 px, left 60 px, right 120 px (union of TikTok 108/320/60/120, Reels 210/310/-/84, Shorts 120/300/-/96); universal box about 900x1400 centred. F-3P: https://adaptlypost.com/blog/social-media-safe-zones-2026-complete-guide ; conservative alternative top 15 %, sides 10-15 %, bottom 25-35 %: https://reap.video/blog/short-form-video-safe-zones
* Contrast at least 4.5:1 (3:1 for large text) against the worst pixels behind the text. F: https://www.w3.org/WAI/WCAG21/Understanding/contrast-minimum.html, https://www.nngroup.com/articles/text-over-images/ (a real case needed black raised from 30 % to 50 % for white text over bright photos).
* Scrims: dark scrim 20-40 %; gradient from 10-20 % up to 60 % at the dark end, fading to 0; protect the text area only. F: https://m1.material.io/style/imagery.html . Glass panel (PK): blur 2-3 % of frame width, 30-45 % dark tint, 1 px 15 %-white stroke.
* Text placement: quietest area of the frame, off faces, mouths and eyes. F: https://blog.frame.io/2017/12/04/create-lower-thirds-titles-that-dont-suck/

**Titles, lower thirds, chapter cards**
* A published lower-third spec: bar 16.7 % of frame height (120 px at 720p), black 80 %, 5 % above the bottom, text inset 5 % of width. F: https://www.unomaha.edu/office-of-strategic-marketing-and-communications/online-brand-guide/photography-and-videography/lower-third-id-graphics.php
* Hold "long enough to read every word twice" (Frame.io); implementable: hold = max(3 s, 2 x words / 3 words per second), cap 6-7 s (D/PK). In 300-500 ms, out 200-300 ms, text enters 2-4 frames after the plate (PK; Vox offset "a few frames" F: https://www.premiumbeat.com/blog/replicating-vox-motion-graphic/).
* Overlay text at least 4 % of frame height in 16:9 and 2.5 % in 9:16, titles 6-9 % (PK). Chapter cards 1.5-2.5 s, at most 6 words (PK). Entry delay after a cut 6-10 frames (PK).

**Kinetic type and reading speed**
* Subtitles: at most 42 characters a line, 2 lines, 20 characters a second (adults), 17 (children); minimum event 5/6 s, maximum 7 s. F: https://partnerhelp.netflixstudios.com/hc/en-us/articles/217350977-English-Timed-Text-Style-Guide
* Reading ceiling 160-180 words a minute pre-recorded (Ofcom, F: https://www.ofcom.org.uk/siteassets/resources/documents/consultations/category-2-6-weeks/178126-review-of-access-services-code/associated-documents/provision-of-tv-access-services-guideline.pdf); TikTok's own text guidance "5-10 words per second" is an upper bound for flash text (F: https://ads.tiktok.com/help/article/creative-best-practices?lang=en).
* Word-by-word captions 1-4 words a group, pop 90 to 100 % in 80-120 ms (PK). Title word reveal 40-80 ms stagger, whole title within 800 ms (PK). Note: our headline motion is deliberately ONE calm motion, never word by word (R190); keep that for Editorial.

**Maps**
* Camera path: van Wijk zoom-pan curve, factor 1.42 (user-study average), Mapbox example 1.2. F: https://docs.mapbox.com/mapbox-gl-js/api/properties/
* Johnny Harris style: start wide, arrive at the target about 7 s in, hold about 4 s per stop; keyframe lat, lon, zoom, bearing, pitch. F-3P: https://rosetta.to/u/johnnyharris/how-i-make-my-maps ; basemap stripped of roads, most labels and settlements, recoloured; country shapes from Natural Earth; highlight a solid accent over the country faded during zooms; labels anchored to coordinates and only those the narration names (PK: 3-5 labels a shot, after the camera settles).
* Route draw: progress = (t - t0) / duration with a leading-edge point; Mapbox's demo draws in 3 s. F: https://www.mapbox.com/blog/building-cinematic-route-animations-with-mapboxgl
* Pin drop 250-350 ms with 10-15 % overshoot; region fill 300-500 ms; a map shot is 5-9 s (PK). Of 50 UK publisher TikTok data shorts, 33 had a visualisation and 4 were choropleth maps. F: https://onlinejournalismblog.com/2026/08/10/how-data-journalism-is-done-on-tiktok-six-key-takeaways-from-watching-50-videos/

**Charts, counters, lists**
* Count-up 2 s easeOutExpo, thousands separators, 0 decimals. F: https://github.com/inorganik/countUp.js . Label series directly, unit in the label, never rotate labels, two text sizes, 12.8k / 20m, state the takeaway in the title. F: https://www.datawrapper.de/blog/text-in-data-visualizations/ . One chart type per short (8 of 33 used more than one).
* Lists: UI stagger 20 ms an item within 500 ms (Carbon, Material). For video (PK): reveal on the spoken cue, else 80-150 ms; 3-5 items, at most 6 words each; hold = last item's words / 3 per second + 0.5 s; one reveal direction. Cards when no B-roll supports the point or 3+ items; overlay panel for 1-2 short facts over relevant footage (PK).

**Transitions and motion**
* Default is a hard cut; use a transition when it signals time, tone, place or emphasis. Dissolve 8-12 frames at 24 fps (0.3-0.5 s); fade to black only at section ends; whip, push and zoom need motion in both shots with matching direction, cut at peak blur; J-cut 6-15 frames. F: https://cursa.app/en/page/transitions-and-continuity-when-to-cut-when-to-transition
* Durations: 100-500 ms for overlays, enter about 300 ms, exit 200-250 ms; Material 3 tokens 50-1000 ms; enter easing cubic-bezier(0.05, 0.7, 0.1, 1) or (0, 0, 0.2, 1), exit (0.3, 0, 0.8, 0.15), never linear; overshoot at most 10 %; scale UI durations by 1.3-1.5 for full-frame video elements. F: https://www.nngroup.com/articles/animation-duration/ , https://m1.material.io/motion/duration-easing.html , https://github.com/material-components/material-components-android/blob/master/docs/theming/Motion.md

**Pacing (cuts a minute)**

| Genre | Shot length | Cuts a minute | Source |
|---|---|---|---|
| Feature documentary | roughly 11 s | about 5-6 | F/D https://stephenfollows.com/p/many-shots-average-movie |
| TV news bulletin | median 5.0 s (quartiles 3.1/9.1); voice-over montage 2.0-3.9 s | about 7-8 | F https://ijoc.org/index.php/ijoc/article/download/1646/1151 |
| Vox-style explainer | 2-3 s a visual beat (5-8 spoken words); 51 beats in a 2-minute example | 20-30 | F-3P https://kapwing.com/resources/how-to-make-informational-videos-like-vox |
| Long-form YouTube | change every 10-20 s early, 25-40 s later | 1.5-6 | F-3P https://air.io/en/youtube-hacks/advanced-retention-editing-cutting-patterns-that-keep-viewers-past-minute-8 |
| TikTok, Reels, Shorts | no measured figure found; PK 1.5-3 s | 20-40 (PK) | 5+ scenes in a 21-34 s ad, hook within 3 s, text before 7 s (F, TikTok creative guide above) |
| Kurzgesagt-style | PK 4-8 s with continuous internal motion | 8-15 (PK) | not sourced |
| Our no-upload videos today | 8.3 s, static | **7.2** | section 1.3 |

Text-only cards: no source measured their frequency; rule of thumb (PK): at most one per 20-30 s, each 1.5-3 s. Ours: one every 10 s on average (text and card scenes 52.7 % of 8.3 s scenes).

## 3. PART 3: design system proposal

### 3.1 Principles (all implementable with what we have)

1. **Text sits ON media.** Every text-like scene gets a real backdrop picture (dimmed and blurred, or a quiet clip frame). A flat wallpaper is the last fallback, never the default.
2. **One composition rule per look**: where the title block sits, where the lower third sits, which side a panel takes, all derived from the frame's safe box (16:9 action-safe 3.5 %, 9:16 text box 60 / 210 / 120 / 320 px at 1080x1920) and the caption band.
3. **A scene is not a shot.** A scene of 8 s is two to three sub-shots on the same topic (different photos, a push-in then a drift), cut on a rhythm the look defines.
4. **Event-driven motion and sound**: things appear when the voice names them (the engine already has `cues`/`anchors`), with the look's easing and stagger.
5. **Every style is a bundle of numbers in one table** (`engine/visual_style.py`, pure data, like `dynamic_kit`), so the planner, the editor and tests read the same values, and a new style is data, not code.

### 3.2 The four looks

Settings (section 3.3): a `Style` row with three presets, plus the existing `Animations` row. `Dynamic` is not a fourth preset: it is `motion_style=dynamic` (the R341 kit) and is what `Animations: Rich` means in Social.

| | **Editorial** (formal, calm) | **Documentary** | **Social** (fast) | Dynamic (existing, R341) |
|---|---|---|---|---|
| For | news, finance, health, business, history, deck-like explainers, LinkedIn/X/YouTube | travel, nature, science, history story, biography, YouTube | humour, listicles, motivation, kids, TikTok/Reels/Shorts | any look, chosen as Animations: Rich |
| Typography | Inter semibold titles plus **Playfair Display** (shipped, `assets/fonts`) for headlines and quotes; left-aligned; sentence case; kicker in small caps; max 2 title lines | Inter bold titles, regular subtitles, large kicker, wide tracking; left-aligned bottom-third | Inter bold, uppercase keyword accents, 1-3 word pops, outline | pop captions, sticker labels |
| Title / header | **overlay**: kicker + title + thin rule over a dimmed picture, bottom-left; chapter header as a half-width plate | **overlay**: full-bleed picture, title bottom-left on a gradient scrim; chapter card 1.5-2 s over the next scene's picture | **overlay + sticker**: big centred word(s), highlight chip, may punch-in | white sticker label |
| Lists, flows, steps | **glass panel** at the side (max 5 items) over a blurred backdrop; staggered at the spoken cue; timeline as a ruled strip over the picture | glass panel or lower-third list for 1-2 facts, **card** for 3+ items; numbered discs | stacked pills popping one per beat, big numbers | stack / grid layouts |
| Maps | **map scene** full-bleed, light muted basemap, subject outlined, route draw, 3-5 labels after the camera settles | **map scene** with fly-over camera (van Wijk), dark satellite-like basemap, plus a **locator inset** (small globe or country outline) over place photos | map as a 2-3 s punchy insert, big label, pin drop with overshoot | whip into map |
| Motion language | one calm entrance (existing headline motion), slow 3-5 % push on pictures, dissolves; no overshoot | slow push or drift on every picture (8-12 %), parallax between backdrop and panel, soft stagger 100-150 ms, overshoot at most 4 % | beat-snapped cuts, 8 % punch-ins, spring overshoot 10 %, count-ups 1.2 s | R341: flash, whip, zoom, glitch, grain |
| Transitions | hard cut (default), 0.4 s dissolve at chapter changes, fade at the end | cut + dissolve; whip only into a map or a clip; J-cut audio lead 0.2 s | hard cut, whip, zoom-through | R341 table |
| Sound palette | music bed only; soft paper and UI taps for list and counter cues; no whooshes except chapter hit | ambience bed (sea, wind, room), soft whoosh on chapter changes and map moves, shutter on photos, riser plus hit on chapter titles | pops, taps, whooshes on cuts; typing on text | transition whoosh (R341 decision 4 open) |
| Density (media per minute) | 4-6 pictures, shot 5-8 s, 1 text-only card per 30 s | 6-10 pictures and clips, sub-shots 4-6 s, no text-only card without a backdrop | 12-20 shots, 2-3 s each | grid by beats |
| Cuts a minute | 8-12 | 10-15 | 20-30 | 20-30 |
| Backdrop under text | dimmed photo (45 % dark, blur 6) or the animated background if no picture | dimmed photo or clip frame (30 % dark, blur 3) | photo with colour wash | blurred copy of the photo |
| Palette | Editorial: ink on paper or midnight plus one accent | per topic accent from the picture | saturated accent + white outline | R341 |

Numbers are starting values from section 2 (scrims 20-40 %, glass blur 2-3 % of width, 4 % minimum body text in 16:9, entry 300-500 ms, hold = max(3 s, words/3 x 2)); they are tuned on golden stills, not on taste alone.

### 3.3 Settings and defaults (typed, price-neutral)

* New typed top-level request field `visual_style`: `editorial | documentary | social` (omitted = today's look, byte-identical). Validated in `sf_launcher.validate_options` and bound into the quote's price-token fields key exactly like `motion=dynamic` (no credit change: no paid call; the only paid addition, R422 backdrop sourcing, is part of R422's cost line of +1 to +3 US cents).
* Existing `motion_style` (`calm | dynamic`, `reduced_motion` forces calm, knob `motion_dynamic_enabled`) is shown to the person as **Animations: Calm / Rich**. Rich in Editorial and Documentary means the style's own rich profile (push, parallax, stagger, no flash and no glitch); Rich in Social means the R341 dynamic kit. One knob family, no second animation switch (R341 already said "do not make two").
* UI: the existing settings sheet (web `SettingsSheet.tsx`, Android and iOS rows): one `Style` row with 3 chips (Editorial, Documentary, Social) and "Auto"; the `Animations` row; `capabilities.visual_style = {param, available, default, options:[{id,label,note}]}`. "Auto" (the default) means the planner chooses.
* **Defaults by content type** (from the 28 skills in `engine/skills/*.md`, code table, no model): news-explainer, finance-business, health-wellbeing, biography-profile, comparison-versus, deck-explainer, recap-summary, product-marketing -> Editorial; travel-places, science-wonder, history-story, mystery-true-crime, explainer-education, photo-memories, outstanding-video -> Documentary; funny-light, listicle-ranking, inspiration-motivation, kids-family, tutorial-howto -> Documentary or Social by platform. **By platform**: shorts, tiktok, reels -> Social with Animations Rich; linkedin, x -> Editorial; youtube and other -> by content type. A person's choice always wins; reduced motion always forces calm.
* The planner receives the style in its Case (like `look`): it changes which scene types are offered and how often (Social: no table/matrix; Documentary: map and gallery boosted), never the content rules.

### 3.4 Overlay or card? The decision rule (code, deterministic)

| Content | Over media (overlay) | Standalone card |
|---|---|---|
| Title, chapter header, kicker | always over the backdrop picture; card only as the last fallback | opening card of Editorial decks with no media |
| Stat, counter, kinetic, quote, definition | over a dimmed backdrop; the number is the hero | never a flat wallpaper unless no picture exists and the animated background is used |
| 1-2 short facts (label, place name, date) | lower third or caption chip on the picture | no |
| 3-5 items | glass panel over a blurred backdrop | cards if the topic has no usable picture |
| 6+ items, tables, matrices, flow charts, equations, code | no (readability) | card on a calm background, with the topic picture blurred behind at 85 % dark if available |
| Map | full-bleed scene; or a **locator inset** (circle or rounded rectangle, 22 % of the short side) over a photo of a place | no more beige card |

### 3.5 The animation grammar (per look, deterministic, golden-testable)

* Entrances: `enter(lt)` already exists (opacity smoothstep + 36 px settle); add `enter_panel` (slide 24 px + blur-in over 0.35 s), `enter_chip` (spring, Social only). All pure functions of scene time, so chunk-parallel renders stay identical.
* Pictures: `kenburns(look, lt, dur)`: Editorial 3-5 %, Documentary 8-12 % plus 2 % backdrop parallax, Social 8 % punch per cut.
* Sub-shots: `shots_for(scene, look)`: cut an 8 s scene into 2-3 shots at 3-4 s using the beat's extra candidates (R422 keeps several), with the transition table of the look.
* Reveal timing: unchanged anchors (words that name the item); fallback stagger by look (Editorial 150 ms, Documentary 120 ms, Social 80 ms).
* Safety: flashes only in Social and Dynamic, never above 3 per second (R341 rule); reduced-motion forces the calm profile.

### 3.6 Maps: how to use them much more (the asset is there)

What we ship (`backend/lambdas/engine/assets/geo/`, 2.3 MB, built by `scripts/build_geo.py`): Natural Earth countries at 1:110m and 1:50m, 1:50m land, 1:10m first-level areas (states, provinces), 7,342 populated places, all **public domain** (naturalearthdata.com says no permission or attribution is needed; we credit it anyway), drawn **offline** in numpy and Pillow (equal-earth, orthographic, Albers, Mercator by extent), names resolved offline first and by Wikidata only for landmarks and small towns at the beat stage. So a map for ANY place noun the data knows costs no network and no money; a place it does not know falls back through Wikidata (one cheap GET) or becomes a title card.

Plan (slices S3 and S3b):

1. **Planner rules.** (a) Offer `map` in short-form too (a 1-2 s locator insert allowed, `min_seconds` 2.0 for the inset mode); (b) raise `max_per_video` from 3 to 5 (long) / 2 (short); (c) a deterministic **place-noun pass** after the beat sheet, no model: for each beat with no map whose narration names a resolvable country, area or city (the resolver already exists, `_resolve.resolve_offline`) and whose scene is a text-like scene or an image of that place, add a **locator inset** to that scene (cheap, no new scene) or, when the narration is about where something is, a full `map` scene; at most one inset per 25 s. In the audited sample this would fire on about a third of the beats (80 of 237) but the cap and the spacing limit it to roughly one in ten to one in six.
2. **Presentation.** Full-bleed map (no beige card): muted basemap per style (light paper for Editorial, dark satellite-like for Documentary), **subject country outlined and filled at 35 % accent even when it is not in the regions list**, neighbours soft, coastline at 1:50m, optional rivers and lakes (Natural Earth 1:50m rivers and lakes, public domain, about 1-2 MB more), graticule fading out; camera = van Wijk zoom-pan from world to target over 1.5-2.5 s with settle hold; labels only for what the voice names, placed after the camera settles, with the existing collision pass plus a minimum separation (fixes "PakistanBhutanChina"); pin drop with 10-15 % overshoot; route line with a moving head and a halo; title as kicker plus lower-third caption in the safe box; in 9:16 the map fills the box above the caption band.
3. **Locator inset** (new small element, `map_inset`): circle or rounded square, 22 % of the short side, bottom-right of the safe box above the caption band: globe orthographic centred on the place with the country filled and a pin. Overlays image, clip, stat and kinetic scenes with a backdrop. Pure function of the place, cached per place.
4. **Smoke test before slice 3** (cheap): render the 9 `maps.SAMPLES` plus 20 invented place lists in 16:9 and 9:16 with stills, assert no label overlaps and that the subject is inside the safe box.
5. Not now: city-street maps (OSM, ODbL attribution), historical borders (needs a licensed dataset), terrain relief (Natural Earth raster is public domain and could be a later option, it is large).

## 4. What is NOT yet proven

* The mock-ups in `docs/visual_quality_r423/` use a procedural stand-in photo, so they prove layout, hierarchy, scrim and glass behaviour, not how real stock photos look under the scrim; slice 1 must be judged on real candidate photos from the sourcing step before it is switched on.
* The after-map mock uses the dark theme and does not yet outline the subject country; that is part of S3.
* No listening test of any sound effect was done (section 6).

## 5. PART 5: prioritised implementation plan (slices, each shippable behind knobs)

Common rules for every slice: typed field or knob default OFF in production, ON in QA; the calm pin approach of R341 (`tests/test_calm_golden_r341.py` records frame hashes before the change and re-verifies after; a calm or legacy timeline writes nothing new, so chunk hashes are byte-identical); a new golden still per scene and aspect (4 aspects x 2 looks) with text-fit checks (`text_fit.py`) and safe-box geometry tests; local rendering only for tests; the price token binds the style field, price unchanged.

| # | Slice | What the owner sees | Days | Risk | Cost |
|---|---|---|---|---|---|
| **S1** | **Backdrops and overlay headers** (highest impact for no-upload): `scene.props.backdrop` written at timeline build from pictures the video already has (the beat's own picture, the neighbouring image or clip frame, R422's repaired/sourced asset); renderer draws it first (cover, blur 3-6, dim 30-45 %, slow push), then the scene's content in the style's overlay typography (kicker, left-aligned title, rule) for title, stat, kinetic, quote, definition, counter; animated background stays as the fallback when no picture exists; `visual_style` field + `Style` row (3 chips + Auto) + Documentary/Editorial defaults by content type | every title/stat/quote scene is now over a real picture; headers look like a documentary, not a slide (mock `before_after_*`, rows 1-2) | **3-4** (renderer 1.5, timeline and picture choice 1, field, quote and UI 1, golden stills 0.5) | low: additive prop; contrast risk handled by the scrim and a pixel check; depends on R422's pictures for the best result but works with the video's own | USD 0 new (reuses pictures; R422's +1-3 cents is its own) |
| S2 | **Overlay panels for lists and flows**: glass panel variant for bullets, checklist, steps, icons, ranking, versus (3-5 items) over a blurred backdrop, staggered at the spoken cue; cards remain for 6+ items; timeline as a ruled strip over the picture; per-look stagger | lists stop being white cards on pink and sit on the story's picture (row 4) | 3 | low-medium: text fit and panel size per aspect | USD 0 |
| S3 | **Maps**: planner rules and place-noun pass, short-form allowed, cap 5, full-bleed presentation with subject outline, coast/rivers, camera, labels without collisions, pin and route motion; `map_inset` locator over photos | maps appear for places and look like Vox or Harris, not a card (row 5) | 5 | medium: label placement, resolver misses must fall back to inset-less, never to a bare title (R422 invariant) | USD 0 (offline); a Wikidata GET only for unknown places |
| S4 | **Lower thirds and chapter headers on media**: `lower_third` overlay on image/clip scenes from alt/place/date; `chapter_card` for general videos (the plan already stores `chapter` per beat) with kicker over the next picture; style-specific timing (hold = max(3 s, 2 x words / 3)) | a photo says what it is and where; chapters announce themselves (row 3) | 3 | low: text only, captions band and safe box | USD 0 |
| S5 | **Sub-shots and motion language**: 2-3 sub-shots per picture scene on 3-4 s, per-look Ken Burns, the transition table, Animations Calm/Rich wiring (Rich Editorial/Documentary profiles; Social Rich = R341 dynamic) | the cut every 8 s becomes a cut every 3-4 s over the same narration; richer, selectable motion | 4-5 | medium: needs several pictures per beat (R422's extra candidates), chunk-edge tests as in R341 D1 | USD 0 |
| S6 | **Sound effects library and event-driven cues** (section 6): curate about 150 effects; cue pipeline from the scenes' existing `cues`; meaning rules; ducking; per-style palettes; 'Sound effects' switch | quiet, meaningful paper, tap, whoosh, camera and map sounds, off until the owner approves a listening set | 4-5 plus 2 listening/curation | medium: human listening, licence logs | USD 0-5 (EC2 or Mac), optional USD 22 ElevenLabs month (needs lead approval) |
| S7 | **Charts and counters polish** per look: direct labels, count-up 1.2-2 s easeOutExpo, takeaway titles, backdrop under charts; one chart type per video rule | numbers look designed | 2-3 | low | USD 0 |

Total about 24 to 29 working days; the first visible change ships in S1 (3 to 4 days), S1+S2+S4 (about 10 days) changes every no-upload video; S3 and S5 are the big separators. Cheap versus paid: everything above is free except the sound library cash (USD 0-5, optional 22) and R422's own sourcing cost.

### 5.1 What the owner would see in slice 1 (mock frames)

`docs/visual_quality_r423/before_after_16x9.png` and `before_after_9x16.png`, BEFORE left or top (today's engine, QA settings), AFTER right or bottom (mock-up drawn with `Canvas`, the theme and the real map model; stand-in photo):
1. **Title** "So there is the answer": before, centred on pink bokeh with an underline; after, a kicker "CHAPTER 2 / THE COAST", the title bottom-left on a gradient scrim over a picture.
2. **Stat** "55,000 years": before, centred on the wallpaper; after, the number is the hero over a dimmed, blurred warm picture with a small kicker.
3. **Image**: before, bare picture; after, an accent bar lower third with place and one line.
4. **List**: before, numbered discs on pink; after, a frosted panel over the picture with the same stagger.
5. **Map**: before, the framed card at world scale with colliding labels; after, a full-bleed dark map framed on the subject, pins with labels and a caption (the subject outline is S3 work).

## 6. PART 6 (sound): sound effects that make sense

State today: six synthesised non-tonal effects (whoosh, click, impact, shutter, typing, swipe); ding, chime, sparkle, pop, riser and tick were removed on 25 Nov on the owner's order; the default transition whoosh stays; `docs/MUSIC.md` lists five rules any return must meet (meaning first, event-driven, real licensed recordings, a clear switch, proof before release). This section keeps all five.

### 6.1 Open models and libraries (licence verdicts by fetched pages; research pass of 3 Dec; nothing downloaded or generated)

| Item | Licence | Commercial, baked into customer videos | Verdict |
|---|---|---|---|
| **Stable Audio 3 Small SFX** (May 2026) and Medium | code "MIT" (repo sidebar), weights **Stability AI Community License** | yes under USD 1M annual revenue (registration with Stability required; licence ends above the threshold; "you own any outputs"; no notice on outputs); card says it includes components under the Gemma Terms (not read) | **RECOMMEND** for whooshes, risers, hits, ambience |
| Stable Audio Open 1.0 / Small | same community licence | same | MAYBE (superseded; 11 s max for Small) |
| AudioCraft AudioGen / MAGNeT | weights CC-BY-NC 4.0 | no | EXCLUDE |
| AudioLDM 2, Tango 2, TangoFlux | CC-BY-NC-SA / non-commercial | no | EXCLUDE |
| MMAudio | checkpoints CC-BY-NC 4.0 | no | EXCLUDE |
| HunyuanVideo-Foley | licence territory excludes the EU, UK and South Korea | no for us | EXCLUDE |
| ThinkSound | says both "Apache 2.0" and "commercial use NOT permitted" | contradictory | EXCLUDE |
| Make-An-Audio, Sony Woosh | no stated weights licence / CC-BY-NC (secondary source only) | unclear / no | EXCLUDE |
| **Kenney audio packs** (Interface Sounds 100, Impact Sounds 130, UI Audio 50) | CC0 | yes, no attribution | **RECOMMEND** (screen by ear for tones) |
| **Freesound, CC0 filter only** (`filter=license:"Creative Commons 0"`; originals need OAuth) | CC0 | yes | **RECOMMEND** with a per-file ID and licence log (risk: uploaders claiming CC0 wrongly) |
| Freesound CC-BY, CC-BY-NC | attribution / non-commercial | BY needs credit, NC no | EXCLUDE |
| Pixabay sound effects (terms updated 20 Oct 2026) | royalty-free, no attribution, no standalone redistribution | yes | MAYBE (manual per-file download, provenance note) |
| Sonniss GDC bundles, licence v2.0 (27 Aug 2026) | royalty-free, no attribution, but "does not extend to supplying the sound effects ... as the output of a service" | unclear for a SaaS that outputs customers' videos | MAYBE: get written confirmation |
| Mixkit SFX | "free for commercial projects, no attribution" (read only in its LLM info page; licence page unreadable) | probably | MAYBE (unverified) |
| ElevenLabs Sound Effects (paid plans royalty-free commercial; 450 clips about 90,000 credits, fits one USD 22 Creator month) | paid | yes on paid plans | MAYBE as a paid gap filler: needs the lead's cap approval (USD 1 per agent) |
| BBC Sound Effects | personal, educational, research | no | EXCLUDE |
| Soundsnap, Epidemic Sound, Epic Stock Media, Envato | subscription or app-licence terms that do not cover a SaaS | no / needs custom licence | EXCLUDE |
| Zapsplat, OpenGameArt, Boom Library EULA | pages not readable (403/404) | unknown | no verdict |

Full URLs (all fetched by the research pass): huggingface.co/stabilityai/stable-audio-3-small-sfx, github.com/Stability-AI/stable-audio-3, stability.ai/community-license-agreement, kenney.nl/support, freesound.org/help/faq, freesound.org/docs/api/resources_apiv2.html, pixabay.com/service/terms, sonniss.com/gdc-bundle-license, github.com/facebookresearch/audiocraft, huggingface.co/cvssp/audioldm2, huggingface.co/declare-lab/tango2, github.com/hkchengrex/MMAudio, github.com/FunAudioLLM/ThinkSound, elevenlabs.io/pricing.

**Training-data caveat** (Stability's own cards): Stable Audio Open was trained on 486,492 recordings of which Freesound CC0 266,324, CC-BY 194,840, CC Sampling+ 11,454; Stable Audio 3 on 1,278,902 (806,284 licensed from AudioSparx plus the Freesound set). Stability publishes the attribution lists and does not ask users to attribute outputs; there is no indemnity below Enterprise, so the residual risk on CC-BY-derived outputs is low but not zero. **Not a lawyer's opinion: the owner should read the Stability Community License once before the library ships.**

### 6.2 Hardware, cost, honesty of quality

* Stable Audio 3 Small SFX: the repo lists "no GPU required"; published timings 0.70 s on Mac CPU and 0.23 s with CoreML per 5 s clip (0.41 s on an H200). A handful of clips on this 16 GB Mac is minutes including the model download. I did **not** run the trial: downloading the weights means accepting the gated Hugging Face licence under an account (an account action, and the Stability registration is a business decision), so this stays a recommendation.
* A library of 150 effects x 3 takes = 450 clips on a one-off **g5.xlarge in eu-west-1** (USD 1.123 an hour on demand, about USD 0.65 spot; one A10G): even at 15-25 s a clip for Stable Audio Open 1.0 that is about 2-3 hours, **USD 2-4**; for Small SFX minutes. Budget **USD 5** including 3-4x over-generation. The instance must get the standard automatic kill time (memory rule: EC2 must self-terminate; sweep all regions).
* Quality honesty: output is 44.1 kHz stereo; the model cards say they do SFX and field recordings better than music; prompts with "and/then/while" drop sounds. On 5 s tests Small SFX scores 3.35 against 3.65 for Medium. My judgement (not sourced): diffusion models make good whooshes, risers, impacts and textures but smear the transients of dry clicks and leave noise tails; **use recordings for clicks, taps, pops, paper and pen, generated audio for designed sounds**, and expect to discard half of the takes.

### 6.3 Category scheme and the meaning rules

Every effect is data in one catalogue (`engine/sfx_catalog.json`, like the music catalogue), with the metadata the planner and the cue pipeline need: `id, category, event (the on-screen event that justifies it), duration_ms, peak_dbfs, lufs, tonal=false, polarity (soft|medium|hard), styles[], aspects[], cooldown_s, never_in_first_s, never_in_last_s, source, licence, source_id`.

| Category | About | Event it is tied to (the only reason it plays) | Notes |
|---|---|---|---|
| `transition` whoosh (soft, medium, fast; left, right, up, down) | 24 | a whip, zoom, chapter change or map move | lead 0.15-0.3 s before the cut so the peak lands on the cut; 0.3-0.8 s long |
| `tap` pops and soft UI taps | 20 | a sticker lands, a list item appears, a chip pops | dry, short, atonal; recordings, not generated |
| `paper_pen` (page turn, marker, scratch, paper slide) | 20 | a sketch stroke, a card turn, a definition appears | sketch and Editorial |
| `camera` (shutter, soft click) | 8 | a photo is shown (existing event) | one per gallery, not per photo |
| `typing_keys` | 10 | code or typed text | under 3 s |
| `counter_tick` | 8 | a counter or chart counts | soft, atonal ticks, stops on settle |
| `map_event` (pin drop thud, line trace, soft sweep; **no pitched ping**) | 12 | pin lands, route draws, camera arrives | "map ping" without a tone: a muted thud plus a short air click |
| `chapter` riser and hit (short, 1-2 s) | 16 | a chapter title or the final line | one per chapter at most; riser ends in silence before the hit |
| `ui` taps (selection, tick-off, toggle) | 14 | checklist tick, option chosen | |
| `ambience` beds (room, outdoors, sea, wind, city, crowd, forest), 20-40 s loopable | 20 | none (a bed under a whole scene or chapter of a matching picture) | quiet, -34 to -38 LUFS; only in Documentary or when the picture is of that place |
| Total | about 152 | | |

Rules (from `docs/MUSIC.md` plus the memory rule "sound effects need meaning"): no pitched or musical tones, no bells, dings, chimes or "success" sounds; an effect plays only for a visible event at its exact cue time (the scenes already compute `cues`); at most a few a minute, 2 s minimum gap, none in the first and last 1.5 s, none within +-120 ms of a narration word peak (shift to the nearest gap); off by default and a clear **Sound effects** switch per video until the owner approves the listening set (slice S6 gate); an automatic test that no effect overlaps speech peaks.

### 6.4 Levels and ducking (numbers)

* Voice about -16 LUFS integrated, peaks around -6 dB, true peak -1 dB (Descript: descript.com/blog/article/how-to-set-the-perfect-audio-levels-for-video, F). Music bed 10 to 20 dB under the voice (about -26 to -30 LUFS), the engine's existing side-chain ducking keeps it; ducking amount 6-12 dB, attack 30-80 ms, release 250-700 ms (capcut audio ducking guide, F single vendor; "if the music drops 15-20 dB on every line the audience hears the automation").
* SFX peak 6-12 dB under the voice peak (-12 to -18 dBFS), whooshes lowest; normalise every effect to a target LUFS per category in the catalogue, fade 5 ms in and 30 ms out; ambience -34 to -38 LUFS, ducked 3 dB under speech.
* Whoosh: "start it before the edit and let its peak fall on the first frame of the new shot" (morphic.com transition sound guide, F); the rush belongs before the cut and the hit on the first frame after it.

### 6.5 Per-style palettes (what the planner's `sfx` may use)

Editorial: `tap`, `paper_pen`, `counter_tick`, `chapter` hit only. Documentary: `ambience`, `transition` (soft, medium), `camera`, `map_event`, `chapter` riser+hit, `counter_tick`. Social: `tap`, `transition` (fast), `typing_keys`, `ui`, `counter_tick`. Dynamic (Rich): the transition table of R341 with `transition` whoosh (decision 4 of R341 open).

### 6.6 Recommendation and cost

Hybrid, in this order: (1) CC0 recordings for the dry sounds (Kenney packs plus Freesound CC0), USD 0, 1-2 days of curation with a manifest of source URL and licence per file; (2) Stable Audio 3 Small SFX for the designed sounds on the Mac (or a g5.xlarge for under USD 5), register with Stability, keep the generation log, 5-10 takes per effect, a human listening pass for any tone; (3) optional one USD 22 ElevenLabs month to fill gaps (lead approval); (4) Sonniss or Pixabay only after written confirmation or per-file provenance. **Total USD 0 to 27**, real cost 2-3 days of listening. Risks: the USD 1M threshold and no indemnity; wrong CC0 claims by uploaders; Sonniss's "output of a service" clause; generated clicks may fail by ear; the no-tones rule needs a human.

## 7. PART 7: PowerPoint animation status (R395, R401)

* **Done:** R395 diagnosed the owner's deck (font substitution, `normAutofit` behaviour, white last row) and built the typed animation parser `backend/deck_converter/deck_timing.py` plus 12 unit tests, not wired. R401 (owner approved 2 Dec) built fidelity fixes on branch `r401-deck-fidelity`: last-row crop, fonts and fontconfig aliases in the converter Dockerfile, facts and a typed fidelity warning with the PDF tip, the gated `slideshow_recording` template. Both R395 and R401 are merged on main (`b3e6f185`, `ad9cf7fa`); per the R401 tracker row the converter image had **not been built** (Docker daemon hung) and nothing was deployed, so whether the fidelity fixes are live is for the lead to confirm.
* **Approved plan:** animation stage 1 (parse, per-step still renders with shape/paragraph hiding, diff-box reveal, appear and fade only, cross-fade transitions, per-step narration, flag `-c deckAnimations=1`) is 8 to 10 days AFTER a **1-day spike on the owner's real .pptx** that checks hiding works in LibreOffice and the stills align.
* **Blocked on:** (1) the owner's MongoDB Day `.pptx`, which he has NOT yet provided (the spike was skipped for that reason); (2) Docker working so the converter image can be built and the per-state conversion tried. Nothing else is blocked. Stage 2 (wipe/fly/zoom, exits) 4-5 days; stage 3 (push/cover transitions, chart builds) 5-8 days; motion paths, morph, trigger-by-shape and embedded media will not be done.
* **Visual-language link:** slides already show whole over a blurred copy; S1's backdrop and S4's lower thirds do not apply to deck slides.

## 8. Open decisions for the owner (max 5, each with a recommendation)

1. **Approve slice 1 now, with `visual_style` (Editorial / Documentary / Social) and "Auto" by content type and platform?** Recommend yes: 3-4 days, zero new spend, behind a knob, calm pinned byte-identical.
2. **Backdrops under text from the video's own sourced pictures (and R422's repair), falling back to the animated background only when no picture exists?** Recommend yes; it is the cheapest way to answer "titles belong over a photo or video" and costs nothing beyond R422's 1-3 cents.
3. **Maps: allow them in short-form, raise the cap to 5 and add the locator inset and the place-noun pass?** Recommend yes (S3, 5 days); the data is public domain and offline, so it is the cheapest source of "real" visuals we have.
4. **Sound effects: approve building the library (CC0 recordings plus Stable Audio 3 Small SFX under the Stability Community License, USD 0-5), kept OFF by default until you have listened to a 20-clip sample?** Recommend yes, with a short legal read of the Stability licence by you first; ElevenLabs only if gaps remain (USD 22, needs your cap approval).
5. **Social look with Animations Rich (the existing dynamic mode) as the default for TikTok, Reels and Shorts only, calm everywhere else?** Recommend yes for those platforms; reduced motion always wins; keep Dynamic opt-in elsewhere.

## 9. Evidence and reproduction

Scripts (`backend/scripts/r423_visual/`): `audit_plans.py` (scene mix and pacing from saved plans), `place_nouns.py` (places named vs maps), `theme_mix.py`, `render_before.py` (today's scenes with the real renderer), `render_after.py` (mock-ups with engine primitives), `board.py` (before/after boards). They read plans from a local scratch copy of read-only S3 downloads; they hard-code that scratch path: change `D`/`PLANS`/`SP` to re-run. Plans themselves are not committed (QA data); only the numbers above are.
Manual evidence: `scripts/record_test_run.py --manual --label visual-quality-r423` (see `test-evidence/`).
