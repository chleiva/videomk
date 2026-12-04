# R363: the Music flag (Create settings sheet: Music Auto/Off, Voice chosen for you)

Owner decision R363. Backend only: typed field, capabilities answer, engine honouring. No prompt rule was added anywhere (typed schema and code only). Cost: USD 0.

## Request field

| Field | Type | Allowed | Default | Notes |
|---|---|---|---|---|
| `music` | string | `auto`, `off` | `auto` (send nothing) | Create/generate request (and `brief` options, and the stored draft options). Send `off` only when the person chose Off. |

* `auto` or absent: exactly today's behaviour (the planner picks a track from the library when there is a catalogue; no catalogue, no music). The server does not store `auto`, so a request that chooses nothing is stored and fingerprinted as before.
* `off`: no background bed at all. Narration, sound effects and the person's own sound only. Applies to ordinary videos (the plan step makes no music call and the plan carries `music_mode: "off"`; the timeline, every render and later edits keep it off) and to the recording-led path (the launcher folds `off` into the typed `edit.music = false`, which the edit director reads as a refusal of the music bed; the plan step also drops any `layers.music` as a backstop).
* In the editor, picking a track by hand (`set_music`) turns the bed back on for that video.
* The first-gate silence check passes for a music-less video: the quiet ending is the "structural tail" (R360); tested on the real timeline.

## Errors

Any other value (`"on"`, `"OFF"`, `""`, a boolean, a list) is HTTP 400: `'music' must be one of: auto, off`.

## Capabilities

`GET capabilities` now has two top-level objects (EN and ES titles and notes follow the request language):

```json
"music": {"param": "music", "default": "auto", "title": "Music",
          "options": [{"id": "auto", "label": "Auto", "note": "..."}, {"id": "off", "label": "Off", "note": "..."}]},
"voice": {"chosen_for_you": true, "options": [], "title": "Voice", "note": "Chosen for you to fit the video"}
```

* Show Music as a two-way choice from `music.options`; send `music` only when the person picks Off.
* `voice.chosen_for_you` true with `options: []`: show Voice as a read-only line ("chosen for you"); there is nothing to send. `options` will be filled when voices become selectable.
* **Update 4 Dec 2026 (R476, R477):** voices, moods and tracks are selectable. `options` stays `[]` (older apps keep the read-only line); the pickers read the added keys `voice.by_language`, `music.moods` and `music.tracks` and send `voice`, `music_mood`, `music_track`. See `docs/VOICE_MUSIC_PICKER.md`.

## Pricing (owner rule R358)

Music off removes a cost-free bed (library recordings, no per-video charge). No charge change: the price samples (30 s plain 10, 3 min 30, 5 min 54, 1 min from a 64 s recording 13, 4K 1 min 60) and the price class ignore `music`; tested.

## Deploy

Lambda code only (common, engine, launcher, capabilities), no CDK/infra change: deploy the launcher, capabilities, plan, timeline and edit functions (the usual backend deploy).

Tests: `backend/tests/test_music_flag_r363.py`.
