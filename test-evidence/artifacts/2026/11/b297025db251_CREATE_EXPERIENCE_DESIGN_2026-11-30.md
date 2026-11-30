# Create: one flow for photos and videos, designed (R242, design only, 30 Nov 2026)

**Status: DESIGN DONE, not built.** No app code, no backend code, no deploy, USD 0 spent. Branch `create-experience-design`. Mockups: `docs/media/r242/` (19 images, index in its README; generator in `docs/media/r242/src/`).
Server contract this design stands on: `docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md` (R240, branch `one-flow-photos-videos-design`, section 1). R240's addendum (section 7, slice M0) confirms the server gate that forces the look to 'real' when media is attached is being removed; this design assumes it is gone. Where I rely on something R240 has not promised, it is in section 9 (assumptions). R238 (attach popup fix) should follow sections 3.3 and 3.5.

**Owner words that rule this document (30 Nov):**
* "The user is not asking for the summary; he is just asking 'explain about my trip'. ... I don't want restrictions on uploading videos and photos. The maximum should be 500, a combination of videos and photos. The work internally is to make sense of all of them to produce ONE single high-quality video."
* On the upload sheet: "this question asking the user if they want to upload the video doesn't make sense. Of course they want to upload the video."
* "The whole point about uploading videos and photos is that the producer can produce ANY video. Maybe a video with the animated cartoons, and it's projecting that other video inside another square. Full freedom, full imagination. The prompt of the user is what directs what to do with the videos or the images."

## 1. Design principles for this screen

