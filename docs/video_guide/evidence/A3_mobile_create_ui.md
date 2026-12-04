# A3: mobile Create UI (iOS + Android): what the creator can choose and what is sent

Source: `/private/tmp/vmk-deploy-qa` at 7bf8c81c (3 Dec 2026). Read-only. Code is the truth; `docs/mobile/SPEC.md` is an early draft and is stale (it still lists "uploading user photos/video/audio" as out of v1, SPEC.md section 1.4).

Path shorthand (all relative to the checkout):
- `IC/` = `mobile/ios/Packages/VideoMKCore/Sources/VideoMKCore/`
- `IV/` = `mobile/ios/VideoMK/`
- `AK/` = `mobile/android/app/src/main/kotlin/com/videomk/app/`
- `AR/` = `mobile/android/app/src/main/res/`

Marks: [iOS], [Android], [both], [NOT EXPOSED]. "V1" = old Create (pills + "Options" sheet). "V2" = redesigned Create (one summary chip + one "Video settings" sheet), behind the flag `create_settings_v2`.

Confidence: every line with a file:line was read. Items marked (not read in detail) were only skimmed (the phone media pickers, My media picker, deck/doc cards, dictation panel, look picker V1 sheet).

---

## 0. The one thing to know first: two Create UIs per app, chosen by a flag

| | iOS | Android |
|---|---|---|
| Flag | `create_settings_v2` (`IC/CreateV2.swift:17-30`, `IV/CreateV2App.swift:6-26`) | same name (`AK/core/CreateSettingsV2.kt:22-34`, `AK/ui/CreateV2Flag.kt:11-16`) |
| Default | ON in Debug and Beta (TestFlight) builds, OFF in plain Release (`mobile/ios/project.yml` `VMK_CREATE_V2_DEFAULT`: base "NO", Debug "YES", Beta "YES") | ON in debug builds; release builds OFF unless built with `-PvmkCreateV2=true` (`mobile/android/app/build.gradle.kts:51-52`) |
| Person's override | 7 taps on the "About" version row in Settings (`IV/SettingsView.swift:119-121,147-158`) | same (`AK/ui/SettingsScreen.kt:109-118`) |
| iOS UI tests | forced OFF unless `VMK_CREATE_V2=1` (`IV/CreateV2App.swift:21-23`) | n/a |

What exists ONLY in V2 (so hidden whenever the flag is off) [both]: templates gallery, the five look tiles with Mix, Ingredients, Sketch style, Music Auto/Off, Motion Calm/Dynamic, "Show me on the board" cut-out, "Video beside the board", "Polish my voice", "Trim pauses and fillers", "Soften skin", "Reset to suggested"; [Android] also "Dub my recording into" and "Upload quality". In V1 these are never sent: iOS drops the whole V2 choice when the flag is off (`IV/CreateModel.swift:452-456`); on Android the V1 screen has no control that can set them.

---

## 1. Field by field: does the app send it, from which control, default, rules

Body builders: [iOS] `IC/GenerateBody.swift:6-42`, called from `IC/APIClient.swift:155-168`. [Android] `AK/core/GenerateBody.kt:14-57`, called from `AK/core/Api.kt:99-102`. What applies to the chosen look is filtered first: [iOS] `IC/OptionsRules.swift:59-67` + `IC/CreateV2.swift:350-362`; [Android] `AK/core/OptionsRules.kt:58-64` + `AK/core/CreateSettingsV2.kt:259-275`.

