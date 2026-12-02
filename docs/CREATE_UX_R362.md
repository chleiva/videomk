# Create screen redesign: one place for choices (R362, design only, 1 Dec 2026)

Status: DESIGN ONLY. No app code, no deploy, USD 0 spent (no model, speech, render or AWS call). Two interactive prototypes, screenshots, a recommendation and a migration plan.
Owner complaint: the Create screen spreads related choices over four places (format chip, length chip, Look chip with its own sheet, a separate Options button). He wants one minimalist, Apple-quality experience where defaults do the work and nothing is hidden that people need or shown that they do not.

Prototypes (single self-contained HTML, open in any browser, phone frame 390x844 plus a Desktop button; state buttons across the top; EN/ES, light/dark, large text, reduced motion):
- `docs/media/r362/alt_a.html` (recommended), `docs/media/r362/alt_b.html`.
- Stills: `docs/media/r362/shot_*.png` (phone and desktop, deviceScaleFactor 1).
- All swatches and content are invented. Credit numbers in the prototype are demo values.

## 1. Inventory (read from the code, 1 Dec 2026)

Sources: web `frontend/src/components/app/Composer.tsx`, `frontend/src/i18n/app-create.*.json`; Android `ui/CreateScreen.kt`, `ui/OptionsSheet.kt`, `ui/LookPicker.kt`, `core/CreditConfirm.kt`, `res/values/strings_create.xml`; iOS `CreateView.swift`, `CreateOptionsSheet.swift`, `CreateSheets.swift`. Requirement rows R340, R344, R357, R359 in `docs/REQUIREMENTS_TRACKER.csv`.

Who needs it: E = everyone, S = sometimes, P = power. Credits column: how the choice changes the price (the price is shown only after review, R340).

| Option | Who | Default | Where it lives today | Credits |
|---|---|---|---|---|
| Prompt (text) | E | empty | big field; web, Android, iOS | none |
| Dictation (mic) | E | off | mic button in the tool row | none (Better dictation is a daily quota, not credits) |
| Suggestion chips ("Try one") | E (first time) | shown while empty | row above the dock (web also under the card) | none |
| Photos and videos (up to 500, duplicates skipped R357) | S | none | attach button menu: From VideoMK, From your phone, Presentation to video; tray of thumbnails; grid sheet; item sheet | length and source minutes (R340 and pricing doc) |
| Presentation to video (PowerPoint, PDF) | S | none | Options sheet (Android), attach menu | length |
| Format / aspect (YouTube 16:9, Shorts 9:16, Instagram 4:5, LinkedIn, X, Video) | E | Shorts, 9:16 (per 29 Nov decision) | "For" pill menu; Android also has 4 aspect tiles (16:9, 9:16, 1:1, 4:5) in Options | none |
| Length (Auto about N s, 15 s ... 12 min, "Suggested" for a deck) | E | Auto, about 30 s | "Length" pill menu; rows greyed if the platform or plan does not allow | main driver (credits depend on length) |
| Look: Auto, Real, Whiteboard, Cartoon (Experimental) | E | Auto | "Look" pill opens a sheet of four tiles (web: popover) | Cartoon: normal credits, refund rule R277 |
| Characters (cast, up to N, board switch) | S | "we pick for you" | fourth pill, only with a cast look, own sheet | none |
| Colors: Midnight, Paper, Sunrise | S | Auto | Options sheet (hidden for Whiteboard and Cartoon) | none |
| Background wish (chips from the server) | P | Auto | Options sheet (hidden for looks that draw their own) | none |
| Scenes (older server only) | P | Auto | Options sheet | none |
| Only use my media | S | off | Options sheet, only with media attached | fewer stock extras |
| Use the sound of my videos | S | on | Options sheet, only with a video attached | none |
| Quality 1080p / 4K | P | 1080p | Options sheet; "i" opens cost sheet | multiplier (2x or more) |
| Subtitles | E | on | Options sheet | none |
| Start with the best moment (cold open) | P | off | Options sheet | none |
| Narration language | E | same as description | Options sheet (menu) | none |
| Watermark (default / none / VideoMK / own logo; Shows: whole video or now and then) | P | plan default | Options sheet | none |
| Better dictation (record, transcribe) | S | on where the plan has it | Options sheet, but it is an app preference, not a video option | daily quota |
| Credits (R340) | E | automatic | no number on Create; after review a card "This video will use N credits", 5 s countdown (10 s with TalkBack), Cancel, Pause, Start now | the number is shown only here |
| Questions (unclear wish) | E | asked when needed | full-screen "A quick question" (Question 1 of N, chips, Other, You decide, Make it now), then "Ready when you are" summary | none |

