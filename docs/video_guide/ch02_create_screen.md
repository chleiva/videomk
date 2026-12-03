> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [guide index](../VIDEO_CREATION_GUIDE.md) · [next](ch03_prompt.md)

# Chapter 2. The create screen: every setting

This chapter lists everything you can set when you ask for a video, apart from the words of the request themselves (chapter 3), the look and cast (chapter 4) and your own photos, videos and documents (chapter 5).

**Read this first.** On 3 Dec 2026 the three clients do not talk to the same server:

* The **web app** (app.videomk.com) talks to **production**. Production runs slightly older server code and has several newer quality switches off.
* The **iPhone and Android** test builds talk to **QA**. No phone build points at production yet.

So the same request can give a different video, and a different price, depending on where you make it. Appendix M has the full matrix. The status labels below describe the production server; "QA ONLY" means the phones have it and the web does not.

A general rule of the server: a setting you leave out gets the default; a setting you send with a wrong value is refused with a short message, not ignored. The few exceptions are listed under "Known gaps".

Each client also has two versions of the create screen:

| Client | Version shown today | What the other version adds |
|---|---|---|
| Web (production) | Old composer: three pills ("Made for", "Length", "Look") and an "Options" popover | "Create v2" (one "Video settings" sheet): Music, Motion, Style, cut-out, split layout, templates. It opens for anyone who adds `?createV2=1` to the address, and that browser then remembers it. |
| iPhone | TestFlight builds: the redesigned sheet. A plain release build: the old pills | The old version lacks templates, ingredients, sketch style, music, motion, cut-out, split layout, polish, soften |
| Android | Debug builds: the redesigned sheet. Release builds: old unless built with a flag | same |

On both phones the redesign can be switched by tapping "About" seven times in Settings.

---

## 2.1 Where the video is going

### Made for (`platform`)
**What it does:** Tells VideoMK where you will publish. In the app it pre-selects a shape and a length. For the director (the model that writes the video) it adds one line of style advice.
**How you set it:** "Made for" pill or tiles on web, iPhone and Android; API field `platform`.
**Values:**

| Value | Label | Suggested shape | Other shapes offered | Suggested length | Platform's own limit (hint only) | Style advice given to the director |
|---|---|---|---|---|---|---|
| `youtube` | YouTube | 16:9 | 1:1, 4:5 | 3 min | none | clear explanation with a strong hook and a steady pace |
| `shorts` | YouTube Shorts | 9:16 | 1:1 | 45 s | 3 min | hook in 2 seconds, fast cuts, one idea |
| `tiktok` | TikTok | 9:16 | 1:1 | 30 s | 30 min | hook in 2 seconds, fast cuts, casual tone |
| `reels` | Instagram Reels | 9:16 | 4:5, 1:1 | 30 s | 3 min | hook in 2 seconds, fast cuts, visual first |
| `instagram_feed` | Instagram feed | 4:5 | 1:1, 9:16, 16:9 | 30 s | none | visual first, easy to watch muted, big text, captions on |
| `linkedin` | LinkedIn | 4:5 | 1:1, 16:9 | 1 min | 10 min | professional but human, the insight first, no hype, captions on |
| `x` | X | 16:9 | 1:1, 9:16 | 45 s | 2 min 20 s | blunt and punchy, the point in the first sentence, captions on |
| `other` | Just a video | 16:9 | 9:16, 1:1, 4:5 | 3 min | none | none |

**If you say nothing:** `other`.
**Limits and interactions:** Everything here is a suggestion. The server never refuses a shape or a length because of the platform. The length you choose always wins over the platform's suggestion. Every platform suggests 1080p. Only `youtube` and `other` are marked as worth 4K; for the others the app shows "<Platform> publishes at 1080p or lower; 4K would cost 3x the credits for no visible gain." The iPhone chips never send `reels` or `tiktok` (they send `shorts`).
**Status:** LIVE.

