# Attach menu names (R511)

Owner, 4 Dec 2026 (Android screenshot of Create's attach sheet): "From your phone" and "Files (photos, videos, presentations) / Choose a PowerPoint or PDF too" are misleading, both are "my phone"; he read the first as the gallery. If two options are needed they need clearly better names. The library row should be personal and branded: "My VideoMK media" or similar. Simpler, short.

Same session, second screenshot (Video settings, Look): "Cart / oon" and "Char / acter / s" wrap mid-word on a 360 dp Samsung; remove the Experimental chips on Cartoon and Mix and the line "Cartoon is experimental. Results can vary."; he could not find the cartoon backgrounds. See the last section.

USD 0 spent. No model, render or speech call, no deploy, no mobile build.

## What each row did before

| Platform | Row | Picker | Takes | Notes |
|---|---|---|---|---|
| Android | From your phone | Photo Picker (`PickMultipleVisualMedia`, ImageAndVideo) | photos, videos (also cloud photos from Google Photos) | 100 per pick (the person opens it again); the R351 consent and the R352 ACCESS_MEDIA_LOCATION question are asked here, before the picker |
| Android | Files (photos, videos, presentations) | Storage Access Framework (`OpenMultipleDocuments`) with image/\*, video/\*, the server's deck and document MIME types | photos, videos, pptx, pdf, docx, txt, md, rtf | only where `caps.deck` or `caps.documents` exist; routed by type (`AttachRoute`); photos and videos join the same intake; no per-pick limit |
| Android | From VideoMK library | in-app sheet (My media, All / Photos / Videos) | library photos and videos | greyed offline ("Needs a connection") and at the total ("Full: 500 of 500") |
| iPhone | From your phone | `PhotosPicker` (.images + .videos) | photos, videos | |
| iPhone | Files (photos, videos, presentations) | `.fileImporter` (UIDocumentPicker) | photos, videos, pptx, pdf, texts | shown always, hint only with presentations |
| iPhone | From VideoMK library | in-app sheet | library photos and videos | |
| Web | Upload / "Photos, videos, presentations" | ONE `<input type=file multiple>` (browser chooser; on a phone the browser itself offers gallery, camera and files) | photos, videos, pptx, pdf, texts | |
| Web | VideoMK library / "Your saved media" | in-app sheet | library | |

Metadata: the time and place of a photo are read from the file in the app (EXIF, `PhotoExif` / `VideoFilmed`) whichever picker returned it, under the same consent switch. On Android 10 and later the place is hidden from an app unless it holds ACCESS_MEDIA_LOCATION; that question is asked once on the Photo Picker path only. A photo taken through the document picker gets its date, and its place only if the permission was already given.

## Decision: keep two phone rows, name them by what they bring

Rows, in this order, on Android and iPhone:

1. **Photos and videos** (ES "Fotos y videos"): the system photo picker, unchanged.
2. **Documents** (ES "Documentos"), line under it naming the kinds this server reads: "PowerPoint, PDF, Word, text" (presentations and texts), "PowerPoint, PDF" (presentations only), "PDF, Word, text" (texts only). Shown only where presentations or texts are offered (iPhone now hides it like Android). Photos and videos picked here still go in.
3. **My VideoMK media** (ES "Mi biblioteca de VideoMK"): the library sheet; the sheet's title is the same name.

The web keeps its one chooser and says what it takes: **Photos, videos and documents** with "From this device" under it (less when the server offers less: "Photos and videos", "Photos and documents", "Photos"), then **My VideoMK media**. The attach button's accessible name is "Add photos, videos or documents" everywhere.

Why not merge the phone rows into one document picker: the owner's first wish is the gallery, and the photo picker is the right gallery. One `ACTION_OPEN_DOCUMENT` picker for everything is technically possible on Android (Samsung shows Images / Videos / Documents chips), but it opens as a file browser (recent files, names, folders), not the photo grid; it does not show Google Photos cloud albums the way the Photo Picker does; Google steers apps to the Photo Picker for media (no storage permission, Play policy); and on iPhone it is impossible: the Files app cannot browse the Photos library, so a single row would force photos through Files. Two rows named by content (not by place) remove the "both are my phone" confusion and keep the fast path for the 90 % case. "From" is dropped everywhere: every row is short (24 characters at most in both languages, tested) and fits a 360 dp popup at normal and large text.

Spanish keeps "biblioteca" because the Spanish tab is called "Biblioteca"; English uses "media" because the English tab is "Media". Other places that still say "VideoMK library" (account deletion text, "Keep in VideoMK library" on a clip, the Media tab's add sheet) are outside the attach menu and were left as they are.

Pictures: `docs/attach_menu_r511/web-360.jpg`, `web-1280.jpg` (the real web menu markup and CSS, headless Chrome) and `phones.jpg` (a mock of the Android and iPhone menus; not a device capture).

## Changed per platform

* Android: `core/AttachMenu.kt` (`docsHint`), `ui/VideoClipUi.kt` (row icons: picture, document, library; line under Documents), `ui/CreateScreen.kt` (passes the hint), `res/values{,-es}/strings_cx.xml`, `strings_pass2.xml` (library sheet title). Tests `AttachMenuTest`, `StringsGuardTest`; instrumented `CreateOneFlowUiTest`, `QuickUiTest` texts updated (not run: no emulator run here).
* iPhone: `VideoMKCore/AttachMenu.swift` (`items(documentsOffered:)`, `docsHintKey`), `CreateView.swift` (icons photo.on.rectangle, doc.text, photo.stack; Documents hidden where not offered), `Localizable.xcstrings`. Tests `AttachMenuTests`, `OneFlowGuardTests`, `AttachRouteTests`, `VideoMKDeckUITests` (UI test not run).
* Web: `lib/attachRoute.ts` (`uploadLabelKey`), `components/app/Composer.tsx`, `i18n/app-create.{en,es}.json`. Tests `app.test.tsx`, `oneFlow.test.ts`, `attachRoute.test.ts`.

## Video settings, Look section (same session)

* Labels never wrap mid-word: the look tile name is one line (Android `V2Tile`, iPhone tiles in `VideoSettingsSheet` and `LookPickerSheet`); a row with a value beside it (Android `VmkRow`, used by Characters) measures its title first on one line and the value takes what is left, ellipsised; iPhone's Characters row does the same (`lineLimit(1)`, `layoutPriority`). The web tile name never broke mid-word (no `overflow-wrap: anywhere` there) and its characters are chips, not a row.
* No "Experimental" chip on Cartoon or Mix and no "Cartoon is experimental. Results can vary." / "Mix is experimental: ..." line under the tiles, on all three platforms: one switch per platform (`ExperimentalRules.LOOK_TAGS_SHOWN`, `ExperimentalRules.lookTagsShown`, `LOOK_TAGS_SHOWN` in `lib/looks.ts`), false. The refund of R277/R412, the tag in a finished video's Info, the template tags and the cut-out / polish / soften tags are unchanged.
* Background picture: on Android and iPhone the Background picture tiles (R485) now sit right under Characters in the Look section (before Colors); the older chip row of animated background phrases is renamed "Moving background" (ES "Fondo en movimiento") so the two are unmistakable. The web shows the backdrop as its own "Background" pill/section and has no moving-background row.