Coming, not in the apps yet:

| Option | Who | Proposed default | Source | Credits |
|---|---|---|---|---|
| Ingredients (stock videos, stock photos, my media, sketchboard); a mix is more than one ingredient | S | Auto look: the agent chooses | R359 | stock generosity inside the R358 margin rule; no extra number for the person |
| Sketch style: paper, night, neon (hand or pen where supported) | S | paper (agent may choose) | R359 | none |
| Mix look (real scenes and sketchboard scenes) | S | not default | R359 | none |
| Person cut-out Off / Cut out (key) / Person (Experimental) | S | Off | R344, R360 | extra credits (amount from R344) |
| Neon lightboard look (person on a neon board) | S | follows cut-out Person + neon | R360 | as cut-out |
| Split layout (video beside the sketchboard) | S | off | R360 | none expected |
| Edit options for a recording: trim, subtitles, dubbing, color grade, overlays | S | off except subtitles and grade Auto | recording-led edit R314 | dubbing is speech: expect extra; the rest none (to confirm) |
| Voice and music | S | chosen for you | not exposed in the three clients today | none |

What the inventory shows:
1. Format and length are each in a menu of their own, and Android repeats format as tiles in Options. Same question, two homes.
2. Look is a separate sheet; Colors (a different idea) sits in Options; Characters is a fourth pill. Three homes for "how it looks".
3. Options mixes five unrelated things: how it looks, the recording, sound, size, preferences (Better dictation).
4. Only three controls are used by almost everyone: prompt, format, length. Everything else is "sometimes" or "power".

## 2. Principles

1. Group by intent: What (words and media), How it looks, Size and length, Sound, Extras. Never by engine module.
2. Essentials on the screen: prompt, media, one summary of the choices, mic, Create. Everything else is one tap away in ONE place, one sheet.
3. Defaults do the work. A person can type a sentence and press Create. The summary chip shows what will happen ("Shorts, about 30 s") and nothing for the parts that are on Auto.
4. The chip says the truth. It changes live as options change, and shows "N changed" for non-default Extras so nothing is hidden silently.
5. Show only what applies (hidden, never greyed, where the choice cannot change the video: ingredient chips under Auto, cut-out without a video, style without a sketchboard). Where a choice is blocked by something the person can fix, show it dimmed with the reason ("Add photos or videos first").
6. One sheet pattern everywhere: grabber, title, Done, live summary line, jump chips, sections. Bottom sheet on phones, side panel on desktop. No nested sheets and no menus inside the sheet except the language and watermark selects.
7. One primary action: Create, no number on it (R340). The number appears after review, on the countdown card.
8. Never lie in the layout: suggestions and tray are in the layout flow (never overlay each other), the prompt shrinks first, the tray collapses to one row when the keyboard is open.
9. Calm words, no engine words. "Sketch" not "whiteboard" in the UI where the ingredient model lands; "Experimental" tag on Cartoon and Person cut-out only.
10. Accessibility is layout, not a bolt-on: 44 pt targets, reading order = visual order, Dynamic Type to 200 percent, Spanish 30 percent longer, reduced motion, dark and light with the same token set.

## 3. Information architecture

