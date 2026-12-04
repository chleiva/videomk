# Voice picker and Music picker in Create (R476, R477; delivery plan W2.1, W2.2)

4 Dec 2026. On main, NOT deployed. Web app built; iPhone and Android: change notes in section 9 (no build was made). Spend: USD 0.0495 (Polly, the voice samples); no
model call, no render.

## 1. What the creator sees (web app, Video settings sheet, section Sound)

Both pickers are rows that open **in place** (a disclosure: no sheet on the sheet, no menu). Closed, the sheet has one row more than before.

| Row | Closed | Open |
|---|---|---|
| Narration language | unchanged | unchanged |
| **Voice** | `Voice` ... `Chosen for you ⌄` (the same row as before, now a button) | "Chosen for you" (default) and the 2 or 3 voices of the video's language. Each voice: its name, one quiet line ("Woman · United States"), a sample button. One line under the list says which language the voices are for. |
| Music | `Auto / Off`, unchanged | |
| **Mood** (only while Music is Auto) | `Mood` ... `Any ⌄` | Seven chips: Any, Calm, Warm, Upbeat, Inspiring, Dramatic, Modern. Once a mood is chosen: "Track", a list with "Chosen for you" first and the tracks of that mood, each with a sample button. |

Rules:

- **The voice list is for the narration language chosen in the form.** While the form says "same as my description" the list is for the language the app is shown in, and
  the line under it says so: "If your video is in another language, the closest voice speaks." The server keeps that promise (section 4).
- **A language with fewer than two voices keeps the old line** ("Voice: Chosen for you", no button). Today that is Finnish (section 3).
- Choosing does not close the row, so voices can be compared. Changing the narration language forgets a voice of the other language. Choosing another mood forgets the track.
- Music Off hides the Mood row (only what applies is shown) and nothing of it is sent; back on Auto the choice is still there.
- "N changed" on the summary chip counts Voice and Music once each when they are off their default. Reset to suggested clears both.
- An older server (no picker keys in the capabilities) or the knob off: the section is exactly what it was.

Samples: one audio element for the whole sheet, so two samples never play at once; the same button stops it; a new one stops the old one; closing a row or the sheet stops
it. States: idle (play), loading (spinner), playing (stop, `aria-pressed`), could not play (one line under the list, a polite live region; offline has its own sentence).
The files of a list that was opened are kept in memory, so they start at once and still play if the connection drops afterwards. Nothing is fetched before a row is opened,
and nothing when the browser asks to save data.

Design rules followed: docs/CREATE_UX_R362.md (one sheet, defaults do the work, show only what applies), the sheet's own components and tokens (`opt-row`, `vs-value`,
`vs-len` chips, `label`, `hint`, `icon-btn`, `Spinner`), 44 pt targets, focus rings of the sheet, selection never by colour alone (radio mark and `aria-checked`), text
wraps at 200 %, the only motion is the chevron turn (off under reduced motion), English and Spanish, no text in code.

## 2. Request fields (`POST .../videos/generate`, and the stored draft)

| Field | Values | Default | Meaning |
|---|---|---|---|
| `voice` | `auto`, or a voice id from `capabilities.voice.by_language` | `auto` (send nothing) | The narrator of the video speaks with this voice. |
| `music_mood` | `auto`, `calm`, `warm`, `upbeat`, `inspiring`, `dramatic`, `modern` | `auto` (send nothing) | The music is chosen among the tracks of this mood. |
| `music_track` | `auto`, or a track id from `capabilities.music.tracks` | `auto` (send nothing) | This track plays for the whole video. Wins over `music_mood`. |

- `music: "off"` (R363) wins over both: a mood or a track sent with it is dropped by the server.
- Anything else is HTTP 400 with what is allowed (`'voice' must be 'auto' or one of: Ruth, Matthew, ...`). Nothing is charged.
- `auto` and absent store nothing: a request that chooses nothing is stored and planned exactly as before.
- **Price:** none. The voice is one of the voices the video would use anyway; the library tracks are ours; a chosen track even saves the small music call. No credit change,
  nothing bound into the price token (the same as `music: off`). R358: there is no new paid path, so no credit price and no margin line.