| Field | iOS | Android |
|---|---|---|
| `prompt` | Sent. Composer text field, placeholder "A video about…" / "Un video sobre…" (with a presentation: "Who is it for?" / "¿Para quién es?") (`IV/CreateView.swift:308`). Whitespace collapsed, cut to max. Min 10 characters; with photos/videos attached the words are optional (`IC/Models.swift:349-357`). Max: built-in 10,000; server `prompt_max_chars` is decoded but NEVER applied (see section 11). With a presentation or attached text the prompt is omitted when not valid (`IC/GenerateBody.swift:12`). The chosen "Background" phrase is appended to the prompt text when nothing is attached (`IC/GenerateBody.swift:11-12`). | Sent. Same field. Min 10; max = server `prompt_max_chars` (fallback 10,000) (`AK/core/Models.kt:312-329`, `AK/ui/ComposerViewModel.kt:1202`). Background phrase appended the same way (`AK/core/GenerateBody.kt:19-20`). |
| `target_minutes` | Sent as a number, or `"auto"` when Auto is the choice (`IC/GenerateBody.swift:13`). V1: "Length" / "Duración" pill menu (`IV/CreateView.swift:673-698`). V2: "Size and length" > "Length" chips (`IV/VideoSettingsSheet.swift:490-512`). Values: server `lengths.presets` (fallback 1,2,3,5,8,12 min, `IC/Models.swift:220`), plus "Auto" where offered, plus "Suggested" for a presentation. App default 1 min (`IC/Models.swift:221`); last used length is remembered. With a presentation at its suggested length the field is omitted (`IC/CreateModels.swift:290`). Lengths over the platform's `max_minutes` are disabled with "%1 allows up to %2." (`IV/CreateView.swift:687-696`). No plan-lock on lengths (iOS does not read `lengths.plan_max_seconds`). | Sent the same (`AK/core/GenerateBody.kt:25-26`). V1 Length pill menu (`AK/ui/CreateScreen.kt:490-509`); V2 Length chips (`AK/ui/VideoSettingsSheet.kt:518-544`). First-launch default 1 min, YouTube (`AK/core/CreateLogic.kt:126-128`). Lengths over the plan's `plan_max_seconds` are shown dimmed with the plan's name ("Pro", "Max") and cannot be picked (`AK/ui/CreateScreen.kt:503-506`, `AK/ui/VideoSettingsSheet.kt:530-537`, `AK/core/CreateModels.kt:121,155-156`). |
| `platform` | ALWAYS sent (`IC/GenerateBody.swift:29`). V1: "For" / "Para" pill menu (`IV/CreateView.swift:648-671`); V2: "Format" tiles (`IV/VideoSettingsSheet.swift:459-484`). Chips: YouTube, LinkedIn, X, "Just a video" (pill word "Video"), "Shorts · Reels · TikTok" (sends `shorts`), Instagram (sends `instagram_feed`) (`IC/CreateModels.swift:205-225`). Default `youtube` (`IC/CreateModels.swift:230`). `reels` and `tiktok` are never sent. Unsupported formats are left out of the menu, never "coming soon" (`IV/CreateView.swift:651-652`). | Sent only when not `other` (`AK/core/GenerateBody.kt:37`). Same chips (`AK/core/CreateLogic.kt:23-35`). First launch `youtube`; code default `other` (`AK/core/Models.kt:223`). |
| `aspect` | ALWAYS sent (`IC/GenerateBody.swift:29`). Set by the platform choice (`IC/CreateModels.swift:353-358`). V1 only: "Options" > "Format" tiles 16:9 / 9:16 / 1:1 / 4:5, only ready ones, only when more than one (`IV/CreateOptionsSheet.swift:59,164-188`). V2 has NO free aspect picker: only the platform tiles (`IV/VideoSettingsSheet.swift:459-484`). Default 16:9. With a presentation: forced to 16:9 on attach, vertical gives the line "Slides look small in a vertical video. 16:9 keeps them easy to read." with "Use 16:9" (`IC/CreateModels.swift:271-276`, `IV/CreateView.swift:731-732`). | Sent only when not 16:9 (`AK/core/GenerateBody.kt:38`). V1 "Options" > "Format" tiles (`AK/ui/OptionsSheet.kt:175-180`). V2: platform tiles only (`AK/ui/VideoSettingsSheet.kt:499-517`). |
| `resolution` | ALWAYS sent (`IC/GenerateBody.swift:29`). "Quality" / "Calidad" chips from server `resolutions`, only those that fit the aspect, only when more than one. V1 label carries "· Nx credits" and the server note under it (`IV/CreateOptionsSheet.swift:128-143`); V2 says only "4K uses more credits and takes longer." (`IV/VideoSettingsSheet.swift:613-625`). Default: the platform's (1080p); 4K is never remembered as a default (`IC/CreateModels.swift:462`). On a platform that does not deliver 4K: advice line + "Use 1080p" (`IC/CreateModels.swift:312-318`, `IV/CreateView.swift:733-734`). No plan lock read. | Sent only when not 1080p (`AK/core/GenerateBody.kt:39`). V1: segmented control, "Nx" tag for a multiplier, plan name tag and not tappable when `available:false` (`AK/ui/OptionsSheet.kt:121-127,228-246`); V2 chips, plan-locked ones dimmed (`AK/ui/VideoSettingsSheet.kt:640-649`). 2160p is labelled "4K" by the app (`AK/ui/OptionsSheet.kt:232`). |
| `captions` | Sent only as `false` (`IC/GenerateBody.swift:28`). Toggle "Subtitles" / "Subtítulos", default ON. V1 Options (`IV/CreateOptionsSheet.swift:45`), V2 Extras (`IV/VideoSettingsSheet.swift:593`). | Same (`AK/core/GenerateBody.kt:35`; `AK/ui/OptionsSheet.kt:130`; `AK/ui/VideoSettingsSheet.kt:635`). |
| `language` | Sent only when not `auto` (`IC/GenerateBody.swift:30`). Row "Language" / "Idioma": "Same as my description" / "Igual que mi descripción" + server `languages` (`IV/CreateOptionsSheet.swift:147-160`, `IV/VideoSettingsSheet.swift:571-585`). Default auto. First video: app language. | Same (`AK/core/GenerateBody.kt:40`; `AK/ui/OptionsSheet.kt:132-138`; `AK/ui/VideoSettingsSheet.kt:558-564`). ES label "El mismo de mi descripción". |
| `theme` | Sent when a colour is chosen AND the look honours colours (`IC/GenerateBody.swift:24`, `IC/OptionsRules.swift:64`). "Colors" / "Colores": Auto, Midnight, Paper, Sunrise (`IV/CreateOptionsSheet.swift:93-109`, `IV/VideoSettingsSheet.swift:365-379`). Default Auto (omitted). Hidden when the server's look does not list `honours: colors`. | Same (`AK/core/GenerateBody.kt:33`; `AK/ui/OptionsSheet.kt:87-99`; `AK/ui/VideoSettingsSheet.kt:421-438`). On an older server without the look picker the V1 "Look" pill is the colour menu (`AK/ui/CreateScreen.kt:512-518`). |
| `max_images_per_minute` | [NOT EXPOSED] never sent | [NOT EXPOSED] never sent |
| `brief` | Sent when the request check returned one or questions were answered (`IC/GenerateBody.swift:33`). See section 5. iOS keeps it as string-to-string only (`IC/CreateModels.swift:588`). | Sent: the server's own object passed back untouched (`AK/core/GenerateBody.kt:47`, `AK/core/CreateLogic.kt:326`). |
| `style` | [NOT EXPOSED] never sent in generate. | Sent only on an OLDER server that has no look picker: V1 Options "Scenes" / "Escenas" chips from `looks.style.options` (`AK/ui/OptionsSheet.kt:102-109`, `AK/core/GenerateBody.kt:41`). With today's look picker it is neither shown nor sent. |
| `presenter` | [NOT EXPOSED] | [NOT EXPOSED] |
| `look` | Sent when not Auto (`IC/GenerateBody.swift:25`). V1: "Look" / "Estilo" pill opens the Look sheet of server tiles Auto / Real / Whiteboard / Cartoon (`IV/CreateView.swift:702-708`, `IV/LookPickerSheet.swift`). V2: five tiles Auto / Real / Sketch (=whiteboard) / Mix (=real + sketch ingredient) / Cartoon (`IV/VideoSettingsSheet.swift:191-224`, `IC/CreateV2.swift:263-311`). Rules: tile hidden when `available:false`; plan-locked tile dimmed with "%@ plan" / "Not in your plan"; "Not with photos" / "Not with slides"; a look with `min_seconds` moves the length and says "Length changed to X. Cartoon needs Y or more."; Cartoon and Mix carry the "Experimental" tag (`IV/VideoSettingsSheet.swift:226-227,260-267`). Attaching photos or a deck resets an incompatible look to Auto with one line (`IV/CreateModel.swift:410-415`). | Same model (`AK/core/GenerateBody.kt:42`; V1 pill `AK/ui/CreateScreen.kt:511`; V2 `AK/ui/VideoSettingsSheet.kt:237-311`). |
| `cast` | Sent with a look that has a cast (Cartoon). "Characters" / "Personajes" pill (V1) or row (V2) opens the Characters sheet; default none = "We pick for you. Or choose up to N." (max from server, default 3; 2+ = a conversation with its own minimum length) (`IV/CreateView.swift:712-722`, `IV/VideoSettingsSheet.swift:344-359`, `IC/LookChoice.swift:50-58`). | Same (`AK/ui/CreateScreen.kt:521-527`, `AK/ui/VideoSettingsSheet.kt:294-297`). |
| `extras` | Sent: per-look switches from the server (`looks.look.options[].extras`), shown in the Look/Characters sheet (`IV/LookPickerSheet.swift:238`, `IC/CreateModels.swift:398`). | Same (`AK/ui/LookPicker.kt` tag `extra-<id>`). |
| `music` | V2 only. "Music" / "Música": "Auto" / "Off" ("Sin música"). Only `"off"` is ever sent; row hidden unless server `music.options` lists `off` (`IV/VideoSettingsSheet.swift:532-547`, `IC/CreateV2.swift:171-175,243`). | Same (`AK/ui/VideoSettingsSheet.kt:584-595`, `AK/core/CreateSettingsV2.kt:300`). |
| `motion_style` | V2 only. "Motion" / "Movimiento": "Calm" / "Dynamic". Only `"dynamic"` is sent; row drawn only when `capabilities.motion_style.available === true` (`IV/VideoSettingsSheet.swift:548-569`, `IC/CreateV2.swift:196-200,252`). If the server answers `cap.motion.unavailable` the same request is re-sent as Calm (`IC/APIClient.swift:161-165`). | Same; the Dynamic chip also carries the "Experimental" tag (`AK/ui/VideoSettingsSheet.kt:608-620`). |
| `reduced_motion` | Sent as `true` instead of `motion_style` when the person chose Dynamic and the phone has Reduce Motion on; line "Motion is calm because your iPhone is set to reduce motion." (`IC/CreateV2.swift:252,361`, `IV/VideoSettingsSheet.swift:564-566`). Not a control of its own. | Same, from the system animator setting (`AK/core/CreateSettingsV2.kt:155-157,248-250`). |
| `visual_style` | [NOT EXPOSED] | [NOT EXPOSED] |
| `cutout` | V2 only, only with a video attached AND the sketchboard on. "Show me on the board" / "Mostrarme en la pizarra": "Off" / "Cut out" (`key`) / "Person" (`person`, Experimental tag). `off` is never sent. Line "Cutting you out uses more credits." (`IV/VideoSettingsSheet.swift:403-417`, `IC/CreateV2.swift:245,342-346`). | Same; labels and order from `capabilities.cutout` when present (`AK/ui/VideoSettingsSheet.kt:466-479`, `AK/core/CreateSettingsV2.kt:284-287`). Also shows the quote's `edit_note` line (`AK/ui/VideoSettingsSheet.kt:480`). |
| `layout` | V2 only, same condition. Toggle "Video beside the board" / "Video junto a la pizarra"; sends `"split"` only when on (`IV/VideoSettingsSheet.swift:418-419`, `IC/CreateV2.swift:246`). | Same (`AK/ui/VideoSettingsSheet.kt:481`). |
| `dub` | [NOT EXPOSED] never sent; no control. | V2 only: "Dub my recording into" / "Doblar mi grabación al", values "Not dubbed" + every 2-letter id of `capabilities.languages`; shown with a video attached; line "Dubbing uses more credits." (`AK/ui/VideoSettingsSheet.kt:565-574`). It is NOT sent as top-level `dub`: it goes out as `edit: {dub: {language}}` (`AK/core/CreateSettingsV2.kt:277-281,304`). See section 11. |
| `voice_polish` | V2 only, with a video attached, its sound kept, and `capabilities.voice_polish.available`. Toggle "Polish my voice" / "Mejorar mi voz" (Experimental), default off; sends `"on"` (`IV/VideoSettingsSheet.swift:427-441`, `IC/CreateV2.swift:248,368`). | Same (in the Sound section) (`AK/ui/VideoSettingsSheet.kt:579-582`, `AK/core/CreateSettingsV2.kt:290-294`). |
| `voice_polish_tighten` | Sub-toggle "Trim pauses and fillers" / "Recortar pausas y muletillas", only while Polish is on and `voice_polish.tighten.available`; sends `"on"` (`IV/VideoSettingsSheet.swift:437-440`, `IC/CreateV2.swift:249`). | Same (`AK/ui/VideoSettingsSheet.kt:581`). |
| `soften` | V2 only, with a video attached and `capabilities.soften.available`. Toggle "Soften skin" / "Suavizar piel" (Experimental), default off; sends `"on"` (`IV/VideoSettingsSheet.swift:442-446`, `IC/CreateV2.swift:250`). | Same (`AK/ui/VideoSettingsSheet.kt:484-486`). |
| `cold_open` | Sent only as `true`. Toggle "Start with the best moment" / "Empezar con el mejor momento", hint "Plays your best sentence first, then the full video.", default off, remembered (`IC/GenerateBody.swift:27`; `IV/CreateOptionsSheet.swift:48-54`; `IV/VideoSettingsSheet.swift:596-602`). Not gated by any capability. | Same (`AK/core/GenerateBody.kt:34`; `AK/ui/OptionsSheet.kt:131`; `AK/ui/VideoSettingsSheet.kt:636`). |
| `treatment` | [NOT EXPOSED] | [NOT EXPOSED] |
| `own_media_only` | Sent explicitly true/false whenever something of the person's own is attached (photos, clips, library items; not a presentation). Toggle "Only use my media" / "Usar solo mis fotos y videos"; default ON, last choice kept on the phone (`IC/GenerateBody.swift:32`, `IC/OptionsRules.swift:71-75`, `IV/CreateOptionsSheet.swift:24-32`, `IV/VideoSettingsSheet.swift:603-610`). | Same; ES "Usar solo mis medios" (`AK/core/GenerateBody.kt:46`, `AK/ui/ComposerViewModel.kt:183-187`, `AK/ui/OptionsSheet.kt:84`, `AK/ui/VideoSettingsSheet.kt:637`). |
| `watermark` | [NOT EXPOSED] never sent; iOS does not read `capabilities.watermark`. | Sent only when the person changed it for this video: `{mode, presence?}`. Row "Watermark" / "Marca de agua": "Default" (omitted) + server modes except `custom` (comment: "the person's own logo is set up on the web for now"); plan-locked modes disabled with the plan name; when `forced` the row is a fixed value with the server's note. For mode `videomk` a second row "Shows" / "Se muestra" picks `presence` (server `presences`, e.g. always / moments). V1 Options and V2 Extras (`AK/core/GenerateBody.kt:44`, `AK/ui/OptionsSheet.kt:139-166`, `AK/ui/VideoSettingsSheet.kt:650-677`). Position, opacity, size, style, end card: never sent. Not remembered. |
| `media` | Sent: ids of phone photos uploaded for this draft (`IC/GenerateBody.swift:16`). Attach button "Add photos, videos or a presentation" > "From your phone" (`IV/CreateView.swift:435-445`). | Same (`AK/core/GenerateBody.kt:27`, `AK/ui/CreateScreen.kt:605-612`). |
| `media_meta` | Sent for phone photos that have data: `{taken, src, tz, lat, lon}` (`IC/GenerateBody.swift:22-23`, `IC/Photos.swift:187-201`). Only after the time-and-place consent (asked once before the first attach, default OFF) (`IV/CreateView.swift:210,217`, `IV/AppModel.swift:218`). | Same idea; meta is limited by the consent mirror (`AK/data/PhotoSettings.kt:15-16,38`, `AK/core/PhotoMeta.kt:18-27`, `AK/core/GenerateBody.kt:32`). |
| `library_media` | Sent: My media ids; a video is `{id, start, sound}`. `start` is always 0 (no picker for the moment); `sound` = the one switch "Use the sound of my videos" (default ON) and the video has audio (`IC/GenerateBody.swift:18-21`, `IC/LibraryClips.swift:5,61-62`, `IV/CreateModel.swift:85,321-330`). Whole phone videos that finished uploading also ride here as `{id, start:0, sound}`. Attach menu > "From VideoMK library". | Same (`AK/core/GenerateBody.kt:28-31`, `AK/core/LibraryClips.kt:11-31`). |
| `prepare_after_create` | Sent `true` whenever `library_media` is present (`IC/GenerateBody.swift:20`). | Same (`AK/core/GenerateBody.kt:30`). |
| `video_assets` | Sent: ids of READY short clips cut on the phone (first N seconds); never with a presentation (`IC/GenerateBody.swift:35`, `IV/CreateView.swift:1217`). | Same (`AK/core/GenerateBody.kt:52`). |
| `deck` | Sent: the uploaded presentation id. Attach menu > "Files (photos, videos, presentations)" (hint "Choose a PowerPoint or PDF too"). A presentation excludes photos and videos (alert with "Use the presentation" / "Use the photos and videos") (`IC/GenerateBody.swift:14`, `IV/CreateView.swift:1342-1345`). Feature hidden when `capabilities.deck` is absent (`IV/CreateModel.swift:356`). | Same (`AK/core/GenerateBody.kt:21`, `AK/core/AttachMenu.kt:11-17`). Formats pptx/pdf, 50 MB, 60 slides unless the server says otherwise (`AK/core/Deck.kt:32-45`). |
| `documents` | Sent: `[{id, role, mode}]` for an attached text (long paste turned into a file over `paste_to_file_chars`, or .txt/.md/.rtf/.docx/text PDF). Mode: auto, or the person's "Use as script" (verbatim) / "Use as notes" (brief) (`IC/GenerateBody.swift:15`, `IV/CreateModel.swift:111-123`, `IC/Document.swift:29-34`). Hidden when `capabilities.documents` is absent. | Same; role is always `reference` (`AK/core/GenerateBody.kt:22`, `AK/core/Docs.kt:16-37`). |
| `dictation_ids` | Sent: up to the last 20 Better dictation clip ids behind the prompt (`IC/GenerateBody.swift:38`, `IC/BetterDictation.swift:50`). | Sent: first 20 (`AK/core/GenerateBody.kt:53`, `AK/core/BetterDictation.kt:60`). |
| `client_request_id` | Always sent (`IC/GenerateBody.swift:7`). | Always sent (`AK/core/GenerateBody.kt:23`). |
| `price_token` | Sent when a real token (max 600 chars) is in hand: the confirmed review's token, or for a presentation the quote's (`IC/GenerateBody.swift:37`, `IV/CreateModel.swift:647`). | Sent the same (`AK/core/GenerateBody.kt:49`). |
| `grace` | [NOT EXPOSED] never sent | [NOT EXPOSED] never sent |
| `template` | V2 only: `{id, version, touched}`; settings the template governs are removed from the body unless the person changed them (`IC/GenerateBody.swift:40`, `IC/Templates.swift:94-111,162-167`). | Same (`AK/core/GenerateBody.kt:56`). |
| `from_video` | Sent alone (`{"from_video": id}`) by the one-tap second video (`IC/FirstRun.swift:132`, `IC/APIClient.swift:171-175`). | Same (`AK/core/FirstRun.kt:121`, `AK/core/Api.kt:132-135`). |
| Headers | `X-Platform: ios`, `X-App-Version`, `X-Timezone`, `X-Region` (2 letters, when known), `X-Locale` (en or es) on every call (`IC/APIClient.swift:255-260`). | `X-Platform: android`, `X-App-Version`, `X-Locale`, `X-Timezone`, `X-Region` (`AK/core/Api.kt:386-391`). |

