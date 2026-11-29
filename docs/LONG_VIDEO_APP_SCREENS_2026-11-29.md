# Long-video summaries: the app screens (R223, rework 2, design only, 29 Nov 2026)

Status: **design, no code, no spend (USD 0)**. Mockups: `docs/media/r223/` (8 boards, 390x844 phones, dark first; generator in `docs/media/r223/src/`). Build plan for the three clients: `docs/LONG_VIDEO_APP_BUILD_PLAN_2026-11-29.md`. Backend facts: `LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md` (with the R222 additions: list route, `capabilities.long_video`, `plan_no_long_video`, `daily_limit` by plan), `LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md` (branch `lv-list-knobs`: what the backend does for a Create-led flow, gaps G1 trim and G2 photos, the six-step removal of the 5-second clip path), the real 2-hour run (24 credits, 120 min, summary 5:00, 14 moments) and slice 6 (ETA 260 s / 390 s = "about 4 to 7 minutes" for 120 min).

## 0. What changed in this rework (owner feedback, 29 Nov)

The owner attached his 16:51 phone video (about 7 GB) in Create and got the old "Which 5 seconds?" picker. His rule: forget 5 seconds completely; the point of a summary is the ENTIRE video; the director picks the segments; a trim is fine but can be any length. The first version of this design had a separate "Summarize a long video" card and a quote screen. Both are gone.

| First version | Now |
|---|---|
| A card on Create opens the picker, then a Checking screen, then a Quote screen | **The attach button is the entry.** Attach a video and it becomes the footage of the Create screen itself. The quote is one live line inside Create. No card, no separate quote screen. |
| Text field was an optional "focus" in Options | **The Create text is the brief** (`prompt`): same big text, a 600 counter. |
| No way to cut the source | **Optional Trim**, start and end, any length (backend gap G1, being built: the price and the plan limit follow the trimmed length). |
| One video per summary | Up to 4 videos, one summary each, priced per video. |
| Photos not discussed | **Video wins:** photos stay on screen, dimmed, with one line saying they are not used. |
| The old 5-second picker, sound question and clip notices | **Removed everywhere** (section 7). |

## 1. The decisions in one table

| # | Decision | Why |
|---|---|---|
| 1 | **Entry: Create's attach button** ("From VideoMK" / "From your phone", unchanged). A video picked there is the whole footage of a summary. The attach menu and the system picker keep working as menus; what happens after the pick changes. | It is where the owner already tried. No new concept: "attach a video" now means "summarize this video". |
| 2 | **No separate card.** Replaced by a **one-time hint** on Create (board 1a: "Attach a long video. We will summarize it: you choose what to look for.", dismissible, shown once, only when `capabilities.long_video.available` and the person has never attached a video). | A permanent card would add 11 words to a screen already over the design bar's word budget and duplicate the attach button. The hint is the discoverability aid that costs nothing afterwards. |
| 3 | **The Create text is the brief.** With a video attached the empty placeholder becomes "What should we look for?" with three example chips ("The key decisions", "Only the goals", "The funniest moments") and a counter "0 / 600". Empty text = a summary of the whole video. The field stops at 600 (the server cuts silently after 600, so nothing is ever cut without the person seeing it). From character 300 one quiet line says "The first 300 characters matter most" (the timeline pass reads only those). | Backend facts of R222: `prompt` is data for both director passes, safety-checked once. |
| 4 | **Footage chip:** poster, file name, "2 h 0 min · 695 MB", **Trim** button (48 dp), remove. Several videos stack as several chips (max 4, `capabilities.long_video.max_videos`). | One chip per video; the list is the footage. |
| 5 | **Live line** under the chips: "24 credits · about 5 min summary / Takes about 4 to 7 min. You can leave the app." It updates (debounced 400 ms) on attach, trim and length change from the free `POST /long-videos/quote`. The Create button carries the same number ("Create ⚡ 24"). | Replaces the quote screen: the price is where the person decides. |
| 6 | **Summary length = Create's own length chip.** With a video attached the chip reads "Auto · 5 min" (default; `target_seconds` not sent: 10 % of the video, at least 30 s, at most 5 min). Picking a value sends it as `target_seconds`; the director stays within about 15 %. | Lead's default. One chip, one meaning. |
| 7 | **Sound: the video's own sound is kept.** No music control in v1 (optional music is gap G4). | Lead's default; the engine renders the cuts with their original audio. |
| 8 | **Video + photos: the video wins.** Photos stay in the composer, dimmed ("2 photos"), with one visible line: "Photos are not used when you summarize a video." and a "Remove photos" action; removing the video brings the photos back at full strength. | Decision G2; keeps the person's input (design bar rule 9). |
| 9 | **Quote first, one tap, upload, automatic Start.** Tap Create: the request is saved in the durable queue (R205 / R216) with its `client_request_id`, Create closes (as it does for photos), the Videos tab shows the running banner. The upload runs, the exact price is asked again from the uploaded file, and `POST /long-videos` is called. **Credits are reserved at Start (when the upload ends), not at the tap.** A changed price asks the person again; a short balance keeps the upload (7 days). | A 20 GB upload takes tens of minutes; a second tap is the frozen screen the design bar forbids. |
| 10 | The client **never computes a price**: it shows `quote.credits`. It only formats. | The rule is the server's (1 credit per started 5 minutes of each video, no multiplier for 4K or length; trimmed length when trimmed). |
| 11 | Short videos take the same path (1 credit minimum, trim minimum 5 s). The default summary of a short video is at most its own length. **Not run live below 30 s**: the client keeps one constant, `MIN_SOURCE_SECONDS`, set to 5; set it to 30 (message "Videos under 30 s cannot be summarized yet") if the one live smoke advised by the backend note is not done before release. | Honest about the untested edge. |
| 12 | Progress shows stage words, a percent and an honest time. A deliberate exception to the design bar's "no step names, no percentages" for Making: there are no scenes to show and the wait is 5 to 60 minutes. | |
| 13 | Result: play, Share, Save, moments list. **No "Make shorter / longer" in v1** (the backend cannot re-select from a stored timeline yet); the length is chosen before, with the chip. | A disabled control for something that does not exist is worse than none. |

## 2. The flow (every state)