```
Create screen                       Video settings sheet (ONE)
  What   prompt, media tray           Look         tiles Auto / Real / Sketch / Mix / Cartoon
         suggestions (when empty)                  Ingredients (chips), Sketch style (swatches + preview),
  Summary chip "Shorts . about 30 s"               Characters (Cartoon), Person cut-out + Split (video attached)
  Tools  attach . mic . Create        Your recording (only with a video): keep sound, trim, color grade, titles
                                      Size and length  Format tiles + Length chips (Auto first)
                                      Sound        narration language, dub my recording, voice, music
                                      Extras       subtitles, best moment, quality, watermark, Reset
```
Moves: Format and Length leave their pills and Android's Options; Look leaves its pill and sheet; Characters leaves its pill (it is a row under Cartoon); Colors, Background, Scenes become "Sketch style" and ingredients, or stay as a server-driven row under Look for older servers; Options sheet content is redistributed; Better dictation leaves Create and goes to Settings, Dictation (open question 3); "Only use my media" becomes the My media ingredient chip.

## 4. Two alternatives

### Alt A: One chip, one sheet (recommended)
Create shows prompt, tray, suggestions, ONE summary chip, tool row (attach, mic, Create). The chip opens the single Video settings sheet with the five sections above. Look tiles are presets of ingredients; Mix is selected automatically when ingredients are mixed.
Pros: the screen is almost empty, so the keyboard layout is simple and the screenshot looks like an Apple app; one mental model ("tap the line to change anything"); one implementation of the sheet to test per client; the chip makes defaults visible.
Cons: the most chosen creative decision (Look) is one tap deeper than today's pill; discoverability depends on the chip looking tappable (icon, chevron, border); a long sheet needs jump chips.

### Alt B: Look rail plus one sheet
Create shows a row of look cards (Auto, Real, Sketch, Mix, Cartoon, with the style chips appearing under it for sketch) above the dock, and a one-line "Shorts, about 30 s" row that opens the sheet for size, sound, ingredients, cut-out, recording, extras.
Pros: look is visible and one tap; the most visual choice is shown visually; good for first-time discovery.
Cons: "how it looks" lives in two places (rail for the preset, sheet for ingredients, cut-out and split), which is the owner's complaint again in a smaller form; the rail competes with suggestions and tray for the space above the keyboard (it must collapse to text chips while typing, a second layout to build and test); style chips on the screen add a second row; more vertical pressure with large text and Spanish.

### Recommendation: Alt A
Reasons: (1) it fully answers "related choices in one place"; (2) it is the smallest screen, so the three fragile cases the owner hit (chip behind thumbnails, duplicates in the tray, keyboard) get a simple, testable layout; (3) all later features (ingredients, cut-out, recording edit) have a home without touching the Create screen again; (4) one sheet component, same on three clients. Mitigation for discoverability: the chip has an options icon, border, chevron and the live summary; on first run a one-time coach line "Tap here to change the look, size and length" (dismissible, reduced motion safe). If measurement later shows people never open the sheet, add B's rail as an experiment, not as a second source of truth.

## 5. Component spec for Alt A

### 5.1 Create screen (phone, top to bottom, all in the layout flow)
1. Top bar, 44 pt: Close (X) left, title "New video" centered (17 pt semibold).
2. Prompt: flexible height, min 64 pt (2 lines), 22 pt semibold, placeholder "Describe your video…". The prompt shrinks first when anything else grows.
3. Media tray (only with media): one row of 56 pt thumbnails plus a dashed Add tile (44 pt target), under it a count line "8 photos . 2 videos" and, when duplicates were skipped, one quiet pill "2 duplicates skipped" (polite live region, fades after 4 s but stays in the count). With the keyboard open the thumbnails shrink to 36 pt and the duplicate pill is dropped (the count stays). The same file is never shown twice (R357).
4. Suggestion chips: one horizontal row, 44 pt chips, shown only while the prompt is empty. They are never overlaid by the tray: tray, then chips, then dock, in one column. Tapping a chip fills the prompt and removes the row.
5. Dock: row 1 the summary chip (full width, 48 pt, options icon, text, optional "N changed" badge, chevron). Row 2 tools: Attach (44), Mic (44), flexible space, Create (48 pt, accent fill). Create has no credit number; with nothing to make it is dimmed but stays tappable and focuses the prompt (current behaviour).
6. Keyboard: sits below the dock; dock rides above it. With the keyboard open and Spanish at 200 percent text the summary text wraps to 2 lines (max); never truncate the platform name (use short names in the chip: "Shorts" not "Shorts . Reels . TikTok").

