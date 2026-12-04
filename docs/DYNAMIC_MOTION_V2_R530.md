# Dynamic motion v2 (R530, 4 Dec 2026): Dynamic visible on every scene type, real tempo, pop captions everywhere, a "what we did" line, an honest picker

Owner, 4 Dec 2026: "proceed with the fixes for the dynamic mode, make it much better" (in the spirit of TikTok / Instagram / Shorts). Base: `docs/DYNAMIC_MOTION_CHECK_R526.md`
(fixes A to G). Spend: **USD 0** (local rendering with the repo code; no model, speech, render-service or AWS call, no deploy, no knob change). The knob is unchanged:
`motion_dynamic_enabled` TRUE on QA, FALSE on prod. **Calm is byte-identical** (the seven calm pins below run unchanged, each in its own process).

## 1. What Dynamic does now, per scene type

The family of a scene is a pure function of its type and props (`engine/dynamic_scope.py`); the renderer, the delivery record and the tests use the same table.

| Family | Scene types | What Dynamic does | Code |
|---|---|---|---|
| type | title, quote, stat | **Kinetic type**: words spring in one by one (spring pop, step follows the beat), the key word sits on an accent marker, the accent bar grows after the last word; a stat counts up from 0 and lands with a size punch (the value never passes the real figure); same layout and sizes as Calm. Non-Latin text, a backdrop picture or a visual-style overlay keep the Calm drawing inside the camera. | `engine/dynamic_type.py` |
| list | bullets, checklist, steps, icons, ranking, sequence, pictogram | Each revealed item **springs in** at its own cue (scale and a 4 degree tilt that settles) and the newest item is lit with an accent outline; camera push, punch on the cut, downbeat pulse. | `engine/dynamic_scenes.py` |
| list (running text) | definition, kinetic_text, headline, counter, chapter_card | The camera only (punch, push, pulse): no boxes around half lines, no accent flash on slivers. | `engine/dynamic_scenes.py` |
| data | charts, diagrams, flowcharts, maps, timelines, tables, code, versus, slides ... | The Calm drawing unchanged in layout, **camera push + punch on the cut + downbeat pulse**, and an **accent flash** (max 0.6 alpha, 0.5 s) around each element as it is revealed (none on elements under 3.5 % of the frame height). | `engine/dynamic_scenes.py` |
| photo | photo_frame, image | The whole picture as an outlined sticker over its blurred copy, camera always moving, punch on every cut, labels (R341). **A landscape photo in a 9:16 / 4:5 frame now uses the full frame width** (was a smaller sticker than Calm). | `engine/dynamic_render.py` |
| gallery | gallery, photo_collage | Sticker stack, 2x2 pop grid or cut on the beat (R341). | `engine/dynamic_render.py` |
| clip | stock footage | Camera and speed ramps (R341). | `engine/dynamic_render.py` |
| board | cartoon presenter, whiteboard, sketchboard | The drawing exactly as Calm draws it (no camera, no pop-in); transitions, finish layer and pop captions only. | `engine/dynamic_render.py` |
| own | the person's own clip | The picture exactly as Calm (never warped, graded, flashed or whipped); pop captions only; cuts into and out of it keep the Calm crossfade. | `engine/dynamic_render.py` |
| recording-led video (R314) | the person's own recording, cut by ffmpeg | **Only the captions**: the same pop captions, page by page, for Latin-script captions (another script and the split layout's caption column keep the Calm drawer). Picture, sound and cuts untouched; no transitions (see decision 1). | `engine/recording_render.py` (`pop_captions`, `CaptionStrip`) |

Every family except `own` (and the recording-led video) gets a **transition on every cut** between two dynamic scenes, the **finish layer** (grain, vignette, contrast) and **pop captions**.
A softer cut flash goes into text, chart and board scenes (0.3) than into pictures.

Rules kept: whole pictures (never a crop of a face), the camera never carries the content box out of the frame (test per aspect), photosensitivity: at most three flash onsets in
any second (onset count with tiny scenes and many reveals, and measured luminance flashes), reduced motion = Calm (the dynamic renderer is never built), contrast guard on the key-word
marker (WCAG ratio against the theme accent) and on pop captions over pictures (R432 `text_contrast`), watermark corners untouched (`test_watermark_r408` unchanged), **no sound effects**
(item 6: nothing in the mix changed; the music volume of R341 stays).

