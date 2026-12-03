# Slice C: the visual vocabulary (scene types, elements, text, themes, camera, transitions, captions)

## Summary (5 lines)
1. The engine can place 43 scene types: 10 plain ones (`title bullets diagram chart timeline stat quote image gallery clip`) and 33 registry elements (29 the planner may choose, 4 hidden: `presenter`, `vector_scene`, `whiteboard`, `slide`). Every one has a native layout for 16:9, 9:16, 1:1 and 4:5; the "framed fallback" still exists in code but no shipped scene uses it.
2. A creator never picks a scene type directly at Create time. The planner (v3) picks from a menu that depends on look, length, media and knobs; code then enforces budgets and repairs. Words in the prompt, the look, the Style row, the Motion row, Colors (theme), Subtitles and the editor are the levers.
3. Look-and-feel layers on top of scenes: 3 colour themes (+2 derived dark sketch themes), an optional visual style (editorial / documentary / social overlays), an optional dynamic motion style, real backdrops under text scenes, flow v2, maps v2, text-contrast guarantee, scene words in the video's language. Most of these are runtime knobs: ON on QA, OFF in production by code default.
4. Between scenes there is one transition in the calm engine (a 0.4 s crossfade) plus "none"; the dynamic style adds cut / whip / zoom / glitch. Text headlines enter with one fixed motion (R190), list items and chart parts are tied to the spoken words.
5. Captions are burned-in karaoke captions (current word highlighted), one style, placed per aspect; on by default, off with `captions:false`; a translation row can show even with captions off.

## IMPORTANT: which code these notes describe
* The working copy at `/Users/chleiva/code/videomk` is a DETACHED HEAD at `e8297175` (28 Nov 2026), 1,151 commits behind `origin/main` (`7bf8c81c`, 3 Dec 2026 21:05Z). Reading it gives a 5-day-old engine (no visual styles, no dynamic motion, no flow v2, no maps v2, no headline motion, v2 planner prompt, old stages.json with prod in the old account).
* These notes are written from `origin/main` 7bf8c81c. All `file:line` references are paths relative to the repo root at that commit, i.e. valid as-is under the coordinator's reference tree `/private/tmp/vmk-deploy-qa` (prefix that path). They were read through `/private/tmp/vmk-fix`, a second worktree at the same commit; checked after the coordinator's correction: both trees are at 7bf8c81c, `/private/tmp/vmk-deploy-qa` has no local change under `backend/lambdas`, `docs`, `backend/stages.json`, `backend/plans_feature.py`, `frontend` or `mobile`, and `diff -rq` of `backend/lambdas/engine` between the two trees is empty. Lines marked `~` are approximate.
* Prod/QA state: server switches come from `backend/stages.json` (qa and prod now BOTH have `bgAnimated bgLoops vectorScenes whiteboard presenters`; prod context has `planner: v3`, `betaAspects: 9:16,1:1,4:5`). Runtime knobs have a code default per stage (`backend/plans_feature.py:64-78`: "0" in production, "1" elsewhere) and a stored value that wins (`plans_admin.py config set`). The stored values live in DynamoDB and were NOT read (no AWS calls): where a knob is listed "prod OFF" below it means "OFF by code default; UNKNOWN whether a stored value flipped it; `plans_admin.py config get` on prod would tell".

Legend: [LIVE] usable today, [KNOB] exists behind a runtime knob (QA on / prod off by default), [SWITCHED OFF] flag off everywhere, [INTERNAL] automatic only, [PLANNED] doc only.

---

## 1. How a scene gets chosen (applies to the whole catalogue)

