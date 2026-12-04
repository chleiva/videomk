# Music, sound effects and image density

Updated 4 Dec 2026 (R477). The first version of this page described a synthesiser with ten styles. That synthesiser was removed on 2026-11-24 (it sounded like a MIDI
file); the section below describes what the product does now.

## Background music: a curated library, chosen per video
- **The library.** 40 recordings made once with Google Lyria (about two minutes each), listened to by a person, stored in S3 next to the other assets:
  `music/catalog.json` and `music/<id>.mp3`. A catalogue entry: `id`, `title`, `description` (what to expect, in a sentence), `mood` (two tags), `energy` 1-5, `bpm`, `key`,
  `seconds`, and for some tracks an offline analysis (`beats`, `downbeats`, `drops`, `lufs`, `good_for`: `scripts/music_analyze.py`). Code: `engine/library.py`.
  Tools: `scripts/music_library.py list | generate | publish` (generate costs about USD 0.08 a track; publish uploads the files and the catalogue).
- **Who chooses.** One small model call at the end of the plan step (`engine/v3/small.music_choice`, role `music`) reads the catalogue (id, length, energy, bpm and the
  description of each track) and the finished script, and answers `{"music": {"track": "<id>", "changes": [{"beat": n, "track": "<id>"}]}}`. Only ids of the catalogue
  survive (`plan.sanitize_music`).
