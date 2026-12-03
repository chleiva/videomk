> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](ch04_looks.md) · [next](ch06_scenes.md)

# Chapter 5. Your own material and where pictures come from

A video needs pictures. They come from two places: what **you** attach (photos, items of your My media library, video clips, whole recordings, a presentation or a document) and what **VideoMK fetches or makes** (stock photographs and footage, its own image and clip libraries, and pictures made on demand). This chapter covers both, what happens when nothing fits, how the kinds combine, and the limits of each plan.

**How to read the status of things here.**
- Production switches for this chapter are written down and are ON for: video upload, understanding of long videos, decks and documents, the image library, and media on demand (the deploy flag; the on-demand knobs themselves are a separate matter, see 5.6).
- QA's switches are passed by a deploy script that is not in the repository, so QA's state is taken from the project's own records, not proven.
- Many numbers below (photos per video, seconds used of a clip, daily caps) are **runtime knobs**: the team can change them without a release. This chapter gives the value written in the code as the default. **The stored value on each stage is unconfirmed**; the number your app shows (it asks the server) is the one that applies to you.

---

## 5.1 Your photos

### 5.1.1 Attaching photos

#### Photos from this device (`media`)
**What it does:** the video is built around your photos: they are the pictures, and the narration tells their story.
**How you set it:** the attach button in the composer (web: also drag and drop or paste; iPhone: the system photo picker; Android: a chooser with the gallery, Google Photos and Files). API: ask for upload slots, upload, then send the ids in `media`.
**Values:** a list of photo ids, each once.
**If you say nothing:** no photos; VideoMK finds or makes the pictures (5.5 to 5.8).
**Limits and interactions:**
- Formats: your app turns every picture into a JPEG first (upright, longest side at most 2048 px, all metadata removed). The server also reads PNG, WEBP and MPO if one arrives; GIF and anything else is refused. HEIC works on the phones; in Chrome and Firefox a HEIC cannot be read and its tile fails.
- Size: 10 MB per photo, at least 64 px on the short side, at most 80 megapixels.
- 2,500 photo uploads per account per day (an abuse ceiling, not a plan limit). Over it: "Too many photos uploaded today. Try again tomorrow." / "Subiste demasiadas fotos hoy. Inténtalo de nuevo mañana."
- A photo that did not finish uploading: "One of your photos didn't finish uploading. Please try again." / "Una de tus fotos no terminó de subirse. Inténtalo de nuevo."
- In a 4K video photos are kept up to 4096 px instead of 2048 px, but no app uploads more than 2048 px today, so this changes nothing yet.
**Status:** LIVE.

#### Photos from My media (`library_media`)
**What it does:** the same as above, with photos you already keep in VideoMK (5.2).
**How you set it:** "My media" in the attach sheet (web, iPhone, Android). API: `library_media`, a list of ids (a library video may be `{id, start, sound}`, see 5.3).
**Limits and interactions:** every id must be yours and ready. The same photo cannot be in both lists. A photo deleted meanwhile: "One of the photos you chose is no longer in your library." / "Una de las fotos que elegiste ya no está en tu biblioteca."
**Status:** LIVE.

### 5.1.2 How many photos: the truth about the limit

Older documents say 100, 60 or 300. The code says:

| Limit | Value | Who it applies to | What happens over it |
|---|---|---|---|
| Technical maximum | **500 photos and videos together** in one video | everyone, staff accounts included | "A video can use up to 500 photos and videos together. Choose 500 or fewer (you picked N)." / "Un video puede usar hasta 500 fotos y videos juntos. Elige 500 o menos (elegiste N)." |
| Plan limit (`photos_per_video_free`, `_pro`, `_max`) | **Free 30, Pro 200, Max 500** | by plan; test accounts marked unlimited only have the 500 | "You can use up to {max} photos in one video. Choose {max} or fewer (you picked {picked}). {plan} lets you use up to {more}." (with videos attached it says "photos and videos together"; Spanish equivalents exist) |

- 30 / 200 / 500 are confirmed as the **code defaults**. Each is a runtime knob (1 to 500): **the stored value is unconfirmed**. The apps read the account's real number from the server (`plan_max_photos`) and show "84 of 200" once you are within a fifth of it.
- Photos and videos share this ONE number. There is no separate limit on videos any more.
- No minimum: one photo is enough.
**Status:** LIVE (PLAN: Pro for more than 30, PLAN: Max for more than 200, by default).

**Price.** Under the price model in the code (`v1`) attachments cost nothing extra. A second model (`v2`) exists: the first 20 photos and videos free, then one credit unit per started block of 7. Which model is live is a runtime knob: unconfirmed here (see the pricing chapter).

### 5.1.3 What VideoMK does with your photos (AUTO)

You do not arrange photos. VideoMK studies them and builds a story:

| Step | What VideoMK decides, and on what basis | What the viewer notices |
|---|---|---|
| Clean copy | Each video gets its own copy; rotated upright, metadata removed. The upload itself is deleted once the video has started. | Nothing. "Try again" can bring the photos back. |
| Order | By capture time when it is known (see 5.1.6); a photo with no time stays next to the one you attached before it. (Knob `timeline_order_on`, default on.) | Things appear in the order they happened, not the order you picked. |
| Reading | Photos are laid on numbered sheets of 10 and a small vision model notes for each: a caption, a recognisable place, the subject (landmark, landscape, city, food, people, pet, indoor, event, document, object, other), whether people are visible, quality (good, ok, poor), near-copies, and a safety flag. | - |
| Repeats | The same picture twice, and burst shots (near-identical, within 2 minutes), count as one moment: the best is shown. | No rows of near-identical photos. |
| Story | A writing model reads your request and the captions (never the pictures) and decides: what the photos are about, the **voice** (first person, "we / I", for your own trip or event; otherwise a narrator), the tone, 2 to 8 chapters, the moments, and what to leave out (duplicate, blurry, off-topic, surplus). If it fails, a mechanical story is used: a chapter per day, 1, 3 or 6 photos per moment. | One story, not a tour of the photos. |
| Layout of each moment | `single` (one photo, full page), `sequence` (2 to 5, one after another), `collage` (3 to 9 together). One photo is always single, two a sequence, more than five a collage. | Full-page photos, short runs, collages. |
| Pace | Seconds of screen per photo decide the mix. **Sparse** (7 s or more each): mostly large single photos, a collage at most one moment in six. **Balanced** (3 to 7 s): about a third singles, sequences of 2 to 4, collages of 4 to 6. **Dense** (under 3 s): collages of 5 to 9 are the main device, about one single in six. | 5 photos in 2 minutes: a calm album. 100 photos in 2 minutes: quick collages. |
| Days and chapters | When at least 70 % of the photos have a date: grouped by day, split at pauses of 3 hours, a moment never mixes days, chapters follow the days ("Saturday 11 April - Paris, France"; weeks when there are more than 8 days). | Day and place titles; chapter cards from 3 chapters. |
| Too many for the length | A video shows about **51 photos per minute** (25 in 30 s, 153 in 3 minutes). Over that, photos are left out: poor quality first, then near-copies, then the middle is thinned evenly; the first and last always stay. Nothing is refused: before you send, the composer shows one line with the length that would fit them all. | Some photos are missing from a short video. |
| Too many moments to narrate | A length can narrate about 9 moments per minute (19 in 2 minutes, 29 in 3, 49 in 5). Neighbouring moments of one day are merged; moments are dropped only when over by more than 15 %. | - |
| Trip length check | If the narration says "eleven days" and the photo dates span six, the number is corrected in code (English and Spanish; days, nights, weeks). | The stated length of the trip is right. |
| Script | The director (the model that writes the script) gets the story and captions and writes one beat (one scene with its line) per moment: short lines of 12 to 20 words when there are many photos, never reading out clothes, colours or poses, never inventing names, places or dates. Pauses of 3 to 6 seconds with only music come every 2 to 4 narrated beats; the video opens with music and the first picture before the voice, and ends on a held picture. | Short lines, room to look, music-first opening. |
| Outside facts | For a personal story from your own photos, web research and encyclopedia notes are skipped (knob, default on). | No travel-guide facts unless you ask. |

### 5.1.4 How photos appear on screen

| Scene (`type`) | What the viewer sees | Options | Who decides |
|---|---|---|---|
| `image` | One photo full frame, slowly zooming in | zoom in (default), out, or a slow pan | AUTO (director) |
| `gallery` | 2 to 5 photos one after another; each appears when the narration reaches it, at least 0.8 s each | - | AUTO |
| `photo_collage` | 3 to 9 photos on one screen, revealed one by one | `mosaic` (one big tile, others around), `polaroids` (white frames on a table), `grid` (equal tiles), `filmstrip` (drifting film strips), `stack` (dropped on one another); optional title and subtitle | AUTO; if the director names none: polaroids for up to 4, grid for 7 or more of one shape, else mosaic |
| `photo_frame` | One standout photo as a designed piece | `polaroid` (default), `matte`, `tilted`, `film`, `pinned`; title, subtitle, date label | AUTO, for one or two photos per video |
| `chapter_card` | A full-screen chapter opener: title, subtitle, day and date, optionally a photo as blurred background | - | AUTO, only with 3 or more chapters |
| Inside another look | If you chose a look (cartoon, whiteboard, a mix), it is kept and your photos go into that look's picture places, whole, with no text over them | - | You choose the look; placement is AUTO |

**Your control:** there is no setting for layouts, order or which photo is the hero. You steer with words only (5.1.8). Per-photo notes ("this is Grandma"), manual order and "always include this photo" are PLANNED, not built.

### 5.1.5 Orientation, cropping and faces (AUTO)

VideoMK has **no face detection** (an owner rule). It protects faces by showing a picture whole when a crop would cut much of it:

- **Landscape video, full-frame photo:** a portrait, square or nearly square photo (width under 1.3 times its height) is shown whole, centred, gently zooming, over a darkened blurred copy of itself. Wider photos fill the frame. A 4:3 photo counts as wide: it fills a 16:9 frame and loses a strip at the top and bottom.
- **Vertical or square video:** the photo is shown whole over the blur unless it already fits; when it is cropped, the crop centres on the busiest part of the picture, leaning to the upper third.
- **Collage tiles:** a tile close to the photo's shape (within 1.3 times) is filled by cropping, leaning to the top; otherwise the photo is whole over blur.
- **Picture places in other looks:** whole, never black bars.

### 5.1.6 Use the time and place of my photos and videos (consent `photo_meta`; request field `media_meta`)
**What it does:** lets VideoMK use when and where each photo or video was taken. With it: photos in clock order, chapters by day with place names, narration like "On Saturday morning...", and the trip-length check.
**How you set it:** one question on the first upload that carries such data, and a switch in Settings (web, iPhone, Android). Stored on the server; you can withdraw it any time.
**Values:**

| Value | What you get |
|---|---|
| Not given (default) | The server drops any time or place your app sent and ignores what My media stored. Photos stay in the order you attached them; no day chapters, no place names, no dates in the narration unless you type them. |
| Given | Your device reads the capture time and the position before removing the metadata. The position is rounded to about 1 km on the device and again on the server, turned into a place name offline ("Paris, France", "near Versailles, France") and then forgotten: only the name and the time stay with the video. Nothing is ever kept inside the picture file. |

**If you say nothing:** OFF. This is the privacy default; the day-by-day photo videos need a yes.
**Limits and interactions:** on Android the system often hides positions, so expect dates for most photos and places for a minority. A malformed time or position is refused as a bad request.
**Status:** LIVE.

### 5.1.7 Safety review of your photos (AUTO)
- In the same reading step, photos showing nudity or sexual content, graphic violence, identity documents, bank cards or screens with personal data, or hate symbols are left out. Ordinary photos of people, children, family and pets are fine.
- The video is made from the rest. You are not told which photos were left out.
- If no photo can be used the request is declined with "None of your photos could be used (reason). Try different photos." (English only.)
- If the reading fails for a sheet, those photos are kept without a safety reading (best effort).
- If every photo is missing through a fault on VideoMK's side, the video fails as retryable and is refunded: "We lost your photos on our side while making this video. This is our fault, not yours. Try again: we bring your photos back where we can."
- Adding a photo to My media does not review it; the review happens each time it is used in a video.
**Status:** LIVE, always on (setting `PHOTO_REVIEW`: on, log only, off; no stage changes it).

### 5.1.8 What your words do when photos are attached

| You write | What happens |
|---|---|
| Nothing, or under 10 characters | Allowed. The request becomes "Tell the story of these photos and videos." / "Cuenta la historia de estas fotos y videos." The web shows three example prompts. |
| What the video is for ("our trip to Lisbon", "a tour of the flat for buyers") | Decides the emphasis, which photos matter, first person or narrator, the tone, the language. |
| "Explain each photo" | The only way to get photo-by-photo narration; the default is one continuous story. |
| A length ("90 seconds", "2 minutos") with length on Auto | That length wins. Without one, Auto gives about 3 s per photo (plus your clips), at least 30 s, rounded up, capped by your plan and balance. |
| "short, quick, brief, teaser, trailer, highlights" / "corto, breve, rápido, resumido" | Auto length x 0.6. |
| "detailed, in depth, full story, complete story" / "detallado, completo, a fondo, largo" | Auto length x 1.5. |
| "no stock", "only my photos" | Not read as a switch. The director is told not to use stock photographs for your own story, but only the settings in 5.7 guarantee it. |

Words cannot override the clock order when most photos are dated.

---

## 5.2 Your My media library

Only what changes a video is listed here.

#### Using library items in a video (`library_media`)
**What it does:** library photos are copied into the video and treated exactly like photos from your device (same review, story and layouts). Library videos follow 5.3.
**How you set it:** "My media" in the attach sheet; select items, or search and select.
**Limits and interactions:** counted in the same per-video total as everything else. A library photo brings its stored date and place name only if you gave the time-and-place consent. Library photos are stored at 2048 px, also for a 4K video.
**Status:** LIVE.

| Feature | Effect on a video | Status |
|---|---|---|
| Search ("beach in Thailand 2024") | None by itself: it helps you select. It understands text, dates and places from your own library; 400 searches a day. The picker offers "Photos from your prompt", which searches with your prompt and preselects the results. | LIVE |
| Use my media automatically (the prompt picks library photos with no selection) | - | PLANNED |
| Collections and automatic collections (by place and month, trips) | None by itself: a way to select. Up to 1,000 collections. | LIVE |
| Duplicates | The library never stores the same file twice: a repeat is skipped and counted ("N were already there"). Inside one video, near-identical shots are also collapsed (5.1.3). | LIVE |
| Storage | Free 2 GB, Pro 100 GB, Max 300 GB. Videos inside it: Free 10 videos / 1 GB, Pro 500 / 60 GB, Max 1000 / 200 GB. A full library refuses new uploads; what is there still works in videos. Up to 2,000 additions a day (5,000 on a paid plan). | LIVE; PLAN: Pro / PLAN: Max for the larger sizes |

---

## 5.3 Your own video clips and recordings

You can attach your own videos to a Create request, from your phone or computer or from My media. VideoMK then does one of four things with each video, depending on its length and on what you ask for.

| Path | When it applies | What happens | Status |
|---|---|---|---|
| Short clip | Video of 20 s or less, or any video sent by an older app | The app cuts the first seconds on your device (15 by default). The clip becomes one scene of a narrated video. | LIVE |
| My media video with a pick | A video stored in My media, 20 s or less, or when long-video understanding is not available | The server cuts a clip from the start point you chose. | LIVE |
| Whole video, understood | Video longer than 20 s | The whole file is uploaded. VideoMK reads it once into a text summary of what is seen and said, and picks the moments to show. | LIVE (prod: unconfirmed for the switch `video_understanding`, on by default) |
| Recording-led edit | You ask to keep your recording and your own voice | Your recording IS the video. No narrator. Subtitles, cuts, titles, a side sketchboard and other layers are added. | LIVE under the same conditions as "whole video, understood" |

Two facts apply to this whole section:

* Production has video upload and long-video understanding switched on in its stage settings. The QA stage's switches are set by a deploy script that is not in the repository, so QA's state could not be confirmed from the code.
* Many switches here are runtime settings that the team can change without a release. This guide gives the default written in the code. Where the live value matters, the item says "prod: unconfirmed".

"Summarize my video" is not a separate mode. It is just one thing you can type. The text summary VideoMK makes of a long video is internal and you never see it.

### 5.3.1 Short clips

#### File formats and size
**What it does:** decides whether your file is accepted as a clip.
**How you set it:** the "Add a video" picker on web, iPhone and Android. API: `POST /users/{user}/video-uploads` with `size_bytes`, `content_type`, `use_audio`, optional `sha256` and `taken`.
**Values:**

| Property | Accepted |
|---|---|
| File type | MP4, MOV, WebM (`video/mp4`, `video/quicktime`, `video/webm`) |
| Video codec | H.264, HEVC, VP8, VP9, AV1, MPEG-4 |
| Picture size | each side 64 to 4096 px, at most 3840 x 2160 pixels in total (so DCI 4K at 4096 x 2160 and 8K are refused) |
| Frame rate | up to 120 fps |
| File size | 150 MB for a clip of up to 10 s, then 15 MB per second (225 MB at the default 15 s, 300 MB at 20 s) |
| Length of the uploaded file | up to 10 minutes |

**If you say nothing:** nothing to choose. VideoMK checks the file.
**Limits and interactions:** the web picker also lets `.m4v`, `.mkv`, `.avi` and `.3gp` files through its first test, but the server refuses anything outside the table. Messages:

| Case | English | Spanish |
|---|---|---|
| Too large | "This clip is still too large after trimming (the limit is {max} MB). Try a shorter or lower-resolution clip." | "Este clip sigue siendo demasiado grande después de recortarlo (el límite es de {max} MB). Prueba con uno más corto o de menor resolución." |
| Unreadable or wrong type | "We could not use that video. Try another one, or record it again." | "No pudimos usar ese video. Prueba con otro, o grábalo de nuevo." |
| Refused by the checks | "We could not use this clip. Please choose a different one." | "No pudimos usar este clip. Elige uno distinto." |

**Status:** LIVE.

