> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](ch06_scenes.md) · [next](ch08_editing_outputs.md)

# Chapter 7. Voice, music and sound

What you hear in a VideoMK video has four layers: a narrator voice (or a few voices in a conversation), a background music track, a soft transition sound, and, when you used your own clips, their own sound. Almost all of it is decided for you. You have one switch (Music: Auto or Off) and the words of your prompt. This chapter says exactly what is decided, on what basis, and what your words can change.

Words used here: the **script** is the text VideoMK writes for the narrator. A **scene** is one step of the video: one or two spoken sentences with one picture (the code calls it a "beat"). The **plan** is the saved recipe of a video: its scenes, voices and music.

## 7.1 The voice

### Voice (no field; `capabilities.voice.chosen_for_you`)
**What it does:** decides who reads the script: the language, the accent, a woman or a man, and which named voice.
**How you set it:** there is no voice picker on web, iPhone or Android. The Create settings show one read-only line: "Voice: Chosen for you to fit the video" ("Voz: Elegida para ti según el vídeo"). There is no API field. You steer it only with words in the prompt (7.2).
**Values:** one of 55 voices of Amazon Polly's "generative" engine (table in 7.3). Speech is always made by Amazon Polly; no other speech provider is used.
**If you say nothing:** VideoMK decides, in this order:
1. The language of the video (the language you picked, or the language your prompt is written in).
2. The subject of your text. A small AI check reads the prompt and, only when the text clearly points to one country, sets the accent (a video about Córdoba, Spain gets a Spanish voice from Spain even on a phone in Mexico).
3. Where you are: the region setting of your phone. **The web app does not send a region**, so on web step 3 is skipped.
4. Nothing known: Ruth (American English) or Lupe (Latin American Spanish), and the default of each other language.
**Limits and interactions:** words in the prompt win over all four steps. The voice is stored with the video, so later edits use the same voice.
**Status:** AUTO, LIVE.

### Default voice by language and region
| Language | Default voice | Other regions |
|---|---|---|
| English | Ruth (American, woman) | UK: Amy. Ireland: Niamh. Australia: Olivia. New Zealand: Aria. South Africa: Ayanda. India: Kiara. Singapore: Jasmine. Canada and everywhere else: Ruth (there is no Canadian English voice). |
| Spanish | Lupe (Latin American, woman) | Any region in Europe (47 countries, including Spain, the UK, Germany, France, also Russia and Ukraine): Sergio (Spain, man). Everywhere else and unknown: Lupe. |
| French | Ambre (France, woman) | Canada: Gabrielle. Belgium: Ambre. |
| German | Vicki (Germany, woman) | Austria: Hannah. Switzerland: Sabrina. |
| Italian | Beatrice (woman) | none |
| Portuguese | Camila (Brazilian, woman) | none. There is no European Portuguese voice. |
| Dutch | Lisa (Flemish, woman) for every Dutch video | none |
| Polish | Ola (woman) | none |
| Finnish | Suvi (woman) | none |
In a conversation, when nothing is asked, the second speaker is the default voice of the other gender.

## 7.2 What your prompt can say about the voice

The AI that writes the script reads your prompt and writes a wish per speaker: accent, gender, pace, or a voice name. Plain code then casts the closest free voice and records what it had to substitute. "The brief always wins": a wish in the prompt beats your region and the subject of the text.