### Shape (`aspect`)
**What it does:** The shape of the picture.
**How you set it:** Web: follows "Made for", with the platform's other shapes. iPhone and Android old screen: "Format" tiles. iPhone and Android redesigned sheet: no free choice, only the platform tiles. API field `aspect`.
**Values:**

| Value | Label | Pixels at 720p / 1080p / 4K |
|---|---|---|
| `16:9` | Landscape | 1280x720 / 1920x1080 / 3840x2160 |
| `9:16` | Vertical | 720x1280 / 1080x1920 / 2160x3840 |
| `1:1` | Square | 720 / 1080 / 2160 square |
| `4:5` | Portrait | 720x900 / 1080x1350 / 2160x2700 |

**If you say nothing:** `16:9`.
**Limits and interactions:** All four shapes are on, on QA and production. `9:16`, `1:1` and `4:5` carry a "beta" flag: some scene types still use a framed fallback in those shapes. A shape that is switched off on a server is refused with "This format is not available yet". The whiteboard look is best in 16:9 and 1:1; the cartoon look in 16:9, 1:1 and 4:5 (chapter 4). In the phones' redesigned sheet Square cannot be picked at all, because no platform has Square as its own shape.
**Status:** LIVE (three shapes are beta).

### Quality (`resolution`)
**What it does:** How sharp the file is.
**How you set it:** "Quality" in Options / Extras on web, iPhone and Android; API field `resolution`.
**Values:** `720p`, `1080p`, `2160p` (shown as "4K").
**If you say nothing:** `1080p`.
**Limits and interactions:** 4K needs the Max plan; otherwise "4K is part of the Max plan." 4K costs more credits (chapter 9). Android dims 4K with the plan name; iPhone lets you pick it and the server refuses after the tap; the web hides dearer qualities on platforms that do not deliver 4K.
**Status:** LIVE; 4K is PLAN: Max.

### Length (`target_minutes`)
**What it does:** The length the director writes for, and the length you pay for.
**How you set it:** "Length" pill on all three clients; API field `target_minutes`; or write a length in the request and choose Auto.
**Values:** any number from 0.25 to 12 minutes (15 seconds to 12 minutes), or the word `auto`. The apps offer 15 s, 30 s, 45 s, 1, 2, 3, 5, 8 and 12 minutes.
**If you say nothing:** 3 minutes, shortened to the longest video your plan allows. Your very first video: 30 seconds. A presentation: about 25 seconds a slide, between 30 seconds and 12 minutes.
**Limits and interactions:** A length you chose yourself that is above your plan is refused: "Videos on your plan can be up to 0:45 long. Pro makes longer ones." Free 45 s, Pro 5 min, Max 12 min. A length VideoMK chose is shortened instead, never refused. A video that keeps your own recording is as long as the recording.
**Status:** LIVE.

### Auto length (`target_minutes: "auto"`)
**What it does:** VideoMK picks the length from what you attached and what you wrote.
**How you set it:** "Auto" in the Length menu on all three clients. On the phones it becomes the default as soon as you attach a photo or a video. The pill reads "Auto · about 2 min".
**How it is worked out:** each photo counts 3 seconds, each short clip its own screen time (2.5 to 6 s), each long video about 8 s per moment shown. The sum is divided by 0.85 to leave room for titles. A length written in your request wins ("a 90 second video", English and Spanish only). Soft words nudge it shorter or longer. Never under 30 seconds. Rounded up to 5-second steps under a minute and 15-second steps above.
**If you say nothing:** with nothing attached and no length in the words, Auto falls back to the 3-minute default.
**Limits and interactions:** Never above your plan's longest video, 12 minutes, or what your credits can pay. The app tells you which: "Your plan's longest video is X." / "Shortened to what your credits cover." / "Your request says X, so that is the length." Not offered with a presentation.
**Status:** LIVE.

---

## 2.2 Words, voice and text on screen