#### Seconds used from each clip (`video_clip_seconds`)
**What it does:** sets how much of each short clip exists on the server. The app cuts the FIRST seconds of your video on the device and uploads only that.
**How you set it:** you cannot. It is a server setting that the apps read (`capabilities.video_upload.used_seconds`).
**Values:** 3 to 20 seconds.
**If you say nothing:** 15 seconds (code default; prod: unconfirmed, the live value is a runtime setting).
**Limits and interactions:** 20 s is the most the engine plays of one clip. For a video in My media you can choose where the cut starts (see "Start point and sound"). Videos longer than 20 s are no longer cut on the device where whole-video upload is offered (5.3.2).
**Status:** AUTO.

#### Sound of your clip (`use_audio`)
**What it does:** decides whether the viewer hears your clip's own sound.
**How you set it:** web switch "Use the sound of my videos"; the phone apps send the choice per clip. API: `use_audio: true|false` on the upload, or `sound` in a My media pick. A My media video sent as a bare id has its sound ON.
**Values:**

| Value | What you get |
|---|---|
| `true` | The sound is transcribed and safety-checked. If it passes, it plays at slightly reduced volume and drops under the narrator whenever the narrator speaks, with a short fade at both ends. |
| `false` | A silent clip. |

**If you say nothing:** the app sends its switch state; a bare My media id means sound on.
**Limits and interactions:**
* If the spoken words fail the safety check, the whole clip is refused.
* If transcription fails or the check cannot answer, the picture is kept and the sound is left out. You are not told.
* Music or background noise with no words is kept and mixed low.
* When people speak in a clip and that scene has no narration, the clip plays whole (up to 20 s) so a voice is not cut mid-sentence.
* Your own sound may fill at most 40 % of the video when photos are attached too, and 55 % when there are only videos.
* A clip shown a second time (as a still frame or reversed) is silent.
* The narrator never reads out the description or transcript of your clip. A sentence that copies it is removed automatically.
**Status:** LIVE.

#### What VideoMK looks at in a clip
**What it does:** before a clip can be used, VideoMK checks it and writes a short description for the director (the model that plans the video).
**How you set it:** automatic.
**Values:** not applicable.
**If you say nothing:** always done.
**Limits and interactions:**
* One clean copy is kept: at most 1920 px on the long side, 30 fps, rotation applied, all metadata removed. A small clip is never enlarged.
* Up to 9 frames are read: the first, the last, and the frames around the biggest changes.
* Safety: an outside moderation service and then VideoMK's own vision reviewer. For your own clip an "unsure" reading is allowed; only a confirmed verdict refuses it. The most serious categories also put a strike on the account.
* Description: one line per second and a summary. If no description can be made, the clip is still used and placed by its shape.
* The same file with the same sound choice is never analysed twice. A file that was refused with a confirmed verdict is refused again for 30 days.
* An account on a safety pause cannot add clips.
**Status:** AUTO.

#### How a clip sits in the frame (`fit`)
**What it does:** decides whether your clip fills the frame, is shown whole, or sits in a card.
**How you set it:** automatic. The director proposes and a rule overrides. The only thing you control is the video's shape (16:9, 9:16, 1:1, 4:5).
**Values:**

| Value | What the viewer sees | When |
|---|---|---|
| `fill` | The clip covers the frame, cropped to its shape | Only when the clip is enlarged at most 1.5 times AND the crop loses at most 35 % of the picture |
| `fit` | The whole clip, centred over a blurred copy of itself | The shape is far from the frame's but there are enough pixels |
| `card` | The clip at its own size in a rounded card | Low-resolution clips, which are never blown up |

**If you say nothing:** the rule decides.
**Limits and interactions:** `fill` can cut up to a third of the picture, with no awareness of where people are. See the gaps list.
**Status:** AUTO.

#### Start point and sound of a My media video (`library_media` pick)
**What it does:** for a video stored in My media, chooses where the clip starts and whether its sound is used.
**How you set it:** a start-point picker and a sound choice when you attach a My media video (web, iPhone, Android). API: an entry of `library_media` is an id, or `{id, start, sound}`.
**Values:** `start` 0 to 14,400 seconds; `sound` true or false.
**If you say nothing:** start 0, sound on.
**Limits and interactions:** for a video longer than 20 s that is understood whole (5.3.2), `start` and `sound` are only the fallback if understanding is not available. `sound: false` still matters there: the moments are cut silent and VideoMK ignores what is said. An older app that does not let the server prepare videos after Create gets "That video is still being prepared. Try again in a moment." / "Ese video todavía se está preparando. Inténtalo de nuevo en un momento." or "That video has not been prepared yet." / "Ese video todavía no está preparado."
**Status:** LIVE.

#### Every clip is used, and what happens with too many
**What it does:** guarantees that each short clip you attach appears, and thins them out only when the video is too short to hold them.
**How you set it:** automatic. A longer video holds more.
**Values:** not applicable.
**If you say nothing:**
* Each clip gets a scene. A clip the director left out gets a silent scene of its own, placed right after the narration that talks about what it shows, otherwise in the order you attached it. It is shown for its own length, up to 6 s.
* Clips are kept out of the last third of the video.
* Order follows the time the photos and clips were filmed (on by default); otherwise the order you attached them.
**Limits and interactions:** pictures may fill 85 % of the video's seconds. A photo counts as 1 second, a clip as its own length up to 6 s (its whole length if people speak in it). With photos attached too, clips may take up to half the video. When it does not fit, nobody is refused: clips with near-identical descriptions go first, then the middle is thinned evenly; the first and last always stay. If the director uses the same clip twice, the second use becomes stock footage, unless "own media only" is on.
**Status:** AUTO.

#### Only my own media (`own_media_only`)
**What it does:** makes the video from your photos and clips only. No stock photos or stock footage. A scene that would have been stock becomes your best-matching clip or photo, or a text card.
**How you set it:** API field `own_media_only: true|false`. An account-level default and a stage default also exist (set by the team). See the stock section of this chapter for the form control.
**Values:** `true` on; `false` or absent off.
**If you say nothing:** off, unless the team set a default for your account or the stage.
**Limits and interactions:** a clip shown again stays your own (a still frame, then reversed).
**Status:** LIVE.

### 5.3.2 Whole videos and long-video understanding

#### Videos stored in My media
**What it does:** keeps a video whole in your library so it can be reused and understood.
**How you set it:** add videos in the Media tab.
**Values and limits:**

| Limit | Free | Pro | Max |
|---|---|---|---|
| Number of videos in the library | 10 | 500 | 1000 |
| Space for videos | 1 GB | 60 GB | 200 GB |
| One file | 20 GB and 4 hours, on every plan | | |
| File types | MP4, M4V, MOV, WebM | | |
| Videos added per day | 1000 (an abuse ceiling) | | |

**If you say nothing:** not applicable.
**Limits and interactions:** the same file is never stored twice. Messages: "That kind of video cannot be added. Choose an MP4, MOV or WebM video."; "This video is larger than {max_gb} GB. Try a smaller one."; "This video is longer than {hours} hours. Try a shorter one."; "This video ({size_gb} GB) is bigger than all the video space in your plan ({limit_gb} GB). {plan_name} holds more."; "You have added many videos today. Please try again tomorrow." (Spanish versions exist for all.)
**Status:** LIVE. PLAN limits as in the table.

#### A phone or computer video attached to one request (whole-file upload)
**What it does:** uploads a video longer than 20 s whole, instead of cutting its first seconds on your device. It is stored as a hidden video that does not appear in My media.
**How you set it:** automatic on web, iPhone and Android, where the server offers it (`capabilities.video_upload.whole_file`). A shorter video keeps the clip path, unless your daily clip allowance is used up; then it goes up whole too.
**Values:** not applicable.
**If you say nothing:** automatic.
**Limits and interactions:** 20 GB and 4 hours per file. These hidden videos have their own allowance of 20 GB per account at a time, separate from your library storage. Each is removed 7 days after it was last used. Both numbers are runtime settings (prod: unconfirmed). Keeping such a video in My media afterwards is not built.
**Status:** LIVE where long-video understanding is on.

#### Long-video understanding (`video_understanding`)
**What it does:** for a video longer than 20 s, VideoMK reads the whole file once and writes an internal text summary: what the video is about, and candidate moments of 2.5 to 20 seconds, each with what is seen and what is said. The director then picks moments that suit your prompt, and only those are cut from the original.
**How you set it:** automatic. Your PROMPT steers which moments are picked ("only the goals", "the funniest parts", "summarize this talk"). There are no special trigger words.
**Values:** not applicable.
**If you say nothing:** VideoMK picks the moments that best fit the story it writes.
**Limits and interactions:**
* Needs three things: the stage has the understanding service (production does), the runtime switch is on (default on; prod: unconfirmed), and the app tells the server to prepare videos after Create (current apps do). Otherwise the video is used the old way: its first seconds from your start point.
* Speech is transcribed with words and times. Source up to 4 hours and 20 GB.
* Sharing the screen time: sources share the footage budget by the square root of their length, capped at one hour, so a 2-hour video cannot crowd out forty short clips. At least one moment of each video is shown. If even that does not fit, whole videos are left out, near-duplicates first.
* Waiting: Create waits up to 20 minutes for the reading and up to 10 minutes for the cuts. The app shows "understanding", then "cutting".
* If the reading fails, is slow or is paused, the video is used the old way (first seconds). You get no clear message, only a warning on the video's record.
* If the safety reading refuses a video, or it has been deleted, it is left out and listed as skipped with a neutral reason.
* A My media video that cannot be prepared in 5 minutes is left out and the video is made without it. Only if nothing at all is left does the request fail and refund.
* A moment that cannot be cut is dropped and the video is still made.
**Status:** LIVE (prod: unconfirmed for the runtime switch).

### 5.3.3 Recording-led edit: keep my recording and my voice

Here your recording is the video. The viewer sees your picture and hears your own voice from start to finish. There is no narrator and no script.

#### How VideoMK decides to keep your recording
**What it does:** chooses between a recording-led video and a normal narrated video (called a "story video" in the messages).
**How you set it:** words in the prompt. A model reads your request into a fixed set of typed choices; there is no list of magic phrases. Three form controls also force it: the side-by-side layout, a second voice, and (indirectly) the fields below, which win over what the words said.
**Values:** the reading keeps your recording when you say the recording itself should be the video, or that your own voice should be heard with no narrator, or that you want it dubbed. Examples of wording and what they become:

| You write (any wording with this meaning) | VideoMK reads |
|---|---|
| "keep my recording, my own voice, no narrator" | keep the recording, own voice |
| "add English subtitles" | subtitles in English |
| "dub it in English" | second voice in English |
| "cut the pauses", "remove the ums" | clean cut (with filler sounds) |
| "the best parts in 30 seconds" | highlights, 30 s |
| "my video on one side with a whiteboard" | side-by-side layout |
| "vertical", "for TikTok / Reels / Shorts" | portrait frame |
| "horizontal", "wide", "for YouTube" | landscape frame |
| "green screen" | cut-out by colour key |
| "cut me out of the background" | cut-out of the person |

**If you say nothing:** an attached video is used as material for a narrated story video.
**Limits and interactions:** you cannot send the typed `edit` object yourself through the API; the server discards it and trusts only its own reading plus the form fields. A wish about your own attached material is never refused as "unsupported". If you ask to edit a recording and attach nothing, the answer is "attach it", not "we can't". The decision is made once, at Create, by the same rule the price quote uses.
**Status:** LIVE where long-video understanding is on (the spoken words come from it).

#### When you get a story video instead
VideoMK makes a normal narrated video and shows at most ONE line saying why.

| Situation | Line you see (English) | Spanish |
|---|---|---|
| No video attached | "Attach the recording to keep your own voice." | "Adjunta la grabación para conservar tu propia voz." |
| More than 5 recordings | "Up to 5 recordings can be joined in one video, so a story video was made." | "Se pueden unir hasta 5 grabaciones en un video, así que se hizo un video con historia." |
| A video that was cut on the device (only its first seconds exist) | "To keep the whole recording, add it from My media." | "Para conservar la grabación completa, añádela desde Mis medios." |
| A recording shorter than 3 s | "The recording is too short to keep as the video, so a story video was made." | "La grabación es demasiado corta para ser el video, así que se hizo un video con historia." |
| Total over 12 minutes | "Recordings up to 12 minutes can be kept whole, so a story video was made." | "Se pueden conservar completas grabaciones de hasta 12 minutos, así que se hizo un video con historia." |
| A fixed length shorter than the recording (and no highlights asked) | "Choose Auto to keep the whole recording." | "Elige Auto para conservar la grabación completa." |
| The recording could not be read | "The recording could not be read this time, so a story video was made." | "Esta vez no se pudo leer la grabación, así que se hizo un video con historia." |
| A deck is attached | no line | |
| It is your account's first-video flow | no line | |
| The server cannot hear recordings, or an older app | no line | |

The last three are silent: you get a narrated video and no explanation.

#### Length and price
**What it does:** fixes how long the video is and what it costs.
**How you set it:** automatic; the length control matters only as described.
**Values:** the video is exactly as long as your recording (or the joined recordings). With a highlights cut: the fixed length you chose, else the length you typed, else 40 % of the recordings, held between 20 and 60 seconds, and never longer than the recordings.
**If you say nothing:** the recording's own length.
**Limits and interactions:** the base price is the same as any video of that length. Extras are separate lines and are returned if the extra is not made: the side-by-side layout or pictures over the recording (for example +2 credits for 1 minute, +4 for 3 minutes, +6 for 5 minutes), the cut-out (1 credit per started minute), the second voice (setting `dub_credits_per_minute`: 4 units per started minute on the x10 reference scale, which is 0.4 credit per minute on the scale of 1 written in the code; the total is rounded up once, and the live scale is a runtime setting, unconfirmed). Attaching videos does not add credits under the current pricing model. A separate, cheaper price class for recordings exists in code but is off by default.
**Status:** LIVE.

#### Subtitles on your recording
**What it does:** burns in subtitles made from your own spoken words, timed to them, or a translation of them.
**How you set it:** the normal Subtitles switch (on by default) gives subtitles in the language you speak. In the prompt, ask for a language.
**Values:** the language spoken, or English, Spanish, French, German, Italian, Portuguese, Dutch, Polish, Finnish.
**If you say nothing:** subtitles in the language spoken.
**Limits and interactions:** one subtitle row only. Two lines at most; up to 11 words per subtitle in 16:9, 7 in 9:16, 8 in 1:1 and 4:5; each stays 0.8 to 6 seconds. Names and terms in your prompt are used to correct spellings. Lines you may see: another language asked, "Subtitles in that language are not available yet, so they are in the language spoken."; translation failed its checks, "The subtitles could not be translated, so they are in the language spoken."; nobody speaks, "No speech was found, so there are no subtitles."; "Subtitles could not be made for this video." If the transcript is incomplete or did not pass the safety check, the whole request falls back to a story video.
**Status:** LIVE.

#### Second voice (`dub`)
**What it does:** adds a new voice that speaks a translation of what you say, over your own voice turned down. It is a standard VideoMK voice, not a copy of yours. Subtitles are then in that language too.
**How you set it:** prompt ("dub it in English"), or API field `dub` with a language code or `off`. No control on web or iPhone. Android has a control, but its choice does not reach the server (see gaps).
**Values:** `off`, or one of the nine languages above.
**If you say nothing:** no second voice.
**Limits and interactions:** switched off by default. While off, you get subtitles in that language and the line "A second voice is not available yet; subtitles were added." / "Una segunda voz aún no está disponible; se añadieron subtítulos." Nothing is charged. When on: each sentence is fitted to your timing (spoken at most 1.25 times faster, never slower); a sentence that cannot fit is skipped and your voice stays there; if under 60 % of the speech can be dubbed, the dub is dropped, your voice stays and the credits come back.
**Status:** OFF (code default; prod: unconfirmed, a runtime switch decides). EXPERIMENTAL when on.

#### Cut of the recording (trim)
**What it does:** shortens your recording.
**How you set it:** prompt only, plus the form switch "Trim pauses and fillers" (below).
**Values:**

| Value | What you get |
|---|---|
| clean | Silences of 0.9 s or more are shortened to 0.4 s. With fillers, "um" and "eh" are removed. Cuts fall between words. |
| highlights | The best sentences, chosen by how dense and loud the speech is, their length and whether they end cleanly, played in the original order. |

**If you say nothing:** nothing is cut.
**Limits and interactions:** highlights need a recording of at least 25 s. At most 120 cuts. If the result would be under 3 s, or there is nothing to cut: "There was nothing to cut out, so your recording was kept whole." Up to 5 recordings are joined in the order attached. A cut cannot be combined with pictures or music over the recording.
**Status:** LIVE.

#### Frame shape and crop (orientation, crop)
**What it does:** sets the shape of the video and whether your picture is cropped to fill it.
**How you set it:** prompt words for the shape (see the table above) and for the crop ("fill the frame" / "show it whole"); the form's aspect control.
**Values:** landscape, portrait, square; crop `fill` or `fit`.
**If you say nothing:** a shape named in your words wins; then the form's shape; then the recording's own shape. A side-by-side layout is always 16:9.
**Limits and interactions:** full frame, your picture fills the frame only if it is enlarged at most 1.5 times and loses at most 35 % to the crop. Otherwise it is shown whole over a dark blurred copy of itself. In the side-by-side layout the recording is always shown whole at its own shape. VideoMK never detects faces or frames on heads. HDR recordings are converted to standard range. Output is 30 fps.
**Status:** LIVE.

#### Layout (`layout`)
**What it does:** `split` puts your recording on one side for the whole video and a sketchboard on the other, drawn in step with what you say: one board per idea, each 8 to 25 seconds, with a headline from your own words and subtitles under your picture.
**How you set it:** Video settings, "Layout": Auto or "Video beside the sketchboard" ("Vídeo junto a la pizarra") on web, iPhone and Android, shown only with a video attached and the sketchboard in the video. API `layout: "auto"|"split"`. Prompt: say which side, or just "side by side".
**Values:**

