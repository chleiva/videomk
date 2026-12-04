# A2: Web create flow: what the creator sees and what the web sends

Source: `/private/tmp/vmk-deploy-qa` at 7bf8c81c (3 Dec 2026). Paths below are relative to that checkout; `FE` = `frontend/src`.
Read only from code; nothing was run against a server. Labels: EN / ES from `FE/i18n/app-create.{en,es}.json` unless noted.
Tags: **[LIVE]** = live on prod web (old composer, no `PUBLIC_CREATE_V2`, no `PUBLIC_SCENE_STYLE`); **[V2]** = only with the createV2 flag; **[NOT EXPOSED]** = the web never sends it.

Most controls are drawn only if `GET /users/{id}/capabilities` lists them, so "LIVE" means "the code path is in the prod build"; whether it shows depends on the prod server's capabilities (not checked here).

## 0. How one Create request is built (short)

- Screen: `/new` -> `FE/components/app/Composer.tsx`. Heading "What's the video about?" / "¿De qué trata?" (`create.heading`, :997).
- Three calls, same fields: `POST .../videos/quote` (debounced 400 ms, `FE/lib/quote.ts:125`), `POST .../videos/brief` (request check, at the Create tap, `FE/lib/create.ts:378`), `POST .../videos/generate` (`FE/lib/api.ts:41`).
- Generate body = `buildOptions()` (`FE/lib/create.ts:205-214`) + v2 extras + polish/soften/motion/style (`Composer.tsx:762`) + media fields + `dictation_ids` + `documents` + `price_token` (`Composer.tsx:771-774`) + `brief` (:778) + `prompt` + `client_request_id` (`api.ts:48`).
- If capabilities could not be loaded (`live` false) ONLY `target_minutes` is sent from the options (`create.ts:206`), and the Options button is hidden (`Composer.tsx:1132`).
- Choices are remembered per browser: the whole form except the text in `localStorage.vmk_create_defaults` after each successful non-deck Create (`create.ts:245-251`, `Composer.tsx:806`); the look in `vmk_look_choice` (`looks.ts:255-264`). So platform, aspect, resolution, length, subtitles, language, cold open, colour theme and the per-video watermark choice carry over to the next video.
- Headers on generate, brief, quote, capabilities: `Authorization`, `Content-Type`, `X-Locale` only (`FE/lib/i18n.ts:67`, `api.ts:47`). `X-Timezone` is sent only on `GET .../wallet` (`api.ts:79`). **`X-Region`, `X-Platform`, `X-App-Version` are never sent by the web; `X-Timezone` is never sent on generate.**

## 1. Field by field

### 1a. Fields the web sends