Summary chip text rule: `{format short name} . {length} . {look and style if not Auto}`. Auto length reads "about 30 s". Examples: "Shorts . about 30 s" (all defaults), "YouTube . 2 min . Sketch neon", "Shorts . about 30 s . Mix paper . 2 changed". Look Auto is omitted so defaults stay quiet.

### 5.2 Video settings sheet
Phone: modal bottom sheet, opens at 88 percent height, grabber, swipe or Done closes, scrim tap closes. Desktop: 420 px side panel docked right, page stays visible. Header: title, Done (accent text). Under it the live summary line (polite live region). Jump chips (Look, Size, Sound, Extras) scroll to the section, 36 pt visual, 44 pt hit area. Sections have 12 pt caps headings.

| Section | Content | Shown when |
|---|---|---|
| Look | Tiles: Auto, Real, Sketch, Mix, Cartoon (Experimental tag). One line under the tiles says what the choice means. | always |
| | Ingredients chips (multi-select): Stock videos, Stock photos, My media, Sketchboard; at least one stays on ("Keep at least one ingredient"); My media dimmed with "Add photos or videos first" until media is attached | look is not Auto or Cartoon |
| | Sketch style: three swatch cards (Paper, Night, Neon) and a larger preview; the agent chooses when untouched | Sketchboard is on |
| | Characters row ("We pick for you") opens the existing Characters sheet | look is Cartoon |
| | Show me on the board: Off / Cut out / Person (Experimental) with one line; Video beside the board switch | a video is attached and Sketchboard is on |
| Your recording | Keep the original sound, Trim pauses and mistakes, Color grade Off/Auto, Titles and name tags | a video is attached |
| Size and length | Format tiles with a real aspect glyph and ratio (YouTube 16:9, Shorts 9:16, Instagram 4:5, LinkedIn 4:5); Length chips with Auto first ("Auto . about 30 s"); a one-line note when the platform limits length | always |
| Sound | Narration language select (Same as my description first); Dub my recording into (select); Voice (Chosen for you, opens picker later); Music Auto / Off | dub row only with a video; voice and music need engine flags (open question 4) |
| Extras | Subtitles, Start with the best moment, Quality 1080p / 4K ("4K uses more credits and takes longer", no number), Watermark select, Reset to suggested | always; the watermark row is absent when the plan forces it (shown as a fixed line) |

Rules: choosing Cartoon with a length under its minimum moves the length and says so in a status line ("Length changed to 45 s. Cartoon needs 45 s or more."), the same behaviour as today's `looks_length_moved_look`. Choosing Auto look resets ingredients, style, cut-out and split to the agent's choice. Hidden choices are kept in memory but never sent (existing `OptionsRules.forRequest` behaviour).

### 5.3 States
Empty; typing with keyboard (tray collapsed, chips above dock); media attached (count, duplicates note); sheet open at each section; look picker with ingredients; sketch style with preview; recording options; checking ("Checking your request…" capsule with Cancel); question card (Question 1 of N, answer chips, Other, You decide, Make it now); countdown card ("This video will use N credits", "Starts in 5 s", draining bar, Cancel, Pause, Start now); starting; started. Countdown is 5 s, 10 s and paused while accessibility focus is in the card (existing R340 rule). Error and not-ready states keep today's copy.