| You want | Words that work (examples) | What you get | Status |
|---|---|---|---|
| An accent | "with a British voice", "una voz mexicana", "Australian narrator", "acento de España", "voix québécoise". Recognised accent words: American / US / estadounidense; British / UK / England / británico / London; Scottish, Welsh; Australian / Aussie; New Zealand / Kiwi; Irish; South African; Singaporean; Indian; Canadian / Québec; Mexican / México; Castilian / castellano / peninsular / Spain / España / European Spanish; Latin / Latam / latino / hispano; Argentinian, Colombian, Chilean, Peruvian, Venezuelan, Ecuadorian, Uruguayan, Cuban, Caribbean, Central American; Belgian / Flemish / Walloon; Swiss; Austrian; Brazilian; Portugal / European Portuguese; Parisian / France; Germany / Hochdeutsch; Netherlands / Holland | A voice of that accent in the video's language. When the accent has no voice, the nearest one: Scottish and Welsh get British; Argentinian, Colombian and the others get Latin American; European Portuguese gets Brazilian; Canadian English gets American. | LIVE |
| A woman or a man | female, woman, girl, she, feminine, mujer, femenina, chica, femme, Frau, donna, mulher, vrouw; male, man, boy, he, masculine, hombre, masculino, chico, homme, Mann, uomo, homem | A voice of that gender. This is the strongest wish (a wrong gender "is heard at once"). Dutch, Polish and Finnish have no man's voice: you get a woman's voice. | LIVE |
| A named voice | "use Brian", "con la voz de Lupe" (any name from the table in 7.3) | That voice, if it speaks the video's language and no other speaker has it. Otherwise a voice of the same gender. | LIVE |
| A slow or fast voice | slow, slower, calm, unhurried, relaxed, gentle, measured, lento, despacio, pausado, tranquilo, lent, langsam, ruhig; fast, quick, brisk, lively, energetic, upbeat, snappy, rápido, ágil, enérgico, rapide, vif, schnell, lebhaft | **Only a small nudge towards a voice that naturally speaks a little slower or faster.** The speaking speed itself is never changed. You will usually hear no difference. | LIVE (weak) |
| Several speakers | conversation, dialogue, interview, debate, "talking to each other", entrevista, conversación, diálogo | 2 or 3 speaking characters, plus an optional narrator (4 voices at most). Each gets a different voice; VideoMK gives them different accents to tell them apart. No pause scenes in a conversation. | LIVE |

**Not understood at all:** age ("an old man", "a child"), emotion or character ("warm", "excited", "serious"), pitch ("deep voice"), a celebrity, your own or a cloned voice. Polly publishes no description of its voices and nobody has labelled them, so VideoMK does not pretend to match on character.

**How the casting chooses (in plain words).** Every free voice of the video's language gets points: right gender 6, right accent 5, a neighbouring accent 3, your own region's accent 2 (only when you asked for no accent), being the default voice 1, being a "lively" voice 0.9, matching the pace wish up to 0.5. The highest score speaks. A voice asked by name is reserved for its speaker. Characters choose before the narrator, so if voices of one gender run out it is the narrator who changes. No two speakers share a voice while a free one exists.

## 7.3 The voices

All 55 are Amazon Polly voices used through the **generative** engine (the newest and most natural one), at full-band quality (24 kHz). The same list is available on QA and production.

"Lively" voices give a slightly different reading each time and move their pitch about twice as much: they sound more human. "Steady" voices give the same reading every time and are flatter. VideoMK never makes a steady voice the default when the accent has a lively one. Speed is the measured words per minute on one test sentence.