### The request (`prompt`)
**What it does:** The description the video is written from. Chapter 3 covers what the words can ask for.
**Limits:** At least 10 characters. At most 10,000 (a server setting; it can be raised to 50,000). The web asks for 15 characters; iPhone is fixed at 10,000 whatever the server says.
**If you say nothing:** allowed only when something is attached. With a presentation: "Explain this presentation clearly for a general audience." With a document: "Make a video that tells the story in the attached text." With photos or videos: "Tell the story of these photos and videos."
**Extra on web:** a paste longer than 5,000 characters becomes an attached text file ("Pasted text, N characters") instead of filling the box.
**Status:** LIVE.

### Narration language (`language`)
**What it does:** Forces the language of the voice, the captions and the on-screen text.
**How you set it:** "Narration" in Options on all three clients; API field `language`.
**Values:** `auto`, `en`, `es`.
**If you say nothing:** `auto`: the video is made in the language your request is written in. If the words are too few to tell, VideoMK uses the app's language, then English.
**Limits and interactions:** The form can force only English and Spanish. VideoMK can narrate in nine languages (English, Spanish, French, German, Italian, Brazilian Portuguese, Dutch, Polish, Finnish), but the other seven happen only when you WRITE the request in that language. Sending `fr` in the field is refused with "This language is not available yet". The app language setting does not change the narration language.
**Status:** LIVE.

### Subtitles (`captions`)
**What it does:** Burned-in word-by-word captions, on or off.
**How you set it:** "Subtitles" switch in Options on all three clients; API field `captions`. On the phones you can also switch them after the video is made, in the editor. The web editor cannot.
**If you say nothing:** on.
**Status:** LIVE.

### Voice
**What it does:** Who narrates.
**How you set it:** No control. The screen says "Voice: Chosen for you". You can ask for an accent or a kind of voice in the request (chapter 3). The phones also send your region, which picks the default accent (British, Australian, Spain or Latin American Spanish...). The web sends no region.
**Status:** AUTO.

### Music (`music`)
**What it does:** Background music on or off.
**Values:** `auto` (VideoMK picks a track when one fits) or `off` (voice and sound effects only).
**How you set it:** "Music" row: phones' redesigned sheet and web Create v2. Not on the production web composer.
**If you say nothing:** `auto`.
**Status:** LIVE on the server; on the web only with Create v2.

---

## 2.3 Colours, look and motion

### Colors (`theme`)
**What it does:** The colour family of text scenes, cards, the caption box and the cover.
**How you set it:** "Colors" in Options on all three clients; API field `theme`.
**Values:**

| Value | What you see |
|---|---|
| `midnight` | Dark navy to indigo background, near-white text, indigo and cyan accents |
| `paper` | Warm off-white background, dark slate text, rose-red and blue accents. The only light theme |
| `sunrise` | Deep purple to magenta background, cream text, orange and yellow accents |

**If you say nothing:** VideoMK decides.
**Limits and interactions:** If you pick Colors and leave the look on Auto, VideoMK will not choose the whiteboard look (a whiteboard is always on paper). The whiteboard look ignores Colors. The cartoon look keeps them. Two more colour sets, dark slate and neon, exist only as sketch styles (chapter 4).
**Status:** LIVE.

### Look, cast and ingredients (`look`, `cast`, `extras`, `ingredients`, `sketch_style`, `style`, `presenter`, `translation`)
Chapter 4 covers these in full. In short:

