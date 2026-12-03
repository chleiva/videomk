# Slice F: sound and voice, finishing, and what a creator can change after the first render (editor)

**Summary (5 lines)**
1. Voice: there is NO voice picker anywhere. The voice is cast automatically (Amazon Polly generative, 55 voices, 9 usable languages) from the language, the subject of the text, the device region, and words in the prompt ("British voice", "una voz mexicana", "use Brian", "female", "slow"). Create shows "Voice: chosen for you".
2. Music: one creator control, `music` = Auto | Off (Create settings on web, iOS, Android). Auto = a small model picks one of 40 library recordings (made once with Google Lyria) from the finished script; no mood or track picker, the prompt does not reach the music model directly. Mix is fixed: music ducked under speech, -14 LUFS.
3. Sound effects: only a soft "whoosh" at each scene change is live. Bells and tonal effects are removed. A new 1,441-clip library exists behind a switch that is OFF.
4. Editor: the server accepts 13 operations plus "fix a word"; the three apps expose different subsets (web: text, scene forms, theme, mood, add/move/delete, chapters; phones: text, picture, order, delete, title, subtitles). Voice, music, sound effects, speaker are server-only (no app control). Edits are free (pricing code exists, switch OFF), 60 edits a day, previews are half-size drafts.
5. IMPORTANT for all slices: the main checkout `/Users/chleiva/code/videomk` is a detached HEAD at `e8297175` (28 Nov), 1,151 commits behind `origin/main` (`7bf8c81c`, 3 Dec 21:05). These notes are written from `origin/main` (read in the clean worktree `/private/tmp/vmk-deploy-qa`). Line numbers refer to that tree.

Basis and limits of these notes
- Code read at `origin/main` 7bf8c81c. "QA/PROD" stage facts come from `backend/stages.json` and `backend/backend_stack.py`. Runtime switches ("knobs", `backend/lambdas/common/plans.py` KNOBS, changed with `plans_admin.py config set`) live in a database table: only their CODE DEFAULT is given here; their live value per stage is UNKNOWN without reading the table (no AWS call was made).
- A prod deploy worktree (`/private/tmp/vmk-deploy-prod`, a0f57435, 3 Dec 12:54) already contains music Off, fix-a-word, voice polish, dubbing, pronunciation; it does not prove what is deployed.
- Tags: [LIVE] [SWITCHED OFF] [INTERNAL] [PLANNED]. Paths are relative to the repo root; `engine/` = `backend/lambdas/engine/`, `common/` = `backend/lambdas/common/`.

---

## 1. VOICES

### 1.1 Voice choice (who speaks) [LIVE, automatic + prompt words]
| Item | Fact | Source |
|---|---|---|
| Name | "Voice: Chosen for you to fit the video" / "Voz: Elegida para ti según el vídeo" (read-only line in Create settings). API: `capabilities.voice = {chosen_for_you: true, options: []}`. There is NO request field for voice. | `common/music_choice.py:30-37`, `common/i18n.py:463,972`, `docs/MUSIC_FLAG_R363.md` |
| How set | (a) words in the prompt, read by the script model, which writes a wish `{accent, gender, pace, name}` per speaker; (b) automatic. After the render: only the API op `set_voice` (no app has a control for it, section 4). | `engine/v3/prompts/snippets.py:105-114`, `engine/voices.py` `intent`, `resolve`, `cast_voices` |
| Provider and engine | Amazon Polly only (owner rule 27 Nov). Engine `generative`, Polly region `us-east-1`, 24 kHz audio asked as MP3 (full band; raw PCM would cut everything above 8 kHz). Stored in the plan (`plan.tts`) so edits months later use the same voice. Other providers in the code (OpenAI, Gemini, mock) are not used; a server setting `ttsProvider` could switch. | `engine/handlers/plan_handler.py:704-718`, `engine/tts.py` `PollyTTS`, `backend/backend_stack.py:416`, memory `polly-only-for-speech` |
| Order of decision (accent) | 1. Explicit request in the prompt. 2. The SUBJECT of the text: one small model reply always returns the language and, only when the text clearly points to one country, a variant tag (es-ES, en-AU, fr-CA); it wins over the device region (a Spain topic on a Mexican phone gets Sergio). 3. The device region (`X-Region` header). 4. No region: Ruth (US English), Lupe (Latin American Spanish). | `docs/LANGUAGES.md` "Which accent a video gets"; `engine/language.py:59` `detect_variant`; `engine/voices.py` `variant_region`, `default_voice` |
| Region header | iOS and Android send `X-Region` = the device's region setting. THE WEB APP SENDS NONE, so on web the default is always Ruth / Lupe unless the text or the prompt decides. | `mobile/ios/.../APIClient.swift:198`, `mobile/android/.../core/Api.kt:311`, `backend/lambdas/sf_launcher.py` `request_region`; no `X-Region` in `frontend/src` |
| Operator override | Server setting `ttsVoice` (`TTS_VOICE`) forces one voice for everything and disables dialogue (testing only). | `plan_handler.py:704-709`, `docs/DEPLOY.md:32` |
| Availability | Always on, every plan. Same on QA and prod. | |

### 1.2 Default voice by language and region [INTERNAL] (`engine/voices.py` `default_voice`, `_EN_BY_REGION`, `_BY_REGION`, `_DEFAULT`, `_EUROPE`)
| Language | Default | By region |
|---|---|---|
| English | Ruth (US, woman) | GB Amy, IE Niamh, AU Olivia, NZ Aria, ZA Ayanda, IN Kiara, SG Jasmine. Canada and anywhere else: Ruth (Polly has no Canadian English voice). |
| Spanish | Lupe (Latin American, woman) | Any region in Europe (list `_EUROPE`, 47 codes incl. ES, GB, DE, FR): Sergio (Spain, man). Everywhere else and unknown: Lupe. |
| French | Ambre (France, woman) | CA: Gabrielle. Belgium: Ambre (owner decision 28 Nov; Isabelle only when named). |
| German | Vicki (Germany, woman) | AT: Hannah. CH: Sabrina. |
| Italian | Beatrice | - |
| Portuguese | Camila (Brazilian; Polly has no European Portuguese generative voice) | - |
| Dutch | Lisa (Flemish, for ALL Dutch videos, owner decision 28 Nov) | - |
| Polish | Ola | - |
| Finnish | Suvi | - |
| Korean | Seoyeon (language NOT enabled: no Hangul font) | - |
The second voice of a conversation, when nothing is asked, is the default of the other gender (`second_voice`).

