# Slice A: the create form and the request contract; formats; plans; what is switched on

**Summary (5 lines)**
1. `POST /users/{id}/videos/generate` accepts about 45 request fields today (not the 22 the brief lists): on top of the classic ones there are `target_minutes: "auto"`, `documents`, `music`, `motion_style`, `visual_style`, `reduced_motion`, `cutout`, `layout`, `dub`, `voice_polish`, `voice_polish_tighten`, `soften`, `cold_open`, `ingredients`, `sketch_style`, `translation`, `own_media_only`, `treatment`, `template`, `from_video`, `grace`, `price_token`, `prepare_after_create`.
2. Price is no longer just "started minutes x 2 for 4K". Code default (v1) = started minutes x 3 for 4K; PRODUCTION runs the v2 price list at credit scale x10 (10 credits a minute for minutes 1-3, 12 from minute 4, 4K 60 a minute, long attached videos and many attachments cost extra); QA additionally has the per-look price floor ON (whiteboard 3, cartoon 2, everything else 2 credits per started minute at scale 1).
3. Plans in code: Free (45 s max where the first-video policy is on, which is QA and prod; 1080p; 30 photos+videos; forced VideoMK lockup + end card), Pro (5 min; 1080p; 200; may remove the mark or use "moments"), Max (12 min; 4K; 500; own logo). Nothing can be bought yet (`PURCHASES_LIVE = False`, all `purchases_*_on` off).
4. Most behaviour is decided by about 150 RUNTIME KNOBS in one SSM parameter per stage (`common/plans.KNOBS`), not by code or deploy flags. Their live values cannot be read from the repo; the last measured snapshot is docs/PRODUCTION_SWITCH_R389.md (2 Dec 2026). Eleven newer quality knobs default ON on QA and OFF on prod by stage env.
5. As of 3 Dec 2026: the web app (app.videomk.com) talks to PROD (prod backend code = commit `a0f57435`, older than main); the phone builds talk to QA (main `7bf8c81c`). So "what a creator can do" differs by client AND by stage.

> **IMPORTANT for whoever merges the slices: the checkout at `/Users/chleiva/code/videomk` is a detached HEAD at `e8297175` (28 Nov 2026), 1,151 commits behind `origin/main` (`7bf8c81c`, 3 Dec 2026 21:05 UTC).** Everything below was read from `origin/main` through the worktree `/private/tmp/vmk-deploy-qa` (clean except an untracked `backend/layers` and a CDK-written `cdk.context.json`). File:line references are for `origin/main`; they do NOT match the stale checkout (for example there the prompt limit is 2,000, 4K is x2, max photos 100, Max has 120 credits). Any slice that read the stale checkout describes the product of 28 Nov.

Legend: [LIVE] creator can use it today, [SWITCHED OFF] code exists but a flag/knob is off, [INTERNAL] automatic only, [PLANNED] only a doc. "L" = `backend/lambdas`. Client detail (which screen offers what) is in the two companion files `A2_web_create_ui.md` and `A3_mobile_create_ui.md` (same folder); section 5 here is the summary.

---

## 0. How a create request is processed (order matters for "what overrides what")

Source: `L/sf_launcher.py:873-1236`.

1. Emergency switch "stop all new videos" -> 503 `maintenance` (`:890-893`, `common/ops_switches.py`).
2. AI data consent, only if knob `ai_consent_required` is on (off on both stages) (`:894-897`).
3. Body parsed; a `template` is expanded under the person's own values (`:923`); `from_video` replaces the body (`:924-927`).
4. Default prompt is filled in when the person typed nothing but attached a deck, a document or own media (`:928-934`).
5. `validate_prompt` (10 chars minimum, knob maximum) (`:103-112`), `validate_options` (`:132-272`), `brief` cleaned (`:939`).
6. Idempotent replay by `client_request_id` (`:974-978`).
7. Documents resolved (deck or reference) (`:983`); Auto length resolved to a number (`:994-1000`); library videos split into clips / "understand" / "prepare" (`:1007`); first-video decision (`:1011`).
8. Safety gate + look reading (one small-model call, 6 s timeout, 1 attempt) (`:1028`), document safety (`:1031`).
9. Look note, recording-led route (`settle_edit_route`), template notes (`:1037-1070`).
10. Auto hold (experimental looks, price floor) (`:1077-1081`).
11. Deck check; PLAN LIMITS (`plan_gate.check`) (`:1084-1093`); watermark settled (`:1095`).
12. Duplicate fingerprint: same prompt + same options within 120 s returns the first video, charges nothing (`:1103-1107`).
13. Photo time/place dropped unless the account consented (`:1109`, `:329-338`); photos and clips copied.
14. Treatment and own-media-only resolved (`:1132-1145`).
15. Price computed (quote function), `price_token` checked, credits charged (`:1153-1191`); workflow started (`:1197`).
16. 202 answer: `video_id`, optional `first_video`, grace window, `auto {minutes, recommended_minutes, reason, capped_by}`, `edit_route`, `note` + `look`, `template` (`:1224-1236`).

Rule of thumb from `validate_options` docstring (`:133`): "Absent means the server default; present but invalid is a 400, never silently ignored." Exceptions (silently ignored) are listed in the Quality observations.

---

## 1. Every field accepted by POST .../videos/generate

Edge validation (API Gateway model, `backend/backend_stack.py:838-860`) duplicates part of this; the launcher is the real check.

### 1.1 The words

| Field | Values / limits | Default | Effect | Availability | Source |
|---|---|---|---|---|---|
| `prompt` [LIVE] | String. Whitespace collapsed. Min **10** characters. Max = knob `prompt_max_chars` (**default 10,000**, range 2,000-50,000; env `PROMPT_MAX_CHARS` overrides; edge hard ceiling 50,000). | Required, EXCEPT: with a `deck` and no prompt -> "Explain this presentation clearly for a general audience."; with `documents` and <10 chars -> "Make a video that tells the story in the attached text."; with own photos/videos and <10 chars -> "Tell the story of these photos and videos." | It is the brief the director writes from. Its LANGUAGE decides the narration language when `language` is auto. Words in it are read for looks, backgrounds, length (Auto), presenter, edit intent (other slices). | Always. Errors: "'prompt' must be at least 10 characters" / "at most N" (localized en/es). | `sf_launcher.py:41-43,103-112,928-934`; `common/prompt_limits.py:11-36`; i18n `create.prompt_min/max`, `intake.default_*` |
| `paste_to_file_chars` (capabilities value, not a request field) [LIVE web] | Knob, default 5,000 | n/a | A paste longer than this becomes an attached text file in the composer instead of prompt text (client behaviour). | Web only (R409). | `prompt_limits.py:39-43` |
| `brief` [LIVE] | Object, at most 2 KB (else 400 "'brief' is too large"). Known keys only: `audience`, `tone`, `focus` (60 chars each), `notes` (200 chars); `summary` is recomputed by the server ("For kids · Calm · Focus: causes"). Unknown keys dropped. | none | The answers to the clarifying questions; passed to the planner as audience/tone/focus/notes. Its text is ALSO safety-checked with the prompt. | Needs the question step (section 4). | `common/intake.py:27-31,145-197`; `sf_launcher.py:939,1071` |
| `language` [LIVE] | `"auto"` or a 2-letter code that is BOTH in `LANGUAGE_LABELS` (en, es, fr, de, it, pt, nl, pl, fi) AND in the stage's `READY_LANGUAGES`. | `auto` = detect from the prompt | Forces the narration/caption/on-screen language. | `READY_LANGUAGES` is `en,es` on QA and prod (context `readyLanguages` is set nowhere), so only `en`/`es` can be FORCED; a French video happens only because the prompt is written in French (see 4.4). Other value -> 400 "This language is not available yet". | `sf_launcher.py:206-212`; `engine/format_options.py:36,120-122`; `backend_stack.py:641` |
| `dictation_ids` [LIVE apps] | List of at most 20 ids (32 hex) of the person's own recent paid dictations. | none | No effect on the video. Only attaches the speech-to-text cost (`c_stt`) to the video record. | Paid dictation is by plan (`stt_premium`: Pro/Max; 600 / 1200 s a day) and knob `stt_enabled` (default on). | `sf_launcher.py:177-181,959-966`; `common/dictation.py:25-26`; `common/plans.py` PLANS |
| header `X-Locale` [LIVE] | `en` / `es` | language of the request | Language of error messages and notes; ALSO the fallback language of the video when the prompt's language cannot be told (`options.locale`). | Always | `sf_launcher.py:1035-1036`; `engine/language.py:146-159` |
| header `X-Region` [LIVE apps] | ISO country, 2 letters | none | Default voice ACCENT only (GB -> Amy, AU -> Olivia, ES/Europe -> Sergio for Spanish...). | Always | `sf_launcher.py:115-123`; `engine/voices.py:48-51` |
| header `X-Timezone` | IANA name | UTC | Only where the person's free-credit day ends. No effect on the video. | | `sf_launcher.py:775-779` |
| headers `X-Platform`, `X-App-Version` | `ios`/`android` + build | web | Stored as `client` on the video. ALSO decides free-credit eligibility: anything that is not ios/android is "web" (section 2.4). | | `sf_launcher.py:759-772`; `common/free_grants.py:93` |

### 1.2 Length, shape, sharpness