| Field | Values | Note |
|---|---|---|
| `look` | `auto`, `real`, `whiteboard`, `cartoon` | A chosen look is enforced. A look the server does not have is replaced by Auto with a note, never refused. Cartoon carries an "Experimental" tag. |
| `cast` | `auto` or 1 to 3 characters: `ines`, `david`, `priya`, `mateo`, `fox`, `owl`, `bear`, `cat`, `parrot`, `turtle` | Cartoon only. Two or three make a conversation (needs 20 s). Each may speak its own language. Five human presenters exist on QA only. |
| `extras` | `board` | Cartoon only: the characters explain on a hand-drawn board. |
| `ingredients` | `stock_video`, `stock_photo`, `own_media`, `sketch` | Real and whiteboard looks. Sketch plus a real ingredient is a "mix" and needs 60 s. |
| `sketch_style` | `paper`, `night`, `neon` | Colour of the sketch boards. |
| `style` (older) | `auto`, `cartoon`, `real`, `whiteboard` | Still accepted. |
| `presenter` (older) | `auto`, `none`, a character | API only; no screen sends it. |
| `translation` | `auto`, `on`, `off` | The translation line under lines spoken in another language. API only. |

### Style (`visual_style`)
**What it does:** The graphic vocabulary of videos made with no uploads.
**Values:** `auto` ("We pick the look that fits your video"), `editorial` ("Calm and restrained: quiet captions, clean panels"), `documentary` ("Name strips on pictures and chapter titles"), `social` ("Bold words and stickers, made for short videos").
**How you set it:** "Style" row in web Create v2 only. The phones do not have it.
**Limits and interactions:** Production's server does not have this feature. If a client sends it there, nothing happens and no error is shown.
**Status:** QA ONLY (and on QA no phone offers it, so today it is reachable only through the API).

### Motion (`motion_style`, `reduced_motion`)
**What it does:** `calm` is the normal video. `dynamic` is "Cuts on the beat, punchy zooms and bold captions (experimental)".
**How you set it:** "Motion" row in the phones' redesigned sheet and web Create v2, shown only where the server offers it. `reduced_motion` is sent from your device's accessibility setting and forces calm.
**If you say nothing:** `calm`.
**Limits and interactions:** Where the switch is off, asking for `dynamic` is refused: "The dynamic motion style is not available yet".
**Status:** QA ONLY, EXPERIMENTAL.

### Stock photo ceiling (`max_images_per_minute`)
**What it does:** A ceiling on stock photographs: 0 to 10 per minute. 0 means none. It matters only for the real look with none of your own photos.
**How you set it:** API only.
**If you say nothing:** 10.
**Status:** LIVE (API only).

---

## 2.4 Your own material (pointer to chapter 5)

| Setting | Field | In one line |
|---|---|---|
| Photos from the phone or computer | `media` | Up to 500 photos and videos together per video; your plan sets a lower number (Free 30, Pro 200, Max 500). |
| Time and place of photos | `media_meta` | Used only if you allowed "Photo time and place" in Settings (off by default). |
| From My media | `library_media` | Photos, or videos with `sound` on/off. A start point exists in the API but no screen sets it: videos always start at 0. |
| Video clips | `video_assets` | Your own clips; long ones are "understood" and VideoMK picks moments. |
| Presentation | `deck` | Slides become the video. Cannot be combined with photos or clips: "A video can be made from a deck or from photos, not both." |
| Script or notes | `documents` | One text file (docx, txt, md, rtf, text PDF, 20 MB). Read as what to SAY. Works together with photos. |
| Use the sound of my videos | (part of the upload) | On by default on the web when a video is attached. |

### Only use my media (`own_media_only`)
**What it does:** With it on, the video uses only your photos and clips: no stock photograph and no stock footage.
**How you set it:** iPhone and Android: "Only use my media", ON by default, and the app remembers your last choice. Web: no control, never sent.
**If you say nothing:** off (stock pictures may be added).
**Limits and interactions:** The same photos and words therefore give a video WITHOUT stock pictures from a phone and WITH stock pictures from the web.
**Status:** LIVE on the server; phones only.

### Options for a video that keeps your own recording
These apply only when a video is attached. Without one they are ignored and you get a one-line note. Chapter 5 has the detail.