| State | Where | Leaves by |
|---|---|---|
| E1 Entry | Create, attach button (hint once) | the attach menu, the system picker |
| E2 Attached, checking | Create: a chip with a skeleton and "Checking your video…" (board 1b). The phone reads length, size, picture size, sound (a few seconds); then the first quote call. Create is disabled meanwhile ("Create" without a price). **No safety scan here:** the server reads nothing before the upload; the safety check runs in the first seconds after Start (stage Checking). | ready, or an error row of section 3.4 |
| E3 Ready | Create with chip, brief, live line, chip "Auto · 5 min", Create ⚡N (boards 1c, 8) | type, Trim, change length, Create |
| E4 Trim | the Trim screen (board 2a), back to E3 | Done, Reset, close |
| E5 Limits | the live line is replaced by a note and the button by the way out (boards 2b, 2c) | Trim the video, See plans, wait |
| E6 Several | chips stack, one line with the total (board 8) | as E3 |
| S1 Sent | Create closes; Videos shows the Making-style banner "Long video summary · Uploading" (board 4a) | tap the banner for Progress |
| S2 Upload sheet | R216 size sheet from 1 GB: when the Create tap finds a big file (Android bottom sheet, iOS confirmation dialog, web dialog; boards 6a, 6b) | choose |
| S3 Waiting for Wi-Fi | banner, list chip, progress line (R216 hold) | Wi-Fi returns |
| P1 Uploading | Progress, stage 1 (3a) | upload done, auto Start; or Stop |
| P2 Working | Progress, stages 2 to 6 (3b, 3c); two or more videos: per-video rows (3d) | done, degraded, failed, cancelled |
| P3 Needs a tap | the upload ended but the price changed, or credits are short (copy in 3.6) | Continue, Get credits, Stop |
| R1 Ready | Result (5a); degraded variant adds the server's note and the half refund | Share, Save, play, moments |
| F1..F6 | failure states (3.8; boards 5b to 5d) | one action each |
| L1 List | Long videos, 3 items (4b) / empty (4c) | open item, Choose a video |

Taps from launch (signed in): New video (1), attach and pick (2), Create (3). Three taps, the design bar's rule 5.

### 2.1 What the Create tap does (idempotent)

1. Writes the request to the durable queue: local file reference, trim, the brief, `target_seconds`, language options, the credits shown, and **one `client_request_id` per video set** (generated here, kept until the job is terminal). Create closes; the banner appears.
2. Upload with `multipart: true` (resumable part by part, the R216 path).
3. `POST /long-videos/quote` with the `upload_id`s (and `trim`): equal to the shown price, continue; different, state P3 and ask; `ok: false` (plan limit with the real length) returns the person to Create with the 2b note.
4. `POST /long-videos` with `prompt`, `target_seconds`, `videos:[{upload_id, name, trim?}]`, `language`, `mixed_languages`, `client_request_id`, `ctx`. The same key again answers `duplicate: true` with the first job and charges nothing.

## 3. Screens, states and exact copy

Keys are the Android names (`lv_*`); iOS uses the same words with dots (`lv.brief.placeholder`), web the same in `app-longvideo.en/es.json`. `{x}` is a placeholder. Texts marked **server** arrive already translated (`X-Locale`) and are shown **as they come**, never rewritten, never joined to a client sentence that could contradict them. The apps ship English and Spanish only; **German is not shipped, so there is none here**.

Number formats (same function on the three clients, golden tests):
* Length: under 60 min `N min`; from 60 `H h M min` (`2 h`, `1 h 12 min`); in sentences "about 30 minutes", "about 2 hours". Under a minute `N s`.
* ETA (round half up, so 6.5 is 7): `a = max(1, round(p50 / 60))`, `b = max(a, round(p90 / 60))`; if `a == b` one number. 260 s / 390 s gives "4 to 7". With several videos the quote's own p50/p90 are used as they come.
* Plan limit shown = `max_minutes_allowed` rounded **down** to whole minutes (Pro 31 min, Max 2 h 3 min, Free 6 min).
* Credits: "1 credit", "24 credits"; Spanish "1 crédito", "24 créditos"; always from the answer.

### 3.1 Entry: the attach button and the one-time hint (board 1a)

The attach button, its two-item menu and the system picker are unchanged. After a video is picked the old clip path is no longer called (section 7).

| Key | English | Español |
|---|---|---|
| `lv_hint_title` | Attach a long video | Adjunta un video largo |
| `lv_hint_body` | We will summarize it: you choose what to look for. | Lo resumiremos: tú eliges qué buscar. |
| `lv_hint_ok` | Got it | Entendido |
| `lv_row_title` (Videos tab row) | Long videos | Videos largos |
| `lv_banner_title` (Videos tab, running job) | Long video summary | Resumen de video largo |

The hint appears once above the attach button (a popover that does not cover it), is dismissed by "Got it" or by attaching, is never shown again, and is hidden when the plan has no long videos. Menu items stay "From VideoMK" and "From your phone". **From VideoMK** (My media): a video of the library is a valid footage only when the backend can start from a library item (gap G3); until then the library tab shows videos dimmed with "Choose it from your phone to summarize" (`lv_library_hint` / "Elígelo desde tu teléfono para resumirlo") and never silently ignores a tap.

### 3.2 Create with a video attached (boards 1b, 1c, 1d, 8, 9)

