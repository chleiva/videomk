# Create screen: attach menu bug and composer UX review (R238, 30 Nov 2026)

Owner report (Android build 479403, dark theme): "there is a tiny UI bug there. It's very weird. This line there, what is showing, there's something wrong there ... we need an EXPERT UI UX review there."
Status: BUILT NOT RELEASED (branch `create-attach-ux`, no deploy, no bundle, USD 0 spent: no model, speech or render call; one Android emulator, headless).

## 1. What the owner saw, and the root cause

The "card with the purple border" at the bottom of the screenshot is **not the composer and not a focus ring**. It is the one-time hint `LvHint` ("Attach a long video / We will summarize it: you choose what to look for. / Got it", R228, board 1a). The cut text "hoose what to look" is that hint's second line.

| | |
|---|---|
| Where the hint sits | `CreateScreen.kt` (dock column): pills, **`LvHint`**, then `toolRow()` (attach, mic, Options, Create). The hint is directly above the tool row. |
| Where the menu opens | `VmkMenu` = `DropdownMenu` inside the `Box` of the attach button (`CreateScreen.kt`, tool row). The button is at the bottom of the screen, so Material opens the menu **upwards**, which is exactly where the hint is. |
| Why it "renders inside the card" | It does not render inside the card. `DropdownMenu` is its own popup window, drawn above the page. It is simply on top of the hint, which is a sibling that sits in the menu's landing area. Nothing is clipped by `clipToOutline`; nothing is a custom Popup; there is no negative offset. |
| Why it looked like a bug | (a) The menu surface was `surface`, the same colour as the hint card (`surface` on `surface`); in the dark theme a shadow is invisible, so the menu read as a **cut-out** of the card, with its edge slicing through the text. (b) The hint has a 1 dp primary outline, which reads as a focus ring around "everything". (c) No scrim, no hairline, no elevation cue in dark. |
| Reproduced | Yes, on the emulator, dark and light, 1.0x and 2.0x (`docs/media/r238/before-*-menu.jpg`; the dark 1.0x one is the owner's screenshot pixel for pixel). |

Second, unrelated defect found while reading the same menu code: every `VmkMenuItem` set `semantics { selected = false }`, so TalkBack says **"Not selected"** on action rows such as "From VideoMK", "Rename", "Delete". Reproduced by reading the accessibility node (`stateDescription = "Not selected"`).

## 2. Findings (whole Create composer)

P0 = broken or misleading now; P1 = real defect, fix now; P2 = polish or needs a decision.
"Fixed" = in this branch. Evidence column points to `docs/media/r238/`.

| # | Pri | Finding | Standard | Status |
|---|---|---|---|---|
| 1 | P0 | The attach menu covers the one-time hint and cuts its words (root cause above). | Material 3 menus (menu must not obscure related content it does not act on); the owner's bug | **Fixed**: while the menu is open the hint keeps its room (no layout jump) but is not drawn or read (`AttachMenu.hint` returns `Covered`); it is whole again when the menu closes. Verified by pixel check at 4 theme/scale combinations. Before/after: `before-dark-1.0-menu` vs `after-dark-1.0-menu`. |
| 2 | P0 | Dark theme: the menu is the same colour as the cards it opens over, no visible elevation (shadow does not show on dark). | M3 elevation in dark = lighter surface + outline; WCAG 1.4.11 (a menu boundary should be perceivable) | **Fixed**: dark menu surface is `surface3` (one step above `surface`), hairline 1 dp in both themes, shadow 8 dp (visible in light). `VmkMenuStyle` is the one place; the three pill menus use it too (`after-*-pill-menu`). Text and quiet line on `surface3` added to the contrast table (>= 4.5 in both themes, JVM test). |
| 3 | P1 | TalkBack says "Not selected" on action rows of every menu (`selected = false` was always set). | WCAG 4.1.2 Name, Role, Value; TalkBack | **Fixed**: `VmkMenuItem(selected: Boolean?)`; null (default) sets no selected state; choice lists still pass a Boolean, so they keep "Selected / Not selected" and the checkmark. UI test reads the real node. |
| 4 | P1 | "From your phone" built its own row (own `DropdownMenuItem`, own text column) and drifted from `VmkMenuItem`. | Consistency (M3: one menu item anatomy) | **Fixed**: `PhoneMenuRow` now uses `VmkMenuItem` with a new `subtitle` (the one quiet reason line). Same 48 dp, icon, colours, spoken text ("label. reason") and test tag as before. |
| 5 | P1 | The pills' menus were configured separately from `VmkMenu` (same colours as cards, no hairline). | Consistency | **Fixed**: `Pill` uses `VmkMenu`. |
| 6 | P1 | Rows are 48 dp, popup dismisses on outside tap and on Back without closing Create, menu does not cover the attach button. | M3 touch target 48 dp, WCAG 2.5.8 (24 dp min), predictable Back | Verified OK by UI test (rows >= 47.5 dp, Back closes only the menu, hint back at the same bounds). |
| 7 | P1 | 200% font scale: menu rows wrap, nothing is clipped; with a reason line the row grows to 3 lines of subtitle; Create drops to its own row. | WCAG 1.4.4 | Verified OK (`after-dark-2.0-menu`, `after-dark-2.0-reason`, `after-light-2.0-menu`). |
| 8 | P1 | Keyboard open: dock stays above the IME, hint visible, menu still opens above the attach button. | IME insets | Verified OK for the closed state (`after-dark-1.0-keyboard-open`). The menu with the keyboard open was not captured (the test hides the keyboard first). |
| 9 | P2 | The hint's 1 dp **primary** outline looks like a focus ring around an inert card. The outline lives in `LvHint` (`LongVideoUi.kt`, R237's file), not touched. | Material 3 (info cards: tonal, not outlined), focus-ring confusion (WCAG 2.4.7 expects the ring to mean "focused") | **Open, for R237 or lead**: replace `.border(1.dp, Vmk.colors.primary, shape)` with no border and `Vmk.colors.primaryContainer.copy(alpha = 0.35f)` fill (or `Vmk.colors.outline` hairline). One line. Needs an owner nod because board 1a drew it with the outline. |
| 10 | P2 | The hint card has extra empty space under "Got it" (about 40 dp). | Spacing | Open: same file; remove the second vertical padding of `TextAction`. |
| 11 | P2 | The attach button says "Add photos or videos, button" but opens a menu; no expanded/collapsed state (the pills say "dropdown list"). Compose has no "has popup" semantic; the closest is `Role.DropdownList` plus `stateDescription`. | WCAG 4.1.2 | Open: needs a role change on the shared `GlassIconButton` (shared by the whole app); not done to keep the change minimal. |
| 12 | P2 | Light theme: placeholder text `textTertiary` (8B90A3 on F7F7FA) is 2.97:1, just under 3:1 for large text; dark is 4.5:1 on the page. The design table already accepts 2.9. | WCAG 1.4.3 (large text 3:1) | Open, owner decision: darken the light value to 878CA0 (3.1:1). Not changed (brand token). |
| 13 | P2 | Landscape and tablets: Create is `screenOrientation=portrait` on phones, so landscape is not reachable on a phone; on Android 16 large screens the lock is ignored, the dock is full width (hint 82% of it, menu anchored to the button, so no overlap by construction). | Large-screen guidance | Not rendered (no tablet/foldable AVD run); by code only. |
| 14 | P2 | RTL: `DropdownMenu` mirrors its anchor alignment by itself; not rendered. | RTL | By code only. |
| 15 | P2 | Reduced motion: the hint's cover/uncover is instant (no animation was added); the menu uses the platform's popup transition. | WCAG 2.3.3 | OK by design. |
| 16 | P2 | A video/photos limit is shown as one quiet line under the label of "From your phone" while the row stays tappable (photos still work). | Clear disabled states | OK; kept. A fully disabled row (no photo room either) is dimmed with `textTertiary` (3:1, exempt as disabled). |

