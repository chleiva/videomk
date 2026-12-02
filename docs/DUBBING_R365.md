# R365 (R326 slice 2 + R363 gap): dubbing, a second-language voice for the person's own recording

Backend only: typed request field `dub`, quote line, engine pieces, a plain account of what is still unproven. Cost of building and testing: USD 0 (no AWS, no model, no Polly). The live check is listed in section 6.

## 1. What existed before (end to end) and what was missing

| Piece | Before this slice |
|---|---|
| Typed `edit.dub` (`common/edit_intent.py`) | Existed: `{"language": xx}`, cleaned; `wants_recording` treated a dub as "keep my recording". |
| How it was filled | Only by the request check's reading of the words (`intake._EDIT_SHAPE`). The phones and web send `edit.dub.language` inside an `edit` object; the launcher drops `edit` from the body ("never from the body"), so a Create-screen dub did nothing. |
| What the route did with it | `resolve`: subtitles in the dub language and the note `dub_later` ("A second voice is not available yet; subtitles were added"). No voice. |
| Edit director | Emitted an EDL op `dub` ("the original stays, ducked") that nothing rendered. |
| Translation | Subtitles only: `recording_plan.translate_cues`, ONE typed call, checked in code (Sonnet, `REC_TRANSLATE` role). Reading-length bounds, not speaking-length. |
| Polly | `engine/tts.PollyTTS` (generative, 24 kHz MP3, `us-east-1`), voices `engine/voices.default_voice(language)`. Used by the beat step only; the recording-led audio step had no speech and no Polly right. |
| Mix / ducking | `recording_render.make_audio` (original cut, levelled) and `mix_music` (a bed ducked by a sidechain keyed on the voice). Nothing put a second voice over the original. |
| Timing | Nothing: no stretch, trim or skip policy for a translated voice. |
| Pricing | No line. `dub` in the route changed nothing in the price. |
| Capabilities | Nothing. |

Missing, and built here: the typed field, the pricing line and refund, the translate-for-speech call, the timing fit, the voice interface, the voice track, the mix over the original, the plan layer, the audio-step wiring, the IAM and environment for the audio function.

## 2. Request field `dub` (phone and web contract)

| Field | Allowed | Default |
|---|---|---|
| `dub` | `off`, or a language code of the stage's video languages (`capabilities.dub.languages[].id`; QA: `en`, `es`) | `off` (send nothing) |

* Top-level, on Create (`POST .../videos`), the quote body, and the review (`videos/brief`): in `options` and in `credits_for`. Never inside `edit` (the launcher still drops `edit`).
* `off` / null / absent: no choice; nothing stored, nothing fingerprinted, exactly today's request. Any other value: HTTP 400 `'dub' must be one of: off, en, es`.
* Precedence: the person's `dub` wins over the request check's inferred `edit.dub` (its language replaces it). A dub keeps the person's recording as the video (`spine: recording`), like a split layout.
* Only with a recording attached (a video in the request, `declared` videos counted in the quote). Otherwise it is ignored with ONE plain line and never charged: Create answers 202 with `note` (key `fields_no_recording`, now "The cut-out, the side-by-side layout and the second voice need your own video, so they were not used." / ES); the quote answers 200 with `edit_note` and `edit_fields_ignored: "fields_no_recording"`.
* Stage knob `dub_enabled` (default OFF until the live check): while off, a requested dub keeps today's behaviour (subtitles in that language, note `dub_later`), is NOT charged and `capabilities.dub.available` is false. Apps should show the control only when `available` is true (or show it with the note; the server is safe either way).
* Review fingerprint / price token: when a dub shaped the route, the price inputs carry `edit_dub` (credits) and `edit_fields` (`dub=es`), so a changed language, with the same price, gives another token and the review is asked again (R340). No dub: today's fingerprint.
* The field is never sent to the engine and never stored in the request; the video row keeps `edit_dub_language` and `edit_dub` (ledger credits of the line, for the refund) and the route state `edit_route.dub`.

Quote answer: `edit_dub` `{credits, language, per_minute_reference, refund_if_unavailable: true, experimental}`, and the line `edit_dub` in `credits_lines` (label EN "Second voice in another language (returned if it cannot be made)", ES likewise).

Capabilities (EN and ES titles, follow the request language):

```json
"dub": {"param": "dub", "default": "off", "title": "Second voice", "note": "Needs your own video; costs extra credits",
        "needs_recording": true, "available": false, "experimental": true,
        "languages": [{"id": "en", "title": "English", "title_es": "inglés", "label": "English"},
                      {"id": "es", "title": "Spanish", "title_es": "español", "label": "Spanish"}]}
```

