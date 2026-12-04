# iPhone build 67 (4 Dec 2026): R511 screens compiled, checked and polished

Built by the iOS build agent (label `ios-build-agent-67`) in one sequential mobile job, from a sparse worktree of `origin/main` (`423b249a`) under `/private/tmp`, simulator iPhone 17 Pro
(iOS 26), signed in on QA with the test account. Nothing was archived or uploaded: the lead runs the TestFlight upload from the shared checkout.

## What changed since build 66 (657aa659)

The only iOS commit since build 66 is the lead's `d13c79cb` (R511, `docs/ATTACH_MENU_R511.md`):
* Attach menu named by what it brings: **Photos and videos**, **Documents** (with the kinds this server reads under it, hidden where neither presentations nor texts are offered),
  **My VideoMK media** (ES "Fotos y videos", "Documentos", "Mi biblioteca de VideoMK").
* Look tiles: one-line names (never "Cart-oon"), no "Experimental" chip on Cartoon or Mix and no experimental line under the tiles (`ExperimentalRules.lookTagsShown = false`).
* Characters row keeps its title on one line; **Background picture** (R485 backdrops) right under Characters; the older phrase row is now "Moving background".

Plus this build's fixes (below).

## Compile result and fixes

The lead's screens had never been compiled. `xcodegen` + `xcodebuild build` (Debug, simulator) **succeeded on the first try with no errors**; the only warnings are two older ones
(`FixWordSheet.swift:156`, `VideoDetailView.swift:325`). No compile fix was needed. Fixes made while testing and looking (commits `f3a8a8b9`, `02fa6a01`):

| File | Change | Why |
|---|---|---|
| `VideoMK/VideoSettingsSheet.swift` `tagged(...)` | `lookTagsShown && ((cartoon...) \|\| (mix...))` | Logic bug in d13c79cb: `&&` binds tighter than `\|\|`, so the Mix tile still got the Experimental chip whenever the server marks mix experimental. |
| `Packages/VideoMKCore/Tests/.../LookAwareOptionsTests.swift` (`LibraryNamingTests`) | expects "My VideoMK media" / "Mi biblioteca de VideoMK"; a bare "Mi biblioteca" stays banned | The test still asserted the old library name and failed (1 of 1139) after the owner-approved R511 rename. |
| `scripts/check_strings.py` | `'PowerPoint, PDF'` added to `ALLOW_SAME` | New key `cx.menu.docs_slides` is legitimately identical in Spanish; the gate failed. |
| `VideoMK/BackdropPicker.swift` | `.scrollClipDisabled()` on the strip | The third tile was cut flat at the text inset; the strip now runs to the sheet's edge like a native carousel. |
| `VideoMK/BackdropPicker.swift` | at accessibility text sizes the backdrops are rows (48 pt picture, name beside it) | At the largest size the pictures stayed 72 pt while the names grew on one line and collided ("Automático Oficina S"). Same pattern as `LookTiles`. |
| `VideoMK/VideoSettingsSheet.swift` `charactersRow` | at accessibility sizes: no decorative icon, the value under the title | The fixed 28 pt icon overlapped the title, pushed it to "Charac-ters" and squeezed the value out. Normal sizes unchanged. |
| `VideoMKUITests/VideoMKR511CaptureUITests.swift` (new) | screenshot driver for this build | Skipped unless `TEST_RUNNER_VMK_TOKENS_FILE` names a QA tokens file; never runs in normal suites. Never taps Create. |

## Tests (before and after)

| Suite | Build 66 baseline | Build 67 |
|---|---|---|
| `swift test` VideoMKCore (Swift Testing) | 1138 passed, 174 suites | first run 1138 / 1139 (the `LibraryNamingTests` failure above); after the test fix **1139 passed, 174 suites** (`ios-core-unit`) |
| XCTest in the package | 37 passed | **37 passed** |
| String gates (`check_strings`, `check_literals`, `check_brand`) | ok | **ok** after the ALLOW_SAME line (`ios-string-gates`); `check_fonts` reports the 2 older fixed sizes in `DictationPanelView.swift` |
| UI tests, whole target (151) | only `VideoMKCreateV2UITests` was run for 66 (4 known red) | 80 passed, 21 skipped, **50 failed** (`ios-ui-full`) |
| The same 50 on build 66 code (657aa659) | | **all 50 failed there too** (`ios-ui-baseline66-same50`): nothing new is red |
| Look / DynamicType / CreateV2 / Deck / OneFlow / R207 on the final code | | 52 run, 4 skipped, 7 failed (`ios-ui-look-create-final`): 6 of the 50 above, plus `testFirstVideoAccountSeesExamplesAndTheCaption` |
| `testFirstVideoAccountSeesExamplesAndTheCaption` on build 66 code | | **fails the same way there** (15 hittable targets against a limit of 13; `ios-ui-baseline66-firstvideo`): it depends on the simulator's state (it passed in the first full run, 14 after an erase), not on this build |

