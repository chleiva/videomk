# Look-aware Options: show only what the chosen look can honour (R197, design, 29 Nov 2026)

Owner (Android, whiteboard video, 4K, Spanish): the Options sheet offered Colors and Background, he picked Sunrise and Purple 3D gas, and the whiteboard video ignored both (it is drawn on paper).
"A setting that does not apply to the style you chose should not be selectable. Auto is auto. Keep it minimalist, do not ruin the UI." Design only: nothing built, deployed or spent (USD 0.00, no model, render or speech call).
Mockups (390x844 at 2x, dark theme, the app's tokens): `docs/design/look_aware_options/` (HTML and PNG, also kept as test evidence).

## 1. Audit: does the engine use it? (read from code, not assumed)

Terms: the **Look** (Auto, Real, Whiteboard, Cartoon; `look`, picker pill on Create) is not **Colors** (Midnight, Paper, Sunrise; request field `theme`; Android calls the type `VideoLook`, web calls it `look` in the form).
**Background** has no request field: the client appends the server's phrase ("with a purple 3D background") to the prompt and the engine reads it (`engine/background.request_wish`).

| Option | Auto | Real | Whiteboard | Cartoon | Evidence |
|---|---|---|---|---|---|
| Colors | applies, except when Auto picks Whiteboard | applies (captions bar, text and chart scenes, cover, closing card) | **ignored**: theme forced to `paper` | applies (sky of the drawn ground is dusk or day by theme, panels beside the characters, captions, closing card) | `v3/director.py:243-246` and `director.py:190-193` (`if wpolicy.allowed: plan["theme"] = whiteboard_policy.THEME`); `procedural_ground.palette`; `theme.caption_bg` |
| Background (moving) | applies only if Auto picks Real | **applies, partly**: visible behind text and diagram scenes only; still when half the beats are charts, maps or code; never with own photos, clips or a deck | **ignored**: no background is chosen (`bg_wish = None if photos or wpolicy.allowed`) | **ignored in practice**: every presenter scene paints a full-frame backdrop or drawn ground over it (`procedural_ground.draw`, "over the whole canvas"); the director still spends a small model call choosing it | `v3/director.py:252-262`, `renderer.py:155-158`, `background.data_heavy` |
| Quality 720/1080/4K | applies | applies | applies | applies | one renderer and frame table (`frame.py`, `docs/FOUR_K.md`); 4K costs 3x (the server multiplier) for every look |
| Subtitles | applies | applies | applies (the board is laid out above the caption band only when captions are on: `whiteboard.py` cache key `ctx.captions`) | applies | caption style comes from the theme only, never from the look (`renderer.py:168-173`) |
| Language | applies | applies | applies | applies, plus a per-character language in the Characters sheet (not in Options) | `plan_handler.py` |
| Watermark | applies | applies | applies (ink mark on the paper: `watermark.py` light/dark weight) | applies | `watermark_spec.py` |
| Format (16:9, 9:16, 1:1, 4:5) | applies | applies | applies, best in 16:9 and 1:1 (tall boards are weakest, `docs/WHITEBOARD.md`) | applies, best in 16:9, 1:1, 4:5 | `look_choice.BEST_ASPECTS`; the hint already exists (web "looks best in") |
| Length | applies, 15 s minimum | same | same | same, a conversation needs 20 s | `look_choice.MIN_SECONDS`, nudge exists |
| Voice | no setting exists (narration voice is the engine's); cartoon voices come with the cast | | | | not an Options item |
| Only use my media (new, not built in clients) | needs own media, which forces Real | applies | cannot occur (own photos, clips and decks lock the other tiles: `with_photos`/`with_deck` false) | cannot occur | `docs/OWN_MEDIA_ONLY.md`; toggle is hidden when nothing is attached |
| Presentation to video (row) | applies (deck forces Real) | applies | choosing it sets the look back to Auto with one line (existing `syncLook`) | same | `LookRules.normalized`, `with_deck` |

Three findings that matter for the design:
1. **Colors and Background are not independent even on Real.** A moving 3D loop must fit the theme (same light or dark mode and a palette of that theme: `background.LOOP_PALETTES`, `loop_fits`). Midnight takes Purple and Green; Paper takes Light; Sunrise takes Warm embers only. The owner's pair Sunrise + Purple 3D gas cannot be honoured as asked even on Real: with theme Sunrise the menu holds only the ember loop, so the purple loop is not found and a procedural gas plays instead (`background.choose`, `loops_for`).
2. **Auto is decided by the planner after the request**: nothing is sent; `art_direction.candidates()` lists the looks the topic allows (footage; whiteboard for processes and concepts; presenter and board for children, tutorials) and one small model call picks. It ignores Colors and Background today, so under Auto a choice can still be dropped when Whiteboard (neither applies) is picked. Own photos or a deck force footage. Per `docs/CREATE_API.md`, Whiteboard and Cartoon are switched on QA and were off on prod at that writing (their tiles are then hidden by `available:false`; the sheet follows the same flag).
3. **The API accepts and silently ignores.** `sf_launcher.validate_options` accepts `theme` and the prompt text for every look; no cross-check. For a whiteboard video `plan["theme"]` is simply overwritten with `paper` and no record says a choice was dropped. Colors and Background are not in the 202 `look.adapted` note.

Client state today: Android Options shows Colors (only with the look picker) and Background (only when the server lists wishes and nothing of the person's own is attached) whatever the look; Web Options shows Colors for every look and has no Background; iOS Options has neither (with the picker, Colors exist only in the older-server pill menu), so iOS already follows the principle below.
Files: `mobile/android/.../ui/OptionsSheet.kt`, `ui/ComposerViewModel.kt` (`syncLook`), `core/Looks.kt` (`LookRules`), `core/Api.kt` (`startVideo`: `theme`, background wish appended); `mobile/ios/VideoMK/CreateOptionsSheet.swift`, `CreateView.swift`, `VideoMKCore/.../LookChoice.swift`, `APIClient.swift:127`; `frontend/src/components/app/Composer.tsx` (Options popover), `lib/looks.ts`; backend `lambdas/common/look_choice.py` (capabilities), `engine/art_direction.py`, `engine/v3/director.py`, `engine/background.py`.

## 2. Design

**Rule: a control that cannot change the video is not on the sheet.** No disabled-with-reason controls (HIG: do not show controls that do nothing; Material 3: remove unavailable options, explain only when a user could expect them). Disabled rows would keep the sheet as long as it is today and need an explanation each. One quiet footnote line says why, only where a person might look for the control.

| Look chosen | Sections on the Options sheet (in this order) |
|---|---|
| Whiteboard | Presentation row, Quality, Subtitles / Language / Watermark, Format, footnote "Whiteboard videos are drawn on paper, so colors and background are set for you." |
| Cartoon | Presentation row, **Colors**, Quality, rows, Format, footnote "Cartoon scenes come with their own backdrops, so there is no background to choose." |
| Real | Presentation row, **Colors**, **Background**, Quality, rows, Format; with own media: "Only use my media" instead of the Presentation row, and no Background (as today) |
| Auto | same as Real |

Decisions and why:
* **(a)** Hide, never disable. Whiteboard loses Colors and Background; Cartoon keeps Colors (real effect on every scene) and loses Background (a full-frame backdrop covers it).
* **(b) Auto shows Colors and Background (recommended)** and **honours them**: the server's Auto candidate list drops the looks that would ignore the choice (Colors chosen: no Whiteboard; a 3D or moving Background chosen: Real only; "Still background" excludes nothing). So "Auto" means "the producer decides among the looks that can do what you asked": the choice is never dropped and nothing is explained. Rejected: hiding both under Auto (removes the feature from the most-used look), showing them without honouring (the bug returns whenever Auto picks Whiteboard), a dead "Colors: Auto" stub. If the owner declines the server step (decision 1), fall back to: Auto shows Colors only and hides Background.
* **(c) Kept, not sent.** Switching the look never clears the person's choices (back to Real, Sunrise is still selected: HIG state preservation), but the request is built from what is visible: a client function `applicable(look, attached)` decides, and the body carries only applicable options. A hidden choice cannot leak. The only forced change is the Colors to Background coupling below.
* **Coupling (new, small).** When Colors is not Auto, the Background chips show only the loops that fit: Midnight: Purple 3D gas, Green 3D aurora; Paper: Light 3D gas; Sunrise: Warm 3D embers; "Any moving background" and "Still background" always. Picking Colors that conflicts with the chosen Background resets Background to Auto (visible on the chip row, announced). Colors Auto with a 3D Background is fine: the server sets the theme (`wish_theme`). This also fixes the owner's Sunrise + Purple pair for Real.
* **(d) Look picker unchanged.** No per-look capability lines: the tile note ("Drawn by hand") is already right and a line there would pull a settings list into a chooser.
* **(e)** Result chips ("As a Short", "In Spanish", "30 seconds") are about the finished video and are untouched.
* **(f) Order and grouping.** No reordering (the owner likes the sheet; stable places): [Source group] Presentation to video, Only use my media (each only when it applies; they are inputs, so they sit together at the top), then Colors, Background, Quality, the Subtitles / Language / Watermark card, Better dictation, Format. The sheet gets shorter by itself: Whiteboard fits one phone screen without scrolling (see mockup), Cartoon nearly. No setting is added.
* **(g) Accessibility.** The look is chosen outside the sheet (the pill), so sections never appear or vanish while the sheet is open; they are simply absent when it opens (not composed or rendered, never visually hidden but still focusable). The only live changes: Background chips narrowing after a Colors pick (a polite announcement only if the choice was reset: "Background set to Auto") and the footnote (plain text, read in order after Format). VoiceOver and TalkBack focus stays on the heading "Options" at open; the existing chips and swatches keep radio semantics (`selected`). Large text: the swatches already go 2 by 2; the footnote wraps. Light and dark: footnote uses the secondary text token (at least 6:1 in both). Reduced motion: nothing animates.
* **Wording** (EN / ES, the app's own words): "Options / Opciones", "Colors / Colores", "Background / Fondo", footnote ES "Los videos de pizarra se dibujan sobre papel: los colores y el fondo ya están decididos." and "Las escenas animadas traen sus propios fondos, así que no hay fondo que elegir."

### Request body rule (clients, one function, same on Android, iOS, web)
`theme` is sent iff Colors is applicable and not Auto. The Background phrase is appended to the prompt iff Background is applicable, not Auto, and no own pictures or deck are attached. `look`, `cast` and `extras` are unchanged. Everything else omitted means Auto.

| Case | Body (relevant fields) |
|---|---|
| Whiteboard, state still holds Sunrise + Purple | `{"prompt":"...","look":"whiteboard","target_minutes":0.5,"language":"es","resolution":"2160p"}` (no `theme`, prompt without the phrase) |
| Cartoon, Sunrise | `{"look":"cartoon","theme":"sunrise"}` |
| Real, Sunrise + Warm 3D embers | `{"look":"real","theme":"sunrise","prompt":"... with a warm 3D background"}` |
| Auto, Purple 3D gas, Colors Auto | `{"prompt":"... with a purple 3D background"}` (no `look`, no `theme`; server sets Midnight) |

## 3. Backend and engine honesty (no prompt change)

* Where a look ignores a setting the server keeps its behaviour: **accept, ignore silently, stamp nothing, no 400** (a 400 would break older apps that still send `theme`). `validate_options` is not touched; whiteboard keeps overriding the theme; no LLM prompt gets a rule.
* Capabilities (additive, one place for the truth, older clients unaffected): per look `"honours": ["colors","background"]` (Auto and Real both; Cartoon `["colors"]`; Whiteboard `[]`) in `look_choice.capabilities`, and a `"theme"` on each background phrase (`gas-brand-dark: midnight`, `gas-ember-dark: sunrise`, `gas-aurora-dark: midnight`, `gas-brand-light: paper`, others `null`), taken from `background.WISH_LOOKS`. A test pins `honours` to the engine (whiteboard forces `paper`; cartoon draws over the background). An older server (field absent): the client shows Colors and Background as today.
* Decision-1 step: `art_direction.candidates()` filters as in (b), about 6 lines, deterministic, no model call added; with one candidate left Auto makes no call (it saves one).
* Optional saving: skip the background-choice model call when the look is Cartoon (its result is never visible).

## 4. Work and tests

| Area | Work | Size |
|---|---|---|
| Backend | `honours` and `theme` in capabilities and i18n footnote keys; Auto filter (decision 1); tests: honours pinned, candidates with a theme or a 3D wish, whiteboard overrides theme | S |
| Android | `OptionsRules` (pure: sections for look and attachments, `fit` coupling, `applicable`); `OptionsSheet.kt` conditions, chip filter, footnote, strings en/es; `Api.kt` body from `applicable`; announcement; the own-media row goes in the Source group when R194's client is built | M |
| iOS | no Colors or Background exist, so no UI change and no footnote; guard in `APIClient` so a stale colour is never sent with a chosen look; the own-media row (R194 client) uses the Source group | S |
| Web | hide Colors when the pick is Whiteboard, filter nothing else (no Background on web), footnote, body from `applicable`, `app-create.*.json` | S |

Tests (all deterministic, USD 0): pure-function table tests in each client, one case per look (Auto, Real, Whiteboard, Cartoon) by attachment (nothing, photos, deck): which sections exist; request body per look as in section 2 including a stale hidden choice; `fit` cases (Paper drops Purple, Midnight keeps Purple and Aurora, Sunrise keeps Embers); a UI check that the hidden section tags (`look-*` swatches, `wish-*` chips) do not exist for Whiteboard (Compose `androidTest` `CreateV2UiTest`, vitest `look.test.tsx`); a backend contract test on capabilities. Not run in this design pass (no mobile build slot, no emulator).

## 5. Decisions for the owner
1. Under Auto, may a chosen Colors or 3D Background steer the producer away from looks that cannot show it (recommended yes; otherwise Auto hides Background)?
2. Keep the one-line footnote on Whiteboard and Cartoon (recommended yes; it is two strings, droppable)?
3. iOS stays without Colors and Background (recommended yes: already minimal; adding them would be a new setting).

## 6. Built (29 Nov 2026, branch `options-build`; owner decisions 1 to 3 were all yes)
* **Backend** (`common/look_choice.py` `HONOURS`, `capabilities_api.looks`, `engine/art_direction.candidates`, tests `tests/test_look_aware_options.py`): per look `honours` (Auto and Real `["colors","background"]`, Cartoon `["colors"]`, Whiteboard `[]`), a `theme` on each background phrase, and under Auto a chosen Colors drops Whiteboard and a 3D or moving Background leaves footage only (no model call; one candidate left means no call). `theme` is now part of the options the director reads. The server still accepts and silently ignores an inapplicable option (no 400, nothing stamped).
* **Android** (`core/OptionsRules.kt`, `core/GenerateBody.kt`, `ui/OptionsSheet.kt`): sections per look, Background chips follow Colors (a pick that does not fit resets Background to Auto and says so), footnote on Whiteboard and Cartoon, a kept but hidden choice is never sent (`OptionsRules.forRequest`). Absent `honours` (an older server) shows both, as before.
* **iOS** (`OptionsRules.swift`, `GenerateBody.swift`): no Colors or Background sections (unchanged); a colour is never sent with a look that ignores it.
* **Web** (`lib/looks.ts` `colorsApply`): Colors hidden and not sent on Whiteboard, one footnote line. Web has no Background.
* **Not done**: no device or screenshot review of the sheet (no emulator or simulator run); the instrumented `CreateV2UiTest` has no new case (the section rules are pure functions with table tests).
* **R207 (29 Nov 2026) iOS follows Android**: decision 3 (iOS without Colors and Background) is reversed after the owner found the Look pill listing the colour themes and an empty Options sheet on iPhone. `OptionsRules.sections` / `fit` / `pickColors` / `forRequest` mirror `OptionsRules.kt`; the Options sheet has Colors (Auto, Midnight, Paper, Sunrise as chips) and Background (the server's `looks.backgrounds.ask`, narrowed by the Colors) for a look that honours them, the two footnotes, and the Background phrase is appended to the description (`GenerateBody`). The Look pill only ever opens the looks.
