# One language, one variant, every line (R297, 30 Nov 2026)

Owner report: a Spanish video with several speakers had two places where "an English speaker was trying to speak Spanish". This note says what the stored
videos show (by ids, no text), what was measured with language identification (section 1b), the fixes now in code (sections 2 and 2b), the voices relied on, and what is NOT proven.

Update of the same day (second round, approved spend): the cause of the reading in English is now MEASURED (section 1b): a well-known English name inside a Spanish line makes the
generative voice read the whole line in English, and the fix is to give the voice the name written the way a Spanish speaker says it. The "one variant per video" rule of the first
round stays in the code but is OFF by default (owner decision: who gets which voice does not change); the guard against a voice of another language is always on.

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

So the stored data does not show a casting error of the kind "a Spanish line was given an English voice". The two things it shows are another variant in the same video (Carlos,
es-US, third speaker of the cartoon conversations: an accent change, not English) and English names inside Spanish lines. The measurement of section 1b shows which one produced a
reading in English: line 33 of 1180ae74, a famous English name read by Sergio, whole line in English. The mixed variant is NOT the cause of an English reading (and, by the owner's
decision, is left as it was).

One real hole was also found and closed: `PollyTTS` sends `VoiceId = voice or "Ruth"`, so a plan that reached the speech step with an empty voice would have been read by an
English voice. No stored plan did (the beats' `media.voice` are all set), but nothing prevented it.

## 1b. Language identification of the audio (second round; Amazon Transcribe, language options es-ES, es-US, en-US, en-GB, one job per clip, jobs and copies deleted)

Stored audio of 1180ae74 (the three lines with the English name, and three control lines of the same two speakers without a foreign word):

| line | speaker | foreign name | identified | score |
|---|---|---|---|---|
| 0 | lucia (Lucia) | yes | Spanish (es-US) | 0.994 |
| 21 | pablo (Sergio) | yes | Spanish | 0.993 |
| **33** | pablo (Sergio) | yes | **English (en-US)** | **0.965** |
| 4, 11, 19 (controls) | lucia, pablo, pablo | no | Spanish | 0.78, 0.99, 0.99 |
| 253d7587 lines 23 and 45 (the two other pitch outliers of Sergio) | david (Sergio) | no | Spanish | 0.99, 0.96 |

So **one** of the three lines (33) was read in English as a whole; the other two were not. The owner heard two occasions: the second one is not identified by this check (a name read
with an English accent inside a Spanish line is still "Spanish" to the identifier, and the owner may have heard exactly that on line 0 or 21).
Line 33 made again today with the product's own call (same engine, region, plain text, mp3 24 kHz) is English again (0.973), and Sergio gives byte-identical audio for the same
text twice (his voice family is deterministic): the drift is a property of that text, not luck.

How often invented Spanish lines drift (same call, same shape: a sentence of 45 to 110 characters with a two-word English name at the start, in the middle and at the end):

| set (invented lines) | clips | read in English |
|---|---|---|
| unusual names (e.g. Silver Lantern, Cedar Hill), Lucia and Sergio, 4 lines per position plus 4 controls each | 32 | 0 |
| names of common English words (Christmas Market, Night Lights ...), Lucia and Sergio | 24 | 0 |
| "Wonderland" and storybook names, Sergio (3 positions) and Lucia (middle) | 32 | 0 |
| famous English phrases (Merry Christmas, Silent Night, Big Ben ...), Sergio | 16 | 0 |
| famous London places in the owner's sentence shape (Hyde Park, Covent Garden ...), Sergio | 8 | **1** (Notting Hill, 0.98) |
| all invented | 112 (Lucia 36, Sergio 76) | **1** |

So the drift is **rare and specific**: it needs a very well-known English place or event name; one in 8 of the famous London names, none of 104 other invented lines, and the owner's
line. Lucia never drifted in 36 clips (Sergio only, in 3 of 3 observed drifts: the stored line, its re-make, the Notting Hill line).

What fixes it, measured the same way on the two drifting lines (the stored line 33 and the invented Notting Hill line):

| way of giving the line to the voice | still English |
|---|---|
| plain text (today) | 2 of 2 |
| `<speak>` only (SSML, nothing else) | 2 of 2, same score to four digits as plain text |
| whole line in `<speak><lang xml:lang="es-ES">...</lang></speak>` (allowed on generative: full sentence) | 2 of 2, same score: the audio is the same as plain text |
| request parameter `LanguageCode` = es-ES (Polly takes it for any voice; only a bilingual voice acts on it) | 2 of 2, same score |
| `<sub alias="Nóting Jil">Notting Hill</sub>` (full availability on generative) | 0 of 1 (Spanish, 0.95) |
| **the name written the way a Spanish speaker says it, as plain text ("Nóting Jil")** | **0 of 2** (Spanish, 0.88 and 0.93) |

The documented ways of pinning the language (`<lang>`, `LanguageCode`) change nothing for a Spanish line on a generative Spanish voice; only a name the voice cannot read in English works.
The same respelling on Lucia's line keeps it Spanish (0.92). Lines 0 and 21 with `<lang>` or `LanguageCode`: identical audio and score to plain text.

## 2. The rule of the first round: one variant per video (now behind a knob, OFF by default)

(Owner decision of 30 Nov, after the first round: **who gets which voice does not change by default.** A cast of three for a viewer in Spain is still two es-ES voices and one borrowed
es-US voice, because three distinct voices beat one voice at two speeds, and the owner did not complain about that. The variant rule below runs only with the knob
`speech_variant_lock` (common/plans.py, default false, no new resource; the launcher writes `variant_lock: true` into the request when it is on, the plan step reads it; the
environment variable VOICE_VARIANT_LOCK=1 is the same switch for scripts). The guard against a voice of another LANGUAGE, the empty-voice fix and the pronunciation fix of section 2b are not behind it.)

A video has ONE spoken language, resolved once (the request's choice, or the language of the person's words when it is "auto": `v3/director.py`, one small call, once), and,
for Spanish, ONE variant. Every line of every speaker is spoken by a Polly voice of that language and that variant. In code (the variant, the reuse with rates and the `set_voice` rule exist only with
the knob on; the guard and the language-safe `beat_voice` are always on):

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

## 2b. The fix that is on for every video: foreign names are written the way the video's language says them (`engine/pronounce.py`)

* `pronounce.settle(plan, ask)` runs in the plan step, after the cast and before the speech, once per video: the capitalised phrases of all the lines (free, deterministic) go to ONE
  small-model call (about USD 0.0004 measured with the product's model) that answers, for each, either "" (it is already the video's language, or a first name or a place the language reads
  naturally) or how a native speaker writes it ("Notting Hill" -> "Nóting Jil", "Hyde Park" -> "Jaid Park", "Silver Lantern" -> "Sílber Lántern"; Sam, Milán, Lemán -> ""). The answer is
  checked (letters only, same number of words, not the same, not longer than twice) and stored in `plan.say`. No answer or a bad answer changes nothing.
* The narration, the captions, the word timings and the translation are never changed: only the text handed to the voice (`pronounce.spoken`). The cost of the speech is counted on the text sent.
* Every language: the model is told the video's language; the same code works for English videos with a Spanish name and so on.
* Counted: log `PRONUNCIATION_RESPELLED phrases=.. lines=..`, metric `PronunciationRespelled` (namespace `videomk/Voice`), `plan.say` is the record. Off: PRONUNCIATION_SAY=0.
* **Audio keys.** `tts_hash` uses the text handed to the voice only when `plan.say` has a phrase that occurs in the line. A video made before this change has no `say`: every audio key
  is the same as before, nothing is re-voiced, and an edit keeps the audio of every line it does not change (tested). An edit of a line of an OLD video makes new audio for that line
  only, spoken as before (no `say`). An edit of a line of a NEW video respells the names that are in `plan.say` (known names), deterministically; a NEW foreign name typed in an edit is not
  respelled (the edit functions have no model and no new permission can be added): it is spoken as plain text, as today.
* Not a drift detector: the engine cannot hear its own audio; the fix removes the cause (the name) rather than detecting the result. A famous English name the model does not flag, or a
  respelling the voice still reads in English, would not be caught.

### Foreign words inside a line (first round text; superseded by 2b for what is written, the `<lang>` reasoning still holds)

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

* Default (knob off): every cast of the four videos is left exactly as it is (0 repairs, no `say` change to voices); a cast of three for Spain is still Lucia, Sergio and Carlos.
* Pronunciation: 1180ae74 has 3 lines with the English name (0, 21, 33): with `say` they are the three lines whose audio would differ; the other 40 lines keep their audio keys.
* Knob on (variant lock): 253d7587: stored es-ES, es-ES, es-US; new casting 3 distinct es-US voices; the guard on the stored plan would repair 2 speakers and 34 lines (Lucia to Lupe,
  Sergio to Pedro). b4d1bda6: 2 speakers and 7 lines. 1180ae74 and 0819fe76: 0. On the edit path (language only) every plan repairs 0.
* No stored line of the four videos would be repaired for its LANGUAGE (there was none of another language).

## 6. What is not verified

* The second occasion the owner heard (the identifier flags one line, 33, of three). A name read with an English accent inside a Spanish line is not detectable by language identification.
* End to end: nothing is deployed (the lead merges and deploys); the fix was measured with the product's own Polly call and the product's model for the respelling, not through the stack.
  After deploy: one real Spanish video on QA with an English name; read `plan.say` and the audio of those lines.
* By ear: the A/B files (scratchpad `r297_ab/`, `lines.txt`) are for the owner. Whether "Nóting Jil" sounds natural to a Spanish listener, and whether Lucia is changed by a respelled name.
* The identifier is a proxy: it says which LANGUAGE a clip is, with es-ES and es-US options both labelled Spanish; scores of 0.6 to 0.7 happen for correct Spanish lines too.
* Famous names the model does not flag, or a respelling the voice still reads in English, are not caught; the model's respelling quality was seen on six phrases only.
* A new foreign name typed in an EDIT is not respelled (no model in the edit functions).
* Whether the drift also exists in other languages and voices: not measured (Spanish, Sergio and Lucia only; the same call and respelling are applied for every language).
* The 4 stale tests of `test_polly_lively.py` that failed on main before this work: `DEFAULTS` held ("es","GB") and ("es","FR") as Lupe/Carlos (2 parametrized cases); `test_spain_keeps_a_castilian_voice_and_everyone_else_hears_lupe`
  looped "GB", "FR", "DE" as regions that get Lupe; `test_the_characters_of_one_video_share_the_viewers_accent` looped "GB". Since the owner's change of 29 Nov (commit 3d8653b1: Spain Spanish, Sergio and Lucia, for a viewer in
  Europe) those regions get Sergio and Lucia; the tests were never updated. Only those regions and rows were corrected; the rest of the files is as on main.
  `test_polyglot_path.py::test_a_wrong_language_line_is_rewritten_once_and_voices_stay_right` fails on main before and after this work (not touched).

## 6b. Spend of the second round (estimates: Transcribe USD 0.024 a minute with a 15 second minimum per job, Polly generative USD 30 per million characters, the model call at the product's price)

Transcribe 142 jobs, about USD 0.85; Polly about 12,000 characters in the second round, about USD 0.33 (about USD 0.054 in the first); one model call USD 0.0007. About USD 1.25 in all for the two rounds. Jobs
and the S3 copies were deleted (checked: no `r297-` job and nothing under `tmp-r297-langid/` left).

## 7. Other languages at the same risk (not changed here)

* The pronunciation fix is on for every language. French (fr-FR 5, fr-CA 2, fr-BE 1) and German (de-DE 4, de-AT 1, de-CH 1) could take a voice from another variant (knob and `VARIANT_LOCKED`: add the language
  if wanted; the owner's decisions of 2026-11-28 on Belgian French and Dutch say to mix).
* Dutch, Polish: no man's voice at all, so a male character is read by a woman's voice (always a note, never another language). Finnish: one voice for everybody.
* English: variants mix on purpose (hand-picked cast).
