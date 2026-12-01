# Recording-led videos, slice 1: the plan half (R314)

Status: **phase A built, not deployed, not wired at Create** (branch `rec-slice1-plan`). Design: `docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md`. No paid call was made; tests are deterministic.
Paths are relative to `backend/lambdas/`.

## 1. What travels, by name

| Where | Field | Shape | Written by | Read by |
|---|---|---|---|---|
| request check answer (phase B) | `edit` | `null` or `{spine, voice, captions{language}, dub{language}, illustrate, trim{mode, target_s?}, music}` | the request check | `edit_intent.clean` |
| workflow input and video row (phase B) | `edit_route` | `{route: "recording", source_id: <library item id>, captions?: "source" or "en".., note?: <note key>}` or `{route: "story", note?}` | Create (`edit_intent.state_of(resolve(...))`) | understand steps, Plan step |
| workflow input | `understand_media` | today's entries; the recording must be one of them (also when it is 20 s or less: `understand.wants(item, any_length=True)`) | Create | understand steps |
| digest `start` source | `words: true` | flag on the recording's source | `understand_media.start_step` | digest API |
| digest bucket | `dg/<user>/<digest>/words.json` | schema `vmk.words.v1` (below) | digest `finish` | digest `get` with `inline` and `words: true` |
| assets bucket | `generation/v2/<video>/assets/recording.json` | schema `vmk.recording.v1` (below) | understand `check` | Plan step |
| workflow state | `recording` | `{key, words, has_speech}` | understand `check` | Plan step (`event["recording"]["key"]`) |
| assets bucket | `generation/v2/<video>/plan_r1.json` | the plan (section 3) | Plan step | timeline, render, audio, finalize |
| video row | `plan_kind: "recording"`, `planner: "recording"`, `n_beats: 0`, `title`, `rec_note?` (a note key) | | Plan step (`rec_note` also by the understand steps on a downgrade) | `list_videos` (`editable: false`), editor (409), `making.used_view` (the note) |

A downgrade (the recording could not be read, or its words cannot be used) rewrites `edit_route` to `{route: "story", was: "recording", note: "fallback_story"}`; the source then follows today's rules (its moments if its digest is good, the clip path if not, dropped if refused).

### `words.json` (`vmk.words.v1`)

```
{"schema": "vmk.words.v1", "digest_id", "language": "es-US", "duration_s", "has_speech", "complete", "text_checked", "count",
 "words": [[start_s, end_s, "text with its punctuation", "S1" or ""], ...], "created_at", "expires_at"}
```

Source seconds, 10 ms steps, time order. `complete` is false when a Transcribe job failed. `text_checked` is true only when ALL the text went through the safety check (`intake.check`, scope `safety`) and the model answered every call. Kept 30 days under the person's prefix, removed by purge and account deletion with the digest.

### `recording.json` (`vmk.recording.v1`)

```
{"schema": "vmk.recording.v1", "screened": true, "digest_id", "gist",
 "source": {"item": <library id>, "s3": {"bucket", "key"}, "duration", "w", "h", "rotation", "has_audio", "language": "es" or ""},
 "words": [[start_s, end_s, text, speaker], ...]}
```

Written only when `understand.words_usable(words.json)` holds (`complete` and `text_checked`). `w` and `h` are the DISPLAYED size (rotation applied), as the library item stores them; `rotation` is the container's value, for information.

## 2. The route (`common/edit_intent.py`)

`resolve(edit, options, media) -> {route, why, source_id, length_s, layers, note}`. `options`: `length_s` (None = Auto), `captions` (the form switch), `deck`, `first_video`. `media`: `videos [{id, duration, has_audio, raw}]`, `photos`, `understands`.

