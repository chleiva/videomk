# R429: the video editor, world class on web, Android and iOS (phase 1: audit, design spec, mockups, phase 2 plan)

Owner order, 3 Dec 2026: make the editor world class, modern 2026, following Apple's design principles (clarity, deference, depth; calm, content first), on Web, Android and iOS.
This is **phase 1 only**: audit, design, mockups, plan. No app code was changed. Spend: USD 0.00 (no model, speech, image or render-service call, no video; static HTML mockups drawn with invented pictures and rendered in headless Chrome).
Owner's screenshot (`19.png`, web, dark) was read and is NOT in the repo. Mockups and the generator live in the scratchpad (section 10), not in the repo.

Labels: **[code]** read in the repo at `9f3c2a22`; **[shot]** seen in the owner's screenshot; **[unverified]** reasoned from code, not run; **[design]** a decision of this document.

## 0. The answer in ten lines

1. The editor is functionally sound (local working copy, `diffOps` to ops, stale-revision guard, honest render progress, leave guard) but it is presented as a **form**, not as an editor: no pictures of the scenes, a preview that is not the video's shape, three equal buttons, internal words (`r1`, `Visual`, `Photo to search for`).
2. The six P0/P1 bugs from the screenshot are all **client-side and cheap**: raw i18n keys, a broken picture tile, a Preview tab that plays the published video, a 16:9 player for a 9:16 video, scene types the web does not know, silent pauses that block previewing. They ship as one quick web slice (W0).
3. The server already sends what a better editor needs and **no client uses it**: `frame` (aspect), `poster.small/large/t0/t1` per scene (R260), `captions`, `music` and `music_tracks`, `sfx`, `limits.seconds`, `words`, `silent`/`hold`, and `quote: true` (the credit quote, R264). Phase 2 is mostly wiring plus a redesign, little backend.
4. **Launch risk found:** nothing in any client sends a `price_token`. The day `edit_pricing_on` is switched on, Publish fails with 409 `edit_quote_required` on web, Android and iOS. The state-and-quote slice (W1, A1, I1) must ship before that knob flips.
5. One state model for all platforms: **Published, Unsaved changes, Making your preview, Draft ready, Publishing, Error**, with exactly one primary action each (nothing, Preview changes, none, Publish version N, none, Try again).
6. One layout idea: **scenes (with real thumbnails) | stage (frame-aware preview, scrubber tied to scenes, one commit bar) | inspector (plain words)**; Look and feel and the picture picker are sheets. Desktop three panes, tablet two panes, phone stage on top, scene strip, inspector as a bottom sheet.
7. Cost is shown calmly in the commit bar: "Previewing is free. Publishing this: about N credits", with a "What's included" popover from the quote lines. Nothing is shown while pricing is off.
8. Undo and redo everywhere (client-side history, 50 steps), "Deleted. Undo" toasts instead of confirmations, keyboard shortcuts on web, full VoiceOver and TalkBack actions.
9. Style (Auto, Editorial, Documentary, Social) and Animation (Calm, Dynamic) rows are designed into the **Look and feel** sheet but need a backend op first (`set_meta visual_style`, `motion_style`): marked "backend" in mockups and kept out of slice 1.
10. Effort: about **28 builder-days** across 8 slices (P0 quick slice 1 day, web 11, Android 8, iOS 8) plus about 6 backend days listed separately.

## 1. What exists today

### 1.1 Flow and server contract (all [code])

| Piece | Where | What it does |
|---|---|---|
| Open editor | `GET /users/{u}/videos/{v}/plan` (`engine/handlers/editor_get.py`) | beats (narration, scene `{type, props}`, `chapter`, `pick`, `duration`, `stale`, `words`, `silent`, `hold`, `poster{small,large,t0,t1,w,h}`, `photo`, `candidates` (up to 8), `gallery`, `clip`), `frame{aspect,resolution,width,height}`, `title`, `theme`, `mood`, `captions`, `voice`, `voices`, `music`, `music_tracks[{id,title,description,energy,seconds}]`, `sfx`, `final{url,rev}`, `preview{url,rev}`, `rev`, `edit_state` (READY, RENDERING, FAILED), `progress`, `limits{max_beats,min_words,max_words,seconds{now,allowed,plan_max,...}}`, `scene_types` |
| Edit | `POST .../edits {base_rev, ops[], mode: preview\|final, quote?, price_token?}` (`editor_apply.py`) | all-or-nothing ops (max 40); new revision; edit workflow re-makes only what changed (chunks are content-addressed). 409 on a stale `base_rev`. |
| Ops the server accepts (`engine/edits.py`) | `set_narration`, `set_hold` (silent beats), `set_scene`, `pick_image`, `insert` (with `ref`, optional silent `hold`, `chapter`), `delete`, `move`, `set_chapter`, `set_meta` (`title`, `description`, `theme` midnight\|paper\|sunrise, `mood` calm\|bright\|tense, `captions`), `set_music`, `set_sfx`, `set_speaker`, `set_voice`; `fix_word` and `fix_word_undo` alone in a call (R406) |
| Preview | `mode: "preview"` | always free; quick, lower-quality draft (separate `d_` chunk cache) |
| Publish | `mode: "final"` | full quality; when `edit_pricing_on`, needs `price_token` from a `quote: true` dry run of the same ops (409 `edit_quote_required`, 409 `price_changed`, 402 `insufficient_credits`); credits taken before anything starts, given back if it cannot start or fails |
| Quote | `quote: true` | writes nothing, charges nothing: `edit_quote{credits, lines, rounding, total, token, chargeable, limits, credit_scale, pricing_on}`; 400 `edit_too_long` when the length rule (knob `edit_length_rule_on`) refuses |
| Pricing (R264, `docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md` section 5) | knobs `edit_pricing_on` (default false: edits free), `edit_length_rule_on` (default false) | free: title, description, chapters, reorder, delete, sound effects, music. Charged: new words, picture, look or hold of a scene (2 reference credits each), voice only (0.5), added seconds, minimum 10 reference credits |
| Not editable | recording-led videos (R314) | 409 `not_editable`; they use fix-a-word (R406) from the video menu |

### 1.2 What each client uses

| Capability | Web `Editor.tsx` | Android `EditorScreen.kt` | iOS `EditorView.swift` |
|---|---|---|---|
| Edit narration | yes | yes | yes |
| Scene forms (title, bullets, diagram, chart, timeline, stat, quote, image) | yes, as text formats | no: kind label and summary only | no: same |
| Scene types the client knows | 8 of about 40 | 10 of about 40 | 9 of about 40 |
| Pick another picture | yes (2-column, thumbs hotlinked) | yes | yes |
| Scene pictures (`poster`) | no | yes (R260), enlarged view and play of the scene range | no |
| Reorder | up and down buttons | up and down buttons in reorder mode | drag (EditMode) |
| Add scene | yes (always an empty Title) | no | no |
| Delete | immediate | immediate (reorder mode) | swipe, immediate |
| Undo | yes (500 ms steps, Cmd+Z outside fields, no redo, "replay" glyph) | no | no |
| Title | yes | yes | yes |
| Theme and music mood | two native selects in the top bar | no | no |
| Subtitles (`captions`) | no | yes | yes |
| Chapter title | yes | no | no |
| Silent pauses (`silent`, `hold`) | no (blocks previewing, D6) | yes | yes |
| `frame` aspect | no | no | no |
| `limits.seconds`, `words` counters | no | no | no |
| Credit quote and `price_token` | **no** | **no** | **no** |
| Publish without a fresh preview | no (must preview first) | yes | yes |
| Render progress (R276) | yes | yes | yes |
| Discard guard on leaving | leave guard | dialog | dialog |

## 2. Audit

### 2.1 Defects, prioritised

Confirmed from the owner's screenshot (marked [shot]) and from code.

**P0, fix first, web, no design needed (slice W0)**