Layout, top to bottom: close; the brief (the big Create text, or its placeholder); the counter line; example chips while the text is empty; the footage chip(s); the photos block when there are photos; the live line or a limit note; then the dock: attach (with a badge), mic, Options; the length chip; the one gradient button; the credits line. The format and look pills are hidden while a video is attached (a summary keeps the source's picture and sound).

| Key | English | Español |
|---|---|---|
| `lv_brief_placeholder` | What should we look for? | ¿Qué debemos buscar? |
| `lv_brief_help` | Anything to focus on? Optional. | ¿Algo en lo que centrarse? Opcional. |
| `lv_brief_counter` | {n} / 600 | {n} / 600 |
| `lv_brief_first300` | The first 300 characters matter most. | Los primeros 300 caracteres son los más importantes. |
| `lv_brief_ex1` / `ex2` / `ex3` | The key decisions / Only the goals / The funniest moments | Las decisiones clave / Solo los goles / Los momentos más divertidos |
| `lv_footage_checking` | Checking your video… | Revisando tu video… |
| `lv_footage_meta` | {len} · {size} | {len} · {size} |
| `lv_trim` | Trim | Recortar |
| `lv_trimmed` | Trimmed | Recortado |
| `lv_trim_meta` | {from} to {to} · {len} of {total} | {from} a {to} · {len} de {total} |
| `lv_footage_remove_a11y` | Remove video | Quitar video |
| `lv_length_auto` | Auto · {len} | Auto · {len} |
| `lv_live_main` | {credits} · about {len} summary | {credits} · resumen de unos {len} |
| `lv_live_sub` | Takes about {t}. You can leave the app. | Tarda unos {t}. Puedes salir de la app. |
| `lv_live_multi_main` | {credits} · about {len} each summary | {credits} · resumen de unos {len} cada uno |
| `lv_live_multi_sub` | {n} videos, one summary each. Takes about {t}. You can leave the app. | {n} videos, un resumen de cada uno. Tarda unos {t}. Puedes salir de la app. |
| `lv_photos_aside` | Photos are not used when you summarize a video. | Las fotos no se usan cuando resumes un video. |
| `lv_photos_remove` | Remove photos | Quitar fotos |
| `lv_photos_count` | {n} photos | {n} fotos |
| `lv_max_videos` | You can summarize up to {n} videos at once. | Puedes resumir hasta {n} videos a la vez. |
| `lv_short_video` | This video is {len}. The summary will be that long at most. | Este video dura {len}. El resumen durará eso como máximo. |
| `lv_no_sound` | This video has no sound. The summary will use only the pictures. | Este video no tiene sonido. El resumen usará solo las imágenes. |
| `lv_err_unreadable` | We couldn't read this video. Try another one. | No pudimos leer este video. Prueba con otro. |
| `lv_err_too_big` | This video is {size}. The most we can summarize is 20 GB. | Este video pesa {size}. Lo máximo que podemos resumir es 20 GB. |
| `lv_offline_price` | The price will show when you are online. | El precio aparecerá cuando tengas conexión. |
| (existing) Create button, `credits left` caption | Create / {n} credits left | Crear / {n} créditos |

Rules:
* The brief is never edited by the app. Dictation and the mic work as in Create. Pasting over 600 cuts at 600 and says so once, with the counter turning to the warning colour and an icon (not colour alone).
* **Options sheet** while a video is attached shows only a "Video" section: `lv_opt_lang` (Language spoken in the video / Idioma que se habla en el video; default "Same as the app: {language}" / "Igual que la app: {language}") and `lv_opt_mixed` ("The video mixes languages" / "El video mezcla idiomas", help "Turn this on if people switch between languages. It costs nothing extra." / "Actívalo si la gente cambia de idioma al hablar. No cuesta nada extra."). They send `language` and `mixed_languages`. The normal options (voice, music, look, format) are hidden: they do not apply.
* The chip choices are the length chip's own, plus Auto; the plan's normal-video length cap does not apply to a summary (the API takes 1 s to 1 h). The lead confirms this (gap G10).
* A 5th video: `lv_max_videos`, the picker does not add it. Total price = sum of the quote's `videos[].credits`.
* Offline at attach: the chip shows the facts read on the phone; the line is `lv_offline_price`; Create is allowed (the durable queue waits for the network) and the price is checked at Start.
* The Create button keeps the word "Create" (same word, same place) with the price; the live line says what it will make.

### 3.3 Trim (board 2a)

Any length. Rules from G1: `0 <= start < end <= duration`, at least 5 seconds; price and plan limit follow the trimmed length; the result cut list stays in source time.

| Element | Behaviour |
|---|---|
| Preview | the start frame (a still from the phone's file), with "Start frame · 20:00"; dragging a handle scrubs it |
| Strip | about ten frames across the width, the part outside the selection dimmed, two lavender handles (44 x 76 pt hit area, wider than drawn) |
| Fields | "Start 20:00" and "End 1:20:00" as tappable time fields (keyboard for exact times), each with minus and plus (44 pt) moving 10 s, press and hold for 1 min; **the buttons are the accessible way** (handles alone are not enough for VoiceOver or switch users) |
| Rows | Length "1 h 0 min of 2 h 0 min"; Price "12 credits (24 for the whole video)" (live quote with `trim`, updated after a short pause while the person moves a handle) |
| Done / Reset | Done (the one gradient button) returns to Create with the chip showing "Trimmed", "20:00 to 1:20:00 · 1 h 0 min of 2 h 0 min"; Reset restores the whole video |
| Until G1 ships | **the Trim button is not drawn** (a control the server ignores is a lie). **(gap G1, confirm how the app learns the server can trim: a capability flag is cleanest)** |

| Key | English | Español |
|---|---|---|
| `lv_trim_title` | Trim | Recortar |
| `lv_trim_reset` | Reset | Restablecer |
| `lv_trim_start` / `lv_trim_end` | Start / End | Inicio / Fin |
| `lv_trim_frame` | Start frame · {t} | Fotograma de inicio · {t} |
| `lv_trim_len` | Length / {len} of {total} | Duración / {len} de {total} |
| `lv_trim_price` | Price / {n} credits ({m} for the whole video) | Precio / {n} créditos ({m} por el video completo) |
| `lv_trim_help` | The buttons move by 10 s; hold for 1 min. You can also drag the handles. | Los botones mueven 10 s; mantén pulsado para 1 min. También puedes arrastrar los tiradores. |
| `lv_trim_min` | The trimmed part must be at least 5 seconds. | La parte recortada debe durar al menos 5 segundos. |
| `lv_trim_done` | Done | Listo |
| `lv_trim_start_a11y` / `end_a11y` | Start of the part, {t}. Adjustable. | Inicio de la parte, {t}. Ajustable. |

### 3.4 Limits and refusals on Create (boards 2b, 2c)

| Situation | Where it comes from | English | Español | Action |
|---|---|---|---|---|
| Over the plan limit | `ok: false`, `issues`, 403 `plan_limit` | `lv_over_body`: **This video is {len}.** {plan} allows up to {max}. Trim it to {max} or less, or see Max (up to {top}). | **Este video dura {len}.** {plan} permite hasta {max}. Recórtalo a {max} o menos, o mira Max (hasta {top}). | The button becomes **Trim the video** (`lv_cta_trim`, opens Trim; no dead end); "See plans" in the note |
| Over the limit on Max | same | This video is {len}. The most we can summarize is {max}. Trim it to {max} or less. | Este video dura {len}. Lo máximo que podemos resumir es {max}. Recórtalo a {max} o menos. | Trim the video |
| Not enough credits | 402 `insufficient_credits` / `enough_credits: false` | **server**: "This needs {needed} credits and you have {balance}." | **server** | **Get credits** (`lv_get_credits`: Get credits / Obtener créditos) opens the wallet; after the upload the upload is kept |
| Only free credits | 402 `free_not_available` | **server** | **server** | See plans |
| Plan has long videos off, upgrade named | 403 `plan_no_long_video` with `requires_plan` (and `long_video.enabled: false`) | `lv_locked`: Summarizing a video is part of {plan}. (the server `message` is the fallback) | Resumir un video forma parte de {plan}. | See plans; the chip stays; Create disabled |
| Not available at all | `available: false`, `requires_plan: null`, or the `.top` message | **server**: "Long-video summaries are not available right now." | **server** | the video chip is removed with that sentence; photos keep working |
| Paused by the owner | `paused: true` / 503 `paused` | **server** ("Long-video summaries are briefly paused. Please try again in a little while.") | **server** | OK |
| Daily limit (by plan: Free 2, Pro 10, Max 30) | 429 `daily_limit` (`limit`, `plan`, `resets_at`, `resets_in_seconds`) | **server** plus `lv_daily_when`: You can start another after {time}. | **server** plus Puedes empezar otro después de las {time}. | Disabled button `lv_daily_cta`: Available after {time} / Disponible a las {time}; footnote `lv_daily_foot`: The limit resets every day at {time} your time. / El límite se reinicia cada día a las {time}, hora local. `{time}` = now + `resets_in_seconds`, in local time. |
| Offline | no answer | `lv_offline_price` (above) | | none needed |
| Server problem | 5xx, 429 without a code, unreadable body | `lv_err_server`: VideoMK had a problem, not your connection. We keep trying, or tap Try again. | VideoMK tuvo un problema, no tu conexión. Seguimos intentando, o toca Reintentar. | automatic retry (R217 timings), Try again |
| Connection | timeout, no network | `lv_err_conn`: We couldn't reach VideoMK. Check your connection, then tap Try again. | No pudimos conectar con VideoMK. Revisa tu conexión y toca Reintentar. | same |
| Sign-in | 401 after one refresh | `lv_err_signin`: Please sign in again to continue. | Vuelve a iniciar sesión para continuar. | opens sign-in |

A disabled button always says why ("Available after 01:00", contrast 7.07:1 dark) and is `aria-disabled`, never a faded gradient. Cost is never shown in USD. `daily_jobs` in `capabilities` is only a number (jobs used today are not exposed: gap G8), so the daily note appears at the refusal.

### 3.5 Upload size sheet (boards 6a, 6b: reuse of R216)

Same component and thresholds as the media add (from 1 GB, mobile-data line, Wi-Fi hold); it appears after the Create tap when the file is big. New strings only because the verb changes.

| Key | English | Español |
|---|---|---|
| `lv_offer_title` | Upload this video? | ¿Subir este video? |
| (R216, reused) `mvid_estimate_*` | {size} · About {t} on this connection | {size} · Unos {t} con esta conexión |
| (R216, reused) `mvid_offer_mobile` | You are on mobile data. This will use {size}. | Estás con datos móviles. Esto usará {size}. |
| `lv_offer_wifi` / `lv_offer_now` | Upload when on Wi-Fi / Upload now | Subir con Wi-Fi / Subir ahora |
| (R216, reused) `mvid_status_wifi` | Waiting for Wi-Fi | Esperando Wi-Fi |

With a trim, the size line is the size of the whole file (the phone sends the whole file; the server reads only the range). Uploading only the trimmed range is not in v1.

### 3.6 Progress, notifications and cancel (boards 3a to 3d, 4a)

Stages in plain words (done = check, now = ring, later = hollow; icon and word):

| Step (EN) | Paso (ES) | Explanation under the current step (EN / ES) | API signal |
|---|---|---|---|
| Uploading | Subiendo | Sending it. You can leave the app. / Enviándolo. Puedes salir de la app. | the app's own upload |
| Checking | Revisando | Making sure we can read it. / Comprobando que podemos leerlo. | `probe` (5): safety of the brief, probe |
| Listening | Escuchando | Reading what is said, part by part. / Leyendo lo que se dice, parte por parte. | `chunks`, `merge` (15 to 55) |
| Finding the best moments | Buscando los mejores momentos | Choosing what matters most. / Eligiendo lo más importante. | `timeline`, `reduce`, `select` (62 to 78) |
| Cutting | Cortando | Putting the moments together. / Uniendo los momentos. | `render` (88, 93 while joining) |
| Finishing | Terminando | Getting your summary ready. / Preparando tu resumen. | `result` (97), `done` |

Rules: a step never goes backwards; the percent is the API's `progress[i].pct` (never starts at 0: probe is 5) and, during upload, the percent of bytes; the bar does not creep between polls. `queued` shows "Waiting to start". **Several videos** (board 3d): one row per video (poster, name, "Cutting · 88% · about 1 min left", mini bar) under "2 summaries / 34 credits · one summary for each video"; tapping a row opens that video's step list; Stop all stops the job (the contract cancels per job). The banner on Videos says "2 summaries running".

| Key | English | Español |
|---|---|---|
| `lv_progress_title` | Long video summary | Resumen de video largo |
| `lv_progress_multi_title` | {n} summaries | {n} resúmenes |
| `lv_progress_multi_sub` | {credits} · one summary for each video | {credits} · un resumen de cada video |
| `lv_progress_line` | {step} · {pct}% | {step} · {pct}% |
| `lv_waiting_start` | Waiting to start | Esperando para empezar |
| `lv_eta_left` | About {n} min left | Faltan unos {n} min |
| `lv_eta_upload` | {size} · about {t} left (size only without a measured speed) | {size} · faltan unos {t} (solo el tamaño sin velocidad medida) |
| `lv_eta_overrun` | Taking longer than usual. We're still working on it. | Está tardando más de lo normal. Seguimos trabajando. |
| (existing) `making_notify` / `making_notify_off` | Tell me when it's ready / Notifications are off for VideoMK in your phone's settings. | Avísame cuando esté listo / Las notificaciones de VideoMK están desactivadas en los ajustes del teléfono. |
| `lv_leave_note` | If you close the app, we keep working. Open VideoMK later: your summary will be in Long videos. | Si cierras la app, seguimos trabajando. Abre VideoMK más tarde: tu resumen estará en Videos largos. |
| `lv_reconnecting` | Reconnecting… (after two failed polls, with `lv_err_conn` or `lv_err_server` under it; never shown as a failed job) | Reconectando… |
| `lv_price_changed` | The video is a little longer than your phone said, so the price is now {n} credits. Continue? | El video dura un poco más de lo que indicó tu teléfono, así que el precio ahora es de {n} créditos. ¿Continuar? |
| `lv_price_changed_cta` | Continue / Stop | Continuar / Detener |
| `lv_wait_credits` | Your video is uploaded. Add credits to start the summary. (then the **server** sentence "This needs {needed} credits and you have {balance}.") | Tu video está subido. Agrega créditos para empezar el resumen. (y la frase del **servidor**) |

ETA: `eta_seconds` (what is left at the median, never under 60 s while running), counted down locally between polls but never below "About 1 min left"; `null` with `eta_overrun: true` shows `lv_eta_overrun`, no number.

What happens when the app is closed (said once in `lv_leave_note`, and true):

| Phase | Android | iOS | Web |
|---|---|---|---|
| Upload | the R216 upload service and WorkManager; on Android 15 the foreground-service limit can pause it until the app opens (R216 section 9) | background URLSession (R216) | the tab must stay open ("Keep this tab open until the upload finishes."), shown only on web while Uploading |
| Server work after Start | continues whatever the phone does | same | same |
| Telling the person | **Firebase push is not set up.** A one-time WorkManager job at the p90 time polls the job and posts the exact local notification; retries every 5 min for an hour | a local notification scheduled at Start + p90: "Your long video summary should be ready. Open VideoMK to see it." (neutral, the app cannot ask the server while closed); replaced by the exact one if the app sees the result first | browser notification only with permission and an open tab; tab title shows a dot |
| Next time the app opens | the list refreshes first, a banner says what changed | same | same |

| Key | English | Español |
|---|---|---|
| `lv_notify_ready_title` / `text` | Your summary is ready / {title} · {len} · {n} moments | Tu resumen está listo / {title} · {len} · {n} momentos |
| `lv_notify_failed_title` / `text` | Your summary didn't finish / Open VideoMK to see what happened. | Tu resumen no se terminó / Abre VideoMK para ver qué pasó. |
| `lv_notify_maybe_title` / `text` (iOS fallback) | Your long video summary should be ready / Open VideoMK to see it. | Tu resumen de video largo debería estar listo / Abre VideoMK para verlo. |
| `lv_notify_channel` | Long video summaries | Resúmenes de video largo |

**Cancel** (the Stop button; never red, red is for delete only; the dialog holds the consequence):

| Phase | Key | English | Español |
|---|---|---|---|
| During upload | `lv_stop_up_title` / body | Stop the upload? / Nothing was charged. | ¿Detener la subida? / No se cobró nada. |
| | buttons | Keep uploading / Stop upload | Seguir subiendo / Detener subida |
| After Start (`can_cancel`) | `lv_stop_title` / body | Stop this summary? / You get all {n} credits back. The summary is not made. | ¿Detener este resumen? / Recuperas los {n} créditos. El resumen no se hace. |
| | `lv_stop_delete` (Android switch, default on; iOS second destructive action) | Also delete the uploaded video / Stop and delete the uploaded video | Borrar también el video subido / Detener y borrar el video subido |
| | buttons | Keep going / Stop summary | Seguir / Detener resumen |
| After it | **server** `user_message` (`lv.cancelled`, `lv.cancelled_none`) in the list item and the cancelled screen | **server** | **server** |

Refund rule (contract): a video that has not finished gets **all** its credits back, once; a finished video stays charged, a degraded one gets half back. With several videos the sentence uses the job answer's `credits` for the total, not a client sum.

### 3.7 Result (board 5a)

| Element | Behaviour |
|---|---|
| Player | `result.videos[i].summary_video_url`, a signed link valid `expires_in` = 3600 s; on 403 or expiry the app asks `GET /long-videos/{id}` again and resumes at the same position. The summary keeps the video's own sound. |
| Several videos | a segmented control at the top, one summary per video ("1 · NASA_Crew2…", "2 · Interview…"); each has its own moments, Share and Save. A video that failed shows its failure state inside its segment, the others are delivered (contract). |
| Title | the brief if any, else the file name the app sent (`name`), else `lv_default_title` ("Summary of a {src} video"). |
| Primary action | **Share** (gradient): the file, not the signed link (it dies in an hour). |
| Secondary | **Save**: Android MediaStore (no permission on 10+), iOS add-only photo access (`NSPhotoLibraryAddUsageDescription`), web download. A 5-minute summary is about 47 MB. |
| Moments | `selection.segments[]` (14 in the run). Row = number, the model's `reason` (two lines at most), "{t} in your video · {d}". **Tap plays the summary from that moment** (`cut_list[i].out_start`). The film button (last element) opens the **original on this phone** at `src_start`, only when the file is still on the phone. With a trim, the source time shown is the real source time (the cut list stays in source time). |
| Credits | "24 credits used", and "returned" when `credits.refunded` is above 0 |
| Keep | "We keep this summary for 30 days" (results 30 days, originals 7) |
| More menu | "Delete the uploaded video". **There is no "delete summary" in the API**, so none is drawn. |
| Speakers | never shown (labels restart every 10 minutes) |
| Not in v1 | Make shorter / longer, edit moments, add music |

| Key | English | Español |
|---|---|---|
| `lv_result_title` | Your summary | Tu resumen |
| `lv_result_meta` | {dur} · from a {src} video · {n} moments | {dur} · de un video de {src} · {n} momentos |
| `lv_share` / `lv_save` | Share / Save | Compartir / Guardar |
| `lv_saved` | Saved to your phone | Guardado en tu teléfono |
| `lv_save_failed` | Couldn't save. Check your storage and try again. | No se pudo guardar. Revisa tu espacio e inténtalo de nuevo. |
| `lv_moments` | Moments | Momentos |
| `lv_moment_row` | {t} in your video · {d} | {t} en tu video · {d} |
| `lv_show_all` | Show all {n} | Ver los {n} |
| `lv_open_original_a11y` | Open in your original video at {t} | Abrir en tu video original en {t} |
| `lv_credits_used` / `lv_credits_used_returned` | {n} credits used / {n} credits used, {r} returned | {n} créditos usados / {n} créditos usados, {r} devueltos |
| `lv_keep_note` | We keep this summary for 30 days. Save it to your phone to keep it for good. | Guardamos este resumen 30 días. Guárdalo en tu teléfono para conservarlo. |
| `lv_delete_original` / `_body` | Delete the uploaded video / We delete the copy we hold of your video. The summary stays. | Borrar el video subido / Borramos la copia que tenemos de tu video. El resumen se queda. |
| `lv_degraded_note` | **server** `lv.degraded`: "Part of this video had no usable speech, so its summary is based on the pictures there. Half of the credits for it were returned." | **server** |
| `lv_expired` | This summary is no longer kept. It was removed after 30 days. | Este resumen ya no se guarda. Se borró pasados 30 días. |
| `lv_default_title` | Summary of a {src} video | Resumen de un video de {src} |

### 3.8 Failures (boards 5b to 5d) and what each does

Body text is the server's `user_message` (or the 4xx `message`) whenever one exists; the client owns only the title, the credits chip and the buttons. A failure keeps everything the person had; one primary action.

| Case | Signal | Title (EN / ES) | Body | Chip | Buttons |
|---|---|---|---|---|---|
| Blocked by the safety check (brief or the words of the video) | `LvBlocked`, terminal | Summary not made / Resumen no hecho | **server**: "We can't make a summary of this video. If you had something else in mind, try a different request or video." The rule is never named, no accusation | `lv_chip_returned`: {n} credits returned / {n} créditos devueltos (from `credits.refunded`) | Choose another video; Back to long videos. **No retry.** |
| Account paused (3 safety stops in 24 h) | 403 `account_paused`, `can_retry: false` | Paused for now / En pausa por ahora | **server**: "Video creation is paused on your account for now. Please try again later." No timer, no polling | `lv_chip_none`: Nothing was charged / No se cobró nada | OK. Status, list and cancel still work. |
| Temporary failure | `retry_kind: continue` | It didn't finish / No se terminó | **server** `user_message`, then `lv_continue_price` | returned | **Continue** with the price on the button / Not now. `POST /resume`; 409 `still_settling`: the server sentence |
| Unknown error | `try_again` | It didn't finish | **server** | returned | **Try again** with the price: a NEW Start, a NEW `client_request_id` |
| Longer than the plan, unreadable, original gone | `LvPlanLimit`, `LvUnreadable`, `LvSourceMissing` | It didn't finish | **server** | returned | Plan limit: Trim the video; unreadable: Choose another video; source missing: Upload again (if the file is still on the phone) |
| Cost cap of the job | `CostHardCapExceeded`, `none` | It didn't finish | **server** | `lv_chip_none` when `credits.charged` is 0 | OK, no button |
| Degraded (not a failure) | `degraded: true` | Your summary | the result with `lv_degraded_note` and `lv_credits_used_returned` | | as Result |
| Cancelled | `cancelled` | Summary stopped / Resumen detenido | **server** | | Choose a video |
| Two resumes used | terminal `none` | It didn't finish | **server** ("You do not need to do anything") | returned | OK |

"You were not charged" is shown only from the numbers (`credits.charged == 0`), never from the error kind.

| Key | English | Español |
|---|---|---|
| `lv_fail_not_made` / `lv_fail_paused` / `lv_fail_unfinished` / `lv_cancelled_title` | Summary not made / Paused for now / It didn't finish / Summary stopped | Resumen no hecho / En pausa por ahora / No se terminó / Resumen detenido |
| `lv_chip_returned` / `lv_chip_none` | {n} credits returned / Nothing was charged | {n} créditos devueltos / No se cobró nada |
| `lv_continue` / `lv_not_now` / `lv_ok` | Continue / Not now / OK | Continuar / Ahora no / Aceptar |
| `lv_continue_price` | We returned your {n} credits. Continuing takes them again and keeps the work already done. | Te devolvimos los {n} créditos. Al continuar se cobran otra vez y se conserva el trabajo ya hecho. |
| `lv_see_plans` / `lv_back_to_list` / `lv_pick_another` | See plans / Back to long videos / Choose another video | Ver planes / Volver a videos largos / Elegir otro video |

### 3.9 The list (boards 4b, 4c)

Where: the Videos tab "Long videos" row (when the person has at least one job) and the banner of a running job; the empty state's **Choose a video** opens Create with the attach flow. Data: `GET /long-videos?limit=&cursor=` (R222): each item is the job answer plus `source {videos, minutes, name?}`, `prompt` (first 140 characters), `result` (signed links, or `{expired: true, kept_days: 30}`). The list shows the last 90 days. Refresh on open and pull; every 15 s while a job is active and the screen is on.

| Part | Rule |
|---|---|
| Poster | 128 x 72, radius 14. Ready: a frame of the summary taken on the phone from `summary_video_url` (R222 has no poster field: gap G6). Not ready: the brand gradient tile with the film glyph. |
| Title | `prompt` (140) if any, else `source.name`, else "Summary of a {src} video" |
| Meta | working or waiting: `{src} · {n} credits`; ready: `{out} from {src} · {n} credits`; failed or cancelled: `{src} · {n} credits returned`; several videos: "{n} videos · {src} total" |
| Chip | text always, icon always, colour second |

| Status | Chip EN | Chip ES | Look |
|---|---|---|---|
| waiting for Wi-Fi | Waiting for Wi-Fi | Esperando Wi-Fi | idle |
| `queued` | Waiting to start | Esperando para empezar | idle |
| uploading (phone-side) | Uploading · {pct}% | Subiendo · {pct}% | working |
| running | {step} · {pct}% | {step} · {pct}% | working |
| done | Ready | Listo | success |
| degraded | Ready · partly from pictures | Listo · en parte con imágenes | warning |
| failed | Didn't finish | No se terminó | danger |
| cancelled | Cancelled | Cancelado | idle |
| `result.expired` | Expired | Caducado | idle |

| Key | English | Español |
|---|---|---|
| `lv_empty_title` / `lv_empty_body` / `lv_empty_cta` | No long videos yet / Summarize a video of up to {max} into a 5-minute highlight video. / Choose a video | Aún no hay videos largos / Resume un video de hasta {max} en un video destacado de 5 minutos. / Elegir un video |
| `lv_list_title` | Long videos | Videos largos |
| `lv_list_load_failed` | the R217 sentence by class (`lv_err_conn`, `lv_err_server`, `lv_err_signin`), the last good list kept on screen with one line saying so; `bad_cursor` 400: reload from the top silently | |

`{max}` is `capabilities.long_video.max_minutes` of the plan ("2 hours", "30 minutes").

## 4. Navigation

Create (attach, brief, Trim, live price) -> Create tap -> Create closes to Videos with the banner -> banner opens Progress -> Progress replaces itself with Result or a failure -> back goes to Long videos. Closing Progress with X leaves the job running. The R205 durable queue keeps the request through an app kill. Trim is a push from Create and returns to it with the chip updated.

## 5. Accessibility (WCAG 2.2 AA, HIG, Material 3)

### 5.1 Contrast of every token pair the screens draw (computed, `docs/media/r223/src/contrast.py`)

Text 4.5:1, large text and meaningful graphics 3:1. `text3` is used for nothing essential: the brief placeholder, counter, times and ETAs use `text2`.

| Pair | Used for | Theme | Ratio | Needs | Result |
|---|---|---|---|---|---|
| text / bg | titles, body | dark | 18.48:1 | 4.5:1 | pass |
| text / surface | card titles, list rows | dark | 17.00:1 | 4.5:1 | pass |
| text / surface2 | fields, tonal buttons | dark | 15.37:1 | 4.5:1 | pass |
| text2 / bg | captions, ETA line | dark | 8.49:1 | 4.5:1 | pass |
| text2 / surface | card body, row subtitle | dark | 7.81:1 | 4.5:1 | pass |
| text2 / surface2 | helper under a field | dark | 7.07:1 | 4.5:1 | pass |
| primary / surface | links, stage 'now' label | dark | 8.60:1 | 4.5:1 | pass |
| primary / primaryContainer | status chip (Ready, Working) | dark | 6.99:1 | 4.5:1 | pass |
| success / successContainer | chip 'Ready' | dark | 8.21:1 | 4.5:1 | pass |
| warning / warningContainer | chip 'Partly from pictures', limit note | dark | 8.22:1 | 4.5:1 | pass |
| text / warningContainer | limit note, photos note | dark | 12.60:1 | 4.5:1 | pass |
| text / primaryContainer | info note (daily limit) | dark | 13.82:1 | 4.5:1 | pass |
| text2 / bg (placeholder, counter) | brief placeholder, 0 / 600 counter | dark | 8.49:1 | 4.5:1 | pass |
| danger / surface | 'Didn't finish' title icon+text | dark | 6.62:1 | 4.5:1 | pass |
| text / dangerContainer | failure banner text | dark | 14.88:1 | 4.5:1 | pass |
| progress fill / track (non-text) | progress bar vs its track | dark | 6.79:1 | 3:1 | pass |
| text3 / surface (large only) | timestamps, 'Today' (never essential) | dark | 4.11:1 | 3:1 | pass |
| text / bg | titles, body | light | 18.24:1 | 4.5:1 | pass |
| text / surface | card titles, list rows | light | 19.50:1 | 4.5:1 | pass |
| text / surface2 | fields, tonal buttons | light | 16.98:1 | 4.5:1 | pass |
| text2 / bg | captions, ETA line | light | 5.74:1 | 4.5:1 | pass |
| text2 / surface | card body, row subtitle | light | 6.14:1 | 4.5:1 | pass |
| text2 / surface2 | helper under a field | light | 5.34:1 | 4.5:1 | pass |
| primary / surface | links, stage 'now' label | light | 6.51:1 | 4.5:1 | pass |
| primary / primaryContainer | status chip (Ready, Working) | light | 5.55:1 | 4.5:1 | pass |
| success / successContainer | chip 'Ready' | light | 5.31:1 | 4.5:1 | pass |
| warning / warningContainer | chip 'Partly from pictures', limit note | light | 5.56:1 | 4.5:1 | pass |
| text / warningContainer | limit note, photos note | light | 17.32:1 | 4.5:1 | pass |
| text / primaryContainer | info note (daily limit) | light | 16.62:1 | 4.5:1 | pass |
| text2 / bg (placeholder, counter) | brief placeholder, 0 / 600 counter | light | 5.74:1 | 4.5:1 | pass |
| danger / surface | 'Didn't finish' title icon+text | light | 4.83:1 | 4.5:1 | pass |
| text / dangerContainer | failure banner text | light | 16.47:1 | 4.5:1 | pass |
| progress fill / track (non-text) | progress bar vs its track | light | 5.22:1 | 3:1 | pass |
| text3 / surface (large only) | timestamps, 'Today' (never essential) | light | 3.17:1 | 3:1 | pass |
| white / action gradient start | primary button label | both | 8.24:1 | 4.5:1 | pass |
| white / action gradient end | primary button label (lightest point) | both | 5.28:1 | 4.5:1 | pass |
| white / brand gradient start | Making-style card text | both | 10.63:1 | 4.5:1 | pass |
| white / brand gradient end | Making-style card text (lightest point) | both | 6.73:1 | 4.5:1 | pass |
| white / poster badge (66% black over WHITE, worst case) | duration badge on any frame | both | 7.34:1 | 4.5:1 | pass |
| onPrimary / primary | tonal-on-primary label (dark) | dark | 9.34:1 | 4.5:1 | pass |

### 5.2 Touch targets

| Element | iOS | Android | Web |
|---|---|---|---|
| Close / back / remove video | 44 x 44 pt | 48 x 48 dp | 44 px |
| Trim button on the chip | 44 pt high | 48 dp high | 44 px |
| Trim handles, minus, plus | 44 pt hit area (handles wider than drawn) | 48 dp | 44 px |
| Create button | 56 pt | 56 dp | 48 px |
| List item / moment row / Options row / switch row | 72 / 64 / 56 / 64 pt | same in dp | same in px |
| Open-original button in a moment row | 44 pt | **48 dp** | 44 px |
| Switch | 52 x 32 pt plus a 64 pt row | M3 switch plus a 64 dp row (the row toggles) | `role="switch"`, the row is the label |

### 5.3 Focus and reading order (VoiceOver, TalkBack, web keyboard)

| Screen | Order |
|---|---|
| Create with a video | close, the brief (with its counter read as part of it: "Brief, optional, 17 of 600 characters"), examples, **footage chips (each: name and facts, then Trim, then Remove)**, photos block and its note, the live line, attach, mic, Options, length chip, **Create** (last), credits |
| Trim | close, Reset, preview, **Start field, Start minus, Start plus, End field, End minus, End plus** (the handles are `adjustable` elements, step 10 s), length and price rows, Done |
| Progress | close, the progress group (one element: "Listening, 34 percent, about 3 minutes left"), the step list, the notify switch, Stop; several videos: one element per video row |
| Result | back, more, (segments), player, title and meta, Share, Save, "Moments, list of 14 items", rows, keep note |
| List | back, items in order, Choose a video |
| Failure | back, icon (decorative, hidden), title (heading), body, chip, buttons |

Web: a visible 2 px primary focus ring with a 2 px offset; the Create bar never covers a focused element (scroll-padding = bar height). Escape closes Trim.

### 5.4 Screen reader labels

| Element | Label |
|---|---|
| Footage chip | "{name}, {len}, {size}" (trimmed: "{name}, trimmed, 20 minutes to 1 hour 20 minutes, 1 hour"); the poster is decorative |
| Live line | live region, polite; announced once after a price change settles ("24 credits, about 5 minute summary, takes about 4 to 7 minutes"), not on every keystroke |
| Counter | part of the brief field's description; at 600 an assertive "Limit reached" once |
| Photos note | read with the photos block; "Remove photos" is a button |
| Progress bar | role progress bar, value "34 percent", label "Listening". **Announce only when the step changes or on the first poll after the app opens**, politely; the ETA at most once per minute change |
| Stage list | "Summary steps, list of 6": "Uploading, done", "Listening, in progress", "Cutting, not started" |
| Chip | text only (icon decorative) |
| Moment row | "Moment 3 of 14. Seat rotation to launch position. At 24 minutes 12 seconds in your video. 20 seconds. Double tap to play it in the summary." The film button is a custom action "Open in your original video at 24:12" (not a separate stop) and is also tappable |
| Failure | on appear: title then body once (assertive for a new failure); haptic Warning |
| Done | haptic VideoReady; "Your summary is ready" if the screen is open |
| Credits | "24 credits", never "bolt 24" |

### 5.5 Text size and motion

* iOS to AX3 and Android 200 %: the footage chip turns into a stacked layout (poster over text, Trim and Remove on their own row); the dock's length chip and Create keep full width; the live line wraps to three lines; the brief takes as many lines as it needs and the counter stays under it; Trim's two fields stack; the step list scrolls; the bottom bar stays and its foot lines scroll under it. Nothing essential is truncated with an ellipsis (a long file name may be).
* Spanish is 30 % longer: every row was checked to wrap, not clip.
* Reduced motion: static ring instead of a spinning one, the progress bar steps instead of easing, cross-fades only; the Trim preview does not animate. Reduce transparency: sheets are already opaque.
* State is never colour alone: chips, steps, notes and the counter carry an icon and words.
* Haptics (design bar): Create tap medium; ready success; failure and limit refusal warning; none for progress ticks or while dragging a Trim handle (a light selection tick at each 1-minute mark is allowed).

## 6. Mockups

| File | Screens |
|---|---|
| `docs/media/r223/r223_1_create_attach.jpg` | 1a Create with the one-time hint, 1b video attached and being checked, 1c video ready: brief, footage chip, live price, length chip, Create ⚡24, 1d video and photos (dimmed, one line) |
| `docs/media/r223/r223_2_trim_limits.jpg` | 2a Trim (20:00 to 1:20:00, 12 credits instead of 24), 2b over the plan limit on Pro (Trim the video, See plans), 2c daily limit reached (button says when) |
| `docs/media/r223/r223_3_progress.jpg` | 3a Uploading 42 %, 3b Listening 34 %, 3c Cutting 88 %, 3d two videos |
| `docs/media/r223/r223_4_videos_list.jpg` | 4a Videos tab with a running summary and the Long videos row, 4b list with 3 items, 4c empty |
| `docs/media/r223/r223_5_result_failures.jpg` | 5a Result (the real 14 moments), 5b safety stop, 5c account paused, 5d failed with Continue |
| `docs/media/r223/r223_6_platform.jpg` | 6a/6b upload size: Android bottom sheet versus iOS confirmation dialog; 6c/6d stop: Material dialog versus HIG action sheet |
| `docs/media/r223/r223_7_light_android.jpg` | 7a Create in the light theme, 7b Create with Android Material 3 chrome |
| `docs/media/r223/r223_8_brief_multi.jpg` | 8 empty brief with the three example chips, 9 two videos (total 34 credits) |

Real numbers: 24 credits, 2 h, "4 to 7 minutes", 5:00, 14 moments and the moment titles and times of `result_v1.json`; the Trim example is 60 minutes = 12 credits (the price rule). The two-video ETA ("5 to 8 min") and the 46-minute video are illustrative, not measured. Posters are frames of the CC0 NASA coverage used in the 2-hour run. Static HTML (`src/gen.py`) rendered with headless Google Chrome at device scale factor 2; each JPEG is under 300 KB (the wide boards are saved at a lower JPEG quality to fit).

## 7. What disappears (the 5-second path, client side)

Gone from Create and Media, all three clients, in the same release as the screens (the backend order is in `LONG_VIDEO_CREATE_FLOW_BACKEND_2026-11-29.md` section 3 and in the build plan):

* the "Which 5 seconds?" picker, the "Keep sound / No sound" question, the "Only the first 5 seconds of a clip are used" notices and chips (`vclip_*` strings, `VideoClip*` code), the clip privacy line ("We keep a small 5-second copy..."), the clip counter (`vcap_*`, 6 videos) and the `capabilities.video_upload` rules;
* "Add a video" as a separate action: videos arrive through the attach menu and the system picker and become footage chips.

Kept: the My media library of raw videos (R216) as a feature of its own, the attach menu with its two items, the photo path, the R216 upload queue (reused by the summary).

## 8. Known gaps and honest limits

* **Trim needs backend G1** (being built). Until it is deployed the Trim button is not drawn, and a Pro or Free person with a longer video sees only "See plans" and "Choose another video" in the over-limit note.
* **Library videos as footage need gap G3** (start from a My media item); until then they are dimmed in the picker with an honest line.
* No music (G4), no "Make shorter / longer", no "delete summary", no server playback of the original, no combined film from several videos.
* Closed app: no Firebase push, so "should be ready" on iOS and a WorkManager poll on Android.
* ETA is a model fitted on one 2-hour job; the screens say "about" everywhere and handle `eta_overrun`.
* Not verified on devices (dynamic type, TalkBack, VoiceOver are specified and covered by unit tests of strings and rules, not by a device run).
