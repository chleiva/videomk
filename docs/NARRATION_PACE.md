# Voice and music in words, Pace, No narration (AI flow slice 8)

4 Dec 2026. On main, NOT deployed, both new knobs OFF (`pace_on`, `narration_off_on`). Owner decisions 4 and 5 of `docs/AI_FLOW_REDESIGN.md` A7. Tracker R495.
Spend: USD 0.0034 (20 real small-model calls to record the model path's answers). No video, no render, no speech.

## 1. What changes for the creator

| Wish | In words (EN / ES examples) | In the form | What the video gets |
|---|---|---|---|
| A voice's gender | "a female voice", "narrated by a man", "voz de mujer", "narradora" | Voice list (unchanged) | The narrator is cast from the catalogue (`engine/voices.resolve`) |
| An accent | "a British accent", "an Australian narrator", "acento mexicano", "voz española" | Voice list | Only accents that ARE a locale of a Polly generative voice (16: en-GB/US/AU/IE/NZ/ZA/IN/SG, es-MX/ES/US, fr-CA/BE, de-AT/CH, pt-BR). An accent of another language than the video's (a Mexican accent for an English video) gives the closest voice of the video's language, and the record says so |
| How a voice sounds | "a deep voice", "a warm voice", "voz grave" | - | **Not possible**: the catalogue has no such attribute. Recorded as `voice_timbre`, line "Choosing a voice by how it sounds is not possible yet" |
| Music mood / energy | "calm music", "something upbeat for the music", "epic music", "high-energy music", "música tranquila", "música épica" | Mood row (unchanged) | The library narrowed to that mood (the six moods derived from the library's own tags); Music Off wins |
| Pace | "speak slowly", "fast-paced", "at a slow pace", "habla despacio", "a un ritmo rápido" | **Pace** row under Voice: Slower / Normal / Faster | The speech is ~15 % slower or faster (knob `pace_on`) |
| No narration | "no voiceover", "skip the narration", "just music and text", "sin narración", "sin voz en off" | **No narration**, the last item of the Voice list | Music and pictures; the captions carry the words (knob `narration_off_on`) |

Precedence (one function, `common/creative_brief.resolve`): a form choice that is not the default > sure words > the default. Low confidence never enforces (a negation
"not a female voice", a topic "The female voice in opera", "Why calm music helps you study" are recorded "not sure" and change nothing). Every word wish carries its quote.

Understood lines before Create (EN/ES): "A woman's voice, British accent", "Faster narration", "Upbeat music", "No narration", "Captions stay on: they carry the words",
"Changing the pace is not possible yet" (knob off), "Choosing a voice by how it sounds is not possible yet". Delivery record on the video: `voice` (applied / adapted
`voice_closest`), `pace` (applied / `pace_not_applied`), `music_mood` (the track it got / `music_mood_unavailable`), `narration` (`narration_kept`), `captions`
(`captions_needed_no_narration`, `captions_forced_no_narration`), `voice_timbre` (`voice_timbre_unknown`).

## 2. Request fields and capabilities

| Field | Values | Notes |
|---|---|---|
| `voice` | `auto`, a voice id (R476), **`none`** | `none` = no narration. Accepted always; applied only with `narration_off_on` (else "not possible yet") |
| `pace` | `slower`, `normal`, `faster` | `normal`/absent store nothing. Applied only with `pace_on` |

`capabilities.voice` gains (each only while its knob is on; absent = the app shows what it showed before):
`"no_narration": {"id": "none", "label": "No narration", "note": "Music, pictures and captions"}` and
`"pace": {"param": "pace", "default": "normal", "title": "Pace", "options": [{"id": "slower", "label": "Slower"}, {"id": "normal", ...}, {"id": "faster", ...}]}`.
Labels follow `X-Locale` (EN, ES).

Words reach the same typed fields through `creative_brief.apply`: `voice: "none"`, `pace`, `music_mood`, and `voice_wish: {gender, locale}` (the words' voice; a form voice
beats it), plus `sound_words` (which of them came from words, for the record).

## 3. Pace: is it truly correct? Yes, with a time-stretch, not Polly's rate

**Why Polly's rate knob was off and stays unused.** The generative engine accepts `<prosody rate>` only in steps: measured 30 Nov 2026 (`engine/voices.REUSE_RATES`):
85 % and 70 % give the same +29 % longer speech, 90 % does nothing, 115 % gives 21 % shorter. A band of +-15 % is not reachable with it, and nothing downstream (length
estimate, word budget, hash) knew about a rate, so it was only used to tell apart two characters sharing a voice.

**What is built.** The plain speech is synthesised as before, then time-stretched (`engine/audio.change_tempo`, ffmpeg `atempo`, pitch kept; tempo 1/1.15 for Slower,
1.15 for Faster; anything outside 0.8-1.25 is refused) in the beat step (`beat_handler.apply_pace`), BEFORE anything is measured. So:

- **duration**: the stored WAV and its `duration` are the stretched audio's;
- **word timing / captions / reveals**: `align.align_words` runs on the stretched samples; the timeline's caption words are those measured times;
- **pauses and length fit**: `length.tighten` (timeline) and the overrun cut (`speechcut`, timeline handler) read the stored, stretched audio and its words;
- **length estimate before speech**: `length.estimate_speech` divides by the tempo and `plan.words_per_s` multiplies by it (the writer's word budget), set once per plan
  step (`length.set_run`) and stored in the plan (`plan.pace_choice {pace, tempo}`) for every edit;
- **cache**: `plan.tts_hash` includes the tempo (another sound, another file); every other plan hashes as before;
- **first-video gate**: its pre-render length check uses the same estimate; its post-render checks use the timeline's measured words;
- a failed stretch keeps the plain speech (logged `PACE_NOT_APPLIED`), never a lost video; the measured audio still decides the timeline.

**Proof** (`backend/tests/test_narration_pace.py`, recorded Polly speech with exact speech marks, `tests/fixtures/speech`, 4 voices x 3 tempos = 12 cases): the measured
length is the factor within 2 %; the word times measured on the stretched audio are within 0.15 s mean / 0.55 s max of the true marks scaled by the same factor, never more
than 1.6x the plain audio's own alignment error; the timeline's caption times equal lead + the measured times exactly; a whole phrase's span scales by 1.15 / 1/1.15 within
0.06. Not proven here (no paid call allowed): how a stretched GENERATIVE voice sounds to a listener at 1.15. `atempo` is a standard WSOLA stretch and the band is narrow,
but the lead should listen to the first QA video with each pace before `pace_on` goes on in production.

## 4. No narration

- Plan step (`_sound_run`): `plan.narration = "none"`, captions forced on (`captions_forced` when the creator also switched them off; the brief says so before Create);
  the pronounce small call is skipped; the row carries `narration: "none"`.
- Beat step: no synthesis, no cost; `duration` = `length.reading_seconds`: the time the default voice would take to say the words (so script, length fit and price are
  those of a narrated video of the same length), never less than characters / 17 (the caption reading speed of `engine/recording_plan.READ_CPS`). `voiceless: true`.
- Timeline: the scene is marked `voiceless`, its words are spread proportionally over its time (the existing estimate) and shown as captions; the timeline carries
  `narration: "none"` (written only then: every other timeline and chunk hash is byte-identical). The audio step accepts voiceless scenes without audio keys.
- First-video gate (small additive lines, coordinated with R492/R494): no narration AND no music: the quiet is the video, no silence failure; with music the bed's dropouts
  still fail; no `narration_start` check.
- Music mood is honoured as usual. Open: the music bed is mixed at the narrated level (it is never ducked here, since there is no speech); a louder bed for no-narration
  videos is a listening decision.

**Cost (R358).** Same credits per started minute (owner decision 5). A no-narration video spends no Polly speech (`c_speech`; generative, USD 30 per million characters,
about USD 0.027 a minute) and no pronounce call; the render is the same. So it costs LESS. `scripts/margin_report.py` has the line `NO NARRATION`: P90 per started minute of
no-narration videos against narrated ones, guard ratio <= 1.0 ("OVER: revisit the same price" above), and prints the narrated videos' speech P90 per minute (what a
no-narration video does not spend). No row carries it yet (knob off). Pace adds a local ffmpeg stretch of a few ms a beat: no line of its own.

## 5. Model path

`common/brief_reading.py` now also returns `voice` accents (as locales), `voice_timbre`, `music_mood`; a `voice` slow/fast wish becomes the `pace` field. Prompt 5,791
characters (guard 6,000). Recorded answers: `tests/fixtures/creative_brief/voice_music_recorded.json` (20 rows of `voice_music_corpus.json`, EN/ES, made once by
`scripts/brief_reading_eval.py --corpus voice_music_corpus.json --out .../voice_music_recorded.json`; USD 0.00336, 20 of 20 right), replayed strictly by the tests.
Keyword rules: 68 of 68 corpus rows right.

## 6. Switching on (lead, after a deploy of main)

`plans_admin.py config set narration_off_on true`, `plans_admin.py config set pace_on true` (QA first). Off again with `false`, no deploy. Verify on QA (at most 1-2 videos):
(1) "How tides work. No voiceover." with `creative_brief_on`: `plan.narration == "none"`, captions on, `c_speech` 0, the timeline has `narration: none`;
(2) "How tides work, speak slowly" (or Pace Slower): `plan.pace_choice`, the beat media carry `tempo`, the captions sit on the words when watched; listen to the voice.

## 7. Web (built, screenshots in test-evidence `narration-pace-browser-check`)

Video settings sheet, Sound: "No narration" is the last item of the in-place Voice list (one quiet line "Music, pictures and captions", no sample button); when chosen the
row says "No narration", the line under the list says "Nothing is spoken. Captions stay on: they carry your words." and the Pace row hides. Pace: a label and the sheet's
segmented control (the same component and height as Music Auto / Off), under Voice. `voice: "none"` and `pace` are sent only when chosen; "N changed" counts Pace; Reset
clears both. Without the capability keys the sheet is exactly what it was.

## 8. iPhone and Android: change notes (no build made)

**Model**: `pace: String? = nil` next to `voice`; `voice` may be `"none"`. Parse `capabilities.voice.no_narration {id, label, note}` and `capabilities.voice.pace {param,
title, options[3]}`; absent keys: nothing new is shown.
**Request**: send `voice: "none"` only when No narration is chosen AND offered and the language has a voice list; send `pace` only when not `normal`, offered, and the voice is
not `none`. Draft restore: read `pace` from options.
**UI** (iOS v2 settings sheet `CreateV2App.swift`; Android `ui/VideoSettingsSheet.kt`): in the Voice disclosure list add a last row "No narration" with its note, no play
button; under the Voice row add "Pace" with a segmented control (iOS `Picker(.segmented)`, Android `SingleChoiceSegmentedButtonRow`) of three items, the same style as
Music Auto / Off; hide Pace while No narration is chosen; when No narration is chosen, the footnote under the list is the `none_hint` string.
**Rules to port** (web `lib/soundPicker.ts`, tests in `soundPicker.test.ts`): `liveSound` (voice `none` only with the capability and a voice list; pace back to normal
with no narration), `soundRequest`, `soundChanged` (+1 for a pace).
**Identifiers**: `voiceOption_none`, `paceRow`, `pace_slower`, `pace_normal`, `pace_faster`.
**Strings** (EN / ES): `none_hint` "Nothing is spoken. Captions stay on: they carry your words." / "Nadie habla. Los subtítulos se quedan: llevan tus palabras.";
script card `confirm_one_way` "Shorten your text, or make a video about it" / "Acorta tu texto o haz un video sobre él". Labels come from the capabilities.

## 9. Slice 7 polish (Part 0)

- The script card's line when the text is too long (one answer) said "Choose an answer to continue"; it now says "Shorten your text, or make a video about it" (EN/ES).
- The dark strip with icons behind the bottom nav in the slice 7 screenshots is the **Astro dev toolbar** (`astro-dev-toolbar`, a dev-server overlay, never in a build).
  Not a product element: both browser-check scripts now hide it.

## 10. Open points

1. Listen to a stretched voice at each pace on QA before `pace_on` in production (the timing is proven, the sound is not).
2. Music level in no-narration videos (no ducking needed; maybe louder).
3. Timbre words ("deep", "warm") are not possible: they would need listened, labelled voices (owner rule: Polly only).
4. "1 cambios" on the Spanish summary chip (an existing plural issue, not from this slice).
5. Pace is not offered where a language has no voice list (Finnish); No narration likewise lives only inside the voice list.