| # | Defect | Evidence | Fix |
|---|---|---|---|
| D1 | Raw keys `editor.scene_type.clip` and `editor.scene_type.map` on scene chips [shot] | `Editor.tsx:39` builds `t("editor.scene_type." + type)`; `app-player.en.json` and `.es.json` have 8 keys; the server has about 40 scene types (`engine/scenes/__init__.py`, `scenes/elements/*`) | a `sceneKind(type)` registry with label and icon for every server type and a generic fallback ("Scene"), never print a key; a test that every type the server can send has a label in EN and ES |
| D2 | Broken picture tile that prints its alt text ("Map of-Bengal-326-bc-gangaridai") [shot] | `SceneForm.tsx:69`: `<img alt={c.alt}>` with no `onError`, no reserved box, the alt is a Commons file title; thumbs are third-party URLs | fixed 16:9 box with skeleton, `onError` swaps to a labelled "Can't show this picture" tile (still selectable), generic `alt`, credit line always visible |
| D3 | "Preview" tab is selected and disabled when there is no preview, and it **plays the published video** [shot]; the other tab says "Published (r1)" | `Editor.tsx:162` `showUrl = tab==="preview" && plan.preview.url ? preview : final`; initial `tab` is `"preview"` | default to Published when no draft; the Draft segment is disabled with "No draft yet"; label "Published" (version in the status chip, section 3.3) |
| D4 | 9:16 video drawn as a thin strip in a wide black 16:9 pane; the first frame is white [shot] | `Editor.tsx:226` never sets `--ar` (the watch page does, `WatchPage.tsx:206`) and `.player` defaults to 16:9 (`app.css:35`); `frame.aspect` is sent and ignored; no poster passed to `Player` | set `--ar` from `plan.frame`; pass the published poster of the selected scene as `poster` |
| D5 | A scene of a type the web cannot edit (clip, map, whiteboard, ...) is shown with a wrong "Visual" value and choosing any option **replaces the scene**, losing its props [unverified in a browser] | `Editor.tsx:255` lists `SCENE_TYPES` (8); `changeType` calls `emptyScene`; `SceneForm` has no `default` case | unknown types: read-only layout label, no select, a plain note "This scene is edited through its words"; never offer a type switch that deletes content without Undo |
| D6 | A video with a silent pause cannot be previewed on web ("Fix the highlighted scenes") | `Beat` has no `silent`/`hold` (`lib/editor.ts:22`); `validateBeat` requires `min_words` always (`:155`) | carry `silent` and `hold`; skip the word check for a silent beat; show "Silent pause, 4 s" like the apps |

**P1, the redesign fixes these by construction**

| # | Defect | Evidence |
|---|---|---|
| D7 | Weak hierarchy and unclear state: Preview (tonal), Publish (filled), Discard (outline) are one row of equal-sized buttons; why Publish is disabled is only a `title` tooltip; the only state is a small chip "Up to date" [shot]; Discard sits next to Publish with no undo |
| D8 | **No cost transparency, and a launch blocker:** no client calls `quote: true` or sends `price_token` (`grep price_token` finds only the fix-a-word and create code). With `edit_pricing_on` true, Publish returns 409 `edit_quote_required` on all three |
| D9 | Platform parity: web needs a fresh preview before Publish, Android and iOS publish directly; web has undo and no redo, mobile has neither; web has no subtitles switch; mobile has no theme, mood, add-scene or chapter; iOS has no scene pictures |
| D10 | No thumbnails in the web scene list [shot] although the server sends `poster.small` for every scene of a published video; iOS shows a picture only for image scenes |
| D11 | Destructive actions without undo: Android reorder-mode trash and iOS swipe delete remove a scene at once; web delete is immediate and the undo glyph ("replay") is hard to read as undo |
| D12 | Jargon: "Photo to search for", "Big number", "Visual", "Preview 1 change", "Published (r1)", "Revision {rev}", "Chapter title (optional)" with "YouTube" in the hint; Theme and music mood are two native selects with no visible label ("Paper", "Tense music") [shot] |
| D13 | Dense inspector: narration, layout select, scene form, chapter in one card; structured scenes use raw text formats ("A -> B : label", "Label: number", "date \| what happened") in monospace |
| D14 | Responsive: below 64rem the three panes stack (scene list, then video, then inspector): long scroll, inspector far from the preview; no bottom sheet |
| D15 | Platform words and states differ in places ("Preview" vs "Preview changes", "Done" vs "Close") |

**P2**

| # | Defect | Note |
|---|---|---|
| D16 | Text small in places [shot]: hints and chips at 14 px grey on dark | keep 14 px as the floor, raise secondary text to 15 where it carries meaning, keep 4.5:1 |
| D17 | `tablist` without `tabpanel`; a disabled tab marked selected | replaced by a segmented control with `aria-pressed` |
| D18 | "Add scene" always inserts an empty Title scene (blocked until six words are typed) with no layout choice | add a layout chooser |
| D19 | Version numbers are server revisions (`rev`), which also move on previews and fixes, so "published version" can skip numbers | explain in a help line now; ordinal and date need backend (B2) |
| D20 | After a preview the server already holds the edits; "Discard changes" only drops edits made **since** the preview, there is no "revert to the published version" | backend ask B2 |

### 2.2 Heuristics against Apple HIG and platform guidance

| Heuristic | Web | Android | iOS |
|---|---|---|---|
| Hierarchy: one primary action, quiet secondaries | fails (D7) | partial: two equal buttons in a bar | partial: same |
| Clarity: plain words, state visible | fails (D12, D3) | good words, no state beyond banner | good words, no state beyond banner |
| Deference: content first | fails: black pane, small video (D4) | fine: no video until Done | fine |
| Depth: sheets and layers for secondary tasks | none: inline everything | scene editor is a full screen | scene editor is a `.large` sheet (good) |
| Touch targets 44 pt / 48 dp | pass: `--min-touch` 44 on icon buttons; row tools 44 | pass: 48 dp minimums set | pass: `Theme.minTouch` 44 |
| Dynamic Type and font scale | rem-based, 14 px floor | Material roles scale with font scale | roles scale; bar capped at accessibility1; thumbs fixed 72 x 48 |
| Contrast AA | tokens tested in `tokens.test.ts`; `text-tertiary` only for placeholders | same tokens | same tokens |
| Motion and reduced motion | almost none; progress is a native `<progress>` | none | `Theme.Motion` honours reduce motion |
| Haptics | n/a | `Haptics.kt` exists, not used in editor | `Haptics.play(.selection)` on picture pick only |
| Safe areas and keyboard | web has no `visualViewport` handling | `imePadding` on scene editor (good) | `scrollDismissesKeyboard(.interactively)` (good) |
| Undo and redo | undo only | none | none (shake to undo not wired) |
| Destructive actions | immediate (D11) | immediate (D11) | immediate (D11) |
| Empty, loading, error states | loading and error present; no picture loading or error (D2); no empty state for a scene without a picture | `noPhoto` note present | `noPhoto` label present |
| Accessibility labels and order | scene list is an ordered list of buttons (good); disabled selected tab (D17) | custom `contentDescription`, live regions on progress (good) | `accessibilityLabel` per row (good) |
| Platform idiom | web only | not Material 3 adaptive: no sheet, no window-size classes | not NavigationSplitView on iPad |

Strengths to keep: the local working copy with `diffOps` and one request; the stale-revision refresh; the leave guard and discard dialogs; honest, leavable render progress (R276); the `noPhoto` handling; accessibility identifiers and test tags that the UI tests use.

## 3. The design

### 3.1 Principles

Clarity (every word is one a viewer would say aloud), deference (the video is the largest thing on screen and sits on a neutral stage, never a black pane), depth (secondary tasks, Look and feel and picture choice, are sheets above the editor, not more fields in it). Calm: one primary action, status in words with an icon (never colour alone), cost as one quiet line.
Apple's own layout for this job (Photos, iMovie, Clips) is: content in the middle, a strip of thumbnails, a sheet for details. This design is that, with the app's tokens (`tokens.css`, `DesignTokens.swift`).