The 50 old reds are stale UI tests, not app defects found here: most expect the classic Create (the `forPill` / `lookPill` row, "Add photos" labels, the old Media filter control)
while Debug builds now open the redesigned Create by default (`VMK_CREATE_V2_DEFAULT`), or expect older words ("Add photos" against "Add photos or videos", "Files" against
"Documents"). `VideoMKDeckUITests` (edited by d13c79cb) fails the same three tests on 66 and on 67. They need a separate clean-up pass; this build changes none of them.

Evidence note: the first records of these runs were made in the worktree before a rebase; the rebase conflicted on `ledger.jsonl`, so main's ledger was kept (README rule)
and the records were made again on top: `ios-core-unit` and `ios-string-gates` were re-run for real; the long UI runs (43 and 18 minutes) were re-recorded as manual records
with their original raw xcodebuild logs attached as artifacts.

## Simulator check on QA (screenshots)

Signed in on QA with the deploy agents' test account (tokens from the mode-600 credential file via admin auth, kept in the scratchpad, never printed or committed). The screens were
driven by `VideoMKR511CaptureUITests` (no Create tap, no review, no video: only the free capability, balance and list reads). The debug `hold` mode was not needed because nothing
reaches Create; using it would have started a review on every launch. QA offers the five backdrops (`looks.backdrop.available: true`).

Contact sheets in `test-evidence/artifacts/2026/12/` (record `ios-build67-simulator`): `ios_build67_{en,es}_{light,dark,large,darklarge}.jpg` (each: attach menu, Look tiles,
Cartoon chosen, five steps through the sheet, Characters sheet and its Background picture, the classic Look sheet) and `ios_build67_characters_row_largest_after_fix.jpg`.

## Critique (looked at every picture)

* **Attach menu**: the three rows read as what they bring; system icons (photo.on.rectangle, doc.text, photo.stack) in the accent colour; the kinds under Documents are a calm
  secondary line. Spanish "Mi biblioteca de VideoMK" wraps to two lines in the native menu, which is fine. Not captured at the largest text size (see below).
* **Look tiles**: no Experimental chip on Mix or Cartoon in any mode (after the precedence fix the Mix chip is gone even when the server marks mix experimental); every name is
  whole on one line in EN and ES ("Dibujos", "Boceto", "Mixto"); the chosen ring is clear in light and dark.
* **Characters row**: one line at normal sizes, value "Auto" with a chevron; at the largest sizes the value now sits under the title, nothing overlaps.
* **Background picture**: right under Characters, five real pictures with names in the video's frame shape, a ring for the choice, one plain line under it ("Shown behind your
  characters." / "Se ve detrás de tus personajes."); the strip now runs to the sheet's edge; also in the Characters sheet. The "Moving background" row is separate and clear.
* Dark mode: all surfaces and rings keep contrast; the backdrop pictures are not dimmed.
* **Not outstanding yet (outside R511, reported, not changed)**: at the largest text size the sheet header ("Video set-tings" hyphenated, the four section chips) takes about 60 % of
  the screen before any content; the title could drop to a smaller role at accessibility sizes and the chips could scroll horizontally. Long backdrop names ("Sala de reuniones
  acristalada") wrap to three lines in row mode, which reads fine.
* The last tweak (48 pt pictures in row mode) is confirmed in `ios_build67_es_darklarge.jpg` ("Automático" whole). It was captured after a disk stop: the machine's
  free disk fell under 3 GB (other agents' worktrees), captures were paused under the owner rule, and resumed once the space came back (8.7 GB).
* Attach menu at the largest size: not captured. In the last run the system keyboard's first-run "slide to type" tip covered the screen after a simulator erase; it is a
  system menu and follows Dynamic Type by itself.

## Spend

USD 0: no model, review, speech or render call (capabilities, balance and video list are free reads). Cap was USD 0.05.

## Release

The verified build corresponds to the main commit that carries this document (the last iOS change is `02fa6a01`; `8a90fead` and later carry the identical iOS code). TestFlight build number:
assigned by App Store Connect at upload (66 was the last). Upload from an up-to-date full checkout of main with `mobile/ios/scripts/testflight.sh` (QA backend, Beta configuration).
