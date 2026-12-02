# One attach control (R371)

Owner requirement (2 Dec 2026, repeated): a presentation is uploaded from the standard attach button's file picker, together with photos and videos. No separate or hidden "Presentation" option on any platform.

## Web (done in this branch, flag-independent: Create v2 on and off)

- One control: the attach button (accessible name "Add photos, videos or a presentation" / "Agregar fotos, videos o una presentación"), menu entries "From your computer: photos, videos, presentations" and "From VideoMK". The "Presentation to video" menu entry (v2) and the Options button (v1) are gone, with the hidden second `<input>`.
- ONE hidden `<input type="file" multiple>` with `accept = image/*,video/*` + `.pptx`, the PowerPoint MIME type, and `.pdf`, `application/pdf` (exactly the formats the server lists in `capabilities.deck.formats`; `decks_api` accepts only `pptx` and `pdf`, so `.ppt/.key` are NOT in `accept`; if one is dropped or picked via "All files" it is routed to the deck flow and gets the existing calm "export it first" line).
- Routing is by type in `frontend/src/lib/attachRoute.ts` (`isDeckFile`, `routeFiles`, `planFiles`, `attachAccept`); `Composer.addFiles` is the one door for picker, drop (anywhere on the page) and paste.
- Outcomes (never silent): presentation alone -> deck flow ("Your presentation is ready" card, Choose a different file / Remove unchanged); second presentation replaces the first with the note "Replaced your presentation with X."; presentation together with photos or videos -> one line "A presentation is its own video. You picked it together with photos or videos: which should we use?" with buttons "Use the presentation" / "Use the photos and videos"; presentation while media is already attached -> "Remove your photos and videos first, or add the presentation on its own."; photos dropped while a presentation is in place -> "A presentation is its own video, so photos and videos were not added."
- Screen reader: polite live region announces "Presentation X recognised. It becomes its own video."
- Server without `capabilities.deck`: nothing changes (everything is media).
- Strings: `deck.one_*` and updated `cx.attach.a11y`, `cx.menu.computer(_photos)` in `app-create.{en,es}.json`. `deck.add_title` stays only as the aria-label of the DeckPicker section (not in any menu).

## Mobile audit (not implemented: needs a new sheet, confirmation flows and device tests; not small or safe)

### Android
- Separate entry lives in: `mobile/android/app/src/main/kotlin/com/videomk/app/ui/OptionsSheet.kt` (row `addDeck`, string `photo_menu_presentation` "Presentation to video"), `ui/VideoSettingsSheet.kt` (`ExtrasSection`, same `addDeck` row, v2), wired in `ui/CreateScreen.kt` lines about 224-230 (`docPicker = OpenDocument()`, `launchDeckPicker()`, `addDeck()` replaces photos with the note `deck_replaced_photos`) and passed as `onPresentation` at lines about 707-708. The attach menu itself (`AddPhotosSheet.kt`, `PickMultipleVisualMedia`) has no presentation entry. Strings: `values{,-es}/strings_pass2.xml` (`photo_menu_presentation`, `_hint`), `strings_deck.xml`.
- Pickers: the photo picker (`PickMultipleVisualMedia`) can only return images and videos, never a pptx/pdf. The Storage Access Framework picker can: `ActivityResultContracts.OpenMultipleDocuments()` with `arrayOf("image/*","video/*","application/vnd.openxmlformats-officedocument.presentationml.presentation","application/pdf")` (the deck MIME list already exists as `caps.deck.mimeTypes`, `core/Deck.kt`). `MediaScreen.kt` already uses `OpenMultipleDocuments` (line 149).

### iPhone
- Separate entry lives in: `mobile/ios/VideoMK/CreateOptionsSheet.swift` (`onPresentation` button, id `deckButton`), triggered from `CreateView.swift` (`pendingPresentation`, `startDeckPick()` about line 505, `.fileImporter(... allowedContentTypes: deckContentTypes(...))` about line 226, replace alerts `deck.replace_photos.*` / `deck.replace_deck.*`). The attach menu (`photoMenuItems`, `AttachMenu.items`: `.fromPhone`, `.fromVideoMK`) has no presentation entry. `deckContentTypes` is in `DeckViews.swift`.
- Pickers: `PhotosPicker` only reads the photo library (images, videos), it cannot pick pptx or pdf. `.fileImporter` (UIDocumentPicker) CAN pick pptx, pdf, images and videos from Files/iCloud. A unified route therefore needs a "Files" entry; one picker cannot do both.

### Spec for the phone agents: unified attach
1. Remove the "Presentation to video" row from Options / Settings sheet (Android `OptionsSheet`, `VideoSettingsSheet.ExtrasSection`; iOS `CreateOptionsSheet`), plus `onPresentation` parameters and strings `photo_menu_presentation*`.
2. Attach button accessible name: "Add photos, videos or a presentation" (ES "Agregar fotos, videos o una presentación"). Menu / sheet with these rows: "Photos and videos" (existing photo picker), "Files, including presentations" (document picker accepting image/*, video/*, pptx, pdf, limited to `caps.deck` formats; hidden when neither deck nor files are on offer), "From VideoMK" (library). Android: `OpenMultipleDocuments`; iOS: `.fileImporter(allowedContentTypes: [.image, .movie] + deckContentTypes(caps), allowsMultipleSelection: true)`.
3. Route each picked file by type (extension first, MIME when no extension), same rules as `attachRoute.ts`: images/videos to the existing media intake; a presentation to the deck flow.
4. Mixed selection (presentation plus photos/videos): one short line with two choices, "Use the presentation" / "Use the photos and videos" (strings `deck.one_mixed`, `deck.one_use_deck`, `deck.one_use_media` from the web catalog). Presentation while media is attached, or media while a presentation is attached: keep today's replace behaviour (Android note `deck_replaced_photos`; iOS alerts), but say it plainly. A second presentation replaces the first with the note "Replaced your presentation with X."
5. Announce "Presentation X recognised" (TalkBack `announceForAccessibility` / `UIAccessibility.post(.announcement)`).
6. Deck card text and credits unchanged. Tests: keep `DeckTest`, `CreateAttachTest`, `AttachRule`; add pure routing tests mirroring `attachRoute.test.ts`, and update UI tests that tap `addDeck` / `deckButton` (`CreateV2UiTest`, `WholeVideosUiTest`, etc.).

## iPhone (done on branch r371-ios-attach)

- Attach menu rows: "From your phone" (PhotosPicker), "Files (photos, videos, presentations)" (`.fileImporter` with image, movie and the server's deck types, id `filesMenuItem`), "From VideoMK library". Accessible name of the button: "Add photos, videos or a presentation" (`create.add_any`).
- Routing by type: `VideoMKCore/AttachRoute.swift` (same plan outcomes as web and Android). Files pictures/videos use the photo intake (`PhotoAttachments.add(files:)`, `WholeVideosModel.attach(files:)` / clip road, R357 de-duplication kept); a presentation goes to `pickDeck`. Mixed selection asks with an alert; presentation while media is attached is blocked; a second presentation replaces the first.
- Removed: `onPresentation` / `deckButton` in `CreateOptionsSheet` and `VideoSettingsSheet` (Create v2 on and off), strings `create.presentation_row*`.
- Needs a device check: the Files picker (iCloud and local files, large videos, a pptx and a pdf), VoiceOver announcements, the mixed-selection alert.