Client-side media rules [both unless marked]:
- Photos and videos share ONE total per video = min(`max_photos`, `plan_max_photos`); built-in 500 until the server answers; the menu says "Full: 500 of 500" (`IC/Photos.swift:6-27`, `AK/core/Photos.kt:27-40`, `AK/core/AttachMenu.kt:39-48`). [Android] if the server omits `max_photos` the fallback is 100, not 500 (`AK/core/CreateModels.kt:62,150`).
- Photos are prepared on the phone: max 10,000,000 bytes per upload (`IC/Photos.swift:31`, `AK/core/Photos.kt:54`); [Android] longest side 2048 px (`AK/core/Photos.kt:55`).
- Short clips (`video_upload`): formats default mp4 / quicktime / webm, `max_bytes` default 150 MB, the first `used_seconds` (default 5) are used, `clips_per_video` default 2, `clips_per_day` (`AK/core/VideoClip.kt:37-58`, `IC/VideoClip.swift:10-32`).
- Whole phone videos, only where `video_upload.whole_file`: a video longer than 20 s goes up whole; limits default 20 GB and 14,400 s (`AK/core/VideoClip.kt:65-67`, `AK/core/RawVideos.kt:55-56`, `IC/WholeVideos.swift:10-13`).
- Uploads over 100 MB wait for Wi-Fi unless the person allows mobile data (`IC/UploadGate.swift:24`, `AK/core/UploadGate.kt:24`).
- Better dictation clip: stops at 6 minutes / 3 MB or the server's lower limit (`AK/core/BetterDictation.kt:14-28`); strings "Recording stopped at 6 minutes." [both].
- [Android only] "Upload quality" / "Calidad de subida" (V2 sheet, Sound section, only when `capabilities.upload_optimise.available`): "Optimised (faster, recommended)" (default) / "Original". A phone preference, never sent with the request (`AK/ui/VideoSettingsSheet.kt:596-606`, `AK/core/UploadOptimise.kt:23-32,66-74`).
- "Use the sound of my videos" / "Usar el sonido de mis videos": default ON, shown only with a video attached; decides `sound` of every video (`IV/CreateOptionsSheet.swift:33-40`, `IV/VideoSettingsSheet.swift:399-402`, `AK/ui/OptionsSheet.kt:83`, `AK/ui/VideoSettingsSheet.kt:464`).
- Create needs the AI data consent once before the first request (`IV/CreateView.swift:1193-1197`, `AK/ui/CreateScreen.kt:395`).

