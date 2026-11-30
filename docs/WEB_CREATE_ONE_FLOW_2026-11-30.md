# Web Create: one flow for photos and videos (R250, 30 Nov 2026)

**Status: BUILT, NOT DEPLOYED.** Branch `web-create-one-flow` (from `0ab95a7b`). Web only (`frontend/`), no backend change, no deploy, USD 0 (no model, speech, render or paid call: the browser runs used a mocked API in the page). Spec followed: `docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md` (R242, slice C8), Android behaviour mirrored from `docs/ANDROID_CREATE_C0C2_2026-11-30.md`, server facts from `docs/ONE_FLOW_S0_2026-11-30.md` and `docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md`.

Owner's words that rule this slice: Create is ONE flow that makes ONE video from any mix of photos and videos; no modes, no warnings, no confirmation questions, never the word summary; the prompt directs; every style stays selectable with media.

## 0. Early answer: does the web have video attach, and can it cut in the browser?

Yes to both, so photos, videos of this computer and My media videos all go through the one path.

* A video of this computer goes to the clip API (`capabilities.video_upload.api_url`, `POST video-uploads` slot, direct S3 post, `analyse`). A file within the allowance (`max_bytes` = max(150 MB, 15 MB x seconds) = 225 MB at 15 s) is sent **as it is** and the server cuts `used_seconds`. A file bigger than that, or longer than 10 minutes (the API refuses a longer source), is cut **in the browser** to its first `used_seconds` (MediaRecorder, real time, one at a time; Chrome, Edge, Firefox, Safari where `canTrimInBrowser()`). The number is the server's (`used_seconds`, 15 now); the old constant 5 survived only as a fallback and is now 15.
* **What a whole-file upload from the browser would need from the server** (not built, no endpoint invented): today a Create can only use `used_seconds` of any video, so a 20 minute video is cut to its first 15 s in the tab and nothing else of it reaches the server. To send the whole source the server needs R240 S1: a `video-uploads` slot that accepts a whole source (multipart parts, up to the 20 GB / 4 h of My media, resumable) with a per-source trim `{start_s, end_s}`, and S2 (understanding of long sources) to use it. The browser side is ready to follow: `lib/rawVideos.ts` already does multipart, resumable, 20 GB uploads for My media. **Available today without a server change**: add the file to My media (permanent copy, counts against storage) and attach it from the library; the server still uses `used_seconds` of it.

## 1. What was removed

| Removed | Where |
|---|---|
| The "Add a video" dialog with the notice "only the first 5 seconds are used", the per-clip/batch sound question (no default), the privacy paragraph about 5-second copies, the "which seconds" slider and its sheet | `ClipSheet.tsx`, `LibraryClips.tsx` (`LibraryClipSheet`, `LibraryClipNotes`) deleted; keys `create.clip_sound_*`, `clip_first5*`, `clip_privacy*`, `clip_trim_note`, `clip_choose_first`, `clip_pre_too_long`, `clip_use_line`, `clip_max`, `clip_no_sound_used`, all `create.lib_*` of the sheet |
| Any seconds limit and any cap on videos apart from the total | `MAX_SOURCE_SECONDS` no longer refuses (a long video is cut in the browser, never refused for its length); `clipAllowance` ignores `clips_per_video`; videos and photos fill the ONE total (`plan_max_photos` / `max_photos`, 500 technical) |
| The confirmation before uploading (1 GB or more) in My media | `BigAddDialog.tsx` deleted, `advice()`/`CONFIRM_BYTES` removed, keys `media.v_big_*`; no dialog, sheet or toast asks whether to upload anywhere on the web |
| The clip tile, the notes under the strip (per-clip lines, "Keep in my media" row), Recent clips, Record video rows, the strip's per-item x buttons, the count badge on the attach button, `fitHint` ("About N of your photos fit"), the photo "x of N photos and videos" line | `ClipTile.tsx` deleted; keys `create.add_*`, `photos_*`, `photo_remove`, `recent_clips`, `record_video`, `media.v_keep*`; CSS `.attach*`, old `clips.css` reduced to the failure row My media still uses |
| The look gate with media | `lib/looks.ts`: the gate follows `looks_with_media` (see 2.7); with the flag nothing dims, resets or relabels a look |
| The note "Made from your photos: the Cartoon look is not used..." | `VideosPage.tsx`, `WatchPage.tsx` (making note), `looks.ts` note store (`rememberNote`, `noteFor`, `withNote`) |
| Stale constants | default `used_seconds` 5 -> 15 (`videoClips.ts`, `library.ts`); `library.ts` comment "100 until it has spoken"; `photoLimit.ts` was already 500 (R241). Left on purpose (technical, not caps): `MAX_BATCH = 100` upload slots per request, "about 300 photos per call" of the organizer |
| "summar*" | none was visible in the app catalogues; a guard test now keeps it so (2.12) |

