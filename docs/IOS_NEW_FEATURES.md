# iPhone: the web's new features, built natively (4 Dec 2026)

Built by the iOS build agent in one sequential mobile job. SwiftUI, iOS 17+, the app's own component library (`DesignKit`, `SettingsCard`, `SectionLabel`, sheets, the credit card of
R340). Every feature is shown only when the server says it is available; against an older server (absent keys) the app is exactly what it was. Strings: the app ships **English and
Spanish only** (`CFBundleLocalizations: [en, es]`, `docs/I18N.md`); every new key has both, copied from the web's `app-create` / `app-player` EN/ES files. No other language exists in
the iPhone app, so no machine translation was added. iOS-only keys written here (not on the web) are listed at the end; their Spanish was written by the agent in the glossary of
`docs/I18N.md` (no "vídeo", "tú" form).

## Per-feature status

| # | Feature | Status | Where |
|---|---|---|---|
| 1 | Consent wording v2 (R462) | Done, verified: the app sends `version: 2` for photo time and place (`ConsentsRules.wording`); on QA a PUT with version 1 answers 409 `consent_version`, version 2 answers 200 (then withdrawn again). Strings were already in the catalog; unit tests (`ConsentsTests`) pass | `Consents.swift` |
| 2 | Understood lines + "What we did with your request" | Done, verified live on QA | `Understood.swift`, `CreditConfirm.swift` (`UnderstoodBlock`), `VideoDetailView.swift` (`DeliverySection`) |
| 3 | Brand kit: Settings > Brand and "Use my brand" | Done, verified live on QA (GET/PUT, logo upload, preview answer) | `BrandKit.swift`, `BrandSettingsView.swift`, `VideoSettingsSheet.swift`, `CreateOptionsSheet.swift` |
| 4 | Web address ("Use this page") | Done, verified live on QA (a real Wikipedia page: 13,742 words, long-page cost; a real refusal in Spanish) | `WebLink.swift`, `CreateModelDocuments.swift`, `DocViews.swift` (`LinkCard`) |
| 5 | Voice picker, No narration, Pace, Mood and Track with bundled samples | Done, verified on QA capabilities; samples play offline from the bundle | `SoundChoice.swift`, `SoundPickers.swift`, `project.yml` (folder reference to `frontend/public/previews`) |
| 6 | Script mode ("Use your text as written?") | Done, verified live on QA (the question, As written re-reviewed, the line "Your text, as written (33 s)") | `Understood.swift`, `CreditConfirm.swift`, `CreateModel.answerScript` |
| 7 | Make another (shortcut via the draft; reuse in another shape or language) | Done, verified live on QA (the real reuse offer and its lines; Create filled from `GET videos/{id}/draft`). No reuse video was started (spend cap) | `MakeAnother.swift`, `MakeAnotherViews.swift` (`ReuseSheet`), `VideoDetailView.swift`, `LibraryView.fillFromVideo` |
| 8 | Make shorts (peek, find, tick, price, make) | Done, verified live on QA up to the price (the stored offer of a recording-led video: three moments with frames). No short was made (spend cap) | `MakeAnother.swift`, `MakeAnotherViews.swift` (`ShortsSheet`) |

### 2. Understood lines and the delivery record
* The review's `understood` is parsed exactly like the web (`parseUnderstood`): known kinds only, one per code, at most four, at most one offer (with `action` and a change), at most one
  question (exactly its two answers). Lines ride on `ReviewCredits.understood`; an offer whose tap would change nothing is dropped (`Understood.usable`).
* Inside the credit card, between the bar and the buttons: the caption "We understood" (not drawn when the question is the only line), one row per line (16 pt SF Symbol: `checkmark`
  success colour, `slider.horizontal.3`, `info.circle`, `sparkles` primary), the offer's **Use** as a 44 pt text button (under the line at accessibility sizes). Countdown 5 s + 1 per line
  (screen readers keep their 10 s minimum). One polite announcement with the lines. No lines: the card is the card of before.
