# R387: Templates (design and spec only), 2 Dec 2026

Owner brief: getting the prompt right is the hardest part of VideoMK. A small, excellent TEMPLATE gallery: a bundle of settings chosen in the UI, set deterministically, told to the planner as already decided; the person then writes only the content. A template is not rigid: the planner may adapt it from the prompt ("I like this one but change this"). More settings around narration and story structure. Proper television-style titles (lower thirds). Quality over quantity: ship a template only when we know it works.

Scope of this document: design and spec, a draft catalog (`docs/templates_catalog.json`, schema test `backend/tests/test_templates_catalog_r387.py`) and a clickable prototype (`docs/templates_prototype/index.html`). No engine or app code was changed. Cost USD 0 (no model, no render, no AWS).

Read first: `docs/PROMPT_GUIDE.md`, `docs/EDIT_FIELDS_R364.md`, `docs/CREATE_API.md`, `docs/ART_DIRECTION.md`, `docs/VOICE_POLISH_R378.md`, `docs/CARD_SCENES_R376.md`, `docs/RECORDING_LED_FINISH_R326.md`, `frontend/src/components/app/SettingsSheet.tsx`.

---

## (a) The model

A template is DATA served by capabilities, not code in the apps:

```
template = { id, version, status: ready|gated|hidden, name{en,es}, promise{en,es},
             slots[]      required inputs (what must be attached or typed),
             settings{}   preset values of TYPED fields (all existing validators + the new ones in (c)),
             changeable[] at most 3 field names shown first in the sheet ("Change this"),
             adaptable[]  fields the planner may change from the prompt,
             scaffold{en,es}  optional prompt text with [placeholders],
             keywords{en,es}, golden, checks, risks }       (draft: docs/templates_catalog.json)
```

Typed fields a template may preset: `look`, `ingredients`, `sketch_style`, `cutout`, `layout`, `aspect`, `length`, `music`, `voice_polish`, `dub`, `captions`, `own_media_only`, `card_style` (new, small), and the three new groups `narration`, `structure`, `titles`. Nothing is a prompt rule: every value goes through the validator the field already has (`look_choice`, `edit_fields.parse`, `music_choice`), so a template can never produce a value a person could not have tapped.

Three special length values, resolved server side: `recording` (the person's recording length), `deck_suggested` (the deck's `suggested_minutes`), `auto_by_media` (about 4 s per item, clamped 1 to 5 min). The chip shows the resolved number.

### Precedence (the rule)

| Layer | Strength | Who writes it |
|---|---|---|
| 0. Defaults | weakest | today's behaviour |
| 1. Template values | SOFT | the catalog |
| 2. Planner adaptation from the prompt | changes SOFT values only | the request check, typed output |
| 3. What the person tapped in the settings sheet after choosing the template | HARD, wins over 1 and 2 | the person |

1. A field the person touched is marked `touched`. The client sends `template: {id, version, touched: ["length", ...]}` plus the typed value of the touched fields only. It never re-sends template values: the SERVER expands the template (`templates.expand(template, touched) -> typed fields + decided block`, pure, deterministic), once, for the quote, the brief and Create alike, so price and video agree (the R340 price token binds to `template=id@v;touched=...`). The apps only draw: the effective values for the chip and sheet come from `capabilities.templates[].settings`.
2. The planner (the existing request check, which already reads the words into a typed `edit` intent) receives a structured block and answers with typed adaptations. Draft of the block:

```
DECIDED SETTINGS (template "Talking head on black" v1)
locked by the person (never change): length=30 s
decided by the template (change only if the words ask, and say which words): look=neon cutout=person layout=split narration=own titles=lower_third music=auto
answer: adapt = [{field, to, quote}]   (quote = the person's own words that ask for it)
```

3. Every `adapt` entry is validated by the same typed validator of its field and must be in the template's `adaptable` list. Invalid, unknown or not adaptable: dropped, the template value stays. A value that raises the price (cut-out on, 4K) is applied only through the quote step as today (the person sees the new line before the countdown).
4. A prompt that tries to change a HARD field is answered with a plain note in the existing `note` channel, never silently: "You set 30 s in the settings, so I kept 30 s. Change it there if you want longer." (key `template_hard_kept`, EN and ES, composed by the server like `fields_no_recording`).
5. A prompt that adapts a soft field gets one plain line too, so the person sees it worked: "Warmer voice and your name as a lower third, as you asked." (key `template_adapted`). The chip then shows "Talking head on black · 2 changed".
6. A template whose required slot is missing never fails the request: the Create button explains what is missing ("Add a video of you talking") and nothing is charged. Settings that need a recording are ignored with the existing `fields_no_recording` note.

Risk found while reading the code: the request check's prompt is at its size guard (`_EDIT_READ` 2249 of 2250 characters, `docs/LIGHTBOARD_R360.md` section 1). The adaptation block does not fit in it. Plan: a second, tiny typed call only when the person's text is non-empty AND a template is active (the small model, about USD 0.001; to be measured before enabling, not run in this task), or raise the guard with a test. Open decision for the lead.

---

## (b) Launch catalog: 6 templates

Why 6 and not 8: a phone shows 6 cards in a 2 by 3 grid without scrolling (nothing hidden, nothing to compare across screens); they cover every input shape the product has (a recording of the person, photos and clips, a deck, nothing but an idea); every extra template needs a golden sample, 5 or more checks and upkeep each time the engine changes, and "we know it works" does not scale past what we can verify. Merged: **Face plus sketchboard lesson is folded into Talking head on black** (same slots, same split layout; only `sketch_style` and `cutout` differ, and they are its first two "Change this" rows). Cut from launch: **Kids story** (cartoon is Experimental, enforced only by look and cast, no golden story yet; revisit when the owner removes the label) and **Two-person dialogue** (needs one file per person, later). Order of launch: 1-4 have evidence the owner already saw working; 5-6 ship only when their golden sample passes (status `gated`).