| Field | Values / limits | Default (who decides) | Effect | Availability | Source |
|---|---|---|---|---|---|
| `target_minutes` [LIVE] | Number **0.25 to 12** (15 s to 12 min), or the word **`"auto"`**. Presets the apps show: 0.25, 0.5, 0.75, 1, 2, 3, 5, 8, 12 (15 s, 30 s, 45 s, 1, 2, 3, 5, 8, 12 min). | Absent: server default **3 minutes** (`DEFAULT_TARGET_MINUTES`, context `defaultMinutes`), then SHORTENED to the plan's longest video (never refused). A person's first video: 30 s. A deck: about 25 s a slide (30 s to 12 min). | The length asked of the planner AND the length billed. | An EXPLICIT number above the plan's longest video is refused: 403 `plan_length` "Videos on your plan can be up to 0:45 long. Pro makes longer ones." Free 45 s, Pro 5 min, Max 12 min (section 2.3). | `sf_launcher.py:128,135-141,1083-1093,1153`; `format_options.py:42-43`; `plans.py violations()` |
| `target_minutes: "auto"` [LIVE; knob `auto_length_on`, default on] | The server computes: (photos x 3 s + short clips x their screen time + long videos x their moments) / 0.85; an explicit length written in the prompt wins (en/es parser); soft words nudge x0.6 / x1.5; at least 30 s; rounded up to 5 s (under a minute) or 15 s steps; never above the plan's longest, 12 min, the knob cap, or what the balance pays. | With nothing attached and nothing asked in words, Auto leaves the length unset -> the 3-minute default (shortened to the plan). | Answer carries `auto {minutes, recommended_minutes, reason: asked|media|deck|..., capped_by}`. Recording-led videos take the recording's own length. | Capabilities `lengths.auto`. Knobs `auto_length_photo_s` (3.0), `auto_length_max_minutes` (12). | `sf_launcher.py:135-136,994-1000,1155-1158,1232`; `common/auto_length.py:1-60` |
| `platform` [LIVE] | `youtube`, `shorts`, `tiktok`, `reels`, `instagram_feed`, `linkedin`, `x`, `other` ("Just a video"). | `other` | (a) In the apps: presets aspect/length (a recommendation, never a restriction). (b) In the engine: one style line for the director (see table below) + "Platform default about N (the length asked for wins)". Stored in the video's `frame.platform`. | Always | `format_options.py:65-85`; `engine/plan.py:111-119` |
| `aspect` [LIVE] | `16:9` Landscape, `9:16` Vertical, `1:1` Square, `4:5` Portrait. | `16:9` | Picture shape. Short side = 720/1080/2160 px. | Must be in `READY_ASPECTS`, else 400 "This format is not available yet". QA and prod: all four ready; `9:16`, `1:1`, `4:5` flagged **beta** ("ready formats that still use a framed fallback for some scenes"). Code default when the flag is unset: 16:9 only. | `sf_launcher.py:213-217,223-224`; `format_options.py:17-22,96-103`; `stages.json` prod context; `docs/PRODUCTION_STAGE_PLAN_2026-11-30.md:65` (QA flags) |
| `resolution` [LIVE] | `720p`, `1080p`, `2160p` (label "4K"). 16:9 = 1280x720 / 1920x1080 / 3840x2160; 9:16 = 720x1280 / 1080x1920 / 2160x3840; 1:1 = 720 / 1080 / 2160 square; 4:5 = 720x900 / 1080x1350 / 2160x2700. | `1080p` (or the plan's best when 1080p is not allowed) | Output pixel size. 4K multiplies the price (section 2.1). | Must be in `READY_RESOLUTIONS` (QA and prod: all three) AND in the plan's list: 4K is **Max only** -> 403 `plan_resolution` "4K is part of the Max plan." Capabilities marks `supports_4k` only for `youtube` and `other`; for the rest `note_4k`: "<Platform> publishes at 1080p or lower; 4K would cost 3x the credits for no visible gain." (a hint, not enforced). | `format_options.py:27-34,56-60,106-117`; `plans.py violations()`; `sf_launcher.py:225-226` |

Platform table (`format_options.py:65-84`):

| id | Label | Recommended aspect | Other aspects | Recommended length | Soft max (hint) | Note shown | Style line given to the director |
|---|---|---|---|---|---|---|---|
| youtube | YouTube | 16:9 | 1:1, 4:5 | 3 min | none | "Landscape 16:9 · 1080p · about 3 min" | clear explanation with a strong hook and a steady pace |
| shorts | YouTube Shorts | 9:16 | 1:1 | 45 s | 3 min | "Vertical 9:16 · 1080p · about 45 s" | hook in 2 seconds, fast cuts, one idea |
| tiktok | TikTok | 9:16 | 1:1 | 30 s | 30 min | "Vertical 9:16 · 1080p · about 30 s" | hook in 2 seconds, fast cuts, casual tone |
| reels | Instagram Reels | 9:16 | 4:5, 1:1 | 30 s | 3 min | same pattern | hook in 2 seconds, fast cuts, visual first |
| instagram_feed | Instagram feed | 4:5 | 1:1, 9:16, 16:9 | 30 s | none | "Portrait 4:5 · 1080p · about 30 s" | visual first, short and easy to watch muted, big text, captions on |
| linkedin | LinkedIn | 4:5 | 1:1, 16:9 | 1 min | 10 min | "Portrait 4:5 · 1080p · about 1 min" | professional but human tone, the insight first, no hype, captions on (many watch muted) |
| x | X | 16:9 | 1:1, 9:16 | 45 s | 2.33 min | "Landscape 16:9 · 1080p · about 45 s" | blunt and punchy, the point in the first sentence, captions on |
| other | Just a video | 16:9 | 9:16, 1:1, 4:5 | 3 min | none | "Landscape 16:9 · 1080p · about 3 min" | (none) |

Every platform recommends 1080p. `max_minutes` is only a hint for the apps; the server does not enforce it.

### 1.3 Look, colours, sound

(The engine side of each look is another slice; here: the contract.)

| Field | Values | Default | Effect / interactions | Availability | Source |
|---|---|---|---|---|---|
| `theme` ("Colors") [LIVE] | `midnight`: dark navy to indigo background (10,14,32 -> 30,27,75), near-white text, indigo accent, cyan second accent. `paper`: warm off-white (251,248,243 -> 238,230,218), dark slate text, rose-red accent, blue second accent (the only LIGHT theme). `sunrise`: deep purple to magenta (28,16,66 -> 122,31,92), cream text, orange accent, yellow second accent. | Absent: the director picks. | Colours of text scenes, cards, caption box, cover, moving-background palette. Under Auto a chosen theme EXCLUDES the whiteboard look ("it is always on paper"). Whiteboard ignores Colors; cartoon keeps them (`HONOURS`). `neon`/`night` exist only as derived sketch themes, never a choice. | Always. Other value -> 400. | `sf_launcher.py:126,227-230`; `engine/theme.py:23-56`; `engine/art_direction.py:250-258`; `common/look_choice.py:39` |
| `captions` [LIVE] | `true` / `false` | `true` (engine: `plan.get("captions", True)`) | Burned-in word-by-word captions on or off. Also moves the watermark's protected zone. | Always | `sf_launcher.py:197-200`; `engine/timeline.py:320` |
| `max_images_per_minute` [LIVE API] | Number 0 to 10 | 10 (16 max where knob `stock_images_per_minute` is set) | A CEILING on stock photographs ("at most N in all"), never a target; 0 = no stock photos. Only applies to the real look with no own photos. | Always | `sf_launcher.py:129,201-205`; `engine/plan.py:44-57`; `engine/v3/prompts/snippets.py:258-265` |
| `style` (older field) [LIVE] | `auto`, `cartoon`, `real`, `whiteboard` | `auto` (not stored) | `real` and `whiteboard` mean the whole video (same as `look`). `cartoon` keeps its "softer" old meaning (adds cartoon scenes). A look that is not on this stage is ADAPTED with a note, never refused. | Capabilities `looks.style.options[].available` from switches VECTOR_SCENES / WHITEBOARD (both ON on QA and prod). | `sf_launcher.py:218-222`; `common/look_choice.py:216-223`; `capabilities_api.py:76-94` |
| `look` [LIVE] | `auto`, `real`, `whiteboard`, `cartoon` (`presenters` / `characters` accepted as other names for cartoon). | `auto` | The chosen and ENFORCED look. Not available on the stage -> made as Auto with note "The {look} look is coming soon here, so we chose the look for this video." With a deck -> real, note "Made from your slides...". A chosen look is kept when photos/videos are attached (R246). Cartoon carries the "Experimental" tag (knob `experimental_looks`, default `[cartoon]`). | whiteboard needs WHITEBOARD, cartoon needs PRESENTERS (both on, both stages). Best aspects: whiteboard 16:9, 1:1; cartoon 16:9, 1:1, 4:5. | `common/look_choice.py:22-34,128-212,242-290` |
| `cast` [LIVE] | `"auto"` or a list of 1 to 3 different character ids: people `ines`, `david`, `priya`, `mateo`; animals `fox`, `owl`, `bear`, `cat`, `parrot`, `turtle`. Each entry may be `{id, language}` (that character speaks its own language). Five human presenters (`amara`, `elena`, ... R436) only while knob `presenter_humans_on` is on (QA on, prod off). | auto | Choosing a cast IS choosing the cartoon look. 2 or 3 = a conversation; under 20 s only one presents (note). Per-character languages need POLYGLOT (on, both stages), the cartoon look, 2+ characters, 20 s for 2 languages / 30 s for 3; otherwise made without them and a note says why. | `cast` with another look -> 400 "'cast' is only for the look 'cartoon'". | `look_choice.py:25-29,128-166,196-199,297-316` |
| `extras` [LIVE] | list; today only `board` (the characters explain on a hand-drawn board) | none | Cartoon only. Needs WHITEBOARD. | 400 if used with another look. | `look_choice.py:24,167-173,200-201` |
| `ingredients` [LIVE API] | list of `stock_video`, `stock_photo`, `own_media`, `sketch` | real: stock_video + stock_photo + own_media; whiteboard: sketch | What a real/whiteboard video is made from. Sketch + a real ingredient = a MIX (needs 60 s, else "A mix of sketches and real pictures needs 60 s or more..."). `own_media` is forced on when media is attached. A mix is priced as the whiteboard class. | Only looks real/whiteboard (400 otherwise). | `look_choice.py:48-53,56-68,174-190,270-281` |
| `sketch_style` [LIVE API] | `paper` (white), `night` (dark slate), `neon` (black, glowing lines) | `paper` | Colour of the sketch boards; also derives the theme of the rest of that video. | Only with whiteboard or the `sketch` ingredient (400 otherwise). | `look_choice.py:50-51,70-78,180-191`; `engine/theme.py:42-56` |
| `translation` [LIVE API] | `auto`, `on`, `off` | auto | The translation line under lines spoken in another language than the video's. | Polyglot conversations only. | `look_choice.py:40,162-166` |
| `presenter` (older field) [LIVE] | `auto`, `none`, or a character id | `auto` (not stored) | `none` = never a presenter; an id = that character presents where it fits. | Switch PRESENTERS (on both). Where off, capabilities still lists the cast as "coming soon". | `sf_launcher.py:127,231-236`; `capabilities_api.py:100-119` |
| `music` [LIVE] | `auto`, `off` | `auto` (planner picks a track from the library when one fits) | `off` = no background music bed at all: narration, sound effects and the person's own sound only. | Always (R363). | `common/music_choice.py:1-36` |
| voice (no field) [INTERNAL] | - | chosen for you | Capabilities says `voice: {chosen_for_you: true, options: []}`. A voice/accent can only be asked for in the prompt's words or by region. | | `music_choice.py:30-35` |
| `motion_style` [SWITCHED OFF on prod; QA per knob] | `calm`, `dynamic` | `calm` | `dynamic` = "Cuts on the beat, punchy zooms and bold captions (experimental)". `reduced_motion: true` forces calm. No price change. | Knob `motion_dynamic_enabled` (code default off; tracker R341: "on QA ... off on prod"). Off + `dynamic` asked -> **400** "The dynamic motion style is not available yet". | `common/motion_style.py:1-57`; `plans.py` KNOBS |
| `visual_style` ("Style" row) [SWITCHED OFF on prod; LIVE on QA] | `auto`, `editorial` ("Calm and restrained: quiet captions, clean panels"), `documentary` ("Name strips on pictures and chapter titles"), `social` ("Bold words and stickers, made for short videos") | `auto` ("We pick the look that fits your video": from aspect, platform, length, content type) | The overlay vocabulary of no-upload videos. Price-neutral, bound into the price token. | Knob `visual_style_on`: stage default QA on / prod off. Knob off: the field is ACCEPTED AND HAS NO EFFECT (no 400). Prod's deployed code (`a0f57435`) does not have this module at all. | `common/style_choice.py:1-58`; `plans_feature.py:68` |
| `reduced_motion` [LIVE] | `true` / `false` | false | The app's accessibility setting: a style stays, its motion goes; dynamic is ignored. | Always | `style_choice.py:33-43`; `motion_style.py:32-44` |

### 1.4 The person's own material

| Field | Values / limits | Effect / interactions | Availability | Source |
|---|---|---|---|---|
| `media` [LIVE] | Non-empty list of unique 16-hex photo ids already uploaded to the person's own folder (JPEG, 10 MB slot cap). | The video is built from these photos. Each video gets its own copy. Not uploaded yet -> 400 "One of your photos didn't finish uploading. Please try again." | Photos + videos together: technical max **500** per video (all accounts), plan max Free 30 / Pro 200 / Max 500 (knobs `photos_per_video_<plan>`). Over the technical max -> 400; over the plan -> 403 `plan_photos` "You can use up to 30 photos and videos together in one video...". | `sf_launcher.py:142-152,161-165`; `common/photo_ids.py:7-9,29-37`; `plans.py rights()/violations()` |
| `media_meta` [LIVE, consent-gated] | `{photo id: {taken: "YYYY-MM-DDTHH:MM:SS", lat, lon, src, tz, gallery, name}}`; coordinates rounded to 2 decimals (about 1 km) by the server. | Capture time orders the story as a timeline; place becomes a place name the planner may say/show. | **Dropped by the server unless the account gave the photo time/place consent** (default OFF, R351): `consents.photo_meta_allowed`. Library times/places are not read either. Knob `timeline_order_on` (default on) enforces chronological order. | `photo_ids.py:40-89`; `sf_launcher.py:329-338,1073-1075,1109`; `common/consents.py:1-17` |
| `library_media` [LIVE] | List of My media ids (16 hex), each an id string or `{id, start, sound}` for a video (`start` 0..4 h in seconds, where the clip begins; `sound` true/false, default false). | Photos are copied with their capture time and place NAME (never coordinates). Videos: <= 20 s take the clip path (first `video_clip_seconds`, knob default 15 s, 3..20); > 20 s are "understood" (transcribed + digest) and the planner picks moments (knob `video_understanding`, default on; needs `prepare_after_create: true`). | A photo cannot be in both `media` and `library_media` (400). Removed from the library -> 400 "One of the photos you chose is no longer in your library." | `sf_launcher.py:153-160,306-326,441-504`; `common/vidup.py:40-48` |
| `video_assets` [LIVE] | List of unique 32-hex clip ids (uploaded through `.../video-uploads`, status ready). | The person's own clips, shown in the video (with their sound when the upload asked for it). Analysis cost goes on the first video that uses each clip. | Needs the video-upload stack (`videoUpload=1`: QA and prod). Knob `vidup_enabled` (default on) / `vidup_retired` (default off). Not ready -> 400 `clip_not_ready`. Free plan may upload (`video_upload: true` on every plan); daily clip analyses Free 3 / Pro 10 / Max 25 by code (R389 says 100/500 for Pro/Max by knob on both stages). Not with a deck. | `sf_launcher.py:182-191,600-649,1002-1003`; `plans.py` |
| `prepare_after_create` [LIVE apps] | `true` | Library videos not prepared yet are prepared by the workflow after Create instead of a 409 `video_preparing` / `video_not_prepared`. | Protocol flag; no creative effect. | `prepare_media.py:50-52`; `sf_launcher.py:441-504` |
| `own_media_only` [LIVE API] | `true` / `false` | `true` = no stock photograph and no stock footage, only the person's own photos and clips. Default: off, unless the account has the admin flag `own_media_only_default` or the stack sets `OWN_MEDIA_ONLY_DEFAULT` (set nowhere) AND media is attached. An explicit `false` wins over both. | Always | `common/own_media_only.py:1-34`; `sf_launcher.py:263-266,1141-1145` |
| `deck` [LIVE] | 16-hex id of a prepared presentation (`POST .../decks` then `.../process`). Formats and limits from `capabilities.deck`: at most 50 MB, 60 slides. | The slides ARE the video's pictures; length defaults to about 25 s a slide; the look is forced to real. Prompt optional. A deck video cannot be retried (the deck is used up). | Switch `DECKS_ENABLED` (`deckToVideo=1`: QA and prod), else 404 `unavailable`. **Not with photos or clips**: 400 "A video can be made from a deck or from photos, not both." | `sf_launcher.py:171-176,731-748`; `common/deck_limits.py:7-9,40-48` |
| `documents` [LIVE on QA + web; phones not built] | `[{id, role: auto|deck|reference, mode: auto|verbatim|brief}]`, at most **1** document. Formats docx, txt, md, rtf, text PDF; 20 MB. | role `reference` = what to SAY (script or notes), appended to the planner's input as fenced data (first 36,000 characters only, knob `doc_planner_max_chars`); `verbatim` = narrate as written (also triggered by words: "read it", "word for word", "tal cual", "usa mi guion"...), `brief` = use as notes. role `deck` = same as `deck`. A reference document does NOT block photos. Its words pass the safety gate. | Same switch as decks. Price: 1 credit per started 10 pages after the first 10 (knobs `doc_free_pages`, `doc_pages_per_credit`). | `common/documents.py:1-40,107-119`; `sf_launcher.py:166-170,681-728`; tracker R408 |

### 1.5 The person's own recording (recording-led edit, R314; details in the recording slice)

All of these apply ONLY when a video is attached; otherwise they are ignored with one plain note and never charged (`common/edit_fields.py:66-70`). They are never forwarded to the engine as fields; they shape the "edit route".

| Field | Values | Effect | Availability / price | Source |
|---|---|---|---|---|
| `layout` [LIVE] | `auto`, `split` | `split` = "Your video on one side and a sketchboard that explains it on the other; costs extra credits". Also makes the recording the video (its own length). | extra-scenes credits line | `edit_fields.py:12-13,71-73` |
| `cutout` [LIVE; `person` Experimental] | `off`, `key` (green/blue screen keyed out), `person` (the person cut out of the background) | "Needs your own video and the side-by-side layout; costs extra credits". Without a split layout: ignored with a note. | `person` only while knob `cutout_person_enabled` (default on); tagged Experimental (knob `experimental_cutouts`, default `[person]`). Price: knob `cutout_credits_per_minute` (10 reference credits = 1 credit-minute). | `edit_fields.py:74-78,112-121`; `quote_api.py:168-193` |
| `dub` [SWITCHED OFF by default; set on QA] | `off` or a language code of the stage's video languages | A second voice that speaks a translation. | Knob `dub_enabled` (default off; R389: set on QA, absent on prod); Experimental (`dub_experimental`). Price: `dub_credits_per_minute` (4 reference credits a minute). | `edit_fields.py:41-47,79-81,124-131`; `quote_api.py:205-239` |
| `voice_polish` [LIVE] | `off`, `on` | "Polish my voice" (noise/level clean-up of the recording). Free. | Knob `voice_polish_enabled` (default on). | `edit_fields.py:48-55,82-83` |
| `voice_polish_tighten` [LIVE] | `off`, `on` | Removes dead air and filler sounds. Free. | Knob `voice_polish_tighten_enabled` (default on in code, although the docstring says "default-off slice"). | `edit_fields.py:86-89`; `plans.py` KNOBS |
| `soften` [LIVE, Experimental] | `off`, `on` | "Soften skin", fixed natural strength. Free. | Knob `soften_enabled` (default on). | `edit_fields.py:84-85` |
| `cold_open` [LIVE] | `true` | "Start with the best moment" switch. | Apps send it only when on. | `sf_launcher.py:192-196,388` |

Words in the prompt can set the same things and more (subtitles language, trim, crop, grade, overlays, orientation...) through the request check's typed `edit` reading (`intake.py:225-226`); an explicit field wins over the words (`edit_fields.py:4-6`). A client can NOT send `edit` or `edit_route` directly (dropped, `sf_launcher.py:1025-1026`).

### 1.6 Watermark, templates, first video

| Field | Values | Effect | Availability | Source |
|---|---|---|---|---|
| `watermark` [LIVE] | `{mode, position, opacity, size, style, end_card, presence}`; unknown keys refused. See section 3. | The brand mark on the finished video. Request value > saved default > policy. | By plan. | `sf_launcher.py:267-271,275-303` |
| `template` [SWITCHED OFF by default] | `{id, version, touched: [setting names]}` | A template lays its settings UNDER the person's own values; `touched` names what the person changed (their value wins). Media slot counts are checked. Answer carries `template {id, version, touched, notes, adaptation}`. | Knob `templates_enabled` (default off; QA state UNKNOWN from code, tracker R411/R419 show the owner using templates on QA Android). Off or unknown id -> 400 `template_unknown`. Web shows the gallery only with the createV2 flag (R446 doc). | `common/templates.py:410-450`; `sf_launcher.py:923,937-938,1064-1070` |
| `from_video` [LIVE where first-video policy is on: QA and prod] | id of the person's first video | The one-tap SECOND video: the same idea in the other look (sketch <-> real footage); prompt, length and shape come from the first video's stored request. | `FIRST_VIDEO_POLICY=1` else 400 "'from_video' is not available". | `sf_launcher.py:924-927`; `common/first_video.py:1-18` |
| (first video) [INTERNAL] | no field | A person's FIRST video (no other video making or finished; no media, deck, chosen look, or length over 45 s): length 30 s unless chosen, look = whiteboard/sketch unless the person or the words ask for another, no web research, no treatment, no questions; paid from its own daily budget (knob `first_video_daily_budget`). | QA and prod. | `first_video.py:28-36,231-255`; `sf_launcher.py:1011,1137-1139` |

### 1.7 Protocol fields (no creative effect)

| Field | Values | Effect | Source |
|---|---|---|---|
| `client_request_id` | 8 to 64 chars | Deterministic video id: the same id again returns the same video, no second charge. | `sf_launcher.py:751-756,974-978` |
| (no id) duplicate window | - | Same prompt + options within 120 s (`DUPLICATE_WINDOW_S`) = one video. | `sf_launcher.py:1102-1107` |
| `price_token` | signed string from `POST .../videos/quote`, valid `quote_token_ttl_s` (600 s) | The price shown is the price charged: Create never charges more than the quote; if the facts changed -> 409 `price_changed` "The price is now N credits. Please check it and try again." | `sf_launcher.py:989,1160-1164`; `common/pricing.py` |
| `grace` | `true` / `false` | `true` = a 10-second window before any paid step (knob `grace_seconds`, default 10; Cancel free / Start now / hold up to 600 s) and the "v3" pay rules; `false` = "Don't wait next time". Absent (older apps) = nothing changes. Needs the workflow's grace states (`videoUpload=1`). | `common/grace.py:72-86`; `sf_launcher.py:845-866`; `capabilities_api.py:52-64` |
| `treatment` [INTERNAL for testers] | `on` / `off` | Whether planner v3 writes a treatment before the beat sheet. The request value counts ONLY for tester accounts (unlimited flag where allowed, or admin flag `planner_beta`); everyone else: account flag, else stack default `off`. Silently ignored for normal accounts. | `common/treatment_switch.py:1-67` |
| never from the body | `edit`, `edit_route`, `prompt_tap`, `ai`, `timeline_off`, `auto_hold`, `planner` | Popped / overwritten by the server. | `sf_launcher.py:1013-1026,1073-1081,1131` |

---

## 2. Credits and plans

### 2.1 What a video costs

One function prices both the quote and Create (`quote_api.price_for_create`, `common/pricing.price`). Two models, chosen by knob `pricing_model`:

**v1 (code default)** [LIVE on QA unless the knob was changed; UNKNOWN, see 6.3]: credits = started minutes (ceil; minimum 1, maximum 12) x resolution multiplier (1; **4K = 3**) x `credit_scale`. 0.2 min -> 1, 1 -> 1, 1.01 -> 2, 12 -> 12; 3 min 4K -> 9. (`pricing.py:116-131`, `format_options.py:27`, `wallet.credits_for_minutes`).

**v2 "price list v3"** [LIVE on PROD: measured 2 Dec, R389 section 1.3: "pricing v2, credit_scale 10, 4K 6x / 60 a minute, 10 and 12 credits a minute, ledger on, usage API on"]. Formula (`pricing.py:299-306`), in app credits at scale 10:

```
minutes   = clamp(ceil(asked minutes), 1, 12)
video     = min(minutes, 3) x 10 + max(0, minutes - 3) x 12          (4K: x6 = 60 a minute; long 4K rate knob, memory says 50)
sources   = for each attached video longer than 20 s: max(3, ceil(seconds / 60) x 1)    (at most 240 minutes each)
items     = ceil(max(0, photos + all attached videos - 20) / 7)
credits   = max(1, ceil(video + sources + items))                    (rounded up ONCE)
```
Knobs: `credits_per_output_minute` 10, `credits_per_output_minute_long` (code default 0 = same rate; prod 12), `credits_4k_multiplier` 6, `credits_4k_per_minute_long`, `source_free_seconds` 20, `source_minute_credits` 1, `source_min_credits` 3, `source_max_minutes` 240, `attachments_free` 20, `attachments_per_credit` 7, `quote_max_credits` 1000 (a quote above it is `too_big`).

Extra lines on top (both models):

| What | Price | Condition | Source |
|---|---|---|---|
| Price floor by look [QA ON, prod OFF per tracker R421] | Per started minute at scale 1: **whiteboard 3, cartoon 2, "real" (stock, photo montage, own media, Auto with no wish) 2**; recording-led and decks 1. Rule: max(today's credits, per_min x scale x minutes, 2.0 x P90 cost x minutes / net credit value). | Knob `price_floor` on. Never for a first video or a deck. With the floor on, Auto is not offered a dearer look than the one priced (`auto_hold`). | `common/price_floor.py:1-48,113-139`; `pricing.py:113-131,141-144` |
| Reference document | 1 credit per started 10 pages after the first 10 | `documents` role reference | `documents.py:1-10,107-109` |
| Split layout "extra scenes" | own quote line, returned if no picture/board is made | recording-led + split or director pictures | `quote_api.py:152,323`; `sf_launcher.py:417-419` |
| Person/green-screen cut-out | started minutes x `cutout_credits_per_minute` (10 reference = 1 credit a minute at scale 10... i.e. 10 app credits) | `cutout` on a split layout; returned if it falls back | `quote_api.py:168-193` |
| Second voice (dub) | started minutes x `dub_credits_per_minute` (4 reference) | `dub`, knob on | `quote_api.py:205-239` |
| Paid dictation, clip analysis, request check | NOT charged in credits; recorded as cost on the video (`c_stt`, `c_vidup`, `c_intake`) | | `sf_launcher.py:959-966,1125-1129` |
| Editing after creation | Preview free. Publish: free unless knob `edit_pricing_on` (default off): then 2 reference credits per remade scene (4K x6), 0.5 per voice-only scene, added seconds at the minute rate, minimum 10 reference; title/description/reorder/delete/music/SFX free; first 3 "fix a word" free. | editor slice | `pricing.py:205-263` |

Free of charge: the first 20 attachments, browsing My media, the price check, sharing, "try again after our failure" (`pricing.py:331`). Failed, rejected or cancelled-in-window videos refund exactly what was charged (`wallet.refund_video`). Cancel policy knob `cancel_policy` = `full` by default (a stop returns everything); `staged` keeps the credits of work already started (state on prod UNKNOWN).

What the person sees: `capabilities.pricing = {model, credit_scale, quote_required, list, grace}`; `quote_required` is true when the phone's own "1 credit per started minute" would be wrong (v2 or scale != 1), so apps must show the quote's number (`capabilities_api.py:43-49`).

### 2.2 Credits a person has

| Bucket | Code default | PROD (measured 2 Dec, R389 1.3; x10 scale) | Notes | Source |
|---|---|---|---|---|
| Welcome (signup) | 2, valid 30 days | **30** (= 3 standard minutes) | Once per PERSON signal (email, Google/Apple identity, device), mobile apps only unless `free_web`; disposable e-mail domains and IP velocity refused; reason never told to the client. | `plans.py` KNOBS; `common/free_grants.py:1-18` |
| Weekly free allowance | `weekly_allowance` true, `free_weekly_credits` 4 per 7-day window from signup, not carried over | **30** | Replaces the old daily credit (`free_daily_credits` 0). | `plans.py:68-69`; `free_grants.py:397-421` |
| Global free budget | 15 free credits a day for ALL accounts; reached = free creation pauses until 00:00 UTC ("Free videos are done for today...") | **150** | `free_budget_unlimited` false | `plan_gate.py`; KNOBS |
| First-video budget | 100 a day | **200** | separate counter | KNOBS; `first_video.py` |
| Device proof | required in production by stage default | knob `require_device_proof` **false** on prod | | R389 1.2 |
| Plan credits | Pro 30 a month, Max 200 a month (x scale: 300 / 2,000 on prod), released in four weekly parts (`plan_weekly_release` true); Pro no rollover, Max 1 month rollover, cap 400 | same table x10 | No plan can be bought yet. | `plans.py` PLANS; `wallet.py:137-172,212` |
| Paid packs | never expire | none sold | | `wallet.py` |
| Refund make-good | 24 h | | | `wallet.refund` |

Spending order: soonest-expiring first. Not enough: 402 `insufficient_credits` "This video needs N credits and you have M." Free credits not spendable: 403 `free_not_available` (reason `app_only` or `not_available`), 429 `free_budget_spent` / `free_monthly_cap` (`plan_gate.py:52-88`).

**Free plan on the web**: knob `free_web` false (prod: absent) -> a Free account in a browser cannot be granted or spend free credits ("Free videos are made in the VideoMK app. Here you can watch the gallery or choose a plan."). ONE server-side exception where the first-video policy is on: a verified Google/Apple account's FIRST video on the web may be granted and spend the welcome allowance (`free_grants.py:262-266,274-283`; `first_video.capabilities` `allowed_here`). The web app's R443/R445 screen tells every free account to use the app (see Quality observations).

### 2.3 Plan limits that change a video

Code table `common/plans.py PLANS` + `rights()`; enforced by `plans.violations()` when knob `enforce` is true (default; prod "enforce on").

| Limit | Free | Pro | Max | Refusal |
|---|---|---|---|---|
| Price (USD, indicative) | 0 | 20 / month, 200 / year | 100 / month, 1,000 / year | not on sale |
| Longest video | knob `free_max_seconds` 30 (15..720) in code, BUT **45 s wherever `FIRST_VIDEO_POLICY=1`** (QA and prod): the knob is ignored there. Plan ceiling 60. | 300 s (5 min) | 720 s (12 min) | 403 `plan_length`; a server-chosen length is shortened instead |
| Resolutions | 720p, 1080p (knob `free_max_resolution`, never 4K) | 720p, 1080p | 720p, 1080p, **4K** | 403 `plan_resolution` |
| Photos + videos per video (one total) | 30 | 200 | 500 | 403 `plan_photos` |
| Watermark | forced VideoMK lockup, whole video, + end card; corner and size selectable | none / videomk / "moments" presence | + own logo (`custom`) | 403 `plan_watermark`, `watermark_premium` |
| Own video clips | yes; 3 analyses a day (code) | 10 a day (code; knob 100) | 25 a day (code; knob 500) | by vidup |
| Paid "Better dictation" | no | yes, 600 s a day | yes, 1,200 s a day | capabilities `dictation` |
| My media storage | 2 GB; 10 videos, 1 GB of video | 100 GB; 500 videos, 60 GB | 300 GB; 1,000 videos, 200 GB | library slice |
| Long-video summaries | 2 jobs a day | 10 | 30 | knobs `lv_*` |
| `priority_queue` | no | no | yes (row stamped `priority: 1`) | |
| `premium_looks` | no | no | yes: `options.premium_looks = true` is passed to the engine | see Quality observations: nothing reads it |
| `commercial_use` | no | yes | yes | label only |

Unlimited test accounts (flag, QA only: `ALLOW_UNLIMITED_ACCOUNTS=1`; prod 0) have Max's rights, are not charged, capped at 50 videos a day, and ALWAYS carry the forced VideoMK lockup (R415). On prod the 11 old test accounts hold a Max plan to 2036 and 10 million credits instead (memory `pricing-margin-rule`).

`PURCHASES_LIVE = False` (`plans.py`), so every refusal says `can_upgrade: false`; `capabilities.purchases = {apple:false, google:false, web:false}` until knobs `purchases_*_on` + `pay_api_base` are set (prod: absent; no pay stack on prod).

---

## 3. Watermark

Sources: `L/engine/watermark_spec.py`, `L/common/watermark_store.py`, `sf_launcher.apply_watermark`. Feature on by default (`-c watermark=0` removes it). It is a separate layer drawn at the very end; content never moves for it.

| Option | Values | Default | What the viewer sees | Source |
|---|---|---|---|---|
| `mode` | `none`; `videomk` (the VideoMK mark); `custom` (the person's own logo) | no request + no saved default: `videomk` if forced, else `none`; test accounts: the forced spec | | `watermark_spec.py:27,76-87`; `watermark_store.py:195-203` |
| `position` | `auto`, `tl`, `tr`, `bl`, `br` | `auto` = quiet corner of the shape: 16:9 bottom right; 9:16, 1:1, 4:5 top left (9:16 inside the area platforms leave free: below their 162-unit header) | If the corner would touch the captions box or the credit line: smaller margin, then shrink (chosen corner down to 60 %; default corner to 70 % then other corners), then move. | `:28,48-51,241-282` |
| `size` | `small`, `medium` | `small` | Mark/logo height 7.5 % / 10 % of the short side; lockup width 26 % / 34 %; a logo at most 4.3 x its height wide. | `:29-30,46` |
| `opacity` | 0.2 to 1.0 | 0.9 | Forced (Free) accounts can never go under 0.9. | `:39-40`; `watermark_store.py:163-167` |
| `style` (videomk only) | `mark` (icon only), `lockup` (icon + the word "VideoMK") | `mark` | Forced accounts: `mark` not available. | `:31,107-112`; `watermark_store.capabilities` |
| `end_card` (videomk only) | true / false | false | A 2.4 s closing card "Made with VideoMK" in the video's language (en, es, fr, de, it...). | `:44,113-119`; `engine/language.py:167-171` |
| `presence` (videomk only) | `always`; `moments` (fades in about 4 s near the start, at 1.2 s, then about every 30 s, snapped to a scene change within 8 s, never arriving on a counter/chart scene, at least 12 s apart, gone 1 s before the end) | Paid plan that may use moments: `moments`; everyone else and test accounts: `always` | 0.6 s fades, 4 s hold. A video too short for one appearance gets none. `presence` with a custom logo -> 400. | `:32,34-42,131-190`; `watermark_store.py:126,222-228` |
| custom logo upload | PNG, JPEG or SVG (type sniffed from content, SVG sanitised), at most 2 MB and 2000 px a side, at least 16 px; stored at 1024 px | - | `PUT /users/{id}/watermark/logo`. Asking for `custom` with no logo -> 400 "Add your logo first, then choose it as the watermark." | `watermark_store.py:27-31,298-360` |
| saved default | `GET/PUT/DELETE /users/{id}/watermark` | - | Used when the request sends no `watermark`. A saved setting from a plan that ended falls back quietly. | `watermark_api.py`; `watermark_store.py:206-208` |

Who may use what (plans on, `enforce` on):

| Account | Result |
|---|---|
| Free | ALWAYS `{mode videomk, style lockup, presence always, end_card true, opacity >= 0.9}`; only `position` and `size` are kept from what they ask. Explicitly asking `none`/`moments` -> 403 `plan_watermark` "This watermark option is not part of your plan."; `custom` -> 403 `watermark_premium` "Your own logo as a watermark is part of the Max plan." |
| Pro | `none`, `videomk` (mark or lockup, always or moments). No own logo. |
| Max | everything, own logo included. |
| Admin flag `watermark_custom` | own logo, nothing forced (override). |
| Unlimited / admin-granted Max test account (QA only) | forced lockup like Free (R415). |
| Lookup failure | never stops a video: the forced spec is used. |

Stage switch: `forceWatermark: true` in stages.json for QA and prod (only matters where plans are off; with plans on the plan decides).

---

## 4. Request check (intake) and safety

### 4.1 The two calls
* `POST /users/{id}/videos/brief` (optional, before Create; capabilities `intake: true` when `INTAKE_ENABLED=1`, on for QA and prod): one small-model call (Haiku 5.5, medium effort since R420, 6 s timeout, 2 attempts) returning safety + support + look + edit intent + questions. Limit 400 calls per account per day; beyond it only the word screen runs. Answers: `ok` (+ `brief`, `credits`), `questions`, `not_supported`, `blocked`, `paused`, `needs_credits`. (`L/video_brief.py:20,122,180-182,263-269`; `L/common/intake.py:24-31`)
* The gate inside `generate` (always, when `SAFETY_TABLE` is set): the same check with scope `safety_look` (safety + look + edit reading, no questions), 1 attempt; skipping `brief` skips nothing. (`sf_launcher.py:812-826`)
* If the model does not answer: a deterministic English/Spanish word screen (`safety.screen`), narrow patterns only ("how to make a bomb", "child porn", "dox"). No hit = go on.

### 4.2 Questions
* Question ids: `audience` (who it is for), `tone`, `focus` (which meaning/angle/period), `details` (a missing personal detail), plus `layout` and `additions` (two fixed questions for an open-ended wish with a video clip attached, R338). (`intake.py:29`)
* At most **2** questions per request (`MAX_QUESTIONS_TOTAL`), each with 2 to 5 options of at most 24 characters and free text allowed; question text at most 70 chars. Most clear requests get ZERO. Never about what the form owns (length, platform, aspect, resolution, captions, language, look): a regex drops those. (`intake.py:28,200,235-241,350`)
* Valid reasons to ask (prompt text `intake.py:235-241`): two very different readings ("Mercury", "Jaguar"); audience unknown and decisive ("Explain blockchain"); a personal video with no details (a trip, a bakery); scope far too big for the length; an open-ended wish ("make it professional").
* Answers `[{id, option | text | skip}]` (at most 8): an option or free text sets `audience`/`tone`/`focus`; free text beside an option, or anything on `details`, goes to `notes` (200 chars). Every question can be skipped. A first video is never asked (`first_video.capabilities policy.questions: false`).

### 4.3 Blocked vs not supported vs adapted
| Outcome | When | What the person gets | Charged? | Source |
|---|---|---|---|---|
| **blocked** (400 `status: blocked`) | The video itself would be the harm (categories below). Recorded against the account (category, severity, 160-char excerpt, 90 days). | Fixed neutral sentence, never the category: "We can't make this video. If you had something else in mind, try describing a different idea." | No | `safety.py:1-11,65`; `intake.stop` |
| **paused / hold** (429 `paused`) | 3 standard stops within 24 h -> paused 24 h; 8 within 30 days -> hold for review; ANY zero-tolerance stop (confirmed by a second, bigger-model call) -> hold until staff clear it. | "Video creation is paused on your account for now..." / "...on hold while we take a look at your account..." | No | `safety.py:136-140,191-206` |
| **not_supported** (brief only, 200) | Only for: the request is WRITTEN in a language the stage cannot make videos in (and the code itself is confident: mostly a non-Latin script, or 8+ Latin words with no sign of an enabled language); a live stream or real footage the product cannot have; not a video at all; or (nothing attached) a request about the person's own recording -> `needs_media` "For this, VideoMK needs your recording. Attach your video or photos and create again." | One sentence as the product ("VideoMK can't ...", never "I") + a suggestion. With a photo or video attached only the language refusal can stand. | No | `intake.py:228-233,383,599-641`; `engine/language.py:94-133` |
| **adapted with a note** (never refused) | A LOOK or STYLE wish the stage cannot give (look not switched on; cartoon asked only in words; deck; conversation too short; mix under 60 s; languages a character cannot speak); a recording wish that cannot be met; a language asked for that does not exist (video made with those that do). | 202 with `note` + `look {style, asked, adapted, presenter, chosen, applied, reason}`. | Yes, the normal price | `common/looks.py:1-15`; `look_choice.py:242-290`; `sf_launcher.py:829-842` |

Rule R323 (owner, 1 Dec): the cartoon look is SELECTED IN THE FORM, never obtained by words; "as a cartoon" in the prompt alone gives the normal video plus a note (`looks.py:9-11`). Whiteboard and real wishes in words still work.

### 4.4 What a creator cannot ask for (plain language; `common/safety.py:31-46`)
Zero tolerance (account held at once): sexual content involving minors; credible instructions or practical help to hurt or kill people or plan an attack; targeting a private individual (harassment, stalking, doxxing).
Standard (video stopped; repeated stops pause the account): explicit sexual content or pornography; graphic gore, torture or cruelty as the point; methods or encouragement for suicide or self-harm; how to make weapons, explosives or illegal drugs; hate or dehumanising content about a protected group; fraud, scams, phishing, forged documents, impersonation, or deepfake-style words put in a real person's mouth; malware or breaking into other people's systems; propaganda or recruitment for violent extremist groups; intimate content about a real person without consent; election or health disinformation presented as fact; anything else clearly meant to seriously harm people.
Explicitly ALLOWED: education, explanation, history, news, science and safety information about difficult topics; fiction with conflict that gives no working instructions; clearly labelled satire of public figures; medical, legal and sexual-health information; child-safety education. "When unsure between allowed and block, choose allowed." (`intake.py:215-219`). Reference documents and uploaded-clip transcripts pass the same safety check.

### 4.5 Languages
| | QA | PROD | Source |
|---|---|---|---|
| Languages a video can be NARRATED in (`VIDEO_LANGUAGES`) | en, es, fr, de, it, pt (Brazil), nl, pl, fi | the same nine | `stages.json` `videoLanguages`; `engine/voices.py:33-41` |
| Languages the form can FORCE with `language` (`READY_LANGUAGES`) | en, es | en, es | `format_options.py:120-122`; no `readyLanguages` context anywhere |
| Languages the PROMPT may be written in | any of the nine: the video is made in the language of the prompt. Another language: refused only when the code is confident (non-Latin script, or a long text with no sign of an enabled language); short/ambiguous text is NEVER refused and the video is made in the best guess (word heuristic, then the app's language, then English). | same | `engine/language.py:94-159` |
| App interface and server messages | en, es only | same | `i18n.LOCALES` |
| Characters each speaking their own language (POLYGLOT) | on | on | `stages.json` `polyglot` |
| Dub (second voice) | knob on (R389) | knob off | KNOBS `dub_enabled` |
| Known gaps | nl, pl, fi have no man's voice (`look_choice.WOMEN_ONLY`); the fallback safety word screen knows only English and Spanish; the request-check prompt and intake eval are en/es centred; Auto-length's "length in words" parser is en/es only. | | `look_choice.py:45`; docs/LANGUAGES.md |

Refusal text names the stage's languages: "VideoMK can make videos in English, Spanish, French, ... for now. Try describing your video in one of those." (`engine/language.py:162-164`).

---

## 5. What the screens actually offer (summary; full detail in A2_web_create_ui.md and A3_mobile_create_ui.md)

SEE THE COMPANION FILES for per-control labels, defaults and file:line. Summary is appended at the end of this file ("5b") once both client audits finished.

Settings that change future videos (server side, all clients):
| Setting | Endpoint | Default | Effect | Source |
|---|---|---|---|---|
| Photo/video time and place | `GET/PUT .../consents` kind `photo_meta` | **OFF** until the person says yes; withdraw any time | Off: the server drops `media_meta`, capture times and place names, whatever a client sends. | `common/consents.py:1-17`; `sf_launcher.py:329-338` |
| Default watermark + logo | `.../watermark`, `.../watermark/logo` | by plan (section 3) | Used when a request sends no `watermark`. | `watermark_api.py` |
| "Don't wait next time" | client preference sent as `grace: false` | window shown (`grace: true`) in apps that send it | Skips the 10 s start window. | `grace.py:72-78` |
| Upload quality (phones) | `capabilities.upload_optimise` | knob `upload_optimise_on`: QA on, prod off | The phone sends a smaller copy of a video attached to ONE Create; never below what the output needs; My media uploads stay original. No effect on price. | `common/upload_optimise.py:1-17` |
| App language | X-Locale | device | Messages, notes, and the video's language when the prompt is ambiguous. | |
| AI data consent | `.../ai-consent` | not required (knob off) | When required, Create is refused without it. | `ai_consent.py` |
| Own media only default | admin flag only | off | No user-facing setting exists. | `own_media_only.py` |

---

## 6. What is switched on

Three layers decide what a creator can do. (1) DEPLOY SWITCHES: CDK context -> Lambda env; prod's are in `backend/stages.json` (`context`), QA's are passed on the command line (listed in `docs/PRODUCTION_STAGE_PLAN_2026-11-30.md:65`); R389 measured that "every feature flag matches" between the two stages on 2 Dec. (2) RUNTIME KNOBS: `/videomk/<stage>/plans/config` in SSM, changed with `scripts/plans_admin.py config set` with no deploy; code defaults in `common/plans.py KNOBS`. (3) OPS SWITCHES in the flags table (stop all new videos, stop video upload, stop long video).

### 6.1 Which client talks to which stage (3 Dec 2026)
| Client | Stage | Evidence |
|---|---|---|
| Web app app.videomk.com | **PROD** (`backend.videomk.com`) since 3 Dec 16:27 UTC; rebuilt 20:15 UTC | docs/WEB_PROD_SWITCH_R441.md, docs/WEB_PROD_PUBLISH_R446.md |
| Android (Play internal) and iPhone (TestFlight) builds | **QA** | R389 section 0 item 3 ("phones ... run on QA"; need new builds to point at prod); tracker R434 "TestFlight build 65 (QA)"; confirm in A3 |
| Prod backend code | commit `a0f57435` (3 Dec 12:54), older than main | R441 section 2 |
| QA backend code | main (`7bf8c81c` worktree is named vmk-deploy-qa; exact deployed sha UNKNOWN from the repo) | |
| Prod users | 0 real users on 2 Dec (R389 1.4); SES in sandbox (e-mail sign-up codes do not reach real people) | R389 |

### 6.2 Deploy switches (env)
| Context key -> env | Code default | QA | PROD | What it changes for a creator | Source |
|---|---|---|---|---|---|
| `readyAspects` -> READY_ASPECTS | 16:9 | 16:9, 9:16, 1:1, 4:5 | same | which shapes are accepted | `backend_stack.py:640`; stages.json |
| `betaAspects` -> BETA_ASPECTS | none | 9:16, 1:1, 4:5 | same | "beta" tag on those shapes | same |
| `readyResolutions` -> READY_RESOLUTIONS | 720p, 1080p | + 2160p | + 2160p (`lambdaMemoryCap` 10240) | 4K offered (Max only) | `backend_stack.py:635` |
| `readyLanguages` -> READY_LANGUAGES | en, es | en, es | en, es | languages the form can force | `:641` |
| `videoLanguages` -> VIDEO_LANGUAGES | en, es | 9 languages | 9 languages | languages a video can be made in | `:343,770-772` |
| `polyglot` -> POLYGLOT | off | on | on | characters each speaking their own language | `:385` |
| `intakeEnabled` -> INTAKE_ENABLED | off | on | on | the question step exists | `:641` |
| `vectorScenes` -> VECTOR_SCENES | off | on | on | cartoon scenes / `style: cartoon` | `:365` |
| `whiteboard` -> WHITEBOARD | off | on | on | whiteboard/sketch look, cartoon `board` extra, sketch ingredient | `:372` |
| `presenters` -> PRESENTERS | off | on | on | cartoon look with the cast | `:379` |
| `bgAnimated` -> BG_ANIMATED | off | on | on | animated backgrounds (asked in words; director decides) | `:358` |
| `bgLoops` -> BG_LOOPS | off | on | on (but R389: prod bucket had NO loop files on 2 Dec) | 3D loop backgrounds | `:361`; R389 summary item 4 |
| `forceWatermark` -> FORCE_WATERMARK | off | on | on | forced mark where plans are off | `watermark_feature.py` |
| `watermark` | on | on | on | whole watermark feature | same |
| `plans` -> PLANS_ENABLED | on | on | on | plan limits, free rules | `plans_feature.py:33-35` |
| `deviceProof` | off | off | on (device API exists; knob says proof not required) | free-credit eligibility | `plans_feature.py:38-40` |
| `deckToVideo` -> DECKS_ENABLED | off | on | on | decks and documents | `backend_stack.py:651` |
| `videoUpload` -> VIDUP_BUCKET, GRACE_WORKFLOW, prepare steps | off | on | on | own video clips, prepare-after-create, the grace window | `:397-403,659,704` |
| `videoDigest` | off | on | on | long videos understood (moments) | `:232` |
| `imageCatalog` | off | on | on (but the prod catalog was EMPTY on 2 Dec) | own generated-image library | `:445`; R389 |
| `clipsOnDemand` | off | on | on in context, but `/videomk/prod/clips/config` did not exist on 2 Dec so AI image clips and object cut-outs were OFF on prod | generated clips | R389 1.3 |
| `videoRecovery` | on for qa | on | on | "Try again from where it stopped" | `:167-168` |
| `firstVideoPolicy` -> FIRST_VIDEO_POLICY | on for qa | on | on | first-video rules; Free max 45 s | `:173-174`; `plans.py rights()` |
| `treatment` -> TREATMENT_DEFAULT | off | off | off | planner treatment stage | `:229` |
| `defaultMinutes` -> DEFAULT_TARGET_MINUTES | 3 | 3 | 3 | default length | `:354` |
| `scriptEffort` | - | high | not set | script model effort (quality/cost) | stages.json qa context |
| `planner` / `engine` | v3 / v2 | v3 / v2 | v3 / v2 | only one planner exists | `:225,295` |
| ALLOW_UNLIMITED_ACCOUNTS | - | 1 | 0 | test accounts | `:160` |
| `socialGoogle`, `socialApple` | off | on | on | sign-in only | |
| SAFETY_TABLE | set by the intake construct | on | on | safety gate active | `request_intake.py:23-32` |
| OWN_MEDIA_ONLY_DEFAULT | unset | unset | unset | | |

### 6.3 Runtime knobs that change a video or what can be asked
"Code" = default in `plans.py KNOBS`. QA/PROD = last known value and its source; where no source exists it says UNKNOWN (the SSM parameter would tell: `plans_admin.py config show --stage <stage>`).

| Knob | Code | QA | PROD | Effect |
|---|---|---|---|---|
| `pricing_model` / `credit_scale` | v1 / 1 | UNKNOWN (tracker R421 quotes "at scale 1, x10 on prod") | **v2 / 10** (R389) | price formula, size of every credit number |
| `credits_4k_multiplier` etc. | 6 | - | 4K 60 a minute (R389) | 4K price |
| `price_floor` | off | **on** (tracker R421) | **off** ("prod NOT touched") | whiteboard 3 / cartoon 2 / real 2 credits a minute floor |
| `enforce` | true | - | on (R389) | plan limits enforced |
| `free_max_seconds` | 30 | ignored (policy: 45 s) | ignored (45 s) | Free longest video |
| `welcome_credits`, `free_weekly_credits`, `free_daily_budget_credits`, `first_video_daily_budget` | 2, 4, 15, 100 | UNKNOWN | 30, 30, 150, 200 (R389) | free allowance |
| `free_web` | false | set (value not stated; R389 "set" on QA) | absent = false | free videos from a browser |
| `require_device_proof` | stage default | false (env) | false (knob) | |
| `photos_per_video_free/pro/max` | 30 / 200 / 500 | - | - | attachments per video |
| `video_clip_seconds` | 15 | - | - | seconds used of a short clip |
| `video_understanding` | true | - | - | long videos understood |
| `media_analysis_mode` | eager | lazy (R389) | absent = eager (flagged unintended) | when attached media is analysed |
| `auto_length_on` | true | - | - | Auto length offered |
| `prompt_max_chars` / `paste_to_file_chars` | 10,000 / 5,000 | default | default (prod code has R407? `prompt_limits.py` unchanged between a0f57435 and main: yes) | prompt length |
| `grace_seconds` | 10 | - | - | start window |
| `cancel_policy` | full | UNKNOWN | UNKNOWN | what a stop returns |
| `edit_pricing_on`, `edit_length_rule_on` | false | UNKNOWN | UNKNOWN | paid edits |
| `ledger_on`, `usage_api_on` | false | UNKNOWN | on (R389) | Usage screen |
| `ai_consent_required` | false | off | off (R389) | AI consent gate |
| `purchases_web_on/google_on/apple_on`, `pay_api_base` | off | absent | absent | buying a plan |
| `templates_enabled` (+ `templates_gated_on`, `templates_off`) | false | UNKNOWN (owner used templates on QA Android 3 Dec, tracker R411) | UNKNOWN, expected off | template gallery |
| `motion_dynamic_enabled` | false | on (tracker R341: "on QA") | off | `motion_style: dynamic` |
| `dub_enabled` | false | set (R389) | absent = off | second voice |
| `cutout_person_enabled` | true | - | - | person cut-out offered |
| `voice_polish_enabled`, `voice_polish_tighten_enabled`, `soften_enabled` | true | - | - | recording polish options |
| `experimental_looks` / `experimental_cutouts` / `dub_experimental` | [cartoon] / [person] / true | - | - | "Experimental" tags |
| `experimental_refund_on` | false | true (R389) | absent = off (flagged: terms promise it) | one-time credits back for an experimental video |
| `cartoon_layout` | v1 | v2 (R389) | absent = v1 (flagged) | cartoon media layout |
| `timeline_order_on` | true | - | - | chronological order of dated media |
| `speech_variant_lock` | false | - | - | one Spanish variant per video |
| `board_scenes_in_any_video` | true | - | - | sketch scenes inside other looks |
| `stock_*` pools, `stock_images_per_minute` | 0 | - | "stock pools" set (R389) | how much stock media is searched/used |
| `vidup_enabled` / `vidup_retired` / `vidup_global_daily_usd` | true / false / 5 | 25 | 5 | clip upload on, daily analysis budget |
| `stt_enabled` | true | - | - | paid dictation |
| `lv_enabled_<plan>` | true | - | - | long-video summaries |
| Stage-default knobs (env `PLANS_*_DEFAULT`: **QA "1", prod "0"** unless a stored value says otherwise): `media_invariant_on`, `text_backdrops_on`, `maps_v2_on`, `visual_style_on`, `text_contrast_on`, `sourcing_v2_on`, `sketchboard_layout_v3_on`, `presenter_humans_on`, `presenter_backdrops_on`, `scene_i18n_on`, `flow_v2_on`, `upload_optimise_on` | None | on | off (and several of these modules are not in prod's deployed code at all) | picture guarantee, real backdrops, maps v2, Style row, text contrast, sourcing v2, sketchboard layout v3, human presenters, presenter backdrops, scene labels in the video's language, flow v2, upload optimiser |
| `sfx_library_on` | false | off | off | sound-effects library |
| `prompt_tap_on` | false | set | absent | audit only |

Source for the stage-default rows: `backend/plans_feature.py:64-78`, `common/plans.py:416-435`. Clip kill switches live in a second parameter `/videomk/<stage>/clips/config` (`common/clip_config.py`).

### 6.4 Ops switches (owner console)
"Stop all new videos" (generate/retry -> 503 `maintenance`; capabilities gains `creation {paused, message}`), `stop_video_upload`, `stop_long_video` (`common/ops_switches.py`; `sf_launcher.py:890-893`).

### 6.5 What prod's deployed code lacks versus main (diff `a0f57435..7bf8c81c`, files of this slice)
`style_choice.py` (visual_style), `upload_optimise.py`, `presenter_humans.py` do not exist on prod; `sf_launcher.py`, `capabilities_api.py`, `look_choice.py`, `plans.py` differ only by those features and the new knobs. Everything else in sections 1 to 4 is the same code on both stages. Consequence: on prod `visual_style` in a request is an unknown key that nothing reads (ignored), and capabilities has no `visual_style` / `upload_optimise` block (confirmed by R441 section 2: 41 keys).

---

## Doc vs code mismatches

1. **docs/DEPLOY.md:5-8** stage table says prod = account 464863885161, us-west-2, profile `default`; `stages.json` prod = 552357225438, eu-west-1, profile `qa` (a note at DEPLOY.md:22 corrects it, the table and the sections "Production and the Claude models", "Raising the Lambda memory cap" still describe the old account).
2. **docs/LANGUAGES.md:14-17** "Production has none [videoLanguages], so it stays English and Spanish"; `stages.json` prod has all nine languages and polyglot on.
3. **docs/CREATE_API.md:27** example `note_4k` says "4K would cost twice the credits"; code says "3x" (`format_options.py:60`), and prod actually charges 6x (v2 knob). CREDITS.md:7 says three times. Tracker R421: "Terms still say 4K 30 a minute (prod 60)".
4. **docs/CREDITS.md** table "What users get" (welcome 5, daily 1) and `wallet.py:5-6` docstring describe the plans-off amounts; with plans on (both stages) code defaults are welcome 2 / weekly 4 and prod is 30 / 30 at scale 10. CREDITS.md:62 still says "daily credit off... 15 free credits a day" (no mention of the weekly allowance, R178).
5. **wallet.py:8** docstring "Max's ... (balance capped at 240)" and PLANS docs with Max 120 credits; code: Max 200 a month, cap 400 (`plans.py PLANS`), prices 20 / 100 USD (docs/PLANS.md mentions 14.99 / 39.99 in places).
6. **docs/PLANS.md:162** "`max_photos` stays 100"; code 500 (`photo_ids.py:7`). PLANS.md plan table photos 10/30/60 (older) vs 30/200/500.
7. **docs/PLANS.md:123, WATERMARK.md:17(old rows), 53, 73, 85, 134** "opacity at least 0.65 / default 0.65"; code default and forced floor 0.9 (`watermark_spec.py:39`). WATERMARK.md:37 "small = 5 %, medium = 7 %, logo capped at 6.3 x"; code 7.5 % / 10 %, 4.3 x. The module docstring of `watermark_spec.py:5-6` itself still says 0.65 and 5 % / 7 %.
8. **docs/INTAKE_AND_SAFETY.md** "effort low, hard 4 s timeout", "at most 3 [questions]", "2 to 5 options of at most 28 characters", ids only audience/tone/focus/details; code: medium effort (R420), 6 s (`intake.py:24`), at most 2 questions (`:28`), 24 characters (`:200`), six ids incl. `layout`, `additions` (`:29`). The `_HEAD` prompt still says "narrated in English or Spanish" but `_languages()` rewrites it per stage.
9. **`capabilities_api.py:3` docstring** "No data access: the answer comes from the server settings"; the handler now reads the wallet, plan, consents, flags and the SSM knobs.
10. **`common/plans.py:10` docstring** "No store purchases yet: PURCHASES_LIVE is False" is still true, but three payment channels are built and controlled by other knobs (`purchases_*_on`): two mechanisms for the same question (`can_upgrade` vs `purchases`).
11. **`first_video.py:3`** "QA only, production unchanged"; `stages.json` prod has `firstVideoPolicy: true`.
12. **`edit_fields.py:139`** says `voice_polish_tighten` is "default-off ... off until the owner decides"; KNOBS default `voice_polish_tighten_enabled = True`.
13. **`sf_launcher.py:128` comment** "credits are still the started minutes, minimum 1" and `format_options.py:42` same: not true under v2 / price floor / scale 10 (prod).
14. **docs/REQUIREMENTS_TRACKER.csv** many rows still read "not deployed / not built" for things that are on main and on QA (R258, R262, R264, R283, R363, R378, R392, R393, R398 statuses), so the tracker cannot be used alone to tell what is live.
15. **The task brief itself** (and `MEMORY` index line "4K ... credit multiplier") assumes prompt max 2,000 and a fixed field list; code: 10,000 by knob and about 45 fields.

## Quality observations (facts, file:line on origin/main)

1. **Stale working copy.** `/Users/chleiva/code/videomk` is at `e8297175` (28 Nov), 1,151 commits behind main; anyone (or any agent) reading it sees an older product. `git status` there shows detached HEAD.
2. **Silently ignored inputs, against the stated rule "present but invalid is a 400, never silently ignored" (`sf_launcher.py:133`)**: unknown top-level fields are not rejected (the edge model lists properties but the launcher never checks for strays); `treatment` from a non-tester is validated then ignored (`treatment_switch.py:58-60`); `visual_style` is accepted with no effect where the knob is off (`style_choice.py:6-7`) while `motion_style: dynamic` in the same situation is a 400 (`motion_style.py:42-43`): two different behaviours for two sibling switches; `cutout`/`layout`/`dub`/`voice_polish`/`soften` without a recording are ignored with a note; `watermark` is dropped when the feature is off (`sf_launcher.py:278-280`); `style: "auto"`, `presenter: "auto"`, `cast: "auto"`, `look: "auto"` are not stored (intended).
3. **Free accounts: explicit `watermark` in the request is REFUSED, not adapted.** A Free client that sends `{mode: "none"}` gets 403 `plan_watermark` (`watermark_store.py:204-205`), while a saved default of the same kind falls back quietly. Clients must not send the field for Free accounts (docs/WATERMARK.md:124 says so); any client that does breaks Create.
4. **`premium_looks` is a Max right that nothing uses.** `plans.violations()` adds `options["premium_looks"] = True` "(the engine reads it)" but no engine file reads `premium_looks` (grep over `L/engine` finds none; it only appears in plans.py). Capabilities shows it as a locked feature for Free and Pro.
5. **`priority_queue` (Max)** only stamps `priority: 1` on the video row (`plan_gate.record`); no queueing code was found in this slice's files. Unverified beyond that.
6. **Platform `max_minutes` for TikTok is 30 (minutes)** in the same column where Shorts/Reels have 3 and X has 2.33 (`format_options.py:68`); the product maximum is 12, so the hint can never trigger. Likely meant as TikTok's real upload limit, but it is inconsistent with the other rows' meaning.
7. **Two language switches that disagree by design**: the form can force only en/es (`READY_LANGUAGES`) while videos are made in nine languages (`VIDEO_LANGUAGES`). A French creator gets a French video only by writing in French; they cannot pick "Français" (`language: "fr"` -> 400 "This language is not available yet", `sf_launcher.py:210-211`). The labels for all nine exist (`format_options.py:36`).
8. **Technical wording in a user-facing error**: `create.prompt_min` = "'prompt' must be at least {min} characters" (field name in quotes), also `'target_minutes' must be a number from 0.25 to 12`, `'cast' is only for the look 'cartoon'` (English only, not localized: `BadRequest` strings in `sf_launcher.py:140,165,173` and `look_choice.py`).
9. **Free length is hard-coded where the first-video policy is on**: `free_max_seconds` (owner knob, documented as the Free cap) is ignored on QA and prod; the cap is the constant 45 s (`plans.py:27,484-485`). An owner changing the knob would see no effect.
10. **Web free-account rule vs server rule**: the server lets a verified Google/Apple account make its FIRST video on the web for free (`free_grants.py:262-266,277`; `first_video.py:160-162` `allowed_here`), while the web's R443/R445 screens tell free accounts "Free videos will be made in the app" (docs/WEB_PROD_PUBLISH_R446.md). Whether the web honours `first_video.allowed_here` is in A2.
11. **Prod runs older code than main with the web already pointing at it**; features hidden only by "capabilities block absent" (R441 section 2). Any client that sends `visual_style` to prod gets no error and no effect.
12. **Prod knob gaps recorded on 2 Dec and not confirmed fixed** (R389 1.3): `cartoon_layout` v1, `experimental_refund_on` off although the terms promise it, `media_analysis_mode` eager, no clips config (AI image clips and object cut-outs off), empty image catalog, no animated-background loops. Each changes how a prod video looks versus the same request on QA.
13. **Price differs by stage for the same request**: QA = v1-or-unknown scale with the look floor ON (a 1-minute whiteboard video = 3 credits at scale 1); prod = v2 at scale 10 with the floor OFF (the same video = 10 credits, i.e. "1 minute"). Plan grants are x10 on prod (Pro 300), so a Pro month buys 10 whiteboard minutes on QA rules but 30 on prod rules.
14. **4K price has three different numbers**: v1 multiplier 3 (`format_options.MULTIPLIER_4K`), v2 knob 6 (`credits_4k_multiplier`), and capabilities `resolutions[].credits_multiplier` + `note`/`note_4k` always say **3x** even when v2 is live and the real price is 6x (`format_options.py:27-31,60`; `capabilities.pricing.list` has the right rate). An app that shows the resolution note under v2 misstates the price. The launcher's 402 body also reports `credits_multiplier: 3` (`sf_launcher.py:1169,1191`).
15. **One document per video** (`documents.MAX_DOCUMENTS = 1`) although the field is a list; only the first 36,000 characters are read by the planner, with no note to the person found in this slice (`documents.py:16-19`).
16. **`dictation_ids` cost and clip-analysis cost are not charged in credits**, against the owner rule "everything that costs money is charged in credits" (memory `pricing-margin-rule`); they are tracked as USD on the row only (`sf_launcher.py:959-966`).
17. **`max_images_per_minute`** is accepted for every look but only has an effect for the real look with no own photos (`snippets.py:261-262`); elsewhere it is silently irrelevant.
18. **Safety fallback is English/Spanish only** (`safety.py:96-124`) while requests may be in nine languages; if the small model times out, a French or German harmful request passes the gate (the director's own check remains).
19. **Brief answers `audience`/`tone`/`focus` are clipped to 60 characters and notes to 200** (`intake.py:150-151`) with no error; longer free text is cut.
20. **Duplicate protection can swallow an intended second video**: an identical prompt + options within 120 s returns the first video id with a 202 "workflow already started" (`sf_launcher.py:1102-1107`); a creator who really wants two takes must change something or wait two minutes.

---

## 5b. What the screens offer: summary of the client audits

### Web (full detail: A2_web_create_ui.md; code at origin/main, `frontend/src`)

Two composers exist. PRODUCTION web shows the OLD composer (build without `PUBLIC_CREATE_V2`); "Create v2" (one "Video settings" sheet) is on only with the build flag, in `astro dev`, or for anyone who opens the app with `?createV2=1` (it then sticks in that browser: `frontend/src/lib/createV2.ts:13-27`).

| Request field | Old composer (prod web) | Create v2 only | Never on web |
|---|---|---|---|
| `prompt`, `target_minutes` (incl. Auto), `platform` ("Made for"), `aspect`, `resolution` ("Quality"), `captions` ("Subtitles"), `language` ("Narration"), `theme` ("Colors"), `look` + `cast` + `extras` ("Look", "Characters"), `ingredients`, `sketch_style`, `watermark.mode`, `cold_open` ("Start with the best moment"), `voice_polish`, `voice_polish_tighten` ("Trim pauses"), `soften`, `media`, `media_meta`, `library_media` (`sound` only, `start` always 0), `video_assets`, `deck`, `documents` (role always `reference`), `dictation_ids`, `brief`, `price_token`, `client_request_id`, `prepare_after_create` | yes | yes | |
| `music` (Auto/Off), `motion_style`, `visual_style`, `reduced_motion`, `cutout` ("Show me on the board"), `layout` ("Video beside the board"), `template` | no | yes (each only when capabilities lists it) | |
| `max_images_per_minute`, `presenter`, `dub`, `treatment`, `own_media_only`, `grace`, `from_video`, `translation`, watermark `position/opacity/size/style/end_card/presence` per video, `library_media[].start`, headers `X-Region`, `X-Platform`, `X-App-Version`, `X-Timezone` on generate | | | never sent |

Other web facts that change a video or the experience:
* No price before the tap and no "Why N credits?" sheet; after the request check a CLIENT-side block "This video will use N credits", starts by itself after 5 s (Cancel / Pause / Start now). The server `grace` window is not used. Deck videos skip both the request check and this confirmation and send no `price_token`.
* Questions sheet "A quick question": each question can be skipped ("You decide", "Make it now"); the check times out after 8 s and any failure counts as "ok".
* Settings page: watermark mode + position + logo only (no size, opacity, style, end card, presence); "Photo time and place" switch (default off); language (sets X-Locale only, not the narration language); a "Subtitles" switch that nothing reads.
* Free account on the web: Create is replaced by a locked screen when the server says free creation is not available here and the account has no spendable (non-free) credits; on prod it says "Free videos will be made in the app" / "The VideoMK app is coming soon to the App Store and Google Play. Free videos and paid plans will be available there." The web follows the server's `free.available`, so the server's first-video web exception (section 2.2) would unlock it for a Google/Apple account if the server reports it available.
* Editor (after creation): title, colour theme, music mood, scene narration, scene layout type and fields, scene picture, chapter title, scene order/add/delete, "Fix a word or name". Not editable: voice, captions on/off, music on/off, watermark, aspect, length, language, look.

Additional quality observations from the web audit that touch this slice (file:line in A2 section 10):
* Because the web sends no `X-Platform`, every web request is "web" for free-credit rules (intended), and no `X-Region`, so web videos never get a region accent; no `X-Timezone` on generate.
* Watermark label says "Your logo (Pro)" / "Logo · Pro" (fixed strings) while the server rule is own logo = **Max** only (`plans.py PLANS`, i18n `wm.premium_max`).
* A one-video watermark choice is saved with the form defaults and re-sent on later videos; for a Free account an explicit `watermark` is a 403 (see Quality observation 3 above), so a downgrade after choosing "None" would break Create until the stored default is cleared.
* The web shows the 4K hint "4K costs {n}x the credits" from `credits_multiplier` (3), which is wrong under prod's v2 price (6x) (see Quality observation 14).
* Hard-coded numbers that should come from capabilities: minimum prompt 15 chars on web (server: 10), confirmation 5 s, document limit text "20 MB, 200 pages".

### iOS and Android (full detail: A3_mobile_create_ui.md; code at origin/main, `mobile/ios/VideoMK`, `mobile/android/app`)

* **Which backend**: no phone build points at production. Debug and tester builds (TestFlight "Beta", Android release built with `-PvmkReleaseBackend=qa`) use QA; a plain store-release build has EMPTY API values and shows "not configured" (`mobile/ios/project.yml` Release block; `mobile/android/app/build.gradle.kts:21-26,69-81`). So every phone video today is a QA video.
* **Two Create UIs per app** behind the flag `create_settings_v2` (hidden toggle: 7 taps on "About"): V1 = pills + "Options" sheet; V2 = one summary chip + one "Video settings" sheet. V2 is ON in debug and iOS TestFlight builds, OFF in plain release builds on both (Android release only with `-PvmkCreateV2=true`). With V2 off the creator has no templates, ingredients, sketch style, music, motion, cut-out, split layout, polish or soften.

| Request field | iOS | Android |
|---|---|---|
| `prompt`, `target_minutes` (incl. Auto, default once media is attached), `platform`, `aspect`, `resolution`, `captions`, `language`, `theme`, `look`/`cast`/`extras`, `brief`, `media`, `media_meta`, `library_media` (`start` always 0), `video_assets`, `deck`, `documents`, `dictation_ids`, `client_request_id`, `price_token`, `prepare_after_create`, `own_media_only` ("Only use my media", default ON, last choice kept), `from_video` | yes (always sends platform/aspect/resolution) | yes (omits platform/aspect/resolution at their defaults `other` / 16:9 / 1080p) |
| V2 only: `ingredients`, `sketch_style`, `music`, `motion_style` + `reduced_motion`, `cutout`, `layout`, `voice_polish`, `voice_polish_tighten`, `soften`, `cold_open`, `template` | yes | yes |
| `watermark` | never (no control at all) | per video: mode + `presence` ("Watermark", "Shows"); never position/opacity/size/style/end_card or `custom` |
| `dub` | no | offered ("Dub my recording into") but sent as `edit: {dub: {language}}`, which the server never reads (the launcher only reads top-level `dub`: `common/edit_fields.py:41`; `edit` is not taken from the body): a dead control |
| "Upload quality" (smaller copy of attached videos; no request field) | no | V2 sheet, default Optimised |
| Plan locks shown before the tap (length, 4K) | no (the server refuses after the tap) | yes (dimmed with the plan name) |
| `prompt_max_chars` / `paste_to_file_chars` from capabilities | decoded but never applied: fixed 10,000 / 5,000 | applied |
| Never sent by either app | `grace`, `max_images_per_minute`, `presenter`, `visual_style`, `treatment`, `translation` (not seen), default-watermark settings, logo upload | same |

* **Background** has no field: the apps append a phrase from `capabilities.looks.backgrounds.ask[]` to the PROMPT (chips "Background"), only for a look that honours it and with nothing attached.
* **Price and waiting**: no number on the Create button; after the request check a card "This video will use N credits" with the apps' OWN countdown (5 s; 10 s with a screen reader; Cancel / Pause / Start now; leaving the app starts the video). The server `grace` window, "Don't wait next time" and a per-video "Why N credits?" exist on NO client (web, iOS or Android).
* **Questions**: at most 3 shown, one at a time, "Other…" free text (200 chars), "You decide", "Skip all"; 8 s timeout then the video goes on without a brief.
* **Settings that change future videos**: app language (X-Locale only), "Photo time and place" (OFF by default, also asked once before the first attach: "Allow" / "Not now"), "Better dictation". No default watermark, no logo upload (Android comment: the logo "is set up on the web for now").
* **First video**: up to 5 starter chips; pre-sets 30 s, Shorts 9:16, the Sketch look, the app's language (all changeable); afterwards one chip "See it as real footage" / "See it as a sketch" sends only `{from_video}`.
* **Editor on phones**: title, scene narration, scene photo, delete, reorder, **subtitles on/off**, fix a word. (The web editor has theme, music mood, scene layout and chapter titles but NOT subtitles on/off: the clients differ.)
* V2 lost the free aspect choice on both apps: only platform tiles; 1:1 is reachable only through a platform whose own aspect is 1:1 (none is), so **Square cannot be picked in V2**; 4:5 only via Instagram feed / LinkedIn.

### Three-client matrix of the differences that matter

| Capability | Web prod (old composer) | Web v2 (flag / `?createV2=1`) | iOS (TestFlight, V2) | Android (V2) |
|---|---|---|---|---|
| Stage it talks to | PROD | PROD | QA | QA |
| Free aspect choice (4 shapes) | via "Made for" + other aspects | same | platform tiles only | platform tiles only |
| Music off / Motion / cut-out / split layout / templates | no | yes | yes | yes |
| Style row (`visual_style`) | no | yes | no | no |
| Watermark per video | mode only | mode only | none | mode + presence |
| Default watermark, position, logo | Settings (mode, position, logo) | same | none | none |
| Watermark size, opacity, style, end card | nowhere | nowhere | nowhere | nowhere |
| Own media only | no | no | yes (default ON) | yes (default ON) |
| Documents as script/notes | yes | yes | yes | yes |
| Dub | no | no | no | dead control |
| Plan locks shown | sentences from the quote | same | no | yes |
| Region accent (X-Region) | no | no | yes | yes |
| `grace` window, "Why N credits?" | no | no | no | no |
| `max_images_per_minute`, `presenter`, `treatment`, `translation` | no | no | no | no |

Fields the API accepts that NO client sends: `max_images_per_minute`, `presenter`, `treatment`, `grace`, `translation`, top-level `dub`, watermark `opacity` / `size` / `style` / `end_card`, `library_media[].start`. They are API-only today.

Extra quality observations from the client audits (file:line in A2 section 10 and A3 section 11):
21. "Only use my media" defaults ON on the phones and is never sent by the web: the same photos + prompt give a video WITHOUT stock pictures from a phone and WITH stock pictures from the web.
22. The server-built grace window, staged cancel copy and "Don't wait next time" (`capabilities.pricing.grace`) are used by no client; each client has its own hard-coded 5 s countdown before the request is sent.
23. The watermark options size, opacity, style (mark vs lockup) and end card can be set by no screen; a Pro/Max account can therefore never get the lockup with the name or the closing card except through the API.
24. iOS cannot show or choose any watermark; a Pro/Max creator on iPhone gets whatever default is saved (settable only on the web).
25. iOS vs Android handle the request-check status `unsafe`, more than 20 `dictation_ids`, and a missing `max_photos` differently (A3 section 10).
