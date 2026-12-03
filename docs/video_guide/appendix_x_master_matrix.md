> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](appendix_m_what_is_on_where.md) · [guide index](../VIDEO_CREATION_GUIDE.md)

# Appendix X. Master matrix: every variable in the guide

Generated from the "At a glance" table that closes each chapter, so nothing is retyped. Read the chapter for what a value means and for the limits. Status labels: LIVE, QA ONLY, PLAN: Pro / Max, OFF, AUTO, PLANNED, EXPERIMENTAL, API only; "prod: unconfirmed" means production's switch value is not in the repository.

## Chapter 2. The create screen

[Chapter file](ch02_create_screen.md)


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

## Chapter 3. Writing the prompt

[Chapter file](ch03_prompt.md)


| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Prompt text (`prompt`) | Create text box, API | required unless media or a document is attached; 10 to 10,000 characters | LIVE |
| Kind of video (`skills`) | prompt words, first 600 characters | `explainer-education` | LIVE, AUTO |
| Visual topic | automatic | off | LIVE; stricter rule QA ONLY |
| Vague request rule | prompt of 8 words or fewer | off | LIVE, AUTO |
| Fiction words | prompt | off | LIVE |
| Answers (`brief`) | the question VideoMK asks, API | none | LIVE |
| Attached document mode (`documents.mode`) | chip, prompt words, API | `brief` | LIVE |
| Research mode | automatic, steered by words | encyclopedia | LIVE (web: prod unconfirmed) |
| Fact check | automatic | on, not with own media | LIVE, AUTO |
| Producer's plan (`treatment`) | admin flag | off | OFF |
| Length words | prompt, only with Auto length | none | LIVE (EN, ES) |
| Look, character, background words | prompt | none | LIVE (EN, ES); cartoon by words never |
| Voice wish words | prompt | region default | LIVE |
| Conversation words | prompt | one narrator | LIVE (EN, ES) |
| Scene requests | prompt | writer decides | LIVE, by the writer |
| Coding topic words | prompt | none | LIVE |
| Call to action | prompt | none | LIVE |
| Own-media order words | prompt | date order | LIVE |
| Scenes and words per length | automatic | table in 3.6 | AUTO; 7 s scenes QA ONLY |
| Length fit steps | automatic | on | LIVE, AUTO |
| Short-form rules | length under 60 s | n/a | LIVE, AUTO |
| Long-form sections and chapters | length 4 min or more, no photos | n/a | LIVE, AUTO |
| Opening and ending rules | automatic | on | LIVE, AUTO |
| Scene mix, caps, photo and clip limits | automatic | 3.7 | LIVE, AUTO |
| Silent holds | automatic | rare | LIVE, AUTO |
| Mood (`mood`) | automatic | `calm` | AUTO |
| Maps pass, timeline fixes | automatic | off | QA ONLY (prod: unconfirmed) |
| Video language (`language`) | form (EN, ES), prompt words, prompt language | prompt language | LIVE |
| Region and accent | device, prompt words | device region | LIVE, AUTO |
| Number style | automatic by language | n/a | LIVE, AUTO |
| Fixed scene words translated | automatic | English | QA ONLY (prod: unconfirmed) |
| Name respelling for the voice | automatic | on | LIVE, AUTO |
| Characters in different languages | prompt words plus Cartoon selected | off | LIVE, EXPERIMENTAL |
| Per-character language, translation on/off (`cast`, `translation`) | form/API | auto | accepted but not applied |
| Platform guides, always-on guides | none | not used | OFF |
| Script writer effort | server | medium (production), high (QA) | AUTO |
| First-video check | automatic | on in production | LIVE |

## Chapter 4. Looks, characters, backgrounds

[Chapter file](ch04_looks.md)


| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Look (`look`) | Web, iPhone, Android tiles; API | `auto` | LIVE |
| Auto's choice (Real or Whiteboard) | automatic | Real unless the topic is an explainer and nothing blocks Whiteboard | AUTO |
| First video = 30 s sketch | automatic | on | LIVE (QA and prod) |
| Real / Whiteboard by words | prompt (EN, ES) | none | LIVE |
| Legacy `style`, `presenter` | API | `auto` | LIVE (older apps) |
| Ingredients (`ingredients`) | Web, iPhone, Android; API | Real: stock videos + photos + own media; Whiteboard: sketch | LIVE |
| Mix | Mix tile or ingredients; API | off | LIVE, EXPERIMENTAL |
| Sketch style (`sketch_style`) | Web, iPhone, Android; API | `paper` | LIVE |
| Board scenes in normal videos | automatic | on | AUTO; prod: unconfirmed |
| Drawing library, ink, handwriting, pacing, camera | automatic | | AUTO |
| Drawings made on demand | automatic | off | QA ONLY, PLAN: Max |
| Bigger sketchboard layout | automatic | | QA ONLY |
| Cartoon look | Web, iPhone, Android tile; API | off | LIVE, EXPERIMENTAL |
| Cast (`cast`) | faces under Cartoon; API | `auto` (by topic) | LIVE |
| Conversation (2 or 3 characters) | pick faces; API | one presenter (two for kids/fun videos of 30 s+) | LIVE |
| Board beside characters (`extras: ["board"]`) | switch under Cartoon; API | off | LIVE |
| Hidden human presenters | API by id | off | QA ONLY |
| Cartoon place / drawn ground | automatic, by topic | | AUTO |
| Cartoon framing and motion version | automatic | older layout by code default | QA: newer; prod: unconfirmed |
| Gestures, mouth, idle life | automatic, from the words | | AUTO |
| Own media staging in cartoon | automatic | "hero" screen | AUTO |
| Language per character | API; words inside a selected cartoon | video's language | LIVE, API only |
| Translation line (`translation`) | API | `auto` | LIVE, API only |
| Colors (`theme`) | Web, iPhone, Android; API | script writer picks | LIVE |
| Background | iPhone, Android chips (add words); words in the prompt | VideoMK picks by mood | LIVE |
| Animated background style | automatic | by mood | AUTO |
| 3D loop | words / chips; else automatic | by mood and theme | LIVE |
| Blurred real picture under text scenes | automatic | | QA ONLY |
| Experimental tag list | runtime setting | Cartoon | LIVE |
| One-time experimental refund | runtime setting | off | OFF by default; prod: unconfirmed |

---

## Chapter 5. Your own material

[Chapter file](ch05_media.md)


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

## Chapter 6. What a video is made of

[Chapter file](ch06_scenes.md)


| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Scene type per beat (43 types) | Not settable; words steer; editor after | Planner decides | AUTO, LIVE |
| Scene menu by look, length, media | Look, length, media | Normal menu | AUTO, LIVE |
| Per-video budgets (kinetic 3, code 4, equation 3, labelled photo 3, map 3) | Not settable | As listed | AUTO, LIVE |
| Opening never a title card | Not settable | On for new real-look videos | AUTO, LIVE |
| Stock photo budget | `max_images_per_minute` | 10 per minute | LIVE |
| Board inserts in a normal video | Not settable | On | AUTO, LIVE |
| List look and colour (`style`, `accent`) | Not settable | Planner decides; `rail`, theme colour | AUTO, LIVE |
| Diagram look (`cards pills ladder stack`) | Not settable | `cards` | AUTO, LIVE |
| Chart kind (`bar`, `line`) | Not settable | `bar` | AUTO, LIVE |
| Map mode (`focus regions points route arcs`) | Not settable | Planner decides | AUTO, LIVE |
| Maps v2 and locator globe | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Photo frame and collage layout | Not settable | `polaroid`; collage by photo count | AUTO, LIVE |
| Icon card look (`illustration photo type`) | Not settable | `illustration` | AUTO, LIVE |
| Own clip placement and effects (`fit`, `start`, `freeze`, `reverse`, `loop`) | Planner; editor | `fill`, no effect | AUTO, LIVE |
| Colors (`theme`) | Create options, API, editor | Planner picks; else `midnight` | LIVE |
| Dark card colours for night / neon sketch videos | Via sketch style | Paper | AUTO, LIVE |
| Fonts | Not settable | Inter | AUTO, LIVE |
| Subtitles (`captions`) | Create switch, API, editor | On | LIVE |
| Subtitle style, size, position | Not settable | One style per shape | AUTO, LIVE |
| Translation line (`translation`) | API / conversation options | `auto` | LIVE |
| One-line 9:16 subtitles | Not settable | Off | QA ONLY (prod: unconfirmed) |
| Scene words in the video's language | Not settable | English | QA ONLY (prod: unconfirmed) |
| Number format by language | Language of the video | Follows language | AUTO, LIVE |
| Transition between scenes | Not settable | 0.4 s crossfade | AUTO, LIVE |
| Photo moves, headline motion, item reveals, count-ups | Not settable | As in 6.5 | AUTO, LIVE |
| Big word on a picture | Not settable | Rare | AUTO, LIVE |
| Reduced motion (`reduced_motion`) | Device setting via app, API | Off | LIVE |
| Motion (`motion_style`) | Create row when offered, API | `calm` | OFF, EXPERIMENTAL (prod: unconfirmed) |
| Style (`visual_style`) | Create row when offered, API | `auto` | QA ONLY (prod: unconfirmed) |
| Real backgrounds under text scenes | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| No placeholder cards (media invariant) | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Redesigned flows (flow v2) | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Text contrast guarantee | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Pacing repair, 7-second scenes | Not settable | Off in prod by default | QA ONLY (prod: unconfirmed) |
| Moving backgrounds | Prompt words; automatic | VideoMK decides | LIVE |
| Video title | Request; editor | Planner writes | LIVE |
| Closing card | Watermark setting | Per plan | LIVE |
| Thumbnail | Not settable | Frame about 20% in | AUTO, LIVE |
| Link-preview card | Not settable | Frame plus title and mark | AUTO, LIVE |
| Designed cover as first frames | Not settable | Off | OFF |
| Pause beats | Editor after creation | Rare; none under a minute | AUTO, LIVE |
| Silences around speech, length stretch | Not settable | 0.40 s / 0.55 s | AUTO, LIVE |

## Chapter 7. Voice, music, sound

[Chapter file](ch07_voice_music_sound.md)

| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Voice (who speaks) | nowhere; prompt words | by language, subject, region | AUTO, LIVE |
| Accent | prompt words | subject of the text, then phone region | LIVE |
| Voice gender | prompt words | default voice of the language | LIVE |
| Named voice | prompt words | none | LIVE |
| Voice pace wish | prompt words | none | LIVE (weak) |
| Conversation with several voices | prompt words | one narrator | LIVE |
| Speaking speed, emphasis, emotion | not settable | voice's own | AUTO |
| Pause scenes | not settable (tone of the prompt) | few or none | AUTO, LIVE |
| Foreign-name respelling, register retakes, language guard | not settable | on | AUTO, LIVE |
| One Spanish variant (`speech_variant_lock`) | server switch | off | OFF |
| Music (`music`) | Create settings on web, iPhone, Android; API | `auto` | LIVE |
| Music track | not settable at Create | AI pick from 40 | AUTO, LIVE |
| Music loudness, ducking, fades, loop | not settable | fixed | AUTO |
| Transition whoosh | not settable | on | AUTO, LIVE |
| Other sound effects (`set_sfx`) | editor API only | none | LIVE (API only) |
| Sound-effects library (`sfx_library_on`) | server switch | off | OFF |
| Polish my voice (`voice_polish`) | Create (own recording) | `off` | LIVE in code |
| Tighten pauses (`voice_polish_tighten`) | Create (own recording) | `off` | LIVE in code |
| Dubbing (`dub`) | Create (own recording) | `off` | OFF, EXPERIMENTAL |
| Better dictation | Settings | device dictation | PLAN: Pro / Max |
| Loudness target | not settable | -14 LUFS | AUTO |