### 5.4 Copy (EN / ES)
| Key | EN | ES |
|---|---|---|
| create.title | New video | Nuevo video |
| create.prompt | Describe your video… | Describe tu video… |
| create.create | Create | Crear |
| settings.title | Video settings | Ajustes del video |
| settings.done | Done | Listo |
| look.title | Look | Estilo |
| look.auto / real / sketch / mix / cartoon | Auto / Real / Sketch / Mix / Cartoon | Auto / Real / Boceto / Mixto / Dibujos |
| look.experimental | Experimental | Experimental |
| look.note.auto | We choose the mix from your idea. Pick a look to decide yourself. | Elegimos la mezcla según tu idea. Elige un estilo para decidir tú. |
| look.note.mix | Real scenes and sketchboard scenes in one video. | Escenas reales y escenas de pizarra en un mismo video. |
| ingredients.title | Ingredients | Ingredientes |
| ingredients | Stock videos / Stock photos / My media / Sketchboard | Videos de archivo / Fotos de archivo / Mis archivos / Pizarra de bocetos |
| ingredients.need_media | Add photos or videos first | Añade primero fotos o videos |
| ingredients.last | Keep at least one ingredient | Deja al menos un ingrediente |
| style.title / paper / night / neon | Sketch style / Paper / Night / Neon | Estilo de boceto / Papel / Noche / Neón |
| cutout.title | Show me on the board | Mostrarme en la pizarra |
| cutout.options | Off / Cut out / Person | No / Recortar / Persona |
| split | Video beside the board | Video junto a la pizarra |
| recording.title | Your recording | Tu grabación |
| recording.rows | Keep the original sound / Trim pauses and mistakes / Color grade / Titles and name tags | Mantener el sonido original / Recortar pausas y errores / Corrección de color / Títulos y rótulos con nombre |
| size.title / format / length | Size and length / Format / Length | Tamaño y duración / Formato / Duración |
| length.auto | Auto . about 30 s | Auto . unos 30 s |
| sound.title / language / dub | Sound / Narration language / Dub my recording into | Sonido / Idioma de la narración / Doblar mi grabación al |
| language.same | Same as my description | El mismo de mi descripción |
| extras.title | Extras | Extras |
| extras.rows | Subtitles / Start with the best moment / Quality / Watermark | Subtítulos / Empezar con el mejor momento / Calidad / Marca de agua |
| quality.4k | 4K uses more credits and takes longer. | 4K usa más créditos y tarda más. |
| settings.reset | Reset to suggested | Restablecer lo sugerido |
| chip.changed | N changed | N cambios |
| tray.duplicates | N duplicates skipped | N duplicados omitidos |
| confirm.title | This video will use N credits | Este video usará N créditos |
| confirm.starts | Starts in N s | Empieza en N s |
| confirm.buttons | Cancel / Pause / Start now | Cancelar / Pausar / Empezar ya |
| question.title | A quick question | Una pregunta rápida |

Existing keys (`create.*`, `create_*`) are reused where they already exist; the table lists the wording, the migration slices add keys. Money words are always "credits" ("créditos").

### 5.5 Accessibility labels and order
- Summary chip: role button, "Video settings. Shorts, about 30 seconds, Sketch neon, 2 changed. Opens one sheet." (has popup: dialog).
- Reading order on Create: Close, Prompt, tray items ("Photo 1 of 10", "Video 3 of 10"), duplicates status, suggestions group "Try one", summary chip, Attach ("Add photos or videos"), Dictate, Create. Create state text (ready or why not) via described-by, as today.
- Sheet: dialog with title; focus moves to the title on open and back to the chip on close; Back and Escape close it; background is inert (iOS: `accessibilityViewIsModal`; Android: sheet is its own window; web: `inert`).
- Tiles are a radio group (selected state spoken); ingredient chips are checkboxes; toggles are switches with their label; selects are native.
- Dimmed items keep a spoken reason ("My media, dimmed, add photos or videos first").
- Countdown card: announces title and "starts in N seconds. Cancel or Start now." once; the bar is decorative; timer is 10 s with TalkBack, VoiceOver or Switch Control and pauses while focus is in the card.
- Targets 44 pt (48 dp on Android) for every control; jump chips and thumbnails get padded hit areas.
- Reduced motion: no sheet slide (cross-fade 0 ms), no bar animation (number only), spinner becomes a static ring plus text.
- Dynamic Type and font scale 200 percent: dock chip wraps to two lines, tiles reflow from 5 to 2 per row, length chips wrap; the Create button stays on its own row if it does not fit. No horizontal scrolling inside the sheet.
- Spanish: strings up to 30 percent longer fit by wrapping (checked at 135 percent in the prototype, EN and ES stills).
- Color: one accent (existing brand indigo 4B45E0 light, AAA8FF dark), tokens for surface, line and text; selected state is never color alone (check mark on ingredient chips, border plus tint on tiles, "selected" in speech).

