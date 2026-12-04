# Background picker (R485): the creator chooses the background, next to the characters

Owner, 3 Dec 2026: "In the UI, people can select characters; people should be able to select also the backgrounds, and it could be a custom background as well."

Status: **live in production on 4 Dec 2026, commit `b1c0d34c`** (R488, `docs/BACKGROUND_LIVE_R488.md`): back end deployed, `stage_background_on` true in production, web app published. "My own picture" stays off on every stage (`custom_background_on`; its price line is not settled). On QA the picker is on by the stage default. The mobile apps carry the code but were not built. Spend: USD 0 (no model, speech, image or render-service call).

## 1. What the creator can choose today (found in the code)

| Platform | Where | Request fields |
|---|---|---|
| Web | Look pill and Characters pill (`frontend/src/components/app/LookPicker.tsx`, rules in `lib/looks.ts`); with the `createV2` flag, the Look section of `SettingsSheet.tsx` | `look` (auto, real, whiteboard, cartoon), `cast` (1 to 3 ids, only for cartoon), `extras` (`board`), `ingredients`, `sketch_style`, `theme` (Colors) |
| iOS | `LookPickerSheet.swift` (Look sheet, Characters sheet), `VideoSettingsSheet.swift`; model `VideoMKCore/LookChoice.swift`; body `GenerateBody.swift` | the same; plus a "Background" chip row that is something else: a phrase for a MOVING background added to the prompt (`backgroundWish`) |
| Android | `ui/LookPicker.kt`, `ui/VideoSettingsSheet.kt`; model `core/Looks.kt`; body `core/GenerateBody.kt` | the same as iOS |
| Back end | `sf_launcher.validate_options`, `common/look_choice.py` | `look`, `cast`, `extras`, `presenter` (legacy) |

Before this work a backdrop had **no request field**: the plan step chose it by catalog search (`engine/art_direction.stand_backdrops`) and wrote `props.backdrop` on every character scene. The five presenter backdrops (R437) are catalog items behind `presenter_backdrops_on`; their pictures ship with the engine code.

The apps' text exists in **English and Spanish only**, on every platform and on the server (the nine languages are narration languages). All new strings are in both.

## 2. What the creator sees now (web)

A **Background** pill beside Look and Characters. It opens one surface (a popover on a wide screen, a bottom sheet on a phone):

* **Automatic** (default): nothing is sent; the video is exactly today's.
* **Office, Glass meeting room, Home office, Loft, Studio**: small pictures with names, drawn in the frame shape of the video (a vertical video shows the vertical picture).
* **My own picture** (only where the knob is on, section 5): "From this device" or "From your library" (the existing My media picker). Remove puts it back to Automatic.
* One line says honestly what the chosen look does with it: behind the characters (Cartoon); softly behind the text scenes (Real, no characters); nothing (Whiteboard: it draws on its own paper).
* A **preview** in the frame's shape: the background, a board where the stage hangs it, and the chosen character where the stage puts the feet. An own picture is drawn whole over a blurred copy of itself. It is a layout preview made in the browser, not a render.

Accessibility: one radio group with one tab stop (arrow keys move, Space or Enter chooses, Escape closes and returns the focus to the pill); every tile has a name; messages are a polite live region; three tiles a row at 360 px; colours are theme tokens only (dark mode follows).

Characters and backgrounds are independent: any cast on any backdrop (a test stands one to three characters on every backdrop and on an own picture in the four shapes).

## 3. The request field and the Creative Brief

`backdrop` on `generate`, on `options` of `brief` and on the price check:

```
absent | "auto"                                       Automatic: nothing stored
"office_bright" | {"id": "office_bright"}             one of: office_bright, meeting_glass, home_office_cosy, coworking_loft, studio_neutral
{"id": "custom", "media": "<16 hex>", "from": "upload" | "library"}   the creator's own picture
```