| Request | Media | Route | Note key |
|---|---|---|---|
| `spine: recording`, or no spine and `voice: own` | one whole (raw) video, 3 s to 12 min | recording | none |
| the same | no video | story | `attach` |
| the same | a video cut on the phone (not raw) | story | `from_library` |
| the same | several videos | story | `one_only` |
| the same | over 12 min / under 3 s | story | `too_long` / `too_short` |
| the same, fixed length more than 1 s shorter than the recording | | story | `fixed_length` |
| the same, deck or first video, or the server cannot hear (`understands` false) | | story | none |
| `spine: story`, or nothing said | any | story | none |
| recording + `dub` | | recording, subtitles in the dub language | `dub_later` |
| recording + subtitles in a language with no font | | recording, subtitles in the spoken language | `caption_language` |
| recording + trim, illustrate, music, narrator | | recording, whole | `whole_only` |
| recording + photos attached | | recording, photos unused | `photos_unused` |

Subtitle row: the language asked; else the dub language; else the spoken language when the form's subtitles switch is on; none when it is off and the request did not ask. One note per video, the first that applies. `length_s` is the recording's length (what Auto and the price must use). Plan-time notes: `no_speech`, `not_translated`, `no_captions`; understand-time: `fallback_story`. Texts: `common/i18n.py` `rec.note.<key>` (en, es).

## 3. The plan (`engine/recording_plan.py`)

```
{"kind": "recording", "planner": "recording", "beats": [],
 "title": "...", "description": "", "language": "en", "spoken_language": "es",
 "sources": [{"id": "R1", "s3": {"bucket", "key"}, "duration": D, "w": px, "h": px, "rotation": 0|90|180|270, "has_audio": bool, "language": "es", "item": <library id>}],
 "spine":   [{"src": "R1", "src_start": 0.0, "src_end": D, "out_start": 0.0, "out_end": D, "reason": "whole"}],
 "layers":  {"captions": {"language": "en", "from": "translation" | "speech",
                          "cues": [{"t0", "t1", "text", "words": [[word, t0, t1], ...]}]}},     # `words` only when from == "speech"; `layers` is {} with no subtitles
 "duration": D, "target_seconds": ceil(D), "aspect": "9:16", "frame": {aspect, resolution, width, height, orientation, platform},
 "captions": true|false, "watermark"?: {...}, "note_key"?: "...", "note"?: "one line, en or es"}
```

* All layer times are OUTPUT seconds. `to_output(spine, src, t)` and `spans_to_output(spine, src, t0, t1)` are the one mapping (several entries, cuts and several sources are tested).
* `aspect`: the request's when it names one; else the nearest shape on offer to the recording's own. The apps omit `aspect` when it is 16:9, so a portrait recording always gets 9:16 unless another shape was chosen.
* `language`: the subtitles' language, else the spoken one, else the app's. `captions` (bool) says whether `layers.captions` exists.
* Title: no model. The opening words of the subtitles up to the first sentence end, cut at a word end near 60 characters; with no speech, the first words of the request (the rule of `recovery.preview_of`); else `rec.title_default`.

### Cue rules (code, `build_cues` / `validate_cues`)

| Rule | Value |
|---|---|
| A cue is | a sentence; a sentence too long is cut in the fewest even parts, at a comma or a breath (0.35 s), not after a word of 3 letters or fewer |
| Always a new cue | silence of 0.7 s, another speaker, a spine cut |
| Words per cue | 16:9 11, 9:16 7, 1:1 8, 4:5 8 (= one page of the karaoke row, `engine/frame.py`) |
| Characters per cue (two lines) | 16:9 84, 9:16 44, 1:1 56, 4:5 54 (a translated line may reach x1.35) |
| Time on screen | from its first word to its last; then into silence until readable (17 characters a second, 0.8 s minimum), at most 0.6 s more, 0.04 s before the next cue, never past its spine entry; 6 s maximum |
| Sentences of 1 or 2 words | joined to the next sentence, or to a neighbour cue, when the limits allow |
| Counted, not refused | cues under 0.8 s (`short`) and over 25 characters a second (`fast`): the speech is what it is |