1. **One Create, never a mode.** Attaching media changes nothing about the screen except the media itself: same prompt, same format, length and look chips, same Options, same Create button. Every style (cartoon, whiteboard, explainer, auto) stays selectable with media attached and is kept (today's client gate that disables or resets looks when media is attached is on the removal list).
2. **The prompt directs; media is material.** "A video about…" stays the main input. Copy never suggests that photos or videos limit what can be made.
3. **Never ask what is obvious.** Attached means uploaded: it starts by itself, without a question. The only interruption is a real cost the person did not choose (a big upload on mobile data) and it is a quiet line with one tap, never a modal.
4. **Concise and calm.** One price (on the Create button), one time line. Warnings only for things the person can act on; short videos, many photos, no sound are simply used.
5. **Everything reachable.** With 3 items or 500, the person can see, select and remove any item, and sees the state of each (uploading, waiting, failed) without leaving Create.
6. **Honest words, internal words stay inside.** Never "summary", "digest", "understand", "clip", "analysis". Errors name the real reason and the next step. Wi-Fi, size and time are information, not questions.

## 2. Honest critique of the current build (Android 479403), screenshot by screenshot

| # | Screenshot | What is wrong | Principle broken |
|---|---|---|---|
| 1 | `1a2fb84e` attach popup | The menu is drawn **inside** the composer card and cuts its hint text ("...hoose what to look"). The card also holds a hint nobody needs. Order puts the rare choice (VideoMK) before the common one (phone). | 4, 5 (and basic layering: a popup lives in its own layer, anchored to the button, never inside content) |
| 2 | `fe1d8fda` library picker | Videos are shown, selectable circles are drawn, and **every tap is refused** with the toast "Choose it from your phone to summarize". The picker invites an action it then denies; "summarize" is an internal word; the filter row "All photos" next to a tab called "All" is two meanings of "all". | 3, 6 |
| 3 | `24c5890d` three videos | A full-width card per video (a screen for three items), a large **Trim** button on each (a wall of buttons for something optional), a warning "Videos under 5 s cannot be summarized yet" (a rule nobody asked for), placeholder "What should we look for?" (the prompt turned into a different question), "0 / 600" counter, three example chips about "key decisions" (a meeting product), length chip forced to "Auto · 30 s". Create is a different product. | 1, 2, 4 |
| 4 | `7727c7d0` 75 photos + 22 videos | A yellow card "**Photos are not used** when you summarize a video" + "Remove photos": the app tells the person their 75 photos are thrown away, the opposite of "one video from everything". Price "22 credits · about 30 s each summary / 22 videos, one summary each", **22 lines** "This video is 6 s. The summary will be that long at most." The strip of 75 photos is pushed off screen (only a sliver at the top). | 1, 2, 4, 5, 6 |
| 5 | `29e1f318` length popup | Same screen; the length menu has **one** item ("Auto · 30 s"): the person cannot choose a length. The popup draws over the 22 lines. | 1, 5 |
| 6 | `2c89ac61` upload sheet | After Create, a bottom sheet asks "**Upload this video?** 4 GB · About 6 min on this connection. Nothing is charged until the upload finishes. [Upload] [Cancel]". Of course they want to upload it. Behind it, a "Trim" button and the "under 5 s" warning are still there. A question with one sensible answer is not a question. | 3 |
| 7 | all | Words: summarize, summary (x30 strings), "Long video summary", "Long videos" list. The `100` badge on the attach button (the cap, unexplained). The 5-second world (`vclip_*`, "Change which 5 seconds") still lives beside it. Two different Creates depending on whether a video is attached. | 1, 6 |

**Root cause (R240 section 0):** a separate product (long-video summaries) was wired into Create as a mode. The fix is not to patch the mode: remove it (section 6).

## 3. The flow, state by state

### 3.0 Decisions in one table

| # | Decision | Why (one line) |
|---|---|---|
| D1 | Uploads start **when an item is attached**, in the background, for photos and videos. Create is then instant even for 4 GB. | The owner's rule ("of course they want to upload"); photos already feel instant; no question to ask. |
| D2 | **No confirmation before any upload, ever.** Size and time are information in the progress, never a question. | Principle 3. |
| D3 | Big uploads on **mobile data** wait for Wi-Fi by default (threshold 100 MB still to send): quiet status "Waiting for Wi-Fi" + one tap "Use mobile data". No modal. | The one real cost the person did not choose. |
| D4 | The attached area **docks above the controls** (strip, counter row, estimate), not under the prompt. | It keeps its place when the prompt grows or text is 200%; it is where the thumb is. |
| D5 | Strip + one counter row "75 photos · 22 videos ›" opens a **grid sheet** (filter All/Photos/Videos, select, remove, per-item state). | Hundreds of items need a grid; the strip is a glance, not a manager. |
| D6 | **Price on the Create button (⚡N), time in one calm line** above the chips. No price line, no per-video lines. | One price, one time. |
| D7 | **Trim is optional and lives in the video sheet** (tap a video). A shortcut "Trim" appears in the counter row only when exactly one video is attached. | Never a wall; discoverable where it is most plausible. |
| D8 | **Sound:** the server keeps original sound where people speak or there is meaningful sound and plays narration around it. One switch in Options, "Use the sound of my videos" (default on), shown only when videos are attached. No per-video question, ever. | Recommended default of R240 Q1; the old "Use this clip's sound?" sheet goes. |
| D9 | The attach menu is an **anchored menu** in its own overlay layer (bottom edge 8 dp above the attach button, start-aligned, elevation 3, scrim), rows "From your phone", "From VideoMK library". At 200% text, or when it does not fit above, the same two rows open as a bottom sheet. | Fixes the screenshot-1 bug by construction; HIG and M3 both anchor menus to their control. |
| D10 | Length chip: **normal presets always**; first item "Auto · about N min" (N from `auto_minutes`), the chip shows the chosen value ("4 min"). Never forced to 30 s. | R240 contract; the person stays in control. |
| D11 | **Draft is kept** (prompt, attachments, options) if the app is killed; uploads continue/resume. Discarding the draft cancels uploads and removes the uploaded copies. | Crash safety; no orphans. |

### 3.1 Create anatomy (top to bottom; same on every state)

| Zone | Content | Notes |
|---|---|---|
| Header | Close (X, 48 dp) | unchanged |
| Prompt | "A video about…" (28 sp), grows and scrolls | **Placeholder never changes with media**; no counter until the limit is near |
| Inspiration (only when media attached AND prompt empty) | up to 3 example chips that type into the prompt when tapped | section 3.2.F; never auto-send |
| Attached area (dock) | strip of 64 dp tiles + "+" tile; counter row | hidden when nothing is attached |
| Status line (only when needed) | inside the counter row: upload status; trailing action; one calm line for "too many for this length" or a limit | max ONE extra line at a time |
| Estimate line | "Takes about 12 min. You can leave the app." | shown from 3 min; section 3.9 |
| Chips | format, length, look | unchanged, wrap at large text |
| Action row | attach, mic, Options, **Create ⚡N** | Create full width at 150%+ text |

### 3.2 States (copy in 3.16; mockups in brackets)

| State | What the person sees | Notes |
|---|---|---|
| A. Empty | X, "A video about…", chips, attach / mic / Options, Create (inactive, grey) [01] | no card, no hint, no badge |
| B. Text only | typed prompt; Create active ⚡N | as today |
| C. Photos only: 1 | one tile + "+"; counter row "1 photo ›"; no estimate line (under 3 min) | |
| C. Photos only: 12 | strip scrolls; "12 photos ›" | |
| C. Photos only: 200 | strip is a lazy row (200 tiles cost no more than a screen); "200 photos ›"; when the chosen length cannot hold them, the calm line (3.10) | |
| D. One 20-minute video | one tile with progress bar and badge "20:14", "+"; "1 video · 20 min · Uploading 38%" with **Trim** at the end; estimate "Takes about 15 min. You can leave the app." [07] | no warning, no seconds picker |
| D. 22 short videos | 22 tiles with duration badges; "22 videos ›"; **no per-video line** | short videos are used like photos |
| E. Mixed 75 photos + 22 videos (the owner's case) | strip of 97 tiles in attach order, "75 photos · 22 videos ›", "· Uploading 61%", estimate, normal chips, Create ⚡5 [02, 13, 16, 17] | the 75 photos are used, not set aside |
| E. Cap: 400 + 100 | counter "500 of 500 · Full" (counter switches to "N of 500" from 450); "+" tile and menu rows disabled ("Full: 500 of 500") | no popup, no toast |
| F. Media attached, prompt empty | placeholder "A video about…" and three inspiration chips: "Tell the story of our trip", "Cartoon friends react to my videos", "The best moments, with music" [18] | Create is already active (media is enough) |
| G. Offline | attach menu: phone enabled, library disabled with "Needs a connection" [04]; items wait ("Waiting for connection"); Create works and queues: line "You are offline. Your video starts when you are back online." | price shows when known |

### 3.3 Attach menu (and what R238 must align with)

| Item | Rule |
|---|---|
| Rows | 1 "From your phone" (photos and videos together), 2 "From VideoMK library" (My media: photos and videos together). **No third row**: presentations stay in Options (as R191). iOS/web wording in section 5. |
| Anchoring | Rendered in a popup layer **above** the screen content, never in the composer's layout; bottom edge = attach button top − 8 dp; start edge = button start edge; min width 272 dp; elevation 3 (surface-container-high + shadow); radius 20 dp; scrim 42% (light) / 58% (dark) over everything else; the pressed attach button stays above the scrim with its ring [03, 03b]. |
| Fit | If the menu does not fit above the button (200% text, small screen) it opens as a bottom sheet with the same rows. |
| Disabled | Offline: library row greyed, subtitle "Needs a connection" [04]. Full (500, or the plan's number): both rows greyed, subtitle "Full: 500 of 500". Never hide a row. |
| Dismiss | tap outside, back, Escape; focus returns to the attach button. |
| Result | After a pick, items appear in the strip at once (tile with progress), the menu is gone, focus goes to the counter row. |
| System picker | Photos and videos together, multi-select, no per-pick maximum we control; if the system returns more than fits, add what fits and say so once (3.11). |

### 3.4 Library picker (VideoMK library): photos and videos together

[06] Title "VideoMK library", close, search, segmented **All 195 / Photos 170 / Videos 25** (All first), album chips (first chip "All", not "All photos"), month sections, 3-column grid. Videos show a duration badge and a small play glyph and **select exactly like photos** (no refusal, no toast). Bottom bar: left text button "Select all 195" (acts on the current filter and album, up to the room left), right **"Add 5"** (gradient, the one primary button). Items already attached show a check and are not selectable twice. When the selection reaches the room left, remaining tiles dim and the bar says "Room for 0 more"; no toast. Long-press a tile = preview (video plays muted), with Select inside.

### 3.5 The attached area, and the grid sheet for hundreds of items

**Strip**: 64 dp tiles, 8 dp gap, in the order added, lazy; tap a photo opens the viewer; tap a video opens the **video sheet** (3.7). No ✕ on tiles (a 48 dp target on every tile is clutter at 97 items; removal is in the grid sheet and, for a single tile, in the viewer). Tile states: **uploading** (4 dp progress bar along the bottom), **waiting for Wi-Fi / connection** (dim + Wi-Fi-off glyph), **failed** (red ring, "!"; tap = Try again), done = no mark.

**Counter row** (min 48 dp): `[75 photos · 22 videos ›] [· status] [trailing action]`. Status values: "Uploading 61%", "Waiting for Wi-Fi", "Waiting for connection", "2 didn't upload". Trailing action (only one, priority order): "Use mobile data", "Try again", "Trim" (exactly one video attached). Tapping the counter opens the grid sheet. Nothing else is ever added to this row.

**Grid sheet** [05, 14] (modal bottom sheet, 88% height, drag handle, system back closes):
* Header: title "Photos and videos" with subtitle "97 of 500"; in selection mode the title becomes "4 selected" and the text button "Done".
* Filter: segmented All / Photos / Videos with counts.
* If anything failed: one line "2 didn't upload · Try again" under the filter.
* Grid: 4 columns (3 at 200% text), videos with duration badges, per-item state exactly as in the strip, select circle on every tile **only in selection mode**.
* Enter selection mode by the header action "Select" or by long-press. Tap toggles. Bottom bar in selection mode: "Select all 97" (current filter) and **"Remove 4"** (danger tonal). Removing is immediate with a snackbar "Removed 4 · Undo" (6 s); no confirmation dialog, no "Remove all" button (select all + remove is two taps).
* Removing never touches originals: the person's phone and VideoMK library are unchanged.

### 3.6 Uploads: automatic, informative, never a question

| Topic | Rule |
|---|---|
| Start | The moment an item is attached (3 uploads at a time; photos are prepared on the phone as today). Create does not wait for them. |
| Why eager | Create becomes instant; the wait happens while the person types or leaves; no confirmation exists to be removed. Cost: an item attached and then abandoned. Mitigation: removing an item or discarding the draft cancels it and deletes the uploaded copy; unattached uploads are removed by the server after 7 days (R240 retention). |
| Information, not a question | Size and time appear only as **status**: in the Videos row and progress detail "3.4 GB · about 6 min left" (time shown only from a speed the phone measured, never invented, R216 rule). The Create screen shows only "Uploading 61%". |
| Wi-Fi | **Default: an upload that is large (more than 100 MB still to send in total) waits for Wi-Fi when the connection is metered** (cellular, hotspot, roaming, data saver). Quiet status "Waiting for Wi-Fi" on the counter row and the Videos row; **one tap "Use mobile data"** sends it now (applies to what is queued, remembers nothing). No modal, no sheet, no toast. Small uploads on mobile data just go. [12] |
| Settings | One row in Settings, "Uploads on mobile data": "Wait for Wi-Fi for big files" (default) / "Always upload". |
| Waiting too long | After 30 minutes waiting for Wi-Fi after Create, a notification: "Your video is waiting for Wi-Fi" with the action "Use mobile data". |
| Resume | Parts are saved; after the app is closed or killed, uploads resume from the last part when the app (or its background service) runs again; the draft and the Videos row show the true state. Nothing is shown about "resuming" unless it takes more than 10 s: then "Reconnecting…". |
| Not blocking | Composer, prompt, options, other attachments stay usable during any upload. |
| Create before uploads end | Allowed. The row appears in Videos at once with the upload as the first phase; making starts by itself when the last item is up. |
| Web | A browser cannot upload in the background: while uploads run, the counter row adds "Keep this tab open" and the tab asks before closing only while uploading. No Wi-Fi mode on web (no reliable signal). |

### 3.7 Trim: optional, never a wall

Tap a video tile: **video sheet** with a player (muted until played), the file facts on one line ("20:14 · 4.2 GB"), **Trim**, **Remove**. Trim opens the existing trim screen re-skinned: Start, End, Reset, Done; the length of the kept part ("12:00 of 20:14"); **any length** (minimum 1 s); **no price rows** (the price is on Create), no frame-by-frame help text. A trimmed tile gets a small scissors badge; the video sheet shows "Using 0:30 to 12:30". Nothing asks for a trim, ever; a video longer than the plan or technical limit (3.11) offers Trim as one of two fixes, never forces it.

### 3.8 The sound of the person's videos

**Recommendation (matches R240 Q1):** keep the original sound where people speak or the sound is worth hearing; narration plays over everything else and ducks around the original sound. The person decides nothing per video. **One switch** in Options, only when videos are attached:

| | EN | ES |
|---|---|---|
| Title | Use the sound of my videos | Usar el sonido de mis videos |
| Help | Where people speak or something is worth hearing, we keep it and play the narration around it. | Donde alguien habla o hay algo que vale la pena oír, lo conservamos y la narración se adapta. |

Default on. Off = all original sound muted. If the server skipped sound for a moment (a video with no audio) nothing is said (the old "no sound" notice goes). Removed: the per-clip sheet "Use this clip's sound?" with "Keep sound / No sound", the "Sound on" mark, the privacy paragraph about 5-second copies.

### 3.9 Price and time: one line each

* **Price** = the number on **Create ⚡N** (from `credits`, the only number the person sees). There is no price line. If `credits_parts` exists it can feed a details sheet later; not in v1. While the quote is loading the button shows "Create" with a quiet "…" in place of N; offline "Create" without a number.
* **Time** = one line above the chips: "Takes about 12 min. You can leave the app." From `eta.max_s` (never the optimistic end), **hidden under 3 minutes**.

| Estimate | Shown as |
|---|---|
| under 3 min | nothing |
| 3 to 10 min | whole minutes, rounded up: "about 7 min" |
| 10 to 60 min | nearest 5 min, rounded up: "about 25 min" |
| 1 h and more | nearest 15 min, rounded up: "about 1 h 15 min", "about 2 h" |
| Always | one value, never a range; the word "about"; "You can leave the app." is on every shown line (it is the point of the line) |

The estimate covers the work **after the upload**. Upload time lives only in the upload status (3.6). With a long estimate nothing else changes: no warning, no extra sheet.

### 3.10 More attached than fits the chosen length

R240 recommends saying nothing before Create when everything fits (`capacity.fits_all`). When it does **not** fit **and the person chose a fixed length** (not the first menu item, Auto), show **one** calm line in the status slot, with one tap [10]:

> That's a lot for 2 min. Some won't make it in.   **[Use 6 min]**

The button sets the length chip to the smallest preset that fits (`capacity` / `auto_minutes`) and the line disappears. Rules: never a list, never red or yellow (surface card, text colour), never blocks Create, shown at most once per length choice (dismissed by choosing, changing or ignoring), announced politely. After the video, the result says what was used (3.14).

### 3.11 Limits and refusals (honest, with the number)

| Case | Where | EN | ES | Action |
|---|---|---|---|---|
| Total reached (500, or the plan's number if lower) | counter row "500 of 500 · Full"; menu rows disabled | Full: 500 of 500 | Lleno: 500 de 500 | remove some |
| Picker returned more than fits | status slot, 6 s, announced | Added 120. 500 is the most in one video. | Se agregaron 120. 500 es el máximo en un video. | none |
| Plan caps lower than 500 | status slot | Your Free plan allows 30 in one video. | Tu plan Free permite 30 en un video. | See plans |
| One video too big (over 20 GB) | failed tile + line in the video sheet | This video is 24.8 GB. The most we can add is 20 GB. | Este video pesa 24,8 GB. Lo máximo que podemos agregar es 20 GB. | Remove |
| One video too long (over the limit) | same | This video is 5 h 10 min. The most we can use is 4 hours. Trim it or remove it. | Este video dura 5 h 10 min. Lo máximo que podemos usar es 4 horas. Recórtalo o quítalo. | Trim / Remove |
| All videos together too long (job limit) | status slot | Your videos add up to 12 hours. The most in one video is 10. Trim or remove some. | Tus videos suman 12 horas. Lo máximo en un video es 10. Recorta o quita algunos. | open grid |
| Not enough credits | status slot; Create becomes "Get credits" | You need 12 credits and have 5. | Necesitas 12 créditos y tienes 5. | Get credits |
| Video cannot be read on the phone | failed tile; sheet line | We couldn't read this video. | No pudimos leer este video. | Remove |
| File gone from the phone | failed tile | This video is no longer on your phone. | Este video ya no está en tu teléfono. | Remove / choose again |

These replace every "5 s", "under 5 s", "summarize up to N videos" and "photos are not used" message. A refused or failed item never blocks the others and never blocks Create.

### 3.12 Create tap: what happens next

1. The request is saved in the durable queue (one `client_request_id` per tap) before anything is sent.
2. Create closes (as photo videos do today) and the **Videos** tab opens with the new row at the top, **immediately** [08]: poster of the first attachment, title from the prompt (first words; "New video" if empty), status, one progress bar.
3. First-ever Create: the OS notification permission is asked once, after the tap, with the sentence "We'll tell you when it's ready." (existing rule).
4. Tap the row = **progress detail** (3.13) [09]. "Cancel video" is a quiet text button at the foot of the detail (also in its overflow menu), with one confirmation ("Cancel this video? Your credits come back.").
5. Ready: notification "Your video is ready"; the row becomes a normal video card.

### 3.13 Progress phases (server phases from R240, wording is mine)

| Server `phase` | Row status (short) | Detail title | Detail sub-line |
|---|---|---|---|
| `uploading` | Uploading · 62% | Uploading your photos and videos | 3.4 GB · about 6 min left |
| `understanding` | Watching your videos · 6 of 22 | Watching your videos | 6 of 22 watched |
| `planning` | Writing | Writing your story | |
| `cutting` and `making` | Making | Making your video | |
| `finishing` | Finishing | Finishing | |

Photo-only videos have no "Watching" step (the list shows only the phases that exist). The big line shows the current phase and "About 12 min left" (`eta`, rounding of 3.9); at the end of every phase the estimate is refreshed. If it overruns: "Taking longer than usual. We're still working on it." Waiting states replace the phase text: "Waiting for Wi-Fi" + "Use mobile data" button on the row; "Waiting for connection". Footer: "You can leave the app. We will tell you when it is ready."

### 3.14 Result

One video, the normal video page. Optional **What we used** (overflow menu, only when `used` exists): a sheet with three lines and a grid. "Used 61 of your 75 photos" / "Used 4:10 of your 1 h 32 min of video" / the grid of items left out with the label "Left out", and one action **"Make it longer"** that reopens Create with the same media and the suggested length. When `left_out.count > 0` the video page shows the server's `left_out_line` as one quiet line under the title; nothing is shown when everything was used. Partial: `partial_line` ("We couldn't use 1 of your videos. The rest are in your video.").

### 3.15 Failures, each with the next step

| Failure | Where | EN | ES | Next step |
|---|---|---|---|---|
| Connection lost during upload | counter row / Videos row | Waiting for connection | Esperando conexión | automatic; no button |
| An item failed to upload (after 3 automatic tries) | tile + counter row; after Create: Videos row | 2 didn't upload | 2 no se subieron | **Try again** / after Create also **Skip them** |
| Video unreadable (phone) | tile; video sheet | We couldn't read this video. | No pudimos leer este video. | Remove |
| Server could not use a video | result line | We couldn't use 1 of your videos. The rest are in your video. | No pudimos usar 1 de tus videos. El resto está en tu video. | none (credits for it returned) |
| Not enough credits | status slot + Create | You need 12 credits and have 5. | Necesitas 12 créditos y tienes 5. | Get credits |
| Plan limit | status slot | Your Free plan allows 30 in one video. | Tu plan Free permite 30 en un video. | See plans |
| Making failed | notification + row | Your video didn't finish. Your credits came back. | Tu video no se terminó. Tus créditos volvieron. | **Try again** |
| Signed out | existing sheet | Please sign in again to continue. | Inicia sesión de nuevo para continuar. | Sign in |

### 3.16 Copy: every string, English and Spanish (new keys `cx.*`; Android `cx_*`)

| Key | EN | ES |
|---|---|---|
| cx.prompt | A video about… (unchanged `create_prompt_hint`) | Un video sobre… |
| cx.ex.1 | Tell the story of our trip | Cuenta la historia de nuestro viaje |
| cx.ex.2 | Cartoon friends react to my videos | Amigos de dibujos animados reaccionan a mis videos |
| cx.ex.3 | The best moments, with music | Los mejores momentos, con música |
| cx.attach.a11y | Add photos or videos | Agregar fotos o videos |
| cx.menu.phone (web: computer) | From your phone (From your computer) | Desde tu teléfono (Desde tu computadora) |
| cx.menu.library | From VideoMK library | Desde la biblioteca de VideoMK |
| cx.menu.offline | Needs a connection | Necesita conexión |
| cx.menu.full | Full: %1$d of %2$d | Lleno: %1$d de %2$d |
| cx.count.photos | 1 photo / %d photos | 1 foto / %d fotos |
| cx.count.videos | 1 video / %d videos | 1 video / %d videos |
| cx.count.both | %1$s · %2$s | %1$s · %2$s |
| cx.count.cap | %1$d of %2$d | %1$d de %2$d |
| cx.count.full | %1$d of %2$d · Full | %1$d de %2$d · Lleno |
| cx.count.a11y | %1$s attached. Show all and remove. | %1$s agregados. Ver todo y quitar. |
| cx.up.progress | Uploading %d%% | Subiendo %d%% |
| cx.up.wifi | Waiting for Wi-Fi | Esperando Wi-Fi |
| cx.up.offline | Waiting for connection | Esperando conexión |
| cx.up.failed | 1 didn't upload / %d didn't upload | 1 no se subió / %d no se subieron |
| cx.up.mobile | Use mobile data | Usar datos móviles |
| cx.up.retry | Try again | Reintentar |
| cx.up.skip | Skip them | Seguir sin ellos |
| cx.up.keep_open (web) | Keep this tab open | Mantén esta pestaña abierta |
| cx.eta | Takes about %s. You can leave the app. | Tarda unos %s. Puedes salir de la app. |
| cx.eta.value | %d min / %d h %d min / %d h | %d min / %d h %d min / %d h |
| cx.length.auto | Auto · about %s | Auto · unos %s |
| cx.fit | That's a lot for %s. Some won't make it in. | Es mucho para %s. Parte no cabrá. |
| cx.fit.use | Use %s | Usar %s |
| cx.grid.title | Photos and videos | Fotos y videos |
| cx.grid.sub | %1$d of %2$d | %1$d de %2$d |
| cx.grid.f.all / photos / videos | All %d / Photos %d / Videos %d | Todo %d / Fotos %d / Videos %d |
| cx.grid.select / done | Select / Done | Seleccionar / Listo |
| cx.grid.selected | %d selected | %d seleccionados |
| cx.grid.select_all | Select all %d | Seleccionar todo %d |
| cx.grid.remove | Remove %d | Quitar %d |
| cx.grid.removed | Removed %d | Se quitaron %d |
| cx.undo | Undo | Deshacer |
| cx.grid.empty | Nothing attached. | No hay nada agregado. |
| cx.lib.title | VideoMK library | Biblioteca de VideoMK |
| cx.lib.add | Add %d | Agregar %d |
| cx.lib.room | Room for %d more | Caben %d más |
| cx.lib.all | All | Todo |
| cx.video.trim / remove | Trim / Remove | Recortar / Quitar |
| cx.video.using | Using %1$s to %2$s | Usando de %1$s a %2$s |
| cx.opt.sound / help | (section 3.8) | (section 3.8) |
| cx.cap.added | Added %1$d. %2$d is the most in one video. | Se agregaron %1$d. %2$d es el máximo en un video. |
| cx.cap.plan | Your %1$s plan allows %2$d in one video. | Tu plan %1$s permite %2$d en un video. |
| cx.see_plans / get_credits | See plans / Get credits | Ver planes / Obtener créditos |
| cx.item.too_big | This video is %1$s. The most we can add is %2$s. | Este video pesa %1$s. Lo máximo que podemos agregar es %2$s. |
| cx.item.too_long | This video is %1$s. The most we can use is %2$s. Trim it or remove it. | Este video dura %1$s. Lo máximo que podemos usar es %2$s. Recórtalo o quítalo. |
| cx.total.too_long | Your videos add up to %1$s. The most in one video is %2$s. Trim or remove some. | Tus videos suman %1$s. Lo máximo en un video es %2$s. Recorta o quita algunos. |
| cx.need_credits | You need %1$d credits and have %2$d. | Necesitas %1$d créditos y tienes %2$d. |
| cx.item.unreadable | We couldn't read this video. | No pudimos leer este video. |
| cx.item.gone | This video is no longer on your phone. | Este video ya no está en tu teléfono. |
| cx.offline.line | You are offline. Your video starts when you are back online. | Estás sin conexión. Tu video empieza cuando vuelvas a estar en línea. |
| cx.row.new | New video | Video nuevo |
| cx.phase.upload (detail / row) | Uploading your photos and videos / Uploading | Subiendo tus fotos y videos / Subiendo |
| cx.phase.watch | Watching your videos | Viendo tus videos |
| cx.phase.write | Writing your story / Writing | Escribiendo tu historia / Escribiendo |
| cx.phase.make | Making your video / Making | Creando tu video / Creando |
| cx.phase.finish | Finishing | Terminando |
| cx.phase.of | %1$d of %2$d | %1$d de %2$d |
| cx.progress.size | %1$s · about %2$s left | %1$s · faltan unos %2$s |
| cx.eta.left | About %s left | Faltan unos %s |
| cx.eta.overrun | Taking longer than usual. We're still working on it. | Está tardando más de lo normal. Seguimos trabajando. |
| cx.reconnecting | Reconnecting… | Reconectando… |
| cx.leave | You can leave the app. We will tell you when it is ready. | Puedes salir de la app. Te avisaremos cuando esté listo. |
| cx.cancel / cancel.title / cancel.body / keep | Cancel video / Cancel this video? / Your credits come back. / Keep going | Cancelar video / ¿Cancelar este video? / Tus créditos vuelven. / Seguir |
| cx.notify.ready | Your video is ready / %1$s · %2$s | Tu video está listo / %1$s · %2$s |
| cx.notify.wifi | Your video is waiting for Wi-Fi / Connect to Wi-Fi to send %s, or use mobile data. | Tu video espera Wi-Fi / Conéctate a Wi-Fi para enviar %s, o usa datos móviles. |
| cx.notify.failed | Your video didn't finish / Your credits came back. | Tu video no se terminó / Tus créditos volvieron. |
| cx.notify.up | Sending your photos and videos | Enviando tus fotos y videos |
| cx.used.title | What we used | Qué usamos |
| cx.used.photos | Used %1$d of your %2$d photos | Se usaron %1$d de tus %2$d fotos |
| cx.used.video | Used %1$s of your %2$s of video | Se usaron %1$s de tus %2$s de video |
| cx.used.left | Left out | Quedó fuera |
| cx.used.longer | Make it longer | Hacerlo más largo |
| cx.left_out / partial | server text (R240 section 1) | texto del servidor |
| cx.settings.mobile / .wait / .always | Uploads on mobile data / Wait for Wi-Fi for big files / Always upload | Subidas con datos móviles / Esperar Wi-Fi para archivos grandes / Subir siempre |

## 4. Accessibility (WCAG 2.2 AA, TalkBack, VoiceOver)

* **Targets:** every control 48 dp (Android/web) and 44 pt (iOS). Tiles are 64 dp; the counter row, status action, Trim, Select, Done, Try again are 48 dp rows. Tile remove is not a separate target (grid sheet).
* **Reading order (Create):** Close, prompt, [inspiration chips], attached area (strip as one group "97 photos and videos, list", then the counter button, then the status action), estimate, chips, attach, dictate, Options, Create. The strip is a list: each tile "Video, 0:14, uploading 72 percent" / "Photo 3 of 97" / "Video, 0:20, did not upload. Double tap to try again". Swiping stays on the group until the user enters it.
* **Labels:** attach "Add photos or videos"; counter button `cx.count.a11y`; Create "Create, 5 credits" (and "Create, price loading" while loading); grid selection "Photo 3 of 97, selected"; upload status is a polite live region (announce at 25/50/75/100 % and on any state change, never every percent).
* **Announcements:** items added ("Added 12 photos and 3 videos"), removed ("Removed 4. Undo"), limits (`cx.cap.added`), menu open/close focus return.
* **Text size 200%:** nothing truncates; chips wrap to a second and third row; the action row splits (icons and Options on one line, Create full width on the next); the prompt scrolls while the attached area, estimate, chips and actions stay docked [16]; the grid drops to 3 columns; sheets scroll.
* **Contrast** (computed from `DesignTokens`): secondary text on the page background 8.5:1 dark / 5.7:1 light; primary text buttons on surface 8.6:1 dark / 6.5:1 light (6.1:1 on the light page); danger text on the page 7.2:1 dark / 4.5:1 light (4.8:1 on a white surface); tertiary text (4.5:1 dark, about 3:1 light) is never used for the status line or any action. Tile overlays use white on a 62% black badge and a white glyph on a 55% scrim (both above 4.5:1). Status is never colour-only: failures also carry the "!" glyph and words.
* **Reduced motion:** progress bars update without animation; sheets fade (120 ms); no shimmer on tiles; the live ring on the current phase is static.
* **RTL:** all layout is start/end; the counter chevron mirrors; the strip scrolls from the right; numbers keep the platform's digits; the attach menu is anchored to the start edge.
* **Haptics:** selection tick on select/remove, one medium on Create, warning on a refusal (existing rules).
* **Colour independence and dark/light:** both themes verified in the mockups (13 to 15 are light).

## 5. Platform notes

| | iOS | Web |
|---|---|---|
| Attach | A native **Menu** on the + button (HIG): "From your phone" = **PHPicker** with `selectionLimit = 0` (unlimited; we trim to the room left), `filter = .any(of: [.images, .videos])`, `preferredAssetRepresentationMode = .current` (no transcoding of big videos). Limited-library access needs no extra step with PHPicker. | A popover under/over the + button: "From your computer" opens `<input type=file multiple accept="image/*,video/*">`. **Drag and drop** anywhere on the composer (drop overlay "Drop to add"), **paste** images from the clipboard. |
| Library picker | A sheet (`.large` detent) with the same rows; selection with the standard checkmark. | A dialog; keyboard: arrows move, Space selects, Enter adds. |
| Grid sheet | `.large` detent sheet; Select/Done in the navigation bar; swipe down closes (selection simply ends). | Dialog with focus trap; Delete/Backspace removes selected; Esc closes. |
| Uploads | Background `URLSession` (multipart parts), `allowsCellularAccess = false` while waiting for Wi-Fi; resumes after relaunch; Live Activity optional later (not required). | Tab must stay open (see 3.6); no Wi-Fi hold; resumable by parts. |
| Notifications | Local + push; the "waiting for Wi-Fi" notification has the action "Use mobile data". | Browser notification only if granted; otherwise the Videos list is the record. |
| Removed sheets | `confirmationDialog` of the raw-upload size (`RawUploads.swift`), `ClipViews.swift` sound sheet and 5-second notice. | `BigAddDialog.tsx`, `ClipSheet.tsx`. |
| Android | Photo Picker (`PickMultipleVisualMedia`; the system caps one pick, the person can pick again), SAF fallback; foreground **data-sync service** with a notification "Sending your photos and videos" while uploading; network callback for metered/Wi-Fi. | n/a |

## 6. Removal list (everything of the lv mode that must disappear)

**Android strings (`values/strings_longvideo.xml` and `values-es`), by group. Keys not listed in "keep or reuse" below are removed in both languages.**

| Group | Keys to remove |
|---|---|
| Hint, library toast | `lv_hint_title` `lv_hint_body` ("We will summarize it...") `lv_hint_ok` `lv_library_hint` ("Choose it from your phone to summarize") |
| Brief (the prompt turned into a different question) | `lv_brief_placeholder` ("What should we look for?") `lv_brief_help` `lv_brief_counter` `lv_brief_a11y` `lv_brief_limit_a11y` `lv_brief_cut` `lv_brief_first300` `lv_brief_ex1` `lv_brief_ex2` `lv_brief_ex3` |
| Footage cards | `lv_footage_checking` `lv_footage_meta` `lv_footage_a11y` `lv_footage_a11y_trimmed` `lv_footage_remove_a11y` `lv_trimmed` `lv_trim_meta` |
| Forced length, live price block | `lv_length_auto` `lv_length_auto_short` `lv_length_a11y` ("Summary length") `lv_live_main` `lv_live_sub` `lv_live_multi_main` `lv_live_multi_sub` `lv_live_a11y` `lv_live_checking` `lv_create_a11y` |
| Photos set aside, per-video lines, warnings | `lv_photos_aside` ("Photos are not used when you summarize a video.") `lv_photos_remove` `lv_photos_count` `lv_max_videos` `lv_short_video` ("This video is %1$s. The summary will be that long at most.") `lv_no_sound` `lv_err_too_short` ("Videos under 5 s cannot be summarized yet.") `lv_offline_price` |
| Options for the mode | `lv_opt_video_title` `lv_opt_lang` `lv_opt_lang_auto` `lv_opt_mixed` `lv_opt_mixed_help` (assumption: language is detected, section 9) |
| Trim price and 5 s rules | `lv_trim_title` (replace) `lv_trim_len_label` `lv_trim_price_label` `lv_trim_price` `lv_trim_help` `lv_trim_min` ("at least 5 seconds") `lv_trim_frame` |
| Over-limit and plan texts | `lv_over_lead` `lv_over_pro` `lv_over_top` `lv_over_pro_notrim` `lv_over_top_notrim` `lv_cta_trim` `lv_locked` `lv_daily_lead` `lv_daily_when` `lv_daily_when_nolimit` `lv_daily_cta` `lv_daily_foot` `lv_err_too_big` `lv_err_unreadable` |
| **The upload question** | `lv_offer_title` ("Upload this video?") `lv_offer_wifi` `lv_offer_now` `lv_offer_go` `lv_nothing_charged_yet` ("Nothing is charged until the upload finishes."); code `LvOfferSheet`, `LvOfferState`, `advice.needsConfirm`, `lvOffer`, `lvAfterAsk` size-gate in `CreateScreen.kt` (`tapLongVideo`/`sendLongVideo(wifiOnly)` become "send") |
| Long-video product screens | `lv_row_title` `lv_banner_title` `lv_list_title` `lv_progress_title` `lv_progress_multi_title` `lv_progress_multi_sub` `lv_banner_multi` `lv_video_n` `lv_meta_*` `lv_empty_title` `lv_empty_body` `lv_empty_cta` `lv_list_stale` `lv_row_count_a11y` `lv_back_to_list` `lv_pick_another` `lv_upload_again` `lv_chip_*` (uploading, ready, ready_partly, failed, cancelled, expired, needs, returned, none) |
| Per-video steps | `lv_steps_a11y` `lv_step_*` (upload, check, listen, find, cut, finish and their `_sub` and state a11y) replaced by the four phases `cx.phase.*` |
| Result and keep rules | `lv_result_title` ("Your summary") `lv_result_meta` `lv_moments` `lv_moment_row` `lv_moment_a11y` `lv_show_all` `lv_credits_used*` `lv_keep_note` `lv_delete_original*` `lv_expired` `lv_default_title` ("Summary of a %1$s video") `lv_more_a11y` `lv_share/save` family kept only if the normal video page lacks them (it has them: remove) |
| Failures and notices | `lv_fail_*` `lv_cancelled_title` `lv_notify_*` (summary wording; replaced by `cx.notify.*`) `lv_price_changed` `lv_price_continue` `lv_continue_price` `lv_wait_credits` `lv_stop_*` `lv_keep_going` `lv_keep_uploading` `lv_stop_upload_confirm` `lv_eta_overrun` `lv_leave_note` `lv_reconnecting` (replaced by `cx.*` equivalents) |
| **Keep or reuse (renamed to `cx`)** | `lv_trim_reset/start/end/done`, the trim a11y keys, `lv_credits`, `lv_eta_single`/`lv_eta_range` (as value formats), `lv_plain_minutes/hours`, `lv_get_credits`, `lv_need_credits`, `lv_see_plans`, `lv_try_again`, `lv_err_conn/server/signin`, `lv_ok`, `lv_not_now` |

**Other Android (removed with the 5-second world):** `vclip_notice_first`, `vclip_notice_longer`, `vclip_chip_first5`, `vclip_chip_5s`, `vclip_status_trimmed`, `vclip_privacy` (5-second copies), the whole sound question `vclip_sheet_title` `vclip_sheet_keep` `vclip_sheet_none` `vclip_sheet_keep_help` `vclip_sheet_none_help` `vclip_sound_on/off` `vclip_change_sound` `vclip_a11y_asking` `vclip_status_dropped` `mvid_sound_mark` `mvid_prep_sound_on/off` `mvid_prep_change` ("Change which 5 seconds") `mvid_first5_hint` ("Videos keep their first 5 seconds."), `vclip_err_cut_*` and `vclip_err_long_*` (10 minutes) `vclip_err_large_*` (replaced by `cx.item.*`), `vclip_usage_note`, `vclip_wait_to_create`, `vclip_remove_to_create`, **the big add sheet of My media** `mvid_offer_title` `mvid_offer_mobile` ("You are on mobile data. This will use %1$s.") `mvid_offer_wifi` `mvid_offer_now` `mvid_offer_add` (same rule: no question before uploading), `vcap_counter` and `vcap_full` (replaced by `cx.count.*`), `create_add_photos_optional`, `create_add_photos_desc_empty` wording about "Optional".
**Android code:** `ComposerViewModel.lvOn`, `LongVideoComposer`, `LvComposerRules`, `LvCta`, `LvFootageCards`, `LvPhotosAside`, `LvLiveBlock`, `LvBriefExtras`, `LvExamples`, `LvHint`, the lv pills block in `CreateScreen.kt` (`lvMode`, `lvPills`, `lvLength` menu), `LvOptionsSheet`, the `100` badge on the attach button, the per-video `ClipTile` sound flow, `RawOfferSheet`.
**iOS:** `ClipViews.swift` (sound sheet, "first 5 s" notice), `LibraryClipViews.swift` (5-second picker), `RawUploads.swift` confirmation dialog, Localizable keys `vclip.sheet.*`, `vclip.notice.*`, `vclip.chip.*`, `vclip.sound.*`, `vclip.privacy`, `vclip.status.trimmed|dropped`, `vclip.err.cut|long|large.*`, `mvid.pick.sound*`, `mvid.pick.no_sound`, `mvid.prep.sound_*`, `mvid.sound.dropped`, `mvid.info.sound*`, `mvid.a11y.sound_off`.
**Web:** `ClipSheet.tsx`, `BigAddDialog.tsx`, i18n `create.clip_first5`, `create.clip_first5_long`, `create.clip_trim_note`, `create.clip_sound_*` (q, yes, no, help), `create.clip_privacy*`, `create.clip_choose_first`, `create.clip_first5_used`, `create.clip_no_sound_used`, `create.clip_pre_too_long`, `create.clip_err_too_big`, `create.clip_use_line`, `create.clip_max`, `media.v_big_*` (title, add, cancel, body, size_only, mobile, keep_open).


**The look gate (media attached restricts the look picker): must disappear on every client.** Today attaching any photo or video disables cartoon and whiteboard tiles ("Not with photos"), or resets a chosen look to Auto with a line, and the server then forces `real`. After this design every look stays selectable and kept with media attached.
| Client | What to remove |
|---|---|
| Android | `core/Looks.kt`: `Option.withPhotos`, `Block.Photos` (tile state), `Reset.Photos` and the `attached.photos` conditions in the tile and `normalize` functions (lines about 159, 167, 258, 263); strings `looks_no_photos` ("Not with photos"), `looks_reset_photos` ("Look set to Auto. %1$s can't use your photos."), and the Options notes that tell media limits looks; the `attached.photos` flag passed to the look picker from `CreateScreen.kt`/`LookPicker.kt`. (`withDeck`/`Block.Deck` for a presentation is a different case and stays.) |
| iOS | `LookChoice.swift` (the `.photos` block and reset reason, `looks.reset_photos`), `LookPickerSheet.swift` (the `.photos` case drawing "Not with photos"), Localizable keys `looks.no_photos` and `looks.reset_photos`. |
| Web | `lib/looks.ts` (`ctx.photos && !o.with_photos` state "photos" and the reset to AUTO, about lines 96 and 105), `Composer.tsx` (`lookCtx.photos`, `lookLine` for photos, `create.pick_reset_photos`), i18n `create.pick_not_photos` ("Not with photos"), `create.pick_reset_photos` (en+es), and the `VideosPage.tsx` note "Made from your photos: the Cartoon look is not used..." (server key `look.choice.own_photos` in `backend/lambdas/common/i18n.py`, en+es, goes with server slice M0). |
| Server (R240 M0) | `common/look_choice.py` reason `own_photos`; `common/looks.py` dropping cartoon and whiteboard when media is present; capabilities flags `with_photos`. |

**Where a person can still see "summarize" or "summary" today (all to go):** every `lv_*` text above that says summary or summarize (about 40 strings: hint, library toast, price block, photos card, short/too-short lines, length chip a11y "Summary length", progress and banner titles "Long video summary", notifications "Your summary is ready", result "Your summary", list "Long videos", keep note, expiry note, default title "Summary of a %1$s video", cancel texts "Stop summary"); the server texts that reach people `backend/lambdas/common/i18n.py` keys `lv.degraded`, `lv.err.not_ready`, `lv.err.paused`, `lv.err.too_many_videos` ("A summary can use up to {max} videos"), `lv.err.job_too_long`, `lv.err.not_found`, `lv.err.free_not_available`, `lv.err.free_app_only`, `lv.err.daily_limit` ("long summaries"), `lv.err.plan_no_long_video` and `.top`. The customer `/long-videos` API may keep its wording (not shown in the apps). Not a person-facing use: iOS `create.more_summary_*`/`upload.summary_*` (a list of option summaries).

## 7. Acceptance checklist (testable)

**Model and freedom**
1. With any attachments, the Create screen is the same screen: prompt placeholder is "A video about…", chips Format / Length / Look and Options are present and enabled, and the Look menu lists every style it lists with no attachments.
2. Attaching, removing or trimming a video or photo never changes the set of available styles, formats or length presets.
3. No string on Create, the grids, the picker, progress or notifications contains "summary", "summarize", "summarization" (or `Resumen`/`resumir`/`resumen` in Spanish) (checked by a string scan of `values*/`, Localizable and i18n).
4. With media attached and an empty prompt, Create is active and tapping it makes a video; with an empty prompt and no media it is inactive.
5. When media is attached and the prompt is empty, at most three example chips are shown; tapping one types its text into the prompt (editable) and does not send.
6. Copy never says photos or videos are not used, set aside, or limited (no "not used when you…" anywhere).

**Attach and library**
7. The attach menu has exactly two rows ("From your phone", "From VideoMK library"), is drawn in its own layer with its bottom edge 8 dp above the attach button, never overlaps the prompt, hint or any text of the composer at 100% and 200% text, and falls back to a bottom sheet when it does not fit.
8. In the VideoMK library picker, videos are selectable like photos in All, Photos and Videos; selecting a video never shows a toast or message; "Select all N" selects the videos too; Add adds photos and videos together.
9. A system pick of 150 items with room for 120 adds 120 and shows "Added 120. 500 is the most in one video." once.
10. The total cap is 500 photos and videos together (or the lower plan number from the server, named in the message); there is no separate cap on videos and no cap on seconds.

**Attached area and grid**
11. 97 attached items: every item is reachable in the grid sheet, the counter reads "75 photos · 22 videos", and the person can select any subset, remove it in one tap on "Remove N", and Undo restores it.
12. Per-item state is visible in strip and grid: uploading (progress), waiting (Wi-Fi/connection glyph), failed (red ring and "!"); tapping a failed tile retries it.
13. There is at most one status line plus one trailing action in the counter row at any time; there are no per-video lines and no warning cards.
14. A video of any length (6 s, 20 min, 2 h) shows no warning about its length when within limits; a 6 s video shows nothing at all.

**Uploads**
15. **No confirmation sheet, dialog or toast asks whether to upload, at any size, on any platform, in Create or in My media.** Strings `lv_offer_*`, `lv_nothing_charged_yet`, `mvid_offer_*`, and the iOS/web equivalents do not exist.
16. Uploads start when the item is attached (before Create) and continue while the composer stays usable.
17. On a metered connection with more than 100 MB left, uploads wait and the counter row says "Waiting for Wi-Fi" with a "Use mobile data" button; tapping it starts the upload; no modal appears. On Wi-Fi or small sizes nothing is shown beyond progress.
18. Tapping Create before uploads finish works: the Videos list shows the new row at once, with "Uploading N%" first.
19. Killing the app mid-upload and reopening resumes from the last part without the person doing anything; the draft is restored.
20. Discarding the draft or removing an item cancels its upload and deletes the uploaded copy.

**Price, time, length, sound**
21. The screen shows one price (the number on Create) and one time line (only from 3 minutes of estimate); no per-video price, no "credits · about N s each" line.
22. The time line follows the rounding table (3.9) and always contains "You can leave the app."; it uses the upper bound of the server's estimate.
23. The length chip lists the normal presets; "Auto · about N min" is one of them and never the only one; nothing forces 30 s.
24. When the server says the attachments do not fit the chosen length and the length was chosen by the person, one calm line with one "Use N min" button shows; it never shows for the Auto choice or when everything fits; it never blocks Create.
25. Options shows "Use the sound of my videos" (default on) only when videos are attached; no per-video sound question exists.

**Trim**
26. Trim is reachable from a video tile, never required, accepts any length (minimum 1 s), has no price or 5-second text; with exactly one video attached a "Trim" shortcut appears in the counter row.

**After Create, failures**
27. After Create the app opens Videos with the new row within one second, showing phase text from section 3.13; opening it shows only the phases that apply (no "Watching your videos" for photo-only).
28. A notification "Your video is ready" arrives at the end; a "waiting for Wi-Fi" notification arrives 30 minutes after Create if still waiting.
29. A failed item shows "N didn't upload" with Try again (and Skip them after Create); other items and Create are unaffected; a refused item names the real reason with the number (section 3.11).
30. Not enough credits shows "You need N credits and have M." and Create becomes "Get credits".
31. The result is one video; when `left_out.count > 0` the server line is shown once, and "What we used" opens a sheet with the left-out grid and "Make it longer".

**Accessibility and platforms**
32. All targets are at least 48 dp / 44 pt; TalkBack/VoiceOver reads strip tiles with kind, duration and state; upload progress is announced politely at 25/50/75/100%.
33. At 200% text nothing is truncated or overlapping; the attached area, estimate, chips and actions stay docked and the prompt scrolls.
34. Dark and light both meet 4.5:1 for text; reduced motion disables bar animation and shimmer; RTL mirrors the chevron and strip.
35. iOS uses a native Menu and PHPicker (`selectionLimit` 0, videos included, `.current` representation); web supports drag and drop, paste and keyboard selection in the grid; Android uses the Photo Picker and a foreground upload service.
36. **With 75 photos + 22 videos attached, every look and style (Auto, Real, Cartoon, Whiteboard, and every other the plan allows) is selectable in the Look picker and in Options, none is dimmed, hidden, relabelled "Not with photos", or reset to Auto, and Create works with the chosen look.** (Android, iOS and web; the strings `looks_no_photos`, `looks_reset_photos`, `create.pick_not_photos`, `create.pick_reset_photos`, `looks.no_photos`, `looks.reset_photos` no longer exist.)
37. A look chosen before attaching media is still chosen after attaching it, and after removing it; the Look chip never changes by itself when media is attached or removed.
38. No line anywhere (Create, video page, Videos list) says a look "is not used with your own photos".

## 8. Build slices for the clients

| # | Slice | Effort | Ships first? |
|---|---|---|---|
| C0 | **Remove lv mode and the look gate** from Android Create (section 6 code list and strings; look gate needs server M0 too) so photos and videos use one path again; keep it behind the existing switch until C1; remove the upload question and the 5-second notices | **S** | **Yes, first** (the regression disappears; the lead already plans `LV_API_BASE` blank) |
| C1 | Android Create dock: strip, counter row, status line, estimate line, price on Create, example chips, normal length chip, "Options: sound" switch | **M** | after C0 |
| C2 | Android grid sheet (filter, select, remove, undo, per-item state), library picker with videos selectable and the bottom bar | **M** | with C1 |
| C3 | Android eager uploads (queue on attach, 3 at a time, resume, foreground service, metered rule, "Use mobile data", Settings row), no confirmation sheets | **L** | after C1 (needs server whole-file slots, R240 S1) |
| C4 | Android progress: Videos row states, progress detail, notifications, result "What we used" | **M** | after server phases (R240 S2) |
| C5 | Android attach menu overlay fix (R238 section 3.3) | **S** | **can ship with C0** |
| C6 | iOS: C0 to C2 equivalents (PHPicker, Menu, sheets) | **L** | after Android |
| C7 | iOS uploads (background URLSession, Wi-Fi hold) and progress | **L** | after C6 |
| C8 | Web: composer dock, grid dialog, drag and drop, paste, keyboard, uploads in tab | **L** | after iOS |

Order: **C0 + C5** (hours, ships first) → C1 + C2 → C3 → C4 → iOS → web. Server dependencies are R240's S1 (any-length cuts, whole-file upload) and S2 (phases, quote with `credits`/`eta`/`capacity`).

## 9. Assumptions waiting on R240 and open questions

**Assumptions (design with these until R240's addendum confirms):**
1. The quote returns one `credits`, `eta.max_s`, `capacity.fits_all`/`usable_estimate`, `auto_minutes`, `limit.max_items` (R240 section 1: yes).
2. The server accepts a request whose uploads are still running (the client holds the request until the last item is up, or the server waits) and **the price shown at Create is the price charged** (never higher), refunds as today.
3. Phases are `uploading`, `understanding`, `planning`, `cutting`, `making`, `finishing` with `phase_done`/`phase_total` (R240: yes).
4. Language of videos is detected automatically (the "Language spoken in the video" and "mixes languages" options go).
5. Unattached uploads are removed after 7 days (R240 Q5); removing an item deletes its copy at once.
6. `left_out_line` and `partial_line` are server text in en/es; `used_items` exists for the "What we used" sheet (optional; the sheet is skipped if absent).
7. A "trim" is `start_s`/`end_s` per source (R240 S1).
8. The cap is 500 (today the server says 300: R230 table; another agent is changing it).
9. The look gate is removed server-side (R240 addendum M0): the person's chosen look is kept with media and the cartoon stage shows their photo or video. Until M0 ships, the client removal alone would let the server silently force `real`: ship M0 first or together.

**For R238 (attach popup):** implement 3.3 exactly (own layer, 8 dp above, 2 rows, offline/full states, sheet fallback), remove the hint card inside the composer.

**Open questions for the owner (max 4), with my recommendation:**
1. **Sound** (R240 Q1): keep original sound where people speak, narration around it, one Options switch default on. *Recommend: yes.*
2. **Mobile data**: big uploads wait for Wi-Fi by default with one-tap "Use mobile data". Or always upload on mobile data? *Recommend: wait for Wi-Fi above 100 MB; it is the only thing that can cost the person real money.*
3. **Eager upload**: start uploading when attached (instant Create, small risk of orphan uploads removed after 7 days) rather than on Create. *Recommend: yes.*
4. **Price visibility**: show only the number on Create, no breakdown. *Recommend: yes; revisit when real prices are known (R240 Q2).*

## 10. Mockups

All 412 x 915 phone screens at 2x, dark first; index with one line per image: `docs/media/r242/README.md`.