Remembered between videos (on the phone only, per account): platform, aspect, resolution (iOS: never 4K), length, colours, subtitles, cold open, language, look + cast. NOT remembered: prompt, attachments, every V2 choice, watermark (`IC/CreateModels.swift:437-468`, `AK/core/CreateLogic.kt:103-119`).

---

## 2. Fields the API accepts that the app NEVER sends

| Platform | Never sent |
|---|---|
| iOS | `max_images_per_minute`, `style`, `presenter`, `visual_style`, `treatment`, `dub`, `watermark` (any part), `grace`; `motion_style: calm`, `music: auto`, `cutout: off`, `layout: auto`, `captions: true`, `cold_open: false`, `language: auto` are never sent as explicit values (absence means the default); platforms `reels` and `tiktok` are never sent (the chip sends `shorts`). |
| Android | `max_images_per_minute`, `presenter`, `visual_style`, `treatment`, top-level `dub` (it sends `edit.dub` instead), `grace`; `watermark.position/opacity/size/style/end_card` and watermark mode `custom`; `style` only on servers without the look picker; the same "explicit default" values as iOS; plus `platform: other`, `aspect: 16:9`, `resolution: 1080p` are omitted (`AK/core/GenerateBody.kt:37-39`). |

## 3. Things the app sends that are not in the list