| Label | Field | Values | Cost | Status |
|---|---|---|---|---|
| Video beside the board | `layout` | `auto`, `split` | extra credits | LIVE (not on prod web composer) |
| Show me on the board | `cutout` | `off`, `key` (green screen), `person` | extra credits | LIVE; `person` EXPERIMENTAL |
| Dub my recording into | `dub` | a language | extra credits | QA ONLY, EXPERIMENTAL; Android's control does not work (see gaps) |
| Polish my voice | `voice_polish` | `on` | free | LIVE |
| Trim pauses | `voice_polish_tighten` | `on` | free | LIVE |
| Soften skin | `soften` | `on` | free | LIVE, EXPERIMENTAL |
| Start with the best moment | `cold_open` | `true` | free | LIVE |

---

## 2.5 Questions before the video starts (`brief`)

**What it does:** After you tap Create, VideoMK checks the request. If something important is unclear it asks a quick question. Your answers travel with the request as `audience`, `tone`, `focus` and `notes`.
**When it asks:** rarely. Only when a wrong guess would be obvious: a word with two meanings ("Mercury", "Jaguar"), an audience that would change the whole script ("Explain blockchain"), a personal video with no details, a subject far too big for the length, or an open wish ("make it professional"). It never asks about things the form already holds.
**What you see:** a sheet "A quick question" with up to five choices, a free-text answer (200 characters) and "You decide". The server asks at most two questions per request.
**How to skip:** "You decide" on one question, "Make it now" (web) or "Skip all" (phones), or close the sheet. If the check takes more than 8 seconds the video simply goes on.
**Limits:** Answers are cut to 60 characters (notes 200) without a warning. Your first video is never asked. Presentations skip the check on the web.
**Status:** LIVE.

---

## 2.6 Watermark on this video (`watermark`)

Chapter 9 has the full rules. On the create screen:

| Client | What you can set per video |
|---|---|
| Web | The mode only ("Default", "None", "videomk", "Your logo") |
| Android | The mode and "Shows" (whole video or moments) |
| iPhone | Nothing |

Size, opacity, icon-or-name and the closing card can be set by no screen.

---

## 2.7 Templates, first video, price check

### Templates (`template`)
**What it does:** A ready-made set of settings ("Talking head on black", "Slideshow recording"...). The template's values sit under yours: anything you change wins.
**How you set it:** "Start from a template" in the phones' redesigned sheet and web Create v2.
**Status:** the switch is off by default. QA: unconfirmed (the owner used templates on QA Android on 3 Dec). prod: unconfirmed, expected off; the stored setting `templates_enabled` decides.

### Your first video
**What it does:** For your first video VideoMK suggests up to five starter ideas and pre-sets 30 seconds, vertical (Shorts) and the sketch look. You can change all of them. It skips web research and questions.
**Afterwards:** one chip, "See it as real footage" or "See it as a sketch", makes the same idea again in the other look (`from_video`).
**Status:** LIVE (phones; the web shows starters only).

### The price before it starts
No client shows a price on the Create button. After the check you see "This video will use N credits" with a 5-second countdown (10 seconds with a screen reader) and Cancel / Pause / Start now. Leaving the tab or the app starts the video. Presentations on the web skip this card. There is no "Why N credits?" breakdown per video on any client.

### Technical fields

| Field | What it is for |
|---|---|
| `client_request_id` | The same id sent twice returns the same video, charged once. |
| (no field) | The same request and settings within 2 minutes count as one video. |
| `price_token` | Proof of the price you were shown. If the price changed: "The price is now N credits. Please check it and try again." |
| `grace` | A server-side 10-second start window with free cancel. Built, but no client uses it. |
| `prepare_after_create` | Lets library videos be prepared after you tap Create instead of making you wait. |
| `dictation_ids` | Links paid dictation to the video for cost records. No effect on the video. |
| `treatment` | A tester-only planning switch. Ignored for normal accounts. |

---

## 2.8 Settings that change future videos