| Field | Tag | Control (EN / ES), where | Values offered | Default when untouched | Client rules, refs |
|---|---|---|---|---|---|
| `prompt` | LIVE | Text box, placeholder "Describe it in a sentence." / "Descríbelo en una frase." (composer card, `Composer.tsx:1005`) | free text, trimmed | sent always, except a deck video with empty prompt (`api.ts:48`) | Max = `capabilities.prompt_max_chars`, fallback 10,000 (`create.ts:322`, `Composer.tsx:306`). Empty text allowed if media or a document is attached (:835, :973). With nothing attached, under 15 characters -> "Add a bit more detail so we can create something great." (:836, 15 is hard-coded). A paste longer than `paste_to_file_chars` (fallback 5,000) becomes an attached text file instead (:516-526, `docs.ts:67`). `?prompt=` prefill is cut to 500 (:253). Ctrl/Cmd+Enter submits (:1009). Example chips "How bees make honey" etc. only for an account with no finished video (:1178); server "first video" starters replace them (:1184). |
| `target_minutes` | LIVE | Pill "Length" / "Duración" (composer bar, :1114); v2: sheet section "Size and length" > "Length" | `capabilities.lengths.presets` shown as "30 s", "1 min"... (`create.ts:194`); "Auto" when `lengths.auto` and the quote exist (`autoLength.ts:7`). Fallback presets 0.5, 1, 2, 3, 5 (`create.ts:108`) | Platform's `recommended_minutes` or the saved one; **"Auto" (`"auto"`) by default as soon as anything is attached** (`autoLength.ts:10`, `Composer.tsx:698, 772`). Always sent (number or "auto"); for a deck only if a length was picked (`deck.ts:154`) | Presets above the platform's soft max are disabled (`create.ts:226`, :951); plan-locked presets show a lock + plan name ("Needs Pro") and are disabled (:951, `plan.ts:53`). `?minutes=` prefill accepted if 0 < m <= 12 (:259, 12 hard-coded). Hints with one-tap fixes: "That's a lot for {length}. Some won't make it in." + "Use {length}" (:1066); "{look} works from {length}." (:1069). |
| `platform` | LIVE | Pill "Made for" / "Para qué es" (:1112), only if the server lists platforms; v2: "Format" tiles | Server's platform list (server labels; `other` shown as "Video"), plus the shapes no platform starts with (e.g. Square, Portrait) which set `platform: "other"` + that aspect (:939-944) | `"other"` or the saved one (`create.ts:168`); always sent when live | Picking a platform presets aspect, resolution and length to the platform's values (`create.ts:174-178`). Soft note "{platform} allows up to {length}." (:1065). |
| `aspect` | LIVE | No control of its own: follows "Made for" (platform or shape) | ready aspects from capabilities | platform's aspect, else 16:9; always sent when live | A deck forces 16:9 on attach (:314) and warns for other shapes with "Use landscape" (:1072). Look hint "{look} looks best in {shape}." + "Use {shape}" (:1071). `?aspect=` prefill (:258). |
| `resolution` | LIVE | Options > "Quality" / "Calidad" segmented (:1137); v2: Extras > "Quality" | resolutions for the aspect; costlier ones hidden on platforms with `supports_4k: false` (`create.ts:135-138`) | platform's resolution, else 1080p; always sent when live | Row hidden when only one choice. Multiplier badge "2×" and hint "4K costs {n}x the credits." (:1137-1138); v2 hint "4K uses more credits and takes longer." Plan-locked ones disabled with the plan name. Server sentence `note_4k` shown as advice (:1068). |
| `captions` | LIVE | Options > switch "Subtitles" / "Subtítulos" (:1139); v2: Extras | on / off | **on**; always sent (`true`/`false`) when live | The Settings page "Subtitles" switch does NOT feed this (see section 10). |
| `language` | LIVE | Options > "Narration" / "Narración" select (:1145); v2: Sound > "Narration language" / "Idioma de la narración" | "Auto" + `capabilities.languages` | `"auto"`; always sent when live | Row hidden if the server lists no languages. `?language=` prefill (:260). |
| `theme` | LIVE | Options > "Colors" / "Colores" segmented (:1147) when the server has looks; otherwise the "Look" pill itself is this menu (:1116). v2: Look section > "Colors" | Auto, Midnight, Paper, Sunrise / Auto, Medianoche, Papel, Amanecer | Auto = omitted (`create.ts:209`) | Hidden and not sent for a look that does not honour colours (Whiteboard): "Whiteboard videos are drawn on paper, so colors are set for you." (:1146, `looks.ts:292`). |
| `look` | LIVE (if `capabilities.looks`) | Pill "Look" / "Estilo" -> Look picker with picture tiles (`LookPicker.tsx`); v2: sheet "Look" tiles | Old: up to 4 server tiles (auto, real, whiteboard, cartoon; server labels; "Experimental" tag on cartoon). v2: Auto, Real, Sketch, Mix, Cartoon / Auto, Real, Boceto, Mixto, Dibujos (`createV2.ts:90-121`; Sketch -> `whiteboard`, Mix -> `real` + ingredients) | Auto = omitted (`looks.ts:223`); the last chosen look is restored from this browser (:261) | Tiles dimmed with a reason: "Not with photos", "Not with slides", "{plan} plan" / "Not on your plan" (`LookPicker.tsx:69`). With an older server a look that cannot use attached photos/deck resets to Auto with a line (:383-389). Experimental line "{look} is experimental. Results can vary." (:1077). |
| `cast` | LIVE (if look has a cast) | Pill "Characters" / "Personajes" and "Cast" faces in the picker (`LookPicker.tsx:87-105, 182`) | server cast members; 1 to `cast.max` (default 3) | omitted (we pick) | 2+ = conversation: "A conversation needs {length} or more..." hint (:1070). |
| `extras` | LIVE (if look lists extras) | Switches in the Look picker, server labels (`LookPicker.tsx:129`) | server list | omitted | |
| `cold_open` | LIVE | Options > switch "Start with the best moment" / "Empezar con el mejor momento", hint "Plays your best sentence first, then the full video." (:1140) | on / off | off = omitted; only `true` is ever sent (`create.ts:211`) | Always shown (no capability gate). |
| `watermark` | LIVE (if `capabilities.watermark`) | Options > "Watermark" / "Marca de agua" segmented (:1149-1154) | "Default", "None", "videomk", "Your logo" (or disabled "Your logo (Pro)") / "Por defecto", "Ninguna", "videomk", "Tu logo" | "Default" = omitted (saved default applies) | **Only `{mode}` is sent** (`create.ts:212`). Unavailable modes disabled. When forced: no "Default" option and "The VideoMK watermark is included on this plan." |
| `voice_polish` | LIVE (if `capabilities.voice_polish.available`) | Options > switch "Polish my voice" / "Mejorar mi voz" + "Experimental" tag, hint "Cleaner, even, broadcast-level sound" (:1142); v2: Sound section | on / off | off = omitted; only `"on"` sent | Row shows only with a video attached AND "Use the sound of my videos" on (`createV2.ts:66`). |
| `voice_polish_tighten` | LIVE (if `...tighten.available`) | Sub-switch "Trim pauses and fillers" / "Recortar pausas y muletillas" (:1143) | on / off | omitted | Only while Polish is on (`createV2.ts:72`). |
| `soften` | LIVE (if `capabilities.soften.available`) | Options > switch "Soften skin" / "Suavizar piel" + "Experimental", hint "Gentle skin smoothing, natural look" (:1144); v2: "Your recording" section | on / off | omitted; only `"on"` | Only with a video attached (`createV2.ts:60`). |
| `music` | V2 | Sheet > Sound > "Music" / "Música": "Auto" / "Off" ("No") (`SettingsSheet.tsx:267-271`) | auto, off | omitted; only `"off"` sent (`createV2.ts:81`) | Not in the old composer at all. |
| `motion_style` | V2 + `capabilities.motion_style.available` | Sheet > "Motion" / "Movimiento": "Calm" / "Dynamic" (`SettingsSheet.tsx:280`) | calm, dynamic | omitted; only `"dynamic"` sent (`createV2.ts:41-45`) | If the device asks for reduced motion and Dynamic is chosen, `reduced_motion: true` is sent instead. |
| `reduced_motion` | V2 | No control: read from the device (`prefers-reduced-motion`) | true | omitted | Sent only when the Motion or Style row is offered (`createV2.ts:41-53`). Prod web never sends it. |
| `visual_style` | V2 + `capabilities.visual_style.available` | Sheet > "Style" / "Estilo": Auto, Editorial, Documentary, Social (+ one note line per value) (`SettingsSheet.tsx:272-279`) | editorial, documentary, social | Auto = omitted (`createV2.ts:50`) | |
| `cutout` | V2 | Sheet > "Your recording" > "Show me on the board" / "Mostrarme en la pizarra": "Off", "Cut out", "Person" / "No", "Recortar", "Persona"; note "Cutting you out of your background uses more credits." (`SettingsSheet.tsx:218-223`) | key, person | Off = omitted | Only with a video attached and the sketchboard in the look (`createV2.ts:82, 152`). "Experimental" hint per mode from `capabilities.experimental.cutouts` (default: Person). |
| `layout` | V2 | Same block: switch "Video beside the board" / "Video junto a la pizarra" | split | omitted; only `"split"` | Same condition as cutout. |
| `brief` | LIVE | Not a control: the object the request check returns after the questions (`create.ts:290`, `Composer.tsx:778`) | server-made | omitted when the check gave none | See section 5. |
| `media` | LIVE | Attach button (aria "Add photos, videos or a presentation") > "Upload" (sub "Photos, videos, presentations"); also drag-and-drop anywhere and paste (:606-617, :1124) | ids of uploaded photos | omitted | Photos + videos share ONE cap = `min(max_photos, plan_max_photos)`, fallback 500 (`photoLimit.ts`). Over the cap: "Added {n}. {max} is the most in one video." or "Your {plan} plan allows {max} in one video." (:569-571). Photos: any `image/*` or jpg/png/webp/gif/bmp/avif/heic/heif/tiff by name (`upload.ts:160`); resized in the browser to 2048 px, JPEG, at most 9 MB, metadata stripped; one the browser cannot decode (HEIC in Chrome/Firefox) fails (`imageprep.ts:1-49`). Duplicates reuse the existing id. |
| `media_meta` | LIVE | No control here; depends on the "Photo time and place" consent | `{id: {taken, lat, lon}}` for direct uploads | omitted unless the consent is on and the photo has EXIF (`imageprep.ts:38`, `create.ts:236-241`) | First upload that has time/place data opens the consent sheet "Use the time and place of your photos?" (R462) ("Allow" / not now) (`consentsApi.ts:57-63`). |
| `library_media` | LIVE | Attach > "VideoMK library" / "Biblioteca de VideoMK" (sub "Your saved media") -> picker sheet with search, All/Photos/Videos filter, "Photos from your prompt" chip, "Select all", "Add {n}" (`MediaPicker.tsx`); also "Make a video" from My media (handoff, :103-111) | photo: plain id; video: `{id, start: 0, sound}` (`libraryClips`, `wholeRules.ts:51`) | omitted | `start` is always 0 (no trim control on web). `sound` = the "Use the sound of my videos" switch AND the video has audio (:339). Long own videos (longer than `light_seconds`, default 20 s) are uploaded whole as a hidden library video and sent here too (:365-366). Disabled offline ("Needs a connection") or when full ("Full: {n} of {max}"). |
| `video_assets` | LIVE (if `capabilities.video_upload`) | Same Upload door; short videos become "clips" | ready clip ids | omitted | Types mp4, mov, webm (m4v by name) (`videoClips.ts:19, 53`). Over `max_bytes` (default 150 MB) or over 600 s the browser cuts the first `used_seconds` (default 15) before upload; if it cannot: blocked (`videoClips.ts:83-89`). Gate lines: "Adding videos needs the {plan} plan." / "...paused..." / "You have added today's video clips..." (:572). First video asks the AI data consent (:548). Whole-video limits default 20 GB / 4 h (`wholeRules.ts:9`). |
| `prepare_after_create` | LIVE | none | `true` | sent with any `library_media` that names a video when `video_upload.prepare_after_create` is true (`wholeRules.ts:57`) | |
| `deck` | LIVE (if `capabilities.deck`) | Same Upload door; a .pptx (or a PDF the server reads as slides) shows the deck card (`DeckPicker.tsx`) | deck id | omitted | Formats from caps (pptx, pdf); max size / slides from caps. A deck is its own video: cannot be mixed with photos/videos ("A presentation is its own video..." with "Use the presentation" / "Use the photos and videos", :1028-1034). Old formats (ppt, key, odp...) get "export it first". Length menu shows "Suggested · {length}" plus presets with credit prices (:949-951). **A deck video skips the request check and the credits confirmation** (:888-891) and sends no `media`, no `price_token`. Prompt optional (placeholder "Optional. Who is it for?..."). |
| `documents` | LIVE (if `capabilities.documents`) | Same Upload door (docx, txt, md, rtf, pdf), or a long paste; chip with "How should we use it?": "Use as script" / "Use as notes" (+ "Use as slides" for a slide-like PDF), Preview, Edit (pasted text), Remove (`DocChip.tsx:98-115`) | `[{id, role: "reference", mode: "auto"|"verbatim"|"brief"}]` (`docs.ts:92-97`) | omitted; with a document, `mode: "auto"` until the person picks | One document per video; a new one replaces the old. Not together with a deck. Cost line "Document: {pages} pages, included" / "...{credits} credits for the pages after the first 10". `role` is always "reference" (a deck-like PDF moves to the `deck` field instead). |
| `dictation_ids` | LIVE (if `capabilities.dictation.available`) | Mic button "Dictate" / "Dictar" with "Better dictation" on | ids of server transcriptions, max 20 (`betterDictation.ts:12, 45`) | omitted | Browser dictation (no ids) is the fallback. Clip limits: <= 360 s, <= 3 MB (`betterDictation.ts:13-14`). Toggle "Better dictation" / "Dictado mejorado" sits in Options (old composer, :1155) or on the Settings page (v2 only). Asks AI consent first. |
| `client_request_id` | LIVE | none | UUID, kept for the same text+options+brief so a retry cannot bill twice (:775-776, `api.ts:62`) | always sent | One silent same-id replay after 1.5 s if the answer is lost (`api.ts:51`). |
| `price_token` | LIVE (if quote/review return one) | none | token of the review the person just saw | omitted for decks, older servers, or when no quote | On 409 `price_changed` the page re-reviews by itself up to 2 times (:781-785). |
| `template` | V2 + `capabilities.templates.enabled` | Link "Start from a template" / "Empezar desde una plantilla" -> gallery "Start from…" -> detail ("You need", "It sets", "Example", "Use this template") (`Templates.tsx`) | `{id, version, touched[]}` (`templates.ts:55`) | omitted | With a template, fields of UNTOUCHED template settings are stripped from the body (`templates.ts:58-66`); only what the person changed is sent. Create is blocked inline until required slots/[placeholders] are filled. Strip "Started from {name}", "Change this" rows (max 3), "Remove template". Suggestion line with "Use" / "No thanks". |
| `style` | NOT on prod | Options > "Scenes" / "Escenas": Auto / Illustrated / Real, only when the build has `PUBLIC_SCENE_STYLE=1` AND the server sends no `looks` (:1148, `create.ts:210`) | cartoon, real (never `whiteboard`) | omitted | Dead on prod (flag unset, and looks replace it). |