## 2. What was built

1. **One list of everything attached** (`lib/attach.ts`, `lib/attachItems.ts`): photos going up, videos of this computer (read, cut when needed, sent), My media photos and videos, in the **order they were attached**, with one kind of item (`ready / uploading / preparing / waiting / failed`).
2. **Attached area** (`AttachDock.tsx`): a strip of 64 px tiles (duration badge and play glyph on videos, 4 px progress bar, clock for waiting, ring and "!" for failed, a failed tile that can be retried is the button), ONE counter button "75 photos · 22 videos ›" (the cap appears from 90%: "450 of 500", "500 of 500 · Full", the plan's own number when lower), ONE quiet status ("Uploading 61% · Keep this tab open", "Preparing 3 of 40", "2 didn't upload"; polite live region at 25/50/75/100%), at most ONE trailing action ("Try again"), a "+" tile. No warnings, no per-video lines. The three example prompts show when media is attached and the prompt is empty; they type, never send.
3. **Grid dialog** (`AttachGrid.tsx`): "Photos and videos", "97 of 500" from the server cap, All / Photos / Videos with counts, Select (or long press, or Space), Select all (current filter), "Remove N" with "Removed N · Undo" (6 s, no confirmation, no "Remove all"), "2 didn't upload · Try again", arrow keys (one tab stop, roving), Space toggles, Ctrl/Cmd+A, Delete/Backspace removes, Escape closes and focus returns to the counter. Removal is soft until the Undo window ends; Undo restores items at their old places; the upload is cancelled and the uploaded copy of a clip deleted only when the window ends.
4. **Adding**: file chooser (multi-select, pictures and videos together), **drag and drop anywhere on the page** (folders included, "Drop to add" layer), **paste of images** from anywhere on the page. A pick bigger than the room adds what fits and says it once ("Added 120. 500 is the most in one video."; "Your Free plan allows 30 in one video."). The attach menu has exactly two rows ("From your computer", "From VideoMK library"), "Full: N of M" and "Needs a connection" as subtitles. Presentations moved to Options.
5. **Uploads start when an item is attached** (photos 4 at a time, clips 2 at a time, My media videos made ready by the server at once with their first seconds), with progress per item and retry. Create enabled with media and an empty prompt (no text: no request check, no minimum length); tapped while uploads still go it waits by itself ("Starting when your uploads are done." with Cancel) and the tab is protected by a `beforeunload` guard **only** while uploads, a waiting Create or a sending Create are in flight.
6. **"Use the sound of my videos"** (Options, only when a video is attached, default on) is wired to the real fields: `use_audio` of the clip slot (clips already added are sent again with the other choice: `ClipUploader.setSound`, the first copy is deleted) and `sound` of `library_media` (My media videos are prepared again). A video the browser sees has no audio is sent without it.
7. **Look gate**: `capabilities.looks_with_media` (top level, inside `looks`) -> `LooksCaps.withMedia`. With it, 75 photos + 22 videos attached change nothing (browser-verified: 0 dimmed tiles, 0 "Not with photos", a chosen Cartoon is kept). Without it (older server) the old behaviour stays, so the app promises nothing the server does not do. A presentation still decides.
8. **Quote** (`lib/quote.ts`): when `capabilities.quote` is true the price on Create, the time line, the fit line and plan-limit issues come from `POST .../videos/quote` (debounced 400 ms, the answer of a replaced request is dropped and the request aborted, the last good value stays, silent fallback to the local price unless `pricing.quote_required`: then "…" while loading and no number if it failed). `declared` carries what is still uploading. Create sends `price_token` (only the token of the request on screen) after flushing the quote; **409 `price_changed`** is handled in place: the button shows the new number, one calm line ("The price is now 9 credits. Tap Create to continue."), a fresh quote is asked, the next tap sends the new token. Time line: `eta_seconds.high`, nothing under 3 minutes, 3-10 min whole minutes up, 10-60 next 5 min, 1 h+ next 15 min, "Takes about 12 min. You can leave the app." Fit line: "That's a lot for 4 min. Some won't make it in. [Use 6 min]" (the button only for a length the plan makes and that is a preset). Plan limits: the server's own sentence plus "See plans" when it can upgrade; "You need N credits and have M." plus "Get credits". Local price menu details are hidden when the quote is required.
9. After completion the video page shows the server's `left_out_line` as one quiet line under the title (only when something was left out).
10. **Library picker**: videos select like photos (All / Photos / Videos), no message on selecting a video, "Select all N", "Add N", "Room for N more", an item already attached is not taken twice.
11. **Accessibility**: roles and labels (strip is a focusable list, tiles read "Photo 3 of 97" / "Video, 0:14, uploading 72 percent" / "Video, 0:20, did not upload. Press to try again", counter button, grid listbox with options and `aria-selected`, status live region), visible focus rings, targets at least `--min-touch`, no horizontal scroll at 320 px, 640 px (200% zoom of 1280) and 200% text, dark and light, reduced motion (CSS: progress bars and the drop layer stop animating).
12. **Guards**: `src/i18n/oneFlow.test.ts` scans every app catalogue (EN and ES) for `summar*` / `resum*`, the removed copy, "not used / set aside", upload questions, and that every `cx.*` key exists in both languages and is used.

## 3. Deviations from the spec, and why

| # | Spec | Built | Why |
|---|---|---|---|
| 1 | Attach menu in its own layer, 8 dp above the button, scrim, bottom sheet at 200% | The existing accessible popover (two rows, subtitles) | The old hint card inside the composer is gone, but the popover primitive is shared by the pills; a scrim/sheet variant is a separate slice |
| 2 | Tap a photo opens a viewer; tap a video opens the video sheet with Trim | Tiles are not tappable (a failed one retries); no Trim | Web has no viewer in Create; trim of any length needs server S1 (see 0) |
| 3 | "Keep in VideoMK library" inside the video sheet | Dropped | It lived in the old notes row; the library can be fed directly from My media (whole file). Regression to note |
| 4 | Create before uploads end: row appears at once with "Uploading N%" | Create waits in the tab (queued, cancelable) and then goes | The server needs ready ids; a browser cannot upload in the background |
| 5 | Length chip "Auto · about N min" | Presets as today | The quote has `suggested_minutes`, no `auto_minutes` |
| 6 | Fit line only when the length was chosen by the person | Shown whenever the server says it does not fit | The web has no Auto length, so the length is always the person's |
| 7 | Library picker: album chips, "Select all" up to the room, tiles dim at the room | Search, month sections, All / Photos / Videos, "Room for N more"; no dimming | The existing web picker has no albums; the cap is still enforced (the selection stops at the room) |
| 8 | Remove the look-gate strings on every client | Kept behind the missing flag | Prod does not have M0 yet; delete `LookOption.with_photos` use, `create.pick_not_photos`, `create.pick_reset_photos` when `looks_with_media` is true in prod |
| 9 | Wi-Fi hold, "Use mobile data", resume after reload | None | Spec 3.6: no Wi-Fi mode on web; a closed tab ends the uploads |
| 10 | Video length limits with the number (3.11: too big, too long) | One line per failed tile (reason in the tile label and tooltip) | No limits other than the total exist on the web now |

## 4. Tests

* `npx vitest run` in `frontend/`: **782 passed in 52 files, 0 failed** (base 715 before R241; R250 removed the tests of the deleted dialog, tile, notes, big-add and sheet and added the rest). New: `attach.test.ts` (35: counter, cap text, status, announce keys, intake and caps, paste and drag filters, grid selection, remove and Undo, tile labels, eta rounding table, fit line, empty-prompt rules), `quote.test.ts` (21: parse, request, state machine, button price, debounce and stale cancel, flush, 409, capabilities flags, `price_changed` outcome), `clipPrep.test.ts` (14: no-question video path, cut by the server's seconds, sound switch re-making, the three item sources, `left_out_line`), `attachDock.test.tsx` (14: dock and grid markup for 97 items and every state), `i18n/oneFlow.test.ts` (10: guards), look gate (4 in `look.test.tsx`), `videoClips.test.ts` (cap, `prepPlan`, default 15).
* Browser runs (Chrome via Playwright against `astro dev`, API mocked in the page, USD 0): `docs/media/r250/behaviour_checks.json` holds what was measured: counter text, estimate "Takes about 15 min..." for 700 s, 97 options in the grid, keyboard selection (3 by arrows and Space), select all videos = 25 selected, remove -> "72 of 500", Undo -> "97 of 500", focus back in the grid, Escape closes and focus returns to the counter, menu rows, picker with videos (no message), 409 flow (15 -> 9, token sent twice), drop layer, a real drop event of 3 pictures ("3 photos"), a paste of 3 pictures ("6 photos") and a text paste left alone, sound switch only with videos, uploads (progress, 2 failed tiles after the automatic retries, "2 didn't upload" + Try again, `beforeunload` guarded while busy and not when idle, retry ends at "10 photos"), Create with an empty prompt sends `prompt ""` with 10 media and the token, queued Create ("Starting when your uploads are done." then sent), no horizontal scroll at 320 / 640 / text 200%, look picker with media (0 dimmed with the flag, 2 "Not with photos" without it).
* Recorded with `scripts/record_test_run.py` (see `test-evidence/`): labels `r250-web-vitest-full`, and the manual `r250-web-browser-checks`.

## 5. Screenshots (`docs/media/r250/`, 1280 and 400 px, dark and light, each under 300 KB) against the mockups (`docs/media/r242/`)

| Shot | Mockup | Matches / differs |
|---|---|---|
| `r250_01_create_empty_*` (4) | 01 | Matches: prompt, three chips, attach, mic, Options, Create (grey). Differs: the web keeps its own header, first-run example chips under the card and the balance line |
| `r250_02_create_75p_22v_*` (4) | 02, 13, 17 | Matches: strip of 97 tiles in attach order with duration badges, "75 photos · 22 videos ›", estimate line, normal chips, Create with the quote's price, three example prompts (desktop: above the strip, mockup 18). Differs: examples sit above the strip, not in an inspiration zone |
| `r250_03_grid_*` (4), `03b` selected, `03c` removed + Undo | 05, 14 | Matches: title, "97 of 500", All 97 / Photos 75 / Videos 22, tiles with badges, "N selected", Select all, Remove N, "Removed N · Undo". Differs: select circles drawn on tiles only in selection mode as specified; no Wi-Fi-off tile (web) |
| `r250_04_library_picker_videos_*` (4), `04a` attach menu | 06, 03 | Matches: "VideoMK library", All / Photos / Videos counts, videos select with a check, "Select all 24", "Add 3", two-row menu. Differs: no album chips, popover not a scrim layer (deviations 1, 7) |
| `r250_05_estimate_line` | 02 | "Takes about 15 min. You can leave the app." from 700 s |
| `r250_06_fit_line` | 10 | One calm line + "Use 6 min" (never red), the button sets the length chip to 6 min and the line goes |
| `r250_07_price_changed_409` | (R248) | In place: the button shows 9, one calm line, no dialog |
| `r250_08_drag_over` | (spec 5) | "Drop to add" layer |
| `r250_09_options_sound` | (3.8) | "Use the sound of my videos" with its help, on |
| `r250_10_uploading_failed`, `10b` | 11, 12 | Progress bar, clock on waiting tiles, spinner on preparing, red ring + "!" on failed, "· 2 didn't upload" + "Try again", "Keep this tab open" while going |
| `r250_11_narrow_320`, `_zoom200_equiv`, `_text200`, `11b` grid at 320 | 16 | No horizontal scroll (320 / 640 / text 200%), chips wrap, grid dialog at 3-4 columns |
| `r250_12_create_waits_for_uploads` | (3.6) | Create tapped during uploads: "Starting when your uploads are done." + Cancel |
| `r250_13_look_picker_with_media` | (7, item 36) | 97 attached, all four looks selectable |

## 6. Acceptance checklist (spec section 7)

pass = built and checked here (unit and browser run against mocks); not yet = needs server data or a later slice; n/a = does not apply on the web by the spec; nothing is marked fail.

| # | Result |
|---|---|
| 1, 2 | pass (same screen; styles unchanged with `looks_with_media`; without the flag the server's `with_photos` still dims: not yet on prod) |
| 3 | pass (guard over the three app areas, EN + ES; server texts out of scope) |
| 4, 5 | pass (browser: Create active with an empty prompt, three examples type and never send) |
| 6 | pass in the web copy; the server's look notes are no longer drawn |
| 7 | partial: two rows, no hint card, subtitles Full / Needs a connection; layer, 8 dp, scrim and sheet fallback: not yet (deviation 1) |
| 8 | pass (browser: videos select, no message, Select all, Add together) |
| 9, 10 | pass (intake logic; total from the server, no cap per video, no seconds cap) |
| 11 | pass (browser: 97 reachable, 25 selected, Remove, Undo) |
| 12 | pass for uploading, waiting, failed ring and "!", retry by tap; Wi-Fi glyph n/a |
| 13, 14 | pass |
| 15 | pass (Create and My media) |
| 16 | pass |
| 17, 19 | n/a on the web (spec 3.6: no Wi-Fi mode, a closed tab ends uploads) |
| 18 | partial: Create works before uploads end (waits in the tab, then goes); the Videos row cannot appear first (deviation 4) |
| 20 | pass after the Undo window (upload cancelled, clip copy deleted) |
| 21, 22 | pass (one price on Create, time line rounding table, upper bound, "You can leave the app.") |
| 23 | partial: presets only; "Auto · about N min" not yet (server `auto_minutes`) |
| 24 | pass |
| 25 | pass (wired to `use_audio` / `sound`; unverified against the real server: whether it re-makes a clip whose same bytes were already stored with the other choice) |
| 26 | not yet (no Trim UI; server S1) |
| 27, 28 | not yet (Videos list phases and notifications are a separate slice) |
| 29 | pass for "N didn't upload / Try again"; "Skip them" after Create n/a |
| 30 | partial: "You need N credits and have M." + "Get credits"; the Create button does not turn into "Get credits" |
| 31 | partial: `left_out_line` shown; "What we used" sheet not yet (server `used_items`) |
| 32 | pass by construction and tests; no screen-reader run |
| 33 | pass (320 px, 640 px, text 200%: no horizontal scroll, nothing truncated) |
| 34 | contrast uses the existing tokens; reduced motion by CSS (not measured: the run had no progress bar on screen); RTL chevron mirrors in CSS, not rendered |
| 35 | pass: drag and drop (layer and handler, browser-run with synthetic events), paste (same), keyboard selection in the grid |
| 36, 37 | pass with the flag (browser: 0 dimmed, a chosen Cartoon stays after attaching 97) |
| 38 | pass (no line says a look is not used with photos; the server note is no longer drawn) |

## 7. Build and deploy (the lead does it)

* **No backend change, no new env var, no new dependency.** The web needs from the server only what is already live on QA: `capabilities.quote` / `pricing`, `looks_with_media`, `video_upload.used_seconds`, empty prompt with media (R246), `price_token` and the 409 (R248). Each degrades quietly if missing (local price, old look gate, the server's own refusal text).
* **QA (there is no hosted QA web stack):** from `frontend/`, `PUBLIC_API_BASE=<QA API> PUBLIC_AUTH_DOMAIN=<QA hosted sign-in> PUBLIC_COGNITO_CLIENT_ID=<QA web client> PUBLIC_SITE_URL=http://localhost:4321 PUBLIC_APP_URL=http://localhost:4321 npx astro dev` (docs/WEB_REDESIGN_2026.md, "Real-API pass"; QA callbacks allow `http://localhost:4321/...`), sign in, open `/new`. Real files: 3 photos, 2 videos of 5 to 30 s, one of 1 GB or more (cut in the tab), one 20 minute video.
* **Prod (app.videomk.com):** `cd backend && scripts/site.sh app` (prod account 464863885161, default AWS profile): `app-build` runs `astro build` with the prod values and assembles `backend/build/app`, then deploys stack `videomk-app-site`. Run `cdk diff` first as DEPLOY.md says. Order: **ship it only after the prod backend has the R243 / R246 / R248 server changes** (capabilities flags, empty prompt with media, price token), otherwise a prod Create with media and an empty prompt is refused by the server (its sentence is shown) and the look gate stays on.
* `astro build` was run here into a scratch folder: 22 pages built.

## 8. Known gaps

* Everything above was driven against a mocked API; no real QA call was made (USD 0 rule). The real-API pass (photos, a 1 GB video cut in the tab, the quote, the 409) is the first thing to do on QA.
* No Trim, no tap-to-open viewer or video sheet, no "Keep in library" on a clip (deviations 2 and 3).
* A browser cut plays the video in real time (15 s per big file, one at a time): 22 big videos take about 6 minutes in the tab.
* 500 photos create 500 object URLs for previews (lazy images; fine on a laptop, to watch on a phone).
* No resume after the tab closes (the draft and the uploads are lost, as in spec 3.6 for the web).
* `lib/uploadAdvice.ts` keeps `estimateWords` and `onMobileData` (unused now); the viewer note in My media still says how many seconds are used, from the server's number.
* `docs/web_2026/live/` and other untracked files of the main checkout are not part of this branch.