| Language | Voice | Accent | Gender | Speed | Family |
|---|---|---|---|---|---|
| English | Ruth (default) | American | woman | 160 | lively |
| English | Danielle | American | woman | 163 | lively |
| English | Joanna | American | woman | 165 | lively |
| English | Salli | American | woman | 163 | lively |
| English | Tiffany | American | woman | 150 | lively |
| English | Matthew | American | man | 180 | lively |
| English | Stephen | American | man | 180 | lively |
| English | Kenneth | American | man | 178 | lively |
| English | Nate | American | man | 184 | lively |
| English | Amy | British | woman | 155 | lively |
| English | Brian | British | man | 159 | lively |
| English | Olivia | Australian | woman | 171 | lively |
| English | Russell | Australian | man | 177 | lively |
| English | Curtis | Australian | man | 178 | lively |
| English | Kiara | Indian | woman | 171 | lively |
| English | Arjun | Indian | man | 167 | lively |
| English | Kajal | Indian | woman | 187 | steady |
| English | Niamh | Irish | woman | 157 | lively |
| English | Aria | New Zealand | woman | 169 | lively |
| English | Ayanda | South African | woman | 157 | steady |
| English | Jasmine | Singaporean | woman | 155 | lively |
| Spanish | Lupe (default) | Latin American | woman | 171 | lively |
| Spanish | Carlos | Latin American | man | 186 | lively |
| Spanish | Pedro | Latin American | man | 175 | steady |
| Spanish | Mia | Mexican | woman | 162 | steady |
| Spanish | Andrés | Mexican | man | 184 | steady |
| Spanish | Sergio (default in Europe) | Spain | man | 190 | steady |
| Spanish | Lucia | Spain | woman | 179 | steady |
| French | Ambre (default) | France | woman | 201 | lively |
| French | Florian | France | man | 209 | lively |
| French | Céline | France | woman | 179 | steady |
| French | Léa | France | woman | 172 | steady |
| French | Rémi | France | man | 186 | steady |
| French | Gabrielle | Canadian | woman | 178 | steady |
| French | Liam | Canadian | man | 184 | steady |
| French | Isabelle | Belgian | woman | 193 | steady |
| German | Vicki (default) | Germany | woman | 158 | lively |
| German | Tina | Germany | woman | 150 | lively |
| German | Lennart | Germany | man | 170 | lively |
| German | Daniel | Germany | man | 161 | steady |
| German | Hannah | Austrian | woman | 171 | lively |
| German | Sabrina | Swiss | woman | 146 | lively |
| Italian | Beatrice (default) | Italian | woman | 152 | lively |
| Italian | Lorenzo | Italian | man | 160 | lively |
| Italian | Bianca | Italian | woman | 139 | steady |
| Portuguese | Camila (default) | Brazilian | woman | 176 | lively |
| Portuguese | Carolina | Brazilian | woman | 173 | lively |
| Portuguese | Leo | Brazilian | man | 163 | lively |
| Dutch | Lisa (default) | Flemish | woman | 167 | lively |
| Dutch | Laura | Netherlands | woman | 162 | steady |
| Polish | Ola (default) | Polish | woman | 139 | steady |
| Polish | Ewa | Polish | woman | 122 | steady |
| Finnish | Suvi | Finnish | woman | 125 | lively |
| Korean | Seoyeon, Hyunduk | Korean | woman, man | 114, 122 | not usable: Korean videos are not enabled (no Korean font yet) |

**Languages.** Videos can be narrated in English, Spanish, French, German, Italian, Brazilian Portuguese, Dutch, Polish and Finnish (LIVE: the stage settings of both QA and production list all nine). Honest notes: no native speaker has yet judged the seven languages other than English and Spanish; their default voices were chosen by measurement, not by ear; Spain, Poland and French Canada have only steady voices.

**Characters.** When your video has a presenter or cartoon character (see the looks chapter), the character brings its own English voice: Inés the teacher Ruth, David the engineer Matthew, Priya the doctor Kiara, Mateo the chef Stephen, the Fox Joanna, Otto the owl Brian, Bruno the bear Stephen, Mika the cat Olivia, Paco the parrot Nate, Tula the turtle Amy. In other languages each character gets a lively voice of its gender in your accent (Spanish: Lupe and Carlos; in Spain Lucia and Sergio). In a cartoon conversation each character can also speak its own language (up to 3 languages): see the languages chapter.

## 7.4 How the voice reads: pace, pauses, pronunciation (AUTO)

You control none of these directly. They are listed so you know what to expect.