### 1b. Other things the creator controls that are not request fields

- "Use the sound of my videos" / "Usar el sonido de mis videos" (Options, only with a video attached, :1141; v2 "Keep the original sound"): default on; sets `use_audio` on clip uploads and `sound` inside `library_media`.
- Attach strip/grid: remove items (6 s Undo, `attach.ts:137`), "Try again" for failed uploads. Create tapped during uploads waits: "Starting when your uploads are done." (:839, :1088).
- AI data consent sheet "Your content and AI" ("Agree and continue" / "Not now") before the first Create, first video upload, first Better dictation (:838, :548, :660). "Not now" = nothing is sent.

## 2. Accepted by the API, NEVER sent by the web  [NOT EXPOSED]

`max_images_per_minute`, `presenter`, `dub`, `treatment`, `own_media_only` (templates only describe it as "Media: Only your media"; the server fills it; `templates.ts:52, 125`), `grace`, `from_video`, and inside `watermark`: `position`, `opacity`, `size`, `style`, `end_card`, `presence` (only `mode` per video). Also: `style: "whiteboard"`, `motion_style: "calm"`, `music: "auto"`, `cutout: "off"`, `layout: "auto"`, `visual_style: "auto"`, `cold_open: false`, `voice_polish: "off"` are never sent (the default is expressed by leaving the field out). `library_media[].start` is always 0. `documents[].role` is always "reference".
Headers never sent: `X-Region`, `X-Platform`, `X-App-Version`; `X-Timezone` not on generate.
On prod web additionally never sent (v2 only): `music`, `motion_style`, `reduced_motion`, `visual_style`, `cutout`, `layout`, `template`; and `style`.

