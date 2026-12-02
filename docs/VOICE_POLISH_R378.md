# R378: "Polish my voice" (a free option for videos that use the person's own recording)

Owner request, 2 Dec 2026: make the presenter's own voice sound like a proper, confident presenter, free, as an option. Scope as decided: deterministic audio polish with ffmpeg filters and RNNoise (`arnndn`), no paid call, no model call, no voice conversion, no speech synthesis, Polly untouched. Cost of building and testing: USD 0 (no AWS write, no model call). Branch `r378-voice-polish`. Nothing deployed.

## What a measurement can and cannot say
It can say the room is quieter, a hum is gone, the level is even and the loudness is on target. It cannot say the voice sounds more confident: confidence is pace, pitch, breath, words and delivery, none of which this changes. The honest claim is "cleaner, even, broadcast-level sound". The owner has to listen (clips in section 6).

## 1. The request field

| Field | Type | Allowed | Default | Notes |
|---|---|---|---|---|
| `voice_polish` | string | `off`, `on` | `off` (send nothing) | Create, `videos/quote`, `videos/brief` (in `options` and `credits_for`). Send `on` only when the person chose it. |
| `voice_polish_tighten` | string | `off`, `on` | `off` | Slice 2 (section 4); web sub-switch since R388 (section 8). |

* Validated exactly like `cutout`/`layout`/`dub` (`common/edit_fields.py`, so the launcher, the quote and the brief share one check): any other value (`"ON"`, `true`, `""`, a list) is HTTP 400 `'voice_polish' must be one of: off, on`. `off`, null and absent are "no choice": nothing is stored or fingerprinted, the request is exactly today's.
* Top-level, never inside `edit`. It never reaches the engine as a field and is not kept in the stored request; the route carries it (`edit_route.polish: true`), like a dub.
* Applies only to a video that KEEPS the person's own recording (a recording-led route, R314) with its own sound. A video attached but made as a story video has no voice of the person's to polish: nothing changes, nothing is charged (the quote says `voice_polish.applied: false`). No video attached: ignored with the existing plain note `fields_no_recording` (text now also names the voice polish; EN and ES). The words alone never switch it on.
* Stage knob `voice_polish_enabled` (default **true** on QA and prod). Off: the field is accepted and ignored, `capabilities.voice_polish.available` is false.
* Default off per video: the apps send nothing unless the person turns it on.

## 2. Price (owner rule R358): free, price token bound to the choice
* No credit line, no price change (tested: 30 s, 3 min, quote and Create credits identical with and without it). Quote answer when requested: `"voice_polish": {"requested": true, "applied": true, "credits": 0}`.
* The price token binds to the choice: the price inputs carry `edit_fields: "voice_polish=on"` only when the route really polishes, so a changed choice at the same price is asked again (R340). No choice: today's fingerprint.
* Real cost per video minute (R358 rule, measured on this laptop, section 5): the chain runs in about 0.02 s per second of audio, so about 1.4 s of extra compute per video minute here. On Lambda arm64 expect 2-3x: about 3-4 s per video minute, in the audio function that already runs for every recording-led video. At the audio function's memory (check the stack, order of 1-2 GB) that is below USD 0.0001 per video minute. Nothing is billed to the person; if the owner ever wants a line, `cutout`-style knob plumbing exists, but the number is too small to matter.

## 3. The engine step (`engine/voice_polish.py`, called from `recording_render.make_audio`)
One pass over the WHOLE cut of the recording (the audio step already makes ONE track for the whole video, never per chunk), before the existing levelling:

