# One language, one variant, every line (R297, 30 Nov 2026)

Owner report: a Spanish video with several speakers had two places where "an English speaker was trying to speak Spanish". This note says what the stored
videos show (by ids, no text), the rule that is now in code, the voices it relies on, and what is NOT proven.

## 1. What the stored videos show (QA, 552357225438, read-only, no spend)

The owner's account made four Spanish videos between 20:49Z and 21:26Z. Ids (first 8 characters):

| video | look | spoken lines | speakers and stored voice (variant) |
|---|---|---|---|
| 253d7587 (5 min) | cartoon conversation with a board | 50 (17, 17, 16) | ines Lucia (es-ES), david Sergio (es-ES), owl Carlos (es-US) |
| b4d1bda6 (1 min) | cartoon conversation with a board | 10 (4, 3, 3) | ines Lucia (es-ES), david Sergio (es-ES), owl Carlos (es-US) |
| 1180ae74 (5 min) | own photos and clips, two speakers | 43 (22, 21) | lucia Lucia (es-ES), pablo Sergio (es-ES) |
| 0819fe76 (3 min) | whiteboard, narrator | 19 | narrator Sergio (es-ES) |

Facts, all read from the stored plan, the timeline and the audio files of each video:

1. **No line was recorded with a voice of another language.** Every spoken beat of the four videos has a Spanish voice in the plan (`voices`), in the beat's own
   `media.voice`, and the audio key of every timeline scene is the audio key of the plan beat of the same id (0 mismatches in 93 scenes with speech). The plan language is `es`
   everywhere, resolved once (`language: es`, no `polyglot`, no per-beat `lang`). Speech was asked as plain text (`TextType=text`): no SSML and no `lang` tag in any line.
2. The median pitch of every line is that of its voice (Lucia about 195 Hz, Sergio about 98 Hz, Carlos about 106 Hz). No line is at the pitch of a woman's voice on a man's
   speaker or the reverse. Three lines of Sergio sit 3 to 5 semitones above his median (253d7587 lines 23 and 45, 1180ae74 line 33); a steady voice normally stays within 1.
3. **253d7587 and b4d1bda6 mix two Spanish variants.** The cast was a woman and two men. In Spain Polly has one generative woman and one generative man (Lucia and Sergio),
   so the third speaker (the owl) took Carlos from es-US. The plan says so itself (`voice_notes`: "owl: no es-ES voice for a male speaker: Carlos (Latin American (US), male)
   speaks instead"). The same happens in 5 of the 76 Spanish plans on QA (2 es-ES + es-US, 1 es-ES + es-MX, 2 all three variants).
4. **1180ae74 has an English event name inside three Spanish lines** (lines 0, 21 and 33; a two-word name). Lines 21 and 33 are Sergio, line 0 is Lucia. 253d7587 has one
   Swiss place name. Nothing else in the four videos has a word of another language.
5. Across all 352 stored QA plans, no plan outside the polyglot videos (13, made on purpose with several languages) has a voice of a language other than the plan's.
   Eight old plans have no voice at all (they were made before the cast existed).

So the stored data does not show a casting error of the kind "a Spanish line was given an English voice". The two causes that the data does show, and that fit "an English
speaker trying to speak Spanish", are:

* **A voice of another variant in the same video** (Carlos, es-US, third speaker of the cartoon conversations). Not English, but a different accent in the middle of a dialogue.
* **English words inside a Spanish sentence, read by the generative engine.** The generative engine is a large language-model voice; the documentation says that without a
  `lang` tag every word is read "in the language of the voice", but it also warns that the voices are not deterministic. The three lines with the English event name are the
  only lines of the four videos with English words, and one of them (1180ae74 line 33) is the one whose pitch sits 3.1 semitones above its speaker's median.

Which of the two (or something else) the owner heard on which line is **not proven**: nobody can listen here and no speech-to-text was run (spend rule). The one cheap and
decisive check is below in section 6.

One real hole was also found and closed: `PollyTTS` sends `VoiceId = voice or "Ruth"`, so a plan that reached the speech step with an empty voice would have been read by an
English voice. No stored plan did (the beats' `media.voice` are all set), but nothing prevented it.

## 2. The rule

A video has ONE spoken language, resolved once (the request's choice, or the language of the person's words when it is "auto": `v3/director.py`, one small call, once), and,
for Spanish, ONE variant. Every line of every speaker is spoken by a Polly voice of that language and that variant. In code:

* `voices.video_locale(language, region, genders, prefer)`: the variant of the video, decided once from the whole cast. The brief's own request wins (a named voice or an accent,
  when they agree on one variant). Otherwise the variant whose voices can give every speaker a voice of their own (women and men counted separately); among equals the viewer's own
  variant, then its nearest. `VARIANT_LOCKED = {"es"}` for now: Spanish is the language where the variants are audibly different and where Polly has voices to choose from.
* `voices.cast_voices`, `presenter_policy.voice_for` (cartoon cast, presenter, polyglot recast) all take that variant: every voice comes from it.
* A speaker whose first choice has no voice in the language (an English name, an English accent) gets the closest free voice of the same language and variant, **of the same
  gender** (a named voice that cannot be used gives its gender to its replacement). It is decided once per video, so a speaker has the same voice in every line.
* When the variant has fewer voices than the cast, a voice is **reused** (never taken from another variant or language), and the speakers that share it are told apart by their
  speaking rate (`voices.reuse_rates`, `plan.voice_rate`; the second speaker 85%, the third 115%). The narrator gives way before a character does.
* **The guard**, `voices.settle(plan)`, runs in the plan step after all casting (look, presenter, polyglot) and before any speech, and after every edit. It is pure (`voices.repair_cast`):
  it fails nothing at run time, it repairs: every speaker gets a voice of its own line's language (and, for a new video, of one variant), it logs
  `VOICE_LANGUAGE_REPAIRED speakers=.. lines=.. details=..` and emits the metric `VoiceLanguageRepaired` (namespace `videomk/Voice`), and it writes `plan.voice_guard`. A plan that is
  clean is left byte for byte as it was.
* `voices.beat_voice` (used for the audio hash, the speech, the length fit and the register) is itself language-safe: a voice of another language in the cast is replaced by the
  voice the guard would give, and an empty voice becomes the language's default (English keeps Polly's own default so old plans keep their hashes). The speech step logs
  `VOICE_LANGUAGE_REPAIRED_AT_SPEECH` and emits `VoiceLanguageRepairedAtSpeech` when it had to. `plan_langs.audit` still reads the stored voice, so an audit sees the cast as it is.