## 3. Sent by the web but not in the given list

- On generate: **`ingredients`** (list, e.g. stock_video, stock_photo, sketch, own_media) and **`sketch_style`** (e.g. paper, night, neon) next to `look` (`looks.ts:221-226`). Old composer: plain checkbox list "Ingredients" and "Sketch style" buttons in the Look picker when the server lists them (`LookPicker.tsx:106-128`, marked TEMPORARY) [LIVE if caps list them]; v2: ingredient chips + style swatches (`SettingsSheet.tsx:152-188`). I did not check whether `validate_options` accepts them.
- On brief only: `options` (the option object), `media_count`, `answers`, `videos_pending`, `credits_for` (the quote body), `template` (`create.ts:385`, `Composer.tsx:372, 854`).
- On quote only: `declared: {photos, videos[seconds]}` for uploads still in flight (`quote.ts:86`).

## 4. Feature flags in the web build

| Flag | Where | Effect |
|---|---|---|
| createV2 | `FE/lib/createV2.ts:10-29` | Order: `?createV2=1|0` in the URL (remembered in `localStorage.vmk_create_v2`) > stored choice > build `PUBLIC_CREATE_V2=1|0` > on in `astro dev`. **Any prod user can switch it on by opening the app with `?createV2=1`; it then sticks in that browser.** |
| `PUBLIC_SCENE_STYLE` | `Composer.tsx:89-90, 1148` | Shows the old "Scenes" row (-> `style`), and only when the server sends no looks. |
| `PUBLIC_APP_STORE_URL`, `PUBLIC_PLAY_STORE_URL` | `FE/lib/stores.ts` | Store badges/QR on the locked Create screen; unset on prod (docs/WEB_PROD_SWITCH_R441.md:28). |
| Server capabilities (not build flags) | `create.ts:327-337` | looks, watermark, deck, documents, video_upload, dictation, voice_polish, soften, motion_style, visual_style, templates, quote, lengths.auto, intake, first_video each hide/show their control. |