### 3.2 Layout per size

| Size | Layout | Notes |
|---|---|---|
| Web desktop, 1200 px and up | **Three panes**: Scenes 328, Stage flexible, Inspector 400. Toolbar 56. Commit bar under the stage. Look and feel and the picture picker open as a 400 px side panel over the inspector. | `desktop_*` mockups (1440 x 900) |
| Web tablet, 600 to 1199 px, iPad portrait | **Two panes**: Scenes 290 | Stage on top (neutral band), inspector below it, commit bar at the bottom. Look and feel and picker are centred form sheets (610 wide). Landscape at 1024 or more uses the desktop layout. | `tablet_*` (834 x 1194) |
| Web phone, iPhone, Android phone | **Single column**: nav, stage with a context column (state chip, scene, quality, Add scene) beside a 9:16 stage (full width for 16:9 and 1:1), scrubber, then a **bottom sheet** (36 x 5 grabber, 30 pt corners) holding the scene strip and the inspector; commit bar pinned under it. Editing text lifts the sheet to large detent with the keyboard and a "Done" accessory. Look and feel and the picker are large sheets. | `phone_*` (390 x 844) |

### 3.3 The state model (the same on every platform)

State is derived, not stored: from the local diff (`ops.length`), `edit_state`, `edit_mode`, `preview.rev`, `final.rev`, `rev`.

| State | Derivation | Status chip (icon + words) | Stage | Primary action (the only filled button) | Quiet actions | Inspector |
|---|---|---|---|---|---|---|
| **Published** | `final.rev == rev`, no local ops | check, "Published · version {final.rev}" | Published, "Full quality" | none (Back is the way out) | Look and feel, Add scene | editable |
| **Unsaved changes** | local ops > 0 | pencil, "Unsaved changes · {n}" | Published stays, scene badge "Edited" | **Preview changes** (disabled with a reason while a scene needs a fix or the length rule refuses) | Discard changes, overflow: "Publish without preview" | editable |
| **Making your preview** | `RENDERING`, `edit_mode preview` | spinner, "Making your preview" | overlay: phase, "3 of 5 parts", time left, "You can leave this page. It keeps going." (R276 text) | none (busy button "Making your preview") | none | locked (50%) |
| **Draft ready** | `preview.rev == rev`, `final.rev != rev`, no local ops | eye, "Draft ready" | Draft segment on, badge "Draft · lower quality" | **Publish version {rev}** with the quote | Keep editing, "What's included" | editable (edits start a new Unsaved state) |
| **Publishing** | `RENDERING`, `edit_mode final` | spinner, "Publishing" | overlay as above ("Most of the video is re-made..." only when the server says so) | none | none | locked |
| **Published (just now)** | render finished, `final.rev == rev` | check, "Published · version {n}" | Published | **Share** (existing share sheet) | Done | editable |
| **Error** | `FAILED` | warning, "Needs attention" | banner "That preview didn't finish. Your published video is unchanged." + reason | **Try again** (re-renders the current revision in the same mode) | Discard changes | editable |
| **Out of date** (edge) | `rev` newer than both `preview.rev` and `final.rev`, no local ops (e.g. after a failed render) | pencil, "Draft out of date" | Published | **Preview changes** (re-renders the current revision) | none | editable |

Transitions: edit -> Unsaved; Preview changes -> Making -> Draft ready (or Error); Publish -> Publishing -> Published (or Error); Discard -> Published or Draft ready (shows "Changes discarded. Undo" for 8 s). A 409 stale revision keeps the person's edits and says so (existing behaviour), with "Reload and re-apply".

Version label. "Published · version N" shows `final.rev`. A "?" next to it explains: "Version numbers go up with every saved change, so they can skip." (D19). The Draft segment shows no number. When the backend adds `final.n` and `final.at` (B2), the label becomes "Published · version 2 · 3 Dec".

Why preview first. The default path is Preview then Publish because Publish costs credits and a preview is free; "Publish without preview" stays available in the overflow for parity with the apps (which allow it today) and shows its quote before it goes.

### 3.4 Scene list (left pane, phone strip)

- Row: thumbnail in the video's **own aspect** (height 64 for 16:9, 72 for 1:1, 78 for 4:5, 84 for 9:16; width follows), number badge on it, scene kind in plain words with its duration, an "Edited" or "Needs a fix" pill, two lines of narration. The picture is `poster.small`; until it exists a shimmer tile with the kind icon (R260 behaviour); a scene added locally shows the kind icon.
- Selected row: tonal fill and a 2 px primary ring (state not by colour alone: the row also shows the grip and the more button). Hover and focus show the same tools.
- Reorder: drag by the grip (web: pointer drag, no new dependency; iOS: `onMove`; Android: long-press drag), and always `Alt+Up` / `Alt+Down` (web), VoiceOver and TalkBack custom actions "Move up", "Move down". Drag lifts with a light haptic on phones.
- More menu: Duplicate, Move up, Move down, Delete. **Delete and Discard never ask**: they act and show "Scene deleted · Undo" for 8 s (design bar rule 8). Delete is disabled on the last scene with the reason in the menu.
- Duplicate is a client-side `insert` with the same narration and scene props, placed after the original. It makes new media, so it is priced like a new scene: the quote shows it.
- Add scene: a chooser sheet of the layouts the client can edit (Title, List, Steps, Chart, Timeline, Key number, Quote, Picture) and "Silent pause" (`insert` with `hold`, no narration). Max `limits.max_beats`; at the limit the button explains ("This video has the most scenes allowed").
- Header: "Scenes · 9" and **Add scene** (tonal). There is only one "+" per screen (design bar rule 2).
- Skeletons while loading, never a bare spinner.

### 3.5 Stage (centre)

- **Frame-aware**: size from `frame.aspect` (16:9, 9:16, 1:1, 4:5), fitted to the available height, never cropped; the area behind is the neutral stage tone (new token `--stage-bg`: `#e6e7ee` light, `#0d0f19` dark), not black.
- Top-left glass chip "Scene 2 of 9"; top-right chip "Full quality" or "Draft · lower quality". Bottom: the real captions drawn in the frame.
- Version control above the stage: a segmented control **Draft | Published**; Draft is disabled with "No draft yet" until a preview exists (D3).
- **Scrubber tied to scenes**: one segment per scene, width proportional to its seconds, the selected scene's segment outlined; click or arrow keys move between scenes; selecting a scene seeks to its `poster.t0` in the Published video; scrubbing across a boundary selects that scene. For the draft video there are no `t0/t1`, so segments use `duration` (stale durations of edited scenes are estimated at 2.5 words a second and flagged approximate, B3 asks for real ones). Selecting a scene while playing does not stop playback.
- Transport: Play/Pause (also Space), time "0:09 / 1:06", full screen. No volume or speed in the editor (the watch page has them).
- Making: the overlay from R276 stays as it is (phase, parts, time left, "You can leave"), centred on the stage.

### 3.6 Inspector, in plain language

Header: kind tile, **"Scene 2"**, "Picture · 6 s", and a more menu (Duplicate, Delete, "Change layout").
Sections for a Picture scene (other kinds follow the same order, section 3.6.1):

1. **What the voice says** (was "Narration (what the voice says)"): the text, then one live line "17 words · about 7 s" and, once the text differs, the effect on the whole video: "+3 s" and, with `limits.seconds`, "Video length 1:06 → 1:09 of 2:00". Out of range: "Aim for 6 to 70 words." in danger colour with an icon (never colour alone). The estimate is the app's existing 2.5 words a second.
2. **Picture**: the current picture 16:9 (rounded 18), credit line "tidewatch · CC BY 4.0 · Wikimedia Commons" under it (always visible, selectable), and one tonal button **Find another picture** (was "Choose a different photo" with a raw grid).
3. Cells: **Chapter title** (optional; "Starts a chapter on YouTube at this scene") and **Layout** (the current kind; changing it warns "Changing the layout clears this scene's details. You can undo it.").
4. Quiet actions: Duplicate, Delete.