* Edits: an edit of one line keeps the speaker's voice (a speaker's voice does not change when a line is edited; nothing is re-cast on an edit; the guard only repairs a voice of
  another language). `set_voice` refuses a voice of another variant of the video's Spanish. An old video that already mixes variants keeps every voice it has (no re-cast, no new audio).
* Not changed on purpose: English videos keep their hand-picked, mixed accents (owner decision of 27 Nov); other languages keep their accent rules (see section 7).

### Foreign words inside a line

They are read by the voice of the video, as plain text, with no `<lang>` tag. Polly documentation (checked 2026-11-30, "Specifying another language for specific words"): the
`<lang>` tag is available to the generative engine **only around full sentences**, so an English name inside a Spanish sentence cannot be marked without marking the whole sentence;
and without the tag "all of the words in the input text are spoken in the language of the voice". A `<lang>` around a full sentence would make the Spanish voice read that sentence in
English: the opposite of this rule. So no `<lang>` is written anywhere. The only SSML the engine ever writes is `<speak><prosody rate="..">line</prosody></speak>` for a shared voice,
around the whole line (the generative engine takes `rate` and `volume`, not `pitch`, and only around full sentences).

### Which variant a video uses and why

A Spanish video uses the variant of the viewer (Spain Spanish, es-ES, for a viewer in Europe; Latin American, es-US, elsewhere; the language check's variant tag and the brief's own
request come first: `docs/LANGUAGES.md`) **as long as that variant has a voice for every speaker**. The cartoon conversation of the owner's videos is a woman and two men: only es-US
(Lupe, Pedro, Carlos) has three voices, so such a video is es-US for every speaker, even for a viewer in Spain. A Spanish viewer who asks for a Castilian voice by name or accent
keeps es-ES and hears a shared voice with a different rate. One variant, never mixed. The choice trades a Castilian accent for three distinct voices; the lead can reverse it by
changing `video_locale` to prefer the home variant over coverage.

## 3. Voices the rule relies on (Polly documentation read 2026-11-30; catalogue `engine/voice_data.py` checked 2026-11-27)

Spanish, generative engine (the only one the product uses; `tts.engine = generative`, Polly region us-east-1):

| variant | women | men | in the catalogue |
|---|---|---|---|
| es-ES | Lucia | Sergio | yes (both also neural; Lucia also standard) |
| es-MX | Mia | Andrés | yes (both also neural; Mia also standard) |
| es-US | Lupe | Pedro, Carlos | yes (Lupe, Pedro also neural; Carlos generative only) |