Old composer (prod) vs Create v2:

| | Old composer [LIVE] | Create v2 [V2] |
|---|---|---|
| Bar | Three pills "Made for", "Length", "Look" (+ "Characters") and an "Options" popover (:1111-1161) | One summary chip ("Video · 1 min · Sketch · 2 changed") opening ONE "Video settings" sheet with sections Look, Your recording, Size and length, Sound, Extras, jump chips, "Reset to suggested" (`SettingsSheet.tsx`); one-time coach "Tap here to change the look, size and length" |
| Look | Server tiles (Auto/Real/Whiteboard/Cartoon) | Auto/Real/Sketch/Mix/Cartoon tiles, ingredient chips, sketch style swatches with preview |
| Only in v2 | none | Music Auto/Off, Motion, Style, "Show me on the board" (cutout), "Video beside the board" (layout), templates, "N duplicates skipped" line, read-only row "Voice: Chosen for you" |
| Only in old | "Better dictation" switch in Options; "Scenes" row (flag) | (Better dictation moves to the Settings page, `SettingsPage.tsx:87, 232`) |
| Same in both | Subtitles, Start with the best moment, Quality, Narration language, Colors, Watermark, sound of my videos, Polish my voice, Trim pauses, Soften skin | same |

**What a production web user sees:** the old composer. Text box; attach menu (Upload, VideoMK library); mic; pills Made for / Length (with Auto when offered) / Look (+ Characters for cartoon); Options with Quality, Subtitles, Start with the best moment, [with a video: Use the sound of my videos, Polish my voice (+ Trim pauses), Soften skin], Narration, Colors, Watermark, Better dictation, and the note "Voice, music and style are chosen for you. Change them later in the editor."; then Create. They cannot turn music off, choose motion/visual style, cut themselves out, pick split layout or start from a template (unless they add `?createV2=1`).

## 5. Clarifying questions (brief / intake)

