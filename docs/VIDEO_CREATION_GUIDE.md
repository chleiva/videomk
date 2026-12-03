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

## 5. The review: what to know and what to fix (ranked)

The most important findings from the audit, for a quality review before and after launch. Each links to the chapter that holds the evidence. "Creator impact"
is the reviewer's judgement from the audit, not a measured number.

| # | Finding | Creator impact | Ch. |
|---|---|---|---|
| 1 | **Two worlds.** Web = production (older code, fewer quality features); phones = QA. Same request, different video and price. | High | M, 2 |
| 2 | **Live settings are unknown.** About 150 runtime settings decide behaviour; their live values are not in the repository. | High | M |
| 3 | **A new Free person cannot make a video on production today.** The web sends Free accounts to an app that is not in the stores. | High | 9 |
| 4 | **Wishes that do nothing or backfire.** "No music", "no captions", "no narration", platform names, music styles do nothing. "No whiteboard please" makes a whiteboard. "Plain white background" triggers a moving 3D loop and a paper theme. Length words only work with Auto. | High | 3, 4, 7 |
| 5 | **A pasted script is always rewritten**, and `verbatim` documents are still cut to length. The existing prompt guide implies otherwise. | High | 3 |
| 6 | **Only the first 600 characters decide the kind of video and the language guess**, although prompts can be 10,000 characters. | Medium | 3 |
| 7 | **Price differs by server and the apps misstate 4K** (note says 3x; production charges 6x). "Premium looks" is sold as a Max benefit and nothing uses it. Dictation and clip analysis cost money but are not priced in credits. | High | 9 |
| 8 | **No voice picker, no music choice.** The web sends no region, so the same prompt gets different voices on web and phone. "Slow voice" barely changes anything. The web editor's "Music mood" changes nothing audible. | Medium | 7, 8 |
| 9 | **Seven languages cannot be chosen in the form**; per-character languages and the translation line have no control in any app. | Medium | 2, 4 |
| 10 | **Clients behave differently.** Phones default "Only use my media" on, web never sends it; Square cannot be picked in the phones' new sheet; iPhone has no watermark control or plan locks; Android's "Dub my recording" does nothing; the web "Subtitles" setting is dead. | Medium | 2 |
| 11 | **Scenes can silently turn into text cards**; labels like "EXAMPLE" and "Source:" stay English in a Spanish video on production; one transition (crossfade) and one photo move; no thumbnail control. | Medium | 6 |
| 12 | **Editing is thin and uneven.** Voice, music, effects cannot be changed in any app; most scene types cannot be edited visually; no "make this scene again"; no version history; turning on paid edits would break Publish. | Medium | 8 |
| 13 | **Cartoon only through the form; vertical cartoon is thin** (2 backdrops in 9:16, 3 in 4:5); whiteboard with own video clips may fail (not run). | Medium | 4 |
| 14 | **Photos:** time and place consent is off by default, so no day chapters or place names; "never crop faces" is only partly true (a 4:3 photo is cropped to fill 16:9). | Medium | 5 |
| 15 | **The fact check is partial** (at most 14 beats, none with own media); a script that cannot be repaired now **fails the video** (refund) where the old planner stepped in. | Medium | 3 |
| 16 | **Safety fallback knows only English and Spanish**; a blocked person is never told why and has no self-service appeal; some refusals are technical English. | Medium | 10 |
| 17 | **`?createV2=1` works on production** and unlocks unreleased controls for anyone with the link. | Low | 2 |
| 18 | **Documentation drift.** Planner, skills, research, short-video, element, music, photos and responsive-layout documents and the requirements tracker describe things that no longer exist or are not current. | Medium | all |

Each chapter ends with its own "Known gaps in this area" list, which is longer than this table.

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
