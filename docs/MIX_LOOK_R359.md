# R359: Mix of real and sketch, sketch style, generous real footage

Owner (1 Dec 2026), from the Create screen's Look picker: "Auto is never unlikely to give me what I want. Sometimes real, sometimes a sketch, sometimes a MIX. For the sketch the user should also set the STYLE. For the real, be generous with the videos and photos."
Design change from the owner (same day): do not add one flat Mix tile. After the look, a second step lets the person pick INGREDIENTS (multi-select); a mix is simply more than one ingredient. Cartoon keeps its own cast step and is never mixed in.
Lead's scope change: the final picker UI is NOT built here (the Create options are being redesigned on branch r362-create-ux). This task is the engine, the typed request fields, the capabilities answer, tests and this contract. The web change is a temporary plain list.

## 1. What the engine could already do (investigation)

| Per scene | How it exists today |
|---|---|
| Real stock footage | `clip` scene (Pexels, Pixabay, NASA, Commons; reviewed from poster frames, strictly verified on 3 frames), a `clip` beat with `clip_queries` (2-4 clips in sequence) (engine/clips.py) |
| Stock photos | `image`, `gallery` (2-6 photos in one beat), `annotated_image` (Openverse + Unsplash, vision review: engine/stock.py) |
| The person's own media | `image` / `gallery` / `clip` / `photo_frame` / `photo_collage` / `chapter_card` with `media` ids |
| Sketch | `whiteboard` scene: hand-drawn board, 1-3 beats per board, items drawn as the narration names them |
| Cartoon | `presenter` / `vector_scene` (only when the cartoon look is selected) |

Can a video mix scene kinds today? Partly. R317 (engine/board_scenes.py) already lets the planner pick `whiteboard` for a beat in a real-look video. What limited it:

1. ONE look per video. `art_direction.decide` returns one recipe; `whiteboard` makes EVERY beat a board (`_enforce_whiteboard`: at least 80 % drawn, a real picture at most once per 30 s, never first or last) and `footage` removes boards unless R317 is on.
2. R317 boards are only seasoning: knob-gated, "about one beat in four" (menu sentence), at most 2 boards a minute, a gap of two scenes, never beat 1, not with the person's own media, not under a minute. Nobody can ASK for them.
3. Nothing chose WHICH beats are drawn except the writer's free choice; there was no policy by content.
4. The sketch STYLE (paper, night, neon: R325 `engine/whiteboard/looks.py`) was reachable only from the recording split layout (`edit.look`); the board element already accepts a per-scene `look` prop, but nothing set it for a normal video (the `plan["look"]` string read in `whiteboard_policy.settle` is overwritten by the art-direction record, so it is dead for normal videos).

## 2. What was built