* `capabilities.looks.backdrop`: `{param, default, available, title, note, auto, options[{id, label, thumbnails{shape: data URI}}], custom{available, label, note, min_short_side, soft_short_side, max_bytes, counts_as_attachment, safe}, stage{shape: {ground, figure, board}}, extra_credits: 0}`.
* Validated by the launcher (`common/stage_background.parse`): an unknown value is a 400, never ignored.
* **Creative Brief** (`common/creative_brief.py`): the field `backdrop` (values: the five ids and `custom`), source `form`. There is no reader of the request's words for it. The engine reads the choice from the brief (`stage_background.chosen`); while `creative_brief_on` is off it reads the same typed option.
* **Enforced by code** (`engine/stage_backdrop.py`): the choice becomes ONE catalog scene of the video's shape (`office_bright_9x16`); the art direction's stand backdrops become that one scene, so every character scene stands on it (`art_direction.policies` -> `enforce`), checked by the stored ground and stage plan. The plan keeps a record `stage_background` and the delivery record gets one line (applied, or adapted with the reason).
* **No characters**: the engine has no sharp still behind text scenes. The picture goes behind every title-like scene through the tested text backdrop (blurred, capped at a third of white, so text contrast holds by construction). Scenes that show a picture or clip keep it full screen. Whiteboard videos and recording-led videos show none; the delivery record says so.

## 4. A creator's own picture