| Behaviour | What happens | Status |
|---|---|---|
| Speaking speed | Each voice speaks at its own natural speed (table above). No speed setting. | AUTO, LIVE |
| Emphasis and emotion | No tags are used: Polly's generative voices take their melody from the words. So the script is written to be spoken: short active sentences of mixed length, one or two real questions, everyday linking words, numbers written as people say them ("about 300"), at most one exclamation mark in the whole video, no "wow", no "welcome to" or "let's dive in". Asking for another tone in your prompt ("for children", "funny", "formal") changes the wording, and through it the reading. | AUTO, LIVE |
| Breathing room | 0.40 s of quiet before the first word of each scene and 0.55 s after the last; every scene lasts at least 2.8 s; the last scene gets 1.4 s more for the fade. These gaps shrink a little when the video would run long and scenes are held up to 1.6 s longer when it would run short. | AUTO, LIVE |
| Silent pause scenes | Sometimes a scene has no narration: a picture is held 2.5 to 8 seconds (4 by default) while the music comes up. VideoMK adds them only with a reason (a striking number, a beautiful photo, a change of section). Explainers usually get none; photo, travel and memory videos get more. Never the first or last scene, never two in a row, at most 1 scene in 4 (1 in 3 for videos of your own photos), none in conversations or videos under a minute. No keyword forces one. | AUTO, LIVE |
| One voice from start to end | A lively voice can jump to a higher register on one reading. A line that sits too far from the speaker's normal pitch is read again and the closest reading is kept. | AUTO, LIVE |
| Foreign names | A foreign name inside a line (an English brand in a Spanish video) is quietly respelled for the voice only, so the voice does not slip into the other language. Captions keep the real spelling. | AUTO, LIVE |
| Right language guard | Before any speech is made, VideoMK checks that every speaker's voice belongs to the language of its lines and replaces a wrong one with a voice of the same gender. It runs again after every edit. | AUTO, LIVE |
| One Spanish variant per video | Keeps all speakers of a Spanish conversation in one variant (Spain, Mexico or Latin American). When a voice must be shared by two characters, the second speaks at 85 % speed and the third at 115 %. | OFF (switch `speech_variant_lock`, off by default; prod: unconfirmed, it is a runtime switch) |
| Length promise | A video is never shorter than you asked and at most about 5 % longer. If the finished speech is too long, whole sentences are removed from the audio at natural pauses (never the first or last line). | AUTO, LIVE |
| Caption timing | Words are timed from the audio itself, typically within about a tenth of a second. | AUTO, LIVE |
| Scene text length | 6 to 70 words per scene. | AUTO, LIVE |

## 7.5 Music

### Music (`music`)
**What it does:** turns the background music on or off.
**How you set it:** the Music row of the new Create settings sheet on web, iPhone and Android; API field `music`. Words in the prompt do NOT switch it: "no music" typed in your prompt is not read by any rule.
**Values:**
| Value | What you get |
|---|---|
| `auto` (label "Auto" / "Automática") | "Music that fits the video, when there is a fitting track." VideoMK picks one recording from its library. |
| `off` (label "Off" / "Sin música") | "Voice and sound effects only, no background music." Stays off through every later edit of this video. |
**If you say nothing:** `auto`.
**Limits and interactions:** any other value is refused (HTTP 400, "'music' must be one of: auto, off"). No price difference. Picking a track later through the editor's API turns music back on. A video made from your own recording has no music unless you ask for it; Off also refuses it there. Whether you see the new Create sheet depends on your app version (see the Create chapter).
**Status:** LIVE in code on all three clients; prod: unconfirmed for app versions in users' hands.

### How the track is chosen (AUTO)
- **The library:** 40 instrumental recordings of about two minutes, made once with Google's Lyria music model on 24 Nov 2026 and listened to by a person. Each has a description, an energy from 1 to 5 and a tempo. They cost nothing per video. Licensing as documented: Google claims no ownership, gives no indemnity, may generate similar music for others, and the audio carries an inaudible watermark.
- **Who picks:** a small AI call, after the script is finished. It sees the title, the mood VideoMK gave the video (`calm`, `bright` or `tense`), the length, the opening line, the chapter titles, where the pauses are, and one hint from the kind of video. **It does not see your prompt.** Its rule: decide the dominant feeling first, then take the recording whose description names that feeling and topic ("a news item about a tragedy wants a solemn bed, not an upbeat newsroom one"). Energy 1-2 for calm explanations, 3 for everyday topics, 4-5 for announcements, sport and launches.
- **How to steer it:** only indirectly, through the topic and tone of your prompt. "With jazz music" has no guaranteed effect.
- **Hint per kind of video:** comparison: steady, modern. Coding tutorial: steady, minimal. Funny: light, quirky, bouncy. Health: calm, reassuring. Biography: thoughtful, warm. Kids: playful, gentle. Lists and rankings: upbeat, light. Explainer: calm, curious. Finance: steady, credible. Photo memories: warm, rising on the pauses. Product marketing: upbeat, confident. History: dignified, restrained. Mystery: quiet, creeping. Travel: warm, adventurous, sunny. How-to: light, steady. Motivation: hopeful, slowly building. Recap: thoughtful, steady. News: serious; solemn for grave news. Science: awe and curiosity.
- **Track changes:** usually one track. At most two changes, only at a real change of chapter or mood, never within 12 seconds of the start or end, with a 2.6-second crossfade.
- **No fitting track or a missing file:** the video has no music. There is no synthesised fallback.
- **Dynamic motion style** (see the motion chapter; QA ONLY per the tracker, prod: unconfirmed): the calm pick is replaced by a fast track (energy 4 or 5, 100 bpm or more), looped on the beat, and played louder (0.5 instead of 0.2).

