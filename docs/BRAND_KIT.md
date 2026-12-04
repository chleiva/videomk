# Brand kit, light version (R474, delivery plan W1.1, owner priority, 3 Dec 2026)

A creator saves a brand once: one colour, a font from a short list, a logo, and a closing card with the logo and one line. Every new video uses it unless the creator
switches it off for that video. Spend to build: USD 0 (no model, speech, render-service or other paid call; local rendering only). No new AWS resource.

Status: backend, engine and web app are built and tested. Not deployed. iOS and Android: change notes in section 11 (no mobile build was run).

## 1. What a video takes from the brand

| From the brand | In the video | Rule |
|---|---|---|
| Colour | The theme's accent (rules under titles, discs, dates, progress lines), the colour of titles and headings, and a tint of it as the second accent (the word being spoken in the captions, the second colour of charts) | Never used as given without a check: section 5 |
| Font | The bold weight of the render: titles, big numbers, dates, the closing card | Body text, headings in semibold and the captions stay Inter: section 6 |
| Logo + line | A closing card, 2.4 s, after the content | Section 7 |
| Logo in the corner (optional) | The logo as a small mark for the whole video | Only for an account with the right to its own logo as the watermark (Max); it IS that watermark: section 8 |

Not changed by the brand: backgrounds, body text colour, the caption chip and its ink, sketchboard drawings, cartoon scenes, the cover artwork, a recording-led video's
picture (the creator's own recording keeps its picture; it takes the closing card only).

## 2. Data model and storage

One object per account, in the private assets bucket, beside the watermark settings:

```
watermark/<user>/brand.json   {"colour": "#rrggbb", "font": "inter|playfair|stix|mono|hand", "closing_card": true|false, "line": "<= 60 characters", "corner_logo": true|false}
watermark/<user>/logo.png     the account's ONE logo (re-encoded PNG, at most 1024 px)
```

- **No duplicate storage.** The brand kit and a custom-logo watermark (docs/WATERMARK.md) read the same `logo.png`. Uploading a logo from either place replaces that one file.
  Per video the logo is copied once to `generation/v2/<video>/assets/watermark.png` (the same path the custom watermark uses), so an edit or a re-render draws the logo as
  it was when the video was made; if the custom watermark already copied it, the brand reuses that copy.
- **Why this place.** The prefix `watermark/<user>/` already has: private bucket with default encryption, no public access, per-user paths checked against a plain-id
  pattern, the account-deletion sweep, and read rights on the launcher and the plan step. The stack sits at the 500-resource limit; this adds none.
- Removing the watermark settings (`DELETE /watermark`, no query) also removes the logo, as it always did; the closing card then shows the line alone.
- The profile is validated on the way in (the API) and again on the way out (`brand_store.get_profile`: a stored file is data, never trusted).
- The brand is copied into the plan of each video (`plan["brand"]`: colour, font, closing card, line, the logo's key and hash), so a later change of the brand never changes a
  finished video or its edits.

## 3. API

The stack has no room for new routes, so the brand kit is served on the watermark's routes with the query `kit=brand` (same function, Cognito, caller = path user):

| Call | What |
|---|---|
| `GET /users/{user}/watermark?kit=brand` | `{brand: {exists, colour, font, closing_card, line, corner_logo, has_logo, logo_url (a 5 minute link to the person's own logo), preview: {midnight\|paper\|sunrise: {background, accent, title, adjusted}}}, capabilities: {...}}`. Before anything is saved: `{exists: false, has_logo}` |
| `PUT /users/{user}/watermark?kit=brand` | Save. Body: `{colour (required), font, closing_card, line, corner_logo}`. Unknown fields are refused. Answers like GET |
| `DELETE /users/{user}/watermark?kit=brand` | Remove the brand, and the logo unless the saved watermark is the person's own logo (it needs the same file). The watermark settings are never touched |
| `PUT /users/{user}/watermark/logo?kit=brand` | `{"data": "<base64>"}`. Every plan. 20 uploads a day (shared counter `wmlogo:`) |
| `DELETE /users/{user}/watermark/logo?kit=brand` | Remove the logo (a saved "own logo" watermark falls back to the VideoMK mark, as without the query) |
| `GET /users/{user}/capabilities` | adds `brand: {exists, default_on, fonts: [{id, label, kind}], default_font, line_max, closing_card_seconds, credits: 0, logo: {max_bytes, max_px, types}, corner_logo: {available, requires_plan}, note}` |
| `POST /users/{user}/videos/generate` | optional `brand: true\|false`. Absent or true: the saved brand applies when there is one. `false`: this video is made without it. Anything else: 400. The brand itself is never sent with a request |

Without the query the watermark routes answer exactly as before. Errors: `{message (English or Spanish), code}`; codes `brand_colour`, `brand_font`, `brand_line`,
`brand_corner_plan` (403), `invalid`, and the logo codes of the watermark (`logo_too_big`, `logo_type`, `logo_svg`, `logo_px`, `logo_empty`, `rate_limited`).
Feature switch: `-c brandKit=0` (routes answer 404 for the brand, the launcher and capabilities ignore it).

The switch is in the Creative Brief as the field `brand` (source `form`, never read from words), and the delivery record says what the video got: "Your brand: colour, font
and closing card", or status `adapted` with reason `brand_contrast` when the colour had to be moved to stay readable.

## 4. Limits and security

| Thing | Limit or rule |
|---|---|
| Colour | Hex only (`#RGB` or `#RRGGBB`); stored lower case. No names, no functions, nothing that could carry markup |
| Font | One of the five ids. A string that is not in the list is refused (no path can be formed from it: the id is looked up, never joined) |
| Line | At most 60 characters, one line. Control and format characters (also the invisible direction overrides) are removed. It is drawn as text by the renderer, never interpreted |
| Settings body | At most 4 KB |
| Logo type | Decided from the content (PNG, JPEG, SVG magic bytes), never from the name or the declared type |
| Logo size | At most 2 MB (3 MB request body cap), at most 2000 px per side; the decoder's pixel limit is set before decoding (no decompression bomb) |
| Logo cleaning | Decoded and re-encoded to a fresh PNG (no EXIF, text chunks or profiles), empty margins trimmed, scaled to at most 1024 px |
| SVG | Refused if it has a DOCTYPE or entity, script, foreignObject, iframe, `@import`, `javascript:`, or any reference that is not `#id` or an embedded PNG/JPEG. An accepted SVG is drawn once and only the PNG is kept |
| Malware | There is no antivirus scan in the stack. The control is the one My media and the watermark use: only decodable images are accepted and only our re-encoded copy is stored or served |
| Access | Caller = path user = verified Cognito `sub`. One person cannot read, change or remove another's brand or logo. The logo is never public: a 5 minute signed link to its owner only |
| Rate | 20 logo uploads a day per account |
| Logs | Never the image, the settings or the line |
| Create request | Can only switch the brand (`true`/`false`). A brand object in the request is a 400: nothing a client sends is drawn without having been saved and validated |

This reuses the logo path of `common/watermark_store.py` (`normalise_logo`, `put_logo`), which is the checked upload path for a person's single image. My media
(`library_api`, `uploads_api`) handles photographs for a library (hashes for duplicates, EXIF consent, thumbnails): none of that applies to one logo.

## 5. The contrast rule (every brand colour goes through it)

`engine/brand_spec.py` (`fit`, `theme_colours`), checked again in `engine/brand.py` with the functions and targets of the text-contrast guard (`engine/text_contrast.py`:
4.5:1 small text, 3:1 large text and graphics).

1. For each use the contrast is computed against every ground it can sit on: the top and the bottom of the theme's background, and a card lying on each.
2. If it reaches the target, the colour is used exactly as given.
3. If not, the hue and saturation are kept and only the lightness moves, by the smallest step that reaches the target (lighter and darker are both tried; the nearer wins).
4. If no lightness works, the theme's own colour is used.
5. Each adjustment is noted (`timeline["brand"]["notes"]`: what, from, to, reason) and reaches the delivery record as `brand_contrast`.

| Use | Target | Falls back to |
|---|---|---|
| Accent (lines, discs, dates in bold) | 3:1 | the theme's accent |
| Titles and headings | 4.5:1 | the theme's text colour |
| Second accent (a tint towards the text colour) | 3:1 against the grounds and the caption chip | the theme's second accent (no note: it is never the brand colour itself) |
| Numeral or tick on an accent disc | white if it reads at 3:1 on the accent, else the better of white and dark ink | |

Examples: yellow `#ffdd00` on the dark theme is used as given, with dark numerals on yellow discs; on the paper theme it becomes `#968200` (accent) and `#756600` (titles).
Black on the dark theme becomes mid grey. A brand colour equal to the background becomes a lighter tone of the same hue. The Settings screen shows the three results after
saving (`preview`) and says so when a colour was adjusted.

## 6. Fonts

Five faces, all already shipped with the renderer; nothing was downloaded:

| Id | Face | File | Licence (file in the repo) |
|---|---|---|---|
| `inter` (default) | Inter | `engine/assets/fonts/Inter-*.ttf` | OFL 1.1 (`Inter-OFL-LICENSE.txt`) |
| `playfair` | Playfair Display Bold | `engine/assets/fonts/PlayfairDisplay_700Bold.ttf` | OFL 1.1 (`PlayfairDisplay-OFL-LICENSE.txt`) |
| `stix` | STIX General Bold | `engine/assets/fonts/STIXGeneralBol.ttf` | STIX Font License (`STIX-LICENSE.txt`) |
| `mono` | DejaVu Sans Mono Bold | `engine/assets/fonts/DejaVuSansMono-Bold.ttf` | Bitstream Vera / DejaVu (`DejaVu-LICENSE.txt`) |
| `hand` | Patrick Hand | `engine/assets/whiteboard/PatrickHand-Regular.ttf` | OFL 1.1 (`OFL-PatrickHand.txt`) |

- The brand face replaces the **bold** weight only. The captions (semibold and regular) can carry any word the narration says and stay in the one face whose reading is
  tested. Layout is safe because every scene measures text with the face it draws with.
- **Scripts.** The nine narration languages (en es fr de it pt nl pl fi) are all Latin. A test checks every letter of each language, upper and lower case, digits and
  punctuation against each font file. One exception is recorded: the capital sharp s (ẞ) is not required.
- **Fallback.** When the timeline is built, every string the video draws (title, scene texts, narration words) is checked against the face. If one character is missing
  (for example the subscript in CO₂, an arrow, or a script outside Latin), the whole video is drawn in Inter and a note says which characters were missing. One face per
  video, never one letter from another face.
- **Korean and Japanese (4 Dec 2026, knob `narration_cjk_on`).** These videos are drawn in Noto Sans KR or JP (OFL 1.1, `engine/assets/fonts/NotoSans{KR,JP}-*.ttf`,
  with their licence files) instead of Inter. A brand face that lacks a glyph the video's words need falls back to that Noto face, and the note says `to: noto_ko` or `noto_ja`.
  The Noto files are subsets, so a character outside them (a kanji outside JIS X 0208) is drawn as the face's empty box, never failing the render, and listed in the
  timeline's `font_note` (`brand.script_face_note`). Playfair titles and the code and maths scenes use the Noto face for CJK strings.
- A warm render function never keeps the last video's face or colours: every render sets or clears them, and a test proves an unbranded frame is byte-identical before and
  after a branded render.

## 7. The closing card, and how its seconds are counted

- Logo (own colours, never tinted, never stretched or cropped; on a soft plate only when it would vanish on the background), then the line in the title colour, centred in
  the content box of the shape without captions, which is inside every platform's safe zone. Eases in, ends on the fade to black. No sound.
- It is the **same appended 2.4 s card** as "Made with VideoMK" (docs/WATERMARK_DECOUPLED_2026-11-28.md). When the account's watermark has that card too (Free), the two
  are ONE card: the creator's logo and line, with "Made with VideoMK" small underneath. A video is never more than 2.4 s longer than its content.
- **Seconds and credits.** The card is appended by the final stage after the content. It is not in the timeline, the length fit, the audio, the segment cache keys, the
  length asked or the price. A 30 s video is 30 s of content plus the 2.4 s card, and costs what a 30 s video costs. Cost to us: one 2.4 s encode in the finalize step
  (the same work the Free card already does). With no watermark the content is stream-copied, not encoded again.
- A card needs something to show: with no logo and no line there is no card. A logo that cannot be read: the line alone. Nothing here can fail a video.
- Segment cache: a branded scene has its own hash (colour, font, version). Changing only the line, the logo or the card switch re-renders no scene. Unbranded videos keep
  their hashes byte for byte.

## 8. Plans, price, watermark

- **Brand kit: every plan, 0 credits.** No new paid path (no model, no speech, no render seconds in the content), so R358 asks for no price and no margin line. Recorded
  as the decision for R474; free to change before launch.
- **Free keeps the VideoMK name.** The lockup stays in the corner for the whole video and the closing card carries "Made with VideoMK". The brand's colours, font, logo and
  line are added to that, never instead of it.
- **Logo in the corner = the custom-logo watermark (Max).** Not a second mark. It is set only when the brand asks for it, the account has that right, a logo is stored,
  the request did not choose a watermark, and the video would otherwise carry no mark. So it can never sit beside the VideoMK mark, and its place is the watermark's own
  safe-zone rule (clear of the captions, the credit line and the platform buttons). Saving `corner_logo: true` without the right answers 403 `brand_corner_plan`.
- Removing watermarks stays a paid right exactly as before.

## 9. GDPR and retention

- **What is stored:** a colour, a font id, a line of text the creator typed, two switches, and their logo. The line and the logo can be personal data (a name, a face
  used as a logo). Purpose: making the creator's own videos. Basis: the contract (the service they asked for). No profiling, nothing shared, no new processor.
- **Retention:** until the creator removes the brand (Settings, or `DELETE ...?kit=brand`: the profile and the logo are deleted at once) or deletes the account (the whole
  `watermark/<user>/` prefix and the upload counter are deleted by the existing deletion worker). The copy inside a video (`generation/v2/<video>/assets/watermark.png`,
  and the card in the delivered file) lives and dies with that video, like every other asset of it.
- **Access and portability:** the saved settings are in "Download my data" (`brand` in the export); the logo is shown in Settings.
- **Add to the records:** one line in docs/gdpr (retention schedule and the processing register) for "brand settings and logo". Not done here: owner or lead decision
  on the wording.

## 10. Web app (design rationale)

Rules followed: docs/CREATE_UX_R362.md (essentials on the screen, one sheet, defaults do the work, show only what applies), docs/BRAND.md (one primary action per screen,
tokens only), the existing Settings and Video settings components.

- **Settings > Brand** is one row in its own group. Closed, it shows the saved colour dot and font, or "Set up". It opens in place (no sheet on a sheet, no dialog):
  colour (native picker plus a hex field), font chips, logo, closing card switch and line with a live count, the corner logo only where the plan has it, and a small
  preview of the three backgrounds after saving. Nothing is sent until Save. Remove asks once, inline.
- **Create** gains exactly one row: "Use my brand" in Extras of the Video settings sheet (and of the older Options sheet). It is shown only for an account that saved a
  brand, on by default, and counts in "N changed" when off. The Create screen itself is unchanged.
- Reused: `sgroup`/`srow` rows, `chip` radio group, `switch`, `field`, `Button` (tonal, line, danger), the sheet's own `Switch`. New CSS is one block (`.bk-*`) built
  from tokens; the only literal colours on screen are the creator's own.
- States: absent (server without the feature: no row, no gap), empty, saved, saving (controls locked, `aria-busy`), error (toast with the server's sentence; an invalid
  hex is said under the field and blocks Save), removed.
- Accessibility: every control is labelled; the row is a disclosure (`aria-expanded`, `aria-controls`); fonts are a radio group; switches are `role="switch"`;
  targets are 44 px; text follows the type tokens (large text wraps, nothing is truncated); dark and light from the same tokens; the only motion is the chevron turn,
  off under reduced motion; everything works from the keyboard.
- Strings: English and Spanish (the web app's two languages), no text in code.
- Stills (before and after, phone and desktop, light and dark): attached to the test evidence record `brand-kit-web-stills`.

## 11. iOS and Android: change notes for one sequential mobile build

Not built or run here (16 GB Mac). Both apps mirror the web. Nothing breaks if they ship later: without the row a saved brand simply applies to every new video.

**Create (small, mirrors the "Start with the best moment" toggle):**
- Read `capabilities.brand` (`exists`, `default_on`). Show the row only when `exists` is true.
- Add `brand: Bool = true` to the create form/options (iOS `VideoMKCore/CreateModels.swift` next to `coldOpen`; Android `core/CreateModels.kt`).
- Send `"brand": false` only when the row is off (iOS request builder next to `cold_open`; Android `core/GenerateBody.kt`). Never send `true`, never send a brand object.
- Row in Extras, after "Start with the best moment": iOS `CreateOptionsSheet.swift` and the v2 settings sheet in `CreateV2App.swift` (a `Toggle` with label and footnote,
  `accessibilityIdentifier("brandToggle")`); Android `ui/VideoSettingsSheet.kt` and `ui/OptionsSheet.kt` (the same switch row as cold open, `testTag("brandRow")`).
- Count it in "N changed" when off (iOS `V2Rules.changedCount`, Android `core/CreateSettingsV2.kt`).
- Strings: `create.brand_title` "Use my brand" / "Usar mi marca"; `create.brand_hint` "Your colour, font and closing card. Change them in Settings." / "Tu color, tu
  tipografía y tu cierre. Cámbialos en Ajustes."

**Settings > Brand (a new screen pushed from one Settings row; not small):**
- Row "Brand" in Settings (Android `ui/SettingsScreen.kt`; iOS the Settings list), value = colour dot + font name, or "Set up".
- Screen (pushed, not a sheet): colour (`ColorPicker` on iOS with `supportsOpacity: false`; on Android a hex field with a swatch and a small palette), font (five
  single-choice rows or chips from `capabilities.fonts`), logo (system photo/file picker limited to PNG, JPEG, SVG; send base64 to `PUT .../watermark/logo?kit=brand`; show
  `logo_url`), closing card switch, line field (limit `line_max`, counter), corner logo switch only when `corner_logo.available`, preview tiles from `brand.preview` with
  the "adjusted" sentence, Save, Remove brand (confirmation dialog of the platform).
- Calls and codes: section 3. Strings: copy `settings.brand.*` from `frontend/src/i18n/app-player.{en,es}.json`.
- Tests to add with the build: request body (absent / false), row visibility from capabilities, the parser of the GET answer.

## 12. Tests (all deterministic, USD 0)

- `backend/tests/test_brand_kit.py`: profile rules (strict and lenient); the numbers equal the guard's; 24 nasty colours x 5 themes (accent, title, second accent and the
  numeral ink, measured with the guard's functions; every adjustment noted and only adjustments); rendered pixels carry the readable title colour and the accent
  (3 themes x 5 colours); unbranded frame byte-identical around a branded render; fonts (files, licences, every letter of the nine languages, the fallback, bold only);
  timeline and chunk hashes; the closing card's layout in 4 shapes x 5 logo shapes x 3 lines; stills of the card from the real renderer; the plate rule; one card and
  2.4 s; the final stage appending the card to untouched content (real ffmpeg, 720p, 2 s); API with moto (every field, junk bodies, sign-in, other users, the shared
  routes, logo accept and 17 refusals, limits, rate limit, removal rules, the corner right, locale, stored-file distrust); the launcher's switch; the plan step's logo
  copy; capabilities; data export; deletion; the brief and the delivery record; the stack gains no resource.
- `frontend/src/lib/brandKit.test.ts`, `brandKitUi.test.tsx`: parsing, validation, the request body, "N changed", strings in both languages, the Settings row and
  editor in every state, the Create row (and that the sheet is unchanged without a brand).
- Existing suites kept green: watermark (4 files), calm golden pins (r341, r424, r432, watermark r408), creative brief, delivery record, the web suite.

## 13. To do after this

1. Deploy to QA (backend and web). No migration; `-c brandKit=0` switches it off.
2. One real QA video with a saved brand (logo, yellow or another light colour, Playfair) to see it on a finished file: expected under USD 0.30, inside the USD 1.00 cap.
   Not made here: it needs the deploy first.
3. The mobile build (section 11), sequentially.
4. GDPR register line (section 9).

## 14. Open points

- A second brand colour, an intro card, and a brand per workspace are not in the light version.
- The cover artwork and the share poster do not take the brand yet.
- Sketchboard and cartoon scenes keep their own inks; only the cards, titles and lists between them take the brand colour.
- The font fallback is decided when the timeline is built, after the delivery record is written; it is in the timeline's notes and not yet in the record shown to the creator.
- The delivery record names the source of the brand as `form`; the design (docs/AI_FLOW_REDESIGN.md 4.9) foresees a source `brand` between template and inferred. Adding
  it changes the precedence table of the brief, which belongs to the AI flow work.
- STIX ships in the copy converted by matplotlib; its licence file is in the repo. If legal prefers only OFL faces, drop `stix` (one line in `brand_spec.FONTS`).