Capabilities (added keys; everything that was there is unchanged, and `voice.options` stays `[]` so an older app keeps showing "chosen for you"):

```json
"voice": {"chosen_for_you": true, "options": [], "title": "Voice", "note": "...",
          "param": "voice", "default": "auto", "auto_label": "Chosen for you", "hint": "If your video is in another language, the closest voice speaks.",
          "by_language": {"en": [{"id": "Ruth", "name": "Ruth", "gender": "female", "locale": "en-US", "label": "Woman · United States", "preview": "voice/en/Ruth.mp3"}, ...], "es": [...]}},
"music": {"param": "music", "default": "auto", "options": [auto, off],
          "moods": {"param": "music_mood", "default": "auto", "title": "Mood", "options": [{"id": "auto", "label": "Any"}, {"id": "calm", "label": "Calm"}, ...]},
          "tracks": {"param": "music_track", "default": "auto", "title": "Track", "auto_label": "Chosen for you",
                     "options": [{"id": "jazz-cafe", "title": "Jazz cafe", "mood": "warm", "preview": "music/jazz-cafe.mp3"}, ...]}}
```

`preview` is a path under the app's bundled `previews/` folder (section 5), never a URL. A language absent from `by_language` has no picker. R493 (4 Dec 2026): `voice` also carries `min_voices` (2) and `no_picker`, every narration language that has no picker with its reason (today `{"fi": {"reason": "single_voice"}}`: Finnish has one voice, Suvi, so nothing is offered and the row stays "Chosen for you"; this is intended). Every narration language is in exactly one of `by_language` and `no_picker`; older apps ignore the new keys and read `by_language` as before. Labels follow `X-Locale`
(English and Spanish). Knob `sound_picker_on` (common/plans.py, **on** by default): `plans_admin.py config set sound_picker_on false` removes the added keys at once; the
fields stay accepted, so an app that is open keeps working.

## 3. Voices per narration language

The offered set is `common/sound_choice.VOICES` (both knobs of 4 Dec 2026 off) and `sound_choice.LONGFORM_VOICES` (knob `voice_longform_on` on): the stage default first, a man where
Polly has one, and other accents or timbres. Every id, gender and accent is checked against the catalogue (`engine/voices.py`) by `tests/test_sound_picker.py` and
`tests/test_voices_best_engine.py`. **Studio voices are opt-in only** (lead decision of 4 Dec 2026): with the knob on they are ADDED at the end of the list, the default
selection is never one of them, and each carries `engine: "long-form"`, `badge` ("Studio quality" / "Calidad de estudio" / "스튜디오 품질" / "スタジオ品質") and `price_note`
("Uses more credits; you see the number before you start." in the four languages). **No rate is shown anywhere** (owner rule of 4 Dec 2026, guarded by
`tests/test_no_credit_minute_wording.py`): the quote before Create shows this video's exact extra credits in its "Long-form narrator voice" line (unit `credit`, the same shape as
the second-voice line). `longform_credits_per_minute` is an internal config name only.