| Setting | Web | iPhone | Android | Default |
|---|---|---|---|---|
| Photo time and place (lets VideoMK use when and where photos were taken) | yes | yes | yes | OFF. Phones also ask once before your first attachment ("Allow" / "Not now"). When off, the server drops this data even if a client sends it. |
| Default watermark: mode, position, logo | yes | no | no | by plan |
| App language (English / Español) | yes | yes | yes | device language. Changes messages, not the narration. |
| Better dictation | yes | yes | yes | on (needs Pro or Max) |
| Upload quality (send a smaller copy of attached videos) | no | no | yes, in the video sheet | Optimised. QA ONLY. |
| Subtitles (web Settings) | switch exists but does nothing | - | - | - |
| AI data use | yes | yes | yes | asked before the first Create |
| "Don't wait next time" | no | no | no | not built on any client |

---

## 2.9 Differences per client

| Capability | Web production | Web Create v2 | iPhone (TestFlight) | Android (redesign) |
|---|---|---|---|---|
| Server it talks to | PROD | PROD | QA | QA |
| Free choice of the four shapes | through "Made for" | same | platform tiles only | platform tiles only |
| Music off, Motion, cut-out, split layout, templates | no | yes | yes | yes |
| Style row | no | yes | no | no |
| Ingredients, sketch style | yes | yes | yes | yes |
| Only use my media | no | no | yes, default ON | yes, default ON |
| Watermark per video | mode | mode | none | mode + presence |
| Default watermark and logo | Settings | Settings | none | none |
| Dub | no | no | no | shown, does not work |
| Plan locks shown before the tap | sentences from the price check | same | no | yes |
| Regional voice accent | no | no | yes | yes |
| Subtitles on/off after creation | no | no | yes | yes |
| Theme, music mood, scene layout after creation | yes | yes | no | no |
| Server prompt limit followed | yes | yes | no (fixed 10,000) | yes |

**Accepted by the server but offered by no screen:** `max_images_per_minute`, `presenter`, `translation`, `treatment`, `grace`, a working `dub`, watermark size / opacity / style / end card, and the start point of a library video.

---

## At a glance

| Variable | Where you set it | Default | Status |
|---|---|---|---|
| `prompt` | all clients | required unless media attached | LIVE |
| `platform` | all clients | `other` | LIVE |
| `aspect` | web; phones via platform | `16:9` | LIVE (3 beta) |
| `resolution` | all clients | `1080p` | LIVE; 4K PLAN: Max |
| `target_minutes` | all clients | 3 min, cut to plan | LIVE |
| `target_minutes: "auto"` | all clients | on once media is attached (phones) | LIVE |
| `language` | all clients | `auto` | LIVE (en, es only) |
| `captions` | all clients | on | LIVE |
| voice | prompt words; region (phones) | chosen for you | AUTO |
| `music` | phones, web v2 | `auto` | LIVE |
| `theme` | all clients | VideoMK decides | LIVE |
| `look`, `cast`, `extras`, `ingredients`, `sketch_style` | all clients | `auto` | LIVE (cartoon EXPERIMENTAL) |
| `style`, `presenter`, `translation` | API | `auto` | LIVE (API only) |
| `visual_style` | web v2 | `auto` | QA ONLY |
| `motion_style`, `reduced_motion` | phones, web v2 | `calm` | QA ONLY, EXPERIMENTAL |
| `max_images_per_minute` | API | 10 | LIVE (API only) |
| `media`, `media_meta`, `library_media`, `video_assets` | all clients | none | LIVE |
| `deck`, `documents` | all clients | none | LIVE |
| `own_media_only` | phones | off (phones: on) | LIVE |
| `layout`, `cutout`, `voice_polish`, `voice_polish_tighten`, `soften`, `cold_open` | phones, web (some v2 only) | off | LIVE (`person`, soften EXPERIMENTAL) |
| `dub` | Android (broken), API | off | QA ONLY, EXPERIMENTAL |
| `brief` | question sheet | none | LIVE |
| `watermark` | web (mode), Android (mode, presence) | by plan | LIVE |
| `template` | phones, web v2 | none | prod: unconfirmed |
| `from_video` | phones | - | LIVE |
| `grace` | none | - | OFF (no client) |
| `price_token`, `client_request_id`, `prepare_after_create`, `dictation_ids` | automatic | - | LIVE |
| `treatment` | testers | off | AUTO |
| Photo time and place | Settings | off | LIVE |
| Upload quality | Android | Optimised | QA ONLY |