#### 3.6.1 Other scene kinds
Title, List, Steps, Chart, Timeline, Key number, Quote keep the existing forms (text formats) for phase 2; their labels are plain ("Heading", "Points, one per line", "Steps, one per line: A -> B", "Number", "What it means"). A guided form (rows with add and remove) is a separate project (open question 8). Map, Video clip and every other server type: read-only summary, the narration is editable, and a note "This scene is made from your words. Change the words to change it."

### 3.7 Picture picker (side panel, form sheet, large sheet)

- Title **Find another picture**; a field **Describe the picture** (was "Photo to search for") with the hint "We look for new pictures when you preview." (the server fetches candidates at the next preview, so this is honest; B4 asks for search on demand).
- Grid of the candidates the server already sent (up to 8): 2 columns (3 on wide), each a 16:9 tile with creator, licence and provider on two lines; **Current** badge on the one in the video; a check and 3 px ring on the new choice.
- States per tile: **loading** (skeleton shimmer, "Loading pictures..."), **loaded**, **cannot show** (neutral tile with an image icon and "Couldn't show this picture", still selectable because the server fetches its own copy, retry on tap), **selected**. None shows alt text. Whole-picker states: empty ("No other pictures yet. They appear after your next preview."), `noPhoto` ("We couldn't find a picture for this scene."), offline.
- Footer: **Use this picture** (primary in the sheet). Choosing pushes a `pick_image` op and returns to the inspector with "Will use" on the picture and one undo step.
- Licence: the credit line is shown in the picker and on the current picture; the full credit goes to the video's description as today.

### 3.8 Look and feel (sheet, the title bar button on every size)

Replaces the two unlabelled selects. Groups, each with a one-line honest note of what it costs:

