# Video creation with VideoMK: the complete guide

**Baseline edition, 3 December 2026.** The first written inventory of everything a creator can change about how a video is made: every setting, every kind of
wording in the request, every automatic decision, every limit. VideoMK is going live as a very first MVP, so this guide will change a lot. Its job is to be
the fixed point to measure change against.

How it was made: six reviewers read the code of the main branch (commit `7bf8c81c`, 3 Dec 2026), the clients (web, iPhone, Android) and the design documents,
and wrote one chapter each. Every statement describes what the **code** does, not what a design document promised; where the two disagree the chapter says so.
Nothing was run live and nothing was spent. The raw audit notes, with file and line references for each fact, are in `docs/video_guide/evidence/`.

## 0. Read this first: three things about "today"

1. **The web and the phones are not the same server.** The web app (app.videomk.com) talks to **production**, which runs older code (commit `a0f57435`) and has
   several newer quality switches off. The iPhone and Android test builds talk to **QA**. No phone build points at production yet. So the same request can give a
   different video, and a different price, depending on which app you use. The matrix is in **Appendix M**. Where a chapter says `QA ONLY`, production lacks it.
2. **A lot of behaviour sits in about 150 server settings that are not in the repository.** The code gives their defaults; their live values on QA and
   production could not be read. Where a fact depends on one the chapter says **"prod: unconfirmed"**. Attaching a dated export of both servers' settings to this
   guide is the single most useful next step.
3. **Older design documents are partly wrong now.** Examples: the planner has no fallback any more; the photo limit is 500, not 100; no scene uses a "framed
   fallback"; text no longer appears word by word; cartoon cannot be started by words. The chapters state the code truth. A list of known document errors is in
   section 5.

Status labels used everywhere: **LIVE** a creator can use it today · **QA ONLY** on in QA, off in production · **PLAN: Pro / Max** needs that plan · **OFF** code
exists, switched off · **AUTO** VideoMK decides, no control · **PLANNED** design only · **EXPERIMENTAL** works, labelled so · **API only** the server accepts it, no app has a control.

## 1. How a video is made, in plain words

1. **You ask.** A request (10 to 10,000 characters), plus settings, plus optional photos, video clips, a presentation or a text document.
2. **The check.** VideoMK checks safety and whether the request can be made. It may ask one short question (two at most). Nothing is charged until this passes.
3. **The read.** Only the first 600 characters decide the language guess and the *kind* of video (explainer, news, how-to, list, history, travel, and 15 more).
4. **Research.** Facts come from Wikipedia in the video's language, or from the live web when the topic is recent or practical.
5. **One look.** VideoMK commits to a single look for the whole video: Real, Whiteboard, Cartoon, or a Mix of real pictures and drawn boards.
6. **The script.** The writer produces scenes ("beats"): one or two spoken sentences each, with a scene type. The script is then repaired and cut to fit the length.
7. **The pictures.** Your own media first; then stock photos and footage chosen by a vision model; then VideoMK's own libraries; then drawn scenes.
8. **The voice.** Each scene is spoken by an Amazon Polly voice chosen for the language, the subject and the region. Captions are timed from the audio.
9. **The music.** A model picks one of 40 instrumental tracks from the finished script. A soft whoosh marks scene changes.
10. **The render.** Scenes are drawn at the shape and size you chose (16:9, 9:16, 1:1, 4:5; 720p, 1080p, 4K), mixed to -14 LUFS, and the watermark and closing card are added.
11. **The check after.** Your first video is checked automatically (length, sound, black frames, captions) and made again once if it fails.
12. **After.** You can watch, download, share, edit (change words, photos, order, titles), try again, cancel or delete.

## 2. The seven layers of control, and who wins

| Layer | What it is | Where it is explained |
|---|---|---|
| 1. Safety and limits | What cannot be made; what your plan allows | Chapters 10 and 9 |
| 2. Your own material | Photos, clips, a recording, slides or a script file. A presentation always wins over a look; your own media keeps the look you chose | Chapter 5 |
| 3. Form settings | Made for, shape, quality, length, language, subtitles, music, colours, look, cast | Chapter 2, 4 |
| 4. The words of the request | Kind of video, tone, voice accent and gender, background, some looks, length (with Auto) | Chapter 3 |
| 5. Your answers to a question | Audience, tone, focus, one detail | Chapter 3 |
| 6. VideoMK's automatic decisions | The look under Auto, the scene mix, the voice, the music, pauses, motion | Chapters 3 to 7 |
| 7. Your plan and your server | Longest video, best quality, photo count, watermark; which features are switched on where | Chapter 9, Appendix M |

Precedence in short: **safety > plan limits > a presentation > your form choice > your words > automatic**. A form choice beats the same thing written in words
("look" field beats "as a whiteboard"); an exception is length, where your words only count if the length is Auto.

## 3. A video with no settings touched

