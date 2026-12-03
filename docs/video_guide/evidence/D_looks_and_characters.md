# Slice D: Looks, characters (cast), conversations, languages per character, backgrounds, art direction

## Summary (5 lines)
1. A video has ONE look, decided before the script is written and then enforced scene by scene: Auto, Real, Whiteboard (sketchboard) or Cartoon, plus (new, R359) a Mix of real pictures and sketch boards. Recipes: `footage`, `whiteboard`, `presenter`, `conversation`, `presenter_board`, `conversation_board`, `mix`.
2. Cartoon is SELECTED IN THE FORM ONLY (owner rules R319/R323): no prompt word and no Auto decision ever makes a cartoon video; Auto today chooses only between real footage and whiteboard. Cartoon carries the "Experimental" tag (knob `experimental_looks`, default `cartoon`).
3. The cartoon cast is 10 characters (4 people, 6 animals; 5 more "human presenters" hidden behind a knob); 1 character presents, 2 or 3 hold a conversation (min 20 s), each may speak its own language (9 languages, min 20 s / 30 s, translation line auto/on/off; API only, no client control found).
4. Backgrounds (still, 6 procedural animated styles, pre-rendered 3D gas loops) are picked by the director per video or asked for in the prompt; whiteboard ignores them, cartoon covers them with a backdrop. Details in Part B below.
5. Stage state: `backend/stages.json` on origin/main has ALL look switches ON for both `qa` and `prod` (whiteboard, presenters, vectorScenes, bgAnimated, bgLoops, polyglot, 9 languages). Finer behaviour is governed by runtime knobs whose live values cannot be read without AWS (defaults are given).

## READ THIS FIRST: which code was read
* The working checkout `/Users/chleiva/code/videomk` is a DETACHED HEAD at `e8297175` (28 Nov 2026), 1151 commits behind `origin/main` (`7bf8c81c`, "R449: evidence index", 3 Dec 2026). Its `backend/stages.json` still shows prod WITHOUT whiteboard/presenters/cartoon; its `look_choice.py` still adapts every look to "real" when photos are attached; its engine still lets words ("explained by a fox") make a cartoon. All of that is OUT OF DATE.
* Everything below was read from `origin/main` as checked out at `/private/tmp/vmk-deploy-qa` (same commit `7bf8c81c`). File:line citations refer to that tree. Paths are relative to the repo root.
* Deploy state (is `7bf8c81c` what runs on qa/prod?) cannot be verified read-only. Tracker rows for R317/R319/R323/R359 still say "not deployed / in progress" (docs/REQUIREMENTS_TRACKER.csv rows 315, 317, 321, 352) although the code is merged; treat "LIVE" below as "live in the code of main with the stage switches on".
* Tags: [LIVE] creator can use it, [SWITCHED OFF] code exists but a switch/knob is off by default, [INTERNAL] automatic only, [PLANNED] doc only.

---

# 1. The look: one choice per video

## 1.1 The field `look` (the Look picker) [LIVE]
| | |
|---|---|
| Creator label | "Look" pill; tiles Auto / Real / Whiteboard / Cartoon (ES: Auto / Real / Pizarra / Animado). Tile notes: "Picked for your topic", "Photos and footage", "Drawn by hand", "Characters explain it" (ES: "Elegido según tu tema", "Fotos y video", "Dibujado a mano", "Personajes lo explican"). `common/i18n.py:426-428,467,935-937,976` |
| API | `look` in `POST /users/{user}/videos/generate` (and in `options` of `brief`). Values `auto`, `real`, `whiteboard`, `cartoon`; aliases `presenters` and `characters` = `cartoon`. `common/look_choice.py:22-23` |
| UI | Web: `frontend/src/components/app/LookPicker.tsx` (one popover/sheet with the four picture tiles; rules in `frontend/src/lib/looks.ts`). iOS: `LookPickerSheet.swift`. Android: `LookPicker.kt`. All three read the tiles from `capabilities.looks.look.options` (label, note, preview JPEG, `available`, `allowed`, `with_deck`, `min_seconds`, `best_aspects`, `cast`, `ingredients`, `honours`, `extras`, `experimental`). `common/look_choice.py:351-390` |
| Default | `auto` (nothing stored when auto). Server: `look_choice.parse` leaves it out. `look_choice.py:128-212` |
| Implied look | Sending `cast` or `extras` without `look` (or with auto) = `cartoon`; sending `ingredients` without `look` = `whiteboard` if only `sketch`, else `real`. `look_choice.py:185-196` |
| Bad values | HTTP 400, nothing charged: "'look' must be one of: auto, real, whiteboard, cartoon"; "'cast' is only for the look 'cartoon'"; "'extras' [...] are not available with the look '...'"; "'ingredients' are only for the looks 'real' and 'whiteboard'"; "'sketch_style' is only for the whiteboard look or a look with the 'sketch' ingredient". `look_choice.py:128-212` |
| Enforced | Yes. `capabilities.looks.look.enforced = true`. The engine checks the written plan and converts any scene that breaks the look (`engine/art_direction.py:941` `enforce`); the count is stored as `look.repaired`. A chosen look never fails a video. |
| Min length | 15 s for every look (`MIN_SECONDS`, `look_choice.py:32`); a tile is `allowed: false` only when the plan's longest video is shorter. A conversation needs 20 s, a mix 60 s, three languages 30 s. |
| Plan gating | None: `requires_plan` is always null (`look_choice.py:372`). |
| Price | Cross-slice (pricing): knob `price_floor` (default `off`, `common/plans.py:140`) prices requests by class whiteboard 3 / cartoon 2 / real 2 credits per minute and, when on, also stops Auto from picking whiteboard unless the request was priced as whiteboard (`common/price_floor.py:38,113-125,158-169`). Live value UNKNOWN (runtime knob; `scripts/plans_admin.py config get`). |
| What the creator is told | `brief` and the 202 of `generate` carry `look` = {chosen, applied, enforced, recipe, cast, extras, reason, ingredients?, sketch_style?, languages?} and `note` (one sentence) when adapted. The finished video record carries `look` = {chosen, applied, recipe, cast, extras, why, by ("you"/"words"/"auto"), share, repaired, reason} (`art_direction.py:981`, `engine/handlers/plan_handler.py:201`). `why` sentences: see 1.6. |

## 1.2 Real (`look: "real"`, recipe `footage`) [LIVE]
* What it looks like: stock photographs and stock video clips, with the engine's own titles, lists, charts, maps and diagrams, under one background and type treatment. No cartoon scene, no character, anywhere. Since R317 a real-look video of a minute or more may also contain a few hand-drawn board scenes (see Part W, "board scenes in any video"; knob `board_scenes_in_any_video`, default True, `common/plans.py:240`; limits in `engine/board_scenes.py:26-35`: at most 25 % of the beats, 2 board beats a minute, 12 in a video, 1 to 3 in a row, 2 other scenes between boards, never with own media / a deck).
* Enforcement: every cartoon or character scene, and (unless boards are offered) every whiteboard scene, is converted to an ordinary scene that shows the same thing (`art_direction.py:708-713`, `as_real` :661). Required share 100 % (`MIN_SHARE`, :26).
* Ways to choose it: tile Real; `look: "real"`; legacy `style: "real"`; words (list in section 6.2). Words for "real" win over whiteboard and cartoon words (`common/looks.py:88-100`).
* Best aspects: all four. Second step: ingredients (1.5).
* With the creator's photos/videos: this is the photo/clip story (see section 7).

## 1.3 Whiteboard / sketchboard (`look: "whiteboard"`, recipe `whiteboard`) [LIVE]
* What it looks like: the whole video is drawn and written by a marker on a board in time with the narration (full description in Part W). Theme is forced to paper (light); the moving background and the Colors option do not apply (`HONOURS["whiteboard"] = []`, `look_choice.py:39`).
* Enforcement (`art_direction.py:716-752`): every scene is a board. Exception: a real picture (image, gallery, clip) may stay when it is clearly the better way to show a moment: at most one per 30 s (`PICTURE_EVERY_S`), never the first or last scene, never two in a row, and boards must keep at least 80 % of the time. Everything else (lists, charts, titles) is redrawn as a board with the same narration (`as_board` :582; a chart becomes a hand-drawn bar chart, a list a numbered written list, a picture's subject is drawn if the drawing library has it by name).
* Ways to choose it: tile Whiteboard; `look: "whiteboard"`; legacy `style: "whiteboard"`; words (section 6.2); Auto may pick it (1.6); a person's FIRST video on a stage with `firstVideoPolicy` gets it by default (section 1.8).
* Best aspects: 16:9 and 1:1 (`BEST_ASPECTS`, `look_choice.py:34`); all four are accepted (tall layouts exist, Part W).
* Second step: ingredients (default `sketch` only) and sketch style paper / night / neon (1.5).
* Chosen look overrides the topic policy: "a whiteboard video about a city is made as asked" (docs/CREATE_API.md "Video look"); only Auto is limited by topic.
* Needs server switch `WHITEBOARD` (on for qa and prod, `backend/stages.json`). Without it: applied `auto`, reason `not_available`, note "The Whiteboard look is coming soon here, so we chose the look for this video." (`look_choice.py:257-258`, `i18n.py:492`).

## 1.4 Cartoon (`look: "cartoon"`, recipes `presenter`, `conversation`, `presenter_board`, `conversation_board`) [LIVE, labelled Experimental]
* What it looks like: one to three cartoon characters stand in a cartoon backdrop (a setting from the vector catalog, or a drawn meadow/beach ground) beside the content: a card with a heading and up to 4 points, a small chart, a picture, the creator's own photo or video on a screen, or (extra `board`) a hand-drawn board. The character speaks the narration in its own voice with gestures and mouth movement (Part B).
* Enforcement (`art_direction.py:834-938`, constants :26-31): every scene is a `presenter` scene; at most 20 % of the time (`BACKDROP_ONLY_SHARE`) may be full-screen cartoon scenes without a character, never first or last, never two in a row, and only backdrops of the offered set; at least 80 % of the time a character is on screen. Anything else the writer produced (photo, clip, list, chart) is converted to "character beside that content". One character always stands on the left (`p["side"] = "left"`).
* Ways to choose it: ONLY form fields: tile Cartoon / `look: "cartoon"` (or alias), a `cast` list, `extras: ["board"]`, legacy `style: "cartoon"`, legacy `presenter: "<character id>"` (`art_direction.py:119-166` `asked`, `cartoon_selected`). Words never select it (R323). Auto never selects it (R319: `art_direction.py:239-241,360-362`). A cartoon or character scene that still reaches a non-cartoon plan is replaced and logged `CARTOON_NOT_ASKED_DROPPED` (:169-186).
* A chosen cartoon is made for any topic, news included ("the look FIELD does", `looks.py:221`).
* Best aspects: 16:9, 1:1, 4:5 (9:16 accepted; whole figures in a row).
* Experimental: tile and finished video carry the tag "Experimental" and the line "Cartoon is experimental. Results can vary." / "Animado es experimental. Los resultados pueden variar." (knob `experimental_looks`, default `["cartoon"]`, `common/plans.py:203`, `common/experimental.py`, `i18n.py:468,977`). One-time credits back for an unhappy experimental result: knob `experimental_refund_on`, default False (`plans.py:205-206`, 14 days). Normal credits are charged.
* Needs server switch `PRESENTERS` (the tile) and `VECTOR_SCENES` (catalog backdrops); without `WHITEBOARD` the board extra is dropped with reason `not_available`. All on for qa and prod.
* Layout/motion knobs (Part B): `cartoon_layout` v1/v2 (default v1, `plans.py:213`), `cartoon_media_layout` hero/classic.

## 1.5 Second step of Real and Whiteboard: ingredients, sketch style, Mix (R359) [LIVE in API and web/Android; see Part W for depth]
| Item | Detail |
|---|---|
| `ingredients` (label "What goes in your video" / "Qué lleva tu video") | List of `stock_video` ("Stock videos"), `stock_photo` ("Stock photos"), `own_media` ("Your photos and videos", on and locked whenever media is attached, dropped when nothing is attached), `sketch` ("Sketchboard"). Defaults shown: Real = stock_video + stock_photo + own_media; Whiteboard = sketch. `look_choice.py:48-66,393-405`; `i18n.py:430-435` |
| What the combination means | sketch only = whiteboard look; no sketch = real look limited to the stock kinds picked; sketch + at least one real ingredient = MIX (`applied: "mix"`, recipe `mix`): one timeline of real scenes and sketch boards, decided scene by scene by code (`engine/board_scenes.py:38-45`: target 40 % boards, max 55 %, max 2 boards in a row, at least one real scene between groups; a video about "how/why" opens with a sketch, others open on a real picture: `art_direction.py:291-294`). `look_choice.py:268-289`, `art_direction.py:297-317` |
| Mix limits | Needs 60 s (`MIX_MIN_SECONDS`): shorter = real ingredients only, reason `mix_too_short`, note "A mix of sketches and real pictures needs 60 s or more, so this video uses the real pictures only." Needs `WHITEBOARD`. Marked `experimental: true` in capabilities with note "Mix is experimental: real pictures for what you can see, sketches for how it works." Cartoon is never an ingredient. |
| `sketch_style` (label "Sketch style" / "Estilo del boceto") | `paper` ("Marker on white paper"), `night` ("Light ink on a dark board"), `neon` ("Glowing lines on black"); `auto`/absent = code default `paper`. The code has a slot for a typed hint (aliases dark/slate = night, lightboard/glass = neon, white = paper) but no caller passes one for a generated video (`art_direction.py:304,344`), so no prompt word selects night or neon; the aliases are a 400 on the API field (Part W, V18b). Only with whiteboard or the sketch ingredient, else 400. `look_choice.py:50-51,70-77,179-194`; `art_direction.py:283-288,1020`; `i18n.py:464-465` |
| Clients | Web LookPicker shows both (marked "TEMPORARY plain list" in `LookPicker.tsx`). Android has both (`VideoSettingsSheet.kt`, `CreateSettingsV2.kt`, `GenerateBody.kt`). iOS: `ingredients` appears in `VideoSettingsSheet.swift`/`CreateModel.swift`; `sketch_style` appears only in `TemplatesViews.swift` (no picker control found). |

## 1.6 Auto (`look: "auto"` or nothing) [LIVE]
One decision per video, before writing (`engine/art_direction.py:320-364` `decide`, called from `engine/v3/director.py:245`). Order:
1. A deck: always `footage` ("Made from your slides." / "Hecho con tus diapositivas."). If another look was chosen: reason `deck`, note "Made from your slides: the {look} look is not used with a presentation."
2. Own photos or videos attached and no other look chosen: `footage`, the photo/clip story ("Made from your own photos." / "Hecho con tus propias fotos.").
3. A look chosen by a field, or real/whiteboard asked in words: that look (sections 1.2 to 1.5). `by` = "you" or "words"; `why` = "You chose this look." / "You asked for this look in your request." (ES: "Elegiste este estilo." / "Pediste este estilo en tu solicitud.").
4. Otherwise the candidates (`art_direction.py:231-259`):
   * always `footage`;
   * `whiteboard` only when ALL hold: switch on; the producer's kind of video is one of explainer-education, science-wonder, tutorial-howto, finance-business, health-wellbeing, kids-family and none of news-explainer, product-marketing, history-story, mystery-true-crime, biography-profile, deck-explainer, photo-memories, recap-summary, travel-places (`whiteboard_policy.py:28-29`); the request is not a current-events one (web research mode); no media, no deck; the look is not held (`options.auto_hold`: experimental looks, and with `price_floor` on every look with a price floor that the request was not priced as); the creator did NOT choose Colors (`theme` midnight/paper/sunrise) and did NOT ask for a moving or 3D background in words (R197: Auto only picks a look that can show the choice, `_honouring_choices` :251-259);
   * never any cartoon recipe (R319).
5. One candidate: no model call. Two: one small model call picks with a one-sentence reason (max 18 words, in EN or ES; prompt `AUTO_SYSTEM` :205-214: footage "right for real things, adult and professional audiences"; whiteboard "right for HOW something works or WHY"; "when two fit, prefer the one that shows the subject most truthfully"). Inputs: the request, kind of video, audience and tone from the brief answers, platform, length. Two failed calls = `footage`.
6. Default reasons shown as `look.why`: "Real pictures tell this topic best." / "A process like this is clearest drawn step by step." / "A topic about real events is shown with real pictures." / mix: "Real pictures for what you can see, sketches for how it works." (ES in `art_direction.py:220-223`).
What the creator sees: the video's Info shows `look.why` with `by: "auto"` (docs/CREATE_API.md "The video record"). The recipes `presenter`, `conversation`, `presenter_board` still have WHY texts and exist in capabilities, but Auto can no longer produce them.
[INTERNAL] Under Auto, a real-look video can still get board scenes (R317) because that is a scene choice of the planner inside limits, not a look.

## 1.7 Legacy fields that still work [LIVE, older apps]
| Field | Values | What it does today |
|---|---|---|
| `style` | `auto`, `real`, `whiteboard`, `cartoon` (400 otherwise, `sf_launcher.py:218-222`) | `real` / `whiteboard` = the same as `look`. `cartoon` = the cartoon LOOK (a presenter in every scene); here, and only here, the prompt words are read for the cast, a conversation, three, and a board (`art_direction.py:140-149`). `look` wins when both are sent. Capabilities `looks.style` still lists it with the old labels "Auto / Illustrated / Real / Whiteboard" (`capabilities_api.py:82-87`). |
| `presenter` | `auto`, `none`, or one of the ten ids (hidden humans only with the knob) (`sf_launcher.py:231-236`, `presenter_policy.py:83,111-116`) | An id = cartoon look with that one character (`art_direction.py:133-135`). `none`: with `look: cartoon` and no cast, the words are not read for names; with `style: cartoon` it cancels the cartoon (the request falls through to Auto, `art_direction.py:140`). Capabilities `looks.presenter` lists the option and the cast with 112 px faces (`capabilities_api.py:100-118`). |

## 1.8 First-video policy changes the look [LIVE where the stage has `firstVideoPolicy`; cross-slice]
`common/first_video.py:30-34,231-252`: a person's first video (no finished/making video yet), with no media, no deck, no look choice and a length of 45 s or less, is settled as a 30 s video in the SKETCH look (`FIRST_LOOK = "whiteboard"`) unless the request's words ask for another look or whiteboard is listed as experimental; the one-tap second video (`from_video`) repeats the idea in the other look (real). On for both stages: `qa` by stage name and `prod` by `firstVideoPolicy: true` in `backend/stages.json` (`backend/backend_stack.py:172-178`). The module docstring and the stack comment still say "QA only, production unchanged". It is set as `options["style"] = "whiteboard"` (`first_video.py:252-253`), so the record shows the look as chosen ("You asked for this look in your request."), not as Auto.

---

# 2. The cast (cartoon look)

## 2.1 `cast` field and the cast picker [LIVE]
| | |
|---|---|
| Label | "Characters" pill / faces under the Cartoon tile; "Auto: We pick for you. Or choose up to 3." (ES "Elegimos por ti. O elige hasta 3."); from 2 ticked: "They talk it through." (ES "Lo conversan.") `i18n.py:484-485,991-992` |
| API | `cast`: `"auto"` or a list of 1 to 3 DIFFERENT ids; an entry may be `{"id": "fox", "language": "fr"}`. A single string id is a 400 (send `["fox"]`). `look_choice.py:142-166` |
| Default | `auto`: `presenter_policy.cast` picks by topic (2.3) |
| Clients | Web, iOS, Android show faces from `capabilities.looks.cast.members` (id, name, role, kind person/animal, topic, 112 px thumbnail, languages). Web dims the other faces at 3. |
| 1 character | Recipe `presenter`: in every scene, speaks the whole narration in the first person; greets and asks the video's question in the first scene; sums up and says goodbye in the last. Content beside it: heading (max 48 chars) + 0 to 4 points (max 60 chars each, each appears as it is said), or a small chart (2 to 5 labels), or one picture. Ordinal words (first, second, third), contrasts (but, on the other hand) and pointing words (look, this, here) become gestures. `art_direction.py:501-545` |
| 2 or 3 characters | Recipe `conversation`: all on screen together for the whole video; the script is a dialogue between exactly those characters, no narrator; ONE line per scene of 8 to 18 words; about one line per 6 seconds (`conversation_beats = max(4, seconds/6)`, :497); never the same speaker three lines in a row; roles in order of the cast: 1st "asks the questions a curious viewer would ask", 2nd "explains, patiently and concretely", 3rd "adds an everyday example or a gentle joke" (`ROLES` :36); they use each other's names; content is shown about every second line, a line that shows nothing new keeps what is on the card (`talk`/`held`); first line greets and asks, last line sums up and they say goodbye. Each character has its own voice; if the writer did not write a dialogue the engine deals the lines out in turn (:845-875). |
| Minimum length | Conversation: 20 s. Shorter: the FIRST character presents alone; reason `too_short`; note "One character presents. A conversation needs 20 s or more." (`look_choice.py:33,260-261`, `art_direction.py:348-349`, `i18n.py:495`) |
| Places | One character: with 2+ suitable backdrops and 6+ scenes the place changes (at most 3 places, each at least 3 scenes: `STRETCH_MIN/FROM` :754-755). A conversation stays in one place until it has 10+ scenes, then changes place ONCE at a chapter break (`TWO_PLACE_FROM = 10`, :766-830). |
| Board extra | `extras: ["board"]`, label "Characters explain at a board" / "Los personajes explican en una pizarra", note "A board beside them is drawn by hand as they speak." Recipes `presenter_board` / `conversation_board`: the content beside the character(s) is the whiteboard renderer's board, 4 to 7 items per scene, at most 8 (`BOARD_MAX_ITEMS`), drawn in time with the speaker's words; the characters do not draw it. Needs `WHITEBOARD`. Web/iOS/Android show it as a switch when `available`. `art_direction.py:31,507-517,989-1016` |
| Cast auto + words | With `look: cartoon` and no cast, characters the prompt puts in front of the camera still win: "a fox and a bear explain how bees make honey", "explained by an owl", "un zorro y un oso explican ..." (`named_cast` :100-116; subject before an explaining verb, or after "explained/presented/narrated/hosted/told/taught by", "explicado/presentado/narrado/contado por"). An animal that is only the topic ("how bears hibernate") is not cast. |
| Auto conversation | With `look: cartoon`, cast auto and nobody named: 2 characters when the video is 30 s or more AND the kind of video is kids-family or funny-light; else 1 (`art_direction.py:347`). |

## 2.2 The ten characters (`engine/presenter_policy.py:38-83`, topics `look_choice.py:36`)
| id | Name | Role EN / ES | Kind | Topic label (picker) | Voice gender | English voice (first, second) | Other languages (first choice order) | Automatic casting words |
|---|---|---|---|---|---|---|---|---|
| ines | Inés | Teacher / Profesora | person | Learning / Aprender | female | Ruth, Danielle | es Lupe, Mia, Lucia; de Vicki, Tina; pt Camila, Carolina | default person for everything else; kinds explainer-education, science-wonder, history-story, finance-business, inspiration-motivation, listicle-ranking |
| david | David | Engineer / Ingeniero | person | Technology / Tecnología | male | Matthew, Stephen | es Carlos, Pedro, Andrés, Sergio | software, code, app, computer, internet, website, algorithm, robot, engineer, technology, tech, data, ai, machine learning; código, programa, computador, ordenador, tecnolog*, ingenier*, algoritmo, inteligencia artificial; kind coding-tutorial |
| priya | Priya | Doctor / Doctora | person | Health / Salud | female | Kiara (Indian English), Danielle | es as Inés; de Tina, Vicki; pt Camila, Carolina | health, doctor, medicine, vaccine, body, heart, brain, sleep, exercise, vitamin, immune, disease, virus, bacteria; salud, médic*, medicina, vacuna, cuerpo, corazón, cerebro, sueño, ejercicio, vitamina, enfermedad; kind health-wellbeing |
| mateo | Mateo | Chef / Chef | person | Food / Cocina | male | Stephen, Matthew | es as David | recipe, cook, kitchen, food, bake, bread, pasta, pizza, soup, ingredient, meal, chef, dish; receta, cocina, comida, hornear, pan, sopa, ingrediente, plato |
| fox | Fox | Guide for children / Guía para niños | animal | For children / Para niños | female | Joanna, Salli | es Lupe...; de Vicki, Tina; pt Carolina, Camila | kids, children, child, toddler, preschool, N-year-olds; niños, niñas, infantil, peques; kinds kids-family, funny-light (default animal) |
| owl | Otto | Owl professor / Búho profesor | animal | Science and history / Ciencia e historia | male | Brian (British), Matthew | es Carlos... | learn*, school, homework, lesson, science, experiment, history, ancient, maths, numbers, planet, space, star, dinosaur (+ES) |
| bear | Bruno | Caring bear / Oso cariñoso | animal | Feelings and bedtime / Emociones y hora de dormir | male | Stephen, Matthew | es Carlos... | health, feelings, emotions, worry, sad, angry, afraid, calm, bedtime, sleep, teeth, wash hands, doctor, dentist, kindness, friendship (+ES) |
| cat | Mika | Curious cat / Gata curiosa | animal | How things work / Cómo funcionan las cosas | female | Olivia (Australian), Salli | es Lupe...; de Vicki, Tina; pt Carolina, Camila | technology, computer, robot, internet, coding, app, machine, engine, electricity, battery, gadget, invention, phone, "how ... works" (+ES) |
| parrot | Paco | Travelling parrot / Loro viajero | animal | Travel and languages / Viajes e idiomas | male | Nate, Matthew | es Carlos... | language, spanish, english, french, vocabulary, alphabet, travel, trip, country, cities, flag, fun facts, did you know (+ES) |
| turtle | Tula | Wise turtle / Tortuga sabia | animal | Nature / Naturaleza | female | Amy (British), Ruth | es Lupe...; de Tina, Vicki; pt Camila, Carolina | nature, sea, ocean, beach, river, forest, jungle, plant, tree, recycl*, environment, step-by-step, how to (+ES) |

Hidden extra cast [SWITCHED OFF in production by default]: five "human presenters" for serious presentations: amara (Executive host, f), elena (Senior analyst, f, senior), daniel (Keynote speaker, m), kenji (Product lead, m), samuel (Mentor, m, glasses and beard). Accepted in `cast` / `presenter` only while knob `presenter_humans_on` is on (stage default from `PLANS_PRESENTER_HUMANS_DEFAULT`: "1" on QA, "0" in production per the module docstring); never cast automatically, never matched by words; `HIDDEN = True` (`common/presenter_humans.py`, `common/plans.py:254,424-425`, `presenter_policy.py:86-91`).

## 2.3 Automatic casting (cast `auto`) [INTERNAL] (`presenter_policy.py:129-148`)
1. Children's or fun video (kind kids-family / funny-light, or the fox's words in the request): the first ANIMAL whose topic words are in the request, tested in the order bear, cat, parrot, turtle, owl; if none: the parrot in a Spanish children's video, the fox everywhere else.
2. Every other video gets a PERSON: by topic words in the order chef, doctor, engineer; then by kind of video (engineer, doctor, teacher); else Inés the teacher.
3. Partners for a conversation (`art_direction.py:34-35,189-201`): fox+owl, owl+fox, bear+fox, cat+owl, parrot+turtle, turtle+parrot, Inés+David, David+Inés, Priya+Inés, Mateo+Priya. Third: fox/owl add bear, bear adds owl, cat/parrot add fox, turtle adds owl, Inés/David add Priya, Priya adds David, Mateo adds Inés. People are never mixed with animals unless the creator names them so.