* `ingredients` (typed list) and `sketch_style` (typed value) in the create request (`common/look_choice.parse`, a bad value is a 400).
* Look semantics: `ingredients == [sketch]` is the whiteboard look; no `sketch` is the real look using only the stock ingredients picked (stock videos only, photos only, ...); `sketch` plus at least one of stock_video, stock_photo, own_media is a MIX (recipe `mix`, planner look "real", recorded as `applied: "mix"`). Nothing picked = today's behaviour exactly (Auto stays the default; a picked list equal to the look's default behaves as today).
* Engine (`engine/art_direction.py`, `engine/board_scenes.py`, `engine/v3/*`): the Direction carries `ingredients`, `mix`, `mix_open`, `sketch_style`. `Case.images` / `Case.clips` follow the stock ingredients (an ingredient left out is not in the menu). For a mix the board entry is offered whatever the R317 knob says (the person asked for it), also with own media, from 60 s.
* Mix policy BY CODE, no new prompt rule (the planner sees the same one board line of R317; the beat sheet is then settled by code):
  * `board_scenes.promote_sheet`: after the writer's rounds, abstract or explanatory beats become `whiteboard` until about 40 % of the beats are sketch (`MIX_TARGET_SHARE`); highest `sketch_score` first (diagram, flowchart, steps, sequence, funnel = 3; timeline, bullets, checklist, definition, icons, matrix, versus = 2; title, stat = 1; plus up to 2 for explanatory words in narration and intent, EN and ES). Concrete types (image, clip, gallery, map, quote, chart and other data types, photo types), pauses and any beat that names the person's own media are never promoted.
  * Mix limits (`excess(..., mix=True)`): at most 55 % boards, at most 2 boards in a row, at least one real scene between groups, the first scene is real unless the topic is explanatory (`art_direction.mix_opens_with_sketch`: the whiteboard policy's own auto kinds, `AUTO_SKILLS` minus `NEVER_SKILLS`).
  * What the writer left over the limits is demoted by code (R317 pattern); boards that cannot be drawn fall back to a normal scene, never a failed video. The record `plan["look"]["mix"]` has sketch share, counts, longest run, how it opens.
* Sketch style: `sketch_style` = paper | night | neon (the three R325 looks, pinned by a test to `edit_split.LOOKS`). Resolution: the person's explicit choice wins, then the director's or the request check's typed hint (`edit.look`, function `art_direction.sketch_style_of(a, hint)`; the request check is not plumbed into plain videos today, the hook is ready), then CODE's default, paper. `art_direction.apply_sketch_style` writes the board element's `look` prop on every board (paper writes nothing: byte-identical to before). Applies to the whiteboard look and to a mix.
* Hand vs pen: the board element already takes `hand` (neat | casual) and `tool` (pen | marker). Not exposed here (not asked; neon draws its own dot pen). It can become a typed `sketch_tool` later with no engine work.
* Experimental: a mix is new engine territory, so `capabilities.looks.ingredients.mix.experimental` is true with a calm line (EN/ES). It is a constant in capabilities, NOT a member of the `experimental_looks` knob (that knob also drives the one-time experimental REFUND, a money flow this task must not touch).
* Pricing class: a mix is priced as the `whiteboard` class (`price_floor.class_for_request`; it draws boards, the dearer step). The floor switch is dark, so no price moves today. No credit charge was changed.
* Short videos: a mix needs 60 s (the short-form menu has no board entry). Under that the video is made with the real ingredients only and the answer says why (`reason: mix_too_short`, note EN/ES).

## 3. Contract for the UI (apps, web, and the r362 Create redesign)

Everything the UI shows comes from `GET capabilities`; nothing is hard-coded.

### Request fields (create/generate and `brief` options; also stored in the draft options)

| Field | Type | Allowed | Default | Notes |
|---|---|---|---|---|
| `look` | string | auto, real, whiteboard, cartoon | auto (send nothing) | unchanged. `ingredients` sent with `look` auto or missing chooses the look: `["sketch"]` = whiteboard, anything else = real |
| `ingredients` | list of string | any of `stock_video`, `stock_photo`, `own_media`, `sketch` (1 to 4, no repeats) | not sent | only with `real` or `whiteboard` (400 with `cartoon`). Send ONLY when the person picked. Server order is canonical. `own_media` is added when media is attached and dropped when none is |
| `sketch_style` | string | `paper`, `night`, `neon` (`auto` = not sent) | not sent (code picks paper) | only with look `whiteboard` or an `ingredients` list containing `sketch` (400 otherwise). Send only when the person picked |

Invalid values are HTTP 400 with a message naming the allowed values. Cartoon is never an ingredient and never mixed.

### Capabilities: `capabilities.looks`

* `look.options[]`: each tile now has `ingredients: true|false` (true for `real` and `whiteboard`: show the second step under that tile, as the cast is shown under cartoon).
* `ingredients`:
  * `param` "ingredients", `default` "auto", `looks` ["real","whiteboard"], `title`, `note` (EN/ES), `min` 1
  * `defaults`: `{"real": ["stock_video","stock_photo","own_media"], "whiteboard": ["sketch"]}`: who is ON when the step opens (the UI shows these ticked; nothing is sent until the person changes something)
  * `options[]`: `{id, label, note, available, requires, locked_with_media, needs_media, style_param}` for stock_video, stock_photo, own_media, sketch. `available` false = dim it (sketch needs the server's whiteboard switch). `locked_with_media` (own_media): ON and not removable while media is attached; show it off and disabled when nothing is attached (`needs_media`). `style_param` on sketch names the field of its style row.
  * `mix`: `{available, experimental: true, min_seconds: 60, note, needs}`. Show the small Experimental tag and `note` while sketch and at least one other ingredient are ticked. `available` false (no sketchboard, or the plan's longest video under 60 s): dim the sketch ingredient's mix, the server falls back to real with a note.
  * Last ingredient cannot be turned off (min 1).
* `sketch_style`: `{param, default: "paper", title, options[{id,label,note}] (paper, night, neon), shown_when: {looks:["whiteboard"], ingredients:["sketch"]}}`. Show the row under the Whiteboard tile and whenever `sketch` is ticked.
* Answers of `brief` / `generate` `look` object: `chosen` (the tile), `applied` ("mix" for a mix, else real / whiteboard / cartoon), `recipe` ("mix"), `ingredients`, `sketch_style` (when sketch is in), `reason` (`mix_too_short`, `not_available`, ...), `note`. The older keys stay (`style` is "real" for a mix).
* A video record's `look.applied` can be "mix" (and `look.ingredients`, `look.sketch_style`): show the label "Mix" (EN) / "Mezcla" (ES) or the ingredients; unknown ids must never break a screen.

### Strings (EN / ES), all server-provided through capabilities

| id | EN | ES |
|---|---|---|
| title | What goes in your video | Qué lleva tu video |
| note | Pick one or more. Sketch with real footage or photos makes a mix. | Elige uno o más. Boceto con video o fotos reales hace una mezcla. |
| stock_video | Stock videos / Real footage from our library | Videos de archivo / Video real de nuestra biblioteca |
| stock_photo | Stock photos / Real photographs from our library | Fotos de archivo / Fotografías reales de nuestra biblioteca |
| own_media | Your photos and videos / On when you attach media | Tus fotos y videos / Activo si adjuntas archivos |
| sketch | Sketchboard / Drawn by hand as it is explained | Pizarra de bocetos / Dibujada a mano mientras se explica |
| mix note | Mix is experimental: real pictures for what you can see, sketches for how it works. | La mezcla es experimental: imágenes reales para lo que se ve, bocetos para cómo funciona. |
| style title | Sketch style | Estilo del boceto |
| paper | Paper / Marker on white paper | Papel / Marcador sobre papel blanco |
| night | Night / Light ink on a dark board | Noche / Tinta clara sobre pizarra oscura |
| neon | Neon / Glowing lines on black | Neón / Líneas brillantes sobre negro |
| mix_too_short (note) | A mix of sketches and real pictures needs 60 s or more, so this video uses the real pictures only. | Una mezcla de bocetos e imágenes reales necesita 60 s o más, así que este video usa solo imágenes reales. |

States for the phone agent: step hidden under Auto and Cartoon; under Real the defaults are stock_video + stock_photo + own_media ticked; under Whiteboard sketch ticked and the style row shown; ticking sketch under Real shows the style row and the Experimental line; unticking everything is blocked; own_media locked on while media is attached; nothing is sent until the person changes a default.

### Temporary web UI

`frontend/src/components/app/LookPicker.tsx` shows a plain checkbox list and a plain radio list under Real/Whiteboard. TEMPORARY: marked in the code; the r362 one-sheet Create design replaces it. Data layer (`lib/looks.ts`: `ingredientsOf`, `toggleIngredient`, `chooseSketchStyle`, `lookRequest`) is the part to keep.

## 4. Generosity for real footage and photos

How the engine fetches today (engine/clips.py, engine/stock.py, engine/plan.py):

* Footage: up to 3 wordings (`query_variants`) searched on Pexels, Pixabay, NASA, Commons; pool of 12 candidates (`MAX_CANDIDATES`) with the too-short ones removed first; one Haiku review picks from poster frames; then at most 3 candidates (best first) are downloaded, normalised and strictly verified on 3 frames (`VERIFY_MIN_SCORE` 7 of 10, fails closed). Log line `clip <id> failed verification for <query>: <score>/10: <reason>`; when all fail the beat gets a photo. Footage shorter than 75 % of the scene is not used; at most 20 s per clip; a montage has up to 4 clips.
* Photos: Openverse + Unsplash, up to 12 candidates kept, the reviewer is shown the first 6 whose thumbnails load (`MAX_REVIEW_CANDIDATES`); a video may carry at most 10 stock photos per minute (`MAX_IMAGES_PER_MINUTE`, a gallery counts one per picture). The planner may use at most 50 % clip beats.
* Data on verification: the repo and docs hold no distribution of saved verification scores (two tracker rows show a 3/10 and a 4/10 rejection, both genuinely wrong). So the threshold change is NOT made by default; the knob exists and the lead can read the next QA logs (`failed verification ... N/10`) before moving it. The checker's own scale says 7-8 is "clearly that subject or a close fitting view" and 4-6 "loosely related or generic", so 6 is the only sensible relaxation; 5 and below let in generic footage.

Five runtime knobs (`common/plans.py`, travel to the plan step through `ai_knobs` like the R308 knobs, no deploy; `plans_admin.py config set <knob> <value>`). Code defaults are today's numbers (0 = off): nothing changes until the lead sets them. Proposed values:

| Knob | Today | Proposed | Effect |
|---|---|---|---|
| `stock_clip_pool` | 12 | 18 | more footage candidates per review (the strict verify throws many away) |
| `stock_clip_tries` | 3 | 5 | more downloads and strict checks per scene before a photo replaces the clip |
| `stock_verify_min_score` | 7 | 6 (only after reading the next QA logs) | lets "clearly related" footage through; never raises |
| `stock_photo_pool` | 6 | 9 | the reviewer sees more photos per picture |
| `stock_images_per_minute` | 10 | 14 | more stock photographs per minute (more galleries and images) |

Extra cost per video minute (estimate from list prices, NOT measured live: Haiku 5.5 is USD 0.10 in / 0.50 out per million tokens, a thumbnail about 350 tokens, a 3-frame verify about 0.0002 USD; Lambda seconds for a download plus transcode about 0.0005 USD):

* clip pool 12 to 18: +6 thumbnails per review, about +0.0008 USD per footage scene; with about 4 footage scenes a minute about +0.003.
* clip tries 3 to 5: only when the first three fail; each extra try about 0.0007 USD (download, transcode, verify); about +0.002 a minute at a 30 % failure rate.
* photo pool 6 to 9: +3 thumbnails per photo about +0.0004 USD; at 10 to 14 photos a minute about +0.005.
* photos per minute 10 to 14: 4 more photos a minute at about 0.002 USD each (review, download, ingest) about +0.008.
* verify score 7 to 6: no extra call (it keeps clips that were being thrown away); it also saves the photo fallback.
* Total at the proposed values: about USD 0.02 per video minute, about 7 % of the whiteboard class P90 (0.29 per started minute at 1080p); the real class has no measured row, but its cost is below the whiteboard one, so the share stays under 10 %. It does not move the P90 cost class on its own; render cost does not grow with the number of distinct clips (it follows duration). The R358 pricing rule: this is far under one credit's cost cover (about USD 0.15), so it is absorbed by the typical margin and needs no new charge; the lead should re-run `margin_report.py` on the first QA week with the knobs on (the 0.02 should show as +0.02 in `cost_usd`). No credit charge and no knob in AWS was changed.

## 5. What must be deployed

* Backend lambdas (capabilities, sf_launcher validation, plan step and engine layer): the new fields and engine paths need a deploy of the stack that ships `common` and `engine`. Until then the apps see no `ingredients` or `sketch_style` and behave as today.
* Knobs: new keys in `plans.KNOBS` (default 0 = off); after deploy `plans_admin.py config set stock_clip_pool 18` etc., no further deploy.
* Phones: the iOS and Android agents build the step from section 3; web is a temporary list.
* Not needed: any change to a prompt, an AWS knob default, a credit price, an app-side string table.