| Value | What you get |
|---|---|
| `auto` | VideoMK chooses (full frame unless your words ask otherwise) |
| `split` | Recording on the left unless your words say right; board look paper (default), night or neon from your words |

**If you say nothing:** `auto`.
**Limits and interactions:** costs extra credits. Choosing it also makes the video recording-led. Needs a recording of at least 6 s with speech and 16:9 on offer; else "The sketchboard beside your recording needs a landscape video with speech to explain, so your recording was kept whole." and the extra credits come back. No pictures are laid over the recording in this layout. Without a video attached the choice is ignored: "The cut-out, the side-by-side layout, the second voice and the voice polish need your own video, so they were not used." Any other value is refused: `'layout' must be one of: auto, split`.
**Status:** LIVE.

#### Person cut-out (`cutout`)
**What it does:** removes the background behind you, so you stand on black beside the sketchboard (which then defaults to the neon look).
**How you set it:** Video settings, "Person cut-out" ("Recorte de la persona"): Off / Key / Person, on web, iPhone and Android. API `cutout`. Prompt: "green screen", "cut me out of the background".
**Values:**

| Value | Label EN / ES | What you get |
|---|---|---|
| `off` | Off / Sin recorte | Your video as it is |
| `key` | Key / Croma | A green or blue screen behind you is removed. The colour is read from the corners of the first frame. |
| `person` | Person / Persona | You are cut out of any background. Hair edges are weak. |

**If you say nothing:** `off`.
**Limits and interactions:** costs extra credits. Only made on the side-by-side layout; alone it is ignored: "The cut-out is made on the side-by-side layout, so it was not used." If `person` is switched off by the team, you get the plain panel, a line saying so, and no charge. If it fails while rendering, you get the plain panel and the cut-out credits back.
**Status:** LIVE; `person` is EXPERIMENTAL.

#### Polish my voice (`voice_polish`)
**What it does:** cleans your sound: removes rumble and mains hum, reduces room noise, adds a little warmth and presence, evens the level and softens harsh "s" sounds.
**How you set it:** switch "Polish my voice" ("Mejorar mi voz") on web, iPhone and Android, shown only with your own video attached and its sound on. API `voice_polish: "on"|"off"`.
**If you say nothing:** off.
**Limits and interactions:** free. Applied only when the video keeps your recording; your words alone never turn it on. If it fails you get the unpolished sound. A true/false value is refused; only `"on"` and `"off"` are accepted.
**Status:** LIVE, EXPERIMENTAL label (the web, iPhone and Android all show "Experimental" next to Polish my voice; confirmed in the three clients).

#### Trim pauses and fillers (`voice_polish_tighten`)
**What it does:** asks for the clean cut with fillers (see "Cut of the recording"). It changes what is said.
**How you set it:** sub-switch under "Polish my voice" ("Quitar muletillas y pausas largas"). API `voice_polish_tighten: "on"`, only together with polish.
**If you say nothing:** off.
**Limits and interactions:** free. A highlights cut asked in your words is kept as it is.
**Status:** LIVE.

#### Soften skin (`soften`)
**What it does:** gently smooths skin texture and evens skin tone on your recording. Eyes, lips, teeth and hair are left alone. No face model is used.
**How you set it:** switch "Soften skin" ("Suavizar piel") with your own video attached. API `soften: "on"`.
**If you say nothing:** off.
**Limits and interactions:** free. Strength is fixed at "natural". Applied only when the video keeps your recording.
**Status:** EXPERIMENTAL.

#### Pictures, music and "start with the best moment" (`cold_open`)
**What it does:** an edit step adds pause cuts, titles, chapter names in the share text, a music bed, and pictures shown over your recording while your voice continues. `cold_open` opens the video with its best moment.
**How you set it:** prompt ("add pictures that show what I explain", "add music"); form switch "Start with the best moment" (API `cold_open: true`); Music = Off refuses the music.
**If you say nothing:** none of it.
**Limits and interactions:** only with exactly one recording, no cut, no second voice and no narrator. Pictures cost the extra-scenes credits. When this step is switched off, or the conditions are not met: "Your recording was kept with your own voice; music and pictures over it are not available yet." A narrator speaking alongside you is not built; asking for one gives the same line.
**Status:** LIVE (on by default; prod: unconfirmed, two runtime switches).

#### Colour (grade) and on-screen text (overlays)
**What it does:** corrects the colour of your recording and draws text over it.
**How you set it:** prompt only.
**Values:**

| Item | Values |
|---|---|
| Colour | auto (a small measured correction, none if the footage is already good), none (as shot), warm, cool, punchy, faded |
| Text | up to 6 items: lower third (name and role, 60 characters), title (110), callout (40), each with the start and end time you say |

**If you say nothing:** auto colour, no text.
**Limits and interactions:** each text shows for 1 to 12 seconds, 4 s if you give no end.
**Status:** LIVE.

#### What a recording-led video never has
No generated narration. No music or sound effects unless the edit step adds a bed. Photos attached to the same request are not used: "The video is your recording; the photos were not used." / "El video es tu grabación; las fotos no se usaron." The cover is a frame of your recording.

### 5.3.4 Counts, daily limits, costs and switches

| Item | Free | Pro | Max | What happens at the limit |
|---|---|---|---|---|
| Photos and videos together in one video | 30 | 200 | 500 | "You can use up to {max} photos and videos together in one video. Choose {max} or fewer (you picked {picked}). {plan_name} lets you use up to {more}." |
| Hard ceiling for any account | 500 | 500 | 500 | "A video can use up to {max} photos and videos together. Remove some and send it again." |
| New clip analyses per day | 3 | 10 | 25 | "You have added today's video clips. {plan_name} allows more. They come back tomorrow." A reused clip does not count. |
| Analysis spend per account per day | USD 0.50 | USD 2 | USD 5 | New analyses wait until 00:00 UTC: "Daily video upload limit reached. It resets at 00:00 UTC. Your videos are saved and will be read tomorrow." |
| Recordings joined in a recording-led video | 5 | 5 | 5 | story video |
| Recording-led length | 3 s to 12 min in total | | | story video |

The old limits of 6 clips per video and 5 seconds per clip no longer exist.

Other limits and switches (all AUTO; the numbers are runtime settings, prod: unconfirmed unless stated):

* Analysis spend for all accounts per day: USD 5 by default. When reached: "Adding video clips is paused for a while. Photos still work."
* Understanding spend on production: USD 5 per day for everyone, USD 3 per account per day; results are reused for 30 days.
* Kill switches the team can use: pause all clip uploads; retire the short-clip path (My media videos keep working); switch off long-video understanding; switch off the person cut-out, the second voice, voice polish, tighten, soften, and the edit step.
* Unused clip files are deleted after 14 days. Your original upload on the clip path is deleted right after it is read.
* All three plans may attach videos.
* Costs VideoMK records per video: the analysis of each clip is charged to the first video that uses it, later videos carry nothing; the understanding of long videos is charged once to the video that started it. Speech-to-text of your clips is inside those two figures. (A separate figure covers dictating your prompt, which is not about clips.)
* Capture time and place name of a clip are kept only if you allowed photo dates and locations. Coordinates are never kept.

---

## 5.4 Presentation decks and documents

You can attach two kinds of file that are not pictures. They share one upload flow and one server switch, but they make very different videos.

* **A deck** (PowerPoint or a slide-shaped PDF). Your slides are SHOWN, in order, exactly as you designed them, and a narrator explains each one. A deck is its own kind of video: no photos, no clips, no stock footage, one look.
* **A document** (Word, text, Markdown, RTF, or a PDF that reads as text). It is never shown. It is what the video SAYS: your script, or your notes. The video itself is an ordinary VideoMK video, so photos, stock and every look still work.

**Status of the whole section: LIVE.** One server switch (`deckToVideo`) turns on decks and documents together. It is on in the production settings in the repository and on in QA. Two cautions: QA's switch is passed by a deploy script that lives outside the repository, and the repository cannot prove which converter image is deployed (the document reader and the newer fonts need a rebuilt image). No plan (Free, Pro, Max) has its own deck or document limit; the plan's usual limits on length and resolution apply.

The apps show these features only when the server lists them (`deck` and `documents` in the capabilities answer). Where the switch is off, uploading answers "Decks aren't available yet." / "Las presentaciones aún no están disponibles."

Where you attach: the one attach control in Create. The web routes each file by its type. iPhone and Android have the deck and the document flow in their code; whether the store builds carry the document part is unconfirmed.

### 5.4.1 Uploading and preparing a file

A file is uploaded and prepared BEFORE you create the video. Nothing is charged for uploading, preparing, or any refusal at this stage. When it is ready you see, for a deck, "12 slides, about 4 min" and the credits; for a document, its words and pages.

#### File formats (`format`)
**What it does:** decides whether VideoMK can open the file and which kind it is.
**How you set it:** by the file you pick. API: `POST /users/{user}/decks` with `format` and `size`, then `.../process`, then poll `GET .../decks/{id}`.
**Values:**

| Format | Treated as |
|---|---|
| `pptx` | Always a deck |
| `pdf` | A deck or a document: VideoMK reads it first and decides (see 5.4.2) |
| `docx`, `txt`, `md`, `rtf` | Always a document |

**If you say nothing:** there is no default; the file type decides.
**Limits and interactions:** the real type is read from the file's first bytes, not from its name. A PDF renamed `.pptx` is refused: "We can only use PowerPoint (.pptx) and PDF files." Old `.ppt` / `.doc` files and password-protected files are refused: "This file is password protected or in the old .ppt format. Save it as .pptx or PDF without a password and try again." Not accepted at all: `.pptm`, `.ppt`, `.pps`, `.key`, `.odp`, `.doc`, `.odt`, `.pages`; the web recognises them and tells you to export as .pptx, .docx or PDF.
**Status:** LIVE.

#### Size, slide and page limits
**What it does:** caps what you can upload. The same for every plan.