- **The creator can choose instead** (R477, docs/VOICE_MUSIC_PICKER.md): `music: "off"` (no music), `music_mood` (the choice is made among the tracks of one of six moods
  derived from the catalogue's `mood` tags) or `music_track` (that track plays and no music call is made). A form choice beats the words of the request.
- **Changes.** At most two track changes, at a chapter or mood shift, never within 12 seconds of an edge, crossfaded over 2.6 s with equal-power fades
  (`engine/music.py`).
- **Fitting the length.** A long track is cut from its start; a short one loops with 3 s equal-power crossfades (`library.fit`). In the dynamic motion style a fast track
  with a beat grid is looped on bar lines so cuts stay on the beat (`engine/music_pick.py`, docs/MUSIC_DYNAMIC_R342.md).
- **No fallback synthesiser.** No catalogue, a missing track or no usable answer means the video has no background music (narration and sound effects only). A video is
  never failed because of music.
- **Editing.** Edit op `set_music` (`{"track": "<id>", "changes": [...]}`; `null` clears it; picking a track turns a "music off" video's bed back on) and `set_sfx`. Music
  is audio only, so changing it never re-renders the picture.
- **Mix.** Tracks are levelled to one loudness (`library.level`), music volume 0.2 (0.5 in the dynamic style), ducked under speech by side-chain compression, faded in and
  out, limiter.
- **Previews.** A 10 s clip of every track ships with the apps (`frontend/public/previews/music/`, made by `backend/scripts/sound_previews.py music`); the picker plays
  those, never the library file.

## Sound effects
Six NON-TONAL effects remain, all synthesised: whoosh (transition), click (a step), impact (a big moment), shutter (a photo), typing (writing or computing), swipe (a quick change). **Removed 2026-11-25 on the owner's order**: ding, chime, sparkle, pop, riser and tick. They were tonal, played over the music and the voice like a bell, and the directors chose them often (across 134 QA plans: chime 42, sparkle 31, ding 28), and a pop sounded on every list reveal. The builders still exist in `audio.py` but are not registered, so a plan that still names one (an old video, an edit) gets silence for that effect (never a whoosh, never a bell), the director is told never to use bells or musical sounds, and the per-reveal pops are gone. The default transition whoosh stays.

## AI music models (decided)
The library above is the decision: recordings made once with Lyria and curated, not a per-video generation (latency of 10 to 60 s and cents per track for every video) and
not a synthesiser. Suno and Udio are not used (no official API, unresolved licensing); open-weight models are not used (MusicGen weights are non-commercial, a GPU endpoint
breaks "serverless, zero idle cost").

## Image density
`max_images_per_minute` (0-10, default 10, request field and `MAX_IMAGES_PER_MINUTE` env) is a **ceiling**, never a target or a minimum: 0 means no stock photographs at all and the planner is not even shown the image scenes. The budget for a video is `floor(rate x target minutes)`. A new `gallery` scene shows 2-4 photographs one after another inside ONE beat (a beat is about 14 s, so one image per beat could never reach 10 a minute), crossfading with a gentle push. Every photograph in a gallery counts; the user's own photos never do. After the planner answers, `enforce_image_budget` keeps the first photographs up to the budget, trims a gallery, reduces it to one image, and turns anything beyond into a plain card (tests cover each case). Gallery photos are fetched in parallel in the beat step, each searched and reviewed like a single image scene; a query that finds nothing is dropped (one left = a plain image scene, none = a card).

Stock photographs come from Unsplash (the Plorer production key, 5000 requests/hour, stored in SSM `/videomk/unsplash_access_key`) and Openverse. Unsplash's production approval belongs to the application it was granted to: apply for videomk's own key before launch (the key is read from SSM, so switching is one parameter).

## Clip verification (one frame per 30 seconds)
Candidate clips are judged from their poster frame (one image each, one model call per beat). The clip chosen is then trimmed and checked with one more small call on frames of the footage we will really use, one per 30 s of it (so one frame for any clip up to 30 s, at most three). A clip that fails (logo, watermark, private person, mismatch) is skipped for the next candidate; a failing check never blocks a video. `CLIP_VERIFY=0` turns it off. Pixabay clips are one of the providers (key in SSM `/videomk/pixabay_api_key`, results cached 24 h as its API terms require).

## The curated library (Lyria): how it was made, and its terms
- Made with Google's Lyria 3.5 (Gemini API, `lyria-3.5`, about USD 0.08 per song, roughly two minutes of 44.1 kHz stereo MP3; control is by prompt). The first 23 briefs
  were generated on 2026-11-24; the library has 40 published tracks today. `scripts/music_library.py generate` writes drafts and `music-draft/catalog.json` locally; delete
  what you dislike, edit the descriptions, then `publish --profile qa` uploads the survivors and the catalogue.
- After adding or removing a track: run `backend/scripts/sound_previews.py tracks`, `music` and `manifest` so the Music picker and its previews follow
  (docs/VOICE_MUSIC_PICKER.md section 5); a tag the picker's mood table does not know stops the script, on purpose.
- **Terms accepted knowingly** (Gemini API Additional Terms, as read 2026-11-24): Google claims no ownership of the output but may generate the same or similar content for
  others; we are responsible for its use; no clause explicitly permits or forbids keeping a fixed catalogue and reusing it across users (the terms are silent: if that
  matters, ask Google or counsel); no indemnity was found; paid services are required when serving the EEA, Switzerland or the UK; the audio carries an inaudible SynthID
  watermark; apps for under-18s are excluded.

## Backlog: sound effects that make sense (owner, 2026-11-25)
The owner wants effects back one day, but only if they make sense: the old tonal ones (bells, dings, chimes) were "super weird, nonsensical". Rules any future version must meet before it ships:
1. **Meaning first**: an effect exists only when it matches something visible or said at that moment (a shutter when a photo appears, soft typing under code, a page or paper sound on a chapter change, a gentle tick under a counter), never decoration and never "success" or "wonder" sounds; no pitched or musical tones at all (they fight the music and the voice).
2. **Event-driven, not beat-driven**: tied to a real on-screen event with its exact time (the reveal cue), not sprinkled on beats by the director; at most a few per minute; none over speech emphasis and none in the first and last seconds.
3. **Real, licensed recordings**, not synthesised blips: a small curated library (CC0 or a paid pack, or an effects API), loudness-matched, auto-ducked under the voice and 12 to 18 dB below it, with a short fade.
4. **Control**: off by default or a clear switch in the options ('Sound effects'), per video.
5. **Proof before release**: listen to a sample set (the owner), A/B on the audit prompts, and an automatic check that no effect overlaps speech peaks.

**Update 3 Dec 2026 (R428):** the library of rule 3 now exists, built offline (1,441 clean clips in 302 concepts, searchable by text, mono opus in `engine/assets/sfx/`), with the owner's added rule: restraint first (Editorial silent, Documentary a soft impact or whoosh at a chapter start only, Social sparse; one effect per 12 s at most; quiet and ducked 12 dB under speech; reduced motion or effects off = silence). OFF behind the knob `sfx_library_on` until the owner has listened (rule 5). See `docs/SFX_LIBRARY_R428.md`.