| What | Who | Where |
|---|---|---|
| `ingredients` (subset of `stock_video`, `stock_photo`, `own_media`, `sketch`) | both, V2 | "Ingredients" / "Ingredientes" chips: "Stock videos", "Stock photos", "Your photos and videos", "Sketchboard". Sent only when picked and different from the look's defaults. Rules: at least one stays on; "Your photos and videos" needs media and is locked on under Real while media is attached (`IC/CreateV2.swift:241,318-332,355-358`, `IV/VideoSettingsSheet.swift:282-300`, `AK/core/CreateSettingsV2.kt:211-224,298`) |
| `sketch_style` (`paper`, `night`, `neon`, from server) | both, V2 | "Sketch style" / "Estilo de boceto": Paper / Night / Neon; tapping the chosen one again un-chooses it (`IV/VideoSettingsSheet.swift:302-340`, `AK/ui/VideoSettingsSheet.kt:361-396`) |
| `edit: {dub: {language}}` | Android, V2 | see `dub` above |
| `watermark.presence` | Android | "Shows" row |
| Background phrase appended to `prompt` | both | "Background" / "Fondo" chips from `looks.backgrounds.ask[]`, only for a look that honours it and with nothing attached (`IC/OptionsRules.swift:28-34`) |
| `media_meta` keys `src`, `tz` (and on Android the model also holds `gallery`, `name`) | both | `IC/Photos.swift:197-201`, `AK/core/PhotoMeta.kt:18-21` |
| Request check `POST videos/brief`: `prompt`, `options{...}`, `media_count`, `answers`, `video_assets`, `library_media`, `videos_pending`, `credits_for`, `template` | both | `IC/CreateModels.swift:508-570`, `AK/core/CreateModels.kt:195-218` |
| Quote `POST videos/quote`: `target_minutes`, `resolution`, `prompt`, `documents`, `style`, `cold_open`, `cutout`, `layout`, `voice_polish`, `voice_polish_tighten`, `soften`, `motion_style`/`reduced_motion`, `library_media`, `video_assets`, `declared{photos, videos[]}` | both | `IC/Quote.swift:172-189`, `AK/core/Quote.kt:102-120` |

---

## 4. Flags and which backend each build talks to

| | iOS | Android |
|---|---|---|
| API base config | Info.plist keys `VMKApiBase`, `VMKAuthDomain`, `VMKClientID`, `VMKShareApiBase`, filled per build configuration (`IC/Config.swift:25-34`, `mobile/ios/project.yml`) | BuildConfig `API_BASE`, `AUTH_DOMAIN`, `CLIENT_ID`, `SHARE_API_BASE` per build type (`mobile/android/app/build.gradle.kts:69-81`, `AK/core/Config.kt:21-26`) |
| Debug | QA: `https://rj1uhfqld0.execute-api.eu-west-1.amazonaws.com/prod` | QA (same URL, `build.gradle.kts:32,71`) |
| Tester build | "Beta" configuration (TestFlight scheme `VideoMK-TestFlight`): release-compiled, QA backend, V2 ON | release built with `-PvmkReleaseBackend=qa`: QA backend (`build.gradle.kts:21-26`); V2 only with `-PvmkCreateV2=true` |
| Store release | "Release": all four values EMPTY: the app shows "not configured" (`project.yml` Release block) | release without the QA flag: values from `-PvmkProd*`, EMPTY by default: "Not configured" (`build.gradle.kts:21-22,77-80`) |
| So today | No build points at a production backend. Every usable build is QA. | same |
| Other build switches | `VMK_AUTH_GOOGLE` / `VMK_AUTH_APPLE` (both "NO" by default) | `vmkAuthGoogle` (default true), `vmkAuthApple` (default false) (`build.gradle.kts:30-31`) |
| Compile-time | `EDIT_FIELDS_ON = true`: cut-out and layout go on the wire (`IC/CreateV2.swift:14`) | none found |
| Remote (capabilities) switches that hide Create features | [both] `intake`, `quote`, `lengths.auto`, `deck`, `documents`, `looks.look`/`looks.cast`, `looks.ingredients`, `looks.sketch_style`, `looks.backgrounds`, `music`, `voice`, `cutout`, `layout`, `voice_polish`(+`tighten`), `soften`, `motion_style.available`, `templates`, `dictation`, `video_upload` (+`whole_file`), `first_video`, `experimental`, `consents`, `ai_consent`, `purchases`; [Android only] `watermark`, `upload_optimise`, `lengths.plan_max_seconds`/`locked`, `resolutions[].available` (`IC/CreateModels.swift:119-156`, `AK/core/CreateModels.kt:143-168`) |
| Capabilities not loaded | Fallback offers 16:9, 1080p, no request check; a line says why with "Try again"; last good answer is cached per account and language (`IC/CreateModels.swift:169-171`, `IV/CreateModel.swift:231-257`) | Same idea; no pills are drawn while nothing is known (`AK/core/CreateModels.kt:135-141`, `AK/ui/CreateScreen.kt:476-481`) |

---

## 5. Clarifying questions (brief / intake)

[both] After the Create tap the app calls `POST videos/brief` when: the server says `intake: true`, no presentation is attached, and the prompt is valid (10+ characters). Media with no words skips it (`IV/CreateModel.swift:551-558`, `AK/ui/ComposerViewModel.kt:1255,1265`). The button becomes a capsule "Checking your request" / "Revisando tu solicitud" with Cancel; "Taking a little longer" after 2.5 s; after 8 s or any failure the video simply goes on without a brief (`IC/CreateModels.swift:662-688`, `AK/core/CreateLogic.kt:172-186`).

Outcomes: go on (with credits: the confirmation card), questions, "We can't make this one" (with a "Use this" suggestion), "Attach your recording" (`reason: needs_media`), blocked, paused, not enough credits.