### The translation call

One call for the whole cue list, only when the language asked differs from the spoken one. `TRANSLATE_SYSTEM` (about 1,000 characters, neutral) + one JSON object `{from, to, max_chars, lines: [{n, text}]}`; answer `{lines: [{n, text}]}` under an output schema, thinking off, effort low, model role `REC_TRANSLATE_MODEL_ID` (default: the Sonnet of `PLAN_MODEL_ID`). Checks in code: JSON, shape, same count, same order, no empty line, per-line and total length bounds, not the source again, the word screen. Any failure (also a failed call): the spoken-language cues are kept and the note is `not_translated`. Never a second call.

## 4. What assumed a beat plan, and what happens now for `kind: recording`

| Thing | For a recording-led video |
|---|---|
| Script planner (`v3_director.direct`), research, web search, photos (`_user_photos`), music catalogue, pronounce, voices, TTS settings | not called (the Plan step returns before them); `beat_ids` is `[]`, so the beats map makes nothing |
| `ensure_video_clips`, `clips_missing`, `scrub_narration`, `clip_capacity`, `media_plan.annotate_moments`, `moments_to_cut`, the CUT step | live inside the script planner or act on its output: not reached; no `cut_moments` |
| Clip quota (new clip analyses a day) | not touched: the recording is not prepared as a clip (it would be only on a downgrade, by today's rules) |
| Speech safety | the digest checks ALL the words when it keeps them; `recording.json` exists only for words that are whole and checked (the rule own clips follow: unscreened sound is never used); the Plan step refuses a recording that is not `screened`; a translation that trips the word screen is rejected |
| Understand merge (`NothingUsable` when there are no assets) | a kept recording is not an asset: the merge passes |
| Lazy media stamp (`_stamp_items`) | a kept recording's item is stamped verified, like a ready digest |
| Cost fields | `c_digest` as today (the words digest is paid by the video that started it); the translation in `c_script` / `cost_usd`; no `c_stt`, `c_vidup`, speech or stock cost |
| First-video gate | `resolve` sends a first video to the story route |
| Making status | manifest with no scenes (`n_beats` 0) |
| Editor | `editable: false` in the list; `load_owned_video` answers 409 `not_editable` |
| Retry / re-plan | the route lives in the stored options, so a rebuilt input carries it; the digest is cached |

## 5. Deploy

| Stack | Why |
|---|---|
| `videomk-<stage>-lvd` | code only (`lv_handlers`, `lv_digest_handlers`, `lv_digest_api`, `lv/*`): words, gate skip, `get` with words. No new resource, state machine unchanged |
| main stack (launcher, list, capabilities bundle) | `understand_media`, `common/*`, `list_videos`. Code only |
| engine stack (Plan, editor) | `plan_handler`, `recording_plan`, `editor_common`. Code only |
| `videomk-<stage>-lv` | not needed (its code paths are unchanged; the shared files change with its next deploy) |

Order: `lvd` first (an old digest API ignores `words` and the main side then downgrades to story, so the reverse order is safe too).

## 6. Not done, not verified

* Nothing is wired at Create: `edit`, `edit_route`, Auto length and the quote are phase B.
* The render half must be able to read the original in the media bucket (`s3` of the source); the role's read right was not checked.
* Visual safety of the whole recording is the digest's reading (9 frames on one sheet), as for any digest; the story path also re-reads every cut it shows. Not strengthened here.
* The transcript is now kept for 30 days in the digest bucket and for the life of the video in its assets and plan.
* The transient original is deleted 7 days after last use; a later re-render needs it (design, 4c).
* Translation quality, reading speed on a real talk, Transcribe's punctuation in Spanish: the live check.
* Transcribe price: the code's USD 0.006 a minute matches the public price list read on 1 Dec 2026 (eu-west-1, `EU-TranscribeAudio`, USD 0.0001 a second, effective 2026-11-01); the bill was not read.