## Chapter 8. After the first render

[Chapter file](ch08_editing_outputs.md)

| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Preview (draft) | editor, all apps | none | LIVE, free |
| Publish | editor, all apps (web after a preview) | none | LIVE, free today |
| Scene words | editor, all apps | as made | LIVE |
| Scene visual (8 form kinds) | web editor | as made | LIVE |
| Another photo | editor, all apps | AI's pick | LIVE |
| Add scene | web editor | none | LIVE |
| Delete / reorder scene | editor, all apps | as made | LIVE |
| Title | editor, all apps | AI's title | LIVE |
| Subtitles on/off | iPhone, Android editor | as chosen at Create | LIVE |
| Theme (`midnight`, `paper`, `sunrise`) | web editor | as made | LIVE |
| Mood (`calm`, `bright`, `tense`) | web editor | as made | LIVE (no audible effect) |
| Chapter title | web editor | AI's chapters | LIVE |
| Description, pause length, music track, sound effect, voice, speaker | API only | as made | LIVE (API only) |
| Fix a word (`fix_word`) | video menu (web) | none | QA; prod: unconfirmed |
| Remember this spelling | fix-a-word sheet | off | QA; prod: unconfirmed |
| Edits per day | not settable | 60 | LIVE |
| Edit pricing (`edit_pricing_on`) | server switch | off (free) | OFF |
| Edit length rule (`edit_length_rule_on`) | server switch | off | OFF |
| Try again | video card | up to 3 | LIVE |
| Cancel / Delete | video card | none | LIVE |
| Download MP4 | watch page / apps | none | LIVE |
| Share link | web watch page | off per video | prod: unconfirmed |
| Poster, GIF, description text | not settable | automatic | AUTO |
| First-video rules | automatic | 30 s, Sketch | LIVE |

## Chapter 9. Plans, credits, limits, watermark

[Chapter file](ch09_plans_credits.md)


| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Plan | not on sale | Free | OFF (purchases) |
| Longest video | by plan | 45 s / 5 min / 12 min | LIVE |
| 4K | by plan | off | PLAN: Max |
| Photos + videos per video | by plan | 30 / 200 / 500 | LIVE |
| Welcome and weekly credits | automatic | 30 and 30 on prod | LIVE (phones only; no prod phone build) |
| Price list v2, credits in tens | server | on prod | LIVE |
| Per-look price floor | server | off on prod | QA ONLY |
| Long-video and attachment charges | automatic | first 20 items and 20 s free | LIVE |
| Document pages charge | automatic | 10 pages free | LIVE |
| Cut-out, dub, split-layout charges | with those options | - | LIVE / dub QA ONLY |
| Paid edits | server | off | OFF (prod: unconfirmed) |
| Staged cancel (keep credits for work done) | server | full refund | prod: unconfirmed |
| Watermark `mode` | web, Android | by plan | LIVE |
| Watermark `position` | web Settings | `auto` | LIVE |
| Watermark `presence` | Android | by plan | PLAN: Pro for `moments` |
| Watermark `size`, `opacity`, `style`, `end_card` | API only | small, 0.9, mark, off | LIVE (API only) |
| Own logo | web Settings | none | PLAN: Max |

## Chapter 10. What cannot be made

[Chapter file](ch10_safety.md)


| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Safety check | automatic | on | LIVE, AUTO |
| Fallback phrase screen | automatic | English and Spanish only | LIVE, AUTO |
| Pause after 3 stops in 24 h | automatic | on | LIVE |
| Hold after 8 stops in 30 days, or one most-serious stop | automatic | on | LIVE |
| Language refusal | by how you write | 9 languages accepted | LIVE |
| "Attach your recording" answer | automatic | - | LIVE |
| Look adaptation notes | automatic | - | LIVE |
| Cartoon only by form choice | form | - | LIVE |
| Owner's "stop all new videos" switch | owner | off | LIVE |
| Duplicate window | automatic | 120 s | LIVE |