1. rumble and mains hum out: 4-pole highpass 75 Hz (two 2-pole stages), notches at 50 and 60 Hz (Q 10)
2. noise reduction: RNNoise via `arnndn` with the bundled model `engine/assets/models/somnolent-hogwash.rnnn` (297,646 bytes, mix 0.9 so some room stays); fallback `afftdn=nr=12:nf=-45` if the file is missing or the ffmpeg cannot load it
3. warmth: +1.5 dB at 150 Hz (Q 0.8); presence: +2 dB at 3.2 kHz (Q 1)
4. compressor 2.5:1 above -26 dBFS, attack 15 ms, release 220 ms, soft knee, no make-up gain
5. de-esser (`deesser`, i 0.35)
6. then the audio step's own levelling: measure the polished cut, ONE constant linear gain to the pipeline target (`TARGET_LUFS`, true peak -1.5 dBTP); a polished voice is limited at 0.82 (-1.7 dBFS) instead of the usual 0.95 so the finished true peak honours -1.5.

* **No level jumps at chunk joins**: the sound is one track computed from the whole cut with one gain; tested with a two-entry spine (the level step across the join equals the source's own, the overall level equals the uncut video's within 0.5 dB).
* **Music and the second voice are not touched**: they are mixed AFTER the polish by the existing rules (the bed is set from the voice's level; the finished mix is levelled once more as before). Tested with a bed.
* **Deterministic**: no randomness, no clock; the same input gives the same bytes (tested by hashing two runs).
* **Fail-soft** like CUTOUT_UNAVAILABLE: any failure (a missing filter, ffmpeg error, timeout, a polished output that is silent or the wrong length) gives the UNPOLISHED audio, logs `VOICE_POLISH_UNAVAILABLE reason=...`, returns `voice_polish: "unavailable"` and `voice_polish_reason` from the audio step, and the finalize step keeps `voice_polish` and `voice_polish_reason` on the video row. No charge exists, so no refund. Tested: the failed path produces byte-identical output to the unpolished video.
* **Loudness target**: the pipeline's target is `TARGET_LUFS` (default -14, the same for every video of the stage; the proof below used -16). The brief said "about -16": the polished video lands on the stage's target so it is not quieter or louder than the rest. If the owner wants -16 for everything, set `TARGET_LUFS=-16` (an existing switch).
* Where the flag travels: request -> `edit.polish` (route) -> `edit_route.polish` -> plan layer `layers.voice_polish` -> timeline `recording.voice_polish` -> audio step. Sound only: no picture chunk reads it (tested: chunk plans are identical), so cached chunks stay valid. An edit's re-render keeps it (it lives in the plan).

### The RNNoise model: size and licence
* Size 298 KB: no Lambda size problem (the layer limit is 250 MB). `arnndn` is part of ffmpeg itself (the Lambda ffmpeg is the 7.0.2 static build named in `layers/build_layer.sh`; **not verified on that exact binary**: the local ffmpeg 7.1.1 has it. The fallback `afftdn` is in every ffmpeg and a missing `arnndn` is detected and recorded, never fatal).
* Licence: the RNNoise code is BSD-3 (Xiph). The model file is from GregorR/rnnoise-models ("somnolent-hogwash", 2018-09-01), whose README says the models are "not creative and thus not subject to copyright"; there is no LICENSE file. Its training data (info file kept next to the model): LibriVox recordings (public domain), the McGill TSP speech database, the Xiph `rnnoise_contributions` noise set (Xiph, public). **AMBER for the owner**: one dataset (TSP speech) has terms I did not read; a lawyer's call, and the polish works without the model (`afftdn` fallback, measured below) if it has to go. Remove the file and nothing else changes.

## 4. Slice 2: tighten pauses and fillers (`voice_polish_tighten`): built on the existing cut, OFF
No new machinery was needed: R326a (`docs/RECORDING_LED_SLICE4_CUT.md`) already cuts a recording by its Transcribe word timings (`trim: {mode: clean, fillers: true}`), keeps captions, the timeline and the split-layout boards in sync through the one time map, and prices it on the recording's length (a cut is never dearer). `voice_polish_tighten: "on"` only sets that typed trim on a route that already keeps the recording (a highlights cut the words asked for is left alone).
* Stage knob `voice_polish_tighten_enabled`, default **true since R388** (the per-video choice stays off). Off: nothing changes (tested); `capabilities.voice_polish.tighten.available` follows the knob.
* Differences from the brief, stated plainly: (a) the filler lists are the existing ones in `recording_cut.FILLERS` (en: um, umm, uh, uhh, uhm, er, erm, hmm, mm, mmm; es: eh, ehh, em, emm, ehm, mm, mmm, hmm, um, uh), in code and not a data file; "este" and "o sea" are NOT fillers there on purpose (words with a meaning: a bad cut costs more than a kept filler). (b) pauses: a silence of 0.9 s or more is cut inside itself and keeps 0.2 s each side (a pause becomes 0.4 s); pauses under 0.9 s are left as the person's rhythm, so the cap is 0.4 s for long pauses, not 0.6 s for all. Changing it to a different cap is one constant (`LONG_GAP_S`, `PAD_GAP_S`) with the existing cut tests as a guard.
* Not proven live: the word timings come from Transcribe in the understand step; a recording with no usable words is kept whole (note `nothing_cut`).
* Director note: a recording with a typed trim is not given to the edit director (existing rule), so tighten plus "add pictures/music" falls back to the earlier `whole_only` note.

## 5. Capabilities
```json
"voice_polish": {"param": "voice_polish", "default": "off", "title": "Polish my voice", "note": "Cleaner, even, broadcast-level sound",
  "needs_recording": true, "free": true, "available": true, "options": ["off", "on"],
  "tighten": {"param": "voice_polish_tighten", "default": "off", "title": "Tighten pauses and fillers", "note": "...", "needs_recording": true, "available": false, "options": ["off", "on"]}}
```
EN and ES titles follow the request language.

## 6. Web (done) and what Android and iOS need (not done, per the brief)
Web: a switch "Polish my voice" with one line "Cleaner, even, broadcast-level sound" (ES: "Mejorar mi voz" / "Sonido más limpio, parejo y de nivel profesional") in the current Create options sheet and in the Create v2 sheet (section "Sound"), shown only when the video includes the person's own recording with its sound kept and `capabilities.voice_polish.available` is true; sent as top-level `voice_polish: "on"` in Create, in the quote body (so the price token binds to it) and in the review options.

Android and iOS need: field `voice_polish` (send `"on"` only when chosen, top-level, never inside `edit`, in Create, the quote body, the review `options` and `credits_for`); capability flag `capabilities.voice_polish.available` (show the switch only when true, only with a video attached and its sound kept); strings EN "Polish my voice" / "Cleaner, even, broadcast-level sound", ES "Mejorar mi voz" / "Sonido más limpio, parejo y de nivel profesional"; the server's quote answer `voice_polish.applied` false means the video was not made from the recording (nothing to show). No credit text: it is free.

## 7. Deploy
Lambda code only (no CDK change): launcher, quote, brief, capabilities, plan, timeline, audio and finalize functions; the engine asset `assets/models/somnolent-hogwash.rnnn` ships with the engine code (298 KB). Web after the backend.

Tests: `backend/tests/test_voice_polish_r378.py` (43), web `createV2.test.ts`, `quote.test.ts`, `create.test.ts`, `settingsSheet.test.tsx`. Proof clips and measurements: see the report (scratchpad `voice_polish/`, `measurements.json`).

## 8. R388 (2 Dec 2026): Experimental label and the "Trim pauses and fillers" toggle
Owner decision: keep the RNNoise model (it works well for him) but present Polish my voice as EXPERIMENTAL, and offer pause and filler trimming as a second on/off toggle, part of the voice improvement. Branch `r388-polish-toggles`. Cost USD 0, no live call.

* **Web**: the Polish switch carries the small "Experimental" tag (same `vs-exp` tag as the cutout and Mix looks, string `cx2.look.experimental`, EN "Experimental", ES "Experimental") in the Create options sheet and the v2 settings sheet. Under it a sub-switch "Trim pauses and fillers" (ES "Recortar pausas y muletillas"), line "Cuts long pauses and words like um and eh" (ES "Corta pausas largas y palabras como um y eh"), shown ONLY while Polish is on, offered, and `capabilities.voice_polish.tighten.available` is true (`tightenShown` in `lib/createV2.ts`). Sent as top-level `voice_polish_tighten: "on"` only when Polish is on too and the sub-switch is on; Off sends nothing. Sent in Create, the quote body (price token bound) and the review options. No credit text: free, no credit change.
* **Backend (already built in R378/R381, now connected to the UI)**: `edit_fields.parse` validates `voice_polish_tighten` exactly like `voice_polish` (400 `'voice_polish_tighten' must be one of: off, on`); `overlay` sets `edit.trim = {mode: clean, fillers: true}` only when the video keeps the person's recording (`wants_recording`) and the knob is on (a highlights cut is left alone); route -> `edit_route.trim` -> plan layer -> timeline through the R326a clean cut (`recording_cut`, same time map for captions and boards); `price_key` binds `voice_polish_tighten=on` only when the route really cuts; the quote answer carries `voice_polish.tighten_applied`. Fillers are `recording_cut.FILLERS`; "este" and "o sea" are never cut.
* **Knob**: `voice_polish_tighten_enabled` default changed to **true** in `backend/lambdas/common/plans.KNOBS` (the single place all stage knob defaults live, so QA and prod both; `stages.json` holds no knobs). `capabilities.voice_polish.tighten.available` follows it. The per-video default stays OFF (nothing is cut unless the person turns the sub-switch on). No other knob changed.
* **Tests**: backend `test_voice_polish_r378.py` (knob off/on, per-video default off, capability follows knob, price token binds, validation 400 for both fields); web `createV2.test.ts` (visibility, payload), `quote.test.ts` (binding), `create.test.ts` (capability parse), `settingsSheet.test.tsx` (Experimental label EN/ES, sub-switch visibility, strings).

### Known amber, accepted by owner on 2 Dec 2026: the RNNoise model
* Model: "somnolent-hogwash" (2018-09-01), source GregorR/rnnoise-models, file `engine/assets/models/somnolent-hogwash.rnnn`. The repository README says the models are "not creative and thus not subject to copyright"; there is NO LICENSE file. RNNoise code itself is BSD-3 (Xiph).
* Training data: LibriVox recordings (public domain), Xiph `rnnoise_contributions` noise samples, McGill TSP speech database (terms not read by us).
* Mitigation: ffmpeg's `afftdn` fallback runs automatically when the model file is missing or `arnndn` cannot load it (measured in section 5); removing the file changes nothing else. Shown to people as Experimental.
* Status: amber, accepted by the owner on 2 Dec 2026 (kept because it works well). Also listed in `docs/AI_AUDIT_2026-12-01.md` (addendum).

### What Android and iOS need (R388; NOT built)
* Fields (top-level, never inside `edit`; send `"on"` only when chosen, nothing otherwise): `voice_polish` and NEW `voice_polish_tighten`, in Create, the quote body (price token binds both), the review `options` and `credits_for`. Never send `voice_polish_tighten` unless `voice_polish` is also `on`.
* Capabilities: `capabilities.voice_polish.available` (show the Polish switch, only with a video attached and its sound kept) and `capabilities.voice_polish.tighten.available` (show the sub-switch only while Polish is on and this is true). Quote answer: `voice_polish.tighten_applied` false means nothing was cut.
* Strings EN / ES: Polish "Polish my voice" / "Mejorar mi voz"; line "Cleaner, even, broadcast-level sound" / "Sonido más limpio, parejo y de nivel profesional"; Experimental tag "Experimental" / "Experimental" (small tag beside the Polish title, like the cutout and look tags); sub-switch "Trim pauses and fillers" / "Recortar pausas y muletillas"; line "Cuts long pauses and words like um and eh" / "Corta pausas largas y palabras como um y eh". No credit text.
* Deploy: backend first (plans knob default, no schema change), then web.