| Group | Control | Ops | Cost note | Status |
|---|---|---|---|---|
| **Colours** | three tiles with a swatch: Midnight, Paper, Sunrise | `set_meta theme` | "Re-makes every scene" | exists |
| **Style** | segmented: Auto, Editorial, Documentary, Social; note "Auto picks for you from the video's format and topic." | needs `set_meta visual_style` (B1); `capabilities.visual_style` already tells whether it is on | "Re-makes every scene" | **backend** (hidden until `available` and the op exist) |
| **Animation** | segmented: Calm, Dynamic (the Create sheet's words; open question 3) | needs `set_meta motion_style` (B1); forced Calm when the device reduces motion | "Re-makes every scene" | **backend** |
| **Music** | mood segmented (Calm, Bright, Tense) then a list: Automatic (matches the mood) and the tracks from `music_tracks` (title, energy, length) | `set_meta mood`, `set_music` | "No re-make, sound only" | exists; no audition until B6 |
| **Subtitles** | switch, "Burned into the picture" | `set_meta captions` | "Re-makes every scene" | exists |

Changes apply to the working copy at once (undo works), the stage says "Colours apply when you preview" because the stage shows the rendered video. Footer: "Looks and music apply to the whole video."
Voice is **not** in this sheet: the editor answer has `voice` but no list of voices per language (B6).

### 3.9 Commit bar and cost (one primary action)

The bar sits under the stage (desktop), under the sheet (phone). Left: line 1 what will happen ("1 scene will be re-made"), line 2 the cost. Right: the quiet action and the **one** filled button.

| State | Line 1 | Line 2 | Button |
|---|---|---|---|
| Unsaved | "{n} scene(s) will be re-made" (or "Every scene will be re-made" for a look change) | "Previewing is free. Publishing this: about {c} credits" (only while `pricing_on`; "Publishing this is free" if the quote is 0 and pricing is on; nothing while pricing is off) | Preview changes |
| Unsaved, blocked | "Needs attention · Scene 5" | "Add at least 6 words to this scene." | Preview changes (disabled) |
| Draft ready | "Draft ready · {n} scene(s) re-made" | "Publishing this: about {c} credits · What's included" | Publish version {rev} |
| Making | "Making your preview" | "You can leave this page. It keeps going." | Making your preview (busy) |
| Published | "Version {n} is live" | "{c} credits used. Your earlier version is kept." | Share (Done as text) |
| Error | "That preview didn't finish." | the reason from `edit_error` | Try again |
| Length rule refuses (400 `edit_too_long`) | the server's message | "Video length 2:41 of 2:00 allowed" | disabled |

Quote handling (all platforms, section 6 W1):
- Ask `quote: true, mode: "final"` with the current ops, debounced 800 ms after the last edit and cached per ops fingerprint; never on every keystroke. A preview needs no quote. In Draft ready the quote has no ops.
- **What's included** is a popover (sheet on phones) of `edit_quote.lines` and `total`, in the app's credit scale (`credit_scale`). Example lines in the mockups (1 scene re-made = 2, minimum for any edit = 10, total 10) are illustrative; the real numbers come from the server.
- Publish sends the matching `price_token`. 409 `price_changed`: show "The price changed to {c} credits." and the button becomes "Publish for {c} credits"; 409 `edit_quote_required`: re-quote and retry once; 402 `insufficient_credits`: the existing credits sheet with needed and balance.
- A paid publish is the one place a confirmation is allowed: the button label carries the price ("Publish version 2 · 10 credits") and a single tap commits (no extra dialog), because the number was visible before the tap.

### 3.10 Undo, redo, discard

Client-side history of the working copy (title, beats, meta), 50 steps, one step per 500 ms pause in typing (the web rule today). Toolbar undo and redo (icons `undo`, `redo`, labels "Undo", "Redo"); shake to undo on iOS; Cmd or Ctrl+Z and Shift+Cmd+Z outside text fields (inside a field the platform's text undo wins). Every structural action (delete, move, add, duplicate, layout change, pick, Look and feel) is one step. History resets after a render finishes (the server copy is the new base), as today.

### 3.11 Keyboard shortcuts (web desktop; also listed in the app's `?` sheet)

| Key | Action |
|---|---|
| Cmd/Ctrl+Z, Shift+Cmd/Ctrl+Z | Undo, redo (outside text fields) |
| Cmd/Ctrl+Enter | The primary action (Preview changes or Publish) |
| Up / Down, or J / K | Previous, next scene (when the scene list or stage has focus) |
| Alt+Up / Alt+Down | Move the scene up, down |
| N | Add a scene after the selected one (opens the layout chooser) |
| Cmd/Ctrl+D | Duplicate the scene |
| Delete / Backspace | Delete the scene (scene list focused; Undo toast) |
| Space | Play or pause (not while typing) |
| [ and ] | Seek to the previous, next scene boundary |
| L | Open Look and feel |
| P | Open the picture picker (Picture scenes) |
| Escape | Close the sheet or popover, then clear selection of a drag |
| ? | Shortcut sheet |

Shortcuts never fire while typing or with a sheet open except Escape, matching `lib/shortcuts.ts`.

### 3.12 Accessibility

- **Roles and labels**: scene list `role="listbox"` of options (iOS: list with `accessibilityElement`), each row label "Scene 2 of 9, Picture, 6 seconds. {narration}. Edited."; scrubber `role="slider"` with value text "Scene 2, 0:09 of 1:06" and increments by scene; status chip `role="status"` (polite), errors `role="alert"`; the segmented controls use `aria-pressed` or `radiogroup`, not `tablist` without panels.
- **Custom actions** on every scene row: Move up, Move down, Duplicate, Delete (VoiceOver rotor actions, TalkBack `customActions`), so drag is never the only way.
- **Focus order**: toolbar, scenes, stage and transport, commit bar, inspector (the commit bar before the inspector keeps the primary action reachable); a sheet takes focus on its title and returns it to its trigger on close; Escape and predictive back close the sheet first.
- **Dynamic Type and font scale**: rows grow, the commit bar stacks (button full width), sheets go full height; layouts verified at iOS AX3 and Android 200%; the thumbnail keeps its height.
- **Contrast**: text 4.5:1 (existing token pairs), UI and rings 3:1; selection is ring plus fill plus (on rows) the visible tools; states have icons and words.
- **Reduced motion**: no springs, no slide, no shimmer; cross-fade 120 ms; progress stays a determinate bar; Animation row forced to Calm.
- **Touch**: 44 pt / 48 dp / 44 px everywhere, row tools included (36 px visual, 44 px hit area).
- **Keyboard (web)**: every action reachable without a pointer; visible focus ring (2 px primary, 2 px offset).
- **Haptics (phones)**: light on scene or picture chosen, light when a drag lifts and drops, success on Draft ready and Published, warning on error; none on typing or scrolling.

### 3.13 Platform idioms (same hierarchy and words)

**Web.** App chrome is a toolbar (Back to Videos, inline title, state chip, undo, redo, Look and feel). Panes scroll independently, the page never scrolls on desktop. Side panels for sheets. Pointer drag for reorder with `Alt+Arrow` fallback. Phone web uses `visualViewport` for the keyboard and `env(safe-area-inset-*)`.
**iOS.** `NavigationStack` with a toolbar: close (xmark) leading, centred title, undo, redo and Look and feel (`paintpalette`) trailing; iPad portrait two panes, landscape `NavigationSplitView`. Scenes and the inspector in a sheet with detents (medium, large, grabber visible); Look and feel and the picker `.sheet` at large; swipe actions on scene rows (Delete with Undo toast, Duplicate); context menu; SF Symbols; `Haptics.play`; shake to undo; the existing accessibility identifiers are kept. Fonts are the app's roles (`Font.role`), never fixed sizes.
**Android.** Material 3 adaptive: small top app bar (back, title left, undo, redo, tune), `BottomSheetScaffold` or `ModalBottomSheet` (28 dp corners, drag handle), extended FAB "Add scene" only when no commit bar is showing, `WindowSizeClass` Medium and Expanded show two and three panes, **predictive back** closes the sheet, then asks to discard (`BackHandler` exists at `EditorScreen.kt`), TalkBack custom actions, 48 dp targets, font scale to 200%, haptics `CONFIRM` and `REJECT`.

### 3.14 Strings (EN and ES; the app's Spanish uses "video", "Agregar")

| Key | EN | ES | Where |
|---|---|---|---|
| `editor.back` | Videos | Videos | Back to Videos |
| `editor.undo` | Undo | Deshacer | Undo (toolbar, toast) |
| `editor.redo` | Redo | Rehacer | Redo |
| `editor.look` | Look and feel | Aspecto y sonido | Look and feel (button and sheet title) |
| `editor.scenes` | Scenes | Escenas | Scene list header |
| `editor.add_scene` | Add scene | Agregar escena | Add scene |
| `editor.scene_n` | Scene {n} of {t} | Escena {n} de {t} | Stage chip |
| `editor.scene_type.image` | Picture | Imagen | Scene kind |
| `editor.scene_type.map` | Map | Mapa | Scene kind |
| `editor.scene_type.clip` | Video clip | Clip de video | Scene kind |
| `editor.scene_type.stat` | Key number | Cifra clave | Scene kind (was Big number) |
| `editor.scene_type.quote` | Quote | Cita | Scene kind |
| `editor.scene_type.bullets` | List | Lista | Scene kind |
| `editor.scene_type.diagram` | Steps | Pasos | Scene kind |
| `editor.scene_type.chart` | Chart | Gráfico | Scene kind |
| `editor.scene_type.timeline` | Timeline | Cronología | Scene kind |
| `editor.scene_type.title` | Title | Título | Scene kind |
| `editor.edited` | Edited | Editada | Row pill |
| `editor.fix` | Needs a fix | Revisar | Row pill, scene needs a fix |
| `editor.voice` | What the voice says | Lo que dice la voz | Narration label (was Narration (what the voice says)) |
| `editor.words` | {w} words · about {s} s | {w} palabras · unos {s} s | Live counter |
| `editor.range` | Aim for {a} to {b} words. | Entre {a} y {b} palabras. | Range hint |
| `editor.len` | Video length {a} → {b} | Duración del video {a} → {b} | Video length effect |
| `editor.picture` | Picture | Imagen | Picture section |
| `editor.find_other` | Find another picture | Buscar otra imagen | Picker button and title (was Choose a different photo) |
| `editor.describe` | Describe the picture | Describe la imagen | Picker field (was Photo to search for) |
| `editor.describe_hint` | A few words, like “harbour at dawn”. We look for new pictures when you preview. | Unas palabras, como “puerto al amanecer”. Buscamos imágenes nuevas cuando previsualizas. | Picker hint |
| `editor.new_search` | New pictures appear after your next preview. | Las imágenes nuevas aparecen tras tu próxima vista previa. | Picker note |
| `editor.credit` | {c} · {l} · {p} | {c} · {l} · {p} | Credit line |
| `editor.current` | Current | Actual | Badge |
| `editor.loading` | Loading pictures… | Cargando imágenes… | Tile loading |
| `editor.err_img` | Couldn’t show this picture | No se pudo mostrar esta imagen | Tile cannot show |
| `editor.will_use` | Will use | Se usará | Chosen badge |
| `editor.use` | Use this picture | Usar esta imagen | Picker footer |
| `editor.photo_none` | We couldn’t find a picture for this scene. | No encontramos una imagen para esta escena. | No picture found |
| `editor.chapter` | Chapter title (optional) | Título del capítulo (opcional) | Chapter cell |
| `editor.chapter_hint` | Starts a chapter on YouTube at this scene | Inicia un capítulo en YouTube en esta escena | Chapter hint |
| `editor.layout` | Layout | Diseño | Layout cell (was Visual) |
| `editor.layout_note` | Changing the layout clears this scene’s details. You can undo it. | Cambiar el diseño borra los datos de esta escena. Puedes deshacerlo. | Layout change warning |
| `editor.dup` | Duplicate | Duplicar | Duplicate |
| `editor.delete` | Delete | Eliminar | Delete |
| `editor.draft` | Draft | Borrador | Segment |
| `editor.published` | Published | Publicado | Segment (was Published (r1)) |
| `editor.draft_none` | No draft yet | Aún no hay borrador | Disabled draft |
| `editor.st_pub` | Published · version {n} | Publicado · versión {n} | Chip |
| `editor.st_unsaved` | Unsaved changes · {n} | Cambios sin guardar · {n} | Chip |
| `editor.st_making` | Making your preview | Creando tu vista previa | Chip and busy button |
| `editor.st_ready` | Draft ready | Borrador listo | Chip |
| `editor.st_error` | Needs attention | Requiere atención | Chip |
| `editor.st_publishing` | Publishing | Publicando | Chip |
| `editor.ver_help` | Version numbers go up with every saved change, so they can skip. | El número de versión sube con cada cambio guardado, así que puede saltar. | Version help |
| `editor.preview` | Preview changes | Previsualizar cambios | Primary (was Preview {count} changes) |
| `editor.publish` | Publish version {n} | Publicar versión {n} | Primary (was Publish this version) |
| `editor.discard` | Discard changes | Descartar cambios | Text button |
| `editor.keep` | Keep editing | Seguir editando | Text button |
| `editor.done` | Done | Listo | Text button |
| `editor.try_again` | Try again | Reintentar | Primary after an error |
| `editor.share` | Share | Compartir | Primary after publishing |
| `editor.remake1` | 1 scene will be re-made | Se rehace 1 escena | Bar line 1 |
| `editor.remake` | {n} scenes will be re-made | Se rehacen {n} escenas | Bar line 1 |
| `editor.free_prev` | Previewing is free. | Previsualizar es gratis. | Bar line 2 |
| `editor.pub_cost` | Publishing this: about {c} credits | Publicar esto: unos {c} créditos | Bar line 2 (only while pricing is on) |
| `editor.pub_free` | Publishing this is free | Publicar esto es gratis | Bar line 2 (pricing on, zero) |
| `editor.cost_lines` | What’s included | Qué incluye | Popover title |
| `editor.total` | Total | Total | Popover total |
| `editor.draft_q` | Draft · lower quality | Borrador · menor calidad | Stage chip |
| `editor.pub_q` | Full quality | Calidad completa | Stage chip |
| `editor.leave` | You can leave this page. It keeps going. | Puedes salir de esta página. Sigue en marcha. | While making |
| `editor.making_l` | Making the new voice and pictures | Creando la nueva voz y las imágenes | Overlay (existing R276 keys are kept) |
| `editor.parts` | {a} of {b} parts | {a} de {b} partes | Overlay |
| `editor.left` | About {m} min left | Quedan unos {m} min | Overlay |
| `editor.pub_ok` | Version {n} is live | La versión {n} está en línea | Published line and toast |
| `editor.pub_ok2` | {c} credits used. Your earlier version is kept. | {c} créditos usados. Se conserva tu versión anterior. | Published line 2 |
| `editor.err_banner` | That preview didn’t finish. Your published video is unchanged. | La vista previa no terminó. Tu video publicado no ha cambiado. | Error banner |
| `editor.err_why` | The voice service was busy. | El servicio de voz estaba ocupado. | Error reason fallback |
| `editor.nocharge` | Nothing was charged. | No se cobró nada. | Error bar |
| `editor.err_scene` | Add at least {n} words to this scene. | Agrega al menos {n} palabras a esta escena. | Narration too short |
| `editor.colours` | Colours | Colores | Look and feel |
| `editor.style` | Style | Estilo | Look and feel (backend) |
| `editor.motion` | Animation | Animación | Look and feel (backend) |
| `editor.music` | Music | Música | Look and feel |
| `editor.mood` | Mood | Ambiente | Look and feel |
| `editor.subs` | Subtitles | Subtítulos | Look and feel |
| `editor.subs_h` | Burned into the picture | Integrados en la imagen | Look and feel |
| `editor.midnight` | Midnight | Medianoche | Colour |
| `editor.paper` | Paper | Papel | Colour |
| `editor.sunrise` | Sunrise | Amanecer | Colour |
| `editor.auto` | Auto | Automático | Style |
| `editor.editorial` | Editorial | Editorial | Style |
| `editor.documentary` | Documentary | Documental | Style |
| `editor.social` | Social | Social | Style |
| `editor.calm` | Calm | Calma | Animation, mood |
| `editor.dynamic` | Dynamic | Dinámica | Animation |
| `editor.bright` | Bright | Alegre | Mood |
| `editor.tense` | Tense | Tensa | Mood |
| `editor.remakes_all` | Re-makes every scene | Rehace todas las escenas | Cost note |
| `editor.no_remake` | No re-make, sound only | No se rehace, solo sonido | Cost note |
| `editor.style_note` | Auto picks for you from the video’s format and topic. | Automático elige según el formato y el tema del video. | Style note |
| `editor.rows_free` | Looks and music apply to the whole video. | El aspecto y la música afectan a todo el video. | Sheet footer |
| `editor.track_auto` | Automatic | Automática | Music track |
| `editor.scrub` | Video position | Posición del video | Scrubber label |
| `editor.sel_scene` | Scene {n} | Escena {n} | Inspector title |
| `editor.pause_s` | Silent pause | Pausa en silencio | Silent pause |

Existing keys that stay (R276 progress, `editor.progress.*`, `editor.rendering_body_*`, `making.eta_*`) are not repeated. Placeholders: `{n}`, `{t}`, `{w}`, `{s}`, `{a}`, `{b}`, `{c}` (the platforms use their own plural syntax, as today).

## 4. Component inventory

Every value is an **existing token** (`frontend/src/styles/tokens.css`, `DesignTokens.swift`) except the stage tone. Visual copy: `board_specs_light.png`, `board_specs_dark.png`.

| Component | Size and style | Used for |
|---|---|---|
| Primary button (the one) | 48 high web, 54 iOS, 48 dp Android; pill; gradient `#3b36c8` to `#7a4be6`; 16 / 600 | commit bar, picker footer |
| Tonal button | 44 high, pill, `--primary-container` | Look and feel, Add scene, Find another picture |
| Text button | 44 high hit area, `--text-secondary` | Discard changes, Keep editing, Duplicate, Delete (danger colour) |
| Icon button | 44 x 44 (48 dp), 22 to 24 glyph, 1.8 stroke | undo, redo, more, close |
| Status chip | 34 high, 14 / 600, icon in a 20 round dot plus words | state |
| Scene row | min 80, padding 8, radius 16; thumb radius 11, height 64 / 72 / 78 / 84 | scene list |
| Scene strip thumb | 62 high, radius 10, selected ring 3 px primary | phone and tablet |
| Stage | radius 22 (`--radius-video`), `--elev-2`, neutral stage tone behind | preview |
| Scrubber | 44 high hit area, track 8, one segment per scene (flex = seconds), knob 18 | transport |
| Field | min 48, radius 14, padding 12 / 14, 15 / 1.5 | narration, search |
| Cell | min 52, radius 14 | chapter, layout, subtitles |
| Picture tile | radius 16, 16:9, two lines of credit | picker |
| Sheet | radius 30 top (`--radius-sheet`); side panel 400; form sheet 610; detents on phone | Look and feel, picker |
| Toast | min 48, radius 24, Undo 44 high | deleted, discarded, published |
| Banner | radius 16, `--danger-container`, icon plus bold line plus 14 secondary | render failed |

Type scale (web px, iOS role, Android role): title 20 / 700 (Title 3, titleLarge); headline 15 to 17 / 600 (Headline, titleMedium); body 15 / 1.5 (Body or Subheadline, bodyLarge); label 14 / 600 (Footnote semibold, labelLarge); caption 14 on web and 13 on phones (Footnote, bodySmall, never below 13).
Spacing: 4, 8, 12, 16 (phone gutter, `DesignTokens.Space.gutter` is 20 on iOS and 16 is used inside cards), 20 (inspector, sheet margin), 24, 32.
Radii: 12 / 14 field and thumb, 16 row, 22 card and video, 30 sheet, pill.
Colour (light and dark from the existing tokens): `--background`, `--surface`, `--surface-2` (fields, cells, segmented track), `--surface-3` (skeleton), `--outline`, `--text`, `--text-secondary`, `--primary` (selection, focus), `--primary-container` (selected row), `--success` (Published), `--warning` (Unsaved, Edited), `--danger` (errors, delete), new `--stage-bg`.
Motion: press and hover 120 ms (`--dur-press`), select, chip and segmented 200 ms (`--dur-select`), row insert and delete and toast 280 ms (`--dur-insert`), sheet and side panel 380 ms spring (`--dur-sheet`; iOS `.spring(response 0.35, dampingFraction 0.86)`), reduced motion cross-fade 120 ms (`--dur-reduced`), progress determinate.

## 5. Backend and server work the design would need (kept separate: not in the client slices)

| # | Ask | Why | Size |
|---|---|---|---|
| B1 | `set_meta visual_style` (auto, editorial, documentary, social) and `motion_style` (calm, dynamic) in `edits.apply_ops`, re-assigning overlays (`style_plan`) for the edited plan; `capabilities` already says availability | Style and Animation rows in Look and feel (R426) | M, 1.5 d |
| B2 | `final.n` (publish ordinal) and `final.at` (time) in `editor_get`; `revert_to_published` (restore the plan of `final_rev` as a new revision, free) | "Published · version 2 · 3 Dec"; "Discard" semantics (D19, D20) | M, 1.5 d |
| B3 | per-scene `t0/t1` and posters for the **draft** render | scrubber exactness and thumbnails for edited scenes | S, 1 d |
| B4 | on-demand image search (`search_images {id, query}` returning candidates now) | picker without waiting for the next preview | M, 1.5 d |
| B5 | candidate thumbnails copied to our bucket (and a `page_url` for the licence link) | stops broken hotlinks (D2 root cause) | S, 1 d |
| B6 | audio sample URL per `music_tracks` entry; list of voices per language in `editor_get` | audition and a voice picker | S, 1 d |
| B7 | `duplicate {id}` op that keeps the scene's media (no re-make) | cheaper, faster duplicate; today it is an `insert` priced like a new scene | S, 0.5 d |

None of these blocks W0, W1, W2, W3, A1, A2, I1, I2.

## 6. Phase 2 plan (builder slices, in order)

Effort is builder-days (one agent session working a day). Rules that apply to every slice: tests through `scripts/record_test_run.py`; no live model, speech, image or render call (USD 0; saved plans and invented fixtures only); push to main after each slice; mobile builds one at a time (16 GB Mac); keep every accessibility identifier and test tag.

### Slice W0: web P0 quick fixes (can ship alone) , 1 day

**Status (3 Dec 2026): built and merged, tracker row R429-W0.** Decisions taken while building: the Draft tab reads "Draft" (or "No draft yet" and disabled), the other "Published", no revision number anywhere (the version label waits for W2); `diagram` is "Steps" as in 3.14 and the server type `steps` is "Numbered steps" so no two chips read the same; a silent pause shows "Silent pause · N s" and no narration box (words typed into it are not possible on web yet); the running-edit overlay now sits inside the frame-shaped stage. Tests: `lib/sceneKinds.test.ts` (compares with the backend source), `lib/editorW0.test.ts`, `components/pictureTile.test.tsx`; browser check with invented fixtures and screenshots recorded as `--manual` evidence (`editor-w0-browser`). Kept: `diffOps`, 40-ops cap, 409 stale revision, test tags.
D1 to D6 plus the wording that needs no layout change. Files: `frontend/src/components/Editor.tsx`, `SceneForm.tsx`, `lib/editor.ts`, `lib/editor.test.ts`, `i18n/app-player.en.json`, `app-player.es.json`, `styles/app.css` (editor block), new `lib/sceneKinds.ts` and `sceneKinds.test.ts`.
- `sceneKind(type)`: label key, icon, `editable` (true for the 8 forms) for every server type; unknown type falls back to "Scene". Labels in plain words (Picture, Map, Video clip, Key number, ...); add the keys to both locale files.
- Silent pause support (`silent`, `hold` on `Beat`; skip the word check; send nothing for narration of a silent beat).
- Picker tile: reserved box, skeleton, `onError` tile, generic alt, credit line.
- Preview tab: Published by default when no draft; Draft disabled with "No draft yet"; label "Published".
- `--ar` from `plan.frame.aspect` on `.editor-video`; poster from the selected scene.
- Read-only layout for unknown types; no `changeType` for them.
- Wording only: "Photo to search for" -> "Describe the picture", "Choose a different photo" -> "Find another picture", "Visual" -> "Layout", "Big number" -> "Key number", "Published (r1)" -> "Published", "Revision {rev}" tooltip removed.
- Tests: vitest `sceneKinds` (every server type has EN and ES labels: the list is a static array copied from the backend and checked against `catalog.test.ts` parity), `validateBeat` with silent beats, `showUrl` choice, picker tile states (component test), i18n parity.
- Risks: low. Do not change `diffOps` behaviour for existing ops. `catalog.test.ts` must stay green.

### Slice W1: web foundation (state model, history, quote, data) , 3 days

Files: `lib/editor.ts` (+ types `frame`, `poster`, `captions`, `music`, `music_tracks`, `limits.seconds`, `silent`, `hold`, `words`), new `lib/editorState.ts` (derived state per section 3.3), `lib/editorHistory.ts` (undo and redo), `lib/editorQuote.ts` (debounced quote, token, `price_changed`, `insufficient_credits`), `lib/editor.test.ts` and new tests, i18n.
- `diffOps` additions are additive: `set_meta captions`, `set_music`, `insert` for duplicate and silent pause, a guard for the server limit of 40 ops (more: the primary button says "Too many changes at once. Preview first." and splits are not attempted).
- Tests: state derivation table (every row of 3.3), history (50 steps, redo, reset after render), quote flow (token, `price_changed`, `edit_quote_required`, 402), `diffOps` for the new ops, saved fixtures (an invented plan JSON in `frontend/src/lib/fixtures/`).
- Risks: **regression of publish and the leave guard**; keep `postEdits` signature compatible; quote calls must not count against `EDIT_DAILY_LIMIT` (they return before `usage.consume`, verified in `editor_apply.py`). Flip nothing on the server.

### Slice W2: web desktop redesign , 5 days

Files: split `Editor.tsx` into `components/editor/` (`EditorShell`, `Toolbar`, `SceneList`, `SceneRow`, `Stage`, `Scrubber`, `Inspector`, `PicturePicker`, `LookSheet`, `CommitBar`, `AddSceneSheet`, `Toasts`), `SceneForm.tsx` kept and restyled, `Player.tsx` (an imperative `seekTo`, `onTime`, `onPlayState`, optional `poster`; no change for the watch page), `styles/editor.css` (new, tokens only, replaces the editor block in `app.css`), `lib/shortcuts.ts` (editor map), `components/app/Shortcuts.tsx` (list), i18n, new token `--stage-bg` in `tokens.css` and `tokens.test.ts` (contrast).
- Everything in sections 3.4 to 3.12, desktop layout 3.2. Look and feel shows only the rows the backend supports (Style and Animation hidden until B1).
- Tests: vitest component tests per piece (row, stage frame math for four aspects, scrubber segment math, commit bar for every state, picker tile states), axe-style accessibility checks as in `app.test.tsx`, keyboard map test; **screenshot check**: a Chrome-headless script (the pattern of `docs/design_bar/src/shoot.sh`, no new dependency) renders the fixture plan at 1440 x 900 light and dark in the states of the mockups and compares with the baselines at a tolerance; record as `--manual` evidence with artifacts.
- Risks: Player changes must not alter the watch page (guard with the existing `player.test.tsx`); drag reorder needs a keyboard equivalent; polling (3 s) and `refresh(true)` must still replace the working copy after a render; do not break `leaveGuard`.

### Slice W3: web tablet and phone , 3 days

Files: `styles/editor.css` (layouts), `components/editor/SheetBottom.tsx`, `SceneStrip.tsx`, `lib/viewport.ts` (`visualViewport` keyboard inset), tests.
- Layouts 3.2 for 600 to 1199 and below 600; bottom sheet with detents (peek, medium, large) by pointer drag and by tap on the grabber; scene strip; keyboard lifting; safe areas.
- Tests: viewport tests (390 x 844, 834 x 1194) with the screenshot script; reduced-motion test; 200% text zoom check.
- Risks: iOS Safari `visualViewport` quirks; test in a real phone browser once (not available headless).

### Slice A1: Android model, state and quote , 3 days

Files: `core/Editor.kt` (`EditorDiff`: `insert`, `set_meta` mood and theme and captions, `set_music`; snapshot fields `frame`, `music`, `music_tracks`, `limits.seconds`), `ui/EditorViewModel.kt` (state of 3.3, history, quote with token, `price_changed`, 402), `strings.xml` and `values-es`, tests `EditorTest.kt`, `EditProgressTest.kt`, `ScenePreviewTest.kt`, new `EditorStateTest.kt`, `EditorQuoteTest.kt`.
- Risks: `testTag`s (`previewButton`, `publishButton`, `beatRow`, `narrationField`, `titleField`, `captionsToggle`) and the fake server in the debug build must still work; R260 poster chase must keep working.

### Slice A2: Android UI , 5 days

Files: `ui/EditorScreen.kt` (split into `EditorScaffold`, `SceneList`, `Stage`, `SceneSheet`, `PicturePickerSheet`, `LookAndFeelSheet`, `CommitBar`), `ScenePreviewUi.kt` (stage uses ExoPlayer seek to `t0`), `Theme.kt` (stage tone), strings, tests.
- Section 3.13 Android; predictive back; `WindowSizeClass`; TalkBack custom actions; font scale.
- Tests: JVM unit tests for state and strings; Compose tests only where the emulator is not needed (Robolectric) or a Roborazzi/Paparazzi image test (a decision for the lead, not built before: the emulator is documented as unusable); record manual device checks.
- Risks: **mobile build is heavy**: one at a time. Predictive back needs `android:enableOnBackInvokedCallback`.

### Slice I1: iOS model, state and quote , 3 days

Files: `Packages/VideoMKCore/.../Editor.swift` (posters, `frame`, `insert`, meta ops, quote), `EditorModel.swift` (state, history, quote), `Strings/Localizable.xcstrings`, `Tests/VideoMKCoreTests/EditorTests.swift`, new `EditorStateTests.swift`. iOS gets scene pictures here (R260 follow-up).
- Risks: `VideoMKCore` is a package: `swift test` runs without a simulator; keep accessibility identifiers.

### Slice I2: iOS UI , 5 days

Files: `EditorView.swift`, `BeatEditorView.swift`, new `EditorStage.swift`, `ScenePickerSheet.swift`, `LookAndFeelSheet.swift`, `EditorCommitBar.swift`, `Theme.swift` if a stage tone is needed, `VideoMKUITests/VideoMKDesignBarUITests.swift` (screenshots of the states in the debug fake server).
- Section 3.13 iOS; iPad `NavigationSplitView`; Dynamic Type to AX3; swipe actions; haptics; shake to undo.
- Tests: `swift test` for the model; one UI-test run at a time with screenshots (`VMK_DEBUG_*` fake data); record manual.
- Risks: heavy build; `.sheet` detents and the keyboard; `AsyncImage` cache (use `CachedImage`).

### Order and effort

| Order | Slice | Platform | Days | Depends on |
|---|---|---|---|---|
| 1 | W0 | web | 1 | none, ships alone |
| 2 | W1 | web | 3 | W0 |
| 3 | W2 | web | 5 | W1 |
| 4 | W3 | web | 3 | W2 |
| 5 | A1 | Android | 3 | W1 (strings and state table fixed) |
| 6 | A2 | Android | 5 | A1, W2 for visual reference |
| 7 | I1 | iOS | 3 | W1 |
| 8 | I2 | iOS | 5 | I1, W2 |
| | **Total** | | **28** | |

With three builders in parallel after W1 (web, Android, iOS) the calendar time is about three weeks; with the Mac limit of one mobile build at a time, A2 and I2 run one after the other. Backend B1 to B7: about 8 days, not blocking.
**Before `edit_pricing_on` is switched on in any stage:** W1, A1 and I1 (the quote and token plumbing) must be live on the clients people have installed. Until the apps ship, keep the knob off for mobile users (or accept that mobile Publish shows the server message).

### Regression risks for existing flows

| Flow | Risk | Guard |
|---|---|---|
| Publish and the credit quote (R264) | a client that does not send `price_token` breaks when pricing is on; a client that quotes on every keystroke loads the launcher | W1, A1, I1 first; debounce 800 ms and cache by ops fingerprint; quote returns before the daily counter |
| Fix a word (R406) | the editor page and `FixWordSheet` share `postEdits`, `ApiError` and the 409 handling; recording-led videos answer 409 `not_editable` | keep both unchanged; test: opening the editor on a recording shows the plain message and a link to the video menu |
| Scene edit and stale revisions | `base_rev` conflicts (409) must keep the person's edits | keep `refresh(false)` on 409; test with the fixture |
| Edit workflow polling | a finished render replaces the working copy (`refresh(true)`) and must reset history, selection and the state chip | state derivation tests |
| Server limits | 40 ops per call; 400 `edit_too_long`; `limits.max_beats` | explicit messages, tests |
| Posters (R260) | lazy poster generation up to 8 per call (`posters.pending`); Android chases them | web and iOS reuse the same "ask again" rule (1.5 s, 8 times) |
| Accessibility ids and tags | UI tests rely on them | list kept in each slice |
| Spanish length | +30% text | mockups include ES (`*_es.png`); tests at the longest strings |

## 7. Open questions for the owner

1. **Publish without a preview.** The apps allow it, the web does not. Recommendation: allow everywhere from the overflow menu, preview-first as the default.
2. **Style and Animation in the editor** need a backend op (B1). Before launch, or after? Recommendation: after; Create already has them.
3. **Wording:** the Create sheet says "Motion: Calm, Dynamic"; you said "Calm, Rich". Which word? The mockups use Calm and Dynamic to match Create.
4. **Version label:** accept "Published · version N" with a help line now, or wait for the publish ordinal and date (B2)?
5. **Revert to the published version** (B2): wanted? Without it "Discard" only drops edits made since the last preview.
6. **Duplicate cost:** duplicating a scene is priced like a new scene today (B7 would make it free). Acceptable?
7. **Voice picker** in the editor (needs B6): in scope now or later?
8. **Guided forms** for Diagram, Chart and Timeline (rows instead of text formats): a separate project; keep the text formats for now?
9. **Edit pricing:** when does `edit_pricing_on` go live? It dictates the order W1/A1/I1 versus everything else.
10. **Stage tone:** neutral light in light mode (this design) or always dark like a cinema?
11. **iPad and Android tablets** at landscape: three panes now (slice cost +2 days each) or two panes first?

## 8. What was not verified

Everything is read from code and mockups; nothing was run against QA or prod and no app was built. D5 (wrong select value for unknown types) is reasoned, not seen in a browser. The state of the knobs `edit_pricing_on`, `edit_length_rule_on` and `visual_style_on` on QA and prod was not read (no live calls). The behaviour of `Player` seek by scene (`t0`) was not tried: `poster.t0/t1` are documented in `scene_posters.public_view`, not exercised. Numbers shown for credits in the mockups are illustrative.

## 9. Pointers

- Code read: `frontend/src/components/Editor.tsx`, `SceneForm.tsx`, `Player.tsx`, `lib/editor.ts`, `lib/fixWord.ts`, `styles/app.css` (editor block), `styles/tokens.css`; `mobile/android/.../ui/EditorScreen.kt`, `EditorViewModel.kt`, `core/Editor.kt`; `mobile/ios/VideoMK/EditorView.swift`, `BeatEditorView.swift`, `EditorModel.swift`; `backend/lambdas/engine/handlers/editor_get.py`, `editor_apply.py`, `edits.py`, `scene_posters.py`, `common/edit_pricing.py`.
- Docs relied on: `docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md`, `docs/EDIT_SCENE_PREVIEWS_2026-11-30.md`, `docs/EDIT_PUBLISH_PROGRESS_2026-11-30.md`, `docs/FIX_A_WORD_R406.md`, `docs/STYLE_ROW_R426.md`, `docs/DESIGN_BAR_2026.md`, `docs/MUSIC.md`.

## 10. Mockups (scratchpad, not in the repo)

Folder: `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/editor_r429/`
- `index.html`: review page (mobile friendly, light and dark), images in `jpg/`; `png/`: full-size PNGs; `html/`: the static pages; `src/`: the generator (`run_all.sh` rebuilds everything with headless Chrome).
- Desktop 1440 x 900, light and dark: `desktop_{selected,narration,picker,look,previewing,ready,published,error,invalid}_{light,dark}.png`.
- Phone 390 x 844 (rendered at 2x), light and dark: `phone_{...}_{light,dark}.png`. Tablet 834 x 1194: `tablet_{selected,narration,picker,look}_light.png`, `tablet_selected_dark.png`.
- Variants: `desktop_selected_light_169.png` (16:9), `desktop_narration_light_es.png`, `phone_{narration,selected}_light_es.png` (Spanish), `board_aspects_{light,dark}.png`, `board_platforms_light.png` (iOS, Android, web phone), `board_specs_{light,dark}.png` (component inventory).
- The "backend" tag on the Style and Animation rows is a design note: it is not part of the product UI.
- All content is invented (a video about harbours, drawn pictures, made-up creator names); no real person, no owner data.