Questions UI [both]: at most 3 questions, one at a time, server-written options; "Other…" free text (max 200 chars), "You decide", per-question skip, back, and "Skip all" / "Omitir todo" (iOS hint: "Starts the video without more questions"). Then a summary "Ready when you are" with chips that reopen a question, "Edit request" and "Create" (`IC/CreateModels.swift:692-739`, `IV/CreateSheets.swift`, `AK/core/CreateLogic.kt:190-244`, `AK/ui/CreateSheets.kt`). Fully skippable: skipping everything starts the video with no summary (`IV/CreateModel.swift:669-673`). Differences: [Android] cuts each question to 5 options (`AK/core/CreateModels.kt:242`); iOS does not. Both show the label "Skip all" (Android string `question_skip_all`, test tag `makeItNow`).

---

## 6. Quote, price display, "Why N credits?", grace window, Auto length

| Topic | iOS | Android |
|---|---|---|
| Price before the tap | No number on the Create button, ever (comment R340) (`IV/CreateView.swift:1042`). Caption under the dock: "N credits left". Balance 0: the button becomes "Get credits". | Same: the button passes `credits = null`; a quiet "…" while the first price loads (`AK/ui/CreateScreen.kt:620`, `AK/ui/CreateDockUi.kt:97-101`). When the balance cannot pay but a shorter length can: button "Create · 1 min" (`AK/ui/CreateScreen.kt:307,597`). |
| What the live quote is used for | Auto length's number, the time estimate line, "that's a lot for this length" fit line, plan limit line with "See plans", the price token for a presentation (`IV/CreateModel.swift:495-530`). Failure: "We couldn't get the price." | Same (`AK/ui/CreateScreen.kt:543,576-581`); "We couldn't get the price." with retry (`quoteFailedLine`, `quoteRetry`). |
| Where the number appears | The confirmation card after the review: "This video will use N credits", optional "A + B for extra scenes. Refunded if none are needed." (`IV/CreditConfirm.swift:23-26`, `IC/CreditConfirmRules.swift:6-43`) | Same card (`AK/ui/CreditConfirmCard.kt`, `AR/values/strings_confirm.xml`) |
| "Why N credits?" | [NOT EXPOSED]. No per-video breakdown. A generic explainer exists only in the wallet (`IV/WalletView.swift:59-60`). The string "What does this cost?" lives in `CostLine` (`IV/Components.swift:23`), used only on the presentation card (`IV/DeckViews.swift:92`). | [NOT EXPOSED] per video. V1 only: an info icon "About quality and credits" next to Quality, shown only when a resolution costs more, opens the generic "How credits work" sheet (`AK/ui/OptionsSheet.kt:124`, `AK/ui/CreateScreen.kt:795`, `AK/ui/Components.kt:248-268`). "What does this cost?" is in `CostLine` but its only caller passes `showWhy = false` (`AK/ui/DeckUi.kt:117`). In V2 there is no explainer on Create. |
| Not enough credits | Card "You need N credits and have M" + "Nothing was started and nothing was used. Your request is kept." + "Get credits" / "Edit request" (`IV/CreateModel.swift:612-616`) | Same strings (`AR/values/strings_confirm.xml:25-27`) |
| Price changed (409) | Silent re-review, at most 2 per tap, then "We couldn't start this video. Try again." (`IC/CreditConfirmRules.swift:86-90`, `IV/CreateView.swift:1228-1235`) | String "The price is now N credits. Tap Create to go on." exists (`cx_price_changed`); flow not read in detail. |
| Grace window | The server `grace` field is never sent. The apps have their OWN countdown on the confirmation card: 5 s (10 s with VoiceOver / Switch Control), a draining bar "Starts in N s", buttons "Cancel" / "Pause" ("Resume") / "Start now" ("Cancelar" / "Pausa" ("Seguir") / "Empezar ya"). Leaving the app during the countdown starts the video at once. Cancel returns the form untouched (`IC/CreditConfirmRules.swift:46-84`, `IV/CreateModel.swift:619-633`). The request only goes to the server after the countdown. | Same: 5 s, 10 s with assistive tech (`AK/core/CreditConfirm.kt:12-14,84-88`). |
| "Don't wait next time" | [NOT EXPOSED]: no such string or setting anywhere in the app. | [NOT EXPOSED]. |
| Auto length | Offered only when `lengths.auto` AND `quote` are true; never with a presentation. It is the default once a photo or video is attached; a hand pick always wins. Pill "Auto · about 2 min"; note "VideoMK picks the length that fits your photos and videos." or "Your request says X, so that is the length." / "Shortened to what your credits cover." / "Your plan's longest video is X." Sends `target_minutes: "auto"` (`IC/AutoLength.swift:23-59`, `IV/CreateModel.swift:419-427`). | Same (`AK/ui/VideoSettingsSheet.kt:526-529,543`, `AK/core/GenerateBody.kt:25`). |

---

## 7. Settings screen: what changes future videos

There is NO default-watermark setting, NO logo upload, NO "Don't wait next time" on either app. Files: `IV/SettingsView.swift`, `AK/ui/SettingsScreen.kt`.

| Item | Label EN / ES | Values | Default | Stored / endpoint | iOS | Android |
|---|---|---|---|---|---|---|
| App language | "Language" / "Idioma" | iOS: "Automatic", English, Español. Android: "Same as my phone", English, Español. Android hint: "The language of the app. It does not change the language of your videos." | follows the phone | on the phone; changes `X-Locale` and reloads capabilities (`IV/AppModel.swift:399-402`) | yes (`IV/SettingsView.swift:37-48`) | yes (`AK/ui/SettingsScreen.kt:72`) |
| Photo and video time and place | "Photo time and place" / "Hora y lugar de las fotos" | on / off; line "Off. We do not read or keep the time and place of your photos and videos." | OFF until the person says yes (also asked once by a sheet before the first attach: "Use the time and place of your photos?" since R462, "Allow" / "Not now") | server: `PUT /users/{id}/ai-consent {kind: photo_meta, version, platform, app_version}`, `DELETE ?kind=photo_meta` (`AK/core/Consents.kt:17-24,85`, `IC/Consents.swift:7-12,103`) | yes (`IV/SettingsView.swift:54-58`) | yes (`AK/ui/SettingsScreen.kt:84`) |
| Marketing email | "News and offers by email" / "Novedades y ofertas por correo" | on / off | OFF | same endpoint, `kind: marketing` | yes | yes |
| Organize new uploads | "Organize new uploads" / "Organizar las subidas nuevas" | Ask / Always / Never | server's | library API `POST prefs {organize}` (`AK/core/MediaApi.kt:129`) | yes | yes |
| Better dictation | section "Dictation", toggle "Better dictation" / "Dictado mejorado" | on / off; where the plan lacks it: "Better dictation with Pro" | ON | on the phone. Shown in Settings only when V2 is on; with V1 it is in the Options sheet | `IV/SettingsView.swift:179-193`, `IV/CreateOptionsSheet.swift:66-77` | `AK/ui/SettingsScreen.kt:76,133-143`, `AK/ui/OptionsSheet.kt:169-173` |
| Uploads on mobile data | "Uploads on mobile data" / "Subidas con tus datos" (Android ES "Subidas con datos móviles") | "Wait for Wi-Fi for big files" / "Always upload" | wait for Wi-Fi (files over 100 MB) | on the phone | menu (`IV/SettingsView.swift:86-99`) | one switch (`AK/ui/SettingsScreen.kt:91-96`) |
| AI data consent | row opens the consent sheet with "Withdraw permission" | granted / not | not granted | server ai-consent | yes | yes |
| Upload quality | "Upload quality" / "Calidad de subida" | Optimised / Original | Optimised | on the phone; NOT in Settings: it sits in the V2 Video settings sheet | [NOT EXPOSED] | V2 sheet only |
| Default watermark, position, size, opacity, style, end card, logo upload | | | | | [NOT EXPOSED] | [NOT EXPOSED] in Settings (per-video mode + presence only, see section 1) |
| Hidden: redesign flag | 7 taps on "About" | on / off | build default | on the phone | yes | yes |