- When: after the Create tap, only if capabilities are live, `capabilities.intake` is not false, the prompt has words, and it is not a deck (:893). A media-only request with no words skips the check and goes straight to the credits confirmation (:862-871).
- While checking: "Checking…" capsule with "Cancel" (:1088-1089). The call times out after 8 s and any failure counts as "ok, no questions" (`create.ts:383, 388-393`).
- Sheet "A quick question" / "Una pregunta rápida" (:1195-1213): progress dots "Question n of total"; at most 3 questions, at most 5 option chips each (`create.ts:274-275`); always an extra chip "You decide" / "Tú decides" (skips that question); if `allow_other`, a text input "Type your answer" (max 200) + "Use this"; button "Make it now" / "Crearlo ya" (go on with the answers so far).
- Skippable: yes, three ways ("You decide", "Make it now", or close the sheet = back to the form, nothing sent). After the answers the check runs once more; if it asks again the page goes on anyway (:928).
- Other outcomes in the same sheet: "We can't make this one" / "Attach your recording" (reason `needs_media`) / "Creating videos is paused", with the server's message, "Nothing was charged." and "Edit request" (:1214-1220).

## 6. Price, quote, confirmation, Auto length

- **No price is shown before the tap** (R340, :725, :989). The Create button says only "Create" / "Crear" (:1167). `priceShown()` in `quote.ts:111` and the keys `create.cta` ("Create · {n}"), `create.submit`, `create.cost_why` ("What does this cost?") are unused.
- **There is no "Why N credits?" sheet on the web.** [NOT EXPOSED]
- Quote is still fetched in the background (when `capabilities.quote`): it feeds the time line above the pills (`estimate-line`, only for 3 min or more, :742, :1097), the fit line, plan-limit sentences with "See plans" (:1064), the Auto length number, the document mode/cost, and template suggestions.
- After the request check: inline block in place of the bar, **"This video will use N credits"** / "Este video usará N créditos", "Starts in 5 s", a draining bar, buttons **"Cancel"**, **"Pause"/"Resume"**, **"Start now"** (`CreditConfirm.tsx`, `creditConfirm.ts:6`). It starts by itself after **5 seconds** (10 s option exists in code only for assistive use and is not wired: `confirmSeconds()` is called with no argument, :1082). Keyboard focus inside pauses it; leaving the tab starts the video at once (`CreditConfirm.tsx:35-40`); Escape cancels. Extra line "{base} + {extra} for extra scenes. Refunded if none are needed." when the review sends `extra_scenes`.
- **The server `grace` field / 10-second grace window is not used on web**: the countdown is client-side before generate; `grace` is never sent. There is no "Don't wait next time" setting.
- Not enough credits (decided by the review): "You need N credits and have M" + "Nothing was started and nothing was used. Your request is kept." with "Edit request" / "Get credits" (`CreditConfirm.tsx:72-85`).
- Balance: only "N credits left" under the bar when the balance is 2 or less (:991).
- Auto length: menu row "Auto" with "about 2 min" detail; pill "Auto · about {length}" (`autoLength.ts:24`); note under the bar: "VideoMK picks the length that fits your photos and videos." / "Your request says {length}, so that is the length." / "Your plan's longest video is {length}." / "Shortened to what your credits cover." (:1067). Auto lengths print like "2:15 min".

## 7. Settings page items that change future videos (`FE/components/SettingsPage.tsx`)

| Item (EN / ES) | Values | Default | Endpoint | Tag / note |
|---|---|---|---|---|
| "Watermark" mode | "None", "videomk", "Your logo" (or "Logo · Pro" when locked); "None" hidden when unavailable (:252-253) | server's saved value | `PUT /users/{id}/watermark` `{mode, position}` (`settings.ts:94-97`) | LIVE if `GET .../watermark` returns it. "Included on this plan." when forced. |
| Watermark "Position" | "Auto", "Top left", "Top right", "Bottom left", "Bottom right" (auto, tl, tr, bl, br) (:256-262) | auto | same PUT | Hidden when mode is None. |
| Watermark logo | "Choose logo" / "Change logo" / "Remove logo"; PNG, JPG, SVG; max from server, fallback 2 MB (`settings.ts:54`) | none | `PUT .../watermark/logo` `{data: base64}`, `DELETE .../watermark/logo` | Only when `premium`. Upload also switches mode to custom (:140). |
| Watermark size, opacity, style, end card, presence | no control | | | **NOT EXPOSED on web** |
| "Photo time and place" / (ES in catalog) | switch | **off** until allowed | `PUT/DELETE /users/{id}/ai-consent?kind=photo_meta` (`consentsApi.ts:16`, `consents.ts:4-6`) | LIVE. Off: "We do not read or keep the time and place of your photos and videos." Controls whether `media_meta` is read and sent. |
| "News and offers by email" | switch | off | same route, `kind=marketing` | LIVE; does not change videos. |
| "AI data use" | sheet: Allowed / Not allowed, "Withdraw permission" | not allowed until agreed | `GET/PUT/DELETE /users/{id}/ai-consent` | LIVE. Without it Create, video upload and Better dictation ask first. |
| "Language" | English / Español | browser language | none (localStorage `vmk_locale`) | LIVE. Sets `X-Locale` (UI and server text language). It does NOT set the narration `language` field (that stays "auto" unless chosen in Create). |
| "Subtitles" | switch | on | none (localStorage `vmk_pref_subtitles`) | LIVE but **dead**: nothing reads it (see 10). |
| "Better dictation" | switch | on | none (localStorage) | Shown on Settings only when createV2 is on (:87, :232). |
| "Appearance" | Auto / Light / Dark | auto | none | App theme only; not the video. |
| "Don't wait next time", own-media-only, upload quality | | | | **NOT EXPOSED on web** (no such setting in the code). |