**The 40 tracks** (id, feel, energy): `calm-pad-dawn` ambient pads 1 · `soft-piano-memory` 2 · `lofi-evening` 2 · `bright-pluck-morning` 3 · `cinematic-rise` 3 · `tense-pulse` 3 · `acoustic-warm` 3 · `minimal-tech` 3 · `uplifting-business` 3 · `dreamy-bells` music box 1 · `nature-strings` 2 · `travel-folk` 4 · `mediterranean-sun` 3 · `jazz-cafe` 2 · `documentary-wonder` 2 · `history-solemn` 2 · `inspire-build` 4 · `playful-kids` 4 · `mystery-night` 2 · `electro-chill` 3 · `hopeful-ambient-piano` 2 · `meditative-drone` 1 · `driving-electro-pop` 5 · `indie-pop-sunshine` 4 · `funk-groove` 4 · `boom-bap-beat` 4 · `synthwave-drive` 4 · `cinematic-percussive-drive` 5 · `rock-guitar-light` 4 · `bossa-nova-sunny` 3 · `afrobeat-sunny` 4 · `swing-jazz-upbeat` 4 · `baroque-strings-light` 3 · `newsroom-pulse` 4 · `space-synth-wonder` 3 · `east-asian-serene` 2 · `deep-focus-electronic` 2 · `sitcom-quirky` 4 · `noir-slow-jazz` 2 · `chiptune-adventure` 4. (List from the local draft catalogue; the published catalogue was not read: unconfirmed that all 40 are published.)

**Start, loop and end.** Music fades in over 1.5 s and fades out over the last 2.5 s. A track shorter than the video loops with a 3-second crossfade (a 10-minute video repeats the same two minutes about five times). All tracks are levelled to the same loudness.

## 7.6 Sound effects

| Item | What you hear | How to get it | Status |
|---|---|---|---|
| Transition whoosh | A soft, short whoosh just before every scene change (from the second scene on). | Automatic. Cannot be turned off in any app. | AUTO, LIVE |
| Other effects: `click`, `impact`, `shutter`, `typing`, `swipe`, `none` | A step, a big moment, a photo, writing, a quick change, or a silent transition. | The script AI no longer chooses them. Only through the editor's API (`set_sfx`), which no app exposes. | LIVE (API only) |
| Bells, dings, chimes, sparkles, pops | Nothing. Removed on 25 Nov 2026 because they made no sense over voice and music. | Not available. | removed |
| Sound-effects library | 1,441 real-sounding clips. When on, it replaces the whooshes with very few effects: at most one per 12 seconds, none in the first 2 seconds, never over loud speech, well under the voice. | Nothing to set. | OFF (switch `sfx_library_on`, waiting for the owner to listen) |

## 7.7 Your own voice and sound

| Setting | What it does | Values / default | Status |
|---|---|---|---|
| Sound of your own clips | When a scene plays your clip, its sound plays at 85 % and dips under the narrator. | automatic | AUTO, LIVE |
| Polish my voice (`voice_polish`) | For videos that keep your own recording: removes rumble and hum, reduces noise, adds warmth and presence, evens the level, softens harsh "s". No AI, no charge. If it cannot run you get the unpolished sound. | `off` (default), `on` | LIVE in code (switch on by default; prod: unconfirmed) |
| Tighten pauses and fillers (`voice_polish_tighten`) | Cuts "um", "eh" and long pauses from your recording. It changes what is said, so it is off unless you ask. | `off` (default), `on` | LIVE in code (prod: unconfirmed) |
| Second voice / dubbing (`dub`) | A translated voice over your recording, with the original kept quietly underneath. Has its own credit cost. While off, asking for it gives subtitles in that language and no charge. | `off` (default) or a language | OFF, EXPERIMENTAL (switch `dub_enabled`) |
| Dictation | Speaking your prompt instead of typing. It only fills the prompt box; it changes the video only through the words. Free: your device's own dictation. "Better dictation": clips up to 6 minutes, audio never stored. | Pro: 10 minutes a day. Max: 20 minutes a day. | LIVE; PLAN: Pro / PLAN: Max for Better dictation |
See the own-media chapter for the rest of recording-led videos.