Sticky choices made on Create (not in Settings) that change future videos: "Only use my media" (default ON, last choice kept), the remembered pills (section 1), Better dictation.

---

## 8. First-video experience

[both] Active when the server's `first_video` says `eligible` and `allowed_here` with at least one starter, and the person has no video yet (`IC/FirstRun.swift:38,76`, `AK/core/FirstRun.kt:53`).

- Starters: a welcome line "Pick an idea, or say your own." / "Elige una idea, o cuéntanos la tuya." and up to 5 chips (3 on a short screen) from `first_video.starters[]`. A tap types the starter's prompt into the field; Create is still one more tap (`IV/CreateView.swift:352-364`, `IC/FirstRun.swift:92-94`, `AK/core/FirstRun.kt:82-83`).
- What it pre-sets (defaults only; the person can still change every one; nothing is locked) (`IC/FirstRun.swift:80-89`, `AK/core/FirstRun.kt:60-80`):
  - length: the preset nearest to the policy's `length_minutes` (built-in 0.5 = 30 s); [Android] nearest one the plan allows
  - shape: the Shorts platform when it is 9:16 and supported (platform `shorts`, aspect 9:16, its resolution), else just aspect 9:16
  - look: the policy's look (built-in `whiteboard`, shown as Sketch) when available and allowed by the plan
  - language: the app language, when the server lists it
- Refusal texts: "So many people are making their first video today that we are at the limit. Please try again tomorrow, your free video is waiting."
- One-tap second video: on the finished first video, one chip "See it as real footage" / "Míralo con imágenes reales" or "See it as a sketch" / "Míralo como un boceto" (the other look), hint "Makes the same idea again in the other look". It sends ONLY `{"from_video": id}`; the server keeps the idea, length, shape and language and flips the look. Shown only when `first_video.second_video.param == "from_video"`, until tapped once (`IC/FirstRun.swift:60,121-132`, `IV/VideoDetailView.swift:165`, `AK/ui/VideoDetailScreen.kt:297`).
- Other videos get "Make another" chips instead (same sentence with one change: as a Short, in the other language, a 30 s cut); they only pre-fill Create, nothing is sent (`IV/VideoDetailView.swift:259-491`).

---

## 9. Editor: what can be changed after creation

Same six operations on both (`IC/Editor.swift:260-277`, `AK/core/Editor.kt:172-190`), sent to `POST videos/{id}/edits` with `mode: preview | final`.

| Property | iOS | Android |
|---|---|---|
| Title | yes (`titleField`) | yes (`titleField`) |
| Narration text of a scene | yes (`narrationField`) | yes |
| Photo of a scene (pick another candidate) | yes | yes (`pickedNote`) |
| Delete a scene | yes | yes |
| Reorder scenes | yes (`reorderScenes`) | yes (`reorderToggle`) |
| Subtitles on/off | yes (`captionsToggle`, `IV/EditorView.swift:77`) | yes (`captionsToggle`) |
| Preview vs Publish | yes | yes |
| Fix one word or name ("A word or name is wrong", op `fix_word`) | yes, from the video screen (`IV/VideoDetailView.swift:106`, `IC/FixWord.swift:4-6`) | yes (`AK/ui/Root.kt:212`) |
| Length, look, aspect, resolution, language, voice, music, watermark, cold open, cut-out, layout | no | no |

---

## 10. Differences: iOS vs Android

| Topic | iOS | Android |
|---|---|---|
| `platform` / `aspect` / `resolution` on the wire | always sent | omitted at `other` / 16:9 / 1080p |
| Watermark per video | no control, never sent | "Watermark" + "Shows" rows (V1 and V2) |
| Dubbing | none | "Dub my recording into" (V2), sent as `edit.dub` |
| Upload quality (smaller copy of attached videos) | none (no upload optimisation code) | V2 sheet, default Optimised |
| Plan lock on lengths | not read; the server refuses | dimmed with the plan name |
| Plan lock on quality (4K) | not read | plan tag, not tappable |
| Prompt max length | fixed 10,000 (server knob ignored) | follows `prompt_max_chars` |
| Paste-to-file threshold | fixed 5,000 (`IV/CreateModelDocuments.swift:49`) | follows `paste_to_file_chars` (`AK/ui/ComposerViewModel.kt:1428`) |
| `style` (older scene style) | never | only on servers without the look picker |
| Where "Polish my voice" sits (V2) | "Your recording" section | "Sound" section |
| "Dynamic" motion chip | no tag | "Experimental" tag |
| Cut-out labels | app strings | server labels when `capabilities.cutout` sends them |
| Quote `edit_note` line | not shown | shown under the cut-out |
| Language row value when auto | shows "Auto" (the menu item says "Same as my description") (`IV/VideoSettingsSheet.swift:579`) | shows "Same as my description" |
| Request-check status `unsafe` | treated as blocked (`IC/CreateModels.swift:599`) | treated as "We can't make this one" (`AK/core/CreateModels.kt:245`) |
| Question options | all | first 5 |
| `brief` passed to generate | string values only | the server's object untouched |
| `dictation_ids` over 20 | keeps the LAST 20 | keeps the FIRST 20 |
| `max_photos` missing from the server | 500 | 100 |
| Release default of the redesign | Beta (TestFlight) ON, Release OFF | release OFF unless a Gradle property |
| Mobile-data upload setting | menu of two | one switch |
| "Create · 1 min" one-tap shorter video when credits are short | no | yes |

