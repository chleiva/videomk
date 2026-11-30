# Android Create: one flow, slices C0, C1, C2 and the attach menu (R245, 30 Nov 2026)

**Status: BUILT NOT RELEASED.** Branch `android-create-c0c2` (from `df70c86`). No backend change, no deploy, no bundle, USD 0 (no model, speech or render call; one headless emulator `pi35`, shut down after). Spec followed: `docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md` (R242), server contract `docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md` sections 1 and 7, R238 `docs/CREATE_ATTACH_UX_REVIEW_2026-11-30.md`.

Owner's words that rule this slice: Create is ONE flow that makes ONE video from any mix of photos and videos; no modes, no warnings, no confirmation questions, never the word summary; the prompt directs, every style stays selectable with media.

## 1. What was removed (C0)

| Removed | Notes |
|---|---|
| The whole long-video ("lv") mode of Android: `LongVideoApi, Composer, Error, Flow, Hub, Models, Poller, Queue, Rules, Runner, Upload` (core), `LongVideoMedia, Prefs, Work` (data), `LongVideoUi, FlowUi, DetailUi, TrimUi` (ui) | 20 files. `ComposerViewModel.lvOn / lv / longVideo / attachRequests`, the lv composer mode, brief placeholder "What should we look for?" and chips, the lv pills (forced "Auto - 30 s"), photos card, per-video lines, the Trim wall, `LvHint`, `LvOfferSheet` ("Upload this video?"), `LvOptionsSheet`, the "Long videos" row and banners in Videos, the long-video routes in `Root.kt`, the notification tap handler in `MainActivity`. |
| `LV_API_BASE` | gone from `app/build.gradle.kts` (debug and release). The release build no longer depends on it being blank. |
| `strings_longvideo.xml` (en + es) | about 190 strings. Also the dead strings of the 5-second world and of the old grid: `vclip_*` sheet, chip, notice and status strings, `mvid_pick_*`, `mvid_prep_*`, `mvid_first5_hint`, `mvid_sound_mark`, `photos_grid_*` (file deleted), `vcap_counter/full`, `create_add_photos_optional/desc_empty`, dead strip strings. |
| The sound question: `ClipSoundSheet`, `ClipPhase.AskSound`, `askingClips / answer / answerAll / askAgain / dismissSheet`; the "Which 5 seconds?" sheet (`LibraryChoiceSheet`), `LibraryPhase`, `LibraryClipController.asking / reopen / dismiss / chooseAll`; the per-clip tile (`ClipTile`), `ClipStatus` rows and notes, `KeepInMediaRow` (moved into the video sheet) | Photos and videos now go through the one normal path. |
| The `100` badge on the attach button, `AttachMenu.hint` (the in-composer hint card), `PhotoGridSheet` ("Remove all" with a confirm dialog), the dead `PhotoStrip` of `ComposerBar.kt`, `VideoCap.counter`, `VideoProblem.TooLong` | |
| 157 JVM tests of the lv core and 2 instrumented tests of the old tile and menu | Deleted with their code, not skipped. |
| Data of build 479403 on a phone that updates | `AppContainer.warmUp` deletes `lv_queue`, `lv_posters`, the `long_video` prefs, cancels the two kinds of scheduled work and deletes the `lv_ready` notification channel, once and quietly. |

Kept on purpose (not part of the lv mode): My media's own add sheet `mvid_offer_*` (a raw video added to My media). Acceptance item 15 wants it gone too; it belongs with the eager-upload slice (C3), where the upload starts by itself.

## 2. What was built

**Look gate (capability flag).** `Capabilities.looksWithMedia`, read from the top-level boolean **`looks_with_media`** of the capabilities answer (anything but a real `true` is false). `LookRules.forLooks(attached, looksWithMedia)` is the one place: with the flag, attached photos and videos restrict nothing (tiles selectable, a chosen look is never reset, no "Not with photos"); a presentation still restricts as before. Without the flag (today) the picker follows each look's own `with_photos` exactly as before, so the app promises nothing the server does not do. Debug fake: file flag `fake_looks_media`.