Other Spanish voices exist in other engines only and are not used: es-ES Conchita and Enrique (standard), Alba and Raúl (long-form); es-US Penélope and Miguel (standard). eu-west-1
(where the QA stack runs) has neural and standard but **no generative voices**: speech is made in us-east-1 (`POLLY_REGION`). In London, Canada and Zurich the generative engine has only
Lupe and Carlos for Spanish. Every other language in the catalogue (counts per variant, generative): French fr-FR 5, fr-CA 2, fr-BE 1; German de-DE 4, de-AT 1, de-CH 1; Italian it-IT 3;
Portuguese pt-BR 3 (no European voice); Dutch nl-NL 1 and nl-BE 1, women only; Polish 2, women only; Finnish 1; Korean 2.

Measured on QA on 2026-11-30 (Sergio, generative, one sentence, Polly directly): `<prosody rate>` is taken in steps: 70% and 85% gave the same slower speech (29% longer), 90% gave exactly
the plain speech, 115% gave 21% shorter, 150% 29% shorter. Volume works (-6 dB halves the level). So the two shared-voice rates are 85% and 115%.

## 4. Where each road is covered

Narrator only: `cast_voices` (one variant by construction) and the guard. Conversation with several speakers (brief cast), cartoon cast and board (`art_direction.enforce`),
presenter (`presenter_policy.enforce`), polyglot (`plan_langs.recast`: one variant per language of the video), whiteboard (narrator), edits (`edits.apply_ops`: guard and
`set_voice` rule). Long-video summaries: no speech is made in `lv/` or `lvd/` (they only transcribe; grep for Polly, `synth` and `VoiceId` finds nothing there), so a narrated summary is a normal engine plan and
goes through the same plan step and guard. Not exercised separately.

## 5. Replay of the owner's stored plans through the new code (numbers only)

* 253d7587: 3 speakers, 50 spoken lines. Stored: es-ES, es-ES, es-US. New casting from scratch: 3 voices, all es-US, 3 distinct. The guard run on the stored plan (new-video path) would repair
  2 speakers and 34 lines (Lucia to Lupe, Sergio to Pedro; the owl keeps Carlos). On the edit path (language only) it repairs 0: an edit keeps the old voices.
* b4d1bda6: same cast, 10 lines: new casting 3 distinct es-US voices; the guard would repair 2 speakers and 7 lines.
* 1180ae74 (two speakers, es-ES) and 0819fe76 (narrator, es-ES): 0 repairs, nothing changes.
* No stored line of the four videos would have been repaired for its LANGUAGE (there was none of another language).

## 6. The real check, and what is not verified

* Not verified: which line the owner heard as English, and why. The stored data shows Spanish voices on every line. Two candidates remain (another variant in the cast; English words in a
  sentence read by the generative engine). The check that settles the second one is cheap and was not run because of the "no paid speech-to-text" rule: Amazon Transcribe with language
  identification on the stored audio of 1180ae74 lines 0, 21 and 33 (about 20 seconds of audio, under USD 0.01).
* Not verified end to end: the fix has not been deployed (rule: the lead merges and deploys), so no video was made with it on QA. A video made on QA now would use the old code and prove
  nothing about the fix. After deploy: one 45-second Spanish conversation with three speakers and English names, and read `plan.voices` (one variant), `plan.voice_guard` (absent) and the
  `media.voice` of every beat.
* Checked live without a video (Polly directly, invented lines, generative engine, us-east-1): the new cast of the owner's shape (a woman and two men for a viewer in Spain) is
  Lupe, Carlos and Pedro, all es-US; each line was made with its voice (durations 3.96, 3.50, 3.50 s; median pitch 216, 118, 111 Hz: three different voices); and the `rate` behaviour above.
* Not verified by ear: whether es-US voices sound right for a viewer in Spain, and whether 85% and 115% sound like two characters.
* The 4 stale tests of `test_polly_lively.py` that failed on main before this work (they still expected Lupe for a viewer in the UK or France, the default changed on 29 Nov) were corrected.
  `test_polyglot_path.py::test_a_wrong_language_line_is_rewritten_once_and_voices_stay_right` fails on main before and after this work (not touched).

## 7. Other languages at the same risk (not changed here)

* French (fr-FR 5, fr-CA 2, fr-BE 1), German (de-DE 4, de-AT 1, de-CH 1): a cast bigger than the viewer's variant takes a voice from another variant. Same fix, one line: add the language to
  `VARIANT_LOCKED`. Not done: the accents are closer than the Spanish ones and the owner's decisions on Belgian French and Dutch (2026-11-28) say to mix.
* Dutch, Polish: no man's voice at all, so a male character is read by a woman's voice (always a note, never another language). Finnish: one voice for everybody (rates now tell speakers apart).
* English: variants mix on purpose (hand-picked cast).