| Language | Offered (knobs off) | Offered with `voice_longform_on` | Note |
|---|---|---|---|
| English | Ruth (woman, US), Matthew (man, US), Amy (woman, UK) | the same three, then **Gregory** (man, US, Studio) | Polly's other long-form voices: Patrick (Studio, nameable, not offered), Ruth and Danielle (always generative here) |
| Spanish | Lupe (woman, Latin America), Carlos (man, Latin America), Sergio (man, Spain), **Lucia** (woman, Spain) | the same four, then **Alba** (woman, Spain, Studio), **Raul** (man, Spain, Studio) | owner 4 Dec 2026: more Spain voices; Lucia is added for everyone (generative, no price change) |
| French | Ambre (woman, France), Florian (man, France), Gabrielle (woman, Canada) | same | no long-form French |
| German | Vicki (woman, Germany), Lennart (man, Germany), Hannah (woman, Austria) | same | |
| Italian | Beatrice (woman), Lorenzo (man) | same | two: the third Italian voice (Bianca) is of the flat family |
| Portuguese (Brazil) | Camila (woman), Leo (man), Carolina (woman) | same | |
| Dutch | Lisa (woman, Belgium), Laura (woman, Netherlands) | same | **gap: no man's voice** in any Polly engine |
| Polish | Ola (woman), Ewa (woman) | same | **gap: no man's voice**; both labels read the same, the sample tells them apart |
| Finnish | none | none | **gap: one voice (Suvi)**, so there is nothing to choose and the row stays "Chosen for you" |
| Korean | (only with `narration_cjk_on`) Seoyeon (woman), Hyunduk (man) | same | generative, Polly's best for Korean (Jihye is neural only: not offered) |
| Japanese | (only with `narration_cjk_on`) Kazuha (woman), Takumi (man), Tomoko (woman) | same | **neural**: Polly has no generative or long-form Japanese voice |

The full audit of every Polly voice per language and engine is in `docs/LANGUAGES.md` "Voice quality audit (4 Dec 2026)".

### Long-form voices and their price (4 Dec 2026, knob `voice_longform_on`, OFF)

Polly's long-form engine (us-east-1 only; Ruth, Danielle, Gregory, Patrick for US English; Alba, Raul for Spain) costs **USD 100 per 1M characters** against 30 for generative and
16 for neural (list prices verified read-only with the AWS Price List API on 4 Dec 2026: `USE1-SynthesizeSpeechLongForm-Characters` 0.0001, `...Generative...` 0.00003,
`...Neural...` 0.000016, standard 0.000004).