## Combinations

1. A template sits under your choices; what you touch wins.
2. A chosen length wins over the platform's suggestion, Auto, and the first-video 30 seconds. Your plan's longest video wins over all of them.
3. A presentation forces the real look, cannot be mixed with photos or clips, and sets its own length unless you chose one.
4. Colors exclude the whiteboard look under Auto. A chosen whiteboard look ignores Colors.
5. `cast` or `extras` chosen alone means the cartoon look. `ingredients` chosen alone means real or whiteboard.
6. `reduced_motion` beats `dynamic`.
7. An explicit setting for your recording (`layout`, `cutout`, `dub`) beats what the words of the request say. A cut-out needs the split layout.
8. A watermark in the request beats your saved default, which beats the plan's rule; on Free the plan's rule beats everything.
9. `language` set to `en` or `es` beats the language of your words.
10. Photo time and place are dropped without your consent, whatever the client sends.

## Known gaps in this area

* **Same request, different video per client.** Phones default "Only use my media" to on; the web never sends it. The web sends no region, so no regional accent. Phones run on QA with newer quality features; the web runs on production.
* **Square cannot be picked in the phones' redesigned sheet**, and Portrait only through Instagram feed or LinkedIn.
* **You cannot pick French (or the other six languages) in the form**, although VideoMK narrates them. You must write the request in that language.
* **Android's "Dub my recording into" does nothing**: the choice is sent in a place the server does not read, and the price shown does not include it.
* **The built start window (`grace`, "Don't wait next time") and "Why N credits?" are used by no client.** Each client has its own fixed 5-second countdown.
* **Web Settings "Subtitles" is a dead switch.** The web's note "Voice, music and style are chosen for you. Change them later in the editor." is not true: the web editor has no voice control and no music on/off.
* **A watermark choice made for one video on the web is remembered and re-sent** for later videos.
* **Two sibling switches behave differently when off:** `motion_style: dynamic` is refused, `visual_style` is silently ignored.
* **iPhone does not show plan locks**: you can pick 4K or a long length and only learn after tapping Create.
* **`?createV2=1` works on production** and unlocks unreleased controls for anyone with the link.
* **Some refusals are technical English**: "'prompt' must be at least 10 characters", "'cast' is only for the look 'cartoon'".
* **TikTok's limit hint is 30 minutes** while the product's maximum is 12, so the hint can never show.

## Try it

1. "How volcanoes erupt, for ten-year-olds", Made for YouTube, 3 min, Colors Sunrise. Expect: 16:9, 1080p, purple-magenta text scenes, never the whiteboard look.
2. "Three tips for a better CV", Made for LinkedIn, Auto length, nothing attached. Expect: 4:5 portrait; Auto falls back to 3 minutes, cut to your plan (45 s on Free).
3. "Explique comment fonctionne une éolienne" with Narration on auto. Expect: a French video with French captions (QA and production both narrate French).
4. 40 holiday photos, no words, Auto length, on a phone. Expect: the default request "Tell the story of these photos and videos.", about 2 min 30 s on Pro, no stock pictures; on Free a refusal because 40 is over the 30-item limit.
5. "Jaguar", 1 min. Expect: one quick question about which meaning (the animal or the car); "You decide" skips it.

Evidence: notes/A_create_options.md, notes/A2_web_create_ui.md, notes/A3_mobile_create_ui.md

---
---
