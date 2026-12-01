# Recording-led edits: what the engine does today, and the design to fix it (R314, 1 Dec 2026)

**Status: AUDIT AND DESIGN ONLY** (branch `recording-led-analysis`, from `387cdb66`). No product code, no deploy, no paid call, no AWS write. Spend **USD 0.00**.
Labels: **R** read in code (file:line), **M** measured in an existing doc, log or record, **T** computed here by running a pure function, **E** my estimate. Paths are relative to `backend/lambdas/` unless they start with `docs/`, `backend/` or `mobile/`.

## 0. Verdict (read this alone)

1. Behind the gate the engine does the **opposite** of what the owner asked. An 85 s recording becomes a **30 s narrated video**: a Polly voice tells a story, at most about 16 s of the person's own voice is heard, and nothing is captioned while the person speaks (R, T).
2. This is by structure, not by a missing prompt line: scene length comes from the narration, an own clip is at most 20 s, own sound is capped at 55 % of the video, silent beats at 25 % of the beats, and captions are drawn from the narration text only (R).
3. The owner's attempt **did carry a video**: one phone recording, 85 s, 4K portrait, with sound, ready 8.5 minutes before the refusal. The check most likely counted it as one clip with an empty description (section 2).
4. An earlier tap (11:32:52) was checked **with no media at all**, because the app sends a video to the check only when it is ready. That check asked a question.
5. Nearly every part needed exists, in two places that do not meet: the long-video service (`lv/`: Transcribe, word times, cut list, ffmpeg cut that keeps the source sound) and the engine (caption drawing, Polly, audio mix with ducking, scenes, watermark, finalize).
6. Nothing today writes subtitles from a person's speech, translates them, dubs, or shows a picture while the recording's sound continues. Word times are computed and then thrown away (R).
7. Design: a typed **edit intent** read once from the request, a deterministic route, and an **edit-decision-list plan** (spine = the recording's timeline, layers on top) run by the normal generate workflow. No planner or writer prompt rule changes for slices 1, 2 and 4.
8. Slice 1 (the owner's exact case: whole recording, own voice, translated subtitles burned in, no narration) is size **L**. It needs no new Lambda. New cost is about USD 0.02 to 0.05 per video minute (E), **less** than a normal video (USD 0.16 per credit, M).
9. Then: dub (M), illustrations over the voice (L), trimming and cleanup (M). One credit per started minute of the finished video covers all of them except long sources cut to short videos (section 5).
10. One number to settle: the brief says Transcribe is USD 0.024 a minute; the code says **0.006** and calls 0.024 "4x too high" (`lv/stt.py:14-16`, R). Tables below show both.

## 1. Today, end to end (one own video of a person talking; suppose the gate lets it through)

### 1.1 What reaches the server

| How it is attached | What is uploaded | Limits | Source |
|---|---|---|---|
| Android, phone video longer than 20 s | The **whole file**, as a hidden "transient" My media video | 4 h, 20 GB a file; 20 GB of transient files an account; deleted 7 days after last use | R: `mobile/android/.../ui/ComposerViewModel.kt:140`, `common/vidup.py:48`, `common/library_video_raw.py:31,112-113` |
| Android, phone video up to 20 s | The first **15 s**, cut on the phone | knob `video_clip_seconds` 3 to 20, default 15; 150 MB up to 10 s, then 15 MB a second | R: `common/vidup.py:43-46,140-148,164-166` |
| iPhone and web, phone video of any length | The first **15 s**, cut on the device. I found the whole-file attach only in Android | same | R: `mobile/ios/.../VideoClip.swift:6`, `frontend/src/lib/videoClips.ts:69`; grep for `whole_file` in iOS and web sources finds nothing |
| My media video (any client) | Nothing new: read where it lies | 4 h, 20 GB | R: `common/vidup.py:48` |

So on iPhone and web a 3-minute recording attached from the phone is already cut to 15 s before the server sees it. Only My media carries it whole there.

### 1.2 Stage by stage

| Stage | What it does with the recording | Source |
|---|---|---|
| Add (lazy mode, on in QA) | Stores the file, facts, a poster and one picture embedding. No safety reading, no description, no speech. The owner's file took 24 s and cost USD 0.0024 | M: `VIDUP_LIBRARY_DONE ... mode=lazy` log line, 11:33:16; R: `docs/LAZY_MEDIA_ANALYSIS_2026-11-30.md:5` |
| Request check (`video_brief`) | Counts the video and passes what it shows. For a raw video not yet prepared this is an **empty** description | R: `video_brief.py:65-79` |
| Create gate (`sf_launcher`) | Safety and the look wish only (`scope="safety_look"`). It never says "unsupported". The refusal exists only in the brief step | R: `sf_launcher.py:609` |
| Length | "Auto" is worked out before planning from the media. A long video counts as a few 8 s moments: 85 s gives a **30 s** video | R: `common/auto_length.py:153-158`; T (table 1.3) |
| Understand (video over 20 s) | The digest service reads it: safety on 9 frames, scene cuts, Transcribe only where the speech gate hears speech, then 3 to 48 candidate **moments of 2.5 to 20 s**, each with what is seen and a snippet of at most 14 words of what is said. The transcript is then **deleted** | R: `common/understand.py:20,42-51`, `lv/digest.py:38-50`, `lv_digest_handlers.py:326-328` |
| Video of 20 s or less | One clip: the first 15 s from the chosen start. Speech to text by OpenAI `gpt-transcribe`, text only, no word times | R: `common/understand.py:20`, `common/stt.py:20,89` |
| Story and script (planner v3) | The story sees each moment as one line. It writes **narration**. A moment where people speak gets a silent beat of its own; the narration moves to a beat before it that shows the clip's first frame | R: `engine/media_plan.py:186-259`, `engine/plan.py:936-937` |
| Caps on own sound | Own voice at most **55 %** of the video with videos only, 40 % with photos. Silent beats at most 25 % of beats, never first or last, never two in a row. Each clip id is used once | R: `engine/clip_capacity.py:36-37`, `engine/media_plan.py:137`, `engine/plan.py:514-531` |
| Narration text | Sentences that copy the clip's transcript are **removed** from the narration | R: `common/vidup.py:611-680` (`scrub_narration`) |
| Cut | Only the chosen moments are cut: H.264 CRF 23, long side 1920, 30 fps; sound as **mono 24 kHz AAC 48 kbit/s**. Each cut is checked and described again | R: `common/vidup_media.py:186-216`, `understand_media.py:17-20` |
| Sound mix | Narration; own clip sound at 0.85, ducked under narration; music at 0.2, ducked **by the narration only**. On a silent beat the music is **raised x2.2**. So under the person's voice the music goes up | R: `engine/media.py:116-163`, `engine/pipeline.py:81-86` |
| Captions | Karaoke captions from the **narration text**. A silent beat has no words. No path makes captions from clip audio. No SRT or VTT | R: `engine/timeline.py:175-181`, `engine/scenes/captions.py:56`, `engine/renderer.py:171-176` |
| Translation | Only the "translation row" for cartoon characters that speak another language: written by the script model, static, one direction (into the video's main language) | R: `engine/polyglot.py:352-356`, `engine/scenes/captions.py:134` |
| Render | Python frames plus ffmpeg, 10 s chunks, 30 fps. An own clip is decoded whole into memory as JPEG frames. Portrait into 9:16 fills the frame; landscape into 9:16 is shown whole over a blurred copy | R: `engine/clips.py:985-1000`, `common/vidup.py:462-498`, `engine/handlers/timeline_handler.py:10-18` |

### 1.3 What comes out

| Recording | Auto length (T) | Moments offered | Most own voice (T) | Rest of the video |
|---|---|---|---|---|
| 15 s | 30 s | 1 clip, up to 15 s | 16.5 s | narration, titles, stock |
| 30 s | 30 s | 4 | 16.5 s | narration |
| 85 s (the owner's) | **30 s** | 5 | **16.5 s** | narration |
| 3 min | 40 s | 6 | 22 s | narration |
| 15 min | 1 min 15 s | 12 | 41 s | narration |

T: `auto_length.recommend` and `clip_capacity.own_sound_cap_s` run on these inputs. A fixed length chip changes the numbers, not the shape. In every case: generated narration is added, the person's words are not captioned, nothing is translated. The request text reaches the planner as notes, but the caps above are code and win.

### 1.4 Other limits that matter

| Limit | Value | Source |
|---|---|---|
| Seconds of one own clip in a scene | 20 (hard), 15 default, 6 when nobody speaks | R: `common/vidup.py:43-45,554-565` |
| Clip ids | `V1` to `V999`; 500 photos and videos in one video; plan totals 30 / 200 / 500 | R: `common/vidup.py:34,40`, `common/plans.py:109-111` |
| New clip analyses a day | Free 3, Pro 10, Max 25; all accounts together USD 5 a day (QA: 25) | R: `common/plans.py:33-43,94`; M: QA config read |
| Digest service | 8 at once; USD 5 a day in all, USD 3 a person; cached 30 days | R: `backend/app.py:186-187` |
| Video length | 15 s to 12 min; hard stop at 13 min; 90 beats | R: `sf_launcher.py:124`, `engine/handlers/timeline_handler.py:10` |
| Render functions | chunk 10,240 MB, HD chunk 4,096 MB, audio 10,240 MB, finalize 10,240 MB; 32 chunks at once | R: `backend/engine_v2.py:58-69,163` |
| Prod main stack | 492 of 500 resources: **no room for new Lambdas there** | M: commit `0336e253` |

### 1.5 Which slices are built and live

| Slice | In code on main | On QA |
|---|---|---|
| One flow S0 (clip ids past V9, capacity rule, 15 s knob) | yes (R) | yes: used by the live checks of 30 Nov (M: `docs/ONE_FLOW_LIVE_VERIFICATION_2026-11-30.md:3`) |
| Digest and moments (R251), whole-file phone upload (R253, Android) | yes (R) | yes: `UNDERSTAND_STEP=1`, `PREPARE_MEDIA_STEP=1` on the launcher; the owner's upload was transient (M, read today) |
| Story sees every clip, own-sound cap (R256) | yes (R) | doc says "built, not deployed"; later deploys not checked |
| Clip-led planning, titles and clip narration (R184) | yes (R) | yes, per its doc |
| Lazy media analysis (R285) | yes (R) | **on**: `media_analysis_mode = lazy` (M, read today) |
| Long-video summaries (`lv`, slices 1 to 7) | yes (R) | stack exists; last run 30 Nov; **no app calls it** since R245 (R: only scripts reference `/long-videos`) |
| Planner v3 | yes (R) | default on QA per project notes; not re-checked |

## 2. Did the owner's attempt carry a video?

**Yes.** Read-only on QA (account 552357225438, eu-west-1), 1 Dec 2026, UTC. Counts and flags only.

| Time | Fact | Source |
|---|---|---|
| 11:31:48 | Upload of one raw, **transient** video starts | M: media table item (`added`) |
| 11:32:50 | Upload completed; analysis worker starts 11:32:51 | M: `library_api` and `vidup-analyse` logs |
| 11:32:52 | `BRIEF_CHECK source=model block=False unsupported=False questions=1` | M: `video_brief` log |
| 11:33:16 | Item ready: **85.06 s, 2160x3840, 652 MB, has sound**, `mode=lazy`, cost USD 0.00243 | M: `VIDUP_LIBRARY_DONE` line; media item |
| 11:33:20 | One launcher call (3.3 s) with one digest-service call (2.2 s): a quote for a long source. **No video was started** (last generate execution began 11:22:29; no digest run on 1 Dec) | M: logs; Step Functions execution lists |
| 11:41:50 | `BRIEF_CHECK source=model block=False unsupported=True questions=0` | M: `video_brief` log |

Three `BRIEF_CHECK` lines exist between 11:20 and 11:50 (11:22:28 is another flow that went on to a video). The log line does **not** print the clip count, so the rest is from code:

* **11:32:52 saw no media.** The check drops every question when a photo or clip is counted (`common/intake.py:514`). It returned a question, so it counted zero. Cause: Android puts a whole video in the brief request only when it is ready (R: `ComposerViewModel.kt:833-834`), and the server also skips a library item that is not `ready` (R: `common/library.py:472`). The video became ready 24 s later. *Assumption: this call and the upload are the same person; the times fit and no other activity is in the logs.*
* **11:41:50 most likely saw "Video clips attached: 1" with an empty description.** The item was ready since 11:33:16 and the quote at 11:33:20 already treated it as attached. For a raw video the description comes from a prepared clip record; none existed, so `lines` and `summary` are empty and the model read `clip 1:` with nothing after it (R: `video_brief.py:71-79`, `common/intake.py:278-288`). The refusal then follows the prompt text: "asks to edit or re-cut an existing video" (R: `common/intake.py:224`).

**Can `_clips()` return nothing for an attached clip?** Yes, in two cases, neither caused by lazy mode: a phone clip whose record is not `ready` yet (R: `video_brief.py:63`, `common/vidup.py:428-429`), and a My media or transient video that is still `processing` (R: `common/library.py:472`). Lazy mode does not hide a ready video: it is counted, with no description, because `_clips` never reads the safety state.

For the agent on the gate: (a) add `clips=%d media=%d` to the `BRIEF_CHECK` line; (b) the refusal is also kept alive by code, not only by the prompt: `_CANNOT_AT_ALL_RE` in `common/intake.py:517,548`; (c) the app should hold the brief until attached videos are ready, or the server should count a `processing` item.

## 3. Capability matrix

### 3.1 What each reusable piece gives, exactly

| Piece | Gives | Does not give | Source |
|---|---|---|---|
| `lv/stt.py` + `lv_handlers.stt_start/stt_parse` | Amazon Transcribe batch on 10-minute chunks with 2 s overlap; language fixed, auto-identified or mixed; speaker labels; segments of at most 20 s; a pause list. Per-word `{start, end, text, speaker}` **exists in memory** | Words are not stored (only a count); the raw Transcribe file is deleted after parsing | R: `lv/stt.py:149-196`, `lv_handlers.py:325-335`, `lv/media.py:11-12` |
| Digest service (`lvd`) | The same STT run inside the generate workflow, with safety, per-day cost ceilings and a 30-day cache. Auto language (it passes no app language) | Keeps a 14-word snippet per moment; deletes the transcript. Its speech gate once missed a 34 s announcement | R: `lv_digest_handlers.py:326-328,393-394`; M: `docs/ONE_FLOW_LIVE_VERIFICATION_2026-11-30.md:28` |
| `lv/cutlist.py` | Cut list entries `{src_start, src_end, out_start, out_end, reason}`; cuts snapped to pauses and word gaps; `segment_command` (ffmpeg straight from the original through a signed link, one encode, CRF 18); `audio_graph` (one audio pass over the source, 0.1 s fades, AAC 192 k 48 kHz) | No "keep everything" mode, no silence or filler removal, no captions, overlays, music, reframe or loudness | R: `lv/cutlist.py:18-42,355-368,457-498` |
| `lv/passes.py` select | One Sonnet call picks parts for a target length (modes summary, parts, extract, highlights) | Default target is 10 % of the source; cannot be told "keep all" | R: `lv/passes.py:48,173-175,191-208` |
| `lv` render Lambdas | RenderSegment 6,144 MB, RenderJoin 3,008 MB, own state machine, own job rows and credits | Not reachable from Create; no finalize, watermark, cover, share | R: `backend/lv_stack.py:153-154` |
| Polly (`engine/tts.py`) | One call per line, generative voices, 55 voices in 10 languages, 2,900 characters a call, USD 30 per million characters | No speech marks, no fit-to-time. Rate works in steps only (85 % and 115 % do something) | R: `engine/tts.py:104-134`; M: `engine/voices.py:302-308` |
| Caption renderer | `draw_captions(cv, th, words, lt, frame, lift)`: karaoke box from `(word, start, end)` triples, sized per aspect; `draw_translation`: a second, smaller static row | Draws on an opaque RGB canvas; one style | R: `engine/scenes/captions.py:56,134`, `engine/canvas.py:78-83` |
| Audio mix (`engine/media.py mix_audio`) | Narration + own-clip track ducked under narration + music ducked under narration + loudness to -14 LUFS | Music is not ducked by the own-clip track | R: `engine/media.py:116-163` |
| Translate call | `polyglot.fill_translations`: numbered lines in, JSON out, Sonnet at low effort | Prompt is worded for a children's script | R: `engine/polyglot.py:352-356`, `common/model_roles.py:68` |
| Final stage | Stitch by stream copy, watermark overlay by ffmpeg, closing card, cover | | R: `engine/final_stage.py:134-160` |

### 3.2 The matrix

"Today" = what a person gets now with the gate open. "Slice" = where section 5 delivers it.

| Wish | Today | To get it | Reuses | Slice |
|---|---|---|---|---|
| Keep the whole recording, own voice, no added narration | No: at most 20 s a clip, 55 % own voice, narration always | Needs building: recording plan and recording chunks | generate workflow, `segment_command`, `audio_graph`, final stage | 1 |
| Subtitles from the speech, same language, word timing | No | Small once slice 1 exists: keep the words Transcribe already returns | `parse_transcribe`, `draw_captions` | 1 |
| Translated subtitles (es to en, en to es) | No | Needs building: cue list + one translate call + checks | `fill_translations` pattern, `draw_captions` | 1 |
| Second-language voice ("dub"), original ducked, timed to the speech | No | Needs building: per-cue Polly + a fit rule. The duck itself exists | `tts.synth`, `mix_audio` (own clip already ducks under narration) | 2 |
| Music under the voice | Wrong today: music rises under own speech | Small: key the music duck on the recording, no swell there | `mix_audio`, `engine/music.py` | 2 |
| Chapter titles and lower-third titles | Chapters list only; no lower third over video | Small after slice 1: drawn as overlay strips at transcript times | caption strip path, `title` scene | 3 |
| Pictures, b-roll, charts, boards while the voice continues (cutaway) | No: sound is tied to the scene that shows the clip | Needs building: overlay layer + one planning call | every existing scene type, normal chunk render | 3 |
| Picture-in-picture (speaker small over a board) | Cartoon board only; nothing drawn over it | Needs building: ffmpeg overlay of the scaled recording on a rendered scene | recording chunk + normal chunk | 3 |
| Cut silences and filler words | No | Small to medium: pure rule on words and pauses | `gaps_from_words`, `snap_boundary`, cut list | 4 |
| Trim to a target length (highlights) | Only as today's narrated moments video | Medium: run the lv selection, keep own voice | `lv/passes.py`, `lv/cutlist.py` | 4 |
| Several recordings joined | Only as moments in a narrated story | Small after slice 1: several spine entries | cut list shape | 4 |
| Vertical 9:16 from a landscape recording | Shown whole over a blurred copy, or cropped if the loss is 35 % or less | Small: centre crop in the recording chunk. Face-following crop: needs building | `placement_rule` | 4 (centre), later (face) |
| Intro and outro | Closing card always; music-only intro for photo videos | Small: a title scene before and after the spine | `title` scene, final stage | 3 |
| A recording mixed with photos | Works today as a narrated story | With own voice kept: photos become cutaways | photo scenes | 3 |

## 4. Design: recording-led videos inside the one Create flow

Rules kept: one flow, one video, no modes, no warnings, no questions; Polly only; credits cover cost; render memory untouched; no new Lambda in the main stack.

### 4a. How the engine decides

**The request gives a typed edit intent, read once.** The request check already returns a typed `look` next to its verdict, and code turns it into a result plus a one-line note (R: `common/intake.py:207-208`, `common/looks.py:154,168`). The edit intent is the same idea: one more object in that JSON, cleaned by code, never free text, never passed to the planner as prose.

```
edit: null | {
  spine:    "recording" | "story" | null,       # keep my recording as the video, or tell a story with it
  voice:    "own" | "narrator" | "both" | null, # own = no generated narration
  captions: null | {language: "source" | "en" | "es" | ...},
  dub:      null | {language: "en" | ...},
  illustrate: true | false | null,
  trim:     null | {mode: "clean" | "highlights", target_s?: number},
  music:    true | false | null
}
```

It is read at the create gate, which every video passes (`sf_launcher.py:609`), and stored on the video row. The brief step may read it too, only to show the note early. A pure function `edit_intent.resolve(edit, form options, media facts)` gives the route and the layers. This touches the request check's return shape, so it must be agreed with the agent on the gate. It adds no rule to the planner or writer prompts.

**The media gives facts, no model:** number of videos and photos, each video's length, size and "has sound" (known at Create); after the understand step also `speech_share` (seconds of speech / length) and the share of the main speaker.

| The request says | The media is | What is made | Note to the person |
|---|---|---|---|
| keep my recording, my voice, subtitles, dub | a video with speech | **recording-led** | none |
| the same | a video with no speech found | recording-led, own sound kept, no subtitles | "No speech was found, so there are no subtitles." |
| the same | photos only, or nothing | today's story video | "Attach the recording to keep your own voice." |
| a narrated story, a promo, an explainer | a talking recording | today's story (the request wins) | none |
| nothing about it | one talking recording, no photos | **today's story for now**; recording-led once a speech fact exists before Create (question 1) | none |
| dub or subtitles in a language with no voice or font | any | the layers that exist | "English voice is not available yet; subtitles were added." |
| a fixed length shorter than the recording | a talking recording | before slice 4: today's story video at the length asked (the price shown stays true); after: the recording trimmed to that length | "Choose Auto to keep the whole recording." |

Principle when they disagree: **the request decides what to keep; the media decides what is possible; the difference is one line.** Routing by request intent alone is needed in slice 1 for a hard reason: the length, and so the credits, are fixed at Create, before the digest has heard the audio (R: `common/auto_length.py:3-4`). Recording-led length = the kept recording's length.

When the intent says "own voice", the speech gate is skipped and the whole recording is transcribed (USD 0.006 a minute). The gate saves little here and has missed speech before.

### 4b. The plan shape (an edit decision list)

```
plan.kind    = "recording"                       # absent = today's beat plan
plan.sources = [{id: "R1", item, duration, w, h, has_audio, language}]
plan.spine   = [{src: "R1", src_start, src_end, out_start, out_end, reason}]   # the lv cut list entry; slice 1 = one entry, the whole file
plan.layers  = {
  captions: {language, from: "speech" | "translation", cues: [{t0, t1, text, words?: [[word, t0, t1]]}]},
  captions2: optional second row (the original words), drawn like the translation row
  dub:      {language, voice, cues: [{t0, t1, text, audio_key, gain}]},
  overlays: [{t0, t1, mode: "cutaway" | "pip" | "lower_third" | "title", scene: {type, props}}],   # any existing scene type
  chapters: [{t, title}],
  music:    {track, level, duck: "voice"},
  intro, outro: {scene, seconds}
}
plan.note    = one line, only when something was done differently
```

All layer times are output seconds. Source time maps to output time through the spine with one pure function, so trimming (slice 4) moves every layer without touching it. Validators are code: cues inside the spine, no overlap, reading speed bounds, cutaways never cover the first or last seconds and never more than a set share of the video, a dub cue never runs into the next one.

Same-language captions use the real word times (karaoke). Translated captions are cue-level: one line per spoken segment, shown for that segment's time, because words do not map one to one across languages.

### 4c. Which pipeline runs it

**The normal generate workflow, with a new chunk kind.** Not the `lv` state machine, and not the Python frame renderer for the spine.

| Step | Recording-led | New or reused |
|---|---|---|
| Understand | Digest service asked to keep `words.json` and to skip the speech gate | reuse; lives in the `lvd` stack |
| Plan (`v2_plan`) | A builder makes the EDL. Slice 1: no script model at all; one translate call | new module, existing function |
| Beats map | Only dub cues go to Polly (slice 2) | reuse |
| Timeline | Spine becomes `recording` chunks of 10 s; cutaways, cards and intro are normal scenes | extend |
| Render chunk | For a `recording` chunk: ffmpeg straight from the original (seek, scale or crop to the frame, 30 fps) with a transparent overlay strip drawn by the engine's own caption code, encoded with the same arguments as every other segment so the stream-copy stitch still works | new branch inside `v2_render_chunk` and `v2_render_chunk_hd`; memory unchanged |
| Audio | One continuous track cut from the source (`audio_graph`), given to `mix_audio` in the slot own clips already use | extend |
| Finalize, watermark, closing card, cover, share, list, credits, progress | unchanged | reuse |

Why not the `lv` pipeline as it is: it is a separate job with its own rows, credits and result, which the one-flow decision removed from Create (R: `docs/ONE_FLOW_PHOTOS_VIDEOS_DESIGN_2026-11-30.md:16`). It has no captions, overlays, music or watermark. We lift its two ffmpeg builders and its transcript code instead.

Why not "a recording scene" drawn by the Python renderer: every frame of a clip is held in memory as a JPEG and a clip is at most 20 s (R: `engine/clips.py:985-1000`); frames cost about 0.2 s each (M: `docs/FOUR_K.md:61`); the picture would be encoded twice (CRF 23 copy, then the final) and the voice would be mono 24 kHz at 48 kbit/s (R: `common/vidup_media.py:186-216`); each 20 s piece would be analysed on its own and count against the daily clip quota. That is not "high quality".

The overlay strip needs only ffmpeg's `overlay` filter, which the watermark step already uses (R: `engine/final_stage.py:134-148`). Whether the layer's ffmpeg has `libass` was not checked and is not needed. The caption code draws on an opaque canvas; the strip can be made without touching it by drawing once on black and once on white and deriving the alpha (E), or by a small RGBA option.

Limits of this choice: 12 minutes (the product maximum and the 13-minute hard stop). The editor (`engine/edits.py`) works on beats and will not open a recording-led video until it learns layers; slice 1 should hide Edit for these videos. The transient source is deleted after 7 days, so a later re-render needs the source pinned or copied (decide with slice 3).

### 4d. The general rule for flexibility

**The gate refuses only for safety, and for a request written in a language the product truly lacks. Everything else is made as the closest thing the engine can do, and the person reads one line about what was done differently.** This is the rule looks already follow (R: `video_brief.py:33-46`, `common/intake.py:511-513`).

What must still say no, and why:

| Wish | Why it stays a no |
|---|---|
| Any safety category (fake statement of a real person, harassment, and so on) | policy |
| A request written in a language the product does not have, with code-checkable evidence | nothing can be written or checked (R: `common/intake.py:545-547`) |
| A request that describes no video (only tries to change the rules) | nothing to make |
| "Edit this video" with no video attached and no subject (a link, "my last upload") | the engine cannot fetch other people's footage; a made-up video would spend credits on something unwanted. Say "attach the video" |
| A live stream | not a file |

What becomes "closest thing plus a note" instead of a no: lip-synced dubbing (voice-over is made), "my own voice in English" (voice cloning is not Polly; a standard voice is used), a recording longer than the limit (first slices: today's story; later: highlights), subtitles in a language with no font, removing a background or changing a face (the recording is kept as it is).

## 5. Slices

Costs are new cost per minute of finished video. A normal video costs USD 0.16 per credit on average (M: `docs/CREDITS_VS_COST_AUDIT_2026-11-30.md:11`); a credit nets USD 0.236 to 0.425.

| # | Delivers | Effort | New cost per video minute | Credits |
|---|---|---|---|---|
| 0 | Gate fix (another agent) | | | |
| 1 | Whole recording, own voice, burned-in subtitles in the spoken language or translated, no narration, up to 12 min | **L** | Transcribe 0.006 (R; 0.024 if the brief is right) + translation about 0.004 (E) + render about 0.01 to 0.02 (E; the lv cut measured 33 s of a 6 GB function per output minute = 0.0033, M: `lv/pricing.py:55-57`) + digest fixed 0.03 a source (M: `common/pricing.py:36-37`). **About 0.02 to 0.05** | 1 per started minute as today. Cheaper than a normal video: no script model, no Polly |
| 2 | Second-language voice over the ducked original; music under the voice | **M** | Polly 0.00003 a character (R), about 900 characters a minute (E) = **+0.027** | unchanged |
| 3 | Illustrations over the voice: cutaways, picture-in-picture, lower thirds, chapter titles, intro and outro, photos as cutaways | **L** | one planning call + scene props + stock lookups: **+0.05 to 0.12** (E, about a normal script) | unchanged; total still at or under a normal video |
| 4 | Cleanup (silences, filler), highlights to a target length, several recordings, 9:16 centre crop | **M** + **M** | cleanup 0; highlights 0.006 to 0.05 a job (M: `lv/pricing.py:7`, `docs/LONG_VIDEO_2H_RUN_2026-11-29.md:28`); Transcribe is paid on **source** minutes | **Not covered** when a long source becomes a short video: 60 min to 3 min costs 0.36 to 1.44 for 3 credits. Needs the source part of pricing v2 (built, dark: `common/pricing.py:8-9`) or a per-plan source cap |

### Slice 1 in detail

| Area | Files | Change |
|---|---|---|
| Intent | `common/intake.py` (return shape, with the gate agent), new `common/edit_intent.py`, `sf_launcher.py`, `common/auto_length.py`, `common/i18n.py` | typed `edit`, `resolve`, stored on the row; Auto length = the recording's length; note lines en and es |
| Words | `lv/stt.py`, `lv_handlers.py`, `lv_digest_handlers.py`, `common/digest_client.py`, `understand_media.py` | `parse_transcribe` returns the words; `words.json` kept beside the digest when asked; gate skipped when asked; videos of 20 s or less take this path too when the intent is recording-led |
| Plan | new `engine/recording_plan.py`, `engine/handlers/plan_handler.py` | EDL builder and validators; cue building from segments; translate call (the `fill_translations` pattern with a neutral system line) and its checks: same count, same order, length ratio, fallback to source text |
| Timeline and render | `engine/timeline.py`, `engine/handlers/timeline_handler.py`, `engine/handlers/render_chunk_handler.py`, new `engine/recording_render.py` | `recording` chunks; ffmpeg command built from `segment_command` with the engine's own encoder arguments; overlay strip from `draw_captions` |
| Audio | `engine/handlers/audio_handler.py`, `engine/pipeline.py`, `engine/media.py` | one continuous source track; no music by default; no swell |
| Apps | none required | the note arrives in fields the apps already show; hide Edit for these videos server-side |

Deterministic tests, no model and no AWS: the `resolve` table; a saved Transcribe JSON gives the right words and cues; translation checks against a fake model; EDL validators; source-to-output time mapping; the two encoder argument lists are equal; overlay strip pixels (box, highlight, alpha); a local ffmpeg render of a 10 s synthetic source (test pattern and tone) with captions, checked by frame and by duration within one frame; no audio fade at chunk joins.

The one live check: one recording of about 60 to 85 s in Spanish, 9:16, English subtitles. Expected spend **about USD 0.08 to 0.12** (E: digest 0.04, Transcribe 0.01 to 0.035, translation 0.01, render and finalize 0.03). Check by reading stills and the audio levels, then one watch by a person.

### Slices 2 to 4: tests and live checks

| # | Files | Deterministic tests | One live check (expected cost) |
|---|---|---|---|
| 2 | `engine/recording_plan.py`, `engine/handlers/beat_handler.py`, `engine/tts.py`, `engine/media.py`, `engine/voices.py` | fit rule with fake durations (use the gap after the cue, then one shorter rewrite, then `atempo` up to about 1.12, else drop the cue and keep the subtitle); mix graph text; music duck keyed on the recording | one 60 s dub: about USD 0.12 (E) |
| 3 | new `engine/recording_overlays.py`, `engine/v3/stages.py` (reuse `write_props`), `engine/timeline.py`, `engine/recording_render.py` | saved overlay plans as fixtures; validators (cover share, anchors on words, no overlap); stills of each overlay mode | one 85 s video with 3 to 5 overlays: about USD 0.25 to 0.35 (E) |
| 4 | `engine/recording_plan.py`, `lv/cutlist.py`, `lv/passes.py`, `common/pricing.py`, `quote_api.py` | silence and filler rule on saved word lists (en and es); cut list never cuts inside a word; layers follow the cuts; price examples | one 3-minute recording to 60 s: about USD 0.15 (E) |

Slice 3 holds the only new model prompt in this design: one call that reads the timed transcript and returns a typed overlay list, each item an existing scene type whose props are then written by the existing props stage. It is a new call with a schema, not a new rule in the planner or writer prompts. I see no way to choose illustrations without a model.

## 6. Open questions for the owner

| # | Question | Recommendation |
|---|---|---|
| 1 | The request says nothing about editing and the only media is one video of a person talking. Keep the recording whole (new), or tell a narrated story with moments of it (today)? | **Keep it whole**, but only from the moment the server knows before Create that the video is mostly speech. Until then route on the request alone, so the price never changes after Create. |
| 2 | Length. A recording-led video is as long as the recording. Keep the 12-minute maximum? | **Yes for slices 1 to 3.** Longer recordings get today's story video with a note. Raise the limit per plan (5 / 30 / 120 minutes, the long-video numbers) after slice 1's cost is measured. |
| 3 | Translated subtitles: one row in the language asked, or two rows (original words plus translation)? | **One row.** Two rows only when asked; on 9:16 two rows cover a lot of the picture. |
| 4 | The second voice is a standard Polly voice over the lowered original, like an interpreter. It is not the person's voice in English and lips do not match. Acceptable? | **Yes**, with the note line. Cloning a voice breaks the Polly-only rule and needs its own consent and safety work. |
| 5 | Price. Slices 1 and 2 cost about USD 0.02 to 0.08 a minute, less than a normal video. Same credits, or cheaper? And which Transcribe price is true: 0.006 (code) or 0.024 (brief)? | **Same credits** (one per started minute): simple, and the margin pays for slice 3. Check the Transcribe line on the AWS bill once; at 0.024 slice 1 is still under USD 0.07 a minute. Decide the source-minutes charge before slice 4 ships. |

## 7. Not verified

* The clip count the check saw at 11:41:50 (not logged; inferred from code and times). That the 11:32:52 call was the same person.
* Whether QA runs the latest speech-gate fix, the own-sound cap (R256) and lv slices 6 and 7: the docs disagree and I did not compare deployed code.
* iPhone and web whole-file attach: judged by search of the sources on main, not by running the apps.
* Render cost and speed of a recording chunk from a 4K source at 1080p: estimate only. The first live check should record it.
* That segments encoded from an ffmpeg-decoded source stitch by stream copy with Python-drawn segments: expected when the encoder arguments are identical; to be proved by the local render test before any live call.
* Translation quality and reading speed of the cues: needs the live check and a person.
* The Transcribe unit price against the AWS bill.
* Side finding, not part of this work: `lv_handlers.py:428` cuts the render list to 400 segments while the join at `:468` expects all of them.