- **Opt-in only (lead decision of 4 Dec 2026).** The knob changes NOTHING for a video that does not ask for a Studio voice: every default, second voice, gender or accent wish and
  cast is the generative one of before (Ruth for US English, Sergio for Spain, Lupe elsewhere; a Castilian wish gets Lucia or Sergio), and no voice changes engine: Ruth and
  Danielle always speak generative. The Studio voices are the long-form-ONLY voices (Gregory, Patrick, Alba, Raul; `voices.is_studio`): the automatic casting never chooses one
  (`voices.names` leaves them out); one speaks only when the creator PICKS it in the voice picker or NAMES it in the request ("narrated by Raul", "con la voz de Alba"; the
  director's `voices` field, `voices.canonical`). Its engine is long-form, the only one Polly has it in; the plan records `tts.engines = {voice: "long-form"}` and the video
  row `speech_engine`. A plan that holds a Studio voice keeps it after the knob goes off again (the wrong-language guard only repairs a voice of another language), and its
  edits keep its sound. Tests: `tests/test_voices_best_engine.py` (the whole default casting is compared, knob off against knob on, for ten languages and 14 regions).
- **What Polly long-form supports** (Polly documentation, read 4 Dec 2026; checked live where marked): region us-east-1 only; **speech marks: all types** (word marks
  checked live on Alba: `Hoy` 0 ms, `hace` 612 ms ...), the generative engine has none (our caption timing comes from the audio, `engine/align.py`, for every engine);
  SSML: break, lang, p, s, sub, w, say-as, phoneme, mark in full, prosody partial (the product sends SSML only for a shared voice's `<prosody rate>`); unsupported SSML is an
  error; **SynthesizeSpeech takes up to 3,000 billed characters (6,000 in all) per request** in every engine, the audio is capped at 10 minutes; 8 requests a second (burst 10)
  and up to 26 at once for long-form and generative, 8 (burst 10) and 18 for neural. **Latency measured** on the previews: long-form 2.7 to 2.8 s for 65 to 74 characters,
  generative 1.1 to 1.2 s, neural 0.3 s (us-east-1 from Europe); a beat of 70 words takes a few seconds more with long-form, inside the beat step's budget.
- **Chunking.** A line longer than one request (none in a normal plan: a beat is at most about 70 words) used to be cut at 2,900 characters; it is now said whole, in pieces cut
  at sentence ends (`。！？` too), then commas, then spaces, each one request, joined with 0.12 s of silence (`engine/audio.split_for_request`, `engine/tts.PollyTTS.synth`).
- **No retakes for long-form.** The register retakes (engine/register.py) exist because a lively generative voice gives a new take each time; a voice recorded as long-form or
  neural in `tts.engines` gets none (and no paid retake).
- **Price (R358).** A video that will speak with a Studio voice pays its own quote line, "Long-form narrator voice", shown in the quote before Create:
  `longform_credits_per_minute` (default 10 reference credits, so +1 credit per started minute at scale 1 and +10 in the app). The extra cost is USD 0.1155 a started minute
  at P90 (1,100 characters a minute: Gregory 1,022, Patrick 990, Raul 962, Alba 954 measured; x 1.5 for repair rounds; x USD 70 per 1M; median about USD 0.067), which gives a
  67 % margin at the lowest paid credit (USD 0.354) and 73 % at 0.425, at every length from 15 s to 12 min (`tests/test_longform_price.py`). The quote and Create apply ONE
  shared rule (`quote_api.longform_voice`): a Studio voice picked in the form, or, with no picker choice, a Studio voice named in the words with a voice cue ("narrated by",
  "use", "voice of", "con la voz de"; a bare name such as "St Patrick's Day" or "the Alba region" is not a request). Nothing else is ever charged: a request that picks or
  names no Studio voice gets no line, at any knob setting. A Studio voice the cue missed but the director cast from the words is not charged; the margin report counts it as
  absorbed in its SPEECH BY ENGINE line (`c_speech` per started minute by `speech_engine`). Knob off: every price, token and charge as before.
- **The owner listens first.** Alba, Raul and Gregory are on the review board; no price or default decision before that.

## 4. How a choice reaches the video

`common/sound_choice.py` (pure: no model, no AWS) holds all of it; `engine/handlers/plan_handler.py` calls it.

**Voice** (`settle_voice`, after the director's casting, before the speech guard):
- the narrator, or the only speaker, takes the chosen voice; a character who already had it gets the narrator's earlier voice (no two speakers share because of the choice);
- **a voice of another language than the video's is corrected**: the closest voice of the video's language speaks (`voices.safe_voice`: the same gender where the language
  has one), and the delivery record says so. The guard `voices.settle` runs afterwards as always;
- a conversation between characters with no narrator keeps its cast; the record says why;
- an operator-forced voice (`TTS_VOICE`) still wins; a provider other than Polly ignores the choice.
- The plan keeps `voice_choice` {asked, voice, speaker, status, reason}.

**Music** (`narrow` before the plan, `settle_music` after it):
- a chosen **track** that is in the library plays; the director is handed an empty catalogue, so **no music call is made**; the dynamic motion style keeps the chosen track
  (with its beat grid when the library has one);
- a chosen **mood** narrows the library the music choice sees to that mood's tracks (the planner still picks the one that fits the script);
- a track that is gone from the library: its mood stands in; a mood with no track left: the whole library; both are recorded as adapted;
- the recording-led route: the edit director's music bed is chosen from the same narrowed list.
- The plan keeps `music_choice` {music_mood, music_track, track, status, reason}.

**Moods are derived from the library**, not invented: every tag of `music/catalog.json` belongs to exactly one mood (`MOOD_TAGS`), and a track's mood is the mood of its
first tag. A tag the table does not know fails the test, so a new track is classified when it is added. Today: calm 7, warm 7, upbeat 9, inspiring 5, dramatic 7, modern 5
(40 tracks).

**Form beats words** (Creative Brief, `common/creative_brief.py`): a picker choice is a `form` field (`voice` = the id; `music` = want, with `mood` / `track`). With the
knob `creative_brief_on`, "no music" in the request and a track chosen in the form gives the track, and the record line says "Your choice in the form was used, not the
words of the request." The form's default is not a choice: with nothing chosen, "no music" in words still switches the music off. A voice in words alone is still "not
possible yet" (unchanged). The typed fields work with the brief knob on or off.

**Delivery record** (`delivery_record_on`): one line per choice, e.g. `{"field": "voice", "status": "applied", "asked": "Matthew", "delivered": "Matthew", "source": "form",
"line": "Voice: Matthew."}`, `Music: Jazz cafe.`; adapted lines carry a reason: `voice_other_language`, `voice_conversation`, `music_track_unavailable`,
`music_mood_unavailable` (English and Spanish sentences in `common/delivery.py`).

## 5. Previews: static files, made once

`frontend/public/previews/` (4.1 MB, 70 MP3 files since 4 Dec 2026) ships with the web app and is the folder the phone apps bundle:

```
previews/manifest.json            what can be offered (every knob) and every file with its size and hash (generated)
previews/voice/<lang>/<Voice>.mp3  30 files, about 25 to 45 kB, 4 to 6 s, 24 kHz mono: "Hi, I'm Ruth. This is how your video will sound when I tell your story."
previews/music/<track-id>.mp3      40 files, about 80 kB, 10 s cut from second 20 of the library recording, levelled, short fades, 64 kbit/s stereo
```

`backend/scripts/sound_previews.py` remakes them:

| Command | Does | Cost |
|---|---|---|
| `tracks --catalog <catalog.json>` | rewrites `lambdas/common/music_picker_data.py` from the library's catalogue | free |
| `music --library <folder with the mp3 files>` | cuts the music clips with ffmpeg | free, no network |
| `voices --profile qa [--only Ruth] [--force] --yes` | ONE Polly sample per voice any knob can offer (`sound_choice.every_offered`) that has no file yet, with the voice's best engine; prints characters and dollars first and stops without `--yes` | long-form USD 100, generative 30, neural 16 per million characters |
| `manifest`, `check` | rewrites the manifest; exits 1 when a preview is missing | free |

Made on 4 Dec 2026: 21 samples, 1,650 characters, **USD 0.0495** (expected 0.05, cap 0.50). Added the same day (owner order: Korean, Japanese, Spain, best engine): 9 samples,
486 characters, **USD 0.0272** (expected 0.0272): Gregory, Alba, Raul (long-form), Lucia, Seoyeon, Hyunduk (generative), Kazuha, Takumi, Tomoko (neural); the Korean and
Japanese voices say their names in their own script (`sound_choice.SAMPLE_NAME`). Ruth's sample stays the generative one of before (not re-made: same voice, same id). A new voice costs about USD 0.003. When the library changes: `tracks`, `music`,
`manifest`, commit; `tests/test_sound_picker.py` fails until every offered voice and track has its file.

## 6. Accessibility

- Rows: `button` with `aria-expanded` and `aria-controls`; the list is a `radiogroup` of `radio` buttons (roving tab stop, arrow keys, Home, End; Space or Enter chooses).
- Sample buttons are separate buttons after each item: "Play a sample of Ruth" / "Stop the sample of Ruth", `aria-pressed` while it plays. Never autoplay.
- The line under a list is `role="status"`, polite: the hint, or "This sample could not be played." / the offline sentence.
- 44 pt targets (the drawn disc is 36 px inside it); 14 px text or more; contrast 4.5:1 checked in the browser in light and dark; forced colours keep the selection.
- 200 % text: rows wrap, nothing is cut, no sideways scroll.

## 7. Tests and evidence (all deterministic, no model, no render)

- `backend/tests/test_sound_picker.py`: picker data per language against the voice catalogue, the gaps, moods against the library, a preview file for everything offered,
  the typed fields and their 400s, capabilities (EN, ES, knob off), `narrow`, `settle_music`, `settle_voice` (forced, other language, swap, conversation), the Plan step end
  to end on moto (forced track without a music call, mood, voice, Off wins, wrong-language voice corrected), form > words, the delivery lines.
- Web: `src/lib/soundPicker.test.ts`, `src/lib/previewPlayer.test.ts`, `src/components/app/soundPickers.test.tsx`.
- Browser: `frontend/scripts/check-sound-pickers.mjs` (130 checks; every API call mocked): before and after, phone 390 and desktop 1440, light and dark, Spanish, 200 %
  text, keyboard, a sample playing, one that fails, one that plays with the connection gone, the Create request body. Screenshots are attached to the evidence record
  `sound-pickers-browser-check`.

## 8. Deploy and switches

- Backend: the usual Lambda code deploy (launcher, capabilities, plan step, video retry; `common` and `engine`). No infrastructure change, no new permission.
- Web: the usual site deploy; it carries `public/previews/` (3.8 MB of static files, fetched only when a row is opened).
- The web pickers live in the Video settings sheet, which is behind the `createV2` flag like the rest of that sheet.
- Order does not matter: a new web app on an old server shows the old rows; an old app on a new server ignores the added keys.
- Off switch: `sound_picker_on false`.
- 4 Dec 2026: the knobs `voice_longform_on` and `narration_cjk_on` (both OFF; `plans_admin.py config set <knob> true`, no deploy once the code is deployed) decide which of the
  bundled voices are offered. **The phone apps must bundle the nine new previews** (voice/en/Gregory, voice/es/Lucia, Alba, Raul, voice/ko/*, voice/ja/*) in their next build
  before either knob is turned on: an app without a file shows the row without a sample.

## 9. iPhone and Android: change notes for one sequential mobile build

Not built or run here. Both apps mirror the web design of section 1. Nothing breaks if they ship later.

**Assets.** Copy `frontend/public/previews/` as it is into the app bundle: iOS as a folder reference `Previews/` in the app target (keep the sub-folders); Android under
`app/src/main/assets/previews/`. 3.8 MB. Resolve `capabilities...preview` against that folder; a file that is not in the bundle means no sample button for that item.
Never fetch a sample from the API.

**Model** (iOS `VideoMKCore/CreateModels.swift`, Android `core/CreateModels.kt`, next to `music`): `voice: String? = nil`, `musicMood: String? = nil`,
`musicTrack: String? = nil`. Parse `capabilities.voice.by_language` ([lang: [id, name, label, preview]]; keep a language only with 2 or more), `music.moods.options`
(drop `auto`, keep its label as the "Any" label, drop a mood with no track) and `music.tracks.options`. Absent keys: no pickers.

**Request** (iOS request builder next to `music`; Android `core/GenerateBody.kt`): send `voice` only when a voice is chosen AND it is in the list of the current language
(the form's narration language, else the app language); send `music_mood` only when a mood is chosen and Music is not Off; send `music_track` with it when a track of that
mood is chosen. Never send `auto`. Draft restore: read the three keys from `options`.

**Rules to port** (they are small and pure; tests exist on the web in `soundPicker.test.ts`): `voiceLanguage`, `voicesFor`, `liveSound` (a voice of another language, a
track of another mood: back to the default), `chooseMood` (another mood forgets the track), `soundRequest`, `soundChanged` (iOS `V2Rules.changedCount`, Android
`core/CreateSettingsV2.kt`: plus one for a voice, plus one for a mood).

**UI** (iOS the v2 settings sheet in `CreateV2App.swift`; Android `ui/VideoSettingsSheet.kt`), section Sound, same order as the web:
- Voice: a `DisclosureGroup` (iOS) / an expandable row (Android) titled "Voice" with the value at the trailing edge. Content: a single-choice list, "Chosen for you" first,
  then each voice with name, label and a trailing play button (44 pt; `play.fill` / `stop.fill`; Material `PlayArrow` / `Stop`). A language without a list: today's plain row.
- Mood: the same pattern under the Music control, only while Music is Auto: a wrapping chip row (Any first), then "Track" and the single-choice list of that mood.
- Player: ONE `AVAudioPlayer` (iOS) / `MediaPlayer` or ExoPlayer (Android) for the sheet, from the bundled file; starting a sample stops the other; stop when the row
  closes, the sheet closes or the app goes to the background; respect the silent switch on iOS (`.ambient` category), request no audio focus beyond transient on Android.
- Accessibility: list items are radio buttons / `selectable` with `Role.RadioButton`; the play button is labelled "Play a sample of {name}" / "Stop the sample of {name}"
  and announces its state; the hint line is a footnote under the list; Dynamic Type and font scale 200 % must wrap; reduced motion: no expand animation.
- Identifiers for the UI tests: `voiceRow`, `voiceOption_<id>`, `voicePlay_<id>`, `moodRow`, `mood_<id>`, `trackOption_<id>`, `trackPlay_<id>`.

**Strings** (English / Spanish; the web keys are `cx2.sound.*` in `frontend/src/i18n/app-create.{en,es}.json`):

| Key | English | Spanish |
|---|---|---|
| voice_hint_auto | Voices for videos in {language}. If your video is in another language, the closest voice speaks. | Voces para videos en {language}. Si tu video está en otro idioma, hablará la voz más parecida. |
| voice_hint_exact | Voices for videos in {language}. | Voces para videos en {language}. |
| sample_play / sample_stop | Play a sample of {name} / Stop the sample of {name} | Escuchar una muestra de {name} / Detener la muestra de {name} |
| sample_error | This sample could not be played. | No se pudo reproducir esta muestra. |
| mood / mood_any | Mood / Any | Ambiente / Cualquiera |
| mood_hint_any | We pick the music that fits your video. | Elegimos la música que mejor le va a tu video. |
| mood_hint_mood | We pick a track of this mood, or you can choose one. | Elegimos una pista de este ambiente, o puedes elegir una. |
| track / track_auto | Track / Chosen for you | Pista / Elegida por nosotros |

Voice labels, mood labels and track titles come from the capabilities (already in the app's language). The apps' other seven languages need these few strings translated
with the build; the server labels are English and Spanish only today (open point 3).

**Tests to add with the build:** the request body (absent, voice, mood, mood + track, Music Off), the parser of the capabilities, row visibility per language (Finnish:
plain row), and that every `preview` of the capabilities fixture resolves to a bundled file.

## 10. Open points

1. **Owner listening pass.** Nobody has listened to the 21 voice samples and the 40 clips as a set. The clip is a fixed 10 s from second 20 of each track; a track whose
   best part is elsewhere can get its own offset in the script.
2. **Voice in words** ("a female voice", "a British narrator"): built in AI flow slice 8 (docs/NARRATION_PACE.md): gender and accent are cast from the catalogue; the picker still wins.
3. **Server labels in seven more languages** (French, German, Italian, Portuguese, Dutch, Polish, Finnish) for the phone apps: the backend's own strings are English and
   Spanish only.
4. **Track titles are not translated** ("Jazz cafe" in every language): they are names in the library's catalogue.
5. **A Dutch or Polish man**: needs voices Polly does not have in any engine (owner rule: Polly only). The second Spanish woman is Lucia since 4 Dec 2026 (and Alba with the long-form knob).
9. **Studio voices by ear.** The owner listens to Alba, Raul and Gregory (review board) before the knob goes on. The knob changes nothing for a video that does not pick one.
6. **The editor** already has `set_voice` and `set_music`; the same two rows could be reused there with the same samples. Not in this task.
7. **Web flag.** The pickers are in the v2 Video settings sheet (`createV2`); the older Options popover shows neither row and was not changed.
8. **True offline on the web** would need a service worker; today a sample plays offline once its row was opened in this visit. In the phone apps the files are in the bundle.