## 2.4 Voices of the characters [INTERNAL] (`presenter_policy.py:151-185`, `art_direction.py:855-875`)
* The narrator voice of a cartoon video IS the character's voice; a `voice` chosen elsewhere does not apply to a conversation (each character gets its own; cross-slice: voices).
* English: the hand-picked voice above, the same for every viewer (second choice when two characters share a first choice).
* Other languages: a voice of the character's gender, not already taken by another character, of ONE regional variant for the whole cast (the viewer's region; R297 `cast_locale`), lively before steady, then the character's own order. Example in code comments: Latin America Lupe and Carlos, Spain Lucia and Sergio. If the variant has no free voice of that gender a voice is REUSED rather than taken from another variant. A language with no voice of the gender gives the other gender (Dutch, Polish, Finnish have women only).

---

# 3. Characters that speak different languages (polyglot)

| | |
|---|---|
| Availability | Server switch `POLYGLOT` (on for qa and prod in `backend/stages.json`); languages from `VIDEO_LANGUAGES` = en, es, fr, de, it, pt, nl, pl, fi on both stages. [LIVE in the API]. No client control found: no `cast_languages`, `{id, language}` or `translation` in `frontend/src`, `mobile/ios`, `mobile/android` (grep), so today it is reachable by API and by prompt words inside a cartoon-selected video only. Capabilities publishes everything needed (`looks.cast.languages`, `members[].languages`). |
| Field | `cast: ["fox", {"id": "bear", "language": "de"}]`; normalised to ids plus `cast_languages {bear: "de"}`. `language: "auto"`/absent = the video's main language. `look_choice.py:142-166` |
| Requirements | Cartoon look selected + 2 or 3 characters + 20 s (2 languages) / 30 s (3 languages: `LANGUAGE_MIN_SECONDS`, `look_choice.py:44`). The video keeps ONE main language (title, description, end card, translation line). |
| Languages and voices (generative Polly voices in `engine/voice_data.py`) | en: 13 women, 8 men. es: women Lucia (es-ES), Mia (es-MX), Lupe (es-US); men Sergio (es-ES), Andrés (es-MX), Carlos, Pedro (es-US). fr: women Isabelle (fr-BE), Gabrielle (fr-CA), Ambre, Céline, Léa (fr-FR); men Liam (fr-CA), Florian, Rémi (fr-FR). de: women Hannah (de-AT), Sabrina (de-CH), Tina, Vicki (de-DE); men Daniel, Lennart. it: women Beatrice, Bianca; man Lorenzo. pt: women Camila, Carolina (pt-BR); man Leo. nl: women Lisa (nl-BE), Laura (nl-NL); no man. pl: women Ewa, Ola; no man. fi: woman Suvi only. |
| Women-only languages | nl, pl, fi (`WOMEN_ONLY`). When the app assigns languages they go to women characters first (`polyglot.py:236-241`); a man's character that gets one speaks with a woman's voice and the note says "{language} has only women's voices here, so {character} speaks it with a woman's voice." Capabilities marks them `women_only: true` and per member `voices: 0` + note. |
| Who decides the languages | 1) The form (`cast_languages`) always wins (`polyglot.py:139-146`, `by: "form"`). 2) Else words in the prompt, ONLY inside a cartoon-selected video (`engine/v3/director.py:239`): a language name within four words of a character word ("a French fox", "the fox speaks French", "un zorro francés"), `by: "words"` (`polyglot.py:76-106`). 3) Else a general cue ("different languages", "each in their own language", "in three languages", "multilingual", "bilingual"; ES "idiomas diferentes", "cada uno en su idioma", "bilingüe"; also FR/DE/IT/PT/NL/PL/FI phrases: full regex `common/lang_names.py:78-93`) or two+ language names: one small model call confirms it is a conversation and not a topic about languages; with no language named the app picks in the order en, es, fr, de, it, pt, nl, pl, fi minus the main language (`by: "app"`) and says "You asked for different languages without choosing them, so we chose: {pairs}." |
| Line length | Each character's lines are sized to its language's speech rate for a 6 s line (French about 3.0 words/s, Finnish 1.9; `plan_langs.py:272`), 75 % to 120 % of that; what is written on screen for a line is in the speaker's language. `polyglot.py:321-350` |
| `translation` field | `auto` (default): a smaller row under each line NOT in the main language, shown even when `captions` is false. `on`: under every line that has a translation different from the line itself. `off`: never. Labels "Automatic / Always show / Hide" (ES "Automática / Mostrar siempre / Ocultar"). Bad value = 400. `plan_langs.py:225-246`, `look_choice.py:167-171`, `i18n.py:488` |
| Repairs | After writing, each line's language is checked and wrong-language lines are rewritten; voices are recast per language; an audit lists mismatches in `plan.polyglot.audit` (`plan_langs.py:87-222`). |
| Fallbacks (never a refusal; the video is made in one language) | `look.languages.reason` + note: `not_available` "Characters that speak their own language are coming soon here, so everyone speaks the video's language."; `needs_cartoon` "Characters speak their own language only in the cartoon look, so the video is made in one language."; `needs_two` "One character cannot take turns with itself, so the video is made in one language. Choose two or three characters."; `too_short` "Three languages need 30 s or more, so two characters speak their own language and the third speaks the video's." (`look_choice.py:297-315`, `i18n.py:505-508`). Engine-side notes (`polyglot.note.*`, `i18n.py:496-504`): `reduced` "A video has at most 3 languages, so these were left out: ...", `unavailable` "Not available yet, so left out: ..." (e.g. a "Japanese owl"), `phrasebook` "Each character speaks one language. One character saying the same words in several languages is coming soon.", `women_voice`, `app_chose`, `needs_cartoon`, `needs_two`, `too_short`, `say_languages`. |
| 400s | A `language` not in the stage's list ("the language of 'bear' must be one of: ..."), an object with keys other than id/language, the same id twice. |
| With own photos | `polyglot.bind(..., photos=True)` drops the languages (`polyglot.py:265-268`) and the v3 director does not even run the polyglot step when photos are attached (`v3/director.py:239`): a cartoon video with the creator's photos is made in one language (note code `needs_cartoon`). |

---

# 6. Words in the prompt that select or alter a look, and priority

## 6.1 Priority (highest first)
1. Safety and plan limits (other slices). A deck (always its own slides).
2. Form fields: `look` (+ `cast`, `extras`, `ingredients`, `sketch_style`) > legacy `style` / `presenter` (`look` wins when both are sent: `look_choice.from_legacy`, `look_choice.py:216-223`).
3. Words for REAL, then words for WHITEBOARD (only when no field chose a look). `by: "words"`.
4. First-video policy (sketch) where active and nothing above applied.
5. Auto (footage or whiteboard).
Words NEVER select cartoon, characters, a presenter or a multilingual conversation; inside a cartoon selected in the form, words still choose WHO (cast), HOW MANY (conversation / three; legacy `style` path only), a BOARD (legacy `style` path only) and the LANGUAGES per character.