### 5.6 What leaves the Create screen
The Format pill, Length pill, Look pill, Characters pill and the Options button disappear. The attach button, mic and Create stay in the same places. The tray, suggestions and duplicate handling are R357 and keep their rules, with the layout rule above.

## 6. Migration plan (small slices, each shippable, behind one flag `create_settings_v2`)

Web (React):
1. `SettingsSheet` shell: panel on desktop, bottom sheet under 640 px, jump chips, live summary line, tests for open and close focus.
2. Move Size and length and Extras sections in (reuse existing menus' data, `lengthMenu`, `resolutionOf`).
3. Look section on the existing look picker data (tiles, notes, length-moved rule); Colors and Background kept as a server row.
4. Summary chip replaces the three pills and the Options button; remove old popovers behind the flag.
5. Layout rule: tray and suggestions in flow, collapse with the keyboard (visual viewport API), duplicate note.
6. R359 ingredients and sketch style when the server lists them; R344/R360 cut-out and split; recording options.
7. Remove the flag, delete the old Composer popovers, update i18n EN/ES.

Android (Compose):
1. `VideoSettingsSheet` composable (ModalBottomSheet, same `PickerSheet` pattern as LookPicker) with the sections as private composables; start with Size and Extras by moving `CreateOptionsSheet` rows.
2. Summary chip in the dock (`CreateDockUi`) with the same logic as `platformPillValue` and `AutoLength.pill`; remove the three Pills and the Options button.
3. Move Look tiles and Characters row into the sheet; `OptionsRules.sections` decides what shows.
4. IME fix: tray, suggestions and dock in one `Column` with `imePadding`, tray collapses on IME (fixes the R357 screenshot).
5. Ingredients, sketch style, cut-out, recording rows when `caps` lists them.
6. UI tests per section, TalkBack order test, 200 percent font test (existing `Create*UiTest` patterns).

iOS (SwiftUI):
1. `VideoSettingsSheet` (`.sheet` with `.presentationDetents([.large])` and grabber) reusing `LookSheet` tiles and `CreateOptionsSheet` rows.
2. Summary chip button in the dock; remove `forPill`, `lengthPill`, `lookPill`, `castPill`, the Options button.
3. Keyboard: `ScrollView` plus safe-area inset for the dock, tray collapse with `@FocusState`.
4. R359 ingredients, style swatches, cut-out, recording rows.
5. UI tests (`VideoMKCreateOneFlowUITests` patterns), VoiceOver order, Dynamic Type XXXL snapshot.

Order across clients: web first (fastest to review on the owner's phone browser), then Android (owner's primary), then iOS. Each slice commits with test evidence per `AGENTS.md`.

## 7. Open questions for the owner (5)
1. Recommend Alt A (one chip, one sheet). Do you accept that Look becomes one tap deeper, with a one-time coach line, rather than a rail on the screen (Alt B)?
2. Name: "Sketch" instead of "Whiteboard" in the UI, and "Mix" as its own tile that also appears automatically when ingredients are mixed. OK?
3. Better dictation is an app preference, not a video option: move it from Options to Settings. OK?
4. Voice and music are not user options today. Show "Voice: chosen for you" and "Music: Auto / Off" now (needs two engine flags) or leave them out until they exist?
5. Price words: for 4K, person cut-out and dubbing the sheet says "uses more credits" without a number and the number appears only on the countdown card (R340). OK, or do you want a small "+" marker on the summary chip?

## 8. R363 web build (2 Dec 2026): all seven web slices behind ONE flag `createV2`

Flag (default OFF in the shipped bundle; ON in `astro dev` and in a build made with `PUBLIC_CREATE_V2=1`): open the app with `?createV2=1` (off: `?createV2=0`); the choice is kept in localStorage `vmk_create_v2`. Code: `frontend/src/lib/createV2.ts` (flag, tiles, chip text, keyboard rule), `frontend/src/components/app/SettingsSheet.tsx` (the one sheet), `frontend/src/styles/create-v2.css`, wiring in `Composer.tsx` (chip, sheet, tray rules, deck item in the attach menu) and `SettingsPage.tsx` (Better dictation). Strings: `cx2.*` (EN and ES) and `settings.better_*`.
Decisions applied: Whiteboard is "Sketch" in the UI (server look id stays `whiteboard`), Mix is its own tile (virtual: Real with the sketchboard and a stock ingredient, also reached by ticking ingredients), Better dictation moved to Settings, Voice (chosen for you) and Music (Auto/Off) shown, "uses more credits" with no number for 4K and cut-out; the number stays on the countdown card.
Not wired yet (controls dimmed, "Coming soon", only behind the flag): `music` (no typed request field on main; switch `MUSIC_FIELD_ON` in createV2.ts when the engine flag lands) and `edit.cutout` / `edit.layout` (main reads them from the request check only and drops `edit` from the body in sf_launcher; switch `EDIT_FIELDS_ON`). Dubbing has no control on web yet (no field), so no dub row.
Stills (static render of the real component with the real CSS, phone 390x844 and desktop 1280x800, scale 1): `docs/media/r363/v2_*.png`.

## 9. R363 iPhone build (2 Dec 2026): all five iPhone slices behind ONE flag `create_settings_v2`

Flag (same name and rule as Android): OFF in release builds, ON in debug builds; hidden developer switch: seven taps on the version row of Settings (announced "Video settings redesign: on/off"; applies the next time Create opens; kept in UserDefaults `vmk.create_settings_v2`). Debug only: `VMK_CREATE_V2=0|1` wins; a UI-test launch (`VMK_DEBUG_RESET`) defaults to OFF so the existing UI tests still see the pills. Code: rules and request fields `VideoMKCore/CreateV2.swift` (`CreateV2Flag`, `V2Caps`, `V2Choice`, `V2Rules`, `V2Layout`), screen `VideoMK/VideoSettingsSheet.swift` (chip and sheet), flag glue `VideoMK/CreateV2App.swift`, Create wiring in `CreateView.swift` (`dockLevelV2`), `AttachDock.swift` (`thumb`), Better dictation and the tap in `SettingsView.swift`. Strings `v2.*` (EN and ES, `scripts/check_strings.py` passes).
Slices: (1) the one Video settings sheet (88 percent detent plus large, grabber, Done, live summary, jump chips, VoiceOver focus on the title); (2) the summary chip replaces the three pills, Characters pill and Options button; (3) tray, suggestions and chip in one column: with the keyboard open the tray is one row of 36 pt thumbnails, the suggestions are one row in the dock (never behind the thumbnails), "N duplicates skipped" is a quiet line for 4 s and is dropped with the keyboard; (4) Look tiles Auto, Real, Sketch, Mix, Cartoon (Experimental), ingredient chips, sketch style swatches with a preview, Characters row under Cartoon, Your recording (sound, Off/Cut out/Person, Video beside the board), Sound (language, Voice chosen for you, Music Auto/Off), Extras, Reset; (5) no credit number anywhere on Create or in the sheet ("uses more credits" for 4K and the cut-out), Better dictation in Settings.
Request fields (all top level, nothing sent until the person changed a default, hidden choices kept but never sent): `ingredients`, `sketch_style`, `music: "off"`, `cutout` (key|person), `layout: "split"` (docs/EDIT_FIELDS_R364.md; constant `EDIT_FIELDS_ON` in `CreateV2.swift` is true). They go in Create, in the review `options` and, for `cutout` and `layout`, in the quote body and `credits_for` so the price token binds to the choice. Not built: dubbing (no request field exists).
