# Headline motion (R190)

Owner, 29 Nov 2026: on the phone, a quote scene ("Stay a moment longer." on an animated gradient) showed its words one by one, in step with the narrator. It looked bad.
A headline must come in animated but smooth, as a whole, and must not wait for what the speaker says.

This is fixed engine behaviour in the render code (`engine/headline_motion.py`). No prompt, schema or plan field was added or changed for it.

## What is fixed-time and what stays audio-anchored

| Fixed motion (never reads word timings, plan cues or the scene length) | Still tied to the narration (the sync feature, engine/sync.py) |
|---|---|
| `title`, `quote`, `kinetic_text` (the big statement), `chapter_card` (title), `stat` (figure and label), `counter` (figure and label), `definition` (the term), the heading of every list, chart, diagram, timeline, table, code and equation scene (`heading()`, `title_block()`), the headline of a presenter points/chart card, the big word over a silent picture, the closing card ("Made with VideoMK", a `title`) | list items (`bullets`, checklist, steps, funnel), diagram and flow nodes, chart bars, timeline events, map stops, table rows, gallery cuts, news headline cards (one card per headline) |
| | the karaoke captions at the bottom (word by word, unchanged) |

Before R190 these revealed their main text word by word: `title` (70 ms a word), `quote` (words spread over 65% of the scene length, so it followed the narration pace), `kinetic_text`
(word by word on the narrator's cues, anchored), `chapter_card` (130 ms a word). `kinetic_text` no longer has `anchors`; old plans that still carry `cues` for it are harmless.

## The curve

`headline_motion.enter(lt, line, n_lines) -> (opacity, rise)`, a pure function of the scene time `lt`:

| Constant | Value | Meaning |
|---|---|---|
| `HEADLINE_DELAY_S` | 0.05 s | first line starts this long after the scene starts (limit: 0.25 s) |
| `HEADLINE_DUR_S` | 0.50 s | one line from invisible to settled |
| `LINE_STAGGER_S` / `LINE_STAGGER_MAX_S` | 0.08 s / 0.12 s | each further LINE starts this much later; the lines of a block are never spread over more than 0.12 s (never per word) |
| `HEADLINE_DONE_S` | 0.67 s | the whole block is fully in by now, for any number of lines |
| `HEADLINE_RISE` / `HEADLINE_RISE_MAX_PX` | 0.25 of the font size / 36 design px | the text settles up from below its place |
| `SECONDARY_DELAY_S` | 0.35 s | accent bars, subtitles and attributions that belong to a headline come in at fixed times, never on a word |

Opacity follows a smoothstep (no frame changes it by more than 0.1 at 30 fps; the test limit is 0.15), the rise an ease-out cubic (fast first, settling gently).
A line is always drawn whole, so no frame shows half a word. The rise is applied at sub-pixel precision (`Canvas.text(..., dy=...)`): PIL snaps text to whole pixels, so a slow rise would move in visible steps. Text at rest
(dy = 0) is drawn exactly as before, so settled headlines of heading scenes are pixel-identical to the old output.

Exits: scenes change by an eased crossfade (smoothstep, `TRANSITION_S` = 0.4 s, or 40% of a short scene); the closing fade to black (0.7 s) was linear and is now smoothstep too.
Readable time: the scene minimum (`MIN_SCENE` 2.8 s) is unchanged, and a headline is fully visible 0.67 s into the scene, long before the narration ends.

## Smoothness audit (what was checked)

- Time base: every output frame is drawn from `t = frame / fps` (renderer.frames, frame_at), a pure function of the frame index: no accumulated drift, chunks render the same pixels wherever they start.
  The engine renders at 30 fps (timeline default; the 1080p, 4K and draft outputs all use it).
- Animated backgrounds (`bg_animated`) run on the video clock (`bg_t0`), continuous across scene changes. The default ambience glow drifts with a 0.1 s time quantum (kept: a per-frame
  glow costs about +34 ms a frame at 1080p, see the build report); the dot grid of list scenes crawls in whole-canvas-pixel steps.
- Easing: the remaining linear motions that were found (ring pulses of ranking and map pins, presenter picture fade, closing fade) now use ease-out or smoothstep. The presenter picture
  push-in resamples with a float source box (sub-pixel), not integer crops.
- `python backend/scripts/headline_motion_sheet.py --out sheet.jpg [--bg mesh]` renders the contact sheet of the entrances locally (no model, no audio).

Tests: `backend/tests/test_headline_motion.py` (curve, identical frames whatever the audio says, no single-frame opacity or ink jump on rendered frames, sub-pixel text, chunk equality, eased fade).