## 6.2 The actual word lists (copied from `backend/lambdas/common/looks.py:61-86`; English and Spanish only)
REAL (`_REAL_RE`), wins over everything else in words:
```
real (footage|video(s)|photo(s)|photograph(s)|pictures|images) | stock (footage|video(s)) | photo-realistic / photorealistic / photo realistic | live-action / live action | documentary footage
no (cartoon(s)|animation(s)|illustration(s)) | (don't|dont|do not|without) [use|using|any] (cartoon(s)|illustration(s)|animation(s))
imágenes reales | foto(s) reales | metraje real | vídeo(s) real(es) | sin (dibujos|caricaturas|animaciones|ilustraciones) | no (uses|quiero) (dibujos|caricaturas)
```
WHITEBOARD (`_WHITEBOARD_RE`; identical to `engine/whiteboard_policy._WISH_RE`):
```
whiteboard / white board [-style| video| animation| look| explainer] | draw(n) [it|this] on a (whiteboard|board) | hand-drawn (video|style|explainer|animation|look)
marker (drawing(s)|sketch(es)) | doodle (video|style) | sketch(ed) (video|style|explainer)
(estilo|tipo|en|como|sobre un(a)) [de] pizarra / pizarrón [blanca/o] | pizarra blanca | vídeo de pizarra | dibujado/a a mano | dibujo(s) a mano | estilo [de] boceto
```
Words that forbid the whiteboard for Auto in the older policy (`whiteboard_policy._NOT_RE`, :25-26; note: `whiteboard_policy.decide` is no longer called by the v3 director, so only the "real" words above have effect today): "no whiteboard", "no hand-drawn", "no drawings", "don't/without (use) whiteboard/drawings", "sin pizarra", "sin dibujos".
CARTOON (`_CARTOON_RE`): read only to REPORT the wish; never changes the video. If the stage has the look the answer's note is "Made as {a narrated explainer with animated backgrounds}. For a cartoon video, choose the Cartoon style." (ES "... Para un video de dibujos animados, elige el estilo Animado."), `looks.py:218-220`, `i18n.py:518,1025`:
```
cartoon(s) | cartoony | cartoon-style | illustrated (style|video|scene(s)|look) | in an illustrated | flat illustration(s) | animated (cartoon|illustration(s)|scene(s) in a flat)
dibujo(s) animado(s) | caricatura(s) | estilo [de] (dibujo(s)|cartoon|animación|ilustrado/a|ilustración) | ilustraciones animadas
```
CHARACTERS (`_CHARACTERS_RE`, `_ANIMAL`, :69-81): reported as wish `characters`, listed in `adapted`, NO note where the stage has the look ("with a cat" is usually the topic). Patterns: "(animated|cartoon|talking|drawn) [x] (characters|people|avatar|mascot|presenter|host|<animal>)", "character(s) (explain|present|talk|tell|narrate|host)...", "(with|using|featuring|by) [a|some|the] [animated|cartoon|talking|friendly|funny|cute] (presenter|host|mascot|avatar|character)", "(explained|presented|narrated|hosted|told) by [a|the|some|two] ... (character|presenter|mascot|avatar|teacher|engineer|doctor|chef|<animal>)", "<animal> (explains|presents|hosts)", ES "personaje(s) (animados|de dibujos|que explican/hablan/presentan/cuentan|explicando|hablando|presentando)", "(con|usando) [un/una/...] (presentador(a/es)|personajes|mascotas|avatar(es)|animales animados|animales que hablan)", "(explicado|presentado|narrado|contado) por ... (personaje|presentador|mascota|profesor(a)|maestro/a|ingeniero/a|doctor(a)|médico/a|chef|cocinero/a|<animal>)", "animales animados", "muñeco(s) animado(s)"; or an animal of the cast named at the very END of the request ("..., with an owl", "..., con un búho"). Animals: animal(s), fox, owl, bear, cat, dog, parrot, turtle, rabbit, bunny, penguin, monkey, lion; zorro/a, búho, lechuza, oso/a, gato/a, perro/a, loro, tortuga, conejo/a, pingüino, mono, león.
NO CHARACTERS (`_NO_CHARACTERS_RE` :82): "no presenter(s)/character(s)/host(s)/mascot(s)", "without (a|any) ...", "sin presentador(a/es)/personaje(s)/mascota(s)".
Character names in words (`PRESENTER_WORDS` :104-106), used for the cast inside a selected cartoon and for language pairing: fox: fox, zorro/a. owl: owl, búho, lechuza. bear: bear, oso/a, osito/a. cat: cat, kitten, gato/a, gatito/a. parrot: parrot, macaw, loro, lorito/a, papagayo, guacamayo/a. turtle: turtle, tortoise, tortuga. ines: teacher, professor, profesor(a), maestro/a. david: engineer, programmer, developer, ingeniero/a, programador(a). priya: doctor(a), scientist, médico/a, científico/a. mateo: chef, cook, cocinero/a.
Conversation / three / board words (`art_direction.py:40-44`; read ONLY on the legacy `style: "cartoon"` path, :140-149): conversation, dialogue, talking to each other, talk(ing) to/with each other, chat(ting) about/with, discuss(ing), multiple characters, several characters, (two|three|2|3) [x] (characters|friends|animals|presenters|hosts), character(s) talking; conversación, diálogo, hablando entre, conversando, charlando, varios personajes, (dos|tres) [x] (personajes|amigos|animales|presentadores). Three: three, 3, tres. Board: on a (white)board, with a (white)board, draw(s/ing) (it) on/as, sketch(es/ing), hand-drawn, en una/la pizarra, con (una) pizarra, dibuja/dibujan/dibujando, boceto.
NEWS words (`_NEWS_RE` :84): news, headline(s), breaking, current event(s), what's/is/has happening/happened, this week('s), latest on/about/in/from; noticias, titulares, actualidad, última hora, qué está pasando / ha pasado / pasó, esta semana. Effect today: a WHITEBOARD wish in words on a news request is adapted in the pre-check answer ("Made as {base}: the whiteboard look is not used for news and real events.", `looks.py:209-216`); see Quality observation Q3 for the mismatch with the engine.
Background words: Part B. Sketch-style words: Part W. Language words: section 3.
Other languages: the look words exist in English and Spanish only (the request check model's own reading, `clean_model_look`, can add a `whiteboard` wish from any language: `looks.py:161-165,193-194`); the multilingual cue exists in nine languages.

## 6.3 What is Experimental or switched off
| Thing | State |
|---|---|
| Cartoon look | Live, tagged Experimental (knob `experimental_looks` default `cartoon`; empty removes the tag). Auto never picks it. One-time refund knob `experimental_refund_on` default False. |
| Mix (sketch + real) | Live in API/web/Android, `experimental: true` in capabilities (hard-coded, `look_choice.py:405`). |
| Human presenters (amara, elena, daniel, kenji, samuel) | Hidden; knob `presenter_humans_on` (QA default on, production default off per code comments). |
| Cartoon layout v2 / motion v2 | Knob `cartoon_layout` default `v1`. |
| Board scenes in a normal video | Knob `board_scenes_in_any_video` default True. |
| Cartoon scenes sprinkled into Auto videos (old 20/40/60 % shares) | No longer reachable: `vector_policy.decide` is called only for a cartoon-look video (`art_direction.py:382-385`). |
| A presenter in "about one scene in three" of a normal video (old PRESENTERS behaviour) | No longer reachable: `presenter_policy.decide` has no caller; a presenter exists only as the cartoon look (every scene). |
| Per-character languages | Live server-side (API); no client UI found. |
| 3D avatars | See Part B (doc only). |

---

# 7. Looks combined with the creator's photos, a deck, or own video clips
| The creator gives | Auto | Real | Whiteboard | Cartoon |
|---|---|---|---|---|
| Photos and/or video clips (R246: "any look takes your media"; `capabilities.looks.looks_with_media: true`, every tile `with_photos: true`) | Stays the real photo/clip story (`footage`, "Made from your own photos."); Auto offers nothing else; no board scenes are added (R317 excludes own media) | The photo/clip story; `own_media` ingredient on and locked; with `own_media_only: true` no stock is used (other slice) | The look is KEPT (no more "own_photos" adaptation). Enforcement still allows a real picture only once per 30 s, never first/last, 80 % boards, so most attached media cannot be full-screen scenes (see Part W for how media is placed; and Q6). Choosing `sketch` + `own_media` makes a MIX instead (60 s+), where the creator's beats are never turned into boards | The look is KEPT: the creator's photo or video is shown on the "screen"/board beside the character(s), all photos of a gallery in sequence (`art_direction.py:619-660`); a silent moment of own media keeps a character beside it (:880); the cartoon world stays behind consecutive media scenes ("hero stage", Part B). Per-character languages are dropped with photos |
| A deck (PowerPoint/PDF) | The deck video (`footage`) | Same | NOT applied: `applied: "real"`, reason `deck`, note "Made from your slides: the Whiteboard look is not used with a presentation." Tiles have `with_deck: false` (clients grey/hide them) | NOT applied, same note with "Cartoon" |
| Nothing | sections 1.6 / 1.8 | 1.2 | 1.3 | 1.4 |
Notes: a deck and photos together are a 400 (docs/CREATE_API.md deck section; other slice). The old reason code `own_photos` and its sentences ("Made from your photos: the {look} look is not used with your own photos.", `i18n.py:493`) are no longer produced by `look_choice.resolve` (`look_choice.py:257-258`). The pre-check note for a whiteboard wish IN WORDS still uses `*_photos` texts but only for a deck now (`looks.py:201`).


---

# PART W (topics 4 and 7, whiteboard side): the whiteboard / sketchboard look, sketch styles, ingredients and Mix, board scenes

## Whiteboard / sketchboard look and the Mix look: everything a creator can vary (baseline 3 Dec 2026)

Source of truth: origin/main 7bf8c81c, read at /private/tmp/vmk-deploy-qa. All paths are relative to the repo root; line numbers are from that checkout. Read-only work: nothing was run except two pure-python reads (the drawing index JSON, and `common.looks.wishes` on test phrases). No video was made, so anything marked "not verified by a run" is read from code only.

Tags: [LIVE] reachable by a creator today on a stage that has it; [SWITCHED OFF] code exists, a switch keeps it off; [INTERNAL] decided by code, no creator control; [PLANNED] described in docs, not in code.

Names: the product calls this look "Whiteboard" (EN) / "Pizarra" (ES) on the look tile (`common/i18n.py:428`, `:937`), "Sketchboard" / "Pizarra de bocetos" as an ingredient (`common/i18n.py:434`, `:943`), and "Sketch" on the phone and web V2 tiles (`frontend/src/lib/createV2.ts:90`). The scene type in a plan is always `whiteboard`.

Stage switches that matter here (`backend/stages.json`): `whiteboard: true` on qa (line 22) and prod (line 54); it becomes the env `WHITEBOARD=1` (`backend/backend_stack.py:370-376`, `:646`, `:765`). Prod runs `planner: v3` (line 60); everything below describes the v3 planner path (`backend/lambdas/engine/v3/`).

---

## 1. The whiteboard look: what the viewer sees

### V1. Look = Whiteboard (the whole video drawn) [LIVE]
- Name: tile "Whiteboard" / "Pizarra", note "Drawn by hand" / "Dibujado a mano". API: `look: "whiteboard"`; older field `style: "whiteboard"` still accepted (`common/look_choice.py:216-223`); `ingredients: ["sketch"]` alone is the same thing (`common/look_choice.py:185-186`, `:189-190`).
- How set: web (look tile, `frontend/src/components/app/LookPicker.tsx`; V2 sheet tile "sketch", `frontend/src/lib/createV2.ts:92`), iOS and Android (tile `.sketch`, `mobile/ios/VideoMK/VideoSettingsSheet.swift:199`, `mobile/android/.../ui/VideoSettingsSheet.kt:121`), API field, prompt words (section 7), or Auto (section 7).
- Values: on or off for the whole video.
- Default: off; `look` defaults to `auto` (`common/look_choice.py:380`).
- What it changes: every narrated beat is a board that a marker draws and writes on while the narrator speaks. No stock photos, no clips, no chart scenes: text beats the planner wrote as title, bullets, stat, quote are rewritten as boards (`backend/lambdas/engine/whiteboard_policy.py:232-261`, `:1306-1342`). At least 80 % of the running time must be boards (`backend/lambdas/engine/art_direction.py:26`).
- Limits: shortest video 15 s (`common/look_choice.py:32`); "best" shapes advertised are 16:9 and 1:1 only, though all four shapes are accepted (`common/look_choice.py:34`, element formats `backend/lambdas/engine/scenes/elements/whiteboard.py:483`). Not available with a deck (section 8). A cartoon cast cannot be combined (`cast` is a 400 unless the look is cartoon, `common/look_choice.py:197-198`).
- Availability: qa ON, prod ON (stages.json 22, 54). With the switch off the choice is accepted and the video is made as Auto with `reason: not_available` (`common/look_choice.py:259-260`).
- Source: `common/look_choice.py:22-53`, `engine/art_direction.py:343-344`, `engine/whiteboard_policy.py:1-12`.

### V2. The sheet (paper) and what surrounds it [INTERNAL, follows V18]
- Paper style: off-white sheet RGB (251, 249, 244) (`engine/whiteboard/board.py:27`). The board is the content area above the caption band; the rest of the frame is the same paper (`engine/scenes/elements/whiteboard.py:263-276`).
- No moving or 3D background is ever drawn behind a board; the capabilities answer tells the apps to hide Colors and Background for this look (`common/look_choice.py:39`, `HONOURS["whiteboard"] = []`).

### V3. Theme forced to paper [INTERNAL]
- A whiteboard video's theme is set to `paper` by code, whatever Colors the creator chose (`engine/whiteboard_policy.py:264`, `:1320`). Captions and the closing card are therefore light.
- Interaction under Auto: if the creator chose a Colors theme (`midnight`, `paper`, `sunrise`), Auto is not allowed to pick whiteboard at all, so the color choice is never dropped (`engine/art_direction.py:251-259`). Note that this includes choosing `paper`.
- With sketch style night or neon (V18) the video's cards and captions use the dark sketch theme instead (`engine/theme.py:47-70`, `engine/renderer.py:103-104`).

### V4. The pen on screen: a marker, never a hand [INTERNAL]
- Paper and night: a drawn whiteboard marker (seen from above, held as by a right hand, barrel going down-right, colored band in the ink color) follows the growing end of each line (`engine/whiteboard/board.py:282-330`). No human hand or arm is ever shown; there is no hand asset and no switch for one.
- Neon: a steady bright dot with a halo instead of a marker (`engine/whiteboard/looks.py:38`, `:100-118`).
- `hand` in code means the HANDWRITING style, not a hand (V6). R325's "hand only if used by the product" is not built [PLANNED] (`docs/REQUIREMENTS_TRACKER.csv` row R325).
- No pen sound. A "marker lands" tap exists in the sound-effects library, which is off on both stages (`common/plans.py:262-263`, knob `sfx_library_on` default False).

### V5. Ink colors [INTERNAL: the planner picks, the creator cannot]
- Plan ink names and their paper colors (`engine/whiteboard/spec.py:47`, `engine/whiteboard/board.py:17-21`): black (26,26,30), blue (33,118,199), red (222,74,52), orange (240,150,30), green (52,150,80), purple (124,77,190), grey (110,116,126). Drawings also carry pastel fills (yellow, blue, green, brown, grey: `board.py:22-26`).
- The planner is told only black, blue, red, orange, green for writing; blue, red, orange, green, grey for arrows; red, blue, green, orange for marks (`engine/v3/prompts/whiteboard.py`, ITEMS block). The cleaner also accepts purple and grey ink and a highlight in yellow, green, pink, orange (`engine/scenes/elements/whiteboard.py:28`, `:214`).
- Default: black writing; marks added by the engine alternate red and blue (`engine/whiteboard_policy.py:421`) or blue, red, green (`:922`).
- No creator setting. A prompt such as "use green ink" has no dedicated code path; it only reaches the planner as part of the request text.

### V6. Handwriting style `hand`: neat | casual [INTERNAL, effectively unreachable]
- `neat` = font Patrick Hand; `casual` = font Caveat, slanted, 22 % larger, faster (`engine/whiteboard/hand.py:21-25`). Both SIL OFL.
- Default `neat` (`engine/scenes/elements/whiteboard.py:314`). The cleaner accepts `hand` per item and per board (`:179`, `:229`), but no prompt text ever tells the planner the field exists (grep of `engine/v3/prompts/whiteboard.py`, `engine/whiteboard_policy.py`), and no API field or UI sets it. `docs/MIX_LOOK_R359.md` section 2 confirms: "Not exposed here".
- Only Latin letters have real pen strokes (en, es, fr, de, it, pt, nl, pl, fi). Any other sign is written from the font with a left-to-right hatch (`engine/whiteboard/hand.py:44-49`).

### V7. Writing tool `tool`: marker | pen [INTERNAL: the planner picks]
- `marker`: thick (width 20), slower; `pen`: fine (width 9), quick; a `highlighter` (width 78) exists in the table but the cleaner only lets `pen` and `marker` through (`engine/whiteboard/hand.py:26-30`, `engine/scenes/elements/whiteboard.py:179`).
- Default marker. The planner is told: marker for titles and lists, pen "only for the small labels beside drawings" (`engine/v3/prompts/whiteboard.py` RULES).

### V8. What can be on a board (item kinds) [INTERNAL: the planner writes them from the script]
The planner gives meaning, never coordinates (`engine/v3/prompts/whiteboard.py` ROLE). Kinds (`engine/scenes/elements/whiteboard.py:24-36`, `:84-232`):
- `draw`: a drawing from the library (section 2). Sizes xs, s, m, l, xl; default l.
- `write`: 1 to 4 words, a number or a short formula; up to 5 lines, 70 characters a line; markup `^{2}`, `_{2}`, `\frac{a}{b}`, `->`. Sizes xs to xl, default m. Letter sizes 80 / 94 / 120 / 158 / 206 board units, never under 76 (4.7 % of the frame's shorter side) (`engine/whiteboard/spec.py:42-43`).
- `chart`: `bars` or `line`, drawn by hand; 2 to 6 non-negative values (the prompt says 2 to 5), labels cut at 28 characters (`whiteboard.py:33-35`, `:108-126`).
- `connect`: arrow, wavy, dashed, line (line is accepted, not in the prompt).
- `mark`: underline, double_underline, circle, box, tick, cross, cross_out, highlight (cross_out accepted, not in the prompt).
- Caps per beat: 20 items, 9 drawings + texts + charts, at least 1 (`whiteboard.py:32`). An empty board is refused and the beat falls back to a title card (`:224-225`, `:466-468`).

### V9. Zones: where things go [INTERNAL]
- A 3x3 grid: top-left, top, top-right, left, centre, right, bottom-left, bottom, bottom-right; plus wide zones top-row, middle-row, bottom-row, the `-wide` pairs, columns, `full`, and more (`engine/scenes/elements/whiteboard.py:24-26`).
- Rule taught to the planner: one drawing or text per zone for the whole board; a label goes `near` its drawing (below, above, left, right) and needs no zone; at least 7 of 9 zones used by the end of a board.
- A taken zone: the engine moves the thing to a free zone of the same shape (`engine/whiteboard_policy.py:448-487`).

### V10. Wide vs tall layout, by aspect [LIVE through the Shape setting; INTERNAL otherwise]
- 16:9: planner told "flow from left to right, the title on top, results and numbers along the bottom".
- 9:16 and 4:5: "THIS VIDEO IS TALL ... titles and lists go in a full-width zone; every written text is 1 to 3 words per line; arrange the flow from top to bottom" (`engine/v3/prompts/whiteboard.py` SHAPE_TALL, SHAPE_WIDE; `engine/whiteboard_policy.py:107-110`).
- 1:1: no shape sentence at all.
- The grid is 3x3 in every shape; a board at least 1.2 times taller than wide lets empty rows and columns shrink more (`engine/whiteboard/spec.py:115-117`). `docs/WHITEBOARD.md` "Limits" calls tall videos the weakest.

### V11. How many beats share a board, and how full it gets [INTERNAL]
- Target taught to the planner: a board is one finished picture holding 8 to 12 drawings and phrases, on screen about 15 to 20 s; two consecutive beats share a board (three when short); N beats make about N/2 boards; each beat 7 to 10 items.
- Enforced by code when the script is final (`compose`, `engine/whiteboard_policy.py:268-269`, `:509-576`): at most 3 beats, 12 drawings + texts, 66 narration words per board; a board with fewer than 8 things or 40 words is "not full", so the next beat is kept on it even if the planner started a new one; the closing beat stays on the last board when it has fewer than 4 things.
- A beat that writes its own title (a text in `top-row`) always starts a new board (`:502-506`, `:532-534`).
- A beat whose things would overlap or leave the shared board gets its own board (`:555-567`).

### V12. Drawing in time with the words (`say`) [INTERNAL]
- Every item is tied to one narration word (`say`); the item is FINISHED 0.15 s after that word starts (`engine/whiteboard/spec.py:10-11`, `:705`, `:717`; `engine/scenes/elements/whiteboard.py:37`, `:309`). A written item with no `say` is tied to its own last word (`whiteboard.py:195-196`).
- The pen is already working before the word: about 2.2 s for a drawing, 3.0 s for a chart, 1.2 s for writing, 0.9 s for an arrow, 0.5 s for a mark (`engine/whiteboard_policy.py:869`). When squeezed, earlier items finish sooner and the pen goes up to 1.6x faster (`spec.py:699-700`); with spare time a drawing is drawn up to 2.6x slower (max 3.2 s) and writing up to 1.8x slower (`spec.py:45`, `:727`).
- Order: items are re-sorted into the order the narrator names them; a tie to a word that was cut moves to a nearby word or is dropped (`retie`, `whiteboard_policy.py:294-367`).
- The very first thing of the video (the first board's title) starts drawing at 0.15 s, not on its word (`whiteboard_policy.py:866`, `:859`).

### V13. Rest marks: the pen never rests long [INTERNAL]
- Before the voice exists: where 5 or more words pass with nothing drawn, an emphasis mark (underline, circle, tick, box, double underline in turn) is added on the last unmarked thing, at most 3 per gap (`keep_busy`, `whiteboard_policy.py:265-266`, `:370-424`).
- With real word times: wherever the pen would rest more than 1.6 s, a mark is added at a fixed time, at most 3 per scene (`fill_rests`, `:868-927`).
- One emphasis mark per thing at most; when everything is marked the pen rests.

### V14. Marks and arrows fitted to the real ink [INTERNAL]
- A circle or box is drawn 30 (else 22) units outside the ink; if there is no room it becomes an underline; no room for that: no mark. At most 5 underlines per board (`engine/whiteboard/spec.py:55-63`).
- An arrow keeps 24 units from other ink; else a route round; else a stub of 90 to 170 units; else no arrow (`spec.py:67-75`).

### V15. Camera [INTERNAL]
- Each board is shown whole and still, enlarged up to 1.45x when not full (`spec.py:46`).
- The camera moves only between boards: a 0.8 s pan, next board to the right, then below and back left at a row end (`engine/scenes/elements/whiteboard.py:248`, `:362-374`).
- Ending: the last scene pulls back until all boards are side by side like one large whiteboard: 3.8 s when there are at most 4 boards; 1.8 s "glance" when more; at most 9 boards in the picture, the last 8 earlier ones kept (`whiteboard.py:249-252`, `:287-291`, `whiteboard_policy.py:861-862`). The pull-back needs the last scene to be longer than 5 s.
- No cut or fade between scenes of the same run of boards (`whiteboard_policy.py:958-959`).

### V16. Captions, music, closing card [LIVE via the usual settings]
- Captions stay the video's own setting; the board ends above the caption band. Music and voice are not changed by the look (no code in `engine/whiteboard*` touches audio; `docs/BOARD_SCENES_ANY_VIDEO_R317.md` verdict 5).
- A background choice is not honored (V2, V3).

### V17. Sketchboard layout v3 (bigger board) [LIVE on QA, SWITCHED OFF on prod]
- Knob `sketchboard_layout_v3_on` (`common/plans.py:251-252`). Stage default: QA on, prod off (`backend/plans_feature.py:72`); a stored value wins. Stored value on either stage: UNKNOWN (the SSM parameter `/videomk/<stage>/plans/config`, shown by `backend/scripts/plans_admin.py config show`, would tell).
- Applies only when at least half of the scenes are boards (`engine/sketchboard_layout.py:35`, `:51-56`; `engine/timeline.py:322`).
- Effect without a cast: the board box runs from just under the watermark zone to the caption band, 3.5 to 4 % side margins (`sketchboard_layout.py:82`, `board_box`, with the `TOP` and `NOBOARD_SIDE` tables above it); `docs/REQUIREMENTS_TRACKER.csv` row R435 gives 48 to 57 / 69 % of the frame in 9:16 and 58 to 69 % in 16:9. One-line captions (`engine/renderer.py:99`).

---

## 2. The drawing library

### V19. The library itself [INTERNAL]
- 354 drawings, built 2026-11-27, shipped with the code (`backend/lambdas/engine/assets/whiteboard/library_index.json`; counted by reading the file). Drawing packages live in the catalog bucket under `w/<id>.json` (`engine/whiteboard/library.py:1-6`, `:140-165`).
- Categories and counts (first ids as examples):
  - transport 20: airplane, ambulance, anchor, bicycle, bus, car
  - places 20: airport_tower, barn, bridge, castle, church, city
  - home_food 38: alarm_clock, backpack, balloon, banana, book, books_stack
  - time_ideas 18: anchor_chain, balance_seesaw, calendar_day, compass_rose, domino, door_open
  - animals 20: ant, bee, bird, butterfly, cat, chicken
  - health 27: antibody, apple, bandage, bed, bone, carrot
  - science 34: atom, bacteria, battery, beaker, brain, cell
  - people 30: baby, chef, child, customer, doctor, family
  - money 20: bank, banknote, calculator, cash_register, coin, coin_stack
  - business 36: bar_chart, box_package, briefcase, calendar, chess_knight, clipboard
  - symbols 18: bell, check_mark, cross_mark, exclamation, explosion, globe_grid
  - technology 32: bug, camera, car_electric, chat_bubbles, chip, cloud_upload
  - nature 30: cactus, cloud, desert_dune, earth_globe, fire, flower
  - faces 11: face_angry, face_happy, face_laughing, face_love, face_neutral, face_sad
- Names are in English and Spanish only (titles, synonyms); search by meaning uses Cohere Embed v4 (`library.py:114-137`).
- No creator control: a creator cannot pick a drawing by id; they can only name things in the prompt.

### V20. How the planner is limited to the library [INTERNAL]
- The board prompt lists the drawing ids by group and says "Use ONLY drawing ids from the list ... never invent an id" (`engine/v3/prompts/whiteboard.py` LIST_ONLY).
- The five "cast" figures are hidden from the list and, if named, drawn as the plain standing figure: person_presenting, person_pointing, teacher, two_talking, robot (`engine/v3/hooks.py:26`, `engine/scenes/elements/whiteboard.py:55-56`, `:150-151`, R319).
- People are "the simple figures of the list ... never a real, named person".

### V21. Matching a name to a drawing, and the written-word fallback [INTERNAL]
Order (`engine/scenes/elements/whiteboard.py:130-169`):
1. exact id; 2. exact title or synonym, EN or ES, plural tolerant (`library.py:55-78`); 3. search by meaning, floor 0.30 (`library.py:134`), accepted only when the score is at least 0.55, or at least `DRAWING_MIN_SCORE` (env, default 0.40) AND the drawing shares a keyword with what was asked AND passes the label check (`library.py:52`, `:102-111`; `engine/whiteboard/coherence.py:283-289`).
4. No drawing: the NAME is written in a box, once per board (`whiteboard.py:159-165`). A viewer sees a boxed word where a picture was meant.
- Alarm drawings (stop sign, warning, explosion, virus ...) stay only when the item's own words or labels ask for them; otherwise the drawing is dropped and the label stays (R384, `whiteboard.py:65-73`, `:140-141`).
- Label guard (R417): a drawing that shares nothing with the label written beside it (bread beside "Tostar semillas") is replaced by that label in a box. Env `WB_LABEL_GUARD`, default on (`engine/whiteboard/coherence.py:14`, `:154-155`).
- A package that cannot be fetched at render time is also drawn as a boxed label; a board that cannot be built shows its first written line as a plain card (`whiteboard.py:449-463`).

### V22. Drawing search `WB_SEARCH` [SWITCHED OFF]
- Env `WB_SEARCH`, default OFF; `WB_SEARCH_K` default 60, range 10 to 300 (`engine/whiteboard/retrieval.py:73-82`).
- On: the planner sees only the top K drawings for this request and its research notes (BM25 + embeddings, reciprocal rank) plus 49 fixed generics (`retrieval.py:26-30`, `:223-233`). Off: the whole list, cut at 9,000 characters (`engine/whiteboard_policy.py:36`, `:104-106`; `engine/v3/hooks.py:32`). Today's full list is about 3,700 characters (computed from the index), so nothing is cut.
- QA and prod: no deploy code sets it (grep of `backend/*.py` finds no `WB_SEARCH`), so it is OFF on both unless someone set the env by hand on the plan function. UNKNOWN for a hand-set value: the Lambda's own configuration would tell. `docs/SELECTION_ARCHITECTURE.md:22` says "shipped OFF".

### V23. Drawings made on demand [LIVE on QA for Max and test accounts per docs; SWITCHED OFF on prod per docs]
- What: when a board asks for a drawing the library lacks, up to 6 new drawings are generated in ONE image call (a sheet), traced to pen paths, safety-checked, stored in the library for everyone, and drawn in this video instead of the boxed word (`engine/object_ondemand.py:1-16`, `:366-479`).
- Who: plans `max` and `test` only (`common/clip_config.py:70`); Free and Pro never (`engine/ondemand.py:99-109`). A Max plan must be active and paid in a store or on the web to count as paying; an admin-granted Max counts as test.
- Switches, all needed: deploy flag `CLIPS_ON_DEMAND=1` (`common/clip_config.py:90-92`; stages.json has `clipsOnDemand: "1"` for prod only, line 67; whether the QA deploy passes `-c clipsOnDemand=1` is UNKNOWN from code), knobs `master_enabled` (default true) and `object_enabled` (default FALSE) in SSM `/videomk/<stage>/clips/config` (`clip_config.py:22`, `:69`), a tracer function (`OBJECT_TRACER_FUNCTION`, `engine/object_ondemand.py:155`, `:212-217`).
- Stage values: `docs/PRODUCTION_SWITCH_R389.md:67` says QA has `object_enabled true` and the prod parameter "does not exist", so prod is OFF. Not re-checked here (no AWS calls).
- Limits (`common/clip_config.py:71-82`): 6 drawings per call, 1 call per video, USD 0.04 per sheet + 0.007 per drawing, account cap USD 0.15 (test 0.30), day USD 1.0 / month 10.0, wait at most 30 s; a match by meaning under 0.55 is treated as "not really in the library".
- When the account qualifies, the planner's rule changes from "only the list" to "KEY OBJECTS FIRST": it may name up to N new objects with a 6 to 14 word `describe` (`engine/v3/prompts/whiteboard.py` NEW_DRAWINGS; `engine/handlers/plan_handler.py:561-565`; N capped at 6, `engine/whiteboard_policy.py:73-76`).
- Refused, the word stays written: a name of more than 4 words or not plain lowercase (`object_ondemand.py:32`, `:79`); names matching `logo|brand|flag of|map of|portrait|president|celebrity|text|word|letter|number|chart|graph|diagram|mascot|character|cartoon|talking|puppet|avatar|presenter` (`:33`); the safety policy's word lists and personal names (`:83-88`); a video with the creator's own photos or a deck (`:387`); an edit of an existing video (`:387`); a failed vision check on the finished drawing (`:339-362`).
- A new name that could not be made is written in a box, never left as an unsure stand-in (`object_ondemand.py:135-151`).
- Only `whiteboard` scenes are scanned (`:60-64`): the small board beside cartoon characters never gets drawings made.

---

## 3. Sketch styles

### V18. Sketch style: paper | night | neon [LIVE]
- Name: "Sketch style" / "Estilo del boceto"; options "Paper: Marker on white paper", "Night: Light ink on a dark board", "Neon: Glowing lines on black" (`common/i18n.py:464-465`, `:973-974`). API: `sketch_style`.
- How set: API field; web (radio row, `frontend/src/components/app/LookPicker.tsx:121-125`; V2 sheet `frontend/src/components/app/SettingsSheet.tsx:175-186`); iOS (`mobile/ios/VideoMK/VideoSettingsSheet.swift:303-315`); Android (`mobile/android/.../ui/VideoSettingsSheet.kt:365-390`). Shown under the Whiteboard tile and whenever `sketch` is an ingredient (`common/look_choice.py:411`). The apps send it only when the person picked one; tapping the selected style again clears it on the phones.
- Values (`engine/whiteboard/looks.py:19-39`):
  - `paper`: off-white sheet (251,249,244), dark inks, pastel fills, marker tip. Today's look.
  - `night`: dark slate sheet (22,27,37); inks become light (black to (236,240,246), blue (112,176,255), red (255,126,104), orange (255,186,82), green (116,218,144), purple (192,156,255), grey (150,160,176), yellow (255,226,110)); fills kept at 80 %; marker tip; no glow. Contrast at least 4.5:1.
  - `neon`: pure black sheet (0,0,0); inks: black to near-white (236,248,255), blue to cyan (0,238,255), red to magenta (255,72,222), orange (255,176,40), green (70,255,90), purple (186,128,255), grey (150,172,190), yellow (255,236,64); drawings are outlines only (no fills); a static glow (tight + wide halo); the pen is a bright dot. Contrast at least 7:1. Nothing blinks.
- Default: `paper`, chosen by code (`common/look_choice.py:51`). `auto` is accepted and means "not sent" (`:182-184`).
- Allowed only with look whiteboard or an ingredient list containing `sketch`; otherwise HTTP 400 "'sketch_style' is only for the whiteboard look or a look with the 'sketch' ingredient" (`common/look_choice.py:193-194`). Any other value: 400 (`:182-183`).
- What else it changes: with night or neon, every other card of the same video (titles, lists, kinetic text, captions) wears the same dark theme, and no moving background is drawn behind them (`engine/theme.py:47-70`, `engine/renderer.py:103-104`, `engine/timeline.py:316`); text backdrops are skipped (`engine/backdrop_plan.py:28-30`).
- Applied to every `whiteboard` scene of the plan at the end of planning (`engine/art_direction.py:1020-1039`, `engine/v3/director.py:425-426`). Applies to the whiteboard look, a mix, and (through the sketch_style on a real look with sketch) nothing else. It is NOT applied to the board beside cartoon characters (only `whiteboard` scenes are styled).
- Availability: both stages (no knob; needs `WHITEBOARD`).

### V18b. Style aliases and prompt words [INTERNAL / mostly unreachable]
- Aliases read by code: `dark` and `slate` mean night; `lightboard` and `glass` mean neon; `white` means paper (`common/look_choice.py:74`; same table in `common/edit_split.py:47-50`).
- BUT the API field itself rejects the aliases: `parse` only accepts the three ids (`common/look_choice.py:182-183`). The aliases apply only to the "typed hint" argument of `sketch_style_default(chosen, hint)`.
- The typed hint is never passed for a normal video: both call sites call `sketch_style_of(a)` with no hint (`engine/art_direction.py:304`, `:344`), and `docs/MIX_LOOK_R359.md` section 2 says "the request check is not plumbed into plain videos today, the hook is ready".
- Consequence: there are NO prompt words that select night or neon for a generated whiteboard or mix video. Writing "night style", "blackboard", "chalkboard", "neon", "lightboard" in the prompt does not set the style by any code path (checked: `common.looks.wishes("lightboard style neon")` returns nothing).
- Where the hint IS live: a recording-led video with the split layout, through `edit.look` (section 5, V33).
- `chalk` (a green chalkboard sheet, (38,52,50)) exists as a parameter of the board compiler but no caller passes it (`engine/whiteboard/spec.py:50`, `:206`, `:222`; `engine/scenes/elements/whiteboard.py:314`) [INTERNAL, unreachable].

---

## 4. Ingredients and the Mix look (R359)

### V24. Ingredients [LIVE]
- Name: "What goes in your video" / "Qué lleva tu video", note "Pick one or more. Sketch with real footage or photos makes a mix." (`common/i18n.py:430`). API: `ingredients` (list).
- Values (`common/look_choice.py:48`): `stock_video` (Stock videos), `stock_photo` (Stock photos), `own_media` (Your photos and videos), `sketch` (Sketchboard).
- How set: API; web checkbox list (`LookPicker.tsx:106-118`, marked TEMPORARY) and V2 sheet; iOS chips (`VideoSettingsSheet.swift:282-289`); Android chips (`VideoSettingsSheet.kt:292`, `:347`). Shown only under Real and Whiteboard (and the phones' Mix tile), hidden under Auto and Cartoon.
- Defaults shown ticked (`common/look_choice.py:52`): Real = stock_video + stock_photo + own_media; Whiteboard = sketch. Nothing is sent until the person changes something.
- Rules (`common/look_choice.py:56-67`, `:175-194`):
  - 1 to 4 ids, no unknown id (400). Only with look real or whiteboard; with cartoon: 400 "'ingredients' are only for the looks 'real' and 'whiteboard'".
  - Sent with look auto or none, the ingredients choose the look: `["sketch"]` = whiteboard, anything else = real.
  - `["sketch"]` under real becomes whiteboard; whiteboard with any other ingredient becomes real (that is a mix).
  - `own_media` is forced ON whenever media is attached and dropped when none is; an ingredient list left with nothing is treated as no choice.
  - The last ingredient cannot be unticked (`min: 1`, `:401`).
- What it changes: an ingredient left out is not in the planner's scene menu (no stock photos, or no stock footage) (`engine/v3/prompts/case.py:43`, `docs/MIX_LOOK_R359.md` section 2).
- `sketch` needs the `whiteboard` server switch; without it the option is `available: false` and the server drops it with `reason: not_available` (`common/look_choice.py:270-271`, `:403`).

### V25. Mix: sketch scenes and real scenes in one video [LIVE, marked Experimental]
- What it is: `sketch` plus at least one of stock_video, stock_photo, own_media (`common/look_choice.py:80-83`). Recorded as `applied: "mix"`, `recipe: "mix"`; the planner's look is "real" (`engine/art_direction.py:25`, `:60-68`). Label "Mix" / "Mezcla".
- How set: tick ingredients (web), or the Mix tile on phones and the web V2 sheet, which starts with stock_video + stock_photo + sketch (+ own_media when attached) and sends `look: "real"` (`frontend/src/lib/createV2.ts:92`, `:122-129`).
- Experimental: `capabilities.looks.ingredients.mix.experimental` is the constant `True` (`common/look_choice.py:405`), with the line "Mix is experimental: real pictures for what you can see, sketches for how it works." It is NOT in the `experimental_looks` knob (default `["cartoon"]`, `common/plans.py:203`), so the one-time experimental refund does not cover a mix (`docs/MIX_LOOK_R359.md` section 2). iOS and Android show the tag from `mixExperimental` (`VideoSettingsSheet.swift:227`, `VideoSettingsSheet.kt:261`); the web V2 tile sets `experimental: false` and shows only the note (`createV2.ts:115`, `SettingsSheet.tsx:150`).
- 60 s minimum (`MIX_MIN_SECONDS = 60`, `common/look_choice.py:53`): a mix asked for a video under 60 s is made with the real ingredients only; the answer carries `reason: "mix_too_short"` and the note "A mix of sketches and real pictures needs 60 s or more, so this video uses the real pictures only." (`common/look_choice.py:272-273`, `common/i18n.py:466`). The tile is `available: false` when the plan's longest video is under 60 s (`:399`). The engine applies the same rule on its own and records `reason: "too_short"` (`engine/art_direction.py:313-314`).
- Never with a deck, never in a multi-language character conversation (`engine/board_scenes.py:64-65`).
- How the engine decides which scenes are boards (all by code, no extra prompt rule; `engine/board_scenes.py:37-46`, `:148-181`; `engine/v3/stages.py:1036-1044`):
  1. The planner sees one extra menu line ("a hand-drawn board ...", `engine/v3/prompts/menu.py:64`) and may choose boards itself.
  2. Then code promotes beats to boards until about 40 % of the beats are boards (`MIX_TARGET_SHARE`), best "sketch score" first: scene type diagram, flowchart, steps, sequence, funnel = 3; timeline, bullets, checklist, definition, icons, matrix, versus = 2; title, stat = 1; plus up to 2 points for explanatory words in the narration ("how ", "why ", "because", "process", "step", "cycle", "works", "cause", "means", "idea", "concept", "reason", "result", "leads to", "turns into", and Spanish "cómo", "por qué", "porque", "proceso", "paso", "ciclo", "funciona", "causa", "significa", "concepto", "razón", "resultado").
  3. Never promoted: pictures and data (image, gallery, clip, annotated_image, map, quote, photo_frame, photo_collage, chapter_card, headline, dialogue, code, equation, chart, table, pie, stacked, area, bar_race, scale_compare, scatter, pictogram, counter, ranking, kinetic_text), pauses, any beat with the creator's own media.
- Limits: at most 55 % of beats are boards; at most 2 board beats in a row; at least 1 real scene between groups; the first scene is real unless the topic is an explainer kind (V30 list), in which case it may open drawn (`engine/art_direction.py:291-294`). A video or section with fewer than 6 beats gets no board at all (`engine/board_scenes.py:27`, `:73-74`, `:164`).
- What the viewer sees: real footage or photos for things you can see, hand-drawn boards for how things work. The video keeps its own theme, captions, music and closing card; boards paint their own paper (`engine/board_scenes.py:15`). Sketch style applies to the boards (V18); with night or neon the other cards go dark too.
- A board that cannot be drawn, or still overlaps after every repair, becomes a normal scene (a list or a card), never a failed video (`engine/board_scenes.py:209-261`). So a mix can end with fewer boards than planned, or none; `plan.look.mix` records the real share.
- Pricing class: priced as the whiteboard class when the price floor is on (`common/price_floor.py:131-132`); the floor knob `price_floor` defaults to `off` (`common/plans.py:140`). `docs/COST_LEVERS_2026-11-28.md:145` says it was off on QA and prod when written, and line 173 invites turning it on for QA; the stored value today is UNKNOWN (SSM `/videomk/<stage>/plans/config`).
- Availability: both stages (needs `WHITEBOARD`; no knob).

---

## 5. Board scenes inside other videos (R317), and the smaller boards

### V26. Board scenes in a normal (Auto or Real) video [LIVE, knob default ON]
- Knob `board_scenes_in_any_video`, default True (`common/plans.py:239-240`, `common/ai_knobs.py:22`). Stored value on QA and prod: UNKNOWN (SSM `/videomk/<stage>/plans/config`; `plans_admin.py config show` would tell). Off switch: `plans_admin.py config set board_scenes_in_any_video false`.
- No creator control: there is no field, tile or prompt word. The planner may choose a board for a beat when the video's look resolved to real (chosen Real, or Auto that picked footage), the video is 1 minute or more, there is no own media, no deck, no multi-language cast (`engine/board_scenes.py:61-68`).
- Limits (`engine/board_scenes.py:26-35`, `:71-111`): at most 25 % of the beats; at most 2 board beats per minute; at most 12 in a video; a board is 1 to 3 beats in a row; at least 2 other scenes between boards; never beat 1; never a pause; none in a video or section of fewer than 6 beats. Over the limit: the planner is asked to choose another type, then code demotes the rest to `diagram` / `bullets`.
- Self-check: at most 1 model rewrite (the whiteboard look gets 2) (`:34`; `engine/v3/whiteboard.py:217-220`).
- The video keeps its theme, captions, music, closing card; no final "all boards" pull-back happens unless the board run is the last scene of a multi-board run (the timeline links each run of consecutive boards on its own, `engine/whiteboard_policy.py:930-969`).
- Not controlled by ingredients: a Real video whose ticked ingredients exclude `sketch` can still get board scenes while the knob is on (`engine/v3/director.py:253` passes no ingredients; `engine/v3/prompts/menu.py:99`).

### V27. The board beside cartoon characters (extra `board`) [LIVE]
- Name: "Characters explain at a board" / "Los personajes explican en una pizarra" (`common/i18n.py:483`). API: `extras: ["board"]`, cartoon look only (`common/look_choice.py:24`, `:199-200`). Needs the `whiteboard` switch; without it the extra is dropped with `reason: not_available` (`:264-265`).
- Differences from the full board:
  - At most 8 items (`engine/scenes/elements/presenter.py:49`, `:171-172`; `engine/art_direction.py:31`); the planner is told 4 to 7 per beat, at least 2 drawings or phrases, marks limited to underline, circle, tick; connectors to arrow; charts to bars (`engine/art_direction.py:513-523`).
  - Drawings are named in plain words ("sun, cloud, tree, heart, house, battery..."), not picked from the id list.
  - One board per beat (no shared boards, no pan, no final wall); a talk-only line keeps showing the board as it now is (`art_direction.py:989-1016`).
  - Items are re-tied to the word that NAMES them after the voice exists (R215, `engine/board_anchors.py:1-18`, `engine/sync.py:229`).
  - The creator's own photo or video moment wins over a drawing on that board (R246, `art_direction.py:636-647`).
  - Not styled by `sketch_style`; no drawings made on demand.
  - Board size follows the stage plan; with layout v3 (V17) one fixed larger rectangle per shape and cast size.

### V33. The board beside the creator's own recording (split layout) [LIVE; details belong to the recording-led slice]
- Name: Layout "Video beside the sketchboard" / "Vídeo junto a la pizarra", "Needs your own video" (`common/i18n.py:462`). API: `layout: "auto" | "split"` (`common/edit_fields.py:12-13`, `:133`); in words the request check can also set `edit.layout` `split_left` / `split_right` (`common/edit_split.py:14-32`).
- What it is: landscape 16:9 frame, the recording whole on one side for the entire video, a sketchboard on the other that explains what is said, one board per idea of 8 to 25 s, at most 40 boards (`engine/recording_split.py:1-16`, `:49-52`; `engine/split_rules.py:9`: recording at least 6 s). Each board: a heading plus 3 to 6 items (`engine/split_boards.py:26-34`); content from one model call capped at USD 0.10, or a keyword fallback (`SPLIT_BOARD_MODEL=0` switches the call off).
- Board look here: `edit.look` paper | night | neon with the aliases dark, slate, lightboard, glass, white; default paper, or neon when the person is cut out (`cutout` key | person) (`common/edit_split.py:47-62`). This is the only place the look aliases and a words-driven style are live.
- Handwriting is forced `neat`, tool `marker` (`engine/split_boards.py:235`, `:289`).

---

## 6. Review and repair passes (what a creator would notice)

All run automatically during planning; none has a creator setting. Order: `settle` (compose, retie, keep_busy), score, model-free repairs, model rewrite of failing boards, final repair (`engine/v3/whiteboard.py:1-16`, `:209-284`; `engine/whiteboard_policy.py:1111-1174`).

| Pass | What a creator would notice | Switch (default) | Source |
|---|---|---|---|
| compose | Fewer, fuller boards: beats merged onto one board; a thing moved to a free zone; a titled beat starts a fresh board | none | `whiteboard_policy.py:509-576` |
| retie | Things appear in the order they are named; a drawing tied to a cut word moves to a nearby word | none | `:294-367` |
| keep_busy | Extra underlines, circles, ticks, boxes in red or blue during long stretches of talk | none | `:370-424` |
| score | Nothing directly; decides which boards are "below the bar": at least 4 things per 10 s, 30 % of the picture covered, letters at least 4.4 % of the shorter side, pen busy 45 %, rest at most 2.2 s, nothing over 0.8 s late | none | `engine/whiteboard/score.py:13-24` |
| make_safe | An overlapping thing moved, made one size smaller, or removed with its label and arrows; or a beat given its own board | none | `whiteboard_policy.py:582-712` |
| untangle | (inside make_safe) last resort for one board; a lone thing that still does not fit takes the whole board | none | `:582-667` |
| make_clean | A mark or arrow that touched something is removed | none | `:715-749` |
| fill_out | On a board that "looks empty", texts then drawings are made one size larger | none | `:755-794` |
| mend | Small moves: a tie one word earlier, a text one size larger, a label on another side, an arrow end in another zone; kept only if the score improves; at most 40 tries, 6 s | `WB_MEND` (ON) | `whiteboard_policy.py:1098-1102`, `engine/whiteboard/mend.py:12-14`, `:151` |
| fill_count | Up to 2 long narration words written on a board that has too few things | `WB_MEND_COUNT` (OFF) | `whiteboard_policy.py:1155`, `mend.py:192-193` |
| review (model rewrite) | Failing boards re-drawn by the model, at most 2 rounds in a whiteboard video, 1 for board scenes; kept only if the whole video scores at least as well | none (v3); budget rule `WB_REVIEW_BUDGET` (ON) applies to the v2 review only | `engine/v3/whiteboard.py:29-30`, `:235-274`; `whiteboard_policy.py:1177-1182`, `:1251` |
| fill_words | On a board still thin after the rewrite: a drawing that a narration word names, or up to 2 written key words of 7+ letters, at most 3 additions | `WB_FILL_WORDS` (ON) | `whiteboard_policy.py:1105-1108`, `mend.py:248-282`, `:321` |
| fill_rests | With the real voice timing: emphasis marks where the pen would rest over 1.6 s | none | `whiteboard_policy.py:873-927` |
| drop_defective (board scenes and mix only) | A board that still overlaps becomes a list or card | none | `engine/board_scenes.py:209-219` |

Other env switches: `WB_SEARCH` (OFF), `WB_SEARCH_K` (60) (V22); `WB_LABEL_GUARD` (ON), `DRAWING_MIN_SCORE` (0.40) (V21); `WB_REVIEW_MODEL_ID`, `WB_REVIEW_EFFORT` (empty; used by the v2 review call, `engine/llm.py:176-177`). None of these is set by deploy code (grep of `backend/*.py`), so every stage runs the defaults unless an env was set by hand: UNKNOWN for hand-set values (the Lambda configuration would tell). Knob `ai_repair_as_new_request` (default True, `common/plans.py:218`) only changes how the rewrite request is sent, not the result a creator sees.

A board that still fails after everything is SHIPPED, with its complaint kept in `plan.whiteboard.score.boards_detail` (`engine/v3/whiteboard.py:278-281`).

---

## 7. Prompt words, Auto, and what refuses the look

### V28. Words that ASK for the whiteboard look [LIVE, EN and ES only]
The engine reads `common.looks.wishes` (`common/looks.py:88-99`), used by `engine/art_direction.py:136`, `:149`. Regex, copied (`common/looks.py:66-68`; identical to `engine/whiteboard_policy.py:22-24`):

```
\b(white\s?board(?:[- ]style| video| animation| look| explainer)?|draw(?:n)? (?:it |this )?on a (?:white\s?board|board)|hand[- ]drawn (?:video|style|explainer|animation|look)|
marker (?:drawings?|sketch(?:es)?)|doodle (?:video|style)|sketch(?:ed)? (?:video|style|explainer)|
(?:estilo|tipo|en|como|sobre una?) (?:de )?pizarr[aó]n?(?: blanc[ao])?|pizarra blanca|v[ií]deo de pizarra|dibujad[oa] a mano|dibujos? a mano|estilo (?:de )?boceto)\b
```
(case-insensitive)
- Examples that match: "whiteboard", "white board video", "draw it on a board", "hand-drawn explainer", "marker drawings", "doodle video", "sketch video", "estilo pizarra", "en pizarrón", "pizarra blanca", "vídeo de pizarra", "dibujado a mano", "estilo boceto".
- Do not match: "blackboard", "chalkboard", "lightboard", "sketchboard" on its own, any French, German, Italian, Portuguese, Dutch, Polish or Finnish wording.
- Result: a whiteboard video "by words" (`engine/art_direction.py:149-150`, `:343-344`), as long as no real-footage wording is also present.
- The request check (a small model) can also report a whiteboard wish; that reading feeds the pre-video note and the Auto hold (`common/looks.py:192-193`, `common/experimental.py:127-128`), not the engine's own `asked()`.

### V29. Words that FORBID it [LIVE, with a gap]
The only negative the engine reads is the real-footage regex; when it matches, the whiteboard wish is ignored and the look is real (`common/looks.py:91-94`, `engine/art_direction.py:137-138`). Copied (`common/looks.py:63-65`):

```
\b(real (?:footage|videos?|photos?|photographs?|pictures|images)|stock (?:footage|videos?)|photo[- ]?realistic|live[- ]action|documentary footage|
no (?:cartoons?|animations?|illustrations?)|(?:don'?t|do not|without) (?:use |using |any )?(?:cartoons?|illustrations?|animations?)|
im[aá]genes reales|fotos? reales|metraje real|v[ií]deos? reales?|sin (?:dibujos|caricaturas|animaciones|ilustraciones)|no (?:uses|quiero) (?:dibujos|caricaturas))\b
```
- The whiteboard-specific negative list exists but is not used by the engine. `engine/whiteboard_policy.py:25-26`:
```
\b(no (?:white\s?board|hand[- ]drawn|drawings?)|(?:don'?t|do not|without) (?:use |using |a |any )?(?:white\s?board|drawings?)|sin (?:pizarra|dibujos)|
real (?:footage|videos?|photos?|photographs?|pictures|images)|stock (?:footage|videos?)|im[aá]genes reales|fotos? reales|metraje real)\b
```
It is read only by `whiteboard_policy.wish` (`:44-53`), which is called only by `whiteboard_policy.decide` (`:156-188`), which nothing calls (grep of `backend/lambdas` for `whiteboard_policy.decide` finds no caller). See "Quality observations" 1.

### V30. How Auto decides to make a whiteboard video [LIVE]
1. Candidates (`engine/art_direction.py:230-241`): always `footage`; `whiteboard` is added only when the `WHITEBOARD` switch is on, there is no own media, no deck, research is not web (current events), and the producer's kind of video is in `AUTO_SKILLS` and not in `NEVER_SKILLS` (`engine/whiteboard_policy.py:28-29`):
   - AUTO_SKILLS: explainer-education, science-wonder, tutorial-howto, finance-business, health-wellbeing, kids-family
   - NEVER_SKILLS: news-explainer, product-marketing, history-story, mystery-true-crime, biography-profile, deck-explainer, photo-memories, recap-summary, travel-places
2. Removed again when: the look is on the launcher's hold list (`options.auto_hold`): an experimental look not asked for (knob `experimental_looks`, default `["cartoon"]`, so whiteboard is not held today, `common/plans.py:203`, `common/experimental.py:116`, `:146-162`), or the price floor is on and the request was priced as another class (`common/price_floor.py:158-169`; floor default off); or the creator chose a Colors theme; or the prompt asks for a moving or 3D background (then footage only) (`art_direction.py:244-259`).
3. If both remain, ONE small model call picks (`art_direction.py:205-214`, `:262-280`). The prompt, in part: "footage: real photographs and stock video ... The default." / "whiteboard: everything is drawn and written by a marker on a whiteboard. Right for HOW something works or WHY: a process, a mechanism, a concept, an idea with steps, causes or numbers, where real pictures would add little." / "When two fit, prefer the one that shows the subject most truthfully." Inputs: the request (600 chars), kind of video, audience, tone, platform, length. Any failure twice: footage.
4. The older yes/no classifier prompt (`CLASSIFY_SYSTEM`, `whiteboard_policy.py:30-35`) is no longer used (its only caller is the dead `decide`).
- The reason is stored as `look.why` (for example "A process like this is clearest drawn step by step.", `art_direction.py:217-218`).

### V31. First video of a new account defaults to the sketch look [LIVE on both stages]
- With the first-video policy on (`FIRST_VIDEO_POLICY`; QA always, prod by `firstVideoPolicy: true`, `backend/stages.json:49`, `backend/backend_stack.py:171-174`), a plain first request (no media, no deck, no look choice, at most 45 s) is made 30 s long in the whiteboard look unless the creator or their words ask for another look (`common/first_video.py:33`, `:231-255`). The one-tap second video is the same idea "in the other look" (`:183-199`).

### V32. What refuses or replaces the look [LIVE]
- A deck: always the real look, `reason: deck` (`common/look_choice.py:257-258`, `engine/art_direction.py:330-332`).
- Switch off on the stage: made as Auto, `reason: not_available`.
- Real-footage words together with whiteboard words: real wins.
- A chosen cartoon look or cast: cartoon (a board beside the characters is the `board` extra, V27).
- A look or style wish is never a reason to refuse a video (`common/looks.py:13`).

---

## 8. Whiteboard with the creator's photos, deck or own clips (R246)

### V34. Chosen whiteboard look + photos [LIVE]
- The look is kept: `capabilities.looks.looks_with_media` is true and every tile has `with_photos: true` (`common/look_choice.py:43`, `:372`, `:383`); `engine/art_direction.py:333-344` keeps a chosen whiteboard direction when photos are attached. Under Auto with media the video stays real (`:333-334`).
- How the photos get in (read from code, not verified by a run):
  - The planner's scene menu for a whiteboard video has ONE entry, `whiteboard` (`engine/v3/prompts/menu.py:89-90`), so the planner cannot write photo scenes.
  - Photos no scene shows are added by code as SILENT holds: one `image` scene per photo held 2.5 s (Ken Burns in), or `gallery` scenes of 4 when more than 6 photos are unused, placed after the nearest earlier photo or before the closing scene; only while they fit the length asked (the rest are "left out for the length asked") (`engine/v3/stages.py:1563`, `:1576-1633`). If the finished plan shows none of the creator's media, the same step runs with no length limit (`engine/v3/director.py:431-439`).
  - The look enforcement leaves silent picture beats alone ("a pause keeps its picture") and counts their time against the 20 % non-board allowance (`engine/art_direction.py:720`, `:745-746`). A narrated picture beat would be allowed at most once per 30 s, never first or last, never two in a row (`:716-751`).
- So the viewer sees: drawn boards with narration, and the photos as short silent stills between boards. Photos are not drawn onto the board and not narrated.
- Drawings on demand are refused for a video with own photos (`engine/object_ondemand.py:387`).

### V35. Sketch ingredient + own media = a mix [LIVE]
- `own_media` is locked on when media is attached, so "Whiteboard + attached media" sent WITH an ingredients list becomes a mix (look real) (`common/look_choice.py:56-67`, `:191-192`). Sent as plain `look: "whiteboard"` with no ingredients list, it stays a whiteboard video (V34): `_by_ingredients` is entered only when `ingredients` or `sketch_style` was sent (`engine/art_direction.py:337-340`), and with only `sketch_style` sent and media attached, `canonical_ingredients(None)` is None and the whiteboard direction is returned (`:307-308`).
- In a mix, beats that carry the creator's media are never turned into boards (`engine/board_scenes.py:152`).

### V36. Deck [LIVE]
- A deck always wins: the video is made from the slides, real look, `reason: deck`; the Whiteboard and Cartoon tiles carry `with_deck: false` (`common/look_choice.py:257-258`, `:372`). A mix is not offered with a deck (`engine/board_scenes.py:65`).

### V37. Own video clips in a whiteboard video [UNCERTAIN: not verified by a run]
- The whiteboard menu has no `clip` entry (`engine/v3/prompts/menu.py:89-90`), and the director raises `ClipDropped` when attached video clips are not in the finished plan (`engine/v3/director.py:440-449`). I did not find the step that places own clips in a whiteboard-look plan. Whether such a request succeeds could not be determined by reading alone; a saved plan of that case or a plan-only run would tell.

---

## Doc vs code mismatches

1. `docs/WHITEBOARD.md:6` says "QA: on ... Production: off" and line 19 says the stage switch is "absent for prod". Code: `backend/stages.json:54` has `"whiteboard": true` for prod.
2. `docs/WHITEBOARD.md:13` says Auto needs "one small model call [that] agrees that the video explains a process or concept and needs no real pictures" (the yes/no classifier). Code: that classifier (`engine/whiteboard_policy.py:30-35`, `:191-202`) has no caller; Auto uses the art-direction choice between footage and whiteboard (`engine/art_direction.py:205-280`). The doc's own first paragraph (line 3) already says so; the table below it was not updated.
3. `docs/WHITEBOARD.md:14` ("Never ... the words 'no whiteboard', 'sin pizarra' ...; a video from the person's photos") and the module docstring `engine/whiteboard_policy.py:8` ("never on for a video made from the person's photos"). Code: a chosen whiteboard look is kept with photos (`engine/art_direction.py:333-344`, R246), and the negative words are not read by the engine (`common/looks.py:88-99`).
4. `docs/WHITEBOARD.md:16` says capabilities lists the look under `looks.style.options` with a `say` phrase. Code: the picker is `capabilities.looks.look.options` (`common/look_choice.py:380`).
5. `engine/art_direction.py:13` lists the recipes without `mix`; the constant on line 24 has it.
6. `docs/MIX_LOOK_R359.md` section 2 says the sketch style resolves "then the director's or the request check's typed hint (`edit.look`)". Code: no caller passes a hint for a normal video (`engine/art_direction.py:304`, `:344`); the doc admits "the hook is ready". Same wording in `common/look_choice.py:51`, `:70-71` reads as if the hint were live.
7. `docs/MIX_LOOK_R359.md` section 3 says the web shows the Experimental tag while sketch and another ingredient are ticked. Code: the web V2 Mix tile is built with `experimental: false` (`frontend/src/lib/createV2.ts:115`); only the note line is shown (`SettingsSheet.tsx:150`).
8. `docs/REQUIREMENTS_TRACKER.csv` rows R317, R325, R331, R359 say "not deployed" / "NOT STARTED" / "QUEUED" / "Not live". Code on main has all four (board scenes, night and neon looks, ingredients and mix). Whether the deployed stages run this commit is outside what code can tell.
9. `docs/WHITEBOARD.md` item 2 lists chart values "2 to 6" and marks including cross_out; the planner prompt says "2 to 5 numbers" and omits cross_out and the `line` connector (`engine/v3/prompts/whiteboard.py` ITEMS vs `engine/scenes/elements/whiteboard.py:29-34`).
10. `docs/LIBRARY_ON_DEMAND.md:132`, `:223` say Free and Pro never generate drawings; code agrees (`common/clip_config.py:70`). No mismatch; noted because pricing memory says "every paid path charged in credits": no credit line exists for on-demand drawings (they are bounded by USD caps instead, `clip_config.py:74-80`).

## Quality observations (facts only)

1. "No whiteboard" asks FOR a whiteboard. `common.looks.wishes("Explain inflation, no whiteboard please")` returns `['whiteboard']` and `wishes("do not use a whiteboard")` returns `['whiteboard']` (executed, pure function). The negative regex `_NOT_RE` lives only in the unused `whiteboard_policy.wish` (`engine/whiteboard_policy.py:25-26`, `:44-53`). `engine/art_direction.py:149-150` then returns look whiteboard "by words". Not verified end to end on a video.
2. "sin pizarra" and "without drawings" are read as no wish at all (`wishes(...)` returns `[]`), so Auto may still choose whiteboard; "sin dibujos" is read as a real-footage wish (returns `['real']`).
3. Dead code that still reads as live: `whiteboard_policy.decide`, `_classify`, `CLASSIFY_SYSTEM`, `wish`, `_NOT_RE` (`engine/whiteboard_policy.py:25-53`, `:156-202`). The reason codes `user_media`, `current_events`, `presenter_asked`, `kind_of_video`, `not_suited` can no longer be produced.
4. The pre-video note and the engine can disagree. `common/looks.py:212-216` answers "Made as ...: the whiteboard look is not used for news and real events" when the request reads as news (`serious`), but `engine/art_direction.py:343-344` makes a whiteboard video for a whiteboard wish in words with no `serious` check (the `serious` test on line 345 comes after the return). Not verified by a run.
5. The note key `whiteboard_photos` ("Made from your photos: the whiteboard look is not used for videos of your own photos", `common/i18n.py:523`) is now produced only for a DECK (`common/looks.py:201`, `photos = bool(deck)`), so a deck request gets a sentence about photos.
6. Two reason codes for the same fallback: the launcher answers `mix_too_short` (`common/look_choice.py:273`), the engine records `too_short` (`engine/art_direction.py:314`), the same code a too-short cartoon conversation uses.
7. Silent mix fallback when no length is sent: `resolve` flags a short mix only when `0 < seconds < 60` (`common/look_choice.py:272`); with `target_minutes` absent the answer says mix, and the engine decides later from the real length (`engine/art_direction.py:313`).
8. A mix or a board-scene video whose unit has fewer than 6 beats gets zero boards with no note to the creator (`engine/board_scenes.py:73-74`, `:164`); a mix can also lose boards to `drop_defective` (`:209-219`). The answer still says `applied: "mix"`.
9. Board scenes ignore the ingredient choice: `board_scenes.offered` is called without the ingredients (`engine/v3/director.py:253`), so a Real video where the creator ticked only stock videos and photos (no sketch) may still contain up to 25 % board beats while the knob is on.
10. `plan.get("look") in ("night", "neon")` in `whiteboard_policy.settle` (`engine/whiteboard_policy.py:984-985`) can never be true for a normal video: `plan["look"]` is the art-direction record, a dict (`engine/art_direction.py:972`). The style is applied later by `apply_sketch_style` (`:1020-1039`). `docs/MIX_LOOK_R359.md` section 1 item 4 says the same.
11. Unreachable options in the board element: `hand: casual` (no prompt, field or UI names it), the `highlighter` tool (`engine/whiteboard/hand.py:29`, filtered at `whiteboard.py:179`), `chalk` (`engine/whiteboard/spec.py:206`), the `over` side and `fill: false` (accepted at `whiteboard.py:31`, `:157`, not in the prompt).
12. Sketch style aliases (dark, slate, lightboard, glass, white) are accepted by `sketch_style_default` (`common/look_choice.py:74`) but rejected with a 400 by `parse` for the API field (`:182-183`).
13. The sketch style does not reach the board beside cartoon characters: `apply_sketch_style` styles only `whiteboard` scenes (`engine/art_direction.py:1031`), and `look_choice.parse` rejects `sketch_style` with the cartoon look (`:193-194`). A cartoon-with-board video is always paper.
14. `BEST_ASPECTS["whiteboard"]` advertises 16:9 and 1:1 (`common/look_choice.py:34`), while the first-video policy makes a 9:16 sketch the product's default first impression on phones (`docs/REQUIREMENTS_TRACKER.csv` row R196) and `docs/WHITEBOARD.md` "Limits" calls tall boards the weakest.
15. Choosing the Colors theme `paper` under Auto removes whiteboard from Auto's candidates (`engine/art_direction.py:257-258`), although whiteboard is always drawn on the paper theme.
16. Under a whiteboard look the 1:1 shape gets no layout sentence in the board prompt (`engine/v3/prompts/whiteboard.py`, `board_pass_system`: only 9:16/4:5 and 16:9 have one).
17. The library's names are English and Spanish only (`engine/whiteboard/library.py:55-78`); a planner writing in another language must name drawings by English id, and the model-free word fill (`mend._drawing_for`, `engine/whiteboard/mend.py:253-282`) can only match English or Spanish narration words.
18. Possible failure, not verified: whiteboard look with attached video clips (V37): no `clip` entry in the whiteboard menu (`engine/v3/prompts/menu.py:89-90`) and a hard `ClipDropped` when clips are missing from the plan (`engine/v3/director.py:440-449`).
19. Stage values that code alone cannot give: stored values of `board_scenes_in_any_video`, `sketchboard_layout_v3_on`, `experimental_looks`, `price_floor` (SSM `/videomk/<stage>/plans/config`); `object_enabled` (SSM `/videomk/<stage>/clips/config`); any hand-set `WB_*` env on the plan function; whether the QA deploy passes `clipsOnDemand`.

---

# PART B (topics 4 and 5): backgrounds, the cartoon scene catalog, the characters as drawn

## Backgrounds and the cartoon world: what a creator can vary (baseline, 3 Dec 2026)

Source of truth: `origin/main` at `7bf8c81c`, read from the checkout `/private/tmp/vmk-deploy-qa`. Paths are relative to the repository root, line numbers are from that commit.
Read-only work: no model, speech, render, AWS or S3 call was made. The two JSON data files were counted with a local script; the background word rules were run locally on sample phrases (pure regular expressions, no network).

Tags: **[LIVE]** reachable by a creator today on a stage; **[SWITCHED OFF]** built, behind a switch that is off; **[INTERNAL]** exists but no creator control; **[PLANNED]** documented, not in the engine.

Server switches (deploy time, `backend/stages.json`): `bgAnimated`, `bgLoops`, `vectorScenes`, `whiteboard`, `presenters` are `true` for qa (lines 18-23) and prod (lines 50-55). They become the environment variables `BG_ANIMATED`, `BG_LOOPS`, `VECTOR_SCENES`, `WHITEBOARD`, `PRESENTERS` (`backend/backend_stack.py:359-380`).

Runtime knobs used in this slice (no deploy; `backend/lambdas/common/plans.py`, stage defaults in `backend/plans_feature.py:66-76`):

| Knob | Code default | QA | Prod | Source |
|---|---|---|---|---|
| `text_backdrops_on` | None = stage default | ON (stage default "1") | OFF (stage default "0") unless a stored value says otherwise | `common/plans.py:243,417`; `plans_feature.py:66`; tracker R424 "ON on QA by stage default, OFF on prod" |
| `media_invariant_on` | None = stage default | ON | OFF | `common/plans.py:242,417`; tracker R424 |
| `sourcing_v2_on` (backdrop reuse policy) | None = stage default | ON per tracker R427 | OFF per tracker R427 | `common/ai_knobs.py:51` |
| `cartoon_layout` | `v1` | `v2` (set by the lead, `docs/CARTOON_LAYOUT_AND_MOTION_2026-12-01.md:344`; measured `docs/PRODUCTION_SWITCH_R389.md:58`) | **UNKNOWN for prod.** `docs/PRODUCTION_SWITCH_R389.md:58` measured "absent (v1)" on 2 Dec; tracker R389B then says "knobs already equal to QA for launch, none set". The stored parameter `/videomk/prod/plans/config` (read with `scripts/plans_admin.py config show --stage prod`) would tell | `common/plans.py:213`; `sf_launcher.py:1149-1150` |
| `cartoon_media_layout` | `hero` | `hero` (no stored override found) | `hero` (same code default). It is NOT in the plans config: it is a plan field, else the environment variable `CARTOON_MEDIA_LAYOUT`, else `hero`. No file in the repository sets the variable | `engine/cartoon_hero.py:19-32` |
| `sketchboard_layout_v3_on` | None = stage default | ON | OFF | `common/plans.py:252,422-423` |
| `presenter_humans_on` | None = stage default | ON | OFF | `common/plans.py:254,424-425`; `plans_feature.py:73` |
| `presenter_backdrops_on` | None = stage default | ON | OFF | `common/plans.py:256,426-427`; `plans_feature.py:76` |
| `visual_style_on` (overlays over backdrops; another slice) | None = stage default | ON | OFF | `common/plans.py:417`; `plans_feature.py:68` |

A stored value in a stage's plans config always wins over the stage default; the stored prod values were not readable (no AWS call), so every "OFF" above is "the default, unless the lead flipped it".

---

## A. BACKGROUNDS

There are four layers a creator can meet behind a scene:
1. the **still background** (a two-colour gradient of the theme with two slowly drifting glows);
2. a **procedural animated background** (six styles, computed per frame);
3. a **pre-rendered 3D loop** (four files);
4. a **real backdrop under text scenes** (the video's own blurred photo or clip frame, QA only by default) and, in the cartoon look, a **cartoon backdrop or drawn ground** (part B).

One moving background (2 or 3) is chosen per video, never per scene (`engine/background.py:3`).

## A0. Theme ("Colors") [LIVE]

- **Name:** Colors (web, iOS, Android) / API field `theme`.
- **How it is set:** UI: web Options "Colors" segmented row (`frontend/src/components/app/Composer.tsx:1147`, values `frontend/src/lib/create.ts:79`), iOS Options "Colors" chips (`mobile/ios/VideoMK/CreateOptionsSheet.swift:99-100`, `VideoSettingsSheet.swift:371-372`), Android Options "Colors" swatches (`mobile/android/.../core/OptionsRules.kt:21-36`). API: `theme` in the generate body (`backend/lambdas/sf_launcher.py:227-230`). Editor: an edit operation may change `theme` later (`backend/lambdas/engine/edits.py:157-164`). Prompt words: only indirectly, through a background colour wish (A4).
- **Allowed values:** `midnight` (dark navy to indigo, white text, indigo and cyan accents), `paper` (cream, dark ink, rose and blue accents; the only LIGHT theme), `sunrise` (deep purple to magenta, warm white text, orange and yellow accents). Colours: `engine/theme.py:23-36`. Any other value is a 400 (`sf_launcher.py:228-229`). "Auto" in the apps = the field is not sent.
- **Default and who decides:** when the creator sends nothing, the script writer (a model) picks one of the three in its beat sheet (`engine/v3/stages.py:40,342`); a missing or unknown value renders as `midnight` (`engine/theme.py:39-40`, `engine/timeline.py` `"theme": plan.get("theme", "midnight")`).
- **What it changes:** the still background's colours, text and card colours, the caption bar, the palette list a moving background may use (A2), which 3D loops are allowed (A3), the sky and floor of the drawn cartoon ground (dusk for the two dark themes, day for paper: `engine/procedural_ground.py:30-55`), the panel beside cartoon characters.
- **Limits and interactions:**
  - A whiteboard video forces `paper` whatever was sent (`engine/v3/director.py:360-361`); the server accepts the field and silently ignores it (no 400, nothing recorded).
  - A sketch style of `neon` or `night` replaces the theme with a derived dark theme the creator cannot pick as `theme` (`engine/theme.py:43-56`); such a video never has a moving background (`engine/renderer.py:104`) and its cards sit on a plain gradient (`engine/canvas.py:112`).
  - Under look Auto a chosen `theme` removes Whiteboard from the looks Auto may pick (`engine/art_direction.py:257-258`).
  - A background colour wish sets the theme only when the creator did NOT send `theme` (`engine/v3/director.py:370-371`).
- **Availability:** QA and prod, no switch.

## A1. The still background [LIVE]

- **Name:** "Still background" (Options chip, A7) / no API field. Internally "the static glow".
- **What it is:** a vertical gradient from the theme's `bg_top` to `bg_bottom` with two large soft blobs in the theme's two accent colours that drift a few percent of the frame (`engine/canvas.py:98-130`; blob strength 70, or 38 on paper). Not truly frozen: the glow moves about 1 px per 0.1 s.
- **How it is set:** automatic whenever no moving background plays; a creator can force it with the words in A4 ("no moving background", "fondo fijo") or the "Still background" chip (apps append that phrase).
- **When a video keeps it** (see A5 for the full list): own photos, whiteboard look, data-heavy video, neon/night sketch style, both switches off, or the loop file failing inside a render (`engine/canvas.py:63-76`, log line `BG_LOOP_FAILED`).
- **Source:** `engine/canvas.py:98-130`, `engine/renderer.py:21-35,175`.

## A2. Procedural animated backgrounds: the six styles [LIVE]

- **Name:** "Any moving background" (Options chip) / plan field `plan.background.style`; no request field.
- **Switch:** `BG_ANIMATED` (`engine/background.py:63-64`), ON on qa and prod.
- **How it is set:** automatic (the director picks); prompt words can demand "a moving background" but not WHICH style (A4). No UI or API value names a style.
- **Allowed values** (`engine/background.py:26`, descriptions from the director's own menu `engine/background.py:51-60` and `engine/bg_animated.py:215-346`):

| Style | What it looks like | Topics the director is told to use it for |
|---|---|---|
| `gas` | slow satin nebula (domain-warped noise through the colour ramp) | calm science, space, technology, AI, ideas |
| `aurora` | four curtains of light with vertical rays across the upper half, soft above and crisp below | nature, weather, oceans, wonder, travel |
| `smoke` | dark, with thin sparse drifting wisps | serious, news, finance, law, history's hard chapters, tense stories |
| `bokeh` | 34 soft discs rising over a faint gas | lists, how-to, tips, lifestyle, wellness, kids, friendly explainers |
| `mesh` | six broad soft colour fields that move (gradient mesh) | design, product, business, modern tech |
| `lava` | eight glowing blobs that merge and split | energy, sport, music, bold or playful topics |

- **Palettes** (`engine/bg_animated.py:28-36`): `midnight`, `sunrise`, `ocean`, `ember`, `violet`, `forest`, `mono`. Which ones a theme may use, first = the theme's own (`engine/background.py:29-33`):
  - midnight theme: midnight, ocean, violet, forest, mono
  - sunrise theme: sunrise, ember, violet
  - paper theme (light mode, pastel versions): violet, ocean, forest, midnight, mono
  The director is told: "Use the first unless the topic clearly belongs to another (ocean for water and sky, forest for plants and animals, mono for sober or serious, violet for creative, ember for fire and heat)" (`engine/background.py:59`).
- **Forbidden combinations** (`engine/background.py:93-101`): `mesh` and `lava` never on the warm palettes `sunrise` and `ember`; `mesh` never in light mode (paper). Consequence: under the sunrise theme mesh and lava can only play on `violet`; under paper, mesh is never used. A forbidden pick keeps its style on the nearest allowed palette, else falls to the mood's style, else `gas` (`settle`, `engine/background.py:118-134`).
- **Who picks:** one small-model call after the script is written, reading the request (first 400 characters), the title, the mood and the theme (`engine/background.py:156-162`; role `background`, 300 tokens, `engine/v3/director.py:379-382`). If the call fails or answers nonsense, the mood decides: calm = aurora, bright = bokeh, tense = smoke (`engine/background.py:34,104-106`). The plan records who chose: `plan.background.by` = `director`, `mood` or `request`.
- **Mood** (`calm` | `bright` | `tense`): written by the script writer (`engine/v3/schemas.py:26`); a creator has no Create control for it; an editor operation can change it (`engine/edits.py:165-168`). Unknown = calm (`engine/background.py:142`).
- **Speed by mood:** calm 0.7, bright 1.0, tense 1.15 (`engine/background.py:35`); allowed range 0.5 to 2 (`engine/bg_animated.py:75`).
- **Intensity:** fixed 0.8 (`engine/background.py:37`: at 1.0 smoke competed with a diagram in the first 4K video); range the renderer accepts 0.4 to 1.4.
- **Loop length:** 12 s, seamless by construction (`engine/background.py:36`; `engine/bg_animated.py:4`). **Seed:** from the title (else the prompt), so the same title gives the same picture (`engine/background.py:174`).
- **Text safety:** a quiet zone in the broad middle limits brightness (dark) or darkness (light) so text keeps at least 4.5:1; corners stay lively (`engine/bg_animated.py:10-11,41,170-189`).
- **Aspects and 4K:** computed natively for any shape on a grid of 360 px on the long side and enlarged; above 2.5 million pixels (1440p and 4K) computed at half size and enlarged (`engine/bg_animated.py:42,380-387`).
- **Continuity:** the background runs on the video's clock, each scene starts where the last one left it (`engine/timeline.py:299-304`, `engine/background.py:193-200`).
- **After an edit of the theme:** the style moves to a palette of the new theme (`engine/background.py:181-190`).
- **Availability:** QA and prod.

## A3. Pre-rendered 3D loops [LIVE]

- **Name:** "Purple 3D gas", "Warm 3D embers", "Green 3D aurora", "Light 3D gas" (Options chips) / plan field `plan.background.loop`; no request field.
- **Switch:** `BG_LOOPS` (`engine/background.py:67-68`), ON on qa and prod. The list is read at run time from `backgrounds/loops/index.json` in the assets bucket (`engine/bg_loops.py:38,112-124`); the bucket could not be read, so the list below is the repository copy `backend/scripts/hero_loops_index.json:4-15` (the file `publish` uploads). Whether the live index holds exactly these four is UNKNOWN from the repository; tracker R389B says "13 loop files" were copied to prod (4 loops x 3 files + the index).
- **Every loop** (all: 10 s seamless, 30 fps, 300 frames, stored 1920 x 1080):

| Loop id | Title | Palette | Mode | Text colour | Mood tags | Description (index) | May sit under theme |
|---|---|---|---|---|---|---|---|
| `gas-brand-dark` | Brand gas, dark | brand | dark | #ffffff | tech, calm, science, night | "Slow blue-violet gas with cyan highlights on a navy black; calm dark middle." | midnight |
| `gas-ember-dark` | Ember gas, dark | ember | dark | #ffffff | tense, energy, history, drama | "Orange embers and smoke curling on a warm black; the liveliest of the set." | sunrise |
| `gas-aurora-dark` | Aurora gas, dark | aurora | dark | #ffffff | calm, nature, science, wellness | "Teal-green veils drifting on a deep sea black; soft and quiet." | midnight |
| `gas-brand-light` | Brand gas, light | brand | light | #0b1020 | bright, calm, lifestyle, wellness | "Lavender gas on a paper white, pale in the middle; for dark text." | paper |

- **Which theme a loop may sit under** (`engine/background.py:41,71-73`): the loop's light/dark mode must equal the theme's (paper is the only light one) AND its palette must be in `LOOP_PALETTES`: midnight = brand, aurora; sunrise = ember; paper = brand. So sunrise can only ever get the ember loop, paper only the light one.
- **How it is picked:**
  1. With `BG_LOOPS` on, the director's menu gains a "Premium 3D loops" part listing only the loops that fit the theme, with the instruction "Prefer one of these whenever its mood fits the topic; answer "none" only when none fits and a style above is clearly closer" (`engine/background.py:46-49,160-161`).
  2. No usable answer: the first fitting loop whose mood tags contain the video's mood (calm, bright, tense), else the procedural style of the mood (`engine/background.py:171-172`). Tags that match a mood: brand-dark = calm, ember = tense, aurora = calm, light = bright and calm.
  3. A creator's words can name one (A4 below): no model call then (`engine/background.py:146-154`).
  4. The procedural choice is always stored too: it plays if the loop cannot (switch off, index unreadable, theme changed) (`engine/background.py:139-140`, `engine/renderer.py:27-35`).
- **9:16, 1:1, 4:5:** the stored loop is 16:9; other shapes take the largest centred crop (`engine/bg_loops.py:183-192`). In 9:16 that is a 608 px wide strip of the 1080p file enlarged about 1.78 times, so it is softer (`docs/HERO_LOOPS_3D.md:96`).
- **4K:** the engine only ever plays `1080.mp4`; above 1440p frames are decoded at half size and enlarged with bicubic filtering plus one level of grain (`engine/bg_loops.py:18,195-200,283-294`); on the 4K canvas the background is made at half the canvas and doubled (`engine/canvas.py:105-106`). The 4K master file is never used by the engine.
- **If the file cannot be fetched or decoded in a render:** the still background is drawn for the rest of that render function, not retried per frame (`engine/canvas.py:59-76`).
- **After an edit of the theme:** the loop is kept only while it still fits, else dropped and the procedural style follows the new theme (`engine/background.py:186-189`).
- **Availability:** QA and prod.

## A4. The words that ask for a background [LIVE]

- **Name:** Background (Options section on iOS and Android) / no API field: the phrase is appended to the `prompt` (`backend/lambdas/capabilities_api.py:89`: "there is no request field").
- **Rule 0:** nothing is read unless the text contains `background`, `backdrop` or `fondo` (`engine/background_wish.py:13,40`). Words work only where at least one of `BG_ANIMATED` / `BG_LOOPS` is on (`engine/v3/director.py:370,372,384`).
- **Exact rules** (all case-insensitive, `engine/background_wish.py:14-24`):

**No moving background** (`_NONE_RE`, wins over everything else):
```
\bno\s+(?:moving|animated|3[\s-]?d|motion)\s+(?:background|backdrop)
|\bwithout\s+(?:a\s+|an\s+)?(?:moving|animated|3[\s-]?d)\s+(?:background|backdrop)
|\b(?:still|static|plain|fixed|simple)\s+(?:background|backdrop)
|\bno\s+background\s+(?:animation|motion|movement)
|\bfondo\s+(?:fijo|est[aá]tico|quieto|liso|sin\s+movimiento|sin\s+animaci[oó]n)
|\bsin\s+fondo\s+(?:animado|3[\s-]?d|en\s+movimiento|en\s+3[\s-]?d)
```
**A 3D background** (`_3D_RE`):
```
\b3[\s-]?d\b[^.\n]{0,30}\b(?:background|backdrop)
|\b(?:background|backdrop)\b[^.\n]{0,20}\b3[\s-]?d\b
|\bfondo\b[^.\n]{0,25}\b3[\s-]?d\b
|\b3[\s-]?d\b[^.\n]{0,15}\bfondo\b
|\bfondo\s+tridimensional
```
**Any moving background** (`_ANIM_RE`):
```
\b(?:animated|moving|motion|live|smoke|smoky|gas|nebula|flowing)\s+(?:background|backdrop)
|\b(?:background|backdrop)\s+(?:that\s+moves|animation|in\s+motion)
|\bfondo\s+(?:animado|en\s+movimiento|con\s+movimiento|de\s+humo|de\s+gas|que\s+se\s+mueve)
```
**A colour or mood word right at the word background** (`_COLOUR_BG_RE`: the single word before `background`/`backdrop`, optionally with `3D`, `smoke`, `gas` or `animated` between; or the word after `fondo`, optionally after `3D`, `animado`, `en 3D`, `de humo`, `de color`, `en`, `color`):
```
\b([a-záéíóúñü]+)\s+(?:3[\s-]?d\s+)?(?:smoke\s+|gas\s+|animated\s+)?(?:background|backdrop)\b
|\bfondo\s+(?:3[\s-]?d\s+|animado\s+|en\s+3[\s-]?d\s+|de\s+humo\s+)?(?:de\s+color\s+|en\s+|color\s+)?([a-záéíóúñü]+)
```
**Colour word lists** (`WISH_WORDS`, `engine/background_wish.py:28-33`) and what each look means (`WISH_LOOKS`, lines 26-27: loop palette, mode, theme it needs, nearest procedural palette):

| Look | English words | Spanish words | Loop | Theme set (if none sent) | Procedural stand-in |
|---|---|---|---|---|---|
| brand | purple, violet, blue, indigo, brand | morado, morada, violeta, azul, púrpura, purpura, lila | `gas-brand-dark` | midnight | gas on violet |
| ember | warm, orange, fire, fiery, ember, embers, red, amber | cálido, calido, cálida, calida, naranja, fuego, brasas, rojo, ámbar, ambar | `gas-ember-dark` | sunrise | gas on ember |
| aurora | green, teal, aurora, turquoise, emerald | verde, turquesa, esmeralda | `gas-aurora-dark` | midnight | gas on forest |
| light | light, white, bright, pale | claro, clara, blanco, blanca, luminoso, luminosa | `gas-brand-light` | paper | gas on violet (light mode) |

- **What the reader returns** (`request_wish`, lines 36-53): `none` (still) if a "no" rule matches; else `loop` when "3D" or a colour word is found (a colour alone, "a blue background", already asks for the 3D loop); else `animated` when a moving word is found; else nothing.
- **The phrases the apps offer** (capabilities `looks.backgrounds.ask`, `capabilities_api.py:91-93`; strings `common/i18n.py:413-418` EN, `924-929` ES). Each entry: `id`, `label`, `say` (the phrase appended to the prompt), `theme` (the Colors it needs, null = any):

| id | Label EN | `say` EN | Label ES | `say` ES | theme |
|---|---|---|---|---|---|
| `gas-brand-dark` | Purple 3D gas | with a purple 3D background | Gas 3D morado | con un fondo 3D morado | midnight |
| `gas-ember-dark` | Warm 3D embers | with a warm 3D background | Brasas 3D cálidas | con un fondo 3D cálido | sunrise |
| `gas-aurora-dark` | Green 3D aurora | with a green 3D background | Aurora 3D verde | con un fondo 3D verde | midnight |
| `gas-brand-light` | Light 3D gas | with a light 3D background | Gas 3D claro | con un fondo 3D claro | paper |
| `animated` | Any moving background | with an animated background | Cualquier fondo en movimiento | con un fondo animado | null |
| `none` | Still background | no moving background | Fondo fijo | con fondo fijo | null |

  The four loop entries are listed only with `BG_LOOPS` on; the last two with either switch on. The capabilities object also carries `animated`, `loops_3d` (the two switches), `chosen_by: "director"` and a note: EN "Moving backgrounds behind text scenes are chosen for each video. Videos made from your photos keep a still background." / ES "Los fondos en movimiento detrás de las escenas de texto se eligen para cada video. Los videos hechos con tus fotos mantienen un fondo fijo." (`common/i18n.py:412,923`). All twelve `say` phrases were run through the reader locally and return what the label says.
- **What a named look does to the theme:** with no `theme` in the request the video takes the theme the look needs (table above; `engine/v3/director.py:370-371`). With a `theme` sent that cannot carry the look (for example "purple 3D background" with Sunrise), the theme stays, the wished loop is not in the menu, and the procedural `gas` in the nearest allowed palette plays (`engine/background.py:147-154`; `docs/LOOK_AWARE_OPTIONS_DESIGN.md:27`).
- **"3D" with no colour:** the fitting loop whose tags contain the video's mood, else the first fitting loop (`engine/background.py:147-148`).
- **Priority, highest first** (`engine/v3/director.py:369-385`):
  1. Own photos attached, or a whiteboard video: no moving background and the words are not even read (`bg_wish = None`).
  2. Words "no moving background": still background; recorded as `research.background = {"by": "request", "style": "none"}`.
  3. Words naming a colour or "3D": that loop (or its procedural stand-in), no model call; `by = "request"`. This also overrides the data-heavy rule.
  4. Words "animated / moving background": a moving background for sure (data-heavy rule skipped), the director still picks which.
  5. No words: data-heavy video (half or more of the beats are chart, area, bar_race, pie, scatter, stacked, table, matrix, funnel, pictogram, ranking, scale_compare, map, code or equation; `engine/background.py:43-44,80-86`) keeps the still background.
  6. Otherwise the director's pick, else the mood.
  There is no form field with its own priority: the Options chip IS the words.
- **Under look Auto:** a 3D or moving wish leaves "footage" (the real look) as the only look Auto may pick (`engine/art_direction.py:254-256`).
- **Honest limit:** the phrase stays in the request the writer reads, so a script may mention the background (`docs/HERO_LOOPS_3D.md:116`).
- **Availability:** QA and prod.

## A5. When the video keeps a still background, and where a background is visible

**No moving background is chosen at all when** (`engine/v3/director.py:369-372`, `engine/renderer.py:104`):
- the person's own photos are in the request (`photos`); the code tests `photos` only, see Quality observations 1 for own videos;
- the video is a whiteboard video (paper sheet, theme forced to paper);
- the creator wrote the "no" words;
- half or more of the beats are data scenes and no wish was written;
- both switches are off;
- the sketch style is neon or night (a plan may hold a background, the renderer ignores it).

**Where the chosen background is visible** (`engine/renderer.py:169-175`): the renderer paints it first on every scene whose type is not `image`, then the scene draws on top. So it shows behind scenes that leave the frame open (titles, kinetic text, lists, quotes, stats, diagrams, steps, charts and the other drawn graphics) and is covered by scenes that fill the frame themselves:
- `image` scenes: full-bleed photo, the background is not even drawn;
- full-screen footage and photo scenes (measured example `docs/HERO_LOOPS_3D.md:93`: a 9:16 video where the loop showed only 8.5 to 19.1 s, the rest was footage and a photo);
- `vector_scene` (a cartoon scene covers the frame, `engine/scenes/elements/vector_scene.py:119`);
- `presenter` scenes over a backdrop or drawn ground (they paint "over the whole canvas", `engine/scenes/elements/presenter.py:1073-1084`);
- any scene that carries a real backdrop (next item).
Which other full-frame scene types cover it was not audited scene by scene.

**In a cartoon video** the director still chooses a moving background (unless photos are attached) but it is visible only where a presenter scene ends up with no backdrop: no stage plan for the cast (`unplaced`) or the backdrop package could not be fetched (`presenter.py:1073,1081`); the characters then stand on the theme background with a soft glow (`presenter.py:1085-1088`).

## A6. Real backdrops under text scenes (R424) [LIVE on QA, SWITCHED OFF on prod by default]

- **Name:** none for the creator / scene prop `backdrop`; knob `text_backdrops_on` (and `media_invariant_on` for scenes that fell back from a picture).
- **How it is set:** automatic only, decided at plan time with no model (`engine/backdrop_plan.py:1-15`, wired in `engine/timeline.py:257-261`).
- **Which scenes:** title, quote, stat, counter, definition, kinetic_text, bullets, checklist, ranking, versus, table, timeline, steps, chart (`engine/backdrop_plan.py:20`). Only the real ("footage") look with the paper sketch style, never a recording, whiteboard or cartoon video (`backdrop_plan.py:25-30`).
- **What goes behind, in order of preference** (`backdrop_plan.py:5-9,147-166`): (1) the nearest photograph of the video itself, (2) a frame (35 % in) of one of the video's own stock clips, (3) a dark 3D loop picked by mood and palette (`bg_loops.pick`, only `gas-brand-dark` and `gas-aurora-dark` qualify: `engine/timeline.py:344-355`), (4) the procedural background in the mood's style (calm aurora, bright bokeh, tense smoke) with a seed per scene.
- **What it changes:** the picture is blurred past recognition, darkened to at most 32 % of white, drifts slowly sideways with a 5 % zoom; the scene is drawn with a dark palette even under the paper theme (text lifted to 4.5:1); never cropped onto a face (`engine/backdrop.py:10-16,34-40,79-82`). It REPLACES the video's own moving background on that scene (`engine/renderer.py:172-175`).
- **Limits:** with `sourcing_v2_on` one picture backs at most 2 scenes (1 when the video has two pictures, none with one), never next to the scene that shows it sharp, never a diagram, map, drawing or illustration (`backdrop_plan.py:33,75-77,125`).
- **Availability:** QA on, prod off by stage default (table at the top).

## A7. Creator-facing background and colour OPTIONS, and what each look honours (R197)

| Surface | Colors (`theme`) | Background | Source |
|---|---|---|---|
| API | `theme`: `midnight` \| `paper` \| `sunrise`, optional, default absent (writer picks) | none; words in `prompt` only | `sf_launcher.py:126,227-230`; `capabilities_api.py:89` |
| Web | Options "Colors": Auto, Midnight, Paper, Sunrise; hidden and not sent when the look does not honour colours, with one footnote line | **no Background control** | `frontend/src/lib/create.ts:79,209`; `Composer.tsx:1146-1147`; `frontend/src/lib/looks.ts:292-294` |
| iOS | Options "Colors" chips (Auto + 3) | Options "Background" chips: Auto + the server's `ask` list narrowed by Colors; the chosen `say` phrase is appended to the description | `mobile/ios/VideoMK/CreateOptionsSheet.swift:99-118`, `VideoSettingsSheet.swift:371-387`; `Packages/VideoMKCore/Sources/VideoMKCore/OptionsRules.swift:23-65`, `GenerateBody.swift:11,24` |
| Android | Options "Colors" swatches (only with the look picker) | Options "Background" chips, same rule | `mobile/android/app/src/main/kotlin/com/videomk/app/ui/OptionsSheet.kt:115-116`, `ui/VideoSettingsSheet.kt:449-450`, `core/OptionsRules.kt:21-63`, `core/GenerateBody.kt:19,33` |

Rules shared by iOS and Android (`OptionsRules`): Background is offered only for a look that honours it, when the server lists phrases, and when nothing of the person's own (photos, clips, library items, a deck) is attached; picking Colors that do not fit the chosen Background resets Background to Auto and says so; with Colors Auto every phrase is shown; a hidden choice is kept but never sent.

**What each look honours** (capabilities `looks.options[].honours`, `common/look_choice.py:38-39,376`):

| Look | honours | Why |
|---|---|---|
| auto | colors, background | Auto then only picks looks that can show the choice (`art_direction.py:251-259`) |
| real | colors, background | |
| whiteboard | (nothing) | theme forced to paper, no moving background |
| cartoon | colors | the sky and floor of the drawn ground and the panels follow the theme; a full-frame backdrop covers the background |

The server never refuses an option a look ignores: it accepts and ignores silently (`docs/LOOK_AWARE_OPTIONS_DESIGN.md:68`).

---

## B. THE CARTOON WORLD

## B1. The vector scene catalog

### B1.1 Size and composition [LIVE]

The index ships in the code (`backend/lambdas/common/vector_catalog_index.json`, built 2026-11-27, Cohere Embed v4 vectors; reader `common/vector_catalog.py:22-58`). It holds **177 items**:
- **157 flat-vector cartoon scenes**: 139 drawn for 16:9 and 18 drawn for 9:16 (ids starting `tall_`);
- **20 hidden photo-like "presenter backdrops"** (5 rooms x 4 shapes, raster JPEG, knob `presenter_backdrops_on`: QA on, prod off; listed only while the knob is on, `common/vector_catalog.py:49-58`).

Of the 157 cartoon scenes: 1 is retired (`tall_lighthouse_cliff`, `disabled`, reason "no flat ground: characters float (owner 2026-11-28)"; skipped by search, `common/vector_catalog.py:83`), 3 are held back for their rotating wind turbines (`offshore_wind_farm`, `solar_wind_farm`, `tall_wind_turbines_vertical`; `engine/vector_policy.py:165-167`). **153 can be offered.**

There are also three prototype scenes bundled with the code (`forest_path`, `mountain_cabin`, `seaside` in `engine/assets/vector_scenes/`), reachable only through the element's `scene` prop, which no planner prompt offers (`engine/scenes/elements/vector_scene.py:42-45`). [INTERNAL]

- **How a creator influences it:** no control names a scene. The catalog is searched by meaning with the request text (first 300 characters), a setting phrase a small model writes ("3-8 English words: the kind of landscape or place an illustration of this topic would show"), and neighbour places (B2.3). Scene ids cannot be sent in a request.
- **Categories (all 177; counts):** business 20 (all hidden presenter backdrops), weather 16, nature 13, tech 13, history 12, kids 10, transport 8, finance 8, sport 8, home 8, city 8, energy 8, medicine 8, space 8, science 7, agriculture 6, abstract 5, education 5, travel 4, seasons 2.
- **Moods (38 different words; counts):** calm 18, warm 15, wonder 12, fresh 11, cheerful 10, cosy 9, bright 8, dramatic 8, serene 7, professional 6, modern 5, friendly 5, lush 5, clean 5, urban 4, futuristic 4, creative 4, adventurous 4, moody 3, playful 3, wild 3, industrial 3, solid 2, grand 2, free 2, cool 2, charming 2, joyful 2, crisp 2, hopeful 2, relaxed 2, and one each of dreamy, energetic, powerful, quiet, mysterious, magical, industrious.
- **Other fields per scene:** `tags` (free words), `topics`, `use_for`, `avoid_for`, `palette` (five colours), `layers`, `svg_kb`, `motion`.

### B1.2 Motion [LIVE]

Every catalog scene has a slow push-in (the nearest layer grows 7 %) and a sideways pan (2.5 % of the width) with parallax between depth layers (`engine/vector_scene.py:107,112-114`). Scenes are drawn "on twos": 15 drawings a second, each held two frames (`engine/vector_scene.py:169`). Extra motion by tag (`engine/vector_motion.py:9-16,23`):

| Motion kind | What moves | Scenes that have it |
|---|---|---|
| `drift` | clouds, boats, fish, birds, trains, cars, planes travel across | 111 |
| (none) | only the push-in and pan | 40 (20 of them the raster presenter backdrops) |
| `wiggle` | fish tails, flags, laundry, antennas swing about a pivot | 27 |
| `sway` | plants: tops move most, roots stay | 26 |
| `twinkle` | stars and window lights pulse | 16 |
| `bob` | boats and floating things rise and fall | 15 |
| `rise` | smoke, steam, balloons climb, grow and fade | 13 |
| `flicker` | flames, lamps, neon wobble in brightness | 3 |
| `rotate` | turbine blades, wheels | 3, all HELD BACK (the cut-out leaves stubs at the hubs and a clipped blade) |

Flags are a special case (R274): the pole and hoist stay still, only the cloth waves (about 2.8 s per cycle, 4.5 % travel at the fly end); a flag that cannot be split safely is frozen (`engine/vector_flag.py:1-15,24-25`). All motion closes on itself over the scene's length.

### B1.3 Shapes [LIVE]

- A scene is drawn for ONE shape and never stretched. 16:9 videos use the landscape scenes; 9:16 the tall ones; **1:1 uses the landscape scenes and shows the middle 56 % of the width; 4:5 uses the tall scenes and shows the middle 70 % of the height** (`engine/vector_policy.py:160-162`; `engine/vector_scene.py:184-204`). A subject near the edge of a landscape scene can fall outside a square frame (`docs/VECTOR_SCENE_POLICY.md` section 10).
- So a 9:16 or 4:5 cartoon video has 18 scenes to draw on (16 after the retired and held-back ones), a 16:9 or 1:1 video 139 (137).
- The presenter backdrops have a picture per shape (no crop).
- 4K: rasterised at no more than 2560 px on the long side and enlarged (`engine/vector_scene.py:171`).
- A scene whose package cannot be fetched becomes a plain card with its caption line (`engine/scenes/elements/vector_scene.py:80-107`).

### B1.4 Every scene (id: title), by category

Marks: (T) = tall, drawn for 9:16; (HELD) = held back; (RETIRED); (HIDDEN) = presenter backdrop behind `presenter_backdrops_on`. Per-scene mood and motion are in the index file.

- **abstract (5):** abstract_desert_moon: Desert moon; abstract_dunes_minimal: Minimal dunes; abstract_misty_lake_minimal: Minimal misty lake; abstract_mountain_layers: Layered mountains; abstract_waves_geometric: Geometric waves.
- **agriculture (6):** dairy_farm_barn: Dairy farm; greenhouse_rows: Greenhouse rows; rice_terraces: Rice terraces; tall_sunflower_field: Sunflower field (T); vineyard_hills: Vineyard hills; wheat_field_tractor: Wheat field.
- **business (20, all HIDDEN):** coworking_loft_16x9 / _1x1 / _4x5 / _9x16: Creative co-working studio; home_office_cosy_16x9 / _1x1 / _4x5 / _9x16: Cosy home office; meeting_glass_16x9 / _1x1 / _4x5 / _9x16: Glass meeting room with city skyline; office_bright_16x9 / _1x1 / _4x5 / _9x16: Bright open office; studio_neutral_16x9 / _1x1 / _4x5 / _9x16: Minimal neutral studio.
- **city (8):** city_skyline_day: City skyline by day; city_skyline_dusk: City skyline at dusk; harbour_boats: Harbour with boats; old_town_street: Old town street; skyscraper_district: Financial district towers; stone_bridge_river: Stone bridge over river; suburb_street_morning: Suburban street; tall_city_tower: City tower and sky (T).
- **education (5):** classroom_window_view: Classroom window view; home_garden_backyard: Backyard garden; kitchen_window_garden: Kitchen window with garden; library_interior_view: Library interior; study_desk_window: Study desk with window.
- **energy (8):** cooling_tower_steam: Cooling tower; desert_solar_plant: Desert solar plant; ev_charging_street: EV charging street; geothermal_steam: Geothermal plant; hydro_dam: Hydroelectric dam; offshore_wind_farm: Offshore wind farm (HELD); power_lines_sunset: Power lines at sunset; tall_wind_turbines_vertical: Wind turbines (T, HELD).
- **finance (8):** bank_building: Classic bank building; coin_hills_whimsical: Coin hills; container_port_cranes: Container port; financial_district_night: Financial district at night; market_square_stalls: Market square; office_tower_dusk: Office towers at dusk; stock_exchange_facade: Exchange building; tall_skyline_vertical: Skyline (T).
- **history (12):** cave_valley_stone_age: Stone age cave valley; dutch_windmill_polder: Dutch windmill; egypt_pyramids_desert: Pyramids in the desert; greek_temple_ruins: Greek temple ruins; japanese_pagoda_garden: Pagoda garden; medieval_castle_hill: Medieval castle on a hill; medieval_village_street: Medieval village street; old_harbour_fort: Harbour fort; roman_aqueduct: Roman aqueduct; silk_road_oasis: Silk road caravan camp; tall_castle_tower: Castle tower (T); viking_fjord: Viking ship in a fjord.
- **home (8):** bedroom_window_morning: Bedroom window; campus_quad_autumn: Campus quad; library_entrance_hall: Library hall; living_room_plants: Living room; playground_empty: Playground; school_building_exterior: School building; science_museum_exterior: Science museum; tall_home_garden_vertical: Home garden (T).
- **kids (10):** candy_hills: Candy hills; cloud_kingdom: Cloud kingdom; forest_cottage_kids: Forest cottage; pirate_cove_island: Pirate cove; rainbow_meadow: Rainbow meadow; snowman_field_kids: Snowman field; space_playground_kids: Space playground; tall_rainbow_vertical: Rainbow (T); toy_village: Toy village; underwater_castle_kids: Underwater castle.
- **medicine (8):** dna_lab_window: Lab window view; health_clinic_garden: Clinic garden; hospital_exterior: Hospital building; microscope_lab_bench: Lab bench with microscope; pharmacy_street: Pharmacy storefront; research_lab_dusk: Research lab at dusk; spa_stones_pond: Wellness pond; tall_hospital_tower: Hospital (T).
- **nature (13):** autumn_forest_path: Autumn forest path; coast_cliffs: Sea cliffs and coast; desert_canyon: Desert canyon sunset; flower_meadow: Flower meadow hills; mountain_lake: Mountain lake at dawn; pine_forest_valley: Pine forest valley; river_valley_morning: River valley at sunrise; savanna_acacia: African savanna; snowy_peaks_cabin: Snowy peaks with cabin; tall_forest_trail: Forest trail (T); tall_lighthouse_cliff: Lighthouse on a cliff (T, RETIRED); tropical_beach: Tropical beach with palms; waterfall_jungle: Jungle waterfall.
- **science (7):** alien_planet_surface: Alien planet surface; deep_ocean_reef: Coral reef underwater; farmland_patchwork: Farmland patchwork; glacier_arctic: Arctic glacier; moon_base_surface: Moon surface and Earth; observatory_night: Observatory under the stars; volcano_island: Volcano island.
- **seasons (2):** spring_orchard: Spring orchard; winter_village: Winter village.
- **space (8):** galaxy_planets_view: Planets and galaxy; mars_surface_rover: Mars surface; space_station_earth: Space station over Earth; submarine_deep_sea: Submarine in the deep; tall_ocean_lighthouse_night: Night lighthouse (T); tall_rocket_vertical: Rocket launch (T); tall_space_vertical: Space view (T); telescope_hill_stars: Telescope on a hill.
- **sport (8):** basketball_court_park: Outdoor basketball court; cycling_road_hills: Cycling road; football_stadium: Football stadium; running_track: Running track; skate_park: Skate park; ski_slope_lifts: Ski slope; swimming_pool: Swimming pool; tennis_court: Tennis court.
- **tech (13):** circuit_board_city: Circuit board city; data_center_landscape: Data center landscape; factory_skyline: Factory and industry; laboratory_building: Science laboratory; modern_office_exterior: Modern office building; robotics_lab_window: Robotics lab window; rooftop_city_view: Rooftop city view; satellite_dish_field: Satellite dish field; server_corridor: Server corridor; smart_city_day: Smart city; solar_wind_farm: Solar and wind farm (HELD); tall_future_city_vertical: Future city (T); workshop_exterior: Workshop and garage.
- **transport (8):** airport_runway_plane: Airport runway; bicycle_lane_city: City bicycle lane; cargo_ship_sea: Cargo ship at sea; highway_interchange: Highway interchange; railway_station_platform: Railway station; rocket_launch_pad: Rocket launch pad; suspension_bridge_traffic: Suspension bridge; tall_train_viaduct: Train on a viaduct (T).
- **travel (4):** airport_apron_sky: Airport and planes; camping_lake_night: Camping by the lake; road_trip_highway: Road trip highway; train_through_hills: Train through the hills.
- **weather (16):** autumn_lake_reflection: Autumn lake; canyon_river_rafting: Canyon river; cherry_blossom_temple: Cherry blossom path; iceberg_sea_polar: Iceberg sea; mangrove_coast: Mangrove coast; misty_lake_dawn: Misty lake at dawn; mountain_pass_road: Mountain pass; savanna_sunset_acacia: Savanna sunset; snowy_forest_night: Snowy forest at night; spring_hills_flowers: Spring hills; sunrise_over_ocean: Sunrise over the ocean; tall_snow_peak_vertical: Snow peak (T); tall_sunset_beach_vertical: Sunset beach (T); tall_waterfall_forest: Waterfall (T); thunderstorm_plains: Storm over plains; tropical_river_jungle: Tropical river.

Some catalog categories do not describe the picture (for example `submarine_deep_sea` and `tall_ocean_lighthouse_night` are filed under "space", `stone_bridge_river` under "city", lakes and beaches under "weather"); search is by meaning vectors, not by category.

## B2. When cartoon scenes appear, and what stands behind the characters

### B2.1 The only way into a cartoon video today [LIVE]

- **Name:** look "Cartoon" (label "Illustrated" / "Ilustradas" for the older style option, `common/i18n.py:406,917`; the look picker belongs to another slice) / API `look: "cartoon"` (also `cast`, `extras`), the older `style: "cartoon"`, or the older `presenter: "<character id>"`.
- **Rule (R319, tightened by R323):** a cartoon video exists ONLY when the cartoon style was selected in a form field. Words never do it: not "as a cartoon", not "explained by a fox", not "dibujos animados", not a children's topic (`engine/art_direction.py:155-166`; `engine/vector_policy.py:68-76`). Under Auto no cartoon recipe is ever offered, and a last gate turns any cartoon recipe back into footage (`art_direction.py:239-241,360-362`). A cartoon or character scene that still reaches a non-cartoon plan is replaced by an ordinary scene and logged `CARTOON_NOT_ASKED_DROPPED` (`art_direction.py:169-186`; called at `engine/v3/director.py:333`).
- **Switches needed:** `PRESENTERS` for the look itself (`art_direction.py:346`), `VECTOR_SCENES` for catalog backdrops (`art_direction.py:382`); both on in qa and prod.
- **Words still read inside a selected cartoon video:** which characters ("a fox and a bear explain ..."), a conversation, a board (`art_direction.py:100-152`). Not this slice.
- **Tracker status:** R319 "BUILT, merged to main; not deployed"; R323 "IN PROGRESS" in `docs/REQUIREMENTS_TRACKER.csv`, while the code on main already enforces both. Whether the running stages carry this commit cannot be told from the repository.

### B2.2 The old share rules: 20 / 40 / 60 %, the classifier, serious and ambiguous topics [SWITCHED OFF: unreachable code]

`engine/vector_policy.py` still contains the full policy for sprinkling cartoon scenes into ordinary videos:
- `style` values `auto` | `cartoon` | `real` (line 17); shares: 20 % under auto (`SHARE_AUTO`), 40 % for children's topics (`SHARE_KIDS`), 60 % when cartoon was asked (`SHARE_CARTOON`) (lines 20-22);
- at least 5 expected beats under auto, 3 for kids (lines 23-24); menu of 3 scenes (6 for cartoon) (line 25); a scene at most twice (line 26); 4 to 12 seconds (line 27);
- kids skill `kids-family`; light skills explainer-education, funny-light, inspiration-motivation, health-wellbeing, travel-places; serious skills (never) news-explainer, product-marketing, history-story, mystery-true-crime, biography-profile, comparison-versus, coding-tutorial, deck-explainer, photo-memories, recap-summary; ambiguous skills (a small model decides) science-wonder, tutorial-howto, listicle-ranking, finance-business (lines 30-37);
- the classifier prompt (lines 40-47) and never rules: flag off, style real, own media, deck, web research, LinkedIn (lines 191-218).

**None of the auto / kids branches can run in production code.** The only caller of `vector_policy.decide` is `art_direction.policies`, only when the look is already cartoon, and it passes `style: "cartoon"` and then overwrites the result: share = 20 % (`BACKDROP_ONLY_SHARE`), never the first beat (`engine/art_direction.py:382-385`). So today:
- the 20 %, 40 % and 60 % shares, the minimum-beats rule, the serious / ambiguous lists and the LinkedIn rule decide nothing;
- the classifier still runs once in a cartoon video, only to write the "setting" phrase the catalog is searched with; its yes/no is ignored (`vector_policy.py:222-223`);
- `style: "real"` and the "real footage / no cartoons / imágenes reales / sin dibujos" words (`vector_policy.py:52-54`) still make the video real through the look decision (`art_direction.py:137-139`), not through this policy.

### B2.3 What a cartoon video actually gets [LIVE]

- **Every beat is a `presenter` scene** (one or more characters on screen); the look must hold for 100 % of the time in the cartoon world and at least 80 % with a character (`art_direction.py:14-16,26`).
- **Full-screen cartoon scenes with no character** (`vector_scene`): at most 20 % of the video's time, never the first or last beat, never two in a row, only an id from the video's own list, a scene at most twice, not on a silent beat; extras become character scenes (`art_direction.py:28,872-876`; `vector_policy.py:322-360`). The writer is told "at most one beat in five as an establishing shot" (`art_direction.py:507-509`).
- **The backdrop behind the characters** is chosen with no model in the loop beyond the search (`art_direction.stand_backdrops`, lines 437-476):
  1. Start from catalog scenes that can hold this cast in this shape (stand zone + stage plan, B2.4); retired and held-back scenes are out.
  2. Sea rule: if the request (or the classifier's setting) matches the sea pattern, only backdrops whose id, tags or title name water may be used. Pattern (`art_direction.py:406`): `\b(?:seas?|seaside|seashore|oceans?|oceanic|beach\w*|coast\w*|shores?|tides?|waves?|whales?|dolphins?|marine|lighthouses?|islands?|lakes?|rivers?|harbou?rs?|reefs?|underwater|playas?|oc[eé]anos?|costas?)\b`. Water words in the catalog (`art_direction.py:407`): sea, ocean, beach, lake, river, coast, shore, harbour, harbor, pond, reef, waves, underwater, lagoon, bay, cove, marina.
  3. Rank by topic: the request, the setting phrase, and neighbour places for eleven topic families (`NEIGHBOURS`, `art_direction.py:391-403`: sea, space, forest, mountain, desert, farm, city, school/history, energy, health, weather). A backdrop scoring at least 0.24 (`CREDIBLE`) is "the topic's own place"; up to 3 are kept, full-size-figure backdrops first.
  4. Nothing credible: for a sea topic the drawn beach; otherwise the best matches for the neutral query "a quiet outdoor place with open ground: a meadow, a park, a garden, a square" (`art_direction.py:390,473-476`).
  5. Nothing at all holds the cast: the drawn ground (meadow, or beach for a sea topic) (`art_direction.py:427-429,446-448,900-902`). Characters always stand on something.
- **How many places a video has** (`art_direction.py:754-766,910-918`): one character, fewer than 6 presenter scenes or one backdrop: one place. One character with 6+ scenes and 2+ backdrops: places shared out evenly, at most 3, each at least 3 scenes. A conversation (2+ characters): ONE place, except from 10 presenter scenes on it changes place once, at the chapter break nearest the middle (R212).
- **Creator control:** none directly (topic words only). `theme` changes the drawn ground's colours.

### B2.4 The drawn ground (meadow / beach) [LIVE]

- **Ids:** `ground_floor` (meadow) and `ground_beach` (`engine/stand_zone.py:27-29`). Drawn by code, no file, the same pixels for the same theme and time (`engine/procedural_ground.py:1-6`).
- **Meadow:** sky gradient from the theme, a sun (light theme) or a moon with craters (dark themes), three drifting clouds, two rows of rolling hills, a grass floor from the horizon to the bottom edge with a lighter rim, faint perspective stripes and seven grass tufts (`procedural_ground.py:104-156`).
- **Beach:** the same sky; above the horizon a sea band with drifting glints and a foam line; below it dry sand with pebbles instead of grass ("the floor is DRY SAND, never water", `procedural_ground.py:77-101,152-154`).
- **Horizon:** 60 % of the height in 16:9 and 9:16, 58 % in 1:1 and 4:5 (`common/vector_stand_zones.json`, `zones.ground_floor.horizon`).
- **Colours:** dark themes (midnight, sunrise) give dusk, the paper theme gives day (`procedural_ground.py:30-55`).
- **When:** only as the fallback in B2.3 steps 4-5; never a pick of the catalog search.

### B2.5 Stand zones and stage plans: where characters may stand [INTERNAL, decides what a creator sees]

- Each backdrop has a **stand zone** (walkable ground minus hazards: water, sky, a void behind an edge, stairs) in `common/vector_stand_zones.json`, and a **stage plan** per shape and cast size in `common/vector_stage_plans.json`: one straight ground line, the x of every figure, the board rectangle (`engine/stand_zone.py:1-13`, `engine/stage_plan.py:1-24`). Placement is never decided by a model; the writer's `side` is ignored over a backdrop.
- **Counts from the shipped files (public catalog: hidden, retired and held-back excluded):** 59 of 157 scenes have a usable zone. Backdrops with a stage plan, by shape and cast size:

| Shape | 1 character | 2 | 3 | (4, not offered) |
|---|---|---|---|---|
| 16:9 | 55 | 46 | 41 | 33 |
| 1:1 | 52 | 50 | 48 | 44 |
| 9:16 | 2 | 2 | 2 | 1 |
| 4:5 | 3 | 2 | 2 | 2 |

  With `presenter_backdrops_on` (QA) five more per shape and cast size. The two drawn grounds hold 1 to 4 in every shape.
- **Layout modes** (`engine/stage_plan.py:13-16`): 16:9 `side` (the group on one side, the board on the other) or, for exactly two characters with a wide clear gap, `between` (one at each edge, the board between); 9:16, 1:1, 4:5 `above` (figures in a row on the ground line, the board across the top).
- **Figure size** (`stage_plan.py:45-47,58-60`): 16:9 figure height 60 / 54 / 50 % of the frame for 1 / 2 / 3 characters; square and tall 55 / 50 / 44 % of the span from the top margin to the feet row; never under 18 % of the frame; a group is never drawn below 85 % of nominal (a backdrop that would need that is refused).
- **Cast size:** the product serves 1 to 3 (`common/look_choice.py:25`, `presenter.py:48`); plans for 4 exist in the data but no request can ask for 4.
- **Hard check:** any presenter scene whose feet would be off the ground loses its backdrop (`art_direction.py:933-934`).

## B3. The characters as drawn

### B3.1 The ten cast ids [LIVE with the cartoon look]

Flat cut-out vector figures, front-facing, one shared rig: head, torso, upper and lower arm, hand (six swappable shapes), one fused straight piece per leg, two eye states, three mouths, an optional tail (`engine/vector_presenter.py:1-17,36`). Looks from `engine/assets/vector_characters/<id>/meta.json`; relative size from `engine/scenes/elements/presenter.py:39-41`; energy / gesture size / tempo (layout v2 only) from `engine/character_gestures.py:594-597`.

| Id | Name | Role (EN / ES) | Looks | Size | Tail | Energy, size, tempo (v2) |
|---|---|---|---|---|---|---|
| `ines` | Inés | Teacher / Profesora | senior woman, light tan skin, short wavy white-grey hair, round glasses, rose cardigan, cream blouse, teal trousers | 1.00 | no | 1.00, 1.00, 1.00 |
| `david` | David | Engineer / Ingeniero | young man, dark brown skin, short black fade, mustard hoodie with headphones round the neck, grey jeans, white sneakers | 1.02 | no | 0.90, 0.95, 0.95 |
| `priya` | Priya | Doctor / Doctora | middle-aged woman, medium brown skin, long black hair in a low ponytail, white lab coat over a teal top, stethoscope, navy trousers | 1.04 | no | 1.00, 0.95, 1.00 |
| `mateo` | Mateo | Chef / Chef | man, olive tan skin, short dark brown hair and short beard, white chef shirt, green apron, grey checked trousers, brown shoes | 1.03 | no | 1.15, 1.05, 1.05 |
| `fox` | Fox | Guide for children / Guía para niños | bipedal fox, orange-red fur, teal scarf, navy waistcoat, brown boots | 0.95 | yes | 1.20, 1.04, 1.15 |
| `owl` | Otto | Owl professor / Búho profesor | bipedal owl, chestnut-brown feathers, cream face and hands, round gold glasses, olive tweed waistcoat, dark-red bow tie, brown trousers, tan shoes | 0.95 | yes | 0.80, 0.92, 0.85 |
| `bear` | Bruno | Caring bear / Oso cariñoso | bipedal bear, honey-brown fur, teal knitted jumper with a cream zigzag, blue trousers, brown boots | 1.04 | no | 0.90, 1.05, 0.80 |
| `cat` | Mika | Curious cat / Gata curiosa | bipedal cat, grey tabby fur with white paws, orange hoodie, navy trousers, white-and-red sneakers | 0.96 | yes | 1.00, 0.94, 1.05 |
| `parrot` | Paco | Travelling parrot / Loro viajero | bipedal scarlet macaw, scarlet feathers, blue feathered hands, yellow neckerchief, grey boots | 0.94 | yes | 1.25, 1.05, 1.20 |
| `turtle` | Tula | Wise turtle / Tortuga sabia | bipedal turtle, soft green skin, olive shell, small backpack with orange straps, sand trousers, brown hiking boots | 0.97 | yes | 0.72, 0.90, 0.75 |

Order shown to creators: ines, david, priya, mateo, fox, owl, bear, cat, parrot, turtle (`engine/presenter_policy.py:78`). Default when nothing decides: `ines` (`presenter_policy.py:82`). How a character is chosen (form field `cast` / `presenter`, topic words, partner rules) belongs to the looks slice.

Four more character folders exist with no description and no reference in the code: `leo`, `mia`, `nora`, `sam` (`engine/assets/vector_characters/`). [INTERNAL, unreachable]

### B3.2 Framing: how much of the figure is shown [LIVE; depends on `cartoon_layout`]

Two layout systems exist; the plan of each video says which (`cartoon_layout`: `v1` default, `v2` on QA; prod UNKNOWN, table at the top). A third (`sketchboard_layout_v3_on`, QA on) takes over for videos that are mostly hand-drawn boards (`presenter.py:416-419`).

**v1** (`presenter.py:627-742`):
- Over a backdrop: whole figures with their feet on the backdrop's stored ground line; 16:9 the character at one side and the board on the other; other shapes the board above.
- No backdrop, one character: 16:9, 1:1 and 4:5 from the waist up at one side (default left, x 23.5 % of the width), the card beside it; 9:16 the whole figure below the card, standing just over the caption band (`_layout_plain`, lines 658-686).
- No backdrop, 2 or 3 characters (`group_layout`, lines 696-742): 16:9 from the waist up, one (or two) at the left and one at the right, the content between them, each figure 88 % (two) or 78 % (three) of a single presenter's size; 1:1 and 4:5 with captions: whole figures in a row with their feet just above the caption lines, content above their heads; 9:16: whole figures in a row over the caption band, content above.
- The content card never starts above 320 (9:16) or 160 (1:1, 4:5) design units from the top, so the corner mark never lands on a title (`presenter.py:404`).

**v2** (`engine/cartoon_layout.py:1-22,52,86-99`): a table per shape, cast size and kind of content; whole figures always (nothing cut by the frame or hidden behind captions). Arrangements: `solo` (no content: cast centred, as tall as the band allows), `beside` (cast at one side), `flank` (cast at both sides, content between), `stack` (content across the top, cast in a row under it), `depth` (the speaker in front, listeners behind at 75 % size and slightly higher). Figure heights as a share of the frame height, first choice per case:

| Shape | 1, no content / with content | 2, no content / with | 3, no content / with |
|---|---|---|---|
| 16:9 | solo 0.66 / beside 0.64 | solo 0.64 / flank 0.56, beside 0.52 | solo 0.60 / beside 0.54, flank 0.52 |
| 9:16 | solo 0.52 / beside 0.40, stack 0.34 | solo 0.50 / stack 0.29, depth 0.40 | solo 0.38 / stack 0.26, depth 0.36 |
| 1:1 | solo 0.60 / beside 0.58 | solo 0.58 / flank 0.48, stack 0.36 | solo 0.56 / beside 0.36, stack 0.32, depth 0.46 |
| 4:5 | solo 0.62 / beside 0.58, stack 0.40 | solo 0.58 / flank 0.44, stack 0.38, depth 0.46 | solo 0.52 / stack 0.34, beside 0.34, depth 0.36 |

  Characters shrink (down to 76 % of the table height) before the text does; card text never under 38 design units; v2 never gives a smaller figure or content area than v1 (`cartoon_layout.py:53,74,78-83`). In 9:16 v2 also lays out against the platform's own zones (TikTok, Reels, Shorts: 320 units at the bottom, 130 at the right) with one-line captions for pages of up to four words (`cartoon_layout.py:117-122`).
- **Creator control over framing:** none. The scene prop `framing` (`auto`, `full`, `three_quarter`, `waist_up`; `presenter.py:46`, `vector_presenter.py:749-781`) exists but the writer is told "Do not write `character`, `cast` or any layout" (`art_direction.py:525`). [INTERNAL]

### B3.3 Entering, idle life, mouth [LIVE]

- **Entering:** a character steps in from its own edge of the picture at the start of a scene (0.10 s, plus 0.16 s per position in a group, a 55-unit side step over 0.75 s, leaning into the move and settling) unless the scene before already showed the same conversation group, or the same single character on the same side (`presenter.py:352-353`; `presenter_policy.py:500-501`; `character_gestures.py:871-872`). It is a short step in, not a walk across the frame; the walking rig (`engine/vector_character.py`) is not used by the presenter scenes.
- **Between scenes (v2 only):** when the same cast stood differently in the scene before, the figures hold their old places for 0.20 s and then glide and resize over 0.38 s (`cartoon_layout.py:60`; `presenter.py:1066-1067,1118-1132`).
- **Breathing:** the chest rises about 1.3 % and the head rides on it, period about 3.8 s (v2: 2.2 %, shoulders lift too) (`engine/vector_character.py:196-199`; `character_gestures.py:610`).
- **Blinks:** irregular, 2.4 to 5.4 s apart, sometimes a double blink (`vector_character.py:172-193`).
- **Weight shift:** the hips move from one foot to the other every 5 to 10 s (`character_gestures.py:893-894`); arms at rest drift between four relaxed poses, never two straight sticks (`character_gestures.py:74,959-978`). Tails sway, more while speaking (`character_gestures.py:1250`).
- **Idle life runs on the video's clock**, so it does not jump at a cut (`presenter.py:330-331`).
- **Mouth:** three shapes (closed, half, wide), driven by the word timings of the narration, not the audio. v1: the mouth opens once per syllable (vowel group) inside each word and closes between words (`presenter.py:285-302`). v2: from the letters of each word: a, e, o = wide; i, u, y = half; m, b, p = closed; other consonants = half; each shape held at least two frames; the mouth does not snap shut in gaps of three frames or less (`character_gestures.py:644-704`).
- **Head:** nods on the stroke of most gestures and on about half of the other stressed words, never closer than 0.8 s (`character_gestures.py:815-819`); v2 adds head and chest accents on stressed words and looks toward the listener.

### B3.4 The gesture vocabulary [LIVE]

No model decides gestures: the words of the narration and their timings do (`character_gestures.py:1-6`). The stroke lands 0.06 s before its word and is held. At most one meaningful gesture per sentence; v1 caps at 13 a minute with hands away from rest at most 70 % of the talk; v2 22 a minute times the character's energy (`character_gestures.py:56-58,602-605`). Gestures stay between waist and shoulders with open hands; nobody points with a finger; only the wave goes higher. With no room beside the body the same gesture is made in front of the chest (`character_gestures.py:99-108`).

Priority order when a sentence could carry several: wave, count, compare, shrug, present, thumb, chop, open, offer, beat (`character_gestures.py:34`).

| Gesture | What it looks like | Trigger (`_candidates`, lines 295-367) | Trigger words, EN and ES first, then other languages (lines 178-201) |
|---|---|---|---|
| `wave` | one open hand raised and waved (2 Hz) | a greeting among the first three words of the FIRST sentence; or a goodbye word anywhere in the LAST sentence | Greeting: hello, hi, hey, welcome / hola, bienvenido, bienvenida, bienvenidos, bienvenidas, buenas, buenos / hallo, willkommen, servus, moin, bonjour, salut, bienvenue, olá, ola, oi, ciao, buongiorno, benvenuti, benvenuto, hoi, welkom. Goodbye: bye, goodbye, thanks, thank / adios, adiós, gracias, hasta, chao / tschüss, tschüs, danke, wiedersehen, merci, revoir, obrigado, obrigada, tchau, adeus, grazie, arrivederci, doei, dag, bedankt |
| `count` | fingers held up: one, two or three | (a) the sentence starts with an ordinal (also after "and", "then", "y", "luego"); (b) a list "a, b and c" (commas then a list word: and, or, y, o, e, und, oder, et, ou, en, of): one finger per item; (c) a number word of 2 or 3 | Ordinals: first, firstly, second, secondly, third, thirdly / primero, primera, segundo, segunda, tercero, tercera / erstens, zweitens, drittens, premièrement, deuxièmement, troisièmement, primeiro, terceiro. Numbers: one, two, three, 1, 2, 3 / dos, tres / zwei, drei, deux, trois, dois, três, due, tre, twee, drie (a lone "one" or "1" does not trigger: the number must be at least 2) |
| `compare` | two hands, one for each side, at different heights | a contrast word or phrase; from the fourth word on: one hand on the most stressed word before it, the other on the contrast word; at the start of a sentence: the "other hand" alone | but, however, instead, whereas, versus, vs, yet / pero, sino, aunque / aber, jedoch, sondern, mais, cependant, pourtant, porém, contudo, però, invece, maar, echter. Phrases: on the other hand, on the contrary / sin embargo, en cambio, por otro lado / auf der anderen seite, en revanche, par contre, por outro lado |
| `shrug` | both palms open, shoulders up | the sentence ends with "?" and has at least 3 words | any question |
| `present` | the whole open hand toward the content | a pointing word, sentence of at least 3 words | this, these, here, look, see, watch, notice / aquí, aqui, mira, miren, observa, este, esta, estos, estas, fíjate / hier, schau, schaut, sieh, seht, voici, regarde, regardez, ici, olha, olhem, veja, guarda, guardate, ecco, qui, kijk |
| `thumb` | thumb up | a praise word | great, perfect, exactly, excellent, awesome / genial, perfecto, excelente, exacto, bravo / genau, super, toll, prima, richtig, perfekt, klasse, exactement, parfait, ótimo, perfeito, exatamente, esatto, perfetto, precies, goed |
| `open` | both palms open (emphasis) | a strong word, or a sentence ending in "!" (then on its most stressed word); at least 3 words | very, really, important, key, never, always, must, every, everything, all, huge, best, most, essential, remember / muy, importante, clave, nunca, siempre, todo, todos, mejor, esencial, recuerda / sehr, wichtig, immer, niemals, très, toujours, jamais, muito, sempre, molto, mai, heel, altijd, nooit, belangrijk |
| `chop` (v2 only) | the edge of the hand comes down on the word | a "no" word, or a number written in digits of 4 or more; at least 3 words | no, not, never, dont, cant, cannot, stop, nothing / nunca, jamás, nada, ningún / nicht, kein, keine, nie, nichts, pas, jamais, rien, não, non, mai, niente, niet, geen, nooit |
| `offer` (v2 only) | one open palm held out low, turned up | a word for "I / we / our"; at least 3 words | i, me, my, we, our, us / yo, mi, nosotros, nuestro, nuestra / ich, wir, unser, je, nous, notre, eu, nós, nosso, io, noi, ik, wij, ons |
| `beat` | a small lift of the forearm at rest | stressed words with no other gesture, at least 1.6 s apart (v2: 1.0 s); a speaker whose hands were still for 4 s (v2: 0.9 s) gets one open hand on the most stressed word of the next sentence | none |

A language with no words in these lists still gets the question shrug, the "!" emphasis and the beats (`character_gestures.py:176-177`). The writer is told to use ordinals, contrasts and pointing words because they become gestures (`art_direction.py:541`).

### B3.5 Listeners in a conversation [LIVE]

A character that is not speaking (`presenter.py:327-361`; `character_gestures.py:862-869,943-957,1225-1231`):
- keeps its mouth closed, turns and leans slightly toward the speaker;
- nods now and then, 0.18 s after the speaker's longer words (more than five letters);
- holds its hands loosely together in front (ines, priya, david, mateo, owl, bear, cat, parrot, turtle and the five hidden humans) or keeps its arms at its sides (the fox: its forearms are too short) (`character_gestures.py:77,601`); a scene shorter than 4.2 s is too short to fold the hands;
- keeps the hands together across a cut when it listened in the scene before or listens in the next.
The speaker is drawn last, so its gestures pass in front of the listeners (`presenter.py:1110`). All two or three characters stay on screen for the whole conversation.

### B3.6 What sits beside the characters [LIVE]

One content area per scene, fading in over the first 0.4 s (`presenter.py:1089-1109`):
- **Card:** a heading (up to 48 characters) and up to 4 points (60 characters each) that appear as the narration says them; the first within 0.7 s of the scene start, each next within 0.6 s (`presenter.py:47,823-828`). Over a cartoon backdrop the card is a solid dark panel with a shadow; without one, the theme's glass card (`presenter.py:814-820`).
- **Small bar chart:** 2 to 5 bars with a unit.
- **Picture:** a stock photograph found from `image_query`.
- **Hand-drawn board:** up to 8 items drawn by a marker while the character speaks (needs the whiteboard switch).
- **Nothing new:** a "talk" line keeps what the scene before showed (`art_direction.py:919-928`).
A hand may come over a card's empty margin (36 units) but never over its text, a board or a picture (`presenter.py:365`).

### B3.7 The person's own photos and videos in a cartoon video: the hero stage [LIVE]

- **Name:** none for the creator / knob `cartoon_media_layout` = `hero` (default) | `classic`. Resolved once per video: plan field, else environment `CARTOON_MEDIA_LAYOUT`, else `hero` (`engine/cartoon_hero.py:19-32`; `engine/timeline.py:324`). The launcher never writes the plan field, so every new video is `hero` unless an environment variable says otherwise (none found in the repository).
- **The four options the owner was shown** (`docs/CARTOON_MEDIA_STAGING_2026-11-30.md:24-58`); only A and the earlier layout exist in code:

| Option | Idea | In code |
|---|---|---|
| A "Hero stage" | the person's picture is the biggest and brightest thing; the cartoon world recedes behind it; the narrator is a smaller guide beside or under it | **yes: `hero` (default)** |
| B "Split stage" | picture in one half, a bigger narrator in the other, a plain colour field instead of the cartoon scene | no |
| C "Full-bleed + guide" | the picture fills the frame, the narrator's head in a round window | no |
| D "Screen in the world, large" | a larger screen inside the full-colour world, a small narrator | no |
| (before) | the screen inside the stage plan's board rectangle, the world in full colour | **yes: `classic`** |

- **What `hero` does** (`cartoon_hero.py:41-53,97-110`; `presenter.py:562-624,1017-1059,1071-1084`):
  - The person's photo or video moment is shown WHOLE in a rounded screen that takes the picture's own shape; a different-shaped photo of the same moment sits over a blurred copy of itself; nothing is drawn over it.
  - The cartoon world behind recedes: colour x 0.45, a soft blur, a 22 % haze of its own sky tint, eased in over 0.45 s; it stays receded across consecutive media scenes.
  - The screen grows from 92 % of its size while it fades in.
  - Layout table (shares of the frame; region x0-x1, narrator height):

| Frame | Tall picture | Square picture | Wide picture |
|---|---|---|---|
| 9:16 | beside, x 0.045-0.675, narrator 0.31 H | same | narrator BELOW, x 0.04-0.96, narrator 0.235 H |
| 16:9 | beside, x 0.10-0.50, narrator 0.50 H | beside, x 0.06-0.56 | beside, x 0.04-0.675 |
| 1:1 | beside, x 0.04-0.50, narrator 0.30 H | beside, x 0.04-0.56 | below, x 0.075-0.925, narrator 0.18 H |
| 4:5 | beside, x 0.045-0.675, narrator 0.31 H | same | below, x 0.04-0.96, narrator 0.235 H |

  Two or three guides are each 71 % of a single one (85 % with layout v2, which also uses larger guides: 0.38 / 0.60 / 0.40 / 0.40 beside; `cartoon_layout.py:105-106`). A figure is never under 18 % of the frame height.
  - A media scene with no backdrop of its own inherits the nearest presenter scene's backdrop, so a run of media scenes shares one world (`presenter_policy.py:427-441,463-464`).
  - A video moment plays once from the scene's start and holds its last frame; several photos of one moment share the scene, each on screen for an equal part, cross-fading (`presenter.py:1017-1056`).
- **`classic`:** the screen inside the board rectangle in wide frames; in tall and square frames the media takes the upper 52 to 55 % and the characters are drawn down to 72-76 % of their size (`presenter.py:524-528,572-605`). The world keeps full colour.
- **Rule from R246:** attaching own photos or videos no longer forces the real look when cartoon was selected; under Auto they still give the real photo story (`art_direction.py:323-333`).

## B4. Hidden and extra characters; 3D avatars

### B4.1 The five human presenters [LIVE on QA by request only, SWITCHED OFF on prod]

- **Knob:** `presenter_humans_on` (QA on, prod off; `common/presenter_humans.py:7-18`). `HIDDEN = True` in the catalog: even on QA they are not listed in capabilities or any picker, never cast by topic or by Auto; a request must name one in `presenter` or `cast` (and select the cartoon look). With the knob off the id is refused as an unknown value. The engine can always draw them from a saved plan.
- **The five** (`common/presenter_humans.py:24-75`; one shared body rig, swappable heads, hair and outfits; all size 1.07):

| Id | Name | Role EN / ES | Looks | Energy, size, tempo |
|---|---|---|---|---|
| `amara` | Amara | Executive host / Presentadora ejecutiva | adult woman, deep brown skin, short natural black curls, camel blazer over an ivory shell, charcoal trousers, brown oxfords; "contrast" face (filled lips, shaded nose) | 0.95, 1.00, 0.95 |
| `elena` | Elena | Senior analyst / Analista senior | senior woman, fair skin, silver-grey bob with a side part, ochre knit sweater over a pale shirt collar, slate trousers, dark shoes | 0.85, 0.95, 0.90 |
| `daniel` | Daniel | Keynote speaker / Conferenciante | adult man, light skin, short brown hair with grey temples, navy suit, pale blue shirt, burgundy tie, black oxfords | 0.95, 1.00, 0.95 |
| `kenji` | Kenji | Product lead / Responsable de producto | young man, light warm skin, black hair swept to the side, sky-blue open-collar shirt with rolled sleeves, stone trousers, white sneakers | 1.05, 1.02, 1.08 |
| `samuel` | Samuel | Mentor / Mentor | senior man, medium-dark brown skin, short white-grey hair and short beard, rectangular glasses, burgundy sweater over a pale shirt collar, charcoal trousers, brown shoes | 0.80, 0.92, 0.82 |

- They fold their hands while listening like the others (`character_gestures.py:598-601`).
- **Their backdrops:** the 20 hidden "presenter backdrops" (bright open office, glass meeting room with skyline, cosy home office, co-working loft, neutral studio; one picture per shape; knob `presenter_backdrops_on`, QA on, prod off). They enter the same catalog search as every scene when the knob is on.

### B4.2 3D avatars [PLANNED]

`docs/AVATARS.md` and `docs/AVATARS_3D.md` (26 Nov 2026) are research: licence reading (MetaHuman / Unreal, NVIDIA Audio2Face-3D), one GPU experiment and cost estimates. The recommendation is "Do not build anything yet" (`docs/AVATARS_3D.md:254`). No file under `backend/lambdas` mentions Audio2Face, MetaHuman or MuseTalk. Nothing a creator can reach.

---

## Doc vs code mismatches

1. `docs/VECTOR_SCENE_POLICY.md` section 1 says the request text "make it a cartoon", "illustrated style", "dibujos animados" acts as `style: cartoon`. Code: words never ask for cartoon (`engine/vector_policy.py:68-76`, `engine/art_direction.py:155-166`); the regex `_CARTOON_RE` (`vector_policy.py:50-51`) is defined and no longer used by `resolve_style`.
2. `docs/VECTOR_SCENE_POLICY.md` sections 2-3 describe shares of 20 / 40 / 60 % and the topic table as behaviour. The note at its top says they describe the time before 28 Nov; in code they are unreachable (the only call forces cartoon and overwrites the share with 20 %, `art_direction.py:383-384`).
3. `docs/VECTOR_SCENE_POLICY.md` section 10: "QA only; prod has neither the flag nor a catalog bucket". `backend/stages.json:52` has `"vectorScenes": true` for prod; tracker R389B records catalog vectors copied to prod.
4. `docs/BACKGROUNDS_ANIMATED.md:5,55`: "Nothing is enabled for users", "on in QA only". The same file's last line and `backend/stages.json:50-51` say prod is on.
5. `engine/bg_animated.py:1` docstring: "PROTOTYPE, not used by any scene yet"; `engine/bg_loops.py:2`: "nothing in the engine imports this module yet"; `docs/HERO_LOOPS_3D.md:28`: "Not imported by anything yet". Both modules are imported and used (`engine/background.py:20`, `engine/renderer.py:28-35`, `engine/canvas.py:63-76`).
6. `engine/background.py:3` docstring: "Off unless BG_ANIMATED=1 (QA only for now)". On for prod in `stages.json`; and `enabled()` is also true with only `BG_LOOPS` (line 64).
7. `docs/BACKGROUNDS_ANIMATED.md:57`: "Videos of the person's own photos and deck videos get none." Code (`engine/v3/director.py:369-372`) excludes own photos and whiteboard videos; that condition has no deck test of its own (whether a deck's pages arrive as `photos` was not determined).
8. `docs/BACKGROUNDS_ANIMATED.md:22`: mesh "light mode is the prettiest". Code forbids mesh in light mode (`engine/background.py:99-100`).
9. `docs/BACKGROUNDS_ANIMATED.md:24,30` and `bg_animated.py:55`: default loop 10 s. The director writes 12 s for procedural backgrounds (`engine/background.py:36`).
10. `docs/SEA_BACKDROP_2_2026-11-28.md:8`: `CARD_TOP` = 9:16 310, 1:1 150, 4:5 150. Code: 320 / 160 / 160 (`presenter.py:404`).
11. `docs/CARTOON_GROUND_2026-11-28.md:42`: "Of 157 backdrops: 123 eligible for characters". Shipped zones file: 59 public scenes usable (`common/vector_stand_zones.json`); `docs/CARTOON_STAGE_PLANS_2026-11-29.md:86` records the drop "125 to 61 of 159".
12. `docs/CARTOON_GROUND_2026-11-28.md:238`: the drawn ground holds "1 to 3 characters". Stored plans hold 1 to 4 (`common/vector_stage_plans.json`, `ground_floor`).
13. `docs/LOOK_AWARE_OPTIONS_DESIGN.md:31,79,92` (sections 1, 4 and the first build note): iOS has no Colors or Background. Its own last line (R207) and the code say iOS has both (`mobile/ios/VideoMK/CreateOptionsSheet.swift:99-118`).
14. `docs/LOOK_AWARE_OPTIONS_DESIGN.md:28`: Whiteboard and Cartoon "were off on prod at that writing". `stages.json:54-55` has both on for prod.
15. `docs/CARTOON_MEDIA_STAGING_2026-11-30.md` section 2 step 1: "the narrator glides from the centre to its place beside the screen". Tracker R274: "the narrator does not glide across the frame (it keeps its step-in)"; gliding exists only with layout v2 (`presenter.py:1066-1067`).
16. `engine/scenes/elements/presenter.py:3`: the character is "one of ... Inés, David, Priya, Mateo, the Fox". The cast has ten (plus five hidden) (`presenter.py:39-43`).
17. Capabilities note `cap.look.auto_note` (`common/i18n.py:404`): "We choose: photos and footage, with cartoon scenes only where they suit the topic." shown when the cartoon switch is on (`capabilities_api.py:83`). Code: Auto never uses cartoon scenes (R319).
18. `cap.look.cartoon_note` (`common/i18n.py:407`): "Adds animated cartoon scenes." A cartoon video is every beat a character scene with at most 20 % full-screen cartoon scenes (`art_direction.py:26-28`).
19. Tracker rows R319 ("not deployed") and R323 ("IN PROGRESS") against main, where both are enforced in code.

## Quality observations (facts only)

1. **Own videos are not in the "keep still" test.** `engine/v3/director.py:369,372` test `photos` only; the same function computes `own = bool(photos or video_assets)` at line 184 and does not use it there. A request with own video clips and no photos would get a moving background chosen and the background words read. Whether uploads of only videos populate `photos` elsewhere was not determined. The capability note and the apps say own media keeps a still background.
2. **A cartoon video still pays for a background choice it almost never shows.** The condition at `director.py:372` has no cartoon test; the choice is visible only when a presenter scene has no backdrop. `docs/LOOK_AWARE_OPTIONS_DESIGN.md:71` lists skipping it as an "optional saving"; not done.
3. **A colour word alone switches on a moving 3D loop and can change the theme.** Run locally through `request_wish`: "plain white background" returns `{'kind': 'loop', 'look': 'light'}` (paper theme, moving lavender gas): the "plain" rule needs the word directly before "background", so the colour rule wins. "a red background" gives the orange ember loop and the sunrise theme; "bright background please" gives the light loop and the paper theme; "with a still, blue background" gives the brand loop (the comma breaks the "still" rule).
4. **Words with no effect:** "on a dark background", "black background", "fondo oscuro", "no background" return nothing (no rule, no colour word for dark or black).
5. **"a simple background" means "no moving background"** (`_NONE_RE` contains `simple`).
6. **A wished loop is silently replaced when the theme cannot carry it.** `theme: sunrise` plus "with a purple 3D background": no loop, procedural gas on an allowed palette, `by: "request"` still recorded (`engine/background.py:147-154`). Nothing tells the creator. iOS and Android prevent the pair in the Options sheet; the web and the API do not.
7. **Web has no Background control** while iOS and Android do (A7); a web creator can only type the words.
8. **The loop list is not in the repository's runtime path.** The engine reads the bucket index; a missing or broken index means "no loops" with no error (`engine/bg_loops.py:112-124`). The capabilities `ask` list hard-codes the four ids (`capabilities_api.py:92`) and would offer them even when the index is missing.
9. **`engine/vector_policy.py` carries dead policy**: `SHARE_AUTO`, `SHARE_KIDS`, `MIN_BEATS_*`, `KIDS_SKILLS`, `LIGHT_SKILLS`, `SERIOUS_SKILLS`, `AMBIGUOUS_SKILLS`, the LinkedIn and web-research rules and `_CARTOON_RE` cannot affect a video (B2.2). `SHARE_CARTOON` (60 %) is computed and then overwritten.
10. **The classifier's verdict is unused but the call is still made** in every cartoon video (`vector_policy.py:222-223`); its prompt says scenes have "no people", written for the old use.
11. **Very few catalog backdrops can hold characters in tall shapes:** 2 public scenes in 9:16 and 3 in 4:5 (B2.5 table). Most 9:16 and 4:5 cartoon videos must therefore land on those few or on the drawn ground. For a sea topic only `river_valley_morning` is both water-tagged and able to hold a cast (16:9 and 1:1 only), so 9:16 and 4:5 sea videos always get the drawn beach.
12. **Water tagging is by loose words:** the sea filter accepts any scene whose id, title or tags contain a water word (36 scenes), which is how a river valley counts as a sea place (`art_direction.py:415-424`); `docs/SEA_BACKDROP_2_2026-11-28.md` "Not verified" says the same.
13. **Stage plans for four characters exist** (`stage_plan.MAX_N = 4`, data for 4) while requests allow at most 3 (`look_choice.MAX_CAST`); `presenter._stand` slices the cast to 4 and `_layout_v2` to 3 (`presenter.py:487,633`).
14. **Four character folders (`leo`, `mia`, `nora`, `sam`) ship in the engine assets with no metadata and no reference.**
15. **`vector_scene` seconds are handled two ways:** the policy clamps to 4-12 (`vector_policy.py:303`), the element drops a value outside 4-12 (`elements/vector_scene.py:34-35`); `docs/VECTOR_SCENE_POLICY.md` section 10 notes a cartoon scene shorter than 4 s can still occur.
16. **Number gestures stop at three:** the count gesture has shapes one, two, three only; "four" as a word triggers nothing, the digit "4" or more triggers the chop only under layout v2 (`character_gestures.py:93,184,360-363`). Spanish "uno" is not in the number list and `one`/`1` never trigger (the rule needs 2 or more).
17. **Gesture word lists are thinner outside English and Spanish** (for example no Italian or Dutch ordinals, Portuguese has `primeiro` and `terceiro` but no `segundo`: `character_gestures.py:182-183`). Spanish `segundo` is in the list, so a Portuguese "segundo" does trigger through the Spanish entry.
18. **`one`-word ambiguity:** `en` and `of` are in the list-word set as Dutch "and/or" (`character_gestures.py:199`), so an English or Spanish sentence with commas followed by "of" or "en" within four words can be read as a list and get a count gesture.
19. **`cartoon_layout` differs by stage (QA v2; prod last measured v1)**, so the same cartoon request can give a different layout, mouth animation and gesture rate on the two stages (B3.2 to B3.4). Its prod value today is UNKNOWN from the repository.
20. **`cartoon_media_layout: classic` has no switch a person can flip without a deploy or a hand-edited plan** (environment variable or plan field only); it is not in `common/plans.py`.
21. **The "still" background is not still:** its two glows drift (`engine/canvas.py:118-127`); the chip is labelled "Still background".
22. **Catalog categories mislabel some scenes** (submarine and a lighthouse under "space"): harmless for search, misleading for anyone listing the catalog by category.

Variables, options and behaviours documented: 31 (A0-A7: 8; B1: 4; B2: 5; B3: 7; B4: 2; plus the 5 knob rows not otherwise covered: `media_invariant_on`, `sourcing_v2_on`, `sketchboard_layout_v3_on`, `presenter_backdrops_on`, `visual_style_on`).

---

# Final lists for the whole slice (the two sub-parts above carry their own detailed lists as well)

## Doc vs code mismatches (looks, cast, languages)
M1. Stale working checkout. `/Users/chleiva/code/videomk` is at `e8297175` (28 Nov), 1151 commits behind `origin/main` `7bf8c81c`. Anyone reading that folder sees the pre-R246/R319/R323/R359 behaviour and a `stages.json` where prod has no whiteboard/cartoon. Read `origin/main`.
M2. docs/CREATE_API.md "Presenter characters": "server switch `PRESENTERS`: QA on, production off" and the cast "(`ines`, `david`, `priya`, `mateo`, `fox`)". Code: `backend/stages.json` prod has `presenters: true`; the cast has ten ids (`presenter_policy.py:78`). Same doc, `style: "whiteboard"`: "`WHITEBOARD` (QA on, prod off)"; prod has it on.
M3. docs/CREATE_API.md "Looks" table: `style: "cartoon"` = "up to 60 percent of the scenes are cartoon scenes from our catalog" and `auto` = "cartoon scenes ... at most about 20 percent (40 percent for children's topics)". Code: `style: "cartoon"` is the full cartoon LOOK with a character in every scene (`art_direction.py:140-149`); under Auto no cartoon scene can appear at all (`art_direction.py:374,382`; validator :169). The shares 20/40/60 in `vector_policy.py:20-22` are dead for those paths (in a cartoon video the share is overwritten to 20 %, :384).
M4. `capabilities.looks.style` (legacy) still tells the creator, for Auto: "We choose: photos and footage, with cartoon scenes only where they suit the topic." and for cartoon "Illustrated: Adds animated cartoon scenes. Good for children's topics and simple ideas." (`capabilities_api.py:83-84`, `i18n.py:404,407`). Neither is true any more (see M3).
M5. docs/CREATE_API.md "What the looks are made of": "`auto` makes a conversation by itself only for a children's or fun video of 30 seconds or more" and "Auto ... one of the recipes above" (six recipes). Code: Auto can only return `footage` or `whiteboard`; the automatic conversation applies only when the CARTOON look was selected with cast auto (`art_direction.py:347`).
M6. docs/CREATE_API.md "Characters that speak different languages": "Without a form choice, the request's own words decide (a French fox, a German bear ...)" and "a request ... that asks for lines in other languages is never ... blocked". Since R319/R323 the words decide the languages only inside a cartoon selected in the form; otherwise the video is made in one language with note code `needs_cartoon` (`polyglot.py:192-193`, `v3/director.py:239`). The doc's later R323 paragraph says "several languages do NOT make a cartoon video", so the doc contradicts itself.
M7. `engine/presenter_policy.py` module docstring (lines 1-23) and docs/PRESENTERS.md describe a presenter in "a few beats", "about one beat in three", chosen by words or by Auto for children's/tutorial videos, "PRESENTERS ... QA on, production off". `presenter_policy.decide` has no caller on main; the only presenter is the cartoon look (every scene), selected in the form.
M8. `engine/whiteboard_policy.py` docstring: Auto "the producer's kind of video must suit it AND one small model call must agree (`_classify`)". `whiteboard_policy.decide` has no caller; Auto's whiteboard choice is the art director's single call (`art_direction.choose_auto`), with a different prompt and no "nothing needs real pictures" test.
M9. `common/first_video.py` docstring and `backend_stack.py:172` comment: "QA only, production unchanged". `backend/stages.json` prod has `firstVideoPolicy: true`.
M10. docs/REQUIREMENTS_TRACKER.csv rows R275, R277, R278 say "NOT DEPLOYED (branch ...)", R317/R319 "merged; not deployed", R323 and R359 "IN PROGRESS / Not live", while all of them are merged in main (`art_direction.py`, `look_choice.py`, `experimental.py`). The tracker cannot be used to tell what is live.
M11. `i18n.py:493,1000` keep "Made from your photos: the {look} look is not used with your own photos." (`look.choice.own_photos`) and `look.note.cartoon_photos` / `characters_photos` / `whiteboard_photos`; `look_choice.resolve` no longer produces `own_photos`, and `looks.resolve` uses the `*_photos` sentences only for a DECK now (`looks.py:201`), so a deck request with a whiteboard wish in words would be told "Made from your photos: the whiteboard look is not used for videos of your own photos."
M12. docs/CREATE_API.md says the Looks capabilities example shows `with_photos: false` for whiteboard and cartoon and "if they attach photos after choosing, fall back to Auto"; code returns `with_photos: True` for every look (`look_choice.py:373`) (the doc's later R246 paragraph says so too; the example block above it was not updated).

## Quality observations (facts, with file:line)
Q1. Cartoon conversation words are read on one path only. With the picker (`look: "cartoon"`, cast auto) the words "two characters talking", "three animals", "on a board" are NOT read: only `named_cast` runs (`art_direction.py:126-132`). The same words ARE read with the legacy `style: "cartoon"` (:140-149). docs/CREATE_API.md says "Once cartoon is selected, the words can still name ... 'two characters talking' is a conversation ... 'characters who draw on a board' adds the board", which holds for `style` but not for `look`.
Q2. `style: "cartoon"` + `presenter: "none"` silently gives an Auto video (no cartoon, no note): `art_direction.py:140` skips the cartoon branch and nothing records it. `look: "cartoon"` + `presenter: "none"` still gives a cartoon with an automatically cast character.
Q3. Note and video can disagree for "whiteboard" asked in WORDS on a news-like request: the pre-check answer marks it adapted with "the whiteboard look is not used for news and real events" (`looks.py:209-216`, serious = news words or the request check's `serious`), but the engine makes the whiteboard video anyway (`art_direction.py:343-344` returns before the `serious` test at :345).
Q4. Polyglot has no client control: no `cast_languages`, `{id, language}` or `translation` anywhere in `frontend/src`, `mobile/ios/VideoMK`, `mobile/android/app/src/main` (grep for `cast_languages`, `translation`), although capabilities publishes `looks.cast.languages` with the note "Choose one per character" (`i18n.py:486`). Since words alone no longer start a polyglot video, the feature is reachable only through the API or by typing languages into the prompt after selecting Cartoon.
Q5. `look_choice.MIX_MIN_SECONDS` reason code is `mix_too_short` in the pre-check answer (`look_choice.py:273`) but `too_short` in the engine's record (`art_direction.py:314`), the same code a too-short conversation uses.
Q6. Whiteboard look kept with own media (R246) versus the whiteboard enforcement (`art_direction.py:716-752`): a real picture is allowed only once per 30 s, never first or last, max 20 % of the time. A creator who picks Whiteboard and attaches several photos keeps the look but most photos cannot be full scenes; how they are shown is in Part W. Worth a product check.
Q7. Auto silently loses the whiteboard candidate when the creator chose any Colors theme or typed a moving-background wish (`art_direction.py:251-259`), and (with `price_floor` on) whenever the request was not priced as whiteboard (`price_floor.py:158-169`). Nothing tells the creator that Colors narrowed Auto.
Q8. `WHY` texts for `presenter`, `conversation`, `presenter_board` and `candidates` logic for them are unreachable under Auto (`art_direction.py:215-223,239-241`); `cap.look.*` legacy labels remain. Dead text a translator or designer may still edit.
Q9. The hidden human presenters are never listed by capabilities, even with the knob on: the cast picker is built from `presenter_policy.ORDER` (`capabilities_api.py:118,155`), which excludes them, and `look_choice.capabilities` keeps only ids in `CAST_IDS` (`look_choice.py:27-29,387-388`). With `presenter_humans_on` on they are accepted by the API (`look_choice.py:111-124,154`) but no client can show them.
Q10. Automatic casting order quirks (`presenter_policy.py:129-148`): in a children's video the topic test order is bear, cat, parrot, turtle, owl, and "health/doctor/sleep" are bear words, so a children's health video gets Bruno the bear, never Priya; "sleep" is both a bear word and a doctor word. In a non-children's video the chef is tested before the doctor and engineer ("food", "bread", "dish" win over "health").
Q11. Look words exist only in English and Spanish (`looks.py:61-86`) although nine narration languages are enabled; a French or German "as a whiteboard video" relies on the request check model's reading (`looks.py:193-194`), which is absent when the check falls back to the deterministic screen.
Q12. `_REAL_RE` treats "no animations" / "without animations" / "sin animaciones" as a wish for the REAL look (`looks.py:63-65`). A real-look video may still be offered hand-drawn board scenes (R317, `engine/board_scenes.py:61-68`), so "real footage only, no animations" can still contain drawn boards; only the knob `board_scenes_in_any_video` excludes them.
Q13. The `characters` alias: `look: "characters"` and `look: "presenters"` are accepted as `cartoon` (`look_choice.py:23`); capabilities never lists them; docs mention only `presenters`.
Q14. A NEGATIVE whiteboard sentence selects the whiteboard look: "no whiteboard please" / "do not use a whiteboard" match `_WHITEBOARD_RE` (`looks.py:66-68`) and `looks.wishes` has no negative test for it (:88-100); the negative regex `whiteboard_policy._NOT_RE` (`whiteboard_policy.py:25-26`) is only read by `whiteboard_policy.wish/decide`, which have no caller. Only the phrases that also match the REAL words ("real footage", "no drawings" does NOT) prevent it. Found by the whiteboard sub-audit; regex re-read by me, not run.