Made for "Just a video" · 16:9 · 1080p · 3 minutes (shortened to your plan's longest; **a first video is 30 seconds**) · language of your request · subtitles on ·
voice chosen for you (Ruth for English, Lupe for Spanish, unless words, subject or phone region say otherwise) · music Auto · colours chosen by VideoMK · look Auto
(Real or Whiteboard) · watermark and closing card on Free. A **first video** for a new account is a 30-second Whiteboard ("Sketch") video unless you chose otherwise.

## 4. What do I set to get...? (recipes)

Each recipe says what the code supports; none was run for this guide. Chapter numbers show where the detail is.

| I want | Set this | Watch out for |
|---|---|---|
| A vertical hook-first short for TikTok, Shorts or Reels | Made for `tiktok`, `shorts` or `reels` (9:16), 30 to 45 s, captions on; put the hook and topic in the first 600 characters | Platform names written in the request do nothing; the iPhone sends `shorts` for TikTok. Ch. 2, 3 |
| A LinkedIn insight video | Made for LinkedIn (4:5, 1 min); words such as "for managers, calm, no hype" | Tone is read from your words, not a setting. Ch. 2, 3 |
| A 3 to 5 minute YouTube explainer | Made for YouTube, 16:9, 1080p (4K needs Max), look Auto or Whiteboard | Production writes fewer scenes per minute than QA. Ch. 3 |
| A whiteboard explainer of a process | Look Whiteboard (Sketch); best in 16:9 or 1:1 | Colours are ignored; "no whiteboard please" produces a whiteboard. Ch. 4 |
| A kids' video with talking characters | Look Cartoon (Experimental), cast 1 to 3 characters; two or three need at least 20 s | Cartoon can only be chosen in the form; vertical cartoon has few backdrops. Ch. 4 |
| A photo-story or memory video | Attach photos; leave Length on Auto (about 3 s per photo); allow "Photo time and place" in Settings for day chapters and place names | That consent is off by default. Phones default "Only use my media" on; the web never sends it. Ch. 5 |
| A video that keeps my own recording | Attach the video; options such as Polish my voice, Trim pauses, split layout | The video then has the recording's length and cannot be edited like others. Ch. 5, 8 |
| Slides to video | Attach a `.pptx` or PDF (up to 50 MB, 60 slides); the request is optional | Animations are ignored; cannot be combined with photos or clips. Ch. 5 |
| My own script spoken | Attach a text document and choose `verbatim` (or write "read it as written") | A script typed in the box is rewritten; even `verbatim` is cut to fit the length. Ch. 3, 5 |
| A video in French, German, Italian, Portuguese, Dutch, Polish or Finnish | Write the request in that language | The form only offers English and Spanish. Ch. 2, 3 |
| A British (or other) voice | Words: "with a British voice", "una voz mexicana" | No voice picker; "slow" or "fast" barely matters. Ch. 7 |
| Two voices talking | Words: "interview", "conversation", "dialogue"; or Cartoon with 2 to 3 characters | No pause scenes in a conversation. Ch. 4, 7 |
| No music | Music `Off` in the settings sheet | Typing "no music" does nothing. Ch. 7 |
| A product teaser | Made for Instagram feed or Reels, 30 s; describe the product, audience, one call to action | Product claims come only from what you wrote. Ch. 3 |
| A news-style recap | Describe the current event with dates; "latest" or a year triggers live web research | Web research silently removes stock video. Ch. 3 |
| No stock pictures at all | `Only use my media` on a phone, or untick the stock ingredients | No words in the request reliably mean "no stock". Ch. 5 |
| Fix one wrong word later | Video menu on web: "A word or name is wrong" | Prod availability unconfirmed. Ch. 8 |

## 5. The review: what to know about the videos (ranked)

This review is about **what the videos can and cannot do**: what the settings, the words of a request and the automatic decisions produce. App, plan, pricing and editor findings are
not in this table; they are parked in 5b. Each finding links to the chapter that holds the evidence. "Creator impact" is the reviewer's judgement from the audit, not a measured number.

| # | Finding (video functionality) | Creator impact | Ch. |
|---|---|---|---|
| 1 | **Production and QA make different videos from the same request.** Writer effort is higher on QA; a 1-minute video has 9 scenes on QA and 6 on production; nine picture features (style overlays, real backgrounds under text, maps v2, localized scene labels, denser picture sourcing and others) are on in QA and off in production by default. The web talks to production; the phone test builds talk to QA. | High | M, 3, 6 |
| 2 | **Live settings are unknown.** About 150 server settings decide video behaviour; their live values on QA and production are not in the repository, so many items say "prod: unconfirmed". | High | M |
| 3 | **Wishes that do nothing or backfire.** "No music", "no captions", "no narration", platform names and music styles in the request do nothing. "No whiteboard please" makes a whiteboard. "Plain white background" triggers a moving 3D loop and a paper theme. Length words ("make it 2 minutes") only work when the length is Auto. | High | 3, 4, 7 |
| 4 | **A pasted script is always rewritten.** The only "use my text" route is an attached document in `verbatim` mode, and even that is cut to fit the length. The existing prompt guide implies otherwise. | High | 3 |
| 5 | **Only the first 600 characters decide the kind of video and the language guess**, although a request can be 10,000 characters. A long request that ends with "make it a funny top 5" gets a plain explainer. | Medium | 3 |
| 6 | **No voice choice and no music choice.** Voice follows words, then the subject, then the phone's region (the web sends none, so the same request can get a different accent on web and phone). "Slow" or "fast" barely changes anything. Music follows the script's mood; the music model never sees the request. | Medium | 7 |
| 7 | **Narration language can only be forced to English or Spanish.** The other seven (French, German, Italian, Portuguese, Dutch, Polish, Finnish) happen only when the request is written in that language. Per-character languages and the translation line are reachable only through the API. | Medium | 2, 3, 4 |
| 8 | **What you ask for can quietly become something else.** A planned chart, map or equation can turn into a text card; scene labels such as "EXAMPLE" and "Source:" stay English in a Spanish video on production; calm videos have one transition (a crossfade) and one photo move; the thumbnail cannot be chosen. | Medium | 6 |
| 9 | **Cartoon is chosen only in the form, and vertical cartoon is thin** (2 backdrops in 9:16, 3 in 4:5); a whiteboard video with your own video clips may fail (read from the code, not run). | Medium | 4 |
| 10 | **Photos:** the time and place consent is off by default, so there are no day chapters or place names; "never crop faces" is only partly true (a 4:3 photo is cropped to fill 16:9). | Medium | 5 |
| 11 | **The fact check is partial** (at most 14 scenes, none with your own media), and a script that cannot be repaired now **fails the video** (refund) where the old planner stepped in. | Medium | 3 |
| 12 | **The safety fallback screen knows only English and Spanish.** If the model check cannot run, a harmful request in French or German passes that screen (the director's own check remains). | Medium | 10 |
| 13 | **Documentation drift about video features.** The planner, skills, research, short-video, element, music, photos and responsive-layout documents describe things that no longer exist; the existing prompt guide promises behaviours the code does not have. | Medium | all |

Each chapter ends with its own "Known gaps in this area" list, which is longer than this table and also contains app-side items.

### 5b. Parked: not about video functionality (kept for reference)

* **Free accounts cannot create on production: intentional and known (owner).** Not a gap.
* Price differs by server; the apps' 4K note says 3x while production charges 6x; "Premium looks" and "priority queue" are listed as Max benefits and do nothing; dictation and clip analysis cost money and are not priced in credits.
* The clients differ: phones default "Only use my media" on and the web never sends it; Square cannot be picked in the phones' new sheet; the iPhone has no watermark control or plan locks; Android's "Dub my recording" does nothing; the web "Subtitles" setting is a dead switch.
* Editor: voice, music and effects cannot be changed in any app; "Music mood" changes nothing audible (read from the code, not run); only 8 of 43 scene types are editable visually; no "make this scene again"; no version history; turning on paid edits would break Publish.
* `?createV2=1` works on production and unlocks unreleased controls for anyone with the link.
* A blocked person is never told why and has no self-service appeal; some refusals are in technical English.

## 6. How to read the rest

| Chapter | What it covers |
|---|---|
| [2. The create screen](video_guide/ch02_create_screen.md) | Every setting: platform, shape, quality, length, language, subtitles, music, colours, style, motion, own-media options, per-client differences |
| [3. Writing the prompt](video_guide/ch03_prompt.md) | What the words change: kinds of video, every wording trigger (EN/ES/other), length, language, research, scripts and documents |
| [4. Looks, characters, backgrounds](video_guide/ch04_looks.md) | Auto, Real, Whiteboard, Cartoon, Mix; the cast; conversations; per-character languages; animated and 3D backgrounds |
| [5. Your own material](video_guide/ch05_media.md) | Photos, My media, video clips and recordings, decks, documents, stock and on-demand media |
| [6. What a video is made of](video_guide/ch06_scenes.md) | The 43 scene types, themes, captions, motion, transitions, thumbnail |
| [7. Voice, music, sound](video_guide/ch07_voice_music_sound.md) | The 55 voices, casting rules, 40 music tracks, effects, mix |
| [8. After the first render](video_guide/ch08_editing_outputs.md) | Editor, fix a word, try again, cancel, delete, outputs, first-video rules |
| [9. Plans, credits, limits, watermark](video_guide/ch09_plans_credits.md) | Free, Pro, Max; costs; free credits; watermark |
| [10. What cannot be made](video_guide/ch10_safety.md) | Safety, unsupported requests, adaptations, refusals |
| [Appendix M](video_guide/appendix_m_what_is_on_where.md) | What is on where: QA, production, phones |
| [Appendix X](video_guide/appendix_x_master_matrix.md) | Master matrix: every variable, where to set it, its default, its status |