| Item | Fact | Source |
|---|---|---|
| Who chooses | Planner v3, stage S1 "beat sheet": each beat gets `scene_type` (one id of the menu) and `intent`; stage S2 fills the props of the chosen types only. | `backend/lambdas/engine/v3/prompts/core.py:9-16`, `specs.py:1-6` |
| The menu | `allowed_scene_types(case)`: real look = 10 plain + 26 special types; + `whiteboard` (board scene) after `timeline` when board scenes are offered; + `photo_frame photo_collage chapter_card` only when the person's own photos are the pictures; whiteboard look = only `whiteboard`; cartoon look = only `presenter` (+ `vector_scene` when the cartoon-scene policy offers it). | `v3/prompts/menu.py:15-112` |
| Menu filters | No stock photos allowed (`max_images_per_minute` 0, own-media-only, ingredient left out) removes `image gallery annotated_image` (own photos keep image/gallery). No stock clips (current events, own-only, ingredient left out) removes `clip` unless own clips exist. | `menu.py:99-102`, `case.py:44-52` |
| Short-form menu (under 60 s, no own photos) | Only `title bullets stat quote image gallery clip counter kinetic_text checklist` (+ `map` when knob `maps_v2_on`; + types in `case.keep`, e.g. `code` for a coding topic). At most 2-3 different scene types, "a new picture about every 4 seconds", no pause beats. | `menu.py:68,103-105`, `snippets.py:78-84` |
| Planner rules (prompt) | Plain types are the default; a special type "only where it makes the idea clearer", "at most about one beat in four"; never the same scene type more than twice in a row; beat 1 never a title or chapter card; picture must show what is said; on screen only key words. Request words about pictures ("many photos, only photos, footage, no text cards") win over the defaults. | `menu.py:70-73`, `core.py:19-41` |
| Code budgets | `max_per_video`: `kinetic_text` 3, `code` 4, `equation` 3, `annotated_image` 3, `map` 3 (5 long / 2 short with `maps_v2_on`). Extra uses become a title card. Same element twice in a row = warning only. | `engine/plan.py:508-543`, element declarations |
| Bad props | Any scene whose props fail its sanitizer becomes a `title` card whose text is the first short sentence/clause of the narration (`card_text`, max 10 words). | `plan.py:593-609`, `plan.py:380-482` |
| Opening backstop | New real-look video whose beat 1 is still a `title`: it becomes an `image` of the subject (if photo budget allows), else `kinetic_text` of the card's line, else stays. Not applied on edits. | `plan.py:775-797`, `v3/director.py:354-358` |
| Stock photo budget | Default and max 10 stock photos per minute (`max_images_per_minute`); galleries count each photo; beyond budget a gallery is trimmed, then scenes become title cards. Own photos never count. Short videos: up to `ceil(seconds/1.5)` capped at one minute's allowance. | `plan.py:44-69,809-834` |
| Clips vs narration length | A stock `clip` with more than 36 narration words (45 for a montage) becomes an `image`; a montage needs about 6 words per clip (else reduced). | `plan.py:28-30`, `_validate_plan` |
| Missing media at timeline time | gallery with 1 photo found -> `image`; 0 -> `title`. clip without footage -> `image` (if a still exists) -> `title`. image without asset -> `title`. Element whose `prepare` failed -> its `fallback` or a title. With knob `media_invariant_on` these are repaired instead (place -> map, merge with neighbour's picture, or a real backdrop) and a bare card is refused. | `engine/timeline.py:~165-215`, `timeline.py:130-135,242-246`; knob `common/plans.py:241-243` |
| Board scenes in a normal video (R317) | Knob `board_scenes_in_any_video` (default TRUE on every stage): a real-look video of >= 1 minute, no own media/deck/cast, may use `whiteboard` beats: max 25 % of beats, 2 per minute, 12 per video, runs of 1-3 beats, at least 2 other scenes between boards, never beat 1; failing boards become `diagram`/`bullets`. | `engine/board_scenes.py:1-40` |
| Creator influence | Words in the prompt (see section 9); look / ingredients / cast (slice on looks); length and aspect (menu); the editor's `set_scene` op can replace a scene's type and props after the video exists (`engine/edits.py:~96`). There is no Create-time API field that names a scene type. | |

Per-aspect behaviour common to all scenes: layout in design units (short side 1080: 1920x1080, 1080x1920, 1080x1080, 1080x1350); content box (captions on) 16:9 (140,70)-(1780,800); 9:16 (72,310)-(1008,1385); 1:1 (80,150)-(1000,840); 4:5 (80,150)-(1000,1080); type scale x1.0 / 1.22 / 1.12 / 1.15. 9:16 keeps a 130-unit right strip clear low on the frame (platform buttons). `engine/frame.py:17-34,105-108`. "Beta" in the app is only a label on the 9:16, 1:1, 4:5 aspect choices (`stages.json` prod `betaAspects`; `engine/format_options.py:101,156`); it is not the framed fallback.

---

## 2. Catalogue of scene types

Columns: id / plain label; what the viewer sees; what the planner supplies (limits enforced by the sanitizer); when used; notes incl. aspect behaviour. All [LIVE] unless marked. All are native in the 4 aspects (`formats` on every element; `scenes/formats.py:16-18`).

### 2.1 Plain types (always on the real-look menu)
| id / label | Viewer sees | Planner supplies (limits) | When / rules | Notes, aspects | Source |
|---|---|---|---|---|---|
| `title` / title card | Big centred heading, accent bar, subtitle. Enters as one motion (line by line), never word by word. | `title` <=70 chars (required), `subtitle` <=110. | Chapter openers, section breaks; never beat 1. Also the universal fallback card and the end card. May be a silent beat. | Font auto-fits (start 124 px). With a visual style + backdrop the title uses the style's layout (left / pop). | `plan.py:381-385`, `scenes/text_scenes.py:16-38`, `engine/overlays.py` |
| `bullets` / list | Heading + 2-5 items revealed as each is spoken; the item being narrated is lit. 5 looks via `style`: `rail` (default, numbered discs on a rail), `spotlight` (huge type, one line lit), `icons` (glass rows with icon tile), `cards` (card grid), `keywords` ("Keyword: explanation"). | `heading` <=50; `items` 2-5, each <=80 (cut at a word); optional `style`, `accent` (`indigo coral teal amber emerald violet rose sky`; none = theme colour), `emphasis` (index kept filled), `icons` (one English icon word per item). | Lists, key points. Planner told to prefer diagram/chart/timeline for structured content and to vary style and accent. | Item icon: given word -> word in the item -> else the list is numbered (never a decorative glyph). Leading "1." in an item is stripped when the look draws its own number. Tall frames: single column / horizontal cards. | `plan.py:386-391`, `scenes/style_kit.py:21-26,163-240`, `scenes/list_scenes.py:341-353`, `v3/prompts/specs.py:19-21` |
| `diagram` / flow diagram | Nodes joined by arrows drawn on in order; current node lit; edge labels as chips. 4 looks via `style`: `cards` (default), `pills`, `ladder`, `stack`. With flow v2 (knob) the same data is drawn as one of 6 designed variants (section 5.4). | `title` <=50; `nodes` 2-8 `{id, label <=60 chars cut at a word, optional icon word}`; `edges` up to 12 `[from,to,label<=40]`; optional `style accent emphasis`. (Planner is told 3-7 nodes, label <=26, edge label <=22.) | Processes, causes and effects, architectures. Narration must name nodes in order. | Landscape: left to right, max 4 layers then a two-row snake; `stack` with 6+ layers falls back to cards. Tall/square: top to bottom, U-shape when crowded. Box sizes are fitted to the full text (R235). | `plan.py:392-411`, `scenes/diagram_fit.py:29-30`, `scenes/flow_scenes.py:47,97`, `specs.py:22-24` |
| `chart` / bar or line chart | Bars grow or a line draws with values; first value up by 1.2 s at the latest. | `kind` `bar`\|`line` (anything else = bar); `title` <=50; `labels` and `values` 2-8 (prompt says 3-7), labels <=16; `unit` <=6; `highlight` index. Numbers parsed by language. | Real numbers from the notes only; avoid values >50x apart. | Non-landscape bar chart with >5 categories becomes horizontal rows. No pie here (separate `pie`). | `plan.py:412-422`, `scenes/viz_scenes.py:~120-245` |
| `timeline` / dated events | A line with event dots and cards (date in accent colour), each appearing when spoken. | `title` <=50; `events` 2-6 `{date <=12, label <=80 cut at a word}` (prompt says 3-6, label <=55). | History, sequences over time. | Landscape: cards alternate above/below; full label always shown (cards widen, type 31->25, then hyphenate). Tall/square: vertical spine on the left. | `plan.py:423-428`, `viz_scenes.py` `_timeline_land_fit`, `_timeline_vertical` |
| `stat` / one big number | Number counts up from 20 % of its value over ~1.5 s then holds; label under it; a percentage 0-100 gets a ring. | `value` <=12 chars (number + unit, e.g. "73%", "$4.2B"), `label` <=70. | One striking number from the notes. May be a silent beat. | A year/decade ("1969", "1970s") or a string with two numbers ("1 in 5") is shown as written, not counted. | `plan.py:429-433`, `text_scenes.py:~80-150`, `engine/easing.py:61-73` |
| `quote` / quotation | Large opening mark, quote text, accent rule and attribution; whole quote enters as one motion. | `text` <=180, `attribution` <=50. | Only real, well-known quotes from the notes. May be a silent beat. | Tall frames stack the mark above the text. | `plan.py:434-438`, `text_scenes.py:~150-176` |
| `image` / full-screen photo | One photograph full-bleed with a slow push-in (zoom 1.00 -> 1.14 over the scene), bottom scrim, small credit top-right, optional big `word`. | `image_query` 2-6 words (<=80 chars) or `photo` = own photo id (`P7`); `alt` <=70; optional `word` <=24 chars. | Named places, objects, person-types. Own photos never count against the stock budget. May be silent. | Non-landscape: crop centred on a saliency "focus point". Own photo that would lose >28 % to a crop (or landscape frame + photo narrower than 1.3:1) is shown WHOLE over a blurred dark copy (never cropped). | `plan.py:472-480`, `viz_scenes.py` `draw_image`, `_user_photo_fits`, `focus_point` |
| `gallery` / photo sequence | 2-6 photos one after another inside one beat, each cut when its subject is named (min 1.6 s each), 0.6 s dissolve between them, alternating motion (push-in, pan left, push-in, pan right; zoom to 1.12). | `image_queries` 2-6 different queries, or `photos` 2-6 own ids; `alt`; optional `word`. | Several places/objects/moments named in order; montage for mood. May be silent. | Own photos shown whole when a crop would hurt. | `plan.py:439-455`, `viz_scenes.py` `draw_gallery`, `engine/sync.py:~205-222` |
| `clip` / stock footage (or own clip) | Stock video full screen behind the narration, slow push-in (to 1.06), never looped (holds last frame); a montage plays 2-4 clips with a quick dissolve. | `clip_query` 2-5 words, `alt` (second wording), optional `clip_queries` (2-4 = montage), optional `word`. Own clip: `user_clip` `V1..V999`, `fit` (`fill`/`fit`/`card`), optional `start`, `freeze` (0-20 s), `reverse`, `loop`. | Generic motion/atmosphere; never a named person, place, brand, number. Single clip for 10-18 words; montage for 20-45. Not for current events. May be silent. | 4K with small footage: shown in a rounded window over a glow instead of enlarged. Own clip `fit`: whole over blurred copy; `card`: own size in a card. Own clip effects drop the clip's own sound. | `plan.py:456-471`, `viz_scenes.py` `draw_clip`, `engine/own_media.py:245-270`, `specs.py:31-38` |

### 2.2 Text family (elements)
| id | Viewer sees | Props (limits) | When | Notes | Source |
|---|---|---|---|---|---|
| `kinetic_text` / one big sentence | The sentence large and centred, `emphasis` words bigger in the accent colour; since R190 the WHOLE sentence comes in at the start as one motion (not word by word, not on the voice). | `text` <=140, at least 2 words; `emphasis` <=60 that occurs in text. | Thesis, rule, punchline. Max 3 per video. Also what a title opening becomes. | Director doc still says "appears word by word with the voice" (mismatch). | `scenes/elements/text_lists.py` kinetic_*, `engine/headline_motion.py` |
| `definition` / definition card | Term (accent), definition, then footer rows ORIGIN / EXAMPLE. | `term` <=40, `definition` <=160 (both required), `origin` <=80, `example` <=100. | When the narration defines a term. | Knob `scene_i18n_on`: footer labels in the video's language; an `example` that does not use the term is relabelled "Note" or dropped. | `text_lists.py` definition_*, `engine/scene_i18n.py` |
| `counter` / counting number | Big number counts up (or from `from`) in ~1.5 s, with prefix/unit, label, optional delta line. | `value` (number, required), `unit` <=8, `prefix` <=4, `label` <=70, `from`, `delta` <=24. | One headline figure. | Stored in machine form; drawn in the video language's number style. | `text_lists.py` counter_* |

### 2.3 Lists family
| id | Viewer sees | Props | When | Source |
|---|---|---|---|---|
| `checklist` | Rows ticked (or crossed) one by one as named. | `heading` <=50; `items` 2-6 (<=70); `checked` list of booleans (default all true). | Requirements, dos and don'ts. | `text_lists.py` checklist_* |
| `ranking` | Countdown: last item first, #1 last and emphasised, all stay stacked. | `title` <=50; `items` 3-7 `{label <=40, value <=14, note <=60}` given best first. | Top-N lists. | `compare_process.py` `_san_ranking` |
| `table` | Clean grid, rows revealed in order, highlighted row/cell pulses. | `columns` 2-4 (<=18); `rows` 2-6 lists of cells (<=22); `title`; `highlight` row index or `{row,col}`. | Specs, prices, schedules. Tall frames use a stacked layout. | `compare_process.py` `_san_table`, `_draw_table_tall` |

### 2.4 Compare family
| id | Viewer sees | Props | Source |
|---|---|---|---|
| `versus` | Two sides, matching rows revealed one by one, optional verdict and winner mark. | `a`,`b` `{name <=24, tagline <=40}`; `rows` 2-5 `{label <=24, a <=30, b <=30}`; `verdict` <=80; `winner` `a`\|`b` (only if narration declares one). Tall frames stack the sides. | `compare_process.py` `_san_versus` |
| `matrix` | 2x2 with labelled axes, items placed by x/y appearing in order. | `x_axis`,`y_axis` `{low, high}` <=18 (required); `items` 2-8 `{label <=24, x 0-1, y 0-1}`; `quadrants` 4 labels <=24; `title`. | `compare_process.py` `_san_matrix` |

### 2.5 Data family (all: "never invent statistics")
| id | Viewer sees | Props (limits) | Source |
|---|---|---|---|
| `pie` | Slices appear in order with share; largest lifted; `donut` shows total/largest in the middle. | `labels`/`values` 2-6 positive (labels <=16), `unit` <=6, `donut` bool, `title`. | `data.py` `_pie_sanitize` |
| `area` | One filled line drawing left to right, last value called out. | `labels` 3-8 (<=12), `values`, `unit`, `highlight`, `title`. | `_area_sanitize` |
| `stacked` | Stacked bars with legend and totals ("Total" word localised with `scene_i18n_on`). | `labels` 3-8, `series` 2-4 `{name <=16, values >= 0}`, `unit`. | `_st_sanitize` |
| `scatter` | Points pop in on labelled axes, last one emphasised. | `points` 3-12 `{x, y, label <=18}`, `x_label`,`y_label` <=20. | `_sc2_sanitize` |
| `bar_race` | Horizontal bars growing and re-ranking as periods advance, big period label; scene time shared between periods, last holds. Not tied to words. | `periods` 3-10 (<=8 chars), `series` 3-8 `{label <=20, values one per period >= 0}`, `unit` <=8. | `_br_sanitize` |
| `scale_compare` | Things drawn to the same scale; values >50x apart get a marked scale break. | `items` 2-6 `{label <=24, value > 0, note <=40}`, `unit` <=10. | `_sc_sanitize` |
| `pictogram` | Grid of icons where `filled` light up, beside "1 in 5" / "20 %". | `total` 10-100 (default 100), `filled`, `icon` `person`\|`dot`\|`square`\|`heart`\|`house` (default person), `label` <=70 (required). | `_pg_sanitize` |

### 2.6 Process family
| id | Viewer sees | Props | Source |
|---|---|---|---|
| `steps` | Numbered cards; each lights as named, earlier ones stay muted. Layout planned so words always fit their card (R407). | `title` <=50; `steps` 3-6 `{label <=40, detail <=80}` (cut at a word). | `text_lists.py` steps_sanitize, `elements/_step_cards.py:1-12` |
| `funnel` | Stages narrowing top to bottom, value big inside. | `stages` 3-5 `{label <=30, value <=12}`. | `text_lists.py` funnel_sanitize |
| `flowchart` | Auto-laid nodes and arrows; decisions are diamonds with labelled branches. | `nodes` 3-8 `{id, label <=28, kind start\|step\|decision\|end}`, `edges` up to 16 `[from,to,label<=12]`; no edges = straight sequence. | `compare_process.py` `_san_flowchart` |
| `sequence` | Lifelines and numbered arrows between actors; dashed return arrows. | `actors` 2-4 (<=18); `messages` 3-8 `{from, to, label <=36, reply}`. | `_san_sequence` |

### 2.7 Maps
| Item | Detail |
|---|---|
| `map` / map | Modes `focus` (frame 1-4 places), `regions` (<=12 countries/first-level areas filled, "Borders as of today" footnote), `points` (<=8 pins with pulse and label), `route` (2-8 stops joined by a great-circle line that GROWS with a moving head: yes, animated routes), `arcs` (<=8 great-circle arcs with arrowhead and label). `title` <=50, `caption` <=60. Each place appears when its name is spoken. |
| Data and limits | Names only, never coordinates. Offline Natural Earth (countries, first-level areas, ~7,300 places); pins also via Wikidata (max 8 lookups, 20 s). No city-street maps, no historical borders, no choropleth, no rotating globe. Ambiguous names ("Georgia") are refused. Unresolved -> fallback title card (or, in v2, the retype/repair path). |
| Camera | v1: eases in once (0.8x to 1x in 1.5 s) on a card. v2 [KNOB `maps_v2_on`]: full-bleed map in the theme's palette, subject filled with a glow, coast/lakes/rivers, van Wijk smooth fly-in from the region (max 2.3 s), collision-free labels (max 10 / 8 / 8 / 7 labels for 16:9 / 1:1 / 4:5 / 9:16), pins drop with a bounce. |
| Budget | 3 per video; with `maps_v2_on` 5 (long) / 2 (short-form), and `map` joins the short-form menu as "a 2 to 4 second insert". |
| Locator inset [KNOB `maps_v2_on`] | A small globe (22 % of the short side) in a corner of an `image`/`clip`/`gallery` scene whose narration names a place; added by a deterministic place-noun pass (max 4 insets, one per 25 s), never on a scene with a big word. Same pass can retype a text scene into a `map` when the narration is about where something is. [INTERNAL] |
| Source | `scenes/elements/maps.py:17-21,424`, `_mapdraw2.py:1-36`, `_locator.py:1-20`, `engine/place_nouns.py:1-36`, `plan.py:508-534`, `docs/MAPS.md`, `docs/MAPS_V2_R425.md` |

### 2.8 Code and math
| id | Viewer sees | Props | Notes | Source |
|---|---|---|---|---|
| `code` | Dark editor window; code types on (75 chars/s), then each step lights its lines with a note. Modes `code`, `terminal` (`$ ` lines typed, rest output), `diff` (+ green, - red). | `code` <=900 chars, max 18 lines x 70 columns; `language` (python, javascript/typescript, sql, bash, json, html, java, c, cpp, csharp, go, rust, css...); `title` <=50; `steps` 1-5 `{lines, note <=70}`; `mode`. | Max 4 per video, min 5 s. Panel is dark on every theme. Kept on the short-form menu only for a coding topic. | `elements/code_math.py:173-240,1332` |
| `equation` | Typeset formulas revealed one after another, newest in focus. | `steps` 1-4 `{formula <=80 chars in linear notation (no LaTeX), note <=60}`, `title`. | Max 3 per video, min 3 s. A formula that does not parse makes the scene a title card. STIX fonts. | `code_math.py:1094-1126,1334`, `docs/ELEMENT_CODE_MATH.md` |

### 2.9 People and sources
| id | Viewer sees | Props | Notes | Source |
|---|---|---|---|---|
| `headline` | 1-3 news-headline cards (serif Playfair face), outlet, date, "Source: domain". | `headlines` 1-3 `{text <=140, outlet <=40, date <=20}`. | Each headline is VERIFIED against the plan's cited sources (outlet match, >=3 shared content words, 75 % / 50 % coverage, numbers and year agree); none verified -> title card. | `elements/people_media.py:24-26,100-145`, `docs/ELEMENT_PEOPLE_MEDIA.md` |
| `dialogue` | Chat bubbles, one colour and initial per speaker, typing dots before each bubble. | `turns` 2-6 `{speaker <=16, text <=120}`, 2-3 distinct speakers. | For real two/three-voice talk. | `people_media.py:281-300` |
| `presenter` (hidden) [LIVE on stages with `presenters`; cartoon is labelled Experimental] | A cartoon character beside a card (heading + 0-4 points), a small bar chart (2-5 bars), a picture, a hand-drawn board (<=8 items), or the person's own photo/video on a "hero stage"; optional cartoon backdrop; 2-3 characters for a conversation. | `heading` <=48, `points` 0-4 (<=60), or `chart`, or `image_query`, or `board`, or `talk:true`. Character, side, cast, backdrop are set by policy, never by the writer. | Only in a cartoon-look video. See the looks slice. | `elements/presenter.py`, `v3/prompts/specs.py:44-58` |

### 2.10 Media family
| id | Viewer sees | Props | Notes | Source |
|---|---|---|---|---|
| `icons` / icon cards | 2-6 cards revealed in order. Card style (per video): `illustration` (default: a hand-drawn drawing from the sketch library on a tinted panel), `photo` (a verified stock photo per card), `type` (large editorial type). A card with no confident picture is a clean type card with its number; a UI glyph is never a stand-in. | `title` <=50; `items` 2-6 `{icon word, label <=24, sub <=40}`. | `card_style` is NOT a request field yet (listed as PLANNED in `common/templates.py:36`); code default `illustration`. | `people_media.py:411-432`, `engine/card_style.py:1-90`, `elements/_cards_v2.py:1-10` |
| `annotated_image` | A real photo with numbered pins on named parts and a legend. | `image_query`, `alt` <=70, `labels` 2-4 (<=30). | Pins placed by a small vision model looked at twice; a pin is kept only when both looks agree; none kept -> plain image. Max 3 per video, min 5 s. Never faces. | `people_media.py:544-612` |
| `whiteboard` (hidden) [LIVE where `whiteboard` switch on] | A board a marker draws and writes on: library drawings, handwriting, arrows, marks (underline, circle, box, tick, cross, highlight...), hand-drawn bar/line charts (<=6 bars). Camera pans 0.8 s between boards; the last scene pulls back over all boards (up to 4 readable, 9 max). | Items (<=20, <=9 solid) with zones, each tied to a narration word. Unknown drawings become a boxed written label. | Whole-video look, or a board scene inside a normal video (R317). Sketch style `paper`\|`night`\|`neon`. See looks slice. | `elements/whiteboard.py:24-36,180-185`, `engine/whiteboard/looks.py` |
| `vector_scene` (hidden) | Flat cartoon landscape with parallax layers, drifting clouds, moving sprites, slow push-in; no people, no text. | `catalog_id`, `seconds` 4-12. | Only in a cartoon video: max one beat in five, never first/last/twice in a row. | `elements/vector_scene.py`, `menu.py:60-62` |
| `slide` (hidden) | One slide of the person's deck, whole, over a blurred copy of itself; gentle push (max 1.08) toward a focus zone with the rest dimmed 50 %. | `asset`, `title` <=90, `alt` <=240, `focus` box. | Deck-to-video path only. | `elements/slide.py:1-30` |

### 2.11 Photos family (only when the person's own photos are the pictures)
| id | Viewer sees | Props | Notes | Source |
|---|---|---|---|---|
| `photo_frame` | ONE own photo as a framed piece, slow 5 % zoom, title/subtitle/date chip. Styles `polaroid` (default), `matte`, `tilted`, `film`, `pinned`. | `photo` id, `style`, `title` <=50, `subtitle` <=80, `date_label` <=30, `alt`. | Photo always whole. | `elements/photo_layouts.py:86-103`, `_photo_frame.py:15-20` |
| `photo_collage` | 3-9 own photos together, appearing one by one as named. Styles `mosaic`, `polaroids`, `grid`, `filmstrip`, `stack` (default: polaroids up to 4 photos, grid for 7+ of one orientation, else mosaic). | `photos` 3-9 ids (2 accepted), `style`, `title`, `subtitle`, `alt`. | Background = first photo blurred. Min 4 s. | `photo_layouts.py:25-48`, `_photo_collage.py:17-33` |
| `chapter_card` | Full-screen chapter opener: kicker (uppercase), title, subtitle, optional blurred hero photo. | `title` <=60, `subtitle` <=100, `kicker` <=40, `photo`. | Only with 3+ chapters. Min 3 s. | `photo_layouts.py:125-142` |
| Mapping from the photo story step | Each "moment" has a layout: `single` (1 photo -> image/photo_frame), `sequence` (2-5 -> gallery), `collage` (3-9 -> photo_collage); more than 5 photos forces collage. About 1 s per photo; a video shows at most `minutes*60*0.85` photos. | | `engine/curate.py:29-32`, `fit_layout` |

Not in the catalogue (asked about, do not exist as scene types): split screen as a planner scene (a split layout exists only in recording-led videos, see that slice), lower third as a scene (it is an overlay, section 5.3), choropleth, globe, gauge, treemap, cycle, hub (hub/loop exist as flow v2 variants), function plot, profile card, before/after wipe, generated illustration. `docs/ELEMENTS.md:17-62` lists several of these as proposals.

---

## 3. Colour themes

| Variable | Detail | Source |
|---|---|---|
| Name | "Colors" (web/iOS/Android Create options: Auto, Midnight, Paper, Sunrise) = API field `theme`. | `frontend/src/lib/create.ts:209`, `frontend/src/i18n/app-create.en.json:133-135,183`, `backend/lambdas/sf_launcher.py:227-230` |
| Values | `midnight`: dark navy to indigo gradient, white text, indigo accent, cyan second accent. `paper`: warm off-white, dark ink text, rose accent, blue second accent, white cards. `sunrise`: deep purple to magenta, cream text, orange accent, yellow second accent. | `engine/theme.py:23-36` |
| Default / who decides | Not sent ("Auto"): the planner writes `theme` in the beat sheet; invalid -> `midnight`. A chosen value beats the planner. Deck videos default to `midnight`. | `v3/prompts/core.py:14`, `plan.py:748`, `v3/director.py:358-361`, `deck_plan.py:285,352` |
| Overrides | Whiteboard look forces `paper` (the app hides Colors for it). A background wish in the prompt with a colour forces the theme it needs when the person chose no theme ("light background" -> paper, "warm" -> sunrise, purple/green -> midnight). Under Auto look, a chosen Colors removes whiteboard from the candidates. Bad API value -> HTTP 400 "'theme' must be one of: ...". | `v3/director.py:360-371`, `engine/background_wish.py:28-58`, `art_direction.py:250-258`, `common/look_choice.py` HONOURS |
| What changes with the theme | Background gradient and drifting glow; text, muted text, accent and second-accent colours of every scene; card fill/outline/shadow; caption chip and caption highlight colour (accent2); list/diagram default accent (midnight indigo, paper rose, sunrise amber); map palette; allowed animated-background palettes; cover card gradient. Does NOT change: fonts, layout, code panel (always dark), photos/clips. | `engine/theme.py`, `scenes/style_kit.py:38`, `engine/background.py:28-40` |
| Derived sketch themes [INTERNAL] | `neon` (black sheet, cyan/magenta, inks >= 7:1) and `night` (dark slate, blue/orange). Not selectable as Colors; applied to all cards of a video whose sketch style is neon/night (`plan.look.sketch_style`), with a plain sheet (no glow, no moving background). | `theme.py:42-70`, `renderer.py:103-104`, `canvas.py` background |
| Per-scene accent | `bullets` and `diagram` accept `accent` (8 names) from the planner; contrast-checked per theme. Flow v2 ignores the planner's style/accent and uses a fixed palette per visual style and variant. | `style_kit.py:21-40,107-125`, `scenes/flow_v2.py` PALETTES |
| After creation | Editor `set_meta` can change `theme` (and re-settles the animated background palette) and `captions`. | `engine/edits.py:147-170` |
| Fonts (not theme-dependent) | Inter Regular / SemiBold / Bold for all scene text and captions; DejaVu Sans Mono for code; STIX for equations; Playfair Display Bold for headline cards; Lucide icon font; handwriting for boards (whiteboard slice). No creator choice of font. `CO_{2}`-style markup is drawn as real sub/superscripts. | `engine/canvas.py:15-16`, `engine/assets/fonts/`, `docs/ELEMENT_CODE_MATH.md`, `engine/script_text.py` |
| Availability | [LIVE] all stages. | |

Moving backgrounds behind text scenes (procedural gas/smoke/lava/aurora/mesh/bokeh and pre-rendered 3D loops; `bgAnimated`, `bgLoops` true on qa and prod in stages.json) are chosen once per video by a small model call or by prompt words; see the looks/backgrounds slice. Scene side: full-bleed `image` scenes skip it; neon/night videos never get it. `renderer.py:21-36,160-175`.

---

## 4. Captions (burned-in subtitles)

| Variable | Detail | Source |
|---|---|---|
| Name | "Subtitles" switch (web `Composer.tsx`, apps) = API `captions` (boolean). | `sf_launcher.py:197-200`, `engine/handlers/plan_handler.py` (`plan["captions"]`) |
| Default | `true` (server and app default). Bad type -> 400 "'captions' must be true or false". | same |
| Style | ONE style: a rounded dark chip with the sentence being spoken; words already said are white, the current word is in the theme's second accent colour, words to come are white at 50 %. The chip rises 14 units and fades in 0.18 s, starting 0.08 s before the page's first word. Font Inter SemiBold. No creator choice of caption style, colour, font or position. | `scenes/captions.py:56-121` |
| Word-by-word highlight | Yes (karaoke). Word times come from audio alignment when available, else a proportional estimate. | `timeline.py:~218-224` |
| Paging | Pages break after sentence end (>=3 words) or at the word cap, preferring clause punctuation; a 1-2 word tail joins the previous page. | `captions.py:27-43` |
| Position and size per aspect | 16:9: chip bottom at y=1010 of 1080, 46 px, max width 1480, 11 words/page. 9:16: bottom at y=1600 of 1920 (above the 320-unit platform zone), 58 px, max width 900, centred in x 48-950, 7 words/page. 1:1: bottom 1020, 50 px, 8 words. 4:5: bottom 1290 of 1350, 52 px, 8 words. Non-landscape: max 2 lines, shrinking to 34 px before a third line; a single over-wide word shrinks the page to 24 px then is cut between characters. | `engine/frame.py:20-25`, `captions.py:78-92` |
| Scenes make room | With captions on the content box ends above the caption band (800 / 1385 / 840 / 1080); with captions off scenes get the taller box (1000 / 1670 / 1010 / 1280), so layouts differ slightly with Subtitles off. Photos/clips get a bottom dark scrim (42 % of height landscape, 34 % otherwise) so captions stay legible. | `frame.py:31-33`, `viz_scenes.py` `_scrim` |
| Cartoon layout v2 / sketchboard layout v3 [KNOB] | In 9:16 the captions become ONE line of at most 4 words and end where the platform's zone begins (TikTok/Reels/Shorts: 320 from bottom, 130 right; other: 80). | `engine/cartoon_layout.py:117-131`, `renderer.py:97-100` |
| Dynamic motion style [KNOB] | "Pop captions": 1-3 words at a time, 1.5x the caption size, a spring pop, one accent colour (yellow 255,214,10) on the key word. Latin scripts only; other scripts or a translation row fall back to the calm style. | `engine/dynamic_render.py:39-41,117-130,568-600` |
| Contrast guarantee [KNOB `text_contrast_on`] | The chip opacity and the three word colours are planned from the picture under the chip so every state reaches 4.5:1. | `captions.py:98-104`, `engine/text_contrast.py` |
| Translation line | `translation`: `auto` \| `on` \| `off`. A smaller row (62 % of caption size, min 24 px, max 2 lines then "...") under the captions with the line in the video's main language, for lines spoken in another language. Shows EVEN WHEN captions are off. With it the caption is 90 % size and pages are shorter (8/5/6/6 words). Only in multilingual-conversation plans (`polyglot` switch, on qa and prod). | `captions.py:16-22,124-178`, `renderer.py:200-205`, `engine/plan_langs.py:219-251`, `common/look_choice.py` TRANSLATIONS |
| When captions are absent | `captions:false`; silent (pause) beats (no words); the closing "Made with VideoMK" card; the cover/poster art; a beat that plays the person's own clip with its own speech (no narration). Recording-led videos draw the same caption style from the transcript (other slice). | `timeline.py:93-97,~225`, `cover.py:54-62`, `recording_render.py:12-14` |
| Language of scene text vs captions | Captions are the narration text. Words the scenes draw themselves (ORIGIN, Total, Source:, "Borders as of today", "Image unavailable") are English unless knob `scene_i18n_on` (EN ES FR DE PT IT NL PL FI). Numbers always follow the video language (decimal comma for es fr de it pt nl pl fi). | `engine/scene_i18n.py:17-50`, `engine/numfmt.py:36-45` |
| Availability | [LIVE]. | |

---

## 5. Camera, motion, transitions, text animation

### 5.1 Calm engine (the default; "Motion: Calm")
| Behaviour | Detail | Source |
|---|---|---|
| Transition between scenes | ONE type: a 0.4 s crossfade (smoothstep), capped at 40 % of the incoming scene; the outgoing scene holds its final state. `transition: "none"` is used between consecutive panels of one whiteboard board, for the end card and for recording scenes. No wipes, slides or zoom transitions in calm. Not creator-selectable. | `renderer.py:~39,240-250`, `timeline.py:~234`, `whiteboard_policy.py:959` |
| Video end | Last scene held 1.4 s extra; final 0.7 s fades to black (eased). Then (watermarked plans) a separate "Made with VideoMK / videomk.com" title card is appended (other slice: watermark). | `timeline.py:25`, `renderer.py:~40,247-249`, `timeline.py:87-97` |
| Photo motion (Ken Burns) | `image`: push-in 1.00 -> 1.14 across the scene (eased in-out). The renderer also supports `out`, `left`, `right` but the sanitizer always writes `ken_burns: "in"`. `gallery`: alternating in / left / in / right, zoom to 1.12, 0.6 s dissolve. Own photos shown whole zoom to 1.06. `photo_frame` 5 %. `clip` 1.06 push-in. `slide` max 1.08. | `viz_scenes.py` draw_image/draw_gallery/draw_clip, `plan.py:476`, `_photo_frame.py:17` |
| Headline motion (R190) | Title, quote, kinetic text, definition term, stat/counter figure, section headings, chapter card title, big word: opacity 0->1 with a small rise (25 % of font size, max 36 units), 0.5 s, starting 0.05 s into the scene, lines staggered 0.08 s (max 0.12 s total). Never waits for the voice, never word by word, never half a word. Secondary parts (accent bar, subtitle, attribution) at 0.35 s. | `engine/headline_motion.py:1-55` |
| Reveals tied to the voice | List items, diagram nodes, chart bars/points, timeline events, map places, steps, table rows, gallery cuts, board items appear 0.15 s before the word that names them; min 0.30 s apart; the first part never later than 1.0 s (chart 1.2 s; board beside a character 4.5 s); unnamed items are interpolated. | `engine/sync.py:21-25,146-165,192-246` |
| Part animation | Springs: fade + ease-out-back overshoot (about 0.6 s), connectors draw on, a travelling pulse on diagram edges, a faint drifting dot grid behind lists/diagrams. | `style_kit.py:244-250`, `docs/SCENE_STYLES.md` |
| Easing set | linear, ease-out cubic, ease-in-out cubic, ease-out back, ease-out expo, smoothstep. | `engine/easing.py:18-45` |
| Number count-ups | `stat`, `counter`: start at once from 20 % of the value (or from `from`), ease out over 1.5 s (max 40 % of the scene, min 0.5 s), then hold the exact value. Chart bar values count with the bar. | `easing.py:61-73` |
| Number formatting (numfmt) | English 1,250.5 (grouping from 10,000 or when written grouped); comma languages 1250,5 and 12 345,6 (non-breaking space from 5 digits). Parser reads "3,3" as 3.3, "1.234,5" as 1234.5; ambiguous "1.234" decided by language. | `engine/numfmt.py:1-20,128-140` |
| Text fit guarantee (R408) | All text is shrunk first, then long words broken (hyphen), then cut with "..."; never drawn past its box or the frame. | `engine/text_fit.py:1-20`, `canvas.py` wrap/fit_text |
| Big word over a picture | `word` (<=24 chars, planner's choice, "optional and rare") on image/gallery/clip: white bold, drop shadow, enters 0.4 s after the picture, fades out before the scene ends. Words about the pause ("silence", "pausa", "musique"...) are dropped. With `text_contrast_on` it is moved to the calmest third and gets a local scrim/blur. | `plan.py:484-499`, `viz_scenes.py` `_draw_word` |
| Credit line | Photo/clip credit top-right, 22 px (26 non-landscape), fades in at 0.4 s; with `text_contrast_on` at least 28 px and 90 % ink. | `viz_scenes.py` `_credit_line`, `frame.py:30` |
| Reduced motion | API `reduced_motion: true` (app accessibility setting): forces calm motion and draws visual-style overlays and flow v2 at rest (fade only). | `common/motion_style.py`, `common/style_choice.py:29-43` |

### 5.2 Dynamic motion style ("Motion: Dynamic", experimental)
| Variable | Detail | Source |
|---|---|---|
| Name / API | "Motion: Calm / Dynamic" row; API `motion_style` `calm` \| `dynamic`. Row shown only when `capabilities.motion_style.available`. | `common/motion_style.py:1-40`, `frontend/src/lib/create.ts:42,306`, i18n `cap.motion.*` |
| Availability | [KNOB] `motion_dynamic_enabled`, default FALSE (comment: off in production, switch on for QA by hand). Asking for `dynamic` while off -> 400 ("The dynamic motion style is not available yet"). No credit change. | `common/plans.py:190` |
| What changes | Only picture scenes (`image photo_frame gallery photo_collage`, stock `clip`): pictures shown whole over a blurred copy, camera never still (push, pull, drift left/right), a punch-in landing on each cut (8 % too close, settles in 0.35 s), a pulse on downbeats, cuts snapped to the music's beat grid (120 BPM grid when no music), white flash on cuts (max 0.6 alpha, max 3 per second), vignette, contrast 1.08 and film grain, sticker title labels, pop captions. Scale stays 1.0-1.35. | `engine/dynamic_kit.py:1-45`, `engine/dynamic_render.py:1-12` |
| Transitions | Into a picture scene: `cut` 40 %, `whip` 25 %, `zoom` 25 %, `glitch` 10 % (chosen by a hash of the scene id; glitch at most once per 10 s; scenes under 1 s only cut). Into any other scene: the calm 0.4 s crossfade. | `dynamic_kit.py:350-372`, `dynamic_render.py:623-700` |
| Not changed | Text, charts, boards, maps (drawn by the calm engine); the person's OWN clips (never warped, graded or flashed); recording-led videos. | `dynamic_render.py:8-11`, `renderer.py:122-125` |

### 5.3 Visual style ("Style" row) and overlays
| Variable | Detail | Source |
|---|---|---|
| Name / API | "Style": Auto, Editorial ("Calm and restrained: quiet captions, clean panels"), Documentary ("Name strips on pictures and chapter titles"), Social ("Bold words and stickers, made for short videos"); API `visual_style` `auto` \| `editorial` \| `documentary` \| `social`. | `common/style_choice.py:1-58`, `common/i18n.py:438-439` |
| Availability | [KNOB] `visual_style_on`: QA on, prod off by default. Knob off: the field is accepted and has NO effect; the row is hidden. Price-neutral. Only the real (footage) look with the paper board; never whiteboard, cartoon, neon/night. | `engine/visual_style.py:10,84-95`, `plans.py:244-245` |
| Auto rule (server, no model) | `social` only for 9:16 short-form (under a minute or platform shorts/tiktok/reels); `editorial` for LinkedIn/X and for news, finance, health, biography, comparison, deck, recap, product content types; `documentary` otherwise. A named style is never changed. | `visual_style.py:22-27,60-75` |
| What each adds | Title scene over a backdrop: `left` layout (kicker, title, rule, subtitle bottom-left; editorial, documentary) or `pop` (centred capitals with a highlight chip; social). Lower third on `image`/`clip` from the picture's `alt` label (+ place/date): `plain` line (editorial, max 6 words, one per 25 s), `strap` with accent bar on dark glass (documentary, 8 words, one per 12 s), `chip` sticker (social, 4 words, one per 8 s); min 3 s; never over a big word. Chapter header on the first scene of a chapter: `plate` 2.6 s / `full` 3.0 s / `sticker` 2.0 s. Kicker label above stat/counter/quote/definition ("Key number", "By the numbers", "In their words", "Definition"; en/es, more languages with `scene_i18n_on`; not in social). Glass panel under lists of <=5 items (not in social). | `visual_style.py:29-35`, `engine/style_plan.py:1-40`, `engine/overlays.py:1-45` |
| Planner side | One line added to the prompt asking for a `chapter` title per part and a short specific `alt` label per picture. | `visual_style.py:39-47` |

### 5.4 Other automatic picture layers [KNOB, QA on / prod off by default]
| Layer | Detail | Source |
|---|---|---|
| Real backdrops under text scenes (`text_backdrops_on`) | Under title, quote, stat, counter, definition, kinetic text, bullets, checklist, ranking, versus, table, timeline, steps, chart: a blurred, darkened (max 32 % of white), slowly drifting copy of the video's own nearest photo, else a frame of its own stock clip, else a 3D loop, else a moving dark procedural background; the scene then uses the dark palette even in the paper theme. Never zoomed onto a detail. | `engine/backdrop_plan.py:1-22`, `engine/backdrop.py:1-45` |
| Media invariant (`media_invariant_on`) | No placeholder card ("Image unavailable") is ever drawn; scenes that lost their picture are repaired before render. | `timeline.py:130-135`, `viz_scenes.py` `_placeholder` |
| Flow v2 (`flow_v2_on`) | `diagram` scenes that are a chain, star or loop of 2-8 nodes are drawn as `journey` (winding route), `ribbon` (timeline with era chips), `stairs` (ascending blocks), `radial` (hub or loop), `cards` (story cards, tall/square), `glass` (frosted chips over a backdrop, editorial). Variant chosen from the content (dates in labels, growth words, label length), the aspect and the visual style; a variant whose text does not fit whole is skipped; free graphs keep the old diagram. Planner's `style`/`accent` ignored; decorative icons dropped. | `engine/flow_pick.py:1-22`, `scenes/flow_v2.py:1-22`, `engine/flow_plan.py` |
| Text contrast (`text_contrast_on`) | Big word, credit line, pop texts, captions and cover title get a measured contrast guarantee (soft local scrim, frosted blur where busy). | `engine/text_contrast.py:1-25` |
| Pacing repair (`sourcing_v2_on`) | A stretch of more than 10 s with no picture is repaired from the nearest picture; visual-topic videos of a minute or more are planned at one beat per ~7 s instead of ~10 s. | `timeline.py:249-259`, `plan.py:141-142` |

---

## 6. Titles, lower thirds, end card, cover / poster

| Item | Detail | Creator influence | Source |
|---|---|---|---|
| Video title | Planner writes `title` (<=60 chars; fallback: first 5 words of the narration). Editable later (`set_meta`). | Prompt content; editor. | `plan.py:~741`, `edits.py:147` |
| Title cards | `title` scene (section 2.1); never the opening scene. | Words ("no text cards" is honoured by the planner per menu intro). | |
| Chapter titles | `chapter` on the first beat of a chapter (<=60): listed in the timeline's chapters; drawn on screen only as a `chapter_card` scene (own-photo videos) or as a visual-style chapter header [KNOB]. | Indirect. | `plan.py` `_validate_plan`, `style_plan.py` |
| Lower thirds | Only as visual-style overlays [KNOB] (section 5.3). None in the default prod look. | Style row. | |
| End card | "Made with VideoMK" + "videomk.com", in the video's theme, shape and language, appended by the final stage after the content (not part of the length fit). Depends on the watermark option (other slice). | Watermark setting / plan. | `timeline.py:87-97`, `engine/final_stage.py` |
| Poster (thumbnail in the apps and web player) | Since R379: a FRAME OF THE FINISHED MP4, taken about 20 % in (clamped 2.5-4 s, never past 40 % of a short video); a blank frame is skipped (next candidate +0.75 s, up to 8); no title, no overlay, own aspect, long side <=1280, JPEG <=450 KB. | None directly (no upload or pick of a thumbnail). It follows the video. | `engine/poster_frame.py:1-60,97-102`, `engine/handlers/finalize_handler.py:148-161,244-256` |
| Link-preview card (og image, 1200x630) | Built from the same frame: landscape = frame with title on a bottom scrim and the VideoMK mark; vertical/square = title panel on the left, the frame whole on the right, theme-coloured gradient (paper uses brand ink). Title max 3 lines then ellipsis. JPEG <=280 KB. Used by the share page. | Title only. | `engine/cover.py:198-232`, `poster_frame.py:97-102` |
| Old designed cover | `cover.build`: the first scene in its settled state (<=9 s) + title (scrim layout for photo scenes, ink ribbon for text/board scenes) + mark. Still made by the first render chunk; used only as the fallback when no frame could be taken. | None. | `cover.py:258-290`, `handlers/render_chunk_handler.py:69-80`, `finalize_handler.py:256` |
| Cover as first frames of the MP4 | [SWITCHED OFF] `COVER_IN_FRAME` env, default "0", set nowhere in the stack: the cover would be frame 0 and dissolve into the opening over 0.4 s for openings that are not a photo/clip. | None. | `handlers/timeline_handler.py:283-286`, `cover.py:296-316` |
| Scene posters (editor) | One small (480 px) and one large (1080 px) frame per scene cut from the final MP4 for the editor's scene list. | None. | `engine/scene_posters.py:1-12` |

---

## 7. Pauses and pacing as they affect the picture

| Variable | Detail | Source |
|---|---|---|
| Silent (pause) beat | A beat with empty narration and `hold` seconds: the picture is held with music only, no captions. Allowed scene types: `image gallery clip title quote stat`. Hold clamped 2.5-8 s (default 4); scene never shorter than 2.8 s. | `plan.py:32-33,501-506`, `timeline.py:24` |
| Rules (code) | Never first or last beat, never two in a row, at most 1 in 4 beats (1 in 3 for own-photo videos); a silent beat on another scene type is dropped. | `plan.py:546-562`, `_validate_plan` |
| Rules (planner) | A pause needs a nameable reason (`why`); "most explainers need none"; none in short-form; none in conversations. | `core.py:23`, `snippets.py:82` |
| Breathing around speech | Each spoken scene = 0.40 s lead-in + speech + 0.55 s tail (floors 0.22 / 0.25 when the video would run past the asked length). Reveals are relative to the words, so tightening does not desync them. | `timeline.py:22-23`, `engine/length.py:61` |
| Reaching the asked length | A video is never shorter than asked (+1.0 s margin; +0.4 s under a minute): shortfall is spread as up to 1.6 s extra hold per spoken scene, then longer pauses (to 8 s), then at most 2.5 s on the last scene. So pictures may be held a little longer than the speech. | `timeline.py:32-67` |
| Own-photo videos | Open with 2.5 s and end with 3.5 s of music and pictures only (1.0 / 1.5 s under a minute); real look only. | `v3/director.py:~383-385`, `plan.py:161-162` |
| Beat rate | About one beat (one scene) per 10 s from a minute up (7 s for visual topics with `sourcing_v2_on`), 14 s for own-photo videos; short-form 2 beats at 15 s, 3 at 30 s, 4 at 45 s. Beat narration 6-70 words. | `plan.py:27,141-147` |
| Pauses inside a beat's narration | Not supported (a beat is spoken as one piece). | `docs/PAUSES.md` |
| Creator influence | Words about pacing/mood in the prompt; length; editor ops `set_hold`, `insert` with hold. No Create-time field for pauses. | `edits.py:87-130` |

---

## 8. Feature switches that change the picture (state by stage)

| Switch / knob | Effect | QA | Prod | Source |
|---|---|---|---|---|
| `whiteboard`, `presenters`, `vectorScenes`, `bgAnimated`, `bgLoops`, `polyglot` | Whiteboard look and board scenes; cartoon presenters; cartoon scenes; moving / 3D backgrounds; translation row. | on | on | `backend/stages.json` |
| `planner` | v3 planner (menu-based scene choice). | v3 via deploy flag (not in stages.json; UNKNOWN from repo, deploy script would tell) | v3 (`context.planner`) | `stages.json`, memory note engine-v3-default-on-qa |
| `betaAspects` | "Beta" label on aspects. | UNKNOWN from repo (deploy flag) | 9:16, 1:1, 4:5 | `stages.json` prod context |
| `board_scenes_in_any_video` | Board scenes in normal videos. | on (default true) | on (default true) | `common/plans.py:240` |
| `visual_style_on`, `text_backdrops_on`, `media_invariant_on`, `flow_v2_on`, `maps_v2_on`, `text_contrast_on`, `scene_i18n_on`, `sourcing_v2_on`, `sketchboard_layout_v3_on` | Sections 2.7, 4, 5.3, 5.4. | on by default | OFF by default (stored value may differ: UNKNOWN) | `backend/plans_feature.py:64-78`, `plans.py:241-260,417-435` |
| `motion_dynamic_enabled` | Dynamic motion style. | OFF by default (to be set by hand; UNKNOWN stored value) | OFF | `plans.py:190` |
| `cartoon_layout` (`v1`\|`v2`) | Cartoon layout table and character motion v2; one-line 9:16 captions. | default v1 (stored value UNKNOWN) | v1 | `plans.py:212-213` |
| `COVER_IN_FRAME` | Cover as frame 0. | off | off | `timeline_handler.py:283` |
| `CLIPS_ENABLED` env | `0` removes clip scenes from the (v2) prompt. | default on | default on | `plan.py` (v2 path) |

---

## 9. What the creator can influence, and how

### By words in the prompt (the planner reads the request; these are not guaranteed, except where marked "code")
* Asking for pictures: "many photos", "only photos", "footage", "video clips", "no text cards" -> more image/gallery/clip scenes, fewer cards (menu intro: the request "wins over these defaults"). `v3/prompts/menu.py:70-73`.
* Naming content that maps to a type: a comparison of two things (`versus`), a ranking / top N (`ranking`), steps of a procedure (`steps`), a route or named places (`map`), code to walk through (`code`), a formula (`equation`), a definition (`definition`), shares of a whole (`pie`), a timeline of dates (`timeline`), a quote, a statistic. The planner uses them only when the narration names what they show and the facts are in the notes or the request.
* Supplying your own numbers, quotes, code or dates in the prompt: they may be shown (grounding rule accepts "the person's own request and brief"). `core.py:36`.
* Background wishes (code, regex; EN and ES): "with a purple 3D background" / "con un fondo 3D morado" (also blue, violet, indigo), "warm 3D background" / "fondo 3D cálido" (orange, fire, red), "green" / "verde" (teal, aurora), "light" / "claro" (white, bright), "animated background" / "fondo animado", "still background" / "fondo fijo" / "sin fondo animado". A colour word must sit next to the word background/fondo. These can also set the theme. `engine/background_wish.py:14-58`.
* Look wishes (code, regex; EN and ES): "whiteboard", "pizarra", "cartoon", "dibujos animados", "explained by a fox", "real footage", "sin dibujos"... (looks slice). `common/looks.py` (regexes).
* Language of the prompt: decides the video language (narration slice) and therefore number formatting and, with `scene_i18n_on`, the words scenes draw.
* Length of the video (not of the prompt): under a minute switches to the short-form menu (no diagrams, charts, timelines, maps, code, equations, tables...).
* Not possible by words: choosing a caption style, a font, a transition, a specific list/diagram style or accent (the planner chooses `style`/`accent`; a strongly worded request may sway it but nothing enforces it), a thumbnail.

### By a typed choice (UI control / API field)
| Choice | Field | Effect on the picture |
|---|---|---|
| Colors | `theme` | Section 3. |
| Subtitles | `captions` | Section 4; also changes the content box height. |
| Style (when offered) | `visual_style` | Overlays, title layouts (5.3); flow v2 palette/variant. |
| Motion (when offered) | `motion_style`, `reduced_motion` | 5.2. |
| Format | `aspect`, `resolution`, `platform` | Layout per aspect; platform zones for 9:16 captions in cartoon v2 / sketchboard v3; short-form platform -> social style under Auto. |
| Length | `target_minutes` | Menu (short-form), beat count, map cap. |
| Look, ingredients, cast, sketch style | `look`, `ingredients`, `cast`, `extras`, `sketch_style` | Which scene family is used at all (footage / whiteboard / cartoon / mix); neon/night card theme. Looks slice. |
| Photo density | `max_images_per_minute` (0-10) | Stock photo budget; 0 removes image/gallery/annotated_image. |
| Own media | `media`, `library_media` | Unlocks photo_frame / photo_collage / chapter_card, own clips in `clip`, media slots in presenter. |
| Translation line | `translation` | Section 4. |
| After creation | editor ops `set_scene`, `pick_image`, `set_hold`, `insert`, `delete`, `move`, `set_meta` (title, theme, captions), `set_chapter` | Change any scene's type/props, swap a photo, pauses, theme. `engine/edits.py:77-200` |

### Purely automatic (no creator control)
Scene type per beat; list/diagram style and accent; icon choice; card style of `icons`; flow v2 variant; map mode, projection, camera, labels, locator insets; reveal timing; headline motion; crossfade; Ken Burns direction; photo crop vs whole; text sizes and wrapping; caption paging and position; backdrops under text scenes; lower-third wording (from the planner's `alt`); poster frame; end card; all fallbacks and repairs.

---

## 10. Doc vs code mismatches
1. `docs/RESPONSIVE_LAYOUT.md:3,60` says "every scene is native only for 16:9 ... the 28 elements still to convert render through a framed fallback". Code: every element declares all four aspects (registry listing); no scene uses `draw_framed`. `formats.format_scene_hint` and `check_scene_formats` are no longer called by any planner (`grep` at 7bf8c81c: only their definitions).
2. Same doc gives the 9:16 content box as (72,150,1008,1450) and the caption bottom at y=1670. Code: (72,310,1008,1385) and caption bottom 1600 (`frame.py:21-32`).
3. `docs/ELEMENTS.md:3` "Status: a proposal, nothing built" while 33 elements are live; `ELEMENTS.md:96` describes kinetic text revealing word by word with the narration. Code (R190): whole sentence at once (`text_lists.py`, `headline_motion.py`). The element's own director doc (`Element.doc` of `kinetic_text`, sent to the props stage) still says "The sentence appears word by word with the voice".
4. `docs/ELEMENT_PHOTO_LAYOUTS.md:17` "title reveals word by word"; the `chapter_card` director doc says "the title revealing word by word". Code: line by line (`photo_layouts.py` draw_chapter).
5. `chapter_card` director doc says "Never as the video's first scene (use title)" while the core rule is "beat 1 is never a title". Patched for v3 by a string replace in `v3/prompts/specs.py` FIXES; the registry text itself is unchanged.
6. Planner-facing limits differ from sanitizer limits: diagram nodes "3-7" vs 2-8 accepted, node label "<=26" vs 60, edge label "<=22" vs 40; chart labels "3-7" vs 2-8; timeline events "3-6" vs 2-6 and label "<=55" vs 80 (`specs.py:22-27` vs `plan.py:392-428`, `diagram_fit.py:29-30`).
7. `docs/MAPS.md:5` "at most 3 per video"; with `maps_v2_on` it is 5 / 2 and maps enter short-form (`place_nouns.py`, `plan.py:508-534`). `Element.max_per_video` of `map` is still 3 (`maps.py:424`), overridden in `enforce_elements`.
8. `docs/SHARE_PREVIEWS_2026-11-28.md` describes the poster as the first scene settled + title + mark. Code (R379): the app poster is a bare frame of the finished MP4; only the og card carries title and mark (`poster_frame.py`, `finalize_handler.py:148-161`).
9. `docs/SCENE_STYLES.md` describes the director choosing diagram `style`/`accent`; with `flow_v2_on` those props are ignored for chains, stars and loops (`scenes/flow_v2.py` docstring last rule).
10. `docs/PAUSES.md` lists `set_hold` etc. correctly but predates v3: the v3 beat sheet uses `pause: {hold, why}` (`core.py:16`), not `"narration": "", "hold"` at top level (converted in code).
11. `presenter.py` docstring names five presenters (Inés, David, Priya, Mateo, the Fox); `CAST` has ten (plus five hidden human presenters behind `presenter_humans_on`).
12. `scenes/base.py` SceneCtx comment says language is 'en'/'es'; number style covers es fr de it pt nl pl fi (`numfmt.py:36`).
13. `docs/DESIGN_BAR_2026.md` (in this slice's reading list) is about the app UI, not the video picture; nothing in it describes scenes.
14. `docs/BACKGROUNDS_ANIMATED.md` says the flag is "on in QA only" in its "Wired into the director" section and later "also set for prod" (stages.json at 7bf8c81c: on for both).

## 11. Quality observations (facts, with source)
1. The main checkout the audit was pointed at (`/Users/chleiva/code/videomk`) is 1,151 commits behind `origin/main`; any slice written from it describes 28 Nov, not go-live code. (`git log -1` in that directory vs `origin/main`.)
2. `image` scenes can only ever push in: the sanitizer hard-codes `ken_burns: "in"` and the timeline rebuilds write "in"; the renderer's `out`, `left`, `right` branches are unreachable for image scenes (`plan.py:476`, `timeline.py:~180,~190`, `viz_scenes.py` draw_image).
3. `sync.apply` writes a cue for `stat` (`props["cues"]`), but `draw_stat` ignores it (count starts at once) and `stat_cues` returns fixed times (`sync.py:~236-245`, `text_scenes.py` stat_cues).
4. Subtitles off changes more than the captions: scenes lay out in a taller box, so the same plan looks different (`frame.py:31-33`).
5. The translation row shows with captions off, by design; a creator who turned Subtitles off still gets text at the bottom in a multilingual conversation (`renderer.py:200-205`).
6. A scene that fails validation silently becomes a title card with the first words of its narration; the creator sees a text card where a chart/map/equation was planned, with only a plan warning recorded (`plan.py:593-609`). Under `media_invariant_on` picture scenes are repaired instead, but invalid non-picture props still become cards.
7. Over-budget elements also become title cards (e.g. the 4th `kinetic_text`, the 4th map without maps v2) (`plan.py:535-540`).
8. Visual style kickers are built in English and Spanish only unless `scene_i18n_on` is also on (`style_plan.py` KICKERS vs `scene_i18n.py` KICKERS): a French video with `visual_style_on` but without `scene_i18n_on` would get English kickers.
9. Dynamic pop captions are Latin-only and fall back to calm captions for other scripts or when a translation row exists, so one video can mix caption styles between scenes (`dynamic_render.py:576-577`).
10. `visual_style` is accepted by the API when the knob is off and silently has no effect (by design: no 400), unlike `motion_style: dynamic`, which is refused with a 400 when its knob is off (`style_choice.py:6-7`, `motion_style.py`).
11. `card_style` (photo / illustration / type cards) exists in the engine and reads `plan.look.card_style`, but no request field sets it (`common/templates.py:36` lists it as PLANNED); `default_style` checks the ingredient name `"stock_photos"` while the ingredient ids are `stock_photo` / `stock_video` (`card_style.py:74` vs `common/look_choice.py` INGREDIENTS), so the photo-card default cannot trigger from ingredients.
12. Clip credit/caption text in the 4K framed window uses the clip's `alt` (the planner's second wording of the query) as a visible caption line (`viz_scenes.py` `_draw_clip_framed`), i.e. planner search wording can appear on screen in 4K videos with small footage.
13. A stock clip scene whose narration is longer than 36 words is converted to a still photo of the clip query, which is generic stock wording ("chef chopping vegetables"), not a named subject (`plan.py` `_validate_plan`).
14. The framed fallback (`scenes/formats.py: draw_framed`) and its readability report remain in the renderer but are dead for shipped scenes; only a future element tagged `("16:9",)` would use it.
15. `RENDER_VERSION` is "6"; `docs/TITLES_AND_CLIP_NARRATION_2026-11-28.md` warned that non-landscape margins changed without a bump at the time; later bumps (4, 5, 6) have since invalidated those segments (`timeline.py:27`).
16. Whiteboard-look videos ignore Colors entirely (paper forced) and get no moving background; the web app drops the theme from the request in that case (`create.ts:209`), but an API caller who sends `theme` with `look: whiteboard` gets no error and no effect (`v3/director.py:358-361`).
17. Prod runs with the nine picture knobs of section 8 off by code default, so the prod look and the QA look differ substantially (no overlays, pale backgrounds under text, v1 diagrams and maps, English scene labels, placeholder/title-card fallbacks) unless stored values were flipped; this cannot be confirmed from the repo.
