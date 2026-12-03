# R426: the Style row and the overlay vocabulary (build log of R423 slices 1, 2 and 4)

Owner order, 3 Dec 2026 ("we are going live soon, focus on product quality"; plan: `docs/VISUAL_QUALITY_R423.md` sections 3 and 5, slice list S1, S2, S4). Goal: a no-upload video looks designed, not like text on a wallpaper, and the person can choose the look.
Backdrops under text scenes (R423 S1's picture half) were built first as R424 S3 (`docs/MEDIA_INVARIANT_R424.md`) and are not repeated here. This file records the REST: the typed `visual_style` field, the overlay vocabulary, the planner line.
Spend: USD 0 live (no model, speech, image or render-service call, no video made on QA or prod; local rendering of invented pictures and the saved India plan only).
The three slices (field and title layouts and kickers = S1; glass panel = S2; lower thirds and chapter headers = S4) share one vocabulary file and one assignment file, so they were built and merged together behind ONE knob.

## The request field and the knob

| Piece | What it does |
|---|---|
| `visual_style` (typed, top level) | `auto` (default, stores nothing) \| `editorial` \| `documentary` \| `social`. Validated in `sf_launcher.validate_options` (`common/style_choice.py`); a bad value is a 400 naming the four allowed ones. `reduced_motion: true` (the apps' accessibility setting) is passed on with it. |
| Price | Neutral (no paid call). A named style is bound into the price token like `motion_style` (`style_choice.price_key` in `quote_api.py` and in Create: `vstyle=<id>`; `auto` and absent add nothing, so every request that chooses nothing keeps today's token). |
| Knob `visual_style_on` (`common/plans.py`) | `None` = stage default: `PLANS_VISUAL_STYLE_DEFAULT` set in `plans_feature.py`: **ON on QA, OFF on prod** (same pattern as R424). Runtime: `plans_admin.py config set visual_style_on true --stage prod`, no deploy. It travels in the request's `ai` and is read by the plan step. |
| Knob off | The field is accepted and has no effect (no 400: a client that sent it keeps working); `capabilities.visual_style.available` is false so the apps hide the row; the plan stores nothing; the planner prompt, the timeline and every frame are what they were. |
| `capabilities.visual_style` | `{param, available, default: auto, options: [{id, label, note}] (en, es), reduced_motion_param}`. |
| What `auto` means (`engine/visual_style.py`, no model) | SOCIAL only for a 9:16 short-form video (under a minute, or the shorts / tiktok / reels platforms); EDITORIAL for LinkedIn and X and for the news, finance, health, biography, comparison, deck, recap and product content types (`plan["skills"]`); DOCUMENTARY for everything else. A style the person named is never changed. Decided in the plan step (`visual_style.for_request`) and stored in the plan as `visual_style`, so the timeline, every render and every later edit keep it. |
| Reduced motion | Always wins over motion, never removes the style: `plan["reduced_motion"]` makes every overlay `calm` (drawn at rest, only fading; nothing slides). |
| Looks | Only the footage look with the paper board (`backdrop_plan.applies`): a whiteboard, cartoon, neon or night video draws its own sheet and gets no overlay. The person's own photos and clips are never labelled or covered. |

## The overlay vocabulary (`engine/overlays.py`, assigned by `engine/style_plan.py`, drawn from `props.overlay`)

| Element | Where | Editorial (restrained) | Documentary | Social |
|---|---|---|---|---|
| Title layout (title scene over its R424 backdrop) | replaces the centred title | left: kicker pill, title, accent rule, subtitle, bottom left | the same | pop: capitals, centred, last line on an accent chip |
| Kicker / label | stat, counter, quote, definition (en, es) | small pill ("Key number") | the same | none |
| Glass panel | bullets, checklist, ranking, steps, versus with at most 5 items, over a backdrop | frosted dark panel behind the list | the same | none |
| Lower third | image and clip scenes, from the planner's `alt` (and a `place` / `date` when the scene has them) | one quiet strap, at most one per 25 s | accent-bar strap, one per 12 s | accent chip, one per 8 s |
| Chapter header | the scene that opens a chapter (carried to the next scene that can wear it); never on a list, a map or a title | plate, half width, 2.6 s | wide, large type, 3 s | sticker, 2 s |
The planner line (`visual_style.planner_line`, one sentence added to the request part of the beat-sheet prompt ONLY when a style applies) asks for the existing fields: a specific `alt` label per picture and a `chapter` title per part. No extra call, no new field; when the planner gives nothing the overlay for it is absent and the scene is what it was.

Rules proved by tests, not hoped for:
- **Text fit**: every string goes through `engine/text_fit.py` (`fit_block`, `fit_line`, `verify`). The layouts are pure functions (a measure and the frame in, rectangles out); `overlays.problems` proves every rectangle lies inside the safe box (the content box above the caption band, less the platform-button strip) for 4 aspects, captions on and off, long sentences, one very long word, CJK, emoji, Cyrillic, Spanish accents and capital runs, every style, every frame of the entrance.
- **Contrast**: text sits on a dark glass (lower third, plate, kicker 0.78; panel 0.72) over the WORST picture (pure white shows through at 1 - alpha): white ink 9.4:1 and soft ink 7.2:1 on the strap, 7.5:1 and 5.8:1 on the panel. Chips and stickers take the ink (white or near black) that reads at 4.5:1 on their own colour. Measured on drawn pixels over a pure white canvas.
- **Positions**: never in the caption band, never above the frame's top margin (below the watermark's corner), never in the right-hand strip of 9:16. The watermark is drawn by the final stage and is not part of a scene's canvas; `test_watermark_r408.py` and the other watermark tests stay green. The captions are drawn after the scene, in the same place.
- **Only adds**: a render with an overlay differs from the render without it only inside the overlay's own rectangle (pixel diff, 3 aspects x 3 styles); a scene without the prop is drawn by exactly the old lines (calm pins byte-identical).
- **Motion**: the engine's one headline motion (opacity and a small settle, a pure function of the scene time, so chunk-parallel renders are identical); dynamic mode renders the overlays too; `calm` at rest.
- **Chunk hash**: the overlay is a scene prop, so it is part of the hash of the chunks it touches and of no other chunk; with the style off the timeline is byte for byte what it was (test strips the overlay and the `visual_style` record and compares).

## Clients
- **Server and web**: done. Web: `capabilities.visual_style` parsed (`lib/create.ts`), `styleRequest` (`lib/createV2.ts`), the quote carries the named style (`lib/quote.ts`), a `Style: Auto / Editorial / Documentary / Social` row in the Video settings sheet (`SettingsSheet.tsx`, only when the server says `available`, one-line note per option, EN/ES), wired in `Composer.tsx` (request, quote key, sheet).
- **Android and iOS: NOT done, follow-up.** The Motion row touches, on each platform, the capabilities model, the choice model and its persistence, the quote and request builders, the view model, the sheet, the strings and the tests (about 8 files each, with a `sendReady` and a "changed count" rule); that is not a simple extension and nothing can be built or run on this Mac in the time (rule: do not build the mobile apps). The contract for them is the web one: read `capabilities.visual_style.available`, send `visual_style` only when the person named one, send `reduced_motion: true` when the device reduces motion, put the same `visual_style` in the quote.

## Review stills (invented pictures, the saved India plan through the real timeline builder and renderer)
`python backend/scripts/style_stills_r426.py --out <dir>` writes `contact_16x9.png`, `contact_9x16.png`, `contact_1x1.png` (columns BEFORE | editorial | documentary | social; rows title, stat, list, picture, clip, chapter) and full-size `full_*` stills. Scratchpad copy:
`/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/style_r426/`. The stand-in pictures prove layout, hierarchy and contrast, not how real stock photographs look under the overlays: judge on 1 to 2 real QA videos before the prod flip.

## Tests
`backend/tests/test_visual_style_r426.py` (74): the field and its errors, price binding, launcher, knob and stage default, capabilities (en, es, endpoint), what `auto` means, the planner prompt (unchanged with the knob off, one line with it on, none for another look), the plan step (moto), label and second-line rules, which overlay each style puts where, byte-for-byte timeline with the style off, determinism, reduced motion, languages, long lists, other looks, existing overlays kept, chapter carried past a list, text fit and safe box for every style x 4 aspects x captions, caption band and corner, contrast on drawn pixels, only-adds pixel diff, every overlay for every style and aspect and frame time, calm at rest, title layout only over a backdrop, dynamic mode, own media untouched, a lower third gives way to the R425 locator inset, watermark and captions untouched.
Web: `frontend/src/lib/styleRow.test.tsx` (9). Calm pins `test_calm_golden_r341.py` and `test_calm_golden_text_scenes_r424.py` stay green, each in its own process.

## Not done, next
- Social's burned-in subtitles are not restyled (bold captions here means the chips, stickers and capital titles); a caption variant is a small follow-up in `scenes/captions.py`.
- A `place` / `date` second line shows only when the scene carries those props; the planner line does not ask for them yet (it asks for `alt` labels); add them to the image element's props when the maps work (R425) lands its place resolver.
- Sub-shots and the motion grammar (R423 S5), per-style stagger of lists, locator inset (R425).
- Prod: `plans_admin.py config set visual_style_on true --stage prod` by the lead, after 1 to 2 QA videos.
- Observed, not changed: the web quote body does not carry `motion_style` although Create binds it into the price token (R341); the new field is carried by both.