* **Use**: the platform and shape change (length and quality stay), the request is reviewed again, the card comes back with the new number. Never starts a video.
* Video screen: under the actions, "What we did with your request": made as asked = one calm row with a green check, closed; adapted = open by itself, changed rows first, each with its
  reason (`DeliveryView.parse`, at most eight rows). No `delivery`: nothing drawn.

### 3. Brand kit
* Settings > Brand (only with `capabilities.brand`): a pushed page with the system navigation bar (back and swipe). Colour: the system `ColorPicker` (no opacity) and a hex field
  with its own error line; font: five single-choice rows, each drawn in a phone stand-in of the face (serif, mono, Bradley Hand); logo: Photos or Files (PNG/JPEG/SVG, checked by content,
  2 MB, a photo is sent as PNG at most 1024 px); closing card switch and line with a characters-left counter; corner logo only where the plan has it (disabled without a logo); the
  three-background preview after saving with the "adjusted" sentence; Save in a bottom bar (disabled until something changed); Remove brand with the system confirmation dialog.
* Create: "Use my brand" in Extras of the Video settings sheet and of the older Options sheet, only when `brand.exists`; `brand: false` is sent only when off; counts in "N changed".

### 4. Web address
* Only with `capabilities.web_address`, never next to a presentation. A paste that is exactly one public http(s) address (no spaces, no credentials, no port, a dotted host that is not an
  IP or a local name) is taken out of the box and read by the server (`POST decks {format: web}`); typing never triggers it, a sentence with a link stays text.
* Card states: reading (site + a linear progress), ready ("Use this page", title, "site · N words", the long-page cost, the retelling hint), refused (the site, the plain sentence,
  "Nothing was charged.", Try again only where it helps). One remove button (44 pt). The page is the one reference document (`documents` + `web_address` in the quote, the review and
  Create); a page and an attached text replace each other; Create waits while the page is read.

### 5. Voice, No narration, Pace, Mood, Track
* Rows open in place in the Sound section (`DisclosureRow`): Voice lists "Chosen for you", the voices of the narration language (else the app language) each with a sample button,
  then "No narration" with its note; a language with fewer than two voices keeps the old line (Finnish). Pace is the system segmented control, hidden with No narration. Mood (only while
  Music is Auto): wrapping chips, then Track with "Chosen for you" and the tracks of the mood, each with a sample.
* Samples: the app bundles `frontend/public/previews` as a folder reference (3.8 MB, the same files as the web, no copy in the repo, never fetched). One `AVAudioPlayer` for the sheet,
  `.ambient` (respects the silent switch); a new sample stops the old one, the same button stops it, closing a row or the sheet or leaving the app stops it; a missing file has no button.
* Sent only when chosen and offered: `voice`, `music_mood` (+ `music_track`), `pace`; also in the review's `options` so "your setting" lines are right. Counts in "N changed"; Reset clears them.

### 6. Script mode
* An `ask` line makes the card wait: no bar, no Pause, no Start now, the line "Choose an answer to continue"; the answers full width, **As written** filled first, then "Make a video
  about it" outlined, then Cancel as a quiet text button. As written: `script_mode: as_written` and the review runs again (the price follows the text). Make a video about it: the
  question goes and the countdown starts with the full time, no new review. Leaving the app never answers it. A changed text forgets the answer. `script_mode` travels in the review's
  `options` and `credits_for`, the quote and Create. A Create 400 `script_too_long` shows the server's sentence like any other refusal (nothing charged).

### 7. Make another
* **Shortcut**: every chip opens Create filled from the finished video's whole request (`GET videos/{id}/draft`): words, My media items that still exist, shape, platform, length,
  resolution, captions, colours, look and cast, ingredients, sketch style, music off, motion, voice (dropped when the language changes), mood, track, pace; the chip's change on top; one
  calm line "Filled in from your video" (or how many items are gone). Nothing is charged until Create.