### Other platforms

- **iOS** (`CreateView.swift`): the attach button is a native SwiftUI `Menu` (system-drawn, never clipped, never over app content in a wrong way). No "Attach a long video" hint exists on iOS Create. Same class of bug is **not possible** there. No change.
- **Web** (`frontend/src/components/app/Menu.tsx`, `Composer.tsx`, `styles/app-b.css`): the menu is an absolutely positioned list that opens **below** its button, and the composer card is raised (`z-index`) while a menu is open (line 192 of `app-b.css`), so it is not clipped by the card and does not cover the hint. The web composer has no hint like Android's. Not the same bug. No change. (Focus ring: `.composer-card:focus-within` draws the ring on the card; the menu sits on top of it by design.)

## 3. What changed (files)

- `mobile/android/app/src/main/kotlin/com/videomk/app/ui/CreateScreen.kt`: hint is `Gone / Shown / Covered` (via `AttachMenu.hint`); covered = `alpha(0f)` + `clearAndSetSemantics`, same layout.
- `.../core/AttachMenu.kt`: `Hint` enum and `hint(...)` (pure logic, JVM tested).
- `.../ui/UiKit.kt`: `VmkMenu` (raised surface in dark, hairline, 8 dp shadow), `VmkMenuStyle`, `VmkMenuItem(selected: Boolean? = null, subtitle: String? = null)`, `Pill` uses `VmkMenu`.
- `.../ui/VideoClipUi.kt`: `PhoneMenuRow` uses `VmkMenuItem`.
- `.../core/DesignTokens.kt`: two contrast pairs for the menu surface.
- Debug only: `FakeIntakeApi.kt` (`files/fake_lv` gives the long-video block so the hint shows).
- Tests: `AttachMenuTest` (+3), `CreateAttachMenuUiTest` (3 instrumented tests, new).
- Not touched: `AddPhotosSheet.kt`, `MediaViewModel.kt`, `ComposerViewModel.kt`, `LongVideo*` (R237).

## 4. Evidence

Emulator `pi35` (1080x2400, Android 15), headless, shut down after. Real screenshots from `UiAutomation`; nothing is mocked up. All in `docs/media/r238/`:

- `before-{dark,light}-{1.0,2.0}-menu.jpg` vs `after-{dark,light}-{1.0,2.0}-menu.jpg` (and `after-*-closed.jpg`)
- `before-dark-1.0-reason.jpg` vs `after-dark-2.0-reason.jpg`, `after-light-1.0-reason.jpg` (a paused-video reason line under "From your phone")
- `after-dark-1.0-keyboard-open.jpg`, `after-{dark,light}-1.0-pill-menu.jpg`

The new instrumented test fails on the previous code at all four combinations (hint pixels drawn around the menu; "From VideoMK says Not selected to TalkBack") and passes with the change.

## 5. What remains

Items 9 to 14 above. Items 9 and 10 need R237 (or the lead) to edit `LvHint` in `LongVideoUi.kt`; 12 needs an owner decision on a brand colour; 11 is a shared-button change best done with the next accessibility pass.