Web (only what is evident from this code and its comments, not checked against the web source): the Android Options comment says the person's own logo watermark "is set up on the web for now" (`AK/ui/OptionsSheet.kt:146`); `IC/FixWord.swift:4` and `IC/CreditConfirmRules.swift:30` name web twins (`frontend/src/lib/fixWord.ts`, `parseReviewCredits`). The server-side grace window with "Don't wait next time", watermark position / size / opacity / style / end card, `visual_style`, `presenter`, `treatment` and `max_images_per_minute` have no mobile UI at all; if they have UI it is on the web.

---

## 11. Quality observations (facts with file:line)

1. [iOS] The server prompt limit is never applied. `PromptLimits.follow(max:paste:)` exists (`IC/Models.swift:343-346`) and `prompt_max_chars` / `paste_to_file_chars` are decoded (`IC/CreateModels.swift:152-153`), but nothing calls `follow`: the only `.follow(` calls in the app are `PhotoLimits.follow` (`IV/CreateModel.swift:268`) and `VideoClipRules.follow` (`IC/VideoClip.swift:503`). iOS stays at 10,000 / 5,000 whatever the server says. Android applies both (`AK/ui/ComposerViewModel.kt:1202,1428`).
2. [Android] Dubbing looks like a dead control. The sheet offers "Dub my recording into" and says "Dubbing uses more credits." (`AK/ui/VideoSettingsSheet.kt:565-574`), but the choice is sent as `edit: {dub: {language}}` (`AK/core/CreateSettingsV2.kt:277-281,304`), while the server's typed reader takes top-level `body.get("dub")` (`backend/lambdas/common/edit_fields.py:41`); the same Android file says the server drops `edit` (`AK/core/CreateSettingsV2.kt:17-18`). The dub choice is also absent from the quote body (`AK/core/Quote.kt:104-120`), so the price shown cannot include it. The language list is `capabilities.languages` filtered to 2-letter ids, not the server's dub capability (`backend/lambdas/common/edit_fields.py:22,138`).
3. [both] Store-release builds hide most new options. With the flag at its plain-release default (section 0) a creator has no templates, ingredients, sketch style, music, motion, cut-out, split layout, polish, soften (and on Android no dub or upload quality).
4. [both] No build is configured for a production backend (section 4): Release values are empty.
5. [iOS] No plan locks for length or quality: `CreateCapabilities.Lengths` reads only `min_minutes`, `max_minutes`, `presets`, `auto` (`IC/CreateModels.swift:48-62`) and `Resolution` reads no `available` / `requires_plan` (`IC/CreateModels.swift:10-23`). A length or 4K the plan does not allow can be picked and is refused by the server. Android dims them (`AK/ui/VideoSettingsSheet.kt:530-537,645`).
6. [iOS] Watermark is absent on iOS entirely while Android offers it per video; neither app has a default-watermark setting (section 7).
7. [both] V2 lost the free aspect choice: V1 Options has "Format" tiles 16:9 / 9:16 / 1:1 / 4:5 (`IV/CreateOptionsSheet.swift:59`, `AK/ui/OptionsSheet.kt:175-180`); the V2 sheet has only platform tiles (`IV/VideoSettingsSheet.swift:459-484`, `AK/ui/VideoSettingsSheet.kt:499-517`). 1:1 can only be reached if a platform's own aspect is 1:1. The "Custom" state still exists in the summary text (`IV/VideoSettingsSheet.swift:33`).
8. [both] The grace window contract is unused: `grace` is never sent and the 5 s / 10 s countdown lives in the app (`IC/CreditConfirmRules.swift:49-50`, `AK/core/CreditConfirm.kt:12-14`). The numbers are hard-coded, not from capabilities. No "Don't wait next time".
9. [both] No "Why N credits?" for a video. The string "What does this cost?" is effectively unused: Android's only `CostLine` caller passes `showWhy = false` (`AK/ui/DeckUi.kt:117`); iOS uses `CostLine` only on the presentation card (`IV/DeckViews.swift:92`). In V2 there is no credits explainer on Create on either app.
10. [both] Hard-coded numbers in strings where a server value exists: "Mix needs the sketchboard and a plan with videos of 60 s or more." while `mix.min_seconds` is parsed (`IC/CreateV2.swift:54,163`, `AK/core/CreateSettingsV2.kt:41,110`); "Recording stopped at 6 minutes." while the limit is min(server, 360 s) (`AK/core/BetterDictation.kt:23,27`); iOS "Files over 100 MB wait for Wi-Fi…" from an app constant (`IC/UploadGate.swift:24`).
11. [Android] 2160p is always labelled "4K" by the app, ignoring the server label (`AK/ui/OptionsSheet.kt:232`, `AK/ui/VideoSettingsSheet.kt:644`).
12. [iOS vs Android] `dictation_ids` over 20 are cut from different ends (`IC/GenerateBody.swift:38` suffix; `AK/core/GenerateBody.kt:53` take).
13. [iOS vs Android] `unsafe` from the request check maps to different sheets (`IC/CreateModels.swift:599`; `AK/core/CreateModels.kt:245`).
14. [iOS] The review answer is decoded with `brief: [String: String]?` (`IC/CreateModels.swift:588-589`). If the server's brief ever holds a non-string value the whole answer fails to decode, the check counts as failed and Create goes on with no brief and no credits confirmation (`IC/CreateModels.swift:637,672`). Android keeps the object as is.
15. [iOS] Quote prompt is cut at 1,500 characters for Auto length and 10,000 with a document, hard-coded (`IC/Quote.swift:174`); Android uses the prompt limit (`AK/core/Quote.kt:107`).
16. [Android vs iOS] `max_photos` fallback differs (100 vs 500) when the server omits it (`AK/core/CreateModels.kt:150`; `IC/Photos.swift:8`).
17. [both] A My media video is always sent with `start: 0`; the `{id, start, sound}` contract allows a start but no control sets it (`IC/LibraryClips.swift:61-62`, `AK/core/LibraryClips.kt:11-15`).
18. [both] `cold_open` is offered on every video with no capability gate (`IV/VideoSettingsSheet.swift:596`, `AK/ui/VideoSettingsSheet.kt:636`), although its hint talks about "your best sentence".
19. [iOS] Language row shows "Auto" for the default while its menu item reads "Same as my description" (`IV/VideoSettingsSheet.swift:573,579`; `IV/CreateOptionsSheet.swift:149,155`).
20. [docs] `docs/mobile/SPEC.md` no longer describes the product (section 1.4 excludes uploads; section 2 lists iPad, while `mobile/ios/project.yml` sets `TARGETED_DEVICE_FAMILY: "1"`, iPhone only).

Not verified (out of time, flagged so nobody relies on it): the exact file-type filters of the phone pickers and the Files picker; the My media picker (All / Photos / Videos); the Android "Trim" action on an attached video (`cx_video_trim`); the Android 409 price-changed flow; whether Android also starts the video when the app is left during the countdown; the V1 Look sheet labels beyond the server's own.