## 7.8 The mix (AUTO)

| Item | Value |
|---|---|
| Voice level | Every line is brought to the same speech level, so two voices in one video sound equally loud. |
| Music under the voice | Low (20 % volume) and pushed down further whenever someone speaks; it comes back within half a second. |
| Music in pauses | About 2.2 times louder during a silent scene, a music-only opening or ending, with soft ramps. Videos of your photos open with 2.5 s of music alone and end with 3.5 s (1.0 and 1.5 s in videos under a minute). |
| Overall loudness | -14 LUFS, the level YouTube plays at, peaks held under -1.5 dB. Your video is neither turned down nor quieter than others when published. |
| Closing card | The 2.4-second "Made with VideoMK" card (when your plan has it) is silent. |
| Audio format | AAC, 192 kbit/s, 44.1 kHz stereo. |
| Safety | A mix that comes out silent is never delivered; the step fails and is retried. |

## At a glance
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

## Combinations
- Voice precedence: a voice named in the prompt > gender asked > accent asked > subject of the text > phone region > language default.
- A character look (presenter, cartoon) gives the character's own voice; it replaces the plain narrator default.
- A named voice of another language is never used: you get a same-gender voice of the video's language.
- Dutch, Polish, Finnish: a man's voice cannot be given; a woman's voice speaks and the plan notes it.
- Music `off` wins over everything, including the dynamic style's fast track and a music bed on your own recording. Only a hand-picked track in the editor API turns it back on.
- Dynamic style replaces the AI's calm music pick with a fast track.
- Conversations and videos under a minute get no pause scenes.
- With the sound-effects library on, the whooshes are replaced; with it off (today), only whooshes play.

## Known gaps in this area
- **No voice picker.** A creator cannot choose or preview a voice; the only route is prompt words, and the result is not shown before the video is made.
- **Web and phones differ.** The web app sends no region, so the same prompt can get Ruth or Lupe on web and Amy or Sergio on a phone.
- **"Slow voice" does almost nothing.** The pace wish only nudges which voice is cast; speed is never changed.
- **"No music" in the prompt is ignored.** Only the Music switch works. A creator who types it and leaves Auto gets music.
- **You cannot choose the music.** No mood or track picker at Create; the music AI never sees the prompt, and its "avoid recently used tracks" input is not connected, so repeats across videos are not prevented.
- **Long videos loop one 2-minute track** unless the AI asks for a change (at most two).
- **Spanish in Europe defaults to a man from the flatter voice family** (Sergio), while every other default is a lively woman's voice; "Europe" includes countries such as Russia and Ukraine.
- **The whoosh cannot be turned off** and no "sound effects" switch exists.
- **Music named after bells remains** (`dreamy-bells`) although bell-like effects were removed at the owner's request; worth a listen.
- **Speech is synthesised in a US Amazon region** while the product runs in the EU (to note for the privacy texts).
- **Internal music documentation is out of date** (it still describes a synthesiser and 10 styles that no longer exist).

## Try it
1. "Explain how tides work, with a British voice." Music Auto. Expect: Amy narrates; a calm, curious track; whooshes between scenes.
2. "Un vídeo sobre la historia de Sevilla." From a phone in Mexico. Expect: Sergio (Spain) because the subject is Spain, not Lupe.
3. "An interview between a female scientist and a male journalist about black holes." Expect: two different voices, a woman and a man, likely different accents, no pause scenes.
4. "Use Brian. A solemn two-minute history of the Somme." Expect: Brian narrates; a dignified, restrained track such as a solemn history bed.
5. "A quick product launch teaser for a running app." Music Off. Expect: narrator and whooshes only, no music at all, also after edits.

---