| # | Id, name EN / ES | Promise | Slots (required first) | Typed settings |
|---|---|---|---|---|
| 1 | `lightboard` Talking head on black / Tú hablando sobre negro | You talk, neon drawings appear beside you. | one video of you with speech (15 s to 10 min); optional name, role | look whiteboard, ingredients [sketch], sketch_style neon, layout split, cutout person, voice_polish on, aspect 16:9, length recording, narration own, structure hook_first, titles lower_third, music auto, captions on |
| 2 | `family_trip` Family trip / Viaje en familia | Your photos and clips, told as a story in a warm voice. | 8 to 500 photos and short clips; optional where and when | look real, ingredients [own_media], own_media_only, aspect 16:9, length auto_by_media, narration narrator (slow, warm, first person), structure story_arc, titles chapters, music auto, captions on |
| 3 | `slides` Slides to video / Presentación a vídeo | Your slides, explained by a narrator. | one deck (pptx or pdf, up to 60 slides, 50 MB) | look auto (the deck is the look), aspect 16:9, length deck_suggested, narration narrator (normal, calm, third person), structure auto, titles none, music auto, captions on |
| 4 | `explainer` Sketchboard explainer / Explicación en pizarra | Draw an idea, hear it explained. | the idea (text) | look whiteboard, ingredients [sketch], sketch_style paper, aspect 16:9, length 1 min, narration narrator (normal, calm), structure hook_first, titles none, music auto, captions on |
| 5 | `quick_tips` Quick tips / Consejos rápidos | Numbered tips, one idea each. | what the tips are about; optional count 3 to 7 (5) | look auto, card_style illustration, aspect 9:16, length 45 s, narration narrator (fast, upbeat), structure tips_list, titles headline, music auto, captions on |
| 6 | `promo` Product promo / Promo de producto | A short vertical ad with your call to action. | product or business name; call to action; optional 1 to 20 product photos or clips | look real, aspect 9:16, length 30 s, narration narrator (normal, upbeat), structure problem_solution, titles lower_third (the name once), music auto, captions on |

### Per template: narration, structure, titles, sample prompt, what we verify, risks

**1. Talking head on black.** Narration: the person's own voice (no synthetic voice, polish on). Structure: hook first (the engine already opens a recording on its best sentence, `cold_open`; the board mirrors the key words). Titles: name and role strap at first appearance (the new lower third, thin line, neon theme). Placeholder: "I explain [topic] to [audience]. Draw the key words and numbers beside me." / "Explico [tema] a [público]. Dibuja a mi lado las palabras y cifras clave." Golden sample: an invented or own-and-kept-outside-the-repo 45 s recording, EN and ES. Checks: cut-out applied (no `CUTOUT_UNAVAILABLE`, no refund line), at least 3 board items, loudness -14 LUFS plus or minus 1 with polish applied, strap inside the safe zone in the 4 aspects and above the captions, price equals quote (pinned cut-out line). Risks: the person cut-out is Experimental (hair and glasses untested, `docs/LIGHTBOARD_R360.md` section 6), split is landscape only (a vertical variant is a later template), a branded clip that already burns in a name would show the name twice (the person can switch the strap off).

**2. Family trip.** Narration: narrator, slow, warm, first person (the existing `photo-memories` guide already says "speak as the person"). Structure: story arc (begin, build, peak, close; pauses after emotional lines). Titles: chapter cards when there are 3 or more chapters. Placeholder: "Our trip to [place] in [month]. Tell it as a story, the way we remember it." Golden: 14 invented items plus 2 clips. Checks: `own_media_only` honoured (no stock picture), at least 90 % of photos used, chapter cards present, no clip description narrated (the scrub of `TITLES_AND_CLIP_NARRATION_2026-11-28.md`), faces never cropped. Risks: first person can invent feelings with thin notes (the guide forbids it; verify), very large sets cost more (the quote shows it).

**3. Slides to video.** Narration: narrator, calm, third person, explaining not reading. Structure: the deck's own order (`auto`). Titles: none (slides carry their own). Placeholder: "Explain this to [audience] so they can [goal]." Golden: the invented 10-slide deck measured in `DECK_TO_VIDEO.md`. Checks: every slide shown in order, narration does not copy bullets, price equals the deck's suggested credits. Risks: the flag `deckToVideo` was default OFF in the design doc; the owner says it works well, so confirm it is on in QA and prod before listing the card (open decision); animations and transitions are ignored by nature.

**4. Sketchboard explainer.** Narration: narrator, calm. Structure: hook first. Titles: none (board headings exist). Placeholder: "Explain [topic] to [audience] in one minute." Golden: reuse saved QA plans. Checks: at least 80 % of the time on a board (look enforced), hook in the first 2 s under a minute, one takeaway at the end. Risk: close to picking the Sketch look; the value is the filled prompt and the narration defaults, so it is the cheapest to ship and a good first test of the whole mechanism.

**5. Quick tips.** Narration: narrator, fast, upbeat. Structure: tips list (the number asked, each under 12 words). Titles: headline bar. `card_style` illustration (R376 recommendation B, falls back to type cards below half confident drawings). Placeholder: "[Number] tips to [goal]." Golden: invented topic EN and ES, reuse the R376 stills. Checks: card count equals the number asked, no stray glyph (radiation, sparkle), text clear of the corner mark in 9:16. Risk: depends on drawing coverage; ship only after the golden sample shows no type-only fallback for common topics.

**6. Product promo.** Narration: narrator, upbeat. Structure: problem then solution then call to action. Titles: product name as a lower third once. Placeholder: "[Product] helps [customer] [benefit]. End with: [call to action]." Golden: invented bakery, 6 photos, CTA "Order at example.com". Checks: the last scene shows the CTA text exactly, no invented price or claim, safe areas in 9:16. Risks: claims and prices must come only from the person's words (planner rule plus a post-check on digits and currency signs); a deterministic last-beat CTA scene does not exist yet (new, small).

Golden sample and checks are the gate: `status: gated` templates are hidden by the server until a `--manual` evidence record (`scripts/record_test_run.py --manual --result pass`) for that template id exists in the stage's rollout list. Real people never appear in committed goldens.

---

## (c) New typed settings