`experimental` follows the knob `dub_experimental` (default true): show the Experimental label. `label` is in the request language. `languages` are the stage's video languages (`VIDEO_LANGUAGES`).

## 3. How the dub is made

1. Plan step (`recording_plan.build_many(dub=...)`): the spoken-language cues are joined into sentence units (`segments_from_cues`), then ONE typed call (`recording_dub.translate_segments`, own prompt `TRANSLATE_SYSTEM`, 770 characters, no planner or writer rule) translates every unit, each with a `max_chars` budget that follows the time the original sentence has (its own time plus the silence before the next unit, at the language's natural characters a second, x1.1). Checked in code, nothing repaired: count, order, empty, unchanged (80 % identical), the word screen. A line over its budget is kept (the fit deals with it); a second call would be paid. The result is `layers.dub = {language, from, keep_original, segments[{n,t0,t1,text,src_text}]}`. The subtitles are the translation too (already so for a dub language: `resolve` takes `lang = dub language`), by their own existing call: two typed calls in all, never more. Any rejection: no layer, the person's own voice, the line is returned and the note `dub_not_made` is added only when the wallet really gave the credits back.
2. Audio step (`audio_handler._make_dub`): Polly voices each unit (`Speaker.synth(text, voice)`; production `tts.PollyTTS`, voice `voices.default_voice(language)`; sequential: no fan-out of paid calls; each line levelled to the engine's speech level); `recording_dub.fit` decides the timing; `write_track` places the voiced units on one mono track (ffmpeg `atempo`, `atrim`, fade, `adelay`, `amix`); `recording_render.make_audio(dub=...)` mixes it over the levelled original and levels the whole once more (the music bed, if any, goes under both). The finished track is cached in the video's audio folder (`dub_track.wav/json`, keyed on the text) so an edit's re-render never pays Polly twice.
3. Timing policy (`fit`, pure, tested): for each unit, room = its own time plus the free silence up to the next unit less 0.12 s.
   * `place`: fits, natural speed (never slowed down).
   * `stretch`: needs a faster tempo, at most 1.25 (pitch kept).
   * `trim`: still over by at most 0.4 s at 1.25: the tail is cut with a 0.12 s fade.
   * `skip`: over by more: that sentence is not dubbed, the original voice stays there at full level (never a half-spoken sentence).
   * The dub is NOT made when fewer than 60 % of the speech seconds are dubbed (`too_little`), or when no line could be voiced (`voice_failed`): the person's own voice stays and the line is returned.
4. Mix: the original is kept by default (`keep_original`): ducked by a sidechain keyed on the new voice (about 15.7 dB lower under it on the invented clip, ratio 8, threshold 0.01, attack 8 ms, release 250 ms), full level in the pauses and in skipped lines. `keep_original: false` (not exposed to clients yet) mutes the original under the new voice with a gate on the spans (at least 15 dB, limited by the probe).
5. Subtitles in the target language: yes, as above (the captions layer is the translation of the spoken words, cue by cue; it is the reading text, the voice text is the speaking text, so the two can differ slightly).
6. Safety: the translated text passes the same word screen as subtitles (`safety.screen`), and the person's own original is untouched.

Left out on purpose: voice cloning (Polly only, owner rule), lip sync, several speakers (one Polly voice for the whole video), `keep_original: false` as a client choice.

## 4. Pricing (owner rule R358): its own credit line, per started minute of the video

Cost per minute of dubbed video, from the code's own model (`engine/recording_dub.cost_per_minute_usd`, asserted in a test):

| Part | Arithmetic | USD / min |
|---|---|---|
| Polly generative (the engine the plan records: `POLLY_ENGINE` default `generative`) | 1,000 characters x USD 30 per million | 0.0300 |
| Translation (Sonnet, role `REC_TRANSLATE`, thinking off) | 750 tokens in x 2 + 500 out x 10, per million | 0.0065 |
| Mix CPU and waiting for Polly (audio function, 10 GB, about 12 GB-s a minute at 0.0000167 = 0.0002, plus about 0.0004 of waiting) | rounded up | 0.0010 |
| Total | | **0.0375** |

Assumptions to check on the live run: 1,000 dubbed characters a minute of talk (English about 825, Spanish about 1,000; a fast talker 1,100); translation tokens from the typed JSON (about 300 tokens of text, 12 lines of frame, the prompt's share); Polly neural would be 0.016 (the code defaults to generative). No transcription (the recording is understood already), no render (the picture is not touched).

Credits: one credit covers about USD 0.15 of cost (R358). With the allowance for a class with no measured rows (x1.3): 0.0375 x 1.3 / 0.15 = 0.325 credit a minute. The knob is in reference units (x10, like `cutout_credits_per_minute`: 10 = 1 credit-minute): **`dub_credits_per_minute` = 4.0** (0.4 credit, covers USD 0.06). Charged per STARTED minute of the video's length (`route.length_s`, the recording's own length or the cut's), as ledger credits scaled with the ledger like the other knobs: 64 s = 2 started minutes = 8 reference units; at scale 10 that is 8 ledger credits (0.8 credit). Own line `edit_dub`, refunded (claim, wallet, marker `edit_dub_refunded`, `common/edit_refund.dub`) when the voice cannot be made: at plan time (no speech, same language, translation rejected) and at audio time (Polly failed, too little dubbed: the audio step calls the launcher's `dub_refund` op). Knob 0 = free. The partial-return record is shared with the extra-scenes and cut-out returns (`parts_returned_n`): only one of those partial returns can happen on a video, as for the cut-out.

NO other charge changes. Pinned in `tests/test_dubbing_r365.py`: 30 s plain 10, 3 min 30, 5 min 54, 1 min from a 64 s recording 13, 4K 1 min 60; with split and cut-out chosen as well, only the dub line is added.

Actual spend must be recorded on the live run in `cost_usd` (translation: `c_script`; Polly characters are added by Finalize to `c_speech` from `render.audio.dub_chars`) so the knob can be re-sized with real rows (R358: when n >= 5, `ceil(P90 / 0.15)`).

## 5. What was built (files)

`common/edit_fields.py` (parse, overlay, applied, capability), `common/edit_intent.py` (route `dub`, state, note `dub_not_made`), `common/plans.py` (knobs `dub_enabled`, `dub_credits_per_minute`, `dub_experimental`), `quote_api.py` (`with_dub`, `add_dub`, `route_dub`, quote answer), `sf_launcher.py` (row fields, charge, pops), `common/edit_refund.py` + `common/edit_pricing.py` (`dub_refund`), `common/i18n.py` + `pricing_labels.py` (EN/ES), `engine/recording_dub.py` (new), `engine/recording_plan.py` (layer, validation), `engine/recording_render.py` (timeline carries it, `make_audio(dub=...)`), `engine/handlers/plan_handler.py` (refund at plan time), `engine/handlers/audio_handler.py` (voice, cache, refund), `engine/handlers/finalize_handler.py` (Polly cost), `engine_v2.py` (audio function: `polly:SynthesizeSpeech`, `EDIT_PRICING_FN` + invoke, `user_id` in its input). No planner or writer prompt rule was added; the request check's prompt is unchanged (prompt-size guards untouched).

## 6. Tests and what needs a live check

Deterministic (all USD 0): `tests/test_dubbing_r365.py` (field, precedence, pricing, quote, Create, capabilities, segments, translate fixture and rejections, fit, plan layer), `tests/test_dubbing_sound_r365.py` (needs numpy and ffmpeg: voice interface with a tone fake, the track, the mix with the duck proven on an invented 12 s clip, `make_audio`, the audio handler and its refund), `tests/test_dubbing_cdk_r365.py` (IAM and environment, no new resource).

Needs a live check (the lead runs ONE tiny one; expected cost about USD 0.01 for a 15 s recording: translation about USD 0.002 and Polly about USD 0.008 for about 250 characters, plus the render of a 15 s video, which is the usual one): (a) the real translation call on the recording (budget respected? how many lines are over budget?); (b) the real Polly voice (`Lupe`/`Ruth`, generative, 24 kHz) through `PollyTTS.synth` and the `_decode` path; (c) listening to the duck and the stretch (tempo up to 1.25) on real speech; (d) the audio function's new Polly and invoke rights on a deployed stack; (e) set `dub_enabled` true on QA only for that check (SSM plans parameter), then leave it off until the owner is happy; (f) read `c_script`, `c_speech` and the render cost of the row and compare with section 4.

Pre-existing, not from this change: `tests/test_recording_render_cdk_r314.py::test_every_function_that_reads_the_ready_formats_has_them` fails on main (`quote_api.py` reads `format_options.ready_aspects`, added by R346, and the test's owner map does not list it).