| Limit | Value | What you are told when over it |
|---|---|---|
| Deck file (pptx, and every PDF) | 50 MB | "This file is too large. Decks can be up to 50 MB." / "Este archivo es demasiado grande. Las presentaciones pueden pesar hasta 50 MB." |
| Slides in a deck | 60 | "This deck has too many slides. The limit is 60." / "Esta presentación tiene demasiadas diapositivas. El límite es 60." |
| Text document file (docx, txt, md, rtf) | 20 MB | "This file is too large (limit 20 MB, 200 pages, about 300,000 characters). Send a shorter part." |
| Document pages | 200 (a PDF's real pages; other files are counted at 450 words a page) | same message |
| Document text | 300,000 characters | same message |
| Documents per video | 1 (a deck plus a document counts as 2) | "'documents' must be a list of at most 1" (English only) |
| Uploads per day, per person | 10 decks or PDFs, 40 text documents, 60 prepare calls | "Too many decks uploaded today. Try again tomorrow." / "Subiste demasiadas presentaciones hoy. Inténtalo de nuevo mañana." |
| Upload link | valid 15 minutes | upload again |
| Prepared file | kept 2 days, then gone | "We couldn't find that deck. Please upload it again." / "No encontramos esa presentación. Súbela de nuevo." |
| Preparing time | up to 4 min converting and 3 min drawing; after 10 minutes it is reported failed | "This deck took too long to process. Try a smaller deck or fewer large images." |
| Archive safety | 4,000 parts, 500 MB unpacked, 120 MB a part | "We couldn't accept this file because it looks unsafe." |

**Status:** LIVE.

#### Safety cleaning of the file
**What it does:** VideoMK opens your file only inside a sealed converter with no internet access. Before it draws the slides it removes every external link (hyperlinks, linked pictures, remote templates) and embedded spreadsheets.
**How you set it:** automatic.
**What you will notice:** hyperlinks do nothing. Charts are drawn from the values saved in the deck. Hidden slides are left out. Embedded audio and video are ignored. Files with macros, ActiveX, embedded programs, or PDFs with scripts or attachments are refused: "This file contains macros or embedded programs, which we don't accept. Save a copy without them." Your original file is deleted as soon as it has been read. The slide pictures are deleted from the upload area when the video starts; a copy stays with the video.
**Status:** AUTO.

#### How slides are drawn, and the "may not look exactly like PowerPoint" warning (`fidelity`)
**What it does:** each slide becomes one picture, 2560 pixels wide. A .pptx is converted with LibreOffice, not PowerPoint, so the look can drift. A PDF is drawn directly and looks exactly as exported.
**How you set it:** automatic. You choose only which file you upload.
**What you get:**

| You upload | Look | What VideoMK can read |
|---|---|---|
| `.pptx` | Close to PowerPoint; a missing font is replaced by a similar one | Titles, text, speaker notes, chart data, tables, picture descriptions |
| PDF exported from PowerPoint | Exact | Page text only (no notes, no chart data, no table structure) |

**The warning:** for a .pptx only, VideoMK checks without any AI whether a font is missing, a word broke in the middle, or text touches the slide edge. If so the ready card says: "This deck may not look exactly like PowerPoint (font X is missing). For the exact look export it as PDF from PowerPoint and upload that. Animations are not included." It never blocks.
**Limits:** animations, builds, transitions and slide timings are never played. Every slide appears in its final state, so a "reveal the answer" slide shows the answer from the start.
**Status:** LIVE (warning) / AUTO (drawing). Click-by-click animations: PLANNED (a reader for them exists but is not connected).

#### What VideoMK reads from each slide, and the slide's role
**What it does:** from a .pptx: the title, up to 40 text blocks, speaker notes (first 4,000 characters), tables (30 by 12 cells), chart data (8 series, 40 points), picture descriptions. From a PDF: each page's text; the first line is the title. Each slide then gets a role, which decides how much time it gets and whether it may be skipped.

| Role | When |
|---|---|
| `chart`, `table` | The slide has one |
| `title` | First slide with little text |
| `section` | A section layout, or under 40 characters and no picture |
| `closing` | Last slide saying thank / thanks / gracias / merci / danke / obrigad / grazie / questions / preguntas |
| `agenda` | Title says agenda / outline / contents / índice, within the first 3 slides |
| `comparison` | A two-column or comparison layout |
| `image` | Pictures and under 160 characters |
| `picture` | A PDF page with no readable text |
| `content` | Everything else |

**Status:** AUTO.

### 5.4.2 Deck or document: the role of your file

#### Role (`documents[].role`; the older `deck` field)
**What it does:** decides whether the file is shown as slides (`deck`) or read as words (`reference`).
**How you set it:** web: the chip on the attached file ("Use as slides", or "Use the text as the script and the photos as pictures"). API: `documents: [{id, role, mode}]` on create and on the price quote; `deck: "<id>"` still works and means role `deck`. Automatic otherwise.
**Values:**

| Value | What you get |
|---|---|
| `auto` | VideoMK decides (below) |
| `deck` | Slides on screen, narrator explains them (5.4.3) |
| `reference` | A normal video told from the text (5.4.4) |

**If you say nothing:** `auto`, decided by VideoMK with fixed rules and no AI. A .pptx is a deck. Word, text, Markdown and RTF are documents. A PDF is scored: wide pages +3, tall pages -3; 80 words or fewer a page +2, more than 180 -3; made by PowerPoint, Keynote, Google Slides, Impress or Beamer +3; made by Word, Writer, Pages, LaTeX or Google Docs -2; mostly short lines +1. Score 4 or more: deck. Score -3 or less: document. In between: document. More than 60 pages: always a document.
**Limits and interactions:** forcing `deck` on a file with no slide pictures is refused: "This file has no pages we can show as slides. We will use it as the script." Forcing `reference` on a scanned PDF is refused: "This PDF is a picture of text, so we cannot read it yet. Export it with text from Word or Pages, or paste the words in the box." There is no text recognition for scans. A wide scanned PDF is treated as slides; a tall one is refused. On the web, "Use as slides" appears only when the PDF has 60 pages or fewer and no photos or deck are attached. A wrong role or mode value in the API gets an English-only error.
**Status:** LIVE.

### 5.4.3 A deck video

#### Your request text with a deck (`prompt`)
**What it does:** it only steers audience and tone ("for executives", "for students"). It cannot add facts and cannot change the look.
**How you set it:** the prompt box (web placeholder: "Optional. Who is it for?").
**If you say nothing:** VideoMK uses "Explain this presentation clearly for a general audience." (always in English, even in a Spanish app).
**Limits and interactions:** only the first 600 characters are used. Two kinds of words do change the result: a language request (see Language below) and a length. Asking for stock footage, another look or characters has no effect.
**Status:** LIVE.

#### Length of a deck video (`target_minutes`)
**What it does:** sets how long the narrator talks over your slides.
**How you set it:** the length control (the web preselects a "Suggested" chip and shows the credits of each other length); API `target_minutes`.
**If you say nothing:** VideoMK suggests **20 seconds per slide**. Agenda, section and closing slides count about a third. The result is rounded to 15 seconds, never under 30 seconds, never over 12 minutes. Six content slides: 2:00. With about 36 content slides or more you reach 12 minutes, so a 60-slide deck gets 12 seconds a slide.
**Limits and interactions:** a length you choose wins; the narration is condensed or expanded to fit. A suggested length longer than your plan allows is shortened to the plan's longest video, never refused (with Auto length it is also shortened to what your credits pay). A length YOU chose that is over your plan is refused as for any video. Inside the video, time is shared by content: slides with more text, notes, a chart or a table get more words. A script that comes out under about 78 % of the needed words is rewritten once, longer; a script that is too long is not cut.
**Status:** LIVE.

#### One slide, one step of narration
**What it does:** every usable slide is shown once, in slide order, while the narrator explains it. A dense slide may get two steps in a row about different parts. An agenda, section, title, picture-only or thank-you slide may get one short sentence or be skipped. Decks over 15 slides are written in parts of 15, each continuing from the last.
**How you set it:** automatic. Speaker notes are your lever: the writer uses them to decide what to stress.
**What you hear:** an explanation, never the bullets read aloud. Never "slide 3" or "the next slide". The opening says what the deck is about and why it matters, with no "welcome to this presentation". Charts: the trend and the number that proves it. Tables: the row or column that matters. The ending is the takeaway or the decision asked for, with no thanks and no recap. Every number, name and claim must come from your slides, notes, chart or table data, or your request; a check rewrites anything else. Numbers may be rounded in speech.
**If the writer misses a slide:** it is narrated from its own words, or from what the picture shows, or with the line "Here is the next part of the presentation, shown on screen." (English and Spanish only).
**Status:** AUTO.

#### The slide on screen and the camera
**What it does:** the slide is shown whole, never cropped, over a blurred, darkened copy of itself, so there are no black bars in any shape.
**How you set it:** automatic.
**What you see:**

| Case | Motion |
|---|---|
| The narration is about the whole slide | A very slow push in, 3.5 % over the step |
| The narration is about one region (a chart, a column, a callout) | After the first fifth of the step (at most 1.8 s), a push of at most 8 % toward it, and the rest of the slide dims to half (a spotlight). The whole region stays in view |

A small vision model looks at the slides and marks up to 3 regions per slide; the writer uses at most one per step. Regions under a tenth of the slide or over four fifths are ignored. If that reading fails, the video is still made, without spotlights. Bullets cannot appear one by one.
**Status:** AUTO.

#### Shape of a deck video (`aspect`)
**What it does:** all four shapes work. In vertical and square shapes a wide slide is small, with blurred space above and below.
**How you set it:** the format control. The web switches to 16:9 when you attach a deck, and for other shapes shows "Slides are wide. In this format they appear smaller, with blurred space around them. Landscape fits them best." with a "Use landscape" button. It is a hint, not a block.
**Status:** LIVE.

#### Theme, music, voice, captions (`theme`)
**What it does:** the theme tints the blurred backdrop and the captions.
**Values:** `midnight`, `paper`, `sunrise`. **If you say nothing:** `midnight`.
**Interactions:** the writer may pick a music track from the same library as any video. Voice, captions, watermark and resolution work as in any video (see their chapters). A deck video never contains stock photos, stock clips, or generated pictures or clips.
**Status:** LIVE.

#### Language of a deck video (`language`)
**What it does:** sets the language of the narration, the subtitles and the voice. Your slides are never translated.
**How you set it:** the language setting; or words in the prompt; or automatic.
**Order of decision:** 1. the language you set (not `auto`); 2. a language your prompt explicitly asks for; 3. the language of the deck's own words (first six slides); 4. your app language; 5. English.
**Prompt words that count:** a language name after "in" (or its equivalent) in a sentence about telling the video: "narration in English", "en inglés", "auf Deutsch", "po angielsku", "englanniksi", in any of the nine languages. A very short prompt ("in English please") is enough. "The slides are written in Spanish" is not a request. The last request wins.
**Limits and interactions:** when the narration differs from the slides, the price quote adds one line such as "Narration in English, your slides stay in Spanish" (English and Spanish). A deck clearly written in a language VideoMK does not offer (outside en, es, fr, de, it, pt, nl, pl, fi) is refused, but only if you neither set nor asked for a language; if you did, it is narrated in that language.
**Status:** LIVE.

#### Safety check of a deck
**What it does:** the deck's text and your prompt go through the same safety check as any request. A stop gives "We can't make a video from this deck." / "No podemos hacer un video con esta presentación." This happens after Create, while the video is being planned.
Single slides showing nudity, graphic violence, identity documents, bank cards, screens of personal data or hate symbols are left out: not shown, not narrated. If more than half the slides are left out, or nothing usable remains: "We couldn't make a video from this deck. Try a different one." / "No pudimos hacer un video con esta presentación. Prueba con otra." Instructions written inside a slide are treated as content and never obeyed.
**Status:** AUTO.

#### Price and "Try again" for a deck video
**What it does:** a deck video costs the usual credits for its length (the 4K multiplier applies). The number of slides adds nothing. The ready card shows the credits of the suggested length.
**Limits:** a deck video cannot be retried. The deck is used up when the video starts, so "Try again" is not offered and the API answers `deck_used`. You upload the file again.
**While it is made** you see "Reading your slides." then "Writing the narration."
**Status:** LIVE.

### 5.4.4 A document video (your script or your notes)

#### How the text is used (`documents[].mode`)
**What it does:** decides whether the narrator follows your text as written or tells the story from it.
**How you set it:** the chip on the attached text, "How should we use it?": "Use as script" / "Use as notes" (web; also in the iPhone and Android code). API `mode`. Or words in the prompt.
**Values:**

| Value | Label | What you get |
|---|---|---|
| `verbatim` | Use as script | "We narrate it as written. Your photos are the pictures." The writer is told to keep your sentences, wording and order, and add nothing |
| `brief` | Use as notes | "We tell the story from it. Your photos are the pictures." Your text is the only source of facts; it is restructured, shortened or expanded to the length; names, numbers and quotes stay exact |
| `auto` | (nothing chosen) | Script if your prompt asks for it, otherwise notes |

**Prompt words that choose script:** English: "read it", "read this", "read the text / script / document", "word for word", "as written", "as is", "use my script / text", "narrate my text / script". Spanish: "léelo", "lee el / mi texto / guion", "tal cual", "palabra por palabra", "usa mi guion / texto", "narra mi texto / guion". No other languages. A choice on the chip beats the words.
**If you say nothing:** notes (`brief`), decided by VideoMK. The quote tells the app which mode was chosen and why.
**Limits and interactions:** script mode is an instruction to the writer, not a guarantee; nothing checks the narration word for word. Only the first 36,000 characters (about 6,000 words) are read; the rest is not used. Your own request text stays above the document and wins over anything inside it; the document cannot change settings, voice, length, price or safety rules. The rest of the video is a normal one: any look, your photos, stock.
**Status:** LIVE.

#### Request text with a document (`prompt`)
**If you say nothing:** "Make a video that tells the story in the attached text." / "Haz un video que cuente la historia del texto adjunto." If the file turns out to be a deck, the deck default is used instead.
**Status:** LIVE.

#### A long paste becomes an attached text (`paste_to_file_chars`)
**What it does:** on the web, pasting plain text longer than the server's threshold (`paste_to_file_chars`) attaches it as a text file ("pasted-text.txt") instead of filling the box: "Your text was long, so we attached it. Write your own instruction in the box if you like." You can preview and edit it.
**Limits:** only where documents are offered. The threshold value is covered in the prompt chapter.
**Status:** LIVE on web.

#### Price of a document
**What it does:** the first 10 pages are free; after that, 1 credit per started 10 pages (6 pages: 0; 100 pages: 9; 200 pages: 19), on top of the video's own credits. Only documents, never decks.
**Limits and interactions:** changing the role or mode after the quote makes the price be reviewed again (`price_changed`). The web shows "Document: N pages, C credits for the pages after the first 10".
**Status:** LIVE.

#### Safety check of a document
**What it does:** before anything is charged, the text goes through the safety check (all of it when short, otherwise eight samples). A stop refuses the request.
**Limits:** if the text is no longer there when the video is planned (older than 2 days, or unreadable), the video is made from your prompt and photos alone, and you are not told.
**Status:** AUTO.

### 5.4.5 Messages you may see

All in English and Spanish. Deck: too large, too many slides, unsupported type, damaged ("Try saving it again as .pptx or PDF."), password or old format, macros, "This deck has no slides we can use.", looks unsafe, took too long, "We couldn't turn this deck into pictures. Try exporting it as PDF.", "Your deck is still being prepared. Try again in a moment.", not found, not available, too many today. Document: too large, picture of text, "We found no text in this file.", password, scripts, unsafe, damaged, "We cannot open this type. Save it as Word (.docx) or PDF and try again.", cannot be shown as slides.

Evidence: notes/E_part_decks.md

---

## 5.5 Where pictures come from when you bring none (stock and VideoMK's own libraries)

When a scene needs a photograph or a moving clip and you did not attach one, VideoMK finds it. The director (the model that writes the script and picks a scene for each sentence) writes a short search phrase for the scene. A later step searches, lets a small vision model look at the candidates, and keeps one or none. You do not pick sources; you steer with the subject you name and with the settings in 5.7.

Two things to know first:

* **Production and QA do not behave the same today.** Three server switches are ON by default on QA and OFF by default on production: the new picture search (`sourcing_v2_on`), the "never a bare text card" repair (`media_invariant_on`) and backgrounds under text scenes (`text_backdrops_on`). A stored server setting can override each default; the stored production values are not in the code, so every such item below says "prod: unconfirmed".
* **Nothing here costs you credits.** Searches are free. The small model checks cost VideoMK well under one US cent per video.

### The order VideoMK tries for one still picture

#### Picture search order
**What it does:** decides which photograph a picture scene shows.
**How you set it:** automatic.
**Values:**

| Step | What is tried | When |
|---|---|---|
| 1 | Your own photo, if the scene names one | always; no search, no credit line |
| 2 | Nothing at all | when "Only use my media" is on (5.7) |
| 3 | A picture a person picked in the editor | only after an edit |
| 4 | VideoMK's own image library | where the library is deployed (below) |
| 5 | A picture made on demand, started in the background | PLAN: Max, see 5.6 |
| 6 | Stock search (legacy or new, below) | always |
| 7 | If the made-on-demand picture arrived in time and fits, it replaces the stock photo | PLAN: Max |
| 8 | Nothing found: see 5.8 | |

**If you say nothing:** this order, every time.
**Limits and interactions:** a gallery scene (2 to 6 photos in one scene) searches each photo the same way, four at a time; photos that find nothing are dropped, and a gallery with none left is treated as "nothing found".
**Status:** AUTO, LIVE.

#### Legacy stock photo search (Openverse, then Unsplash)
**What it does:** looks for one licensed photograph in Openverse (an index of openly licensed pictures, which includes Wikimedia Commons) and, only as a last resort, Unsplash.
**How you set it:** automatic.
**Values:**

| Rule | Value |
|---|---|
| Licences accepted | CC0, public domain, CC BY, commercial use allowed. Never share-alike, non-commercial or no-derivatives |
| Size and shape | at least 1600 px wide, landscape (width at least 1.3 x height) |
| Adult content | filtered at the source (Openverse "mature off", Unsplash strictest filter) |
| Candidates | up to 12 kept, the checker sees the first 6 that load, at most 3 from Wikimedia |
| Unsplash | looked at only when nothing from Openverse suits, because Unsplash requires its credit on the frame |
| Stored size | at most 2800 px; 4400 px for a 4K video |

**If you say nothing:** this is what production uses by stage default.
**Limits and interactions:** a search that fails is retried up to 3 times; if the source's firewall refuses a word, the search is asked again with one word less; a search of more than 3 words that finds nothing is retried with its first 3 words. The candidate pool can be raised to 10 by a server knob (`stock_photo_pool`).
**Status:** AUTO. LIVE on production (stage default; prod: unconfirmed if a stored value turned the new search on).

#### New picture search, "sourcing v2" (`sourcing_v2_on`)
**What it does:** looks in more places, in a fixed order, and prefers a real photograph of the exact thing named.
**How you set it:** automatic; a server knob only.
**Values:**

| Order | Source | Used for |
|---|---|---|
| 1 | Wikipedia and Wikimedia Commons | the NAMED thing in the scene (a place, a mission, a person). A living person only when the narration names them |
| 2 | Public-domain archives: NASA, Library of Congress, Smithsonian | space and science; history before 1990; culture. Smithsonian needs a free key that is optional and may be absent |
| 2b | A second try on Wikipedia with a shorter name or the video's main topic | when nothing was accepted so far |
| 3 | Openverse with looser filters | long side at least 1400 px; vertical videos accept portrait pictures, portrait first; up to 3 wordings |
| 4 | Unsplash | last resort |
| 5 | A "second choice" | a diagram, map, drawing, or a photo of the right kind of thing but the wrong place or period. Used only when nothing exact exists; shown once, never reused as a background |

**If you say nothing:** ON on QA, OFF on production (stage defaults).
**Limits and interactions:** at most 4 checker calls per picture, plus one when a group from the archives was shown and one more when a second-chance group of related pictures is shown: 6 at most (confirmed in code). Pictures whose own title says diagram, chart, map or engraving go behind photographs. A picture whose title names another mission number, year, ship or event than the narration is never used. CC BY-SA pictures stay excluded unless the knob `sourcing_allow_by_sa` is turned on; it is OFF everywhere pending legal advice.
**Status:** QA ONLY (prod: unconfirmed; the stored knob decides).

#### The photo checker
**What it does:** a small vision model sees up to 6 thumbnails with the narration and the intended subject. It picks one or rejects all.
**How you set it:** automatic.
**Values:** it rejects visible text, logos, watermarks and brand names; identifiable private people as the main subject; graphic or sensitive content; a subject that does not match ("a generic or misleading image is worse than none"). With the new search it also demands the right place, period, year and name, and prefers a photograph to a drawing.
**If you say nothing:** always on.
**Limits and interactions:** if the check cannot run, no picture from that group is used. One exception in the legacy search: a single remaining candidate in the last group is used without a check.
**Status:** AUTO, LIVE.

### Stock video clips

#### Stock clips (b-roll)
**What it does:** plays short real footage, silent, behind the narration. A scene can also be a montage of 2 to 4 short clips with a 0.2 s dissolve between them.
**How you set it:** automatic. The director uses clips for generic things that move (places, nature, animals, work, weather), never for a named person, place, brand or event, and never for a number or an idea. It aims at about one scene in three, never every scene.
**Values:**

| Source | State |
|---|---|
| Pixabay | on, both stages |
| NASA Image and Video Library | on, both stages; at most 4 per search; interviews and press events skipped |
| Wikimedia Commons | on in production (needs a contact address in VideoMK's request header, which production sets); QA: unconfirmed |
| Pexels | OFF: no key exists on either stage (Pexels has paused new keys) |
| VideoMK's own clip library | searched first where clips on demand is deployed (5.6) |

**If you say nothing:** clips appear when the topic is visual.
**Limits and interactions:**
* Source footage must be at least 3 s, at most 70 MB, and cover at least 75 % of the scene. A clip plays once and is never looped; a slightly short clip holds its last frame. A clip is at most 20 s.
* A clip scene with more than 36 words of narration becomes a photograph.
* Topics about current events (when VideoMK had to research the live web) get no stock clips at all; those scenes become photographs. Your own clips are not affected.
* Two checks: the checker picks from up to 12 poster frames, then 3 frames of the footage really shown are scored 0 to 10 and the clip is used only at 7 or more. Up to 3 candidates are tried. If nothing passes, the search is reworded once into plain stock-library words and tried again.
* Shape: a landscape video takes only landscape footage. Vertical and square videos take any footage, true shape first; landscape footage is cropped (centre, slightly above the middle).
* Size: 720p working copies; 1080p for a 4K video. In a 4K video, small footage plays in a window instead of being blown up.
* Commons clips: CC0, public domain or plain CC BY only.
* Server knobs can widen the pool (12 to 24), the tries (3 to 6) and lower the pass score to 5 or 6.
**Status:** AUTO, LIVE.

### Credits and licences

#### Credit lines (not switchable)
**What it does:** shows who made a picture or clip, and lists full attributions in the video's description.
**How you set it:** automatic; you cannot turn credits off. Removing stock (5.7) removes them.
**Values:**

| Media | On-screen line |
|---|---|
| Unsplash photo | `Photo: <name> / Unsplash` |
| Openverse, Commons, archive photo | `Photo: <name> (<licence>)` |
| Pixabay / Pexels clip | `Video: <name> / Pixabay` (or Pexels) |
| NASA clip | `Video: NASA` |
| Commons clip | `Video: <name> (<licence>)` |
| VideoMK library clip (AI-made) | `Video: VideoMK library` |
| VideoMK library picture (AI-made) | no line |

**If you say nothing:** credits are drawn; the description gets an "Image credits:" block in the video's language (10 languages) and then "Sources:".
**Limits and interactions:** a montage joins the names, cut at 90 characters. VideoMK library pictures are left out of the description credits.
**Status:** AUTO, LIVE.

### VideoMK's own libraries

#### Image library (AI pictures in a house style)
**What it does:** before any stock search, VideoMK looks in its own library of AI-made pictures (one centred subject, calm lower quarter, people only from behind or as hands).
**How you set it:** automatic.
**Values:** a picture is used only if it matches the search by meaning (score 0.35 or more), is approved, and the vision model confirms it fits the narration. It is centre-cropped to your video's shape and shown with no credit.
**If you say nothing:** tried first for every stock picture scene.
**Limits and interactions:** never used with "Only use my media". Searches are logged as generic phrases only (names, addresses and "my ..." are dropped).
**Status:** AUTO. Deployed on production by flag; whether production's library holds any picture is unconfirmed (the tracker last said the pictures were on QA only). QA: on, per the tracker.

#### Clip library (AI b-roll)
**What it does:** reuses clips VideoMK made earlier (5.6), found by meaning.
**How you set it:** automatic.
**Values:** every plan may get a library clip. It must pass the same strict 3-frame check as stock footage.
**If you say nothing:** searched first for a single-clip scene.
**Status:** AUTO; on wherever clips on demand is deployed (production flag on; contents unconfirmed).

#### Cartoon scene backdrops (vector catalog) and whiteboard drawings
**What it does:** a few dozen hand-built cartoon settings, and a library of hand-drawn objects for whiteboard videos.
**How you set it:** automatic; see the looks chapters (cartoon, whiteboard).
**Limits and interactions:** cartoon settings are used only for the kinds of video they suit (children's, light, explainer; not news) and only in the shape they were drawn for (landscape for 16:9, tall for 9:16). Five presenter backdrops stay hidden behind a knob.
**Status:** AUTO, LIVE (cartoon is EXPERIMENTAL as a look).

## 5.6 Media made on demand

When no library has what a scene asks for, VideoMK can make it, add it to its own library, and use it. This is invisible to you and never costs credits. It never delays or fails a video: if the made item is late or rejected, the scene uses stock.

#### Who can trigger it
**What it does:** decides whether your video may cause something new to be made.
**How you set it:** automatic, by plan.
**Values:**

| Account | Can trigger making? | Can receive library items made earlier? |
|---|---|---|
| Free, Pro | no | yes |
| Max, active, bought in a store or on the web | yes | yes |
| Max in its grace period | no | yes |
| Test accounts | yes, from a separate budget | yes |

**If you say nothing:** nothing to say; the plan decides.
**Limits and interactions:** never for an edit, never for a video with your own photos or a deck, never later than 60 s into a scene's preparation. Three switches must all be on: the deploy flag, a master switch, and one switch per type. All per-type switches default to off.
**Status:** PLAN: Max. Production has the deploy flag on; the per-type switches on production are unconfirmed (stored server setting; absent means off). QA: pictures and whiteboard drawings on, per the production plan document; clips unconfirmed.

#### Budgets (server defaults)

| Limit | Clips | Pictures | Whiteboard drawings |
|---|---|---|---|
| Per video | 2 | 4 | 1 sheet of up to 6 |
| Per paying account per month | USD 1.75 | USD 1.00 | USD 0.15 |
| All three together per account per month | at most USD 3.00, less when the account uses many credits | same pot | same pot |
| Whole platform per day / month | USD 10 / 150 | USD 3 / 40 | USD 1 / 10 |
| Cost booked per item | about USD 0.58 (8 s) or 0.72 (10 s) | USD 0.05 | USD 0.04 a sheet + 0.007 per drawing |

A yearly Max account gets a smaller allowance than a monthly one and may never trigger a clip.

#### Clips on demand
**What it does:** makes one general 8 s or 10 s clip with Google's `gemini-omni-1.2-flash`, silent, 16:9 or 9:16.
**How you set it:** automatic.
**Values:** the director's search is first rewritten as a GENERAL scene in English ("busy outdoor fruit market stall, close on hands choosing ripe fruit"). It is refused when it needs a named person, place, brand, event or date; readable text, a chart, a screen or a map; a face, a crowd, fast action or a sport; or anything in the safety list (5.8).
**If you say nothing:** off unless the switch is on for the stage.
**Limits and interactions:** if a similar clip already exists it is reused instead. The new clip must pass a technical check (length, shape, real motion, no cut) and a 6-frame quality judge at 7 of 10, then the normal check against your narration. Square videos get a cropped 16:9 clip. Up to about 3 minutes are allowed; the stock search runs meanwhile.
**Status:** PLAN: Max; OFF by default (prod: unconfirmed, QA: unconfirmed).

#### Pictures on demand
**What it does:** makes one house-style picture with OpenAI `gpt-image-2.6-flare`.
**How you set it:** automatic.
**Values:** same "general subject only" rules as clips.
**If you say nothing:** the stock photo found meanwhile is used unless the made picture arrives within about 95 s and fits; then the made picture replaces it and no credit line is shown.
**Limits and interactions:** so for the same scene a Max account may see an AI picture where a Free or Pro account sees a real photograph. The picture is not labelled as AI-made.
**Status:** PLAN: Max; QA ONLY as far as the documents show (prod: unconfirmed).

#### Whiteboard drawings on demand
**What it does:** in a whiteboard video, draws objects the library lacks instead of writing their name in a box.
**How you set it:** automatic.
**Values:** one sheet of up to 6 objects per video, within 30 s. Never drawn: logos, brands, flags, maps, portraits, named people, text, numbers, charts, mascots, characters.
**If you say nothing:** late or rejected drawings stay as written labels.
**Status:** PLAN: Max; QA ONLY as far as the documents show (prod: unconfirmed; also needs a small helper function to be deployed).

## 5.7 Steering fetched media

#### Only use my media (`own_media_only`)
**What it does:** makes the video from your own photos and clips only. No stock photo, no stock clip, no library or made-on-demand media.
**How you set it:** iPhone and Android: the first row of Create Options, shown only when you attached photos, clips or library items ("Only use my media"; off-state line "Add stock photos and clips"; Spanish "Usar solo mis medios"). Web: no switch (only a template can carry it). API: `own_media_only`.
**Values:**

| Value | What you get |
|---|---|
| `true` | only your media. A scene that would have used stock shows your best-fitting photo or clip instead. A clip shown again appears as a still frame. With nothing of yours to show: a text card |
| `false` or absent | stock is added where the director wants a picture |

**If you say nothing:** the phone apps switch it ON when you attach media and remember your last choice. Through the API, absent means off.
**Limits and interactions:** anything but true/false is refused: "'own_media_only' must be true or false". The stock-photo ceiling below is not applied. Facts may still be researched on the web. Credits charged are unchanged.
**Status:** LIVE (iPhone, Android, API); web: no control.

#### Ingredients (`ingredients`)
**What it does:** lets you choose what the video is made from. Leaving out stock photos or stock video removes them from the director's choices.
**How you set it:** a multi-select under the Real and Whiteboard looks ("What goes in your video. Pick one or more."); API `ingredients`.
**Values:**

| Value | Meaning |
|---|---|
| `stock_video` | stock clips allowed |
| `stock_photo` | stock photographs allowed |
| `own_media` | your media; on and locked when you attached any |
| `sketch` | hand-drawn board scenes; with a real ingredient it makes a mix |

**If you say nothing:** both kinds of stock are offered.
**Limits and interactions:** only for the looks `real` and `whiteboard`; choosing ingredients chooses the look. Details in the looks chapter.
**Status:** unconfirmed. The server and all three apps carry it, but the project tracker says "not live"; the looks chapter must confirm what each stage shows.

#### Stock photo ceiling (`max_images_per_minute`)
**What it does:** caps how many stock photographs the whole video may carry.
**How you set it:** API only. No app sends it.
**Values:** a number from 0 to 10. The cap is the rate times the minutes, rounded down. Each photo of a gallery counts. Your own photos never count. `0` means no stock photographs at all.
**If you say nothing:** 10 per minute. A server knob (`stock_images_per_minute`) can raise the standard rate to 16.
**Limits and interactions:** under one minute the cap is more generous (about one photo per 1.5 s, at most 10), so a 15 s video is not starved. Over the cap: a gallery is trimmed, then becomes one photo, then the scene becomes a plain text scene. It does not limit stock clips. Out of range is refused: "'max_images_per_minute' must be a number from 0 to 10".
**Status:** LIVE (API only).

#### Words in your prompt
**What it does:** some phrases set the look to real photographs and footage; the subject you name decides photo or clip.
**How you set it:** type them.
**Values:**

| You write | Effect |
|---|---|
| EN: "real footage", "real video(s)", "real photos / photographs / pictures / images", "stock footage", "stock video", "photorealistic", "live-action", "documentary footage", "no cartoons / animations / illustrations", "don't use cartoons", "without illustrations" | real look: photographs and stock clips, no cartoon or whiteboard scenes |
| ES: "imágenes reales", "fotos reales", "metraje real", "vídeos reales", "sin dibujos / caricaturas / animaciones / ilustraciones", "no uses dibujos", "no quiero caricaturas" | same |
| A named place, person, object or event | a photograph (with the new search: a Wikipedia or archive picture of that exact thing) |
| Generic moving things ("waves", "a busy kitchen", "city traffic") | a stock clip |
| A topic about current events | photographs only, no stock clips |

**If you say nothing:** VideoMK decides from the topic.
**Limits and interactions:** there is NO phrase that reliably means "no stock" or "only my photos" ("sin imágenes de stock" is not read by any rule). Use the switch or the ingredients. Only English and Spanish have fixed word lists; other languages depend on the model's reading. Asking for "real footage of" a specific event may be answered as something VideoMK cannot do.
**Status:** LIVE.

#### Choosing another picture afterwards
**What it does:** in the editor, each picture scene keeps its candidate list (up to 40 with the new search); picking one re-fetches exactly that picture. Clips have no picker; change the clip by changing its search words.
**Status:** LIVE where the editor is; see the editor chapter.

#### Shape and resolution
**What it does:** vertical and square videos prefer portrait footage and pictures; library pictures are centre-cropped. A 4K video fetches larger photos (up to 4400 px) and 1080p footage.
**Status:** AUTO, LIVE.

## 5.8 When nothing fits, and the safety filters

### What you see when no media is found

| Situation | What the viewer gets |
|---|---|
| No suitable stock clip | a still photo of the same subject |
| A montage loses more than half its clips | a still photo (Max: possibly one made clip) |
| Your own clip cannot be read | stock footage of what it showed; with "Only use my media": a text card |
| No suitable photo (none found, all rejected, check failed, download failed) | a clean title card with the scene's words |
| A gallery finds only some photos | a gallery of those; none: a title card |
| A map or annotated picture cannot be built | that scene's own simpler version, or a title |
| Over the stock photo ceiling | trimmed gallery, then one photo, then a text scene |
| Clip scene with over 36 words, or current events | a photograph |

#### Never a bare text card (`media_invariant_on`)
**What it does:** before rendering, finds every picture scene without a verified picture and repairs it without a model: a place becomes a map, otherwise the scene borrows a neighbour's picture, otherwise it gets a background.
**Status:** QA ONLY (prod: unconfirmed; stored knob decides). On production by default, a missing picture is a plain title card.

#### Backgrounds under text scenes (`text_backdrops_on`)
**What it does:** title, quote, number, list and chart scenes get a darkened, blurred background taken from the video's own media, else a built-in moving loop.
**Status:** QA ONLY (prod: unconfirmed).

### Safety

#### Stock media filter
**What it does:** keeps unsuitable stock out.
**Values:** adult filters at Openverse and Unsplash; the checker rejects text, logos, brands, identifiable private people and graphic or sensitive content; text inside a picture is never treated as an instruction; downloads are size-limited and only from public secure addresses.
**Limits and interactions:** stock is NOT held to the stricter list below. A stock photo may show a church, a glass of wine or a flag if it fits the narration.
**Status:** AUTO, LIVE.

#### Safety policy for media VideoMK makes and owns
**What it does:** anything VideoMK generates for its libraries must be harmless under any narration. When unsure, it is refused and the scene uses stock or a written label.
**Values:** 16 refused areas: politics; religion; war and weapons; violence and crime; injury and medical gore; sexual content and nudity; drugs, alcohol and tobacco; gambling; tragedy and disasters; children as the subject; flags, maps and borders; stereotypes of groups; real or identifiable people; brands, logos and copyrighted characters; hate symbols; self-harm; frightening or shocking content.
**Limits and interactions:** five layers: word lists (English and Spanish), the model's own reading in any language, a names check for drawings, a vision check after making, and the provider's moderation at a stricter threshold than its own.
**Status:** AUTO; applies only where 5.6 is on.

Evidence: notes/E_part_stock.md

---

## 5.8a Reference: exact ids of server settings, request fields, cost fields, states and refusal codes

The sections above explain these in plain words; this is the list by exact id, for the master matrix. Defaults are the code defaults; stored values of runtime settings are unconfirmed.

### Own video clips and recordings

| Id | What it is, in plain words | Default / value | Status |
|---|---|---|---|
| `video_assets` | Request field: the ids of your ready short clips | list of clip ids; refused together with a deck | LIVE |
| `library_media` | Request field: ids of My media photos and videos; a video entry may be `{id, start, sound}` | `start` 0, `sound` true | LIVE |
| `use_audio` | Upload field: may the clip's own sound be used | sent by the app (true or false) | LIVE |
| `prepare_after_create` | Request field sent by current apps: lets the server prepare and understand videos after Create instead of refusing a video that is not ready | absent in older apps; needed for understanding and for recording-led videos | LIVE |
| `own_media_only` | Request field: no stock photos or footage | off | LIVE |
| `own_media_only_default` / `OWN_MEDIA_ONLY_DEFAULT` | Per-account and per-stage default for the field above, set by the team | off | AUTO; prod: unconfirmed |
| `layout` | Request field: `auto` or `split` (video beside the sketchboard) | `auto` | LIVE |
| `cutout` | Request field: `off`, `key`, `person` | `off` | LIVE; `person` EXPERIMENTAL |
| `dub` | Request field: second-voice language or `off` | `off` | OFF; prod: unconfirmed |
| `voice_polish` | Request field: `on` / `off`, "Polish my voice" | `off` | LIVE; EXPERIMENTAL label on web, iPhone, Android |
| `voice_polish_tighten` | Request field: `on` / `off`, "Trim pauses and fillers" | `off` | LIVE |
| `soften` | Request field: `on` / `off`, "Soften skin" | `off` | EXPERIMENTAL |
| `cold_open` | Request field: start with the best moment | absent | LIVE; prod: unconfirmed |
| `edit` | The typed reading of your words about your recording. Made by the server only; one sent by a client is thrown away | none | AUTO |
| `edit_route` | The decision kept with the video: `recording` or `story` | `story` | AUTO |
| `videoUpload` | Deploy flag: video upload exists on the stage | prod: on. QA: set outside the repository | LIVE; QA unconfirmed |
| `videoDigest` | Deploy flag: long-video understanding exists on the stage (needs `videoUpload`) | prod: on. QA: set outside the repository | LIVE; QA unconfirmed |
| `vidupConcurrency` | Deploy setting: clip analyses running at once | prod 10 (code default: prod 5, other stages 20) | AUTO |
| `lvdDailyUsd` | Deploy setting: daily spend ceiling of understanding, all accounts | prod USD 5 | AUTO |
| `lvdUserDailyUsd` | Deploy setting: daily spend ceiling of understanding, one account | prod USD 3 | AUTO |
| `lvDailyUsdCeiling` | Deploy setting: daily ceiling of the separate long-video stack (not part of Create) | prod USD 25 | AUTO |
| `lvCustomerApi` | Deploy flag: the separate long-video customer API | not set on either stage (off) | OFF |
| `lv_enabled_*`, `lv_jobs_per_day_*` | Server settings of that separate long-video stack, by plan | on; 2 / 10 / 30 jobs a day | AUTO; not used by Create |
| `firstVideoPolicy` | Deploy flag: the first-video flow. While it applies, a "keep my recording" wish becomes a story video with no line | prod: on. QA: not in the stage file | LIVE; QA unconfirmed |
| `vidup_enabled` | Server setting: kill switch of clip uploads | on | AUTO; prod: unconfirmed |
| `stop_video_upload` | Admin console switch with the same effect | not stopped | AUTO |
| `vidup_retired` | Server setting: retires the short-clip path (My media videos keep working) | off | OFF |
| `video_clip_seconds` | Server setting: seconds used from each short clip | 15 (3 to 20) | AUTO; prod: unconfirmed |
| `video_clips_per_day_free` / `_pro` / `_max` | Server settings: new clip analyses per account per day | unset, so 3 / 10 / 25 | PLAN; prod: unconfirmed |
| `vidup_user_daily_usd_free` / `_pro` / `_max` | Server settings: analysis spend per account per day | USD 0.50 / 2 / 5; 0 = no cap | PLAN; prod: unconfirmed |
| `vidup_global_daily_usd` | Server setting: analysis spend of all accounts per day | USD 5 | AUTO; prod: unconfirmed |
| `photos_per_video_free` / `_pro` / `_max` | Server settings: photos and videos together in one video | 30 / 200 / 500 | PLAN |
| `LIBRARY_VIDEO_ADDS_PER_DAY` | Stage setting: videos one account may add to My media in a day | 1000 | AUTO |
| `video_understanding` | Server setting: long-video understanding on or off | on | LIVE; prod: unconfirmed |
| `understand_max_wait_s` | Server setting: how long Create waits for the reading of long videos | 1200 s (20 min) | AUTO |
| `light_seconds` | The length up to which a video stays a short clip; longer ones are uploaded whole and understood | 20 s | AUTO |
| `whole_file` | Capability the apps read: this server takes a video of any length whole | true where understanding is on | LIVE |
| `transient_video_gb` | Server setting: space for hidden whole videos attached to one request, per account | 20 GB | AUTO; prod: unconfirmed |
| `transient_video_days` | Server setting: days after last use until such a video is removed | 7 | AUTO; prod: unconfirmed |
| `timeline_order_on` | Server setting: photos and clips ordered by capture time | on | AUTO; prod: unconfirmed |
| `dub_enabled` | Server setting: the second voice is made and charged | off | OFF; prod: unconfirmed |
| `dub_credits_per_minute` | Server setting: price of the second voice | 4 reference units per started minute on the x10 scale | OFF with the feature |
| `dub_experimental` | Server setting: the second voice carries the Experimental label | on | EXPERIMENTAL |
| `cutout_person_enabled` | Server setting: safety switch of the `person` cut-out | on | LIVE; prod: unconfirmed |
| `cutout_credits_per_minute` | Server setting: price of the cut-out | 10 reference units per started minute on the x10 scale | LIVE |
| `experimental_cutouts` | Server setting: which cut-out modes carry the Experimental label | `person` | EXPERIMENTAL |
| `voice_polish_enabled` | Server setting: Polish my voice is made | on | LIVE; prod: unconfirmed |
| `voice_polish_tighten_enabled` | Server setting: Trim pauses and fillers is made | on | LIVE; prod: unconfirmed |
| `soften_enabled` | Server setting: Soften skin is made | on | EXPERIMENTAL; prod: unconfirmed |
| `edit_director` | Server setting: the edit step that adds pause cuts, titles, music to a recording | on | LIVE; prod: unconfirmed |
| `edit_director_cutaways` | Server setting: that step may also show pictures over the recording (priced as extra scenes) | on | LIVE; prod: unconfirmed |
| `price_floor` | Server setting: per-class minimum prices | `off` | OFF |
| `recording` / `recording_boards` | Price classes for videos that keep your own recording; used only if `price_floor` is on and the table has such a row | no row in the default table | OFF |
| `pricing_model` | Server setting: `v1` (per started minute) or `v2` (also source minutes and attachments) | `v1` | LIVE (`v2` OFF) |
| `source_free_seconds` | `v2` only: a video up to this long is free to attach | 20 s | OFF |
| `source_minute_credits` | `v2` only: price per started minute of a longer source video | 1.0 reference unit | OFF |
| `MAX_RECORDINGS` | Recordings that can be joined in one recording-led video | 5 | LIVE |
| Recording length bounds | Shortest and longest recording kept whole | 3 s to 12 min in total | LIVE |
| `audio_state: speech` | The clip's sound has words and passed the checks; it is used | - | AUTO |
| `audio_state: no_speech` | Sound without words (music, ambience); kept and mixed low | - | AUTO |
| `audio_state: unavailable` | Transcription failed; the sound is not used | - | AUTO |
| `audio_state: unscreened` | The safety check could not answer; the sound is not used | - | AUTO |
| `audio_state: off` / `none` | You chose no sound / the file has no sound | - | AUTO |
| Clip status `pending`, `analysing`, `ready`, `rejected`, `failed` | Where a clip is in its checks; only `ready` can be used | - | AUTO |
| Phases `preparing`, `understanding`, `cutting` | What the app shows while videos are prepared, read and cut | - | AUTO |
| `skipped_media: unusable` | A video left out because it failed its checks (never worded as a safety reason) | - | AUTO |
| `skipped_media: gone` | A video left out because it was deleted | - | AUTO |
| `skipped_media: slow` | A video left out because it was not ready in 5 minutes | - | AUTO |
| `skipped_media: limit` / `unavailable` | A video left out because a daily cap was reached / the service could not run | - | AUTO |
| Understanding fallback reasons (`unavailable`, `failed`, `slow`, `paused`, `too_long`, `too_big`, `not_ready`, `unreadable`, `error`, `off`) | Why a long video was used the old way (its first seconds) | - | AUTO |
| `fit: fill` / `fit` / `card` | How a clip sits in the frame: covering it, whole over a blur, or in a card | rule decides | AUTO |
| `c_vidup` | Cost of analysing your clips and cutting moments, charged to the first video that uses each | - | AUTO |
| `c_digest` | Cost of understanding long videos, charged once | - | AUTO |
| `c_stt` | Cost of dictating your prompt (not the clips' sound) | - | AUTO |
| `too_many_video_clips` | Refusal 400: more than 500 photos and videos | - | LIVE |
| `plan_photos` | Refusal 403: more photos and videos than your plan allows | 30 / 200 / 500 | PLAN |
| `plan_video_upload` / `video_upload_plan` | Refusal 403: your plan cannot attach videos (all three plans can today) | - | LIVE |
| `video_upload_quota` | Refusal 429: today's new clips are used up | - | PLAN |
| `upload_daily_limit` | 429: today's analysis allowance is used; videos wait until 00:00 UTC | - | PLAN |
| `video_upload_paused` | Refusal 503: uploads paused, retired, or the daily global ceiling reached | - | LIVE |
| `video_preparing` / `video_not_prepared` | Refusal 409 for older apps: a My media video is not ready | - | LIVE |
| `too_big`, `bad_request`, `rejected`, `not_found`, `unfinished` | Clip upload refusals: file too large, bad file, failed the checks, unknown clip, upload not finished | - | LIVE |
| `storage`/library video codes: `too_long`, `too_big`, `bad_type`, `exceeds_plan`, `adds`, `batch_full` | My media video refusals: over 4 h, over 20 GB, wrong type, bigger than the plan's video space, too many today, sent in the next batch | - | LIVE |
| `deck.with_photos` | Refusal: a deck cannot be combined with photos or videos (there is no separate `with_deck` note) | - | LIVE |
| `needs_media` | Answer of the request check: you asked to edit a recording and attached nothing | - | LIVE |
| Note `attach` | No video attached | story video | LIVE |
| Note `from_library` | The video was cut on the device | story video | LIVE |
| Note `one_only` | More than 5 recordings | story video | LIVE |
| Note `too_long` / `too_short` | Over 12 minutes / under 3 seconds | story video | LIVE |
| Note `fixed_length` | A fixed length shorter than the recording | story video | LIVE |
| Note `fallback_story` | The recording could not be read | story video | LIVE |
| Note `dub_later` | Second voice asked while it is off; subtitles made instead | - | LIVE |
| Note `dub_not_made` | The second voice failed; credits returned | - | OFF with the feature |
| Note `caption_language` | Subtitles asked in a language that cannot be drawn | spoken language used | LIVE |
| Note `not_translated` / `no_captions` / `no_speech` | Translation failed / subtitles could not be made / nobody speaks | - | LIVE |
| Note `whole_only` | Music, pictures or a narrator over the recording were asked and not made | recording kept as it is | LIVE |
| Note `nothing_cut` | A cut was asked and there was nothing to remove | recording kept whole | LIVE |
| Note `photos_unused` | Photos attached to a recording-led video were not used | - | LIVE |
| Note `split_done` / `split_unavailable` | The side-by-side layout was made / could not be made | - | LIVE |
| Note `fields_no_recording` | Layout, cut-out, second voice or polish chosen with no video attached | ignored, not charged | LIVE |
| Note `cutout_needs_split` | Cut-out chosen without the side-by-side layout | ignored, not charged | LIVE |
| Note `cutout_off` / `cutout_not_made` | The `person` cut-out is switched off / failed while rendering | plain panel; not charged or credits returned | LIVE |
| Note `directed` | The edit step made the video | - | LIVE |

### Decks and documents

| Id | What it is, in plain words | Default / value | Status |
|---|---|---|---|
| `deckToVideo` | Deploy switch that turns on decks AND documents (converter, upload routes, planner path) | On in prod settings; on in QA through a deploy script outside the repo; off if not passed | LIVE |
| `DECKS_ENABLED` | Server flag set by the switch on the create, quote, capabilities and request-check functions | `1` when on | LIVE |
| `DECK_TO_VIDEO` | Same flag on the planning function: a request with a deck uses the deck writer | `1` when on | LIVE |
| `deckConcurrency` | Optional deploy setting: how many decks may be converted at once | Not set (no reserved number) | AUTO |
| `capabilities.deck` | What the apps read to offer decks: `max_mb`, `max_slides`, `formats` | `{50, 60, [pptx, pdf]}`; absent when off | LIVE |
| `capabilities.documents` | What the apps read to offer documents: `formats`, `max_mb`, `max_pages`, `max_chars` | `{[docx, txt, md, rtf, pdf], 20, 200, 300000}`; absent when off | LIVE |
| `MAX_MB` / `max_mb` | Largest deck file (pptx, and every PDF) | 50 MB | LIVE |
| `MAX_SLIDES` / `max_slides` / `MAX_PDF_PAGES` | Most slides (or PDF pages shown as slides) | 60 | LIVE |
| `DOC_MAX_MB` | Largest text document (docx, txt, md, rtf); converter setting | 20 MB | LIVE |
| `DOC_MAX_PAGES` / `max_pages` | Most pages of a document | 200 | LIVE |
| `DOC_MAX_CHARS` / `max_chars` | Most characters of text taken from a document | 300,000 | LIVE |
| `WORDS_PER_PAGE` | How pages are counted for text and Word files (a PDF uses its real pages) | 450 words a page | AUTO |
| `MAX_DOCUMENTS` | Documents per video (a deck counts as one) | 1 | LIVE |
| `DECKS_PER_DAY` | Deck or PDF uploads per person per day | 10 | LIVE |
| `DOCS_PER_DAY` | Text document uploads (including pasted texts) per person per day | 40 | LIVE |
| `DECK_PROCESS_PER_DAY` | "Prepare this file" calls per person per day | 60 | LIVE |
| `EXPIRES` / `expires_in` | How long an upload link works | 900 s (15 min) | LIVE |
| `STALE_PROCESSING_S` | A file still being prepared after this long is reported failed | 600 s (10 min) | AUTO |
| `DECK_CONVERT_TIMEOUT_S` | Longest PowerPoint-to-PDF conversion | 240 s | AUTO |
| `DECK_RASTER_TIMEOUT_S` | Longest time to draw the slide pictures | 180 s | AUTO |
| `DECK_SLIDE_WIDTH_PX` | Width of each slide picture | 2560 px | AUTO |
| `MAX_ENTRIES`, `MAX_TOTAL_UNCOMPRESSED`, `MAX_ENTRY_UNCOMPRESSED`, `MAX_RATIO`, `MAX_XML_PART` | Archive safety limits of a .pptx: parts, unpacked size, size of one part, compression ratio, one XML part | 4,000; 500 MB; 120 MB; 250; 24 MB | AUTO |
| `SECONDS_PER_SLIDE` | Suggested narration time per slide | 20 s (an unused copy in the deck writer says 25) | AUTO |
| `MIN_AUTO_MINUTES` / `MAX_AUTO_MINUTES` | Shortest and longest suggested deck video | 0.5 / 12 min | AUTO |
| `TRIVIAL_ROLES` | Slide roles that count about a third and may be skipped: `agenda`, `section`, `closing` | weight 0.35 | AUTO |
| slide `role` | What kind of slide it is: `title`, `agenda`, `section`, `closing`, `chart`, `table`, `comparison`, `image`, `picture`, `content` | By layout and text | AUTO |
| `BATCH` | Slides the vision model looks at per call | 6 | AUTO |
| `SECTION_SLIDES` | Slides written per writing call on a long deck | 15 | AUTO |
| `MAX_ZONES` | Regions per slide the camera may point at | 3 | AUTO |
| `MAX_ZOOM`, `SPOTLIGHT`, `MIN_ZONE`, `MAX_ZONE_AREA` | Camera push toward a region; dimming of the rest; smallest and largest usable region | 8 %; half; 10 % of the slide; 80 % of the slide | AUTO |
| `DOC_DECK_SCORE_MIN` | PDF score at or above which it is slides (converter setting) | 4 | AUTO |
| `DOC_REF_SCORE_MAX` | PDF score at or below which it is a text document (converter setting) | -3 | AUTO |
| `doc_free_pages` | Document pages that cost nothing (runtime setting) | 10 (0 to 200) | LIVE |
| `doc_pages_per_credit` | After the free pages, 1 credit per this many started pages (runtime setting) | 10 (1 to 200) | LIVE |
| `doc_planner_max_chars` | Most characters of a document the writer reads; the rest is not used (runtime setting) | 36,000 (2,000 to 300,000) | AUTO |
| `paste_to_file_chars` | A paste longer than this becomes an attached text file (runtime setting, published in capabilities) | 5,000 (1,000 to 50,000) | LIVE (web) |
| `format` | Upload request: the file type | `pptx`, `pdf`, `docx`, `txt`, `md`, `rtf` | LIVE |
| `size` | Upload request: file size in bytes | Required, at least 1 | LIVE |
| `status` | Prepare answer: where the file is | `uploading`, `processing`, `ready`, `failed` | LIVE |
| `slides` | Prepare answer: number of slide pictures (0 for a text-only document) | - | LIVE |
| `suggested_minutes` | Prepare answer: the length a deck gets if you choose none | 20 s a slide rule | LIVE |
| `suggested_credits` | Prepare answer: credits of that length at the default resolution | - | LIVE |
| `fidelity` | Prepare answer: `warn`, `fonts_missing` (up to 3), `slides_at_risk` (up to 60), `animations` | No warning for a PDF | LIVE |
| `fidelity_message` | Prepare answer: the sentence "This deck may not look exactly like PowerPoint..." | Only when `fidelity.warn` | LIVE |
| `kind` | Prepare answer: how the file was read | `deck` or `document` | LIVE |
| `doc.role_suggested` | Prepare answer: what the PDF score says | `deck`, `reference`, `ask` | LIVE |
| `doc.pages`, `doc.words`, `doc.chars` | Prepare answer: size of the text | - | LIVE |
| `doc.has_text` | Prepare answer: the file has readable text (false for a scan) | - | LIVE |
| `doc.can_deck` | Prepare answer: the file can also be shown as slides (a PDF of 60 pages or fewer) | - | LIVE |
| `doc.credits` | Prepare answer: credits for the pages after the free ones | 0 up to 10 pages | LIVE |
| `deck` | Create field: id of a prepared deck (older form, same as role `deck`) | None | LIVE |
| `documents` | Create and quote field: list of `{id, role, mode}` | None; at most 1 | LIVE |
| `documents[].role` | Slides or text | `auto` (also `deck`, `reference`) | LIVE |
| `documents[].mode` | Script or notes | `auto` (also `verbatim`, `brief`) | LIVE |
| `role_source` | Quote answer: why the role was chosen | `type` (file type), `signals` (PDF score), `user` | LIVE |
| `mode_source` | Quote answer: why the mode was chosen | `user` (chip), `words` (prompt), `default` | LIVE |
| `documents_used` | Kept on the video: id, role, mode, pages, words of the document used | - | AUTO |
| `narration` | Quote answer for a deck: `language`, `source`, `material`, `differs`, `note` | `note` only when narration and slides differ | LIVE |
| `narration.source` | What decided the deck's language | `setting`, `prompt`, `material`, `locale`, `default` | LIVE |
| `DEFAULT_DECK_PROMPT` | Request text used when a deck has none | "Explain this presentation clearly for a general audience." (English only) | LIVE |
| `intake.default_doc_prompt` | Request text used when a document has none | "Make a video that tells the story in the attached text." (localized) | LIVE |
| `target_minutes` | Length of the video; with a deck, absent means the suggestion | Suggested length, capped to the plan | LIVE |
| `theme` | Tint of the backdrop and captions of a deck video | `midnight` (also `paper`, `sunrise`) | LIVE |
| `with_deck` | Look tile flag: may this look be offered with a deck | true only for `auto` and `real` | LIVE |
| look reason `deck` | Note that a chosen look was replaced by Real because of a deck | - | AUTO |
| `deck_reading` | Making stage: "Reading your slides." | - | LIVE |
| `deck_writing` | Making stage: "Writing the narration." | - | LIVE |
| planner `deck` | The video's record says the deck writer made it | - | AUTO |
| cost part `deck` | Internal cost of reading the slides with the vision model | About USD 0.001 per 10 slides (measured in the design doc, not re-run) | AUTO |
| `can_retry` | List field: false for a deck video | false | LIVE |
| `deck_used` | Retry refused: the deck was used up when the video started | 409 | LIVE |
| `unavailable` | Decks and documents are switched off on this server | 404 "Decks aren't available yet." | LIVE |
| `missing` | Prepare call for an unknown file, or the upload did not finish | 404 / 400 | LIVE |
| `deck_missing` | Create with a deck that is gone (after 2 days) or not yours | 400 "We couldn't find that deck. Please upload it again." | LIVE |
| `deck_not_ready` | Create while the file is still being prepared | 409 "Your deck is still being prepared. Try again in a moment." | LIVE |
| `too_many_decks` | Daily upload or prepare limit reached | 429, retry after an hour | LIVE |
| `deck_too_large` | File over 50 MB | 400 | LIVE |
| `deck_too_many_slides` | More than 60 slides | failed | LIVE |
| `deck_unsupported` | Not a real .pptx or PDF (the content decides, not the name) | failed / 400 | LIVE |
| `deck_encrypted` | Password protected, or the old .ppt format | failed | LIVE |
| `deck_macro` | Macros, ActiveX, embedded programs; PDF with scripts or attachments | failed | LIVE |
| `deck_corrupt` | Damaged or unreadable; also the catch-all for an unknown failure | failed | LIVE |
| `deck_empty` | No slides | failed | LIVE |
| `deck_unsafe` | Fails an archive safety limit | failed | LIVE |
| `deck_convert_failed` | Slides could not be turned into pictures | failed | LIVE |
| `deck_convert_timeout` | Preparing took too long | failed | LIVE |
| `doc_too_large` | Document over 20 MB, 200 pages or 300,000 characters | failed / 400 | LIVE |
| `doc_unsupported` | A type the reader cannot open | failed | LIVE |
| `doc_encrypted` | Password protected, or the old .doc format | failed | LIVE |
| `doc_macro` | Scripts or macros inside | failed | LIVE |
| `doc_corrupt` | Damaged | failed | LIVE |
| `doc_empty` | No text found | failed | LIVE |
| `doc_no_text` | A PDF that is a picture of text (a scan); there is no text recognition | failed / 400 | LIVE |
| `doc_unsafe` | Fails a safety limit | failed | LIVE |
| `doc_cannot_deck` | Asked to show as slides a file with no slide pictures | 400 | LIVE |
| `price_changed` | Role, mode or pages changed after the quote: the price is reviewed again | - | LIVE |
| `deck.with_photos` | Refusal sentence for a deck with photos, My media or clips: "A video can be made from a deck or from photos, not both." | 400 | LIVE |
| `deck.blocked` | Sentence when the safety check stops a deck: "We can't make a video from this deck." | - | LIVE |
| `deck.unusable` | Sentence when over half the slides are flagged, the deck is empty or no narration could be written (`unsuitable`, `empty`, `no_story`) | - | LIVE |
| `deck.one_mixed` | Web question when a deck is picked together with photos | - | LIVE (web) |
| `deck.doc.with_deck` | Web line when a text is added while a deck is attached | - | LIVE (web) |
| `deck.vertical_warn` | Web hint that slides look small in vertical or square shapes | - | LIVE (web) |
| `DOCUMENT_TEXT_UNAVAILABLE` | Log line only: the document's text was gone at planning time, the video is made without it and the creator is not told | - | AUTO |
| `SCRIPT_LANGUAGE_GUARD` | Log line only: the script's language and the chosen language disagreed before speech | - | AUTO |
| `pasted-text.txt` | Name of the file a long paste becomes | - | LIVE (web) |
| `deck_timing` | Reader for click-by-click animations and transitions; not connected | - | PLANNED |

### Stock, libraries and media on demand

| Id | What it is, in plain words | Default / value | Status |
|---|---|---|---|
| `imageCatalog` | Deploy flag: gives a stage VideoMK's own image library (and the storage the cartoon backdrops need) | prod: `1` in the stage file; QA: passed by hand at deploy | LIVE on prod (contents unconfirmed); QA on per tracker |
| `clipsOnDemand` | Deploy flag: allows the own clip library and making media on demand (sets `CLIPS_ON_DEMAND=1`) | prod: `1`; QA: passed by hand | prod flag on; making still needs the switches below |
| `CLIPS_ON_DEMAND` | Server setting the flag above sets on the scene-preparation and planning steps | `0` when the flag is absent | as `clipsOnDemand` |
| `CLIPS_CONFIG_PARAM` | Name of the stored settings for on-demand media (`/videomk/<stage>/clips/config`), read with a 60 s cache | absent = every default below (making off) | prod values: unconfirmed |
| `vectorScenes` | Stage switch: cartoon scene backdrops may be used | true on QA and prod | LIVE (cartoon look EXPERIMENTAL) |
| `objectTracer` / `OBJECT_TRACER_FUNCTION` | Deploy flag and setting for the small helper that turns a made drawing into pen strokes | set only with `clipsOnDemand`; helper is its own deploy step | prod: unconfirmed |
| `no_tracer` | Logged reason when that helper is missing: no drawing is made, labels stay | - | AUTO |
| `httpUserAgent` / `HTTP_USER_AGENT` | The contact line VideoMK sends with every outside request; Wikimedia clips are used only when it holds a contact | prod: `videomk/1.0 (hello@videomk.com)`; QA: passed by hand | LIVE on prod; QA unconfirmed |
| `unsplashAppName` / `UNSPLASH_APP_NAME` | The app name sent in Unsplash credit links | `explainer-engine` unless set at deploy | AUTO |
| `/videomk/unsplash_access_key` | Unsplash key (last-resort photos) | present, shared by both stages | LIVE |
| `/videomk/openverse_api_key` | Optional registered Openverse app (higher limits) | absent: anonymous, 1,000 searches a day per address | OFF |
| `/videomk/smithsonian_api_key` | Optional key for Smithsonian pictures (new search only) | not listed among the stored keys | unconfirmed |
| `/videomk/pixabay_api_key` | Pixabay key (stock clips) | present, shared | LIVE |
| `/videomk/pexels_api_key` | Pexels key (stock clips) | absent on both stages | OFF |
| `/videomk/gemini_api_key` | Key of the clip maker | needed only for clips on demand | unconfirmed |
| `/videomk/openai_api_key` | Key of the picture and drawing maker, and of the moderation check | present, shared | LIVE where on-demand is on |
| `CLIPS_COMMONS` | Forces Wikimedia clips in (`1`) or out (`0`) | unset: decided by the contact line above | AUTO |
| `CLIPS_NASA` | `0` switches NASA clips off | on | AUTO, LIVE |
| `CLIPS_OWN_DIR` / `CLIPS_OWN` | A local folder of own clips (laptops, tests) | unset on servers | OFF |
| `CLIP_VERIFY` | `0` skips the 3-frame clip check | on (tests only switch it off) | AUTO |
| `CLIP_RETRY` | `0` skips the one reworded retry of a clip search | on | AUTO |
| `CLIPS_ENABLED` | Named in an old document as "no clips"; no code reads it | - | does not exist |
| `sourcing_v2_on` | Knob: the new picture search (Wikipedia/Commons, archives, looser Openverse, Unsplash last) | QA on, prod off (`PLANS_SOURCING_V2_DEFAULT`); a stored value wins | QA ONLY (prod: unconfirmed) |
| `sourcing_allow_by_sa` | Knob: also accept share-alike (CC BY-SA) pictures | false | OFF |
| `media_invariant_on` | Knob: a picture scene is repaired instead of showing a bare text card | QA on, prod off (`PLANS_MEDIA_INVARIANT_DEFAULT`) | QA ONLY (prod: unconfirmed) |
| `text_backdrops_on` | Knob: blurred backgrounds under text scenes | QA on, prod off (`PLANS_TEXT_BACKDROPS_DEFAULT`) | QA ONLY (prod: unconfirmed) |
| `presenter_backdrops_on` | Knob: five office/studio backdrops for presenters appear in the cartoon catalog | off | OFF (prod: unconfirmed) |
| `ai_thinking_off` | Knob: the small checkers answer without a thinking step (cheaper, same answer) | true | AUTO |
| `stock_photo_pool` | Knob: photo candidates the checker sees | 0 = 6; up to 10 | AUTO |
| `stock_clip_pool` | Knob: clip candidates the checker sees | 0 = 12; up to 24 | AUTO |
| `stock_clip_tries` | Knob: clips downloaded and checked before falling back to a photo | 0 = 3; up to 6 | AUTO |
| `stock_verify_min_score` | Knob: pass score of the 3-frame clip check; may only be lowered | 0 = 7; 5 or 6 allowed | AUTO |
| `stock_images_per_minute` | Knob: the standard stock-photo rate | 0 = 10; up to 16 | AUTO |
| `max_images_per_minute` | Request field: your own ceiling of stock photos per minute | 10; range 0 to 10 | LIVE (API only) |
| `MAX_IMAGES_PER_MINUTE` | Server default for the field above | 10 | AUTO |
| `own_media_only` | Request field: only your media, no stock | absent = off; apps send true when media is attached | LIVE (iPhone, Android, API) |
| `own_media_only_default` | Per-account flag an admin can set: on by default when media is attached | unset | OFF |
| `OWN_MEDIA_ONLY_DEFAULT` | Stage-wide version of the same default | unset on both stages | OFF |
| `ingredients` | Request field: `stock_video`, `stock_photo`, `own_media`, `sketch` | absent = both stock kinds offered | unconfirmed (tracker: not live) |
| `image_query` | Scene prop: the director's search words for one photograph | written per scene | AUTO |
| `image_queries` | Scene prop: the searches of a gallery, one per photo | 2 to 6 | AUTO |
| `alt` | Scene prop: the intended subject, also used as a second wording | written per scene | AUTO |
| `clip_query` | Scene prop: 2 to 5 words of generic footage that moves | written per scene | AUTO |
| `clip_queries` | Scene prop: 2 to 4 wordings = a montage | optional | AUTO |
| `annotated_image` | Scene type: a stock photograph with labels; removed with no stock photos or "Only use my media" | - | AUTO, LIVE |
| `pick` | The candidate a person chose in the editor (`source:id`) | none | LIVE (editor) |
| `pic_kind` | Mark on a "second choice" picture: `illustrative`, `drawing`, `diagram` or `map`; shown once, never reused as a background | unset = exact photograph | QA ONLY |
| `guard` | Mark on a picture whose title names another mission, year or ship; dropped from a gallery that has others | unset | QA ONLY |
| `photos_first` | Rule: candidates titled diagram, chart, map, engraving go behind photographs | on with the new search | QA ONLY |
| `no_photo` | Mark on a scene whose picture was not found: becomes a title card (or is repaired) | - | AUTO, LIVE |
| `rejected_all` / `review_failed` | Why no photo was used: the checker refused all, or the check itself failed (nothing unchecked is used) | - | AUTO |
| `allow_clips` | Internal: false for current-events topics, so stock clips become photographs | true | AUTO, LIVE |
| `MAX_CLIP_NARRATION_WORDS` | A clip scene with more words becomes a photograph | 36 | AUTO, LIVE |
| `MIN_FILL` | Footage must cover this share of its scene | 0.75 | AUTO, LIVE |
| `VERIFY_FRAMES` / `VERIFY_MIN_SCORE` | Frames checked on the footage shown, and the pass score | 3 / 7 of 10 | AUTO, LIVE |
| `MIN_SOURCE_SECONDS` / `MAX_CLIP_SECONDS` / `MAX_SOURCE_BYTES` | Shortest source clip, longest clip in a scene, largest download | 3 s / 20 s / 70 MB | AUTO, LIVE |
| `MAX_CANDIDATES` | Clip candidates in one review | 12 | AUTO |
| `NASA_PER_QUERY` | NASA clips offered per search | 4 | AUTO |
| `MONTAGE_MAX_SEGMENTS` / `MONTAGE_MIN_SLOT_S` / `MONTAGE_FADE_S` / `MONTAGE_MAX_HOLD_S` | Montage: most clips, shortest slot, dissolve, longest held frame | 4 / 2.5 s / 0.2 s / 0.5 s | AUTO, LIVE |
| `RETRY_COST_CAP_USD` / `RETRY_TIME_BUDGET_S` / `BEAT_TIME_LIMIT_S` | Per scene: no clip retry after this spend or time; no clip starts after the last | USD 0.01 / 60 s / 110 s | AUTO |
| `MAX_REVIEW_CANDIDATES` / `REVIEW_POOL` | Photos shown to the checker / kept for it | 6 / 12 | AUTO |
| `WIKIMEDIA_MAX_PER_REVIEW` | Most Wikimedia pictures among the six shown | 3 | AUTO |
| `WATERFALL_MAX_REVIEWS` | Checker calls per picture in the new search | 4; one more when an archive group is shown (the code also adds one when a "second chance" group is shown) | QA ONLY |
| `POOL_CAP` | Candidates kept for the editor's picker in the new search | 40 | QA ONLY |
| `ALLOWED_LICENSES` | Licences a stock photo may carry | `cc0`, `pdm`, `by` | AUTO, LIVE |
| `MIN_WIDTH` | Narrowest stock photo, legacy search | 1600 px (and width at least 1.3 x height) | AUTO, LIVE |
| `RELAXED_MIN_LONG` / `RELAXED_MIN_SHORT` | Smallest photo, new search | 1400 / 800 px | QA ONLY |
| `MAX_SIDE` / `MAX_SIDE_4K` | Stored size of a stock photo | 2800 / 4400 px | AUTO, LIVE |
| `LAST_RESORT` | Sources looked at only when nothing else suits | `unsplash` | AUTO, LIVE |
| `CATALOG_MIN_SCORE` (`catalogMinScore`) | Lowest match score at which a library picture is even checked | 0.35 | AUTO |
| `videomk-library` | Source name of VideoMK's own pictures and clips in the credits record | pictures: no credit; clips: "Video: VideoMK library" | AUTO |
| `use_for` / `avoid_for` | Per cartoon backdrop: the kinds of video it suits and must avoid | set per scene in the catalog | AUTO, LIVE |
| `MIN_SCORE` (vector catalog) | Lowest match score for a cartoon backdrop | 0.30 | AUTO |
| `GENERATE_PLANS` | Plans whose videos may cause media to be made; fixed in code | `max`, `test` | PLAN: Max |
| `PAYING_SOURCES` | Where a Max plan must have been bought to use the paying budget | `apple`, `google`, `web` | AUTO |
| `master_enabled` | Master switch for making any media | true | prod: unconfirmed |
| `enabled` | Switch: making clips | false | OFF by default (prod, QA: unconfirmed) |
| `image_enabled` | Switch: making pictures | false | QA on per plan document; prod: unconfirmed |
| `object_enabled` | Switch: making whiteboard drawings | false | QA on per plan document; prod: unconfirmed |
| `reuse_enabled` | Switch: library clips are offered to videos | true | AUTO |
| `reuse_plans` | Plans that may receive library clips | `free`, `pro`, `max`, `test` | AUTO |
| `object_plans` | Plans whose whiteboard videos may have drawings made | `max`, `test` | PLAN: Max |
| `model` | The clip maker | `gemini-omni-1.2-flash` | as `enabled` |
| `image_model` | The picture and drawing-sheet maker | `gpt-image-2.6-flare` | as `image_enabled` |
| `clip_seconds` / `clip_seconds_long` | Length of a made clip; the long one for scenes over 8.5 s | 8 / 10 s | as `enabled` |
| `price_per_second_usd` / `overhead_usd` | What one made clip is booked at | 0.0695 per second + 0.025 | AUTO |
| `image_price_usd` | What one made picture is booked at | USD 0.05 | AUTO |
| `object_call_usd` / `object_gate_usd` | What one drawing sheet and each drawing's check are booked at | USD 0.04 / 0.007 | AUTO |
| `video_cap_clips` / `image_video_cap` / `object_video_cap` | Most made per video | 2 / 4 / 1 sheet | AUTO |
| `object_max_per_call` | Drawings on one sheet | 6 | AUTO |
| `account_cap_usd` | Ceiling per paying account per month, all three types together | USD 3.00 | AUTO |
| `clip_account_cap_usd` / `image_account_cap_usd` / `object_account_cap_usd` | Per-type share of that ceiling | USD 1.75 / 1.00 / 0.15 | AUTO |
| `test_account_cap_usd` / `image_test_account_cap_usd` / `object_test_account_cap_usd` | The same for test accounts | USD 3.00 / 1.00 / 0.30 | AUTO |
| `share`, `floor_usd`, `credit_cost_usd`, `credits_per_month`, `kept_usd_month`, `kept_usd_year` | The formula behind a paying account's allowance: half of what is left after a USD 1 floor and the credits' cost | 0.5, 1.00, 0.20, 120, 30.83, 25.70 (old Max pricing) | AUTO; values out of date |
| `platform_day_usd` / `platform_month_usd` | Whole-platform budget for made clips | USD 10 / 150 | AUTO |
| `image_day_usd` / `image_month_usd` | The same for pictures | USD 3 / 40 | AUTO |
| `object_day_usd` / `object_month_usd` | The same for drawings | USD 1 / 10 | AUTO |
| `test_day_usd` / `test_month_usd`, `image_test_*`, `object_test_*` | Budgets for test accounts | 2 / 20, 1 / 10, 0.5 / 5 | AUTO |
| `min_demand` / `min_demand_tight` / `tight_share` | Videos that must have asked for a clip before it is made; stricter once half the day's budget is spent | 1 / 2 / 0.5 | AUTO |
| `demand_join_score` | Two requests this alike count as the same request | 0.80 | AUTO |
| `search_min_score` | Lowest match at which a library clip is even checked | 0.35 | AUTO |
| `reuse_min_score` | Request vs library clip: at or above, the existing clip is reused and nothing is made | 0.62 | AUTO |
| `image_reuse_min_score` | The same for pictures | 0.62 | AUTO |
| `object_sure_score` | A drawing found by meaning below this is not trusted; the asked drawing is made | 0.55 | AUTO |
| `gate_min_score` | Pass score of the quality judge for a made clip | 7 of 10 | AUTO |
| `MIN_QA_SCORE` | Pass score of the quality check for a library picture | 7 of 10 | AUTO |
| `MIN_LENGTH_SHARE` / `MIN_MOTION` / `MAX_CUT_RATIO` | Technical gate of a made clip: length, real motion, no cut | 0.9 / 0.5 / 6.0 | AUTO |
| `gen_timeout_s` | The clip maker is abandoned after this | 150 s | AUTO |
| `image_timeout_s` | The picture maker is abandoned after this | 75 s | AUTO |
| `object_timeout_s` | Planning waits at most this long for drawings | 30 s | AUTO |
| `start_deadline_s` | Nothing is started later than this into a scene's preparation | 60 s | AUTO |
| `WAIT_AFTER_S` | Extra wait after the maker's own limit (checks, storing) | clips 40 s; pictures 20 s | AUTO |
| `LOCK_S` | Two videos asking for the same thing: the second does not make it again within this time | clips 600 s; pictures 300 s | AUTO |
| `people` / `motion` | Fields of a made item's brief: only `none`, `hands`, `distant` people; only `slow` or `moderate` motion | else refused | AUTO |
| `tracer` | Deploy step for the drawing helper on prod | exists in the prod deploy script | prod: unconfirmed |
| `kill_switch`, `edit`, `own_photos`, `too_late`, `too_long`, `low_demand`, `in_flight`, `library_hit`, `cap_video`, `cap_account`, `cap_account_type`, `budget_day`, `budget_month`, `gate_rejected`, `policy_refused` | Logged reasons why nothing was made (switch off, an edit, own photos or deck, too late, scene too long, too few requests, already being made, already in the library, a cap or budget reached, quality or safety refusal) | - | AUTO |
| `VERSION` (safety policy) | Version of the safety policy for made media | `2026-11-27b`, 16 areas | AUTO |
| `MODERATION_MODEL` / `MODERATION_MAX_SCORE` | Provider moderation used as a second gate; refused at or above this score in any category | `omni-moderation-latest` / 0.2 | AUTO |
| `retention=working` | Tag on stock clip copies: deleted after 7 days, re-fetched on a later edit | on | AUTO, LIVE |

---

## 5.9 At a glance

| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Photos from this device (`media`) | attach button (web, iPhone, Android), API | none | LIVE |
| Photos from My media (`library_media`) | My media in the attach sheet, API | none | LIVE |
| Photo format and size | automatic (apps make a 2048 px JPEG) | JPEG, 10 MB | LIVE |
| Photo uploads per day | server | 2,500 | LIVE |
| Photos and videos per video, technical | fixed | 500 | LIVE |
| Photos and videos per video, by plan (`photos_per_video_free/pro/max`) | server knob | Free 30, Pro 200, Max 500 (code defaults; stored value unconfirmed) | LIVE, PLAN |
| Price of attachments (`pricing_model`, `attachments_free`, `attachments_per_credit`) | server knob | v1: free; v2: 20 free, then 1 unit per 7 | prod: unconfirmed |
| Photo order (`timeline_order_on`) | server knob | on: by capture time | AUTO |
| Photo reading, repeats, story, voice (first person / narrator) | automatic | always | AUTO |
| Moment layout (`single`, `sequence`, `collage`) and pace (sparse, balanced, dense) | automatic | by seconds per photo | AUTO |
| Photos shown per length | automatic | about 51 per minute | AUTO |
| Collage style (`mosaic`, `polaroids`, `grid`, `filmstrip`, `stack`) | automatic | director's choice | AUTO |
| Frame style (`polaroid`, `matte`, `tilted`, `film`, `pinned`) | automatic | polaroid | AUTO |
| Chapter cards | automatic | from 3 chapters | AUTO |
| Whole photo over blur vs crop | automatic | whole when the crop would cut much; no face detection | AUTO |
| Photo size in 4K | automatic | up to 4096 px (apps send 2048) | AUTO |
| Time and place of photos and videos (consent `photo_meta`, field `media_meta`) | first-upload question, Settings | OFF | LIVE |
| Photo safety review (`PHOTO_REVIEW`) | server | on | AUTO |
| Empty prompt with media | leave the box empty | "Tell the story of these photos and videos." | LIVE |
| Auto length from attachments, short / long words | length Auto + words | 3 s per photo, at least 30 s | LIVE |
| Research skipped for a personal story | server knob | on | AUTO |
| My media search, "Photos from your prompt" | My media picker | - | LIVE |
| Use my media automatically | - | - | PLANNED |
| Collections | My media | - | LIVE |
| No duplicates in My media | automatic | on | AUTO |
| My media storage | by plan | Free 2 GB, Pro 100 GB, Max 300 GB | LIVE, PLAN |
| Per-photo notes, manual photo order, replace a photo in the editor | - | - | PLANNED |
| Clip file format, size, picture limits | automatic check | MP4/MOV/WebM, 150 MB+ | LIVE |
| Seconds used per clip (`video_clip_seconds`) | server setting | 15 s (3 to 20) | AUTO; prod: unconfirmed |
| Clip sound (`use_audio`) | web switch, apps, API | app's switch; My media bare id = on | LIVE |
| Clip analysis and safety | automatic | always | AUTO |
| Clip placement (`fit`: fill / fit / card) | automatic | rule | AUTO |
| My media pick (`library_media` `{id,start,sound}`) | picker on all apps, API | start 0, sound on | LIVE |
| Every clip used / capacity thinning | automatic | 85 % of seconds for pictures | AUTO |
| Order by capture time | automatic | on | AUTO; prod: unconfirmed |
| Own media only (`own_media_only`) | API (and team defaults) | off | LIVE |
| My media video limits | Media tab | 10 / 500 / 1000 videos; 1 / 60 / 200 GB | LIVE; PLAN |
| Whole-file upload | automatic (web, iPhone, Android) | videos over 20 s | LIVE |
| Hidden-video allowance and lifetime | server settings | 20 GB, 7 days | AUTO; prod: unconfirmed |
| Long-video understanding (`video_understanding`) | automatic; prompt steers picks | on | LIVE; prod: unconfirmed |
| Wait for understanding / cuts | server settings | 20 min / 10 min | AUTO |
| Keep my recording (recording-led route) | prompt; split layout; dub | story video | LIVE |
| Recording-led length | automatic | the recording's length | LIVE |
| Subtitles on a recording | Subtitles switch, prompt | language spoken | LIVE |
| Second voice (`dub`) | prompt, API | off | OFF; prod: unconfirmed |
| Cut (clean / highlights) | prompt | none | LIVE |
| Frame shape (orientation) | prompt, aspect control | words, then form, then recording | LIVE |
| Crop (`fill` / `fit`) | prompt | rule (35 % / 1.5x) | LIVE |
| Layout (`layout`) | settings sheet, API, prompt | `auto` | LIVE |
| Sketchboard look beside recording (paper / night / neon) | prompt | paper; neon with a cut-out | LIVE |
| Person cut-out (`cutout`) | settings sheet, API, prompt | `off` | LIVE; `person` EXPERIMENTAL |
| Polish my voice (`voice_polish`) | settings switch, API | off | LIVE |
| Trim pauses and fillers (`voice_polish_tighten`) | settings sub-switch, API | off | LIVE |
| Soften skin (`soften`) | settings switch, API | off | EXPERIMENTAL |
| Start with the best moment (`cold_open`) | form switch, API, prompt | off | LIVE; prod: unconfirmed |
| Pictures and music over the recording | prompt | none | LIVE; prod: unconfirmed |
| Colour grade | prompt | auto | LIVE |
| On-screen text (overlays) | prompt | none | LIVE |
| Photos + videos per video | plan | 30 / 200 / 500 | PLAN |
| New clip analyses per day | plan | 3 / 10 / 25 | PLAN |
| Analysis spend per account per day | plan | USD 0.50 / 2 / 5 | PLAN; prod: unconfirmed |
| Global analysis and understanding ceilings | server settings | USD 5 a day each | AUTO |
| Clip upload pause / short-clip path retired | team switches | not paused / not retired | AUTO |
| Decks and documents switch (`deckToVideo`) | Server | On in prod settings and in QA (QA's flag is outside the repo) | LIVE |
| File format (`format`) | The file you attach | None; pptx, pdf, docx, txt, md, rtf | LIVE |
| Deck size / slides | Fixed | 50 MB / 60 slides | LIVE |
| Document size / pages / characters | Fixed | 20 MB / 200 pages / 300,000 | LIVE |
| Documents per video | Fixed | 1 | LIVE |
| Daily uploads | Fixed | 10 decks or PDFs, 40 texts, 60 prepares | LIVE |
| Prepared file lifetime | Fixed | 2 days | AUTO |
| Safety cleaning (links, macros, hidden slides) | Automatic | Always | AUTO |
| Slide drawing, .pptx vs PDF | Which file you upload | LibreOffice for pptx, exact for PDF | AUTO |
| Fidelity warning (`fidelity`) | Automatic, pptx only | Shown when a font is missing or text is at risk | LIVE |
| Slide animations and builds | - | Not played | PLANNED |
| Slide role (title, agenda, section, closing, chart...) | Automatic | By layout and text | AUTO |
| Role (`documents[].role`, `deck`) | Chip on the file; API | `auto`: pptx deck, text files document, PDF scored | LIVE |
| Deck prompt (`prompt`) | Prompt box | "Explain this presentation clearly for a general audience." | LIVE |
| Deck length (`target_minutes`) | Length control | 20 s a slide, 30 s to 12 min, capped to the plan | LIVE |
| One step per slide, skips, two steps for dense slides | Automatic (speaker notes steer) | Every usable slide, in order | AUTO |
| Camera push and spotlight | Automatic | 3.5 % push; 8 % push plus dimming on a region | AUTO |
| Deck shape (`aspect`) | Format control | Web selects 16:9 | LIVE |
| Deck theme (`theme`) | Theme setting | `midnight` | LIVE |
| Deck look | - | Always Real; other looks replaced | AUTO |
| Deck language (`language`) | Setting; prompt words | Setting, then prompt, then deck, then app, then English | LIVE |
| Deck safety (text and single slides) | Automatic | Flagged slides left out; over half flagged refuses | AUTO |
| Deck price | - | Credits of the length only | LIVE |
| Deck retry | - | Not possible | LIVE |
| Document mode (`documents[].mode`) | Chip; API; prompt words (EN, ES) | `auto`, which means notes unless asked | LIVE |
| Document prompt (`prompt`) | Prompt box | "Make a video that tells the story in the attached text." | LIVE |
| Document text read by the writer | Server setting | First 36,000 characters | AUTO |
| Long paste to attached text (`paste_to_file_chars`) | Web paste | Server threshold | LIVE (web) |
| Document price | Server settings | 10 pages free, then 1 credit per started 10 | LIVE |
| Document safety | Automatic | Checked before charge | AUTO |
| Picture search order | automatic | own photo, library, stock | AUTO, LIVE |
| Legacy stock photos (Openverse, then Unsplash) | automatic | on in production | AUTO, LIVE |
| New picture search (`sourcing_v2_on`) | server knob | QA on, prod off | QA ONLY (prod: unconfirmed) |
| Share-alike pictures (`sourcing_allow_by_sa`) | server knob | off | OFF |
| Photo checker | automatic | on | AUTO, LIVE |
| Photo candidate pool (`stock_photo_pool`) | server knob | 6 (max 10) | AUTO |
| Stock clips: Pixabay, NASA | automatic | on | AUTO, LIVE |
| Stock clips: Wikimedia Commons | automatic | prod on | LIVE (QA unconfirmed) |
| Stock clips: Pexels | automatic | no key | OFF |
| Clip pool / tries / pass score (`stock_clip_pool`, `stock_clip_tries`, `stock_verify_min_score`) | server knobs | 12 / 3 / 7 | AUTO |
| Clip montage (2 to 4 clips) | automatic | director decides | AUTO, LIVE |
| No stock clips for current events | automatic | on | AUTO, LIVE |
| Credit lines and description credits | automatic | on, not switchable | AUTO, LIVE |
| VideoMK image library | automatic | tried first | AUTO (prod contents unconfirmed) |
| VideoMK clip library (reuse) | automatic | all plans | AUTO (prod contents unconfirmed) |
| Cartoon scene backdrops | automatic | by topic | AUTO, LIVE |
| Clips on demand | automatic | off | PLAN: Max, OFF by default (prod: unconfirmed) |
| Pictures on demand | automatic | off | PLAN: Max, QA ONLY (prod: unconfirmed) |
| Whiteboard drawings on demand | automatic | off | PLAN: Max, QA ONLY (prod: unconfirmed) |
| On-demand budgets | server knobs | see 5.6 table | AUTO |
| Only use my media (`own_media_only`) | iPhone, Android, API | on in apps when media attached; off in API | LIVE (no web control) |
| Ingredients (`ingredients`) | looks step, API | both stock kinds offered | unconfirmed (tracker: not live) |
| Stock photo ceiling (`max_images_per_minute`) | API only | 10 per minute | LIVE (API only) |
| Standard photo rate (`stock_images_per_minute`) | server knob | 10 (max 16) | AUTO |
| "Real footage" words in the prompt | prompt, EN and ES | topic decides | LIVE |
| Pick another picture | editor | checker's choice | LIVE |
| Never a bare text card (`media_invariant_on`) | server knob | QA on, prod off | QA ONLY (prod: unconfirmed) |
| Backgrounds under text scenes (`text_backdrops_on`) | server knob | QA on, prod off | QA ONLY (prod: unconfirmed) |
| Stock media filter | automatic | on | AUTO, LIVE |
| Safety policy for made media | automatic | on | AUTO |

## 5.10 Combinations

**Precedence, strongest first:**
1. A **deck** (presentation) excludes photos and videos: "A video can be made from a deck or from photos, not both." / "Un video se puede hacer con una presentación o con fotos, no con ambas." The web asks which to keep when you drop both.
2. A **recording-led** request (keep my recording, my voice) makes the recording the video; attached photos are not used and a line says so.
3. Otherwise photos and videos from the device and from My media mix freely: one total (500, or your plan's number), one story, one timeline by capture time. The same photo cannot be sent in both lists.
4. A **reference document** (script or notes) can be combined with photos and videos; only a deck blocks them. One document per video.
5. A **look** you chose is kept when media is attached; your media goes into that look's picture places. Only a deck sets its own look.
6. **Own media only** (`own_media_only`) or unticking the stock ingredients removes stock; without them "no stock" is only a rule given to the director. Own media only is ignored for a deck video, and the account default applies only when media is attached.
7. A **template** checks its media slots before pricing: missing, too many or the wrong kind is refused (`template_slot_missing`, `template_slot_too_many`, `template_slot_kind`).
8. `max_images_per_minute` limits stock photographs only; your own photos never count.
9. Length never causes a refusal for too many or too few items: VideoMK adapts (5.1.3). With Auto the attachments set the length.

**Own videos and recordings**
* Videos and photos together: allowed. They share one total per video and one footage budget.
* Videos and a deck: refused. A recording-led wish with a deck attached silently becomes a story video.
* Recording-led and photos: the photos are ignored, with one line.
* Recording-led and a fixed length shorter than the recording: story video with "Choose Auto...", unless you asked for highlights.
* Form fields win over the reading of your words: `layout: split`, `cutout`, `dub`. `off` and `auto` do not cancel what your words asked.
* Side-by-side layout forces 16:9, makes the video recording-led, and excludes pictures over the recording.
* Cut-out needs the side-by-side layout.
* A cut, a second voice, a narrator wish, or more than one recording each exclude the pictures-and-music edit step.
* Polish, tighten and soften do nothing unless the video keeps your recording.
* Music = Off also refuses the music bed on a recording-led video.
* First-video flow: a recording-led wish becomes a story video, with no line.
* Only one line of explanation is shown per video: the first that applies.

**Decks and documents**
* A deck excludes photos, My media and your own video clips. Sending both is refused before any charge: "A video can be made from a deck or from photos, not both." / "Un video se puede hacer con una presentación o con fotos, no con ambas." The same sentence is used for clips.
* A document never blocks photos or clips: they are the pictures, the text is the words.
* A deck and a document together are refused (one file per video). Web: "A presentation is its own video: remove it first to add a text."
* A deck overrides the look: any look other than Real becomes Real, with a note, never a refusal. The look picker should not offer other looks with a deck.
* A deck ignores "only my own media", presenters, characters, whiteboard, stock and generated media: it contains only your slides.
* On the web, picking a deck together with photos asks once: "A presentation is its own video. You picked it together with photos or videos: which should we use?" Adding a deck after photos, or photos after a deck, is declined with one line.
* Language order for a deck: setting, then words in the prompt, then the deck's language, then the app language, then English.
* Length order for a deck: the length you choose, then the 20-seconds-a-slide suggestion shortened to your plan (and to your credits with Auto length).
* Document mode order: the chip, then words in the prompt, then notes.
* A PDF: your role choice wins over the automatic score, unless the file cannot serve that role (no slide pictures, or no text).

**Stock and on-demand media**
* "Only use my media" beats everything in this part: no stock, no library, nothing made on demand, and the stock photo ceiling is ignored.
* A scene that names your own photo or clip never searches, whatever else is set.
* Leaving `stock_photo` or `stock_video` out of the ingredients removes that kind of stock; `max_images_per_minute: 0` removes stock photographs only, clips stay.
* A request that asks for fewer than 10 photos a minute keeps its number even when the server raises the standard rate.
* Current-events topics remove stock clips even if you asked for footage; your own clips still play.
* Order for a still: your photo, editor pick, VideoMK library, stock; a made-on-demand picture that arrives in time replaces the stock photo.
* Order for a clip: VideoMK clip library, stock clip, (Max) made clip, still photo, title card.
* Media is never made on demand for an edit, or for a video with your own photos or a deck.
* Unsplash is used only when no other source has a suitable photo.
* Cartoon backdrops serve only the shape they were drawn for (16:9 or 9:16).

## 5.11 Known gaps in this area

- **Photo limits in the documents are wrong.** The photo and My media documents still say 100 (and 300, and 600 uploads a day). The code says 500 in total, Free 30 / Pro 200 / Max 500, 2,500 uploads a day; the plan numbers are runtime knobs whose stored values nobody can read from the repository.
- **Day chapters and place names need a consent that is off by default.** The photo document still says the two switches are on by default. A creator who skips the question gets photos in attach order with no dates or places, and nothing tells them why.
- **A 4:3 photo is cropped in a 16:9 video**, centred, with no face detection; collage tiles also crop. "Never crop a face" holds for portrait and square photos, not for these.
- Second voice on Android: the app sends the chosen language in a part of the request the server throws away, so the choice is lost. Web and iPhone have no control. The feature is also switched off by default, so "dub it" gives subtitles and "not available yet".
- Silent fallbacks: a "keep my recording" request becomes a narrated video with no explanation when the app is older, the understanding service is off, a deck is attached, or it is the first-video flow. Polish and soften chosen in the form are likewise dropped without a word when the video is not recording-led.
- Cropping of people's own footage: outside the side-by-side layout, a recording or clip can still be cropped by up to 35 % to fill the frame. The owner's rule was to play an uploaded video whole at its own shape.
- Document pricing: pages after the first 10 are charged up to 200 pages (19 credits), but the writer reads only about the first 13 pages (36,000 characters). A creator pays for text that is not used and is told only inside the writer's instructions, not on screen.
- "Use as script" is not guaranteed: it is an instruction to the writer and nothing checks the narration against the text. A creator expects word-for-word narration.
- Production and QA give different videos for the same prompt: QA searches Wikipedia, archives and looser Openverse and repairs missing pictures; production by default searches Openverse and Unsplash only and shows a bare title card when nothing is found. Decide the production switches before launch.
- A creator cannot say "no stock" in words. Only the "Only use my media" switch works, the web app does not have it, and `max_images_per_minute` is sent by no app and does not stop stock clips.
- Max accounts can get an unlabelled AI-made picture in place of a real stock photo that was already found; Free and Pro get the photo. AI-made clips are credited "VideoMK library", not as AI-generated.
- The strict 16-area safety list covers only media VideoMK makes. Stock photos and clips rely on the source's adult filter and one sentence to the checker; clip sources were not confirmed to send any safe-search setting.


## 5.12 Try it

None of these was run for this guide; each states what the code supports.

1. **Empty prompt + 12 holiday photos, time-and-place consent given, length Auto.** Expected: about 45 s, first-person story in clock order, day and place in the narration, mostly single photos and short sequences, music-first opening.
2. **"A quick teaser of our wedding day" + 150 photos from My media, 1 minute, 9:16.** Expected: about 51 photos shown, dense pace (collages of 5 to 9), portrait photos fill the frame, the rest left out (repeats and poor ones first); the composer suggests a longer length first.
3. **"Tour of this flat for buyers, explain each photo" + 8 photos, 2 minutes, consent not given.** Expected: narrator voice, photo-by-photo narration, photos in the order attached, large single photos (sparse pace), no dates or place names.

**Own videos and recordings**
* Attach one 90-second talking-head video from My media, length Auto, prompt: "Keep my recording and my own voice, no narrator. Add English subtitles and cut the long pauses." Expected: a video of about 90 s or a little less, your picture and voice, burned-in English subtitles, long silences shortened.
* Attach a 16-minute trip video and 20 photos, length 2 minutes, sound on, prompt: "A recap of our weekend in Lisbon, with the best moments of the video." Expected: a narrated 2-minute video that mixes the photos with a few short moments cut from the long video, at least one moment shown, the video's own sound heard where people speak.

Evidence: notes/E_part_ownvideo.md

**Decks and documents**
* Attach a 10-slide .pptx with speaker notes; prompt "For the board of directors"; length left on Suggested; format 16:9. Expected: about 3:15 of narration, each slide shown whole in order with a spotlight on charts and table columns, agenda slide short or skipped, Real look, no stock.
* Attach 8 photos and a 3-page Word file with your story; prompt "Read it as written"; any look. Expected: a normal photo video whose narration follows your text closely (script mode chosen by the words), no extra credits for the document (under 10 pages).

**Stock and on-demand media**
* Prompt "The Apollo 11 landing, with real photos", 1 minute, 16:9, nothing attached. Expected on QA: photographs of the mission from Wikipedia/Commons and NASA with credit lines, no cartoon scenes; on production by default: Openverse or Unsplash photos, and a title card for any scene with no match.
* Prompt "Our weekend at the lake", your 12 photos attached, "Only use my media" on (iPhone or Android). Expected: every picture scene shows one of your photos, no stock, no credit lines; a scene with nothing fitting reuses one of your photos.

---
Evidence: notes/E_media_inputs.md