* **Upload**: from the device it uses the Create upload road (`POST uploads`, the same preparation as an attached photo: upright, at most 2048 px, JPEG, no metadata, 10 MB). From My media it is a library picture (the library already refuses the same file twice, so no duplicate can be stored). It is not listed in `media`: it is the background, not a story picture, and a video with only a background picture is not treated as "made from photos".
* **Safety**: there is no upload-time screen for photos in this product; the photo review runs in the plan step. The background picture gets that same review (`engine/usermedia.analyze`, one call) before it is used. Flagged: not used, Automatic, a line in the delivery record.
* **Size**: short side under 360 px is refused with a message, in the app before anything is uploaded and again on the server; under 720 px it is used with "may look soft".
* **Fit** (`stage_backdrop.fit`, one composed picture per shape, the R437 sizes): never stretched, never cut. The picture is placed whole inside the middle 88 % of the frame, which is always on screen (the stage draws a backdrop larger than the frame and pushes in; an own picture's motion is reduced so this holds from the first frame to the last), over a blurred, darker, less saturated copy of itself, with a feathered edge. Then, on the neutral studio's stage geometry: a light calm where a board hangs, a soft darker floor under the feet row, toning down until the board paper keeps 1.30 : 1 against the median behind it, a soft vignette, a calm patch under the pinned watermark rectangle. A photo with faces is therefore shown whole (no face detection, no crop).
* The composed picture is stored with the video (`<video>/assets/stage_bg/<scene>.jpg`); the upload copy is deleted.

Review sheets: `docs/media/r485/stage_stills.jpg` (human presenters on two backdrops and on an own picture, four shapes, local render) and `docs/media/r485/fit_sheet.jpg` (a wide strip, a tall photo, a square, a low-resolution photo, a same-shape photo in the four shapes; the magenta line is the sample's own edge).

## 5. Credits, cost, switches

* The five backdrops: **no extra credits, no paid call** (they ship with the code).
* **An own picture needs one paid call** (the photo review, a small vision call, order of USD 0.001 to 0.004). Under the R358 rule this was stopped for the lead: the knob `custom_background_on` is **off on every stage**. What is built and tested: the picture is counted as **one attached picture** in the price (`quote_api.collect_facts`, the existing attachments rule: the first 20 are free, then one credit per 7). Open for the lead: confirm that rule, and add the margin-report line.
* Knobs (`common/plans.py`): `stage_background_on` (the picker; default follows `PLANS_PRESENTER_BACKDROPS_DEFAULT`: on QA, off in production; a stored value wins) and `custom_background_on` (default off). `plans_admin.py config set stage_background_on true|false --stage <qa|prod>`.
* With no choice nothing changes: no new key in a plan or a timeline (calm pins green).

## 6. Mobile (code written, not built)

* **iOS**: `VideoMKCore/Backdrop.swift` (capabilities, choice, rules), `CreateModels.swift` / `Models.swift` (form, options, queue), `GenerateBody.swift` (`backdrop`), `VideoMK/BackdropPicker.swift` (tiles), shown in the Characters sheet (`LookPickerSheet.swift`) and the Look section (`VideoSettingsSheet.swift`); strings in `Localizable.xcstrings` (en, es); `BackdropTests.swift` (9 tests, run with `swift test`).
* **Android**: `core/Backdrop.kt`, `core/Models.kt`, `core/CreateModels.kt`, `core/GenerateBody.kt`, `core/CreateQueue.kt`, `core/OptionsRules.kt`, `ui/BackdropPicker.kt`, shown in `ui/LookPicker.kt` (Characters sheet) and `ui/VideoSettingsSheet.kt`; `res/values*/strings_backdrop.xml`; `BackdropTest.kt` (written, **not run**: Gradle was not started).
* The row is called **"Background picture"** on mobile because both apps already have a "Background" row (the moving-background phrase).
* Not on mobile yet: "My own picture" (the model supports it; the picker UI does not offer it) and the preview. The app targets were not compiled (one mobile build at a time; the lead schedules it): expect a first-build fix or two in the SwiftUI and Compose files.

## 7. Known limits

* The web preview is a browser layout, not a render. It was first looked at in a real browser on 4 Dec 2026 (section 9).
* The capabilities answer grows by about 62 KB (20 thumbnails as data URIs).
* An edit of a finished video does not re-run the art direction; the scenes keep the backdrop they were planned with.
* The auto-length suggestion counts an own background picture as one photo (it shares the attachments count).
* A character standing on a creator's photo stands on a soft floor shade, not on a real floor of that photo.

## 8. Tests

`backend/tests/test_background_picker_r485.py` (contract, knobs, launcher, brief, enforcement on adversarial plans in four shapes, own picture review / refusal / fallback, fit rules with the sample pictures, R437 readability measures on white and noise, a local still through the real `Renderer`, the hooks in the shared files); `frontend/src/lib/backdrop.test.ts` and `components/app/backdrop.test.tsx`; `BackdropTests.swift`. Evidence labels are in `test-evidence/` under `r485-*`.

## 9. First look in a real browser (R485b, 4 Dec 2026)

The web app run locally (`astro dev`) against the QA stage (back end of main `a9eed390`), headless Chrome driven by Playwright, signed in as a QA test account. Spend: USD 0. The `generate` and `brief` calls were aborted in the browser (nothing was created); the AI-consent answer was edited in the browser only (the account was not changed). The price check is not a paid call and went through.

**Works** (twelve cases: 1280, 390 and 360 px wide, light and dark, English and Spanish, the four shapes; measures in `docs/media/r485b/measures.json`):

* The pill opens the surface: Automatic and the five rooms; "My own picture" is not there (knob off). Spanish names come from the server (Fondo, Oficina, Sala de reuniones acristalada, ...).
* Three tiles a row at 360 and 390 px, six on a laptop; no text is clipped; the page does not scroll sideways; dark mode follows.
* The preview has the frame's shape (1.778, 0.563, 1, 0.8); the board and the character (Amara) are inside it and the feet are on the server's ground line.
* A room puts `"backdrop": "<id>"` in the body of `generate`, in `options` and `credits_for` of `brief`, and in the price check (QA answered 200). Automatic sends no `backdrop` key anywhere. Escape closes and returns the focus to the pill.

**Fixed** (web only, tests in `components/app/backdrop.test.tsx`, "found in the browser"):

1. A wide video's small pictures were not 16:9: a fixed height cut their sides off (93 x 72 on a laptop). The picture box now is 16:9; tall and square shapes are unchanged.
2. The chosen character was a face floating in the air. It now has a plain body down to the floor row.
3. With the look Real (no characters) the preview still drew a character and a board. It now shows the picture softly behind three lines of text, and says so to a screen reader (new string `create.bg_preview_alt_text`, English and Spanish).
4. On a laptop the surface opens under the card, so the preview appeared below the window's edge and nothing brought it into view (in a phone's sheet: below the fold). Choosing a background now scrolls the preview into view, as the Look surface does.
5. Create scrolled sideways by 6 px at 1280 px (the glow behind the card, older than this work): the rule that keeps the glow inside the page now holds up to 1296 px.

**Remains**:

* The preview always draws a board, also when "Characters explain at a board" is off; and it draws one character when two or three are chosen.
* The small pictures are about 3 KB each, so the preview of a room is soft at laptop size (a preview picture of about 480 px per shape would fix it; it adds weight to capabilities).
* In the Video settings sheet (`createV2`, off in the shipped bundle) the pill has no "Background" heading once a room is chosen; the surface opens over the next section. Looked at, not changed.
* "My own picture" was not looked at in the browser (knob off everywhere); mobile was not part of this check.

Screenshots: `docs/media/r485b/` (`laptop_*` at 1280 px, `phone_*` at 390 px, `phone360_*` at 360 px).