### 1.3 The exact voices (all 55; `engine/voice_data.py`, checked 2026-11-27; every one is used through the generative engine)
"Lively" = gives a new take each time and moves its pitch about twice as much; "steady" = same audio every time, flatter (`voices.py` `STEADY`, 18 voices). A default is never steady when the accent has a lively voice. wpm = measured words per minute on one fixed sentence.
| Language (count) | Voices: name (accent, gender, wpm, family) |
|---|---|
| English (21) | US: Ruth (f, 160, lively), Danielle (f, 163), Joanna (f, 165), Salli (f, 163), Tiffany (f, 150), Matthew (m, 180), Stephen (m, 180), Kenneth (m, 178), Nate (m, 184). British: Amy (f, 155), Brian (m, 159). Australian: Olivia (f, 171), Russell (m, 177), Curtis (m, 178). Indian: Kiara (f, 171), Arjun (m, 167), Kajal (f, 187, steady). Irish: Niamh (f, 157). New Zealand: Aria (f, 169). South African: Ayanda (f, 157, steady). Singaporean: Jasmine (f, 155). |
| Spanish (7) | Spain: Lucia (f, 179, steady), Sergio (m, 190, steady). Mexican: Mia (f, 162, steady), Andrés (m, 184, steady). Latin American (US): Lupe (f, 171), Carlos (m, 186), Pedro (m, 175, steady). |
| French (8) | France: Ambre (f, 201), Florian (m, 209), Céline (f, 179, steady), Léa (f, 172, steady), Rémi (m, 186, steady). Canadian: Gabrielle (f, 178, steady), Liam (m, 184, steady). Belgian: Isabelle (f, 193, steady). |
| German (6) | Germany: Vicki (f, 158), Tina (f, 150), Lennart (m, 170), Daniel (m, 161, steady). Austrian: Hannah (f, 171). Swiss: Sabrina (f, 146). |
| Italian (3) | Beatrice (f, 152), Lorenzo (m, 160), Bianca (f, 139, steady). |
| Portuguese, Brazil (3) | Camila (f, 176), Carolina (f, 173), Leo (m, 163). |
| Dutch (2, women only) | Lisa (Flemish, 167), Laura (Netherlands, 162, steady). |
| Polish (2, women only) | Ola (139, steady), Ewa (122, steady). |
| Finnish (1) | Suvi (f, 125). |
| Korean (2, not enabled) | Seoyeon (f), Hyunduk (m). |
Limits: no male voice in Dutch, Polish, Finnish (a male wish gets a woman's voice and the plan records `voice_notes`); no Scottish/Welsh (nearest British), no Argentinian/Colombian/Chilean etc. (nearest Latin American), no European Portuguese (Brazilian), no Canadian English (US). Sources: `voices.py` `_ACCENTS`, `_NEAR`; `docs/LANGUAGES.md` limits 3.

### 1.4 What the prompt can say about the voice [LIVE]
The script model is told: "the brief asks for an accent, a gender or a named voice, which wins whatever the viewer's region" (`snippets.py:111-113`). Its wish goes through plain code (`voices.resolve`, no model) that casts the closest free voice and records what it had to substitute.
| Wish | Trigger words the resolver recognises (regex in `voices.py`) | Result |
|---|---|---|
| Accent | american/US/estadounidense; british/UK/england/británic/london; scottish, welsh (nearest: British); australian/aussie; new zealand/kiwi; irish; south african; singapor; indian/india/hindi; canadian/québec; mexican/méxic/mejic; castilian/castellan/peninsular/spain/españa/"european spanish"; latin/latam/latino/hispano; argentin/colombia/chile/peru/venez/ecuador/urugua/cuba/caribe/centroam (nearest: Latin American); belgian/flemish/vlaams/wallon; swiss/suisse/schweiz; austrian/österreich; brazil/brasil; portugal/"european portuguese" (nearest: Brazilian); parisian/france; germany/hochdeutsch; netherlands/holland. Also the catalogue's own accent word or a locale code (en-GB). | A voice of that accent; a neighbour accent when none is free, with a note. |
| Gender | female/woman/girl/she/feminine/mujer/femenina/chica/femme/frau/weiblich/donna/mulher/vrouw/kobiet/nainen; male/man/boy/he/masculine/hombre/masculino/chico/homme/mann/männlich/uomo/homem/mannelijk/mężczyzn/mies | Weighs most (6.0): a wrong gender "is heard at once". |
| Pace | slow/slower/calm/unhurried/relaxed/gentle/measured/lento/despacio/pausado/tranquilo/lent/langsam/ruhig; fast/quick/brisk/lively/energetic/upbeat/snappy/rápido/ágil/enérgico/rapide/vif/schnell/lebhaft | ONLY a small preference (weight 0.5) for a voice that is naturally slower or faster than the median of the pool. It does NOT change the speaking rate of the chosen voice. |
| Named voice | any catalogue name, any case ("use Brian", "con la voz de Lupe") | That voice if it belongs to the video's language and is free; else a same-gender replacement with a note ("X is not a voice for Spanish"). |
| Conversation | conversation, dialogue, interview, debate, "talking to each other", entrevista, conversación, diálogo (`snippets.py:126`) | 2 or 3 speaking characters plus an optional narrator (max 4 voices, `MAX_SPEAKERS`), each with its own voice, different accents to tell them apart, no pause beats. |
Scoring weights: gender 6, accent 5, neighbour accent 3, viewer's own accent 2, default voice 1, lively 0.9, pace 0.5 (`voices.py` `W_*`). Not recognised: age ("old man", "child"), emotion ("warm", "excited"), pitch, a celebrity, a cloned or own voice. The catalogue has no character labels ("nobody has listened to all of them", `voices.py` header).
Note: trigger words are matched on the WISH the model writes (in English accent words), so prompts in any enabled language work as long as the model understands them; the regex also covers Spanish, French, German words.

### 1.5 Pace, emphasis, pauses, SSML [INTERNAL]
| Item | Fact | Source |
|---|---|---|
| Speaking rate | No creator control. Text is sent to Polly as plain text, no SSML. The only SSML ever used is `<prosody rate="85%">` or `115%` on a whole line when two characters must SHARE a voice, and only with the knob `speech_variant_lock` (default OFF). | `engine/tts.py` `ssml`, `voices.py` `REUSE_RATES`, `reuse_rates`; `common/plans.py:188` |
| Emphasis, pitch, emotion tags | None. Polly generative accepts no pitch and no style; the code comment: "no tag adds expression, the wording does". Expression comes from how the script is written: varied sentence length, one or two real questions, spoken linking words, numbers written as said, at most one exclamation mark per video, no "wow". | `engine/v3/prompts/core.py:24-31` (the v2 prompt and its `SPOKEN_RHYTHM` switch are no longer in `engine/plan.py`) |
| Pauses between scenes | 0.40 s before the first word of each scene, 0.55 s after the last, every scene at least 2.8 s, +1.4 s at the end for the fade. Shortened evenly (down to floors) when the video would run over; scenes held up to 1.6 s longer when it would be short. | `engine/timeline.py:22-34`, `engine/length.py` `tighten` |
| Silent pause scenes | A scene with no narration, held 2.5 to 8 s (default 4), on a picture, gallery, clip, title, quote or stat; the music swells. Never first or last, never two in a row, at most 1 in 4 scenes (1 in 3 for a video of the creator's photos), none in a dialogue or a short-form video. The script model decides ("a pause needs a reason"); explainers usually get none. Prompt steer: asking for a calm, photo-led or travel video makes them more likely; there is no keyword switch. | `engine/plan.py:32-34` and `:546` `enforce_silence`; `docs/PAUSES.md`; `engine/v3/prompts/core.py:18-24` |
| Silence trimming | Leading and trailing silence of every spoken line is cut (threshold 0.012, 60 ms kept) so scene timing hugs the speech. | `engine/audio.py:36-47`, `engine/tts.py` `synth_beat` |
| One register per speaker | A lively voice can jump to a higher register on one take. A line whose median pitch is far from the speaker's register in this video is said again (limited retakes) and the nearest take is kept. Cost only for retakes. | `engine/register.py` header; `engine/handlers/beat_handler.py` |
| Foreign names | One small model call per video rewrites, for the VOICE only, a foreign name the way the video's language says it (`plan.say`); captions keep the real spelling. Fixes a Spanish voice reading a whole line in English. Switch `PRONUNCIATION_SAY=0`. | `engine/pronounce.py` header; `beat_handler.py:126` |
| Language guard | Before any speech, every speaker's voice is checked to be a voice of the line's language; a wrong one is replaced (same gender) and counted (`VOICE_LANGUAGE_REPAIRED`). Runs again after every edit. | `voices.py` `settle`, `repair_cast` |
| One Spanish variant per video | Knob `speech_variant_lock`, code default OFF. On: all speakers of a Spanish video come from one variant (es-ES, es-MX or es-US). | `voices.py` `VARIANT_LOCKED`, `video_locale`; `common/plans.py:188` |
| Length promise | A video is never shorter than asked and at most about 5 % longer. If the real speech is too long, whole sentences are cut out of the AUDIO at their pauses (never the first or last line). | `engine/length.py` header; `engine/speechcut.py` |
| Word timing | Captions and reveals are timed from the audio itself (Polly generative gives no word marks): mean error 71 to 134 ms by language. | `engine/align.py`; `docs/LANGUAGES.md` table |
| Longest line | 6 to 70 words per scene; Polly text capped at 2,900 characters. | `engine/plan.py:27`, `engine/tts.py` `_ask` |

### 1.6 Per-character voices [LIVE where the look is available]
- Presenter and cartoon characters have fixed English voices: Inés (teacher) Ruth, David (engineer) Matthew, Priya (doctor) Kiara, Mateo (chef) Stephen, Fox Joanna, Otto the owl Brian, Bruno the bear Stephen, Mika the cat Olivia, Paco the parrot Nate, Tula the turtle Amy. In other languages: a lively voice of the character's gender and the viewer's accent (Spanish: Lupe/Carlos, in Spain Lucia/Sergio). `engine/presenter_policy.py` `CAST`, `voice_for`. Details of the looks: see the looks slice.
- Characters that each speak their own language (switch `polyglot`, on for QA and prod in `stages.json`): cartoon conversation of 2 or 3 characters, at most 3 languages, a voice of each language. `engine/polyglot.py`, `docs/LANGUAGES.md` last section. See the looks/language slice.

### 1.7 Languages and quality notes [LIVE]
- Enabled on QA and prod (`stages.json` `videoLanguages`): English, Spanish, French, German, Italian, Portuguese (Brazil), Dutch, Polish, Finnish. Korean: voices exist, not enabled (no font). Code default where a stage sets nothing: en, es. `voices.py` `READY`, `enabled`.
- The create form's explicit language list is a separate switch (`readyLanguages`, default en,es); other languages happen because the prompt is written in them (language "auto"). See the create-options slice.
- Quality notes from `docs/LANGUAGES.md`: no native speaker has judged the seven newer languages; voices were chosen by measured pitch movement, not by ear; Spain has only steady voices (Sergio, Lucia); Polish and Canadian French only steady voices; Dutch, Polish, Finnish have no man.
- Cost (information): speech is about USD 0.023 per minute of video, about 14 % of a video's cost (`docs/SPEECH_COST_2026-11-27.md`); Polly generative list price USD 30 per million characters (`tts.py` `PER_CHAR`).

### 1.8 Sound of the creator's own recording (recording-led videos; detail in the own-media slice)
| Option | Values | Default | Effect | Availability / source |
|---|---|---|---|---|
| "Polish my voice" (`voice_polish`) | off, on | off | ffmpeg only: rumble and hum out, noise reduction (RNNoise), warmth, presence, gentle compressor, de-esser. No charge. Fails soft to the unpolished sound. | knob `voice_polish_enabled` default TRUE; `engine/voice_polish.py`, `common/i18n.py:456` |
| "Tighten pauses and fillers" (`voice_polish_tighten`) | off, on | off | Cuts ums, ehs and long pauses; changes what is said. | knob default TRUE; `common/plans.py:196` |
| Second voice / dubbing (`dub`) | off, or a language code | off | The recording gets a translated Polly voice over the ducked original; own credit line (4 reference credits per started minute). Carries the Experimental label. | [SWITCHED OFF] knob `dub_enabled` code default FALSE (then: subtitles in that language only, note `dub_later`, no charge); `docs/DUBBING_R365.md`, `common/plans.py:193-201` |
A recording-led video has no narration and, by default, no music (a music bed only when the edit director adds one; Music Off refuses it). `engine/handlers/audio_handler.py`, `sf_launcher.py:397`.

### 1.9 Dictation (what it does to the prompt) [LIVE]
Dictation only produces TEXT for the prompt box; it changes a video only through the words. Free: the phone's or browser's own dictation. Paid "Better dictation" (Pro 600 s a day, Max 1,200 s a day, Free none; one clip up to 360 s; audio never stored; OpenAI `gpt-transcribe`): `POST .../dictation` returns `{text, language}`. `common/dictation.py`, `common/stt.py`, `common/plans.py:28-36,76-78`. `backend/lambdas/create_speech.py` is an untracked old Google speech file, used by nothing.

---

## 2. MUSIC

### 2.1 Music on or off [LIVE] (R363)
| Item | Fact |
|---|---|
| Name | "Music: Auto / Off" ("Música: Automática / Sin música"). Notes shown: Auto = "Music that fits the video, when there is a fitting track"; Off = "Voice and sound effects only, no background music". API field `music`. |
| How set | Create settings sheet on web (`frontend/src/lib/createV2.ts`), iOS (`CreateV2.swift`), Android (`CreateSettingsV2.kt`); API `music: "auto" | "off"`; templates can carry it. NOT by words in the prompt: "no music" typed in the prompt is not read by any rule for a normal video ("Typed values only: nothing here reads free text", `common/music_choice.py:1-3`). |
| Values | `auto` (or absent): the planner picks a track. `off`: no bed at all; the plan stores `music_mode: "off"` and every later render and edit keeps it off. |
| Default | auto (server). |
| Limits | Any other value: HTTP 400 `'music' must be one of: auto, off`. Picking a track with the editor op `set_music` turns music back on. No price change. |
| Source | `common/music_choice.py`, `engine/handlers/plan_handler.py:559-560,678-684`, `engine/timeline.py:309`, `docs/MUSIC_FLAG_R363.md` |
Whether the new Create settings sheet is the one users see depends on client flags (Android `create_settings_v2`): see the create-options slice.

### 2.2 How the track is chosen [INTERNAL]
- Library: 40 instrumental recordings, about 2 minutes each, generated ONCE with Google Lyria 3.5 on 24 Nov 2026, listened to by a person, stored in S3 (`music/catalog.json`, `music/<id>.mp3`). Each has a description, mood tags, energy 1-5, tempo, key. Local copy of the drafts: `backend/music-draft/` (untracked: 40 MP3 + `catalog.json` + `published.json`, both list 40 tracks). `engine/library.py`, `backend/scripts/music_library.py`.
- Licensing as documented: Google claims no ownership, may generate similar output for others, no indemnity found, audio carries an inaudible SynthID watermark, the terms are silent on reusing a fixed catalogue (`docs/MUSIC.md` "Terms to accept knowingly"). No per-video cost.
- Choice (planner v3, stage S4): ONE small model call AFTER the script is finished. It sees: the title, the mood (calm | bright | tense), the length, the opening line, chapter titles, which scenes are pauses, and a one-line music hint from the kind of video. It does NOT see the creator's prompt. Rule in its prompt: decide the dominant feeling first, then the recording whose description names that feeling and topic; "a news item about a tragedy wants a solemn bed"; energy 1-2 calm explanation, 3 everyday, 4-5 announcements, sport, launches. `engine/v3/prompts/music.py`, `engine/v3/small.py:256-272`.
- Per-topic hints (file `engine/v3/prompts/genres/*.md`, line `music:`): comparison "steady, modern"; coding tutorial "steady, minimal, unobtrusive"; funny "light, quirky, bouncy"; health "calm and reassuring"; biography "thoughtful, warm, emotional but restrained"; kids "playful and gentle"; listicle "upbeat and light, steady"; explainer "calm, curious, light"; finance "steady and credible"; photo memories "warm and unobtrusive, rising on the pauses"; product marketing "upbeat and confident, steady"; history "dignified and restrained"; mystery "quiet, creeping, restrained"; travel "warm, adventurous, sunny"; how-to "light, steady, unobtrusive"; motivation "hopeful and slowly building, never bombastic"; recap "thoughtful and steady"; news "serious and steady; solemn for grave news"; science "awe and curiosity, spacious".
- The review sheet of which track suits which topic (20 topic rows) is `docs/MUSIC_MAP.md`; the model does not read it.
- How the prompt steers it: only indirectly, through the topic, the tone of the script and the mood the script model sets. Writing "with jazz music" has no guaranteed effect.
- Track changes: at most 2 changes (3 segments), only at a real shift of chapter or mood, never within 12 s of the start or the end; crossfade 2.6 s. `engine/music.py:17-18,34`, `engine/plan.py:565` `sanitize_music`.
- No catalogue, an unknown track id or an unreadable file: the video simply has no music (no synthesiser fallback since 24 Nov). `engine/music.py` header.
- Dynamic motion style (`motion_style: dynamic`, knob `motion_dynamic_enabled`, tracker says QA on / prod off; see the motion slice): the planner's calm pick is replaced by a fast track (energy >= 4, tempo >= 100 bpm), chosen by a hash of the video id, looped on bar lines, and played at 0.5 instead of 0.2. `engine/music_pick.py:19-24,170-181`, `plan_handler.py:685-691`.
- Embeddings are NOT used to pick music. (Cohere embeddings are used only for the switched-off sound-effects search, 2.4.)

### 2.3 The 40 tracks (id: feel; energy; bpm)
calm-pad-dawn (ambient pads, e1, 62) · soft-piano-memory (e2, 72) · lofi-evening (e2, 78) · bright-pluck-morning (e3, 100) · cinematic-rise (e3, 60) · tense-pulse (e3, 96) · acoustic-warm (e3, 88) · minimal-tech (e3, 108) · uplifting-business (e3, 104) · dreamy-bells (music box, e1, 66) · nature-strings (e2, 70) · travel-folk (e4, 112) · mediterranean-sun (e3, 92) · jazz-cafe (e2, 84) · documentary-wonder (e2, 76) · history-solemn (e2, 64) · inspire-build (e4, 98) · playful-kids (e4, 118) · mystery-night (e2, 68) · electro-chill (e3, 100) · hopeful-ambient-piano (e2, 74) · meditative-drone (e1, 50) · driving-electro-pop (e5, 124) · indie-pop-sunshine (e4, 116) · funk-groove (e4, 108) · boom-bap-beat (e4, 92) · synthwave-drive (e4, 104) · cinematic-percussive-drive (e5, 128) · rock-guitar-light (e4, 120) · bossa-nova-sunny (e3, 100) · afrobeat-sunny (e4, 112) · swing-jazz-upbeat (e4, 138) · baroque-strings-light (e3, 100) · newsroom-pulse (e4, 120) · space-synth-wonder (e3, 84) · east-asian-serene (e2, 80) · deep-focus-electronic (e2, 90) · sitcom-quirky (e4, 112) · noir-slow-jazz (e2, 70) · chiptune-adventure (e4, 126). Source: `backend/music-draft/catalog.json` (the S3 catalogue itself was not read).

### 2.4 Sound effects [mostly INTERNAL]
| Item | Fact | Source |
|---|---|---|
| What plays today | A soft synthesised "whoosh" 0.12 s before every scene change (from the second scene on), gain 0.28. Nothing else by default: the v3 script model is no longer asked for effects. | `engine/pipeline.py` `sfx_events`; `engine/v3/prompts/music.py:6-7` |
| Allowed effect names | whoosh (a transition), click (a step or a choice), impact (a big moment), shutter (a photo is shown), typing (writing or computing), swipe (a quick change), none (silent transition). All synthesised, non-tonal. | `engine/audio.py` `PLANNER_SFX` |
| Removed | ding, chime, sparkle, pop, riser, tick (owner, 25 Nov: "super weird, nonsensical"). A plan that still names one gets silence. | `engine/audio.py` comment above `PLANNER_SFX`; memory `sound-effects-need-meaning` |
| Creator control | None in Create and none in any editor. API only: edit op `set_sfx` per scene. There is no "sound effects off" request field. | `engine/edits.py:182-190` |
| New library [SWITCHED OFF] | 1,441 clean clips in 302 concepts, text-searchable (Cohere embeddings). When on: replaces the whooshes; at most one effect per 12 s, none in the first 2 s or last 1.5 s, never in loud speech, 8 dB under the voice and ducked 12 dB more; Editorial style = none, Documentary = a soft transition at a chapter start, Social = sparse set. Knob `sfx_library_on` code default FALSE "until the owner has listened". | `engine/sfx_library.py` header, `common/plans.py:263`, `docs/SFX_LIBRARY_R428.md` |

### 2.5 Length, fade, ending of the music [INTERNAL]
Starts with the video (1.5 s fade in), fades out over the last 2.5 s of the content. A track shorter than the video loops with a 3 s equal-power crossfade; a longer one is cut from its start. Tracks are levelled to one loudness (RMS 0.09) so the mix does not jump between tracks. The "Made with VideoMK" closing card (2.4 s) is silent: no music tail, no sting. `engine/media.py` `mix_audio`, `engine/library.py:22-23,74-98`, `engine/final_stage.py` `pad_audio`.

---

## 3. AUDIO MIX AND FINISH

### 3.1 The mix [INTERNAL, no creator control]
| Item | Value | Source |
|---|---|---|
| Speech level | Every line brought to -21.7 dB speech level (Ruth's own), at most +/- 6 dB, peak never above 0.97, so all voices sit alike. | `engine/audio.py:50-83` |
| Music under speech | Volume 0.2 (0.5 in dynamic mode), ducked by a side-chain compressor keyed on the narration (threshold 0.02, ratio 10, attack 15 ms, release 450 ms). | `engine/media.py` `mix_audio`; `engine/music_pick.py:23` |
| Music in pauses | x2.2 with 0.8 s ramps during a silent scene, a music-only opening (>= 1.2 s) and a music-only ending (>= 2.4 s). Photo videos open with 2.5 s and end with 3.5 s of music alone (1.0 and 1.5 s under a minute). | `engine/pipeline.py` `make_audio`; `engine/v3/director.py:35-37` |
| Creator's own clip sound | Volume 0.85, ducked under narration (ratio 6), 30 ms fades. | `media.py` `mix_audio`; `audio.py` `build_clip_audio_track` |
| Loudness target | -14 LUFS integrated (what YouTube plays at), true peak -1.5 dB, loudness range 11, two-pass with one constant gain; limiter 0.95. Server setting `TARGET_LUFS`. | `engine/pipeline.py` `TARGET_LUFS`; `engine/media.py` `loudness_filter`, `level_to_target` |
| Safety | A mix that comes out silent although narration went in fails the step (never shipped). | `engine/pipeline.py` end of `make_audio` |
| Audio encoding | AAC, 192 kbit/s, 44.1 kHz stereo (narration is mono 24 kHz inside). | `media.py` `MIX_SAMPLE_RATE`, `MIX_BITRATE` |

### 3.2 Video encoding and outputs [INTERNAL]
| Output | What it is | Source |
|---|---|---|
| Final MP4 | H.264 (yuv420p), 30 fps, key frame every 2 s, fast-start MP4. 720p and 1080p: CRF 20, preset veryfast. 4K (2160p): High profile level 5.1, CRF 21, bitrate ceiling 24 Mbit/s (a 12-minute 4K file is at most about 2.2 GB). One file per video, in the aspect and resolution chosen at Create (16:9, 9:16, 1:1, 4:5; 720p, 1080p, 2160p). No other file-size figures are stated in code or docs. Stored as `videos/<user>/<video>/r<rev>.mp4`. | `engine/media.py:39-53` `encode_settings`, `mux_final`; `engine/handlers/finalize_handler.py` |
| Draft preview MP4 | Editor previews only: half size (a 1080p video previews at 540p-class; a 4K video gets the same small preview), CRF 28 ultrafast, no supersampling. `preview_r<rev>.mp4`. The first render of a video has no draft step: it is made at final quality directly. | `engine/renderer.py:73-95` `output_size`; `finalize_handler.py` mode `preview` |
| Preview GIF | 3 frames (at 20 %, 50 %, 80 % of the video), 320 px wide, crossfading, looping. Shown in the video list when no poster exists. `r<rev>.gif` | `engine/pipeline.py` `preview_gif` |
| Poster / cover | Since R379: a frame of the FINISHED MP4 with the title on a scrim, two JPEGs: the video's own shape (`r<rev>_poster.jpg`) and a 1200x630 link card (`r<rev>_poster_og.jpg`). Fallback: the designed cover of the first scene (`engine/cover.py`: long side <= 1280, card under 280 KB for WhatsApp). No creator control over the poster. | `finalize_handler.py` `make_poster`, `copy_cover`; `engine/poster_frame.py`; `engine/cover.py` |
| Scene posters | One small picture per scene of the final video, for the editor's scene list (used by Android; web uses one as the stage's first frame). | `engine/scene_posters.py`, `editor_get.py` `_scene_posters` |
| Description text | Ready to paste: the description, YouTube chapters (only when there are 3 or more, each at least 10 s apart, first at 0:00), image credits and sources. Max 4,800 characters. | `finalize_handler.py` `_chapters_text`, `youtube_description` |
| Watermark and end card | Drawn as the LAST step on the finished master (by plan and settings: see the plans/watermark slice). The 2.4 s closing card "Made with VideoMK" is silent and comes up from black. If the overlay fails, the video is delivered with a plain mark, or without a mark, rather than lost. | `engine/final_stage.py`, `engine/watermark_spec.py:48` |
| Play / download | `GET .../videos/{id}` returns a signed address valid 1 hour; `?download=1` makes it a file download named `<video_id>.mp4`; `?redirect=1` answers 302. | `backend/lambdas/get_video.py` |
| Share link | Owner opt-in per video: `POST|GET|DELETE .../videos/{id}/share`. R349 design in main: watch-only public page (no sign-in), the video streamed through one-minute signed addresses, revocable at once, dies with the video or the account, `noindex`. Web shows it only when built with `PUBLIC_SHARE_API_BASE`; phones share the MP4 FILE through the system sheet. Deployed state of the share stack: UNKNOWN (tracker R349 says "not live"; `backend/share_stack.py` and the deploy logs would tell). | `backend/lambdas/share/share_watch.py`, `share_links.py`, `share_api.py`; `docs/SHARE_LINK_R349.md`; `common/share_revoke.py` |

---

## 4. EDITOR (after the first render)

### 4.1 How editing works [LIVE]
- Open: `GET /users/{u}/videos/{v}/plan`. Change: `POST .../edits {base_rev, ops[], mode: "preview" | "final", quote?, price_token?}`. All operations of one call succeed or none (max 40 per call). A new plan revision is written (`plan_r<n>.json`); the edit workflow re-makes ONLY what changed: speech of changed lines (cached by text + voice), pictures of changed scenes, render chunks whose content changed (chunks are content-addressed; drafts and finals have separate caches); the audio mix is always remade. `engine/handlers/editor_apply.py`, `edit_prep_handler.py`, `engine/plan.py:307` `tts_hash`, `:333` `needs_media`, `engine/timeline.py` `chunk_plan`.
- Preview = a quick half-size draft, always free. Publish (`mode: final`) = full quality in the video's own size (a 4K video is re-rendered in 4K; only its preview is small) and REPLACES the playable video (`final_rev`). Publish with no ops turns the current revision into the final video.
- An edit keeps the pace of the original (`plan.pace`), the frame (aspect, resolution), the language, the look, the watermark spec and Music Off.
- If an edit render fails, the existing video stays playable; the edit is marked FAILED (`edit_failed_handler.py`).
- Which videos: only videos with a saved plan (`editable: true` in the list). NOT editable: recording-led videos (409 `not_editable`; they get only "fix a word"), and videos of the previous engine ("This video was made with the previous engine and can't be edited").

### 4.2 Every operation the server accepts (`engine/edits.py`)
| Op | What it changes | Limits and errors | Re-makes | App control |
|---|---|---|---|---|
| `set_narration {id, text}` | The spoken words of a scene (captions follow). On a silent pause: gives it a voice. A whiteboard scene is re-tied to its new words. | 6 to 70 words, 700 characters: "narration needs at least 6 words" / "limited to 70 words per beat; split it into two beats" | speech of that line, its chunk | web, iOS, Android |
| `set_hold {id, seconds}` | Length of a silent pause | 2.5 to 8 s; only on a silent scene | chunk | none |
| `set_scene {id, type, props}` | The visual of a scene (type and its fields); clears a hand-picked photo | type must be a known scene type; props re-validated | picture, chunk | web only (8 form types: title, bullets, diagram, chart, timeline, stat, quote, image) |
| `pick_image {id, candidate}` | Another photo from the up-to-8 candidates found at creation (Unsplash, Openverse) | image scenes only | picture, chunk | web, iOS, Android |
| `insert {after, narration, scene, ref?, hold?, chapter?}` | A new scene (spoken, or a silent pause with `hold`) | max 90 scenes per video; a pause must be image, gallery, clip, title, quote or stat | speech, picture, chunk | web only (always an empty Title scene) |
| `delete {id}` | Removes a scene | at least one scene must remain | neighbours' chunks | web, iOS (swipe), Android (reorder mode); immediate, no confirmation |
| `move {id, to}` | Scene order | index in range | affected chunks | web (up/down), iOS (drag), Android (up/down) |
| `set_chapter {id, title}` | Chapter title starting at a scene (used for YouTube chapters); empty removes it | 60 characters | none of the picture (description text) | web only |
| `set_meta {title}` | Video title | 1 to 60 characters | - | web, iOS, Android |
| `set_meta {description}` | Description | 400 characters | - | none |
| `set_meta {theme}` | Colour theme: `midnight`, `paper`, `sunrise`; an animated background is re-themed | "unknown theme" | every chunk | web only (select in the top bar) |
| `set_meta {mood}` | `calm`, `bright`, `tense` | "unknown mood" | see quality observation Q3: no code path found that changes the music | web only (labelled "Music mood") |
| `set_meta {captions}` | Subtitles on or off | boolean | every chunk | iOS, Android (web: none) |
| `set_music {music: {track, changes?}}` | Another library track, or `null`/`{}` to remove music; turns Music Off back on | track must be a library id: "music needs a track from the library" | audio only, no picture re-render | none (the editor answer carries `music` and the 40 `music_tracks`; no client shows them) |
| `set_sfx {id, sfx}` | The effect at a scene's start: whoosh, click, impact, shutter, typing, swipe, none | "unknown sound effect: choose one of ..." | audio only | none |
| `set_speaker {id, speaker}` | Which character of the cast says a line | speaker must exist in the cast | speech | none |
| `set_voice {voice, speaker?, style?}` | Another Polly voice for the narrator or one speaker | must be a voice of the video's language ("unknown voice for this Spanish video: choose one of ..."); two speakers cannot share a voice while free voices remain | all speech of that speaker | none (web keeps a `voice` field in its model but shows no control) |
| `fix_word {wrong, right, remember?}` / `fix_word_undo` (R406) | "A word or name is wrong": replaces a word everywhere it is TEXT (captions, board text, titles, narration, cards), whole-word, accent- and case-insensitive match, written exactly as typed. Works on recording-led videos too. Undo is free. Optional "Remember this spelling for my future videos". | alone in its call; word up to 40 characters; 404 not found; 422 when the new text does not fit; 3 free fixes per video (knob `fix_word_free_per_video`), later ones cost the edit minimum when pricing is on | only chunks whose text changed; a spoken line is re-voiced only if it sounds different | web (video menu), iOS and Android have FixWord code (`FixWord.swift`, `FixWord.kt`); doc says phones were "specified", status per app not verified |
NOT editable by any operation: aspect, resolution, length target, language, the look/style (whiteboard, cartoon, real footage), presenter or cast, watermark, motion style, per-scene transition, per-word caption timing or caption style, the poster, regenerating a scene with AI ("regenerate" does not exist: a scene changes only through its words, its form fields or another candidate photo). Gallery, clip, map, whiteboard, vector and the other ~35 scene types can be re-worded, moved and deleted but their visual has no form in any app.

### 4.3 Limits and costs
| Item | Value | Source |
|---|---|---|
| Edits per day | 60 per account (previews and publishes both count; quotes do not). HTTP 429 "Daily edit limit reached." Server setting `editDailyLimit`. | `editor_apply.py:29,262` |
| One render at a time | A second edit while one renders: 409 "An edit is already rendering." A render that never reports back unlocks after 45 min. | `editor_apply.py` `STALE_EDIT_S` |
| Stale copy | Editing an old revision: 409 "This video changed since you loaded it. Reload to continue." | `editor_apply.py` |
| Cost today | FREE: knob `edit_pricing_on` code default FALSE. A preview is always free. | `common/edit_pricing.py` header; `common/plans.py:152` |
| Cost when switched on [SWITCHED OFF] | Publish priced from what changed since the last paid publish: 2 reference credits per re-rendered scene (4K scaled), 0.5 per scene whose voice only changed, added seconds, the scenes line capped at 60 % of a new video, minimum 10 reference credits (= 1 credit); free: title, description, chapters, reorder, delete, sound effects, music. Needs a quote token (`quote: true` then `price_token`); refunded if the edit cannot start or fails. | `common/plans.py:152-162`; `docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md` |
| Length rule [SWITCHED OFF] | Knob `edit_length_rule_on` default FALSE. On: a video may grow to the original + 25 % while edits are free (or 2x the original, at least +60 s, when paid), never past the plan's maximum (Free 45/60 s, Pro 300 s, Max 720 s); 400 `edit_too_long`. | `common/edit_pricing.py` `allowed_seconds` |
| Revisions | Every edit writes `plan_r<n>.json`; every publish writes `r<n>.mp4`. Old revisions are kept in storage but NO app lists them or can go back (only fix-a-word has Undo). Version numbers are raw revision counters that also move on previews. | `editor_apply.py`; `docs/EDITOR_REDESIGN_R429.md` D19 |
| Undo | Web: client-side undo, 50 steps, Cmd/Ctrl+Z, no redo. Phones: none (only "discard changes"). | `frontend/src/components/Editor.tsx` |

### 4.4 Web vs iOS vs Android (from code; matches `docs/EDITOR_REDESIGN_R429.md` 1.2 plus the W0 fixes merged 3 Dec)
| Capability | Web | iOS | Android |
|---|---|---|---|
| Edit words | yes | yes | yes |
| Scene forms | 8 types as text formats | no (label + summary) | no |
| Pick another photo | yes | yes | yes |
| Scene thumbnails | no (poster as first frame of the stage only) | image scenes only | yes |
| Reorder / delete | yes / yes | yes / yes | yes / yes |
| Add scene | yes | no | no |
| Title | yes | yes | yes |
| Theme, mood | yes | no | no |
| Subtitles switch | no | yes | yes |
| Chapter title | yes | no | no |
| Silent pauses shown | yes (since W0) | yes | yes |
| Publish without a fresh preview | no (Preview first) | yes | yes |
| Voice, music, sound effect, speaker, description, hold | no | no | no |
| Credit quote / `price_token` | no | no | no |
| Fix a word | yes | code present | code present |

---

## 5. RETRY, CANCEL, DELETE (`backend/lambdas/video_retry.py`)
- Try again: only a FAILED or CANCELLED video, the SAME video id and row; the stored prompt and options run again; charged like a new video (the failed attempt was already refunded); at most 3 retries (`MAX_VIDEO_RETRIES`), then 409 `retry_limit`. A REJECTED (safety) video is never retried. A presentation (deck) video cannot be retried.
- Cancel (`POST .../cancel`): stops the workflow, status CANCELLED, credits back once (full refund by default: knobs `cancel_policy` "full", `late_cancel_policy` off), working files cleared, the creator's photos kept. A 10-second free window after Create exists for requests that send `grace` (knob `grace_seconds` 10): see the credits slice.
- Delete: a COMPLETE, FAILED, CANCELLED or REJECTED video: the row, working files, MP4s, previews, GIF and posters go; the share link is revoked; a finished video is NOT refunded; the creator's uploads and My media library are never touched. A video being made must be cancelled first (409 `not_deletable`); 409 `busy` while an edit renders (20 min).
- What is kept after a normal finish: the plan revisions, per-line audio, pictures and render chunks (so edits are cheap), the final MP4 per published revision.
- Making screen: out of scope here; one line: an edit shows its own progress (`progress` in the editor answer: phase, parts done, "only the scenes you changed").

## 6. THE FIRST VIDEO (R196; memory `first-video-decisions-2026-11-29`)
- Server switch `FIRST_VIDEO_POLICY`: ON for QA (always) and ON for prod (`stages.json` `firstVideoPolicy: true`; `backend_stack.py:172-178`).
- A person's FIRST video (no other video making or finished; a failed one does not count), when it is a plain request (no photos, clips, deck, no look or cast chosen, length <= 45 s): length 30 s unless a length was chosen; the Sketch (whiteboard) look unless the person or the prompt asks for another (and never when that look is marked experimental); no web research, no treatment step, no questions; watermark kept. `common/first_video.py:33,233-260`.
- 5 vetted starter ideas (EN and ES) in `capabilities.first_video`; a one-tap second video "see it in the other look" (`from_video`: sketch <-> real footage).
- Free length cap 45 s where the policy is on (`common/plans.py:27` `FREE_POLICY_MAX_SECONDS`; the knob `free_max_seconds`, default 30, is ignored there).
- Quality gate: the finished first video is checked without a model (duration, audio peak and silences, black frames, motion in the first 3 s, captions, title-card fallbacks). One automatic regeneration; a second failure refuses the video and returns the credit ("We could not make this one good enough. Your free video is back"). Mode `observe` only records. `engine/first_gate.py`.
- Separate daily budget for first videos: knob `first_video_daily_budget` 100 credits a day (all accounts).
- Vertical 9:16 on phones is a CLIENT default (see the create-options slice). Only signed-in users can create.
- Sound of a first video: the same voice rules (default voice of the language and region), Music Auto, whooshes.

---

## Doc vs code mismatches
1. `docs/MUSIC.md` (top half) describes a synthesised music director with 10 styles, energy/key/tempo, a "mood decides" fallback and `set_music` with style and energy, and an editor field `music_styles`. Code: the synthesiser was removed on 24 Nov; music is a library track id only; the editor returns `music_tracks`; no fallback (no music). `engine/music.py` header, `engine/edits.py:173-180`.
2. `docs/MUSIC.md` "curated library": "20-30 recordings", "23 briefs", "no track exists yet", "falls back to the synth". Code and drafts: 40 tracks; no synth.
3. `engine/handlers/audio_handler.py` comments still say "generated music" and "falls back to the synth"; `engine/library.py` `load_catalog` docstring says "the planner is offered the synth styles instead". Neither exists.
4. `engine/v3/prompts/music.py:3-4` records that the old v2 prompt showed `{"music": {"style", "energy"}}`, a shape nothing reads; the v2 prompt is gone from `engine/plan.py` on main, so this is history only.
5. `docs/PAUSES.md`: a silent scene lasts "at least 2.8 s" and holds are 2.5 to 8 s: both true, so a hold of 2.5 s is shown for 2.8 s.
6. `common/first_video.py:3` and `backend_stack.py:172` say the first-video policy is "QA only, production unchanged"; `stages.json` prod has `firstVideoPolicy: true`.
7. Memory note says Free cap 45 s approved; knob `free_max_seconds` default is 30 and is ignored where the policy is on (45 s constant). The two numbers coexist.
8. `docs/REQUIREMENTS_TRACKER.csv` status columns are stale for this slice: R297, R363, R378, R379, R349, R342, R264, R260 say "not merged / not deployed / not live" while the code is on `origin/main`.
9. `docs/SHARE_PREVIEWS_2026-11-28.md` (share = a public COPY of the MP4, revocation "not wired") is superseded by `docs/SHARE_LINK_R349.md` and the code (streamed, no copy, revocation wired in `video_retry.py` and `common/deletion.py`).
10. `docs/LANGUAGES.md` "Production has none [videoLanguages], so it stays English and Spanish": `stages.json` prod now lists all nine.
11. `docs/DEPLOY.md:33` offers `pollyEngine=neural|long-form`; the casting catalogue is generative voices only (a neural run would fail for voices that are generative-only, e.g. Ambre, Beatrice, Lupe's partner Carlos).
12. `engine/audio.py` header says music and SFX "are generated with numpy"; only SFX are.

## Quality observations (facts, with sources)
Q1. Stale main checkout: `/Users/chleiva/code/videomk` is at `e8297175` (28 Nov), 1,151 commits behind `origin/main`. Anyone reading that folder documents a five-day-old product (no Music Off, no fix-a-word, old editor, old `stages.json` with prod in another AWS account).
Q2. Web sends no `X-Region`, phones do: the same Spanish prompt gets Lupe on web and can get Sergio on a phone set to a European region; English gets Ruth on web and Amy on a UK phone. `sf_launcher.py` `request_region`.
Q3. Web editor "Music mood" (Calm music / Bright music / Tense music) sends `set_meta mood`; `edits.py` only stores `plan.mood`; the music track is `plan.music` and is not re-chosen; no reader of `mood` was found in `renderer.py`, `music.py` or `pipeline.py` (only `background.py` at plan time and the timeline copy). The control appears to change nothing a viewer hears. `frontend/src/i18n/app-player.en.json:61-64`, `engine/edits.py` set_meta.
Q4. Voice, music track, sound effect, speaker, description and pause length can be changed by the API but by no app; the editor answer already carries `music_tracks` and `sfx`. `docs/EDITOR_REDESIGN_R429.md` point 3.
Q5. No client sends `price_token`: switching `edit_pricing_on` on would make every chargeable Publish fail with 409 `edit_quote_required` on all three apps. `docs/EDITOR_REDESIGN_R429.md` D8.
Q6. "Pace: slow/fast" in a prompt only nudges WHICH voice is cast (weight 0.5 of a score where gender is 6); it never slows the speech. A creator asking for "a slow voice" will usually hear no difference. `voices.py` `W_PACE`.
Q7. The music model never sees the creator's prompt, and the `recent` tracks hint of the music prompt is never passed (`small.py:266-267` calls `music_user` without `recent`), so the "vary from video to video" rule has no data.
Q8. "No music" written in the prompt is not honoured by code for a normal video (only the typed field is). A creator who types it and leaves Music on Auto gets music.
Q9. The library still has a track named `dreamy-bells` (music box, celesta) and `calm-pad-dawn`/`minimal-tech` mention bell notes, while the owner removed bell-like effects. These are music, not effects; flagged for the owner's ear.
Q10. Spain's default voice is from the "steady" (flatter) family because Polly has no lively Castilian voice; the default for all Europe in Spanish is a MAN (Sergio) while every other default is a woman. `voices.py` `STEADY`, `default_voice`.
Q11. `default_voice("es")` uses `_EUROPE` (47 countries incl. RU, UA, BY): a Spanish video from any of them gets a Castilian voice.
Q12. Edits count against one daily limit of 60 whether preview or publish; a web creator must spend two (preview, then publish) for every change.
Q13. Delete on phones and web removes a scene at once with no confirmation; phones have no undo. `docs/EDITOR_REDESIGN_R429.md` D11.
Q14. Web "Add scene" always inserts an empty Title scene that blocks Preview until six words are typed. D18.
Q15. A hand-picked voice (`set_voice`) or any edit keeps voices already of the right language; but the guard `voices.settle` runs after every edit and may replace a voice of another language silently (logged, counted, not shown to the creator). `edits.py` last line.
Q16. `engine/pipeline.py:17` `POP_SCENES` is defined and unused (the per-reveal pop was removed).
Q17. Polly speech is made in `us-east-1` while both stages run in `eu-west-1`: narration text leaves the EU region for synthesis (relevant to the GDPR notes; `plan_handler.py:718`).
Q18. Tracks loop from their start with a 3 s crossfade: a 5 to 12 minute video repeats the same 2-minute recording 3 to 6 times unless the model asks for a change (at most 2).
Q19. The share link's deployed state, the live values of every knob named here, and whether the phone builds in users' hands contain fix-a-word and the new Create sheet could not be verified from code.
