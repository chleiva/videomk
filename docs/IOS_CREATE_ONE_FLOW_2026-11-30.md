# iPhone Create: one flow for photos and videos (R252, slices C6 and the iOS half of C7, 30 Nov 2026)

**Status: BUILT, TESTFLIGHT BUILD UPLOADED (see section 9).** Branch `ios-create-one-flow` (from `b42475a3`, the merge of R249). No backend change, no deploy, **spend USD 0.00** (no model, speech or render call; the quote and the uploads ran against the in-app fake server; one iPhone 17 Pro simulator, shut down after). Spec followed: `docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md` (R242); behavioural reference: Android (`docs/ANDROID_CREATE_C0C2_2026-11-30.md`, `docs/ANDROID_CREATE_C3_QUOTE_2026-11-30.md`); quote contract `docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md`.

Owner's rule: Create is ONE flow that makes ONE video from any mix of photos and videos; no modes, no warnings, no confirmation questions, never the word summary; the prompt directs; every style stays selectable with media; one price, one time line.

## 1. What was removed

| Removed | Notes |
|---|---|
| The 5-second world | `VideoClipRules.usedSeconds = 5` is gone: it **follows the server's `video_upload.used_seconds`** (15 today; `VideoClipRules.follow`, default 15 until the server speaks), as does the cut after which a phone video is cut (`cutAfterSeconds`). `LibraryClipViews.swift` (the "Which 5 seconds?" picker and the strip tile with "5 s") is deleted. The phone cuts a long video straight from the file the system hands over (`PickedMovie`) to the server's seconds, with no question. |
| The sound question | `ClipSoundSheet`, `ClipPhase.askSound`, `asking / answer / answerAll / dismissAsking / askAgain / dismissSheet`, the batch "use for all". One switch in Options replaces it (section 2). `ClipTile` and `ClipStatus` (the per-clip rows, notices and cards) are gone; the strip, the counter row and the grid replace them. |
| Any cap on videos apart from the total | `clipsPerVideo` no longer limits anything (`VideoEntry.Reason.videoFull`, `LibraryAttach.limited(maxVideos:)`, `VideoRoom` and its "N of your videos fit" line, the `VideoCap.counter` and `VideoCap.message`). The one total is `PhotoLimits.maxPhotos` (the server's number: 500 technical, plans Free 30 / Pro 200 / Max 500). The server's *daily* quota of phone videos stays (a server fact, as on Android). |
| The look gate with media | `LookRules` ignores attached photos and videos when the server says `looks_with_media` (top level or inside `looks`); a presentation still restricts. Without the flag (an older server) the picker follows each look's own `with_photos`, exactly as before, so the app promises nothing the server does not do; `looks.no_photos` and `looks.reset_photos` stay for that case only (same as Android R245). |
| Stale constants | `CreateCapabilities` no longer falls back to 100 photos (it is the technical 500 until the server says); "up to 100 photos" in comments; the hard-coded English `leftOutMessage`. |
| Upload confirmation | The confirmation dialog of My media (`RawOfferDialog`, `RawOffer`, `RawUploadAdvice.make`, `RawVideoRules.confirmBytes`, `mvid.advice.*`) is gone. A pick goes up by itself; on mobile data with more than 100 MB it waits for Wi-Fi (the tile already said "Waiting for Wi-Fi"); "Use mobile data" or the Settings choice releases it. |
| Words | Catalog strings of the removed world (about 110 keys, en + es): `vclip.sheet.*`, `vclip.notice.*`, `vclip.chip.*`, `vclip.sound.*`, `vclip.privacy`, `vclip.status.*`, `vclip.a11y.*`, `vcap.*`, `mvid.pick.*`, `mvid.prep.*`, `mvid.advice.*`, `mvid.room.*`, `mvid.sound.dropped` and others. The remaining `vclip.err.*`, `vclip.reason.*` and a few My media lines were reworded ("clip" is an inside word: now "video"; no "5 seconds", no "10 minutes"). `check_strings.py` was already failing on three baseline errors (`mvid.advice.mobile`, `create.own_media` Spanish, `create.platform_beta_a11y`): fixed. |
| UI tests | `VideoMKClipUITests.swift` (the sound sheet flows) is deleted; the identifiers `attachedPhoto`, `attachedLibraryPhoto`, `attachedLibraryVideo`, `photosNote` of the others became `attachedTile` and `attachCounter`. |

## 2. What was built

**Create dock (`AttachDock.swift`, rules in `CreateAttach.swift`).** The attached area sits above the controls (not under the prompt): a one-row strip of 64 pt tiles with a "+" at its end, ONE counter row ("75 photos · 22 videos ›", "N of M" from 90% of the server's cap, "500 of 500 · Full"), at most ONE status ("Uploading 61%", "Waiting for Wi-Fi", "Waiting for connection", "Preparing 3 of 40", "3 didn't upload"; announced politely at 25, 50, 75 and 100%) and at most ONE trailing action ("Use mobile data" or "Try again"). Tiles show the true attach order across kinds (one counter), a duration badge for videos and the state of each item: a 4 pt bar while it goes, a dim hourglass in line, a Wi-Fi-off or cloud-off mark while held, a red ring and "!" when it failed (tap = try again). A tap on any other tile opens the grid sheet at that item. Example prompts (3, from `cx.ex.*`) appear only with media and an empty field, type themselves in and never send.

**Grid sheet.** Title "Photos and videos", "97 of 500" (the server's cap), All / Photos / Videos with counts, "3 didn't upload · Try again", 4 columns (3 at accessibility sizes), per-item state exactly as in the strip, Select / Done in the navigation bar (or a long press), select circles only in selection mode, "Select all N" for the current filter, "Remove N" (danger tonal), "Removed N · Undo" for six seconds inside the sheet, no confirmation, no "Remove all". Undo reinserts at the old places; nothing is cancelled or deleted until the window ends (`PhotoUploadQueue.hide / unhide / commit`, `ClipsModel.hide / unhide / commitRemove`); a send or a new removal makes it final. "Keep in VideoMK library" for ready phone videos lives at the top of the sheet (it was under the strip).

**Attach.** A native `Menu` with exactly two rows, the phone first: "From your phone" and "From VideoMK library". Offline the library row says "Needs a connection"; at the total both say "Full: 500 of 500"; a row is never hidden. "From your phone" is the SwiftUI `PhotosPicker` (PHPicker): `.any(of: [.images, .videos])`, **`maxSelectionCount: nil` (selectionLimit 0: unlimited)**, `selectionBehavior: .ordered`, `preferredItemEncoding: .current` (no transcoding). PHPicker has no 100-item ceiling (selectionLimit 0 means no limit in Apple's documentation); I could not drive the system picker from a UI test, so this is from the documentation and the code path, not from a run. What does not fit the one total is left out after the pick and said once, six seconds: "Added 120. 500 is the most in one video." (or "Your Free plan allows 30 in one video."). The library picker already selected videos like photos (`videoRoom: nil`): the toasts are gone, the bar says "Room for 0 more" at the limit, "Add N" is photos and videos together, the first album chip is "All".

**Videos from the phone.** Cut to the server's `used_seconds` on the phone with no question; they go up by themselves at attach (two at a time, as before) under the one network rule; the sound is the one switch.

**Options.** "Use the sound of my videos" (default on) with its help line, only while a video is attached, wired to the real fields: `ClipsModel.setSound` (the `use_audio` of every phone video; ready ones are made again with the other choice) and `LibraryClipsModel.setSound` (the `sound` of every `{id, start 0, sound}` My media entry, never true for a video with no sound).

**Create.** Active with media and no description (`Brief.sendable`, `ComposerPlan.status(hasMedia:)`; no "add N more words" with media; the request check is skipped without words). With the balance short the button becomes "Get credits". Tapped while phone videos are still being prepared, it waits and goes by itself when they are ready (a spinner replaces the price); a video that failed still asks to be removed or tried again (as on Android).

**The quote (`Quote.swift`, as Android R249).** `capabilities.quote` and `pricing` are read; `POST videos/quote` (path from `pricing.quote_path`) with `target_minutes`, `resolution`, `style` (only a chosen look, for the time), My media ids with their choices, ready video ids and `declared {photos, videos:[seconds]}` for everything still on its way. `QuoteController`: 400 ms debounce after the last change, a stale request is cancelled and its answer never shown, the last good answer stays while the next comes, a failure is "failed" (no retry loop), `refresh()` for the retry line and after a 409. `QuoteRules`: ONE price (server number, else the phone's; "…" only where `quote_required`; a failure falls back silently unless `quote_required`, which shows "We couldn't get the price." with Try again), the time line from `eta.high` (the rounding table, hidden under 3 minutes, always "You can leave the app."), the fit line ("That's a lot for 2 min. Some won't make it in." with the one button "Use 5 min", only when `capacity.would_leave_out > 0`, the button only when the plan makes that length), the plan limit line ("Your Free plan allows 30 in one video."), the credits line. `price_token` is sent with Create only while the quote on screen is current and is kept in the saved request (`QueuedCreate.priceToken`); a **409 `price_changed`** is `APIError.priceChanged`, shown in place ("The price is now 8 credits. Tap Create to go on."), the quote is refreshed and the next tap goes; after Create let go it ends as "Edit and send again". The length menu and the Wallet text follow `pricing` (credit scale; one sentence for v2; no price per length for v2 with media). `left_out_line` (with `left_out.count > 0`) shows once, quiet, under the title of the finished video.

**Uploads (C7, iOS half).** Photos are prepared and written as small JPEG **files** in `Application Support/VMKDraft` (never 500 photos in memory), then go up **when attached**: `PhotoUploadQueue` (FIFO, three at a time, three tries that a lost connection does not count, Try again, removal cancels and deletes the file, a Create takes the photos over with the ids already got: those photos are not sent again). The transfer itself is the existing **background `URLSession`** (`BackgroundPhotoUploader`, key `draft/<id>`), so a photo that is on its way when the app is suspended or killed is picked up on the next launch; a journal beside the files restores the draft photos in their old order (ids older than 36 h are not trusted; another account never finds the draft and its files are removed). **Phone videos** use the existing in-app clip pipeline (a foreground session; they are not resumed after a kill: `ClipsModel.wipe` at start, as before): that is the gap C7 still has. The network rule is ONE object (`UploadGate`, `UploadCenter` with `NWPathMonitor`: `isExpensive || isConstrained` = metered): offline waits ("Waiting for connection"); metered with more than 100 MB still to send waits ("Waiting for Wi-Fi") unless "Use mobile data" (this session, for what is queued, forgotten when nothing is left) or Settings > "Uploads on mobile data": "Wait for Wi-Fi for big files" / "Always upload". Photos, phone videos and My media videos obey it. No modal, no sheet, no toast.

## 3. Deviations from the spec and the brief, and why

| # | Spec | Built | Why |
|---|---|---|---|
| 1 | Create before every upload ends | For photos yes (the request keeps the ids already got and sends the rest). A phone **video** must be ready first: Create waits and goes by itself | The clip pipeline lives in the composer's model; handing clips to the saved request needs it in the app scope (the same first job as Android's C3b) |
| 2 | Background `URLSession` for all | Photos: yes. Phone videos: foreground session, not resumed after a kill | `ClipS3Uploader` is an ephemeral session and the clips are wiped at start; moving them is C7's rest |
| 3 | Attach menu in its own layer 8 dp above the button, scrim | The system `Menu` (HIG): the system places it | The brief asks for a native Menu |
| 4 | PHPicker limit = room left (brief) / 0 (spec 5) | 0 (unlimited), the surplus is trimmed with the cap message | Acceptance 9 needs a pick that is larger than the room |
| 5 | Trim for any length, shortcut with one video; video sheet; photo viewer | Not built | iOS never had a trim screen for phone videos; the grid is the viewer (a tap opens it at that item) |
| 6 | Length chip "Auto · about N min" | Normal presets as today | Needs `auto_minutes` and a length chip with Auto |
| 7 | Per-item failure reasons in a video sheet | Failed tile + "N didn't upload" + Try again; the reason is in the VoiceOver label only for a retryable one | No video sheet |
| 8 | "Usar datos móviles" | "Usar tus datos" | `docs/I18N.md` forbids `móvil`; `check_strings.py` enforces it |
| 9 | Wi-Fi hold counts everything to send | Photos count their prepared file size, clips their cut size, a My media video its file size | Sizes are known when each is ready |
| 10 | Whole draft restored after a kill | Photos only (the journal); the prompt, My media items and phone videos are not | The draft (prompt) was never persisted on iOS; clips are wiped at start |

## 4. Tests

* **Swift package** (`swift test`): **777 tests, 0 failed** (base 725). New: `CreateOneFlowTests` (counter en + es, cap text, status order, status words, trailing action, VoiceOver tile text, attach order, estimate table en + es, example prompts, pick note, filters, selection, Undo reinsertion, `looks_with_media` decoding and the look rules, `Brief.sendable`, Create active with media, the server price against the balance, quote parsing, thin answers, request shape with declared counts, price states incl. `quote_required`, enough, eta, fit, limits, credits explainer, the quote state machine (burst, stale answer, last good answer, failure and refresh, switching off), the quote call, Create with `price_token`, the 409, a queued Create with token and pre-uploaded ids), `UploadQueueTests` (the rule table, Use mobile data lifetime, Settings choice, a waiting sender wakes, FIFO and three at a time, file read only when the upload begins, three tries and Try again, a lost connection is no try, Wi-Fi hold and one tap, Wi-Fi back, Always upload, removal with Undo, Create takes over, discard, bytes known to the rule, journal restore, staleness (35 h trusted, 37 h not), damaged journal, owner), `OneFlowGuardTests` (the strings guard over the catalog en + es: no `summar*` / `resumen`, no 5-second words, no "clip" on Create, `cx.*` parity, the removed keys and sources are gone, selectionLimit 0). Rewritten for the no-question path: `VideoClipTests`, `LibraryClipsTests`, parts of `AttachMenuTests`, `RawVideosTests`, `MediaVideosTests`, `PhotoTests`, `CreateOptionsR207Tests`. Recorded as `ios-package-swift-test`.
* **Gates**: `check_strings.py`, `check_literals.py`, `check_brand.py`: ok. (`check_fonts.py` reports the two fixed font sizes of `DictationPanelView.swift` that the base already has.)
* **UI tests on the fake server** (`VideoMKCreateOneFlowUITests`, simulator iPhone 17 Pro, iOS 26.5): the owner's case with every style selectable and Create active with no words, the attach menu (two rows, phone first), the grid (select 4, Remove 4, Undo), the Options sound switch only with videos, the quote's fit and time lines, Waiting for Wi-Fi with one tap and no dialog, "3 didn't upload" with Try again, and `testCaptures` (the screenshots). Recorded as `ios-ui-create-one-flow`.
* Build: `xcodebuild build` for the simulator and the Beta archive: green.
* **Not run**: a real PHPicker pick (the system picker cannot be driven), a VoiceOver pass, RTL, a real upload on a device, the old UI tests that do not touch Create (not rerun).

## 5. Screenshots (`docs/media/r252/`, each under 300 KB, iPhone 17 Pro simulator, fake server) against the mockups of `docs/media/r242/`

Modes: `_dark`, `_light`, `_large` (dark, accessibility XXXL Dynamic Type).

| Shot | Mockup | Matches / differs |
|---|---|---|
| `r252_01_create_mixed_*` | 02, 13, 16 | Matches: prompt on top, the strip docked above the controls, "75 photos · 22 videos ›", "· Uploading 67%", normal chips, Options, Create ⚡1, price from the quote; at XXXL the prompt scrolls and the dock, chips and actions stay, the badge stays readable. Differs: the strip shows what the fake seeded (colour pictures); no time line (the quote says 2 min, hidden under 3); the tool row says "Options" with its icon |
| `r252_02_create_empty_prompt_examples_*` | 18 | The empty field, three examples, Create active |
| `r252_03_attach_menu_*` | 03, 03b | Two rows, phone first. Differs: the system menu (no scrim, no custom layer; deviation 3) |
| `r252_04_library_picker_*` | 06 | Videos (with length and sound marks) selectable like photos, All / Photos / Videos, "Select all", Add. Differs: the first album chip said "All photos" in this shot (now "All", string changed after the shot); 3 columns, numbered select mark |
| `r252_05_grid_*`, `_06_grid_selected_*`, `_07_grid_removed_undo_*` | 05, 14 | Title and "97 of 500", counts, 4 columns, durations, "4 selected" with Select all / Remove 4, "Removed 4 · Undo", counts update (93) |
| `r252_09_options_sound_*` | (3.8) | "Use the sound of my videos", default on, help line |
| `r252_10_fit_line_*` | 10 | One calm surface line with "Use 2 min", "Takes about 8 min. You can leave the app." under it |
| `r252_11_waiting_for_wifi_*` | 12 | "· Waiting for Wi-Fi" and "Use mobile data" in the one row, no dialog |
| `r252_12_failed_uploads_*`, `_13_grid_failed_*` | 11 | Red ring and "!" on the three tiles, "· 3 didn't upload" and "Try again"; the grid says "3 didn't upload · Try again" |
| `r252_14_plan_limit_*` | (3.11) | "Your Free plan allows 30 in one video." |

## 6. Acceptance checklist (spec section 7)

pass = built and tested here; not yet = a later slice or server data; fail = none.

| # | Item | Result |
|---|---|---|
| 1, 2 | Same screen with attachments; styles, formats and lengths never change | pass (UI test; styles with `looks_with_media`, an older server keeps today's `with_photos` rule) |
| 3 | No "summary" string | pass (guard test, en + es) |
| 4 | Create active with media and an empty prompt | pass in the client (UI test); needs the server to accept it (live on QA) |
| 5 | At most three examples, type in, never send | pass |
| 6 | Copy never says media is not used or limited | pass in the app's strings |
| 7 | Attach menu: two rows, own layer 8 dp above | partial: two rows, native Menu (deviation 3) |
| 8 | Library: videos selectable like photos, no toast | pass |
| 9 | A pick of 150 with room for 120 | pass in logic (`pickNote`, selectionLimit 0); the system picker was not driven |
| 10 | One total, no cap on videos | pass (the server's daily quota of phone videos still counts) |
| 11 | 97 items reachable, select, Remove N, Undo | pass (UI test) |
| 12 | Per-item state, a failed tile retries | pass |
| 13 | One status, one action, no per-video lines | pass |
| 14 | No warning about a video's length | pass |
| 15 | No upload confirmation, Create and My media | pass |
| 16 | Uploads start when attached | pass (photos, phone videos) |
| 17 | Metered and Wi-Fi hold, "Use mobile data", no modal | pass (UI test with the fake net) |
| 18 | Create before uploads end | partial: photos yes, phone videos wait then go by themselves (deviation 1) |
| 19 | Kill and resume | partial: photos (journal + background session); videos, prompt, My media items not |
| 20 | Discard or remove cancels and deletes the copy | pass locally and for the background transfer; the server copy has no delete call |
| 21, 22 | One price, one time line, rounding, "You can leave the app." | pass |
| 23 | Length chip presets, nothing forces 30 s | pass; "Auto · about N min": not yet |
| 24 | One calm fit line with "Use N min" | pass |
| 25 | Options sound switch only with videos | pass |
| 26 | Trim | not yet (no trim on iOS) |
| 27 to 29, 31 | Videos row phases, notifications, failure lines, "What we used" | not yet (C4); `left_out_line` is shown |
| 30 | "You need N credits and have M." and Get credits | pass |
| 32 | 44 pt targets, VoiceOver text for tiles, polite progress | pass by construction; no VoiceOver run |
| 33 | 200% text: nothing truncated, dock stays | pass (screenshots at XXXL) |
| 34 | Contrast, Reduce Motion, RTL | tokens as before; the bar does not animate with Reduce Motion; the chevron flips in RTL; RTL not rendered |
| 35 | Native Menu and PHPicker (selectionLimit 0, videos, `.current`) | pass |
| 36, 37 | Every look selectable; a chosen look survives | pass with `looks_with_media` (tests, UI test) |
| 38 | No line says a look is not used with own photos | with the flag; the two strings stay for an older server |

## 7. Known gaps (what C7 and the rest still need)

* Phone videos: the clip pipeline into the app scope (Create before they are ready; resume after a kill; background transfer), and a per-video progress percent for photos (one POST per photo has none).
* Progress after Create (C4): phases, the 30-minute "waiting for Wi-Fi" notification, "Skip them", "What we used" and "Make it longer".
* Trim, the video sheet and the photo viewer; "Auto · about N min"; the My media tab's "Use mobile data" button (the gate releases it, there is no button there).
* The look-gate strings stay until the server always sends `looks_with_media`.

## 8. Words

The two remaining removed-world checks live in `OneFlowGuardTests`; `docs/I18N.md` terms are respected (no `móvil`, `celular`, `vídeo`).

## 9. TestFlight

Uploaded from this Mac with `mobile/ios/scripts/testflight.sh` (the same steps: unsigned Beta archive of the `VideoMK-TestFlight` scheme, QA backend, email sign-in only; signed export and upload with the App Store Connect API key read from the main checkout's `.env`, never printed or copied). The script was run from a scratch copy that only changes where `.env` and the build folder are, because this worktree has no `.env`; its export step needed a second call without the extra flag of that copy. **Version 1.0, build 53** (the highest on App Store Connect before was 52; Xcode's `manageAppVersionAndBuildNumber` chose 53). Read back from the App Store Connect API after the upload: **53, processing state VALID**, uploaded 30 Nov 2026 06:16 UTC. Internal TestFlight only, not submitted for review. Apple's only message was the SDK warning ("built with the iOS 26.5 SDK; from April 2027 apps must be built with the iOS 27 SDK"). The archive was built from this branch at commit `0ea68fc6`.