Defaults are `auto` (send nothing, today's behaviour). Validated like `cutout`/`layout`: any other value is HTTP 400 `'<field>' must be one of: ...`; top-level, never inside `edit`.

| Field | Values | Maps to what exists |
|---|---|---|
| `narration.who` | `own` (my own voice, needs a recording with sound), `narrator` (a synthetic voice), `none` (music and on-screen text only) | `own` = the recording-led route's own sound (`voice: "own"`); `narrator` = Polly; `none` = silent beats and text scenes |
| `narration.voice` | `gender` auto / female / male; `pace` slow / normal / fast (narrator only) | exactly the resolver's wish object `{gender, pace}` of `engine/voices.py` (`resolve`, no model call); accent follows the language |
| `narration.tone` | warm, calm, upbeat, playful, serious | the existing `brief.tone` (script style). Honest limit: Polly publishes no "warm" or "calm" voice labels (`voices.py`), so tone is how it is WRITTEN; pace and gender are how it sounds |
| `narration.pov` | auto, first (speaks as me), third | one line in the planner frame; the photo-memories guide already does first person |
| `structure` | `auto`, `hook_first`, `problem_solution`, `steps`, `story_arc`, `tips_list`, `before_after` | server-owned, versioned planner instruction per value (the craft guides of `engine/skills/` are the model); plus a deterministic check where one exists |
| `titles.mode` | `none`, `headline` (a bar of the video's title at the top), `lower_third` (name and role strap), `chapters` (a card that names a new part) | `headline` = `title` overlay, `lower_third` = (d), `chapters` = `chapter_card` scene or the recording `chapters` renderer |
| `titles.name`, `titles.role` | text, 40 characters each | only text the person gave or confirmed; never invented |
| `card_style` | auto, illustration, type, photo | `plan.look.card_style` of `engine/card_style.py` (R376) as a typed request value |

Structure honesty: only `tips_list` (card count) and `steps` (ordinal markers) can be checked by code. The others are checked by the human golden review, and the document says so; do not claim an automatic guarantee.

### Placement in the existing "one chip, one sheet" Create sheet

Sections stay: Look, Your recording, Size and length, Sound, Extras. No new section, no nested sheet.

| Where | Row | EN | ES |
|---|---|---|---|
| Size and length (under Length) | Story shape (chips) | Story shape: Auto, Hook first, Problem and fix, Steps, Story, Tips list, Before and after | Forma de la historia: Auto, Gancho primero, Problema y solución, Pasos, Historia, Lista de consejos, Antes y después |
| Sound (replaces the read-only "Voice: Automatic" row) | Narration (segmented) | Narration: My voice, Narrator, None | Narración: Mi voz, Narrador, Ninguna |
| Sound (only when Narrator) | Voice and pace | Voice: Auto, Woman, Man. Pace: Slower, Normal, Faster | Voz: Auto, Mujer, Hombre. Ritmo: Más lento, Normal, Más rápido |
| Sound (only when Narrator) | Tone (chips) | Warm, Calm, Upbeat, Playful, Serious | Cálido, Tranquilo, Animado, Divertido, Serio |
| Extras (next to Captions: both are text on the picture) | On-screen titles (segmented) | None, Headline, Name strap, Chapters | Ninguno, Titular, Nombre y cargo, Capítulos |
| Extras (only with Name strap) | Name, Role (two inputs, 40 characters) | Name, Role | Nombre, Cargo |

With nothing chosen every row reads Auto and nothing is sent; the sheet grows by three one-line rows. Counted in "N changed" like the other extras (`changedCount` in `createV2.ts`).

---

## (d) On-screen titles and lower thirds: audit, plan, effort

### What exists today (audited in code at 5c3d18e7)

| Where | What it does | Reference |
|---|---|---|
| Recording-led videos: typed overlays `lower_third`, `title`, `callout` | Drawn once to a transparent PNG (Pillow, Inter Bold, 2x supersampled, Noto for Arabic and Hebrew), laid on the picture by ffmpeg `overlay` with a 0.35 s fade and a 22 px slide, in the chunk command. Safe zones per aspect (clear of the top margin, the platform button column and above the caption box with a 28 px gap). | `engine/recording_finish.py:243-247` (constants), `:412` (`zone`), `:425-510` (`OverlayArt.art`), `recording_render.py:796` (hook) |
| Its look | A dark rounded PANEL (16,18,24 at 80 %) with a 9 px accent bar and white text. This is the heavy box the owner dislikes; no thin line, no role line, one theme accent only, no light variant. | `recording_finish.py:245` (`PANEL_RGBA`), `:451`, `:476`, `:500` |
| Typed schema | `edit.overlays` up to 6 of `{kind, text, start_s, end_s}`; ONE text string (no role or sub line). | `common/edit_finish.py:51-80` |
| How they get there | Only the edit director adds a lower third, and only when the request check read a `speaker_name` ("introduces the speaker; the name was given, never guessed"), at `TITLE_START_S`, 4.5 s; the topic line it also passes (`line`) is dropped when mapped. Otherwise a `title` overlay. No Create switch exists; the person cannot ask for it except in words. | `engine/edit_director/director.py:284-293`, `wire.py:144-153` |
| Story videos (photos, clips, stock): photo_frame | A label (title, subtitle) and a date chip: dark card, accent bar that grows, slides in from the left. Only inside the `photo_frame` element. | `engine/scenes/elements/_photo_kit.py:291-330`, `_photo_frame.py:179-226,282` |
| Story videos: a playing clip | Only a credit line, a big one-word punchline (`_draw_word`) and, for a small framed clip, an `alt` caption line. NO name strap. | `engine/scenes/viz_scenes.py:501,715-790` |
| Headers (titles, headings, chapter cards) | Separate scenes or a block at the top of a content scene, drawn with the fixed headline motion; not on top of a playing video. This is the "header apart with a strange background". | `engine/headline_motion.py`, `docs/HEADLINE_MOTION.md`, `docs/TITLES_AND_CLIP_NARRATION_2026-11-28.md` |
| Final stage | Watermark and closing card on the finished master only; it should NOT carry titles (the watermark-free master would lose them). | `engine/final_stage.py:1-20` |
| Composer (experimental) | A tool `add_lower_third(text, subtext)` exists with a clip kind; not on the product path. | `engine/composer/tools.py:172,423`, `validate.py:23` (at most 2 graphics at once) |

Answer: a lower third exists for the person's own recording and as a photo label, but (1) it is not reachable from Create, (2) it is a heavy panel, not a television strap, (3) it has no role line, no themes, (4) it cannot go on a playing clip or full-bleed photo of a story video, (5) the name comes only from the request check's reading. A deterministic lower third as a typed overlay element is feasible: all the parts (Frame safe zones, Pillow art, contrast helpers `contrast`, `bar_colour`, `on_accent`, chunk-hash keys, the luminance-under-the-mark idea of `final_stage`) are already in the repo.

### Design of the strap (what we build)

* Look "line" (default): no panel. Name in semibold about 40 design px, role in regular 28 px, small caps tracking; ONE hairline (2 px) in the theme accent that draws on left to right in 0.45 s above the name, a very soft text shadow for legibility, and a gradient scrim only when the measured luminance under it is too light for white text. Look "bar" = today's panel (kept for old plans).
* Themes: `paper` (ink on a cream hairline card at 92 % when a card is needed, accent line), `night` (white on slate, accent line), `neon` (white with a cyan or magenta glow line). Text colour (white or ink) is chosen from the luminance measured under the strap in the finished frames, per scene piece, as `final_stage` does for the lockup. Contrast target 4.5:1 checked by test.
* Aspects: sizes from `Frame.type_scale`; position from `zone(fr, "lower_third")` (above captions, inside side margins, clear of the right reserve); in the split layout the strap sits inside the person's panel rectangle, never over the board.
* Timing: `at: first_appearance` (0.6 s after the person first appears; default), `scene_start` (a beat id, for story videos) or an explicit time; default 4.5 s, 1 to 12 s as today. Entrance: the line draws on, then the text fades up 12 px (fixed curve like `headline_motion.enter`; never on a word).
* Text source, in order: (1) the two fields in the sheet (typed `titles.name`, `titles.role`); (2) text in the brief ("I am Ana Ruiz, product designer"); (3) the transcript: after the recording is analysed, if the first 20 s contain an explicit introduction ("my name is ...", "soy ... y trabajo como ..."), the Create sheet shows the two fields PRE-FILLED with an "We heard this, check the spelling" hint (STT spelling is the risk: `docs/STT_VOCABULARY_R370.md`). It is never applied without the person seeing it. No face recognition, no guessing.

### Build plan and effort

| Step | Work | Days |
|---|---|---|
| 1 | `engine/title_kit.py`: one pure art function (theme, look, name, role, frame, size) returning a PIL RGBA plus an alpha and offset function of time; both consumers call it. Fonts, RTL and fit via the helpers already in `recording_finish.py` (`font_for`, `fit_text`, `is_rtl`) | 2.5 |
| 2 | Recording-led: replace the lower_third drawing in `OverlayArt.art`; extend `edit.overlays` entries with `sub`, `look`, `theme` (validators in `edit_finish.py`, old entries unchanged); chunk hash keys; `titles.name/role` to overlays in `edit_director/wire.py` | 1.5 |
| 3 | Story videos: a `strap` prop on `clip`, full-bleed `photo` and `photo_frame` scenes drawn on the Canvas (same art, `scene_start`), sanitizer, timeline hash; replaces `draw_label` for the new style | 2 |
| 4 | Typed field `titles` (+ name, role), capabilities, quote note, request-check reading of "add my name as a lower third", price: none | 1.5 |
| 5 | Tests in the style of `tests/test_titles_clear_of_mark.py`: every theme x look x 4 aspects x long names, RTL, empty role, caption and mark clearance, contrast 4.5:1, determinism, old overlays byte-identical; stills review | 2 |
| 6 | Apps: sheet row and two inputs (web 1 d, iOS 0.5 d, Android 0.5 d) | 2 |
| Total | | about 11.5 engineer days (range 9 to 14); a web-only MVP for recording-led videos (steps 1, 2, 4, 5, web part of 6) is about 6 |

Cost: no model, no credits; render about +0.5 s per 10 s chunk (measured for overlays in R326). Risks: text over very bright or busy video (the luminance rule plus scrim; verify on stills), CJK/Thai/Indic fonts not bundled on Lambda (names dropped and noted, `docs/RECORDING_LED_FINISH_R326.md` limits), libraqm for RTL not verified on the Lambda wheel, burned-in names on branded clips (R383) doubling the name (person's switch), cache: bump `RENDER_VERSION` only for the story-video part if cached segments must change, and the unverified `fade`/`overlay` filters on the Lambda ffmpeg 7.0.2 (R326 note 1).

How the person asks for it: Extras, On-screen titles, Name strap (or a template that already sets it), two optional fields. In words, "add my name as a lower third" is read by the request check as `titles` (never needing the fields to be exact). The planner supplies only text the person gave; if a name strap is on and no name is known, Create asks inline for the name (no strap is invented).

---

## (e) Helping people ask: scaffold, example chips, "Change this"

Smallest set, nothing new to learn:

1. **Scaffold** = the template's placeholder prompt with `[brackets]`, shown as the prompt box's placeholder text and, once the template is accepted, inserted as editable text (rules in (g)). One sentence, one sample, no form.
2. **Slots tray**: the required inputs appear as dashed tiles in the existing attachment tray ("Add a video of you talking"), filled in by the existing one attach (`ONE_ATTACH_R371`). The deck uses its existing flow.
3. **Example chips** (max 3, only under an EMPTY prompt, template-specific, one tap inserts that sentence): e.g. Talking head: "A tip for [audience]", "Three things I learned about [topic]". They are the scaffold in other words, not new features, and disappear when the person starts typing.
4. **"Change this"** is the TOP of the existing settings sheet when a template is active: a "Started from Talking head on black" row (with Reset to template) and at most three rows, the template's `changeable` fields (Look, Cut me out, Name strap for #1; Voice, Length, Story shape for #2). Everything else is the sheet as it is. No second sheet.
5. **Adapting in words** needs nothing from the person: "same but warmer, add my name as a lower third" is read by the planner into `adapt` entries (see (a)) and one confirming line appears.

---

## (f) Rollout

* **Server-driven.** `capabilities.templates` lists the templates the stage enables (id, version, name and promise by `X-Locale`, slots, resolved settings, changeable, scaffold, keywords, preview image URL and a 6 s loop URL, `status`). Apps draw the gallery, detail and rows from it, so a template ships, changes or is withdrawn with no app release; a stage knob `templates_enabled` (QA first) and a per-template rollout list implement the gate in (b). A template whose settings name a field the stage lacks (cut-out off, deck flag off) is simply not listed.
* **Order.** Web first (Create v2 flag), then iOS, then Android, one mobile build at a time (Mac capacity rule). Backend first, as in R364.
* **Telemetry** (privacy-first, counts only): events `template_listed`, `template_opened`, `template_chosen`, `template_suggested` (with the rule id), `template_suggest_accepted`, `template_suggest_dismissed`, `template_create_started`, `template_completed`, `template_regenerated`. Fields: template id and version, a day bucket, locale, platform. NO prompt text, file names, name or role text, account id (the video id hashed, as the drawing miss log R385). Read as: completion rate, regenerate rate (a re-render or "make another" soon after) per template, and the touched-field counts (which "Change this" rows people use), to decide what to withdraw or improve.
* **Pricing: none.** A template adds no charge; the effective settings are priced by the existing lines (cut-out line, extra scenes, 4K), and the quote shows them. Free polish and titles cost nothing.
* **Website prompt guide and the R367 page.** `docs/prompt_guide_content.json` already has `features` (13 pages: sketch, footage, photos, your recording, split, neon, mix, cartoon, deck, music, dubbing...). Add one new group "Templates" with the 6 entries generated from the same catalog JSON (name, promise, what you need, sample prompt), so the page and the app cannot drift; each links to its feature page. A test checks every catalog template has an entry in both languages.
* **Localisation.** EN and ES strings for names, promises, slot labels, scaffolds, notes and rows as above; the server picks by `X-Locale`; scaffolds are written, not machine translated. A template is not shown in a language whose required voices or features are off.
* **Accessibility.** Gallery cards are real buttons with the name and promise as the accessible name; previews are decorative with a text description and a pause control (loops stop with reduced motion and show the still); 44 px targets; the suggestion line is `role="status"` (polite), never takes focus; slot tiles state what is missing; contrast 4.5:1 in light and dark; Dynamic Type and TalkBack scale rows without clipping.

---

## (g) Suggesting templates (deterministic, quiet, one at a time)

Owner direction: templates are SUGGESTED, not only browsed. By what is attached, and by what is typed. Always one quiet line, never auto-applied.

### The line

One line above the prompt/Create area: "Looks like a presentation. Use Slides to video?" with two quiet buttons, `Use` and `No thanks` (ES: "Parece una presentación. ¿Usar Presentación a vídeo?  Usar / No, gracias"). 44 px tall, `role="status"` polite, no focus steal, no blocking, no modal, no animation beyond a 150 ms fade (none with reduced motion). At most one suggestion at a time. `No thanks` remembers that template for the session (in memory plus `sessionStorage`, wrapped in try/catch; not stored on the server). Nothing changes until `Use` is tapped. Accepted: the chip shows the template ("Slides to video · about 4 min") and the settings are the template's soft values. No suggestion appears when a template is already chosen, when the person has touched any setting, or while an upload is still in progress.

### Accepting also fills the prompt (templates of prompts)

`Use` applies the template (soft values) AND the scaffold: if the prompt box is EMPTY the scaffold is inserted with its `[placeholders]` highlighted and the first one selected, so typing replaces it (Tab or the "next blank" key goes to the next); if the person already typed something it is NEVER overwritten: the scaffold becomes the placeholder text only. Create refuses to send an unreplaced `[placeholder]` with one inline hint ("Fill in [audience]"), never a modal. Declining or resetting removes the inserted scaffold only while it is untouched.

### Rules table (first match wins; attachments beat words)

Facts come from file kind, counts, duration, has-speech and orientation (the lazy media analysis `understand_media` / `vidup_analyse` transcript and metadata). NO face detection, ever (standing rule: no detecting or framing faces). The talking-head offer states what it saw in plain words and the person confirms: "Looks like a recording of someone talking."; the cut-out then runs on their confirmation only.

| Id | Condition (all must hold) | Suggest | Line (EN) | Notes |
|---|---|---|---|---|
| A1 | exactly 1 attachment of kind deck (.pptx or .pdf), within limits | `slides` | Looks like a presentation. Use Slides to video? | refuses the offer if the deck failed validation |
| A2 | exactly 1 video; duration 15 s to 10 min; has_speech true (at least 20 transcribed words, or speech share at least 40 % of the duration) | `lightboard` | Looks like a recording of someone talking. Make it a talking head on black? | orientation irrelevant (the panel keeps the video's own aspect); wait for the analysis, no speech result yet means NO suggestion (conservative) |
| A3 | photos plus clips count at least 8 (up to 500), at least 5 of them photos, and at most 2 videos with speech | `family_trip` | Looks like a set of memories. Tell it as a story? | the owner's 8 to 30 range is the sweet spot; 31 to 500 gets the same offer, the quote shows the larger price |
| A4 | 1 to 7 photos/clips, or a video without speech, or mixed kinds that match nothing above | none | | too few or unclear: the gallery link stays, no nag |
| A5 | nothing attached, prompt empty | none | | the "Start from a template" link is the only entry |
| T1 | nothing attached or A4; prompt at least 4 words; lexical score of the top template at least 3 and at least 1.5 above the second | that template | e.g. Looks like a quick tips video. Use Quick tips? | below |
| T2 (optional, knob `template_suggest_embed`, default OFF) | T1 found nothing; prompt at least 8 words | best template if similarity at or above the calibrated threshold | same | below |

### Lexical match (default, free, instant, offline)

Normalise the prompt: lowercase, strip accents, drop punctuation, light English and Spanish suffix stripping (plural s/es, ing, ar/er/ir stems not needed: matching is on keyword prefixes). Each template has `keywords.en` and `keywords.es` (draft in the catalog JSON). Score = 1 per keyword hit, 2 per multi-word phrase hit ("top 5", "how does", "small business", "cómo funciona"), summed over both languages. Suggest only if top at least 3 and at least 1.5 above the runner-up; re-evaluated 600 ms after the person stops typing; pure function of the text, no network, deterministic, unit-testable with a table of 60 labelled prompts per language (to write at build time; ship only when at least 90 % of the labelled prompts give the right or no suggestion and none gives a wrong one on the negatives).

### Embedding tier (optional, off by default)

Cohere Embed v4 via Bedrock (the standing choice: never Titan), cosine similarity between the prompt and 6 vectors precomputed from each template's promise plus keywords in EN and ES (stored in the catalog build, no per-request cost for them). One call per evaluation, only after a typing pause and only when the lexical tier found nothing; at most one call per 5 s per session; the prompt is not stored or logged. The threshold is calibrated on the same labelled set before the knob is ever turned on. Cost: one short embedding per evaluation, on the order of a fraction of a cent; state the measured price in the brief before enabling (not measured here: USD 0 spent in this task).

### Privacy and telemetry
Events `template_suggested{rule}`, `accepted`, `dismissed` as counts only (see (f)); rule ids A1 to T2 are the only detail; no prompt text, no file facts beyond the rule id.

### Tests to write at build time
Rules table as data-driven unit tests (inputs are facts, not files); "never suggests when a template is chosen / a setting was touched / dismissed"; dismissal per session; scaffold insertion never overwrites; no face-related field exists anywhere in the suggestion code; labelled-prompt lexical set; accessibility of the line (role status, 44 px, no focus move).

---

## Open decisions for the owner
1. Approve 6 at launch with 5 and 6 gated on a passing golden sample, Kids story and dialogue later, Face plus lesson merged into Talking head on black.
2. Talking head on black depends on the Experimental person cut-out: ship with the label, or default to `key`/off until your hair and glasses test?
3. Slides to video: confirm the `deckToVideo` flag is on for QA and prod (the design doc says default OFF).
4. Adaptation call: allow one extra tiny model call (about USD 0.001) when a template is active and the person typed text, or raise the intake prompt size guard.
5. Lower thirds: go with the thin-line look as the default for all videos with a name, keep the old panel only for old plans? Build size: MVP 6 days (recording-led, web) or full 11.5 days (adds story videos and phones).
6. Name suggestion from the transcript: show it pre-filled with a spelling check (proposed), or never suggest a name?
7. Suggestions: lexical only at launch (proposed), embeddings later after a labelled set exists?
8. Talking head is landscape only for now (split layout); is a vertical variant next?

---

## Slice 1 built (R393, 2 Dec 2026, backend only, branch `r393-templates-backend`, USD 0)

Owner/lead decisions applied: 6 templates, 4 ungated (Talking head on black labelled Experimental, Family trip, Slides to video, Sketchboard explainer), Quick tips and Product promo gated; one tiny adaptation call (about USD 0.001) is allowed in SLICE 2 only; never suggest a name from the transcript; lexical suggestions only; vertical variant later. **Hard requirement from the lead: adding or changing a template is configuration only** (checklist: `docs/TEMPLATES_ADD_IN_5_MINUTES.md`).

### What exists
* **Catalog = data** `backend/lambdas/common/data/templates_catalog.json` (moved from `docs/`, schema `vmk.templates.v1`, `catalog_version`). One entry per template: id, version, order, gated, experimental, name/promise/scaffold/keywords EN+ES, slots (kind, min, max, optional, labels), `settings` (ACTIVE typed fields only), `planned` (RESERVED: narration, structure, titles, card_style; validated, never sent anywhere), changeable, adaptable, `preview {image, loop, placeholder}`, `accepts` (older versions still valid), golden, checks, risks.
* **Runtime** `common/templates.py`: reads `s3://<stage catalog bucket>/templates/catalog.json` when `TEMPLATES_CATALOG_BUCKET` is set (cached 60 s, `TEMPLATES_CACHE_TTL`; an invalid or unreadable copy keeps the last good one; the copy bundled in the code is the final fallback). Per stage, so QA can run a template before prod.
* **Publish** `backend/scripts/templates_publish.py` (dry run by default; `--apply`, `--rollback`, `--offline`, `--strict` for prod, `--previews-dir`): the same validators as the Lambdas, version bumps, previews exist, history copy first, rollback to the previous history object.
* **Knobs** (plans config, all default safe): `templates_enabled` (master, default false), `templates_gated_on` (ids of gated templates whose golden sample passed on this stage), `templates_off` (kill list). A template whose settings need something the stage lacks (whiteboard, person cut-out, voice polish, decks, an aspect that is not ready) is simply not listed.
* **Capabilities** `capabilities.templates` = `{available, enabled, catalog_version, items[], request_note}`; each item: id, version, order, name, promise, gated, experimental, slots, settings (resolved typed values), changeable, planned (+ `planned_active: false`), scaffold, keywords, preview (URLs from `TEMPLATES_PREVIEW_BASE`), request shape. Hidden templates are absent.
* **Request** `template: {id, version, touched: [...]}` + ONLY the touched settings as ordinary top-level fields. `templates.expand` runs first in Create, the quote and the brief (the brief also copies it into `credits_for`), so the three agree. Soft template values fill; hard (touched) values win; an untouched setting that is sent is a 400. A hard value that makes a soft one invalid or flips it drops the soft one (reported in `dropped`), never the person's.
* **Errors** (400, `{code, message}` EN/ES): `template_invalid`, `template_unknown` (also for a gated or off template: indistinguishable), `template_version_old` (+ `current_version`), `template_touched_invalid`, `template_untouched_value`, `template_slot_missing | template_slot_too_many | template_slot_kind` (+ slot, min, max, have). Slots are checked before pricing from the ids the request names (library items count as possible videos). Duration, speech and text slots are NOT checked in slice 1.
* **Price** unchanged: the template key `template=<id>@<v>;touched=...;expanded=<hash of expanded typed settings>` is appended to the price inputs (`fields`), so the R340 token binds the template and what it expanded to; credits equal the credits of the same typed settings (tested).
* **Planner input** `intake.build_user(..., decided=...)` and `intake.check(..., decided=...)`: the DECIDED SETTINGS block (locked = touched, decided = template soft values; typed names and values only, under 700 characters) goes in the USER part of the brief's request check. `_EDIT_READ` is untouched (2249 of 2250). Create's own safety check does not carry the block (it only reads safety and the edit intent kept from the brief). No new model call.
* **Notes** `template_hard_kept` (EN/ES) in `template.notes` of the quote, brief and 202 answers, from a deterministic comparison of the check's typed reading with the touched values (cutout, layout, sketch style, music, aspect, subtitles, length). `template_adapted` and the planner's soft adaptation are slice 2; the data path is ready (`adapted_record`, `validate_adaptations`).
* **Video row** `template_id`, `template_version`, `template_touched` (names). **Statistics** one usage-table row per started video (partition `tpl:<day>`, hashed key, 90 days, counts only; test accounts excluded as R356/R385).
* **Suggestions** `common/template_suggest.py`: `suggest_template(attachments_summary, prompt_text, ...)` for A1-A4, A5 and T1 (EN+ES lexical); also returned by the quote as `template_suggestion` (the quote already holds the attachment facts; a transcript of 20+ words counts as speech, an unread video gives no A2). No face detection. Vectors in `backend/tests/test_template_suggest_r393.py` for the web and phones to port.

### Not done (slice 2 and later)
Typed `narration`, `structure`, `titles`, `card_style` (reserved only); planner adaptation of soft fields and `template_adapted`; duration and speech slot checks; web gallery and phone UI; preview assets (placeholders); CDK wiring of the S3 object (see report); embeddings tier T2.

## Web gallery built (R398, 2 Dec 2026, branch `r398-web-templates`, USD 0, not merged, knob not enabled anywhere)

* **Code** `frontend/src/lib/templates.ts` (every rule, pure), `components/app/Templates.tsx` (gallery sheet, detail, strip, slot tiles, suggestion line, notes), `styles/templates.css`, hooks in `Composer.tsx`, optional `top`/`jumpTo` props on `SettingsSheet.tsx`, keys `tpl.*` in `app-create.{en,es}.json`. Tests `lib/templates.test.ts` (77, incl. the 36 suggestion vectors of `test_template_suggest_r393.py` ported) and `components/app/templates.test.tsx` (21).
* **Visible only when** `capabilities.templates.enabled` is true, it lists at least one item, AND the Create v2 sheet is on (Change this opens it). Otherwise nothing is rendered, no state exists and no request changes: verified against main in a real browser (36 DOM comparisons and the quote, brief and Create bodies, identical).
* **State model.** Choosing a template writes its values into the Create state (look picker, cut-out, layout, polish, music, shape, subtitles) so the chip and the sheet show them. `touched` holds only settings the PERSON changed afterwards (look picker diff against the template's own choice; extras, subtitles, shape and length by the row that changed). Quote, request check (options and `credits_for`) and Create all go through one function: untouched template settings are removed, `template: {id, version, touched}` is added. The quote also carries the touched fields (aspect, subtitles ...) so its expansion, and the price token bound to it, equal Create's.
* **Slots.** `video_own`, `photos_clips`, `deck` and required `text` slots block Create inline (one line, "Nothing is charged until then"; the quote is not asked while a media slot is missing); an unreplaced `[placeholder]` of the scaffold blocks with "Fill in [topic], then create." Tab walks the blanks. Optional and `number` slots never block.
* **Suggestions.** The quote's `template_suggestion` wins, else the page's own port of `template_suggest.py` (A1, A3, T1; the page has no transcript, so `has_speech` is null and A2 comes only from the quote). One line, 600 ms after typing stops, `No thanks` in sessionStorage.

## Follow-ups built (R402, 2 Dec 2026, branch `r402-templates-followups`, USD 0, not merged, not deployed)

1. **Quote parity (verified, no code change needed).** The quote and Create both call `templates.expand(body)` first, then the same `validate_options`, so the touched fields the web sends in the quote body (aspect, captions, look, cutout, layout, music, length ...) expand identically: same `template.key` (id, version, touched, expanded hash), same hard values, same drops, same price token. Pinned by `tests/test_templates_followups_r402.py`: 9 template/touched combinations run the real quote then the real Create with the quote's token (202, no `price_changed`), the `expand` calls are spied and the two keys must be equal; an untouched value sent by a client, an invalid touched value, an unknown touched name and a touched field with no value (plain default, same on both paths) behave the same on both.
2. **Keywords in both languages.** `capabilities.templates.items[].keywords` is unchanged (list for the request locale: built clients keep working); NEW `keywords_all: {"en": [...], "es": [...]}`. The python lexical scoring already read both languages from the catalog (`template_suggest.lexical_scores`), so it is unchanged and now covered by a test. The web parser may read `keywords_all` (en + es) when present and fall back to `keywords`.
3. **Slot check always.** The brief (request check) now runs `check_slots` whenever a template is present, from the ids in `options` and `credits_for` (media, library_media, video_assets, deck, declared), not only when `credits_for` exists. Same typed `template_slot_missing | template_slot_too_many | template_slot_kind` 400s, before any model call. One exception: media named only by `media_count` with no ids (kinds unknown) is not judged there; the quote and Create still check.

## Android built (R404, 2 Dec 2026, branch `android-templates-polish-soften`, USD 0, no model, no render)

* **Code** `mobile/android/.../core/Templates.kt` (every rule, pure: parse, `shape`, touched, scaffold, blocks, suggestions, notes), `ui/TemplatesUi.kt` (link, gallery, detail, strip, slot tiles, suggestion line, notes, switch rows), hooks in `ComposerViewModel`, `CreateScreen`, `VideoSettingsSheet`; request plumbing in `CreateModels` (review `options`, top-level `template`, `credits_for`), `Quote` (`QuoteInputs`), `GenerateBody`, `CreateQueue` (the queued request keeps its template); strings `strings_templates.xml` (EN, ES); tests `TemplatesTest` (JVM, 29) and `TemplatesUiTest` (emulator, debug fixtures `templates_en.json` / `templates_es.json` made from this catalog, flag `files/fake_templates`).
* **Visible only when** `capabilities.templates.enabled` is true with at least one item AND the Create v2 sheet is on. Otherwise nothing is drawn and no request changes (`TemplateRules.shape` with no template returns the same object; tested).
* **Same state model as the web**: a template's values become the Create state (SOFT), `CreateOptions.template.touched` holds what the PERSON changed (diffed in the `options` setter, plus length and My media only), and the quote, the review (`options` and `credits_for`) and Create send `template {id, version, touched}` plus ONLY the touched settings. Tested: the three bodies carry the same template and the same touched fields for every catalog template.
* **Polish my voice** (`voice_polish`), its sub-switch **Trim pauses and fillers** (`voice_polish_tighten`, only with Polish on) and **Soften skin** (`soften`): all default OFF, Experimental tag, top level, never inside `edit`, in Create, the quote body, the review `options` and `credits_for`; shown only with the person's own recording (Polish also needs its sound kept) and where `capabilities.voice_polish.available` / `.tighten.available` / `soften.available` say so.
* **Not on Android yet** (web has it): the 6 s preview loop (the still or the drawn placeholder is shown), the scaffold's first `[blank]` selected after Use / Tab to the next blank (the unreplaced blank blocks Create with one inline line, as on the web), and the `sessionStorage` form of "No thanks" (kept in memory until the app is closed).

## iPhone built (R404, 2 Dec 2026, branch `ios-templates-polish-soften`, USD 0, no model, no render)

* **Code** `mobile/ios/Packages/VideoMKCore/Sources/VideoMKCore/Templates.swift` (every rule, pure: parse, `shape`, `TemplateFields`, touched, scaffold, blocks, notes, suggestions; the twin of Android's `core/Templates.kt`), `VideoMK/CreateModelTemplates.swift` (choose, remove, reset, touched tracking through `form`'s `didSet`, suggestions, refusals), `VideoMK/TemplatesViews.swift` (link, gallery, detail, strip, slot tiles, suggestion line, note line, switch rows). Request plumbing: `CreateOptions.template`, `CreateForm.template`, `GenerateBody`, `QuoteInputs` (quote body and `credits_for`), `BriefRequest.requestBody()` (the review), `APIError.template(code:message:)`; the queued request keeps its template (`CreateOptions` is Codable). Strings `tpl.*` and `v2.polish_*`, `v2.tighten_*`, `v2.soften_*` in `Localizable.xcstrings` (EN, ES). Tests `TemplatesTests` (31, `swift test`; the real catalog and the 35 suggestion vectors) and `VideoMKTemplatesUITests` (simulator, fixtures `VideoMKUITests/Fixtures/templates_*.json`, flag `VMK_DEBUG_TEMPLATES_FILE`).
* **Visible only when** `capabilities.templates.enabled` is true with at least one item AND the redesigned Create is on (`CreateModel.templatesCaps`). Otherwise nothing is drawn, no state exists and no request changes (`TemplateRules.shape` with no template returns the same body; tested).
* **Same state model as web and Android**: a template's values become the Create form (SOFT, never counted as touched); `form.template.touched` holds what the PERSON changed (diffed from `form` in `CreateModel`: look, ingredients, sketch style, layout, cut-out, polish, shape, music, subtitles; length only when picked by hand; My media only from the sheet). Quote body, `credits_for`, review options and Create all take the governed fields from ONE canonical reading (`TemplateFields`) and send only the touched ones plus `template {id, version, touched}`; tested for all six catalog templates (same template object, same touched fields, nothing untouched travels). A touched length and Auto travel the same on the three bodies.
* **Polish my voice** (`voice_polish`), its sub-switch **Trim pauses and fillers** (`voice_polish_tighten`, never without Polish) and **Soften skin** (`soften`): default OFF, Experimental tag, top level, never inside `edit`, in Create, the quote body, the review options and `credits_for`; shown in the Video settings sheet (section "Your recording") only with the person's own recording (Polish also needs its sound kept: "Use the sound of my videos") and where `capabilities.voice_polish.available` / `.tighten.available` / `soften.available` say so. Counted in "N changed".
* **QA build default (not in a plain release)**: Info.plist key `VMKCreateV2Default` from the build setting `VMK_CREATE_V2_DEFAULT` (`project.yml`: YES for Debug and Beta, the TestFlight configuration on the QA backend; NO for Release; `xcodebuild ... VMK_CREATE_V2_DEFAULT=YES` for any configuration). The person's own switch (seven taps on the version row) still wins, and now shows a visible banner (and still speaks it); the last three taps show how many are left.
* **Not on iPhone yet** (same as Android): the 6 s preview loop (the still or the drawn placeholder is shown), the scaffold's first `[blank]` selected after Use, and `No thanks` kept beyond the running app (memory only). Local suggestion A2 (a recording of someone talking) needs the server's quote, as on Android: the phone has no transcript, so only the quote's `template_suggestion` can offer it.

## R411 plain prompts, music and background (3 Dec 2026, catalog_version 4, USD 0, no model, no render)

Owner feedback (Android, Talking head on black): the scaffold `I explain [topic] to [audience]. Draw the key words and numbers beside me.` and `Fill in [topic], then create.` are wrong. The recording says what he talks about; what appears beside him just explains what he says; blanks must never stand in the way; music and background were forgotten.

* **Scaffolds (EN / ES)**, short plain sentences, no brackets, no language push, under 160 characters (tests pin this): lightboard `Use my recording. Show what I say next to me and keep my voice.`; family_trip `Tell the story of these photos and videos in the order they happened.`; slides `Turn this presentation into a video with a clear narration.`; explainer `Explain this idea clearly with simple drawings.`; quick_tips `Give a few short, useful tips, one idea each.`; promo `Make a short ad for my product or business.`; slideshow_recording `Keep my recording whole and add captions.`
* **Blocking**: only attachment slots (video, photos, deck) block, plus ONE required text where nothing else says what the video is about (explainer, quick_tips: the idea; promo: new slot `about`). Product name and call to action of the promo are optional now. The clients block on a `[...]` placeholder only when the scaffold has one, so a bracket-free catalog never blocks (web, Android `Templates.kt`, iPhone `Templates.swift` all key on the scaffold's brackets: no code change needed).
* **Planner**: the template reaches the engine as the typed soft settings (the DECIDED SETTINGS block, no words of the person) and the prompt is the person's own text (the scaffold). The recording-led route derives the title and the board words from the transcript (`recording_plan.title_of`, `recording_split.headline_of`); the prompt is only a fallback with no speech. So nothing relies on a typed topic for the recording templates.
* **Music and background defaults** (typed values only: `music` accepts `auto` or `off`; there is no typed background field, the sketch looks use `sketch_style`):

| template | music (soft) | background |
|---|---|---|
| lightboard | off (the person's voice carries it) | black with neon drawings (`sketch_style neon`) |
| family_trip | auto (the director picks a warm bed) | your own pictures |
| slides | auto | chosen for the video (the deck is the look) |
| explainer | auto | white paper (`sketch_style paper`) |
| quick_tips | auto | chosen for the video |
| promo | auto | your own pictures |
| slideshow_recording | off | your recording, whole |

  Mood (warm, upbeat) cannot be typed today; the planner picks it from the content (docs/MUSIC.md). A typed `music_mood` would be a new engine field and was not invented.
* **Versions**: lightboard, promo and slideshow_recording are version 2 with `accepts: [1]` (price unchanged, older apps stay valid). `changeable` now ends with `music` on every template (at most 3 rows).
* **Web**: the strip shows `Music: Off · Background: Black with neon drawings` (`soundLine` in `lib/templates.ts`) and a `Music` Change this chip that opens the Sound section of the settings sheet.

### Phones follow-up (a separate agent)
1. Android `Templates.kt` / `TemplatesUi.kt` and iPhone `Templates.swift` / `TemplatesViews.swift`: add the `music` Change this chip (the catalog already sends it; `sectionOf` keeps `sound`), and show the line `Music: X · Background: Y` under "Started from" (strings tpl.sound_line, tpl.val.music_auto, tpl.bg.neon / night / paper / own / auto, EN and ES as in the web i18n).
2. Show the same line in the quote and review summary (web Composer / CreditConfirm is another agent's file: add it there when free).
3. Replace the `[topic]`-style sample scaffolds in the phone fixtures (`mobile/android/app/src/debug/assets/templates_en.json`, `mobile/ios/VideoMKUITests/Fixtures/templates_en.json`) and their tests with the new catalog.
4. A typed `background` field (and `music_mood`) if the owner wants a real picker: engine and validators first.
