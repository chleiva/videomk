# R519: the creator's picture choice (On / Off / Auto): what exists today, where the planner overrides it, and the design of the rule

Date 4 Dec 2026. Tracker row R519. Phase 1: read-only review, **USD 0** (no model, speech, image or render call; no deploy, no
knob touched, no engine code changed; offline probes on saved fixtures only).

## The owner's rule (4 Dec 2026, after reading docs/EVAL_VIDEO_AI_NEWS_R516.md)

Not a bug to patch: the planner's question "does this topic need pictures?" needs a deep review.
* The planner may decide yes / no **only when the creator left it on automatic**.
* If the creator **selected pictures (photos)**, the planner does not even ask: the video has pictures.
* If the creator said **no pictures**, there is no question and no pictures.
* "When the user selects photos it should bring photos."
* The question only makes sense in auto mode (including external photos and the creator's own photos). The photo ladder stays;
  web search may also bring photos if they are safe to use, from sources we have identified as safe.

## 1. What a creator can choose about pictures TODAY

### 1.1 The controls in the three apps (shipped release builds)

All three release builds show the **old Create UI** (the v2 settings sheet is on only in debug or dev builds:
`frontend/src/lib/createV2.ts:4,13-18`, Android `core/CreateSettingsV2.kt:21-29`, iOS `VideoMKCore/CreateV2.swift:22`).

| Control | Web | Android | iOS | Field sent | Default |
|---|---|---|---|---|---|
| Look tile **Auto** ("Picked for your topic") | yes | yes | yes | nothing | **Auto** on all three (server `look_choice.py:382`) |
| Look tile **Real** ("Photos and footage"; v2: "Real footage and photos for what you can see.") | yes | yes | yes | `look: "real"` | |
| Look tile **Whiteboard / Sketch** ("Drawn by hand") | yes | yes | yes | `look: "whiteboard"` | |
| Look tile **Mix** (v2 sheet only, experimental) | dev only | debug only | debug only | `look: "real"` + `ingredients: [stock_video, stock_photo, sketch (+own_media)]` | |
| Look tile **Cartoon** | yes | yes | yes | `look: "cartoon"` (+ `cast`, `extras`) | |
| **Ingredients** under Real / Whiteboard: Stock videos, Stock photos ("Real photographs from our library"), Your photos and videos, Sketchboard | old UI yes (`LookPicker.tsx:106-120`) | v2 sheet only | v2 sheet only | `ingredients: [...]` (only when it differs from the default `[stock_video, stock_photo, own_media]`) | |
| **Only use my media** switch (shown only with media attached) | no | yes (`ui/OptionsSheet.kt:84`) | yes (`CreateOptionsSheet.swift:23-29`) | `own_media_only: true/false` | **true**, remembered on the device |
| Own media (upload, My media library, clips) | yes | yes | yes | `media[]`, `library_media[]`, `video_assets[]` | |
| Photos per minute | **no client** | no | no | `max_images_per_minute` 0-10 (API only, `sf_launcher.py:237-241`); a CEILING, never a target | 10 (knob: 14 on QA) |
| A plain "Pictures" or "Photos" on/off control | **none** | none | none | none | |
| "Style" row (auto / editorial / documentary / social) | web v2 only | no | no | `visual_style` (a visual style, NOT a picture switch) | auto |

Words in the request:
* "real photos", "real footage", "stock footage", "no cartoons", "fotos reales" ... -> `look: real` by words (`common/looks.py:63-65`,
  `creative_brief._read` line 464).
* **"use photos", "with lots of photos", "many pictures": not read by any rule** (the regex needs the word "real"). The model reader
  (`common/brief_reading.py`) has no picture field either: its `look` value "real" is the only picture-related reading.
* **"no pictures", "only text", "sin fotos": not read at all.** No field, no refusal, no record.
* The only place such words reach the planner is one soft sentence of the scene menu (`engine/v3/prompts/menu.py:72-73`: "What the
  person's request says about pictures (many photos, only photos, footage, no text cards) wins over these defaults."): the model may
  or may not follow it, and nothing checks it.

So today there is **no "pictures" choice in the product**. The closest things are the Real tile (whose subtitle promises "Photos and
footage"), its ingredients, and "Only use my media". Which existing choices MEAN what:

| Meaning | Existing choices |
|---|---|
| Pictures ON (the creator asked for them) | Real tile; Real ingredients with stock_photo or stock_video; Mix; words "real photos / footage"; own media attached; Only use my media (= on, own pictures only) |
| Pictures OFF | nothing in any app; API `max_images_per_minute: 0` turns off stock photographs only (clips stay); Whiteboard / Cartoon are looks of their own (a whiteboard may still carry one real picture per 30 s, `art_direction.py:27, 735-758`) |
| AUTO | Auto tile (the default) with nothing said about pictures |

### 1.2 The owner's AI-news request (QA 292666c3)

Android 0.1.0 release build (old UI), owner's Max account, dictated prompt. Plan record (`docs/eval_video_ai_news_r516/plan_r1_292666c3.json`):
`look {"chosen": "auto", "applied": "real", "recipe": "footage", "by": "auto", "why": "Real pictures tell this topic best.", "candidates": ["footage"], "share": 1.0, "ok": true, "families": {"graphics": 1.0}}`;
Creative Brief fields: platform, aspect, language only; no media; brief reading `visual: false`.

**So the owner did not select Real: the look was Auto.** Under his rule this is the one case where the planner may decide, and it
decided wrong (R516). Two things in the record made it look as if he had asked for photos: the canned sentence "Real pictures tell
this topic best." (`art_direction.py:221`; with web research Auto has ONE candidate, `footage`, `art_direction.py:238-240`, so no model
judged anything) and `share 1.0, ok true` over 0 % pictures (`art_direction.py:713` counts text graphics as "real").

## 2. What the engine does with each choice (proved)

Proof: `docs/pictures_choice_r519/probe.py` runs the real look decision (`art_direction.decide`), the prompt case (`case_from_v2`),
the beat-sheet guide (`genres.genre_guide`) with S0 answering `visual: false` and `visual: true`, and the words reader
(`creative_brief.read_words`) offline, with the AI-news video's knobs (every quality knob on). Output: `probe_out.json`. No model.

"Density rule" = the R430 `VISUAL TOPIC` paragraph of the beat-sheet prompt (`v3/prompts/genres.py:52-67`): "at least two beats in
three carry a real picture ... never more than two beats in a row without a real picture". It is **the only picture floor** in the
whole planner; it is a prompt sentence, and no code checks it (`v3/stages.py:845` `sheet_problems` has photo and clip CEILINGS only).

| Creator's choice | Look the engine applies | Stock photos / clips allowed | S0 `visual` false (news, ideas, money, software ...) | S0 `visual` true (places, history ...) | What happens to pictures | Explicit choice overridden? |
|---|---|---|---|---|---|---|
| **Auto**, nothing said (encyclopedia topic) | footage (or whiteboard if the topic suits and the knob is on) | yes / yes | **no density rule** | density rule | model's free choice; ideas/numbers steered to text (`menu.py:72`) | n/a (auto) - but wrong default for news/ideas (R516) |
| **Auto**, web-researched topic (the AI-news case) | footage (only candidate) | yes / **no** (`director.py:300` `allow_clips=mode != "web"`) | **no density rule** | density rule | 0 pictures in 292666c3; `why` still says "Real pictures tell this topic best." | n/a (auto) - wrong default + misleading record |
| **Real** tile | footage | yes / yes (no in web mode) | **no density rule** (probe: `"S0 visual false": false`) | density rule | same as Auto: the planner's yes/no decides | **YES**: the model's `visual` answer decides whether a Real video gets the picture rule |
| **Real**, N photos per minute (API) | footage | ceiling N / yes | no density rule | density rule | N is a maximum only (`plan.py:49-59`, `stages.py:896-904`); 0 = no stock photos, clips still on | **YES** (N>0 is never a floor) |
| **Real**, ingredients Stock photos only | footage | yes / no | no density rule | density rule | as Real | **YES** |
| **Real**, ingredients Stock videos only, web topic | footage | **no / no** (`case.py:44-46` + `director.py:300`) | no density rule | density rule | **no stock source left at all**: text only | **YES, silently**: the one source chosen is closed by the web rule |
| **Mix** (real + sketch, 1 min+) | mix | yes / yes (no in web) | no density rule | density rule | boards promoted by code (`board_scenes`), real beats up to the model | **YES** for the real part |
| **Sketch** (whiteboard) | whiteboard | (menu is boards) | no note (one look) | no note | at most 1 real picture per 30 s, never first/last, never two in a row (`art_direction.py:732-776`) | no (a look of its own) |
| **Cartoon** | presenter / conversation | cartoon world | no note | no note | characters and backdrops; own media on the board (R246) | no (a look of its own) |
| Words **"use real photos"** | footage (`by: words`) | yes / no (web) | **no density rule** | density rule | as Real | **YES** (same as Real) |
| Words **"with lots of photos"** | footage (Auto) | yes / no (web) | **no density rule** | density rule | words not read (probe: `words_read {}`); one soft menu sentence | **YES**: the wish is not even recorded |
| Words **"no pictures, only text"** | footage (Auto) | **yes** / no (web) | no density rule | **density rule: "two beats in three carry a real picture"** | words not read; stock photos stay open; a visual topic is told the opposite | **YES**: a refusal is ignored, and for a visual topic contradicted |
| **Own photos attached**, Auto | footage, "Made from your own photos" (`art_direction.py:345-346`) | yes / yes | no note (`genres.py:86` `not case.photos`) | **no note** | photo story: the creator's photos are the pictures (`curate`), stock fills only gaps | no (own media is used); the floor simply does not apply |
| **Own photos attached**, Real | footage (R246 keeps the look) | yes / yes | no note | no note | same photo story | no |
| **Only use my media** | footage, own only | **no / no** (`case.py:42-46`) | no note | no note | own pictures only, stills may repeat (docs/OWN_MEDIA_ONLY.md) | no: honoured in code (`director.py:355-361`) |

How the yes/no is made: one boolean per video from S0 (`engine/v3/small.py:46` `S0_SYSTEM` "visual: ... false for ideas, numbers,
processes, money, software, the invisible and arguments"; with `creative_brief_model_on` the same sentence in
`common/brief_reading.py:81`), turned into True only by S0 or by the three visual genre files (`small.py:122-127` `visual_topic`;
history-story, travel-places, science-wonder), passed as `visual_topic` (`director.py:295, 308`) to `genre_guide`
(`genres.py:85-86`). **Nothing in that chain reads the look the creator chose.** The flag never removes pictures that the writer
chooses; it removes the RULE that makes the writer choose them, and the menu then sends ideas and numbers to text.

## 3. Every place an explicit choice can be overridden or left unenforced today

| # | Where (file:line) | What | Effect on an explicit choice |
|---|---|---|---|
| O1 | `engine/v3/small.py:46`, `small.py:122-127`, `v3/director.py:295`, `v3/prompts/genres.py:85-86` | The model's `visual` answer alone decides whether the picture-density rule is in the prompt | **Real / Mix / "real photos" get no picture rule when S0 says the topic is not visual** (probe rows 3-5, 8, 9) |
| O2 | `v3/director.py:300, 309` (`allow_clips=info["mode"] != "web"`), `v3/prompts/case.py:46`, `engine/plan.py:728-731` (`clip_to_image_news`) | Stock clips closed for every web-researched video | **Real with "Stock videos" chosen loses its source silently**; with Stock videos as the only ingredient nothing is left (`case.py:44-46`) |
| O3 | `common/looks.py:63-65`, `common/creative_brief.py:453-500` (`_read`), `common/brief_reading.py` (no picture field) | "use photos", "many pictures", "no pictures", "only text" are not read | The wish is neither enforced nor recorded; only `menu.py:72-73` (a soft sentence) mentions it |
| O4 | `v3/prompts/genres.py:52-67` | For a visual topic the prompt demands "two beats in three carry a real picture" | **Contradicts "no pictures"** in the words (not read, see O3) |
| O5 | `v3/stages.py:845-944` `sheet_problems` | Photo budget, clip share and specialised share are CEILINGS; no FLOOR anywhere in code | A Real video with 0 pictures passes every plan check |
| O6 | `v3/stages.py:46, 917-925` (`SPECIAL_MAX_SHARE = 0.3`) | Specialised types (headline, pictogram ...) capped to push the plain ten | Not an override of a picture choice; for an ideas topic it pushes back to text (removed the headline card in 292666c3) |
| O7 | `engine/media_contract.py:194-202` (`checked = len(picture_beats)`) | The media invariant (R424) only protects beats that ASKED for a picture | A plan that asks for none passes with `checked 0` |
| O8 | `engine/qa_defects_r440.py:240-256` (`PACE_MAX_S = 10`, `pacing`), `qa_defects_r464.py:404` (`repair_pacing`) | Picture cadence measured at timeline time, repaired only with spare pictures already found | 0 searches = 0 spares: `longest_s 65.2, over true` recorded, shipped |
| O9 | `engine/art_direction.py:713` (`measure`), `art_direction.py:221, 238-240` (`WHY["footage"]`, one candidate) | "Real" share counts text graphics; the reason is a canned sentence | The record says `ok true`, "Real pictures tell this topic best." over 0 pictures |
| O10 | `common/creative_brief.py:727-741` (`_availability`: a form field is "applied") | The delivery record marks a chosen Real look `applied` | The app would tell the creator their Real choice was delivered with 0 pictures |
| O11 | `common/look_choice.py:22, 54` and capabilities | Real = "not sketch, not cartoon", with sources; the tile text promises "Photos and footage" | The promise on the tile is not a contract anywhere in the engine |

Not overrides (honoured in code today): Only use my media (`case.py:42-46`, `director.py:355-361`); own media placed in any chosen
look (R246); a chosen Whiteboard / Cartoon look; `max_images_per_minute: 0` (stock photographs off).

## 4. The design: a typed `pictures` preference, enforced by code before and after the planner

### 4.1 The field
Creative Brief field `pictures`, values **`on` | `off` | `auto`** (absent = `auto`), with the usual shape (value, stance, source,
evidence, status, reason) and the usual precedence (`creative_brief.resolve`): **form > words > template > inferred > default**.

How it is set (one function, `creative_brief._form_fields` + `_read`, so launcher, request check, engine and record agree):

| Source | Gives |
|---|---|
| New form field `pictures: "on" / "off"` (see 4.5) | that value, source form |
| Look tile **Real** (old and new clients, no app update needed) | `on`, source form (Real means pictures: its own subtitle says "Photos and footage") |
| **Mix** | `on` for the real beats (boards keep their own limits) |
| `ingredients` with stock_photo or stock_video | `on` (the ingredients choose the SOURCES, not whether) |
| Own media attached / Only use my media | `on`, sources = the creator's media (+ stock unless own-only) |
| `max_images_per_minute: 0` (API) | stock photographs off; `pictures` stays as otherwise set (clips, own media, illustrations may still carry it) |
| Words "with photos", "lots of pictures", "use images", "con fotos", "muchas imágenes" ... (nine languages, as the other refusals) and the model reader's new `pictures` field | `on`, source words (high confidence only) |
| Words "no pictures", "no photos", "only text", "text only", "sin fotos", "sin imágenes" ... | `off`, source words |
| Whiteboard / Cartoon tile | `pictures` not applicable (the look decides; `off` in words removes the whiteboard's one picture per 30 s) |
| Nothing | `auto` |

A conflict (form Real + words "no pictures") follows the existing rule: the form wins and the record keeps the words as `conflict`
(`form_choice_wins`), as for every other field.

### 4.2 What each value does (enforced in code, not only said in a prompt)

**`on`** (the creator chose pictures)
* The planner is **not asked** the visual question for this purpose: S0's `visual` is ignored for the floor (it may still choose
  the density tier, below). Where: `v3/director.py:295` reads `brief.pictures` first.
* The picture-evidence floor applies (R516 4.2-4.3), checked in code in `sheet_problems` (O5) and repaired in the existing s1r rounds:
  * at least **one beat in two** is picture-class (photo, gallery, clip, map, own photo/clip, illustration), **two in three** when the
    topic is visual (S0 or a visual genre: today's tier, so Silk Road and Apollo are unchanged);
  * **a picture in the first two beats** (not "beat 1": the replay in 4.6 shows Apollo 11 and Silk Road R490 open on a stat);
  * never more than two beats (about 8 s) in a row without one.
* Web mode no longer closes clips for non-event subjects (O2): generic, labelled "Illustrative footage", never the event itself
  (R516 question 3). A creator who chose Stock videos gets them.
* The sourcing ladder (R516 4.4) must end in a picture or an honest record: own media -> stock / Openverse / Commons photo ->
  our catalog -> generic clip -> one generated illustration (if approved, capped, priced) -> only then a text scene, and that beat is
  recorded as a shortfall (`pictures.delivered: partial, reason: no_safe_picture`).
* After the plan: `media_contract` (O7) counts the floor, not only the beats that asked; `pacing` (O8) becomes a check of a plan that
  already met the floor (it then has spares by construction).

**`off`** (the creator refused pictures)
* No stock photo, no stock clip, no generated illustration, no web image search, no photo backdrop. Not asked of the planner either:
  `image`, `gallery`, `clip` (and `montage`) are removed from the menu by code (`case.images = case.clips = False`), the density note
  is never added, and a beat that still names one is retyped by code (`_validate_plan`), never searched.
* Kept: our own drawn graphics (charts, maps, diagrams, timelines, icons, kinetic text, counters), the background loop or colour,
  captions, the watermark. A map is a drawing, not a picture, so it stays (owner question 2 if he sees it differently).
* Own media: if the creator attached media AND said no pictures, the attached media wins (it is the more specific act) and the
  record says so (`conflict`); the app should not let both be set (4.5).
* Whiteboard: `off` also removes its one real picture per 30 s. Cartoon: unchanged (no photographs in that world).
* Credits: same price (stock is not billed per picture); slightly lower real cost (no picture review).

**`auto`** (the default; the only case where the planner decides)
* Today's question stays, with the corrected default proposed in R516: S0 no longer switches pictures OFF for a real-look video; it
  chooses the TIER. Real-look Auto videos resolve to `on` with the 1-in-2 floor for news / ideas / money / work topics and the
  2-in-3 floor for visual topics.
* The planner may resolve `auto` to `off` only for a narrow, listed class where a picture would mislead or distract: code on screen
  (a coding tutorial), a maths derivation, the creator's own slides (deck) and a fixed script that is a quote. The class is a code
  list (skills + `brief_reading` flags), not a free model answer, and the record says why.
* Own photos with Auto: as today (the photo story); the floor counts the creator's media first.
* Whiteboard chosen by Auto (topic fits a sketch): unchanged; Auto never picks Cartoon (R319).

### 4.3 The honest record
* `plan["creative_brief"].fields.pictures` stores asked (value, source, evidence) and `resolved` (`on` / `off`, and for auto `by:
  planner, why: <code reason>`).
* `delivery_entries` writes one line: "Pictures: asked On (Real) - delivered 6 of 9 scenes, 71 % of the time" or "delivered
  partially: 2 scenes had no safe picture" or "Pictures: off - delivered, no pictures".
* `art_direction.measure` (O9) counts media only for the real look's share; graphics are reported separately; `ok` false when the
  floor is missed. The `why` of a one-candidate Auto stops saying "Real pictures tell this topic best." unless pictures were
  delivered (e.g. "A topic about recent events, shown with pictures where a safe one exists.").

### 4.4 Safe picture sources (the photo ladder; "web search may also bring photos if safe")
Today: Openverse + Unsplash (last resort) via `engine/stock.py`, Wikimedia Commons (`engine/wiki_media.py`, logos refused), stock
clips, NASA clips, our image catalog, generated pictures (`image_ondemand`, knob). A web image search is safe only when the result
carries a machine-readable licence we already accept (CC0, CC BY, CC BY-SA with attribution, US federal public domain such as NASA
/ NOAA), the attribution is shown (company logos stay out: R518 parked them, typeset company names instead), the vision review (`stock.py`) passes, and it is not a logo, a news photographer's image, a
screenshot of a site or a face of a private person. Recommendation: **no general web image search** (Google / Bing images carry no
licence); widen with Openverse sources and government public-domain archives instead, listed in one allowlist file with a test.

### 4.5 What the apps need to show
* **Real already means On** once the server maps it (4.1). That is the change that answers "when the user selects photos it
  should bring photos", and it needs **no app update** (old and new clients already send `look: "real"`).
* Missing: a plain **"Pictures" row with three chips: Auto (default) / On / Off**, shown under the **Auto** tile only (under Real it
  is implicitly On, under Sketch / Cartoon it is hidden). Server: `capabilities.looks.pictures {param: "pictures", default: "auto",
  options: [auto, on, off], shown_when: {looks: ["auto"]}}`; a client that does not know it sends nothing (= auto).
  Labels: "Pictures: Auto - we decide for your topic", "On - photos and footage in most scenes", "Off - text and graphics only".
* "Off" with media attached: the chip is disabled with the line "Your own photos and videos are used" (or the media is the choice).
* The tile notes keep their promise: Real "Photos and footage" becomes true by contract.
* Web old UI, Android, iOS: one row each; mobile builds follow the one-build-at-a-time rule.

### 4.6 Videos the owner likes, saved and edited videos
Replay (`docs/pictures_choice_r519/floor.py`, output `floor_out.jsonl`, offline, USD 0) of the draft floor on the saved plans:

| Plan | Picture beats | First picture | Longest run without | Picture time | 1-in-2 floor incl. "beat 1 a picture" | Visual tier 2-in-3, picture in first two beats |
|---|---|---|---|---|---|---|
| AI news 292666c3 (Auto) | 0 of 9 | never | 9 beats, 64.8 s | 0 % | FAIL | FAIL |
| Silk Road R510 (Auto) | 8 of 9 | beat 1 | 1 beat, 4.3 s | 92 % | pass | pass |
| Silk Road R490 (Auto) | 7 of 9 | beat 2 | 1 beat, 6.0 s | 79 % | **FAIL** (opens on a stat) | pass |
| Apollo 11 R464 (Auto) | 6 of 9 | beat 2 | 1 beat, 8.4 s | 70 % | **FAIL** (opens on a stat) | pass |

So: the floor catches the AI-news plan and leaves the liked videos untouched **provided the opening rule is "a picture in the
first two beats", not "beat 1"** (a correction to R516 4.2). All three liked videos were Auto; under the design they resolve to `on`
(visual tier) as today.

Saved drafts and old requests: `pictures` joins `video_retry.DRAFT_OPTIONS` (`video_retry.py:503`); an edit or a retry keeps the
resolved value stored in the plan, never re-asks the planner. A scene edit that replaces a picture keeps the floor (the editor
offers pictures first).

### 4.7 Credits (R358)
* `on` for a non-visual topic: about 4-6 more picture searches and reviews, USD 0.01-0.03 per video (R516). The pictures do not
  cost per item (Openverse / Commons / Unsplash / catalog free; clips already in the price). 2 credits (USD ~0.30 room) still cover
  it once the s1 overshoot (USD 0.10, R516 C2) is fixed: **no new credit line for stock pictures**.
* Generated illustrations (only if the owner approves R516 Q1): their own credit line (+1 credit when two or more are generated,
  none when the catalog served them), a price test and a line in `backend/scripts/margin_report.py`.
* `off`: same price, lower cost. The margin report gets a split of cost by `pictures` value so the P90 per value is visible.

### 4.8 Migration
No field = `auto` (absent stays absent in the stored request and the fingerprint, like `look`). Old requests, old drafts and old
clients behave as Auto, except that **Real now enforces the floor** (a deliberate behaviour change, announced in the changelog).
Existing finished videos are not touched. Behind a knob `pictures_choice_on` (off = today's code byte for byte), QA first.

### 4.9 Effort and risk

| Part | Effort | Risk |
|---|---|---|
| Brief field + form/words mapping (9 languages keyword rules + one field in the model reader's schema) + Real -> on | 1 day with tests | low (data only; `look_choice` / `creative_brief` tests pin it) |
| Enforcement: `on` floor in `sheet_problems` (= R516 rank 1), `off` menu removal + retype, `auto` tier + narrow off-list, web-mode clips for non-event subjects | 2-3 days with fixture replays (AI news fails, the three liked pass, already proved for the floor) | low-medium: a floor without the ladder can push the writer to weak pictures; R487 / R492 meaning guards stay; shortfall is recorded, never filled with a wrong picture |
| Honest record (measure, why, delivery line) | 0.5 day | none (telemetry) |
| Sourcing ladder to a picture (R516 rank 2) | 2-3 days | low-medium (acts only where today there is text) |
| Apps: Pictures row under Auto (web, Android, iOS) + capabilities | web 0.5 day, Android 0.5-1, iOS 0.5-1 (+ builds) | low; old apps unaffected |
| Live check (phase 2) | 1-2 videos, the R516 script-mode run A with `pictures: on` and Real, about USD 0.20-0.40 | |

Total about 5-7 working days for the whole rule, of which the server part that fixes Real (field + floor + record) is about 3-4
days and needs no app release.

## 5. Questions for the owner (with the recommendation)

1. **Auto's default for real-look videos**: should Auto resolve to pictures ON for every topic (news and ideas at one picture in
   two scenes, visual topics at two in three) and OFF only for a short code list (code tutorials, maths derivations, the creator's
   own slides)? Recommendation: **yes**: that is what "I expect photos" means for a normal creator, and it keeps the planner's say
   to the density, not the yes/no.
2. **What "Off" keeps**: text plus our own drawn graphics (charts, maps, diagrams, icons, timelines) and the moving background, but
   no photo, clip or generated illustration. Recommendation: **yes, maps count as graphics**.
3. **The app control**: Real already means On on the server (no app update); add a "Pictures: Auto / On / Off" row under the Auto
   tile in the three apps. Recommendation: **yes, server first (QA), apps in the next build of each**.

## 6. Phase 1 spend
USD 0. Read code and the saved plans; two offline probes (`docs/pictures_choice_r519/probe.py`, `floor.py`) with the backend
virtualenv: no model, no network, no AWS call.