## 8. Locked Create screen for free accounts (R443 / R445)

- Rule: `createLock()` (`FE/lib/plan.ts:77-89`), applied after the wallet is read (`Composer.tsx:737, 933`). Create is replaced by the locked screen when ALL hold: the account is not unlimited; its plan is `free` (or none); the server says free creation is not available (`free.available === false`, or `free_creation: "none"`); and it has no spendable credits. For reason `app_only` the free credits do not count as spendable (`balance - free.credits_left <= 0`), so a free account with 30 free credits is still locked on web; bought/other credits unlock it.
- What it says (`FE/components/app/CreateLocked.tsx`):
  - `app_only`, a store live: "Get the VideoMK app" + "To keep free videos fair for everyone, free accounts create in the app." + store badges / QR "Scan with your phone's camera" + "Then sign in with the same account."
  - `app_only`, no store live (**prod today: store URLs unset**): **"Free videos will be made in the app"** + **"The VideoMK app is coming soon to the App Store and Google Play. Free videos and paid plans will be available there."** No badge, no QR.
  - `used` / `monthly_cap`: "Your free videos are used up for now"; `paused`: "Free videos are paused for now"; other: "Free videos aren't available right now"; body = the server's message, else "Creating videos isn't available on this account right now."
  - Then: "You have N credits now. You get N free credits on {date}." (:53-59), button "See plans" (-> `/wallet/plans`; primary when no store), link "Watch videos made with VideoMK", and a "Made with VideoMK" showcase from `GET /gallery`.
- The same words are used for the empty Videos page (`LockedEmpty`, :92).
- Server-side plan refusals on a non-locked form (403 `plan_*`, `free_not_available`, `device_not_verified`; 429 `free_budget_spent`, `free_monthly_cap`) show the server's sentence under the prompt and keep the draft (`plan.ts:63-71`, `Composer.tsx:802`).

## 9. Editor: what can change after creation (`FE/components/Editor.tsx`, `FE/lib/editor.ts`)

| Property | Control | Op sent to `POST .../videos/{id}/edits` |
|---|---|---|
| Title | text field, max 60 (:175) | `set_meta {title}` |
| Colour theme | select "Look": Midnight / Paper / Sunrise (:176) | `set_meta {theme}` |
| Music mood | select "Music mood": Calm / Bright / Tense music (:179) | `set_meta {mood}` |
| Scene narration | textarea with word limits from the plan (:261-264) | `set_narration` |
| Scene layout type + its fields | select "Layout" (title, bullets, diagram, chart, timeline, stat, quote, image) + form (:272-286) | `set_scene` |
| Scene picture | pick among candidates | `pick_image` |
| Chapter title | text, max 60 (:289) | `set_chapter` |
| Scene order / add / delete | arrows, "+", "x" (:210-213) | `move`, `insert`, `delete` |
| Voice | **no control** (op `set_voice` exists in `editor.ts:224`, no UI) | |
| Captions on/off, music on/off, watermark, aspect, length, language, look | **not editable** | |
| A wrong word/name in the narration | "Fix a word or name" sheet on the watch page (`FE/lib/fixWord.ts`) | `fix_word` (quote first, then with `price_token`) |

Preview ("preview") and "Publish this version" ("final") both go through the same route. "Make another" chips on the watch page only prefill Create: "Make it a Short" (9:16, 0.5 min), "Spanish/English version", "Same idea, new take" (`WatchPage.tsx:262-264`).

## 10. Quality observations (facts)