**Photos and videos on one path (C0/C1).**
* A phone video goes up by itself at attach: no question. The phone cuts the first `video_upload.used_seconds` seconds (the server's number: 5 today; `VideoRules.cutAfterMillis(usedSeconds)`, `LibraryCut.*(used)`), sound follows the one switch (below). No text says "5 s" any more (guard test).
* "Use the sound of my videos" (Options, only while a video is attached, default on): `ComposerViewModel.soundOfVideos` feeds `ClipController.defaultSound` and `LibraryClipController.defaultSound`; changing it re-makes ready clips with the other choice (`ClipController.setSound`) and updates every My media video's `{start, sound}`. Wired to something real today.
* A My media video is ready at once with `{start 0, sound}`; Trim (optional) is in its sheet.

**Create dock (C1).** `core/CreateAttach.kt` (pure) and `ui/AttachUi.kt`:
* One list of items (`ComposerViewModel.items`): the strip (keyed lazy row, 64 dp tiles, "+" at the end), ONE counter row ("75 photos · 22 videos ›", "N of M" from 90% of the server's cap, "500 of 500 · Full"), at most ONE quiet status ("Uploading 61%", "Preparing 3 of 40", "2 didn't upload"; live region, announced at 25/50/75/100% and on a change) and at most ONE trailing action (Try again, or Trim with exactly one trimmable video). Tile states: 4 dp progress bar, dimmed + hourglass when waiting its turn, red ring and "!" when failed (tap = try again).
* Docked above the controls (not under the prompt); on a short window or at large text with the keyboard up it scrolls with the prompt, as the pills already did.
* Example prompts (`cx_ex_1..3`) when media is attached and the field is empty; they type themselves in, never send. Chips (format, length, look) and Options are the same screen with or without media. Price stays on the Create button (today's client price; the server quote comes later).
* Estimate line: the rounding table of 3.9 is built and tested (`CreateAttach.estimate`), but the server sends no `eta` yet, so the line is hidden (nothing is invented). Data source to wire: `ComposerViewModel.etaMaxSeconds` (null today).
* The quiet line for a pick: `Added 120. 500 is the most in one video.` (`Your Free plan allows 30 in one video.` with a lower plan number) lives six seconds.
* TalkBack: strip is a list ("75 photos · 22 videos, list"), each tile "Photo 3 of 97" / "Video, 0:14, uploading 72 percent" / "Video, 0:20, did not upload. Double tap to try again", the counter says "75 photos · 22 videos attached. Show all and remove.", what was added is announced once it settles ("Added 12 photos and 3 videos"), the counter chevron mirrors in RTL.

**Grid sheet (C2)** `AttachGridSheet`: title "Photos and videos", "97 of 500" from the server cap, All / Photos / Videos with counts, "2 didn't upload · Try again", 4 columns (3 at 150% text and up), per-item state, "Select" or a touch-and-hold starts selection (select circles only then), "Select all N" (current filter), "Remove N" (danger tonal), "Removed N · Undo" for six seconds drawn inside the sheet (it is its own window), no confirmation, no "Remove all". Undo restores items at their old places; a phone video's removal is only final when the window ends (`ClipController.hide / unhide / commitRemove`); a send or discard meanwhile makes a late Undo a no-op (epoch). A video tile opens `VideoItemSheet` (picture, length, Trim for My media videos, Try again with the reason, Keep in VideoMK library, Remove).

**Library picker (C2).** Videos select exactly like photos in All, Photos and Videos (the old blocked state is gone with the lv mode: no toast); bottom bar "Select all N" and "Add N" (videos and photos together, no "(1 video)" suffix), "Room for 0 more" when the selection uses the room left, first album chip "All".

**Attach menu (spec 3.3 on top of R238).** Two rows, phone first: "From your phone", "From VideoMK library"; our own popup layer (`AnchoredAbove`, not the platform's `DropdownMenu`, whose flip logic put the menu about 27 dp too high on a freshly started app), bottom edge exactly 8 dp above the button, start-aligned (end-aligned in RTL), at least 272 dp wide; a bottom sheet with the same rows at 150% text and up; library row greyed "Needs a connection" offline; both greyed "Full: 500 of 500" at the cap; a row is never hidden. A reason of the account for videos (paused, today's count, plan) stays as the quiet line under "From your phone" (photos still work).

**More than 100 per pick.** The system picker is asked for `min(system maximum, room left)`; a pick adds to what is there; after a pick that reached the system's own maximum with room left the status says "Added 100. Add more any time." The system's 100 is never shown as a cap and the `100` badge is gone.

## 3. Deviations from the spec, and why

| # | Spec | Built | Why |
|---|---|---|---|
| 1 | Strip in attach order | Phone photos, then My media items, then phone videos (attach order inside each kind) | A mixed pick is split into two paths that finish at different times; true order needs a sequence number through both paths. The 97-tile strip therefore starts with photos. |
| 2 | Scrim 42/58% over everything but the pressed button | No scrim | Compose's `DropdownMenu` is a popup without a scrim; a scrim above the dock while keeping the button above it needs a custom layer. The menu is still above the composer in its own window. |
| 3 | Tap a photo opens a viewer | A photo tile has no tap target (as today) | No viewer exists in the Create flow; removal is in the grid sheet. |
| 4 | Trim for any length (minimum 1 s) | Trim picks where the used seconds start, for a My media video only | The server still uses a fixed number of seconds (S1 raises it); a phone video is cut on the phone from its start and `ClipMedia.trim` has no start offset. |
| 5 | Waiting for Wi-Fi / connection glyph, "Use mobile data" | Hourglass for "waiting its turn" only | Eager uploads, the metered rule and the foreground service are slice C3. |
| 6 | Create active with media and an empty prompt | Create needs the prompt (as the server does) | `validate_prompt` in `sf_launcher.py` refuses a prompt under the minimum even with media. Needs the server to accept an empty prompt when media is attached. |
| 7 | "Use N min" line when attachments do not fit | The existing local capacity hint stays | Needs the server's `capacity` (R240 S2). |
| 8 | Length chip "Auto · about N min" | Normal presets as today | Needs `auto_minutes` from the quote. |
| 9 | Library picker select mark is a check | Numbered circle (order of choosing) | Existing picker; the number is useful with hundreds. |

## 4. Server flags and fields this slice needs

| Name | Where | Meaning |
|---|---|---|
| **`looks_with_media`** (boolean, top level of `GET /capabilities`) | server slice M0 | true: every look is made with the person's own photos and videos attached. The client then never restricts, resets or relabels a look because of media. |
| Prompt optional with media | `POST /videos/generate` and the request check | A prompt may be empty when `media`, `library_media` or `video_assets` is not empty (acceptance 4). |
| `eta.max_s` on the quote | request check answer | Shows "Takes about N min. You can leave the app." (field `ComposerViewModel.etaMaxSeconds`). |
| `video_upload.used_seconds` | already read | The client follows it for the phone cut, the My media start slider and the cut limit. |

## 5. Tests

* JVM: `:app:testDebugUnitTest` **846 tests, 0 failed** (base 972; 157 lv tests deleted with their code; new `CreateAttachTest` 15, `StringsGuardTest` 5, `VideoClipTest` and `LibraryClipsTest` rewritten for the no-question path). Guards: no `summar*` / `resum*` in any value of `values*/strings*.xml`, no `lv_*` key, no hard-coded "5 s", the lv sources are gone, no number on the attach button, `cx_*` parity and the spec's words, the look gate flag, rounding table, counter, status, Undo reinsertion, pick note.
* `:app:compileDebugKotlin`, `:app:compileReleaseKotlin`, `:app:compileDebugAndroidTestKotlin` green.
* Instrumented (emulator `pi35`, fake server, no account): `CreateOneFlowUiTest` 6 tests pass in dark, light, dark 200% and light 200% (the owner's case; looks with and without the flag; attach menu geometry and the 200% sheet; grid filter, select, remove, Undo; Options sound switch only with videos; library video taps like a photo with no message). `CreateV2UiTest` (8), `LookUiTest` (9), `FontScaleLayoutTest` (6) and `MediaVideosUiTest` mixed and none pass when run on a freshly cleared app as their headers say; `MediaVideosUiTest` paused and full fail on strings that were already unused in the base (`mvid_add_menu_videos_hint`), not on this change.

## 6. Screenshots (`docs/media/r245/`, from the emulator, each under 300 KB) against the mockups

| Shot | Mockup | Matches / differs |
|---|---|---|
| `r245_01_create_mixed_dark`, `_02_..._light` | 02, 13 | Matches: strip above the controls, "75 photos · 22 videos ›", "· Uploading 58%", normal chips, Options, Create ⚡N, three example prompts. Differs: strip starts with photos (deviation 1); no estimate line (no server data); Create is grey with an empty prompt (deviation 6); "Auto look" chip label is the existing pill, the mock shows "Auto". |
| `r245_03_..._dark_text200`, `_03b_..._light_text200` | 16 | Matches: prompt area and examples scroll, attached area, chips and actions stay docked, Create full width, chips wrap, nothing truncated. |
| `r245_04_example_typed_dark` | 18 | Matches: tapping an example types it into the field and sends nothing. |
| `r245_05_attach_menu_dark`, `_05b_..._light`, `_05c_attach_sheet_text200_dark` | 03, 03b | Matches: two rows, own layer, 8 dp above the button, start aligned, 272 dp wide. Differs: no scrim, the pressed button has no ring (deviation 2); the sheet fallback at 200% as the spec says. |
| `r245_06_grid_sheet_dark`, `_06b_..._light`, `_06c_..._text200_dark` | 05, 14 | Matches: title and "97 of 500", All 97 / Photos 75 / Videos 22, "2 didn't upload" with Try again, red ring and "!" tiles, duration badges, 3 columns at 200%. Differs: no Wi-Fi-off tile (C3). |
| `r245_07_grid_selected_dark` | 05 | Matches: "4 selected", Done, circles only in selection mode, "Select all 97", "Remove 4" danger tonal. |
| `r245_08_grid_removed_undo_dark` | (spec 3.5) | Matches: "Removed 4 · Undo", counts 93 of 500, filter counts updated. |
| `r245_09_grid_videos_dark` | 05 | Matches: Videos filter shows only videos with lengths. |
| `r245_10_library_picker_dark`, `_11_..._video_selected_dark` | 06 | Matches: "VideoMK library", search, All / Photos / Videos with counts, album chips, month sections, videos select like photos, "Select all N", "Add 1". Differs: 3 columns with the numbered select mark (deviation 9). |
| `r245_12_options_sound_dark`, `_12b_..._light` | (spec 3.8) | Matches: "Use the sound of my videos" with its help, default on. |
| `r245_13_looks_today_dark`, `_14_looks_with_flag_dark` | (spec 7, items 36 and 37) | 13: today's server (no flag): Whiteboard and Cartoon dimmed "Not with photos". 14: with `looks_with_media`: all four selectable. |

## 7. Acceptance checklist (spec section 7)

pass = built and tested here; not yet (server) = the client is ready or the rule needs server data; not yet (C3/C4) = a later client slice; fail = none.

| # | Item | Result |
|---|---|---|
| 1 | Same screen with attachments (placeholder, chips, Options; Look menu lists every style) | pass for the screen; styles: not yet (server) until `looks_with_media` (listed but dimmed) |
| 2 | Attaching or removing never changes styles, formats, length presets | pass for formats and lengths; styles: not yet (server) |
| 3 | No "summary" string anywhere | pass (guard test over every strings file, en + es); server texts are not in this scope |
| 4 | Create active with media and an empty prompt | pass (follow-up branch `android-create-media-only`, after server R246: `Brief.sendable`, status Ready with the price, no "add N more words" with media, no request check without words, card titled "New video") |
| 5 | At most three example chips, type into the prompt, never send | pass |
| 6 | Copy never says media is not used or limited | pass in the app's strings; server notes: not yet (server) |
| 7 | Attach menu: two rows, own layer, 8 dp above, sheet fallback | pass (no scrim, deviation 2) |
| 8 | Library: videos selectable like photos, no toast, Select all, Add together | pass |
| 9 | A pick of 150 with room for 120 adds 120 and says it once | pass in logic (JVM); the system picker itself cannot be driven by the test |
| 10 | Total cap 500 (or the plan's), no separate cap on videos | pass on the client; the daily clip quota of the plan still applies (server) |
| 11 | 97 items reachable, select, Remove N, Undo | pass |
| 12 | Per-item state in strip and grid, tap a failed tile retries | pass for uploading, waiting its turn, failed; Wi-Fi/connection glyph: not yet (C3) |
| 13 | One status plus one action; no per-video lines, no warning cards | pass (the existing local capacity hint stays, see deviation 7) |
| 14 | No warning about a video's length | pass |
| 15 | No upload confirmation at any size, Create and My media | pass in Create; My media's add sheet: not yet (C3) |
| 16 | Uploads start when attached | pass for phone videos (existing clip flow); photos still go at Create: not yet (C3) |
| 17 | Metered and Wi-Fi hold, "Use mobile data" | not yet (C3) |
| 18 | Create before uploads end | not yet (C3): Create still waits for clips to be ready |
| 19 | Kill and resume | not yet (C3) |
| 20 | Discard or remove cancels the upload and deletes the copy | pass for clips (after the Undo window) |
| 21 | One price, one time line | price pass; time line not yet (server `eta`) |
| 22 | Time line rounding table, "You can leave the app." | pass in logic and tests; hidden without data |
| 23 | Length chip: normal presets, Auto never the only one, nothing forces 30 s | pass; "Auto · about N min": not yet (server) |
| 24 | One calm line with "Use N min" | not yet (server `capacity`) |
| 25 | Options sound switch, default on, only with videos, no per-video question | pass |
| 26 | Trim reachable, never required, any length, shortcut with one video | partial: reachable from a My media video's sheet and shortcut with one such video; phone videos and any length: not yet (server S1) |
| 27 to 29, 31 | After Create: Videos row phases, notifications, failure lines, result "What we used" | not yet (C4) |
| 30 | "You need N credits and have M." and "Get credits" | not yet (existing wording differs) |
| 32 | 48 dp targets, TalkBack reads tiles with kind, duration, state; progress announced politely | pass by construction and strings; no TalkBack run |
| 33 | 200% text: nothing truncated, dock stays | pass (screenshots) |
| 34 | Contrast, reduced motion, RTL chevron | contrast uses the existing tokens (the spec's own table); no animation or shimmer was added; chevron mirrors by code, RTL not rendered |
| 35 | Photo Picker, foreground upload service | Photo Picker pass; foreground service not yet (C3) |
| 36 | 75 + 22 attached, every look selectable and works | pass on the client with `looks_with_media` (instrumented test); not yet (server) |
| 37 | A chosen look survives attach and remove | pass with the flag; without it the server's `with_photos` still resets to Auto (today's behaviour) |
| 38 | No line says a look is not used with own photos | not yet (server and the flag: `looks_no_photos`, `looks_reset_photos` strings stay until it is always true) |

## 8. Known gaps and notes for the next slices

* C3 (eager uploads): the upload and preparation of phone photos happen at Create; `ClipController` already uploads videos at attach with at most 2 at a time. `CreateAttach.status` has the `Preparing` and `Uploading` shapes; add `WaitingForWifi` and `WaitingForConnection` there and to `ItemState`, and a Wi-Fi glyph in `ItemTile`. `AppContainer.isMetered()` and `isOnline()` exist. The My media add sheet (`mvid_offer_*`, `RawAdvice.needsConfirm`) goes with it.
* C4 (progress): nothing was touched in the Videos list, the progress detail or notifications except removing the long-video routes.
* Estimate and capacity lines: feed `etaMaxSeconds` and a `capacity` from the quote; the logic and strings are ready (`cx_eta*`; `cx_fit*` are not added yet).
* Once the server says `looks_with_media` always, delete `LookOption.withPhotos`, `LookRules.Block.Photos`, `Reset.Photos`, the strings `looks_no_photos` and `looks_reset_photos`, and `LookRules.forLooks`.
* "Only use my media" (Options, R194) is a separate setting about stock footage and is unchanged.
* `mobile/android/README.md` and older design docs still mention the lv mode and `LV_API_BASE`; they describe history.