* **Reuse** (`POST videos/quote {reuse_of}` once per screen): with the offer, quiet lines under the chips ("Vertical: same pictures and script · 1 credit") and the shape / language chips
  open a sheet: title, what stays, the choices as pills (a touch pauses the countdown; "N more languages"), the countdown card, "Make a new version in Create instead". 409
  `price_changed` shows the new number; 402 the short card; gone/error a plain line. Start opens the new video. A tall video gets "Landscape version". Without the offer: no lines, no greying.

### 8. Make shorts
* `POST videos/quote {shorts_of, peek: true}` once per screen (no model call). Offered: a first chip "Make shorts" and "Make it a Short" of a wide video is hidden. The sheet: finding
  (spinner and skeleton, "Nothing is used yet"), the moments (a frame of the finished video at `preview_t`, whole over its own blur, the length on it, title, why, "0:27 · from 0:08 · 1
  credit", a check circle), Captions and Title-at-the-start switches, a bottom bar "Make 2 shorts · 2 credits" with the price note, then the countdown card, then "Making 2 shorts" with
  "Open Videos". None, error (Try again), gone and partial states. Clips are always the server's ids; the app never sends times.

## Tests and evidence
* Baseline before any change: `swift test` 1106 Swift Testing tests (167 suites) + 37 XCTest, all passed (after adding the templates catalog to the sparse checkout).
* After: **1138 tests in 174 suites + 37 XCTest, all passed**, recorded as `ios-core-unit` by `ios-build-agent`. New suites: `UnderstoodLinesTests`, `DeliveryRecordTests` (the real
  server fixture `understood_fixture.json`), `BrandKitTests`, `WebLinkTests`, `SoundChoiceTests` (incl. every listed sample is a bundled file), `ScriptModeTests`, `MakeAnotherTests`;
  fixtures `capabilities_qa_2026_12_04_{en,es}.json` (the real QA answer, trimmed).
* UI tests: `VideoMKCreateV2UITests` (fake backend) run after the change, recorded as `ios-ui-createv2-fake` (result in the ledger).
* Gates: `check_strings.py` ok (2 entries added to its ALLOW_SAME list: "Logo" and "Vertical 9:16", identical in Spanish), `check_literals.py` ok, `check_brand.py` ok; `check_fonts.py`
  reports 2 fixed font sizes in `DictationPanelView.swift` that are on main before this change.
* Simulator (iPhone 17 Pro, iOS 26), signed in on QA with the deploy agents' test account: screenshots in `test-evidence/artifacts/2026/12/` (record `ios-new-features-simulator`),
  light and dark, normal and accessibility-extra-large text, English and Spanish.

## How to test
* Unit: `VMK_FORCE_LANG=en swift test --package-path mobile/ios/Packages/VideoMKCore` (needs `backend/lambdas/common/data/templates_catalog.json` and `frontend/public/previews` in the checkout).
* Debug launch environment (Debug builds only) used for the screenshots: `VMK_DEBUG_CREATE=settings[:sound|extras]` (opens the Video settings sheet), `VMK_DEBUG_OPEN_ROW=voice,mood`,
  `VMK_DEBUG_SOUND=voice:mood:track:pace`, `VMK_DEBUG_BRAND_OFF=1`, `VMK_DEBUG_TEXT=...` (the request), `VMK_DEBUG_AUTOCREATE=hold` (taps Create; the countdown is frozen, nothing starts;
  `go` lets it run), `VMK_DEBUG_ANSWER=as_written|about`, `VMK_DEBUG_USE_OFFER=1`, `VMK_DEBUG_LINK_URL=https://...` (as if pasted) with `VMK_DEBUG_LINK=ready|long|slow|<web_code>` for no
  network, `VMK_DEBUG_SHEET=brand|photometa`, `VMK_DEBUG_OPEN=<video id>` with `VMK_DEBUG_OPEN_SHEET=shape|language|shorts`, `VMK_DEBUG_REMIX=<chip id>`, `VMK_DEBUG_REUSE=1`,
  `VMK_DEBUG_SHORTS=1|none|error`, `VMK_DEBUG_DELIVERY=adapted`.

## Critique (looked at every screenshot)
* Good: every new piece uses the existing language of the app: the credit card keeps its shape and simply gains quiet lines; the pickers open in place like the web, with a radio mark
  (never colour alone) and round sample buttons; the brand page is a plain native settings page (system navigation bar, ColorPicker, confirmation dialog); the link card is the twin of
  the document card; reuse and shorts end in the same countdown card as Create, so a price is always confirmed the same way. Dark mode, Spanish and the largest text read naturally.
* Fixed while looking: the shorts frames were cropped (now the whole frame over its own blur, as the short will look); the refused link put the long sentence in the bold title (now the site
  is the title and the sentence wraps under it); the brand Save stayed disabled for a new brand (wrong default of the form check); the Settings row said "Set up" for a saved brand when
  Settings opened before the options had loaded (the row now loads the brand itself); the screenshot hook for the sound choice misread empty fields.
* Still not perfect: the brand preview tiles and the track list sit below the first screen and were checked in code, not in a screenshot; the photo time-and-place sheet (wording 2) was
  not captured (the test account had already been asked on this simulator), its text and version are checked by unit tests and the server answer; a Create refusal `deck_missing` for an
  expired page shows the server's sentence on the form instead of turning the card into "Read it again"; the share extension has no text path (the app has no share extension); the
  "Make shorts" frames need the finished video's URL (a short with `preview_t: null` shows a neutral tile).

## Known gaps
* No reuse video and no short were started on QA (the spend cap): the start calls are unit-tested against the contract and their answers' parsing is tested; the lead's QA run of
  `docs/MAKE_ANOTHER.md` section 9 / `docs/CLIP_SHORTS.md` section 9 covers the server side.
* The server's `GET videos/{id}` does not return `edit_route`, so `PlaybackInfo.recordingLed` is always false; "Make shorts" relies on the peek alone (as the web does).
* Track titles and server labels come in English or Spanish only (server open point).

## iOS-only strings (Spanish written here)
`common.expanded` / `common.collapsed`, `common.loading`, `settings.brand.logo_add|logo_replace|logo_remove|logo_photos|logo_files|logo_type|logo_big|unavailable`,
`deck.link.words|pages` (plural parts of the web's ICU string), `deck.link.nothing_charged`, `deck.link.err.auth|network`, `cx2.sound.none`.

## Release build
**TestFlight build 66 is the next number** (App Store Connect API, 4 Dec 09:20Z: the latest is 65, VALID, uploaded 3 Dec). The lead allowed the upload, but this session's permission
check refused to run the upload script, so nothing was archived or uploaded. It is waiting for a session that may run the upload. It is the QA-pointing internal-tester build (Beta) and also
brings the consent wording version 2 to testers. R485 (BackdropPicker.swift, Backdrop.swift) is already in the target and compiles unchanged (BackdropTests pass). The TestFlight command (QA backend, Beta configuration) from an up-to-date full checkout of main (the archive needs `frontend/public/previews`):
`mobile/ios/scripts/testflight.sh` (or `--local` for a signed .ipa only). The build number is managed by App Store Connect at upload (`manageAppVersionAndBuildNumber`), so the next
number is assigned there; `CURRENT_PROJECT_VERSION` in `project.yml` is 1 and `MARKETING_VERSION` 0.1.0.

## TestFlight build 68 (4 Dec 2026)
Uploaded at 18:36Z with `mobile/ios/scripts/testflight.sh` (Beta, QA backend, email sign-in only, as 66/67) from `1ba28be7`; App Store Connect assigns the number (expected 68) and
processes it. New: Korean and Japanese in Settings > Language (`AppLanguage`/`LanguageChoice`, `CFBundleLocalizations`, dictation `ko-KR`/`ja-JP`, month labels, sign-in
`lang`), and Dynamic motion greyed with the reason under reduced motion (R530 patch). Not yet checked on a simulator in ko/ja (docs/I18N_KO_JA_MOBILE_NOTES.md).