1. **Dead setting:** Settings > "Subtitles" writes `vmk_pref_subtitles` but nothing reads it except the Settings page itself (`settings.ts:10-25`, `SettingsPage.tsx:86, 231`; the Composer's `captions` default is hard `true`, `create.ts:169`). The comment in `settings.ts:2` says Create reads it; it does not.
2. **Per-video watermark choice sticks:** the Options label is "Default" vs a one-video override, but the whole form (incl. `watermark`, `coldOpen`, `language`, `captions`) is saved to `vmk_create_defaults` and reloaded for the next video (`create.ts:249-251, 167-171`), so "None" for one video keeps being sent as `watermark: {mode: "none"}` later.
3. **`?createV2=1` works on production** and is remembered (`createV2.ts:13-27`): unreleased v2 controls (music off, cutout, layout, templates when the server lists them) are reachable by anyone with the URL.
4. **Options note is not true on web:** "Voice, music and style are chosen for you. Change them later in the editor." (`create.options_note`, :1157) but the web editor has no voice control and no music on/off, only the music mood (section 9).
5. **Deck videos skip the credits confirmation and the request check** (`Composer.tsx:888-891`): no "This video will use N credits", no `price_token`; only a local balance check with a locally computed price (`deck.ts:144-148`).
6. **Quote body vs Create body:** the quote carries `cutout`, `layout`, `voice_polish`, `voice_polish_tighten`, `soften`, `visual_style` but not `motion_style`, `reduced_motion`, `music`, `look`, `aspect`, `captions` (`quote.ts:81-88`), although `motion_style` is part of the re-quote key (`Composer.tsx:720`). `createV2.ts:46-47` says the device's `reduced_motion` goes along with a style; it is in Create but not in the quote. To verify against how the server binds the price token.
7. **"N changed" badge misses choices:** `changedCount` (`createV2.ts:163-167`) does not count Trim pauses, Motion or Style, so those can be changed with the chip still showing nothing changed.
8. **Style and Motion rows sit in the "Sound" section** of the v2 sheet (`SettingsSheet.tsx:258-287`, keys `cx2.sound.style`, `cx2.sound.motion`). In Spanish "Estilo" is used for the Look section, the Look pill AND the Style row (`cx2.sec.look`, `create.pill_look`, `cx2.sound.style`).
9. **Hard-coded numbers that should come from capabilities:** minimum prompt 15 chars (`Composer.tsx:836`); `?minutes=` upper bound 12 (:259); photo capacity 51 per minute (`create.ts:231`); quote prompt cut at 10,000 regardless of `prompt_max_chars` (`quote.ts:83`); document error text "limit 20 MB, 200 pages" (`app-create.en.json:530`) and `{mb: 20, slides: 200}` (`DocChip.tsx:74`) although `capabilities.documents` carries `max_mb` / `max_pages`; `video_assets` capped at 500 (`Composer.tsx:765`) rather than `clips_per_video`; look tiles cut to 4 (`looks.ts:63`); confirmation 5 s (`creditConfirm.ts:6`); request-check timeout 8 s (`create.ts:383`).
10. **Document size check:** a PDF is exempt from the local size check (`docs.ts:39`), and the document slot's limit is the larger of the document and deck limits (`Composer.tsx:318`).
11. **Plan name hard-coded in labels:** "Your logo (Pro)" (`create.wm_custom_locked`) and "Logo · Pro" (`settings.wm.custom_locked`) are fixed strings and differ from each other; the parsed `requires` of the watermark mode is never used (`create.ts:69-75`, `Composer.tsx:1152`).
12. **Untranslated fallbacks:** "Ingredients" and "Sketch style" are English literals in the old Look picker when the server sends no title (`LookPicker.tsx:108, 122`). Spanish mixes "video" and "vídeo" (`cx2.sound.style_*_note`, `tpl.val.music_auto`, `tpl.bg.auto` vs the rest).
13. **Headers:** the web sends none of `X-Timezone` (on generate), `X-Region`, `X-Platform`, `X-App-Version` (`i18n.ts:67`, `api.ts:47`). Anything the server derives from them is missing for web videos.
14. **Unused code/keys:** `priceShown` (`quote.ts:111`), `create.cta`, `create.submit`, `create.cost_why`, `create.fourk_slower`, `create.use_instead`, `create.first_caption`; legacy `pages/questions.astro` + `QuestionsStepper.tsx` ("Not served by this repo's backend", `config.ts:38`).
15. **`style` control cannot offer `whiteboard`** and is unreachable whenever the server sends looks (`Composer.tsx:1148`, `create.ts:210`).
16. **Library videos always start at 0:** the web has no trim/start control (`Composer.tsx:339`), while the API accepts `{id, start, sound}`.
17. **"Cutting you out of your background uses more credits."** is shown under the cut-out control for every value, including "Off" and "Cut out" (key) (`SettingsSheet.tsx:223`).
18. **Template + length:** applying a template does not set the form's length (`Composer.tsx:414-423` handles aspect, captions, layout, cutout, polish, music only); the chip shows the template's length text, but if the person opens Length the checked row is their previous length, and touching it sends that.