## 2. Tempo (item 2)

`engine/tempo.py` estimates the tempo and beat phase of a track from its audio, deterministically with numpy only (spectral-flux onset envelope, autocorrelation over 60 to 200 BPM guided
by the catalogue BPM against octave errors, joint fine search of period and first beat, bar phase from the kick band). Results are cached per track in `engine/assets/music_tempo.json`
(40 published tracks, built by `scripts/music_tempo.py`; the Lambda never decodes audio). Grid sources, in order: the track's beat list (R342) > the measured tempo and phase >
the catalogue BPM (phase 0) > fixed 120 BPM only when there is no music. The owner's `travel-folk` case (112 BPM) now gets 112, not 120.
Note: the cache is its own JSON next to the engine, not the music catalogue JSON (the catalogue is the music owner's file; the cache keys on the track id and the file's sha).

## 3. Captions (item 3)

Pop captions (one to three words, upper case, heavy outline, a spring pop, the key word in the accent colour) on **every** scene when captions are on, so the style no longer jumps between
pop captions and Calm chips inside one video. Captions off: nothing is added. Another script or a translation row: the Calm caption style. Recording-led videos: the same pop captions
(new in this slice, section 1).

## 4. "What we did" line (item 4)

`common/motion_record.py` adds a `motion` entry to the delivery record from the real counts of the plan's scenes (same families as the renderer), in English, Spanish, Korean and
Japanese (the record's locales). Examples (en):

* "Dynamic motion on 9 of 11 scenes: kinetic text (2), lists springing in and text with camera moves (2), camera and highlights on charts, maps and diagrams (3), photos as moving
  stickers (2); captions as bold words that pop in as they are spoken. Kept steady: your own clips (2)."
* Recording-led, captions on: "Dynamic motion on your own recording: only the captions, as bold words that pop in as they are spoken. Your film stays as you filmed it." (status `adapted`)
* Recording-led, captions off: "Dynamic motion was not applied: a video led by your own recording keeps it as you filmed it." (status `not_available`)

Calm (or Dynamic not asked, or reduced motion) adds nothing. No credit change (Dynamic makes no paid call).

## 5. Picker wording (item 5)

Server `capabilities.motion_style` (en/es/ko/ja), shown as is by the apps:
"Moving camera, quick transitions and text that springs in on every scene, pulsing with the music; captions as bold words that pop in. Your own clips and recordings stay as filmed:
a recording gets only the pop captions (experimental)". No promise of cuts on the beat. Korean and Japanese say the pop captions are for Latin-script captions.
New fields: `disabled_when: ["reduced_motion"]` and `reduced_note`. Dynamic is greyed out **only** when the device asks for reduced motion (the one case it truly cannot apply:
the server makes a Calm video); with Cartoon, boards or a recording Dynamic still does something visible, said in the note and in the record.

* Web (applied): `frontend/src/components/app/SettingsSheet.tsx` (`motionReduced` greys the Dynamic option and shows the reduced note), `Composer.tsx` (passes the device setting),
  `frontend/src/i18n/app-create.{en,es,ko,ja}.json` (`cx2.sound.motion_dynamic_note`, `cx2.sound.motion_reduced_note`).
* Mobile (NOT pushed; another session owns app releases): `docs/dynamic_motion_r528_mobile.patch` (applies with `git apply`):
  * `mobile/android/app/src/main/kotlin/com/videomk/app/ui/VideoSettingsSheet.kt`: the Dynamic chip gets `dim = v2_motion_reduced` when the phone asks for reduced motion.
  * `mobile/ios/VideoMK/VideoSettingsSheet.swift`: the Dynamic chip gets `dim: tr("v2.motion_reduced")` with Reduce Motion on, and the reduced line shows whenever it is on.
  * Strings: none new (existing `v2_motion_reduced` / `v2.motion_reduced`); the option notes come from the server, so the new wording reaches both apps without a release.

## 6. Review media (item 7)

Phone strips, Calm left / Dynamic right, rendered locally with the real renderer (draft size, invented faceless pictures, the fixture track `travel-folk`), in the session scratchpad
`review_dynamic2/media/` with `CAPTIONS.md`:

| File | What | Size |
|---|---|---|
| `1_photos_9x16.mp4` | photo-heavy 9:16 (title, photo, gallery, image, stock clip, photo) | 0.86 MB |
| `2_text_charts_maps_9x16.mp4` | stat, bullets, chart, map, flowchart, quote 9:16 | 0.84 MB |
| `3_ai_news_4x5.mp4` | the saved AI-news timeline (R516), 4:5 | 0.81 MB |
| `4_silk_road_16x9.mp4` | the saved Silk Road timeline (R430), 16:9 travel | 0.57 MB |
| `5_cartoon_board_9x16.mp4` | cartoon presenter + whiteboard 9:16 (drawing untouched) | 0.64 MB |
| `6_recording_pop_captions.jpg` | recording-led: Calm caption vs Dynamic pop captions | still |

## 7. Speed (ms per frame, 9:16 1080p full size, 30 frames mid-scene)

Dynamic costs 1.1x to 1.9x Calm on text, list and data scenes (one Calm draw plus the camera as a separable resize and the reveal overlays); photo scenes are cheaper than Calm
(about 0.5x). `definition` was 3.0x before the running-text change (camera only) and is now about 1.25x. Measured on the shared 16 GB laptop under load (absolute numbers noisy,
ratios are the useful part; a first run at lower load gave 1.16x to 1.6x):

| Scene | Calm ms | Dynamic ms | Ratio |
|---|---|---|---|
| title | 59.8 | 85.8 | 1.43 |
| stat | 71.9 | 129.5 | 1.80 |
| quote | 113.8 | 163.0 | 1.43 |
| bullets | 124.1 | 228.8 | 1.84 |
| checklist | 103.4 | 157.0 | 1.52 |
| icons | 119.0 | 174.4 | 1.47 |
| definition | 122.4 | 151.2 | 1.24 |
| chart | 123.4 | 149.7 | 1.21 |
| pie | 94.1 | 143.9 | 1.53 |
| table | 105.7 | 149.2 | 1.41 |
| timeline | 98.7 | 183.5 | 1.86 |
| flowchart | 98.3 | 154.8 | 1.57 |
| map | 207.8 | 227.9 | 1.10 |
| photo_frame | 128.7 | 74.1 | 0.58 |

Recording-led pop captions: drawn only while the spring moves (0.6 s per chunk of words), then one cached drawing, like the Calm strip.

## 8. Tests and evidence

* Calm pins, each in its own pytest process, **unchanged and green**: `test_calm_golden_r341`, `test_calm_golden_text_scenes_r424`, `test_calm_golden_sketchboard_r434`,
  `test_maps_calm_golden_r425`, `test_calm_golden_flow_r431`, `test_calm_golden_text_over_picture_r432`, `test_watermark_r408`.
* `tests/test_dynamic_motion_v2_r530.py`: every scene type has a family and a visible change; boards keep their drawing; pop captions everywhere and nothing when captions are off;
  non-Latin keeps Calm; **chunk frames equal whole-video frames for every family**; **no more than three flash onsets in any second** (tiny scenes, many reveals) and measured luminance
  flashes under three a second; the camera never carries the content box out of the frame (each aspect); own clips never warped; stat never passes the real value; key-word ink contrast
  on every theme; kinetic words one by one; landscape photo full width; the record line (en/es/ko/ja, recording, own clips); picker note; Calm never imports a dynamic module;
  chunk-hash version moved for dynamic only.
* `tests/test_dynamic_tempo_r530.py`: click tracks, off-beat clicks, determinism, real tracks vs catalogue BPM and cached phase, cache sanity, grid order.
* `tests/test_dynamic_recording_captions_r530.py` (new): calm recording timeline and chunk hashes unchanged, calm strip identical, pop captions in the band, chunk equality, other
  script and split column keep Calm, the record line, the picker's `disabled_when`.
* Recording suites (`test_recording_render_r314`, `test_recording_split_r337`, `test_recording_plan_r314`), the R341/R342 dynamic suites, capabilities and delivery suites, web
  `settingsSheet.test.tsx`.

## 9. Open points

1. Recording-led videos get no transitions: their cuts are joins of one film (one ffmpeg command per chunk), and a crossfade there would cross chunk boundaries. Recommendation: keep it so.
2. The "Chapter 1" header drawn over the "2027" stat (R526 side observation) is a Calm visual-style overlay, not Dynamic: left to the visual-style owner.
3. The beat lists of the 22 R342 tracks are still unpublished (owner); with them cuts land on true beats; without them the measured tempo is used.
