# Long-video summaries: the app screens (R223, design only, 29 Nov 2026)

Status: **design, no code, no spend (USD 0)**. Mockups: `docs/media/r223/` (7 boards, 390x844 phones, dark first; generator in `docs/media/r223/src/`). Build plan for the three clients: `docs/LONG_VIDEO_APP_BUILD_PLAN_2026-11-29.md`. Backend facts come from `LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md` (the contract), the 2-hour run (`LONG_VIDEO_2H_RUN_2026-11-29.md`, 24 credits, 120 min, summary 5:00, 14 moments) and slice 6 (ETA p50 260 s, p90 390 s = "about 4 to 7 minutes" for 120 min). R222 (list route, `capabilities.long_video`, plan limits) is still being built: every R222 field below is marked **(R222, confirm)**.

Look: the design bar (`DESIGN_BAR_2026.md`) and the tokens already in the apps (`DesignTokens.kt`, `DesignTokens.swift`, `tokens.css`): deep navy `#06070D`, cards `#11131D`, lavender accent `#AAA8FF`, one gradient button per screen, rounded pills, 20 pt gutter, 44 pt / 48 dp touch targets. Nothing new is invented; no literal colour in a screen.

## 1. The decisions in one table

| # | Decision | Why |
|---|---|---|
| 1 | **Entry: a card on Create** ("Summarize a long video"), shown only when `capabilities.long_video.enabled`, hidden once the person types or attaches photos; **plus a running-summary banner and a "Long videos" row on the Videos tab** (the row only when the person has at least one job). No new tab. | Create is where "make a video" starts, so the person finds it at the moment of intent. The bottom bar stays at two places plus the New video button. Videos is where finished work lives, so the banner and the list belong there. A third tab for a feature most people use now and then would cost every screen. |
| 2 | One video per summary in v1 (the API takes up to 4; the screens do not offer it). | Simpler price, one result, one poster. Several videos is a later list change, not a new design. |
| 3 | **Quote first, upload second, start automatically when the upload ends.** The person taps once ("Summarize, 24 credits"); the app saves the request (with its `client_request_id`) in the durable queue (R205 / R216), uploads, asks for the exact quote again from the uploaded file, and calls Start. Credits are reserved at Start (when the upload ends), not at the tap. | A 20 GB upload takes tens of minutes; making the person come back to tap again is the "frozen, editable screen" the design bar forbids (fire and forget). Nothing is charged until Start, so leaving during the upload costs nothing. If the exact price differs from the one shown (the phone's length can differ by a few seconds), the app asks again before Start; if the balance fell short, the upload is kept (7 days) and the person adds credits. |
| 4 | The client **never computes a price**: it shows `quote.credits`. It only formats. | Resolution multipliers (R222) can change the number; the contract says 4K has no multiplier today. |
| 5 | Result: play, Share, Save, moments list. **No "Make shorter / longer" in v1** (the backend cannot re-select from a stored timeline yet). The only length choice is before the start (Options). | Honest: a disabled control for something that does not exist is worse than none. |
| 6 | Source: **this phone** in v1. **My media is not offered** until the backend can start from a library video (today `/long-videos` takes only an `upload_id` from its own upload slot). | See the build plan, backend asks. It is the biggest follow-up (owner question 3). |
| 7 | Progress shows stage words, a percent and an honest time. This is a deliberate exception to the design bar's "no step names, no percentages" for Making: a summary has no scenes to show and the wait is 5 to 60 minutes, so the person needs to see that it moves and roughly when it ends. | |

Word budget (design bar rule 4): the Create card adds 11 words to a screen already over budget; it is the one conditional element and disappears as soon as the person starts typing.

## 2. The flow (every state)

| State | Screen | Leaves by |
|---|---|---|
| E1 Entry | Create card (board 1) | tap, system picker |
| E2 Pick | The phone's own video picker, one video, videos only (Android Photo Picker, iOS PHPicker, web file input). We do not design it. | choose, or cancel (back to Create) |
| E3 Checking | "Checking your video": the phone reads length, size, picture size, sound; then one `POST /long-videos/quote` with those facts (a few seconds). **No safety scan happens here**: the server reads nothing until the file is uploaded. The safety check runs in the first seconds after Start (stage Checking). | quote, or an error row below |
| Q1 Quote | normal (5a) / over the plan limit (5b) / daily limit (5c) / not enough credits / free credits only / offline / server | Summarize; See plans; Get credits; Choose another |
| Q2 Upload size sheet | R216 sheet, from 1 GB (Android bottom sheet, iOS confirmation dialog, web dialog), mobile-data line, Upload when on Wi-Fi / Upload now | choose |
| P0 Waiting for Wi-Fi | list chip and progress line "Waiting for Wi-Fi" (R216 hold) | Wi-Fi returns |
| P1 Uploading | stage 1 (6a) | upload done, auto Start; or Stop |
| P2 Working | stages 2 to 6 (6b, 6c), driven by `stage` and `progress[0].pct` | done, degraded, failed, cancelled |
| R1 Ready | result (7); degraded variant adds the server's note and the half refund | Share, Save, play, moments |
| F1..F6 | failure states (section 6, boards 9a to 9c) | one action each |
| L1 List | Long videos, 3 items (8a) / empty (8b) | open item, Choose a video |

Taps from launch (signed in): Create (1), card (2), pick the video (3), Summarize (4). Four taps; the design bar's rule 5 (three taps to a first video) is for normal videos.

### 2.1 What the tap does (idempotent)

1. Tap Summarize: the app writes the request to the durable queue: local file reference, the one `client_request_id` (generated here, kept until the job is terminal), options, the credits shown. The button locks (design bar rule 7) and the screen goes to progress at once.
2. Upload with `multipart: true` for every file (resumable, part by part, the R216 path; the contract also allows one POST up to 5 GB, which v1 does not use because it cannot resume).
3. `POST /long-videos/quote {videos:[{upload_id}]}`: if `credits` equals the shown number, continue; if it differs, stop in state "The price changed" (copy below) and wait for a tap; if `ok` is false (plan limit with the real length), show 5b.
4. `POST /long-videos` with the same `client_request_id`. A double tap, a retry after a lost answer, an app restart: the server answers `duplicate: true` with the first job and charges nothing.

## 3. Screens, states and exact copy

Keys are the Android names (`lv_*`); iOS uses the same key with dots (`lv.card.title`) and web the same in `app-longvideo.en/es.json`. `{x}` is a placeholder. Texts marked **server** arrive already translated (`X-Locale`) and are shown **as they come**; never rewritten, never combined with a client sentence that says the opposite. Apps ship English and Spanish only; **German is not shipped by the apps, so there is none here**.

Number formats (all three clients, same function, golden tests):
* Length: under 60 min `N min`; from 60 `H h M min` (`2 h`, `1 h 12 min`); words in sentences: "about 30 minutes", "about 2 hours".
* ETA (round half up, so 6.5 is 7; not banker's rounding): `a = max(1, round(p50 / 60))`, `b = max(a, round(p90 / 60))`; if `a == b` one number. 260 s / 390 s gives "4 to 7". (R222 may add the two numbers to the answer; if so, use them.)
* Plan limit shown to the person = `max_video_minutes_allowed` rounded **down** to whole minutes (Pro 31 min, Max 2 h 3 min, Free 6 min), so the app never promises more than the server allows.
* Credits: "1 credit", "24 credits". Spanish "1 crédito", "24 créditos". Always from the answer.

### 3.1 Entry (board 1)

| Key | English | Español |
|---|---|---|
| `lv_card_title` | Summarize a long video | Resume un video largo |
| `lv_card_sub` | Up to {max} in. 5 min out. | Hasta {max} de video. Resumen de 5 min. |
| `lv_card_a11y` | Summarize a long video. Up to {max} of video in, a 5 minute summary out. | Resume un video largo. Hasta {max} de video, resumen de 5 minutos. |
| `lv_card_locked_sub` (plan without the feature, **R222, confirm**) | Included in Pro and Max | Incluido en Pro y Max |
| `lv_row_title` (Videos tab) | Long videos | Videos largos |
| `lv_banner_title` (Videos tab, running job) | Long video summary | Resumen de video largo |

`{max}` comes from `capabilities.long_video.max_minutes` for the plan ("2 h", "30 min"). The card is a 88 dp tall tappable row (whole card is the target), brand tile with film and sparkle, chevron. Tap opens the picker directly (no intermediate screen).

### 3.2 Checking your video (board 4)

| Key | English | Español |
|---|---|---|
| `lv_checking_title` | Checking your video | Revisando tu video |
| `lv_checking_sub` | A few seconds | Unos segundos |
| `common_cancel` (existing) | Cancel | Cancelar |
| `lv_err_unreadable` | We couldn't read this video. Try another one. | No pudimos leer este video. Prueba con otro. |
| `lv_err_too_big` | This video is {size}. The most we can summarize is 20 GB. | Este video pesa {size}. Lo máximo que podemos resumir es 20 GB. |
| `lv_no_sound` (info line on the quote) | This video has no sound. The summary will use only the pictures. | Este video no tiene sonido. El resumen usará solo las imágenes. |
| `lv_pick_another` | Choose another video | Elegir otro video |

The 20 GB check is on the phone, before any call (same as R216). The engine accepts a silent video (`has_audio: false` is priced and planned).

### 3.3 Quote (boards 5a to 5e)

Layout, top to bottom: poster with length badge, price block (`24 credits`, "About 2 hours of video", and the rule on the right), a card of four rows, an Options row, then a sticky bottom bar: the one gradient button with the price, and two lines of reassurance. At large text sizes the content scrolls and the bottom bar stays.

| Key | English | Español |
|---|---|---|
| `lv_quote_credits` (plural) | {n} credit / {n} credits | {n} crédito / {n} créditos |
| `lv_quote_length` | About {len} of video | Unos {len} de video |
| `lv_quote_rule` | 1 credit for every 5 minutes of video, rounded up | 1 crédito por cada 5 minutos de video, redondeando hacia arriba |
| `lv_row_summary` / value | Summary / About {len} | Resumen / Unos {len} |
| `lv_row_time` / value | Time / About {a} to {b} minutes (one number: About {a} minutes) | Tiempo / Unos {a} a {b} minutos (un número: Unos {a} minutos) |
| `lv_row_upload` / value | Upload / {size} · about {t} (size only when the phone has no measured speed) | Subida / {size} · unos {t} (solo el tamaño si no hay velocidad medida) |
| `lv_row_balance` / value | Balance / {b} credits · {a} left after (row hidden when `balance` is null or `unlimited`) | Saldo / {b} créditos · quedarían {a} (fila oculta si `balance` es null o `unlimited`) |
| `lv_options_title` / sub | Options / Language, focus | Opciones / Idioma, enfoque |
| `lv_cta_summarize` | Summarize (button also carries the bolt and `{n}`) | Resumir (el botón lleva también el rayo y `{n}`) |
| `lv_quote_foot` | Nothing is charged until the upload finishes. You can leave the app: we tell you when it is ready. | No se cobra nada hasta que termine la subida. Puedes salir de la app: te avisamos cuando esté listo. |
| `lv_eta_long` | **server** `eta_note` when `eta_long` is true (median 10 minutes or more), shown instead of the first foot line | **server** |
| `lv_price_changed` | The video is a little longer than your phone said, so the price is now {n} credits. Continue? | El video dura un poco más de lo que indicó tu teléfono, así que el precio ahora es de {n} créditos. ¿Continuar? |
| `lv_price_changed_cta` | Continue / Stop | Continuar / Detener |

**Options sheet** (all optional, defaults chosen for the person):

| Key | English | Español |
|---|---|---|
| `lv_opt_focus` | What should it focus on? (optional) | ¿En qué debe centrarse? (opcional) |
| `lv_opt_focus_hint` | For example: the speeches, or the goals | Por ejemplo: los discursos, o los goles |
| `lv_opt_length` | Summary length | Duración del resumen |
| `lv_opt_len_short` / `std` / `long` | Shorter, about 2 min / Standard, about 5 min / Longer, about 10 min | Más corto, unos 2 min / Estándar, unos 5 min / Más largo, unos 10 min |
| `lv_opt_lang` | Language spoken in the video | Idioma que se habla en el video |
| `lv_opt_lang_auto` | Same as the app: {language} | Igual que la app: {language} |
| `lv_opt_mixed` | The video mixes languages | El video mezcla idiomas |
| `lv_opt_mixed_help` | Turn this on if people switch between languages. It costs nothing extra. | Actívalo si la gente cambia de idioma al hablar. No cuesta nada extra. |

The focus text is `prompt` (600 characters), length is `target_seconds` (120 / default / 600), language is `language`, the switch is `mixed_languages`. Length does not change the credits; it can move the ETA by seconds (the quote is asked again when it changes).

**Limits and refusals on the quote**

| Situation | Where it comes from | English | Español | Action |
|---|---|---|---|---|
| Over the plan limit, can upgrade (Free, Pro) | `ok: false`, `issues`, 403 `plan_limit` | **`lv_over_body`**: This video is {len}. {plan} allows up to {max}. Max allows up to {top}. | Este video dura {len}. {plan} permite hasta {max}. Max permite hasta {top}. | **See plans** (primary), Choose another video |
| Over the limit on Max | same | This video is {len}. The most we can summarize is {max}. Choose a shorter video. | Este video dura {len}. Lo máximo que podemos resumir es {max}. Elige un video más corto. | Choose another video |
| Not in this version | always on 5b | `lv_cut_note`: You can also choose a shorter video. Cutting a part out of a long one is not in this version. | También puedes elegir un video más corto. Recortar una parte de uno largo no está en esta versión. | |
| Not enough credits | 402 `insufficient_credits` / `enough_credits: false` | **server**: "This needs {needed} credits and you have {balance}." | **server** | **Get credits** (`lv_get_credits`: Get credits / Obtener créditos) opens the wallet; the upload is kept |
| Only free credits | 402 `free_not_available` | **server** (plain sentence about free credits and plans) | **server** | See plans |
| Plan has no long video | 403 `plan_no_long_video` **(R222, confirm text)** | **server** | **server** | See plans |
| Daily limit | 429 `daily_limit` (`limit`, `resets_at`) | **server** ("You have started {limit} long summaries today, which is the daily limit. Please try again tomorrow.") plus `lv_daily_when`: You can start another after {time}. | **server** plus Puedes empezar otro después de las {time}. | Disabled button `lv_daily_cta`: Available after {time} / Disponible a las {time}; footnote `lv_daily_foot`: The limit resets every day at {time} your time. / El límite se reinicia cada día a las {time}, hora local. |
| Offline | no answer | `lv_offline_quote`: We can't check the price without a connection. Connect, then tap Try again. | No podemos calcular el precio sin conexión. Conéctate y toca Reintentar. | Try again (`common_try_again`) |
| Server problem | 5xx, 429 without a code, unreadable body | `lv_err_server`: VideoMK had a problem, not your connection. We keep trying, or tap Try again. | VideoMK tuvo un problema, no tu conexión. Seguimos intentando, o toca Reintentar. | automatic retry as R217, Try again |
| Connection | timeout, no network | `lv_err_conn`: We couldn't reach VideoMK. Check your connection, then tap Try again. | No pudimos conectar con VideoMK. Revisa tu conexión y toca Reintentar. | automatic retry, Try again |
| Sign-in | 401 after one refresh | `lv_err_signin`: Please sign in again to continue. | Vuelve a iniciar sesión para continuar. | opens sign-in |
| Paused by the owner | 503 `paused` | **server** ("Long-video summaries are briefly paused. Please try again in a little while.") | **server** | OK |

Disabled button rule: the label says why ("Available after 01:00") and keeps 4.5:1 contrast (text2 on surface2: 7.07:1 dark); it is `aria-disabled`, never a faded gradient.

Daily limit, honest: the contract has `limit` and `resets_at` only on the 429. To warn before the tap the list can count today's jobs (UTC day); **(R222, confirm)** asks for `daily_jobs_used` in `capabilities.long_video`. Until then the screen only knows at the refusal (the worst case is one wasted quote, nothing charged).

**Cost is never shown in USD, and never as arithmetic of margin.** The quote's `eta_*`, `credits`, `balance` are the only numbers.

### 3.4 Upload size sheet (board 10a, 10b: reuse of R216)

Same component and thresholds as the media add (from 1 GB, mobile-data line, Wi-Fi hold); new strings only because the verb changes.

| Key | English | Español |
|---|---|---|
| `lv_offer_title` | Upload this video? | ¿Subir este video? |
| (R216, reused) `mvid_estimate_*` | {size} · About {t} on this connection | {size} · Unos {t} con esta conexión |
| (R216, reused) `mvid_offer_mobile` | You are on mobile data. This will use {size}. | Estás con datos móviles. Esto usará {size}. |
| `lv_offer_wifi` | Upload when on Wi-Fi | Subir con Wi-Fi |
| `lv_offer_now` | Upload now | Subir ahora |
| (R216, reused) `mvid_status_wifi` | Waiting for Wi-Fi | Esperando Wi-Fi |

### 3.5 Progress (boards 6a to 6c)

Stages in plain words and what the backend says (one row per step in the list; done = check, now = ring, later = hollow; the state is the icon AND the word):

| Step (EN) | Paso (ES) | Explanation shown under the current step (EN / ES) | API signal |
|---|---|---|---|
| Uploading | Subiendo | Sending it. You can leave the app. / Enviándolo. Puedes salir de la app. | the app's own upload, before any job (percent of bytes) |
| Checking | Revisando | Making sure we can read it. / Comprobando que podemos leerlo. | `stage: probe` (pct 5): the safety check of the request and the probe |
| Listening | Escuchando | Reading what is said, part by part. / Leyendo lo que se dice, parte por parte. | `chunks`, `merge` (15 to 55) |
| Finding the best moments | Buscando los mejores momentos | Choosing what matters most. / Eligiendo lo más importante. | `timeline`, `reduce`, `select` (62 to 78) |
| Cutting | Cortando | Putting the moments together. / Uniendo los momentos. | `render` (88, 93 while joining) |
| Finishing | Terminando | Getting your summary ready. / Preparando tu resumen. | `result` (97), then `done` |

Rules: a step never goes backwards; the percent shown is the API's `progress[0].pct` (never starts at 0: probe is 5), and during the upload the percent of bytes; between polls the bar does not creep. `queued` before the first stage shows "Waiting to start" (`lv_waiting_start`: Waiting to start / Esperando para empezar). A stage name is progress, not a promise of time (contract).

| Key | English | Español |
|---|---|---|
| `lv_progress_title` | Long video summary | Resumen de video largo |
| `lv_progress_line` | {step} · {pct}% | {step} · {pct}% |
| `lv_eta_left` | About {n} min left | Faltan unos {n} min |
| `lv_eta_upload` | {size} · about {t} left (size only without a measured speed) | {size} · faltan unos {t} (solo el tamaño sin velocidad medida) |
| `lv_eta_overrun` | Taking longer than usual. We're still working on it. | Está tardando más de lo normal. Seguimos trabajando. |
| (existing) `making_notify` | Tell me when it's ready | Avísame cuando esté listo |
| (existing) `making_notify_off` | Notifications are off for VideoMK in your phone's settings. | Las notificaciones de VideoMK están desactivadas en los ajustes del teléfono. |
| `lv_leave_note` | If you close the app, we keep working. Open VideoMK later: your summary will be in Long videos. | Si cierras la app, seguimos trabajando. Abre VideoMK más tarde: tu resumen estará en Videos largos. |
| `lv_reconnecting` | Reconnecting… (after two failed polls, with `lv_err_conn` or `lv_err_server` under it; the job is never shown as failed because a poll failed) | Reconectando… |
| `lv_stop_upload` / `lv_stop` | Stop upload / Stop this summary | Detener subida / Detener este resumen |

ETA: `eta_seconds` (what is left at the median, never under 60 s while running) shown as minutes, counted down locally between polls but never below "About 1 min left"; `null` with `eta_overrun: true` shows `lv_eta_overrun` and no number. At creation the p50 to p90 range is the "Time" row of the quote; the running screen shows only what is left.

What happens when the app is closed (said once, in `lv_leave_note`, and true):

| Phase | Android | iOS | Web |
|---|---|---|---|
| Upload | the R216 upload service and WorkManager carry it on; on Android 15 the foreground-service limit can pause it until the app is opened again (R216 section 9) | background URLSession (R216) | the tab must stay open ("Keep this tab open until the upload finishes."): the line shows only on web during Uploading |
| Server work (every stage after Start) | continues whatever the phone does | same | same (closing the tab is fine once the upload ended) |
| Telling the person | **Firebase push is not set up.** One-time WorkManager job set for the p90 time, polls the job and posts the exact local notification (ready / didn't finish); retries every 5 min for an hour | a local notification scheduled at Start + p90: "Your long video summary should be ready. Open VideoMK to see it." (neutral, because the app cannot ask the server while closed); cancelled and replaced by the exact one if the app sees the result first | browser notification only if permission was given and the tab is open; tab title shows a dot |
| Next time the app opens | the list refreshes before anything else and a banner says what changed | same | same |

Notification copy (new; the ready/failed ones reuse `notify_ready_title` style):

| Key | English | Español |
|---|---|---|
| `lv_notify_ready_title` | Your summary is ready | Tu resumen está listo |
| `lv_notify_ready_text` | {title} · 5:00 · {n} moments | {title} · 5:00 · {n} momentos |
| `lv_notify_failed_title` | Your summary didn't finish | Tu resumen no se terminó |
| `lv_notify_failed_text` | Open VideoMK to see what happened. | Abre VideoMK para ver qué pasó. |
| `lv_notify_maybe_title` (iOS fallback) | Your long video summary should be ready | Tu resumen de video largo debería estar listo |
| `lv_notify_maybe_text` | Open VideoMK to see it. | Abre VideoMK para verlo. |
| `lv_notify_channel` | Long video summaries | Resúmenes de video largo |

**Cancel** (the Stop button; never red, red is for delete only; the confirmation holds the consequence):

| Phase | Key | English | Español |
|---|---|---|---|
| During upload | `lv_stop_up_title` / body | Stop the upload? / Nothing was charged. | ¿Detener la subida? / No se cobró nada. |
| | buttons | Keep uploading / Stop upload | Seguir subiendo / Detener subida |
| After Start (queued or running, `can_cancel` true) | `lv_stop_title` / body | Stop this summary? / You get all {n} credits back. The summary is not made. | ¿Detener este resumen? / Recuperas los {n} créditos. El resumen no se hace. |
| | `lv_stop_delete` (Android switch, default on; iOS second destructive action) | Also delete the uploaded video / Stop and delete the uploaded video | Borrar también el video subido / Detener y borrar el video subido |
| | buttons | Keep going / Stop summary | Seguir / Detener resumen |
| After it | **server** `user_message` (`lv.cancelled`: "…The credits for the parts that were not finished were returned." or `lv.cancelled_none`) shown in the list item and the cancelled screen | **server** | **server** |

Refund rule behind the sentence (contract): a job with one video that has not finished gets **all** its credits back, once. A video that already finished stays charged, a degraded one gets half back; cancel is not offered when `can_cancel` is false. `delete_originals: true` also deletes the uploaded copy.

### 3.6 Result (board 7)

| Element | Behaviour |
|---|---|
| Player | the summary (`result.videos[0].summary_video_url`, a signed link valid `expires_in` = 3600 s). On a 403 / expiry the app asks `GET /long-videos/{id}` again for a fresh link; the player resumes at the same position. |
| Title | the person's focus text if any, else the file name the app remembered, else `lv_default_title` ("Summary of a {src} video"). Never a server-made title (the API has none; **R222, confirm** asks for one). |
| Primary action | **Share** (gradient). Shares the file, not the signed link (the link dies in an hour). |
| Secondary | **Save** (tonal): Android MediaStore (no permission needed on 10+), iOS add-only photo access (`NSPhotoLibraryAddUsageDescription`), web download. A 5 minute summary is about 47 MB. |
| Moments | `selection.segments[]` (14 in the run). Row = number, the model's `reason` as the title (two lines at most), "{t} in your video · {d}". **Tap = play the summary from that moment** (`cut_list[i].out_start`). The small film button (the last element of the row) opens the **original on this phone** at `src_start`, and only when the original file is still on this phone; otherwise it is not drawn. There is no server playback of the original (see the build plan: it would cost transfer out, R216 section 4). |
| Credits line | `credits.charged` used, and `credits.refunded` returned when above 0 |
| Keep | "We keep this summary for 30 days" (results are kept 30 days, originals 7). Save to the phone is the way to keep it. |
| More menu | "Delete the uploaded video" (`delete_originals` on a finished job: nothing else changes). **There is no "delete summary" in the API**, so none is drawn. |
| Speakers | never shown (labels restart every 10 minutes: contract). |
| Not in v1 | Make shorter / longer, edit moments, add titles. Said here, not on screen. |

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
| `lv_credits_used` | {n} credits used | {n} créditos usados |
| `lv_credits_used_returned` | {n} credits used, {r} returned | {n} créditos usados, {r} devueltos |
| `lv_keep_note` | We keep this summary for 30 days. Save it to your phone to keep it for good. | Guardamos este resumen 30 días. Guárdalo en tu teléfono para conservarlo. |
| `lv_delete_original` | Delete the uploaded video | Borrar el video subido |
| `lv_delete_original_body` | We delete the copy we hold of your video. The summary stays. | Borramos la copia que tenemos de tu video. El resumen se queda. |
| `lv_degraded_note` | **server** `lv.degraded`: "Part of this video had no usable speech, so its summary is based on the pictures there. Half of the credits for it were returned." | **server** |
| `lv_expired` | This summary is no longer kept. It was removed after 30 days. | Este resumen ya no se guarda. Se borró pasados 30 días. |

### 3.7 Failures (boards 9a to 9c) and what each one does

Body text is the server's `user_message` (or the 4xx `message`) whenever one exists; the client owns only the title, the credits chip, and the buttons. A failure keeps everything the person had (design bar rule 9); one primary action.

| Case | Signal | Title (EN / ES) | Body | Chip | Buttons |
|---|---|---|---|---|---|
| Blocked by the safety check (request words or the words of the video) | `error_code: LvBlocked`, terminal | Summary not made / Resumen no hecho | **server**: "We can't make a summary of this video. If you had something else in mind, try a different request or video." The rule is never named, no accusation | `lv_chip_returned`: {n} credits returned / {n} créditos devueltos (from `credits.refunded`) | Choose another video; Back to long videos. **No retry.** |
| Account paused (3 safety stops in 24 h) | 403 `account_paused`, `can_retry: false` | Paused for now / En pausa por ahora | **server**: "Video creation is paused on your account for now. Please try again later." No timer, no polling, no reason | `lv_chip_none`: Nothing was charged / No se cobró nada | OK. Quote, status and cancel still work. |
| Temporary failure | `retry_kind: continue` | It didn't finish / No se terminó | **server** `user_message`, then `lv_continue_price`: We returned your {n} credits. Continuing takes them again and keeps the work already done. / Te devolvimos los {n} créditos. Al continuar se cobran otra vez y se conserva el trabajo ya hecho. | returned | **Continue** with the price on the button (the contract demands the price before the tap) / Not now. `POST /resume`; 409 `still_settling`: "try again in a minute" (server) |
| Unknown error | `retry_kind: try_again` | It didn't finish | **server** | returned | **Try again** with the price: a NEW Start, a NEW `client_request_id` |
| Longer than the plan or unreadable or original gone | `LvPlanLimit`, `LvUnreadable`, `LvSourceMissing`, `edit` | It didn't finish | **server** | returned | Choose another video (source missing: Upload again if the file is still on the phone) |
| Cost cap of the job | `CostHardCapExceeded`, `none` | It didn't finish | **server** | `lv_chip_none` when `credits.charged` is 0 | OK. No button. |
| Degraded (not a failure) | `degraded: true` | Your summary | the result screen with `lv_degraded_note` and `lv_credits_used_returned` | | as Result |
| Cancelled | `status: cancelled` | Summary stopped / Resumen detenido | **server** | | Choose a video |
| Repeated 'continue' (2 resumes used) | server turns it terminal (`retry_kind: none`) | It didn't finish | **server** ("You do not need to do anything") | returned | OK |

"You were not charged" is shown only from the numbers (`credits.charged == 0`), never from the error kind.

### 3.8 The list (boards 8a, 8b)

Where: Videos tab, the "Long videos" row (shown when the person has at least one job), or the Create card's second line "See your long videos" when there is a running one. Pull to refresh; polls every 15 s while a job is active and the screen is on.

Item: poster 128 x 72 (the design bar's thumbnail size) with 14 radius; title; one meta line; one status chip. The whole item is one target at least 72 dp high.

| Part | Rule |
|---|---|
| Poster | Ready: a frame of the summary (taken on the phone from the summary or from the first selected segment of the source when it is local; **R222, confirm**: a `poster_url` would make it identical on every device). Not ready: the brand gradient tile with the film glyph (no poster, no spinner). |
| Title | focus text, else remembered file name, else "Summary of a {src} video" / "Resumen de un video de {src}" |
| Meta | working or waiting: `{src} · {n} credits`; ready: `{out} from {src} · {n} credits`; failed or cancelled: `{src} · {n} credits returned` |
| Chip | text always, icon always, colour second (list below) |

| Status | Chip EN | Chip ES | Look |
|---|---|---|---|
| waiting for Wi-Fi | Waiting for Wi-Fi | Esperando Wi-Fi | idle |
| waiting to start (`queued`) | Waiting to start | Esperando para empezar | idle |
| uploading | Uploading · {pct}% | Subiendo · {pct}% | working |
| running | {step} · {pct}% | {step} · {pct}% | working |
| done | Ready | Listo | success |
| degraded | Ready · partly from pictures | Listo · en parte con imágenes | warning |
| failed | Didn't finish | No se terminó | danger |
| cancelled | Cancelled | Cancelado | idle |
| result gone (over 30 days or 404 on the link) | Expired | Caducado | idle |

Empty state (board 8b): our own illustration (the three film cards, brand gradient; no stock art), then:

| Key | English | Español |
|---|---|---|
| `lv_empty_title` | No long videos yet | Aún no hay videos largos |
| `lv_empty_body` | Summarize a video of up to {max} into a 5-minute highlight video. | Resume un video de hasta {max} en un video destacado de 5 minutos. |
| `lv_empty_cta` | Choose a video | Elegir un video |
| `lv_list_title` | Long videos | Videos largos |
| `lv_list_load_failed` | the R217 sentence by class (`lv_err_conn`, `lv_err_server`, `lv_err_signin`), with the last good list kept on screen and one line saying so | |

## 4. Where each screen sits (navigation)

`Create` card -> picker -> `Checking` -> `Quote` -> (`Upload sheet`) -> `Progress` (this screen replaces itself with `Result` or a failure) -> back goes to `Long videos` (never to a locked form). Closing the progress screen with the X leaves the job running; the Videos banner and the list are the way back. The R205 durable queue keeps the request through an app kill.

## 5. Accessibility (WCAG 2.2 AA, HIG, Material 3)

### 5.1 Contrast of every token pair the screens draw (computed, `docs/media/r223/src/contrast.py`)

Text 4.5:1, large text and meaningful graphics 3:1. `text3` (`#70768C` dark, `#8B90A3` light) is used for nothing essential; times, credits and ETAs use `text2`.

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
| Back / close / more | 44 x 44 pt (mock) | 48 x 48 dp (top app bar icon button) | 44 px |
| Primary button | 56 pt | 56 dp | 44 px min, 48 px used |
| List item, card, Options row, switch row | 72 / 88 / 56 / 64 pt | same in dp | same in px |
| Moment row | 64 pt | 64 dp | 56 px |
| Open-original button in a moment row | 44 pt | **48 dp** | 44 px |
| Stage rows | not interactive | not interactive | not interactive |
| Switch | 52 x 32 pt plus a 64 pt row | M3 switch plus a 64 dp row (whole row toggles) | native checkbox role="switch", row is the label |

### 5.3 Focus and reading order (same on VoiceOver, TalkBack, web keyboard)

| Screen | Order |
|---|---|
| Create with card | close, text field, examples, **Summarize a long video card**, photos, mic, options, length pills, Create |
| Quote | back, poster ("Video, 2 hours"), price and rule as one sentence, the four rows (each one element, "Time, about 4 to 7 minutes"), Options, **Summarize** (last, so Enter / swipe-to-end lands on it), the foot line |
| Progress | close, the progress group (one element: "Listening, 34 percent, about 3 minutes left"), the step list ("list, 6 items", the current one marked), the notify switch, Stop |
| Result | back, more, player, title and meta (one element), Share, Save, "Moments, list of 14 items", rows, keep note |
| List | back, items in order, Choose a video |
| Failure | back, icon (decorative, hidden), title (heading), body, chip, buttons |

Web: visible 2 px primary focus ring with 2 px offset; the sticky bottom bar never covers a focused element (scroll-padding = bar height).

### 5.4 Screen reader labels

| Element | Label |
|---|---|
| Progress bar | role progress bar, value "34 percent", label "Listening". **Announce only when the step changes or on the first poll after the app is opened** ("Listening", "Finding the best moments"), politely, never every poll; the percent is read on demand. The ETA is read once per minute change at most. |
| Stage list | "Summary steps, list of 6": "Uploading, done", "Listening, in progress", "Cutting, not started" |
| Chip | text only (icon decorative) |
| Moment row | "Moment 3 of 14. Seat rotation to launch position. At 24 minutes 12 seconds in your video. 20 seconds. Double tap to play it in the summary." The film button is exposed as a custom action "Open in your original video at 24:12" (not a separate stop) and is also tappable. |
| Result player | standard player controls; the duration badge is hidden from the tree (the meta line says it) |
| Failure | on appear: title then body read once (live region assertive for a new failure, polite otherwise); haptic Warning |
| Done | haptic VideoReady; "Your summary is ready" announced if the screen is open |
| Credits | spoken as "24 credits", never "bolt 24" |

### 5.5 Text size and motion

* iOS to AX3 and Android 200 %: price block and rule stack (rule goes under the price); the four rows turn into label-over-value; titles take two lines then three; chips wrap to two lines; moment titles up to three lines; the stage list scrolls; the bottom bar stays, its foot lines scroll under it; the poster keeps 16:9 and shrinks to 70 % width. Nothing essential is truncated with an ellipsis (the file name and the focus text may be).
* Spanish is 30 % longer: every row above was checked to wrap, not clip.
* Reduced motion: no live ring spin (static ring), the progress bar jumps instead of easing, cross-fades only (design bar 6). Reduce transparency: the sheets are already opaque.
* State is never colour alone: chips, steps and notes carry an icon and words.
* Haptics (design bar map): Create tap medium; ready success; failure warning; none for progress ticks.

## 6. Mockups

| File | Screens |
|---|---|
| `docs/media/r223/r223_1_entry.jpg` | 1 Create with the card, 2 Videos with a running summary and the Long videos row, 3 the phone's own picker (a dashed placeholder: not ours), 4 Checking your video |
| `docs/media/r223/r223_2_quote.jpg` | 5a normal (Max, 2 h, 24 credits, 36 left after), 5b over the plan limit (Pro), 5c daily limit |
| `docs/media/r223/r223_7_light_android.jpg` | 5d the quote in the light theme, 5e the quote with Android Material 3 chrome (top app bar, punch-hole camera, gesture bar) |
| `docs/media/r223/r223_3_progress.jpg` | 6a Uploading 42 %, 6b Listening 34 %, 6c Cutting 88 % |
| `docs/media/r223/r223_4_result_list.jpg` | 7 Result (real moments of the 2-hour run), 8a list with three items, 8b empty |
| `docs/media/r223/r223_5_failures.jpg` | 9a safety stop, 9b account paused, 9c temporary failure with Continue |
| `docs/media/r223/r223_6_platform.jpg` | 10a/10b upload size: Android bottom sheet versus iOS confirmation dialog; 10c/10d stop: Material dialog versus HIG action sheet |

Android and iOS differ only where the platforms differ (top bar, dialogs and sheets, system status area); the rest is one neutral design, as the design bar asks. Real numbers: 24 credits, 2 h, 4 to 7 minutes, 5:00, 14 moments, moment titles and times of `result_v1.json`; posters are frames of the CC0 NASA coverage used in that run. Mockups are static HTML (`src/gen.py`) rendered with headless Google Chrome at device scale factor 2 (each JPEG under 300 KB; the 4-phone boards are saved at lower JPEG quality to fit).

## 7. Known gaps and honest limits

* No "delete summary", no "Make shorter/longer", no several videos, no My media source, no server playback of the original: none exists in the backend; none is drawn.
* Closed app: without Firebase push the app can only say "should be ready" (iOS) or poll from a WorkManager job (Android). Real push replaces both later.
* The ETA is a model (`eta.py`), fitted on one 2-hour job; the live time with 13 chunks at once has not been measured again (slice 6). The screens only ever say "about".
* The 2 cuts inside a spoken word on the recorded run (slice 6) are a quality limit, not a screen concern.
* Mockups were not tested on devices: dynamic type, TalkBack and VoiceOver are specified here and in the test plan, not verified.
